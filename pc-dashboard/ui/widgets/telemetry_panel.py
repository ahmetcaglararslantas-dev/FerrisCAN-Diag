"""Tab 2 — OBD-II live telemetry (mode 0x01 polling on 0x7DF)."""
from __future__ import annotations

import time

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (QFrame, QGridLayout, QHBoxLayout, QLabel, QProgressBar,
                               QPushButton, QVBoxLayout, QWidget)

from ui import theme

POLL_INTERVAL_MS = 120

# key -> (title, unit, pid, min, max, decimals, warn, critical)
METRICS = {
    "rpm": ("Motor Devri", "RPM", 0x0C, 0, 7000, 0, 5500, 6500),
    "speed": ("Araç Hızı", "km/h", 0x0D, 0, 240, 0, 130, 180),
    "coolant": ("Soğutma Suyu Sıcaklığı", "°C", 0x05, 40, 130, 1, 105, 110),
    "voltage": ("Akü Voltajı", "V", 0x42, 10, 16, 2, None, None),
}


class TelemetryCard(QFrame):
    def __init__(self, key: str, parent=None):
        super().__init__(parent)
        self.key = key
        title, unit, pid, lo, hi, decimals, warn, crit = METRICS[key]
        self._lo, self._hi, self._decimals, self._warn, self._crit = lo, hi, decimals, warn, crit
        self.setObjectName("Card")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(6)

        header = QHBoxLayout()
        title_label = QLabel(title)
        title_label.setObjectName("CardTitle")
        tag = QLabel(f"PID 0x{pid:02X}")
        tag.setObjectName("CardTag")
        header.addWidget(title_label)
        header.addStretch(1)
        header.addWidget(tag)
        layout.addLayout(header)

        value_row = QHBoxLayout()
        value_row.setSpacing(8)
        self.value_label = QLabel("—")
        self.value_label.setObjectName("BigValue")
        unit_label = QLabel(unit)
        unit_label.setObjectName("Unit")
        value_row.addWidget(self.value_label)
        value_row.addWidget(unit_label, 0, Qt.AlignBottom)
        value_row.addStretch(1)
        layout.addLayout(value_row)

        self.meter = QProgressBar()
        self.meter.setObjectName("Meter")
        self.meter.setRange(0, 1000)
        self.meter.setValue(0)
        theme.set_tone(self.meter, "cyan")
        layout.addWidget(self.meter)

        foot = QHBoxLayout()
        self.range_label = QLabel(f"{lo} – {hi} {unit}")
        self.range_label.setObjectName("Hint")
        self.state_label = QLabel("Veri yok")
        self.state_label.setObjectName("Hint")
        foot.addWidget(self.range_label)
        foot.addStretch(1)
        foot.addWidget(self.state_label)
        layout.addLayout(foot)

        self._min_seen = None
        self._max_seen = None

    def update_value(self, value: float) -> None:
        self.value_label.setText(f"{value:,.{self._decimals}f}".replace(",", "."))
        ratio = (value - self._lo) / (self._hi - self._lo)
        self.meter.setValue(int(max(0.0, min(1.0, ratio)) * 1000))
        self._min_seen = value if self._min_seen is None else min(self._min_seen, value)
        self._max_seen = value if self._max_seen is None else max(self._max_seen, value)
        tone, state = "cyan", "Normal"
        if self.key == "voltage":
            if value < 11.8 or value > 15.0:
                tone, state = "crimson", "Kritik"
            elif value < 12.4 or value > 14.6:
                tone, state = "amber", "Uyarı"
            else:
                tone = "emerald"
        elif self._crit is not None and value >= self._crit:
            tone, state = "crimson", "Kritik"
        elif self._warn is not None and value >= self._warn:
            tone, state = "amber", "Uyarı"
        theme.set_tone(self.meter, tone)
        d = self._decimals
        self.state_label.setText(f"{state}  ·  min {self._min_seen:.{d}f} / maks {self._max_seen:.{d}f}")

    def clear(self) -> None:
        self.value_label.setText("—")
        self.meter.setValue(0)
        self.state_label.setText("Veri yok")
        self._min_seen = self._max_seen = None


class TelemetryPanel(QWidget):
    def __init__(self, client, parent=None):
        super().__init__(parent)
        self.client = client
        self._pids = [m[2] for m in METRICS.values()]
        self._pid_index = 0
        self._active = False
        self._last_update = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(2, 12, 6, 6)
        layout.setSpacing(12)

        bar = QHBoxLayout()
        info = QLabel("Kaynak: OBD-II Mod 01 · Fonksiyonel istek 0x7DF → yanıt 0x7E8")
        info.setObjectName("Muted")
        self.lbl_rate = QLabel("Akış durduruldu")
        self.lbl_rate.setObjectName("Hint")
        self.btn_stream = QPushButton("Canlı Veri Akışı: AÇIK")
        self.btn_stream.setCheckable(True)
        self.btn_stream.setChecked(True)
        self.btn_stream.setCursor(Qt.PointingHandCursor)
        self.btn_stream.setToolTip("OBD-II PID sorgulamasını başlat / durdur")
        self.btn_stream.toggled.connect(self._on_stream_toggled)
        bar.addWidget(info)
        bar.addStretch(1)
        bar.addWidget(self.lbl_rate)
        bar.addWidget(self.btn_stream)
        layout.addLayout(bar)

        grid = QGridLayout()
        grid.setSpacing(12)
        self.cards = {key: TelemetryCard(key) for key in METRICS}
        for i, card in enumerate(self.cards.values()):
            grid.addWidget(card, i // 2, i % 2)
        layout.addLayout(grid)
        note = QLabel("Simülasyon modunda değerler gerçekçi sürüş profiliyle üretilir. "
                      "Gerçek araçta aynı PID'ler OBD-II üzerinden sorgulanır.")
        note.setObjectName("Hint")
        note.setWordWrap(True)
        layout.addWidget(note)
        layout.addStretch(1)

        self._poll_timer = QTimer(self)
        self._poll_timer.setInterval(POLL_INTERVAL_MS)
        self._poll_timer.timeout.connect(self._poll)
        client.telemetry_received.connect(self._on_telemetry)
        client.connection_changed.connect(lambda _c: self._refresh_polling())

    def set_active(self, active: bool) -> None:
        """Poll only while the tab is visible to keep bus load low."""
        self._active = active
        self._refresh_polling()

    def _on_stream_toggled(self, enabled: bool) -> None:
        self.btn_stream.setText("Canlı Veri Akışı: AÇIK" if enabled else "Canlı Veri Akışı: KAPALI")
        self._refresh_polling()

    def _refresh_polling(self) -> None:
        run = self._active and self.btn_stream.isChecked() and self.client.is_connected()
        if run and not self._poll_timer.isActive():
            self._poll_timer.start()
        elif not run:
            self._poll_timer.stop()
            self.lbl_rate.setText("Akış durduruldu")
        if not self.client.is_connected():
            for card in self.cards.values():
                card.clear()

    def _poll(self) -> None:
        self.client.send_obd_request(self._pids[self._pid_index])
        self._pid_index = (self._pid_index + 1) % len(self._pids)
        if self._last_update is not None:
            age = int((time.monotonic() - self._last_update) * 1000)
            self.lbl_rate.setText(f"Son güncelleme: {age} ms önce")

    def _on_telemetry(self, key: str, value: float) -> None:
        card = self.cards.get(key)
        if card:
            card.update_value(value)
            self._last_update = time.monotonic()
