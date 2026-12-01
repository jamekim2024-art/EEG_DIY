import csv

from backend.app.ml.dataset import build_recorded_dataset, load_session_windows


def test_load_labeled_windows(tmp_path, monkeypatch):
    raw = tmp_path / "raw"
    raw.mkdir()
    monkeypatch.setattr("backend.app.ml.dataset.RAW_DIR", raw)
    sid = "testlabel01"
    csv_path = raw / f"{sid}.csv"
    with open(csv_path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(
            f,
            fieldnames=[
                "timestamp_device_us",
                "timestamp_host",
                "raw_adc",
                "voltage",
                "lead_off",
                "session_id",
                "trial_id",
                "stimulus_id",
                "stimulus_label",
            ],
        )
        w.writeheader()
        for i in range(5000):
            w.writerow(
                {
                    "timestamp_device_us": i,
                    "timestamp_host": "",
                    "raw_adc": 100,
                    "voltage": 1.65 + 0.1 * (i % 50),
                    "lead_off": 0,
                    "session_id": sid,
                    "trial_id": "",
                    "stimulus_id": "",
                    "stimulus_label": "BLINK" if i < 2500 else "REST",
                }
            )
    rows = load_session_windows(csv_path, None, sid, sid, label_from_column=True)
    assert any(r["label"] == "BLINK" for r in rows)
    (raw / f"{sid}.json").write_text(
        '{"session_id":"testlabel01","sampling_rate":500}',
        encoding="utf-8",
    )
    X, y, groups, note = build_recorded_dataset(min_windows_per_class=1)
    assert note == "recordings"
    assert X is not None
    assert "BLINK" in set(y.tolist())