"""
Antordrishti — Document Forensics Page (Tabbed)
Professional questioned document forensics workspace with PDF and Image modules.
"""

import os
import logging
from typing import Optional, Dict, Any

from PyQt5.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QTabWidget,
    QFrame, QStackedWidget, QPushButton
)
from PyQt5.QtCore import Qt, pyqtSignal
from PyQt5.QtGui import QCursor

from app.theme import Colors, Spacing, Bg, Border, Text, Brand
from ui.widgets.common import (
    SectionLabel, ActionButton, EngineNotConnectedWidget, InfoRow, Separator
)
from ui.pages.pdf_forensics_page import PdfForensicsWorkspace
from ui.widgets.doc_exam_widget import DocumentExaminationWidget

logger = logging.getLogger("antordrishti.doc_forensics")


class ModuleSelector(QFrame):
    """Professional module selector for PDF vs Image forensics."""
    
    module_changed = pyqtSignal(str)  # "pdf" or "image"
    
    def __init__(self, parent=None):
        super().__init__(parent)
        self._current_module = "pdf"
        self.setFixedHeight(52)
        self.setStyleSheet(f"""
            ModuleSelector {{
                background-color: {Bg.SECONDARY};
                border-bottom: 1px solid {Border.DEFAULT};
            }}
        """)
        
        layout = QHBoxLayout(self)
        layout.setContentsMargins(16, 8, 16, 8)
        layout.setSpacing(8)
        
        # PDF Module Button
        self._pdf_btn = QPushButton("PDF FORENSICS")
        self._pdf_btn.setCheckable(True)
        self._pdf_btn.setChecked(True)
        self._pdf_btn.setCursor(QCursor(Qt.PointingHandCursor))
        self._pdf_btn.setFixedHeight(34)
        self._pdf_btn.clicked.connect(lambda: self._select_module("pdf"))
        self._pdf_btn.setStyleSheet(f"""
            QPushButton {{
                background-color: {Brand.TEAL};
                color: {Text.INVERSE};
                border: 1px solid {Brand.TEAL_HOVER};
                border-radius: 4px;
                padding: 6px 18px;
                font-size: 12px;
                font-weight: 700;
                letter-spacing: 0.5px;
            }}
            QPushButton:hover {{
                background-color: {Brand.TEAL_HOVER};
            }}
            QPushButton:checked {{
                background-color: {Brand.TEAL};
                border-color: {Brand.TEAL};
            }}
        """)
        layout.addWidget(self._pdf_btn)
        
        # Image Module Button
        self._image_btn = QPushButton("IMAGE FORENSICS")
        self._image_btn.setCheckable(True)
        self._image_btn.setCursor(QCursor(Qt.PointingHandCursor))
        self._image_btn.setFixedHeight(34)
        self._image_btn.clicked.connect(lambda: self._select_module("image"))
        self._image_btn.setStyleSheet(f"""
            QPushButton {{
                background-color: transparent;
                color: {Text.SECONDARY};
                border: 1px solid {Border.DEFAULT};
                border-radius: 4px;
                padding: 6px 18px;
                font-size: 12px;
                font-weight: 600;
                letter-spacing: 0.5px;
            }}
            QPushButton:hover {{
                background-color: {Bg.HOVER};
                border-color: {Border.DARK};
                color: {Text.PRIMARY};
            }}
            QPushButton:checked {{
                background-color: {Brand.TEAL};
                color: {Text.INVERSE};
                border-color: {Brand.TEAL};
            }}
        """)
        layout.addWidget(self._image_btn)
        
        layout.addStretch()
        
        # Status indicator
        self._status_label = QLabel("PDF Examination Active")
        self._status_label.setStyleSheet(f"""
            font-size: 11px;
            color: {Text.TERTIARY};
        """)
        layout.addWidget(self._status_label)
        
    def _select_module(self, module: str):
        if module == self._current_module:
            return
        self._current_module = module
        
        self._pdf_btn.setChecked(module == "pdf")
        self._image_btn.setChecked(module == "image")
        
        if module == "pdf":
            self._status_label.setText("PDF Examination Active")
            self._pdf_btn.setStyleSheet(f"""
                QPushButton {{
                    background-color: {Brand.TEAL};
                    color: {Text.INVERSE};
                    border: 1px solid {Brand.TEAL_HOVER};
                    border-radius: 4px;
                    padding: 6px 18px;
                    font-size: 12px;
                    font-weight: 700;
                    letter-spacing: 0.5px;
                }}
                QPushButton:hover {{
                    background-color: {Brand.TEAL_HOVER};
                }}
            """)
            self._image_btn.setStyleSheet(f"""
                QPushButton {{
                    background-color: transparent;
                    color: {Text.SECONDARY};
                    border: 1px solid {Border.DEFAULT};
                    border-radius: 4px;
                    padding: 6px 18px;
                    font-size: 12px;
                    font-weight: 600;
                    letter-spacing: 0.5px;
                }}
                QPushButton:hover {{
                    background-color: {Bg.HOVER};
                    border-color: {Border.DARK};
                    color: {Text.PRIMARY};
                }}
            """)
        else:
            self._status_label.setText("Image Examination Active")
            self._image_btn.setStyleSheet(f"""
                QPushButton {{
                    background-color: {Brand.TEAL};
                    color: {Text.INVERSE};
                    border: 1px solid {Brand.TEAL_HOVER};
                    border-radius: 4px;
                    padding: 6px 18px;
                    font-size: 12px;
                    font-weight: 700;
                    letter-spacing: 0.5px;
                }}
                QPushButton:hover {{
                    background-color: {Brand.TEAL_HOVER};
                }}
            """)
            self._pdf_btn.setStyleSheet(f"""
                QPushButton {{
                    background-color: transparent;
                    color: {Text.SECONDARY};
                    border: 1px solid {Border.DEFAULT};
                    border-radius: 4px;
                    padding: 6px 18px;
                    font-size: 12px;
                    font-weight: 600;
                    letter-spacing: 0.5px;
                }}
                QPushButton:hover {{
                    background-color: {Bg.HOVER};
                    border-color: {Border.DARK};
                    color: {Text.PRIMARY};
                }}
            """)
            
        self.module_changed.emit(module)
        
    def set_module(self, module: str):
        """Programmatically set the active module."""
        if module != self._current_module:
            self._select_module(module)
            
    def get_module(self) -> str:
        return self._current_module


def _make_doc_tab(title: str, items: list) -> QWidget:
    w = QWidget()
    layout = QVBoxLayout(w)
    layout.setContentsMargins(Spacing.MD, Spacing.MD, Spacing.MD, Spacing.MD)
    layout.setSpacing(Spacing.SM)
    layout.addWidget(SectionLabel(title))
    for label in items:
        layout.addWidget(InfoRow(label, "Not Analysed"))
    layout.addWidget(Separator())
    layout.addWidget(ActionButton(f"Run {title}", primary=True))
    layout.addWidget(ActionButton("Add Finding"))
    layout.addStretch()
    return w


class DocumentForensicsPage(QWidget):
    """Document Forensics tabbed page with PDF and Image modules."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._current_context = None
        self._file_type = None  # "pdf" or "image"
        
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        
        # Module Selector
        self._module_selector = ModuleSelector()
        self._module_selector.module_changed.connect(self._on_module_changed)
        layout.addWidget(self._module_selector)
        
        # Stacked content for modules
        self._content_stack = QStackedWidget()
        
        # PDF Forensics Workspace
        self._pdf_workspace = PdfForensicsWorkspace()
        self._pdf_legacy_tabs = self._build_pdf_workspace()
        self._pdf_workspace._module_tabs.addTab(self._pdf_legacy_tabs, "Document Examination")
        self._content_stack.addWidget(self._pdf_workspace)
        
        # Image Forensics Placeholder
        self._image_placeholder = self._build_image_placeholder()
        self._content_stack.addWidget(self._image_placeholder)
        
        layout.addWidget(self._content_stack, 1)
        
    def _build_pdf_workspace(self) -> QWidget:
        """Build the 7-module Dual-Track Document Examination workspace."""
        self._doc_exam_widget = DocumentExaminationWidget()
        self._doc_exam_widget.finding_submitted.connect(self._on_doc_exam_finding_submitted)
        if hasattr(self, "_pdf_workspace") and self._pdf_workspace is not None:
            self._pdf_workspace._doc_exam_widget = self._doc_exam_widget
            hdr = getattr(self._pdf_workspace, "_evidence_header", None)
            if hdr is not None:
                self._doc_exam_widget.set_evidence_header(hdr)
        return self._doc_exam_widget

    def _build_image_placeholder(self) -> QWidget:
        """Build Track B Document Examination workspace for raster image evidence."""
        self._image_exam_widget = DocumentExaminationWidget()
        self._image_exam_widget.finding_submitted.connect(self._on_doc_exam_finding_submitted)
        return self._image_exam_widget

    def _on_doc_exam_finding_submitted(self, payload: Dict[str, Any]):
        """Bridge Document Examination findings directly into PdfForensicsWorkspace Findings tab."""
        try:
            findings_panel = getattr(self._pdf_workspace, "_findings_panel", None)
            if findings_panel is not None and hasattr(findings_panel, "add_finding"):
                findings_panel.add_finding(
                    finding_id=payload.get("finding_id", "DOCEX-001"),
                    title=payload.get("title", "Document Examination Finding"),
                    severity=payload.get("severity", "medium"),
                    description=payload.get("description", ""),
                    source=payload.get("source", "Document Examination"),
                )
            case_id = getattr(self._current_context.case, "case_id", "") if (self._current_context and self._current_context.case) else ""
            ev_id = getattr(self._current_context.evidence, "evidence_id", "") if (self._current_context and self._current_context.evidence) else ""
            if ev_id:
                try:
                    from services.db_service import get_db
                    get_db().add_processing_history(
                        case_id, ev_id,
                        f"Document Examination Finding ({payload.get('finding_id', '')})",
                        payload,
                    )
                except Exception:
                    pass
        except Exception as e:
            logger.warning(f"Failed forwarding Document Examination finding: {e}")

    def _on_module_changed(self, module: str):
        if module == "pdf":
            self._content_stack.setCurrentIndex(0)
        else:
            self._content_stack.setCurrentIndex(1)

    def set_workspace_mode(self, mode: str):
        """Hide the top image switcher when inside the dedicated PDF Forensics workspace."""
        mode = (mode or "").strip().lower()
        if hasattr(self, "_module_selector"):
            self._module_selector.setVisible(mode != "pdf")

    def set_current_context(self, context):
        """Set the current document context while keeping PDF and Image workspaces isolated."""
        self._current_context = context

        if not context or not context.document:
            if hasattr(self._pdf_workspace, "set_current_context"):
                self._pdf_workspace.set_current_context(context)
            if hasattr(self, "_doc_exam_widget"):
                self._doc_exam_widget.set_current_context(context)
            if hasattr(self, "_image_exam_widget"):
                self._image_exam_widget.set_current_context(context)
            return

        doc = context.document
        file_path = getattr(doc, "file_path", "") or ""
        file_type = getattr(doc, "file_type", "") or ""
        is_pdf = (file_type.upper() == "PDF" or file_path.lower().endswith(".pdf"))

        if is_pdf:
            if hasattr(self._pdf_workspace, "set_current_context"):
                self._pdf_workspace.set_current_context(context)
            if hasattr(self, "_doc_exam_widget"):
                self._doc_exam_widget.set_current_context(context)
            self._file_type = "pdf"
            self._module_selector.set_module("pdf")
        else:
            if hasattr(self, "_image_exam_widget"):
                self._image_exam_widget.set_current_context(context)
            self._file_type = "image"
            self._module_selector.set_module("image")
