"""
Antordrishti — Hash Verification Inspector Section
Full-width cryptographic hash fields with inline icon-only copy buttons, Calculate, and Verify.
"""

from PyQt5.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QToolButton, QLineEdit, QApplication
)
from PyQt5.QtCore import pyqtSignal, Qt, QSize
from PyQt5.QtGui import QCursor

from app.resources import get_icon, Icons
from ui.widgets.common import (
    CollapsibleSection, StatusIndicator, ActionButton, SectionLabel
)


class HashPanel(QWidget):
    """Hash verification panel with SHA-256, MD5, inline copy buttons, and status."""

    calculate_requested = pyqtSignal()
    verify_requested = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WA_StyledBackground, True)  # type: ignore[arg-type]
        self.setStyleSheet("background-color: #FFFFFF;")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self._section = CollapsibleSection("INTEGRITY & HASHES")

        field_style = """
            QLineEdit {
                background-color: #F8FAFC;
                border: 1px solid #DCE3E8;
                border-radius: 4px;
                font-family: 'Consolas', 'Cascadia Code', 'Courier New', monospace;
                font-size: 10.5px;
                color: #17212D;
                font-weight: 600;
                padding: 2px 6px;
            }
            QLineEdit:focus {
                border: 1.5px solid #229D91;
                background-color: #FFFFFF;
            }
        """

        copy_btn_style = """
            QToolButton {
                background-color: #FFFFFF;
                border: 1px solid #DCE3E8;
                border-radius: 4px;
                padding: 2px;
            }
            QToolButton:hover {
                background-color: #E8F5F4;
                border-color: #229D91;
            }
            QToolButton:pressed {
                background-color: #D1EDE8;
            }
        """

        # SHA-256 Row
        self._section.add_widget(SectionLabel("SHA-256 Hash"))
        sha_layout = QHBoxLayout()
        sha_layout.setContentsMargins(0, 0, 0, 0)
        sha_layout.setSpacing(4)

        self.sha256_edit = QLineEdit("—")
        self.sha256_edit.setReadOnly(True)
        self.sha256_edit.setFixedHeight(28)
        self.sha256_edit.setMinimumWidth(80)
        self.sha256_edit.setStyleSheet(field_style)

        btn_copy_sha = QToolButton()
        btn_copy_sha.setFixedSize(24, 24)
        btn_copy_sha.setCursor(QCursor(Qt.PointingHandCursor))
        btn_copy_sha.setIcon(get_icon(Icons.COPY, "#4A5568", 14))
        btn_copy_sha.setIconSize(QSize(14, 14))
        btn_copy_sha.setToolTip("Copy SHA-256")
        btn_copy_sha.setStyleSheet(copy_btn_style)
        btn_copy_sha.clicked.connect(self._copy_sha256)

        sha_layout.addWidget(self.sha256_edit, 1)
        sha_layout.addWidget(btn_copy_sha)
        self._section.add_layout(sha_layout)

        # MD5 Row
        self._section.add_widget(SectionLabel("MD5 Hash"))
        md5_layout = QHBoxLayout()
        md5_layout.setContentsMargins(0, 0, 0, 0)
        md5_layout.setSpacing(4)

        self.md5_edit = QLineEdit("—")
        self.md5_edit.setReadOnly(True)
        self.md5_edit.setFixedHeight(28)
        self.md5_edit.setMinimumWidth(80)
        self.md5_edit.setStyleSheet(field_style)

        btn_copy_md5 = QToolButton()
        btn_copy_md5.setFixedSize(24, 24)
        btn_copy_md5.setCursor(QCursor(Qt.PointingHandCursor))
        btn_copy_md5.setIcon(get_icon(Icons.COPY, "#4A5568", 14))
        btn_copy_md5.setIconSize(QSize(14, 14))
        btn_copy_md5.setToolTip("Copy MD5")
        btn_copy_md5.setStyleSheet(copy_btn_style)
        btn_copy_md5.clicked.connect(self._copy_md5)

        md5_layout.addWidget(self.md5_edit, 1)
        md5_layout.addWidget(btn_copy_md5)
        self._section.add_layout(md5_layout)

        # Status
        self._status = StatusIndicator("Pending Calculation", "pending")
        self._section.add_widget(self._status)

        # Full-width Actions (30px height)
        btn_layout = QHBoxLayout()
        btn_layout.setSpacing(8)
        calc_btn = ActionButton("Calculate", primary=True)
        calc_btn.setFixedHeight(30)
        calc_btn.clicked.connect(self.calculate_requested.emit)
        btn_layout.addWidget(calc_btn, 1)

        verify_btn = ActionButton("Verify Integrity")
        verify_btn.setFixedHeight(30)
        verify_btn.clicked.connect(self.verify_requested.emit)
        btn_layout.addWidget(verify_btn, 1)
        self._section.add_layout(btn_layout)

        layout.addWidget(self._section)

    def update_hashes(self, sha256: str, md5: str, status: str = "Pending"):
        self.sha256_edit.setText(sha256 or "—")
        self.sha256_edit.setCursorPosition(0)
        self.sha256_edit.setToolTip(sha256 or "No SHA-256 calculated")

        self.md5_edit.setText(md5 or "—")
        self.md5_edit.setCursorPosition(0)
        self.md5_edit.setToolTip(md5 or "No MD5 calculated")

        norm = (status or "").strip().upper()
        if norm in ("VERIFIED", "INTEGRITY VERIFIED"):
            text, st = "Original Integrity Verified", "verified"
        elif "CHANGED" in norm or "MISMATCH" in norm or "INVALID" in norm:
            text, st = "Integrity Mismatch Detected", "error"
        elif norm == "ERROR":
            text, st = "Calculation Error", "error"
        elif norm in ("PENDING", ""):
            text, st = "Pending Calculation", "pending"
        else:
            text, st = status, "warning"

        self._status.set_text(text)
        self._status.set_status(st)

    def clear_hashes(self):
        """Reset hash fields and integrity status."""
        self.update_hashes("", "", "Pending")

    def _copy_sha256(self):
        text = self.sha256_edit.text()
        if text and text != "—":
            QApplication.clipboard().setText(text)

    def _copy_md5(self):
        text = self.md5_edit.text()
        if text and text != "—":
            QApplication.clipboard().setText(text)
