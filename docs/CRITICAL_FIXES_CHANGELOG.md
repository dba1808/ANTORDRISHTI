# ANTORDRISHTI — Critical Fixes Changelog

**Date:** 2026-12-11  
**Scope:** Phases 1–7 System Reliability, Concurrency, Evidence Synchronization, OCR/Model Lifecycle, GPS/EXIF Metadata, and Cybersecurity Repairs (strictly preserving existing application architecture, database tables, and forensic immutability rules).

---

## 1. SQLite Thread Safety & Data Integrity (`antordrishti/services/db_service.py` & callers)

- **Original Problem:** Single `sqlite3.Connection` (`_conn`) opened with `check_same_thread=False` was shared across the Qt GUI thread and background `QThread` workers (`OCRWorker`) without locks, transactions, or rollbacks; `get_ocr_regions_for_run()` failed silently on nonexistent column `ocr_run_id`; `get_ocr_runs_for_evidence` / `get_metadata_examination` ignored `case_id`; `delete_case` / `delete_evidence` left orphaned rows; direct `db._conn` SQL existed in UI modules; `close()` never ran on shutdown.
- **Root Cause:** Shared connection design bypassed SQLite thread ownership while omitting `_write_lock` coordination and explicit transaction boundaries.
- **Files Modified:**
  - `antordrishti/services/db_service.py`
  - `antordrishti/ui/main_window.py`
  - `antordrishti/ui/dialogs/case_history_dialog.py`
  - `antordrishti/ui/pages/dashboard.py`
- **What Changed & Why:** Replaced shared connection with per-thread connections (`threading.local()`, `check_same_thread=True`, `busy_timeout=15000`, `WAL`, `PRAGMA foreign_keys=ON`), tracked all thread connections cleanly, added serialized `_transaction()` context manager (`threading.RLock`, `BEGIN IMMEDIATE`, transient lock backoff, automatic `rollback()` on error), resolved `get_ocr_regions_for_run()` via `ocr_runs.ocr_result_id`, added optional `case_id` scoping on queries, added atomic cascade cleanup in `delete_case`/`delete_evidence`, normalized `save_workspace_state` JSON encoding, added `check_integrity()`, `backup_to()`, `restore_from()`, `begin_shutdown()`, `close()` (closing all tracked thread connections), and replaced direct UI `db._conn` SQL with `DatabaseService` repository methods.
- **Verification & Actual Result:** 6 concurrent writer threads completed `60` events & `60` processing entries with `0` errors; `check_integrity()` -> `(True, "ok")`; `backup_to()` verified; `test_reliability_repair_suite.test_c01` (`get_ocr_regions_for_run`, concurrency) & `test_forensic_suite` (10/10) passed.

---

## 2. Evidence Synchronization & Hash Cache (`app_state.py`, `document_service.py`, `main_window.py`, UI workspaces)

- **Original Problem:** Opening a document hashed files 6–8× synchronously (`MainWindow._load_document`, `DocumentViewer.load_file`, `PdfForensicsWorkspace`, `OCRPage`), emitted `_sync_context_to_pages` twice, triple-loaded on drop events, failed to save newly opened metadata to SQLite (`from_cache=True` skipped `save_metadata_examination`), did not re-hash bytes on disk in `_on_verify_hash`, wiped or leaked state between Image & PDF workspaces in `DocumentForensicsPage`, lacked worker stale guards in `DocumentExaminationWidget`, left stale `PdfStructurePanel` data on image switch, left `ReportsPage._ocr_result` stale (`get_ocr_runs_for_evidence` `dict` vs `OCRDocumentResult`), and miswired Dashboard `Open Case` to `_on_new_case`.
- **Root Cause:** Duplicated uncoordinated context sync calls, missing session/generation identity, missing workspace isolation (`image` vs `pdf`), and premature in-memory caching flagged identically to DB cache.
- **Files Modified:**
  - `antordrishti/services/app_state.py`
  - `antordrishti/services/document_service.py`
  - `antordrishti/ui/viewer/document_viewer.py`
  - `antordrishti/ui/main_window.py`
  - `antordrishti/ui/pages/document_analysis.py`
  - `antordrishti/ui/pages/document_forensics.py`
  - `antordrishti/ui/pages/pdf_forensics_page.py`
  - `antordrishti/ui/widgets/doc_exam_widget.py`
  - `antordrishti/ui/pages/metadata.py`
  - `antordrishti/ui/pages/reports.py`
  - `antordrishti/services/report_service.py`
- **What Changed & Why:** Added monotonic `generation` & stat-keyed `get_cached_hashes(force_rehash=...)` + separate `_workspace_contexts` (`image`/`pdf`) on `ApplicationState`; passed pre-loaded `DocumentModel` into `DocumentViewer.load_file(..., emit_signal=False)` and cleared duplicate `dropEvent` load; removed duplicate sync in `MainWindow._load_document`; fixed `_on_verify_hash` / `_on_calculate_hash` to actually re-hash disk bytes and persist `"INTEGRITY CHANGED"` to SQLite without overwriting baseline `evidence.sha256`; distinguished `from_db_cache` vs in-memory metadata so newly opened evidence persists to SQLite; isolated Image vs PDF updates in `DocumentForensicsPage`; added worker cancellation + `_request_id` invalidation in `DocumentExaminationWidget`; fixed `ReportsPage` stale reset & switched to `get_ocr_results_for_evidence`; wired `dashboard.open_case_clicked` to `_on_open_case_history`.
- **Verification & Actual Result:** `test_reliability_repair_suite.test_b01`, `test_histogram_suite` (6/6), `test_histogram_phase10_suite` (8/8), `test_doc_exam_suite` (4/4), and `MainWindow` load/teardown smoke check (`UI_RUNTIME_SHUTDOWN_OK`) all passed.

---

## 3. Multilingual OCR, IndicOCR Runtime & 12-State Model Lifecycle (`main.py`, `engines/*`, `services/*`, `ui/pages/ocr.py`)

- **Original Problem:** Importing `PyQt5` before `torch` triggered `OSError: [WinError 1114] ... c10.dll` because `PyQt5\Qt5\bin` bundles an older `msvcp140.dll`; `IndicOCREngine.recognize` hid `_init_error` behind a generic string and returned hardcoded `95.0` confidence; `OCRManager.run_dual_engine("")` skipped Tesseract; `OCRManager.recognize_auto` invoked heavy IndicOCR repeatedly during script detection; `OCRManager.initialize()` duplicated engines on re-init; `OCRWorker` passed full `"Hindi"` name instead of `"hin"` on manual Tesseract runs, hardcoded A4 `595×842` for mixed PDFs, missed `"engine"` in consensus dicts, and read global context at worker end; `OCRPage` imported missing `export_ocr_result_json`, compared `conf < 0.6` on `0–100` scale, cleared `_engine_status` on language selection, and double-saved DB rows; `ModelManager`/`IndicOCRInstaller` lacked the full 12-state lifecycle and safe temp download staging.
- **Root Cause:** Windows MSVC CRT DLL load order conflict with `Qt5\bin`, coarse installer state checks without package/DLL validation or JSON/safetensors verification, and uncoordinated candidate/engine dispatch.
- **Files Modified:**
  - `antordrishti/main.py`, `antordrishti/app/__init__.py`, `antordrishti/services/__init__.py`
  - `antordrishti/services/indic_ocr_installer.py`, `antordrishti/services/model_manager.py`
  - `antordrishti/engines/indic_ocr_engine.py`, `antordrishti/engines/ocr_manager.py`, `antordrishti/engines/tesseract_engine.py`
  - `antordrishti/services/ocr_service.py`, `antordrishti/services/language_identifier.py`
  - `antordrishti/ui/pages/ocr.py`
- **What Changed & Why:** Added early `System32` CRT (`vcruntime140*.dll`, `msvcp140*.dll`) preload before PyQt5; implemented 12-state `ModelLifecycleState` + runtime probe (`INITIALIZATION_FAILED`, `INFERENCE_FAILED`, `UNLOADED`, etc.) and safetensors header/JSON validation (`PermissionError` vs `CORRUPTED` separated); computed genuine softmax probability confidence instead of hardcoded `95.0`; fixed `OCRManager.reset()`, `run_dual_engine("")` Tesseract fallback, and `recognize_auto` lightweight Tesseract-first script discovery; translated candidate languages to Tesseract codes, added multi-script `eng+hin+ben` combined pass on mixed-script documents, prevented duplicate IndicOCR loops over shared-script candidates, fixed mixed-PDF dynamic page geometry (`page_width`/`page_height`), implemented `export_ocr_result_json`, snapshot-bound `(case_id, evidence_id, request_generation)` in `OCRWorker`, fixed `OCRPage` confidence threshold `< 60.0` & error reporting, and fixed ambiguous Devanagari short-text handling in `language_identifier.py`.
- **Verification & Actual Result:** `SYSTEM_CRT_PRELOAD_OK: 2.13.0+cpu`, `test_indian_ocr_suite` (9/9), `test_indic_ocr_suite` (13/13), `test_master_repair_suite` (5/5), and `test_reliability_repair_suite.test_a01..a03` all passed cleanly without `c10.dll` errors.

---

## 4. GPS, EXIF & Metadata Correlation (`gps_forensics.py`, `forensic_metadata_service.py`, `normalization_and_validation.py`, `correlation_engine.py`, `gps_map_widget.py`, `metadata.py`, `report_service.py`)

- **Original Problem:** ExifTool `-G1` family-1 group names (`IFD0`, `ExifIFD`, `XMP-*`, `Composite`) were missed by `"EXIF"`/`"XMP"` lookups; `_DMS_REGEX.search()` matched leading numbers of malformed `"0/0"`; `-0° 30' 0"` parsed positive; sign/ref contradiction (`-37.5` + `N`) still returned `valid=True`; GPSTimeStamp rounded `59.5s` to `:60 UTC`; `GpsForensicsPanel` kept stale `_btn_zoom_mode` state on empty files; `correlation_engine.py` lost `serial_number`/`lens_model` after DB sanitize popped `tag_dict`; container parsers lacked segment/chunk bounds and leap-year handling; `report_service.py` crashed on non-3-tuples and queried without `case_id`.
- **Root Cause:** Unanchored regex/sign checks, ExifTool `-G1` group mismatch, `tag_dict` erasure on DB save, and missing container/UI bounds.
- **Files Modified:**
  - `antordrishti/services/metadata/gps_forensics.py`
  - `antordrishti/services/metadata/normalization_and_validation.py`
  - `antordrishti/services/metadata/correlation_engine.py`
  - `antordrishti/services/forensic_metadata_service.py`
  - `antordrishti/ui/widgets/gps_map_widget.py`
  - `antordrishti/ui/pages/metadata.py`
  - `antordrishti/services/report_service.py`
- **What Changed & Why:** Anchored `_DMS_REGEX`, preserved `-0` sign string, rejected `sign_ref_conflict` cleanly as `INVALID`, clamped seconds formatting `< 60`, handled ExifTool `-G1` groups + `Composite:GPSPosition`, preserved `serial_number`/`lens_model` outside `tag_dict`, hardened JPEG 16-bit DQT/APP0 & PNG chunk/iTXt/zTXt & case-insensitive XMP/DOCTYPE checks & mirrored EXIF orientations (2/4/5/7), fixed leap-day future year calc, reset zoom toggle in `GpsForensicsPanel`, HTML-escaped finding details, sanitized exported filenames, and aligned Consistency/Findings counts.
- **Verification & Actual Result:** `PHASE5_GPS_EXIF_OK`, `test_metadata_forensics_suite` (4/4), and `test_reliability_repair_suite.test_d01` passed.

---

## 5. Cybersecurity & Orderly Shutdown (`exiftool_bridge.py`, `metadata_service.py`, `file_service.py`, `scanner_service.py`, `tesseract_engine.py`, `main_window.py`)

- **Original Problem:** `exiftool_bridge.py` omitted `--` separator; `document_service.py` trusted file extensions without checking executable signatures; Windows case-insensitive overwrite checks (`os.path.abspath`) bypassed on case/symlink differences; PDF sanitization skipped `del_xml_metadata()`; `scanner_service.py` wrote WIA BMP bytes to `.tiff`/`.png` files, disabled TLS verification (`verify=False`), accepted arbitrary eSCL hosts/redirects and untrusted XML entities, and omitted COM `CoInitialize` in `ScanWorker`; `tesseract_engine.py` accepted unvalidated `QSettings` paths; `MainWindow.closeEvent` & `MetadataPage.closeEvent` did not await background threads or close SQLite.
- **Root Cause:** Missing input/path/subprocess validation and missing graceful thread/DB teardown.
- **Files Modified:**
  - `antordrishti/services/metadata/exiftool_bridge.py`
  - `antordrishti/services/metadata_service.py`
  - `antordrishti/services/file_service.py`
  - `antordrishti/services/scanner_service.py`
  - `antordrishti/engines/tesseract_engine.py`
  - `antordrishti/ui/pages/metadata.py`
  - `antordrishti/ui/main_window.py`
- **What Changed & Why:** Added `--` end-of-options flag; rejected `MZ`/`\x7fELF` and 0-byte files via `validate_file_signature`; hardened `normcase(realpath(...))` overwrite guards; added PDF XMP stripping & Pillow RGBA preservation; converted WIA BMP transfers properly via Pillow, enabled TLS `verify=True`, validated eSCL hosts & same-host redirects, rejected DTD/ENTITY XML, verified scanned image headers, and wrapped `ScanWorker` with `CoInitialize`/`CoUninitialize`; validated `tesseract_path` setting; added clean worker `cancel()+wait()` and `get_db().close()` in `closeEvent`.
- **Verification & Actual Result:** `test_reliability_repair_suite.test_e01` and `MainWindow` smoke teardown check (`UI_RUNTIME_SHUTDOWN_OK`) passed.

---

## 6. Test Harness Compatibility Fix (`antordrishti/test_indian_ocr_suite.py`, `antordrishti/test_reliability_repair_suite.py`)

- **Files Modified / Added:**
  - Modified `antordrishti/test_indian_ocr_suite.py` (`test_01` isolated empty `ANTORDRISHTI_INDIC_OCR_DIR` cleanly instead of failing whenever host cached weights exist).
  - Created `antordrishti/test_reliability_repair_suite.py` (7 comprehensive tests covering Categories A–F).
- **Test Summary:** `66 / 66` tests passed across all 9 `unittest` suites (`53.974s`).
