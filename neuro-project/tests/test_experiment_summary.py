from backend.app.experiments.summary import aggregate_trial, summarize_trials


def _w(alpha, pred, art=False):
    return {
        "bands": {"alpha": {"relative": alpha, "absolute": 1.0}},
        "prediction": pred,
        "artifact": {"detected": art, "blink_count": 1 if art else 0},
        "signalQuality": 0.8,
    }


def test_aggregate_trial_majority_and_means():
    row = aggregate_trial("t1", 1, "EYES_CLOSED", [_w(0.4, "EYES_CLOSED"), _w(0.6, "EYES_CLOSED"), _w(0.5, "REST", True)])
    assert row["windows"] == 3
    assert abs(row["relative_bands"]["alpha"] - 0.5) < 1e-9
    assert row["prediction"] == "EYES_CLOSED" and row["prediction_matches"] is True
    assert row["artifact_fraction"] == round(1 / 3, 3)
    assert row["max_blink_count"] == 1


def test_unscored_predictions_do_not_count_as_misses():
    row = aggregate_trial(
        "t3",
        3,
        "EYES_OPEN",
        [_w(0.2, "NO_MODEL"), _w(0.2, "UNCERTAIN"), _w(0.2, "EYES_OPEN")],
    )
    assert row["prediction"] == "EYES_OPEN"
    assert row["prediction_matches"] is True


def test_aggregate_trial_without_windows():
    row = aggregate_trial("t2", 2, "BLINK", [])
    assert row["windows"] == 0 and row["prediction"] is None and row["prediction_matches"] is None


def test_summarize_by_condition():
    trials = [
        aggregate_trial("a", 1, "EYES_OPEN", [_w(0.2, "EYES_OPEN")]),
        aggregate_trial("b", 2, "EYES_OPEN", [_w(0.4, "REST")]),
        aggregate_trial("c", 3, "EYES_CLOSED", [_w(0.6, "EYES_CLOSED")]),
    ]
    s = summarize_trials(trials)
    assert s["total_trials"] == 3
    assert s["conditions"]["EYES_OPEN"]["trials"] == 2
    assert s["conditions"]["EYES_OPEN"]["prediction_accuracy"] == 0.5
    assert abs(s["conditions"]["EYES_OPEN"]["mean_relative_bands"]["alpha"] - 0.3) < 1e-9
    assert s["overall_prediction_accuracy"] == round(2 / 3, 3)
