"""
Antordrishti — Tesseract OCR Engine
Concrete OCR engine implementation using pytesseract.
Honestly reports available languages based on installed tessdata models.
"""

import logging
import subprocess
from typing import Dict, List, Optional, Any

import numpy as np

try:
    import pytesseract
except ImportError:
    pytesseract = None  # type: ignore[assignment]

from engines.ocr_engine_base import OCREngineBase

logger = logging.getLogger("antordrishti.ocr.tesseract")

# ── Direct language mapping: Indian languages with dedicated Tesseract models ──
DIRECT_INDIAN_LANGUAGE_TO_TESS: Dict[str, str] = {
    "Assamese": "asm",
    "Bengali": "ben",
    "Bodo": "bod",
    "Gujarati": "guj",
    "Hindi": "hin",
    "Kannada": "kan",
    "Malayalam": "mal",
    "Marathi": "mar",
    "Nepali": "nep",
    "Odia": "ori",
    "Punjabi": "pan",
    "Sanskrit": "san",
    "Sindhi": "snd",
    "Tamil": "tam",
    "Telugu": "tel",
    "Urdu": "urd",
    "English": "eng",
}

# Reverse mapping for canonical lookup (strictly direct models)
TESS_CODE_TO_LANGUAGE: Dict[str, str] = {v: k for k, v in DIRECT_INDIAN_LANGUAGE_TO_TESS.items()}

# Languages that share script and utilize a related script model as fallback.
# These are NEVER claimed as verified language-specific models.
FALLBACK_INDIAN_LANGUAGES: Dict[str, Dict[str, Any]] = {
    "Dogri": {
        "fallback_code": "hin",
        "script": "Devanagari",
        "model_type": "shared_script_fallback",
        "limitations": "Recognized using Devanagari script model (hin). Dogri-specific lexical and grammatical modeling is absent.",
    },
    "Konkani": {
        "fallback_code": "hin",
        "script": "Devanagari",
        "model_type": "shared_script_fallback",
        "limitations": "Recognized using Devanagari script model (hin). Konkani-specific vocabulary and dialectal forms are absent.",
    },
    "Maithili": {
        "fallback_code": "hin",
        "script": "Devanagari",
        "model_type": "shared_script_fallback",
        "limitations": "Recognized using Devanagari script model (hin). Maithili-specific morphology and orthography are absent.",
    },
    "Kashmiri": {
        "fallback_code": "urd",
        "script": "Perso-Arabic",
        "model_type": "shared_script_fallback",
        "limitations": "Recognized using Perso-Arabic script model (urd). Kashmiri-specific diacritical marks (e.g. ٚ , ٛ , ؠ) are not natively modeled.",
    },
    "Manipuri": {
        "fallback_code": "ben",
        "script": "Bengali",
        "model_type": "shared_script_fallback",
        "limitations": "Manipuri (Meitei) written in Eastern Nagari / Bengali script recognized via Bengali model. Meitei Mayek script model is not installed.",
    },
    "Santali": {
        "fallback_code": "hin",
        "script": "Devanagari",
        "model_type": "shared_script_fallback",
        "limitations": "Santali written in Devanagari recognized via Devanagari model. Ol Chiki script model is not installed.",
    },
}

# Backward compatibility aliases
INDIAN_LANGUAGE_TO_TESS_CODE: Dict[str, str] = dict(DIRECT_INDIAN_LANGUAGE_TO_TESS)
for k, v in FALLBACK_INDIAN_LANGUAGES.items():
    INDIAN_LANGUAGE_TO_TESS_CODE[k] = v["fallback_code"]

DEVANAGARI_FALLBACK_LANGUAGES: Dict[str, str] = {
    k: v["fallback_code"] for k, v in FALLBACK_INDIAN_LANGUAGES.items()
}


class TesseractEngine(OCREngineBase):
    """Tesseract OCR engine via pytesseract.

    Auto-detects installation and installed language models.
    Only reports languages whose tessdata files are actually present.
    """

    def __init__(self):
        self._available: Optional[bool] = None
        self._version_str: str = ""
        self._installed_langs: List[str] = []
        self._checked = False

    def _check_availability(self) -> None:
        """Probe Tesseract installation (lazy, one-time)."""
        if self._checked:
            return
        self._checked = True

        if pytesseract is None:
            self._available = False
            logger.warning("pytesseract package not installed")
            return

        try:
            try:
                from PyQt5.QtCore import QSettings
                configured = str(QSettings("Antordrishti", "Antordrishti").value("ocr/tesseract_path", "") or "").strip()
                if configured and os.path.isfile(configured):
                    base_cmd = os.path.basename(configured).lower()
                    if base_cmd.startswith("tesseract"):
                        pytesseract.pytesseract.tesseract_cmd = configured
                    else:
                        logger.warning(f"Rejected suspicious tesseract_path setting: {configured}")
            except Exception:
                pass

            ver = pytesseract.get_tesseract_version()
            self._version_str = str(ver)
            self._available = True
        except Exception:
            # Try common Windows paths
            for path in [
                r"C:\Program Files\Tesseract-OCR\tesseract.exe",
                r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
            ]:
                try:
                    pytesseract.pytesseract.tesseract_cmd = path
                    ver = pytesseract.get_tesseract_version()
                    self._version_str = str(ver)
                    self._available = True
                    break
                except Exception:
                    continue

            if not self._available:
                self._available = False
                logger.warning("Tesseract OCR not found on this system")
                return

        # Discover installed language packs
        try:
            self._installed_langs = pytesseract.get_languages(config="")
            logger.info(
                f"Tesseract {self._version_str} found with "
                f"{len(self._installed_langs)} language packs"
            )
        except Exception as e:
            logger.warning(f"Could not query Tesseract languages: {e}")
            self._installed_langs = []

    # ── Interface implementation ─────────────────────────────────

    def name(self) -> str:
        return "Tesseract OCR"

    def version(self) -> str:
        self._check_availability()
        return self._version_str or "Unknown"

    def is_available(self) -> bool:
        self._check_availability()
        return bool(self._available)

    def supports_language(self, lang_code: str) -> bool:
        """Check if a specific language code or Indian language name is supported."""
        self._check_availability()
        if not self._available:
            return False
        # Direct check in installed tessdata codes
        if lang_code in self._installed_langs:
            return True
        # Check by language name
        tess_code = self.get_tess_code_for_language(lang_code)
        if tess_code and tess_code in self._installed_langs:
            return True
        return super().supports_language(lang_code)

    def supported_languages(self) -> Dict[str, str]:
        """Return only Indian languages whose tessdata is actually installed."""
        self._check_availability()
        if not self._available:
            return {}

        result: Dict[str, str] = {}

        # Direct-model languages with verified language-specific support
        for lang_name, tess_code in DIRECT_INDIAN_LANGUAGE_TO_TESS.items():
            if tess_code in self._installed_langs:
                result[tess_code] = lang_name

        # Fallback languages (Shared-script fallback via Devanagari/Bengali/Urdu)
        for lang_name, fb_info in FALLBACK_INDIAN_LANGUAGES.items():
            fb_code = fb_info["fallback_code"]
            if fb_code in self._installed_langs:
                result[f"{fb_code}_as_{lang_name.lower()}"] = f"{lang_name} ({fb_info['model_type']})"

        return result

    def get_tess_code_for_language(self, language_name: str) -> Optional[str]:
        """Get the Tesseract language code for a given Indian language name.

        Returns None if unsupported.
        """
        self._check_availability()

        # Direct mapping
        if language_name in DIRECT_INDIAN_LANGUAGE_TO_TESS:
            code = DIRECT_INDIAN_LANGUAGE_TO_TESS[language_name]
            if code in self._installed_langs:
                return code

        # Fallback mapping
        if language_name in FALLBACK_INDIAN_LANGUAGES:
            code = FALLBACK_INDIAN_LANGUAGES[language_name]["fallback_code"]
            if code in self._installed_langs:
                return code

        return None

    def get_language_support_info(self, language_name: str) -> Dict[str, Any]:
        """Return forensic support classification and limitations for a language."""
        self._check_availability()
        if language_name in DIRECT_INDIAN_LANGUAGE_TO_TESS:
            code = DIRECT_INDIAN_LANGUAGE_TO_TESS[language_name]
            installed = code in self._installed_langs
            return {
                "language": language_name,
                "tess_code": code,
                "status": "Verified language-specific OCR" if installed else "Model not installed",
                "model_type": "direct",
                "is_fallback": False,
                "limitations": "Dedicated language model and lexical dictionary verified on disk." if installed else "Missing .traineddata file.",
            }
        elif language_name in FALLBACK_INDIAN_LANGUAGES:
            fb = FALLBACK_INDIAN_LANGUAGES[language_name]
            installed = fb["fallback_code"] in self._installed_langs
            return {
                "language": language_name,
                "tess_code": fb["fallback_code"],
                "status": "Shared-script fallback" if installed else "Fallback script model not installed",
                "model_type": "shared_script_fallback",
                "is_fallback": True,
                "script": fb["script"],
                "limitations": fb["limitations"],
            }
        return {
            "language": language_name,
            "tess_code": "",
            "status": "Unsupported",
            "model_type": "none",
            "is_fallback": False,
            "limitations": "No direct or fallback model registered for this language.",
        }

    def get_installed_indian_languages(self) -> List[str]:
        """Return list of Indian language names with installed models."""
        self._check_availability()
        names = []
        for lang_name, tess_code in DIRECT_INDIAN_LANGUAGE_TO_TESS.items():
            if tess_code in self._installed_langs:
                names.append(lang_name)
        for lang_name, fb_info in FALLBACK_INDIAN_LANGUAGES.items():
            if fb_info["fallback_code"] in self._installed_langs:
                names.append(f"{lang_name} (shared-script fallback)")
        return names

    def recognize(self, image: np.ndarray, lang_code: str = "",
                  config: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """Run Tesseract OCR on an image.

        Args:
            image: BGR or grayscale numpy array.
            lang_code: Tesseract language code (e.g., 'ben', 'hin').
                       If empty, uses Tesseract default auto-detect.
            config: Optional dict with keys:
                    - "psm": page segmentation mode (int, default 3)
                    - "oem": OCR engine mode (int, default 3)

        Returns:
            Dict with text, confidence, word_confidences, engine, error.
        """
        self._check_availability()

        result: Dict[str, Any] = {
            "text": "",
            "confidence": 0.0,
            "word_confidences": [],
            "engine": self.name(),
            "lang_code": lang_code,
            "error": "",
        }

        if not self._available:
            result["error"] = "Tesseract OCR is not installed or not available"
            return result

        if pytesseract is None:
            result["error"] = "pytesseract package not installed"
            return result

        # Build config string
        psm = 3
        oem = 3
        if config:
            psm = config.get("psm", 3)
            oem = config.get("oem", 3)

        tess_config = f"--oem {oem} --psm {psm}"

        # Determine language parameter
        lang_param = lang_code if lang_code else None

        # Validate language is installed
        if lang_param:
            langs = lang_param.split("+")
            mapped_langs = []
            for l in langs:
                if l not in self._installed_langs:
                    if l.startswith("hin_as_"):
                        mapped_langs.append("hin")
                    else:
                        result["error"] = (
                            f"Language model '{lang_param}' not installed. "
                            f"Install the tessdata file for this language."
                        )
                        return result
                else:
                    mapped_langs.append(l)
            lang_param = "+".join(mapped_langs)

        try:
            import cv2
            # Ensure image is in correct format for pytesseract
            if len(image.shape) == 3:
                pil_compatible = cv2.cvtColor(image, cv2.COLOR_BGR2RGB)
            else:
                pil_compatible = image

            # Get full text
            text = pytesseract.image_to_string(
                pil_compatible,
                lang=lang_param,
                config=tess_config,
            )
            result["text"] = text.strip()

            # Get detailed data with confidence scores
            try:
                data = pytesseract.image_to_data(
                    pil_compatible,
                    lang=lang_param,
                    config=tess_config,
                    output_type=pytesseract.Output.DICT,
                )

                word_confs = []
                word_regions = []
                for i, conf in enumerate(data.get("conf", [])):
                    try:
                        c = int(conf)
                    except (ValueError, TypeError):
                        continue
                    word = data.get("text", [""])[i].strip()
                    if c >= 0 and word:
                        word_confs.append(c)
                        x = data.get("left", [])[i] if i < len(data.get("left", [])) else 0
                        y = data.get("top", [])[i] if i < len(data.get("top", [])) else 0
                        w = data.get("width", [])[i] if i < len(data.get("width", [])) else 0
                        h = data.get("height", [])[i] if i < len(data.get("height", [])) else 0
                        word_regions.append({
                            "text": word,
                            "confidence": float(c),
                            "box": (x, y, w, h),
                            "engine": self.name()
                        })

                result["word_confidences"] = word_confs
                result["word_regions"] = word_regions
                if word_confs:
                    result["confidence"] = sum(word_confs) / len(word_confs)
                else:
                    result["confidence"] = 0.0

            except Exception as e:
                logger.warning(f"Could not get per-word confidence: {e}")
                # Still have the text, just no confidence breakdown
                result["confidence"] = 50.0  # Unknown confidence

        except Exception as e:
            result["error"] = f"Tesseract OCR error: {str(e)}"
            logger.error(f"Tesseract OCR failed: {e}")

        return result

    def recognize_multi_lang(self, image: np.ndarray,
                              lang_codes: List[str]) -> Dict[str, Any]:
        """Run Tesseract with multiple language hints (e.g., 'ben+eng').

        Useful for mixed-language documents.
        """
        available = [lc for lc in lang_codes if lc in self._installed_langs]
        if not available:
            return {
                "text": "",
                "confidence": 0.0,
                "word_confidences": [],
                "engine": self.name(),
                "lang_code": "+".join(lang_codes),
                "error": "None of the specified language models are installed",
            }
        combined_lang = "+".join(available)
        return self.recognize(image, lang_code=combined_lang)
