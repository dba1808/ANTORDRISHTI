"""
Antordrishti — Services Package
File, hash, document, database, and OCR services.
"""

import os
import sys

if sys.platform == "win32":
    try:
        import ctypes
        _sys32 = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32")
        for _dll in ("vcruntime140.dll", "vcruntime140_1.dll", "msvcp140.dll", "msvcp140_1.dll"):
            _dll_path = os.path.join(_sys32, _dll)
            if os.path.isfile(_dll_path):
                ctypes.WinDLL(_dll_path)
    except Exception:
        pass

from services.file_service import (
    get_file_info,
    format_file_size,
    is_supported_image,
    is_supported_pdf,
    is_supported_document,
)
from services.hash_service import calculate_hashes, calculate_sha256, calculate_md5, verify_hash
from services.document_service import load_document, render_page_image
from services.db_service import get_db, DatabaseService

__all__ = [
    "get_file_info",
    "format_file_size",
    "is_supported_image",
    "is_supported_pdf",
    "is_supported_document",
    "calculate_hashes",
    "calculate_sha256",
    "calculate_md5",
    "verify_hash",
    "load_document",
    "render_page_image",
    "get_db",
    "DatabaseService",
]
