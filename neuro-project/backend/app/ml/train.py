"""Model training, honest validation, and model selection.

* Cross-validation holds out whole *trials* (StratifiedGroupKFold), so the score
  reflects new trials, not neighbouring overlapping windows of the same trial.
* Metrics and the confusion matrix come from out-of-fold predictions.
* Every run is appended to ``data/models/history.jsonl`` so the UI can show
  whether more data is actually improving the model.
"""

from __future__ import annotations

import json
import time
import warnings
from datetime import datetime, timezone
from typing import Callable, Dict, List, Optional, Tuple

import joblib
import numpy as np
from sklearn.calibration import CalibratedClassifierCV
from sklearn.ensemble import ExtraTreesClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    accuracy_score,
    balanced_accuracy_score,
    classification_report,
    confusion_matrix,
    f1_score,
)
from sklearn.model_selection import StratifiedGroupKFold, StratifiedKFold
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.svm import SVC

from backend.app.config import MODELS_DIR, config, ensure_data_dirs
from backend.app.logging_setup import get_logger
from backend.app.ml.dataset import build_recorded_dataset, build_synthetic_dataset
from backend.app.ml.schemas import CLASS_LABELS, FEATURE_COLUMNS, FEATURE_SCHEMA_VERSION

log = get_logger(__name__)

HISTORY_PATH_NAME = "history.jsonl"
ProgressFn = Callable[[str, float], None]


def _build_models(final: bool = False) -> Dict[str, Pipeline]:
    """Candidate models. All train in well under a second or two on a few
    thousand windows, so retraining after every session stays fast.

    ``final=True`` wraps the SVM in probability calibration (needed for live
    confidence values); CV uses the plain SVM because only labels are scored.
    """
    svm = SVC(kernel="rbf", C=3.0, gamma="scale", class_weight="balanced")
    if final:
        svm = CalibratedClassifierCV(svm, cv=3, ensemble=False)
    return {
        "logistic_regression": Pipeline(
            [
                ("scaler", StandardScaler()),
                ("clf", LogisticRegression(max_iter=2000, C=1.0, class_weight="balanced")),
            ]
        ),
        "svm_rbf": Pipeline([("scaler", StandardScaler()), ("clf", svm)]),
        "extra_trees": Pipeline(
            [
                ("scaler", StandardScaler()),
                (
                    "clf",
                    ExtraTreesClassifier(
                        n_estimators=120,
                        min_samples_leaf=2,
                        class_weight="balanced",
                        n_jobs=1,  # process-pool start-up costs more than it saves here
                        random_state=42,
                    ),
                ),
            ]
        ),
    }


def _cv_splitter(y: np.ndarray, groups: np.ndarray):
    """Trial-level stratified CV when possible, else window-level (flagged)."""
    min_groups_per_class = min(len(np.unique(groups[y == c])) for c in np.unique(y))
    if min_groups_per_class >= 2:
        k = int(min(5, min_groups_per_class))
        return StratifiedGroupKFold(n_splits=k, shuffle=True, random_state=42), "trial_holdout", k
    min_class = int(min(np.unique(y, return_counts=True)[1]))
    k = int(min(5, min_class))
    if k < 2:
        raise ValueError("Need at least 2 windows of every label to validate the model — record a bit longer.")
    return StratifiedKFold(n_splits=k, shuffle=True, random_state=42), "window_holdout", k


def _oof_predict(model: Pipeline, X: np.ndarray, y: np.ndarray, groups: np.ndarray, splitter) -> np.ndarray:
    pred = np.empty(y.shape, dtype=object)
    split_args = (X, y, groups) if isinstance(splitter, StratifiedGroupKFold) else (X, y)
    for tr, te in splitter.split(*split_args):
        if len(np.unique(y[tr])) < 2:
            pred[te] = y[tr][0]
            continue
        model.fit(X[tr], y[tr])
        pred[te] = model.predict(X[te])
    return pred.astype(str)


def _load_dataset(
    session_ids: Optional[List[str]],
    session_labels: Optional[Dict[str, str]],
    allow_synthetic: bool,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray, str]:
    user_selected = bool(session_ids)
    X, y, groups, note = build_recorded_dataset(
        session_ids=session_ids,
        session_labels=session_labels,
        min_windows_per_class=2 if user_selected else 4,
    )
    if X is not None and y is not None and groups is not None:
        return X, y, groups, "recordings"
    if allow_synthetic and not user_selected:
        Xs, ys, gs = build_synthetic_dataset()
        return Xs, ys, gs, "synthetic"
    if note == "insufficient_labels":
        raise ValueError(
            "Need labeled windows for at least 2 states. Run a guided trial set (sidebar → All states) "
            "or record with the label chips (BLINK, EYES_OPEN, EYES_CLOSED, REST)."
        )
    raise ValueError(
        "No usable recorded sessions for training. Record on the Dashboard "
        "(Start recording + label chips, or a guided trial set), "
        "or pick sessions on Dataset / Model and set a fallback label for unlabeled files."
    )


def read_history(limit: int = 50) -> List[Dict]:
    path = MODELS_DIR / HISTORY_PATH_NAME
    if not path.exists():
        return []
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            rows.append(json.loads(line))
        except ValueError:
            continue
    return rows[-limit:]


def _append_history(entry: Dict) -> None:
    path = MODELS_DIR / HISTORY_PATH_NAME
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(entry) + "\n")


def train_and_select(
    session_ids: Optional[List[str]] = None,
    session_labels: Optional[Dict[str, str]] = None,
    allow_synthetic: bool = False,
    progress: Optional[ProgressFn] = None,
) -> Dict:
    ensure_data_dirs()
    t0 = time.time()
    report = progress or (lambda msg, frac: None)

    report("Extracting features", 0.05)
    X, y, groups, data_source = _load_dataset(session_ids, session_labels, allow_synthetic)
    X = np.nan_to_num(X, nan=0.0, posinf=0.0, neginf=0.0)
    labels_present = [c for c in CLASS_LABELS if c in set(y.tolist())]
    splitter, cv_strategy, n_splits = _cv_splitter(y, groups)

    results: Dict[str, Dict] = {}
    best: Tuple[float, str] = (-1.0, "")
    models = _build_models()
    for i, (name, model) in enumerate(models.items()):
        report(f"Validating {name.replace('_', ' ')}", 0.15 + 0.7 * i / len(models))
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            oof = _oof_predict(model, X, y, groups, splitter)
        score = float(balanced_accuracy_score(y, oof))
        results[name] = {
            "balanced_accuracy_cv": score,
            "accuracy_cv": float(accuracy_score(y, oof)),
            "f1_macro_cv": float(f1_score(y, oof, average="macro", zero_division=0)),
            "confusion_matrix": confusion_matrix(y, oof, labels=labels_present).tolist(),
            "confusion_labels": labels_present,
            "classification_report": classification_report(y, oof, zero_division=0),
        }
        if score > best[0] + 1e-9:
            best = (score, name)

    best_name = best[1]
    report(f"Fitting {best_name.replace('_', ' ')} on all data", 0.9)
    final = _build_models(final=True)[best_name]
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        final.fit(X, y)
    train_pred = final.predict(X)
    results[best_name]["accuracy_train"] = float(accuracy_score(y, train_pred))
    results[best_name]["f1_macro_train"] = float(f1_score(y, train_pred, average="macro", zero_division=0))

    MODELS_DIR.mkdir(parents=True, exist_ok=True)
    model_path = MODELS_DIR / "model.joblib"
    tmp_path = MODELS_DIR / "model.joblib.tmp"
    joblib.dump(final, tmp_path)
    tmp_path.replace(model_path)  # atomic: live inference never reads a half-written file

    classes, counts = np.unique(y, return_counts=True)
    previous = read_history(1)
    prev_score = previous[-1]["balanced_accuracy_cv"] if previous else None
    elapsed = round(time.time() - t0, 2)
    metadata = {
        "model_type": best_name,
        "training_date": datetime.now(timezone.utc).isoformat(),
        "data_source": data_source,
        "session_ids": session_ids or sorted({g.split(":", 1)[0] for g in groups.tolist()}),
        "feature_schema_version": FEATURE_SCHEMA_VERSION,
        "feature_list": FEATURE_COLUMNS,
        "classes": [str(c) for c in classes],
        "class_counts": {str(c): int(n) for c, n in zip(classes, counts)},
        "n_windows": int(y.size),
        "n_groups": int(len(np.unique(groups))),
        "cv_strategy": cv_strategy,
        "cv_folds": n_splits,
        "sampling_frequency": config.sampling_rate,
        "filter_config": {
            "highpass_hz": 0.5,
            "lowpass_hz": 45.0,
            "mains_frequency": config.mains_frequency,
        },
        "window_duration": config.ml_window_seconds,
        "window_step": config.ml_window_step_seconds,
        "training_seconds": elapsed,
        "previous_balanced_accuracy_cv": prev_score,
        "validation_metrics": results[best_name],
        "all_models": results,
    }
    tmp_meta = MODELS_DIR / "model_metadata.json.tmp"
    tmp_meta.write_text(json.dumps(metadata, indent=2), encoding="utf-8")
    tmp_meta.replace(MODELS_DIR / "model_metadata.json")
    _append_history(
        {
            "training_date": metadata["training_date"],
            "model_type": best_name,
            "data_source": data_source,
            "balanced_accuracy_cv": results[best_name]["balanced_accuracy_cv"],
            "n_windows": metadata["n_windows"],
            "n_groups": metadata["n_groups"],
            "classes": metadata["classes"],
            "cv_strategy": cv_strategy,
            "training_seconds": elapsed,
        }
    )
    report("Done", 1.0)
    log.info(
        "Trained %s on %d windows (%s): balanced acc %.3f in %.1fs",
        best_name, y.size, data_source, best[0], elapsed,
    )
    return {"selected_model": best_name, "model_path": str(model_path), "metadata": metadata}
