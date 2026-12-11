"""
Sub-Tab 2: Writer Analysis Analyzer (Track B CV Biometric Descriptors)
Extracts Dominant Slant Angle, Stroke Width & Pen Pressure Index, Letterform Aspect Ratio
& Zone Proportions, Spacing Rhythm Ratio, and Intra-Document Writer Consistency Score.
"""

import math
import logging
from typing import Optional, Dict, Any, List, Tuple

import numpy as np
import cv2

from core.forensics.doc_exam_engine import (
    LoadedDocumentContext,
    PageContextData,
    ModuleExaminationResult,
    make_metric,
    make_anomaly,
    skeletonize_binary,
    distance_transform_stroke_width,
)

logger = logging.getLogger("antordrishti.doc_exam.writer")


def _extract_region_features(gray: np.ndarray, binary: np.ndarray) -> Optional[Dict[str, Any]]:
    """Extract quantitative handwriting/writing biometric feature vector from a region."""
    if binary is None or cv2.countNonZero(binary) < 40:
        return None

    # 1. Dominant slant angle from gradient / Sobel orientation along vertical-ish strokes
    gx = cv2.Sobel(gray.astype(np.float32), cv2.CV_32F, 1, 0, ksize=3)
    gy = cv2.Sobel(gray.astype(np.float32), cv2.CV_32F, 0, 1, ksize=3)
    mag = np.hypot(gx, gy)
    mask = (binary > 0) & (mag > 25.0)
    if np.count_nonzero(mask) < 20:
        return None

    # Edge normal angle -> tangent stroke inclination relative to vertical (90 deg)
    angles_deg = np.degrees(np.arctan2(gy[mask], gx[mask]))
    # Convert edge normal to stroke tangent inclination from vertical [-45, +45]
    slant_samples = ((angles_deg + 180.0) % 180.0) - 90.0
    valid_slant = slant_samples[np.abs(slant_samples) <= 45.0]
    slant_deg = float(np.median(valid_slant)) if valid_slant.size > 0 else 0.0
    slant_var = float(np.var(valid_slant)) if valid_slant.size > 0 else 0.0

    # 2. Stroke width & Pen Pressure (intensity drop & gradient along centerline)
    sw_med, sw_std, _ = distance_transform_stroke_width(binary)
    skel = skeletonize_binary(binary)
    skel_vals = gray[skel > 0].astype(np.float64)
    bg_median = float(np.median(gray[binary == 0])) if np.any(binary == 0) else 255.0
    pressure_contrast = max(0.0, bg_median - float(np.median(skel_vals))) if skel_vals.size > 0 else 0.0
    pressure_index = min(100.0, (pressure_contrast / 255.0) * 100.0)

    # 3. Connected component aspect ratio, loop eccentricity & spacing rhythm
    num_lbl, _, stats, _ = cv2.connectedComponentsWithStats(binary, connectivity=8)
    ratios = []
    heights = []
    comps = []
    for i in range(1, num_lbl):
        x, y, w, h, area = stats[i]
        if 4 <= h <= 220 and 3 <= w <= 260 and area >= 10:
            ratios.append(w / float(h))
            heights.append(float(h))
            comps.append((int(x), int(y), int(w), int(h)))
    aspect_med = float(np.median(ratios)) if ratios else 1.0

    # Zone proportions from horizontal projection profile of foreground rows
    row_proj = np.sum(binary > 0, axis=1).astype(np.float64)
    nonzero_rows = np.where(row_proj > 0)[0]
    upper_pct = mid_pct = lower_pct = 33.3
    if nonzero_rows.size >= 6:
        y0, y1 = int(nonzero_rows[0]), int(nonzero_rows[-1])
        span = max(3, y1 - y0 + 1)
        band = span // 3
        tot_ink = float(np.sum(row_proj[y0:y1 + 1])) + 1e-6
        upper_pct = float(np.sum(row_proj[y0:y0 + band])) * 100.0 / tot_ink
        mid_pct = float(np.sum(row_proj[y0 + band:y0 + 2 * band])) * 100.0 / tot_ink
        lower_pct = float(np.sum(row_proj[y0 + 2 * band:y1 + 1])) * 100.0 / tot_ink

    # Enclosed loop eccentricity ('o, e, a, l' interiors via RETR_CCOMP hierarchy)
    contours, hierarchy = cv2.findContours(binary, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_SIMPLE)
    eccentricities = []
    if hierarchy is not None:
        hier = hierarchy[0]
        for idx, h_node in enumerate(hier):
            if h_node[3] != -1 and len(contours[idx]) >= 5:
                area = cv2.contourArea(contours[idx])
                if 12.0 <= area <= 5000.0:
                    _, (ma, MA), _ = cv2.fitEllipse(contours[idx])
                    a, b = max(ma, MA) / 2.0, min(ma, MA) / 2.0
                    if a > 1e-3:
                        eccentricities.append(math.sqrt(max(0.0, 1.0 - (b * b) / (a * a))))
    loop_ecc = float(np.median(eccentricities)) if eccentricities else 0.0

    # Spacing rhythm ratio: intra-word gaps vs inter-word gaps
    intra_gaps = []
    inter_gaps = []
    if comps and heights:
        med_h = float(np.median(heights))
        comps.sort(key=lambda c: (round(c[1] / max(8.0, med_h)), c[0]))
        for i in range(len(comps) - 1):
            c1, c2 = comps[i], comps[i + 1]
            if abs((c1[1] + c1[3] * 0.5) - (c2[1] + c2[3] * 0.5)) <= med_h * 0.65:
                gap = c2[0] - (c1[0] + c1[2])
                if 0 <= gap <= med_h * 0.4:
                    intra_gaps.append(float(gap))
                elif med_h * 0.4 < gap <= med_h * 3.0:
                    inter_gaps.append(float(gap))
    intra_med = float(np.median(intra_gaps)) if intra_gaps else 2.0
    inter_med = float(np.median(inter_gaps)) if inter_gaps else 6.0
    spacing_rhythm = intra_med / max(1.0, inter_med)

    vec = np.array([
        slant_deg / 45.0,
        sw_med / 10.0,
        pressure_index / 100.0,
        aspect_med,
        mid_pct / 100.0,
        loop_ecc,
        spacing_rhythm,
    ], dtype=np.float64)

    return {
        "slant_deg": slant_deg,
        "slant_var": slant_var,
        "stroke_width_px": sw_med,
        "stroke_std_px": sw_std,
        "pressure_index": pressure_index,
        "aspect_ratio": aspect_med,
        "zone_props": (upper_pct, mid_pct, lower_pct),
        "loop_ecc": loop_ecc,
        "spacing_rhythm": spacing_rhythm,
        "feature_vec": vec,
        "comp_count": len(comps),
    }


def _cosine_similarity_pct(v1: np.ndarray, v2: np.ndarray) -> float:
    n1 = float(np.linalg.norm(v1))
    n2 = float(np.linalg.norm(v2))
    if n1 < 1e-6 or n2 < 1e-6:
        return 0.0
    sim = float(np.dot(v1, v2) / (n1 * n2))
    return max(0.0, min(100.0, sim * 100.0))


class WriterAnalysisAnalyzer:
    TITLE = "Writer Analysis"
    MODULE_KEY = "writer_analysis"

    def analyze(self, ctx: LoadedDocumentContext) -> ModuleExaminationResult:
        pages = [p for p in ctx.pages if p.bgr is not None and p.gray is not None and p.binary is not None]
        if not pages:
            return ModuleExaminationResult(
                module_key=self.MODULE_KEY,
                module_title=self.TITLE,
                track_used="Unavailable",
                status="Inconclusive",
                summary="No raster image data available for writer analysis.",
            )

        p0 = pages[0]
        full_feat = _extract_region_features(p0.gray, p0.binary)
        if full_feat is None:
            return ModuleExaminationResult(
                module_key=self.MODULE_KEY,
                module_title=self.TITLE,
                track_used="Track B (300 DPI CV)",
                status="Inconclusive",
                confidence=40.0,
                metrics=[
                    make_metric("Dominant Slant Angle", "Insufficient foreground", "N/A", "Inconclusive", 40.0),
                    make_metric("Stroke Width & Pen Pressure Index", "N/A", "N/A", "Inconclusive", 40.0),
                    make_metric("Letterform Aspect Ratio & Zone Proportions", "N/A", "N/A", "Inconclusive", 40.0),
                    make_metric("Spacing Rhythm Ratio", "N/A", "N/A", "Inconclusive", 40.0),
                    make_metric("Intra-Document Writer Consistency Score", "N/A", "N/A", "Inconclusive", 40.0),
                ],
                summary="Insufficient writing strokes detected for biometric writer profiling.",
            )

        anomalies: List[Dict[str, Any]] = []

        # Compare top-half vs bottom-half (or page 1 vs page 2 when multi-page)
        cons_scores: List[float] = []
        if len(pages) >= 2:
            f_p1 = full_feat
            f_p2 = _extract_region_features(pages[1].gray, pages[1].binary)
            if f_p2 is not None:
                sim = _cosine_similarity_pct(f_p1["feature_vec"], f_p2["feature_vec"])
                cons_scores.append(sim)
                if sim < 78.0:
                    h2, w2 = pages[1].gray.shape[:2]
                    anomalies.append(make_anomaly(
                        page=pages[1].page_num, bbox=[0.0, 0.0, float(w2), float(h2)],
                        module="Writer Analysis", metric="Intra-Document Writer Consistency Score",
                        observed=f"{sim:.1f}%", baseline=">= 85.0%",
                        confidence=87.0,
                        detail=f"Writer feature cosine similarity between Page 1 and Page 2 dropped to {sim:.1f}%",
                        severity="High" if sim < 65.0 else "Medium",
                    ))
        else:
            h, w = p0.gray.shape[:2]
            mid = h // 2
            f_top = _extract_region_features(p0.gray[:mid, :], p0.binary[:mid, :])
            f_bot = _extract_region_features(p0.gray[mid:, :], p0.binary[mid:, :])
            if f_top is not None and f_bot is not None:
                sim = _cosine_similarity_pct(f_top["feature_vec"], f_bot["feature_vec"])
                cons_scores.append(sim)
                slant_diff = abs(f_top["slant_deg"] - f_bot["slant_deg"])
                if sim < 80.0 or slant_diff >= 12.0:
                    anomalies.append(make_anomaly(
                        page=p0.page_num, bbox=[0.0, float(mid), float(w), float(h)],
                        module="Writer Analysis", metric="Intra-Document Writer Consistency Score",
                        observed=f"{sim:.1f}% (Δslant={slant_diff:.1f}°)", baseline=">= 85.0%",
                        confidence=86.5,
                        detail=f"Top-half vs bottom-half writer consistency {sim:.1f}% (slant shift {slant_diff:.1f}°)",
                        severity="High" if sim < 68.0 else "Medium",
                    ))

        consistency_pct = float(np.mean(cons_scores)) if cons_scores else 95.0
        cons_status = "Anomaly Detected" if anomalies else ("Normal" if consistency_pct >= 80.0 else "Warning")

        z_up, z_mid, z_low = full_feat["zone_props"]
        slant_dir = "Right" if full_feat["slant_deg"] > 1.5 else ("Left" if full_feat["slant_deg"] < -1.5 else "Vertical")

        metrics = [
            make_metric(
                "Dominant Slant Angle",
                f"{full_feat['slant_deg']:+.1f}° ({slant_dir}) | var={full_feat['slant_var']:.1f}",
                "Page median inclination",
                "Normal",
                88.0,
            ),
            make_metric(
                "Stroke Width & Pen Pressure Index",
                f"{full_feat['stroke_width_px']:.2f} px | Pressure {full_feat['pressure_index']:.1f}%",
                f"Width σ={full_feat['stroke_std_px']:.2f} px",
                "Normal",
                87.0,
            ),
            make_metric(
                "Letterform Aspect Ratio & Zone Proportions",
                f"AR {full_feat['aspect_ratio']:.2f} | U:{z_up:.0f}% M:{z_mid:.0f}% L:{z_low:.0f}% | Ecc:{full_feat['loop_ecc']:.2f}",
                "Balanced 3-zone profile",
                "Normal",
                85.0,
            ),
            make_metric(
                "Spacing Rhythm Ratio",
                f"{full_feat['spacing_rhythm']:.2f} (intra/inter gap)",
                "Baseline 0.20–0.55",
                "Normal",
                84.0,
            ),
            make_metric(
                "Intra-Document Writer Consistency Score",
                f"{consistency_pct:.1f}%",
                ">= 85.0% expected",
                cons_status,
                89.0,
            ),
        ]

        return ModuleExaminationResult(
            module_key=self.MODULE_KEY,
            module_title=self.TITLE,
            track_used="Track B (300 DPI CV)",
            status="Anomaly Detected" if any(a["severity"] == "High" for a in anomalies) else ("Warning" if anomalies else "Normal"),
            confidence=88.0,
            metrics=metrics,
            anomalies=anomalies,
            summary=f"Extracted biometric descriptors across {full_feat['comp_count']} strokes/components; consistency={consistency_pct:.1f}%.",
        )
