# Analysis

## How the paper's signals were made

- **ChatGPT was used to prepare the four-minute signals in the paper.** They are not recordings of a person.
- The program that made the synthetic traces (seed 2026) **is not in this repository**. Those numbers cannot be reproduced from here, and nothing in this folder tries to recreate them.
- No body signal was found in the 21 recording files on the project computer (see below).

## test_wave_check.py

Recalculates the firmware test wave of the study version from the formula in `fallbackSample()` at commit 9181364 (tag `study-version`). It needs numpy (2.0 or newer) and scipy.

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

## What the 21 local recording files hold

All rows of the 21 CSV files in `neuro-project/data/raw` were read on 30 December 2026. The files themselves are not in git.

| File | Rows | Content |
|---|---|---|
| `17c7654fb95f` | 176,823 | Firmware test wave of `study-version`, in the whole file (443 Hz average) |
| `30cedf947240` | 47,792 | Older firmware test wave: 10 Hz, 1.65 V +/- 0.04 V |
| `3f6574268962` | 53,469 | Same older wave |
| `724c779448d3` | 336 | Same older wave |
| `8ee1bfc5e7dd` | 3,866 | Same older wave |
| `c640c387607d` | 1,016 | Same older wave |
| `df31f0bcbe4a` | 1,997 | Same older wave, at 250 samples per second |
| `a225054e72dd` | 802 | Another older firmware wave: 10 Hz, 1.65 V +/- 0.00016 V |
| `95d5310e9006` | 934,441 | Made by software: 10 Hz, 1.61-1.69 V, with nearly flat parts |
| `e00eab364005` | 264,352 | Made by software: 1.650 V, changes below 0.001 V |
| `fba7594a062b` | 2,497 | Made by software: 40 Hz, 1.65 V +/- 0.5 V |
| `testlabel01` | 2,000 | Software test file (values up to 6.55 V) |
| `_test_playback` | 2,500 | Software test file (10 Hz, +/- 0.001 V) |
| `b0a475b7505e` | 1 | One row only |
| `62d4e840fc46` | 0 | Damaged: only null bytes |
| `52759f011827` | 0 | Empty file |
| `21e19841029f`, `28d9257598b3`, `4a87811d30e9`, `ab488c21956c`, `e0f430b49092` | 0 | Header only |

How they were identified:

- **Firmware waves:** compared with the formulas in `main.cpp`. The +/- 0.04 V wave is in commit 859e3d8 and the +/- 0.00016 V wave in commit 5257d77.
- **Made by software:** `95d5310e9006`, `e00eab364005` and `fba7594a062b` have time steps of 2000 microseconds with almost no variation, unlike the ESP32 files. This is an inference; the files do not name their source.

These are not the study's files (confirmed by the researcher on 30 December 2026). **TO CONFIRM:** what the study's recordings contain. Commit c6a95ac added saved feature files for 22 other sessions. Their recordings are not on this computer, and the feature files hold no data windows, so their content could not be checked. Whether those 22 sessions are the study's recordings is also TO CONFIRM.
