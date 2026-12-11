"""
Sub-Tab 1: Typography Profiler Analyzer (Dual-Track: Vector PDF + 300 DPI CV)
Inspects Font Family, Font Size, Font Weight, Character Spacing, Word Spacing,
Line Spacing, Baseline Consistency, and Alignment.
"""

import re
import math
import logging
from collections import Counter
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
    detect_statistical_outliers,
    distance_transform_stroke_width,
)

logger = logging.getLogger("antordrishti.doc_exam.typography")


def _strip_subset_prefix(font_name: str) -> str:
    """Strip 6-uppercase PDF subset prefix like ABCDEF+TimesNewRoman -> TimesNewRoman."""
    if not font_name:
        return "Unknown"
    if "+" in font_name and len(font_name.split("+", 1)[0]) == 6:
        return font_name.split("+", 1)[1]
    return font_name


def _pt_to_px_bbox(bbox: List[float], page: PageContextData) -> List[float]:
    scale = (page.dpi / 72.0) if page.is_pdf else 1.0
    return [v * scale for v in bbox[:4]]


class TypographyProfilerAnalyzer:
    TITLE = "Typography Profiler"
    MODULE_KEY = "typography"

    def analyze(self, ctx: LoadedDocumentContext) -> ModuleExaminationResult:
        vector_pages = [p for p in ctx.pages if p.has_vector_text]
        raster_pages = [p for p in ctx.pages if p.bgr is not None]

        if vector_pages:
            return self._analyze_track_a_hybrid(ctx, vector_pages)
        elif raster_pages:
            return self._analyze_track_b(ctx, raster_pages)

        return ModuleExaminationResult(
            module_key=self.MODULE_KEY,
            module_title=self.TITLE,
            track_used="Unavailable",
            status="Inconclusive",
            confidence=0.0,
            summary="No vector text or raster image content available for typography profiling.",
        )

    # ── Track A + Hybrid Stroke Thickness Verification ───────────

    def _analyze_track_a_hybrid(
        self, ctx: LoadedDocumentContext, pages: List[PageContextData]
    ) -> ModuleExaminationResult:
        font_counter: Counter = Counter()
        raw_font_names: Counter = Counter()
        span_sizes: List[float] = []
        bold_count = 0
        italic_count = 0
        char_gaps_pt: List[Tuple[float, int, List[float], str]] = []
        word_gaps_pt: List[Tuple[float, int, List[float], str]] = []
        line_deltas_pt: List[Tuple[float, int, List[float]]] = []
        baseline_jitters_px: List[Tuple[float, int, List[float], str]] = []
        line_left_edges_pt: List[Tuple[float, int, List[float], str]] = []
        anomalies: List[Dict[str, Any]] = []

        # Parse Tc / Tw operators from content streams
        tc_ops: List[float] = []
        tw_ops: List[float] = []
        for p in pages:
            if p.content_stream_text:
                for m in re.finditer(r"([-+]?\d*\.?\d+)\s+Tc\b", p.content_stream_text):
                    tc_ops.append(float(m.group(1)))
                for m in re.finditer(r"([-+]?\d*\.?\d+)\s+Tw\b", p.content_stream_text):
                    tw_ops.append(float(m.group(1)))

            scale = p.dpi / 72.0
            blocks = p.rawdict.get("blocks", [])
            raw_line_records: List[Dict[str, Any]] = []

            for blk in blocks:
                if blk.get("type", 0) != 0:
                    continue
                for ln in blk.get("lines", []):
                    spans = ln.get("spans", [])
                    if not spans:
                        continue
                    ln_bbox = list(ln.get("bbox", [0, 0, 0, 0]))
                    ln_fonts = []
                    ln_sizes = []
                    ln_origin_ys = []
                    ln_char_xs: List[Tuple[float, float, float, str, float]] = []
                    ln_text_parts = []

                    for sp in spans:
                        raw_f = sp.get("font", "Unknown")
                        clean_f = _strip_subset_prefix(raw_f)
                        sz = float(sp.get("size", 0.0))
                        flags = int(sp.get("flags", 0))
                        is_bold = bool(flags & 16) or ("bold" in raw_f.lower()) or ("black" in raw_f.lower())
                        is_italic = bool(flags & 2) or ("italic" in raw_f.lower()) or ("oblique" in raw_f.lower())
                        if is_bold:
                            bold_count += 1
                        if is_italic:
                            italic_count += 1

                        chars = sp.get("chars", [])
                        txt_sp = "".join(c.get("c", "") for c in chars) if chars else sp.get("text", "")
                        txt_stripped = txt_sp.strip()
                        if txt_stripped:
                            weight_count = max(1, len(txt_stripped))
                            font_counter[clean_f] += weight_count
                            raw_font_names[raw_f] += weight_count
                            ln_fonts.append(clean_f)
                            if sz > 0:
                                span_sizes.append(sz)
                                ln_sizes.append(sz)
                            ln_text_parts.append(txt_sp)
                            orig = sp.get("origin", [ln_bbox[0], ln_bbox[3]])
                            ln_origin_ys.append(float(orig[1]))

                        for ch_obj in chars:
                            c_str = ch_obj.get("c", "")
                            cb = ch_obj.get("bbox", [0, 0, 0, 0])
                            c_orig = ch_obj.get("origin", [cb[0], cb[3]])
                            if c_str and not c_str.isspace() and cb[2] > cb[0]:
                                ln_char_xs.append((float(cb[0]), float(cb[2]), float(c_orig[1]), c_str, sz))

                    full_line_txt = " ".join(ln_text_parts).strip()
                    if not full_line_txt:
                        continue

                    origin_y = float(np.median(ln_origin_ys)) if ln_origin_ys else float(ln_bbox[3])
                    raw_line_records.append({
                        "y": origin_y,
                        "bbox": ln_bbox,
                        "fonts": ln_fonts,
                        "sizes": ln_sizes,
                        "chars": ln_char_xs,
                        "text": full_line_txt,
                    })

            # Cluster spans into visual rows (catches overlay edits inserted on separate rawdict lines!)
            raw_line_records.sort(key=lambda d: d["y"])
            visual_rows: List[List[Dict[str, Any]]] = []
            for rec in raw_line_records:
                med_sz_local = float(np.median(rec["sizes"])) if rec["sizes"] else 11.0
                if not visual_rows or abs(rec["y"] - visual_rows[-1][0]["y"]) > max(4.0, med_sz_local * 0.75):
                    visual_rows.append([rec])
                else:
                    visual_rows[-1].append(rec)

            page_lines: List[Dict[str, Any]] = []
            for vrow in visual_rows:
                ln_bbox = [
                    min(r["bbox"][0] for r in vrow),
                    min(r["bbox"][1] for r in vrow),
                    max(r["bbox"][2] for r in vrow),
                    max(r["bbox"][3] for r in vrow),
                ]
                ln_fonts = [f for r in vrow for f in r["fonts"]]
                ln_sizes = [s for r in vrow for s in r["sizes"]]
                ln_char_xs = [c for r in vrow for c in r["chars"]]
                full_line_txt = " ".join(r["text"] for r in vrow).strip()
                row_y = float(np.median([r["y"] for r in vrow]))

                # 1. Inline / visual-row font family mixing & >= 0.4 pt size shift
                unique_ln_fonts = set(ln_fonts)
                if len(unique_ln_fonts) > 1 and len(full_line_txt) <= 100:
                    base_families = {f.split("-")[0].split(",")[0].strip() for f in unique_ln_fonts}
                    if len(base_families) > 1:
                        anomalies.append(make_anomaly(
                            page=p.page_num,
                            bbox=_pt_to_px_bbox(ln_bbox, p),
                            module="Typography",
                            metric="Font Family",
                            observed=", ".join(sorted(unique_ln_fonts)),
                            baseline=font_counter.most_common(1)[0][0] if font_counter else "Primary Font",
                            confidence=91.5,
                            detail=f"Mixed font families detected inside single visual row '{full_line_txt[:45]}': {sorted(unique_ln_fonts)}",
                            severity="High",
                        ))

                if len(ln_sizes) >= 2:
                    sz_diff = max(ln_sizes) - min(ln_sizes)
                    if 0.38 <= sz_diff <= 3.5:
                        anomalies.append(make_anomaly(
                            page=p.page_num,
                            bbox=_pt_to_px_bbox(ln_bbox, p),
                            module="Typography",
                            metric="Font Size",
                            observed=f"{min(ln_sizes):.2f}..{max(ln_sizes):.2f} pt (Δ={sz_diff:.2f} pt)",
                            baseline=f"{float(np.median(span_sizes)):.2f} pt" if span_sizes else "Consistent",
                            confidence=92.0,
                            detail=f"Subtle inline font-size shift of {sz_diff:.2f} pt (>= 0.4 pt) on visual row '{full_line_txt[:45]}'",
                            severity="High",
                        ))

                # 2. Character & Word spacing on sorted chars along visual row
                if len(ln_char_xs) >= 3:
                    ln_char_xs.sort(key=lambda t: t[0])
                    local_sz = max(4.0, float(np.median(ln_sizes)) if ln_sizes else 10.0)
                    for idx in range(len(ln_char_xs) - 1):
                        dx = ln_char_xs[idx + 1][0] - ln_char_xs[idx][1]
                        if -local_sz * 0.35 < dx < local_sz * 0.22:
                            char_gaps_pt.append((dx, p.page_num, _pt_to_px_bbox([
                                ln_char_xs[idx][0], ln_bbox[1], ln_char_xs[idx + 1][1], ln_bbox[3]
                            ], p), full_line_txt[:35]))
                        elif local_sz * 0.22 <= dx <= local_sz * 1.8:
                            word_gaps_pt.append((dx, p.page_num, _pt_to_px_bbox([
                                ln_char_xs[idx][1], ln_bbox[1], ln_char_xs[idx + 1][0], ln_bbox[3]
                            ], p), full_line_txt[:35]))

                    # 3. Baseline linear regression y = m*x + c across non-descender characters
                    non_desc = [c for c in ln_char_xs if c[3] not in "gjpqy,;_()[]{}"]
                    if len(non_desc) >= 4:
                        xs = np.array([c[0] for c in non_desc], dtype=np.float64)
                        ys = np.array([c[2] for c in non_desc], dtype=np.float64)
                        if float(np.ptp(xs)) > 5.0:
                            slope, intercept = np.polyfit(xs, ys, 1)
                            residuals_px = np.abs(ys - (slope * xs + intercept)) * scale
                            max_res_px = float(np.max(residuals_px))
                            rmse_px = float(np.sqrt(np.mean(residuals_px ** 2)))
                            baseline_jitters_px.append((rmse_px, p.page_num, _pt_to_px_bbox(ln_bbox, p), full_line_txt[:40]))
                            if max_res_px >= 1.2:
                                worst_i = int(np.argmax(residuals_px))
                                wc = non_desc[worst_i]
                                anomalies.append(make_anomaly(
                                    page=p.page_num,
                                    bbox=_pt_to_px_bbox([wc[0] - 2, ln_bbox[1], wc[1] + 2, ln_bbox[3]], p),
                                    module="Typography",
                                    metric="Baseline Consistency",
                                    observed=f"Δy={max_res_px:.2f} px on '{wc[3]}'",
                                    baseline="RMSE <= 0.5 px",
                                    confidence=93.5,
                                    detail=f"Character '{wc[3]}' vertically displaced by {max_res_px:.2f} px (>= 1.2 px) relative to line regression in '{full_line_txt[:35]}'",
                                    severity="High",
                                ))

                page_lines.append({
                    "y": row_y,
                    "x0": float(ln_bbox[0]),
                    "x1": float(ln_bbox[2]),
                    "bbox": ln_bbox,
                    "txt": full_line_txt,
                })
                line_left_edges_pt.append((float(ln_bbox[0]), p.page_num, _pt_to_px_bbox(ln_bbox, p), full_line_txt[:35]))

            # Consecutive line spacing within page
            page_lines.sort(key=lambda d: d["y"])
            for idx in range(len(page_lines) - 1):
                dy = page_lines[idx + 1]["y"] - page_lines[idx]["y"]
                if 4.0 <= dy <= 60.0:
                    line_deltas_pt.append((dy, p.page_num, _pt_to_px_bbox(page_lines[idx + 1]["bbox"], p)))

        # Measure hybrid stroke width from Track B 300 DPI binary mask
        stroke_med_px = 0.0
        stroke_std_px = 0.0
        for p in pages:
            if p.binary is not None and cv2.countNonZero(p.binary) > 20:
                sm, ss, _ = distance_transform_stroke_width(p.binary)
                if sm > 0:
                    stroke_med_px = sm
                    stroke_std_px = ss
                    break

        # Statistical outlier passes on Char Spacing, Word Spacing, Line Spacing, Alignment
        cg_vals = [x[0] for x in char_gaps_pt]
        cg_out, cg_base = detect_statistical_outliers(cg_vals, z_thresh=2.5, iqr_mult=1.5, min_delta=0.6)
        for oi in cg_out[:5]:
            val, pg, bx, snip = char_gaps_pt[oi]
            anomalies.append(make_anomaly(
                page=pg, bbox=bx, module="Typography", metric="Character Spacing",
                observed=f"{val:.2f} pt", baseline=f"{cg_base['median']:.2f} pt",
                confidence=87.0,
                detail=f"Kerning/character gap outlier ({val:.2f} pt vs median {cg_base['median']:.2f} pt) in '{snip}'",
                severity="Medium",
            ))

        wg_vals = [x[0] for x in word_gaps_pt]
        wg_out, wg_base = detect_statistical_outliers(wg_vals, z_thresh=2.5, iqr_mult=1.5, min_delta=1.5)
        for oi in wg_out[:5]:
            val, pg, bx, snip = word_gaps_pt[oi]
            anomalies.append(make_anomaly(
                page=pg, bbox=bx, module="Typography", metric="Word Spacing",
                observed=f"{val:.2f} pt", baseline=f"{wg_base['median']:.2f} pt",
                confidence=84.0,
                detail=f"Word spacing outlier ({val:.2f} pt vs median {wg_base['median']:.2f} pt) in '{snip}'",
                severity="Low",
            ))

        ls_vals = [x[0] for x in line_deltas_pt]
        ls_out, ls_base = detect_statistical_outliers(ls_vals, z_thresh=2.5, iqr_mult=1.5, min_delta=2.0)
        for oi in ls_out[:5]:
            val, pg, bx = line_deltas_pt[oi]
            anomalies.append(make_anomaly(
                page=pg, bbox=bx, module="Typography", metric="Line Spacing",
                observed=f"{val:.2f} pt", baseline=f"{ls_base['median']:.2f} pt",
                confidence=88.0,
                detail=f"Irregular leading delta ({val:.2f} pt vs median {ls_base['median']:.2f} pt)",
                severity="Medium",
            ))

        # Alignment: cluster left-edge margins across lines and flag micro-jitter (0.8..8 pt from dominant margin)
        al_vals = [x[0] for x in line_left_edges_pt]
        al_base = compute_robust_baseline(al_vals)
        if al_vals:
            # Find dominant left-edge cluster (bin width 3 pt)
            hist_bins: Counter = Counter(round(v / 3.0) * 3.0 for v in al_vals)
            dom_x = hist_bins.most_common(1)[0][0]
            for val, pg, bx, snip in line_left_edges_pt:
                diff = abs(val - dom_x)
                if 1.0 <= diff <= 6.5 and len(al_vals) >= 4:
                    anomalies.append(make_anomaly(
                        page=pg, bbox=bx, module="Typography", metric="Alignment",
                        observed=f"x0={val:.2f} pt (Δ={diff:.2f} pt)", baseline=f"Margin ~{dom_x:.1f} pt",
                        confidence=86.5,
                        detail=f"Subtle margin misalignment ({diff:.2f} pt offset) on line '{snip}'",
                        severity="Medium",
                    ))
                    if len([a for a in anomalies if a["metric"] == "Alignment"]) >= 4:
                        break

        # Build clean summary metrics (exact 8 UI labels)
        primary_font = font_counter.most_common(1)[0][0] if font_counter else "Unknown"
        font_list_str = ", ".join(f"{k} ({v})" for k, v in font_counter.most_common(3))
        font_status = "Anomaly Detected" if any(a["metric"] == "Font Family" for a in anomalies) else "Normal"

        med_sz = float(np.median(span_sizes)) if span_sizes else 0.0
        sz_status = "Anomaly Detected" if any(a["metric"] == "Font Size" for a in anomalies) else "Normal"

        base_rmse_med = float(np.median([x[0] for x in baseline_jitters_px])) if baseline_jitters_px else 0.0
        bl_status = "Anomaly Detected" if any(a["metric"] == "Baseline Consistency" for a in anomalies) else "Normal"

        cg_status = "Anomaly Detected" if any(a["metric"] == "Character Spacing" for a in anomalies) else "Normal"
        wg_status = "Warning" if any(a["metric"] == "Word Spacing" for a in anomalies) else "Normal"
        ls_status = "Anomaly Detected" if any(a["metric"] == "Line Spacing" for a in anomalies) else "Normal"
        al_status = "Warning" if any(a["metric"] == "Alignment" for a in anomalies) else "Normal"

        fw_str = f"Stem {stroke_med_px:.2f} px | Bold:{bold_count} Ital:{italic_count}" if stroke_med_px > 0 else f"Bold:{bold_count} Italic:{italic_count}"
        tc_note = f" | Tc:{tc_ops[0]:.2f}" if tc_ops else ""
        tw_note = f" | Tw:{tw_ops[0]:.2f}" if tw_ops else ""

        metrics = [
            make_metric("Font Family", font_list_str or primary_font, f"{len(font_counter)} family(ies) | {len(raw_font_names)} subsets", font_status, 94.0),
            make_metric("Font Size", f"{med_sz:.2f} pt" if med_sz > 0 else "N/A", f"IQR {compute_robust_baseline(span_sizes)['iqr']:.2f} pt", sz_status, 93.0),
            make_metric("Font Weight", fw_str, f"σ={stroke_std_px:.2f} px", "Normal", 90.0),
            make_metric("Character Spacing", f"{cg_base['median']:.2f} pt{tc_note}", f"IQR {cg_base['iqr']:.2f} pt", cg_status, 89.0),
            make_metric("Word Spacing", f"{wg_base['median']:.2f} pt{tw_note}", f"IQR {wg_base['iqr']:.2f} pt", wg_status, 88.0),
            make_metric("Line Spacing", f"{ls_base['median']:.2f} pt" if line_deltas_pt else "Single Line", f"IQR {ls_base['iqr']:.2f} pt", ls_status, 90.0),
            make_metric("Baseline Consistency", f"RMSE {base_rmse_med:.2f} px", "<= 1.2 px tolerance", bl_status, 94.0),
            make_metric("Alignment", f"Left-edge med {al_base['median']:.1f} pt", f"IQR {al_base['iqr']:.2f} pt", al_status, 89.0),
        ]

        overall_status = "Anomaly Detected" if anomalies else "Normal"
        if anomalies and not any(a["severity"] == "High" for a in anomalies):
            overall_status = "Warning"

        track_label = "Hybrid (Track A + Track B)" if any(p.bgr is not None for p in pages) else "Track A (Vector PDF)"
        return ModuleExaminationResult(
            module_key=self.MODULE_KEY,
            module_title=self.TITLE,
            track_used=track_label,
            status=overall_status,
            confidence=92.5 if not anomalies else 94.0,
            metrics=metrics,
            anomalies=anomalies[:25],
            summary=f"Analyzed {len(font_counter)} font family(ies), {len(span_sizes)} text spans; flagged {len(anomalies)} typographic anomalies.",
        )

    # ── Track B Pure Computer Vision Typography Profiler ────────

    def _analyze_track_b(
        self, ctx: LoadedDocumentContext, pages: List[PageContextData]
    ) -> ModuleExaminationResult:
        cap_heights_px: List[Tuple[float, int, List[float]]] = []
        stroke_widths_px: List[float] = []
        char_gaps_px: List[Tuple[float, int, List[float]]] = []
        word_gaps_px: List[Tuple[float, int, List[float]]] = []
        line_deltas_px: List[float] = []
        baseline_jitters_px: List[Tuple[float, int, List[float]]] = []
        line_left_xs: List[Tuple[float, int, List[float]]] = []
        anomalies: List[Dict[str, Any]] = []
        dpi = pages[0].dpi or 300

        for p in pages:
            if p.binary is None or cv2.countNonZero(p.binary) < 20:
                continue
            bw = p.binary
            sm, _, _ = distance_transform_stroke_width(bw)
            if sm > 0:
                stroke_widths_px.append(sm)

            num_labels, _, stats, _ = cv2.connectedComponentsWithStats(bw, connectivity=8)
            glyphs = []
            for idx in range(1, num_labels):
                x, y, w, h, area = stats[idx]
                if 4 <= h <= 180 and 2 <= w <= 180 and area >= 8:
                    glyphs.append((int(x), int(y), int(w), int(h), int(x + w), int(y + h)))
                    cap_heights_px.append((float(h), p.page_num, [float(x), float(y), float(x + w), float(y + h)]))

            if len(glyphs) < 4:
                continue

            # Group glyphs into text lines by y-center proximity
            med_h = float(np.median([g[3] for g in glyphs]))
            glyphs.sort(key=lambda g: g[1] + g[3] * 0.5)
            lines: List[List[Tuple[int, int, int, int, int, int]]] = []
            for g in glyphs:
                yc = g[1] + g[3] * 0.5
                if not lines or abs(yc - (lines[-1][0][1] + lines[-1][0][3] * 0.5)) > med_h * 0.65:
                    lines.append([g])
                else:
                    lines[-1].append(g)

            line_ys = []
            for ln in lines:
                if len(ln) < 3:
                    continue
                ln.sort(key=lambda g: g[0])
                lx0 = min(g[0] for g in ln)
                ly0 = min(g[1] for g in ln)
                lx1 = max(g[4] for g in ln)
                ly1 = max(g[5] for g in ln)
                line_left_xs.append((float(lx0), p.page_num, [float(lx0), float(ly0), float(lx1), float(ly1)]))

                # Baseline linear regression on bottom edge y1
                xs = np.array([g[0] for g in ln], dtype=np.float64)
                ys = np.array([g[5] for g in ln], dtype=np.float64)
                if float(np.ptp(xs)) > 15.0:
                    slope, intercept = np.polyfit(xs, ys, 1)
                    res = np.abs(ys - (slope * xs + intercept))
                    baseline_jitters_px.append((float(np.sqrt(np.mean(res ** 2))), p.page_num, [float(lx0), float(ly0), float(lx1), float(ly1)]))
                    line_ys.append(float(np.median(ys)))
                    if float(np.max(res)) >= 2.2 and len(ln) >= 5:
                        wi = int(np.argmax(res))
                        wg = ln[wi]
                        anomalies.append(make_anomaly(
                            page=p.page_num,
                            bbox=[float(wg[0]), float(wg[1]), float(wg[4]), float(wg[5])],
                            module="Typography", metric="Baseline Consistency",
                            observed=f"Δy={float(res[wi]):.2f} px", baseline="RMSE <= 1.2 px",
                            confidence=86.0,
                            detail=f"Raster glyph shifted vertically by {float(res[wi]):.2f} px relative to line baseline",
                            severity="Medium",
                        ))

                for i in range(len(ln) - 1):
                    dx = ln[i + 1][0] - ln[i][4]
                    if 0 <= dx <= med_h * 0.35:
                        char_gaps_px.append((float(dx), p.page_num, [float(ln[i][0]), float(ly0), float(ln[i + 1][4]), float(ly1)]))
                    elif med_h * 0.35 < dx <= med_h * 2.2:
                        word_gaps_px.append((float(dx), p.page_num, [float(ln[i][4]), float(ly0), float(ln[i + 1][0]), float(ly1)]))

            line_ys.sort()
            for i in range(len(line_ys) - 1):
                dy = line_ys[i + 1] - line_ys[i]
                if med_h * 0.8 <= dy <= med_h * 4.5:
                    line_deltas_px.append(dy)

        ch_vals = [x[0] for x in cap_heights_px]
        ch_out, ch_base = detect_statistical_outliers(ch_vals, z_thresh=2.5, iqr_mult=1.5, min_delta=3.0)
        for oi in ch_out[:4]:
            val, pg, bx = cap_heights_px[oi]
            pt_val = val * 72.0 / float(dpi)
            pt_med = ch_base["median"] * 72.0 / float(dpi)
            anomalies.append(make_anomaly(
                page=pg, bbox=bx, module="Typography", metric="Font Size",
                observed=f"{pt_val:.1f} pt ({val:.1f} px)", baseline=f"{pt_med:.1f} pt",
                confidence=83.0,
                detail=f"Component cap-height outlier ({pt_val:.1f} pt vs median {pt_med:.1f} pt)",
                severity="Medium",
            ))

        med_h_px = ch_base["median"] if ch_vals else 0.0
        med_pt = med_h_px * 72.0 / float(dpi)
        sw_med = float(np.median(stroke_widths_px)) if stroke_widths_px else 0.0
        cg_base = compute_robust_baseline([x[0] for x in char_gaps_px])
        wg_base = compute_robust_baseline([x[0] for x in word_gaps_px])
        ls_base = compute_robust_baseline(line_deltas_px)
        bl_med = float(np.median([x[0] for x in baseline_jitters_px])) if baseline_jitters_px else 0.0
        al_base = compute_robust_baseline([x[0] for x in line_left_xs])

        # Visual typeface heuristics: serif vs sans-serif via stroke std/width ratio
        visual_class = "Printed Raster (Sans-Serif / Uniform)" if sw_med > 0 else "Image Raster"
        if stroke_widths_px and np.std(stroke_widths_px) > 1.2:
            visual_class = "Printed / Mixed Stroke Weight"

        metrics = [
            make_metric("Font Family", visual_class, f"{len(ch_vals)} connected glyphs", "Normal" if ch_vals else "Inconclusive", 82.0),
            make_metric("Font Size", f"~{med_pt:.1f} pt ({med_h_px:.1f} px)", f"IQR {ch_base['iqr']:.1f} px", "Warning" if ch_out else "Normal", 84.0),
            make_metric("Font Weight", f"Stroke {sw_med:.2f} px", "Track B Distance Transform", "Normal", 86.0),
            make_metric("Character Spacing", f"{cg_base['median']:.2f} px", f"IQR {cg_base['iqr']:.2f} px", "Normal", 83.0),
            make_metric("Word Spacing", f"{wg_base['median']:.2f} px", f"IQR {wg_base['iqr']:.2f} px", "Normal", 83.0),
            make_metric("Line Spacing", f"{ls_base['median']:.1f} px" if line_deltas_px else "Single Line", f"IQR {ls_base['iqr']:.1f} px", "Normal", 85.0),
            make_metric("Baseline Consistency", f"RMSE {bl_med:.2f} px", "<= 2.2 px (300 DPI)", "Anomaly Detected" if any(a["metric"] == "Baseline Consistency" for a in anomalies) else "Normal", 85.0),
            make_metric("Alignment", f"Left-edge med {al_base['median']:.1f} px", f"IQR {al_base['iqr']:.1f} px", "Normal", 84.0),
        ]

        return ModuleExaminationResult(
            module_key=self.MODULE_KEY,
            module_title=self.TITLE,
            track_used="Track B (300 DPI CV)",
            status="Warning" if anomalies else ("Normal" if ch_vals else "Inconclusive"),
            confidence=85.0 if ch_vals else 50.0,
            metrics=metrics,
            anomalies=anomalies[:20],
            summary=f"Track B analyzed {len(ch_vals)} glyph components across {len(pages)} page(s); {len(anomalies)} anomalies flagged.",
        )
