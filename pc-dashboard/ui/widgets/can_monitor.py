"""Persistent live CAN / UDS traffic monitor."""
from __future__ import annotations

import csv
from datetime import datetime

from PySide6.QtCore import QAbstractTableModel, QModelIndex, Qt, QTimer
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QFileDialog, QFrame,
                               QHBoxLayout, QHeaderView, QLabel, QLineEdit, QMessageBox,
                               QPushButton, QTableView, QVBoxLayout)

from core import uds_protocol as uds
from ui import theme

HEADERS = ["Zaman", "Yön", "CAN ID", "DLC", "Ham Veri (Hex)", "UDS Açıklaması"]
MAX_RECORDS = 20000


class TrafficRecord:
    __slots__ = ("timestamp", "direction", "can_id", "data", "description", "is_error", "is_obd")

    def __init__(self, direction: str, can_id: int, data: bytes):
        self.timestamp = datetime.now().strftime("%H:%M:%S.%f")[:-3]
        self.direction = direction
        self.can_id = can_id
        self.data = bytes(data)
        self.description = uds.describe_frame(can_id, self.data)
        self.is_error = uds.frame_is_negative(can_id, self.data)
        self.is_obd = "OBD" in self.description

    def id_text(self) -> str:
        return f"0x{self.can_id:03X}" if self.can_id <= 0x7FF else f"0x{self.can_id:08X}"

    def hex_text(self) -> str:
        return self.data.hex(" ").upper()

    def row(self) -> list[str]:
        return [self.timestamp, self.direction, self.id_text(), str(len(self.data)),
                self.hex_text(), self.description]


class TrafficModel(QAbstractTableModel):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._all: list[TrafficRecord] = []
        self._rows: list[TrafficRecord] = []
        self._accept = lambda record: True
        self._mono = theme.mono_font(9)
        self._sans = theme.sans_font(9.5)

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self._rows)

    def columnCount(self, parent=QModelIndex()):
        return len(HEADERS)

    def headerData(self, section, orientation, role=Qt.DisplayRole):
        if orientation == Qt.Horizontal and role == Qt.DisplayRole:
            return HEADERS[section]
        return None

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid():
            return None
        record = self._rows[index.row()]
        col = index.column()
        if role == Qt.DisplayRole:
            return record.row()[col]
        if role == Qt.FontRole:
            return self._sans if col == 5 else self._mono
        if role == Qt.ForegroundRole:
            if col == 1:
                return theme.qcolor(theme.CYAN if record.direction == "TX" else theme.EMERALD)
            if record.is_error and col in (4, 5):
                return theme.qcolor(theme.CRIMSON)
            if col == 0:
                return theme.qcolor(theme.TEXT_MUTED)
            if col == 2 and record.can_id not in uds.DIAGNOSTIC_IDS:
                return theme.qcolor(theme.AMBER)
            if col == 5:
                return theme.qcolor(theme.TEXT_SECONDARY)
        if role == Qt.TextAlignmentRole and col in (1, 3):
            return int(Qt.AlignCenter)
        return None

    def append_records(self, records: list[TrafficRecord]) -> None:
        self._all.extend(records)
        if len(self._all) > MAX_RECORDS:
            self._all = self._all[-int(MAX_RECORDS * 0.9):]
            self.set_filter(self._accept)
            return
        accepted = [r for r in records if self._accept(r)]
        if accepted:
            start = len(self._rows)
            self.beginInsertRows(QModelIndex(), start, start + len(accepted) - 1)
            self._rows.extend(accepted)
            self.endInsertRows()

    def set_filter(self, accept) -> None:
        self.beginResetModel()
        self._accept = accept
        self._rows = [r for r in self._all if accept(r)]
        self.endResetModel()

    def clear(self) -> None:
        self.beginResetModel()
        self._all.clear()
        self._rows.clear()
        self.endResetModel()

    def visible_records(self) -> list[TrafficRecord]:
        return list(self._rows)


class CanMonitor(QFrame):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("Card")
        self._pending: list[TrafficRecord] = []
        self._tx_count = 0
        self._rx_count = 0

        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(8)

        header = QHBoxLayout()
        header.setSpacing(8)
        title = QLabel("Canlı CAN / UDS Trafik Monitörü")
        title.setObjectName("CardTitle")
        self.lbl_counts = QLabel()
        self.lbl_counts.setObjectName("Mono")
        self.lbl_counts.setFont(theme.mono_font(9))
        header.addWidget(title)
        header.addSpacing(10)
        header.addWidget(self.lbl_counts)
        header.addStretch(1)

        self.combo_direction = QComboBox()
        self.combo_direction.addItems(["Tümü", "TX", "RX"])
        self.combo_direction.setToolTip("Yöne göre filtrele")
        self.edit_id_filter = QLineEdit()
        self.edit_id_filter.setObjectName("MonoInput")
        self.edit_id_filter.setPlaceholderText("CAN ID filtresi (örn. 7E0, 7E8)")
        self.edit_id_filter.setFixedWidth(230)
        self.edit_id_filter.setToolTip("Virgülle ayrılmış hex CAN ID listesi")
        self.chk_hide_obd = QCheckBox("OBD Gizle")
        self.chk_hide_obd.setToolTip("OBD-II canlı veri sorgularını gizle")
        self.chk_autoscroll = QCheckBox("Otomatik Kaydır")
        self.chk_autoscroll.setChecked(True)
        self.btn_pause = QPushButton("Duraklat")
        self.btn_pause.setProperty("variant", "ghost")
        self.btn_pause.setCheckable(True)
        self.btn_pause.setToolTip("Yeni çerçevelerin kaydını geçici olarak durdur")
        btn_clear = QPushButton("Temizle")
        btn_clear.setProperty("variant", "ghost")
        btn_export = QPushButton("Log Dışa Aktar")
        btn_export.setProperty("variant", "primary")
        btn_export.setToolTip("Görünen kayıtları CSV veya TXT olarak kaydet")
        for widget in (self.combo_direction, self.edit_id_filter, self.chk_hide_obd,
                       self.chk_autoscroll, self.btn_pause, btn_clear, btn_export):
            header.addWidget(widget)
        layout.addLayout(header)

        self.model = TrafficModel(self)
        self.view = QTableView()
        self.view.setModel(self.model)
        self.view.setAlternatingRowColors(True)
        self.view.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.view.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.view.verticalHeader().setVisible(False)
        self.view.verticalHeader().setDefaultSectionSize(24)
        self.view.setShowGrid(False)
        self.view.setWordWrap(False)
        hh = self.view.horizontalHeader()
        for col, width in enumerate((110, 56, 80, 46, 230)):
            hh.setSectionResizeMode(col, QHeaderView.Interactive)
            self.view.setColumnWidth(col, width)
        hh.setSectionResizeMode(5, QHeaderView.Stretch)
        layout.addWidget(self.view, 1)

        self.combo_direction.currentIndexChanged.connect(self._apply_filter)
        self.edit_id_filter.textChanged.connect(self._apply_filter)
        self.chk_hide_obd.toggled.connect(self._apply_filter)
        self.btn_pause.toggled.connect(
            lambda paused: self.btn_pause.setText("Devam Et" if paused else "Duraklat"))
        btn_clear.clicked.connect(self.clear)
        btn_export.clicked.connect(self._export)

        self._flush_timer = QTimer(self)
        self._flush_timer.setInterval(80)
        self._flush_timer.timeout.connect(self._flush)
        self._flush_timer.start()
        self._update_counts()

    # -- ingestion --------------------------------------------------------
    def add_tx(self, can_id: int, data: bytes) -> None:
        self._add("TX", can_id, data)

    def add_rx(self, can_id: int, data: bytes) -> None:
        self._add("RX", can_id, data)

    def _add(self, direction: str, can_id: int, data: bytes) -> None:
        if self.btn_pause.isChecked():
            return
        if direction == "TX":
            self._tx_count += 1
        else:
            self._rx_count += 1
        self._pending.append(TrafficRecord(direction, can_id, data))

    def _flush(self) -> None:
        if not self._pending:
            return
        batch, self._pending = self._pending, []
        self.model.append_records(batch)
        self._update_counts()
        if self.chk_autoscroll.isChecked():
            self.view.scrollToBottom()

    def _update_counts(self) -> None:
        self.lbl_counts.setText(f"TX {self._tx_count}   RX {self._rx_count}   "
                                f"Görünen {self.model.rowCount()}")

    # -- filtering --------------------------------------------------------
    def _apply_filter(self) -> None:
        direction = self.combo_direction.currentText()
        ids = set()
        for token in self.edit_id_filter.text().replace(";", ",").split(","):
            token = token.strip().lower().removeprefix("0x")
            if token:
                try:
                    ids.add(int(token, 16))
                except ValueError:
                    pass
        hide_obd = self.chk_hide_obd.isChecked()

        def accept(record: TrafficRecord) -> bool:
            if direction in ("TX", "RX") and record.direction != direction:
                return False
            if ids and record.can_id not in ids:
                return False
            if hide_obd and record.is_obd:
                return False
            return True

        self.model.set_filter(accept)
        self._update_counts()

    def clear(self) -> None:
        self._pending.clear()
        self.model.clear()
        self._tx_count = self._rx_count = 0
        self._update_counts()

    # -- export -----------------------------------------------------------
    def _export(self) -> None:
        records = self.model.visible_records()
        if not records:
            QMessageBox.information(self, "Log Dışa Aktar", "Dışa aktarılacak kayıt yok.")
            return
        default_name = f"ferriscan_log_{datetime.now():%Y%m%d_%H%M%S}"
        path, selected = QFileDialog.getSaveFileName(
            self, "Log Dışa Aktar", default_name, "CSV Dosyası (*.csv);;Metin Dosyası (*.txt)")
        if not path:
            return
        try:
            if path.lower().endswith(".txt") or "txt" in selected:
                if not path.lower().endswith(".txt"):
                    path += ".txt"
                with open(path, "w", encoding="utf-8") as fh:
                    fh.write("FerrisCAN-Diag Trafik Logu\n")
                    for r in records:
                        fh.write(f"{r.timestamp}  {r.direction}  {r.id_text():>10}  "
                                 f"[{len(r.data)}]  {r.hex_text():<23}  {r.description}\n")
            else:
                if not path.lower().endswith(".csv"):
                    path += ".csv"
                with open(path, "w", encoding="utf-8-sig", newline="") as fh:
                    writer = csv.writer(fh, delimiter=";")
                    writer.writerow(HEADERS)
                    for r in records:
                        writer.writerow(r.row())
        except OSError as exc:
            QMessageBox.critical(self, "Log Dışa Aktar", f"Dosya yazılamadı:\n{exc}")
            return
        QMessageBox.information(self, "Log Dışa Aktar", f"{len(records)} kayıt dışa aktarıldı:\n{path}")
