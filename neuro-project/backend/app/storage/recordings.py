"""Session CSV + metadata recording."""

from __future__ import annotations

import csv
import io
import json
import threading
import uuid
import zipfile
from collections import deque
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

import numpy as np

from backend.app.acquisition.parser import Sample
from backend.app.acquisition.signal_source import (
    MIXED,
    REPEAT_WINDOW_SAMPLES,
    UNKNOWN,
    find_repeat_period,
)
from backend.app.config import EXPERIMENTS_DIR, RAW_DIR, config, ensure_data_dirs
from backend.app.logging_setup import get_logger
from backend.app.participants import clean_participant_code

log = get_logger(__name__)

EDITABLE_FIELDS = ("participant_alias", "notes")
PERIOD_LABELS = ("baseline", "after_condition", "after_nap")
# Device gaps longer than this are a reset or a pause, not sampling.
_MAX_SAMPLE_GAP_US = 10_000_000


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def with_source_defaults(meta: dict) -> dict:
    """Fill the fields that recordings made before the post-study fixes do not have."""
    meta.setdefault("signal_source", UNKNOWN)
    meta.setdefault("firmware_mode", UNKNOWN)
    meta.setdefault("measured_sample_rate_hz", None)
    meta.setdefault("test_mode", None)
    meta.setdefault("periods", [])
    meta.setdefault("warnings", [])
    return meta


def check_csv_repetition(path: Path) -> dict:
    """Look for a repeating signal in a saved recording, old or new."""
    window: list[float] = []
    checked = repeating = 0
    periods: dict[int, int] = {}

    def check() -> None:
        nonlocal checked, repeating
        checked += 1
        period = find_repeat_period(window)
        if period:
            repeating += 1
            periods[period] = periods.get(period, 0) + 1

    with open(path, newline="", encoding="utf-8", errors="replace") as f:
        for row in csv.DictReader(line.replace("\0", "") for line in f):
            try:
                window.append(float(row["voltage"]))
            except (KeyError, TypeError, ValueError):
                continue
            if len(window) == REPEAT_WINDOW_SAMPLES:
                check()
                window.clear()
    if not checked and len(window) >= 150:
        check()
    return {
        "windows_checked": checked,
        "windows_repeating": repeating,
        "period_samples": max(periods, key=lambda p: periods[p]) if periods else None,
    }


@dataclass
class SessionMetadata:
    session_id: str
    started_at: str
    sampling_rate: float
    hardware_version: str
    participant_alias: str
    experiment_protocol: str = "manual"
    notes: str = ""
    ended_at: Optional[str] = None
    sample_count: int = 0
    signal_source: str = UNKNOWN
    firmware_mode: str = UNKNOWN
    measured_sample_rate_hz: Optional[float] = None  # from device timestamps
    test_mode: bool = False
    periods: list = field(default_factory=list)
    warnings: list = field(default_factory=list)
    stop_reason: str = ""
    extra: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return asdict(self)


class RecordingStore:
    def __init__(self) -> None:
        ensure_data_dirs()
        self.session_id: Optional[str] = None
        self._csv_path: Optional[Path] = None
        self._meta_path: Optional[Path] = None
        self._file = None
        self._writer: Optional[csv.DictWriter] = None
        self.metadata: Optional[SessionMetadata] = None
        self._count = 0
        self._reset_tracking()
        # Samples arrive on the acquisition thread while start/stop come from the API.
        self._lock = threading.RLock()

    @property
    def active(self) -> bool:
        return self._file is not None

    def _reset_tracking(self) -> None:
        self._sources: set[str] = set()
        self._last_device_us: Optional[int] = None
        self._rate_intervals = 0
        self._rate_elapsed_us = 0
        self._recent_raw: deque[float] = deque(maxlen=REPEAT_WINDOW_SAMPLES)
        self._period = ""

    def start(
        self,
        participant_alias: str,
        protocol: str = "manual",
        notes: str = "",
        *,
        test_mode: bool = False,
        signal_source: str = UNKNOWN,
        firmware_mode: str = UNKNOWN,
    ) -> SessionMetadata:
        """Open a recording. ``NeuroRuntime.start_recording`` decides if it is allowed."""
        participant_alias = clean_participant_code(participant_alias)
        with self._lock:
            self._start_locked(participant_alias, protocol, notes)
            assert self.metadata is not None
            self.metadata.test_mode = test_mode
            self.metadata.signal_source = signal_source
            self.metadata.firmware_mode = firmware_mode
            return self.metadata

    def _start_locked(self, participant_alias: str, protocol: str, notes: str) -> SessionMetadata:
        self.stop()
        self._reset_tracking()
        sid = uuid.uuid4().hex[:12]
        ts = _now()
        self.session_id = sid
        self._csv_path = RAW_DIR / f"{sid}.csv"
        self._meta_path = RAW_DIR / f"{sid}.json"
        self.metadata = SessionMetadata(
            session_id=sid,
            started_at=ts,
            sampling_rate=config.sampling_rate,
            hardware_version=config.hardware_version,
            participant_alias=participant_alias,
            experiment_protocol=protocol,
            notes=notes,
        )
        self._file = open(self._csv_path, "w", newline="", encoding="utf-8")
        self._writer = csv.DictWriter(
            self._file,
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
                "period",
                "source",
            ],
        )
        self._writer.writeheader()
        self._count = 0
        log.info("Recording %s started (protocol=%s)", sid, protocol)
        return self.metadata

    def write_sample(self, sample: Sample) -> None:
        with self._lock:
            if not self._writer or not self.session_id:
                return
            self._write_row(sample)

    def _write_row(self, sample: Sample) -> None:
        assert self._writer is not None
        self._writer.writerow(
            {
                "timestamp_device_us": sample.timestamp_device_us,
                "timestamp_host": sample.timestamp_host,
                "raw_adc": sample.raw_adc,
                "voltage": sample.voltage,
                "lead_off": int(sample.lead_off),
                "session_id": self.session_id,
                "trial_id": sample.trial_id or "",
                "stimulus_id": sample.stimulus_id or "",
                "stimulus_label": sample.stimulus_label or "",
                "period": self._period,
                "source": sample.source,
            }
        )
        self._count += 1
        self._track(sample)

    def _track(self, sample: Sample) -> None:
        """Keep the measured rate, the sources and the repetition check up to date."""
        assert self.metadata is not None
        self._sources.add(sample.source)
        if self._last_device_us is not None:
            # micros() on the ESP32 wraps every 71.6 minutes.
            gap = (sample.timestamp_device_us - self._last_device_us) % (1 << 32)
            if 0 < gap <= _MAX_SAMPLE_GAP_US:
                self._rate_intervals += 1
                self._rate_elapsed_us += gap
        self._last_device_us = sample.timestamp_device_us
        self._recent_raw.append(float(sample.voltage))
        if self._count % REPEAT_WINDOW_SAMPLES == 0:
            period = find_repeat_period(np.fromiter(self._recent_raw, dtype=float))
            if period:
                self._add_repeat_warning(period)

    def _add_repeat_warning(self, period: int) -> None:
        assert self.metadata is not None
        for w in self.metadata.warnings:
            if w["type"] == "repeating_signal" and w["period_samples"] == period:
                w["windows"] += 1
                return
        self.metadata.warnings.append(
            {
                "type": "repeating_signal",
                "period_samples": period,
                "first_seen_sample": self._count - len(self._recent_raw),
                "windows": 1,
                "message": f"The signal repeats every {period} samples. A real recording does not do this.",
            }
        )
        log.warning("Recording %s: signal repeats every %d samples", self.session_id, period)

    def set_period(self, label: str) -> list:
        """Start a study period; an empty label only ends the current one."""
        if label and label not in PERIOD_LABELS:
            raise ValueError(f"Unknown period: {label}")
        with self._lock:
            if self.metadata is None:
                raise ValueError("Start a recording before setting a period")
            if label != self._period:
                self._close_period()
                self._period = label
                if label:
                    self.metadata.periods.append(
                        {
                            "label": label,
                            "started_at": _now(),
                            "ended_at": None,
                            "start_sample": self._count,
                            "end_sample": None,
                        }
                    )
            return list(self.metadata.periods)

    @property
    def period(self) -> str:
        return self._period

    def _close_period(self) -> None:
        if self._period and self.metadata and self.metadata.periods:
            self.metadata.periods[-1]["ended_at"] = _now()
            self.metadata.periods[-1]["end_sample"] = self._count
        self._period = ""

    def stop(self, reason: str = "") -> Optional[SessionMetadata]:
        with self._lock:
            if self.metadata and reason:
                self.metadata.stop_reason = reason
            return self._stop_locked()

    def _stop_locked(self) -> Optional[SessionMetadata]:
        if self._file:
            self._file.close()
        if self.metadata:
            self._close_period()
            self.metadata.ended_at = _now()
            if self._sources:
                self.metadata.signal_source = next(iter(self._sources)) if len(self._sources) == 1 else MIXED
            if self._rate_elapsed_us:
                self.metadata.measured_sample_rate_hz = round(
                    self._rate_intervals * 1_000_000 / self._rate_elapsed_us, 2
                )
            if not self.metadata.warnings and 150 <= self._count < REPEAT_WINDOW_SAMPLES:
                period = find_repeat_period(np.fromiter(self._recent_raw, dtype=float))
                if period:
                    self._add_repeat_warning(period)
            self.metadata.sample_count = self._count
            if self._meta_path:
                self._meta_path.write_text(
                    json.dumps(self.metadata.to_dict(), indent=2), encoding="utf-8"
                )
        meta = self.metadata
        if meta:
            log.info("Recording %s stopped (%d samples)", meta.session_id, meta.sample_count)
        self._file = None
        self._writer = None
        self.session_id = None
        self.metadata = None
        return meta

    def list_sessions(self) -> list[dict]:
        ensure_data_dirs()
        out: list[dict] = []
        seen: set[str] = set()
        for p in sorted(RAW_DIR.glob("*.json")):
            try:
                raw = p.read_text(encoding="utf-8").strip()
                if not raw:
                    continue
                meta = json.loads(raw)
            except (OSError, json.JSONDecodeError, ValueError):
                log.warning("Skipping unreadable session metadata %s", p.name)
                continue
            sid = meta.get("session_id") or p.stem
            seen.add(sid)
            out.append(with_source_defaults(meta))
        for csv_path in sorted(RAW_DIR.glob("*.csv")):
            sid = csv_path.stem
            if sid in seen:
                continue
            if sid == self.session_id:
                continue  # still being written
            # Avoid reading multi‑MB recordings just to count lines.
            sample_count = max(0, csv_path.stat().st_size // 64)
            out.append(
                with_source_defaults(
                    {
                        "session_id": sid,
                        "participant_alias": "anonymous",
                        "sample_count": sample_count,
                        "experiment_protocol": "manual",
                        "notes": "csv only (no metadata json)",
                    }
                )
            )
        return out

    def delete_session(self, session_id: str) -> bool:
        ensure_data_dirs()
        csv_path = RAW_DIR / f"{session_id}.csv"
        meta_path = RAW_DIR / f"{session_id}.json"
        removed = False
        if csv_path.exists():
            csv_path.unlink()
            removed = True
        if meta_path.exists():
            meta_path.unlink()
            removed = True
        summary = EXPERIMENTS_DIR / f"{session_id}_summary.json"
        if summary.exists():
            summary.unlink()
        if not removed:
            raise FileNotFoundError(f"Session not found: {session_id}")
        log.info("Deleted session %s", session_id)
        return True

    def update_metadata(self, session_id: str, changes: dict) -> dict:
        """Edit user-facing fields (alias, notes) of a finished session."""
        if session_id == self.session_id:
            raise ValueError("Stop the recording before editing it")
        changes = {k: v for k, v in changes.items() if k in EDITABLE_FIELDS and v is not None}
        csv_path = RAW_DIR / f"{session_id}.csv"
        meta_path = RAW_DIR / f"{session_id}.json"
        if meta_path.exists():
            meta = json.loads(meta_path.read_text(encoding="utf-8") or "{}")
        elif csv_path.exists():
            meta = {
                "session_id": session_id,
                "participant_alias": "anonymous",
                "experiment_protocol": "manual",
                "notes": "",
            }
        else:
            raise FileNotFoundError(f"Session not found: {session_id}")
        meta.update(changes)
        meta.setdefault("session_id", session_id)
        meta_path.write_text(json.dumps(meta, indent=2), encoding="utf-8")
        return meta

    def export_zip(self, session_ids: list[str]) -> bytes:
        """Bundle CSV + metadata (+ experiment summary) of the given sessions."""
        buf = io.BytesIO()
        found = 0
        with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for sid in session_ids:
                if sid == self.session_id:
                    continue
                for path, arc in (
                    (RAW_DIR / f"{sid}.csv", f"{sid}/{sid}.csv"),
                    (RAW_DIR / f"{sid}.json", f"{sid}/{sid}.json"),
                    (EXPERIMENTS_DIR / f"{sid}_summary.json", f"{sid}/experiment_summary.json"),
                ):
                    if path.exists():
                        zf.write(path, arc)
                        found += 1
        if not found:
            raise FileNotFoundError("None of the requested sessions exist")
        return buf.getvalue()
