"""Transport layer: a unified CAN-frame interface with two backends.

* MockTransport   - in-process simulation of the STM32 Node-RX ECU.
* SerialTransport - CP2102 UART bridge to the STM32 Node-TX using an
                    ASCII line protocol (see PROTOCOL below).

PROTOCOL (one frame per line, ASCII, '\\n' terminated, hex upper-case):
    PC  -> Node-TX :  TX:<CAN_ID>:<HEX_DATA>      e.g. TX:7E0:0210030000000000
    Node-TX -> PC  :  RX:<CAN_ID>:<HEX_DATA>      e.g. RX:7E8:065003003201F4AA
    Node-TX -> PC  :  INFO:<text>                 free-form status (logged)
    Node-TX -> PC  :  ERR:<text>                  bridge/bus error (logged)
CAN_ID is 3 hex digits (11-bit) or 8 hex digits (29-bit). HEX_DATA is
0..16 hex chars (DLC = len/2).
"""
from __future__ import annotations

import math
import random
import threading
import time
from abc import abstractmethod

from PySide6.QtCore import QObject, QThread, QTimer, Signal

from core import uds_protocol as uds

try:  # pyserial is optional for simulation-only usage
    import serial
    from serial.tools import list_ports
except ImportError:  # pragma: no cover
    serial = None
    list_ports = None


class BaseTransport(QObject):
    """Abstract CAN transport. Subclasses emit frames as (can_id, bytes)."""

    frame_sent = Signal(int, object)
    frame_received = Signal(int, object)
    connection_changed = Signal(bool)
    error_occurred = Signal(str)
    info_message = Signal(str)

    display_name = "Taşıyıcı"

    @abstractmethod
    def open(self) -> bool: ...

    @abstractmethod
    def close(self) -> None: ...

    @abstractmethod
    def is_open(self) -> bool: ...

    @abstractmethod
    def send_frame(self, can_id: int, data: bytes) -> None: ...


# ---------------------------------------------------------------------------
# Simulation backend
# ---------------------------------------------------------------------------
class SimulatedEcu(QObject):
    """Behavioural model of the STM32 Node-RX UDS server."""

    output = Signal(int, object)

    VIN_DEFAULT = b"WFERRIS0CAN2026RX"
    SW_VERSION = b"FerrisRX v0.3.1"

    def __init__(self, parent=None):
        super().__init__(parent)
        self._rx = IsoTpReassemblerProxy()
        self._tx_pending: list[bytes] = []
        self._tx_timer = QTimer(self)
        self._tx_timer.setInterval(5)
        self._tx_timer.timeout.connect(self._send_next_consecutive)
        self._s3_timer = QTimer(self)
        self._s3_timer.setSingleShot(True)
        self._s3_timer.setInterval(uds.S3_TIMEOUT_MS)
        self._s3_timer.timeout.connect(self._on_s3_timeout)
        self._t0 = time.monotonic()
        # Non-volatile data (survives ECU reset)
        self.vin = self.VIN_DEFAULT
        self.speed_limit = 120
        self._power_on_reset()

    # -- state ------------------------------------------------------------
    def _power_on_reset(self) -> None:
        self.session = uds.SESSION_DEFAULT
        self.unlocked = False
        self.seed: bytes | None = None
        self.failed_attempts = 0
        self.locked_out = False
        self.dtc_active = True  # over-temperature condition persists
        self._s3_timer.stop()
        self._tx_pending.clear()
        self._tx_timer.stop()
        self._rx.reset()

    def _on_s3_timeout(self) -> None:
        self.session = uds.SESSION_DEFAULT
        self.unlocked = False
        self.seed = None

    # -- CAN input --------------------------------------------------------
    def receive(self, can_id: int, data: bytes) -> None:
        if can_id == uds.FUNCTIONAL_ID:
            kind, payload = uds.IsoTpReassembler().feed(data)
            if payload and payload[0] == uds.SID_OBD_CURRENT_DATA:
                self._handle_obd(payload)
            return
        if can_id != uds.REQUEST_ID:
            return
        kind, payload = self._rx.feed(data)
        if kind == "FC":
            if self._tx_pending:
                self._tx_timer.start()
            return
        if kind == "FF":
            self.output.emit(uds.RESPONSE_ID, uds.isotp_flow_control(st_min=5))
            return
        if payload is not None:
            self._process(payload)

    def _respond(self, payload: bytes) -> None:
        frames = uds.isotp_segment(payload)
        self.output.emit(uds.RESPONSE_ID, frames[0])
        self._tx_pending = frames[1:]  # sent after the tester's flow control

    def _send_next_consecutive(self) -> None:
        if not self._tx_pending:
            self._tx_timer.stop()
            return
        self.output.emit(uds.RESPONSE_ID, self._tx_pending.pop(0))
        if not self._tx_pending:
            self._tx_timer.stop()

    @staticmethod
    def _nrc(sid: int, code: int) -> bytes:
        return bytes([uds.NEGATIVE_RESPONSE, sid, code])

    # -- UDS dispatch -----------------------------------------------------
    def _process(self, p: bytes) -> None:
        sid = p[0]
        if self.session != uds.SESSION_DEFAULT:
            self._s3_timer.start()  # any request restarts S3
        handlers = {
            uds.SID_SESSION_CONTROL: self._svc_session,
            uds.SID_ECU_RESET: self._svc_reset,
            uds.SID_CLEAR_DTC: self._svc_clear_dtc,
            uds.SID_READ_DTC: self._svc_read_dtc,
            uds.SID_READ_DID: self._svc_read_did,
            uds.SID_SECURITY_ACCESS: self._svc_security,
            uds.SID_WRITE_DID: self._svc_write_did,
            uds.SID_TESTER_PRESENT: self._svc_tester_present,
        }
        handler = handlers.get(sid)
        response = handler(p) if handler else self._nrc(sid, 0x11)
        if response:
            self._respond(response)

    def _svc_session(self, p: bytes):
        if len(p) != 2:
            return self._nrc(p[0], 0x13)
        sub = p[1] & 0x7F
        if sub not in (uds.SESSION_DEFAULT, uds.SESSION_EXTENDED):
            return self._nrc(p[0], 0x12)
        self.session = sub
        if sub == uds.SESSION_DEFAULT:
            self.unlocked = False
            self.seed = None
            self._s3_timer.stop()
        else:
            self._s3_timer.start()
        # P2 = 50 ms, P2* = 5000 ms (in 10 ms units)
        return bytes([0x50, sub, 0x00, 0x32, 0x01, 0xF4])

    def _svc_reset(self, p: bytes):
        if len(p) != 2:
            return self._nrc(p[0], 0x13)
        if p[1] != uds.RESET_HARD:
            return self._nrc(p[0], 0x12)
        QTimer.singleShot(30, self._power_on_reset)
        return bytes([0x51, uds.RESET_HARD])

    def _svc_clear_dtc(self, p: bytes):
        if len(p) != 4:
            return self._nrc(p[0], 0x13)
        self.dtc_active = False
        return bytes([0x54])

    def _svc_read_dtc(self, p: bytes):
        if len(p) < 2:
            return self._nrc(p[0], 0x13)
        sub = p[1]
        status = 0x89  # testFailed | confirmed | warningIndicator
        if sub == 0x01:
            count = 1 if self.dtc_active else 0
            return bytes([0x59, 0x01, 0xFF, 0x01, 0x00, count])
        if sub == 0x02:
            mask = p[2] if len(p) > 2 else 0xFF
            body = b""
            if self.dtc_active and status & mask:
                body = uds.encode_dtc("P0217") + bytes([status])
            return bytes([0x59, 0x02, 0xFF]) + body
        return self._nrc(p[0], 0x12)

    def _svc_read_did(self, p: bytes):
        if len(p) != 3:
            return self._nrc(p[0], 0x13)
        did = (p[1] << 8) | p[2]
        head = bytes([0x62, p[1], p[2]])
        if did == uds.DID_VIN:
            return head + self.vin
        if did == uds.DID_SPEED_LIMIT:
            return head + bytes([self.speed_limit])
        if did == uds.DID_SW_VERSION:
            return head + self.SW_VERSION
        return self._nrc(p[0], 0x31)

    def _svc_write_did(self, p: bytes):
        if len(p) < 4:
            return self._nrc(p[0], 0x13)
        if not self.unlocked:
            return self._nrc(p[0], uds.NRC_SECURITY_DENIED)
        did = (p[1] << 8) | p[2]
        data = p[3:]
        if did == uds.DID_SPEED_LIMIT:
            if len(data) != 1:
                return self._nrc(p[0], 0x13)
            if not 30 <= data[0] <= 250:
                return self._nrc(p[0], 0x31)
            self.speed_limit = data[0]
        elif did == uds.DID_VIN:
            if len(data) != 17:
                return self._nrc(p[0], 0x13)
            self.vin = bytes(data)
        else:
            return self._nrc(p[0], 0x31)
        return bytes([0x6E, p[1], p[2]])

    def _svc_security(self, p: bytes):
        if len(p) < 2:
            return self._nrc(p[0], 0x13)
        if self.session == uds.SESSION_DEFAULT:
            return self._nrc(p[0], 0x7F)
        if self.locked_out:
            return self._nrc(p[0], 0x36)
        sub = p[1]
        if sub == 0x01:
            if self.unlocked:
                return bytes([0x67, 0x01, 0x00, 0x00])
            value = random.randint(0x0001, 0xFFFF)
            self.seed = value.to_bytes(2, "big")
            return bytes([0x67, 0x01]) + self.seed
        if sub == 0x02:
            if self.seed is None:
                return self._nrc(p[0], 0x24)
            if len(p) != 4:
                return self._nrc(p[0], 0x13)
            expected = uds.compute_security_key(self.seed)
            self.seed = None
            if bytes(p[2:4]) == expected:
                self.unlocked = True
                self.failed_attempts = 0
                return bytes([0x67, 0x02])
            self.failed_attempts += 1
            if self.failed_attempts >= 3:
                self.locked_out = True
                return self._nrc(p[0], 0x36)
            return self._nrc(p[0], 0x35)
        return self._nrc(p[0], 0x12)

    def _svc_tester_present(self, p: bytes):
        if len(p) != 2:
            return self._nrc(p[0], 0x13)
        if p[1] & 0x80:
            return None
        return bytes([0x7E, 0x00])

    # -- OBD-II -----------------------------------------------------------
    def telemetry_snapshot(self) -> dict:
        t = time.monotonic() - self._t0
        rpm = 1850 + 950 * math.sin(t * 0.35) + 260 * math.sin(t * 1.7) + random.uniform(-40, 40)
        rpm = max(750.0, rpm)
        speed = max(0.0, rpm * 0.031 + 8 * math.sin(t * 0.2) + random.uniform(-1, 1))
        coolant = 103 + 7 * math.sin(t * 0.06) + random.uniform(-0.4, 0.4)
        voltage = 13.95 + 0.18 * math.sin(t * 0.5) + random.uniform(-0.04, 0.04)
        return {0x0C: rpm, 0x0D: speed, 0x05: coolant, 0x42: voltage}

    def _handle_obd(self, p: bytes) -> None:
        if len(p) < 2 or p[1] not in uds.OBD_PIDS:
            return
        value = self.telemetry_snapshot()[p[1]]
        payload = bytes([0x41, p[1]]) + uds.encode_obd_value(p[1], value)
        self.output.emit(uds.RESPONSE_ID, uds.isotp_segment(payload)[0])


class IsoTpReassemblerProxy(uds.IsoTpReassembler):
    """Alias kept separate so the ECU model owns its own RX state."""


class MockTransport(BaseTransport):
    display_name = "Simülasyon"

    def __init__(self, parent=None):
        super().__init__(parent)
        self._open = False
        self.ecu = SimulatedEcu(self)
        self.ecu.output.connect(self._on_ecu_output)
        self._heartbeat_counter = 0
        self._heartbeat = QTimer(self)
        self._heartbeat.setInterval(1000)
        self._heartbeat.timeout.connect(self._emit_heartbeat)

    def open(self) -> bool:
        self._open = True
        self._heartbeat.start()
        self.connection_changed.emit(True)
        self.info_message.emit("Simülasyon ECU'su (Node-RX) hazır.")
        return True

    def close(self) -> None:
        self._open = False
        self._heartbeat.stop()
        self.connection_changed.emit(False)

    def is_open(self) -> bool:
        return self._open

    def send_frame(self, can_id: int, data: bytes) -> None:
        if not self._open:
            return
        data = bytes(data)
        self.frame_sent.emit(can_id, data)
        QTimer.singleShot(random.randint(2, 9), lambda: self._deliver(can_id, data))

    def _deliver(self, can_id: int, data: bytes) -> None:
        if self._open:
            self.ecu.receive(can_id, data)

    def _on_ecu_output(self, can_id: int, data: bytes) -> None:
        if self._open:
            self.frame_received.emit(can_id, bytes(data))

    def _emit_heartbeat(self) -> None:
        self._heartbeat_counter = (self._heartbeat_counter + 1) & 0xFF
        self.frame_received.emit(uds.HEARTBEAT_ID, bytes([self._heartbeat_counter, 0x01]))


# ---------------------------------------------------------------------------
# Serial (CP2102) backend
# ---------------------------------------------------------------------------
def list_serial_ports() -> list[tuple[str, str]]:
    if list_ports is None:
        return []
    return [(p.device, p.description) for p in sorted(list_ports.comports(), key=lambda x: x.device)]


class SerialReaderThread(QThread):
    line_received = Signal(str)
    failed = Signal(str)

    def __init__(self, port, parent=None):
        super().__init__(parent)
        self._port = port
        self._running = True

    def stop(self) -> None:
        self._running = False

    def run(self) -> None:
        buffer = bytearray()
        while self._running:
            try:
                chunk = self._port.read(self._port.in_waiting or 1)
            except Exception as exc:  # serial.SerialException / OSError
                if self._running:
                    self.failed.emit(str(exc))
                break
            if not chunk:
                continue
            buffer.extend(chunk)
            while b"\n" in buffer:
                line, _, rest = bytes(buffer).partition(b"\n")
                buffer = bytearray(rest)
                text = line.decode("ascii", errors="replace").strip()
                if text:
                    self.line_received.emit(text)
            if len(buffer) > 4096:  # garbage protection
                buffer.clear()


class SerialTransport(BaseTransport):
    display_name = "Gerçek Donanım"

    def __init__(self, port_name: str, baud_rate: int = 115200, parent=None):
        super().__init__(parent)
        self.port_name = port_name
        self.baud_rate = baud_rate
        self._serial = None
        self._reader: SerialReaderThread | None = None
        self._write_lock = threading.Lock()

    def open(self) -> bool:
        if serial is None:
            self.error_occurred.emit("pyserial yüklü değil: pip install pyserial")
            return False
        if not self.port_name:
            self.error_occurred.emit("COM portu seçilmedi.")
            return False
        try:
            self._serial = serial.Serial(self.port_name, self.baud_rate, timeout=0.1, write_timeout=0.5)
        except Exception as exc:
            self.error_occurred.emit(f"{self.port_name} açılamadı: {exc}")
            self._serial = None
            return False
        self._reader = SerialReaderThread(self._serial)
        self._reader.line_received.connect(self._on_line)
        self._reader.failed.connect(self._on_failure)
        self._reader.start()
        self.connection_changed.emit(True)
        self.info_message.emit(f"{self.port_name} @ {self.baud_rate} baud bağlandı.")
        return True

    def close(self) -> None:
        if self._reader is not None:
            self._reader.stop()
            self._reader.wait(1000)
            self._reader = None
        if self._serial is not None:
            try:
                self._serial.close()
            except Exception:
                pass
            self._serial = None
            self.connection_changed.emit(False)

    def is_open(self) -> bool:
        return self._serial is not None and self._serial.is_open

    def send_frame(self, can_id: int, data: bytes) -> None:
        if not self.is_open():
            return
        data = bytes(data)
        width = 3 if can_id <= 0x7FF else 8
        line = f"TX:{can_id:0{width}X}:{data.hex().upper()}\n"
        try:
            with self._write_lock:
                self._serial.write(line.encode("ascii"))
        except Exception as exc:
            self.error_occurred.emit(f"Yazma hatası: {exc}")
            return
        self.frame_sent.emit(can_id, data)

    def _on_line(self, line: str) -> None:
        tag, _, rest = line.partition(":")
        tag = tag.upper()
        if tag == "RX":
            id_text, _, hex_text = rest.partition(":")
            try:
                can_id = int(id_text, 16)
                data = bytes.fromhex(hex_text.strip())
            except ValueError:
                self.error_occurred.emit(f"Geçersiz satır: {line}")
                return
            if len(data) > 8:
                self.error_occurred.emit(f"DLC > 8: {line}")
                return
            self.frame_received.emit(can_id, data)
        elif tag == "ERR":
            self.error_occurred.emit(f"Köprü hatası: {rest}")
        elif tag in ("INFO", "ACK", "PONG"):
            self.info_message.emit(f"Node-TX: {rest or tag}")
        else:
            self.error_occurred.emit(f"Bilinmeyen satır: {line}")

    def _on_failure(self, message: str) -> None:
        self.error_occurred.emit(f"Seri port bağlantısı koptu: {message}")
        self.close()
