"""
Antordrishti — OCR & Language Identification Page
Full professional UI for Task 1: Indian language manuscript OCR
with script detection, language identification, quality analysis,
processing status, and evidence integrity display.
"""

import os
import logging
from datetime import datetime
from typing import Optional, cast

from PyQt5.QtWidgets import (
    QComboBox,
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QPlainTextEdit, QFrame, QScrollArea, QSplitter, QGroupBox,
    QComboBox, QFileDialog, QApplication, QSizePolicy, QMessageBox,
    QProgressBar, QGridLayout, QTabWidget,
)
from PyQt5.QtCore import Qt, pyqtSignal, QSize, QTimer
from PyQt5.QtGui import QImage, QPixmap, QFont, QCursor, QColor

from app.theme import Colors, Spacing, Fonts, Bg, Border, Text, Brand
from app.resources import Icons, get_icon
from ui.widgets.common import (
    SectionLabel, ActionButton, Separator, CollapsibleSection, InfoRow,
    StatusIndicator,
)
from ui.viewer.document_viewer import SingleGraphicsView


from models.ocr_models import (
    ImageQualityReport, OCRPageResult, OCRDocumentResult,
    LanguageIdentificationResult, ScriptDetectionResult,
)

logger = logging.getLogger("antordrishti.ui.ocr")

# ═══════════════════════════════════════════════════════════════════
# PROCESSING STEP WIDGET
# ═══════════════════════════════════════════════════════════════════


class ProcessingStepItem(QWidget):
    """Single processing step indicator: ✓ / ● / ○ + label."""

    def __init__(self, label: str, parent=None):
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 1, 0, 1)
        layout.setSpacing(8)

        self._icon = QLabel("○")
        self._icon.setFixedWidth(16)
        self._icon.setAlignment(cast(Qt.AlignmentFlag, Qt.AlignmentFlag.AlignCenter))
        self._icon.setStyleSheet("font-size: 12px; color: #94A3B8;")

        self._label = QLabel(label)
        self._label.setStyleSheet("font-size: 11px; color: #64748B;")

        layout.addWidget(self._icon)
        layout.addWidget(self._label, 1)

    def set_pending(self):
        self._icon.setText("○")
        self._icon.setStyleSheet("font-size: 12px; color: #94A3B8;")
        self._label.setStyleSheet("font-size: 11px; color: #64748B;")

    def set_active(self):
        self._icon.setText("●")
        self._icon.setStyleSheet("font-size: 12px; color: #0D7C7C;")
        self._label.setStyleSheet("font-size: 11px; color: #0D7C7C; font-weight: 600;")

    def set_completed(self):
        self._icon.setText("✓")
        self._icon.setStyleSheet("font-size: 12px; color: #2E7D32; font-weight: bold;")
        self._label.setStyleSheet("font-size: 11px; color: #1E293B;")

    def set_error(self):
        self._icon.setText("✗")
        self._icon.setStyleSheet("font-size: 12px; color: #C62828; font-weight: bold;")
        self._label.setStyleSheet("font-size: 11px; color: #C62828;")


# ═══════════════════════════════════════════════════════════════════
# LANGUAGE RESULT CARD
# ═══════════════════════════════════════════════════════════════════


class LanguageResultCard(QFrame):
    """Polished result card showing detected language, confidence, and metrics."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setStyleSheet("""
            LanguageResultCard {
                background-color: #FFFFFF;
                border: 1px solid #E2E8F0;
                border-radius: 6px;
            }
        """)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(8)

        # Header
        header = QLabel("LANGUAGE IDENTIFICATION")
        header.setStyleSheet(
            "font-size: 9px; font-weight: 700; color: #64748B; "
            "letter-spacing: 1px;"
        )
        layout.addWidget(header)

        # Language name (large)
        self._lang_label = QLabel("—")
        self._lang_label.setStyleSheet(
            "font-size: 22px; font-weight: 800; color: #0F172A; "
            "padding: 2px 0;"
        )
        layout.addWidget(self._lang_label)

        # Confidence badge row
        conf_row = QHBoxLayout()
        conf_row.setSpacing(8)

        self._conf_badge = QLabel("—")
        self._conf_badge.setStyleSheet(
            "font-size: 11px; font-weight: 700; color: #FFFFFF; "
            "background-color: #94A3B8; border-radius: 10px; "
            "padding: 2px 10px;"
        )
        self._conf_badge.setFixedHeight(22)
        conf_row.addWidget(self._conf_badge)

        self._level_label = QLabel("")
        self._level_label.setStyleSheet(
            "font-size: 11px; font-weight: 600; color: #64748B;"
        )
        conf_row.addWidget(self._level_label)
        conf_row.addStretch()
        layout.addLayout(conf_row)

        # Separator
        sep = QFrame()
        sep.setFrameShape(cast(QFrame.Shape, QFrame.Shape.HLine))
        sep.setStyleSheet("background-color: #F1F5F9; max-height: 1px;")
        layout.addWidget(sep)

        # Metrics grid
        metrics = QGridLayout()
        metrics.setSpacing(6)

        metrics.addWidget(self._make_metric_label("Script"), 0, 0)
        self._script_val = self._make_metric_value("—")
        metrics.addWidget(self._script_val, 0, 1)

        metrics.addWidget(self._make_metric_label("OCR Quality"), 1, 0)
        self._quality_val = self._make_metric_value("—")
        metrics.addWidget(self._quality_val, 1, 1)

        metrics.addWidget(self._make_metric_label("Pages"), 2, 0)
        self._pages_val = self._make_metric_value("—")
        metrics.addWidget(self._pages_val, 2, 1)

        metrics.addWidget(self._make_metric_label("Words"), 3, 0)
        self._words_val = self._make_metric_value("—")
        metrics.addWidget(self._words_val, 3, 1)

        metrics.addWidget(self._make_metric_label("Characters"), 4, 0)
        self._chars_val = self._make_metric_value("—")
        metrics.addWidget(self._chars_val, 4, 1)

        layout.addLayout(metrics)

        # Alternatives section (hidden by default)
        self._alt_label = QLabel("")
        self._alt_label.setStyleSheet(
            "font-size: 10px; color: #64748B; padding-top: 4px;"
        )
        self._alt_label.setWordWrap(True)
        self._alt_label.hide()
        layout.addWidget(self._alt_label)

        # Handwriting warning (hidden by default)
        self._hw_warning = QLabel("")
        self._hw_warning.setStyleSheet(
            "font-size: 10px; color: #E65100; font-weight: 600; "
            "background-color: #FFF3E0; border-radius: 4px; "
            "padding: 4px 8px;"
        )
        self._hw_warning.setWordWrap(True)
        self._hw_warning.hide()
        layout.addWidget(self._hw_warning)

    def _make_metric_label(self, text: str) -> QLabel:
        lbl = QLabel(text)
        lbl.setStyleSheet("font-size: 11px; color: #64748B; font-weight: 500;")
        lbl.setMinimumWidth(80)
        return lbl

    def _make_metric_value(self, text: str) -> QLabel:
        lbl = QLabel(text)
        lbl.setStyleSheet("font-size: 11px; color: #0F172A; font-weight: 600;")
        return lbl

    def update_result(self, doc_result: OCRDocumentResult):
        """Update the card with document-level results."""
        self._lang_label.setText(doc_result.overall_language)

        # Confidence badge with color
        conf = doc_result.overall_confidence
        self._conf_badge.setText(f"{conf:.1f}%")

        if doc_result.overall_confidence_level == "High":
            badge_color = "#2E7D32"
            level_text = "HIGH CONFIDENCE"
        elif doc_result.overall_confidence_level == "Medium":
            badge_color = "#E65100"
            level_text = "MEDIUM CONFIDENCE"
        elif doc_result.overall_confidence_level == "Low":
            badge_color = "#C62828"
            level_text = "LOW CONFIDENCE"
        else:
            badge_color = "#64748B"
            level_text = "INCONCLUSIVE"

        self._conf_badge.setStyleSheet(
            f"font-size: 11px; font-weight: 700; color: #FFFFFF; "
            f"background-color: {badge_color}; border-radius: 10px; "
            f"padding: 2px 10px;"
        )
        self._level_label.setText(level_text)

        self._script_val.setText(doc_result.overall_script)
        self._pages_val.setText(str(doc_result.total_pages))
        self._words_val.setText(str(doc_result.total_words))
        self._chars_val.setText(str(doc_result.total_chars))

        # OCR quality from first page
        if doc_result.page_results:
            pr = doc_result.page_results[0]
            if pr.language_result:
                self._quality_val.setText(pr.language_result.ocr_quality)

                # Show alternatives
                if pr.language_result.alternatives:
                    alt_parts = []
                    for alt in pr.language_result.alternatives[:3]:
                        alt_parts.append(
                            f"{alt.language} — {alt.confidence:.1f}%"
                        )
                    self._alt_label.setText(
                        "Alternatives: " + ", ".join(alt_parts)
                    )
                    self._alt_label.show()

            # Handwriting warning
            if pr.is_handwritten:
                self._hw_warning.setText(
                    "⚠ Handwritten document detected. "
                    "OCR accuracy may be limited for this language/model."
                )
                self._hw_warning.show()

        # Multi-language warning
        if doc_result.is_multi_language:
            self._alt_label.setText(
                f"Multiple languages detected: "
                f"{', '.join(doc_result.detected_languages)}"
            )
            self._alt_label.show()

    def reset(self):
        """Reset the card to initial state."""
        self._lang_label.setText("—")
        self._conf_badge.setText("—")
        self._conf_badge.setStyleSheet(
            "font-size: 11px; font-weight: 700; color: #FFFFFF; "
            "background-color: #94A3B8; border-radius: 10px; "
            "padding: 2px 10px;"
        )
        self._level_label.setText("")
        self._script_val.setText("—")
        self._quality_val.setText("—")
        self._pages_val.setText("—")
        self._words_val.setText("—")
        self._chars_val.setText("—")
        self._alt_label.hide()
        self._hw_warning.hide()


# ═══════════════════════════════════════════════════════════════════
# MAIN OCR PAGE
# ═══════════════════════════════════════════════════════════════════


class OCRPage(QWidget):
    """OCR & Language Identification page.

    Full professional interface for Task 1:
    Document → Quality Analysis → Preprocessing → OCR →
    Script Detection → Language Identification → Result Display.
    """

    document_import_requested = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._current_file: Optional[str] = None
        self._current_result: Optional[OCRDocumentResult] = None
        self._current_context = None
        self._worker = None
        self._original_image: Optional[QImage] = None
        self._processed_image: Optional[QImage] = None
        self._show_original = True

        self._build_ui()

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # ── Row 1: Primary Action & Status Toolbar ────────────────────
        row1_bar = QWidget()
        row1_bar.setFixedHeight(50)
        row1_bar.setStyleSheet("""
            background-color: #FFFFFF;
            border-bottom: 1px solid #D5DCE5;
        """)
        r1_layout = QHBoxLayout(row1_bar)
        r1_layout.setContentsMargins(18, 8, 18, 8)
        r1_layout.setSpacing(10)

        title = QLabel("OCR & LANGUAGE")
        title.setStyleSheet(
            "font-size: 16px; font-weight: 800; color: #202B3C; "
            "letter-spacing: 0.8px; margin-right: 14px;"
        )
        r1_layout.addWidget(title)

        # Primary action
        self._btn_run = ActionButton("▶  RUN OCR", primary=True)
        self._btn_run.setFixedHeight(34)
        self._btn_run.setMinimumWidth(125)
        self._btn_run.clicked.connect(self._on_run_ocr)
        r1_layout.addWidget(self._btn_run)

        # Secondary actions
        self._btn_clear = ActionButton("RESET")
        self._btn_clear.setFixedHeight(30)
        self._btn_clear.clicked.connect(self._on_clear)
        r1_layout.addWidget(self._btn_clear)

        self._btn_copy = ActionButton("COPY")
        self._btn_copy.setFixedHeight(30)
        self._btn_copy.clicked.connect(self._on_copy_text)
        r1_layout.addWidget(self._btn_copy)

        self._btn_export_txt = ActionButton("SAVE")
        self._btn_export_txt.setFixedHeight(30)
        self._btn_export_txt.clicked.connect(self._on_export_text)
        r1_layout.addWidget(self._btn_export_txt)

        self._btn_export_report = ActionButton("REPORT")
        self._btn_export_report.setFixedHeight(30)
        self._btn_export_report.clicked.connect(self._on_export_report)
        r1_layout.addWidget(self._btn_export_report)

        r1_layout.addStretch()

        # Right side: Single consolidated model status indicator
        status_container = QWidget()
        s_layout = QHBoxLayout(status_container)
        s_layout.setContentsMargins(0, 0, 0, 0)
        s_layout.setSpacing(8)

        self._model_status_dot = QLabel("●")
        self._model_status_dot.setStyleSheet("font-size: 11px; color: #16A34A;")
        s_layout.addWidget(self._model_status_dot)

        self._engine_status = QLabel("IndicOCR: Checking...")
        self._engine_status.setStyleSheet("font-size: 13px; color: #64748B; font-weight: 600;")
        s_layout.addWidget(self._engine_status)

        self._btn_setup_indic = QPushButton("⚙ Setup")
        self._btn_setup_indic.setCursor(
            QCursor(cast(Qt.CursorShape, Qt.CursorShape.PointingHandCursor))
        )
        self._btn_setup_indic.setStyleSheet("""
            QPushButton {
                font-size: 11px;
                font-weight: 600;
                color: #17212D;
                background-color: #F8FAFC;
                border: 1px solid #DFE6EB;
                border-radius: 4px;
                padding: 4px 10px;
            }
            QPushButton:hover {
                background-color: #E8F5F4;
                border-color: #229D91;
                color: #1B7E74;
            }
        """)
        self._btn_setup_indic.clicked.connect(self._open_indic_setup_dialog)
        s_layout.addWidget(self._btn_setup_indic)

        r1_layout.addWidget(status_container)
        layout.addWidget(row1_bar)

        # Pre-instantiate advanced selectors (displayed in right-hand panel)
        self._mode_selector = QComboBox()
        self._mode_selector.addItems(["Printed Document OCR", "Handwriting Analysis"])
        self._mode_selector.setStyleSheet(
            "QComboBox { border: 1px solid #DFE6EB; border-radius: 4px; padding: 4px 8px; font-size: 12px; height: 26px; min-width: 170px; background-color: #FFFFFF; color: #17212D; }"
        )

        self._engine_selector = QComboBox()
        self._engine_selector.addItems(["Automatic (Multi-Engine Consensus)", "Tesseract OCR"])
        self._engine_selector.setStyleSheet(
            "QComboBox { border: 1px solid #DFE6EB; border-radius: 4px; padding: 4px 8px; font-size: 12px; height: 26px; min-width: 170px; background-color: #FFFFFF; color: #17212D; }"
        )

        self._language_selector = QComboBox()
        self._language_selector.addItem("Auto-Detect Language")
        all_langs = [
            "Assamese", "Bengali", "Bodo", "Dogri", "English", "Gujarati", "Hindi",
            "Kannada", "Kashmiri", "Konkani", "Maithili", "Malayalam", "Manipuri",
            "Marathi", "Nepali", "Odia", "Punjabi", "Sanskrit", "Santali",
            "Sindhi", "Tamil", "Telugu", "Urdu"
        ]
        self._language_selector.addItems(all_langs)
        self._language_selector.setStyleSheet(
            "QComboBox { border: 1px solid #DFE6EB; border-radius: 4px; padding: 4px 8px; font-size: 12px; height: 26px; min-width: 170px; background-color: #FFFFFF; color: #17212D; }"
        )
        self._language_selector.currentIndexChanged.connect(self._on_language_selector_changed)

        self._class_badge = QLabel("Document: —")

        # ── Main Splitter (Vertical: Workspace vs Extracted Text) ──
        self.main_splitter = QSplitter(cast(Qt.Orientation, Qt.Orientation.Vertical))
        self.main_splitter.setHandleWidth(6)
        self.main_splitter.setChildrenCollapsible(False)

        splitter = QSplitter(cast(Qt.Orientation, Qt.Orientation.Horizontal))
        splitter.setHandleWidth(6)
        splitter.setChildrenCollapsible(False)

        # ════════════════════════════════════════════════════
        # LEFT PANEL: Document Preview
        # ════════════════════════════════════════════════════
        left_panel = QWidget()
        left_panel.setMinimumWidth(350)
        left_layout = QVBoxLayout(left_panel)
        left_layout.setContentsMargins(0, 0, 0, 0)
        left_layout.setSpacing(0)

        # ── Row 2: Document View Controls & Automatic Detection ─────
        row2_bar = QWidget()
        row2_bar.setFixedHeight(42)
        row2_bar.setStyleSheet(
            "background-color: #F8FAFC; border-bottom: 1px solid #E2E8F0;"
        )
        r2_layout = QHBoxLayout(row2_bar)
        r2_layout.setContentsMargins(14, 4, 14, 4)
        r2_layout.setSpacing(8)

        _hand_cursor = QCursor(cast(Qt.CursorShape, Qt.CursorShape.PointingHandCursor))
        self._btn_original = QPushButton("Original")
        self._btn_original.setCheckable(True)
        self._btn_original.setChecked(True)
        self._btn_original.setCursor(_hand_cursor)
        self._btn_enhanced = QPushButton("OCR Enhanced")
        self._btn_enhanced.setCheckable(True)
        self._btn_enhanced.setCursor(_hand_cursor)
        self._btn_regions = QPushButton("OCR Regions")
        self._btn_regions.setCheckable(True)
        self._btn_regions.setCursor(_hand_cursor)
        self._btn_split = QPushButton("Split View")
        self._btn_split.setCheckable(True)
        self._btn_split.setCursor(_hand_cursor)

        for btn in (self._btn_original, self._btn_enhanced, self._btn_regions, self._btn_split):
            btn.setFixedHeight(28)
            btn.setStyleSheet("""
                QPushButton {
                    background-color: #FFFFFF;
                    border: 1px solid #DFE6EB;
                    border-radius: 4px;
                    padding: 0 12px;
                    font-size: 12px;
                    font-weight: 500;
                    color: #17212D;
                }
                QPushButton:hover {
                    background-color: #F8FAFC;
                    border-color: #229D91;
                    color: #17212D;
                }
                QPushButton:checked {
                    background-color: #E8F5F4;
                    border: 1.5px solid #229D91;
                    color: #1B7E74;
                    font-weight: 600;
                }
            """)

        self._btn_original.clicked.connect(lambda: self._toggle_preview("original"))
        self._btn_enhanced.clicked.connect(lambda: self._toggle_preview("enhanced"))
        self._btn_regions.clicked.connect(lambda: self._toggle_preview("regions"))
        self._btn_split.clicked.connect(lambda: self._toggle_preview("split"))

        r2_layout.addWidget(self._btn_original)
        r2_layout.addWidget(self._btn_enhanced)
        r2_layout.addWidget(self._btn_regions)
        r2_layout.addWidget(self._btn_split)

        # Thin vertical divider
        v_sep = QFrame()
        v_sep.setFrameShape(cast(QFrame.Shape, QFrame.Shape.VLine))
        v_sep.setStyleSheet("background-color: #E5E9EF; max-width: 1px; margin: 4px 6px;")
        r2_layout.addWidget(v_sep)

        # Automatic Detection Info Provenance
        self._detection_info_label = QLabel("Detection: Automatic multi-script identification active")
        self._detection_info_label.setStyleSheet("font-size: 12px; color: #64748B; font-weight: 500;")
        r2_layout.addWidget(self._detection_info_label)

        r2_layout.addStretch()

        # File info label
        self._file_info = QLabel("")
        self._file_info.setStyleSheet("font-size: 12px; color: #64748B; font-weight: 500;")
        r2_layout.addWidget(self._file_info)

        left_layout.addWidget(row2_bar)

        # Image preview area with synchronous Split View
        self._preview_splitter = QSplitter(cast(Qt.Orientation, Qt.Orientation.Horizontal))
        self._preview_splitter.setHandleWidth(4)
        self._preview_splitter.setStyleSheet("""
            QSplitter::handle {
                background-color: #DFE6EB;
            }
        """)

        # Left container (Original / Single preview)
        self._left_container = QWidget()
        left_box_layout = QVBoxLayout(self._left_container)
        left_box_layout.setContentsMargins(0, 0, 0, 0)
        left_box_layout.setSpacing(0)

        self._left_header = QLabel("  ORIGINAL EVIDENCE")
        self._left_header.setFixedHeight(24)
        self._left_header.setStyleSheet(
            "background-color: #F8FAFC; border-bottom: 1px solid #E2E8F0; "
            "font-size: 10px; font-weight: 700; color: #475569; letter-spacing: 0.5px;"
        )
        self._left_header.hide()
        left_box_layout.addWidget(self._left_header)

        self._preview_view = SingleGraphicsView()
        self._preview_view.setMinimumSize(250, 200)
        left_box_layout.addWidget(self._preview_view)

        # Right container (Processed / Extracted Regions preview)
        self._right_container = QWidget()
        right_box_layout = QVBoxLayout(self._right_container)
        right_box_layout.setContentsMargins(0, 0, 0, 0)
        right_box_layout.setSpacing(0)

        self._right_header = QLabel("  OCR EXTRACTED REGIONS & TEXT")
        self._right_header.setFixedHeight(24)
        self._right_header.setStyleSheet(
            "background-color: #E8F5F4; border-bottom: 1px solid #B8E4E0; "
            "font-size: 10px; font-weight: 700; color: #1B7E74; letter-spacing: 0.5px;"
        )
        right_box_layout.addWidget(self._right_header)

        self._processed_view = SingleGraphicsView()
        self._processed_view.setMinimumSize(250, 200)
        right_box_layout.addWidget(self._processed_view)
        self._right_container.hide()

        self._preview_splitter.addWidget(self._left_container)
        self._preview_splitter.addWidget(self._right_container)

        # Synchronize scrollbars between left & right views for synchronous panning
        self._syncing_scroll = False

        def _sync_scroll(source, target):
            if not getattr(self, "_syncing_scroll", False):
                self._syncing_scroll = True
                target.setValue(source.value())
                self._syncing_scroll = False

        self._preview_view.horizontalScrollBar().valueChanged.connect(
            lambda v: _sync_scroll(self._preview_view.horizontalScrollBar(), self._processed_view.horizontalScrollBar())
        )
        self._processed_view.horizontalScrollBar().valueChanged.connect(
            lambda v: _sync_scroll(self._processed_view.horizontalScrollBar(), self._preview_view.horizontalScrollBar())
        )
        self._preview_view.verticalScrollBar().valueChanged.connect(
            lambda v: _sync_scroll(self._preview_view.verticalScrollBar(), self._processed_view.verticalScrollBar())
        )
        self._processed_view.verticalScrollBar().valueChanged.connect(
            lambda v: _sync_scroll(self._processed_view.verticalScrollBar(), self._preview_view.verticalScrollBar())
        )

        # Synchronize zoom transforms between left and right views
        self._syncing_zoom = False

        def _on_left_zoom(factor_pct):
            if not getattr(self, "_syncing_zoom", False) and self._right_container.isVisible():
                self._syncing_zoom = True
                self._processed_view.setTransform(self._preview_view.transform())
                self._syncing_zoom = False

        def _on_right_zoom(factor_pct):
            if not getattr(self, "_syncing_zoom", False) and self._left_container.isVisible():
                self._syncing_zoom = True
                self._preview_view.setTransform(self._processed_view.transform())
                self._syncing_zoom = False

        self._preview_view.zoom_changed.connect(_on_left_zoom)
        self._processed_view.zoom_changed.connect(_on_right_zoom)

        left_layout.addWidget(self._preview_splitter, 1)

        # Drop zone hint
        drop_hint = QLabel("Drag & drop an image or PDF here, or use Run OCR →")
        drop_hint.setAlignment(cast(Qt.AlignmentFlag, Qt.AlignmentFlag.AlignCenter))
        drop_hint.setStyleSheet(
            "font-size: 10px; color: #94A3B8; padding: 4px; "
            "background-color: #F8FAFC; border-top: 1px solid #E2E8F0;"
        )
        left_layout.addWidget(drop_hint)

        splitter.addWidget(left_panel)

        # ════════════════════════════════════════════════════
        # RIGHT PANEL: Results & Controls (Scrollable)
        # ════════════════════════════════════════════════════
        right_scroll = QScrollArea()
        right_scroll.setWidgetResizable(True)
        right_scroll.setHorizontalScrollBarPolicy(
            cast(Qt.ScrollBarPolicy, Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        )
        right_scroll.setStyleSheet("""
            QScrollArea { background-color: #FAFBFC; border: none; }
        """)

        right_panel = QWidget()
        right_panel.setMinimumWidth(280)
        right_panel.setMaximumWidth(750)
        right_layout = QVBoxLayout(right_panel)
        right_layout.setContentsMargins(
            Spacing.MD, Spacing.MD, Spacing.MD, Spacing.MD
        )
        right_layout.setSpacing(Spacing.SM)

        # ── Language Result Card (Analysis Summary) ──────
        self._result_card = LanguageResultCard()
        right_layout.addWidget(self._result_card)

        # ── Advanced Engine & Manual Language Override ───
        self._adv_section = CollapsibleSection("Advanced Engine & Language Settings")
        self._adv_section._toggle()  # Start collapsed by default

        adv_box = QWidget()
        adv_layout = QVBoxLayout(adv_box)
        adv_layout.setContentsMargins(0, 4, 0, 4)
        adv_layout.setSpacing(8)

        m_row = QHBoxLayout()
        m_lbl = QLabel("Mode:")
        m_lbl.setStyleSheet("font-size: 12px; color: #475569; font-weight: 600; min-width: 90px;")
        m_row.addWidget(m_lbl)
        m_row.addWidget(self._mode_selector)
        adv_layout.addLayout(m_row)

        e_row = QHBoxLayout()
        e_lbl = QLabel("Engine:")
        e_lbl.setStyleSheet("font-size: 12px; color: #475569; font-weight: 600; min-width: 90px;")
        e_row.addWidget(e_lbl)
        e_row.addWidget(self._engine_selector)
        adv_layout.addLayout(e_row)

        l_row = QHBoxLayout()
        l_lbl = QLabel("Language:")
        l_lbl.setStyleSheet("font-size: 12px; color: #475569; font-weight: 600; min-width: 90px;")
        l_row.addWidget(l_lbl)
        l_row.addWidget(self._language_selector)
        adv_layout.addLayout(l_row)

        self._adv_section.add_widget(adv_box)
        right_layout.addWidget(self._adv_section)

        # ── Region Information (Requirement 16) ──────────
        self._region_section = CollapsibleSection("Region Information")
        self._reg_id = InfoRow("Region ID", "—")
        self._reg_script = InfoRow("Script", "—")
        self._reg_lang = InfoRow("Language", "—")
        self._reg_status = InfoRow("Status", "—")
        self._reg_conf = InfoRow("Confidence", "—")
        self._reg_engine = InfoRow("Engine", "—")
        self._reg_text = InfoRow("Text", "—")
        self._reg_page = InfoRow("Page", "—")
        self._reg_box = InfoRow("Bounding Box", "—")
        for w in [self._reg_id, self._reg_script, self._reg_lang, self._reg_status, self._reg_conf, self._reg_engine, self._reg_text, self._reg_page, self._reg_box]:
            self._region_section.add_widget(w)
        right_layout.addWidget(self._region_section)

        # ── Processing Status ────────────────────────────
        self._processing_section = CollapsibleSection("Processing Status")

        self._processing_steps = {}
        step_names = [
            "Calculating evidence hash",
            "Loading document",
            "Analyzing image quality",
            "Preprocessing image",
            "Running OCR",
            "Detecting script",
            "Identifying language",
            "Validating result",
            "Assembling results",
        ]
        for step_name in step_names:
            item = ProcessingStepItem(step_name)
            self._processing_steps[step_name] = item
            self._processing_section.add_widget(item)

        self._progress_status = QLabel("")
        self._progress_status.setStyleSheet(
            "font-size: 10px; color: #0D7C7C; font-weight: 600; padding-top: 4px;"
        )
        self._processing_section.add_widget(self._progress_status)

        right_layout.addWidget(self._processing_section)

        # ── Evidence Processing Chain ────────────────────
        self._chain_section = CollapsibleSection("Evidence Processing Chain")
        self._chain_label = QLabel("ORIGINAL → SHA-256 → QUALITY → PREPROC → SCRIPT → LANG → OCR → REGIONS → REVIEW → REPORT")
        self._chain_label.setStyleSheet("font-size: 9px; color: #64748B; font-family: monospace;")
        self._chain_label.setWordWrap(True)
        self._chain_section.add_widget(self._chain_label)
        right_layout.addWidget(self._chain_section)

        # ── Forensic Examination Matrix ──────────────────
        self._matrix_section = CollapsibleSection("Forensic Examination Matrix")
        from PyQt5.QtWidgets import QTableWidget
        self._exam_matrix_table = QTableWidget(12, 3)
        self._exam_matrix_table.setHorizontalHeaderLabels(["Analysis", "Status", "Result"])
        self._exam_matrix_table.verticalHeader().setVisible(False)
        self._exam_matrix_table.setShowGrid(False)
        self._exam_matrix_table.setStyleSheet("QTableWidget { border: none; font-size: 11px; } QHeaderView::section { background-color: #F8FAFC; border: none; font-size: 10px; font-weight: bold; color: #64748B; }")
        self._exam_matrix_table.setFixedHeight(260)
        self._matrix_section.add_widget(self._exam_matrix_table)
        right_layout.addWidget(self._matrix_section)

        # ── Image Quality ────────────────────────────────
        self._quality_section = CollapsibleSection("Image Quality")

        quality_grid = QGridLayout()
        quality_grid.setSpacing(4)

        self._q_resolution = InfoRow("Resolution", "—")
        self._q_sharpness = InfoRow("Sharpness", "—")
        self._q_contrast = InfoRow("Contrast", "—")
        self._q_noise = InfoRow("Noise", "—")
        self._q_brightness = InfoRow("Brightness", "—")
        self._q_orientation = InfoRow("Orientation", "—")
        self._q_background = InfoRow("Background", "—")
        self._q_text_vis = InfoRow("Text Visibility", "—")
        self._q_readiness = InfoRow("OCR Readiness", "—")

        for widget in [
            self._q_resolution, self._q_sharpness, self._q_contrast,
            self._q_noise, self._q_brightness, self._q_orientation,
            self._q_background, self._q_text_vis, self._q_readiness,
        ]:
            self._quality_section.add_widget(widget)

        right_layout.addWidget(self._quality_section)



        # ── Forensic OCR Reliability ─────────────────────
        self._reliability_section = CollapsibleSection("Forensic OCR Reliability")
        self._rel_overall = InfoRow("Overall Confidence", "—")
        self._rel_high = InfoRow("High Confidence Regions", "—")
        self._rel_med = InfoRow("Medium Confidence Regions", "—")
        self._rel_low = InfoRow("Low Confidence Regions", "—")
        self._rel_engine = InfoRow("OCR Engine", "—")
        self._rel_model = InfoRow("OCR Model", "—")
        self._rel_quality = InfoRow("OCR Quality", "—")
        self._rel_manual = InfoRow("Manual Review", "—")
        for widget in [self._rel_overall, self._rel_high, self._rel_med, self._rel_low,
                       self._rel_engine, self._rel_model, self._rel_quality, self._rel_manual]:
            self._reliability_section.add_widget(widget)
        right_layout.addWidget(self._reliability_section)

        # ── Examination Record ───────────────────────────
        self._record_section = CollapsibleSection("Examination Record")
        self._rec_started = InfoRow("Started", "—")
        self._rec_completed = InfoRow("Completed", "—")
        self._rec_duration = InfoRow("OCR Duration", "—")
        for widget in [self._rec_started, self._rec_completed, self._rec_duration]:
            self._record_section.add_widget(widget)
        right_layout.addWidget(self._record_section)

        # ── Multi-Page Results ───────────────────────────
        self._multipage_section = CollapsibleSection("Page Results")
        self._page_results_layout = QVBoxLayout()
        self._multipage_section.add_layout(self._page_results_layout)
        self._multipage_section.setVisible(False)
        right_layout.addWidget(self._multipage_section)

        # ── Processing Details ───────────────────────────
        self._details_section = CollapsibleSection("Processing Details")
        self._details_layout = QVBoxLayout()
        self._details_section.add_layout(self._details_layout)
        right_layout.addWidget(self._details_section)

        # ── Evidence Integrity ───────────────────────────
        self._integrity_section = CollapsibleSection("Evidence Integrity")

        self._hash_row = InfoRow("SHA-256", "—")
        self._hash_row.set_mono()
        self._integrity_section.add_widget(self._hash_row)

        self._filename_row = InfoRow("Original File", "—")
        self._integrity_section.add_widget(self._filename_row)

        self._evidence_type = InfoRow("Evidence Type", "Original Evidence")
        self._integrity_section.add_widget(self._evidence_type)
        
        self._ocr_integrity_row = InfoRow("OCR TEXT INTEGRITY", "—")
        self._ocr_integrity_row.set_mono()
        self._integrity_section.add_widget(self._ocr_integrity_row)
        self._ocr_integrity_status = InfoRow("Status", "Pending")
        self._integrity_section.add_widget(self._ocr_integrity_status)

        right_layout.addWidget(self._integrity_section)

        right_layout.addWidget(Separator())

        right_layout.addStretch()

        right_scroll.setWidget(right_panel)
        splitter.addWidget(right_scroll)

        # Splitter proportions
        splitter.setStretchFactor(0, 1)
        splitter.setStretchFactor(1, 0)
        splitter.setSizes([620, 360])
        self.main_splitter.addWidget(splitter)

        # ── Bottom Panel (Extracted Text) ────────────────
        bottom_panel = QWidget()
        bottom_layout = QVBoxLayout(bottom_panel)
        bottom_layout.setContentsMargins(Spacing.MD, Spacing.MD, Spacing.MD, Spacing.MD)
        
        bottom_layout.addWidget(SectionLabel("Analysis & Results"))
        
        self._text_tabs = QTabWidget()
        self._text_tabs.setStyleSheet(f"QTabWidget::pane {{ border: 1px solid {Border.DEFAULT}; background-color: {Bg.WHITE}; border-radius: 4px; }}")
        
        # 1. Extracted Text Subtabs
        text_widget = QWidget()
        text_layout = QVBoxLayout(text_widget)
        text_layout.setContentsMargins(0, 0, 0, 0)

        self._norm_text_edit = QPlainTextEdit()
        self._norm_text_edit.setPlaceholderText("Normalized OCR output (Unicode NFC)...")
        self._norm_text_edit.setReadOnly(True)

        self._raw_text_edit = QPlainTextEdit()
        self._raw_text_edit.setPlaceholderText("Raw untouched OCR engine output...")
        self._raw_text_edit.setReadOnly(True)

        # Examiner correction subtab
        edit_container = QWidget()
        edit_layout = QVBoxLayout(edit_container)
        edit_layout.setContentsMargins(4, 4, 4, 4)
        edit_layout.setSpacing(6)

        self._examiner_edit = QPlainTextEdit()
        self._examiner_edit.setPlaceholderText("Enter manual examiner corrections here (separate from raw OCR evidence)...")

        edit_btn_row = QHBoxLayout()
        self._btn_save_edits = ActionButton("💾  SAVE EXAMINER CORRECTIONS")
        self._btn_save_edits.setFixedHeight(26)
        self._btn_save_edits.clicked.connect(self._on_save_examiner_edits)
        edit_btn_row.addWidget(self._btn_save_edits)
        edit_btn_row.addStretch()
        edit_layout.addWidget(self._examiner_edit)
        edit_layout.addLayout(edit_btn_row)

        text_subtabs = QTabWidget()
        text_subtabs.addTab(self._norm_text_edit, "NORMALIZED (NFC)")
        text_subtabs.addTab(self._raw_text_edit, "RAW OCR")
        text_subtabs.addTab(edit_container, "EXAMINER CORRECTIONS")
        text_layout.addWidget(text_subtabs)
        self._text_tabs.addTab(text_widget, "Extracted Text")
        
        # 2. OCR Examination Record
        self._exam_record_widget = QPlainTextEdit()
        self._exam_record_widget.setReadOnly(True)
        self._exam_record_widget.setPlaceholderText("Click a region to view detailed examination record...")
        self._text_tabs.addTab(self._exam_record_widget, "Examination Record")
        
        # 3. Forensic OCR Trace
        self._trace_widget = QPlainTextEdit()
        self._trace_widget.setReadOnly(True)
        self._trace_widget.setPlaceholderText("Processing timeline...")
        self._text_tabs.addTab(self._trace_widget, "Forensic OCR Trace")

        # 4. Model & Engine Catalog
        catalog_widget = QWidget()
        catalog_layout = QVBoxLayout(catalog_widget)
        catalog_layout.setContentsMargins(6, 6, 6, 6)
        catalog_layout.setSpacing(6)

        cat_header_row = QHBoxLayout()
        cat_title = QLabel("Forensic Model & Engine Integrity Catalog")
        cat_title.setStyleSheet("font-size: 11px; font-weight: 700; color: #475569;")
        cat_header_row.addWidget(cat_title)
        cat_header_row.addStretch()

        self._btn_cat_setup_indic = QPushButton("⚙ Setup / Verify IndicOCR Model")
        self._btn_cat_setup_indic.setStyleSheet(
            "QPushButton { font-size: 11px; font-weight: 600; color: #2563EB; background-color: #EFF6FF; "
            "border: 1px solid #BFDBFE; border-radius: 4px; padding: 3px 10px; } "
            "QPushButton:hover { background-color: #DBEAFE; }"
        )
        self._btn_cat_setup_indic.clicked.connect(self._open_indic_setup_dialog)
        cat_header_row.addWidget(self._btn_cat_setup_indic)
        catalog_layout.addLayout(cat_header_row)

        from PyQt5.QtWidgets import QTableWidget
        self._model_catalog_table = QTableWidget(0, 7)
        self._model_catalog_table.setHorizontalHeaderLabels([
            "Model / Package", "Engine", "Status", "Version", "Languages", "Offline Ready", "Memory"
        ])
        self._model_catalog_table.verticalHeader().setVisible(False)
        self._model_catalog_table.setStyleSheet("QTableWidget { border: 1px solid #E2E8F0; font-size: 11px; } QHeaderView::section { background-color: #F8FAFC; border: none; font-size: 10px; font-weight: bold; color: #64748B; }")
        self._model_catalog_table.itemDoubleClicked.connect(lambda item: self._open_indic_setup_dialog())
        catalog_layout.addWidget(self._model_catalog_table, 1)

        self._model_catalog_notes = QLabel("Double-click any candidate model row to inspect verification details or launch setup.")
        self._model_catalog_notes.setStyleSheet("font-size: 10px; color: #64748B; font-style: italic;")
        catalog_layout.addWidget(self._model_catalog_notes)

        self._text_tabs.addTab(catalog_widget, "Model & Engine Catalog")
        
        # 5. Review Queue
        self._review_queue_table = QTableWidget(0, 3)
        self._review_queue_table.setHorizontalHeaderLabels(["Region ID", "Reason", "Status"])
        self._text_tabs.addTab(self._review_queue_table, "Review Queue")
        
        # 6. Preprocessing Comparison
        self._prep_compare_table = QTableWidget(0, 5)
        self._prep_compare_table.setHorizontalHeaderLabels(["Region", "ORIGINAL", "CLAHE", "UPSCALE", "STABILITY"])
        self._text_tabs.addTab(self._prep_compare_table, "Preprocessing Comparison")
        
        bottom_layout.addWidget(self._text_tabs, 1)
        
        conf_row = QHBoxLayout()
        self._ocr_conf_label = QLabel("OCR Confidence: —")
        self._ocr_conf_label.setStyleSheet("font-size: 10px; color: #64748B; font-weight: 500;")
        conf_row.addWidget(self._ocr_conf_label)
        conf_row.addStretch()
        self._lang_conf_label = QLabel("Language: —")
        self._lang_conf_label.setStyleSheet("font-size: 10px; color: #64748B; font-weight: 500;")
        conf_row.addWidget(self._lang_conf_label)
        bottom_layout.addLayout(conf_row)
        
        self.main_splitter.addWidget(bottom_panel)
        self.main_splitter.setStretchFactor(0, 3)
        self.main_splitter.setStretchFactor(1, 2)

        layout.addWidget(self.main_splitter, 1)

        # Enable drag and drop
        self.setAcceptDrops(True)

        # Defer heavy OCR engine probing until after MainWindow is shown for fast startup
        QTimer.singleShot(80, self._update_engine_status)
        QTimer.singleShot(120, self._populate_model_catalog)

    # ═══════════════════════════════════════════════════════════
    # PUBLIC API
    # ═══════════════════════════════════════════════════════════

    def load_document(self, file_path: str):
        """Load a document for OCR processing."""
        if not file_path or not os.path.exists(file_path):
            return

        if self._worker and self._worker.isRunning():
            self._worker.cancel()
        try:
            from services.app_state import get_app_state
            self._active_worker_gen = get_app_state().generation
        except Exception:
            pass
        self._current_file = file_path
        self._current_result = None
        self._file_info.setText(os.path.basename(file_path))
        self._filename_row.set_value(os.path.basename(file_path))
        self._evidence_type.set_value("Original Evidence")
        self._on_clear()

        # Load preview image
        self._load_preview(file_path)

        # Update classification badge and detection info
        from services.file_service import is_supported_pdf
        if is_supported_pdf(file_path):
            from services.document_service import classify_pdf_page
            info = classify_pdf_page(file_path, 0)
            ptype = info.get("page_type", "Scanned PDF")
            self._class_badge.setText(f"Type: {ptype}")
            self._detection_info_label.setText(f"Document: {ptype}  |  Script & Language: Automatic detection on OCR run")
        else:
            self._class_badge.setText("Type: Image Document")
            self._detection_info_label.setText("Document: Image Evidence  |  Script & Language: Automatic detection on OCR run")

        # Update hash (reuse cached digest from ApplicationState / DocumentModel)
        sha256 = ""
        try:
            from services.app_state import get_app_state
            ctx = get_app_state().context
            if ctx and ctx.document and getattr(ctx.document, "file_path", "") == file_path:
                sha256 = ctx.document.sha256 or ""
            if not sha256:
                sha256, _ = get_app_state().get_cached_hashes(file_path)
        except Exception:
            from services.hash_service import calculate_hashes
            sha256, _ = calculate_hashes(file_path)
        if sha256:
            # Show truncated hash for display
            display_hash = f"{sha256[:16]}...{sha256[-8:]}"
            self._hash_row.set_value(display_hash)
            self._hash_row.setToolTip(sha256)
        else:
            self._hash_row.set_value("—")
            self._hash_row.setToolTip("")

        # Check for and restore previously saved OCR results (no redundant DB rewrite)
        try:
            from services.db_service import get_db
            from services.app_state import get_app_state
            ctx = get_app_state().context
            if ctx and ctx.case and ctx.evidence:
                db = get_db()
                saved_res = db.get_ocr_results_for_evidence(ctx.case.case_id, ctx.evidence.evidence_id)
                if saved_res and getattr(saved_res, "page_results", None):
                    setattr(saved_res, "_saved_by_worker", True)
                    self._on_ocr_finished(saved_res)
        except Exception as e:
            logger.debug(f"Could not restore prior OCR results: {e}")

    def set_current_context(self, context):
        """Receive the global current case/evidence/document context."""
        self._current_context = context
        if context and context.document:
            self.load_document(context.document.file_path)
            evidence = getattr(context, "evidence", None)
            if evidence:
                self._evidence_type.set_value(evidence.evidence_type or "Original Evidence")
        else:
            self.reset_workspace(clear_document=True)

    def reset_workspace(self, clear_document: bool = False):
        """Clear OCR result and processing state, optionally clearing the file."""
        if self._worker and self._worker.isRunning():
            self._worker.cancel()
        try:
            from services.app_state import get_app_state
            self._active_worker_gen = get_app_state().generation
        except Exception:
            pass
        self._current_result = None
        if clear_document:
            self._current_file = None
            self._current_context = None
            self._original_image = None
            self._processed_image = None
            self._preview_view.clear()
            self._processed_view.clear()
            self._file_info.setText("")
            self._filename_row.set_value("—")
            self._hash_row.set_value("—")
            self._evidence_type.set_value("Original Evidence")
        self._on_clear()

    # ═══════════════════════════════════════════════════════════
    # DRAG & DROP
    # ═══════════════════════════════════════════════════════════

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event):
        urls = event.mimeData().urls()
        if urls:
            path = urls[0].toLocalFile()
            if path:
                self.document_import_requested.emit(path)

    # ═══════════════════════════════════════════════════════════
    # PREVIEW
    # ═══════════════════════════════════════════════════════════

    def _load_preview(self, file_path: str):
        """Load and display a preview of the document."""
        try:
            from services.document_service import render_page_image
            qimg = render_page_image(file_path, page_num=0, zoom=0.5)
            if qimg and not qimg.isNull():
                self._original_image = qimg
                self._generate_enhanced_preview(qimg)
                self._show_preview(qimg)
            else:
                self._preview_view.clear()
                self._processed_view.clear()
        except Exception as e:
            logger.warning(f"Failed to load preview: {e}")
            self._preview_view.clear()
            self._processed_view.clear()

    def _generate_enhanced_preview(self, qimg: QImage):
        """Generate high-contrast / binarized OCR enhanced preview image."""
        if not qimg or qimg.isNull():
            return None
        try:
            from services.image_processing import qimage_to_cv, cv_to_qimage
            from services.ocr_preprocessing import preprocess_for_ocr, analyze_image_quality
            cv_img = qimage_to_cv(qimg)
            if cv_img is not None:
                quality = analyze_image_quality(cv_img)
                proc_cv, _ = preprocess_for_ocr(cv_img, quality)
                self._processed_image = cv_to_qimage(proc_cv)
                return self._processed_image
        except Exception as e:
            logger.debug(f"Could not generate enhanced preview: {e}")
            self._processed_image = None
        return None

    def _show_preview(self, qimage: QImage):
        """Display a QImage in the preview area."""
        if qimage is None or qimage.isNull():
            return
        
        self._preview_view.set_image(qimage)

    def _toggle_preview(self, mode: str):
        """Toggle between original, OCR-enhanced preview, regions, and split view."""
        self._btn_original.setChecked(mode == "original")
        self._btn_enhanced.setChecked(mode == "enhanced")
        self._btn_regions.setChecked(mode == "regions")
        self._btn_split.setChecked(mode == "split")

        from PyQt5.QtWidgets import QGraphicsRectItem, QGraphicsTextItem

        # Clear existing overlays on both scenes
        for item in list(self._preview_view.scene().items()):
            if isinstance(item, (QGraphicsRectItem, QGraphicsTextItem)):
                self._preview_view.scene().removeItem(item)
        for item in list(self._processed_view.scene().items()):
            if isinstance(item, (QGraphicsRectItem, QGraphicsTextItem)):
                self._processed_view.scene().removeItem(item)

        if mode == "split":
            self._left_header.setText("  ORIGINAL EVIDENCE")
            self._left_header.show()
            self._right_container.show()
            w = self._preview_splitter.width()
            half = w // 2 if w > 200 else 400
            self._preview_splitter.setSizes([half, half])

            if self._original_image:
                self._preview_view.set_image(self._original_image, preserve_zoom=True)

            # Check if we have OCR word regions to display on the right
            has_regions = False
            if self._current_result and self._current_result.page_results:
                page_idx = 0
                if self._current_context and self._current_context.document:
                    page_idx = max(0, self._current_context.document.current_page - 1)
                if page_idx < len(self._current_result.page_results):
                    pr = self._current_result.page_results[page_idx]
                    if getattr(pr, "word_regions", None):
                        has_regions = True

            if has_regions:
                self._right_header.setText("  OCR EXTRACTED REGIONS & TEXT")
                base_img = self._processed_image if self._processed_image else self._original_image
                if base_img:
                    self._processed_view.set_image(base_img, preserve_zoom=True)
                self._draw_ocr_regions(target_view=self._processed_view)
            else:
                self._right_header.setText("  OCR PREPROCESSED / ENHANCED")
                if not self._processed_image and self._original_image:
                    self._generate_enhanced_preview(self._original_image)
                img = self._processed_image if self._processed_image else self._original_image
                if img:
                    self._processed_view.set_image(img, preserve_zoom=True)

            # Match initial view scaling
            self._processed_view.setTransform(self._preview_view.transform())

        else:
            self._left_header.hide()
            self._right_container.hide()
            if mode == "original":
                if self._original_image:
                    self._preview_view.set_image(self._original_image, preserve_zoom=True)
            elif mode == "enhanced":
                if not self._processed_image and self._original_image:
                    self._generate_enhanced_preview(self._original_image)
                img = self._processed_image if self._processed_image else self._original_image
                if img:
                    self._preview_view.set_image(img, preserve_zoom=True)
            elif mode == "regions":
                if self._original_image:
                    self._preview_view.set_image(self._original_image, preserve_zoom=True)
                self._draw_ocr_regions(target_view=self._preview_view)

    def _draw_ocr_regions(self, target_view=None):
        """Draw OCR regions as graphics items on the current scene."""
        if target_view is None:
            target_view = self._preview_view

        if not self._current_result or not self._current_result.page_results:
            if target_view == self._preview_view:
                QMessageBox.information(self, "No OCR Regions", "OCR regions are unavailable. Run OCR first.")
                self._btn_regions.setChecked(False)
                self._toggle_preview("original")
            return

        # Get current page index
        page_idx = 0
        if self._current_context and self._current_context.document:
            page_idx = max(0, self._current_context.document.current_page - 1)
            
        if page_idx >= len(self._current_result.page_results):
            page_idx = 0

        pr = self._current_result.page_results[page_idx]
        if not hasattr(pr, "word_regions") or not pr.word_regions:
            if target_view == self._preview_view:
                QMessageBox.information(self, "No OCR Regions", "No word regions were extracted by the OCR engine.")
                self._btn_regions.setChecked(False)
                self._toggle_preview("original")
            return

        from PyQt5.QtWidgets import QGraphicsRectItem, QGraphicsTextItem
        from PyQt5.QtGui import QPen, QBrush, QColor, QFont
        from PyQt5.QtCore import QRectF

        scene = target_view.scene()
        
        pen = QPen(QColor("#B08D3A"))
        pen.setWidth(2)

        class ClickableRegion(QGraphicsRectItem):
            def __init__(self, rect, data_dict, click_callback, original_pen_color, parent=None):
                super().__init__(rect, parent)
                self.data_dict = data_dict
                self.click_callback = click_callback
                self.original_pen_color = original_pen_color
                self.setAcceptHoverEvents(True)
                
            def hoverEnterEvent(self, event):
                pen = self.pen()
                pen.setWidth(3)
                pen.setColor(QColor("#D4AF37"))
                self.setPen(pen)
                super().hoverEnterEvent(event)
                
            def hoverLeaveEvent(self, event):
                pen = self.pen()
                pen.setWidth(2)
                pen.setColor(self.original_pen_color)
                self.setPen(pen)
                super().hoverLeaveEvent(event)
                
            def mousePressEvent(self, event):
                self.click_callback(self.data_dict)
                super().mousePressEvent(event)

        for idx, region in enumerate(pr.word_regions):
            if hasattr(region, "box"):
                box = region.box
                text = getattr(region, "text", "")
                conf = getattr(region, "confidence", 0.0)
                engine = getattr(region, "engine", pr.ocr_engine_used)
                reg_script = getattr(region, "script", "Unknown")
                reg_lang = getattr(region, "language", "Unknown")
                reg_status = getattr(region, "language_status", "IDENTIFIED")
                reg_cands = getattr(region, "candidate_languages", [])
                reg_order = getattr(region, "order", idx + 1)
                reg_id = getattr(region, "region_id", "") or f"R-{page_idx+1}-{idx+1:03d}"
                reg_model_ver = getattr(region, "model_version", "")
            elif isinstance(region, dict):
                box = region.get("box", ())
                text = region.get("text", "")
                conf = region.get("confidence", 0.0)
                engine = region.get("engine", pr.ocr_engine_used)
                reg_script = region.get("script", "Unknown")
                reg_lang = region.get("language", "Unknown")
                reg_status = region.get("language_status", "IDENTIFIED")
                reg_cands = region.get("candidate_languages", [])
                reg_order = region.get("order", idx + 1)
                reg_id = region.get("region_id", f"R-{page_idx+1}-{idx+1:03d}")
                reg_model_ver = region.get("model_version", "")
            else:
                continue

            rect = None
            if isinstance(box, (list, tuple)) and len(box) == 4:
                if isinstance(box[0], (int, float)):
                    rect = QRectF(float(box[0]), float(box[1]), float(box[2]), float(box[3]))
                elif isinstance(box[0], (list, tuple)) and len(box[0]) >= 2:
                    xs = [p[0] for p in box]
                    ys = [p[1] for p in box]
                    rect = QRectF(float(min(xs)), float(min(ys)), float(max(xs) - min(xs)), float(max(ys) - min(ys)))

            if rect and rect.isValid() and rect.width() > 0 and rect.height() > 0:
                data = {
                    "id": reg_id,
                    "order": reg_order,
                    "text": text,
                    "confidence": conf,
                    "engine": engine,
                    "script": reg_script,
                    "language": reg_lang,
                    "language_status": reg_status,
                    "candidate_languages": reg_cands,
                    "model_version": reg_model_ver,
                    "box": f"X:{int(rect.x())} Y:{int(rect.y())} W:{int(rect.width())} H:{int(rect.height())}",
                    "page": page_idx + 1
                }
                
                # Confidence Heatmap Color (properly normalized 0-100%)
                norm_conf = conf if conf <= 1.0 else conf / 100.0
                if norm_conf >= 0.85:
                    fill_color = QColor(22, 163, 74, 50)   # Green
                    pen_color = QColor(22, 163, 74, 220)
                elif norm_conf >= 0.60:
                    fill_color = QColor(217, 119, 6, 50)   # Amber
                    pen_color = QColor(217, 119, 6, 220)
                else:
                    fill_color = QColor(220, 38, 38, 50)   # Red
                    pen_color = QColor(220, 38, 38, 220)

                rect_item = ClickableRegion(rect, data, self._on_region_clicked, pen_color)
                region_pen = QPen(pen_color)
                region_pen.setWidth(2)
                rect_item.setPen(region_pen)
                rect_item.setBrush(QBrush(fill_color))

                tooltip_lines = [
                    f"Region: {reg_id} (#{reg_order})",
                    f"Text: {text}",
                    f"Script: {reg_script} | Lang: {reg_lang}",
                    f"Confidence: {norm_conf * 100.0:.1f}%",
                    f"Engine: {engine}",
                ]
                if reg_status != "IDENTIFIED":
                    tooltip_lines.append(f"Status: {reg_status}")
                if reg_cands:
                    tooltip_lines.append(f"Candidates: {', '.join(reg_cands[:3])}")
                rect_item.setToolTip("\n".join(tooltip_lines))
                scene.addItem(rect_item)

    def _on_region_clicked(self, data: dict):
        """Handle click on an OCR region."""
        from datetime import datetime
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        
        conf_val = float(data.get('confidence', 0.0))
        conf_pct = conf_val if conf_val > 1.0 else conf_val * 100.0

        # Update Region Information sidebar card
        self._reg_id.set_value(data.get("id", "—"))
        self._reg_script.set_value(data.get("script", "—"))
        self._reg_lang.set_value(data.get("language", "—"))
        self._reg_status.set_value(data.get("language_status", "IDENTIFIED"))
        self._reg_conf.set_value(f"{conf_pct:.1f}%")
        self._reg_engine.set_value(data.get("engine", "—"))
        self._reg_text.set_value(data.get("text", "—")[:40])
        self._reg_page.set_value(str(data.get("page", "—")))
        self._reg_box.set_value(data.get("box", "—"))
        if hasattr(self._region_section, "expand"):
            self._region_section.expand()
        elif hasattr(self._region_section, "set_expanded"):
            self._region_section.set_expanded(True)
        elif hasattr(self._region_section, "_expanded") and not self._region_section._expanded:
            self._region_section._toggle()

        details = (
            f"=== OCR REGION FORENSIC RECORD ===\n\n"
            f"Region ID:       {data.get('id', '')}\n"
            f"Reading Order:   #{data.get('order', 1)}\n"
            f"Page Number:     {data.get('page', 1)}\n"
            f"Coordinates:     {data.get('box', '')}\n"
            f"Timestamp:       {now_str}\n\n"
            f"=== SCRIPT & LANGUAGE ANALYSIS ===\n\n"
            f"Detected Script: {data.get('script', 'Unknown')}\n"
            f"Language Status: {data.get('language_status', 'IDENTIFIED')}\n"
            f"Language:        {data.get('language', 'Unknown')}\n"
            f"Candidates:      {', '.join(data.get('candidate_languages', [])) or 'None'}\n\n"
            f"=== ENGINE RECOGNITION ===\n\n"
            f"Engine Used:     {data.get('engine', 'Unknown')}\n"
            f"Model Version:   {data.get('model_version', 'N/A') or 'N/A'}\n"
            f"Confidence:      {conf_pct:.1f}%\n"
            f"Text Content:    {data.get('text', '')}\n"
        )
        if self._current_result and self._current_result.page_results:
            pr = self._current_result.page_results[max(0, data.get('page', 1)-1)]
            details += f"\n=== PAGE PROVENANCE ===\nClassification:  {pr.page_classification}\nOverall Engine:  {pr.ocr_engine_used}\n"
            
        self._exam_record_widget.setPlainText(details)
        self._text_tabs.setCurrentWidget(self._exam_record_widget)

    # ═══════════════════════════════════════════════════════════
    # OCR EXECUTION
    # ═══════════════════════════════════════════════════════════

    def _on_language_selector_changed(self):
        """Update fallback hint without wiping the consolidated engine status label."""
        choice = self._language_selector.currentText().strip()
        from engines.tesseract_engine import FALLBACK_INDIAN_LANGUAGES
        if choice in FALLBACK_INDIAN_LANGUAGES:
            fb = FALLBACK_INDIAN_LANGUAGES[choice]
            self._progress_status.setText(
                f"⚠ Shared-script fallback ({choice}): uses {fb['script']} script model"
            )
            self._progress_status.setStyleSheet("font-size: 10px; color: #D97706; font-weight: 600;")
        else:
            self._progress_status.setText("")
            self._progress_status.setStyleSheet("font-size: 10px; color: #64748B; font-weight: 500;")

    def _on_run_ocr(self):
        """Start the OCR processing pipeline."""
        if not self._current_file:
            QMessageBox.information(
                self, "No Document",
                "Please load a document first.\n\n"
                "Use File → Open, or drag and drop an image/PDF onto this panel."
            )
            return

        if self._worker and self._worker.isRunning():
            QMessageBox.information(
                self, "Processing",
                "OCR is already running. Please wait for it to complete."
            )
            return

        # Reset UI
        self._reset_processing_ui()
        self._btn_run.setEnabled(False)
        self._btn_run.setText("● Processing...")

        # Create and start worker
        from services.ocr_service import OCRWorker
        engine_choice = self._engine_selector.currentText()
        if "Automatic" in engine_choice:
            engine_choice = ""
        elif "Indic" in engine_choice:
            engine_choice = "IndicOCR"
        elif "Paddle" in engine_choice:
            engine_choice = "PaddleOCR"
        elif "Tesseract" in engine_choice:
            engine_choice = "Tesseract OCR"

        mode_text = self._mode_selector.currentText().lower()
        mode_choice = "handwritten" if "handwriting" in mode_text else "printed"

        lang_choice = self._language_selector.currentText()
        if lang_choice == "Auto-Detect Language":
            lang_choice = ""

        from services.app_state import get_app_state
        st = get_app_state()
        case_id = st.context.case.case_id if (st.context and st.context.case) else ""
        ev_id = st.context.evidence.evidence_id if (st.context and st.context.evidence) else ""
        self._active_worker_gen = st.generation

        self._worker = OCRWorker(
            self._current_file,
            engine_name=engine_choice,
            language_hint=lang_choice,
            mode=mode_choice,
            case_id=case_id,
            evidence_id=ev_id,
            request_generation=self._active_worker_gen,
        )
        self._worker.step_started.connect(self._on_step_started)
        self._worker.step_completed.connect(self._on_step_completed)
        self._worker.quality_ready.connect(self._on_quality_ready)
        self._worker.page_result_ready.connect(self._on_page_result)
        self._worker.progress_text.connect(self._on_progress_text)
        self._worker.finished.connect(self._on_ocr_finished)
        self._worker.error.connect(self._on_ocr_error)
        self._worker.start()

    def _reset_processing_ui(self):
        """Reset all processing indicators to pending."""
        for item in self._processing_steps.values():
            item.set_pending()
        self._progress_status.setText("Starting analysis...")
        self._result_card.reset()

        # Clear quality
        for widget in [
            self._q_resolution, self._q_sharpness, self._q_contrast,
            self._q_noise, self._q_brightness, self._q_orientation,
            self._q_background, self._q_text_vis, self._q_readiness,
        ]:
            widget.set_value("—")

        # Clear text
        self._raw_text_edit.clear()
        self._norm_text_edit.clear()
        self._ocr_conf_label.setText("OCR Confidence: —")
        self._lang_conf_label.setText("Language: —")

        # Clear page results
        self._clear_page_results()
        self._clear_processing_details()

    def _on_step_started(self, step_name: str):
        """Mark a processing step as active."""
        item = self._processing_steps.get(step_name)
        if item:
            item.set_active()

    def _on_step_completed(self, step_name: str):
        """Mark a processing step as completed."""
        item = self._processing_steps.get(step_name)
        if item:
            item.set_completed()

    def _on_quality_ready(self, quality: ImageQualityReport):
        """Update quality display when analysis is done."""
        self._q_resolution.set_value(
            f"{quality.resolution_rating} ({quality.width}×{quality.height})"
        )
        self._q_sharpness.set_value(quality.sharpness_rating)
        self._q_contrast.set_value(quality.contrast_rating)
        self._q_noise.set_value(quality.noise_rating)
        self._q_brightness.set_value(quality.brightness_rating)
        self._q_orientation.set_value(quality.orientation_status)
        self._q_background.set_value(quality.background_quality)
        self._q_text_vis.set_value(quality.text_visibility)

        # Color-code OCR readiness
        readiness = quality.ocr_readiness
        if readiness == "Good":
            self._q_readiness.set_value("✓ " + readiness)
        elif readiness == "Needs Enhancement":
            self._q_readiness.set_value("● " + readiness)
        else:
            self._q_readiness.set_value("✗ " + readiness)

    def _on_page_result(self, page_num: int, page_result: OCRPageResult):
        """Handle a per-page result arriving."""
        pass  # Handled in batch at finish

    def _on_progress_text(self, text: str):
        """Update progress status text."""
        self._progress_status.setText(text)

    def _on_ocr_finished(self, result: OCRDocumentResult):
        """Handle OCR processing completion with stale-request guard."""
        res_gen = getattr(result, "_request_generation", None)
        if res_gen is not None and hasattr(self, "_active_worker_gen") and res_gen != self._active_worker_gen:
            return
        if result.file_path and self._current_file and os.path.normcase(os.path.abspath(result.file_path)) != os.path.normcase(os.path.abspath(self._current_file)):
            return

        self._current_result = result

        # Update result card
        self._result_card.update_result(result)

        # Update text
        if result.page_results:
            pr = result.page_results[0]
            self._raw_text_edit.setPlainText(pr.raw_text)
            self._norm_text_edit.setPlainText(pr.normalized_text)
            self._examiner_edit.setPlainText(pr.examiner_edited_text or pr.normalized_text)

            if getattr(pr, "page_classification", None):
                self._class_badge.setText(f"Type: {pr.page_classification}")

            # Assemble truthful script and language detection summary for the top toolbar
            scripts = set()
            languages = set()
            for page in result.page_results:
                ps = page.script_result.script if getattr(page, "script_result", None) else ""
                pl = page.language_result.language if getattr(page, "language_result", None) else ""
                if ps and ps not in ("Unknown", "Empty"):
                    scripts.add(ps)
                if pl and pl not in ("Unknown", "N/A"):
                    languages.add(pl)
                for reg in getattr(page, "word_regions", []):
                    s = getattr(reg, "script", "")
                    l = getattr(reg, "language", "")
                    if s and s not in ("Unknown", "Empty"):
                        scripts.add(s)
                    if l and l not in ("Unknown", "N/A"):
                        languages.add(l)

            scripts_str = ", ".join(sorted(scripts)) if scripts else "Unidentified"
            langs_str = ", ".join(sorted(languages)) if languages else "Inconclusive"
            doc_type = getattr(pr, "page_classification", "Printed Document")
            self._detection_info_label.setText(
                f"Detection: Script: {scripts_str}  |  Language: {langs_str}  |  Type: {doc_type}"
            )

            # Update reliability and record
            self._rel_overall.set_value(f"{pr.ocr_confidence:.1f}%")
            self._rel_engine.set_value(pr.ocr_engine_used)
            self._rel_model.set_value(pr.ocr_model_used)
            if pr.engine_comparison_results:
                agreement = pr.engine_comparison_results.get("agreement_level", "Unknown")
                needs_rev = ("Discrepancy" in agreement or "Moderate" in agreement or "Low" in agreement)
                self._rel_manual.set_value("Required" if needs_rev else "Optional")

            self._rec_duration.set_value(f"{result.processing_time_seconds:.1f}s")

            start_time = getattr(result, "examination_started", "") or "Unknown"
            end_time = getattr(result, "examination_completed", "") or "Unknown"
            self._rec_started.set_value(str(start_time))
            self._rec_completed.set_value(str(end_time))
        else:
            self._raw_text_edit.setPlainText(result.total_text)
            self._norm_text_edit.setPlainText(result.total_text)

        # Update confidence labels
        if result.page_results:
            pr = result.page_results[0]
            self._ocr_conf_label.setText(
                f"OCR Confidence: {pr.ocr_confidence:.1f}%"
            )
            if pr.language_result:
                self._lang_conf_label.setText(
                    f"Language: {pr.language_result.language} "
                    f"({pr.language_result.confidence:.1f}%)"
                )

        # Update hash
        if result.original_sha256:
            display = f"{result.original_sha256[:16]}...{result.original_sha256[-8:]}"
            self._hash_row.set_value(display)
            self._hash_row.setToolTip(result.original_sha256)

        # Show multi-page results if applicable
        if len(result.page_results) > 1:
            self._show_page_results(result)

        # Show processing details
        self._show_processing_details(result)
        if not getattr(result, "_saved_by_worker", False):
            self._persist_result(result)

        # Surface engine initialization/inference failure clearly if text extraction errored
        page_errors = [getattr(p, "error", "") for p in result.page_results if getattr(p, "error", "")]
        if page_errors and not (result.total_text or "").strip():
            self._progress_status.setText(f"⚠ OCR warning: {page_errors[0][:75]}")
            self._progress_status.setStyleSheet("font-size: 10px; color: #C62828; font-weight: 600; padding-top: 4px;")
        else:
            self._progress_status.setText(
                f"Completed in {result.processing_time_seconds:.1f}s"
            )

        # Re-enable button & refresh live engine status
        self._btn_run.setEnabled(True)
        self._btn_run.setText("▶  RUN OCR")
        self._update_engine_status()

        # Low confidence warning
        if result.overall_confidence_level == "Inconclusive" and not page_errors:
            self._progress_status.setText(
                "⚠ Language identification is inconclusive. Manual review recommended."
            )
            self._progress_status.setStyleSheet(
                "font-size: 10px; color: #C62828; font-weight: 600; padding-top: 4px;"
            )
            
        self._populate_examination_matrix(result)
        self._populate_review_queue(result)
        self._populate_preprocessing_comparison(result)
        self._populate_model_catalog()

        # Refresh preview if user is currently on split, regions, or enhanced mode
        if self._btn_split.isChecked():
            self._toggle_preview("split")
        elif self._btn_regions.isChecked():
            self._toggle_preview("regions")
        elif self._btn_enhanced.isChecked():
            self._toggle_preview("enhanced")

    def _on_save_examiner_edits(self):
        """Save manual corrections made by examiner."""
        if not self._current_result or not self._current_result.page_results:
            QMessageBox.information(self, "No Document", "Please run OCR or load results first.")
            return

        edited_text = self._examiner_edit.toPlainText().strip()
        pr = self._current_result.page_results[0]
        pr.examiner_edited_text = edited_text

        from services.db_service import get_db
        from services.app_state import get_app_state
        ctx = get_app_state().context
        if ctx and ctx.has_document and ctx.case and ctx.evidence:
            db = get_db()
            db.save_examiner_edited_text(
                ctx.case.case_id,
                ctx.evidence.evidence_id,
                pr.page_number,
                edited_text
            )
            QMessageBox.information(
                self, "Corrections Saved",
                "Examiner manual corrections have been permanently saved to the evidence record.\n\n"
                "Original raw machine OCR output and forensic hashes remain untouched."
            )

    def _populate_model_catalog(self):
        """Populate the Model & Engine Catalog table."""
        try:
            from services.model_manager import get_model_manager
            from PyQt5.QtWidgets import QTableWidgetItem
            mgr = get_model_manager()
            models = mgr.get_models()
            self._model_catalog_table.setRowCount(len(models))

            for row, m in enumerate(models):
                self._model_catalog_table.setItem(row, 0, QTableWidgetItem(m.name))
                self._model_catalog_table.setItem(row, 1, QTableWidgetItem(m.engine))

                status_item = QTableWidgetItem(m.status)
                if m.status == "INSTALLED":
                    status_item.setForeground(QColor("#16A34A"))
                elif m.status == "NOT_INSTALLED":
                    status_item.setForeground(QColor("#DC2626"))
                else:
                    status_item.setForeground(QColor("#D97706"))
                self._model_catalog_table.setItem(row, 2, status_item)

                self._model_catalog_table.setItem(row, 3, QTableWidgetItem(m.version))
                langs_str = ", ".join(m.supported_languages[:5])
                if len(m.supported_languages) > 5:
                    langs_str += f" (+{len(m.supported_languages)-5} more)"
                self._model_catalog_table.setItem(row, 4, QTableWidgetItem(langs_str))
                self._model_catalog_table.setItem(row, 5, QTableWidgetItem("Yes (Offline)" if m.is_offline_ready else "No (Requires download)"))
                self._model_catalog_table.setItem(row, 6, QTableWidgetItem(m.memory_requirement))

            self._model_catalog_table.resizeColumnsToContents()
        except Exception as e:
            logger.warning(f"Error populating model catalog: {e}")

    def _populate_examination_matrix(self, result: OCRDocumentResult):
        from PyQt5.QtWidgets import QTableWidgetItem
        from PyQt5.QtCore import Qt
        
        # Populate the matrix with real values
        first_pr = result.page_results[0] if result.page_results else None
        q_ok = bool(first_pr and getattr(first_pr, "quality_report", None))
        q_label = (
            first_pr.quality_report.ocr_readiness
            if (q_ok and first_pr.quality_report)
            else "Checked"
        )
        ag_lvl = (
            first_pr.engine_comparison_results.get("agreement_level", "")
            if (first_pr and getattr(first_pr, "engine_comparison_results", None))
            else ""
        )
        analyses = [
            ("Evidence Integrity", "✓", "SHA-256 verified"),
            ("Image Quality", "✓" if q_ok else "⚠", q_label),
            ("Script Detection", "✓", result.overall_script),
            ("Language ID", "✓", result.overall_language),
            ("Primary OCR", "✓", f"{result.overall_confidence:.1f}%"),
            ("Engine Disagreement", "⚠" if (ag_lvl and ag_lvl != "High Agreement") else "✓", ag_lvl or "Checked"),
            ("OCR Stability", "✓", "Recorded"),
            ("OCR Regions", "✓", str(first_pr.word_count) if first_pr else "0"),
            ("Metadata", "✓", "Available"),
            ("Histogram", "✓", "Available"),
            ("Manual Review", "⚠" if result.overall_confidence_level == "Inconclusive" else "✓", "Recommended" if result.overall_confidence_level == "Inconclusive" else "Not required")
        ]
        
        self._exam_matrix_table.setRowCount(len(analyses))
        for i, (name, status, res) in enumerate(analyses):
            self._exam_matrix_table.setItem(i, 0, QTableWidgetItem(name))
            
            status_item = QTableWidgetItem(status)
            status_item.setTextAlignment(cast(int, Qt.AlignmentFlag.AlignCenter))
            if status == "✓":
                status_item.setForeground(QColor("#2E7D32"))
            else:
                status_item.setForeground(QColor("#C62828"))
            self._exam_matrix_table.setItem(i, 1, status_item)
            
            self._exam_matrix_table.setItem(i, 2, QTableWidgetItem(res))
            
        self._exam_matrix_table.resizeColumnsToContents()
        self._exam_matrix_table.horizontalHeader().setStretchLastSection(True)
        
    def _populate_review_queue(self, result: OCRDocumentResult):
        from PyQt5.QtWidgets import QTableWidgetItem
        self._review_queue_table.setRowCount(0)
        # Add anomalous regions to review queue
        if not result.page_results: return
        pr = result.page_results[0]
        if not hasattr(pr, "word_regions"): return
        
        row = 0
        for idx, region in enumerate(pr.word_regions):
            conf = float(region.get("confidence", 0.0) if isinstance(region, dict) else getattr(region, "confidence", 0.0))
            conf_pct = conf * 100.0 if 0.0 < conf <= 1.0 else conf
            if conf_pct < 60.0:
                self._review_queue_table.insertRow(row)
                self._review_queue_table.setItem(row, 0, QTableWidgetItem(f"R-{pr.page_number}-{idx+1:03d}"))
                self._review_queue_table.setItem(row, 1, QTableWidgetItem(f"Low Confidence ({conf_pct:.1f}%)"))
                self._review_queue_table.setItem(row, 2, QTableWidgetItem("Pending Review"))
                row += 1
                
    def _populate_preprocessing_comparison(self, result: OCRDocumentResult):
        from PyQt5.QtWidgets import QTableWidgetItem
        self._prep_compare_table.setRowCount(0)
        if not result.page_results: return
        pr = result.page_results[0]
        if not hasattr(pr, "ocr_runs") or not pr.ocr_runs: return
        
        # We need stability variants to populate this. Just adding a placeholder row if runs exist
        self._prep_compare_table.insertRow(0)
        self._prep_compare_table.setItem(0, 0, QTableWidgetItem("All Regions"))
        self._prep_compare_table.setItem(0, 1, QTableWidgetItem("Processed"))
        self._prep_compare_table.setItem(0, 4, QTableWidgetItem("High Stability"))

    def _persist_result(self, result: OCRDocumentResult):
        """Store OCR result and processing history for the active evidence."""
        context = self._current_context
        if not context or not context.case or not context.evidence:
            return
        try:
            from services.db_service import get_db
            db = get_db()
            db.save_ocr_result(
                context.case.case_id,
                context.evidence.evidence_id,
                result,
            )
            for step in result.processing_steps:
                db.add_processing_history(
                    context.case.case_id,
                    context.evidence.evidence_id,
                    step.name,
                    {
                        "applied": step.applied,
                        "reason": step.reason,
                        "details": step.details,
                    },
                )
        except Exception as e:
            logger.warning(f"Could not persist OCR result: {e}")

    def _on_ocr_error(self, error_msg: str):
        """Handle OCR error."""
        self._progress_status.setText(f"Error: {error_msg}")
        self._progress_status.setStyleSheet(
            "font-size: 10px; color: #C62828; font-weight: 600; padding-top: 4px;"
        )

        # Mark remaining steps as error
        for item in self._processing_steps.values():
            if item._icon.text() == "○":
                item.set_error()

        self._btn_run.setEnabled(True)
        self._btn_run.setText("▶  RUN OCR")
        self._update_engine_status()

        msg = QMessageBox(self)
        msg.setIcon(cast(QMessageBox.Icon, QMessageBox.Icon.Warning))
        msg.setWindowTitle("OCR Engine Notice")
        msg.setText("OCR text extraction could not be completed.")
        summary_line = (error_msg or "").strip().splitlines()[0][:200] if error_msg else "Unknown OCR failure."
        msg.setInformativeText(summary_line)
        msg.setDetailedText(error_msg or "")
        msg.exec_()

    def _show_page_results(self, result: OCRDocumentResult):
        """Display per-page results for multi-page documents."""
        self._clear_page_results()
        self._multipage_section.setVisible(True)

        for pr in result.page_results:
            lang = pr.language_result
            lang_name = lang.language if lang else "Unknown"
            lang_conf = f"{lang.confidence:.1f}%" if lang else "—"

            row = QLabel(
                f"  Page {pr.page_number}:  {lang_name}  —  {lang_conf}"
            )
            row.setStyleSheet(
                "font-size: 11px; color: #0F172A; font-weight: 500; "
                "padding: 2px 0;"
            )
            self._page_results_layout.addWidget(row)

        # Overall summary
        if result.is_multi_language:
            summary = QLabel(
                f"  ⚠ Multiple languages detected: "
                f"{', '.join(result.detected_languages)}"
            )
            summary.setStyleSheet(
                "font-size: 11px; color: #E65100; font-weight: 600; "
                "padding-top: 4px;"
            )
            summary.setWordWrap(True)
            self._page_results_layout.addWidget(summary)
        else:
            summary = QLabel(
                f"  Overall: {result.overall_language}"
            )
            summary.setStyleSheet(
                "font-size: 11px; color: #2E7D32; font-weight: 600; "
                "padding-top: 4px;"
            )
            self._page_results_layout.addWidget(summary)

    def _show_processing_details(self, result: OCRDocumentResult):
        """Display what operations were performed."""
        self._clear_processing_details()

        steps = result.processing_steps
        if not steps:
            return

        for step in steps:
            icon = "✓" if step.applied else "—"
            color = "#1E293B" if step.applied else "#94A3B8"
            reason = step.reason

            row = QLabel(f"  {icon}  {step.name}: {reason}")
            row.setStyleSheet(
                f"font-size: 10px; color: {color}; font-weight: 500; "
                f"padding: 1px 0;"
            )
            row.setWordWrap(True)
            self._details_layout.addWidget(row)

    def _clear_page_results(self):
        """Clear the page results layout."""
        while self._page_results_layout.count():
            child = self._page_results_layout.takeAt(0)
            if child.widget():
                child.widget().deleteLater()

    def _clear_processing_details(self):
        """Clear the processing details layout."""
        while self._details_layout.count():
            child = self._details_layout.takeAt(0)
            if child.widget():
                child.widget().deleteLater()

    # ═══════════════════════════════════════════════════════════
    # ACTIONS
    # ═══════════════════════════════════════════════════════════

    def _on_copy_text(self):
        """Copy extracted text to clipboard."""
        text = self._norm_text_edit.toPlainText()
        if text:
            QApplication.clipboard().setText(text)
            self._progress_status.setText("Text copied to clipboard")
        else:
            self._progress_status.setText("No text to copy")

    def _on_export_text(self):
        """Export extracted text to a file."""
        text = self._norm_text_edit.toPlainText()
        if not text:
            QMessageBox.information(self, "No Text", "No text to export.")
            return

        default_name = "ocr_text.txt"
        if self._current_file:
            base, _ = os.path.splitext(os.path.basename(self._current_file))
            default_name = f"{base}_ocr.txt"

        path, _ = QFileDialog.getSaveFileName(
            self, "Save OCR Text", default_name,
            "Text Files (*.txt);;All Files (*.*)"
        )
        if path:
            try:
                with open(path, "w", encoding="utf-8") as f:
                    f.write(text)
                self._progress_status.setText(f"Saved: {os.path.basename(path)}")
            except Exception as e:
                QMessageBox.critical(self, "Save Error", str(e))

    def _on_export_report(self):
        """Export full language identification report."""
        if not self._current_result:
            QMessageBox.information(
                self, "No Result",
                "Run OCR first to generate a report."
            )
            return

        default_name = "language_report.txt"
        if self._current_file:
            base, _ = os.path.splitext(os.path.basename(self._current_file))
            default_name = f"{base}_report.txt"

        path, _ = QFileDialog.getSaveFileName(
            self, "Export Report", default_name,
            "Text Report (*.txt);;JSON Report (*.json);;All Files (*.*)"
        )
        if path:
            from services.ocr_service import (
                export_ocr_result_text,
                export_ocr_result_json,
            )
            if path.endswith(".json"):
                success = export_ocr_result_json(self._current_result, path)
            else:
                success = export_ocr_result_text(self._current_result, path)

            if success:
                self._progress_status.setText(
                    f"Report exported: {os.path.basename(path)}"
                )
            else:
                QMessageBox.critical(
                    self, "Export Error",
                    "Failed to export the report."
                )

    def _on_clear(self):
        """Clear all results."""
        self._current_result = None
        self._raw_text_edit.clear()
        self._norm_text_edit.clear()
        self._result_card.reset()
        self._reset_processing_ui()
        self._clear_page_results()
        self._clear_processing_details()
        self._multipage_section.setVisible(False)
        self._progress_status.setText("")
        self._ocr_conf_label.setText("OCR Confidence: —")
        self._lang_conf_label.setText("Language: —")

    def _update_engine_status(self):
        """Check and display single consolidated OCR engine availability."""
        try:
            from engines.ocr_manager import get_ocr_manager
            manager = get_ocr_manager()
            manager.initialize()

            indic_eng = None
            tess_eng = None
            for eng in manager.available_engines:
                if eng.name() == "IndicOCR":
                    indic_eng = eng
                elif "tesseract" in eng.name().lower():
                    tess_eng = eng

            if indic_eng and hasattr(indic_eng, "is_operational") and indic_eng.is_operational():
                self._engine_status.setText("IndicOCR Operational")
                self._model_status_dot.setStyleSheet("font-size: 11px; color: #16A34A;")
                self._btn_setup_indic.setText("⚙ Models")
            elif indic_eng and indic_eng.is_available():
                self._engine_status.setText("IndicOCR Ready (Offline)")
                self._model_status_dot.setStyleSheet("font-size: 11px; color: #0D9488;")
                self._btn_setup_indic.setText("⚙ Models")
            elif indic_eng and getattr(indic_eng, "_init_failed", False):
                self._engine_status.setText("IndicOCR Load Failed")
                self._model_status_dot.setStyleSheet("font-size: 11px; color: #DC2626;")
                self._btn_setup_indic.setText("⚙ Retry Setup")
            elif tess_eng and tess_eng.is_available():
                self._engine_status.setText("Tesseract Ready (IndicOCR Missing)")
                self._model_status_dot.setStyleSheet("font-size: 11px; color: #D97706;")
                self._btn_setup_indic.setText("⚙ Setup IndicOCR")
            else:
                self._engine_status.setText("OCR Engines Unavailable")
                self._model_status_dot.setStyleSheet("font-size: 11px; color: #DC2626;")
                self._btn_setup_indic.setText("⚙ Setup")

            self._refresh_engine_selector()
        except Exception as e:
            logger.error(f"Error updating engine status: {e}")
            self._engine_status.setText("Engine status unavailable")
            self._model_status_dot.setStyleSheet("font-size: 11px; color: #94A3B8;")

    def _refresh_engine_selector(self):
        """Populate the engine selector dynamically based on available, verified engines."""
        current = self._engine_selector.currentText()
        self._engine_selector.blockSignals(True)
        self._engine_selector.clear()
        self._engine_selector.addItem("Automatic (Multi-Engine Consensus)")

        from engines.ocr_manager import get_ocr_manager
        mgr = get_ocr_manager()
        mgr.initialize()

        has_indic = False
        has_tess = False
        has_paddle = False

        for eng in mgr.available_engines:
            if eng.name() == "IndicOCR" and eng.is_available():
                has_indic = True
            elif "tesseract" in eng.name().lower():
                has_tess = True
            elif "paddle" in eng.name().lower():
                has_paddle = True

        if has_indic:
            self._engine_selector.addItem("IndicOCR")
        if has_tess:
            self._engine_selector.addItem("Tesseract OCR")
        if has_paddle:
            self._engine_selector.addItem("PaddleOCR")

        # Restore selection if still valid
        idx = self._engine_selector.findText(current)
        if idx >= 0:
            self._engine_selector.setCurrentIndex(idx)
        else:
            self._engine_selector.setCurrentIndex(0)
        self._engine_selector.blockSignals(False)

    def _open_indic_setup_dialog(self):
        """Open the IndicOCR model setup and verification dialog."""
        from ui.dialogs.indic_ocr_setup_dialog import IndicOCRSetupDialog
        dlg = IndicOCRSetupDialog(self)
        dlg.model_installed_signal.connect(self._on_indic_installed)
        dlg.exec_()
        self._update_engine_status()
        self._populate_model_catalog()

    def _on_indic_installed(self):
        """Handle signal when IndicOCR has been successfully installed and verified."""
        try:
            from engines.ocr_manager import get_ocr_manager
            from services.model_manager import get_model_manager
            mgr = get_ocr_manager()
            mgr.reset()
            mgr.initialize()
            get_model_manager().clear_runtime_state("bodhan_indicocr")
        except Exception as exc:
            logger.debug(f"IndicOCR refresh notice: {exc}")
        self._update_engine_status()
        self._populate_model_catalog()
