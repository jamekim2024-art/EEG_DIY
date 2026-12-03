"""Session CSV + metadata recording."""

from __future__ import annotations

import csv
import io
import json
import threading
import uuid
import zipfile
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from backend.app.acquisition.parser import Sample
from backend.app.config import EXPERIMENTS_DIR, RAW_DIR, config, ensure_data_dirs
from backend.app.logging_setup import get_logger

log = get_logger(__name__)

EDITABLE_FIELDS = ("participant_alias", "notes")


@dataclass
class SessionMetadata:
    session_id: str
    started_at: str
    sampling_rate: float
    hardware_version: str
    participant_alias: str = "anonymous"
    experiment_protocol: str = "manual"
    notes: str = ""
    ended_at: Optional[str] = None
    sample_count: int = 0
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
        # Samples arrive on the acquisition thread while start/stop come from the API.
        self._lock = threading.RLock()

    @property
    def active(self) -> bool:
        return self._file is not None

    def start(
        self,
        participant_alias: str = "anonymous",
        protocol: str = "manual",
        notes: str = "",
    ) -> SessionMetadata:
        with self._lock:
            return self._start_locked(participant_alias, protocol, notes)

    def _start_locked(self, participant_alias: str, protocol: str, notes: str) -> SessionMetadata:
        self.stop()
        sid = uuid.uuid4().hex[:12]
        ts = datetime.now(timezone.utc).isoformat()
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
            }
        )
        self._count += 1

    def stop(self) -> Optional[SessionMetadata]:
        with self._lock:
            return self._stop_locked()

    def _stop_locked(self) -> Optional[SessionMetadata]:
        if self._file:
            self._file.close()
        if self.metadata:
            self.metadata.ended_at = datetime.now(timezone.utc).isoformat()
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
            out.append(meta)
        for csv_path in sorted(RAW_DIR.glob("*.csv")):
            sid = csv_path.stem
            if sid in seen:
                continue
            if sid == self.session_id:
                continue  # still being written
            # Avoid reading multi‑MB recordings just to count lines.
            sample_count = max(0, csv_path.stat().st_size // 64)
            out.append(
                {
                    "session_id": sid,
                    "participant_alias": "anonymous",
                    "sample_count": sample_count,
                    "experiment_protocol": "manual",
                    "notes": "csv only (no metadata json)",
                }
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
