"""
Antordrishti — Interactive Forensic Histogram Plot Widget
Displays high-resolution scientific histogram plots with mouse hover bin inspection,
Y-axis unit switching, and drag/button horizontal intensity-range zooming.
"""

from typing import Optional, Tuple

from PyQt5.QtWidgets import QLabel, QSizePolicy
from PyQt5.QtCore import Qt, pyqtSignal, QRect
from PyQt5.QtGui import QPixmap, QImage, QMouseEvent, QPainter, QColor, QPen

from services.histogram_service import (
    HistogramData,
    render_histogram_plot_image,
    get_plot_geometry,
)


class ForensicHistogramWidget(QLabel):
    """Interactive histogram canvas widget with crosshair bin tracking and X-axis zoom."""

    bin_hovered = pyqtSignal(int)      # Emits hovered intensity bin (0..255), or -1 on leave
    zoom_changed = pyqtSignal(object)  # Emits (x_min, x_max) or None when reset

    def __init__(self, parent=None):
        super().__init__(parent)
        self._hist_data: Optional[HistogramData] = None
        self._mode: str = "rgb"
        self._log_scale: bool = False
        self._show_cdf: bool = False
        self._y_unit: str = "auto"
        self._x_range: Optional[Tuple[int, int]] = None
        self._hover_bin: Optional[int] = None

        # Drag-to-zoom state (canvas widget pixel x coordinates)
        self._dragging: bool = False
        self._drag_start_x: int = 0
        self._drag_end_x: int = 0

        self.setAlignment(Qt.AlignCenter)
        self.setMinimumSize(320, 260)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setMouseTracking(True)
        self.setText("No histogram loaded. Open an image or PDF document to examine pixel intensity distributions.")
        self.setStyleSheet("""
            QLabel {
                background-color: #FFFFFF;
                border: 1px solid #DCE3E8;
                border-radius: 6px;
                color: #71808E;
                font-size: 13px;
            }
        """)

    def set_data(
        self,
        hist_data: Optional[HistogramData],
        mode: Optional[str] = None,
        log_scale: Optional[bool] = None,
        show_cdf: Optional[bool] = None,
        y_unit: Optional[str] = None,
    ):
        """Update histogram dataset and optional rendering parameters."""
        self._hist_data = hist_data
        if mode is not None:
            self._mode = mode
        if log_scale is not None:
            self._log_scale = log_scale
        if show_cdf is not None:
            self._show_cdf = show_cdf
        if y_unit is not None:
            self._y_unit = y_unit

        if hist_data is None or hist_data.hist_gray is None:
            self.clear()
            return
        self._redraw()

    def set_mode(self, mode: str):
        self._mode = mode
        self._redraw()

    def set_log_scale(self, log_scale: bool):
        self._log_scale = bool(log_scale)
        self._redraw()

    def set_show_cdf(self, show_cdf: bool):
        self._show_cdf = bool(show_cdf)
        self._redraw()

    def set_y_unit(self, y_unit: str):
        self._y_unit = y_unit or "auto"
        self._redraw()

    def set_x_range(self, x_range: Optional[Tuple[int, int]]):
        if x_range is None:
            self._x_range = None
        else:
            x0 = max(0, min(253, int(x_range[0])))
            x1 = max(x0 + 2, min(255, int(x_range[1])))
            self._x_range = None if (x0 == 0 and x1 == 255) else (x0, x1)
        self.zoom_changed.emit(self._x_range)
        self._redraw()

    def zoom_in(self):
        """Zoom into the center 50% of the currently visible intensity window."""
        x0, x1 = self._x_range if self._x_range else (0, 255)
        span = x1 - x0
        if span <= 8:
            return
        quarter = max(2, span // 4)
        self.set_x_range((x0 + quarter, x1 - quarter))

    def zoom_out(self):
        """Expand the currently visible intensity window by ~2x."""
        if not self._x_range:
            return
        x0, x1 = self._x_range
        span = x1 - x0
        step = max(8, span // 2)
        new_x0 = max(0, x0 - step)
        new_x1 = min(255, x1 + step)
        if new_x0 == 0 and new_x1 == 255:
            self.set_x_range(None)
        else:
            self.set_x_range((new_x0, new_x1))

    def reset_zoom(self):
        """Restore full 0..255 (or native 16-bit) intensity range."""
        if self._x_range is not None:
            self.set_x_range(None)

    def clear(self):
        self._hist_data = None
        self._hover_bin = None
        self._x_range = None
        self._dragging = False
        super().clear()
        self.setText("No histogram loaded. Open an image or PDF document to examine pixel intensity distributions.")

    def _canvas_size(self) -> Tuple[int, int]:
        return max(320, self.width() - 4), max(240, self.height() - 4)

    def _x_to_bin(self, x_widget: int) -> Optional[int]:
        w, h = self._canvas_size()
        geom = get_plot_geometry(w, h, x_range=self._x_range)
        # Map widget coordinate to canvas pixel coordinate (pixmap is centered inside QLabel)
        offset_x = max(0, (self.width() - w) // 2)
        cx = x_widget - offset_x
        if geom["pad_left"] <= cx <= geom["pad_left"] + geom["plot_w"]:
            frac = (cx - geom["pad_left"]) / float(max(1, geom["plot_w"]))
            span = max(1, geom["x_max"] - geom["x_min"])
            b = int(round(geom["x_min"] + frac * span))
            return max(geom["x_min"], min(geom["x_max"], b))
        return None

    def _redraw(self):
        if self._hist_data is None or self._hist_data.hist_gray is None:
            return
        if self._hist_data.error_message:
            super().clear()
            self.setText(self._hist_data.error_message)
            return

        w, h = self._canvas_size()
        bgr = render_histogram_plot_image(
            self._hist_data,
            mode=self._mode,
            log_scale=self._log_scale,
            show_cdf=self._show_cdf,
            width=w,
            height=h,
            hover_bin=self._hover_bin,
            y_unit=self._y_unit,
            x_range=self._x_range,
        )
        rgb = bgr[:, :, ::-1].copy()
        qimg = QImage(rgb.data, w, h, w * 3, QImage.Format_RGB888)
        self.setPixmap(QPixmap.fromImage(qimg))

    def mousePressEvent(self, event: QMouseEvent):
        if event.button() == Qt.LeftButton and self._hist_data is not None:
            b = self._x_to_bin(event.x())
            if b is not None:
                self._dragging = True
                self._drag_start_x = event.x()
                self._drag_end_x = event.x()
                self.update()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent):
        if self._hist_data is None or self._hist_data.hist_gray is None:
            return

        if self._dragging:
            self._drag_end_x = event.x()
            self.update()

        b = self._x_to_bin(event.x())
        if b is not None:
            if b != self._hover_bin:
                self._hover_bin = b
                self.bin_hovered.emit(b)
                self._redraw()
        elif self._hover_bin is not None:
            self._hover_bin = None
            self.bin_hovered.emit(-1)
            self._redraw()

    def mouseReleaseEvent(self, event: QMouseEvent):
        if self._dragging and event.button() == Qt.LeftButton:
            self._dragging = False
            b1 = self._x_to_bin(self._drag_start_x)
            b2 = self._x_to_bin(event.x())
            if b1 is not None and b2 is not None and abs(b2 - b1) >= 4:
                self.set_x_range((min(b1, b2), max(b1, b2)))
            self.update()
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event: QMouseEvent):
        if self._hist_data is not None:
            self.reset_zoom()
        super().mouseDoubleClickEvent(event)

    def leaveEvent(self, event):
        if self._hover_bin is not None:
            self._hover_bin = None
            self.bin_hovered.emit(-1)
            self._redraw()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self._hist_data is not None:
            self._redraw()

    def paintEvent(self, event):
        super().paintEvent(event)
        if self._dragging and abs(self._drag_end_x - self._drag_start_x) > 4:
            painter = QPainter(self)
            painter.setPen(QPen(QColor("#229D91"), 1, Qt.DashLine))
            painter.setBrush(QColor(34, 157, 145, 35))
            x_left = min(self._drag_start_x, self._drag_end_x)
            rect_w = abs(self._drag_end_x - self._drag_start_x)
            w, h = self._canvas_size()
            geom = get_plot_geometry(w, h, x_range=self._x_range)
            offset_y = max(0, (self.height() - h) // 2)
            painter.drawRect(QRect(x_left, offset_y + geom["pad_top"], rect_w, geom["plot_h"]))
