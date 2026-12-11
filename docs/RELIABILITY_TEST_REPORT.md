# ANTORDRISHTI — Reliability, Integrity & Regression Test Report

**Execution Date:** 2026-12-11  
**Python Runtime (`antordrishti\.venv`):** Python `3.12.10` (`MSC v.1943 64 bit (AMD64)`)  
**Key Verified Packages:** `PyQt5 5.15.11`, `cv2 4.10.0`, `PIL 12.3.0`, `pytesseract 0.3.13` (`Tesseract 5.5.3.20260724`, 124 packs), `torch 2.13.0+cpu`, `transformers 5.22.2`  
**Isolated Test DB:** Temporary disposable databases under `%TEMP%` (`ANTORDRISHTI_DB_PATH`) — production `~/.antordrishti/antordrishti.db` untouched.  
**Automated Discovery Suite Command:**  
`QT_QPA_PLATFORM=offscreen` + `antordrishti\.venv\Scripts\python.exe -m unittest discover -s antordrishti -p "test_*_suite.py" -v`  
**Total Executed Across All 9 Suites:** **66 tests in `53.974s` — `OK` (66 Passed, 0 Failed)** *(plus 3 environment-gated manual/external checks marked `BLOCKED` below).*

---

## 1. Acceptance & Reliability Summary Table

| Test | Expected Result | Actual Result | Status | Notes |
|---|---|---|---|---|
| **Windows PyTorch CRT Preload (`torch 2.13.0+cpu` + `PyQt5`)** | `import PyQt5; import torch` succeeds without `[WinError 1114] c10.dll` | Observed `SYSTEM_CRT_PRELOAD_OK: 2.13.0+cpu` with `System32\msvcp140*.dll` preloaded; `task-5795` completed all 66 tests with zero `c10.dll` errors | **PASS** | Preload installed in `antordrishti/main.py`, `app/__init__.py`, `services/__init__.py` |
| **IndicOCR Absent / Incomplete / 12-State Lifecycle** | Absent -> `NOT_DOWNLOADED`/`NOT_INSTALLED`; partial -> `FILES_INCOMPLETE`/`CORRUPTED`; failed runtime -> `INITIALIZATION_FAILED` + real error | Observed `IndicOCRState.NOT_INSTALLED`, `IndicOCRState.CORRUPTED`, `ModelLifecycleState.INITIALIZATION_FAILED` (surfacing `c10.dll`), `ModelLifecycleState.UNLOADED` | **PASS** | `test_indic_ocr_suite`, `test_indian_ocr_suite`, `test_reliability_repair_suite.test_a01`, `test_a02` |
| **IndicOCR Real Live `Qwen3.5-0.8B` Inference (`~/.antordrishti/models/indic_ocr`)** | Real weights load on CPU and transcribe local samples | File reads inside `C:\Users\bhatt\.antordrishti\models\indic_ocr\weights\ocr\` fail with `[Errno 13] Permission denied` under terminal sandbox restriction; permission check verified & surfaced honestly as `IndicOCRState.FAILED` (`Access denied...`) | **BLOCKED** | Blocked by sandbox filesystem restriction on user home directory (`~/.antordrishti`); outside-sandbox verification required |
| **Mixed-Language / Multi-Script OCR & Fallback** | Preserves scripts, handles manual `"Tesseract OCR"` Hindi (`hin`), falls back when IndicOCR unavailable, exports JSON cleanly | `detect_script` found `Latin`, `Bengali`, `Devanagari`; inconclusive Devanagari returned `Inconclusive`; `TesseractEngine` resolved `"Hindi" -> "hin"`; `run_dual_engine("")` returned Tesseract output; JSON export succeeded (`export_ocr_result_json`) | **PASS** | `test_indian_ocr_suite`, `test_master_repair_suite`, `test_reliability_repair_suite.test_a02`, `test_a03` |
| **Evidence Synchronization & Stale Prevention** | Switching `Image A -> B -> A`, hash cache reuse, tamper invalidates cache, Image <-> PDF workspace isolated | `generation` incremented monotonically; Image workspace retained `EVD-000002`; appending bytes to `img_sync_a.jpg` changed `SHA-256` on re-hash and invalidated cached metadata lookup | **PASS** | `test_reliability_repair_suite.test_b01`, `MainWindow` smoke check (`UI_RUNTIME_SHUTDOWN_OK`) |
| **SQLite Thread-Safe Concurrent Writes & Recovery** | 6 concurrent writer threads succeed with zero errors; `get_ocr_regions_for_run` returns regions; `PRAGMA integrity_check == ok`; backup succeeds | `0` thread errors across 6 threads (48+ events/history rows), `1` retrieved region (`"বাংলা"`), `integrity_check == ok`, online SQLite `backup_to()` verified | **PASS** | `test_reliability_repair_suite.test_c01`, standalone DB stress verification (`errs: []`, `events: 60`) |
| **GPS Coordinate Conversion, Validation & Edge Cases** | Real geotagged N/E & S/W JPEGs convert accurately; `0/0` & sign/ref conflicts marked `INVALID`; `:60` overflow fixed; missing GPS reports clear message; ExifTool `-G1` merged | Verified `-33.865, 151.21` (`geo_sw.jpg`), `-0.5` for `-0° 30' 0"`, `INVALID` for `0/0` & `-37.5 + N`, no `:60 UTC`, `Composite:GPSPosition` merged, absent text verified | **PASS** | `test_reliability_repair_suite.test_d01`, standalone GPS edge-case run (`PHASE5_GPS_EXIF_OK`) |
| **EXIF, Container & Cross-Evidence Correlation after DB Reload** | Camera serial & lens preserved after DB `tag_dict` sanitize; truncated JPEG/DOY/XMP handled; TXT report includes GPS/EXIF | Verified `SER-ABC-123` & `RF 50mm f/1.2` preserved in `correlate_case_metadata`; `trunc_app0.jpg` safely parsed without crash; TXT report contained `"PRESENT"` GPS section | **PASS** | `test_metadata_forensics_suite` (4/4), `test_reliability_repair_suite.test_d01`, `test_e01` |
| **Live ExifTool CLI Execution on Real Samples** | External `exiftool.exe` subprocess invoked with `--` separator | `where.exe exiftool` absent on host; subprocess `-G1` structure tested via fixtures/group dicts; live binary run unavailable | **BLOCKED** | `exiftool.exe` not installed on test machine |
| **Cybersecurity Hardening (Magic Bytes, Overwrite, SQLi, eSCL SSRF/XXE)** | Executable spoofed as `.png` rejected; Windows case-insensitive overwrite blocked; SQLi-style strings safely parameterized; eSCL `<!DOCTYPE` & `@` host rejected | `malware_spoof.png` (`MZ` header) rejected cleanly (`load_document` -> `None`); `samplecasefile.JPG` vs `SampleCaseFile.jpg` blocked; SQLi strings preserved integrity `ok`; invalid eSCL host & XXE payload rejected | **PASS** | `test_reliability_repair_suite.test_e01` |
| **Live Physical WIA / eSCL Hardware Scan** | Physical scanner scan converts BMP transfer to PNG/TIFF without blocking | No physical USB/WIA or LAN eSCL hardware device present in test environment | **BLOCKED** | Host lacks physical scanner device |
| **MainWindow Startup, Load & Orderly Teardown** | `MainWindow` loads evidence, persists to SQLite, cancels workers cleanly, closes DB connections on `close()` | Observed `UI_RUNTIME_SHUTDOWN_OK EVD-000001 hash_len: 64` with exit code `0` | **PASS** | Offscreen runtime check (`task-5800`) |

---

## 2. Automated Suite Breakdown (`task-5795`)

| Suite File | Tests Run | Passed | Failed |
|---|---:|---:|---:|
| `antordrishti/test_doc_exam_suite.py` | 4 | 4 | 0 |
| `antordrishti/test_forensic_suite.py` | 10 | 10 | 0 |
| `antordrishti/test_histogram_phase10_suite.py` | 8 | 8 | 0 |
| `antordrishti/test_histogram_suite.py` | 6 | 6 | 0 |
| `antordrishti/test_indian_ocr_suite.py` | 9 | 9 | 0 |
| `antordrishti/test_indic_ocr_suite.py` | 13 | 13 | 0 |
| `antordrishti/test_master_repair_suite.py` | 5 | 5 | 0 |
| `antordrishti/test_metadata_forensics_suite.py` | 4 | 4 | 0 |
| `antordrishti/test_reliability_repair_suite.py` | 7 | 7 | 0 |
| **Total** | **66** | **66** | **0** |
