"""
Antordrishti — Modular Forensic Metadata Sub-Package
Provides ExifTool integration (when installed), native multi-parser extraction,
GPS forensic analysis & validation, raw/normalized field preservation,
consistency & structured findings engine, and cross-evidence correlation.
"""

from services.metadata.exiftool_bridge import (
    detect_exiftool,
    run_exiftool_extraction,
)
from services.metadata.gps_forensics import (
    analyze_gps_metadata,
)
from services.metadata.normalization_and_validation import (
    extract_icc_profile,
    extract_makernotes_and_unknown,
    analyze_embedded_thumbnail,
    build_normalized_records,
    build_camera_and_time_sections,
    run_forensic_consistency_and_findings,
)
from services.metadata.correlation_engine import (
    correlate_case_metadata,
)

__all__ = [
    "detect_exiftool",
    "run_exiftool_extraction",
    "analyze_gps_metadata",
    "extract_icc_profile",
    "extract_makernotes_and_unknown",
    "analyze_embedded_thumbnail",
    "build_normalized_records",
    "build_camera_and_time_sections",
    "run_forensic_consistency_and_findings",
    "correlate_case_metadata",
]
