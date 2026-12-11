# ANTORDRISHTI — COMPLETE PROJECT ARCHITECTURE, IMPLEMENTATION, FUNCTIONALITY & UI/UX AUDIT

**Audit Date:** 2026-12-11  
**Project Root:** `c:\Users\bhatt\Desktop\PROJECTS\image forgery` (Application package: `antordrishti/`)  
**Audit Type:** Strictly Read-Only Comprehensive Technical, Functional, Forensic, and UI/UX Assessment  
**Host Environment Observed:** Windows (`antordrishti\.venv`, Python 3.12.10, PyQt5)

---

## 1. Executive Summary

**ANTORDRISHTI** (*"Document Forensic & Authenticity Analysis Suite"*) is a standalone Python + PyQt5 Windows desktop application designed for questioned document examination, digital image forensics, multi-script Indian & English OCR extraction, metadata/GPS forensics, case/evidence management, and forensic report generation.

While `antordrishti/README.md` (lines 11–13) still describes the repository as a *"frontend-only implementation"* with *"no backend, OCR engines, or database layer"*, source-level inspection proves the project has evolved into a **hybrid codebase** containing substantial, genuinely engineered backend subsystems alongside legacy UI-only shells and broken/stub menu wiring:

- **Genuinely Implemented & Connected Subsystems:**
  - **SQLite Case & Evidence Persistence** (`services/db_service.py`, 13 tables, WAL mode, additive schema migrations).
  - **Dual-Track Document Examination Engine** (`core/forensics/doc_exam_engine.py` + 7 analyzers in `core/forensics/examination/` for Typography, Writer Analysis, Signature, Handwriting, Text Layout, Stamp/Seal, and Printed Text) bridged into `DocumentForensicsPage` / `PdfForensicsWorkspace` via `DocumentExaminationWidget`.
  - **Scientific Pixel Histogram & Channel/CDF/ROI Engine** (`services/histogram_service.py` + `ui/pages/histogram_page.py`) with background `HistogramWorker(QThread)` and SQLite multi-key caching.
  - **Advanced EXIF, Metadata, GPS & Cross-Evidence Correlation Suite** (`services/forensic_metadata_service.py`, `services/metadata/*`, `ui/pages/metadata.py`, `ui/widgets/gps_map_widget.py`) with async `MetadataExtractionWorker(QThread)` and offline `QPainter` map preview.
  - **Multilingual Indian OCR Pipeline** (`services/ocr_service.py`, `engines/ocr_manager.py`, `engines/tesseract_engine.py`, `engines/indic_ocr_engine.py`, `services/language_identifier.py`, `services/ocr_preprocessing.py`) supporting Tesseract 5.x, conditional Bodhan AI `IndicOCR` (`Qwen3.5-0.8B`), and PyMuPDF native/mixed PDF routing.
  - **Document Viewer, Image Processing & ELA** (`ui/viewer/document_viewer.py`, `ui/pages/document_analysis.py`, `services/image_processing.py`, `services/ela_service.py`, `ui/pages/ela.py`).
  - **Scanner Acquisition** (`services/scanner_service.py`, `ui/dialogs/scanner_dialog.py`) supporting WIA and eSCL/AirScan network discovery.
- **UI-Only, Stubbed, or Disconnected Subsystems:**
  - **Zero Machine Learning / Deep Learning Forgery Detection models exist.** All neural/CNN/Swin forgery detection pages (`ForgeryDetectionPage`, `ImageForensicsPage`, `WatermarkPage`, `CameraAnalysisPage`, `IlluminationPage`, `EvidenceFusionPage`, `BatchProcessingPage`) are static UI shells or `EngineNotConnectedWidget` placeholders, and `engines/forgery_engine.py` raises `NotImplementedError`.
  - **`NoiseAnalysisPage` (`ui/pages/noise_analysis.py`)** has working OpenCV backend calls (`estimate_noise_variance`, `generate_noise_map`) but is disconnected from both `NavigationPanel` and `MainWindow._build_pages()`.
  - **Shell & Wiring Defects:** Clicking **Analysis** in the toolbar/menu/Dashboard executes `MainWindow._on_run_analysis()` (`main_window.py:1176–1188`), displaying *"Analysis engine not connected"*; ~70%+ of `MenuBarManager` actions (`ui/menu_bar.py`) are `lambda: None` no-ops; `DashboardPage.open_case_clicked` opens `NewCaseDialog` instead of `CaseHistoryDialog`; `InspectorPanel` mixes functional panels (`FileInfoPanel`, `HashPanel`) with hardcoded demo panels (`FindingsPanel`, `TypographyProfiler`, `ForensicFiltersPanel`); `ReportsPage` ignores section checkboxes, outputs plaintext for `.html`, stubs Print, and passes a `dict` to `generate_text_report()` expecting `OCRDocumentResult`.
- **Measured Performance & UI Findings:**
  - Cold startup (offscreen isolated benchmark) took **31.12 s** (`5.71 s` eager `import torch` + `23.10 s` `MainWindow.__init__` eagerly building all 15 pages and initializing OCR engines twice on the GUI thread).
  - Opening a document triggers up to **6–8 redundant full-file SHA-256 hash reads** and **3 synchronous metadata passes** across `load_document()`, `DocumentViewer.load_file()`, and `PdfForensicsWorkspace`.
  - Visually at `MainWindow`'s minimum window size (`1100×700`) and constrained splits, `NavigationPanel` + `InspectorPanel` (`420 px` initial width) crush the center workspace (`~446 px`), causing widespread button/tab clipping and overlapping controls across almost every page, alongside mixed visual palettes (`#229D91` teal vs `#A77B35`/`#B08D3A` bronze/gold vs `#2563EB` blue vs rainbow splash gradient) and unescaped `&` mnemonics (`_`).

---

## 2. Project Overview

| Attribute | Verified Observation |
|---|---|
| **Application Name** | অন্তর্দৃষ্টি \| ANTORDRISHTI — Document Forensic & Authenticity Analysis Suite (`v1.0.0`, Development Build) |
| **Target Domain** | Digital forensics, questioned document examination, image manipulation screening, Indian multi-script OCR, evidence hashing & chain-of-custody tracking |
| **Framework & Runtime** | Python 3.12.10 (configured in `.venv`), PyQt5 (`PyQt5>=5.15.10`), SQLite3 |
| **Entry Point** | `antordrishti/main.py` (`antordrishti/run.bat` wrapper) |
| **Packaging Artifacts** | `Dockerfile` (`python:3.9-slim`), `docker-compose.yml`, root & inner `requirements.txt`, `requirements-docker.txt` |
| **Test Suite Health** | 8 `unittest` suites (`59` tests total). Isolated non-destructive run: **58 passed, 1 failed** (`test_indian_ocr_suite.test_01` expects `bodhan_indicocr.status == "NOT_INSTALLED"`, whereas weights exist in `~/.antordrishti/models/indic_ocr`) |

---

## 3. Project Directory Structure

### 3.1 Root Directory (`c:\Users\bhatt\Desktop\PROJECTS\image forgery\`)

| Path | Role & Usage Status |
|---|---|
| `antordrishti/` | Active application package root (contains `main.py`, all modules, styles, assets, tests). |
| `Dockerfile`, `docker-compose.yml`, `.dockerignore` | Containerization setup targeting `python:3.9-slim` + X11 forwarding + Tesseract-eng only (out of sync with Python 3.12 venv and IndicOCR deps). |
| `requirements.txt`, `requirements-docker.txt` | Root dependency lists (`requirements.txt` omits `torch`/`transformers`/`piexif`/`ExifRead`; `requirements-docker.txt` omits `defusedxml`/`langdetect`/`transformers`). |
| `pyrefly.toml`, `pyrightconfig.json`, `.vscode/settings.json` | Static type-checker / IDE configs (`pyrefly.toml` & `pyrightconfig.json` target Python 3.9 despite 3.12 runtime). |
| `pyrefly.out` (159 KB) | Stale type-checker output from an unconfigured global venv run (94 `missing-import` errors). Obsolete artifact. |
| `test_paddle.py`, `test_bn.png`, `test_en.png`, `test_hi.png` | Ad-hoc PaddleOCR scratch test script and tiny sample PNGs outside the main package. |
| `.paddlex_cache/`, `.mypy_cache/`, `.pytest_cache/`, `.venv/` | Local tool/runtime caches and environments. |

### 3.2 Application Tree (`antordrishti/`)

| Folder / File | Purpose & Integration Status |
|---|---|
| `main.py` (101 L), `run.bat` | Process isolation (`PYTHONNOUSERSITE=1`, `USE_TF=0`), early `torch` DLL preload, logging, DB init, splash → `MainWindow`. **Active**. |
| `README.md` | **Outdated documentation** claiming frontend-only stub status. |
| `requirements.txt` | App dependency manifest (`pywin32` lacks Windows marker; omits `piexif`/`ExifRead` used by metadata tests). |
| `ANTORDRISHTI_MASTER_REPAIR_AND_ENHANCEMENT_REPORT.md` | Prior OCR/DB repair report (2026-11-10). |
| `kannada_report.txt`, `kannada_report1.txt` | Stray sample OCR text reports checked into `antordrishti/`. |
| `logs/antordrishti.log` | Runtime log (221 KB, 1728 lines). **Active**. |
| `app/` (`application.py`, `constants.py`, `resources.py`, `theme.py`) | `QApplication` subclass, DPI scaling, Indic font registration, palette tokens, qtawesome icon map, QSS loader. **Active**. |
| `assets/icons/antordrishti_icon.jpg` (337 KB) | **Unused asset** (never referenced by `resources.py` or any UI widget). |
| `styles/antordrishti.qss` (706 L) | Global institutional teal/graphite stylesheet. **Active** (frequently overridden by inline styles). |
| `core/forensics/doc_exam_engine.py` (780 L) + `examination/` (7 files) | Dual-Track PDF/Raster document forensic examination suite. **Active & Connected** via `doc_exam_widget.py`. |
| `engines/` (`base_engine.py`, `forgery_engine.py`, `ocr_engine_base.py`, `ocr_manager.py`, `tesseract_engine.py`, `indic_ocr_engine.py`, `paddle_engine.py`) | `ocr_*` / `tesseract` / `indic_ocr` / `paddle` are **Active** (Paddle disabled on Windows PIR); `base_engine.py` & `forgery_engine.py` are **Unused Stubs**. |
| `models/` (`case_model.py`, `evidence_model.py`, `document_model.py`, `ocr_models.py`, `finding_model.py`, `analysis_model.py`) | Core dataclasses. `finding_model.py` & `analysis_model.py` are **Stubs / Effectively Unused**. |
| `services/` (17 top-level `.py` + `services/metadata/` 5 `.py`) | App state, SQLite, hashing, doc loading/rendering, ELA, histograms, metadata/GPS/correlation, OCR, image processing, scanner, reports. `stability_service.py` is **Unused/Orphaned**; `metadata_service.detect_anomalies` and `image_processing.compute_histogram` are **Redundant/Orphaned**. |
| `ui/main_window.py`, `menu_bar.py`, `toolbar.py`, `status_bar.py`, `splash_screen.py` | Top-level window shell, menus (mostly no-ops), toolbar, status bar, animated splash. **Active**. |
| `ui/navigation/` (`navigation_panel.py`, `image.png`) | Sidebar navigation (**Active**); `image.png` (47 KB) is **Unused**. |
| `ui/viewer/` (`document_viewer.py`, `viewer_toolbar.py`, `layers_panel.py`) | Canvas & comparison viewer (**Active**); `layers_panel.py` is **Disconnected**; `viewer_toolbar.py` is **Partial**. |
| `ui/inspector/` (`inspector_panel.py`, `file_info.py`, `hash_panel.py`, `forensic_filters.py`, `findings_panel.py`, `typography_profiler.py`) | Right collapsible inspector: `file_info` & `hash_panel` are **Active**; `forensic_filters`, `findings_panel`, `typography_profiler` are **UI-Only/Hardcoded Demos**. |
| `ui/pages/` (19 pages) | Mix of Completed (`dashboard` partial wiring, `document_analysis`, `document_forensics`, `pdf_forensics_page`, `histogram_page`, `ela`, `metadata`, `ocr`), Partial (`evidence_manager`, `reports`, `settings`), Disconnected (`noise_analysis`), and UI-Only (`forgery_detection`, `watermark`, `image_forensics`, `camera_analysis`, `illumination`, `evidence_fusion`, `batch_processing`). |
| `ui/dialogs/` (9 dialogs) | `new_case`, `case_history`, `case_info`, `document_info`, `about`, `command_palette`, `indic_ocr_setup`, `scanner` (**Active**); `export_dialog` (**UI-Only stub**). |
| `ui/widgets/` (6 widget modules) | Reusable widgets (`app_header`, `common`, `doc_exam_widget`, `forensic_widgets`, `gps_map_widget`, `histogram_widget`). **Active**. |
| `test_*.py` (8 suites) | Automated unit & integration tests (non-uniform DB isolation). |

---

## 4. Technology Stack

| Layer | Libraries / Binaries Observed | Actual Role in Codebase |
|---|---|---|
| **GUI Framework** | `PyQt5` (`QtWidgets`, `QtCore`, `QtGui`, `QtCharts` absent, `QtWebEngineWidgets` absent), `QtAwesome` | Desktop shell, `QGraphicsView` canvas, `QThread` async workers, vector icons (`mdi.*`), custom `QPainter` plots/maps/widgets. |
| **Document / PDF** | `PyMuPDF` (`pymupdf` / `fitz`), `reportlab` | PDF page classification, native text/span/drawing/image extraction, 300 DPI rendering, PDF text/struct inspection, single-page PDF report export. |
| **Computer Vision & Image I/O** | `OpenCV` (`cv2`), `NumPy`, `Pillow` (`PIL`), `scikit-image`, `SciPy` | Sauvola thresholding, distance transforms, skeletonization, 2D FFT, Sobel/Canny/Laplacian, CLAHE/bilateral denoising, ELA recompression, template matching, 8/16-bit histogram binning. |
| **Metadata & EXIF** | `Pillow`, `piexif`, `exifread`, optional `exiftool` CLI (`exiftool_bridge.py` — **not installed on host**), `defusedxml` (**absent in `.venv`**, falls back cleanly to guarded `xml.etree.ElementTree`) | EXIF/XMP/IPTC/ICC/MakerNotes/IFD1 thumbnail extraction, DMS→Decimal GPS math, binary JPEG/PNG/TIFF/WebP/HEIC/RAW inspection. |
| **OCR & NLP** | `pytesseract` (`Tesseract 5.5.3.20260724` with 124 packs installed), `torch` + `transformers` (`IndicOCR` `Qwen3.5-0.8B` local weights in `~/.antordrishti/models/indic_ocr`), `paddleocr` v3.7.0 (broken PIR on Win CPU), `langdetect` | Multilingual script & language ID + text/region extraction across English + 22 scheduled Indian languages. |
| **Database** | `sqlite3` (stdlib, WAL mode, FK pragma ON) | Local forensic database (`~/.antordrishti/antordrishti.db` or `ANTORDRISHTI_DB_PATH`). |
| **Hardware Acquisition** | `pywin32` (`win32com.client` WIA), `requests` | Windows WIA scanner COM + HTTP/HTTPS eSCL AirScan & subnet scanning. |

---

## 5. Application Architecture

Antordrishti follows a **central-orchestrator desktop MVC-like architecture** centered on `MainWindow` (`ui/main_window.py`) and a reactive singleton context bus `ApplicationState` (`services/app_state.py`), backed by stateless/singleton domain services (`services/*`, `core/forensics/*`, `engines/*`) and a single shared SQLite gateway (`DatabaseService` in `services/db_service.py`):

```mermaid
flowchart LR
    subgraph Shell["Presentation Shell (PyQt5)"]
        Splash["AntordrishtiSplash"]
        MW["MainWindow (Orchestrator)"]
        Header["ApplicationHeader"]
        Nav["NavigationPanel"]
        Tabs["QTabWidget + QStackedWidget (15 Pages)"]
        Insp["InspectorPanel"]
        SB["ForensicStatusBar"]
    end

    subgraph State["Shared State & Models"]
        AppState["ApplicationState (context_changed)"]
        Models["CaseModel / EvidenceModel / DocumentModel"]
    end

    subgraph Async["Background QThreads"]
        OCR_W["OCRWorker"]
        Hist_W["HistogramWorker"]
        Meta_W["MetadataExtractionWorker"]
        Exam_W["DocumentExaminationWorker"]
        Scan_W["ScanWorker / IndicOCRInstallWorker"]
    end

    subgraph Backend["Domain Services & Engines"]
        DocSvc["document_service + hash_service"]
        MetaSvc["forensic_metadata_service + metadata/*"]
        HistSvc["histogram_service"]
        ImgSvc["image_processing + ela_service"]
        OCRSvc["ocr_service + ocr_manager + Tesseract/IndicOCR"]
        DocExam["DocumentExaminationEngine (7 Analyzers)"]
        RptSvc["ReportGenerator"]
        DB["DatabaseService (SQLite WAL)"]
    end

    Splash --> MW
    MW --> Header & Nav & Tabs & Insp & SB
    MW <--> AppState
    AppState --> Models
    MW --> DocSvc
    Tabs --> OCR_W & Hist_W & Meta_W & Exam_W & Scan_W
    Tabs --> ImgSvc & RptSvc
    OCR_W --> OCRSvc --> DB
    Hist_W --> HistSvc --> DB
    Meta_W --> MetaSvc --> DB
    Exam_W --> DocExam
    RptSvc --> DB
    MW --> DB
```

### Architectural Characteristics Observed
- **Direct Coupling:** While `ApplicationState.context_changed` synchronizes active `(case, evidence, document)` context cleanly across registered pages (`_sync_context_to_pages`), several UI components bypass service abstraction layers: `DashboardPage`, `EvidenceManagerPage`, `CaseHistoryDialog`, and `MainWindow` directly invoke `get_db()` and sometimes execute raw SQL (`db._conn.execute(...)`).
- **Two Unconnected Engine Layers:** `engines/forgery_engine.py` (`BaseEngine`, `ForgeryEngine`, `OCREngine`, `MetadataEngine`, `ReportEngine`) represents an abandoned earlier abstraction; all real engines were later implemented under `services/*`, `engines/ocr_manager.py`, and `core/forensics/*`.
- **Single-Connection SQLite Singleton:** Background `QThread`s (`OCRWorker`, etc.) share the exact same `sqlite3.Connection` (`self._conn`) with the GUI thread without a mutex (`threading.Lock`).

---

## 6. Application Startup and Execution Flow

### 6.1 Startup & Document Lifecycle Flow

```mermaid
flowchart TD
    Start["main.py: Env Isolation (PYTHONNOUSERSITE=1, USE_TF=0, sys.path purge)"] --> Torch["Pre-import torch (avoid WinError 1114 c10.dll)"]
    Torch --> LogApp["setup_logging() + AntordrishtiApp (High-DPI, QFont, QSS)"]
    LogApp --> DBInit["get_db(): SQLite connect + _init_schema() migrations"]
    DBInit --> Splash["AntordrishtiSplash.start() (2500ms fixed timer)"]
    Splash -->|done_callback| MWInit["MainWindow(): Build Header/Menu/Toolbar/Nav/Inspector/15 Pages"]
    MWInit --> OCRInit["OCRPage.__init__ -> OCRManager.initialize() & ModelManager (x2 sync probing!)"]
    OCRInit --> Restore["QTimer(200ms): _restore_workspace() (splitter, last case, last file)"]
    Restore --> LoadDoc["_load_document(path)"]
    LoadDoc --> DocSvc["document_service.load_document(): SHA-256/MD5 + Metadata + PIL/fitz"]
    DocSvc --> Viewer["DocumentViewer.load_file() (calls load_document() a 2nd time!)"]
    Viewer --> Context["app_state.set_current_context() -> _sync_context_to_pages()"]
    Context --> SyncHeavy["Sync Heavy Work on GUI Thread: PdfForensics + OCRPage preview/hash + HistogramWorker launch + MetadataWorker launch"]
```

### 6.2 Measured Startup Timings & Lifecycle Bottlenecks
Measured in non-destructive read-only offscreen mode (`ANTORDRISHTI_DB_PATH` pointed to temp DB, excluding the `2.5 s` splash delay):
- **`import torch` in `main.py:31`:** **5.71 s**
- **UI module imports (`AntordrishtiApp`, `MainWindow`):** **2.26 s**
- **`AntordrishtiApp(sys.argv)` init:** **0.05 s**
- **`MainWindow()` constructor:** **23.10 s**
- **Total Cold Init (pre-restore):** **31.12 s** (plus `2.50 s` fixed splash timer if run via `main()`).

**Root Causes of Startup & Switching Slowness:**
1. **Eager Instantiation of All 15 Pages:** `MainWindow._build_pages()` (`main_window.py:233–258`) constructs every page up front. `OCRPage.__init__()` (`ui/pages/ocr.py:989–990`) invokes `OCRManager.initialize()` and `ModelManager._refresh_registry()`, running `tesseract --version` / `--list-langs`, importing `paddleocr` / `paddlex`, and scanning IndicOCR files **twice synchronously on the GUI thread (~20+ seconds)**.
2. **Double/Triple Document Loading & 6–8× Hashing:** `MainWindow._load_document` calls `document_service.load_document(path)` (3 full-file hashes: `calculate_hashes` + pre/post metadata SHA-256), then calls `doc_page.document_viewer.load_file(path)` (`document_viewer.py:691`) which calls `load_document(path)` **a second time**, then `_sync_context_to_pages()` triggers `PdfForensicsWorkspace._run_examination()` (`pdf_forensics_page.py:885`, calling `examine_evidence_metadata` synchronously **a third time**) AND `OCRPage.load_document()` calling `calculate_hashes()` + CPU-intensive `cv2.fastNlMeansDenoisingColored` synchronously on the GUI thread!
3. **No Shutdown Worker Teardown:** `MainWindow.closeEvent()` (`main_window.py:1242–1245`) only calls `_save_workspace()`. It does not terminate or wait on running `OCRWorker`, `HistogramWorker`, `DocumentExaminationWorker`, or `MetadataExtractionWorker` instances, risking `QThread: Destroyed while thread is still running` crashes if closed mid-task. (`MetadataPage.closeEvent` cancels its worker, but `OCRPage` and `DocumentExaminationWidget` rely on manual cleanup or lack `MainWindow` coordination.)

---

## 7. Module-by-Module Analysis

| Package / Module | Classes / Key Functions | Actual Responsibility & Assessment |
|---|---|---|
| `app/application.py` | `AntordrishtiApp`, `_qt_message_handler` | Suppresses benign HarfBuzz OpenType & `QPainter` size-0 warnings, enables High-DPI, registers `Nirmala`/`Mangal` Indic fonts, applies global QSS. |
| `app/constants.py` | `AppStatus`, `NavPage`, `OCR_INDIAN_LANGUAGES` | Central enums. `NavPage.NOISE_ANALYSIS` exists here without a registered page in `MainWindow`. |
| `app/resources.py` | `Icons`, `get_icon`, `load_stylesheet` | Patches `qtawesome.CharIconEngine.pixmap` against 0-size painter errors; loads `antordrishti.qss`. `ASSETS_DIR`/`ICONS_DIR` unused. |
| `app/theme.py` | `Colors`, `Fonts`, `Spacing`, `Sizes`, `Bg`, `Border`, `Text`, `Brand` | Unified institutional teal (`#229D91`) & graphite (`#17212D`) tokens. (`Brand.GOLD` is aliased to `#229D91` at line 202.) |
| `core/forensics/doc_exam_engine.py` | `DocumentContextLoader`, `DocumentExaminationEngine` | Dual-track forensic PDF/image loader (`fitz`, `OpenCV`, Sauvola, FFT, distance transform, skeletonization) + risk aggregator (`min(100, high*28 + med*12 + low*4)`). |
| `core/forensics/examination/*` | 7 Analyzer classes | Deterministic & CV rule-based examiners (Typography, Writer, Signature, Handwriting, Text Layout, Stamp/Seal, Printed Text). |
| `engines/forgery_engine.py`, `base_engine.py` | `BaseEngine`, `ForgeryEngine`, `OCREngine`, `MetadataEngine`, `ReportEngine` | Legacy unimplemented stubs (`_connected = False`, `NotImplementedError`). |
| `engines/ocr_manager.py`, `tesseract_engine.py`, `indic_ocr_engine.py`, `paddle_engine.py` | `OCRManager`, engine wrappers | Working Tesseract + conditional IndicOCR (`Qwen3.5-0.8B`); PaddleOCR unusable on Windows CPU PIR. |
| `services/app_state.py` | `CurrentDocumentContext`, `ApplicationState` | Clean context broadcast bus (`context_changed`). |
| `services/db_service.py` | `DatabaseService` | SQLite persistence (13 tables). Lacks thread lock despite background thread writes; broken `get_ocr_regions_for_run`; `ocr_pages`/`schema_version` unused. |
| `services/document_service.py` | `load_document`, `render_page_image`, `render_thumbnail`, `classify_pdf_page` | Read-only file ingestion, PyMuPDF/Pillow rendering, canonical PDF page classification. |
| `services/ela_service.py` | `generate_ela`, `generate_ela_from_array` | Real JPEG recompression residual difference generator (1–100 quality, scaled). |
| `services/file_service.py` | `get_file_info`, `format_file_size`, `is_supported_*` | Extension-only filter (`jpg/jpeg/png/tif/tiff/bmp/webp/pdf`); rejects HEIC/RAW unlike metadata engine. |
| `services/hash_service.py` | `calculate_hashes`, `verify_hash` | Read-only chunked SHA-256 + MD5. |
| `services/histogram_service.py` | `HistogramData`, `calculate_forensic_histogram`, `render_histogram_plot_image` | 8/16-bit histogram calculation, CDF, normalized densities, ROI & processed-view support, exports. |
| `services/image_processing.py` | Filters, edge detectors, `estimate_noise_variance`, `generate_noise_map` | Working OpenCV utilities; legacy `compute_histogram` duplicated/unused. |
| `services/forensic_metadata_service.py` + `services/metadata/*` | `examine_evidence_metadata`, `analyze_gps_metadata`, `correlate_case_metadata`, `exiftool_bridge` | Comprehensive EXIF/XMP/IPTC/ICC/MakerNotes/Thumbnail/GPS/Consistency/Correlation engine. |
| `services/metadata_service.py` | `sanitize_metadata`, `detect_anomalies` | Derivative sanitizer (`COMPLETED`); `detect_anomalies` unused. |
| `services/ocr_service.py`, `ocr_preprocessing.py`, `language_identifier.py`, `indic_ocr_installer.py`, `model_manager.py` | `OCRWorker`, `analyze_image_quality`, `identify_language`, `IndicOCRInstaller`, `ModelManager` | Full async OCR orchestration + quality/preprocessing + HF model downloader + script/lang ID. |
| `services/report_service.py` | `ReportGenerator`, `generate_case_report` | Generates full TXT report (OCR + Histogram + Metadata/GPS) and 1-page partial PDF report. |
| `services/scanner_service.py` | `WIAScanner`, `IPScanner`, `NetworkScanner`, `ScanWorker` | Windows WIA + AirScan/eSCL client (COM apartment & WIA BMP-as-TIFF bugs). |
| `services/stability_service.py` | `analyze_stability` | Completely orphaned/unused OCR preprocessing stability module. |

---

## 8. Feature-by-Feature Implementation Audit & Consolidated Matrix

**Classification Key:** `COMPLETED` | `PARTIALLY IMPLEMENTED` | `UI ONLY` | `IMPLEMENTED BUT DISCONNECTED` | `BROKEN` | `NOT IMPLEMENTED`

| Feature | Implementation Status | UI Status | Backend Status | Integration Status | Priority |
|---|---|---|---|---|---|
| **PDF Processing & Rendering** | `COMPLETED` | `DocumentViewer` + `PdfForensicsWorkspace` | `PyMuPDF` rendering, `classify_pdf_page`, embedded image extraction | Connected (`MainWindow` syncs context; `DocumentViewer` double-loads on open) | P1 |
| **Document Examination (7 Modules)** | `COMPLETED` | `DocumentExaminationWidget` in `DocumentForensicsPage` | `DocumentExaminationEngine` + 7 deterministic/CV analyzers + `QThread` | Connected (bridged to Findings & EvidenceHeader) | P2 |
| **Histogram Analysis** | `COMPLETED` | `HistogramPage` + `ForensicHistogramWidget` (7 modes, ROI, stats) | `histogram_service` (8/16-bit, NumPy bincount, SQLite cache) + `QThread` | Connected (with Processed-buffer callback bug in `MainWindow.is_modified()`) | P1 |
| **EXIF & Metadata Analysis** | `COMPLETED` | `MetadataPage` (15 tabs, Portrait preview, 4-col table, Compare) | `forensic_metadata_service` + `services/metadata/*` + `MetadataExtractionWorker` | Connected (`ExifTool` optional bridge ready, binary absent on host) | P2 |
| **GPS Extraction & Visualization** | `COMPLETED` | `GpsForensicsPanel` + offline `QPainter` coordinate preview | `gps_forensics.py` (DMS/Decimal/validation/UTC/datum) | Connected | P2 |
| **Cross-Evidence Metadata Correlation** | `COMPLETED` | `Compare` sub-tab in `MetadataPage` | `correlation_engine.py` + `get_all_metadata_examinations_for_case` | Connected | P3 |
| **OCR & Text Extraction** | `PARTIALLY IMPLEMENTED` | `OCRPage` (6 result tabs, region overlay, split view) | `OCRWorker` + `TesseractEngine` + `IndicOCR` (Qwen3.5-0.8B) | Connected, with broken `.json` export, wrong review threshold (`0.6` vs `0-100`), broken manual `"Tesseract OCR"` selection, double DB save | P0 |
| **PaddleOCR Engine** | `BROKEN` | Listed in `OCRPage` / `ModelManager` | Fails on Windows CPU (Paddle 3.3.1 PIR `ConvertPirAttribute2RuntimeAttribute`) | Conditional skip/fallback in `OCRManager` | P2 |
| **Error Level Analysis (ELA)** | `COMPLETED` | `ELAPage` (Quality + Scale sliders + viewer) | `ela_service.generate_ela_from_array` | Connected (`ELAPage` runs sync on GUI thread) | P2 |
| **Noise Pattern Analysis** | `IMPLEMENTED BUT DISCONNECTED` | `NoiseAnalysisPage` | `image_processing.estimate_noise_variance` / `generate_noise_map` | Orphaned (`NavPage.NOISE_ANALYSIS` not registered in `NavigationPanel`/`MainWindow`) | P2 |
| **Image Enhancement & OpenCV Filters** | `COMPLETED` | `DocumentAnalysisPage` (`ForensicToolsPanel`) | `image_processing.py` (blur, edge, contrast, threshold, HSV, channels) | Connected (`ViewerToolbar` Select/Pan/ROI/Measure/Annotate unimplemented) | P2 |
| **Forgery Detection (Copy-Move / Splicing / Resampling / Inpainting)** | `UI ONLY` | `ForgeryDetectionPage` + `ImageForensicsPage` | `engines/forgery_engine.py` stub (`NotImplementedError`), zero ML/DL weights | Disconnected (`"Analysis engine not connected"`) | P1 |
| **Watermark Detection** | `UI ONLY` | `WatermarkPage` (`EngineNotConnectedWidget`) | None | Disconnected | P3 |
| **Source Camera Analysis** | `UI ONLY` | `CameraAnalysisPage` (`EngineNotConnectedWidget`) | None (aside from EXIF/MakerNotes in `MetadataPage`) | Orphaned & Disconnected | P3 |
| **Illumination Analysis** | `UI ONLY` | `IlluminationPage` (`EngineNotConnectedWidget`) | None | Orphaned & Disconnected | P3 |
| **Database & Persistence** | `PARTIALLY IMPLEMENTED` | Used across Dashboard, Cases, Evidence, OCR, Metadata, Histogram | `DatabaseService` (13 SQLite tables) | Connected, but missing thread locks (`QThread` writes), broken `get_ocr_regions_for_run`, incomplete FKs/cascades | P0 |
| **Case Management** | `PARTIALLY IMPLEMENTED` | `NewCaseDialog`, `CaseHistoryDialog`, `CaseInfoDialog`, `DashboardPage` | `DatabaseService` cases/events CRUD | Miswired (`Dashboard` "Open Case" opens New Case; Case info edit/Close/Lock/Archive are no-ops) | P1 |
| **Evidence Manager** | `PARTIALLY IMPLEMENTED` | `EvidenceManagerPage` | `DatabaseService` + `hash_service` | `View Details` unconnected; Export fakes success via empty `ExportDialog` | P1 |
| **Evidence Fusion** | `UI ONLY` | `EvidenceFusionPage` | None | Disconnected | P1 |
| **Report Generation & Export** | `PARTIALLY IMPLEMENTED` | `ReportsPage`, `ExportDialog` | `ReportGenerator` (TXT strong, PDF 1-page partial, HTML broken, Print stub) | Miswired (`ReportsPage` passes `dict` as `OCRDocumentResult`, ignores checkboxes) | P1 |
| **Scanner Acquisition** | `COMPLETED` | `ScannerDialog` | `scanner_service.py` (WIA + eSCL) | Connected (WIA saves BMP bytes as TIFF/PNG; GUI freezes on network discovery; COM init bug in `ScanWorker`) | P1 |
| **Batch Processing** | `UI ONLY` | `BatchProcessingPage` (file queue UI works) | None (`"Batch processing engine not connected"`) | Disconnected | P2 |
| **Settings / Preferences** | `PARTIALLY IMPLEMENTED` | `SettingsPage` (9 tabs) | `QSettings` saves **only** `ocr/tesseract_path` | 8.5 of 9 tabs are dead controls without Save/Apply | P2 |
| **Inspector Sub-panels** | `PARTIALLY IMPLEMENTED` | `FileInfoPanel` & `HashPanel` active; `FindingsPanel`, `TypographyProfiler`, `ForensicFilters` static/fake | `HashPanel` Verify button skips actual re-hash | Mixed (`FindingsPanel` shows hardcoded demo cards `F-001 87%`, `F-002 23%`) | P1 |
| **Main Menu Bar** | `PARTIALLY IMPLEMENTED` | `MenuBarManager` (10 top menus, ~140+ actions) | Only ~25–30 actions wired | ~70%+ of menu actions are `lambda: None` no-ops | P2 |

---

## 9. PDF and Document Processing Audit

- **Loading & Rendering (`services/document_service.py`, `ui/viewer/document_viewer.py`):**
  - PDF rendering uses `PyMuPDF` (`fitz` / `pymupdf`) with `Matrix(zoom * 150 / 72)` (`_render_pdf_page` L236–260) and thumbnail scaling (`render_thumbnail` L188–217).
  - Supports multi-page navigation (`First`, `Prev`, `Next`, `Last`, page spin/label, thumbnail filmstrip up to PDF pages), zoom, rotation (`rotate_cw`/`rotate_ccw`), and 4 visual comparison modes (`Processed`, `Original`, `Split`, `Overlay` with opacity slider).
  - **Bug in `DocumentViewer`:** `_open_document_tab()` in `MainWindow` (`427–462`) is unfinished/unused—multi-document tabbing does not work (`QTabWidget` only ever holds Tab 0 titled `"Dashboard"`).
- **PDF Structural Forensics (`ui/pages/pdf_forensics_page.py`, `services/forensic_metadata_service.py:inspect_pdf_forensics`):**
  - Safely opens PDF as data without executing scripts; inspects PDF version, page count, encryption flag, linearization (`is_fast_webaccess`), total XRef count, Info dictionary (`Title`, `Author`, `Creator`, `Producer`, `CreationDate`, `ModDate`), XMP XML packets, embedded attachments (`embfile_count()`), catalog JavaScript scanning (`/JavaScript`, `/JS`), page-by-page classification (`TEXT`/`IMAGE`/`BOTH`/`BLANK`, capped at 25 pages), and embedded raster stream extraction (`doc.extract_image(xref)`).
  - Also `MetadataPage` extracts embedded PDF raster images (`extract_embedded_images_from_pdf`, capped at 50 pages) into a clickable strip allowing examiners to audit stream properties (`XRef`, format, dims, bytes) and export individual extracted images without mutating the source PDF.
- **Dual-Track Document Examination (`core/forensics/doc_exam_engine.py` & `examination/`):**
  - Combines Track A native vector/stream inspection (`rawdict` spans, font subset prefixes, `Tc`/`Tw` operators, CTM/baseline regression, `3 Tr` hidden text, white-out overlapping `get_drawings()`, embedded raster Z-order) and Track B 300 DPI CV analysis (Sauvola binarization, skew correction, Euclidean distance transform, skeletonization, 2D FFT spectral peaks, CIELAB stamp segmentation, NCC clone detection `> 96%`).
  - Covers up to `max_pages = 6` (`doc_exam_engine.py:411`), though `WriterAnalysisAnalyzer` compares Page 1 vs Page 2 (ignoring pages 3+) and `HandwritingExaminationAnalyzer` / `PrintedTextForensicsAnalyzer` inspect `pages[0]` only.

---

## 10. Image Forensics Audit

- **Implemented Classical OpenCV / DSP Tools:**
  1. **Document Analysis (`ui/pages/document_analysis.py` + `services/image_processing.py`):** Interactive grayscale, brightness/contrast, Gaussian/median/box blur, sharpen, noise injection, Canny/Sobel/Laplacian edges, binary/Otsu/adaptive thresholding, HSV conversion, R/G/B channel isolation, and live embedded histogram chart preview (`HistogramResult` PNG buffer). Supports undo/redo history in `DocumentViewer` and logs operations to `processing_history`. Note `ViewerToolbar` tools (`Select`, `Pan`, `ROI`, `Measure`, `Annotate`) are unimplemented NoOps.
  2. **Error Level Analysis (`ui/pages/ela.py` + `services/ela_service.py`):** Re-saves working image in-memory to JPEG (`quality` 1–100) and scales `cv2.absdiff` (`scale` 1–50). Runs synchronously on GUI thread.
  3. **Scientific Histogram Analysis (`ui/pages/histogram_page.py` + `services/histogram_service.py`):** Genuine 8-bit (`uint8`, 256 bins) and 16-bit (`uint16`, full native intensity range) histograms using `np.bincount`, explicit BGR→RGB ordering, alpha exclusion, HDR/float32 explicit limitation error, 7 visualizations (`Grayscale`, `RGB Combined`, `Red`, `Green`, `Blue`, `CDF`, `Normalized`), tonal band percentages (`0–85`, `86–170`, `171–255`), neutral rule-based interpretation, drag-ROI comparison, CSV/TXT/PNG exports, and SQLite multi-key persistence.
  4. **Noise Variance & Noise Map (`ui/pages/noise_analysis.py` + `services/image_processing.py`):** Implements `estimate_noise_variance` and `generate_noise_map` (`image - medianBlur`), but the page is completely unreachable in the UI.
- **Unimplemented Image Forensics (`UI ONLY`):**
  - Copy-Move (SIFT/ORB/Block-matching on `ForgeryDetectionPage`), Splicing Detection, Resampling/Interpolation, Inpainting, Deep Learning Forgery Localization Heatmaps/Masks, JPEG Double Compression Maps (`ImageForensicsPage`), DCT/DWT/FFT interactive tabs (`ImageForensicsPage`), Illumination Direction (`IlluminationPage`), Watermark LSB/DCT/DWT (`WatermarkPage`), PRNU/Sensor Camera Identification (`CameraAnalysisPage`).

---

## 11. Metadata and EXIF Analysis

- **Primary & Fallback Extraction Engines:**
  - `services/metadata/exiftool_bridge.py` supports read-only `exiftool -j -G1 -a -u -struct` when an `exiftool` executable is present on `PATH`, `ANTORDRISHTI_EXIFTOOL_PATH`, or `tools/exiftool.exe`. **Confirmed absent on this host** via `where.exe` and disk search.
  - When absent, automatically engages a native multi-parser pipeline: `Pillow` (`ExifTags`), `piexif`, `exifread` (restricted safely to JPEG/TIFF/HEIC/RAW formats), `PyMuPDF` (PDF), and custom binary container parsers for JPEG markers (`SOF`, `DQT` + IJG quality estimation, `COM`, `APP0/1/2/13/14`), PNG chunks (`IHDR`, `tEXt`, `iTXt`, `pHYs`), TIFF endianness/tags, WebP RIFF, ISOBMFF `ftyp` (`HEIC`/`HEIF`/`AVIF`/`CR3`), RAW signatures (`CR2`/`NEF`/`ARW`/`DNG`/`RAF`), and binary ICC color profiles.
- **Original File Integrity:** Always reads original file bytes strictly in read-only mode (`pre_exam_sha256` & `post_exam_sha256` recorded); `sanitize_metadata()` writes derivative files only and rejects same-path overwrites (`metadata_service.py:37`).
- **GPS Forensic Analysis (`services/metadata/gps_forensics.py` & `ui/widgets/gps_map_widget.py`):**
  - Genuinely extracts raw GPS tags, converts DMS rationals/tuples/XMP comma strings into 7-decimal coordinates, handles `N/S` & `E/W` hemispheres, `GPSAltitude` + `GPSAltitudeRef` (below/above sea level), validates coordinate bounds (`[-90, 90]`, `[-180, 180]`, DMS `< 60`), flags sign/ref contradictions, Null Island `(0, 0)`, partial axis sets (`PARTIAL`), and missing `GPSMapDatum` without assuming WGS-84.
  - Separates GPS UTC date/time from local EXIF timestamps and flags `> 24h` cross-clock anomalies.
  - Renders offline equirectangular + regional zoom coordinate map preview via `QPainter` (`OfflineCoordinatePreview`), suppressing markers whenever coordinates are absent/partial/invalid.
- **Normalization, Consistency, Findings & Correlation (`normalization_and_validation.py`, `correlation_engine.py`):**
  - Preserves raw tag names/values alongside normalized ISO formats, unknown numeric tags (`0xXXXX`), MakerNotes, and IFD1 thumbnail byte extraction + MAE visual comparison against primary pixels (with neutral explanations, never equating thumbnail mismatch with proof of tampering).
  - Compares same-case evidence profiles (`MATCHING`, `DIFFERENT`, `MISSING`, `CONFLICTING`) + Haversine GPS distance in km/m.
- **UI Integration & Performance:** `MetadataPage` runs extraction asynchronously via `MetadataExtractionWorker(QThread)` with monotonic `request_id` stale-result protection, hash-keyed SQLite cache (`get_cached_metadata_examination(evidence_id, sha256)`), lazy Raw JSON expansion (`180k` char limit), 4-column tables, and copy/JSON/TXT export. *(Note: `MetadataPage` & `GpsForensicsPanel` retain the legacy bronze/gold `#A77B35` / `#F8F3E9` visual palette rather than the `#229D91` teal theme.)*

---

## 12. OCR System Audit

- **Configured Engines (`antordrishti/engines/`):**
  1. **Tesseract OCR (`tesseract_engine.py`):** Installed (`Tesseract v5.5.3.20260724`, 124 language packs; 23 mapped Indian + English languages). Separates 17 direct `.traineddata` languages from 6 fallback-mapped languages (`Dogri`, `Konkani`, `Maithili`, `Santali` → `hin`; `Kashmiri` → `urd`; `Manipuri` → `ben`). Suboptimal double subprocess invocation (`image_to_string` + `image_to_data`).
  2. **Bodhan AI IndicOCR (`indic_ocr_engine.py`, `indic_ocr_installer.py`):** Conditional neural VLM (`Qwen3.5-0.8B` via HuggingFace `AutoProcessor` + `AutoModelForImageTextToText` in `torch.float32`, ~3.2+ GB RAM despite UI claiming `400 MB`). Weights & modular IDP code (`idp_layout.py`, `idp_model_ppdoc.py`, `indic_ocr.py`, etc.) exist in `~/.antordrishti/models/indic_ocr`, **yet `IndicOCREngine` bypasses the PP-DocLayoutV3 layout modules completely**, emits synthetic `confidence = 95.0 if text else 0.0`, and returns zero `word_regions`.
  3. **PaddleOCR (`paddle_engine.py`):** `PaddleOCR v3.7.0` package installed in `.venv`, **disabled/unusable on Windows CPU** due to `PaddlePaddle 3.3.1` oneDNN PIR executor error (`ConvertPirAttribute2RuntimeAttribute`) and uncached Indian weights; restricted to English only (`126–132`).
  4. **PyMuPDF Native/Mixed PDF Extraction (`ocr_service.py`, `document_service.py`):** Extracts native digital text directly in Automatic mode; crops embedded image areas in Mixed pages.
- **Confirmed Runtime / Code Defects in OCR Pipeline:**
  - **Broken Manual Tesseract Selection:** `OCRWorker` (`ocr_service.py:428–431`) passes full language names (`"Hindi"`) instead of ISO 3-letter codes (`"hin"`) when a user explicitly selects `"Tesseract OCR"`, causing `TesseractEngine.recognize()` (`327–342`) to reject every language.
  - **Broken JSON Report Export:** `OCRPage` (`ui/pages/ocr.py:1971, 1974`) imports nonexistent `export_ocr_result_json` from `services.ocr_service`.
  - **Hardcoded A4 Coordinates on Mixed PDFs:** `_extract_mixed_pdf_page()` (`ocr_service.py:666–667`) divides by hardcoded `595.0 × 842.0` instead of `page.rect` dimensions.
  - **Review Queue Scale Mismatch:** `ocr.py:1773` compares `conf < 0.6`, whereas engines emit `0.0–100.0`, silently hiding 1%–59% low-confidence words.
  - **Broken Object Attribute Lookups:** `ocr.py:1567–1570` (`page.detected_script`), `1598–1599` (`examination_started`/`completed`), `1733` (`result.quality_report`), `1737` (`"High"` vs `"High Agreement"`), and `ocr_service.py:512–514` (missing `"engine"` key in consensus dicts).
  - **Double DB Persistence + Cross-Thread SQLite:** Both `OCRWorker.run()` (background thread) and `OCRPage._persist_result()` (GUI thread) call `db.save_ocr_result()`.
  - **Worst-Case 26+ Pass Latency:** When script confidence is `< 60` on Latin fallback (`ocr_service.py:385–389`), loops across 13 candidate languages running dual-engine passes plus up to 4 preprocessing variants (`_run_multi_variant_ocr`).
  - **WinError 1114 Risk Outside `main.py`:** Observed live during unittest runs (`test_indic_ocr_suite`, `test_master_repair_suite`): importing `torch` lazily after OpenCV/Qt fails with `OSError: [WinError 1114] ... c10.dll`.

---

## 13. Machine Learning and Forgery Detection Audit

| Documented / Expected Component | Actual Finding in Codebase |
|---|---|
| **CNN / ViT / Swin Image Forgery Models** | **NOT IMPLEMENTED.** Zero forgery classification/localization neural networks, checkpoints, ONNX graphs, training scripts, or dataset loaders exist anywhere in the repository. |
| **Deep Learning Runtime (`PyTorch` / `Transformers`)** | Used **exclusively** for Bodhan AI `IndicOCR` (`Qwen3.5-0.8B` VLM) and as a DLL pre-load shim (`main.py:30–33`, `paddle_engine.py:32–35`). `torchvision` is listed in `requirements-docker.txt` without a single import. `HAS_ONNXRUNTIME` in `doc_exam_engine.py:28` is unused. |
| **Forgery Detection Engines (`engines/forgery_engine.py`)** | `ForgeryEngine` subclasses `BaseEngine` with `_connected = False` and `raise NotImplementedError`. |
| **Implemented Non-ML Forgery/Tampering Analysis** | Strictly classical CV / DSP / rule-based (`core/forensics/examination/*` for PDF/document typography, white-out occlusion, hidden text, signature clone NCC `> 96%`, digital stamp flatness; `ela_service.py` JPEG error residual; `forensic_metadata_service.py` container/EXIF/GPS/thumbnail consistency). |

---

## 14. Database Architecture Audit

- **Engine & Storage (`services/db_service.py`):** SQLite3 (`sqlite3.Row`, `WAL` journal mode, `PRAGMA foreign_keys=ON`, `timeout=5.0`). Resolves to `ANTORDRISHTI_DB_PATH` or `~/.antordrishti/antordrishti.db` (observed live file on host: `3.38 MB` + `4.57 MB` WAL), falling back to `<temp>/antordrishti/antordrishti.db` on permission error. *(Note: relative filenames without directory separators trigger `os.makedirs("")` OSError fallback.)*
- **Complete Schema (13 Tables):**
  1. `cases` (PK `id`, `UNIQUE case_id`, `case_name`, `title`, `examiner`, `organization`, `description`, `reference_number`, `date`, `notes`, `status`, `created_at`, `modified_at`)
  2. `evidence_items` (PK `id`, FK `case_id -> cases`, `evidence_id` **[not UNIQUE]**, `name`, `evidence_type`, `source`, `file_path`, `sha256`, `md5`, `status`, `notes`, `reviewed`, `relevant`, `created_at`, `imported_at`, `file_type`, `file_size`, `mime_type`, `page_count`, `width`, `height`)
  3. `metadata_examinations` (PK `id`, FK `case_id -> cases`, `evidence_id`, `file_path`, `sha256`, `detected_format`, `status`, `flags_json`, `summary_json`, `full_data_json`, `examined_at` + migrated `schema_version`, `engine_info_json`, `gps_json`, `findings_json`; index `idx_meta_lookup(evidence_id, sha256)`)
  4. `ocr_results` (PK `id`, **NO FKs**, `evidence_id`, `case_id`, `page_number`, mode/classification/lang/script/conf/text/edited_text/engine/provenance/timestamps)
  5. `ocr_regions` (PK `id`, FK `ocr_result_id -> ocr_results CASCADE`, bbox, text, confidence, engine, + migrated script/lang/order/warnings)
  6. `ocr_runs` (PK `id`, FK `ocr_result_id -> ocr_results CASCADE`, `evidence_id`, `case_id`, engine/model/variant/conf/text/time/status + unpopulated migrated `preprocessing_config`/`started_at`/`completed_at`/`integrity_sha256`)
  7. `ocr_pages` (**Orphaned**, FK `ocr_run_id -> ocr_runs CASCADE` — never written or read)
  8. `processing_history` (PK `id`, **NO FKs**, `evidence_id`, `case_id`, `operation`, `parameters`, `timestamp` — write-only, no read API)
  9. `case_events` (PK `id`, FK `case_id -> cases CASCADE`, `evidence_id`, `event_type`, `description`, `timestamp`)
  10. `histogram_analyses` (PK `id`, `UNIQUE analysis_run_id`, **NO FKs**, multi-key `(evidence_id, sha256, representation, page_number, dpi, roi_key)`, `histograms_json`, `stats_json`, `computed_at`)
  11. `recent_files` (PK `id`, `file_path`, `file_name`, `file_type`, `opened_at`)
  12. `workspace_state` (PK `id`, `UNIQUE key`, `value`)
  13. `schema_version` (**Orphaned**, `version` — never read or written)
- **Data Integrity & Concurrency Bugs Identified:**
  1. **`get_ocr_regions_for_run(ocr_run_id)` (`db_service.py:980–1000`) is permanently broken:** Queries `WHERE ocr_run_id = ?` on `ocr_regions` (column does not exist), catching `OperationalError` and silently returning `[]`.
  2. **Unsynchronized Multi-Thread Access:** Single `self._conn` shared across main GUI thread and `QThread` workers (`check_same_thread=False`) without a `threading.Lock`.
  3. **Inconsistent Transaction Boundaries:** Only `save_metadata_examination` uses `with self._conn:`; multi-statement operations like `save_ocr_result()` can leave partial deletes on mid-loop failures.
  4. **Incomplete Cascades & Missing Findings Table:** Deleting a case leaves orphan rows in `ocr_results` (and child `ocr_regions`/`ocr_runs`), `processing_history`, and `histogram_analyses`. Deleting an evidence item does not cascade to `metadata_examinations`, `ocr_results`, `histogram_analyses`, or `case_events`. Document examination findings (`DocumentExaminationEngine` & `PdfForensicsWorkspace`) have no database table and exist only in memory unless exported manually.
  5. **Direct Raw SQL Bypass:** `main_window.py:589, 832` and `case_history_dialog.py:181` mutate `db._conn` directly instead of calling `db.add_case_event()`.

---

## 15. Case Management Audit

- **Implemented Workflow:**
  - `NewCaseDialog` (`ui/dialogs/new_case_dialog.py`) generates sequential `CASE-YYYY-NNNNNN` IDs, validates fields, inserts into `cases`, and logs a `"Case Created"` event (`NewCaseDialog.title_edit` property has a minor dead reference to nonexistent `self._title`).
  - `MainWindow._ensure_current_case()` auto-creates `"Untitled Forensic Investigation Case"` whenever evidence is opened without an active case.
  - `CaseHistoryDialog` (`ui/dialogs/case_history_dialog.py`) lists/opens/deletes persisted cases.
  - `MainWindow._save_workspace()` / `_restore_workspace()` persists and restores `active_case_id`, `active_document`, and splitter sizes across restarts.
- **Confirmed Gaps & Miswiring:**
  - `DashboardPage.open_case_clicked` is wired to `_on_new_case` instead of `_on_open_case_history` (`main_window.py:336`).
  - `CaseInfoDialog` (`ui/dialogs/case_info_dialog.py`) is strictly read-only despite its docstring claiming editing support.
  - Menu actions **Open Case** (in `&Case` menu), **Close Case**, **Lock Case**, **Archive Case**, **Case Documents/Evidence/Findings/Notes/Timeline/Audit Trail**, and **Export Case Package** are all `lambda: None` no-ops (`ui/menu_bar.py:133, 287–303`).
  - `DashboardPage` shows `"0 Metadata/Format Flags"` / recent evidence via direct SQL queries on `evidence_items` and `metadata_examinations`, whereas `EvidenceManagerPage` relies partly on a 2000ms parent-walking polling timer (`_check_case_update`) and has an unconnected `"View Details"` button.

---

## 16. Report Generation and Export Audit

- **TXT Forensic Report (`services/report_service.py:ReportGenerator.generate_text_report`, L26–112):** Genuinely functional. Outputs `Forensic_Report_<case>_<evidence>.txt` containing Case Details, Evidence Details (SHA-256), Analysis Coverage, Forensic Examination Matrix (when OCR object passed), `4B. Histogram Analysis Summary` (from SQLite), `4C–4F. Metadata, EXIF, GPS, Consistency Findings & Raw Appendix` (from SQLite), and Conclusion. *(Minor caveat: when `ocr_result` is provided, row `'Engine Disagreement'` is hardcoded `'UNCERTAIN | Review Required'` at line 73.)*
- **PDF Forensic Report (`ReportGenerator.generate_pdf_report`, L114–235):** Partial single-page `reportlab` canvas export. Outputs Case/Evidence header and truncated Metadata/GPS/Findings (`<= 8` items, stops at `y < 90`), completely **omitting OCR results, Histogram summary, Analysis Coverage, multi-page pagination (`showPage()`), tables, and images/charts**.
- **Standalone Metadata & Histogram Exports:** `export_metadata_to_json` / `export_metadata_to_txt` (`forensic_metadata_service.py`) and `export_histogram_csv` / `export_histogram_txt` (`histogram_service.py`) work cleanly. `OCRPage` TXT/MD export works, while **JSON export fails with `ImportError`** (`export_ocr_result_json` missing).
- **UI Report & Package Dialog Bugs:**
  - **`ReportsPage` (`ui/pages/reports.py`):**
    1. All 12 `Included Sections` checkboxes (`_section_cbs`) are **completely ignored** (`generate` and `export` ignore selections).
    2. `Export HTML Document` (`_on_export`) falls through to `generate_text_report()` and renames plain text as `.html`.
    3. `Print Document` (`_on_print`) displays a placeholder `QMessageBox` without printing.
    4. **Type mismatch crash risk:** `set_current_context` loads `db.get_ocr_runs_for_evidence()` (`List[Dict]`) into `self._ocr_result`, `_on_generate` passes `None`, while `_on_export` passes that `dict` to `generate_text_report()` which accesses `.overall_script` / `.overall_language` / `.overall_confidence` on an `OCRDocumentResult` dataclass.
  - **`ExportDialog` (`ui/dialogs/export_dialog.py`):** Pure UI shell with no getters or file logic; `EvidenceManagerPage._on_export_evidence` opens it and falsely claims `"Evidence package exported successfully."`

---

## 17. Complete UI/UX Audit (Methodology & Core Findings)

All UI claims below are verified through **both** source inspection (`app/theme.py`, `styles/antordrishti.qss`, `ui/**/*.py`) **and** live read-only offscreen captures (`QT_QPA_PLATFORM=offscreen`, `QT_QPA_FONTDIR=C:\Windows\Fonts`, isolated `ANTORDRISHTI_DB_PATH`) across the splash screen, empty/loaded `Dashboard`, and 10 major workspaces at `1100×700` (minimum window size / maximized offscreen default) and `1366×820`.

### High-Level UI/UX Findings
1. **Severe Responsive Crushing & Clipping at Default Laptop/Minimum Sizes (`1100×700` to `1366×820`):**
   - `MainWindow` sets `setMinimumSize(1100, 700)` and initial splitter `[224, 920, 420]` (`main_window.py:80, 228`), while `InspectorPanel` defaults to `minimumWidth(280)`–`420px` and `NavigationPanel` takes `200–280px`.
   - At `1100×700`, Left Nav + Right Inspector consume `~644px` (`~58%`), leaving only **`~446px` for the entire center workspace**. Every multi-pane page (`Dashboard`, `DocumentAnalysis`, `DocumentForensics`, `Histogram`, `OCR`, `ELA`, `EvidenceManager`, `ForgeryDetection`, `Reports`, `Settings`) visibly truncates titles/tabs/buttons (`rocesse`, `Origina`, `FOREN!`, `E FOREN`, `Generate...`, `Verdict` pill crushed to `"`), overlaps stacked controls vertically (`ForgeryDetection`), or narrows report previews to 2–3 characters per line (`ReportsPage`).
   - Even at **`1366×820`** (`[200, 876, 280]`), `DocumentAnalysisPage` still overflows its right `ForensicToolsPanel` tab bar (`His...`), clips the bottom viewer toolbar (`Page 1...`, `Fit W`), truncates `"VERIFIED"` → `"VERIF"` in Dashboard Recent Evidence, and clips `"Open Imaqe"` descenders in `MainToolbar` (`fixedHeight(42)`).
2. **Phantom Multi-Tab Chrome (`MainWindow._tab_widget`):**
   - A permanent `"Dashboard"` tab bar renders at the top of the central workspace **even when viewing `Document Analysis`, `OCR`, `Histogram`, or `Reports`**, because `_open_document_tab()` is incomplete and never creates tabs.
3. **Unescaped `&` Mnemonic Bugs:**
   - Visually verified across screenshots: `"PDF Document Intake"` renders as **`PDF _Document Intake`**, `"OCR & Text Extraction"` in `NavigationPanel` renders as **`OCR _Text Extraction`**, `"Histogram & Info"` in `DocumentAnalysisPage` renders as **`Histogram _Info`** (while `MetadataPage` properly escaped `&&`).
4. **Fragmented Visual Identity Across Screens:**
   - Core shell & modernized pages (`Dashboard`, `DocumentForensics`, `Histogram`) use **Clinical Institutional Teal & Graphite** (`#229D91`, `#17212D`, `#F3F6F8`).
   - Meanwhile, `AntordrishtiSplash` uses a **rainbow teal/blue/violet/cyan hue gradient**, `DocumentViewer` / `ELAPage` / `DocumentAnalysisPage` retain **legacy gold/amber borders & highlights** (`#C18A32`, `#FAF4E6`, `#F5EACB`), `MetadataPage` uses **muted bronze** (`#A77B35`, `#F8F3E9`, `#202B3C`), `IndicOCRSetupDialog` uses **Material Blue** (`#2563EB`), `NoiseAnalysisPage` uses **Tailwind Blue** (`#EFF6FF`/`#1E40AF`), and `PDF XMP` / `OCR` dark widgets inject **`#0F172A` dark slate blocks**.
5. **Deceptive UI Elements / Dead Affordances:**
   - `ApplicationHeader` has an `"● SYSTEM ONLINE"` dialog claiming `"ALL FORENSIC ENGINES ONLINE & OPERATIONAL"` statically (`app_header.py:131–169`).
   - `InspectorPanel` `"Typography Profiler"` shows hardcoded fake fonts (`Arial`, `Times New Roman`, `Courier New`) and `"Forensic Findings"` shows fake demo findings (`F-001 Copy-Move Detection 87%`, `F-002 Metadata Analysis 23%`) even before any analysis runs.
   - Toolbar/Menu `"Analysis"` opens `"Analysis engine not connected"`, despite multiple real engines existing.


---

## 18. Splash Screen Evaluation

*Inspected via [`antordrishti/ui/splash_screen.py`](file:///c:/Users/bhatt/Desktop/PROJECTS/image%20forgery/antordrishti/ui/splash_screen.py) and offscreen render (`audit_splash.png`).*

1. **Visual Layout & Assets:**
   * Fixed `620 × 400` frameless white card (`#FFFFFF`) with a `1px` `#E2E8F0` border.
   * Displays Bengali brand mark `"অন্তর্দৃষ্টি"` (`Nirmala UI`, `18pt`, `#0F766E`), a `60px` thin `#CBD5E1` horizontal divider rule, `"ANTORDRISHTI"` (`Segoe UI`, `32pt` Bold, `4px` letter spacing), subtitle `"DOCUMENT FORENSIC & AUTHENTICITY ANALYSIS SUITE"` (`9pt`, `#64748B`), version string `"v1.0.0"` (`9pt`, `#94A3B8`), a `3px` bottom progress bar, and `"Initializing forensic workspace..."`.
   * **Unused Logo Asset:** Displays **no** graphic emblem or icon despite `antordrishti_icon.jpg` existing in project assets (zero code references across the codebase).
2. **Colour & Contrast Mismatch:**
   * The title text and bottom `3px` progress bar cycle through rainbow `_HUE_STOPS = [175, 210, 260, 190]` (`#0D9488` teal -> `#1A73B5` blue -> `#7C3AED` violet -> `#06B6D4` cyan). This clashes with the institutional `#229D91` teal / `#17212D` graphite desktop shell introduced behind it.
3. **Timing & Lifecycle Issues:**
   * **Disconnected Progress Simulation:** Uses a fixed `_duration_ms = 2500` synthetic timer that completes independently of actual workspace startup. In runtime measurement, `MainWindow()` initialization blocks the GUI thread for **`23.10s` after** `app_init` (out of `31.12s` total cold startup), so the splash screen closes long before the main window appears.
   * **Duplicate Event Handler Bug:** [`ui/splash_screen.py`](file:///c:/Users/bhatt/Desktop/PROJECTS/image%20forgery/antordrishti/ui/splash_screen.py) defines `closeEvent` twice (around lines 92 and 136), shadowing the first handler.

---

## 19. Dashboard and Navigation Evaluation

*Inspected via [`ui/widgets/app_header.py`](file:///c:/Users/bhatt/Desktop/PROJECTS/image%20forgery/antordrishti/ui/widgets/app_header.py), [`ui/toolbar.py`](file:///c:/Users/bhatt/Desktop/PROJECTS/image%20forgery/antordrishti/ui/toolbar.py), [`ui/navigation/navigation_panel.py`](file:///c:/Users/bhatt/Desktop/PROJECTS/image%20forgery/antordrishti/ui/navigation/navigation_panel.py), [`ui/pages/dashboard.py`](file:///c:/Users/bhatt/Desktop/PROJECTS/image%20forgery/antordrishti/ui/pages/dashboard.py), [`ui/main_window.py`](file:///c:/Users/bhatt/Desktop/PROJECTS/image%20forgery/antordrishti/ui/main_window.py), and captured screenshots (`audit_dashboard_empty.png`, `audit_dashboard_loaded.png`, `audit_dash_1366x820.png`).*

1. **Application Header (`ApplicationHeader`):**
   * Two-tier layout: `#17212D` top graphite bar (`ANTORDRISHTI` brand title + `● SYSTEM ONLINE` trigger + `Inspector` toggle) paired with a `#F8FAFC` context ribbon (`CASE:` + status pill, `TITLE:`, `ACTIVE EVIDENCE:` + format badge).
   * **Static Health Dialog:** Clicking `● SYSTEM ONLINE` opens `SystemHealthDialog`, which statically reports engines as online rather than querying live availability per engine.
2. **Top Command Toolbar (`MainToolbar`):**
   * `fixedHeight(42)` causes subtle descender clipping on lowercase glyphs (e.g., `"g"` in `"Open Image"`).
   * At the minimum `1100 × 700` window width, the rightmost `Report` action clips/overflows past the right viewport edge.
   * The `Analysis` toolbar button reports as `"not connected"` rather than triggering the active analysis workflow.
3. **Left Navigation Panel (`NavigationPanel`):**
   * Width range `200–280px` inside `MainWindow._main_splitter`, grouped cleanly into `ADD EVIDENCE` (`Open Image`, `Open PDF`) and navigation sections `CASE`, `EXAMINATION`, `OUTPUT`, `SYSTEM`.
   * **Menu Omissions:** Dedicated implemented/partially-implemented examination pages (`Noise Analysis`, `Camera`, `Illumination`) are omitted from the sidebar navigation items.
   * **Shortcut Mnemonic Leak:** Displays raw underscore/ampersand mnemonic artifact `"OCR _Text Extraction"` (`&`).
   * **Orphan Asset:** Contains unused `ui/navigation/image.png` (`47 KB`).
4. **Central Tab Bar & `DashboardPage`:**
   * **Permanent Tab Artifact:** `MainWindow._tab_widget` permanently displays a single `"Dashboard"` tab across **all** examination views because `_open_document_tab()` ([`ui/main_window.py:L427-L462`](file:///c:/Users/bhatt/Desktop/PROJECTS/image%20forgery/antordrishti/ui/main_window.py#L427-L462)) never calls `addTab()`.
   * **Dashboard Overview & Quick Actions (`DashboardPage`):**
     * 2-tab `Evidence Intake` panel (`Image Intake`, `PDF _Document Intake` — also shows mnemonic `&` artifact; fixed `160px` height).
     * 3-card `Case Insights` row (`Active Document`, `Integrity Verification`, `Anomalies & Flags`): at `1100 × 700`, cards 2 and 3 overflow/clip horizontally without wrapping or a horizontal scroll bar.
     * Searchable/filterable `Recent Evidence` table: even at `1366 × 820`, the `STATUS` pill truncates `"VERIFIED"` -> `"VERIF"`.
     * **Miswired / Unconnected Signals:** `Open Case` is wired to `_on_new_case` ([`ui/main_window.py:L336`](file:///c:/Users/bhatt/Desktop/PROJECTS/image%20forgery/antordrishti/ui/main_window.py#L336)); `Scan Document` and `Capture from Camera` quick actions are unconnected.

---

## 20. Color Grading and Typography Analysis

1. **Canonical Design Tokens ([`app/theme.py`](file:///c:/Users/bhatt/Desktop/PROJECTS/image%20forgery/antordrishti/app/theme.py) & [`styles/antordrishti.qss`](file:///c:/Users/bhatt/Desktop/PROJECTS/image%20forgery/antordrishti/styles/antordrishti.qss)):**
   * **Surfaces:** Window canvas `#F3F6F8`, primary cards `#FFFFFF`, subtle insets/headers `#F8FAFC`, dark shell header `#17212D`.
   * **Borders & Dividers:** Outer cards `#DCE3E8`, inner row hairlines `#E8EEF3`, focus/input rules `#CBD5E1`.
   * **Text Hierarchy:** Primary `#17212D`, secondary `#4A5568`, muted labels `#71808E`.
   * **Primary Accent:** Teal `#229D91` (hover `#1B7E74`, soft fill `#E8F5F4`, soft border `#B8E2DE`). Notably, `theme.py:202` aliases `Brand.GOLD = Brand.TEAL` (`#229D91`), reflecting a partial migration away from legacy bronze styling.
   * **Semantic Pills:** Success (`#065F46` on `#ECFDF5`, `#A7F3D0` border), Warning (`#92400E` on `#FFFBEB`, `#FDE68A` border), Danger (`#991B1B` on `#FEF2F2`, `#FECACA` border).
2. **Off-Palette Fragmentation Across Modules:**
   * **Legacy Bronze / Gold:** Metadata, Viewer, Document Analysis, and ELA widgets still embed inline `#A77B35`, `#896126`, `#C18A32`, `#C68A32`, `#B08D3A`, `#D4AF37`, `#FAF4E6`, `#F8F3E9`, `#F5EACB`, and `#785F23`.
   * **Material / Royal Blue:** IndicOCR setup dialogs and OCR action buttons use `#2563EB`; Noise Analysis cards use `#EFF6FF`, `#BFDBFE`, `#1E40AF`.
   * **Splash Rainbow Stops:** `#0D9488`, `#1A73B5`, `#7C3AED`, `#06B6D4`.
   * **Miscellaneous Hardcoded Swatches:** Dark slate cards (`#0F172A`, `#1E293B`), Illumination beige (`#E2D9C8`), and `ActionButton` (`#168F86` vs `#229D91`).
3. **Typography & Font Rendering:**
   * Base stack: `"Segoe UI", "Nirmala UI", "Mangal", Arial, sans-serif`, `13px` global body via QSS `*` selector.
   * Monospace stack: `Consolas`, `Cascadia Code` for SHA-256/MD5 hashes, GPS coordinates, and raw metadata JSON.
   * **Consistency & Readability Issues:** Inline stylesheets frequently shrink metadata/inspector sub-labels to `8px–9.5px`, hurting readability on dense views. On Windows startup, Qt logs repeated OpenType support warnings for `"Segoe UI"`, `"Arial"`, `"MS Shell Dlg 2"`, `"MS UI Gothic"`, and `"SimSun"` (script 12).

---

## 21. Screen-by-Screen Visual Evaluation

*Evaluated across captured offscreen screenshots at minimum window size (`1100 × 700`: `audit_dashboard_empty.png`, `audit_dashboard_loaded.png`, `audit_doc_analysis.png`, `audit_doc_forensics.png`, `audit_ocr.png`, `audit_histogram.png`, `audit_ela.png`, `audit_evidence_mgr.png`, `audit_forgery.png`, `audit_reports.png`, `audit_settings.png`), standard laptop viewport (`1366 × 820`: `audit_dash_1366x820.png`, `audit_doc_1366x820.png`), and standalone `MetadataPage` captures (`verify_metadata_*_final_1366x820.png`).*

| Screen / Component | `1100 × 700` Behavior | `1366 × 820` / General Visual Findings |
|---|---|---|
| **Global Shell & Inspector** | Navigation (`200–280px`) + Right Inspector (`~300px+`) squeeze center workspace down to `~446px` wide, severing/clipping almost every page. | Crisp two-tier header; Right Inspector hash copy buttons and section headers align well once given room, though micro-labels (`8–9.5px`) are faint. |
| **Dashboard (`Overview` / `Quick Actions`)** | `Case Insights` cards 2 & 3 clip past the right edge; toolbar `Report` overflows right margin. | Balanced layout overall, except `Recent Evidence` `STATUS` pill clips `"VERIFIED"` to `"VERIF"` and `"PDF _Document Intake"` displays `&` mnemonic artifact. |
| **Document Analysis (`DocumentAnalysisPage`)** | Viewer bottom controls and right analysis tabs severely clipped horizontally. | Even at `1366 × 820`, `Histogram _Info` tab text shows mnemonic leak and viewer bottom zoom/page toolbar remains cramped/clipped. |
| **Document Forensics (`DocumentForensicsPage` + 7 Exam Tabs)** | Center PDF/exam tabs compress awkwardly inside `~446px` width. | Clean clinical styling on `Typography`..`Printed Text` tabs (`DocumentExaminationWidget`), though header verdict pill vs sub-banner verdict pill adds minor vertical density. |
| **OCR Text Extraction (`OCRPage`)** | Split pane crops both image bounding-box viewer and right text panel. | Functional split layout; mixed Material Blue `#2563EB` accent on action buttons diverges from `#229D91` shell palette. |
| **Histogram Analysis (`HistogramPage`)** | Matplotlib canvas and statistics panels compress tightly. | Clean multi-mode tab presentation (Grayscale, RGB Combined, R/G/B Channels, Normalized, CDF, ROI), readable legends and margins. |
| **Error Level Analysis (`ELAPage`)** | Side-by-side comparison and quality sliders clip horizontally. | Retains legacy gold/bronze accent remnants inconsistent with `#229D91`. |
| **Metadata Examination (`MetadataPage`)** | Center metadata tabs and thumbnail strip squeeze into narrow center column. | Standalone `1366 × 820` captures (`verify_metadata_*_final_1366x820.png`) confirm strong adaptive PDF/image preview, crisp category tabs (`EXIF`, `XMP`, `IPTC`, `PDF`, `GPS`, `Findings`), and clear semantic pills. |
| **Image Forensics / Watermark / Forgery / Batch / Settings** | Controls clip horizontally because inner tab/card containers lack top-level `QScrollArea` wrappers. | `Settings`, `ForgeryDetection`, `Watermark`, `BatchProcessing`, and `ImageForensics` rely on oversized outer containers without horizontal/vertical scroll resilience when Inspector is open. |
| **Evidence Manager (`EvidenceManagerPage`)** | Wide evidence table truncates columns sharply. | Functional list/filter layout; minor style inconsistency with legacy badges. |
| **Reports (`ReportsPage`)** | Right configuration sidebar (`setFixedWidth(260)`) crushes the report preview pane down below readable width. | Preview area and export options read cleanly at wider desktop resolutions. |

---

## 22. Code Quality and Architecture Evaluation

1. **Monolithic God Object (`MainWindow`):**
   * [`ui/main_window.py`](file:///c:/Users/bhatt/Desktop/PROJECTS/image%20forgery/antordrishti/ui/main_window.py) spans `1250+` lines, mixing window layout, document hashing, DB persistence, toolbar/menu routing, page synchronization, and inspector toggling.
   * **Broken / Stale Methods & Duplicates:**
     * Defines `_toggle_inspector` twice, shadowing the earlier definition.
     * Calls nonexistent `doc_viewer.is_modified()` (`L639`) and private/nonexistent `doc_viewer._view.*` (`L1065-L1083`).
     * `_open_document_tab()` never invokes `addTab()`, leaving a lone `"Dashboard"` tab across all screens.
     * `_on_new_case` is accidentally bound to the `Open Case` signal (`L336`).
     * `_on_verify_hash` validates against in-memory/stored state rather than re-hashing the raw evidence bytes on disk.
2. **Caller-Callee Contract Drift & Swallowed Errors:**
   * **`OCRPage` ([`ui/pages/ocr.py`](file:///c:/Users/bhatt/Desktop/PROJECTS/image%20forgery/antordrishti/ui/pages/ocr.py)):** Imports missing `export_ocr_result_json` (`L1971`); checks `conf < 0.6` on a `0–100` confidence scale (`L1773`); contains attribute mismatches (`L1567`, `L1598`, `L1733`, `L1737`); saves OCR results twice (`OCRWorker` + UI slot).
   * **`ocr_service.py`:** Passes `"Hindi"` instead of Tesseract language code `"hin"` (`L428-L431`); hardcodes A4 page geometry `595 × 842` during searchable PDF generation (`L666-L667`).
   * **`ReportsPage`:** Passes a `dict` to `generate_text_report()` which expects an `OCRDocumentResult` object; ignores UI section checkboxes; HTML export writes TXT content; Print action is an empty stub. `ExportDialog` is also a UI-only stub.
   * **`DatabaseService.get_ocr_regions_for_run`:** Queries a nonexistent `ocr_run_id` column and silently catches the SQL error, returning `[]`.
   * **`DocumentExaminationEngine` vs `PdfForensicsWorkspace`:** `core/forensics/doc_exam_engine.py` and its 7 `core/forensics/examination/` analyzers are cleanly modularized, whereas `PdfForensicsWorkspace` runs `examine_evidence_metadata` synchronously during document load.
3. **Dead Code, Unused Assets & Static Analysis Debt:**
   * Unreferenced modules/models/assets: `stability_service.py`, `AnalysisModel`, `FindingModel`, `antordrishti_icon.jpg`, `ui/navigation/image.png`, and scratch `test_paddle.py`.
   * Stale `pyrefly.out` records **94** static type errors across UI and service modules.

---

## 23. Performance and Stability Evaluation

1. **Startup Bottleneck (`31.12s` Measured Cold Start):**
   * Measured startup breakdown (isolated temp `ANTORDRISHTI_DB_PATH`):
     * `torch_import`: **`5.71s`** (`main.py` eagerly preloads PyTorch to work around Windows OpenCV/Qt `c10.dll` load-order conflicts)
     * `ui_imports`: **`2.26s`**
     * `app_init`: **`0.05s`**
     * `mainwindow_init`: **`23.10s`** (eagerly instantiates all 15 stacked pages on startup and synchronously initializes `OCRManager` and `ModelManager` **twice** on the GUI thread)
     * **Total:** **`31.12s`** before user interaction, completely blocking the UI thread after the 2.5s splash finishes.
2. **Redundant File I/O & Synchronous Blocking on Document Open (6–8x Hashing):**
   * Opening a single PDF/image triggers **6 to 8 full-file SHA-256 / cryptographic hash reads** synchronously:
     1. `MainWindow._load_document` -> `load_document` (3 hashes)
     2. `DocumentViewer.load_file` -> calls `load_document` a second time (3 hashes)
     3. `PdfForensicsWorkspace._run_examination` -> synchronous `examine_evidence_metadata` (2 hashes)
     4. `OCRPage.load_document` -> `calculate_hashes`
3. **Thread Safety & Hardware I/O Risks:**
   * **SQLite Cross-Thread Access:** A single `sqlite3.Connection` (`_conn`) is shared across the main Qt GUI thread and background `QThread` workers (`OCRWorker`, etc.) with **no `threading.Lock`**, risking `sqlite3.ProgrammingError`, database lock contention, or corruption under concurrent runs.
   * **Scanner Service ([`scanner_service.py`](file:///c:/Users/bhatt/Desktop/PROJECTS/image%20forgery/antordrishti/services/scanner_service.py)):** Missing COM `CoInitialize` initialization in worker contexts; synchronous 254-IP subnet probing can hang discovery; WIA capture writes raw BMP bytes into `.tiff` / `.png` file extensions.
   * **Windows `c10.dll` Dynamic Link Failure:** When `torch` is imported lazily after OpenCV/PyQt5 without `antordrishti/main.py`'s upfront preload (as observed in `test_indic_ocr_suite.test_dual_engine_routing` and `test_master_repair_suite.test_ocr_manager_sequential_fallback_provenance`), Windows raises `[WinError 1114] ... c10.dll`.
4. **Container / Packaging Drift:**
   * `Dockerfile` targets outdated Python `3.9` and omits required runtime/ML/PDF/OCR dependencies.

---

## 24. Security and Forensic Integrity Evaluation

1. **Evidence Immutability vs. Integrity Verification Gap:**
   * Original evidence files on disk are opened read-only and never overwritten by analysis modules (correct forensic preservation).
   * However, `MainWindow._on_verify_hash` does **not** re-read and re-hash the evidence file on disk before presenting `"INTEGRITY VERIFIED"` — meaning on-disk tampering after initial ingest is not caught by pressing Verify Integrity.
   * Duplicate pre/post hashing creates false overhead without true chain-of-custody verification against stored `DatabaseService` digests at verification time.
2. **Database Integrity & Audit Trail Gaps:**
   * `~/.antordrishti/antordrishti.db` (`3.38 MB` + `4.57 MB` WAL) stores case, evidence, hash, metadata, OCR, and analysis history across 13 tables in plaintext SQLite without encryption-at-rest, tamper-evident hash chaining of log rows, or thread locking.
   * Document Examination findings (`doc_exam_engine.py`) have **no SQLite persistence table**, so examination results vanish when switching evidence or restarting the app unless exported.
   * `DatabaseService.get_ocr_regions_for_run` silently swallows its missing `ocr_run_id` SQL error and returns `[]`, breaking audit reproducibility of stored OCR bounding boxes.
3. **Scientific Provenance & Overclaiming Risks:**
   * **Zero Trained ML/CNN Forgery Models:** Despite forensic branding and UI terminology around tampering localization, forgery/watermark modules contain zero trained ML/CNN forgery detectors.
   * **IndicOCR Synthetic Metrics:** Loaded `Qwen3.5-0.8B` (float32) model in `~/.antordrishti/models/indic_ocr` bypasses `PP-DocLayoutV3` layout segmentation and emits a synthetic `95.0` confidence score with empty `word_regions`.
   * **WIA Image Format Mismatch:** Writing BMP bytes under `.tiff` / `.png` filenames compromises downstream format headers and metadata provenance for scanned evidence.

---

## 25. Testing and Verification Results

All existing `unittest` suites were executed non-destructively in this audit against an isolated temporary `ANTORDRISHTI_DB_PATH` (`62.707s` total runtime; no repository files or user database were modified).

| Test Suite | Executed | Passed | Failed | Notable Observed Behavior |
|---|---|---|---|---|
| `test_doc_exam_suite.py` | 4 | 4 | 0 | All 7 document examination analyzers validated |
| `test_forensic_suite.py` | 10 | 10 | 0 | Core forensic helpers & DB operations pass |
| `test_histogram_phase10_suite.py` | 8 | 8 | 0 | Normalized, CDF, ROI, & RGB channel math verified |
| `test_histogram_suite.py` | 6 | 6 | 0 | Baseline histogram calculation & caching verified |
| `test_indian_ocr_suite.py` | 9 | 8 | **1** | **FAIL:** `test_01_model_manager_and_engines_status` expected `'NOT_INSTALLED'`, observed `'INSTALLED'` (host `~/.antordrishti/models/indic_ocr` already cached) |
| `test_indic_ocr_suite.py` | 11 | 11 | 0 | `test_dual_engine_routing` cleanly logged `[WinError 1114] c10.dll` fallback when `torch` loaded after Qt/OpenCV |
| `test_master_repair_suite.py` | 5 | 5 | 0 | `test_ocr_manager_sequential_fallback_provenance` cleanly logged `[WinError 1114] c10.dll` fallback |
| `test_metadata_forensics_suite.py` | 4 | 4 | 0 | EXIF/XMP/IPTC/GPS extraction & consistency checks pass |
| **Total (`unittest` suites)** | **59** | **58** | **1** | **`test_paddle.py` excluded** (standalone ad-hoc scratch script, not a unit test suite) |


---

## 26. Implemented Features

The following subsystems are functionally implemented, integrated into the PyQt5 UI, and verified (via code inspection and/or automated test runs):

1. **Case & Evidence Intake / SQLite Storage (`DatabaseService`, `ApplicationState`):**
   * Creating and restoring forensic cases (`CASE-YYYY-NNN`), registering image/PDF evidence records, and persisting core evidence metadata and hashes across 13 SQLite tables in `~/.antordrishti/antordrishti.db`.
2. **Cryptographic File Hashing (`hash_service.py`):**
   * Genuine SHA-256 and MD5 calculation from raw evidence bytes on disk.
3. **Histogram Analysis Engine & UI (`histogram_service.py`, `HistogramPage`):**
   * Scientifically accurate 8-bit / multi-mode Grayscale, Combined RGB, Individual R/G/B Channels, Normalized, Cumulative Distribution Function (CDF), and ROI histogram calculations paired with pixel intensity statistics (`test_histogram_suite`: 6/6 pass; `test_histogram_phase10_suite`: 8/8 pass).
4. **EXIF / XMP / IPTC / GPS Metadata Forensics (`forensic_metadata_service.py`, `services/metadata/*`, `MetadataPage`):**
   * Real extraction via ExifTool/Pillow/PyMuPDF, GPS coordinate DMS/decimal conversion, consistency discrepancy checks, adaptive PDF vs. extracted-image preview workspace, JSON/TXT export, and sanitization workflows (`test_metadata_forensics_suite`: 4/4 pass).
5. **Document Examination Suite — 7 Sub-Modules (`doc_exam_engine.py`, `core/forensics/examination/*`, `DocumentExaminationWidget`):**
   * Dual-track (Vector PyMuPDF Track A + 300-DPI Raster CV Track B) inspection across `Typography`, `Writer Analysis`, `Signature`, `Handwriting`, `Text Layout`, `Stamp / Seal`, and `Printed Text` with statistical deviation scoring (`test_doc_exam_suite`: 4/4 pass).
6. **PDF Viewing & Error Level Analysis (`DocumentViewer`, `ELAPage`, `ela_service.py`):**
   * PyMuPDF PDF rendering and page navigation; JPEG re-compression Error Level Analysis heatmaps.
7. **Tesseract OCR Pipeline (`ocr_service.py`):**
   * Local Tesseract (`5.5.3.20260724`, 124 language packs detected at startup) executes real text extraction when invoked with valid language codes.

---

## 27. Partially Implemented Features

1. **IndicOCR / Multi-Engine OCR Routing (`OCRManager`, `indic_ocr_engine.py`, `OCRPage`):**
   * **What works:** Loads offline `Qwen3.5-0.8B` (float32) weights from `~/.antordrishti/models/indic_ocr` and executes async worker inference; falls back cleanly to Tesseract if `torch` fails (`[WinError 1114] c10.dll`).
   * **What is incomplete:** Bypasses `PP-DocLayoutV3` layout analysis, emits a hardcoded synthetic `95.0` confidence value, returns empty `word_regions`, saves OCR runs twice, checks `conf < 0.6` on a `0–100` scale (`ocr.py:L1773`), and triggers attribute/export bugs (`ocr.py:L1567, L1598, L1733, L1737, L1971`). PaddleOCR v3.7.0 is detected as installed but non-functional on Windows CPU PIR without pre-cached offline Indian weights.
2. **Searchable PDF Export & Hindi Tesseract Mapping (`ocr_service.py`):**
   * **What is incomplete:** Hardcodes A4 `595 × 842` dimensions (`L666-L667`) instead of matching input page dimensions; passes `"Hindi"` instead of `"hin"` (`L428-L431`).
3. **Physical Scanner & WIA Acquisition (`scanner_service.py`):**
   * **What works:** Discovery/acquisition scaffolding exists.
   * **What is incomplete:** Missing `CoInitialize` in COM calls, synchronous 254-IP network scan blocks execution, and WIA writes raw BMP bytes under `.tiff` / `.png` file extensions.
4. **Forensic Reports (`ReportsPage`):**
   * **What works:** Generates basic text summaries and previews.
   * **What is incomplete:** Section checkboxes are ignored; HTML export writes plain TXT content; Print triggers a stub; passing a `dict` instead of `OCRDocumentResult` to `generate_text_report()` breaks OCR report inclusion.
5. **Splash & System Health UI (`SplashScreen`, `SystemHealthDialog`):**
   * **What works:** Renders branded frameless splash and health overview dialog.
   * **What is incomplete:** Splash uses a fake 2.5s timer uncorrelated with the `23.10s` `MainWindow()` freeze; `SystemHealthDialog` shows static "Online" labels instead of live per-engine status.
6. **Inspector Integrity Verification (`MainWindow._on_verify_hash`):**
   * **What is incomplete:** Does not re-read and re-hash the evidence file on disk at verification time.

---

## 28. UI-Only Features

1. **`ExportDialog`:** Dialog shell renders export options without complete backend export execution.
2. **Reports Print Action (`ReportsPage`):** Button/action present in UI with stub implementation.
3. **Toolbar `Analysis` Action & Dashboard `Scan Document` / `Capture from Camera` Quick Actions:** Buttons render in the command surfaces but log `"not connected"` or lack live slot connections.
4. **DL / AI Forgery Localization Branding:** No trained CNN/deep-learning forgery weights or inference models exist anywhere in the codebase (`Watermark Detection`, `Forgery Detection`, and DL terminology operate purely via classical CV/heuristics or incomplete UI controls).

---

## 29. Broken or Disconnected Features

1. **OCR Region Database Retrieval (`DatabaseService.get_ocr_regions_for_run`):** Queries nonexistent column `ocr_run_id`, silently catches SQL failure, and returns `[]`.
2. **OCR JSON Export in UI (`ui/pages/ocr.py:L1971`):** Imports nonexistent `export_ocr_result_json`.
3. **Document Viewer Integration in `MainWindow`:** Calls nonexistent `doc_viewer.is_modified()` (`L639`) and `doc_viewer._view.*` (`L1065-L1083`).
4. **Multi-Tab Document Opening (`MainWindow._open_document_tab`, `L427-L462`):** Never invokes `addTab()`, leaving a permanent static `"Dashboard"` tab visible across every screen.
5. **Dashboard `Open Case` Quick Action (`main_window.py:L336`):** Signal miswired to `_on_new_case` instead of opening an existing case.
6. **Orphaned / Unwired Pages & Modules:**
   * `Noise Analysis`, `Camera`, and `Illumination` pages exist in code but are omitted from `NavigationPanel`.
   * `stability_service.py`, `AnalysisModel`, `FindingModel`, `antordrishti_icon.jpg`, and `ui/navigation/image.png` are completely unused.
7. **Failing Unit Test (`test_indian_ocr_suite.test_01_model_manager_and_engines_status`):** Fails when offline `indic_ocr` weights are present on disk because the assertion hardcodes `'NOT_INSTALLED'`.

---

## 30. Missing Features

1. **SQLite Persistence for Document Examination Findings:** `DocumentExaminationEngine` (`doc_exam_engine.py`) has no DB schema table, so all 7 module findings are lost on close/reload unless exported manually.
2. **Thread-Safe Database Synchronization:** Missing `threading.Lock` or per-worker DB connections across `QThread` workers sharing `DatabaseService._conn`.
3. **Live On-Disk Re-Hashing Integrity Check:** Real byte-level disk re-hash comparison against ingested DB SHA-256/MD5 records.
4. **Unified Design System Enforcement & Responsive Viewport Scaling:** Missing top-level `QScrollArea` wrappers on several analysis/settings pages and incomplete removal of legacy gold/bronze/Material-Blue inline overrides.
5. **Real Startup Progress Binding & Lazy Page Initialization:** No phased splash initialization or on-demand `QStackedWidget` page creation.

### Phase 8 Feature Implementation Matrix

| Module / Capability | Status | Key File(s) & Notes |
|---|---|---|
| Case & Evidence Management (SQLite) | **COMPLETED** | `services/db_service.py`, `services/app_state.py` (13 tables; lacks thread lock) |
| Cryptographic Hashing (SHA-256 / MD5) | **COMPLETED** | `services/hash_service.py` (core hashing works; `MainWindow` triggers 6–8x redundant passes) |
| Histogram Analysis & Statistics | **COMPLETED** | `services/histogram_service.py`, `ui/pages/histogram_page.py` (14/14 unit tests pass) |
| Metadata & GPS Forensics | **COMPLETED** | `services/forensic_metadata_service.py`, `ui/pages/metadata.py` (4/4 tests pass) |
| Document Examination (7 Analyzers) | **COMPLETED** | `core/forensics/doc_exam_engine.py`, `core/forensics/examination/*` (4/4 tests pass; no DB persistence yet) |
| Error Level Analysis (ELA) | **COMPLETED** | `services/ela_service.py`, `ui/pages/ela.py` (legacy bronze accents remain) |
| Tesseract OCR Engine | **COMPLETED** | `services/ocr_service.py` (`"Hindi"` -> `"hin"` & A4 hardcoding bugs) |
| IndicOCR (`Qwen3.5-0.8B`) Pipeline | **PARTIALLY IMPLEMENTED** | `engines/indic_ocr_engine.py`, `ui/pages/ocr.py` (synthetic `95.0` conf, empty `word_regions`, `c10.dll` order sensitivity) |
| PaddleOCR Engine | **BROKEN** | Detected `v3.7.0`, blocked on Windows CPU PIR executor & missing offline Indian weights |
| Searchable PDF OCR Export | **PARTIALLY IMPLEMENTED** | `services/ocr_service.py:L666-L667` (hardcoded `595 × 842` A4 size) |
| Physical Scanner / WIA Acquisition | **BROKEN** | `services/scanner_service.py` (`CoInitialize`, blocking 254-IP scan, BMP written as `.tiff`/`.png`) |
| Report Generation (`ReportsPage`) | **PARTIALLY IMPLEMENTED** | `ui/pages/reports.py` (`dict` vs `OCRDocumentResult` mismatch, ignored checkboxes, HTML writes TXT) |
| Print & `ExportDialog` | **UI ONLY** | Stub handlers / UI shell only |
| OCR Stored Region Queries | **BROKEN** | `get_ocr_regions_for_run` queries missing `ocr_run_id` column |
| Forgery / Watermark ML Localization | **NOT IMPLEMENTED** | Zero trained CNN/ML forgery models exist; heuristic/CV placeholders only |
| Noise / Camera / Illumination Pages | **IMPLEMENTED BUT DISCONNECTED** | Present in codebase, omitted from `NavigationPanel` |
| `stability_service.py`, `AnalysisModel`, `FindingModel` | **IMPLEMENTED BUT DISCONNECTED** | Dead/unused code paths |

---

## 31. Technical Problems and Limitations

1. **Shell & Layout Defects:** `MainWindow` is a `1250+` line god object with duplicate `_toggle_inspector`, nonexistent `doc_viewer.is_modified()` / `_view.*` calls, permanent `"Dashboard"` tab artifact, `1100 × 700` minimum width crushing center workspaces to `~446px`, missing `QScrollArea` wrappers, raw `&` mnemonic leaks (`"OCR _Text Extraction"`, `"PDF _Document Intake"`, `"Histogram _Info"`), and un-unified gold/blue/teal palette overrides.
2. **Performance Bottlenecks:** `31.12s` cold startup (`23.10s` inside `MainWindow()` building all 15 pages + double `OCRManager`/`ModelManager` init, `5.71s` eager `torch` import), plus **6–8x redundant full-file SHA-256 reads** on document open and synchronous `PdfForensicsWorkspace` metadata examination.
3. **Thread-Safety & Windows Runtime Stability:** Unsynchronized shared SQLite `_conn` across `QThread` workers; Windows `[WinError 1114] c10.dll` when `torch` is imported after OpenCV/PyQt5 without `main.py` preload; missing `CoInitialize` in WIA scanner.
4. **Data & Scientific Fidelity Bugs:** `OCRPage` missing `export_ocr_result_json`, `0.6` vs `0–100` confidence bug, double OCR DB save, synthetic `95.0` IndicOCR confidence, swallowed `get_ocr_regions_for_run` SQL errors, `MainWindow._on_verify_hash` not re-hashing disk files, `test_indian_ocr_suite.test_01` environment assumption failure, and **94** static errors in `pyrefly.out`.
5. **Packaging Drift:** `Dockerfile` pins Python `3.9` and omits required runtime dependencies.

---

## 32. Recommended Improvements

1. **Stabilize Broken Contracts Immediately:** Fix `OCRPage` missing `export_ocr_result_json` import, confidence scale (`< 60.0`), attribute mismatches, and double DB save; fix `ocr_service.py` `"Hindi"` -> `"hin"` mapping and dynamic page geometry; fix `MainWindow` duplicate `_toggle_inspector`, dead `doc_viewer.*` calls, and miswired `Open Case` signal; fix `DatabaseService.get_ocr_regions_for_run` schema alignment.
2. **Eliminate Startup & I/O Waste:** Cache file hashes and parsed document metadata per loaded evidence path in `ApplicationState` so opening a document hashes the file **once** in a background worker; lazily construct heavy `QStackedWidget` pages on first navigation rather than creating all 15 in `MainWindow.__init__`; initialize `OCRManager` / `ModelManager` once.
3. **Guarantee Thread-Safe Persistence & True Integrity Checks:** Protect `DatabaseService` with a `threading.Lock` (or per-worker thread connections with WAL mode) and update `_on_verify_hash` to re-hash the active file on disk and compare against the stored intake digest.
4. **Consolidate Design System & Responsive Geometry:** Remove remaining gold/bronze/Material-Blue inline overrides in favor of `app/theme.py` + `styles/antordrishti.qss`, wrap clipped examination/settings pages in `QScrollArea`, strip stray `&` mnemonic characters, make `Dashboard` contextual tabs real or drop the single unused tab bar, and add a persistence table for `DocumentExaminationEngine`.

---

## 33. Priority-Based Development Roadmap

### P0 — Critical Runtime, Data & Contract Fixes
1. **Fix `DatabaseService` Thread-Safety & Broken SQL Query**
   * **What:** Add a reentrant lock (or thread-local connections under SQLite WAL) around `_conn` and fix `get_ocr_regions_for_run` column mismatch.
   * **Why:** Concurrent `OCRWorker` / forensic workers currently share one unsynchronized `sqlite3.Connection`, risking crashes and empty OCR region queries.
   * **Current Limitation:** Single `_conn` across threads; swallowed `ocr_run_id` SQL error returns `[]`.
   * **Expected Outcome:** Zero SQLite cross-thread errors and accurate stored OCR bounding-box retrieval.
   * **Impacted Files:** `antordrishti/services/db_service.py`
   * **Dependencies:** None | **Complexity:** Low–Medium | **Risks:** Potential subtle schema migration edge cases on existing `antordrishti.db` (preserve backward compatibility).
2. **Repair Broken Caller Contracts in `OCRPage`, `ocr_service.py`, `ReportsPage`, & `MainWindow`**
   * **What:** Fix `export_ocr_result_json`, `conf < 0.6` threshold, `"Hindi"` -> `"hin"`, A4 `595 × 842` hardcode, double OCR save, `ReportsPage` `OCRDocumentResult` vs `dict`, `MainWindow` duplicate `_toggle_inspector`, dead `doc_viewer.is_modified()`/`_view.*`, and `Open Case` signal wiring (`L336`).
   * **Why:** Prevents `AttributeError`/`ImportError` runtime tracebacks during OCR export, report generation, and viewer actions.
   * **Current Limitation:** Crashes or silently wrong outputs when triggered from UI.
   * **Expected Outcome:** Clean end-to-end execution across OCR, Report export, and Case opening.
   * **Impacted Files:** `antordrishti/ui/pages/ocr.py`, `antordrishti/services/ocr_service.py`, `antordrishti/ui/pages/reports.py`, `antordrishti/ui/main_window.py`
   * **Dependencies:** None | **Complexity:** Medium | **Risks:** Regression in OCR UI state flags; re-verify all 8 unittest suites after patching.
3. **Implement Real On-Disk Hash Re-Verification & Fix WIA Format Integrity**
   * **What:** Make `_on_verify_hash` re-compute disk SHA-256/MD5 against the stored DB intake record; fix WIA extension/encoding (`scanner_service.py`) and add COM `CoInitialize`.
   * **Why:** Essential for digital forensic chain of custody and valid scanner evidence ingestion.
   * **Current Limitation:** Verify Integrity does not check current disk bytes; WIA saves BMP bytes inside `.tiff`/`.png`.
   * **Expected Outcome:** Authentic tamper detection on evidence files and valid scanned image headers.
   * **Impacted Files:** `antordrishti/ui/main_window.py`, `antordrishti/services/hash_service.py`, `antordrishti/services/scanner_service.py`
   * **Dependencies:** P0.1 | **Complexity:** Low–Medium | **Risks:** Large-file re-hashing should execute off the GUI thread to avoid UI freezes.

### P1 — Performance, Concurrency & Forensic Completeness
1. **Single-Pass Evidence Ingest & Hash Cache**
   * **What:** Consolidate `MainWindow._load_document`, `DocumentViewer.load_file`, `PdfForensicsWorkspace`, and `OCRPage` so file hashing runs once asynchronously per evidence selection and shares cached digests via `ApplicationState`.
   * **Why:** Eliminates **6–8x** redundant full-file disk reads on document open.
   * **Current Limitation:** Synchronous multi-second I/O stall when opening large PDFs/images.
   * **Expected Outcome:** Fast, responsive document switching without duplicate disk I/O.
   * **Impacted Files:** `antordrishti/ui/main_window.py`, `antordrishti/services/app_state.py`, `antordrishti/ui/viewer/*`, `antordrishti/ui/pages/document_forensics.py`, `antordrishti/ui/pages/ocr.py`
   * **Dependencies:** P0.3 | **Complexity:** Medium | **Risks:** Cache invalidation must key on path + mtime/inode or force refresh on explicit verification.
2. **Lazy Page Instantiation & Single-Init `OCRManager`/`ModelManager`**
   * **What:** Defer creation of non-dashboard pages in `MainWindow` until first navigation and initialize `OCRManager` / `ModelManager` once in the background; synchronize splash completion with real readiness.
   * **Why:** Cuts **`31.12s`** startup (`23.10s` in `MainWindow()`) down dramatically and removes the fake 2.5s splash disconnect.
   * **Current Limitation:** Eager construction of all 15 pages blocks GUI startup twice on `OCRManager` + `ModelManager`.
   * **Expected Outcome:** Near-instant splash-to-dashboard launch; smooth lazy module loading.
   * **Impacted Files:** `antordrishti/ui/main_window.py`, `antordrishti/ui/splash_screen.py`, `antordrishti/engines/*`, `antordrishti/services/model_manager.py`
   * **Dependencies:** None | **Complexity:** Medium–High | **Risks:** Keep `main.py` Windows `torch` preload ordering intact to avoid `[WinError 1114] c10.dll`.
3. **Persist `DocumentExaminationEngine` Findings & Fix `test_indian_ocr_suite`**
   * **What:** Add an isolated backward-compatible SQLite table for `doc_exam_engine.py` findings and make `test_indian_ocr_suite.test_01` mock/isolate `ModelManager` paths rather than assuming host cache absence.
   * **Why:** Preserves 7-module document examination results across sessions and achieves 59/59 clean test pass regardless of local cached weights.
   * **Current Limitation:** Findings vanish on navigation/restart; test suite fails when IndicOCR is already installed.
   * **Expected Outcome:** Reproducible examination history and 100% deterministic unit test runs.
   * **Impacted Files:** `antordrishti/services/db_service.py`, `antordrishti/core/forensics/doc_exam_engine.py`, `antordrishti/test_indian_ocr_suite.py`
   * **Dependencies:** P0.1 | **Complexity:** Medium | **Risks:** Schema migration must preserve all existing records in `antordrishti.db`.

### P2 — UI/UX Consolidation & Layout Responsiveness
1. **Responsive Viewport & Scroll Resilience (`1100 × 700` to `1920 × 1080`)**
   * **What:** Wrap clipped analysis/settings panels (`ForgeryDetection`, `Watermark`, `BatchProcessing`, `Settings`, `ImageForensics`) in `QScrollArea`, replace fixed `Dashboard` tab artifact or convert to true multi-document tabs, adjust `ReportsPage` fixed `260px` config pane, and allow `Case Insights` cards & `MainToolbar` actions to wrap/overflow cleanly at `1100px`.
   * **Why:** Eliminates horizontal clipping across 11+ pages at minimum supported desktop dimensions.
   * **Current Limitation:** At `1100 × 700`, center pane shrinks to `~446px`, cutting off controls, `Report` toolbar button, and `VERIFIED` status pills.
   * **Expected Outcome:** Zero clipped controls across all screen sizes.
   * **Impacted Files:** `antordrishti/ui/main_window.py`, `antordrishti/ui/toolbar.py`, `antordrishti/ui/pages/*.py`
   * **Dependencies:** P0.2 | **Complexity:** Medium | **Risks:** Nested scroll areas inside splitters need careful `widgetResizable(True)` configuration.
2. **Design System Unification, Mnemonic Cleanup & Orphan Page Integration**
   * **What:** Purge legacy bronze/gold (`#A77B35`, `#B08D3A`, `#FAF4E6`), Material Blue (`#2563EB`), and rainbow splash stops in favor of `#229D91` / `#17212D`; fix `&` mnemonic strings (`"OCR _Text Extraction"`, `"PDF _Document Intake"`, `"Histogram _Info"`); wire or explicitly archive `Noise Analysis`, `Camera`, `Illumination`, and unused assets.
   * **Why:** Delivers one cohesive institutional workstation visual identity and removes broken affordances.
   * **Current Limitation:** Competing inline palettes, raw `&` labels, and hidden/unwired modules.
   * **Expected Outcome:** Consistent visual hierarchy, typography readability (`>= 10px` minimum labels), and clean navigation parity.
   * **Impacted Files:** `antordrishti/styles/antordrishti.qss`, `antordrishti/app/theme.py`, `antordrishti/ui/splash_screen.py`, `antordrishti/ui/navigation/navigation_panel.py`, `antordrishti/ui/pages/*.py`
   * **Dependencies:** None | **Complexity:** Medium | **Risks:** Styling overrides spread across inline widgets require methodical visual regression checks.

### P3 — Advanced Capabilities, Decomposition & Packaging
1. **Decompose `MainWindow` & Enable Real `SystemHealthDialog` / `Print` / `ExportDialog`**
   * **What:** Extract `DocumentCoordinator`, `NavigationController`, and `CaseController` out of the `1250+`-line `MainWindow`; bind `SystemHealthDialog` to live engine probes; complete `ExportDialog` and HTML/Print reporting.
   * **Why:** Improves maintainability, reduces regression risk, and eliminates UI-only stubs.
   * **Current Limitation:** Tight coupling inside `MainWindow` and static/stubbed system & report dialogs.
   * **Expected Outcome:** Clean modular controller boundaries and complete output tooling.
   * **Impacted Files:** `antordrishti/ui/main_window.py`, `antordrishti/ui/dialogs/*`, `antordrishti/ui/pages/reports.py`
   * **Dependencies:** P0–P2 | **Complexity:** High | **Risks:** Careful signal refactoring needed to keep all page contexts synchronized.
2. **Modernize Packaging, `Dockerfile`, & Clear 94 `pyrefly.out` Static Errors**
   * **What:** Update `Dockerfile` beyond Python 3.9 with PyMuPDF/OpenCV/Tesseract/PyQt5 system libs, clean up `test_paddle.py` and dead code (`stability_service.py`, `AnalysisModel`, `FindingModel`), and resolve static type errors.
   * **Why:** Ensures reproducible builds and clean CI hygiene.
   * **Current Limitation:** Outdated container spec and unaddressed static type debt.
   * **Expected Outcome:** Clean static checks and deployable runtime environments.
   * **Impacted Files:** `Dockerfile`, `pyrefly.out`, dead files/models
   * **Dependencies:** P0–P3.1 | **Complexity:** Medium | **Risks:** Containerized GUI/Qt dependencies require headless testing setup.

---

## 34. Recommended Future Architecture

To eliminate the `MainWindow` god object, redundant 6–8x hashing, eager `31.12s` startup, and unsynchronized SQLite access without discarding working forensic engines, future work should converge on the decoupled workstation architecture below:

```mermaid
flowchart TD
    Boot["main.py (Ordered DLL Preload + Config)"] --> Splash["SplashController (Real Readiness Events)"]
    Boot --> Shell["MainWindow Shell (Thin Dock/Splitter Layout Only)"]

    Shell --> Coord["Session & Document Coordinator"]
    Coord --> AppState["ApplicationState (Cached Hashes + Context)"]
    Coord --> LazyPages["Lazy Page Registry (QStackedWidget Factory)"]

    subgraph ForensicEngines["Async Forensic Worker Pool (QThreadPool)"]
        Ingest["Single-Pass Ingest & Hash Worker"]
        MetaW["Metadata & GPS Engine (ExifTool / PyMuPDF)"]
        ExamW["DocumentExaminationEngine (7 Dual-Track Analyzers)"]
        HistW["Histogram & ELA Workers (OpenCV / NumPy)"]
        OCRW["OCRManager Worker (Tesseract / IndicOCR)"]
    end

    Coord --> ForensicEngines
    ForensicEngines -->|"Result Signals"| AppState
    ForensicEngines -->|"Thread-Safe Repository"| DBLock["DatabaseService (WAL + threading.Lock)"]
    DBLock --> SQLite[("~/.antordrishti/antordrishti.db")]

    AppState -->|"Context Sync"| LazyPages
    AppState -->|"Verified Badges & Digests"| HeaderInspector["ApplicationHeader + ForensicInspector"]
    AppState --> Reports["Unified Report & Export Builder (PDF / HTML / JSON / TXT)"]
```

---

## 35. Final Project Assessment

| Dimension | Rating / Assessment | Summary |
|---|---|---|
| **Core Forensic & Analytical Engines** | **Strong (`7.5 / 10`)** | Histogram math (14/14 tests), EXIF/XMP/IPTC/GPS metadata forensics (4/4 tests), Tesseract OCR, ELA, and the 7-module dual-track `DocumentExaminationEngine` (4/4 tests) implement genuine, deterministic forensic inspection rather than mockups. |
| **Application Architecture & Code Health** | **Needs Refactoring (`4.5 / 10`)** | Strong core services are undermined by a `1250+`-line `MainWindow` god object, unsynchronized cross-thread SQLite access, caller-callee mismatches (`OCRPage`, `ReportsPage`, `get_ocr_regions_for_run`), duplicate/dead calls, and 94 static type errors. |
| **Performance & Reliability** | **Fair (`4.5 / 10`)** | Cold startup takes `31.12s` (`23.10s` GUI freeze inside `MainWindow()`), opening evidence triggers 6–8x full-file SHA-256 passes, `scanner_service.py` has COM/format bugs, and Windows `torch` ordering requires careful `main.py` DLL preload. |
| **Visual UI/UX Consistency** | **Mixed (`5.5 / 10`)** | Recent institutional `#229D91` / `#17212D` upgrades on `ApplicationHeader`, `MetadataPage`, `HistogramPage`, and `DocumentExaminationWidget` look clean at `1366 × 820+`, but `1100 × 700` layout clipping, missing `QScrollArea` wrappers, legacy gold/blue overrides, mnemonic `&` leaks, and a mismatched rainbow splash remain. |
| **Forensic Readiness Summary** | **Promising Prototype / Beta Workstation** | **ANTORDRISHTI** already possesses solid offline forensic algorithms and local persistence, making it well worth stabilizing. Addressing the **P0** contract/DB-locking/disk-verification fixes and **P1** single-pass hashing + lazy startup will transition it cleanly into a reliable, laboratory-grade desktop workstation. |
