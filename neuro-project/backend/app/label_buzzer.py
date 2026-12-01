"""When to pulse the hardware buzzer on recording label changes."""

from __future__ import annotations

CUE_TARGETS = frozenset({"BLINK", "EYES_OPEN"})


def should_pulse_label_buzzer(previous: str, new: str) -> bool:
    return previous == "EYES_CLOSED" and new in CUE_TARGETS