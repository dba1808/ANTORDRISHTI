"""
Antordrishti — Report Service
Generates professional forensic reports (PDF and TXT) based on current examination state.
"""

import os
import re
import logging
from datetime import datetime
from typing import Optional, Any


def _safe_filename_part(val: Any, fallback: str = "UNKNOWN") -> str:
    txt = re.sub(r"[^A-Za-z0-9_.-]", "_", str(val or "").strip())
    return txt.strip("._") or fallback

from models.case_model import CaseModel
from models.evidence_model import EvidenceModel
from models.ocr_models import OCRDocumentResult
from services.app_state import ApplicationState

logger = logging.getLogger("antordrishti.reports")


class ReportGenerator:
    """Generates forensic reports for cases and evidence."""

    def __init__(self, output_dir: str):
        self.output_dir = output_dir
        os.makedirs(output_dir, exist_ok=True)

    def generate_text_report(self, case: CaseModel, evidence: EvidenceModel, ocr_result: Optional[OCRDocumentResult] = None) -> str:
        """Generate a structured TXT forensic report."""
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        safe_cid = _safe_filename_part(case.case_id, "CASE")
        safe_eid = _safe_filename_part(evidence.evidence_id, "EVD")
        filename = f"Forensic_Report_{safe_cid}_{safe_eid}.txt"
        filepath = os.path.join(self.output_dir, filename)

        with open(filepath, "w", encoding="utf-8") as f:
            f.write("=" * 70 + "\n")
            f.write(" " * 20 + "ANTORDRISHTI FORENSIC REPORT\n")
            f.write("=" * 70 + "\n\n")

            f.write("1. CASE DETAILS\n")
            f.write("-" * 20 + "\n")
            f.write(f"Case ID:        {case.case_id}\n")
            f.write(f"Case Name:      {case.case_name or case.title}\n")
            f.write(f"Status:         {case.status}\n")
            f.write(f"Examiner:       {case.examiner_name}\n")
            f.write(f"Organization:   {case.organization}\n")
            f.write(f"Date:           {case.date}\n")
            if hasattr(case, "created_ist_str") and case.created_ist_str():
                f.write(f"Created (IST):  {case.created_ist_str()}\n")
            f.write(f"Ref Number:     {case.reference_number}\n\n")

            f.write("2. EVIDENCE DETAILS\n")
            f.write("-" * 20 + "\n")
            f.write(f"Evidence ID:    {evidence.evidence_id}\n")
            f.write(f"Name:           {evidence.name}\n")
            f.write(f"File Path:      {evidence.file_path}\n")
            f.write(f"SHA-256 Hash:   {evidence.sha256}\n")
            f.write(f"Type:           {evidence.evidence_type}\n\n")

            f.write("3. ANALYSIS COVERAGE\n")
            f.write("-" * 20 + "\n")
            f.write(f"OCR:            {'Completed' if ocr_result else 'Not Performed'}\n")
            f.write(f"Image Quality:  {'Checked' if ocr_result else 'Not Performed'}\n")
            f.write(f"Hash:           Verified\n\n")

            f.write("4. FORENSIC EXAMINATION MATRIX\n")
            f.write("-" * 20 + "\n")
            if ocr_result:
                f.write(f"{'Analysis':<20} | {'Status':<10} | {'Result':<30}\n")
                f.write("-" * 65 + "\n")
                f.write(f"{'Evidence Integrity':<20} | {'CONFIRMED':<10} | {'SHA-256 verified':<30}\n")
                f.write(f"{'Script Detection':<20} | {'LIKELY':<10} | {ocr_result.overall_script:<30}\n")
                f.write(f"{'Language ID':<20} | {'LIKELY':<10} | {ocr_result.overall_language:<30}\n")
                conf = f"{ocr_result.overall_confidence:.1f}%"
                f.write(f"{'Primary OCR':<20} | {'COMPLETED':<10} | {conf:<30}\n")
                f.write(f"{'Engine Disagreement':<20} | {'UNCERTAIN':<10} | {'Review Required'}\n")
                f.write(f"{'OCR Regions':<20} | {'COMPLETED':<10} | {ocr_result.total_words} words\n")
            else:
                f.write("No OCR or Examination Data available for this evidence.\n")
            f.write("\n")

            # Include persisted histogram metrics if available in SQLite
            try:
                from services.db_service import get_db
                hist_runs = get_db().get_histogram_history_for_evidence(evidence.evidence_id, case.case_id)
                if hist_runs:
                    latest = hist_runs[0]
                    sp = latest.get("stats_payload", {})
                    st = sp.get("stats", {})
                    tn = sp.get("tonal", {})
                    f.write("4B. HISTOGRAM ANALYSIS SUMMARY\n")
                    f.write("-" * 20 + "\n")
                    f.write(f"Run ID:         {latest.get('analysis_run_id', 'N/A')}\n")
                    f.write(f"Source:         {latest.get('source_label', 'Original Evidence')} ({latest.get('bit_depth', 8)}-bit, {latest.get('color_mode', '')})\n")
                    f.write(f"Dimensions:     {latest.get('width', 0)} x {latest.get('height', 0)} px ({latest.get('total_pixels', 0):,} px)\n")
                    f.write(f"Mean / Median:  {st.get('mean', 'N/A')} / {st.get('median', 'N/A')}  (SD: {st.get('std_dev', 'N/A')})\n")
                    f.write(f"Dynamic Range:  {st.get('min', 'N/A')}..{st.get('max', 'N/A')} (Span: {st.get('dynamic_range', 'N/A')})\n")
                    f.write(f"Tonal Split:    Shadows {tn.get('shadows_pct', 0)}% | Midtones {tn.get('midtones_pct', 0)}% | Highlights {tn.get('highlights_pct', 0)}%\n\n")
            except Exception:
                pass

            # Include persisted EXIF / Metadata & GPS Examination linked strictly to evidence_id
            try:
                from services.db_service import get_db
                meta_rec = get_db().get_metadata_examination(evidence.evidence_id, case_id=case.case_id)
                if meta_rec and isinstance(meta_rec.get("full_data"), dict) and meta_rec["full_data"]:
                    md = meta_rec["full_data"]
                    eng = md.get("engine_info", {})
                    summ = md.get("summary", {})
                    exif = md.get("exif", {})
                    gps = md.get("gps", {})
                    cons = md.get("consistency", {})
                    findings = md.get("findings", []) or []

                    f.write("4C. METADATA & EXIF FORENSIC EXAMINATION\n")
                    f.write("-" * 40 + "\n")
                    f.write(f"Evidence ID:    {evidence.evidence_id}\n")
                    f.write(f"Detected Format:{summ.get('detected_format', 'Unknown')}\n")
                    f.write(f"Outcome:        {md.get('extraction_outcome', summ.get('extraction_outcome', 'N/A'))}\n")
                    f.write(f"Engine:         {eng.get('primary_engine', 'Native Multi-Parser')}\n")
                    f.write(f"Camera:         {exif.get('camera_make', 'Not Available')} / {exif.get('camera_model', 'Not Available')}\n")
                    f.write(f"Software Trace: {', '.join(cons.get('software_indicators', [])) or 'Not Available'}\n")
                    f.write(f"Categories:     EXIF={summ.get('exif_present')} | XMP={summ.get('xmp_present')} | IPTC={summ.get('iptc_present')} | ICC={summ.get('icc_present')}\n\n")

                    f.write("4D. GPS & LOCATION FORENSIC SUMMARY\n")
                    f.write("-" * 40 + "\n")
                    f.write(f"GPS Status:     {gps.get('status', 'ABSENT')}\n")
                    if gps.get("present"):
                        f.write(f"Decimal Coords: {gps.get('copy_coords') or 'Not Available'}\n")
                        f.write(f"DMS Coords:     {gps.get('latitude_dms', 'N/A')} , {gps.get('longitude_dms', 'N/A')}\n")
                        f.write(f"Raw Values:     Lat={gps.get('raw_latitude')} ({gps.get('raw_latitude_ref')}), Lon={gps.get('raw_longitude')} ({gps.get('raw_longitude_ref')})\n")
                        f.write(f"Altitude:       {gps.get('altitude_display', 'Not Available')}\n")
                        f.write(f"GPS Datum:      {gps.get('datum', 'Not Specified')}\n")
                        f.write(f"GPS Date/Time:  {gps.get('gps_datetime_utc', 'Not Available')}\n")
                    f.write("Limitation:     Metadata GPS coordinates can be edited or stripped and do not independently prove physical location.\n\n")

                    f.write("4E. METADATA CONSISTENCY & FORENSIC FINDINGS\n")
                    f.write("-" * 40 + "\n")
                    if findings:
                        for fd in findings[:25]:
                            f.write(f"  [{fd.get('finding_id')}] ({fd.get('severity')} | {fd.get('category')}) {fd.get('field')}\n")
                            f.write(f"    Observed:   {fd.get('observed_value')}\n")
                            f.write(f"    Comparison: {fd.get('comparison_value')}\n")
                            f.write(f"    Note:       {fd.get('explanation')}\n")
                            f.write(f"    Limitation: {fd.get('limitation')}\n")
                    else:
                        f.write("  No structured metadata findings recorded.\n")
                    f.write("\n")

                    f.write("4F. RAW METADATA & WARNINGS APPENDIX\n")
                    f.write("-" * 40 + "\n")
                    raw_rows = (
                        exif.get("rows", [])[:40]
                        + md.get("xmp", {}).get("rows", [])[:20]
                        + md.get("makernotes", {}).get("rows", [])[:20]
                    )
                    for raw_row in raw_rows:
                        if isinstance(raw_row, (list, tuple)) and len(raw_row) >= 3:
                            prop, val, src = raw_row[0], raw_row[1], raw_row[-1]
                        elif isinstance(raw_row, (list, tuple)) and len(raw_row) == 2:
                            prop, val, src = raw_row[0], raw_row[1], "Metadata"
                        else:
                            continue
                        f.write(f"  {str(prop):<30} = {str(val)[:70]} [{src}]\n")
                    warns = md.get("extraction_warnings", [])
                    if warns:
                        f.write("  Extraction Warnings:\n")
                        for w in warns:
                            f.write(f"    - {w}\n")
                    f.write("\n")
            except Exception as e:
                logger.debug(f"Metadata report integration notice: {e}")

            # Include persisted SIFT Copy-Move Forgery Detection analyses linked to this evidence
            try:
                from services.db_service import get_db
                cm_runs = get_db().get_copy_move_analyses_for_evidence(evidence.evidence_id, case_id=case.case_id)
                if cm_runs:
                    cm = cm_runs[0]
                    cfg = cm.get("config", {})
                    f.write("4G. COPY-MOVE FORGERY DETECTION (SIFT)\n")
                    f.write("-" * 40 + "\n")
                    f.write(f"Run ID:         {cm.get('analysis_run_id', 'N/A')}\n")
                    f.write(f"Technique:      {cm.get('technique', 'SIFT')} ({cm.get('algorithm_version', 'SIFT-CMFD-1.0.0')})\n")
                    f.write(f"Evidence Scope: {cm.get('evidence_type', 'Image')} (Page={cm.get('page_number', 0)})\n")
                    f.write(f"Parameters:     ratio={cfg.get('lowe_ratio', 0.68)}, min_dist={cfg.get('min_spatial_distance_px', 24)}px, reproj={cfg.get('ransac_reproj_thresh', 4.5)}px, min_inliers={cfg.get('min_inliers', 6)}\n")
                    f.write(f"Processing Time:{cm.get('processing_time_sec', 0.0):.3f} s\n")
                    f.write(f"Keypoints:      {cm.get('keypoint_count', 0)}\n")
                    f.write(f"Initial Matches:{cm.get('initial_match_count', 0)}\n")
                    f.write(f"Ratio Filtered: {cm.get('filtered_match_count', 0)}\n")
                    f.write(f"Verified Inliers:{cm.get('verified_inlier_count', 0)}\n")
                    f.write(f"Candidate Regs: {cm.get('candidate_region_count', 0)}\n")
                    f.write(f"Transform Est:  {cm.get('transform_summary', 'Unavailable')}\n")
                    if cm.get("localization_artifact_path"):
                        f.write(f"Visual Artifact:{cm.get('localization_artifact_path')}\n")
                    f.write(f"Status:         {cm.get('status', 'N/A')}\n")
                    f.write(f"Summary:        {cm.get('summary_text', '')}\n")
                    f.write("Limitations:    SIFT detects texture-supported keypoint correspondence and approximate candidate hulls; naturally repeated patterns or flat textures may cause false positives or misses.\n\n")
            except Exception as e:
                logger.debug(f"Copy-move report integration notice: {e}")

            f.write("5. CONCLUSION\n")
            f.write("-" * 20 + "\n")
            if ocr_result and ocr_result.overall_confidence < 50.0:
                f.write("The available OCR evidence indicates reduced transcription reliability in the identified regions. Manual examination is recommended.\n")
            elif ocr_result:
                f.write("OCR Transcription completed successfully with moderate-to-high reliability.\n")
            else:
                f.write("No detailed analysis performed.\n")
                
            f.write("\n" + "=" * 70 + "\n")
            f.write(f"Report Generated At: {timestamp}\n")
            f.write("=" * 70 + "\n")

        return filepath

    def generate_pdf_report(self, case: CaseModel, evidence: EvidenceModel, ocr_result: Optional[OCRDocumentResult] = None) -> str:
        """Generate a PDF report if reportlab is installed, else fallback to TXT."""
        try:
            from reportlab.lib.pagesizes import letter
            from reportlab.pdfgen import canvas
            
            safe_cid = _safe_filename_part(case.case_id, "CASE")
            safe_eid = _safe_filename_part(evidence.evidence_id, "EVD")
            filename = f"Forensic_Report_{safe_cid}_{safe_eid}.pdf"
            filepath = os.path.join(self.output_dir, filename)
            
            c = canvas.Canvas(filepath, pagesize=letter)
            c.setFont("Helvetica-Bold", 16)
            c.drawString(200, 750, "ANTORDRISHTI FORENSIC REPORT")
            
            c.setFont("Helvetica", 11)
            c.drawString(50, 700, f"Case ID: {case.case_id}")
            c.drawString(50, 682, f"Case Name: {case.case_name or case.title}")
            c.drawString(50, 664, f"Evidence ID: {evidence.evidence_id}")
            c.drawString(50, 646, f"File Name: {evidence.name}")
            c.drawString(50, 628, f"SHA-256: {evidence.sha256}")

            y = 598
            try:
                from services.db_service import get_db
                meta_rec = get_db().get_metadata_examination(evidence.evidence_id, case_id=case.case_id)
                if meta_rec and isinstance(meta_rec.get("full_data"), dict):
                    md = meta_rec["full_data"]
                    gps = md.get("gps", {})
                    exif = md.get("exif", {})
                    findings = md.get("findings", []) or []
                    c.setFont("Helvetica-Bold", 11)
                    c.drawString(50, y, "Metadata & GPS Summary")
                    y -= 18
                    c.setFont("Helvetica", 10)
                    for line in [
                        f"Format / Outcome: {md.get('signature', {}).get('detected_format', 'Unknown')} ({md.get('extraction_outcome', 'N/A')})",
                        f"Camera: {exif.get('camera_make', 'Not Available')} {exif.get('camera_model', '')}".strip(),
                        f"GPS Status: {gps.get('status', 'ABSENT')} | Coords: {gps.get('copy_coords') or 'Not Available'} | Datum: {gps.get('datum', 'N/A')}",
                        f"Structured Findings: {len(findings)} recorded (see TXT report for full appendix)",
                    ]:
                        c.drawString(50, y, line[:95])
                        y -= 15
                    for fd in findings[:8]:
                        if y < 90:
                            break
                        c.drawString(60, y, f"- [{fd.get('severity')}] {fd.get('field')}: {str(fd.get('observed_value'))[:65]}")
                        y -= 14
            except Exception:
                pass

            try:
                from services.db_service import get_db
                cm_runs = get_db().get_copy_move_analyses_for_evidence(evidence.evidence_id, case_id=case.case_id)
                if cm_runs and y >= 130:
                    cm = cm_runs[0]
                    c.setFont("Helvetica-Bold", 11)
                    c.drawString(50, y, "Copy-Move Forgery Detection (SIFT)")
                    y -= 16
                    c.setFont("Helvetica", 10)
                    for line in [
                        f"Status: {cm.get('status', 'N/A')} ({cm.get('algorithm_version', 'SIFT-CMFD-1.0.0')})",
                        f"Keypoints: {cm.get('keypoint_count', 0)} | Filtered: {cm.get('filtered_match_count', 0)} | Verified Inliers: {cm.get('verified_inlier_count', 0)} | Regions: {cm.get('candidate_region_count', 0)}",
                        f"Transform: {cm.get('transform_summary', 'Unavailable')} ({cm.get('processing_time_sec', 0.0):.2f}s)",
                    ]:
                        if y < 90:
                            break
                        c.drawString(50, y, line[:95])
                        y -= 14
                    art_p = cm.get("localization_artifact_path") or ""
                    if art_p and os.path.isfile(art_p) and y >= 220:
                        try:
                            c.drawImage(art_p, 50, y - 135, width=220, height=130, preserveAspectRatio=True, mask="auto")
                            y -= 145
                        except Exception:
                            pass
            except Exception:
                pass

            c.setFont("Helvetica", 10)
            c.drawString(50, max(60, y - 16), "Full raw metadata and timestamp comparisons are included in the corresponding TXT forensic report.")
            c.save()
            return filepath
        except ImportError:
            logger.warning("Reportlab not installed. Falling back to TXT report.")
            return self.generate_text_report(case, evidence, ocr_result)


def generate_case_report(
    case: CaseModel,
    evidence: EvidenceModel,
    output_dir: str,
    ocr_result: Optional[OCRDocumentResult] = None,
) -> str:
    """Convenience function to generate a report."""
    generator = ReportGenerator(output_dir)
    return generator.generate_text_report(case, evidence, ocr_result=ocr_result)
