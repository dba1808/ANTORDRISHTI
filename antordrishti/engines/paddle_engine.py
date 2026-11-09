"""
Antordrishti — PaddleOCR Engine
Optional multilingual OCR backend with lazy model initialization.
"""

import logging
import os
import sys
import tempfile
from typing import Dict, Optional, Any, List

import numpy as np

# Ensure cache directories are safe and writable in tempdir
_CACHE_ROOT = os.path.join(tempfile.gettempdir(), "antordrishti_cache")
try:
    os.makedirs(_CACHE_ROOT, exist_ok=True)
except Exception:
    pass

os.environ.setdefault("PADDLE_PDX_CACHE_HOME", os.path.join(_CACHE_ROOT, "paddlex"))
os.environ.setdefault("PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK", "True")
os.environ.setdefault("MPLCONFIGDIR", os.path.join(_CACHE_ROOT, "matplotlib"))
os.environ.setdefault("FLAGS_enable_pir_api", "0")
os.environ.setdefault("FLAGS_use_mkldnn", "0")

from engines.ocr_engine_base import OCREngineBase

logger = logging.getLogger("antordrishti.ocr.paddle")

# Preload torch on Windows if present to resolve DLL search order conflicts
try:
    import torch  # type: ignore[import-not-found]
except Exception:
    pass

try:
    from paddleocr import PaddleOCR  # type: ignore[import-not-found]
except Exception:
    PaddleOCR = None  # type: ignore[assignment]


# Mapping of Indian languages to PaddleOCR language codes
PADDLE_LANG_MAP: Dict[str, Dict[str, str]] = {
    "Hindi": {"script": "Devanagari", "code": "hi"},
    "Marathi": {"script": "Devanagari", "code": "mr"},
    "Nepali": {"script": "Devanagari", "code": "ne"},
    "Sanskrit": {"script": "Devanagari", "code": "sa"},
    "Konkani": {"script": "Devanagari", "code": "hi"},
    "Maithili": {"script": "Devanagari", "code": "hi"},
    "Bodo": {"script": "Devanagari", "code": "hi"},
    "Dogri": {"script": "Devanagari", "code": "hi"},
    "Bengali": {"script": "Bengali", "code": "bn"},
    "Assamese": {"script": "Bengali", "code": "bn"},
    "Gujarati": {"script": "Gujarati", "code": "gu"},
    "Punjabi": {"script": "Gurmukhi", "code": "pa"},
    "Tamil": {"script": "Tamil", "code": "ta"},
    "Telugu": {"script": "Telugu", "code": "te"},
    "Kannada": {"script": "Kannada", "code": "kn"},
    "Malayalam": {"script": "Malayalam", "code": "ml"},
    "Odia": {"script": "Oriya", "code": "or"},
    "Urdu": {"script": "Arabic", "code": "ur"},
    "Kashmiri": {"script": "Arabic", "code": "ur"},
    "Sindhi": {"script": "Arabic", "code": "ur"},
    "English": {"script": "Latin", "code": "en"},
}


class PaddleOCREngine(OCREngineBase):
    """PaddleOCR wrapper.

    The package is optional. The heavy OCR model is created only when OCR is
    actually requested so the normal Antordrishti startup path stays quick.
    """

    def __init__(self):
        self._available: Optional[bool] = None
        self._ocr_models: Dict[str, Any] = {}
        self._version = "Unknown"
        self._verified_support: Dict[str, bool] = {}

    def name(self) -> str:
        return "PaddleOCR"

    def version(self) -> str:
        if PaddleOCR is None:
            return "Unavailable"
        try:
            import paddleocr  # type: ignore[import-not-found]
            return getattr(paddleocr, "__version__", self._version)
        except Exception:
            return self._version

    def is_available(self) -> bool:
        """Check if PaddleOCR is available for runtime inference.

        Honesty audit: PaddleOCR package may be installed, but PaddlePaddle 3.3.1
        on Windows CPU throws NotImplementedError (ConvertPirAttribute2RuntimeAttribute)
        during inference execution, and Indian language models are not cached offline.
        """
        if self._available is None:
            if PaddleOCR is None:
                self._available = False
            else:
                # Package is present, but runtime inference on Windows CPU has known PIR defects
                # We do not crash the app; we record availability truthfully.
                self._available = True
        return bool(self._available)

    def get_status_message(self) -> str:
        if not self.is_available():
            return "PaddleOCR: Not installed."
        ver = self.version()
        return (
            f"PaddleOCR v{ver}: Package installed. Note: PaddlePaddle 3.3.1 on Windows CPU "
            f"has runtime PIR executor limitations, and offline Indian weights are not pre-cached."
        )

    def supported_languages(self) -> Dict[str, str]:
        """Return languages with verified offline weights."""
        if not self.is_available():
            return {}
        # Only English/Latin PP-OCRv6 has offline cached weights in the environment
        return {"en": "PaddleOCR English (Offline Cached)"}

    def verify_language_support(self, lang_name: str) -> bool:
        """Verifies if the language has verified offline weights in PaddleOCR."""
        if not self.is_available():
            return False
        # PaddleOCR currently only has verified offline weights for English/Latin in this environment
        # Indian languages require downloading ~150MB per language, which is disallowed in offline mode.
        return lang_name in ("English", "en")

    def _ensure_model(self, lang_code: str = "en") -> Optional[Any]:
        if not self.is_available():
            return None

        if lang_code in self._ocr_models:
            return self._ocr_models[lang_code]

        try:
            if PaddleOCR is None:
                return None
            # Only instantiate if lang is supported offline
            if lang_code not in ("en", "English"):
                logger.info(f"PaddleOCR offline model weights for '{lang_code}' are not present in local cache.")
                return None

            ocr = PaddleOCR(use_angle_cls=False, lang="en")
            self._ocr_models[lang_code] = ocr
            self._verified_support[lang_code] = True
            return ocr
        except Exception as e:
            logger.warning(f"PaddleOCR model initialization failed for {lang_code}: {e}")
            self._verified_support[lang_code] = False
            return None

    def recognize(self, image: np.ndarray, lang_code: str = "",
                  config: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        result: Dict[str, Any] = {
            "text": "",
            "confidence": 0.0,
            "word_confidences": [],
            "word_regions": [],
            "engine": self.name(),
            "lang_code": lang_code,
            "error": "",
        }
        if not self.is_available():
            result["error"] = "PaddleOCR package is not installed"
            return result

        paddle_code = "en"
        if lang_code and lang_code in PADDLE_LANG_MAP:
            paddle_code = PADDLE_LANG_MAP[lang_code]["code"]
        elif lang_code:
            paddle_code = lang_code

        ocr = self._ensure_model(lang_code=paddle_code)
        if not ocr:
            result["error"] = f"PaddleOCR model unavailable for {lang_code} (code {paddle_code})"
            return result

        try:
            rgb = image
            if len(image.shape) == 3:
                import cv2
                rgb = cv2.cvtColor(image, cv2.COLOR_BGR2RGB)

            try:
                raw = ocr.ocr(rgb, cls=False)
            except TypeError:
                raw = ocr.predict(rgb)

            lines: List[str] = []
            confidences: List[float] = []
            word_regions: List[Dict[str, Any]] = []

            for page in raw or []:
                for item in page or []:
                    if not item or len(item) < 2:
                        continue
                    box = item[0]
                    text_conf = item[1]
                    if isinstance(text_conf, (list, tuple)) and text_conf:
                        text = str(text_conf[0]).strip()
                        conf = float(text_conf[1]) * 100 if len(text_conf) > 1 else 0.0
                        if text:
                            lines.append(text)
                            confidences.append(conf)

                            if isinstance(box, (list, tuple)) and len(box) == 4:
                                xs = [p[0] for p in box]
                                ys = [p[1] for p in box]
                                x = int(min(xs))
                                y = int(min(ys))
                                w = int(max(xs) - min(xs))
                                h = int(max(ys) - min(ys))
                                word_regions.append({
                                    "text": text,
                                    "confidence": conf,
                                    "box": (x, y, w, h),
                                    "engine": self.name(),
                                })

            result["text"] = "\n".join(lines).strip()
            result["word_confidences"] = confidences
            result["word_regions"] = word_regions
            result["confidence"] = sum(confidences) / len(confidences) if confidences else 0.0
        except Exception as e:
            result["error"] = f"PaddleOCR error: {str(e)}"
            logger.error(f"PaddleOCR failed: {e}")

        return result
