"""
Antordrishti — Comprehensive Verification & Benchmark Suite for Copy-Move Forgery Detection (SIFT)
Covers controlled synthetic benchmarks (authentic, translated, rotated, scaled, JPEG, noisy, blurred,
repeated motif, low-texture, corrupted), ground-truth mask Precision/Recall/F1/IoU/Dice/FPR,
cancellation, evidence immutability, navigation drawer & disabled Coming Soon items,
async GUI worker, PDF page/embedded-image routing, Image/PDF history isolation, DB & Report integration.
"""

import hashlib
import os
import sys
import tempfile
import unittest

import cv2
import fitz
import numpy as np
from PyQt5.QtCore import QCoreApplication, QEventLoop, QTimer
from PyQt5.QtWidgets import QApplication

APP = QApplication.instance() or QApplication(sys.argv)

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from app.constants import NavPage
from core.forensics.copy_move_sift import (
    SiftCopyMoveConfig,
    check_sift_availability,
    run_sift_copy_move_detection,
)
from models.case_model import CaseModel
from models.document_model import DocumentModel
from models.evidence_model import EvidenceModel
from services.app_state import CurrentDocumentContext
from services.db_service import DatabaseService
import services.db_service as db_mod
from services.report_service import ReportGenerator
from ui.main_window import MainWindow
from ui.navigation.navigation_panel import NavigationPanel
from ui.pages.copy_move_sift_page import CopyMoveSiftPage


def _mask_metrics(pred_mask: np.ndarray, gt_mask: np.ndarray) -> dict:
    pred = pred_mask > 0
    gt = gt_mask > 0
    tp = int(np.logical_and(pred, gt).sum())
    fp = int(np.logical_and(pred, ~gt).sum())
    fn = int(np.logical_and(~pred, gt).sum())
    tn = int(np.logical_and(~pred, ~gt).sum())

    precision = tp / float(tp + fp) if (tp + fp) > 0 else 0.0
    recall = tp / float(tp + fn) if (tp + fn) > 0 else 0.0
    f1 = (2 * precision * recall / (precision + recall)) if (precision + recall) > 0 else 0.0
    iou = tp / float(tp + fp + fn) if (tp + fp + fn) > 0 else 0.0
    dice = (2 * tp) / float(2 * tp + fp + fn) if (2 * tp + fp + fn) > 0 else 0.0
    fpr = fp / float(fp + tn) if (fp + tn) > 0 else 0.0
    return {
        "precision": round(precision, 4),
        "recall": round(recall, 4),
        "f1": round(f1, 4),
        "iou": round(iou, 4),
        "dice": round(dice, 4),
        "fpr": round(fpr, 4),
    }


def _sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


class TestCopyMoveSiftSuite(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmpdir = tempfile.TemporaryDirectory()
        cls.tmp = cls.tmpdir.name
        cls.db_path = os.path.join(cls.tmp, "cm_sift_test.db")
        cls._orig_singleton = db_mod._instance
        cls.db = DatabaseService(cls.db_path)
        db_mod._instance = cls.db

        # Build controlled base canvas with rich varied local features
        rng = np.random.default_rng(42)
        base = np.full((600, 800, 3), 235, dtype=np.uint8)
        for i in range(90):
            x, y = int(rng.integers(40, 760)), int(rng.integers(40, 560))
            r = int(rng.integers(12, 42))
            col = (int(rng.integers(30, 180)), int(rng.integers(30, 180)), int(rng.integers(30, 180)))
            cv2.circle(base, (x, y), r, col, 2)
            cv2.putText(base, f"F{i}", (x - 10, y + 5), cv2.FONT_HERSHEY_SIMPLEX, 0.45, col, 1)
        cls.base_authentic = base
        cls.patch = base[60:220, 60:220].copy()

        # Translated forged image + ground truth mask
        cls.img_translated = base.copy()
        cls.img_translated[320:480, 480:640] = cls.patch
        cls.gt_translated = np.zeros((600, 800), dtype=np.uint8)
        cls.gt_translated[60:220, 60:220] = 255
        cls.gt_translated[320:480, 480:640] = 255

        cls.translated_path = os.path.join(cls.tmp, "forged_translated.png")
        cv2.imwrite(cls.translated_path, cls.img_translated)

        cls.authentic_path = os.path.join(cls.tmp, "authentic_doc.png")
        cv2.imwrite(cls.authentic_path, cls.base_authentic)

        cls.corrupt_path = os.path.join(cls.tmp, "corrupt_image.jpg")
        with open(cls.corrupt_path, "wb") as f:
            f.write(b"NOT_A_VALID_JPEG_STREAM")

        # Synthetic PDF containing the translated copy-move page rendered as raster image
        cls.pdf_path = os.path.join(cls.tmp, "forged_doc.pdf")
        pdoc = fitz.open()
        page = pdoc.new_page(width=595, height=450)
        page.insert_image(fitz.Rect(20, 20, 575, 430), filename=cls.translated_path)
        pdoc.save(cls.pdf_path)
        pdoc.close()

    @classmethod
    def tearDownClass(cls):
        db_mod._instance = cls._orig_singleton
        cls.db.close()
        cls.tmpdir.cleanup()

    def test_01_sift_availability_and_benchmark_matrix(self):
        """Test OpenCV SIFT availability and all 10 controlled benchmark scenarios."""
        ok, msg = check_sift_availability()
        self.assertTrue(ok, msg)

        # 1. Authentic
        r_auth = run_sift_copy_move_detection(file_path=self.authentic_path)
        self.assertFalse(r_auth.has_indicators, f"Unexpected FP on authentic image: {r_auth.verified_inlier_count}")
        self.assertEqual(r_auth.status, "No sufficiently consistent copy-move matches identified")

        # 2. Translated + ground-truth localization metrics
        pre_hash = _sha256_file(self.translated_path)
        r_trans = run_sift_copy_move_detection(file_path=self.translated_path)
        post_hash = _sha256_file(self.translated_path)
        self.assertEqual(pre_hash, post_hash, "Source evidence file must remain immutable!")
        self.assertTrue(r_trans.has_indicators)
        self.assertGreaterEqual(r_trans.verified_inlier_count, 20)
        self.assertGreaterEqual(r_trans.candidate_region_count, 1)
        m = _mask_metrics(r_trans.candidate_mask, self.gt_translated)
        print(f"\n[BENCHMARK Translated] {m} | time={r_trans.processing_time_sec:.3f}s")
        self.assertGreater(m["precision"], 0.65)
        self.assertGreater(m["iou"], 0.45)

        # 3. Rotated (25 deg)
        rot_img = self.base_authentic.copy()
        M = cv2.getRotationMatrix2D((80, 80), 25, 1.0)
        rot_patch = cv2.warpAffine(self.patch, M, (160, 160), borderMode=cv2.BORDER_REFLECT)
        rot_img[320:480, 480:640] = rot_patch
        r_rot = run_sift_copy_move_detection(bgr_image=rot_img)
        self.assertTrue(r_rot.has_indicators)
        self.assertGreaterEqual(r_rot.verified_inlier_count, 15)

        # 4. Scaled (1.25x)
        sc_img = self.base_authentic.copy()
        sc_patch = cv2.resize(self.patch, (200, 200), interpolation=cv2.INTER_CUBIC)
        sc_img[300:500, 460:660] = sc_patch
        r_sc = run_sift_copy_move_detection(bgr_image=sc_img)
        self.assertTrue(r_sc.has_indicators)
        self.assertGreaterEqual(r_sc.verified_inlier_count, 15)

        # 5. JPEG compression (Q=75)
        jpg_path = os.path.join(self.tmp, "forged_q75.jpg")
        cv2.imwrite(jpg_path, self.img_translated, [cv2.IMWRITE_JPEG_QUALITY, 75])
        r_jpg = run_sift_copy_move_detection(file_path=jpg_path)
        self.assertTrue(r_jpg.has_indicators)

        # 6. Noisy copy-move
        rng = np.random.default_rng(7)
        noisy = np.clip(self.img_translated.astype(np.int16) + rng.normal(0, 8, self.img_translated.shape).astype(np.int16), 0, 255).astype(np.uint8)
        r_noisy = run_sift_copy_move_detection(bgr_image=noisy)
        self.assertTrue(r_noisy.has_indicators)

        # 7. Blurred copy-move
        blur_img = self.base_authentic.copy()
        blur_img[320:480, 480:640] = cv2.GaussianBlur(self.patch, (5, 5), 1.2)
        r_blur = run_sift_copy_move_detection(bgr_image=blur_img)
        self.assertTrue(r_blur.has_indicators)

        # 8. Naturally repeated identical patterns (honest SIFT limitation observation — never crashes)
        rep = np.full((400, 600, 3), 245, dtype=np.uint8)
        tile = self.patch[:90, :90].copy()
        rep[40:130, 50:140] = tile
        rep[40:130, 260:350] = tile
        r_rep = run_sift_copy_move_detection(bgr_image=rep)
        self.assertIn(r_rep.status, {
            "Potential copy-move indicators identified",
            "No sufficiently consistent copy-move matches identified",
        })

        # 9. Blank / insufficient keypoints
        blank = np.full((300, 300, 3), 240, dtype=np.uint8)
        r_blank = run_sift_copy_move_detection(bgr_image=blank)
        self.assertEqual(r_blank.status, "Inconclusive due to insufficient features")
        self.assertFalse(r_blank.has_indicators)

        # 10. Corrupted image
        r_err = run_sift_copy_move_detection(file_path=self.corrupt_path)
        self.assertIn("failed", r_err.status.lower())
        self.assertTrue(bool(r_err.error_message))

        # Cancellation
        r_can = run_sift_copy_move_detection(file_path=self.translated_path, cancel_check=lambda: True)
        self.assertTrue(r_can.cancelled)

    def test_02_navigation_drawer_and_technique_states(self):
        """Verify Forgery Analysis -> Copy-Move drawer, smooth toggle, and only SIFT enabled."""
        nav = NavigationPanel()
        self.assertIn(NavPage.COPY_MOVE_SIFT.value, nav._buttons)
        self.assertTrue(nav._cm_toggle.isChecked())

        # Expand / collapse toggle
        nav._cm_toggle.click()
        self.assertFalse(nav._cm_toggle.isChecked())
        nav._cm_toggle.click()
        self.assertTrue(nav._cm_toggle.isChecked())

        # Check technique list: index 0 SIFT enabled, indices 1..4 disabled (Coming Soon)
        model = nav._cm_tech_combo.model()
        self.assertEqual(model.rowCount(), 5)
        self.assertTrue(model.item(0).isEnabled())
        self.assertIn("SIFT", model.item(0).text())
        for idx in range(1, 5):
            self.assertFalse(model.item(idx).isEnabled(), f"Technique {idx} must be disabled!")
            self.assertIn("COMING SOON", model.item(idx).text())

        # Visible in both Image and PDF workspace modes
        nav.set_module_mode("image")
        self.assertFalse(nav._buttons[NavPage.COPY_MOVE_SIFT.value].isHidden())
        nav.set_module_mode("pdf")
        self.assertFalse(nav._buttons[NavPage.COPY_MOVE_SIFT.value].isHidden())

    def test_03_async_ui_db_persistence_pdf_isolation_and_reports(self):
        """Test CopyMoveSiftPage worker, SQLite persistence, PDF target selection, separation, & reports."""
        case = CaseModel(case_id="CASE-CM-2026-001", case_name="Copy-Move Verification", title="Copy-Move Verification")
        self.db.create_case(case.to_dict())

        ev_img = EvidenceModel(
            evidence_id="EVD-CM-IMG-1",
            case_id=case.case_id,
            name="forged_translated.png",
            file_path=self.translated_path,
            file_type="PNG",
            sha256=_sha256_file(self.translated_path),
        )
        self.db.add_evidence(ev_img.to_dict())
        doc_img = DocumentModel(
            file_path=self.translated_path,
            file_name="forged_translated.png",
            file_type="PNG",
            sha256=ev_img.sha256,
        )
        ctx_img = CurrentDocumentContext(case=case, evidence=ev_img, document=doc_img, workspace_kind="image")

        page = CopyMoveSiftPage()
        page.resize(1200, 760)
        page.show()
        QCoreApplication.processEvents()
        page.set_current_context(ctx_img)
        QCoreApplication.processEvents()
        self.assertFalse(page._pdf_target_bar.isVisible())

        loop = QEventLoop()
        page.analysis_completed.connect(loop.quit)
        page.start_analysis()
        if page._active_worker and page._active_worker.isRunning():
            QTimer.singleShot(15000, loop.quit)
            loop.exec_()
        QCoreApplication.processEvents()

        self.assertIsNotNone(page._last_result)
        self.assertTrue(page._last_result.has_indicators)
        self.assertGreater(int(page._results_table.item(3, 1).text().replace(",", "")), 0)

        # Idempotent DB save check
        run_id = page._last_result.analysis_run_id
        self.assertTrue(self.db.save_copy_move_analysis({"analysis_run_id": run_id, "case_id": case.case_id, "evidence_id": ev_img.evidence_id}))
        saved_runs = self.db.get_copy_move_analyses_for_evidence(ev_img.evidence_id, case_id=case.case_id)
        self.assertEqual(len(saved_runs), 1)

        # Report generation (TXT & PDF) includes Copy-Move section
        out_dir = os.path.join(self.tmp, "reports")
        gen = ReportGenerator(out_dir)
        txt_rpt = gen.generate_text_report(case, ev_img)
        with open(txt_rpt, "r", encoding="utf-8") as f:
            txt_content = f.read()
        self.assertIn("COPY-MOVE FORGERY DETECTION (SIFT)", txt_content)
        self.assertIn("Potential copy-move indicators identified", txt_content)
        pdf_rpt = gen.generate_pdf_report(case, ev_img)
        self.assertTrue(os.path.isfile(pdf_rpt))

        # Now test PDF evidence routing with page rendering + embedded image selection
        ev_pdf = EvidenceModel(
            evidence_id="EVD-CM-PDF-1",
            case_id=case.case_id,
            name="forged_doc.pdf",
            file_path=self.pdf_path,
            file_type="PDF",
            sha256=_sha256_file(self.pdf_path),
            page_count=1,
        )
        self.db.add_evidence(ev_pdf.to_dict())
        doc_pdf = DocumentModel(
            file_path=self.pdf_path,
            file_name="forged_doc.pdf",
            file_type="PDF",
            sha256=ev_pdf.sha256,
            page_count=1,
        )
        ctx_pdf = CurrentDocumentContext(case=case, evidence=ev_pdf, document=doc_pdf, workspace_kind="pdf")
        page.set_current_context(ctx_pdf)
        QCoreApplication.processEvents()
        self.assertTrue(page._pdf_target_bar.isVisible())
        self.assertGreaterEqual(page._combo_pdf_target.count(), 2)  # Rendered Page + Embedded Image

        loop2 = QEventLoop()
        page.analysis_completed.connect(loop2.quit)
        page.start_analysis()
        if page._active_worker and page._active_worker.isRunning():
            QTimer.singleShot(15000, loop2.quit)
            loop2.exec_()
        QCoreApplication.processEvents()

        self.assertIsNotNone(page._last_result)
        self.assertEqual(page._last_result.evidence_id, ev_pdf.evidence_id)
        self.assertEqual(page._last_result.page_number, 1)

        # Verify Image vs PDF DB history isolation
        img_hist = self.db.get_processing_history(case.case_id, workspace_kind="image")
        pdf_hist = self.db.get_processing_history(case.case_id, workspace_kind="pdf")
        self.assertTrue(any("Copy-Move SIFT" in h.get("operation", "") for h in img_hist))
        self.assertTrue(any("Copy-Move SIFT" in h.get("operation", "") for h in pdf_hist))
        self.assertTrue(all(h.get("evidence_id") == ev_img.evidence_id for h in img_hist))
        self.assertTrue(all(h.get("evidence_id") == ev_pdf.evidence_id for h in pdf_hist))

        page.shutdown_worker()
        page.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
