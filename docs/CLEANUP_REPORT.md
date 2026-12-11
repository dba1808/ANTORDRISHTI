# ANTORDRISHTI — Project Directory Cleanup Report

**Date:** 2026-12-11  
**Workspace Root:** `c:\Users\bhatt\Desktop\PROJECTS\image forgery`  
**Authoritative Launch Command:** `.venv\Scripts\python.exe main.py` (run from `antordrishti/`)  
**Pre-Cleanup Audit:** [CLEANUP_AUDIT.md](file:///c:/Users/bhatt/Desktop/PROJECTS/image%20forgery/docs/CLEANUP_AUDIT.md)

---

## 1. Files and Folders Removed

### Root & Application Temporary / Scratch / Duplicate Files
| Path | Size (Bytes) | Reason |
|---|---:|---|
| `pyrefly.out` | 159,064 | Stale static-analysis output log at workspace root |
| `test_paddle.py` | 1,316 | Unreferenced standalone PaddleOCR scratch script |
| `test_bn.png` | 733 | Unreferenced synthetic scratch image |
| `test_hi.png` | 721 | Unreferenced synthetic scratch image |
| `antordrishti\kannada_report.txt` | 2,372 | Ad-hoc OCR text export artifact from `2026-09-02` |
| `antordrishti\kannada_report1.txt` | 2,372 | Identical duplicate of `kannada_report.txt` |

### Docker Files Removed
| Path | Size (Bytes) | Reason |
|---|---:|---|
| `Dockerfile` | 1,598 | Unused Linux X11 container image definition |
| `docker-compose.yml` | 433 | Unused container compose wrapper |
| `.dockerignore` | 452 | Unused Docker build ignore file |
| `requirements-docker.txt` | 575 | Unused container-only dependency manifest |

### Redundant Virtual Environment & Caches Removed
| Path | Size (Bytes) | Reason |
|---|---:|---|
| `.venv\` (workspace root) | 1,219,610,374 | Redundant Python 3.9.13 venv unused by `.venv\Scripts\python.exe main.py` |
| `.paddlex_cache\` | 0 | Empty leftover PaddleX cache directory |
| `.mypy_cache\` | 40,501,784 | Regenerable mypy cache at workspace root |
| `.pytest_cache\` | 2,259 | Regenerable pytest cache at workspace root |
| `antordrishti\.mypy_cache\` | 53,923,187 | Regenerable mypy cache inside `antordrishti/` |
| `antordrishti\.pytest_cache\` | 544 | Regenerable pytest cache inside `antordrishti/` |
| `__pycache__\` (16 non-venv directories) | 3,228,632 | Regenerable Python bytecode caches across `antordrishti/` packages |

---

## 2. Files and Folders Retained

- **`antordrishti\.venv\`** (`2,111.25 MB`, Python `3.12.10`): Primary and authoritative Python virtual environment. Verified intact (`ACTIVE_VENV_EXISTS=True`).
- **All application source code:** All `.py` modules under `antordrishti\app\`, `antordrishti\core\`, `antordrishti\engines\`, `antordrishti\models\`, `antordrishti\services\`, `antordrishti\ui\`, `antordrishti\styles\`, and `antordrishti\main.py`.
- **All test suites:** All 9 `antordrishti\test_*_suite.py` files (`test_doc_exam_suite.py`, `test_forensic_suite.py`, `test_histogram_phase10_suite.py`, `test_histogram_suite.py`, `test_indian_ocr_suite.py`, `test_indic_ocr_suite.py`, `test_master_repair_suite.py`, `test_metadata_forensics_suite.py`, `test_reliability_repair_suite.py`).
- **`test_en.png`** (`5,482 B`): Retained because `antordrishti\test_reliability_repair_suite.py:162` references `../test_en.png` for OCR verification.
- **`antordrishti\run.bat`** (`278 B`): Retained Windows launcher wrapping `.venv\Scripts\python.exe main.py %*`.
- **Configuration, dependency, and documentation files:** `.vscode\settings.json`, `.gitignore`, `pyrefly.toml`, `pyrightconfig.json`, `requirements.txt`, `antordrishti\requirements.txt`, `antordrishti\README.md`, `antordrishti\skills-lock.json`, `antordrishti\.agents\`, `antordrishti\logs\antordrishti.log`, `docs\*.md`, `ANTORDRISHTI_COMPLETE_PROJECT_AUDIT.md`, and `antordrishti\ANTORDRISHTI_MASTER_REPAIR_AND_ENHANCEMENT_REPORT.md`.
- **User data & model caches:** `~/.antordrishti/antordrishti.db` and `~/.antordrishti/models/indic_ocr` were never touched.

---

## 3. Redundant Virtual Environments Identified

- **Root `.venv`** (`c:\Users\bhatt\Desktop\PROJECTS\image forgery\.venv`, Python `3.9.13`, `1,219,610,374` bytes / `1,163.11 MB`):
  - Contained legacy `paddlepaddle 2.6.2`, `paddleocr 2.8.1`, `paddlex 3.7.2`, and `PyQt5 5.15.11`.
  - Not referenced by `.vscode/settings.json`, `pyrightconfig.json`, `antordrishti/run.bat`, or `.venv\Scripts\python.exe main.py` (which resolves to `antordrishti\.venv`).
  - **Action Taken:** Removed after confirming `antordrishti\.venv` is the configured workspace environment.

---

## 4. Docker-Related Files Identified and Action Taken

- Identified 4 Docker-related files at workspace root: `Dockerfile`, `docker-compose.yml`, `.dockerignore`, and `requirements-docker.txt`.
- Confirmed zero runtime, database, OCR, or forensic service dependencies on Docker.
- **Action Taken:** Removed all 4 files.

---

## 5. `.bat` Files Inspected and Decisions Made

| File | Decision | Details |
|---|---|---|
| `antordrishti\run.bat` | **KEEP** | Only `.bat` file in the project. Changes directory to `%~dp0`, verifies `.venv\Scripts\python.exe`, and executes `.venv\Scripts\python.exe main.py %*`. |

*(Note: Two `.sh` helper scripts exist under `antordrishti\.agents\skills\gravitas\scripts\` and were left untouched as part of `.agents` skill tooling.)*

---

## 6. Disk Space Recovered

- **Total bytes removed:** `1,317,436,416` bytes (**`1,256.41 MB`** / ~`1.23 GB`), consisting of:
  - Root `.venv\`: `1,219,610,374` bytes
  - `.mypy_cache\` + `antordrishti\.mypy_cache\`: `94,424,971` bytes
  - 16 non-venv `__pycache__\` directories: `3,228,632` bytes
  - Removed loose files (`pyrefly.out`, Docker files, scratch scripts/images, duplicate reports): `169,636` bytes
  - `.pytest_cache\` + `antordrishti\.pytest_cache\`: `2,803` bytes

*(Note: Running Python verification afterwards naturally regenerates `.pyc` files inside `__pycache__/` for imported modules.)*

---

## 7. Verification Commands Run

All verification commands were executed from `c:\Users\bhatt\Desktop\PROJECTS\image forgery\antordrishti` using `.venv\Scripts\python.exe` with `QT_QPA_PLATFORM=offscreen` and an isolated temporary `ANTORDRISHTI_DB_PATH`:

1. **Automated test discovery:**
   ```powershell
   .venv\Scripts\python.exe -m unittest discover -s . -p "test_*_suite.py" -v
   ```
2. **Application `main.py` launch & clean exit:**
   ```powershell
   .venv\Scripts\python.exe -c "import runpy; from PyQt5.QtCore import QTimer; from PyQt5.QtWidgets import QApplication; orig=QApplication.exec_; QApplication.exec_=staticmethod(lambda *a: (QTimer.singleShot(1500, QApplication.quit), orig())[1]); runpy.run_path('main.py', run_name='__main__')"
   ```
3. **Core dependency & subsystem smoke checks:**
   - Verified imports for `PyQt5`, `pymupdf`, `cv2`, `PIL`, `pytesseract`, `piexif`, `exifread`, `imagehash`, `numpy`, `scipy`, `skimage`, `matplotlib`, `reportlab`, and `pydantic`.
   - Verified `MainWindow` initialization, `DatabaseService.get_cases()`, `cv2.imread` on `../test_en.png`, `pymupdf.open` on a synthetic 1-page PDF, `examine_evidence_metadata`, `analyze_gps_metadata`, and `get_ocr_manager().initialize()`.

---

## 8. Test Results

| Check | Result | Notes |
|---|---|---|
| `unittest discover -s . -p "test_*_suite.py" -v` | **PASS (`66/66` in `29.220s`)** | All tests in `test_doc_exam_suite`, `test_forensic_suite`, `test_histogram_phase10_suite`, `test_indic_ocr_suite`, `test_master_repair_suite`, `test_metadata_forensics_suite`, and `test_reliability_repair_suite` passed. |
| `main.py` startup (`QT_QPA_PLATFORM=offscreen`) | **PASS (`exit code 0`)** | Initialized application and temporary SQLite database cleanly. |
| `MainWindow` + `DatabaseService` | **PASS** | `MainWindow` loaded (`অন্তর্দৃষ্টি | ANTORDRISHTI — Document Forensic & Authenticity Analysis Suite`); `DatabaseService.get_cases()` succeeded. |
| Image & PDF opening | **PASS** | `IMAGE_OPEN_OK: True` (`test_en.png`), `PDF_OPEN_OK: True` (synthetic PDF via `pymupdf`). |
| Metadata & GPS analysis | **PASS** | `METADATA_OK: True`, `GPS_OK: True`. |
| OCR Manager (`TesseractEngine`) | **PASS** | `TesseractEngine` detected and available (`is_available() == True`). |

---

## 9. Issues & Verification Limitations Discovered

1. **Sandbox DLL & Out-of-Workspace Restrictions:**
   - Inside the sandboxed verification shell, importing `torch` failed with `[WinError 1114] A dynamic link library (DLL) initialization routine failed` on `antordrishti\.venv\Lib\site-packages\torch\lib\c10.dll`.
   - Reading `~/.antordrishti/antordrishti.db` and `~/.antordrishti/models/indic_ocr` directly from the sandbox was blocked because `~/.antordrishti` is outside the workspace directory; therefore, **live IndicOCR model weight detection and live IndicOCR inference could not be verified inside the sandbox** (and existing user cases/evidence in `~/.antordrishti/antordrishti.db` were not opened directly during verification).
2. **`pyrefly.toml` target version:**
   - Root `pyrefly.toml` still specifies `python-version = "3.9"`, whereas the active `antordrishti\.venv` is Python `3.12.10`. Left untouched for manual review.

---

## 10. Items Requiring Manual Approval

The following items were left untouched and are flagged for user review before any deletion:

1. **Unreferenced UI / Icon Assets:**
   - `antordrishti\assets\icons\antordrishti_icon.jpg` (`337,455` bytes) — no references found in code.
   - `antordrishti\ui\navigation\image.png` (`46,923` bytes) — no references found in code.
2. **Legacy / Low-Usage Source Modules (preserved per source-code protection rule):**
   - `antordrishti\services\stability_service.py` (no imports found).
   - `antordrishti\engines\forgery_engine.py` and `antordrishti\engines\base_engine.py` (imported only by `antordrishti\engines\__init__.py`).
   - `antordrishti\models\finding_model.py` and `antordrishti\models\analysis_model.py` (imported only by `antordrishti\models\__init__.py`).
3. **Root Manifest / Tooling Configs / Large Audit Docs:**
   - Root `requirements.txt` (`1,899` bytes) vs. `antordrishti\requirements.txt` (`2,303` bytes).
   - `pyrefly.toml` (`237` bytes) and `pyrightconfig.json` (`293` bytes).
   - `ANTORDRISHTI_COMPLETE_PROJECT_AUDIT.md` (`98,843` bytes) and `antordrishti\ANTORDRISHTI_MASTER_REPAIR_AND_ENHANCEMENT_REPORT.md` (`12,616` bytes).
   - `antordrishti\logs\antordrishti.log` (`225,104` bytes).
