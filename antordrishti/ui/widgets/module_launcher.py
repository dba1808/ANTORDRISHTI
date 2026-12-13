"""
ANTORDRISHTI module launcher with frosted glassmorphism cards and smooth hover transitions.
"""

from typing import Optional, cast
from PyQt5.QtCore import (
    Qt, pyqtSignal, QPropertyAnimation, QEasingCurve, QParallelAnimationGroup, QPointF
)
from PyQt5.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QGridLayout, QLabel, QFrame,
    QGraphicsDropShadowEffect, QSizePolicy, QScrollArea
)
from PyQt5.QtGui import QCursor, QColor

from app.resources import get_icon, Icons


class ModuleCard(QFrame):
    selected = pyqtSignal(str)

    def __init__(self, module_id: str, title: str, description: str,
                 icon_name: str, active: bool = True, accent: str = "#229D91", parent=None):
        super().__init__(parent)
        self.module_id = module_id
        self._active = active
        self._accent = accent
        self.setCursor(
            QCursor(
                cast(
                    Qt.CursorShape,
                    Qt.CursorShape.PointingHandCursor if active else Qt.CursorShape.ArrowCursor,
                )
            )
        )
        self.setMinimumSize(210, 175)
        self.setMaximumWidth(460)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setEnabled(active)

        bg = "rgba(255, 255, 255, 0.86)" if active else "rgba(248, 250, 252, 0.72)"
        border = "rgba(220, 227, 232, 0.95)" if active else "rgba(220, 227, 232, 0.65)"
        self.setStyleSheet(
            f"""
            ModuleCard {{
                background-color: {bg};
                border: 1px solid {border};
                border-radius: 12px;
            }}
            ModuleCard:enabled:hover {{
                background-color: rgba(255, 255, 255, 0.96);
                border: 1px solid {accent};
            }}
            """
        )

        # Subtle frosted card elevation shadow
        self._shadow = QGraphicsDropShadowEffect(self)
        self._shadow.setBlurRadius(18 if active else 8)
        self._shadow.setOffset(0, 4 if active else 2)
        self._shadow.setColor(QColor(23, 33, 45, 18 if active else 8))
        self.setGraphicsEffect(self._shadow)

        self._hover_anim: Optional[QParallelAnimationGroup] = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 20, 22, 18)
        layout.setSpacing(10)

        # Top row: frosted icon badge + status pill
        top_row = QHBoxLayout()
        top_row.setContentsMargins(0, 0, 0, 0)
        top_row.setSpacing(12)

        icon_badge = QFrame()
        icon_badge.setFixedSize(42, 42)
        badge_bg = "rgba(34, 157, 145, 0.12)" if active else "rgba(148, 163, 184, 0.12)"
        badge_bd = "rgba(34, 157, 145, 0.25)" if active else "rgba(203, 213, 225, 0.5)"
        icon_badge.setStyleSheet(
            f"""
            QFrame {{
                background-color: {badge_bg};
                border: 1px solid {badge_bd};
                border-radius: 10px;
            }}
            """
        )
        badge_layout = QHBoxLayout(icon_badge)
        badge_layout.setContentsMargins(0, 0, 0, 0)
        icon_lbl = QLabel()
        icon_lbl.setStyleSheet("background: transparent; border: none;")
        icon_lbl.setAlignment(cast(Qt.AlignmentFlag, Qt.AlignmentFlag.AlignCenter))
        icon_lbl.setPixmap(get_icon(icon_name, accent if active else "#94A3B8", 22).pixmap(22, 22))
        badge_layout.addWidget(icon_lbl)
        top_row.addWidget(icon_badge)

        top_row.addStretch()

        status_pill = QFrame()
        status_pill.setFixedHeight(24)
        pill_bg = "rgba(232, 245, 244, 0.9)" if active else "rgba(238, 242, 245, 0.85)"
        pill_bd = "#B8E2DE" if active else "#DCE3E8"
        pill_fg = "#1B7E74" if active else "#71808E"
        status_pill.setStyleSheet(
            f"""
            QFrame {{
                background-color: {pill_bg};
                border: 1px solid {pill_bd};
                border-radius: 12px;
            }}
            """
        )
        pill_layout = QHBoxLayout(status_pill)
        pill_layout.setContentsMargins(9, 0, 9, 0)
        pill_layout.setSpacing(5)

        pill_icon = QLabel()
        pill_icon.setStyleSheet("background: transparent; border: none;")
        pill_icon.setPixmap(
            get_icon(
                "mdi.arrow-right-circle-outline" if active else "mdi.clock-outline",
                pill_fg,
                12,
            ).pixmap(12, 12)
        )
        pill_layout.addWidget(pill_icon)

        status_txt = QLabel("OPEN MODULE" if active else "COMING SOON")
        status_txt.setStyleSheet(
            f"background: transparent; border: none; color: {pill_fg}; "
            "font-size: 10px; font-weight: 700; letter-spacing: 0.6px;"
        )
        pill_layout.addWidget(status_txt)
        top_row.addWidget(status_pill)

        layout.addLayout(top_row)

        title_label = QLabel(title)
        title_label.setStyleSheet(
            "background: transparent; border: none; "
            "font-size: 17px; font-weight: 700; "
            f"color: {'#17212D' if active else '#71808E'};"
        )
        layout.addWidget(title_label)

        description_label = QLabel(description)
        description_label.setWordWrap(True)
        description_label.setStyleSheet(
            "background: transparent; border: none; "
            f"font-size: 12px; line-height: 1.4; color: {'#4A5568' if active else '#71808E'};"
        )
        layout.addWidget(description_label)
        layout.addStretch()

    def _animate_shadow(self, target_blur: float, target_y: float) -> None:
        if not self._active:
            return
        if self._hover_anim is not None:
            self._hover_anim.stop()
        group = QParallelAnimationGroup(self)

        blur_anim = QPropertyAnimation(self._shadow, b"blurRadius", group)
        blur_anim.setDuration(180)
        blur_anim.setStartValue(self._shadow.blurRadius())
        blur_anim.setEndValue(target_blur)
        blur_anim.setEasingCurve(cast(QEasingCurve.Type, QEasingCurve.Type.OutCubic))

        offset_anim = QPropertyAnimation(self._shadow, b"offset", group)
        offset_anim.setDuration(180)
        offset_anim.setStartValue(self._shadow.offset())
        offset_anim.setEndValue(QPointF(0.0, target_y))
        offset_anim.setEasingCurve(cast(QEasingCurve.Type, QEasingCurve.Type.OutCubic))

        group.addAnimation(blur_anim)
        group.addAnimation(offset_anim)
        self._hover_anim = group
        group.start()

    def enterEvent(self, a0) -> None:
        self._animate_shadow(28.0, 8.0)
        super().enterEvent(a0)

    def leaveEvent(self, a0) -> None:
        self._animate_shadow(18.0, 4.0)
        super().leaveEvent(a0)

    def mousePressEvent(self, a0):
        if self.isEnabled():
            self.selected.emit(self.module_id)
        super().mousePressEvent(a0)


class ModuleLauncher(QWidget):
    module_selected = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(
            cast(Qt.WidgetAttribute, Qt.WidgetAttribute.WA_StyledBackground), True
        )
        self.setStyleSheet(
            """
            ModuleLauncher {
                background: qlineargradient(
                    x1:0, y1:0, x2:1, y2:1,
                    stop:0 #F3F6F8,
                    stop:0.55 #EDF3F6,
                    stop:1 #E8F1F2
                );
            }
            """
        )

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(
            cast(Qt.ScrollBarPolicy, Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        )
        scroll.setStyleSheet("QScrollArea, QScrollArea > QWidget > QWidget { background: transparent; }")

        content = QWidget()
        layout = QVBoxLayout(content)
        layout.setContentsMargins(26, 26, 26, 24)
        layout.setSpacing(8)

        header = QLabel("WORKSPACES")
        header.setStyleSheet(
            "font-size: 11px; font-weight: 700; color: #229D91; "
            "letter-spacing: 1.3px; background: transparent;"
        )
        layout.addWidget(header)

        title = QLabel("Select an examination module")
        title.setStyleSheet(
            "font-size: 24px; font-weight: 700; color: #17212D; background: transparent;"
        )
        layout.addWidget(title)

        subtitle = QLabel(
            "Open a focused forensic workspace for digital image or questioned document evidence."
        )
        subtitle.setStyleSheet(
            "font-size: 13px; color: #4A5568; background: transparent; margin-bottom: 12px;"
        )
        layout.addWidget(subtitle)

        grid = QGridLayout()
        grid.setSpacing(20)
        grid.setContentsMargins(0, 8, 0, 0)

        image_card = ModuleCard(
            "image",
            "Image Forensics",
            "Examination of digital images, EXIF/GPS metadata, integrity hashes, histograms, ELA, and manipulation traces.",
            Icons.IMAGE_FORENSICS,
            True,
            "#229D91",
        )
        pdf_card = ModuleCard(
            "pdf",
            "PDF Forensics",
            "Examination of PDF structure, embedded streams, metadata, multilingual OCR, and typography/signature anomalies.",
            Icons.DOCUMENT,
            True,
            "#1A73B5",
        )
        voice_card = ModuleCard(
            "voice",
            "Voice Forensics",
            "Audio authenticity, spectral tampering detection, and voice evidence examination.",
            Icons.MIC if hasattr(Icons, "MIC") else "mdi.microphone-outline",
            False,
            "#71808E",
        )
        video_card = ModuleCard(
            "video",
            "Video Forensics",
            "Frame-level integrity verification, temporal splicing, and video evidence analysis.",
            Icons.CAMERA,
            False,
            "#71808E",
        )

        cards = (image_card, pdf_card, voice_card, video_card)
        for idx, card in enumerate(cards):
            card.selected.connect(self.module_selected.emit)
            grid.addWidget(card, idx // 2, idx % 2)

        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        layout.addLayout(grid)
        layout.addStretch()

        scroll.setWidget(content)
        outer.addWidget(scroll)
