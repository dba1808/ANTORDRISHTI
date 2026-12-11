"""
Antordrishti — Forensic Histogram Analysis Page
Scientifically accurate pixel-intensity visualization, multi-mode channel/CDF/normalized tabs,
statistical breakdown, neutral rule-based interpretation, optional ROI selection & comparison,
non-blocking QThread execution, and full SQLite evidence synchronization.
"""

import os
import logging
from typing import Optional, Dict, Any, Tuple, Callable

import numpy as np
from PyQt5.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QComboBox, QCheckBox,
    QPushButton, QFrame, QScrollArea, QGridLayout, QFileDialog, QMessageBox,
    QProgressBar, QSplitter, QTabBar, QTableWidget, QTableWidgetItem,
    QHeaderView, QSizePolicy, QAbstractItemView
)
from PyQt5.QtCore import Qt, QThread, pyqtSignal, QRect, QPoint
from PyQt5.QtGui import QPixmap, QImage, QPainter, QColor, QPen, QMouseEvent

from app.theme import Bg, Text, Border, Brand, Colors
from services.db_service import get_db
from services.histogram_service import (
    HistogramData,
    extract_pixel_array_from_representation,
    calculate_forensic_histogram,
    export_histogram_csv,
    export_histogram_txt,
    generate_histogram_interpretation,
)
from ui.widgets.histogram_widget import ForensicHistogramWidget
from ui.widgets.common import SectionLabel, Separator, InfoRow

logger = logging.getLogger("antordrishti.histogram_ui")


# ════════════════════════════════════════════════════════════════════
# BACKGROUND HISTOGRAM CALCULATION THREAD
# ════════════════════════════════════════════════════════════════════

class HistogramWorker(QThread):
    """Non-blocking background worker for genuine evidence decoding & histogram computation."""

    finished_signal = pyqtSignal(object)  # Emits (request_id, HistogramData) or HistogramData

    def __init__(
        self,
        file_path: str,
        page_num: int = 0,
        dpi: int = 150,
        channel_mode: str = "rgb",
        source_label: str = "Original Evidence",
        case_id: str = "",
        evidence_id: str = "",
        sha256: str = "",
        representation: str = "original",
        roi: Optional[Tuple[int, int, int, int]] = None,
        external_buffer: Optional[np.ndarray] = None,
        external_is_bgr: bool = True,
        request_id: int = 0,
    ):
        super().__init__()
        self.file_path = file_path
        self.page_num = page_num
        self.dpi = dpi
        self.channel_mode = channel_mode
        self.source_label = source_label
        self.case_id = case_id
        self.evidence_id = evidence_id
        self.sha256 = sha256
        self.representation = representation
        self.roi = roi
        self.external_buffer = external_buffer
        self.external_is_bgr = external_is_bgr
        self.request_id = request_id
        self._cancelled = False

    def cancel(self):
        self._cancelled = True

    def run(self):
        try:
            if self._cancelled:
                return
            arr, info = extract_pixel_array_from_representation(
                self.file_path,
                representation=self.representation,
                page_num=self.page_num,
                dpi=self.dpi,
                roi=self.roi,
                external_bgr_or_rgb=self.external_buffer,
                external_is_bgr=self.external_is_bgr,
            )
            if self._cancelled:
                return
            if arr is None:
                err_data = HistogramData(
                    file_path=self.file_path,
                    file_name=os.path.basename(self.file_path),
                    case_id=self.case_id,
                    evidence_id=self.evidence_id,
                    sha256=self.sha256,
                    representation=self.representation,
                    source_label=self.source_label,
                    error_message=info.get("error", "Failed to decode evidence image pixels."),
                )
                setattr(err_data, "_request_id", self.request_id)
                self.finished_signal.emit(err_data)
                return

            hist_data = calculate_forensic_histogram(
                arr,
                info,
                channel_mode=self.channel_mode,
                source_label=info.get("source_label", self.source_label),
                case_id=self.case_id,
                evidence_id=self.evidence_id,
                sha256=self.sha256,
            )
            if self._cancelled:
                return
            setattr(hist_data, "_request_id", self.request_id)
            try:
                self.finished_signal.emit(hist_data)
            except RuntimeError:
                pass
        except Exception as e:
            logger.error(f"Histogram worker error: {e}")
            err_data = HistogramData(
                file_path=self.file_path,
                file_name=os.path.basename(self.file_path),
                case_id=self.case_id,
                evidence_id=self.evidence_id,
                sha256=self.sha256,
                representation=self.representation,
                error_message=f"Histogram computation failed: {e}",
            )
            setattr(err_data, "_request_id", self.request_id)
            try:
                self.finished_signal.emit(err_data)
            except RuntimeError:
                pass


# ════════════════════════════════════════════════════════════════════
# INTERACTIVE ROI PREVIEW WIDGET
# ════════════════════════════════════════════════════════════════════

class ROIPreviewLabel(QLabel):
    """Compact interactive image preview supporting accurate source-pixel ROI drag selection."""

    roi_selected = pyqtSignal(tuple)  # Emits (x, y, w, h) in original image pixel coords

    def __init__(self, parent=None):
        super().__init__(parent)
        self._source_w: int = 0
        self._source_h: int = 0
        self._pixmap_orig: Optional[QPixmap] = None
        self._draw_rect: QRect = QRect()
        self._roi_src: Optional[Tuple[int, int, int, int]] = None
        self._dragging: bool = False
        self._drag_start: QPoint = QPoint()
        self._drag_end: QPoint = QPoint()

        self.setAlignment(Qt.AlignCenter)
        self.setMinimumHeight(150)
        self.setMaximumHeight(210)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        self.setStyleSheet(
            f"background-color: {Bg.SECONDARY}; border: 1px solid {Border.DEFAULT}; "
            f"border-radius: 4px; color: {Text.MUTED}; font-size: 11px;"
        )
        self.setText("Click & drag on preview to select a Region of Interest (ROI)")

    def set_preview_array(self, rgb_or_gray: Optional[np.ndarray], active_roi: Optional[Tuple[int, int, int, int]] = None):
        self._roi_src = active_roi
        if rgb_or_gray is None or rgb_or_gray.size == 0:
            self._pixmap_orig = None
            self._source_w = 0
            self._source_h = 0
            self.setText("Preview unavailable for current evidence.")
            self.update()
            return

        arr = rgb_or_gray
        if arr.dtype == np.uint16:
            arr = (arr / 257.0).clip(0, 255).astype(np.uint8)
        h, w = arr.shape[:2]
        self._source_w = w
        self._source_h = h

        if arr.ndim == 2:
            buf = np.ascontiguousarray(arr, dtype=np.uint8)
            qimg = QImage(buf.data, w, h, w, QImage.Format_Grayscale8).copy()
        elif arr.shape[2] == 2:
            buf = np.ascontiguousarray(arr[:, :, 0], dtype=np.uint8)
            qimg = QImage(buf.data, w, h, w, QImage.Format_Grayscale8).copy()
        else:
            rgb = np.ascontiguousarray(arr[:, :, :3], dtype=np.uint8)
            qimg = QImage(rgb.data, w, h, w * 3, QImage.Format_RGB888).copy()

        self._pixmap_orig = QPixmap.fromImage(qimg)
        self.setText("")
        self.update()

    def set_roi(self, roi: Optional[Tuple[int, int, int, int]]):
        self._roi_src = roi
        self.update()

    def _compute_target_rect(self) -> QRect:
        if not self._pixmap_orig or self._pixmap_orig.isNull():
            return QRect()
        avail_w = max(10, self.width() - 8)
        avail_h = max(10, self.height() - 8)
        scaled = self._pixmap_orig.size()
        scaled.scale(avail_w, avail_h, Qt.KeepAspectRatio)
        x0 = (self.width() - scaled.width()) // 2
        y0 = (self.height() - scaled.height()) // 2
        return QRect(x0, y0, scaled.width(), scaled.height())

    def _widget_pt_to_source(self, pt: QPoint) -> Optional[Tuple[int, int]]:
        rect = self._compute_target_rect()
        if rect.isEmpty() or self._source_w <= 0 or self._source_h <= 0:
            return None
        cx = max(rect.left(), min(rect.right(), pt.x()))
        cy = max(rect.top(), min(rect.bottom(), pt.y()))
        sx = int(round(((cx - rect.left()) / float(max(1, rect.width()))) * self._source_w))
        sy = int(round(((cy - rect.top()) / float(max(1, rect.height()))) * self._source_h))
        return max(0, min(self._source_w - 1, sx)), max(0, min(self._source_h - 1, sy))

    def mousePressEvent(self, event: QMouseEvent):
        if event.button() == Qt.LeftButton and self._pixmap_orig is not None:
            rect = self._compute_target_rect()
            if rect.contains(event.pos()):
                self._dragging = True
                self._drag_start = event.pos()
                self._drag_end = event.pos()
                self.update()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent):
        if self._dragging:
            self._drag_end = event.pos()
            self.update()
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent):
        if self._dragging and event.button() == Qt.LeftButton:
            self._dragging = False
            p1 = self._widget_pt_to_source(self._drag_start)
            p2 = self._widget_pt_to_source(event.pos())
            if p1 and p2:
                rx = min(p1[0], p2[0])
                ry = min(p1[1], p2[1])
                rw = abs(p2[0] - p1[0])
                rh = abs(p2[1] - p1[1])
                if rw >= 8 and rh >= 8:
                    self._roi_src = (rx, ry, rw, rh)
                    self.roi_selected.emit(self._roi_src)
            self.update()
        super().mouseReleaseEvent(event)

    def paintEvent(self, event):
        super().paintEvent(event)
        if not self._pixmap_orig or self._pixmap_orig.isNull():
            return
        painter = QPainter(self)
        target = self._compute_target_rect()
        painter.drawPixmap(target, self._pixmap_orig)

        # Draw active ROI rectangle
        if self._roi_src and self._source_w > 0 and self._source_h > 0:
            rx, ry, rw, rh = self._roi_src
            wx = target.left() + int(round((rx / float(self._source_w)) * target.width()))
            wy = target.top() + int(round((ry / float(self._source_h)) * target.height()))
            ww = max(2, int(round((rw / float(self._source_w)) * target.width())))
            wh = max(2, int(round((rh / float(self._source_h)) * target.height())))
            painter.setPen(QPen(QColor("#229D91"), 2, Qt.SolidLine))
            painter.setBrush(QColor(34, 157, 145, 38))
            painter.drawRect(QRect(wx, wy, ww, wh))

        if self._dragging:
            x0 = min(self._drag_start.x(), self._drag_end.x())
            y0 = min(self._drag_start.y(), self._drag_end.y())
            w0 = abs(self._drag_end.x() - self._drag_start.x())
            h0 = abs(self._drag_end.y() - self._drag_start.y())
            painter.setPen(QPen(QColor("#17212D"), 1, Qt.DashLine))
            painter.setBrush(QColor(23, 33, 45, 30))
            painter.drawRect(QRect(x0, y0, w0, h0))


# ════════════════════════════════════════════════════════════════════
# HISTOGRAM EXAMINATION PAGE
# ════════════════════════════════════════════════════════════════════

class HistogramPage(QWidget):
    """Full Forensic Histogram Analyzer workspace with SQLite sync, ROI, and interpretation."""

    # Ordered visualization tabs mapping directly to render_histogram_plot_image modes
    _VIEW_TABS = [
        ("Grayscale", "grayscale"),
        ("RGB Combined", "rgb"),
        ("Red", "red"),
        ("Green", "green"),
        ("Blue", "blue"),
        ("CDF", "cdf"),
        ("Normalized", "normalized"),
    ]

    _SOURCE_ITEMS = [
        ("Original Evidence", "original"),
        ("OCR Preprocessed", "ocr_preprocessed"),
        ("ELA Result (Q=75, S=15)", "ela"),
        ("Grayscale Luminance (BT.601)", "grayscale"),
        ("Active Processed View", "processed"),
    ]

    def __init__(self, parent=None):
        super().__init__(parent)
        self._current_context = None
        self._current_path: str = ""
        self._current_case_id: str = ""
        self._current_evidence_id: str = ""
        self._current_sha256: str = ""
        self._current_page: int = 0
        self._total_pages: int = 1

        self._active_roi: Optional[Tuple[int, int, int, int]] = None
        self._full_image_baseline: Optional[HistogramData] = None
        self._hist_data: Optional[HistogramData] = None

        self._worker: Optional[HistogramWorker] = None
        self._retired_workers: list = []
        self._active_request_id: int = 0
        self._external_buffer_provider: Optional[Callable[[], Tuple[Optional[np.ndarray], bool]]] = None

        self._setup_ui()

    def set_external_buffer_provider(self, provider: Callable[[], Tuple[Optional[np.ndarray], bool]]):
        """Register an optional callback returning (bgr_or_rgb_array, is_bgr) for Active Processed View."""
        self._external_buffer_provider = provider

    def _setup_ui(self):
        root_layout = QVBoxLayout(self)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        # ── 1. Top Control Bar ──────────────────────────────────
        toolbar = QFrame()
        toolbar.setStyleSheet(f"background-color: {Bg.WHITE}; border-bottom: 1px solid {Border.DEFAULT};")
        tb_layout = QVBoxLayout(toolbar)
        tb_layout.setContentsMargins(12, 8, 12, 8)
        tb_layout.setSpacing(6)

        # Row A: Page identity + source representation + DPI + action buttons
        row_a = QHBoxLayout()
        row_a.setSpacing(6)

        title = QLabel("Histogram Analysis")
        title.setStyleSheet(f"font-size: 13.5px; font-weight: 700; color: {Text.PRIMARY}; border: none;")
        row_a.addWidget(title)

        self._lbl_sync_badge = QLabel("NO EVIDENCE")
        self._lbl_sync_badge.setStyleSheet(
            f"font-size: 10px; font-weight: 700; color: {Text.MUTED}; background-color: {Bg.SECONDARY}; "
            f"border: 1px solid {Border.DEFAULT}; border-radius: 4px; padding: 2px 6px;"
        )
        row_a.addWidget(self._lbl_sync_badge)

        row_a.addWidget(self._vsep())

        lbl_src = QLabel("Source:")
        lbl_src.setStyleSheet(f"font-size: 11px; font-weight: 600; color: {Text.MUTED}; border: none;")
        row_a.addWidget(lbl_src)

        self._combo_source = QComboBox()
        for label, key in self._SOURCE_ITEMS:
            self._combo_source.addItem(label, key)
        self._combo_source.setMinimumHeight(26)
        self._combo_source.setMinimumWidth(145)
        self._combo_source.setMaximumWidth(210)
        self._combo_source.currentIndexChanged.connect(self._on_source_changed)
        row_a.addWidget(self._combo_source)

        self._lbl_dpi = QLabel("DPI:")
        self._lbl_dpi.setStyleSheet(f"font-size: 11px; font-weight: 600; color: {Text.MUTED}; border: none;")
        self._combo_dpi = QComboBox()
        self._combo_dpi.addItems(["72 DPI", "150 DPI", "300 DPI"])
        self._combo_dpi.setCurrentIndex(1)
        self._combo_dpi.setMinimumHeight(26)
        self._combo_dpi.currentIndexChanged.connect(self._on_dpi_changed)
        self._lbl_dpi.hide()
        self._combo_dpi.hide()
        row_a.addWidget(self._lbl_dpi)
        row_a.addWidget(self._combo_dpi)

        self._lbl_page_info = QLabel("")
        self._lbl_page_info.setStyleSheet(f"font-size: 11px; font-weight: 600; color: {Text.SECONDARY}; border: none;")
        self._lbl_page_info.hide()
        row_a.addWidget(self._lbl_page_info)

        row_a.addStretch()

        self._btn_roi_toggle = QPushButton("ROI")
        self._btn_roi_toggle.setToolTip("Toggle Region of Interest (ROI) crop selector")
        self._btn_roi_toggle.setCheckable(True)
        self._btn_roi_toggle.setMinimumHeight(26)
        self._btn_roi_toggle.setCursor(Qt.PointingHandCursor)
        self._btn_roi_toggle.clicked.connect(self._on_toggle_roi_drawer)
        row_a.addWidget(self._btn_roi_toggle)

        self._btn_recalc = QPushButton("Recalc")
        self._btn_recalc.setToolTip("Force fresh histogram computation from pixels")
        self._btn_recalc.setMinimumHeight(26)
        self._btn_recalc.setCursor(Qt.PointingHandCursor)
        self._btn_recalc.clicked.connect(lambda: self._recalculate_histogram(force_recompute=True))
        row_a.addWidget(self._btn_recalc)

        self._btn_csv = QPushButton("CSV")
        self._btn_csv.setToolTip("Export exact bin counts, normalized proportions & CDF to CSV")
        self._btn_csv.setMinimumHeight(26)
        self._btn_csv.setCursor(Qt.PointingHandCursor)
        self._btn_csv.clicked.connect(self._export_csv)
        row_a.addWidget(self._btn_csv)

        self._btn_png = QPushButton("PNG")
        self._btn_png.setToolTip("Export current histogram plot image (PNG)")
        self._btn_png.setMinimumHeight(26)
        self._btn_png.setCursor(Qt.PointingHandCursor)
        self._btn_png.clicked.connect(self._export_png)
        row_a.addWidget(self._btn_png)

        self._btn_txt = QPushButton("TXT")
        self._btn_txt.setToolTip("Export full forensic histogram report (TXT)")
        self._btn_txt.setMinimumHeight(26)
        self._btn_txt.setCursor(Qt.PointingHandCursor)
        self._btn_txt.clicked.connect(self._export_txt)
        row_a.addWidget(self._btn_txt)

        for btn in (self._btn_roi_toggle, self._btn_recalc, self._btn_csv, self._btn_png, self._btn_txt):
            btn.setStyleSheet(f"""
                QPushButton {{
                    background-color: {Bg.WHITE}; color: {Text.PRIMARY};
                    border: 1px solid {Border.DEFAULT}; border-radius: 4px;
                    padding: 3px 8px; font-size: 11px; font-weight: 600;
                }}
                QPushButton:hover {{ border-color: {Brand.TEAL}; color: {Brand.TEAL}; background-color: {Brand.TEAL_LIGHT}; }}
                QPushButton:checked {{ background-color: {Brand.TEAL_LIGHT}; border-color: {Brand.TEAL}; color: {Brand.TEAL_HOVER}; }}
            """)

        tb_layout.addLayout(row_a)

        # Row B: Dedicated Full-Width Visualization Tabs (all 7 views visible simultaneously)
        self._view_tabs = QTabBar()
        self._view_tabs.setDrawBase(False)
        self._view_tabs.setExpanding(False)
        self._view_tabs.setUsesScrollButtons(False)
        for tab_label, tab_mode in self._VIEW_TABS:
            idx = self._view_tabs.addTab(tab_label)
            self._view_tabs.setTabData(idx, tab_mode)
        self._view_tabs.setCurrentIndex(1)  # Default: RGB Combined
        self._view_tabs.setStyleSheet(f"""
            QTabBar::tab {{
                background: {Bg.SECONDARY};
                color: {Text.SECONDARY};
                border: 1px solid {Border.DEFAULT};
                border-radius: 4px;
                padding: 4px 10px;
                margin-right: 4px;
                font-size: 11px;
                font-weight: 600;
            }}
            QTabBar::tab:selected {{
                background: {Brand.TEAL};
                color: #FFFFFF;
                border-color: {Brand.TEAL};
            }}
            QTabBar::tab:hover:!selected {{
                background: {Brand.TEAL_LIGHT};
                color: {Brand.TEAL_HOVER};
            }}
        """)
        self._view_tabs.currentChanged.connect(self._on_view_tab_changed)
        tb_layout.addWidget(self._view_tabs)

        # Row C: Y-Scale Unit + CDF Overlay + Graph Zoom
        row_b = QHBoxLayout()
        row_b.setSpacing(8)

        lbl_y = QLabel("Y-Axis:")
        lbl_y.setStyleSheet(f"font-size: 11px; font-weight: 600; color: {Text.MUTED}; border: none;")
        row_b.addWidget(lbl_y)

        self._combo_y_unit = QComboBox()
        self._combo_y_unit.setMinimumHeight(26)
        self._combo_y_unit.setMinimumWidth(145)
        self._populate_y_unit_options("rgb")
        self._combo_y_unit.currentIndexChanged.connect(self._on_visualization_option_changed)
        row_b.addWidget(self._combo_y_unit)

        self._chk_cdf = QCheckBox("CDF Overlay")
        self._chk_cdf.setToolTip("Overlay Cumulative Distribution Function (0-100%)")
        self._chk_cdf.setStyleSheet(f"font-size: 11px; font-weight: 600; color: {Text.PRIMARY}; border: none;")
        self._chk_cdf.toggled.connect(self._on_visualization_option_changed)
        row_b.addWidget(self._chk_cdf)

        row_b.addStretch()

        self._btn_zoom_in = QPushButton("Zoom +")
        self._btn_zoom_in.setToolTip("Zoom In intensity window")
        self._btn_zoom_out = QPushButton("Zoom -")
        self._btn_zoom_out.setToolTip("Zoom Out intensity window")
        self._btn_zoom_reset = QPushButton("Reset Zoom")
        self._btn_zoom_reset.setToolTip("Reset intensity zoom to full range")
        for zbtn in (self._btn_zoom_in, self._btn_zoom_out, self._btn_zoom_reset):
            zbtn.setMinimumHeight(26)
            zbtn.setCursor(Qt.PointingHandCursor)
            zbtn.setStyleSheet(f"""
                QPushButton {{
                    background-color: {Bg.WHITE}; color: {Text.SECONDARY};
                    border: 1px solid {Border.DEFAULT}; border-radius: 4px;
                    padding: 2px 9px; font-size: 11px; font-weight: 600;
                }}
                QPushButton:hover {{ border-color: {Brand.TEAL}; color: {Brand.TEAL}; }}
            """)
        row_b.addWidget(self._btn_zoom_in)
        row_b.addWidget(self._btn_zoom_out)
        row_b.addWidget(self._btn_zoom_reset)

        tb_layout.addLayout(row_b)
        root_layout.addWidget(toolbar)

        # Progress Indicator
        self._progress = QProgressBar()
        self._progress.setFixedHeight(3)
        self._progress.setRange(0, 0)
        self._progress.setTextVisible(False)
        self._progress.setStyleSheet(f"QProgressBar {{ border: none; background: {Bg.SECONDARY}; }} QProgressBar::chunk {{ background: {Brand.TEAL}; }}")
        self._progress.hide()
        root_layout.addWidget(self._progress)

        # ── 2. Full-Width Scrollable Analytical Workspace ───────
        main_scroll = QScrollArea()
        main_scroll.setWidgetResizable(True)
        main_scroll.setFrameShape(QFrame.NoFrame)
        main_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        main_scroll.setStyleSheet(f"QScrollArea {{ background-color: {Colors.BACKGROUND}; }}")

        workspace = QWidget()
        workspace.setStyleSheet(f"background-color: {Colors.BACKGROUND};")
        ws_layout = QVBoxLayout(workspace)
        ws_layout.setContentsMargins(14, 12, 14, 16)
        ws_layout.setSpacing(10)

        # Collapsible ROI Selector Drawer (hidden until toggled or active ROI)
        self._roi_drawer = QFrame()
        self._roi_drawer.setStyleSheet(f"""
            QFrame {{
                background-color: {Bg.WHITE};
                border: 1px solid {Border.DEFAULT};
                border-radius: 6px;
            }}
        """)
        roi_d_layout = QVBoxLayout(self._roi_drawer)
        roi_d_layout.setContentsMargins(10, 8, 10, 8)
        roi_d_layout.setSpacing(6)

        roi_hdr = QHBoxLayout()
        roi_title = QLabel("REGION OF INTEREST (ROI) SELECTION")
        roi_title.setStyleSheet(f"font-size: 11px; font-weight: 700; color: {Text.PRIMARY}; border: none; letter-spacing: 0.4px;")
        roi_hdr.addWidget(roi_title)
        self._lbl_roi_coords = QLabel("Full Image Active (drag below to crop ROI)")
        self._lbl_roi_coords.setStyleSheet(f"font-size: 11px; color: {Text.MUTED}; border: none;")
        roi_hdr.addWidget(self._lbl_roi_coords)
        roi_hdr.addStretch()
        self._btn_clear_roi = QPushButton("Clear ROI (Full Image)")
        self._btn_clear_roi.setMinimumHeight(24)
        self._btn_clear_roi.setCursor(Qt.PointingHandCursor)
        self._btn_clear_roi.setStyleSheet(
            f"QPushButton {{ background: {Bg.SECONDARY}; border: 1px solid {Border.DEFAULT}; border-radius: 4px; padding: 2px 8px; font-size: 11px; color: {Text.PRIMARY}; }}"
            f"QPushButton:hover {{ border-color: {Brand.TEAL}; color: {Brand.TEAL}; }}"
        )
        self._btn_clear_roi.clicked.connect(self._clear_roi)
        roi_hdr.addWidget(self._btn_clear_roi)
        roi_d_layout.addLayout(roi_hdr)

        self._roi_preview = ROIPreviewLabel()
        self._roi_preview.roi_selected.connect(self._on_roi_selected)
        roi_d_layout.addWidget(self._roi_preview)
        self._roi_drawer.hide()
        ws_layout.addWidget(self._roi_drawer)

        # Notice Banner (for 16-bit / Palette / Unsupported modes / ROI active)
        self._lbl_notice = QLabel("")
        self._lbl_notice.setWordWrap(True)
        self._lbl_notice.setStyleSheet(
            f"background-color: {Brand.TEAL_LIGHT}; color: {Brand.TEAL_HOVER}; "
            f"border: 1px solid #B8E2DE; border-radius: 4px; padding: 6px 10px; font-size: 11px;"
        )
        self._lbl_notice.hide()
        ws_layout.addWidget(self._lbl_notice)

        # Full-Width Histogram Canvas
        self._plot_widget = ForensicHistogramWidget()
        self._plot_widget.setMinimumHeight(340)
        self._plot_widget.setMaximumHeight(440)
        self._plot_widget.bin_hovered.connect(self._on_bin_hovered)
        self._plot_widget.zoom_changed.connect(self._on_zoom_changed)
        ws_layout.addWidget(self._plot_widget)

        # Wire Zoom buttons now that _plot_widget exists
        self._btn_zoom_in.clicked.connect(self._plot_widget.zoom_in)
        self._btn_zoom_out.clicked.connect(self._plot_widget.zoom_out)
        self._btn_zoom_reset.clicked.connect(self._plot_widget.reset_zoom)

        # Cursor Inspection Readout Bar
        hover_bar = QFrame()
        hover_bar.setStyleSheet(f"background-color: {Bg.WHITE}; border: 1px solid {Border.DEFAULT}; border-radius: 4px;")
        hb_layout = QHBoxLayout(hover_bar)
        hb_layout.setContentsMargins(10, 6, 10, 6)
        self._lbl_hover_readout = QLabel(
            "Cursor Inspection: Hover over plot for exact bin count, probability & CDF. Drag horizontally to zoom; double-click to reset."
        )
        self._lbl_hover_readout.setWordWrap(True)
        self._lbl_hover_readout.setStyleSheet(f"font-size: 11px; color: {Text.SECONDARY}; font-family: 'Consolas', monospace; border: none;")
        hb_layout.addWidget(self._lbl_hover_readout)
        ws_layout.addWidget(hover_bar)

        # ROI vs Full-Image Comparison Card (visible only when ROI active)
        self._roi_cmp_card = QFrame()
        self._roi_cmp_card.setStyleSheet(
            f"QFrame {{ background-color: {Bg.WHITE}; border: 1px solid #B8E2DE; border-radius: 6px; }}"
        )
        rc_layout = QVBoxLayout(self._roi_cmp_card)
        rc_layout.setContentsMargins(14, 10, 14, 10)
        rc_layout.setSpacing(4)
        rc_title = QLabel("ROI VS FULL IMAGE COMPARISON")
        rc_title.setStyleSheet(f"font-size: 10.5px; font-weight: 700; color: {Brand.TEAL_HOVER}; border: none; letter-spacing: 0.5px;")
        rc_layout.addWidget(rc_title)
        self._lbl_roi_cmp_body = QLabel("—")
        self._lbl_roi_cmp_body.setWordWrap(True)
        self._lbl_roi_cmp_body.setStyleSheet(f"font-size: 11.5px; color: {Text.PRIMARY}; border: none;")
        rc_layout.addWidget(self._lbl_roi_cmp_body)
        self._roi_cmp_card.hide()
        ws_layout.addWidget(self._roi_cmp_card)

        # ── 3. Structured Two-Column Statistics & Provenance Grid ──
        cards_row = QHBoxLayout()
        cards_row.setSpacing(12)

        # Left Card: Image Statistical Analysis + RGB Channel Table
        stats_card = QFrame()
        stats_card.setStyleSheet(f"QFrame {{ background-color: {Bg.WHITE}; border: 1px solid {Border.DEFAULT}; border-radius: 6px; }}")
        sc_layout = QVBoxLayout(stats_card)
        sc_layout.setContentsMargins(14, 12, 14, 12)
        sc_layout.setSpacing(6)

        sc_layout.addWidget(SectionLabel("Image Statistical Analysis"))
        self._lbl_stats_scope = QLabel("Scope: Grayscale Luminance (BT.601)")
        self._lbl_stats_scope.setWordWrap(True)
        self._lbl_stats_scope.setStyleSheet(
            f"font-size: 11px; font-weight: 600; color: {Brand.TEAL_HOVER}; "
            f"background-color: {Brand.TEAL_LIGHT}; border: 1px solid #B8E2DE; "
            f"border-radius: 4px; padding: 4px 8px;"
        )
        sc_layout.addWidget(self._lbl_stats_scope)

        self._row_pixels = InfoRow("Total Pixels", "—", key_width=148)
        self._row_mean = InfoRow("Mean Intensity", "—", key_width=148)
        self._row_median = InfoRow("Median Intensity", "—", key_width=148)
        self._row_std = InfoRow("Std Deviation", "—", key_width=148)
        self._row_minmax = InfoRow("Min / Max", "—", key_width=148)
        self._row_dyn_range = InfoRow("Dynamic Range", "—", key_width=148)
        self._row_percentiles = InfoRow("P5 / P25 / P75 / P95", "—", key_width=148)
        for r in (
            self._row_pixels, self._row_mean, self._row_median,
            self._row_std, self._row_minmax, self._row_dyn_range, self._row_percentiles
        ):
            sc_layout.addWidget(r)

        self._rgb_section_lbl = SectionLabel("Independent RGB Channel Statistics")
        sc_layout.addWidget(self._rgb_section_lbl)

        self._rgb_table = QTableWidget(3, 5)
        self._rgb_table.setHorizontalHeaderLabels(["Channel", "Mean", "Median", "Std Dev", "Min–Max"])
        self._rgb_table.verticalHeader().setVisible(False)
        self._rgb_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self._rgb_table.setSelectionMode(QAbstractItemView.NoSelection)
        self._rgb_table.setFixedHeight(112)
        self._rgb_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self._rgb_table.setStyleSheet(f"""
            QTableWidget {{
                background-color: {Bg.WHITE};
                border: 1px solid {Border.DEFAULT};
                border-radius: 4px;
                gridline-color: {Border.SUBTLE};
                font-size: 11px;
                color: {Text.PRIMARY};
            }}
            QHeaderView::section {{
                background-color: {Bg.SECONDARY};
                color: {Text.MUTED};
                border: none;
                border-bottom: 1px solid {Border.DEFAULT};
                padding: 4px;
                font-size: 10px;
                font-weight: 700;
            }}
        """)
        for idx, ch_name in enumerate(("Red", "Green", "Blue")):
            item = QTableWidgetItem(ch_name)
            item.setTextAlignment(Qt.AlignCenter)
            self._rgb_table.setItem(idx, 0, item)
            for col in range(1, 5):
                c_item = QTableWidgetItem("—")
                c_item.setTextAlignment(Qt.AlignCenter)
                self._rgb_table.setItem(idx, col, c_item)
        sc_layout.addWidget(self._rgb_table)
        sc_layout.addStretch()
        cards_row.addWidget(stats_card, 1)

        # Right Card: Tonal Distribution, Clipping & Provenance
        tonal_card = QFrame()
        tonal_card.setStyleSheet(f"QFrame {{ background-color: {Bg.WHITE}; border: 1px solid {Border.DEFAULT}; border-radius: 6px; }}")
        tc_layout = QVBoxLayout(tonal_card)
        tc_layout.setContentsMargins(14, 12, 14, 12)
        tc_layout.setSpacing(6)

        tc_layout.addWidget(SectionLabel("Tonal Distribution & Clipping"))
        self._lbl_tonal_note = QLabel("Configurable analytical bands (0-85 / 86-170 / 171-255):")
        self._lbl_tonal_note.setWordWrap(True)
        self._lbl_tonal_note.setStyleSheet(f"font-size: 10.5px; color: {Text.MUTED}; border: none;")
        tc_layout.addWidget(self._lbl_tonal_note)

        self._row_shadows = InfoRow("Shadows (0-85)", "—", key_width=148)
        self._row_midtones = InfoRow("Midtones (86-170)", "—", key_width=148)
        self._row_highlights = InfoRow("Highlights (171-255)", "—", key_width=148)
        self._row_black_clip = InfoRow("Black Clip (0)", "—", key_width=148)
        self._row_white_clip = InfoRow("White Clip (Max)", "—", key_width=148)
        for r in (self._row_shadows, self._row_midtones, self._row_highlights, self._row_black_clip, self._row_white_clip):
            tc_layout.addWidget(r)

        tc_layout.addWidget(Separator())
        tc_layout.addWidget(SectionLabel("Provenance & Integrity"))
        self._row_prov_ev = InfoRow("Evidence / Case", "—", key_width=118)
        self._row_prov_hash = InfoRow("SHA-256", "—", key_width=118)
        self._row_prov_run = InfoRow("Run ID", "—", key_width=118)
        self._row_prov_dims = InfoRow("Dimensions", "—", key_width=118)
        self._row_prov_mode = InfoRow("Mode / Depth", "—", key_width=118)
        self._row_prov_bins = InfoRow("Intensity Bins", "—", key_width=118)
        self._row_prov_source = InfoRow("Source / ROI", "—", key_width=118)
        self._row_prov_inv = InfoRow("Sum Invariant", "—", key_width=118)
        self._row_prov_time = InfoRow("Computed", "—", key_width=118)
        for r in (
            self._row_prov_ev, self._row_prov_hash, self._row_prov_run,
            self._row_prov_dims, self._row_prov_mode, self._row_prov_bins,
            self._row_prov_source, self._row_prov_inv, self._row_prov_time,
        ):
            tc_layout.addWidget(r)
        tc_layout.addStretch()
        cards_row.addWidget(tonal_card, 1)

        ws_layout.addLayout(cards_row)

        # ── 4. Full-Width HISTOGRAM INTERPRETATION Card (Phase 4.4) ──
        interp_card = QFrame()
        interp_card.setStyleSheet(f"""
            QFrame {{
                background-color: {Bg.WHITE};
                border: 1px solid {Border.DEFAULT};
                border-radius: 6px;
            }}
        """)
        ic_layout = QVBoxLayout(interp_card)
        ic_layout.setContentsMargins(14, 12, 14, 12)
        ic_layout.setSpacing(6)

        ic_hdr = QLabel("HISTOGRAM INTERPRETATION")
        ic_hdr.setStyleSheet(f"font-size: 11px; font-weight: 700; color: {Text.PRIMARY}; letter-spacing: 0.6px; border: none;")
        ic_layout.addWidget(ic_hdr)

        self._interp_rows: Dict[str, QLabel] = {}
        interp_keys = [
            "Intensity Distribution",
            "Shadow Distribution",
            "Midtone Distribution",
            "Highlight Distribution",
            "Channel Distribution",
            "Dynamic Range",
            "Advisory Note",
        ]
        grid_interp = QGridLayout()
        grid_interp.setHorizontalSpacing(14)
        grid_interp.setVerticalSpacing(5)
        grid_interp.setColumnStretch(1, 1)
        for r_idx, key in enumerate(interp_keys):
            k_lbl = QLabel(f"{key}:")
            k_lbl.setAlignment(Qt.AlignTop | Qt.AlignLeft)
            k_lbl.setStyleSheet(f"font-size: 11px; font-weight: 600; color: {Text.MUTED}; border: none; min-width: 145px;")
            v_lbl = QLabel("—")
            v_lbl.setWordWrap(True)
            color = Text.MUTED if key == "Advisory Note" else Text.PRIMARY
            v_lbl.setStyleSheet(f"font-size: 11.5px; color: {color}; border: none;")
            grid_interp.addWidget(k_lbl, r_idx, 0)
            grid_interp.addWidget(v_lbl, r_idx, 1)
            self._interp_rows[key] = v_lbl
        ic_layout.addLayout(grid_interp)
        ws_layout.addWidget(interp_card)

        ws_layout.addStretch()
        main_scroll.setWidget(workspace)
        root_layout.addWidget(main_scroll, 1)

    @staticmethod
    def _vsep() -> QFrame:
        sep = QFrame()
        sep.setFrameShape(QFrame.VLine)
        sep.setFixedWidth(1)
        sep.setStyleSheet(f"background-color: {Border.DEFAULT}; border: none;")
        return sep

    # ── Y-Axis Unit Selection Helpers ───────────────────────────

    def _active_mode(self) -> str:
        idx = self._view_tabs.currentIndex()
        data = self._view_tabs.tabData(idx)
        return str(data) if data else "rgb"

    def _active_y_unit(self) -> str:
        data = self._combo_y_unit.currentData()
        return str(data) if data else "auto"

    def _populate_y_unit_options(self, mode: str):
        prev_unit = self._combo_y_unit.currentData()
        self._combo_y_unit.blockSignals(True)
        self._combo_y_unit.clear()
        if mode == "cdf":
            self._combo_y_unit.addItem("Cumulative %", "cumulative_pct")
            self._combo_y_unit.addItem("Cumulative Count", "cumulative_count")
            if prev_unit in ("cumulative_pct", "cumulative_count"):
                self._combo_y_unit.setCurrentIndex(self._combo_y_unit.findData(prev_unit))
        elif mode == "normalized":
            self._combo_y_unit.addItem("Percentage (%)", "percentage")
            self._combo_y_unit.addItem("Proportion (0-1)", "proportion")
            if prev_unit in ("percentage", "proportion"):
                self._combo_y_unit.setCurrentIndex(self._combo_y_unit.findData(prev_unit))
        else:
            self._combo_y_unit.addItem("Linear Count", "count")
            self._combo_y_unit.addItem("Log Scale (Log10)", "log")
            self._combo_y_unit.addItem("Percentage (%)", "percentage")
            self._combo_y_unit.addItem("Proportion (0-1)", "proportion")
            if prev_unit in ("count", "log", "percentage", "proportion"):
                self._combo_y_unit.setCurrentIndex(self._combo_y_unit.findData(prev_unit))
        self._combo_y_unit.blockSignals(False)

    # ── Synchronization With Global ApplicationState ────────────

    def set_current_context(self, context):
        """Sync histogram analyzer seamlessly to Case + Evidence + Document + Page."""
        self._current_context = context
        doc = context.document if context else None
        case = context.case if context else None
        evidence = context.evidence if context else None

        if not doc or not getattr(doc, "file_path", ""):
            self._current_path = ""
            self._current_case_id = ""
            self._current_evidence_id = ""
            self._current_sha256 = ""
            self._current_page = 0
            self._total_pages = 1
            self._active_roi = None
            self._full_image_baseline = None
            self._hist_data = None
            self._plot_widget.clear()
            self._roi_preview.set_preview_array(None)
            self._reset_statistics_ui()
            return

        new_case_id = case.case_id if case else ""
        new_evidence_id = evidence.evidence_id if evidence else ""
        new_sha256 = getattr(doc, "sha256", "") or (evidence.sha256 if evidence else "")
        new_page = max(0, int(getattr(doc, "current_page", 1)) - 1)
        new_total_pages = max(1, int(getattr(doc, "page_count", 1)))

        is_pdf = doc.file_path.lower().endswith(".pdf")
        self._lbl_dpi.setVisible(is_pdf)
        self._combo_dpi.setVisible(is_pdf)
        self._lbl_page_info.setVisible(is_pdf)
        if is_pdf:
            self._lbl_page_info.setText(f"Page {new_page + 1} / {new_total_pages}")

        identity_changed = (
            doc.file_path != self._current_path
            or new_case_id != self._current_case_id
            or new_evidence_id != self._current_evidence_id
            or new_sha256 != self._current_sha256
            or new_page != self._current_page
        )

        if identity_changed or self._hist_data is None:
            if doc.file_path != self._current_path or new_sha256 != self._current_sha256 or new_page != self._current_page:
                self._active_roi = None
                self._full_image_baseline = None
            self._current_path = doc.file_path
            self._current_case_id = new_case_id
            self._current_evidence_id = new_evidence_id
            self._current_sha256 = new_sha256
            self._current_page = new_page
            self._total_pages = new_total_pages
            self._refresh_roi_preview()
            self._recalculate_histogram(force_recompute=False)

    def load_document(self, file_path: str, page_num: int = 0):
        """Direct file load path (preserved for standalone invocation/testing)."""
        self._current_path = file_path
        self._current_page = max(0, int(page_num))
        self._active_roi = None
        self._full_image_baseline = None
        is_pdf = file_path.lower().endswith(".pdf")
        self._lbl_dpi.setVisible(is_pdf)
        self._combo_dpi.setVisible(is_pdf)
        self._refresh_roi_preview()
        self._recalculate_histogram(force_recompute=False)

    def _refresh_roi_preview(self):
        if not self._current_path or not os.path.exists(self._current_path):
            self._roi_preview.set_preview_array(None)
            return
        rep = self._combo_source.currentData() or "original"
        dpi = self._selected_dpi()
        ext_buf, ext_is_bgr = self._get_external_buffer()
        arr, _ = extract_pixel_array_from_representation(
            self._current_path,
            representation=rep,
            page_num=self._current_page,
            dpi=dpi,
            roi=None,
            external_bgr_or_rgb=ext_buf,
            external_is_bgr=ext_is_bgr,
        )
        self._roi_preview.set_preview_array(arr, active_roi=self._active_roi)
        if self._active_roi:
            rx, ry, rw, rh = self._active_roi
            self._lbl_roi_coords.setText(f"Active ROI: x={rx}, y={ry}, {rw}×{rh} px")
        else:
            self._lbl_roi_coords.setText("Full Image Active (drag below to crop ROI)")

    def _selected_dpi(self) -> int:
        dpi_text = self._combo_dpi.currentText()
        if "72" in dpi_text:
            return 72
        if "300" in dpi_text:
            return 300
        return 150

    def _get_external_buffer(self) -> Tuple[Optional[np.ndarray], bool]:
        if self._external_buffer_provider is not None:
            try:
                return self._external_buffer_provider()
            except Exception:
                pass
        return None, True

    def _recalculate_histogram(self, force_recompute: bool = False):
        if not self._current_path or not os.path.exists(self._current_path):
            return

        rep = str(self._combo_source.currentData() or "original")
        source_label = self._combo_source.currentText()
        dpi = self._selected_dpi()
        roi_key = ",".join(str(v) for v in self._active_roi) if self._active_roi else ""
        mode = self._active_mode()

        # Check SQLite cache for deterministic representations (skip live mutable 'processed' buffer)
        if not force_recompute and rep != "processed":
            try:
                db = get_db()
                cached = db.get_histogram_analysis(
                    evidence_id=self._current_evidence_id,
                    sha256=self._current_sha256,
                    representation=rep,
                    page_number=self._current_page,
                    dpi=dpi,
                    roi_key=roi_key,
                    case_id=self._current_case_id,
                    file_path=self._current_path,
                )
                if cached is not None and cached.hist_gray is not None:
                    self._apply_histogram_result(cached, cached_from_db=True)
                    return
            except Exception as e:
                logger.warning(f"Histogram DB lookup failed (recomputing): {e}")

        # Cancel prior worker cleanly without unsafe QThread.terminate()
        self._active_request_id += 1
        req_id = self._active_request_id
        if self._worker and self._worker.isRunning():
            self._worker.cancel()
            old_w = self._worker
            self._retired_workers.append(old_w)
            old_w.finished.connect(lambda w=old_w: self._cleanup_retired_worker(w))

        ext_buf = None
        ext_is_bgr = True
        if rep == "processed":
            ext_buf, ext_is_bgr = self._get_external_buffer()
            if ext_buf is None:
                QMessageBox.information(
                    self, "Processed Buffer Unavailable",
                    "No modified/filtered image is currently active in the Document Analysis or ELA viewer. "
                    "Showing Original Evidence instead."
                )
                idx = self._combo_source.findData("original")
                if idx >= 0:
                    self._combo_source.blockSignals(True)
                    self._combo_source.setCurrentIndex(idx)
                    self._combo_source.blockSignals(False)
                rep = "original"
                source_label = "Original Evidence"

        self._lbl_sync_badge.setText("COMPUTING...")
        self._lbl_sync_badge.setStyleSheet(
            f"font-size: 10px; font-weight: 700; color: {Brand.TEAL_HOVER}; background-color: {Brand.TEAL_LIGHT}; "
            f"border: 1px solid #B8E2DE; border-radius: 4px; padding: 2px 8px;"
        )
        self._progress.show()

        self._worker = HistogramWorker(
            file_path=self._current_path,
            page_num=self._current_page,
            dpi=dpi,
            channel_mode=mode,
            source_label=source_label,
            case_id=self._current_case_id,
            evidence_id=self._current_evidence_id,
            sha256=self._current_sha256,
            representation=rep,
            roi=self._active_roi,
            external_buffer=ext_buf,
            external_is_bgr=ext_is_bgr,
            request_id=req_id,
        )
        self._worker.finished_signal.connect(self._on_histogram_calculated)
        self._worker.start()

    def _cleanup_retired_worker(self, w: HistogramWorker):
        if w in self._retired_workers:
            self._retired_workers.remove(w)

    def _on_histogram_calculated(self, hist_data: HistogramData):
        req_id = getattr(hist_data, "_request_id", self._active_request_id)
        if req_id != self._active_request_id:
            return  # Ignore superseded background completion

        self._progress.hide()

        if hist_data.error_message:
            self._hist_data = hist_data
            self._plot_widget.set_data(hist_data)
            self._lbl_sync_badge.setText("LIMITATION / ERROR")
            self._lbl_sync_badge.setStyleSheet(
                "font-size: 10px; font-weight: 700; color: #991B1B; background-color: #FEF2F2; "
                "border: 1px solid #FECACA; border-radius: 4px; padding: 2px 8px;"
            )
            self._reset_statistics_ui()
            return

        # Persist to SQLite & processing_history for non-transient representations
        if hist_data.representation != "processed" and (self._current_evidence_id or self._current_sha256 or self._current_path):
            try:
                db = get_db()
                db.save_histogram_analysis(hist_data)
                if self._current_evidence_id:
                    db.add_processing_history(
                        self._current_case_id,
                        self._current_evidence_id,
                        f"Histogram Analysis ({hist_data.representation})",
                        {
                            "run_id": hist_data.analysis_run_id,
                            "page": hist_data.page_num,
                            "dpi": hist_data.render_dpi,
                            "roi": hist_data.roi_key or "full",
                            "bit_depth": hist_data.bit_depth,
                        },
                    )
            except Exception as e:
                logger.warning(f"Failed saving histogram analysis to DB: {e}")

        self._apply_histogram_result(hist_data, cached_from_db=False)

    def _apply_histogram_result(self, hist_data: HistogramData, cached_from_db: bool):
        self._hist_data = hist_data
        self._progress.hide()

        # Cache full-image baseline when viewing non-ROI original evidence so ROI can compare against it
        if not hist_data.roi and hist_data.representation == "original":
            self._full_image_baseline = hist_data

        # Ensure grayscale images still render cleanly if user was on an RGB tab
        mode = self._active_mode()
        if hist_data.is_grayscale and mode in ("red", "green", "blue"):
            mode = "grayscale"
            self._view_tabs.blockSignals(True)
            self._view_tabs.setCurrentIndex(0)
            self._view_tabs.blockSignals(False)
            self._populate_y_unit_options(mode)

        y_unit = self._active_y_unit()
        log_scale = (y_unit == "log")
        show_cdf = self._chk_cdf.isChecked() and (mode != "cdf")

        self._plot_widget.set_data(
            hist_data,
            mode=mode,
            log_scale=log_scale,
            show_cdf=show_cdf,
            y_unit=y_unit,
        )
        self._update_statistics_ui(hist_data, cached_from_db=cached_from_db)

    def _update_statistics_ui(self, hist_data: HistogramData, cached_from_db: bool = False):
        # Badge & Notice
        if cached_from_db:
            self._lbl_sync_badge.setText("SQLITE CACHED")
            self._lbl_sync_badge.setStyleSheet(
                "font-size: 10px; font-weight: 700; color: #065F46; background-color: #ECFDF5; "
                "border: 1px solid #A7F3D0; border-radius: 4px; padding: 2px 8px;"
            )
        else:
            self._lbl_sync_badge.setText("COMPUTED & SYNCED")
            self._lbl_sync_badge.setStyleSheet(
                f"font-size: 10px; font-weight: 700; color: {Brand.TEAL_HOVER}; background-color: {Brand.TEAL_LIGHT}; "
                f"border: 1px solid #B8E2DE; border-radius: 4px; padding: 2px 8px;"
            )

        notices = []
        if hist_data.limitation_note:
            notices.append(hist_data.limitation_note)
        if hist_data.native_16bit:
            notices.append(f"16-bit precision preserved ({hist_data.bins:,} native bins; chart grouped into 256 buckets for visualization).")
        if hist_data.roi:
            rx, ry, rw, rh = hist_data.roi
            notices.append(f"ROI Mode Active: x={rx}, y={ry}, size={rw}×{rh} px (original file unmodified).")
        if notices:
            self._lbl_notice.setText("  |  ".join(notices))
            self._lbl_notice.show()
        else:
            self._lbl_notice.hide()

        # Stats Scope & Core Numbers
        self._lbl_stats_scope.setText(f"Scope: {hist_data.stats_scope}")
        st = hist_data.stats or {}
        self._row_pixels.set_value(f"{st.get('pixel_count', 0):,}")
        self._row_mean.set_value(str(st.get("mean", "—")))
        self._row_median.set_value(str(st.get("median", "—")))
        self._row_std.set_value(str(st.get("std_dev", "—")))
        self._row_minmax.set_value(f"{st.get('min', '—')}  /  {st.get('max', '—')}")
        self._row_dyn_range.set_value(f"{st.get('dynamic_range', '—')} (of 0..{hist_data.intensity_max:,})")
        pcts = st.get("percentiles", {})
        self._row_percentiles.set_value(
            f"{pcts.get('P5', '-')} / {pcts.get('P25', '-')} / {pcts.get('P75', '-')} / {pcts.get('P95', '-')}"
        )

        # RGB Channel Table
        has_rgb = bool(hist_data.channel_stats) and not hist_data.is_grayscale
        self._rgb_section_lbl.setVisible(has_rgb)
        self._rgb_table.setVisible(has_rgb)
        if has_rgb:
            for idx, ch_name in enumerate(("Red", "Green", "Blue")):
                cs = hist_data.channel_stats.get(ch_name, {})
                vals = [
                    ch_name,
                    str(cs.get("mean", "—")),
                    str(cs.get("median", "—")),
                    str(cs.get("std_dev", "—")),
                    f"{cs.get('min', 0)}–{cs.get('max', 0)}",
                ]
                for col, v_str in enumerate(vals):
                    item = self._rgb_table.item(idx, col)
                    if item:
                        item.setText(v_str)

        # Tonal Distribution & Clipping
        tn = hist_data.tonal or {}
        self._lbl_tonal_note.setText(
            f"Analytical bands ({tn.get('shadows_range', '0-85')} / "
            f"{tn.get('midtones_range', '86-170')} / {tn.get('highlights_range', '171-255')}):"
        )
        self._row_shadows.set_value(f"{tn.get('shadows_pct', 0)}% ({tn.get('shadows_count', 0):,})")
        self._row_midtones.set_value(f"{tn.get('midtones_pct', 0)}% ({tn.get('midtones_count', 0):,})")
        self._row_highlights.set_value(f"{tn.get('highlights_pct', 0)}% ({tn.get('highlights_count', 0):,})")

        cl = hist_data.clipping or {}
        self._row_black_clip.set_value(f"{cl.get('black_count', 0):,} px ({cl.get('black_pct', 0)}%)")
        self._row_white_clip.set_value(f"{cl.get('white_count', 0):,} px ({cl.get('white_pct', 0)}%)")

        # ROI Comparison Card
        if hist_data.roi and self._full_image_baseline and self._full_image_baseline.stats:
            f_st = self._full_image_baseline.stats
            r_st = hist_data.stats
            self._lbl_roi_cmp_body.setText(
                f"Full Image: {f_st.get('pixel_count', 0):,} px | Mean {f_st.get('mean', '—')} | SD {f_st.get('std_dev', '—')} | Range {f_st.get('min', 0)}–{f_st.get('max', 0)}\n"
                f"Selected ROI: {r_st.get('pixel_count', 0):,} px | Mean {r_st.get('mean', '—')} | SD {r_st.get('std_dev', '—')} | Range {r_st.get('min', 0)}–{r_st.get('max', 0)}"
            )
            self._roi_cmp_card.show()
        else:
            self._roi_cmp_card.hide()

        # Provenance
        self._row_prov_ev.set_value(f"{hist_data.evidence_id or 'Local'} ({hist_data.case_id or 'No Case'})")
        self._row_prov_hash.set_value(f"{hist_data.sha256[:16]}..." if hist_data.sha256 else "Not Computed")
        self._row_prov_run.set_value(hist_data.analysis_run_id or "—")
        self._row_prov_dims.set_value(f"{hist_data.width} × {hist_data.height} px")
        self._row_prov_mode.set_value(f"{hist_data.color_space} | {hist_data.bit_depth}-bit")
        self._row_prov_bins.set_value(f"{hist_data.bins:,} bins (0..{hist_data.intensity_max:,})")
        src_txt = hist_data.source_label
        if hist_data.total_pages > 1:
            src_txt += f" (P.{hist_data.page_num}/{hist_data.total_pages})"
        self._row_prov_source.set_value(src_txt)
        inv_txt = "PASSED (Sum == Total Px)" if hist_data.invariant_passed else f"FAILED: {hist_data.invariant_notes}"
        self._row_prov_inv.set_value(inv_txt)
        self._row_prov_time.set_value(hist_data.timestamp_ist or "—")

        # Interpretation Panel
        interp = hist_data.interpretation or generate_histogram_interpretation(hist_data)
        for key, lbl in self._interp_rows.items():
            lbl.setText(interp.get(key, "—"))

    def _reset_statistics_ui(self):
        self._lbl_notice.hide()
        self._roi_cmp_card.hide()
        for r in (
            self._row_pixels, self._row_mean, self._row_median, self._row_std,
            self._row_minmax, self._row_dyn_range, self._row_percentiles,
            self._row_shadows, self._row_midtones, self._row_highlights,
            self._row_black_clip, self._row_white_clip,
            self._row_prov_ev, self._row_prov_hash, self._row_prov_run,
            self._row_prov_dims, self._row_prov_mode, self._row_prov_bins,
            self._row_prov_source, self._row_prov_inv, self._row_prov_time,
        ):
            r.set_value("—")
        for idx in range(3):
            for col in range(1, 5):
                item = self._rgb_table.item(idx, col)
                if item:
                    item.setText("—")
        for lbl in self._interp_rows.values():
            lbl.setText("—")

    # ── Event Handlers ──────────────────────────────────────────

    def _on_view_tab_changed(self, idx: int):
        mode = self._active_mode()
        self._populate_y_unit_options(mode)
        self._chk_cdf.setEnabled(mode != "cdf")
        self._apply_current_plot_options()

    def _on_mode_changed(self):
        self._on_view_tab_changed(self._view_tabs.currentIndex())

    def _on_source_changed(self):
        self._refresh_roi_preview()
        self._recalculate_histogram(force_recompute=False)

    def _on_dpi_changed(self):
        self._refresh_roi_preview()
        self._recalculate_histogram(force_recompute=False)

    def _on_visualization_option_changed(self):
        self._apply_current_plot_options()

    def _apply_current_plot_options(self):
        if self._hist_data is None:
            return
        mode = self._active_mode()
        y_unit = self._active_y_unit()
        log_scale = (y_unit == "log")
        show_cdf = self._chk_cdf.isChecked() and (mode != "cdf")
        self._plot_widget.set_data(
            self._hist_data,
            mode=mode,
            log_scale=log_scale,
            show_cdf=show_cdf,
            y_unit=y_unit,
        )

    def _on_zoom_changed(self, x_range):
        if x_range:
            self._btn_zoom_reset.setText(f"Reset ({x_range[0]}–{x_range[1]})")
        else:
            self._btn_zoom_reset.setText("Reset Zoom")

    def _on_toggle_roi_drawer(self, checked: bool):
        self._roi_drawer.setVisible(checked)
        if checked:
            self._refresh_roi_preview()

    def _on_roi_selected(self, roi_tuple: Tuple[int, int, int, int]):
        self._active_roi = roi_tuple
        self._roi_preview.set_roi(roi_tuple)
        rx, ry, rw, rh = roi_tuple
        self._lbl_roi_coords.setText(f"Active ROI: x={rx}, y={ry}, {rw}×{rh} px")
        self._recalculate_histogram(force_recompute=False)

    def _clear_roi(self):
        if self._active_roi is not None:
            self._active_roi = None
            self._roi_preview.set_roi(None)
            self._lbl_roi_coords.setText("Full Image Active (drag below to crop ROI)")
            self._recalculate_histogram(force_recompute=False)

    def _on_bin_hovered(self, bin_idx: int):
        if self._hist_data is None or bin_idx < 0:
            self._lbl_hover_readout.setText(
                "Cursor Inspection: Hover over plot for exact bin count, probability & CDF. Drag horizontally to zoom; double-click to reset."
            )
            return
        d = self._hist_data
        total = max(1, d.total_pixels)
        if d.native_16bit:
            bin_lbl = f"Bucket {bin_idx} ({bin_idx * 256:,}–{bin_idx * 256 + 255:,})"
        else:
            bin_lbl = f"Intensity {bin_idx}"

        g_c = int(d.hist_gray[bin_idx]) if d.hist_gray is not None else 0
        g_pct = (g_c / float(total)) * 100.0
        g_cdf = float(d.cdf_gray[bin_idx]) if d.cdf_gray is not None else 0.0
        if d.hist_red is not None and not d.is_grayscale:
            r_c = int(d.hist_red[bin_idx])
            g2_c = int(d.hist_green[bin_idx])
            b_c = int(d.hist_blue[bin_idx])
            self._lbl_hover_readout.setText(
                f"{bin_lbl}  |  R: {r_c:,}  G: {g2_c:,}  B: {b_c:,}  |  Lum: {g_c:,} ({g_pct:.3f}%)  |  CDF: {g_cdf:.2f}%"
            )
        else:
            self._lbl_hover_readout.setText(
                f"{bin_lbl}  |  Count: {g_c:,} px ({g_pct:.3f}% of total)  |  CDF: {g_cdf:.2f}%"
            )

    # ── Export Handlers ─────────────────────────────────────────

    def _export_csv(self):
        if self._hist_data is None:
            QMessageBox.information(self, "No Data", "No histogram calculated to export.")
            return
        path, _ = QFileDialog.getSaveFileName(
            self, "Export Histogram CSV", "histogram_data.csv", "CSV Files (*.csv)"
        )
        if path:
            if export_histogram_csv(self._hist_data, path):
                QMessageBox.information(self, "Export Complete", f"CSV exported successfully:\n{path}")
            else:
                QMessageBox.warning(self, "Export Failed", "Could not write CSV file.")

    def _export_png(self):
        if self._hist_data is None:
            QMessageBox.information(self, "No Data", "No histogram rendered to export.")
            return
        path, _ = QFileDialog.getSaveFileName(
            self, "Export Histogram Plot PNG", "histogram_plot.png", "PNG Images (*.png)"
        )
        if path:
            pm = self._plot_widget.pixmap()
            if pm and not pm.isNull() and pm.save(path, "PNG"):
                QMessageBox.information(self, "Export Complete", f"Histogram PNG exported:\n{path}")
            else:
                QMessageBox.warning(self, "Export Failed", "Could not save PNG image.")

    def _export_txt(self):
        if self._hist_data is None:
            QMessageBox.information(self, "No Data", "No histogram calculated to export.")
            return
        path, _ = QFileDialog.getSaveFileName(
            self, "Export Forensic Histogram Report", "histogram_report.txt", "Text Files (*.txt)"
        )
        if path:
            if export_histogram_txt(self._hist_data, path):
                QMessageBox.information(self, "Export Complete", f"Report exported successfully:\n{path}")
            else:
                QMessageBox.warning(self, "Export Failed", "Could not write report file.")
