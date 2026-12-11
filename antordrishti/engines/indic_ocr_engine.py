"""
Antordrishti — Bodhan AI IndicOCR Engine Implementation
Concrete OCR engine implementation for IndicOCR (PP-DocLayoutV3 + Qwen3.5-0.8B).
Supports CPU-first execution for English and all 22 scheduled Indian languages.
"""

import os
import logging
import threading
from typing import Dict, List, Optional, Any
import numpy as np

from engines.ocr_engine_base import OCREngineBase
from services.indic_ocr_installer import IndicOCRInstaller, IndicOCRState, get_default_indic_ocr_dir

logger = logging.getLogger("antordrishti.ocr.indic")

# Supported Indian languages and corresponding codes in IndicOCR
INDIC_OCR_LANGUAGES: Dict[str, str] = {
    "Assamese": "as",
    "Bengali": "bn",
    "Bodo": "brx",
    "Dogri": "doi",
    "English": "en",
    "Gujarati": "gu",
    "Hindi": "hi",
    "Kannada": "kn",
    "Kashmiri": "ks",
    "Konkani": "kok",
    "Maithili": "mai",
    "Malayalam": "ml",
    "Manipuri": "mni",
    "Marathi": "mr",
    "Nepali": "ne",
    "Odia": "or",
    "Punjabi": "pa",
    "Sanskrit": "sa",
    "Santali": "sat",
    "Sindhi": "sd",
    "Tamil": "ta",
    "Telugu": "te",
    "Urdu": "ur",
}

# Inverted code map
INDIC_CODE_TO_LANG = {v: k for k, v in INDIC_OCR_LANGUAGES.items()}


class IndicOCREngine(OCREngineBase):
    """Bodhan AI IndicOCR Engine.

    Executes neural vision-text document parsing using transformers-based
    architecture (Qwen3.5-0.8B + Sarvam-30B tokenizer).
    """

    def __init__(self):
        self._available: Optional[bool] = None
        self._model = None
        self._processor = None
        self._eos_token_id = None
        self._pad_token_id = None
        self._version = "1.0 (Qwen3.5-0.8B / PP-DocLayoutV3)"
        self._installer = IndicOCRInstaller()
        self._load_lock = threading.Lock()
        self._init_failed = False
        self._init_error = ""

    def name(self) -> str:
        return "IndicOCR"

    def version(self) -> str:
        return self._version

    def reset_initialization(self) -> None:
        """Reset failed state to allow controlled recovery attempt."""
        with self._load_lock:
            self._init_failed = False
            self._init_error = ""
            self._available = None

    def is_operational(self) -> bool:
        """Check if model is currently initialized in memory and ready for inference."""
        return self._model is not None and self._processor is not None

    def is_available(self) -> bool:
        """Probe if IndicOCR weights and dependencies are installed and not fatally broken."""
        st = self._installer.state
        if st != IndicOCRState.READY:
            self._available = False
            return False
        if self._init_failed:
            self._available = False
            return False
        self._available = True
        return True

    def unload(self) -> None:
        """Unload model & processor from memory safely."""
        with self._load_lock:
            self._model = None
            self._processor = None
            self._eos_token_id = None
            self._pad_token_id = None
            try:
                from services.model_manager import get_model_manager, ModelLifecycleState
                get_model_manager().set_model_runtime_state("bodhan_indicocr", ModelLifecycleState.UNLOADED)
            except Exception:
                pass
            try:
                import gc
                gc.collect()
            except Exception:
                pass

    def get_status_message(self) -> str:
        if self._init_failed:
            return f"IndicOCR: Initialization failed ({self._init_error[:60]}...)"
        if self.is_operational():
            return "IndicOCR: Operational (Model loaded in memory)"
        st = self._installer.state
        if st == IndicOCRState.READY:
            return "IndicOCR: Ready (Installed, offline weights verified)"
        elif st == IndicOCRState.NOT_INSTALLED:
            return "IndicOCR: Not installed (~1.83 GB weights required; click Setup)"
        elif st == IndicOCRState.CORRUPTED:
            return f"IndicOCR: Corrupted or incomplete ({self._installer.error_message})"
        elif st == IndicOCRState.DOWNLOADING:
            return "IndicOCR: Currently downloading model weights"
        else:
            return f"IndicOCR: {st.value}"

    def supported_languages(self) -> Dict[str, str]:
        """Return dict of supported Indian languages."""
        return {code: f"{name} (IndicOCR)" for name, code in INDIC_OCR_LANGUAGES.items()}

    def supports_language(self, lang_code: str) -> bool:
        """Check if language is supported by IndicOCR."""
        if not lang_code:
            return True
        c = lang_code.lower().strip()
        if c in INDIC_CODE_TO_LANG:
            return True
        for name in INDIC_OCR_LANGUAGES:
            if c == name.lower():
                return True
        return False

    def _get_weights_path(self) -> str:
        """Resolve path to the OCR weights directory."""
        base = self._installer.target_dir
        sub = os.path.join(base, "weights", "ocr")
        if os.path.exists(sub) and os.path.exists(os.path.join(sub, "config.json")):
            return sub
        return base

    def _notify_lifecycle(self, state_name: str, error_msg: str = "", notes: str = "") -> None:
        try:
            from services.model_manager import get_model_manager, ModelLifecycleState
            state_enum = ModelLifecycleState(state_name)
            get_model_manager().set_model_runtime_state(
                "bodhan_indicocr", state_enum, error_message=error_msg, notes=notes
            )
        except Exception:
            pass

    def _ensure_model_loaded(self) -> bool:
        """Lazily instantiate the processor and model on CPU once in a thread-safe manner."""
        if self._model is not None and self._processor is not None:
            return True

        if self._init_failed:
            return False

        self._installer._refresh_state()
        if self._installer.state != IndicOCRState.READY:
            self._init_error = self._installer.error_message or "IndicOCR files are not installed or incomplete."
            logger.warning(f"Cannot load IndicOCR: {self._init_error}")
            return False

        with self._load_lock:
            if self._model is not None and self._processor is not None:
                return True
            if self._init_failed:
                return False

            self._notify_lifecycle("LOADING", notes="Loading Qwen3.5-0.8B weights on CPU...")
            try:
                import torch
                from transformers import AutoModelForImageTextToText, AutoProcessor

                weights_dir = self._get_weights_path()
                logger.info(f"Loading IndicOCR model from: {weights_dir} (CPU mode)...")

                self._processor = AutoProcessor.from_pretrained(weights_dir)
                tokenizer = self._processor.tokenizer
                tokenizer.padding_side = "left"

                self._model = AutoModelForImageTextToText.from_pretrained(
                    weights_dir,
                    torch_dtype=torch.float32,
                    low_cpu_mem_usage=False,
                )
                self._model.eval()

                self._eos_token_id = tokenizer.eos_token_id
                self._pad_token_id = tokenizer.pad_token_id or tokenizer.eos_token_id
                self._init_failed = False
                self._init_error = ""
                self._notify_lifecycle("READY", notes="IndicOCR loaded and ready on CPU.")
                logger.info("IndicOCR successfully initialized on CPU.")
                return True

            except OSError as e:
                err_str = str(e)
                if "c10.dll" in err_str or "1114" in err_str:
                    diag = f"PyTorch DLL initialization failed (c10.dll / WinError 1114): {err_str}"
                else:
                    diag = f"OS/File error loading IndicOCR model: {err_str}"
                self._init_failed = True
                self._init_error = diag
                self._notify_lifecycle("INITIALIZATION_FAILED", error_msg=diag)
                logger.error(diag, exc_info=True)
                self._model = None
                self._processor = None
                return False
            except ImportError as e:
                diag = f"Missing Python dependency required by IndicOCR: {e}"
                self._init_failed = True
                self._init_error = diag
                self._notify_lifecycle("INITIALIZATION_FAILED", error_msg=diag)
                logger.error(diag, exc_info=True)
                self._model = None
                self._processor = None
                return False
            except Exception as e:
                diag = f"IndicOCR model load failed: {e}"
                self._init_failed = True
                self._init_error = diag
                self._notify_lifecycle("INITIALIZATION_FAILED", error_msg=diag)
                logger.error(diag, exc_info=True)
                self._model = None
                self._processor = None
                return False

    def recognize(
        self,
        image: np.ndarray,
        lang_code: str = "",
        config: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Run IndicOCR inference on a page or cropped block image.

        Args:
            image: BGR numpy array.
            lang_code: Language hint (optional, IndicOCR is auto-transcribing across all 23 languages).
            config: Optional dict with 'prompt', 'max_tokens'.

        Returns:
            Standard OCR result dictionary without fabricated bounding boxes.
        """
        result: Dict[str, Any] = {
            "text": "",
            "confidence": 0.0,
            "word_confidences": [],
            "word_regions": [],
            "engine": self.name(),
            "lang_code": lang_code,
            "model_version": self.version(),
            "error": "",
        }

        if image is None or image.size == 0:
            result["error"] = "Input image is empty."
            return result

        if not self.is_available():
            result["error"] = (
                "IndicOCR weights are not installed. "
                "Please install them via Model Catalog or setup dialog."
            )
            return result

        if not self._ensure_model_loaded() or self._processor is None or self._model is None:
            result["error"] = self._init_error or "Failed to initialize IndicOCR model on this system."
            return result

        processor = self._processor
        model = self._model

        try:
            import cv2
            import torch
            from PIL import Image

            # Convert BGR OpenCV image to PIL RGB
            if len(image.shape) == 3:
                rgb = cv2.cvtColor(image, cv2.COLOR_BGR2RGB)
            else:
                rgb = cv2.cvtColor(image, cv2.COLOR_GRAY2RGB)
            pil_image = Image.fromarray(rgb)

            # Determine prompt
            prompt_text = "Transcribe the text in this image."
            if config and config.get("prompt"):
                prompt_text = str(config["prompt"])

            # Format chat template using the verified IndicBlockOCR pattern
            messages = [
                {
                    "role": "user",
                    "content": [
                        {"type": "image"},
                        {"type": "text", "text": prompt_text},
                    ],
                }
            ]
            formatted_prompt = processor.apply_chat_template(
                messages,
                add_generation_prompt=True,
                tokenize=False,
            )

            # Process input tensors
            inputs = processor(
                text=[formatted_prompt],
                images=[pil_image],
                return_tensors="pt",
            ).to(model.device)

            prompt_len = inputs["input_ids"].shape[-1]
            max_new = (config.get("max_tokens") if config else None) or 1024

            with torch.inference_mode():
                gen_out = model.generate(
                    **inputs,
                    max_new_tokens=max_new,
                    do_sample=False,
                    use_cache=True,
                    return_dict_in_generate=True,
                    output_scores=True,
                    eos_token_id=self._eos_token_id,
                    pad_token_id=self._pad_token_id,
                )

            sequences = gen_out.sequences if hasattr(gen_out, "sequences") else gen_out
            raw_extracted = processor.batch_decode(
                sequences[:, prompt_len:],
                skip_special_tokens=True,
            )[0].strip()

            # Normalize sentencepiece lower block space delimiter U+2581 ('▁') to standard whitespace
            extracted = raw_extracted.replace("\u2581", " ").replace("▁", " ").strip()

            # Compute genuine token probability score (mean max softmax prob) instead of synthetic constant
            real_conf = 0.0
            scores = getattr(gen_out, "scores", None)
            if extracted and scores:
                probs = []
                for step_logits in scores:
                    try:
                        p = torch.softmax(step_logits[0], dim=-1).max().item()
                        probs.append(float(p) * 100.0)
                    except Exception:
                        pass
                if probs:
                    real_conf = round(sum(probs) / len(probs), 2)

            result["text"] = extracted
            result["confidence"] = real_conf
            result["word_confidences"] = []
            result["word_regions"] = []
            result["note"] = "Sequence-level VLM output (word-level boxes not emitted by Qwen3.5 decoder)"
            return result

        except Exception as e:
            logger.error(f"IndicOCR inference failed: {e}", exc_info=True)
            self._notify_lifecycle("INFERENCE_FAILED", error_msg=f"IndicOCR inference error: {str(e)}")
            result["error"] = f"IndicOCR inference error: {str(e)}"
            return result

