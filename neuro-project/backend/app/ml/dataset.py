"""Dataset building for the state classifier.

Recordings are split into *segments*: contiguous runs of samples that share one
label and one trial id, with lead-off samples removed. Windows are cut only
inside a segment, so no window mixes two states (the old centre-sample labelling
mislabelled most windows near phase changes and produced almost no BLINK
windows). Each window's group is its trial (or segment), so cross-validation
works even with a single guided session.

Per-session features are cached on disk keyed by file size/mtime and the
feature schema, so retraining after a new recording only processes that file.
"""

from __future__ import annotations

import csv
import hashlib
import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import numpy as np

from backend.app.acquisition.signal_source import ADS1015, UNKNOWN
from backend.app.config import PROCESSED_DIR, RAW_DIR, config
from backend.app.storage.session_paths import session_csv_path, session_meta_path
from backend.app.logging_setup import get_logger
from backend.app.ml.schemas import CLASS_LABELS, FEATURE_COLUMNS, FEATURE_SCHEMA_VERSION
from backend.app.signal_processing.features import (
    extract_features,
    window_sample_count,
    window_step_count,
)

log = get_logger(__name__)

CACHE_DIR = PROCESSED_DIR / "feature_cache"
CLIP_LOW_V = 0.02
CLIP_HIGH_V = 3.25
# Unlabeled-with-fallback sessions are cut into pseudo-trials of this length so
# CV still has groups to hold out.
FALLBACK_GROUP_SECONDS = 10.0

try:  # long garbage lines in a corrupted CSV must not abort training
    csv.field_size_limit(min(sys.maxsize, 2**31 - 1))
except OverflowError:  # pragma: no cover
    pass


@dataclass
class SessionWindows:
    X: np.ndarray  # (n, n_features)
    y: np.ndarray  # (n,) labels
    groups: np.ndarray  # (n,) "session:trial"


def _session_rate(session_id: str) -> float:
    meta = session_meta_path(session_id)
    try:
        fs = float(json.loads(meta.read_text(encoding="utf-8")).get("sampling_rate") or 0)
        if fs > 1.0:
            return fs
    except (OSError, ValueError, TypeError):
        pass
    return float(config.sampling_rate)


def _read_session(path: Path) -> Tuple[np.ndarray, List[str], List[str], np.ndarray]:
    volts: List[float] = []
    labels: List[str] = []
    trials: List[str] = []
    lead: List[bool] = []
    with open(path, newline="", encoding="utf-8", errors="replace") as f:
        reader = csv.DictReader(line.replace("\0", "") for line in f)
        for row in reader:
            try:
                v = float(row["voltage"])
            except (KeyError, TypeError, ValueError):
                continue
            volts.append(v)
            labels.append((row.get("stimulus_label") or row.get("label") or "").strip())
            trials.append((row.get("trial_id") or "").strip())
            lead.append(str(row.get("lead_off") or "0").strip() in ("1", "True", "true"))
    return np.asarray(volts, dtype=float), labels, trials, np.asarray(lead, dtype=bool)


def _segments(labels: List[str], trials: List[str], lead_off: np.ndarray) -> List[Tuple[int, int, str, str]]:
    """(start, end, label, trial) runs of constant label+trial without lead-off."""
    out: List[Tuple[int, int, str, str]] = []
    n = len(labels)
    i = 0
    while i < n:
        if lead_off[i]:
            i += 1
            continue
        j = i + 1
        while j < n and not lead_off[j] and labels[j] == labels[i] and trials[j] == trials[i]:
            j += 1
        out.append((i, j, labels[i], trials[i]))
        i = j
    return out


def extract_session_windows(
    path: Path,
    session_id: str,
    fallback_label: Optional[str] = None,
    fs: Optional[float] = None,
) -> SessionWindows:
    fs = fs or _session_rate(session_id)
    x, labels, trials, lead_off = _read_session(path)
    if fallback_label:
        labels = [fallback_label] * len(labels)
        block = max(1, int(FALLBACK_GROUP_SECONDS * fs))
        trials = [f"blk{i // block}" for i in range(len(labels))]

    win = window_sample_count(fs)
    step = window_step_count(fs)
    trim = int(config.ml_trim_seconds * fs)
    feats_rows: List[List[float]] = []
    ys: List[str] = []
    gs: List[str] = []
    for seg_idx, (s, e, label, trial) in enumerate(_segments(labels, trials, lead_off)):
        if label not in CLASS_LABELS:
            continue
        # Skip reaction time at segment start when the segment is long enough.
        if (e - s) - trim >= win:
            s += trim
        group = f"{session_id}:{trial or f'seg{seg_idx}'}"
        for start in range(s, e - win + 1, step):
            chunk = x[start : start + win]
            clipped = np.mean((chunk <= CLIP_LOW_V) | (chunk >= CLIP_HIGH_V))
            if clipped > 0.01:
                continue
            f = extract_features(chunk, fs=fs)
            if not f:
                continue
            feats_rows.append([f[k] for k in FEATURE_COLUMNS])
            ys.append(label)
            gs.append(group)
    X = np.asarray(feats_rows, dtype=float).reshape(-1, len(FEATURE_COLUMNS))
    return SessionWindows(X, np.asarray(ys, dtype=object), np.asarray(gs, dtype=object))


def _cache_key(path: Path, fallback_label: Optional[str]) -> str:
    st = path.stat()
    raw = json.dumps(
        [
            st.st_size,
            int(st.st_mtime),
            FEATURE_SCHEMA_VERSION,
            FEATURE_COLUMNS,
            fallback_label or "",
            config.ml_window_seconds,
            config.ml_window_step_seconds,
            config.ml_trim_seconds,
            config.mains_frequency,
        ]
    )
    return hashlib.sha1(raw.encode()).hexdigest()[:16]


def load_session_windows_cached(session_id: str, fallback_label: Optional[str] = None) -> SessionWindows:
    path = session_csv_path(session_id)
    key = _cache_key(path, fallback_label)
    cache = CACHE_DIR / f"{session_id}_{key}.npz"
    if cache.exists():
        try:
            d = np.load(cache, allow_pickle=True)
            return SessionWindows(d["X"], d["y"], d["groups"])
        except (OSError, ValueError, KeyError):
            log.warning("Ignoring unreadable feature cache %s", cache.name)
    sw = extract_session_windows(path, session_id, fallback_label)
    try:
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        for old in CACHE_DIR.glob(f"{session_id}_*.npz"):
            old.unlink(missing_ok=True)
        np.savez(cache, X=sw.X, y=sw.y, groups=sw.groups)
    except OSError:
        log.warning("Could not write feature cache for %s", session_id, exc_info=True)
    return sw


def _is_generated_signal(session_id: str) -> bool:
    """True if the metadata says the recording is not (only) a real measurement."""
    try:
        meta = json.loads(session_meta_path(session_id).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return isinstance(meta, dict) and meta.get("signal_source", UNKNOWN) not in (ADS1015, UNKNOWN)


def build_recorded_dataset(
    min_windows_per_class: int = 3,
    session_ids: Optional[List[str]] = None,
    session_labels: Optional[Dict[str, str]] = None,
) -> Tuple[Optional[np.ndarray], Optional[np.ndarray], Optional[np.ndarray], str]:
    """Labeled windows from data/raw CSVs, or a None triple + reason if insufficient."""
    session_labels = session_labels or {}
    if session_ids:
        targets = [sid for sid in session_ids if session_csv_path(sid).exists()]
    else:
        targets = [p.stem for p in sorted(RAW_DIR.glob("*.json")) if (RAW_DIR / f"{p.stem}.csv").exists()]
        # Test wave, demo and playback recordings train a model only if chosen by hand.
        targets = [sid for sid in targets if not _is_generated_signal(sid)]

    parts: List[SessionWindows] = []
    for sid in targets:
        fallback = session_labels.get(sid)
        fallback = fallback if fallback in CLASS_LABELS else None
        try:
            sw = load_session_windows_cached(sid, fallback)
        except (OSError, csv.Error, ValueError, KeyError):
            log.warning("Skipping unreadable session %s for training", sid, exc_info=True)
            continue
        if sw.y.size:
            parts.append(sw)
    if not parts:
        return None, None, None, "no_sessions"

    X = np.vstack([p.X for p in parts])
    y = np.concatenate([p.y for p in parts]).astype(str)
    groups = np.concatenate([p.groups for p in parts]).astype(str)
    classes, counts = np.unique(y, return_counts=True)
    keep_classes = classes[counts >= min_windows_per_class]
    if keep_classes.size < 2:
        return None, None, None, "insufficient_labels"
    mask = np.isin(y, keep_classes)
    return X[mask], y[mask], groups[mask], "recordings"


def build_synthetic_dataset() -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Bootstrap dataset from the demo generator (used only when no recordings)."""
    from backend.app.acquisition.demo_source import DemoSyntheticSource

    mapping = {"alpha": "EYES_CLOSED", "beta": "EYES_OPEN", "theta": "REST", "blink": "BLINK"}
    fs = float(config.sampling_rate)
    win = window_sample_count(fs)
    step = window_step_count(fs)
    rows: List[List[float]] = []
    ys: List[str] = []
    gs: List[str] = []
    for mode, label in mapping.items():
        for rep in range(6):  # 6 independent 10 s "trials" per class
            x = np.asarray(DemoSyntheticSource(mode=mode).generate(10.0, seed=rep * 101 + len(mode)))
            for start in range(0, x.size - win + 1, step):
                f = extract_features(x[start : start + win], fs=fs)
                if f:
                    rows.append([f[k] for k in FEATURE_COLUMNS])
                    ys.append(label)
                    gs.append(f"sim_{mode}_{rep}")
    return np.asarray(rows, dtype=float), np.asarray(ys), np.asarray(gs)
