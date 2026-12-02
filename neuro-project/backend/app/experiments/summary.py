"""Per-trial and per-condition results for guided experiments.

During each trial's stimulus phase the runtime collects the analysis windows it
computes anyway (band powers, prediction, artifact flags). When the phase ends
they are reduced to one trial row; the rows are then grouped by condition so the
user can see, e.g., whether alpha really rose with eyes closed and how often the
classifier agreed with the cue.
"""

from __future__ import annotations

import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, Iterable, List, Optional

from backend.app.config import EXPERIMENTS_DIR, ensure_data_dirs
from backend.app.logging_setup import get_logger
from backend.app.ml.schemas import CLASS_LABELS

# NO_MODEL / UNCERTAIN / RETRAIN_NEEDED are not class votes.
_SCORED = frozenset(CLASS_LABELS)

log = get_logger(__name__)


def _mean(values: List[float]) -> Optional[float]:
    return round(sum(values) / len(values), 6) if values else None


def aggregate_trial(trial_id: str, trial_number: int, condition: str, windows: Iterable[Dict]) -> Dict:
    """Reduce the analysis windows of one stimulus phase to a single row."""
    windows = [w for w in windows if isinstance(w, dict)]
    rel: Dict[str, List[float]] = {}
    preds: List[str] = []
    artifacts = 0
    blinks = 0
    quality: List[float] = []
    for w in windows:
        for band, vals in (w.get("bands") or {}).items():
            if band == "total":
                continue  # relative "total" is always 1.0
            if isinstance(vals, dict) and "relative" in vals:
                rel.setdefault(band, []).append(float(vals["relative"]))
        pred = w.get("prediction")
        if pred and str(pred) in _SCORED:
            preds.append(str(pred))
        art = w.get("artifact") or {}
        if art.get("detected"):
            artifacts += 1
        blinks = max(blinks, int(art.get("blink_count") or 0))
        if w.get("signalQuality") is not None:
            quality.append(float(w["signalQuality"]))
    majority = Counter(preds).most_common(1)[0][0] if preds else None
    return {
        "trial_id": trial_id,
        "trial_number": trial_number,
        "condition": condition,
        "windows": len(windows),
        "relative_bands": {b: _mean(v) for b, v in sorted(rel.items())},
        "prediction": majority,
        "prediction_matches": (majority == condition) if majority else None,
        "artifact_fraction": round(artifacts / len(windows), 3) if windows else None,
        "max_blink_count": blinks,
        "signal_quality": _mean(quality),
    }


def summarize_trials(trials: List[Dict]) -> Dict:
    """Group trial rows by condition."""
    by_cond: Dict[str, List[Dict]] = {}
    for t in trials:
        by_cond.setdefault(t["condition"], []).append(t)
    conditions: Dict[str, Dict] = {}
    for cond, rows in sorted(by_cond.items()):
        bands: Dict[str, List[float]] = {}
        for r in rows:
            for b, v in (r.get("relative_bands") or {}).items():
                if v is not None:
                    bands.setdefault(b, []).append(v)
        judged = [r for r in rows if r.get("prediction_matches") is not None]
        art = [r["artifact_fraction"] for r in rows if r.get("artifact_fraction") is not None]
        conditions[cond] = {
            "trials": len(rows),
            "mean_relative_bands": {b: _mean(v) for b, v in sorted(bands.items())},
            "prediction_accuracy": (
                round(sum(1 for r in judged if r["prediction_matches"]) / len(judged), 3) if judged else None
            ),
            "mean_artifact_fraction": _mean(art),
        }
    judged_all = [t for t in trials if t.get("prediction_matches") is not None]
    return {
        "total_trials": len(trials),
        "overall_prediction_accuracy": (
            round(sum(1 for t in judged_all if t["prediction_matches"]) / len(judged_all), 3) if judged_all else None
        ),
        "conditions": conditions,
    }


def summary_path(session_id: str) -> Path:
    return EXPERIMENTS_DIR / f"{session_id}_summary.json"


def save_summary(session_id: str, protocol: Optional[str], status: str, trials: List[Dict]) -> Dict:
    ensure_data_dirs()
    doc = {
        "session_id": session_id,
        "protocol": protocol,
        "status": status,
        "saved_at": datetime.now(timezone.utc).isoformat(),
        "summary": summarize_trials(trials),
        "trials": trials,
    }
    try:
        summary_path(session_id).write_text(json.dumps(doc, indent=2), encoding="utf-8")
    except OSError:
        log.exception("Could not write experiment summary for %s", session_id)
    return doc


def load_summary(session_id: str) -> Dict:
    path = summary_path(session_id)
    if not path.exists():
        raise FileNotFoundError(f"No experiment summary for session {session_id}")
    return json.loads(path.read_text(encoding="utf-8"))
