"""UDS (ISO 14229) service builders, ISO-TP (ISO 15765-2) framing helpers,
DTC decoding and OBD-II PID helpers for the FerrisCAN-Diag dashboard.

All code identifiers are English; strings returned for display are Turkish.
"""
from __future__ import annotations

# ---------------------------------------------------------------------------
# CAN identifiers (11-bit, classic OBD/UDS addressing)
# ---------------------------------------------------------------------------
REQUEST_ID = 0x7E0       # Tester -> Node-RX (physical request)
RESPONSE_ID = 0x7E8      # Node-RX -> Tester (physical response)
FUNCTIONAL_ID = 0x7DF    # Tester -> all ECUs (functional / OBD-II)
HEARTBEAT_ID = 0x101     # Node-TX application heartbeat (simulated)
PAD_BYTE = 0xAA

DIAGNOSTIC_IDS = (REQUEST_ID, RESPONSE_ID, FUNCTIONAL_ID)

# ---------------------------------------------------------------------------
# Service identifiers & constants
# ---------------------------------------------------------------------------
SID_SESSION_CONTROL = 0x10
SID_ECU_RESET = 0x11
SID_CLEAR_DTC = 0x14
SID_READ_DTC = 0x19
SID_READ_DID = 0x22
SID_SECURITY_ACCESS = 0x27
SID_WRITE_DID = 0x2E
SID_TESTER_PRESENT = 0x3E
SID_OBD_CURRENT_DATA = 0x01
NEGATIVE_RESPONSE = 0x7F
POSITIVE_OFFSET = 0x40

SESSION_DEFAULT = 0x01
SESSION_EXTENDED = 0x03

RESET_HARD = 0x01

DID_SPEED_LIMIT = 0xF101
DID_VIN = 0xF190
DID_SW_VERSION = 0xF195

NRC_SECURITY_DENIED = 0x33
NRC_RESPONSE_PENDING = 0x78

S3_TIMEOUT_MS = 5000
P2_TIMEOUT_MS = 1500
TESTER_PRESENT_PERIOD_MS = 2000

SERVICE_NAMES = {
    SID_OBD_CURRENT_DATA: "OBD Canlı Veri",
    SID_SESSION_CONTROL: "Oturum Kontrolü",
    SID_ECU_RESET: "ECU Reset",
    SID_CLEAR_DTC: "Arıza Kodlarını Temizle",
    SID_READ_DTC: "Arıza Kodlarını Oku",
    SID_READ_DID: "DID Oku",
    SID_SECURITY_ACCESS: "Güvenlik Erişimi",
    SID_WRITE_DID: "DID Yaz",
    SID_TESTER_PRESENT: "Tester Present",
}

NRC_NAMES = {
    0x10: "Genel Ret",
    0x11: "Servis Desteklenmiyor",
    0x12: "Alt Fonksiyon Desteklenmiyor",
    0x13: "Geçersiz Mesaj Uzunluğu / Formatı",
    0x22: "Koşullar Uygun Değil",
    0x24: "İstek Sırası Hatalı",
    0x31: "İstek Aralık Dışı",
    0x33: "Güvenlik Erişimi Reddedildi",
    0x35: "Geçersiz Anahtar",
    0x36: "Deneme Sayısı Aşıldı",
    0x37: "Gecikme Süresi Dolmadı",
    0x78: "Yanıt Bekleniyor",
    0x7E: "Alt Fonksiyon Bu Oturumda Desteklenmiyor",
    0x7F: "Servis Bu Oturumda Desteklenmiyor",
}

SESSION_NAMES = {SESSION_DEFAULT: "Default", SESSION_EXTENDED: "Extended"}

DID_NAMES = {
    DID_VIN: "VIN",
    DID_SPEED_LIMIT: "Hız Limiti",
    DID_SW_VERSION: "Yazılım Sürümü",
}

DTC_DESCRIPTIONS = {
    "P0217": "Motor Aşırı Sıcaklık (Soğutma Suyu Aşırı Isınma)",
    "P0118": "Soğutma Suyu Sıcaklık Sensörü Yüksek Giriş",
    "P0562": "Sistem Voltajı Düşük",
    "U0100": "Motor Kontrol Modülü ile İletişim Kaybı",
}

# OBD-II mode 01 PIDs used by the telemetry panel: pid -> (key, Turkish name)
OBD_PIDS = {
    0x0C: ("rpm", "Motor Devri"),
    0x0D: ("speed", "Araç Hızı"),
    0x05: ("coolant", "Soğutma Suyu Sıcaklığı"),
    0x42: ("voltage", "Akü Voltajı"),
}


# ---------------------------------------------------------------------------
# Service builders
# ---------------------------------------------------------------------------
def build_session_control(session: int) -> bytes:
    return bytes([SID_SESSION_CONTROL, session & 0xFF])


def build_ecu_reset(reset_type: int = RESET_HARD) -> bytes:
    return bytes([SID_ECU_RESET, reset_type & 0xFF])


def build_tester_present(suppress_response: bool = False) -> bytes:
    return bytes([SID_TESTER_PRESENT, 0x80 if suppress_response else 0x00])


def build_security_seed_request(level: int = 0x01) -> bytes:
    return bytes([SID_SECURITY_ACCESS, level])


def build_security_key(key: bytes, level: int = 0x01) -> bytes:
    return bytes([SID_SECURITY_ACCESS, level + 1]) + bytes(key)


def build_read_did(did: int) -> bytes:
    return bytes([SID_READ_DID, (did >> 8) & 0xFF, did & 0xFF])


def build_write_did(did: int, data: bytes) -> bytes:
    return bytes([SID_WRITE_DID, (did >> 8) & 0xFF, did & 0xFF]) + bytes(data)


def build_read_dtc_by_status(status_mask: int = 0xFF) -> bytes:
    return bytes([SID_READ_DTC, 0x02, status_mask & 0xFF])


def build_clear_dtc(group: int = 0xFFFFFF) -> bytes:
    return bytes([SID_CLEAR_DTC, (group >> 16) & 0xFF, (group >> 8) & 0xFF, group & 0xFF])


def build_obd_request(pid: int) -> bytes:
    return bytes([SID_OBD_CURRENT_DATA, pid & 0xFF])


def compute_security_key(seed: bytes) -> bytes:
    """Seed/key algorithm shared with the Node-RX firmware (XOR 0x5A per byte)."""
    return bytes(b ^ 0x5A for b in seed)


# ---------------------------------------------------------------------------
# DTC helpers
# ---------------------------------------------------------------------------
def decode_dtc(high: int, mid: int) -> str:
    """Convert the first two DTC bytes into SAE J2012 notation (e.g. P0217)."""
    letter = "PCBU"[(high >> 6) & 0x03]
    return f"{letter}{(high >> 4) & 0x03}{high & 0x0F:X}{mid:02X}"


def encode_dtc(code: str, failure_type: int = 0x00) -> bytes:
    letter_bits = "PCBU".index(code[0].upper()) << 6
    high = letter_bits | (int(code[1], 16) << 4) | int(code[2], 16)
    return bytes([high, int(code[3:5], 16), failure_type])


def describe_dtc_status(status: int) -> str:
    flags = []
    if status & 0x01:
        flags.append("Aktif")
    if status & 0x04:
        flags.append("Beklemede")
    if status & 0x08:
        flags.append("Onaylı")
    if status & 0x80:
        flags.append("Arıza Lambası")
    return " · ".join(flags) if flags else "Pasif"


def parse_dtc_response(payload: bytes) -> list[dict]:
    """Parse a 0x59 0x02 response into a list of DTC records."""
    records = []
    if len(payload) < 3 or payload[0] != SID_READ_DTC + POSITIVE_OFFSET:
        return records
    body = payload[3:]
    for i in range(0, len(body) - 3, 4):
        high, mid, ftb, status = body[i:i + 4]
        code = decode_dtc(high, mid)
        records.append({
            "code": code,
            "status": status,
            "status_text": describe_dtc_status(status),
            "description": DTC_DESCRIPTIONS.get(code, "Tanımsız arıza kodu"),
            "raw": bytes(body[i:i + 4]).hex(" ").upper(),
        })
    return records


# ---------------------------------------------------------------------------
# OBD-II helpers
# ---------------------------------------------------------------------------
def encode_obd_value(pid: int, value: float) -> bytes:
    if pid == 0x0C:
        raw = max(0, min(0xFFFF, int(value * 4)))
        return raw.to_bytes(2, "big")
    if pid == 0x0D:
        return bytes([max(0, min(255, int(value)))])
    if pid == 0x05:
        return bytes([max(0, min(255, int(value + 40)))])
    if pid == 0x42:
        raw = max(0, min(0xFFFF, int(value * 1000)))
        return raw.to_bytes(2, "big")
    return b""


def decode_obd_response(payload: bytes):
    """Decode a mode 0x41 response. Returns (key, value) or None."""
    if len(payload) < 3 or payload[0] != 0x41 or payload[1] not in OBD_PIDS:
        return None
    pid = payload[1]
    a = payload[2]
    b = payload[3] if len(payload) > 3 else 0
    key = OBD_PIDS[pid][0]
    if pid == 0x0C:
        return key, ((a << 8) | b) / 4.0
    if pid == 0x0D:
        return key, float(a)
    if pid == 0x05:
        return key, float(a - 40)
    if pid == 0x42:
        return key, ((a << 8) | b) / 1000.0
    return None


# ---------------------------------------------------------------------------
# ISO-TP framing
# ---------------------------------------------------------------------------
def pad_frame(data: bytes) -> bytes:
    data = bytes(data[:8])
    return data + bytes([PAD_BYTE]) * (8 - len(data))


def isotp_segment(payload: bytes) -> list[bytes]:
    """Split a UDS payload into padded 8-byte ISO-TP CAN frames."""
    payload = bytes(payload)
    length = len(payload)
    if length <= 7:
        return [pad_frame(bytes([length]) + payload)]
    frames = [pad_frame(bytes([0x10 | ((length >> 8) & 0x0F), length & 0xFF]) + payload[:6])]
    seq = 1
    for offset in range(6, length, 7):
        frames.append(pad_frame(bytes([0x20 | seq]) + payload[offset:offset + 7]))
        seq = (seq + 1) & 0x0F
    return frames


def isotp_flow_control(flow_status: int = 0, block_size: int = 0, st_min: int = 0) -> bytes:
    return pad_frame(bytes([0x30 | (flow_status & 0x0F), block_size, st_min]))


class IsoTpReassembler:
    """Reassembles ISO-TP frames into complete UDS payloads.

    feed() returns (frame_kind, payload_or_None) where frame_kind is one of
    "SF", "FF", "CF", "FC" or "INVALID".
    """

    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self._buffer = bytearray()
        self._expected = 0
        self._next_seq = 1

    def feed(self, data: bytes):
        if not data:
            return "INVALID", None
        pci = data[0] >> 4
        if pci == 0x0:
            length = data[0] & 0x0F
            if length == 0 or length > len(data) - 1:
                return "INVALID", None
            self.reset()
            return "SF", bytes(data[1:1 + length])
        if pci == 0x1:
            if len(data) < 8:
                return "INVALID", None
            self._expected = ((data[0] & 0x0F) << 8) | data[1]
            self._buffer = bytearray(data[2:8])
            self._next_seq = 1
            return "FF", None
        if pci == 0x2:
            if not self._expected:
                return "INVALID", None
            seq = data[0] & 0x0F
            if seq != self._next_seq:
                self.reset()
                return "INVALID", None
            self._next_seq = (seq + 1) & 0x0F
            self._buffer.extend(data[1:8])
            if len(self._buffer) >= self._expected:
                payload = bytes(self._buffer[:self._expected])
                self.reset()
                return "CF", payload
            return "CF", None
        if pci == 0x3:
            return "FC", None
        return "INVALID", None


# ---------------------------------------------------------------------------
# Human readable (Turkish) descriptions for the traffic monitor
# ---------------------------------------------------------------------------
def service_name(sid: int) -> str:
    return SERVICE_NAMES.get(sid, f"Servis 0x{sid:02X}")


def nrc_name(nrc: int) -> str:
    return NRC_NAMES.get(nrc, "Bilinmeyen NRC")


def is_negative_payload(payload: bytes) -> bool:
    return len(payload) >= 3 and payload[0] == NEGATIVE_RESPONSE


def describe_uds(payload: bytes) -> str:
    if not payload:
        return ""
    sid = payload[0]
    if sid == NEGATIVE_RESPONSE and len(payload) >= 3:
        return f"NRC 0x{payload[2]:02X}: {service_name(payload[1])} → {nrc_name(payload[2])}"
    if sid == 0x41 and len(payload) >= 2:
        pid_name = OBD_PIDS.get(payload[1], ("", f"PID 0x{payload[1]:02X}"))[1]
        return f"OBD Yanıt: {pid_name}"
    if sid == SID_OBD_CURRENT_DATA and len(payload) >= 2:
        pid_name = OBD_PIDS.get(payload[1], ("", f"PID 0x{payload[1]:02X}"))[1]
        return f"OBD İstek: {pid_name}"

    positive = sid >= POSITIVE_OFFSET and (sid - POSITIVE_OFFSET) in SERVICE_NAMES
    base = sid - POSITIVE_OFFSET if positive else sid
    prefix = "Olumlu Yanıt" if positive else "İstek"
    detail = ""
    sub = payload[1] if len(payload) > 1 else None

    if base == SID_SESSION_CONTROL and sub is not None:
        detail = f"{SESSION_NAMES.get(sub & 0x7F, f'0x{sub:02X}')} Oturum"
    elif base == SID_ECU_RESET and sub is not None:
        detail = "Hard Reset" if sub == RESET_HARD else f"Tip 0x{sub:02X}"
    elif base == SID_SECURITY_ACCESS and sub is not None:
        if sub % 2 == 1:
            detail = "Seed" if positive else "Seed İsteği"
        else:
            detail = "Kilit Açıldı" if positive else "Anahtar Gönderimi"
    elif base in (SID_READ_DID, SID_WRITE_DID) and len(payload) >= 3:
        did = (payload[1] << 8) | payload[2]
        detail = f"0x{did:04X} {DID_NAMES.get(did, '')}".strip()
    elif base == SID_READ_DTC and positive and len(payload) >= 3:
        detail = f"{max(0, (len(payload) - 3) // 4)} kayıt"
    elif base == SID_TESTER_PRESENT and sub is not None and sub & 0x80:
        detail = "Yanıt Bastırılmış"

    text = f"{prefix}: {service_name(base)}"
    return f"{text} — {detail}" if detail else text


def describe_frame(can_id: int, data: bytes) -> str:
    if can_id == HEARTBEAT_ID:
        return f"Node-TX Heartbeat (sayaç {data[0] if data else 0})"
    if can_id not in DIAGNOSTIC_IDS or not data:
        return "Uygulama Çerçevesi"
    pci = data[0] >> 4
    if pci == 0x0:
        length = data[0] & 0x0F
        return describe_uds(bytes(data[1:1 + length]))
    if pci == 0x1:
        length = ((data[0] & 0x0F) << 8) | data[1]
        return f"[İlk Çerçeve · {length} bayt] {describe_uds(bytes(data[2:8]))}"
    if pci == 0x2:
        return f"[Ardışık Çerçeve #{data[0] & 0x0F}]"
    if pci == 0x3:
        status = {0: "Devam Et", 1: "Bekle", 2: "Taşma"}.get(data[0] & 0x0F, "?")
        return f"[Akış Kontrolü · {status} · BS={data[1]} STmin={data[2]}ms]"
    return "Geçersiz ISO-TP çerçevesi"


def frame_is_negative(can_id: int, data: bytes) -> bool:
    return (can_id == RESPONSE_ID and len(data) >= 4
            and (data[0] >> 4) == 0 and data[1] == NEGATIVE_RESPONSE)