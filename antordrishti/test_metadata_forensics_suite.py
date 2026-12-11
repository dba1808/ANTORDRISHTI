"""
ANTORDRISHTI — Comprehensive Metadata & GPS Forensics Verification Suite
Covers:
  Test Set A: Standard & Extended Formats (JPEG w/wo EXIF, PNG+ICC, TIFF, WebP, HEIC/CR2 magic, Corrupt/Unsupported)
  Test Set B: GPS Forensics (Complete N/E & S/W DMS->Decimal, Partial Lat/Lon-only, Invalid/Out-of-range, Sign/Ref mismatch, Altitude Ref, GPS UTC vs local EXIF, Missing Datum)
  Test Set C: Forensic Consistency, Thumbnail Comparison, Unknown Tags, Software Traces, Cross-Schema Timestamp Delta
  Test Set D: SQLite Persistence, Hash-Keyed Cache Correctness, Async MetadataPage Switching (A -> B -> A), Cross-Evidence Correlation
  Test Set E: Original Evidence SHA-256 Immutability & TXT/PDF Report Integration
"""

import io
import os
import sys
import struct
import hashlib
import tempfile
import unittest

PROJECT_DIR = os.path.dirname(os.path.abspath(__file__))
if PROJECT_DIR not in sys.path:
    sys.path.insert(0, PROJECT_DIR)

from PIL import Image, ExifTags, PngImagePlugin, ImageCms
import piexif

from PyQt5.QtWidgets import QApplication
from PyQt5.QtCore import QEventLoop, QTimer, QCoreApplication

import services.db_service as db_mod
from services.db_service import DatabaseService
from services.app_state import CurrentDocumentContext
from models.case_model import CaseModel
from models.evidence_model import EvidenceModel
from models.document_model import DocumentModel
from services.forensic_metadata_service import (
    examine_evidence_metadata,
    detect_file_signature,
    export_metadata_to_json,
    export_metadata_to_txt,
)
from services.metadata.gps_forensics import analyze_gps_metadata
from services.metadata.correlation_engine import correlate_case_metadata
from services.report_service import ReportGenerator
from ui.pages.metadata import MetadataPage


def _sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            b = f.read(65536)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def _deg_to_dms_rationals(deg_abs: float):
    d = int(deg_abs)
    m_f = (deg_abs - d) * 60.0
    m = int(m_f)
    s_f = (m_f - m) * 60.0
    return ((d, 1), (m, 1), (int(round(s_f * 100)), 100))


def _make_jpeg_with_piexif(
    path: str,
    color=(40, 110, 180),
    size=(400, 300),
    make="Canon",
    model="EOS R5",
    software="Adobe Photoshop 25.0",
    dt_orig="2025:06:15 14:30:00",
    dt_mod="2025:06:15 14:30:00",
    gps_ifd=None,
    thumb_color=None,
    thumb_size=(160, 120),
    unknown_tag=None,
    xmp_packet=b"",
):
    img = Image.new("RGB", size, color=color)
    exif_dict = {
        "0th": {
            piexif.ImageIFD.Make: make.encode("utf-8"),
            piexif.ImageIFD.Model: model.encode("utf-8"),
            piexif.ImageIFD.Software: software.encode("utf-8"),
            piexif.ImageIFD.DateTime: dt_mod.encode("utf-8"),
            piexif.ImageIFD.Orientation: 1,
        },
        "Exif": {
            piexif.ExifIFD.DateTimeOriginal: dt_orig.encode("utf-8"),
            piexif.ExifIFD.DateTimeDigitized: dt_orig.encode("utf-8"),
            piexif.ExifIFD.PixelXDimension: size[0],
            piexif.ExifIFD.PixelYDimension: size[1],
            piexif.ExifIFD.ExposureTime: (1, 250),
            piexif.ExifIFD.FNumber: (28, 10),
            piexif.ExifIFD.ISOSpeedRatings: 200,
            piexif.ExifIFD.FocalLength: (50, 1),
            piexif.ExifIFD.LensModel: b"RF 50mm F1.8 STM",
            piexif.ExifIFD.MakerNote: b"Canon\x00\x01\x00TestMakerNoteBlob",
        },
        "GPS": gps_ifd or {},
        "1st": {},
        "thumbnail": None,
    }

    if thumb_color is not None:
        t_img = Image.new("RGB", thumb_size, color=thumb_color)
        t_buf = io.BytesIO()
        t_img.save(t_buf, format="JPEG", quality=80)
        exif_dict["thumbnail"] = t_buf.getvalue()

    exif_bytes = piexif.dump(exif_dict)
    buf = io.BytesIO()
    img.save(buf, format="JPEG", exif=exif_bytes, quality=92)
    raw_jpg = buf.getvalue()

    if xmp_packet:
        # Inject standard Adobe APP1 XMP segment right after SOI (FF D8)
        header = b"http://ns.adobe.com/xap/1.0/\x00" + xmp_packet
        app1_xmp = b"\xFF\xE1" + struct.pack(">H", len(header) + 2) + header
        raw_jpg = raw_jpg[:2] + app1_xmp + raw_jpg[2:]

    with open(path, "wb") as f:
        f.write(raw_jpg)


class TestMetadataForensicsSuite(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._app = QApplication.instance() or QApplication(sys.argv)

    def setUp(self):
        self.tmp_dir = tempfile.mkdtemp()
        self.db_path = os.path.join(self.tmp_dir, "meta_test.db")
        self._orig_db_inst = db_mod._instance
        self.db = DatabaseService(self.db_path)
        db_mod._instance = self.db

    def tearDown(self):
        db_mod._instance = self._orig_db_inst
        self.db.close()

    # ── Test Set A: Format Coverage & Extraction Outcomes ───────

    def test_set_a_formats_and_outcomes(self):
        # 1. JPEG with EXIF -> SUCCESS
        jpg_exif = os.path.join(self.tmp_dir, "with_exif.jpg")
        _make_jpeg_with_piexif(jpg_exif)
        res_a = examine_evidence_metadata(jpg_exif, case_id="C1", evidence_id="E1")
        self.assertEqual(res_a["signature"]["detected_format"], "JPEG")
        self.assertEqual(res_a["extraction_outcome"], "SUCCESS")
        self.assertEqual(res_a["exif"]["camera_make"], "Canon")

        # 2. JPEG without EXIF -> SUPPORTED_METADATA_ABSENT
        jpg_clean = os.path.join(self.tmp_dir, "no_exif.jpg")
        Image.new("RGB", (120, 90), (20, 40, 60)).save(jpg_clean, "JPEG")
        res_clean = examine_evidence_metadata(jpg_clean)
        self.assertEqual(res_clean["extraction_outcome"], "SUPPORTED_METADATA_ABSENT")
        self.assertFalse(res_clean["exif"]["present"])

        # 3. PNG with ICC Profile + tEXt -> SUCCESS + ICC extracted
        png_icc = os.path.join(self.tmp_dir, "with_icc.png")
        srgb_prof = ImageCms.createProfile("sRGB")
        icc_bytes = ImageCms.ImageCmsProfile(srgb_prof).tobytes()
        pmeta = PngImagePlugin.PngInfo()
        pmeta.add_text("Software", "GIMP 2.10")
        Image.new("RGB", (160, 120), (10, 200, 30)).save(png_icc, "PNG", pnginfo=pmeta, icc_profile=icc_bytes)
        res_png = examine_evidence_metadata(png_icc)
        self.assertEqual(res_png["signature"]["detected_format"], "PNG")
        self.assertTrue(res_png["icc"]["present"])
        self.assertTrue(len(res_png["icc"]["sha256"]) == 64)

        # 4. TIFF & WebP
        tif_path = os.path.join(self.tmp_dir, "scan.tif")
        Image.new("RGB", (140, 140), (180, 180, 180)).save(tif_path, "TIFF")
        res_tif = examine_evidence_metadata(tif_path)
        self.assertIn("TIFF", res_tif["signature"]["detected_format"])
        self.assertTrue(res_tif["tiff"]["is_tiff"])

        webp_path = os.path.join(self.tmp_dir, "photo.webp")
        Image.new("RGB", (140, 140), (90, 90, 220)).save(webp_path, "WEBP")
        res_webp = examine_evidence_metadata(webp_path)
        self.assertEqual(res_webp["signature"]["detected_format"], "WEBP")
        self.assertTrue(res_webp["webp"]["is_webp"])

        # 5. HEIC & Canon CR2 container signature detection + unsupported binary
        heic_stub = os.path.join(self.tmp_dir, "photo.heic")
        with open(heic_stub, "wb") as f:
            f.write(struct.pack(">I", 24) + b"ftypheic" + struct.pack(">I", 0) + b"heicmif1")
        self.assertEqual(detect_file_signature(heic_stub)["detected_format"], "HEIC")

        cr2_stub = os.path.join(self.tmp_dir, "raw.cr2")
        with open(cr2_stub, "wb") as f:
            f.write(b"II*\x00\x10\x00\x00\x00CR\x02\x00\x00\x00\x00\x00")
        self.assertEqual(detect_file_signature(cr2_stub)["detected_format"], "CR2 (Canon RAW)")

        unk_bin = os.path.join(self.tmp_dir, "random.bin")
        with open(unk_bin, "wb") as f:
            f.write(b"\x01\x02\x03\x04\x05\x06\x07\x08")
        res_unk = examine_evidence_metadata(unk_bin)
        self.assertEqual(res_unk["extraction_outcome"], "UNSUPPORTED_FORMAT")

    # ── Test Set B: GPS Forensic Validation & Conversion ──────

    def test_set_b_gps_extraction_and_validation(self):
        # 1. Valid complete GPS (New Delhi 28.6139° N, 77.2090° E; +216m; WGS-84; UTC timestamp)
        jpg_gps_ne = os.path.join(self.tmp_dir, "gps_ne.jpg")
        gps_ifd_ne = {
            piexif.GPSIFD.GPSVersionID: (2, 3, 0, 0),
            piexif.GPSIFD.GPSLatitudeRef: b"N",
            piexif.GPSIFD.GPSLatitude: _deg_to_dms_rationals(28.6139),
            piexif.GPSIFD.GPSLongitudeRef: b"E",
            piexif.GPSIFD.GPSLongitude: _deg_to_dms_rationals(77.2090),
            piexif.GPSIFD.GPSAltitudeRef: 0,
            piexif.GPSIFD.GPSAltitude: (216, 1),
            piexif.GPSIFD.GPSDateStamp: b"2025:06:15",
            piexif.GPSIFD.GPSTimeStamp: ((9, 1), (0, 1), (0, 1)),
            piexif.GPSIFD.GPSMapDatum: b"WGS-84",
        }
        _make_jpeg_with_piexif(jpg_gps_ne, gps_ifd=gps_ifd_ne)
        exam_ne = examine_evidence_metadata(jpg_gps_ne)
        g = exam_ne["gps"]
        self.assertEqual(g["status"], "PRESENT")
        self.assertTrue(g["valid"])
        self.assertAlmostEqual(g["latitude"], 28.6139, places=3)
        self.assertAlmostEqual(g["longitude"], 77.2090, places=3)
        self.assertAlmostEqual(g["altitude_m"], 216.0, places=1)
        self.assertTrue(g["datum_verified"])
        self.assertIn("2025-06-15 09:00:00 UTC", g["gps_datetime_utc"])

        # 2. South/West negative hemispheres + Below Sea Level + Missing Datum
        gps_sw = analyze_gps_metadata({
            "GPSLatitudeRef": "S",
            "GPSLatitude": ((33, 1), (51, 1), (5400, 100)),
            "GPSLongitudeRef": "W",
            "GPSLongitude": ((151, 1), (12, 1), (3600, 100)),
            "GPSAltitudeRef": 1,
            "GPSAltitude": (15, 1),
        })
        self.assertEqual(gps_sw["status"], "PRESENT")
        self.assertLess(gps_sw["latitude"], -33.0)
        self.assertLess(gps_sw["longitude"], -151.0)
        self.assertEqual(gps_sw["altitude_m"], -15.0)
        self.assertFalse(gps_sw["datum_verified"])
        self.assertIn("Missing", gps_sw["datum"])

        # 3. Partial GPS (Latitude only & Longitude only)
        gps_lat_only = analyze_gps_metadata({
            "GPSLatitudeRef": "N",
            "GPSLatitude": ((12, 1), (58, 1), (0, 1)),
        })
        self.assertEqual(gps_lat_only["status"], "PARTIAL")
        self.assertFalse(gps_lat_only["valid"])

        gps_lon_only = analyze_gps_metadata({
            "GPSLongitudeRef": "E",
            "GPSLongitude": ((77, 1), (35, 1), (0, 1)),
        })
        self.assertEqual(gps_lon_only["status"], "PARTIAL")
        self.assertFalse(gps_lon_only["valid"])

        # 4. Out-of-range coordinate & Sign/Ref inconsistency
        gps_bad = analyze_gps_metadata({
            "GPSLatitudeRef": "N",
            "GPSLatitude": "-28.5",
            "GPSLongitudeRef": "E",
            "GPSLongitude": "210.0",
        })
        self.assertEqual(gps_bad["status"], "INVALID")
        self.assertFalse(gps_bad["valid"])
        self.assertTrue(any("inconsistency" in w.lower() for w in gps_bad["warnings"]))
        self.assertTrue(any("exceeds" in w.lower() for w in gps_bad["warnings"]))

    # ── Test Set C: Consistency, Thumbnail Mismatch & Unknown Tags ──

    def test_set_c_consistency_thumbnail_xmp_unknown_tags(self):
        jpg_anom = os.path.join(self.tmp_dir, "anom.jpg")
        # Deliberately craft: white primary image vs bright red thumbnail + XMP CreateDate 5 days later + unknown EXIF tag
        xmp_pkt = (
            b'<?xpacket begin="" id="W5M0MpCehiHzreSzNTczkc9d"?>'
            b'<x:xmpmeta xmlns:x="adobe:ns:meta/">'
            b'<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">'
            b'<rdf:Description xmlns:xmp="http://ns.adobe.com/xap/1.0/" xmp:CreatorTool="GIMP 2.10" xmp:CreateDate="2025-06-25T10:00:00Z"/>'
            b'</rdf:RDF></x:xmpmeta><?xpacket end="w"?>'
        )
        _make_jpeg_with_piexif(
            jpg_anom,
            color=(250, 250, 250),
            thumb_color=(240, 15, 15),
            xmp_packet=xmp_pkt,
        )
        exam = examine_evidence_metadata(jpg_anom, case_id="C1", evidence_id="E-ANOM")
        flags = exam["summary"]["flags"]
        self.assertIn("THUMBNAIL DIFFERENCE OBSERVED", flags)
        self.assertIn("EXIF VS XMP TIMESTAMP DIFFERENCE", flags)
        self.assertIn("MAKERNOTES PRESENT", flags)
        self.assertIn("MULTIPLE SOFTWARE INDICATORS", flags)

        # Verify unknown proprietary numeric EXIF tag (0xC001) is preserved verbatim
        jpg_unk = os.path.join(self.tmp_dir, "unk_tag.jpg")
        u_img = Image.new("RGB", (120, 120), (80, 90, 100))
        u_exif = u_img.getexif()
        u_exif[0xC001] = "CustomVendorVal"
        u_img.save(jpg_unk, "JPEG", exif=u_exif)
        exam_unk = examine_evidence_metadata(jpg_unk, case_id="C1", evidence_id="E-UNK")
        self.assertIn("UNKNOWN TAGS PRESENT", exam_unk["summary"]["flags"])
        self.assertTrue(any("0xC001" in t[0] and "CustomVendorVal" in t[1] for t in exam_unk["exif"]["unknown_tags"]))

        # Ensure findings maintain Observed | Comparison | Interpretation | Limitation without forgery claim
        joined_findings = " ".join(f["explanation"] + " " + f["limitation"] for f in exam["findings"]).lower()
        self.assertIn("does not", joined_findings)
        self.assertNotIn("definitely forged", joined_findings)

    # ── Test Set D & E: Sync, DB Persistence, Correlation, Immutability, Reports ──

    def test_set_d_e_sync_cache_correlation_immutability_reports(self):
        case_id = "CASE-2026-888888"
        self.db.create_case({
            "case_id": case_id,
            "case_name": "Metadata Sync Test Case",
            "examiner": "Forensic Tester",
            "status": "OPEN",
        })

        # Evidence A: Delhi coordinates
        img_a = os.path.join(self.tmp_dir, "ev_a.jpg")
        _make_jpeg_with_piexif(
            img_a,
            color=(30, 80, 160),
            make="Nikon",
            model="D850",
            gps_ifd={
                piexif.GPSIFD.GPSLatitudeRef: b"N",
                piexif.GPSIFD.GPSLatitude: _deg_to_dms_rationals(28.6139),
                piexif.GPSIFD.GPSLongitudeRef: b"E",
                piexif.GPSIFD.GPSLongitude: _deg_to_dms_rationals(77.2090),
            },
        )
        sha_a_before = _sha256(img_a)

        # Evidence B: Mumbai coordinates, same camera make/model
        img_b = os.path.join(self.tmp_dir, "ev_b.jpg")
        _make_jpeg_with_piexif(
            img_b,
            color=(200, 90, 40),
            make="Nikon",
            model="D850",
            gps_ifd={
                piexif.GPSIFD.GPSLatitudeRef: b"N",
                piexif.GPSIFD.GPSLatitude: _deg_to_dms_rationals(19.0760),
                piexif.GPSIFD.GPSLongitudeRef: b"E",
                piexif.GPSIFD.GPSLongitude: _deg_to_dms_rationals(72.8777),
            },
        )
        sha_b_before = _sha256(img_b)

        case = CaseModel(case_id=case_id, case_name="Metadata Sync Test Case", examiner_name="Forensic Tester")
        ev_a = EvidenceModel(evidence_id="EVD-000001", case_id=case_id, name="ev_a.jpg", file_path=img_a, sha256=sha_a_before)
        doc_a = DocumentModel(file_path=img_a, file_name="ev_a.jpg", file_type="JPEG", sha256=sha_a_before)
        ev_b = EvidenceModel(evidence_id="EVD-000002", case_id=case_id, name="ev_b.jpg", file_path=img_b, sha256=sha_b_before)
        doc_b = DocumentModel(file_path=img_b, file_name="ev_b.jpg", file_type="JPEG", sha256=sha_b_before)
        self.db.add_evidence(ev_a.to_dict())
        self.db.add_evidence(ev_b.to_dict())

        page = MetadataPage()
        page.resize(1280, 800)

        def _load_and_wait(ctx):
            loop = QEventLoop()
            page.set_current_context(ctx)
            if page._active_worker and page._active_worker.isRunning():
                page._active_worker.finished_signal.connect(lambda _id, _p: loop.quit())
                QTimer.singleShot(12000, loop.quit)
                loop.exec_()
            QCoreApplication.processEvents()

        # 1. Select Image A -> verify A values & GPS
        _load_and_wait(CurrentDocumentContext(case=case, evidence=ev_a, document=doc_a))
        self.assertIsNotNone(page._current_exam_data)
        self.assertEqual(page._current_exam_data["evidence_id"], "EVD-000001")
        self.assertAlmostEqual(page._current_exam_data["gps"]["latitude"], 28.6139, places=3)

        # 2. Switch to Image B -> verify B updates & zero stale A GPS
        _load_and_wait(CurrentDocumentContext(case=case, evidence=ev_b, document=doc_b))
        self.assertEqual(page._current_exam_data["evidence_id"], "EVD-000002")
        self.assertAlmostEqual(page._current_exam_data["gps"]["latitude"], 19.0760, places=3)
        self.assertIn("19.076", page._gps_panel._fields["decimal"].text())

        # 3. Return to Image A -> verify cache hit & A values restored
        cached_a = self.db.get_cached_metadata_examination("EVD-000001", sha_a_before)
        self.assertIsNotNone(cached_a)
        # Wrong hash must NEVER return cached entry
        self.assertIsNone(self.db.get_cached_metadata_examination("EVD-000001", "0" * 64))

        _load_and_wait(CurrentDocumentContext(case=case, evidence=ev_a, document=doc_a))
        self.assertAlmostEqual(page._current_exam_data["gps"]["latitude"], 28.6139, places=3)
        page.close()

        # 4. Restart persistence simulation (reopen DB from disk)
        self.db.close()
        reopened_db = DatabaseService(self.db_path)
        try:
            restored_a = reopened_db.get_metadata_examination("EVD-000001")
            restored_b = reopened_db.get_metadata_examination("EVD-000002")
            self.assertAlmostEqual(restored_a["gps"]["latitude"], 28.6139, places=3)
            self.assertAlmostEqual(restored_b["gps"]["latitude"], 19.0760, places=3)

            # 5. Cross-Evidence Correlation within the same case
            case_exams = reopened_db.get_all_metadata_examinations_for_case(case_id)
            self.assertEqual(len(case_exams), 2)
            corr = correlate_case_metadata(case_exams)
            statuses = {r["field"]: r["status"] for r in corr["comparison_rows"]}
            self.assertEqual(statuses["Camera Make"], "MATCHING")
            self.assertEqual(statuses["Camera Model"], "MATCHING")
            self.assertEqual(statuses["GPS Coordinates"], "DIFFERENT")
            self.assertEqual(len(corr["gps_distances"]), 1)
            # Delhi -> Mumbai is ~1148 km
            self.assertGreater(corr["gps_distances"][0]["distance_km"], 1000.0)

            # 6. Original evidence immutability check (SHA-256 identical)
            self.assertEqual(_sha256(img_a), sha_a_before)
            self.assertEqual(_sha256(img_b), sha_b_before)

            # 7. Report Integration (TXT & PDF) + Standalone Metadata Exports
            db_mod._instance = reopened_db
            rpt_dir = os.path.join(self.tmp_dir, "reports")
            gen = ReportGenerator(rpt_dir)
            txt_rpt = gen.generate_text_report(case, ev_a)
            pdf_rpt = gen.generate_pdf_report(case, ev_a)
            with open(txt_rpt, "r", encoding="utf-8") as f:
                txt_body = f.read()
            self.assertIn("4C. METADATA & EXIF FORENSIC EXAMINATION", txt_body)
            self.assertIn("4D. GPS & LOCATION FORENSIC SUMMARY", txt_body)
            self.assertIn("28.6139", txt_body)
            self.assertTrue(os.path.exists(pdf_rpt) and os.path.getsize(pdf_rpt) > 200)

            json_out = os.path.join(self.tmp_dir, "m_export.json")
            txt_out = os.path.join(self.tmp_dir, "m_export.txt")
            self.assertTrue(export_metadata_to_json(restored_a["full_data"], json_out))
            self.assertTrue(export_metadata_to_txt(restored_a["full_data"], txt_out))
        finally:
            reopened_db.close()
            self.db = DatabaseService(self.db_path)
            db_mod._instance = self.db


if __name__ == "__main__":
    unittest.main()
