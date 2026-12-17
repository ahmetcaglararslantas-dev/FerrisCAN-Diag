"""Tab 1 — UDS diagnostics panel."""
from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QAbstractItemView, QGridLayout, QHBoxLayout, QHeaderView,
                               QLabel, QLineEdit, QMessageBox, QPlainTextEdit, QPushButton,
                               QScrollArea, QSpinBox, QTableWidget, QTableWidgetItem,
                               QVBoxLayout, QWidget)

from core import uds_protocol as uds
from ui import theme
from ui.widgets import make_card


def _button(text: str, variant: str = "", tooltip: str = "") -> QPushButton:
    button = QPushButton(text)
    button.setCursor(Qt.PointingHandCursor)
    if variant:
        button.setProperty("variant", variant)
    if tooltip:
        button.setToolTip(tooltip)
    return button


class UdsPanel(QWidget):
    def __init__(self, client, parent=None):
        super().__init__(parent)
        self.client = client
        self._write_buttons: list[QPushButton] = []
        self._build_ui()
        self._connect_client()
        self._on_security_changed(False)
        self._on_session_changed(uds.SESSION_DEFAULT)
        self.set_connected(False)

    # -- layout -----------------------------------------------------------
    def _build_ui(self) -> None:
        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.NoFrame)
        content = QWidget()
        grid = QGridLayout(content)
        grid.setContentsMargins(2, 12, 6, 6)
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(12)

        grid.addWidget(self._build_session_card(), 0, 0)
        grid.addWidget(self._build_security_card(), 0, 1)
        grid.addWidget(self._build_ecu_card(), 0, 2)
        grid.addWidget(self._build_did_card(), 1, 0, 1, 2)
        grid.addWidget(self._build_log_card(), 1, 2, 2, 1)
        grid.addWidget(self._build_dtc_card(), 2, 0, 1, 2)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        grid.setColumnStretch(2, 1)
        scroll.setWidget(content)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(scroll)

    def _build_session_card(self):
        card, body = make_card("Oturum Kontrolü", "0x10 · 0x3E",
                               "Extended oturum, S3 süresi içinde istek gelmezse otomatik olarak Default'a döner.")
        row = QHBoxLayout()
        self.btn_default = _button("Default (0x01)", tooltip="Varsayılan teşhis oturumuna geç")
        self.btn_extended = _button("Extended (0x03)", "primary", "Genişletilmiş teşhis oturumuna geç")
        self.btn_default.clicked.connect(
            lambda: self.client.send_request(uds.build_session_control(uds.SESSION_DEFAULT)))
        self.btn_extended.clicked.connect(
            lambda: self.client.send_request(uds.build_session_control(uds.SESSION_EXTENDED)))
        row.addWidget(self.btn_default)
        row.addWidget(self.btn_extended)
        body.addLayout(row)

        self.btn_tester_present = _button("Tester Present: KAPALI", "ghost",
                                          "Her 2 saniyede bir 0x3E göndererek oturumu canlı tutar")
        self.btn_tester_present.setCheckable(True)
        self.btn_tester_present.toggled.connect(self._on_tester_present_toggled)
        body.addWidget(self.btn_tester_present)

        status = QHBoxLayout()
        label = QLabel("Aktif oturum")
        label.setObjectName("Muted")
        self.lbl_session = QLabel("Default")
        self.lbl_session.setObjectName("ValueTone")
        self.lbl_session.setFont(theme.sans_font(10.5, True))
        status.addWidget(label)
        status.addStretch(1)
        status.addWidget(self.lbl_session)
        body.addLayout(status)
        body.addStretch(1)
        return card

    def _build_security_card(self):
        card, body = make_card("Güvenlik Erişimi", "0x27",
                               "Seed isteği ve anahtar doğrulaması. Extended oturum gereklidir.")
        grid = QGridLayout()
        grid.setHorizontalSpacing(8)
        grid.setVerticalSpacing(6)
        for row, text in enumerate(("Seed", "Anahtar")):
            label = QLabel(text)
            label.setObjectName("Muted")
            grid.addWidget(label, row, 0)
        self.lbl_seed = QLabel("— —")
        self.lbl_seed.setObjectName("MonoValue")
        self.lbl_key = QLabel("— —")
        self.lbl_key.setObjectName("MonoValue")
        grid.addWidget(self.lbl_seed, 0, 1)
        grid.addWidget(self.lbl_key, 1, 1)
        grid.setColumnStretch(1, 1)
        body.addLayout(grid)

        row = QHBoxLayout()
        self.btn_seed = _button("Seed İste", tooltip="0x27 0x01 — ECU'dan seed iste")
        self.btn_seed.clicked.connect(
            lambda: self.client.send_request(uds.build_security_seed_request()))
        self.btn_unlock = _button("Güvenlik Kilidini Aç", "primary",
                                  "Seed iste, anahtarı hesapla ve 0x27 0x02 ile gönder")
        self.btn_unlock.clicked.connect(self.client.unlock)
        row.addWidget(self.btn_seed)
        row.addWidget(self.btn_unlock, 1)
        body.addLayout(row)

        status = QHBoxLayout()
        label = QLabel("Kilit durumu")
        label.setObjectName("Muted")
        self.lbl_lock = QLabel("KİLİTLİ")
        self.lbl_lock.setObjectName("Badge")
        status.addWidget(label)
        status.addStretch(1)
        status.addWidget(self.lbl_lock)
        body.addLayout(status)
        body.addStretch(1)
        return card

    def _build_ecu_card(self):
        card, body = make_card("ECU Kontrol", "0x11",
                               "Hard Reset; oturumu Default'a döndürür ve güvenlik kilidini yeniden etkinleştirir.")
        self.btn_reset = _button("ECU Hard Reset", "danger", "0x11 0x01 — ECU'yu yeniden başlat")
        self.btn_reset.setMinimumHeight(38)
        self.btn_reset.clicked.connect(self._on_reset_clicked)
        body.addWidget(self.btn_reset)
        self.btn_sw_version = _button("Yazılım Sürümünü Oku (0xF195)", "ghost")
        self.btn_sw_version.clicked.connect(
            lambda: self.client.send_request(uds.build_read_did(uds.DID_SW_VERSION)))
        body.addWidget(self.btn_sw_version)
        self.lbl_sw_version = QLabel("—")
        self.lbl_sw_version.setObjectName("MonoValue")
        body.addWidget(self.lbl_sw_version)
        body.addStretch(1)
        return card

    def _build_did_card(self):
        card, body = make_card("DID Okuma / Yazma", "0x22 · 0x2E",
                               "Yazma işlemleri için Extended oturum ve açık güvenlik kilidi gereklidir.")
        grid = QGridLayout()
        grid.setHorizontalSpacing(8)
        grid.setVerticalSpacing(8)

        # VIN
        grid.addWidget(self._muted("VIN  ·  0xF190"), 0, 0)
        self.lbl_vin = QLabel("—")
        self.lbl_vin.setObjectName("MonoValue")
        self.lbl_vin.setTextInteractionFlags(Qt.TextSelectableByMouse)
        grid.addWidget(self.lbl_vin, 0, 1, 1, 2)
        btn_vin = _button("Oku", tooltip="0x22 F190 — 17 bayt VIN (çok çerçeveli ISO-TP)")
        btn_vin.clicked.connect(lambda: self.client.send_request(uds.build_read_did(uds.DID_VIN)))
        grid.addWidget(btn_vin, 0, 3)

        # Speed limit
        grid.addWidget(self._muted("Hız Limiti  ·  0xF101"), 1, 0)
        self.lbl_speed_limit = QLabel("—")
        self.lbl_speed_limit.setObjectName("MonoValue")
        grid.addWidget(self.lbl_speed_limit, 1, 1)
        self.spin_speed = QSpinBox()
        self.spin_speed.setObjectName("MonoInput")
        self.spin_speed.setRange(30, 250)
        self.spin_speed.setValue(130)
        self.spin_speed.setSuffix(" km/h")
        self.spin_speed.setToolTip("Yeni hız limiti (30–250 km/h)")
        grid.addWidget(self.spin_speed, 1, 2)
        speed_buttons = QHBoxLayout()
        btn_speed_read = _button("Oku")
        btn_speed_read.clicked.connect(
            lambda: self.client.send_request(uds.build_read_did(uds.DID_SPEED_LIMIT)))
        self.btn_speed_write = _button("Yaz")
        self.btn_speed_write.clicked.connect(self._on_write_speed)
        speed_buttons.addWidget(btn_speed_read)
        speed_buttons.addWidget(self.btn_speed_write)
        grid.addLayout(speed_buttons, 1, 3)

        # Custom DID
        grid.addWidget(self._muted("Özel DID"), 2, 0)
        self.edit_did = QLineEdit()
        self.edit_did.setObjectName("MonoInput")
        self.edit_did.setPlaceholderText("DID (örn. F195)")
        self.edit_did.setMaxLength(4)
        grid.addWidget(self.edit_did, 2, 1)
        self.edit_did_data = QLineEdit()
        self.edit_did_data.setObjectName("MonoInput")
        self.edit_did_data.setPlaceholderText("Yazılacak veri (hex)")
        grid.addWidget(self.edit_did_data, 2, 2)
        custom_buttons = QHBoxLayout()
        btn_custom_read = _button("Oku")
        btn_custom_read.clicked.connect(self._on_custom_read)
        self.btn_custom_write = _button("Yaz")
        self.btn_custom_write.clicked.connect(self._on_custom_write)
        custom_buttons.addWidget(btn_custom_read)
        custom_buttons.addWidget(self.btn_custom_write)
        grid.addLayout(custom_buttons, 2, 3)

        self.lbl_custom_result = QLabel("—")
        self.lbl_custom_result.setObjectName("MonoValue")
        self.lbl_custom_result.setTextInteractionFlags(Qt.TextSelectableByMouse)
        grid.addWidget(self._muted("Sonuç"), 3, 0)
        grid.addWidget(self.lbl_custom_result, 3, 1, 1, 3)

        grid.setColumnStretch(1, 2)
        grid.setColumnStretch(2, 1)
        body.addLayout(grid)
        self._write_buttons = [self.btn_speed_write, self.btn_custom_write]
        return card

    def _build_dtc_card(self):
        card, body = make_card("Arıza Kodları", "0x19 · 0x14",
                               "reportDTCByStatusMask (0x19 0x02, maske 0xFF) ve tüm grupları temizleme (0x14 FFFFFF).")
        self.dtc_table = QTableWidget(0, 4)
        self.dtc_table.setHorizontalHeaderLabels(["Kod", "Durum", "Açıklama", "Ham Veri"])
        self.dtc_table.verticalHeader().setVisible(False)
        self.dtc_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.dtc_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.dtc_table.setAlternatingRowColors(True)
        self.dtc_table.setMinimumHeight(110)
        header = self.dtc_table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(2, QHeaderView.Stretch)
        header.setSectionResizeMode(3, QHeaderView.ResizeToContents)
        body.addWidget(self.dtc_table)

        row = QHBoxLayout()
        self.lbl_dtc_summary = QLabel("Henüz okunmadı")
        self.lbl_dtc_summary.setObjectName("Muted")
        row.addWidget(self.lbl_dtc_summary)
        row.addStretch(1)
        btn_read = _button("Arızaları Oku", "primary")
        btn_read.clicked.connect(lambda: self.client.send_request(uds.build_read_dtc_by_status()))
        btn_clear = _button("Arızaları Temizle", "danger")
        btn_clear.clicked.connect(self._on_clear_dtc)
        row.addWidget(btn_read)
        row.addWidget(btn_clear)
        body.addLayout(row)
        return card

    def _build_log_card(self):
        card, body = make_card("İşlem Günlüğü", "UDS",
                               "İstek / yanıt sonuçları ve negatif yanıt kodları (NRC).")
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMaximumBlockCount(800)
        body.addWidget(self.log, 1)
        btn_clear = _button("Günlüğü Temizle", "ghost")
        btn_clear.clicked.connect(self.log.clear)
        body.addWidget(btn_clear, 0, Qt.AlignRight)
        return card

    @staticmethod
    def _muted(text: str) -> QLabel:
        label = QLabel(text)
        label.setObjectName("Muted")
        return label

    # -- client wiring ----------------------------------------------------
    def _connect_client(self) -> None:
        c = self.client
        c.request_sent.connect(self._on_request_sent)
        c.positive_response.connect(self._on_positive)
        c.negative_response.connect(self._on_negative)
        c.request_timeout.connect(self._on_timeout)
        c.session_changed.connect(self._on_session_changed)
        c.security_changed.connect(self._on_security_changed)
        c.seed_received.connect(lambda seed: self.lbl_seed.setText(seed.hex(" ").upper() or "—"))
        c.key_sent.connect(lambda key: self.lbl_key.setText(key.hex(" ").upper()))
        c.connection_changed.connect(self.set_connected)

    def set_connected(self, connected: bool) -> None:
        self.setEnabled(True)
        for widget in self.findChildren(QPushButton):
            if widget.text() != "Günlüğü Temizle":
                widget.setEnabled(connected)
        if not connected and self.btn_tester_present.isChecked():
            self.btn_tester_present.setChecked(False)

    # -- logging ----------------------------------------------------------
    def _log(self, text: str, tone: str = "neutral") -> None:
        color = {"neutral": theme.TEXT_SECONDARY, "cyan": theme.CYAN, "emerald": theme.EMERALD,
                 "amber": theme.AMBER, "crimson": theme.CRIMSON}[tone]
        stamp = datetime.now().strftime("%H:%M:%S.%f")[:-3]
        safe = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        self.log.appendHtml(f'<span style="color:{theme.TEXT_MUTED}">{stamp}</span>&nbsp;&nbsp;'
                            f'<span style="color:{color}">{safe}</span>')

    def _on_request_sent(self, sid: int, payload: bytes) -> None:
        if sid == uds.SID_TESTER_PRESENT:
            return
        self._log(f"→ {payload.hex(' ').upper()}   {uds.describe_uds(payload)}", "cyan")

    def _on_positive(self, sid: int, p: bytes) -> None:
        if sid == uds.SID_TESTER_PRESENT:
            return
        if sid == uds.SID_SESSION_CONTROL:
            self._log(f"✓ Oturum değişti: {uds.SESSION_NAMES.get(p[1], hex(p[1]))}", "emerald")
        elif sid == uds.SID_SECURITY_ACCESS:
            if p[1] == 0x01:
                seed = bytes(p[2:])
                if not any(seed):
                    self._log("✓ Güvenlik kilidi zaten açık (seed = 00 00)", "emerald")
                else:
                    self._log(f"✓ Seed alındı: {seed.hex(' ').upper()}", "emerald")
            else:
                self._log("✓ Anahtar doğrulandı — güvenlik kilidi AÇIK", "emerald")
        elif sid == uds.SID_READ_DID and len(p) >= 3:
            self._handle_did_read((p[1] << 8) | p[2], bytes(p[3:]))
        elif sid == uds.SID_WRITE_DID and len(p) >= 3:
            did = (p[1] << 8) | p[2]
            self._log(f"✓ DID 0x{did:04X} başarıyla yazıldı", "emerald")
            self.client.send_request(uds.build_read_did(did))
        elif sid == uds.SID_READ_DTC:
            self._populate_dtcs(uds.parse_dtc_response(p))
        elif sid == uds.SID_CLEAR_DTC:
            self._log("✓ Arıza kodları temizlendi", "emerald")
            self.client.send_request(uds.build_read_dtc_by_status())
        elif sid == uds.SID_ECU_RESET:
            self._log("✓ ECU Hard Reset gerçekleştirildi — oturum Default, güvenlik KİLİTLİ", "amber")
            self.lbl_seed.setText("— —")
            self.lbl_key.setText("— —")

    def _handle_did_read(self, did: int, data: bytes) -> None:
        ascii_text = "".join(chr(b) if 32 <= b < 127 else "." for b in data)
        if did == uds.DID_VIN:
            self.lbl_vin.setText(ascii_text)
            self._log(f"✓ VIN okundu ({len(data)} bayt): {ascii_text}", "emerald")
        elif did == uds.DID_SPEED_LIMIT and data:
            self.lbl_speed_limit.setText(f"{data[0]} km/h")
            self._log(f"✓ Hız limiti: {data[0]} km/h", "emerald")
        elif did == uds.DID_SW_VERSION:
            self.lbl_sw_version.setText(ascii_text)
            self._log(f"✓ Yazılım sürümü: {ascii_text}", "emerald")
        else:
            self._log(f"✓ DID 0x{did:04X}: {data.hex(' ').upper()}", "emerald")
        if self.edit_did.text().strip().upper() == f"{did:04X}":
            self.lbl_custom_result.setText(f"{data.hex(' ').upper()}   |   {ascii_text}")

    def _populate_dtcs(self, records: list[dict]) -> None:
        self.dtc_table.setRowCount(len(records))
        for row, rec in enumerate(records):
            items = [
                QTableWidgetItem(rec["code"]),
                QTableWidgetItem(rec["status_text"]),
                QTableWidgetItem(rec["description"]),
                QTableWidgetItem(rec["raw"]),
            ]
            items[0].setFont(theme.mono_font(10, True))
            items[0].setForeground(theme.qcolor(theme.CRIMSON if rec["status"] & 0x01 else theme.AMBER))
            items[3].setFont(theme.mono_font(9))
            items[3].setForeground(theme.qcolor(theme.TEXT_SECONDARY))
            for col, item in enumerate(items):
                self.dtc_table.setItem(row, col, item)
        if records:
            self.lbl_dtc_summary.setText(f"{len(records)} arıza kodu bulundu")
            self._log(f"⚠ {len(records)} arıza kodu: " + ", ".join(r["code"] for r in records), "crimson")
        else:
            self.lbl_dtc_summary.setText("Kayıtlı arıza kodu yok")
            self._log("✓ Kayıtlı arıza kodu yok", "emerald")

    def _on_negative(self, sid: int, nrc: int) -> None:
        self._log(f"✗ {uds.service_name(sid)} reddedildi — NRC 0x{nrc:02X}: {uds.nrc_name(nrc)}", "crimson")
        if sid == uds.SID_SECURITY_ACCESS:
            self.lbl_key.setText("— —")

    def _on_timeout(self, sid: int) -> None:
        self._log(f"⏱ {uds.service_name(sid)}: yanıt zaman aşımı (P2)", "amber")

    # -- state reflection -------------------------------------------------
    def _on_session_changed(self, session: int) -> None:
        extended = session == uds.SESSION_EXTENDED
        self.lbl_session.setText(uds.SESSION_NAMES.get(session, f"0x{session:02X}"))
        theme.set_tone(self.lbl_session, "cyan" if extended else "neutral")

    def _on_security_changed(self, unlocked: bool) -> None:
        self.lbl_lock.setText("AÇIK" if unlocked else "KİLİTLİ")
        theme.set_tone(self.lbl_lock, "emerald" if unlocked else "crimson")
        for button in self._write_buttons:
            button.setText("Yaz" if unlocked else "🔒 Yaz")
            button.setProperty("locked", "false" if unlocked else "true")
            button.setToolTip("0x2E — DID yaz" if unlocked
                              else "Güvenlik kilitli: ECU yazma isteğini NRC 0x33 ile reddeder")
            button.style().unpolish(button)
            button.style().polish(button)

    def _on_tester_present_toggled(self, enabled: bool) -> None:
        self.btn_tester_present.setText("Tester Present: AÇIK" if enabled else "Tester Present: KAPALI")
        self.client.set_tester_present(enabled)

    # -- actions ----------------------------------------------------------
    def _confirm_locked_write(self) -> bool:
        if self.client.unlocked:
            return True
        answer = QMessageBox.question(
            self, "Güvenlik Kilitli",
            "Güvenlik erişimi kilitli. ECU bu yazma isteğini NRC 0x33 "
            "(Güvenlik Erişimi Reddedildi) ile reddedecektir.\n\nYine de gönderilsin mi?",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        return answer == QMessageBox.Yes

    def _on_write_speed(self) -> None:
        if self._confirm_locked_write():
            self.client.send_request(uds.build_write_did(uds.DID_SPEED_LIMIT,
                                                         bytes([self.spin_speed.value()])))

    def _parse_did(self):
        text = self.edit_did.text().strip()
        try:
            did = int(text, 16)
            if not 0 <= did <= 0xFFFF:
                raise ValueError
            return did
        except ValueError:
            self._log("✗ Geçersiz DID — 4 haneli hex girin (örn. F190)", "amber")
            return None

    def _on_custom_read(self) -> None:
        did = self._parse_did()
        if did is not None:
            self.lbl_custom_result.setText("…")
            self.client.send_request(uds.build_read_did(did))

    def _on_custom_write(self) -> None:
        did = self._parse_did()
        if did is None:
            return
        try:
            data = bytes.fromhex(self.edit_did_data.text().replace(" ", ""))
        except ValueError:
            self._log("✗ Geçersiz hex veri", "amber")
            return
        if not data:
            self._log("✗ Yazılacak veri boş", "amber")
            return
        if self._confirm_locked_write():
            self.client.send_request(uds.build_write_did(did, data))

    def _on_clear_dtc(self) -> None:
        answer = QMessageBox.question(self, "Arızaları Temizle",
                                      "Tüm arıza kodları ECU hafızasından silinecek. Devam edilsin mi?",
                                      QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        if answer == QMessageBox.Yes:
            self.client.send_request(uds.build_clear_dtc())

    def _on_reset_clicked(self) -> None:
        answer = QMessageBox.question(self, "ECU Hard Reset",
                                      "ECU yeniden başlatılacak. Oturum ve güvenlik durumu sıfırlanacak.\n\n"
                                      "Devam edilsin mi?",
                                      QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        if answer == QMessageBox.Yes:
            self.client.send_request(uds.build_ecu_reset())
