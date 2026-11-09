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
# Pre-initialize PyTorch runtime before any conflicting native libraries (such as OpenMP from
# PaddlePaddle or OpenCV) are loaded into the Windows process space. This prevents WinError 1114
# during c10.dll dynamic link library initialization.
try:
    import torch  # noqa: F401
except Exception:
    pass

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

    # Initialize DB early
    try:
        from services.db_service import get_db
        get_db()
        logger.info("Database initialized.")
    except Exception as e:
        logger.warning(f"Database initialization failed: {e}")

    # Show splash screen
    splash = AntordrishtiSplash()
    window = None

    def on_splash_done():
        nonlocal window
        window = MainWindow()
        window.show()
        logger.info("Application window created.")

    splash.start(done_callback=on_splash_done)

    sys.exit(app.exec_())


if __name__ == "__main__":
    main()
