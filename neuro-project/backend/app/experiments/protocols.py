"""Experiment protocol definitions."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List

STIMULUS_TYPES = ("BASELINE", "EYES_OPEN", "EYES_CLOSED", "BLINK", "REST")

# Each guided run is capped at this many stimulus trials (see ExperimentManager).
MAX_EXPERIMENT_TRIALS = 20


@dataclass
class ProtocolConfig:
    name: str
    baseline_seconds: float
    stimulus_seconds: float
    recovery_seconds: float
    trials_per_condition: int
    conditions: List[str]


EYES_OPEN_CLOSED = ProtocolConfig(
    name="eyes_open_vs_closed",
    baseline_seconds=2.0,
    stimulus_seconds=5.0,
    recovery_seconds=3.0,
    trials_per_condition=10,
    conditions=["EYES_OPEN", "EYES_CLOSED"],
)

BLINK_PROTOCOL = ProtocolConfig(
    name="blink_response",
    baseline_seconds=1.0,
    stimulus_seconds=2.0,
    recovery_seconds=2.0,
    trials_per_condition=10,
    conditions=["BLINK"],
)

ALL_STATES = ProtocolConfig(
    name="all_states",
    baseline_seconds=2.0,
    stimulus_seconds=5.0,
    recovery_seconds=3.0,
    trials_per_condition=5,
    conditions=["EYES_OPEN", "EYES_CLOSED", "BLINK", "REST"],
)

PROTOCOLS: Dict[str, ProtocolConfig] = {
    p.name: p for p in (EYES_OPEN_CLOSED, BLINK_PROTOCOL, ALL_STATES)
}

# What the participant is told during the stimulus phase of each condition.
INSTRUCTIONS: Dict[str, str] = {
    "EYES_OPEN": "EYES OPEN — look at a fixed point",
    "EYES_CLOSED": "CLOSE YOUR EYES — open them at the beep",
    "BLINK": "BLINK every second until the beep",
    "REST": "RELAX — eyes open, stay still",
}
