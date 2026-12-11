"""
Antordrishti — OCR Manager
Central orchestrator for OCR engines. Selects the best available engine
for each language, manages fallback, and provides a unified interface.
"""

import logging
import threading
from typing import Dict, List, Optional, Any, Type

import numpy as np

from engines.ocr_engine_base import OCREngineBase
from engines.tesseract_engine import (
    TesseractEngine,
    INDIAN_LANGUAGE_TO_TESS_CODE,
    DEVANAGARI_FALLBACK_LANGUAGES,
)
from engines.paddle_engine import PaddleOCREngine

logger = logging.getLogger("antordrishti.ocr.manager")


# ── All 22 scheduled Indian languages ────────────────────────────
ALL_INDIAN_LANGUAGES: Dict[str, Dict[str, str]] = {
    "Assamese":    {"script": "Bengali",       "family": "Indo-Aryan"},
    "Bengali":     {"script": "Bengali",       "family": "Indo-Aryan"},
    "Bodo":        {"script": "Devanagari",    "family": "Sino-Tibetan"},
    "Dogri":       {"script": "Devanagari",    "family": "Indo-Aryan"},
    "Gujarati":    {"script": "Gujarati",      "family": "Indo-Aryan"},
    "Hindi":       {"script": "Devanagari",    "family": "Indo-Aryan"},
    "Kannada":     {"script": "Kannada",       "family": "Dravidian"},
    "Kashmiri":    {"script": "Perso-Arabic",  "family": "Indo-Aryan"},
    "Konkani":     {"script": "Devanagari",    "family": "Indo-Aryan"},
    "Maithili":    {"script": "Devanagari",    "family": "Indo-Aryan"},
    "Malayalam":   {"script": "Malayalam",     "family": "Dravidian"},
    "Manipuri":    {"script": "Meitei Mayek",  "family": "Sino-Tibetan"},
    "Marathi":     {"script": "Devanagari",    "family": "Indo-Aryan"},
    "Nepali":      {"script": "Devanagari",    "family": "Indo-Aryan"},
    "Odia":        {"script": "Odia",          "family": "Indo-Aryan"},
    "Punjabi":     {"script": "Gurmukhi",      "family": "Indo-Aryan"},
    "Sanskrit":    {"script": "Devanagari",    "family": "Indo-Aryan"},
    "Santali":     {"script": "Ol Chiki",      "family": "Austroasiatic"},
    "Sindhi":      {"script": "Perso-Arabic",  "family": "Indo-Aryan"},
    "Tamil":       {"script": "Tamil",         "family": "Dravidian"},
    "Telugu":      {"script": "Telugu",        "family": "Dravidian"},
    "Urdu":        {"script": "Perso-Arabic",  "family": "Indo-Aryan"},
}


class OCRManager:
    """Manages OCR engine registration, selection, and execution.

    Designed to support multiple engines. Currently ships with Tesseract;
    PaddleOCR and other engines can be added by registering them.
    """

    def __init__(self):
        self._engines: List[OCREngineBase] = []
        self._initialized = False
        self._init_lock = threading.RLock()

    def reset(self) -> None:
        """Reset registered engines cleanly before re-discovery."""
        with self._init_lock:
            self._engines.clear()
            self._initialized = False

    def initialize(self) -> None:
        """Discover and register available OCR engines cleanly without duplicates."""
        with self._init_lock:
            if self._initialized:
                return
            self._engines.clear()
            self._initialized = True

            # Register IndicOCR (when installed and weights verified)
            try:
                from engines.indic_ocr_engine import IndicOCREngine
                indic = IndicOCREngine()
                if indic.is_available():
                    self._engines.append(indic)
                    logger.info(f"Registered: {indic.get_status_message()}")
                else:
                    logger.info(f"IndicOCR not registered: {indic.get_status_message()}")
            except Exception as e:
                logger.warning(f"IndicOCR registration notice: {e}")

            # Register Tesseract (always try)
            try:
                tess = TesseractEngine()
                if tess.is_available():
                    self._engines.append(tess)
                    logger.info(f"Registered: {tess.get_status_message()}")
                else:
                    logger.warning("Tesseract OCR not available")
            except Exception as e:
                logger.error(f"Failed to initialize Tesseract: {e}")

            # Register PaddleOCR ONLY if its runtime is verified operational via ModelManager
            try:
                from services.model_manager import get_model_manager
                paddle_rec = next(
                    (m for m in get_model_manager().get_models() if m.model_id == "paddleocr_multilingual"),
                    None,
                )
                if paddle_rec and paddle_rec.is_offline_ready:
                    paddle = PaddleOCREngine()
                    if paddle.is_available():
                        self._engines.append(paddle)
                        logger.info(f"Registered: {paddle.get_status_message()}")
                else:
                    logger.info("PaddleOCR skipped (runtime incompatible / offline Indian weights absent)")
            except Exception as e:
                logger.debug(f"PaddleOCR registration skipped: {e}")

            if not self._engines:
                logger.warning("No OCR engines available")

    def register_engine(self, engine: OCREngineBase) -> None:
        """Register an additional OCR engine."""
        if engine.is_available():
            self._engines.append(engine)
            logger.info(f"Registered engine: {engine.name()}")

    @property
    def available_engines(self) -> List[OCREngineBase]:
        """List of registered and available engines."""
        self.initialize()
        return list(self._engines)

    @property
    def has_engines(self) -> bool:
        self.initialize()
        return len(self._engines) > 0

    def get_primary_engine(self) -> Optional[OCREngineBase]:
        """Return the primary (first available) engine."""
        self.initialize()
        return self._engines[0] if self._engines else None

    def get_engine_by_name(self, name: str) -> Optional[OCREngineBase]:
        """Find an available engine by name or case-insensitive match."""
        self.initialize()
        n = name.lower().strip()
        for eng in self._engines:
            if eng.name().lower() == n or n in eng.name().lower():
                return eng
        return None

    def get_engine_for_language(self, language_name: str) -> Optional[OCREngineBase]:
        """Select the best engine for a given language.

        Tries engines in registration order — first engine that supports
        the language wins.
        """
        self.initialize()

        # Get Tesseract code for the language
        tess_code = INDIAN_LANGUAGE_TO_TESS_CODE.get(language_name)
        fallback_code = DEVANAGARI_FALLBACK_LANGUAGES.get(language_name)

        for engine in self._engines:
            if engine.name() == "IndicOCR":
                if engine.is_available() and engine.supports_language(language_name):
                    return engine
            elif isinstance(engine, TesseractEngine):
                if tess_code and engine.supports_language(tess_code):
                    return engine
                if fallback_code and engine.supports_language(fallback_code):
                    return engine
            elif isinstance(engine, PaddleOCREngine):
                if engine.verify_language_support(language_name):
                    return engine
            else:
                # Generic check for other engines
                if engine.supports_language(language_name):
                    return engine

        return None

    def get_tess_code(self, language_name: str) -> Optional[str]:
        """Get the Tesseract language code for an Indian language."""
        code = INDIAN_LANGUAGE_TO_TESS_CODE.get(language_name)
        if code:
            return code
        return DEVANAGARI_FALLBACK_LANGUAGES.get(language_name)

    def get_supported_languages(self) -> Dict[str, Dict[str, Any]]:
        """Return all 22 Indian languages with their support status.

        Returns dict: {language_name: {"supported": bool, "engine": str,
                       "script": str, "model_type": "direct"|"fallback"|"none",
                       "status": str, "limitations": str}}
        """
        self.initialize()
        result: Dict[str, Dict[str, Any]] = {}

        for lang_name, info in ALL_INDIAN_LANGUAGES.items():
            entry: Dict[str, Any] = {
                "supported": False,
                "engine": "",
                "script": info["script"],
                "family": info["family"],
                "model_type": "none",
                "status": "Unsupported",
                "limitations": "",
            }

            engine = self.get_engine_for_language(lang_name)
            if engine:
                entry["engine"] = engine.name()
                if isinstance(engine, TesseractEngine):
                    sup_info = engine.get_language_support_info(lang_name)
                    entry["supported"] = "Verified" in sup_info["status"] or "fallback" in sup_info["status"]
                    entry["model_type"] = sup_info["model_type"]
                    entry["status"] = sup_info["status"]
                    entry["limitations"] = sup_info["limitations"]
                else:
                    entry["supported"] = True
                    entry["model_type"] = "direct"
                    entry["status"] = "Verified"

            result[lang_name] = entry

        return result

    def run_dual_engine(self, image: np.ndarray, language_name: str = "", config: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
        """Run OCR across available engines (Tesseract, IndicOCR, PaddleOCR) for consensus evaluation."""
        self.initialize()
        results = []
        
        # Get Tesseract code for the language
        tess_code = INDIAN_LANGUAGE_TO_TESS_CODE.get(language_name)
        fallback_code = DEVANAGARI_FALLBACK_LANGUAGES.get(language_name)

        tesseract = None
        paddle = None
        indic = None
        
        for engine in self._engines:
            if engine.name() == "IndicOCR" and engine.is_available():
                if engine.supports_language(language_name):
                    indic = engine
            elif isinstance(engine, TesseractEngine):
                if not language_name:
                    tesseract = engine
                elif tess_code and engine.supports_language(tess_code):
                    tesseract = engine
                elif fallback_code and engine.supports_language(fallback_code):
                    tesseract = engine
            elif isinstance(engine, PaddleOCREngine):
                if engine.verify_language_support(language_name):
                    paddle = engine

        # If no explicit engine found for language, try to get primary engine
        if not tesseract and not paddle and not indic:
            primary = self.get_primary_engine()
            if primary:
                if isinstance(primary, TesseractEngine):
                    tesseract = primary
                elif isinstance(primary, PaddleOCREngine):
                    paddle = primary
                elif primary.name() == "IndicOCR":
                    indic = primary

        fallback_chain: List[str] = []
        error_details: List[str] = []
        if indic:
            try:
                res = indic.recognize(image, lang_code=language_name, config=config)
                if res and res.get("text"):
                    res["engine_role"] = "primary"
                    results.append(res)
                else:
                    reason = res.get("error") or "empty output"
                    fallback_chain.append(f"IndicOCR ({reason})")
                    if res and res.get("error"):
                        error_details.append(res["error"])
            except Exception as e:
                logger.error(f"IndicOCR dual-run error: {e}")
                fallback_chain.append(f"IndicOCR (error: {e})")
                error_details.append(str(e))
        else:
            fallback_chain.append("IndicOCR (not installed / unavailable)")

        if tesseract:
            lang = tess_code or fallback_code or ("eng" if not language_name else "")
            try:
                if lang:
                    res = tesseract.recognize(image, lang_code=lang, config=config)
                else:
                    broad_langs = [c for c in ["eng", "hin", "ben", "tam", "tel", "kan", "mal", "guj", "pan", "ori"] if c in tesseract._installed_langs]
                    res = tesseract.recognize_multi_lang(image, broad_langs[:5]) if broad_langs else tesseract.recognize(image, lang_code="eng", config=config)
                if res and res.get("text"):
                    if fallback_chain:
                        res["fallback_chain"] = list(fallback_chain)
                        res["engine_role"] = "fallback"
                    else:
                        res["engine_role"] = "consensus"
                    results.append(res)
                elif res and res.get("error"):
                    error_details.append(f"Tesseract: {res['error']}")
            except Exception as e:
                logger.error(f"Tesseract recognize error: {e}")
                fallback_chain.append(f"Tesseract (error: {e})")
                error_details.append(str(e))

        if paddle and not results:
            try:
                res = paddle.recognize(image, lang_code=language_name, config=config)
                if res and res.get("text"):
                    res["engine_role"] = "tertiary_fallback"
                    res["fallback_chain"] = list(fallback_chain)
                    results.append(res)
            except Exception as e:
                logger.error(f"PaddleOCR recognize error: {e}")

        if not results:
            # Return empty result with honest fallback chain and real failure reason
            return [{
                "text": "",
                "confidence": 0.0,
                "word_confidences": [],
                "word_regions": [],
                "engine": self.get_primary_engine().name() if self.get_primary_engine() else "None",
                "lang_code": language_name,
                "fallback_chain": list(fallback_chain),
                "error": "; ".join(error_details) if error_details else "No text detected by any engine.",
            }]
            
        return results

    def recognize(self, image: np.ndarray, language_name: str = "",
                  config: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """Run OCR using the best available engine for the given language.

        If language_name is empty, uses the primary engine with auto-detect.
        """
        self.initialize()

        if not self._engines:
            return {
                "text": "",
                "confidence": 0.0,
                "word_confidences": [],
                "engine": "None",
                "lang_code": "",
                "error": "No OCR engines available. Please install Tesseract OCR.",
            }

        # Determine engine and language code
        engine = None
        lang_code = ""

        if language_name:
            engine = self.get_engine_for_language(language_name)
            if engine and isinstance(engine, TesseractEngine):
                lang_code = engine.get_tess_code_for_language(language_name) or ""
        else:
            engine = self.get_primary_engine()

        if engine is None:
            engine = self.get_primary_engine()

        if engine is None:
            return {
                "text": "",
                "confidence": 0.0,
                "word_confidences": [],
                "engine": "None",
                "lang_code": "",
                "error": "No suitable OCR engine found for this language.",
            }

        return engine.recognize(image, lang_code=lang_code, config=config)

    def recognize_auto(self, image: np.ndarray,
                       script_hint: str = "") -> Dict[str, Any]:
        """Run OCR with auto language detection based on script hint.

        Maps script to likely languages and tries multi-language OCR.
        """
        self.initialize()
        engine = self.get_primary_engine()
        if engine is None:
            return {
                "text": "",
                "confidence": 0.0,
                "word_confidences": [],
                "engine": "None",
                "lang_code": "",
                "error": "No OCR engines available.",
            }

        # Map script hint to Tesseract codes
        script_to_codes: Dict[str, List[str]] = {
            "Bengali":      ["ben", "asm"],
            "Devanagari":   ["hin", "mar", "san", "nep"],
            "Gujarati":     ["guj"],
            "Gurmukhi":     ["pan"],
            "Kannada":      ["kan"],
            "Malayalam":    ["mal"],
            "Odia":         ["ori"],
            "Tamil":        ["tam"],
            "Telugu":       ["tel"],
            "Perso-Arabic": ["urd", "snd"],
            "Meitei Mayek": ["mni"],
            "Ol Chiki":     ["sat"],
        }

        tess_engine = next((e for e in self._engines if isinstance(e, TesseractEngine)), None)

        if script_hint and script_hint in script_to_codes and tess_engine is not None:
            codes = script_to_codes[script_hint]
            res = tess_engine.recognize_multi_lang(image, codes)
            if res and res.get("text", "").strip():
                return res

        # Prefer fast representative Tesseract broad pass before heavyweight VLM inference
        if tess_engine is not None:
            broad_langs = [c for c in ["hin", "ben", "tam", "tel", "kan", "mal", "guj", "pan", "ori", "eng"] if c in tess_engine._installed_langs]
            if broad_langs:
                res = tess_engine.recognize_multi_lang(image, broad_langs[:6])
                if res and res.get("text", "").strip():
                    return res

        return engine.recognize(image, lang_code="", config=None)

    def get_status_summary(self) -> str:
        """Return a human-readable summary of OCR engine status."""
        self.initialize()
        if not self._engines:
            return "No OCR engines available. Install Tesseract OCR to enable text extraction."

        lines = []
        for eng in self._engines:
            lines.append(eng.get_status_message())
        return "\n".join(lines)

    def detect_garbage_ocr(self, text: str, expected_script: str, confidence: float, symbol_ratio_threshold: float = 0.4) -> bool:
        """Detect if the OCR output is likely garbage."""
        if not text.strip():
            return True
            
        if confidence > 0 and confidence < 15.0:
            return True
            
        import string
        import unicodedata
        
        chars = len(text)
        symbols = sum(1 for c in text if c in string.punctuation)
        if chars > 0 and (symbols / chars) > symbol_ratio_threshold:
            return True
            
        script_map = {
            "Devanagari": "DEVANAGARI",
            "Bengali": "BENGALI",
            "Gujarati": "GUJARATI",
            "Gurmukhi": "GURMUKHI",
            "Kannada": "KANNADA",
            "Malayalam": "MALAYALAM",
            "Odia": "ORIYA",
            "Tamil": "TAMIL",
            "Telugu": "TELUGU",
        }
        expected_block = script_map.get(expected_script, "")
        if expected_block:
            script_chars = 0
            letters = 0
            for c in text:
                if c.isalpha():
                    letters += 1
                    try:
                        if expected_block in unicodedata.name(c):
                            script_chars += 1
                    except ValueError:
                        pass
            if letters > 5 and script_chars < (letters * 0.1):
                return True

        return False

    def calculate_consensus(self, runs: List[Dict[str, Any]]) -> Dict[str, Any]:
        """Compare multiple OCR runs without fabricating scores or text.

        Preserves individual provenance, identifies disagreement tokens,
        and avoids artificial confidence blending.
        """
        if not runs:
            return {
                "overall_confidence": 0.0,
                "agreement_level": "None",
                "overlap_score": 0.0,
                "engine_runs": [],
                "discrepancies": [],
            }

        valid_runs = [r for r in runs if r.get("text", "").strip()]
        if not valid_runs:
            first_conf = runs[0].get("confidence", 0.0) if runs else 0.0
            return {
                "overall_confidence": first_conf,
                "agreement_level": "Empty / No Text",
                "overlap_score": 0.0,
                "engine_runs": runs,
                "discrepancies": [],
            }

        if len(valid_runs) == 1:
            r0 = valid_runs[0]
            return {
                "overall_confidence": float(r0.get("confidence", 0.0)),
                "agreement_level": "Single Engine Run",
                "overlap_score": 1.0,
                "engine_runs": runs,
                "discrepancies": [],
            }

        # Compare top two runs
        r1, r2 = valid_runs[0], valid_runs[1]
        tokens1 = r1.get("text", "").split()
        tokens2 = r2.get("text", "").split()

        set1 = set(tokens1)
        set2 = set(tokens2)
        intersection = set1.intersection(set2)
        total_unique = max(len(set1), len(set2), 1)
        overlap = len(intersection) / total_unique

        # Identify lexical discrepancies
        discrepancies = []
        for w in list(set1.symmetric_difference(set2))[:10]:
            discrepancies.append(f"Disagreement token: '{w}'")

        if overlap >= 0.80:
            agreement = "High Agreement"
            consensus_conf = float(r1.get("confidence", 0.0))
        elif overlap >= 0.45:
            agreement = "Moderate Agreement"
            consensus_conf = float(r1.get("confidence", 0.0))
        else:
            agreement = "Discrepancy / Conflicting Results"
            consensus_conf = min(float(r1.get("confidence", 0.0)), float(r2.get("confidence", 0.0)))

        return {
            "overall_confidence": consensus_conf,
            "agreement_level": agreement,
            "overlap_score": round(overlap, 3),
            "engine_runs": runs,
            "discrepancies": discrepancies,
            "primary_engine": r1.get("engine", "Unknown"),
            "secondary_engine": r2.get("engine", "Unknown"),
        }


# ── Module-level singleton ─────────────────────────────────────
_ocr_manager: Optional[OCRManager] = None


def get_ocr_manager() -> OCRManager:
    """Get or create the singleton OCR manager."""
    global _ocr_manager
    if _ocr_manager is None:
        _ocr_manager = OCRManager()
    return _ocr_manager
