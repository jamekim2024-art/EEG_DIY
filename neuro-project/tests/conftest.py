"""Test isolation: point the backend at a throwaway data directory.

Must run before any ``backend.app`` import, because paths are resolved at import
time. Without this, tests (e.g. synthetic model training) overwrite the user's
real recordings/model under ``neuro-project/data``.
"""

from __future__ import annotations

import os
import shutil
import tempfile

_TMP_DATA = tempfile.mkdtemp(prefix="neuro-test-data-")
os.environ["NEURO_DATA_DIR"] = _TMP_DATA
# Background auto-retraining would race tests that create/delete recordings.
with open(os.path.join(_TMP_DATA, "settings.json"), "w", encoding="utf-8") as _f:
    _f.write('{"auto_retrain": false}')
os.environ.setdefault("NEURO_AUTO_CONNECT", "")
os.environ.setdefault("NEURO_SERVE_FRONTEND", "0")


def pytest_sessionfinish(session, exitstatus):  # noqa: ARG001
    shutil.rmtree(_TMP_DATA, ignore_errors=True)
