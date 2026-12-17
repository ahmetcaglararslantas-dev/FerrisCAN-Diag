"""FerrisCAN-Diag PC Dashboard — application entry point.

Usage:
    pip install -r requirements.txt
    python main.py
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from PySide6.QtWidgets import QApplication  # noqa: E402

from ui import theme  # noqa: E402
from ui.main_window import MainWindow  # noqa: E402


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName("FerrisCAN-Diag")
    app.setOrganizationName("FerrisCAN")
    app.setStyle("Fusion")
    app.setFont(theme.sans_font(10))
    app.setStyleSheet(theme.STYLESHEET)
    window = MainWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
