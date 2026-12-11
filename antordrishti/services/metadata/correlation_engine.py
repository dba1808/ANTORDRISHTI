"""
Antordrishti — Cross-Evidence Metadata Correlation Engine
Compares extracted forensic metadata across 2 or more evidence items strictly
within the same case (or explicitly requested set), referencing exact evidence IDs
and clearly distinguishing matching, differing, missing, and conflicting attributes.

Never claims common authorship or forgery solely from matching/differing metadata.
"""

import math
from typing import Dict, Any, List, Optional, Tuple


def _haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2.0) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2.0) ** 2
    return 2.0 * r * math.asin(min(1.0, math.sqrt(a)))


def _extract_profile_from_exam(exam_record: Dict[str, Any]) -> Dict[str, Any]:
    """Flatten key forensic metadata points from a DB `metadata_examinations` row or live exam_data dict."""
    # Support both live exam_data and DB row containing full_data
    full = exam_record.get("full_data") if "full_data" in exam_record else exam_record
    if not isinstance(full, dict):
        full = {}

    ev_id = exam_record.get("evidence_id") or full.get("evidence_id") or "UNKNOWN"
    fname = full.get("filename") or exam_record.get("file_path", "")
    if "/" in fname or "\\" in fname:
        import os
        fname = os.path.basename(fname)

    exif = full.get("exif", {}) or {}
    tag_dict = exif.get("tag_dict", {}) or {}
    gps = full.get("gps", {}) or {}
    sig = full.get("signature", {}) or {}
    icc = full.get("icc", {}) or {}
    cons = full.get("consistency", {}) or {}
    pdf = full.get("pdf", {}) or {}

    dims = exif.get("dimensions", {}) or {}
    w = dims.get("decoded_width")
    h = dims.get("decoded_height")
    dims_str = f"{w}×{h}" if w and h else "Not Available"

    cats = []
    if exif.get("present"):
        cats.append("EXIF")
    if full.get("xmp", {}).get("present"):
        cats.append("XMP")
    if full.get("iptc", {}).get("present"):
        cats.append("IPTC")
    if gps.get("present"):
        cats.append("GPS")
    if icc.get("present"):
        cats.append("ICC")
    if full.get("makernotes", {}).get("present"):
        cats.append("MakerNotes")
    if pdf.get("is_pdf"):
        cats.append("PDF")

    sw_list = cons.get("software_indicators") or []
    sw_str = "; ".join(sw_list) if sw_list else str(exif.get("software") or "Not Available")

    serial = str(
        exif.get("serial_number")
        or tag_dict.get("BodySerialNumber")
        or tag_dict.get("SerialNumber")
        or tag_dict.get("InternalSerialNumber")
        or "Not Available"
    )
    lens = str(exif.get("lens_model") or tag_dict.get("LensModel") or "Not Available")
    dt_orig = str(exif.get("dates", {}).get("DateTimeOriginal") or exif.get("dates", {}).get("DateTime") or "Not Available")

    return {
        "evidence_id": ev_id,
        "case_id": exam_record.get("case_id") or full.get("case_id") or "",
        "filename": fname,
        "format": str(sig.get("detected_format") or exam_record.get("detected_format") or "Unknown"),
        "dimensions": dims_str,
        "camera_make": str(exif.get("camera_make") or "Not Available"),
        "camera_model": str(exif.get("camera_model") or "Not Available"),
        "serial_number": serial,
        "lens_model": lens,
        "software": sw_str,
        "capture_datetime": dt_orig,
        "gps_lat": gps.get("latitude"),
        "gps_lon": gps.get("longitude"),
        "gps_coords": gps.get("copy_coords") or ("Not Available" if not gps.get("present") else gps.get("status", "Partial")),
        "icc_profile": str(icc.get("description") or "Not Available"),
        "categories": ", ".join(cats) if cats else "None",
    }


def correlate_case_metadata(exam_records: List[Dict[str, Any]]) -> Dict[str, Any]:
    """
    Compare metadata profiles across 2+ evidence records from the same case.
    Returns structured comparison rows, shared identifiers, GPS spatial distances,
    and neutral forensic notes.
    """
    profiles = [_extract_profile_from_exam(r) for r in exam_records if r]
    if len(profiles) < 2:
        return {
            "evidence_ids": [p["evidence_id"] for p in profiles],
            "profiles": profiles,
            "comparison_rows": [],
            "shared_identifiers": [],
            "gps_distances": [],
            "notes": ["Select at least two examined evidence items from the active case to perform correlation."],
        }

    fields: List[Tuple[str, str]] = [
        ("Detected Format", "format"),
        ("Decoded Dimensions", "dimensions"),
        ("Camera Make", "camera_make"),
        ("Camera Model", "camera_model"),
        ("Camera Serial Number", "serial_number"),
        ("Lens Model", "lens_model"),
        ("Software / Pipeline", "software"),
        ("Capture Timestamp (EXIF)", "capture_datetime"),
        ("GPS Coordinates", "gps_coords"),
        ("ICC Profile", "icc_profile"),
        ("Metadata Categories", "categories"),
    ]

    comparison_rows: List[Dict[str, Any]] = []
    shared_identifiers: List[str] = []

    for label, key in fields:
        vals_by_ev = {p["evidence_id"]: str(p.get(key, "Not Available")) for p in profiles}
        present_vals = [v for v in vals_by_ev.values() if v and v not in ("Not Available", "None", "")]
        unique_present = set(present_vals)

        if not present_vals:
            status = "MISSING"
        elif len(present_vals) < len(profiles):
            status = "PARTIAL / MISSING" if len(unique_present) <= 1 else "DIFFERENT & MISSING"
        elif len(unique_present) == 1:
            status = "MATCHING"
            if key in ("camera_make", "camera_model", "serial_number", "lens_model", "software", "icc_profile"):
                shared_identifiers.append(f"{label}: {next(iter(unique_present))}")
        else:
            status = "CONFLICTING" if key in ("camera_make", "camera_model", "serial_number") else "DIFFERENT"

        comparison_rows.append({
            "field": label,
            "status": status,
            "values": vals_by_ev,
        })

    # Pairwise GPS Haversine distances where valid coordinates exist on both
    gps_distances: List[Dict[str, Any]] = []
    for i in range(len(profiles)):
        for j in range(i + 1, len(profiles)):
            a, b = profiles[i], profiles[j]
            if (
                isinstance(a.get("gps_lat"), (int, float))
                and isinstance(a.get("gps_lon"), (int, float))
                and isinstance(b.get("gps_lat"), (int, float))
                and isinstance(b.get("gps_lon"), (int, float))
            ):
                dist_km = _haversine_km(a["gps_lat"], a["gps_lon"], b["gps_lat"], b["gps_lon"])
                gps_distances.append({
                    "ev_a": a["evidence_id"],
                    "ev_b": b["evidence_id"],
                    "distance_km": round(dist_km, 3),
                    "distance_m": round(dist_km * 1000.0, 1),
                })

    notes: List[str] = []
    if shared_identifiers:
        notes.append(
            "Shared metadata attributes observed across compared evidence: "
            + "; ".join(shared_identifiers[:5])
            + ". Shared metadata alone does NOT prove common authorship or the same physical device, as metadata can be cloned or normalized by software."
        )
    else:
        notes.append("No identical device, lens, or software identifiers shared across all compared evidence items.")

    for gd in gps_distances:
        notes.append(
            f"Recorded GPS distance between {gd['ev_a']} and {gd['ev_b']}: "
            f"{gd['distance_km']:.3f} km ({gd['distance_m']:.1f} m)."
        )

    return {
        "evidence_ids": [p["evidence_id"] for p in profiles],
        "profiles": profiles,
        "comparison_rows": comparison_rows,
        "shared_identifiers": shared_identifiers,
        "gps_distances": gps_distances,
        "notes": notes,
    }
