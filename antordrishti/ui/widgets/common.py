"""
Antordrishti — Reusable Forensic Widgets
Collapsible section, status indicator, labeled slider, info row, document dropzone.
Light forensic workstation theme with clean soft containers and restrained gold accents.
"""

from typing import Optional, cast

from PyQt5.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLayout, QLabel, QPushButton,
    QFrame, QSlider, QSizePolicy, QGridLayout
)
from PyQt5.QtCore import Qt, pyqtSignal, QSize
from PyQt5.QtGui import QCursor, QDragEnterEvent, QDropEvent

from app.theme import Colors, Fonts, Spacing
from app.resources import get_icon, Icons


class CollapsibleSection(QWidget):
    """A collapsible section with a clean light header and white content area."""

    def __init__(self, title: str, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setAttribute(Qt.WA_StyledBackground, True)  # type: ignore[arg-type]
        self._expanded = True

        self.setStyleSheet("""
            CollapsibleSection {
                background-color: #FFFFFF;
                border-bottom: 1px solid #F3F5F7;
            }
        """)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # Header
        self._header = QPushButton(f"  {title}")
        self._header.setIcon(get_icon(Icons.EXPAND, "#687786"))
        self._header.setIconSize(QSize(14, 14))
        self._header.setCursor(QCursor(Qt.PointingHandCursor))
        self._header.setStyleSheet("""
            QPushButton {
                background-color: #F8FAFC;
                border: none;
                border-bottom: 1px solid #DCE3E8;
                text-align: left;
                padding: 10px 14px;
                font-size: 12px;
                font-weight: 600;
                color: #17212D;
                letter-spacing: 0.3px;
            }
            QPushButton:hover {
                background-color: #EAF4F3;
                color: #127A73;
            }
        """)
        self._header.clicked.connect(self._toggle)
        layout.addWidget(self._header)

        # Content Container
        self._content = QWidget()
        self._content.setAttribute(Qt.WA_StyledBackground, True)  # type: ignore[arg-type]
        self._content.setStyleSheet("background-color: #FFFFFF;")
        self._content_layout = QVBoxLayout(self._content)
        self._content_layout.setContentsMargins(14, 12, 14, 14)
        self._content_layout.setSpacing(10)
        layout.addWidget(self._content)

    def add_widget(self, widget: QWidget):
        """Add a widget to the content area."""
        self._content_layout.addWidget(widget)

    def add_layout(self, layout: QLayout):
        """Add a layout to the content area."""
        self._content_layout.addLayout(layout)

    def content_layout(self) -> QVBoxLayout:
        return self._content_layout

    def set_expanded(self, expanded: bool):
        """Expand or collapse the section content."""
        self._expanded = bool(expanded)
        self._content.setVisible(self._expanded)
        icon = Icons.EXPAND if self._expanded else Icons.COLLAPSE
        self._header.setIcon(get_icon(icon, "#475569"))

    def expand(self):
        """Expand the section."""
        self.set_expanded(True)

    def collapse(self):
        """Collapse the section."""
        self.set_expanded(False)

    def is_expanded(self) -> bool:
        """Return True if section is currently expanded."""
        return self._expanded

    def _toggle(self):
        self.set_expanded(not self._expanded)


class StatusIndicator(QWidget):
    """A colored dot with label for compact status display."""

    def __init__(self, text: str = "", status: str = "ready", parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setAttribute(Qt.WA_StyledBackground, True)  # type: ignore[arg-type]
        self.setStyleSheet("background-color: transparent;")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        self._dot = QLabel("●")
        self._dot.setFixedWidth(12)
        self._label = QLabel(text)
        self._label.setStyleSheet("font-size: 12px; color: #17212D; font-weight: 500;")

        layout.addWidget(self._dot)
        layout.addWidget(self._label)
        layout.addStretch()

        self.set_status(status)

    def set_status(self, status: str):
        """Set status: 'ready', 'warning', 'error', 'pending', 'verified', 'processing'."""
        color_map = {
            "ready": Colors.SUCCESS,
            "verified": Colors.SUCCESS,
            "warning": Colors.WARNING,
            "error": Colors.ERROR,
            "pending": Colors.TEXT_TERTIARY,
            "processing": Colors.ACCENT,
        }
        color = color_map.get(status.lower(), Colors.TEXT_TERTIARY)
        self._dot.setStyleSheet(f"color: {color}; font-size: 11px;")

    def set_text(self, text: str):
        self._label.setText(text)


class LabeledSlider(QWidget):
    """A clean slider with label and current value display."""

    value_changed = pyqtSignal(int)

    def __init__(self, label: str, min_val: int = 0, max_val: int = 100,
                 default: int = 50, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setAttribute(Qt.WA_StyledBackground, True)  # type: ignore[arg-type]
        self.setStyleSheet("background-color: transparent;")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 2, 0, 4)
        layout.setSpacing(3)

        # Top row: label + value
        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        self._label = QLabel(label)
        self._label.setStyleSheet("font-size: 12px; color: #4A5568; font-weight: 500;")

        self._value_label = QLabel(str(default))
        self._value_label.setStyleSheet("font-size: 12px; color: #229D91; font-weight: 600;")
        self._value_label.setAlignment(cast(Qt.AlignmentFlag, Qt.AlignmentFlag.AlignRight))

        top.addWidget(self._label)
        top.addWidget(self._value_label)
        layout.addLayout(top)

        # Slider with clean styling
        self._slider = QSlider(cast(Qt.Orientation, Qt.Orientation.Horizontal))
        self._slider.setMinimum(min_val)
        self._slider.setMaximum(max_val)
        self._slider.setValue(default)
        self._slider.setFixedHeight(24)
        self._slider.setCursor(QCursor(cast(Qt.CursorShape, Qt.CursorShape.PointingHandCursor)))
        self._slider.valueChanged.connect(self._on_change)
        layout.addWidget(self._slider)

    def _on_change(self, value: int):
        self._value_label.setText(str(value))
        self.value_changed.emit(value)

    def value(self) -> int:
        return self._slider.value()

    def set_value(self, value: int):
        self._slider.setValue(value)


class InfoRow(QWidget):
    """A key-value display row for inspector panels with high readability."""

    def __init__(self, key: str, value: str = "—", parent: Optional[QWidget] = None, key_width: int = 95):
        super().__init__(parent)
        self.setAttribute(Qt.WA_StyledBackground, True)  # type: ignore[arg-type]
        self.setStyleSheet("background-color: transparent;")

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 3, 0, 3)
        layout.setSpacing(8)

        self._key_label = QLabel(key)
        self._key_label.setStyleSheet("font-size: 11.5px; color: #71808E; font-weight: 500;")
        if key_width > 0:
            self._key_label.setFixedWidth(key_width)

        self._value_label = QLabel(value)
        self._value_label.setStyleSheet("font-size: 12px; color: #17212D; font-weight: 600;")
        self._value_label.setWordWrap(True)

        layout.addWidget(self._key_label)
        layout.addWidget(self._value_label, 1)

    def set_value(self, value: str):
        self._value_label.setText(value)

    def set_mono(self):
        """Use monospace font for hashes."""
        self._value_label.setStyleSheet(
            f"font-size: 11px; color: #17212D; font-weight: 600; "
            f"font-family: '{Fonts.FAMILY_MONO}', '{Fonts.FALLBACK_MONO}', monospace;"
        )


class SectionLabel(QLabel):
    """Uppercase section label for panel headers."""

    def __init__(self, text: str, parent: Optional[QWidget] = None):
        super().__init__(text.upper(), parent)
        self.setStyleSheet("""
            font-size: 11px;
            font-weight: 700;
            color: #71808E;
            letter-spacing: 0.6px;
            padding: 4px 0px;
        """)


class Separator(QFrame):
    """Horizontal line separator."""

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setFrameShape(cast(QFrame.Shape, QFrame.Shape.HLine))
        self.setStyleSheet("background-color: #E8EEF3; max-height: 1px; margin: 4px 0px; border: none;")


class ActionButton(QPushButton):
    """A styled action button with visual hierarchy: primary, gold, danger, or secondary."""

    def __init__(self, text: str, primary: bool = False,
                 gold: bool = False, danger: bool = False, parent: Optional[QWidget] = None):
        super().__init__(text, parent)
        self.setFixedHeight(34)
        self.setCursor(QCursor(cast(Qt.CursorShape, Qt.CursorShape.PointingHandCursor)))
        self.setSizePolicy(
            cast(QSizePolicy.Policy, QSizePolicy.Policy.Expanding),
            cast(QSizePolicy.Policy, QSizePolicy.Policy.Fixed),
        )

        if primary:
            self.setProperty("primary", "true")
            self.setStyleSheet("""
                QPushButton {
                    background-color: #168F86;
                    color: #FFFFFF;
                    border: 1px solid #127A73;
                    border-radius: 5px;
                    padding: 5px 14px;
                    font-size: 12px;
                    font-weight: 600;
                }
                QPushButton:hover {
                    background-color: #127A73;
                    border-color: #0F6560;
                }
                QPushButton:pressed {
                    background-color: #0F6560;
                }
            """)
        elif gold:
            self.setProperty("gold", "true")
            self.setStyleSheet("""
                QPushButton {
                    background-color: #C68A32;
                    color: #FFFFFF;
                    border: 1px solid #A87528;
                    border-radius: 5px;
                    padding: 5px 14px;
                    font-size: 12px;
                    font-weight: 600;
                }
                QPushButton:hover {
                    background-color: #A87528;
                }
                QPushButton:pressed {
                    background-color: #8A6120;
                }
            """)
        elif danger:
            self.setProperty("danger", "true")
            self.setStyleSheet("""
                QPushButton {
                    background-color: #FFFFFF;
                    color: #B94A48;
                    border: 1px solid #FCA5A5;
                    border-radius: 5px;
                    padding: 5px 14px;
                    font-size: 12px;
                    font-weight: 600;
                }
                QPushButton:hover {
                    background-color: #FEF2F2;
                    border-color: #B94A48;
                }
                QPushButton:pressed {
                    background-color: #FEE2E2;
                }
            """)
        else:
            self.setStyleSheet("""
                QPushButton {
                    background-color: #FFFFFF;
                    color: #17212D;
                    border: 1px solid #DCE3E8;
                    border-radius: 5px;
                    padding: 5px 14px;
                    font-size: 12px;
                    font-weight: 500;
                }
                QPushButton:hover {
                    background-color: #F8FAFC;
                    border-color: #CBD5E1;
                }
                QPushButton:pressed {
                    background-color: #F3F5F7;
                }
            """)


class DocumentTypeCard(QFrame):
    """Interactive action card for document type selection & opening."""

    clicked = pyqtSignal()

    def __init__(self, title: str, description: str, formats: str, icon_name: str, parent=None):
        super().__init__(parent)
        self._icon_name = icon_name
        self.setCursor(QCursor(cast(Qt.CursorShape, Qt.CursorShape.PointingHandCursor)))
        self.setFixedHeight(90)
        self.setAttribute(cast(Qt.WidgetAttribute, Qt.WidgetAttribute.WA_StyledBackground), True)
        self._hovered = False

        self.setStyleSheet("""
            DocumentTypeCard {
                background-color: #FFFFFF;
                border: 1px solid #DCE3E8;
                border-radius: 8px;
            }
            DocumentTypeCard:hover {
                background-color: #F4FFFE;
                border: 1.5px solid #168F86;
            }
        """)

        row = QHBoxLayout(self)
        row.setContentsMargins(18, 0, 20, 0)
        row.setSpacing(16)

        # ── Left: icon in a tinted circle ──────────────────────
        icon_wrap = QLabel()
        icon_wrap.setFixedSize(48, 48)
        icon_wrap.setAlignment(cast(Qt.AlignmentFlag, Qt.AlignmentFlag.AlignCenter))
        icon_wrap.setStyleSheet("""
            background-color: #EAF4F3;
            border-radius: 24px;
        """)
        icon_wrap.setPixmap(get_icon(icon_name, "#168F86", 22).pixmap(QSize(22, 22)))
        row.addWidget(icon_wrap)

        # ── Centre: text stack ──────────────────────────────────
        text_col = QVBoxLayout()
        text_col.setSpacing(3)
        text_col.setContentsMargins(0, 0, 0, 0)

        t_lbl = QLabel(title)
        t_lbl.setStyleSheet("font-size: 13px; font-weight: 700; color: #17212D;")
        text_col.addWidget(t_lbl)

        d_lbl = QLabel(description)
        d_lbl.setStyleSheet("font-size: 11px; color: #8A9BAB;")
        text_col.addWidget(d_lbl)

        # Format tags row
        tag_row = QHBoxLayout()
        tag_row.setSpacing(5)
        tag_row.setContentsMargins(0, 2, 0, 0)
        for tag in [t.strip() for t in formats.replace("•", " ").split() if t.strip()]:
            tag_lbl = QLabel(tag)
            tag_lbl.setStyleSheet("""
                font-size: 9px; font-weight: 700;
                color: #168F86;
                background-color: #EAF4F3;
                border-radius: 3px;
                padding: 1px 6px;
            """)
            tag_row.addWidget(tag_lbl)
        tag_row.addStretch()
        text_col.addLayout(tag_row)

        row.addLayout(text_col, 1)

        # ── Right: arrow ───────────────────────────────────────
        arrow = QLabel("›")
        arrow.setStyleSheet("font-size: 22px; color: #C5D1DA; font-weight: 300;")
        arrow.setAlignment(cast(Qt.AlignmentFlag, Qt.AlignmentFlag.AlignCenter))
        row.addWidget(arrow)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.clicked.emit()
        else:
            super().mousePressEvent(event)


class DocumentDropZoneWidget(QWidget):
    """Spacious clean dropzone for image and PDF evidence."""

    open_image_clicked = pyqtSignal()
    open_pdf_clicked = pyqtSignal()
    file_dropped = pyqtSignal(str)

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setAcceptDrops(True)
        self.setAttribute(Qt.WA_StyledBackground, True)  # type: ignore[arg-type]
        self.setStyleSheet("""
            DocumentDropZoneWidget {
                background-color: #F8FAFC;
            }
            QFrame#DropArea {
                background-color: #FFFFFF;
                border: 2px dashed #CBD5E1;
                border-radius: 12px;
            }
            QFrame#DropArea:hover {
                border: 2px dashed #B08D3A;
                background-color: #FAF4E6;
            }
        """)

        main_layout = QVBoxLayout(self)
        main_layout.setAlignment(cast(Qt.AlignmentFlag, Qt.AlignmentFlag.AlignCenter))
        main_layout.setContentsMargins(30, 30, 30, 30)

        self.drop_area = QFrame()
        self.drop_area.setObjectName("DropArea")
        self.drop_area.setMinimumSize(520, 280)
        drop_layout = QVBoxLayout(self.drop_area)
        drop_layout.setAlignment(cast(Qt.AlignmentFlag, Qt.AlignmentFlag.AlignCenter))
        drop_layout.setSpacing(16)

        # Header Title
        title_box = QVBoxLayout()
        title_box.setSpacing(6)

        main_title = QLabel("OPEN EVIDENCE DOCUMENT")
        main_title.setStyleSheet("font-size: 16px; font-weight: 700; color: #0F172A; letter-spacing: 0.5px;")
        main_title.setAlignment(cast(Qt.AlignmentFlag, Qt.AlignmentFlag.AlignCenter))
        title_box.addWidget(main_title)

        sub_title = QLabel("Drag & drop an image or PDF, or browse files to begin examination.")
        sub_title.setStyleSheet("font-size: 12px; color: #64748B; font-weight: 400;")
        sub_title.setAlignment(cast(Qt.AlignmentFlag, Qt.AlignmentFlag.AlignCenter))
        title_box.addWidget(sub_title)

        drop_layout.addLayout(title_box)

        # Browse Button
        self.btn_browse = QPushButton("Browse Files")
        self.btn_browse.setCursor(QCursor(cast(Qt.CursorShape, Qt.CursorShape.PointingHandCursor)))
        self.btn_browse.setFixedSize(140, 34)
        self.btn_browse.setStyleSheet("""
            QPushButton {
                background-color: #0F172A;
                color: #FFFFFF;
                border: 1px solid #0F172A;
                border-radius: 4px;
                font-size: 12px;
                font-weight: 600;
            }
            QPushButton:hover {
                background-color: #1E293B;
                border-color: #B08D3A;
            }
        """)
        self.btn_browse.clicked.connect(self._on_browse_clicked)

        btn_layout = QHBoxLayout()
        btn_layout.setAlignment(cast(Qt.AlignmentFlag, Qt.AlignmentFlag.AlignCenter))
        btn_layout.addWidget(self.btn_browse)
        drop_layout.addLayout(btn_layout)

        main_layout.addWidget(self.drop_area)

    def _on_browse_clicked(self):
        from PyQt5.QtWidgets import QFileDialog
        path, _ = QFileDialog.getOpenFileName(
            self, "Open Evidence Document", "",
            "Supported Files (*.pdf *.png *.jpg *.jpeg *.bmp *.tiff *.tif *.webp);;All Files (*.*)"
        )
        if path:
            self.file_dropped.emit(path)

    def dragEnterEvent(self, event: QDragEnterEvent):
        if event.mimeData().hasUrls():
            urls = event.mimeData().urls()
            if urls:
                path = urls[0].toLocalFile().lower()
                if any(path.endswith(ext) for ext in [".pdf", ".png", ".jpg", ".jpeg", ".bmp", ".tiff", ".tif", ".webp"]):
                    event.acceptProposedAction()
                    self.drop_area.setStyleSheet("""
                        QFrame#DropArea {
                            border: 1px dashed #B08D3A;
                            background-color: #FAF4E6;
                            border-radius: 8px;
                        }
                    """)
                    return
        event.ignore()

    def dragLeaveEvent(self, event):
        self.drop_area.setStyleSheet("""
            QFrame#DropArea {
                background-color: #FFFFFF;
                border: 1px dashed #CBD5E1;
                border-radius: 8px;
            }
            QFrame#DropArea:hover {
                border: 1px dashed #B08D3A;
                background-color: #FAF4E6;
            }
        """)
        super().dragLeaveEvent(event)

    def dropEvent(self, event: QDropEvent):
        self.dragLeaveEvent(None)
        if event.mimeData().hasUrls():
            path = event.mimeData().urls()[0].toLocalFile()
            self.file_dropped.emit(path)
            event.acceptProposedAction()


class EmptyStateWidget(QWidget):
    """Placeholder widget for empty/disconnected states."""

    def __init__(self, title: str = "No Document Loaded",
                 message: str = "", icon_name: Optional[str] = None, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setAttribute(Qt.WA_StyledBackground, True)  # type: ignore[arg-type]
        self.setStyleSheet("background-color: #F8FAFC;")

        layout = QVBoxLayout(self)
        layout.setAlignment(cast(Qt.AlignmentFlag, Qt.AlignmentFlag.AlignCenter))
        layout.setSpacing(Spacing.MD)

        if icon_name:
            icon_label = QLabel()
            icon_label.setPixmap(
                get_icon(icon_name, "#94A3B8", 40).pixmap(QSize(40, 40))
            )
            icon_label.setAlignment(cast(Qt.AlignmentFlag, Qt.AlignmentFlag.AlignCenter))
            layout.addWidget(icon_label)

        title_label = QLabel(title)
        title_label.setStyleSheet(
            "font-size: 15px; font-weight: 700; color: #0F172A;"
        )
        title_label.setAlignment(cast(Qt.AlignmentFlag, Qt.AlignmentFlag.AlignCenter))
        layout.addWidget(title_label)

        if message:
            msg_label = QLabel(message)
            msg_label.setStyleSheet("font-size: 12px; color: #64748B;")
            msg_label.setAlignment(cast(Qt.AlignmentFlag, Qt.AlignmentFlag.AlignCenter))
            msg_label.setWordWrap(True)
            layout.addWidget(msg_label)


class EngineNotConnectedWidget(EmptyStateWidget):
    """Standard 'engine not connected' placeholder."""

    def __init__(self, engine_name: str = "Analysis", parent: Optional[QWidget] = None):
        super().__init__(
            title=f"{engine_name} Engine Not Connected",
            message=(
                "The analysis backend is not active in this session.\n"
                "This module will be fully functional when the engine is connected."
            ),
            icon_name=Icons.INFO,
            parent=parent,
        )
