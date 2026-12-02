"""Parse ESP32 serial lines into sample records."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Optional

CSV_RE = re.compile(
    r"^(?P<ts>\d+),(?P<raw>-?\d+),(?P<voltage>-?\d+\.?\d*),(?P<lead>[01])$"
)
PLOTTER_RE = re.compile(
    r"^voltage:(?P<voltage>-?\d+\.?\d*),raw:(?P<raw>-?\d+),lead_off:(?P<lead>[01])$"
)
STATUS_RE = re.compile(
    r"#\s*status\s+ads=(?P<ads>[01])\s+fallback=(?P<fb>[01])\s+lead=(?P<lead>[01])",
    re.IGNORECASE,
)


@dataclass
class Sample:
    timestamp_device_us: int
    raw_adc: int
    voltage: float
    lead_off: bool
    timestamp_host: Optional[float] = None
    session_id: Optional[str] = None
    trial_id: Optional[str] = None
    stimulus_id: Optional[str] = None
    stimulus_label: Optional[str] = None


def parse_firmware_diag(line: str) -> Optional[dict]:
    """Interpret ESP32 '#' lines for ADS1015 presence. Returns None if unrelated."""
    text = line.strip()
    if not text.startswith("#"):
        return None
    lower = text.lower()

    m = STATUS_RE.search(text)
    if m:
        return {
            "ads_detected": m.group("ads") == "1",
            "fallback_mode": m.group("fb") == "1",
            "lead_off": m.group("lead") == "1",
        }

    ads_ok = (
        "mode=ads" in lower
        or "ads1015 detected" in lower
        or "switching to real adc" in lower
        or "ads1015 recovered" in lower
        or "ads1015 ready" in lower
    )
    if ads_ok:
        return {"ads_detected": True, "fallback_mode": False}
    if "mode=fallback" in lower:
        return {"ads_detected": False, "fallback_mode": True}
    ads_missing = (
        "mode=waiting_ads" in lower
        or "ads1015 not found" in lower
        or "using synthetic fallback" in lower
    )
    if ads_missing:
        return {"ads_detected": False, "fallback_mode": True}
    if "i2c_pins" in lower or "i2c_last_scan" in lower or "i2c scan" in lower or "i2c device at" in lower:
        return {"i2c_diag": text.lstrip("#").strip()}
    return None


def parse_line(line: str) -> Optional[Sample]:
    """Parse one serial line. Returns None for diagnostics or malformed data."""
    line = line.strip()
    if not line or line.startswith("#"):
        return None

    m = CSV_RE.match(line)
    if m:
        return Sample(
            timestamp_device_us=int(m.group("ts")),
            raw_adc=int(m.group("raw")),
            voltage=float(m.group("voltage")),
            lead_off=m.group("lead") == "1",
        )

    m = PLOTTER_RE.match(line)
    if m:
        return Sample(
            timestamp_device_us=0,
            raw_adc=int(m.group("raw")),
            voltage=float(m.group("voltage")),
            lead_off=m.group("lead") == "1",
        )

    return None