"""
Antordrishti — Inspector Panel
Right collapsible pane with category filter strip (All | Summary | Metadata | Hashes)
and stacked forensic sections on a clean white background.
"""

from PyQt5.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QScrollArea, QFrame, QLabel, QPushButton,
    QButtonGroup
)
from PyQt5.QtCore import Qt, pyqtSignal
from PyQt5.QtGui import QCursor

from ui.inspector.file_info import FileInfoPanel
from ui.inspector.hash_panel import HashPanel
from ui.inspector.forensic_filters import ForensicFiltersPanel
from ui.inspector.typography_profiler import TypographyProfiler
from ui.inspector.findings_panel import FindingsPanel


class InspectorPanel(QWidget):
    """Right-side inspector panel with collapsible sections and section filter strip."""

    collapse_requested = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WA_StyledBackground, True)  # type: ignore[arg-type]
        self.setMinimumWidth(280)
        self.setMaximumWidth(550)
        self.setStyleSheet("""
            InspectorPanel {
                background-color: #FFFFFF;
                border-left: 1px solid #DCE3E8;
            }
        """)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # Title Header with Collapse Trigger
        header_widget = QWidget()
        header_widget.setFixedHeight(40)
        header_widget.setStyleSheet("""
            background-color: #F8FAFC;
            border-bottom: 1px solid #DCE3E8;
        """)
        h_lay = QHBoxLayout(header_widget)
        h_lay.setContentsMargins(14, 0, 10, 0)
        h_lay.setSpacing(6)

        title = QLabel("FORENSIC INSPECTOR")
        title.setStyleSheet("""
            font-size: 11px;
            font-weight: 700;
            color: #71808E;
            letter-spacing: 0.6px;
        """)
        h_lay.addWidget(title)
        h_lay.addStretch()

        btn_collapse = QPushButton("✕")
        btn_collapse.setFixedSize(24, 24)
        btn_collapse.setCursor(QCursor(Qt.PointingHandCursor))
        btn_collapse.setToolTip("Collapse Inspector (can be reopened via Header)")
        btn_collapse.setStyleSheet("""
            QPushButton {
                background-color: #FFFFFF;
                border: 1px solid #DCE3E8;
                border-radius: 4px;
                color: #71808E;
                font-size: 12px;
                font-weight: 700;
                padding: 0px;
            }
            QPushButton:hover {
                background-color: #E8F5F4;
                border-color: #229D91;
                color: #17212D;
            }
        """)
        btn_collapse.clicked.connect(self.collapse_requested.emit)
        h_lay.addWidget(btn_collapse)

        layout.addWidget(header_widget)

        # Compact Category Filter Strip (All | Summary | Metadata | Hashes)
        filter_strip = QWidget()
        filter_strip.setFixedHeight(36)
        filter_strip.setStyleSheet("""
            background-color: #FFFFFF;
            border-bottom: 1px solid #E8EEF3;
        """)
        fs_lay = QHBoxLayout(filter_strip)
        fs_lay.setContentsMargins(10, 4, 10, 4)
        fs_lay.setSpacing(4)

        self._tab_group = QButtonGroup(self)
        self._tab_group.setExclusive(True)
        self._tab_buttons = {}

        for label in ["All", "Summary", "Metadata", "Hashes"]:
            btn = QPushButton(label)
            btn.setCheckable(True)
            btn.setCursor(QCursor(Qt.PointingHandCursor))
            btn.setFixedHeight(26)
            btn.setStyleSheet("""
                QPushButton {
                    background-color: #F8FAFC;
                    border: 1px solid #DCE3E8;
                    border-radius: 4px;
                    padding: 2px 8px;
                    font-size: 11px;
                    font-weight: 600;
                    color: #4A5568;
                }
                QPushButton:hover {
                    background-color: #F3F6F8;
                    color: #17212D;
                }
                QPushButton:checked {
                    background-color: #E8F5F4;
                    border: 1px solid #229D91;
                    color: #1B7E74;
                    font-weight: 700;
                }
            """)
            if label == "All":
                btn.setChecked(True)
            btn.clicked.connect(lambda _, m=label.lower(): self._apply_section_filter(m))
            self._tab_group.addButton(btn)
            self._tab_buttons[label] = btn
            fs_lay.addWidget(btn, 1)

        layout.addWidget(filter_strip)

        # Scroll area with explicit white background
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setStyleSheet("background-color: #FFFFFF;")

        container = QWidget()
        container.setAttribute(Qt.WA_StyledBackground, True)  # type: ignore[arg-type]
        container.setStyleSheet("background-color: #FFFFFF;")
        self._container_layout = QVBoxLayout(container)
        self._container_layout.setContentsMargins(0, 0, 0, 0)
        self._container_layout.setSpacing(0)

        # Sections
        self.file_info = FileInfoPanel()
        self.hash_panel = HashPanel()
        self.forensic_filters = ForensicFiltersPanel()
        self.typography = TypographyProfiler()
        self.findings = FindingsPanel()

        self._container_layout.addWidget(self.file_info)
        self._container_layout.addWidget(self.hash_panel)
        self._container_layout.addWidget(self.forensic_filters)
        self._container_layout.addWidget(self.typography)
        self._container_layout.addWidget(self.findings)
        self._container_layout.addStretch()

        scroll.setWidget(container)
        layout.addWidget(scroll)

    def _apply_section_filter(self, mode: str):
        """Filter inspector sections between 'all', 'summary', 'metadata', and 'hashes'."""
        if mode == "all":
            self.file_info.setVisible(True)
            self.file_info.set_section_mode("all")
            self.hash_panel.setVisible(True)
            self.forensic_filters.setVisible(True)
            self.typography.setVisible(True)
            self.findings.setVisible(True)
        elif mode == "summary":
            self.file_info.setVisible(True)
            self.file_info.set_section_mode("summary")
            self.hash_panel.setVisible(False)
            self.forensic_filters.setVisible(False)
            self.typography.setVisible(False)
            self.findings.setVisible(False)
        elif mode == "metadata":
            self.file_info.setVisible(True)
            self.file_info.set_section_mode("metadata")
            self.hash_panel.setVisible(False)
            self.forensic_filters.setVisible(False)
            self.typography.setVisible(False)
            self.findings.setVisible(False)
        elif mode == "hashes":
            self.file_info.setVisible(False)
            self.hash_panel.setVisible(True)
            if not self.hash_panel._section.is_expanded():
                self.hash_panel._section.expand()
            self.forensic_filters.setVisible(False)
            self.typography.setVisible(False)
            self.findings.setVisible(False)

    def update_document(self, doc_model):
        """Update all inspector sections for a loaded document, or reset when cleared."""
        if doc_model:
            self.file_info.update_info(doc_model)
            self.hash_panel.update_hashes(
                doc_model.sha256,
                doc_model.md5,
                doc_model.integrity_status
            )
        else:
            self.file_info.clear_info()
            self.hash_panel.clear_hashes()
