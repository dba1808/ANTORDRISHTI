"""
Sub-Tab 5: Text Layout Forensics Analyzer (Dual-Track: PDF Z-Order / Stream + CV Grid)
Inspects Document Grid & Margin Geometry, Z-Order Occlusion & White-Out Detection,
Hidden / Off-Canvas / Zero-Size Text Detection, and Table Cell & Column Alignment Integrity.
"""

import re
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
    compute_robust_baseline,
)

logger = logging.getLogger("antordrishti.doc_exam.text_layout")


def _rect_intersects(a: Tuple[float, float, float, float], b: Tuple[float, float, float, float]) -> bool:
    return not (a[2] <= b[0] or a[0] >= b[2] or a[3] <= b[1] or a[1] >= b[3])


def _is_near_white_color(fill) -> bool:
    if fill is None:
        return False
    if isinstance(fill, (tuple, list)):
        if len(fill) >= 3:
            return all(float(c) >= 0.94 for c in fill[:3])
        if len(fill) == 1:
            return float(fill[0]) >= 0.94
    if isinstance(fill, (int, float)):
        return float(fill) >= 0.94
    return False


class TextLayoutForensicsAnalyzer:
    TITLE = "Text Layout Analysis"
    MODULE_KEY = "text_layout"

    def analyze(self, ctx: LoadedDocumentContext) -> ModuleExaminationResult:
        if not ctx.pages:
            return ModuleExaminationResult(
                module_key=self.MODULE_KEY,
                module_title=self.TITLE,
                track_used="Unavailable",
                status="Inconclusive",
                summary="No pages available for layout analysis.",
            )

        anomalies: List[Dict[str, Any]] = []
        left_margins: List[float] = []
        right_margins: List[float] = []
        top_margins: List[float] = []
        bottom_margins: List[float] = []

        whiteout_count = 0
        hidden_text_count = 0
        table_lines_detected = 0
        table_jitter_px = 0.0

        for p in ctx.pages:
            scale = (p.dpi / 72.0) if p.is_pdf else 1.0

            # ── 1. Track A PDF Layout, White-Out Z-Order & Hidden Text ────
            text_spans: List[Tuple[Tuple[float, float, float, float], str, float, int, int]] = []
            if p.is_pdf and p.rawdict:
                cb = p.cropbox
                for blk in p.rawdict.get("blocks", []):
                    if blk.get("type", 0) != 0:
                        continue
                    for ln in blk.get("lines", []):
                        for sp in ln.get("spans", []):
                            sb = tuple(float(v) for v in sp.get("bbox", [0, 0, 0, 0]))
                            sz = float(sp.get("size", 10.0))
                            color_int = int(sp.get("color", 0))
                            flags = int(sp.get("flags", 0))
                            txt = "".join(c.get("c", "") for c in sp.get("chars", [])) or sp.get("text", "")
                            if not txt.strip():
                                continue
                            text_spans.append((sb, txt.strip(), sz, color_int, flags))

                            # Hidden: Zero/tiny size (< 1.0 pt)
                            if sz < 1.0:
                                hidden_text_count += 1
                                anomalies.append(make_anomaly(
                                    page=p.page_num, bbox=[v * scale for v in sb],
                                    module="Text Layout", metric="Hidden / Off-Canvas / Zero-Size Text",
                                    observed=f"Font size {sz:.2f} pt on '{txt.strip()[:25]}'",
                                    baseline=">= 4.0 pt visible text",
                                    confidence=94.0,
                                    detail=f"Microscopic/zero-size PDF text span ({sz:.2f} pt): '{txt.strip()[:35]}'",
                                    severity="High",
                                ))
                            # White-on-white RGB color (0xFFFFFF or >= 0xF8F8F8)
                            r_c = (color_int >> 16) & 0xFF
                            g_c = (color_int >> 8) & 0xFF
                            b_c = color_int & 0xFF
                            if r_c >= 248 and g_c >= 248 and b_c >= 248:
                                hidden_text_count += 1
                                anomalies.append(make_anomaly(
                                    page=p.page_num, bbox=[v * scale for v in sb],
                                    module="Text Layout", metric="Hidden / Off-Canvas / Zero-Size Text",
                                    observed=f"White text RGB({r_c},{g_c},{b_c}) '{txt.strip()[:25]}'",
                                    baseline="Dark/visible text ink",
                                    confidence=93.0,
                                    detail=f"White-on-white hidden PDF text detected: '{txt.strip()[:35]}'",
                                    severity="High",
                                ))
                            # Off-canvas outside CropBox
                            if sb[2] < cb[0] or sb[0] > cb[2] or sb[3] < cb[1] or sb[1] > cb[3]:
                                hidden_text_count += 1
                                anomalies.append(make_anomaly(
                                    page=p.page_num, bbox=[max(0.0, cb[0]), max(0.0, cb[1]), min(120.0, cb[2]) * scale, min(60.0, cb[3]) * scale],
                                    module="Text Layout", metric="Hidden / Off-Canvas / Zero-Size Text",
                                    observed=f"Off-canvas bbox {[round(x,1) for x in sb]}",
                                    baseline=f"Inside CropBox {[round(x,1) for x in cb]}",
                                    confidence=91.0,
                                    detail=f"Off-canvas hidden text positioned outside visible CropBox: '{txt.strip()[:35]}'",
                                    severity="High",
                                ))

                # Scan PDF content stream for render_mode == 3 ('3 Tr' invisible text)
                if p.content_stream_text and re.search(r"\b3\s+Tr\b", p.content_stream_text):
                    hidden_text_count += 1
                    anomalies.append(make_anomaly(
                        page=p.page_num, bbox=[0.0, 0.0, p.width_pt * scale, p.height_pt * scale],
                        module="Text Layout", metric="Hidden / Off-Canvas / Zero-Size Text",
                        observed="PDF render_mode == 3 (3 Tr)", baseline="Visible text render mode (0 Tr)",
                        confidence=90.0,
                        detail="Invisible text rendering operator ('3 Tr') detected in PDF content stream",
                        severity="Medium",
                    ))

                # Z-Order Occlusion & White-Out Detection via page.get_drawings()
                if text_spans and p.drawings:
                    for drw in p.drawings:
                        fill = drw.get("fill")
                        if not _is_near_white_color(fill):
                            continue
                        rect = drw.get("rect")
                        if not rect:
                            continue
                        rb = (float(rect.x0), float(rect.y0), float(rect.x1), float(rect.y1))
                        rw, rh = rb[2] - rb[0], rb[3] - rb[1]
                        # Skip full-page white background fills covering >80% of page
                        if rw * rh > (p.width_pt * p.height_pt * 0.65):
                            continue
                        if rw < 6.0 or rh < 4.0:
                            continue
                        # Check if opaque white rectangle overlaps existing text span OR drawing Z-order sits after text
                        seqno = int(drw.get("seqno", 0))
                        overlapped = [sp for sp in text_spans if _rect_intersects(rb, sp[0])]
                        if overlapped or (seqno > 0 and rw <= p.width_pt * 0.55 and rh <= 80.0):
                            if overlapped:
                                whiteout_count += 1
                                anomalies.append(make_anomaly(
                                    page=p.page_num, bbox=[v * scale for v in rb],
                                    module="Text Layout", metric="Z-Order Occlusion & White-Out Detection",
                                    observed=f"White patch {rw:.1f}×{rh:.1f} pt over '{overlapped[0][1][:20]}'",
                                    baseline="Unoccluded text stream",
                                    confidence=96.0,
                                    detail=f"Opaque near-white vector patch ({rw:.1f}×{rh:.1f} pt) occludes underlying text '{overlapped[0][1][:30]}'",
                                    severity="High",
                                ))

            # ── 2. Track B Margins, Grid & Table Integrity ─────────────────
            if p.binary is not None and p.gray is not None:
                h_img, w_img = p.binary.shape[:2]
                ys, xs = np.where(p.binary > 0)
                if xs.size > 20:
                    lm = float(np.percentile(xs, 1))
                    rm = float(w_img - np.percentile(xs, 99))
                    tm = float(np.percentile(ys, 1))
                    bm = float(h_img - np.percentile(ys, 99))
                    left_margins.append(lm)
                    right_margins.append(rm)
                    top_margins.append(tm)
                    bottom_margins.append(bm)

                # Morphological table line detection
                hk = cv2.getStructuringElement(cv2.MORPH_RECT, (max(40, w_img // 10), 1))
                vk = cv2.getStructuringElement(cv2.MORPH_RECT, (1, max(40, h_img // 12)))
                h_lines = cv2.morphologyEx(p.binary, cv2.MORPH_OPEN, hk)
                v_lines = cv2.morphologyEx(p.binary, cv2.MORPH_OPEN, vk)
                h_cnts, _ = cv2.findContours(h_lines, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
                v_cnts, _ = cv2.findContours(v_lines, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
                table_lines_detected += len(h_cnts) + len(v_cnts)

                # Check row-height uniformity if >= 3 horizontal table lines exist
                if len(h_cnts) >= 3:
                    hy = sorted(cv2.boundingRect(c)[1] for c in h_cnts)
                    deltas = [float(hy[i + 1] - hy[i]) for i in range(len(hy) - 1) if hy[i + 1] - hy[i] > 12]
                    if len(deltas) >= 3:
                        tb = compute_robust_baseline(deltas)
                        table_jitter_px = tb["iqr"]
                        for di, dv in enumerate(deltas):
                            if tb["iqr"] > 0 and abs(dv - tb["median"]) > max(8.0, 2.0 * tb["iqr"]):
                                anomalies.append(make_anomaly(
                                    page=p.page_num, bbox=[0.0, float(hy[di]), float(w_img), float(hy[di + 1])],
                                    module="Text Layout", metric="Table Cell & Column Alignment Integrity",
                                    observed=f"Row height {dv:.1f} px", baseline=f"Median {tb['median']:.1f} px",
                                    confidence=82.0,
                                    detail=f"Irregular table row spacing ({dv:.1f} px vs median {tb['median']:.1f} px)",
                                    severity="Low",
                                ))
                                break

                # Track B white-out patch check (abnormally smooth zero-noise pure white box interrupting textured page)
                if not p.is_pdf or not p.has_vector_text:
                    pure_white = np.where(p.gray >= 253, 255, 0).astype(np.uint8)
                    # Subtract exterior margins and check crisp rectangular blocks near content
                    lap = cv2.Laplacian(p.gray, cv2.CV_32F)
                    bg_noise = float(np.std(lap[p.binary == 0])) if np.any(p.binary == 0) else 0.0
                    if bg_noise > 2.5:
                        # Look for sizeable rectangles with near-zero local variance inside noisy scan
                        zero_noise = np.where((np.abs(lap) < 0.4) & (pure_white > 0), 255, 0).astype(np.uint8)
                        zero_clean = cv2.morphologyEx(zero_noise, cv2.MORPH_OPEN, np.ones((15, 35), dtype=np.uint8))
                        z_cnts, _ = cv2.findContours(zero_clean, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
                        for zc in z_cnts:
                            zx, zy, zw, zh = cv2.boundingRect(zc)
                            if 35 <= zw <= w_img * 0.55 and 16 <= zh <= h_img * 0.25 and zx > 20 and zy > 20:
                                whiteout_count += 1
                                anomalies.append(make_anomaly(
                                    page=p.page_num, bbox=[float(zx), float(zy), float(zx + zw), float(zy + zh)],
                                    module="Text Layout", metric="Z-Order Occlusion & White-Out Detection",
                                    observed=f"Flat white patch {zw}×{zh} px",
                                    baseline=f"Background noise σ={bg_noise:.2f}",
                                    confidence=89.0,
                                    detail=f"Zero-noise pure white rectangular patch ({zw}×{zh} px) on textured scan background",
                                    severity="High",
                                ))
                                if whiteout_count >= 5:
                                    break

        lm_med = float(np.median(left_margins)) if left_margins else 0.0
        rm_med = float(np.median(right_margins)) if right_margins else 0.0
        tm_med = float(np.median(top_margins)) if top_margins else 0.0
        bm_med = float(np.median(bottom_margins)) if bottom_margins else 0.0

        wo_status = "Anomaly Detected" if whiteout_count > 0 else "Normal"
        ht_status = "Anomaly Detected" if hidden_text_count > 0 else "Normal"
        tb_status = "Warning" if any(a["metric"] == "Table Cell & Column Alignment Integrity" for a in anomalies) else "Normal"

        metrics = [
            make_metric("Document Grid & Margin Geometry", f"L:{lm_med:.0f} R:{rm_med:.0f} T:{tm_med:.0f} B:{bm_med:.0f} px", "Page margin envelope", "Normal", 89.0),
            make_metric("Z-Order Occlusion & White-Out Detection", f"{whiteout_count} occlusion(s) detected", "0 white-out masks", wo_status, 95.0 if whiteout_count else 91.0),
            make_metric("Hidden / Off-Canvas / Zero-Size Text", f"{hidden_text_count} hidden span(s)", "0 hidden/invisible spans", ht_status, 94.0 if hidden_text_count else 92.0),
            make_metric("Table Cell & Column Alignment Integrity", f"{table_lines_detected} grid line(s) | IQR {table_jitter_px:.1f} px", "Uniform row/column grid", tb_status, 86.0),
        ]

        track = ctx.primary_track
        return ModuleExaminationResult(
            module_key=self.MODULE_KEY,
            module_title=self.TITLE,
            track_used=track,
            status="Anomaly Detected" if any(a["severity"] == "High" for a in anomalies) else ("Warning" if anomalies else "Normal"),
            confidence=92.0 if ctx.is_pdf else 86.0,
            metrics=metrics,
            anomalies=anomalies[:25],
            summary=f"Layout checked ({track}): {whiteout_count} white-out occlusion(s), {hidden_text_count} hidden/off-canvas text anomalies.",
        )
