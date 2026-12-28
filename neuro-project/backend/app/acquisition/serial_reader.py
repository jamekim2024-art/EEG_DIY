"""Pyserial reader for ESP32 ADS1015 stream."""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from typing import Callable, Optional

import serial

from backend.app.acquisition.base_source import BaseSignalSource
from backend.app.acquisition.parser import Sample, parse_firmware_diag, parse_line
from backend.app.acquisition.sample_buffer import SampleBuffer
from backend.app.acquisition.signal_source import ADS1015, TEST_WAVE, UNKNOWN
from backend.app.config import config
from backend.app.logging_setup import get_logger

log = get_logger(__name__)


@dataclass
class SerialStats:
    received: int = 0
    malformed: int = 0
    plotter_lines: int = 0
    last_device_ts: int = 0
    connected: bool = False
    ads_detected: bool = False
    fallback_mode: bool = False
    effective_hz: float = 0.0
    dropped_estimate: int = 0
    lead_off_reported: Optional[bool] = None
    status_seen: bool = False
    i2c_diag: str = ""
    mode_seen: bool = False  # firmware has said which signal it is sending
    last_sample_at: float = 0.0

    @property
    def firmware_mode(self) -> str:
        """``ads``, ``test_wave``, ``no_adc`` or ``unknown`` (nothing reported yet)."""
        if not self.mode_seen:
            return "unknown"
        if self.fallback_mode:
            return "test_wave"
        return "ads" if self.ads_detected else "no_adc"

    @property
    def signal_source(self) -> str:
        return {"ads": ADS1015, "test_wave": TEST_WAVE}.get(self.firmware_mode, UNKNOWN)


class SerialADS1015Source(BaseSignalSource):
    def __init__(
        self,
        port: Optional[str] = None,
        baud: Optional[int] = None,
        buffer: Optional[SampleBuffer] = None,
        on_sample: Optional[Callable[[Sample], None]] = None,
    ) -> None:
        self.port = port or config.serial_port
        self.baud = baud or config.serial_baud
        self.buffer = buffer or SampleBuffer()
        self.on_sample = on_sample
        self.stats = SerialStats()
        self._ser: Optional[serial.Serial] = None
        self._thread: Optional[threading.Thread] = None
        self._stop = threading.Event()
        self._last_ts: Optional[int] = None
        self._io_lock = threading.Lock()
        self._last_lead_heartbeat_change: float = 0.0
        self._last_lead_heartbeat_value: Optional[bool] = None
        self._last_error_log: float = 0.0

    @property
    def connected(self) -> bool:
        return self.stats.connected

    @property
    def ads_detected(self) -> bool:
        return self.stats.ads_detected

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self.stats.ads_detected = False
        self.stats.fallback_mode = False
        self.stats.mode_seen = False
        try:
            # dsrdtr=False so CP210x does not hold ESP32 EN in reset (blank serial / ADS "off")
            self._ser = serial.Serial(
                self.port,
                self.baud,
                timeout=0.15,
                dsrdtr=False,
                rtscts=False,
            )
            self._ser.dtr = False
            self._ser.rts = False
        except (serial.SerialException, OSError, PermissionError) as exc:
            self.stats.connected = False
            self._ser = None
            if isinstance(exc, serial.SerialException):
                raise self._friendly_serial_error(exc) from exc
            raise self._friendly_serial_error(
                serial.SerialException(str(exc))
            ) from exc
        self.stats.connected = True
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    @staticmethod
    def _friendly_serial_error(exc: serial.SerialException) -> serial.SerialException:
        msg = str(exc)
        port_hint = msg.split("'")[1] if "'" in msg else "the port"
        if "Access is denied" in msg or "PermissionError" in msg:
            return serial.SerialException(
                f"{port_hint} is in use. Close the serial plotter window and any other app "
                f"using {port_hint}, then try Connect again."
            )
        if "FileNotFoundError" in msg or "cannot find the file" in msg.lower():
            return serial.SerialException(
                f"{port_hint} was not found. Check the USB cable and pick the correct COM port "
                f"in Device Manager."
            )
        return serial.SerialException(f"Cannot open serial port: {msg}")

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=2.0)
        if self._ser and self._ser.is_open:
            self._ser.close()
        self.stats.connected = False

    def read_sample(self) -> Optional[Sample]:
        recent = self.buffer.get_recent(0.01)
        return recent[-1] if recent else None

    def send_command(self, line: str) -> bool:
        if not self._ser or not self._ser.is_open:
            return False
        payload = line if line.endswith("\n") else f"{line}\n"
        try:
            with self._io_lock:
                self._ser.write(payload.encode("utf-8"))
                self._ser.flush()
            return True
        except (serial.SerialException, OSError):
            log.warning("Serial write failed (%s)", line.strip(), exc_info=True)
            return False

    def _apply_diag(self, diag: dict) -> None:
        self.stats.status_seen = True
        before = self.stats.firmware_mode
        if "i2c_diag" in diag:
            self.stats.i2c_diag = str(diag["i2c_diag"])
        if "ads_detected" in diag:
            self.stats.ads_detected = bool(diag["ads_detected"])
        if "fallback_mode" in diag:
            self.stats.fallback_mode = bool(diag["fallback_mode"])
            self.stats.mode_seen = True
        if "lead_off" in diag:
            reported = bool(diag["lead_off"])
            self.stats.lead_off_reported = reported
            self._last_lead_heartbeat_value = reported
            self._last_lead_heartbeat_change = time.time()
        if self.stats.firmware_mode != before:
            log.info("Firmware mode: %s -> %s", before, self.stats.firmware_mode)
            # Never analyse or draw two different signals as one.
            self.buffer.clear()

    def _run(self) -> None:
        assert self._ser is not None
        next_status_request = 0.0
        while not self._stop.is_set():
            try:
                if not self.stats.mode_seen and time.time() >= next_status_request:
                    next_status_request = time.time() + 1.0
                    self.send_command("# cmd status")
                raw = self._ser.readline()
                if not raw:
                    continue
                line = raw.decode("utf-8", errors="replace").strip()
                if line.startswith("#"):
                    diag = parse_firmware_diag(line)
                    if diag:
                        self._apply_diag(diag)
                    continue
                sample = parse_line(line)
                if sample is None:
                    self.stats.malformed += 1
                    continue
                if sample.timestamp_device_us == 0:
                    self.stats.plotter_lines += 1
                    continue  # plotter-only duplicate; CSV line has timestamp

                if self._last_ts is not None and sample.timestamp_device_us > self._last_ts:
                    gap_us = sample.timestamp_device_us - self._last_ts
                    expected = int(1_000_000 / config.sampling_rate)
                    if gap_us > expected * 2:
                        self.stats.dropped_estimate += int(gap_us / expected) - 1
                self._last_ts = sample.timestamp_device_us
                self.stats.last_device_ts = sample.timestamp_device_us
                self.stats.received += 1
                self.stats.last_sample_at = time.time()
                # Serial lines arrive in order, so the last reported mode applies.
                sample.source = self.stats.signal_source
                self.buffer.append(sample)
                self.stats.effective_hz = self.buffer.effective_rate_hz()
                if self.on_sample:
                    self.on_sample(sample)
            except (serial.SerialException, OSError) as exc:
                # Cable unplugged / device reset: report once and stop the reader
                # instead of spinning on a dead handle.
                log.error("Serial port %s lost: %s", self.port, exc)
                self.stats.connected = False
                break
            except Exception:
                now = time.time()
                if now - self._last_error_log > 10.0:
                    self._last_error_log = now
                    log.warning("Serial read loop error", exc_info=True)
                time.sleep(0.05)
