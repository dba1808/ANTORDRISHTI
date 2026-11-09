"""
Antordrishti — IndicOCR Model Setup & Verification Dialog
Provides examiners with a controlled interface to download, link, verify,
and manage Bodhan AI IndicOCR weights (PP-DocLayoutV3 + Qwen3.5-0.8B).
"""

import os
import logging
from typing import Optional

from PyQt5.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QLineEdit, QRadioButton, QButtonGroup, QProgressBar,
    QPlainTextEdit, QFileDialog, QMessageBox, QFrame, QGroupBox
)
from PyQt5.QtCore import Qt, QThread, pyqtSignal

from app.theme import Colors, Spacing
from services.indic_ocr_installer import (
    IndicOCRInstaller,
    IndicOCRState,
    get_default_indic_ocr_dir,
    EXPECTED_DOWNLOAD_SIZE_BYTES,
    MIN_FREE_DISK_SPACE_BYTES,
)

logger = logging.getLogger("antordrishti.ui.indic_setup")


class IndicOCRInstallWorker(QThread):
    """Background worker for downloading or verifying IndicOCR without locking UI."""

    progress_signal = pyqtSignal(str, int)  # message, percentage
    finished_signal = pyqtSignal(bool, str) # success, message

    def __init__(self, mode: str, token_or_path: str, target_dir: Optional[str] = None, parent=None):
        super().__init__(parent)
        self.mode = mode
        self.token_or_path = token_or_path
        self.target_dir = target_dir
        self.installer = IndicOCRInstaller(target_dir=target_dir)

    def cancel(self):
        self.installer.cancel()

    def run(self):
        def _cb(msg: str, pct: int):
            self.progress_signal.emit(msg, pct)

        if self.mode == "download":
            success = self.installer.download_from_huggingface(
                token=self.token_or_path,
                progress_cb=_cb,
            )
            msg = "Installation successful and verified." if success else self.installer.error_message
            self.finished_signal.emit(success, msg)
        else:
            success = self.installer.install_from_local_directory(
                source_dir=self.token_or_path,
                progress_cb=_cb,
            )
            msg = "Local model registered and verified." if success else self.installer.error_message
            self.finished_signal.emit(success, msg)


class IndicOCRSetupDialog(QDialog):
    """Modal dialog for IndicOCR model installation, file verification, and activation."""

    model_installed_signal = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("IndicOCR Model Setup — Antordrishti")
        self.setMinimumSize(620, 560)
        self.setStyleSheet(f"background-color: {Colors.PANEL};")

        self._worker: Optional[IndicOCRInstallWorker] = None
        self._installer = IndicOCRInstaller()

        self._init_ui()
        self._refresh_status()

    def _init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(10)

        # Header Title
        title = QLabel("Bodhan AI IndicOCR Setup & Activation")
        title.setStyleSheet(f"font-size: 16px; font-weight: 700; color: {Colors.TEXT_PRIMARY};")
        layout.addWidget(title)

        subtitle = QLabel(
            "Local neural vision-language model (PP-DocLayoutV3 + Qwen3.5-0.8B) "
            "for printed Indian-language document extraction."
        )
        subtitle.setWordWrap(True)
        subtitle.setStyleSheet(f"font-size: 11px; color: {Colors.TEXT_SECONDARY};")
        layout.addWidget(subtitle)

        # Technical Specifications Card
        specs_box = QGroupBox("Forensic Model Specifications")
        specs_box.setStyleSheet("""
            QGroupBox {
                font-size: 11px; font-weight: 600; color: #475569;
                border: 1px solid #CBD5E1; border-radius: 6px; margin-top: 6px; padding-top: 10px;
            }
        """)
        specs_layout = QVBoxLayout(specs_box)
        specs_layout.setSpacing(4)

        specs_info = (
            "• <b>Languages Supported:</b> 22 Scheduled Indian Languages + English (Assamese, Bengali, Bodo, Dogri, Gujarati, Hindi, Kannada, Kashmiri, Konkani, Maithili, Malayalam, Manipuri, Marathi, Nepali, Odia, Punjabi, Sanskrit, Santali, Sindhi, Tamil, Telugu, Urdu, English)<br>"
            "• <b>Weights Download Size:</b> ~1.83 GB | <b>Required Disk Space:</b> ≥ 2.50 GB free<br>"
            "• <b>Memory & CPU:</b> ~400 MB RAM, runs fully offline on CPU without requiring CUDA<br>"
            "• <b>Source Repository:</b> <a href='https://huggingface.co/bodhan-ai/indic-ocr'>https://huggingface.co/bodhan-ai/indic-ocr</a> (Gated Model)"
        )
        specs_label = QLabel(specs_info)
        specs_label.setOpenExternalLinks(True)
        specs_label.setWordWrap(True)
        specs_label.setStyleSheet("font-size: 11px; color: #334155; line-height: 1.4;")
        specs_layout.addWidget(specs_label)
        layout.addWidget(specs_box)

        # Source Selection Group
        source_group = QGroupBox("Installation Source")
        source_group.setStyleSheet("""
            QGroupBox {
                font-size: 11px; font-weight: 600; color: #475569;
                border: 1px solid #CBD5E1; border-radius: 6px; margin-top: 6px; padding-top: 10px;
            }
        """)
        src_layout = QVBoxLayout(source_group)
        src_layout.setSpacing(8)

        self._btn_group = QButtonGroup(self)

        # Option A: Download from HF
        self._radio_download = QRadioButton("Download from Hugging Face Hub (Gated - requires token or accepted terms)")
        self._radio_download.setChecked(True)
        self._btn_group.addButton(self._radio_download)
        src_layout.addWidget(self._radio_download)

        hf_row = QHBoxLayout()
        hf_row.setContentsMargins(20, 0, 0, 0)
        hf_lbl = QLabel("HF Token:")
        hf_lbl.setStyleSheet("font-size: 11px; color: #64748B;")
        self._token_input = QLineEdit()
        self._token_input.setPlaceholderText("hf_... (Optional if huggingface-cli login is active)")
        self._token_input.setStyleSheet("font-size: 11px; padding: 4px 8px; border: 1px solid #CBD5E1; border-radius: 4px;")
        hf_row.addWidget(hf_lbl)
        hf_row.addWidget(self._token_input)
        src_layout.addLayout(hf_row)

        # Option B: Local Directory
        self._radio_local = QRadioButton("Register Pre-Downloaded Weights Folder (Offline / Local Copy)")
        self._btn_group.addButton(self._radio_local)
        src_layout.addWidget(self._radio_local)

        local_row = QHBoxLayout()
        local_row.setContentsMargins(20, 0, 0, 0)
        self._local_path_input = QLineEdit()
        self._local_path_input.setPlaceholderText("Select folder containing config.json and model.safetensors...")
        self._local_path_input.setStyleSheet("font-size: 11px; padding: 4px 8px; border: 1px solid #CBD5E1; border-radius: 4px;")
        self._btn_browse = QPushButton("Browse...")
        self._btn_browse.setStyleSheet("font-size: 11px; padding: 4px 10px; background-color: #F1F5F9; border: 1px solid #CBD5E1; border-radius: 4px;")
        self._btn_browse.clicked.connect(self._on_browse_local)
        local_row.addWidget(self._local_path_input)
        local_row.addWidget(self._btn_browse)
        src_layout.addLayout(local_row)

        layout.addWidget(source_group)

        # Target Installation Path
        target_row = QHBoxLayout()
        target_lbl = QLabel("Storage Target:")
        target_lbl.setStyleSheet("font-size: 11px; color: #64748B; font-weight: 600;")
        self._target_path_lbl = QLabel(self._installer.target_dir)
        self._target_path_lbl.setStyleSheet("font-size: 11px; color: #1E293B; font-family: monospace;")
        target_row.addWidget(target_lbl)
        target_row.addWidget(self._target_path_lbl)
        target_row.addStretch()
        layout.addLayout(target_row)

        # Progress & Status Bar
        self._status_label = QLabel("Status: Ready to setup.")
        self._status_label.setStyleSheet("font-size: 11px; font-weight: 600; color: #334155;")
        layout.addWidget(self._status_label)

        self._progress_bar = QProgressBar()
        self._progress_bar.setRange(0, 100)
        self._progress_bar.setValue(0)
        self._progress_bar.setFixedHeight(16)
        self._progress_bar.setStyleSheet("""
            QProgressBar {
                border: 1px solid #CBD5E1; border-radius: 4px; text-align: center; font-size: 10px;
                background-color: #F8FAFC;
            }
            QProgressBar::chunk {
                background-color: #2563EB; border-radius: 3px;
            }
        """)
        layout.addWidget(self._progress_bar)

        # Verification Log
        self._log_view = QPlainTextEdit()
        self._log_view.setReadOnly(True)
        self._log_view.setMaximumHeight(90)
        self._log_view.setStyleSheet("font-size: 10px; font-family: monospace; background-color: #F8FAFC; border: 1px solid #E2E8F0; border-radius: 4px;")
        layout.addWidget(self._log_view)

        # Button Row
        btn_row = QHBoxLayout()
        btn_row.setSpacing(10)

        self._btn_verify = QPushButton("Verify Existing Files")
        self._btn_verify.setStyleSheet("font-size: 11px; padding: 6px 12px; background-color: #F1F5F9; border: 1px solid #CBD5E1; border-radius: 4px;")
        self._btn_verify.clicked.connect(self._on_verify_click)
        btn_row.addWidget(self._btn_verify)

        btn_row.addStretch()

        self._btn_cancel = QPushButton("Cancel")
        self._btn_cancel.setEnabled(False)
        self._btn_cancel.setStyleSheet("font-size: 11px; padding: 6px 14px; background-color: #F1F5F9; border: 1px solid #CBD5E1; border-radius: 4px;")
        self._btn_cancel.clicked.connect(self._on_cancel_click)
        btn_row.addWidget(self._btn_cancel)

        self._btn_install = QPushButton("Start Installation")
        self._btn_install.setStyleSheet("""
            QPushButton {
                font-size: 11px; font-weight: bold; color: #FFFFFF;
                background-color: #2563EB; border: none; border-radius: 4px; padding: 6px 16px;
            }
            QPushButton:hover { background-color: #1D4ED8; }
            QPushButton:disabled { background-color: #94A3B8; }
        """)
        self._btn_install.clicked.connect(self._on_install_click)
        btn_row.addWidget(self._btn_install)

        self._btn_close = QPushButton("Close")
        self._btn_close.setStyleSheet("font-size: 11px; padding: 6px 14px; background-color: #F1F5F9; border: 1px solid #CBD5E1; border-radius: 4px;")
        self._btn_close.clicked.connect(self.accept)
        btn_row.addWidget(self._btn_close)

        layout.addLayout(btn_row)

    def _refresh_status(self):
        st = self._installer.state
        if st == IndicOCRState.READY:
            self._status_label.setText("Status: ● INSTALLED & VERIFIED (Ready for offline OCR)")
            self._status_label.setStyleSheet("font-size: 11px; font-weight: 700; color: #16A34A;")
            self._progress_bar.setValue(100)
            self._btn_install.setText("Reinstall / Reverify")
        elif st == IndicOCRState.NOT_INSTALLED:
            self._status_label.setText("Status: ○ NOT INSTALLED (~1.83 GB weights required)")
            self._status_label.setStyleSheet("font-size: 11px; font-weight: 600; color: #DC2626;")
            self._progress_bar.setValue(0)
            self._btn_install.setText("Start Installation")
        elif st == IndicOCRState.CORRUPTED:
            self._status_label.setText(f"Status: ⚠ CORRUPTED ({self._installer.error_message})")
            self._status_label.setStyleSheet("font-size: 11px; font-weight: 700; color: #D97706;")
            self._btn_install.setText("Repair / Reinstall")

    def _on_browse_local(self):
        folder = QFileDialog.getExistingDirectory(self, "Select IndicOCR Weights Directory")
        if folder:
            self._local_path_input.setText(folder)
            self._radio_local.setChecked(True)

    def _on_verify_click(self):
        self._log_view.appendPlainText("Running file integrity check...")
        self._installer = IndicOCRInstaller(target_dir=self._installer.target_dir)
        st = self._installer.state
        if st == IndicOCRState.READY:
            self._log_view.appendPlainText("✓ Verification passed: All required configuration and weight safetensors present.")
            QMessageBox.information(self, "Verification Passed", "IndicOCR model files are fully intact and ready.")
        else:
            self._log_view.appendPlainText(f"✗ Verification notice: {self._installer.error_message or st.value}")
            QMessageBox.warning(self, "Verification Incomplete", f"IndicOCR status: {st.value}\n\n{self._installer.error_message}")
        self._refresh_status()

    def _on_install_click(self):
        mode = "download" if self._radio_download.isChecked() else "local"
        token_or_path = self._token_input.text().strip() if mode == "download" else self._local_path_input.text().strip()

        if mode == "local" and (not token_or_path or not os.path.exists(token_or_path)):
            QMessageBox.warning(self, "Invalid Path", "Please select an existing local weights directory.")
            return

        self._btn_install.setEnabled(False)
        self._btn_verify.setEnabled(False)
        self._btn_cancel.setEnabled(True)
        self._progress_bar.setValue(5)
        self._log_view.clear()
        self._log_view.appendPlainText(f"Initiating IndicOCR setup ({mode} mode)...")

        self._worker = IndicOCRInstallWorker(mode, token_or_path, target_dir=self._installer.target_dir)
        self._worker.progress_signal.connect(self._on_worker_progress)
        self._worker.finished_signal.connect(self._on_worker_finished)
        self._worker.start()

    def _on_worker_progress(self, msg: str, pct: int):
        self._status_label.setText(f"Status: {msg}")
        self._status_label.setStyleSheet("font-size: 11px; font-weight: 600; color: #2563EB;")
        self._progress_bar.setValue(pct)
        self._log_view.appendPlainText(msg)

    def _on_worker_finished(self, success: bool, msg: str):
        self._btn_install.setEnabled(True)
        self._btn_verify.setEnabled(True)
        self._btn_cancel.setEnabled(False)

        if success:
            self._status_label.setText("Status: ● Setup & Verification Successful!")
            self._status_label.setStyleSheet("font-size: 11px; font-weight: 700; color: #16A34A;")
            self._progress_bar.setValue(100)
            self._log_view.appendPlainText("✓ Setup complete. Model is now ready for offline OCR.")
            QMessageBox.information(
                self, "IndicOCR Activated",
                "IndicOCR has been successfully verified and activated.\n\n"
                "The engine is now ready for offline inference across English and all 22 scheduled Indian languages."
            )
            self.model_installed_signal.emit()
        else:
            self._status_label.setText("Status: ✗ Setup Failed")
            self._status_label.setStyleSheet("font-size: 11px; font-weight: 700; color: #DC2626;")
            self._log_view.appendPlainText(f"✗ Setup failed: {msg}")
            QMessageBox.critical(
                self, "Setup Notice",
                f"IndicOCR setup could not complete:\n\n{msg}\n\n"
                "Note: bodhan-ai/indic-ocr is a gated model on Hugging Face. Please ensure you have accepted the terms on https://huggingface.co/bodhan-ai/indic-ocr and provided a valid user access token, or select a local copy."
            )

        self._refresh_status()

    def _on_cancel_click(self):
        if self._worker and self._worker.isRunning():
            self._worker.cancel()
            self._log_view.appendPlainText("Cancellation requested...")
            self._btn_cancel.setEnabled(False)

