"""
Antordrishti — Document Service
Document loading, rich metadata extraction (EXIF + PDF), hash calculation,
page rendering, and thumbnail generation.
"""

import os
import logging
from typing import Optional, List, Dict, Any, Tuple, cast

import numpy as np

from PyQt5.QtGui import QImage
from PyQt5.QtCore import QSize

try:
    import pymupdf as fitz  # type: ignore[import-not-found]
except Exception:
    try:
        import fitz  # type: ignore[import-not-found]
    except Exception:
        fitz = None

from services.file_service import is_supported_image, is_supported_pdf
from services.hash_service import calculate_hashes
from models.document_model import DocumentModel

logger = logging.getLogger("antordrishti")


def load_document(file_path: str) -> Optional[DocumentModel]:
    """Load a document and populate the DocumentModel with metadata and SHA-256."""
    if not os.path.exists(file_path):
        return None

    try:
        from services.file_service import get_file_info, validate_file_signature
        sig_ok, sig_reason = validate_file_signature(file_path)
        if not sig_ok and ("Executable" in sig_reason or "Empty" in sig_reason):
            logger.warning(f"Rejected unsafe or empty document intake '{file_path}': {sig_reason}")
            return None

        if not (is_supported_image(file_path) or is_supported_pdf(file_path)):
            return None

        info = get_file_info(file_path)

        doc = DocumentModel(
            file_path=file_path,
            file_name=info.get("file_name", os.path.basename(file_path)),
            file_type=info.get("file_type", ""),
            file_size=info.get("file_size", 0),
            mime_type=info.get("mime_type", ""),
            last_modified=info.get("last_modified", ""),
        )

        # Single-pass integrity hash via ApplicationState file cache
        try:
            from services.app_state import get_app_state
            sha256, md5 = get_app_state().get_cached_hashes(file_path)
        except Exception:
            sha256, md5 = calculate_hashes(file_path)
        doc.sha256 = sha256
        doc.md5 = md5
        doc.integrity_status = "INTEGRITY VERIFIED" if sha256 else "Error"

        # Forensic Metadata Examination on original evidence
        try:
            from services.forensic_metadata_service import examine_evidence_metadata
            exam_data = examine_evidence_metadata(file_path, expected_sha256=doc.sha256)
            doc.metadata_record = exam_data
            doc.detected_format = exam_data.get("signature", {}).get("detected_format", "")
            doc.format_consistent = exam_data.get("signature", {}).get("is_consistent", True)
            doc.format_warning = exam_data.get("signature", {}).get("warning", "")
            doc.forensic_flags = exam_data.get("summary", {}).get("flags", [])
        except Exception as e:
            logger.warning(f"Forensic metadata examination notice: {e}")

        if is_supported_image(file_path):
            success = _populate_image_info(doc)
            if not success:
                return None
        elif is_supported_pdf(file_path):
            success = _populate_pdf_info(doc)
            if not success:
                return None
        else:
            return None

        return doc
    except Exception as e:
        logger.error(f"Failed to load document '{file_path}': {e}")
        return None


def _populate_image_info(doc: DocumentModel) -> bool:
    """Fill image-specific metadata including EXIF tags."""
    try:
        from PIL import Image, ExifTags
        Image.MAX_IMAGE_PIXELS = 120_000_000
        with Image.open(doc.file_path) as img:
            doc.width, doc.height = img.size
            doc.resolution = f"{doc.width} × {doc.height} px"
            doc.color_space = img.mode or "RGB"
            doc.page_count = getattr(img, "n_frames", 1)
            doc.file_type = (img.format or doc.file_type or "IMAGE").upper()
            dpi_info = img.info.get("dpi")
            if dpi_info:
                doc.dpi = int(dpi_info[0])

            # Robust EXIF extraction
            exif_data = img.getexif()
            tag_map = {}
            if exif_data:
                tag_map.update({ExifTags.TAGS.get(k, str(k)): v for k, v in exif_data.items()})
                # Get EXIF IFD data (e.g., DateTimeOriginal, FNumber, ISO)
                try:
                    for ifd_id in [ExifTags.IFD.Exif, ExifTags.IFD.IFD0, ExifTags.IFD.IFD1]:
                        ifd_data = exif_data.get_ifd(ifd_id)
                        tag_map.update({ExifTags.TAGS.get(k, str(k)): v for k, v in ifd_data.items()})
                except Exception:
                    pass
            
            if tag_map:
                # Add 'Source: EXIF' to the metadata representation if needed, or just store it.
                doc.raw_metadata = {str(k): str(v) for k, v in tag_map.items()}
                doc.camera_make = str(tag_map.get("Make", "Not Available"))
                doc.camera_model = str(tag_map.get("Model", "Not Available"))
                doc.software = str(tag_map.get("Software", "Not Available"))
                doc.creation_date = str(tag_map.get("DateTime", tag_map.get("DateTimeOriginal", tag_map.get("DateTimeDigitized", doc.last_modified))))
                doc.author = str(tag_map.get("Artist", tag_map.get("Copyright", "Not Available")))
            else:
                doc.raw_metadata = {}
        return True
    except Exception as e:
        logger.warning(f"Pillow failed to read image info for '{doc.file_path}': {e}")
        # Try fallback using QImage
        try:
            qimg = QImage(doc.file_path)
            if not qimg.isNull():
                doc.width = qimg.width()
                doc.height = qimg.height()
                doc.resolution = f"{doc.width} × {doc.height} px"
                doc.color_space = "RGB"
                doc.page_count = 1
                return True
        except Exception:
            pass
        return False


def _populate_pdf_info(doc: DocumentModel) -> bool:
    """Fill PDF-specific metadata via PyMuPDF."""
    if fitz is None:
        logger.error("PyMuPDF (fitz) is not available.")
        return False
    pdf = None
    try:
        pdf = fitz.open(doc.file_path)
        doc.page_count = len(pdf)
        meta = pdf.metadata or {}
        doc.raw_metadata = {str(k): str(v) for k, v in meta.items() if v}

        fmt = meta.get("format", "1.7") if meta else "1.7"
        doc.pdf_version = fmt if str(fmt).startswith("PDF") else f"PDF {fmt}"
        doc.file_type = "PDF"
        doc.author = meta.get("author") or "Not Available"
        doc.creator = meta.get("creator") or "Not Available"
        doc.producer = meta.get("producer") or "Not Available"
        doc.software = meta.get("producer") or meta.get("creator") or "Not Available"
        doc.creation_date = meta.get("creationDate") or "Not Available"

        doc.pdf_objects = pdf.xref_length()
        doc.pdf_linearized = bool(pdf.is_fast_webaccess)
        if doc.page_count > 0:
            page = pdf[0]
            rect = page.rect
            doc.width = int(rect.width)
            doc.height = int(rect.height)
            doc.resolution = f"{doc.width} × {doc.height} pt"
            doc.color_space = "RGB (Rendered)"
        return True
    except Exception as e:
        logger.error(f"PyMuPDF failed to open PDF '{doc.file_path}': {e}")
        return False
    finally:
        if pdf is not None:
            try:
                pdf.close()
            except Exception:
                pass


def render_page_image(file_path: str, page_num: int = 0,
                      zoom: float = 1.0) -> Optional[QImage]:
    """Render a document page to QImage."""
    if not os.path.exists(file_path):
        return None

    if is_supported_image(file_path):
        return _render_image(file_path, page_num=page_num)
    elif is_supported_pdf(file_path):
        return _render_pdf_page(file_path, page_num, zoom)
    return None


def render_thumbnail(file_path: str, page_num: int = 0,
                     thumb_width: int = 120) -> Optional[QImage]:
    """Render a lightweight page thumbnail for the sidebar/filmstrip."""
    if not os.path.exists(file_path):
        return None

    if is_supported_pdf(file_path):
        if fitz is None:
            return None
        pdf = None
        try:
            pdf = fitz.open(file_path)
            if page_num < 0 or page_num >= len(pdf):
                return None
            page = pdf[page_num]
            rect = page.rect
            scale = thumb_width / max(1.0, rect.width)
            mat = fitz.Matrix(scale, scale)
            pix = page.get_pixmap(matrix=mat, alpha=False)
            img = QImage(
                pix.samples,
                pix.width,
                pix.height,
                pix.stride,
                cast(QImage.Format, QImage.Format.Format_RGB888),
            )
            return img.copy()
        except Exception:
            return None
        finally:
            if pdf is not None:
                try:
                    pdf.close()
                except Exception:
                    pass
    elif is_supported_image(file_path):
        img = _render_image(file_path, page_num=page_num)
        if img:
            return img.scaledToWidth(thumb_width)
    return None


def _render_image(file_path: str, page_num: int = 0) -> Optional[QImage]:
    """Load an image file (including multi-frame TIFF/GIF) as QImage."""
    try:
        from PIL import Image
        Image.MAX_IMAGE_PIXELS = 120_000_000
        if page_num > 0:
            with Image.open(file_path) as pil_img:
                n_frames = getattr(pil_img, "n_frames", 1)
                if 0 <= page_num < n_frames:
                    pil_img.seek(page_num)
                pil_img = pil_img.convert("RGBA")
                data = pil_img.tobytes("raw", "RGBA")
                return QImage(
                    data,
                    pil_img.size[0],
                    pil_img.size[1],
                    cast(QImage.Format, QImage.Format.Format_RGBA8888),
                ).copy()

        img = QImage(file_path)
        if img.isNull():
            with Image.open(file_path) as pil_img:
                pil_img = pil_img.convert("RGBA")
                data = pil_img.tobytes("raw", "RGBA")
                return QImage(
                    data,
                    pil_img.size[0],
                    pil_img.size[1],
                    cast(QImage.Format, QImage.Format.Format_RGBA8888),
                ).copy()
        return img
    except Exception as e:
        logger.error(f"Failed to render image '{file_path}': {e}")
        return None


def _render_pdf_page(file_path: str, page_num: int = 0,
                     zoom: float = 1.0) -> Optional[QImage]:
    """Render a PDF page to QImage via PyMuPDF."""
    if fitz is None:
        return None
    pdf = None
    try:
        pdf = fitz.open(file_path)
        if page_num < 0 or page_num >= len(pdf):
            return None
        page = pdf[page_num]
        scale = max(1.0, zoom * 2.0)
        mat = fitz.Matrix(scale, scale)
        pix = page.get_pixmap(matrix=mat, alpha=False)
        img = QImage(
            pix.samples,
            pix.width,
            pix.height,
            pix.stride,
            cast(QImage.Format, QImage.Format.Format_RGB888),
        )
        return img.copy()
    except Exception as e:
        logger.error(f"Failed to render PDF page {page_num} of '{file_path}': {e}")
        return None
    finally:
        if pdf is not None:
            try:
                pdf.close()
            except Exception:
                pass


def classify_pdf_page(file_path: str, page_num: int = 0) -> Dict[str, Any]:
    """Classify a PDF page into one of the 5 canonical forensic categories:
      1. Native Digital Text
      2. Scanned Image (detects if pre-existing OCR layer is present)
      3. Mixed Text and Image
      4. Empty Page
      5. Uncertain / Unsupported Page

    Validates extracted character count, word density, vector drawings,
    and embedded image bounding boxes.

    Returns:
        Dict with keys:
          - page_type: canonical category
          - char_count: int
          - word_count: int
          - image_count: int
          - image_area_ratio: float
          - has_ocr_layer: bool
          - native_text: str
          - word_boxes: List[Dict[str, Any]]
          - image_boxes: List[Tuple[int, int, int, int]]
    """
    default_res = {
        "page_type": "Uncertain / Unsupported Page",
        "char_count": 0,
        "word_count": 0,
        "image_count": 0,
        "image_area_ratio": 0.0,
        "has_ocr_layer": False,
        "native_text": "",
        "word_boxes": [],
        "image_boxes": [],
        "page_width": 595.0,
        "page_height": 842.0,
    }

    if not is_supported_pdf(file_path) or fitz is None:
        return default_res

    pdf = None
    try:
        pdf = fitz.open(file_path)
        if page_num < 0 or page_num >= len(pdf):
            return default_res

        page = pdf[page_num]
        rect = page.rect
        page_area = max(1.0, rect.width * rect.height)

        # 1. Native text extraction
        text = page.get_text("text") or ""
        clean_text = text.strip()
        char_count = len(clean_text)
        words_data = page.get_text("words") or []
        word_count = len(words_data)

        # Extract native word boxes (x0, y0, x1, y1, word)
        word_boxes = []
        if isinstance(words_data, list):
            for w in words_data:
                if isinstance(w, (tuple, list)) and len(w) >= 5:
                    x0, y0, x1, y1, word_str = float(w[0]), float(w[1]), float(w[2]), float(w[3]), w[4]
                    word_boxes.append({
                        "text": str(word_str),
                        "box": (int(x0), int(y0), int(x1 - x0), int(y1 - y0)),
                        "confidence": 100.0,  # Native digital text has 100% digital fidelity
                        "engine": "Native PDF Text",
                    })

        # 2. Embedded image inspection and bounding boxes
        images = page.get_images() or []
        image_count = len(images)
        total_image_area = 0.0
        image_boxes = []

        for img_info in images:
            try:
                xref = img_info[0]
                img_rects = page.get_image_rects(xref)
                for r in img_rects:
                    total_image_area += (r.width * r.height)
                    image_boxes.append((int(r.x0), int(r.y0), int(r.width), int(r.height)))
            except Exception:
                pass

        image_area_ratio = min(1.0, total_image_area / page_area)

        # Check for vector graphics / paths
        drawings = []
        try:
            drawings = page.get_drawings() or []
        except Exception:
            pass

        # 3. Canonical Decision Classification Logic
        has_ocr_layer = False

        if char_count < 15 and image_count == 0 and len(drawings) == 0:
            page_type = "Empty Page"
        elif char_count >= 25 and image_count == 0:
            page_type = "Native Digital Text"
        elif image_area_ratio >= 0.70:
            # Page is dominated by a scanned raster image
            page_type = "Scanned Image"
            if char_count >= 25:
                # Scanned image with an underlying text layer (e.g. Acrobat OCR)
                has_ocr_layer = True
        elif char_count >= 25 and image_count > 0 and image_area_ratio >= 0.15:
            # Significant native text AND significant embedded raster images
            page_type = "Mixed Text and Image"
        elif char_count >= 25 and image_count > 0 and image_area_ratio < 0.15:
            # Minor embedded logos/icons with predominant native text
            page_type = "Native Digital Text"
        elif char_count < 15 and image_count > 0:
            page_type = "Scanned Image"
        elif char_count < 15 and image_count == 0 and len(drawings) > 0:
            # Vector paths / form lines without text or raster images
            page_type = "Native Digital Text"
        else:
            page_type = "Uncertain / Unsupported Page"

        return {
            "page_type": page_type,
            "char_count": char_count,
            "word_count": word_count,
            "image_count": image_count,
            "image_area_ratio": round(image_area_ratio, 3),
            "has_ocr_layer": has_ocr_layer,
            "native_text": clean_text,
            "word_boxes": word_boxes,
            "image_boxes": image_boxes,
            "page_width": float(rect.width),
            "page_height": float(rect.height),
        }

    except Exception as e:
        logger.warning(f"PDF page classification error on page {page_num}: {e}")
        return default_res
    finally:
        if pdf is not None:
            try:
                pdf.close()
            except Exception:
                pass


def render_pdf_page_bgr(file_path: str, page_num: int = 0, dpi: int = 300) -> Optional[np.ndarray]:
    """Render a single PDF page incrementally to a BGR numpy array at specified DPI.

    Does not load all pages into memory; opens, renders, and closes cleanly.
    """
    if fitz is None or not os.path.exists(file_path):
        return None

    pdf = None
    try:
        import cv2
        pdf = fitz.open(file_path)
        if page_num < 0 or page_num >= len(pdf):
            return None

        page = pdf[page_num]
        zoom = dpi / 72.0  # 72 points per inch in PDF spec
        mat = fitz.Matrix(zoom, zoom)
        pix = page.get_pixmap(matrix=mat, alpha=False)

        arr = np.frombuffer(pix.samples, dtype=np.uint8)
        arr = arr.reshape(pix.height, pix.width, 3)
        bgr = cv2.cvtColor(arr, cv2.COLOR_RGB2BGR)

        return bgr

    except Exception as e:
        logger.error(f"Failed to render PDF page {page_num} at {dpi} DPI: {e}")
        return None
    finally:
        if pdf is not None:
            try:
                pdf.close()
            except Exception:
                pass

