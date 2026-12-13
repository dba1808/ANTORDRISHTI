"""
Antordrishti — Questioned Document Forensic Analysis
Main entry point with animated splash screen.

Usage:
    python main.py
"""

import sys
import os
import site
import logging
from PyQt5.QtWidgets import QMessageBox
from PyQt5.QtCore import QTimer

# ==============================================================================
# ENVIRONMENT ISOLATION & CONTAMINATION PREPURGE
# ==============================================================================
# Disable user-site packages and conflicting frameworks (e.g., Python 3.9 global site-packages
# containing incompatible TensorFlow DLLs) to ensure clean execution inside Python 3.12 venv.
os.environ["PYTHONNOUSERSITE"] = "1"
os.environ["USE_TF"] = "0"
os.environ["USE_TORCH"] = "1"
os.environ["TF_ENABLE_ONEDNN_OPTS"] = "0"
os.environ["KMP_DUPLICATE_LIB_OK"] = "TRUE"
site.ENABLE_USER_SITE = False

# Early native runtime initialization:
# Preload System32 MSVC C++ runtime before PyQt5/Qt5\bin can bind an older bundled
# msvcp140.dll, preventing [WinError 1114] during lazy PyTorch (c10.dll) initialization.
_TORCH_PRELOAD_ERROR = ""
if sys.platform == "win32":
    try:
        import ctypes
        _sys32 = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32")
        for _dll in ("vcruntime140.dll", "vcruntime140_1.dll", "msvcp140.dll", "msvcp140_1.dll"):
            _dll_path = os.path.join(_sys32, _dll)
            if os.path.isfile(_dll_path):
                ctypes.WinDLL(_dll_path)
    except Exception as _crt_exc:
        _TORCH_PRELOAD_ERROR = f"Windows CRT preload warning: {_crt_exc}"

try:
    import torch  # noqa: F401
except Exception as _torch_exc:
    _TORCH_PRELOAD_ERROR = f"PyTorch runtime preload failed: {_torch_exc}"

# Purge foreign Python versions / global AppData paths from sys.path
sys.path = [
    p for p in sys.path
    if "Python39" not in p
    and "Python310" not in p
    and "AppData\\Roaming\\Python" not in p
    and "AppData/Roaming/Python" not in p
]

# Ensure the application directory is in the path
app_dir = os.path.dirname(os.path.abspath(__file__))
if app_dir not in sys.path:
    sys.path.insert(0, app_dir)

from app.application import AntordrishtiApp
from ui.main_window import MainWindow
from ui.splash_screen import AntordrishtiSplash


def setup_logging():
    """Configure application logging."""
    log_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "logs")
    os.makedirs(log_dir, exist_ok=True)

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        handlers=[
            logging.FileHandler(os.path.join(log_dir, "antordrishti.log")),
            logging.StreamHandler(),
        ],
    )


def main():
    """Launch the Antordrishti application with animated splash."""
    setup_logging()
    logger = logging.getLogger("antordrishti")
    logger.info("Starting Antordrishti application...")

    app = AntordrishtiApp(sys.argv)

    # Show splash screen
    splash = AntordrishtiSplash()
    window = None

    def on_splash_done():
        nonlocal window
        if window is None:
            window = MainWindow()
            logger.info("Application window created.")
        window.show()
        window.raise_()
        window.activateWindow()

    def initialize_application():
        nonlocal window
        splash.set_progress("Initializing forensic database...", 0.25)
        try:
            from services.db_service import get_db
            get_db()
            logger.info("Database initialized.")
        except Exception as exc:
            logger.exception("Database initialization failed")
            splash.close()
            QMessageBox.critical(
                None,
                "Initialization Error",
                "Antordrishti could not initialize its database.\n\n"
                f"{exc}\n\nThe application will exit.",
            )
            sys.exit(1)

        splash.set_progress("Detecting Tesseract & OCR engines...", 0.55)
        try:
            from engines.ocr_manager import get_ocr_manager
            get_ocr_manager().initialize()
        except Exception as exc:
            logger.warning(f"OCR pre-initialization notice: {exc}")

        splash.set_progress("Preparing forensic workstation...", 0.85)
        window = MainWindow()
        logger.info("Application window created.")

        splash.set_progress("Ready", 1.0)
        splash.finish()

    splash.start(done_callback=on_splash_done)
    QTimer.singleShot(80, initialize_application)

    sys.exit(app.exec_())


if __name__ == "__main__":
    main()
