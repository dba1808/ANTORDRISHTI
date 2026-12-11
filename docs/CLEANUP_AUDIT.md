# ANTORDRISHTI — Project Directory Cleanup Audit

**Audit Date:** 2026-12-11  
**Workspace Root:** `c:\Users\bhatt\Desktop\PROJECTS\image forgery`  
**Authoritative Launch Command:** `.venv\Scripts\python.exe main.py` (executed inside `antordrishti/`)  
**Authoritative Python Environment:** `antordrishti\.venv` (Python 3.12.10, `2,111.25 MB`)

---

## 1. Executive Summary

A recursive read-only audit of the workspace identified:
- **1 redundant Python virtual environment** at the workspace root (`.venv`, Python 3.9.13, `1,163.11 MB`) alongside the active `antordrishti\.venv` (Python 3.12.10, `2,111.25 MB`).
- **4 unused Docker configuration files** (`Dockerfile`, `docker-compose.yml`, `.dockerignore`, `requirements-docker.txt`) not required by the local Windows desktop application.
- **1 `.bat` launcher** (`antordrishti\run.bat`), which wraps `.venv\Scripts\python.exe main.py` and should be **KEPT**.
- **Temporary/scratch/cache artifacts** (`pyrefly.out`, `test_paddle.py`, `test_bn.png`, `test_hi.png`, `antordrishti\kannada_report.txt`, `antordrishti\kannada_report1.txt`, `.paddlex_cache/`, `.mypy_cache/`, `.pytest_cache/`, `antordrishti\.mypy_cache/`, `antordrishti\.pytest_cache/`, and 16 non-venv `__pycache__/` directories).
- **1 root sample image referenced by tests** (`test_en.png`, referenced by `antordrishti\test_reliability_repair_suite.py:162`), which must be **KEPT**.
- **Protected source code, unreferenced UI/icon assets, and documentation**, which are preserved untouched or marked for **REVIEW** (manual approval).

---

## 2. Virtual Environments Inventory

| Path | Python Version | Size (MB) | References Found | Classification | Reason |
|---|---|---:|---|---|---|
| `antordrishti\.venv` | 3.12.10 | 2,111.25 | `.vscode/settings.json`, `pyrightconfig.json`, `antordrishti\run.bat`, user launch command `.venv\Scripts\python.exe main.py` | **KEEP** | Primary active environment for Antordrishti (`PyQt5 5.15.11`, `torch 2.13.0+cpu`, `transformers 5.22.2`, `PyMuPDF`, `opencv-python`, `pytesseract`). |
| `.venv` (root) | 3.9.13 | 1,163.11 | None in active app/IDE configs (`pyrefly.toml` only targets `python-version = "3.9"`) | **REMOVE** | Redundant legacy Python 3.9.13 environment (`paddlepaddle 2.6.2`, `paddleocr 2.8.1`, `paddlex 3.7.2`) unused by `.venv\Scripts\python.exe main.py`. |

---

## 3. Batch & Script Files Inventory

| File | Size (Bytes) | References Found | Classification | Reason |
|---|---:|---|---|---|
| `antordrishti\run.bat` | 278 | `docs\RELIABILITY_AUDIT.md`, `docs\KNOWN_LIMITATIONS.md` | **KEEP** | Clean 10-line launcher (`cd /d "%~dp0"` then `.venv\Scripts\python.exe main.py %*`) matching the authoritative launch command. |
| `antordrishti\.agents\skills\gravitas\scripts\run-checks.sh` | 10,148 | Agent skill internal script | **KEEP** | Part of `.agents` skill tooling; not a `.bat` launcher. |
| `antordrishti\.agents\skills\gravitas\scripts\verify.sh` | 15,543 | Agent skill internal script | **KEEP** | Part of `.agents` skill tooling; not a `.bat` launcher. |

---

## 4. Docker Configuration Files Inventory

| File | Size (Bytes) | References Found | Classification | Reason |
|---|---:|---|---|---|
| `Dockerfile` | 1,598 | `docker-compose.yml:5` only | **REMOVE** | Targets Linux `python:3.9-slim` X11 container; unused by local Windows desktop execution. |
| `docker-compose.yml` | 433 | None in application code | **REMOVE** | Unused container orchestration wrapper around `Dockerfile`. |
| `.dockerignore` | 452 | None | **REMOVE** | Docker build ignore rules; no longer needed without `Dockerfile`. |
| `requirements-docker.txt` | 575 | `Dockerfile:45` only | **REMOVE** | Container-only dependency list; local `.venv` uses `antordrishti\requirements.txt`. |

---

## 5. Temporary Files, Debug Scripts, and Caches

| Path | Size | References Found | Classification | Reason |
|---|---:|---|---|---|
| `pyrefly.out` | 159,064 B | None | **REMOVE** | Stale static-analysis output log at workspace root. |
| `test_paddle.py` | 1,316 B | Self-references only | **REMOVE** | Standalone PaddleOCR scratch test script at workspace root; not part of `antordrishti/` test suites. |
| `test_bn.png` | 733 B | `docs\RELIABILITY_AUDIT.md:14` (noted as scratch) | **REMOVE** | Unused scratch image at workspace root. |
| `test_hi.png` | 721 B | `docs\RELIABILITY_AUDIT.md:14` (noted as scratch) | **REMOVE** | Unused scratch image at workspace root. |
| `test_en.png` | 5,482 B | `antordrishti\test_reliability_repair_suite.py:162` | **KEEP** | Used by `test_reliability_repair_suite.py` for dual-engine OCR verification. |
| `antordrishti\kannada_report.txt` | 2,372 B | None | **REMOVE** | Ad-hoc OCR text export artifact from `2026-09-02` in app directory. |
| `antordrishti\kannada_report1.txt` | 2,372 B | None | **REMOVE** | Identical duplicate of `kannada_report.txt`. |
| `.paddlex_cache\` | 0 MB | None (`engines\paddle_engine.py` mentions `paddlex` only) | **REMOVE** | Empty leftover PaddleX cache directory. |
| `.mypy_cache\` | 38.63 MB | None | **REMOVE** | Regenerable mypy type-check cache at root. |
| `.pytest_cache\` | 0 MB | None | **REMOVE** | Regenerable pytest cache at root. |
| `antordrishti\.mypy_cache\` | 51.43 MB | None | **REMOVE** | Regenerable mypy type-check cache in `antordrishti/`. |
| `antordrishti\.pytest_cache\` | 0 MB | None | **REMOVE** | Regenerable pytest cache in `antordrishti/`. |
| `__pycache__\` (16 non-venv dirs) | 3.08 MB | Python bytecode cache | **REMOVE** | Regenerable `.pyc` bytecode caches outside `.venv`. |

---

## 6. Preserved & Manual-Review Items (Untouched)

The following items are **NOT** removed during automated cleanup:
- **Application source code & test suites:** All `.py` files under `antordrishti/` (including legacy/low-usage modules `antordrishti\services\stability_service.py`, `antordrishti\engines\forgery_engine.py`, `antordrishti\engines\base_engine.py`, `antordrishti\models\finding_model.py`, `antordrishti\models\analysis_model.py` which are imported by `__init__.py` or preserved per policy) and all `antordrishti\test_*_suite.py` files (**KEEP / REVIEW**).
- **Unreferenced asset candidates:** `antordrishti\assets\icons\antordrishti_icon.jpg` (337,455 B) and `antordrishti\ui\navigation\image.png` (46,923 B) — no active code references found, but preserved for **REVIEW** (manual approval).
- **Tooling & project files:** `pyrefly.toml`, `pyrightconfig.json`, `requirements.txt` (root vs `antordrishti\requirements.txt`), `antordrishti\skills-lock.json`, `antordrishti\logs\antordrishti.log`, `docs\*.md`, `ANTORDRISHTI_COMPLETE_PROJECT_AUDIT.md`, `antordrishti\ANTORDRISHTI_MASTER_REPAIR_AND_ENHANCEMENT_REPORT.md` — preserved for **KEEP / REVIEW**.
- **User data & models:** `~/.antordrishti/antordrishti.db` and `~/.antordrishti/models/indic_ocr` — completely untouched.
