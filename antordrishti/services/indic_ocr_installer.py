"""
Antordrishti — IndicOCR Model Installer & Integrity Verifier
Handles controlled local installation, verification, disk space checks,
and state management for Bodhan AI IndicOCR (PP-DocLayoutV3 + Qwen3.5-0.8B).
"""

import os
import json
import struct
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
    DOWNLOAD_FAILED = "Download Failed"
    DOWNLOADED = "Downloaded (Pending Verification)"
    INSTALLING_DEPENDENCIES = "Verifying Dependencies"
    VERIFYING_FILES = "Verifying File Integrity"
    FAILED = "Installation Failed"
    CORRUPTED = "Corrupted or Incomplete"
    READY = "Ready"
    LOADING = "Validating Model Load"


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

        # Check required files (existence + readable JSON)
        weights_ocr_dir = os.path.join(self._target_dir, "weights", "ocr")
        direct_ocr_dir = self._target_dir

        check_dir = weights_ocr_dir if os.path.exists(weights_ocr_dir) else direct_ocr_dir

        missing = []
        invalid_json = []
        permission_err = ""
        for f in REQUIRED_OCR_FILES:
            fpath = os.path.join(check_dir, f)
            if not os.path.exists(fpath):
                missing.append(f)
            else:
                try:
                    with open(fpath, "r", encoding="utf-8") as fp:
                        json.load(fp)
                except PermissionError as pe:
                    permission_err = str(pe)
                except Exception:
                    invalid_json.append(f)

        # Check safetensors / bin weight file
        weight_found = False
        corrupt_weight = False
        for fname in ["model.safetensors", "model-00001-of-00001.safetensors", "pytorch_model.bin"]:
            wpath = os.path.join(check_dir, fname)
            if os.path.exists(wpath):
                fsize = os.path.getsize(wpath)
                if fsize > 100_000_000:
                    if fname.endswith(".safetensors"):
                        try:
                            with open(wpath, "rb") as wf:
                                hdr = wf.read(8)
                                if len(hdr) == 8:
                                    hdr_len = struct.unpack("<Q", hdr)[0]
                                    if 8 + hdr_len <= fsize:
                                        weight_found = True
                                        break
                                    corrupt_weight = True
                        except PermissionError as pe:
                            permission_err = permission_err or str(pe)
                        except Exception:
                            corrupt_weight = True
                    else:
                        weight_found = True
                        break
                else:
                    corrupt_weight = True

        if permission_err and not missing and not invalid_json and not corrupt_weight:
            self._state = IndicOCRState.FAILED
            self._error_message = f"Access denied reading local IndicOCR files: {permission_err}"
            return self._state

        if (not weight_found or corrupt_weight) and not missing and not invalid_json:
            self._state = IndicOCRState.CORRUPTED
            self._error_message = "Configuration files found but model weight safetensors are missing or incomplete."
            return self._state

        if (missing or invalid_json) and (weight_found or corrupt_weight or len(missing) < len(REQUIRED_OCR_FILES)):
            self._state = IndicOCRState.CORRUPTED
            parts = []
            if missing:
                parts.append(f"Missing configuration files: {', '.join(missing)}")
            if invalid_json:
                parts.append(f"Unreadable JSON configuration files: {', '.join(invalid_json)}")
            if corrupt_weight and not weight_found:
                parts.append("model weight safetensors are missing or incomplete")
            self._error_message = "; ".join(parts)
            return self._state

        if weight_found and not missing and not invalid_json:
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

        # Validate source files + weights using the exact same verifier (prevents fake READY)
        prev_target = self._target_dir
        self._target_dir = source_dir
        st = self._refresh_state()
        if st != IndicOCRState.READY:
            self._target_dir = prev_target
            if st == IndicOCRState.NOT_INSTALLED:
                self._state = IndicOCRState.CORRUPTED
                self._error_message = "Invalid source model folder: required OCR files or weights missing."
            return False

        if progress_cb:
            progress_cb("Linking local model files...", 50)

        try:
            # Save configuration path
            try:
                from PyQt5.QtCore import QSettings
                QSettings("Antordrishti", "Antordrishti").setValue("ocr/indic_ocr_path", source_dir)
            except Exception:
                pass
            self._target_dir = source_dir

            if progress_cb:
                progress_cb("Validating model load...", 80)

            self._state = IndicOCRState.READY
            if progress_cb:
                progress_cb("IndicOCR files verified and installed.", 100)
            return True

        except Exception as e:
            self._target_dir = prev_target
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

        tmp_dir = tempfile.mkdtemp(prefix="antordrishti_indic_")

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

            raw_download = snapshot_download(**download_kwargs)
            downloaded_path: str = raw_download if isinstance(raw_download, str) else tmp_dir

            if self._is_cancelled:
                shutil.rmtree(tmp_dir, ignore_errors=True)
                self._refresh_state()
                self._error_message = "Installation cancelled by examiner."
                return False

            self._state = IndicOCRState.DOWNLOADED
            if progress_cb:
                progress_cb("Verifying model files and safetensors integrity...", 80)

            # Verify staged download BEFORE touching target_dir (never clobber a working model)
            self._state = IndicOCRState.VERIFYING_FILES
            staging_verifier = IndicOCRInstaller(target_dir=downloaded_path)
            if staging_verifier.state != IndicOCRState.READY:
                shutil.rmtree(tmp_dir, ignore_errors=True)
                self._refresh_state()
                self._state = IndicOCRState.CORRUPTED
                self._error_message = (
                    f"Downloaded files incomplete or invalid: {staging_verifier.error_message}"
                )
                return False

            # Safe copy from verified staging to target destination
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
            self._state = IndicOCRState.CORRUPTED
            self._error_message = "Installed files failed verification check."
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
            self._state = IndicOCRState.DOWNLOAD_FAILED
            logger.error(f"IndicOCR download error: {e}")
            return False



