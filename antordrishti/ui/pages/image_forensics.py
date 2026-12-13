"""
Antordrishti — Image Forensics Page (Tabbed)
Displays image-specific quality, compression, noise, spatial, frequency,
and statistical telemetry bound to the active image evidence context.
"""

import os
from typing import Dict
import cv2
import numpy as np
from PyQt5.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QTabWidget, QFrame
)
from PyQt5.QtCore import Qt

from app.theme import Colors, Spacing
from ui.widgets.common import (
    SectionLabel, ActionButton, Separator, InfoRow
)


def _make_tab_content(title: str, items: list, rows_out: Dict[str, InfoRow]) -> QWidget:
    """Create a structured image analysis tab with named InfoRow bindings."""
    w = QWidget()
    layout = QVBoxLayout(w)
    layout.setContentsMargins(Spacing.MD, Spacing.MD, Spacing.MD, Spacing.MD)
    layout.setSpacing(Spacing.SM)

    layout.addWidget(SectionLabel(title))

    for label in items:
        row = InfoRow(label, "Not Analysed")
        rows_out[label] = row
        layout.addWidget(row)

    layout.addWidget(Separator())
    layout.addWidget(ActionButton(f"Run {title}", primary=True))
    layout.addWidget(ActionButton("Add Finding"))
    layout.addStretch()
    return w


class ImageForensicsPage(QWidget):
    """Image Forensics tabbed page bound strictly to image evidence."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._current_context = None
        self._current_path = ""
        self._rows: Dict[str, InfoRow] = {}

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # Title Bar
        title_bar = QWidget()
        title_bar.setFixedHeight(48)
        title_bar.setStyleSheet(f"""
            background-color: {Colors.CANVAS};
            border-bottom: 1px solid {Colors.BORDER_LIGHT};
        """)
        tb_layout = QHBoxLayout(title_bar)
        tb_layout.setContentsMargins(Spacing.LG, 0, Spacing.LG, 0)
        title = QLabel("Questioned Image Forensics")
        title.setStyleSheet(f"font-size: 15px; font-weight: 700; color: {Colors.TEXT_PRIMARY};")
        tb_layout.addWidget(title)
        tb_layout.addSpacing(12)
        self._doc_badge = QLabel("No image loaded")
        self._doc_badge.setStyleSheet(
            "background-color: #E8F5F4; color: #1B7E74; border: 1px solid #B8E2DE; "
            "border-radius: 4px; font-size: 11px; font-weight: 600; padding: 2px 8px;"
        )
        tb_layout.addWidget(self._doc_badge)
        tb_layout.addStretch()
        layout.addWidget(title_bar)

        # Tabs
        tabs = QTabWidget()
        tabs.setStyleSheet(f"""
            QTabWidget::pane {{
                border: 1px solid {Colors.BORDER_LIGHT};
                background-color: {Colors.CANVAS};
                border-radius: 6px;
            }}
        """)
        tabs.addTab(
            _make_tab_content("Image Quality", [
                "Overall Quality", "Blur Score", "Noise Level",
                "Dynamic Range", "Sharpness"
            ], self._rows),
            "Image Quality"
        )
        tabs.addTab(
            _make_tab_content("Compression Analysis", [
                "JPEG Quality", "Quantization Table", "Double Compression",
                "Compression History", "Block Artifacts"
            ], self._rows),
            "Compression"
        )
        tabs.addTab(
            _make_tab_content("Noise Pattern", [
                "Global Noise", "Local Noise Variance",
                "Noise Consistency", "Noise Residual"
            ], self._rows),
            "Noise Pattern"
        )
        tabs.addTab(
            _make_tab_content("Spatial Analysis", [
                "Edge Consistency", "Texture Consistency",
                "Resampling Artifacts", "Interpolation Artifacts"
            ], self._rows),
            "Spatial"
        )
        tabs.addTab(
            _make_tab_content("Frequency Analysis", [
                "DCT Coefficients", "FFT Spectrum", "DWT Decomposition",
                "Spectral Anomalies", "Frequency Residual"
            ], self._rows),
            "Frequency"
        )
        tabs.addTab(
            _make_tab_content("Image Statistics", [
                "Histogram", "Mean / Std Dev", "Channel Statistics",
                "Color Distribution", "Entropy"
            ], self._rows),
            "Statistics"
        )

        layout.addWidget(tabs, 1)

    def set_workspace_mode(self, mode: str):
        """Retain image-only state when workspace changes."""
        pass

    def set_current_context(self, context):
        """Compute genuine baseline image metrics strictly for image documents."""
        doc = context.document if context else None
        if doc is not None:
            ftype = (getattr(doc, "file_type", "") or "").upper()
            fpath = (getattr(doc, "file_path", "") or "").lower()
            if ftype == "PDF" or fpath.endswith(".pdf"):
                return

        self._current_context = context
        if not doc or not getattr(doc, "file_path", "") or not os.path.isfile(doc.file_path):
            self._current_path = ""
            self._doc_badge.setText("No image loaded")
            for row in self._rows.values():
                row.set_value("Not Analysed")
            return

        if doc.file_path == self._current_path:
            return

        self._current_path = doc.file_path
        self._doc_badge.setText(f"{doc.file_name}  ({(doc.file_type or 'IMG').upper()})")
        self._populate_metrics(doc.file_path, doc)

    def _populate_metrics(self, file_path: str, doc) -> None:
        img = cv2.imread(file_path, cv2.IMREAD_UNCHANGED)
        if img is None:
            return
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY) if img.ndim == 3 else img
        gray_f = gray.astype(np.float32)

        mean_v = float(np.mean(gray_f))
        std_v = float(np.std(gray_f))
        dyn = f"{int(np.min(gray_f))}–{int(np.max(gray_f))} ({int(np.max(gray_f) - np.min(gray_f))})"
        lap_var = float(cv2.Laplacian(gray_f, cv2.CV_32F).var())
        blur_lbl = "Sharp" if lap_var > 120.0 else ("Moderate" if lap_var > 35.0 else "Soft / Low Detail")

        # High-frequency residual estimate (image minus 3x3 Gaussian blur)
        blurred = cv2.GaussianBlur(gray_f, (3, 3), 0)
        residual = gray_f - blurred
        noise_std = float(np.std(residual))

        # Shannon entropy
        hist = cv2.calcHist([gray.astype(np.uint8)], [0], None, [256], [0, 256]).ravel()
        probs = hist / max(1.0, float(hist.sum()))
        nz = probs[probs > 0]
        entropy = float(-np.sum(nz * np.log2(nz)))

        # Edge gradient density
        sobel_x = cv2.Sobel(gray_f, cv2.CV_32F, 1, 0, ksize=3)
        sobel_y = cv2.Sobel(gray_f, cv2.CV_32F, 0, 1, ksize=3)
        edge_mag = float(np.mean(np.hypot(sobel_x, sobel_y)))

        fmt = (getattr(doc, "file_type", "") or os.path.splitext(file_path)[1].lstrip(".")).upper()
        self._rows["Overall Quality"].set_value(f"{blur_lbl} ({doc.width}×{doc.height})")
        self._rows["Blur Score"].set_value(f"Laplacian Var: {lap_var:.1f}")
        self._rows["Noise Level"].set_value(f"σ = {noise_std:.2f}")
        self._rows["Dynamic Range"].set_value(dyn)
        self._rows["Sharpness"].set_value(f"{edge_mag:.1f} px⁻¹")

        self._rows["JPEG Quality"].set_value("Lossy JPEG" if fmt in ("JPG", "JPEG") else f"Container: {fmt}")
        self._rows["Quantization Table"].set_value("Inspect in Metadata → Container" if fmt in ("JPG", "JPEG") else "N/A (Non-JPEG)")
        self._rows["Global Noise"].set_value(f"HF Residual σ = {noise_std:.2f}")
        self._rows["Noise Residual"].set_value(f"Mean |res| = {float(np.mean(np.abs(residual))):.2f}")
        self._rows["Edge Consistency"].set_value(f"Mean Sobel |G| = {edge_mag:.1f}")
        self._rows["Histogram"].set_value("Available in Histogram Analysis")
        self._rows["Mean / Std Dev"].set_value(f"{mean_v:.2f} / {std_v:.2f}")
        self._rows["Channel Statistics"].set_value(f"{img.shape[2] if img.ndim == 3 else 1} channel(s), {img.dtype}")
        self._rows["Entropy"].set_value(f"{entropy:.2f} bits/px")
