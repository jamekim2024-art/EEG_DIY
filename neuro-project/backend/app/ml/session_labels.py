"""Summarize labels inside recorded session CSVs."""

from __future__ import annotations

import csv
from pathlib import Path
from typing import Dict, List

from backend.app.config import RAW_DIR
from backend.app.logging_setup import get_logger

log = get_logger(__name__)
from backend.app.ml.schemas import CLASS_LABELS


def summarize_session_labels(session_id: str) -> Dict[str, int]:
    path = RAW_DIR / f"{session_id}.csv"
    counts: Dict[str, int] = {c: 0 for c in CLASS_LABELS}
    if not path.exists():
        return counts
    try:
        with open(path, newline="", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            for row in reader:
                lb = (row.get("stimulus_label") or "").strip()
                if lb in counts:
                    counts[lb] += 1
    except (OSError, csv.Error, ValueError, KeyError):
        log.warning("Could not count labels in %s", path.name, exc_info=True)
    return counts


def _meta_for_session(session_id: str) -> dict:
    import json

    csv_path = RAW_DIR / f"{session_id}.csv"
    meta_path = RAW_DIR / f"{session_id}.json"
    if not csv_path.exists():
        raise FileNotFoundError(f"Session not found: {session_id}")
    if meta_path.exists():
        try:
            raw = meta_path.read_text(encoding="utf-8").strip()
            meta = json.loads(raw) if raw else {}
        except (OSError, json.JSONDecodeError, ValueError):
            meta = {}
        if not meta:
            sample_count = max(0, sum(1 for _ in open(csv_path, encoding="utf-8")) - 1)
            meta = {
                "session_id": session_id,
                "participant_alias": "anonymous",
                "sample_count": sample_count,
                "experiment_protocol": "manual",
                "notes": "metadata file empty or invalid",
            }
    else:
        sample_count = max(0, sum(1 for _ in open(csv_path, encoding="utf-8")) - 1)
        meta = {
            "session_id": session_id,
            "participant_alias": "anonymous",
            "sample_count": sample_count,
            "experiment_protocol": "manual",
            "notes": "",
        }
    rate = float(meta.get("sampling_rate", 500))
    n = int(meta.get("sample_count", 0) or 0)
    if n <= 0:
        n = max(0, sum(1 for _ in open(csv_path, encoding="utf-8")) - 1)
        meta["sample_count"] = n
    meta["duration_seconds"] = round(n / rate, 2) if rate > 0 else 0.0
    return meta


def session_training_row(session_id: str) -> dict:
    meta = _meta_for_session(session_id)
    labels = summarize_session_labels(session_id)
    labeled_rows = sum(labels.values())
    return {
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
    }


def list_sessions_for_training() -> List[dict]:
    from backend.app.storage.recordings import RecordingStore

    out: List[dict] = []
    for meta in RecordingStore().list_sessions():
        sid = str(meta.get("session_id", ""))
        if not sid:
            continue
        csv_path = RAW_DIR / f"{sid}.csv"
        if not csv_path.exists():
            continue
        try:
            out.append(session_training_row(sid))
        except FileNotFoundError:
            continue
    return out