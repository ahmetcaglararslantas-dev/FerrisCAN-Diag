"""Design tokens and QSS stylesheet — "Modern & Balanced Cyberpunk"."""
from __future__ import annotations

from PySide6.QtGui import QColor, QFont

# -- Color tokens ------------------------------------------------------------
BG_BASE = "#0B0F19"
BG_PANEL = "#111827"
BG_ELEVATED = "#161F30"
BG_INPUT = "#0E1422"
BORDER = "#1F2937"
BORDER_STRONG = "#2B3647"
TEXT_PRIMARY = "#E5E7EB"
TEXT_SECONDARY = "#9CA3AF"
TEXT_MUTED = "#6B7280"

CYAN = "#00E5FF"
EMERALD = "#10B981"
AMBER = "#F59E0B"
CRIMSON = "#EF4444"

TONES = {"cyan": CYAN, "emerald": EMERALD, "amber": AMBER, "crimson": CRIMSON,
         "neutral": TEXT_SECONDARY}

SANS_FAMILIES = ["Segoe UI", "Inter"]
MONO_FAMILIES = ["JetBrains Mono", "Consolas"]


def sans_font(point_size: float = 10, bold: bool = False) -> QFont:
    font = QFont()
    font.setFamilies(SANS_FAMILIES)
    font.setPointSizeF(point_size)
    font.setBold(bold)
    return font


def mono_font(point_size: float = 9.5, bold: bool = False) -> QFont:
    font = QFont()
    font.setFamilies(MONO_FAMILIES)
    font.setStyleHint(QFont.Monospace)
    font.setPointSizeF(point_size)
    font.setBold(bold)
    return font


def qcolor(hex_color: str, alpha: int = 255) -> QColor:
    color = QColor(hex_color)
    color.setAlpha(alpha)
    return color


def set_tone(widget, tone: str) -> None:
    """Switch the dynamic 'tone' property and re-polish the widget."""
    if widget.property("tone") == tone:
        return
    widget.setProperty("tone", tone)
    widget.style().unpolish(widget)
    widget.style().polish(widget)


def _tone_rules() -> str:
    rules = []
    for name, color in TONES.items():
        c = QColor(color)
        rgba = f"rgba({c.red()},{c.green()},{c.blue()},"
        rules.append(f"""
QLabel#Badge[tone="{name}"] {{
    color: {color}; background: {rgba}0.10); border: 1px solid {rgba}0.45);
}}
QLabel#StatusDot[tone="{name}"] {{ background: {color}; }}
QLabel#ValueTone[tone="{name}"] {{ color: {color}; }}
QProgressBar#Meter[tone="{name}"]::chunk {{ background: {color}; border-radius: 2px; }}
QPushButton[tone="{name}"] {{ color: {color}; border-color: {rgba}0.55); }}
""")
    return "\n".join(rules)


STYLESHEET = f"""
* {{
    font-family: "Segoe UI", "Inter";
    font-size: 10pt;
    color: {TEXT_PRIMARY};
    outline: 0;
}}
QMainWindow, QWidget#Root {{ background: {BG_BASE}; }}
QToolTip {{
    background: {BG_ELEVATED}; color: {TEXT_PRIMARY};
    border: 1px solid {BORDER_STRONG}; padding: 6px 8px; border-radius: 6px;
}}

/* --- Top bar --------------------------------------------------------- */
QFrame#TopBar {{
    background: {BG_PANEL};
    border-bottom: 1px solid {BORDER};
}}
QLabel#Brand {{ font-size: 13pt; font-weight: 700; color: {TEXT_PRIMARY}; letter-spacing: 0.5px; }}
QLabel#BrandAccent {{ font-size: 13pt; font-weight: 700; color: {CYAN}; }}
QLabel#BrandSub {{ color: {TEXT_MUTED}; font-size: 8.5pt; }}
QFrame#VDivider {{ background: {BORDER}; max-width: 1px; min-width: 1px; }}
QLabel#FieldLabel {{ color: {TEXT_MUTED}; font-size: 8.5pt; font-weight: 600; letter-spacing: 0.6px; }}

QFrame#Segmented {{
    background: {BG_INPUT}; border: 1px solid {BORDER}; border-radius: 7px;
}}
QPushButton#Segment {{
    background: transparent; border: none; border-radius: 5px;
    padding: 5px 10px; color: {TEXT_SECONDARY}; font-weight: 600;
}}
QPushButton#Segment:hover {{ color: {TEXT_PRIMARY}; background: {BG_ELEVATED}; }}
QPushButton#Segment:checked[mode="mock"] {{ background: rgba(245,158,11,0.16); color: {AMBER}; }}
QPushButton#Segment:checked[mode="serial"] {{ background: rgba(16,185,129,0.16); color: {EMERALD}; }}

QLabel#Badge {{
    border-radius: 6px; padding: 4px 10px;
    font-size: 8.5pt; font-weight: 700; letter-spacing: 0.8px;
}}
QLabel#StatusDot {{ min-width: 8px; max-width: 8px; min-height: 8px; max-height: 8px; border-radius: 4px; }}

/* --- Cards ----------------------------------------------------------- */
QFrame#Card {{
    background: {BG_PANEL}; border: 1px solid {BORDER}; border-radius: 8px;
}}
QLabel#CardTitle {{ font-size: 10.5pt; font-weight: 700; color: {TEXT_PRIMARY}; }}
QLabel#CardTag {{
    font-family: "JetBrains Mono", Consolas; font-size: 8.5pt; color: {CYAN};
    background: rgba(0,229,255,0.08); border: 1px solid rgba(0,229,255,0.25);
    border-radius: 4px; padding: 1px 6px;
}}
QLabel#Muted {{ color: {TEXT_SECONDARY}; font-size: 9pt; }}
QLabel#Hint {{ color: {TEXT_MUTED}; font-size: 8.5pt; }}
QLabel#Mono {{ font-family: "JetBrains Mono", Consolas; color: {TEXT_PRIMARY}; }}
QLabel#MonoValue {{
    font-family: "JetBrains Mono", Consolas; font-size: 10pt; color: {CYAN};
    background: {BG_INPUT}; border: 1px solid {BORDER}; border-radius: 6px; padding: 5px 8px;
}}
QLabel#BigValue {{ font-size: 28pt; font-weight: 600; color: {TEXT_PRIMARY}; }}
QLabel#Unit {{ font-size: 10pt; color: {TEXT_SECONDARY}; }}

/* --- Buttons --------------------------------------------------------- */
QPushButton {{
    background: {BG_ELEVATED}; border: 1px solid {BORDER_STRONG};
    border-radius: 6px; padding: 6px 14px; color: {TEXT_PRIMARY}; font-weight: 600;
}}
QPushButton:hover {{ border-color: {CYAN}; color: #FFFFFF; }}
QPushButton:pressed {{ background: #0F1828; }}
QPushButton:disabled {{ color: {TEXT_MUTED}; border-color: {BORDER}; background: {BG_PANEL}; }}
QPushButton:checked {{ border-color: {CYAN}; color: {CYAN}; background: rgba(0,229,255,0.10); }}

QPushButton[variant="primary"] {{
    background: rgba(0,229,255,0.12); border: 1px solid rgba(0,229,255,0.65); color: {CYAN};
}}
QPushButton[variant="primary"]:hover {{ background: rgba(0,229,255,0.22); color: #E6FCFF; }}
QPushButton[variant="danger"] {{
    background: rgba(239,68,68,0.10); border: 1px solid rgba(239,68,68,0.6); color: {CRIMSON};
}}
QPushButton[variant="danger"]:hover {{ background: rgba(239,68,68,0.20); color: #FFE4E4; }}
QPushButton[variant="success"] {{
    background: rgba(16,185,129,0.12); border: 1px solid rgba(16,185,129,0.6); color: {EMERALD};
}}
QPushButton[variant="success"]:hover {{ background: rgba(16,185,129,0.22); }}
QPushButton[variant="ghost"] {{ background: transparent; border: 1px solid {BORDER}; color: {TEXT_SECONDARY}; }}
QPushButton[variant="ghost"]:hover {{ border-color: {BORDER_STRONG}; color: {TEXT_PRIMARY}; }}
QPushButton[variant="ghost"]:checked {{ border-color: {AMBER}; color: {AMBER}; background: rgba(245,158,11,0.08); }}
QPushButton[locked="true"] {{
    background: rgba(239,68,68,0.06); border: 1px dashed rgba(239,68,68,0.55); color: #F87171;
}}

/* --- Inputs ---------------------------------------------------------- */
QLineEdit, QComboBox, QSpinBox {{
    background: {BG_INPUT}; border: 1px solid {BORDER_STRONG}; border-radius: 6px;
    padding: 5px 8px; selection-background-color: rgba(0,229,255,0.35);
}}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus {{ border-color: {CYAN}; }}
QLineEdit#MonoInput, QSpinBox#MonoInput {{ font-family: "JetBrains Mono", Consolas; }}
QComboBox:disabled, QLineEdit:disabled, QSpinBox:disabled {{ color: {TEXT_MUTED}; border-color: {BORDER}; }}
QComboBox::drop-down {{ border: none; width: 22px; }}
QComboBox::down-arrow {{
    width: 0; height: 0; border-left: 4px solid transparent; border-right: 4px solid transparent;
    border-top: 5px solid {TEXT_SECONDARY}; margin-right: 8px;
}}
QComboBox QAbstractItemView {{
    background: {BG_ELEVATED}; border: 1px solid {BORDER_STRONG};
    selection-background-color: rgba(0,229,255,0.18); selection-color: {CYAN}; padding: 4px;
}}
QSpinBox::up-button, QSpinBox::down-button {{ width: 0; border: none; }}
QCheckBox {{ spacing: 7px; color: {TEXT_SECONDARY}; }}
QCheckBox::indicator {{
    width: 14px; height: 14px; border-radius: 4px; border: 1px solid {BORDER_STRONG}; background: {BG_INPUT};
}}
QCheckBox::indicator:checked {{ background: {CYAN}; border-color: {CYAN}; }}

/* --- Tabs ------------------------------------------------------------ */
QTabWidget::pane {{ border: none; background: transparent; top: -1px; }}
QTabBar {{ background: transparent; }}
QTabBar::tab {{
    background: transparent; color: {TEXT_SECONDARY}; padding: 9px 18px; margin-right: 4px;
    border: none; border-bottom: 2px solid transparent; font-weight: 600;
}}
QTabBar::tab:hover {{ color: {TEXT_PRIMARY}; }}
QTabBar::tab:selected {{ color: {CYAN}; border-bottom: 2px solid {CYAN}; }}

/* --- Tables ---------------------------------------------------------- */
QTableView, QTableWidget {{
    background: {BG_INPUT}; alternate-background-color: #101828;
    border: 1px solid {BORDER}; border-radius: 6px; gridline-color: transparent;
    selection-background-color: rgba(0,229,255,0.14); selection-color: {TEXT_PRIMARY};
}}
QHeaderView::section {{
    background: {BG_PANEL}; color: {TEXT_MUTED}; border: none; border-bottom: 1px solid {BORDER};
    padding: 6px 8px; font-size: 8.5pt; font-weight: 700; letter-spacing: 0.5px;
}}
QTableCornerButton::section {{ background: {BG_PANEL}; border: none; }}

QPlainTextEdit {{
    background: {BG_INPUT}; border: 1px solid {BORDER}; border-radius: 6px;
    font-family: "JetBrains Mono", Consolas; font-size: 9pt; padding: 4px;
}}

/* --- Progress / meters ----------------------------------------------- */
QProgressBar {{
    background: {BG_INPUT}; border: 1px solid {BORDER}; border-radius: 3px;
    max-height: 6px; min-height: 6px; text-align: center; color: transparent;
}}
QProgressBar::chunk {{ background: {CYAN}; border-radius: 2px; }}

/* --- Scrollbars / splitter ------------------------------------------- */
QScrollArea {{ background: transparent; border: none; }}
QScrollArea > QWidget > QWidget {{ background: transparent; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
QScrollBar::handle {{ background: {BORDER_STRONG}; border-radius: 3px; min-height: 24px; min-width: 24px; }}
QScrollBar::handle:hover {{ background: #3B4759; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
QSplitter::handle {{ background: {BG_BASE}; }}
QSplitter::handle:vertical {{ height: 8px; }}
QSplitter::handle:hover {{ background: {BORDER}; }}

QStatusBar {{ background: {BG_PANEL}; border-top: 1px solid {BORDER}; color: {TEXT_SECONDARY}; }}
QStatusBar QLabel {{ color: {TEXT_SECONDARY}; font-size: 9pt; }}
QMessageBox {{ background: {BG_PANEL}; }}
{_tone_rules()}
"""
