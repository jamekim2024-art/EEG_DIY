"""Recalculate the firmware test wave of commit 9181364 (tag "study-version").

The wave comes from fallbackSample() in neuro-project/firmware/esp32/src/main.cpp.
Nothing here is a measurement; the script only repeats a formula.

Run:  python analysis/test_wave_check.py
"""

from fractions import Fraction

import numpy as np
from scipy import signal

SECONDS = 240
TARGET_FS = 500


def test_wave(n: int) -> np.ndarray:
    """Voltage of n consecutive samples, in 32-bit floats like the ESP32.

    The phase step is fixed at 1/500 s in the firmware, whatever the real rate is.
    """
    f = np.float32
    pi2 = f(2.0) * f(np.pi)
    step = pi2 * f(10.0) * (f(1.0) / f(500))
    phase = f(0.0)
    phases = np.empty(n, dtype=np.float32)
    for i in range(n):
        phase = f(phase + step)
        if phase > pi2:
            phase = f(phase - pi2)
        phases[i] = phase
    ac = f(0.12) * np.sin(phases) + f(0.06) * np.sin(phases * f(2.0)) + f(0.04) * np.sin(phases * f(0.6))
    return (f(1.65) + ac).astype(float)


def analyse(real_fs: int) -> None:
    raw = test_wave(SECONDS * real_fs)
    ratio = Fraction(TARGET_FS, real_fs)
    # padtype="mean" avoids a false step at both ends, where the wave sits near 1.65 V.
    x = raw if ratio == 1 else signal.resample_poly(raw, ratio.numerator, ratio.denominator, padtype="mean")
    x = x - x.mean()
    b, a = signal.iirnotch(50, 30, TARGET_FS)
    x = signal.filtfilt(b, a, x)
    sos = signal.butter(4, [0.5, 45], btype="bandpass", fs=TARGET_FS, output="sos")
    x = signal.sosfiltfilt(sos, x)
    freqs, psd = signal.welch(x, TARGET_FS, window="hann", nperseg=4 * TARGET_FS)
    total = (freqs >= 0.5) & (freqs <= 45)
    alpha = (freqs >= 8) & (freqs <= 13)
    share = np.trapezoid(psd[alpha], freqs[alpha]) / np.trapezoid(psd[total], freqs[total])
    peak = freqs[total][np.argmax(psd[total])]
    print(f"{real_fs} samples per second, {SECONDS} s")
    print(f"  raw range    {raw.min():.3f} to {raw.max():.3f} V")
    print(f"  RMS          {raw.std():.4f} V raw (mean removed), {x.std():.4f} V filtered")
    print(f"  alpha share  {100 * share:.2f} %")
    print(f"  peak         {peak:.2f} Hz")


if __name__ == "__main__":
    for rate in (500, 443):
        analyse(rate)
    print("Serial limit at 115200 baud (11520 characters per second)")
    for chars in (25, 26, 27):
        print(f"  {chars} characters per line: {11520 / chars:.1f} lines per second")
