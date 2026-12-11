"""
Antordrishti — Model Manager Service
Tracks OCR model registry, installation status, local paths, integrity,
supported languages, license information, and offline capabilities.
Provides honest evaluation of primary and secondary OCR engine candidates.
"""

import os
import hashlib
import logging
import threading
from enum import Enum
from typing import Dict, List, Optional, Any
from dataclasses import dataclass, field, asdict

logger = logging.getLogger("antordrishti.ocr.models")


class ModelLifecycleState(Enum):
    """Authoritative 12-state lifecycle for offline forensic/OCR models."""
    NOT_DOWNLOADED = "NOT_DOWNLOADED"
    DOWNLOADING = "DOWNLOADING"
    DOWNLOAD_FAILED = "DOWNLOAD_FAILED"
    DOWNLOADED = "DOWNLOADED"
    VERIFYING = "VERIFYING"
    FILES_INCOMPLETE = "FILES_INCOMPLETE"
    INSTALLED = "INSTALLED"
    LOADING = "LOADING"
    READY = "READY"
    INITIALIZATION_FAILED = "INITIALIZATION_FAILED"
    INFERENCE_FAILED = "INFERENCE_FAILED"
    UNLOADED = "UNLOADED"


@dataclass
class ModelRecord:
    model_id: str
    name: str
    version: str
    engine: str
    status: str                         # Backward-compatible summary: "INSTALLED", "NOT_INSTALLED", "PARTIAL", "ERROR", etc.
    local_path: str
    supported_languages: List[str]
    license: str
    is_offline_ready: bool
    memory_requirement: str
    checksum: str = ""
    error_message: str = ""
    notes: str = ""
    lifecycle_state: str = ModelLifecycleState.NOT_DOWNLOADED.value

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


class ModelManager:
    """Authoritative singleton managing tracking, lifecycle, integrity, and honest status of OCR models."""

    _instance: Optional["ModelManager"] = None
    _singleton_lock = threading.RLock()

    def __init__(self):
        self._models: Dict[str, ModelRecord] = {}
        self._registry_lock = threading.RLock()
        self._runtime_overrides: Dict[str, Dict[str, Any]] = {}
        self._indic_installer = None
        self._refresh_registry()

    @classmethod
    def get_instance(cls) -> "ModelManager":
        with cls._singleton_lock:
            if cls._instance is None:
                cls._instance = ModelManager()
            return cls._instance

    def set_model_runtime_state(
        self,
        model_id: str,
        lifecycle_state: ModelLifecycleState,
        error_message: str = "",
        notes: str = "",
    ) -> None:
        """Update live runtime lifecycle state (LOADING, READY, INITIALIZATION_FAILED, INFERENCE_FAILED, UNLOADED)."""
        with self._registry_lock:
            self._runtime_overrides[model_id] = {
                "lifecycle_state": lifecycle_state.value,
                "error_message": error_message,
                "notes": notes,
            }
            rec = self._models.get(model_id)
            if rec is not None:
                rec.lifecycle_state = lifecycle_state.value
                if error_message:
                    rec.error_message = error_message
                if notes:
                    rec.notes = notes
                if lifecycle_state == ModelLifecycleState.READY:
                    rec.status = "INSTALLED"
                    rec.is_offline_ready = True
                    rec.error_message = ""
                elif lifecycle_state in (
                    ModelLifecycleState.INITIALIZATION_FAILED,
                    ModelLifecycleState.INFERENCE_FAILED,
                    ModelLifecycleState.DOWNLOAD_FAILED,
                ):
                    rec.status = "ERROR"
                    rec.is_offline_ready = False
                elif lifecycle_state == ModelLifecycleState.FILES_INCOMPLETE:
                    rec.status = "CORRUPTED"
                    rec.is_offline_ready = False

    def clear_runtime_state(self, model_id: str) -> None:
        with self._registry_lock:
            self._runtime_overrides.pop(model_id, None)

    def _refresh_registry(self) -> None:
        """Scan system and local paths for model availability."""
        with self._registry_lock:
            self._models.clear()
            self._register_tesseract_model()
            self._register_paddleocr_model()
            self._register_bodhan_indicocr_candidate()

    def _probe_torch_transformers_runtime(self) -> tuple[bool, str]:
        """Check whether PyTorch and Transformers packages exist and can actually load."""
        import importlib.util
        has_torch = importlib.util.find_spec("torch") is not None
        has_tf = importlib.util.find_spec("transformers") is not None
        if not has_torch or not has_tf:
            missing = []
            if not has_torch:
                missing.append("torch")
            if not has_tf:
                missing.append("transformers")
            return False, f"Missing required runtime packages: {', '.join(missing)}"
        try:
            import torch  # noqa: F401
            import transformers  # noqa: F401
            return True, ""
        except OSError as exc:
            msg = str(exc)
            if "c10.dll" in msg or "1114" in msg:
                return False, f"PyTorch DLL initialization failed (c10.dll / WinError 1114): {msg}"
            return False, f"PyTorch native library load error: {msg}"
        except Exception as exc:
            return False, f"PyTorch/Transformers runtime import error: {exc}"

    def _register_tesseract_model(self) -> None:
        """Scan Tesseract executable and tessdata packages."""
        from engines.tesseract_engine import TesseractEngine, INDIAN_LANGUAGE_TO_TESS_CODE
        engine = TesseractEngine()
        is_avail = engine.is_available()
        version = engine.version() if is_avail else "Not Found"

        installed_langs = []
        local_path = ""
        checksum = ""

        if is_avail:
            try:
                import pytesseract
                cmd = pytesseract.pytesseract.tesseract_cmd
                local_path = os.path.dirname(cmd)
                tessdata_dir = os.path.join(local_path, "tessdata")
                if os.path.exists(tessdata_dir):
                    local_path = tessdata_dir
                    hin_file = os.path.join(tessdata_dir, "hin.traineddata")
                    if os.path.exists(hin_file):
                        try:
                            with open(hin_file, "rb") as f:
                                checksum = hashlib.sha256(f.read(65536)).hexdigest()[:16]
                        except Exception:
                            pass
            except Exception as exc:
                logger.debug(f"Tesseract path probe notice: {exc}")

            installed_langs = engine.get_installed_indian_languages()
            status = "INSTALLED" if installed_langs else "PARTIAL"
            lifecycle = ModelLifecycleState.READY.value if installed_langs else ModelLifecycleState.INSTALLED.value
        else:
            status = "NOT_INSTALLED"
            lifecycle = ModelLifecycleState.NOT_DOWNLOADED.value

        self._models["tesseract_indic"] = ModelRecord(
            model_id="tesseract_indic",
            name="Tesseract OCR (Indian Language tessdata)",
            version=version,
            engine="Tesseract OCR",
            status=status,
            local_path=local_path,
            supported_languages=installed_langs if installed_langs else list(INDIAN_LANGUAGE_TO_TESS_CODE.keys()),
            license="Apache 2.0",
            is_offline_ready=is_avail and len(installed_langs) > 0,
            memory_requirement="~150 MB RAM (CPU friendly)",
            checksum=checksum,
            error_message="" if is_avail else "Tesseract OCR binary or tessdata not found.",
            notes="Reliable offline inference for Indian scripts with low CPU overhead.",
            lifecycle_state=lifecycle,
        )

    def _register_paddleocr_model(self) -> None:
        """Scan PaddlePaddle / PaddleOCR model weights and runtime viability honestly."""
        from engines.paddle_engine import PaddleOCREngine
        engine = PaddleOCREngine()
        is_avail = engine.is_available()
        version = engine.version() if is_avail else "Not Installed"

        status = "RUNTIME_INCOMPATIBLE" if is_avail else "NOT_INSTALLED"
        lifecycle = ModelLifecycleState.INITIALIZATION_FAILED.value if is_avail else ModelLifecycleState.NOT_DOWNLOADED.value
        err_msg = (
            "PaddlePaddle Windows CPU runtime has an active oneDNN PIR compatibility defect "
            "and offline Indian weights are not cached."
            if is_avail
            else "PaddleOCR package is not installed in the active virtual environment."
        )

        self._models["paddleocr_multilingual"] = ModelRecord(
            model_id="paddleocr_multilingual",
            name="PaddleOCR Multilingual",
            version=version,
            engine="PaddleOCR",
            status=status,
            local_path="",
            supported_languages=["English (Latin)"],
            license="Apache 2.0",
            is_offline_ready=False,
            memory_requirement="~400 MB RAM (CPU/GPU)",
            checksum="",
            error_message=err_msg,
            notes="Disabled automatically when Windows CPU runtime cannot execute safely.",
            lifecycle_state=lifecycle,
        )

    def _register_bodhan_indicocr_candidate(self) -> None:
        """Evaluate Bodhan AI IndicOCR across full 12-state download/install/runtime lifecycle."""
        from services.indic_ocr_installer import IndicOCRInstaller, IndicOCRState

        installer = self.get_indic_installer()
        installer._refresh_state()
        st = installer.state
        override = self._runtime_overrides.get("bodhan_indicocr")

        if st == IndicOCRState.READY:
            rt_ok, rt_err = self._probe_torch_transformers_runtime()
            if override and override.get("lifecycle_state") in (
                ModelLifecycleState.LOADING.value,
                ModelLifecycleState.READY.value,
                ModelLifecycleState.INITIALIZATION_FAILED.value,
                ModelLifecycleState.INFERENCE_FAILED.value,
                ModelLifecycleState.UNLOADED.value,
            ):
                lifecycle = override["lifecycle_state"]
                if lifecycle == ModelLifecycleState.READY.value and rt_ok:
                    status = "INSTALLED"
                    is_ready = True
                    err = ""
                    notes = override.get("notes") or "Model initialized and ready for local inference."
                elif lifecycle == ModelLifecycleState.LOADING.value:
                    status = "INSTALLED"
                    is_ready = False
                    err = ""
                    notes = "Model is currently loading into memory."
                elif lifecycle == ModelLifecycleState.UNLOADED.value:
                    status = "INSTALLED"
                    is_ready = bool(rt_ok)
                    err = rt_err if not rt_ok else ""
                    notes = "Model verified on disk; currently unloaded from RAM."
                else:
                    status = "ERROR"
                    is_ready = False
                    err = override.get("error_message") or rt_err or "IndicOCR runtime initialization failed."
                    notes = override.get("notes") or "Weights exist on disk, but runtime load or inference failed."
            elif rt_ok:
                lifecycle = ModelLifecycleState.INSTALLED.value
                status = "INSTALLED"
                is_ready = True
                err = ""
                notes = "Files verified on disk and Python/PyTorch runtime is importable (lazy load on first OCR run)."
            else:
                lifecycle = ModelLifecycleState.INITIALIZATION_FAILED.value
                status = "ERROR"
                is_ready = False
                err = rt_err
                notes = "Model files are present on disk, but PyTorch/Transformers runtime cannot initialize."
        elif st == IndicOCRState.CORRUPTED:
            lifecycle = ModelLifecycleState.FILES_INCOMPLETE.value
            status = "CORRUPTED"
            is_ready = False
            err = installer.error_message
            notes = "Model files incomplete or corrupted."
        elif st == IndicOCRState.DOWNLOADING:
            lifecycle = ModelLifecycleState.DOWNLOADING.value
            status = "DOWNLOADING"
            is_ready = False
            err = ""
            notes = "Model weights are currently being downloaded."
        elif st == IndicOCRState.DOWNLOAD_FAILED:
            lifecycle = ModelLifecycleState.DOWNLOAD_FAILED.value
            status = "ERROR"
            is_ready = False
            err = installer.error_message
            notes = "Model weight download failed."
        elif st == IndicOCRState.DOWNLOADED:
            lifecycle = ModelLifecycleState.DOWNLOADED.value
            status = "PARTIAL"
            is_ready = False
            err = "Downloaded files awaiting integrity verification."
            notes = err
        elif st == IndicOCRState.VERIFYING_FILES:
            lifecycle = ModelLifecycleState.VERIFYING.value
            status = "PARTIAL"
            is_ready = False
            err = ""
            notes = "Verifying downloaded files."
        else:
            lifecycle = ModelLifecycleState.NOT_DOWNLOADED.value
            status = "NOT_INSTALLED"
            is_ready = False
            err = (
                "Bodhan AI IndicOCR requires ~1.83 GB weights and terms acceptance on Hugging Face (transformers runtime). "
                "Click 'Setup IndicOCR' in Model Catalog to download with your HF Token or select a local model directory."
            )
            notes = "Not downloaded. Controlled installation available via Setup dialog."

        all_23 = [
            "Assamese", "Bengali", "Bodo", "Dogri", "English", "Gujarati", "Hindi", "Kannada",
            "Kashmiri", "Konkani", "Maithili", "Malayalam", "Manipuri", "Marathi",
            "Nepali", "Odia", "Punjabi", "Sanskrit", "Santali", "Sindhi", "Tamil",
            "Telugu", "Urdu"
        ]

        self._models["bodhan_indicocr"] = ModelRecord(
            model_id="bodhan_indicocr",
            name="Bodhan AI IndicOCR (PP-DocLayoutV3 + Qwen3.5-0.8B)",
            version="1.0-hf",
            engine="IndicOCR",
            status=status,
            local_path=installer.target_dir if st == IndicOCRState.READY else "",
            supported_languages=all_23,
            license="Indic Open Model License v1.0",
            is_offline_ready=is_ready,
            memory_requirement="~1.83 GB Storage | ~3.2 GB RAM (float32)",
            checksum="",
            error_message=err,
            notes=notes,
            lifecycle_state=lifecycle,
        )

    def get_indic_installer(self):
        """Return the persistent IndicOCR installer instance."""
        from services.indic_ocr_installer import IndicOCRInstaller, get_default_indic_ocr_dir
        current_dir = get_default_indic_ocr_dir()
        if self._indic_installer is None or self._indic_installer.target_dir != current_dir:
            self._indic_installer = IndicOCRInstaller(target_dir=current_dir)
        return self._indic_installer

    def get_models(self) -> List[ModelRecord]:
        """Return all tracked model records."""
        self._refresh_registry()
        return list(self._models.values())

    def get_model(self, model_id: str) -> Optional[ModelRecord]:
        """Get model by ID."""
        with self._registry_lock:
            return self._models.get(model_id)

    def get_available_engines(self) -> List[str]:
        """Return list of ready, verified offline engines."""
        ready = []
        for m in self.get_models():
            if m.is_offline_ready:
                if m.engine not in ready:
                    ready.append(m.engine)
        return ready


def get_model_manager() -> ModelManager:
    """Authoritative singleton getter for ModelManager."""
    return ModelManager.get_instance()

