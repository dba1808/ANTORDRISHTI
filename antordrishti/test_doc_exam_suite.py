"""
Antordrishti — Comprehensive Verification Suite for Document Examination Engine & UI
Tests Track A (Digital PDF tampering: size shift, font mix, baseline jitter, white-out occlusion,
hidden text), Track B (Raster CV: cloned signatures, digital stamp vs wet ink, FFT/noise, writer/handwriting),
encrypted PDF safety, async DocumentExaminationWidget, and DocumentForensicsPage Findings bridge.
"""

import os
import sys
import tempfile
import unittest

import numpy as np
import cv2
import fitz
from PIL import Image, ImageDraw

from PyQt5.QtWidgets import QApplication
from PyQt5.QtCore import QCoreApplication, QEventLoop, QTimer

APP = QApplication.instance() or QApplication(sys.argv)

from services.db_service import DatabaseService
import services.db_service as db_mod
from core.forensics.doc_exam_engine import DocumentExaminationEngine, HAS_FITZ
from ui.widgets.doc_exam_widget import DocumentExaminationWidget
from ui.pages.document_forensics import DocumentForensicsPage
from models.case_model import CaseModel
from models.evidence_model import EvidenceModel
from models.document_model import DocumentModel
from services.app_state import CurrentDocumentContext


class TestDocumentExaminationSuite(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmpdir = tempfile.TemporaryDirectory()
        cls.tmp = cls.tmpdir.name

        cls.db_path = os.path.join(cls.tmp, "doc_exam_test.db")
        cls._orig_singleton = db_mod._instance
        cls.db = DatabaseService(cls.db_path)
        db_mod._instance = cls.db

        # 1. Tampered Digital PDF (Track A + Hybrid)
        cls.pdf_tampered = os.path.join(cls.tmp, "tampered_contract.pdf")
        doc = fitz.open()
        p1 = doc.new_page(width=595, height=842)
        # Normal lines (Helvetica 11.0 pt)
        for idx, txt in enumerate([
            "INVOICE REFERENCE: INV-2026-0891",
            "ISSUED TO: ACME ENTERPRISES LTD.",
            "DATE OF ISSUE: 14 MARCH 2026",
        ]):
            p1.insert_text((72, 100 + idx * 24), txt, fontname="helv", fontsize=11.0, color=(0, 0, 0))

        # Tampered line: subtle 0.6pt size shift + mixed Courier font + vertical baseline jump (+3.5 pt)
        p1.insert_text((72, 180), "TOTAL PAYABLE AMOUNT: $", fontname="helv", fontsize=11.0, color=(0, 0, 0))
        p1.insert_text((212, 183.5), "9,450.00", fontname="cour", fontsize=11.7, color=(0, 0, 0))

        # White-out occlusion over real text
        p1.insert_text((72, 240), "ORIGINAL CLAUSE SUPPRESSED", fontname="helv", fontsize=11.0, color=(0, 0, 0))
        p1.draw_rect(fitz.Rect(70, 226, 260, 246), color=(1, 1, 1), fill=(1, 1, 1))

        # Hidden tiny text + White-on-white hidden text
        p1.insert_text((72, 280), "HIDDEN_AUDIT_TAG", fontname="helv", fontsize=0.5, color=(0, 0, 0))
        p1.insert_text((72, 300), "INVISIBLE_WHITE_TEXT", fontname="helv", fontsize=10.0, color=(1, 1, 1))

        # Add a crisp digital red circular stamp PNG into PDF page 1
        stamp_arr = np.full((120, 120, 3), 255, dtype=np.uint8)
        cv2.circle(stamp_arr, (60, 60), 48, (30, 30, 210), 6)
        cv2.circle(stamp_arr, (60, 60), 34, (30, 30, 210), 2)
        stamp_path = os.path.join(cls.tmp, "digital_stamp.png")
        cv2.imwrite(stamp_path, stamp_arr)
        p1.insert_image(fitz.Rect(380, 420, 500, 540), filename=stamp_path)

        # Page 2 for multi-page inspection
        p2 = doc.new_page(width=595, height=842)
        p2.insert_text((72, 100), "ANNEXURE PAGE TWO - VERIFIED SCHEDULE", fontname="helv", fontsize=11.0, color=(0, 0, 0))
        doc.save(cls.pdf_tampered)
        doc.close()

        # 2. Password-Protected PDF (must fail gracefully without crashing)
        cls.pdf_encrypted = os.path.join(cls.tmp, "encrypted.pdf")
        edoc = fitz.open()
        ep = edoc.new_page()
        ep.insert_text((72, 72), "SECRET")
        edoc.save(
            cls.pdf_encrypted,
            encryption=fitz.PDF_ENCRYPT_AES_256,
            owner_pw="owner123",
            user_pw="user123",
        )
        edoc.close()

        # 3. Raster Image with Cloned Signature Pair (identical pixel patch >96% NCC) + Text lines
        img = np.full((700, 900, 3), 248, dtype=np.uint8)
        pil_im = Image.fromarray(img, mode="RGB")
        draw = ImageDraw.Draw(pil_im)
        for r in range(60, 260, 32):
            draw.rectangle([70, r, 780, r + 10], fill=(30, 35, 42))

        # Create crisp synthetic cursive signature motif and paste twice identically (clone!)
        sig_patch = np.full((90, 220, 3), 248, dtype=np.uint8)
        pts = np.array([[20, 60], [50, 20], [80, 65], [115, 25], [145, 70], [180, 35], [205, 55]], dtype=np.int32)
        cv2.polylines(sig_patch, [pts], False, (20, 40, 140), 3, cv2.LINE_AA)
        cv2.ellipse(sig_patch, (100, 48), (45, 18), -12, 0, 290, (20, 40, 140), 2, cv2.LINE_AA)

        img_np = np.array(pil_im, dtype=np.uint8)
        img_np[450:540, 110:330] = sig_patch
        img_np[450:540, 520:740] = sig_patch  # Exact digital clone!

        # Crisp digital red stamp
        cv2.circle(img_np, (430, 360), 50, (210, 30, 30), 6)
        cv2.circle(img_np, (430, 360), 34, (210, 30, 30), 2)

        cls.img_cloned = os.path.join(cls.tmp, "cloned_sig_stamp.png")
        Image.fromarray(img_np, mode="RGB").save(cls.img_cloned)

    @classmethod
    def tearDownClass(cls):
        db_mod._instance = cls._orig_singleton
        cls.db.close()
        cls.tmpdir.cleanup()

    def test_01_track_a_tampered_pdf_all_7_modules(self):
        """Assert Track A + Hybrid detects typography tampering, white-out occlusion, hidden text & digital stamp."""
        engine = DocumentExaminationEngine(dpi=200, max_pages=4)
        report = engine.run_all_modules(self.pdf_tampered, evidence_id="EVD-PDF-1", case_id="CASE-1")

        self.assertEqual(len(report.results), 7)
        self.assertGreater(report.total_anomalies, 0)
        self.assertEqual(report.overall_verdict, "Tampering Indicators Detected")

        typo = report.results["typography"]
        typo_metrics = {a["metric"] for a in typo.anomalies}
        self.assertTrue(
            {"Font Family", "Font Size", "Baseline Consistency"} & typo_metrics,
            f"Expected typographic tampering anomaly, got {typo_metrics}",
        )

        layout = report.results["text_layout"]
        layout_metrics = {a["metric"] for a in layout.anomalies}
        self.assertIn("Z-Order Occlusion & White-Out Detection", layout_metrics)
        self.assertIn("Hidden / Off-Canvas / Zero-Size Text", layout_metrics)

        stamp = report.results["stamp_seal"]
        self.assertTrue(any(m["key"].startswith("Chromatic Ink") for m in stamp.metrics))

    def test_02_track_b_cloned_signature_and_digital_stamp_image(self):
        """Assert Track B routes raster image without PDF errors and catches cloned signature (>96%)."""
        engine = DocumentExaminationEngine(dpi=300)
        report = engine.run_all_modules(self.img_cloned, evidence_id="EVD-IMG-1", case_id="CASE-1")

        self.assertFalse(report.is_pdf)
        self.assertEqual(len(report.results), 7)

        sig = report.results["signature"]
        sig_metrics = {a["metric"] for a in sig.anomalies}
        self.assertIn("Digital Copy-Paste / Duplicate Check", sig_metrics)

        stamp = report.results["stamp_seal"]
        self.assertEqual(stamp.status, "Anomaly Detected")

    def test_03_encrypted_pdf_graceful_handling(self):
        """Encrypted PDFs must return honest Inconclusive/error without crashing."""
        engine = DocumentExaminationEngine()
        report = engine.run_all_modules(self.pdf_encrypted, evidence_id="EVD-ENC", case_id="CASE-1")
        self.assertEqual(report.overall_verdict, "Inconclusive")
        self.assertTrue("encrypted" in report.error_message.lower() or "password" in report.error_message.lower())

    def test_04_widget_and_page_findings_bridge(self):
        """Test DocumentForensicsPage + async DocumentExaminationWidget + anomaly selection + Push to Findings."""
        page = DocumentForensicsPage()
        page.resize(1366, 800)

        case = CaseModel(case_id="CASE-2026-999", title="Exam Verification Case", examiner_name="Examiner")
        ev = EvidenceModel(evidence_id="EVD-999", case_id=case.case_id, name="tampered_contract.pdf", file_path=self.pdf_tampered, sha256="deadbeef12345678")
        doc = DocumentModel(file_path=self.pdf_tampered, file_name="tampered_contract.pdf", file_type="PDF", sha256="deadbeef12345678", page_count=2)
        ctx = CurrentDocumentContext(case=case, evidence=ev, document=doc)

        page.set_current_context(ctx)
        w: DocumentExaminationWidget = page._doc_exam_widget

        loop = QEventLoop()
        w.examination_completed.connect(loop.quit)
        w.run_all_modules()
        if w._active_worker and w._active_worker.isRunning():
            QTimer.singleShot(20000, loop.quit)
            loop.exec_()
        QCoreApplication.processEvents()

        self.assertEqual(w._lbl_verdict_pill.text(), "Tampering Indicators Detected")
        # Select first anomaly in Text Layout pane & push to Findings
        layout_pane = w._tab_panes["text_layout"]
        self.assertGreater(layout_pane._anom_table.rowCount(), 0)
        layout_pane._anom_table.selectRow(0)
        QCoreApplication.processEvents()
        self.assertTrue(layout_pane._btn_send_anomaly.isEnabled())

        before_findings = len(page._pdf_workspace._findings_panel._findings)
        layout_pane._on_send_selected_anomaly()
        QCoreApplication.processEvents()
        after_findings = len(page._pdf_workspace._findings_panel._findings)
        self.assertEqual(after_findings, before_findings + 1)

        page.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
