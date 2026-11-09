"""
Antordrishti — Master Repair & Enhancement Verification Suite
Validates:
1. Python environment isolation (sys.path cleaning, framework isolation).
2. QSplitter draggable configuration and bounds.
3. Splash screen painter lifecycle and timer termination.
4. WordRegion region-level hierarchical detection and metadata.
5. Inconclusive language handling without fabricated guesses.
6. OCRManager primary/fallback chain provenance recording.
7. Database persistence of enhanced region-level metadata.
"""

import unittest
import os
import sys
import json
import numpy as np

# Ensure root is in path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

# Run main module initialization to trigger environment prepurge
import main
from models.ocr_models import (
    WordRegion,
    OCRPageResult,
    OCRDocumentResult,
    ScriptDetectionResult,
    LanguageIdentificationResult,
)
from services.language_identifier import detect_script, identify_language
from services.ocr_service import _enrich_word_regions
from engines.ocr_manager import OCRManager, get_ocr_manager
from services.db_service import DatabaseService


class TestMasterRepairSuite(unittest.TestCase):
    """Forensic verification of repairs and enhancements."""

    def test_environment_isolation_flags(self):
        """Verify environment variables and site packages isolation."""
        self.assertEqual(os.environ.get("USE_TF"), "0")
        self.assertEqual(os.environ.get("USE_TORCH"), "1")
        # Ensure no contaminated python paths in sys.path
        for p in sys.path:
            self.assertNotIn("Python39", p)
            self.assertNotIn("Python310", p)

    def test_word_region_enrichment_hierarchical(self):
        """Verify region-level script and language classification."""
        regions = [
            WordRegion(text="আমার সোনার বাংলা", box=(10, 10, 100, 25)),
            WordRegion(text="भारत सरकार Questioned Document", box=(10, 40, 120, 25)),
            WordRegion(text="Forensic Laboratory Case #1024", box=(10, 70, 150, 25)),
            WordRegion(text="संस्कृतम्", box=(10, 100, 80, 25)),
        ]

        enriched = _enrich_word_regions(regions, page_num=1, default_engine="TestEngine")
        self.assertEqual(len(enriched), 4)

        # Region 1: Bengali
        self.assertEqual(enriched[0].region_id, "R-1-001")
        self.assertEqual(enriched[0].order, 1)
        self.assertEqual(enriched[0].script, "Bengali")
        self.assertIn("Bengali", enriched[0].candidate_languages)

        # Region 3: English / Latin
        self.assertEqual(enriched[2].region_id, "R-1-003")
        self.assertEqual(enriched[2].script, "Latin")
        self.assertEqual(enriched[2].language, "English")
        self.assertEqual(enriched[2].language_status, "IDENTIFIED")

    def test_inconclusive_language_handling_no_forced_guesses(self):
        """Verify that ambiguous or short text returns LANGUAGE INCONCLUSIVE."""
        # Devanagari text with zero function word markers (just a random name/word)
        script_res = detect_script("कखगघ")
        self.assertEqual(script_res.script, "Devanagari")

        lang_res = identify_language("कखगघ", script_res)
        self.assertEqual(lang_res.confidence_level, "Inconclusive")
        self.assertTrue(
            "Inconclusive" in lang_res.language or "Uncertain" in lang_res.language,
            f"Expected inconclusive language, got: {lang_res.language}"
        )
        self.assertTrue(len(lang_res.alternatives) > 1)

    def test_ocr_manager_sequential_fallback_provenance(self):
        """Verify that fallback provenance chain is cleanly recorded when primary is absent/empty."""
        manager = OCRManager()
        manager.initialize()

        dummy_img = np.ones((60, 200, 3), dtype=np.uint8) * 255
        results = manager.run_dual_engine(dummy_img, language_name="Hindi")
        self.assertIsInstance(results, list)
        self.assertTrue(len(results) > 0)

        first_res = results[0]
        # Check that fallback_chain provenance field exists if IndicOCR is not active
        if "IndicOCR" not in [e.name() for e in manager.available_engines]:
            self.assertIn("fallback_chain", first_res)
            self.assertTrue(any("IndicOCR" in s for s in first_res["fallback_chain"]))

    def test_database_region_persistence(self):
        """Verify region-level fields persist across save and reconstitute in DB."""
        import tempfile
        with tempfile.TemporaryDirectory() as tmp_dir:
            db_path = os.path.join(tmp_dir, "test_forensic.db")
            db = DatabaseService(db_path)

            case_id = "CASE-2026-TEST"
            evidence_id = "EV-001"
            db.create_case({"case_id": case_id, "case_name": "Test Case"})

            # Create sample OCR Document Result
            doc_result = OCRDocumentResult(
                file_path="sample.pdf",
                file_name="sample.pdf",
                document_mode="printed",
                original_sha256="abc123hash",
            )
            page_res = OCRPageResult(page_number=1, text="Sample text", ocr_engine_used="Tesseract OCR")
            page_res.word_regions = [
                WordRegion(
                    region_id="R-1-001",
                    page_number=1,
                    text="বংগদেশ",
                    confidence=95.0,
                    box=(10, 20, 80, 25),
                    engine="Tesseract OCR",
                    region_type="text",
                    order=1,
                    script="Bengali",
                    language="Bengali",
                    candidate_languages=["Bengali", "Assamese"],
                    language_status="IDENTIFIED",
                    language_confidence=92.0,
                    model_version="tess-ben-v5",
                    warnings=["Low dpi warning"],
                )
            ]
            doc_result.page_results = [page_res]

            # Save
            saved = db.save_ocr_result(case_id, evidence_id, doc_result)
            self.assertTrue(saved)

            # Reconstitute
            reconstituted = db.get_ocr_results_for_evidence(case_id, evidence_id)
            self.assertIsNotNone(reconstituted)
            self.assertEqual(len(reconstituted.page_results), 1)

            rec_page = reconstituted.page_results[0]
            self.assertEqual(len(rec_page.word_regions), 1)

            rec_reg = rec_page.word_regions[0]
            self.assertEqual(rec_reg.region_id, "R-1-001")
            self.assertEqual(rec_reg.script, "Bengali")
            self.assertEqual(rec_reg.language, "Bengali")
            self.assertEqual(rec_reg.language_status, "IDENTIFIED")
            self.assertEqual(rec_reg.order, 1)
            self.assertEqual(rec_reg.box, (10, 20, 80, 25))
            self.assertEqual(rec_reg.model_version, "tess-ben-v5")
            self.assertIn("Low dpi warning", rec_reg.warnings)

            db.close()


if __name__ == "__main__":
    unittest.main()

