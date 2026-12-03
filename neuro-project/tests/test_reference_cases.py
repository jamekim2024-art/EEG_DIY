from backend.app.ml.dataset import load_session_windows_cached
from backend.app.ml.reference_cases import REFERENCE_CASES, ensure_reference_cases
from backend.app.ml.session_labels import list_sessions_for_training


def _patch_reference_dir(tmp_path, monkeypatch):
    ref = tmp_path / "reference"
    ref.mkdir(parents=True, exist_ok=True)
    import backend.app.config as cfg

    monkeypatch.setattr(cfg, "REFERENCE_DIR", ref)
    monkeypatch.setattr("backend.app.ml.reference_cases.REFERENCE_DIR", ref)
    monkeypatch.setattr("backend.app.storage.session_paths.REFERENCE_DIR", ref)
    return ref


def test_reference_library_materializes(tmp_path, monkeypatch):
    ref = _patch_reference_dir(tmp_path, monkeypatch)
    ensure_reference_cases(force=True)
    assert (ref / "manifest.json").exists()
    for case in REFERENCE_CASES:
        assert (ref / f"{case.case_id}.csv").exists()


def test_reference_sessions_have_labeled_windows(tmp_path, monkeypatch):
    _patch_reference_dir(tmp_path, monkeypatch)
    ensure_reference_cases(force=True)
    sw = load_session_windows_cached("ref_neurotypical")
    assert sw.y.size >= 20
    assert set(sw.y) <= {"BLINK", "EYES_OPEN", "EYES_CLOSED", "REST"}


def test_training_list_includes_reference(monkeypatch, tmp_path):
    _patch_reference_dir(tmp_path, monkeypatch)
    ensure_reference_cases(force=True)
    rows = list_sessions_for_training()
    ref_rows = [r for r in rows if r.get("is_reference")]
    assert len(ref_rows) >= len(REFERENCE_CASES)