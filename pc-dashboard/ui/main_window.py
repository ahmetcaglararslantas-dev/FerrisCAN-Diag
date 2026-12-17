"""Main application window with the top connection & status bar."""
from __future__ import annotations

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (QButtonGroup, QComboBox, QFrame, QHBoxLayout, QLabel,
                               QMainWindow, QProgressBar, QPushButton, QSizePolicy, QSplitter,
                               QTabWidget,
                               QVBoxLayout, QWidget)

from core import uds_protocol as uds
from core.transport import MockTransport, SerialTransport, list_serial_ports
from core.uds_client import UdsClient
from ui import theme
from ui.widgets.can_monitor import CanMonitor
from ui.widgets.telemetry_panel import TelemetryPanel
from ui.widgets.uds_panel import UdsPanel

MODE_MOCK = "mock"
MODE_SERIAL = "serial"
BAUD_RATES = ["9600", "19200", "38400", "57600", "115200", "230400", "460800", "921600"]


def _divider() -> QFrame:
    line = QFrame()
    line.setObjectName("VDivider")
    line.setFixedHeight(30)
    return line


def _field_label(text: str) -> QLabel:
    label = QLabel(text)
    label.setObjectName("FieldLabel")
    return label


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("FerrisCAN-Diag · Teşhis Paneli")
        self.resize(1480, 940)
        self.setMinimumSize(1180, 760)

        self.client = UdsClient(self)
        self.transport = None
        self.mode = MODE_MOCK

        root = QWidget()
        root.setObjectName("Root")
        root_layout = QVBoxLayout(root)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)
        root_layout.addWidget(self._build_top_bar())

        workspace = QWidget()
        ws_layout = QVBoxLayout(workspace)
        ws_layout.setContentsMargins(14, 6, 14, 12)
        splitter = QSplitter(Qt.Vertical)
        splitter.setChildrenCollapsible(False)

        self.tabs = QTabWidget()
        self.uds_panel = UdsPanel(self.client)
        self.telemetry_panel = TelemetryPanel(self.client)
        self.tabs.addTab(self.uds_panel, "UDS Teşhis")
        self.tabs.addTab(self.telemetry_panel, "OBD-II Canlı Veri")
        self.tabs.currentChanged.connect(self._on_tab_changed)
        self.monitor = CanMonitor()
        splitter.addWidget(self.tabs)
        splitter.addWidget(self.monitor)
        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 2)
        splitter.setSizes([560, 330])
        ws_layout.addWidget(splitter)
        root_layout.addWidget(workspace, 1)
        self.setCentralWidget(root)

        self.status_message = QLabel("Hazır")
        self.statusBar().addWidget(self.status_message, 1)
        ids = QLabel(f"İstek 0x{uds.REQUEST_ID:03X}  ·  Yanıt 0x{uds.RESPONSE_ID:03X}  ·  "
                     f"Fonksiyonel 0x{uds.FUNCTIONAL_ID:03X}  ·  S3 {uds.S3_TIMEOUT_MS // 1000} s")
        ids.setFont(theme.mono_font(8.5))
        self.statusBar().addPermanentWidget(ids)

        self.client.session_changed.connect(self._on_session_changed)
        self.client.security_changed.connect(self._on_security_changed)
        self.client.s3_updated.connect(self._on_s3_updated)

        self._port_timer = QTimer(self)
        self._port_timer.setInterval(2000)
        self._port_timer.timeout.connect(self._refresh_ports)
        self._port_timer.start()

        self._refresh_ports()
        self._set_mode(MODE_MOCK)
        self._on_session_changed(uds.SESSION_DEFAULT)
        self._on_security_changed(False)
        self._update_connection_ui(False)
        QTimer.singleShot(0, self._connect)  # simulation is ready instantly

    # -- top bar ----------------------------------------------------------
    def _build_top_bar(self) -> QFrame:
        bar = QFrame()
        bar.setObjectName("TopBar")
        layout = QHBoxLayout(bar)
        layout.setContentsMargins(18, 10, 18, 10)
        layout.setSpacing(8)

        brand_box = QVBoxLayout()
        brand_box.setSpacing(0)
        brand_row = QHBoxLayout()
        brand_row.setSpacing(0)
        b1 = QLabel("FerrisCAN")
        b1.setObjectName("Brand")
        b2 = QLabel("-Diag")
        b2.setObjectName("BrandAccent")
        brand_row.addWidget(b1)
        brand_row.addWidget(b2)
        brand_box.addLayout(brand_row)
        sub = QLabel("UDS · ISO-TP · OBD-II")
        sub.setObjectName("BrandSub")
        brand_box.addWidget(sub)
        layout.addLayout(brand_box)
        layout.addSpacing(8)
        layout.addWidget(_divider())

        # Mode segmented control
        segmented = QFrame()
        segmented.setObjectName("Segmented")
        seg_layout = QHBoxLayout(segmented)
        seg_layout.setContentsMargins(3, 3, 3, 3)
        seg_layout.setSpacing(2)
        self.btn_mode_mock = QPushButton("Simülasyon")
        self.btn_mode_serial = QPushButton("Gerçek Donanım")
        self.mode_group = QButtonGroup(self)
        for button, mode, tip in ((self.btn_mode_mock, MODE_MOCK, "Donanımsız ECU simülasyonu"),
                                  (self.btn_mode_serial, MODE_SERIAL, "CP2102 üzerinden STM32 Node-TX köprüsü")):
            button.setObjectName("Segment")
            button.setProperty("mode", mode)
            button.setCheckable(True)
            button.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
            button.setCursor(Qt.PointingHandCursor)
            button.setToolTip(tip)
            self.mode_group.addButton(button)
            seg_layout.addWidget(button)
        self.btn_mode_mock.clicked.connect(lambda: self._request_mode(MODE_MOCK))
        self.btn_mode_serial.clicked.connect(lambda: self._request_mode(MODE_SERIAL))
        layout.addWidget(segmented)

        # Serial settings
        layout.addWidget(_field_label("PORT"))
        self.combo_port = QComboBox()
        self.combo_port.setMinimumWidth(150)
        self.combo_port.setMaximumWidth(210)
        self.combo_port.setToolTip("COM portu (otomatik yenilenir)")
        layout.addWidget(self.combo_port)
        self.btn_refresh = QPushButton("Yenile")
        self.btn_refresh.setProperty("variant", "ghost")
        self.btn_refresh.setToolTip("COM portlarını yenile")
        self.btn_refresh.clicked.connect(self._refresh_ports)
        layout.addWidget(self.btn_refresh)
        layout.addWidget(_field_label("BAUD"))
        self.combo_baud = QComboBox()
        self.combo_baud.addItems(BAUD_RATES)
        self.combo_baud.setCurrentText("115200")
        self.combo_baud.setToolTip("Baud hızı")
        layout.addWidget(self.combo_baud)

        self.btn_connect = QPushButton("Bağlan")
        self.btn_connect.setMinimumWidth(128)
        self.btn_connect.setCursor(Qt.PointingHandCursor)
        self.btn_connect.clicked.connect(self._toggle_connection)
        layout.addWidget(self.btn_connect)

        layout.addStretch(1)
        layout.addWidget(_divider())

        # Status badges
        self.badge_mode = QLabel()
        self.badge_mode.setObjectName("Badge")
        self.badge_mode.setToolTip("Aktif taşıyıcı modu")
        layout.addWidget(self.badge_mode)

        layout.addWidget(_field_label("OTURUM"))
        self.badge_session = QLabel()
        self.badge_session.setObjectName("Badge")
        layout.addWidget(self.badge_session)

        layout.addWidget(_field_label("GÜVENLİK"))
        self.badge_security = QLabel()
        self.badge_security.setObjectName("Badge")
        layout.addWidget(self.badge_security)

        s3_box = QVBoxLayout()
        s3_box.setSpacing(3)
        s3_head = QHBoxLayout()
        s3_head.addWidget(_field_label("S3 ZAMAN AŞIMI"))
        s3_head.addStretch(1)
        self.lbl_s3 = QLabel("—")
        self.lbl_s3.setFont(theme.mono_font(9))
        s3_head.addWidget(self.lbl_s3)
        s3_box.addLayout(s3_head)
        self.s3_bar = QProgressBar()
        self.s3_bar.setObjectName("Meter")
        self.s3_bar.setRange(0, uds.S3_TIMEOUT_MS)
        self.s3_bar.setValue(0)
        self.s3_bar.setFixedWidth(120)
        self.s3_bar.setToolTip("Extended oturumda istek gelmezse ECU Default oturuma döner")
        s3_box.addWidget(self.s3_bar)
        layout.addLayout(s3_box)
        return bar

    # -- mode & connection ------------------------------------------------
    def _request_mode(self, mode: str) -> None:
        if mode == self.mode:
            return
        was_connected = self.transport is not None and self.transport.is_open()
        self._disconnect()
        self._set_mode(mode)
        if was_connected and mode == MODE_MOCK:
            self._connect()

    def _set_mode(self, mode: str) -> None:
        self.mode = mode
        self.btn_mode_mock.setChecked(mode == MODE_MOCK)
        self.btn_mode_serial.setChecked(mode == MODE_SERIAL)
        self._update_connection_ui(self.transport is not None and self.transport.is_open())

    def _toggle_connection(self) -> None:
        if self.transport is not None and self.transport.is_open():
            self._disconnect()
        else:
            self._connect()

    def _connect(self) -> None:
        if self.mode == MODE_MOCK:
            transport = MockTransport(self)
        else:
            port = self.combo_port.currentData()
            transport = SerialTransport(port, int(self.combo_baud.currentText()), self)
        transport.frame_sent.connect(self.monitor.add_tx)
        transport.frame_received.connect(self.monitor.add_rx)
        transport.error_occurred.connect(self._on_transport_error)
        transport.info_message.connect(self._show_status)
        transport.connection_changed.connect(self._update_connection_ui)
        self.transport = transport
        self.client.set_transport(transport)
        if not transport.open():
            self.client.set_transport(None)
            self.transport = None
            transport.deleteLater()
            self._update_connection_ui(False)

    def _disconnect(self) -> None:
        if self.transport is None:
            return
        transport = self.transport
        transport.close()
        self.client.set_transport(None)
        self.transport = None
        transport.deleteLater()
        self._update_connection_ui(False)
        self._show_status("Bağlantı kesildi.")

    def _update_connection_ui(self, connected: bool) -> None:
        connected = bool(connected) and self.transport is not None
        serial_mode = self.mode == MODE_SERIAL
        self.combo_port.setEnabled(serial_mode and not connected)
        self.btn_refresh.setEnabled(serial_mode and not connected)
        self.combo_baud.setEnabled(serial_mode and not connected)
        self.btn_connect.setText("Bağlantıyı Kes" if connected else "Bağlan")
        self.btn_connect.setProperty("variant", "danger" if connected else "primary")
        self.btn_connect.style().unpolish(self.btn_connect)
        self.btn_connect.style().polish(self.btn_connect)

        if not serial_mode:
            self.badge_mode.setText("SİMÜLASYON" if connected else "SİMÜLASYON · KAPALI")
            theme.set_tone(self.badge_mode, "amber" if connected else "neutral")
        else:
            self.badge_mode.setText("DONANIM BAĞLI" if connected else "DONANIM BAĞLI DEĞİL")
            theme.set_tone(self.badge_mode, "emerald" if connected else "neutral")
        self.uds_panel.set_connected(connected)
        self._on_tab_changed(self.tabs.currentIndex())

    def _refresh_ports(self) -> None:
        if self.transport is not None and self.transport.is_open() and self.mode == MODE_SERIAL:
            return
        ports = list_serial_ports()
        current = self.combo_port.currentData()
        existing = [self.combo_port.itemData(i) for i in range(self.combo_port.count())]
        if [p[0] for p in ports] == existing and (ports or self.combo_port.count() == 0):
            return
        self.combo_port.blockSignals(True)
        self.combo_port.clear()
        for device, description in ports:
            self.combo_port.addItem(f"{device} · {description}", device)
        if not ports:
            self.combo_port.addItem("Port bulunamadı", None)
        index = self.combo_port.findData(current)
        if index >= 0:
            self.combo_port.setCurrentIndex(index)
        else:
            for i, (_device, description) in enumerate(ports):
                if "CP210" in description.upper() or "SILICON LABS" in description.upper():
                    self.combo_port.setCurrentIndex(i)
                    break
        self.combo_port.blockSignals(False)

    # -- status reflection ------------------------------------------------
    def _on_session_changed(self, session: int) -> None:
        extended = session == uds.SESSION_EXTENDED
        self.badge_session.setText(uds.SESSION_NAMES.get(session, f"0x{session:02X}").upper())
        theme.set_tone(self.badge_session, "cyan" if extended else "neutral")
        if not extended:
            self.lbl_s3.setText("—")
            self.s3_bar.setValue(0)

    def _on_security_changed(self, unlocked: bool) -> None:
        self.badge_security.setText("AÇIK" if unlocked else "KİLİTLİ")
        theme.set_tone(self.badge_security, "emerald" if unlocked else "crimson")

    def _on_s3_updated(self, remaining: int, total: int) -> None:
        if remaining <= 0:
            self.s3_bar.setValue(0)
            self.lbl_s3.setText("—")
            return
        self.s3_bar.setValue(remaining)
        self.lbl_s3.setText(f"{remaining / 1000:4.1f} s")
        ratio = remaining / total
        theme.set_tone(self.s3_bar, "cyan" if ratio > 0.5 else "amber" if ratio > 0.2 else "crimson")

    def _on_tab_changed(self, index: int) -> None:
        self.telemetry_panel.set_active(self.tabs.widget(index) is self.telemetry_panel)

    def _on_transport_error(self, message: str) -> None:
        self._show_status(f"⚠ {message}", error=True)

    def _show_status(self, message: str, error: bool = False) -> None:
        self.status_message.setText(message)
        self.status_message.setStyleSheet(f"color: {theme.CRIMSON if error else theme.TEXT_SECONDARY};")

    def closeEvent(self, event) -> None:
        self._disconnect()
        super().closeEvent(event)
