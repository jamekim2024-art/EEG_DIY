"""Participant codes. Recordings must never carry a person's name."""

from __future__ import annotations

import re

CODE_RE = re.compile(r"^[A-Z]{1,3}[0-9]{1,4}$")


def is_participant_code(value: object) -> bool:
    return isinstance(value, str) and bool(CODE_RE.match(value.strip().upper()))


def clean_participant_code(value: object) -> str:
    """Normalised code such as ``P01``; raises ValueError for anything else."""
    if not is_participant_code(value):
        raise ValueError("Enter a participant code such as P01 (1-3 letters, then a number). Do not use names.")
    return str(value).strip().upper()
