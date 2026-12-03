"""Resolve session CSV/JSON on disk (recorded raw vs bundled reference library)."""

from __future__ import annotations

from pathlib import Path

from backend.app.config import RAW_DIR, REFERENCE_DIR


def session_csv_path(session_id: str) -> Path:
    ref = REFERENCE_DIR / f"{session_id}.csv"
    if ref.is_file():
        return ref
    return RAW_DIR / f"{session_id}.csv"


def session_meta_path(session_id: str) -> Path:
    ref = REFERENCE_DIR / f"{session_id}.json"
    if ref.is_file():
        return ref
    return RAW_DIR / f"{session_id}.json"


def session_exists(session_id: str) -> bool:
    return session_csv_path(session_id).is_file()