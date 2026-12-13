"""
Antordrishti — SIFT-Based Copy-Move Forgery Detection Engine
Implements a classical 7-stage forensic pipeline using OpenCV SIFT:
  1. Image Input & Validation (immutable memory decoding)
  2. Deterministic Grayscale Preprocessing & Optional Scaled Coordinate Mapping
  3. OpenCV SIFT Feature Extraction (cv2.SIFT_create)
  4. Spatial Self-Exclusion + Lowe's Ratio Descriptor Matching
  5. RANSAC Geometric Verification (Affine / Similarity)
  6. DBSCAN Spatial Clustering of Verified Correspondences
  7. Candidate Region Localization, Convex Hull Overlays & Honest Summary
"""

from __future__ import annotations

import hashlib
import json
import logging
import math
import os
import time
import uuid
from dataclasses import dataclass, field, asdict
from datetime import datetime
from typing import Any, Callable, Dict, List, Optional, Tuple

import cv2
import numpy as np
from PIL import Image
from scipy.spatial.distance import cdist

logger = logging.getLogger("antordrishti.copy_move_sift")

ALGORITHM_NAME = "SIFT-Based Copy-Move Detection"
ALGORITHM_TECHNIQUE = "SIFT"
ALGORITHM_VERSION = "SIFT-CMFD-1.0.0"

SUPPORTED_IMAGE_EXTENSIONS = {
    ".jpg", ".jpeg", ".png", ".bmp", ".tif", ".tiff", ".webp"
}


def check_sift_availability() -> Tuple[bool, str]:
    """Verify whether OpenCV SIFT (cv2.SIFT_create) is operational in the active environment."""
    try:
        sift = cv2.SIFT_create()
        if sift is None:
            return False, f"cv2.SIFT_create() returned None (OpenCV {cv2.__version__})"
        return True, f"OpenCV {cv2.__version__} SIFT ready"
    except Exception as exc:
        return False, f"OpenCV SIFT unavailable ({cv2.__version__}): {exc}"


@dataclass
class SiftCopyMoveConfig:
    """Documented tunable parameters for SIFT-based Copy-Move Forgery Detection."""

    # Stage 2: Preprocessing & compute bound
    max_dimension: int = 1800          # Downscale longer side above this px; coords mapped back 1:1
    min_dimension: int = 32            # Minimum valid width/height in pixels

    # Stage 3: OpenCV SIFT extractor parameters
    n_features: int = 0                # 0 = retain all detected extrema; >0 caps strongest N
    n_octave_layers: int = 3           # Layers per scale-space octave
    contrast_threshold: float = 0.04   # Filters low-contrast extrema (lower => more keypoints)
    edge_threshold: float = 10.0       # Suppresses unstable edge responses (higher => keep more)
    sigma: float = 1.6                 # Base Gaussian smoothing sigma for octave 0
    min_keypoints: int = 12            # Below this, result is inconclusive due to insufficient features

    # Stage 4: Descriptor matching & spatial self-match exclusion
    knn_neighbors: int = 8             # Candidates fetched per descriptor so spatially close peers can be skipped
    lowe_ratio: float = 0.68           # Lowe's ratio d1/d2 across spatially separated matches
    min_spatial_distance_px: float = 24.0  # Minimum Euclidean pixel distance between matched pair (orig coords)

    # Stage 5: RANSAC geometric verification
    ransac_reproj_thresh: float = 4.5  # Max reprojection error (px, orig coords) to count as inlier
    ransac_confidence: float = 0.99
    ransac_max_iters: int = 2000
    min_inliers: int = 6               # Minimum geometrically consistent pairs required per transform
    max_transforms: int = 4            # Support multiple cloned patches via iterative RANSAC peeling

    # Stage 6: DBSCAN spatial clustering
    dbscan_eps_px: float = 52.0        # Spatial neighborhood radius (px) for grouping keypoints
    dbscan_min_samples: int = 4        # Minimum inliers per coherent source/target region
    min_region_span_px: float = 16.0   # Rejects degenerate collinear/single-point clusters

    def config_hash(self) -> str:
        payload = json.dumps(asdict(self), sort_keys=True)
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


@dataclass
class CandidateRegionPair:
    """A spatially clustered source-target correspondence group from verified RANSAC inliers."""

    cluster_id: int
    inlier_count: int
    source_points: List[Tuple[float, float]]
    target_points: List[Tuple[float, float]]
    source_bbox: Tuple[int, int, int, int]  # (x, y, w, h)
    target_bbox: Tuple[int, int, int, int]  # (x, y, w, h)
    source_hull: List[Tuple[int, int]]
    target_hull: List[Tuple[int, int]]
    mean_displacement_px: float
    estimated_rotation_deg: float
    estimated_scale: float
    transform_model: str = "Affine"

    def to_summary_dict(self) -> Dict[str, Any]:
        return {
            "cluster_id": self.cluster_id,
            "inlier_count": self.inlier_count,
            "source_bbox": list(self.source_bbox),
            "target_bbox": list(self.target_bbox),
            "mean_displacement_px": round(self.mean_displacement_px, 2),
            "estimated_rotation_deg": round(self.estimated_rotation_deg, 2),
            "estimated_scale": round(self.estimated_scale, 3),
            "transform_model": self.transform_model,
        }


@dataclass
class SiftCopyMoveResult:
    """Complete immutable output from a single SIFT Copy-Move detection run."""

    analysis_run_id: str = field(default_factory=lambda: f"CM-{uuid.uuid4().hex[:12].upper()}")
    case_id: str = ""
    evidence_id: str = ""
    evidence_sha256: str = ""
    evidence_type: str = "Image"
    file_path: str = ""
    file_name: str = ""
    page_number: int = 0
    extracted_image_id: str = ""

    technique: str = ALGORITHM_TECHNIQUE
    algorithm_version: str = ALGORITHM_VERSION
    config: Dict[str, Any] = field(default_factory=dict)

    image_width: int = 0
    image_height: int = 0
    channels: int = 0
    processed_scale: float = 1.0

    # Counts & measurements
    keypoint_count: int = 0
    initial_match_count: int = 0
    filtered_match_count: int = 0
    verified_inlier_count: int = 0
    candidate_region_count: int = 0

    # Geometric transform details
    transform_summary: str = "Unavailable"
    transform_params: Dict[str, Any] = field(default_factory=dict)
    candidate_regions: List[CandidateRegionPair] = field(default_factory=list)

    # Status & summary
    status: str = "Analysis failed"
    has_indicators: bool = False
    summary_text: str = ""
    observations: List[str] = field(default_factory=list)
    limitations: List[str] = field(default_factory=list)
    error_message: str = ""
    cancelled: bool = False

    processing_time_sec: float = 0.0
    analyzed_at: str = field(default_factory=lambda: datetime.now().isoformat())

    # Generated visual outputs (BGR numpy arrays; None if failed/cancelled)
    original_bgr: Optional[np.ndarray] = None
    keypoints_bgr: Optional[np.ndarray] = None
    matches_bgr: Optional[np.ndarray] = None
    verified_bgr: Optional[np.ndarray] = None
    localization_bgr: Optional[np.ndarray] = None
    candidate_mask: Optional[np.ndarray] = None

    # Request guard (set by UI caller)
    request_id: int = 0
    generation: int = 0


def _decode_image_immutable(file_path: str) -> Tuple[Optional[np.ndarray], str]:
    """Decode an image file into an in-memory BGR uint8 array without touching disk evidence."""
    if not file_path or not os.path.isfile(file_path):
        return None, "Evidence file does not exist on disk."
    try:
        # cv2.imdecode via numpy buffer handles Unicode Windows paths safely
        raw_bytes = np.fromfile(file_path, dtype=np.uint8)
        if raw_bytes.size == 0:
            return None, "Evidence file is empty (0 bytes)."
        img = cv2.imdecode(raw_bytes, cv2.IMREAD_UNCHANGED)
        if img is not None and img.size > 0:
            if img.dtype == np.uint16:
                img = (img / 256.0).clip(0, 255).astype(np.uint8)
            elif img.dtype != np.uint8:
                img = cv2.normalize(img, None, 0, 255, cv2.NORM_MINMAX).astype(np.uint8)
            if img.ndim == 2:
                bgr = cv2.cvtColor(img, cv2.COLOR_GRAY2BGR)
            elif img.shape[2] == 4:
                bgr = cv2.cvtColor(img, cv2.COLOR_BGRA2BGR)
            elif img.shape[2] == 3:
                bgr = img
            else:
                bgr = img[:, :, :3]
            return bgr, ""
    except Exception:
        pass

    # Pillow fallback for multi-page TIFF / exotic RGB modes
    try:
        with Image.open(file_path) as pil_im:
            rgb = pil_im.convert("RGB")
            arr = np.array(rgb, dtype=np.uint8)
            return cv2.cvtColor(arr, cv2.COLOR_RGB2BGR), ""
    except Exception as exc:
        return None, f"Unable to decode image file: {exc}"


def _dbscan_2d(points: np.ndarray, eps: float, min_samples: int) -> np.ndarray:
    """Exact deterministic DBSCAN clustering on 2D coordinates using SciPy pairwise distances.

    Returns an integer label array (-1 indicates noise / unclustered points).
    """
    n = len(points)
    if n == 0:
        return np.empty(0, dtype=np.int32)
    labels = np.full(n, -1, dtype=np.int32)
    dist_mat = cdist(points, points, metric="euclidean")
    cluster_id = 0

    for i in range(n):
        if labels[i] != -1:
            continue
        neighbors = list(np.where(dist_mat[i] <= eps)[0])
        if len(neighbors) < min_samples:
            continue

        labels[i] = cluster_id
        queue = list(neighbors)
        in_queue = set(queue)
        idx = 0
        while idx < len(queue):
            q_pt = queue[idx]
            idx += 1
            if labels[q_pt] == -1:
                labels[q_pt] = cluster_id
            elif labels[q_pt] != cluster_id:
                continue
            q_neighbors = np.where(dist_mat[q_pt] <= eps)[0]
            if len(q_neighbors) >= min_samples:
                for nb in q_neighbors:
                    nb_i = int(nb)
                    if nb_i not in in_queue and labels[nb_i] == -1:
                        in_queue.add(nb_i)
                        queue.append(nb_i)
        cluster_id += 1

    return labels


def _decompose_affine_matrix(mat: np.ndarray) -> Tuple[float, float, float, float]:
    """Extract (scale, rotation_deg, tx, ty, condition_number_proxy) from a 2x3 affine matrix."""
    a = mat[:, :2]
    det = float(np.linalg.det(a))
    scale = math.sqrt(max(1e-9, abs(det)))
    rot_rad = math.atan2(float(a[1, 0]), float(a[0, 0]))
    rot_deg = math.degrees(rot_rad)
    try:
        cond = float(np.linalg.cond(a))
    except Exception:
        cond = 999.0
    return scale, rot_deg, float(mat[0, 2]), float(mat[1, 2]), cond


def _is_valid_transform(mat: Optional[np.ndarray]) -> Tuple[bool, float, float, float]:
    """Validate that an affine transform matrix is non-degenerate and physically plausible."""
    if mat is None or mat.shape != (2, 3) or not np.all(np.isfinite(mat)):
        return False, 1.0, 0.0, 999.0
    scale, rot_deg, _tx, _ty, cond = _decompose_affine_matrix(mat)
    if scale < 0.25 or scale > 4.0:
        return False, scale, rot_deg, cond
    if cond > 6.5:
        return False, scale, rot_deg, cond
    return True, scale, rot_deg, cond


def _bbox_iou(b1: Tuple[int, int, int, int], b2: Tuple[int, int, int, int]) -> float:
    x1, y1, w1, h1 = b1
    x2, y2, w2, h2 = b2
    ix0, iy0 = max(x1, x2), max(y1, y2)
    ix1, iy1 = min(x1 + w1, x2 + w2), min(y1 + h1, y2 + h2)
    inter = max(0, ix1 - ix0) * max(0, iy1 - iy0)
    if inter <= 0:
        return 0.0
    union = max(1, w1 * h1 + w2 * h2 - inter)
    return inter / float(union)


def _hull_and_bbox(pts: np.ndarray, img_w: int, img_h: int) -> Tuple[Tuple[int, int, int, int], List[Tuple[int, int]], float]:
    """Compute convex hull, clamped integer bbox, and max span from 2D points."""
    xs = np.clip(pts[:, 0], 0, max(0, img_w - 1))
    ys = np.clip(pts[:, 1], 0, max(0, img_h - 1))
    span = max(float(xs.max() - xs.min()), float(ys.max() - ys.min()))
    x0, y0 = int(math.floor(float(xs.min()))), int(math.floor(float(ys.min())))
    x1, y1 = int(math.ceil(float(xs.max()))), int(math.ceil(float(ys.max())))
    bbox = (x0, y0, max(1, x1 - x0), max(1, y1 - y0))

    int_pts = np.stack([xs, ys], axis=1).astype(np.int32).reshape(-1, 1, 2)
    hull = cv2.convexHull(int_pts).reshape(-1, 2)
    hull_list = [(int(px), int(py)) for px, py in hull]
    return bbox, hull_list, span


def run_sift_copy_move_detection(
    *,
    file_path: str = "",
    bgr_image: Optional[np.ndarray] = None,
    config: Optional[SiftCopyMoveConfig] = None,
    case_id: str = "",
    evidence_id: str = "",
    evidence_sha256: str = "",
    evidence_type: str = "Image",
    page_number: int = 0,
    extracted_image_id: str = "",
    progress_cb: Optional[Callable[[str, Optional[int]], None]] = None,
    cancel_check: Optional[Callable[[], bool]] = None,
) -> SiftCopyMoveResult:
    """Execute the complete 7-stage SIFT Copy-Move Forgery Detection pipeline."""
    t_start = time.perf_counter()
    cfg = config or SiftCopyMoveConfig()

    res = SiftCopyMoveResult(
        case_id=case_id,
        evidence_id=evidence_id,
        evidence_sha256=evidence_sha256,
        evidence_type=evidence_type,
        file_path=file_path,
        file_name=os.path.basename(file_path) if file_path else (extracted_image_id or "Buffer"),
        page_number=page_number,
        extracted_image_id=extracted_image_id,
        config=asdict(cfg),
    )

    def _emit(msg: str, pct: Optional[int] = None) -> None:
        if progress_cb is not None:
            try:
                progress_cb(msg, pct)
            except Exception:
                pass

    def _is_cancelled() -> bool:
        return bool(cancel_check is not None and cancel_check())

    # ── Stage 1: Image Input and Validation ──
    _emit("Stage 1/7: Validating image input...", 8)
    sift_ok, sift_msg = check_sift_availability()
    if not sift_ok:
        res.error_message = sift_msg
        res.summary_text = f"Analysis failed: {sift_msg}"
        res.processing_time_sec = time.perf_counter() - t_start
        return res

    if bgr_image is not None and bgr_image.size > 0:
        orig_bgr = bgr_image.copy()
        if orig_bgr.ndim == 2:
            orig_bgr = cv2.cvtColor(orig_bgr, cv2.COLOR_GRAY2BGR)
        elif orig_bgr.shape[2] == 4:
            orig_bgr = cv2.cvtColor(orig_bgr, cv2.COLOR_BGRA2BGR)
    else:
        orig_bgr, decode_err = _decode_image_immutable(file_path)
        if orig_bgr is None:
            res.error_message = decode_err
            res.summary_text = f"Analysis failed: {decode_err}"
            res.processing_time_sec = time.perf_counter() - t_start
            return res

    orig_h, orig_w = orig_bgr.shape[:2]
    res.image_width = orig_w
    res.image_height = orig_h
    res.channels = orig_bgr.shape[2] if orig_bgr.ndim == 3 else 1
    res.original_bgr = orig_bgr

    if orig_w < cfg.min_dimension or orig_h < cfg.min_dimension:
        res.status = "Inconclusive due to insufficient features"
        res.summary_text = (
            f"Image dimensions ({orig_w}×{orig_h} px) are below the minimum {cfg.min_dimension}×{cfg.min_dimension} px "
            "required for meaningful SIFT scale-space extraction."
        )
        res.limitations.append("Very small dimensions prevent multi-octave keypoint extraction.")
        res.processing_time_sec = time.perf_counter() - t_start
        return res

    if _is_cancelled():
        res.cancelled = True
        res.status = "Analysis cancelled"
        res.processing_time_sec = time.perf_counter() - t_start
        return res

    # ── Stage 2: Image Preprocessing ──
    _emit("Stage 2/7: Grayscale conversion & scale mapping...", 18)
    gray_full = cv2.cvtColor(orig_bgr, cv2.COLOR_BGR2GRAY)
    long_side = max(orig_w, orig_h)
    if cfg.max_dimension > 0 and long_side > cfg.max_dimension:
        scale = cfg.max_dimension / float(long_side)
        proc_w = max(cfg.min_dimension, int(round(orig_w * scale)))
        proc_h = max(cfg.min_dimension, int(round(orig_h * scale)))
        gray_proc = cv2.resize(gray_full, (proc_w, proc_h), interpolation=cv2.INTER_AREA)
    else:
        scale = 1.0
        gray_proc = gray_full
    res.processed_scale = scale
    inv_scale = 1.0 / scale

    if _is_cancelled():
        res.cancelled = True
        res.status = "Analysis cancelled"
        res.processing_time_sec = time.perf_counter() - t_start
        return res

    # ── Stage 3: SIFT Feature Extraction ──
    _emit("Stage 3/7: Extracting SIFT keypoints and descriptors...", 34)
    sift = cv2.SIFT_create(
        nfeatures=max(0, int(cfg.n_features)),
        nOctaveLayers=max(1, int(cfg.n_octave_layers)),
        contrastThreshold=float(cfg.contrast_threshold),
        edgeThreshold=float(cfg.edge_threshold),
        sigma=float(cfg.sigma),
    )
    keypoints, descriptors = sift.detectAndCompute(gray_proc, None)
    kp_count = len(keypoints) if keypoints is not None else 0
    res.keypoint_count = kp_count

    # Precompute original-coordinate keypoints for rendering and localization
    orig_kps: List[cv2.KeyPoint] = []
    kp_coords = np.zeros((kp_count, 2), dtype=np.float32)
    if kp_count > 0:
        for idx, kp in enumerate(keypoints):
            ox = float(kp.pt[0]) * inv_scale
            oy = float(kp.pt[1]) * inv_scale
            kp_coords[idx, 0] = ox
            kp_coords[idx, 1] = oy
            orig_kps.append(
                cv2.KeyPoint(
                    x=ox,
                    y=oy,
                    size=float(kp.size) * inv_scale,
                    angle=float(kp.angle),
                    response=float(kp.response),
                    octave=int(kp.octave),
                    class_id=int(kp.class_id),
                )
            )

    res.keypoints_bgr = cv2.drawKeypoints(
        orig_bgr.copy(),
        orig_kps,
        None,
        color=(34, 157, 145),
        flags=cv2.DRAW_MATCHES_FLAGS_DRAW_RICH_KEYPOINTS,
    )

    if descriptors is None or kp_count < cfg.min_keypoints:
        res.status = "Inconclusive due to insufficient features"
        res.summary_text = (
            f"Extracted only {kp_count} SIFT keypoints (minimum {cfg.min_keypoints} required). "
            "The image lacks sufficient local gradient texture for reliable copy-move correspondence."
        )
        res.observations.append(f"Extracted {kp_count} SIFT keypoints across {orig_w}×{orig_h} px.")
        res.limitations.append("Insufficient SIFT keypoints (flat regions, low resolution, or heavy blur/compression).")
        res.matches_bgr = orig_bgr.copy()
        res.verified_bgr = orig_bgr.copy()
        res.localization_bgr = orig_bgr.copy()
        res.processing_time_sec = time.perf_counter() - t_start
        return res

    if _is_cancelled():
        res.cancelled = True
        res.status = "Analysis cancelled"
        res.processing_time_sec = time.perf_counter() - t_start
        return res

    # ── Stage 4: Descriptor Matching (Spatial Self-Exclusion + Lowe Ratio) ──
    _emit("Stage 4/7: Matching SIFT descriptors & filtering false self-matches...", 52)
    desc_f32 = descriptors.astype(np.float32, copy=False)
    k_query = min(kp_count, max(3, int(cfg.knn_neighbors)))

    if kp_count >= 500:
        index_params = dict(algorithm=1, trees=5)  # FLANN KDTree
        search_params = dict(checks=64)
        matcher = cv2.FlannBasedMatcher(index_params, search_params)
    else:
        matcher = cv2.BFMatcher(cv2.NORM_L2, crossCheck=False)

    knn_matches = matcher.knnMatch(desc_f32, desc_f32, k=k_query)

    initial_pairs: List[Tuple[int, int, float]] = []
    filtered_pairs: List[Tuple[int, int, float]] = []
    seen_undirected = set()
    min_dist = float(cfg.min_spatial_distance_px)
    ratio_thresh = float(cfg.lowe_ratio)

    for q_idx, m_list in enumerate(knn_matches):
        if _is_cancelled():
            res.cancelled = True
            res.status = "Analysis cancelled"
            res.processing_time_sec = time.perf_counter() - t_start
            return res

        qx, qy = float(kp_coords[q_idx, 0]), float(kp_coords[q_idx, 1])
        distant_candidates: List[Tuple[int, float]] = []

        for m in m_list:
            t_idx = m.trainIdx
            if t_idx == q_idx or t_idx < 0 or t_idx >= kp_count:
                continue
            dx = float(kp_coords[t_idx, 0]) - qx
            dy = float(kp_coords[t_idx, 1]) - qy
            spatial_d = math.hypot(dx, dy)
            if spatial_d >= min_dist:
                distant_candidates.append((t_idx, float(m.distance)))

        if not distant_candidates:
            continue

        distant_candidates.sort(key=lambda item: item[1])
        best_idx, d1 = distant_candidates[0]
        pair_key = (min(q_idx, best_idx), max(q_idx, best_idx))
        if pair_key in seen_undirected:
            continue
        seen_undirected.add(pair_key)
        initial_pairs.append((q_idx, best_idx, d1))

        if len(distant_candidates) >= 2:
            d2 = distant_candidates[1][1]
            if d2 > 1e-9 and (d1 / d2) < ratio_thresh:
                filtered_pairs.append((q_idx, best_idx, d1))

    res.initial_match_count = len(initial_pairs)
    res.filtered_match_count = len(filtered_pairs)

    # Render initial/filtered matches visualization
    matches_canvas = orig_bgr.copy()
    line_thickness = max(1, int(round(max(orig_w, orig_h) / 900.0)))
    for q_i, t_i, _d in filtered_pairs[:800]:
        p1 = (int(round(kp_coords[q_i, 0])), int(round(kp_coords[q_i, 1])))
        p2 = (int(round(kp_coords[t_i, 0])), int(round(kp_coords[t_i, 1])))
        cv2.line(matches_canvas, p1, p2, (45, 145, 210), line_thickness, cv2.LINE_AA)
        cv2.circle(matches_canvas, p1, max(2, line_thickness + 1), (15, 118, 110), -1, cv2.LINE_AA)
        cv2.circle(matches_canvas, p2, max(2, line_thickness + 1), (26, 115, 181), -1, cv2.LINE_AA)
    res.matches_bgr = matches_canvas

    if len(filtered_pairs) < cfg.min_inliers:
        res.status = "No sufficiently consistent copy-move matches identified"
        res.summary_text = (
            f"Extracted {kp_count} keypoints and retained {len(filtered_pairs)} candidate matches after spatial & Lowe ratio "
            f"filtering (minimum {cfg.min_inliers} required for geometric verification)."
        )
        res.observations.append(
            f"{kp_count} keypoints extracted; {len(initial_pairs)} spatially separated candidates; "
            f"{len(filtered_pairs)} passed Lowe ratio ({ratio_thresh:.2f})."
        )
        res.limitations.append("Absence of SIFT matches does not independently prove an image is authentic.")
        res.verified_bgr = orig_bgr.copy()
        res.localization_bgr = orig_bgr.copy()
        res.processing_time_sec = time.perf_counter() - t_start
        return res

    if _is_cancelled():
        res.cancelled = True
        res.status = "Analysis cancelled"
        res.processing_time_sec = time.perf_counter() - t_start
        return res

    # ── Stage 5 & 6: Geometric Verification (RANSAC) + DBSCAN Spatial Clustering ──
    _emit("Stage 5/7: Running RANSAC geometric verification & DBSCAN clustering...", 72)

    # First cluster filtered match endpoints in 4D or bidirectional 2D source+target space
    # to separate distinct copied regions cleanly before/during RANSAC, and also run iterative RANSAC.
    pts_src_all = np.array([[kp_coords[q, 0], kp_coords[q, 1]] for q, _t, _d in filtered_pairs], dtype=np.float32)
    pts_dst_all = np.array([[kp_coords[t, 0], kp_coords[t, 1]] for _q, t, _d in filtered_pairs], dtype=np.float32)

    # Iterative multi-model RANSAC peeling on filtered correspondences
    remaining_indices = list(range(len(filtered_pairs)))
    verified_pairs: List[Tuple[int, int, Tuple[float, float, float]]] = []  # (q_idx, t_idx, (scale, rot_deg, tx_ty_mag))
    verified_models: List[Dict[str, Any]] = []
    candidate_regions: List[CandidateRegionPair] = []

    for _round in range(max(1, int(cfg.max_transforms))):
        if _is_cancelled():
            res.cancelled = True
            res.status = "Analysis cancelled"
            res.processing_time_sec = time.perf_counter() - t_start
            return res

        if len(remaining_indices) < cfg.min_inliers:
            break

        src_sub = pts_src_all[remaining_indices]
        dst_sub = pts_dst_all[remaining_indices]

        # Try similarity first (estimateAffinePartial2D, 4 DoF) then full affine if helpful
        best_mat = None
        best_mask = None
        best_inliers = 0
        best_model_name = "Similarity"

        for model_name, estimator in (
            ("Similarity", cv2.estimateAffinePartial2D),
            ("Affine", cv2.estimateAffine2D),
        ):
            try:
                mat, mask = estimator(
                    src_sub,
                    dst_sub,
                    method=cv2.RANSAC,
                    ransacReprojThreshold=float(cfg.ransac_reproj_thresh),
                    maxIters=int(cfg.ransac_max_iters),
                    confidence=float(cfg.ransac_confidence),
                )
            except Exception:
                mat, mask = None, None

            if mat is None or mask is None:
                continue
            valid, _sc, _rd, _cond = _is_valid_transform(mat)
            if not valid:
                continue
            inlier_cnt = int(mask.ravel().sum())
            # Prefer Similarity unless Affine captures substantially more valid inliers
            bonus = 2 if model_name == "Similarity" else 0
            if inlier_cnt >= cfg.min_inliers and (inlier_cnt + bonus) > best_inliers:
                best_mat = mat
                best_mask = mask.ravel().astype(bool)
                best_inliers = inlier_cnt + bonus
                best_model_name = model_name

        if best_mat is None or best_mask is None:
            break

        scale_est, rot_deg, tx, ty, _cond = _decompose_affine_matrix(best_mat)
        inlier_global_indices = [remaining_indices[i] for i, flag in enumerate(best_mask) if flag]

        # Stage 6: Apply DBSCAN clustering on the verified inliers' source coordinates
        inlier_src_pts = pts_src_all[inlier_global_indices]
        inlier_dst_pts = pts_dst_all[inlier_global_indices]
        src_labels = _dbscan_2d(
            inlier_src_pts,
            eps=float(cfg.dbscan_eps_px),
            min_samples=max(3, int(cfg.dbscan_min_samples)),
        )

        round_accepted = False
        unique_clusters = sorted(set(int(lbl) for lbl in src_labels if lbl >= 0))

        for cl_lbl in unique_clusters:
            cl_mask = src_labels == cl_lbl
            cl_src = inlier_src_pts[cl_mask]
            cl_dst = inlier_dst_pts[cl_mask]
            if len(cl_src) < cfg.min_inliers:
                continue

            # Ensure target coordinates are also spatially coherent (not scattered noise)
            dst_labels = _dbscan_2d(
                cl_dst,
                eps=float(cfg.dbscan_eps_px) * max(1.0, scale_est),
                min_samples=max(3, int(cfg.dbscan_min_samples)),
            )
            valid_dst_lbls = [int(dl) for dl in dst_labels if dl >= 0]
            if not valid_dst_lbls:
                continue
            dom_dst_lbl = max(set(valid_dst_lbls), key=valid_dst_lbls.count)
            dst_coherent_mask = dst_labels == dom_dst_lbl
            if int(dst_coherent_mask.sum()) < cfg.min_inliers:
                continue

            cl_src = cl_src[dst_coherent_mask]
            cl_dst = cl_dst[dst_coherent_mask]

            src_bbox, src_hull, src_span = _hull_and_bbox(cl_src, orig_w, orig_h)
            dst_bbox, dst_hull, dst_span = _hull_and_bbox(cl_dst, orig_w, orig_h)
            if src_span < cfg.min_region_span_px or dst_span < cfg.min_region_span_px:
                continue

            # Ensure source and target regions are genuinely separated and not heavily overlapping
            src_cent = cl_src.mean(axis=0)
            dst_cent = cl_dst.mean(axis=0)
            cent_dist = float(math.hypot(float(dst_cent[0] - src_cent[0]), float(dst_cent[1] - src_cent[1])))
            if cent_dist < min_dist or _bbox_iou(src_bbox, dst_bbox) > 0.45:
                continue

            round_accepted = True
            cluster_id = len(candidate_regions) + 1
            candidate_regions.append(
                CandidateRegionPair(
                    cluster_id=cluster_id,
                    inlier_count=int(len(cl_src)),
                    source_points=[(float(x), float(y)) for x, y in cl_src],
                    target_points=[(float(x), float(y)) for x, y in cl_dst],
                    source_bbox=src_bbox,
                    target_bbox=dst_bbox,
                    source_hull=src_hull,
                    target_hull=dst_hull,
                    mean_displacement_px=cent_dist,
                    estimated_rotation_deg=rot_deg,
                    estimated_scale=scale_est,
                    transform_model=best_model_name,
                )
            )

            coherent_indices = np.where(cl_mask)[0][dst_coherent_mask]
            for ci in coherent_indices:
                gi = inlier_global_indices[int(ci)]
                q_i, t_i, _d = filtered_pairs[gi]
                verified_pairs.append((q_i, t_i, (scale_est, rot_deg, cent_dist)))

        if round_accepted:
            verified_models.append({
                "model": best_model_name,
                "scale": round(scale_est, 3),
                "rotation_deg": round(rot_deg, 2),
                "tx": round(tx, 1),
                "ty": round(ty, 1),
                "matrix": [[round(float(v), 5) for v in row] for row in best_mat],
            })

        inlier_set = set(inlier_global_indices)
        remaining_indices = [idx_r for idx_r in remaining_indices if idx_r not in inlier_set]
        if not round_accepted:
            break

    res.verified_inlier_count = len(verified_pairs)
    res.candidate_region_count = len(candidate_regions)
    res.candidate_regions = candidate_regions

    # ── Stage 7: Localization Mask & Visual Overlays ──
    _emit("Stage 7/7: Rendering verified correspondence & candidate localization...", 90)
    verified_canvas = orig_bgr.copy()
    loc_canvas = orig_bgr.copy()
    cand_mask = np.zeros((orig_h, orig_w), dtype=np.uint8)

    if candidate_regions:
        overlay = loc_canvas.copy()
        for reg in candidate_regions:
            src_poly = np.array(reg.source_hull, dtype=np.int32).reshape(-1, 1, 2)
            dst_poly = np.array(reg.target_hull, dtype=np.int32).reshape(-1, 1, 2)
            if len(src_poly) >= 3:
                cv2.fillPoly(overlay, [src_poly], (145, 157, 34))   # Teal source region (BGR)
                cv2.fillPoly(cand_mask, [src_poly], 255)
                cv2.polylines(loc_canvas, [src_poly], True, (110, 118, 15), max(2, line_thickness), cv2.LINE_AA)
            if len(dst_poly) >= 3:
                cv2.fillPoly(overlay, [dst_poly], (79, 83, 217))    # Crimson target region (BGR)
                cv2.fillPoly(cand_mask, [dst_poly], 255)
                cv2.polylines(loc_canvas, [dst_poly], True, (50, 54, 190), max(2, line_thickness), cv2.LINE_AA)

            # Label source and target candidate centroids
            sx, sy, sw, sh = reg.source_bbox
            tx_b, ty_b, tw_b, th_b = reg.target_bbox
            cv2.putText(loc_canvas, f"SRC-{reg.cluster_id}", (sx, max(16, sy - 6)),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.52, (110, 118, 15), 2, cv2.LINE_AA)
            cv2.putText(loc_canvas, f"TGT-{reg.cluster_id}", (tx_b, max(16, ty_b - 6)),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.52, (50, 54, 190), 2, cv2.LINE_AA)

        cv2.addWeighted(overlay, 0.28, loc_canvas, 0.72, 0.0, dst=loc_canvas)

        for q_i, t_i, _tr in verified_pairs:
            p1 = (int(round(kp_coords[q_i, 0])), int(round(kp_coords[q_i, 1])))
            p2 = (int(round(kp_coords[t_i, 0])), int(round(kp_coords[t_i, 1])))
            cv2.line(verified_canvas, p1, p2, (145, 157, 34), max(1, line_thickness), cv2.LINE_AA)
            cv2.circle(verified_canvas, p1, max(3, line_thickness + 2), (110, 118, 15), -1, cv2.LINE_AA)
            cv2.circle(verified_canvas, p2, max(3, line_thickness + 2), (79, 83, 217), -1, cv2.LINE_AA)

            cv2.line(loc_canvas, p1, p2, (40, 140, 128), max(1, line_thickness), cv2.LINE_AA)

        first = candidate_regions[0]
        res.has_indicators = True
        res.status = "Potential copy-move indicators identified"
        res.transform_summary = (
            f"{first.transform_model} (scale={first.estimated_scale:.2f}×, "
            f"rot={first.estimated_rotation_deg:+.1f}°, shift≈{first.mean_displacement_px:.0f}px)"
        )
        res.transform_params = {"models": verified_models, "clusters": [c.to_summary_dict() for c in candidate_regions]}
        res.summary_text = (
            f"Potential copy-move indicators were identified through SIFT feature correspondence, "
            f"RANSAC geometric verification, and DBSCAN clustering: {len(candidate_regions)} candidate region "
            f"pair(s) supported by {len(verified_pairs)} geometrically consistent inlier matches."
        )
        res.observations = [
            f"Extracted {kp_count} SIFT keypoints across {orig_w}×{orig_h} px ({res.channels} channel(s)).",
            f"Filtered {res.initial_match_count} spatially separated candidate matches down to {res.filtered_match_count} via Lowe ratio ({ratio_thresh:.2f}).",
            f"Verified {len(verified_pairs)} geometrically consistent inliers grouped into {len(candidate_regions)} candidate pair(s).",
            f"Primary estimated transformation: {res.transform_summary}.",
        ]
    else:
        res.has_indicators = False
        res.status = "No sufficiently consistent copy-move matches identified"
        res.transform_summary = "Unavailable (no coherent transform verified)"
        res.summary_text = (
            f"Extracted {kp_count} keypoints and evaluated {res.filtered_match_count} ratio-filtered matches, "
            "but no spatially coherent group satisfied RANSAC geometric verification and DBSCAN clustering thresholds."
        )
        res.observations = [
            f"Extracted {kp_count} SIFT keypoints ({orig_w}×{orig_h} px).",
            f"Candidate matches after Lowe ratio filter: {res.filtered_match_count}.",
            "Geometrically consistent inlier clusters: 0.",
        ]

    res.limitations = [
        "SIFT relies on local texture/gradients and may miss duplicated smooth or flat-colored patches.",
        "Naturally repeated identical patterns (tiles, text glyphs, logos) can also exhibit genuine SIFT correspondence without malicious tampering.",
        "Candidate region hulls represent approximate feature-bounded localization rather than pixel-exact segmentation.",
    ]

    res.verified_bgr = verified_canvas
    res.localization_bgr = loc_canvas
    res.candidate_mask = cand_mask
    res.processing_time_sec = time.perf_counter() - t_start
    _emit("SIFT analysis complete.", 100)
    return res
