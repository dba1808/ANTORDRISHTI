"""
Antordrishti — Application Package
Application setup, constants, resource management, and theming.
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

from app.application import AntordrishtiApp
from app.constants import (
    APP_TITLE,
    APP_VERSION,
    APP_ORGANIZATION,
    NavPage,
    AppStatus,
)
from app.resources import get_icon, get_accent_icon, get_nav_icon, Icons, load_stylesheet
from app.theme import Colors, Fonts, Sizes, Spacing

__all__ = [
    "AntordrishtiApp",
    "APP_TITLE",
    "APP_VERSION",
    "APP_ORGANIZATION",
    "NavPage",
    "AppStatus",
    "get_icon",
    "get_accent_icon",
    "get_nav_icon",
    "Icons",
    "load_stylesheet",
    "Colors",
    "Fonts",
    "Sizes",
    "Spacing",
]
