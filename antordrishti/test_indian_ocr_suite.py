"""
Antordrishti — Indian Language Offline OCR & Workflow Verification Suite
Tests language identification, script vs language discrimination, PDF classification,
offline engine routing, database persistence, and workflow separation.
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__))))
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "antordrishti")))

import numpy as np
import cv2

from models.ocr_models import (
    OCRDocumentResult, OCRPageResult, WordRegion, OCRRunRecord,
    LanguageIdentificationResult, ScriptDetectionResult,
)
from engines.ocr_manager import get_ocr_manager, ALL_INDIAN_LANGUAGES
from engines.tesseract_engine import TesseractEngine
from engines.paddle_engine import PaddleOCREngine
from services.model_manager import get_model_manager
from services.language_identifier import (
    detect_script, identify_language, SCRIPT_TO_LANGUAGES
)
from services.document_service import classify_pdf_page
from services.db_service import get_db


class TestIndianLanguageOCRSuite(unittest.TestCase):
    """Rigorous verification of offline Indian language OCR capabilities."""

    @classmethod
    def setUpClass(cls):
        cls.ocr_manager = get_ocr_manager()
        cls.ocr_manager.initialize()
        cls.model_manager = get_model_manager()
        cls.db = get_db()

    # ── Test 1: Model Manager & Offline Engine Availability ────
    def test_01_model_manager_and_engines_status(self):
        """Verify model catalog tracks Tesseract, PaddleOCR, and Bodhan AI honestly."""
        import tempfile
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as empty_indic_dir:
            with patch.dict(os.environ, {"ANTORDRISHTI_INDIC_OCR_DIR": empty_indic_dir}):
                models = self.model_manager.get_models()
                self.assertGreaterEqual(len(models), 3)

                model_ids = {m.model_id: m for m in models}
                self.assertIn("tesseract_indic", model_ids)
                self.assertIn("paddleocr_multilingual", model_ids)
                self.assertIn("bodhan_indicocr", model_ids)

                # Tesseract must be installed and offline ready
                tess = model_ids["tesseract_indic"]
                self.assertEqual(tess.status, "INSTALLED")
                self.assertTrue(tess.is_offline_ready)

                # When absent from target path, Bodhan AI must report NOT_INSTALLED honestly
                bodhan = model_ids["bodhan_indicocr"]
                if not os.path.exists(bodhan.local_path or empty_indic_dir):
                    self.assertEqual(bodhan.status, "NOT_INSTALLED")
                    self.assertIn("transformers", bodhan.error_message)
                else:
                    # If QSettings explicitly points to an existing local install, assert valid lifecycle
                    self.assertIn(bodhan.status, ("INSTALLED", "NOT_INSTALLED", "CORRUPTED", "ERROR"))

    # ── Test 2: 22 Scheduled Indian Languages Architecture ─────
    def test_02_all_22_indian_languages_supported(self):
        """Verify all 22 Indian scheduled languages + English are registered."""
        expected_languages = [
            "Assamese", "Bengali", "Bodo", "Dogri", "Gujarati", "Hindi",
            "Kannada", "Kashmiri", "Konkani", "Maithili", "Malayalam",
            "Manipuri", "Marathi", "Nepali", "Odia", "Punjabi", "Sanskrit",
            "Santali", "Sindhi", "Tamil", "Telugu", "Urdu"
        ]
        for lang in expected_languages:
            self.assertIn(lang, ALL_INDIAN_LANGUAGES, f"Missing language: {lang}")
            engine = self.ocr_manager.get_engine_for_language(lang)
            self.assertIsNotNone(engine, f"No engine mapped for {lang}")

    # ── Test 3: Script Detection vs Language Identification ────
    def test_03_script_detection_vs_language_id(self):
        """Verify script detection is distinct from language prediction."""
        # Devanagari Hindi text
        hindi_text = "यह एक सरकारी दस्तावेज है और भारत सरकार द्वारा प्रमाणित है।"
        script_res = detect_script(hindi_text)
        self.assertEqual(script_res.script, "Devanagari")

        lang_res = identify_language(hindi_text, script_res)
        self.assertEqual(lang_res.language, "Hindi")
        self.assertEqual(lang_res.script, "Devanagari")

        # Devanagari Marathi text
        marathi_text = "हा एक अधिकृत दस्तऐवज आहे आणि महाराष्ट्र शासनाने जारी केला आहे."
        script_res_mr = detect_script(marathi_text)
        self.assertEqual(script_res_mr.script, "Devanagari")

        lang_res_mr = identify_language(marathi_text, script_res_mr)
        self.assertEqual(lang_res_mr.language, "Marathi")
        self.assertEqual(lang_res_mr.script, "Devanagari")

        # Bengali text
        bengali_text = "এটি একটি সরকারি নথিপত্র এবং পশ্চিমবঙ্গ সরকারের দ্বারা প্রদত্ত।"
        script_res_bn = detect_script(bengali_text)
        self.assertEqual(script_res_bn.script, "Bengali")

        lang_res_bn = identify_language(bengali_text, script_res_bn)
        self.assertEqual(lang_res_bn.language, "Bengali")

    # ── Test 4: Ambiguous Devanagari Marker Inconclusive Handling ───
    def test_04_inconclusive_script_handling(self):
        """When text has Devanagari script but no markers, mark as uncertain/inconclusive."""
        # Non-discriminative proper noun / digits in Devanagari
        ambiguous_text = "राम श्याम १० २० ३०"
        script_res = detect_script(ambiguous_text)
        self.assertEqual(script_res.script, "Devanagari")

        lang_res = identify_language(ambiguous_text, script_res)
        # Must not force an arbitrary prediction
        self.assertEqual(lang_res.confidence_level, "Inconclusive")
        self.assertTrue(len(lang_res.alternatives) > 0)

    # ── Test 5: Synthetic Image OCR Recognition ────────────────
    def test_05_synthetic_printed_text_ocr(self):
        """Create a clean printed image and verify Tesseract OCR extraction."""
        tess = TesseractEngine()
        if not tess.is_available():
            self.skipTest("Tesseract not available")

        # Create image with clean English text
        img = np.full((120, 500, 3), 255, dtype=np.uint8)
        cv2.putText(img, "ANTORDRISHTI FORENSIC EVIDENCE", (20, 70),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 0, 0), 2, cv2.LINE_AA)

        res = tess.recognize(img, lang_code="eng")
        self.assertIn("ANTORDRISHTI", res.get("text", "").upper())
        self.assertGreater(res.get("confidence", 0), 50.0)
        self.assertTrue(len(res.get("word_regions", [])) > 0)

    # ── Test 6: Database Persistence & Reconstitution ──────────
    def test_06_database_persistence_and_reconstitution(self):
        """Verify full OCR document result persistence, retrieval, and examiner edits."""
        case_id = "CASE-TEST-OCR-01"
        evidence_id = "EVD-TEST-OCR-01"

        # Construct test result
        doc_res = OCRDocumentResult(
            file_path="C:/evidence/test_doc.pdf",
            file_name="test_doc.pdf",
            document_mode="printed",
            original_sha256="abc123def456",
            ocr_engine_used="Tesseract OCR",
            overall_language="Hindi",
            overall_confidence=92.5,
        )

        page_res = OCRPageResult(
            page_number=1,
            document_mode="printed",
            page_classification="Scanned Image",
            text="भारत सरकार",
            raw_text="भारत सरकार",
            normalized_text="भारत सरकार",
            language_result=LanguageIdentificationResult(language="Hindi", confidence=92.5),
            ocr_confidence=92.5,
            ocr_engine_used="Tesseract OCR",
            ocr_model_used="hin",
            word_regions=[
                WordRegion(text="भारत", confidence=95.0, box=(10, 10, 50, 20), engine="Tesseract OCR", page_number=1),
                WordRegion(text="सरकार", confidence=90.0, box=(70, 10, 60, 20), engine="Tesseract OCR", page_number=1)
            ],
            ocr_runs=[
                OCRRunRecord(engine="Tesseract OCR", language_model="Hindi", preprocessing_variant="Adaptive", confidence=92.5, text="भारत सरकार", status="Success")
            ]
        )
        doc_res.page_results.append(page_res)

        # 1. Save result
        saved = self.db.save_ocr_result(case_id, evidence_id, doc_res)
        self.assertTrue(saved)

        # 2. Retrieve result
        restored = self.db.get_ocr_results_for_evidence(case_id, evidence_id)
        self.assertIsNotNone(restored)
        self.assertEqual(restored.overall_language, "Hindi")
        self.assertEqual(len(restored.page_results), 1)

        p1 = restored.page_results[0]
        self.assertEqual(p1.text, "भारत सरकार")
        self.assertEqual(p1.page_classification, "Scanned Image")
        self.assertEqual(len(p1.word_regions), 2)
        self.assertEqual(p1.word_regions[0].text, "भारत")
        self.assertEqual(p1.word_regions[0].box, (10, 10, 50, 20))

        # 3. Save examiner manual corrections
        corrected_text = "भारत सरकार (संशोधित)"
        save_edit_ok = self.db.save_examiner_edited_text(case_id, evidence_id, 1, corrected_text)
        self.assertTrue(save_edit_ok)

        # 4. Verify examiner edits are restored separately without altering raw text
        restored_v2 = self.db.get_ocr_results_for_evidence(case_id, evidence_id)
        self.assertEqual(restored_v2.page_results[0].raw_text, "भारत सरकार")
        self.assertEqual(restored_v2.page_results[0].examiner_edited_text, corrected_text)

    # ── Test 7: Language Support Classification Audit ──────────
    def test_07_language_support_classification_audit(self):
        """Audit all 23 languages and verify direct vs shared-script fallback classification."""
        from engines.tesseract_engine import DIRECT_INDIAN_LANGUAGE_TO_TESS, FALLBACK_INDIAN_LANGUAGES
        tess = TesseractEngine()
        if not tess.is_available():
            self.skipTest("Tesseract OCR not installed")

        # 17 direct verified languages
        for lang, code in DIRECT_INDIAN_LANGUAGE_TO_TESS.items():
            info = tess.get_language_support_info(lang)
            self.assertEqual(info["status"], "Verified language-specific OCR")
            self.assertFalse(info["is_fallback"])
            self.assertEqual(info["tess_code"], code)

        # 6 shared-script fallback languages
        fallback_langs = ["Dogri", "Konkani", "Maithili", "Kashmiri", "Manipuri", "Santali"]
        for lang in fallback_langs:
            info = tess.get_language_support_info(lang)
            self.assertEqual(info["status"], "Shared-script fallback")
            self.assertTrue(info["is_fallback"])
            self.assertTrue("recognized" in info["limitations"].lower())

    # ── Test 8: Consensus Calculation Without Blind Averaging ──
    def test_08_consensus_without_blind_averaging(self):
        """Verify calculate_consensus detects discrepancies without averaging disparate scores."""
        # High agreement case
        run_a = {"engine": "Tesseract", "text": "GOVERNMENT OF INDIA FORENSIC REPORT", "confidence": 94.0}
        run_b = {"engine": "Secondary", "text": "GOVERNMENT OF INDIA FORENSIC REPORT", "confidence": 92.0}
        res_high = self.ocr_manager.calculate_consensus([run_a, run_b])
        self.assertEqual(res_high["agreement_level"], "High Agreement")
        self.assertEqual(res_high["overall_confidence"], 94.0)
        self.assertEqual(res_high["overlap_score"], 1.0)
        self.assertEqual(len(res_high["discrepancies"]), 0)

        # Discrepant case (e.g. good Tesseract vs low/garbage output)
        run_c = {"engine": "Tesseract", "text": "OFFICIAL CERTIFICATE", "confidence": 95.0}
        run_d = {"engine": "Secondary", "text": "0FFIC!AL XERTIF1CATE MISREAD", "confidence": 30.0}
        res_discrepant = self.ocr_manager.calculate_consensus([run_c, run_d])
        self.assertEqual(res_discrepant["agreement_level"], "Discrepancy / Conflicting Results")
        # In forensic discrepancy, confidence is flagged as min score (not blindly averaged to 62.5%)
        self.assertEqual(res_discrepant["overall_confidence"], 30.0)
        self.assertTrue(len(res_discrepant["discrepancies"]) > 0)

    # ── Test 9: PDF Canonical 5-Category Classification ────────
    def test_09_pdf_canonical_classification(self):
        """Verify classify_pdf_page detects Empty Page, Native Digital Text, Scanned Image, and Mixed."""
        import fitz
        import tempfile

        with tempfile.TemporaryDirectory() as tmp_dir:
            pdf_path = os.path.join(tmp_dir, "test_doc.pdf")
            doc = fitz.open()

            # Page 0: Empty Page
            doc.new_page(width=595, height=842)

            # Page 1: Native Digital Text
            p1 = doc.new_page(width=595, height=842)
            p1.insert_text((50, 100), "This is a native digital forensic document generated by system with high precision.", fontsize=12)

            # Page 2: Mixed (Native Text + Embedded Image)
            p2 = doc.new_page(width=595, height=842)
            p2.insert_text((50, 100), "This page contains native text as well as an embedded raster photo of evidence.", fontsize=12)
            # Create an image pixmap and insert it (large enough to exceed area ratio threshold)
            pix = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, 400, 300), 0)
            pix.clear_with(128)
            p2.insert_image(fitz.Rect(50, 150, 500, 500), pixmap=pix)

            doc.save(pdf_path)
            doc.close()

            # Test classifications
            c0 = classify_pdf_page(pdf_path, 0)
            self.assertEqual(c0["page_type"], "Empty Page")

            c1 = classify_pdf_page(pdf_path, 1)
            self.assertEqual(c1["page_type"], "Native Digital Text")

            c2 = classify_pdf_page(pdf_path, 2)
            self.assertEqual(c2["page_type"], "Mixed Text and Image")
            self.assertTrue(len(c2["image_boxes"]) > 0)


if __name__ == "__main__":
    unittest.main()
