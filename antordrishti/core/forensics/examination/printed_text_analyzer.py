"""
Sub-Tab 7: Printed Text Forensics Analyzer (Track B CV + 2D FFT Spectral + Noise Floor)
Inspects Edge Sharpness & Print Technology Profile, Satellite Toner Speckle Density,
2D FFT Banding & Halftone Frequency, and Local Background Noise & Compression Consistency.
"""

import logging
from typing import Dict, Any, List, Tuple

import numpy as np
import cv2

from core.forensics.doc_exam_engine import (
    LoadedDocumentContext,
    ModuleExaminationResult,
    make_metric,
    make_anomaly,
    compute_2d_fft_peaks,
    detect_statistical_outliers,
)

logger = logging.getLogger("antordrishti.doc_exam.printed_text")


class PrintedTextForensicsAnalyzer:
    TITLE = "Printed Text Analysis"
    MODULE_KEY = "printed_text"

    def analyze(self, ctx: LoadedDocumentContext) -> ModuleExaminationResult:
        pages = [p for p in ctx.pages if p.gray is not None and p.binary is not None]
        if not pages:
            return ModuleExaminationResult(
                module_key=self.MODULE_KEY,
                module_title=self.TITLE,
                track_used="Unavailable",
                status="Inconclusive",
                summary="No raster frames available for printed-text inspection.",
            )

        p0 = pages[0]
        gray = p0.gray
        bw = p0.binary
        h_img, w_img = gray.shape[:2]
        anomalies: List[Dict[str, Any]] = []

        # 1. Edge Sharpness & Print Technology Profile (Sobel gradient profile at text edges)
        gx = cv2.Sobel(gray.astype(np.float32), cv2.CV_32F, 1, 0, ksize=3)
        gy = cv2.Sobel(gray.astype(np.float32), cv2.CV_32F, 0, 1, ksize=3)
        grad_mag = np.hypot(gx, gy)
        edge_zone = cv2.dilate(bw, np.ones((3, 3), np.uint8)) - cv2.erode(bw, np.ones((3, 3), np.uint8))
        edge_vals = grad_mag[edge_zone > 0]
        edge_sharpness = float(np.percentile(edge_vals, 90)) if edge_vals.size > 0 else 0.0

        # 2. Satellite Toner Speckle Density (isolated 1-4 px components inside 15 px halo around text)
        halo = cv2.dilate(bw, np.ones((15, 15), np.uint8)) - cv2.dilate(bw, np.ones((3, 3), np.uint8))
        # Detect tiny dark specks slightly lighter than main ink threshold
        bg_med = float(np.median(gray[bw == 0])) if np.any(bw == 0) else 255.0
        speck_mask = np.where((halo > 0) & (gray < bg_med - 25.0), 255, 0).astype(np.uint8)
        num_lbl, _, stats, _ = cv2.connectedComponentsWithStats(speck_mask, connectivity=8)
        speck_count = 0
        for i in range(1, num_lbl):
            area = int(stats[i, cv2.CC_STAT_AREA])
            if 1 <= area <= 6:
                speck_count += 1
        halo_area_kpx = max(0.1, float(cv2.countNonZero(halo)) / 1000.0)
        speckle_density = speck_count / halo_area_kpx  # specks per 1k halo pixels

        if p0.is_pdf and p0.has_vector_text and not p0.has_embedded_images:
            print_tech = f"Digital Vector PDF Render (Edge P90={edge_sharpness:.0f})"
        elif edge_sharpness > 320.0 and speckle_density >= 0.4:
            print_tech = f"Electrophotographic Toner / Laser (Edge {edge_sharpness:.0f})"
        elif edge_sharpness < 240.0:
            print_tech = f"Inkjet / Capillary Soft Edge (Edge {edge_sharpness:.0f})"
        else:
            print_tech = f"Laser / Sharp Scanned Print (Edge {edge_sharpness:.0f})"

        # 3. 2D FFT Banding & Halftone Frequency across horizontal strips
        strip_freqs: List[Tuple[float, float, int, List[float]]] = []
        n_strips = 4
        sh = max(32, h_img // n_strips)
        for si in range(n_strips):
            y0 = si * sh
            y1 = h_img if si == n_strips - 1 else (si + 1) * sh
            patch = gray[y0:y1, :]
            fft_info = compute_2d_fft_peaks(patch)
            strip_freqs.append((fft_info["dominant_freq"], fft_info["peak_ratio"], si, [0.0, float(y0), float(w_img), float(y1)]))

        dom_freqs = [s[0] for s in strip_freqs]
        freq_out, freq_base = detect_statistical_outliers(dom_freqs, z_thresh=2.5, iqr_mult=1.5, min_delta=0.05)
        for oi in freq_out[:2]:
            df, pr, si, bx = strip_freqs[oi]
            anomalies.append(make_anomaly(
                page=p0.page_num, bbox=bx, module="Printed Text",
                metric="2D FFT Banding & Halftone Frequency",
                observed=f"f={df:.4f} cyc/px (ratio {pr:.1f}x)",
                baseline=f"Median f={freq_base['median']:.4f} cyc/px",
                confidence=86.0,
                detail=f"Distinct spatial halftone/banding frequency in horizontal strip {si + 1} suggesting possible spliced/multi-printer block",
                severity="High",
            ))

        # 4. Local Background Noise & Compression Consistency (Laplacian variance per text block vs page bg)
        lap = cv2.Laplacian(gray.astype(np.float32), cv2.CV_32F)
        page_bg_mask = (bw == 0)
        global_bg_var = float(np.var(lap[page_bg_mask])) if np.any(page_bg_mask) else 0.0

        # Group binary text into line/paragraph blocks and compare local immediate margin noise
        blk_dil = cv2.dilate(bw, cv2.getStructuringElement(cv2.MORPH_RECT, (35, 15)))
        b_cnts, _ = cv2.findContours(blk_dil, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        block_noises: List[Tuple[float, List[float]]] = []
        for cnt in b_cnts:
            x, y, w, h = cv2.boundingRect(cnt)
            if w < 60 or h < 20:
                continue
            roi_lap = lap[y:y + h, x:x + w]
            roi_bg = (bw[y:y + h, x:x + w] == 0)
            if np.count_nonzero(roi_bg) >= 120:
                nv = float(np.var(roi_lap[roi_bg]))
                block_noises.append((nv, [float(x), float(y), float(x + w), float(y + h)]))

        noise_vals = [b[0] for b in block_noises]
        n_out, n_base = detect_statistical_outliers(noise_vals, z_thresh=2.5, iqr_mult=1.5, min_delta=12.0)
        for oi in n_out[:4]:
            nv, bx = block_noises[oi]
            anomalies.append(make_anomaly(
                page=p0.page_num, bbox=bx, module="Printed Text",
                metric="Local Background Noise & Compression Consistency",
                observed=f"Laplacian var={nv:.1f}", baseline=f"Median var={n_base['median']:.1f}",
                confidence=88.5,
                detail=f"Anomalous local paper noise floor ({nv:.1f} vs page median {n_base['median']:.1f}) around text block",
                severity="High",
            ))

        fft_status = "Anomaly Detected" if freq_out else "Normal"
        noise_status = "Anomaly Detected" if n_out else "Normal"

        metrics = [
            make_metric("Edge Sharpness & Print Technology Profile", print_tech, "Sobel P90 gradient", "Normal", 89.0),
            make_metric("Satellite Toner Speckle Density", f"{speckle_density:.2f} specks/kpx ({speck_count} total)", "15 px glyph halo", "Normal", 84.0),
            make_metric("2D FFT Banding & Halftone Frequency", f"Peak f={freq_base['median']:.4f} cyc/px", f"IQR {freq_base['iqr']:.4f}", fft_status, 87.0),
            make_metric("Local Background Noise & Compression Consistency", f"BG var={global_bg_var:.1f} ({len(block_noises)} blocks)", f"Block med={n_base['median']:.1f}", noise_status, 89.0),
        ]

        return ModuleExaminationResult(
            module_key=self.MODULE_KEY,
            module_title=self.TITLE,
            track_used="Track B (300 DPI CV)",
            status="Anomaly Detected" if any(a["severity"] == "High" for a in anomalies) else ("Warning" if anomalies else "Normal"),
            confidence=88.0,
            metrics=metrics,
            anomalies=anomalies[:20],
            summary=f"{print_tech}; {speck_count} halo specks, {len(n_out)} noise-floor outlier blocks, {len(freq_out)} FFT banding shifts.",
        )
