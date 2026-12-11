"""
Antordrishti — Metadata Normalization, ICC/MakerNotes/Thumbnail Extraction,
Rule-Based Forensic Consistency & Structured Findings Engine.

Strict Forensic Principles:
1. Never overwrite or discard original raw tag names or raw values.
2. Never fabricate missing metadata or default GPS/camera attributes.
3. Separate Observed Fact | Comparison | Interpretation | Limitation.
4. Never conclude forgery or authenticity solely from metadata.
"""

import base64
import hashlib
import io
import logging
import math
import os
import re
import struct
from datetime import datetime, timezone
from typing import Dict, Any, List, Optional, Tuple

logger = logging.getLogger("antordrishti.metadata.validation")

_EDITING_SOFTWARE_TOKENS = (
    "photoshop", "gimp", "lightroom", "canva", "illustrator",
    "paint", "snapseed", "affinity", "corel", "pixlr", "imagemagick",
    "pillow", "opencv", "exiftool", "adobe", "acrobat", "foxit", "libreoffice"
)

_ORIENTATION_LABELS = {
    1: "1 (Horizontal / Normal)",
    2: "2 (Mirror Horizontal)",
    3: "3 (Rotate 180°)",
    4: "4 (Mirror Vertical)",
    5: "5 (Mirror Horizontal & Rotate 270° CW)",
    6: "6 (Rotate 90° CW)",
    7: "7 (Mirror Horizontal & Rotate 90° CW)",
    8: "8 (Rotate 270° CW)",
}

_METERING_MODES = {
    0: "Unknown", 1: "Average", 2: "Center-weighted average",
    3: "Spot", 4: "Multi-spot", 5: "Pattern / Matrix", 6: "Partial", 255: "Other",
}

_EXPOSURE_PROGRAMS = {
    0: "Not defined", 1: "Manual", 2: "Normal program", 3: "Aperture priority",
    4: "Shutter priority", 5: "Creative program", 6: "Action program",
    7: "Portrait mode", 8: "Landscape mode",
}


# ── Helpers for safe numeric & timestamp normalization ─────────

def _to_float(val: Any) -> Optional[float]:
    if val is None:
        return None
    try:
        if isinstance(val, (tuple, list)) and len(val) == 2 and all(isinstance(x, (int, float)) for x in val):
            return None if float(val[1]) == 0.0 else float(val[0]) / float(val[1])
        if hasattr(val, "numerator") and hasattr(val, "denominator"):
            return None if float(val.denominator) == 0.0 else float(val.numerator) / float(val.denominator)
        if hasattr(val, "num") and hasattr(val, "den"):
            return None if float(val.den) == 0.0 else float(val.num) / float(val.den)
        res = float(val)
        return res if math.isfinite(res) else None
    except Exception:
        return None


def normalize_timestamp_str(raw: Any) -> Tuple[str, str, bool]:
    """
    Normalize a metadata timestamp while returning timezone note and validity flag.
    Returns (normalized_str, tz_note, is_valid_parse).
    """
    if raw is None:
        return "Not Available", "Missing", False
    txt = str(raw).strip().strip("\x00")
    if not txt or txt == "Not Available":
        return "Not Available", "Missing", False

    # PDF date: D:YYYYMMDDHHmmSS+HH'mm'
    pdf_m = re.match(
        r"^D:(\d{4})(\d{2})?(\d{2})?(\d{2})?(\d{2})?(\d{2})?([+-Z])?(\d{2})?'?(\d{2})?'?",
        txt,
    )
    if pdf_m:
        y = int(pdf_m.group(1))
        mo = int(pdf_m.group(2) or 1)
        d = int(pdf_m.group(3) or 1)
        hh = int(pdf_m.group(4) or 0)
        mm = int(pdf_m.group(5) or 0)
        ss = int(pdf_m.group(6) or 0)
        tz_sgn = pdf_m.group(7)
        tz_h = pdf_m.group(8)
        tz_m = pdf_m.group(9)
        try:
            dt = datetime(y, mo, d, hh, mm, ss)
            if tz_sgn == "Z":
                tz_note = "UTC (Z)"
            elif tz_sgn in ("+", "-") and tz_h:
                tz_note = f"UTC{tz_sgn}{tz_h}:{tz_m or '00'}"
            else:
                tz_note = "No timezone encoded in field"
            return dt.strftime("%Y-%m-%d %H:%M:%S"), tz_note, True
        except ValueError:
            return txt, "Invalid calendar fields", False

    # EXIF: YYYY:MM:DD HH:MM:SS[.subsec][+/-HH:MM]
    exif_m = re.match(
        r"^(\d{4})[:\-](\d{2})[:\-](\d{2})(?:[ T](\d{2}):(\d{2}):(\d{2})(?:\.(\d+))?)?(?:\s*(Z|[+-]\d{2}:?\d{2}))?",
        txt,
    )
    if exif_m:
        y, mo, d = int(exif_m.group(1)), int(exif_m.group(2)), int(exif_m.group(3))
        hh = int(exif_m.group(4) or 0)
        mm = int(exif_m.group(5) or 0)
        ss = int(exif_m.group(6) or 0)
        sub = exif_m.group(7)
        tz_raw = exif_m.group(8)
        try:
            dt = datetime(y, mo, d, hh, mm, ss)
            norm = dt.strftime("%Y-%m-%d %H:%M:%S") + (f".{sub}" if sub else "")
            tz_note = f"Timezone encoded: {tz_raw}" if tz_raw else "No timezone encoded in field"
            return norm, tz_note, True
        except ValueError:
            return txt, "Invalid calendar date/time", False

    # IPTC YYYYMMDD
    if re.match(r"^\d{8}$", txt):
        try:
            dt = datetime.strptime(txt, "%Y%m%d")
            return dt.strftime("%Y-%m-%d"), "Date only (no timezone)", True
        except ValueError:
            return txt, "Invalid IPTC date", False

    return txt, "Unrecognized timestamp format", False


def _parse_dt_naive(raw: Any) -> Optional[datetime]:
    norm, _, ok = normalize_timestamp_str(raw)
    if not ok:
        return None
    base = norm.split(".")[0].strip()
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
        try:
            return datetime.strptime(base, fmt)
        except ValueError:
            continue
    return None


# ── ICC & Color Profile Extraction ─────────────────────────────

def _extract_icc_bytes_from_file(file_path: str) -> bytes:
    """Safely obtain raw ICC profile bytes using Pillow or JPEG APP2 markers."""
    try:
        from PIL import Image
        with Image.open(file_path) as img:
            icc = img.info.get("icc_profile")
            if isinstance(icc, (bytes, bytearray)) and len(icc) >= 128:
                return bytes(icc)
    except Exception:
        pass

    # Manual JPEG APP2 ICC_PROFILE scan
    try:
        with open(file_path, "rb") as f:
            data = f.read(2 * 1024 * 1024)
        if data.startswith(b"\xFF\xD8"):
            chunks: Dict[int, bytes] = {}
            pos = 2
            while pos + 4 <= len(data):
                if data[pos] != 0xFF:
                    pos += 1
                    continue
                while pos < len(data) and data[pos] == 0xFF:
                    pos += 1
                if pos >= len(data):
                    break
                marker = data[pos]
                pos += 1
                if marker == 0xDA:
                    break
                if marker in (0xD8, 0xD9, 0x00) or (0xD0 <= marker <= 0xD7):
                    continue
                if pos + 2 > len(data):
                    break
                seg_len = struct.unpack(">H", data[pos:pos + 2])[0]
                if seg_len < 2:
                    break
                payload = data[pos + 2:pos + seg_len]
                if marker == 0xE2 and payload.startswith(b"ICC_PROFILE\x00") and len(payload) > 14:
                    seq = payload[12]
                    chunks[seq] = payload[14:]
                pos += seg_len
            if chunks:
                return b"".join(chunks[k] for k in sorted(chunks))
    except Exception:
        pass
    return b""


def extract_icc_profile(
    file_path: str,
    exiftool_groups: Optional[Dict[str, Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Extract and decode embedded ICC color profile metadata."""
    res: Dict[str, Any] = {
        "present": False,
        "profile_size": 0,
        "description": "Not Available",
        "color_space": "Not Available",
        "pcs": "Not Available",
        "version": "Not Available",
        "device_class": "Not Available",
        "manufacturer": "Not Available",
        "platform": "Not Available",
        "creation_date": "Not Available",
        "sha256": "",
        "rows": [],
    }

    icc_bytes = _extract_icc_bytes_from_file(file_path)
    if len(icc_bytes) >= 128:
        res["present"] = True
        res["profile_size"] = len(icc_bytes)
        res["sha256"] = hashlib.sha256(icc_bytes).hexdigest()

        size = struct.unpack(">I", icc_bytes[0:4])[0]
        cmm = icc_bytes[4:8].decode("ascii", errors="replace").strip("\x00 ")
        ver_maj = icc_bytes[8]
        ver_min = (icc_bytes[9] >> 4) & 0x0F
        ver_bug = icc_bytes[9] & 0x0F
        dev_class = icc_bytes[12:16].decode("ascii", errors="replace").strip("\x00 ")
        color_sp = icc_bytes[16:20].decode("ascii", errors="replace").strip("\x00 ")
        pcs = icc_bytes[20:24].decode("ascii", errors="replace").strip("\x00 ")
        yy, mo, dd, hh, mi, ss = struct.unpack(">HHHHHH", icc_bytes[24:36])
        platform = icc_bytes[40:44].decode("ascii", errors="replace").strip("\x00 ")
        mfg = icc_bytes[48:52].decode("ascii", errors="replace").strip("\x00 ")

        res["version"] = f"{ver_maj}.{ver_min}.{ver_bug}"
        res["device_class"] = dev_class or "Unknown"
        res["color_space"] = color_sp or "Unknown"
        res["pcs"] = pcs or "Unknown"
        res["platform"] = platform or "Not Specified"
        res["manufacturer"] = mfg or "Not Specified"
        if 1980 <= yy <= 2100 and 1 <= mo <= 12 and 1 <= dd <= 31:
            res["creation_date"] = f"{yy:04d}-{mo:02d}-{dd:02d} {hh:02d}:{mi:02d}:{ss:02d}"

        # Parse tag table for 'desc' / 'cprt'
        if len(icc_bytes) >= 132:
            tag_count = struct.unpack(">I", icc_bytes[128:132])[0]
            for i in range(min(tag_count, 64)):
                off_base = 132 + i * 12
                if off_base + 12 > len(icc_bytes):
                    break
                sig = icc_bytes[off_base:off_base + 4].decode("ascii", errors="replace")
                t_off, t_len = struct.unpack(">II", icc_bytes[off_base + 4:off_base + 12])
                if t_off + t_len <= len(icc_bytes) and t_len >= 12:
                    t_data = icc_bytes[t_off:t_off + t_len]
                    type_sig = t_data[0:4]
                    txt = ""
                    if sig == "desc":
                        if type_sig == b"desc" and len(t_data) >= 12:
                            ascii_len = struct.unpack(">I", t_data[8:12])[0]
                            txt = t_data[12:12 + min(ascii_len, len(t_data) - 12)].decode("ascii", errors="replace").strip("\x00 ")
                        elif type_sig == b"mluc" and len(t_data) >= 28:
                            str_len, str_off = struct.unpack(">II", t_data[20:28])
                            if str_off + str_len <= len(t_data):
                                txt = t_data[str_off:str_off + str_len].decode("utf-16-be", errors="replace").strip("\x00 ")
                        if txt:
                            res["description"] = txt
                    elif sig == "cprt" and type_sig == b"text":
                        c_txt = t_data[8:].decode("ascii", errors="replace").strip("\x00 ")
                        if c_txt:
                            res["rows"].append(("ICC Profile Copyright", c_txt, "ICC Tag (cprt)"))

        res["rows"] = [
            ("ICC Profile Present", "YES", "ICC Profile"),
            ("Profile Description", res["description"], "ICC Tag (desc)"),
            ("Color Space", res["color_space"], "ICC Header"),
            ("Profile Connection Space", res["pcs"], "ICC Header"),
            ("ICC Version", res["version"], "ICC Header"),
            ("Device Class", res["device_class"], "ICC Header"),
            ("Primary Platform", res["platform"], "ICC Header"),
            ("Device Manufacturer", res["manufacturer"], "ICC Header"),
            ("CMM Type", cmm or "Not Specified", "ICC Header"),
            ("Profile Creation Date", res["creation_date"], "ICC Header"),
            ("Declared / Actual Size", f"{size:,} / {len(icc_bytes):,} bytes", "ICC Binary"),
            ("ICC Profile SHA-256", res["sha256"], "ICC Integrity"),
        ] + res["rows"]
    elif exiftool_groups and exiftool_groups.get("ICC_Profile"):
        icc_grp = exiftool_groups["ICC_Profile"]
        res["present"] = True
        res["description"] = str(icc_grp.get("ProfileDescription") or "Available")
        res["color_space"] = str(icc_grp.get("ColorSpaceData") or "Not Available")
        for k, v in sorted(icc_grp.items()):
            res["rows"].append((str(k), str(v), "ExifTool ICC_Profile"))
    else:
        res["rows"].append(("ICC Profile Present", "NO (No embedded ICC profile detected)", "ICC Profile"))

    return res


# ── MakerNotes & Unknown / Proprietary Tags ────────────────────

def extract_makernotes_and_unknown(
    file_path: str,
    exif_info: Dict[str, Any],
    exiftool_groups: Optional[Dict[str, Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """
    Extract manufacturer MakerNotes via exifread/piexif/ExifTool and preserve
    all unknown/proprietary tags rather than dropping them.
    """
    res: Dict[str, Any] = {
        "present": False,
        "maker_note_bytes": 0,
        "maker_note_sha256": "",
        "rows": [],
        "unknown_rows": [],
    }

    # 1. ExifTool MakerNotes when installed
    if exiftool_groups and exiftool_groups.get("MakerNotes"):
        res["present"] = True
        for k, v in sorted(exiftool_groups["MakerNotes"].items()):
            res["rows"].append((str(k), str(v), "ExifTool MakerNotes"))

    # 2. Raw MakerNote blob size & hash via piexif
    try:
        import piexif
        ex_dict = piexif.load(file_path)
        mn_raw = ex_dict.get("Exif", {}).get(piexif.ExifIFD.MakerNote)
        if isinstance(mn_raw, (bytes, bytearray)) and len(mn_raw) > 0:
            res["present"] = True
            res["maker_note_bytes"] = len(mn_raw)
            res["maker_note_sha256"] = hashlib.sha256(mn_raw).hexdigest()
            header_ascii = "".join(chr(b) if 32 <= b < 127 else "." for b in mn_raw[:24])
            res["rows"].append(("MakerNote Raw Size", f"{len(mn_raw):,} bytes", "EXIF MakerNote"))
            res["rows"].append(("MakerNote Header Signature", header_ascii, "EXIF MakerNote"))
            res["rows"].append(("MakerNote SHA-256", res["maker_note_sha256"], "EXIF MakerNote"))
    except Exception:
        pass

    # 3. Decoded MakerNotes via exifread (for JPEG/TIFF/RAW/HEIC; skip PNG/BMP/GIF)
    if not (exiftool_groups and exiftool_groups.get("MakerNotes")) and (
        exif_info.get("present") or file_path.lower().endswith((".cr2", ".cr3", ".nef", ".arw", ".dng", ".raf", ".heic", ".heif"))
    ):
        try:
            import exifread
            with open(file_path, "rb") as f:
                tags = exifread.process_file(f, details=True)
            seen_keys = {r[0] for r in res["rows"]}
            for k, v in sorted(tags.items()):
                if k.startswith("MakerNote "):
                    res["present"] = True
                    clean_k = k.replace("MakerNote ", "", 1).strip()
                    if clean_k not in seen_keys:
                        val_str = str(v.printable if hasattr(v, "printable") else v)
                        if len(val_str) > 220:
                            val_str = val_str[:217] + "..."
                        res["rows"].append((clean_k, val_str, "MakerNotes (exifread)"))
                        seen_keys.add(clean_k)
        except Exception:
            pass

    # 4. Unknown / Proprietary EXIF tags preserved from exif_info
    for tag_name, tag_val in exif_info.get("unknown_tags", []):
        res["unknown_rows"].append((str(tag_name), str(tag_val), "Unknown / Proprietary EXIF Tag"))
        res["rows"].append((str(tag_name), str(tag_val), "Unknown / Proprietary EXIF Tag"))

    if not res["rows"]:
        res["rows"].append(("MakerNotes Status", "No manufacturer MakerNotes or unknown tags detected in this file.", "MakerNotes"))

    return res


# ── Embedded Thumbnail Extraction & Forensic Comparison ────────

def analyze_embedded_thumbnail(
    file_path: str,
    exif_info: Dict[str, Any],
    decoded_dims: Tuple[Optional[int], Optional[int]],
    orientation_val: Optional[int],
) -> Dict[str, Any]:
    """
    Safely extract embedded IFD1 thumbnail bytes (if any), compute dimensions & SHA-256,
    and compare structural/aspect/pixel similarity against the primary decoded image.
    Never concludes tampering from thumbnail differences alone.
    """
    res: Dict[str, Any] = {
        "present": False,
        "format": "Not Available",
        "width": None,
        "height": None,
        "byte_size": 0,
        "sha256": "Not Available",
        "aspect_ratio": None,
        "primary_aspect_ratio": None,
        "aspect_difference": None,
        "mean_abs_diff_pct": None,
        "similarity_pct": None,
        "comparison_status": "ABSENT",
        "thumbnail_b64": "",
        "explanations": [],
        "rows": [],
    }

    thumb_bytes: bytes = b""
    # 1. Try piexif (cleanest JPEG APP1 IFD1 extractor)
    try:
        import piexif
        ex_dict = piexif.load(file_path)
        tb = ex_dict.get("thumbnail")
        if isinstance(tb, (bytes, bytearray)) and len(tb) > 0:
            thumb_bytes = bytes(tb)
    except Exception:
        pass

    # 2. Fallback: scan EXIF APP1 payload for embedded second JPEG SOI..EOI
    if not thumb_bytes:
        try:
            with open(file_path, "rb") as f:
                head = f.read(256 * 1024)
            exif_idx = head.find(b"Exif\x00\x00")
            if exif_idx != -1:
                soi2 = head.find(b"\xFF\xD8\xFF", exif_idx + 6)
                if soi2 != -1:
                    eoi2 = head.find(b"\xFF\xD9", soi2 + 3)
                    if eoi2 != -1 and (eoi2 + 2 - soi2) > 64:
                        thumb_bytes = head[soi2:eoi2 + 2]
        except Exception:
            pass

    if not thumb_bytes and not exif_info.get("has_thumbnail"):
        res["rows"].append(("Embedded Thumbnail", "Not Present in container IFD1.", "Thumbnail Inspector"))
        return res

    res["present"] = True
    if thumb_bytes:
        res["byte_size"] = len(thumb_bytes)
        res["sha256"] = hashlib.sha256(thumb_bytes).hexdigest()
        if len(thumb_bytes) <= 512 * 1024:
            res["thumbnail_b64"] = base64.b64encode(thumb_bytes).decode("ascii")

        try:
            from PIL import Image
            import numpy as np
            with Image.open(io.BytesIO(thumb_bytes)) as t_img:
                res["format"] = str(t_img.format or "JPEG")
                res["width"], res["height"] = t_img.size
                t_rgb = t_img.convert("RGB")

                dec_w, dec_h = decoded_dims
                if dec_w and dec_h and res["width"] and res["height"]:
                    # Handle EXIF orientation rotation only for visual comparison in memory
                    with Image.open(file_path) as p_img:
                        p_rgb = p_img.convert("RGB")
                        if orientation_val == 2:
                            p_cmp = p_rgb.transpose(Image.FLIP_LEFT_RIGHT)
                        elif orientation_val == 3:
                            p_cmp = p_rgb.rotate(180, expand=True)
                        elif orientation_val == 4:
                            p_cmp = p_rgb.transpose(Image.FLIP_TOP_BOTTOM)
                        elif orientation_val == 5:
                            p_cmp = p_rgb.transpose(Image.FLIP_LEFT_RIGHT).rotate(90, expand=True)
                        elif orientation_val == 6:
                            p_cmp = p_rgb.rotate(270, expand=True)
                        elif orientation_val == 7:
                            p_cmp = p_rgb.transpose(Image.FLIP_LEFT_RIGHT).rotate(270, expand=True)
                        elif orientation_val == 8:
                            p_cmp = p_rgb.rotate(90, expand=True)
                        else:
                            p_cmp = p_rgb

                        t_ar = res["width"] / float(res["height"])
                        p_ar_raw = dec_w / float(dec_h)
                        p_ar_rot = p_cmp.width / float(p_cmp.height)
                        res["aspect_ratio"] = round(t_ar, 4)
                        res["primary_aspect_ratio"] = round(p_ar_raw, 4)

                        ar_diff_raw = abs(t_ar - p_ar_raw)
                        ar_diff_rot = abs(t_ar - p_ar_rot)
                        best_ar_diff = min(ar_diff_raw, ar_diff_rot)
                        res["aspect_difference"] = round(best_ar_diff, 4)

                        # Compare unrotated AND orientation-adjusted primary resized to thumbnail size
                        arr_t = np.asarray(t_rgb, dtype=np.float32)
                        arr_p_raw = np.asarray(p_rgb.resize((res["width"], res["height"])), dtype=np.float32)
                        mae_raw = float(np.mean(np.abs(arr_t - arr_p_raw)) / 255.0 * 100.0)
                        best_mae = mae_raw
                        if p_cmp is not p_rgb:
                            arr_p_rot = np.asarray(p_cmp.resize((res["width"], res["height"])), dtype=np.float32)
                            mae_rot = float(np.mean(np.abs(arr_t - arr_p_rot)) / 255.0 * 100.0)
                            best_mae = min(mae_raw, mae_rot)

                        res["mean_abs_diff_pct"] = round(best_mae, 2)
                        res["similarity_pct"] = round(max(0.0, 100.0 - best_mae), 2)

                        if best_ar_diff > 0.08 or best_mae > 18.0:
                            res["comparison_status"] = "DIFFERENCE_OBSERVED"
                            res["explanations"] = [
                                "Observed visual or aspect difference between embedded IFD1 thumbnail and decoded primary image.",
                                "Possible non-malicious explanations: camera letterboxed 4:3 thumbnail vs 16:9 main sensor crop, lossless EXIF rotation without regenerating IFD1 thumbnail, or software re-saving the primary image without updating the thumbnail.",
                                "Forensic limitation: A thumbnail mismatch alone does NOT prove deliberate tampering; inspect primary pixel artifacts alongside this observation.",
                            ]
                        else:
                            res["comparison_status"] = "CONSISTENT"
                            res["explanations"] = [
                                f"Embedded thumbnail closely tracks the primary image (visual similarity {res['similarity_pct']:.1f}%, mean difference {best_mae:.2f}%)."
                            ]
        except Exception as e:
            res["comparison_status"] = "NOT_COMPARABLE"
            res["explanations"] = [f"Embedded thumbnail bytes present ({len(thumb_bytes)} B), but pixel comparison could not run: {e}"]
    else:
        # IFD1 metadata existed without extractable thumbnail bitstream
        t_dims = exif_info.get("thumbnail_dims")
        if t_dims:
            res["width"], res["height"] = t_dims
        res["comparison_status"] = "METADATA_ONLY"
        res["explanations"] = ["IFD1 thumbnail tags exist, though raw thumbnail JPEG payload was not extractable."]

    res["rows"] = [
        ("Embedded Thumbnail Present", "YES", "EXIF IFD1"),
        ("Thumbnail Format", res["format"], "Thumbnail Stream"),
        ("Thumbnail Dimensions", f"{res['width']} × {res['height']} px" if res["width"] and res["height"] else "Not Available", "Thumbnail Header"),
        ("Thumbnail Byte Size", f"{res['byte_size']:,} bytes" if res["byte_size"] else "Not Available", "Thumbnail Stream"),
        ("Thumbnail SHA-256", res["sha256"], "Thumbnail Integrity"),
        ("Primary vs Thumbnail Aspect", f"{res['primary_aspect_ratio']} vs {res['aspect_ratio']}" if res["aspect_ratio"] else "Not Available", "Comparison"),
        ("Visual Similarity Index", f"{res['similarity_pct']:.1f}% (Mean Pixel Delta: {res['mean_abs_diff_pct']:.2f}%)" if res["similarity_pct"] is not None else "Not Available", "Comparison"),
        ("Comparison Assessment", res["comparison_status"], "Forensic Comparison"),
    ]
    return res


# ── Camera & Date/Time Categorized Sections + Raw/Normalized ────

def build_camera_and_time_sections(
    exif_info: Dict[str, Any],
    gps_info: Dict[str, Any],
    xmp_info: Dict[str, Any],
    iptc_info: Dict[str, Any],
    pdf_info: Dict[str, Any],
    fs_rows: List[Tuple[str, str, str]],
) -> Tuple[List[Tuple[str, str, str]], List[Tuple[str, str, str]]]:
    """Build structured Camera & Device rows and Date & Time rows preserving raw & normalized data."""
    tag_map = exif_info.get("tag_dict", {})

    def _fmt_exif(key: str, unit: str = "") -> str:
        val = tag_map.get(key)
        if val is None or str(val).strip() == "":
            return "Not Available"
        f_v = _to_float(val)
        if key == "Orientation":
            try:
                return _ORIENTATION_LABELS.get(int(val), str(val))
            except Exception:
                return str(val)
        if key == "MeteringMode":
            try:
                return _METERING_MODES.get(int(val), str(val))
            except Exception:
                return str(val)
        if key == "ExposureProgram":
            try:
                return _EXPOSURE_PROGRAMS.get(int(val), str(val))
            except Exception:
                return str(val)
        if key == "ExposureTime" and f_v is not None and f_v > 0:
            if f_v < 1.0:
                return f"1/{int(round(1.0 / f_v))} s (Raw: {val})"
            return f"{f_v:.2f} s (Raw: {val})"
        if key == "FNumber" and f_v is not None:
            return f"f/{f_v:.1f} (Raw: {val})"
        if key in ("FocalLength", "FocalLengthIn35mmFormat", "FocalLengthIn35mmFilm") and f_v is not None:
            return f"{f_v:.1f} mm (Raw: {val})"
        if unit and f_v is not None:
            return f"{f_v:.2f} {unit} (Raw: {val})"
        return str(val)

    cam_rows: List[Tuple[str, str, str]] = [
        ("Camera Make", str(tag_map.get("Make") or "Not Available"), "EXIF IFD0"),
        ("Camera Model", str(tag_map.get("Model") or "Not Available"), "EXIF IFD0"),
        ("Lens Make", str(tag_map.get("LensMake") or "Not Available"), "ExifIFD"),
        ("Lens Model", str(tag_map.get("LensModel") or "Not Available"), "ExifIFD"),
        ("Body Serial Number", str(tag_map.get("BodySerialNumber") or tag_map.get("SerialNumber") or "Not Available"), "ExifIFD"),
        ("Lens Serial Number", str(tag_map.get("LensSerialNumber") or "Not Available"), "ExifIFD"),
        ("Software", str(tag_map.get("Software") or "Not Available"), "EXIF IFD0"),
        ("Exposure Time", _fmt_exif("ExposureTime"), "ExifIFD"),
        ("F-Number (Aperture)", _fmt_exif("FNumber"), "ExifIFD"),
        ("ISO Speed", str(tag_map.get("ISOSpeedRatings") or tag_map.get("PhotographicSensitivity") or tag_map.get("ISO") or "Not Available"), "ExifIFD"),
        ("Focal Length", _fmt_exif("FocalLength"), "ExifIFD"),
        ("Focal Length (35mm Eq.)", _fmt_exif("FocalLengthIn35mmFilm") if "FocalLengthIn35mmFilm" in tag_map else _fmt_exif("FocalLengthIn35mmFormat"), "ExifIFD"),
        ("Exposure Program", _fmt_exif("ExposureProgram"), "ExifIFD"),
        ("Exposure Bias", _fmt_exif("ExposureBiasValue", "EV"), "ExifIFD"),
        ("Metering Mode", _fmt_exif("MeteringMode"), "ExifIFD"),
        ("Flash", str(tag_map.get("Flash") if "Flash" in tag_map else "Not Available"), "ExifIFD"),
        ("White Balance", str(tag_map.get("WhiteBalance") if "WhiteBalance" in tag_map else "Not Available"), "ExifIFD"),
        ("Orientation", _fmt_exif("Orientation"), "EXIF IFD0"),
        ("Color Space", str(tag_map.get("ColorSpace") if "ColorSpace" in tag_map else "Not Available"), "ExifIFD"),
        ("Scene Capture Type", str(tag_map.get("SceneCaptureType") if "SceneCaptureType" in tag_map else "Not Available"), "ExifIFD"),
        ("Subject Distance", _fmt_exif("SubjectDistance", "m"), "ExifIFD"),
    ]

    # Date & Time rows preserving ALL sources simultaneously (EXIF + SubSec + XMP + IPTC + GPS + PDF + FS)
    dt_rows: List[Tuple[str, str, str]] = []
    for k in ("DateTimeOriginal", "DateTimeDigitized", "DateTime", "OffsetTimeOriginal", "OffsetTime", "SubSecTimeOriginal", "SubSecTime"):
        raw = tag_map.get(k)
        if raw is not None and str(raw).strip() != "":
            if "DateTime" in k:
                norm, tz_note, _ = normalize_timestamp_str(raw)
                dt_rows.append((k, f"{norm}  [Raw: {raw}] ({tz_note})", "EXIF"))
            else:
                dt_rows.append((k, str(raw), "EXIF"))
        elif k in ("DateTimeOriginal", "DateTimeDigitized", "DateTime"):
            dt_rows.append((k, "Not Available", "EXIF"))

    # GPS UTC
    if gps_info.get("present"):
        dt_rows.append(("GPS UTC Date/Time", str(gps_info.get("gps_datetime_utc", "Not Available")), "EXIF GPS"))

    # XMP date fields
    for p, v, s in xmp_info.get("rows", []):
        if any(tok in p.lower() for tok in ("date", "time")):
            norm, tz_note, ok = normalize_timestamp_str(v)
            val_disp = f"{norm}  [Raw: {v}] ({tz_note})" if ok and norm != v else str(v)
            dt_rows.append((f"XMP {p}", val_disp, s or "XMP"))

    # IPTC date/time fields
    for p, v, s in iptc_info.get("rows", []):
        if "date" in p.lower() or "time" in p.lower():
            norm, tz_note, ok = normalize_timestamp_str(v)
            val_disp = f"{norm}  [Raw: {v}] ({tz_note})" if ok and norm != v else str(v)
            dt_rows.append((f"IPTC {p}", val_disp, s or "IPTC"))

    # PDF dates
    pdf_meta = pdf_info.get("info", {}) if pdf_info.get("is_pdf") else {}
    for pk in ("creationDate", "modDate"):
        if pdf_meta.get(pk):
            norm, tz_note, ok = normalize_timestamp_str(pdf_meta[pk])
            val_disp = f"{norm}  [Raw: {pdf_meta[pk]}] ({tz_note})" if ok else str(pdf_meta[pk])
            dt_rows.append((f"PDF {pk}", val_disp, "PDF Info"))

    # Filesystem timestamps
    for p, v, s in fs_rows:
        if "Time" in p:
            dt_rows.append((p, v, f"{s} (Mutable on file copy)"))

    return cam_rows, dt_rows


def build_normalized_records(
    exif_info: Dict[str, Any],
    gps_info: Dict[str, Any],
    xmp_info: Dict[str, Any],
    iptc_info: Dict[str, Any],
    icc_info: Dict[str, Any],
) -> List[Dict[str, str]]:
    """
    Create forensic normalized records retaining original tag name, raw value, group/source,
    human-readable label, normalized value, interpretation, status, and warning.
    """
    records: List[Dict[str, str]] = []
    tag_map = exif_info.get("tag_dict", {})
    for k, raw in sorted(tag_map.items(), key=lambda x: str(x[0])):
        raw_str = f"<Binary {len(raw)} bytes>" if isinstance(raw, (bytes, bytearray)) and len(raw) > 64 else str(raw)
        norm_val = raw_str
        interp = "Observed EXIF metadata field."
        warn = ""
        if k in ("DateTime", "DateTimeOriginal", "DateTimeDigitized"):
            norm_val, tz_note, ok = normalize_timestamp_str(raw)
            interp = f"Camera/document timestamp. {tz_note}."
            if not ok:
                warn = tz_note
        elif k == "Orientation":
            try:
                norm_val = _ORIENTATION_LABELS.get(int(raw), raw_str)
            except Exception:
                norm_val = raw_str
            interp = "Display orientation transform without altering raw pixel orientation."
        elif k == "ExposureTime":
            f_v = _to_float(raw)
            if f_v and f_v > 0:
                norm_val = f"1/{int(round(1.0 / f_v))} s" if f_v < 1 else f"{f_v:.2f} s"
            interp = "Shutter exposure duration."
        elif k == "FNumber":
            f_v = _to_float(raw)
            if f_v:
                norm_val = f"f/{f_v:.1f}"
            interp = "Lens aperture f-stop."

        records.append({
            "tag_name": str(k),
            "raw_value": raw_str,
            "group_source": "EXIF",
            "label": str(k),
            "normalized_value": norm_val,
            "interpretation": interp,
            "status": "WARNING" if warn else "EXTRACTED",
            "warning": warn,
        })

    if gps_info.get("present"):
        if gps_info.get("latitude") is not None:
            records.append({
                "tag_name": "GPSLatitude",
                "raw_value": str(gps_info.get("raw_latitude")),
                "group_source": "EXIF GPS",
                "label": "Geographic Latitude",
                "normalized_value": f"{gps_info['latitude']:.7f} ({gps_info['latitude_dms']})",
                "interpretation": "Converted from DMS with original raw components & ref retained.",
                "status": "EXTRACTED" if gps_info.get("valid") else "WARNING",
                "warning": "; ".join(gps_info.get("warnings", [])),
            })
        if gps_info.get("longitude") is not None:
            records.append({
                "tag_name": "GPSLongitude",
                "raw_value": str(gps_info.get("raw_longitude")),
                "group_source": "EXIF GPS",
                "label": "Geographic Longitude",
                "normalized_value": f"{gps_info['longitude']:.7f} ({gps_info['longitude_dms']})",
                "interpretation": "Converted from DMS with original raw components & ref retained.",
                "status": "EXTRACTED" if gps_info.get("valid") else "WARNING",
                "warning": "; ".join(gps_info.get("warnings", [])),
            })

    if icc_info.get("present"):
        records.append({
            "tag_name": "ICC_Profile",
            "raw_value": f"{icc_info.get('profile_size', 0)} bytes",
            "group_source": "ICC Profile",
            "label": "Color Profile Description",
            "normalized_value": str(icc_info.get("description", "Available")),
            "interpretation": f"Color space: {icc_info.get('color_space', 'Unknown')}",
            "status": "EXTRACTED",
            "warning": "",
        })

    return records


# ── Rule-Based Consistency & Structured Forensic Findings ──────

def run_forensic_consistency_and_findings(
    evidence_id: str,
    sig_info: Dict[str, Any],
    fs_rows: List[Tuple[str, str, str]],
    exif_info: Dict[str, Any],
    gps_info: Dict[str, Any],
    xmp_info: Dict[str, Any],
    iptc_info: Dict[str, Any],
    icc_info: Dict[str, Any],
    makernotes_info: Dict[str, Any],
    thumb_info: Dict[str, Any],
    pdf_info: Dict[str, Any],
    extraction_warnings: List[str],
) -> Dict[str, Any]:
    """
    Execute transparent rule-based consistency examination across:
    Timestamps, Camera/Device, Dimensions/Orientation/Thumbnail, Software/Editing,
    Completeness, and Structural/Container health.
    Produces both legacy `inconsistencies` + `flags` AND detailed structured `findings`.
    """
    inconsistencies: List[Dict[str, str]] = []
    findings: List[Dict[str, str]] = []
    flags: List[str] = []
    seq = 1

    def _add_finding(
        category: str,
        field: str,
        observed: str,
        comparison: str,
        explanation: str,
        relevance: str,
        severity: str,
        status: str,
        limitation: str,
    ):
        nonlocal seq
        findings.append({
            "finding_id": f"MF-{seq:03d}",
            "evidence_id": evidence_id or "UNASSIGNED",
            "category": category,
            "field": field,
            "observed_value": observed,
            "comparison_value": comparison,
            "explanation": explanation,
            "relevance": relevance,
            "severity": severity,
            "status": status,
            "limitation": limitation,
        })
        seq += 1

    # ── F1. Container Signature / Structural Check ─────────────
    if not sig_info.get("is_consistent", True):
        flags.append("FORMAT MISMATCH")
        inconsistencies.append({
            "field": "File Format",
            "observed_value": str(sig_info.get("detected_format")),
            "comparison_value": f".{sig_info.get('declared_ext')}",
            "source": "Magic Bytes vs File Extension",
            "reason": str(sig_info.get("warning")),
        })
        _add_finding(
            category="Critical technical issue",
            field="File Signature vs Extension",
            observed=str(sig_info.get("detected_format")),
            comparison=f".{sig_info.get('declared_ext')}",
            explanation=str(sig_info.get("warning")),
            relevance="Container header magic bytes disagree with filename extension, affecting decoder selection and chain-of-custody interpretation.",
            severity="High",
            status="Mismatch",
            limitation="An extension mismatch can occur from manual renaming or export mislabeling; it does not prove pixel manipulation by itself.",
        )

    # ── C. Dimension, Orientation & Thumbnail Consistency ──────
    dims = exif_info.get("dimensions", {})
    exif_w, exif_h = dims.get("exif_width"), dims.get("exif_height")
    dec_w, dec_h = dims.get("decoded_width"), dims.get("decoded_height")
    tag_map = exif_info.get("tag_dict", {})
    orient_raw = tag_map.get("Orientation")
    orient_int: Optional[int] = None
    try:
        if orient_raw is not None:
            orient_int = int(orient_raw)
    except Exception:
        pass

    if exif_w and dec_w and (exif_w != dec_w or exif_h != dec_h):
        # Note: some cameras keep EXIF dimensions unrotated when orientation 6/8 is set
        swapped_match = (orient_int in (5, 6, 7, 8) and exif_w == dec_h and exif_h == dec_w)
        flags.append("DIMENSION DISCREPANCY")
        reason = (
            "EXIF dimensions match decoded raster width/height only after 90°/270° Orientation swap."
            if swapped_match
            else "EXIF recorded dimensions differ from the actual decoded raster dimensions."
        )
        inconsistencies.append({
            "field": "Image Dimensions",
            "observed_value": f"{exif_w} × {exif_h} px",
            "comparison_value": f"{dec_w} × {dec_h} px",
            "source": "EXIF Header vs Decoded Image Stream",
            "reason": reason,
        })
        _add_finding(
            category="Inconsistency",
            field="EXIF vs Decoded Dimensions",
            observed=f"EXIF: {exif_w} × {exif_h} px",
            comparison=f"Decoded stream: {dec_w} × {dec_h} px",
            explanation=reason,
            relevance="Dimension discrepancy can occur when an image is resized, cropped, or rotated in software without updating PixelXDimension/PixelYDimension.",
            severity="Low" if swapped_match else "Medium",
            status="Inconsistent",
            limitation="Does not establish malicious tampering without pixel-level evidence; re-saving or orientation normalization may cause this.",
        )

    if orient_int is not None and orient_int not in range(1, 9):
        flags.append("INVALID ORIENTATION TAG")
        inconsistencies.append({
            "field": "EXIF Orientation",
            "observed_value": str(orient_raw),
            "comparison_value": "Valid EXIF Range 1–8",
            "source": "EXIF IFD0",
            "reason": "Orientation value outside standard EXIF specification [1..8].",
        })
        _add_finding(
            category="Warning",
            field="EXIF Orientation",
            observed=str(orient_raw),
            comparison="1..8",
            explanation="Non-standard EXIF Orientation code encountered.",
            relevance="May affect viewer display or indicate non-standard tag writing.",
            severity="Low",
            status="Invalid Tag",
            limitation="Could stem from non-compliant encoder firmware.",
        )

    if thumb_info.get("present"):
        flags.append("EMBEDDED THUMBNAIL PRESENT")
        if thumb_info.get("comparison_status") == "DIFFERENCE_OBSERVED":
            flags.append("THUMBNAIL DIFFERENCE OBSERVED")
            inconsistencies.append({
                "field": "Embedded Thumbnail vs Primary Image",
                "observed_value": f"Thumbnail {thumb_info.get('width')}×{thumb_info.get('height')} (Similarity {thumb_info.get('similarity_pct')}%)",
                "comparison_value": f"Primary {dec_w}×{dec_h}",
                "source": "EXIF IFD1 vs Primary Decoded Image",
                "reason": "Embedded thumbnail aspect ratio or content differs significantly from decoded primary image.",
            })
            _add_finding(
                category="Inconsistency",
                field="Embedded IFD1 Thumbnail Comparison",
                observed=f"{thumb_info.get('width')}×{thumb_info.get('height')} (Similarity: {thumb_info.get('similarity_pct')}%)",
                comparison=f"Primary image {dec_w}×{dec_h}",
                explanation="Embedded thumbnail does not match the scaled primary image appearance or aspect ratio.",
                relevance="May occur if primary pixels were cropped, rotated, or edited while IFD1 thumbnail remained untouched.",
                severity="Medium",
                status="Difference Observed",
                limitation="Cameras shooting widescreen crops from 4:3 sensors or lossless rotation tools can also produce thumbnail differences; does not prove manipulation.",
            )
        elif thumb_info.get("comparison_status") == "CONSISTENT":
            _add_finding(
                category="Observation",
                field="Embedded IFD1 Thumbnail",
                observed=f"{thumb_info.get('width')}×{thumb_info.get('height')} ({thumb_info.get('similarity_pct')}% similarity)",
                comparison=f"Primary {dec_w}×{dec_h}",
                explanation="Embedded IFD1 thumbnail aligns closely with the decoded primary image.",
                relevance="Consistent primary and IFD1 preview streams.",
                severity="Info",
                status="Consistent",
                limitation="Consistent thumbnails can also be regenerated together by editing software.",
            )

    # ── A. Timestamp Consistency ───────────────────────────────
    dates = exif_info.get("dates", {})
    dt_orig_raw = dates.get("DateTimeOriginal")
    dt_dig_raw = dates.get("DateTimeDigitized")
    dt_mod_raw = dates.get("DateTime")

    for df_name, df_raw in dates.items():
        norm, tz_note, ok = normalize_timestamp_str(df_raw)
        if not ok:
            flags.append("INVALID TIMESTAMP FORMAT")
            inconsistencies.append({
                "field": f"EXIF {df_name}",
                "observed_value": str(df_raw),
                "comparison_value": "YYYY:MM:DD HH:MM:SS",
                "source": "EXIF",
                "reason": f"Malformed or unparseable timestamp ({tz_note}).",
            })
            _add_finding(
                category="Warning",
                field=f"EXIF {df_name}",
                observed=str(df_raw),
                comparison="ISO/EXIF YYYY:MM:DD HH:MM:SS",
                explanation=f"Timestamp cannot be parsed cleanly ({tz_note}).",
                relevance="Malformed timestamps prevent reliable chronological ordering.",
                severity="Low",
                status="Malformed",
                limitation="May originate from faulty device RTC or third-party metadata writers.",
            )
        else:
            dt_obj = _parse_dt_naive(df_raw)
            if dt_obj and (dt_obj.year < 1990 or dt_obj > datetime(datetime.now().year + 1, 12, 31)):
                flags.append("IMPLAUSIBLE TIMESTAMP")
                inconsistencies.append({
                    "field": f"EXIF {df_name}",
                    "observed_value": norm,
                    "comparison_value": "1990 .. Current Year+1",
                    "source": "EXIF",
                    "reason": "Timestamp falls outside plausible digital photography era or is in the future.",
                })
                _add_finding(
                    category="Inconsistency",
                    field=f"EXIF {df_name}",
                    observed=norm,
                    comparison="Plausible camera clock window",
                    explanation="Recorded timestamp falls before 1990 or noticeably in the future relative to host clock.",
                    relevance="Common when camera RTC battery resets (e.g. 1980/2000) or clock/date was manually altered.",
                    severity="Medium",
                    status="Implausible Date",
                    limitation="Does not indicate pixel modification; camera clock may simply have been unset.",
                )

    dt_orig = _parse_dt_naive(dt_orig_raw)
    dt_dig = _parse_dt_naive(dt_dig_raw)
    dt_mod = _parse_dt_naive(dt_mod_raw)

    if dt_orig and dt_mod:
        diff_sec = abs((dt_mod - dt_orig).total_seconds())
        if diff_sec > 300:
            flags.append("TIMESTAMP DIFFERENCE (EXIF)")
            inconsistencies.append({
                "field": "EXIF DateTime vs DateTimeOriginal",
                "observed_value": str(dt_mod_raw),
                "comparison_value": str(dt_orig_raw),
                "source": "EXIF IFD0 vs ExifIFD",
                "reason": f"Modify DateTime differs from DateTimeOriginal by {int(diff_sec)} seconds.",
            })
            _add_finding(
                category="Observation",
                field="EXIF DateTime vs DateTimeOriginal",
                observed=f"DateTime: {dt_mod_raw}",
                comparison=f"DateTimeOriginal: {dt_orig_raw}",
                explanation=f"EXIF Modify DateTime differs from capture DateTimeOriginal by {diff_sec / 60.0:.1f} minutes.",
                relevance="Often indicates the image was opened and re-saved or metadata-updated later than original capture.",
                severity="Low",
                status="Time Delta",
                limitation="Automatic post-capture camera processing or timezone sync updates can also alter DateTime.",
            )

    if dt_orig and dt_dig and abs((dt_orig - dt_dig).total_seconds()) > 60:
        inconsistencies.append({
            "field": "DateTimeOriginal vs DateTimeDigitized",
            "observed_value": str(dt_orig_raw),
            "comparison_value": str(dt_dig_raw),
            "source": "ExifIFD",
            "reason": "Capture timestamp and digitization timestamp differ.",
        })
        _add_finding(
            category="Observation",
            field="DateTimeOriginal vs DateTimeDigitized",
            observed=f"Original: {dt_orig_raw}",
            comparison=f"Digitized: {dt_dig_raw}",
            explanation="Shutter capture timestamp differs from image digitization timestamp.",
            relevance="Can indicate film scanning or delayed software digitization.",
            severity="Low",
            status="Time Delta",
            limitation="Timezone normalization or camera clock adjustments may also explain small deltas.",
        )

    # Compare EXIF vs XMP timestamps
    xmp_dates = {}
    for prop, val, _ in xmp_info.get("rows", []):
        low_p = prop.lower()
        if "createdate" in low_p:
            xmp_dates["CreateDate"] = val
        elif "modifydate" in low_p:
            xmp_dates["ModifyDate"] = val

    if dt_orig and xmp_dates.get("CreateDate"):
        xmp_c = _parse_dt_naive(xmp_dates["CreateDate"])
        if xmp_c and abs((dt_orig - xmp_c).total_seconds()) > 86400:
            flags.append("EXIF VS XMP TIMESTAMP DIFFERENCE")
            inconsistencies.append({
                "field": "EXIF DateTimeOriginal vs XMP CreateDate",
                "observed_value": str(dt_orig_raw),
                "comparison_value": str(xmp_dates["CreateDate"]),
                "source": "EXIF vs XMP",
                "reason": "EXIF DateTimeOriginal and XMP CreateDate differ by more than 24 hours.",
            })
            _add_finding(
                category="Inconsistency",
                field="EXIF DateTimeOriginal vs XMP CreateDate",
                observed=str(dt_orig_raw),
                comparison=str(xmp_dates["CreateDate"]),
                explanation="Capture timestamps recorded in EXIF and XMP packets differ by > 24 hours.",
                relevance="Different creation timestamps across metadata blocks can occur after re-export or selective metadata editing.",
                severity="Medium",
                status="Cross-Schema Delta",
                limitation="Different schemas may apply differing timezone offsets or export time instead of shutter time.",
            )

    # EXIF vs GPS UTC comparison (note timezone ambiguity explicitly!)
    if dt_orig and gps_info.get("valid") and gps_info.get("gps_date") != "Not Available":
        gps_dt_str = f"{gps_info['gps_date']} {gps_info.get('gps_time', '').replace(' UTC', '').strip()}"
        gps_dt = _parse_dt_naive(gps_dt_str)
        if gps_dt:
            delta_hrs = abs((dt_orig - gps_dt).total_seconds()) / 3600.0
            if delta_hrs > 24.0:
                flags.append("EXIF VS GPS DATE DIFFERENCE")
                inconsistencies.append({
                    "field": "EXIF DateTimeOriginal vs GPS UTC DateTime",
                    "observed_value": str(dt_orig_raw),
                    "comparison_value": gps_info.get("gps_datetime_utc", ""),
                    "source": "EXIF vs GPS IFD",
                    "reason": f"EXIF capture timestamp differs from GPS UTC timestamp by {delta_hrs:.1f} hours (>24h timezone span).",
                })
                _add_finding(
                    category="Inconsistency",
                    field="EXIF DateTimeOriginal vs GPS UTC",
                    observed=str(dt_orig_raw),
                    comparison=gps_info.get("gps_datetime_utc", ""),
                    explanation=f"Difference ({delta_hrs:.1f} h) exceeds the maximum +/-14h world timezone offset.",
                    relevance="Device clock was wrong relative to GPS satellite time, or one timestamp was modified.",
                    severity="Medium",
                    status="Clock/Metadata Delta",
                    limitation="Does not indicate pixel forgery; camera local clock may simply be misconfigured.",
                )

    # Note timezone absence neutrally when EXIF timestamps exist without OffsetTime
    if dates and not tag_map.get("OffsetTimeOriginal") and not tag_map.get("OffsetTime"):
        _add_finding(
            category="Informational",
            field="EXIF Timestamp Timezone",
            observed="No OffsetTimeOriginal / OffsetTime tag",
            comparison="UTC / Local Offset",
            explanation="EXIF timestamps record local wall-clock time without timezone offset.",
            relevance="Cannot place capture on an absolute UTC timeline from EXIF alone.",
            severity="Info",
            status="No Timezone",
            limitation="Filesystem mtime/ctime reflect copy/transfer times and must not be equated with capture time.",
        )

    # ── GPS Findings Integration ───────────────────────────────
    if gps_info.get("present"):
        flags.append("GPS PRESENT")
        if gps_info.get("warnings"):
            flags.append("GPS VALIDATION WARNING")
        for gf in gps_info.get("findings", []):
            sev = "Medium" if gps_info.get("status") == "INVALID" or gps_info.get("warnings") else "Info"
            cat = "Warning" if sev == "Medium" else "Informational"
            _add_finding(
                category=cat,
                field="GPS Metadata",
                observed=gps_info.get("copy_coords") or gps_info.get("status", ""),
                comparison=f"Datum: {gps_info.get('datum', 'Not Available')}",
                explanation=gf,
                relevance="Geospatial metadata context extracted from EXIF GPS IFD.",
                severity=sev,
                status=gps_info.get("status", "UNKNOWN"),
                limitation="Embedded GPS tags can be edited, copied across files, or inaccurate; they do not prove capture location.",
            )

    # ── B. Camera & Device Consistency ─────────────────────────
    make = exif_info.get("camera_make", "Not Available")
    model = exif_info.get("camera_model", "Not Available")
    lens_m = str(tag_map.get("LensModel") or "Not Available")
    if exif_info.get("present") and (make == "Not Available" and model == "Not Available"):
        _add_finding(
            category="Observation",
            field="Camera Make / Model",
            observed="Absent inside present EXIF IFD",
            comparison="Standard capture device tags",
            explanation="EXIF metadata is present, but Camera Make and Model are absent.",
            relevance="Occurs when software writes partial EXIF or strips device identity tags.",
            severity="Info",
            status="Partial Device Info",
            limitation="Absence of device identifiers does not imply manipulation.",
        )
    elif lens_m != "Not Available" and make == "Not Available":
        _add_finding(
            category="Observation",
            field="Lens vs Camera Make",
            observed=f"LensModel={lens_m}, Make=Not Available",
            comparison="Paired Make + Lens tags",
            explanation="Lens identifier is present while Camera Make is absent.",
            relevance="Unusual partial device tag retention.",
            severity="Low",
            status="Incomplete Device Set",
            limitation="Could result from selective metadata scrubbing.",
        )

    # ── D. Software & Editing Indicators ───────────────────────
    software_indicators: List[str] = []
    if exif_info.get("software") and exif_info["software"] != "Not Available":
        software_indicators.append(f"EXIF Software: {exif_info['software']}")
    if tag_map.get("ProcessingSoftware"):
        software_indicators.append(f"EXIF ProcessingSoftware: {tag_map['ProcessingSoftware']}")
    if pdf_info.get("info", {}).get("creator"):
        software_indicators.append(f"PDF Creator: {pdf_info['info']['creator']}")
    if pdf_info.get("info", {}).get("producer"):
        software_indicators.append(f"PDF Producer: {pdf_info['info']['producer']}")
    for row in xmp_info.get("rows", []):
        if any(w in row[0].lower() for w in ("creatortool", "software", "history", "producer")):
            entry = f"XMP {row[0]}: {row[1]}"
            if entry not in software_indicators:
                software_indicators.append(entry)

    if len(software_indicators) > 1:
        flags.append("MULTIPLE SOFTWARE INDICATORS")

    for sw in software_indicators:
        low_sw = sw.lower()
        is_editor = any(tok in low_sw for tok in _EDITING_SOFTWARE_TOKENS)
        _add_finding(
            category="Observation",
            field="Software / Application Trace",
            observed=sw,
            comparison="Camera firmware vs Post-processing tool",
            explanation=(
                f"Metadata records an imaging/document application tag ({sw})."
                if is_editor else f"Metadata records software/firmware string ({sw})."
            ),
            relevance="Identifies the software or pipeline that saved or updated the container.",
            severity="Low" if is_editor else "Info",
            status="Recorded",
            limitation="An editing-software tag records application export/save history; it does NOT classify the image as manipulated.",
        )

    # ── E. Completeness & F. Structural / Unknown Tags ─────────
    if exif_info.get("present"):
        flags.append("EXIF PRESENT")
    if xmp_info.get("present"):
        flags.append("XMP PRESENT")
    if iptc_info.get("present"):
        flags.append("IPTC PRESENT")
    if icc_info.get("present"):
        flags.append("ICC PROFILE PRESENT")
    if makernotes_info.get("present"):
        flags.append("MAKERNOTES PRESENT")
    if pdf_info.get("is_pdf"):
        flags.extend(pdf_info.get("security_flags", []))

    unknown_count = len(exif_info.get("unknown_tags", []))
    if unknown_count > 0:
        flags.append("UNKNOWN TAGS PRESENT")
        _add_finding(
            category="Informational",
            field="Unknown / Proprietary EXIF Tags",
            observed=f"{unknown_count} numeric/proprietary tag(s) preserved",
            comparison="Standard EXIF 2.32 tag dictionary",
            explanation="Non-standard or vendor-specific numeric tags were preserved verbatim.",
            relevance="May represent vendor extensions or custom application fields.",
            severity="Info",
            status="Preserved",
            limitation="Interpretation requires vendor specification if not decoded by MakerNotes parser.",
        )

    for w in extraction_warnings:
        flags.append("PARSER WARNING")
        _add_finding(
            category="Warning",
            field="Metadata Parser Warning",
            observed=w,
            comparison="Clean container parse",
            explanation=w,
            relevance="Indicates malformed segment or reader limitation during extraction.",
            severity="Low",
            status="Parser Warning",
            limitation="Does not necessarily indicate tampering; damaged transfers or quirky encoders produce parser warnings.",
        )

    if not exif_info.get("present") and not xmp_info.get("present") and not iptc_info.get("present") and not pdf_info.get("is_pdf"):
        flags.append("NO METADATA")
        _add_finding(
            category="Informational",
            field="Metadata Completeness",
            observed="EXIF, XMP, and IPTC metadata absent",
            comparison="Standard camera/document metadata blocks",
            explanation="No standard embedded metadata segments were found in this container.",
            relevance="Common after social/messaging recompression, screenshots, privacy stripping, or web export.",
            severity="Info",
            status="Metadata Absent",
            limitation="Absence of metadata is NOT proof of tampering; metadata analysis cannot evaluate image authenticity alone.",
        )
    else:
        flags.append("METADATA PRESENT")

    return {
        "inconsistencies": inconsistencies,
        "findings": findings,
        "flags": sorted(list(set(flags))),
        "software_indicators": software_indicators,
    }
