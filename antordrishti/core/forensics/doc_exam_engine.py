"""
Antordrishti — Dual-Track Document Examination Engine
Unified deterministic PDF stream (Track A) + high-DPI computer vision (Track B) +
Hybrid pipeline orchestrating all 7 questioned document examination analyzers.

All optional heavy dependencies (scipy, skimage, onnxruntime, fitz) are checked via
importlib.util.find_spec with pure NumPy/OpenCV fallbacks so execution never crashes.
"""

import os
import math
import time
import logging
import importlib.util
from dataclasses import dataclass, field
from typing import Optional, Dict, Any, List, Tuple, Callable

import numpy as np
import cv2
from PIL import Image

logger = logging.getLogger("antordrishti.doc_exam_engine")

# Dependency availability detection via importlib.util.find_spec
HAS_FITZ = importlib.util.find_spec("fitz") is not None
HAS_SCIPY = importlib.util.find_spec("scipy") is not None
HAS_SKIMAGE = importlib.util.find_spec("skimage") is not None
HAS_ONNXRUNTIME = importlib.util.find_spec("onnxruntime") is not None

if HAS_FITZ:
    import fitz  # type: ignore
else:
    fitz = None  # type: ignore

if HAS_SKIMAGE:
    try:
        from skimage.filters import threshold_sauvola as _sk_sauvola  # type: ignore
        from skimage.morphology import skeletonize as _sk_skeletonize  # type: ignore
    except Exception:
        _sk_sauvola = None
        _sk_skeletonize = None
else:
    _sk_sauvola = None
    _sk_skeletonize = None


# ════════════════════════════════════════════════════════════════════
# DATA CONTRACTS
# ════════════════════════════════════════════════════════════════════

@dataclass
class PageContextData:
    """Cached per-page Track A (vector PDF) and Track B (300 DPI raster CV) representations."""
    page_num: int                         # 1-indexed
    is_pdf: bool = False
    width_pt: float = 0.0
    height_pt: float = 0.0
    cropbox: Tuple[float, float, float, float] = (0.0, 0.0, 0.0, 0.0)
    mediabox: Tuple[float, float, float, float] = (0.0, 0.0, 0.0, 0.0)
    dpi: int = 300
    # Track A structures (empty for pure raster images)
    rawdict: Dict[str, Any] = field(default_factory=dict)
    drawings: List[Dict[str, Any]] = field(default_factory=list)
    images_info: List[Dict[str, Any]] = field(default_factory=list)
    content_stream_text: str = ""
    has_vector_text: bool = False
    has_embedded_images: bool = False
    # Track B raster matrices (BGR 8-bit & grayscale)
    bgr: Optional[np.ndarray] = None
    gray: Optional[np.ndarray] = None
    binary: Optional[np.ndarray] = None     # Sauvola foreground (255 = ink, 0 = background)
    skew_angle_deg: float = 0.0

    @property
    def track_mode(self) -> str:
        if self.has_vector_text and (self.has_embedded_images or self.bgr is not None):
            return "Hybrid (Track A + Track B)"
        if self.has_vector_text:
            return "Track A (Vector PDF)"
        return "Track B (300 DPI CV)"


@dataclass
class LoadedDocumentContext:
    """Loaded active evidence cache shared cleanly across all 7 analyzers in one run."""
    file_path: str
    file_name: str = ""
    sha256: str = ""
    evidence_id: str = ""
    case_id: str = ""
    is_pdf: bool = False
    total_pages: int = 1
    analyzed_pages: int = 0
    encrypted: bool = False
    error_message: str = ""
    pages: List[PageContextData] = field(default_factory=list)

    @property
    def primary_track(self) -> str:
        if not self.pages:
            return "Unavailable"
        tracks = {p.track_mode for p in self.pages}
        if any("Hybrid" in t for t in tracks) or (
            any("Track A" in t for t in tracks) and any("Track B" in t for t in tracks)
        ):
            return "Hybrid (Track A + Track B)"
        return next(iter(tracks))


@dataclass
class ModuleExaminationResult:
    """Structured result emitted by each of the 7 Document Examination analyzers."""
    module_key: str
    module_title: str
    track_used: str = "Track B (300 DPI CV)"
    status: str = "Normal"              # "Normal" | "Anomaly Detected" | "Warning" | "Inconclusive"
    confidence: float = 0.0
    metrics: List[Dict[str, Any]] = field(default_factory=list)
    anomalies: List[Dict[str, Any]] = field(default_factory=list)
    summary: str = ""
    error: Optional[str] = None
    elapsed_ms: float = 0.0


@dataclass
class FullExaminationReport:
    """Aggregated report across all executed Document Examination modules."""
    file_path: str
    file_name: str = ""
    sha256: str = ""
    evidence_id: str = ""
    case_id: str = ""
    is_pdf: bool = False
    page_count: int = 1
    track_used: str = ""
    overall_verdict: str = "Not Analysed"  # "Authentic / Consistent" | "Minor Anomalies" | "Tampering Indicators Detected" | "Inconclusive"
    total_anomalies: int = 0
    high_severity_count: int = 0
    medium_severity_count: int = 0
    risk_score: float = 0.0              # 0..100
    results: Dict[str, ModuleExaminationResult] = field(default_factory=dict)
    error_message: str = ""


def make_metric(
    key: str,
    measured_value: str,
    baseline_value: str = "N/A",
    status: str = "Normal",
    confidence: float = 90.0,
) -> Dict[str, Any]:
    """Helper constructing a consistent UI metric dictionary."""
    return {
        "key": key,
        "measured_value": str(measured_value),
        "baseline_value": str(baseline_value),
        "status": status,
        "confidence": round(float(max(0.0, min(100.0, confidence))), 1),
    }


def make_anomaly(
    page: int,
    bbox: List[float],
    module: str,
    metric: str,
    observed: str,
    baseline: str,
    confidence: float,
    detail: str,
    severity: str = "Medium",
) -> Dict[str, Any]:
    """Helper constructing a consistent AnomalyRecord dictionary."""
    clean_bbox = [round(float(v), 1) for v in (bbox[:4] if len(bbox) >= 4 else [0.0, 0.0, 0.0, 0.0])]
    sev = severity if severity in ("High", "Medium", "Low") else "Medium"
    return {
        "page": int(page),
        "bbox": clean_bbox,
        "module": module,
        "metric": metric,
        "observed": str(observed),
        "baseline": str(baseline),
        "confidence": round(float(max(0.0, min(100.0, confidence))), 1),
        "detail": str(detail),
        "severity": sev,
    }


# ════════════════════════════════════════════════════════════════════
# ROBUST STATISTICAL ANOMALY SCORING (2.5σ & 1.5×IQR)
# ════════════════════════════════════════════════════════════════════

def compute_robust_baseline(values: List[float]) -> Dict[str, float]:
    """Compute median, IQR, mean, std, and MAD-scaled robust sigma."""
    if not values:
        return {"median": 0.0, "q1": 0.0, "q3": 0.0, "iqr": 0.0, "mean": 0.0, "std": 0.0, "robust_sigma": 0.0}
    arr = np.asarray(values, dtype=np.float64)
    arr = arr[np.isfinite(arr)]
    if arr.size == 0:
        return {"median": 0.0, "q1": 0.0, "q3": 0.0, "iqr": 0.0, "mean": 0.0, "std": 0.0, "robust_sigma": 0.0}
    med = float(np.median(arr))
    q1 = float(np.percentile(arr, 25))
    q3 = float(np.percentile(arr, 75))
    iqr = max(0.0, q3 - q1)
    mad = float(np.median(np.abs(arr - med)))
    robust_sigma = 1.4826 * mad
    std = float(np.std(arr))
    # Use the larger non-zero scale or small floor so discrete steps don't zero-divide
    return {
        "median": med,
        "q1": q1,
        "q3": q3,
        "iqr": iqr,
        "mean": float(np.mean(arr)),
        "std": std,
        "robust_sigma": robust_sigma if robust_sigma > 1e-6 else std,
    }


def detect_statistical_outliers(
    values: List[float],
    z_thresh: float = 2.5,
    iqr_mult: float = 1.5,
    min_delta: float = 0.0,
) -> Tuple[List[int], Dict[str, float]]:
    """Return indices deviating beyond 2.5σ OR 1.5×IQR from the baseline (with minimum practical delta)."""
    base = compute_robust_baseline(values)
    if len(values) < 4:
        return [], base
    med = base["median"]
    q1 = base["q1"]
    q3 = base["q3"]
    iqr = base["iqr"]
    sigma = max(base["robust_sigma"], base["std"])

    outlier_idxs: List[int] = []
    for idx, val in enumerate(values):
        if not np.isfinite(val):
            continue
        delta = abs(val - med)
        if delta < min_delta:
            continue
        is_z = sigma > 1e-6 and (delta / sigma) >= z_thresh
        is_iqr = iqr > 1e-6 and (val < (q1 - iqr_mult * iqr) or val > (q3 + iqr_mult * iqr))
        # When IQR == 0 (e.g. tight uniform column) but single item differs meaningfully (> min_delta)
        is_tight_jump = (iqr <= 1e-6 and sigma <= 1e-6 and min_delta > 0 and delta >= min_delta)
        if is_z or is_iqr or is_tight_jump:
            outlier_idxs.append(idx)
    return outlier_idxs, base


# ════════════════════════════════════════════════════════════════════
# COMPUTER VISION & SIGNAL PROCESSING PRIMITIVES (WITH FALLBACKS)
# ════════════════════════════════════════════════════════════════════

def sauvola_threshold(gray: np.ndarray, window_size: int = 25, k: float = 0.2) -> np.ndarray:
    """Return binary foreground mask (255 = dark ink, 0 = light background) using fast integral Sauvola."""
    if gray is None or gray.size == 0:
        return np.zeros((1, 1), dtype=np.uint8)
    g = gray if gray.ndim == 2 else cv2.cvtColor(gray, cv2.COLOR_BGR2GRAY)
    ws = max(7, int(window_size) | 1)
    # Fast C-accelerated OpenCV integral boxFilter Sauvola (~100x faster than full-frame Python loops on 300 DPI pages)
    g_f = g.astype(np.float32)
    mean = cv2.boxFilter(g_f, ddepth=-1, ksize=(ws, ws), borderType=cv2.BORDER_REPLICATE)
    mean_sq = cv2.boxFilter(g_f * g_f, ddepth=-1, ksize=(ws, ws), borderType=cv2.BORDER_REPLICATE)
    var = np.maximum(0.0, mean_sq - mean * mean)
    std = np.sqrt(var)
    thresh = mean * (1.0 + k * ((std / 128.0) - 1.0))
    return np.where(g_f < thresh, 255, 0).astype(np.uint8)


def skeletonize_binary(mask_255: np.ndarray) -> np.ndarray:
    """Return 1-pixel morphological skeleton (uint8 0/255) with bounded fast OpenCV/skimage path."""
    if mask_255 is None or mask_255.size == 0:
        return np.zeros((1, 1), dtype=np.uint8)
    bw = (mask_255 > 0)
    if not np.any(bw):
        return np.zeros_like(mask_255, dtype=np.uint8)

    if _sk_skeletonize is not None and (mask_255.shape[0] * mask_255.shape[1]) <= 1_800_000:
        try:
            skel = _sk_skeletonize(bw)
            return (skel.astype(np.uint8) * 255)
        except Exception:
            pass

    # Pure OpenCV morphological skeletonization (fast C++ loop capped at 20 iterations for stroke widths <= 40px)
    img = (bw.astype(np.uint8) * 255).copy()
    skel = np.zeros_like(img)
    element = cv2.getStructuringElement(cv2.MORPH_CROSS, (3, 3))
    for _ in range(20):
        eroded = cv2.erode(img, element)
        opened = cv2.dilate(eroded, element)
        temp = cv2.subtract(img, opened)
        skel = cv2.bitwise_or(skel, temp)
        img = eroded
        if cv2.countNonZero(img) == 0:
            break
    return skel


def distance_transform_stroke_width(mask_255: np.ndarray) -> Tuple[float, float, np.ndarray]:
    """Compute stroke width distribution (median_px, std_px, width_map) from foreground distance transform."""
    if mask_255 is None or cv2.countNonZero(mask_255) == 0:
        return 0.0, 0.0, np.zeros((1, 1), dtype=np.float32)
    fg = (mask_255 > 0).astype(np.uint8) * 255
    dist = cv2.distanceTransform(fg, cv2.DIST_L2, 3)
    skel = skeletonize_binary(fg)
    widths = dist[skel > 0] * 2.0
    if widths.size == 0:
        widths = dist[dist > 0] * 2.0
    if widths.size == 0:
        return 0.0, 0.0, dist
    return float(np.median(widths)), float(np.std(widths)), dist


def estimate_skew_angle(mask_255: np.ndarray) -> float:
    """Estimate dominant text-line skew in degrees within [-15, +15]."""
    if mask_255 is None or cv2.countNonZero(mask_255) < 50:
        return 0.0
    h, w = mask_255.shape[:2]
    # Dilate horizontally to join characters into text-line blobs
    kx = max(15, min(45, w // 30))
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (kx, 3))
    lines = cv2.dilate(mask_255, kernel)
    contours, _ = cv2.findContours(lines, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    angles: List[float] = []
    for cnt in contours:
        if cv2.contourArea(cnt) < 120:
            continue
        rect = cv2.minAreaRect(cnt)
        rw, rh = rect[1]
        angle = rect[2]
        if rw < rh:
            angle += 90.0
        if -15.0 <= angle <= 15.0:
            angles.append(float(angle))
    if not angles:
        return 0.0
    return round(float(np.median(angles)), 2)


def compute_2d_fft_peaks(gray_patch: np.ndarray, top_k: int = 3) -> Dict[str, Any]:
    """Compute dominant normalized spatial frequency peaks via 2D FFT (periodic banding indicator)."""
    if gray_patch is None or gray_patch.size == 0 or min(gray_patch.shape[:2]) < 16:
        return {"dominant_freq": 0.0, "peak_ratio": 0.0, "peaks": []}
    g = gray_patch.astype(np.float32)
    g = g - np.mean(g)
    # Apply Hann window to suppress border spectral leakage
    wy = np.hanning(g.shape[0])[:, None]
    wx = np.hanning(g.shape[1])[None, :]
    windowed = g * (wy * wx)

    f = np.fft.fftshift(np.fft.fft2(windowed))
    mag = np.abs(f)
    cy, cx = mag.shape[0] // 2, mag.shape[1] // 2
    # Mask DC center radius
    r_dc = max(2, min(cy, cx) // 16)
    mag[max(0, cy - r_dc):cy + r_dc + 1, max(0, cx - r_dc):cx + r_dc + 1] = 0.0

    mean_mag = float(np.mean(mag)) + 1e-6
    max_mag = float(np.max(mag))
    peak_ratio = max_mag / mean_mag

    py, px = np.unravel_index(np.argmax(mag), mag.shape)
    dy = (py - cy) / float(max(1, mag.shape[0]))
    dx = (px - cx) / float(max(1, mag.shape[1]))
    dom_freq = math.hypot(dx, dy)

    return {
        "dominant_freq": round(dom_freq, 4),
        "peak_ratio": round(peak_ratio, 2),
        "peak_coord": (int(py - cy), int(px - cx)),
    }


# ════════════════════════════════════════════════════════════════════
# EVIDENCE CONTEXT LOADER (TRACK A + TRACK B + SAFE FALLBACKS)
# ════════════════════════════════════════════════════════════════════

class DocumentContextLoader:
    """Safely decodes PDF (vector + 300 DPI raster) or Image (300 DPI equivalent) into PageContextData."""

    def __init__(self, dpi: int = 300, max_pages: int = 6):
        self.dpi = dpi
        self.max_pages = max_pages

    def load(
        self,
        file_path: str,
        evidence_id: str = "",
        case_id: str = "",
        sha256: str = "",
    ) -> LoadedDocumentContext:
        ctx = LoadedDocumentContext(
            file_path=file_path or "",
            file_name=os.path.basename(file_path) if file_path else "",
            sha256=sha256 or "",
            evidence_id=evidence_id or "",
            case_id=case_id or "",
        )
        if not file_path or not os.path.exists(file_path):
            ctx.error_message = f"Evidence file not found: {file_path}"
            return ctx

        ext = os.path.splitext(file_path)[1].lower()
        if ext == ".pdf":
            return self._load_pdf(ctx)
        return self._load_image(ctx)

    def _load_pdf(self, ctx: LoadedDocumentContext) -> LoadedDocumentContext:
        ctx.is_pdf = True
        if not HAS_FITZ or fitz is None:
            ctx.error_message = "PyMuPDF (fitz) is not installed; PDF examination is unavailable."
            return ctx

        doc = None
        try:
            doc = fitz.open(ctx.file_path)
            if getattr(doc, "needs_pass", False) or getattr(doc, "is_encrypted", False):
                # Check if document cannot be read without password
                try:
                    if doc.needs_pass:
                        ctx.encrypted = True
                        ctx.error_message = (
                            "PDF is password-protected / encrypted. Decrypt evidence or provide authorization before examination."
                        )
                        return ctx
                except Exception:
                    ctx.encrypted = True
                    ctx.error_message = "Encrypted PDF stream cannot be inspected without decryption."
                    return ctx

            ctx.total_pages = len(doc)
            if ctx.total_pages == 0:
                ctx.error_message = "PDF contains 0 pages."
                return ctx

            pages_to_scan = min(ctx.total_pages, self.max_pages)
            scale = self.dpi / 72.0
            mat = fitz.Matrix(scale, scale)

            for p_idx in range(pages_to_scan):
                page = doc[p_idx]
                rect = page.rect
                cropbox = getattr(page, "cropbox", rect)
                mediabox = getattr(page, "mediabox", rect)

                # Track A extraction
                try:
                    rawdict = page.get_text("rawdict") or {}
                except Exception:
                    rawdict = {}
                try:
                    drawings = page.get_drawings() or []
                except Exception:
                    drawings = []
                try:
                    images_info = page.get_images(full=True) or []
                except Exception:
                    images_info = []

                stream_txt = ""
                try:
                    xrefs = page.get_contents() or []
                    chunks = []
                    for xr in xrefs[:4]:
                        raw_bytes = doc.xref_stream(xr)
                        if raw_bytes:
                            chunks.append(raw_bytes.decode("latin1", errors="ignore"))
                    stream_txt = "\n".join(chunks)
                except Exception:
                    stream_txt = ""

                # Check if rawdict has actual character spans
                span_chars = 0
                for blk in rawdict.get("blocks", []):
                    if blk.get("type", 0) == 0:
                        for ln in blk.get("lines", []):
                            for sp in ln.get("spans", []):
                                span_chars += len(sp.get("chars", [])) or len(sp.get("text", ""))

                # Track B 300 DPI render
                bgr = None
                gray = None
                binary = None
                skew = 0.0
                try:
                    pix = page.get_pixmap(matrix=mat, alpha=False)
                    rgb = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, pix.n).copy()
                    if rgb.shape[2] >= 3:
                        bgr = cv2.cvtColor(rgb[:, :, :3], cv2.COLOR_RGB2BGR)
                    else:
                        bgr = cv2.cvtColor(rgb[:, :, 0], cv2.COLOR_GRAY2BGR)
                    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
                    binary = sauvola_threshold(gray)
                    skew = estimate_skew_angle(binary)
                except Exception as e:
                    logger.warning(f"Track B render failed on page {p_idx + 1}: {e}")

                ctx.pages.append(PageContextData(
                    page_num=p_idx + 1,
                    is_pdf=True,
                    width_pt=float(rect.width),
                    height_pt=float(rect.height),
                    cropbox=(float(cropbox.x0), float(cropbox.y0), float(cropbox.x1), float(cropbox.y1)),
                    mediabox=(float(mediabox.x0), float(mediabox.y0), float(mediabox.x1), float(mediabox.y1)),
                    dpi=self.dpi,
                    rawdict=rawdict,
                    drawings=drawings,
                    images_info=images_info,
                    content_stream_text=stream_txt,
                    has_vector_text=(span_chars > 0),
                    has_embedded_images=(len(images_info) > 0),
                    bgr=bgr,
                    gray=gray,
                    binary=binary,
                    skew_angle_deg=skew,
                ))

            ctx.analyzed_pages = len(ctx.pages)
            return ctx

        except Exception as e:
            err_str = str(e)
            if "encrypted" in err_str.lower() or "password" in err_str.lower() or "auth" in err_str.lower():
                ctx.encrypted = True
                ctx.error_message = f"PDF is encrypted or password-protected: {err_str}"
            else:
                ctx.error_message = f"Failed reading PDF stream: {err_str}"
            logger.error(ctx.error_message)
            return ctx
        finally:
            if doc is not None:
                try:
                    doc.close()
                except Exception:
                    pass

    def _load_image(self, ctx: LoadedDocumentContext) -> LoadedDocumentContext:
        ctx.is_pdf = False
        ctx.total_pages = 1
        bgr = None
        try:
            raw = np.fromfile(ctx.file_path, dtype=np.uint8)
            img = cv2.imdecode(raw, cv2.IMREAD_COLOR)
            if img is not None and img.size > 0:
                bgr = img
        except Exception:
            bgr = None

        if bgr is None:
            try:
                pil_img = Image.open(ctx.file_path).convert("RGB")
                rgb = np.array(pil_img, dtype=np.uint8)
                bgr = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
            except Exception as e:
                ctx.error_message = f"Unable to decode raster image: {e}"
                return ctx

        h, w = bgr.shape[:2]
        gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
        binary = sauvola_threshold(gray)
        skew = estimate_skew_angle(binary)

        ctx.pages.append(PageContextData(
            page_num=1,
            is_pdf=False,
            width_pt=float(w) * 72.0 / float(self.dpi),
            height_pt=float(h) * 72.0 / float(self.dpi),
            cropbox=(0.0, 0.0, float(w), float(h)),
            mediabox=(0.0, 0.0, float(w), float(h)),
            dpi=self.dpi,
            has_vector_text=False,
            has_embedded_images=True,
            bgr=bgr,
            gray=gray,
            binary=binary,
            skew_angle_deg=skew,
        ))
        ctx.analyzed_pages = 1
        return ctx


# ════════════════════════════════════════════════════════════════════
# UNIFIED DOCUMENT EXAMINATION ENGINE ORCHESTRATOR
# ════════════════════════════════════════════════════════════════════

class DocumentExaminationEngine:
    """Orchestrates Dual-Track analysis across all 7 Document Examination modules."""

    MODULE_ORDER = [
        ("typography", "Typography"),
        ("writer_analysis", "Writer Analysis"),
        ("signature", "Signature"),
        ("handwriting", "Handwriting"),
        ("text_layout", "Text Layout"),
        ("stamp_seal", "Stamp / Seal"),
        ("printed_text", "Printed Text"),
    ]

    def __init__(self, dpi: int = 300, max_pages: int = 6):
        self.loader = DocumentContextLoader(dpi=dpi, max_pages=max_pages)
        self._analyzers = self._init_analyzers()

    def _init_analyzers(self) -> Dict[str, Any]:
        from core.forensics.examination import (
            TypographyProfilerAnalyzer,
            WriterAnalysisAnalyzer,
            SignatureForensicsAnalyzer,
            HandwritingExaminationAnalyzer,
            TextLayoutForensicsAnalyzer,
            StampSealAnalyzer,
            PrintedTextForensicsAnalyzer,
        )
        return {
            "typography": TypographyProfilerAnalyzer(),
            "writer_analysis": WriterAnalysisAnalyzer(),
            "signature": SignatureForensicsAnalyzer(),
            "handwriting": HandwritingExaminationAnalyzer(),
            "text_layout": TextLayoutForensicsAnalyzer(),
            "stamp_seal": StampSealAnalyzer(),
            "printed_text": PrintedTextForensicsAnalyzer(),
        }

    def load_context(
        self,
        file_path: str,
        evidence_id: str = "",
        case_id: str = "",
        sha256: str = "",
    ) -> LoadedDocumentContext:
        return self.loader.load(file_path, evidence_id=evidence_id, case_id=case_id, sha256=sha256)

    def run_single_module(
        self,
        module_key: str,
        file_path: str,
        evidence_id: str = "",
        case_id: str = "",
        sha256: str = "",
        loaded_ctx: Optional[LoadedDocumentContext] = None,
    ) -> ModuleExaminationResult:
        """Execute a single Document Examination module safely with full error isolation."""
        ctx = loaded_ctx or self.load_context(file_path, evidence_id=evidence_id, case_id=case_id, sha256=sha256)
        analyzer = self._analyzers.get(module_key)
        if analyzer is None:
            return ModuleExaminationResult(
                module_key=module_key,
                module_title=module_key.replace("_", " ").title(),
                status="Inconclusive",
                error=f"Unknown examination module: {module_key}",
                summary=f"Module '{module_key}' is not registered.",
            )

        if ctx.error_message or not ctx.pages:
            return ModuleExaminationResult(
                module_key=module_key,
                module_title=getattr(analyzer, "TITLE", module_key.title()),
                track_used="Unavailable",
                status="Inconclusive",
                confidence=0.0,
                summary=ctx.error_message or "No decodable pages available.",
                error=ctx.error_message or "No decodable pages available.",
            )

        t0 = time.perf_counter()
        try:
            res = analyzer.analyze(ctx)
            res.elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 1)
            return res
        except Exception as e:
            logger.error(f"Analyzer '{module_key}' crashed safely caught: {e}", exc_info=True)
            return ModuleExaminationResult(
                module_key=module_key,
                module_title=getattr(analyzer, "TITLE", module_key.title()),
                track_used=ctx.primary_track,
                status="Inconclusive",
                confidence=0.0,
                summary=f"Analysis encountered an internal error: {e}",
                error=str(e),
                elapsed_ms=round((time.perf_counter() - t0) * 1000.0, 1),
            )

    def run_all_modules(
        self,
        file_path: str,
        evidence_id: str = "",
        case_id: str = "",
        sha256: str = "",
        progress_cb: Optional[Callable[[int, str], None]] = None,
    ) -> FullExaminationReport:
        """Load evidence once and run all 7 modules sequentially, computing overall risk score."""
        if progress_cb:
            progress_cb(5, "Decoding evidence into Dual-Track representation...")

        ctx = self.load_context(file_path, evidence_id=evidence_id, case_id=case_id, sha256=sha256)
        report = FullExaminationReport(
            file_path=file_path,
            file_name=ctx.file_name,
            sha256=sha256,
            evidence_id=evidence_id,
            case_id=case_id,
            is_pdf=ctx.is_pdf,
            page_count=ctx.total_pages,
            track_used=ctx.primary_track,
            error_message=ctx.error_message,
        )

        if ctx.error_message or not ctx.pages:
            report.overall_verdict = "Inconclusive"
            for m_key, m_title in self.MODULE_ORDER:
                report.results[m_key] = ModuleExaminationResult(
                    module_key=m_key,
                    module_title=m_title,
                    track_used="Unavailable",
                    status="Inconclusive",
                    summary=ctx.error_message,
                    error=ctx.error_message,
                )
            return report

        total = len(self.MODULE_ORDER)
        for idx, (m_key, m_title) in enumerate(self.MODULE_ORDER):
            if progress_cb:
                pct = int(12 + ((idx / float(total)) * 84))
                progress_cb(pct, f"Running {m_title} examination...")
            res = self.run_single_module(
                m_key,
                file_path,
                evidence_id=evidence_id,
                case_id=case_id,
                sha256=sha256,
                loaded_ctx=ctx,
            )
            report.results[m_key] = res

        self.recompute_verdict(report)
        if progress_cb:
            progress_cb(100, "Full Document Examination Complete")
        return report

    @staticmethod
    def recompute_verdict(report: FullExaminationReport) -> None:
        """Compute aggregate risk score and verdict from whichever modules have been run."""
        all_anomalies: List[Dict[str, Any]] = []
        high = med = low = 0
        executed = 0

        for res in report.results.values():
            executed += 1
            for an in res.anomalies:
                all_anomalies.append(an)
                sev = an.get("severity", "Medium")
                if sev == "High":
                    high += 1
                elif sev == "Medium":
                    med += 1
                else:
                    low += 1

        report.total_anomalies = len(all_anomalies)
        report.high_severity_count = high
        report.medium_severity_count = med

        if executed == 0:
            report.overall_verdict = "Not Analysed"
            report.risk_score = 0.0
            return

        # Weighted risk gauge (0..100)
        raw_risk = min(100.0, high * 28.0 + med * 12.0 + low * 4.0)
        report.risk_score = round(raw_risk, 1)

        if high >= 1 or raw_risk >= 40.0 or report.total_anomalies >= 4:
            report.overall_verdict = "Tampering Indicators Detected"
        elif report.total_anomalies > 0:
            report.overall_verdict = "Minor Anomalies"
        else:
            report.overall_verdict = "Authentic / Consistent"
