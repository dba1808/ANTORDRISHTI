"""
Antordrishti — Navigation Panel
Left forensic sidebar with structured module groupings,
clean typography, institutional teal active indicators, and quick document actions.
"""

from PyQt5.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QButtonGroup,
    QSizePolicy, QScrollArea, QFrame
)
from PyQt5.QtCore import Qt, pyqtSignal, QSize
from PyQt5.QtGui import QFont, QCursor

from app.theme import Colors, Fonts, Spacing, Sizes
from app.resources import get_icon, Icons
from app.constants import NavPage


class QuickAccessCard(QPushButton):
    """Crisp 36px bordered action button for quick document intake."""

    def __init__(self, title: str, subtitle: str, icon_name: str, parent=None):
        super().__init__(parent)
        self.setCursor(QCursor(Qt.PointingHandCursor))
        self.setFixedHeight(36)
        self.setToolTip(f"{title} — {subtitle}")
        self.setIcon(get_icon(icon_name, "#229D91", 16))
        self.setIconSize(QSize(16, 16))
        self.setText(f"  {title}")
        self.setStyleSheet("""
            QPushButton {
                background-color: #FFFFFF;
                border: 1px solid #DCE3E8;
                border-radius: 4px;
                text-align: left;
                padding: 0px 10px;
                font-size: 12px;
                font-weight: 600;
                color: #17212D;
            }
            QPushButton:hover {
                background-color: #E8F5F4;
                border: 1px solid #229D91;
                color: #1B7E74;
            }
            QPushButton:pressed {
                background-color: #D1EDE8;
                border-color: #1B7E74;
            }
        """)


class NavItem(QPushButton):
    """Single navigation item with icon, clean text, and teal left indicator on selection."""

    def __init__(self, page_id: str, display_text: str, icon_name: str, parent=None):
        super().__init__(parent)
        self.page_id = page_id
        self.display_text = display_text
        self.icon_name = icon_name

        self.setProperty("navItem", "true")
        self.setText(f"  {display_text}")
        self.setIcon(get_icon(icon_name, "#71808E", 16))
        self.setIconSize(QSize(16, 16))
        self.setCheckable(True)
        self.setFixedHeight(34)
        self.setCursor(QCursor(Qt.PointingHandCursor))
        self.setStyleSheet(self._make_style())
        self.toggled.connect(self._on_toggled)

    def _on_toggled(self, checked: bool):
        color = "#229D91" if checked else "#71808E"
        self.setIcon(get_icon(self.icon_name, color, 16))

    def _make_style(self):
        return """
            QPushButton {
                background: transparent;
                border: 1px solid transparent;
                border-radius: 4px;
                text-align: left;
                padding: 0 10px;
                margin: 1px 8px;
                font-size: 12.5px;
                font-weight: 500;
                color: #4A5568;
            }
            QPushButton:hover {
                background-color: #F8FAFC;
                border: 1px solid #E8EEF3;
                color: #17212D;
            }
            QPushButton:checked {
                background-color: #E8F5F4;
                border: 1px solid #B8E2DE;
                border-left: 3px solid #229D91;
                color: #17212D;
                font-weight: 600;
            }
        """


class NavigationPanel(QWidget):
    """Left navigation sidebar organized into logical forensic groups."""

    page_selected = pyqtSignal(str)  # Emits NavPage.value
    add_image_clicked = pyqtSignal()
    add_pdf_clicked = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WA_StyledBackground, True)  # type: ignore[arg-type]
        self.setMinimumWidth(200)
        self.setMaximumWidth(280)
        self.setStyleSheet("""
            NavigationPanel {
                background-color: #FFFFFF;
                border-right: 1px solid #DCE3E8;
            }
        """)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # ── Quick Add Document Section ────────────────────────
        quick_sec = QWidget()
        quick_sec.setStyleSheet("""
            background-color: #F8FAFC;
            border-bottom: 1px solid #DCE3E8;
        """)
        quick_layout = QVBoxLayout(quick_sec)
        quick_layout.setContentsMargins(10, 10, 10, 10)
        quick_layout.setSpacing(6)

        sec_title = QLabel("ADD EVIDENCE")
        sec_title.setStyleSheet("""
            font-size: 10px;
            font-weight: 700;
            color: #71808E;
            letter-spacing: 0.6px;
            padding-left: 2px;
        """)
        quick_layout.addWidget(sec_title)

        btn_img = QuickAccessCard("Open Image", "JPG, PNG, TIFF, BMP", Icons.IMAGE_FORENSICS)
        btn_img.clicked.connect(self.add_image_clicked.emit)
        quick_layout.addWidget(btn_img)

        btn_pdf = QuickAccessCard("Open PDF", "Multi-page Scanned / Vector", Icons.DOCUMENT)
        btn_pdf.clicked.connect(self.add_pdf_clicked.emit)
        quick_layout.addWidget(btn_pdf)

        layout.addWidget(quick_sec)

        # ── Grouped Navigation Items ──────────────────────────
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setStyleSheet("background-color: #FFFFFF;")

        container = QWidget()
        container.setStyleSheet("background-color: #FFFFFF;")
        self._nav_layout = QVBoxLayout(container)
        self._nav_layout.setContentsMargins(0, 6, 0, 10)
        self._nav_layout.setSpacing(1)

        self._button_group = QButtonGroup(self)
        self._button_group.setExclusive(True)

        groups = [
            ("CASE", [
                (NavPage.DASHBOARD, "Dashboard", Icons.DASHBOARD),
                (NavPage.EVIDENCE_MANAGER, "Evidence Manager", Icons.EVIDENCE),
            ]),
            ("EXAMINATION", [
                (NavPage.DOCUMENT_ANALYSIS, "Document Analysis", Icons.DOCUMENT),
                (NavPage.IMAGE_FORENSICS, "Image Forensics", Icons.IMAGE_FORENSICS),
                (NavPage.DOCUMENT_FORENSICS, "Document Forensics", Icons.DOC_FORENSICS),
                (NavPage.ELA, "Error Level Analysis", Icons.ELA),
                (NavPage.METADATA, "Metadata", Icons.METADATA),
                (NavPage.OCR, "OCR & Text Extraction", Icons.OCR),
                (NavPage.WATERMARK, "Watermark Detection", Icons.WATERMARK),
                (NavPage.FORGERY_DETECTION, "Forgery Detection", Icons.FORGERY),
                (NavPage.HISTOGRAM, "Histogram Analysis", Icons.ANALYSIS),
            ]),
            ("OUTPUT", [
                (NavPage.EVIDENCE_FUSION, "Evidence Fusion", Icons.ANALYSIS),
                (NavPage.REPORT_GENERATOR, "Report Generator", Icons.REPORT),
                (NavPage.BATCH_PROCESSING, "Batch Processing", Icons.BATCH),
            ]),
            ("SYSTEM", [
                (NavPage.SETTINGS, "Settings", Icons.SETTINGS),
            ]),
        ]

        self._buttons = {}
        btn_id = 0

        for grp_idx, (group_name, items) in enumerate(groups):
            if grp_idx > 0:
                sep = QFrame()
                sep.setFrameShape(QFrame.HLine)
                sep.setStyleSheet("background-color: #E8EEF3; max-height: 1px; margin: 7px 14px; border: none;")
                self._nav_layout.addWidget(sep)

            lbl = QLabel(group_name)
            lbl.setStyleSheet("""
                font-size: 10px;
                font-weight: 700;
                color: #71808E;
                letter-spacing: 0.6px;
                padding: 8px 16px 4px 16px;
            """)
            self._nav_layout.addWidget(lbl)

            for page_enum, display_text, icon_name in items:
                btn = NavItem(page_enum.value, display_text, icon_name)
                self._button_group.addButton(btn, btn_id)
                self._nav_layout.addWidget(btn)
                self._buttons[page_enum.value] = btn
                btn_id += 1

        self._nav_layout.addStretch()
        scroll.setWidget(container)
        layout.addWidget(scroll)

        # Connect
        self._button_group.buttonClicked.connect(self._on_click)

        # Default selection
        if NavPage.DASHBOARD.value in self._buttons:
            self._buttons[NavPage.DASHBOARD.value].setChecked(True)

    def _on_click(self, button):
        if hasattr(button, "page_id"):
            self.page_selected.emit(button.page_id)
        else:
            self.page_selected.emit(button.text())

    def select_page(self, page_name: str):
        """Programmatically select a page."""
        btn = self._buttons.get(page_name)
        if btn and not btn.isChecked():
            btn.setChecked(True)
