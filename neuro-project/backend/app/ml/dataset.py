"""Dataset loading for ML."""

from __future__ import annotations

import csv
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import numpy as np

from backend.app.config import RAW_DIR, config
from backend.app.ml.schemas import CLASS_LABELS, FEATURE_COLUMNS
from backend.app.signal_processing.features import extract_features, window_sample_count


def load_session_windows(
    path: Path,
    label: Optional[str],
    session_id: str,
    trial_id: str,
    label_from_column: bool = False,
) -> List[Dict]:
    voltages: List[float] = []
    labels: List[str] = []
    with open(path, newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            voltages.append(float(row["voltage"]))
            if label_from_column:
                labels.append((row.get("stimulus_label") or "").strip())
            else:
                labels.append(label or "")
    x = np.array(voltages, dtype=float)
    win = window_sample_count()
    step = max(1, win // 2)
    rows: List[Dict] = []
    for start in range(0, max(0, len(x) - win + 1), step):
        chunk = x[start : start + win]
        feats = extract_features(chunk, realtime=False)
        if not feats:
            continue
        row_label = labels[start + win // 2] if label_from_column else (label or "")
        if label_from_column and row_label not in CLASS_LABELS:
            continue
        if not label_from_column and not row_label:
            continue
        rec = {k: feats.get(k, 0.0) for k in FEATURE_COLUMNS}
        rec["label"] = row_label
        rec["session_id"] = session_id
        rec["trial_id"] = trial_id
        rows.append(rec)
    return rows


def build_recorded_dataset(
    min_windows_per_class: int = 3,
    session_ids: Optional[List[str]] = None,
    session_labels: Optional[Dict[str, str]] = None,
) -> Tuple[Optional[np.ndarray], Optional[np.ndarray], Optional[np.ndarray], str]:
    """Load labeled windows from data/raw CSVs. Returns None triple if insufficient data."""
    session_labels = session_labels or {}
    rows: List[Dict] = []
    if session_ids:
        targets = [sid for sid in session_ids if (RAW_DIR / f"{sid}.csv").exists()]
    else:
        targets = [p.stem for p in sorted(RAW_DIR.glob("*.json")) if (RAW_DIR / f"{p.stem}.csv").exists()]
    for session_id in targets:
        csv_path = RAW_DIR / f"{session_id}.csv"
        fallback_label = session_labels.get(session_id)
        try:
            if fallback_label and fallback_label in CLASS_LABELS:
                part = load_session_windows(
                    csv_path,
                    label=fallback_label,
                    session_id=session_id,
                    trial_id=session_id,
                    label_from_column=False,
                )
            else:
                part = load_session_windows(
                    csv_path,
                    label=None,
                    session_id=session_id,
                    trial_id=session_id,
                    label_from_column=True,
                )
        except (OSError, csv.Error, ValueError, KeyError):
            continue
        rows.extend(part)
    if not rows:
        return None, None, None, "no_sessions"
    by_class: Dict[str, int] = {}
    for r in rows:
        by_class[r["label"]] = by_class.get(r["label"], 0) + 1
    classes_ok = [c for c, n in by_class.items() if n >= min_windows_per_class]
    if len(classes_ok) < 2:
        return None, None, None, "insufficient_labels"
    filtered = [r for r in rows if r["label"] in classes_ok]
    X = np.array([[r[k] for k in FEATURE_COLUMNS] for r in filtered], dtype=float)
    y = np.array([r["label"] for r in filtered])
    groups = np.array([r["session_id"] for r in filtered])
    return X, y, groups, "recordings"


def build_synthetic_dataset() -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Build dataset from synthetic sine generators for bootstrap training."""
    from backend.app.acquisition.demo_source import DemoSyntheticSource

    rows: List[Dict] = []
    mapping = {
        "alpha": "EYES_CLOSED",
        "beta": "EYES_OPEN",
        "noise": "REST",
        "blink": "BLINK",
    }
    for mode, label in mapping.items():
        src = DemoSyntheticSource(mode=mode)
        src.start()
        import time

        capture_s = max(8.0, config.band_analysis_seconds + 2.0)
        time.sleep(capture_s)
        x = src.buffer.get_voltage_array(capture_s)
        src.stop()
        win = window_sample_count()
        step = max(1, win // 2)
        for start in range(0, max(0, len(x) - win + 1), step):
            chunk = x[start : start + win]
            feats = extract_features(chunk, realtime=False)
            if not feats:
                continue
            rec = {k: feats.get(k, 0.0) for k in FEATURE_COLUMNS}
            rec["label"] = label
            rec["session_id"] = f"sim_{mode}"
            rec["trial_id"] = f"sim_{mode}_{start}"
            rows.append(rec)

    X = np.array([[r[k] for k in FEATURE_COLUMNS] for r in rows], dtype=float)
    y = np.array([r["label"] for r in rows])
    groups = np.array([r["trial_id"] for r in rows])
    return X, y, groups