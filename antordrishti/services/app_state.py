"""
Antordrishti — Shared Application State
Central current case/evidence/document context for all workspaces.
"""

import os
from dataclasses import dataclass
from typing import Optional, Dict, Tuple

from PyQt5.QtCore import QObject, pyqtSignal

from models.case_model import CaseModel
from models.document_model import DocumentModel
from models.evidence_model import EvidenceModel


@dataclass
class CurrentDocumentContext:
    """The active forensic context shared by viewer, OCR, metadata, and tools."""

    case: Optional[CaseModel] = None
    evidence: Optional[EvidenceModel] = None
    document: Optional[DocumentModel] = None
    current_page: int = 1
    generation: int = 0
    workspace_kind: str = ""

    @property
    def has_document(self) -> bool:
        return self.document is not None and bool(self.document.file_path)


class ApplicationState(QObject):
    """QObject-backed authoritative singleton state manager with update signals."""

    context_changed = pyqtSignal(object)
    document_cleared = pyqtSignal()
    page_changed = pyqtSignal(int)

    def __init__(self):
        super().__init__()
        self._generation = 0
        self._active_workspace_kind = ""
        self._context = CurrentDocumentContext(generation=0)
        self._workspace_contexts: Dict[str, CurrentDocumentContext] = {}
        self._hash_cache: Dict[Tuple[str, int, int], Tuple[str, str]] = {}

    @property
    def active_workspace_kind(self) -> str:
        return self._active_workspace_kind

    @property
    def context(self) -> CurrentDocumentContext:
        return self._context

    @property
    def generation(self) -> int:
        return self._generation

    @staticmethod
    def _detect_workspace_kind(document: Optional[DocumentModel]) -> str:
        if not document:
            return ""
        ftype = (getattr(document, "file_type", "") or "").upper()
        fpath = (getattr(document, "file_path", "") or "").lower()
        if ftype == "PDF" or fpath.endswith(".pdf"):
            return "pdf"
        return "image"

    def get_cached_hashes(self, file_path: str, force_rehash: bool = False) -> Tuple[str, str]:
        """Compute or return SHA-256 and MD5 digests keyed by canonical path, size, and mtime_ns."""
        if not file_path or not os.path.isfile(file_path):
            return "", ""
        norm_p = os.path.normcase(os.path.abspath(file_path))
        try:
            st = os.stat(norm_p)
            key = (norm_p, int(st.st_size), int(st.st_mtime_ns))
        except OSError:
            return "", ""

        if not force_rehash and key in self._hash_cache:
            cached = self._hash_cache[key]
            if cached[0]:
                return cached

        from services.hash_service import calculate_hashes
        sha256, md5 = calculate_hashes(file_path)
        if sha256:
            # Prune older cached entries for the same path
            stale = [k for k in self._hash_cache if k[0] == norm_p and k != key]
            for k in stale:
                self._hash_cache.pop(k, None)
            self._hash_cache[key] = (sha256, md5)
        return sha256, md5

    def invalidate_hash_cache(self, file_path: str = "") -> None:
        if not file_path:
            self._hash_cache.clear()
            return
        norm_p = os.path.normcase(os.path.abspath(file_path))
        for k in [k for k in self._hash_cache if k[0] == norm_p]:
            self._hash_cache.pop(k, None)

    def get_workspace_context(self, kind: str) -> Optional[CurrentDocumentContext]:
        """Return retained context for 'image' or 'pdf' workspace without altering active context."""
        ctx = self._workspace_contexts.get((kind or "").lower())
        if ctx and self._context.case and ctx.case and ctx.case.case_id != self._context.case.case_id:
            return None
        return ctx

    def activate_workspace(self, kind: str) -> CurrentDocumentContext:
        """Switch active view context to retained 'image' or 'pdf' context without clobbering the other."""
        kind = (kind or "").strip().lower()
        self._active_workspace_kind = kind
        self._generation += 1
        retained = self.get_workspace_context(kind) if kind in ("image", "pdf") else None
        if retained is not None and retained.document is not None:
            self._context = CurrentDocumentContext(
                case=retained.case or self._context.case,
                evidence=retained.evidence,
                document=retained.document,
                current_page=retained.current_page,
                generation=self._generation,
                workspace_kind=kind,
            )
            self._workspace_contexts[kind] = self._context
        else:
            self._context = CurrentDocumentContext(
                case=self._context.case,
                evidence=None,
                document=None,
                current_page=1,
                generation=self._generation,
                workspace_kind=kind,
            )
        self.context_changed.emit(self._context)
        return self._context

    def set_current_context(
        self,
        case: Optional[CaseModel],
        evidence: Optional[EvidenceModel],
        document: Optional[DocumentModel],
        current_page: int = 1,
    ) -> None:
        self._generation += 1
        kind = self._detect_workspace_kind(document) or self._active_workspace_kind
        self._context = CurrentDocumentContext(
            case=case,
            evidence=evidence,
            document=document,
            current_page=max(1, int(current_page or 1)),
            generation=self._generation,
            workspace_kind=kind,
        )
        if kind in ("image", "pdf") and document:
            self._active_workspace_kind = kind
            self._workspace_contexts[kind] = self._context
        self.context_changed.emit(self._context)

    def set_case(self, case: Optional[CaseModel], keep_evidence: bool = False) -> None:
        self._generation += 1
        evidence = self._context.evidence if keep_evidence else None
        document = self._context.document if keep_evidence else None
        if not keep_evidence:
            self._workspace_contexts.clear()
        kind = self._detect_workspace_kind(document)
        self._context = CurrentDocumentContext(
            case=case,
            evidence=evidence,
            document=document,
            current_page=self._context.current_page if keep_evidence else 1,
            generation=self._generation,
            workspace_kind=kind,
        )
        self.context_changed.emit(self._context)

    def set_current_page(self, page_number: int) -> None:
        if self._context.current_page != page_number:
            self._context.current_page = page_number
            if self._context.workspace_kind and self._context.workspace_kind in self._workspace_contexts:
                self._workspace_contexts[self._context.workspace_kind].current_page = page_number
            self.page_changed.emit(page_number)

    def clear_document(self, keep_case: bool = True, workspace_kind: str = "") -> None:
        self._generation += 1
        case = self._context.case if keep_case else None
        kind = (workspace_kind or "").strip().lower()
        if kind:
            self._workspace_contexts.pop(kind, None)
        else:
            self._workspace_contexts.clear()
        self._context = CurrentDocumentContext(
            case=case,
            current_page=1,
            generation=self._generation,
            workspace_kind=kind or self._active_workspace_kind,
        )
        self.document_cleared.emit()
        self.context_changed.emit(self._context)


_app_state: Optional[ApplicationState] = None


def get_app_state() -> ApplicationState:
    """Return the shared application state singleton."""
    global _app_state
    if _app_state is None:
        _app_state = ApplicationState()
    return _app_state
