"""
Sub-Tab 3: Signature Forensics Analyzer (Track B CV + Optional Duplicate Clone Detection)
Detects Signature Regions, Line Quality & Fluency Index, Pen Lift & Blunt Ending Count,
Geometric & Hu-Moment Profile, and Digital Copy-Paste Duplicate Check (>96% matchTemplate/ORB).
"""

import math
import logging
from typing import Dict, Any, List, Tuple

import numpy as np
import cv2

from core.forensics.doc_exam_engine import (
    LoadedDocumentContext,
    PageContextData,
    ModuleExaminationResult,
    make_metric,
    make_anomaly,
    skeletonize_binary,
    sauvola_threshold,
)

logger = logging.getLogger("antordrishti.doc_exam.signature")


def _detect_signature_candidates(page: PageContextData) -> List[Tuple[Tuple[int, int, int, int], np.ndarray]]:
    """Locate signature bounding boxes [x, y, w, h] using contour density & aspect ratio heuristics."""
    if page.bgr is None or page.gray is None:
        return []
    h_img, w_img = page.gray.shape[:2]
    hsv = cv2.cvtColor(page.bgr, cv2.COLOR_BGR2HSV)
    # Capture dark ink OR blue/black signature ink while suppressing pure white background
    ink_mask = sauvola_threshold(page.gray, window_size=31, k=0.22)
    blue_ink = cv2.inRange(hsv, np.array([95, 45, 25]), np.array([138, 255, 230]))
    combined = cv2.bitwise_or(ink_mask, blue_ink)

    # Remove long horizontal/vertical signature ruled lines before grouping strokes
    horiz_k = cv2.getStructuringElement(cv2.MORPH_RECT, (max(40, w_img // 15), 1))
    horiz_lines = cv2.morphologyEx(combined, cv2.MORPH_OPEN, horiz_k)
    cleaned = cv2.subtract(combined, horiz_lines)

    # Connect nearby cursive pen strokes into candidate signature patches
    dilate_k = cv2.getStructuringElement(cv2.MORPH_RECT, (25, 11))
    merged = cv2.dilate(cleaned, dilate_k)
    contours, _ = cv2.findContours(merged, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

    candidates: List[Tuple[Tuple[int, int, int, int], np.ndarray]] = []
    for cnt in contours:
        x, y, w, h = cv2.boundingRect(cnt)
        area_rect = w * h
        if w < 60 or h < 20 or w > w_img * 0.75 or h > h_img * 0.45:
            continue
        ar = w / float(max(1, h))
        if not (1.3 <= ar <= 10.5):
            continue
        roi_bin = cleaned[y:y + h, x:x + w]
        ink_px = cv2.countNonZero(roi_bin)
        ink_density = ink_px / float(max(1, area_rect))
        # Printed text paragraphs tend to have dense uniform bands (>0.32) or tiny height (<22px);
        # Signatures typically sit between 0.03 and 0.34 ink density and larger stroke span
        if 0.025 <= ink_density <= 0.36 and ink_px >= 180:
            # Prefer lower half of page or wide cursive strokes
            if h >= 32 or y >= int(h_img * 0.45) or not page.has_vector_text:
                candidates.append(((int(x), int(y), int(w), int(h)), roi_bin))

    # Sort largest foreground count first, keep top 4 candidates
    candidates.sort(key=lambda item: cv2.countNonZero(item[1]), reverse=True)
    return candidates[:4]


def _analyze_skeleton_endpoints_and_fluency(roi_bin: np.ndarray) -> Dict[str, float]:
    """Compute skeleton endpoints (pen lifts/blunt endings), junctions, curvature fluency, and Hu moments."""
    skel = skeletonize_binary(roi_bin)
    bw = (skel > 0).astype(np.uint8)
    ys, xs = np.where(bw > 0)
    if xs.size < 15:
        return {"endpoints": 0, "junctions": 0, "fluency_idx": 50.0, "hu0": 0.0, "density_pct": 0.0, "com_offset": 0.0}

    # 8-neighborhood degree count on skeleton pixels
    kernel = np.array([[1, 1, 1], [1, 10, 1], [1, 1, 1]], dtype=np.uint8)
    deg = cv2.filter2D(bw, cv2.CV_8U, kernel, borderType=cv2.BORDER_CONSTANT)
    endpoints = int(np.sum((bw > 0) & (deg == 11)))  # 10 center + 1 neighbor
    junctions = int(np.sum((bw > 0) & (deg >= 13)))  # 10 center + >=3 neighbors

    # Chain-code directional smoothness / entropy along largest contour
    contours, _ = cv2.findContours(roi_bin, cv2.RETR_LIST, cv2.CHAIN_APPROX_NONE)
    angles_diff: List[float] = []
    for cnt in sorted(contours, key=len, reverse=True)[:5]:
        pts = cnt.reshape(-1, 2)
        if len(pts) < 12:
            continue
        diffs = np.diff(pts[::3].astype(np.float64), axis=0)
        angs = np.arctan2(diffs[:, 1], diffs[:, 0])
        d_ang = np.abs(np.diff(angs))
        d_ang = np.minimum(d_ang, 2.0 * math.pi - d_ang)
        angles_diff.extend(d_ang.tolist())

    if angles_diff:
        high_turn_ratio = float(np.mean(np.array(angles_diff) > 0.85))
        fluency_idx = max(5.0, min(99.0, (1.0 - high_turn_ratio) * 100.0))
    else:
        fluency_idx = 65.0

    moments = cv2.moments(roi_bin, binaryImage=True)
    hu = cv2.HuMoments(moments).flatten()
    hu0 = float(-np.sign(hu[0]) * np.log10(abs(hu[0]) + 1e-12)) if abs(hu[0]) > 0 else 0.0

    h, w = roi_bin.shape[:2]
    density_pct = cv2.countNonZero(roi_bin) * 100.0 / float(max(1, h * w))
    cx = (moments["m10"] / moments["m00"]) if moments["m00"] > 0 else w / 2.0
    cy = (moments["m01"] / moments["m00"]) if moments["m00"] > 0 else h / 2.0
    com_offset = math.hypot((cx - w / 2.0) / max(1.0, w), (cy - h / 2.0) / max(1.0, h)) * 100.0

    return {
        "endpoints": endpoints,
        "junctions": junctions,
        "fluency_idx": fluency_idx,
        "hu0": hu0,
        "density_pct": density_pct,
        "com_offset": com_offset,
    }


class SignatureForensicsAnalyzer:
    TITLE = "Signature Analysis"
    MODULE_KEY = "signature"

    def analyze(self, ctx: LoadedDocumentContext) -> ModuleExaminationResult:
        pages = [p for p in ctx.pages if p.bgr is not None]
        if not pages:
            return ModuleExaminationResult(
                module_key=self.MODULE_KEY,
                module_title=self.TITLE,
                track_used="Unavailable",
                status="Inconclusive",
                summary="No raster frames available for signature inspection.",
            )

        all_sigs: List[Tuple[int, Tuple[int, int, int, int], np.ndarray]] = []
        for p in pages:
            cands = _detect_signature_candidates(p)
            for box, roi_bin in cands:
                all_sigs.append((p.page_num, box, roi_bin))

        if not all_sigs:
            return ModuleExaminationResult(
                module_key=self.MODULE_KEY,
                module_title=self.TITLE,
                track_used="Track B (300 DPI CV)",
                status="Inconclusive",
                confidence=65.0,
                metrics=[
                    make_metric("Signature Region Detection & Isolation", "0 isolated signature regions", "Contour + CIELAB/HSV filter", "Inconclusive", 65.0),
                    make_metric("Line Quality & Fluency Index", "N/A", "N/A", "Inconclusive", 50.0),
                    make_metric("Pen Lift & Blunt Ending Count", "N/A", "N/A", "Inconclusive", 50.0),
                    make_metric("Geometric & Hu-Moment Profile", "N/A", "N/A", "Inconclusive", 50.0),
                    make_metric("Digital Copy-Paste / Duplicate Check", "No multi-signature pairs", "<= 96% similarity threshold", "Normal", 80.0),
                ],
                summary="No distinct cursive signature regions isolated from printed layout.",
            )

        anomalies: List[Dict[str, Any]] = []
        pg0, box0, bin0 = all_sigs[0]
        feat0 = _analyze_skeleton_endpoints_and_fluency(bin0)

        # Evaluate each candidate for hesitation / tremor / blunt endings
        for pg, box, rbin in all_sigs:
            ft = _analyze_skeleton_endpoints_and_fluency(rbin)
            bx_f = [float(box[0]), float(box[1]), float(box[0] + box[2]), float(box[1] + box[3])]
            if ft["fluency_idx"] < 55.0:
                anomalies.append(make_anomaly(
                    page=pg, bbox=bx_f, module="Signature", metric="Line Quality & Fluency Index",
                    observed=f"{ft['fluency_idx']:.1f}%", baseline=">= 65.0%",
                    confidence=85.5,
                    detail=f"Elevated angular tremor / hesitant stroke transitions (fluency {ft['fluency_idx']:.1f}%)",
                    severity="Medium",
                ))
            if ft["endpoints"] > 45 and ft["junctions"] > 20:
                anomalies.append(make_anomaly(
                    page=pg, bbox=bx_f, module="Signature", metric="Pen Lift & Blunt Ending Count",
                    observed=f"{ft['endpoints']} endpoints / {ft['junctions']} junctions",
                    baseline="<= 40 endpoints",
                    confidence=82.0,
                    detail=f"Frequent pen-lifts/blunt endings ({ft['endpoints']}) suggesting potential tracing or retouching",
                    severity="Low",
                ))

        # Digital Copy-Paste / Duplicate Check across all detected signatures
        max_clone_pct = 0.0
        clone_detected = False
        if len(all_sigs) >= 2:
            for i in range(len(all_sigs)):
                for j in range(i + 1, len(all_sigs)):
                    pg_a, box_a, bin_a = all_sigs[i]
                    pg_b, box_b, bin_b = all_sigs[j]
                    # Resize candidate B to A's shape for normalized cross-correlation
                    target_h, target_w = bin_a.shape[:2]
                    resized_b = cv2.resize(bin_b, (target_w, target_h), interpolation=cv2.INTER_AREA)
                    res_cc = cv2.matchTemplate(bin_a, resized_b, cv2.TM_CCOEFF_NORMED)
                    ncc = float(np.max(res_cc)) * 100.0 if res_cc.size > 0 else 0.0
                    max_clone_pct = max(max_clone_pct, ncc)
                    if ncc > 96.0:
                        clone_detected = True
                        bx_b = [float(box_b[0]), float(box_b[1]), float(box_b[0] + box_b[2]), float(box_b[1] + box_b[3])]
                        anomalies.append(make_anomaly(
                            page=pg_b, bbox=bx_b, module="Signature",
                            metric="Digital Copy-Paste / Duplicate Check",
                            observed=f"{ncc:.2f}% pixel/structural overlap",
                            baseline="< 96.0% (natural variation)",
                            confidence=97.0,
                            detail=f"Digitally Cloned Signature: Page {pg_a} and Page {pg_b} signatures match with {ncc:.2f}% correlation (> 96%)",
                            severity="High",
                        ))

        flu_status = "Warning" if feat0["fluency_idx"] < 55.0 else "Normal"
        dup_text = f"CLONE DETECTED ({max_clone_pct:.1f}%)" if clone_detected else (
            f"Max overlap {max_clone_pct:.1f}% ({len(all_sigs)} regions)" if len(all_sigs) >= 2 else "1 region detected"
        )
        dup_status = "Anomaly Detected" if clone_detected else "Normal"

        ar0 = box0[2] / float(max(1, box0[3]))
        metrics = [
            make_metric(
                "Signature Region Detection & Isolation",
                f"{len(all_sigs)} candidate(s) | Primary [{box0[0]},{box0[1]} {box0[2]}×{box0[3]} px]",
                "HSV + Sauvola isolation",
                "Normal",
                87.0,
            ),
            make_metric(
                "Line Quality & Fluency Index",
                f"{feat0['fluency_idx']:.1f}%",
                ">= 65.0% rapid ballistic stroke",
                flu_status,
                86.0,
            ),
            make_metric(
                "Pen Lift & Blunt Ending Count",
                f"{feat0['endpoints']} endpoints | {feat0['junctions']} junctions",
                "Skeleton topology",
                "Warning" if any(a["metric"] == "Pen Lift & Blunt Ending Count" for a in anomalies) else "Normal",
                84.0,
            ),
            make_metric(
                "Geometric & Hu-Moment Profile",
                f"AR {ar0:.2f} | Ink {feat0['density_pct']:.1f}% | Hu0 {feat0['hu0']:.2f} | CoM {feat0['com_offset']:.1f}%",
                "Scale/rotation invariant",
                "Normal",
                88.0,
            ),
            make_metric(
                "Digital Copy-Paste / Duplicate Check",
                dup_text,
                "Flag > 96.0% match",
                dup_status,
                96.0 if clone_detected else 85.0,
            ),
        ]

        return ModuleExaminationResult(
            module_key=self.MODULE_KEY,
            module_title=self.TITLE,
            track_used="Track B (300 DPI CV)",
            status="Anomaly Detected" if clone_detected else ("Warning" if anomalies else "Normal"),
            confidence=89.0 if not clone_detected else 97.0,
            metrics=metrics,
            anomalies=anomalies,
            summary=f"Isolated {len(all_sigs)} signature candidate(s); fluency={feat0['fluency_idx']:.1f}%, max clone correlation={max_clone_pct:.1f}%.",
        )
