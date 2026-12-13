"""
Antordrishti — Navigation Panel
Left forensic sidebar with structured module groupings,
clean typography, institutional teal active indicators, and quick document actions.
"""

from typing import cast
from PyQt5.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QButtonGroup,
    QSizePolicy, QScrollArea, QFrame, QComboBox
)
from PyQt5.QtCore import Qt, pyqtSignal, QSize, QPropertyAnimation, QEasingCurve
from PyQt5.QtGui import QFont, QCursor, QStandardItemModel, QStandardItem, QColor

from app.theme import Colors, Fonts, Spacing, Sizes
from app.resources import get_icon, Icons
from app.constants import NavPage


class QuickAccessCard(QPushButton):
    """Crisp 36px bordered action button for quick document intake."""

    def __init__(self, title: str, subtitle: str, icon_name: str, parent=None):
        super().__init__(parent)
        self.setCursor(QCursor(cast(Qt.CursorShape, Qt.CursorShape.PointingHandCursor)))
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
        self.setCursor(QCursor(cast(Qt.CursorShape, Qt.CursorShape.PointingHandCursor)))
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
        self.setAttribute(
            cast(Qt.WidgetAttribute, Qt.WidgetAttribute.WA_StyledBackground), True
        )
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
        self._quick_image_btn = btn_img
        self._quick_pdf_btn = btn_pdf

        layout.addWidget(quick_sec)

        # ── Grouped Navigation Items ──────────────────────────
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(
            cast(Qt.ScrollBarPolicy, Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        )
        scroll.setFrameShape(cast(QFrame.Shape, QFrame.Shape.NoFrame))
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
                (NavPage.OCR, "OCR && Text Extraction", Icons.OCR),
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
                sep.setFrameShape(cast(QFrame.Shape, QFrame.Shape.HLine))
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

            # Insert dedicated "FORGERY ANALYSIS" expandable Copy-Move group right after EXAMINATION
            if group_name == "EXAMINATION":
                f_sep = QFrame()
                f_sep.setFrameShape(cast(QFrame.Shape, QFrame.Shape.HLine))
                f_sep.setStyleSheet("background-color: #E8EEF3; max-height: 1px; margin: 7px 14px; border: none;")
                self._nav_layout.addWidget(f_sep)

                f_lbl = QLabel("FORGERY ANALYSIS")
                f_lbl.setStyleSheet("""
                    font-size: 10px;
                    font-weight: 700;
                    color: #71808E;
                    letter-spacing: 0.6px;
                    padding: 8px 16px 4px 16px;
                """)
                self._nav_layout.addWidget(f_lbl)

                self._cm_toggle = QPushButton("  Copy-Move Forgery Detection   ▾")
                self._cm_toggle.setIcon(get_icon(Icons.FORGERY, "#229D91", 15))
                self._cm_toggle.setIconSize(QSize(15, 15))
                self._cm_toggle.setCheckable(True)
                self._cm_toggle.setChecked(True)
                self._cm_toggle.setFixedHeight(32)
                self._cm_toggle.setCursor(QCursor(cast(Qt.CursorShape, Qt.CursorShape.PointingHandCursor)))
                self._cm_toggle.setStyleSheet("""
                    QPushButton {
                        background-color: #F8FAFC;
                        border: 1px solid #DCE3E8;
                        border-radius: 4px;
                        text-align: left;
                        padding: 0 10px;
                        margin: 2px 8px;
                        font-size: 11.5px;
                        font-weight: 600;
                        color: #17212D;
                    }
                    QPushButton:hover { background-color: #E8F5F4; border-color: #229D91; }
                """)
                self._cm_toggle.clicked.connect(self._toggle_cm_drawer)
                self._nav_layout.addWidget(self._cm_toggle)

                self._cm_drawer = QWidget()
                self._cm_drawer.setStyleSheet("background-color: #FFFFFF;")
                cm_lay = QVBoxLayout(self._cm_drawer)
                cm_lay.setContentsMargins(12, 4, 10, 6)
                cm_lay.setSpacing(6)

                tech_lbl = QLabel("Technique:")
                tech_lbl.setStyleSheet("font-size: 10px; font-weight: 700; color: #71808E;")
                cm_lay.addWidget(tech_lbl)

                self._cm_tech_combo = QComboBox()
                self._cm_tech_combo.setFixedHeight(28)
                self._cm_tech_combo.setStyleSheet("""
                    QComboBox {
                        background-color: #FFFFFF;
                        border: 1px solid #DCE3E8;
                        border-radius: 4px;
                        padding: 2px 8px;
                        font-size: 11px;
                        color: #17212D;
                    }
                    QComboBox:hover { border-color: #229D91; }
                """)
                tech_model = QStandardItemModel(self._cm_tech_combo)
                techniques = [
                    ("SIFT-Based Detection — AVAILABLE", True),
                    ("DCT-Based Detection — COMING SOON", False),
                    ("PCA-Based Detection — COMING SOON", False),
                    ("AKAZE-Based Detection — COMING SOON", False),
                    ("Deep Learning-Based Detection — COMING SOON", False),
                ]
                for t_label, is_avail in techniques:
                    it = QStandardItem(t_label)
                    it.setEnabled(is_avail)
                    if is_avail:
                        it.setForeground(QColor("#1B7E74"))
                    else:
                        it.setForeground(QColor("#94A3B8"))
                    tech_model.appendRow(it)
                self._cm_tech_combo.setModel(tech_model)
                self._cm_tech_combo.setCurrentIndex(0)
                self._cm_tech_combo.activated.connect(self._on_cm_technique_activated)
                cm_lay.addWidget(self._cm_tech_combo)

                sift_btn = NavItem(NavPage.COPY_MOVE_SIFT.value, "SIFT Copy-Move", Icons.FORGERY)
                self._button_group.addButton(sift_btn, btn_id)
                cm_lay.addWidget(sift_btn)
                self._buttons[NavPage.COPY_MOVE_SIFT.value] = sift_btn
                btn_id += 1

                self._cm_drawer.setMaximumHeight(92)
                self._cm_anim: QPropertyAnimation = QPropertyAnimation(self._cm_drawer, b"maximumHeight", self)
                self._cm_anim.setDuration(180)
                self._cm_anim.setEasingCurve(cast(QEasingCurve.Type, QEasingCurve.Type.OutCubic))
                self._nav_layout.addWidget(self._cm_drawer)

        self._nav_layout.addStretch()
        scroll.setWidget(container)
        layout.addWidget(scroll)

        # Connect
        self._button_group.buttonClicked.connect(self._on_click)

        # Default selection
        if NavPage.DASHBOARD.value in self._buttons:
            self._buttons[NavPage.DASHBOARD.value].setChecked(True)

        self._quick_section = quick_sec

    def set_module_mode(self, module: str):
        """Show navigation items and labels tailored to Image Forensics vs PDF Forensics."""
        module = (module or "").lower()

        if module == "image":
            allowed = {
                NavPage.DASHBOARD.value,
                NavPage.DOCUMENT_ANALYSIS.value,
                NavPage.IMAGE_FORENSICS.value,
                NavPage.ELA.value,
                NavPage.METADATA.value,
                NavPage.HISTOGRAM.value,
                NavPage.WATERMARK.value,
                NavPage.FORGERY_DETECTION.value,
                NavPage.COPY_MOVE_SIFT.value,
                NavPage.NOISE_ANALYSIS.value,
                NavPage.EVIDENCE_MANAGER.value,
                NavPage.EVIDENCE_FUSION.value,
                NavPage.REPORT_GENERATOR.value,
                NavPage.BATCH_PROCESSING.value,
                NavPage.SETTINGS.value,
            }
            label_overrides = {
                NavPage.DASHBOARD.value: "Image Overview",
                NavPage.DOCUMENT_ANALYSIS.value: "Image Viewer && Lab",
                NavPage.IMAGE_FORENSICS.value: "Image Forensics",
                NavPage.METADATA.value: "EXIF, GPS && Metadata",
                NavPage.EVIDENCE_MANAGER.value: "Image Evidence",
                NavPage.REPORT_GENERATOR.value: "Image Report",
            }
            self._quick_pdf_btn.setVisible(False)
            self._quick_image_btn.setVisible(True)
        elif module == "pdf":
            allowed = {
                NavPage.DASHBOARD.value,
                NavPage.DOCUMENT_FORENSICS.value,
                NavPage.METADATA.value,
                NavPage.OCR.value,
                NavPage.COPY_MOVE_SIFT.value,
                NavPage.EVIDENCE_MANAGER.value,
                NavPage.EVIDENCE_FUSION.value,
                NavPage.REPORT_GENERATOR.value,
                NavPage.BATCH_PROCESSING.value,
                NavPage.SETTINGS.value,
            }
            label_overrides = {
                NavPage.DASHBOARD.value: "PDF Overview",
                NavPage.DOCUMENT_FORENSICS.value: "PDF Examination",
                NavPage.METADATA.value: "PDF Metadata && Streams",
                NavPage.EVIDENCE_MANAGER.value: "PDF Evidence",
                NavPage.REPORT_GENERATOR.value: "PDF Report",
            }
            self._quick_pdf_btn.setVisible(True)
            self._quick_image_btn.setVisible(False)
        else:
            allowed = set(self._buttons)
            label_overrides = {}
            self._quick_pdf_btn.setVisible(True)
            self._quick_image_btn.setVisible(True)

        for page_name, button in self._buttons.items():
            button.setVisible(page_name in allowed)
            display = label_overrides.get(page_name, button.display_text)
            button.setText(f"  {display}")

    def _toggle_cm_drawer(self, expanded: bool):
        """Smoothly expand or collapse the Copy-Move Forgery Detection group."""
        self._cm_toggle.setText(
            "  Copy-Move Forgery Detection   ▾" if expanded else "  Copy-Move Forgery Detection   ▸"
        )
        self._cm_anim.stop()
        self._cm_anim.setStartValue(self._cm_drawer.maximumHeight())
        self._cm_anim.setEndValue(92 if expanded else 0)
        self._cm_anim.start()

    def _on_cm_technique_activated(self, idx: int):
        """Open the SIFT workspace when selected; prevent switching to Coming Soon items."""
        if idx == 0:
            self.select_page(NavPage.COPY_MOVE_SIFT.value)
            self.page_selected.emit(NavPage.COPY_MOVE_SIFT.value)
        else:
            self._cm_tech_combo.setCurrentIndex(0)

    def _on_click(self, button):
        if hasattr(button, "page_id"):
            self.page_selected.emit(button.page_id)
        else:
            self.page_selected.emit(button.text())

    def select_page(self, page_name: str):
        """Programmatically select a page."""
        if page_name == NavPage.COPY_MOVE_SIFT.value and hasattr(self, "_cm_toggle"):
            if not self._cm_toggle.isChecked():
                self._cm_toggle.setChecked(True)
                self._toggle_cm_drawer(True)
        btn = self._buttons.get(page_name)
        if btn and not btn.isChecked():
            btn.setChecked(True)
