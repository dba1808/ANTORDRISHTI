"""
Antordrishti — Copy-Move Forgery Detection Workspace (SIFT)
Dedicated forensic examination page implementing classical SIFT keypoint extraction,
descriptor matching, RANSAC geometric verification, DBSCAN clustering, and
approximate candidate region localization for both Image and PDF-page/embedded-image targets.
"""

from __future__ import annotations

import json
import logging
import os
import tempfile
from typing import Any, Dict, List, Optional, Tuple, cast

import cv2
import numpy as np
from PyQt5.QtCore import Qt, QThread, pyqtSignal, QSize, QTimer
from PyQt5.QtGui import QColor, QCursor, QFont, QImage, QPixmap
from PyQt5.QtWidgets import (
    QComboBox, QDoubleSpinBox, QFileDialog, QFrame, QGridLayout,
    QHBoxLayout, QHeaderView, QLabel, QListWidget, QListWidgetItem,
    QMessageBox, QProgressBar, QPushButton, QScrollArea, QSizePolicy,
    QSpinBox, QSplitter, QTabWidget, QTableWidget, QTableWidgetItem,
    QTextEdit, QVBoxLayout, QWidget,
)

from app.resources import Icons, get_icon
from app.theme import Bg, Border, Brand, Colors, Spacing, Text
from core.forensics.copy_move_sift import (
    ALGORITHM_VERSION,
    SiftCopyMoveConfig,
    SiftCopyMoveResult,
    check_sift_availability,
    run_sift_copy_move_detection,
)
from services.db_service import get_db
from services.document_service import render_pdf_page_bgr
from ui.pages.metadata import extract_embedded_images_from_pdf
from ui.viewer.document_viewer import SingleGraphicsView
from ui.widgets.common import ActionButton, CollapsibleSection, SectionLabel
from ui.widgets.forensic_widgets import TransitionHelper

logger = logging.getLogger("antordrishti.copy_move_ui")


def _bgr_to_qimage(bgr: Optional[np.ndarray]) -> Optional[QImage]:
    """Convert a BGR uint8 NumPy array safely into an owned QImage."""
    if bgr is None or bgr.size == 0:
        return None
    if bgr.ndim == 2:
        rgb = cv2.cvtColor(bgr, cv2.COLOR_GRAY2RGB)
    else:
        rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
    h, w, ch = rgb.shape
    bytes_per_line = ch * w
    raw_bytes = np.ascontiguousarray(rgb).tobytes()
    return QImage(
        raw_bytes,
        w,
        h,
        bytes_per_line,
        cast(QImage.Format, QImage.Format.Format_RGB888),
    ).copy()


def _qimage_to_bgr(qimg: Optional[QImage]) -> Optional[np.ndarray]:
    if qimg is None or qimg.isNull():
        return None
    conv = qimg.convertToFormat(cast(QImage.Format, QImage.Format.Format_RGB888))
    w, h = conv.width(), conv.height()
    bpl = conv.bytesPerLine()
    ptr = conv.bits()
    if ptr is None:
        return None
    raw = ptr.asstring(h * bpl)
    arr = np.frombuffer(raw, dtype=np.uint8).reshape((h, bpl))[:, : w * 3]
    arr = arr.reshape((h, w, 3)).copy()
    return cv2.cvtColor(arr, cv2.COLOR_RGB2BGR)


def _resolve_artifact_dir(case_id: str) -> str:
    """Resolve writable directory outside SQLite for storing copy-move localization images."""
    safe_case = "".join(c if c.isalnum() or c in "-_" else "_" for c in (case_id or "UNASSIGNED"))
    home_dir = os.path.join(os.path.expanduser("~"), ".antordrishti", "artifacts", "copy_move", safe_case)
    try:
        os.makedirs(home_dir, exist_ok=True)
        probe = os.path.join(home_dir, ".write_probe")
        with open(probe, "w") as f:
            f.write("")
        os.remove(probe)
        return home_dir
    except Exception:
        fb = os.path.join(tempfile.gettempdir(), "antordrishti", "artifacts", "copy_move", safe_case)
        os.makedirs(fb, exist_ok=True)
        return fb


class SiftCopyMoveWorker(QThread):
    """Non-blocking worker thread running SIFT Copy-Move detection with cancellation & request guards."""

    progress_signal = pyqtSignal(int, str, int)   # request_id, stage_msg, pct
    finished_signal = pyqtSignal(int, object)     # request_id, SiftCopyMoveResult

    def __init__(
        self,
        *,
        request_id: int,
        generation: int,
        file_path: str = "",
        bgr_image: Optional[np.ndarray] = None,
        config: Optional[SiftCopyMoveConfig] = None,
        case_id: str = "",
        evidence_id: str = "",
        evidence_sha256: str = "",
        evidence_type: str = "Image",
        page_number: int = 0,
        extracted_image_id: str = "",
    ):
        super().__init__()
        self.request_id = request_id
        self.generation = generation
        self.file_path = file_path
        self.bgr_image = bgr_image.copy() if bgr_image is not None else None
        self.config = config or SiftCopyMoveConfig()
        self.case_id = case_id
        self.evidence_id = evidence_id
        self.evidence_sha256 = evidence_sha256
        self.evidence_type = evidence_type
        self.page_number = page_number
        self.extracted_image_id = extracted_image_id
        self._cancelled = False

    def cancel(self) -> None:
        self._cancelled = True

    def is_cancelled(self) -> bool:
        return self._cancelled

    def run(self) -> None:
        def _on_progress(msg: str, pct: Optional[int]) -> None:
            if not self._cancelled:
                try:
                    self.progress_signal.emit(self.request_id, msg, int(pct or 0))
                except RuntimeError:
                    pass

        try:
            res = run_sift_copy_move_detection(
                file_path=self.file_path,
                bgr_image=self.bgr_image,
                config=self.config,
                case_id=self.case_id,
                evidence_id=self.evidence_id,
                evidence_sha256=self.evidence_sha256,
                evidence_type=self.evidence_type,
                page_number=self.page_number,
                extracted_image_id=self.extracted_image_id,
                progress_cb=_on_progress,
                cancel_check=self.is_cancelled,
            )
        except Exception as exc:
            logger.error(f"SIFT Copy-Move worker error: {exc}", exc_info=True)
            res = SiftCopyMoveResult(
                case_id=self.case_id,
                evidence_id=self.evidence_id,
                evidence_sha256=self.evidence_sha256,
                evidence_type=self.evidence_type,
                file_path=self.file_path,
                page_number=self.page_number,
                extracted_image_id=self.extracted_image_id,
                status="Analysis failed",
                error_message=str(exc),
                summary_text=f"Analysis failed: {exc}",
            )

        res.request_id = self.request_id
        res.generation = self.generation
        try:
            self.finished_signal.emit(self.request_id, res)
        except RuntimeError:
            pass


class CopyMoveSiftPage(QWidget):
    """Copy-Move Forgery Detection (SIFT) workspace supporting Image & PDF-page/image targets."""

    analysis_completed = pyqtSignal(object)  # Emits SiftCopyMoveResult

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setAttribute(cast(Qt.WidgetAttribute, Qt.WidgetAttribute.WA_StyledBackground), True)
        self.setStyleSheet(f"background-color: {Bg.SECONDARY};")

        self._current_context = None
        self._current_doc = None
        self._is_pdf_doc = False
        self._pdf_embedded_objects: List[Dict[str, Any]] = []
        self._active_target_bgr: Optional[np.ndarray] = None
        self._active_page_num: int = 0
        self._active_extracted_id: str = ""
        self._last_result: Optional[SiftCopyMoveResult] = None
        self._last_saved_run_id: str = ""

        # Worker lifecycle & stale-request protection
        self._request_id: int = 0
        self._active_worker: Optional[SiftCopyMoveWorker] = None
        self._retired_workers: List[SiftCopyMoveWorker] = []

        self._build_ui()
        self._check_sift_status_banner()

    # ── UI Construction ────────────────────────────────────────

    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # ── A. Header Bar ──
        header = QFrame()
        header.setFixedHeight(62)
        header.setStyleSheet(f"""
            QFrame {{
                background-color: {Bg.WHITE};
                border-bottom: 1px solid {Border.DEFAULT};
            }}
        """)
        h_lay = QHBoxLayout(header)
        h_lay.setContentsMargins(14, 8, 14, 8)
        h_lay.setSpacing(8)

        title_col = QVBoxLayout()
        title_col.setSpacing(1)
        t_lbl = QLabel("COPY-MOVE FORGERY DETECTION")
        t_lbl.setStyleSheet(f"font-size: 12.5px; font-weight: 700; color: {Text.PRIMARY}; border: none;")
        s_lbl = QLabel("SIFT Keypoint Analysis and Geometric Verification")
        s_lbl.setStyleSheet(f"font-size: 11px; color: {Text.MUTED}; border: none;")
        title_col.addWidget(t_lbl)
        title_col.addWidget(s_lbl)
        h_lay.addLayout(title_col, 1)

        badge_box = QHBoxLayout()
        badge_box.setSpacing(6)

        self._badge_tech = QLabel("SIFT · AVAILABLE")
        self._badge_tech.setStyleSheet(
            "background-color: #E8F5F4; color: #1B7E74; border: 1px solid #B8E2DE; "
            "border-radius: 4px; font-size: 10px; font-weight: 700; padding: 3px 8px;"
        )
        badge_box.addWidget(self._badge_tech)

        self._badge_evidence = QLabel("Evidence: None")
        self._badge_evidence.setMaximumWidth(150)
        self._badge_evidence.setVisible(False)  # shown cleanly inside right control card to save horizontal header space
        self._badge_evidence.setStyleSheet(
            "background-color: #F8FAFC; color: #17212D; border: 1px solid #DCE3E8; "
            "border-radius: 4px; font-size: 11px; font-weight: 600; padding: 3px 8px;"
        )

        self._badge_status = QLabel("IDLE")
        self._badge_status.setStyleSheet(
            "background-color: #F8FAFC; color: #71808E; border: 1px solid #DCE3E8; "
            "border-radius: 4px; font-size: 10px; font-weight: 700; padding: 3px 8px;"
        )
        badge_box.addWidget(self._badge_status)
        h_lay.addLayout(badge_box)

        outer.addWidget(header)

        # ── B. PDF Target Selector Strip (hidden for image evidence) ──
        self._pdf_target_bar = QFrame()
        self._pdf_target_bar.setFixedHeight(42)
        self._pdf_target_bar.setStyleSheet(
            "background-color: #F8FAFC; border-bottom: 1px solid #DCE3E8;"
        )
        pb_lay = QHBoxLayout(self._pdf_target_bar)
        pb_lay.setContentsMargins(14, 5, 14, 5)
        pb_lay.setSpacing(8)

        pb_lbl = QLabel("PDF Target:")
        pb_lbl.setStyleSheet("font-size: 11px; font-weight: 700; color: #4A5568;")
        pb_lay.addWidget(pb_lbl)

        self._combo_pdf_target = QComboBox()
        self._combo_pdf_target.setMinimumWidth(120)
        self._combo_pdf_target.setFixedHeight(26)
        self._combo_pdf_target.currentIndexChanged.connect(self._on_pdf_target_changed)
        pb_lay.addWidget(self._combo_pdf_target, 1)

        pb_dpi_lbl = QLabel("DPI:")
        pb_dpi_lbl.setStyleSheet("font-size: 11px; color: #4A5568;")
        pb_lay.addWidget(pb_dpi_lbl)

        self._combo_pdf_dpi = QComboBox()
        self._combo_pdf_dpi.addItems(["150", "200", "300"])
        self._combo_pdf_dpi.setCurrentText("200")
        self._combo_pdf_dpi.setFixedWidth(58)
        self._combo_pdf_dpi.setFixedHeight(26)
        self._combo_pdf_dpi.currentIndexChanged.connect(self._on_pdf_target_changed)
        pb_lay.addWidget(self._combo_pdf_dpi)

        self._lbl_pdf_note = QLabel("")
        self._lbl_pdf_note.setVisible(False)

        self._pdf_target_bar.setVisible(False)
        outer.addWidget(self._pdf_target_bar)

        # ── Main Body Splitter (Left Visualization Tabs | Right Forensic Controls & Results) ──
        splitter = QSplitter(cast(Qt.Orientation, Qt.Orientation.Horizontal))
        splitter.setHandleWidth(5)
        splitter.setChildrenCollapsible(False)
        splitter.setStyleSheet("""
            QSplitter::handle:horizontal {
                background-color: #E8EEF3;
                border-left: 1px solid #DCE3E8;
                border-right: 1px solid #DCE3E8;
            }
            QSplitter::handle:horizontal:hover { background-color: #229D91; }
        """)

        # ── Left: Visualization Canvas + Controls ──
        left_panel = QWidget()
        left_panel.setMinimumWidth(180)
        left_panel.setStyleSheet(f"background-color: {Bg.WHITE};")
        l_lay = QVBoxLayout(left_panel)
        l_lay.setContentsMargins(10, 10, 10, 10)
        l_lay.setSpacing(8)

        # Viewer Zoom / Fit Toolbar
        v_bar = QHBoxLayout()
        v_bar.setSpacing(5)
        self._btn_zoom_in = self._make_tool_btn("Zoom +", "mdi.magnify-plus-outline", self._on_zoom_in)
        self._btn_zoom_out = self._make_tool_btn("Zoom −", "mdi.magnify-minus-outline", self._on_zoom_out)
        self._btn_fit = self._make_tool_btn("Fit", "mdi.fit-to-screen-outline", self._on_zoom_fit)
        self._btn_reset_view = self._make_tool_btn("Reset", "mdi.restore", self._on_reset_view)
        for b in (self._btn_zoom_in, self._btn_zoom_out, self._btn_fit, self._btn_reset_view):
            v_bar.addWidget(b)
        v_bar.addStretch()

        self._lbl_view_dims = QLabel("No image selected")
        self._lbl_view_dims.setStyleSheet("font-size: 11px; color: #71808E;")
        v_bar.addWidget(self._lbl_view_dims)
        l_lay.addLayout(v_bar)

        # 5 Visualization Tabs
        self._vis_tabs = QTabWidget()
        self._vis_tabs.setIconSize(QSize(13, 13))
        self._vis_tabs.setElideMode(cast(Qt.TextElideMode, Qt.TextElideMode.ElideRight))
        self._vis_tabs.setUsesScrollButtons(True)
        self._vis_tabs.currentChanged.connect(self._on_vis_tab_changed)
        self._vis_tabs.setStyleSheet("""
            QTabWidget::pane {
                border: 1px solid #DCE3E8;
                border-radius: 6px;
                background-color: #FFFFFF;
            }
            QTabBar::tab {
                background-color: #F8FAFC;
                border: 1px solid #DCE3E8;
                padding: 5px 10px;
                margin: 2px 3px 2px 0px;
                border-radius: 5px;
                font-size: 11px;
                font-weight: 600;
                color: #71808E;
            }
            QTabBar::tab:selected {
                background-color: #FFFFFF;
                color: #17212D;
                border: 1px solid #B8E2DE;
                border-bottom: 2.5px solid #229D91;
            }
            QTabBar::tab:hover:!selected {
                background-color: #E8F5F4;
                color: #17212D;
            }
        """)

        self._views: Dict[str, SingleGraphicsView] = {}
        tab_specs = [
            ("original", "Original", "Original Image", Icons.IMAGE_FORENSICS),
            ("keypoints", "Keypoints", "Keypoint Visualization", "mdi.crosshairs-gps"),
            ("matches", "Matching", "Feature Matching", "mdi.vector-polyline"),
            ("verified", "Verified", "Verified Matches", "mdi.check-decagram-outline"),
            ("localization", "Localization", "Candidate Localization", "mdi.selection-search"),
        ]
        for key, label, tip, icon_id in tab_specs:
            view = SingleGraphicsView()
            self._views[key] = view
            t_idx = self._vis_tabs.addTab(view, get_icon(icon_id, "#229D91"), label)
            self._vis_tabs.setTabToolTip(t_idx, tip)

        l_lay.addWidget(self._vis_tabs, 1)
        splitter.addWidget(left_panel)

        # ── Right: Controls, Parameters, Results & Summary ──
        right_scroll = QScrollArea()
        right_scroll.setWidgetResizable(True)
        right_scroll.setFrameShape(cast(QFrame.Shape, QFrame.Shape.NoFrame))
        right_scroll.setHorizontalScrollBarPolicy(
            cast(Qt.ScrollBarPolicy, Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        )
        right_scroll.setMinimumWidth(210)
        right_scroll.setMaximumWidth(440)
        right_scroll.setStyleSheet(f"QScrollArea {{ background-color: {Bg.WHITE}; border: none; }}")

        right_panel = QWidget()
        right_panel.setStyleSheet(f"background-color: {Bg.WHITE};")
        r_lay = QVBoxLayout(right_panel)
        r_lay.setContentsMargins(14, 12, 14, 14)
        r_lay.setSpacing(10)

        # Action Controls Card
        r_lay.addWidget(SectionLabel("Analysis Controls"))
        ctrl_grid = QGridLayout()
        ctrl_grid.setSpacing(6)

        self._btn_start = ActionButton("Start Analysis", primary=True)
        self._btn_start.setIcon(get_icon("mdi.play-circle-outline", "#FFFFFF", 16))
        self._btn_start.setToolTip("Run SIFT-based copy-move detection on the active evidence target")
        self._btn_start.clicked.connect(self.start_analysis)

        self._btn_cancel = ActionButton("Cancel", danger=True)
        self._btn_cancel.setToolTip("Cancel the active SIFT copy-move analysis")
        self._btn_cancel.setEnabled(False)
        self._btn_cancel.clicked.connect(self.cancel_analysis)

        self._btn_reset = ActionButton("Reset View")
        self._btn_reset.setToolTip("Reset all visualization tabs to fit view")
        self._btn_reset.clicked.connect(self._on_reset_view)

        self._btn_export = ActionButton("Export")
        self._btn_export.setToolTip("Export SIFT visualizations and JSON forensic summary")
        self._btn_export.setEnabled(False)
        self._btn_export.clicked.connect(self._on_export_results)

        ctrl_grid.addWidget(self._btn_start, 0, 0)
        ctrl_grid.addWidget(self._btn_cancel, 0, 1)
        ctrl_grid.addWidget(self._btn_reset, 1, 0)
        ctrl_grid.addWidget(self._btn_export, 1, 1)
        r_lay.addLayout(ctrl_grid)

        # Live Progress
        self._progress_bar = QProgressBar()
        self._progress_bar.setRange(0, 100)
        self._progress_bar.setValue(0)
        self._progress_bar.setTextVisible(False)
        self._progress_bar.setFixedHeight(6)
        self._progress_bar.setStyleSheet("""
            QProgressBar { background-color: #E8EEF3; border: none; border-radius: 3px; }
            QProgressBar::chunk { background-color: #229D91; border-radius: 3px; }
        """)
        self._progress_bar.setVisible(False)
        r_lay.addWidget(self._progress_bar)

        self._lbl_progress = QLabel("Load an image or PDF page to begin SIFT Copy-Move analysis.")
        self._lbl_progress.setWordWrap(True)
        self._lbl_progress.setStyleSheet("font-size: 11px; color: #64748B;")
        r_lay.addWidget(self._lbl_progress)

        # Parameters Section (Collapsible)
        param_sec = CollapsibleSection("SIFT Parameters")
        param_sec.set_expanded(False)
        param_body = QWidget()
        p_form = QGridLayout(param_body)
        p_form.setContentsMargins(4, 4, 4, 4)
        p_form.setSpacing(6)

        self._sp_features = QSpinBox()
        self._sp_features.setRange(0, 15000)
        self._sp_features.setSingleStep(500)
        self._sp_features.setValue(0)
        self._sp_features.setSpecialValueText("Unlimited (0)")
        self._sp_features.setToolTip("Maximum keypoints retained per image (0 keeps all extrema).")

        self._sp_contrast = QDoubleSpinBox()
        self._sp_contrast.setRange(0.005, 0.20)
        self._sp_contrast.setSingleStep(0.005)
        self._sp_contrast.setDecimals(3)
        self._sp_contrast.setValue(0.040)
        self._sp_contrast.setToolTip("SIFT contrast threshold: lower yields more keypoints on faint textures.")

        self._sp_edge = QDoubleSpinBox()
        self._sp_edge.setRange(3.0, 30.0)
        self._sp_edge.setSingleStep(1.0)
        self._sp_edge.setDecimals(1)
        self._sp_edge.setValue(10.0)
        self._sp_edge.setToolTip("SIFT edge threshold: filters unstable keypoint responses along sharp edges.")

        self._sp_sigma = QDoubleSpinBox()
        self._sp_sigma.setRange(0.8, 3.0)
        self._sp_sigma.setSingleStep(0.1)
        self._sp_sigma.setDecimals(1)
        self._sp_sigma.setValue(1.6)
        self._sp_sigma.setToolTip("Gaussian smoothing sigma applied to octave 0.")

        self._sp_ratio = QDoubleSpinBox()
        self._sp_ratio.setRange(0.45, 0.90)
        self._sp_ratio.setSingleStep(0.02)
        self._sp_ratio.setDecimals(2)
        self._sp_ratio.setValue(0.68)
        self._sp_ratio.setToolTip("Lowe's 2NN descriptor ratio threshold across spatially separated candidates.")

        self._sp_min_dist = QSpinBox()
        self._sp_min_dist.setRange(8, 300)
        self._sp_min_dist.setValue(24)
        self._sp_min_dist.setSuffix(" px")
        self._sp_min_dist.setToolTip("Minimum Euclidean distance between matched points to reject self-matches.")

        self._sp_reproj = QDoubleSpinBox()
        self._sp_reproj.setRange(1.0, 15.0)
        self._sp_reproj.setSingleStep(0.5)
        self._sp_reproj.setDecimals(1)
        self._sp_reproj.setValue(4.5)
        self._sp_reproj.setSuffix(" px")
        self._sp_reproj.setToolTip("RANSAC maximum reprojection error threshold for affine verification.")

        self._sp_min_inliers = QSpinBox()
        self._sp_min_inliers.setRange(4, 50)
        self._sp_min_inliers.setValue(6)
        self._sp_min_inliers.setToolTip("Minimum geometrically consistent inliers required per candidate region.")

        self._sp_eps = QSpinBox()
        self._sp_eps.setRange(15, 200)
        self._sp_eps.setValue(52)
        self._sp_eps.setSuffix(" px")
        self._sp_eps.setToolTip("DBSCAN clustering radius separating distinct duplicated regions.")

        param_rows = [
            ("Max Features:", self._sp_features),
            ("Contrast Thresh:", self._sp_contrast),
            ("Edge Thresh:", self._sp_edge),
            ("Gaussian Sigma:", self._sp_sigma),
            ("Lowe Ratio:", self._sp_ratio),
            ("Min Separation:", self._sp_min_dist),
            ("RANSAC Error:", self._sp_reproj),
            ("Min Inliers:", self._sp_min_inliers),
            ("DBSCAN Eps:", self._sp_eps),
        ]
        for idx_p, (lbl_txt, spin) in enumerate(param_rows):
            lbl = QLabel(lbl_txt)
            lbl.setStyleSheet("font-size: 11px; color: #4A5568;")
            p_form.addWidget(lbl, idx_p, 0)
            p_form.addWidget(spin, idx_p, 1)

        param_sec.add_widget(param_body)
        r_lay.addWidget(param_sec)

        # Analysis Results Table (Section 5D)
        r_lay.addWidget(SectionLabel("Analysis Results"))
        self._results_table = QTableWidget(7, 2)
        self._results_table.setHorizontalHeaderLabels(["Metric", "Measured Value"])
        self._results_table.verticalHeader().setVisible(False)
        hh = self._results_table.horizontalHeader()
        hh.setSectionResizeMode(0, cast(QHeaderView.ResizeMode, QHeaderView.ResizeMode.ResizeToContents))
        hh.setSectionResizeMode(1, cast(QHeaderView.ResizeMode, QHeaderView.ResizeMode.Stretch))
        self._results_table.setEditTriggers(
            cast(QTableWidget.EditTriggers, QTableWidget.EditTrigger.NoEditTriggers)
        )
        self._results_table.setAlternatingRowColors(True)
        self._results_table.setFixedHeight(216)
        self._results_table.setStyleSheet("""
            QTableWidget {
                background-color: #FFFFFF;
                border: 1px solid #DCE3E8;
                border-radius: 5px;
                font-size: 11.5px;
            }
            QTableWidget::item { padding: 4px 8px; }
        """)
        self._metric_names = [
            "Extracted keypoints",
            "Initial descriptor matches",
            "Matches after ratio filtering",
            "Geometrically verified matches",
            "Candidate regions",
            "Estimated transformation",
            "Processing time",
        ]
        for r_idx, m_name in enumerate(self._metric_names):
            k_item = QTableWidgetItem(m_name)
            k_item.setFont(QFont("Segoe UI", 9, cast(int, QFont.Weight.DemiBold)))
            v_item = QTableWidgetItem("—")
            self._results_table.setItem(r_idx, 0, k_item)
            self._results_table.setItem(r_idx, 1, v_item)
        r_lay.addWidget(self._results_table)

        # Examination Summary & Limitations (Section 5F)
        r_lay.addWidget(SectionLabel("Examination Summary"))
        self._summary_box = QTextEdit()
        self._summary_box.setReadOnly(True)
        self._summary_box.setMinimumHeight(115)
        self._summary_box.setMaximumHeight(170)
        self._summary_box.setStyleSheet("""
            QTextEdit {
                background-color: #F8FAFC;
                border: 1px solid #DCE3E8;
                border-radius: 5px;
                padding: 8px;
                font-size: 11.5px;
                color: #17212D;
            }
        """)
        self._summary_box.setPlainText("No SIFT Copy-Move analysis executed yet for the current evidence.")
        r_lay.addWidget(self._summary_box)

        # Persisted History for Current Evidence
        r_lay.addWidget(SectionLabel("Evidence Analysis History"))
        self._history_list = QListWidget()
        self._history_list.setMaximumHeight(130)
        self._history_list.itemClicked.connect(self._on_history_item_clicked)
        self._history_list.setStyleSheet("""
            QListWidget {
                background-color: #FFFFFF;
                border: 1px solid #DCE3E8;
                border-radius: 5px;
                font-size: 11px;
            }
            QListWidget::item { padding: 5px 8px; }
        """)
        r_lay.addWidget(self._history_list)

        r_lay.addStretch()
        right_scroll.setWidget(right_panel)
        splitter.addWidget(right_scroll)

        splitter.setStretchFactor(0, 7)
        splitter.setStretchFactor(1, 3)
        splitter.setSizes([560, 310])
        outer.addWidget(splitter, 1)

    def _make_tool_btn(self, text: str, icon_name: str, slot) -> QPushButton:
        btn = QPushButton(text)
        btn.setIcon(get_icon(icon_name, "#17212D", 14))
        btn.setIconSize(QSize(14, 14))
        btn.setFixedHeight(28)
        btn.setCursor(QCursor(cast(Qt.CursorShape, Qt.CursorShape.PointingHandCursor)))
        btn.clicked.connect(slot)
        btn.setStyleSheet("""
            QPushButton {
                background-color: #FFFFFF;
                border: 1px solid #DCE3E8;
                border-radius: 4px;
                padding: 0px 10px;
                font-size: 11px;
                font-weight: 600;
                color: #17212D;
            }
            QPushButton:hover { background-color: #E8F5F4; border-color: #229D91; color: #1B7E74; }
        """)
        return btn

    def _check_sift_status_banner(self) -> None:
        ok, msg = check_sift_availability()
        if ok:
            self._badge_tech.setText("SIFT · AVAILABLE")
            self._badge_tech.setToolTip(msg)
        else:
            self._badge_tech.setText("SIFT UNAVAILABLE")
            self._badge_tech.setStyleSheet(
                "background-color: #FEF2F2; color: #991B1B; border: 1px solid #FECACA; "
                "border-radius: 4px; font-size: 10px; font-weight: 700; padding: 3px 8px;"
            )
            self._badge_tech.setToolTip(msg)
            self._btn_start.setEnabled(False)
            self._lbl_progress.setText(msg)

    # ── Context & PDF Target Management ────────────────────────

    def set_current_context(self, context) -> None:
        """Bind workspace to current Case/Evidence/Document without mixing Image & PDF records."""
        # Cancel any running worker for older evidence
        self._cancel_active_worker()
        self._request_id += 1
        self._current_context = context
        self._last_result = None
        self._last_saved_run_id = ""
        self._btn_export.setEnabled(False)

        doc = context.document if context else None
        self._current_doc = doc
        self._active_target_bgr = None
        self._active_page_num = 0
        self._active_extracted_id = ""
        self._pdf_embedded_objects = []

        if not doc or not getattr(doc, "file_path", ""):
            self._is_pdf_doc = False
            self._pdf_target_bar.setVisible(False)
            self._badge_evidence.setText("Evidence: None loaded")
            self._set_status_badge("IDLE", "#71808E", "#F8FAFC", "#DCE3E8")
            self._clear_visualizations()
            self._reset_results_table()
            self._summary_box.setPlainText("No evidence loaded. Open an image or PDF page to examine.")
            self._history_list.clear()
            return

        ftype = (getattr(doc, "file_type", "") or "").upper()
        fpath = getattr(doc, "file_path", "") or ""
        self._is_pdf_doc = (ftype == "PDF" or fpath.lower().endswith(".pdf"))

        if self._is_pdf_doc:
            self._badge_evidence.setText(f"PDF: {doc.file_name}")
            self._badge_evidence.setToolTip(doc.file_name)
            self._populate_pdf_targets(doc)
        else:
            self._pdf_target_bar.setVisible(False)
            self._badge_evidence.setText(f"Image: {doc.file_name}")
            self._badge_evidence.setToolTip(doc.file_name)
            self._load_image_preview(fpath)

        self._set_status_badge("READY", "#1B7E74", "#E8F5F4", "#B8E2DE")
        self._progress_bar.setVisible(False)
        self._lbl_progress.setText("Ready. Click Start Analysis to run SIFT Copy-Move detection.")
        self._summary_box.setPlainText("Ready for SIFT Copy-Move analysis on current evidence.")
        self._reset_results_table()
        self._refresh_evidence_history()

    def _load_image_preview(self, file_path: str) -> None:
        self._clear_visualizations()
        if not os.path.isfile(file_path):
            self._lbl_view_dims.setText("File missing")
            return
        qimg = QImage(file_path)
        if qimg.isNull():
            from core.forensics.copy_move_sift import _decode_image_immutable
            bgr, err = _decode_image_immutable(file_path)
            if bgr is not None:
                qimg = _bgr_to_qimage(bgr) or QImage()
            else:
                self._lbl_view_dims.setText(err or "Decode error")
                return
        self._views["original"].set_image(qimg)
        self._vis_tabs.setCurrentIndex(0)
        self._lbl_view_dims.setText(f"{qimg.width()} × {qimg.height()} px (Original)")

    def _populate_pdf_targets(self, doc) -> None:
        """Populate PDF pages & embedded images selector so PDF is never treated blindly as an image."""
        self._pdf_target_bar.setVisible(True)
        self._combo_pdf_target.blockSignals(True)
        self._combo_pdf_target.clear()

        page_cnt = max(1, int(getattr(doc, "page_count", 1) or 1))
        for p in range(page_cnt):
            self._combo_pdf_target.addItem(f"Rendered PDF Page {p + 1} / {page_cnt}", ("page", p))

        self._pdf_embedded_objects = extract_embedded_images_from_pdf(doc.file_path)
        for obj in self._pdf_embedded_objects:
            lbl = f"Embedded {obj['id']} (P.{obj['page']}, {obj['width']}×{obj['height']} {obj['ext']})"
            self._combo_pdf_target.addItem(lbl, ("embedded", obj["id"]))

        self._combo_pdf_target.setCurrentIndex(0)
        self._combo_pdf_target.blockSignals(False)
        self._on_pdf_target_changed()

    def _on_pdf_target_changed(self) -> None:
        if not self._is_pdf_doc or not self._current_doc:
            return
        data = self._combo_pdf_target.currentData()
        if not data:
            return
        kind, val = data
        self._clear_visualizations()
        self._reset_results_table()
        self._last_result = None
        self._btn_export.setEnabled(False)
        self._progress_bar.setVisible(False)
        self._lbl_progress.setText("PDF target selected. Click Start Analysis to inspect for copy-move forgery.")

        if kind == "page":
            page_idx = int(val)
            self._active_page_num = page_idx + 1
            self._active_extracted_id = ""
            dpi = int(self._combo_pdf_dpi.currentText() or 200)
            bgr = render_pdf_page_bgr(self._current_doc.file_path, page_num=page_idx, dpi=dpi)
            self._active_target_bgr = bgr
            if bgr is not None:
                qimg = _bgr_to_qimage(bgr)
                if qimg:
                    self._views["original"].set_image(qimg)
                    self._vis_tabs.setCurrentIndex(0)
                    self._lbl_view_dims.setText(f"PDF Page {page_idx + 1} @ {dpi} DPI ({qimg.width()}×{qimg.height()})")
                    self._lbl_pdf_note.setText(f"Target: PDF Page {page_idx + 1} ({dpi} DPI rendered raster)")
            else:
                self._lbl_view_dims.setText("Failed to render PDF page")
        elif kind == "embedded":
            obj = next((o for o in self._pdf_embedded_objects if o["id"] == val), None)
            if obj is not None:
                self._active_page_num = int(obj["page"])
                self._active_extracted_id = str(obj["id"])
                qimg = obj["qimage"]
                self._active_target_bgr = _qimage_to_bgr(qimg)
                self._views["original"].set_image(qimg)
                self._vis_tabs.setCurrentIndex(0)
                self._lbl_view_dims.setText(f"Embedded {obj['id']} ({obj['width']}×{obj['height']})")
                self._lbl_pdf_note.setText(f"Target: Extracted PDF Image {obj['id']} from Page {obj['page']}")

        self._refresh_evidence_history()

    # ── Analysis Execution & Cancellation ──────────────────────

    def _current_config(self) -> SiftCopyMoveConfig:
        return SiftCopyMoveConfig(
            n_features=self._sp_features.value(),
            contrast_threshold=self._sp_contrast.value(),
            edge_threshold=self._sp_edge.value(),
            sigma=self._sp_sigma.value(),
            lowe_ratio=self._sp_ratio.value(),
            min_spatial_distance_px=float(self._sp_min_dist.value()),
            ransac_reproj_thresh=self._sp_reproj.value(),
            min_inliers=self._sp_min_inliers.value(),
            dbscan_eps_px=float(self._sp_eps.value()),
        )

    def start_analysis(self) -> None:
        if not self._current_doc or not getattr(self._current_doc, "file_path", ""):
            QMessageBox.information(self, "No Evidence Loaded", "Please open an image or PDF document first.")
            return

        ok, msg = check_sift_availability()
        if not ok:
            QMessageBox.critical(self, "SIFT Unavailable", msg)
            return

        if self._is_pdf_doc and self._active_target_bgr is None:
            QMessageBox.warning(self, "PDF Target Unavailable", "Could not render or extract the selected PDF target.")
            return

        self._cancel_active_worker()
        self._request_id += 1
        req_id = self._request_id

        try:
            from services.app_state import get_app_state
            gen = get_app_state().generation
        except Exception:
            gen = 0

        case_id = self._current_context.case.case_id if (self._current_context and self._current_context.case) else ""
        ev_id = self._current_context.evidence.evidence_id if (self._current_context and self._current_context.evidence) else ""
        sha256 = getattr(self._current_doc, "sha256", "") or ""

        if self._is_pdf_doc:
            ev_type = f"PDF Embedded Image ({self._active_extracted_id})" if self._active_extracted_id else f"PDF Page {self._active_page_num}"
        else:
            ev_type = (getattr(self._current_doc, "file_type", "") or "Image").upper()

        self._btn_start.setEnabled(False)
        self._btn_cancel.setEnabled(True)
        self._btn_export.setEnabled(False)
        self._progress_bar.setVisible(True)
        self._progress_bar.setValue(4)
        self._lbl_progress.setText("Initializing SIFT Copy-Move pipeline...")
        self._set_status_badge("ANALYZING...", "#92400E", "#FFFBEB", "#FDE68A")

        worker = SiftCopyMoveWorker(
            request_id=req_id,
            generation=gen,
            file_path="" if self._is_pdf_doc else self._current_doc.file_path,
            bgr_image=self._active_target_bgr if self._is_pdf_doc else None,
            config=self._current_config(),
            case_id=case_id,
            evidence_id=ev_id,
            evidence_sha256=sha256,
            evidence_type=ev_type,
            page_number=self._active_page_num if self._is_pdf_doc else 0,
            extracted_image_id=self._active_extracted_id if self._is_pdf_doc else "",
        )
        # Preserve true source path for PDF metadata logging
        worker.file_path = self._current_doc.file_path if self._is_pdf_doc else worker.file_path
        if self._is_pdf_doc:
            # Ensure PDF path isn't decoded as raw image by passing bgr_image
            pass
        worker.progress_signal.connect(self._on_worker_progress)
        worker.finished_signal.connect(self._on_worker_finished)
        self._active_worker = worker
        worker.start()

    def cancel_analysis(self) -> None:
        if self._active_worker and self._active_worker.isRunning():
            self._active_worker.cancel()
            self._lbl_progress.setText("Cancelling analysis...")
            self._btn_cancel.setEnabled(False)

    def _cancel_active_worker(self) -> None:
        if self._active_worker and self._active_worker.isRunning():
            self._active_worker.cancel()
            old_w = self._active_worker
            self._retired_workers.append(old_w)
            old_w.finished.connect(lambda w=old_w: self._cleanup_retired_worker(w))
            self._active_worker = None

    def _cleanup_retired_worker(self, w: SiftCopyMoveWorker) -> None:
        if w in self._retired_workers:
            self._retired_workers.remove(w)
        w.deleteLater()

    def shutdown_worker(self) -> None:
        """Cleanly cancel and await active worker threads during app shutdown."""
        if self._active_worker and self._active_worker.isRunning():
            self._active_worker.cancel()
            self._active_worker.wait(2500)
        for w in list(self._retired_workers):
            if w.isRunning():
                w.cancel()
                w.wait(1500)

    def _on_worker_progress(self, req_id: int, msg: str, pct: int) -> None:
        if req_id != self._request_id:
            return
        self._progress_bar.setValue(max(0, min(100, pct)))
        self._lbl_progress.setText(msg)

    def _on_worker_finished(self, req_id: int, result: SiftCopyMoveResult) -> None:
        if req_id != self._request_id:
            return

        self._btn_start.setEnabled(True)
        self._btn_cancel.setEnabled(False)
        self._progress_bar.setVisible(False)
        self._active_worker = None

        if result.cancelled:
            self._lbl_progress.setText("Analysis cancelled by examiner.")
            self._set_status_badge("CANCELLED", "#71808E", "#F8FAFC", "#DCE3E8")
            return

        self._last_result = result
        self._apply_result_to_ui(result)
        self._persist_result(result)
        self._refresh_evidence_history()
        self.analysis_completed.emit(result)

    # ── UI & DB Persistence Updates ────────────────────────────

    def _apply_result_to_ui(self, res: SiftCopyMoveResult) -> None:
        # Update visualization tabs
        vis_map = [
            ("original", res.original_bgr),
            ("keypoints", res.keypoints_bgr),
            ("matches", res.matches_bgr),
            ("verified", res.verified_bgr),
            ("localization", res.localization_bgr),
        ]
        for key, arr in vis_map:
            if arr is not None:
                qimg = _bgr_to_qimage(arr)
                if qimg is not None:
                    self._views[key].set_image(qimg)

        if res.has_indicators:
            self._vis_tabs.setCurrentIndex(4)  # Candidate Localization
            self._set_status_badge("INDICATORS FOUND", "#92400E", "#FFFBEB", "#FDE68A")
        elif "insufficient" in res.status.lower():
            self._vis_tabs.setCurrentIndex(1)  # Keypoints
            self._set_status_badge("INCONCLUSIVE", "#4A5568", "#F8FAFC", "#DCE3E8")
        elif "failed" in res.status.lower():
            self._set_status_badge("FAILED", "#991B1B", "#FEF2F2", "#FECACA")
        else:
            self._vis_tabs.setCurrentIndex(2)  # Matching
            self._set_status_badge("NO MATCHES", "#065F46", "#ECFDF5", "#A7F3D0")

        # Update results table
        values = [
            f"{res.keypoint_count:,}",
            f"{res.initial_match_count:,}",
            f"{res.filtered_match_count:,}",
            f"{res.verified_inlier_count:,}",
            f"{res.candidate_region_count}",
            res.transform_summary,
            f"{res.processing_time_sec:.3f} s",
        ]
        for r_idx, val in enumerate(values):
            item = self._results_table.item(r_idx, 1)
            if item is not None:
                item.setText(val)

        # Update Examination Summary & Limitations
        lines = [f"Result: {res.status}", "", res.summary_text]
        if res.observations:
            lines.append("")
            lines.append("Observations:")
            for obs in res.observations:
                lines.append(f"  • {obs}")
        if res.limitations:
            lines.append("")
            lines.append("Limitations:")
            for lim in res.limitations:
                lines.append(f"  • {lim}")
        if res.error_message:
            lines.append("")
            lines.append(f"Error: {res.error_message}")
        self._summary_box.setPlainText("\n".join(lines))

        self._lbl_progress.setText(
            f"Completed ({res.status}) in {res.processing_time_sec:.2f}s — {res.keypoint_count} keypoints."
        )
        self._btn_export.setEnabled(res.original_bgr is not None)

    def _persist_result(self, res: SiftCopyMoveResult) -> None:
        """Persist run record cleanly to SQLite + disk artifact (no duplicate runs, image/PDF isolated)."""
        if not res.case_id or not res.evidence_id:
            return
        if res.analysis_run_id == self._last_saved_run_id:
            return

        artifact_path = ""
        if res.localization_bgr is not None and res.has_indicators:
            try:
                art_dir = _resolve_artifact_dir(res.case_id)
                artifact_path = os.path.join(art_dir, f"{res.analysis_run_id}_localization.png")
                cv2.imwrite(artifact_path, res.localization_bgr)
            except Exception as exc:
                logger.warning(f"Could not save localization PNG artifact: {exc}")
                artifact_path = ""

        try:
            db = get_db()
            ok = db.save_copy_move_analysis({
                "analysis_run_id": res.analysis_run_id,
                "case_id": res.case_id,
                "evidence_id": res.evidence_id,
                "evidence_sha256": res.evidence_sha256,
                "evidence_type": res.evidence_type,
                "file_path": res.file_path,
                "page_number": res.page_number,
                "extracted_image_id": res.extracted_image_id,
                "technique": res.technique,
                "algorithm_version": res.algorithm_version,
                "config": res.config,
                "keypoint_count": res.keypoint_count,
                "initial_match_count": res.initial_match_count,
                "filtered_match_count": res.filtered_match_count,
                "verified_inlier_count": res.verified_inlier_count,
                "candidate_region_count": res.candidate_region_count,
                "transform_summary": res.transform_summary,
                "transform_params": res.transform_params,
                "localization_artifact_path": artifact_path,
                "processing_time_sec": res.processing_time_sec,
                "status": res.status,
                "summary_text": res.summary_text,
                "error_message": res.error_message,
                "analyzed_at": res.analyzed_at,
            })
            if ok:
                self._last_saved_run_id = res.analysis_run_id
                db.add_processing_history(
                    res.case_id,
                    res.evidence_id,
                    f"Copy-Move SIFT ({res.status})",
                    {
                        "run_id": res.analysis_run_id,
                        "page_number": res.page_number,
                        "verified_inliers": res.verified_inlier_count,
                        "candidate_regions": res.candidate_region_count,
                    },
                )
                db.add_case_event(
                    res.case_id,
                    res.evidence_id,
                    "Copy-Move Analysis (SIFT)",
                    f"{res.evidence_type}: {res.status} ({res.verified_inlier_count} verified inliers)",
                )
        except Exception as exc:
            logger.error(f"Failed to persist SIFT copy-move result: {exc}")

    def _refresh_evidence_history(self) -> None:
        self._history_list.clear()
        if not self._current_context or not self._current_context.case or not self._current_context.evidence:
            return
        try:
            db = get_db()
            page_filter = self._active_page_num if self._is_pdf_doc else 0
            runs = db.get_copy_move_analyses_for_evidence(
                self._current_context.evidence.evidence_id,
                case_id=self._current_context.case.case_id,
                page_number=page_filter,
                limit=20,
            )
            for r in runs:
                ts = (r.get("analyzed_at") or "")[:16].replace("T", " ")
                txt = (
                    f"[{ts}] {r.get('status', '')} — "
                    f"KP:{r.get('keypoint_count', 0)} | Inliers:{r.get('verified_inlier_count', 0)} | "
                    f"Regions:{r.get('candidate_region_count', 0)}"
                )
                item = QListWidgetItem(txt)
                item.setData(cast(int, Qt.ItemDataRole.UserRole), r)
                self._history_list.addItem(item)
            if not runs:
                self._history_list.addItem("No saved SIFT runs for this target yet.")
        except Exception:
            pass

    def _on_history_item_clicked(self, item: QListWidgetItem) -> None:
        rec = item.data(cast(int, Qt.ItemDataRole.UserRole))
        if not isinstance(rec, dict):
            return
        vals = [
            f"{rec.get('keypoint_count', 0):,}",
            f"{rec.get('initial_match_count', 0):,}",
            f"{rec.get('filtered_match_count', 0):,}",
            f"{rec.get('verified_inlier_count', 0):,}",
            f"{rec.get('candidate_region_count', 0)}",
            str(rec.get("transform_summary", "Unavailable")),
            f"{float(rec.get('processing_time_sec', 0.0)):.3f} s",
        ]
        for r_idx, v in enumerate(vals):
            cell = self._results_table.item(r_idx, 1)
            if cell is not None:
                cell.setText(v)
        self._summary_box.setPlainText(
            f"Saved Run: {rec.get('analysis_run_id')} ({rec.get('analyzed_at', '')[:19]})\n"
            f"Status: {rec.get('status')}\n\n{rec.get('summary_text', '')}"
        )
        art_p = rec.get("localization_artifact_path") or ""
        if art_p and os.path.isfile(art_p):
            qimg = QImage(art_p)
            if not qimg.isNull():
                self._views["localization"].set_image(qimg)
                self._vis_tabs.setCurrentIndex(4)

    # ── Export & View Controls ─────────────────────────────────

    def _on_export_results(self) -> None:
        if self._last_result is None:
            return
        out_dir = QFileDialog.getExistingDirectory(self, "Select Export Directory for SIFT Copy-Move Results")
        if not out_dir:
            return
        res = self._last_result
        prefix = f"{res.analysis_run_id}_{os.path.splitext(res.file_name or 'evidence')[0]}"
        saved = []
        for tag, arr in (
            ("original", res.original_bgr),
            ("keypoints", res.keypoints_bgr),
            ("matches", res.matches_bgr),
            ("verified", res.verified_bgr),
            ("localization", res.localization_bgr),
            ("mask", res.candidate_mask),
        ):
            if arr is not None:
                fp = os.path.join(out_dir, f"{prefix}_{tag}.png")
                cv2.imwrite(fp, arr)
                saved.append(fp)

        json_path = os.path.join(out_dir, f"{prefix}_report.json")
        payload = {
            "analysis_run_id": res.analysis_run_id,
            "case_id": res.case_id,
            "evidence_id": res.evidence_id,
            "evidence_sha256": res.evidence_sha256,
            "evidence_type": res.evidence_type,
            "page_number": res.page_number,
            "extracted_image_id": res.extracted_image_id,
            "technique": res.technique,
            "algorithm_version": res.algorithm_version,
            "config": res.config,
            "image_dimensions": [res.image_width, res.image_height, res.channels],
            "keypoint_count": res.keypoint_count,
            "initial_match_count": res.initial_match_count,
            "filtered_match_count": res.filtered_match_count,
            "verified_inlier_count": res.verified_inlier_count,
            "candidate_region_count": res.candidate_region_count,
            "transform_summary": res.transform_summary,
            "transform_params": res.transform_params,
            "status": res.status,
            "summary_text": res.summary_text,
            "observations": res.observations,
            "limitations": res.limitations,
            "processing_time_sec": round(res.processing_time_sec, 4),
            "analyzed_at": res.analyzed_at,
        }
        with open(json_path, "w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2, ensure_ascii=False)
        saved.append(json_path)

        QMessageBox.information(
            self, "Export Complete",
            f"Exported {len(saved)} SIFT Copy-Move artifact(s) to:\n{out_dir}",
        )

    def _active_view(self) -> Optional[SingleGraphicsView]:
        w = self._vis_tabs.currentWidget()
        return w if isinstance(w, SingleGraphicsView) else None

    def _on_zoom_in(self) -> None:
        v = self._active_view()
        if v:
            v.zoom_in()

    def _on_zoom_out(self) -> None:
        v = self._active_view()
        if v:
            v.zoom_out()

    def _on_zoom_fit(self) -> None:
        v = self._active_view()
        if v:
            v.fit_to_window()

    def _on_reset_view(self) -> None:
        for v in self._views.values():
            v.fit_to_window()

    def _on_vis_tab_changed(self, idx: int) -> None:
        w = self._vis_tabs.widget(idx)
        if w is not None:
            TransitionHelper.fade_rise(w)

    def _clear_visualizations(self) -> None:
        for v in self._views.values():
            v.clear()

    def _reset_results_table(self) -> None:
        for r_idx in range(len(self._metric_names)):
            item = self._results_table.item(r_idx, 1)
            if item is not None:
                item.setText("—")

    def _set_status_badge(self, text: str, fg: str, bg: str, bd: str) -> None:
        self._badge_status.setText(text)
        self._badge_status.setStyleSheet(
            f"background-color: {bg}; color: {fg}; border: 1px solid {bd}; "
            f"border-radius: 4px; font-size: 10px; font-weight: 700; padding: 4px 10px;"
        )
