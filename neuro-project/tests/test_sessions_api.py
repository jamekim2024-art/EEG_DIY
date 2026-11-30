"""Session training list matches recorder index."""

from backend.app.ml.session_labels import list_sessions_for_training
from backend.app.storage.recordings import RecordingStore


def test_training_list_covers_recorded_sessions():
    store = RecordingStore()
    ids = {m["session_id"] for m in store.list_sessions()}
    training = {row["session_id"] for row in list_sessions_for_training()}
    assert training <= ids
    for row in list_sessions_for_training():
        assert "sample_count" in row
        assert "label_counts" in row