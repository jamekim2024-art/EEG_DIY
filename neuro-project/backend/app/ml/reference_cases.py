"""Educational reference EEG sessions (synthetic only — not clinical diagnoses).

Bundles CSV+JSON under data/reference/ for compare playback and optional ML
training alongside your own recordings.
"""

from __future__ import annotations

import csv
import json
import math
import random
import threading
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Dict, List, Tuple

from backend.app.config import REFERENCE_DIR, ensure_data_dirs
from backend.app.logging_setup import get_logger
from backend.app.storage.session_paths import session_csv_path, session_meta_path

log = get_logger(__name__)

REFERENCE_DATA_VERSION = 2
DISCLAIMER = (
    "Synthetic teaching profiles inspired by common research themes. "
    "Not real patient data and not for diagnosis."
)


@dataclass(frozen=True)
class ReferenceCase:
    case_id: str
    title: str
    category: str
    description: str
    # Per-band amplitude multipliers (delta, theta, alpha, beta, gamma)
    band_gain: Tuple[float, float, float, float, float]
    burst_rate_hz: float = 0.0  # occasional transients (epilepsy-style demo)
    alpha_asymmetry: float = 0.0  # slow L/R wander for mood-style demos


REFERENCE_CASES: Tuple[ReferenceCase, ...] = (
    ReferenceCase(
        "ref_neurotypical",
        "Neurotypical baseline",
        "control",
        "Balanced resting rhythms — useful as a comparison anchor.",
        (1.0, 1.0, 1.0, 1.0, 1.0),
    ),
    ReferenceCase(
        "ref_autism_pattern",
        "Autism spectrum (literature-style pattern)",
        "neurodevelopmental",
        "Elevated low-frequency power and less dominant alpha — an educational caricature, not ASD diagnosis.",
        (1.1, 1.35, 0.78, 0.92, 1.15),
        burst_rate_hz=0.04,
    ),
    ReferenceCase(
        "ref_adhd_pattern",
        "ADHD (theta/beta-style pattern)",
        "attention",
        "Stronger theta with moderate beta — often discussed in ADHD EEG literature (synthetic only).",
        (1.0, 1.45, 0.95, 1.1, 1.0),
    ),
    ReferenceCase(
        "ref_anxiety_pattern",
        "Anxiety / hyperarousal",
        "affect",
        "Elevated beta and faster spectral edge — illustrative hyperarousal profile.",
        (0.95, 1.05, 0.9, 1.4, 1.05),
    ),
    ReferenceCase(
        "ref_depression_pattern",
        "Depression (alpha asymmetry demo)",
        "affect",
        "Slow alpha amplitude imbalance — teaching aid for frontal alpha asymmetry ideas.",
        (1.05, 1.1, 1.2, 0.85, 0.9),
        alpha_asymmetry=0.35,
    ),
    ReferenceCase(
        "ref_bipolar_manic_pattern",
        "Bipolar — manic phase (educational)",
        "affect",
        "High beta/gamma with reduced alpha stability — synthetic manic-phase sketch.",
        (0.9, 0.95, 0.75, 1.35, 1.25),
    ),
    ReferenceCase(
        "ref_ptsd_pattern",
        "PTSD / hypervigilance",
        "stress",
        "Beta lift and jittery background — not trauma data, only a classroom comparison.",
        (1.0, 1.15, 0.85, 1.3, 1.1),
        burst_rate_hz=0.03,
    ),
    ReferenceCase(
        "ref_epilepsy_spike_demo",
        "Epilepsy — spike-wave demo",
        "neurological",
        "Occasional sharp deflections for artifact/spike awareness training — not clinical EEG.",
        (1.05, 1.1, 0.9, 1.0, 1.0),
        burst_rate_hz=0.12,
    ),
    ReferenceCase(
        "ref_sleep_deprivation",
        "Sleep deprivation",
        "sleep",
        "More delta/theta — drowsy comparison for eyes-open vs closed trials.",
        (1.35, 1.4, 1.05, 0.75, 0.7),
    ),
    ReferenceCase(
        "ref_migraine_interictal",
        "Migraine — interictal (educational)",
        "neurological",
        "Mild high-frequency emphasis — interictal literature sketch only.",
        (1.0, 1.05, 0.95, 1.05, 1.25),
    ),
)

# Short blocks at REF_FS so the library stays small enough to list and train quickly.
REF_FS = 100.0
TRAINING_BLOCKS: Tuple[Tuple[str, float], ...] = (
    ("REST", 4.0),
    ("EYES_OPEN", 6.0),
    ("EYES_CLOSED", 6.0),
    ("BLINK", 4.0),
    ("EYES_OPEN", 6.0),
    ("EYES_CLOSED", 6.0),
    ("REST", 4.0),
)

_GEN_LOCK = threading.Lock()
_GEN_STARTED = False


def _manifest_path() -> Path:
    return REFERENCE_DIR / "manifest.json"


def list_case_catalog() -> List[Dict[str, object]]:
    return [
        {
            "case_id": c.case_id,
            "title": c.title,
            "category": c.category,
            "description": c.description,
            "disclaimer": DISCLAIMER,
        }
        for c in REFERENCE_CASES
    ]


def _bands_for_label(label: str) -> Dict[str, float]:
    if label == "EYES_CLOSED":
        return {"delta": 0.6, "theta": 0.9, "alpha": 1.5, "beta": 0.7, "gamma": 0.6}
    if label == "EYES_OPEN":
        return {"delta": 0.55, "theta": 0.75, "alpha": 0.85, "beta": 1.15, "gamma": 1.0}
    if label == "BLINK":
        return {"delta": 0.5, "theta": 0.6, "alpha": 0.7, "beta": 1.0, "gamma": 0.85}
    return {"delta": 1.1, "theta": 1.2, "alpha": 0.9, "beta": 0.75, "gamma": 0.65}


def _tone_uv(band: str, t: float, amp: float, phase: float) -> float:
    f = {"delta": 2.0, "theta": 6.0, "alpha": 10.0, "beta": 20.0, "gamma": 36.0}[band]
    return amp * math.sin(2 * math.pi * f * t + phase)


class _ReferenceSynth:
    def __init__(self, case: ReferenceCase, seed: int) -> None:
        self.case = case
        self.rng = random.Random(seed)
        self._phases = {b: self.rng.uniform(0, 2 * math.pi) for b in ("delta", "theta", "alpha", "beta", "gamma")}
        self._blink_t = 1.0
        self._next_blink = self.rng.uniform(1.0, 2.5)
        self._burst_t = 0.0

    def sample(self, t: float, label: str) -> float:
        bands = _bands_for_label(label)
        dg, tg, ag, bg, gg = self.case.band_gain
        uv = 0.0
        uv += _tone_uv("delta", t, 18.0 * bands["delta"] * dg, self._phases["delta"])
        uv += _tone_uv("theta", t, 14.0 * bands["theta"] * tg, self._phases["theta"])
        asym = 1.0 + self.case.alpha_asymmetry * math.sin(2 * math.pi * 0.03 * t)
        uv += _tone_uv("alpha", t, 22.0 * bands["alpha"] * ag * asym, self._phases["alpha"])
        uv += _tone_uv("beta", t, 12.0 * bands["beta"] * bg, self._phases["beta"])
        uv += _tone_uv("gamma", t, 8.0 * bands["gamma"] * gg, self._phases["gamma"])
        uv += 14.0 * self.rng.gauss(0.0, 0.35)

        if label == "BLINK":
            if t >= self._next_blink:
                self._blink_t = t
                self._next_blink = t + self.rng.uniform(1.8, 3.2)
            dt = t - self._blink_t
            if 0.0 <= dt < 0.18:
                uv += 260.0 * 0.5 * (1 - math.cos(2 * math.pi * dt / 0.18))

        if self.case.burst_rate_hz > 0.0 and self.rng.random() < self.case.burst_rate_hz / REF_FS:
            uv += self.rng.choice([-1.0, 1.0]) * self.rng.uniform(120.0, 320.0)

        return 1.65 + uv * 1e-6


def expected_label_counts(fs: float = REF_FS) -> Dict[str, int]:
    counts = {"BLINK": 0, "EYES_OPEN": 0, "EYES_CLOSED": 0, "REST": 0}
    for label, seconds in TRAINING_BLOCKS:
        counts[label] = counts.get(label, 0) + int(seconds * fs)
    return counts


def _write_case_csv(case: ReferenceCase) -> Tuple[int, float]:
    fs = float(REF_FS)
    seed = sum(ord(c) for c in case.case_id)
    synth = _ReferenceSynth(case, seed)
    path = REFERENCE_DIR / f"{case.case_id}.csv"
    trial = 0
    sample_idx = 0
    fields = [
        "timestamp_device_us",
        "timestamp_host",
        "raw_adc",
        "voltage",
        "lead_off",
        "session_id",
        "trial_id",
        "stimulus_id",
        "stimulus_label",
    ]
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        for label, seconds in TRAINING_BLOCKS:
            trial += 1
            trial_id = f"t{trial:02d}"
            n = int(seconds * fs)
            for _ in range(n):
                t = sample_idx / fs
                v = synth.sample(t, label)
                writer.writerow(
                    {
                        "timestamp_device_us": int(t * 1_000_000),
                        "timestamp_host": "",
                        "raw_adc": int((v / 4.096) * 2048),
                        "voltage": f"{v:.6f}",
                        "lead_off": 0,
                        "session_id": case.case_id,
                        "trial_id": trial_id,
                        "stimulus_id": label,
                        "stimulus_label": label,
                    }
                )
                sample_idx += 1

    duration = sample_idx / fs
    meta = {
        "session_id": case.case_id,
        "started_at": datetime.now(timezone.utc).isoformat(),
        "ended_at": datetime.now(timezone.utc).isoformat(),
        "sampling_rate": fs,
        "hardware_version": "reference_synthetic",
        "participant_alias": case.title,
        "experiment_protocol": "reference_case",
        "notes": f"{case.description} {DISCLAIMER}",
        "sample_count": sample_idx,
        "duration_seconds": round(duration, 2),
        "label_counts": expected_label_counts(fs),
        "is_reference": True,
        "reference_category": case.category,
        "reference_title": case.title,
        "reference_disclaimer": DISCLAIMER,
    }
    session_meta_path(case.case_id).write_text(json.dumps(meta, indent=2), encoding="utf-8")
    return sample_idx, duration


def _cases_missing() -> List[ReferenceCase]:
    missing: List[ReferenceCase] = []
    for case in REFERENCE_CASES:
        csv_path = REFERENCE_DIR / f"{case.case_id}.csv"
        meta_path = REFERENCE_DIR / f"{case.case_id}.json"
        if not csv_path.is_file() or not meta_path.is_file():
            missing.append(case)
    return missing


def ensure_reference_cases(force: bool = False) -> None:
    """Write any missing reference files. Existing files are left alone unless force=True."""
    ensure_data_dirs()
    targets = list(REFERENCE_CASES) if force else _cases_missing()
    if not targets:
        return

    for case in targets:
        try:
            _write_case_csv(case)
        except OSError:
            log.warning("Could not write reference case %s", case.case_id, exc_info=True)

    manifest = _manifest_path()
    try:
        manifest.parent.mkdir(parents=True, exist_ok=True)
        manifest.write_text(
            json.dumps(
                {
                    "version": REFERENCE_DATA_VERSION,
                    "disclaimer": DISCLAIMER,
                    "cases": [c.case_id for c in REFERENCE_CASES],
                    "updated_at": datetime.now(timezone.utc).isoformat(),
                },
                indent=2,
            ),
            encoding="utf-8",
        )
    except OSError:
        log.warning("Could not write reference manifest", exc_info=True)
    log.info("Reference case library refreshed (%d profiles)", len(REFERENCE_CASES))


def schedule_reference_cases() -> None:
    """Generate missing files off the request thread so dataset pages stay responsive."""
    global _GEN_STARTED
    if not _cases_missing():
        return
    with _GEN_LOCK:
        if _GEN_STARTED:
            return
        _GEN_STARTED = True

    def _run() -> None:
        global _GEN_STARTED
        try:
            ensure_reference_cases()
        finally:
            with _GEN_LOCK:
                _GEN_STARTED = False

    threading.Thread(target=_run, daemon=True, name="reference-cases").start()


def reference_catalog_row(case: ReferenceCase) -> dict:
    meta_path = REFERENCE_DIR / f"{case.case_id}.json"
    meta: dict = {}
    if meta_path.is_file():
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError, ValueError):
            meta = {}
    fs = float(meta.get("sampling_rate") or REF_FS)
    counts = meta.get("label_counts") or expected_label_counts(fs)
    sample_count = int(meta.get("sample_count") or sum(counts.values()))
    return {
        "session_id": case.case_id,
        "participant_alias": meta.get("participant_alias") or case.title,
        "sample_count": sample_count,
        "started_at": meta.get("started_at"),
        "ended_at": meta.get("ended_at"),
        "experiment_protocol": "reference_case",
        "notes": meta.get("notes") or f"{case.description} {DISCLAIMER}",
        "sampling_rate": fs,
        "duration_seconds": meta.get("duration_seconds") or round(sample_count / fs, 2),
        "label_counts": counts,
        "labeled_rows": sum(int(v) for v in counts.values()),
        "is_reference": True,
        "reference_category": case.category,
        "reference_title": case.title,
        "files_ready": (REFERENCE_DIR / f"{case.case_id}.csv").is_file(),
    }


def list_reference_training_rows() -> List[dict]:
    return [reference_catalog_row(case) for case in REFERENCE_CASES]