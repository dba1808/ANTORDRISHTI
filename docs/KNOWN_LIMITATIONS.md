# ANTORDRISHTI — Known Limitations & Blocked Checks

**Date:** 2026-12-11

This document transparently lists features, runtime checks, and third-party dependencies that remain unimplemented, architecturally limited, or environment-blocked after completion of the system reliability repairs.

---

## 1. Environment-Blocked Tests (Not Marked PASS)

1. **Live IndicOCR `Qwen3.5-0.8B` Inference (`~/.antordrishti/models/indic_ocr`):**
   - **Status:** `BLOCKED` inside the IDE sandbox environment (`[Errno 13] Permission denied` when opening files under `C:\Users\bhatt\.antordrishti\models\indic_ocr\weights\ocr\` outside the workspace root).
   - **Code Status:** `System32` MSVC CRT preloading (`vcruntime140*.dll` + `msvcp140*.dll` prior to `PyQt5`) cleanly resolved the Windows `torch 2.13.0+cpu` (`c10.dll` `[WinError 1114]`) conflict across Python `3.12.10` (`antordrishti\.venv`), and `IndicOCREngine` surfaces real initialization errors cleanly instead of silent failures. Live CPU inference timing and token probability scoring remain to be executed by the user directly in an unsandboxed desktop session (`antordrishti\run.bat`).
2. **Live External `exiftool.exe` Subprocess Execution:**
   - **Status:** `BLOCKED` (no `exiftool.exe` binary is installed on this host, confirmed by `where.exe exiftool`).
   - **Code Status:** Subprocess invocation (`exiftool_bridge.py`) is hardened with `--` end-of-options separation and `-G1` group mapping tested with structured fixture dictionaries; native Pillow/`piexif`/`exifread`/PyMuPDF/binary parsers provide full extraction automatically when ExifTool is absent.
3. **Live Physical Hardware Scanner (`WIAScanner` / `IPScanner`):**
   - **Status:** `BLOCKED` (no physical USB WIA scanner or network eSCL device attached in this environment).
   - **Code Status:** WIA BMP-to-TIFF/PNG conversion, COM `CoInitialize`, eSCL host/redirect validation, TLS enforcement, and XXE blocking have been implemented; host validation and XML security were verified by unit tests.

---

## 2. Structural & Feature Limitations Outside Current Repair Scope

1. **IndicOCR Layout Segmentation Bypass (`PP-DocLayoutV3`):**
   - `IndicOCREngine` feeds full/cropped images into `Qwen3_5ForConditionalGeneration` (`weights/ocr`) without running the secondary `weights/layout` `PP-DocLayoutV3` model, so neural decoder output remains sequence-level text without per-word bounding boxes (`word_regions = []`, noted explicitly in result metadata; Tesseract provides word bounding boxes when available).
2. **PaddleOCR Windows CPU Runtime Incompatibility:**
   - Local CPU execution under `PaddlePaddle` + `PaddleOCR` exhibits known Windows oneDNN PIR errors and lacks pre-cached Indian language weights. `OCRManager` intentionally marks it non-operational (`INITIALIZATION_FAILED` / `RUNTIME_INCOMPATIBLE`) and skips it rather than generating noisy runtime failures.
3. **Unimplemented Deep-Learning Forgery & Auxiliary Modules:**
   - Zero trained CNN/ViT image forgery detection weights exist in the codebase. `ForgeryDetectionPage`, `ImageForensicsPage`, `WatermarkPage`, `CameraAnalysisPage`, `IlluminationPage`, `EvidenceFusionPage`, `BatchProcessingPage`, `ExportDialog`, and Reports Print remain UI-only shells or classical CV placeholders.
4. **Reports Page UI Filtering & HTML Export Format:**
   - In `ui/pages/reports.py`, the 12 UI section checkboxes remain unwired inside `ReportGenerator`, `Export HTML` writes `.txt` content rather than structured HTML markup, and `generate_pdf_report` remains a compact 1-page `reportlab` summary while the full appendix resides in the TXT report.
5. **Document Examination DB Persistence:**
   - `DocumentExaminationEngine` (`core/forensics/doc_exam_engine.py`) findings live in session memory unless pushed to `Findings` / `processing_history` or exported manually (no dedicated SQLite table was added to avoid unsolicited schema expansion).
6. **eSCL Network Discovery Sweep & Self-Signed Scanner Certs:**
   - `NetworkScanner.discover_subnet` synchronous HTTP sweep (`scanner_service.py`) runs sequentially when triggered from `ScannerDialog`, and enforcing `verify=True` on eSCL requests will reject scanners using untrusted self-signed certificates unless a local CA/trust store is configured.
7. **Dual Virtual Environments in Workspace:**
   - The workspace root contains a legacy `.venv/` (Python `3.9.13` without `torch`/`transformers`), whereas the actual application runtime used by `antordrishti/run.bat` and all test runs is `antordrishti/.venv/` (Python `3.12.10`). Running scripts under root `.venv/` will report `torch`/`transformers` missing honestly as `INITIALIZATION_FAILED`.
