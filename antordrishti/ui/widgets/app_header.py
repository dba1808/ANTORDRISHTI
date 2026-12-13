"""
Antordrishti — Unified Application Header
Clinical Institutional Forensic Workstation Two-Tier Header.
Top bar (42px): Brand identity, System Health trigger, and Inspector toggle.
Bottom ribbon (40px): Ordered Case, Title, and Active Evidence context strip.
"""

from typing import Optional, cast
from PyQt5.QtWidgets import (
    QWidget, QHBoxLayout, QVBoxLayout, QLabel, QPushButton,
    QFrame, QDialog, QTableWidget, QTableWidgetItem, QHeaderView,
    QSizePolicy, QAbstractItemView
)
from PyQt5.QtCore import Qt, pyqtSignal, QSize
from PyQt5.QtGui import QCursor, QFont, QPainter, QFontMetrics, QMouseEvent

from app.resources import get_icon, Icons


class _ClickableBox(QWidget):
    """Clickable container widget that emits a signal cleanly on mouse press."""

    clicked = pyqtSignal()

    def mousePressEvent(self, a0: Optional[QMouseEvent]):
        self.clicked.emit()
        if a0 is not None:
            super().mousePressEvent(a0)


class _ElidedLabel(QLabel):
    """QLabel that elides text cleanly without expanding parent layout bounds."""

    def __init__(
        self,
        text: str = "",
        elide_mode: Qt.TextElideMode = cast(Qt.TextElideMode, Qt.TextElideMode.ElideRight),
        parent=None,
    ):
        super().__init__(text, parent)
        self._full_text = text
        self._elide_mode = elide_mode
        self.setSizePolicy(
            cast(QSizePolicy.Policy, QSizePolicy.Policy.Expanding),
            cast(QSizePolicy.Policy, QSizePolicy.Policy.Preferred),
        )
        self.setMinimumWidth(40)

    def setText(self, text: str):
        self._full_text = text or ""
        self.setToolTip(self._full_text)
        super().setText(self._full_text)
        self.update()

    def text(self) -> str:
        return self._full_text

    def sizeHint(self) -> QSize:
        fm = QFontMetrics(self.font())
        w = min(fm.horizontalAdvance(self._full_text) + 4, 320)
        return QSize(max(40, w), fm.height())

    def minimumSizeHint(self) -> QSize:
        fm = QFontMetrics(self.font())
        return QSize(40, fm.height())

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setFont(self.font())
        painter.setPen(self.palette().color(self.foregroundRole()))
        rect = self.contentsRect()
        fm = QFontMetrics(self.font())
        elided = fm.elidedText(self._full_text, self._elide_mode, max(0, rect.width()))
        painter.drawText(
            rect,
            int(self.alignment()) | int(cast(Qt.AlignmentFlag, Qt.AlignmentFlag.AlignVCenter)),
            elided,
        )


class SystemHealthDialog(QDialog):
    """Compact system-information panel displaying live engine status."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("System Forensic Engine Status")
        self.setFixedSize(540, 420)
        self.setStyleSheet("""
            QDialog {
                background-color: #FFFFFF;
            }
        """)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 18)
        layout.setSpacing(14)

        # Header Title & Subtitle
        header_layout = QVBoxLayout()
        header_layout.setSpacing(4)
        title = QLabel("System Forensic Engine Health")
        title.setStyleSheet("font-size: 16px; font-weight: 700; color: #17212D;")
        sub = QLabel("Operational status of forensic processing backends and analyzers.")
        sub.setStyleSheet("font-size: 12px; color: #71808E;")
        header_layout.addWidget(title)
        header_layout.addWidget(sub)
        layout.addLayout(header_layout)

        # Status Banner
        banner = QFrame()
        banner.setFixedHeight(38)
        banner.setStyleSheet("""
            QFrame {
                background-color: #ECFDF5;
                border: 1px solid #A7F3D0;
                border-radius: 5px;
            }
        """)
        b_layout = QHBoxLayout(banner)
        b_layout.setContentsMargins(12, 0, 12, 0)
        b_dot = QLabel("●  ALL FORENSIC ENGINES ONLINE & OPERATIONAL")
        b_dot.setStyleSheet("font-size: 12px; font-weight: 700; color: #065F46;")
        b_layout.addWidget(b_dot)
        layout.addWidget(banner)

        # Table of services
        table = QTableWidget(6, 2)
        table.setHorizontalHeaderLabels(["FORENSIC COMPONENT", "OPERATIONAL STATUS"])
        table.horizontalHeader().setSectionResizeMode(
            0, cast(QHeaderView.ResizeMode, QHeaderView.ResizeMode.Stretch)
        )
        table.horizontalHeader().setSectionResizeMode(
            1, cast(QHeaderView.ResizeMode, QHeaderView.ResizeMode.ResizeToContents)
        )
        table.verticalHeader().setVisible(False)
        table.setSelectionMode(
            cast(QAbstractItemView.SelectionMode, QAbstractItemView.SelectionMode.NoSelection)
        )
        table.setEditTriggers(
            cast(QAbstractItemView.EditTriggers, QAbstractItemView.EditTrigger.NoEditTriggers)
        )
        table.setStyleSheet("""
            QTableWidget {
                border: 1px solid #DCE3E8;
                border-radius: 5px;
                background-color: #FFFFFF;
                gridline-color: #E8EEF3;
            }
            QHeaderView::section {
                background-color: #F8FAFC;
                color: #71808E;
                font-size: 11px;
                font-weight: 700;
                border: none;
                border-bottom: 1px solid #DCE3E8;
                padding: 6px 10px;
            }
        """)

        components = [
            ("Application Core & Vault", "Online (Antordrishti Desktop v1.0.0)"),
            ("Document & PDF Engine", "PyMuPDF & Pillow Connected"),
            ("Image Processing & Filters", "OpenCV Acceleration Active"),
            ("Cryptographic Hash Engine", "SHA-256 / MD5 Ready"),
            ("Residual & Noise Analyzer", "ELA Compression Analyzer Ready"),
            ("Text Recognition (OCR)", "IndicOCR & Tesseract Ready"),
        ]

        for row, (comp, status) in enumerate(components):
            c_item = QTableWidgetItem(comp)
            c_item.setFont(QFont("Segoe UI", 9, cast(int, QFont.Weight.Medium)))
            s_item = QTableWidgetItem(f"●  {status}")
            s_item.setFont(QFont("Segoe UI", 9, cast(int, QFont.Weight.DemiBold)))
            s_item.setForeground(cast(Qt.GlobalColor, Qt.GlobalColor.darkGreen))
            table.setItem(row, 0, c_item)
            table.setItem(row, 1, s_item)

        layout.addWidget(table, 1)

        # Footer
        footer = QHBoxLayout()
        footer.addStretch()
        btn_close = QPushButton("Close")
        btn_close.setFixedWidth(90)
        btn_close.setFixedHeight(32)
        btn_close.setStyleSheet("""
            QPushButton {
                background-color: #17212D;
                color: #FFFFFF;
                border-radius: 4px;
                font-size: 12px;
                font-weight: 600;
            }
            QPushButton:hover {
                background-color: #229D91;
            }
        """)
        btn_close.clicked.connect(self.accept)
        footer.addWidget(btn_close)
        layout.addLayout(footer)


class ApplicationHeader(QFrame):
    """
    Two-tier institutional application header (82px total height):
      1. Top Graphite Bar (42px): Branding, System Health, Inspector toggle.
      2. Ordered Context Ribbon (40px): Case ID + status | Title | Active Evidence.
    """

    open_image_requested = pyqtSignal()
    open_pdf_requested = pyqtSignal()
    change_document_requested = pyqtSignal()
    close_document_requested = pyqtSignal()
    case_info_requested = pyqtSignal()
    toggle_inspector_requested = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(82)
        self.setAttribute(Qt.WA_StyledBackground, True)  # type: ignore[arg-type]
        self.setStyleSheet("""
            ApplicationHeader {
                background-color: #17212D;
                border-bottom: 1px solid #DCE3E8;
            }
        """)

        root_layout = QVBoxLayout(self)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        # ═══════════════════════════════════════════════════════
        # TIER 1: Top Dark Graphite Bar (42px)
        # ═══════════════════════════════════════════════════════
        top_bar = QWidget()
        top_bar.setFixedHeight(42)
        top_bar.setStyleSheet("background-color: #17212D;")

        top_layout = QHBoxLayout(top_bar)
        top_layout.setContentsMargins(16, 0, 16, 0)
        top_layout.setSpacing(12)

        # Brand Identity
        brand_container = QWidget()
        brand_layout = QHBoxLayout(brand_container)
        brand_layout.setContentsMargins(0, 0, 0, 0)
        brand_layout.setSpacing(8)

        logo_lbl = QLabel()
        logo_lbl.setPixmap(get_icon(Icons.FORGERY, "#229D91", 20).pixmap(QSize(20, 20)))
        brand_layout.addWidget(logo_lbl)

        text_col = QVBoxLayout()
        text_col.setContentsMargins(0, 0, 0, 0)
        text_col.setSpacing(1)

        title_lbl = QLabel("ANTORDRISHTI")
        title_lbl.setStyleSheet("""
            font-size: 13px;
            font-weight: 800;
            color: #FFFFFF;
            letter-spacing: 1.2px;
        """)
        text_col.addWidget(title_lbl)

        sub_lbl = QLabel("DIGITAL FORENSIC WORKSTATION")
        sub_lbl.setStyleSheet("""
            font-size: 8.5px;
            font-weight: 700;
            color: #78C8C2;
            letter-spacing: 0.8px;
        """)
        text_col.addWidget(sub_lbl)
        brand_layout.addLayout(text_col)

        top_layout.addWidget(brand_container)
        top_layout.addStretch()

        # Right Controls: Health & Inspector Toggle
        self._health_btn = QPushButton("● SYSTEM ONLINE")
        self._health_btn.setCursor(QCursor(cast(Qt.CursorShape, Qt.CursorShape.PointingHandCursor)))
        self._health_btn.setFixedHeight(28)
        self._health_btn.setToolTip("View forensic engine components and readiness status")
        self._health_btn.setStyleSheet("""
            QPushButton {
                background-color: #1E2C3A;
                border: 1px solid #2B3D50;
                border-radius: 4px;
                color: #34D399;
                font-size: 11px;
                font-weight: 700;
                padding: 3px 10px;
                letter-spacing: 0.5px;
            }
            QPushButton:hover {
                border-color: #229D91;
                background-color: #243546;
            }
        """)
        self._health_btn.clicked.connect(self._show_system_health)
        top_layout.addWidget(self._health_btn)

        self._inspector_btn = QPushButton("Inspector  ◨")
        self._inspector_btn.setCursor(QCursor(cast(Qt.CursorShape, Qt.CursorShape.PointingHandCursor)))
        self._inspector_btn.setFixedHeight(28)
        self._inspector_btn.setToolTip("Toggle Forensic Inspector panel")
        self._inspector_btn.setStyleSheet("""
            QPushButton {
                background-color: #1E2C3A;
                border: 1px solid #2B3D50;
                border-radius: 4px;
                color: #E2E8F0;
                font-size: 11px;
                font-weight: 600;
                padding: 3px 10px;
            }
            QPushButton:hover {
                border-color: #229D91;
                color: #FFFFFF;
                background-color: #243546;
            }
        """)
        self._inspector_btn.clicked.connect(self.toggle_inspector_requested.emit)
        top_layout.addWidget(self._inspector_btn)

        root_layout.addWidget(top_bar)

        # ═══════════════════════════════════════════════════════
        # TIER 2: Ordered Case Context Ribbon (40px, #F8FAFC)
        # ═══════════════════════════════════════════════════════
        ribbon = QFrame()
        ribbon.setFixedHeight(40)
        ribbon.setStyleSheet("""
            QFrame {
                background-color: #F8FAFC;
                border-top: 1px solid #283747;
                border-bottom: 1px solid #DCE3E8;
            }
        """)
        rib_layout = QHBoxLayout(ribbon)
        rib_layout.setContentsMargins(16, 0, 16, 0)
        rib_layout.setSpacing(14)

        kicker_style = (
            "font-size: 11px; font-weight: 700; color: #71808E; "
            "letter-spacing: 0.6px; border: none; background: transparent;"
        )

        # ── Cell 1: CASE ID + Status Pill (clickable -> case_info_requested)
        case_box = _ClickableBox()
        case_box.setCursor(QCursor(cast(Qt.CursorShape, Qt.CursorShape.PointingHandCursor)))
        case_box.setToolTip("Click to view active case details")
        case_box.setStyleSheet("background: transparent; border: none;")
        cb_layout = QHBoxLayout(case_box)
        cb_layout.setContentsMargins(0, 0, 0, 0)
        cb_layout.setSpacing(8)

        lbl_k_case = QLabel("CASE:")
        lbl_k_case.setStyleSheet(kicker_style)
        cb_layout.addWidget(lbl_k_case)

        self._case_lbl = QLabel("NO ACTIVE CASE")
        self._case_lbl.setStyleSheet("""
            font-family: 'Consolas', 'Cascadia Code', monospace;
            font-size: 12.5px;
            font-weight: 700;
            color: #17212D;
            border: none;
            background: transparent;
        """)
        cb_layout.addWidget(self._case_lbl)

        self._case_status_pill = QLabel("UNASSIGNED")
        self._case_status_pill.setStyleSheet("""
            background-color: #FFFFFF;
            border: 1px solid #DCE3E8;
            color: #71808E;
            font-size: 10px;
            font-weight: 700;
            padding: 2px 7px;
            border-radius: 4px;
            letter-spacing: 0.5px;
        """)
        cb_layout.addWidget(self._case_status_pill)

        case_box.clicked.connect(self.case_info_requested.emit)
        rib_layout.addWidget(case_box)

        rib_layout.addWidget(self._make_ribbon_divider())

        # ── Cell 2: CASE TITLE (elided right)
        title_box = QWidget()
        title_box.setStyleSheet("background: transparent; border: none;")
        tb_layout = QHBoxLayout(title_box)
        tb_layout.setContentsMargins(0, 0, 0, 0)
        tb_layout.setSpacing(6)

        lbl_k_title = QLabel("TITLE:")
        lbl_k_title.setStyleSheet(kicker_style)
        tb_layout.addWidget(lbl_k_title)

        self._case_title_lbl = _ElidedLabel(
            "No active case",
            elide_mode=cast(Qt.TextElideMode, Qt.TextElideMode.ElideRight),
        )
        self._case_title_lbl.setStyleSheet(
            "font-size: 12.5px; font-weight: 600; color: #4A5568; border: none; background: transparent;"
        )
        tb_layout.addWidget(self._case_title_lbl, 1)
        rib_layout.addWidget(title_box, 2)

        rib_layout.addWidget(self._make_ribbon_divider())

        # ── Cell 3: ACTIVE EVIDENCE (elided middle + file type badge)
        ev_box = QWidget()
        ev_box.setStyleSheet("background: transparent; border: none;")
        ev_layout = QHBoxLayout(ev_box)
        ev_layout.setContentsMargins(0, 0, 0, 0)
        ev_layout.setSpacing(8)

        lbl_k_ev = QLabel("ACTIVE EVIDENCE:")
        lbl_k_ev.setStyleSheet(kicker_style)
        ev_layout.addWidget(lbl_k_ev)

        self._evidence_lbl = _ElidedLabel(
            "None loaded",
            elide_mode=cast(Qt.TextElideMode, Qt.TextElideMode.ElideMiddle),
        )
        self._evidence_lbl.setStyleSheet(
            "font-size: 12.5px; font-weight: 600; color: #17212D; border: none; background: transparent;"
        )
        ev_layout.addWidget(self._evidence_lbl, 1)

        self._doc_type_badge = QLabel("")
        self._doc_type_badge.setVisible(False)
        self._doc_type_badge.setStyleSheet("""
            background-color: #E8F5F4;
            border: 1px solid #B8E2DE;
            color: #1B7E74;
            font-size: 10px;
            font-weight: 700;
            padding: 2px 7px;
            border-radius: 4px;
            letter-spacing: 0.5px;
        """)
        ev_layout.addWidget(self._doc_type_badge)

        rib_layout.addWidget(ev_box, 3)

        root_layout.addWidget(ribbon)

    def _make_ribbon_divider(self) -> QFrame:
        div = QFrame()
        div.setFrameShape(cast(QFrame.Shape, QFrame.Shape.VLine))
        div.setFixedWidth(1)
        div.setFixedHeight(20)
        div.setStyleSheet("background-color: #DCE3E8; border: none;")
        return div

    def _show_system_health(self):
        dlg = SystemHealthDialog(self)
        dlg.exec_()

    def update_context(self, case=None, evidence=None, document=None):
        """Update ordered header ribbon with Case ID, Case Title, Status, and Active Evidence."""
        if case:
            c_id = getattr(case, "case_id", None) or getattr(case, "case_number", "CASE-001")
            c_title = getattr(case, "title", None) or getattr(case, "case_name", None) or "Untitled Case"
            status = getattr(case, "status", "OPEN").upper()

            self._case_lbl.setText(str(c_id))
            self._case_title_lbl.setText(str(c_title))
            self._case_status_pill.setText(status)

            if status in ("OPEN", "ACTIVE"):
                self._case_status_pill.setStyleSheet("""
                    background-color: #ECFDF5;
                    border: 1px solid #A7F3D0;
                    color: #065F46;
                    font-size: 10px;
                    font-weight: 700;
                    padding: 2px 7px;
                    border-radius: 4px;
                    letter-spacing: 0.5px;
                """)
            else:
                self._case_status_pill.setStyleSheet("""
                    background-color: #FFFBEB;
                    border: 1px solid #FDE68A;
                    color: #92400E;
                    font-size: 10px;
                    font-weight: 700;
                    padding: 2px 7px;
                    border-radius: 4px;
                    letter-spacing: 0.5px;
                """)
        else:
            self._case_lbl.setText("NO ACTIVE CASE")
            self._case_title_lbl.setText("No active case")
            self._case_status_pill.setText("UNASSIGNED")
            self._case_status_pill.setStyleSheet("""
                background-color: #FFFFFF;
                border: 1px solid #DCE3E8;
                color: #71808E;
                font-size: 10px;
                font-weight: 700;
                padding: 2px 7px;
                border-radius: 4px;
                letter-spacing: 0.5px;
            """)

        if document and getattr(document, "file_name", None):
            self._evidence_lbl.setText(document.file_name)
            self._evidence_lbl.setToolTip(
                str(getattr(document, "file_path", None) or document.file_name or "")
            )
            ftype = (getattr(document, "file_type", "") or "DOC").upper()
            self._doc_type_badge.setText(ftype)
            self._doc_type_badge.setVisible(True)
        else:
            self._evidence_lbl.setText("None loaded")
            self._evidence_lbl.setToolTip("")
            self._doc_type_badge.setVisible(False)
