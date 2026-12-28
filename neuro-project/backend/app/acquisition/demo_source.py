"""Synthetic demo signal source."""

from __future__ import annotations

import math
import random
import threading
import time
from typing import Callable, Optional

from backend.app.acquisition.base_source import BaseSignalSource
from backend.app.acquisition.parser import Sample
from backend.app.acquisition.sample_buffer import SampleBuffer
from backend.app.acquisition.signal_source import DEMO
from backend.app.config import config


class DemoSyntheticSource(BaseSignalSource):
    """Software-only generator for pipeline demo (SIMULATION MODE)."""

    MODES = ("alpha", "beta", "gamma", "theta", "delta", "blink", "noise")

    # Rhythm amplitudes (µV peak) per mode, layered on a 1/f ("pink") EEG
    # background so every band carries some power — a pure sine would put
    # 100 % of the power in one band, which is not what real EEG looks like.
    #            (centre Hz, jitter Hz, amplitude µV)
    RHYTHMS = {
        "alpha": [(10.0, 0.6, 28.0), (6.0, 0.5, 8.0), (20.0, 2.0, 6.0)],
        "beta": [(20.0, 3.0, 22.0), (10.0, 0.6, 6.0), (6.0, 0.5, 5.0)],
        "gamma": [(40.0, 2.5, 22.0), (20.0, 3.0, 8.0), (10.0, 0.6, 5.0)],
        "theta": [(6.0, 0.6, 28.0), (10.0, 0.6, 7.0), (20.0, 2.0, 4.0)],
        "delta": [(2.0, 0.5, 35.0), (6.0, 0.5, 7.0), (10.0, 0.6, 5.0)],
        "blink": [(10.0, 0.6, 10.0), (20.0, 3.0, 6.0)],
        "noise": [(10.0, 0.6, 6.0)],
    }
    BACKGROUND_UV = 22.0  # rms of the pink background
    BIAS_V = 1.65

    def __init__(
        self,
        mode: str = "alpha",
        buffer: Optional[SampleBuffer] = None,
        on_sample: Optional[Callable[[Sample], None]] = None,
    ) -> None:
        self.mode = mode if mode in self.MODES else "alpha"
        self.buffer = buffer or SampleBuffer()
        self.on_sample = on_sample
        self._thread: Optional[threading.Thread] = None
        self._stop = threading.Event()
        self._connected = False
        self._t0 = 0.0
        self._sample_idx = 0
        self._reset_state(seed=None)

    def _reset_state(self, seed: Optional[int]) -> None:
        self._rng = random.Random(seed)
        self._pink = [0.0] * 7
        self._phases: dict = {}
        self._envelopes: dict = {}
        self._next_blink_t = 1.0 + self._rng.uniform(0.0, 1.5)
        self._drift = 0.0

    @property
    def connected(self) -> bool:
        return self._connected

    @property
    def ads_detected(self) -> bool:
        return True

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._connected = True
        self._t0 = time.time()
        self._sample_idx = 0
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=2.0)
        self._connected = False

    def read_sample(self) -> Optional[Sample]:
        recent = self.buffer.get_recent(0.01)
        return recent[-1] if recent else None

    def set_mode(self, mode: str) -> None:
        if mode in self.MODES:
            self.mode = mode
            self._phases.clear()
            self._envelopes.clear()

    def _pink_sample(self) -> float:
        """Paul Kellet's economical pink-noise filter (unit-ish variance)."""
        w = self._rng.gauss(0.0, 1.0)
        b = self._pink
        b[0] = 0.99886 * b[0] + w * 0.0555179
        b[1] = 0.99332 * b[1] + w * 0.0750759
        b[2] = 0.96900 * b[2] + w * 0.1538520
        b[3] = 0.86650 * b[3] + w * 0.3104856
        b[4] = 0.55000 * b[4] + w * 0.5329522
        b[5] = -0.7616 * b[5] - w * 0.0168980
        out = b[0] + b[1] + b[2] + b[3] + b[4] + b[5] + b[6] + w * 0.5362
        b[6] = w * 0.115926
        return out * 0.316  # ~unit rms

    def _rhythm(self, key: int, f0: float, jitter: float, amp_uv: float, fs: float) -> float:
        # Waxing/waning amplitude and slowly wandering frequency, like real rhythms.
        env = self._envelopes.get(key, 1.0)
        env += self._rng.gauss(0.0, 0.02) + 0.002 * (1.0 - env)
        env = min(1.6, max(0.3, env))
        self._envelopes[key] = env
        f = f0 + jitter * math.sin(2 * math.pi * 0.07 * (key + 1) * self._sample_idx / fs)
        ph = self._phases.get(key, self._rng.uniform(0, 2 * math.pi)) + 2 * math.pi * f / fs
        self._phases[key] = ph % (2 * math.pi)
        return env * amp_uv * math.sin(ph)

    def _blink_uv(self, t: float) -> float:
        # ~200 ms raised-cosine EOG deflection every 2.5–4.5 s
        dur = 0.2
        if t >= self._next_blink_t + dur:
            self._next_blink_t = t + self._rng.uniform(2.5, 4.5)
        dt = t - self._next_blink_t
        if 0.0 <= dt < dur:
            return 280.0 * 0.5 * (1 - math.cos(2 * math.pi * dt / dur))
        return 0.0

    def _next_value(self) -> float:
        fs = config.sampling_rate
        t = self._sample_idx / fs
        uv = self.BACKGROUND_UV * self._pink_sample()
        for i, (f0, jit, amp) in enumerate(self.RHYTHMS.get(self.mode, [])):
            uv += self._rhythm(i, f0, jit, amp, fs)
        if self.mode == "blink":
            uv += self._blink_uv(t)
        elif self.mode == "noise":
            self._drift += self._rng.gauss(0.0, 0.4)
            self._drift *= 0.999
            uv += 35.0 * math.sin(2 * math.pi * config.mains_frequency * t)
            uv += 20.0 * self._rng.gauss(0.0, 1.0) + self._drift
        return self.BIAS_V + uv * 1e-6

    def generate(self, seconds: float, seed: Optional[int] = 0) -> list[float]:
        """Offline block of samples (no threads/sleep) — used for synthetic training."""
        self._reset_state(seed)
        self._sample_idx = 0
        out = []
        for _ in range(int(seconds * config.sampling_rate)):
            out.append(self._next_value())
            self._sample_idx += 1
        return out

    def _run(self) -> None:
        interval = 1.0 / config.sampling_rate
        next_t = time.time()
        while not self._stop.is_set():
            t = self._sample_idx / config.sampling_rate
            v = self._next_value()
            raw = int((v / 4.096) * 2048)
            sample = Sample(
                timestamp_device_us=int(t * 1_000_000),
                raw_adc=raw,
                voltage=v,
                lead_off=False,
                source=DEMO,
            )
            self.buffer.append(sample)
            if self.on_sample:
                self.on_sample(sample)
            self._sample_idx += 1
            next_t += interval
            sleep = next_t - time.time()
            if sleep > 0:
                time.sleep(sleep)
