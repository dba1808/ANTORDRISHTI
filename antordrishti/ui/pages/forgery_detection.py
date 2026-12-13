"""
Antordrishti — Forgery Detection Page
Passive and Active forgery detection modules.
"""

from PyQt5.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QComboBox,
    QTabWidget, QFrame, QScrollArea, QGroupBox, QRadioButton
)
from PyQt5.QtCore import Qt, pyqtSignal

from app.theme import Colors, Spacing
from ui.widgets.common import (
    SectionLabel, ActionButton, EngineNotConnectedWidget, InfoRow,
    Separator, LabeledSlider, CollapsibleSection
)


class _CopyMoveModule(QWidget):
    """Copy-Move Detection overview routing directly to the active SIFT engine."""

    open_sift_requested = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(Spacing.MD, Spacing.MD, Spacing.MD, Spacing.MD)
        layout.setSpacing(Spacing.SM)

        layout.addWidget(SectionLabel("Copy-Move Forgery Detection"))

        layout.addWidget(QLabel("Available & Planned Techniques:"))
        self._features = QComboBox()
        self._features.addItems([
            "SIFT-Based Detection — AVAILABLE",
            "DCT-Based Detection — COMING SOON",
            "PCA-Based Detection — COMING SOON",
            "AKAZE-Based Detection — COMING SOON",
            "Deep Learning-Based Detection — COMING SOON",
        ])
        for row_idx in range(1, 5):
            item = self._features.model().item(row_idx)
            if item is not None:
                item.setEnabled(False)
        layout.addWidget(self._features)

        layout.addWidget(Separator())
        layout.addWidget(SectionLabel("SIFT Pipeline Stages"))
        for item, state in (
            ("SIFT Feature Extraction", "Ready (OpenCV SIFT)"),
            ("Spatial + Lowe Ratio Matching", "Ready"),
            ("RANSAC Geometric Verification", "Ready"),
            ("DBSCAN Region Clustering", "Ready"),
        ):
            layout.addWidget(InfoRow(item, state))

        layout.addWidget(Separator())
        btn_open = ActionButton("Open SIFT Copy-Move Workspace", primary=True)
        btn_open.clicked.connect(self.open_sift_requested.emit)
        layout.addWidget(btn_open)
        layout.addStretch()


class _SplicingModule(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(Spacing.MD, Spacing.MD, Spacing.MD, Spacing.MD)
        layout.setSpacing(Spacing.SM)
        layout.addWidget(SectionLabel("Splicing Detection"))
        for item in ["Boundary Analysis", "Color Inconsistency",
                      "Texture Inconsistency", "Spliced Region Localization"]:
            layout.addWidget(InfoRow(item, "Not Analysed"))
        layout.addWidget(Separator())
        layout.addWidget(ActionButton("Run Splicing Detection", primary=True))
        layout.addWidget(ActionButton("Add Finding"))
        layout.addStretch()


class _SimpleModule(QWidget):
    def __init__(self, title: str, items: list, parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(Spacing.MD, Spacing.MD, Spacing.MD, Spacing.MD)
        layout.setSpacing(Spacing.SM)
        layout.addWidget(SectionLabel(title))
        for item in items:
            layout.addWidget(InfoRow(item, "Not Analysed"))
        layout.addWidget(Separator())
        layout.addWidget(ActionButton(f"Run {title}", primary=True))
        layout.addWidget(ActionButton("Add Finding"))
        layout.addStretch()


class ForgeryDetectionPage(QWidget):
    """Forgery Detection page with passive and active sections."""

    open_sift_requested = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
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
        tb = QHBoxLayout(title_bar)
        tb.setContentsMargins(Spacing.LG, 0, Spacing.LG, 0)
        t = QLabel("Forensic Forgery Detection")
        t.setStyleSheet(f"font-size: 15px; font-weight: 700; color: {Colors.TEXT_PRIMARY};")
        tb.addWidget(t)
        tb.addStretch()
        layout.addWidget(title_bar)

        # Two main tabs
        tabs = QTabWidget()
        tabs.setStyleSheet(f"""
            QTabWidget::pane {{
                border: 1px solid {Colors.BORDER_LIGHT};
                background-color: {Colors.CANVAS};
                border-radius: 6px;
            }}
        """)

        # Passive tab
        passive_tabs = QTabWidget()
        cm_mod = _CopyMoveModule()
        cm_mod.open_sift_requested.connect(self.open_sift_requested.emit)
        passive_tabs.addTab(cm_mod, "Copy-Move (SIFT)")
        passive_tabs.addTab(_SplicingModule(), "Splicing")
        passive_tabs.addTab(
            _SimpleModule("Resampling Detection", [
                "Resampling Artifacts", "Interpolation",
                "Periodic Pattern", "Affine Transform"
            ]), "Resampling"
        )
        passive_tabs.addTab(
            _SimpleModule("Resizing Detection", [
                "Scale Factor", "Interpolation Method",
                "Boundary Artifacts"
            ]), "Resizing"
        )
        passive_tabs.addTab(
            _SimpleModule("Inpainting Detection", [
                "Inpainted Region", "Texture Consistency",
                "Structure Propagation"
            ]), "Inpainting"
        )
        tabs.addTab(passive_tabs, "Passive Forgery Detection")

        # Active tab
        active_tabs = QTabWidget()
        active_tabs.addTab(
            _SimpleModule("Watermark Verification", [
                "Watermark Present", "Watermark Integrity",
                "Modification Detected"
            ]), "Watermark"
        )
        active_tabs.addTab(
            _SimpleModule("Digital Signature", [
                "Signature Present", "Signature Valid",
                "Certificate Chain", "Timestamp"
            ]), "Digital Signature"
        )
        tabs.addTab(active_tabs, "Active Forgery Detection")

        layout.addWidget(tabs, 1)
