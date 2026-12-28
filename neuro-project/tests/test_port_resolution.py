"""A saved COM port that is no longer plugged in must not block the ESP32."""

from types import SimpleNamespace

import pytest

from backend.app import firmware_upload as fw


def _port(device, description):
    return SimpleNamespace(device=device, description=description, manufacturer="", hwid="")


INTEL = _port("COM4", "Intel(R) Active Management Technology - SOL (COM4)")
ESP32 = _port("COM5", "Silicon Labs CP210x USB to UART Bridge")
MEGA = _port("COM6", "Arduino Mega 2560")
BLUETOOTH = _port("COM7", "Standard Serial over Bluetooth link (COM7)")


@pytest.fixture
def plug(monkeypatch):
    def _plug(*ports):
        monkeypatch.setattr(fw.serial.tools.list_ports, "comports", lambda: list(ports))

    return _plug


def test_missing_port_switches_to_esp32(plug):
    plug(INTEL, ESP32, BLUETOOTH)
    assert fw.resolve_upload_port("COM6") == "COM5"


def test_present_port_is_respected(plug):
    plug(ESP32, MEGA)
    assert fw.resolve_upload_port("COM6") == "COM6"


def test_no_request_uses_esp32(plug):
    plug(INTEL, ESP32, MEGA)
    assert fw.resolve_upload_port(None) == "COM5"


def test_missing_port_never_switches_to_unrecognised_board(plug):
    plug(INTEL, MEGA)
    with pytest.raises(fw.FirmwareUploadError, match="COM5 not found"):
        fw.resolve_upload_port("COM5")


def test_missing_port_with_two_adapters_asks_user(plug):
    plug(ESP32, _port("COM9", "USB-SERIAL CH340"))
    with pytest.raises(fw.FirmwareUploadError, match="COM6 not found"):
        fw.resolve_upload_port("COM6")


def test_intel_port_still_rejected(plug):
    plug(INTEL, ESP32)
    with pytest.raises(fw.FirmwareUploadError, match="not the ESP32"):
        fw.resolve_upload_port("COM4")
