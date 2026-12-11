"""
Antordrishti Application Setup
QApplication subclass with theme loading, font configuration, and DPI awareness.
"""

import sys
import os
import logging
from PyQt5.QtWidgets import QApplication
from PyQt5.QtCore import Qt, QCoreApplication, qInstallMessageHandler, QtMsgType
from PyQt5.QtGui import QFont, QFontDatabase

from app.theme import Fonts
from app.resources import load_stylesheet

logger = logging.getLogger("antordrishti.app")


def _qt_message_handler(mode, context, message):
    """Custom Qt message filter to handle benign HarfBuzz font fallback messages."""
    # HarfBuzz emits OpenType warnings when scanning through font fallback chains
    # before locating the appropriate Indic / Devanagari font (e.g. Nirmala UI).
    if "OpenType support missing for" in message:
        return
    # Suppress transient zero-sized paint device queries during initial layout realization
    if "Paint device returned engine == 0" in message:
        return

    if mode == QtMsgType.QtWarningMsg:
        logger.debug(f"Qt Warning: {message}")
    elif mode == QtMsgType.QtCriticalMsg:
        logger.warning(f"Qt Critical: {message}")
    elif mode == QtMsgType.QtFatalMsg:
        logger.error(f"Qt Fatal: {message}")


class AntordrishtiApp(QApplication):
    """Main application class with theme and DPI configuration."""

    def __init__(self, argv):
        # Install Qt message filter early
        qInstallMessageHandler(_qt_message_handler)

        # High-DPI must be set before QApplication init
        if hasattr(Qt.ApplicationAttribute, "AA_EnableHighDpiScaling"):
            QCoreApplication.setAttribute(
                Qt.AA_EnableHighDpiScaling, True
            )
        if hasattr(Qt.ApplicationAttribute, "AA_UseHighDpiPixmaps"):
            QCoreApplication.setAttribute(
                Qt.AA_UseHighDpiPixmaps, True
            )

        super().__init__(argv)

        self.setApplicationName("Antordrishti")
        self.setApplicationVersion("1.0.0")
        self.setOrganizationName("Antordrishti")

        self._setup_font()
        self._setup_stylesheet()

    def _setup_font(self):
        """Configure application font with native Indic OpenType support."""
        # Ensure Windows Indic fonts are registered in the Qt font database
        for font_path in [
            "C:/Windows/Fonts/Nirmala.ttc",
            "C:/Windows/Fonts/NirmalaB.ttc",
            "C:/Windows/Fonts/mangal.ttf",
            "C:/Windows/Fonts/mangalb.ttf",
        ]:
            if os.path.exists(font_path):
                try:
                    QFontDatabase.addApplicationFont(font_path)
                except Exception:
                    pass

        font = QFont()
        font.setFamilies(getattr(Fonts, "FAMILIES", ["Segoe UI", "Nirmala UI", "Mangal", "Arial", "sans-serif"]))
        font.setPointSize(Fonts.SIZE_BODY)
        font.setStyleStrategy(QFont.PreferAntialias)
        self.setFont(font)

    def _setup_stylesheet(self):
        """Load and apply the QSS stylesheet."""
        qss = load_stylesheet()
        if qss:
            self.setStyleSheet(qss)
