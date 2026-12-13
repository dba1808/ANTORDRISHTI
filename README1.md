<div align="center">

<!-- Self-contained Animated SVG Hero Banner (renders natively on GitHub & VS Code) -->
<img src="antordrishti/assets/readme_hero.svg" width="100%" alt="ANTORDRISHTI Digital Document Forensic Workstation Banner" />

<br/>

<!-- Shield Strip -->
![Python](https://img.shields.io/badge/Python-3.12+-17212D?style=for-the-badge&logo=python&logoColor=78C8C2)
![PyQt5](https://img.shields.io/badge/GUI-PyQt5%205.15+-229D91?style=for-the-badge&logo=qt&logoColor=FFFFFF)
![OpenCV](https://img.shields.io/badge/Vision-OpenCV%204.10+-1B7E74?style=for-the-badge&logo=opencv&logoColor=FFFFFF)
![PyMuPDF](https://img.shields.io/badge/PDF%20Engine-PyMuPDF-0F766E?style=for-the-badge&logo=adobeacrobatreader&logoColor=FFFFFF)
![SQLite](https://img.shields.io/badge/Vault-SQLite%20WAL-1E293B?style=for-the-badge&logo=sqlite&logoColor=78C8C2)
![PyTorch](https://img.shields.io/badge/AI%20OCR-PyTorch%20%2B%20Transformers-D69A42?style=for-the-badge&logo=pytorch&logoColor=FFFFFF)
![Platform](https://img.shields.io/badge/OS-Windows%20Desktop-0284C7?style=for-the-badge&logo=windows&logoColor=FFFFFF)
![Integrity](https://img.shields.io/badge/Integrity-SHA--256%20Immutable-065F46?style=for-the-badge)

</div>

<img src="antordrishti/assets/readme_divider.svg" width="100%" alt="" />

> [!IMPORTANT]
> **ANTORDRISHTI** (*"Inner Vision"*) is a standalone Windows desktop forensic workstation built in **Python + PyQt5** for questioned document examination, image forgery screening, cryptographic evidence integrity tracking, deep metadata/GPS forensics, and multilingual Indian script OCR—operating strictly offline and keeping every original evidence file **100% immutable**.

---

## 📊 Complete Software Analysis: Implemented Now vs. Coming Soon

Antordrishti uses a **dual-workspace architecture** with strict isolation between **Image Forensics** and **PDF Forensics** contexts, histories, and case logs so image analyses never leak into PDF records (or vice versa).

### ✅ What ANTORDRISHTI Does Today (Live & Verified Modules)

| Category | Module / Engine | Capabilities & Forensic Logic | Core Implementation |
| :---: | :--- | :--- | :--- |
| 🕵️ | **Copy-Move Forgery (`SIFT`)** | 7-stage classical pipeline: immutable decode, scale-mapped grayscale normalization, `cv2.SIFT_create()` extraction, spatial self-exclusion + Lowe 2NN ratio (`0.68`) matching, iterative RANSAC affine/similarity verification, NumPy/SciPy 2D DBSCAN clustering, convex-hull localization overlays, & PDF page/embedded-image targeting | [`copy_move_sift.py`](antordrishti/core/forensics/copy_move_sift.py)<br/>[`copy_move_sift_page.py`](antordrishti/ui/pages/copy_move_sift_page.py) |
| 📄 | **Document Examination *(7 Analyzers)*** | **Track A** (PyMuPDF vector spans, fonts, subset prefixes, CTM & Z-order drawings) + **Track B** (300 DPI OpenCV/SciPy Sauvola, distance-transform stroke width, skeletonization, LAB & 2D FFT): *Typography, Writer Analysis, Signature, Handwriting, Text Layout, Stamp/Seal, Printed Text* | [`doc_exam_engine.py`](antordrishti/core/forensics/doc_exam_engine.py)<br/>[`doc_exam_widget.py`](antordrishti/ui/widgets/doc_exam_widget.py) |
| 📈 | **Histogram Lab** | Exact 8-bit (`0–255`) & 16-bit (`0–65535`) Luminance, R/G/B/Alpha histograms, normalized PDFs, CDF curves, shadow/midtone/highlight partitions, interactive ROI slicing, ELA/preprocessed comparison, & SQLite multi-key cache | [`histogram_service.py`](antordrishti/services/histogram_service.py)<br/>[`histogram_page.py`](antordrishti/ui/pages/histogram_page.py) |
| 🏷️ | **EXIF, Metadata & GPS** | Binary container parsing (JPEG DQT/APP/COM, PNG chunks, TIFF, WebP, ISOBMFF/RAW, PDF streams), optional **ExifTool** (`-G1`) + Pillow/piexif/exifread, GPS DMS validation & offline `QPainter` coordinate plot, cross-evidence correlation, & copy-only derivative sanitization | [`forensic_metadata_service.py`](antordrishti/services/forensic_metadata_service.py)<br/>[`gps_forensics.py`](antordrishti/services/metadata/gps_forensics.py) |
| 🔤 | **Multilingual OCR Pipeline** | Script detection (`Devanagari`, `Bengali`, `Latin`, etc.) with `LANGUAGE INCONCLUSIVE` safeguards, dual-engine sequential fallback (`IndicOCR` ↔ `Tesseract 5.x`), hierarchical region bounding boxes, & HF gated weight installer | [`ocr_manager.py`](antordrishti/engines/ocr_manager.py)<br/>[`indic_ocr_installer.py`](antordrishti/services/indic_ocr_installer.py)<br/>[`ocr.py`](antordrishti/ui/pages/ocr.py) |
| 🔍 | **ELA, Filters & Viewer** | Error Level Analysis (JPEG re-compression error heatmaps), split-view & opacity overlay comparison modes, zoom/pan/rotation history, & WIA / eSCL network scanner intake | [`ela_service.py`](antordrishti/services/ela_service.py)<br/>[`document_viewer.py`](antordrishti/ui/viewer/document_viewer.py)<br/>[`scanner_service.py`](antordrishti/services/scanner_service.py) |
| 🗄️ | **Evidence Vault & Reports** | Thread-local SQLite WAL database (`cases`, `evidence`, `copy_move_analyses`, `histogram_analyses`, `metadata_examinations`, `ocr_runs`), SHA-256/MD5 integrity checks, & TXT + ReportLab PDF case reports | [`db_service.py`](antordrishti/services/db_service.py)<br/>[`report_service.py`](antordrishti/services/report_service.py) |

<img src="antordrishti/assets/readme_divider.svg" width="100%" alt="" />

### 🔜 Roadmap — Implementing Very Soon

> [!NOTE]
> Unimplemented techniques are **explicitly marked `COMING SOON` and disabled in the navigation/UI** so examiners never confuse planned research modules with live forensic results.

| Status | Planned Feature / Technique | Integration Target |
| :---: | :--- | :--- |
| 🟡 **Next** | **DCT-Based Copy-Move Detection** (Block Discrete Cosine Transform similarity) | **Forgery Analysis → Copy-Move** (`COMING SOON`) |
| 🟡 **Next** | **PCA-Based Copy-Move Detection** (Dimensionality-reduced block matching) | **Forgery Analysis → Copy-Move** (`COMING SOON`) |
| 🟡 **Next** | **AKAZE-Based Copy-Move Detection** (Nonlinear scale-space keypoint matching) | **Forgery Analysis → Copy-Move** (`COMING SOON`) |
| 🔵 **Planned** | **Deep Learning Forgery Localization** (CNN / Spatial-Frequency networks) | **Forgery Analysis → Copy-Move** & [`forgery_engine.py`](antordrishti/engines/forgery_engine.py) |
| 🔵 **Planned** | **Passive Splicing, Resampling, Resizing & Inpainting Backends** | [`forgery_detection.py`](antordrishti/ui/pages/forgery_detection.py) |
| 🔵 **Planned** | **Sensor PRNU / Camera Source Identification & Illumination Analysis** | [`camera_analysis.py`](antordrishti/ui/pages/camera_analysis.py)<br/>[`illumination.py`](antordrishti/ui/pages/illumination.py) |
| 🔵 **Planned** | **Watermark Verification, Evidence Fusion & Batch Processing Pipelines** | [`watermark.py`](antordrishti/ui/pages/watermark.py)<br/>[`evidence_fusion.py`](antordrishti/ui/pages/evidence_fusion.py)<br/>[`batch_processing.py`](antordrishti/ui/pages/batch_processing.py) |
| 🟢 **UI Wiring** | **Noise Pattern Analysis UI Wiring** *(OpenCV variance & noise-map backend ready)* | [`noise_analysis.py`](antordrishti/ui/pages/noise_analysis.py) |

<img src="antordrishti/assets/readme_divider.svg" width="100%" alt="" />

## 🏗️ System Architecture

```mermaid
flowchart TD
    User["🔍 Forensic Examiner"] --> Main["antordrishti/main.py<br/>CRT Preload • Animated Splash • Env Isolation"]
    Main --> Shell["MainWindow (PyQt5)<br/>Image Forensics Tab ◀── Isolated ──▶ PDF Forensics Tab"]
    Shell --> State["ApplicationState + SQLite WAL Vault<br/>CaseModel • EvidenceModel • SHA-256"]

    Shell --> CM["Forgery Analysis: SIFT Copy-Move<br/>7-Stage Pipeline + QThread Worker"]
    Shell --> DE["Document Examination<br/>Track A Vector + Track B 300-DPI CV"]
    Shell --> HIST["Histogram Analyzer<br/>8/16-bit + RGB/CDF + ROI"]
    Shell --> META["Metadata & GPS Suite<br/>ExifTool + Raw Containers + Map"]
    Shell --> OCR["Multilingual OCR Manager<br/>Tesseract 5.x + IndicOCR"]
    Shell --> ELA["Error Level Analysis & Filters"]

    CM & DE & HIST & META & OCR --> State
    State --> Reports["ReportGenerator (TXT & ReportLab PDF)"]
```

<details>
<summary><b>📂 Click to inspect Full Repository Structure</b></summary>

```text
ANTORDRISHTI/
├── pyrightconfig.json               # Static type-checking configuration
├── pyrefly.toml                     # Pyrefly lint configuration
├── test_en.png                      # Sample image fixture for OCR reliability suite
├── README.md                        # Project overview & documentation
└── antordrishti/                    # Main application root
    ├── main.py                      # Entry point (env prepurge, Win32 CRT preload, splash, Qt event loop)
    ├── requirements.txt             # Dependencies (PyQt5, OpenCV, PyMuPDF, PyTorch, ReportLab, etc.)
    ├── run.bat                      # Windows quick launcher (.venv\Scripts\python.exe main.py)
    ├── app/                         # Application setup, theme palette, icon loader, NavPage constants
    ├── assets/                      # Logo, app icons & animated README SVGs
    ├── core/
    │   └── forensics/
    │       ├── copy_move_sift.py    # 7-stage SIFT copy-move forgery detection pipeline
    │       ├── doc_exam_engine.py   # Dual-track PDF/raster document examination engine
    │       └── examination/         # Typography, Writer, Signature, Handwriting, Layout, Stamp, PrintedText
    ├── engines/                     # OCRManager, TesseractEngine, IndicOCREngine, PaddleEngine, ForgeryEngine
    ├── models/                      # CaseModel, DocumentModel, EvidenceModel, FindingModel, OCR dataclasses
    ├── services/                    # db_service, document_service, histogram_service, forensic_metadata_service,
    │   └── metadata/                # exiftool_bridge, gps_forensics, normalization_and_validation, correlation_engine
    ├── styles/                      # Global workstation stylesheet (antordrishti.qss)
    ├── ui/                          # MainWindow, NavigationPanel, InspectorPanel, DocumentViewer, Pages & Dialogs
    └── test_*_suite.py              # Automated regression & benchmark suites
```

</details>

<img src="antordrishti/assets/readme_divider.svg" width="100%" alt="" />

## ⚙️ Quick Start: Setup, `.env` Configuration & Launch

### 1️⃣ Prerequisites
- **Windows 10 / 11 (x64)** with **Python 3.12+**
- *(Optional, for OCR)* [**Tesseract OCR**](https://github.com/UB-Mannheim/tesseract/wiki) on `PATH` or configured in Settings
- *(Optional, for deep EXIF/MakerNotes)* [**ExifTool**](https://exiftool.org/) executable (`exiftool.exe`)

### 2️⃣ Clone & Create Virtual Environment

```powershell
git clone https://github.com/dba1808/ANTORDRISHTI.git
cd ANTORDRISHTI\antordrishti

python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

### 3️⃣ Create Your `.env` File *(Optional Customization)*

Create `antordrishti\.env` to override default local storage paths or configure optional Hugging Face gated model access *(the workstation runs completely offline with defaults if omitted)*:

```env
# Custom SQLite forensic vault path (default: ~/.antordrishti/antordrishti.db)
ANTORDRISHTI_DB_PATH=C:\Forensics\Vault\antordrishti.db

# Optional path to exiftool.exe when not in system PATH
ANTORDRISHTI_EXIFTOOL_PATH=C:\Tools\ExifTool\exiftool.exe

# Optional offline directory for Bodhan AI IndicOCR weights
ANTORDRISHTI_INDIC_OCR_DIR=C:\Models\indic_ocr

# Optional Hugging Face token (only required to download gated bodhan-ai/indic-ocr)
HF_TOKEN=hf_your_access_token_here
```

> [!TIP]
> `main.py` reads standard OS environment variables (`os.environ`) directly without requiring `python-dotenv`. Load `antordrishti\.env` into your PowerShell session before running `main.py`.

### 4️⃣ Load `.env` & Run ANTORDRISHTI

```powershell
cd antordrishti

if (Test-Path .env) {
    Get-Content .env | Where-Object { $_ -match '^\s*[^#].*=' } | ForEach-Object {
        $k, $v = $_ -split '=', 2
        [Environment]::SetEnvironmentVariable($k.Trim(), $v.Trim(), "Process")
    }
}

.\.venv\Scripts\python.exe main.py
```

*(You can also run [`run.bat`](antordrishti/run.bat) directly when using default environment paths.)*

<img src="antordrishti/assets/readme_divider.svg" width="100%" alt="" />

## 🧪 Verification & Benchmark Suites

Run all forensic test suites in headless Qt offscreen mode (each suite spins up an isolated temporary SQLite database):

```powershell
cd antordrishti
$env:QT_QPA_PLATFORM = "offscreen"

.\.venv\Scripts\python.exe test_copy_move_sift_suite.py
.\.venv\Scripts\python.exe test_doc_exam_suite.py
.\.venv\Scripts\python.exe test_metadata_forensics_suite.py
.\.venv\Scripts\python.exe test_reliability_repair_suite.py
.\.venv\Scripts\python.exe test_histogram_suite.py
.\.venv\Scripts\python.exe test_forensic_suite.py
```

---

## 🛡️ Forensic Guarantees

- **100% Immutable Original Evidence:** Hashing, EXIF/ExifTool parsing, OCR preprocessing, histogram binning, and SIFT detection read evidence bytes without altering originals.
- **No Fabricated Outputs:** Absent metadata displays `Not Available`; low-texture targets report `Inconclusive due to insufficient features`; ambiguous scripts return `LANGUAGE INCONCLUSIVE`.
- **Workspace Provenance Separation:** Image Forensics and PDF Forensics maintain independent tabs, viewer canvases, and SQLite operation histories.

<div align="center">

<br/>
<img src="antordrishti/assets/readme_footer.svg" width="100%" alt="ANTORDRISHTI Footer Banner" />

</div>
