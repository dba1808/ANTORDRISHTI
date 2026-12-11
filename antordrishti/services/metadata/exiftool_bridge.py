"""
Antordrishti — Optional ExifTool Bridge
Integrates ExifTool safely in read-only JSON mode when installed on the host,
and transparently reports exact engine & parser capability metadata.
Never shells out with network/write flags or modifies evidence bytes.
"""

import json
import os
import shutil
import subprocess
import logging
from typing import Dict, Any, Optional, Tuple

logger = logging.getLogger("antordrishti.metadata.exiftool")

_EXIFTOOL_CACHE: Optional[Tuple[Optional[str], str]] = None


def detect_exiftool(force_refresh: bool = False) -> Tuple[Optional[str], str]:
    """
    Locate local exiftool binary (read-only) and query its version once.
    Returns (executable_path_or_None, version_string).
    """
    global _EXIFTOOL_CACHE
    if _EXIFTOOL_CACHE is not None and not force_refresh:
        return _EXIFTOOL_CACHE

    candidates = []
    env_path = os.environ.get("ANTORDRISHTI_EXIFTOOL_PATH", "").strip()
    if env_path:
        candidates.append(env_path)

    which_path = shutil.which("exiftool")
    if which_path:
        candidates.append(which_path)

    # Common local Windows/bundled locations
    pkg_dir = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    candidates.extend([
        os.path.join(pkg_dir, "tools", "exiftool.exe"),
        os.path.join(pkg_dir, "bin", "exiftool.exe"),
        r"C:\exiftool\exiftool.exe",
        r"C:\Program Files\ExifTool\exiftool.exe",
    ])

    found_exe: Optional[str] = None
    for cand in candidates:
        if cand and os.path.isfile(cand):
            found_exe = cand
            break

    if not found_exe:
        _EXIFTOOL_CACHE = (None, "")
        return _EXIFTOOL_CACHE

    version_str = ""
    try:
        kwargs: Dict[str, Any] = {
            "capture_output": True,
            "text": True,
            "timeout": 5,
        }
        if os.name == "nt":
            kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
        proc = subprocess.run([found_exe, "-ver"], **kwargs)
        if proc.returncode == 0:
            version_str = (proc.stdout or "").strip()
    except Exception as e:
        logger.debug(f"ExifTool version probe failed for {found_exe}: {e}")
        found_exe = None
        version_str = ""

    _EXIFTOOL_CACHE = (found_exe, version_str)
    return _EXIFTOOL_CACHE


def run_exiftool_extraction(file_path: str, timeout_sec: float = 12.0) -> Dict[str, Any]:
    """
    Execute ExifTool in single-pass grouped JSON mode (-j -G1 -a -u -D -struct)
    without touching the evidence file.
    Returns:
      {
        "available": bool,
        "used": bool,
        "version": str,
        "executable": str,
        "groups": {group_name: {tag_name: value, ...}},
        "flat_tags": [(group, tag, val, tag_id)],
        "warnings": [str],
        "error": str,
      }
    """
    exe, ver = detect_exiftool()
    out: Dict[str, Any] = {
        "available": bool(exe),
        "used": False,
        "version": ver,
        "executable": exe or "",
        "groups": {},
        "flat_tags": [],
        "warnings": [],
        "error": "",
    }
    if not exe or not file_path or not os.path.isfile(file_path):
        return out

    try:
        cmd = [
            exe,
            "-j",
            "-G1",
            "-a",
            "-u",
            "-struct",
            "-charset",
            "filename=utf8",
            "--",
            file_path,
        ]
        kwargs: Dict[str, Any] = {
            "capture_output": True,
            "text": True,
            "encoding": "utf-8",
            "errors": "replace",
            "timeout": timeout_sec,
        }
        if os.name == "nt":
            kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)

        proc = subprocess.run(cmd, **kwargs)
        if proc.returncode not in (0, 1):
            out["error"] = (proc.stderr or f"ExifTool exited with code {proc.returncode}").strip()
            return out

        if proc.stderr:
            for line in proc.stderr.splitlines():
                txt = line.strip()
                if txt and txt not in out["warnings"]:
                    out["warnings"].append(txt)

        payload = json.loads(proc.stdout or "[]")
        if isinstance(payload, list) and payload:
            raw_obj = payload[0]
            if isinstance(raw_obj, dict):
                out["used"] = True
                for full_key, val in raw_obj.items():
                    if full_key == "SourceFile":
                        continue
                    if ":" in full_key:
                        grp, tag = full_key.split(":", 1)
                    else:
                        grp, tag = "General", full_key
                    out["groups"].setdefault(grp, {})[tag] = val
                    out["flat_tags"].append((grp, tag, val))
                    if grp == "ExifTool" and tag.lower() in ("warning", "error"):
                        out["warnings"].append(f"ExifTool {tag}: {val}")
    except subprocess.TimeoutExpired:
        out["error"] = f"ExifTool extraction timed out after {timeout_sec:.0f}s."
    except Exception as e:
        out["error"] = f"ExifTool extraction error: {str(e)}"
        logger.warning(out["error"])

    return out
