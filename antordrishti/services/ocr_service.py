"""
Antordrishti — OCR Service
High-level OCR pipeline orchestrator with QThread worker for non-blocking UI.
Ties together: image loading → PDF page classification → quality analysis →
preprocessing → OCR → script detection → language identification → result assembly.
Preserves separate workflows for Printed Document OCR and Handwriting Analysis.
"""

import os
import time
import logging
import hashlib
import unicodedata
from datetime import datetime
from typing import Optional, List, Dict, Any, Tuple

import numpy as np
import cv2

from PyQt5.QtCore import QThread, pyqtSignal

try:
    import pymupdf as fitz  # type: ignore[import-not-found]
except Exception:
    try:
        import fitz  # type: ignore[import-not-found]
    except Exception:
        fitz = None

from PIL import Image

from models.ocr_models import (
    ImageQualityReport,
    PreprocessingStep,
    WordRegion,
    OCRRunRecord,
    ScriptDetectionResult,
    LanguageCandidate,
    LanguageIdentificationResult,
    OCRPageResult,
    OCRDocumentResult,
)
from engines.ocr_manager import get_ocr_manager
from services.ocr_preprocessing import (
    analyze_image_quality,
    preprocess_for_ocr,
    generate_ocr_variants,
)
from services.language_identifier import (
    detect_script,
    identify_language,
    detect_mixed_languages,
    SCRIPT_TO_LANGUAGES,
)
from services.hash_service import calculate_hashes
from services.file_service import is_supported_image, is_supported_pdf
from services.document_service import classify_pdf_page, render_pdf_page_bgr

logger = logging.getLogger("antordrishti.ocr.service")


def _enrich_word_regions(regions: List[WordRegion], page_num: int, default_engine: str = "") -> List[WordRegion]:
    """Annotate and enrich word/block regions with region-level script, language, and provenance."""
    enriched = []
    for idx, r in enumerate(regions):
        r.page_number = page_num
        r.order = idx + 1
        if not r.region_id:
            r.region_id = f"R-{page_num}-{idx+1:03d}"
        if not r.engine and default_engine:
            r.engine = default_engine

        reg_text = r.text.strip()
        if reg_text:
            s_res = detect_script(reg_text)
            r.script = s_res.script
            cand_langs = SCRIPT_TO_LANGUAGES.get(s_res.script, [])
            r.candidate_languages = list(cand_langs)

            if s_res.script == "Latin":
                r.language = "English"
                r.language_status = "IDENTIFIED"
                r.language_confidence = s_res.confidence
            elif len(cand_langs) == 1:
                r.language = cand_langs[0]
                r.language_status = "IDENTIFIED"
                r.language_confidence = s_res.confidence
            elif len(cand_langs) > 1:
                # Shared script (e.g., Devanagari or Bengali)
                l_res = identify_language(reg_text, s_res)
                if l_res.confidence_level in ("Inconclusive", "Low") or "Uncertain" in l_res.language or "Inconclusive" in l_res.language:
                    r.language = f"{s_res.script} (Inconclusive)"
                    r.language_status = "LANGUAGE INCONCLUSIVE"
                    r.language_confidence = l_res.confidence
                else:
                    r.language = l_res.language
                    r.language_status = "IDENTIFIED"
                    r.language_confidence = l_res.confidence
            else:
                r.language = "Unknown"
                r.language_status = "LANGUAGE INCONCLUSIVE"
                r.language_confidence = 0.0
        else:
            r.script = "Empty"
            r.language = "N/A"
            r.language_status = "IDENTIFIED"
            r.language_confidence = 100.0

        enriched.append(r)
    return enriched


class OCRWorker(QThread):
    """Background worker for OCR processing.

    Emits real progress signals for each processing stage.
    Does NOT fake a progress bar — emits actual step completions.
    """

    # Signals
    step_started = pyqtSignal(str)               # Step name starting
    step_completed = pyqtSignal(str)             # Step name completed
    quality_ready = pyqtSignal(object)           # ImageQualityReport
    page_result_ready = pyqtSignal(int, object)  # page_num, OCRPageResult
    progress_text = pyqtSignal(str)              # Status message
    finished = pyqtSignal(object)                # OCRDocumentResult
    error = pyqtSignal(str)                      # Error message

    def __init__(
        self,
        file_path: str,
        engine_name: str = "",
        language_hint: str = "",
        mode: str = "printed",
        parent=None,
    ):
        super().__init__(parent)
        self._file_path = file_path
        self._engine_name = engine_name
        self._language_hint = language_hint.strip()
        self._mode = mode.lower() if mode else "printed"
        self._cancelled = False

    def cancel(self):
        """Request cancellation of the processing."""
        self._cancelled = True

    def run(self):
        """Execute the full OCR pipeline."""
        try:
            start_time = time.time()
            result = OCRDocumentResult()
            result.file_path = self._file_path
            result.file_name = os.path.basename(self._file_path)
            result.document_mode = self._mode
            result.examination_started = datetime.now().isoformat()

            # ── Step 1: Calculate evidence hash ──────────────
            self.step_started.emit("Calculating evidence hash")
            sha256, _ = calculate_hashes(self._file_path)
            result.original_sha256 = sha256
            self.step_completed.emit("Calculating evidence hash")

            if self._cancelled:
                return

            # ── Step 2: Determine document structure ─────────
            self.step_started.emit("Loading document")
            total_pages = self._get_total_pages()
            if total_pages <= 0:
                self.error.emit("Failed to load document. Unsupported or corrupted file.")
                return
            result.total_pages = total_pages
            self.step_completed.emit("Loading document")
            self.progress_text.emit(f"Document verified: {total_pages} page(s) ({self._mode.capitalize()} Mode)")

            if self._cancelled:
                return

            # ── Step 3: Initialize OCR engines ───────────────
            ocr_manager = get_ocr_manager()
            ocr_manager.initialize()

            if not ocr_manager.has_engines and self._mode != "native_only":
                self.error.emit(
                    "No OCR engines available.\n\n"
                    "Please install Tesseract OCR:\n"
                    "  Windows: Download from https://github.com/UB-Mannheim/tesseract/wiki\n"
                    "  Make sure to install Indian language data packs."
                )
                return

            all_steps: List[PreprocessingStep] = []

            # ── Incremental page-by-page processing ──────────
            for page_idx in range(total_pages):
                if self._cancelled:
                    return

                page_num = page_idx + 1
                self.progress_text.emit(
                    f"Processing page {page_num} of {total_pages}..."
                )

                page_result = self._process_page_incremental(
                    page_idx, page_num, ocr_manager
                )
                result.page_results.append(page_result)
                all_steps.extend(page_result.processing_steps)

                self.page_result_ready.emit(page_num, page_result)

            # ── Step 4: Assemble document-level results ──────
            self.step_started.emit("Assembling results")
            self._assemble_document_result(result)
            result.processing_steps = all_steps
            result.processing_time_seconds = time.time() - start_time
            result.examination_completed = datetime.now().isoformat()

            # Record primary engine used
            if result.page_results and result.page_results[0].ocr_engine_used:
                result.ocr_engine_used = result.page_results[0].ocr_engine_used
            else:
                primary = ocr_manager.get_primary_engine()
                result.ocr_engine_used = primary.name() if primary else "None"

            # ── Step 5: Save to Database ─────────────────────
            try:
                from services.db_service import get_db
                db = get_db()
                from services.app_state import get_app_state
                ctx = get_app_state().context

                evidence_id = ctx.evidence.evidence_id if ctx and ctx.has_document and ctx.evidence else None
                case_id = ctx.case.case_id if ctx and ctx.has_document and ctx.case else None

                if case_id is not None and evidence_id is not None:
                    db.save_ocr_result(case_id, evidence_id, result)
                    db.add_processing_history(
                        case_id,
                        evidence_id,
                        f"OCR ({self._mode.capitalize()})",
                        {
                            "engine": result.ocr_engine_used,
                            "overall_language": result.overall_language,
                            "pages": result.total_pages,
                            "confidence": result.overall_confidence,
                        }
                    )
            except Exception as e:
                logger.error(f"Failed to save OCR result to DB: {e}")

            self.step_completed.emit("Assembling results")
            self.finished.emit(result)

        except Exception as e:
            logger.error(f"OCR processing error: {e}", exc_info=True)
            self.error.emit(f"OCR processing failed:\n{str(e)}")

    def _get_total_pages(self) -> int:
        """Determine total number of pages without loading full bitmaps."""
        if is_supported_image(self._file_path):
            return 1
        elif is_supported_pdf(self._file_path):
            if fitz is None:
                return 0
            try:
                pdf = fitz.open(self._file_path)
                count = len(pdf)
                pdf.close()
                return count
            except Exception as e:
                logger.error(f"Error opening PDF: {e}")
                return 0
        return 0

    def _process_page_incremental(
        self,
        page_idx: int,
        page_num: int,
        ocr_manager: Any,
    ) -> OCRPageResult:
        """Process a single document page incrementally."""
        page_result = OCRPageResult(page_number=page_num, document_mode=self._mode)

        # ── For PDFs: Check Native Digital Text First ──────
        is_pdf = is_supported_pdf(self._file_path)
        pdf_class_info: Dict[str, Any] = {}

        if is_pdf:
            pdf_class_info = classify_pdf_page(self._file_path, page_idx)
            page_result.page_classification = pdf_class_info.get("page_type", "Scanned Image")
        else:
            page_result.page_classification = "Image Document"

        # Canonical handling 1: Empty Page
        if is_pdf and page_result.page_classification == "Empty Page":
            page_result.text = ""
            page_result.raw_text = ""
            page_result.normalized_text = ""
            page_result.ocr_confidence = 100.0
            page_result.ocr_engine_used = "Document Classifier (Empty Page Verified)"
            page_result.ocr_model_used = "N/A"
            page_result.word_count = 0
            page_result.char_count = 0
            page_result.word_regions = []
            page_result.ocr_provenance = {
                "engine": "Document Classifier",
                "classification": "Empty Page",
                "mode": self._mode,
            }
            return page_result

        # Canonical handling 2: Native Digital Text
        if (
            is_pdf
            and page_result.page_classification == "Native Digital Text"
            and not self._engine_name
            and len(pdf_class_info.get("native_text", "")) >= 25
        ):
            return self._extract_native_pdf_page(page_result, pdf_class_info)

        # Canonical handling 3: Mixed Text and Image
        if (
            is_pdf
            and page_result.page_classification == "Mixed Text and Image"
            and not self._engine_name
            and len(pdf_class_info.get("native_text", "")) >= 25
        ):
            return self._extract_mixed_pdf_page(page_result, pdf_class_info, ocr_manager, page_idx)

        # ── Render Page for OCR (Scanned Image / Image Document) ─
        image = self._load_single_page_image(page_idx)
        if image is None:
            page_result.error = "Could not render or load page image."
            return page_result

        # ── Quality Analysis ─────────────────────────────
        self.step_started.emit("Analyzing image quality")
        quality = analyze_image_quality(image)
        page_result.quality_report = quality
        self.quality_ready.emit(quality)
        self.step_completed.emit("Analyzing image quality")

        if self._cancelled:
            return page_result

        # ── Adaptive Preprocessing ───────────────────────
        self.step_started.emit("Preprocessing image")
        processed, steps = preprocess_for_ocr(image, quality)
        page_result.processed_image = processed
        page_result.processing_steps = steps
        self.step_completed.emit("Preprocessing image")

        if self._cancelled:
            return page_result

        # ── Script & Candidate Routing ───────────────────
        self.step_started.emit("Detecting script")
        candidates = []
        detected_script = "Unknown"

        # Check if examiner selected a manual language override
        manual_lang = self._language_hint
        if manual_lang and manual_lang != "Auto-Detect":
            candidates = [manual_lang]
            script_result = ScriptDetectionResult()
            # Map known language to its script
            from engines.ocr_manager import ALL_INDIAN_LANGUAGES
            if manual_lang in ALL_INDIAN_LANGUAGES:
                detected_script = ALL_INDIAN_LANGUAGES[manual_lang]["script"]
            elif manual_lang == "English":
                detected_script = "Latin"
            script_result.script = detected_script
            script_result.confidence = 100.0
            page_result.script_result = script_result
        else:
            # Automatic Broad Pass to identify script
            broad_result = ocr_manager.recognize_auto(processed, script_hint="")
            broad_text = broad_result.get("text", "")
            script_result = detect_script(broad_text)
            detected_script = script_result.script
            candidates = SCRIPT_TO_LANGUAGES.get(detected_script, [])

            if detected_script == "Latin" and broad_result.get("confidence", 0) < 60:
                candidates = [
                    "English", "Hindi", "Bengali", "Marathi", "Tamil", "Telugu",
                    "Gujarati", "Malayalam", "Kannada", "Odia", "Punjabi", "Urdu", "Assamese"
                ]
                script_result.script = "Unknown / Evaluating"

            if not candidates:
                candidates = ["English", "Hindi"]

            page_result.script_result = script_result

        self.step_completed.emit("Detecting script")

        if self._cancelled:
            return page_result

        # ── Multilingual OCR Recognition ─────────────────
        self.step_started.emit("Running OCR")

        best_ocr_result: Dict[str, Any] = {}
        best_score = -1.0
        best_lang_candidate = candidates[0] if candidates else "English"
        ocr_runs: List[OCRRunRecord] = []

        # If specific engine chosen
        engine_target = ""
        if self._engine_name and "auto" not in self._engine_name.lower():
            if "indic" in self._engine_name.lower():
                engine_target = "IndicOCR"
            elif "paddle" in self._engine_name.lower():
                engine_target = "PaddleOCR"
            elif "tesseract" in self._engine_name.lower():
                engine_target = "Tesseract OCR"
            else:
                engine_target = self._engine_name

        for candidate in candidates:
            if self._cancelled:
                break

            # Run engines
            if engine_target:
                for eng in ocr_manager.available_engines:
                    if eng.name() == engine_target or engine_target in eng.name():
                        cand_res = eng.recognize(processed, lang_code=candidate)
                        cand_results = [cand_res]
                        break
                else:
                    cand_results = ocr_manager.run_dual_engine(processed, language_name=candidate)
            else:
                cand_results = ocr_manager.run_dual_engine(processed, language_name=candidate)

            for cand_result in cand_results:
                conf = cand_result.get("confidence", 0.0)
                text_content = cand_result.get("text", "").strip()
                score = conf if len(text_content) > 3 else conf * 0.5

                eng_name = cand_result.get("engine", "Unknown")
                ocr_runs.append(OCRRunRecord(
                    engine=eng_name,
                    language_model=candidate,
                    preprocessing_variant="Adaptive",
                    confidence=conf,
                    text=text_content,
                    status="Success" if text_content else "Empty"
                ))

                if score > best_score:
                    best_score = score
                    best_ocr_result = cand_result
                    best_lang_candidate = candidate

        # If quality is poor and confidence is low, evaluate variants
        if quality.ocr_readiness == "Poor" and best_score < 45:
            variant_result, runs = self._run_multi_variant_ocr(
                image, processed, quality, ocr_manager, best_lang_candidate
            )
            ocr_runs.extend(runs)
            if variant_result.get("confidence", 0) > best_score:
                best_ocr_result = variant_result

        if not best_ocr_result:
            best_ocr_result = {
                "text": "",
                "confidence": 0.0,
                "word_confidences": [],
                "word_regions": [],
                "engine": "None",
                "lang_code": "",
                "error": "No text extracted by installed OCR engines."
            }

        # Normalize text and assemble page result
        raw_text = best_ocr_result.get("text", "")
        norm_text = unicodedata.normalize("NFC", raw_text)

        page_result.text = norm_text
        page_result.raw_text = raw_text
        page_result.normalized_text = norm_text
        page_result.ocr_confidence = float(best_ocr_result.get("confidence", 0.0))
        page_result.ocr_engine_used = best_ocr_result.get("engine", "Unknown")
        page_result.ocr_model_used = best_ocr_result.get("lang_code", best_lang_candidate)
        page_result.word_count = len(norm_text.split()) if norm_text else 0
        page_result.char_count = len(norm_text) if norm_text else 0

        # Word bounding boxes with region-level script, language & provenance
        word_regions_dicts = best_ocr_result.get("word_regions", [])
        raw_word_regions = [
            WordRegion(
                text=r.get("text", ""),
                confidence=float(r.get("confidence", 0.0)),
                box=r.get("box", (0, 0, 0, 0)),
                engine=r.get("engine", page_result.ocr_engine_used),
                page_number=page_num
            )
            for r in word_regions_dicts
        ]
        page_result.word_regions = _enrich_word_regions(
            raw_word_regions,
            page_num=page_num,
            default_engine=page_result.ocr_engine_used
        )

        page_result.ocr_runs = ocr_runs

        if ocr_runs:
            consensus_result = ocr_manager.calculate_consensus(
                [{"text": r.text, "confidence": r.confidence} for r in ocr_runs]
            )
            page_result.engine_comparison_results = consensus_result

        page_result.ocr_provenance = {
            "engine": page_result.ocr_engine_used,
            "model": page_result.ocr_model_used,
            "mode": self._mode,
            "classification": page_result.page_classification,
            "resolution": f"{image.shape[1]}x{image.shape[0]}",
            "preprocessing": [s.name for s in steps if s.applied],
        }

        self.step_completed.emit("Running OCR")

        if self._cancelled:
            return page_result

        # ── Language Identification ──────────────────────
        self.step_started.emit("Identifying language")

        final_script = detect_script(page_result.text)
        if final_script.script != "Unknown":
            page_result.script_result = final_script

        if manual_lang and manual_lang != "Auto-Detect":
            lang_result = LanguageIdentificationResult(
                language=manual_lang,
                confidence=page_result.ocr_confidence,
                confidence_level="High" if page_result.ocr_confidence >= 60 else "Medium",
                script=page_result.script_result.script if page_result.script_result else detected_script,
                method="Examiner Manual Selection",
                ocr_quality="Good" if page_result.ocr_confidence >= 70 else "Moderate"
            )
            from engines.tesseract_engine import FALLBACK_INDIAN_LANGUAGES
            if manual_lang in FALLBACK_INDIAN_LANGUAGES:
                fb = FALLBACK_INDIAN_LANGUAGES[manual_lang]
                lang_result.notes = f"Shared-script fallback: {fb['limitations']}"
                page_result.ocr_provenance["is_fallback"] = True
                page_result.ocr_provenance["fallback_limitations"] = fb["limitations"]
        else:
            lang_result = identify_language(page_result.text, page_result.script_result)
            if lang_result.language == "Unknown" and best_lang_candidate != "English":
                lang_result.language = f"{best_lang_candidate} (Candidate)"
                lang_result.method = "Candidate Evaluation Pass"
                lang_result.confidence = page_result.ocr_confidence

        if page_result.ocr_confidence >= 70:
            lang_result.ocr_quality = "Good"
        elif page_result.ocr_confidence >= 40:
            lang_result.ocr_quality = "Moderate"
        else:
            lang_result.ocr_quality = "Poor"

        page_result.language_result = lang_result
        self.step_completed.emit("Identifying language")

        # ── Result Validation ────────────────────────────
        self.step_started.emit("Validating result")
        self._validate_result(page_result)
        self.step_completed.emit("Validating result")

        return page_result

    def _extract_native_pdf_page(
        self,
        page_result: OCRPageResult,
        pdf_class_info: Dict[str, Any],
    ) -> OCRPageResult:
        """Directly extract native digital text from a non-scanned PDF page."""
        self.step_started.emit("Extracting native PDF text")
        native_text = pdf_class_info.get("native_text", "")
        norm_text = unicodedata.normalize("NFC", native_text)

        page_result.text = norm_text
        page_result.raw_text = native_text
        page_result.normalized_text = norm_text
        page_result.ocr_confidence = 100.0
        page_result.ocr_engine_used = "Native PDF Text Extraction"
        page_result.ocr_model_used = "PDF Direct DOM"
        page_result.word_count = len(norm_text.split())
        page_result.char_count = len(norm_text)

        raw_boxes = pdf_class_info.get("word_boxes", [])
        page_result.word_regions = _enrich_word_regions([
            WordRegion(
                text=b.get("text", ""),
                confidence=100.0,
                box=b.get("box", (0, 0, 0, 0)),
                engine="Native PDF Text",
                page_number=page_result.page_number
            )
            for b in raw_boxes
        ], page_num=page_result.page_number, default_engine="Native PDF Text")

        # Script & Language on native text
        script_res = detect_script(norm_text)
        page_result.script_result = script_res

        if self._language_hint and self._language_hint != "Auto-Detect":
            lang_res = LanguageIdentificationResult(
                language=self._language_hint,
                confidence=100.0,
                confidence_level="High",
                script=script_res.script,
                method="Examiner Manual Selection",
                ocr_quality="Good"
            )
        else:
            lang_res = identify_language(norm_text, script_res)

        page_result.language_result = lang_res
        page_result.ocr_provenance = {
            "engine": "PyMuPDF Native Text Parser",
            "model": "Digital Font Direct",
            "classification": "Native Digital Text",
            "fidelity": "100% exact vector extraction"
        }

        self.step_completed.emit("Extracting native PDF text")
        return page_result

    def _extract_mixed_pdf_page(
        self,
        page_result: OCRPageResult,
        pdf_class_info: Dict[str, Any],
        ocr_manager: Any,
        page_idx: int,
    ) -> OCRPageResult:
        """Handle mixed PDF pages: preserve native text and OCR embedded image regions without duplicating."""
        self.step_started.emit("Processing mixed document page")
        native_text = pdf_class_info.get("native_text", "")
        norm_native = unicodedata.normalize("NFC", native_text)
        raw_boxes = pdf_class_info.get("word_boxes", [])

        word_regions = [
            WordRegion(
                text=b.get("text", ""),
                confidence=100.0,
                box=b.get("box", (0, 0, 0, 0)),
                engine="Native PDF Text",
                page_number=page_result.page_number
            )
            for b in raw_boxes
        ]

        image_boxes = pdf_class_info.get("image_boxes", [])
        extracted_image_texts = []

        if image_boxes:
            full_img = self._load_single_page_image(page_idx)
            if full_img is not None and full_img.size > 0:
                h_img, w_img = full_img.shape[:2]
                scale_x = w_img / 595.0
                scale_y = h_img / 842.0

                for idx, ibox in enumerate(image_boxes):
                    ix, iy, iw, ih = ibox
                    bx = max(0, int(ix * scale_x))
                    by = max(0, int(iy * scale_y))
                    bw = min(w_img - bx, int(iw * scale_x))
                    bh = min(h_img - by, int(ih * scale_y))

                    if bw > 60 and bh > 25:
                        cropped = full_img[by:by+bh, bx:bx+bw]
                        crop_res = ocr_manager.recognize(cropped, language_name=self._language_hint or "")
                        c_text = crop_res.get("text", "").strip()
                        if c_text:
                            extracted_image_texts.append(f"[Image #{idx+1}]: {c_text}")
                            for wr in crop_res.get("word_regions", []):
                                rbox = wr.get("box", (0, 0, 0, 0))
                                word_regions.append(WordRegion(
                                    text=wr.get("text", ""),
                                    confidence=float(wr.get("confidence", 0.0)),
                                    box=(bx + rbox[0], by + rbox[1], rbox[2], rbox[3]),
                                    engine=f"Image OCR ({crop_res.get('engine', 'OCR')})",
                                    page_number=page_result.page_number
                                ))

        if extracted_image_texts:
            full_text = norm_native + "\n\n--- [Embedded Image OCR Regions] ---\n" + "\n".join(extracted_image_texts)
        else:
            full_text = norm_native

        page_result.text = full_text
        page_result.raw_text = full_text
        page_result.normalized_text = unicodedata.normalize("NFC", full_text)
        page_result.ocr_confidence = 98.0 if extracted_image_texts else 100.0
        page_result.ocr_engine_used = "Hybrid (Native Text + Image Region OCR)"
        page_result.ocr_model_used = "Dual Pipeline"
        page_result.word_count = len(full_text.split())
        page_result.char_count = len(full_text)
        page_result.word_regions = _enrich_word_regions(
            word_regions,
            page_num=page_result.page_number,
            default_engine="Hybrid (Native Text + Image Region OCR)"
        )

        script_res = detect_script(norm_native or full_text)
        page_result.script_result = script_res
        page_result.language_result = identify_language(full_text, script_res)
        page_result.ocr_provenance = {
            "engine": "PyMuPDF Native Parser + OCR Sub-Engine",
            "classification": "Mixed Text and Image",
            "native_words": len(raw_boxes),
            "image_regions_scanned": len(image_boxes),
            "embedded_texts_found": len(extracted_image_texts),
        }

        self.step_completed.emit("Processing mixed document page")
        return page_result

    def _load_single_page_image(self, page_idx: int) -> Optional[np.ndarray]:
        """Load or render a single page image into a BGR numpy array."""
        if is_supported_image(self._file_path):
            try:
                img = cv2.imread(self._file_path, cv2.IMREAD_COLOR)
                if img is not None:
                    return img
                pil_img = Image.open(self._file_path).convert("RGB")
                arr = np.array(pil_img)
                return cv2.cvtColor(arr, cv2.COLOR_RGB2BGR)
            except Exception as e:
                logger.error(f"Error loading image {self._file_path}: {e}")
                return None
        elif is_supported_pdf(self._file_path):
            return render_pdf_page_bgr(self._file_path, page_idx, dpi=300)
        return None

    def _run_multi_variant_ocr(
        self,
        original: np.ndarray,
        preprocessed: np.ndarray,
        quality: ImageQualityReport,
        ocr_manager: Any,
        lang_candidate: str = "",
    ) -> Tuple[Dict[str, Any], List[Any]]:
        """Try multiple preprocessing variants for degraded document pages."""
        variants = generate_ocr_variants(original, quality)
        variants.insert(0, ("Adaptive", preprocessed))

        runs: List[OCRRunRecord] = []
        best_result = None
        best_confidence = -1.0

        for variant_name, variant_img in variants:
            if self._cancelled:
                break
            t0 = time.time()
            if lang_candidate:
                result = ocr_manager.recognize(variant_img, language_name=lang_candidate)
            else:
                result = ocr_manager.recognize_auto(variant_img, script_hint="")
            dt = time.time() - t0

            conf = result.get("confidence", 0.0)
            text = result.get("text", "")
            engine = result.get("engine", "Unknown")

            runs.append(OCRRunRecord(
                engine=engine,
                language_model=lang_candidate,
                preprocessing_variant=variant_name,
                confidence=conf,
                text=text,
                processing_time=dt,
                status="Success" if text else "Empty"
            ))

            score = conf + (min(1.0, len(text.strip()) / 50.0) * 20)
            if score > best_confidence:
                best_confidence = score
                best_result = result

        if not best_result:
            best_result = {
                "text": "",
                "confidence": 0.0,
                "word_confidences": [],
                "word_regions": [],
                "engine": "None",
                "lang_code": "",
                "error": "All variants failed"
            }

        return best_result, runs

    def _validate_result(self, page_result: OCRPageResult) -> None:
        """Validate and sanity-check the OCR and language results."""
        lang = page_result.language_result
        if lang is None:
            return

        if page_result.char_count < 10:
            lang.confidence = min(lang.confidence, 30.0)
            lang.confidence_level = "Inconclusive"
            if not lang.method.endswith("(insufficient text)"):
                lang.method += " (insufficient text)"

        if page_result.ocr_confidence < 35:
            lang.confidence = min(lang.confidence, page_result.ocr_confidence)
            lang.confidence_level = "Inconclusive"
            lang.ocr_quality = "Poor"
            if not "(poor OCR)" in lang.method:
                lang.method += " (poor OCR)"
        elif page_result.ocr_confidence < 50:
            lang.confidence = min(lang.confidence, 40.0)
            lang.confidence_level = _get_confidence_level_from_value(lang.confidence)
            lang.ocr_quality = "Poor"

    def _assemble_document_result(self, result: OCRDocumentResult) -> None:
        """Compute document-level summaries from page results."""
        if not result.page_results:
            return

        texts = []
        total_words = 0
        total_chars = 0

        for pr in result.page_results:
            if pr.text:
                texts.append(pr.text)
            total_words += pr.word_count
            total_chars += pr.char_count

        result.total_text = "\n\n--- Page Break ---\n\n".join(texts)
        result.total_words = total_words
        result.total_chars = total_chars

        lang_votes: Dict[str, List[float]] = {}
        script_votes: Dict[str, int] = {}

        for pr in result.page_results:
            if pr.language_result and pr.language_result.language != "Unknown":
                lang = pr.language_result.language
                conf = pr.language_result.confidence
                if lang not in lang_votes:
                    lang_votes[lang] = []
                lang_votes[lang].append(conf)

            if pr.script_result and pr.script_result.script != "Unknown":
                script = pr.script_result.script
                script_votes[script] = script_votes.get(script, 0) + 1

        if lang_votes:
            best_lang = max(
                lang_votes.keys(),
                key=lambda l: sum(lang_votes[l]) / len(lang_votes[l]) * len(lang_votes[l])
            )
            confs = lang_votes[best_lang]
            result.overall_language = best_lang
            result.overall_confidence = round(sum(confs) / len(confs), 1)
            result.overall_confidence_level = _get_confidence_level_from_value(
                result.overall_confidence
            )
            result.detected_languages = list(lang_votes.keys())
            if len(lang_votes) > 1:
                result.is_multi_language = True
        else:
            result.overall_language = "Unknown"
            result.overall_confidence = 0.0
            result.overall_confidence_level = "Inconclusive"

        if script_votes:
            result.overall_script = max(script_votes.keys(), key=lambda s: script_votes[s])

        # Forensic Integrity Snapshot
        snapshot_data = result.total_text + result.original_sha256 + result.ocr_engine_used + result.document_mode
        result.integrity_sha256 = hashlib.sha256(snapshot_data.encode("utf-8")).hexdigest()
        result.integrity_snapshot = result.integrity_sha256


def _get_confidence_level_from_value(confidence: float) -> str:
    """Map numeric confidence to categorical level."""
    if confidence >= 85:
        return "High"
    elif confidence >= 60:
        return "Medium"
    elif confidence >= 30:
        return "Low"
    else:
        return "Inconclusive"


def export_ocr_result_text(result: OCRDocumentResult, output_path: str) -> bool:
    """Export OCR text to a forensic report file."""
    try:
        with open(output_path, "w", encoding="utf-8") as f:
            f.write("=" * 60 + "\n")
            f.write("ANTORDRISHTI — OCR & Language Identification Report\n")
            f.write("=" * 60 + "\n\n")
            f.write(f"File Name:            {result.file_name}\n")
            f.write(f"Original SHA-256:     {result.original_sha256}\n")
            f.write(f"Integrity Snapshot:   {result.integrity_snapshot}\n")
            f.write(f"Document Mode:        {result.document_mode.capitalize()}\n")
            f.write(f"Total Pages:          {result.total_pages}\n")
            f.write(f"Overall Language:     {result.overall_language}\n")
            f.write(f"Language Confidence:  {result.overall_confidence:.1f}% ({result.overall_confidence_level})\n")
            f.write(f"Overall Script:       {result.overall_script}\n")
            f.write(f"OCR Engine Used:      {result.ocr_engine_used}\n")
            f.write(f"Processing Time:      {result.processing_time_seconds:.2f} seconds\n")
            f.write(f"Examination Date:     {result.timestamp}\n\n")

            f.write("=" * 60 + "\n")
            f.write("EXTRACTED TEXT\n")
            f.write("=" * 60 + "\n\n")
            f.write(result.total_text)
            f.write("\n\n")

            f.write("=" * 60 + "\n")
            f.write("PAGE-BY-PAGE DETAILS\n")
            f.write("=" * 60 + "\n\n")
            for page in result.page_results:
                f.write(f"--- Page {page.page_number} ---\n")
                f.write(f"Classification:     {page.page_classification}\n")
                f.write(f"OCR Engine:         {page.ocr_engine_used}\n")
                f.write(f"Model / Code:       {page.ocr_model_used}\n")
                f.write(f"Confidence:         {page.ocr_confidence:.1f}%\n")
                f.write(f"Words: {page.word_count} | Characters: {page.char_count}\n")
                if page.examiner_edited_text:
                    f.write("\n[Examiner Corrections]\n")
                    f.write(page.examiner_edited_text + "\n")
                f.write("\n")
        return True
    except Exception as e:
        logger.error(f"Failed to export OCR text: {e}")
        return False
