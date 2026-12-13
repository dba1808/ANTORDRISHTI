"""
Antordrishti — Forensic Metadata Examination & Adaptive Preview Workspace
Two-column resizable workspace:
  Column 1 (Left / Portrait Preview):
    - Primary document/image viewer, PDF page navigation, zoom/fit/rotate.
    - Collapsible Extracted Objects & Embedded Streams strip + Return to Source button.
  Column 2 (Right / Forensic Examination):
    - Compact Health & Extraction Outcome Strip (non-blocking worker + SHA-256 verification).
    - Categorized examination views:
      Overview | EXIF | Camera & Device | Date & Time | GPS & Location |
      XMP | IPTC | MakerNotes / ICC | Thumbnail | Container / PDF |
      Consistency | Findings | Compare | Selected Stream | Raw Metadata
    - 4-column tables (Field | Extracted Value | Source | Status), search, copy, long-value inspector,
      JSON/TXT export, and immutable-safe derivative sanitization.
"""

import json
import logging
import os
import re
from typing import Dict, Any, List, Optional, Tuple

from PyQt5.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QSplitter, QLabel, QPushButton,
    QTableWidget, QTableWidgetItem, QHeaderView, QLineEdit, QScrollArea,
    QFrame, QFileDialog, QMessageBox, QTextEdit, QGridLayout, QStackedWidget,
    QApplication, QButtonGroup, QProgressBar, QListWidget, QListWidgetItem,
    QAbstractItemView
)
from PyQt5.QtCore import Qt, pyqtSignal, QThread, QSize
from PyQt5.QtGui import QFont, QColor, QCursor, QPixmap, QImage, QTextCursor

from ui.viewer.document_viewer import SingleGraphicsView
from ui.widgets.common import ActionButton
from ui.widgets.gps_map_widget import GpsForensicsPanel

# Forensic Services
from services.forensic_metadata_service import (
    examine_evidence_metadata,
    export_metadata_to_json,
    export_metadata_to_txt,
)
from services.metadata.correlation_engine import correlate_case_metadata
from services.file_service import is_supported_pdf, format_file_size
from services.metadata_service import sanitize_metadata
from services.document_service import render_page_image, render_thumbnail
from services.db_service import get_db, matches_workspace_kind

logger = logging.getLogger("antordrishti.metadata")

_RAW_DISPLAY_CHAR_LIMIT = 180_000


def extract_embedded_images_from_pdf(file_path: str) -> List[Dict[str, Any]]:
    """Extract embedded raster image objects from PDF container without altering evidence."""
    results = []
    if not file_path or not os.path.exists(file_path):
        return results

    try:
        try:
            import pymupdf as fitz  # type: ignore[import-not-found]
        except Exception:
            import fitz  # type: ignore[import-not-found]
        doc = fitz.open(file_path)
        try:
            for page_idx in range(min(len(doc), 50)):
                page = doc[page_idx]
                image_list = page.get_images() or []
                for img_idx, img_info in enumerate(image_list):
                    xref = img_info[0]
                    base_image = doc.extract_image(xref)
                    if base_image:
                        image_bytes = base_image.get("image", b"")
                        ext = base_image.get("ext", "png")
                        w = base_image.get("width", 0)
                        h = base_image.get("height", 0)
                        cs = base_image.get("colorspace", "RGB")
                        qimg = QImage.fromData(image_bytes)
                        if qimg and not qimg.isNull():
                            results.append({
                                "id": f"IMG-{page_idx + 1}-{img_idx + 1}",
                                "name": f"Image #{img_idx + 1}",
                                "page": page_idx + 1,
                                "xref": xref,
                                "width": w,
                                "height": h,
                                "ext": ext.upper(),
                                "colorspace": str(cs),
                                "bytes_len": len(image_bytes),
                                "image_bytes": image_bytes,
                                "qimage": qimg,
                                "is_source": False,
                            })
        finally:
            doc.close()
    except Exception as e:
        logger.warning(f"Error extracting embedded images from PDF: {e}")
    return results


# ════════════════════════════════════════════════════════════════════
# BACKGROUND WORKER THREAD (NON-BLOCKING METADATA & PREVIEW PIPELINE)
# ════════════════════════════════════════════════════════════════════

class MetadataExtractionWorker(QThread):
    """Executes metadata extraction, PDF object cataloging, and primary image render off the GUI thread."""

    finished_signal = pyqtSignal(int, dict)  # (request_id, payload)

    def __init__(
        self,
        file_path: str,
        case_id: str,
        evidence_id: str,
        expected_sha256: str,
        is_pdf: bool,
        request_id: int,
        cached_exam: Optional[Dict[str, Any]] = None,
    ):
        super().__init__()
        self.file_path = file_path
        self.case_id = case_id
        self.evidence_id = evidence_id
        self.expected_sha256 = expected_sha256
        self.is_pdf = is_pdf
        self.request_id = request_id
        self.cached_exam = cached_exam
        self._cancelled = False

    def cancel(self):
        self._cancelled = True

    def run(self):
        payload: Dict[str, Any] = {
            "file_path": self.file_path,
            "case_id": self.case_id,
            "evidence_id": self.evidence_id,
            "exam_data": None,
            "primary_qimage": None,
            "source_thumb": None,
            "extracted_objects": [],
            "pdf_page_count": 1,
            "from_cache": False,
            "from_db_cache": False,
            "error": "",
        }
        try:
            if self._cancelled:
                return

            # 1. Primary preview render + thumbnail (read-only)
            if self.is_pdf:
                try:
                    try:
                        import pymupdf as fitz  # type: ignore[import-not-found]
                    except Exception:
                        import fitz  # type: ignore[import-not-found]
                    d = fitz.open(self.file_path)
                    payload["pdf_page_count"] = max(1, len(d))
                    d.close()
                except Exception:
                    payload["pdf_page_count"] = 1
                payload["primary_qimage"] = render_page_image(self.file_path, page_num=0, zoom=1.0)
                payload["source_thumb"] = render_thumbnail(self.file_path, page_num=0, thumb_width=80)
                if not self._cancelled:
                    payload["extracted_objects"] = extract_embedded_images_from_pdf(self.file_path)
            else:
                payload["primary_qimage"] = render_page_image(self.file_path, page_num=0, zoom=1.0)
                payload["source_thumb"] = render_thumbnail(self.file_path, page_num=0, thumb_width=80)

            if self._cancelled:
                return

            # 2. Metadata extraction (use validated DB or in-memory cache if matching evidence_id + sha256)
            if self.cached_exam and isinstance(self.cached_exam.get("full_data"), dict):
                exam_copy = dict(self.cached_exam["full_data"])
                if self.case_id:
                    exam_copy["case_id"] = self.case_id
                if self.evidence_id:
                    exam_copy["evidence_id"] = self.evidence_id
                payload["exam_data"] = exam_copy
                payload["from_cache"] = True
                payload["from_db_cache"] = bool(self.cached_exam.get("_from_db", False))
            else:
                exam_data = examine_evidence_metadata(
                    self.file_path,
                    case_id=self.case_id,
                    evidence_id=self.evidence_id,
                    expected_sha256=self.expected_sha256,
                )
                payload["exam_data"] = exam_data

            if self._cancelled:
                return
        except Exception as e:
            logger.error(f"Metadata worker error for {self.file_path}: {e}", exc_info=True)
            payload["error"] = str(e)

        self.finished_signal.emit(self.request_id, payload)


# ════════════════════════════════════════════════════════════════════
# TABLE & MICRO-WIDGETS
# ════════════════════════════════════════════════════════════════════

class _MetadataTable(QTableWidget):
    """Professional 4-column (Field | Extracted Value | Source | Status) or custom forensic table."""

    def __init__(self, headers=None, parent=None):
        super().__init__(parent)
        if headers is None:
            headers = ["Field", "Extracted Value", "Source", "Status"]
        self.setColumnCount(len(headers))
        self.setHorizontalHeaderLabels(headers)
        vh = self.verticalHeader()
        if vh is not None:
            vh.setVisible(False)
            vh.setDefaultSectionSize(26)
        self.setShowGrid(True)
        self.setAlternatingRowColors(True)
        self.setEditTriggers(QAbstractItemView.NoEditTriggers)  # type: ignore[arg-type]
        self.setSelectionBehavior(QAbstractItemView.SelectRows)  # type: ignore[arg-type]
        self.setSelectionMode(QAbstractItemView.ExtendedSelection)  # type: ignore[arg-type]
        self.setWordWrap(False)
        self.setHorizontalScrollMode(QAbstractItemView.ScrollPerPixel)  # type: ignore[arg-type]
        self.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)  # type: ignore[arg-type]

        hh = self.horizontalHeader()
        if hh is not None:
            hh.setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)  # type: ignore[arg-type]
            hh.setSectionResizeMode(0, QHeaderView.Interactive)  # type: ignore[arg-type]
            hh.setSectionResizeMode(1, QHeaderView.Stretch)  # type: ignore[arg-type]
            if len(headers) >= 3:
                hh.setSectionResizeMode(2, QHeaderView.Interactive)  # type: ignore[arg-type]
                self.setColumnWidth(2, 130)
            if len(headers) >= 4:
                hh.setSectionResizeMode(3, QHeaderView.Interactive)  # type: ignore[arg-type]
                self.setColumnWidth(3, 92)
        self.setColumnWidth(0, 185)

        self.setStyleSheet("""
            QTableWidget {
                background-color: #FFFFFF;
                alternate-background-color: #F5F7FA;
                border: 1px solid #D5DCE5;
                border-radius: 4px;
                gridline-color: #E5E9EF;
                font-size: 11.5px;
                color: #202B3C;
            }
            QTableWidget::item {
                padding: 4px 8px;
                border: none;
            }
            QTableWidget::item:selected {
                background-color: #F4F0E7;
                color: #202B3C;
            }
            QHeaderView::section {
                background-color: #F5F7FA;
                color: #64748B;
                font-weight: 700;
                font-size: 10px;
                padding: 6px 8px;
                border: none;
                border-bottom: 1px solid #D5DCE5;
                border-right: 1px solid #E5E9EF;
                letter-spacing: 0.5px;
            }
        """)


class _ExtractedObjectCard(QFrame):
    """Interactive card representation of an extracted object in the thumbnail strip."""

    clicked = pyqtSignal(dict)

    def __init__(self, data: Dict[str, Any], parent=None):
        super().__init__(parent)
        self.data = data
        self._is_active = False
        self.setCursor(QCursor(Qt.PointingHandCursor))  # type: ignore[arg-type]
        self.setFixedSize(112, 102)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 5, 6, 5)
        layout.setSpacing(2)
        layout.setAlignment(Qt.AlignCenter)  # type: ignore[arg-type]

        self._thumb_lbl = QLabel()
        self._thumb_lbl.setFixedSize(52, 46)
        self._thumb_lbl.setAlignment(Qt.AlignCenter)  # type: ignore[arg-type]
        self._thumb_lbl.setStyleSheet("background-color: #F5F7FA; border-radius: 3px; border: none;")

        qimg = data.get("qimage")
        if qimg and not qimg.isNull():
            pix = QPixmap.fromImage(qimg).scaled(
                50, 44, Qt.KeepAspectRatio, Qt.SmoothTransformation  # type: ignore[arg-type]
            )
            self._thumb_lbl.setPixmap(pix)
        else:
            self._thumb_lbl.setText("IMG")
        layout.addWidget(self._thumb_lbl)

        self._title_lbl = QLabel(data.get("name", "Object"))
        self._title_lbl.setAlignment(Qt.AlignCenter)  # type: ignore[arg-type]
        self._title_lbl.setStyleSheet("font-size: 10px; font-weight: 700; color: #202B3C; border: none; background: transparent;")
        layout.addWidget(self._title_lbl)

        meta_str = f"{data.get('ext', '')} • {data.get('width', 0)}×{data.get('height', 0)}"
        if data.get("page"):
            meta_str += f" (p.{data['page']})"
        self._meta_lbl = QLabel(meta_str)
        self._meta_lbl.setAlignment(Qt.AlignCenter)  # type: ignore[arg-type]
        self._meta_lbl.setStyleSheet("font-size: 8.5px; color: #64748B; border: none; background: transparent;")
        layout.addWidget(self._meta_lbl)

        self.set_active(False)

    def set_active(self, active: bool):
        self._is_active = active
        if active:
            self.setStyleSheet("""
                _ExtractedObjectCard {
                    background-color: #F8F3E9;
                    border: 1.5px solid #A77B35;
                    border-radius: 4px;
                }
            """)
            self._title_lbl.setStyleSheet("font-size: 10px; font-weight: 700; color: #896126; border: none; background: transparent;")
        else:
            self.setStyleSheet("""
                _ExtractedObjectCard {
                    background-color: #FFFFFF;
                    border: 1px solid #D5DCE5;
                    border-radius: 4px;
                }
                _ExtractedObjectCard:hover {
                    background-color: #F5F7FA;
                    border-color: #A77B35;
                }
            """)
            self._title_lbl.setStyleSheet("font-size: 10px; font-weight: 700; color: #202B3C; border: none; background: transparent;")

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:  # type: ignore[attr-defined]
            self.clicked.emit(self.data)
        super().mousePressEvent(event)


class _CategoryNavButton(QPushButton):
    """Restrained institutional category selector button."""

    def __init__(self, key: str, label: str, parent=None):
        super().__init__(label, parent)
        self.key = key
        self.setCheckable(True)
        self.setCursor(QCursor(Qt.PointingHandCursor))  # type: ignore[arg-type]
        self.setFixedHeight(27)
        self.setStyleSheet("""
            QPushButton {
                background-color: #F5F7FA;
                border: 1px solid #D5DCE5;
                border-radius: 4px;
                padding: 2px 8px;
                font-size: 10.5px;
                font-weight: 600;
                color: #4A5568;
                text-align: center;
            }
            QPushButton:hover {
                background-color: #FFFFFF;
                border-color: #A77B35;
                color: #202B3C;
            }
            QPushButton:checked {
                background-color: #F8F3E9;
                border: 1.5px solid #A77B35;
                color: #896126;
                font-weight: 700;
            }
        """)


# ════════════════════════════════════════════════════════════════════
# MAIN METADATA FORENSIC WORKSPACE
# ════════════════════════════════════════════════════════════════════

class MetadataPage(QWidget):
    """Forensic metadata examination workspace with adaptive preview, GPS intelligence, and correlation."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._all_rows: Dict[str, List[Tuple[str, str, str, str]]] = {}
        self._current_doc = None
        self._current_context = None
        self._workspace_mode = ""
        self._current_exam_data: Optional[Dict[str, Any]] = None

        # Worker & Stale-Request Protection
        self._active_request_id: int = 0
        self._active_worker: Optional[MetadataExtractionWorker] = None
        self._retired_workers: List[MetadataExtractionWorker] = []

        # Lazy raw metadata state
        self._raw_loaded_for_req: int = -1
        self._raw_full_text: str = ""

        # Adaptive Preview State
        self._current_file_path: str = ""
        self._is_pdf: bool = False
        self._current_page_idx: int = 0
        self._total_pages: int = 1
        self._primary_source_image: Optional[QImage] = None
        self._active_preview_object: Optional[Dict[str, Any]] = None
        self._extracted_objects: List[Dict[str, Any]] = []
        self._object_cards: List[_ExtractedObjectCard] = []

        outer_layout = QVBoxLayout(self)
        outer_layout.setContentsMargins(0, 0, 0, 0)
        outer_layout.setSpacing(0)

        self._h_splitter = QSplitter(Qt.Horizontal)  # type: ignore[arg-type]
        self._h_splitter.setHandleWidth(5)
        self._h_splitter.setStyleSheet("""
            QSplitter::handle:horizontal {
                background-color: #E5E9EF;
                border-left: 1px solid #D5DCE5;
                border-right: 1px solid #D5DCE5;
            }
            QSplitter::handle:horizontal:hover {
                background-color: #A77B35;
            }
        """)

        # Column 1: Portrait Preview + Extracted Objects
        self._preview_panel = self._build_portrait_preview_panel()
        self._h_splitter.addWidget(self._preview_panel)

        # Column 2: Forensic Details & Organized Views
        self._metadata_panel = self._build_metadata_details_panel()
        self._h_splitter.addWidget(self._metadata_panel)

        self._h_splitter.setStretchFactor(0, 44)
        self._h_splitter.setStretchFactor(1, 56)
        self._h_splitter.setSizes([540, 700])

        outer_layout.addWidget(self._h_splitter)

    # ═══════════════════════════════════════════════════════════
    # COLUMN 1: PORTRAIT VIEW DOCUMENT WORKSPACE
    # ═══════════════════════════════════════════════════════════

    def _build_portrait_preview_panel(self) -> QWidget:
        panel = QWidget()
        panel.setStyleSheet("background-color: #F5F7FA;")
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self._preview_top_bar = QWidget()
        self._preview_top_bar.setFixedHeight(40)
        self._preview_top_bar.setStyleSheet(
            "background-color: #FFFFFF; border-bottom: 1px solid #D5DCE5;"
        )
        top_lay = QHBoxLayout(self._preview_top_bar)
        top_lay.setContentsMargins(10, 0, 10, 0)
        top_lay.setSpacing(6)

        self._preview_title_lbl = QLabel("PREVIEW: No document loaded")
        self._preview_title_lbl.setStyleSheet("font-size: 11px; font-weight: 700; color: #202B3C;")
        top_lay.addWidget(self._preview_title_lbl)

        self._btn_return_source = QPushButton("← Return to Source PDF")
        self._btn_return_source.setCursor(QCursor(Qt.PointingHandCursor))  # type: ignore[arg-type]
        self._btn_return_source.setFixedHeight(24)
        self._btn_return_source.setVisible(False)
        self._btn_return_source.setStyleSheet("""
            QPushButton {
                background-color: #F8F3E9; border: 1px solid #A77B35;
                border-radius: 4px; color: #896126;
                font-size: 10.5px; font-weight: 700; padding: 2px 8px;
            }
            QPushButton:hover { background-color: #A77B35; color: #FFFFFF; }
        """)
        self._btn_return_source.clicked.connect(self._on_return_to_source)
        top_lay.addWidget(self._btn_return_source)

        top_lay.addStretch()

        # Page Navigation Controls (PDF)
        self._page_nav_box = QWidget()
        pn_lay = QHBoxLayout(self._page_nav_box)
        pn_lay.setContentsMargins(0, 0, 0, 0)
        pn_lay.setSpacing(3)

        self._btn_prev_page = QPushButton("‹")
        self._btn_prev_page.setFixedSize(22, 22)
        self._btn_prev_page.setCursor(QCursor(Qt.PointingHandCursor))  # type: ignore[arg-type]
        self._btn_prev_page.setStyleSheet("QPushButton { border: 1px solid #D5DCE5; border-radius: 3px; font-weight: 700; background: #FFFFFF; } QPushButton:hover { border-color: #A77B35; }")
        self._btn_prev_page.clicked.connect(self._prev_page)
        pn_lay.addWidget(self._btn_prev_page)

        self._lbl_page_num = QLabel("Page 1 / 1")
        self._lbl_page_num.setStyleSheet("font-size: 10.5px; font-weight: 600; color: #64748B; padding: 0 4px;")
        pn_lay.addWidget(self._lbl_page_num)

        self._btn_next_page = QPushButton("›")
        self._btn_next_page.setFixedSize(22, 22)
        self._btn_next_page.setCursor(QCursor(Qt.PointingHandCursor))  # type: ignore[arg-type]
        self._btn_next_page.setStyleSheet("QPushButton { border: 1px solid #D5DCE5; border-radius: 3px; font-weight: 700; background: #FFFFFF; } QPushButton:hover { border-color: #A77B35; }")
        self._btn_next_page.clicked.connect(self._next_page)
        pn_lay.addWidget(self._btn_next_page)

        self._page_nav_box.setVisible(False)
        top_lay.addWidget(self._page_nav_box)

        btn_style = """
            QPushButton {
                background-color: #FFFFFF; border: 1px solid #D5DCE5; border-radius: 3px;
                color: #4A5568; font-size: 11px; font-weight: 600;
                padding: 2px 6px; min-width: 22px; height: 22px;
            }
            QPushButton:hover { background-color: #F8F3E9; color: #202B3C; border-color: #A77B35; }
        """
        for attr, txt, tip, slot in (
            ("_btn_zoom_out", "−", "Zoom Out", self._zoom_out),
            ("_btn_zoom_fit", "Fit", "Fit Document to Canvas", self._fit_to_screen),
            ("_btn_zoom_in", "+", "Zoom In", self._zoom_in),
            ("_btn_rotate", "⟳", "Rotate Clockwise 90°", self._rotate_view),
        ):
            b = QPushButton(txt)
            b.setToolTip(tip)
            b.setStyleSheet(btn_style)
            b.clicked.connect(slot)
            setattr(self, attr, b)
            top_lay.addWidget(b)

        self._btn_toggle_strip = QPushButton("Objects (0) ▲")
        self._btn_toggle_strip.setCursor(QCursor(Qt.PointingHandCursor))  # type: ignore[arg-type]
        self._btn_toggle_strip.setFixedHeight(22)
        self._btn_toggle_strip.setStyleSheet("""
            QPushButton {
                background-color: #F5F7FA; border: 1px solid #D5DCE5; border-radius: 3px;
                font-size: 10px; font-weight: 700; color: #4A5568; padding: 2px 6px;
            }
            QPushButton:hover { color: #896126; border-color: #A77B35; }
        """)
        self._btn_toggle_strip.clicked.connect(self._toggle_strip_visibility)
        top_lay.addWidget(self._btn_toggle_strip)

        layout.addWidget(self._preview_top_bar)

        self._graphics_view = SingleGraphicsView()
        self._graphics_view.setMinimumWidth(240)
        self._graphics_view.setStyleSheet("background-color: #202B3C; border: none;")
        layout.addWidget(self._graphics_view, 1)

        self._strip_container = self._build_extracted_objects_strip()
        layout.addWidget(self._strip_container)

        return panel

    def _build_extracted_objects_strip(self) -> QWidget:
        strip = QWidget()
        strip.setObjectName("MetadataStripContainer")
        strip.setFixedHeight(136)
        strip.setStyleSheet("#MetadataStripContainer { background-color: #F5F7FA; border-top: 1px solid #D5DCE5; }")
        s_layout = QVBoxLayout(strip)
        s_layout.setContentsMargins(10, 5, 10, 5)
        s_layout.setSpacing(3)

        h_row = QHBoxLayout()
        h_row.setContentsMargins(0, 0, 0, 0)
        self._strip_lbl = QLabel("EXTRACTED OBJECTS & EMBEDDED STREAMS (0)")
        self._strip_lbl.setStyleSheet("font-size: 9.5px; font-weight: 700; color: #64748B; letter-spacing: 0.6px; border: none;")
        h_row.addWidget(self._strip_lbl)
        hint = QLabel("Click card to inspect stream")
        hint.setStyleSheet("font-size: 9.5px; color: #94A3B8; font-style: italic; border: none;")
        h_row.addWidget(hint)
        h_row.addStretch()
        s_layout.addLayout(h_row)

        self._cards_scroll = QScrollArea()
        self._cards_scroll.setWidgetResizable(True)
        self._cards_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)  # type: ignore[arg-type]
        self._cards_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)  # type: ignore[arg-type]
        self._cards_scroll.setFrameShape(QFrame.NoFrame)
        self._cards_scroll.setStyleSheet("background-color: transparent; border: none;")

        self._cards_content = QWidget()
        self._cards_content.setStyleSheet("background-color: transparent; border: none;")
        self._cards_layout = QHBoxLayout(self._cards_content)
        self._cards_layout.setContentsMargins(0, 2, 0, 2)
        self._cards_layout.setSpacing(8)
        self._cards_layout.setAlignment(Qt.AlignLeft)  # type: ignore[arg-type]

        self._empty_strip_lbl = QLabel("No embedded raster objects extracted from this evidence.")
        self._empty_strip_lbl.setStyleSheet("color: #64748B; font-size: 11px; padding: 14px; border: none;")
        self._cards_layout.addWidget(self._empty_strip_lbl)

        self._cards_scroll.setWidget(self._cards_content)
        s_layout.addWidget(self._cards_scroll)

        return strip

    def _toggle_strip_visibility(self):
        is_vis = self._strip_container.isVisible()
        self._strip_container.setVisible(not is_vis)
        count = len(self._extracted_objects)
        arrow = "▲" if not is_vis else "▼"
        self._btn_toggle_strip.setText(f"Objects ({count}) {arrow}")

    # ═══════════════════════════════════════════════════════════
    # COLUMN 2: FORENSIC DETAILS & CATEGORIZED WORKSPACE
    # ═══════════════════════════════════════════════════════════

    def _build_metadata_details_panel(self) -> QWidget:
        panel = QWidget()
        panel.setStyleSheet("background-color: #FFFFFF;")
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(14, 10, 14, 10)
        layout.setSpacing(8)

        # ── 1. Health & Processing Status Card ────────────────
        health_card = QFrame()
        health_card.setStyleSheet(
            "QFrame { background-color: #F5F7FA; border: 1px solid #D5DCE5; border-radius: 4px; }"
        )
        hc_layout = QVBoxLayout(health_card)
        hc_layout.setContentsMargins(10, 7, 10, 7)
        hc_layout.setSpacing(5)

        hc_top = QHBoxLayout()
        hc_header = QLabel("FORENSIC METADATA HEALTH & INTEGRITY")
        hc_header.setStyleSheet("font-size: 10px; font-weight: 700; color: #202B3C; letter-spacing: 0.6px; border: none;")
        hc_top.addWidget(hc_header)
        hc_top.addStretch()

        self._worker_status_lbl = QLabel("Idle")
        self._worker_status_lbl.setStyleSheet("font-size: 10px; font-weight: 600; color: #64748B; border: none;")
        hc_top.addWidget(self._worker_status_lbl)

        self._worker_bar = QProgressBar()
        self._worker_bar.setFixedSize(90, 6)
        self._worker_bar.setRange(0, 0)  # Indeterminate strictly while active (zero fake %)
        self._worker_bar.setTextVisible(False)
        self._worker_bar.setStyleSheet(
            "QProgressBar { background: #E5E9EF; border: none; border-radius: 3px; }"
            "QProgressBar::chunk { background: #A77B35; border-radius: 3px; }"
        )
        self._worker_bar.setVisible(False)
        hc_top.addWidget(self._worker_bar)
        hc_layout.addLayout(hc_top)

        grid = QGridLayout()
        grid.setSpacing(5)
        self._pill_meta_status = self._create_pill_widget("OUTCOME", "NONE")
        self._pill_integrity = self._create_pill_widget("INTEGRITY", "—")
        self._pill_consistency = self._create_pill_widget("CONSISTENCY", "—")
        self._pill_software = self._create_pill_widget("SOFTWARE", "Not Available")

        self._pill_exif = self._create_pill_widget("EXIF", "Not Available")
        self._pill_xmp = self._create_pill_widget("XMP", "Not Available")
        self._pill_iptc = self._create_pill_widget("IPTC", "Not Available")
        self._pill_gps = self._create_pill_widget("GPS", "Not Available")

        grid.addWidget(self._pill_meta_status, 0, 0)
        grid.addWidget(self._pill_integrity, 0, 1)
        grid.addWidget(self._pill_consistency, 0, 2)
        grid.addWidget(self._pill_software, 0, 3)
        grid.addWidget(self._pill_exif, 1, 0)
        grid.addWidget(self._pill_xmp, 1, 1)
        grid.addWidget(self._pill_iptc, 1, 2)
        grid.addWidget(self._pill_gps, 1, 3)

        hc_layout.addLayout(grid)
        layout.addWidget(health_card)

        # ── 2. Category Selector Grid (15 cleanly spaced tabs) ─
        cat_grid = QGridLayout()
        cat_grid.setSpacing(5)
        cat_grid.setContentsMargins(0, 0, 0, 0)

        self._cat_btn_group = QButtonGroup(self)
        self._cat_btn_group.setExclusive(True)
        self._cat_buttons: Dict[str, _CategoryNavButton] = {}

        cat_defs = [
            ("OVERVIEW", "Overview", 0, 0),
            ("EXIF", "EXIF", 0, 1),
            ("CAMERA", "Camera && Device", 0, 2),
            ("DATETIME", "Date && Time", 0, 3),
            ("GPS", "GPS && Location", 0, 4),
            ("XMP", "XMP", 1, 0),
            ("IPTC", "IPTC", 1, 1),
            ("MAKERNOTES", "MakerNotes / ICC", 1, 2),
            ("THUMBNAIL", "Thumbnail", 1, 3),
            ("CONTAINER", "Container / PDF", 1, 4),
            ("CONSISTENCY", "Consistency", 2, 0),
            ("FINDINGS", "Findings", 2, 1),
            ("COMPARE", "Compare", 2, 2),
            ("STREAM", "Stream", 2, 3),
            ("RAW", "Raw Metadata", 2, 4),
        ]
        for key, title, r, c in cat_defs:
            btn = _CategoryNavButton(key, title)
            self._cat_btn_group.addButton(btn)
            self._cat_buttons[key] = btn
            btn.clicked.connect(lambda _c=False, k=key: self._on_category_button_clicked(k))
            cat_grid.addWidget(btn, r, c)

        layout.addLayout(cat_grid)

        # ── 3. Search & Actions Bar ───────────────────────────
        action_bar = QWidget()
        action_bar.setFixedHeight(32)
        ab_lay = QHBoxLayout(action_bar)
        ab_lay.setContentsMargins(0, 0, 0, 0)
        ab_lay.setSpacing(6)

        self._search_input = QLineEdit()
        self._search_input.setPlaceholderText("Filter active category fields, values, or sources...")
        self._search_input.setClearButtonEnabled(True)
        self._search_input.setStyleSheet("""
            QLineEdit {
                border: 1px solid #D5DCE5; border-radius: 4px;
                padding: 3px 8px; background-color: #F5F7FA;
                font-size: 11px; color: #202B3C;
            }
            QLineEdit:focus { border: 1px solid #A77B35; background-color: #FFFFFF; }
        """)
        self._search_input.textChanged.connect(self._apply_filter)
        ab_lay.addWidget(self._search_input, 1)

        small_btn_css = """
            QPushButton {
                background-color: #FFFFFF; border: 1px solid #D5DCE5; border-radius: 4px;
                color: #202B3C; font-size: 10.5px; font-weight: 600; padding: 3px 9px; height: 24px;
            }
            QPushButton:hover { border-color: #A77B35; background-color: #F8F3E9; color: #896126; }
        """
        self._btn_copy_val = QPushButton("Copy Value")
        self._btn_copy_val.setToolTip("Copy selected row value")
        self._btn_copy_val.setStyleSheet(small_btn_css)
        self._btn_copy_val.clicked.connect(self._on_copy_selected_value)

        self._btn_copy_all = QPushButton("Copy Table")
        self._btn_copy_all.setToolTip("Copy all rows of active category")
        self._btn_copy_all.setStyleSheet(small_btn_css)
        self._btn_copy_all.clicked.connect(self._on_copy_table)

        self._btn_export_json = ActionButton("JSON")
        self._btn_export_json.setToolTip("Export Complete Metadata Examination to JSON")
        self._btn_export_txt = ActionButton("TXT")
        self._btn_export_txt.setToolTip("Export Forensic Metadata Summary Report to TXT")
        self._btn_sanitize = ActionButton("Sanitize")
        self._btn_sanitize.setToolTip("Create Sanitized Derivative Copy (Original Unchanged)")

        self._btn_export_json.clicked.connect(self._on_export_json)
        self._btn_export_txt.clicked.connect(self._on_export_txt)
        self._btn_sanitize.clicked.connect(self._on_sanitize)

        ab_lay.addWidget(self._btn_copy_val)
        ab_lay.addWidget(self._btn_copy_all)
        ab_lay.addWidget(self._btn_export_json)
        ab_lay.addWidget(self._btn_export_txt)
        ab_lay.addWidget(self._btn_sanitize)
        layout.addWidget(action_bar)

        # ── 4. Stacked Category Views ─────────────────────────
        self._views_stack = QStackedWidget()
        self._tables: Dict[str, _MetadataTable] = {}
        self._stack_indices: Dict[str, int] = {}

        # Standard 4-column table tabs
        for tab_name in ("OVERVIEW", "EXIF", "CAMERA", "DATETIME", "XMP", "IPTC", "MAKERNOTES", "CONTAINER"):
            tbl = _MetadataTable()
            tbl.itemSelectionChanged.connect(lambda t=tbl: self._on_table_row_selected(t))
            placeholder = [("Status", "No document loaded", "General", "Idle")]
            self._tables[tab_name] = tbl
            self._all_rows[tab_name] = placeholder
            self._render_table(tbl, placeholder)
            self._stack_indices[tab_name] = self._views_stack.addWidget(tbl)

        # Dedicated GPS & Location view (GpsForensicsPanel + full GPS tag table)
        gps_container = QWidget()
        gps_scroll = QScrollArea()
        gps_scroll.setWidgetResizable(True)
        gps_scroll.setFrameShape(QFrame.NoFrame)
        gps_inner = QWidget()
        gps_lay = QVBoxLayout(gps_inner)
        gps_lay.setContentsMargins(0, 0, 4, 0)
        gps_lay.setSpacing(8)
        self._gps_panel = GpsForensicsPanel()
        gps_lay.addWidget(self._gps_panel)
        self._gps_table = _MetadataTable()
        self._gps_table.setMinimumHeight(180)
        self._gps_table.itemSelectionChanged.connect(lambda: self._on_table_row_selected(self._gps_table))
        self._tables["GPS"] = self._gps_table
        self._all_rows["GPS"] = [("GPS Status", "No document loaded", "EXIF GPS", "Absent")]
        gps_lay.addWidget(self._gps_table, 1)
        gps_scroll.setWidget(gps_inner)
        g_outer = QVBoxLayout(gps_container)
        g_outer.setContentsMargins(0, 0, 0, 0)
        g_outer.addWidget(gps_scroll)
        self._stack_indices["GPS"] = self._views_stack.addWidget(gps_container)

        # Dedicated Thumbnail Analysis view
        self._stack_indices["THUMBNAIL"] = self._views_stack.addWidget(self._build_thumbnail_view())

        # Consistency & Timeline view
        cons_container = QWidget()
        cc_layout = QVBoxLayout(cons_container)
        cc_layout.setContentsMargins(0, 0, 0, 0)
        cc_layout.setSpacing(6)
        incons_lbl = QLabel("Rule-Based Consistency Discrepancies & Observations")
        incons_lbl.setStyleSheet("font-size: 10.5px; font-weight: 700; color: #202B3C;")
        cc_layout.addWidget(incons_lbl)
        self._incons_table = _MetadataTable(headers=["Field", "Observed vs Comparison", "Source", "Reason"])
        self._incons_table.itemSelectionChanged.connect(lambda: self._on_table_row_selected(self._incons_table))
        cc_layout.addWidget(self._incons_table, 1)

        timeline_lbl = QLabel("Chronological Metadata Timeline (Normalized + Raw TZ Notes)")
        timeline_lbl.setStyleSheet("font-size: 10.5px; font-weight: 700; color: #202B3C; margin-top: 4px;")
        cc_layout.addWidget(timeline_lbl)
        self._timeline_table = _MetadataTable(headers=["Event", "Observed Timestamp", "Source", "Note"])
        self._timeline_table.itemSelectionChanged.connect(lambda: self._on_table_row_selected(self._timeline_table))
        cc_layout.addWidget(self._timeline_table, 1)
        self._stack_indices["CONSISTENCY"] = self._views_stack.addWidget(cons_container)

        # Structured Findings view
        self._stack_indices["FINDINGS"] = self._views_stack.addWidget(self._build_findings_view())

        # Cross-Evidence Comparison view
        self._stack_indices["COMPARE"] = self._views_stack.addWidget(self._build_compare_view())

        # Extracted Object Stream Inspector view
        stream_container = QWidget()
        sc_layout = QVBoxLayout(stream_container)
        sc_layout.setContentsMargins(0, 0, 0, 0)
        sc_layout.setSpacing(6)
        self._stream_header_lbl = QLabel("Select an extracted raster object from Column 1 to audit stream properties.")
        self._stream_header_lbl.setStyleSheet("font-size: 11px; font-weight: 600; color: #202B3C; padding: 4px 0;")
        sc_layout.addWidget(self._stream_header_lbl)
        self._stream_table = _MetadataTable(headers=["Stream Property", "Extracted Value", "Source", "Status"])
        sc_layout.addWidget(self._stream_table, 1)
        self._btn_save_stream = ActionButton("Save Extracted Image As...")
        self._btn_save_stream.clicked.connect(self._on_save_selected_stream)
        sc_layout.addWidget(self._btn_save_stream, 0, Qt.AlignRight)  # type: ignore[arg-type]
        self._stack_indices["STREAM"] = self._views_stack.addWidget(stream_container)

        # Raw Metadata Workspace (lazy-loaded + searchable + copyable)
        self._stack_indices["RAW"] = self._views_stack.addWidget(self._build_raw_view())

        layout.addWidget(self._views_stack, 1)

        # ── 5. Expandable Long-Value / Cell Detail Drawer ─────
        detail_bar = QFrame()
        detail_bar.setStyleSheet(
            "QFrame { background-color: #F5F7FA; border: 1px solid #D5DCE5; border-radius: 4px; }"
        )
        db_lay = QVBoxLayout(detail_bar)
        db_lay.setContentsMargins(8, 5, 8, 5)
        db_lay.setSpacing(2)
        self._detail_title_lbl = QLabel("SELECTED PROPERTY DETAIL (Click any row to inspect full untruncated value)")
        self._detail_title_lbl.setStyleSheet("font-size: 9.5px; font-weight: 700; color: #64748B; letter-spacing: 0.4px; border: none;")
        db_lay.addWidget(self._detail_title_lbl)
        self._detail_value_box = QTextEdit()
        self._detail_value_box.setReadOnly(True)
        self._detail_value_box.setFixedHeight(48)
        self._detail_value_box.setStyleSheet(
            "QTextEdit { background-color: #FFFFFF; border: 1px solid #E5E9EF; border-radius: 3px; "
            "font-family: 'Consolas', monospace; font-size: 10.5px; color: #202B3C; padding: 3px; }"
        )
        self._detail_value_box.setPlainText("Select any metadata row above to inspect its full raw/normalized value.")
        db_lay.addWidget(self._detail_value_box)
        layout.addWidget(detail_bar)

        self._active_category = "OVERVIEW"
        self._cat_buttons["OVERVIEW"].setChecked(True)
        self._views_stack.setCurrentIndex(self._stack_indices["OVERVIEW"])

        return panel

    def _build_thumbnail_view(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)

        cmp_card = QFrame()
        cmp_card.setStyleSheet("QFrame { background-color: #F5F7FA; border: 1px solid #D5DCE5; border-radius: 4px; }")
        cl = QVBoxLayout(cmp_card)
        cl.setContentsMargins(10, 8, 10, 8)
        cl.setSpacing(6)

        hdr = QHBoxLayout()
        lbl = QLabel("EMBEDDED IFD1 THUMBNAIL VS PRIMARY IMAGE")
        lbl.setStyleSheet("font-size: 10px; font-weight: 700; color: #202B3C; letter-spacing: 0.5px; border: none;")
        hdr.addWidget(lbl)
        hdr.addStretch()
        self._btn_save_thumb = QPushButton("Save Thumbnail Copy…")
        self._btn_save_thumb.setEnabled(False)
        self._btn_save_thumb.setCursor(QCursor(Qt.PointingHandCursor))  # type: ignore[arg-type]
        self._btn_save_thumb.setStyleSheet(
            "QPushButton { background: #FFFFFF; border: 1px solid #D5DCE5; border-radius: 4px; "
            "padding: 2px 8px; font-size: 10.5px; font-weight: 600; color: #202B3C; }"
            "QPushButton:hover { border-color: #A77B35; background: #F8F3E9; }"
            "QPushButton:disabled { color: #94A3B8; }"
        )
        self._btn_save_thumb.clicked.connect(self._on_save_embedded_thumbnail)
        hdr.addWidget(self._btn_save_thumb)
        cl.addLayout(hdr)

        imgs_row = QHBoxLayout()
        imgs_row.setSpacing(12)
        for attr_img, caption in (("_thumb_primary_lbl", "Primary Decoded Image"), ("_thumb_embedded_lbl", "Embedded IFD1 Thumbnail")):
            box = QFrame()
            box.setStyleSheet("QFrame { background: #FFFFFF; border: 1px solid #E5E9EF; border-radius: 4px; }")
            bl = QVBoxLayout(box)
            bl.setContentsMargins(6, 6, 6, 6)
            bl.setSpacing(4)
            cap = QLabel(caption)
            cap.setAlignment(Qt.AlignCenter)  # type: ignore[arg-type]
            cap.setStyleSheet("font-size: 9.5px; font-weight: 700; color: #64748B; border: none;")
            bl.addWidget(cap)
            pic = QLabel("Not Available")
            pic.setFixedHeight(110)
            pic.setAlignment(Qt.AlignCenter)  # type: ignore[arg-type]
            pic.setStyleSheet("background: #F5F7FA; color: #64748B; font-size: 10.5px; border: none;")
            bl.addWidget(pic)
            setattr(self, attr_img, pic)
            imgs_row.addWidget(box, 1)
        cl.addLayout(imgs_row)

        self._thumb_note_lbl = QLabel("Load an image to inspect embedded IFD1 thumbnail comparison.")
        self._thumb_note_lbl.setWordWrap(True)
        self._thumb_note_lbl.setStyleSheet("font-size: 11px; color: #4A5568; border: none;")
        cl.addWidget(self._thumb_note_lbl)
        lay.addWidget(cmp_card)

        self._thumb_table = _MetadataTable()
        self._thumb_table.itemSelectionChanged.connect(lambda: self._on_table_row_selected(self._thumb_table))
        self._tables["THUMBNAIL"] = self._thumb_table
        self._all_rows["THUMBNAIL"] = [("Status", "No document loaded", "Thumbnail", "Idle")]
        lay.addWidget(self._thumb_table, 1)
        return w

    def _build_findings_view(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)

        self._findings_table = _MetadataTable(
            headers=["ID", "Category / Field", "Observed Value", "Severity"]
        )
        hh = self._findings_table.horizontalHeader()
        if hh is not None:
            hh.setSectionResizeMode(0, QHeaderView.ResizeToContents)  # type: ignore[arg-type]
            hh.setSectionResizeMode(1, QHeaderView.Interactive)  # type: ignore[arg-type]
            hh.setSectionResizeMode(2, QHeaderView.Stretch)  # type: ignore[arg-type]
            hh.setSectionResizeMode(3, QHeaderView.ResizeToContents)  # type: ignore[arg-type]
        self._findings_table.setColumnWidth(1, 185)
        self._findings_table.itemSelectionChanged.connect(self._on_finding_selected)
        lay.addWidget(self._findings_table, 1)

        f_card = QFrame()
        f_card.setStyleSheet("QFrame { background-color: #F5F7FA; border: 1px solid #D5DCE5; border-radius: 4px; }")
        fc_lay = QVBoxLayout(f_card)
        fc_lay.setContentsMargins(10, 8, 10, 8)
        fc_lay.setSpacing(4)
        self._finding_detail_lbl = QLabel("Select a finding above to review Observed Fact, Comparison, Interpretation, and Limitations.")
        self._finding_detail_lbl.setWordWrap(True)
        self._finding_detail_lbl.setTextInteractionFlags(Qt.TextSelectableByMouse)  # type: ignore[arg-type]
        self._finding_detail_lbl.setStyleSheet("font-size: 11px; color: #202B3C; border: none;")
        fc_lay.addWidget(self._finding_detail_lbl)
        lay.addWidget(f_card)
        return w

    def _build_compare_view(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)

        top_box = QFrame()
        top_box.setStyleSheet("QFrame { background-color: #F5F7FA; border: 1px solid #D5DCE5; border-radius: 4px; }")
        tb_lay = QVBoxLayout(top_box)
        tb_lay.setContentsMargins(10, 8, 10, 8)
        tb_lay.setSpacing(5)

        h_row = QHBoxLayout()
        lbl = QLabel("CROSS-EVIDENCE METADATA CORRELATION (SAME CASE ONLY)")
        lbl.setStyleSheet("font-size: 10px; font-weight: 700; color: #202B3C; letter-spacing: 0.5px; border: none;")
        h_row.addWidget(lbl)
        h_row.addStretch()
        self._btn_refresh_case_list = QPushButton("Refresh Case Items")
        self._btn_run_compare = QPushButton("Compare Selected")
        for b, primary in ((self._btn_refresh_case_list, False), (self._btn_run_compare, True)):
            b.setCursor(QCursor(Qt.PointingHandCursor))  # type: ignore[arg-type]
            b.setFixedHeight(25)
            if primary:
                b.setStyleSheet(
                    "QPushButton { background: #202B3C; color: #FFFFFF; border: 1px solid #202B3C; "
                    "border-radius: 4px; padding: 2px 10px; font-size: 10.5px; font-weight: 700; }"
                    "QPushButton:hover { background: #A77B35; border-color: #A77B35; }"
                )
            else:
                b.setStyleSheet(
                    "QPushButton { background: #FFFFFF; color: #202B3C; border: 1px solid #D5DCE5; "
                    "border-radius: 4px; padding: 2px 10px; font-size: 10.5px; font-weight: 600; }"
                    "QPushButton:hover { border-color: #A77B35; }"
                )
            h_row.addWidget(b)
        self._btn_refresh_case_list.clicked.connect(self._refresh_case_evidence_picker)
        self._btn_run_compare.clicked.connect(self._run_cross_evidence_comparison)
        tb_lay.addLayout(h_row)

        self._compare_list = QListWidget()
        self._compare_list.setMaximumHeight(92)
        self._compare_list.setStyleSheet(
            "QListWidget { background: #FFFFFF; border: 1px solid #D5DCE5; border-radius: 3px; font-size: 11px; color: #202B3C; }"
        )
        tb_lay.addWidget(self._compare_list)
        self._compare_notes_lbl = QLabel("Check 2 or more examined evidence items in this case and click 'Compare Selected'.")
        self._compare_notes_lbl.setWordWrap(True)
        self._compare_notes_lbl.setStyleSheet("font-size: 10.5px; color: #4A5568; border: none;")
        tb_lay.addWidget(self._compare_notes_lbl)
        lay.addWidget(top_box)

        self._compare_table = _MetadataTable(headers=["Attribute", "Status", "Evidence Comparison"])
        lay.addWidget(self._compare_table, 1)
        return w

    def _build_raw_view(self) -> QWidget:
        raw_container = QWidget()
        rc_layout = QVBoxLayout(raw_container)
        rc_layout.setContentsMargins(0, 0, 0, 0)
        rc_layout.setSpacing(6)

        bar = QHBoxLayout()
        self._raw_search_input = QLineEdit()
        self._raw_search_input.setPlaceholderText("Find inside raw metadata output...")
        self._raw_search_input.setClearButtonEnabled(True)
        self._raw_search_input.setStyleSheet(
            "QLineEdit { border: 1px solid #D5DCE5; border-radius: 4px; padding: 3px 8px; "
            "background: #F5F7FA; font-size: 11px; color: #202B3C; }"
        )
        btn_find_raw = QPushButton("Find Next")
        btn_copy_raw = QPushButton("Copy Raw")
        self._btn_expand_raw = QPushButton("Load Full Dump")
        self._btn_expand_raw.setVisible(False)
        for b in (btn_find_raw, btn_copy_raw, self._btn_expand_raw):
            b.setCursor(QCursor(Qt.PointingHandCursor))  # type: ignore[arg-type]
            b.setFixedHeight(25)
            b.setStyleSheet(
                "QPushButton { background: #FFFFFF; border: 1px solid #D5DCE5; border-radius: 4px; "
                "padding: 2px 9px; font-size: 10.5px; font-weight: 600; color: #202B3C; }"
                "QPushButton:hover { border-color: #A77B35; background: #F8F3E9; }"
            )
        btn_find_raw.clicked.connect(self._find_in_raw_text)
        btn_copy_raw.clicked.connect(self._copy_raw_text)
        self._btn_expand_raw.clicked.connect(self._load_full_raw_dump)
        bar.addWidget(self._raw_search_input, 1)
        bar.addWidget(btn_find_raw)
        bar.addWidget(btn_copy_raw)
        bar.addWidget(self._btn_expand_raw)
        rc_layout.addLayout(bar)

        self._raw_text_view = QTextEdit()
        self._raw_text_view.setReadOnly(True)
        self._raw_text_view.setStyleSheet("""
            QTextEdit {
                background-color: #F5F7FA;
                color: #202B3C;
                font-family: Consolas, 'Courier New', monospace;
                font-size: 11px;
                border: 1px solid #D5DCE5;
                border-radius: 4px;
                padding: 8px;
            }
        """)
        self._raw_text_view.setPlainText("No metadata examination loaded.")
        rc_layout.addWidget(self._raw_text_view, 1)
        return raw_container

    # ═══════════════════════════════════════════════════════════
    # HEALTH PILLS & TABLE HELPERS
    # ═══════════════════════════════════════════════════════════

    def _create_pill_widget(self, label: str, value: str) -> QFrame:
        frame = QFrame()
        frame.setStyleSheet("QFrame { background-color: #FFFFFF; border: 1px solid #D5DCE5; border-radius: 4px; }")
        lay = QVBoxLayout(frame)
        lay.setContentsMargins(6, 4, 6, 4)
        lay.setSpacing(1)

        lbl_t = QLabel(label)
        lbl_t.setStyleSheet("font-size: 8px; font-weight: 700; color: #64748B; letter-spacing: 0.5px; border: none;")
        lay.addWidget(lbl_t)

        lbl_v = QLabel(value)
        lbl_v.setStyleSheet("font-size: 10px; font-weight: 700; color: #202B3C; border: none;")
        frame._val_label = lbl_v  # type: ignore[attr-defined]
        lay.addWidget(lbl_v)
        return frame

    def _update_pill(self, frame: QFrame, value: str, status_type: str):
        text_color = "#64748B"
        bg_color = "#FFFFFF"
        border_color = "#D5DCE5"

        if status_type in ("PRESENT", "VERIFIED", "NO_ANOMALY", "YES", "SUCCESS"):
            text_color = "#047857"
            bg_color = "#ECFDF5"
            border_color = "#A7F3D0"
        elif status_type in ("LIMITED", "WARNING", "PARTIAL", "SUPPORTED_METADATA_ABSENT"):
            text_color = "#896126"
            bg_color = "#F8F3E9"
            border_color = "#D5C19B"
        elif status_type in ("MISMATCH", "CHANGED", "ERROR", "HIGH", "INVALID", "FAILED", "UNSUPPORTED_FORMAT"):
            text_color = "#991B1B"
            bg_color = "#FEF2F2"
            border_color = "#FECACA"

        lbl_v = getattr(frame, "_val_label", None)
        if lbl_v is not None:
            lbl_v.setText(value)
            lbl_v.setStyleSheet(f"font-size: 10px; font-weight: 700; color: {text_color}; border: none;")
        frame.setStyleSheet(
            f"QFrame {{ background-color: {bg_color}; border: 1px solid {border_color}; border-radius: 4px; }}"
        )

    def _on_category_button_clicked(self, category_key: str):
        self._active_category = category_key
        if category_key in self._stack_indices:
            self._views_stack.setCurrentIndex(self._stack_indices[category_key])
            if category_key == "RAW":
                self._ensure_raw_text_populated()
            elif category_key == "COMPARE":
                self._refresh_case_evidence_picker()
            if hasattr(self, "_search_input"):
                self._apply_filter(self._search_input.text())

    def _render_table(self, table: QTableWidget, rows: List[Tuple[str, str, str, str]]):
        """Efficient batch table renderer avoiding intermediate repaints."""
        table.setUpdatesEnabled(False)
        try:
            table.setRowCount(len(rows))
            cols = table.columnCount()
            font_prop = QFont("Segoe UI", 9, QFont.DemiBold)
            font_val = QFont("Segoe UI", 9)
            font_mono = QFont("Consolas", 9)
            font_src = QFont("Segoe UI", 8)
            color_muted = QColor("#64748B")
            color_na = QColor("#94A3B8")
            color_warn = QColor("#896126")
            color_ok = QColor("#047857")
            color_err = QColor("#991B1B")

            for r_idx, row in enumerate(rows):
                prop = str(row[0]) if len(row) > 0 else ""
                val = str(row[1]) if len(row) > 1 else ""
                src = str(row[2]) if len(row) > 2 else ""
                stat = str(row[3]) if len(row) > 3 else ("Unavailable" if val in ("Not Available", "Not Detected") else "Extracted")

                item_p = QTableWidgetItem(prop)
                item_p.setFont(font_prop)

                disp_val = val if len(val) <= 220 else (val[:217] + "…")
                item_v = QTableWidgetItem(disp_val)
                item_v.setData(Qt.UserRole, val)  # Preserve full untruncated string for inspector/copy
                item_v.setToolTip(val[:1200] if len(val) > 60 else "")
                if any(k in prop.lower() for k in ("hash", "sha", "md5", "signature", "magic", "guid", "uuid", "xref", "decimal", "raw gps")):
                    item_v.setFont(font_mono)
                else:
                    item_v.setFont(font_val)
                if val in ("Not Available", "Not Detected", "No metadata loaded", "Not Specified (Datum Missing)"):
                    item_v.setForeground(color_na)

                table.setItem(r_idx, 0, item_p)
                table.setItem(r_idx, 1, item_v)

                if cols >= 3:
                    item_s = QTableWidgetItem(src)
                    item_s.setFont(font_src)
                    item_s.setForeground(color_muted)
                    table.setItem(r_idx, 2, item_s)

                if cols >= 4:
                    item_st = QTableWidgetItem(stat)
                    item_st.setFont(font_src)
                    low_st = stat.lower()
                    if any(w in low_st for w in ("mismatch", "invalid", "error", "high", "failed")):
                        item_st.setForeground(color_err)
                    elif any(w in low_st for w in ("warn", "partial", "delta", "difference", "medium")):
                        item_st.setForeground(color_warn)
                    elif any(w in low_st for w in ("verified", "valid", "consistent", "extracted", "present", "success")):
                        item_st.setForeground(color_ok)
                    else:
                        item_st.setForeground(color_muted)
                    table.setItem(r_idx, 3, item_st)
        finally:
            table.setUpdatesEnabled(True)

    def _to_4col_rows(self, rows: List[Tuple], default_status: str = "") -> List[Tuple[str, str, str, str]]:
        out: List[Tuple[str, str, str, str]] = []
        for r in rows:
            p = str(r[0]) if len(r) > 0 else ""
            v = str(r[1]) if len(r) > 1 else ""
            s = str(r[2]) if len(r) > 2 else ""
            if len(r) > 3:
                st = str(r[3])
            elif default_status:
                st = default_status
            elif v in ("Not Available", "Not Detected", "No document loaded"):
                st = "Unavailable"
            elif "Not Specified" in v or "warning" in v.lower():
                st = "Warning"
            else:
                st = "Extracted"
            out.append((p, v, s, st))
        return out

    # ═══════════════════════════════════════════════════════════
    # CONTEXT & NON-BLOCKING ASYNC LOADING
    # ═══════════════════════════════════════════════════════════

    def set_document(self, doc):
        """Convenience method to set current document directly."""
        self._current_doc = doc
        if doc and getattr(doc, "file_path", None):
            self.load_document(doc.file_path)
        else:
            self.set_current_context(None)

    def set_workspace_mode(self, mode: str):
        """Scope metadata cross-evidence comparison and mode to 'image', 'pdf', or ''."""
        mode = (mode or "").strip().lower()
        if mode not in ("image", "pdf"):
            mode = ""
        if self._workspace_mode != mode:
            self._workspace_mode = mode
            self._refresh_case_evidence_picker()

    def set_current_context(self, context):
        """Update metadata view strictly from the shared active document context."""
        self._current_context = context
        doc = context.document if context else None
        case = context.case if context else None
        evidence = context.evidence if context else None

        if not doc or not doc.file_path:
            self._cancel_active_worker()
            self._active_request_id += 1
            self._current_doc = None
            self._reset_stale_metadata_views(show_loading=False, status_msg="No document loaded")
            return

        self._current_doc = doc
        self.load_document(
            doc.file_path,
            case_id=case.case_id if case else "",
            evidence_id=evidence.evidence_id if evidence else "",
        )

    def _cancel_active_worker(self):
        if self._active_worker and self._active_worker.isRunning():
            self._active_worker.cancel()
            old_w = self._active_worker
            self._retired_workers.append(old_w)
            old_w.finished.connect(lambda w=old_w: self._cleanup_retired_worker(w))
            self._active_worker = None

    def _cleanup_retired_worker(self, w: MetadataExtractionWorker):
        if w in self._retired_workers:
            self._retired_workers.remove(w)
        w.deleteLater()

    def _reset_stale_metadata_views(self, show_loading: bool = False, status_msg: str = ""):
        """Immediately clear previous evidence state so stale Image A data never lingers under Image B."""
        self._current_exam_data = None
        self._raw_loaded_for_req = -1
        self._raw_full_text = ""

        if not show_loading:
            self._current_file_path = ""
            self._graphics_view.clear()
            self._preview_title_lbl.setText("PREVIEW: No document loaded")
            self._btn_return_source.setVisible(False)
            self._page_nav_box.setVisible(False)
            self._clear_extracted_objects()
            self._worker_bar.setVisible(False)
            self._worker_status_lbl.setText(status_msg or "Idle")
        else:
            self._worker_bar.setVisible(True)
            self._worker_status_lbl.setText(status_msg or "Examining metadata…")

        self._update_pill(self._pill_meta_status, "EXAMINING" if show_loading else "NONE", "LIMITED" if show_loading else "NONE")
        self._update_pill(self._pill_exif, "…", "NONE")
        self._update_pill(self._pill_xmp, "…", "NONE")
        self._update_pill(self._pill_iptc, "…", "NONE")
        self._update_pill(self._pill_gps, "…", "NONE")
        self._update_pill(self._pill_software, "…", "NONE")
        self._update_pill(self._pill_integrity, "…", "NONE")
        self._update_pill(self._pill_consistency, "…", "NONE")

        state_txt = "Examining evidence metadata in background…" if show_loading else "No document loaded"
        for tab_name, table in self._tables.items():
            rows = [("Status", state_txt, "Engine", "Working" if show_loading else "Idle")]
            self._all_rows[tab_name] = rows
            self._render_table(table, rows)

        self._gps_panel.update_gps(None)
        self._thumb_primary_lbl.setPixmap(QPixmap())
        self._thumb_primary_lbl.setText("Not Available")
        self._thumb_embedded_lbl.setPixmap(QPixmap())
        self._thumb_embedded_lbl.setText("Not Available")
        self._btn_save_thumb.setEnabled(False)
        self._incons_table.setRowCount(0)
        self._timeline_table.setRowCount(0)
        self._findings_table.setRowCount(0)
        self._stream_table.setRowCount(0)
        self._raw_text_view.setPlainText(state_txt)
        self._detail_value_box.setPlainText("Select any metadata row above to inspect its full raw/normalized value.")

    def load_document(self, file_path: str, case_id: str = "", evidence_id: str = ""):
        """Switch evidence context cleanly and run metadata extraction asynchronously."""
        if not os.path.exists(file_path):
            QMessageBox.warning(self, "Missing File", f"Evidence file not found on disk:\n{file_path}")
            return

        self._cancel_active_worker()
        self._active_request_id += 1
        req_id = self._active_request_id

        self._current_file_path = file_path
        self._is_pdf = is_supported_pdf(file_path)
        self._current_page_idx = 0
        self._total_pages = 1
        fn = os.path.basename(file_path)

        # Immediately clear previous evidence metadata before starting worker
        self._reset_stale_metadata_views(show_loading=True, status_msg=f"Examining {fn}…")
        self._preview_title_lbl.setText(f"LOADING: {fn}")
        self._btn_return_source.setVisible(False)

        current_sha256 = getattr(self._current_doc, "sha256", "") or ""
        baseline_sha256 = ""
        if self._current_context and self._current_context.evidence:
            baseline_sha256 = getattr(self._current_context.evidence, "sha256", "") or ""
        expected_sha256 = baseline_sha256 or current_sha256

        # Check DB cache strictly keyed by (case_id, evidence_id, current_sha256)
        cached_exam = None
        lookup_sha = current_sha256 or expected_sha256
        if evidence_id and lookup_sha:
            try:
                cached_exam = get_db().get_cached_metadata_examination(
                    evidence_id, lookup_sha, min_schema_version=2, case_id=case_id
                )
                if cached_exam is not None:
                    cached_exam["_from_db"] = True
            except Exception as e:
                logger.debug(f"Metadata cache lookup notice: {e}")

        # Also check if DocumentModel already extracted v2 metadata in this session for exact path + sha256
        if (
            cached_exam is None
            and self._current_doc is not None
            and isinstance(getattr(self._current_doc, "metadata_record", None), dict)
        ):
            rec = self._current_doc.metadata_record
            if (
                rec.get("schema_version", 1) >= 2
                and rec.get("file_path") == file_path
                and (not lookup_sha or rec.get("integrity", {}).get("post_exam_sha256") == lookup_sha)
            ):
                cached_exam = {"full_data": rec, "_from_db": False}

        worker = MetadataExtractionWorker(
            file_path=file_path,
            case_id=case_id,
            evidence_id=evidence_id,
            expected_sha256=expected_sha256,
            is_pdf=self._is_pdf,
            request_id=req_id,
            cached_exam=cached_exam,
        )
        worker.finished_signal.connect(self._on_worker_finished)
        self._active_worker = worker
        worker.start()

    def _on_worker_finished(self, request_id: int, payload: Dict[str, Any]):
        """Handle worker completion on GUI thread, rejecting stale results safely."""
        sender_w = self.sender()
        if isinstance(sender_w, MetadataExtractionWorker):
            if sender_w is self._active_worker:
                self._active_worker = None
            sender_w.deleteLater()

        # Critical stale-request guard: ignore if user already switched evidence
        if request_id != self._active_request_id:
            return

        self._worker_bar.setVisible(False)
        if payload.get("error"):
            self._worker_status_lbl.setText(f"Warning: {payload['error'][:48]}")
        else:
            src_tag = "Cached" if payload.get("from_cache") else "Extracted"
            exam_d = payload.get("exam_data") or {}
            ms = exam_d.get("engine_info", {}).get("elapsed_ms", 0)
            self._worker_status_lbl.setText(f"{src_tag} ({ms:.0f} ms)" if ms else src_tag)

        # Populate Portrait Preview (Column 1)
        fn = os.path.basename(payload["file_path"])
        qimg = payload.get("primary_qimage")
        self._primary_source_image = qimg
        if self._is_pdf:
            self._total_pages = payload.get("pdf_page_count", 1)
            self._page_nav_box.setVisible(self._total_pages > 1)
            self._lbl_page_num.setText(f"Page 1 / {self._total_pages}")
            self._preview_title_lbl.setText(f"PORTRAIT: {fn} (PDF, p.1/{self._total_pages})")
        else:
            self._page_nav_box.setVisible(False)
            dim_str = f"{qimg.width()}×{qimg.height()}" if (qimg and not qimg.isNull()) else "Image (Preview N/A)"
            self._preview_title_lbl.setText(f"PORTRAIT: {fn} ({dim_str})")

        if qimg and not qimg.isNull():
            self._graphics_view.set_image(qimg)
            self._graphics_view.fit_to_window()
        else:
            self._graphics_view.clear()

        self._populate_strip_from_payload(payload)

        exam_data = payload.get("exam_data")
        if not exam_data:
            return

        self._current_exam_data = exam_data

        # Persist to SQLite linked strictly to Evidence ID & SHA-256 (only on fresh extraction)
        evidence_id = payload.get("evidence_id", "")
        case_id = payload.get("case_id", "")
        sha256 = (
            getattr(self._current_doc, "sha256", "")
            or exam_data.get("integrity", {}).get("post_exam_sha256", "")
        )
        if evidence_id and not payload.get("from_db_cache"):
            try:
                get_db().save_metadata_examination({
                    "case_id": case_id,
                    "evidence_id": evidence_id,
                    "file_path": payload["file_path"],
                    "sha256": sha256,
                    "detected_format": exam_data.get("signature", {}).get("detected_format", ""),
                    "status": "EXAMINED",
                    "schema_version": exam_data.get("schema_version", 2),
                    "flags": exam_data.get("summary", {}).get("flags", []),
                    "summary": exam_data.get("summary", {}),
                    "gps": exam_data.get("gps", {}),
                    "findings": exam_data.get("findings", []),
                    "engine_info": exam_data.get("engine_info", {}),
                    "full_data": exam_data,
                })
            except Exception as e:
                logger.debug(f"Metadata SQLite save notice: {e}")

        self._apply_exam_data_to_ui(exam_data)

    def _apply_exam_data_to_ui(self, exam_data: Dict[str, Any]):
        """Populate every MetadataPage view cleanly from exam_data."""
        summ = exam_data.get("summary", {})
        sig = exam_data.get("signature", {})
        exif = exam_data.get("exif", {})
        gps = exam_data.get("gps", {})
        xmp = exam_data.get("xmp", {})
        iptc = exam_data.get("iptc", {})
        icc = exam_data.get("icc", {})
        mn = exam_data.get("makernotes", {})
        thumb = exam_data.get("thumbnail", {})
        pdf = exam_data.get("pdf", {})
        eng = exam_data.get("engine_info", {})
        integ = exam_data.get("integrity", {})

        # 1. Update Health Pills
        outcome = exam_data.get("extraction_outcome", summ.get("metadata_status", "LIMITED"))
        self._update_pill(self._pill_meta_status, outcome, outcome)
        self._update_pill(self._pill_exif, summ.get("exif_present", "Not Available"), "PRESENT" if exif.get("present") else "NONE")
        self._update_pill(self._pill_xmp, summ.get("xmp_present", "Not Available"), "PRESENT" if xmp.get("present") else "NONE")
        self._update_pill(self._pill_iptc, summ.get("iptc_present", "Not Available"), "PRESENT" if iptc.get("present") else "NONE")
        gps_disp = gps.get("status", "ABSENT") if gps.get("present") else "Not Available"
        gps_stat = "PRESENT" if gps.get("valid") else ("WARNING" if gps.get("partial") else ("ERROR" if gps_disp == "INVALID" else "NONE"))
        self._update_pill(self._pill_gps, gps_disp, gps_stat)
        self._update_pill(self._pill_software, summ.get("software_present", "Not Available"), "LIMITED" if summ.get("software_present") == "Present" else "NONE")

        integ_ok = integ.get("file_unchanged", True) and integ.get("matches_acquisition_hash", True)
        doc_integ = getattr(self._current_doc, "integrity_status", "") or ("VERIFIED" if integ_ok else "CHANGED")
        if "VERIFIED" in doc_integ.upper() or (doc_integ == "Pending" and integ_ok):
            shown_integ = doc_integ if "VERIFIED" in doc_integ.upper() else "VERIFIED"
            self._update_pill(self._pill_integrity, shown_integ, "VERIFIED")
        elif "PENDING" in doc_integ.upper():
            self._update_pill(self._pill_integrity, doc_integ, "LIMITED")
        else:
            self._update_pill(self._pill_integrity, doc_integ, "CHANGED")

        incons_count = summ.get("inconsistency_count", 0)
        if incons_count == 0:
            self._update_pill(self._pill_consistency, "No Discrepancies", "NO_ANOMALY")
        else:
            self._update_pill(self._pill_consistency, f"{incons_count} Discrepanc{'y' if incons_count == 1 else 'ies'}", "WARNING")

        # 2. Overview Rows
        dec_w = exif.get("dimensions", {}).get("decoded_width")
        dec_h = exif.get("dimensions", {}).get("decoded_height")
        dim_str = f"{dec_w} × {dec_h} px" if dec_w and dec_h else (getattr(self._current_doc, "resolution", "") or "Not Available")
        f_sz = getattr(self._current_doc, "file_size", 0) or (os.path.getsize(exam_data["file_path"]) if os.path.exists(exam_data.get("file_path", "")) else 0)
        overview_rows = [
            ("Evidence Filename", str(exam_data.get("filename", "")), "Case Vault", "Verified"),
            ("Evidence ID", str(exam_data.get("evidence_id") or "Unassigned"), "Case Vault", "Linked"),
            ("Case Reference", str(exam_data.get("case_id") or "Unassigned"), "Case Vault", "Linked"),
            ("Detected Format / Signature", f"{sig.get('detected_format', 'UNKNOWN')} (Magic: {sig.get('magic_hex', '')[:12]})", "File Header", "Verified" if sig.get("is_consistent") else "Mismatch"),
            ("MIME Type / Extension", f"{sig.get('mime_type', '')} / .{sig.get('declared_ext', '')}", "File Signature", "Extracted"),
            ("File Size", format_file_size(f_sz) if f_sz else "Not Available", "Filesystem", "Extracted"),
            ("Dimensions", dim_str, "Decoder", "Extracted" if dim_str != "Not Available" else "Unavailable"),
            ("Extraction Outcome", outcome, "Metadata Engine", outcome),
            ("Primary Extraction Engine", str(eng.get("primary_engine", "Native Multi-Parser")), "Engine Provenance", "Active"),
            ("Parsers Executed", ", ".join(eng.get("parsers_used", [])), "Engine Provenance", "Active"),
            ("Extracted Fields Count", str(summ.get("extracted_field_count", 0)), "Metadata Summary", "Extracted"),
            ("GPS Coordinate Status", f"{gps.get('status', 'ABSENT')} ({gps.get('copy_coords') or 'None'})", "GPS Validator", gps_disp),
            ("Extraction Warnings", str(len(exam_data.get("extraction_warnings", []))), "Parser Diagnostics", "Warning" if exam_data.get("extraction_warnings") else "Clean"),
            ("Pre-Exam SHA-256", str(integ.get("pre_exam_sha256") or "Not Available"), "Integrity Check", "Verified"),
            ("Post-Exam SHA-256", f"{integ.get('post_exam_sha256') or 'Not Available'} (File Unchanged: {integ.get('file_unchanged')})", "Integrity Check", "Verified" if integ.get("file_unchanged") else "Mismatch"),
        ]
        self._all_rows["OVERVIEW"] = self._to_4col_rows(overview_rows)
        self._render_table(self._tables["OVERVIEW"], self._all_rows["OVERVIEW"])

        # 3. EXIF
        self._all_rows["EXIF"] = self._to_4col_rows(exif.get("rows") or [("EXIF Status", "EXIF metadata not present in this document", "EXIF Engine")])
        self._render_table(self._tables["EXIF"], self._all_rows["EXIF"])

        # 4. Camera & Device
        self._all_rows["CAMERA"] = self._to_4col_rows(exam_data.get("camera_rows") or [("Camera & Device", "No camera/device fields available", "Camera Analyzer")])
        self._render_table(self._tables["CAMERA"], self._all_rows["CAMERA"])

        # 5. Date & Time
        self._all_rows["DATETIME"] = self._to_4col_rows(exam_data.get("datetime_rows") or [("Date & Time", "No timestamps recorded", "Timeline")])
        self._render_table(self._tables["DATETIME"], self._all_rows["DATETIME"])

        # 6. GPS & Location
        self._gps_panel.update_gps(gps)
        self._all_rows["GPS"] = self._to_4col_rows(gps.get("rows") or [("GPS Status", "Absent", "GPS Validator")])
        self._render_table(self._gps_table, self._all_rows["GPS"])

        # 7. XMP & IPTC
        self._all_rows["XMP"] = self._to_4col_rows(xmp.get("rows") or [("XMP Status", "No embedded XMP packet detected", "XMP Parser")])
        self._render_table(self._tables["XMP"], self._all_rows["XMP"])

        self._all_rows["IPTC"] = self._to_4col_rows(iptc.get("rows") or [("IPTC Status", "No legacy IPTC records detected", "IPTC Engine")])
        self._render_table(self._tables["IPTC"], self._all_rows["IPTC"])

        # 8. MakerNotes & ICC Profile
        mn_icc_rows = list(icc.get("rows", [])) + list(mn.get("rows", []))
        self._all_rows["MAKERNOTES"] = self._to_4col_rows(mn_icc_rows or [("MakerNotes & ICC", "No MakerNotes or ICC profile present", "Parser")])
        self._render_table(self._tables["MAKERNOTES"], self._all_rows["MAKERNOTES"])

        # 9. Thumbnail Comparison View
        self._populate_thumbnail_view(thumb, exam_data.get("file_path", ""))

        # 10. Container / PDF + Filesystem
        det_fmt = sig.get("detected_format", "")
        cont_rows: List[Tuple] = []
        if "PDF" in det_fmt:
            cont_rows = list(pdf.get("rows", []))
        elif "JPEG" in det_fmt:
            cont_rows = list(exam_data.get("jpeg", {}).get("rows", []))
        elif "PNG" in det_fmt:
            cont_rows = list(exam_data.get("png", {}).get("rows", []))
        elif "TIFF" in det_fmt:
            cont_rows = list(exam_data.get("tiff", {}).get("rows", []))
        elif "WEBP" in det_fmt:
            cont_rows = list(exam_data.get("webp", {}).get("rows", []))
        elif exam_data.get("extra_container_rows"):
            cont_rows = list(exam_data.get("extra_container_rows", []))
        cont_rows.extend(exam_data.get("filesystem_rows", []))
        self._all_rows["CONTAINER"] = self._to_4col_rows(cont_rows or [("Container", f"Format: {det_fmt}", "Signature")])
        self._render_table(self._tables["CONTAINER"], self._all_rows["CONTAINER"])

        # 11. Consistency & Timeline
        incons = exam_data.get("consistency", {}).get("inconsistencies", [])
        cons_rows = [
            (str(inc.get("field")), f"Observed: {inc.get('observed_value')} vs {inc.get('comparison_value')}", str(inc.get("source")), str(inc.get("reason")))
            for inc in incons
        ] or [("Consistency Check", "No major discrepancies detected.", "Rule Engine", "Mutually consistent")]
        self._render_table(self._incons_table, cons_rows)

        tline = exam_data.get("timeline", [])
        tl_rows = [
            (str(t.get("event")), str(t.get("timestamp_str")), str(t.get("source")), "Chronological record")
            for t in tline
        ] or [("Timeline", "No timestamps recorded in document.", "Metadata", "Absent")]
        self._render_table(self._timeline_table, tl_rows)

        # 12. Structured Findings
        findings = exam_data.get("findings", [])
        self._populate_findings_table(findings)

        # 13. Lazy Raw Metadata preparation (don't render huge plain text until tab selected)
        self._raw_loaded_for_req = -1
        if self._active_category == "RAW":
            self._ensure_raw_text_populated()

        # Keep active filter applied
        if hasattr(self, "_search_input") and self._search_input.text().strip():
            self._apply_filter(self._search_input.text())

    def _populate_thumbnail_view(self, thumb: Dict[str, Any], file_path: str):
        if self._primary_source_image and not self._primary_source_image.isNull():
            pm_p = QPixmap.fromImage(self._primary_source_image).scaled(
                180, 100, Qt.KeepAspectRatio, Qt.SmoothTransformation  # type: ignore[arg-type]
            )
            self._thumb_primary_lbl.setPixmap(pm_p)
        else:
            self._thumb_primary_lbl.setPixmap(QPixmap())
            self._thumb_primary_lbl.setText("Primary Preview N/A")

        b64 = thumb.get("thumbnail_b64", "")
        if b64 and not str(b64).startswith("<omitted"):
            import base64
            try:
                raw_b = base64.b64decode(b64)
                qi = QImage.fromData(raw_b)
                if qi and not qi.isNull():
                    self._thumb_embedded_lbl.setPixmap(
                        QPixmap.fromImage(qi).scaled(180, 100, Qt.KeepAspectRatio, Qt.SmoothTransformation)  # type: ignore[arg-type]
                    )
                    self._btn_save_thumb.setEnabled(True)
                else:
                    self._thumb_embedded_lbl.setPixmap(QPixmap())
                    self._thumb_embedded_lbl.setText("Decode Failed")
                    self._btn_save_thumb.setEnabled(False)
            except Exception:
                self._thumb_embedded_lbl.setPixmap(QPixmap())
                self._thumb_embedded_lbl.setText("Unavailable")
                self._btn_save_thumb.setEnabled(False)
        else:
            self._thumb_embedded_lbl.setPixmap(QPixmap())
            self._thumb_embedded_lbl.setText("No Embedded Thumbnail" if not thumb.get("present") else "Thumbnail Metadata Only")
            self._btn_save_thumb.setEnabled(False)

        exps = thumb.get("explanations", [])
        self._thumb_note_lbl.setText("  •  ".join(exps) if exps else "No embedded IFD1 thumbnail stream found.")
        self._all_rows["THUMBNAIL"] = self._to_4col_rows(thumb.get("rows") or [("Embedded Thumbnail", "Absent", "Thumbnail Inspector")])
        self._render_table(self._thumb_table, self._all_rows["THUMBNAIL"])

    def _populate_findings_table(self, findings: List[Dict[str, Any]]):
        self._findings_cache = findings or []
        self._findings_table.setUpdatesEnabled(False)
        try:
            self._findings_table.setRowCount(len(self._findings_cache))
            for r_idx, fd in enumerate(self._findings_cache):
                i0 = QTableWidgetItem(str(fd.get("finding_id", f"MF-{r_idx + 1:03d}")))
                i1 = QTableWidgetItem(f"{fd.get('category', '')}: {fd.get('field', '')}")
                i2 = QTableWidgetItem(str(fd.get("observed_value", ""))[:180])
                sev = str(fd.get("severity", "Info"))
                i3 = QTableWidgetItem(sev)
                if sev in ("High", "Critical"):
                    i3.setForeground(QColor("#991B1B"))
                elif sev == "Medium":
                    i3.setForeground(QColor("#896126"))
                else:
                    i3.setForeground(QColor("#64748B"))
                self._findings_table.setItem(r_idx, 0, i0)
                self._findings_table.setItem(r_idx, 1, i1)
                self._findings_table.setItem(r_idx, 2, i2)
                self._findings_table.setItem(r_idx, 3, i3)
        finally:
            self._findings_table.setUpdatesEnabled(True)
        if self._findings_cache:
            self._findings_table.selectRow(0)
        else:
            self._finding_detail_lbl.setText("No forensic metadata findings generated for this file.")

    def _on_finding_selected(self):
        import html
        sel = self._findings_table.selectedIndexes()
        if not sel or not getattr(self, "_findings_cache", None):
            return
        r = sel[0].row()
        if 0 <= r < len(self._findings_cache):
            fd = self._findings_cache[r]
            self._finding_detail_lbl.setText(
                f"<b>[{html.escape(str(fd.get('finding_id', '')))}] {html.escape(str(fd.get('field', '')))}</b> "
                f"({html.escape(str(fd.get('category', '')))} | Severity: {html.escape(str(fd.get('severity', '')))} | "
                f"Evidence: {html.escape(str(fd.get('evidence_id', '')))})<br>"
                f"<b>Observed Fact:</b> {html.escape(str(fd.get('observed_value', '')))}<br>"
                f"<b>Comparison Reference:</b> {html.escape(str(fd.get('comparison_value', '')))}<br>"
                f"<b>Interpretation:</b> {html.escape(str(fd.get('explanation', '')))}<br>"
                f"<b>Forensic Limitation:</b> {html.escape(str(fd.get('limitation', '')))}"
            )

    # ═══════════════════════════════════════════════════════════
    # CROSS-EVIDENCE COMPARISON (SAME CASE)
    # ═══════════════════════════════════════════════════════════

    def _refresh_case_evidence_picker(self):
        self._compare_list.clear()
        case_id = (
            self._current_exam_data.get("case_id", "") if self._current_exam_data else ""
        ) or (self._current_context.case.case_id if self._current_context and self._current_context.case else "")

        if not case_id:
            self._compare_notes_lbl.setText("Open or assign a case with multiple examined evidence items to compare metadata.")
            return

        try:
            db = get_db()
            exams = db.get_all_metadata_examinations_for_case(case_id)
            self._case_exams_by_ev = {
                e.get("evidence_id"): e
                for e in exams
                if e.get("evidence_id")
                and matches_workspace_kind(
                    e.get("detected_format", ""),
                    e.get("file_path", ""),
                    self._workspace_mode,
                )
            }

            # Also include current in-memory exam_data if it belongs to this case and workspace
            if self._current_exam_data and self._current_exam_data.get("evidence_id"):
                cur_eid = self._current_exam_data["evidence_id"]
                cur_fp = self._current_exam_data.get("file_path", "") or (self._current_doc.file_path if self._current_doc else "")
                if matches_workspace_kind("", cur_fp, self._workspace_mode):
                    self._case_exams_by_ev.setdefault(
                        cur_eid,
                        {"evidence_id": cur_eid, "case_id": case_id, "full_data": self._current_exam_data},
                    )

            ev_items = db.get_evidence_for_case(case_id, workspace_kind=self._workspace_mode)
            if not ev_items and self._case_exams_by_ev:
                for eid, rec in self._case_exams_by_ev.items():
                    fn = os.path.basename(rec.get("file_path") or rec.get("full_data", {}).get("filename", eid))
                    item = QListWidgetItem(f"{eid} — {fn}")
                    item.setFlags(item.flags() | Qt.ItemIsUserCheckable)  # type: ignore[arg-type]
                    item.setCheckState(Qt.Checked)  # type: ignore[arg-type]
                    item.setData(Qt.UserRole, eid)
                    self._compare_list.addItem(item)
            else:
                for ev in ev_items:
                    eid = ev.get("evidence_id", "")
                    fn = ev.get("name") or os.path.basename(ev.get("file_path", ""))
                    has_exam = eid in self._case_exams_by_ev
                    suffix = "" if has_exam else " (Not yet examined)"
                    item = QListWidgetItem(f"{eid} — {fn}{suffix}")
                    item.setFlags(item.flags() | Qt.ItemIsUserCheckable)  # type: ignore[arg-type]
                    item.setCheckState(Qt.Checked if has_exam else Qt.Unchecked)  # type: ignore[arg-type]
                    item.setData(Qt.UserRole, eid)
                    self._compare_list.addItem(item)
        except Exception as e:
            self._compare_notes_lbl.setText(f"Could not query case evidence: {e}")

    def _run_cross_evidence_comparison(self):
        selected_records: List[Dict[str, Any]] = []
        case_exams = getattr(self, "_case_exams_by_ev", {})
        for idx in range(self._compare_list.count()):
            item = self._compare_list.item(idx)
            if item is not None and item.checkState() == Qt.Checked:  # type: ignore[arg-type]
                eid = item.data(Qt.UserRole)
                if eid in case_exams:
                    selected_records.append(case_exams[eid])

        corr = correlate_case_metadata(selected_records)
        rows = []
        for cr in corr.get("comparison_rows", []):
            vals_txt = "  |  ".join(f"{k}: {v}" for k, v in cr.get("values", {}).items())
            rows.append((cr.get("field", ""), cr.get("status", ""), vals_txt))
        self._render_table(self._compare_table, rows or [("Comparison", "INFO", "Select >= 2 examined evidence items")])
        self._compare_notes_lbl.setText("\n".join(corr.get("notes", [])))

    # ═══════════════════════════════════════════════════════════
    # LAZY RAW METADATA & ROW INSPECTOR
    # ═══════════════════════════════════════════════════════════

    def _ensure_raw_text_populated(self):
        if not self._current_exam_data or self._raw_loaded_for_req == self._active_request_id:
            return
        from services.forensic_metadata_service import _sanitize_for_json
        clean = _sanitize_for_json(self._current_exam_data)
        self._raw_full_text = json.dumps(clean, indent=2, ensure_ascii=False, default=str)
        if len(self._raw_full_text) > _RAW_DISPLAY_CHAR_LIMIT:
            self._raw_text_view.setPlainText(
                self._raw_full_text[:_RAW_DISPLAY_CHAR_LIMIT]
                + f"\n\n... [Truncated at {_RAW_DISPLAY_CHAR_LIMIT:,} chars for UI responsiveness; click 'Load Full Dump' or 'Copy Raw']"
            )
            self._btn_expand_raw.setVisible(True)
        else:
            self._raw_text_view.setPlainText(self._raw_full_text)
            self._btn_expand_raw.setVisible(False)
        self._raw_loaded_for_req = self._active_request_id

    def _load_full_raw_dump(self):
        if self._raw_full_text:
            self._raw_text_view.setPlainText(self._raw_full_text)
            self._btn_expand_raw.setVisible(False)

    def _find_in_raw_text(self):
        term = self._raw_search_input.text().strip()
        if not term:
            return
        if not self._raw_text_view.find(term):
            cursor = self._raw_text_view.textCursor()
            cursor.movePosition(QTextCursor.Start)
            self._raw_text_view.setTextCursor(cursor)
            self._raw_text_view.find(term)

    def _copy_raw_text(self):
        self._ensure_raw_text_populated()
        cb = QApplication.clipboard()
        if cb is not None and self._raw_full_text:
            cb.setText(self._raw_full_text)

    def _on_table_row_selected(self, table: QTableWidget):
        sel = table.selectedIndexes()
        if not sel:
            return
        r = sel[0].row()
        p_item = table.item(r, 0)
        v_item = table.item(r, 1)
        s_item = table.item(r, 2) if table.columnCount() > 2 else None
        prop = p_item.text() if p_item else ""
        full_val = v_item.data(Qt.UserRole) if v_item else ""
        if full_val is None or full_val == "":
            full_val = v_item.text() if v_item else ""
        src = s_item.text() if s_item else ""
        self._detail_title_lbl.setText(f"FIELD: {prop}  |  SOURCE: {src}")
        self._detail_value_box.setPlainText(str(full_val))

    def _on_copy_selected_value(self):
        txt = self._detail_value_box.toPlainText()
        cb = QApplication.clipboard()
        if cb is not None and txt:
            cb.setText(txt)

    def _on_copy_table(self):
        cat = self._active_category
        tbl = self._tables.get(cat)
        if tbl is None:
            return
        lines = []
        for r in range(tbl.rowCount()):
            cols = []
            for c in range(tbl.columnCount()):
                it = tbl.item(r, c)
                val = it.data(Qt.UserRole) if (c == 1 and it and it.data(Qt.UserRole)) else (it.text() if it else "")
                cols.append(str(val))
            lines.append("\t".join(cols))
        cb = QApplication.clipboard()
        if cb is not None and lines:
            cb.setText("\n".join(lines))

    # ═══════════════════════════════════════════════════════════
    # PORTRAIT PREVIEW & EXTRACTED OBJECTS HANDLING
    # ═══════════════════════════════════════════════════════════

    def _populate_strip_from_payload(self, payload: Dict[str, Any]):
        self._clear_extracted_objects()
        objects = [{
            "id": "SRC-DOC",
            "name": "Source Document",
            "ext": "PDF" if self._is_pdf else "IMG",
            "width": self._primary_source_image.width() if self._primary_source_image else 0,
            "height": self._primary_source_image.height() if self._primary_source_image else 0,
            "qimage": payload.get("source_thumb"),
            "is_source": True,
            "page": 1,
        }]
        extracted = payload.get("extracted_objects", []) or []
        objects.extend(extracted)
        self._extracted_objects = list(extracted)

        count = len(self._extracted_objects)
        self._strip_lbl.setText(f"EXTRACTED OBJECTS & EMBEDDED STREAMS ({count})")
        self._btn_toggle_strip.setText(f"Objects ({count}) ▲")

        if count == 0:
            self._empty_strip_lbl.setText("No embedded raster sub-objects extracted from this container.")
            self._empty_strip_lbl.setVisible(True)
        else:
            self._empty_strip_lbl.setVisible(False)

        self._cards_layout.removeWidget(self._empty_strip_lbl)
        for obj in objects:
            card = _ExtractedObjectCard(obj)
            card.clicked.connect(self._on_extracted_object_selected)
            if obj.get("is_source"):
                card.set_active(True)
            self._cards_layout.addWidget(card)
            self._object_cards.append(card)
        self._cards_layout.addWidget(self._empty_strip_lbl)

    def _load_pdf_page(self, page_idx: int):
        self._current_page_idx = page_idx
        qimg = render_page_image(self._current_file_path, page_num=page_idx, zoom=1.0)
        if qimg and not qimg.isNull():
            self._primary_source_image = qimg
            self._graphics_view.set_image(qimg)
            self._graphics_view.fit_to_window()

        fn = os.path.basename(self._current_file_path)
        self._preview_title_lbl.setText(f"PORTRAIT: {fn} (PDF, p.{page_idx + 1}/{self._total_pages})")
        self._lbl_page_num.setText(f"Page {page_idx + 1} / {self._total_pages}")
        self._btn_return_source.setVisible(False)
        self._active_preview_object = None
        for card in self._object_cards:
            card.set_active(card.data.get("is_source", False))

    def _load_image_evidence(self, file_path: str):
        qimg = render_page_image(file_path, page_num=0, zoom=1.0)
        if qimg and not qimg.isNull():
            self._primary_source_image = qimg
            self._graphics_view.set_image(qimg)
            self._graphics_view.fit_to_window()
        fn = os.path.basename(file_path)
        dim_str = f"{qimg.width()}×{qimg.height()}" if (qimg and not qimg.isNull()) else "Image"
        self._preview_title_lbl.setText(f"PORTRAIT: {fn} ({dim_str})")
        self._btn_return_source.setVisible(False)
        self._active_preview_object = None

    def _clear_extracted_objects(self):
        for card in self._object_cards:
            self._cards_layout.removeWidget(card)
            card.deleteLater()
        self._object_cards.clear()
        self._extracted_objects.clear()

    def _on_extracted_object_selected(self, obj: Dict[str, Any]):
        if obj.get("is_source"):
            self._on_return_to_source()
            return
        qimg = obj.get("qimage")
        if not qimg or qimg.isNull():
            return
        self._active_preview_object = obj
        self._graphics_view.set_image(qimg)
        self._graphics_view.fit_to_window()
        self._btn_return_source.setVisible(True)
        self._preview_title_lbl.setText(
            f"STREAM: {obj.get('name', 'Object')} ({obj.get('width', 0)}×{obj.get('height', 0)} {obj.get('ext', 'IMG')}, XRef {obj.get('xref', '—')}) • Page {obj.get('page', 1)}"
        )
        for card in self._object_cards:
            card.set_active(card.data.get("id") == obj.get("id"))
        self._populate_stream_details(obj)
        if "STREAM" in self._cat_buttons:
            self._cat_buttons["STREAM"].setChecked(True)
            self._on_category_button_clicked("STREAM")

    def _populate_stream_details(self, obj: Dict[str, Any]):
        xref = obj.get("xref", "—")
        pg = obj.get("page", 1)
        w = obj.get("width", 0)
        h = obj.get("height", 0)
        b_len = obj.get("bytes_len", 0)
        self._stream_header_lbl.setText(f"AUDITING EMBEDDED STREAM: {obj.get('name', 'Stream')} (PDF XRef #{xref})")
        rows = self._to_4col_rows([
            ("Object Identifier", str(obj.get("id", "IMG")), "PDF Parser"),
            ("Stream Reference (XRef)", f"XRef #{xref}", "PDF Object Index"),
            ("Host Container Page", f"Page {pg} of {self._total_pages}", "Source Relationship"),
            ("Extracted Format", str(obj.get("ext", "IMG")), "Image Decoder"),
            ("Pixel Dimensions", f"{w} × {h} px", "Raster Stream Header"),
            ("Aspect Ratio", f"{w / h:.3f}" if h else "—", "Geometric Calculation"),
            ("Color Space", str(obj.get("colorspace", "RGB")), "Raster Dictionary"),
            ("Raw Byte Footprint", f"{b_len:,} bytes ({b_len / 1024:.1f} KB)", "Stream Buffer"),
            ("Provenance Status", "EXTRACTED IMMUTABLE OBJECT", "Forensic State"),
        ])
        self._render_table(self._stream_table, rows)

    def _on_save_selected_stream(self):
        if not self._active_preview_object:
            QMessageBox.information(self, "No Stream", "Please select an extracted raster object from Column 1 first.")
            return
        img_bytes = self._active_preview_object.get("image_bytes")
        if not img_bytes:
            QMessageBox.warning(self, "No Image Data", "Raw image stream bytes unavailable for this object.")
            return
        import re
        raw_ext = str(self._active_preview_object.get("ext", "png") or "png").lower()
        ext = re.sub(r"[^a-z0-9]", "", raw_ext) or "png"
        obj_id = re.sub(r"[^a-zA-Z0-9_-]", "_", str(self._active_preview_object.get("id", "stream") or "stream"))
        default_fn = f"extracted_{obj_id}.{ext}"
        out_path, _ = QFileDialog.getSaveFileName(self, "Save Extracted Stream Image", default_fn, f"{ext.upper()} Files (*.{ext});;All Files (*.*)")
        if not out_path:
            return
        with open(out_path, "wb") as f:
            f.write(img_bytes)
        QMessageBox.information(self, "Export Complete", f"Extracted stream saved successfully:\n{out_path}")

    def _on_save_embedded_thumbnail(self):
        if not self._current_exam_data:
            return
        thumb = self._current_exam_data.get("thumbnail", {})
        b64 = thumb.get("thumbnail_b64", "")
        if not b64 or str(b64).startswith("<omitted"):
            return
        import base64
        fmt = str(thumb.get("format", "jpg")).lower()
        default_fn = f"{os.path.splitext(self._current_exam_data.get('filename', 'evidence'))[0]}_ifd1_thumb.{fmt}"
        out_path, _ = QFileDialog.getSaveFileName(self, "Save Extracted IFD1 Thumbnail", default_fn, f"{fmt.upper()} Files (*.{fmt});;All Files (*.*)")
        if not out_path:
            return
        with open(out_path, "wb") as f:
            f.write(base64.b64decode(b64))
        QMessageBox.information(self, "Export Complete", f"Extracted IFD1 thumbnail saved as derivative:\n{out_path}")

    def _on_return_to_source(self):
        if self._is_pdf:
            self._load_pdf_page(self._current_page_idx)
        elif self._current_file_path:
            self._load_image_evidence(self._current_file_path)
        self._btn_return_source.setVisible(False)
        self._active_preview_object = None
        for card in self._object_cards:
            card.set_active(card.data.get("is_source", False))

    def _prev_page(self):
        if self._is_pdf and self._current_page_idx > 0:
            self._load_pdf_page(self._current_page_idx - 1)

    def _next_page(self):
        if self._is_pdf and self._current_page_idx < (self._total_pages - 1):
            self._load_pdf_page(self._current_page_idx + 1)

    def _zoom_in(self):
        self._graphics_view.zoom_in()

    def _zoom_out(self):
        self._graphics_view.zoom_out()

    def _fit_to_screen(self):
        self._graphics_view.fit_to_window()

    def _rotate_view(self):
        self._graphics_view.rotate_cw()

    # ═══════════════════════════════════════════════════════════
    # FILTERING, EXPORT & IMMUTABLE DERIVATIVE SANITIZATION
    # ═══════════════════════════════════════════════════════════

    def _apply_filter(self, query: str):
        query = query.strip().lower()
        curr_cat = self._active_category
        if curr_cat not in self._tables:
            return
        table = self._tables[curr_cat]
        all_data = self._all_rows.get(curr_cat, [])
        if not query:
            self._render_table(table, all_data)
            return
        filtered = [
            row for row in all_data
            if any(query in str(cell).lower() for cell in row)
        ]
        self._render_table(table, filtered)

    def _on_export_json(self):
        if not self._current_exam_data:
            QMessageBox.information(self, "No Data", "No metadata examination available to export.")
            return
        out_path, _ = QFileDialog.getSaveFileName(self, "Export Metadata JSON", "forensic_metadata_report.json", "JSON Files (*.json);;All Files (*.*)")
        if out_path:
            if export_metadata_to_json(self._current_exam_data, out_path):
                QMessageBox.information(self, "Export Complete", f"Metadata exported successfully to:\n{out_path}")
            else:
                QMessageBox.warning(self, "Export Failed", "Failed to write metadata JSON file.")

    def _on_export_txt(self):
        if not self._current_exam_data:
            QMessageBox.information(self, "No Data", "No metadata examination available to export.")
            return
        out_path, _ = QFileDialog.getSaveFileName(self, "Export Metadata Report", "forensic_metadata_report.txt", "Text Files (*.txt);;All Files (*.*)")
        if out_path:
            if export_metadata_to_txt(self._current_exam_data, out_path):
                QMessageBox.information(self, "Export Complete", f"Forensic report exported successfully to:\n{out_path}")
            else:
                QMessageBox.warning(self, "Export Failed", "Failed to write metadata report TXT file.")

    def _on_sanitize(self):
        if not self._current_doc or not self._current_doc.file_path:
            QMessageBox.information(self, "No Document", "No active evidence document loaded.")
            return
        src_path = self._current_doc.file_path
        ext = os.path.splitext(src_path)[1]
        default_out = os.path.join(
            os.path.dirname(src_path),
            f"{os.path.splitext(os.path.basename(src_path))[0]}_sanitized{ext}"
        )
        out_path, _ = QFileDialog.getSaveFileName(self, "Save Sanitized Derivative Copy", default_out, f"Supported Files (*{ext});;All Files (*.*)")
        if not out_path:
            return
        if os.path.normcase(os.path.realpath(out_path)) == os.path.normcase(os.path.realpath(src_path)):
            QMessageBox.warning(self, "Forensic Safety Restriction", "Cannot overwrite original evidence file.")
            return
        if sanitize_metadata(src_path, out_path):
            QMessageBox.information(
                self, "Sanitization Complete",
                f"Derivative sanitized file created:\n{out_path}\n\nOriginal evidence remains unaltered and immutable.",
            )
        else:
            QMessageBox.warning(self, "Sanitization Failed", "Could not sanitize metadata for this file format.")

    def closeEvent(self, event):
        w = self._active_worker
        self._cancel_active_worker()
        if w is not None and w.isRunning():
            w.wait(2000)
        for rw in list(self._retired_workers):
            if rw.isRunning():
                rw.cancel()
                rw.wait(1000)
        self._retired_workers.clear()
        super().closeEvent(event)
