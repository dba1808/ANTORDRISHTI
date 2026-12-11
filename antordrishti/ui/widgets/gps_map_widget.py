"""
Antordrishti — Offline Forensic GPS Visualization & Examination Panel
Pure QPainter coordinate projection preview (100% offline-capable, zero external network calls
unless explicitly triggered by examiner), accurate DMS/Decimal readout, raw preservation,
copy actions, and factual forensic limitations.
"""

from typing import Dict, Any, Optional
from PyQt5.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QFrame,
    QGridLayout, QApplication, QMessageBox
)
from PyQt5.QtCore import Qt, QUrl
from PyQt5.QtGui import QPainter, QColor, QPen, QBrush, QFont, QDesktopServices, QCursor


# Simplified low-poly continental polygons (lon, lat) for crisp offline geographic context
_CONTINENT_POLYGONS = [
    # North America
    [(-168, 65), (-140, 70), (-95, 70), (-55, 52), (-75, 42), (-81, 25), (-97, 26), (-84, 10), (-105, 20), (-124, 40), (-135, 57)],
    # South America
    [(-78, 10), (-62, 10), (-35, -6), (-40, -22), (-54, -34), (-68, -54), (-74, -46), (-71, -18), (-81, -4)],
    # Europe
    [(-9, 37), (-9, 43), (2, 51), (10, 58), (28, 70), (60, 68), (58, 50), (40, 44), (24, 38), (12, 42), (3, 43), (-5, 36)],
    # Africa
    [(-17, 15), (-6, 36), (11, 37), (32, 31), (43, 12), (51, 12), (40, -10), (33, -26), (18, -35), (12, -16), (9, 4), (-16, 11)],
    # Asia
    [(27, 41), (48, 42), (60, 68), (105, 74), (170, 66), (160, 54), (138, 42), (122, 31), (108, 20), (103, 2), (96, 16), (78, 8), (67, 24), (56, 26), (35, 31)],
    # Australia
    [(114, -22), (130, -12), (143, -11), (153, -26), (148, -38), (135, -34), (115, -34)],
]


class OfflineCoordinatePreview(QFrame):
    """
    Pure QPainter offline geographic coordinate visualization widget.
    Displays valid extracted GPS coordinates on a clean graticule map
    and strictly suppresses markers when coordinates are missing or invalid.
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self._lat: Optional[float] = None
        self._lon: Optional[float] = None
        self._status: str = "ABSENT"
        self._datum_verified: bool = False
        self._zoom_local: bool = False
        self.setMinimumHeight(185)
        self.setMaximumHeight(235)
        self.setStyleSheet(
            "OfflineCoordinatePreview { background-color: #F8FAFC; border: 1px solid #D5DCE5; border-radius: 4px; }"
        )

    def set_coordinates(self, lat: Optional[float], lon: Optional[float], status: str, datum_verified: bool = False):
        self._lat = lat
        self._lon = lon
        self._status = status
        self._datum_verified = datum_verified
        self.update()

    def set_zoom_local(self, local: bool):
        self._zoom_local = bool(local)
        self.update()

    def paintEvent(self, event):
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)

        rect = self.contentsRect().adjusted(10, 10, -10, -10)
        w = max(40, rect.width())
        h = max(40, rect.height())
        ox, oy = rect.left(), rect.top()

        has_valid = (
            self._status == "PRESENT"
            and self._lat is not None
            and self._lon is not None
            and -90.0 <= self._lat <= 90.0
            and -180.0 <= self._lon <= 180.0
        )

        # Projection bounds (world vs ±6 deg regional zoom around real coordinates)
        if has_valid and self._zoom_local:
            span_lon = 12.0
            span_lat = 7.0
            min_lon = max(-180.0, self._lon - span_lon / 2.0)  # type: ignore[operator]
            max_lon = min(180.0, min_lon + span_lon)
            min_lat = max(-90.0, self._lat - span_lat / 2.0)  # type: ignore[operator]
            max_lat = min(90.0, min_lat + span_lat)
        else:
            min_lon, max_lon = -180.0, 180.0
            min_lat, max_lat = -85.0, 85.0

        def proj(lon_v: float, lat_v: float):
            px = ox + ((lon_v - min_lon) / max(1e-6, (max_lon - min_lon))) * w
            py = oy + (1.0 - (lat_v - min_lat) / max(1e-6, (max_lat - min_lat))) * h
            return px, py

        # Map canvas background
        painter.fillRect(rect, QColor("#F3F6F9"))

        # Continental reference shapes
        painter.setPen(QPen(QColor("#CBD5E1"), 1))
        painter.setBrush(QBrush(QColor("#E6ECF2")))
        painter.save()
        painter.setClipRect(rect)
        from PyQt5.QtGui import QPolygonF
        from PyQt5.QtCore import QPointF
        for poly_pts in _CONTINENT_POLYGONS:
            qpoly = QPolygonF([QPointF(*proj(px, py)) for px, py in poly_pts])
            painter.drawPolygon(qpoly)

        # Graticule grid lines
        grid_pen = QPen(QColor("#D5DCE5"), 1, Qt.DotLine)
        painter.setPen(grid_pen)
        lon_step = 2.0 if (has_valid and self._zoom_local) else 30.0
        lat_step = 1.5 if (has_valid and self._zoom_local) else 30.0
        lon_start = int(min_lon // lon_step) * lon_step
        lat_start = int(min_lat // lat_step) * lat_step

        cur_lon = lon_start
        while cur_lon <= max_lon:
            gx, _ = proj(cur_lon, min_lat)
            painter.drawLine(int(gx), oy, int(gx), oy + h)
            cur_lon += lon_step

        cur_lat = lat_start
        while cur_lat <= max_lat:
            _, gy = proj(min_lon, cur_lat)
            painter.drawLine(ox, int(gy), ox + w, int(gy))
            cur_lat += lat_step

        # Equator & Prime Meridian
        axis_pen = QPen(QColor("#B6C2CF"), 1, Qt.DashLine)
        painter.setPen(axis_pen)
        if min_lat <= 0.0 <= max_lat:
            _, eq_y = proj(0.0, 0.0)
            painter.drawLine(ox, int(eq_y), ox + w, int(eq_y))
        if min_lon <= 0.0 <= max_lon:
            pm_x, _ = proj(0.0, 0.0)
            painter.drawLine(int(pm_x), oy, int(pm_x), oy + h)

        # Coordinate marker (strictly drawn ONLY for real valid coordinates)
        if has_valid and self._lat is not None and self._lon is not None:
            mx, my = proj(self._lon, self._lat)
            # Crosshair lines
            painter.setPen(QPen(QColor("#A77B35"), 1, Qt.DashLine))
            painter.drawLine(int(mx), oy, int(mx), oy + h)
            painter.drawLine(ox, int(my), ox + w, int(my))
            # Outer ring + inner marker
            painter.setPen(QPen(QColor("#202B3C"), 2))
            painter.setBrush(QBrush(QColor("#F8F3E9")))
            painter.drawEllipse(QPointF(mx, my), 9, 9)
            painter.setPen(Qt.NoPen)
            painter.setBrush(QBrush(QColor("#A77B35")))
            painter.drawEllipse(QPointF(mx, my), 4.5, 4.5)

            # Coordinate pill tag near marker
            label = f"{self._lat:.5f}°, {self._lon:.5f}°"
            if not self._datum_verified:
                label += " (Datum Unverified)"
            fm = painter.fontMetrics()
            tw = fm.horizontalAdvance(label) + 14
            th = fm.height() + 8
            tx = min(ox + w - tw - 4, max(ox + 4, int(mx) + 12))
            ty = min(oy + h - th - 4, max(oy + 4, int(my) - th // 2))
            painter.setPen(QPen(QColor("#202B3C"), 1))
            painter.setBrush(QBrush(QColor("#FFFFFF")))
            painter.drawRoundedRect(tx, ty, tw, th, 4, 4)
            painter.setPen(QColor("#202B3C"))
            painter.setFont(QFont("Consolas", 8, QFont.Bold))
            painter.drawText(tx + 7, ty + fm.ascent() + 4, label)
        else:
            # Clean empty/invalid overlay — no fabricated marker
            msg_map = {
                "ABSENT": "No GPS Metadata Present — Coordinate Marker Disabled",
                "PARTIAL": "Incomplete GPS Coordinates — Full Location Cannot Be Plotted",
                "INVALID": "Invalid / Out-of-Range GPS Coordinates — Marker Suppressed",
            }
            msg = msg_map.get(self._status, "No Valid Coordinates Available")
            painter.setPen(QColor("#64748B"))
            painter.setFont(QFont("Segoe UI", 9, QFont.DemiBold))
            painter.drawText(rect, Qt.AlignCenter, msg)

        painter.restore()
        # Outer frame border + mode tag
        painter.setPen(QPen(QColor("#D5DCE5"), 1))
        painter.setBrush(Qt.NoBrush)
        painter.drawRect(rect)

        mode_txt = "OFFLINE REGIONAL GRID" if (has_valid and self._zoom_local) else "OFFLINE EQUIRECTANGULAR PREVIEW"
        painter.setPen(QColor("#64748B"))
        painter.setFont(QFont("Segoe UI", 7, QFont.Bold))
        painter.drawText(ox + 6, oy + h - 5, mode_txt)
        painter.end()


class GpsForensicsPanel(QWidget):
    """Dedicated forensic GPS workspace displaying raw/normalized values, copy actions, and offline map."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._gps_data: Dict[str, Any] = {}
        self._setup_ui()

    def _setup_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(8)

        # Header status card
        top_card = QFrame()
        top_card.setStyleSheet(
            "QFrame { background-color: #F8FAFC; border: 1px solid #D5DCE5; border-radius: 4px; }"
        )
        tc_lay = QVBoxLayout(top_card)
        tc_lay.setContentsMargins(10, 8, 10, 8)
        tc_lay.setSpacing(6)

        hdr_row = QHBoxLayout()
        lbl_hdr = QLabel("GPS & GEOSPATIAL METADATA EXAMINATION")
        lbl_hdr.setStyleSheet("font-size: 10px; font-weight: 700; color: #202B3C; letter-spacing: 0.6px; border: none;")
        hdr_row.addWidget(lbl_hdr)
        hdr_row.addStretch()
        self._status_badge = QLabel("GPS: ABSENT")
        self._status_badge.setStyleSheet(
            "font-size: 10px; font-weight: 700; color: #64748B; background: #FFFFFF; "
            "border: 1px solid #D5DCE5; border-radius: 3px; padding: 2px 8px;"
        )
        hdr_row.addWidget(self._status_badge)
        tc_lay.addLayout(hdr_row)

        # Structured coordinate grid
        grid = QGridLayout()
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(4)
        self._fields: Dict[str, QLabel] = {}
        field_defs = [
            ("decimal", "Decimal Coordinates", 0, 0),
            ("dms", "DMS Coordinates", 0, 1),
            ("raw_lat", "Raw Latitude / Ref", 1, 0),
            ("raw_lon", "Raw Longitude / Ref", 1, 1),
            ("altitude", "Altitude & Reference", 2, 0),
            ("datum", "GPS Map Datum", 2, 1),
            ("utc", "GPS UTC Date / Time", 3, 0),
            ("motion", "Direction / Speed / DOP", 3, 1),
        ]
        for key, label, r, c in field_defs:
            cell = QWidget()
            cell.setStyleSheet("border: none; background: transparent;")
            cl = QVBoxLayout(cell)
            cl.setContentsMargins(0, 0, 0, 0)
            cl.setSpacing(1)
            lt = QLabel(label.upper())
            lt.setStyleSheet("font-size: 8.5px; font-weight: 700; color: #64748B; letter-spacing: 0.4px;")
            lv = QLabel("Not Available")
            lv.setTextInteractionFlags(Qt.TextSelectableByMouse)
            lv.setStyleSheet("font-size: 11px; font-weight: 600; color: #202B3C; font-family: 'Consolas', monospace;")
            lv.setWordWrap(True)
            cl.addWidget(lt)
            cl.addWidget(lv)
            grid.addWidget(cell, r, c)
            self._fields[key] = lv
        tc_lay.addLayout(grid)

        # Action bar: Copy tools + Offline Zoom + Optional explicit Browser Map
        btn_row = QHBoxLayout()
        btn_row.setSpacing(6)
        btn_css = """
            QPushButton {
                background-color: #FFFFFF; border: 1px solid #D5DCE5; border-radius: 4px;
                color: #202B3C; font-size: 10.5px; font-weight: 600; padding: 3px 9px;
            }
            QPushButton:hover { border-color: #A77B35; background-color: #F8F3E9; color: #896126; }
            QPushButton:disabled { color: #94A3B8; background-color: #F5F7FA; border-color: #E5E9EF; }
        """
        self._btn_copy_lat = QPushButton("Copy Lat")
        self._btn_copy_lon = QPushButton("Copy Lon")
        self._btn_copy_coords = QPushButton("Copy Coords")
        self._btn_copy_all = QPushButton("Copy GPS Details")
        self._btn_zoom_mode = QPushButton("Region Zoom")
        self._btn_zoom_mode.setCheckable(True)
        self._btn_ext_map = QPushButton("Open Map Link…")
        self._btn_ext_map.setToolTip("Optional user-triggered external OpenStreetMap link (never uploads evidence)")

        for b in (self._btn_copy_lat, self._btn_copy_lon, self._btn_copy_coords, self._btn_copy_all, self._btn_zoom_mode, self._btn_ext_map):
            b.setStyleSheet(btn_css)
            b.setCursor(QCursor(Qt.PointingHandCursor))
            b.setFixedHeight(25)
            btn_row.addWidget(b)
        btn_row.addStretch()

        self._btn_copy_lat.clicked.connect(lambda: self._copy_text(self._gps_data.get("copy_lat", ""), "Latitude"))
        self._btn_copy_lon.clicked.connect(lambda: self._copy_text(self._gps_data.get("copy_lon", ""), "Longitude"))
        self._btn_copy_coords.clicked.connect(lambda: self._copy_text(self._gps_data.get("copy_coords", ""), "Coordinates"))
        self._btn_copy_all.clicked.connect(lambda: self._copy_text(self._gps_data.get("copy_summary", ""), "GPS details"))
        self._btn_zoom_mode.toggled.connect(self._on_zoom_toggled)
        self._btn_ext_map.clicked.connect(self._on_open_external_map)
        tc_lay.addLayout(btn_row)

        root.addWidget(top_card)

        # Offline Map Preview
        self._map_preview = OfflineCoordinatePreview()
        root.addWidget(self._map_preview)

        # Factual GPS Interpretation & Limitations box
        self._interp_box = QFrame()
        self._interp_box.setStyleSheet(
            "QFrame { background-color: #FFFFFF; border: 1px solid #D5DCE5; border-radius: 4px; }"
        )
        ib_lay = QVBoxLayout(self._interp_box)
        ib_lay.setContentsMargins(10, 8, 10, 8)
        ib_lay.setSpacing(4)
        ib_hdr = QLabel("GPS VALIDATION & FORENSIC INTERPRETATION")
        ib_hdr.setStyleSheet("font-size: 10px; font-weight: 700; color: #202B3C; letter-spacing: 0.5px; border: none;")
        ib_lay.addWidget(ib_hdr)
        self._interp_lbl = QLabel("No GPS metadata examined yet.")
        self._interp_lbl.setWordWrap(True)
        self._interp_lbl.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self._interp_lbl.setStyleSheet("font-size: 11px; color: #4A5568; border: none;")
        ib_lay.addWidget(self._interp_lbl)
        root.addWidget(self._interp_box)
        root.addStretch()

    def update_gps(self, gps_data: Optional[Dict[str, Any]]):
        self._gps_data = dict(gps_data or {})
        status = self._gps_data.get("status", "ABSENT")
        valid = bool(self._gps_data.get("valid"))

        # Badge colors (restrained forensic palette)
        if status == "PRESENT":
            self._status_badge.setText("GPS: VALID COORDINATES")
            self._status_badge.setStyleSheet(
                "font-size: 10px; font-weight: 700; color: #047857; background: #ECFDF5; "
                "border: 1px solid #A7F3D0; border-radius: 3px; padding: 2px 8px;"
            )
        elif status == "PARTIAL":
            self._status_badge.setText("GPS: PARTIAL METADATA")
            self._status_badge.setStyleSheet(
                "font-size: 10px; font-weight: 700; color: #896126; background: #F8F3E9; "
                "border: 1px solid #D5C19B; border-radius: 3px; padding: 2px 8px;"
            )
        elif status == "INVALID":
            self._status_badge.setText("GPS: INVALID VALUES")
            self._status_badge.setStyleSheet(
                "font-size: 10px; font-weight: 700; color: #991B1B; background: #FEF2F2; "
                "border: 1px solid #FECACA; border-radius: 3px; padding: 2px 8px;"
            )
        else:
            self._status_badge.setText("GPS: ABSENT")
            self._status_badge.setStyleSheet(
                "font-size: 10px; font-weight: 700; color: #64748B; background: #FFFFFF; "
                "border: 1px solid #D5DCE5; border-radius: 3px; padding: 2px 8px;"
            )

        coords = self._gps_data.get("copy_coords") or "Not Available"
        dms_lat = self._gps_data.get("latitude_dms", "Not Available")
        dms_lon = self._gps_data.get("longitude_dms", "Not Available")
        dms_txt = f"{dms_lat} , {dms_lon}" if dms_lat != "Not Available" or dms_lon != "Not Available" else "Not Available"

        self._fields["decimal"].setText(coords)
        self._fields["dms"].setText(dms_txt)
        self._fields["raw_lat"].setText(f"{self._gps_data.get('raw_latitude', 'Not Available')} (Ref: {self._gps_data.get('raw_latitude_ref', 'Not Available')})")
        self._fields["raw_lon"].setText(f"{self._gps_data.get('raw_longitude', 'Not Available')} (Ref: {self._gps_data.get('raw_longitude_ref', 'Not Available')})")
        self._fields["altitude"].setText(str(self._gps_data.get("altitude_display", "Not Available")))
        self._fields["datum"].setText(str(self._gps_data.get("datum", "Not Available")))
        self._fields["utc"].setText(str(self._gps_data.get("gps_datetime_utc", "Not Available")))

        dir_s = self._gps_data.get("direction_display", "Not Available")
        spd_s = self._gps_data.get("speed_display", "Not Available")
        dop_s = self._gps_data.get("dop", "Not Available")
        self._fields["motion"].setText(f"Dir: {dir_s} | Spd: {spd_s} | DOP: {dop_s}")

        self._btn_copy_lat.setEnabled(bool(self._gps_data.get("copy_lat")))
        self._btn_copy_lon.setEnabled(bool(self._gps_data.get("copy_lon")))
        self._btn_copy_coords.setEnabled(bool(self._gps_data.get("copy_coords")))
        self._btn_ext_map.setEnabled(valid)
        self._btn_zoom_mode.setEnabled(valid)
        if not valid:
            self._btn_zoom_mode.blockSignals(True)
            self._btn_zoom_mode.setChecked(False)
            self._btn_zoom_mode.setText("Region Zoom")
            self._btn_zoom_mode.blockSignals(False)
            self._map_preview.set_zoom_local(False)

        self._map_preview.set_coordinates(
            self._gps_data.get("latitude"),
            self._gps_data.get("longitude"),
            status,
            bool(self._gps_data.get("datum_verified")),
        )

        lines = []
        for w in self._gps_data.get("warnings", []):
            lines.append(f"• [Warning] {w}")
        for f in self._gps_data.get("findings", []):
            lines.append(f"• {f}")
        self._interp_lbl.setText("\n".join(lines) if lines else "No GPS findings.")

    def _on_zoom_toggled(self, checked: bool):
        self._map_preview.set_zoom_local(checked)
        self._btn_zoom_mode.setText("World View" if checked else "Region Zoom")

    def _copy_text(self, value: str, label: str):
        if not value:
            return
        cb = QApplication.clipboard()
        if cb is not None:
            cb.setText(value)

    def _on_open_external_map(self):
        lat = self._gps_data.get("latitude")
        lon = self._gps_data.get("longitude")
        if lat is None or lon is None:
            return
        reply = QMessageBox.question(
            self,
            "Open External Map Preview",
            f"Open OpenStreetMap in your default browser for coordinates:\n{lat:.6f}, {lon:.6f}?\n\n"
            "No evidence file will be uploaded; only the extracted coordinates are passed in the URL.",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if reply == QMessageBox.Yes:
            url = QUrl(f"https://www.openstreetmap.org/?mlat={lat:.6f}&mlon={lon:.6f}#map=15/{lat:.6f}/{lon:.6f}")
            QDesktopServices.openUrl(url)
