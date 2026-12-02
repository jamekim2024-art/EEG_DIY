"""When (and how many times) to pulse the hardware buzzer as an audio cue.

The participant cannot read the screen with eyes closed, so every change that
needs them to act is announced by beeps:

* manual label change away from EYES_CLOSED -> 1 beep ("open your eyes")
* experiment stimulus onset                 -> 1 beep ("do the task now")
* experiment stimulus end (recovery)        -> 2 beeps ("stop, relax")
* experiment finished / stopped             -> 3 beeps
"""

from __future__ import annotations

CUE_GAP_S = 0.92  # firmware cue ~800 ms; gap so multi-beep recovery/done is distinct

EXPERIMENT_PHASE_BEEPS = {
    "stimulus": 1,
    "recovery": 2,
    "done": 3,
    "stopped": 3,
}


def should_pulse_label_buzzer(previous: str, new: str) -> bool:
    return previous == "EYES_CLOSED" and new != "EYES_CLOSED"


def experiment_phase_beeps(phase: str) -> int:
    return EXPERIMENT_PHASE_BEEPS.get(phase, 0)
