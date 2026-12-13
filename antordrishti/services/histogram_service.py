"""
Antordrishti — Forensic Histogram Analysis Service
Scientifically rigorous pixel-intensity distribution analysis, statistical invariants,
multi-bit-depth / multi-mode decoding, provenance tracking, rule-based neutral
interpretation, and crisp interactive plotting.

NOTE: Histograms reveal tonal distributions, clipping, channel balance, and gaps,
but CANNOT independently establish authenticity or manipulation.
"""

import os
import csv
import uuid
import math
import json
import logging
from dataclasses import dataclass, field
from datetime import datetime, timezone, timedelta
from typing import Optional, Dict, Any, Tuple, List

import numpy as np
import cv2
from PIL import Image, ImageOps

try:
    import fitz  # PyMuPDF
except ImportError:
    fitz = None

logger = logging.getLogger("antordrishti.histogram")

IST_OFFSET = timedelta(hours=5, minutes=30)

# Documented configurable analytical tonal boundaries (8-bit scale)
SHADOW_MAX_8BIT = 85
MIDTONE_MAX_8BIT = 170
HIGHLIGHT_MAX_8BIT = 255


def get_ist_timestamp() -> str:
    """Return current time formatted in IST."""
    ist = timezone(IST_OFFSET)
    return datetime.now(ist).strftime("%Y-%m-%d %H:%M:%S IST")


def _new_run_id() -> str:
    """Generate a compact traceable run identifier."""
    return f"HIST-{datetime.now(timezone(IST_OFFSET)).strftime('%Y%m%d%H%M%S')}-{uuid.uuid4().hex[:6].upper()}"


@dataclass
class HistogramData:
    """Structured container for forensic histogram analysis results and provenance."""
    # Source & Provenance Metadata
    file_path: str = ""
    file_name: str = ""
    case_id: str = ""
    evidence_id: str = ""
    sha256: str = ""
    analysis_run_id: str = ""
    page_num: int = 1          # 1-indexed for display
    total_pages: int = 1
    render_dpi: int = 150
    source_label: str = "Original Evidence"
    representation: str = "original"  # original | ocr_preprocessed | ela | processed | grayscale | roi
    color_space: str = "RGB"
    width: int = 0
    height: int = 0
    total_pixels: int = 0
    bit_depth: int = 8
    bins: int = 256
    intensity_max: int = 255
    native_16bit: bool = False
    has_alpha: bool = False
    is_grayscale: bool = False
    stats_scope: str = "Grayscale Luminance (BT.601)"
    limitation_note: str = ""
    roi: Optional[Tuple[int, int, int, int]] = None  # (x, y, w, h) in source pixel coords
    roi_key: str = ""
    from_cache: bool = False

    # Histogram Arrays (256 bins — exact for 8-bit, grouped 256-bucket overview for 16-bit)
    channel_mode: str = "rgb"  # 'rgb', 'grayscale', 'red', 'green', 'blue', 'luminance', 'alpha', 'cdf', 'normalized'
    hist_red: Optional[np.ndarray] = None
    hist_green: Optional[np.ndarray] = None
    hist_blue: Optional[np.ndarray] = None
    hist_gray: Optional[np.ndarray] = None
    hist_alpha: Optional[np.ndarray] = None

    # Native 65536-bin arrays when analyzing 16-bit evidence
    native_hist_red: Optional[np.ndarray] = None
    native_hist_green: Optional[np.ndarray] = None
    native_hist_blue: Optional[np.ndarray] = None
    native_hist_gray: Optional[np.ndarray] = None

    # Normalized Histogram Arrays (proportion 0.0 .. 1.0 over 256 bins)
    norm_red: Optional[np.ndarray] = None
    norm_green: Optional[np.ndarray] = None
    norm_blue: Optional[np.ndarray] = None
    norm_gray: Optional[np.ndarray] = None

    # Cumulative Distribution Functions (CDF %: 0.0 .. 100.0)
    cdf_red: Optional[np.ndarray] = None
    cdf_green: Optional[np.ndarray] = None
    cdf_blue: Optional[np.ndarray] = None
    cdf_gray: Optional[np.ndarray] = None

    # Cumulative Pixel Counts (0 .. total_pixels)
    cdf_counts_red: Optional[np.ndarray] = None
    cdf_counts_green: Optional[np.ndarray] = None
    cdf_counts_blue: Optional[np.ndarray] = None
    cdf_counts_gray: Optional[np.ndarray] = None

    # Exact Metrics (Luminance/Grayscale + independent RGB channels)
    stats: Dict[str, Any] = field(default_factory=dict)
    channel_stats: Dict[str, Dict[str, float]] = field(default_factory=dict)
    clipping: Dict[str, Any] = field(default_factory=dict)
    tonal: Dict[str, Any] = field(default_factory=dict)
    interpretation: Dict[str, str] = field(default_factory=dict)

    # Validation & Status
    invariant_passed: bool = True
    invariant_notes: str = ""
    timestamp_ist: str = ""
    error_message: str = ""


# ════════════════════════════════════════════════════════════════════
# SERIALIZATION (FOR SQLITE CACHING)
# ════════════════════════════════════════════════════════════════════

def _arr_to_list(arr: Optional[np.ndarray]) -> Optional[List[float]]:
    if arr is None:
        return None
    return arr.tolist()


def serialize_histogram_data(hist_data: HistogramData) -> Tuple[str, str]:
    """Serialize HistogramData into (histograms_json, stats_json) for SQLite persistence."""
    hist_payload = {
        "hist_red": _arr_to_list(hist_data.hist_red),
        "hist_green": _arr_to_list(hist_data.hist_green),
        "hist_blue": _arr_to_list(hist_data.hist_blue),
        "hist_gray": _arr_to_list(hist_data.hist_gray),
        "hist_alpha": _arr_to_list(hist_data.hist_alpha),
        "cdf_red": _arr_to_list(hist_data.cdf_red),
        "cdf_green": _arr_to_list(hist_data.cdf_green),
        "cdf_blue": _arr_to_list(hist_data.cdf_blue),
        "cdf_gray": _arr_to_list(hist_data.cdf_gray),
        "cdf_counts_red": _arr_to_list(hist_data.cdf_counts_red),
        "cdf_counts_green": _arr_to_list(hist_data.cdf_counts_green),
        "cdf_counts_blue": _arr_to_list(hist_data.cdf_counts_blue),
        "cdf_counts_gray": _arr_to_list(hist_data.cdf_counts_gray),
        "norm_red": _arr_to_list(hist_data.norm_red),
        "norm_green": _arr_to_list(hist_data.norm_green),
        "norm_blue": _arr_to_list(hist_data.norm_blue),
        "norm_gray": _arr_to_list(hist_data.norm_gray),
    }
    stats_payload = {
        "file_name": hist_data.file_name,
        "total_pages": hist_data.total_pages,
        "source_label": hist_data.source_label,
        "representation": hist_data.representation,
        "color_space": hist_data.color_space,
        "width": hist_data.width,
        "height": hist_data.height,
        "total_pixels": hist_data.total_pixels,
        "bit_depth": hist_data.bit_depth,
        "bins": hist_data.bins,
        "intensity_max": hist_data.intensity_max,
        "native_16bit": hist_data.native_16bit,
        "has_alpha": hist_data.has_alpha,
        "is_grayscale": hist_data.is_grayscale,
        "stats_scope": hist_data.stats_scope,
        "limitation_note": hist_data.limitation_note,
        "roi": list(hist_data.roi) if hist_data.roi else None,
        "roi_key": hist_data.roi_key,
        "channel_mode": hist_data.channel_mode,
        "stats": hist_data.stats,
        "channel_stats": hist_data.channel_stats,
        "clipping": hist_data.clipping,
        "tonal": hist_data.tonal,
        "interpretation": hist_data.interpretation,
        "invariant_passed": hist_data.invariant_passed,
        "invariant_notes": hist_data.invariant_notes,
        "timestamp_ist": hist_data.timestamp_ist,
    }
    return json.dumps(hist_payload), json.dumps(stats_payload, default=str)


def deserialize_histogram_data(row: Dict[str, Any]) -> HistogramData:
    """Reconstruct HistogramData from a SQLite row dict."""
    hist_payload = json.loads(row.get("histograms_json") or "{}")
    stats_payload = json.loads(row.get("stats_json") or "{}")

    def _to_int_arr(key):
        val = hist_payload.get(key)
        return np.array(val, dtype=np.int64) if val is not None else None

    def _to_flt_arr(key):
        val = hist_payload.get(key)
        return np.array(val, dtype=np.float64) if val is not None else None

    roi_raw = stats_payload.get("roi")
    roi_tuple = tuple(int(v) for v in roi_raw) if isinstance(roi_raw, (list, tuple)) and len(roi_raw) == 4 else None

    h_gray = _to_int_arr("hist_gray")
    total_px = int(row.get("total_pixels") or stats_payload.get("total_pixels") or 0)

    # Recompute normalized/counts arrays cleanly if restoring an older minimal row
    norm_gray = _to_flt_arr("norm_gray")
    if norm_gray is None and h_gray is not None and total_px > 0:
        norm_gray = h_gray.astype(np.float64) / float(total_px)

    cdf_cnt_gray = _to_int_arr("cdf_counts_gray")
    if cdf_cnt_gray is None and h_gray is not None:
        cdf_cnt_gray = np.cumsum(h_gray)

    hd = HistogramData(
        file_path=row.get("file_path", ""),
        file_name=stats_payload.get("file_name") or os.path.basename(row.get("file_path", "")),
        case_id=row.get("case_id", ""),
        evidence_id=row.get("evidence_id", ""),
        sha256=row.get("sha256", ""),
        analysis_run_id=row.get("analysis_run_id", ""),
        page_num=int(row.get("page_number", 0)) + 1,
        total_pages=int(stats_payload.get("total_pages", 1)),
        render_dpi=int(row.get("dpi", 150)),
        source_label=row.get("source_label") or stats_payload.get("source_label", "Original Evidence"),
        representation=row.get("representation") or stats_payload.get("representation", "original"),
        color_space=row.get("color_mode") or stats_payload.get("color_space", "RGB"),
        width=int(row.get("width") or stats_payload.get("width", 0)),
        height=int(row.get("height") or stats_payload.get("height", 0)),
        total_pixels=total_px,
        bit_depth=int(row.get("bit_depth") or stats_payload.get("bit_depth", 8)),
        bins=int(row.get("bins") or stats_payload.get("bins", 256)),
        intensity_max=int(stats_payload.get("intensity_max", 255)),
        native_16bit=bool(stats_payload.get("native_16bit", False)),
        has_alpha=bool(stats_payload.get("has_alpha", False)),
        is_grayscale=bool(row.get("is_grayscale") or stats_payload.get("is_grayscale", False)),
        stats_scope=stats_payload.get("stats_scope", "Grayscale Luminance (BT.601)"),
        limitation_note=stats_payload.get("limitation_note", ""),
        roi=roi_tuple,
        roi_key=row.get("roi_key") or stats_payload.get("roi_key", ""),
        from_cache=True,
        channel_mode=stats_payload.get("channel_mode", "rgb"),
        hist_red=_to_int_arr("hist_red"),
        hist_green=_to_int_arr("hist_green"),
        hist_blue=_to_int_arr("hist_blue"),
        hist_gray=h_gray,
        hist_alpha=_to_int_arr("hist_alpha"),
        norm_red=_to_flt_arr("norm_red"),
        norm_green=_to_flt_arr("norm_green"),
        norm_blue=_to_flt_arr("norm_blue"),
        norm_gray=norm_gray,
        cdf_red=_to_flt_arr("cdf_red"),
        cdf_green=_to_flt_arr("cdf_green"),
        cdf_blue=_to_flt_arr("cdf_blue"),
        cdf_gray=_to_flt_arr("cdf_gray"),
        cdf_counts_red=_to_int_arr("cdf_counts_red"),
        cdf_counts_green=_to_int_arr("cdf_counts_green"),
        cdf_counts_blue=_to_int_arr("cdf_counts_blue"),
        cdf_counts_gray=cdf_cnt_gray,
        stats=stats_payload.get("stats", {}),
        channel_stats=stats_payload.get("channel_stats", {}),
        clipping=stats_payload.get("clipping", {}),
        tonal=stats_payload.get("tonal", {}),
        interpretation=stats_payload.get("interpretation", {}),
        invariant_passed=bool(stats_payload.get("invariant_passed", True)),
        invariant_notes=stats_payload.get("invariant_notes", ""),
        timestamp_ist=stats_payload.get("timestamp_ist") or row.get("computed_at", ""),
    )
    return hd


# ════════════════════════════════════════════════════════════════════
# IMAGE & PDF PIXEL EXTRACTION (ORIGINAL & REPRESENTATIONS)
# ════════════════════════════════════════════════════════════════════

def _decode_image_file(file_path: str) -> Tuple[Optional[np.ndarray], Dict[str, Any]]:
    """Decode raster image preserving bit depth, mode, and explicit RGB channel order.

    Never mutates original file on disk. Explicitly converts OpenCV BGR/BGRA to RGB/RGBA.
    """
    info: Dict[str, Any] = {
        "file_path": file_path,
        "file_name": os.path.basename(file_path),
        "total_pages": 1,
        "page_num": 1,
        "bit_depth": 8,
        "has_alpha": False,
        "is_grayscale": False,
        "color_space": "RGB",
        "limitation_note": "",
    }

    pil_mode = ""
    pil_img = None
    try:
        pil_img = Image.open(file_path)
        pil_mode = pil_img.mode
        pil_img.load()
    except Exception:
        pil_img = None

    # 1. Explicit rejection/notice for floating-point / 32-bit signed HDR modes
    if pil_mode in ("F", "I"):
        arr_raw = np.array(pil_img)
        if pil_mode == "F" or np.min(arr_raw) < 0 or np.max(arr_raw) > 65535:
            info["error"] = (
                f"Unsupported pixel precision: image mode '{pil_mode}' contains "
                f"{arr_raw.dtype} values ({np.min(arr_raw)}..{np.max(arr_raw)}). "
                "Histogram calculation preserves integer 8-bit/16-bit modes and will not silently truncate HDR data."
            )
            return None, info

    # 2. Check OpenCV IMREAD_UNCHANGED for 16-bit color/RGBA/TIFF/PNG preservation
    cv_raw = None
    try:
        raw_bytes = np.fromfile(file_path, dtype=np.uint8)
        cv_raw = cv2.imdecode(raw_bytes, cv2.IMREAD_UNCHANGED)
    except Exception:
        cv_raw = None

    if cv_raw is not None and cv_raw.dtype == np.uint16:
        if cv_raw.ndim == 2:
            arr = cv_raw
            info["color_space"] = "Grayscale (16-bit)"
            info["bit_depth"] = 16
            info["is_grayscale"] = True
        elif cv_raw.ndim == 3 and cv_raw.shape[2] == 3:
            # Explicit BGR -> RGB conversion
            arr = cv2.cvtColor(cv_raw, cv2.COLOR_BGR2RGB)
            info["color_space"] = "RGB (16-bit)"
            info["bit_depth"] = 16
        elif cv_raw.ndim == 3 and cv_raw.shape[2] == 4:
            # Explicit BGRA -> RGBA conversion
            arr = cv2.cvtColor(cv_raw, cv2.COLOR_BGRA2RGBA)
            info["color_space"] = "RGBA (16-bit)"
            info["bit_depth"] = 16
            info["has_alpha"] = True
        else:
            arr = cv_raw
            info["bit_depth"] = 16
            info["color_space"] = f"Multi-channel 16-bit ({cv_raw.shape[2]} ch)"
        info["height"], info["width"] = arr.shape[:2]
        return arr, info

    # 3. Pillow path for standard 8-bit, 16-bit grayscale (I;16*), Palette (P/PA), LA, Binary (1), CMYK
    if pil_img is not None:
        # Respect EXIF orientation if present on 8-bit imagery while preserving pixel integrity
        try:
            exif = pil_img.getexif()
            orient = exif.get(274, 1) if exif else 1
            if orient != 1 and pil_mode in ("L", "RGB", "RGBA", "P", "LA"):
                pil_img = ImageOps.exif_transpose(pil_img)
                pil_mode = pil_img.mode
        except Exception:
            pass

        if pil_mode in ("I;16", "I;16L", "I;16B", "I;16N"):
            arr = np.array(pil_img, dtype=np.uint16)
            info["color_space"] = f"Grayscale (16-bit {pil_mode})"
            info["bit_depth"] = 16
            info["is_grayscale"] = True
        elif pil_mode == "L":
            arr = np.array(pil_img, dtype=np.uint8)
            info["color_space"] = "Grayscale (8-bit)"
            info["bit_depth"] = 8
            info["is_grayscale"] = True
        elif pil_mode == "1":
            arr = np.array(pil_img.convert("L"), dtype=np.uint8)
            info["color_space"] = "Binary (1-bit -> 0/255)"
            info["bit_depth"] = 8
            info["is_grayscale"] = True
            info["limitation_note"] = "1-bit bilevel image mapped to 0 and 255 intensity levels."
        elif pil_mode == "LA":
            arr = np.array(pil_img, dtype=np.uint8)  # (H, W, 2)
            info["color_space"] = "Grayscale + Alpha (LA)"
            info["bit_depth"] = 8
            info["is_grayscale"] = True
            info["has_alpha"] = True
        elif pil_mode == "P":
            has_trans = "transparency" in pil_img.info
            converted = pil_img.convert("RGBA" if has_trans else "RGB")
            arr = np.array(converted, dtype=np.uint8)
            info["color_space"] = "Palette -> RGBA" if has_trans else "Palette -> RGB"
            info["bit_depth"] = 8
            info["has_alpha"] = has_trans
            info["limitation_note"] = f"Indexed palette expanded to {'RGBA' if has_trans else 'RGB'} lookup colors."
        elif pil_mode == "PA":
            arr = np.array(pil_img.convert("RGBA"), dtype=np.uint8)
            info["color_space"] = "Palette+Alpha -> RGBA"
            info["bit_depth"] = 8
            info["has_alpha"] = True
        elif pil_mode == "RGBA":
            arr = np.array(pil_img, dtype=np.uint8)
            info["color_space"] = "RGBA"
            info["bit_depth"] = 8
            info["has_alpha"] = True
        elif pil_mode == "RGB":
            arr = np.array(pil_img, dtype=np.uint8)
            info["color_space"] = "RGB"
            info["bit_depth"] = 8
        elif pil_mode == "CMYK":
            arr = np.array(pil_img.convert("RGB"), dtype=np.uint8)
            info["color_space"] = "CMYK -> RGB"
            info["bit_depth"] = 8
            info["limitation_note"] = "CMYK image converted to RGB for histogram calculation."
        else:
            arr = np.array(pil_img.convert("RGB"), dtype=np.uint8)
            info["color_space"] = f"{pil_mode} -> RGB"
            info["bit_depth"] = 8
            info["limitation_note"] = f"Mode '{pil_mode}' converted to RGB for analysis."

        info["height"], info["width"] = arr.shape[:2]
        return arr, info

    # 4. OpenCV 8-bit fallback (explicit BGR->RGB / BGRA->RGBA)
    if cv_raw is not None:
        if cv_raw.dtype not in (np.uint8, np.uint16):
            info["error"] = f"Unsupported pixel dtype '{cv_raw.dtype}' in file."
            return None, info
        if cv_raw.ndim == 2:
            arr = cv_raw
            info["color_space"] = "Grayscale"
            info["is_grayscale"] = True
        elif cv_raw.shape[2] == 3:
            arr = cv2.cvtColor(cv_raw, cv2.COLOR_BGR2RGB)
            info["color_space"] = "RGB"
        elif cv_raw.shape[2] == 4:
            arr = cv2.cvtColor(cv_raw, cv2.COLOR_BGRA2RGBA)
            info["color_space"] = "RGBA"
            info["has_alpha"] = True
        else:
            arr = cv_raw
        info["height"], info["width"] = arr.shape[:2]
        return arr, info

    info["error"] = "Unable to decode image file with Pillow or OpenCV."
    return None, info


def extract_pixel_array_from_evidence(
    file_path: str,
    page_num: int = 0,
    dpi: int = 150
) -> Tuple[Optional[np.ndarray], Dict[str, Any]]:
    """Load exact RGB/RGBA/Grayscale pixel array from original evidence without modifying source.

    Returns:
        (pixel_array, info_dict)
    """
    info: Dict[str, Any] = {
        "file_path": file_path,
        "file_name": os.path.basename(file_path),
        "total_pages": 1,
        "page_num": page_num + 1,
        "render_dpi": dpi,
        "bit_depth": 8,
        "has_alpha": False,
        "is_grayscale": False,
        "color_space": "RGB",
        "limitation_note": "",
    }

    if not file_path or not os.path.exists(file_path):
        info["error"] = f"File not found: {file_path}"
        return None, info

    ext = os.path.splitext(file_path)[1].lower()

    # Handle PDF Rendering
    if ext == ".pdf":
        if fitz is None:
            info["error"] = "PyMuPDF (fitz) is not installed for PDF pixel extraction."
            return None, info
        try:
            doc = fitz.open(file_path)
            info["total_pages"] = len(doc)
            if info["total_pages"] == 0:
                doc.close()
                info["error"] = "PDF has zero pages."
                return None, info

            safe_page = max(0, min(page_num, info["total_pages"] - 1))
            info["page_num"] = safe_page + 1

            page = doc[safe_page]
            scale = dpi / 72.0
            mat = fitz.Matrix(scale, scale)
            pix = page.get_pixmap(matrix=mat, alpha=False)

            arr = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, pix.n).copy()
            if pix.n >= 4:
                arr = arr[:, :, :3]
            info["width"] = pix.width
            info["height"] = pix.height
            info["color_space"] = "RGB (PDF Rendered)"
            info["bit_depth"] = 8
            doc.close()
            return arr, info
        except Exception as e:
            info["error"] = f"PDF rendering failed: {e}"
            return None, info

    # Handle Raster Image Decoding
    return _decode_image_file(file_path)


def extract_pixel_array_from_representation(
    file_path: str,
    representation: str = "original",
    page_num: int = 0,
    dpi: int = 150,
    roi: Optional[Tuple[int, int, int, int]] = None,
    external_bgr_or_rgb: Optional[np.ndarray] = None,
    external_is_bgr: bool = True,
) -> Tuple[Optional[np.ndarray], Dict[str, Any]]:
    """Extract genuine pixel data for the requested evidence representation and optional ROI.

    Supported representations:
    - 'original': Decoded original evidence pixels (default forensic baseline)
    - 'ocr_preprocessed': Genuine output from services.ocr_preprocessing
    - 'ela': Genuine Error Level Analysis difference map (Q=75, scale=15)
    - 'grayscale': Genuine BT.601 luminance conversion
    - 'processed': External processed buffer (e.g., from Document Analysis / ELA viewer)
    """
    rep = (representation or "original").strip().lower()

    if rep == "processed" and external_bgr_or_rgb is not None:
        arr = external_bgr_or_rgb.copy()
        if arr.ndim == 3 and arr.shape[2] == 3 and external_is_bgr:
            arr = cv2.cvtColor(arr, cv2.COLOR_BGR2RGB)
        elif arr.ndim == 3 and arr.shape[2] == 4 and external_is_bgr:
            arr = cv2.cvtColor(arr, cv2.COLOR_BGRA2RGBA)
        h, w = arr.shape[:2]
        info = {
            "file_path": file_path,
            "file_name": os.path.basename(file_path),
            "page_num": page_num + 1,
            "total_pages": 1,
            "render_dpi": dpi,
            "width": w,
            "height": h,
            "bit_depth": 16 if arr.dtype == np.uint16 else 8,
            "has_alpha": arr.ndim == 3 and arr.shape[2] == 4,
            "is_grayscale": arr.ndim == 2,
            "color_space": "Grayscale" if arr.ndim == 2 else ("RGBA" if arr.shape[2] == 4 else "RGB"),
            "representation": "processed",
            "source_label": "Processed Image (Active Filter Buffer)",
            "limitation_note": "",
        }
    else:
        orig_arr, info = extract_pixel_array_from_evidence(file_path, page_num=page_num, dpi=dpi)
        if orig_arr is None:
            return None, info

        if rep == "original":
            arr = orig_arr
            info["representation"] = "original"
            info["source_label"] = "Original Evidence"
        elif rep == "grayscale":
            if orig_arr.ndim == 2:
                arr = orig_arr
            elif orig_arr.shape[2] == 2:
                arr = orig_arr[:, :, 0]
            else:
                r = orig_arr[:, :, 0].astype(np.float64)
                g = orig_arr[:, :, 1].astype(np.float64)
                b = orig_arr[:, :, 2].astype(np.float64)
                lum = np.rint(0.299 * r + 0.587 * g + 0.114 * b)
                if info.get("bit_depth") == 16:
                    arr = np.clip(lum, 0, 65535).astype(np.uint16)
                else:
                    arr = np.clip(lum, 0, 255).astype(np.uint8)
            info["representation"] = "grayscale"
            info["source_label"] = "Grayscale Conversion (BT.601)"
            info["is_grayscale"] = True
            info["has_alpha"] = False
            info["color_space"] = f"Grayscale (BT.601, {info.get('bit_depth', 8)}-bit)"
        elif rep in ("ela", "ocr_preprocessed"):
            # Prepare 8-bit BGR array for ELA / OCR preprocessing pipelines
            work = orig_arr
            if work.dtype == np.uint16:
                work = np.rint(work.astype(np.float64) / 257.0).clip(0, 255).astype(np.uint8)
                info["bit_depth"] = 8
            if work.ndim == 2:
                bgr = cv2.cvtColor(work, cv2.COLOR_GRAY2BGR)
            elif work.shape[2] == 2:
                bgr = cv2.cvtColor(work[:, :, 0], cv2.COLOR_GRAY2BGR)
            elif work.shape[2] == 4:
                bgr = cv2.cvtColor(work[:, :, :3], cv2.COLOR_RGB2BGR)
            else:
                bgr = cv2.cvtColor(work, cv2.COLOR_RGB2BGR)

            if rep == "ela":
                from services.ela_service import generate_ela_from_array
                ela_bgr = generate_ela_from_array(bgr, quality=75, scale=15)
                if ela_bgr is None:
                    info["error"] = "ELA representation generation failed."
                    return None, info
                arr = cv2.cvtColor(ela_bgr, cv2.COLOR_BGR2RGB)
                info["representation"] = "ela"
                info["source_label"] = "ELA Result (Q=75, Scale=15)"
                info["color_space"] = "RGB (ELA Difference Map)"
                info["is_grayscale"] = False
                info["has_alpha"] = False
            else:
                from services.ocr_preprocessing import analyze_image_quality, preprocess_for_ocr
                q_report = analyze_image_quality(bgr)
                proc_bgr, steps = preprocess_for_ocr(bgr, q_report)
                applied_names = [s.name for s in steps if getattr(s, "applied", False)]
                if proc_bgr.ndim == 2:
                    arr = proc_bgr
                    info["is_grayscale"] = True
                    info["color_space"] = "Grayscale (OCR Preprocessed)"
                else:
                    arr = cv2.cvtColor(proc_bgr, cv2.COLOR_BGR2RGB)
                    info["is_grayscale"] = False
                    info["color_space"] = "RGB (OCR Preprocessed)"
                info["has_alpha"] = False
                info["representation"] = "ocr_preprocessed"
                step_summary = ", ".join(applied_names) if applied_names else "no adaptive enhancement triggered"
                info["source_label"] = f"OCR Preprocessed ({step_summary})"
                if not applied_names:
                    info["limitation_note"] = "Image quality passed adaptive checks; OCR preprocessing left pixels unchanged."
        else:
            arr = orig_arr
            info["representation"] = rep
            info["source_label"] = "Original Evidence"

    # Validate & apply rectangular ROI strictly without mutating full decoded array
    if roi is not None:
        h, w = arr.shape[:2]
        rx, ry, rw, rh = (int(roi[0]), int(roi[1]), int(roi[2]), int(roi[3]))
        rx = max(0, min(rx, max(0, w - 1)))
        ry = max(0, min(ry, max(0, h - 1)))
        rw = max(1, min(rw, w - rx))
        rh = max(1, min(rh, h - ry))
        arr = arr[ry:ry + rh, rx:rx + rw].copy()
        info["roi"] = (rx, ry, rw, rh)
        info["roi_key"] = f"{rx},{ry},{rw},{rh}"
        info["width"] = rw
        info["height"] = rh
        info["source_label"] = f"{info.get('source_label', 'Original Evidence')} [ROI {rx},{ry} {rw}x{rh}]"

    return arr, info


# ════════════════════════════════════════════════════════════════════
# RULE-BASED NEUTRAL FORENSIC INTERPRETATION
# ════════════════════════════════════════════════════════════════════

def generate_histogram_interpretation(hist_data: HistogramData) -> Dict[str, str]:
    """Generate strictly deterministic, forensically neutral descriptions from calculated metrics.

    Never emits forgery or authenticity claims and never calls an external model/LLM.
    """
    if hist_data is None or not hist_data.stats or hist_data.total_pixels == 0:
        return {"Advisory Note": "No pixel intensity data available for interpretation."}

    stats = hist_data.stats
    tonal = hist_data.tonal or {}
    clip = hist_data.clipping or {}
    ch_stats = hist_data.channel_stats or {}

    mean_v = float(stats.get("mean", 0.0))
    std_v = float(stats.get("std_dev", 0.0))
    min_v = int(stats.get("min", 0))
    max_v = int(stats.get("max", 0))
    dyn_v = int(stats.get("dynamic_range", 0))
    max_scale = max(1, int(hist_data.intensity_max))

    sh_pct = float(tonal.get("shadows_pct", 0.0))
    mid_pct = float(tonal.get("midtones_pct", 0.0))
    hi_pct = float(tonal.get("highlights_pct", 0.0))

    # Scale thresholds relative to 8-bit reference (0..255) for unified 8-bit/16-bit reasoning
    norm_factor = 255.0 / float(max_scale)
    mean_8 = mean_v * norm_factor
    std_8 = std_v * norm_factor
    dyn_pct = (dyn_v / float(max_scale)) * 100.0

    # 1. Intensity Distribution
    dist_parts = []
    if sh_pct >= 60.0:
        dist_parts.append("Most pixel intensities are concentrated in the lower (shadow) intensity range.")
    elif hi_pct >= 60.0:
        dist_parts.append("Most pixel intensities are concentrated in the upper (highlight) intensity range.")
    elif mid_pct >= 60.0:
        dist_parts.append("Pixel intensities are predominantly clustered around the midtone range.")
    elif abs(sh_pct - hi_pct) < 15.0 and mid_pct < 25.0:
        dist_parts.append("Pixel intensities show strong concentration at both dark and bright ends relative to midtones.")
    else:
        dist_parts.append(f"Pixel intensities span shadows ({sh_pct:.1f}%), midtones ({mid_pct:.1f}%), and highlights ({hi_pct:.1f}%) with mean intensity {mean_v:.1f}.")

    if std_8 < 18.0:
        dist_parts.append(f"Intensity spread is narrow (Std Dev = {std_v:.2f}), indicating low tonal variance.")
    elif std_8 > 75.0:
        dist_parts.append(f"Intensity spread is broad (Std Dev = {std_v:.2f}), reflecting strong separation between dark and bright regions.")

    b_clip = float(clip.get("black_pct", 0.0))
    w_clip = float(clip.get("white_pct", 0.0))
    if b_clip >= 2.0 or w_clip >= 2.0:
        clip_notes = []
        if b_clip >= 2.0:
            clip_notes.append(f"{b_clip:.2f}% at intensity 0")
        if w_clip >= 2.0:
            clip_notes.append(f"{w_clip:.2f}% at intensity {max_scale}")
        dist_parts.append("Boundary saturation observed (" + ", ".join(clip_notes) + ").")

    # 2. Tonal Bands
    sh_label = tonal.get("shadows_range", "0-85")
    mid_label = tonal.get("midtones_range", "86-170")
    hi_label = tonal.get("highlights_range", "171-255")

    shadow_desc = f"{sh_pct:.2f}% ({tonal.get('shadows_count', 0):,} pixels) fall in the configured shadow range ({sh_label})."
    midtone_desc = f"{mid_pct:.2f}% ({tonal.get('midtones_count', 0):,} pixels) fall in the configured midtone range ({mid_label})."
    highlight_desc = f"{hi_pct:.2f}% ({tonal.get('highlights_count', 0):,} pixels) fall in the configured highlight range ({hi_label})."

    # 3. Channel Distribution
    if hist_data.is_grayscale or not ch_stats:
        channel_desc = f"Single-channel grayscale source ({hist_data.color_space}); independent R/G/B separation does not apply."
    else:
        r_m = float(ch_stats.get("Red", {}).get("mean", 0.0))
        g_m = float(ch_stats.get("Green", {}).get("mean", 0.0))
        b_m = float(ch_stats.get("Blue", {}).get("mean", 0.0))
        max_diff_8 = max(abs(r_m - g_m), abs(g_m - b_m), abs(r_m - b_m)) * norm_factor
        if max_diff_8 < 4.0:
            channel_desc = (
                f"Red ({r_m:.1f}), Green ({g_m:.1f}), and Blue ({b_m:.1f}) channel means are closely aligned, "
                "typical of nearly neutral or low-saturation content."
            )
        else:
            dominant = max([("Red", r_m), ("Green", g_m), ("Blue", b_m)], key=lambda kv: kv[1])[0]
            channel_desc = (
                f"Channel means differ across RGB (R={r_m:.1f}, G={g_m:.1f}, B={b_m:.1f}), "
                f"with {dominant} exhibiting the highest average intensity."
            )

    # 4. Dynamic Range
    if dyn_pct < 35.0:
        dr_cat = "narrow"
    elif dyn_pct < 75.0:
        dr_cat = "moderate"
    else:
        dr_cat = "wide"
    dr_desc = (
        f"Measured intensity range is {min_v:,} to {max_v:,} (span = {dyn_v:,} of 0..{max_scale:,}, "
        f"{dyn_pct:.1f}% coverage — a {dr_cat} dynamic range)."
    )

    advisory = (
        "These observations describe measured pixel frequencies only. "
        "A histogram alone cannot confirm authenticity or manipulation; further examination using additional forensic techniques may be required."
    )

    return {
        "Intensity Distribution": " ".join(dist_parts),
        "Shadow Distribution": shadow_desc,
        "Midtone Distribution": midtone_desc,
        "Highlight Distribution": highlight_desc,
        "Channel Distribution": channel_desc,
        "Dynamic Range": dr_desc,
        "Advisory Note": advisory,
    }


# ════════════════════════════════════════════════════════════════════
# CORE HISTOGRAM & STATISTICAL COMPUTATION
# ════════════════════════════════════════════════════════════════════

def _compute_array_stats(flat: np.ndarray, intensity_max: int) -> Dict[str, Any]:
    """Compute exact population statistics from raw integer pixel array."""
    px_count = int(flat.size)
    if px_count == 0:
        return {}
    p_vals = np.percentile(flat, [1, 5, 25, 50, 75, 95, 99])
    mn = int(np.min(flat))
    mx = int(np.max(flat))
    return {
        "pixel_count": px_count,
        "mean": round(float(np.mean(flat)), 2),
        "median": round(float(p_vals[3]), 2),
        "std_dev": round(float(np.std(flat)), 2),
        "min": mn,
        "max": mx,
        "dynamic_range": mx - mn,
        "intensity_max": intensity_max,
        "percentiles": {
            "P1": round(float(p_vals[0]), 2),
            "P5": round(float(p_vals[1]), 2),
            "P25": round(float(p_vals[2]), 2),
            "P50": round(float(p_vals[3]), 2),
            "P75": round(float(p_vals[4]), 2),
            "P95": round(float(p_vals[5]), 2),
            "P99": round(float(p_vals[6]), 2),
        },
    }


def _bin_16_to_256(hist65k: np.ndarray) -> np.ndarray:
    """Group exact 65536-bin 16-bit histogram into 256 uniform intensity buckets preserving exact sum."""
    return hist65k.reshape(256, 256).sum(axis=1).astype(np.int64)


def calculate_forensic_histogram(
    pixel_array: np.ndarray,
    info: Dict[str, Any],
    channel_mode: str = "rgb",
    source_label: str = "Original Evidence",
    case_id: str = "",
    evidence_id: str = "",
    sha256: str = "",
    analysis_run_id: str = "",
) -> HistogramData:
    """Calculate exact pixel-level histograms, normalized/CDF curves, stats, clipping, and tonal metrics.

    Preserves native 16-bit precision when input dtype is uint16, separates RGB from Alpha cleanly,
    and avoids integer-truncation inaccuracies in BT.601 luminance computation.
    """
    if not analysis_run_id:
        analysis_run_id = _new_run_id()

    if pixel_array is None or pixel_array.size == 0:
        return HistogramData(
            file_path=info.get("file_path", ""),
            file_name=info.get("file_name", ""),
            case_id=case_id,
            evidence_id=evidence_id,
            sha256=sha256,
            analysis_run_id=analysis_run_id,
            error_message=info.get("error", "Empty or invalid pixel array."),
            timestamp_ist=get_ist_timestamp(),
        )

    roi_val = info.get("roi")
    roi_tuple: Optional[Tuple[int, int, int, int]] = (
        (int(roi_val[0]), int(roi_val[1]), int(roi_val[2]), int(roi_val[3]))
        if isinstance(roi_val, (list, tuple)) and len(roi_val) == 4
        else None
    )
    roi_key = info.get("roi_key") or (",".join(str(v) for v in roi_tuple) if roi_tuple else "")

    is_16bit = bool(pixel_array.dtype == np.uint16 or info.get("bit_depth") == 16)
    bit_depth = 16 if is_16bit else 8
    n_bins = 65536 if is_16bit else 256
    intensity_max = 65535 if is_16bit else 255
    work_dtype = np.uint16 if is_16bit else np.uint8

    h, w = pixel_array.shape[:2]
    total_pixels = int(h * w)
    ndim = pixel_array.ndim
    channels = pixel_array.shape[2] if ndim == 3 else 1

    has_alpha = False
    is_gray = False
    rgb_array = None
    alpha_flat = None

    if ndim == 2:
        is_gray = True
        gray_array = pixel_array.astype(work_dtype, copy=False)
    elif ndim == 3 and channels == 2:
        # Pillow 'LA' mode: Grayscale + Alpha
        is_gray = True
        has_alpha = True
        gray_array = pixel_array[:, :, 0].astype(work_dtype, copy=False)
        alpha_flat = pixel_array[:, :, 1].astype(work_dtype, copy=False).ravel()
    elif ndim == 3 and channels >= 3:
        if channels == 4:
            has_alpha = True
            alpha_flat = pixel_array[:, :, 3].astype(work_dtype, copy=False).ravel()
        rgb_array = pixel_array[:, :, :3].astype(work_dtype, copy=False)
        if info.get("is_grayscale", False):
            is_gray = True
            gray_array = rgb_array[:, :, 0]
        else:
            # Explicit BT.601 rounded luminance (preserves full 8-bit or 16-bit integer scale)
            r_f = rgb_array[:, :, 0].astype(np.float64)
            g_f = rgb_array[:, :, 1].astype(np.float64)
            b_f = rgb_array[:, :, 2].astype(np.float64)
            lum = np.rint(0.299 * r_f + 0.587 * g_f + 0.114 * b_f)
            gray_array = np.clip(lum, 0, intensity_max).astype(work_dtype)
    else:
        is_gray = True
        gray_array = pixel_array.reshape(h, w).astype(work_dtype, copy=False)

    # 1. Exact Native & Overview Histograms via np.bincount
    gray_flat = gray_array.ravel()
    native_gray = np.bincount(gray_flat, minlength=n_bins)[:n_bins].astype(np.int64)
    hist_gray = _bin_16_to_256(native_gray) if is_16bit else native_gray

    hist_red = hist_green = hist_blue = None
    native_red = native_green = native_blue = None
    r_flat = g_flat = b_flat = None

    if rgb_array is not None and not is_gray:
        r_flat = rgb_array[:, :, 0].ravel()
        g_flat = rgb_array[:, :, 1].ravel()
        b_flat = rgb_array[:, :, 2].ravel()

        native_red = np.bincount(r_flat, minlength=n_bins)[:n_bins].astype(np.int64)
        native_green = np.bincount(g_flat, minlength=n_bins)[:n_bins].astype(np.int64)
        native_blue = np.bincount(b_flat, minlength=n_bins)[:n_bins].astype(np.int64)

        hist_red = _bin_16_to_256(native_red) if is_16bit else native_red
        hist_green = _bin_16_to_256(native_green) if is_16bit else native_green
        hist_blue = _bin_16_to_256(native_blue) if is_16bit else native_blue

    hist_alpha = None
    if has_alpha and alpha_flat is not None:
        native_alpha = np.bincount(alpha_flat, minlength=n_bins)[:n_bins].astype(np.int64)
        hist_alpha = _bin_16_to_256(native_alpha) if is_16bit else native_alpha

    # 2. Normalized Histograms & Cumulative Distribution Functions (256-bin overview)
    denom = float(max(1, total_pixels))
    norm_gray = hist_gray.astype(np.float64) / denom
    cdf_cnt_gray = np.cumsum(hist_gray).astype(np.int64)
    cdf_gray = (cdf_cnt_gray.astype(np.float64) / denom) * 100.0

    norm_red = norm_green = norm_blue = None
    cdf_red = cdf_green = cdf_blue = None
    cdf_cnt_red = cdf_cnt_green = cdf_cnt_blue = None

    if hist_red is not None and hist_green is not None and hist_blue is not None:
        norm_red = hist_red.astype(np.float64) / denom
        norm_green = hist_green.astype(np.float64) / denom
        norm_blue = hist_blue.astype(np.float64) / denom

        cdf_cnt_red = np.cumsum(hist_red).astype(np.int64)
        cdf_cnt_green = np.cumsum(hist_green).astype(np.int64)
        cdf_cnt_blue = np.cumsum(hist_blue).astype(np.int64)

        cdf_red = (cdf_cnt_red.astype(np.float64) / denom) * 100.0
        cdf_green = (cdf_cnt_green.astype(np.float64) / denom) * 100.0
        cdf_blue = (cdf_cnt_blue.astype(np.float64) / denom) * 100.0

    # 3. Verify Numerical Invariant
    invariant_passed = True
    invariant_notes_list = []
    if int(np.sum(hist_gray)) != total_pixels:
        invariant_passed = False
        invariant_notes_list.append(f"Gray sum mismatch ({int(np.sum(hist_gray))} != {total_pixels})")
    if is_16bit and int(np.sum(native_gray)) != total_pixels:
        invariant_passed = False
        invariant_notes_list.append(f"Native 16-bit gray sum mismatch ({int(np.sum(native_gray))} != {total_pixels})")

    if hist_red is not None and hist_green is not None and hist_blue is not None:
        if int(np.sum(hist_red)) != total_pixels:
            invariant_passed = False
            invariant_notes_list.append(f"Red sum mismatch ({int(np.sum(hist_red))} != {total_pixels})")
        if int(np.sum(hist_green)) != total_pixels:
            invariant_passed = False
            invariant_notes_list.append(f"Green sum mismatch ({int(np.sum(hist_green))} != {total_pixels})")
        if int(np.sum(hist_blue)) != total_pixels:
            invariant_passed = False
            invariant_notes_list.append(f"Blue sum mismatch ({int(np.sum(hist_blue))} != {total_pixels})")

    # 4. Exact Statistics (Grayscale / Luminance + Independent RGB Channels)
    stats_dict = _compute_array_stats(gray_flat, intensity_max)
    channel_stats: Dict[str, Dict[str, float]] = {}

    if (
        not is_gray
        and r_flat is not None
        and g_flat is not None
        and b_flat is not None
        and native_red is not None
        and native_green is not None
        and native_blue is not None
    ):
        stats_scope = (
            f"Luminance (BT.601 {'16-bit' if is_16bit else '8-bit'}) + Independent R/G/B Channels"
        )
        for ch_name, ch_flat, ch_native in [
            ("Red", r_flat, native_red),
            ("Green", g_flat, native_green),
            ("Blue", b_flat, native_blue),
        ]:
            channel_stats[ch_name] = {
                "mean": round(float(np.mean(ch_flat)), 2),
                "median": round(float(np.median(ch_flat)), 2),
                "std_dev": round(float(np.std(ch_flat)), 2),
                "min": int(np.min(ch_flat)),
                "max": int(np.max(ch_flat)),
                "dynamic_range": int(np.max(ch_flat)) - int(np.min(ch_flat)),
                "black_pct": round(float(ch_native[0]) * 100.0 / denom, 2),
                "white_pct": round(float(ch_native[intensity_max]) * 100.0 / denom, 2),
            }
    else:
        stats_scope = f"Grayscale (Single Channel, {'16-bit' if is_16bit else '8-bit'})"

    # 5. Clipping & Saturation Detection (using exact 0 and intensity_max native counts)
    black_count = int(native_gray[0])
    white_count = int(native_gray[intensity_max])
    clipping = {
        "black_count": black_count,
        "black_pct": round(black_count * 100.0 / denom, 2),
        "white_count": white_count,
        "white_pct": round(white_count * 100.0 / denom, 2),
        "black_intensity": 0,
        "white_intensity": intensity_max,
    }
    if native_red is not None and native_green is not None and native_blue is not None:
        clipping["red_black_pct"] = round(float(native_red[0]) * 100.0 / denom, 2)
        clipping["red_white_pct"] = round(float(native_red[intensity_max]) * 100.0 / denom, 2)
        clipping["green_black_pct"] = round(float(native_green[0]) * 100.0 / denom, 2)
        clipping["green_white_pct"] = round(float(native_green[intensity_max]) * 100.0 / denom, 2)
        clipping["blue_black_pct"] = round(float(native_blue[0]) * 100.0 / denom, 2)
        clipping["blue_white_pct"] = round(float(native_blue[intensity_max]) * 100.0 / denom, 2)

    # 6. Tonal Distribution:
    # 8-bit configurable reference ranges: Shadows (0-85), Midtones (86-170), Highlights (171-255)
    # 16-bit proportional cutoffs: Shadows (0-21845), Midtones (21846-43690), Highlights (43691-65535)
    if is_16bit:
        s_end = round((SHADOW_MAX_8BIT / 255.0) * 65535.0)       # 21845
        m_end = round((MIDTONE_MAX_8BIT / 255.0) * 65535.0)      # 43690
        shadows_count = int(np.sum(native_gray[0:s_end + 1]))
        midtones_count = int(np.sum(native_gray[s_end + 1:m_end + 1]))
        highlights_count = int(np.sum(native_gray[m_end + 1:65536]))
        s_range_str = f"0-{s_end:,}"
        m_range_str = f"{s_end + 1:,}-{m_end:,}"
        h_range_str = f"{m_end + 1:,}-65,535"
    else:
        shadows_count = int(np.sum(native_gray[0:86]))
        midtones_count = int(np.sum(native_gray[86:171]))
        highlights_count = int(np.sum(native_gray[171:256]))
        s_range_str = "0-85"
        m_range_str = "86-170"
        h_range_str = "171-255"

    tonal = {
        "shadows_count": shadows_count,
        "shadows_pct": round(shadows_count * 100.0 / denom, 2),
        "shadows_range": s_range_str,
        "midtones_count": midtones_count,
        "midtones_pct": round(midtones_count * 100.0 / denom, 2),
        "midtones_range": m_range_str,
        "highlights_count": highlights_count,
        "highlights_pct": round(highlights_count * 100.0 / denom, 2),
        "highlights_range": h_range_str,
    }

    hd = HistogramData(
        file_path=info.get("file_path", ""),
        file_name=info.get("file_name", ""),
        case_id=case_id,
        evidence_id=evidence_id,
        sha256=sha256,
        analysis_run_id=analysis_run_id,
        page_num=info.get("page_num", 1),
        total_pages=info.get("total_pages", 1),
        render_dpi=info.get("render_dpi", 150),
        source_label=source_label or info.get("source_label", "Original Evidence"),
        representation=info.get("representation", "original"),
        color_space=info.get("color_space", "RGB"),
        width=w,
        height=h,
        total_pixels=total_pixels,
        bit_depth=bit_depth,
        bins=n_bins,
        intensity_max=intensity_max,
        native_16bit=is_16bit,
        has_alpha=has_alpha,
        is_grayscale=is_gray,
        stats_scope=stats_scope,
        limitation_note=info.get("limitation_note", ""),
        roi=roi_tuple,
        roi_key=roi_key,
        channel_mode=channel_mode,
        hist_red=hist_red,
        hist_green=hist_green,
        hist_blue=hist_blue,
        hist_gray=hist_gray,
        hist_alpha=hist_alpha,
        native_hist_red=native_red if is_16bit else None,
        native_hist_green=native_green if is_16bit else None,
        native_hist_blue=native_blue if is_16bit else None,
        native_hist_gray=native_gray if is_16bit else None,
        norm_red=norm_red,
        norm_green=norm_green,
        norm_blue=norm_blue,
        norm_gray=norm_gray,
        cdf_red=cdf_red,
        cdf_green=cdf_green,
        cdf_blue=cdf_blue,
        cdf_gray=cdf_gray,
        cdf_counts_red=cdf_cnt_red,
        cdf_counts_green=cdf_cnt_green,
        cdf_counts_blue=cdf_cnt_blue,
        cdf_counts_gray=cdf_cnt_gray,
        stats=stats_dict,
        channel_stats=channel_stats,
        clipping=clipping,
        tonal=tonal,
        invariant_passed=invariant_passed,
        invariant_notes="; ".join(invariant_notes_list),
        timestamp_ist=get_ist_timestamp(),
    )
    hd.interpretation = generate_histogram_interpretation(hd)
    return hd


# ════════════════════════════════════════════════════════════════════
# FORENSIC EXPORTS (CSV & TXT)
# ════════════════════════════════════════════════════════════════════

def export_histogram_csv(hist_data: HistogramData, output_path: str) -> bool:
    """Export provenance metadata plus exact histogram bin counts, normalized proportions, and CDF values to CSV."""
    try:
        with open(output_path, "w", newline="", encoding="utf-8") as f:
            f.write(f"# Antordrishti Forensic Histogram Data\n")
            f.write(f"# Run ID: {hist_data.analysis_run_id or 'N/A'}\n")
            f.write(f"# Case ID: {hist_data.case_id or 'Unassigned'}\n")
            f.write(f"# Evidence ID: {hist_data.evidence_id or 'Unassigned'}\n")
            f.write(f"# SHA-256: {hist_data.sha256 or 'Not Recorded'}\n")
            f.write(f"# File: {hist_data.file_name} | Source: {hist_data.source_label}\n")
            f.write(f"# Dimensions: {hist_data.width}x{hist_data.height} ({hist_data.total_pixels} px) | {hist_data.bit_depth}-bit | {hist_data.color_space}\n")
            if hist_data.roi:
                f.write(f"# ROI: {hist_data.roi}\n")
            f.write(f"# Timestamp: {hist_data.timestamp_ist}\n")

            writer = csv.writer(f)
            if hist_data.native_16bit:
                writer.writerow([
                    "Bucket_Index", "Bin_Range_Start", "Bin_Range_End",
                    "Red_Count", "Green_Count", "Blue_Count", "Luminance_Gray_Count", "Alpha_Count",
                    "Norm_Gray", "CDF_Gray_Count", "CDF_Gray_Pct",
                    "CDF_Red_Pct", "CDF_Green_Pct", "CDF_Blue_Pct",
                ])
            else:
                writer.writerow([
                    "Intensity", "Red_Count", "Green_Count", "Blue_Count",
                    "Luminance_Gray_Count", "Alpha_Count",
                    "Norm_Gray", "CDF_Gray_Count", "CDF_Gray_Pct",
                    "CDF_Red_Pct", "CDF_Green_Pct", "CDF_Blue_Pct",
                ])

            for i in range(256):
                r_c = int(hist_data.hist_red[i]) if hist_data.hist_red is not None else 0
                g_c = int(hist_data.hist_green[i]) if hist_data.hist_green is not None else 0
                b_c = int(hist_data.hist_blue[i]) if hist_data.hist_blue is not None else 0
                k_c = int(hist_data.hist_gray[i]) if hist_data.hist_gray is not None else 0
                a_c = int(hist_data.hist_alpha[i]) if hist_data.hist_alpha is not None else 0
                n_k = f"{float(hist_data.norm_gray[i]):.8f}" if hist_data.norm_gray is not None else "0.0"
                cc_k = int(hist_data.cdf_counts_gray[i]) if hist_data.cdf_counts_gray is not None else 0
                c_k = f"{float(hist_data.cdf_gray[i]):.4f}" if hist_data.cdf_gray is not None else "0.0"
                c_r = f"{float(hist_data.cdf_red[i]):.4f}" if hist_data.cdf_red is not None else "0.0"
                c_g = f"{float(hist_data.cdf_green[i]):.4f}" if hist_data.cdf_green is not None else "0.0"
                c_b = f"{float(hist_data.cdf_blue[i]):.4f}" if hist_data.cdf_blue is not None else "0.0"

                if hist_data.native_16bit:
                    writer.writerow([i, i * 256, i * 256 + 255, r_c, g_c, b_c, k_c, a_c, n_k, cc_k, c_k, c_r, c_g, c_b])
                else:
                    writer.writerow([i, r_c, g_c, b_c, k_c, a_c, n_k, cc_k, c_k, c_r, c_g, c_b])
        return True
    except Exception as e:
        logger.error(f"CSV export failed: {e}")
        return False


def export_histogram_txt(hist_data: HistogramData, output_path: str) -> bool:
    """Export forensic histogram statistics, tonal ranges, interpretation, and provenance to TXT."""
    try:
        with open(output_path, "w", encoding="utf-8") as f:
            f.write("========================================================\n")
            f.write("   ANTORDRISHTI FORENSIC HISTOGRAM ANALYSIS REPORT      \n")
            f.write("========================================================\n\n")
            f.write(f"Run ID           : {hist_data.analysis_run_id or 'N/A'}\n")
            f.write(f"Generated (IST)  : {hist_data.timestamp_ist}\n")
            f.write(f"Case ID          : {hist_data.case_id or 'Unassigned'}\n")
            f.write(f"Evidence ID      : {hist_data.evidence_id or 'Unassigned'}\n")
            f.write(f"SHA-256          : {hist_data.sha256 or 'Not Recorded'}\n")
            f.write(f"File Name        : {hist_data.file_name}\n")
            f.write(f"File Path        : {hist_data.file_path}\n")
            f.write(f"Source           : {hist_data.source_label}\n")
            f.write(f"Representation   : {hist_data.representation}\n")
            if hist_data.roi:
                f.write(f"ROI (x, y, w, h) : {hist_data.roi}\n")
            f.write(f"Dimensions       : {hist_data.width} x {hist_data.height} px ({hist_data.total_pixels:,} total pixels)\n")
            f.write(f"Color Mode       : {hist_data.color_space} | Bit Depth: {hist_data.bit_depth}-bit | Bins: {hist_data.bins:,}\n")
            f.write(f"Stats Scope      : {hist_data.stats_scope}\n")
            if hist_data.total_pages > 1 or hist_data.file_path.lower().endswith(".pdf"):
                f.write(f"PDF Page         : {hist_data.page_num} of {hist_data.total_pages} @ {hist_data.render_dpi} DPI\n")
            if hist_data.limitation_note:
                f.write(f"Decoding Notice  : {hist_data.limitation_note}\n")
            f.write("\n")

            stats = hist_data.stats
            f.write("--------------------------------------------------------\n")
            f.write(f"1. PRIMARY INTENSITY STATISTICS ({hist_data.stats_scope})\n")
            f.write("--------------------------------------------------------\n")
            f.write(f"Pixel Count        : {stats.get('pixel_count', 0):,}\n")
            f.write(f"Mean Intensity     : {stats.get('mean', 'N/A')}\n")
            f.write(f"Median Intensity   : {stats.get('median', 'N/A')}\n")
            f.write(f"Std Deviation      : {stats.get('std_dev', 'N/A')}\n")
            f.write(f"Min Intensity      : {stats.get('min', 'N/A')}\n")
            f.write(f"Max Intensity      : {stats.get('max', 'N/A')}\n")
            f.write(f"Dynamic Range      : {stats.get('dynamic_range', 'N/A')} (0..{hist_data.intensity_max:,})\n\n")

            if hist_data.channel_stats:
                f.write("Independent RGB Channel Statistics:\n")
                for ch_name in ("Red", "Green", "Blue"):
                    cs = hist_data.channel_stats.get(ch_name, {})
                    f.write(
                        f"  {ch_name:<5} -> Mean: {cs.get('mean', 'N/A')} | Med: {cs.get('median', 'N/A')} | "
                        f"SD: {cs.get('std_dev', 'N/A')} | Range: {cs.get('min', 0)}..{cs.get('max', 0)}\n"
                    )
                f.write("\n")

            pcts = stats.get("percentiles", {})
            f.write("Percentiles:\n")
            f.write(f"  P1: {pcts.get('P1')}  | P5: {pcts.get('P5')}  | P25: {pcts.get('P25')}\n")
            f.write(f"  P50: {pcts.get('P50')} | P75: {pcts.get('P75')} | P95: {pcts.get('P95')} | P99: {pcts.get('P99')}\n\n")

            f.write("--------------------------------------------------------\n")
            f.write("2. CLIPPING & SATURATION ANALYSIS\n")
            f.write("--------------------------------------------------------\n")
            clip = hist_data.clipping
            f.write(f"Black Clipping (Intensity 0)       : {clip.get('black_count', 0):,} pixels ({clip.get('black_pct', 0)}%)\n")
            f.write(f"White Clipping (Intensity {hist_data.intensity_max:,}) : {clip.get('white_count', 0):,} pixels ({clip.get('white_pct', 0)}%)\n\n")

            if hist_data.channel_stats:
                f.write("Per-Channel Clipping:\n")
                f.write(f"  Red   -> Black: {clip.get('red_black_pct', 0)}% | White: {clip.get('red_white_pct', 0)}%\n")
                f.write(f"  Green -> Black: {clip.get('green_black_pct', 0)}% | White: {clip.get('green_white_pct', 0)}%\n")
                f.write(f"  Blue  -> Black: {clip.get('blue_black_pct', 0)}% | White: {clip.get('blue_white_pct', 0)}%\n\n")

            f.write("--------------------------------------------------------\n")
            f.write("3. TONAL DISTRIBUTION (Configurable Analytical Ranges)\n")
            f.write("--------------------------------------------------------\n")
            tonal = hist_data.tonal
            f.write(f"Shadows ({tonal.get('shadows_range', '0-85')})     : {tonal.get('shadows_count', 0):,} pixels ({tonal.get('shadows_pct', 0)}%)\n")
            f.write(f"Midtones ({tonal.get('midtones_range', '86-170')})  : {tonal.get('midtones_count', 0):,} pixels ({tonal.get('midtones_pct', 0)}%)\n")
            f.write(f"Highlights ({tonal.get('highlights_range', '171-255')}): {tonal.get('highlights_count', 0):,} pixels ({tonal.get('highlights_pct', 0)}%)\n\n")

            interp = hist_data.interpretation or generate_histogram_interpretation(hist_data)
            f.write("--------------------------------------------------------\n")
            f.write("4. HISTOGRAM INTERPRETATION\n")
            f.write("--------------------------------------------------------\n")
            for k, v in interp.items():
                f.write(f"{k}:\n  {v}\n")
            f.write("\n")

            f.write("--------------------------------------------------------\n")
            f.write("5. NUMERICAL INVARIANT & PROVENANCE\n")
            f.write("--------------------------------------------------------\n")
            f.write(f"Invariant Verification : {'PASSED (Sum == Total Pixels)' if hist_data.invariant_passed else 'FAILED'}\n")
            if not hist_data.invariant_passed:
                f.write(f"Invariant Notes        : {hist_data.invariant_notes}\n")
            f.write("\n========================================================\n")
            f.write("      END OF ANTORDRISHTI HISTOGRAM EXAMINATION REPORT  \n")
            f.write("========================================================\n")
        return True
    except Exception as e:
        logger.error(f"TXT export failed: {e}")
        return False


# ════════════════════════════════════════════════════════════════════
# PLOT GEOMETRY & INTERACTIVE FORENSIC RENDERER
# ════════════════════════════════════════════════════════════════════

def get_plot_geometry(
    width: int = 800,
    height: int = 420,
    x_range: Optional[Tuple[int, int]] = None,
) -> Dict[str, Any]:
    """Return exact canvas plot margins and active bin slice bounds."""
    w = max(320, int(width))
    h = max(220, int(height))
    pad_left = 74
    pad_right = 56
    pad_top = 48
    pad_bottom = 48
    plot_w = max(40, w - pad_left - pad_right)
    plot_h = max(40, h - pad_top - pad_bottom)

    x_min, x_max = (0, 255)
    if x_range is not None:
        x_min = max(0, min(254, int(x_range[0])))
        x_max = max(x_min + 1, min(255, int(x_range[1])))

    return {
        "width": w,
        "height": h,
        "pad_left": pad_left,
        "pad_right": pad_right,
        "pad_top": pad_top,
        "pad_bottom": pad_bottom,
        "plot_w": plot_w,
        "plot_h": plot_h,
        "x_min": x_min,
        "x_max": x_max,
    }


def _format_y_label(val: float, y_unit: str) -> str:
    if y_unit in ("percentage", "cumulative_pct"):
        return f"{val:.1f}%" if val < 10 else f"{val:.0f}%"
    if y_unit == "proportion":
        return f"{val:.3f}" if val < 0.1 else f"{val:.2f}"
    if val >= 1_000_000:
        return f"{val / 1_000_000:.2f}M"
    if val >= 10_000:
        return f"{val / 1_000:.1f}K"
    return f"{int(round(val)):,}"


def render_histogram_plot_image(
    hist_data: HistogramData,
    mode: str = "rgb",
    log_scale: bool = False,
    show_cdf: bool = False,
    width: int = 800,
    height: int = 420,
    hover_bin: Optional[int] = None,
    y_unit: str = "auto",
    x_range: Optional[Tuple[int, int]] = None,
) -> np.ndarray:
    """Render a crisp, accurately scaled forensic histogram plot image (BGR format).

    Supports:
    - mode: 'rgb', 'grayscale', 'luminance', 'red', 'green', 'blue', 'alpha', 'cdf', 'normalized'
    - y_unit: 'auto', 'count', 'log', 'proportion', 'percentage', 'cumulative_pct', 'cumulative_count'
    - x_range: Optional (min_bin, max_bin) slice on [0, 255] for interactive zoom
    - log_scale: Legacy flag equivalent to y_unit='log' when y_unit=='auto'
    - show_cdf: Overlays CDF percentage curve (0-100% right axis) on non-CDF modes
    - hover_bin: Renders cursor crosshair & per-channel readout box
    """
    geom = get_plot_geometry(width, height, x_range=x_range)
    w = geom["width"]
    h = geom["height"]
    pad_left = geom["pad_left"]
    pad_top = geom["pad_top"]
    plot_w = geom["plot_w"]
    plot_h = geom["plot_h"]
    x_min = geom["x_min"]
    x_max = geom["x_max"]
    span = max(1, x_max - x_min)

    canvas = np.ones((h, w, 3), dtype=np.uint8) * 255
    mode_clean = (mode or "rgb").strip().lower()

    # Resolve Y-axis unit unambiguously
    effective_unit = (y_unit or "auto").strip().lower()
    if effective_unit == "auto":
        if mode_clean == "cdf":
            effective_unit = "cumulative_pct"
        elif mode_clean == "normalized":
            effective_unit = "percentage"
        elif log_scale:
            effective_unit = "log"
        else:
            effective_unit = "count"
    elif log_scale and mode_clean not in ("cdf", "normalized"):
        effective_unit = "log"

    total_px = float(max(1, hist_data.total_pixels))

    # Plot background
    cv2.rectangle(canvas, (pad_left, pad_top), (pad_left + plot_w, pad_top + plot_h), (248, 250, 252), -1)

    # Horizontal grid lines (5 intervals = 4 steps)
    for y_idx in range(5):
        gy = int(pad_top + y_idx * plot_h / 4)
        cv2.line(canvas, (pad_left, gy), (pad_left + plot_w, gy), (226, 232, 240), 1)

    # Vertical grid lines across visible zoomed range
    x_tick_bins = [int(round(x_min + k * span / 4.0)) for k in range(5)]
    for xb in x_tick_bins:
        gx = int(pad_left + ((xb - x_min) * plot_w / float(span)))
        cv2.line(canvas, (gx, pad_top), (gx, pad_top + plot_h), (226, 232, 240), 1)

    # Build channel series: (y_values_256, cdf_pct_256, color_bgr, label)
    def _series_for_channel(h_arr, norm_arr, cdf_pct_arr, cdf_cnt_arr):
        if h_arr is None:
            return None
        if effective_unit == "cumulative_pct":
            if cdf_pct_arr is not None:
                return cdf_pct_arr.astype(np.float64)
            return (np.cumsum(h_arr).astype(np.float64) / total_px) * 100.0
        if effective_unit == "cumulative_count":
            if cdf_cnt_arr is not None:
                return cdf_cnt_arr.astype(np.float64)
            return np.cumsum(h_arr).astype(np.float64)
        if effective_unit == "proportion":
            if norm_arr is not None:
                return norm_arr.astype(np.float64)
            return h_arr.astype(np.float64) / total_px
        if effective_unit == "percentage":
            if norm_arr is not None:
                return norm_arr.astype(np.float64) * 100.0
            return (h_arr.astype(np.float64) / total_px) * 100.0
        return h_arr.astype(np.float64)

    channels_to_draw = []
    if mode_clean in ("rgb", "cdf", "normalized") and hist_data.hist_red is not None and not hist_data.is_grayscale:
        channels_to_draw = [
            (_series_for_channel(hist_data.hist_blue, hist_data.norm_blue, hist_data.cdf_blue, hist_data.cdf_counts_blue),
             hist_data.cdf_blue, (215, 99, 37), "B"),
            (_series_for_channel(hist_data.hist_green, hist_data.norm_green, hist_data.cdf_green, hist_data.cdf_counts_green),
             hist_data.cdf_green, (62, 158, 30), "G"),
            (_series_for_channel(hist_data.hist_red, hist_data.norm_red, hist_data.cdf_red, hist_data.cdf_counts_red),
             hist_data.cdf_red, (45, 45, 215), "R"),
        ]
        if mode_clean == "cdf":
            channels_to_draw.append((
                _series_for_channel(hist_data.hist_gray, hist_data.norm_gray, hist_data.cdf_gray, hist_data.cdf_counts_gray),
                hist_data.cdf_gray, (23, 33, 45), "Lum"
            ))
    elif mode_clean == "red" and hist_data.hist_red is not None:
        channels_to_draw = [(_series_for_channel(hist_data.hist_red, hist_data.norm_red, hist_data.cdf_red, hist_data.cdf_counts_red),
                             hist_data.cdf_red, (45, 45, 215), "Red")]
    elif mode_clean == "green" and hist_data.hist_green is not None:
        channels_to_draw = [(_series_for_channel(hist_data.hist_green, hist_data.norm_green, hist_data.cdf_green, hist_data.cdf_counts_green),
                             hist_data.cdf_green, (62, 158, 30), "Green")]
    elif mode_clean == "blue" and hist_data.hist_blue is not None:
        channels_to_draw = [(_series_for_channel(hist_data.hist_blue, hist_data.norm_blue, hist_data.cdf_blue, hist_data.cdf_counts_blue),
                             hist_data.cdf_blue, (215, 99, 37), "Blue")]
    elif mode_clean == "alpha" and hist_data.hist_alpha is not None:
        channels_to_draw = [(_series_for_channel(hist_data.hist_alpha, None, None, None),
                             None, (113, 128, 142), "Alpha")]
    else:
        ghist = hist_data.hist_gray if hist_data.hist_gray is not None else np.zeros(256, dtype=np.int64)
        channels_to_draw = [(_series_for_channel(ghist, hist_data.norm_gray, hist_data.cdf_gray, hist_data.cdf_counts_gray),
                             hist_data.cdf_gray, (55, 71, 90), "Grayscale")]

    # Peak value inside the visible X range
    max_val = 0.0
    for y_arr, _, _, _ in channels_to_draw:
        if y_arr is not None and len(y_arr) > x_max:
            m = float(np.max(y_arr[x_min:x_max + 1]))
            if m > max_val:
                max_val = m
    if effective_unit == "cumulative_pct":
        max_val = 100.0
    elif max_val <= 0:
        max_val = 1.0

    def _scale_y(val: float) -> int:
        if effective_unit == "log":
            log_max = math.log10(max_val + 1.0)
            log_val = math.log10(max(0.0, val) + 1.0)
            frac = (log_val / log_max) if log_max > 0 else 0.0
        else:
            frac = max(0.0, val) / max_val
        frac = min(1.0, max(0.0, frac))
        return int(pad_top + plot_h - (frac * (plot_h - 8)))

    # Draw channel curves
    for y_arr, cdf_arr, color, _ in channels_to_draw:
        if y_arr is None:
            continue
        pts = []
        for i in range(x_min, x_max + 1):
            px = int(pad_left + ((i - x_min) * plot_w / float(span)))
            py = _scale_y(float(y_arr[i]))
            pts.append((px, py))

        if len(channels_to_draw) == 1 and mode_clean != "cdf" and len(pts) >= 2:
            poly_pts = [(pts[0][0], pad_top + plot_h)] + pts + [(pts[-1][0], pad_top + plot_h)]
            cv2.fillPoly(canvas, [np.array(poly_pts, dtype=np.int32)], (236, 244, 245))

        for j in range(1, len(pts)):
            cv2.line(canvas, pts[j - 1], pts[j], color, 2, cv2.LINE_AA)

        # Secondary CDF overlay when requested on non-CDF view
        if show_cdf and mode_clean != "cdf" and cdf_arr is not None:
            cdf_pts = []
            for i in range(x_min, x_max + 1):
                cx = int(pad_left + ((i - x_min) * plot_w / float(span)))
                cy = int(pad_top + plot_h - ((float(cdf_arr[i]) / 100.0) * (plot_h - 8)))
                cdf_pts.append((cx, cy))
            for j in range(1, len(cdf_pts)):
                cv2.line(canvas, cdf_pts[j - 1], cdf_pts[j], (145, 145, 34), 1, cv2.LINE_AA)

    # Outer plot border
    cv2.rectangle(canvas, (pad_left, pad_top), (pad_left + plot_w, pad_top + plot_h), (203, 213, 225), 1)

    # Right axis labels when CDF is shown as overlay or standalone
    if show_cdf and mode_clean != "cdf":
        for pct_tick in (0, 50, 100):
            ry = int(pad_top + plot_h - ((pct_tick / 100.0) * (plot_h - 8)))
            cv2.putText(canvas, f"{pct_tick}%", (pad_left + plot_w + 6, ry + 4),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.34, (34, 157, 145), 1, cv2.LINE_AA)

    # Hover cursor inspection
    if hover_bin is not None and x_min <= hover_bin <= x_max:
        hx = int(pad_left + ((hover_bin - x_min) * plot_w / float(span)))
        cv2.line(canvas, (hx, pad_top), (hx, pad_top + plot_h), (34, 157, 145), 1, cv2.LINE_AA)

        if hist_data.native_16bit:
            b_start = hover_bin * 256
            hover_text = f"Bucket {hover_bin} ({b_start:,}-{b_start + 255:,})"
        else:
            hover_text = f"Intensity: {hover_bin}"

        if (
            mode_clean in ("rgb", "cdf", "normalized")
            and hist_data.hist_red is not None
            and hist_data.hist_green is not None
            and hist_data.hist_blue is not None
            and not hist_data.is_grayscale
        ):
            if (
                effective_unit == "cumulative_pct"
                and hist_data.cdf_red is not None
                and hist_data.cdf_green is not None
                and hist_data.cdf_blue is not None
            ):
                r_v = float(hist_data.cdf_red[hover_bin])
                g_v = float(hist_data.cdf_green[hover_bin])
                b_v = float(hist_data.cdf_blue[hover_bin])
                hover_sub = f"CDF R:{r_v:.1f}% G:{g_v:.1f}% B:{b_v:.1f}%"
            elif (
                effective_unit == "percentage"
                and hist_data.norm_red is not None
                and hist_data.norm_green is not None
                and hist_data.norm_blue is not None
            ):
                r_v = float(hist_data.norm_red[hover_bin]) * 100.0
                g_v = float(hist_data.norm_green[hover_bin]) * 100.0
                b_v = float(hist_data.norm_blue[hover_bin]) * 100.0
                hover_sub = f"R:{r_v:.2f}% G:{g_v:.2f}% B:{b_v:.2f}%"
            elif (
                effective_unit == "proportion"
                and hist_data.norm_red is not None
                and hist_data.norm_green is not None
                and hist_data.norm_blue is not None
            ):
                r_v = float(hist_data.norm_red[hover_bin])
                g_v = float(hist_data.norm_green[hover_bin])
                b_v = float(hist_data.norm_blue[hover_bin])
                hover_sub = f"R:{r_v:.3f} G:{g_v:.3f} B:{b_v:.3f}"
            else:
                r_c = int(hist_data.hist_red[hover_bin])
                g_c = int(hist_data.hist_green[hover_bin])
                b_c = int(hist_data.hist_blue[hover_bin])
                hover_sub = f"R:{r_c:,}  G:{g_c:,}  B:{b_c:,}"
        else:
            target_h = hist_data.hist_gray
            target_n = hist_data.norm_gray
            target_c = hist_data.cdf_gray
            if mode_clean == "red" and hist_data.hist_red is not None:
                target_h, target_n, target_c = hist_data.hist_red, hist_data.norm_red, hist_data.cdf_red
            elif mode_clean == "green" and hist_data.hist_green is not None:
                target_h, target_n, target_c = hist_data.hist_green, hist_data.norm_green, hist_data.cdf_green
            elif mode_clean == "blue" and hist_data.hist_blue is not None:
                target_h, target_n, target_c = hist_data.hist_blue, hist_data.norm_blue, hist_data.cdf_blue
            elif mode_clean == "alpha" and hist_data.hist_alpha is not None:
                target_h, target_n, target_c = hist_data.hist_alpha, None, None

            cnt = int(target_h[hover_bin]) if target_h is not None else 0
            if effective_unit == "cumulative_pct" and target_c is not None and target_h is not None:
                hover_sub = f"CDF: {float(target_c[hover_bin]):.2f}% ({int(np.sum(target_h[:hover_bin+1])):,} px)"
            elif effective_unit == "percentage" and target_n is not None:
                hover_sub = f"{float(target_n[hover_bin])*100.0:.3f}% ({cnt:,} px)"
            elif effective_unit == "proportion" and target_n is not None:
                hover_sub = f"P={float(target_n[hover_bin]):.5f} ({cnt:,} px)"
            else:
                pct = (cnt / total_px) * 100.0
                hover_sub = f"Count: {cnt:,} ({pct:.2f}%)"

        box_w = min(230, max(175, plot_w - 20))
        box_h = 42
        bx = pad_left + plot_w - box_w - 8
        by = pad_top + 8
        cv2.rectangle(canvas, (bx, by), (bx + box_w, by + box_h), (248, 250, 252), -1)
        cv2.rectangle(canvas, (bx, by), (bx + box_w, by + box_h), (34, 157, 145), 1)
        cv2.putText(canvas, hover_text, (bx + 8, by + 16), cv2.FONT_HERSHEY_SIMPLEX, 0.38, (27, 126, 116), 1, cv2.LINE_AA)
        cv2.putText(canvas, hover_sub, (bx + 8, by + 32), cv2.FONT_HERSHEY_SIMPLEX, 0.36, (23, 33, 45), 1, cv2.LINE_AA)

    # X-Axis Ticks & Label
    for xb in x_tick_bins:
        gx = int(pad_left + ((xb - x_min) * plot_w / float(span)))
        disp_x = xb * 256 if hist_data.native_16bit else xb
        lbl = f"{disp_x // 1000}K" if hist_data.native_16bit and disp_x >= 1000 else str(disp_x)
        cv2.putText(canvas, lbl, (max(pad_left - 8, min(pad_left + plot_w - 22, gx - 10)), pad_top + plot_h + 16),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.35, (100, 116, 139), 1, cv2.LINE_AA)

    if hist_data.native_16bit:
        x_range_label = f"Pixel Intensity (0 - 65,535 | Bucket {x_min}-{x_max})" if x_range else "Pixel Intensity (16-bit: 0 - 65,535)"
    else:
        x_range_label = f"Pixel Intensity (Zoomed: {x_min} - {x_max})" if x_range else "Pixel Intensity (0 - 255)"
    cv2.putText(canvas, x_range_label, (pad_left + max(10, int(plot_w / 2) - 85), h - 10),
                cv2.FONT_HERSHEY_SIMPLEX, 0.38, (71, 85, 105), 1, cv2.LINE_AA)

    # Y-Axis Tick Labels (Top, Mid, Bottom) + Explicit Unit Banner
    y_unit_names = {
        "count": "Pixel Count",
        "log": "Log10(Count+1)",
        "proportion": "Proportion (0-1)",
        "percentage": "% of Pixels",
        "cumulative_pct": "Cumulative %",
        "cumulative_count": "Cumulative Px",
    }
    for step_idx in range(5):
        gy = int(pad_top + step_idx * plot_h / 4)
        frac_from_bottom = 1.0 - (step_idx / 4.0)
        if effective_unit == "log":
            raw_v = (10 ** (frac_from_bottom * math.log10(max_val + 1.0))) - 1.0
        else:
            raw_v = max_val * frac_from_bottom
        tick_str = _format_y_label(raw_v, effective_unit)
        cv2.putText(canvas, tick_str, (6, gy + 4), cv2.FONT_HERSHEY_SIMPLEX, 0.33, (100, 116, 139), 1, cv2.LINE_AA)

    cv2.putText(canvas, y_unit_names.get(effective_unit, "Pixel Count"), (6, pad_top - 10),
                cv2.FONT_HERSHEY_SIMPLEX, 0.34, (34, 157, 145), 1, cv2.LINE_AA)

    # Title Banner
    mode_titles = {
        "rgb": "RGB COMBINED",
        "grayscale": "GRAYSCALE LUMINANCE",
        "luminance": "GRAYSCALE LUMINANCE",
        "red": "RED CHANNEL",
        "green": "GREEN CHANNEL",
        "blue": "BLUE CHANNEL",
        "alpha": "ALPHA CHANNEL",
        "cdf": "CUMULATIVE DISTRIBUTION (CDF)",
        "normalized": "NORMALIZED HISTOGRAM",
    }
    unit_badge = y_unit_names.get(effective_unit, "Count").upper()
    zoom_badge = f"  [ZOOM {x_min}-{x_max}]" if x_range else ""
    cdf_badge = "  [+CDF]" if (show_cdf and mode_clean != "cdf") else ""
    src_short = hist_data.source_label[:38]
    title = f"{mode_titles.get(mode_clean, mode_clean.upper())}  |  {src_short}  |  {unit_badge}{cdf_badge}{zoom_badge}"
    cv2.putText(canvas, title, (pad_left, 22), cv2.FONT_HERSHEY_SIMPLEX, 0.39, (23, 33, 45), 1, cv2.LINE_AA)

    return canvas
