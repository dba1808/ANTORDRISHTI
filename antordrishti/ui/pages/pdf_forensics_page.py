"""
Antordrishti — Professional PDF Forensics Examination Workspace
Comprehensive PDF forensic analysis with professional property inspectors,
structured metadata display, and forensic findings presentation.
"""

import os
import json
import logging
from typing import Optional, Dict, Any, List, Tuple

from PyQt5.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QFrame,
    QScrollArea, QSplitter, QTabWidget, QTableWidget, QTableWidgetItem,
    QHeaderView, QTextEdit, QMessageBox, QFileDialog, QLineEdit,
    QComboBox, QGridLayout, QSizePolicy, QStackedWidget, QButtonGroup,
    QAbstractItemView
)
from PyQt5.QtCore import Qt, pyqtSignal, QSize, QRect
from PyQt5.QtGui import QColor, QFont, QCursor

from app.theme import Colors, Fonts, Spacing, Bg, Border, Text, Brand
from ui.widgets.common import ActionButton, Separator, SectionLabel
from ui.widgets.forensic_widgets import (
    PropertyInspectorSection, EvidenceHeader, ForensicFindingCard,
    FindingIndicator, PropertyRow, XmpNamespaceSection,
    TransitionHelper
)

logger = logging.getLogger("antordrishti.pdf_forensics")

_CANVAS = "#F3F6F8"


class _UnderlineTabStrip(QWidget):
    """4-tab underline navigation bar with a sliding 2.5px teal indicator.

    Visual replacement for QTabWidget's tab bar: keeps the same public
    surface the workspace uses (``addTab`` widget + title, ``currentIndex``,
    ``setCurrentIndex``, ``count``, ``widget(index)``, ``currentChanged``).
    """

    currentChanged = pyqtSignal(int)
    _TAB_INACTIVE = """
        QPushButton { background: transparent; border: none; color: #71808E;
                      font-size: 13px; font-weight: 500; padding: 0px 16px; }
        QPushButton:hover { color: #17212D; }
    """
    _TAB_ACTIVE = """
        QPushButton { background: transparent; border: none; color: #17212D;
                      font-size: 13px; font-weight: 700; padding: 0px 16px; }
    """

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setFixedHeight(38)
        self._stack = QStackedWidget()
        self._stack.setStyleSheet(
            "QStackedWidget { background: transparent; border: none; }"
        )
        self._btn_group = QButtonGroup(self)
        self._btn_group.setExclusive(True)
        self._buttons: List[QPushButton] = []
        self._titles: List[str] = []
        self._current = -1
        self._suppress = False
        self._indicator = QFrame(self)
        self._indicator.setFixedHeight(3)
        self._indicator.setStyleSheet(
            "background-color: #229D91; border: none; border-radius: 1px;"
        )
        self._indicator.setAttribute(Qt.WA_TransparentForMouseEvents, True)  # type: ignore[arg-type]
        self._indicator.hide()
        self._row = QHBoxLayout(self)
        self._row.setContentsMargins(16, 0, 16, 0)
        self._row.setSpacing(4)
        self._row.addStretch(1)
        self._btn_group.buttonClicked[int].connect(self._on_button_clicked)

    # ── QTabWidget-compatible surface ────────────────────────────
    def addTab(self, widget: QWidget, title: str) -> int:
        idx = self._stack.addWidget(widget)
        btn = QPushButton(title)
        btn.setCheckable(True)
        btn.setCursor(QCursor(Qt.PointingHandCursor))  # type: ignore[arg-type]
        btn.setStyleSheet(self._TAB_INACTIVE)
        btn.setFixedHeight(38)
        btn.setFlat(True)
        self._btn_group.addButton(btn, idx)
        self._row.insertWidget(idx, btn)
        self._buttons.append(btn)
        self._titles.append(title)
        if self._current < 0:
            self._current = idx
            self._suppress = True
            btn.setChecked(True)
            btn.setStyleSheet(self._TAB_ACTIVE)
            self._suppress = False
            self._stack.setCurrentIndex(idx)
        return idx

    def count(self) -> int:
        return len(self._buttons)

    def currentIndex(self) -> int:
        return self._current

    def widget(self, index: int) -> Optional[QWidget]:
        if 0 <= index < self._stack.count():
            return self._stack.widget(index)
        return None

    def setCurrentIndex(self, index: int):
        if index < 0 or index >= self.count() or index == self._current:
            return
        self._select(index, animate=True)

    def setCurrentWidget(self, widget: QWidget):
        for i in range(self._stack.count()):
            if self._stack.widget(i) is widget:
                self.setCurrentIndex(i)
                return

    def _on_button_clicked(self, idx: int):
        if self._suppress or idx == self._current:
            return
        self._select(idx, animate=True)

    def _select(self, index: int, animate: bool = True):
        prev = self._current
        self._current = index
        for i, b in enumerate(self._buttons):
            b.setChecked(i == index)
            b.setStyleSheet(self._TAB_ACTIVE if i == index else self._TAB_INACTIVE)
        self._stack.setCurrentIndex(index)
        self._position_indicator(animate=animate)
        if prev != index:
            self.currentChanged.emit(index)

    def _tab_rect(self, index: int) -> Optional[QRect]:
        if index < 0 or index >= len(self._buttons):
            return None
        btn = self._buttons[index]
        if btn.width() <= 0:
            return None
        top_left = self.mapFromGlobal(btn.mapToGlobal(btn.rect().topLeft()))
        return QRect(top_left.x(), self.height() - 3, btn.width(), 3)

    def _position_indicator(self, animate: bool = True):
        rect = self._tab_rect(self._current)
        if rect is None:
            return
        self._indicator.show()
        self._indicator.setFixedHeight(3)
        if animate and self._indicator.width() > 0:
            TransitionHelper.slide_indicator(self._indicator, rect)
        else:
            self._indicator.setGeometry(rect)

    def showEvent(self, event):
        super().showEvent(event)
        self._position_indicator(animate=False)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        rect = self._tab_rect(self._current)
        if rect is not None:
            TransitionHelper.stop_slide(self._indicator)
            self._indicator.show()
            self._indicator.setGeometry(rect)


class MetadataPropertyTable(QFrame):
    """Professional two-column property/value table for PDF metadata."""
    
    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._rows: List[PropertyRow] = []
        self.setStyleSheet(f"""
            MetadataPropertyTable {{
                background-color: {Bg.WHITE};
                border: none;
            }}
        """)
        
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(0)
        
    def set_properties(self, properties: List[Tuple[str, str, str]]):
        """Set properties from list of (property, value, source) tuples."""
        self.clear()
        
        for prop, value, source in properties:
            is_mono = any(kw in prop.lower() for kw in ["hash", "id", "reference", "object", "xref"])
            row = PropertyRow(prop, value, source, mono=is_mono)
            self._rows.append(row)
            self._layout.addWidget(row)
            
    def add_property(self, property_name: str, value: str, source: str = "", mono: bool = False):
        row = PropertyRow(property_name, value, source, mono=mono)
        self._rows.append(row)
        self._layout.addWidget(row)
        return row
        
    def clear(self):
        for row in self._rows:
            row.deleteLater()
        self._rows.clear()


class PdfInfoDictionarySection(PropertyInspectorSection):
    """PDF Info Dictionary metadata section with proper field ordering."""
    
    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(
            "PDF Info Dictionary",
            "Standard PDF document metadata from the Info dictionary",
            parent
        )
        self._field_rows: Dict[str, PropertyRow] = {}
        
        # Standard PDF Info fields in logical order
        standard_fields = [
            ("Title", "The document's title"),
            ("Author", "The name of the person who created the document"),
            ("Subject", "The subject of the document"),
            ("Keywords", "Keywords associated with the document"),
            ("Creator", "The application that created the original document"),
            ("Producer", "The application that converted the document to PDF"),
            ("CreationDate", "The date and time the document was created"),
            ("ModDate", "The date and time the document was last modified"),
            ("Trapped", "Whether the document contains trapped output"),
        ]
        
        for field_name, tooltip in standard_fields:
            row = self.add_property(field_name, "Not Available", "PDF Info Dictionary")
            row.setToolTip(tooltip)
            self._field_rows[field_name] = row
            
    def update_from_metadata(self, metadata: Dict[str, Any]):
        """Update from PyMuPDF metadata dict."""
        field_mapping = {
            "Title": "title",
            "Author": "author",
            "Subject": "subject",
            "Keywords": "keywords",
            "Creator": "creator",
            "Producer": "producer",
            "CreationDate": "creationDate",
            "ModDate": "modDate",
            "Trapped": "trapped",
        }
        
        for display_name, meta_key in field_mapping.items():
            value = metadata.get(meta_key, "") or ""
            if display_name in ["CreationDate", "ModDate"] and value:
                value = self._format_pdf_date(value)
            row = self._field_rows.get(display_name)
            if row:
                row.set_value(value if value else "Not Available")
                
    def _format_pdf_date(self, pdf_date: str) -> str:
        """Format PDF date string to readable format."""
        if not pdf_date:
            return "Not Available"
        try:
            # PDF dates: D:YYYYMMDDHHmmSS
            if pdf_date.startswith("D:"):
                date_part = pdf_date[2:]
                if len(date_part) >= 8:
                    year = date_part[0:4]
                    month = date_part[4:6]
                    day = date_part[6:8]
                    hour = date_part[8:10] if len(date_part) >= 10 else "00"
                    minute = date_part[10:12] if len(date_part) >= 12 else "00"
                    second = date_part[12:14] if len(date_part) >= 14 else "00"
                    return f"{year}-{month}-{day} {hour}:{minute}:{second}"
        except Exception:
            pass
        return pdf_date


class XmpMetadataPanel(QFrame):
    """Panel for XMP metadata display with namespace organization."""
    
    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setStyleSheet(f"""
            XmpMetadataPanel {{
                background-color: {Bg.WHITE};
                border: none;
            }}
        """)
        
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(8)
        
        # Header with raw XMP toggle
        header = QHBoxLayout()
        header.setSpacing(12)
        
        title = QLabel("XMP METADATA")
        title.setStyleSheet(f"""
            font-size: 12px;
            font-weight: 700;
            color: {Text.SECONDARY};
            letter-spacing: 0.6px;
        """)
        header.addWidget(title)
        header.addStretch()
        
        self._toggle_raw_btn = QPushButton("View Raw XMP")
        self._toggle_raw_btn.setFixedHeight(26)
        self._toggle_raw_btn.setCursor(QCursor(Qt.PointingHandCursor))  # type: ignore[arg-type]
        self._toggle_raw_btn.setStyleSheet(f"""
            QPushButton {{
                background-color: {Bg.SECONDARY};
                border: 1px solid {Border.DEFAULT};
                border-radius: 4px;
                padding: 4px 10px;
                font-size: 11px;
                font-weight: 500;
                color: {Text.SECONDARY};
            }}
            QPushButton:hover {{
                background-color: {Bg.HOVER};
                border-color: {Brand.TEAL};
                color: {Brand.TEAL};
            }}
        """)
        self._toggle_raw_btn.clicked.connect(self._toggle_raw_view)
        header.addWidget(self._toggle_raw_btn)
        
        self._layout.addLayout(header)
        
        # XMP sections container
        self._sections_container = QWidget()
        self._sections_layout = QVBoxLayout(self._sections_container)
        self._sections_layout.setContentsMargins(0, 0, 0, 0)
        self._sections_layout.setSpacing(8)
        self._layout.addWidget(self._sections_container)
        
        # Raw XMP view (hidden by default)
        self._raw_xmp_container = QWidget()
        self._raw_xmp_container.setVisible(False)
        raw_layout = QVBoxLayout(self._raw_xmp_container)
        raw_layout.setContentsMargins(0, 0, 0, 0)
        
        self._raw_xmp_view = QTextEdit()
        self._raw_xmp_view.setReadOnly(True)
        self._raw_xmp_view.setStyleSheet(f"""
            QTextEdit {{
                background-color: #0F172A;
                color: #E2E8F0;
                font-family: '{Fonts.FAMILY_MONO}', '{Fonts.FALLBACK_MONO}';
                font-size: 11px;
                border: 1px solid {Border.DEFAULT};
                border-radius: 4px;
                padding: 10px;
            }}
        """)
        raw_layout.addWidget(self._raw_xmp_view)
        self._layout.addWidget(self._raw_xmp_container)
        
        # Placeholder when no XMP
        self._no_xmp_label = QLabel("No XMP metadata detected in this document")
        self._no_xmp_label.setStyleSheet(f"""
            font-size: 12px;
            color: {Text.TERTIARY};
            font-style: italic;
            padding: 20px;
        """)
        self._no_xmp_label.setAlignment(Qt.AlignCenter)  # type: ignore[arg-type]
        self._layout.addWidget(self._no_xmp_label)
        
        self._namespace_sections: Dict[str, PropertyInspectorSection] = {}
        
    def set_xmp_data(self, xmp_info: Dict[str, Any]):
        """Set XMP data from forensic metadata examination."""
        # Clear existing
        for section in self._namespace_sections.values():
            section.deleteLater()
        self._namespace_sections.clear()
        
        rows = xmp_info.get("rows", [])
        raw_packet = xmp_info.get("raw_packet", "")
        
        if not rows and not raw_packet:
            self._no_xmp_label.setVisible(True)
            self._sections_container.setVisible(False)
            return
            
        self._no_xmp_label.setVisible(False)
        self._sections_container.setVisible(True)
        
        # Group rows by namespace
        namespace_rows: Dict[str, List[Tuple[str, str]]] = {}
        for prop, value, source in rows:
            if ":" in prop:
                ns, local = prop.split(":", 1)
                if ns not in namespace_rows:
                    namespace_rows[ns] = []
                namespace_rows[ns].append((local, value))
            else:
                if "general" not in namespace_rows:
                    namespace_rows["general"] = []
                namespace_rows["general"].append((prop, value))
                
        # Create sections per namespace
        namespace_order = ["dc", "xmp", "xmpMM", "pdf", "photoshop", "tiff", "exif"]
        namespace_names = {
            "dc": "Dublin Core",
            "xmp": "XMP Basic",
            "xmpMM": "XMP Media Management",
            "pdf": "PDF",
            "photoshop": "Photoshop",
            "tiff": "TIFF",
            "exif": "EXIF",
            "general": "General",
        }
        
        # Add ordered namespaces
        for ns in namespace_order:
            if ns in namespace_rows:
                self._create_namespace_section(ns, namespace_names.get(ns, ns), namespace_rows[ns])
                
        # Add remaining namespaces
        for ns, props in namespace_rows.items():
            if ns not in namespace_order:
                self._create_namespace_section(ns, namespace_names.get(ns, ns), props)
                
        # Set raw XMP
        self._raw_xmp_view.setPlainText(raw_packet if raw_packet else "No raw XMP packet available")
        
    def _create_namespace_section(self, ns: str, display_name: str, properties: List[Tuple[str, str]]):
        section = PropertyInspectorSection(
            f"XMP: {display_name}",
            f"Namespace: {ns}",
            collapsible=True
        )
        section.collapse()  # Start collapsed
        
        for prop, value in properties:
            section.add_property(prop, value, "XMP")
            
        self._namespace_sections[ns] = section
        self._sections_layout.addWidget(section)
        
    def _toggle_raw_view(self):
        is_visible = self._raw_xmp_container.isVisible()
        self._raw_xmp_container.setVisible(not is_visible)
        self._sections_container.setVisible(is_visible)
        self._toggle_raw_btn.setText("View Structured XMP" if not is_visible else "View Raw XMP")


class PdfStructurePanel(QFrame):
    """PDF structure analysis panel."""
    
    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setStyleSheet(f"""
            PdfStructurePanel {{
                background-color: {Bg.WHITE};
                border: none;
            }}
        """)
        
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        
        # Structure section
        self._structure_section = PropertyInspectorSection(
            "PDF Structure",
            "Low-level PDF document structure analysis",
            collapsible=False
        )
        
        self._structure_rows = {}
        structure_fields = [
            "PDF Version", "Page Count", "Total PDF Objects",
            "Encrypted", "Linearized", "Embedded Files",
            "JavaScript Present"
        ]
        
        for field in structure_fields:
            row = self._structure_section.add_property(field, "—", "PDF Structure")
            self._structure_rows[field] = row
            
        layout.addWidget(self._structure_section)
        
        # Content classification section
        self._content_section = PropertyInspectorSection(
            "Content Classification",
            "Analysis of document content by page",
            collapsible=True
        )
        self._content_section.collapse()
        
        self._content_rows = {}
        content_fields = [
            "Text Pages", "Image Pages", "Mixed Content Pages",
            "Blank Pages", "Embedded Images Count"
        ]
        
        for field in content_fields:
            row = self._content_section.add_property(field, "—", "Page Analysis")
            self._content_rows[field] = row
            
        layout.addWidget(self._content_section)
        
    def update_from_pdf_info(self, pdf_info: Dict[str, Any]):
        """Update from PDF forensic info."""
        # Structure
        self._structure_rows["PDF Version"].set_value(
            pdf_info.get("pdf_version", "Not Available")
        )
        self._structure_rows["Page Count"].set_value(
            str(pdf_info.get("page_count", 0))
        )
        self._structure_rows["Total PDF Objects"].set_value(
            str(pdf_info.get("objects_count", 0))
        )
        self._structure_rows["Encrypted"].set_value(
            "Yes" if pdf_info.get("is_encrypted") else "No"
        )
        self._structure_rows["Linearized"].set_value(
            "Yes" if pdf_info.get("is_linearized") else "No"
        )
        
        # Security flags
        security_flags = pdf_info.get("security_flags", [])
        self._structure_rows["Embedded Files"].set_value(
            "Detected" if any("EMBEDDED" in f for f in security_flags) else "Not Detected"
        )
        self._structure_rows["JavaScript Present"].set_value(
            "Detected" if any("JAVASCRIPT" in f for f in security_flags) else "Not Detected"
        )
        
        # Content classification
        page_class = pdf_info.get("page_classification", [])
        if page_class:
            text_pages = sum(1 for p in page_class if p["classification"] in ("TEXT", "BOTH"))
            img_pages = sum(1 for p in page_class if p["classification"] in ("IMAGE", "BOTH"))
            both_pages = sum(1 for p in page_class if p["classification"] == "BOTH")
            blank_pages = sum(1 for p in page_class if p["classification"] == "BLANK")

            self._content_rows["Text Pages"].set_value(str(text_pages))
            self._content_rows["Image Pages"].set_value(str(img_pages))
            self._content_rows["Mixed Content Pages"].set_value(str(both_pages))
            self._content_rows["Blank Pages"].set_value(str(blank_pages))
        else:
            for key in ("Text Pages", "Image Pages", "Mixed Content Pages", "Blank Pages"):
                self._content_rows[key].set_value("0")
            
        embedded_images = pdf_info.get("embedded_images", [])
        self._content_rows["Embedded Images Count"].set_value(str(len(embedded_images)))


class ForensicFindingsPanel(QFrame):
    """Panel for displaying forensic findings from PDF analysis."""
    
    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setStyleSheet(f"""
            ForensicFindingsPanel {{
                background-color: {Bg.WHITE};
                border: none;
            }}
        """)
        
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)
        
        # Header
        header = QHBoxLayout()
        header.setSpacing(12)
        
        title = QLabel("FORENSIC FINDINGS")
        title.setStyleSheet(f"""
            font-size: 14px;
            font-weight: 700;
            color: {Text.PRIMARY};
        """)
        header.addWidget(title)
        header.addStretch()
        
        self._findings_count = QLabel("0 findings")
        self._findings_count.setStyleSheet(f"""
            font-size: 12px;
            color: {Text.SECONDARY};
        """)
        header.addWidget(self._findings_count)
        
        layout.addLayout(header)
        
        # Findings container
        self._findings_container = QWidget()
        self._findings_layout = QVBoxLayout(self._findings_container)
        self._findings_layout.setContentsMargins(0, 0, 0, 0)
        self._findings_layout.setSpacing(8)
        layout.addWidget(self._findings_container)
        
        # No findings placeholder
        self._no_findings = QLabel("No forensic findings detected")
        self._no_findings.setStyleSheet(f"""
            font-size: 12px;
            color: {Text.TERTIARY};
            font-style: italic;
            padding: 20px;
        """)
        self._no_findings.setAlignment(Qt.AlignCenter)  # type: ignore[arg-type]
        layout.addWidget(self._no_findings)
        
        self._findings: List[ForensicFindingCard] = []
        
    def set_findings(self, findings: List[Dict[str, Any]]):
        """Set findings from analysis."""
        for finding in self._findings:
            finding.deleteLater()
        self._findings.clear()
        
        if not findings:
            self._no_findings.setVisible(True)
            self._findings_container.setVisible(False)
            self._findings_count.setText("0 findings")
            return
            
        self._no_findings.setVisible(False)
        self._findings_container.setVisible(True)
        self._findings_count.setText(f"{len(findings)} finding{'s' if len(findings) != 1 else ''}")
        
        for finding in findings:
            card = ForensicFindingCard(
                finding_id=finding.get("finding_id", "F-???"),
                title=finding.get("title", "Unknown Finding"),
                severity=finding.get("severity", "info"),
                description=finding.get("description", ""),
                source=finding.get("source", "")
            )
            self._findings.append(card)
            self._findings_layout.addWidget(card)
            
    def add_finding(self, finding_id: str, title: str, severity: str,
                    description: str = "", source: str = ""):
        card = ForensicFindingCard(
            finding_id=finding_id,
            title=title,
            severity=severity,
            description=description,
            source=source
        )
        self._findings.append(card)
        self._findings_layout.addWidget(card)
        
        self._no_findings.setVisible(False)
        self._findings_container.setVisible(True)
        self._findings_count.setText(f"{len(self._findings)} finding{'s' if len(self._findings) != 1 else ''}")


class PdfForensicsWorkspace(QWidget):
    """Main PDF Forensics examination workspace."""
    
    document_loaded = pyqtSignal()
    
    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._current_doc = None
        self._current_context = None
        self._exam_data: Optional[Dict[str, Any]] = None
        
        self.setAttribute(Qt.WA_StyledBackground, True)  # type: ignore[arg-type]
        self.setStyleSheet(f"background-color: {_CANVAS};")
        
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 12, 16, 16)
        layout.setSpacing(0)
        
        # Unified Evidence & Verdict summary card (spec §B)
        self._evidence_header = EvidenceHeader()
        self._evidence_header.run_all_requested.connect(self._on_header_run_all)
        layout.addWidget(self._evidence_header)
        
        # Primary section navigation: animated underline tab strip (spec §C).
        # ``_module_tabs`` keeps a QTabWidget-compatible surface (addTab /
        # currentIndex / setCurrentIndex / count / widget / currentChanged).
        self._module_tabs = _UnderlineTabStrip()
        self._module_tabs.currentChanged.connect(self._on_primary_tab_changed)
        
        # Tab 1: Metadata Examination
        self._metadata_tab = self._build_metadata_tab()
        self._module_tabs.addTab(self._metadata_tab, "PDF Metadata")
        
        # Tab 2: Structure Analysis
        self._structure_tab = self._build_structure_tab()
        self._module_tabs.addTab(self._structure_tab, "Structure")
        
        # Tab 3: Findings
        self._findings_tab = self._build_findings_tab()
        self._module_tabs.addTab(self._findings_tab, "Findings")

        # Tab 4: PDF Examination History (PDF-only DB audit trail)
        self._history_tab = self._build_pdf_history_tab()
        self._module_tabs.addTab(self._history_tab, "PDF History")
        
        _sep = QFrame()
        _sep.setFrameShape(QFrame.HLine)  # type: ignore[arg-type]
        _sep.setFixedHeight(1)
        _sep.setStyleSheet("background-color: #DCE3E8; border: none;")
        layout.addWidget(_sep)
        layout.addWidget(self._module_tabs)
        layout.addWidget(self._module_tabs._stack, 1)
        
    def _on_primary_tab_changed(self, index: int):
        """Fade+settle the newly shown pane (indicator handled by strip)."""
        w = self._module_tabs.widget(index)
        if w is not None:
            TransitionHelper.fade_rise(w)
    
    def _on_header_run_all(self):
        """Forward the header batch action to Document Examination run-all."""
        exam = getattr(self, "_doc_exam_widget", None)
        if exam is not None and hasattr(exam, "run_all_modules"):
            exam.run_all_modules()
        else:
            header = getattr(self, "_evidence_header", None)
            if header is not None:
                header.set_run_all_busy(True)
                from PyQt5.QtCore import QTimer as _QT
                _QT.singleShot(1200, lambda: header.set_run_all_busy(False))
        
    def _build_metadata_tab(self) -> QWidget:
        """Build the metadata examination tab."""
        container = QWidget()
        container.setStyleSheet(f"background-color: {_CANVAS};")
        
        layout = QHBoxLayout(container)
        layout.setContentsMargins(0, 16, 0, 0)
        layout.setSpacing(16)
        
        # Left column: PDF Info Dictionary
        left_scroll = QScrollArea()
        left_scroll.setWidgetResizable(True)
        left_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)  # type: ignore[arg-type]
        left_scroll.setFrameShape(QFrame.NoFrame)  # type: ignore[arg-type]
        l_vbar = left_scroll.verticalScrollBar()
        if l_vbar is not None:
            l_vbar.setSingleStep(12)
        left_scroll.setStyleSheet(f"background-color: {_CANVAS}; border: none;")
        
        left_col = QWidget()
        left_col.setStyleSheet(f"background-color: {_CANVAS};")
        left_layout = QVBoxLayout(left_col)
        left_layout.setContentsMargins(0, 0, 8, 0)
        left_layout.setSpacing(12)
        
        # PDF Info Dictionary
        self._pdf_info_section = PdfInfoDictionarySection()
        left_layout.addWidget(self._pdf_info_section)
        
        left_layout.addStretch()
        left_scroll.setWidget(left_col)
        layout.addWidget(left_scroll, 1)
        
        # Right column: XMP Metadata
        right_scroll = QScrollArea()
        right_scroll.setWidgetResizable(True)
        right_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)  # type: ignore[arg-type]
        right_scroll.setFrameShape(QFrame.NoFrame)  # type: ignore[arg-type]
        r_vbar = right_scroll.verticalScrollBar()
        if r_vbar is not None:
            r_vbar.setSingleStep(12)
        right_scroll.setStyleSheet(f"background-color: {_CANVAS}; border: none;")
        
        right_col = QWidget()
        right_col.setStyleSheet(f"background-color: {_CANVAS};")
        right_layout = QVBoxLayout(right_col)
        right_layout.setContentsMargins(8, 0, 0, 0)
        right_layout.setSpacing(12)
        
        # XMP Metadata
        self._xmp_panel = XmpMetadataPanel()
        right_layout.addWidget(self._xmp_panel)
        
        # File System Metadata
        self._filesystem_section = PropertyInspectorSection(
            "File System Attributes",
            "Operating system file attributes",
            collapsible=True
        )
        self._filesystem_section.collapse()
        right_layout.addWidget(self._filesystem_section)
        
        right_layout.addStretch()
        right_scroll.setWidget(right_col)
        layout.addWidget(right_scroll, 1)
        
        return container
        
    def _build_structure_tab(self) -> QWidget:
        """Build the PDF structure analysis tab."""
        container = QWidget()
        container.setStyleSheet(f"background-color: {_CANVAS};")
        
        layout = QHBoxLayout(container)
        layout.setContentsMargins(0, 16, 0, 0)
        layout.setSpacing(16)
        
        # Left: Structure panel
        left_scroll = QScrollArea()
        left_scroll.setWidgetResizable(True)
        left_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)  # type: ignore[arg-type]
        left_scroll.setFrameShape(QFrame.NoFrame)  # type: ignore[arg-type]
        l_vbar = left_scroll.verticalScrollBar()
        if l_vbar is not None:
            l_vbar.setSingleStep(12)
        left_scroll.setStyleSheet(f"background-color: {_CANVAS}; border: none;")
        
        self._structure_panel = PdfStructurePanel()
        left_scroll.setWidget(self._structure_panel)
        layout.addWidget(left_scroll, 1)
        
        # Right: Page classification and embedded images
        right_scroll = QScrollArea()
        right_scroll.setWidgetResizable(True)
        right_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)  # type: ignore[arg-type]
        right_scroll.setFrameShape(QFrame.NoFrame)  # type: ignore[arg-type]
        r_vbar = right_scroll.verticalScrollBar()
        if r_vbar is not None:
            r_vbar.setSingleStep(12)
        right_scroll.setStyleSheet(f"background-color: {_CANVAS}; border: none;")
        
        right_col = QWidget()
        right_col.setStyleSheet(f"background-color: {_CANVAS};")
        right_layout = QVBoxLayout(right_col)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.setSpacing(12)
        
        # Embedded Images section
        self._images_section = PropertyInspectorSection(
            "Embedded Images",
            "Images extracted from PDF pages",
            collapsible=True
        )
        self._images_section.collapse()
        right_layout.addWidget(self._images_section)
        
        right_layout.addStretch()
        right_scroll.setWidget(right_col)
        layout.addWidget(right_scroll, 1)
        
        return container
        
    def _build_findings_tab(self) -> QWidget:
        """Build the forensic findings tab."""
        container = QWidget()
        container.setStyleSheet(f"background-color: {_CANVAS};")
        
        layout = QVBoxLayout(container)
        layout.setContentsMargins(0, 16, 0, 0)
        layout.setSpacing(16)
        
        # Findings panel
        self._findings_panel = ForensicFindingsPanel()
        layout.addWidget(self._findings_panel)
        
        return container

    def _build_pdf_history_tab(self) -> QWidget:
        """Build the PDF-only examination & OCR history tab."""
        container = QWidget()
        container.setStyleSheet(f"background-color: {_CANVAS};")
        layout = QVBoxLayout(container)
        layout.setContentsMargins(0, 14, 0, 0)
        layout.setSpacing(10)

        hdr = QLabel("PDF EXAMINATION & OCR HISTORY")
        hdr.setStyleSheet(
            "font-size: 11px; font-weight: 700; color: #71808E; letter-spacing: 0.6px;"
        )
        layout.addWidget(hdr)

        self._pdf_history_table = QTableWidget(0, 4)
        self._pdf_history_table.setHorizontalHeaderLabels(
            ["TIMESTAMP", "PDF DOCUMENT", "OPERATION / RUN", "DETAILS"]
        )
        hh = self._pdf_history_table.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.ResizeToContents)  # type: ignore[arg-type]
        hh.setSectionResizeMode(1, QHeaderView.ResizeToContents)  # type: ignore[arg-type]
        hh.setSectionResizeMode(2, QHeaderView.ResizeToContents)  # type: ignore[arg-type]
        hh.setSectionResizeMode(3, QHeaderView.Stretch)  # type: ignore[arg-type]
        self._pdf_history_table.verticalHeader().setVisible(False)
        self._pdf_history_table.setAlternatingRowColors(True)
        self._pdf_history_table.setEditTriggers(QTableWidget.NoEditTriggers)  # type: ignore[arg-type]
        layout.addWidget(self._pdf_history_table, 1)
        return container

    def _refresh_pdf_history(self):
        """Populate PDF-only examination & OCR runs from SQLite."""
        if not hasattr(self, "_pdf_history_table"):
            return
        rows_data = []
        ctx = self._current_context
        case_id = ctx.case.case_id if (ctx and ctx.case) else ""
        ev_id = ctx.evidence.evidence_id if (ctx and ctx.evidence) else ""
        if case_id:
            try:
                from services.db_service import get_db
                db = get_db()
                for ph in db.get_processing_history(case_id, workspace_kind="pdf", limit=40):
                    rows_data.append((
                        (ph.get("timestamp") or "")[:16].replace("T", " "),
                        ph.get("evidence_name") or ph.get("evidence_id") or "PDF",
                        ph.get("operation", ""),
                        str(ph.get("parameters", ""))[:120],
                    ))
                if ev_id:
                    for run in db.get_ocr_runs_for_evidence(ev_id, case_id=case_id):
                        rows_data.append((
                            (run.get("completed_at") or run.get("started_at") or "")[:16].replace("T", " "),
                            self._current_doc.file_name if self._current_doc else ev_id,
                            f"OCR ({run.get('engine', 'Engine')})",
                            f"Model: {run.get('language_model', '')} • Conf: {run.get('confidence', 0):.1f}%",
                        ))
            except Exception:
                pass
        self._pdf_history_table.setRowCount(len(rows_data))
        for r_idx, (ts, doc_n, op, det) in enumerate(rows_data):
            self._pdf_history_table.setItem(r_idx, 0, QTableWidgetItem(ts))
            self._pdf_history_table.setItem(r_idx, 1, QTableWidgetItem(doc_n))
            self._pdf_history_table.setItem(r_idx, 2, QTableWidgetItem(op))
            self._pdf_history_table.setItem(r_idx, 3, QTableWidgetItem(det))

    def set_current_context(self, context):
        """Set the current PDF document context (ignoring non-PDF contexts)."""
        doc = context.document if context else None
        if doc is not None:
            ftype = (getattr(doc, "file_type", "") or "").upper()
            fpath = (getattr(doc, "file_path", "") or "").lower()
            if ftype != "PDF" and not fpath.endswith(".pdf"):
                return
        self._current_context = context
        
        if not doc:
            self._clear_examination()
            self._refresh_pdf_history()
            return
            
        self._current_doc = doc
        self._run_examination(doc)
        self._refresh_pdf_history()
        
    def set_document(self, doc):
        """Set document directly."""
        self._current_doc = doc
        if doc and doc.file_path:
            self._run_examination(doc)
        else:
            self._clear_examination()
            
    def _run_examination(self, doc):
        """Run forensic examination on the document."""
        if not doc or not doc.file_path:
            return
            
        try:
            from services.forensic_metadata_service import examine_evidence_metadata

            case_id = ""
            evidence_id = ""
            if self._current_context:
                case_id = getattr(self._current_context.case, "case_id", "") if self._current_context.case else ""
                evidence_id = getattr(self._current_context.evidence, "evidence_id", "") if self._current_context.evidence else ""

            cached_rec = getattr(doc, "metadata_record", None)
            doc_sha = getattr(doc, "sha256", "") or ""
            if (
                isinstance(cached_rec, dict)
                and cached_rec.get("schema_version", 1) >= 2
                and cached_rec.get("file_path") == doc.file_path
                and (not doc_sha or cached_rec.get("integrity", {}).get("post_exam_sha256") == doc_sha)
            ):
                self._exam_data = dict(cached_rec)
                self._exam_data["case_id"] = case_id
                self._exam_data["evidence_id"] = evidence_id
            else:
                self._exam_data = examine_evidence_metadata(
                    doc.file_path,
                    case_id=case_id,
                    evidence_id=evidence_id,
                    expected_sha256=doc_sha,
                )

            self._update_ui_from_examination()
            
        except Exception as e:
            logger.error(f"PDF forensics examination error: {e}", exc_info=True)
            QMessageBox.critical(
                self, "Examination Error",
                f"PDF forensic examination failed:\n{str(e)}"
            )
            
    def _update_ui_from_examination(self):
        """Update UI from examination data."""
        if not self._exam_data:
            return
            
        doc = self._current_doc
        
        # Update evidence header
        self._evidence_header.update_evidence(
            filename=doc.file_name if doc else self._exam_data.get("filename", "Unknown"),
            file_type="PDF",
            file_size=f"{doc.file_size:,} bytes" if doc and doc.file_size else "—",
            sha256=doc.sha256 if doc else "",
            evidence_id=self._exam_data.get("evidence_id", "")
        )
        
        # Update PDF Info Dictionary
        pdf_info = self._exam_data.get("pdf", {})
        if pdf_info.get("is_pdf"):
            self._pdf_info_section.update_from_metadata(pdf_info.get("info", {}))
        else:
            self._pdf_info_section.update_from_metadata({})
            
        # Update XMP
        xmp_info = self._exam_data.get("xmp", {})
        self._xmp_panel.set_xmp_data(xmp_info)
        
        # Update structure
        self._structure_panel.update_from_pdf_info(pdf_info)
        
        # Update filesystem
        fs_rows = self._exam_data.get("filesystem_rows", [])
        self._filesystem_section.clear_properties()
        for prop, value, source in fs_rows[:10]:  # Limit to first 10
            self._filesystem_section.add_property(prop, value, source)
            
        # Update findings from consistency analysis
        consistency = self._exam_data.get("consistency", {})
        findings = []
        
        for inc in consistency.get("inconsistencies", []):
            findings.append({
                "finding_id": f"INC-{len(findings)+1:03d}",
                "title": f"Inconsistency: {inc.get('field', 'Unknown')}",
                "severity": "medium",
                "description": inc.get("reason", ""),
                "source": inc.get("source", "")
            })
            
        security_flags = pdf_info.get("security_flags", [])
        for flag in security_flags:
            severity = "high" if "JAVASCRIPT" in flag else "medium"
            findings.append({
                "finding_id": f"SEC-{len(findings)+1:03d}",
                "title": f"Security: {flag.replace('_', ' ').title()}",
                "severity": severity,
                "description": f"Security indicator detected: {flag}",
                "source": "PDF Structure Analysis"
            })
            
        self._findings_panel.set_findings(findings)
        
        # Update embedded images
        self._images_section.clear_properties()
        embedded_images = pdf_info.get("embedded_images", [])
        if embedded_images:
            for idx, img in enumerate(embedded_images[:15]):  # Limit to 15
                self._images_section.add_property(
                    f"Image {idx+1}",
                    f"Page {img.get('page', '?')}, {img.get('width', '?')}x{img.get('height', '?')} px, {img.get('ext', '?').upper()}",
                    f"Object {img.get('xref', '?')}"
                )
                
    def _clear_examination(self):
        """Clear all examination data."""
        self._current_doc = None
        self._exam_data = None

        self._evidence_header.update_evidence(
            "No document loaded", "", "", "", ""
        )

        self._pdf_info_section.update_from_metadata({})
        self._xmp_panel.set_xmp_data({})
        self._structure_panel.update_from_pdf_info({})
        self._filesystem_section.clear_properties()
        self._images_section.clear_properties()
        self._findings_panel.set_findings([])
