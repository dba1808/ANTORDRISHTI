"""
Antordrishti — File Info & Metadata Inspector Section
"""

from PyQt5.QtWidgets import QWidget, QVBoxLayout, QLabel, QSizePolicy
from PyQt5.QtCore import Qt, QSize
from PyQt5.QtGui import QPainter, QFontMetrics
from ui.widgets.common import CollapsibleSection, InfoRow, SectionLabel, Separator


class _ElidedValueLabel(QLabel):
    """Single-line elided value label that preserves full text() and tooltip without horizontal overflow."""

    def __init__(self, text: str = "—", elide_mode=Qt.ElideMiddle, parent=None):
        super().__init__(text, parent)
        self._full_text = text
        self._elide_mode = elide_mode
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        self.setMinimumWidth(40)
        self.setTextInteractionFlags(Qt.TextSelectableByMouse)

    def setText(self, text: str):
        self._full_text = text or ""
        super().setText(self._full_text)
        self.update()

    def text(self) -> str:
        return self._full_text

    def sizeHint(self) -> QSize:
        fm = QFontMetrics(self.font())
        return QSize(min(fm.horizontalAdvance(self._full_text) + 4, 180), fm.height())

    def minimumSizeHint(self) -> QSize:
        fm = QFontMetrics(self.font())
        return QSize(40, fm.height())

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setFont(self.font())
        painter.setPen(self.palette().color(self.foregroundRole()))
        rect = self.contentsRect()
        fm = QFontMetrics(self.font())
        elided = fm.elidedText(self._full_text, self._elide_mode, max(0, rect.width()))
        painter.drawText(rect, int(self.alignment() | Qt.AlignVCenter), elided)


class FileInfoPanel(QWidget):
    """Displays comprehensive file information and extracted forensic metadata."""

    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self._section = CollapsibleSection("DOCUMENT INFORMATION")

        self._rows = {}
        self._summary_fields = [
            "File Name", "File Type", "File Size", "Dimensions",
            "Color Space", "Pages", "PDF Version", "Evidence Type"
        ]
        for field in self._summary_fields:
            row = InfoRow(field, key_width=88)
            if field == "File Name":
                # Replace value label with elided label for unbroken filenames
                elided_val = _ElidedValueLabel("—", elide_mode=Qt.ElideMiddle)
                elided_val.setStyleSheet("font-size: 12px; color: #17212D; font-weight: 600;")
                row.layout().replaceWidget(row._value_label, elided_val)
                row._value_label.deleteLater()
                row._value_label = elided_val
            else:
                row._value_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
                row._value_label.setStyleSheet(
                    "font-size: 12px; color: #17212D; font-weight: 600;"
                )
            row._key_label.setStyleSheet(
                "font-size: 11.5px; color: #71808E; font-weight: 500;"
            )
            self._rows[field] = row
            self._section.add_widget(row)

        self._meta_sep = Separator()
        self._meta_hdr = SectionLabel("Forensic Metadata")
        self._section.add_widget(self._meta_sep)
        self._section.add_widget(self._meta_hdr)

        self._meta_fields = [
            "Author", "Software", "Creation Date", "Camera Device"
        ]
        for field in self._meta_fields:
            row = InfoRow(field, key_width=88)
            row._value_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
            row._value_label.setStyleSheet(
                "font-size: 12px; color: #17212D; font-weight: 600;"
            )
            row._key_label.setStyleSheet(
                "font-size: 11.5px; color: #71808E; font-weight: 500;"
            )
            self._rows[field] = row
            self._section.add_widget(row)

        layout.addWidget(self._section)

    def set_section_mode(self, mode: str):
        """Show 'all', 'summary', or 'metadata' rows cleanly for inspector tab filtering."""
        show_sum = mode in ("all", "summary")
        show_meta = mode in ("all", "metadata")

        for f in self._summary_fields:
            self._rows[f].setVisible(show_sum)
        self._meta_sep.setVisible(mode == "all")
        self._meta_hdr.setVisible(show_meta)
        for f in self._meta_fields:
            self._rows[f].setVisible(show_meta)
        if not self._section.is_expanded():
            self._section.expand()

    def update_info(self, doc):
        """Update from DocumentModel."""
        from services.file_service import format_file_size

        def _set(key: str, val: str, tip: str = ""):
            self._rows[key].set_value(val)
            self._rows[key].setToolTip(tip or val)

        _set("File Name", doc.file_name or "—", getattr(doc, "file_path", "") or doc.file_name or "")
        _set("File Type", doc.file_type or "—")
        _set("File Size", format_file_size(doc.file_size) if doc.file_size else "—")
        _set("Dimensions", doc.resolution or "—")
        _set("Color Space", doc.color_space or "—")
        _set("Pages", str(doc.page_count))
        _set("PDF Version", doc.pdf_version or ("N/A (Image)" if doc.file_type != "PDF" else "—"))
        _set("Evidence Type", doc.evidence_type or "Original Evidence")

        # Metadata
        _set("Author", doc.author or "Not Available")
        _set("Software", doc.software or "Not Available")
        _set("Creation Date", doc.creation_date or doc.last_modified or "Not Available")

        camera_str = "Not Available"
        if doc.camera_make != "Not Available" or doc.camera_model != "Not Available":
            camera_str = f"{doc.camera_make} {doc.camera_model}".strip()
        _set("Camera Device", camera_str)

    def clear_info(self):
        """Reset all document and metadata rows to placeholder state."""
        for row in self._rows.values():
            row.set_value("—")
            row.setToolTip("")

    def clear(self):
        self.clear_info()
