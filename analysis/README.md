# Analysis

## How the paper's signals were made

- **ChatGPT was used to prepare the four-minute signals in the paper.** They are not recordings of a person.
- The program that made the synthetic traces (seed 2026) **is not in this repository**. Those numbers cannot be reproduced from here, and nothing in this folder tries to recreate them.
- All recordings saved in the study contain the firmware test wave, because the ADS1015 was not detected.

## test_wave_check.py

Recalculates that test wave from the formula in `fallbackSample()` at commit 9181364 (tag `study-version`). It needs numpy (2.0 or newer) and scipy.

```powershell
python analysis/test_wave_check.py
```

It makes 240 seconds at 500 and at 443 samples per second, resamples to 500 Hz, removes the mean, applies a 50 Hz notch and a 0.5-45 Hz band-pass filter, and uses Welch's method with 4-second Hann windows.

Result on 28 December 2026:

| | 500 samples/s | 443 samples/s |
|---|---|---|
| Raw range | 1.493-1.830 V | 1.493-1.830 V |
| RMS (mean removed) | 0.105 V | 0.105 V |
| Alpha share (8-13 Hz over 0.5-45 Hz) | 81.19 % | 81.14 % |
| Peak | 10.00 Hz | 8.75 Hz |

At 115200 baud the serial link carries 11520 characters per second: 460.8, 443.1 or 426.7 lines per second with 25, 26 or 27 characters per line.

The "alpha" here comes from the formula, not from a brain. The wave is built around a 10 Hz tone. When it is sent more slowly than 500 samples per second, its peak moves down in the same proportion.
