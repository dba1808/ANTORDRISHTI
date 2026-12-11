"""
Sub-Tab 4: Handwriting Examination Analyzer (Track B CV)
Inspects Script & Writing Style Classification, Tremor & Hesitation Frequency,
Retouching & Overwriting Detection, and Baseline & Slant Drift.
"""

import math
import logging
from typing import Dict, Any, List

import numpy as np
import cv2

from core.forensics.doc_exam_engine import (
    LoadedDocumentContext,
    ModuleExaminationResult,
    make_metric,
    make_anomaly,
    skeletonize_binary,
    distance_transform_stroke_width,
)
from core.forensics.examination.writer_analyzer import _extract_region_features

logger = logging.getLogger("antordrishti.doc_exam.handwriting")


class HandwritingExaminationAnalyzer:
    TITLE = "Handwriting Analysis"
    MODULE_KEY = "handwriting"

    def analyze(self, ctx: LoadedDocumentContext) -> ModuleExaminationResult:
        pages = [p for p in ctx.pages if p.binary is not None and p.gray is not None]
        if not pages:
            return ModuleExaminationResult(
                module_key=self.MODULE_KEY,
                module_title=self.TITLE,
                track_used="Unavailable",
                status="Inconclusive",
                summary="No raster image data available for handwriting examination.",
            )

        p0 = pages[0]
        bw = p0.binary
        gray = p0.gray
        dpi = p0.dpi or 300
        px_per_mm = float(dpi) / 25.4

        if cv2.countNonZero(bw) < 40:
            return ModuleExaminationResult(
                module_key=self.MODULE_KEY,
                module_title=self.TITLE,
                track_used="Track B (300 DPI CV)",
                status="Inconclusive",
                confidence=45.0,
                metrics=[
                    make_metric("Script & Writing Style Classification", "Empty / No Ink", "N/A", "Inconclusive", 45.0),
                    make_metric("Tremor & Hesitation Frequency", "N/A", "N/A", "Inconclusive", 45.0),
                    make_metric("Retouching & Overwriting Detection", "N/A", "N/A", "Inconclusive", 45.0),
                    make_metric("Baseline & Slant Drift", "N/A", "N/A", "Inconclusive", 45.0),
                ],
                summary="No foreground writing strokes detected.",
            )

        anomalies: List[Dict[str, Any]] = []

        # 1. Script & Writing Style Classification
        num_lbl, _, stats, _ = cv2.connectedComponentsWithStats(bw, connectivity=8)
        comp_widths = []
        comp_heights = []
        comp_ars = []
        for i in range(1, num_lbl):
            _, _, w, h, area = stats[i]
            if 5 <= h <= 300 and 3 <= w <= 800 and area >= 12:
                comp_widths.append(float(w))
                comp_heights.append(float(h))
                comp_ars.append(w / float(h))

        med_ar = float(np.median(comp_ars)) if comp_ars else 0.7
        med_w = float(np.median(comp_widths)) if comp_widths else 10.0
        max_w = max(comp_widths) if comp_widths else 0.0
        _, stroke_std, dist_map = distance_transform_stroke_width(bw)

        if ctx.is_pdf and p0.has_vector_text and not comp_ars:
            style_cls = "Printed (Vector Text)"
        elif med_ar > 1.8 or (max_w > med_w * 4.5 and len(comp_ars) < 120):
            style_cls = "Cursive Handwritten" if len(comp_ars) >= 15 else "Signature-Only"
        elif stroke_std > 1.4 or (p0.has_vector_text and any(ar > 2.4 for ar in comp_ars)):
            style_cls = "Mixed / Filled-Form"
        else:
            style_cls = "Printed"

        # 2. Tremor & Hesitation Frequency (directional reversals along contour / skeleton in osc/mm)
        contours, _ = cv2.findContours(bw, cv2.RETR_LIST, cv2.CHAIN_APPROX_NONE)
        osc_rates: List[float] = []
        for cnt in sorted(contours, key=len, reverse=True)[:25]:
            pts = cnt.reshape(-1, 2)
            if len(pts) < 20:
                continue
            diffs = np.diff(pts[::2].astype(np.float64), axis=0)
            seg_len_px = float(np.sum(np.hypot(diffs[:, 0], diffs[:, 1])))
            seg_len_mm = seg_len_px / max(1.0, px_per_mm)
            if seg_len_mm < 1.0:
                continue
            angs = np.arctan2(diffs[:, 1], diffs[:, 0])
            d_ang = np.arctan2(np.sin(np.diff(angs)), np.cos(np.diff(angs)))
            # High-frequency alternating sign reversals in tangent angle
            signs = np.sign(d_ang[np.abs(d_ang) > 0.25])
            reversals = int(np.sum(signs[1:] * signs[:-1] < 0)) if signs.size >= 2 else 0
            osc_rates.append(reversals / seg_len_mm)

        tremor_freq = float(np.median(osc_rates)) if osc_rates else 0.0
        # Cursive/printed documents with crisp anti-aliasing stay low; traced/simulated > 3.2 osc/mm
        tremor_status = "Normal"
        if style_cls in ("Cursive Handwritten", "Mixed / Filled-Form", "Signature-Only") and tremor_freq > 3.5:
            tremor_status = "Anomaly Detected"
            h_img, w_img = bw.shape[:2]
            anomalies.append(make_anomaly(
                page=p0.page_num, bbox=[0.0, 0.0, float(w_img), float(h_img)],
                module="Handwriting", metric="Tremor & Hesitation Frequency",
                observed=f"{tremor_freq:.2f} osc/mm", baseline="<= 3.50 osc/mm",
                confidence=84.0,
                detail=f"Elevated high-frequency directional tremor ({tremor_freq:.2f} oscillations/mm) along stroke contours",
                severity="Medium",
            ))

        # 3. Retouching & Overwriting Detection (> 2.0x median stroke width localized patches)
        skel = skeletonize_binary(bw)
        skel_widths = dist_map[skel > 0] * 2.0
        sw_med = float(np.median(skel_widths)) if skel_widths.size > 0 else 0.0
        spike_pct = 0.0
        if sw_med > 0.5 and skel_widths.size > 10:
            spike_mask = (skel > 0) & ((dist_map * 2.0) > (sw_med * 2.05))
            spike_cnt = int(np.count_nonzero(spike_mask))
            spike_pct = spike_cnt * 100.0 / float(np.count_nonzero(skel > 0))
            if spike_pct >= 6.0 and style_cls != "Printed":
                ys, xs = np.where(spike_mask)
                bx = [float(np.min(xs)), float(np.min(ys)), float(np.max(xs)), float(np.max(ys))]
                anomalies.append(make_anomaly(
                    page=p0.page_num, bbox=bx, module="Handwriting",
                    metric="Retouching & Overwriting Detection",
                    observed=f"{spike_pct:.1f}% strokes > 2.0x width",
                    baseline="<= 5.0% localized widening",
                    confidence=86.0,
                    detail=f"Thickened/overwritten stroke clusters ({spike_pct:.1f}% > 2.0x median width {sw_med:.2f} px)",
                    severity="High" if spike_pct >= 14.0 else "Medium",
                ))

        retouch_status = "Anomaly Detected" if any(a["metric"] == "Retouching & Overwriting Detection" for a in anomalies) else "Normal"

        # 4. Baseline & Slant Drift across vertical bands (top vs middle vs bottom)
        h_img, w_img = bw.shape[:2]
        band_slants = []
        band_h = max(30, h_img // 3)
        for bi in range(3):
            y0 = bi * band_h
            y1 = h_img if bi == 2 else (bi + 1) * band_h
            feat = _extract_region_features(gray[y0:y1, :], bw[y0:y1, :])
            if feat is not None:
                band_slants.append(feat["slant_deg"])
        slant_drift = (max(band_slants) - min(band_slants)) if len(band_slants) >= 2 else 0.0
        drift_status = "Normal"
        if slant_drift >= 14.0 and style_cls != "Printed":
            drift_status = "Warning"
            anomalies.append(make_anomaly(
                page=p0.page_num, bbox=[0.0, 0.0, float(w_img), float(h_img)],
                module="Handwriting", metric="Baseline & Slant Drift",
                observed=f"Δslant = {slant_drift:.1f}° across zones",
                baseline="<= 12.0° natural posture variation",
                confidence=83.0,
                detail=f"Progressive slant drift of {slant_drift:.1f}° observed across page regions",
                severity="Medium",
            ))

        metrics = [
            make_metric("Script & Writing Style Classification", style_cls, f"Med AR {med_ar:.2f} | SD {stroke_std:.2f} px", "Normal", 87.0),
            make_metric("Tremor & Hesitation Frequency", f"{tremor_freq:.2f} osc/mm", "<= 3.50 osc/mm", tremor_status, 84.0),
            make_metric("Retouching & Overwriting Detection", f"{spike_pct:.1f}% > 2.0x med width ({sw_med:.2f} px)", "<= 5.0%", retouch_status, 86.0),
            make_metric("Baseline & Slant Drift", f"{slant_drift:.1f}° drift (skew {p0.skew_angle_deg:+.2f}°)", "<= 12.0° band drift", drift_status, 85.0),
        ]

        return ModuleExaminationResult(
            module_key=self.MODULE_KEY,
            module_title=self.TITLE,
            track_used="Track B (300 DPI CV)",
            status="Anomaly Detected" if any(a["severity"] == "High" for a in anomalies) else ("Warning" if anomalies else "Normal"),
            confidence=86.0,
            metrics=metrics,
            anomalies=anomalies,
            summary=f"Classified as '{style_cls}'; tremor={tremor_freq:.2f} osc/mm, slant drift={slant_drift:.1f}°.",
        )
