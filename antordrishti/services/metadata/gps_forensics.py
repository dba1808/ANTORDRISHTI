"""
Antordrishti — Forensic GPS Examination & Coordinate Validation
Extracts raw GPS tags, converts DMS/rationals accurately to decimal degrees,
validates coordinate ranges & hemisphere references, separates GPS UTC time
from camera-local timestamps, preserves datum information, and produces
factual, limitation-aware forensic findings.
"""

import math
import re
from typing import Dict, Any, List, Optional, Tuple


_DMS_REGEX = re.compile(
    r"""^\s*(?P<deg>[+-]?\d+(?:\.\d+)?)\s*(?:deg|°|d)?\s*"""
    r"""(?:(?P<min>\d+(?:\.\d+)?)\s*(?:['′m])?\s*)?"""
    r"""(?:(?P<sec>\d+(?:\.\d+)?)\s*(?:["″s])?)?\s*"""
    r"""(?P<ref>[NSEW])?\s*$""",
    re.IGNORECASE,
)


def _rational_to_float(val: Any) -> Optional[float]:
    """Safely convert Pillow IFDRational, (num, den) tuples, exifread Ratio, or numeric string to float."""
    if val is None:
        return None
    try:
        # piexif / raw (num, den) tuple
        if isinstance(val, (tuple, list)) and len(val) == 2 and all(isinstance(x, (int, float)) for x in val):
            num, den = float(val[0]), float(val[1])
            if den == 0.0:
                return None
            res = num / den
            return res if math.isfinite(res) else None
        # exifread Ratio or Fraction-like object
        if hasattr(val, "num") and hasattr(val, "den"):
            den = float(val.den)
            if den == 0.0:
                return None
            res = float(val.num) / den
            return res if math.isfinite(res) else None
        if hasattr(val, "numerator") and hasattr(val, "denominator"):
            den = float(val.denominator)
            if den == 0.0:
                return None
            res = float(val.numerator) / den
            return res if math.isfinite(res) else None
        res = float(val)
        return res if math.isfinite(res) else None
    except Exception:
        return None


def _parse_coordinate(raw_val: Any, raw_ref: Any, is_lat: bool) -> Dict[str, Any]:
    """
    Parse DMS tuple/list/string or decimal value into decimal degrees without losing raw text.
    Checks range, DMS sub-field bounds (< 60), and hemisphere reference consistency.
    """
    out: Dict[str, Any] = {
        "raw_value": repr(raw_val) if isinstance(raw_val, (tuple, list)) else ("" if raw_val is None else str(raw_val)),
        "raw_ref": "" if raw_ref is None else str(raw_ref).strip().strip("\x00"),
        "decimal": None,
        "dms_str": "Not Available",
        "valid": False,
        "partial_ref_missing": False,
        "sign_ref_conflict": False,
        "warnings": [],
    }
    if raw_val is None or str(raw_val).strip() == "":
        return out

    ref = out["raw_ref"].upper()
    valid_refs = ("N", "S") if is_lat else ("E", "W")
    if ref in ("NORTH",):
        ref = "N"
    elif ref in ("SOUTH",):
        ref = "S"
    elif ref in ("EAST",):
        ref = "E"
    elif ref in ("WEST",):
        ref = "W"

    if ref and ref not in valid_refs:
        out["warnings"].append(
            f"Invalid {'latitude' if is_lat else 'longitude'} hemisphere reference '{out['raw_ref']}'."
        )

    deg = min_v = sec = None
    decimal: Optional[float] = None
    embedded_ref = ""

    # Case 1: Tuple/list of 3 rationals/floats (D, M, S)
    if isinstance(raw_val, (tuple, list)) and len(raw_val) == 3 and not (
        len(raw_val) == 2 and all(isinstance(x, (int, float)) for x in raw_val)
    ):
        d = _rational_to_float(raw_val[0])
        m = _rational_to_float(raw_val[1])
        s = _rational_to_float(raw_val[2])
        if d is None or m is None or s is None:
            out["warnings"].append("Malformed DMS coordinate components (division by zero or non-finite).")
            return out
        deg, min_v, sec = d, m, s
        if m < 0 or m >= 60 or s < 0 or s >= 60:
            out["warnings"].append(f"DMS sub-components out of canonical [0, 60) range: {d}°, {m}', {s}\".")
        sign = -1.0 if (d < 0 or math.copysign(1.0, d) < 0) else 1.0
        decimal = sign * (abs(d) + abs(m) / 60.0 + abs(s) / 3600.0)

    # Case 2: Numeric decimal / single rational
    elif isinstance(raw_val, (int, float)) or (
        isinstance(raw_val, (tuple, list)) and len(raw_val) == 2 and all(isinstance(x, (int, float)) for x in raw_val)
    ) or hasattr(raw_val, "numerator") or hasattr(raw_val, "num"):
        val_f = _rational_to_float(raw_val)
        if val_f is None:
            out["warnings"].append("Non-finite numeric GPS coordinate.")
            return out
        decimal = val_f
        abs_d = abs(val_f)
        deg = int(abs_d)
        rem_m = (abs_d - deg) * 60.0
        min_v = int(rem_m)
        sec = (rem_m - min_v) * 60.0

    # Case 3: String (ExifTool DMS, XMP "40,26.767N", or decimal string)
    else:
        s_txt = str(raw_val).strip()
        # XMP comma style: "37,48.12N" or "37,48,7.2N"
        xmp_m = re.match(r"^([+-]?\d+(?:\.\d+)?)\s*,\s*(\d+(?:\.\d+)?)(?:\s*,\s*(\d+(?:\.\d+)?))?\s*([NSEW])?$", s_txt, re.I)
        if xmp_m:
            deg = float(xmp_m.group(1))
            min_v = float(xmp_m.group(2))
            sec = float(xmp_m.group(3)) if xmp_m.group(3) else 0.0
            embedded_ref = (xmp_m.group(4) or "").upper()
            if min_v < 0 or min_v >= 60 or sec < 0 or sec >= 60:
                out["warnings"].append(f"DMS sub-components out of canonical [0, 60) range.")
            is_neg = xmp_m.group(1).lstrip().startswith("-")
            sign = -1.0 if is_neg else 1.0
            decimal = sign * (abs(deg) + abs(min_v) / 60.0 + abs(sec) / 3600.0)
        else:
            # Try plain float first
            try:
                decimal = float(s_txt)
                if not math.isfinite(decimal):
                    out["warnings"].append("Non-finite float GPS string.")
                    return out
                abs_d = abs(decimal)
                deg = int(abs_d)
                rem_m = (abs_d - deg) * 60.0
                min_v = int(rem_m)
                sec = (rem_m - min_v) * 60.0
            except ValueError:
                m = _DMS_REGEX.match(s_txt)
                if not m:
                    out["warnings"].append(f"Unparseable GPS coordinate value: '{s_txt}'.")
                    return out
                deg = float(m.group("deg"))
                min_v = float(m.group("min")) if m.group("min") is not None else 0.0
                sec = float(m.group("sec")) if m.group("sec") is not None else 0.0
                embedded_ref = (m.group("ref") or "").upper()
                if min_v < 0 or min_v >= 60 or sec < 0 or sec >= 60:
                    out["warnings"].append(f"DMS sub-components out of canonical [0, 60) range.")
                is_neg = m.group("deg").lstrip().startswith("-")
                sign = -1.0 if is_neg else 1.0
                decimal = sign * (abs(deg) + abs(min_v) / 60.0 + abs(sec) / 3600.0)

    if decimal is None or not math.isfinite(decimal):
        out["warnings"].append("Could not convert GPS coordinate to finite decimal degrees.")
        return out

    effective_ref = ref or embedded_ref
    # Detect sign vs reference inconsistency cleanly without emitting valid=True with contradictory N/E sign
    if effective_ref in ("N", "E") and decimal < 0:
        out["warnings"].append(
            f"Sign/reference inconsistency: negative coordinate ({decimal:.6f}) paired with '{effective_ref}' hemisphere reference."
        )
        out["sign_ref_conflict"] = True
        out["decimal"] = round(decimal, 7)
        out["valid"] = False
        return out
    elif effective_ref in ("S", "W"):
        if decimal > 0:
            decimal = -decimal
    elif not effective_ref:
        out["partial_ref_missing"] = True
        out["warnings"].append(
            f"Missing {'GPSLatitudeRef (N/S)' if is_lat else 'GPSLongitudeRef (E/W)'}; sign taken directly from numeric value."
        )

    limit = 90.0 if is_lat else 180.0
    if abs(decimal) > limit:
        out["warnings"].append(
            f"Coordinate {decimal:.6f}° exceeds valid geographic bounds [-{limit:.0f}°, +{limit:.0f}°]."
        )
        out["decimal"] = round(decimal, 7)
        out["valid"] = False
        return out

    # Format clean DMS representation
    abs_val = abs(decimal)
    d_i = int(abs_val)
    m_f = (abs_val - d_i) * 60.0
    m_i = int(m_f)
    s_f = (m_f - m_i) * 60.0
    hemi = effective_ref if effective_ref in valid_refs else (
        ("S" if decimal < 0 else "N") if is_lat else ("W" if decimal < 0 else "E")
    )

    out["decimal"] = round(decimal, 7)
    out["dms_str"] = f"{d_i}° {m_i:02d}' {s_f:05.2f}\" {hemi}"
    out["effective_ref"] = hemi
    out["valid"] = True
    return out


def _format_gps_time(raw_time: Any) -> Optional[str]:
    """Normalize GPSTimeStamp tuple/string to HH:MM:SS UTC without seconds>=60 overflow."""
    if raw_time is None or str(raw_time).strip() == "":
        return None
    if isinstance(raw_time, (tuple, list)) and len(raw_time) >= 3:
        h = _rational_to_float(raw_time[0])
        m = _rational_to_float(raw_time[1])
        s = _rational_to_float(raw_time[2])
        if h is not None and m is not None and s is not None:
            if 0 <= h < 24 and 0 <= m < 60 and 0 <= s < 60.0:
                sec_i = min(59, int(round(s)))
                return f"{int(h):02d}:{int(m):02d}:{sec_i:02d} UTC"
    txt = str(raw_time).strip()
    m = re.match(r"^(\d{1,2}):(\d{1,2}):(\d{1,2}(?:\.\d+)?)", txt)
    if m:
        hh, mm, ss = int(m.group(1)), int(m.group(2)), float(m.group(3))
        if 0 <= hh < 24 and 0 <= mm < 60 and 0 <= ss < 60.0:
            sec_i = min(59, int(round(ss)))
            return f"{hh:02d}:{mm:02d}:{sec_i:02d} UTC"
    return txt


def _format_gps_date(raw_date: Any) -> Optional[str]:
    """Normalize GPSDateStamp (YYYY:MM:DD -> YYYY-MM-DD)."""
    if raw_date is None:
        return None
    txt = str(raw_date).strip().strip("\x00")
    if not txt:
        return None
    m = re.match(r"^(\d{4})[:\-](\d{2})[:\-](\d{2})", txt)
    if m:
        y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if 1970 <= y <= 2100 and 1 <= mo <= 12 and 1 <= d <= 31:
            return f"{y:04d}-{mo:02d}-{d:02d}"
    return txt


def _decode_bytes_field(val: Any) -> str:
    """Decode ASCII/UNICODE/bytes GPS text fields such as GPSProcessingMethod."""
    if val is None:
        return ""
    if isinstance(val, (bytes, bytearray)):
        b = bytes(val)
        for prefix in (b"ASCII\x00\x00\x00", b"UNICODE\x00", b"JIS\x00\x00\x00\x00\x00"):
            if b.startswith(prefix):
                b = b[len(prefix):]
                break
        return b.decode("utf-8", errors="replace").strip("\x00 ").strip()
    return str(val).strip("\x00 ").strip()


def analyze_gps_metadata(
    gps_raw_tags: Dict[str, Any],
    xmp_rows: Optional[List[Tuple[str, str, str]]] = None,
    exiftool_groups: Optional[Dict[str, Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """
    Perform complete forensic GPS inspection, DMS->Decimal conversion, validation,
    and factual interpretation without fabricating coordinates or assuming unrecorded datum.
    """
    merged: Dict[str, Any] = dict(gps_raw_tags or {})

    # Supplement from ExifTool -G1 groups (IFD0, ExifIFD, GPS, XMP*, Composite) if native GPS absent/empty
    if exiftool_groups:
        for grp_name, grp in exiftool_groups.items():
            if not isinstance(grp, dict):
                continue
            if grp_name in ("EXIF", "IFD0", "ExifIFD", "IFD1", "GPS", "Composite") or grp_name.startswith("XMP"):
                for k, v in grp.items():
                    if k.startswith("GPS") and (k not in merged or merged[k] in (None, "")):
                        merged[k] = v
                if "GPSPosition" in grp and "GPSLatitude" not in merged and "GPSLongitude" not in merged:
                    pos_txt = str(grp.get("GPSPosition") or "")
                    if "," in pos_txt:
                        parts = [p.strip() for p in pos_txt.split(",", 1)]
                        if len(parts) == 2 and parts[0] and parts[1]:
                            merged["GPSLatitude"] = parts[0]
                            merged["GPSLongitude"] = parts[1]

    # Supplement from XMP rows if GPS tags appear there
    if xmp_rows:
        for prop, val, _src in xmp_rows:
            short = prop.split(":")[-1]
            if short.startswith("GPS") and (short not in merged or merged[short] in (None, "")):
                merged[short] = val

    if not merged:
        return {
            "status": "ABSENT",
            "present": False,
            "valid": False,
            "partial": False,
            "latitude": None,
            "longitude": None,
            "latitude_dms": "Not Available",
            "longitude_dms": "Not Available",
            "raw_latitude": "Not Available",
            "raw_latitude_ref": "Not Available",
            "raw_longitude": "Not Available",
            "raw_longitude_ref": "Not Available",
            "altitude_m": None,
            "altitude_display": "Not Available",
            "raw_altitude": "Not Available",
            "raw_altitude_ref": "Not Available",
            "datum": "Not Available",
            "datum_verified": False,
            "gps_date": "Not Available",
            "gps_time": "Not Available",
            "gps_datetime_utc": "Not Available",
            "direction_display": "Not Available",
            "speed_display": "Not Available",
            "version_id": "Not Available",
            "processing_method": "Not Available",
            "area_information": "Not Available",
            "satellites": "Not Available",
            "dop": "Not Available",
            "raw_tags": {},
            "rows": [("GPS Status", "GPS information not available in source evidence.", "EXIF GPS")],
            "warnings": [],
            "findings": [
                "GPS information not available in source evidence. Absence of GPS metadata does not indicate tampering; location tagging may have been disabled or stripped during export."
            ],
            "copy_lat": "",
            "copy_lon": "",
            "copy_coords": "",
            "copy_summary": "GPS information not available in source evidence.",
        }

    warnings: List[str] = []
    findings: List[str] = []

    lat_raw = merged.get("GPSLatitude")
    lat_ref = merged.get("GPSLatitudeRef")
    lon_raw = merged.get("GPSLongitude")
    lon_ref = merged.get("GPSLongitudeRef")

    lat_parsed = _parse_coordinate(lat_raw, lat_ref, is_lat=True)
    lon_parsed = _parse_coordinate(lon_raw, lon_ref, is_lat=False)
    warnings.extend(lat_parsed["warnings"])
    warnings.extend(lon_parsed["warnings"])

    has_lat_raw = lat_raw is not None and str(lat_raw).strip() != ""
    has_lon_raw = lon_raw is not None and str(lon_raw).strip() != ""
    lat_val = lat_parsed["decimal"] if lat_parsed["valid"] else None
    lon_val = lon_parsed["decimal"] if lon_parsed["valid"] else None

    if lat_parsed.get("sign_ref_conflict") or lon_parsed.get("sign_ref_conflict"):
        status = "INVALID"
        lat_val = None
        lon_val = None
        findings.append("GPS coordinate sign contradicts its hemisphere reference and was flagged invalid.")
    elif lat_val is not None and lon_val is not None:
        status = "PRESENT"
        findings.append(
            f"Valid WGS-range geographic coordinates extracted ({lat_val:.6f}, {lon_val:.6f}). "
            "GPS coordinates reflect embedded metadata only and do not independently prove physical capture location."
        )
        if abs(lat_val) < 1e-6 and abs(lon_val) < 1e-6:
            warnings.append("Coordinates resolve to (0.0, 0.0) Null Island — often indicates uninitialized GPS hardware.")
            findings.append("Coordinate value (0.0, 0.0) detected; review whether GPS receiver had a valid fix.")
    elif has_lat_raw or has_lon_raw:
        lat_invalid = has_lat_raw and not lat_parsed["valid"]
        lon_invalid = has_lon_raw and not lon_parsed["valid"]
        if lat_invalid or lon_invalid:
            status = "INVALID"
            findings.append("GPS coordinate fields are present but contain invalid or out-of-range values.")
        else:
            status = "PARTIAL"
            missing_axis = "longitude" if lat_val is not None else "latitude"
            findings.append(
                f"GPS metadata is partially present ({missing_axis} missing); full coordinate pair cannot be plotted."
            )
    else:
        status = "PARTIAL"
        findings.append("Auxiliary GPS tags exist without latitude/longitude coordinate fields.")

    # Altitude & AltitudeRef
    alt_raw = merged.get("GPSAltitude")
    alt_ref_raw = merged.get("GPSAltitudeRef")
    alt_m: Optional[float] = None
    alt_display = "Not Available"
    raw_alt_ref_str = "Not Available"
    if alt_raw is not None and str(alt_raw).strip() != "":
        alt_f = _rational_to_float(alt_raw)
        ref_int: Optional[int] = None
        if alt_ref_raw is not None:
            if isinstance(alt_ref_raw, (bytes, bytearray)) and len(alt_ref_raw) > 0:
                ref_int = int(alt_ref_raw[0])
            else:
                try:
                    ref_int = int(float(str(alt_ref_raw).strip()))
                except Exception:
                    s_ref = str(alt_ref_raw).lower()
                    if "below" in s_ref:
                        ref_int = 1
                    elif "above" in s_ref:
                        ref_int = 0
        if ref_int == 1:
            raw_alt_ref_str = "1 (Below Sea Level)"
        elif ref_int == 0:
            raw_alt_ref_str = "0 (Above Sea Level)"
        elif alt_ref_raw is not None:
            raw_alt_ref_str = str(alt_ref_raw)

        if alt_f is not None:
            if ref_int == 1 and alt_f > 0:
                alt_f = -alt_f
            alt_m = round(alt_f, 2)
            alt_display = f"{alt_m:.2f} m ({'Below Sea Level' if alt_m < 0 else 'Above Sea Level'})"

    # Datum
    datum_raw = merged.get("GPSMapDatum")
    datum_str = str(datum_raw).strip().strip("\x00") if datum_raw else ""
    datum_verified = bool(datum_str)
    if not datum_verified:
        datum_str = "Not Specified (Datum Missing)"
        findings.append(
            "GPSMapDatum tag is absent; geodetic datum (e.g., WGS-84) is NOT verified from the file."
        )

    # Date / Time (UTC)
    gps_date_norm = _format_gps_date(merged.get("GPSDateStamp")) or "Not Available"
    gps_time_norm = _format_gps_time(merged.get("GPSTimeStamp")) or "Not Available"
    if gps_date_norm != "Not Available" and gps_time_norm != "Not Available":
        gps_dt_utc = f"{gps_date_norm} {gps_time_norm}"
        findings.append(f"GPS UTC timestamp recorded independently ({gps_dt_utc}).")
    elif gps_date_norm != "Not Available" or gps_time_norm != "Not Available":
        gps_dt_utc = f"{gps_date_norm} {gps_time_norm}".replace("Not Available", "").strip()
        findings.append("Partial GPS date/time metadata available.")
    else:
        gps_dt_utc = "Not Available"
        findings.append("GPS date/time stamp is unavailable.")

    # Direction & Speed
    dir_raw = merged.get("GPSImgDirection")
    dir_ref = str(merged.get("GPSImgDirectionRef") or "").strip()
    dir_val = _rational_to_float(dir_raw) if dir_raw is not None else None
    if dir_val is not None:
        ref_lbl = {"T": "True North", "M": "Magnetic North"}.get(dir_ref.upper(), dir_ref or "Unspecified Ref")
        dir_disp = f"{dir_val:.1f}° ({ref_lbl})"
    else:
        dir_disp = "Not Available"

    spd_raw = merged.get("GPSSpeed")
    spd_ref = str(merged.get("GPSSpeedRef") or "").strip().upper()
    spd_val = _rational_to_float(spd_raw) if spd_raw is not None else None
    if spd_val is not None:
        unit = {"K": "km/h", "M": "mph", "N": "knots"}.get(spd_ref, spd_ref or "units")
        spd_disp = f"{spd_val:.2f} {unit}"
    else:
        spd_disp = "Not Available"

    # Additional auxiliary GPS tags
    ver_raw = merged.get("GPSVersionID")
    if isinstance(ver_raw, (bytes, bytearray, tuple, list)):
        ver_disp = ".".join(str(x) for x in ver_raw)
    elif ver_raw is not None:
        ver_disp = str(ver_raw)
    else:
        ver_disp = "Not Available"

    proc_method = _decode_bytes_field(merged.get("GPSProcessingMethod")) or "Not Available"
    area_info = _decode_bytes_field(merged.get("GPSAreaInformation")) or "Not Available"
    sats = _decode_bytes_field(merged.get("GPSSatellites")) or "Not Available"
    dop_f = _rational_to_float(merged.get("GPSDOP"))
    dop_disp = f"{dop_f:.2f}" if dop_f is not None else (
        str(merged.get("GPSDOP")) if merged.get("GPSDOP") else "Not Available"
    )

    # Build clean Property | Value | Source rows keeping RAW + NORMALIZED visible
    rows: List[Tuple[str, str, str]] = [
        ("GPS Extraction Status", status, "GPS Validator"),
        ("Decimal Latitude", f"{lat_val:.7f}" if lat_val is not None else "Not Available", "GPS Normalized"),
        ("Decimal Longitude", f"{lon_val:.7f}" if lon_val is not None else "Not Available", "GPS Normalized"),
        ("DMS Latitude", lat_parsed["dms_str"], "GPS Normalized"),
        ("DMS Longitude", lon_parsed["dms_str"], "GPS Normalized"),
        ("Raw GPSLatitude", lat_parsed["raw_value"] or "Not Available", "EXIF GPS (Raw)"),
        ("Raw GPSLatitudeRef", lat_parsed["raw_ref"] or "Not Available", "EXIF GPS (Raw)"),
        ("Raw GPSLongitude", lon_parsed["raw_value"] or "Not Available", "EXIF GPS (Raw)"),
        ("Raw GPSLongitudeRef", lon_parsed["raw_ref"] or "Not Available", "EXIF GPS (Raw)"),
        ("Altitude", alt_display, "GPS Normalized"),
        ("Raw GPSAltitude", str(alt_raw) if alt_raw is not None else "Not Available", "EXIF GPS (Raw)"),
        ("Raw GPSAltitudeRef", raw_alt_ref_str, "EXIF GPS (Raw)"),
        ("GPS Map Datum", datum_str, "EXIF GPS"),
        ("GPS Date (UTC)", gps_date_norm, "EXIF GPS"),
        ("GPS Time (UTC)", gps_time_norm, "EXIF GPS"),
        ("Image Direction", dir_disp, "EXIF GPS"),
        ("Speed", spd_disp, "EXIF GPS"),
        ("GPS Version ID", ver_disp, "EXIF GPS"),
        ("Processing Method", proc_method, "EXIF GPS"),
        ("Area Information", area_info, "EXIF GPS"),
        ("Satellites", sats, "EXIF GPS"),
        ("DOP (Dilution of Precision)", dop_disp, "EXIF GPS"),
    ]

    # Preserve any remaining exotic GPS tags not covered above
    known_keys = {
        "GPSLatitude", "GPSLatitudeRef", "GPSLongitude", "GPSLongitudeRef",
        "GPSAltitude", "GPSAltitudeRef", "GPSMapDatum", "GPSDateStamp", "GPSTimeStamp",
        "GPSImgDirection", "GPSImgDirectionRef", "GPSSpeed", "GPSSpeedRef",
        "GPSVersionID", "GPSProcessingMethod", "GPSAreaInformation", "GPSSatellites", "GPSDOP",
    }
    raw_tags_str: Dict[str, str] = {}
    for gk, gv in sorted(merged.items()):
        s_gv = _decode_bytes_field(gv) if isinstance(gv, (bytes, bytearray)) else str(gv)
        raw_tags_str[str(gk)] = s_gv
        if gk not in known_keys:
            rows.append((str(gk), s_gv, "EXIF GPS (Additional)"))

    copy_lat = f"{lat_val:.7f}" if lat_val is not None else ""
    copy_lon = f"{lon_val:.7f}" if lon_val is not None else ""
    copy_coords = f"{copy_lat}, {copy_lon}" if (copy_lat and copy_lon) else ""
    copy_summary = (
        f"GPS Status: {status}\n"
        f"Decimal Coordinates: {copy_coords or 'Not Available'}\n"
        f"DMS Latitude: {lat_parsed['dms_str']}\n"
        f"DMS Longitude: {lon_parsed['dms_str']}\n"
        f"Altitude: {alt_display}\n"
        f"GPS Datum: {datum_str}\n"
        f"GPS UTC Timestamp: {gps_dt_utc}\n"
        f"Direction: {dir_disp}\n"
        f"Speed: {spd_disp}"
    )

    return {
        "status": status,
        "present": True,
        "valid": status == "PRESENT",
        "partial": status == "PARTIAL",
        "latitude": lat_val,
        "longitude": lon_val,
        "latitude_dms": lat_parsed["dms_str"],
        "longitude_dms": lon_parsed["dms_str"],
        "raw_latitude": lat_parsed["raw_value"] or "Not Available",
        "raw_latitude_ref": lat_parsed["raw_ref"] or "Not Available",
        "raw_longitude": lon_parsed["raw_value"] or "Not Available",
        "raw_longitude_ref": lon_parsed["raw_ref"] or "Not Available",
        "altitude_m": alt_m,
        "altitude_display": alt_display,
        "raw_altitude": str(alt_raw) if alt_raw is not None else "Not Available",
        "raw_altitude_ref": raw_alt_ref_str,
        "datum": datum_str,
        "datum_verified": datum_verified,
        "gps_date": gps_date_norm,
        "gps_time": gps_time_norm,
        "gps_datetime_utc": gps_dt_utc,
        "direction_display": dir_disp,
        "speed_display": spd_disp,
        "version_id": ver_disp,
        "processing_method": proc_method,
        "area_information": area_info,
        "satellites": sats,
        "dop": dop_disp,
        "raw_tags": raw_tags_str,
        "rows": rows,
        "warnings": list(dict.fromkeys(warnings)),
        "findings": list(dict.fromkeys(findings)),
        "copy_lat": copy_lat,
        "copy_lon": copy_lon,
        "copy_coords": copy_coords,
        "copy_summary": copy_summary,
    }
