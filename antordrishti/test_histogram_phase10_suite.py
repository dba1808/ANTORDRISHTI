"""
Antordrishti — Comprehensive Phase 10 Validation Suite for Advanced Histogram Analysis,
Forensic Visualization, Provenance, ROI Selection, and SQLite Synchronization.
"""

import os
import sys
import tempfile
import hashlib
import unittest

import numpy as np
import cv2
from PIL import Image

from PyQt5.QtWidgets import QApplication
from PyQt5.QtCore import Qt, QCoreApplication, QEventLoop, QTimer

APP = QApplication.instance() or QApplication(sys.argv)

from services.db_service import DatabaseService
import services.db_service as db_mod
from services.histogram_service import (
    HistogramData,
    extract_pixel_array_from_evidence,
    extract_pixel_array_from_representation,
    calculate_forensic_histogram,
    render_histogram_plot_image,
    get_plot_geometry,
    export_histogram_csv,
    export_histogram_txt,
)
from ui.pages.histogram_page import HistogramPage
from ui.main_window import MainWindow
from models.case_model import CaseModel
from models.evidence_model import EvidenceModel
from models.document_model import DocumentModel
from services.app_state import CurrentDocumentContext


def _sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(65536):
            h.update(chunk)
    return h.hexdigest()


class TestAdvancedHistogramSuite(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmpdir = tempfile.TemporaryDirectory()
        cls.tmp = cls.tmpdir.name

        # Use isolated test SQLite DB
        cls.db_path = os.path.join(cls.tmp, "test_hist_sync.db")
        cls._orig_singleton = db_mod._instance
        cls.db = DatabaseService(cls.db_path)
        db_mod._instance = cls.db

        # Create realistic, sharply varied forensic test images:
        # 1. Dark RGB PNG (concentrated in 5-45)
        dark = np.zeros((160, 200, 3), dtype=np.uint8)
        rng = np.random.default_rng(101)
        dark[:, :, 0] = rng.integers(8, 35, size=(160, 200), dtype=np.uint8)
        dark[:, :, 1] = rng.integers(5, 28, size=(160, 200), dtype=np.uint8)
        dark[:, :, 2] = rng.integers(10, 42, size=(160, 200), dtype=np.uint8)
        cls.path_dark_png = os.path.join(cls.tmp, "dark_image.png")
        Image.fromarray(dark, mode="RGB").save(cls.path_dark_png)

        # 2. Bright JPEG (concentrated in 200-250, subtle color shift Red > Blue)
        bright = np.zeros((180, 240, 3), dtype=np.uint8)
        bright[:, :, 0] = rng.integers(220, 252, size=(180, 240), dtype=np.uint8)
        bright[:, :, 1] = rng.integers(205, 240, size=(180, 240), dtype=np.uint8)
        bright[:, :, 2] = rng.integers(190, 225, size=(180, 240), dtype=np.uint8)
        cls.path_bright_jpg = os.path.join(cls.tmp, "bright_image.jpg")
        Image.fromarray(bright, mode="RGB").save(cls.path_bright_jpg, quality=92)

        # 3. Low-contrast Grayscale PNG (narrow 110..135 band)
        lowc = rng.integers(110, 136, size=(140, 180), dtype=np.uint8)
        cls.path_lowc_gray = os.path.join(cls.tmp, "low_contrast_gray.png")
        Image.fromarray(lowc, mode="L").save(cls.path_lowc_gray)

        # 4. High-contrast Color TIFF with distinct ROI block (left=dark, right=bright saturated R/B)
        hc = np.zeros((200, 200, 3), dtype=np.uint8)
        hc[:, :100] = [15, 20, 25]
        hc[:, 100:] = [250, 240, 220]
        # Asymmetric bright green box in bottom-right ROI [120, 120, 60, 60]
        hc[120:180, 120:180] = [30, 230, 40]
        cls.path_hc_tiff = os.path.join(cls.tmp, "high_contrast.tiff")
        Image.fromarray(hc, mode="RGB").save(cls.path_hc_tiff)

        # 5. Palette ('P') PNG + RGBA PNG
        pal = Image.fromarray(lowc, mode="L").convert("P")
        cls.path_palette_png = os.path.join(cls.tmp, "palette.png")
        pal.save(cls.path_palette_png)

        rgba = np.zeros((80, 80, 4), dtype=np.uint8)
        rgba[:, :, 0] = 200
        rgba[:, :, 1] = 100
        rgba[:, :, 2] = 50
        rgba[:, :, 3] = 128
        cls.path_rgba_png = os.path.join(cls.tmp, "rgba.png")
        Image.fromarray(rgba, mode="RGBA").save(cls.path_rgba_png)

        # 6. 16-bit Grayscale & 16-bit RGB PNG/TIFF
        u16_gray = np.linspace(0, 65535, 128 * 128, dtype=np.uint16).reshape(128, 128)
        cls.path_u16_gray = os.path.join(cls.tmp, "gray_16bit.png")
        cv2.imwrite(cls.path_u16_gray, u16_gray)

        u16_bgr = np.zeros((100, 100, 3), dtype=np.uint16)
        u16_bgr[:, :, 2] = 52000  # Red in BGR
        u16_bgr[:, :, 1] = 31000  # Green in BGR
        u16_bgr[:, :, 0] = 10000  # Blue in BGR
        cls.path_u16_tiff = os.path.join(cls.tmp, "rgb_16bit.tiff")
        cv2.imwrite(cls.path_u16_tiff, u16_bgr)

        # 7. High-resolution synthetic image (2200 x 1600)
        hires = np.zeros((1600, 2200, 3), dtype=np.uint8)
        hires[:800, :] = [40, 90, 160]
        hires[800:, :] = [210, 180, 120]
        cls.path_hires = os.path.join(cls.tmp, "hires.png")
        Image.fromarray(hires, mode="RGB").save(cls.path_hires)

        # 8. Unsupported 32-bit float TIFF
        hdr = np.ones((32, 32), dtype=np.float32) * 1.5
        cls.path_hdr_tiff = os.path.join(cls.tmp, "hdr_float.tiff")
        Image.fromarray(hdr, mode="F").save(cls.path_hdr_tiff)

    @classmethod
    def tearDownClass(cls):
        db_mod._instance = cls._orig_singleton
        cls.db.close()
        cls.tmpdir.cleanup()

    def test_01_distinct_images_produce_distinct_histograms(self):
        """Assert dark, bright, low-contrast, high-contrast images produce unique mathematical metrics."""
        arr_d, info_d = extract_pixel_array_from_evidence(self.path_dark_png)
        arr_b, info_b = extract_pixel_array_from_evidence(self.path_bright_jpg)
        arr_l, info_l = extract_pixel_array_from_evidence(self.path_lowc_gray)
        arr_h, info_h = extract_pixel_array_from_evidence(self.path_hc_tiff)

        hd_d = calculate_forensic_histogram(arr_d, info_d)
        hd_b = calculate_forensic_histogram(arr_b, info_b)
        hd_l = calculate_forensic_histogram(arr_l, info_l)
        hd_h = calculate_forensic_histogram(arr_h, info_h)

        self.assertFalse(np.array_equal(hd_d.hist_gray, hd_b.hist_gray))
        self.assertFalse(np.array_equal(hd_b.hist_gray, hd_l.hist_gray))
        self.assertFalse(np.array_equal(hd_d.hist_gray, hd_h.hist_gray))

        # Verify dark vs bright tonal percentages
        self.assertEqual(hd_d.tonal["shadows_pct"], 100.0)
        self.assertEqual(hd_b.tonal["highlights_pct"], 100.0)
        self.assertEqual(hd_l.tonal["midtones_pct"], 100.0)
        self.assertTrue(hd_h.stats["dynamic_range"] > 180)

    def test_02_exact_numpy_reference_and_tonal_partition(self):
        """Verify counts, normalized probs, CDF counts/% & 0-85 / 86-170 / 171-255 tonal bands against NumPy."""
        arr, info = extract_pixel_array_from_evidence(self.path_hc_tiff)
        hd = calculate_forensic_histogram(arr, info)

        # Independent Red/Green/Blue validation
        for ch_idx, h_arr, norm_arr, cdf_cnt, cdf_pct in [
            (0, hd.hist_red, hd.norm_red, hd.cdf_counts_red, hd.cdf_red),
            (1, hd.hist_green, hd.norm_green, hd.cdf_counts_green, hd.cdf_green),
            (2, hd.hist_blue, hd.norm_blue, hd.cdf_counts_blue, hd.cdf_blue),
        ]:
            ref_hist, _ = np.histogram(arr[:, :, ch_idx].ravel(), bins=256, range=(0, 256))
            np.testing.assert_array_equal(h_arr, ref_hist)
            self.assertAlmostEqual(float(np.sum(norm_arr)), 1.0, places=6)
            self.assertEqual(int(cdf_cnt[-1]), hd.total_pixels)
            self.assertAlmostEqual(float(cdf_pct[-1]), 100.0, places=6)

        # Tonal partition exactness: shadows (0-85) + midtones (86-170) + highlights (171-255) == total_pixels
        t = hd.tonal
        self.assertEqual(t["shadows_count"] + t["midtones_count"] + t["highlights_count"], hd.total_pixels)
        self.assertEqual(t["shadows_range"], "0-85")
        self.assertEqual(t["midtones_range"], "86-170")
        self.assertEqual(t["highlights_range"], "171-255")

    def test_03_16bit_precision_and_mode_handling_and_hdr_limitation(self):
        """Assert 16-bit gray/RGB retain 0-65535 precision, BGR->RGB channel order is accurate, and HDR reports limitation."""
        # 16-bit Grayscale
        arr16, info16 = extract_pixel_array_from_evidence(self.path_u16_gray)
        hd16 = calculate_forensic_histogram(arr16, info16)
        self.assertEqual(hd16.bit_depth, 16)
        self.assertTrue(hd16.native_16bit)
        self.assertEqual(hd16.bins, 65536)
        self.assertEqual(hd16.intensity_max, 65535)
        self.assertEqual(hd16.stats["min"], 0)
        self.assertEqual(hd16.stats["max"], 65535)
        self.assertEqual(hd16.stats["dynamic_range"], 65535)
        self.assertTrue(hd16.invariant_passed)

        # 16-bit RGB (BGR on disk -> must decode with Red=52000, Green=31000, Blue=10000!)
        arr16_rgb, info16_rgb = extract_pixel_array_from_evidence(self.path_u16_tiff)
        hd16_rgb = calculate_forensic_histogram(arr16_rgb, info16_rgb)
        self.assertEqual(hd16_rgb.channel_stats["Red"]["mean"], 52000.0)
        self.assertEqual(hd16_rgb.channel_stats["Green"]["mean"], 31000.0)
        self.assertEqual(hd16_rgb.channel_stats["Blue"]["mean"], 10000.0)

        # Palette PNG & High-res
        arr_p, info_p = extract_pixel_array_from_evidence(self.path_palette_png)
        hd_p = calculate_forensic_histogram(arr_p, info_p)
        self.assertTrue(hd_p.invariant_passed)
        self.assertIn("Palette", hd_p.color_space)

        arr_hi, info_hi = extract_pixel_array_from_evidence(self.path_hires)
        hd_hi = calculate_forensic_histogram(arr_hi, info_hi)
        self.assertEqual(hd_hi.total_pixels, 2200 * 1600)
        self.assertTrue(hd_hi.invariant_passed)

        # Unsupported 32-bit float HDR -> explicit error, not silent 8-bit truncation
        arr_hdr, info_hdr = extract_pixel_array_from_evidence(self.path_hdr_tiff)
        self.assertIsNone(arr_hdr)
        self.assertIn("Unsupported", info_hdr.get("error", ""))

    def test_04_representations_and_roi_and_evidence_immutability(self):
        """Original, ELA, OCR Preprocessed, Grayscale, and ROI compute distinct accurate histograms without mutating file."""
        before_hash = _sha256_file(self.path_hc_tiff)

        arr_orig, i_orig = extract_pixel_array_from_representation(self.path_hc_tiff, "original")
        arr_ela, i_ela = extract_pixel_array_from_representation(self.path_hc_tiff, "ela")
        arr_gray, i_gray = extract_pixel_array_from_representation(self.path_hc_tiff, "grayscale")
        arr_ocr, i_ocr = extract_pixel_array_from_representation(self.path_hc_tiff, "ocr_preprocessed")
        arr_roi, i_roi = extract_pixel_array_from_representation(self.path_hc_tiff, "original", roi=(120, 120, 60, 60))

        hd_orig = calculate_forensic_histogram(arr_orig, i_orig)
        hd_ela = calculate_forensic_histogram(arr_ela, i_ela)
        hd_gray = calculate_forensic_histogram(arr_gray, i_gray)
        hd_ocr = calculate_forensic_histogram(arr_ocr, i_ocr)
        hd_roi = calculate_forensic_histogram(arr_roi, i_roi)

        # ELA produces completely distinct intensity distribution from original
        self.assertFalse(np.array_equal(hd_orig.hist_gray, hd_ela.hist_gray))
        self.assertEqual(hd_gray.is_grayscale, True)
        self.assertEqual(hd_ocr.representation, "ocr_preprocessed")

        # ROI crop [120,120,60,60] was filled with solid [30, 230, 40] -> verify exact pixel count & RGB means!
        self.assertEqual(hd_roi.total_pixels, 60 * 60)
        self.assertEqual(hd_roi.channel_stats["Red"]["mean"], 30.0)
        self.assertEqual(hd_roi.channel_stats["Green"]["mean"], 230.0)
        self.assertEqual(hd_roi.channel_stats["Blue"]["mean"], 40.0)

        # File immutability verified by SHA-256
        after_hash = _sha256_file(self.path_hc_tiff)
        self.assertEqual(before_hash, after_hash)

    def test_05_neutral_rule_based_interpretation(self):
        """Interpretation must accurately reflect measurements and never claim forgery/authenticity."""
        arr, info = extract_pixel_array_from_evidence(self.path_dark_png)
        hd = calculate_forensic_histogram(arr, info)
        combined_text = " ".join(hd.interpretation.values()).lower()
        self.assertIn("shadow", combined_text)
        self.assertNotIn("is forged", combined_text)
        self.assertNotIn("definitely been manipulated", combined_text)
        self.assertNotIn("image is authentic", combined_text)
        self.assertIn("additional forensic techniques", combined_text)

    def test_06_all_plot_modes_zoom_and_exports(self):
        """Render all 7 modes + zoom slice + CSV/TXT exports cleanly."""
        arr, info = extract_pixel_array_from_evidence(self.path_hc_tiff)
        hd = calculate_forensic_histogram(arr, info, case_id="CASE-TEST-01", evidence_id="EVD-100", sha256="abc123")

        for mode, y_unit in [
            ("grayscale", "count"),
            ("rgb", "count"),
            ("red", "count"),
            ("green", "count"),
            ("blue", "count"),
            ("cdf", "cumulative_pct"),
            ("cdf", "cumulative_count"),
            ("normalized", "percentage"),
            ("normalized", "proportion"),
        ]:
            img = render_histogram_plot_image(
                hd, mode=mode, y_unit=y_unit, x_range=(20, 200), hover_bin=120, width=780, height=400
            )
            self.assertEqual(img.shape, (400, 780, 3))
            self.assertEqual(img.dtype, np.uint8)

        geom = get_plot_geometry(780, 400, x_range=(20, 200))
        self.assertEqual((geom["x_min"], geom["x_max"]), (20, 200))

        csv_p = os.path.join(self.tmp, "out.csv")
        txt_p = os.path.join(self.tmp, "out.txt")
        self.assertTrue(export_histogram_csv(hd, csv_p))
        self.assertTrue(export_histogram_txt(hd, txt_p))
        with open(txt_p, "r", encoding="utf-8") as f:
            txt = f.read()
        self.assertIn("HISTOGRAM INTERPRETATION", txt)
        self.assertIn("Independent RGB Channel Statistics", txt)
        self.assertIn("abc123", txt)

    def test_07_sqlite_multi_key_sync_and_ui_switching(self):
        """Verify A -> B -> A switching, multi-case provenance isolation, and HistogramPage DB cache retrieval."""
        sha_a = _sha256_file(self.path_dark_png)
        sha_b = _sha256_file(self.path_bright_jpg)

        case1 = CaseModel(case_id="CASE-2026-101", title="Alpha Case", examiner_name="Examiner")
        case2 = CaseModel(case_id="CASE-2026-102", title="Beta Case", examiner_name="Examiner")

        ev_a = EvidenceModel(evidence_id="EVD-A", case_id=case1.case_id, name="dark_image.png", file_path=self.path_dark_png, sha256=sha_a)
        doc_a = DocumentModel(file_path=self.path_dark_png, file_name="dark_image.png", file_type="PNG", sha256=sha_a, page_count=1, current_page=1)

        ev_b = EvidenceModel(evidence_id="EVD-B", case_id=case1.case_id, name="bright_image.jpg", file_path=self.path_bright_jpg, sha256=sha_b)
        doc_b = DocumentModel(file_path=self.path_bright_jpg, file_name="bright_image.jpg", file_type="JPEG", sha256=sha_b, page_count=1, current_page=1)

        # Same file A under Case 2 with distinct Evidence ID
        ev_a2 = EvidenceModel(evidence_id="EVD-A2", case_id=case2.case_id, name="dark_image.png", file_path=self.path_dark_png, sha256=sha_a)

        page = HistogramPage()
        page.resize(1200, 760)

        def _wait_worker_done():
            loop = QEventLoop()
            if page._worker and page._worker.isRunning():
                page._worker.finished.connect(loop.quit)
                QTimer.singleShot(5000, loop.quit)
                loop.exec_()
            QCoreApplication.processEvents()

        # 1. Open Image A
        page.set_current_context(CurrentDocumentContext(case=case1, evidence=ev_a, document=doc_a))
        _wait_worker_done()
        self.assertIsNotNone(page._hist_data)
        self.assertEqual(page._hist_data.evidence_id, "EVD-A")
        self.assertFalse(page._hist_data.from_cache)
        mean_a = page._hist_data.stats["mean"]

        # 2. Switch to Image B
        page.set_current_context(CurrentDocumentContext(case=case1, evidence=ev_b, document=doc_b))
        _wait_worker_done()
        self.assertEqual(page._hist_data.evidence_id, "EVD-B")
        mean_b = page._hist_data.stats["mean"]
        self.assertNotEqual(mean_a, mean_b)

        # 3. Switch back to Image A -> must restore cleanly from SQLite cache!
        page.set_current_context(CurrentDocumentContext(case=case1, evidence=ev_a, document=doc_a))
        QCoreApplication.processEvents()
        self.assertTrue(page._hist_data.from_cache)
        self.assertEqual(page._hist_data.evidence_id, "EVD-A")
        self.assertEqual(page._hist_data.stats["mean"], mean_a)

        # 4. Same file under Case 2 / EVD-A2 -> must compute/store separately under EVD-A2
        page.set_current_context(CurrentDocumentContext(case=case2, evidence=ev_a2, document=doc_a))
        _wait_worker_done()
        self.assertEqual(page._hist_data.evidence_id, "EVD-A2")
        self.assertEqual(page._hist_data.case_id, "CASE-2026-102")

        # 5. Switch Source to ELA on HistogramPage -> must yield distinct histogram
        ela_idx = page._combo_source.findData("ela")
        page._combo_source.setCurrentIndex(ela_idx)
        _wait_worker_done()
        self.assertEqual(page._hist_data.representation, "ela")
        self.assertNotEqual(page._hist_data.stats["mean"], mean_a)

        page.close()

    def test_08_mainwindow_pdf_page_change_sync(self):
        """Verify MainWindow._on_page_changed updates AppState and HistogramPage cleanly on multi-page PDF."""
        import fitz
        from ui.navigation.navigation_panel import NavPage

        pdf_path = os.path.join(self.tmp, "two_page_forensic.pdf")
        doc = fitz.open()
        p1 = doc.new_page(width=300, height=300)
        p1.draw_rect(fitz.Rect(20, 20, 280, 280), color=(0, 0, 0), fill=(0.1, 0.1, 0.1))
        p2 = doc.new_page(width=300, height=300)
        p2.draw_rect(fitz.Rect(20, 20, 280, 280), color=(0, 0, 0), fill=(0.95, 0.95, 0.95))
        doc.save(pdf_path)
        doc.close()

        win = MainWindow()
        win._load_document(pdf_path)
        hist_page = win._workspace.widget(win._pages[NavPage.HISTOGRAM.value])

        def _wait_win_hist():
            loop = QEventLoop()
            if hist_page._worker and hist_page._worker.isRunning():
                hist_page._worker.finished.connect(loop.quit)
                QTimer.singleShot(5000, loop.quit)
                loop.exec_()
            QCoreApplication.processEvents()

        _wait_win_hist()
        mean_p1 = hist_page._hist_data.stats["mean"]
        self.assertEqual(hist_page._hist_data.page_num, 1)

        # Simulate page navigation in DocumentViewer -> MainWindow._on_page_changed(2)
        win._on_page_changed(2)
        _wait_win_hist()
        self.assertEqual(win._app_state.context.current_page, 2)
        self.assertEqual(hist_page._hist_data.page_num, 2)
        self.assertNotEqual(hist_page._hist_data.stats["mean"], mean_p1)

        win.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
