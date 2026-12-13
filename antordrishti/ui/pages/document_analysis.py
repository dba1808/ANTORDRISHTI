"""
Antordrishti — Document Analysis Workspace
Primary forensic workspace integrating:
- Large Document Viewer with synchronized Split View & Overlay comparisons
- Prominent Histogram analyzer with live statistics (Mean, Std, Min, Max) and export
- Structured Image Information soft container
- Categorized OpenCV tool panels (Enhancement, Blur/Noise, Threshold/Edges, Color/Channels)
- Analysis History stack with Undo, Redo, and Reset
"""

from typing import Optional, List, cast
import os
import cv2
import numpy as np

from PyQt5.QtWidgets import (
    QWidget, QHBoxLayout, QVBoxLayout, QSplitter, QTabWidget,
    QLabel, QPushButton, QSlider, QSpinBox, QScrollArea, QFrame,
    QMessageBox, QInputDialog, QComboBox, QFileDialog, QListWidget,
    QListWidgetItem, QGridLayout
)
from PyQt5.QtCore import Qt, pyqtSignal, QSize
from PyQt5.QtGui import QImage, QPixmap, QCursor

from app.theme import Colors, Spacing, Sizes
from app.resources import get_icon, Icons
from ui.viewer.document_viewer import DocumentViewer
from ui.viewer.viewer_toolbar import ViewerToolbar
from ui.widgets.common import SectionLabel, ActionButton, LabeledSlider, Separator, InfoRow

import services.image_processing as ip
from services.histogram_service import calculate_forensic_histogram, render_histogram_plot_image


class ForensicToolsPanel(QWidget):
    """Categorized forensic processing tools side panel."""

    apply_operation = pyqtSignal(str, dict)  # (operation_name, parameters)
    export_histogram_requested = pyqtSignal()
    undo_requested = pyqtSignal()
    redo_requested = pyqtSignal()
    reset_requested = pyqtSignal()
    save_requested = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(
            cast(Qt.WidgetAttribute, Qt.WidgetAttribute.WA_StyledBackground), True
        )  # type: ignore[arg-type]
        self.setMinimumWidth(310)
        self.setMaximumWidth(700)
        self.setStyleSheet("background-color: #FFFFFF;")
        self._current_hist_pixmap: Optional[QPixmap] = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # Tab Widget for organized categories
        self.tabs = QTabWidget()
        self.tabs.setIconSize(QSize(14, 14))
        self.tabs.setStyleSheet("""
            QTabWidget::pane {
                border: none;
                background-color: #FFFFFF;
            }
            QTabBar {
                background-color: #F8FAFC;
                border-bottom: 1px solid #DCE3E8;
            }
            QTabBar::tab {
                background-color: rgba(255, 255, 255, 0.72);
                border: 1px solid rgba(220, 227, 232, 0.8);
                padding: 6px 12px;
                font-size: 11px;
                font-weight: 600;
                color: #71808E;
                border-radius: 6px;
                margin: 3px 3px 3px 0px;
            }
            QTabBar::tab:selected {
                background-color: #FFFFFF;
                color: #17212D;
                border: 1px solid #B8E2DE;
                border-bottom: 2.5px solid #229D91;
            }
            QTabBar::tab:hover:!selected {
                background-color: rgba(232, 245, 244, 0.7);
                color: #17212D;
            }
        """)

        # Tab 1: Histogram & Image Information (Prominent as per Requirement 13)
        self.hist_tab = self._build_histogram_tab()
        self.tabs.addTab(self.hist_tab, get_icon("mdi.chart-bar", "#229D91"), "Histogram & Info")

        # Tab 2: OpenCV Tools (Enhancement, Blur, Edges, Channels)
        self.tools_tab = self._build_tools_tab()
        self.tabs.addTab(self.tools_tab, get_icon("mdi.tune-variant", "#229D91"), "OpenCV Tools")

        # Tab 3: History & Actions
        self.history_tab = self._build_history_tab()
        self.tabs.addTab(self.history_tab, get_icon("mdi.history", "#229D91"), "History")

        layout.addWidget(self.tabs, 1)

    def _build_histogram_tab(self) -> QWidget:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(cast(QFrame.Shape, QFrame.Shape.NoFrame))
        scroll.setHorizontalScrollBarPolicy(
            cast(Qt.ScrollBarPolicy, Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        )
        scroll.setVerticalScrollBarPolicy(
            cast(Qt.ScrollBarPolicy, Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        )
        scroll.setStyleSheet("background-color: #FFFFFF;")

        container = QWidget()
        container.setStyleSheet("background-color: #FFFFFF;")
        layout = QVBoxLayout(container)
        layout.setContentsMargins(12, 10, 12, 12)
        layout.setSpacing(8)

        # ── 1. Image Information Soft Container ──
        layout.addWidget(SectionLabel("Image Information"))
        info_box = QFrame()
        info_box.setStyleSheet("""
            QFrame {
                background-color: #F8FAFC;
                border: 1px solid #D6DCE5;
                border-radius: 8px;
                padding: 4px;
            }
        """)
        info_layout = QVBoxLayout(info_box)
        info_layout.setContentsMargins(10, 8, 10, 8)
        info_layout.setSpacing(5)

        self.info_resolution = InfoRow("Resolution", "—")
        self.info_colorspace = InfoRow("Color Space", "—")
        self.info_filetype = InfoRow("File Type", "—")
        self.info_filesize = InfoRow("File Size", "—")
        self.info_pages = InfoRow("Pages", "1")

        info_layout.addWidget(self.info_resolution)
        info_layout.addWidget(self.info_colorspace)
        info_layout.addWidget(self.info_filetype)
        info_layout.addWidget(self.info_filesize)
        info_layout.addWidget(self.info_pages)
        layout.addWidget(info_box)

        layout.addWidget(Separator())

        # ── 2. Prominent Histogram ──
        layout.addWidget(SectionLabel("Histogram Analyzer"))

        self.hist_combo = QComboBox()
        self.hist_combo.addItems(["RGB Overlay", "Red Channel", "Green Channel", "Blue Channel", "Grayscale"])
        self.hist_combo.currentIndexChanged.connect(self._on_hist_channel_changed)
        layout.addWidget(self.hist_combo)

        # Large clean histogram chart display
        self.hist_chart_label = QLabel("Histogram will display when document is loaded.")
        self.hist_chart_label.setAlignment(
            cast(Qt.AlignmentFlag, Qt.AlignmentFlag.AlignCenter)
        )
        self.hist_chart_label.setStyleSheet("""
            QLabel {
                background-color: #F8FAFC;
                border: 1px solid #D6DCE5;
                border-radius: 6px;
                color: #64748B;
                font-size: 12px;
            }
        """)
        self.hist_chart_label.setFixedHeight(200)
        layout.addWidget(self.hist_chart_label)

        # ── 3. Histogram Statistics ──
        layout.addWidget(SectionLabel("Statistics"))
        stats_box = QFrame()
        stats_box.setStyleSheet("""
            QFrame {
                background-color: #F8FAFC;
                border: 1px solid #D6DCE5;
                border-radius: 8px;
                padding: 4px;
            }
        """)
        stats_grid = QGridLayout(stats_box)
        stats_grid.setContentsMargins(10, 8, 10, 8)
        stats_grid.setHorizontalSpacing(14)
        stats_grid.setVerticalSpacing(6)

        self.stat_mean = InfoRow("Mean", "—", key_width=58)
        self.stat_std = InfoRow("Std Dev", "—", key_width=58)
        self.stat_min = InfoRow("Min", "—", key_width=58)
        self.stat_max = InfoRow("Max", "—", key_width=58)

        stats_grid.addWidget(self.stat_mean, 0, 0)
        stats_grid.addWidget(self.stat_std, 0, 1)
        stats_grid.addWidget(self.stat_min, 1, 0)
        stats_grid.addWidget(self.stat_max, 1, 1)
        layout.addWidget(stats_box)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)
        btn_refresh_hist = ActionButton("Refresh")
        btn_refresh_hist.setFixedHeight(32)
        btn_refresh_hist.clicked.connect(self._refresh_hist_chart)
        btn_export_hist = ActionButton("Export Plot", primary=True)
        btn_export_hist.setFixedHeight(32)
        btn_export_hist.clicked.connect(self.export_histogram_requested.emit)
        btn_row.addWidget(btn_refresh_hist)
        btn_row.addWidget(btn_export_hist)
        layout.addLayout(btn_row)

        layout.addStretch()
        scroll.setWidget(container)
        return scroll

    def _build_tools_tab(self) -> QWidget:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(cast(QFrame.Shape, QFrame.Shape.NoFrame))
        scroll.setHorizontalScrollBarPolicy(
            cast(Qt.ScrollBarPolicy, Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        )
        scroll.setStyleSheet("background-color: #FFFFFF;")

        container = QWidget()
        container.setStyleSheet("background-color: #FFFFFF;")
        c_layout = QVBoxLayout(container)
        c_layout.setContentsMargins(12, 10, 12, 12)
        c_layout.setSpacing(8)

        # ── 1. Enhancement ──
        c_layout.addWidget(SectionLabel("Image Enhancement"))

        btn_gray = ActionButton("Grayscale")
        btn_gray.clicked.connect(lambda: self.apply_operation.emit("grayscale", {}))
        c_layout.addWidget(btn_gray)

        btn_sharp = ActionButton("Sharpen (High-Pass)")
        btn_sharp.clicked.connect(lambda: self.apply_operation.emit("sharpen", {}))
        c_layout.addWidget(btn_sharp)

        btn_resize = ActionButton("Resize...")
        btn_resize.clicked.connect(lambda: self.apply_operation.emit("resize", {}))
        c_layout.addWidget(btn_resize)

        self.bright_slider = LabeledSlider("Brightness", -100, 100, 0)
        self.bright_slider.value_changed.connect(lambda v: self.apply_operation.emit("brightness", {"val": v}))
        c_layout.addWidget(self.bright_slider)

        self.contrast_slider = LabeledSlider("Contrast (%)", 10, 300, 100)
        self.contrast_slider.value_changed.connect(lambda v: self.apply_operation.emit("contrast", {"val": v / 100.0}))
        c_layout.addWidget(self.contrast_slider)

        c_layout.addWidget(Separator())

        # ── 2. Blur & Noise ──
        c_layout.addWidget(SectionLabel("Blur & Noise Analysis"))

        self.gblur_slider = LabeledSlider("Gaussian Blur Kernel", 1, 31, 5)
        btn_gblur = ActionButton("Apply Gaussian Blur")
        btn_gblur.clicked.connect(lambda: self.apply_operation.emit("gaussian_blur", {"k": self.gblur_slider.value()}))
        c_layout.addWidget(self.gblur_slider)
        c_layout.addWidget(btn_gblur)

        self.mblur_slider = LabeledSlider("Median Blur Kernel", 1, 31, 5)
        btn_mblur = ActionButton("Apply Median Blur")
        btn_mblur.clicked.connect(lambda: self.apply_operation.emit("median_blur", {"k": self.mblur_slider.value()}))
        c_layout.addWidget(self.mblur_slider)
        c_layout.addWidget(btn_mblur)

        btn_boxblur = ActionButton("Box Blur")
        btn_boxblur.clicked.connect(lambda: self.apply_operation.emit("box_blur", {"k": 5}))
        c_layout.addWidget(btn_boxblur)

        self.noise_slider = LabeledSlider("Add Noise Amount", 5, 80, 25)
        btn_noise = ActionButton("Add Simulated Noise")
        btn_noise.clicked.connect(lambda: self.apply_operation.emit("add_noise", {"amount": self.noise_slider.value()}))
        c_layout.addWidget(self.noise_slider)
        c_layout.addWidget(btn_noise)

        btn_noise_map = ActionButton("Generate Noise Map (Residual)")
        btn_noise_map.clicked.connect(lambda: self.apply_operation.emit("noise_map", {}))
        c_layout.addWidget(btn_noise_map)

        c_layout.addWidget(Separator())

        # ── 3. Threshold & Edges ──
        c_layout.addWidget(SectionLabel("Threshold & Edge Filters"))

        self.thresh_slider = LabeledSlider("Binary Threshold", 0, 255, 128)
        btn_thresh = ActionButton("Apply Binary Threshold")
        btn_thresh.clicked.connect(lambda: self.apply_operation.emit("binary_threshold", {"thresh": self.thresh_slider.value()}))
        c_layout.addWidget(self.thresh_slider)
        c_layout.addWidget(btn_thresh)

        btn_adapt = ActionButton("Adaptive Gaussian Threshold")
        btn_adapt.clicked.connect(lambda: self.apply_operation.emit("adaptive_threshold", {}))
        c_layout.addWidget(btn_adapt)

        self.canny_low = LabeledSlider("Canny Min Thresh", 0, 255, 50)
        self.canny_high = LabeledSlider("Canny Max Thresh", 0, 255, 150)
        btn_canny = ActionButton("Canny Edge Detection")
        btn_canny.clicked.connect(lambda: self.apply_operation.emit("canny", {
            "low": self.canny_low.value(), "high": self.canny_high.value()
        }))
        c_layout.addWidget(self.canny_low)
        c_layout.addWidget(self.canny_high)
        c_layout.addWidget(btn_canny)

        btn_sobel = ActionButton("Sobel Gradient Magnitude")
        btn_sobel.clicked.connect(lambda: self.apply_operation.emit("sobel", {}))
        c_layout.addWidget(btn_sobel)

        btn_lap = ActionButton("Laplacian 2nd Derivative")
        btn_lap.clicked.connect(lambda: self.apply_operation.emit("laplacian", {}))
        c_layout.addWidget(btn_lap)

        c_layout.addWidget(Separator())

        # ── 4. Color & Channels ──
        c_layout.addWidget(SectionLabel("Color Spaces & Channels"))

        btn_hsv = ActionButton("Convert to HSV")
        btn_hsv.clicked.connect(lambda: self.apply_operation.emit("hsv", {}))
        c_layout.addWidget(btn_hsv)

        ch_layout = QHBoxLayout()
        ch_layout.setSpacing(4)
        btn_r = ActionButton("Red")
        btn_r.clicked.connect(lambda: self.apply_operation.emit("channel", {"ch": "red"}))
        btn_g = ActionButton("Green")
        btn_g.clicked.connect(lambda: self.apply_operation.emit("channel", {"ch": "green"}))
        btn_b = ActionButton("Blue")
        btn_b.clicked.connect(lambda: self.apply_operation.emit("channel", {"ch": "blue"}))
        ch_layout.addWidget(btn_r)
        ch_layout.addWidget(btn_g)
        ch_layout.addWidget(btn_b)
        c_layout.addLayout(ch_layout)

        c_layout.addStretch()
        scroll.setWidget(container)
        return scroll

    def _build_history_tab(self) -> QWidget:
        w = QWidget()
        w.setStyleSheet("background-color: #FFFFFF;")
        layout = QVBoxLayout(w)
        layout.setContentsMargins(12, 10, 12, 12)
        layout.setSpacing(8)

        layout.addWidget(SectionLabel("Analysis History"))

        self.history_list = QListWidget()
        self.history_list.setStyleSheet("""
            QListWidget {
                background-color: #FFFFFF;
                border: 1px solid #E2E8F0;
                border-radius: 6px;
                font-size: 12px;
                padding: 2px;
            }
            QListWidget::item {
                padding: 7px 10px;
                border-radius: 4px;
                margin: 1px 2px;
                color: #0F172A;
            }
            QListWidget::item:hover:!selected {
                background-color: #F8FAFC;
            }
            QListWidget::item:selected {
                background-color: #FAF4E6;
                border: 1px solid #E8DCBE;
                color: #785F23;
                font-weight: 600;
            }
        """)
        layout.addWidget(self.history_list, 1)

        layout.addWidget(SectionLabel("Image Database History"))
        self.db_history_list = QListWidget()
        self.db_history_list.setMaximumHeight(150)
        self.db_history_list.setStyleSheet(self.history_list.styleSheet())
        layout.addWidget(self.db_history_list)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(6)
        btn_undo = ActionButton("Undo (Ctrl+Z)")
        btn_undo.clicked.connect(self.undo_requested.emit)
        btn_redo = ActionButton("Redo (Ctrl+Y)")
        btn_redo.clicked.connect(self.redo_requested.emit)
        btn_row.addWidget(btn_undo)
        btn_row.addWidget(btn_redo)
        layout.addLayout(btn_row)

        btn_reset = ActionButton("Reset to Original Evidence", danger=True)
        btn_reset.clicked.connect(self.reset_requested.emit)
        layout.addWidget(btn_reset)

        btn_save = ActionButton("Save Processed Evidence", primary=True)
        btn_save.clicked.connect(self.save_requested.emit)
        layout.addWidget(btn_save)

        return w

    def set_db_history(self, entries: List[str]):
        self.db_history_list.clear()
        for entry in entries:
            self.db_history_list.addItem(entry)
        if not entries:
            self.db_history_list.addItem("No recorded image operations yet.")
    def update_history_list(self, steps: List[str], current_idx: int):
        self.history_list.clear()
        for i, step in enumerate(steps):
            item = QListWidgetItem(f"{i + 1}. {step}")
            self.history_list.addItem(item)
            if i == current_idx:
                self.history_list.setCurrentItem(item)

    def set_histogram_image(self, hist_img: Optional[np.ndarray]):
        if hist_img is not None:
            qimg = ip.cv_to_qimage(hist_img)
            if qimg:
                self._current_hist_pixmap = QPixmap.fromImage(qimg)
                self._update_chart_display()
        else:
            self._current_hist_pixmap = None
            self.hist_chart_label.clear()
            self.hist_chart_label.setText("No active histogram.")

    def _update_chart_display(self):
        if getattr(self, "_current_hist_pixmap", None) and not self._current_hist_pixmap.isNull():
            w = max(240, self.hist_chart_label.width() - 8)
            h = max(160, self.hist_chart_label.height() - 8)
            self.hist_chart_label.setPixmap(self._current_hist_pixmap.scaled(
                w, h,
                cast(Qt.AspectRatioMode, Qt.AspectRatioMode.KeepAspectRatio),
                cast(Qt.TransformationMode, Qt.TransformationMode.SmoothTransformation),
            ))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._update_chart_display()

    def set_statistics(self, mean_val: str, std_val: str, min_val: str, max_val: str):
        self.stat_mean.set_value(mean_val)
        self.stat_std.set_value(std_val)
        self.stat_min.set_value(min_val)
        self.stat_max.set_value(max_val)

    def set_image_info(self, resolution: str, colorspace: str, filetype: str, filesize: str, pages: str = "1"):
        self.info_resolution.set_value(resolution)
        self.info_colorspace.set_value(colorspace)
        self.info_filetype.set_value(filetype)
        self.info_filesize.set_value(filesize)
        self.info_pages.set_value(pages)

    def _on_hist_channel_changed(self):
        self.apply_operation.emit("update_hist", {})

    def _refresh_hist_chart(self):
        self.apply_operation.emit("update_hist", {})


class DocumentAnalysisPage(QWidget):
    """Primary document analysis workspace with prominent viewer and histogram."""

    save_processed_requested = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(
            cast(Qt.WidgetAttribute, Qt.WidgetAttribute.WA_StyledBackground), True
        )  # type: ignore[arg-type]
        self.setMinimumWidth(560)
        self.setStyleSheet("background-color: #FFFFFF;")

        self._current_context = None
        self._last_hist_image: Optional[np.ndarray] = None

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # Vertical Tool Strip
        self.viewer_toolbar = ViewerToolbar()
        layout.addWidget(self.viewer_toolbar)

        # Splitter between central DocumentViewer and right ForensicToolsPanel
        splitter = QSplitter(cast(Qt.Orientation, Qt.Orientation.Horizontal))
        splitter.setHandleWidth(6)
        splitter.setChildrenCollapsible(False)
        splitter.setStyleSheet("""
            QSplitter::handle:horizontal {
                background-color: #F1F5F9;
                border-left: 1px solid #CBD5E1;
                border-right: 1px solid #CBD5E1;
            }
            QSplitter::handle:horizontal:hover {
                background-color: #C18A32;
            }
        """)

        # Main Document Viewer with Filmstrip & Comparisons
        self.document_viewer = DocumentViewer()
        self.document_viewer.history_updated.connect(self._on_history_updated)
        self.document_viewer.page_changed.connect(self._on_page_changed)
        self.document_viewer.setMinimumWidth(340)
        splitter.addWidget(self.document_viewer)

        # Right Tools Panel (Histogram, Info, OpenCV Tools, History)
        self.tools_panel = ForensicToolsPanel()
        self.tools_panel.apply_operation.connect(self._execute_operation)
        self.tools_panel.export_histogram_requested.connect(self._export_histogram)
        self.tools_panel.undo_requested.connect(self.document_viewer.undo)
        self.tools_panel.redo_requested.connect(self.document_viewer.redo)
        self.tools_panel.reset_requested.connect(self.document_viewer.reset_to_original)
        self.tools_panel.save_requested.connect(self.save_processed_requested.emit)
        self.tools_panel.setMinimumWidth(310)
        self.tools_panel.setMaximumWidth(700)

        splitter.addWidget(self.tools_panel)
        splitter.setStretchFactor(0, 3)  # document viewer gets ~65%
        splitter.setStretchFactor(1, 2)  # tools panel gets ~35%
        splitter.setSizes([850, 420])

        layout.addWidget(splitter, 1)

        self.viewer_toolbar.tool_selected.connect(self._on_toolbar_selected)

    def set_current_context(self, context):
        """Receive active image context; never overwrite Image Viewer with PDF documents."""
        if context and context.document:
            ftype = (getattr(context.document, "file_type", "") or "").upper()
            fpath = (getattr(context.document, "file_path", "") or "").lower()
            if ftype == "PDF" or fpath.endswith(".pdf"):
                return
        self._current_context = context
        if not context or not context.document or not getattr(context.document, "file_path", ""):
            self.clear_workspace()
            return

        doc = context.document
        if getattr(self.document_viewer, "_current_path", "") != doc.file_path:
            self.document_viewer.load_file(doc.file_path, document=doc, emit_signal=False)
        self.tools_panel.set_image_info(
            resolution=doc.resolution or "—",
            colorspace=doc.color_space or "RGB",
            filetype=(doc.file_type or "JPEG").upper(),
            filesize=f"{doc.file_size:,} bytes" if doc.file_size else "—",
            pages=str(max(1, doc.page_count))
        )
        self._refresh_image_db_history()

    def _refresh_image_db_history(self):
        entries: List[str] = []
        ctx = getattr(self, "_current_context", None)
        if ctx and ctx.case:
            try:
                from services.db_service import get_db
                rows = get_db().get_processing_history(
                    ctx.case.case_id,
                    evidence_id=ctx.evidence.evidence_id if ctx.evidence else "",
                    workspace_kind="image",
                    limit=25,
                )
                for r in rows:
                    ts = (r.get("timestamp") or "")[:16].replace("T", " ")
                    ev_name = r.get("evidence_name") or r.get("evidence_id") or "Image"
                    entries.append(f"[{ts}] {ev_name}: {r.get('operation', '')}")
            except Exception:
                pass
        self.tools_panel.set_db_history(entries)

    def clear_workspace(self):
        """Completely clear the viewer and reset tools."""
        self._current_context = None
        self.document_viewer.clear()
        self.tools_panel.update_history_list([], -1)
        self.tools_panel.set_db_history([])
        self.tools_panel.set_histogram_image(None)
        self.tools_panel.set_statistics("—", "—", "—", "—")
        self.tools_panel.set_image_info("—", "—", "—", "—", "1")

    def _on_history_updated(self, steps: List[str], current_idx: int):
        self.tools_panel.update_history_list(steps, current_idx)
        self._update_histogram()

    def _execute_operation(self, op_name: str, params: dict):
        current_img = self.document_viewer.get_current_image()
        if not current_img:
            if op_name != "update_hist":
                QMessageBox.information(self, "No Document", "Please load an image or PDF document first.")
            return

        cv_img = ip.qimage_to_cv(current_img)
        if cv_img is None:
            return

        res_cv = None
        label = op_name.title()

        try:
            if op_name == "grayscale":
                res_cv = ip.to_grayscale(cv_img)
                label = "Grayscale"
            elif op_name == "sharpen":
                res_cv = ip.sharpen_image(cv_img)
                label = "Sharpen"
            elif op_name == "brightness":
                val = params.get("val", 0)
                res_cv = ip.adjust_brightness(cv_img, val)
                label = f"Brightness ({val:+d})"
            elif op_name == "contrast":
                val = params.get("val", 1.0)
                res_cv = ip.adjust_contrast(cv_img, val)
                label = f"Contrast ({val:.1f}x)"
            elif op_name == "gaussian_blur":
                k = params.get("k", 5)
                res_cv = ip.gaussian_blur(cv_img, k)
                label = f"Gaussian Blur (k={k})"
            elif op_name == "median_blur":
                k = params.get("k", 5)
                res_cv = ip.median_blur(cv_img, k)
                label = f"Median Blur (k={k})"
            elif op_name == "box_blur":
                k = params.get("k", 5)
                res_cv = ip.blur_image(cv_img, k)
                label = f"Box Blur (k={k})"
            elif op_name == "add_noise":
                amount = params.get("amount", 25)
                res_cv = ip.add_noise(cv_img, amount)
                label = f"Add Noise (σ={amount})"
            elif op_name == "noise_map":
                res_cv = ip.generate_noise_map(cv_img)
                label = "Noise Residual Map"
            elif op_name == "binary_threshold":
                t = params.get("thresh", 128)
                res_cv = ip.threshold_image(cv_img, t)
                label = f"Threshold ({t})"
            elif op_name == "adaptive_threshold":
                res_cv = ip.adaptive_threshold(cv_img)
                label = "Adaptive Threshold"
            elif op_name == "canny":
                low = params.get("low", 50)
                high = params.get("high", 150)
                res_cv = ip.canny_edge(cv_img, low, high)
                label = f"Canny ({low}-{high})"
            elif op_name == "sobel":
                res_cv = ip.sobel_edge(cv_img)
                label = "Sobel Edge"
            elif op_name == "laplacian":
                res_cv = ip.laplacian_edge(cv_img)
                label = "Laplacian Edge"
            elif op_name == "hsv":
                res_cv = ip.to_hsv(cv_img)
                label = "HSV Color Space"
            elif op_name == "channel":
                ch = params.get("ch", "red")
                res_cv = ip.isolate_channel(cv_img, ch)
                label = f"{ch.title()} Channel"
            elif op_name == "resize":
                h, w = cv_img.shape[:2]
                pct, ok = QInputDialog.getInt(
                    self, "Resize Image", "Enter scale percentage (10 - 400%):",
                    100, 10, 400, 5
                )
                if ok and pct != 100:
                    new_w = max(10, int(w * pct / 100.0))
                    new_h = max(10, int(h * pct / 100.0))
                    res_cv = ip.resize_image(cv_img, new_w, new_h)
                    label = f"Resize ({new_w}×{new_h})"
                else:
                    return
            elif op_name == "update_hist":
                self._update_histogram()
                return

            if res_cv is not None:
                out_qimg = ip.cv_to_qimage(res_cv)
                if out_qimg:
                    self.document_viewer.push_processed_step(label, out_qimg)

                    # Update info & histogram
                    h, w = res_cv.shape[:2]
                    colorspace = "RGB" if len(res_cv.shape) > 2 else "Grayscale"
                    self.tools_panel.info_resolution.set_value(f"{w} × {h}")
                    self.tools_panel.info_colorspace.set_value(colorspace)

                    # Log event if context exists
                    if getattr(self, "_current_context", None) and self._current_context.case and self._current_context.evidence:
                        try:
                            from services.db_service import get_db
                            db = get_db()
                            db.add_processing_history(
                                self._current_context.case.case_id,
                                self._current_context.evidence.evidence_id,
                                label,
                                params
                            )
                        except Exception as e:
                            pass

        except Exception as e:
            QMessageBox.critical(self, "Processing Error", f"Operation failed: {str(e)}")

    def _on_page_changed(self, page_num: int):
        """Update histogram when PDF page changes."""
        self._update_histogram()

    def _update_histogram(self):
        current_img = self.document_viewer.get_current_image()
        if current_img:
            cv_img = ip.qimage_to_cv(current_img)
            if cv_img is not None:
                mode_idx = self.tools_panel.hist_combo.currentIndex()
                mode_map = {0: "rgb", 1: "red", 2: "green", 3: "blue", 4: "grayscale"}
                mode = mode_map.get(mode_idx, "rgb")

                # Build info dict for calculate_forensic_histogram
                h, w = cv_img.shape[:2]
                cs = "RGB" if len(cv_img.shape) > 2 and cv_img.shape[2] >= 3 else "Grayscale"
                info = {
                    "file_name": os.path.basename(self.document_viewer._current_path) if self.document_viewer._current_path else "Current View",
                    "file_path": self.document_viewer._current_path,
                    "page_num": self.document_viewer._current_page + 1,
                    "total_pages": self.document_viewer._total_pages,
                    "color_space": cs,
                    "bit_depth": 8,
                    "has_alpha": False
                }

                # Convert OpenCV BGR to RGB for pixel analysis if multi-channel
                if len(cv_img.shape) == 3 and cv_img.shape[2] == 3:
                    rgb_img = cv2.cvtColor(cv_img, cv2.COLOR_BGR2RGB)
                else:
                    rgb_img = cv_img

                hist_data = calculate_forensic_histogram(
                    pixel_array=rgb_img,
                    info=info,
                    channel_mode=mode,
                    source_label=f"PDF Page {self.document_viewer._current_page + 1}" if self.document_viewer._total_pages > 1 else "Current Evidence"
                )

                plot_bgr = render_histogram_plot_image(hist_data, mode=mode, width=500, height=280)
                self._last_hist_image = plot_bgr
                self.tools_panel.set_histogram_image(self._last_hist_image)

                # Compute statistics from hist_data
                stats = hist_data.stats
                self.tools_panel.set_statistics(
                    str(stats.get("mean", "—")),
                    str(stats.get("std_dev", "—")),
                    str(stats.get("min", "—")),
                    str(stats.get("max", "—"))
                )

                # Update resolution info if not set
                self.tools_panel.info_resolution.set_value(f"{w} × {h}")
                self.tools_panel.info_colorspace.set_value(cs)

    def _export_histogram(self):
        if self._last_hist_image is None:
            QMessageBox.information(self, "Histogram", "No histogram image available to export.")
            return

        out_path, _ = QFileDialog.getSaveFileName(
            self, "Export Histogram Plot", "histogram_plot.png",
            "PNG Image (*.png);;JPEG Image (*.jpg);;TIFF Image (*.tiff)"
        )
        if out_path:
            qimg = ip.cv_to_qimage(self._last_hist_image)
            if qimg and qimg.save(out_path):
                QMessageBox.information(self, "Histogram Exported", f"Histogram saved successfully:\n{out_path}")

    def _on_toolbar_selected(self, tool_name: str):
        if tool_name == "Layers":
            self.tools_panel.setVisible(not self.tools_panel.isVisible())
        elif tool_name == "Compare":
            self.document_viewer.set_mode("split")
        elif tool_name == "Zoom":
            self.document_viewer.zoom_in()

    def get_processed_image(self) -> Optional[QImage]:
        return self.document_viewer.get_current_image()

    def get_original_image(self) -> Optional[QImage]:
        return self.document_viewer.get_original_image()

    def reset_processing(self):
        self.document_viewer.reset_to_original()
