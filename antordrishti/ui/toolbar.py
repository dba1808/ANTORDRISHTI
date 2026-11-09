"""
Antordrishti — Main Toolbar
Professional forensic desktop toolbar with clear action hierarchy.
"""

from PyQt5.QtWidgets import QToolBar, QAction, QWidget, QSizePolicy
from PyQt5.QtCore import Qt, pyqtSignal, QSize

from app.resources import get_icon, Icons
from app.theme import Sizes, Colors


class MainToolbar(QToolBar):
    """Main application toolbar with clear action hierarchy."""

    new_case_clicked = pyqtSignal()
    open_clicked = pyqtSignal()
    open_image_clicked = pyqtSignal()
    open_pdf_clicked = pyqtSignal()
    import_clicked = pyqtSignal()
    scan_clicked = pyqtSignal()
    camera_clicked = pyqtSignal()
    save_clicked = pyqtSignal()
    compare_clicked = pyqtSignal()
    report_clicked = pyqtSignal()
    analysis_clicked = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__("Main Toolbar", parent)
        self.setMovable(False)
        self.setIconSize(QSize(16, 16))
        self.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)  # type: ignore[arg-type]
        self.setFixedHeight(44)
        self.setStyleSheet("""
            QToolBar {
                background-color: #FFFFFF;
                border-bottom: 1px solid #D5DCE5;
                padding: 4px 14px;
                spacing: 4px;
            }
            QToolButton {
                background: transparent;
                border: 1px solid transparent;
                border-radius: 5px;
                padding: 5px 12px;
                font-size: 13px;
                font-weight: 500;
                color: #202B3C;
            }
            QToolButton:hover {
                background-color: #F5F7FA;
                border: 1px solid #D5DCE5;
                color: #202B3C;
            }
            QToolButton:pressed {
                background-color: #F8F3E9;
                border: 1px solid #A77B35;
                color: #202B3C;
            }
            QToolBar::separator {
                width: 1px;
                background-color: #E5E9EF;
                margin: 7px 8px;
            }
        """)

        self._build()

    def _build(self):
        actions = [
            ("New Case", Icons.NEW_CASE, self.new_case_clicked,
             "Create a new forensic case (Ctrl+N)", True),
            None,
            ("Open Image", Icons.IMAGE_FORENSICS, self.open_image_clicked,
             "Open image evidence: JPG, PNG, TIFF, BMP (Ctrl+I)", False),
            ("Open PDF", Icons.DOCUMENT, self.open_pdf_clicked,
             "Open PDF document (Ctrl+D)", False),
            ("Open Any", Icons.OPEN, self.open_clicked,
             "Open any supported document (Ctrl+O)", False),
            None,
            ("Save", Icons.SAVE, self.save_clicked,
             "Save processed evidence (Ctrl+S)", False),
            ("Scan", Icons.SCAN, self.scan_clicked,
             "Acquire document from scanner", False),
            None,
            ("Analysis", Icons.ANALYSIS, self.analysis_clicked,
             "Run forensic analysis (Ctrl+Shift+A)", True),
            ("Report", Icons.REPORT_GEN, self.report_clicked,
             "Generate forensic report (Ctrl+Shift+R)", True),
        ]

        for item in actions:
            if item is None:
                self.addSeparator()
            else:
                text, icon_name, signal, tooltip, is_primary = item
                icon_color = "#A77B35" if is_primary else "#475569"
                action = QAction(get_icon(icon_name, icon_color, 16), text, self)
                action.setToolTip(tooltip)
                action.triggered.connect(lambda _, s=signal: s.emit())
                self.addAction(action)

        # Spacer
        spacer = QWidget()
        spacer.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        self.addWidget(spacer)
