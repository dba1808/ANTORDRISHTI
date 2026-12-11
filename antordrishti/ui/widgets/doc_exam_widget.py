"""
Antordrishti — Document Examination Workspace Widget (PyQt5)
Refined 7-module Questioned Document Examination UI with Dual-Track async QThread execution,
global Risk Verdict Banner, non-clipped 210px+ metric rows, status pill badges, interactive
Anomaly & Evidence Region Table, inline Region Crop Preview, and one-click Push-to-Findings.
"""

import os
import logging
from typing import Optional, Dict, Any, List, Tuple

import numpy as np
import cv2

from PyQt5.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QFrame,
    QScrollArea, QTabWidget, QTableWidget, QTableWidgetItem, QHeaderView,
    QProgressBar, QAbstractItemView, QSizePolicy, QMessageBox, QGridLayout,
    QStackedWidget, QButtonGroup
)
from PyQt5.QtCore import Qt, QThread, pyqtSignal, QSize
from PyQt5.QtGui import QColor, QPixmap, QImage, QCursor

from core.forensics.doc_exam_engine import (
    DocumentExaminationEngine,
    LoadedDocumentContext,
    ModuleExaminationResult,
    FullExaminationReport,
    HAS_FITZ,
)

if HAS_FITZ:
    import fitz  # type: ignore
else:
    fitz = None  # type: ignore

from ui.widgets.forensic_widgets import TransitionHelper, _PillLabel, SeverityBar

logger = logging.getLogger("antordrishti.doc_exam_ui")

_DOC_CANVAS = "#F3F6F8"


# ════════════════════════════════════════════════════════════════════
# ASYNCHRONOUS WORKER THREAD
# ════════════════════════════════════════════════════════════════════

class DocumentExaminationWorker(QThread):
    """Non-blocking worker running either 1 module or all 7 modules off the GUI thread."""

    progress_updated = pyqtSignal(int, str)
    module_finished = pyqtSignal(str, object)   # (module_key, ModuleExaminationResult)
    all_finished = pyqtSignal(object)           # FullExaminationReport
    error_occurred = pyqtSignal(str)

    def __init__(
        self,
        file_path: str,
        evidence_id: str = "",
        case_id: str = "",
        sha256: str = "",
        module_key: Optional[str] = None,
        run_all: bool = False,
        request_id: int = 0,
    ):
        super().__init__()
        self.file_path = file_path
        self.evidence_id = evidence_id
        self.case_id = case_id
        self.sha256 = sha256
        self.module_key = module_key
        self.run_all = run_all
        self.request_id = request_id
        self._cancelled = False

    def cancel(self):
        self._cancelled = True

    def run(self):
        engine = DocumentExaminationEngine(dpi=300, max_pages=6)
        try:
            if self._cancelled:
                return
            if self.run_all:
                def _cb(pct: int, msg: str):
                    if not self._cancelled:
                        try:
                            self.progress_updated.emit(int(pct), str(msg))
                        except RuntimeError:
                            pass

                report = engine.run_all_modules(
                    self.file_path,
                    evidence_id=self.evidence_id,
                    case_id=self.case_id,
                    sha256=self.sha256,
                    progress_cb=_cb,
                )
                if not self._cancelled:
                    setattr(report, "_request_id", self.request_id)
                    try:
                        self.all_finished.emit(report)
                    except RuntimeError:
                        pass
            else:
                try:
                    self.progress_updated.emit(20, f"Loading & inspecting {os.path.basename(self.file_path)}...")
                except RuntimeError:
                    pass
                res = engine.run_single_module(
                    self.module_key or "typography",
                    self.file_path,
                    evidence_id=self.evidence_id,
                    case_id=self.case_id,
                    sha256=self.sha256,
                )
                if not self._cancelled:
                    setattr(res, "_request_id", self.request_id)
                    try:
                        self.progress_updated.emit(100, f"{res.module_title} complete")
                        self.module_finished.emit(res.module_key, res)
                    except RuntimeError:
                        pass
        except Exception as e:
            logger.error(f"DocumentExaminationWorker failed: {e}", exc_info=True)
            if not self._cancelled:
                try:
                    self.error_occurred.emit(str(e))
                except RuntimeError:
                    pass


# ════════════════════════════════════════════════════════════════════
# REFINED SUB-TAB UI COMPONENTS
# ════════════════════════════════════════════════════════════════════

def _badge_style(status: str) -> Tuple[str, str, str]:
    """Return (bg_hex, fg_hex, display_text) for pill status badges."""
    s = (status or "Not Analysed").strip().lower()
    if s in ("normal", "consistent", "authentic / consistent"):
        return "#ECFDF5", "#047857", status
    if s in ("warning", "minor anomalies"):
        return "#FFFBEB", "#B45309", status
    if "anomaly" in s or "tampering" in s or "clone" in s or s == "high":
        return "#FEF2F2", "#B91C1C", status
    return "#F8FAFC", "#4A5568", status


class _ExamMetricRow(QFrame):
    """Crisp measurement row: 210px label, two-line metrics, right pill badge."""

    def __init__(self, key_label: str, idx: int = 0, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(54)
        self.setStyleSheet("""
            _ExamMetricRow {
                background-color: #FFFFFF;
                border: none;
                border-bottom: 1px solid #E8EEF3;
            }
            _ExamMetricRow:hover { background-color: #F8FAFC; }
        """)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(16, 8, 16, 8)
        layout.setSpacing(16)

        self._lbl_key = QLabel(key_label)
        self._lbl_key.setMinimumWidth(210)
        self._lbl_key.setMaximumWidth(260)
        self._lbl_key.setAlignment(Qt.AlignVCenter | Qt.AlignLeft)  # type: ignore[arg-type]
        self._lbl_key.setWordWrap(True)
        self._lbl_key.setStyleSheet("font-size: 12.5px; font-weight: 700; color: #17212D; border: none; background: transparent;")
        layout.addWidget(self._lbl_key)

        val_col = QVBoxLayout()
        val_col.setContentsMargins(0, 0, 0, 0)
        val_col.setSpacing(2)

        self._lbl_val = QLabel("Not Analysed")
        self._lbl_val.setWordWrap(True)
        self._lbl_val.setStyleSheet(
            "font-size: 12.5px; font-weight: 600; color: #17212D; "
            "font-family: 'Consolas', 'Cascadia Code', 'Segoe UI', monospace; border: none; background: transparent;"
        )
        val_col.addWidget(self._lbl_val)

        self._lbl_base = QLabel("Baseline: —")
        self._lbl_base.setWordWrap(True)
        self._lbl_base.setStyleSheet("font-size: 11.5px; color: #71808E; border: none; background: transparent;")
        self._lbl_base.hide()
        val_col.addWidget(self._lbl_base)

        layout.addLayout(val_col, 1)

        self._badge = _PillLabel("Not Analysed")
        self._badge.setAlignment(Qt.AlignCenter)  # type: ignore[arg-type]
        self._apply_badge("Not Analysed")
        layout.addWidget(self._badge, 0, Qt.AlignVCenter | Qt.AlignRight)  # type: ignore[arg-type]

    def _apply_badge(self, status: str):
        bg, fg, txt = _badge_style(status)
        border = {"#FEF2F2": "#FECACA", "#ECFDF5": "#A7F3D0", "#FFFBEB": "#FDE68A"}.get(bg, "#DCE3E8")
        self._badge.set_pill(txt, bg, fg, border)

    def update_metric(self, measured_value: str, baseline_value: str, status: str):
        self._lbl_val.setText(measured_value or "—")
        if baseline_value and baseline_value not in ("N/A", "—"):
            self._lbl_base.setText(f"Baseline: {baseline_value}")
            self._lbl_base.show()
        else:
            self._lbl_base.hide()
        self._apply_badge(status)

    def reset(self):
        self._lbl_val.setText("Not Analysed")
        self._lbl_base.hide()
        self._apply_badge("Not Analysed")


class _ModuleTabPane(QWidget):
    """Single examination sub-tab containing metrics table, action buttons, anomaly table & region crop."""

    run_module_requested = pyqtSignal(str)
    run_all_requested = pyqtSignal()
    add_finding_requested = pyqtSignal(str)
    send_anomaly_requested = pyqtSignal(str, dict)
    anomaly_row_selected = pyqtSignal(dict)

    def __init__(self, module_key: str, module_title: str, run_btn_label: str, metric_keys: List[str], parent=None):
        super().__init__(parent)
        self.module_key = module_key
        self.module_title = module_title
        self._metric_rows: Dict[str, _ExamMetricRow] = {}
        self._anomalies: List[Dict[str, Any]] = []
        self._selected_anomaly: Optional[Dict[str, Any]] = None
        self._last_result: Optional[ModuleExaminationResult] = None
        self._run_label = run_btn_label

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)  # type: ignore[arg-type]
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)  # type: ignore[arg-type]
        s_vbar = scroll.verticalScrollBar()
        if s_vbar is not None:
            s_vbar.setSingleStep(12)
        scroll.setStyleSheet(f"QScrollArea {{ background-color: {_DOC_CANVAS}; border: none; }}")

        container = QWidget()
        container.setStyleSheet(f"background-color: {_DOC_CANVAS};")
        layout = QVBoxLayout(container)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)

        # ── Unified Examination Module Card (spec §E) ────────────
        module_card = QFrame()
        module_card.setStyleSheet(
            "QFrame { background-color: #FFFFFF; border: 1px solid #DCE3E8; border-radius: 6px; }"
        )
        mc_root = QVBoxLayout(module_card)
        mc_root.setContentsMargins(0, 0, 0, 0)
        mc_root.setSpacing(0)

        # Header section (16px 18px, bottom border #E8EEF3)
        header_section = QWidget()
        header_section.setStyleSheet(
            "background-color: #FFFFFF; border: none; border-bottom: 1px solid #E8EEF3;"
        )
        hc_layout = QVBoxLayout(header_section)
        hc_layout.setContentsMargins(18, 16, 18, 16)
        hc_layout.setSpacing(10)

        title_row = QHBoxLayout()
        title_row.setSpacing(8)
        lbl_title = QLabel(module_title)
        lbl_title.setStyleSheet("font-size: 15px; font-weight: 700; color: #0F172A; border: none;")
        title_row.addWidget(lbl_title)

        self._lbl_track = _PillLabel("Track: Ready")
        self._lbl_track.set_pill("Track: Ready", "#F1F5F9", "#4A5568", "#DCE3E8")
        title_row.addWidget(self._lbl_track)

        self._lbl_conf = _PillLabel("Confidence: —")
        self._lbl_conf.set_pill("Confidence: —", "#F0FDFA", "#0F766E", "#99F6E4")
        title_row.addWidget(self._lbl_conf)
        title_row.addStretch()
        hc_layout.addLayout(title_row)

        self._lbl_summary = QLabel("Run this examination module to compute forensic measurements and anomaly scoring.")
        self._lbl_summary.setWordWrap(True)
        self._lbl_summary.setStyleSheet("font-size: 12px; color: #4A5568; border: none;")
        hc_layout.addWidget(self._lbl_summary)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(6)

        self._btn_run = QPushButton(run_btn_label)
        self._btn_run.setFixedHeight(32)
        self._btn_run.setCursor(QCursor(Qt.PointingHandCursor))  # type: ignore[arg-type]
        self._btn_run.setStyleSheet("""
            QPushButton {
                background-color: #229D91; color: #FFFFFF;
                border: 1px solid #229D91; border-radius: 6px;
                padding: 0px 14px; font-size: 12px; font-weight: 700;
            }
            QPushButton:hover { background-color: #1B7E74; border-color: #1B7E74; }
            QPushButton:pressed { background-color: #166860; border-color: #166860; }
            QPushButton:disabled { background-color: #94A3B8; border-color: #94A3B8; }
        """)
        self._btn_run.clicked.connect(lambda: self.run_module_requested.emit(self.module_key))
        btn_row.addWidget(self._btn_run)

        self._btn_run_all = QPushButton("Run All 7 Modules")
        self._btn_run_all.setFixedHeight(32)
        self._btn_run_all.setCursor(QCursor(Qt.PointingHandCursor))  # type: ignore[arg-type]
        self._btn_run_all.setStyleSheet("""
            QPushButton {
                background-color: #FFFFFF; color: #17212D;
                border: 1px solid #DCE3E8; border-radius: 6px;
                padding: 0px 14px; font-size: 12px; font-weight: 600;
            }
            QPushButton:hover { background-color: #F8FAFC; border-color: #229D91; color: #166860; }
            QPushButton:disabled { color: #71808E; border-color: #E8EEF3; }
        """)
        self._btn_run_all.clicked.connect(self.run_all_requested.emit)
        btn_row.addWidget(self._btn_run_all)

        btn_row.addStretch()

        self._btn_send_anomaly = QPushButton("Push Anomaly")
        self._btn_send_anomaly.setToolTip("Send Selected Anomaly to Case Findings")
        self._btn_send_anomaly.setFixedHeight(32)
        self._btn_send_anomaly.setEnabled(False)
        self._btn_send_anomaly.setCursor(QCursor(Qt.PointingHandCursor))  # type: ignore[arg-type]
        self._btn_send_anomaly.setStyleSheet("""
            QPushButton {
                background-color: #FFFFFF; color: #17212D;
                border: 1px solid #DCE3E8; border-radius: 6px;
                padding: 0px 14px; font-size: 12px; font-weight: 600;
            }
            QPushButton:hover { background-color: #FFFBEB; border-color: #FDE68A; color: #92400E; }
            QPushButton:disabled { background-color: #F8FAFC; color: #71808E; border-color: #E8EEF3; }
        """)
        self._btn_send_anomaly.clicked.connect(self._on_send_selected_anomaly)
        btn_row.addWidget(self._btn_send_anomaly)

        self._btn_add_finding = QPushButton("+ Add Finding")
        self._btn_add_finding.setFixedHeight(32)
        self._btn_add_finding.setCursor(QCursor(Qt.PointingHandCursor))  # type: ignore[arg-type]
        self._btn_add_finding.setStyleSheet("""
            QPushButton {
                background-color: #FFFFFF; color: #17212D;
                border: 1px solid #DCE3E8; border-radius: 6px;
                padding: 0px 14px; font-size: 12px; font-weight: 600;
            }
            QPushButton:hover { background-color: #F8FAFC; border-color: #229D91; color: #166860; }
        """)
        self._btn_add_finding.clicked.connect(lambda: self.add_finding_requested.emit(self.module_key))
        btn_row.addWidget(self._btn_add_finding)

        hc_layout.addLayout(btn_row)
        mc_root.addWidget(header_section)

        # ── 3-Column Measurement Table Header (spec §E.2) ──────
        mc_hdr_row = QWidget()
        mc_hdr_row.setFixedHeight(34)
        mc_hdr_row.setStyleSheet(
            "background-color: #F8FAFC; border: none; border-bottom: 1px solid #DCE3E8;"
        )
        hdr = QHBoxLayout(mc_hdr_row)
        hdr.setContentsMargins(16, 0, 16, 0)
        hdr.setSpacing(16)
        lbl_m = QLabel("FORENSIC MEASUREMENT")
        lbl_m.setStyleSheet("font-size: 10.5px; font-weight: 700; color: #71808E; letter-spacing: 0.6px;")
        lbl_m.setMinimumWidth(210)
        lbl_m.setMaximumWidth(260)
        hdr.addWidget(lbl_m)
        lbl_v = QLabel("EXTRACTED METRICS & BASELINE DETAILS")
        lbl_v.setStyleSheet("font-size: 10.5px; font-weight: 700; color: #71808E; letter-spacing: 0.6px;")
        hdr.addWidget(lbl_v, 1)
        lbl_s = QLabel("STATUS")
        lbl_s.setStyleSheet("font-size: 10.5px; font-weight: 700; color: #71808E; letter-spacing: 0.6px;")
        lbl_s.setAlignment(Qt.AlignRight | Qt.AlignVCenter)  # type: ignore[arg-type]
        lbl_s.setMinimumWidth(140)
        hdr.addWidget(lbl_s)
        mc_root.addWidget(mc_hdr_row)

        for idx, mk in enumerate(metric_keys):
            row = _ExamMetricRow(mk, idx=idx)
            self._metric_rows[mk] = row
            mc_root.addWidget(row)

        layout.addWidget(module_card)

        # ── Detected Anomalies & Evidence Regions Card ───────────
        anom_card = QFrame()
        anom_card.setStyleSheet(
            "QFrame { background-color: #FFFFFF; border: 1px solid #DCE3E8; border-radius: 6px; }"
        )
        ac_layout = QVBoxLayout(anom_card)
        ac_layout.setContentsMargins(12, 10, 12, 12)
        ac_layout.setSpacing(8)

        anom_hdr_row = QHBoxLayout()
        lbl_anom = QLabel("DETECTED ANOMALIES & EVIDENCE REGIONS")
        lbl_anom.setStyleSheet("font-size: 11px; font-weight: 700; color: #17212D; letter-spacing: 0.6px; border: none;")
        anom_hdr_row.addWidget(lbl_anom)
        self._lbl_anom_count = QLabel("0 flagged")
        self._lbl_anom_count.setStyleSheet("font-size: 11px; color: #71808E; border: none;")
        anom_hdr_row.addStretch()
        anom_hdr_row.addWidget(self._lbl_anom_count)
        ac_layout.addLayout(anom_hdr_row)

        self._anom_table = QTableWidget(0, 5)
        self._anom_table.setHorizontalHeaderLabels(["Page", "Metric / Rule", "Observed vs. Baseline", "Confidence", "Severity"])
        vhdr = self._anom_table.verticalHeader()
        if vhdr is not None:
            vhdr.setVisible(False)
        self._anom_table.setEditTriggers(QAbstractItemView.NoEditTriggers)  # type: ignore[arg-type]
        self._anom_table.setSelectionBehavior(QAbstractItemView.SelectRows)  # type: ignore[arg-type]
        self._anom_table.setSelectionMode(QAbstractItemView.SingleSelection)  # type: ignore[arg-type]
        self._anom_table.setAlternatingRowColors(True)
        self._anom_table.setMinimumHeight(130)
        hhdr = self._anom_table.horizontalHeader()
        if hhdr is not None:
            hhdr.setSectionResizeMode(0, QHeaderView.ResizeToContents)  # type: ignore[arg-type]
            hhdr.setSectionResizeMode(1, QHeaderView.ResizeToContents)  # type: ignore[arg-type]
            hhdr.setSectionResizeMode(2, QHeaderView.Stretch)  # type: ignore[arg-type]
            hhdr.setSectionResizeMode(3, QHeaderView.ResizeToContents)  # type: ignore[arg-type]
            hhdr.setSectionResizeMode(4, QHeaderView.ResizeToContents)  # type: ignore[arg-type]
        self._anom_table.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)  # type: ignore[arg-type]
        vbar = self._anom_table.verticalScrollBar()
        if vbar is not None:
            vbar.setSingleStep(12)
        self._anom_table.setStyleSheet("""
            QTableWidget {
                background-color: #FFFFFF; alternate-background-color: #F8FAFC;
                border: 1px solid #DCE3E8; border-radius: 4px;
                gridline-color: #E8EEF3; font-size: 12px; color: #17212D;
            }
            QTableWidget::item:hover:!selected { background-color: #F8FAFC; }
            QTableWidget::item:selected { background-color: #E8F5F4; color: #17212D; }
            QHeaderView::section {
                background-color: #F8FAFC; color: #71808E;
                border: none; border-bottom: 1px solid #DCE3E8;
                padding: 6px 8px; font-size: 11px; font-weight: 700;
            }
        """)
        self._anom_table.itemSelectionChanged.connect(self._on_table_selection_changed)
        ac_layout.addWidget(self._anom_table)

        # Inline Selected Region Inspector Preview (shows exact bbox crop + details)
        self._region_box = QFrame()
        self._region_box.setStyleSheet("QFrame { background-color: #F8FAFC; border: 1px solid #DCE3E8; border-radius: 4px; }")
        rb_layout = QHBoxLayout(self._region_box)
        rb_layout.setContentsMargins(10, 8, 10, 8)
        rb_layout.setSpacing(12)

        self._lbl_crop = QLabel("Select an anomaly row above to inspect its region crop.")
        self._lbl_crop.setAlignment(Qt.AlignCenter)  # type: ignore[arg-type]
        self._lbl_crop.setMinimumSize(180, 90)
        self._lbl_crop.setMaximumWidth(280)
        self._lbl_crop.setStyleSheet("background-color: #FFFFFF; border: 1px solid #DCE3E8; border-radius: 4px; color: #71808E; font-size: 11px;")
        rb_layout.addWidget(self._lbl_crop)

        self._lbl_anom_detail = QLabel("No region selected.")
        self._lbl_anom_detail.setWordWrap(True)
        self._lbl_anom_detail.setAlignment(Qt.AlignTop | Qt.AlignLeft)  # type: ignore[arg-type]
        self._lbl_anom_detail.setStyleSheet("font-size: 12px; color: #4A5568; border: none; background: transparent;")
        rb_layout.addWidget(self._lbl_anom_detail, 1)
        self._region_box.hide()
        ac_layout.addWidget(self._region_box)

        layout.addWidget(anom_card)
        layout.addStretch()

        scroll.setWidget(container)
        outer.addWidget(scroll)

    def apply_result(self, res: ModuleExaminationResult):
        self._last_result = res
        self._lbl_track.set_pill(f"Track: {res.track_used}", "#F1F5F9", "#4A5568", "#DCE3E8")
        self._lbl_conf.set_pill(f"Confidence: {res.confidence:.1f}% ({res.elapsed_ms:.0f} ms)", "#F0FDFA", "#0F766E", "#99F6E4")
        self._lbl_summary.setText(res.summary or res.error or "Completed.")

        for m in res.metrics:
            key = m.get("key", "")
            row = self._metric_rows.get(key)
            if row is not None:
                row.update_metric(
                    m.get("measured_value", "—"),
                    m.get("baseline_value", "N/A"),
                    m.get("status", "Inconclusive"),
                )

        self._anomalies = list(res.anomalies or [])
        self._selected_anomaly = None
        self._btn_send_anomaly.setEnabled(False)
        self._region_box.hide()
        self._lbl_anom_count.setText(f"{len(self._anomalies)} flagged")

        self._anom_table.setRowCount(0)
        for r_idx, an in enumerate(self._anomalies):
            self._anom_table.insertRow(r_idx)
            pg_item = QTableWidgetItem(f"P.{an.get('page', 1)}")
            pg_item.setTextAlignment(Qt.AlignCenter)  # type: ignore[arg-type]
            met_item = QTableWidgetItem(an.get("metric", ""))
            obs_item = QTableWidgetItem(f"{an.get('observed', '')}  (Baseline: {an.get('baseline', '')})")
            conf_item = QTableWidgetItem(f"{an.get('confidence', 0):.1f}%")
            conf_item.setTextAlignment(Qt.AlignCenter)  # type: ignore[arg-type]
            sev = an.get("severity", "Medium")
            sev_item = QTableWidgetItem(sev)
            sev_item.setTextAlignment(Qt.AlignCenter)  # type: ignore[arg-type]
            if sev == "High":
                sev_item.setForeground(QColor("#991B1B"))
            elif sev == "Medium":
                sev_item.setForeground(QColor("#92400E"))
            else:
                sev_item.setForeground(QColor("#475569"))

            self._anom_table.setItem(r_idx, 0, pg_item)
            self._anom_table.setItem(r_idx, 1, met_item)
            self._anom_table.setItem(r_idx, 2, obs_item)
            self._anom_table.setItem(r_idx, 3, conf_item)
            self._anom_table.setItem(r_idx, 4, sev_item)

        TransitionHelper.fade_rise(self._lbl_track)
        TransitionHelper.fade_rise(self._lbl_conf)
        TransitionHelper.fade_rise(self._lbl_summary)
        if self._anomalies:
            TransitionHelper.fade_rise(self._anom_table)

    def reset(self):
        self._last_result = None
        self._anomalies.clear()
        self._selected_anomaly = None
        self._btn_send_anomaly.setEnabled(False)
        self._anom_table.setRowCount(0)
        self._lbl_anom_count.setText("0 flagged")
        self._region_box.hide()
        self._lbl_track.set_pill("Track: Ready", "#F1F5F9", "#4A5568", "#DCE3E8")
        self._lbl_conf.set_pill("Confidence: —", "#F0FDFA", "#0F766E", "#99F6E4")
        self._lbl_summary.setText("Run this examination module to compute forensic measurements and anomaly scoring.")
        for row in self._metric_rows.values():
            row.reset()

    def set_busy(self, busy: bool):
        self._btn_run.setEnabled(not busy)
        self._btn_run_all.setEnabled(not busy)
        self._btn_run.setText("Running…" if busy else self._run_label)

    def set_region_crop_pixmap(self, pixmap: Optional[QPixmap], detail_text: str):
        self._region_box.show()
        TransitionHelper.fade_rise(self._region_box)
        self._lbl_anom_detail.setText(detail_text)
        if pixmap and not pixmap.isNull():
            scaled = pixmap.scaled(260, 140, Qt.KeepAspectRatio, Qt.SmoothTransformation)  # type: ignore[arg-type]
            self._lbl_crop.setPixmap(scaled)
            self._lbl_crop.setText("")
        else:
            self._lbl_crop.setPixmap(QPixmap())
            self._lbl_crop.setText("Crop preview unavailable")

    def _on_table_selection_changed(self):
        sel = self._anom_table.selectionModel()
        rows = sel.selectedRows() if sel is not None else []
        if not rows:
            self._selected_anomaly = None
            self._btn_send_anomaly.setEnabled(False)
            self._region_box.hide()
            return
        idx = rows[0].row()
        if 0 <= idx < len(self._anomalies):
            an = self._anomalies[idx]
            self._selected_anomaly = an
            self._btn_send_anomaly.setEnabled(True)
            self.anomaly_row_selected.emit(an)

    def _on_send_selected_anomaly(self):
        if self._selected_anomaly is not None:
            self.send_anomaly_requested.emit(self.module_key, self._selected_anomaly)


# ════════════════════════════════════════════════════════════════════
# MAIN DOCUMENT EXAMINATION WIDGET (7 SUB-TABS + VERDICT BANNER)
# ════════════════════════════════════════════════════════════════════

class DocumentExaminationWidget(QWidget):
    """Complete 7-tab Document Examination workspace wired into Antordrishti ApplicationState."""

    finding_submitted = pyqtSignal(dict)
    anomaly_selected = pyqtSignal(dict)
    examination_completed = pyqtSignal(object)
    status_message = pyqtSignal(str)

    _TAB_SPECS = [
        (
            "typography", "Typography", "Run Typography Profiler",
            ["Font Family", "Font Size", "Font Weight", "Character Spacing",
             "Word Spacing", "Line Spacing", "Baseline Consistency", "Alignment"],
        ),
        (
            "writer_analysis", "Writer Analysis", "Run Writer Analysis",
            ["Dominant Slant Angle", "Stroke Width & Pen Pressure Index",
             "Letterform Aspect Ratio & Zone Proportions", "Spacing Rhythm Ratio",
             "Intra-Document Writer Consistency Score"],
        ),
        (
            "signature", "Signature", "Run Signature Analysis",
            ["Signature Region Detection & Isolation", "Line Quality & Fluency Index",
             "Pen Lift & Blunt Ending Count", "Geometric & Hu-Moment Profile",
             "Digital Copy-Paste / Duplicate Check"],
        ),
        (
            "handwriting", "Handwriting", "Run Handwriting Analysis",
            ["Script & Writing Style Classification", "Tremor & Hesitation Frequency",
             "Retouching & Overwriting Detection", "Baseline & Slant Drift"],
        ),
        (
            "text_layout", "Text Layout", "Run Text Layout Analysis",
            ["Document Grid & Margin Geometry", "Z-Order Occlusion & White-Out Detection",
             "Hidden / Off-Canvas / Zero-Size Text", "Table Cell & Column Alignment Integrity"],
        ),
        (
            "stamp_seal", "Stamp / Seal", "Run Stamp / Seal Analysis",
            ["Chromatic Ink Separation (CIELAB a*/b*)", "Geometric Symmetry & Concentricity",
             "Wet-Ink vs. Digital Overlay Classification", "Layer Order & Blending Verification"],
        ),
        (
            "printed_text", "Printed Text", "Run Printed Text Analysis",
            ["Edge Sharpness & Print Technology Profile", "Satellite Toner Speckle Density",
             "2D FFT Banding & Halftone Frequency", "Local Background Noise & Compression Consistency"],
        ),
    ]

    def __init__(self, parent=None):
        super().__init__(parent)
        self._current_context = None
        self._file_path: str = ""
        self._evidence_id: str = ""
        self._case_id: str = ""
        self._sha256: str = ""

        self._tab_panes: Dict[str, _ModuleTabPane] = {}
        self._module_results: Dict[str, ModuleExaminationResult] = {}
        self._active_worker: Optional[DocumentExaminationWorker] = None
        self._retired_workers: List[DocumentExaminationWorker] = []
        self._request_id: int = 0
        self._finding_seq: int = 1
        self._evidence_header = None

        self._setup_ui()

    def set_evidence_header(self, header):
        """Attach an optional EvidenceHeader instance for verdict & busy synchronization."""
        self._evidence_header = header
        if hasattr(self, "_verdict_banner"):
            self._verdict_banner.setVisible(header is None)

    def _resolve_evidence_header(self):
        """Return explicit header or discover PdfForensicsWorkspace._evidence_header via parent chain."""
        if self._evidence_header is not None:
            return self._evidence_header
        p = self.parent()
        while p is not None:
            hdr = getattr(p, "_evidence_header", None)
            if hdr is not None:
                self._evidence_header = hdr
                return hdr
            p = p.parent() if callable(getattr(p, "parent", None)) else None
        return None

    def _sync_header_verdict(self, verdict: str, risk_score: float = 0.0, flag_count: int = 0):
        hdr = self._resolve_evidence_header()
        if hdr is not None and hasattr(hdr, "set_verdict"):
            try:
                hdr.set_verdict(verdict, risk_score, flag_count)
            except RuntimeError:
                pass

    def _sync_header_busy(self, busy: bool):
        hdr = self._resolve_evidence_header()
        if hdr is not None and hasattr(hdr, "set_run_all_busy"):
            try:
                hdr.set_run_all_busy(busy)
            except RuntimeError:
                pass

    def _setup_ui(self):
        self.setStyleSheet(f"background-color: {_DOC_CANVAS};")
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 6, 0, 0)
        root.setSpacing(0)

        # ── Verdict Banner: Risk metrics + severity bar ──────────
        # Visible in standalone/image mode; automatically hidden when
        # embedded inside PdfForensicsWorkspace (which has EvidenceHeader).
        self._verdict_banner = QFrame()
        self._verdict_banner.setStyleSheet("QFrame { background-color: #FFFFFF; border: 1px solid #DCE3E8; border-radius: 6px; }")
        b_layout = QVBoxLayout(self._verdict_banner)
        b_layout.setContentsMargins(18, 12, 18, 12)
        b_layout.setSpacing(6)

        top_row = QHBoxLayout()
        top_row.setSpacing(10)

        lbl_head = QLabel("VERDICT")
        lbl_head.setStyleSheet("font-size: 10px; font-weight: 700; color: #71808E; letter-spacing: 0.6px; border: none;")
        top_row.addWidget(lbl_head)

        self._lbl_verdict_pill = _PillLabel("Not Analysed")
        self._apply_verdict_pill("Not Analysed")
        top_row.addWidget(self._lbl_verdict_pill)

        self._lbl_risk_info = QLabel("Risk: —  •  Flags: 0")
        self._lbl_risk_info.setStyleSheet("font-size: 12px; font-weight: 500; color: #17212D; border: none;")
        top_row.addWidget(self._lbl_risk_info)

        self._risk_bar = SeverityBar()
        top_row.addWidget(self._risk_bar, 0, Qt.AlignVCenter)  # type: ignore[arg-type]
        top_row.addStretch()

        self._lbl_evidence = QLabel("No active evidence loaded")
        self._lbl_evidence.setStyleSheet("font-size: 11px; color: #71808E; border: none;")
        self._lbl_evidence.hide()

        self._btn_banner_run_all = QPushButton("Run All 7 Modules")
        self._btn_banner_run_all.setFixedHeight(36)
        self._btn_banner_run_all.setCursor(QCursor(Qt.PointingHandCursor))  # type: ignore[arg-type]
        self._btn_banner_run_all.setStyleSheet("""
            QPushButton {
                background-color: #229D91; color: #FFFFFF;
                border: 1px solid #229D91; border-radius: 6px;
                padding: 0px 16px; font-size: 12px; font-weight: 700;
            }
            QPushButton:hover { background-color: #1B7E74; border-color: #1B7E74; }
            QPushButton:pressed { background-color: #166860; border-color: #166860; }
            QPushButton:disabled { background-color: #94A3B8; border-color: #94A3B8; color: #FFFFFF; }
        """)
        self._btn_banner_run_all.clicked.connect(self.run_all_modules)
        top_row.addWidget(self._btn_banner_run_all)

        b_layout.addLayout(top_row)
        root.addWidget(self._verdict_banner)

        # Inline progress bar + status message (always available, even when
        # _verdict_banner is hidden under EvidenceHeader)
        prog_strip = QWidget()
        prog_strip.setStyleSheet("background: transparent;")
        prog_row = QHBoxLayout(prog_strip)
        prog_row.setContentsMargins(0, 4, 0, 0)
        prog_row.setSpacing(10)
        self._progress = QProgressBar()
        self._progress.setFixedHeight(5)
        self._progress.setRange(0, 100)
        self._progress.setTextVisible(False)
        self._progress.setStyleSheet(
            "QProgressBar { background: #E8EEF3; border: none; border-radius: 2px; }"
            "QProgressBar::chunk { background: #229D91; border-radius: 2px; }"
        )
        self._progress.hide()
        prog_row.addWidget(self._progress, 1)

        self._lbl_prog_status = QLabel("")
        self._lbl_prog_status.setStyleSheet("font-size: 11px; color: #166860; font-weight: 600; border: none;")
        self._lbl_prog_status.hide()
        prog_row.addWidget(self._lbl_prog_status)
        root.addWidget(prog_strip)

        # ── Sub-Module Pill Selector Row (spec §D) ───────────────
        self._pill_row = QWidget()
        self._pill_row.setStyleSheet("background: transparent;")
        pill_layout = QHBoxLayout(self._pill_row)
        pill_layout.setContentsMargins(0, 10, 0, 10)
        pill_layout.setSpacing(8)

        self._tab_stack = QStackedWidget()
        self._tab_stack.setStyleSheet("QStackedWidget { background: transparent; border: none; }")

        self._pill_group = QButtonGroup(self)
        self._pill_group.setExclusive(True)
        self._pill_buttons: Dict[str, QPushButton] = {}
        self._module_order: List[str] = []
        _PILL_ON = """
            QPushButton {
                background-color: #E8F5F4; border: 1px solid #229D91;
                border-radius: 5px; color: #166860;
                font-size: 12px; font-weight: 700; padding: 0px 14px;
            }
        """
        _PILL_OFF = """
            QPushButton {
                background-color: #FFFFFF; border: 1px solid #DCE3E8;
                border-radius: 5px; color: #4A5568;
                font-size: 12px; font-weight: 500; padding: 0px 14px;
            }
            QPushButton:hover { background-color: #F8FAFC; border-color: #B8E2DE; color: #166860; }
        """
        self._PILL_ON = _PILL_ON
        self._PILL_OFF = _PILL_OFF

        for mod_key, tab_title, btn_label, metric_keys in self._TAB_SPECS:
            pane = _ModuleTabPane(mod_key, f"{tab_title} Examination", btn_label, metric_keys)
            pane.run_module_requested.connect(self.run_single_module)
            pane.run_all_requested.connect(self.run_all_modules)
            pane.add_finding_requested.connect(self._on_add_manual_finding)
            pane.send_anomaly_requested.connect(self._on_push_anomaly_to_findings)
            pane.anomaly_row_selected.connect(lambda an, mk=mod_key: self._on_anomaly_selected(mk, an))
            self._tab_panes[mod_key] = pane
            self._module_order.append(mod_key)
            self._tab_stack.addWidget(pane)

            pill = QPushButton(tab_title)
            pill.setCheckable(True)
            pill.setFixedHeight(30)
            pill.setCursor(QCursor(Qt.PointingHandCursor))  # type: ignore[arg-type]
            pill.setStyleSheet(_PILL_OFF)
            pill.clicked.connect(lambda _c=False, mk=mod_key: self._select_module(mk))
            self._pill_group.addButton(pill)
            self._pill_buttons[mod_key] = pill
            pill_layout.addWidget(pill)

        pill_layout.addStretch(1)
        root.addWidget(self._pill_row)
        root.addWidget(self._tab_stack, 1)
        self._select_module(self._module_order[0] if self._module_order else "typography")

    def _select_module(self, module_key: str):
        if module_key not in self._tab_panes:
            return
        idx = self._module_order.index(module_key)
        self._tab_stack.setCurrentIndex(idx)
        for mk, pill in self._pill_buttons.items():
            active = mk == module_key
            pill.setChecked(active)
            pill.setStyleSheet(self._PILL_ON if active else self._PILL_OFF)
        TransitionHelper.fade_rise(self._tab_stack.currentWidget())

    def _apply_verdict_pill(self, verdict: str):
        bg, fg, txt = _badge_style(verdict)
        border = {"#FEF2F2": "#FECACA", "#ECFDF5": "#A7F3D0", "#FFFBEB": "#FDE68A"}.get(bg, "#DCE3E8")
        self._lbl_verdict_pill.set_pill(txt, bg, fg, border)

    # ── Context Synchronization ─────────────────────────────────

    def set_current_context(self, context):
        """Sync active Case, Evidence, and Document from ApplicationState."""
        self._current_context = context
        doc = context.document if context else None
        ev = context.evidence if context else None
        case = context.case if context else None

        if not doc or not getattr(doc, "file_path", ""):
            self._clear_workspace()
            return

        new_path = doc.file_path
        new_sha = getattr(doc, "sha256", "") or (getattr(ev, "sha256", "") if ev else "")
        new_ev_id = getattr(ev, "evidence_id", "") if ev else ""
        new_case_id = getattr(case, "case_id", "") if case else ""

        changed = (new_path != self._file_path or new_sha != self._sha256 or new_ev_id != self._evidence_id)
        if changed:
            self._cancel_active_worker()
            self._request_id += 1
        self._file_path = new_path
        self._sha256 = new_sha
        self._evidence_id = new_ev_id
        self._case_id = new_case_id

        fname = getattr(doc, "file_name", "") or os.path.basename(new_path)
        ftype = "PDF" if new_path.lower().endswith(".pdf") else "Image"
        self._lbl_evidence.setText(f"Active: {fname} ({ftype} | {new_ev_id or 'Local'})")

        if changed:
            self._reset_results()

    def _cancel_active_worker(self):
        if self._active_worker and self._active_worker.isRunning():
            self._active_worker.cancel()
            old_w = self._active_worker
            self._retired_workers.append(old_w)
            old_w.finished.connect(lambda w=old_w: self._cleanup_retired_worker(w))
        self._active_worker = None
        self._set_busy(False)
        self._progress.hide()
        self._lbl_prog_status.hide()

    def set_evidence_file(self, file_path: str, evidence_id: str = "", case_id: str = "", sha256: str = ""):
        """Standalone evidence setter for direct testing or direct file routing."""
        if file_path != self._file_path:
            self._cancel_active_worker()
            self._request_id += 1
            self._reset_results()
        self._file_path = file_path or ""
        self._evidence_id = evidence_id
        self._case_id = case_id
        self._sha256 = sha256
        fname = os.path.basename(self._file_path) if self._file_path else "No evidence"
        self._lbl_evidence.setText(f"Active: {fname}")

    def _clear_workspace(self):
        self._cancel_active_worker()
        self._request_id += 1
        self._file_path = ""
        self._evidence_id = ""
        self._case_id = ""
        self._sha256 = ""
        self._lbl_evidence.setText("No active evidence loaded")
        self._reset_results()

    def _reset_results(self):
        self._module_results.clear()
        self._apply_verdict_pill("Not Analysed")
        self._lbl_risk_info.setText("Risk: —  •  Flags: 0")
        self._risk_bar.setValue(0)
        self._risk_bar.set_filled_color("#EF4444")
        for pane in self._tab_panes.values():
            pane.reset()
        self._sync_header_verdict("Not Analysed", 0.0, 0)

    # ── Execution Triggers ──────────────────────────────────────

    def run_single_module(self, module_key: str):
        if not self._file_path or not os.path.exists(self._file_path):
            QMessageBox.information(self, "Document Examination", "Please open a PDF or image document first.")
            return
        self._launch_worker(module_key=module_key, run_all=False)

    def run_all_modules(self):
        if not self._file_path or not os.path.exists(self._file_path):
            QMessageBox.information(self, "Document Examination", "Please open a PDF or image document first.")
            return
        self._launch_worker(module_key=None, run_all=True)

    def _launch_worker(self, module_key: Optional[str], run_all: bool):
        self._request_id += 1
        req_id = self._request_id

        if self._active_worker and self._active_worker.isRunning():
            self._active_worker.cancel()
            old_w = self._active_worker
            self._retired_workers.append(old_w)
            old_w.finished.connect(lambda w=old_w: self._cleanup_retired_worker(w))

        self._set_busy(True)
        self._progress.setValue(5)
        self._progress.show()
        self._lbl_prog_status.setText("Starting analysis...")
        self._lbl_prog_status.show()

        worker = DocumentExaminationWorker(
            file_path=self._file_path,
            evidence_id=self._evidence_id,
            case_id=self._case_id,
            sha256=self._sha256,
            module_key=module_key,
            run_all=run_all,
            request_id=req_id,
        )
        worker.progress_updated.connect(self._on_progress)
        worker.module_finished.connect(self._on_module_finished)
        worker.all_finished.connect(self._on_all_finished)
        worker.error_occurred.connect(self._on_worker_error)
        self._active_worker = worker
        worker.start()

    def _cleanup_retired_worker(self, w: DocumentExaminationWorker):
        if w in self._retired_workers:
            self._retired_workers.remove(w)

    def _set_busy(self, busy: bool):
        self._btn_banner_run_all.setEnabled(not busy)
        self._btn_banner_run_all.setText("Running…" if busy else "Run All 7 Modules")
        self._sync_header_busy(busy)
        for pane in self._tab_panes.values():
            pane.set_busy(busy)

    def _on_progress(self, pct: int, msg: str):
        self._progress.setValue(max(0, min(100, pct)))
        self._lbl_prog_status.setText(msg)
        self.status_message.emit(msg)

    def _on_module_finished(self, module_key: str, res: ModuleExaminationResult):
        req_id = getattr(res, "_request_id", self._request_id)
        if req_id != self._request_id:
            return
        self._set_busy(False)
        self._progress.hide()
        self._lbl_prog_status.hide()

        self._module_results[module_key] = res
        pane = self._tab_panes.get(module_key)
        if pane:
            pane.apply_result(res)
        self._refresh_global_banner()
        self.examination_completed.emit(res)

    def _on_all_finished(self, report: FullExaminationReport):
        req_id = getattr(report, "_request_id", self._request_id)
        if req_id != self._request_id:
            return
        self._set_busy(False)
        self._progress.hide()
        self._lbl_prog_status.hide()

        if report.error_message and not any(r.metrics for r in report.results.values()):
            QMessageBox.warning(self, "Document Examination Notice", report.error_message)

        for mod_key, res in report.results.items():
            self._module_results[mod_key] = res
            pane = self._tab_panes.get(mod_key)
            if pane:
                pane.apply_result(res)

        self._refresh_global_banner(report)
        self.examination_completed.emit(report)

    def _on_worker_error(self, err_msg: str):
        sender_w = self.sender()
        if sender_w is not None and sender_w is not self._active_worker:
            return
        self._set_busy(False)
        self._progress.hide()
        self._lbl_prog_status.hide()
        QMessageBox.warning(self, "Document Examination Error", f"Analysis encountered an error:\n{err_msg}")

    def shutdown_workers(self, timeout_ms: int = 2000):
        """Safely cancel and wait on workers before application exit."""
        self._cancel_active_worker()
        for w in list(self._retired_workers):
            if w.isRunning():
                w.cancel()
                w.wait(timeout_ms)
        self._retired_workers.clear()

    def _refresh_global_banner(self, report: Optional[FullExaminationReport] = None):
        if report is None:
            report = FullExaminationReport(file_path=self._file_path, results=dict(self._module_results))
            DocumentExaminationEngine.recompute_verdict(report)

        self._apply_verdict_pill(report.overall_verdict)
        self._lbl_risk_info.setText(f"Risk: {report.risk_score:.0f}%  |  Flags: {report.total_anomalies}")
        self._risk_bar.setValueAnimated(int(round(report.risk_score)))
        TransitionHelper.fade_rise(self._lbl_verdict_pill)

        chunk_color = "#229D91"
        if report.overall_verdict == "Tampering Indicators Detected":
            chunk_color = "#EF4444"
        elif report.overall_verdict == "Minor Anomalies":
            chunk_color = "#D97706"
        elif report.overall_verdict == "Inconclusive":
            chunk_color = "#64748B"
        if hasattr(self._risk_bar, "set_filled_color"):
            self._risk_bar.set_filled_color(chunk_color)
        self._sync_header_verdict(report.overall_verdict, report.risk_score, report.total_anomalies)

    # ── Region Crop Preview & Findings Bridge ───────────────────

    def _on_anomaly_selected(self, module_key: str, anomaly: Dict[str, Any]):
        self.anomaly_selected.emit(anomaly)
        pane = self._tab_panes.get(module_key)
        if not pane:
            return
        detail = (
            f"<b>{anomaly.get('metric', '')}</b> ({anomaly.get('severity', 'Medium')} Severity | "
            f"Confidence {anomaly.get('confidence', 0):.1f}%)<br>"
            f"<b>Page:</b> {anomaly.get('page', 1)} &nbsp;|&nbsp; <b>BBox (px):</b> {anomaly.get('bbox', [])}<br>"
            f"<b>Observed:</b> {anomaly.get('observed', '')} &nbsp;|&nbsp; <b>Baseline:</b> {anomaly.get('baseline', '')}<br><br>"
            f"{anomaly.get('detail', '')}"
        )
        pm = self._render_bbox_crop(int(anomaly.get("page", 1)), anomaly.get("bbox", []))
        pane.set_region_crop_pixmap(pm, detail)

    def _render_bbox_crop(self, page_num: int, bbox: List[float]) -> Optional[QPixmap]:
        if not self._file_path or not os.path.exists(self._file_path) or not bbox or len(bbox) < 4:
            return None
        try:
            bgr = None
            if self._file_path.lower().endswith(".pdf"):
                if not HAS_FITZ or fitz is None:
                    return None
                doc = fitz.open(self._file_path)
                try:
                    idx = max(0, min(len(doc) - 1, page_num - 1))
                    pix = doc[idx].get_pixmap(matrix=fitz.Matrix(300.0 / 72.0, 300.0 / 72.0), alpha=False)
                    rgb = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, pix.n).copy()
                    bgr = cv2.cvtColor(rgb[:, :, :3], cv2.COLOR_RGB2BGR)
                finally:
                    doc.close()
            else:
                raw = np.fromfile(self._file_path, dtype=np.uint8)
                bgr = cv2.imdecode(raw, cv2.IMREAD_COLOR)

            if bgr is None or bgr.size == 0:
                return None

            h, w = bgr.shape[:2]
            x0, y0, x1, y1 = (int(bbox[0]), int(bbox[1]), int(bbox[2]), int(bbox[3]))
            pad = 28
            cx0 = max(0, x0 - pad)
            cy0 = max(0, y0 - pad)
            cx1 = min(w, max(cx0 + 20, x1 + pad))
            cy1 = min(h, max(cy0 + 20, y1 + pad))

            crop = bgr[cy0:cy1, cx0:cx1].copy()
            # Highlight exact bbox inside crop
            cv2.rectangle(
                crop,
                (max(0, x0 - cx0), max(0, y0 - cy0)),
                (min(crop.shape[1] - 1, x1 - cx0), min(crop.shape[0] - 1, y1 - cy0)),
                (110, 118, 15), 2,
            )
            rgb_crop = cv2.cvtColor(crop, cv2.COLOR_BGR2RGB)
            ch, cw = rgb_crop.shape[:2]
            qimg = QImage(rgb_crop.data, cw, ch, cw * 3, QImage.Format_RGB888).copy()  # type: ignore[call-overload,arg-type]
            return QPixmap.fromImage(qimg)
        except Exception:
            return None

    def _on_push_anomaly_to_findings(self, module_key: str, anomaly: Dict[str, Any]):
        fid = f"DOCEX-{self._finding_seq:03d}"
        self._finding_seq += 1
        sev_raw = str(anomaly.get("severity", "Medium")).lower()
        sev = sev_raw if sev_raw in ("high", "medium", "low") else "medium"
        desc = (
            f"{anomaly.get('detail', '')}\n"
            f"Observed: {anomaly.get('observed', '')} | Baseline: {anomaly.get('baseline', '')} | "
            f"Page {anomaly.get('page', 1)} BBox {anomaly.get('bbox', [])}\n"
            f"Evidence: {self._evidence_id or os.path.basename(self._file_path)} | SHA-256: {self._sha256[:16] or 'N/A'}"
        )
        payload = {
            "finding_id": fid,
            "title": f"{anomaly.get('module', module_key)}: {anomaly.get('metric', 'Anomaly')}",
            "severity": sev,
            "description": desc,
            "source": f"Document Examination ({anomaly.get('module', module_key)})",
            "module": module_key,
            "page": anomaly.get("page", 1),
            "bbox": anomaly.get("bbox", []),
            "evidence_id": self._evidence_id,
            "sha256": self._sha256,
        }
        self.finding_submitted.emit(payload)
        self.status_message.emit(f"Added finding {fid} ({payload['title']}) to Case Findings.")

    def _on_add_manual_finding(self, module_key: str):
        res = self._module_results.get(module_key)
        if res is None:
            QMessageBox.information(
                self, "Add Finding",
                "Run the examination module first so measured metrics can be attached to the finding."
            )
            return
        fid = f"DOCEX-{self._finding_seq:03d}"
        self._finding_seq += 1
        sev = "high" if res.status == "Anomaly Detected" else ("medium" if res.status == "Warning" else "info")
        metrics_lines = "; ".join(f"{m['key']}={m['measured_value']}" for m in res.metrics[:4])
        desc = (
            f"{res.summary}\nKey Measurements: {metrics_lines}\n"
            f"Evidence: {self._evidence_id or os.path.basename(self._file_path)} | SHA-256: {self._sha256[:16] or 'N/A'}"
        )
        payload = {
            "finding_id": fid,
            "title": f"{res.module_title} ({res.status})",
            "severity": sev,
            "description": desc,
            "source": f"Document Examination ({res.track_used})",
            "module": module_key,
            "page": 1,
            "bbox": [],
            "evidence_id": self._evidence_id,
            "sha256": self._sha256,
        }
        self.finding_submitted.emit(payload)
        self.status_message.emit(f"Added summary finding {fid} to Case Findings.")
