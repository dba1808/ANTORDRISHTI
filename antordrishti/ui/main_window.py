"""
Antordrishti — Main Window
Central orchestrator: menu, toolbar, navigation, tabbed workspace, inspector, status bar.
Tab-based document workspace, command palette, case management, and workspace restoration.
"""

import os
import logging
from datetime import datetime
from typing import cast

from PyQt5.QtWidgets import (
    QMainWindow, QWidget, QHBoxLayout, QVBoxLayout, QSplitter,
    QStackedWidget, QTabWidget, QTabBar, QFileDialog, QMessageBox, QApplication,
    QShortcut, QLabel, QPushButton, QFrame
)
from PyQt5.QtCore import Qt, QSize, QTimer
from PyQt5.QtGui import QIcon, QImage, QKeySequence, QCursor

from app.constants import (
    APP_TITLE, NavPage, AppStatus,
    ALL_FILTER, IMAGE_FILTER, PDF_FILTER
)
from app.theme import Colors, Sizes
from app.resources import Icons, get_icon

from ui.menu_bar import MenuBarManager
from ui.toolbar import MainToolbar
from ui.status_bar import ForensicStatusBar
from ui.navigation.navigation_panel import NavigationPanel
from ui.inspector.inspector_panel import InspectorPanel
from ui.widgets.app_header import ApplicationHeader
from ui.widgets.module_launcher import ModuleLauncher
from ui.widgets.forensic_widgets import TransitionHelper

# Pages
from ui.pages.dashboard import DashboardPage
from ui.pages.document_analysis import DocumentAnalysisPage
from ui.pages.ela import ELAPage
from ui.pages.metadata import MetadataPage
from ui.pages.ocr import OCRPage
from ui.pages.watermark import WatermarkPage
from ui.pages.image_forensics import ImageForensicsPage
from ui.pages.document_forensics import DocumentForensicsPage
from ui.pages.forgery_detection import ForgeryDetectionPage
from ui.pages.copy_move_sift_page import CopyMoveSiftPage
from ui.pages.evidence_manager import EvidenceManagerPage
from ui.pages.evidence_fusion import EvidenceFusionPage
from ui.pages.histogram_page import HistogramPage
from ui.pages.reports import ReportsPage
from ui.pages.batch_processing import BatchProcessingPage
from ui.pages.settings import SettingsPage

# Dialogs
from ui.dialogs.new_case_dialog import NewCaseDialog
from ui.dialogs.about_dialog import AboutDialog
from ui.dialogs.case_info_dialog import CaseInfoDialog
from ui.dialogs.document_info_dialog import DocumentInfoDialog
from ui.dialogs.case_history_dialog import CaseHistoryDialog
from ui.dialogs.command_palette import CommandPalette, CommandItem
from ui.dialogs.scanner_dialog import ScannerDialog

# Services
from services.document_service import load_document
from services.hash_service import calculate_hashes
from services.db_service import get_db
from services.app_state import get_app_state, CurrentDocumentContext

# Models
from models.case_model import CaseModel
from models.evidence_model import EvidenceModel

logger = logging.getLogger("antordrishti")

_MAX_TABS = 10


class MainWindow(QMainWindow):
    """Antordrishti main application window with tabbed workspace."""

    def __init__(self):
        super().__init__()
        self.setWindowTitle(APP_TITLE)
        self.setMinimumSize(1100, 700)

        # State
        self._current_case = None
        self._current_evidence = None
        self._current_document = None
        self._open_documents = {}  # path -> tab_index
        self._app_state = get_app_state()
        self._module_tabs = {}
        self._module_pages = {"image": NavPage.DOCUMENT_ANALYSIS.value,
                              "pdf": NavPage.DOCUMENT_ANALYSIS.value}

        # Build UI
        self._build_ui()
        self._connect_signals()
        self._setup_shortcuts()

        # Initial state
        self._status_bar.set_status(AppStatus.READY)
        self.showMaximized()

        # Restore workspace state (deferred to allow event loop start)
        QTimer.singleShot(200, self._restore_workspace)

    def _build_ui(self):
        """Build the complete UI structure."""
        # Menu bar
        self._menu_manager = MenuBarManager(self.menuBar(), self)

        # Toolbar
        self._toolbar = MainToolbar(self)
        self.addToolBar(self._toolbar)

        # Status bar
        self._status_bar = ForensicStatusBar(self)
        self.setStatusBar(self._status_bar)

        # ── Central area: header | main_splitter ────────
        central = QWidget()
        central_layout = QVBoxLayout(central)
        central_layout.setContentsMargins(0, 0, 0, 0)
        central_layout.setSpacing(0)

        # Unified Application Header (Top Dark Graphite Bar)
        self._app_header = ApplicationHeader(self)
        self._app_header.change_document_requested.connect(self._on_open_document)
        self._app_header.close_document_requested.connect(self._on_close_document)
        self._app_header.case_info_requested.connect(self._on_case_info)
        self._app_header.open_image_requested.connect(self._on_import_image)
        self._app_header.open_pdf_requested.connect(self._on_import_pdf)
        self._app_header.toggle_inspector_requested.connect(self._toggle_inspector)
        central_layout.addWidget(self._app_header)

        # Main splitter (with visible, draggable handles)
        self._main_splitter = QSplitter(
            cast(Qt.Orientation, Qt.Orientation.Horizontal)
        )
        self._main_splitter.setHandleWidth(5)
        self._main_splitter.setChildrenCollapsible(True)
        self._main_splitter.setStyleSheet("""
            QSplitter::handle:horizontal {
                background-color: #E8EEF3;
                border-left: 1px solid #DCE3E8;
                border-right: 1px solid #DCE3E8;
            }
            QSplitter::handle:horizontal:hover {
                background-color: #229D91;
            }
        """)

        # Navigation panel
        self._nav_panel = NavigationPanel()
        self._main_splitter.addWidget(self._nav_panel)

        # Central workspace — Tab widget for document workspace
        workspace_container = QWidget()
        workspace_layout = QVBoxLayout(workspace_container)
        workspace_layout.setContentsMargins(0, 0, 0, 0)
        workspace_layout.setSpacing(0)

        self._tab_widget = QTabWidget()
        self._tab_widget.setTabsClosable(True)
        self._tab_widget.setMovable(True)
        self._tab_widget.setDocumentMode(True)
        self._tab_widget.setIconSize(QSize(15, 15))
        self._tab_widget.tabCloseRequested.connect(self._on_tab_close)
        self._tab_widget.currentChanged.connect(self._on_tab_changed)
        self._tab_widget.setStyleSheet(f"""
            QTabWidget::pane {{
                border: none;
                background-color: {Colors.BACKGROUND};
            }}
            QTabWidget::tab-bar {{
                left: 8px;
            }}
            QTabBar {{
                background-color: #EDF2F7;
                border-bottom: 1px solid #DCE3E8;
            }}
            QTabBar::tab {{
                background-color: rgba(255, 255, 255, 0.72);
                border: 1px solid rgba(220, 227, 232, 0.85);
                padding: 7px 14px;
                margin: 4px 3px;
                font-size: 12px;
                font-weight: 500;
                color: {Colors.TEXT_SECONDARY};
                border-radius: 7px;
                min-width: 100px;
                max-width: 240px;
            }}
            QTabBar::tab:selected {{
                background-color: rgba(255, 255, 255, 0.98);
                color: {Colors.TEXT_PRIMARY};
                font-weight: 600;
                border: 1px solid #B8E2DE;
                border-bottom: 2.5px solid #229D91;
            }}
            QTabBar::tab:hover:!selected {{
                background-color: rgba(232, 245, 244, 0.78);
                border-color: rgba(184, 226, 222, 0.9);
                color: {Colors.TEXT_PRIMARY};
            }}
            QTabBar::close-button {{
                subcontrol-position: right;
                padding: 2px;
                margin-left: 6px;
                border-radius: 4px;
            }}
            QTabBar::close-button:hover {{
                background-color: #FEE2E2;
            }}
        """)
        self._module_launcher = ModuleLauncher()
        self._module_launcher.module_selected.connect(self._open_module_workspace)
        self._tab_widget.addTab(
            self._module_launcher,
            get_icon(Icons.DASHBOARD, "#229D91"),
            "Module Launcher",
        )
        self._tab_widget.tabBar().setTabButton(
            0,
            cast(QTabBar.ButtonPosition, QTabBar.ButtonPosition.RightSide),
            cast(QWidget, None),
        )

        plus_button = QPushButton()
        plus_button.setIcon(get_icon("mdi.plus", "#1B7E74", 16))
        plus_button.setIconSize(QSize(16, 16))
        plus_button.setFixedSize(30, 28)
        plus_button.setToolTip("Open module launcher")
        plus_button.setCursor(
            QCursor(cast(Qt.CursorShape, Qt.CursorShape.PointingHandCursor))
        )
        plus_button.setStyleSheet("""
            QPushButton {
                background-color: rgba(255, 255, 255, 0.85);
                border: 1px solid #DCE3E8;
                border-radius: 7px;
                margin-right: 6px;
                padding: 0px;
            }
            QPushButton:hover {
                background-color: #E8F5F4;
                border-color: #229D91;
            }
        """)
        plus_button.clicked.connect(self._show_module_launcher)
        self._tab_widget.setCornerWidget(
            plus_button, cast(Qt.Corner, Qt.Corner.TopRightCorner)
        )

        # Build pages in stacked widget (for non-document pages)
        self._workspace = QStackedWidget()
        self._workspace.setStyleSheet(f"background-color: {Colors.BACKGROUND};")
        self._build_pages()

        workspace_layout.addWidget(self._tab_widget, 1)
        self._main_splitter.addWidget(workspace_container)

        # Inspector panel
        self._inspector = InspectorPanel()
        self._inspector.collapse_requested.connect(self._toggle_inspector)
        self._main_splitter.addWidget(self._inspector)

        # Splitter proportions (~22% nav, ~53% workspace, ~25% inspector)
        self._main_splitter.setStretchFactor(0, 22)
        self._main_splitter.setStretchFactor(1, 53)
        self._main_splitter.setStretchFactor(2, 25)
        self._main_splitter.setSizes([Sizes.NAV_WIDTH, 920, 420])

        central_layout.addWidget(self._main_splitter)
        self.setCentralWidget(central)

    def _build_pages(self):
        """Create and add all pages to the stacked widget."""
        self._pages = {}

        pages = [
            (NavPage.DASHBOARD, DashboardPage),
            (NavPage.DOCUMENT_ANALYSIS, DocumentAnalysisPage),
            (NavPage.IMAGE_FORENSICS, ImageForensicsPage),
            (NavPage.DOCUMENT_FORENSICS, DocumentForensicsPage),
            (NavPage.ELA, ELAPage),
            (NavPage.METADATA, MetadataPage),
            (NavPage.OCR, OCRPage),
            (NavPage.WATERMARK, WatermarkPage),
            (NavPage.FORGERY_DETECTION, ForgeryDetectionPage),
            (NavPage.COPY_MOVE_SIFT, CopyMoveSiftPage),
            (NavPage.HISTOGRAM, HistogramPage),
            (NavPage.EVIDENCE_MANAGER, EvidenceManagerPage),
            (NavPage.EVIDENCE_FUSION, EvidenceFusionPage),
            (NavPage.REPORT_GENERATOR, ReportsPage),
            (NavPage.BATCH_PROCESSING, BatchProcessingPage),
            (NavPage.SETTINGS, SettingsPage),
        ]

        for nav_page, PageClass in pages:
            page = PageClass()
            idx = self._workspace.addWidget(page)
            self._pages[nav_page.value] = idx

    def _setup_shortcuts(self):
        """Register keyboard shortcuts."""
        # Command palette
        QShortcut(QKeySequence("Ctrl+K"), self, self._on_command_palette)

        # Tab shortcuts
        QShortcut(QKeySequence("Ctrl+W"), self, self._close_current_tab)
        QShortcut(QKeySequence("Ctrl+Tab"), self, self._next_tab)
        QShortcut(QKeySequence("Ctrl+Shift+Tab"), self, self._prev_tab)

    def _connect_signals(self):
        """Wire all signals to slots."""
        # Navigation
        self._nav_panel.page_selected.connect(self._on_page_selected)
        self._nav_panel.add_image_clicked.connect(self._on_import_image)
        self._nav_panel.add_pdf_clicked.connect(self._on_import_pdf)

        # Menu signals
        m = self._menu_manager
        m.new_case_requested.connect(self._on_new_case)
        m.new_document_requested.connect(self._on_open_document)
        m.open_document_requested.connect(self._on_open_document)
        m.open_image_requested.connect(self._on_import_image)
        m.open_pdf_requested.connect(self._on_import_pdf)
        m.import_image_requested.connect(self._on_import_image)
        m.import_pdf_requested.connect(self._on_import_pdf)
        m.save_requested.connect(self._on_save_processed)
        m.save_processed_requested.connect(self._on_save_processed)
        m.export_analysis_requested.connect(self._on_export_analysis)
        m.reset_processing_requested.connect(self._on_reset_processing)
        m.exit_requested.connect(self._on_exit)
        m.about_requested.connect(self._on_about)
        m.case_info_requested.connect(self._on_case_info)
        m.settings_requested.connect(
            lambda: self._switch_page(NavPage.SETTINGS.value)
        )
        m.zoom_in_requested.connect(self._on_zoom_in)
        m.zoom_out_requested.connect(self._on_zoom_out)
        m.zoom_fit_requested.connect(self._on_zoom_fit)
        m.zoom_actual_requested.connect(self._on_zoom_actual)
        m.fullscreen_requested.connect(self._on_fullscreen)
        m.toggle_nav_requested.connect(self._toggle_nav)
        m.toggle_inspector_requested.connect(self._toggle_inspector)
        m.toggle_toolbar_requested.connect(self._toggle_toolbar)
        m.toggle_statusbar_requested.connect(self._toggle_statusbar)
        m.run_analysis_requested.connect(self._on_run_analysis)
        m.generate_report_requested.connect(
            lambda: self._switch_page(NavPage.REPORT_GENERATOR.value)
        )

        # New menu signals
        m.new_workspace_requested.connect(self._on_new_workspace)
        m.open_case_history_requested.connect(self._on_open_case_history)
        m.save_case_requested.connect(self._on_save_case)
        m.command_palette_requested.connect(self._on_command_palette)
        m.scan_document_requested.connect(self._on_scan_document)

        # Toolbar signals
        t = self._toolbar
        t.new_case_clicked.connect(self._on_new_case)
        t.open_clicked.connect(self._on_open_document)
        t.open_image_clicked.connect(self._on_import_image)
        t.open_pdf_clicked.connect(self._on_import_pdf)
        t.import_clicked.connect(self._on_open_document)
        t.save_clicked.connect(self._on_save_processed)
        t.analysis_clicked.connect(self._on_run_analysis)
        t.report_clicked.connect(
            lambda: self._switch_page(NavPage.REPORT_GENERATOR.value)
        )
        t.compare_clicked.connect(lambda: self._show_info("Compare", "Compare tool active in document viewer."))
        t.scan_clicked.connect(self._on_scan_document)
        t.camera_clicked.connect(lambda: self._show_info("Camera", "Camera capture not connected."))

        # Dashboard signals
        dashboard = self._workspace.widget(self._pages[NavPage.DASHBOARD.value])
        dashboard.new_case_clicked.connect(self._on_new_case)
        dashboard.open_case_clicked.connect(self._on_open_case_history)
        dashboard.import_document_clicked.connect(self._on_open_document)
        dashboard.open_image_clicked.connect(self._on_import_image)
        dashboard.open_pdf_clicked.connect(self._on_import_pdf)
        dashboard.document_selected.connect(self._load_document)
        dashboard.run_analysis_clicked.connect(self._on_run_analysis)
        dashboard.generate_report_clicked.connect(
            lambda: self._switch_page(NavPage.REPORT_GENERATOR.value)
        )

        # Document viewer signals in DocumentAnalysisPage
        doc_page = self._doc_analysis_page()
        doc_page.document_viewer.document_loaded.connect(self._on_document_loaded)
        doc_page.document_viewer.zoom_changed.connect(
            lambda z: self._status_bar.set_zoom(z)
        )
        doc_page.document_viewer.page_changed.connect(self._on_page_changed)
        doc_page.document_viewer.file_dropped.connect(self._on_file_dropped)
        doc_page.document_viewer.open_image_requested.connect(self._on_import_image)
        doc_page.document_viewer.open_pdf_requested.connect(self._on_import_pdf)
        doc_page.save_processed_requested.connect(self._on_save_processed)

        # Synchronize HistogramPage processed-buffer provider
        hist_idx = self._pages.get(NavPage.HISTOGRAM.value)
        if hist_idx is not None:
            hist_page = self._workspace.widget(hist_idx)
            if hasattr(hist_page, "set_external_buffer_provider"):
                hist_page.set_external_buffer_provider(self._get_active_processed_bgr)

        # Hash panel
        self._inspector.hash_panel.calculate_requested.connect(
            self._on_calculate_hash
        )
        self._inspector.hash_panel.verify_requested.connect(
            self._on_verify_hash
        )

        ocr_page = self._workspace.widget(self._pages[NavPage.OCR.value])
        if hasattr(ocr_page, "document_import_requested"):
            ocr_page.document_import_requested.connect(self._load_document)

        forgery_idx = self._pages.get(NavPage.FORGERY_DETECTION.value)
        if forgery_idx is not None:
            forgery_page = self._workspace.widget(forgery_idx)
            if hasattr(forgery_page, "open_sift_requested"):
                forgery_page.open_sift_requested.connect(
                    lambda: self._switch_page(NavPage.COPY_MOVE_SIFT.value)
                )

        self._app_state.context_changed.connect(self._on_context_changed)

    # ── Tab Management ───────────────────────────────────────

    def _on_tab_close(self, index: int):
        """Close a workspace tab; the Module Launcher tab remains permanent."""
        if index == 0:
            return

        widget = self._tab_widget.widget(index)
        tab_text = self._tab_widget.tabText(index)
        module = getattr(widget, "_module_id", "")
        if module:
            self._module_tabs.pop(module, None)
        self._tab_widget.removeTab(index)

        # Remove from open documents tracking
        to_remove = [p for p, i in self._open_documents.items()
                     if self._tab_widget.indexOf(widget) == -1]
        for p in to_remove:
            self._open_documents.pop(p, None)

        self.statusBar().showMessage(f"Closed: {tab_text}", 2000)

    def _close_current_tab(self):
        """Close the currently active tab (Ctrl+W)."""
        idx = self._tab_widget.currentIndex()
        if idx > 0:  # Don't close Dashboard
            self._on_tab_close(idx)

    def _next_tab(self):
        """Switch to next tab (Ctrl+Tab)."""
        count = self._tab_widget.count()
        if count > 1:
            current = self._tab_widget.currentIndex()
            self._tab_widget.setCurrentIndex((current + 1) % count)

    def _prev_tab(self):
        """Switch to previous tab (Ctrl+Shift+Tab)."""
        count = self._tab_widget.count()
        if count > 1:
            current = self._tab_widget.currentIndex()
            self._tab_widget.setCurrentIndex((current - 1) % count)

    def _apply_workspace_mode_to_pages(self, module: str) -> None:
        """Inform mode-aware pages which workspace ('image', 'pdf', or '') is active."""
        self._nav_panel.set_module_mode(module)
        if not hasattr(self, "_pages"):
            return
        for page_name in (
            NavPage.DASHBOARD.value,
            NavPage.EVIDENCE_MANAGER.value,
            NavPage.METADATA.value,
            NavPage.REPORT_GENERATOR.value,
            NavPage.IMAGE_FORENSICS.value,
            NavPage.DOCUMENT_FORENSICS.value,
        ):
            idx = self._pages.get(page_name)
            if idx is not None:
                page = self._workspace.widget(idx)
                if hasattr(page, "set_workspace_mode"):
                    try:
                        page.set_workspace_mode(module)
                    except Exception as e:
                        logger.debug(f"Workspace mode update skipped for {page_name}: {e}")

    def _on_tab_changed(self, index: int):
        """Handle tab selection change and restore workspace-isolated state."""
        if index == 0:
            self._apply_workspace_mode_to_pages("")
            self._app_state.activate_workspace("")
            TransitionHelper.fade_rise(self._module_launcher)
            return

        widget = self._tab_widget.widget(index)
        module = getattr(widget, "_module_id", "")
        if not module:
            return

        layout = widget.layout()
        if layout is not None and self._workspace.parent() is not widget:
            layout.addWidget(self._workspace)

        self._apply_workspace_mode_to_pages(module)
        page_name = self._module_pages.get(
            module,
            NavPage.DOCUMENT_FORENSICS.value if module == "pdf" else NavPage.DOCUMENT_ANALYSIS.value,
        )
        idx = self._pages.get(page_name)
        if idx is not None:
            self._workspace.setCurrentIndex(idx)
            self._nav_panel.select_page(page_name)
            curr_page = self._workspace.widget(idx)
            if curr_page is not None:
                TransitionHelper.fade_rise(curr_page)

        # Restore retained workspace context without overwriting the other workspace's pages
        self._app_state.activate_workspace(module)

        if module in ("pdf", "image"):
            df_idx = self._pages.get(NavPage.DOCUMENT_FORENSICS.value)
            if df_idx is not None:
                doc_forensics = self._workspace.widget(df_idx)
                if hasattr(doc_forensics, "_module_selector"):
                    doc_forensics._module_selector.set_module(module)

    def _show_module_launcher(self):
        """Return focus to the module launcher."""
        self._tab_widget.setCurrentIndex(0)

    def _open_module_workspace(self, module: str):
        """Open or activate an Image or PDF module workspace tab."""
        module = (module or "").lower()
        if module not in ("image", "pdf"):
            return

        if module == "pdf":
            self._module_pages[module] = NavPage.DOCUMENT_FORENSICS.value
        else:
            self._module_pages[module] = NavPage.DOCUMENT_ANALYSIS.value

        existing = self._module_tabs.get(module)
        if existing is not None:
            self._tab_widget.setCurrentWidget(existing)
            self._on_tab_changed(self._tab_widget.indexOf(existing))
            return

        container = QWidget()
        container.setAttribute(
            cast(Qt.WidgetAttribute, Qt.WidgetAttribute.WA_StyledBackground), True
        )
        container.setStyleSheet("background-color: #F3F6F8;")
        container._module_id = module
        layout = QVBoxLayout(container)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self._workspace)

        title = "Image Forensics" if module == "image" else "PDF Forensics"
        tab_icon = (
            get_icon(Icons.IMAGE_FORENSICS, "#229D91")
            if module == "image"
            else get_icon(Icons.DOCUMENT, "#1A73B5")
        )
        index = self._tab_widget.addTab(container, tab_icon, title)
        self._tab_widget.setTabToolTip(index, f"module:{module}")
        close_btn = QPushButton()
        close_btn.setIcon(get_icon("mdi.close", "#64748B", 13))
        close_btn.setIconSize(QSize(13, 13))
        close_btn.setFixedSize(18, 18)
        close_btn.setToolTip(f"Close {title}")
        close_btn.setCursor(
            QCursor(cast(Qt.CursorShape, Qt.CursorShape.PointingHandCursor))
        )
        close_btn.setStyleSheet("""
            QPushButton {
                background-color: transparent;
                border: none;
                border-radius: 4px;
                padding: 0px;
            }
            QPushButton:hover {
                background-color: #FEE2E2;
            }
        """)
        close_btn.clicked.connect(
            lambda _checked=False, w=container: self._on_tab_close(self._tab_widget.indexOf(w))
        )
        self._tab_widget.tabBar().setTabButton(
            index,
            cast(QTabBar.ButtonPosition, QTabBar.ButtonPosition.RightSide),
            close_btn,
        )
        self._module_tabs[module] = container
        self._tab_widget.setCurrentIndex(index)

    def _open_document_tab(self, path: str, title: str) -> int:
        """Open a document in a new tab or switch to existing tab."""
        # Check if already open
        if path in self._open_documents:
            # Find the tab with this document and switch to it
            for i in range(self._tab_widget.count()):
                if self._tab_widget.tabToolTip(i) == path:
                    self._tab_widget.setCurrentIndex(i)
                    return i

        # Check tab limit
        if self._tab_widget.count() >= _MAX_TABS:
            QMessageBox.warning(
                self, "Tab Limit Reached",
                f"Maximum of {_MAX_TABS} tabs allowed.\n"
                "Please close some tabs before opening new documents."
            )
            return -1

        # Switch the stacked widget to document analysis page
        doc_page_idx = self._pages.get(NavPage.DOCUMENT_ANALYSIS.value, 1)
        self._workspace.setCurrentIndex(doc_page_idx)

        # Add new tab pointing to the stacked widget (which now shows doc analysis)
        tab_title = os.path.basename(title)
        if len(tab_title) > 25:
            tab_title = tab_title[:22] + "..."

        # For document tabs, we reuse tab 0's stacked widget
        # and just switch it to the correct page
        # We use the tab widget to track which document is "active"
        idx = self._tab_widget.currentIndex()
        self._open_documents[path] = idx

        self.statusBar().showMessage(f"Opened: {os.path.basename(title)}", 3000)
        return idx

    # ── Page Navigation ──────────────────────────────────────

    def _on_page_selected(self, page_name: str):
        idx = self._pages.get(page_name)
        if idx is not None:
            self._workspace.setCurrentIndex(idx)
            target_widget = self._workspace.widget(idx)
            if target_widget is not None:
                TransitionHelper.fade_rise(target_widget)
            current_widget = self._tab_widget.currentWidget()
            module = getattr(current_widget, "_module_id", "")
            if module:
                self._module_pages[module] = page_name
            # Synchronize document with ELA if switching to ELA page (image workspace only)
            if page_name == NavPage.ELA.value and self._current_document and module != "pdf":
                ela_page = cast(ELAPage, self._workspace.widget(idx))
                if not ela_page.viewer.get_current_image():
                    ela_page.load_document(self._current_document.file_path)
            # Synchronize document with OCR page if switching to OCR (PDF workspace)
            if page_name == NavPage.OCR.value and self._current_document and module != "image":
                ocr_page = self._workspace.widget(idx)
                if hasattr(ocr_page, "set_current_context"):
                    ocr_page.set_current_context(self._app_state.context)
                elif hasattr(ocr_page, "load_document"):
                    ocr_page.load_document(self._current_document.file_path)

    def _switch_page(self, page_name: str):
        idx = self._pages.get(page_name)
        if idx is not None:
            self._workspace.setCurrentIndex(idx)
            target_widget = self._workspace.widget(idx)
            if target_widget is not None:
                TransitionHelper.fade_rise(target_widget)
            self._nav_panel.select_page(page_name)
            current_widget = self._tab_widget.currentWidget()
            module = getattr(current_widget, "_module_id", "")
            if module:
                self._module_pages[module] = page_name

    # ── File Operations ──────────────────────────────────────

    def _on_open_document(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Open Document or Image", "",
            f"{ALL_FILTER};;{IMAGE_FILTER};;{PDF_FILTER};;All Files (*.*)"
        )
        if path:
            self._load_document(path)

    def _on_import_image(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Open Image", "",
            f"{IMAGE_FILTER};;All Files (*.*)"
        )
        if path:
            self._load_document(path)

    def _on_import_pdf(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Open PDF Document", "",
            f"{PDF_FILTER};;All Files (*.*)"
        )
        if path:
            self._load_document(path)

    def _on_scan_document(self):
        """Open the scanner dialog and load the scanned document."""
        dialog = ScannerDialog(self)
        dialog.document_scanned.connect(self._load_document)
        dialog.exec_()

    def _load_document(self, path: str):
        """Load a document and update the UI cleanly."""
        if getattr(self, "_loading_doc", False):
            return
        self._loading_doc = True
        try:
            path = os.path.normpath(os.path.abspath(path))
            if not os.path.exists(path):
                QMessageBox.warning(
                    self, "File Not Found",
                    f"The specified file does not exist:\n{path}"
                )
                return

            self._status_bar.set_status(AppStatus.LOADING)
            doc = load_document(path)
            if doc is None:
                self._status_bar.set_status(AppStatus.ERROR)
                QMessageBox.warning(
                    self, "Unable to Open Document",
                    f"Unable to open the selected document.\n\n"
                    f"Reason: Unsupported format or corrupted file.\n\n"
                    f"File: {path}"
                )
                return

            case = self._ensure_current_case()
            evidence = self._register_current_evidence(case, doc)
            self._current_case = case
            self._current_evidence = evidence
            self._current_document = doc

            file_type = (getattr(doc, "file_type", "") or "").upper()
            module = "pdf" if file_type == "PDF" or path.lower().endswith(".pdf") else "image"
            self._open_module_workspace(module)

            # Route the active evidence strictly to the matching workspace
            target_page = (
                NavPage.DOCUMENT_FORENSICS.value
                if module == "pdf"
                else NavPage.DOCUMENT_ANALYSIS.value
            )
            self._switch_page(target_page)

            # Load into DocumentAnalysisPage viewer ONLY for images so PDF loads never wipe active image state
            if module == "image":
                doc_page = self._doc_analysis_page()
                doc_page.document_viewer.load_file(path, document=doc, emit_signal=False)

            # Update inspector
            self._inspector.update_document(doc)

            # Emits context_changed -> _on_context_changed (syncs header, status bar, & workspace-scoped pages)
            self._app_state.set_current_context(case, evidence, doc)

            # Update status bar
            self._status_bar.set_document(doc.file_name)
            self._status_bar.set_page(1, max(1, doc.page_count))
            self._status_bar.set_status(AppStatus.DOCUMENT_LOADED)
            self._status_bar.set_integrity(doc.integrity_status)

            # Update dashboard recent files
            dashboard = self._workspace.widget(self._pages[NavPage.DASHBOARD.value])
            if hasattr(dashboard, "add_recent_document"):
                dashboard.add_recent_document(path)

            # Track in SQLite recent files
            try:
                db = get_db()
                db.add_recent_file(path, doc.file_name, doc.file_type)
                if self._current_case:
                    db.add_case_event(
                        self._current_case.case_id,
                        self._current_evidence.evidence_id if self._current_evidence else "",
                        "Document Loaded",
                        f"Loaded {doc.file_name}",
                    )
            except Exception:
                pass

            self.statusBar().showMessage(f"Loaded: {doc.file_name} (SHA-256 calculated)", 4000)
            logger.info(f"Document loaded successfully: {path}")

        except PermissionError:
            self._status_bar.set_status(AppStatus.ERROR)
            QMessageBox.critical(
                self, "Permission Denied",
                f"Permission denied while attempting to read file:\n{path}"
            )
        except Exception as e:
            import traceback
            traceback.print_exc()
            self._status_bar.set_status(AppStatus.ERROR)
            logger.error(f"Error loading document: {e}")
            if QApplication.instance() and hasattr(QApplication.instance(), "_headless") and QApplication.instance()._headless:
                pass
            else:
                QMessageBox.critical(
                    self, "Error",
                    f"An unexpected error occurred while loading the document:\n\n{str(e)}"
                )

        finally:
            self._loading_doc = False

    def _on_document_loaded(self, path: str):
        """Handle document loaded signal from viewer."""
        if path:
            norm_new = os.path.normpath(os.path.abspath(path))
            cur_path = os.path.normpath(os.path.abspath(self._current_document.file_path)) if self._current_document else ""
            if not self._current_document or cur_path != norm_new:
                self._load_document(norm_new)

    def _get_active_processed_bgr(self):
        """Return (bgr_array, is_bgr=True) if Document Analysis or ELA holds an active processed buffer."""
        from services import image_processing as ip
        doc_idx = self._pages.get(NavPage.DOCUMENT_ANALYSIS.value)
        if doc_idx is not None:
            doc_page = self._workspace.widget(doc_idx)
            if hasattr(doc_page, "document_viewer") and hasattr(doc_page.document_viewer, "is_modified"):
                if doc_page.document_viewer.is_modified():
                    qimg = doc_page.document_viewer.get_current_image()
                    arr = ip.qimage_to_cv(qimg) if qimg else None
                    if arr is not None:
                        return arr, True
        ela_idx = self._pages.get(NavPage.ELA.value)
        if ela_idx is not None:
            ela_page = self._workspace.widget(ela_idx)
            qimg = getattr(ela_page, "_ela_image", None)
            if qimg is not None and not qimg.isNull():
                arr = ip.qimage_to_cv(qimg)
                if arr is not None:
                    return arr, True
        return None, True

    def _on_page_changed(self, page_num: int):
        if self._current_document:
            safe_page = max(1, int(page_num))
            self._current_document.current_page = safe_page
            self._app_state.set_current_page(safe_page)
            self._status_bar.set_page(safe_page, max(1, self._current_document.page_count))
            hist_idx = self._pages.get(NavPage.HISTOGRAM.value)
            if hist_idx is not None:
                hist_page = self._workspace.widget(hist_idx)
                ctx = self._app_state.context
                if ctx and ctx.document and hasattr(hist_page, "set_current_context"):
                    hist_page.set_current_context(ctx)

    def _on_file_dropped(self, path: str):
        """Handle file dropped onto viewer."""
        self._load_document(path)

    def _set_active_case(self, case: CaseModel):
        """Set the authoritative active case across all pages and application state."""
        self._current_case = case
        self._status_bar.set_case(case.case_id)

        try:
            db = get_db()
            db.save_workspace_state("main_window", {
                "active_case_id": case.case_id,
                "active_document": self._current_document.file_path if self._current_document else "",
                "splitter_sizes": self._main_splitter.sizes() if hasattr(self, "_main_splitter") else []
            })
        except Exception:
            pass

        curr_ev = self._app_state.context.evidence if self._app_state.context else None
        curr_doc = self._app_state.context.document if self._app_state.context else None
        if curr_ev and curr_ev.case_id != case.case_id:
            curr_ev = None
            curr_doc = None
            self._current_evidence = None
            self._current_document = None
            self._inspector.update_document(None)

        self._app_state.set_current_context(case, curr_ev, curr_doc)

    def _ensure_current_case(self) -> CaseModel:
        """Ensure every evidence item belongs to a case."""
        if self._current_case:
            return self._current_case

        db = get_db()
        case_id = db.generate_case_id()
        now_dt = datetime.now()
        case = CaseModel(
            case_id=case_id,
            case_name="Untitled Forensic Investigation Case",
            title="Untitled Forensic Investigation Case",
            description="Auto-created case for imported evidence.",
            status="OPEN",
            created=now_dt,
            modified=now_dt,
        )
        db.create_case(case.to_dict())
        db.add_case_event(case_id, "", "Case Created", "Auto-created case for imported evidence")
        self._set_active_case(case)
        return case

    def _register_current_evidence(self, case: CaseModel, doc) -> EvidenceModel:
        """Create or reuse the evidence row for the loaded document."""
        db = get_db()
        existing = db.get_evidence_by_path(case.case_id, doc.file_path)
        if existing:
            evidence = EvidenceModel.from_dict(existing)
            # Reverify SHA-256 integrity against original stored acquisition digest
            if evidence.sha256 and evidence.sha256 != doc.sha256:
                doc.integrity_status = "INTEGRITY CHANGED"
                evidence.status = "INTEGRITY CHANGED"
                db.update_evidence(
                    evidence.evidence_id,
                    case.case_id,
                    {"status": "INTEGRITY CHANGED"},
                )
                db.add_case_event(
                    case.case_id, evidence.evidence_id, "INTEGRITY CHANGED",
                    f"SHA-256 mismatch for {doc.file_name}! Recorded: {evidence.sha256[:12]}..., Current: {doc.sha256[:12]}..."
                )
            else:
                doc.integrity_status = "INTEGRITY VERIFIED"
                evidence.status = "INTEGRITY VERIFIED"
                if existing.get("status") != "INTEGRITY VERIFIED":
                    db.update_evidence(
                        evidence.evidence_id,
                        case.case_id,
                        {"status": "INTEGRITY VERIFIED"},
                    )
            evidence.sha256 = evidence.sha256 or doc.sha256
            evidence.md5 = evidence.md5 or doc.md5
            if isinstance(getattr(doc, "metadata_record", None), dict):
                doc.metadata_record["case_id"] = case.case_id
                doc.metadata_record["evidence_id"] = evidence.evidence_id
                doc.metadata_record.setdefault("integrity", {})["expected_acquisition_sha256"] = evidence.sha256
                doc.metadata_record["integrity"]["matches_expected"] = (evidence.sha256 == doc.sha256)
            return evidence

        evidence = EvidenceModel(
            evidence_id=db.generate_evidence_id(case.case_id),
            case_id=case.case_id,
            name=doc.file_name,
            evidence_type="Original Evidence",
            source=doc.file_path,
            file_path=doc.file_path,
            sha256=doc.sha256,
            md5=doc.md5,
            status="INTEGRITY VERIFIED" if doc.sha256 else "Pending",
            reviewed=False,
            relevant=True,
            file_type=doc.file_type,
            file_size=doc.file_size,
            page_count=doc.page_count,
            width=doc.width,
            height=doc.height,
        )
        doc.integrity_status = "INTEGRITY VERIFIED" if doc.sha256 else "Pending"
        db.add_evidence(evidence.to_dict())
        db.add_processing_history(
            case.case_id,
            evidence.evidence_id,
            "Evidence imported",
            {
                "filename": doc.file_name,
                "sha256": doc.sha256,
                "file_type": doc.file_type,
                "file_size": doc.file_size,
            },
        )
        if isinstance(getattr(doc, "metadata_record", None), dict):
            doc.metadata_record["case_id"] = case.case_id
            doc.metadata_record["evidence_id"] = evidence.evidence_id
            doc.metadata_record.setdefault("integrity", {})["expected_acquisition_sha256"] = evidence.sha256
            doc.metadata_record["integrity"]["matches_expected"] = True
        return evidence

    _IMAGE_ONLY_PAGES = {
        NavPage.DOCUMENT_ANALYSIS.value,
        NavPage.IMAGE_FORENSICS.value,
        NavPage.ELA.value,
        NavPage.HISTOGRAM.value,
        NavPage.WATERMARK.value,
        NavPage.FORGERY_DETECTION.value,
        NavPage.NOISE_ANALYSIS.value,
    }
    _PDF_ONLY_PAGES = {
        NavPage.DOCUMENT_FORENSICS.value,
        NavPage.OCR.value,
    }

    def _sync_context_to_pages(self, context: CurrentDocumentContext):
        """Push the current evidence/document only to workspace-appropriate pages."""
        kind = (
            getattr(context, "workspace_kind", "")
            or self._app_state.active_workspace_kind
            or ""
        ).lower()
        for page_name, idx in self._pages.items():
            # Enforce strict workspace isolation: never let PDF updates overwrite Image pages or vice-versa
            if kind == "pdf" and page_name in self._IMAGE_ONLY_PAGES:
                continue
            if kind == "image" and page_name in self._PDF_ONLY_PAGES:
                continue

            page = self._workspace.widget(idx)
            if hasattr(page, "set_current_context"):
                try:
                    page.set_current_context(context)
                except Exception as e:
                    logger.debug(f"Error syncing context to {page_name}: {e}")
            elif context.document and hasattr(page, "load_document"):
                try:
                    page.load_document(context.document.file_path)
                except TypeError:
                    pass

    def _on_context_changed(self, context: CurrentDocumentContext):
        """Update ordered header ribbon, inspector, status bar, and scoped pages."""
        evidence = context.evidence
        doc = context.document
        case = context.case
        self._current_case = case
        self._current_evidence = evidence
        self._current_document = doc

        self._sync_context_to_pages(context)
        self._inspector.update_document(doc)

        if hasattr(self, "_app_header"):
            self._app_header.update_context(case, evidence, doc)

        self._status_bar.set_case(case.case_id if case else "")
        self._status_bar.set_evidence(evidence.evidence_id if evidence else "")
        self._status_bar.set_document(doc.file_name if doc else "")
        if doc:
            self._status_bar.set_page(getattr(doc, "current_page", 1), max(1, doc.page_count))
            self._status_bar.set_integrity(doc.integrity_status or "INTEGRITY VERIFIED")
        else:
            self._status_bar.set_page(0, 0)
            self._status_bar.set_integrity("")

    def _toggle_inspector(self):
        """Toggle right-side forensic inspector visibility and expand/restore workspace."""
        if hasattr(self, "_inspector"):
            is_vis = self._inspector.isVisible()
            self._inspector.setVisible(not is_vis)
            if not is_vis:
                total_w = self.width() if self.width() > 800 else 1600
                self._main_splitter.setSizes([int(total_w * 0.22), int(total_w * 0.53), int(total_w * 0.25)])

    def _on_close_document(self):
        """Close the active document while preserving the current case."""
        if self._current_evidence and self._current_evidence.status == "Pending":
            _yes = cast(QMessageBox.StandardButton, QMessageBox.StandardButton.Yes)
            _no = cast(QMessageBox.StandardButton, QMessageBox.StandardButton.No)
            reply = QMessageBox.question(
                self, "Unsaved Evidence",
                "This document has not been explicitly saved to the case.\n\n"
                "Closing it will clear the active workspace. Do you want to proceed?",
                cast(QMessageBox.StandardButtons, cast(int, _yes) | cast(int, _no)),
                _no,
            )
            if reply == _no:
                return

        try:
            if self._current_case and self._current_evidence:
                db = get_db()
                db.add_case_event(
                    self._current_case.case_id,
                    self._current_evidence.evidence_id,
                    "Document Closed",
                    "Closed active document",
                )
        except Exception:
            pass

        kind = self._app_state.active_workspace_kind
        self._current_document = None
        self._current_evidence = None
        self._inspector.update_document(None)

        if kind != "image":
            ocr_page = self._workspace.widget(self._pages[NavPage.OCR.value])
            if hasattr(ocr_page, "reset_workspace"):
                ocr_page.reset_workspace(clear_document=True)
            df_page = self._workspace.widget(self._pages[NavPage.DOCUMENT_FORENSICS.value])
            if hasattr(df_page, "set_current_context"):
                df_page.set_current_context(CurrentDocumentContext(case=self._current_case, workspace_kind="pdf"))

        if kind != "pdf":
            doc_page = self._workspace.widget(self._pages[NavPage.DOCUMENT_ANALYSIS.value])
            if hasattr(doc_page, "clear_workspace"):
                doc_page.clear_workspace()

        self._app_state.clear_document(keep_case=True, workspace_kind=kind)
        if hasattr(self, "_app_header"):
            self._app_header.update_context(self._current_case, None, None)
        self._status_bar.set_evidence("")
        self._status_bar.set_document("")
        self._status_bar.set_page(0, 0)
        self._status_bar.set_integrity("")

        self.statusBar().showMessage("Current document closed. Case remains open.", 3000)

    def _doc_analysis_page(self) -> DocumentAnalysisPage:
        """Return the DocumentAnalysisPage instance from the workspace stack."""
        return cast(
            DocumentAnalysisPage,
            self._workspace.widget(self._pages[NavPage.DOCUMENT_ANALYSIS.value]),
        )

    def _on_save_processed(self):
        """Save the current working copy/processed image to a user-specified path."""
        doc_page = self._doc_analysis_page()
        img = doc_page.get_processed_image()
        if not img or img.isNull():
            QMessageBox.information(
                self, "No Image to Save",
                "There is no active document or processed image to save."
            )
            return

        default_name = "processed_image.png"
        if self._current_document and self._current_document.file_name:
            base, _ = os.path.splitext(self._current_document.file_name)
            default_name = f"{base}_processed.png"

        out_path, _ = QFileDialog.getSaveFileName(
            self, "Save Processed Image", default_name,
            "PNG Image (*.png);;JPEG Image (*.jpg *.jpeg);;TIFF Image (*.tiff *.tif);;BMP Image (*.bmp)"
        )

        if out_path:
            # Prevent accidental silent overwrite of original source
            if self._current_document and os.path.normcase(os.path.realpath(out_path)) == os.path.normcase(os.path.realpath(self._current_document.file_path)):
                QMessageBox.warning(
                    self, "Protected File",
                    "Forensic integrity rule: Cannot overwrite the original evidence file directly.\n"
                    "Please specify a different filename for the processed result."
                )
                return

            try:
                success = img.save(out_path)
                if success:
                    QMessageBox.information(
                        self, "Image Saved",
                        f"Processed image saved successfully:\n{out_path}"
                    )
                    self.statusBar().showMessage(f"Saved: {os.path.basename(out_path)}", 3000)
                else:
                    QMessageBox.critical(
                        self, "Save Error",
                        f"Failed to write image data to:\n{out_path}"
                    )
            except Exception as e:
                QMessageBox.critical(
                    self, "Save Error",
                    f"An error occurred while saving the image:\n{str(e)}"
                )

    def _on_export_analysis(self):
        """Export analysis result image."""
        self._on_save_processed()

    def _on_reset_processing(self):
        """Reset processing on the active document analysis page."""
        self._doc_analysis_page().reset_processing()
        self.statusBar().showMessage("Processing reset to original evidence.", 3000)

    # ── Case Operations ──────────────────────────────────────

    def _on_new_case(self):
        dialog = NewCaseDialog(self)
        if dialog.exec_() == NewCaseDialog.Accepted:
            case = dialog.get_case()
            if case:
                self._set_active_case(case)
                self.statusBar().showMessage(
                    f"Case created: {case.case_id} — {case.case_name}", 4000
                )
                logger.info(f"Case created and set active: {case.case_id}")

    def _on_open_case_history(self):
        """Open the case history browser dialog."""
        dialog = CaseHistoryDialog(self)
        dialog.case_selected.connect(self._load_case)
        dialog.exec_()

    def _load_case(self, case: CaseModel):
        """Load a case from the history dialog."""
        self._set_active_case(case)
        self.statusBar().showMessage(
            f"Case loaded: {case.case_id} — {case.case_name}", 4000
        )
        logger.info(f"Case loaded from history: {case.case_id}")

    def _on_save_case(self):
        """Save current case state to SQLite."""
        if not self._current_case:
            QMessageBox.information(
                self, "No Active Case",
                "No case is currently open. Create a new case first."
            )
            return

        try:
            db = get_db()
            updates = {
                "case_name": self._current_case.case_name,
                "title": self._current_case.title,
                "examiner": self._current_case.examiner_name,
                "organization": self._current_case.organization,
                "description": self._current_case.description,
                "reference_number": self._current_case.reference_number,
                "notes": self._current_case.notes,
                "status": self._current_case.status,
            }
            success = db.update_case(self._current_case.case_id, updates)
            if success:
                self.statusBar().showMessage(
                    f"Case saved: {self._current_case.case_id} — {self._current_case.case_name}", 3000
                )
            else:
                self.statusBar().showMessage("Case save failed.", 3000)
        except Exception as e:
            QMessageBox.warning(
                self, "Save Error",
                f"Could not save case:\n{str(e)}"
            )

    def _on_new_workspace(self):
        """Clear current document and processing state without deleting the case."""
        _yes = cast(QMessageBox.StandardButton, QMessageBox.StandardButton.Yes)
        _no = cast(QMessageBox.StandardButton, QMessageBox.StandardButton.No)
        reply = QMessageBox.question(
            self, "New Workspace",
            "This will clear the active document, working image, and OCR results.\n"
            "The current case remains saved in the database.\n\n"
            "Continue?",
            cast(QMessageBox.StandardButtons, cast(int, _yes) | cast(int, _no)),
            _no,
        )
        if reply != _yes:
            return

        # Close all document tabs (except Dashboard)
        while self._tab_widget.count() > 1:
            self._tab_widget.removeTab(1)
        self._open_documents.clear()

        self._current_document = None
        self._current_evidence = None
        self._inspector.update_document(None)
        ocr_page = self._workspace.widget(self._pages[NavPage.OCR.value])
        if hasattr(ocr_page, "reset_workspace"):
            ocr_page.reset_workspace(clear_document=True)
        doc_page = self._workspace.widget(self._pages[NavPage.DOCUMENT_ANALYSIS.value])
        if hasattr(doc_page, "clear_workspace"):
            doc_page.clear_workspace()
        self._app_state.clear_document(keep_case=True)

        # Reset to dashboard
        self._switch_page(NavPage.DASHBOARD.value)

        # Reset status bar
        self._status_bar.set_status(AppStatus.READY)
        self._status_bar.set_evidence("")
        self._status_bar.set_document("")
        self._status_bar.set_page(0, 0)
        self._status_bar.set_integrity("")

        self.statusBar().showMessage("Workspace reset.", 3000)

    def _on_case_info(self):
        dialog = CaseInfoDialog(self._current_case, self)
        dialog.exec_()

    def _on_exit(self) -> None:
        self.close()

    # ── Hash ─────────────────────────────────────────────────

    def _on_calculate_hash(self):
        if not self._current_document or not self._current_document.file_path:
            self.statusBar().showMessage("No document loaded.", 3000)
            return

        path = self._current_document.file_path
        if not os.path.exists(path):
            self._current_document.integrity_status = "MISSING FILE"
            self._inspector.hash_panel.update_hashes("", "", "MISSING FILE")
            self._status_bar.set_integrity("MISSING FILE")
            QMessageBox.warning(self, "File Missing", f"Source evidence file is no longer accessible:\n{path}")
            return

        sha256, md5 = self._app_state.get_cached_hashes(path, force_rehash=True)
        self._current_document.sha256 = sha256
        self._current_document.md5 = md5

        baseline_sha = getattr(self._current_evidence, "sha256", "") if self._current_evidence else ""
        if baseline_sha and sha256 and baseline_sha.lower() != sha256.lower():
            status = "INTEGRITY CHANGED"
            if self._current_case and self._current_evidence:
                db = get_db()
                db.update_evidence(self._current_evidence.evidence_id, self._current_case.case_id, {"status": status})
                db.add_case_event(
                    self._current_case.case_id,
                    self._current_evidence.evidence_id,
                    "INTEGRITY CHANGED",
                    f"Disk hash changed! Recorded: {baseline_sha[:12]}..., Current: {sha256[:12]}...",
                )
        else:
            status = "INTEGRITY VERIFIED" if sha256 else "Error"

        self._current_document.integrity_status = status
        if self._current_evidence:
            self._current_evidence.status = status

        self._inspector.hash_panel.update_hashes(sha256, md5, status)
        self._status_bar.set_integrity(status)
        if hasattr(self, "_app_header"):
            self._app_header.update_context(self._current_case, self._current_evidence, self._current_document)
        self.statusBar().showMessage(f"Hash calculation complete ({status}).", 3000)

    def _on_verify_hash(self):
        if not self._current_document or not self._current_document.file_path:
            self.statusBar().showMessage("No document loaded.", 3000)
            return

        expected = (
            (self._current_evidence.sha256 if self._current_evidence else "")
            or self._current_document.sha256
        )
        if not expected:
            self._on_calculate_hash()
            return

        path = self._current_document.file_path
        if not os.path.exists(path):
            status = "MISSING FILE"
            self._current_document.integrity_status = status
            self._status_bar.set_integrity(status)
            QMessageBox.critical(self, "Verification Failed", f"Source file missing on disk:\n{path}")
            return

        current_sha, current_md5 = self._app_state.get_cached_hashes(path, force_rehash=True)
        matched = bool(current_sha and current_sha.lower() == expected.lower())
        status = "INTEGRITY VERIFIED" if matched else "INTEGRITY CHANGED"
        self._current_document.sha256 = current_sha
        self._current_document.md5 = current_md5
        self._current_document.integrity_status = status

        if self._current_evidence:
            self._current_evidence.status = status
            if self._current_case:
                try:
                    db = get_db()
                    db.update_evidence(self._current_evidence.evidence_id, self._current_case.case_id, {"status": status})
                    if not matched:
                        db.add_case_event(
                            self._current_case.case_id,
                            self._current_evidence.evidence_id,
                            "INTEGRITY CHANGED",
                            f"Verification failed: expected {expected[:12]}..., disk {current_sha[:12]}...",
                        )
                except Exception as exc:
                    logger.warning(f"Integrity verification DB log notice: {exc}")

        self._inspector.hash_panel.update_hashes(current_sha, current_md5, status)
        self._status_bar.set_integrity(status)
        if hasattr(self, "_app_header"):
            self._app_header.update_context(self._current_case, self._current_evidence, self._current_document)

        if matched:
            QMessageBox.information(
                self, "Hash Verification",
                f"On-disk file integrity verified.\n\n"
                f"Expected SHA-256: {expected}\n"
                f"Computed SHA-256: {current_sha}\n"
                f"Computed MD5: {current_md5}\n\n"
                f"Status: Match (Original Evidence Integrity Intact)"
            )
        else:
            QMessageBox.warning(
                self, "Integrity Mismatch Detected",
                f"WARNING: File bytes on disk differ from recorded evidence hash!\n\n"
                f"Recorded SHA-256: {expected}\n"
                f"Current Disk SHA-256: {current_sha}\n\n"
                f"Status: {status}"
            )

    # ── View Operations ──────────────────────────────────────

    def _on_zoom_in(self):
        self._doc_analysis_page().document_viewer.zoom_in()

    def _on_zoom_out(self):
        self._doc_analysis_page().document_viewer.zoom_out()

    def _on_zoom_fit(self):
        self._doc_analysis_page().document_viewer.fit_to_window()

    def _on_zoom_actual(self):
        self._doc_analysis_page().document_viewer.zoom_to_actual()

    def _on_fullscreen(self):
        if self.isFullScreen():
            self.showMaximized()
        else:
            self.showFullScreen()

    def _toggle_nav(self):
        self._nav_panel.setVisible(not self._nav_panel.isVisible())

    def _toggle_toolbar(self):
        self._toolbar.setVisible(not self._toolbar.isVisible())

    def _toggle_statusbar(self):
        self._status_bar.setVisible(not self._status_bar.isVisible())

    # ── Command Palette ──────────────────────────────────────

    def _on_command_palette(self):
        """Open the command palette (Ctrl+K)."""
        commands = self._build_command_list()
        palette = CommandPalette(commands, self)
        palette.exec_()

    def _build_command_list(self):
        """Build the full list of available commands."""
        commands = [
            # File
            CommandItem("New Case", "File", Icons.NEW_CASE, "Ctrl+N", self._on_new_case),
            CommandItem("Open Document", "File", Icons.OPEN, "Ctrl+O", self._on_open_document),
            CommandItem("Open Image", "File", Icons.IMAGE_FORENSICS, "Ctrl+I", self._on_import_image),
            CommandItem("Open PDF", "File", Icons.DOCUMENT, "Ctrl+D", self._on_import_pdf),
            CommandItem("Open Case History", "File", Icons.FOLDER, "", self._on_open_case_history),
            CommandItem("New Workspace", "File", Icons.ADD, "Ctrl+Shift+N", self._on_new_workspace),
            CommandItem("Save", "File", Icons.SAVE, "Ctrl+S", self._on_save_processed),
            CommandItem("Save Case", "File", Icons.SAVE, "", self._on_save_case),
            CommandItem("Export Analysis", "File", Icons.EXPORT, "", self._on_export_analysis),

            # View
            CommandItem("Zoom In", "View", Icons.ZOOM_IN, "Ctrl++", self._on_zoom_in),
            CommandItem("Zoom Out", "View", Icons.ZOOM_OUT, "Ctrl+-", self._on_zoom_out),
            CommandItem("Fit to Window", "View", Icons.FIT, "", self._on_zoom_fit),
            CommandItem("Actual Size (100%)", "View", Icons.ZOOM_IN, "", self._on_zoom_actual),
            CommandItem("Toggle Fullscreen", "View", Icons.FULLSCREEN, "F11", self._on_fullscreen),
            CommandItem("Toggle Sidebar", "View", Icons.COLLAPSE, "", self._toggle_nav),
            CommandItem("Toggle Inspector", "View", Icons.EXPAND, "", self._toggle_inspector),

            # Navigation
            CommandItem("Dashboard", "Navigation", Icons.DASHBOARD, "",
                        lambda: self._switch_page(NavPage.DASHBOARD.value)),
            CommandItem("Document Analysis", "Navigation", Icons.DOCUMENT, "",
                        lambda: self._switch_page(NavPage.DOCUMENT_ANALYSIS.value)),
            CommandItem("Image Forensics", "Navigation", Icons.IMAGE_FORENSICS, "",
                        lambda: self._switch_page(NavPage.IMAGE_FORENSICS.value)),
            CommandItem("Document Forensics", "Navigation", Icons.DOC_FORENSICS, "",
                        lambda: self._switch_page(NavPage.DOCUMENT_FORENSICS.value)),
            CommandItem("Error Level Analysis", "Navigation", Icons.ELA, "",
                        lambda: self._switch_page(NavPage.ELA.value)),
            CommandItem("Metadata", "Navigation", Icons.METADATA, "",
                        lambda: self._switch_page(NavPage.METADATA.value)),
            CommandItem("OCR & Text Extraction", "Navigation", Icons.OCR, "",
                        lambda: self._switch_page(NavPage.OCR.value)),
            CommandItem("Watermark Detection", "Navigation", Icons.WATERMARK, "",
                        lambda: self._switch_page(NavPage.WATERMARK.value)),
            CommandItem("Forgery Detection", "Navigation", Icons.FORGERY, "",
                        lambda: self._switch_page(NavPage.FORGERY_DETECTION.value)),
            CommandItem("Copy-Move Forgery Detection (SIFT)", "Analysis", Icons.FORGERY, "",
                        lambda: self._switch_page(NavPage.COPY_MOVE_SIFT.value)),
            CommandItem("Evidence Manager", "Navigation", Icons.EVIDENCE, "",
                        lambda: self._switch_page(NavPage.EVIDENCE_MANAGER.value)),
            CommandItem("Evidence Fusion", "Navigation", Icons.ANALYSIS, "",
                        lambda: self._switch_page(NavPage.EVIDENCE_FUSION.value)),
            CommandItem("Report Generator", "Navigation", Icons.REPORT, "",
                        lambda: self._switch_page(NavPage.REPORT_GENERATOR.value)),
            CommandItem("Batch Processing", "Navigation", Icons.BATCH, "",
                        lambda: self._switch_page(NavPage.BATCH_PROCESSING.value)),
            CommandItem("Settings", "Navigation", Icons.SETTINGS, "",
                        lambda: self._switch_page(NavPage.SETTINGS.value)),

            # Analysis
            CommandItem("Run Analysis", "Analysis", Icons.ANALYSIS, "", self._on_run_analysis),
            CommandItem("Generate Report", "Analysis", Icons.REPORT_GEN, "",
                        lambda: self._switch_page(NavPage.REPORT_GENERATOR.value)),
            CommandItem("Reset Processing", "Analysis", Icons.REFRESH, "", self._on_reset_processing),
            CommandItem("Calculate Hash", "Analysis", Icons.HASH, "", self._on_calculate_hash),

            # Help
            CommandItem("About Antordrishti", "Help", Icons.ABOUT, "", self._on_about),
            CommandItem("Case Information", "Help", Icons.INFO, "", self._on_case_info),
        ]
        return commands

    # ── Analysis ─────────────────────────────────────────────

    def _on_run_analysis(self):
        if not self._current_document:
            self._show_info(
                "Analysis",
                "No document loaded. Please import a document before running analysis."
            )
            return
        self._show_info(
            "Analysis Engine",
            "Analysis engine not connected.\n\n"
            "The forensic analysis backend will be available when "
            "the engine modules are integrated."
        )

    # ── About ────────────────────────────────────────────────

    def _on_about(self):
        AboutDialog(self).exec_()

    # ── Workspace Restoration ────────────────────────────────

    def _save_workspace(self):
        """Save workspace state to SQLite on close."""
        try:
            db = get_db()
            state = {
                "active_case_id": self._current_case.case_id if self._current_case else "",
                "active_document": self._current_document.file_path if self._current_document else "",
                "splitter_sizes": self._main_splitter.sizes(),
            }
            db.save_workspace_state("main_window", state)
            logger.info("Workspace state saved.")
        except Exception as e:
            logger.warning(f"Could not save workspace state: {e}")

    def _restore_workspace(self):
        """Restore workspace state from SQLite on startup."""
        try:
            db = get_db()
            state = db.load_workspace_state("main_window")
            if not state or not isinstance(state, dict):
                return

            # Restore splitter sizes
            splitter_sizes = state.get("splitter_sizes")
            if splitter_sizes and isinstance(splitter_sizes, list) and len(splitter_sizes) == 3:
                self._main_splitter.setSizes(splitter_sizes)

            # Restore active case
            case_id = state.get("active_case_id", "")
            if case_id:
                case_data = db.get_case(case_id)
                if case_data:
                    case = CaseModel.from_dict(case_data)
                    self._set_active_case(case)
                    logger.info(f"Restored case: {case_id} — {case.case_name}")

            # Restore active document
            doc_path = state.get("active_document", "")
            if doc_path and os.path.exists(doc_path):
                QTimer.singleShot(500, lambda: self._load_document(doc_path))
                logger.info(f"Restoring document: {doc_path}")

        except Exception as e:
            logger.warning(f"Could not restore workspace state: {e}")

    def closeEvent(self, event):
        """Save workspace state, stop background workers gracefully, and close SQLite safely."""
        self._save_workspace()
        try:
            for idx in self._pages.values():
                pg = self._workspace.widget(idx)
                if pg is None:
                    continue
                if hasattr(pg, "shutdown_workers"):
                    pg.shutdown_workers(timeout_ms=2000)
                if hasattr(pg, "shutdown_worker"):
                    pg.shutdown_worker()
                if hasattr(pg, "_doc_exam_widget") and hasattr(pg._doc_exam_widget, "shutdown_workers"):
                    pg._doc_exam_widget.shutdown_workers(timeout_ms=2000)
                if hasattr(pg, "_image_exam_widget") and hasattr(pg._image_exam_widget, "shutdown_workers"):
                    pg._image_exam_widget.shutdown_workers(timeout_ms=2000)
                w = getattr(pg, "_worker", None)
                if w is not None and hasattr(w, "isRunning") and w.isRunning():
                    if hasattr(w, "cancel"):
                        w.cancel()
                    w.wait(2000)
                aw = getattr(pg, "_active_worker", None)
                if aw is not None and hasattr(aw, "isRunning") and aw.isRunning():
                    if hasattr(aw, "cancel"):
                        aw.cancel()
                    aw.wait(2000)
        except Exception as exc:
            logger.debug(f"Worker teardown notice: {exc}")
        try:
            get_db().close()
        except Exception as exc:
            logger.debug(f"Database shutdown notice: {exc}")
        super().closeEvent(event)

    # ── Utilities ────────────────────────────────────

    def _show_info(self, title: str, message: str):
        QMessageBox.information(self, title, message)
