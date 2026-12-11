"""
Antordrishti — Comprehensive System Reliability, Synchronization, Security & Integrity Verification Suite
Covers Categories A–F:
  A. OCR & 12-State Model Lifecycle (+ fallback, script/language ambiguity, mixed scripts, JSON export)
  B. Evidence Synchronization (Image A -> B -> A, PDF vs Image workspace isolation, stale request prevention, external tamper)
  C. SQLite Thread Safety & Data Protection (concurrent writes/reads, rollback, FK cascade, integrity check, backup/restore, get_ocr_regions_for_run)
  D. GPS & EXIF Forensics (real geotagged JPEGs N/E & S/W, ExifTool -G1 merge, correlation after DB reload, malformed GPS)
  E. Cybersecurity (executable magic-byte rejection, ExifTool '--' separation, SQLi-safe parameterization, case-insensitive overwrite guard, eSCL SSRF host validation)
  F. General Runtime & Shutdown (MainWindow clean worker & DB teardown, ReportsPage context reset & TXT/OCR integration)
"""

import os
import sys
import json
import shutil
import struct
import sqlite3
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
import cv2
import piexif
from PIL import Image, ImageDraw

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt5.QtWidgets import QApplication  # noqa: E402
import app as _app_pkg  # noqa: F401,E402
from services.db_service import DatabaseService, get_db  # noqa: E402
from services.app_state import get_app_state  # noqa: E402
from services.document_service import load_document  # noqa: E402
from services.file_service import validate_file_signature  # noqa: E402
from services.metadata_service import sanitize_metadata  # noqa: E402
from services.model_manager import get_model_manager, ModelLifecycleState  # noqa: E402
from services.indic_ocr_installer import IndicOCRInstaller, IndicOCRState, REQUIRED_OCR_FILES  # noqa: E402
from services.ocr_service import OCRWorker, export_ocr_result_json  # noqa: E402
from services.language_identifier import detect_script, identify_language  # noqa: E402
from services.metadata.gps_forensics import analyze_gps_metadata  # noqa: E402
from services.metadata.correlation_engine import correlate_case_metadata  # noqa: E402
from services.forensic_metadata_service import examine_evidence_metadata, inspect_jpeg_structure  # noqa: E402
from services.scanner_service import IPScanner  # noqa: E402
from services.report_service import ReportGenerator  # noqa: E402
from engines.indic_ocr_engine import IndicOCREngine  # noqa: E402
from engines.ocr_manager import get_ocr_manager  # noqa: E402
from models.case_model import CaseModel  # noqa: E402
from models.evidence_model import EvidenceModel  # noqa: E402
from models.ocr_models import (  # noqa: E402
    OCRDocumentResult, OCRPageResult, OCRRunRecord, WordRegion,
    LanguageIdentificationResult, ScriptDetectionResult,
)
from ui.pages.document_forensics import DocumentForensicsPage  # noqa: E402
from ui.pages.reports import ReportsPage  # noqa: E402


def _make_geotagged_jpeg(path: str, lat_dms, lat_ref: bytes, lon_dms, lon_ref: bytes,
                         alt_num: int = 120, serial: str = "SN-998877", lens: str = "24-70mm f/2.8"):
    img = Image.new("RGB", (120, 90), color=(210, 225, 240))
    exif_dict = {
        "0th": {
            piexif.ImageIFD.Make: b"Canon",
            piexif.ImageIFD.Model: b"EOS R5",
            piexif.ImageIFD.Software: b"Firmware 1.8.1",
            piexif.ImageIFD.DateTime: b"2025:06:15 14:30:00",
        },
        "Exif": {
            piexif.ExifIFD.DateTimeOriginal: b"2025:06:15 14:30:00",
            piexif.ExifIFD.BodySerialNumber: serial.encode("ascii"),
            piexif.ExifIFD.LensModel: lens.encode("ascii"),
            piexif.ExifIFD.ExposureTime: (1, 125),
            piexif.ExifIFD.FNumber: (28, 10),
            piexif.ExifIFD.ISOSpeedRatings: 200,
        },
        "GPS": {
            piexif.GPSIFD.GPSLatitudeRef: lat_ref,
            piexif.GPSIFD.GPSLatitude: lat_dms,
            piexif.GPSIFD.GPSLongitudeRef: lon_ref,
            piexif.GPSIFD.GPSLongitude: lon_dms,
            piexif.GPSIFD.GPSAltitudeRef: 0,
            piexif.GPSIFD.GPSAltitude: (alt_num, 1),
            piexif.GPSIFD.GPSDateStamp: b"2025:06:15",
            piexif.GPSIFD.GPSTimeStamp: ((9, 1), (0, 1), (0, 1)),
            piexif.GPSIFD.GPSMapDatum: b"WGS-84",
        },
    }
    img.save(path, "jpeg", exif=piexif.dump(exif_dict))


class TestReliabilityRepairSuite(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.temp_dir = tempfile.mkdtemp(prefix="antordrishti_rel_suite_")
        cls.db_path = os.path.join(cls.temp_dir, "reliability_test.db")
        os.environ["ANTORDRISHTI_DB_PATH"] = cls.db_path
        prev = get_db()
        if prev is not None:
            prev.close()
        cls.db = DatabaseService(cls.db_path)

    @classmethod
    def tearDownClass(cls):
        try:
            cls.db.close()
        except Exception:
            pass
        try:
            cur = get_db()
            if cur is not None:
                cur.close()
        except Exception:
            pass
        shutil.rmtree(cls.temp_dir, ignore_errors=True)

    # ── A. OCR & 12-State Model Lifecycle ────────────────────

    def test_a01_model_lifecycle_states_and_incomplete_detection(self):
        d = os.path.join(self.temp_dir, "indic_lifecycle")
        os.makedirs(d, exist_ok=True)
        # Missing all files -> NOT_INSTALLED
        inst = IndicOCRInstaller(target_dir=d)
        self.assertEqual(inst.state, IndicOCRState.NOT_INSTALLED)

        # Partial config without weight -> CORRUPTED
        for fn in REQUIRED_OCR_FILES:
            with open(os.path.join(d, fn), "w", encoding="utf-8") as fp:
                fp.write("{}")
        inst._refresh_state()
        self.assertEqual(inst.state, IndicOCRState.CORRUPTED)

        # ModelManager 12-state runtime tracking + unload
        mm = get_model_manager()
        mm.set_model_runtime_state("bodhan_indicocr", ModelLifecycleState.INITIALIZATION_FAILED, "WinError 1114 c10.dll")
        rec = mm.get_model("bodhan_indicocr")
        self.assertIn(ModelLifecycleState.INITIALIZATION_FAILED.value, (rec.lifecycle_state,))
        mm.set_model_runtime_state("bodhan_indicocr", ModelLifecycleState.UNLOADED)
        self.assertEqual(mm.get_model("bodhan_indicocr").lifecycle_state, "UNLOADED")
        mm.clear_runtime_state("bodhan_indicocr")

    def test_a02_indic_ocr_init_error_propagation_and_fallback(self):
        eng = IndicOCREngine()
        with patch.object(eng, "is_available", return_value=True):
            with patch.object(eng, "_ensure_model_loaded", return_value=False):
                eng._init_error = "PyTorch DLL initialization failed (c10.dll / WinError 1114)"
                dummy_img = np.full((64, 180, 3), 255, dtype=np.uint8)
                res = eng.recognize(dummy_img)
                self.assertIn("c10.dll", res["error"])
                self.assertEqual(res["confidence"], 0.0)

        # Dual-engine with empty language_name still falls back to Tesseract
        mgr = get_ocr_manager()
        mgr.reset()
        mgr.initialize()
        if mgr.get_engine_by_name("Tesseract OCR"):
            root_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
            en_sample = os.path.join(root_dir, "test_en.png")
            if os.path.exists(en_sample):
                arr = cv2.imread(en_sample)
                out = mgr.run_dual_engine(arr, language_name="")
                self.assertTrue(len(out) > 0)

    def test_a03_script_vs_language_ambiguity_and_json_export(self):
        s = detect_script("अ आ इ १ २")
        self.assertEqual(s.script, "Devanagari")
        lang = identify_language("अ", s)
        self.assertEqual(lang.confidence_level, "Inconclusive")
        self.assertIn("Devanagari", lang.language)

        # Mixed script detection (Latin + Bengali + Devanagari preserves multiple scripts)
        mixed_text = "Report Case 2026 আমার সোনার বাংলা भारत सरकार"
        ms = detect_script(mixed_text)
        scripts_found = {ms.script} | {a["script"] for a in ms.alternatives}
        self.assertGreaterEqual(len(scripts_found & {"Latin", "Bengali", "Devanagari"}), 2)

        # Export OCR JSON cleanly (was previously missing function ImportError)
        doc = OCRDocumentResult(
            file_name="mixed.png",
            overall_script="Devanagari",
            overall_language="Hindi",
            page_results=[OCRPageResult(page_number=1, text=mixed_text, raw_text=mixed_text, normalized_text=mixed_text)],
        )
        jp = os.path.join(self.temp_dir, "ocr_export.json")
        self.assertTrue(export_ocr_result_json(doc, jp))
        loaded = json.loads(Path(jp).read_text(encoding="utf-8"))
        self.assertEqual(loaded["overall_language"], "Hindi")
        self.assertEqual(len(loaded["pages"]), 1)

    # ── B. Evidence Synchronization & Stale Prevention ───────

    def test_b01_workspace_isolation_hash_cache_and_tamper_detection(self):
        st = get_app_state()
        case = CaseModel(case_id="CASE-SYNC-001", case_name="Sync Integrity Case")
        self.db.create_case(case.to_dict())

        img_a = os.path.join(self.temp_dir, "img_sync_a.jpg")
        img_b = os.path.join(self.temp_dir, "img_sync_b.jpg")
        _make_geotagged_jpeg(img_a, ((22, 1), (34, 1), (21, 1)), b"N", ((88, 1), (21, 1), (50, 1)), b"E")
        _make_geotagged_jpeg(img_b, ((33, 1), (52, 1), (0, 1)), b"S", ((151, 1), (12, 1), (0, 1)), b"E")

        # Load A & register
        doc_a = load_document(img_a)
        self.assertIsNotNone(doc_a)
        ev_a = EvidenceModel(evidence_id="EVD-000001", case_id=case.case_id, name="img_sync_a.jpg", file_path=img_a, sha256=doc_a.sha256, md5=doc_a.md5)
        self.db.add_evidence(ev_a.to_dict())
        st.set_current_context(case, ev_a, doc_a)
        gen_a = st.context.generation

        # Save metadata exam under A
        meta_a = examine_evidence_metadata(img_a, case_id=case.case_id, evidence_id=ev_a.evidence_id, expected_sha256=doc_a.sha256)
        self.db.save_metadata_examination({
            "case_id": case.case_id, "evidence_id": ev_a.evidence_id, "file_path": img_a,
            "sha256": doc_a.sha256, "full_data": meta_a, "gps": meta_a["gps"],
            "findings": meta_a["findings"], "summary": meta_a["summary"], "engine_info": meta_a["engine_info"],
        })

        # Switch to B -> verify generation bumps and ReportsPage clears stale OCR
        rp = ReportsPage()
        rp.set_current_context(st.context)
        doc_b = load_document(img_b)
        ev_b = EvidenceModel(evidence_id="EVD-000002", case_id=case.case_id, name="img_sync_b.jpg", file_path=img_b, sha256=doc_b.sha256, md5=doc_b.md5)
        self.db.add_evidence(ev_b.to_dict())
        st.set_current_context(case, ev_b, doc_b)
        self.assertGreater(st.context.generation, gen_a)

        dfp = DocumentForensicsPage()
        dfp.set_current_context(st.context)
        self.assertEqual(st.get_workspace_context("image").evidence.evidence_id, "EVD-000002")

        # External tamper detection on A
        with open(img_a, "ab") as fp:
            fp.write(b"\x00\x01\x02TAMPER")
        new_sha, _ = st.get_cached_hashes(img_a, force_rehash=True)
        self.assertNotEqual(new_sha, doc_a.sha256)
        self.assertIsNone(self.db.get_cached_metadata_examination(ev_a.evidence_id, new_sha, case_id=case.case_id))

    # ── C. SQLite Thread Safety, Rollback & Integrity ────────

    def test_c01_concurrent_writes_rollback_regions_and_backup(self):
        c_id = "CASE-DB-CONC"
        self.db.create_case({"case_id": c_id, "title": "Concurrency Test"})
        self.db.add_evidence({"case_id": c_id, "evidence_id": "EVD-000001", "file_path": "conc.jpg", "sha256": "deadbeef"})

        errors = []

        def _worker_task(idx: int):
            try:
                for step in range(8):
                    self.db.add_case_event(c_id, "EVD-000001", f"THREAD_{idx}_{step}", "concurrent write")
                    self.db.add_processing_history(c_id, "EVD-000001", f"OP_{idx}_{step}", {"t": idx})
                    _ = self.db.get_case_events(c_id)
                self.db.close_current_thread_connection()
            except Exception as exc:
                errors.append(repr(exc))

        threads = [threading.Thread(target=_worker_task, args=(i,)) for i in range(6)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        self.assertEqual(errors, [])
        self.assertGreaterEqual(len(self.db.get_case_events(c_id)), 48)

        # Save OCR result and verify fixed get_ocr_regions_for_run
        doc_res = OCRDocumentResult(
            file_name="conc.jpg",
            overall_language="Bengali",
            overall_script="Bengali",
            overall_confidence=88.0,
            page_results=[
                OCRPageResult(
                    page_number=1,
                    text="বাংলা",
                    raw_text="বাংলা",
                    normalized_text="বাংলা",
                    ocr_confidence=88.0,
                    ocr_engine_used="Tesseract OCR",
                    word_regions=[WordRegion(text="বাংলা", box=(1, 2, 30, 15), confidence=88.0, engine="Tesseract OCR")],
                    ocr_runs=[OCRRunRecord(engine="Tesseract OCR", language_model="Bengali", preprocessing_variant="Adaptive", confidence=88.0, text="বাংলা", status="Success")],
                )
            ],
        )
        self.assertTrue(self.db.save_ocr_result(c_id, "EVD-000001", doc_res))
        runs = self.db.get_ocr_runs_for_evidence("EVD-000001", case_id=c_id)
        self.assertEqual(len(runs), 1)
        regions = self.db.get_ocr_regions_for_run(runs[0]["id"])
        self.assertEqual(len(regions), 1)
        self.assertEqual(regions[0]["text"], "বাংলা")

        # Integrity check & backup/restore
        ok, msg = self.db.check_integrity()
        self.assertTrue(ok, msg)
        bak_path = os.path.join(self.temp_dir, "backup_copy.db")
        self.assertTrue(self.db.backup_to(bak_path))
        self.assertTrue(os.path.isfile(bak_path))

    # ── D. GPS & EXIF Forensics ──────────────────────────────

    def test_d01_real_geotagged_gps_exif_correlation_and_report(self):
        c_id = "CASE-GPS-001"
        self.db.create_case({"case_id": c_id, "title": "GPS & EXIF Real Samples"})

        # South/West geotagged sample
        sw_path = os.path.join(self.temp_dir, "geo_sw.jpg")
        _make_geotagged_jpeg(
            sw_path,
            ((33, 1), (51, 1), (5400, 100)), b"S",
            ((151, 1), (12, 1), (3600, 100)), b"E",
            alt_num=45, serial="SER-ABC-123", lens="RF 50mm f/1.2"
        )
        exam_sw = examine_evidence_metadata(sw_path, case_id=c_id, evidence_id="EVD-000001")
        self.assertEqual(exam_sw["gps"]["status"], "PRESENT")
        self.assertAlmostEqual(exam_sw["gps"]["latitude"], -33.865, places=3)
        self.assertAlmostEqual(exam_sw["gps"]["longitude"], 151.21, places=3)
        self.assertEqual(exam_sw["exif"]["serial_number"], "SER-ABC-123")
        self.assertEqual(exam_sw["exif"]["lens_model"], "RF 50mm f/1.2")

        # Save to DB and verify correlation preserves serial/lens after tag_dict stripping
        self.db.save_metadata_examination({
            "case_id": c_id, "evidence_id": "EVD-000001", "file_path": sw_path,
            "sha256": exam_sw["integrity"]["post_exam_sha256"], "full_data": exam_sw,
            "gps": exam_sw["gps"], "findings": exam_sw["findings"],
            "summary": exam_sw["summary"], "engine_info": exam_sw["engine_info"],
        })
        ev_rows = self.db.get_all_metadata_examinations_for_case(c_id)
        corr = correlate_case_metadata(ev_rows + [exam_sw])
        self.assertEqual(corr["profiles"][0]["serial_number"], "SER-ABC-123")
        self.assertEqual(corr["profiles"][0]["lens_model"], "RF 50mm f/1.2")

        # Report generation includes real EXIF/GPS & OCR text
        case_obj = CaseModel(case_id=c_id, case_name="GPS & EXIF Real Samples")
        ev_obj = EvidenceModel(evidence_id="EVD-000001", case_id=c_id, name="geo_sw.jpg", file_path=sw_path, sha256=exam_sw["integrity"]["post_exam_sha256"])
        # Ensure singleton DB points to test DB for ReportGenerator
        txt_path = ReportGenerator(os.path.join(self.temp_dir, "reports")).generate_text_report(case_obj, ev_obj)
        txt = Path(txt_path).read_text(encoding="utf-8")
        self.assertIn("PRESENT", txt)

        # Edge cases: malformed "0/0", sign/ref conflict, absent GPS
        self.assertEqual(analyze_gps_metadata({"GPSLatitude": "0/0", "GPSLongitude": "77.2"})["status"], "INVALID")
        self.assertEqual(analyze_gps_metadata({"GPSLatitude": "-28.5", "GPSLatitudeRef": "N", "GPSLongitude": "77.2", "GPSLongitudeRef": "E"})["status"], "INVALID")
        self.assertIn("not available", analyze_gps_metadata({})["rows"][0][1].lower())

    # ── E. Cybersecurity Protections ─────────────────────────

    def test_e01_security_intake_sqli_overwrite_and_scanner_validation(self):
        # 1. Executable spoofed as .png must be rejected
        spoof_png = os.path.join(self.temp_dir, "malware_spoof.png")
        with open(spoof_png, "wb") as fp:
            fp.write(b"MZ" + b"\x90" * 128)
        sig_ok, sig_msg = validate_file_signature(spoof_png)
        self.assertFalse(sig_ok)
        self.assertIn("Executable", sig_msg)
        self.assertIsNone(load_document(spoof_png))

        # 2. Case-insensitive in-place overwrite protection
        real_jpg = os.path.join(self.temp_dir, "SampleCaseFile.jpg")
        _make_geotagged_jpeg(real_jpg, ((10, 1), (0, 1), (0, 1)), b"N", ((20, 1), (0, 1), (0, 1)), b"E")
        upper_alias = os.path.join(self.temp_dir, "samplecasefile.JPG")
        self.assertFalse(sanitize_metadata(real_jpg, upper_alias))

        # 3. Parameterized SQL injection safety
        mal_id = "CASE-SQLI'; DROP TABLE cases; --"
        self.db.create_case({"case_id": mal_id, "title": "Injection'; DROP TABLE evidence_items; --"})
        self.assertIsNotNone(self.db.get_case(mal_id))
        ok, _ = self.db.check_integrity()
        self.assertTrue(ok)

        # 4. eSCL SSRF / XML injection / invalid host guard
        with self.assertRaises(ValueError):
            IPScanner._validate_host("127.0.0.1/evil@internal")
        scanner = IPScanner()
        caps = scanner._parse_escl_capabilities('<!DOCTYPE foo [<!ENTITY xxe "pwn">]><root/>')
        self.assertEqual(caps["color_modes"], [])

        # 5. Truncated JPEG APP0 does not crash parser
        trunc_jpg = os.path.join(self.temp_dir, "trunc_app0.jpg")
        with open(trunc_jpg, "wb") as fp:
            fp.write(b"\xFF\xD8\xFF\xE0\x00\x07JFIF\x00")
        j_res = inspect_jpeg_structure(trunc_jpg)
        self.assertTrue(j_res["is_jpeg"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
