"""
Antordrishti — Reusable Forensic Widgets
Collapsible section, status indicator, labeled slider, info row, document dropzone.
Light forensic workstation theme with clean soft containers and restrained gold accents.
"""

from typing import Optional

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
                border-bottom: 1px solid #F1F5F9;
            }
        """)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # Header
        self._header = QPushButton(f"  {title}")
        self._header.setIcon(get_icon(Icons.EXPAND, "#475569"))
        self._header.setIconSize(QSize(14, 14))
        self._header.setCursor(QCursor(Qt.PointingHandCursor))
        self._header.setStyleSheet("""
            QPushButton {
                background-color: #F8FAFC;
                border: none;
                border-bottom: 1px solid #E2E8F0;
                text-align: left;
                padding: 10px 14px;
                font-size: 12px;
                font-weight: 600;
                color: #0F172A;
                letter-spacing: 0.3px;
            }
            QPushButton:hover {
                background-color: #FAF8F2;
                color: #785F23;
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

    def _toggle(self):
        self._expanded = not self._expanded
        self._content.setVisible(self._expanded)
        icon = Icons.EXPAND if self._expanded else Icons.COLLAPSE
        self._header.setIcon(get_icon(icon, "#475569"))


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
        self._label.setStyleSheet("font-size: 12px; color: #0F172A; font-weight: 500;")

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
        self._label.setStyleSheet("font-size: 12px; color: #475569; font-weight: 500;")

        self._value_label = QLabel(str(default))
        self._value_label.setStyleSheet("font-size: 12px; color: #B08D3A; font-weight: 600;")
        self._value_label.setAlignment(Qt.AlignRight)

        top.addWidget(self._label)
        top.addWidget(self._value_label)
        layout.addLayout(top)

        # Slider with clean styling
        self._slider = QSlider(Qt.Horizontal)
        self._slider.setMinimum(min_val)
        self._slider.setMaximum(max_val)
        self._slider.setValue(default)
        self._slider.setFixedHeight(24)
        self._slider.setCursor(QCursor(Qt.PointingHandCursor))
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
        self._key_label.setStyleSheet("font-size: 12px; color: #64748B; font-weight: 500;")
        if key_width > 0:
            self._key_label.setFixedWidth(key_width)

        self._value_label = QLabel(value)
        self._value_label.setStyleSheet("font-size: 12px; color: #0F172A; font-weight: 600;")
        self._value_label.setWordWrap(True)

        layout.addWidget(self._key_label)
        layout.addWidget(self._value_label, 1)

    def set_value(self, value: str):
        self._value_label.setText(value)

    def set_mono(self):
        """Use monospace font for hashes."""
        self._value_label.setStyleSheet(
            f"font-size: 11px; color: #0F172A; font-weight: 600; "
            f"font-family: '{Fonts.FAMILY_MONO}', '{Fonts.FALLBACK_MONO}';"
        )


class SectionLabel(QLabel):
    """Uppercase section label for panel headers."""

    def __init__(self, text: str, parent: Optional[QWidget] = None):
        super().__init__(text.upper(), parent)
        self.setStyleSheet("""
            font-size: 11px;
            font-weight: 700;
            color: #64748B;
            letter-spacing: 0.6px;
            padding: 4px 0px;
        """)


class Separator(QFrame):
    """Horizontal line separator."""

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setFrameShape(QFrame.HLine)
        self.setStyleSheet("background-color: #E2E8F0; max-height: 1px; margin: 4px 0px; border: none;")


class ActionButton(QPushButton):
    """A styled action button with visual hierarchy: primary, gold, danger, or secondary."""

    def __init__(self, text: str, primary: bool = False,
                 gold: bool = False, danger: bool = False, parent: Optional[QWidget] = None):
        super().__init__(text, parent)
        self.setFixedHeight(34)
        self.setCursor(QCursor(Qt.PointingHandCursor))
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

        if primary:
            self.setProperty("primary", "true")
            self.setStyleSheet("""
                QPushButton {
                    background-color: #0F172A;
                    color: #FFFFFF;
                    border: 2px solid #000000;
                    border-radius: 6px;
                    padding: 5px 14px;
                    font-size: 12px;
                    font-weight: 700;
                }
                QPushButton:hover {
                    background-color: #1E293B;
                    border-color: #B08D3A;
                }
                QPushButton:pressed {
                    background-color: #020617;
                    border-color: #000000;
                }
            """)
        elif gold:
            self.setProperty("gold", "true")
            self.setStyleSheet("""
                QPushButton {
                    background-color: #B08D3A;
                    color: #FFFFFF;
                    border: 1.5px solid #8C6A1D;
                    border-radius: 6px;
                    padding: 5px 14px;
                    font-size: 12px;
                    font-weight: 600;
                }
                QPushButton:hover {
                    background-color: #9E7B2F;
                    border-color: #6E5316;
                }
                QPushButton:pressed {
                    background-color: #785F23;
                }
            """)
        elif danger:
            self.setProperty("danger", "true")
            self.setStyleSheet("""
                QPushButton {
                    background-color: #FFFFFF;
                    color: #DC2626;
                    border: 1.5px solid #FCA5A5;
                    border-radius: 6px;
                    padding: 5px 14px;
                    font-size: 12px;
                    font-weight: 600;
                }
                QPushButton:hover {
                    background-color: #FEF2F2;
                    border-color: #DC2626;
                }
                QPushButton:pressed {
                    background-color: #FEE2E2;
                }
            """)
        else:
            self.setStyleSheet("""
                QPushButton {
                    background-color: #FFFFFF;
                    color: #0F172A;
                    border: 1px solid #CBD5E1;
                    border-radius: 6px;
                    padding: 5px 14px;
                    font-size: 12px;
                    font-weight: 500;
                }
                QPushButton:hover {
                    background-color: #FAF8F2;
                    border-color: #E8DCBE;
                }
                QPushButton:pressed {
                    background-color: #F1F5F9;
                }
            """)


class DocumentTypeCard(QFrame):
    """Interactive hover box for document type selection & opening."""

    clicked = pyqtSignal()

    def __init__(self, title: str, description: str, formats: str, icon_name: str, parent=None):
        super().__init__(parent)
        self.setCursor(QCursor(Qt.PointingHandCursor))
        self.setFixedHeight(128)
        self.setStyleSheet("""
            DocumentTypeCard {
                background-color: #FFFFFF;
                border: 1px solid #D5DCE5;
                border-radius: 6px;
                padding: 12px;
            }
            DocumentTypeCard:hover {
                background-color: #F8F3E9;
                border: 1px solid #A77B35;
            }
        """)

        layout = QVBoxLayout(self)
        layout.setAlignment(Qt.AlignCenter)
        layout.setSpacing(4)

        # Icon
        icon_lbl = QLabel()
        icon_lbl.setPixmap(get_icon(icon_name, "#A77B35", 26).pixmap(QSize(26, 26)))
        icon_lbl.setAlignment(Qt.AlignCenter)
        layout.addWidget(icon_lbl)

        # Title
        t_lbl = QLabel(title)
        t_lbl.setStyleSheet("font-size: 14px; font-weight: 700; color: #202B3C;")
        t_lbl.setAlignment(Qt.AlignCenter)
        layout.addWidget(t_lbl)

        # Description
        d_lbl = QLabel(description)
        d_lbl.setStyleSheet("font-size: 12px; color: #64748B;")
        d_lbl.setAlignment(Qt.AlignCenter)
        layout.addWidget(d_lbl)

        # Formats badge
        f_lbl = QLabel(formats)
        f_lbl.setStyleSheet("""
            font-size: 11px; font-weight: 600;
            color: #78350F;
            background-color: #F8F3E9;
            border: 1px solid #E5E9EF;
            border-radius: 4px;
            padding: 2px 8px;
        """)
        f_lbl.setAlignment(Qt.AlignCenter)
        layout.addWidget(f_lbl)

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
        main_layout.setAlignment(Qt.AlignCenter)
        main_layout.setContentsMargins(30, 30, 30, 30)

        self.drop_area = QFrame()
        self.drop_area.setObjectName("DropArea")
        self.drop_area.setMinimumSize(520, 280)
        drop_layout = QVBoxLayout(self.drop_area)
        drop_layout.setAlignment(Qt.AlignCenter)
        drop_layout.setSpacing(16)

        # Header Title
        title_box = QVBoxLayout()
        title_box.setSpacing(6)

        main_title = QLabel("OPEN EVIDENCE DOCUMENT")
        main_title.setStyleSheet("font-size: 16px; font-weight: 700; color: #0F172A; letter-spacing: 0.5px;")
        main_title.setAlignment(Qt.AlignCenter)
        title_box.addWidget(main_title)

        sub_title = QLabel("Drag & drop an image or PDF, or browse files to begin examination.")
        sub_title.setStyleSheet("font-size: 12px; color: #64748B; font-weight: 400;")
        sub_title.setAlignment(Qt.AlignCenter)
        title_box.addWidget(sub_title)

        drop_layout.addLayout(title_box)

        # Browse Button
        self.btn_browse = QPushButton("Browse Files")
        self.btn_browse.setCursor(QCursor(Qt.PointingHandCursor))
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
        btn_layout.setAlignment(Qt.AlignCenter)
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
        layout.setAlignment(Qt.AlignCenter)
        layout.setSpacing(Spacing.MD)

        if icon_name:
            icon_label = QLabel()
            icon_label.setPixmap(
                get_icon(icon_name, "#94A3B8", 40).pixmap(QSize(40, 40))
            )
            icon_label.setAlignment(Qt.AlignCenter)
            layout.addWidget(icon_label)

        title_label = QLabel(title)
        title_label.setStyleSheet(
            "font-size: 15px; font-weight: 700; color: #0F172A;"
        )
        title_label.setAlignment(Qt.AlignCenter)
        layout.addWidget(title_label)

        if message:
            msg_label = QLabel(message)
            msg_label.setStyleSheet("font-size: 12px; color: #64748B;")
            msg_label.setAlignment(Qt.AlignCenter)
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
