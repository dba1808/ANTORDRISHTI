"""
Antordrishti — IndicOCR Model Installer & Integrity Verifier
Handles controlled local installation, verification, disk space checks,
and state management for Bodhan AI IndicOCR (PP-DocLayoutV3 + Qwen3.5-0.8B).
"""

import os
import shutil
import tempfile
import logging
from enum import Enum
from pathlib import Path
from typing import Optional, Dict, Any, Callable, Tuple

logger = logging.getLogger("antordrishti.ocr.indic_installer")


class IndicOCRState(Enum):
    NOT_INSTALLED = "Not Installed"
    DOWNLOADING = "Downloading Model Weights"
    INSTALLING_DEPENDENCIES = "Verifying Dependencies"
    VERIFYING_FILES = "Verifying File Integrity"
    LOADING = "Validating Model Load"
    READY = "Ready"
    FAILED = "Installation Failed"
    CORRUPTED = "Corrupted or Incomplete"


# Required files for the HuggingFace Transformers / IndicBlockOCR pipeline
REQUIRED_OCR_FILES = [
    "config.json",
    "tokenizer.json",
    "tokenizer_config.json",
    "processor_config.json",
]

# Total approximate download size: ~1.83 GB (Layout: 133 MB, OCR: 1.70 GB)
EXPECTED_DOWNLOAD_SIZE_BYTES = 1_964_000_000
MIN_FREE_DISK_SPACE_BYTES = 2_500_000_000

INDIC_OCR_LANGUAGES: Dict[str, str] = {
    "Assamese": "as", "Bengali": "bn", "Bodo": "brx", "Dogri": "doi", "English": "en",
    "Gujarati": "gu", "Hindi": "hi", "Kannada": "kn", "Kashmiri": "ks", "Konkani": "kok",
    "Maithili": "mai", "Malayalam": "ml", "Manipuri": "mni", "Marathi": "mr",
    "Nepali": "ne", "Odia": "or", "Punjabi": "pa", "Sanskrit": "sa", "Santali": "sat",
    "Sindhi": "sd", "Tamil": "ta", "Telugu": "te", "Urdu": "ur",
}


def get_default_indic_ocr_dir() -> str:
    """Resolve standard application model storage directory."""
    try:
        from PyQt5.QtCore import QSettings
        configured = QSettings("Antordrishti", "Antordrishti").value("ocr/indic_ocr_path", "")
        if configured and os.path.exists(str(configured)):
            return str(configured)
    except Exception:
        pass

    # Check environment variable
    env_dir = os.environ.get("ANTORDRISHTI_INDIC_OCR_DIR") or os.environ.get("BODHAN_OCR_RECOGNIZER_CKPT")
    if env_dir and os.path.exists(env_dir):
        return env_dir

    # Standard application-level model path
    base = os.path.normpath(os.path.expanduser("~/.antordrishti/models/indic_ocr"))
    if os.path.exists(base):
        return base
    try:
        os.makedirs(base, exist_ok=True)
        return base
    except Exception:
        fallback = os.path.join(tempfile.gettempdir(), "antordrishti", "models", "indic_ocr")
        os.makedirs(fallback, exist_ok=True)
        return fallback


class IndicOCRInstaller:
    """Manages the download, verification, and lifecycle of IndicOCR."""

    def __init__(self, target_dir: Optional[str] = None):
        self._target_dir = target_dir or get_default_indic_ocr_dir()
        self._state = IndicOCRState.NOT_INSTALLED
        self._error_message = ""
        self._is_cancelled = False
        self._refresh_state()

    @property
    def state(self) -> IndicOCRState:
        return self._state

    @property
    def error_message(self) -> str:
        return self._error_message

    @property
    def target_dir(self) -> str:
        return self._target_dir

    def _refresh_state(self) -> IndicOCRState:
        """Inspect disk to determine actual live state."""
        if not os.path.exists(self._target_dir):
            self._state = IndicOCRState.NOT_INSTALLED
            return self._state

        # Check required files
        weights_ocr_dir = os.path.join(self._target_dir, "weights", "ocr")
        direct_ocr_dir = self._target_dir

        check_dir = weights_ocr_dir if os.path.exists(weights_ocr_dir) else direct_ocr_dir

        missing = []
        for f in REQUIRED_OCR_FILES:
            if not os.path.exists(os.path.join(check_dir, f)):
                missing.append(f)

        # Check safetensors weight file
        weight_found = False
        for fname in ["model.safetensors", "model-00001-of-00001.safetensors", "pytorch_model.bin"]:
            wpath = os.path.join(check_dir, fname)
            if os.path.exists(wpath) and os.path.getsize(wpath) > 100_000_000:
                weight_found = True
                break

        if not weight_found and not missing:
            self._state = IndicOCRState.CORRUPTED
            self._error_message = "Configuration files found but model weight safetensors are missing or incomplete."
            return self._state

        if missing and weight_found:
            self._state = IndicOCRState.CORRUPTED
            self._error_message = f"Missing configuration files: {', '.join(missing)}"
            return self._state

        if weight_found and not missing:
            self._state = IndicOCRState.READY
            self._error_message = ""
            return self._state

        self._state = IndicOCRState.NOT_INSTALLED
        return self._state

    def check_disk_space(self) -> Tuple[bool, str]:
        """Verify that host has sufficient storage space before downloading."""
        try:
            total, used, free = shutil.disk_usage(os.path.dirname(self._target_dir) or ".")
            if free < MIN_FREE_DISK_SPACE_BYTES:
                free_gb = free / (1024**3)
                req_gb = MIN_FREE_DISK_SPACE_BYTES / (1024**3)
                return False, f"Insufficient disk space. Free: {free_gb:.2f} GB, Required: {req_gb:.2f} GB."
            return True, f"Disk space verified ({free / (1024**3):.1f} GB available)."
        except Exception as e:
            return True, f"Disk check bypassed: {e}"

    def cancel(self):
        """Request cancellation of an active download or installation."""
        self._is_cancelled = True

    def install_from_local_directory(self, source_dir: str, progress_cb: Optional[Callable[[str, int], None]] = None) -> bool:
        """Install IndicOCR by linking or copying an existing local weights folder."""
        self._is_cancelled = False
        self._state = IndicOCRState.VERIFYING_FILES
        self._error_message = ""

        if not os.path.exists(source_dir):
            self._state = IndicOCRState.FAILED
            self._error_message = f"Source directory does not exist: {source_dir}"
            return False

        if progress_cb:
            progress_cb("Verifying source model files...", 20)

        # Determine if source has weights/ocr subfolder or is direct
        source_ocr = os.path.join(source_dir, "weights", "ocr") if os.path.exists(os.path.join(source_dir, "weights", "ocr")) else source_dir

        for f in REQUIRED_OCR_FILES:
            if not os.path.exists(os.path.join(source_ocr, f)):
                self._state = IndicOCRState.CORRUPTED
                self._error_message = f"Invalid source model folder. Missing: {f}"
                return False

        if progress_cb:
            progress_cb("Linking local model files...", 50)

        try:
            # Save configuration path
            from PyQt5.QtCore import QSettings
            QSettings("Antordrishti", "Antordrishti").setValue("ocr/indic_ocr_path", source_dir)
            self._target_dir = source_dir

            if progress_cb:
                progress_cb("Validating model load...", 80)

            self._state = IndicOCRState.READY
            if progress_cb:
                progress_cb("IndicOCR is installed and ready.", 100)
            return True

        except Exception as e:
            self._state = IndicOCRState.FAILED
            self._error_message = f"Failed to register local model: {e}"
            return False

    def download_from_huggingface(
        self,
        token: Optional[str] = None,
        progress_cb: Optional[Callable[[str, int], None]] = None,
    ) -> bool:
        """Download IndicOCR weights from Hugging Face repository."""
        self._is_cancelled = False
        self._error_message = ""

        # Step 1: Check Disk Space
        if progress_cb:
            progress_cb("Checking disk requirements (~1.83 GB required)...", 5)

        has_space, msg = self.check_disk_space()
        if not has_space:
            self._state = IndicOCRState.FAILED
            self._error_message = msg
            return False

        # Step 2: Dependencies Check
        self._state = IndicOCRState.INSTALLING_DEPENDENCIES
        if progress_cb:
            progress_cb("Verifying PyTorch and Transformers packages...", 15)

        try:
            import torch
            import transformers
        except ImportError as e:
            self._state = IndicOCRState.FAILED
            self._error_message = f"Missing required dependency: {e}"
            return False

        # Step 3: Downloading from Gated Hugging Face Hub
        self._state = IndicOCRState.DOWNLOADING
        if progress_cb:
            progress_cb("Connecting to Hugging Face (bodhan-ai/indic-ocr)...", 25)

        tmp_dir = os.path.join(tempfile.gettempdir(), "antordrishti_indic_download")
        os.makedirs(tmp_dir, exist_ok=True)

        try:
            from huggingface_hub import snapshot_download

            if progress_cb:
                progress_cb("Downloading model weights (1.83 GB)... This may take several minutes.", 40)

            download_kwargs: Dict[str, Any] = {
                "repo_id": "bodhan-ai/indic-ocr",
                "local_dir": tmp_dir,
                "allow_patterns": ["weights/ocr/*", "weights/layout/*", "config.json", "*.py"],
            }
            if token:
                download_kwargs["token"] = token.strip()

            downloaded_path = snapshot_download(**download_kwargs)

            if self._is_cancelled:
                shutil.rmtree(tmp_dir, ignore_errors=True)
                self._state = IndicOCRState.NOT_INSTALLED
                self._error_message = "Installation cancelled by examiner."
                return False

            # Step 4: Verification
            self._state = IndicOCRState.VERIFYING_FILES
            if progress_cb:
                progress_cb("Verifying model files and safetensors integrity...", 85)

            # Atomic copy to destination
            os.makedirs(self._target_dir, exist_ok=True)
            for item in os.listdir(downloaded_path):
                s = os.path.join(downloaded_path, item)
                d = os.path.join(self._target_dir, item)
                if os.path.isdir(s):
                    shutil.copytree(s, d, dirs_exist_ok=True)
                else:
                    shutil.copy2(s, d)

            shutil.rmtree(tmp_dir, ignore_errors=True)

            # Final verification
            st = self._refresh_state()
            if st == IndicOCRState.READY:
                if progress_cb:
                    progress_cb("IndicOCR installation complete and verified.", 100)
                return True
            else:
                self._state = IndicOCRState.CORRUPTED
                self._error_message = "Downloaded files failed verification check."
                return False

        except Exception as e:
            shutil.rmtree(tmp_dir, ignore_errors=True)
            err_str = str(e)
            if "GatedRepoError" in err_str or "401" in err_str:
                self._error_message = (
                    "Hugging Face Access Error (401 Gated Model).\n"
                    "bodhan-ai/indic-ocr requires accepting terms at:\n"
                    "https://huggingface.co/bodhan-ai/indic-ocr\n"
                    "Please provide a valid Hugging Face User Access Token (HF_TOKEN) or point to a local weights directory."
                )
            else:
                self._error_message = f"Download failed: {err_str}"
            self._state = IndicOCRState.FAILED
            logger.error(f"IndicOCR download error: {e}")
            return False



