"""UDS client (tester side): request queueing, ISO-TP flow control,
P2 response timeout, S3 session supervision and Tester Present keep-alive.
"""
from __future__ import annotations

import time
from collections import deque

from PySide6.QtCore import QObject, QTimer, Signal

from core import uds_protocol as uds


class UdsClient(QObject):
    request_sent = Signal(int, object)          # sid, payload
    positive_response = Signal(int, object)     # request sid, payload
    negative_response = Signal(int, int)        # request sid, nrc
    request_timeout = Signal(int)               # request sid
    session_changed = Signal(int)
    security_changed = Signal(bool)
    seed_received = Signal(object)
    key_sent = Signal(object)
    s3_updated = Signal(int, int)               # remaining ms, total ms
    telemetry_received = Signal(str, float)
    connection_changed = Signal(bool)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._transport = None
        self._rx = uds.IsoTpReassembler()
        self._queue: deque[bytes] = deque()
        self._pending_sid: int | None = None
        self._tx_frames: list[bytes] = []
        self._auto_unlock = False
        self.session = uds.SESSION_DEFAULT
        self.unlocked = False
        self._s3_deadline: float | None = None

        self._p2_timer = QTimer(self)
        self._p2_timer.setSingleShot(True)
        self._p2_timer.timeout.connect(self._on_p2_timeout)

        self._cf_timer = QTimer(self)
        self._cf_timer.setInterval(5)
        self._cf_timer.timeout.connect(self._send_next_consecutive)

        self._s3_timer = QTimer(self)
        self._s3_timer.setInterval(100)
        self._s3_timer.timeout.connect(self._on_s3_tick)

        self._tester_present_timer = QTimer(self)
        self._tester_present_timer.setInterval(uds.TESTER_PRESENT_PERIOD_MS)
        self._tester_present_timer.timeout.connect(
            lambda: self.send_request(uds.build_tester_present()))

    # -- transport binding ------------------------------------------------
    def set_transport(self, transport) -> None:
        if self._transport is not None:
            try:
                self._transport.frame_received.disconnect(self._on_frame)
                self._transport.connection_changed.disconnect(self._on_connection_changed)
            except (RuntimeError, TypeError):
                pass
        self._transport = transport
        if transport is not None:
            transport.frame_received.connect(self._on_frame)
            transport.connection_changed.connect(self._on_connection_changed)
        self._reset_link_state()

    def is_connected(self) -> bool:
        return self._transport is not None and self._transport.is_open()

    def _on_connection_changed(self, connected: bool) -> None:
        if not connected:
            self._reset_link_state()
        self.connection_changed.emit(connected)

    def _reset_link_state(self) -> None:
        self._queue.clear()
        self._pending_sid = None
        self._tx_frames = []
        self._auto_unlock = False
        self._p2_timer.stop()
        self._cf_timer.stop()
        self._rx.reset()
        self._set_session(uds.SESSION_DEFAULT)
        self._set_security(False)

    # -- public API -------------------------------------------------------
    def send_request(self, payload: bytes) -> bool:
        if not self.is_connected():
            return False
        self._queue.append(bytes(payload))
        self._pump()
        return True

    def send_obd_request(self, pid: int) -> None:
        if self.is_connected():
            self._transport.send_frame(uds.FUNCTIONAL_ID,
                                       uds.isotp_segment(uds.build_obd_request(pid))[0])

    def unlock(self) -> bool:
        """Full Security Access workflow: seed request + automatic key."""
        self._auto_unlock = True
        return self.send_request(uds.build_security_seed_request())

    def set_tester_present(self, enabled: bool) -> None:
        if enabled:
            self._tester_present_timer.start()
            self.send_request(uds.build_tester_present())
        else:
            self._tester_present_timer.stop()

    # -- request pipeline -------------------------------------------------
    def _pump(self) -> None:
        if self._pending_sid is not None or not self._queue or not self.is_connected():
            return
        payload = self._queue.popleft()
        frames = uds.isotp_segment(payload)
        self._pending_sid = payload[0]
        self._tx_frames = frames[1:]
        self.request_sent.emit(payload[0], payload)
        self._transport.send_frame(uds.REQUEST_ID, frames[0])
        self._touch_s3()
        suppressed = payload[0] == uds.SID_TESTER_PRESENT and len(payload) > 1 and payload[1] & 0x80
        if suppressed:
            self._finish()
        else:
            self._p2_timer.start(uds.P2_TIMEOUT_MS)

    def _finish(self) -> None:
        self._p2_timer.stop()
        self._pending_sid = None
        QTimer.singleShot(0, self._pump)

    def _on_p2_timeout(self) -> None:
        sid = self._pending_sid
        self._tx_frames = []
        self._cf_timer.stop()
        self._auto_unlock = False
        self._rx.reset()
        self._finish()
        if sid is not None:
            self.request_timeout.emit(sid)

    def _send_next_consecutive(self) -> None:
        if not self._tx_frames or not self.is_connected():
            self._cf_timer.stop()
            return
        self._transport.send_frame(uds.REQUEST_ID, self._tx_frames.pop(0))
        if not self._tx_frames:
            self._cf_timer.stop()

    # -- response handling ------------------------------------------------
    def _on_frame(self, can_id: int, data: bytes) -> None:
        if can_id != uds.RESPONSE_ID:
            return
        kind, payload = self._rx.feed(bytes(data))
        if kind == "FF":
            self._transport.send_frame(uds.REQUEST_ID, uds.isotp_flow_control())
            if self._pending_sid is not None:
                self._p2_timer.start(uds.P2_TIMEOUT_MS)
            return
        if kind == "FC":
            if self._tx_frames:
                self._cf_timer.start()
            return
        if payload:
            self._handle_payload(payload)

    def _handle_payload(self, p: bytes) -> None:
        if p[0] == 0x41:
            decoded = uds.decode_obd_response(p)
            if decoded:
                self.telemetry_received.emit(*decoded)
            return

        if p[0] == uds.NEGATIVE_RESPONSE:
            if len(p) < 3:
                return
            sid, nrc = p[1], p[2]
            if nrc == uds.NRC_RESPONSE_PENDING:
                self._p2_timer.start(5000)
                return
            if sid == uds.SID_SECURITY_ACCESS:
                self._auto_unlock = False
            if sid == self._pending_sid:
                self._finish()
            self.negative_response.emit(sid, nrc)
            return

        sid = p[0] - uds.POSITIVE_OFFSET
        if sid == self._pending_sid:
            self._finish()

        follow_up = None
        if sid == uds.SID_SESSION_CONTROL and len(p) >= 2:
            self._set_session(p[1])
            if p[1] == uds.SESSION_DEFAULT:
                self._set_security(False)
        elif sid == uds.SID_ECU_RESET:
            self._set_session(uds.SESSION_DEFAULT)
            self._set_security(False)
        elif sid == uds.SID_SECURITY_ACCESS and len(p) >= 2:
            if p[1] == 0x01:
                seed = bytes(p[2:])
                self.seed_received.emit(seed)
                if seed and not any(seed):
                    self._auto_unlock = False
                    self._set_security(True)
                elif self._auto_unlock:
                    self._auto_unlock = False
                    key = uds.compute_security_key(seed)
                    self.key_sent.emit(key)
                    follow_up = uds.build_security_key(key)
            elif p[1] == 0x02:
                self._set_security(True)

        self.positive_response.emit(sid, p)
        if follow_up is not None:
            self.send_request(follow_up)

    # -- session / S3 -----------------------------------------------------
    def _set_session(self, session: int) -> None:
        self.session = session
        if session != uds.SESSION_DEFAULT:
            self._touch_s3()
            self._s3_timer.start()
            self.s3_updated.emit(uds.S3_TIMEOUT_MS, uds.S3_TIMEOUT_MS)
        else:
            self._s3_deadline = None
            self._s3_timer.stop()
            self.s3_updated.emit(0, uds.S3_TIMEOUT_MS)
        self.session_changed.emit(session)

    def _set_security(self, unlocked: bool) -> None:
        self.unlocked = unlocked
        self.security_changed.emit(unlocked)

    def _touch_s3(self) -> None:
        if self.session != uds.SESSION_DEFAULT:
            self._s3_deadline = time.monotonic() + uds.S3_TIMEOUT_MS / 1000.0

    def _on_s3_tick(self) -> None:
        if self._s3_deadline is None:
            return
        remaining = int((self._s3_deadline - time.monotonic()) * 1000)
        if remaining <= 0:
            self._set_session(uds.SESSION_DEFAULT)
            self._set_security(False)
        else:
            self.s3_updated.emit(remaining, uds.S3_TIMEOUT_MS)
