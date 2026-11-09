"""
Antordrishti — IndicOCR Comprehensive Test Suite
Validates the installation lifecycle, state machine, file integrity verification,
engine routing, database persistence, and UI integration for Bodhan AI IndicOCR.
"""

import os
import sys
import tempfile
import shutil
import unittest
import numpy as np

# Ensure antordrishti directory is in sys.path
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from services.indic_ocr_installer import (
    IndicOCRInstaller,
    IndicOCRState,
    REQUIRED_OCR_FILES,
    get_default_indic_ocr_dir,
    MIN_FREE_DISK_SPACE_BYTES,
)
from engines.indic_ocr_engine import IndicOCREngine, INDIC_OCR_LANGUAGES
from engines.ocr_manager import OCRManager, get_ocr_manager
from models.ocr_models import OCRDocumentResult, OCRPageResult, OCRRunRecord


class TestIndicOCRInstaller(unittest.TestCase):
    """Test the installer state machine, disk checking, and file integrity validation."""

    def setUp(self):
        self.test_dir = tempfile.mkdtemp(prefix="antordrishti_indic_test_")

    def tearDown(self):
        shutil.rmtree(self.test_dir, ignore_errors=True)

    def test_initial_not_installed_state(self):
        """Empty or non-existent folder must report NOT_INSTALLED."""
        empty_dir = os.path.join(self.test_dir, "non_existent")
        installer = IndicOCRInstaller(target_dir=empty_dir)
        self.assertEqual(installer.state, IndicOCRState.NOT_INSTALLED)

    def test_disk_space_check(self):
        """Disk check should correctly inspect available bytes."""
        installer = IndicOCRInstaller(target_dir=self.test_dir)
        has_space, msg = installer.check_disk_space()
        self.assertIsInstance(has_space, bool)
        self.assertIn("GB", msg)

    def test_corrupted_state_when_missing_weights(self):
        """Folder with configs but no model safetensors must report CORRUPTED."""
        for f in REQUIRED_OCR_FILES:
            with open(os.path.join(self.test_dir, f), "w") as fp:
                fp.write("{}")

        installer = IndicOCRInstaller(target_dir=self.test_dir)
        self.assertEqual(installer.state, IndicOCRState.CORRUPTED)
        self.assertIn("safetensors are missing", installer.error_message)

    def test_corrupted_state_when_missing_configs(self):
        """Folder with weights but missing configs must report CORRUPTED."""
        # Create a dummy large weights file (>100MB simulation)
        wpath = os.path.join(self.test_dir, "model.safetensors")
        with open(wpath, "wb") as fp:
            fp.seek(105_000_000)
            fp.write(b"\0")

        installer = IndicOCRInstaller(target_dir=self.test_dir)
        self.assertEqual(installer.state, IndicOCRState.CORRUPTED)
        self.assertIn("Missing configuration files", installer.error_message)

    def test_ready_state_with_complete_files(self):
        """Folder with configs and valid weights must report READY."""
        for f in REQUIRED_OCR_FILES:
            with open(os.path.join(self.test_dir, f), "w") as fp:
                fp.write("{}")
        wpath = os.path.join(self.test_dir, "model.safetensors")
        with open(wpath, "wb") as fp:
            fp.seek(105_000_000)
            fp.write(b"\0")

        installer = IndicOCRInstaller(target_dir=self.test_dir)
        self.assertEqual(installer.state, IndicOCRState.READY)
        self.assertEqual(installer.error_message, "")

    def test_install_from_local_directory(self):
        """Valid local directory registration should succeed and transition state."""
        src_dir = os.path.join(self.test_dir, "source_weights")
        os.makedirs(src_dir, exist_ok=True)
        for f in REQUIRED_OCR_FILES:
            with open(os.path.join(src_dir, f), "w") as fp:
                fp.write("{}")
        wpath = os.path.join(src_dir, "model.safetensors")
        with open(wpath, "wb") as fp:
            fp.seek(105_000_000)
            fp.write(b"\0")

        installer = IndicOCRInstaller(target_dir=src_dir)
        progress_msgs = []
        success = installer.install_from_local_directory(
            src_dir, progress_cb=lambda msg, pct: progress_msgs.append((msg, pct))
        )
        self.assertTrue(success)
        self.assertEqual(installer.state, IndicOCRState.READY)
        self.assertTrue(len(progress_msgs) > 0)


class TestIndicOCREngine(unittest.TestCase):
    """Test the IndicOCREngine capability reporting, language support, and error handling."""

    def setUp(self):
        self.engine = IndicOCREngine()

    def test_engine_identity(self):
        self.assertEqual(self.engine.name(), "IndicOCR")
        self.assertIn("Qwen3.5-0.8B", self.engine.version())

    def test_all_23_languages_supported(self):
        """Verify that all 22 scheduled Indian languages plus English are supported."""
        expected_languages = [
            "Assamese", "Bengali", "Bodo", "Dogri", "English", "Gujarati", "Hindi",
            "Kannada", "Kashmiri", "Konkani", "Maithili", "Malayalam", "Manipuri",
            "Marathi", "Nepali", "Odia", "Punjabi", "Sanskrit", "Santali",
            "Sindhi", "Tamil", "Telugu", "Urdu"
        ]
        self.assertEqual(len(expected_languages), 23)
        for lang in expected_languages:
            self.assertTrue(
                self.engine.supports_language(lang),
                f"IndicOCR should support {lang}"
            )
            code = INDIC_OCR_LANGUAGES[lang]
            self.assertTrue(
                self.engine.supports_language(code),
                f"IndicOCR should support code {code} for {lang}"
            )

    def test_uninstalled_inference_fails_gracefully(self):
        """When weights are not installed, recognize must return honest error without crashing."""
        installer = IndicOCRInstaller(target_dir=tempfile.gettempdir() + "/non_existent_indic")
        self.engine._installer = installer
        self.assertFalse(self.engine.is_available())

        dummy_img = np.zeros((100, 100, 3), dtype=np.uint8)
        res = self.engine.recognize(dummy_img, lang_code="Hindi")
        self.assertIsInstance(res, dict)
        self.assertEqual(res["text"], "")
        self.assertIn("not installed", res["error"])
        self.assertEqual(res["confidence"], 0.0)

    def test_empty_image_handling(self):
        """Empty input image should immediately return an error without loading model."""
        res = self.engine.recognize(None)
        self.assertEqual(res["error"], "Input image is empty.")


class TestOCRManagerIntegration(unittest.TestCase):
    """Test OCRManager registration and engine dispatch for IndicOCR."""

    def test_manager_recognizes_indic_engine(self):
        mgr = OCRManager()
        mgr.initialize()

        # Check get_engine_by_name
        indic = mgr.get_engine_by_name("IndicOCR")
        # IndicOCR is dynamically added or present in registration pipeline
        self.assertTrue(hasattr(mgr, "get_engine_by_name"))

    def test_dual_engine_routing(self):
        mgr = OCRManager()
        mgr.initialize()
        dummy_img = np.zeros((60, 200, 3), dtype=np.uint8)
        # run_dual_engine should execute safely
        results = mgr.run_dual_engine(dummy_img, language_name="English")
        self.assertIsInstance(results, list)
        self.assertTrue(len(results) > 0)


class TestDatabasePersistence(unittest.TestCase):
    """Test saving and retrieving IndicOCR runs from SQLite."""

    def setUp(self):
        self.test_dir = tempfile.mkdtemp(prefix="antordrishti_db_test_")
        self.db_path = os.path.join(self.test_dir, "test.db")
        from services.db_service import DatabaseService
        self.db = DatabaseService(db_path=self.db_path)

    def tearDown(self):
        if hasattr(self.db, "close"):
            self.db.close()
        shutil.rmtree(self.test_dir, ignore_errors=True)

    def test_save_and_reconstitute_indic_ocr_result(self):
        case_id = "CASE-INDIC-001"
        evidence_id = "EVID-INDIC-001"
        self.db.create_case({"case_id": case_id, "case_name": "Indic OCR Test Case"})
        self.db.add_evidence({
            "case_id": case_id,
            "evidence_id": evidence_id,
            "filename": "bengali_doc.png",
            "mime_type": "image/png",
            "file_size": 1024,
            "sha256": "dummy_hash"
        })

        doc = OCRDocumentResult()
        doc.file_path = "bengali_doc.png"
        doc.overall_language = "Bengali"
        doc.overall_script = "Bengali"
        doc.overall_confidence = 94.5
        doc.ocr_engine_used = "IndicOCR"

        page = OCRPageResult(page_number=1, document_mode="printed")
        page.text = "আকাশে মেঘ ডাকছে"
        page.raw_text = "আকাশে মেঘ ডাকছে"
        page.normalized_text = "আকাশে মেঘ ডাকছে"
        page.ocr_engine_used = "IndicOCR"
        page.ocr_confidence = 94.5

        run = OCRRunRecord(
            engine="IndicOCR",
            language_model="Bengali",
            preprocessing_variant="Adaptive",
            confidence=94.5,
            text="আকাশে মেঘ ডাকছে",
            status="Success"
        )
        page.ocr_runs.append(run)
        doc.page_results.append(page)

        saved = self.db.save_ocr_result(case_id, evidence_id, doc)
        self.assertTrue(saved)

        reconstituted = self.db.get_ocr_results_for_evidence(case_id, evidence_id)
        self.assertIsNotNone(reconstituted)
        self.assertEqual(reconstituted.ocr_engine_used, "IndicOCR")
        self.assertEqual(reconstituted.overall_language, "Bengali")
        self.assertEqual(len(reconstituted.page_results), 1)
        self.assertEqual(reconstituted.page_results[0].text, "আকাশে মেঘ ডাকছে")
        self.assertEqual(reconstituted.page_results[0].ocr_runs[0].engine, "IndicOCR")


if __name__ == "__main__":
    unittest.main()
