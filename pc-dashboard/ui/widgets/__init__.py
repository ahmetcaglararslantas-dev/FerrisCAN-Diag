"""Reusable dashboard panels."""
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QVBoxLayout


def make_card(title: str, tag: str = "", subtitle: str = ""):
    """Create a styled card frame. Returns (frame, body_layout)."""
    card = QFrame()
    card.setObjectName("Card")
    outer = QVBoxLayout(card)
    outer.setContentsMargins(16, 14, 16, 16)
    outer.setSpacing(10)
    header = QHBoxLayout()
    header.setSpacing(8)
    title_label = QLabel(title)
    title_label.setObjectName("CardTitle")
    header.addWidget(title_label)
    if tag:
        tag_label = QLabel(tag)
        tag_label.setObjectName("CardTag")
        header.addWidget(tag_label)
    header.addStretch(1)
    outer.addLayout(header)
    if subtitle:
        sub = QLabel(subtitle)
        sub.setObjectName("Hint")
        sub.setWordWrap(True)
        outer.addWidget(sub)
    body = QVBoxLayout()
    body.setSpacing(8)
    outer.addLayout(body)
    return card, body
