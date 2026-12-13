"""
Antordrishti — SQLite Database Service
Persistent storage for cases, evidence items, recent files, and workspace state.
"""

import os
import sqlite3
import logging
import json
import threading
import time
from contextlib import contextmanager
from datetime import datetime
from typing import Optional, List, Dict, Any, Tuple

logger = logging.getLogger("antordrishti")


def is_pdf_evidence(file_type: str = "", file_path: str = "") -> bool:
    """Return True if an evidence record or path represents a PDF document."""
    ft = str(file_type or "").strip().upper()
    fp = str(file_path or "").strip().lower()
    return ft == "PDF" or fp.endswith(".pdf")


def matches_workspace_kind(file_type: str = "", file_path: str = "", workspace_kind: str = "") -> bool:
    """Filter predicate for 'image' vs 'pdf' workspace separation."""
    kind = (workspace_kind or "").strip().lower()
    if kind not in ("image", "pdf"):
        return True
    is_pdf = is_pdf_evidence(file_type, file_path)
    return is_pdf if kind == "pdf" else not is_pdf

def _resolve_db_path() -> str:
    """Resolve database path, safely falling back to tempdir if user home is restricted."""
    custom = os.environ.get("ANTORDRISHTI_DB_PATH")
    if custom:
        return custom
    default_dir = os.path.join(os.path.expanduser("~"), ".antordrishti")
    default_path = os.path.join(default_dir, "antordrishti.db")
    try:
        if os.path.exists(default_dir):
            test_file = os.path.join(default_dir, ".test_perm")
            with open(test_file, "a") as f:
                pass
            try:
                os.remove(test_file)
            except Exception:
                pass
            return default_path
        else:
            os.makedirs(default_dir, exist_ok=True)
            return default_path
    except (PermissionError, OSError):
        pass

    import tempfile
    fallback_dir = os.path.join(tempfile.gettempdir(), "antordrishti")
    try:
        os.makedirs(fallback_dir, exist_ok=True)
    except Exception:
        pass
    return os.path.join(fallback_dir, "antordrishti.db")


_DB_PATH = _resolve_db_path()


def _configure_sqlite_connection(db_path: str) -> sqlite3.Connection:
    """Open and configure a thread-owned SQLite connection (never shared across threads)."""
    resolved = os.path.abspath(db_path)
    parent = os.path.dirname(resolved)
    try:
        if parent:
            os.makedirs(parent, exist_ok=True)
        conn = sqlite3.connect(resolved, check_same_thread=True, timeout=15.0)
    except (sqlite3.OperationalError, PermissionError, OSError) as exc:
        logger.warning(f"Falling back to temp database path due to {exc}")
        import tempfile
        fallback = os.path.join(tempfile.gettempdir(), "antordrishti", "antordrishti.db")
        os.makedirs(os.path.dirname(fallback), exist_ok=True)
        conn = sqlite3.connect(fallback, check_same_thread=True, timeout=15.0)

    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA busy_timeout=15000;")
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA synchronous=NORMAL;")
    except Exception as exc:
        logger.debug(f"SQLite PRAGMA setup notice: {exc}")
    conn.execute("PRAGMA foreign_keys=ON;")
    return conn


class DatabaseService:
    """Thread-safe, WAL-enabled SQLite persistence for Antordrishti."""

    def __init__(self, db_path: Optional[str] = None):
        self._db_path = db_path or _resolve_db_path()
        self._local = threading.local()
        self._connections: Dict[int, sqlite3.Connection] = {}
        self._conn_lock = threading.RLock()
        self._write_lock = threading.RLock()
        self._closed = False
        self._shutting_down = False
        self._init_schema()
        logger.info(f"Database initialized: {self._db_path}")

    def get_connection(self) -> sqlite3.Connection:
        """Return a SQLite connection owned strictly by the calling thread."""
        with self._conn_lock:
            if self._closed:
                raise RuntimeError("DatabaseService is already closed.")
            conn = getattr(self._local, "conn", None)
            if conn is not None:
                return conn
            conn = _configure_sqlite_connection(self._db_path)
            self._local.conn = conn
            self._connections[threading.get_ident()] = conn
            return conn

    @property
    def _conn(self) -> sqlite3.Connection:
        """Thread-local connection accessor preserving backward compatibility."""
        return self.get_connection()

    @contextmanager
    def _transaction(self, retries: int = 4):
        """
        Execute a serialized write transaction with explicit BEGIN IMMEDIATE,
        bounded backoff on transient lock errors, and guaranteed rollback on error.
        """
        with self._write_lock:
            if self._shutting_down or self._closed:
                raise RuntimeError("Database writes blocked during shutdown or after close.")
            conn = self.get_connection()
            started = False
            last_err: Optional[Exception] = None
            for attempt in range(retries + 1):
                try:
                    if not conn.in_transaction:
                        conn.execute("BEGIN IMMEDIATE")
                    started = True
                    break
                except sqlite3.OperationalError as e:
                    last_err = e
                    msg = str(e).lower()
                    if ("locked" in msg or "busy" in msg) and attempt < retries:
                        time.sleep(0.05 * (2 ** attempt))
                        continue
                    raise
            if not started and last_err:
                raise last_err
            try:
                yield conn
                if conn.in_transaction:
                    conn.commit()
            except Exception:
                try:
                    if conn.in_transaction:
                        conn.rollback()
                except Exception as rb_err:
                    logger.error(f"Rollback failed: {rb_err}")
                raise

    def close_current_thread_connection(self) -> None:
        """Close the SQLite connection owned by the calling thread, if open."""
        tid = threading.get_ident()
        with self._conn_lock:
            conn = self._connections.pop(tid, None)
            if getattr(self._local, "conn", None) is not None:
                self._local.conn = None
        if conn is not None:
            try:
                if conn.in_transaction:
                    conn.rollback()
                conn.close()
            except Exception as exc:
                logger.debug(f"Thread DB close notice: {exc}")

    def begin_shutdown(self) -> None:
        """Mark database as shutting down after acquiring write lock so active writes finish cleanly."""
        with self._write_lock:
            self._shutting_down = True

    def _init_schema(self):
        """Create tables if they don't exist."""
        with self._write_lock:
            self.get_connection().executescript("""
            CREATE TABLE IF NOT EXISTS schema_version (
                version INTEGER PRIMARY KEY
            );
            
            CREATE TABLE IF NOT EXISTS cases (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                case_id TEXT UNIQUE NOT NULL,
                case_name TEXT NOT NULL DEFAULT '',
                title TEXT NOT NULL DEFAULT '',
                examiner TEXT NOT NULL DEFAULT '',
                organization TEXT DEFAULT '',
                description TEXT DEFAULT '',
                reference_number TEXT DEFAULT '',
                date TEXT DEFAULT '',
                notes TEXT DEFAULT '',
                status TEXT DEFAULT 'OPEN',
                created_at TEXT NOT NULL,
                modified_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS evidence_items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                case_id TEXT NOT NULL,
                evidence_id TEXT NOT NULL,
                name TEXT NOT NULL DEFAULT '',
                evidence_type TEXT DEFAULT 'Original Evidence',
                source TEXT DEFAULT '',
                file_path TEXT DEFAULT '',
                sha256 TEXT DEFAULT '',
                md5 TEXT DEFAULT '',
                status TEXT DEFAULT 'Pending',
                notes TEXT DEFAULT '',
                reviewed INTEGER DEFAULT 0,
                relevant INTEGER DEFAULT 0,
                created_at TEXT NOT NULL,
                imported_at TEXT DEFAULT '',
                file_type TEXT DEFAULT '',
                file_size INTEGER DEFAULT 0,
                mime_type TEXT DEFAULT '',
                page_count INTEGER DEFAULT 1,
                width INTEGER DEFAULT 0,
                height INTEGER DEFAULT 0,
                FOREIGN KEY (case_id) REFERENCES cases(case_id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS metadata_examinations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                case_id TEXT NOT NULL,
                evidence_id TEXT NOT NULL,
                file_path TEXT NOT NULL DEFAULT '',
                sha256 TEXT NOT NULL DEFAULT '',
                detected_format TEXT DEFAULT '',
                status TEXT DEFAULT '',
                flags_json TEXT DEFAULT '[]',
                summary_json TEXT DEFAULT '{}',
                full_data_json TEXT DEFAULT '{}',
                examined_at TEXT NOT NULL,
                FOREIGN KEY (case_id) REFERENCES cases(case_id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS ocr_results (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                evidence_id TEXT NOT NULL,
                case_id TEXT NOT NULL DEFAULT '',
                page_number INTEGER NOT NULL DEFAULT 1,
                document_mode TEXT DEFAULT 'printed',
                page_classification TEXT DEFAULT '',
                detected_language TEXT DEFAULT '',
                language_confidence REAL DEFAULT 0,
                detected_script TEXT DEFAULT '',
                script_confidence REAL DEFAULT 0,
                ocr_confidence REAL DEFAULT 0,
                ocr_quality TEXT DEFAULT '',
                extracted_text TEXT DEFAULT '',
                raw_text TEXT DEFAULT '',
                normalized_text TEXT DEFAULT '',
                examiner_edited_text TEXT DEFAULT '',
                ocr_engine TEXT DEFAULT '',
                model TEXT DEFAULT '',
                processing_time REAL DEFAULT 0,
                preprocessing_info TEXT DEFAULT '',
                integrity_snapshot TEXT DEFAULT '',
                examination_started TEXT DEFAULT '',
                examination_completed TEXT DEFAULT '',
                ocr_provenance TEXT DEFAULT '',
                processed_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS ocr_regions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ocr_result_id INTEGER NOT NULL,
                page_number INTEGER DEFAULT 1,
                region_id TEXT DEFAULT '',
                box_x INTEGER DEFAULT 0,
                box_y INTEGER DEFAULT 0,
                box_w INTEGER DEFAULT 0,
                box_h INTEGER DEFAULT 0,
                text TEXT DEFAULT '',
                confidence REAL DEFAULT 0,
                engine TEXT DEFAULT '',
                FOREIGN KEY (ocr_result_id) REFERENCES ocr_results(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS ocr_runs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ocr_result_id INTEGER NOT NULL,
                evidence_id TEXT DEFAULT '',
                case_id TEXT DEFAULT '',
                engine TEXT DEFAULT '',
                language_model TEXT DEFAULT '',
                preprocessing_variant TEXT DEFAULT '',
                preprocessing_config TEXT DEFAULT '',
                confidence REAL DEFAULT 0,
                text TEXT DEFAULT '',
                processing_time REAL DEFAULT 0,
                status TEXT DEFAULT '',
                started_at TEXT DEFAULT '',
                completed_at TEXT DEFAULT '',
                integrity_sha256 TEXT DEFAULT '',
                FOREIGN KEY (ocr_result_id) REFERENCES ocr_results(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS processing_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                evidence_id TEXT NOT NULL,
                case_id TEXT NOT NULL DEFAULT '',
                operation TEXT NOT NULL DEFAULT '',
                parameters TEXT DEFAULT '',
                timestamp TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS case_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                case_id TEXT NOT NULL,
                evidence_id TEXT DEFAULT '',
                event_type TEXT NOT NULL,
                description TEXT DEFAULT '',
                timestamp TEXT NOT NULL,
                FOREIGN KEY (case_id) REFERENCES cases(case_id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS ocr_pages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ocr_run_id INTEGER NOT NULL,
                page_number INTEGER NOT NULL DEFAULT 1,
                raw_text TEXT DEFAULT '',
                normalized_text TEXT DEFAULT '',
                ocr_confidence REAL DEFAULT 0,
                word_count INTEGER DEFAULT 0,
                char_count INTEGER DEFAULT 0,
                detected_language TEXT DEFAULT '',
                detected_script TEXT DEFAULT '',
                FOREIGN KEY (ocr_run_id) REFERENCES ocr_runs(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS recent_files (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                file_path TEXT NOT NULL,
                file_name TEXT NOT NULL DEFAULT '',
                file_type TEXT DEFAULT '',
                opened_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS workspace_state (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                key TEXT UNIQUE NOT NULL,
                value TEXT DEFAULT ''
            );

            CREATE TABLE IF NOT EXISTS histogram_analyses (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                analysis_run_id TEXT UNIQUE NOT NULL,
                case_id TEXT NOT NULL DEFAULT '',
                evidence_id TEXT NOT NULL DEFAULT '',
                file_path TEXT NOT NULL DEFAULT '',
                sha256 TEXT NOT NULL DEFAULT '',
                representation TEXT NOT NULL DEFAULT 'original',
                source_label TEXT NOT NULL DEFAULT 'Original Evidence',
                page_number INTEGER NOT NULL DEFAULT 0,
                dpi INTEGER NOT NULL DEFAULT 150,
                roi_key TEXT NOT NULL DEFAULT '',
                bins INTEGER NOT NULL DEFAULT 256,
                bit_depth INTEGER NOT NULL DEFAULT 8,
                width INTEGER DEFAULT 0,
                height INTEGER DEFAULT 0,
                color_mode TEXT DEFAULT '',
                total_pixels INTEGER DEFAULT 0,
                is_grayscale INTEGER DEFAULT 0,
                histograms_json TEXT NOT NULL DEFAULT '{}',
                stats_json TEXT NOT NULL DEFAULT '{}',
                computed_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS copy_move_analyses (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                analysis_run_id TEXT UNIQUE NOT NULL,
                case_id TEXT NOT NULL DEFAULT '',
                evidence_id TEXT NOT NULL DEFAULT '',
                evidence_sha256 TEXT NOT NULL DEFAULT '',
                evidence_type TEXT NOT NULL DEFAULT 'Image',
                file_path TEXT NOT NULL DEFAULT '',
                page_number INTEGER NOT NULL DEFAULT 0,
                extracted_image_id TEXT NOT NULL DEFAULT '',
                technique TEXT NOT NULL DEFAULT 'SIFT',
                algorithm_version TEXT NOT NULL DEFAULT 'SIFT-CMFD-1.0.0',
                config_json TEXT NOT NULL DEFAULT '{}',
                keypoint_count INTEGER NOT NULL DEFAULT 0,
                initial_match_count INTEGER NOT NULL DEFAULT 0,
                filtered_match_count INTEGER NOT NULL DEFAULT 0,
                verified_inlier_count INTEGER NOT NULL DEFAULT 0,
                candidate_region_count INTEGER NOT NULL DEFAULT 0,
                transform_summary TEXT NOT NULL DEFAULT 'Unavailable',
                transform_json TEXT NOT NULL DEFAULT '{}',
                localization_artifact_path TEXT NOT NULL DEFAULT '',
                processing_time_sec REAL NOT NULL DEFAULT 0.0,
                status TEXT NOT NULL DEFAULT '',
                summary_text TEXT NOT NULL DEFAULT '',
                error_message TEXT DEFAULT '',
                analyzed_at TEXT NOT NULL,
                FOREIGN KEY (case_id) REFERENCES cases(case_id) ON DELETE CASCADE
            );

            CREATE INDEX IF NOT EXISTS idx_meta_evidence ON metadata_examinations(evidence_id);
            CREATE INDEX IF NOT EXISTS idx_meta_case ON metadata_examinations(case_id);
            CREATE INDEX IF NOT EXISTS idx_meta_lookup ON metadata_examinations(evidence_id, sha256);
            CREATE INDEX IF NOT EXISTS idx_hist_lookup ON histogram_analyses(evidence_id, sha256, representation, page_number, dpi, roi_key);
            CREATE INDEX IF NOT EXISTS idx_hist_case ON histogram_analyses(case_id);
            CREATE INDEX IF NOT EXISTS idx_cm_evidence ON copy_move_analyses(evidence_id);
            CREATE INDEX IF NOT EXISTS idx_cm_case ON copy_move_analyses(case_id);
            CREATE INDEX IF NOT EXISTS idx_cm_lookup ON copy_move_analyses(evidence_id, evidence_sha256, page_number, extracted_image_id);
            CREATE INDEX IF NOT EXISTS idx_evidence_case ON evidence_items(case_id);
            CREATE INDEX IF NOT EXISTS idx_evidence_path ON evidence_items(file_path);
            CREATE INDEX IF NOT EXISTS idx_ocr_evidence ON ocr_results(evidence_id);
            CREATE INDEX IF NOT EXISTS idx_ocr_case ON ocr_results(case_id, evidence_id);
            CREATE INDEX IF NOT EXISTS idx_ocr_runs_ev ON ocr_runs(evidence_id, case_id);
            CREATE INDEX IF NOT EXISTS idx_history_evidence ON processing_history(evidence_id);
            CREATE INDEX IF NOT EXISTS idx_recent_opened ON recent_files(opened_at DESC);
            INSERT OR IGNORE INTO schema_version (version) VALUES (2);
        """)
        with self._write_lock:
            conn = self.get_connection()
            # Safe schema migration for older databases
            self._ensure_column("cases", "case_name", "TEXT DEFAULT ''", conn=conn)
            self._ensure_column("evidence_items", "imported_at", "TEXT DEFAULT ''", conn=conn)
            self._ensure_column("evidence_items", "file_type", "TEXT DEFAULT ''", conn=conn)
            self._ensure_column("evidence_items", "file_size", "INTEGER DEFAULT 0", conn=conn)
            self._ensure_column("evidence_items", "mime_type", "TEXT DEFAULT ''", conn=conn)
            self._ensure_column("evidence_items", "page_count", "INTEGER DEFAULT 1", conn=conn)
            self._ensure_column("evidence_items", "width", "INTEGER DEFAULT 0", conn=conn)
            self._ensure_column("evidence_items", "height", "INTEGER DEFAULT 0", conn=conn)
            self._ensure_column("ocr_results", "document_mode", "TEXT DEFAULT 'printed'", conn=conn)
            self._ensure_column("ocr_results", "page_classification", "TEXT DEFAULT ''", conn=conn)
            self._ensure_column("ocr_results", "examiner_edited_text", "TEXT DEFAULT ''", conn=conn)

            # Migrate existing case names and titles safely
            try:
                conn.execute("""
                    UPDATE cases SET case_name = title 
                    WHERE (case_name IS NULL OR case_name = '') AND (title IS NOT NULL AND title != '')
                """)
                conn.execute("""
                    UPDATE cases SET title = case_name 
                    WHERE (title IS NULL OR title = '') AND (case_name IS NOT NULL AND case_name != '')
                """)
            except Exception as e:
                logger.debug(f"Case name migration notice: {e}")

            self._ensure_column("ocr_results", "raw_text", "TEXT DEFAULT ''", conn=conn)
            self._ensure_column("ocr_results", "normalized_text", "TEXT DEFAULT ''", conn=conn)
            self._ensure_column("ocr_results", "model", "TEXT DEFAULT ''", conn=conn)
            self._ensure_column("ocr_results", "processing_time", "REAL DEFAULT 0", conn=conn)
            self._ensure_column("ocr_results", "preprocessing_info", "TEXT DEFAULT ''", conn=conn)
            self._ensure_column("ocr_results", "integrity_snapshot", "TEXT DEFAULT ''", conn=conn)
            self._ensure_column("ocr_results", "examination_started", "TEXT DEFAULT ''", conn=conn)
            self._ensure_column("ocr_results", "examination_completed", "TEXT DEFAULT ''", conn=conn)
            self._ensure_column("ocr_results", "ocr_provenance", "TEXT DEFAULT ''", conn=conn)

            self._ensure_column("ocr_runs", "evidence_id", "TEXT DEFAULT ''", conn=conn)
            self._ensure_column("ocr_runs", "case_id", "TEXT DEFAULT ''", conn=conn)
            self._ensure_column("ocr_runs", "preprocessing_config", "TEXT DEFAULT ''", conn=conn)
            self._ensure_column("ocr_runs", "started_at", "TEXT DEFAULT ''", conn=conn)
            self._ensure_column("ocr_runs", "completed_at", "TEXT DEFAULT ''", conn=conn)
            self._ensure_column("ocr_runs", "integrity_sha256", "TEXT DEFAULT ''", conn=conn)
            
            self._ensure_column("ocr_regions", "page_number", "INTEGER DEFAULT 1", conn=conn)
            self._ensure_column("ocr_regions", "region_id", "TEXT DEFAULT ''", conn=conn)
            self._ensure_column("ocr_regions", "region_type", "TEXT DEFAULT 'text'", conn=conn)
            self._ensure_column("ocr_regions", "reading_order", "INTEGER DEFAULT 0", conn=conn)
            self._ensure_column("ocr_regions", "script", "TEXT DEFAULT ''", conn=conn)
            self._ensure_column("ocr_regions", "language", "TEXT DEFAULT ''", conn=conn)
            self._ensure_column("ocr_regions", "candidate_languages", "TEXT DEFAULT ''", conn=conn)
            self._ensure_column("ocr_regions", "language_status", "TEXT DEFAULT 'IDENTIFIED'", conn=conn)
            self._ensure_column("ocr_regions", "language_confidence", "REAL DEFAULT 0", conn=conn)
            self._ensure_column("ocr_regions", "model_version", "TEXT DEFAULT ''", conn=conn)
            self._ensure_column("ocr_regions", "warnings", "TEXT DEFAULT ''", conn=conn)

            self._ensure_column("metadata_examinations", "schema_version", "INTEGER DEFAULT 1", conn=conn)
            self._ensure_column("metadata_examinations", "engine_info_json", "TEXT DEFAULT '{}'", conn=conn)
            self._ensure_column("metadata_examinations", "gps_json", "TEXT DEFAULT '{}'", conn=conn)
            self._ensure_column("metadata_examinations", "findings_json", "TEXT DEFAULT '[]'", conn=conn)

            conn.commit()

    def _ensure_column(self, table: str, column: str, definition: str,
                       conn: Optional[sqlite3.Connection] = None) -> None:
        """Add a column for older local databases if it is missing."""
        c = conn or self.get_connection()
        rows = c.execute(f"PRAGMA table_info({table})").fetchall()
        existing = {row["name"] for row in rows}
        if column not in existing:
            c.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")

    # ── Case Operations ──────────────────────────────────────

    def create_case(self, case_data: Dict[str, Any]) -> bool:
        """Insert a new case. Returns True on success."""
        try:
            now = datetime.now().isoformat()
            canonical_name = str(case_data.get("case_name") or case_data.get("title") or "")
            with self._transaction() as conn:
                conn.execute(
                    """INSERT INTO cases
                       (case_id, case_name, title, examiner, organization, description,
                        reference_number, date, notes, status, created_at, modified_at)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (
                        case_data.get("case_id", ""),
                        canonical_name,
                        canonical_name,
                        case_data.get("examiner") or case_data.get("examiner_name") or "",
                        case_data.get("organization", ""),
                        case_data.get("description", ""),
                        case_data.get("reference_number", ""),
                        case_data.get("date", ""),
                        case_data.get("notes", ""),
                        str(case_data.get("status") or "OPEN").upper(),
                        case_data.get("created_at") or now,
                        case_data.get("modified_at") or now,
                    )
                )
            logger.info(f"Case created in DB: {case_data.get('case_id')} ({canonical_name})")
            return True
        except sqlite3.IntegrityError:
            logger.warning(f"Case ID already exists: {case_data.get('case_id')}")
            return False
        except Exception as e:
            logger.error(f"Error creating case: {e}")
            return False

    def get_cases(self, status: Optional[str] = None) -> List[Dict[str, Any]]:
        """Retrieve all cases, optionally filtered by status."""
        try:
            conn = self.get_connection()
            if status:
                rows = conn.execute(
                    "SELECT * FROM cases WHERE status = ? ORDER BY modified_at DESC",
                    (status,)
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM cases ORDER BY modified_at DESC"
                ).fetchall()
            return [dict(row) for row in rows]
        except Exception as e:
            logger.error(f"Error fetching cases: {e}")
            return []

    def get_case(self, case_id: str) -> Optional[Dict[str, Any]]:
        """Retrieve a single case by case_id."""
        try:
            row = self.get_connection().execute(
                "SELECT * FROM cases WHERE case_id = ?", (case_id,)
            ).fetchone()
            return dict(row) if row else None
        except Exception as e:
            logger.error(f"Error fetching case {case_id}: {e}")
            return None

    def update_case(self, case_id: str, updates: Dict[str, Any]) -> bool:
        """Update a case's fields."""
        try:
            allowed = {"case_name", "title", "examiner", "organization", "description",
                       "reference_number", "date", "notes", "status"}
            filtered = {k: v for k, v in updates.items() if k in allowed}
            if not filtered:
                return False

            if "case_name" in filtered and "title" not in filtered:
                filtered["title"] = filtered["case_name"]
            elif "title" in filtered and "case_name" not in filtered:
                filtered["case_name"] = filtered["title"]

            filtered["modified_at"] = datetime.now().isoformat()
            set_clause = ", ".join(f"{k} = ?" for k in filtered)
            values = list(filtered.values()) + [case_id]

            with self._transaction() as conn:
                conn.execute(
                    f"UPDATE cases SET {set_clause} WHERE case_id = ?", values
                )
            return True
        except Exception as e:
            logger.error(f"Error updating case {case_id}: {e}")
            return False

    def delete_case(self, case_id: str) -> bool:
        """Delete a case and all associated evidence/analysis records atomically."""
        try:
            with self._transaction() as conn:
                conn.execute("DELETE FROM ocr_results WHERE case_id = ?", (case_id,))
                conn.execute("DELETE FROM processing_history WHERE case_id = ?", (case_id,))
                conn.execute("DELETE FROM histogram_analyses WHERE case_id = ?", (case_id,))
                conn.execute("DELETE FROM cases WHERE case_id = ?", (case_id,))
            logger.info(f"Case deleted: {case_id}")
            return True
        except Exception as e:
            logger.error(f"Error deleting case {case_id}: {e}")
            return False

    def add_case_event(self, case_id: str, evidence_id: str, event_type: str, description: str = "") -> bool:
        """Add an event to the case timeline."""
        try:
            now = datetime.now().isoformat()
            with self._transaction() as conn:
                conn.execute(
                    """INSERT INTO case_events
                       (case_id, evidence_id, event_type, description, timestamp)
                       VALUES (?, ?, ?, ?, ?)""",
                    (case_id, evidence_id, event_type, description, now)
                )
            return True
        except Exception as e:
            logger.error(f"Error adding case event: {e}")
            return False
            
    def get_case_events(self, case_id: str, workspace_kind: str = "") -> List[Dict[str, Any]]:
        """Retrieve events for a case, optionally filtered to 'image' or 'pdf' evidence."""
        try:
            kind = (workspace_kind or "").strip().lower()
            if kind in ("image", "pdf"):
                rows = self.get_connection().execute(
                    """SELECT ce.*, ei.file_type AS ev_file_type, ei.file_path AS ev_file_path, ei.name AS ev_name
                       FROM case_events ce
                       LEFT JOIN evidence_items ei
                         ON ce.case_id = ei.case_id AND ce.evidence_id = ei.evidence_id
                       WHERE ce.case_id = ?
                       ORDER BY ce.timestamp ASC""",
                    (case_id,)
                ).fetchall()
                result = []
                for row in rows:
                    d = dict(row)
                    ev_id = d.get("evidence_id") or ""
                    if not ev_id:
                        continue
                    if matches_workspace_kind(d.get("ev_file_type", ""), d.get("ev_file_path", ""), kind):
                        result.append(d)
                return result

            rows = self.get_connection().execute(
                "SELECT * FROM case_events WHERE case_id = ? ORDER BY timestamp ASC",
                (case_id,)
            ).fetchall()
            return [dict(row) for row in rows]
        except Exception as e:
            logger.error(f"Error fetching events for case {case_id}: {e}")
            return []

    def get_case_count(self) -> int:
        """Return total number of cases."""
        try:
            row = self._conn.execute("SELECT COUNT(*) FROM cases").fetchone()
            return row[0] if row else 0
        except Exception:
            return 0

    def generate_case_id(self) -> str:
        """Auto-generate a Case ID in format CASE-YYYY-NNNNNN."""
        year = datetime.now().strftime("%Y")
        try:
            rows = self._conn.execute(
                "SELECT case_id FROM cases WHERE case_id LIKE ?",
                (f"CASE-{year}-%",)
            ).fetchall()
            max_num = 0
            for row in rows:
                cid = str(row["case_id"])
                parts = cid.split("-")
                if len(parts) >= 3 and parts[-1].isdigit():
                    max_num = max(max_num, int(parts[-1]))
            next_num = max_num + 1
        except Exception:
            next_num = self.get_case_count() + 1

        case_id = f"CASE-{year}-{next_num:06d}"
        while self.get_case(case_id):
            next_num += 1
            case_id = f"CASE-{year}-{next_num:06d}"
        return case_id

    # ── Evidence Operations ──────────────────────────────────

    def add_evidence(self, evidence_data: Dict[str, Any]) -> bool:
        """Insert an evidence item atomically."""
        try:
            now = datetime.now().isoformat()
            with self._transaction() as conn:
                conn.execute(
                    """INSERT INTO evidence_items
                       (case_id, evidence_id, name, evidence_type, source,
                        file_path, sha256, md5, status, notes, reviewed, relevant,
                        created_at, imported_at, file_type, file_size,
                        mime_type, page_count, width, height)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (
                        evidence_data.get("case_id", ""),
                        evidence_data.get("evidence_id", ""),
                        evidence_data.get("name", ""),
                        evidence_data.get("evidence_type", "Original Evidence"),
                        evidence_data.get("source", ""),
                        evidence_data.get("file_path", ""),
                        evidence_data.get("sha256", ""),
                        evidence_data.get("md5", ""),
                        evidence_data.get("status", "Pending"),
                        evidence_data.get("notes", ""),
                        1 if evidence_data.get("reviewed") else 0,
                        1 if evidence_data.get("relevant") else 0,
                        now,
                        evidence_data.get("imported_at", now),
                        evidence_data.get("file_type", ""),
                        int(evidence_data.get("file_size", 0) or 0),
                        str(evidence_data.get("mime_type", "") or ""),
                        int(evidence_data.get("page_count", 1) or 1),
                        int(evidence_data.get("width", 0) or 0),
                        int(evidence_data.get("height", 0) or 0),
                    )
                )
            logger.info(f"Evidence added: {evidence_data.get('evidence_id')}")
            return True
        except Exception as e:
            logger.error(f"Error adding evidence: {e}")
            return False

    def get_evidence_by_path(self, case_id: str, file_path: str) -> Optional[Dict[str, Any]]:
        """Return an evidence item for a case/path pair if already imported."""
        try:
            conn = self.get_connection()
            row = conn.execute(
                "SELECT * FROM evidence_items WHERE case_id = ? AND file_path = ?",
                (case_id, file_path)
            ).fetchone()
            if row:
                return dict(row)
            target_norm = os.path.normcase(os.path.abspath(file_path)) if file_path else ""
            if target_norm:
                rows = conn.execute(
                    "SELECT * FROM evidence_items WHERE case_id = ?", (case_id,)
                ).fetchall()
                for r in rows:
                    rp = str(r["file_path"] or "")
                    if rp and os.path.normcase(os.path.abspath(rp)) == target_norm:
                        return dict(r)
            return None
        except Exception as e:
            logger.error(f"Error fetching evidence by path: {e}")
            return None

    def get_evidence_for_case(self, case_id: str, workspace_kind: str = "") -> List[Dict[str, Any]]:
        """Retrieve evidence items for a case, optionally filtered by 'image' or 'pdf'."""
        try:
            rows = self.get_connection().execute(
                "SELECT * FROM evidence_items WHERE case_id = ? ORDER BY created_at",
                (case_id,)
            ).fetchall()
            items = [dict(row) for row in rows]
            if (workspace_kind or "").strip().lower() in ("image", "pdf"):
                return [
                    it for it in items
                    if matches_workspace_kind(it.get("file_type", ""), it.get("file_path", ""), workspace_kind)
                ]
            return items
        except Exception as e:
            logger.error(f"Error fetching evidence for {case_id}: {e}")
            return []

    def get_evidence_count_for_case(self, case_id: str) -> int:
        """Return evidence count for a case."""
        try:
            row = self._conn.execute(
                "SELECT COUNT(*) FROM evidence_items WHERE case_id = ?",
                (case_id,)
            ).fetchone()
            return row[0] if row else 0
        except Exception:
            return 0

    def generate_evidence_id(self, case_id: str) -> str:
        """Auto-generate evidence ID: EVD-000001, EVD-000002, etc."""
        try:
            rows = self._conn.execute(
                "SELECT evidence_id FROM evidence_items WHERE case_id = ?",
                (case_id,)
            ).fetchall()
            max_num = 0
            for row in rows:
                eid = str(row["evidence_id"])
                parts = eid.split("-")
                if len(parts) >= 2 and parts[-1].isdigit():
                    max_num = max(max_num, int(parts[-1]))
            next_num = max_num + 1
        except Exception:
            next_num = self.get_evidence_count_for_case(case_id) + 1
        return f"EVD-{next_num:06d}"

    def update_evidence(self, evidence_id: str, case_id: str,
                        updates: Dict[str, Any]) -> bool:
        """Update an evidence item's fields atomically."""
        try:
            allowed = {"name", "evidence_type", "source", "status",
                       "notes", "reviewed", "relevant", "sha256", "md5",
                       "file_type", "file_size", "mime_type", "page_count",
                       "width", "height", "imported_at"}
            filtered = {k: v for k, v in updates.items() if k in allowed}
            if not filtered:
                return False

            set_clause = ", ".join(f"{k} = ?" for k in filtered)
            values = list(filtered.values()) + [evidence_id, case_id]

            with self._transaction() as conn:
                conn.execute(
                    f"UPDATE evidence_items SET {set_clause} "
                    f"WHERE evidence_id = ? AND case_id = ?",
                    values
                )
            return True
        except Exception as e:
            logger.error(f"Error updating evidence {evidence_id}: {e}")
            return False

    def delete_evidence(self, evidence_id: str, case_id: str) -> bool:
        """Delete an evidence item and associated analysis rows atomically."""
        try:
            with self._transaction() as conn:
                conn.execute(
                    "DELETE FROM ocr_results WHERE evidence_id = ? AND case_id = ?",
                    (evidence_id, case_id)
                )
                conn.execute(
                    "DELETE FROM metadata_examinations WHERE evidence_id = ? AND case_id = ?",
                    (evidence_id, case_id)
                )
                conn.execute(
                    "DELETE FROM histogram_analyses WHERE evidence_id = ? AND case_id = ?",
                    (evidence_id, case_id)
                )
                conn.execute(
                    "DELETE FROM processing_history WHERE evidence_id = ? AND case_id = ?",
                    (evidence_id, case_id)
                )
                conn.execute(
                    "DELETE FROM case_events WHERE evidence_id = ? AND case_id = ?",
                    (evidence_id, case_id)
                )
                conn.execute(
                    "DELETE FROM evidence_items WHERE evidence_id = ? AND case_id = ?",
                    (evidence_id, case_id)
                )
            return True
        except Exception as e:
            logger.error(f"Error deleting evidence {evidence_id}: {e}")
            return False

    # ── Recent Files ─────────────────────────────────────────

    def add_recent_file(self, file_path: str, file_name: str = "",
                        file_type: str = "") -> bool:
        """Track a recently opened file. Maintains max 15 entries atomically."""
        try:
            now = datetime.now().isoformat()
            if not file_name:
                file_name = os.path.basename(file_path)

            with self._transaction() as conn:
                conn.execute(
                    "DELETE FROM recent_files WHERE file_path = ?", (file_path,)
                )
                conn.execute(
                    """INSERT INTO recent_files (file_path, file_name, file_type, opened_at)
                       VALUES (?, ?, ?, ?)""",
                    (file_path, file_name, file_type, now)
                )
                conn.execute(
                    """DELETE FROM recent_files WHERE id NOT IN
                       (SELECT id FROM recent_files ORDER BY opened_at DESC LIMIT 15)"""
                )
            return True
        except Exception as e:
            logger.error(f"Error adding recent file: {e}")
            return False

    def get_recent_files(self, limit: int = 10, workspace_kind: str = "") -> List[Dict[str, Any]]:
        """Retrieve recent files ordered by most recent first, optionally filtered by workspace."""
        try:
            kind = (workspace_kind or "").strip().lower()
            fetch_limit = max(limit * 4, 60) if kind in ("image", "pdf") else limit
            rows = self.get_connection().execute(
                "SELECT * FROM recent_files ORDER BY opened_at DESC LIMIT ?",
                (fetch_limit,)
            ).fetchall()
            items = [dict(row) for row in rows]
            if kind in ("image", "pdf"):
                items = [
                    r for r in items
                    if matches_workspace_kind(r.get("file_type", ""), r.get("file_path", ""), kind)
                ][:limit]
            return items
        except Exception as e:
            logger.error(f"Error fetching recent files: {e}")
            return []

    # ── OCR and Processing History ───────────────────────────

    def save_ocr_result(self, case_id: str, evidence_id: str, result: Any) -> bool:
        """Persist a complete OCR result atomically, preserving evidence relationships and runs."""
        try:
            now = datetime.now().isoformat()
            doc_mode = getattr(result, "document_mode", "printed")
            integrity_sha = str(getattr(result, "integrity_sha256", "") or "")
            started_at = str(getattr(result, "examination_started", "") or now)
            completed_at = str(getattr(result, "examination_completed", "") or now)

            with self._transaction() as conn:
                # Fetch any existing examiner edits so they aren't lost on rerun
                existing_edits: Dict[int, str] = {}
                try:
                    rows = conn.execute(
                        "SELECT page_number, examiner_edited_text FROM ocr_results WHERE case_id = ? AND evidence_id = ?",
                        (case_id, evidence_id)
                    ).fetchall()
                    for r in rows:
                        if r["examiner_edited_text"]:
                            existing_edits[int(r["page_number"])] = r["examiner_edited_text"]
                except Exception:
                    pass

                conn.execute(
                    "DELETE FROM ocr_results WHERE case_id = ? AND evidence_id = ?",
                    (case_id, evidence_id)
                )

                for page in getattr(result, "page_results", []):
                    lang = getattr(page, "language_result", None)
                    script = getattr(page, "script_result", None)
                    page_num = getattr(page, "page_number", 1)
                    edited_text = getattr(page, "examiner_edited_text", "") or existing_edits.get(page_num, "")

                    detected_lang = getattr(lang, "language", "") if lang else getattr(result, "overall_language", "")
                    lang_conf = float(getattr(lang, "confidence", 0.0) if lang else getattr(result, "overall_confidence", 0.0))
                    steps_json = json.dumps([{"name": s.name, "applied": s.applied} for s in getattr(page, "processing_steps", [])])

                    cursor = conn.execute(
                        """INSERT INTO ocr_results
                           (evidence_id, case_id, page_number, document_mode, page_classification,
                            detected_language, language_confidence, detected_script, script_confidence,
                            ocr_confidence, ocr_quality, extracted_text, raw_text,
                            normalized_text, examiner_edited_text, ocr_engine, model, processing_time,
                            preprocessing_info, integrity_snapshot, examination_started,
                            examination_completed, ocr_provenance, processed_at)
                           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                        (
                            evidence_id,
                            case_id,
                            page_num,
                            getattr(page, "document_mode", doc_mode),
                            getattr(page, "page_classification", ""),
                            detected_lang,
                            lang_conf,
                            getattr(script, "script", "") if script else getattr(result, "overall_script", ""),
                            float(getattr(script, "confidence", 0.0) if script else 0.0),
                            float(getattr(page, "ocr_confidence", 0.0)),
                            getattr(lang, "ocr_quality", "") if lang else "",
                            getattr(page, "text", ""),
                            getattr(page, "raw_text", ""),
                            getattr(page, "normalized_text", ""),
                            edited_text,
                            getattr(page, "ocr_engine_used", "") or getattr(result, "ocr_engine_used", ""),
                            getattr(page, "ocr_model_used", ""),
                            float(getattr(result, "processing_time_seconds", 0.0)),
                            steps_json,
                            getattr(result, "integrity_snapshot", ""),
                            started_at,
                            completed_at,
                            json.dumps(getattr(page, "ocr_provenance", {})),
                            now,
                        )
                    )
                    result_id = cursor.lastrowid

                    for region in getattr(page, "word_regions", []):
                        box = getattr(region, "box", (0, 0, 0, 0))
                        cands = getattr(region, "candidate_languages", [])
                        cands_json = json.dumps(cands) if isinstance(cands, (list, tuple)) else str(cands or "")
                        warns = getattr(region, "warnings", [])
                        warns_json = json.dumps(warns) if isinstance(warns, (list, tuple)) else str(warns or "")
                        conn.execute(
                            """INSERT INTO ocr_regions
                               (ocr_result_id, page_number, region_id, box_x, box_y, box_w, box_h, text, confidence, engine,
                                region_type, reading_order, script, language, candidate_languages, language_status, language_confidence, model_version, warnings)
                               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                            (result_id, getattr(region, "page_number", page.page_number),
                             getattr(region, "region_id", ""),
                             box[0], box[1], box[2], box[3],
                             getattr(region, "text", ""), float(getattr(region, "confidence", 0.0)),
                             getattr(region, "engine", ""),
                             getattr(region, "region_type", "text"),
                             int(getattr(region, "order", 0)),
                             getattr(region, "script", ""),
                             getattr(region, "language", ""),
                             cands_json,
                             getattr(region, "language_status", "IDENTIFIED"),
                             float(getattr(region, "language_confidence", 0.0)),
                             getattr(region, "model_version", ""),
                             warns_json)
                        )

                    for run in getattr(page, "ocr_runs", []):
                        conn.execute(
                            """INSERT INTO ocr_runs
                               (ocr_result_id, evidence_id, case_id, engine, language_model,
                                preprocessing_variant, preprocessing_config, confidence, text, processing_time,
                                status, started_at, completed_at, integrity_sha256)
                               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                            (result_id, evidence_id, case_id, run.engine, run.language_model,
                             run.preprocessing_variant, steps_json, float(run.confidence), run.text,
                             float(run.processing_time), run.status,
                             getattr(run, "started_at", "") or started_at,
                             getattr(run, "completed_at", "") or completed_at,
                             integrity_sha)
                        )

            return True
        except Exception as e:
            logger.error(f"Error saving OCR result (rolled back): {e}")
            return False

    def get_ocr_results_for_evidence(self, case_id: str, evidence_id: str) -> Optional[Any]:
        """Reconstitute and return the saved OCRDocumentResult for an evidence item."""
        try:
            from models.ocr_models import (
                OCRDocumentResult, OCRPageResult, WordRegion, OCRRunRecord,
                LanguageIdentificationResult, ScriptDetectionResult, PreprocessingStep,
            )

            rows = self._conn.execute(
                "SELECT * FROM ocr_results WHERE case_id = ? AND evidence_id = ? ORDER BY page_number ASC",
                (case_id, evidence_id)
            ).fetchall()

            if not rows:
                return None

            doc_result = OCRDocumentResult()
            doc_result.page_results = []

            for row in rows:
                row_dict = dict(row)
                result_id = row_dict["id"]
                page_res = OCRPageResult(page_number=row_dict.get("page_number", 1))
                page_res.document_mode = row_dict.get("document_mode", "printed")
                page_res.page_classification = row_dict.get("page_classification", "")
                page_res.text = row_dict.get("extracted_text", "")
                page_res.raw_text = row_dict.get("raw_text", "")
                page_res.normalized_text = row_dict.get("normalized_text", "")
                page_res.examiner_edited_text = row_dict.get("examiner_edited_text", "")
                page_res.ocr_confidence = float(row_dict.get("ocr_confidence", 0.0))
                page_res.ocr_engine_used = row_dict.get("ocr_engine", "")
                page_res.ocr_model_used = row_dict.get("model", "")
                page_res.word_count = len(page_res.text.split()) if page_res.text else 0
                page_res.char_count = len(page_res.text) if page_res.text else 0

                # Reconstitute Language Result
                lang_res = LanguageIdentificationResult()
                lang_res.language = row_dict.get("detected_language", "Unknown")
                lang_res.confidence = float(row_dict.get("language_confidence", 0.0))
                lang_res.ocr_quality = row_dict.get("ocr_quality", "Unknown")
                page_res.language_result = lang_res

                # Reconstitute Script Result
                script_res = ScriptDetectionResult()
                script_res.script = row_dict.get("detected_script", "Unknown")
                script_res.confidence = float(row_dict.get("script_confidence", 0.0))
                page_res.script_result = script_res

                # Reconstitute Provenance and steps
                try:
                    page_res.ocr_provenance = json.loads(row_dict.get("ocr_provenance") or "{}")
                except Exception:
                    page_res.ocr_provenance = {}

                try:
                    steps_data = json.loads(row_dict.get("preprocessing_info") or "[]")
                    page_res.processing_steps = [
                        PreprocessingStep(name=s.get("name", ""), applied=s.get("applied", False))
                        for s in steps_data
                    ]
                except Exception:
                    page_res.processing_steps = []

                # Reconstitute word regions
                region_rows = self._conn.execute(
                    "SELECT * FROM ocr_regions WHERE ocr_result_id = ? ORDER BY id ASC",
                    (result_id,)
                ).fetchall()
                parsed_regions = []
                for r in region_rows:
                    r_dict = dict(r)
                    cand_list = []
                    if r_dict.get("candidate_languages"):
                        try:
                            cand_list = json.loads(r_dict["candidate_languages"])
                        except Exception:
                            cand_list = [r_dict["candidate_languages"]]
                    warn_list = []
                    if r_dict.get("warnings"):
                        try:
                            warn_list = json.loads(r_dict["warnings"])
                        except Exception:
                            warn_list = [r_dict["warnings"]]
                    parsed_regions.append(WordRegion(
                        text=r_dict.get("text", ""),
                        confidence=float(r_dict.get("confidence", 0.0)),
                        box=(r_dict.get("box_x", 0), r_dict.get("box_y", 0), r_dict.get("box_w", 0), r_dict.get("box_h", 0)),
                        engine=r_dict.get("engine", ""),
                        page_number=r_dict.get("page_number", page_res.page_number) or page_res.page_number,
                        region_id=r_dict.get("region_id", ""),
                        region_type=r_dict.get("region_type", "text") or "text",
                        order=r_dict.get("reading_order", 0) or 0,
                        script=r_dict.get("script", "Unknown") or "Unknown",
                        language=r_dict.get("language", "Unknown") or "Unknown",
                        candidate_languages=cand_list,
                        language_status=r_dict.get("language_status", "IDENTIFIED") or "IDENTIFIED",
                        language_confidence=float(r_dict.get("language_confidence", 0.0) or 0.0),
                        model_version=r_dict.get("model_version", "") or "",
                        warnings=warn_list,
                    ))
                page_res.word_regions = parsed_regions

                # Reconstitute runs
                run_rows = self._conn.execute(
                    "SELECT * FROM ocr_runs WHERE ocr_result_id = ? ORDER BY id ASC",
                    (result_id,)
                ).fetchall()
                page_res.ocr_runs = [
                    OCRRunRecord(
                        engine=r["engine"],
                        language_model=r["language_model"],
                        preprocessing_variant=r["preprocessing_variant"],
                        confidence=float(r["confidence"]),
                        text=r["text"],
                        processing_time=float(r["processing_time"]),
                        status=r["status"]
                    )
                    for r in run_rows
                ]

                doc_result.page_results.append(page_res)

            # Assemble doc-level summary
            if doc_result.page_results:
                first = doc_result.page_results[0]
                doc_result.document_mode = first.document_mode
                doc_result.ocr_engine_used = first.ocr_engine_used
                doc_result.overall_language = first.language_result.language if first.language_result else "Unknown"
                doc_result.overall_confidence = first.ocr_confidence
                doc_result.total_pages = len(doc_result.page_results)
                doc_result.total_text = "\n\n--- Page Break ---\n\n".join(
                    p.text for p in doc_result.page_results if p.text
                )
                doc_result.total_words = sum(p.word_count for p in doc_result.page_results)
                doc_result.total_chars = sum(p.char_count for p in doc_result.page_results)

            return doc_result
        except Exception as e:
            logger.error(f"Error retrieving saved OCR result for {evidence_id}: {e}")
            return None

    def save_examiner_edited_text(self, case_id: str, evidence_id: str, page_number: int, edited_text: str) -> bool:
        """Save manual text edits made by the examiner, separated from raw OCR."""
        try:
            with self._transaction() as conn:
                conn.execute(
                    """UPDATE ocr_results
                       SET examiner_edited_text = ?
                       WHERE case_id = ? AND evidence_id = ? AND page_number = ?""",
                    (edited_text, case_id, evidence_id, page_number)
                )
            return True
        except Exception as e:
            logger.error(f"Error saving examiner edited text: {e}")
            return False

    def get_ocr_runs_for_evidence(self, evidence_id: str, case_id: str = "") -> List[Dict[str, Any]]:
        """Retrieve all OCR runs associated with an evidence item (optionally scoped by case_id)."""
        try:
            conn = self.get_connection()
            if case_id:
                rows = conn.execute(
                    "SELECT * FROM ocr_runs WHERE evidence_id = ? AND case_id = ? ORDER BY id ASC",
                    (evidence_id, case_id)
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM ocr_runs WHERE evidence_id = ? ORDER BY id ASC",
                    (evidence_id,)
                ).fetchall()
            return [dict(row) for row in rows]
        except Exception as e:
            logger.error(f"Error fetching OCR runs for evidence {evidence_id}: {e}")
            return []

    def get_ocr_regions_for_run(self, ocr_run_id: int) -> List[Dict[str, Any]]:
        """Retrieve all regions for a specific OCR run ID via ocr_runs -> ocr_result_id."""
        try:
            conn = self.get_connection()
            run_row = conn.execute(
                "SELECT ocr_result_id FROM ocr_runs WHERE id = ?", (ocr_run_id,)
            ).fetchone()
            target_result_id = run_row["ocr_result_id"] if (run_row and run_row["ocr_result_id"]) else ocr_run_id
            rows = conn.execute(
                "SELECT * FROM ocr_regions WHERE ocr_result_id = ? ORDER BY id ASC",
                (target_result_id,)
            ).fetchall()
            return [dict(row) for row in rows]
        except Exception as e:
            logger.error(f"Error fetching regions for OCR run {ocr_run_id}: {e}")
            return []

    def add_processing_history(
        self,
        case_id: str,
        evidence_id: str,
        operation: str,
        parameters: Any = None,
    ) -> bool:
        """Append an evidence processing history entry atomically."""
        try:
            params = json.dumps(parameters or {}, ensure_ascii=False)
            with self._transaction() as conn:
                conn.execute(
                    """INSERT INTO processing_history
                       (evidence_id, case_id, operation, parameters, timestamp)
                       VALUES (?, ?, ?, ?, ?)""",
                    (evidence_id, case_id, operation, params, datetime.now().isoformat())
                )
            return True
        except Exception as e:
            logger.error(f"Error adding processing history: {e}")
            return False

    def get_processing_history(
        self,
        case_id: str,
        evidence_id: str = "",
        workspace_kind: str = "",
        limit: int = 50,
    ) -> List[Dict[str, Any]]:
        """Retrieve processing history joined with evidence metadata, filtered by workspace if requested."""
        try:
            conn = self.get_connection()
            if evidence_id:
                rows = conn.execute(
                    """SELECT ph.*, ei.name AS evidence_name, ei.file_type AS ev_file_type, ei.file_path AS ev_file_path
                       FROM processing_history ph
                       LEFT JOIN evidence_items ei
                         ON ph.case_id = ei.case_id AND ph.evidence_id = ei.evidence_id
                       WHERE ph.case_id = ? AND ph.evidence_id = ?
                       ORDER BY ph.timestamp DESC LIMIT ?""",
                    (case_id, evidence_id, limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    """SELECT ph.*, ei.name AS evidence_name, ei.file_type AS ev_file_type, ei.file_path AS ev_file_path
                       FROM processing_history ph
                       LEFT JOIN evidence_items ei
                         ON ph.case_id = ei.case_id AND ph.evidence_id = ei.evidence_id
                       WHERE ph.case_id = ?
                       ORDER BY ph.timestamp DESC LIMIT ?""",
                    (case_id, max(limit * 3, 100) if workspace_kind else limit),
                ).fetchall()
            items = [dict(r) for r in rows]
            kind = (workspace_kind or "").strip().lower()
            if kind in ("image", "pdf"):
                items = [
                    it for it in items
                    if matches_workspace_kind(it.get("ev_file_type", ""), it.get("ev_file_path", ""), kind)
                ][:limit]
            return items
        except Exception as e:
            logger.error(f"Error fetching processing history for {case_id}: {e}")
            return []

    def clear_recent_files(self) -> bool:
        """Clear all recent file entries."""
        try:
            with self._transaction() as conn:
                conn.execute("DELETE FROM recent_files")
            return True
        except Exception:
            return False

    # ── Workspace State ──────────────────────────────────────

    def save_workspace_state(self, key: str, value: Any) -> bool:
        """Save a workspace state key-value pair. Always JSON-serialized."""
        try:
            json_val = json.dumps(value)
            with self._transaction() as conn:
                conn.execute(
                    """INSERT INTO workspace_state (key, value)
                       VALUES (?, ?)
                       ON CONFLICT(key) DO UPDATE SET value = ?""",
                    (key, json_val, json_val)
                )
            return True
        except Exception as e:
            logger.error(f"Error saving workspace state '{key}': {e}")
            return False

    def load_workspace_state(self, key: str, default: Any = None) -> Any:
        """Load a workspace state value by key. Returns parsed JSON or default."""
        try:
            row = self.get_connection().execute(
                "SELECT value FROM workspace_state WHERE key = ?", (key,)
            ).fetchone()
            if row:
                try:
                    return json.loads(row[0])
                except (json.JSONDecodeError, TypeError):
                    return row[0]
            return default
        except Exception as e:
            logger.error(f"Error loading workspace state '{key}': {e}")
            return default

    def clear_workspace_state(self) -> bool:
        """Clear all workspace state."""
        try:
            with self._transaction() as conn:
                conn.execute("DELETE FROM workspace_state")
            return True
        except Exception:
            return False

    # ── Metadata Examination Operations ──────────────────────

    @staticmethod
    def _decode_metadata_row(row: sqlite3.Row) -> Dict[str, Any]:
        res = dict(row)
        for col, target, default in (
            ("flags_json", "flags", []),
            ("summary_json", "summary", {}),
            ("full_data_json", "full_data", {}),
            ("gps_json", "gps", {}),
            ("findings_json", "findings", []),
            ("engine_info_json", "engine_info", {}),
        ):
            try:
                res[target] = json.loads(res.get(col) or json.dumps(default))
            except Exception:
                res[target] = default
        return res

    def save_metadata_examination(self, exam_data: Dict[str, Any]) -> bool:
        """
        Save or update forensic metadata examination linked to case_id, evidence_id, and sha256.
        Prevents duplicate bloat rows during repeated runs while preserving history via case/processing logs.
        """
        try:
            now = datetime.now().isoformat()
            case_id = str(exam_data.get("case_id", "") or "")
            evidence_id = str(exam_data.get("evidence_id", "") or "")
            file_path = str(exam_data.get("file_path", "") or "")
            sha256 = str(exam_data.get("sha256", "") or "")
            full_data = exam_data.get("full_data", {}) or {}
            try:
                from services.forensic_metadata_service import _sanitize_for_json
                clean_full = _sanitize_for_json(full_data) if isinstance(full_data, dict) else full_data
            except Exception:
                clean_full = full_data

            schema_ver = int(
                exam_data.get("schema_version")
                or (clean_full.get("schema_version", 2) if isinstance(clean_full, dict) else 2)
            )
            gps_payload = (
                exam_data.get("gps")
                or (clean_full.get("gps", {}) if isinstance(clean_full, dict) else {})
            )
            findings_payload = (
                exam_data.get("findings")
                or (clean_full.get("findings", []) if isinstance(clean_full, dict) else [])
            )
            engine_payload = (
                exam_data.get("engine_info")
                or (clean_full.get("engine_info", {}) if isinstance(clean_full, dict) else {})
            )

            flags_json = json.dumps(exam_data.get("flags", []), default=str)
            summary_json = json.dumps(exam_data.get("summary", {}), default=str)
            full_json = json.dumps(clean_full, default=str)
            gps_json = json.dumps(gps_payload, default=str)
            findings_json = json.dumps(findings_payload, default=str)
            engine_json = json.dumps(engine_payload, default=str)

            with self._transaction() as conn:
                existing = None
                if evidence_id and sha256:
                    if case_id:
                        existing = conn.execute(
                            """SELECT id FROM metadata_examinations
                               WHERE evidence_id = ? AND sha256 = ? AND case_id = ?
                               ORDER BY id DESC LIMIT 1""",
                            (evidence_id, sha256, case_id),
                        ).fetchone()
                    else:
                        existing = conn.execute(
                            """SELECT id FROM metadata_examinations
                               WHERE evidence_id = ? AND sha256 = ?
                               ORDER BY id DESC LIMIT 1""",
                            (evidence_id, sha256),
                        ).fetchone()
                if existing:
                    conn.execute(
                        """UPDATE metadata_examinations
                           SET case_id = ?, file_path = ?, detected_format = ?, status = ?,
                               flags_json = ?, summary_json = ?, full_data_json = ?,
                               schema_version = ?, engine_info_json = ?, gps_json = ?,
                               findings_json = ?, examined_at = ?
                           WHERE id = ?""",
                        (
                            case_id, file_path,
                            exam_data.get("detected_format", ""),
                            exam_data.get("status", "EXAMINED"),
                            flags_json, summary_json, full_json,
                            schema_ver, engine_json, gps_json, findings_json,
                            now, existing["id"],
                        ),
                    )
                else:
                    conn.execute(
                        """INSERT INTO metadata_examinations
                           (case_id, evidence_id, file_path, sha256, detected_format,
                            status, flags_json, summary_json, full_data_json,
                            schema_version, engine_info_json, gps_json, findings_json, examined_at)
                           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                        (
                            case_id, evidence_id, file_path, sha256,
                            exam_data.get("detected_format", ""),
                            exam_data.get("status", "EXAMINED"),
                            flags_json, summary_json, full_json,
                            schema_ver, engine_json, gps_json, findings_json, now,
                        ),
                    )
            return True
        except Exception as e:
            logger.error(f"Error saving metadata examination: {e}")
            return False

    def get_cached_metadata_examination(
        self, evidence_id: str, sha256: str, min_schema_version: int = 2, case_id: str = ""
    ) -> Optional[Dict[str, Any]]:
        """
        Retrieve cached metadata strictly matching BOTH evidence_id AND original SHA-256
        (plus case_id when provided). Never matches by filename alone.
        """
        if not evidence_id or not sha256:
            return None
        try:
            conn = self.get_connection()
            if case_id:
                row = conn.execute(
                    """SELECT * FROM metadata_examinations
                       WHERE evidence_id = ? AND sha256 = ? AND case_id = ? AND COALESCE(schema_version, 1) >= ?
                       ORDER BY id DESC LIMIT 1""",
                    (evidence_id, sha256, case_id, min_schema_version),
                ).fetchone()
            else:
                row = conn.execute(
                    """SELECT * FROM metadata_examinations
                       WHERE evidence_id = ? AND sha256 = ? AND COALESCE(schema_version, 1) >= ?
                       ORDER BY id DESC LIMIT 1""",
                    (evidence_id, sha256, min_schema_version),
                ).fetchone()
            return self._decode_metadata_row(row) if row else None
        except Exception as e:
            logger.error(f"Error fetching cached metadata for {evidence_id}: {e}")
            return None

    def get_metadata_examination(self, evidence_id: str, case_id: str = "") -> Optional[Dict[str, Any]]:
        """Retrieve most recent metadata examination for an evidence item."""
        try:
            conn = self.get_connection()
            if case_id:
                row = conn.execute(
                    "SELECT * FROM metadata_examinations WHERE evidence_id = ? AND case_id = ? ORDER BY id DESC LIMIT 1",
                    (evidence_id, case_id)
                ).fetchone()
            else:
                row = conn.execute(
                    "SELECT * FROM metadata_examinations WHERE evidence_id = ? ORDER BY id DESC LIMIT 1",
                    (evidence_id,)
                ).fetchone()
            return self._decode_metadata_row(row) if row else None
        except Exception as e:
            logger.error(f"Error fetching metadata examination for {evidence_id}: {e}")
            return None

    def get_all_metadata_examinations_for_case(self, case_id: str) -> List[Dict[str, Any]]:
        """Retrieve latest metadata examinations per evidence item for a given case."""
        try:
            rows = self._conn.execute(
                "SELECT * FROM metadata_examinations WHERE case_id = ? ORDER BY id DESC",
                (case_id,)
            ).fetchall()
            results = []
            seen_ev = set()
            for row in rows:
                ev_id = str(row["evidence_id"] or "")
                if ev_id and ev_id in seen_ev:
                    continue
                if ev_id:
                    seen_ev.add(ev_id)
                results.append(self._decode_metadata_row(row))
            return results
        except Exception as e:
            logger.error(f"Error fetching case metadata examinations: {e}")
            return []

    # ── Histogram Analyses (Synchronized Multi-Key Persistence) ─

    def save_histogram_analysis(self, hist_data: Any) -> bool:
        """Persist computed HistogramData keyed by evidence, hash, representation, page, dpi, and ROI."""
        try:
            from services.histogram_service import serialize_histogram_data
            hist_json, stats_json = serialize_histogram_data(hist_data)
            now = datetime.now().isoformat()
            page_idx = max(0, int(getattr(hist_data, "page_num", 1)) - 1)
            run_id = getattr(hist_data, "analysis_run_id", "") or f"HIST-{now}"
            with self._transaction() as conn:
                conn.execute(
                    """INSERT INTO histogram_analyses
                       (analysis_run_id, case_id, evidence_id, file_path, sha256,
                        representation, source_label, page_number, dpi, roi_key,
                        bins, bit_depth, width, height, color_mode, total_pixels,
                        is_grayscale, histograms_json, stats_json, computed_at)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                       ON CONFLICT(analysis_run_id) DO UPDATE SET
                        histograms_json = excluded.histograms_json,
                        stats_json = excluded.stats_json,
                        computed_at = excluded.computed_at""",
                    (
                        run_id,
                        getattr(hist_data, "case_id", "") or "",
                        getattr(hist_data, "evidence_id", "") or "",
                        getattr(hist_data, "file_path", "") or "",
                        getattr(hist_data, "sha256", "") or "",
                        getattr(hist_data, "representation", "original") or "original",
                        getattr(hist_data, "source_label", "Original Evidence") or "Original Evidence",
                        page_idx,
                        int(getattr(hist_data, "render_dpi", 150)),
                        getattr(hist_data, "roi_key", "") or "",
                        int(getattr(hist_data, "bins", 256)),
                        int(getattr(hist_data, "bit_depth", 8)),
                        int(getattr(hist_data, "width", 0)),
                        int(getattr(hist_data, "height", 0)),
                        getattr(hist_data, "color_space", "RGB") or "RGB",
                        int(getattr(hist_data, "total_pixels", 0)),
                        1 if getattr(hist_data, "is_grayscale", False) else 0,
                        hist_json,
                        stats_json,
                        now,
                    ),
                )
            return True
        except Exception as e:
            logger.error(f"Error saving histogram analysis: {e}")
            return False

    def get_histogram_analysis(
        self,
        evidence_id: str = "",
        sha256: str = "",
        representation: str = "original",
        page_number: int = 0,
        dpi: int = 150,
        roi_key: str = "",
        case_id: str = "",
        file_path: str = "",
    ) -> Optional[Any]:
        """Retrieve the exact saved histogram matching evidence/hash/representation/page/dpi/roi."""
        try:
            from services.histogram_service import deserialize_histogram_data

            clauses = ["representation = ?", "page_number = ?", "dpi = ?", "roi_key = ?"]
            params: List[Any] = [
                representation or "original",
                int(page_number),
                int(dpi),
                roi_key or "",
            ]
            if evidence_id:
                clauses.append("evidence_id = ?")
                params.append(evidence_id)
            if sha256:
                clauses.append("sha256 = ?")
                params.append(sha256)
            if case_id:
                clauses.append("case_id = ?")
                params.append(case_id)
            if not evidence_id and file_path:
                clauses.append("file_path = ?")
                params.append(file_path)

            if not evidence_id and not sha256 and not file_path:
                return None

            sql = f"SELECT * FROM histogram_analyses WHERE {' AND '.join(clauses)} ORDER BY id DESC LIMIT 1"
            row = self._conn.execute(sql, tuple(params)).fetchone()
            if not row:
                return None
            return deserialize_histogram_data(dict(row))
        except Exception as e:
            logger.error(f"Error fetching histogram analysis: {e}")
            return None

    def get_histogram_history_for_evidence(self, evidence_id: str, case_id: str = "") -> List[Dict[str, Any]]:
        """List saved histogram analysis summaries for an evidence item."""
        try:
            if case_id:
                rows = self._conn.execute(
                    """SELECT analysis_run_id, case_id, evidence_id, file_path, sha256,
                              representation, source_label, page_number, dpi, roi_key,
                              bins, bit_depth, width, height, color_mode, total_pixels,
                              is_grayscale, stats_json, computed_at
                       FROM histogram_analyses
                       WHERE evidence_id = ? AND case_id = ?
                       ORDER BY id DESC LIMIT 30""",
                    (evidence_id, case_id),
                ).fetchall()
            else:
                rows = self._conn.execute(
                    """SELECT analysis_run_id, case_id, evidence_id, file_path, sha256,
                              representation, source_label, page_number, dpi, roi_key,
                              bins, bit_depth, width, height, color_mode, total_pixels,
                              is_grayscale, stats_json, computed_at
                       FROM histogram_analyses
                       WHERE evidence_id = ?
                       ORDER BY id DESC LIMIT 30""",
                    (evidence_id,),
                ).fetchall()
            out = []
            for r in rows:
                item = dict(r)
                try:
                    item["stats_payload"] = json.loads(item.get("stats_json") or "{}")
                except Exception:
                    item["stats_payload"] = {}
                out.append(item)
            return out
        except Exception as e:
            logger.error(f"Error fetching histogram history for {evidence_id}: {e}")
            return []

    # ── Copy-Move Forgery Detection Persistence ─────────────

    def save_copy_move_analysis(self, record: Dict[str, Any]) -> bool:
        """Persist a completed or failed Copy-Move SIFT run atomically without duplicating identical runs."""
        run_id = str(record.get("analysis_run_id") or "").strip()
        if not run_id:
            return False
        try:
            case_id = str(record.get("case_id") or "")
            evidence_id = str(record.get("evidence_id") or "")
            cfg_json = json.dumps(record.get("config") or {}, ensure_ascii=False)
            tf_json = json.dumps(record.get("transform_params") or {}, ensure_ascii=False)
            analyzed_at = str(record.get("analyzed_at") or datetime.now().isoformat())

            with self._transaction() as conn:
                existing = conn.execute(
                    "SELECT id FROM copy_move_analyses WHERE analysis_run_id = ?",
                    (run_id,),
                ).fetchone()
                if existing:
                    return True

                conn.execute(
                    """INSERT INTO copy_move_analyses (
                           analysis_run_id, case_id, evidence_id, evidence_sha256,
                           evidence_type, file_path, page_number, extracted_image_id,
                           technique, algorithm_version, config_json,
                           keypoint_count, initial_match_count, filtered_match_count,
                           verified_inlier_count, candidate_region_count,
                           transform_summary, transform_json, localization_artifact_path,
                           processing_time_sec, status, summary_text, error_message, analyzed_at
                       ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (
                        run_id,
                        case_id,
                        evidence_id,
                        str(record.get("evidence_sha256") or ""),
                        str(record.get("evidence_type") or "Image"),
                        str(record.get("file_path") or ""),
                        int(record.get("page_number") or 0),
                        str(record.get("extracted_image_id") or ""),
                        str(record.get("technique") or "SIFT"),
                        str(record.get("algorithm_version") or "SIFT-CMFD-1.0.0"),
                        cfg_json,
                        int(record.get("keypoint_count") or 0),
                        int(record.get("initial_match_count") or 0),
                        int(record.get("filtered_match_count") or 0),
                        int(record.get("verified_inlier_count") or 0),
                        int(record.get("candidate_region_count") or 0),
                        str(record.get("transform_summary") or "Unavailable"),
                        tf_json,
                        str(record.get("localization_artifact_path") or ""),
                        float(record.get("processing_time_sec") or 0.0),
                        str(record.get("status") or ""),
                        str(record.get("summary_text") or ""),
                        str(record.get("error_message") or ""),
                        analyzed_at,
                    ),
                )
            return True
        except Exception as e:
            logger.error(f"Error saving copy-move analysis {run_id}: {e}")
            return False

    def get_copy_move_analyses_for_evidence(
        self,
        evidence_id: str,
        case_id: str = "",
        page_number: Optional[int] = None,
        limit: int = 30,
    ) -> List[Dict[str, Any]]:
        """Retrieve persisted Copy-Move SIFT runs strictly for an evidence item (and optional PDF page)."""
        try:
            clauses = ["evidence_id = ?"]
            params: List[Any] = [evidence_id]
            if case_id:
                clauses.append("case_id = ?")
                params.append(case_id)
            if page_number is not None:
                clauses.append("page_number = ?")
                params.append(int(page_number))
            sql = (
                f"SELECT * FROM copy_move_analyses WHERE {' AND '.join(clauses)} "
                f"ORDER BY id DESC LIMIT ?"
            )
            params.append(int(limit))
            rows = self.get_connection().execute(sql, tuple(params)).fetchall()
            out = []
            for r in rows:
                d = dict(r)
                try:
                    d["config"] = json.loads(d.get("config_json") or "{}")
                except Exception:
                    d["config"] = {}
                try:
                    d["transform_params"] = json.loads(d.get("transform_json") or "{}")
                except Exception:
                    d["transform_params"] = {}
                out.append(d)
            return out
        except Exception as e:
            logger.error(f"Error fetching copy-move analyses for {evidence_id}: {e}")
            return []

    def get_latest_copy_move_analysis(
        self,
        evidence_id: str,
        case_id: str = "",
        page_number: Optional[int] = None,
    ) -> Optional[Dict[str, Any]]:
        rows = self.get_copy_move_analyses_for_evidence(
            evidence_id, case_id=case_id, page_number=page_number, limit=1
        )
        return rows[0] if rows else None

    # ── Dashboard Helpers & Integrity / Backup ───────────────

    def get_dashboard_evidence_rows(self, workspace_kind: str = "") -> List[Dict[str, Any]]:
        """Retrieve evidence summary rows for the Dashboard recent evidence table."""
        try:
            rows = self.get_connection().execute(
                "SELECT file_path, file_type, status, file_size, page_count, sha256 FROM evidence_items ORDER BY created_at DESC"
            ).fetchall()
            items = [dict(r) for r in rows]
            if (workspace_kind or "").strip().lower() in ("image", "pdf"):
                return [
                    r for r in items
                    if matches_workspace_kind(r.get("file_type", ""), r.get("file_path", ""), workspace_kind)
                ]
            return items
        except Exception as e:
            logger.error(f"Error fetching dashboard evidence rows: {e}")
            return []

    def get_dashboard_metadata_flags(self) -> List[Dict[str, Any]]:
        """Retrieve metadata flags summary rows for the Dashboard recent evidence table."""
        try:
            rows = self.get_connection().execute(
                "SELECT file_path, flags_json FROM metadata_examinations ORDER BY examined_at DESC"
            ).fetchall()
            return [dict(r) for r in rows]
        except Exception as e:
            logger.error(f"Error fetching dashboard metadata flags: {e}")
            return []

    def check_integrity(self) -> Tuple[bool, str]:
        """Run SQLite PRAGMA integrity_check on the current database."""
        try:
            row = self.get_connection().execute("PRAGMA integrity_check").fetchone()
            msg = str(row[0]) if row else "unknown"
            return (msg.lower() == "ok"), msg
        except Exception as e:
            return False, str(e)

    def backup_to(self, dest_path: str) -> bool:
        """Create a consistent online backup of the database using SQLite backup API."""
        try:
            dest_abs = os.path.abspath(dest_path)
            os.makedirs(os.path.dirname(dest_abs), exist_ok=True)
            with self._write_lock:
                src = self.get_connection()
                dst = sqlite3.connect(dest_abs, check_same_thread=True, timeout=15.0)
                try:
                    src.backup(dst)
                    dst.commit()
                finally:
                    dst.close()
            return True
        except Exception as e:
            logger.error(f"Database backup failed: {e}")
            return False

    def restore_from(self, src_path: str) -> bool:
        """Restore database contents safely from a backup file inside write lock."""
        try:
            src_abs = os.path.abspath(src_path)
            if not os.path.isfile(src_abs):
                return False
            with self._write_lock:
                dst = self.get_connection()
                src = sqlite3.connect(src_abs, check_same_thread=True, timeout=15.0)
                try:
                    src.backup(dst)
                    dst.commit()
                finally:
                    src.close()
            return True
        except Exception as e:
            logger.error(f"Database restore failed: {e}")
            return False

    # ── Cleanup ───────────────────────────────────────────────

    def close(self):
        """Close all tracked thread-local database connections cleanly and reset singleton."""
        global _instance
        self.begin_shutdown()
        with self._conn_lock:
            self._closed = True
            conns = list(self._connections.values())
            self._connections.clear()
            if getattr(self._local, "conn", None) is not None:
                self._local.conn = None
        for conn in conns:
            try:
                if conn.in_transaction:
                    conn.rollback()
                conn.close()
            except Exception as exc:
                logger.debug(f"DB connection close notice: {exc}")
        with _db_singleton_lock:
            if _instance is self:
                _instance = None
        logger.info("Database connection(s) closed.")


# ── Module-level singleton ───────────────────────────────────

_db_singleton_lock = threading.RLock()
_instance: Optional[DatabaseService] = None


def get_db() -> DatabaseService:
    """Get the global thread-safe DatabaseService singleton."""
    global _instance
    with _db_singleton_lock:
        if _instance is None or _instance._closed:
            _instance = DatabaseService(_resolve_db_path())
        return _instance
