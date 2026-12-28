"""Summarize labels inside recorded session CSVs."""

from __future__ import annotations

import csv
import json
import sys
from pathlib import Path
from typing import Dict, List, Tuple

from backend.app.config import RAW_DIR
from backend.app.storage.session_paths import session_csv_path, session_meta_path
from backend.app.logging_setup import get_logger

log = get_logger(__name__)
from backend.app.ml.schemas import CLASS_LABELS

try:  # corrupted / wide CSV rows must not break dataset pages
    csv.field_size_limit(min(sys.maxsize, 2**31 - 1))
except OverflowError:  # pragma: no cover
    pass

_LABEL_CACHE: Dict[str, Tuple[float, int, Dict[str, int]]] = {}


def _fast_line_count(path: Path) -> int:
    try:
        with open(path, "rb") as f:
            return max(0, sum(1 for _ in f) - 1)
    except OSError:
        return 0


def summarize_session_labels(session_id: str) -> Dict[str, int]:
    path = session_csv_path(session_id)
    counts: Dict[str, int] = {c: 0 for c in CLASS_LABELS}
    if not path.exists():
        return counts
    try:
        st = path.stat()
        cached = _LABEL_CACHE.get(session_id)
        if cached and cached[0] == st.st_mtime and cached[1] == st.st_size:
            return dict(cached[2])
    except OSError:
        st = None
    try:
        with open(path, newline="", encoding="utf-8", errors="replace") as f:
            reader = csv.DictReader(line.replace("\0", "") for line in f)
            for row in reader:
                lb = (row.get("stimulus_label") or row.get("label") or "").strip()
                if lb in counts:
                    counts[lb] += 1
    except (OSError, csv.Error, ValueError, KeyError):
        log.warning("Could not count labels in %s", path.name)
        return counts
    if st is not None:
        _LABEL_CACHE[session_id] = (st.st_mtime, st.st_size, dict(counts))
    return counts


def _meta_for_session(session_id: str) -> dict:
    csv_path = session_csv_path(session_id)
    meta_path = session_meta_path(session_id)
    if not csv_path.exists():
        raise FileNotFoundError(f"Session not found: {session_id}")
    meta: dict = {}
    if meta_path.exists():
        try:
            raw = meta_path.read_text(encoding="utf-8").strip()
            meta = json.loads(raw) if raw else {}
        except (OSError, json.JSONDecodeError, ValueError):
            meta = {}
    sample_count = int(meta.get("sample_count") or 0)
    if sample_count <= 0:
        try:
            sample_count = max(0, csv_path.stat().st_size // 64)
        except OSError:
            sample_count = 0
        meta["sample_count"] = sample_count
    if not meta:
        meta = {
            "session_id": session_id,
            "participant_alias": "anonymous",
            "sample_count": sample_count,
            "experiment_protocol": "manual",
            "notes": "metadata file empty or invalid",
        }
    meta.setdefault("session_id", session_id)
    meta.setdefault("participant_alias", "anonymous")
    meta.setdefault("experiment_protocol", "manual")
    meta.setdefault("notes", "")
    rate = float(meta.get("sampling_rate") or 500)
    meta["duration_seconds"] = round(sample_count / rate, 2) if rate > 0 else 0.0
    return meta


def session_training_row(session_id: str, scan_labels: bool = False) -> dict:
    meta = _meta_for_session(session_id)
    stored = meta.get("label_counts")
    if isinstance(stored, dict) and stored:
        labels = {c: int(stored.get(c) or 0) for c in CLASS_LABELS}
        labeled_rows: int | None = sum(labels.values())
    elif scan_labels:
        labels = summarize_session_labels(session_id)
        labeled_rows = sum(labels.values())
    else:
        labels = {c: 0 for c in CLASS_LABELS}
        labeled_rows = None
    row = {
        "session_id": session_id,
        "participant_alias": meta.get("participant_alias", "anonymous"),
        "sample_count": meta.get("sample_count", 0),
        "started_at": meta.get("started_at"),
        "ended_at": meta.get("ended_at"),
        "experiment_protocol": meta.get("experiment_protocol", "manual"),
        "notes": meta.get("notes", ""),
        "sampling_rate": meta.get("sampling_rate", 500),
        "duration_seconds": meta.get("duration_seconds"),
        "label_counts": labels,
        "labeled_rows": labeled_rows,
        "signal_source": meta.get("signal_source", "unknown"),
        "firmware_mode": meta.get("firmware_mode", "unknown"),
        "measured_sample_rate_hz": meta.get("measured_sample_rate_hz"),
        "test_mode": meta.get("test_mode"),
        "periods": meta.get("periods", []),
        "warnings": meta.get("warnings", []),
    }
    if meta.get("is_reference"):
        row["is_reference"] = True
        row["reference_category"] = meta.get("reference_category", "")
        row["reference_title"] = meta.get("reference_title", meta.get("participant_alias", ""))
    return row


def list_sessions_for_training() -> List[dict]:
    from backend.app.ml.reference_cases import list_reference_training_rows, schedule_reference_cases
    from backend.app.storage.recordings import RecordingStore

    schedule_reference_cases()
    out: List[dict] = list_reference_training_rows()
    ref_ids = {row["session_id"] for row in out}
    for meta in RecordingStore().list_sessions():
        sid = str(meta.get("session_id", ""))
        if not sid or sid in ref_ids:
            continue
        if not session_csv_path(sid).exists():
            continue
        try:
            out.append(session_training_row(sid))
        except FileNotFoundError:
            continue
    return out