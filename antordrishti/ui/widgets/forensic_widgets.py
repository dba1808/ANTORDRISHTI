"""
Antordrishti — Professional Forensic Examination Widgets
High-quality widgets for digital forensic document examination.
Professional property inspectors, evidence headers, and forensic findings.
"""

from typing import Optional, Dict, Any, List, Tuple
import os

from PyQt5.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QFrame,
    QScrollArea, QGridLayout, QSizePolicy, QMenu, QAction, QApplication,
    QGraphicsOpacityEffect
)
from PyQt5.QtCore import (
    Qt, pyqtSignal, QSize, QTimer, QPoint, QRect,
    QPropertyAnimation, QParallelAnimationGroup, QEasingCurve
)
from PyQt5.QtGui import QFont, QColor, QCursor, QClipboard, QPainter

try:
    from PyQt5 import sip as _sip
except Exception:  # pragma: no cover - sip always ships with PyQt5
    _sip = None

from app.theme import Colors, Fonts, Spacing, Bg, Border, Text, Brand


class PropertyRow(QFrame):
    """A professional two-column property/value row with copy functionality."""

    def __init__(self, property_name: str, value: str = "—", 
                 source: str = "", parent: Optional[QWidget] = None,
                 mono: bool = False, value_width: int = 0):
        super().__init__(parent)
        self._value = value
        self._property_name = property_name
        self._source = source
        self._mono = mono
        
        self.setStyleSheet(f"""
            PropertyRow {{
                background-color: transparent;
                border: none;
            }}
        """)
        
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 4, 0, 4)
        layout.setSpacing(12)
        
        # Property label (left column)
        self._property_label = QLabel(property_name)
        self._property_label.setStyleSheet(f"""
            font-size: 12px;
            font-weight: 500;
            color: {Text.SECONDARY};
            background: transparent;
        """)
        self._property_label.setFixedWidth(140)
        self._property_label.setWordWrap(True)
        layout.addWidget(self._property_label)
        
        # Value label (right column)
        self._value_label = QLabel(str(value))
        if mono:
            self._value_label.setStyleSheet(f"""
                font-size: 11px;
                font-weight: 600;
                color: {Text.PRIMARY};
                font-family: '{Fonts.FAMILY_MONO}', '{Fonts.FALLBACK_MONO}';
                background: transparent;
            """)
        else:
            self._value_label.setStyleSheet(f"""
                font-size: 12px;
                font-weight: 600;
                color: {Text.PRIMARY};
                background: transparent;
            """)
        self._value_label.setWordWrap(True)
        self._value_label.setTextInteractionFlags(Qt.TextSelectableByMouse)  # type: ignore[arg-type]
        layout.addWidget(self._value_label, 1)
        
        # Copy button
        self._copy_btn = QPushButton()
        self._copy_btn.setFixedSize(20, 20)
        self._copy_btn.setCursor(QCursor(Qt.PointingHandCursor))  # type: ignore[arg-type]
        self._copy_btn.setToolTip("Copy value")
        self._copy_btn.setStyleSheet("""
            QPushButton {
                background: transparent;
                border: none;
                border-radius: 3px;
            }
            QPushButton:hover {
                background-color: #E8F5F4;
            }
        """)
        self._copy_btn.setText("📋")
        self._copy_btn.clicked.connect(self._copy_value)
        layout.addWidget(self._copy_btn)
        
        self._update_style_for_value()
        
    def set_value(self, value: str):
        self._value = str(value)
        self._value_label.setText(self._value)
        self._update_style_for_value()
        
    def _update_style_for_value(self):
        if self._value in ("—", "Not Available", "Not Detected", "N/A", ""):
            self._value_label.setStyleSheet(f"""
                font-size: 12px;
                font-weight: 400;
                color: {Text.TERTIARY};
                font-style: italic;
                background: transparent;
            """)
        elif self._mono:
            self._value_label.setStyleSheet(f"""
                font-size: 11px;
                font-weight: 600;
                color: {Text.PRIMARY};
                font-family: '{Fonts.FAMILY_MONO}', '{Fonts.FALLBACK_MONO}';
                background: transparent;
            """)
        else:
            self._value_label.setStyleSheet(f"""
                font-size: 12px;
                font-weight: 600;
                color: {Text.PRIMARY};
                background: transparent;
            """)
            
    def _copy_value(self):
        clipboard = QApplication.clipboard()
        if clipboard is not None:
            clipboard.setText(self._value)


class PropertyInspectorSection(QFrame):
    """A collapsible section with two-column property inspector layout."""
    
    toggled = pyqtSignal(bool)
    
    def __init__(self, title: str, description: str = "", 
                 parent: Optional[QWidget] = None, collapsible: bool = True):
        super().__init__(parent)
        self._expanded = True
        self._collapsible = collapsible
        self._rows: List[PropertyRow] = []
        
        self.setStyleSheet(f"""
            PropertyInspectorSection {{
                background-color: {Bg.WHITE};
                border: 1px solid {Border.DEFAULT};
                border-radius: 6px;
            }}
        """)
        
        self._main_layout = QVBoxLayout(self)
        self._main_layout.setContentsMargins(0, 0, 0, 0)
        self._main_layout.setSpacing(0)
        
        # Header
        self._header = QPushButton()
        self._header.setCursor(QCursor(Qt.PointingHandCursor) if collapsible else Qt.ArrowCursor)  # type: ignore[arg-type]
        self._header.setStyleSheet(f"""
            QPushButton {{
                background-color: {Bg.SECONDARY};
                border: none;
                border-top-left-radius: 6px;
                border-top-right-radius: 6px;
                text-align: left;
                padding: 10px 14px;
            }}
            QPushButton:hover {{
                background-color: {Bg.HOVER};
            }}
        """)
        self._header.clicked.connect(self._toggle)
        
        header_layout = QHBoxLayout(self._header)
        header_layout.setContentsMargins(0, 0, 0, 0)
        header_layout.setSpacing(8)
        
        self._expand_icon = QLabel("▼" if self._expanded else "▶")
        self._expand_icon.setStyleSheet(f"""
            font-size: 10px;
            color: {Text.TERTIARY};
            background: transparent;
        """)
        self._expand_icon.setVisible(collapsible)
        header_layout.addWidget(self._expand_icon)
        
        title_col = QVBoxLayout()
        title_col.setSpacing(2)
        
        self._title_label = QLabel(title)
        self._title_label.setStyleSheet(f"""
            font-size: 13px;
            font-weight: 700;
            color: {Text.PRIMARY};
            background: transparent;
        """)
        title_col.addWidget(self._title_label)
        
        if description:
            self._desc_label = QLabel(description)
            self._desc_label.setStyleSheet(f"""
                font-size: 11px;
                color: {Text.SECONDARY};
                background: transparent;
            """)
            title_col.addWidget(self._desc_label)
        else:
            self._desc_label = None
            
        header_layout.addLayout(title_col, 1)
        self._main_layout.addWidget(self._header)
        
        # Content container
        self._content = QWidget()
        self._content.setStyleSheet(f"background-color: {Bg.WHITE}; border-radius: 6px;")
        self._content_layout = QVBoxLayout(self._content)
        self._content_layout.setContentsMargins(14, 12, 14, 12)
        self._content_layout.setSpacing(0)
        self._main_layout.addWidget(self._content)
        
        if not self._expanded:
            self._content.setVisible(False)
            
    def add_property(self, property_name: str, value: str = "—", 
                     source: str = "", mono: bool = False):
        row = PropertyRow(property_name, value, source, mono=mono)
        self._rows.append(row)
        self._content_layout.addWidget(row)
        return row
        
    def add_separator(self):
        sep = QFrame()
        sep.setFrameShape(QFrame.HLine)  # type: ignore[arg-type]
        sep.setStyleSheet(f"background-color: {Border.SUBTLE}; max-height: 1px; margin: 8px 0px;")
        self._content_layout.addWidget(sep)
        
    def add_custom_widget(self, widget: QWidget):
        self._content_layout.addWidget(widget)
        
    def clear_properties(self):
        for row in self._rows:
            row.deleteLater()
        self._rows.clear()
        
    def _toggle(self):
        if not self._collapsible:
            return
        self._expanded = not self._expanded
        self._content.setVisible(self._expanded)
        self._expand_icon.setText("▼" if self._expanded else "▶")
        self.toggled.emit(self._expanded)
        
    def expand(self):
        if not self._expanded:
            self._toggle()
            
    def collapse(self):
        if self._expanded and self._collapsible:
            self._toggle()


# ════════════════════════════════════════════════════════════════════
# SHARED MICRO-TRANSITION HELPERS (visual only — no backend coupling)
# ════════════════════════════════════════════════════════════════════

_PILL_ROLES_ATTR = "_pill_role"


def _apply_pill_label(label: QLabel, text: str, fg: str, size: int = 11):
    label.setText(text)
    label.setStyleSheet(
        f"font-size: {size}px; font-weight: 700; color: {fg}; background: transparent; border: none;"
    )


class _PillLabel(QLabel):
    """QLabel pill rendered cleanly by QPainter (single-pass text, exact QFontMetrics sizing)."""

    def __init__(self, text: str = "", parent: Optional[QWidget] = None):
        super().__init__(text, parent)
        self.setAlignment(Qt.AlignCenter)  # type: ignore[arg-type]
        self.setAutoFillBackground(False)
        self._pill_bg = QColor("#F8FAFC")
        self._pill_fg = QColor("#4A5568")
        self._pill_bd = QColor("#DCE3E8")
        self._font = QFont("Segoe UI", 9)
        self._font.setBold(True)
        self.setFixedHeight(24)

    def set_pill(self, text: str, bg: str, fg: str, bd: str):
        self.setText(text)
        self._pill_bg = QColor(bg)
        self._pill_fg = QColor(fg)
        self._pill_bd = QColor(bd)
        self.updateGeometry()
        self.update()

    def sizeHint(self):
        from PyQt5.QtGui import QFontMetrics
        fm = QFontMetrics(self._font)
        w = fm.horizontalAdvance(self.text() or " ") + 22
        return QSize(max(64, w), 24)

    def minimumSizeHint(self):
        return self.sizeHint()

    def paintEvent(self, event):
        # Do NOT call super().paintEvent(event) — QLabel would draw a second overlapping copy!
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)  # type: ignore[arg-type]
        painter.setPen(self._pill_bd)
        painter.setBrush(self._pill_bg)
        painter.drawRoundedRect(self.rect().adjusted(0, 0, -1, -1), 11, 11)
        painter.setPen(self._pill_fg)
        painter.setFont(self._font)
        painter.drawText(self.rect(), Qt.AlignCenter, self.text())  # type: ignore[call-overload,arg-type]
        painter.end()


class TransitionHelper:
    """Buttery-smooth PyQt5 micro-transitions with strict safety guards.

    Contract: every animation stops/replaces any in-flight transition on the
    same widget (rapid-click safe), guards against deleted C++ widgets, and
    detaches the QGraphicsOpacityEffect on `finished` so ClearType subpixel
    text rendering stays razor-sharp at rest.
    """

    _active: Dict[int, Tuple[Any, Any, Any]] = {}
    _slides: Dict[int, Any] = {}

    @staticmethod
    def _alive(widget) -> bool:
        if widget is None:
            return False
        try:
            if _sip is not None and _sip.isdeleted(widget):
                return False
            _ = widget.pos()
            return True
        except RuntimeError:
            return False

    @staticmethod
    def stop(widget):
        """Stop any in-flight fade/rise on *widget* and restore its rest state."""
        if widget is None:
            return
        entry = TransitionHelper._active.pop(id(widget), None)
        if entry is None:
            return
        group, _effect, target_pos = entry
        try:
            group.stop()
        except RuntimeError:
            pass
        if TransitionHelper._alive(widget):
            try:
                if target_pos is not None and widget.width() > 0:
                    widget.move(target_pos)
                widget.setGraphicsEffect(None)
            except RuntimeError:
                pass

    @staticmethod
    def fade_rise(widget, duration: int = 180):
        """Fade in (0→1) + subtle 6px upward settle on the content container."""
        if not TransitionHelper._alive(widget):
            return
        TransitionHelper.stop(widget)
        try:
            effect = QGraphicsOpacityEffect(widget)
            effect.setOpacity(0.0)
            widget.setGraphicsEffect(effect)

            target_pos = widget.pos()
            rise = widget.width() > 0 and widget.height() > 0
            if rise:
                widget.move(target_pos + QPoint(0, 6))

            opacity_anim = QPropertyAnimation(effect, b"opacity", widget)
            opacity_anim.setDuration(duration)
            opacity_anim.setStartValue(0.0)
            opacity_anim.setEndValue(1.0)
            opacity_anim.setEasingCurve(QEasingCurve.OutCubic)  # type: ignore[arg-type]

            group = QParallelAnimationGroup(widget)
            group.addAnimation(opacity_anim)
            if rise:
                pos_anim = QPropertyAnimation(widget, b"pos", widget)
                pos_anim.setDuration(duration)
                pos_anim.setStartValue(target_pos + QPoint(0, 6))
                pos_anim.setEndValue(target_pos)
                pos_anim.setEasingCurve(QEasingCurve.OutCubic)  # type: ignore[arg-type]
                group.addAnimation(pos_anim)

            TransitionHelper._active[id(widget)] = (
                group, effect, target_pos if rise else None,
            )

            def _done(w=widget):
                entry = TransitionHelper._active.pop(id(w), None)
                if not TransitionHelper._alive(w):
                    return
                try:
                    if entry is not None and entry[2] is not None:
                        w.move(entry[2])
                    w.setGraphicsEffect(None)  # keep ClearType crisp at rest
                except RuntimeError:
                    pass

            group.finished.connect(_done)
            group.start()
        except RuntimeError:
            return

    @staticmethod
    def slide_indicator(indicator, rect: QRect, duration: int = 200):
        """Glide the teal tab underline to *rect* (OutCubic, 200 ms default)."""
        if not TransitionHelper._alive(indicator) or rect is None or rect.width() <= 0:
            return
        old = TransitionHelper._slides.pop(id(indicator), None)
        if old is not None:
            try:
                old.stop()
            except RuntimeError:
                pass
        try:
            target = QRect(rect.x(), rect.y(), rect.width(), indicator.height() or 3)
            anim = QPropertyAnimation(indicator, b"geometry", indicator)
            anim.setDuration(duration)
            anim.setStartValue(indicator.geometry())
            anim.setEndValue(target)
            anim.setEasingCurve(QEasingCurve.OutCubic)  # type: ignore[arg-type]
            TransitionHelper._slides[id(indicator)] = anim
            anim.finished.connect(
                lambda a=anim, k=id(indicator): TransitionHelper._slides.pop(k, None)
            )
            anim.start()
        except RuntimeError:
            return

    @staticmethod
    def stop_slide(indicator):
        old = TransitionHelper._slides.pop(id(indicator), None)
        if old is not None:
            try:
                old.stop()
            except RuntimeError:
                pass


class SeverityBar(QWidget):
    """Compact segmented severity bar: 10 discrete 6×8 blocks (spec §B).

    Filled blocks render #EF4444, empty blocks #E2E8F0. Exposes a
    QProgressBar-like ``setValue(0..100)`` surface for drop-in use.
    """

    _BLOCKS = 10
    _FILLED = QColor("#EF4444")
    _EMPTY = QColor("#E2E8F0")

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._value = 0
        self._filled = QColor("#EF4444")
        w = self._BLOCKS * 6 + (self._BLOCKS - 1) * 3
        self.setFixedSize(w, 8)
        self.setToolTip("Severity")

    def set_filled_color(self, hex_color: str):
        self._filled = QColor(hex_color)
        self.update()

    def setValue(self, value: int):
        self._value = max(0, min(100, int(value)))
        self.update()

    def setValueAnimated(self, target_value: int, duration: int = 280):
        target = max(0, min(100, int(target_value)))
        if target == self._value:
            return
        try:
            from PyQt5.QtCore import QVariantAnimation
            anim = QVariantAnimation(self)
            anim.setDuration(duration)
            anim.setStartValue(self._value)
            anim.setEndValue(target)
            anim.setEasingCurve(QEasingCurve.OutCubic)  # type: ignore[arg-type]
            anim.valueChanged.connect(lambda v: self.setValue(int(v)))
            self._bar_anim = anim
            anim.start()
        except Exception:
            self.setValue(target)

    def value(self) -> int:
        return self._value

    def paintEvent(self, event):
        filled = int(round(self._value / 100.0 * self._BLOCKS))
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)  # type: ignore[arg-type]
        painter.setPen(Qt.NoPen)  # type: ignore[arg-type]
        for i in range(self._BLOCKS):
            painter.setBrush(self._filled if i < filled else self._EMPTY)
            painter.drawRoundedRect(i * 9, 0, 6, 8, 1, 1)
        painter.end()
        super().paintEvent(event)


class EvidenceHeader(QFrame):
    """Professional evidence identification header for forensic examination."""
    
    copy_hash_requested = pyqtSignal(str)
    run_all_requested = pyqtSignal()
    
    _COPY_DEFAULT = """
        QPushButton {
            background-color: #FFFFFF; border: 1px solid #DCE3E8;
            border-radius: 4px; padding: 0px 10px;
            font-size: 11px; font-weight: 500; color: #4A5568;
        }
        QPushButton:hover { background-color: #F8FAFC; border-color: #229D91; color: #166860; }
        QPushButton:pressed { background-color: #F3F6F8; }
    """
    _COPY_DONE = """
        QPushButton {
            background-color: #ECFDF5; border: 1px solid #A7F3D0;
            border-radius: 4px; padding: 0px 10px;
            font-size: 11px; font-weight: 600; color: #047857;
        }
    """

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._sha256 = ""
        self._copy_timer = QTimer(self)
        self._copy_timer.setSingleShot(True)
        self._copy_timer.timeout.connect(self._reset_copy_btn)
        self.setStyleSheet("EvidenceHeader { background-color: #FFFFFF; border: 1px solid #DCE3E8; border-radius: 6px; }")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(18, 14, 18, 14)
        layout.setSpacing(0)
        # ── Left zone: CURRENT EVIDENCE (stretch 3) ──
        left = QWidget()
        left_row = QHBoxLayout(left)
        left_row.setContentsMargins(0, 0, 0, 0)
        left_row.setSpacing(12)
        self._type_indicator = QLabel("PDF")
        self._type_indicator.setStyleSheet("background-color: #F1F5F9; color: #4A5568; font-size: 11px; font-weight: 800; border: 1px solid #DCE3E8; border-radius: 6px;")
        self._type_indicator.setFixedSize(42, 42)
        self._type_indicator.setAlignment(Qt.AlignCenter)  # type: ignore[arg-type]
        left_row.addWidget(self._type_indicator, 0, Qt.AlignVCenter)  # type: ignore[arg-type]
        info_col = QVBoxLayout()
        info_col.setSpacing(2)
        info_col.setContentsMargins(0, 0, 0, 0)
        self._kicker = QLabel("CURRENT EVIDENCE")
        self._kicker.setStyleSheet("font-size: 10px; font-weight: 700; color: #71808E; letter-spacing: 0.6px;")
        info_col.addWidget(self._kicker)
        self._filename = QLabel("No document loaded")
        self._filename.setStyleSheet("font-size: 14px; font-weight: 700; color: #17212D;")
        self._filename.setTextFormat(Qt.PlainText)  # type: ignore[arg-type]
        self._filename.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)  # type: ignore[arg-type]
        self._filename.setToolTip("")
        info_col.addWidget(self._filename)
        self._meta_line = QLabel("Open a PDF document to begin forensic examination")
        self._meta_line.setStyleSheet("font-size: 12px; color: #71808E;")
        self._meta_line.setTextFormat(Qt.PlainText)  # type: ignore[arg-type]
        info_col.addWidget(self._meta_line)
        hash_row = QHBoxLayout()
        hash_row.setSpacing(8)
        hash_row.setContentsMargins(0, 0, 0, 0)
        self._hash_label = QLabel("SHA-256: —")
        self._hash_label.setStyleSheet("font-size: 11px; font-weight: 500; color: #4A5568; font-family: 'Consolas', 'Cascadia Code', monospace;")
        self._hash_label.setTextFormat(Qt.PlainText)  # type: ignore[arg-type]
        hash_row.addWidget(self._hash_label)
        self._copy_btn = QPushButton("Copy Hash")
        self._copy_btn.setFixedHeight(24)
        self._copy_btn.setCursor(QCursor(Qt.PointingHandCursor))  # type: ignore[arg-type]
        self._copy_btn.setStyleSheet(self._COPY_DEFAULT)
        self._copy_btn.setToolTip("Copy full SHA-256 hash to clipboard")
        self._copy_btn.clicked.connect(self._on_copy_hash_clicked)
        hash_row.addWidget(self._copy_btn)
        hash_row.addStretch(1)
        info_col.addLayout(hash_row)
        left_row.addLayout(info_col, 1)
        layout.addWidget(left, 3)
        # Vertical divider
        divider = QFrame()
        divider.setFrameShape(QFrame.VLine)  # type: ignore[arg-type]
        divider.setStyleSheet("background-color: #E8EEF3; border: none;")
        divider.setFixedWidth(1)
        layout.addWidget(divider, 0, Qt.AlignVCenter)  # type: ignore[arg-type]
        # ── Right zone: VERDICT + batch action (stretch 2) ──
        right = QWidget()
        right_row = QHBoxLayout(right)
        right_row.setContentsMargins(16, 0, 0, 0)
        right_row.setSpacing(12)
        verdict_col = QVBoxLayout()
        verdict_col.setSpacing(4)
        verdict_col.setContentsMargins(0, 0, 0, 0)
        v_kicker = QLabel("VERDICT")
        v_kicker.setStyleSheet("font-size: 10px; font-weight: 700; color: #71808E; letter-spacing: 0.6px;")
        verdict_col.addWidget(v_kicker)
        self._verdict_pill = _PillLabel("Not Analysed")
        self._verdict_pill.set_pill("Not Analysed", "#F8FAFC", "#4A5568", "#DCE3E8")
        verdict_col.addWidget(self._verdict_pill, 0, Qt.AlignLeft)  # type: ignore[arg-type]
        metrics_row = QHBoxLayout()
        metrics_row.setSpacing(8)
        metrics_row.setContentsMargins(0, 0, 0, 0)
        self._verdict_metrics = QLabel("Risk: —  •  Flags: 0")
        self._verdict_metrics.setStyleSheet("font-size: 12px; font-weight: 500; color: #17212D;")
        metrics_row.addWidget(self._verdict_metrics)
        self._verdict_severity = SeverityBar()
        metrics_row.addWidget(self._verdict_severity, 0, Qt.AlignVCenter)  # type: ignore[arg-type]
        metrics_row.addStretch(1)
        verdict_col.addLayout(metrics_row)
        right_row.addLayout(verdict_col, 1)
        self._run_all_btn = QPushButton("Run All 7 Modules")
        self._run_all_btn.setFixedHeight(36)
        self._run_all_btn.setCursor(QCursor(Qt.PointingHandCursor))  # type: ignore[arg-type]
        self._run_all_btn.setStyleSheet("QPushButton { background-color: #229D91; color: #FFFFFF; border: 1px solid #229D91; border-radius: 6px; padding: 0px 16px; font-size: 12px; font-weight: 700; } QPushButton:hover { background-color: #1B7E74; border-color: #1B7E74; } QPushButton:pressed { background-color: #166860; border-color: #166860; } QPushButton:disabled { background-color: #94A3B8; border-color: #94A3B8; }")
        self._run_all_btn.clicked.connect(self.run_all_requested.emit)
        right_row.addWidget(self._run_all_btn, 0, Qt.AlignVCenter)  # type: ignore[arg-type]
        layout.addWidget(right, 2)
        self._evidence_id = QLabel("")
        self._evidence_id.setVisible(False)
        
    def update_evidence(self, filename: str, file_type: str, file_size: str,
                        sha256: str = "—", evidence_id: str = ""):
        self._filename.setText(filename or "No document loaded")
        self._filename.setToolTip(filename or "")
        self._type_indicator.setText("PDF" if (file_type or "").upper() == "PDF" else ("IMG" if file_type else "PDF"))
        self._sha256 = sha256 if sha256 and sha256 != "—" else ""
        self._hash_label.setText(f"SHA-256: {self._sha256[:20]}..." if self._sha256 else "SHA-256: —")
        self._meta_line.setText("  •  ".join(p for p in [file_size, f"Evidence ID: {evidence_id}" if evidence_id else ""] if p) or "Open a PDF document to begin forensic examination")
        self._evidence_id.setText(evidence_id or "")
        self._reset_copy_btn()

    def _on_copy_hash_clicked(self):
        self.copy_hash_requested.emit(self._sha256)
        if self._sha256:
            try:
                cb = QApplication.clipboard()
                if cb is not None:
                    cb.setText(self._sha256)
            except Exception:
                pass
            self._copy_btn.setText("✓ Copied")
            self._copy_btn.setStyleSheet(self._COPY_DONE)
            self._copy_timer.start(1500)

    def _reset_copy_btn(self):
        try:
            self._copy_btn.setText("Copy Hash")
            self._copy_btn.setStyleSheet(self._COPY_DEFAULT)
        except RuntimeError:
            pass

    def set_verdict(self, verdict: str, risk_score: float = 0.0, flag_count: int = 0):
        v = (verdict or "Not Analysed").strip()
        low = v.lower()
        if "tampering" in low:
            display, fg, bg, bd = "Tampering Indicators Detected", "#B91C1C", "#FEF2F2", "#FECACA"
            self._verdict_severity.set_filled_color("#EF4444")
        elif "authentic" in low or "consistent" in low or "no tampering" in low:
            display, fg, bg, bd = "No Tampering Indicators", "#047857", "#ECFDF5", "#A7F3D0"
            self._verdict_severity.set_filled_color("#229D91")
        elif "minor" in low:
            display, fg, bg, bd = "Minor Anomalies", "#B45309", "#FFFBEB", "#FDE68A"
            self._verdict_severity.set_filled_color("#EF4444")
        elif "inconclusive" in low:
            display, fg, bg, bd = "Inconclusive", "#4A5568", "#F8FAFC", "#DCE3E8"
            self._verdict_severity.set_filled_color("#EF4444")
        else:
            display, fg, bg, bd = "Not Analysed", "#4A5568", "#F8FAFC", "#DCE3E8"
            self._verdict_severity.set_filled_color("#EF4444")
        self._verdict_pill.set_pill(display, bg, fg, bd)
        risk_txt = "—" if low in ("", "not analysed") else f"{float(risk_score):.0f}%"
        self._verdict_metrics.setText(f"Risk: {risk_txt}  •  Flags: {int(flag_count)}")
        target_risk = int(round(float(risk_score))) if low not in ("", "not analysed") else 0
        self._verdict_severity.setValueAnimated(target_risk)
        if low not in ("", "not analysed"):
            self.fade_verdict()

    def get_verdict_pill(self) -> QLabel:
        return self._verdict_pill

    def set_run_all_enabled(self, enabled: bool):
        self._run_all_btn.setEnabled(enabled)

    def set_run_all_busy(self, busy: bool):
        self._run_all_btn.setEnabled(not busy)
        self._run_all_btn.setText("Running…" if busy else "Run All 7 Modules")

    def fade_verdict(self):
        TransitionHelper.fade_rise(self._verdict_pill)
        TransitionHelper.fade_rise(self._verdict_metrics)
        TransitionHelper.fade_rise(self._verdict_severity)

    def set_status(self, status: str, status_type: str = "info"):
        color_map = {
            "verified": (Brand.TEAL, Brand.TEAL_LIGHT),
            "warning": (Colors.WARNING, Colors.WARNING_LIGHT),
            "error": (Colors.ERROR, Colors.ERROR_LIGHT),
            "info": (Text.SECONDARY, Bg.SECONDARY),
        }
        fg, bg = color_map.get(status_type, color_map["info"])
        try:
            self._verdict_pill.set_pill(status, bg, fg, "#DCE3E8")
        except RuntimeError:
            pass


class FindingIndicator(QFrame):
    """Professional forensic finding severity indicator (clipped rect: paint-based)."""

    def __init__(self, severity: str = "info", parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._severity = severity
        self.setAutoFillBackground(False)
        self._colors = self._get_colors()
        self._label_text = severity.upper()
        self._label = QLabel(severity.upper())
        self._label.setStyleSheet("background: transparent; border: none;")
        self._label.setTextFormat(Qt.PlainText)  # type: ignore[arg-type]
        lay = QHBoxLayout(self)
        lay.setContentsMargins(8, 3, 8, 3)
        lay.setSpacing(5)
        self._dot = QLabel("●")
        self._dot.setStyleSheet(f"color: {self._colors['fg']}; font-size: 8px; background: transparent; border: none;")
        _apply_pill_label(self._label, severity.upper(), self._colors["fg"], 10)
        lay.addWidget(self._dot)
        lay.addWidget(self._label)

    def paintEvent(self, event):
        # Do NOT call super().paintEvent(event) — QLabel would draw text twice!
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)  # type: ignore[arg-type]
        painter.setPen(QColor(self._colors["border"]))
        painter.setBrush(QColor(self._colors["bg"]))
        painter.drawRoundedRect(self.rect().adjusted(0, 0, -1, -1), 4, 4)
        painter.end()

    def _get_colors(self) -> Dict[str, str]:
        severity_colors = {
            "info": {"fg": "#64748B", "bg": "#F1F5F9", "border": "#E2E8F0"},
            "low": {"fg": "#059669", "bg": "#ECFDF5", "border": "#D1FAE5"},
            "medium": {"fg": "#D97706", "bg": "#FEF3C7", "border": "#FDE68A"},
            "high": {"fg": "#DC2626", "bg": "#FEE2E2", "border": "#FECACA"},
            "critical": {"fg": "#991B1B", "bg": "#FECACA", "border": "#FCA5A5"},
        }
        return severity_colors.get(self._severity.lower(), severity_colors["info"])


class ForensicFindingCard(QFrame):
    """Professional forensic finding card with proper severity indication."""
    
    details_requested = pyqtSignal()
    
    def __init__(self, finding_id: str, title: str, severity: str = "info",
                 description: str = "", source: str = "", parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._finding_id = finding_id
        self._title = title
        
        self.setStyleSheet(f"""
            ForensicFindingCard {{
                background-color: {Bg.WHITE};
                border: 1px solid {Border.DEFAULT};
                border-radius: 6px;
            }}
            ForensicFindingCard:hover {{
                border-color: {Border.TEAL};
            }}
        """)
        
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(8)
        
        # Header row
        header = QHBoxLayout()
        header.setSpacing(10)
        
        self._indicator = FindingIndicator(severity)
        header.addWidget(self._indicator)
        
        self._id_label = QLabel(finding_id)
        self._id_label.setStyleSheet(f"""
            font-size: 11px;
            font-weight: 600;
            color: {Text.TERTIARY};
        """)
        header.addWidget(self._id_label)
        header.addStretch()
        
        layout.addLayout(header)
        
        # Title
        self._title_label = QLabel(title)
        self._title_label.setStyleSheet(f"""
            font-size: 13px;
            font-weight: 600;
            color: {Text.PRIMARY};
        """)
        self._title_label.setWordWrap(True)
        layout.addWidget(self._title_label)
        
        # Description
        if description:
            self._desc_label = QLabel(description)
            self._desc_label.setStyleSheet(f"""
                font-size: 12px;
                color: {Text.SECONDARY};
            """)
            self._desc_label.setWordWrap(True)
            layout.addWidget(self._desc_label)
        
        # Source
        if source:
            self._source_label = QLabel(f"Source: {source}")
            self._source_label.setStyleSheet(f"""
                font-size: 11px;
                color: {Text.TERTIARY};
            """)
            layout.addWidget(self._source_label)
            
    def set_severity(self, severity: str):
        self._indicator.deleteLater()
        self._indicator = FindingIndicator(severity)


class XmpNamespaceSection(PropertyInspectorSection):
    """Specialized section for XMP namespace display."""
    
    def __init__(self, namespace: str, parent: Optional[QWidget] = None):
        namespace_names = {
            "dc": "Dublin Core",
            "xmp": "XMP Basic",
            "xmpMM": "XMP Media Management",
            "pdf": "PDF",
            "photoshop": "Photoshop",
            "tiff": "TIFF",
            "exif": "EXIF",
        }
        display_name = namespace_names.get(namespace, namespace)
        super().__init__(f"XMP: {display_name}", f"Namespace: {namespace}", parent)
        self._namespace = namespace
        
    def add_xmp_property(self, property_name: str, value: str):
        full_name = f"{self._namespace}:{property_name}" if ":" not in property_name else property_name
        self.add_property(full_name.split(":")[-1], value, "XMP")
