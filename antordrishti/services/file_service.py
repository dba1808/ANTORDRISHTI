"""
Antordrishti — File Service
File I/O, type detection, and utility functions.
"""

import os
import mimetypes
from datetime import datetime
from typing import Optional, Tuple


def get_file_info(file_path: str) -> dict:
    """Return basic file information for the given path."""
    if not os.path.exists(file_path):
        return {}

    stat = os.stat(file_path)
    mime, _ = mimetypes.guess_type(file_path)

    return {
        "file_path": file_path,
        "file_name": os.path.basename(file_path),
        "file_type": os.path.splitext(file_path)[1].upper().lstrip("."),
        "file_size": stat.st_size,
        "mime_type": mime or "Unknown",
        "last_modified": datetime.fromtimestamp(stat.st_mtime).strftime(
            "%Y-%m-%d %H:%M:%S"
        ),
    }


def format_file_size(size_bytes: int) -> str:
    """Format file size in human-readable form."""
    if size_bytes < 1024:
        return f"{size_bytes} B"
    elif size_bytes < 1024 * 1024:
        return f"{size_bytes / 1024:.1f} KB"
    elif size_bytes < 1024 * 1024 * 1024:
        return f"{size_bytes / (1024 * 1024):.2f} MB"
    else:
        return f"{size_bytes / (1024 * 1024 * 1024):.2f} GB"


def is_supported_image(file_path: str) -> bool:
    """Check if the file is a supported image format."""
    ext = os.path.splitext(file_path)[1].lower()
    return ext in (".jpg", ".jpeg", ".png", ".tiff", ".tif", ".bmp", ".webp")


def is_supported_pdf(file_path: str) -> bool:
    """Check if the file is a PDF."""
    ext = os.path.splitext(file_path)[1].lower()
    return ext == ".pdf"


def is_supported_document(file_path: str) -> bool:
    """Check if the file is any supported document format."""
    return is_supported_image(file_path) or is_supported_pdf(file_path)


def validate_file_signature(file_path: str) -> Tuple[bool, str]:
    """Validate file type using actual magic bytes rather than extension alone.

    Returns (is_safe_supported_format, detected_format_or_reason).
    """
    if not file_path or not os.path.isfile(file_path):
        return False, "File does not exist"
    try:
        size = os.path.getsize(file_path)
        if size <= 0:
            return False, "Empty file (0 bytes)"
        with open(file_path, "rb") as f:
            hdr = f.read(64)
    except OSError as exc:
        return False, f"Unreadable file: {exc}"

    if hdr.startswith(b"%PDF-"):
        return True, "PDF"
    if hdr.startswith(b"\xFF\xD8\xFF"):
        return True, "JPEG"
    if hdr.startswith(b"\x89PNG\r\n\x1a\n"):
        return True, "PNG"
    if hdr.startswith(b"II*\x00") or hdr.startswith(b"MM\x00*"):
        return True, "TIFF"
    if hdr.startswith(b"BM"):
        return True, "BMP"
    if len(hdr) >= 12 and hdr.startswith(b"RIFF") and hdr[8:12] == b"WEBP":
        return True, "WEBP"
    if hdr.startswith((b"GIF87a", b"GIF89a")):
        return True, "GIF"
    # Reject Windows MZ/PE or ELF executables immediately
    if hdr.startswith((b"MZ", b"\x7fELF")):
        return False, "Executable binary rejected"
    return False, "Unrecognized or unsupported file signature"
