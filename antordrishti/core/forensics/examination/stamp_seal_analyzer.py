"""
Sub-Tab 6: Stamp / Seal Analyzer (Track B Chromatic CIELAB + Geometry + Wet-Ink vs Digital + Z-Order)
Inspects Chromatic Ink Separation (CIELAB a*/b*), Geometric Symmetry & Concentricity,
Wet-Ink vs. Digital Overlay Classification, and Layer Order & Blending Verification.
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
)

logger = logging.getLogger("antordrishti.doc_exam.stamp_seal")


def _detect_stamp_regions(page: PageContextData) -> List[Tuple[Tuple[int, int, int, int], np.ndarray, str]]:
    """Isolate colored stamp/seal ink regions via CIELAB chroma & HSV saturation filtering."""
    if page.bgr is None:
        return []
    h_img, w_img = page.bgr.shape[:2]
    lab = cv2.cvtColor(page.bgr, cv2.COLOR_BGR2LAB).astype(np.float32)
    a_shift = lab[:, :, 1] - 128.0
    b_shift = lab[:, :, 2] - 128.0
    chroma = np.hypot(a_shift, b_shift)

    hsv = cv2.cvtColor(page.bgr, cv2.COLOR_BGR2HSV)
    # Require noticeable chromatic saturation separating stamps (red/blue/violet/green) from neutral black/white text
    color_mask = np.where((chroma >= 16.0) & (hsv[:, :, 1] >= 42) & (hsv[:, :, 2] >= 25), 255, 0).astype(np.uint8)

    k_close = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (19, 19))
    merged = cv2.morphologyEx(color_mask, cv2.MORPH_CLOSE, k_close)
    merged = cv2.dilate(merged, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (9, 9)))

    contours, _ = cv2.findContours(merged, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    stamps: List[Tuple[Tuple[int, int, int, int], np.ndarray, str]] = []

    for cnt in contours:
        x, y, w, h = cv2.boundingRect(cnt)
        if w < 45 or h < 45 or w > w_img * 0.7 or h > h_img * 0.7:
            continue
        ar = w / float(max(1, h))
        if not (0.4 <= ar <= 3.2):
            continue
        roi_mask = color_mask[y:y + h, x:x + w]
        ink_px = cv2.countNonZero(roi_mask)
        if ink_px < 180:
            continue

        # Determine dominant hue family from CIELAB a*/b*
        a_med = float(np.median(a_shift[y:y + h, x:x + w][roi_mask > 0]))
        b_med = float(np.median(b_shift[y:y + h, x:x + w][roi_mask > 0]))
        if a_med > 12 and abs(b_med) < 35:
            color_lbl = "Red / Crimson"
        elif b_med < -10:
            color_lbl = "Blue / Violet"
        elif a_med < -10:
            color_lbl = "Green"
        else:
            color_lbl = "Chromatic Ink"
        stamps.append(((int(x), int(y), int(w), int(h)), roi_mask, color_lbl))

    stamps.sort(key=lambda s: cv2.countNonZero(s[1]), reverse=True)
    return stamps[:4]


class StampSealAnalyzer:
    TITLE = "Stamp / Seal Analysis"
    MODULE_KEY = "stamp_seal"

    def analyze(self, ctx: LoadedDocumentContext) -> ModuleExaminationResult:
        pages = [p for p in ctx.pages if p.bgr is not None]
        if not pages:
            return ModuleExaminationResult(
                module_key=self.MODULE_KEY,
                module_title=self.TITLE,
                track_used="Unavailable",
                status="Inconclusive",
                summary="No raster frames available for stamp/seal analysis.",
            )

        anomalies: List[Dict[str, Any]] = []
        detected_records: List[Dict[str, Any]] = []

        for p in pages:
            stamps = _detect_stamp_regions(p)
            for box, mask, color_lbl in stamps:
                x, y, w, h = box
                roi_bgr = p.bgr[y:y + h, x:x + w]
                roi_gray = cv2.cvtColor(roi_bgr, cv2.COLOR_BGR2GRAY)

                # 1. Concentricity & Circular/Elliptical Geometry
                contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
                concentric_err = 0.0
                shape_desc = "Rectangular / Seal"
                if contours:
                    big = max(contours, key=cv2.contourArea)
                    area = cv2.contourArea(big)
                    perim = cv2.arcLength(big, True)
                    circularity = (4.0 * math.pi * area) / max(1.0, perim * perim)
                    if len(big) >= 5:
                        (cx_e, cy_e), (ma, MA), _ = cv2.fitEllipse(big)
                        concentric_err = abs(ma - MA) / max(1.0, max(ma, MA)) * 100.0
                        shape_desc = f"Circular/Oval (circ={circularity:.2f})" if circularity > 0.45 else f"Polygonal/Badge (AR={w/max(1,h):.2f})"

                # 2. Wet-Ink vs Digital Overlay Classification
                # Wet stamps have higher interior ink micro-porosity variance and softer paper-fiber Sobel boundaries
                edges = cv2.Sobel(roi_gray.astype(np.float32), cv2.CV_32F, 1, 1, ksize=3)
                ink_vals = roi_gray[mask > 0].astype(np.float32)
                interior_std = float(np.std(ink_vals)) if ink_vals.size > 0 else 0.0
                edge_peak = float(np.percentile(np.abs(edges), 98)) if edges.size > 0 else 0.0

                # Crisp digital paste has very uniform RGB interior (low std < 12) + razor-sharp edge peak (> 180)
                is_digital_overlay = (interior_std < 11.5 and edge_peak > 140.0)
                stamp_type = "Digital Raster Overlay" if is_digital_overlay else "Wet Rubber / Physical Stamp"

                bx_f = [float(x), float(y), float(x + w), float(y + h)]
                if is_digital_overlay:
                    anomalies.append(make_anomaly(
                        page=p.page_num, bbox=bx_f, module="Stamp / Seal",
                        metric="Wet-Ink vs. Digital Overlay Classification",
                        observed=f"Digital overlay (porosity σ={interior_std:.1f}, edge={edge_peak:.0f})",
                        baseline="Physical wet-ink fiber bleed (σ >= 12)",
                        confidence=89.0,
                        detail=f"Uniform pixel fill (σ={interior_std:.1f}) and sharp anti-aliased edges indicate digitally pasted stamp overlay",
                        severity="High",
                    ))

                # 3. Layer Order & Blending Verification against overlapping dark strokes
                dark_text_mask = (roi_gray < 95) & (mask == 0)
                blending_desc = "Multiplicative ink over paper"
                if np.count_nonzero(dark_text_mask) >= 15 and is_digital_overlay:
                    blending_desc = "Potential opaque raster occlusion"
                    anomalies.append(make_anomaly(
                        page=p.page_num, bbox=bx_f, module="Stamp / Seal",
                        metric="Layer Order & Blending Verification",
                        observed="Crisp digital ink adjacent to dark strokes",
                        baseline="Multiplicative paper-ink blending",
                        confidence=84.0,
                        detail="Digital stamp border borders dark text without physical ink translucency",
                        severity="Medium",
                    ))

                detected_records.append({
                    "page": p.page_num,
                    "box": box,
                    "color": color_lbl,
                    "shape": shape_desc,
                    "conc_err": concentric_err,
                    "stamp_type": stamp_type,
                    "blending": blending_desc,
                    "interior_std": interior_std,
                })

        if not detected_records:
            return ModuleExaminationResult(
                module_key=self.MODULE_KEY,
                module_title=self.TITLE,
                track_used="Track B (300 DPI CV)",
                status="Inconclusive",
                confidence=70.0,
                metrics=[
                    make_metric("Chromatic Ink Separation (CIELAB a*/b*)", "No chromatic stamp ink isolated", "Chroma >= 16", "Inconclusive", 70.0),
                    make_metric("Geometric Symmetry & Concentricity", "N/A", "N/A", "Inconclusive", 50.0),
                    make_metric("Wet-Ink vs. Digital Overlay Classification", "N/A", "N/A", "Inconclusive", 50.0),
                    make_metric("Layer Order & Blending Verification", "N/A", "N/A", "Inconclusive", 50.0),
                ],
                summary="No chromatic stamp/seal regions isolated on inspected page(s).",
            )

        r0 = detected_records[0]
        type_status = "Anomaly Detected" if any(a["metric"] == "Wet-Ink vs. Digital Overlay Classification" for a in anomalies) else "Normal"
        blend_status = "Warning" if any(a["metric"] == "Layer Order & Blending Verification" for a in anomalies) else "Normal"

        metrics = [
            make_metric(
                "Chromatic Ink Separation (CIELAB a*/b*)",
                f"{len(detected_records)} stamp(s) | {r0['color']} [{r0['box'][0]},{r0['box'][1]} {r0['box'][2]}×{r0['box'][3]} px]",
                "CIELAB chroma filter",
                "Normal",
                90.0,
            ),
            make_metric(
                "Geometric Symmetry & Concentricity",
                f"{r0['shape']} | Ellipticity err {r0['conc_err']:.1f}%",
                "Fitted contour geometry",
                "Normal",
                87.0,
            ),
            make_metric(
                "Wet-Ink vs. Digital Overlay Classification",
                f"{r0['stamp_type']} (σ={r0['interior_std']:.1f})",
                "Physical ink porosity vs crisp raster",
                type_status,
                89.0,
            ),
            make_metric(
                "Layer Order & Blending Verification",
                r0["blending"],
                "Translucent multiplicative ink check",
                blend_status,
                85.0,
            ),
        ]

        return ModuleExaminationResult(
            module_key=self.MODULE_KEY,
            module_title=self.TITLE,
            track_used="Track B (300 DPI CV)" if not ctx.is_pdf else "Hybrid (Track A + Track B)",
            status="Anomaly Detected" if any(a["severity"] == "High" for a in anomalies) else ("Warning" if anomalies else "Normal"),
            confidence=89.0,
            metrics=metrics,
            anomalies=anomalies,
            summary=f"Isolated {len(detected_records)} chromatic stamp(s); primary classification: {r0['stamp_type']}.",
        )
