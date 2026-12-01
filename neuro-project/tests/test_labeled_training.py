"""Training pipeline: segment-aware windows, trial-level CV, caching, speed."""

import csv
import json
import time

import numpy as np
import pytest

from backend.app.acquisition.demo_source import DemoSyntheticSource
from backend.app.ml import dataset as ds
from backend.app.ml import train as tr

FIELDS = [
    "timestamp_device_us", "timestamp_host", "raw_adc", "voltage", "lead_off",
    "session_id", "trial_id", "stimulus_id", "stimulus_label",
]
MODE_FOR = {"EYES_CLOSED": "alpha", "EYES_OPEN": "beta", "BLINK": "blink", "REST": "theta"}


def _write_guided_session(raw, sid, trials=3, seed=0, lead_off_trial=None):
    """One guided session: per trial 2 s REST baseline, 5 s task, 3 s unlabeled recovery."""
    rng = np.random.default_rng(seed)
    sched = [c for c in MODE_FOR for _ in range(trials)]
    rng.shuffle(sched)
    rows, t = [], 0
    for ti, cond in enumerate(sched):
        tid = f"t{ti}"
        for secs, label, mode in ((2, "REST", "theta"), (5, cond, MODE_FOR[cond]), (3, "", "noise")):
            for v in DemoSyntheticSource(mode=mode).generate(secs, seed=int(rng.integers(1e6))):
                lo = 1 if ti == lead_off_trial else 0
                rows.append([t, "", 0, f"{v:.7f}", lo, sid, tid, "", label])
                t += 2000
    with open(raw / f"{sid}.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(FIELDS)
        w.writerows(rows)
    (raw / f"{sid}.json").write_text(json.dumps({"session_id": sid, "sampling_rate": 500}), encoding="utf-8")


@pytest.fixture
def data_dirs(tmp_path, monkeypatch):
    raw, models = tmp_path / "raw", tmp_path / "models"
    raw.mkdir()
    models.mkdir()
    monkeypatch.setattr(ds, "RAW_DIR", raw)
    monkeypatch.setattr(ds, "CACHE_DIR", tmp_path / "cache")
    monkeypatch.setattr(tr, "MODELS_DIR", models)
    return raw, models


def test_windows_never_cross_label_boundaries(data_dirs):
    raw, _ = data_dirs
    _write_guided_session(raw, "s1", trials=2, lead_off_trial=0)
    sw = ds.extract_session_windows(raw / "s1.csv", "s1")
    assert set(sw.y.tolist()) <= {"REST", "EYES_OPEN", "EYES_CLOSED", "BLINK"}
    # 2 s windows, 0.5 s step, 0.5 s trim: a 5 s task yields 6 windows, 2 s baseline yields 1
    per_group = {}
    for g, lab in zip(sw.groups, sw.y):
        per_group.setdefault(g, []).append(lab)
    assert all(g.startswith("s1:t") for g in per_group)
    assert "s1:t0" not in per_group  # lead-off trial dropped entirely
    for labs in per_group.values():
        if set(labs) == {"REST"}:
            # REST task right after REST baseline = one 7 s segment -> 10 windows
            assert len(labs) == 10
        else:
            assert labs.count("REST") == 1 and len(labs) == 7


def test_single_guided_session_trains_with_trial_holdout(data_dirs):
    raw, models = data_dirs
    _write_guided_session(raw, "solo", trials=3)
    t0 = time.time()
    meta = tr.train_and_select(session_ids=["solo"])["metadata"]
    assert time.time() - t0 < 60
    assert meta["cv_strategy"] == "trial_holdout"
    assert set(meta["classes"]) == {"BLINK", "EYES_CLOSED", "EYES_OPEN", "REST"}
    assert meta["validation_metrics"]["balanced_accuracy_cv"] > 0.7
    assert (models / "model.joblib").exists()
    assert len(tr.read_history()) == 1


def test_feature_cache_reused(data_dirs, monkeypatch):
    raw, _ = data_dirs
    _write_guided_session(raw, "c1", trials=1)
    first = ds.load_session_windows_cached("c1")
    calls = []
    monkeypatch.setattr(ds, "extract_session_windows", lambda *a, **k: calls.append(1))
    second = ds.load_session_windows_cached("c1")
    assert not calls
    np.testing.assert_allclose(first.X, second.X)


def test_fallback_label_and_corrupt_file(data_dirs):
    raw, _ = data_dirs
    _write_guided_session(raw, "fb", trials=1)
    (raw / "bad.csv").write_bytes(b"\0\0\0garbage" * 1000)
    (raw / "bad.json").write_text("{}", encoding="utf-8")
    X, y, groups, note = ds.build_recorded_dataset(
        min_windows_per_class=1, session_labels={"fb": "EYES_OPEN"}
    )
    # fallback relabels the whole file; the corrupt file is skipped, so only one class
    assert note == "insufficient_labels"


def test_live_features_match_training_features():
    from backend.app.signal_processing.features import extract_features, window_sample_count

    x = np.asarray(DemoSyntheticSource(mode="alpha").generate(6, seed=1))
    win = window_sample_count(500)
    a = extract_features(x[-win:], realtime=True, fs=500)
    b = extract_features(x[-win:], realtime=False, fs=500)
    assert a == b  # no train/serve skew from causal vs zero-phase filtering
