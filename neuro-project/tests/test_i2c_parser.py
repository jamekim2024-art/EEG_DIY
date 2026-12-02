from backend.app.acquisition.parser import parse_firmware_diag


def test_i2c_pins_diag():
    d = parse_firmware_diag("# i2c_pins sda=GPIO21 scl=GPIO22 hz=100000")
    assert d is not None
    assert "i2c_diag" in d
    assert "GPIO21" in d["i2c_diag"]


def test_i2c_last_scan_diag():
    d = parse_firmware_diag("# i2c_last_scan count=0")
    assert d is not None
    assert d["i2c_diag"].startswith("i2c_last_scan")


def test_status_heartbeat_waiting_ads():
    d = parse_firmware_diag("# status ads=0 fallback=0 lead=0")
    assert d == {"ads_detected": False, "fallback_mode": False, "lead_off": False}