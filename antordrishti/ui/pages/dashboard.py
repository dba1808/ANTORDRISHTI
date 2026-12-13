"""
Antordrishti — Investigation Dashboard
Clinical institutional workstation dashboard with tabbed evidence intake,
3-card case insights strip, and searchable/filterable recent evidence grid.
"""

from typing import Optional, List, Dict, Any, cast
import os
import json
from datetime import datetime

from PyQt5.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QFrame, QGridLayout, QSizePolicy, QScrollArea, QTableWidget,
    QTableWidgetItem, QHeaderView, QTabWidget, QLineEdit, QButtonGroup
)
from PyQt5.QtCore import Qt, pyqtSignal, QSize
from PyQt5.QtGui import QCursor, QFont, QColor, QPainter, QFontMetrics, QDragEnterEvent, QDropEvent

from app.resources import get_icon, Icons
from ui.widgets.common import SectionLabel
from services.db_service import get_db, matches_workspace_kind
from services.file_service import format_file_size


class _ElidedCardLabel(QLabel):
    """Single-line elided label for KPI cards so long filenames never break layout bounds."""

    def __init__(self, text: str = "", elide_mode: Optional[Qt.TextElideMode] = None, parent=None):
        super().__init__(text, parent)
        self._full_text = text
        self._elide_mode: Qt.TextElideMode = (
            elide_mode
            if elide_mode is not None
            else cast(Qt.TextElideMode, Qt.TextElideMode.ElideMiddle)
        )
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
        w = min(fm.horizontalAdvance(self._full_text) + 4, 240)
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
            int(self.alignment()) | cast(int, Qt.AlignmentFlag.AlignVCenter),
            elided,
        )


class _IntakeDropZone(QFrame):
    """Drag-and-drop + browse evidence intake dropzone for Image or PDF tabs."""

    browse_clicked = pyqtSignal()
    file_dropped = pyqtSignal(str)

    def __init__(self, title: str, subtitle: str, formats: List[str],
                 accepted_exts: tuple, icon_name: str, parent=None):
        super().__init__(parent)
        self._accepted_exts = accepted_exts
        self.setAcceptDrops(True)
        self.setAttribute(
            cast(Qt.WidgetAttribute, Qt.WidgetAttribute.WA_StyledBackground), True
        )  # type: ignore[arg-type]
        self._set_default_style()

        layout = QHBoxLayout(self)
        layout.setContentsMargins(16, 10, 16, 10)
        layout.setSpacing(14)

        # Left icon badge
        icon_box = QLabel()
        icon_box.setFixedSize(44, 44)
        icon_box.setAlignment(cast(Qt.AlignmentFlag, Qt.AlignmentFlag.AlignCenter))
        icon_box.setStyleSheet("""
            background-color: #E8F5F4;
            border: 1px solid #B8E2DE;
            border-radius: 6px;
        """)
        icon_box.setPixmap(get_icon(icon_name, "#229D91", 22).pixmap(QSize(22, 22)))
        layout.addWidget(icon_box)

        # Middle text + format chips
        mid_col = QVBoxLayout()
        mid_col.setContentsMargins(0, 0, 0, 0)
        mid_col.setSpacing(3)

        lbl_t = QLabel(title)
        lbl_t.setWordWrap(True)
        lbl_t.setStyleSheet("font-size: 13px; font-weight: 700; color: #17212D; border: none; background: transparent;")
        mid_col.addWidget(lbl_t)

        lbl_s = QLabel(subtitle)
        lbl_s.setWordWrap(True)
        lbl_s.setStyleSheet("font-size: 11px; color: #4A5568; border: none; background: transparent;")
        mid_col.addWidget(lbl_s)

        chip_row = QHBoxLayout()
        chip_row.setContentsMargins(0, 2, 0, 0)
        chip_row.setSpacing(5)
        for fmt in formats:
            chip = QLabel(fmt)
            chip.setStyleSheet("""
                font-size: 10px;
                font-weight: 700;
                color: #1B7E74;
                background-color: #E8F5F4;
                border: 1px solid #B8E2DE;
                border-radius: 3px;
                padding: 1px 6px;
            """)
            chip_row.addWidget(chip)
        chip_row.addStretch()
        mid_col.addLayout(chip_row)

        layout.addLayout(mid_col, 1)

        # Right Browse Button
        btn_browse = QPushButton("Browse Files...")
        btn_browse.setCursor(QCursor(Qt.PointingHandCursor))
        btn_browse.setFixedHeight(32)
        btn_browse.setStyleSheet("""
            QPushButton {
                background-color: #229D91;
                color: #FFFFFF;
                border: 1px solid #1B7E74;
                border-radius: 4px;
                padding: 4px 14px;
                font-size: 12px;
                font-weight: 600;
            }
            QPushButton:hover {
                background-color: #1B7E74;
                border-color: #15625B;
            }
            QPushButton:pressed {
                background-color: #15625B;
            }
        """)
        btn_browse.clicked.connect(self.browse_clicked.emit)
        layout.addWidget(btn_browse)

    def _set_default_style(self):
        self.setStyleSheet("""
            _IntakeDropZone {
                background-color: #F8FAFC;
                border: 1.5px dashed #CBD5E1;
                border-radius: 6px;
            }
            _IntakeDropZone:hover {
                background-color: #F4FFFE;
                border: 1.5px dashed #229D91;
            }
        """)

    def _set_drag_style(self):
        self.setStyleSheet("""
            _IntakeDropZone {
                background-color: #E8F5F4;
                border: 1.5px dashed #229D91;
                border-radius: 6px;
            }
        """)

    def dragEnterEvent(self, event: QDragEnterEvent):
        if event.mimeData().hasUrls():
            urls = event.mimeData().urls()
            if urls:
                path = urls[0].toLocalFile().lower()
                if any(path.endswith(ext) for ext in self._accepted_exts):
                    event.acceptProposedAction()
                    self._set_drag_style()
                    return
        event.ignore()

    def dragLeaveEvent(self, event):
        self._set_default_style()
        super().dragLeaveEvent(event)

    def dropEvent(self, event: QDropEvent):
        self._set_default_style()
        if event.mimeData().hasUrls():
            path = event.mimeData().urls()[0].toLocalFile()
            if path and any(path.lower().endswith(ext) for ext in self._accepted_exts):
                self.file_dropped.emit(path)
                event.acceptProposedAction()


class _QuickActionBtn(QPushButton):
    """Compact quick action button."""

    def __init__(self, text: str, icon_name: str, tooltip: str, is_primary: bool = False, parent=None):
        super().__init__(parent)
        self.setText(text)
        self.icon_name = icon_name
        self.is_primary = is_primary
        self.setToolTip(tooltip)
        self.setCursor(cast(Qt.CursorShape, Qt.CursorShape.PointingHandCursor))
        self.setFixedHeight(34)
        self.update_style(is_primary)

    def update_style(self, is_primary: bool):
        self.is_primary = is_primary
        if is_primary:
            self.setIcon(get_icon(self.icon_name, "#FFFFFF", 16))
            self.setStyleSheet("""
                QPushButton {
                    background-color: #229D91;
                    border: 1px solid #1B7E74;
                    border-radius: 5px;
                    text-align: left;
                    padding: 4px 12px;
                    font-size: 12px;
                    font-weight: 700;
                    color: #FFFFFF;
                }
                QPushButton:hover { background-color: #1B7E74; border-color: #15625B; }
                QPushButton:pressed { background-color: #15625B; }
            """)
        else:
            self.setIcon(get_icon(self.icon_name, "#229D91", 16))
            self.setStyleSheet("""
                QPushButton {
                    background-color: #FFFFFF;
                    border: 1px solid #DCE3E8;
                    border-radius: 5px;
                    text-align: left;
                    padding: 4px 12px;
                    font-size: 12px;
                    font-weight: 500;
                    color: #17212D;
                }
                QPushButton:hover { background-color: #F8FAFC; border-color: #229D91; }
                QPushButton:pressed { background-color: #E8F5F4; }
            """)


class DashboardPage(QWidget):
    """Main investigation dashboard page."""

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
        self.setAttribute(
            cast(Qt.WidgetAttribute, Qt.WidgetAttribute.WA_StyledBackground), True
        )
        self.setStyleSheet("background-color: #F3F6F8;")

        self._current_context = None
        self._workspace_mode = ""
        self._recent_paths: List[str] = []
        self._all_recent_records: List[Dict[str, Any]] = []
        self._active_filter_type = "All"

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # ── Top tab bar ───────────────────────────────────────────
        self._tabs = QTabWidget()
        self._tabs.setDocumentMode(True)
        self._tabs.setIconSize(QSize(14, 14))
        self._tabs.setStyleSheet("""
            QTabWidget::pane {
                border: none;
                background-color: #F3F6F8;
            }
            QTabBar {
                background-color: #FFFFFF;
                border-bottom: 1px solid #DCE3E8;
            }
            QTabBar::tab {
                background-color: rgba(248, 250, 252, 0.7);
                border: 1px solid transparent;
                border-radius: 6px;
                padding: 8px 18px;
                font-size: 12px;
                font-weight: 600;
                color: #71808E;
                margin: 5px 4px;
            }
            QTabBar::tab:selected {
                background-color: rgba(232, 245, 244, 0.85);
                color: #1B7E74;
                border: 1px solid #B8E2DE;
            }
            QTabBar::tab:hover:!selected {
                color: #17212D;
                background-color: #F8FAFC;
            }
            QTabWidget > QWidget {
                background-color: #F3F6F8;
            }
        """)

        self._tabs.addTab(self._build_overview_tab(), get_icon(Icons.DASHBOARD, "#229D91"), "Overview")
        self._tabs.addTab(self._build_actions_tab(), get_icon(Icons.ANALYSIS, "#229D91"), "Quick Actions")

        outer.addWidget(self._tabs, 1)

        # Initial data load
        self._load_recent_table()

    # ── Tab 1: Overview ───────────────────────────────────────────

    def _build_overview_tab(self) -> QWidget:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(cast(QFrame.Shape, QFrame.Shape.NoFrame))
        scroll.setHorizontalScrollBarPolicy(
            cast(Qt.ScrollBarPolicy, Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        )
        scroll.setStyleSheet("background-color: #F3F6F8; border: none;")

        container = QWidget()
        container.setStyleSheet("background-color: #F3F6F8;")
        layout = QVBoxLayout(container)
        layout.setContentsMargins(20, 16, 20, 18)
        layout.setSpacing(14)

        # ── Section 1: Tabbed Evidence Intake ─────────────────────
        self._intake_hdr = QLabel("EVIDENCE INTAKE")
        self._intake_hdr.setStyleSheet(
            "font-size: 11px; font-weight: 700; color: #71808E; letter-spacing: 0.6px;"
        )
        layout.addWidget(self._intake_hdr)

        self._intake_tabs = QTabWidget()
        self._intake_tabs.setFixedHeight(160)
        self._intake_tabs.setStyleSheet("""
            QTabWidget::pane {
                background-color: #FFFFFF;
                border: 1px solid #DCE3E8;
                border-radius: 6px;
                border-top-left-radius: 0px;
            }
            QTabBar::tab {
                background-color: #F8FAFC;
                border: 1px solid #DCE3E8;
                border-bottom: none;
                padding: 6px 16px;
                margin-right: 3px;
                font-size: 12px;
                font-weight: 600;
                color: #71808E;
                border-top-left-radius: 5px;
                border-top-right-radius: 5px;
            }
            QTabBar::tab:selected {
                background-color: #FFFFFF;
                color: #17212D;
                border-bottom: 2px solid #229D91;
            }
            QTabBar::tab:hover:!selected {
                color: #17212D;
                background-color: #F3F6F8;
            }
        """)

        img_tab = self._build_intake_tab_content(
            drop_title="Open Image Evidence",
            drop_subtitle="Drag & drop a questioned raster image or browse from disk",
            formats=["JPG", "PNG", "TIFF", "BMP", "WEBP"],
            exts=(".jpg", ".jpeg", ".png", ".tiff", ".tif", ".bmp", ".webp"),
            icon_name=Icons.IMAGE_FORENSICS,
            on_browse=self.open_image_clicked.emit,
            pipeline_title="IMAGE INGESTION PROTOCOL"
        )
        pdf_tab = self._build_intake_tab_content(
            drop_title="Open PDF & Scanned Document",
            drop_subtitle="Drag & drop a multi-page vector or scanned PDF file",
            formats=["PDF", "Scanned", "Vector"],
            exts=(".pdf",),
            icon_name=Icons.DOCUMENT,
            on_browse=self.open_pdf_clicked.emit,
            pipeline_title="PDF INGESTION PROTOCOL"
        )

        self._intake_tabs.addTab(img_tab, "Image Intake")
        self._intake_tabs.addTab(pdf_tab, "PDF & Document Intake")
        layout.addWidget(self._intake_tabs)

        # ── Section 2: 3-Card Case Insights Strip ─────────────────
        insights_hdr = QLabel("CASE INSIGHTS")
        insights_hdr.setStyleSheet(
            "font-size: 11px; font-weight: 700; color: #71808E; letter-spacing: 0.6px; margin-top: 2px;"
        )
        layout.addWidget(insights_hdr)

        insights_row = QHBoxLayout()
        insights_row.setSpacing(12)

        # Card 1: Active Document
        c1, self._card_doc_val, self._card_doc_sub = self._make_insight_card(
            title="ACTIVE DOCUMENT",
            default_val="None loaded",
            default_sub="Select or import an evidence file",
            obj_name="active_ev"
        )
        insights_row.addWidget(c1, 1)

        # Card 2: Integrity Verification
        c2, self._card_integ_val, self._card_integ_sub = self._make_insight_card(
            title="INTEGRITY VERIFICATION",
            default_val="PENDING",
            default_sub="SHA-256: —",
            obj_name="case_status",
            mono_sub=True
        )
        insights_row.addWidget(c2, 1)

        # Card 3: Anomalies & Flags
        c3, self._card_flags_val, self._card_flags_sub = self._make_insight_card(
            title="ANOMALIES & FLAGS",
            default_val="—",
            default_sub="Awaiting document ingestion",
            obj_name="eng_status"
        )
        insights_row.addWidget(c3, 1)

        layout.addLayout(insights_row)

        # Keep legacy compatibility attributes for callers inspecting objectNames
        self._lbl_case_id = QLabel("No active case")
        self._lbl_case_id.setObjectName("case_id")
        self._lbl_case_id.setVisible(False)
        self._lbl_case_name = QLabel("—")
        self._lbl_case_name.setObjectName("case_name")
        self._lbl_case_name.setVisible(False)
        self._lbl_case_status = self._card_integ_val
        self._lbl_eng_status = self._card_flags_val
        self._lbl_active_ev = self._card_doc_val

        # ── Section 3: Upgraded Recent Evidence Grid ──────────────
        rec_top = QHBoxLayout()
        rec_top.setContentsMargins(0, 2, 0, 0)
        rec_top.setSpacing(10)

        self._rec_lbl = QLabel("RECENT EVIDENCE")
        self._rec_lbl.setStyleSheet(
            "font-size: 11px; font-weight: 700; color: #71808E; letter-spacing: 0.6px;"
        )
        rec_top.addWidget(self._rec_lbl)
        rec_top.addStretch()
        layout.addLayout(rec_top)

        # Filter & Search Toolbar (34px)
        filter_bar = QFrame()
        filter_bar.setFixedHeight(34)
        filter_bar.setStyleSheet("background: transparent; border: none;")
        fb_lay = QHBoxLayout(filter_bar)
        fb_lay.setContentsMargins(0, 0, 0, 0)
        fb_lay.setSpacing(5)

        self._search_edit = QLineEdit()
        self._search_edit.setPlaceholderText("Search evidence...")
        self._search_edit.setClearButtonEnabled(True)
        self._search_edit.setFixedHeight(30)
        self._search_edit.setMinimumWidth(110)
        self._search_edit.setMaximumWidth(230)
        self._search_edit.setStyleSheet("""
            QLineEdit {
                background-color: #FFFFFF;
                border: 1px solid #DCE3E8;
                border-radius: 4px;
                padding: 3px 8px;
                font-size: 12px;
                color: #17212D;
            }
            QLineEdit:focus {
                border: 1.5px solid #229D91;
            }
        """)
        self._search_edit.textChanged.connect(self._apply_recent_filters)
        fb_lay.addWidget(self._search_edit, 1)

        self._filter_group = QButtonGroup(self)
        self._filter_group.setExclusive(True)
        self._filter_btns: Dict[str, QPushButton] = {}

        for fname in ["All", "PDF", "Images", "Flagged", "Verified"]:
            pbtn = QPushButton(fname)
            pbtn.setCheckable(True)
            pbtn.setCursor(QCursor(Qt.PointingHandCursor))
            pbtn.setFixedHeight(28)
            pbtn.setStyleSheet("""
                QPushButton {
                    background-color: #FFFFFF;
                    border: 1px solid #DCE3E8;
                    border-radius: 4px;
                    padding: 2px 8px;
                    font-size: 11px;
                    font-weight: 500;
                    color: #4A5568;
                }
                QPushButton:hover {
                    background-color: #F8FAFC;
                    border-color: #229D91;
                    color: #17212D;
                }
                QPushButton:checked {
                    background-color: #E8F5F4;
                    border: 1px solid #229D91;
                    color: #1B7E74;
                    font-weight: 700;
                }
            """)
            if fname == "All":
                pbtn.setChecked(True)
            pbtn.clicked.connect(lambda _, f=fname: self._on_filter_pill_clicked(f))
            self._filter_group.addButton(pbtn)
            self._filter_btns[fname] = pbtn
            fb_lay.addWidget(pbtn)

        fb_lay.addStretch()

        refresh_btn = QPushButton("↻ Refresh")
        refresh_btn.setCursor(QCursor(Qt.PointingHandCursor))
        refresh_btn.setFixedHeight(28)
        refresh_btn.setStyleSheet("""
            QPushButton {
                background-color: #FFFFFF;
                border: 1px solid #DCE3E8;
                border-radius: 4px;
                font-size: 11px;
                font-weight: 600;
                color: #229D91;
                padding: 2px 8px;
            }
            QPushButton:hover {
                background-color: #E8F5F4;
                border-color: #229D91;
                color: #1B7E74;
            }
        """)
        refresh_btn.clicked.connect(self._load_recent_table)
        fb_lay.addWidget(refresh_btn)

        layout.addWidget(filter_bar)

        # Table Container
        table_wrap = QFrame()
        table_wrap.setStyleSheet("""
            QFrame {
                background-color: #FFFFFF;
                border: 1px solid #DCE3E8;
                border-radius: 6px;
            }
        """)
        tw_lay = QVBoxLayout(table_wrap)
        tw_lay.setContentsMargins(0, 0, 0, 0)
        tw_lay.setSpacing(0)

        self._table = QTableWidget(0, 6)
        self._table.setHorizontalHeaderLabels(
            ["#", "DOCUMENT NAME", "TYPE", "SIZE / PAGES", "STATUS", "ACTIONS"]
        )
        hh = self._table.horizontalHeader()
        hh.setSectionResizeMode(0, cast(QHeaderView.ResizeMode, QHeaderView.ResizeMode.Fixed))
        self._table.setColumnWidth(0, 34)
        hh.setSectionResizeMode(1, cast(QHeaderView.ResizeMode, QHeaderView.ResizeMode.Stretch))
        hh.setSectionResizeMode(2, cast(QHeaderView.ResizeMode, QHeaderView.ResizeMode.ResizeToContents))
        hh.setSectionResizeMode(3, cast(QHeaderView.ResizeMode, QHeaderView.ResizeMode.ResizeToContents))
        hh.setSectionResizeMode(4, cast(QHeaderView.ResizeMode, QHeaderView.ResizeMode.ResizeToContents))
        hh.setSectionResizeMode(5, cast(QHeaderView.ResizeMode, QHeaderView.ResizeMode.Fixed))
        self._table.setColumnWidth(5, 122)

        self._table.verticalHeader().setVisible(False)
        self._table.setTextElideMode(cast(Qt.TextElideMode, Qt.TextElideMode.ElideMiddle))
        self._table.setSelectionBehavior(
            cast(QTableWidget.SelectionBehavior, QTableWidget.SelectionBehavior.SelectRows)
        )
        self._table.setSelectionMode(
            cast(QTableWidget.SelectionMode, QTableWidget.SelectionMode.SingleSelection)
        )
        self._table.setEditTriggers(
            cast(QTableWidget.EditTriggers, QTableWidget.EditTrigger.NoEditTriggers)
        )
        self._table.setAlternatingRowColors(True)
        self._table.setShowGrid(False)
        self._table.setFocusPolicy(cast(Qt.FocusPolicy, Qt.FocusPolicy.NoFocus))
        self._table.cellDoubleClicked.connect(self._on_table_double_clicked)
        self._table.setStyleSheet("""
            QTableWidget {
                background-color: #FFFFFF;
                border: none;
                outline: none;
                gridline-color: transparent;
            }
            QTableWidget::item {
                padding: 0px 10px;
                border-bottom: 1px solid #E8EEF3;
                color: #17212D;
                font-size: 12px;
            }
            QTableWidget::item:selected {
                background-color: #E8F5F4;
                color: #17212D;
            }
            QTableWidget::item:alternate {
                background-color: #F8FAFC;
            }
            QHeaderView::section {
                background-color: #F8FAFC;
                color: #71808E;
                font-size: 10.5px;
                font-weight: 700;
                border: none;
                border-bottom: 1px solid #DCE3E8;
                padding: 7px 10px;
                letter-spacing: 0.6px;
            }
        """)

        tw_lay.addWidget(self._table)
        layout.addWidget(table_wrap, 1)

        scroll.setWidget(container)
        return scroll

    def _build_intake_tab_content(
        self,
        drop_title: str,
        drop_subtitle: str,
        formats: List[str],
        exts: tuple,
        icon_name: str,
        on_browse,
        pipeline_title: str,
    ) -> QWidget:
        """Build 3:2 split intake tab with dropzone left and ingestion pre-check summary right."""
        tab = QWidget()
        tab.setStyleSheet("background-color: #FFFFFF;")
        row = QHBoxLayout(tab)
        row.setContentsMargins(10, 8, 10, 8)
        row.setSpacing(10)

        drop_zone = _IntakeDropZone(
            title=drop_title,
            subtitle=drop_subtitle,
            formats=formats,
            accepted_exts=exts,
            icon_name=icon_name,
        )
        drop_zone.browse_clicked.connect(on_browse)
        drop_zone.file_dropped.connect(self.document_selected.emit)
        row.addWidget(drop_zone, 3)

        info_box = QFrame()
        info_box.setMinimumWidth(175)
        info_box.setStyleSheet("""
            QFrame {
                background-color: #F8FAFC;
                border: 1px solid #E8EEF3;
                border-radius: 6px;
            }
        """)
        ib_lay = QVBoxLayout(info_box)
        ib_lay.setContentsMargins(10, 8, 10, 8)
        ib_lay.setSpacing(3)

        hdr = QLabel(pipeline_title)
        hdr.setWordWrap(True)
        hdr.setStyleSheet("font-size: 9.5px; font-weight: 700; color: #71808E; letter-spacing: 0.5px; border: none;")
        ib_lay.addWidget(hdr)

        for step in [
            "SHA-256 & MD5 Digest",
            "EXIF / PDF Metadata",
            "Case Vault Registration",
        ]:
            s_lbl = QLabel(f"✓  {step}")
            s_lbl.setWordWrap(True)
            s_lbl.setStyleSheet("font-size: 11px; font-weight: 500; color: #4A5568; border: none;")
            ib_lay.addWidget(s_lbl)

        note = QLabel("Read-only immutable intake")
        note.setWordWrap(True)
        note.setStyleSheet("font-size: 10px; color: #71808E; font-style: italic; border: none;")
        ib_lay.addWidget(note)
        ib_lay.addStretch()

        row.addWidget(info_box, 2)
        return tab

    def _make_insight_card(
        self, title: str, default_val: str, default_sub: str, obj_name: str, mono_sub: bool = False
    ) -> tuple:
        card = QFrame()
        card.setFixedHeight(84)
        card.setStyleSheet("""
            QFrame {
                background-color: #FFFFFF;
                border: 1px solid #DCE3E8;
                border-radius: 6px;
            }
        """)
        c_lay = QVBoxLayout(card)
        c_lay.setContentsMargins(14, 10, 14, 10)
        c_lay.setSpacing(3)

        lbl_t = QLabel(title)
        lbl_t.setStyleSheet("font-size: 10px; font-weight: 700; color: #71808E; letter-spacing: 0.6px; border: none;")
        c_lay.addWidget(lbl_t)

        lbl_v = _ElidedCardLabel(
            default_val, elide_mode=cast(Qt.TextElideMode, Qt.TextElideMode.ElideMiddle)
        )
        lbl_v.setObjectName(obj_name)
        lbl_v.setStyleSheet("font-size: 13.5px; font-weight: 700; color: #17212D; border: none;")
        c_lay.addWidget(lbl_v)

        lbl_s = _ElidedCardLabel(
            default_sub, elide_mode=cast(Qt.TextElideMode, Qt.TextElideMode.ElideRight)
        )
        if mono_sub:
            lbl_s.setStyleSheet(
                "font-family: 'Consolas', 'Cascadia Code', monospace; font-size: 11px; color: #4A5568; border: none;"
            )
        else:
            lbl_s.setStyleSheet("font-size: 11px; color: #71808E; border: none;")
        c_lay.addWidget(lbl_s)

        return card, lbl_v, lbl_s

    # ── Tab 2: Quick Actions ──────────────────────────────────────

    def _build_actions_tab(self) -> QWidget:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(cast(QFrame.Shape, QFrame.Shape.NoFrame))
        scroll.setHorizontalScrollBarPolicy(
            cast(Qt.ScrollBarPolicy, Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        )
        scroll.setStyleSheet("background-color: #F3F6F8; border: none;")

        container = QWidget()
        container.setStyleSheet("background-color: #F3F6F8;")
        layout = QVBoxLayout(container)
        layout.setContentsMargins(24, 20, 24, 24)
        layout.setSpacing(14)

        layout.addWidget(SectionLabel("Case & Evidence"))

        grid1 = QGridLayout()
        grid1.setSpacing(10)
        case_actions = [
            ("New Case",            Icons.NEW_CASE,       "Create a new forensic case",   self.new_case_clicked,        False),
            ("Open Case",           Icons.OPEN,           "Open existing case",            self.open_case_clicked,       False),
            ("Import Document",     Icons.IMPORT,         "Import evidence document",      self.import_document_clicked, False),
            ("Scan Document",       Icons.SCAN,           "Acquire from scanner",          self.scan_document_clicked,   False),
            ("Capture from Camera", Icons.CAMERA_CAPTURE, "Capture with camera",           self.capture_camera_clicked,  False),
        ]
        self._qa_btns = {}
        for i, (text, icon, tip, signal, is_p) in enumerate(case_actions):
            btn = _QuickActionBtn(text, icon, tip, is_p)
            btn.clicked.connect(signal.emit)
            self._qa_btns[text] = btn
            grid1.addWidget(btn, i // 3, i % 3)
        layout.addLayout(grid1)

        layout.addWidget(SectionLabel("Analysis & Output"))

        grid2 = QGridLayout()
        grid2.setSpacing(10)
        analysis_actions = [
            ("Run Analysis",    Icons.ANALYSIS,   "Run forensic analysis pipeline", self.run_analysis_clicked,    True),
            ("Generate Report", Icons.REPORT_GEN, "Generate examination report",    self.generate_report_clicked, False),
        ]
        for i, (text, icon, tip, signal, is_p) in enumerate(analysis_actions):
            btn = _QuickActionBtn(text, icon, tip, is_p)
            btn.clicked.connect(signal.emit)
            self._qa_btns[text] = btn
            grid2.addWidget(btn, 0, i)
        grid2.setColumnStretch(2, 1)
        layout.addLayout(grid2)

        layout.addStretch()
        scroll.setWidget(container)
        return scroll

    def set_workspace_mode(self, mode: str):
        """Scope Dashboard intake, labels, filters, and recent history to 'image', 'pdf', or ''."""
        mode = (mode or "").strip().lower()
        if mode not in ("image", "pdf"):
            mode = ""
        self._workspace_mode = mode

        if mode == "image":
            self._intake_hdr.setText("IMAGE EVIDENCE INTAKE")
            self._rec_lbl.setText("IMAGE EXAMINATION HISTORY")
            self._intake_tabs.setTabVisible(0, True)
            self._intake_tabs.setTabVisible(1, False)
            self._intake_tabs.setCurrentIndex(0)
            self._filter_btns["PDF"].setVisible(False)
            self._filter_btns["Images"].setVisible(False)
            if self._active_filter_type in ("PDF", "Images"):
                self._active_filter_type = "All"
                self._filter_btns["All"].setChecked(True)
        elif mode == "pdf":
            self._intake_hdr.setText("PDF & DOCUMENT INTAKE")
            self._rec_lbl.setText("PDF EXAMINATION HISTORY")
            self._intake_tabs.setTabVisible(0, False)
            self._intake_tabs.setTabVisible(1, True)
            self._intake_tabs.setCurrentIndex(1)
            self._filter_btns["PDF"].setVisible(False)
            self._filter_btns["Images"].setVisible(False)
            if self._active_filter_type in ("PDF", "Images"):
                self._active_filter_type = "All"
                self._filter_btns["All"].setChecked(True)
        else:
            self._intake_hdr.setText("EVIDENCE INTAKE")
            self._rec_lbl.setText("RECENT EVIDENCE")
            self._intake_tabs.setTabVisible(0, True)
            self._intake_tabs.setTabVisible(1, True)
            self._filter_btns["PDF"].setVisible(True)
            self._filter_btns["Images"].setVisible(True)

        self._load_recent_table()

    # ── Context Updates ───────────────────────────────────────────

    def set_current_context(self, context):
        """Update dashboard insights strip and recent evidence when case or document changes."""
        self._current_context = context
        if context and context.case:
            case_title = getattr(context.case, "case_name", None) or getattr(context.case, "title", None) or "Untitled Case"
            case_num = getattr(context.case, "case_id", None) or getattr(context.case, "case_number", None) or "—"
            self._lbl_case_id.setText(str(case_num))
            self._lbl_case_name.setText(str(case_title))
        else:
            self._lbl_case_id.setText("No active case")
            self._lbl_case_name.setText("—")

        if context and context.document:
            doc = context.document
            ftype = (getattr(doc, "file_type", "") or self._guess_ext(doc.file_path)).upper()
            pages = max(1, getattr(doc, "page_count", 1) or 1)
            size_str = format_file_size(doc.file_size) if getattr(doc, "file_size", 0) else "—"
            self._card_doc_val.setText(doc.file_name)
            self._card_doc_val.setToolTip(doc.file_path)
            self._card_doc_sub.setText(f"{ftype}  •  {pages} page{'s' if pages != 1 else ''}  •  {size_str}")

            integ = getattr(doc, "integrity_status", "") or "PENDING"
            sha_prefix = f"SHA-256: {doc.sha256[:16]}..." if getattr(doc, "sha256", "") else "SHA-256: Pending"
            self._card_integ_val.setText(integ.upper())
            self._card_integ_sub.setText(sha_prefix)
            self._card_integ_sub.setToolTip(getattr(doc, "sha256", "") or "")
            if "VERIFIED" in integ.upper():
                self._card_integ_val.setStyleSheet("font-size: 13.5px; font-weight: 700; color: #065F46; border: none;")
            elif "CHANGED" in integ.upper() or "MISMATCH" in integ.upper() or "ERROR" in integ.upper():
                self._card_integ_val.setStyleSheet("font-size: 13.5px; font-weight: 700; color: #991B1B; border: none;")
            else:
                self._card_integ_val.setStyleSheet("font-size: 13.5px; font-weight: 700; color: #92400E; border: none;")

            flags = getattr(doc, "forensic_flags", None) or []
            if len(flags) == 0:
                self._card_flags_val.setText("0 Forensic Flags")
                self._card_flags_val.setStyleSheet("font-size: 13.5px; font-weight: 700; color: #065F46; border: none;")
                self._card_flags_sub.setText("No metadata or format anomalies")
                self._card_flags_sub.setToolTip("")
            else:
                self._card_flags_val.setText(f"{len(flags)} Metadata/Format Flag{'s' if len(flags) != 1 else ''}")
                self._card_flags_val.setStyleSheet("font-size: 13.5px; font-weight: 700; color: #92400E; border: none;")
                self._card_flags_sub.setText(str(flags[0]))
                self._card_flags_sub.setToolTip("\n".join(str(f) for f in flags))

            if "Run Analysis" in self._qa_btns:
                self._qa_btns["Run Analysis"].update_style(is_primary=True)
            self.add_recent_document(doc.file_path)
        else:
            self._card_doc_val.setText("None loaded")
            self._card_doc_sub.setText("Select or import an evidence file")
            self._card_integ_val.setText("PENDING")
            self._card_integ_val.setStyleSheet("font-size: 13.5px; font-weight: 700; color: #71808E; border: none;")
            self._card_integ_sub.setText("SHA-256: —")
            self._card_flags_val.setText("—")
            self._card_flags_val.setStyleSheet("font-size: 13.5px; font-weight: 700; color: #71808E; border: none;")
            self._card_flags_sub.setText("Awaiting document ingestion")
            if "Run Analysis" in self._qa_btns:
                self._qa_btns["Run Analysis"].update_style(is_primary=False)

    def add_recent_document(self, path: str):
        """Register a recent document and refresh the table."""
        if path in self._recent_paths:
            self._recent_paths.remove(path)
        self._recent_paths.insert(0, path)
        self._load_recent_table()

    def _on_filter_pill_clicked(self, filter_name: str):
        self._active_filter_type = filter_name
        self._apply_recent_filters()

    def _load_recent_table(self):
        """Fetch recent documents and real evidence/flag metadata from SQLite vault."""
        ev_by_path: Dict[str, Dict[str, Any]] = {}
        flags_by_path: Dict[str, List[str]] = {}
        recent_rows: List[Dict[str, Any]] = []

        try:
            db = get_db()
            recent_rows = db.get_recent_files(limit=20, workspace_kind=self._workspace_mode)
            ev_rows = db.get_dashboard_evidence_rows(workspace_kind=self._workspace_mode)
            for d in ev_rows:
                fp = os.path.normpath(d.get("file_path", ""))
                if fp and fp not in ev_by_path:
                    ev_by_path[fp] = d
            meta_rows = db.get_dashboard_metadata_flags()
            for mr in meta_rows:
                fp = os.path.normpath(mr["file_path"] or "")
                if fp and fp not in flags_by_path:
                    try:
                        flags_by_path[fp] = json.loads(mr["flags_json"] or "[]")
                    except Exception:
                        flags_by_path[fp] = []
        except Exception:
            pass

        all_docs: List[Dict[str, Any]] = []
        seen_paths = set()

        def _append_record(p: str, fn: str, ft: str):
            norm_p = os.path.normpath(p)
            if not p or norm_p in seen_paths:
                return
            eff_type = (ft or self._guess_ext(p)).upper()
            if not matches_workspace_kind(eff_type, p, self._workspace_mode):
                return
            seen_paths.add(norm_p)

            ev = ev_by_path.get(norm_p, {})
            fsize = ev.get("file_size") or (os.path.getsize(p) if os.path.exists(p) else 0)
            pages = ev.get("page_count") or 1
            raw_status = (ev.get("status") or "").strip()
            flags = flags_by_path.get(norm_p, [])

            if not raw_status:
                raw_status = "PENDING" if not ev.get("sha256") else "INTEGRITY VERIFIED"

            all_docs.append({
                "file_path": p,
                "file_name": fn or os.path.basename(p),
                "file_type": eff_type,
                "file_size": fsize,
                "page_count": pages,
                "status": raw_status,
                "flags": flags,
            })

        for r in recent_rows:
            p = r.get("file_path", "")
            _append_record(p, r.get("file_name", ""), r.get("file_type", ""))

        for p in self._recent_paths:
            _append_record(p, os.path.basename(p), self._guess_ext(p))

        self._all_recent_records = all_docs
        self._apply_recent_filters()

    def _apply_recent_filters(self):
        """Filter recent evidence rows by live search query and active pill."""
        query = self._search_edit.text().strip().lower() if hasattr(self, "_search_edit") else ""
        ftype_filter = self._active_filter_type

        filtered = []
        for rec in self._all_recent_records:
            if query and query not in rec["file_name"].lower() and query not in rec["file_path"].lower():
                continue

            ft = rec["file_type"].upper()
            is_pdf = ft == "PDF" or rec["file_path"].lower().endswith(".pdf")
            status_up = rec["status"].upper()
            has_flags = len(rec["flags"]) > 0 or "CHANGED" in status_up or "MISMATCH" in status_up

            if ftype_filter == "PDF" and not is_pdf:
                continue
            elif ftype_filter == "Images" and is_pdf:
                continue
            elif ftype_filter == "Flagged" and not has_flags:
                continue
            elif ftype_filter == "Verified" and "VERIFIED" not in status_up:
                continue

            filtered.append(rec)

        self._render_recent_table(filtered)

    def _render_recent_table(self, docs: List[Dict[str, Any]]):
        """Populate the 6-column recent evidence table cleanly without ghost cell widgets."""
        # Clear existing cell widgets & spans synchronously so none float on viewport
        for r in range(self._table.rowCount()):
            for c in range(self._table.columnCount()):
                w = self._table.cellWidget(r, c)
                if w is not None:
                    self._table.removeCellWidget(r, c)
                    w.hide()
                    w.setParent(None)
                    w.deleteLater()
        self._table.clearSpans()
        self._table.clearContents()
        self._table.setRowCount(0)

        if not docs:
            self._table.setRowCount(1)
            self._table.setSpan(0, 0, 1, 6)
            empty_msg = (
                "  No matching evidence files found."
                if self._all_recent_records
                else "  No evidence documents in vault yet. Open a document to begin."
            )
            msg = QTableWidgetItem(empty_msg)
            msg.setForeground(QColor("#71808E"))
            msg.setFont(QFont("Segoe UI", 10))
            self._table.setItem(0, 0, msg)
            self._table.setRowHeight(0, 56)
            return

        self._table.setRowCount(len(docs))

        for row, doc in enumerate(docs):
            p = doc["file_path"]
            is_pdf = doc["file_type"] == "PDF" or p.lower().endswith(".pdf")
            icon_name = Icons.DOCUMENT if is_pdf else Icons.IMAGE_FORENSICS
            type_label = "PDF" if is_pdf else (doc["file_type"] or "IMG")

            # 0. Row index
            item_idx = QTableWidgetItem(str(row + 1))
            item_idx.setTextAlignment(cast(int, Qt.AlignmentFlag.AlignCenter))
            item_idx.setForeground(QColor("#71808E"))
            item_idx.setFont(QFont("Consolas", 9))
            item_idx.setData(cast(int, Qt.ItemDataRole.UserRole), p)
            self._table.setItem(row, 0, item_idx)

            # 1. Document Name
            item_doc = QTableWidgetItem(f" {doc['file_name']}")
            item_doc.setIcon(get_icon(icon_name, "#229D91", 15))
            item_doc.setFont(QFont("Segoe UI", 9, cast(int, QFont.Weight.DemiBold)))
            item_doc.setToolTip(p)
            item_doc.setData(cast(int, Qt.ItemDataRole.UserRole), p)
            self._table.setItem(row, 1, item_doc)

            # 2. Type
            item_fmt = QTableWidgetItem(type_label)
            item_fmt.setTextAlignment(cast(int, Qt.AlignmentFlag.AlignCenter))
            item_fmt.setFont(QFont("Segoe UI", 8, cast(int, QFont.Weight.Bold)))
            item_fmt.setForeground(QColor("#1B7E74"))
            self._table.setItem(row, 2, item_fmt)

            # 3. Size / Pages
            size_txt = format_file_size(doc["file_size"]) if doc["file_size"] else "—"
            pages = max(1, int(doc.get("page_count") or 1))
            sp_str = f"{size_txt} • {pages}p" if is_pdf else size_txt
            item_sp = QTableWidgetItem(sp_str)
            item_sp.setTextAlignment(cast(int, Qt.AlignmentFlag.AlignCenter))
            item_sp.setFont(QFont("Segoe UI", 9))
            item_sp.setForeground(QColor("#4A5568"))
            self._table.setItem(row, 3, item_sp)

            # 4. Integrity Status Pill Badge
            status_up = doc["status"].upper()
            if "CHANGED" in status_up or "MISMATCH" in status_up or "ERROR" in status_up:
                pill_text = "CHANGED"
                pill_tip = status_up
                p_fg, p_bg, p_bd = "#991B1B", "#FEF2F2", "#FECACA"
            elif doc["flags"]:
                pill_text = f"FLAGGED ({len(doc['flags'])})"
                pill_tip = "\n".join(str(f) for f in doc["flags"])
                p_fg, p_bg, p_bd = "#92400E", "#FFFBEB", "#FDE68A"
            elif "VERIFIED" in status_up:
                pill_text = "VERIFIED"
                pill_tip = "INTEGRITY VERIFIED"
                p_fg, p_bg, p_bd = "#065F46", "#ECFDF5", "#A7F3D0"
            else:
                pill_text = status_up or "PENDING"
                pill_tip = pill_text
                p_fg, p_bg, p_bd = "#71808E", "#F8FAFC", "#DCE3E8"

            pill_wrap = QWidget()
            pill_wrap.setStyleSheet("background: transparent;")
            pw_lay = QHBoxLayout(pill_wrap)
            pw_lay.setContentsMargins(4, 4, 4, 4)
            pw_lay.setAlignment(cast(Qt.AlignmentFlag, Qt.AlignmentFlag.AlignCenter))

            pill_lbl = QLabel(pill_text)
            pill_lbl.setToolTip(pill_tip)
            pill_lbl.setStyleSheet(f"""
                background-color: {p_bg};
                color: {p_fg};
                border: 1px solid {p_bd};
                border-radius: 4px;
                font-size: 10px;
                font-weight: 700;
                padding: 2px 7px;
            """)
            pw_lay.addWidget(pill_lbl)
            self._table.setCellWidget(row, 4, pill_wrap)

            # 5. Actions (Open + Inspect)
            act_wrap = QWidget()
            act_wrap.setStyleSheet("background: transparent;")
            aw_lay = QHBoxLayout(act_wrap)
            aw_lay.setContentsMargins(4, 4, 4, 4)
            aw_lay.setSpacing(4)
            aw_lay.setAlignment(cast(Qt.AlignmentFlag, Qt.AlignmentFlag.AlignCenter))

            btn_open = QPushButton("Open")
            btn_open.setCursor(QCursor(cast(Qt.CursorShape, Qt.CursorShape.PointingHandCursor)))
            btn_open.setFixedHeight(24)
            btn_open.setStyleSheet("""
                QPushButton {
                    background-color: #E8F5F4;
                    border: 1px solid #B8E2DE;
                    border-radius: 4px;
                    color: #1B7E74;
                    font-size: 11px;
                    font-weight: 600;
                    padding: 1px 6px;
                }
                QPushButton:hover {
                    background-color: #229D91;
                    color: #FFFFFF;
                    border-color: #1B7E74;
                }
            """)
            btn_open.clicked.connect(lambda _, path_to_open=p: self.document_selected.emit(path_to_open))

            btn_inspect = QPushButton("Inspect")
            btn_inspect.setCursor(QCursor(cast(Qt.CursorShape, Qt.CursorShape.PointingHandCursor)))
            btn_inspect.setFixedHeight(24)
            btn_inspect.setStyleSheet("""
                QPushButton {
                    background-color: #FFFFFF;
                    border: 1px solid #DCE3E8;
                    border-radius: 4px;
                    color: #17212D;
                    font-size: 11px;
                    font-weight: 600;
                    padding: 1px 6px;
                }
                QPushButton:hover {
                    background-color: #F8FAFC;
                    border-color: #229D91;
                    color: #1B7E74;
                }
            """)
            btn_inspect.clicked.connect(lambda _, path_to_open=p: self.document_selected.emit(path_to_open))

            aw_lay.addWidget(btn_open)
            aw_lay.addWidget(btn_inspect)
            self._table.setCellWidget(row, 5, act_wrap)
            self._table.setRowHeight(row, 40)

    def _on_table_double_clicked(self, row: int, column: int):
        item = self._table.item(row, 0)
        if item:
            file_path = item.data(cast(int, Qt.ItemDataRole.UserRole))
            if file_path:
                self.document_selected.emit(file_path)

    def _guess_ext(self, path: str) -> str:
        ext = os.path.splitext(path)[1].replace(".", "").upper()
        return ext or "DOC"
