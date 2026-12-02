"""Controlled experiment manager.

Each trial runs baseline -> stimulus -> recovery. Phase changes are reported via
``on_phase`` so the runtime can label recorded samples and sound buzzer cues
(the participant cannot see the screen with eyes closed).
"""

from __future__ import annotations

import random
import threading
import time
import uuid
from dataclasses import dataclass, asdict
from typing import Callable, Dict, List, Optional

from backend.app.experiments.event_marker import EventMarkerStore
from backend.app.experiments.protocols import INSTRUCTIONS, MAX_EXPERIMENT_TRIALS, PROTOCOLS, ProtocolConfig
from backend.app.logging_setup import get_logger

log = get_logger(__name__)

# on_phase(phase, condition, trial_id); phase is baseline|stimulus|recovery|done
PhaseCallback = Callable[[str, str, str], None]


@dataclass
class TrialState:
    trial_id: str
    condition: str
    phase: str
    trial_number: int
    total_trials: int
    remaining_seconds: float
    phase_seconds: float
    instruction: str


class ExperimentManager:
    def __init__(
        self,
        on_update: Optional[Callable[[Dict], None]] = None,
        on_phase: Optional[PhaseCallback] = None,
    ) -> None:
        self.on_update = on_update
        self.on_phase = on_phase
        self.marker_store = EventMarkerStore()
        self._thread: Optional[threading.Thread] = None
        self._stop = threading.Event()
        self.active = False
        self.session_id: Optional[str] = None
        self.protocol: Optional[ProtocolConfig] = None
        self.current: Optional[TrialState] = None
        self._trial_results: List[Dict] = []
        self._planned_total: int = 0
        self._schedule: List[str] = []

    def start(self, protocol_name: str = "eyes_open_vs_closed", session_id: Optional[str] = None) -> None:
        if protocol_name not in PROTOCOLS:
            raise ValueError(f"Unknown protocol: {protocol_name} (choose {', '.join(PROTOCOLS)})")
        self.stop()
        self.session_id = session_id or uuid.uuid4().hex[:12]
        self.protocol = PROTOCOLS[protocol_name]
        self.active = True
        self._stop.clear()
        self.marker_store.clear()
        self._trial_results.clear()
        self._schedule.clear()
        self._planned_total = 0
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        was_active = self.active
        self._stop.set()
        if self._thread and self._thread is not threading.current_thread():
            self._thread.join(timeout=2.0)
        self._thread = None
        self.active = False
        self.current = None
        if was_active:
            self._notify_phase("stopped", "", "")

    def get_state(self) -> Dict:
        return {
            "active": self.active,
            "session_id": self.session_id,
            "protocol": self.protocol.name if self.protocol else None,
            "conditions": list(self.protocol.conditions) if self.protocol else [],
            "trial_cap": MAX_EXPERIMENT_TRIALS,
            "total_trials_planned": self._planned_total,
            "trials": [
                {"trial_number": i + 1, "condition": cond}
                for i, cond in enumerate(self._schedule)
            ],
            "current": asdict(self.current) if self.current else None,
            "events": self.marker_store.list_events(),
            "trials_completed": len(self._trial_results),
        }

    def _notify_phase(self, phase: str, condition: str, trial_id: str) -> None:
        if self.on_phase:
            try:
                self.on_phase(phase, condition, trial_id)
            except Exception:
                log.exception("Experiment phase callback failed (phase=%s)", phase)

    def _run_phase(
        self, state: TrialState, seconds: float, marker: str, phase: str, instruction: str
    ) -> None:
        state.phase = phase
        state.instruction = instruction
        state.phase_seconds = seconds
        state.remaining_seconds = seconds
        self.current = state
        # Marker is stamped at phase onset so it lines up with the recorded samples.
        self.marker_store.add(marker, state.trial_id, self.session_id or "", phase, instruction)
        self._notify_phase(phase, state.condition, state.trial_id)
        if self.on_update:
            self.on_update(asdict(state))
        end = time.time() + seconds
        while not self._stop.is_set():
            remaining = end - time.time()
            if remaining <= 0:
                break
            state.remaining_seconds = remaining
            if self.on_update:
                self.on_update(asdict(state))
            self._stop.wait(min(0.1, remaining))

    def _run(self) -> None:
        assert self.protocol is not None
        p = self.protocol
        schedule: List[str] = []
        for cond in p.conditions:
            schedule.extend([cond] * p.trials_per_condition)
        random.shuffle(schedule)
        if len(schedule) > MAX_EXPERIMENT_TRIALS:
            schedule = schedule[:MAX_EXPERIMENT_TRIALS]
        self._schedule = list(schedule)
        self._planned_total = len(schedule)
        total = self._planned_total

        for idx, condition in enumerate(schedule, start=1):
            if self._stop.is_set():
                break
            state = TrialState(
                trial_id=uuid.uuid4().hex[:8],
                condition=condition,
                phase="baseline",
                trial_number=idx,
                total_trials=total,
                remaining_seconds=p.baseline_seconds,
                phase_seconds=p.baseline_seconds,
                instruction="",
            )
            self._run_phase(state, p.baseline_seconds, "BASELINE", "baseline", "REST / BASELINE — get ready")
            if self._stop.is_set():
                break
            instr = INSTRUCTIONS.get(condition, condition.replace("_", " "))
            self._run_phase(state, p.stimulus_seconds, condition, "stimulus", instr)
            if self._stop.is_set():
                break
            self._run_phase(state, p.recovery_seconds, "REST", "recovery", "RECOVERY — eyes open, relax")
            if self._stop.is_set():
                break
            self._trial_results.append({"trial_id": state.trial_id, "condition": condition})

        finished = not self._stop.is_set()
        self.active = False
        self.current = None
        if finished:
            self._notify_phase("done", "", "")
