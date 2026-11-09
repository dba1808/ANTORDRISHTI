"""
Antordrishti — Dashboard Page
Professional dashboard with recent cases, clickable recent documents, and quick document import cards.
"""

from typing import Optional, List
import os

from PyQt5.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QFrame, QGridLayout, QSizePolicy, QScrollArea
)
from PyQt5.QtCore import Qt, pyqtSignal, QSize
from PyQt5.QtGui import QCursor

from app.theme import Colors, Fonts, Spacing, Sizes, Bg, Text, Border, Brand
from app.resources import get_icon, Icons
from ui.widgets.common import SectionLabel, ActionButton, DocumentTypeCard


class _QuickActionCard(QPushButton):
    """Compact quick action button with subtle workstation hover."""

    def __init__(self, text: str, icon_name: str, tooltip: str, parent=None):
        super().__init__(parent)
        self.setText(text)
        self.setIcon(get_icon(icon_name, "#A77B35"))
        self.setIconSize(QSize(16, 16))
        self.setToolTip(tooltip)
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedHeight(36)
        self.setStyleSheet("""
            QPushButton {
                background-color: #FFFFFF;
                border: 1px solid #D5DCE5;
                border-radius: 5px;
                text-align: left;
                padding: 4px 12px;
                font-size: 13px;
                font-weight: 500;
                color: #202B3C;
            }
            QPushButton:hover {
                background-color: #F8F3E9;
                border-color: #A77B35;
                color: #202B3C;
            }
            QPushButton:pressed {
                background-color: #F4F0E7;
            }
        """)


class _InfoCard(QFrame):
    """Refined info card for dashboard workstation sections."""

    def __init__(self, title: str, parent=None):
        super().__init__(parent)
        self.setStyleSheet("""
            _InfoCard {
                background-color: #FFFFFF;
                border: 1px solid #D5DCE5;
                border-radius: 6px;
            }
        """)
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(14, 12, 14, 14)
        self._layout.setSpacing(6)

        title_label = QLabel(title.upper())
        title_label.setStyleSheet("""
            font-size: 11px; font-weight: 700;
            color: #64748B;
            letter-spacing: 0.8px;
            padding-bottom: 2px;
        """)
        self._layout.addWidget(title_label)

    def add_widget(self, widget):
        self._layout.addWidget(widget)

    def add_content_label(self, text: str, color: Optional[str] = None):
        label = QLabel(text)
        label.setStyleSheet(
            f"font-size: 13px; color: {color or '#202B3C'}; font-weight: 500;"
        )
        label.setWordWrap(True)
        self._layout.addWidget(label)
        return label


class DashboardPage(QWidget):
    """Main dashboard page."""

    new_case_clicked = pyqtSignal()
    open_case_clicked = pyqtSignal()
    import_document_clicked = pyqtSignal()
    open_image_clicked = pyqtSignal()
    open_pdf_clicked = pyqtSignal()
    scan_document_clicked = pyqtSignal()
    capture_camera_clicked = pyqtSignal()
    run_analysis_clicked = pyqtSignal()
    generate_report_clicked = pyqtSignal()
    document_selected = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WA_StyledBackground, True)  # type: ignore[arg-type]
        self.setStyleSheet("background-color: #FFFFFF;")

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setStyleSheet("background-color: #FFFFFF;")

        container = QWidget()
        container.setStyleSheet("background-color: #FFFFFF;")
        main_layout = QVBoxLayout(container)
        main_layout.setContentsMargins(Spacing.XXL, Spacing.XL,
                                       Spacing.XXL, Spacing.XL)
        main_layout.setSpacing(Spacing.XL)

        # Header
        header = QLabel("Dashboard")
        header.setStyleSheet(
            "font-size: 19px; font-weight: 800; color: #202B3C;"
        )
        main_layout.addWidget(header)

        # ── Quick Evidence Import Section (Dual Hover Boxes) ──
        quick_import_title = SectionLabel("Add & Inspect Documents")
        main_layout.addWidget(quick_import_title)

        dual_boxes_layout = QHBoxLayout()
        dual_boxes_layout.setSpacing(14)

        img_card = DocumentTypeCard(
            title="Open Image Document",
            description="Forensic questioned image file",
            formats="JPG  •  PNG  •  TIFF  •  BMP",
            icon_name=Icons.IMAGE_FORENSICS
        )
        img_card.clicked.connect(self.open_image_clicked.emit)
        dual_boxes_layout.addWidget(img_card, 1)

        pdf_card = DocumentTypeCard(
            title="Open PDF Document",
            description="Multi-page vector or scanned document",
            formats="PDF Files (.pdf)",
            icon_name=Icons.DOCUMENT
        )
        pdf_card.clicked.connect(self.open_pdf_clicked.emit)
        dual_boxes_layout.addWidget(pdf_card, 1)

        main_layout.addLayout(dual_boxes_layout)

        # Quick Actions
        qa_label = SectionLabel("Quick Actions")
        main_layout.addWidget(qa_label)

        qa_grid = QGridLayout()
        qa_grid.setSpacing(10)

        quick_actions = [
            ("New Case", Icons.NEW_CASE, "Create a new forensic case",
             self.new_case_clicked),
            ("Open Case", Icons.OPEN, "Open an existing case",
             self.open_case_clicked),
            ("Import Document", Icons.IMPORT, "Import a document for analysis",
             self.import_document_clicked),
            ("Scan Document", Icons.SCAN, "Scan a physical document",
             self.scan_document_clicked),
            ("Capture from Camera", Icons.CAMERA_CAPTURE, "Capture document image",
             self.capture_camera_clicked),
            ("Run Analysis", Icons.ANALYSIS, "Run forensic analysis",
             self.run_analysis_clicked),
            ("Generate Report", Icons.REPORT_GEN, "Generate forensic report",
             self.generate_report_clicked),
        ]

        for i, (text, icon, tip, signal) in enumerate(quick_actions):
            btn = _QuickActionCard(text, icon, tip)
            btn.clicked.connect(signal.emit)
            qa_grid.addWidget(btn, i // 4, i % 4)

        main_layout.addLayout(qa_grid)

        # Cards row
        cards_layout = QHBoxLayout()
        cards_layout.setSpacing(14)

        # Current Case
        self.case_card = _InfoCard("Current Case")
        self._case_name_lbl = self.case_card.add_content_label("No active case")
        self._case_details_lbl = self.case_card.add_content_label(
            "Create or open a case to begin examination.", "#64748B"
        )
        cards_layout.addWidget(self.case_card, 1)

        # Recent Documents (Dynamic)
        self.docs_card = _InfoCard("Recent Documents")
        self._doc_items_layout = QVBoxLayout()
        self._doc_items_layout.setSpacing(6)
        self.docs_card._layout.addLayout(self._doc_items_layout)
        self._update_recent_doc_views([])
        cards_layout.addWidget(self.docs_card, 1)

        # Analysis Status
        self.analysis_card = _InfoCard("Analysis Engine Status")
        self._analysis_title_lbl = self.analysis_card.add_content_label("Analysis Engine Active")
        self._analysis_detail_lbl = self.analysis_card.add_content_label(
            "OpenCV & PyMuPDF ready for processing.", "#78350F"
        )
        cards_layout.addWidget(self.analysis_card, 1)

        main_layout.addLayout(cards_layout)

        # ── System Forensic Services Table ──
        sec_svc_label = SectionLabel("System Forensic Services")
        main_layout.addWidget(sec_svc_label)

        sys_table = QFrame()
        sys_table.setStyleSheet("""
            QFrame {
                background-color: #FFFFFF;
                border: 1px solid #D5DCE5;
                border-radius: 6px;
            }
        """)
        sys_table_layout = QVBoxLayout(sys_table)
        sys_table_layout.setContentsMargins(0, 0, 0, 0)
        sys_table_layout.setSpacing(0)

        # Table Header Row
        hdr_row = QWidget()
        hdr_row.setFixedHeight(32)
        hdr_row.setStyleSheet("background-color: #F5F7FA; border-bottom: 1px solid #D5DCE5;")
        hdr_layout = QHBoxLayout(hdr_row)
        hdr_layout.setContentsMargins(16, 0, 16, 0)
        hdr_svc = QLabel("FORENSIC SERVICE")
        hdr_svc.setStyleSheet("font-size: 11px; font-weight: 700; color: #64748B; letter-spacing: 0.8px;")
        hdr_status = QLabel("STATUS")
        hdr_status.setStyleSheet("font-size: 11px; font-weight: 700; color: #64748B; letter-spacing: 0.8px;")
        hdr_layout.addWidget(hdr_svc)
        hdr_layout.addStretch()
        hdr_layout.addWidget(hdr_status)
        sys_table_layout.addWidget(hdr_row)

        status_items = [
            ("Application Core", "Ready (Active Workspace)", "#16A34A"),
            ("Document & PDF Engine", "PyMuPDF & Pillow Connected", "#16A34A"),
            ("Image Processing Engine", "OpenCV Connected", "#16A34A"),
            ("Hash & Integrity Engine", "SHA-256 / MD5 Active", "#16A34A"),
            ("Error Level Analysis", "Pillow / OpenCV Active", "#16A34A"),
            ("Noise Pattern Analyzer", "Active", "#16A34A"),
        ]
        for idx, (name, status, color) in enumerate(status_items):
            row_widget = QWidget()
            row_widget.setFixedHeight(36)
            bottom_border = "border-bottom: 1px solid #E5E9EF;" if idx < len(status_items) - 1 else ""
            row_widget.setStyleSheet(f"background-color: #FFFFFF; {bottom_border}")
            r_layout = QHBoxLayout(row_widget)
            r_layout.setContentsMargins(16, 0, 16, 0)
            
            n_label = QLabel(name)
            n_label.setStyleSheet("font-size: 13px; color: #202B3C; font-weight: 500;")
            
            s_label = QLabel(f"●  {status}")
            s_label.setStyleSheet(f"font-size: 12px; color: {color}; font-weight: 600;")
            
            r_layout.addWidget(n_label)
            r_layout.addStretch()
            r_layout.addWidget(s_label)
            sys_table_layout.addWidget(row_widget)

        main_layout.addWidget(sys_table)
        main_layout.addStretch()

        scroll.setWidget(container)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(scroll)

    def set_current_context(self, context):
        """Update dashboard display when active case or evidence changes."""
        if context and context.case:
            case_title = context.case.case_name or context.case.title or "Untitled Case"
            case_num = context.case.case_id or context.case.case_number or "—"
            examiner = context.case.examiner_name or context.case.examiner or "Unknown Examiner"
            status = getattr(context.case, "status", "OPEN")
            self._case_name_lbl.setText(f"{case_title} ({case_num})")
            self._case_details_lbl.setText(f"Examiner: {examiner}  •  Status: {status}")
        else:
            self._case_name_lbl.setText("No active case")
            self._case_details_lbl.setText("Create or open a case to begin examination.")

        if context and context.document:
            self.add_recent_document(context.document.file_path)

    def add_recent_document(self, path: str):
        if not hasattr(self, "_recent_paths"):
            self._recent_paths: List[str] = []
        if path in self._recent_paths:
            self._recent_paths.remove(path)
        self._recent_paths.insert(0, path)
        self._update_recent_doc_views(self._recent_paths[:4])

    def _update_recent_doc_views(self, paths: List[str]):
        while self._doc_items_layout.count() > 0:
            item = self._doc_items_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        if not paths:
            lbl = QLabel("No recent documents")
            lbl.setStyleSheet(f"font-size: 11px; color: {Text.MUTED};")
            self._doc_items_layout.addWidget(lbl)
        else:
            for p in paths:
                btn = QPushButton(f"📄  {os.path.basename(p)}")
                btn.setCursor(QCursor(Qt.PointingHandCursor))
                btn.setToolTip(p)
                btn.setStyleSheet("""
                    QPushButton {
                        background: #F5F7FA;
                        border: 1px solid #D5DCE5;
                        border-radius: 4px;
                        text-align: left;
                        font-size: 12px;
                        color: #202B3C;
                        font-weight: 500;
                        padding: 5px 8px;
                    }
                    QPushButton:hover {
                        border-color: #A77B35;
                        color: #202B3C;
                        background: #F8F3E9;
                    }
                """)
                btn.clicked.connect(lambda _, path_to_open=p: self.document_selected.emit(path_to_open))
                self._doc_items_layout.addWidget(btn)
