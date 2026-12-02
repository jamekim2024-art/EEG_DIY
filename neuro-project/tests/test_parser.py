import numpy as np
import pytest

from backend.app.acquisition.parser import parse_firmware_diag, parse_line
from backend.app.config import config


def test_parse_csv_line():
    s = parse_line("1234567,812,1.624000,0")
    assert s is not None
    assert s.timestamp_device_us == 1234567
    assert s.raw_adc == 812
    assert abs(s.voltage - 1.624) < 1e-6
    assert s.lead_off is False


def test_parse_plotter_line():
    s = parse_line("voltage:1.624000,raw:812,lead_off:0")
    assert s is not None
    assert s.voltage == 1.624


def test_ignore_diagnostic():
    assert parse_line("# heartbeat") is None


def test_malformed():
    assert parse_line("not,data") is None


def test_diag_ads_detected_heartbeat():
    d = parse_firmware_diag("# heartbeat samples=2500 mode=ads addr=0x48")
    assert d == {"ads_detected": True, "fallback_mode": False}


def test_diag_ads_detected_boot():
    d = parse_firmware_diag("# ADS1015 detected at 0x48 SDA=GPIO21 SCL=GPIO22")
    assert d == {"ads_detected": True, "fallback_mode": False}


def test_diag_waiting_ads_heartbeat():
    d = parse_firmware_diag("# heartbeat samples=2500 mode=waiting_ads")
    assert d == {"ads_detected": False, "fallback_mode": False}


def test_diag_status_line():
    d = parse_firmware_diag("# status ads=1 fallback=0 lead=0")
    assert d == {"ads_detected": True, "fallback_mode": False, "lead_off": False}
    d2 = parse_firmware_diag("# status ads=0 fallback=0 lead=1")
    assert d2 == {"ads_detected": False, "fallback_mode": False, "lead_off": True}


def test_diag_unrelated():
    assert parse_firmware_diag("# Sample rate target: 250 Hz") is None
    assert parse_firmware_diag("123,1,1.0,0") is None
