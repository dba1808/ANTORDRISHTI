"""
Antordrishti — Professional Startup Splash Screen
Two-act 60fps animated splash:
  Act 1: Live forensic investigation motion sequence (document scan beam,
         gliding inspection lens, detection brackets, spectral telemetry).
  Act 2: Apple-style reveal of the official Antordrishti company logo and title.
"""

import os
import math
from typing import Optional, cast
from PyQt5.QtWidgets import QSplashScreen, QApplication
from PyQt5.QtCore import (
    Qt, QTimer, QPropertyAnimation, QEasingCurve,
    pyqtProperty, QPointF, QRectF
)
from PyQt5.QtGui import (
    QPainter, QColor, QFont, QLinearGradient, QRadialGradient,
    QPen, QFontMetrics, QPixmap, QCloseEvent, QPainterPath
)


class AntordrishtiSplash(QSplashScreen):
    """Two-act animated splash screen: forensic research sequence -> company logo reveal."""

    _TITLE_BENGALI = "অন্তর্দৃষ্টি"
    _TITLE = "ANTORDRISHTI"
    _SUBTITLE = "DIGITAL DOCUMENT FORENSIC & AUTHENTICITY SUITE"
    _VERSION = "v1.0.0  •  FORENSIC WORKSTATION"

    def __init__(self):
        pixmap = QPixmap(680, 460)
        pixmap.fill(QColor("#FFFFFF"))
        super().__init__(
            pixmap,
            Qt.WindowFlags(
                cast(int, Qt.WindowType.WindowStaysOnTopHint)
                | cast(int, Qt.WindowType.FramelessWindowHint)
                | cast(int, Qt.WindowType.SplashScreen)
            ),
        )
        self.setFixedSize(680, 460)
        self._center_on_screen()

        # Load generated company logo
        logo_path = os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            "assets", "icons", "antordrishti_logo.png",
        )
        self._logo_pixmap = QPixmap(logo_path) if os.path.isfile(logo_path) else QPixmap()

        # Animation state
        self._progress = 0.0
        self._target_progress = 0.0
        self._t = 0.0
        self._hue_offset = 0.0
        self._opacity = 1.0
        self._status_text = "Starting Antordrishti workstation..."
        self._init_done = False
        self._finished_triggered = False

        # Timers
        self._frame_timer = QTimer(self)
        self._frame_timer.setInterval(16)  # ~60fps
        self._frame_timer.timeout.connect(self._tick)

        self._elapsed = 0
        self._duration_ms = 4400  # Act 1 (~2.4s) + Act 2 (~2.0s)
        self._done_callback = None
        self._hue_anim: Optional[QPropertyAnimation] = None

    def _center_on_screen(self) -> None:
        """Center the splash window on the primary display."""
        screen = QApplication.primaryScreen()
        if screen is not None:
            geo = screen.availableGeometry()
            x = geo.x() + (geo.width() - self.width()) // 2
            y = geo.y() + (geo.height() - self.height()) // 2
            self.move(x, y)

    # ── Animated properties ────────────────────────────────────

    def _get_progress(self) -> float:
        return self._progress

    def _set_progress(self, val: float) -> None:
        self._progress = val
        self.update()

    progress = pyqtProperty(float, fget=_get_progress, fset=_set_progress)

    def _get_hue_offset(self) -> float:
        return self._hue_offset

    def _set_hue_offset(self, val: float) -> None:
        self._hue_offset = val
        self.update()

    hue_offset = pyqtProperty(float, fget=_get_hue_offset, fset=_set_hue_offset)

    # ── Public API (called from main.py) ───────────────────────

    def start(self, done_callback=None) -> None:
        """Show splash and begin two-act animation."""
        self._done_callback = done_callback
        self._elapsed = 0
        self._t = 0.0
        self._init_done = False
        self._finished_triggered = False
        self._center_on_screen()
        self.show()
        self.raise_()
        QApplication.processEvents()

        self._hue_anim = QPropertyAnimation(self, b"hue_offset")
        self._hue_anim.setDuration(self._duration_ms)
        self._hue_anim.setStartValue(0.0)
        self._hue_anim.setEndValue(360.0)
        self._hue_anim.setEasingCurve(cast(QEasingCurve.Type, QEasingCurve.Type.InOutSine))
        self._hue_anim.start()

        self._frame_timer.start()

    def set_progress(self, message: str, value: float) -> None:
        """Update the live initialization status text and target progress (0.0–1.0)."""
        self._status_text = message
        self._target_progress = max(0.0, min(1.0, float(value)))
        if self._target_progress > self._progress:
            self._progress = self._target_progress
        self.repaint()
        QApplication.processEvents()

    def finish(self, widget=None) -> None:
        """Signal that application initialization has completed."""
        self._init_done = True
        self._target_progress = 1.0
        if widget is not None:
            super().finish(widget)

    def _complete_and_close(self) -> None:
        if self._finished_triggered:
            return
        self._finished_triggered = True
        if self._frame_timer.isActive():
            self._frame_timer.stop()
        if self._hue_anim is not None:
            self._hue_anim.stop()
        self.close()
        if self._done_callback:
            cb = self._done_callback
            self._done_callback = None
            cb()

    def _tick(self) -> None:
        """Per-frame update (~60fps)."""
        self._elapsed += 16
        self._t = min(self._elapsed / self._duration_ms, 1.0)

        # Fade out only at the very end once init is done
        if self._t >= 0.92 and self._init_done:
            fade_t = (self._t - 0.92) / 0.08
            self._opacity = max(0.0, 1.0 - fade_t)
        else:
            self._opacity = 1.0

        desired = max(self._t * 0.96, self._target_progress)
        self._progress += (desired - self._progress) * 0.18
        if self._t >= 1.0 and self._init_done:
            self._progress = 1.0

        self.update()

        if self._t >= 1.0 and self._init_done:
            self._complete_and_close()

    def closeEvent(self, a0: Optional[QCloseEvent]) -> None:
        """Ensure all background timers and animations terminate immediately on close."""
        try:
            if hasattr(self, "_frame_timer") and self._frame_timer.isActive():
                self._frame_timer.stop()
            if self._hue_anim is not None:
                self._hue_anim.stop()
        except Exception:
            pass
        if a0 is not None:
            super().closeEvent(a0)

    # ── Act 1: Animated Forensic Investigation Scene ───────────

    def _draw_act1_investigation(self, painter: QPainter, w: int, h: int, alpha: float) -> None:
        """Draw the animated forensic research & document scanning sequence."""
        if alpha <= 0.01:
            return

        # Normalized local timeline p in [0, 1] during Act 1
        p = min(1.0, self._t / 0.56)

        painter.save()
        scale = 0.96 + 0.04 * min(1.0, p * 3.0)
        if self._t > 0.48:
            # Subtle shrink-out during dissolve to Act 2
            scale = 1.0 - 0.06 * ((self._t - 0.48) / 0.12)
        cx, cy = w / 2.0, h * 0.44
        painter.translate(cx, cy)
        painter.scale(scale, scale)
        painter.translate(-cx, -cy)
        painter.setOpacity(self._opacity * alpha)

        # Stage card
        card_w, card_h = 440.0, 230.0
        card_x = (w - card_w) / 2.0
        card_y = cy - card_h / 2.0

        painter.setPen(QPen(QColor("#DCE3E8"), 1))
        painter.setBrush(QColor(255, 255, 255, 240))
        painter.drawRoundedRect(QRectF(card_x, card_y, card_w, card_h), 12, 12)

        # Mini window header bar inside stage card
        painter.setPen(cast(Qt.PenStyle, Qt.PenStyle.NoPen))
        painter.setBrush(QColor("#F8FAFC"))
        painter.drawRoundedRect(QRectF(card_x + 1, card_y + 1, card_w - 2, 28), 11, 11)
        painter.drawRect(QRectF(card_x + 1, card_y + 16, card_w - 2, 13))
        painter.setPen(QPen(QColor("#E2E8F0"), 1))
        painter.drawLine(int(card_x + 1), int(card_y + 29), int(card_x + card_w - 1), int(card_y + 29))

        # Status dots + mini title
        for idx, dc in enumerate(("#229D91", "#1A73B5", "#94A3B8")):
            painter.setPen(cast(Qt.PenStyle, Qt.PenStyle.NoPen))
            painter.setBrush(QColor(dc))
            painter.drawEllipse(QPointF(card_x + 16 + idx * 11, card_y + 15), 3.0, 3.0)

        mini_font = QFont("Segoe UI", 8, cast(int, QFont.Weight.DemiBold))
        painter.setFont(mini_font)
        painter.setPen(QColor("#4A5568"))
        painter.drawText(QPointF(card_x + 54, card_y + 19), "FORENSIC EXAMINATION PIPELINE")

        # ── Left side: Questioned Document Sheet ──
        doc_x = card_x + 26.0
        doc_y = card_y + 44.0
        doc_w = 152.0
        doc_h = 166.0

        painter.setPen(QPen(QColor("#CBD5E1"), 1))
        painter.setBrush(QColor("#FFFFFF"))
        painter.drawRoundedRect(QRectF(doc_x, doc_y, doc_w, doc_h), 5, 5)

        # Document header block & text lines
        painter.setPen(cast(Qt.PenStyle, Qt.PenStyle.NoPen))
        painter.setBrush(QColor("#17212D"))
        painter.drawRoundedRect(QRectF(doc_x + 14, doc_y + 14, 68, 7), 2, 2)
        painter.setBrush(QColor("#CBD5E1"))
        line_widths = (120, 108, 116, 94, 118, 102, 76)
        for li, lw in enumerate(line_widths):
            ly = doc_y + 32 + li * 13
            painter.drawRoundedRect(QRectF(doc_x + 14, ly, lw, 4), 2, 2)

        # Signature & seal motif at bottom of document
        painter.setPen(QPen(QColor("#229D91"), 1.3))
        painter.setBrush(cast(Qt.BrushStyle, Qt.BrushStyle.NoBrush))
        painter.drawEllipse(QPointF(doc_x + 122, doc_y + 140), 13.0, 13.0)
        painter.drawEllipse(QPointF(doc_x + 122, doc_y + 140), 8.5, 8.5)
        sig_path = QPainterPath()
        sig_path.moveTo(doc_x + 16, doc_y + 144)
        sig_path.cubicTo(doc_x + 34, doc_y + 132, doc_x + 52, doc_y + 150, doc_x + 76, doc_y + 138)
        painter.setPen(QPen(QColor("#1A73B5"), 1.6))
        painter.drawPath(sig_path)

        # Animated laser scan beam sweeping vertically over the document
        scan_y = doc_y + 8.0 + (0.5 - 0.5 * math.cos(p * math.pi * 3.0)) * (doc_h - 16.0)
        beam_grad = QLinearGradient(doc_x, scan_y - 14, doc_x, scan_y + 14)
        beam_grad.setColorAt(0.0, QColor(34, 157, 145, 0))
        beam_grad.setColorAt(0.5, QColor(34, 157, 145, 70))
        beam_grad.setColorAt(1.0, QColor(34, 157, 145, 0))
        painter.setPen(cast(Qt.PenStyle, Qt.PenStyle.NoPen))
        painter.setBrush(beam_grad)
        painter.drawRect(QRectF(doc_x + 2, scan_y - 14, doc_w - 4, 28))
        painter.setPen(QPen(QColor("#229D91"), 1.6))
        painter.drawLine(QPointF(doc_x + 2, scan_y), QPointF(doc_x + doc_w - 2, scan_y))

        # Detection highlight boxes appearing as scan progresses
        if p > 0.20:
            painter.setPen(QPen(QColor("#229D91"), 1.2, cast(Qt.PenStyle, Qt.PenStyle.DashLine)))
            painter.setBrush(QColor(34, 157, 145, 22))
            painter.drawRoundedRect(QRectF(doc_x + 10, doc_y + 28, 128, 34), 3, 3)
        if p > 0.45:
            painter.setPen(QPen(QColor("#1A73B5"), 1.2))
            painter.setBrush(QColor(26, 115, 181, 20))
            painter.drawRoundedRect(QRectF(doc_x + 102, doc_y + 123, 40, 34), 4, 4)

        # Gliding forensic magnifying lens orbiting over the document
        lx = doc_x + 76.0 + math.sin(p * math.pi * 2.5) * 38.0
        ly = doc_y + 82.0 + math.cos(p * math.pi * 2.0) * 44.0
        painter.setPen(QPen(QColor("#17212D"), 3.2, cast(Qt.PenStyle, Qt.PenStyle.SolidLine), cast(Qt.PenCapStyle, Qt.PenCapStyle.RoundCap)))
        painter.drawLine(QPointF(lx + 15, ly + 15), QPointF(lx + 27, ly + 27))
        painter.setPen(QPen(QColor("#0F766E"), 2.0))
        painter.setBrush(QColor(232, 245, 244, 145))
        painter.drawEllipse(QPointF(lx, ly), 21.0, 21.0)
        painter.setPen(QPen(QColor("#229D91"), 1.0))
        painter.drawLine(QPointF(lx - 7, ly), QPointF(lx + 7, ly))
        painter.drawLine(QPointF(lx, ly - 7), QPointF(lx, ly + 7))

        # ── Right side: Live Telemetry & Spectral Bars ──
        rx = card_x + 202.0
        ry = card_y + 44.0
        rw = 212.0

        # Telemetry header cards
        metrics = [
            ("INTEGRITY", "SHA-256", p > 0.15),
            ("OCR SCRIPT", "MULTI-LANG", p > 0.35),
            ("ELA & NOISE", "SPECTRAL", p > 0.55),
        ]
        for mi, (k, v, active) in enumerate(metrics):
            my = ry + mi * 34.0
            painter.setPen(QPen(QColor("#B8E2DE" if active else "#E2E8F0"), 1))
            painter.setBrush(QColor("#F0FDFB" if active else "#F8FAFC"))
            painter.drawRoundedRect(QRectF(rx, my, rw, 27), 5, 5)

            painter.setPen(QColor("#64748B"))
            painter.setFont(QFont("Segoe UI", 8, cast(int, QFont.Weight.DemiBold)))
            painter.drawText(QPointF(rx + 10, my + 17), k)

            painter.setPen(QColor("#0F766E" if active else "#94A3B8"))
            painter.setFont(QFont("Consolas", 8, cast(int, QFont.Weight.Bold)))
            painter.drawText(QPointF(rx + 126, my + 17), v)

        # Animated spectral / histogram bars at bottom right
        bar_base_y = ry + 162.0
        painter.setPen(QPen(QColor("#E2E8F0"), 1))
        painter.setBrush(QColor("#F8FAFC"))
        painter.drawRoundedRect(QRectF(rx, ry + 106, rw, 60), 6, 6)

        num_bars = 14
        bw = (rw - 24) / num_bars
        for bi in range(num_bars):
            wave = 0.5 + 0.5 * math.sin(p * math.pi * 6.0 + bi * 0.65)
            bh = 8.0 + wave * 34.0
            bx = rx + 12 + bi * bw
            painter.setPen(cast(Qt.PenStyle, Qt.PenStyle.NoPen))
            painter.setBrush(QColor("#229D91" if bi % 2 == 0 else "#1A73B5"))
            painter.drawRoundedRect(QRectF(bx, bar_base_y - bh, bw - 3.0, bh), 1.5, 1.5)

        painter.restore()

    # ── Act 2: Official Company Logo & Brand Reveal ────────────

    def _draw_act2_logo_reveal(self, painter: QPainter, w: int, h: int, alpha: float) -> None:
        """Draw the official generated Antordrishti company logo and title reveal."""
        if alpha <= 0.01:
            return

        # Local timeline q in [0, 1] during Act 2 (0.52 -> 1.0)
        q = max(0.0, min(1.0, (self._t - 0.52) / 0.42))
        ease = 1.0 - (1.0 - q) ** 3  # smooth Apple-like cubic ease-out

        painter.save()
        painter.setOpacity(self._opacity * alpha)

        # Soft ambient glow behind company logo
        logo_cx, logo_cy = w / 2.0, 128.0
        halo = QRadialGradient(logo_cx, logo_cy, 90.0)
        halo.setColorAt(0.0, QColor(34, 157, 145, 30))
        halo.setColorAt(0.65, QColor(26, 115, 181, 10))
        halo.setColorAt(1.0, QColor(255, 255, 255, 0))
        painter.setPen(cast(Qt.PenStyle, Qt.PenStyle.NoPen))
        painter.setBrush(halo)
        painter.drawEllipse(QPointF(logo_cx, logo_cy), 90.0, 90.0)

        # Official generated company logo with subtle scale-in
        if not self._logo_pixmap.isNull():
            painter.save()
            scale = 0.84 + 0.16 * ease
            painter.translate(logo_cx, logo_cy)
            painter.scale(scale, scale)
            target_size = 128
            scaled = self._logo_pixmap.scaled(
                target_size,
                target_size,
                cast(Qt.AspectRatioMode, Qt.AspectRatioMode.KeepAspectRatio),
                cast(Qt.TransformationMode, Qt.TransformationMode.SmoothTransformation),
            )
            painter.drawPixmap(
                int(-scaled.width() / 2),
                int(-scaled.height() / 2),
                scaled,
            )
            painter.restore()

        # Bengali title: "অন্তর্দৃষ্টি"
        bengali_y = 224.0
        text_p = max(0.0, min(1.0, (q - 0.10) / 0.65))
        if text_p > 0.0:
            painter.setOpacity(self._opacity * alpha * min(1.0, text_p * 1.5))
            bengali_font = QFont("Nirmala UI", 18, cast(int, QFont.Weight.Normal))
            painter.setFont(bengali_font)
            painter.setPen(QColor("#0F766E"))
            bfm = QFontMetrics(bengali_font)
            b_w = bfm.horizontalAdvance(self._TITLE_BENGALI)
            painter.drawText(QPointF((w - b_w) / 2, bengali_y), self._TITLE_BENGALI)

        # Divider with teal diamond
        sep_y = bengali_y + 18.0
        if text_p > 0.15:
            line_w = 120
            cx = w / 2.0
            painter.setPen(QPen(QColor("#DCE3E8"), 1))
            painter.drawLine(int(cx - line_w / 2), int(sep_y), int(cx - 8), int(sep_y))
            painter.drawLine(int(cx + 8), int(sep_y), int(cx + line_w / 2), int(sep_y))

            diamond = QPainterPath()
            diamond.moveTo(cx, sep_y - 3.5)
            diamond.lineTo(cx + 3.5, sep_y)
            diamond.lineTo(cx, sep_y + 3.5)
            diamond.lineTo(cx - 3.5, sep_y)
            diamond.closeSubpath()
            painter.setPen(cast(Qt.PenStyle, Qt.PenStyle.NoPen))
            painter.setBrush(QColor("#229D91"))
            painter.drawPath(diamond)

        # Title: "ANTORDRISHTI" with luminous sweep
        title_font = QFont("Segoe UI", 31, cast(int, QFont.Weight.Bold))
        title_font.setLetterSpacing(
            cast(QFont.SpacingType, QFont.SpacingType.AbsoluteSpacing), 4.5
        )
        painter.setFont(title_font)
        fm = QFontMetrics(title_font)
        title = self._TITLE
        visible_count = max(0, int(text_p * len(title) + 0.99))
        visible_text = title[:visible_count]

        full_width = fm.horizontalAdvance(title)
        start_x = (w - full_width) / 2
        title_y = sep_y + 42.0

        x = start_x
        for i, char in enumerate(visible_text):
            char_phase = (i / len(title)) * 360.0
            hue = (self._hue_offset + char_phase) % 360.0
            color = self._hue_to_color(hue)
            painter.setPen(color)
            char_w = fm.horizontalAdvance(char)
            painter.drawText(QPointF(x, title_y), char)
            x += char_w

        # Subtitle + Version pill
        if q > 0.35:
            sub_alpha = min(1.0, (q - 0.35) / 0.35)
            painter.setOpacity(self._opacity * alpha * sub_alpha)

            sub_font = QFont("Segoe UI", 9, cast(int, QFont.Weight.DemiBold))
            sub_font.setLetterSpacing(
                cast(QFont.SpacingType, QFont.SpacingType.AbsoluteSpacing), 2.2
            )
            painter.setFont(sub_font)
            painter.setPen(QColor("#4A5568"))
            sub_fm = QFontMetrics(sub_font)
            sub_w = sub_fm.horizontalAdvance(self._SUBTITLE)
            painter.drawText(QPointF((w - sub_w) / 2, title_y + 28), self._SUBTITLE)

            ver_font = QFont("Segoe UI", 8, cast(int, QFont.Weight.DemiBold))
            ver_font.setLetterSpacing(
                cast(QFont.SpacingType, QFont.SpacingType.AbsoluteSpacing), 1.0
            )
            painter.setFont(ver_font)
            ver_fm = QFontMetrics(ver_font)
            ver_w = ver_fm.horizontalAdvance(self._VERSION)
            pill_w = ver_w + 22
            pill_h = 22
            pill_x = int((w - pill_w) / 2)
            pill_y = int(title_y + 42)

            painter.setPen(QPen(QColor("#B8E2DE"), 1))
            painter.setBrush(QColor("#E8F5F4"))
            painter.drawRoundedRect(pill_x, pill_y, int(pill_w), pill_h, 11, 11)
            painter.setPen(QColor("#1B7E74"))
            painter.drawText(QPointF((w - ver_w) / 2, pill_y + 15), self._VERSION)

        painter.restore()

    # ── Paint ──────────────────────────────────────────────────

    def paintEvent(self, a0) -> None:
        if not self.isVisible() or self.width() <= 0 or self.height() <= 0:
            return
        painter = QPainter()
        if not painter.begin(self):
            return
        try:
            painter.setRenderHint(
                cast(QPainter.RenderHint, QPainter.RenderHint.Antialiasing)
            )
            painter.setRenderHint(
                cast(QPainter.RenderHint, QPainter.RenderHint.TextAntialiasing)
            )
            painter.setRenderHint(
                cast(QPainter.RenderHint, QPainter.RenderHint.SmoothPixmapTransform)
            )

            w = self.width()
            h = self.height()

            # Background — clean clinical white
            painter.fillRect(0, 0, w, h, QColor("#FFFFFF"))

            # Subtle precision laboratory grid
            painter.setPen(QPen(QColor("#F4F7FA"), 1))
            step = 32
            for gx in range(step, w, step):
                painter.drawLine(gx, 0, gx, h)
            for gy in range(step, h, step):
                painter.drawLine(0, gy, w, gy)

            painter.setOpacity(self._opacity)

            # Top institutional accent strip (4px gradient)
            top_grad = QLinearGradient(0.0, 0.0, float(w), 0.0)
            top_grad.setColorAt(0.0, QColor("#0F766E"))
            top_grad.setColorAt(0.5, QColor("#229D91"))
            top_grad.setColorAt(1.0, QColor("#1A73B5"))
            painter.setPen(cast(Qt.PenStyle, Qt.PenStyle.NoPen))
            painter.setBrush(top_grad)
            painter.drawRect(0, 0, w, 4)

            # Crisp hairline outer border
            painter.setPen(QPen(QColor("#DCE3E8"), 1))
            painter.setBrush(cast(Qt.BrushStyle, Qt.BrushStyle.NoBrush))
            painter.drawRect(0, 0, w - 1, h - 1)

            # Subtle forensic corner reticle ticks
            tick_pen = QPen(QColor("#CBD5E1"), 1.5)
            painter.setPen(tick_pen)
            m, tlen = 16, 10
            painter.drawLine(m, m, m + tlen, m)
            painter.drawLine(m, m, m, m + tlen)
            painter.drawLine(w - m, m, w - m - tlen, m)
            painter.drawLine(w - m, m, w - m, m + tlen)
            painter.drawLine(m, h - m, m + tlen, h - m)
            painter.drawLine(m, h - m, m, h - m - tlen)
            painter.drawLine(w - m, h - m, w - m - tlen, h - m)
            painter.drawLine(w - m, h - m, w - m, h - m - tlen)

            # ── Two-Act Cross-Dissolve ──
            # Act 1: 0.00 -> 0.50 full, fades out 0.50 -> 0.60
            if self._t <= 0.50:
                act1_alpha = 1.0
            elif self._t < 0.60:
                act1_alpha = 1.0 - (self._t - 0.50) / 0.10
            else:
                act1_alpha = 0.0

            # Act 2: fades in 0.52 -> 0.64, full 0.64 -> 1.00
            if self._t < 0.52:
                act2_alpha = 0.0
            elif self._t < 0.64:
                act2_alpha = (self._t - 0.52) / 0.12
            else:
                act2_alpha = 1.0

            self._draw_act1_investigation(painter, w, h, act1_alpha)
            self._draw_act2_logo_reveal(painter, w, h, act2_alpha)

            # ── Progress bar & live status ──
            painter.setOpacity(self._opacity)
            bar_h = 4
            bar_y = h - bar_h - 30
            bar_margin = 90
            bar_w = w - 2 * bar_margin

            load_font = QFont("Segoe UI", 9, cast(int, QFont.Weight.Normal))
            painter.setFont(load_font)
            painter.setPen(QColor("#64748B"))
            lfm = QFontMetrics(load_font)
            lw = lfm.horizontalAdvance(self._status_text)
            painter.drawText(QPointF((w - lw) / 2, bar_y - 10), self._status_text)

            painter.setPen(cast(Qt.PenStyle, Qt.PenStyle.NoPen))
            painter.setBrush(QColor("#E8EEF3"))
            painter.drawRoundedRect(int(bar_margin), int(bar_y), int(bar_w), bar_h, 2, 2)

            fill_w = int(bar_w * self._progress)
            if fill_w > 0:
                gradient = QLinearGradient(float(bar_margin), 0.0, float(w - bar_margin), 0.0)
                gradient.setColorAt(0.0, QColor("#0F766E"))
                gradient.setColorAt(0.45, QColor("#229D91"))
                gradient.setColorAt(0.8, QColor("#1A73B5"))
                gradient.setColorAt(1.0, QColor("#06B6D4"))
                painter.setBrush(gradient)
                painter.drawRoundedRect(int(bar_margin), int(bar_y), fill_w, bar_h, 2, 2)
        finally:
            painter.end()

    def _hue_to_color(self, hue: float) -> QColor:
        """Map a 0-360 hue value to our institutional forensic palette."""
        hue = hue % 360.0
        stops = [
            (0,   QColor("#0F766E")),
            (90,  QColor("#229D91")),
            (180, QColor("#17212D")),
            (270, QColor("#1A73B5")),
            (360, QColor("#0F766E")),
        ]

        for i in range(len(stops) - 1):
            h0, c0 = stops[i]
            h1, c1 = stops[i + 1]
            if h0 <= hue <= h1:
                t = (hue - h0) / (h1 - h0) if h1 != h0 else 0.0
                r = int(c0.red() + t * (c1.red() - c0.red()))
                g = int(c0.green() + t * (c1.green() - c0.green()))
                b = int(c0.blue() + t * (c1.blue() - c0.blue()))
                return QColor(r, g, b)

        return QColor("#0F766E")
