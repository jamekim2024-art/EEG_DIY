# Paper claim checklist

> **Note added 28 December 2026.** This audit checked an **older draft**, saved on 13 December 2026. It is kept as it was. The findings below have not been re-audited against the current paper, which describes the code at commit `9181364` (tag `study-version`). Links to code lines below refer to that tag; line numbers in the current files differ. One participant name was replaced with the code P01.
>
> **What has changed since the audit**
> - **Participants:** 20 were planned, reduced to 16 because of electrode cost. Recordings were saved for 14 adults, including the researcher. No recording was saved for the other two.
> - **Recordings:** the 21 files on the project computer were checked in full on 30 December 2026. 8 hold a firmware test wave, 5 a signal made by software and 8 no usable data; none shows a body signal ([file list](analysis/README.md)). These are not the study's files: the recordings of the 14 adults are stored elsewhere, and what they contain is TO CONFIRM. This affects every row that treats a recording as a body signal.
> - **Study values:** the values in the study tables and charts are simulated, not measured. See [analysis/README.md](analysis/README.md).
> - **Power:** the laptop ran on battery with the charger not connected. The circuit has no electrical isolation. The safety warning below still applies.
> - **Hardware contract:** now revision 2, with a Build status section ([EEG_Hardware_Cursor.md](EEG_Hardware_Cursor.md)).
> - **Signal path (row H5):** still TO CONFIRM on the built board.
> - **Software after the study** (branch `post-study-fixes`, not used for the paper): the firmware sends no samples without the ADS1015 (H2); the serial speed is 460800 instead of 115200 (C1), with the real rate still to be measured; recordings save the signal source, the measured sample rate and the periods baseline, after_condition and after_nap (A3).

**Paper audited:** `Desktop/Brainwaves_to_Numbers_DIY_EEG_Study.docx`, saved 13 Dec 2026 at 22:18. No file is named "v3" and there is no .docx in this folder, so I used the newest copy. It has **not** been edited. The ¶ numbers are paragraph numbers in that file.
**Audit date:** 14 Dec 2026. Read-only: no code or paper was changed. On 26 Dec 2026 the hardware contract quote and line links were updated to match revision 2 of the contract; the findings were not re-audited.
**Tests run:** `python -m pytest -q` in `neuro-project/` gave **79 passed, 3 failed** (all 3 in `tests/test_labeled_training.py`; see row C14). I also ran direct checks of the filter, Welch and percent-change functions; their results are quoted in the Evidence column.

**Status key**
- **DONE**: the code does it, with evidence.
- **PARTIAL**: the code does some of it, or does it differently.
- **NOT DONE**: the code doesn't do it.
- **NEEDS MY CHECK**: hardware or study facts I can't see.

> **Safety (unresolved).** Your own wiring map is titled *"Bench-only wiring map"* ([EEG_Circuit.svg](EEG_Circuit.svg)). Your hardware contract says: *"Never attach this breadboard to a person, even on battery power … The circuit has been built on a breadboard, but its electrical safety has not been checked by a qualified person"* ([EEG_Hardware_Cursor.md:4](EEG_Hardware_Cursor.md:4)). It also says the electrode connector should have *"no human connection"* ([EEG_Hardware_Cursor.md:44](EEG_Hardware_Cursor.md:44)), and its acceptance list ends with *"no human testing"* ([EEG_Hardware_Cursor.md:63](EEG_Hardware_Cursor.md:63)). The paper describes recording 20 people (¶8, ¶102, ¶123-131). **No software check can show the device is safe to connect to a person.** This stays unresolved until a qualified person reviews the electrical design (isolation, leakage current, power). Do not record anyone else until then.

> **Wiring checks:** do every hardware check below with the device **unpowered, unplugged from USB, and not connected to any person**. The only powered step (row H8) uses USB power with nothing attached to a person, as in step 6 of your own test order ([EEG_Hardware_Cursor.md:52](EEG_Hardware_Cursor.md:52)).

---

## Abstract and Introduction

| No. | Paper claim | Type | Status | Evidence | What I must do |
|---|---|---|---|---|---|
| A1 | "I built the device and wrote machine learning software for it" (¶8) | Code | DONE | ML training and inference exist: [train.py:154-257](neuro-project/backend/app/ml/train.py:154), [inference.py:73-159](neuro-project/backend/app/ml/inference.py:73) | Nothing. |
| A2 | "recorded 20 participants under different conditions" (¶8) | Study | NEEDS MY CHECK | `neuro-project/data/raw` holds 15 recorded sessions (plus copies of the reference files). The aliases are subject_a, subject_b, P01, anonymous and test_sub. Only one session is longer than 2 minutes (`95d5310e9006`, 31 min), and earlier checks showed it was produced by software, not the ESP32. | Show where the 20 participants' recordings are stored. If they don't exist, change the number. |
| A3 | "compared with a changed condition … and again after a short nap" (¶8) | Study | NEEDS MY CHECK | No nap, condition or before/after fields exist in the code or the saved metadata ([recordings.py:25-36](neuro-project/backend/app/storage/recordings.py:25)). | Confirm from your own notes which recordings belong to which condition. |
| A4 | "The software filters the signal, measures the power of each brainwave band and compares it with the person's baseline" (¶9) | Code | PARTIAL | Filtering and band power: DONE ([filters.py:46-66](neuro-project/backend/app/signal_processing/filters.py:46), [band_power.py:24-45](neuro-project/backend/app/signal_processing/band_power.py:24)). Baseline comparison: NOT DONE, because `set_baseline_bands` is never called, so `baselineChange` is always empty ([inference.py:66-71](neuro-project/backend/app/ml/inference.py:66), [inference.py:145](neuro-project/backend/app/ml/inference.py:145)). | Say the baseline comparison was done outside the app (see fix list). |
| A5 | AD8232 + ADS1015 + ESP32 replace dedicated EEG hardware (¶9) | Hardware | NEEDS MY CHECK | The firmware is written for these parts ([main.cpp:9-10](neuro-project/firmware/esp32/src/main.cpp:9), [main.cpp:42](neuro-project/firmware/esp32/src/main.cpp:42)). Code can't prove which boards you built with. | Read the markings on each module (see H1-H3). |

## Section 4: Hardware

| No. | Paper claim | Type | Status | Evidence | What I must do |
|---|---|---|---|---|---|
| H1 | Amplifier is an AD8232 heart-signal amplifier (¶71) | Hardware | NEEDS MY CHECK | Your contract also calls it an ECG front end ([EEG_Hardware_Cursor.md:4](EEG_Hardware_Cursor.md:4)). | Unpowered: read the chip marking "AD8232" on the module and photograph it. |
| H2 | ADS1015 12-bit converter (¶72) | Hardware | NEEDS MY CHECK | Firmware uses `Adafruit_ADS1015` at ±4.096 V gain and 1600 samples/s ([main.cpp:42](neuro-project/firmware/esp32/src/main.cpp:42), [main.cpp:201-202](neuro-project/firmware/esp32/src/main.cpp:201)). | Read the board label (ADS1015, not ADS1115). With USB connected and nothing attached to a person, the serial monitor should show `# ADS1015 detected at 0x48`. |
| H3 | ESP32 microcontroller (¶68, Table 1) | Hardware | NEEDS MY CHECK | PlatformIO targets `esp32dev` ([platformio.ini:4](neuro-project/firmware/esp32/platformio.ini:4)). | Read the module marking (ESP32-WROOM-32). |
| H4 | Parts and prices in Table 1: 3 electrodes, AD8232, ADS1015, ESP32, battery, wires, buzzer, NPN transistor (¶73-93) | Hardware | NEEDS MY CHECK | Your wiring contract also lists an LM358, LED, resistors and capacitors ([EEG_Hardware_Cursor.md:4](EEG_Hardware_Cursor.md:4), [EEG_Hardware_Cursor.md:18-42](EEG_Hardware_Cursor.md:18)). Table 1 lists a "battery", but ¶121 says the device was USB-powered. | Count the parts on the board against receipts. Say what the battery powered, or remove it from the table. |
| H5 | Wiring matches Figure 2, "wiring map from the project repository" (¶94, App. C ¶263) | Hardware | NEEDS MY CHECK | The netlist is in [EEG_Hardware_Cursor.md:18-42](EEG_Hardware_Cursor.md:18) and [WIRING.md:11-23](neuro-project/docs/WIRING.md:11). **The repository contradicts itself:** [ADS1015_WIRING.md:53-55](neuro-project/docs/ADS1015_WIRING.md:53) sends LM358 pin 1 into ADS1015 A0, but [EEG_Hardware_Cursor.md:40](EEG_Hardware_Cursor.md:40) and [WIRING.md:8-9](neuro-project/docs/WIRING.md:8) say the LM358 must **not** feed A0. | Unpowered and disconnected: use a multimeter's continuity mode on every row of the netlist (3V3, GND, GPIO21/22/32/33/27/25/26, OUT → 1 kΩ → A0, 10 nF A0 → GND). Record which signal path your board actually uses. |
| H6 | "electrodes pick up … an amplifier enlarges it, filters remove noise, a converter turns it into numbers" (¶68) | Hardware | NEEDS MY CHECK | The only analog filter in the documented path is 1 kΩ/10 nF, with a cutoff around 15.9 kHz. That is **not** an EEG anti-aliasing filter ([EEG_Hardware_Cursor.md:44](EEG_Hardware_Cursor.md:44)). The other filtering is digital (row C2). | Check what filters are fitted on your AD8232 module (see its datasheet and markings). |
| H7 | "The ESP32 manages the synchronization between the hardware and the software" (¶68) | Code | PARTIAL | The ESP32 stamps each sample with its own clock ([main.cpp:284-291](neuro-project/firmware/esp32/src/main.cpp:284)). The PC then adds its own arrival time ([sample_buffer.py:23-27](neuro-project/backend/app/acquisition/sample_buffer.py:23)). The two clocks are never synchronized. | Reword to "the ESP32 timestamps each sample". |
| C1 | "The ESP32 samples the signal 500 times per second" (¶72) | Code | PARTIAL | The firmware targets 500 Hz ([main.cpp:21-22](neuro-project/firmware/esp32/src/main.cpp:21)) and the software assumes 500 ([config.py:21](neuro-project/backend/app/config.py:21)). But the 115200-baud link ([platformio.ini:6](neuro-project/firmware/esp32/platformio.ini:6)) can't carry 500 lines/s of about 26 bytes each. ESP32-streamed files in `data/raw` ran at 434-443 Hz. Recordings always store 500 regardless ([recordings.py:78](neuro-project/backend/app/storage/recordings.py:78)). `EEG_DIY.ino` runs at 250 Hz ([EEG_DIY.ino:30](EEG_DIY.ino:30)). | Do row H8, then report the measured rate. |
| H8 | Sample rate actually achieved | Hardware | NEEDS MY CHECK | The dashboard shows `sample_rate_hz`, measured from arrival times ([service.py:597](neuro-project/backend/app/service.py:597), [sample_buffer.py:103-112](neuro-project/backend/app/acquisition/sample_buffer.py:103)). The firmware prints `# heartbeat samples=N` every 5 s ([main.cpp:517-521](neuro-project/firmware/esp32/src/main.cpp:517)). | USB only, **no electrodes on any person**: flash `neuro-project/firmware/esp32`, open the serial monitor for 60 s, and divide the change in `samples=` by the elapsed seconds. Also confirm it says `mode=ads`, not `mode=fallback`. |
| H9 | Power through USB from a laptop running on its own battery, charger unplugged (¶121) | Hardware / Safety | NEEDS MY CHECK (unresolved) | Your contract forbids connecting a person "even on battery power" ([EEG_Hardware_Cursor.md:4](EEG_Hardware_Cursor.md:4)). There is no isolation in the netlist. | Describe the setup exactly as it was. Don't claim it was safe. See the Safety box above. |
| H10 | Modular parts can be swapped or reused; USB power only (¶232-233) | Hardware | NEEDS MY CHECK | Not checkable from code. | Confirm the modules are on headers or a breadboard, not soldered. |
| H11 | Records from "only a few points"; three electrodes (¶228, Table 1) | Hardware | PARTIAL | The firmware reads only ADC channel A0 ([main.cpp:503](neuro-project/firmware/esp32/src/main.cpp:503)), so the data is **one channel**. The AD8232 uses 3 electrodes (two signal and one reference). | Say "one channel from three electrodes". |

## Section 4.2: Software

| No. | Paper claim | Type | Status | Evidence | What I must do |
|---|---|---|---|---|---|
| C2 | Python FastAPI backend, React dashboard, C++ firmware (¶97) | Code | DONE | [main.py:78](neuro-project/backend/app/main.py:78), [main.tsx:47-55](neuro-project/frontend/src/main.tsx:47) (React + TypeScript), [platformio.ini:2-5](neuro-project/firmware/esp32/platformio.ini:2) (Arduino C++). 79 backend tests pass. | Optionally add "TypeScript". |
| C3 | "The software saves each recording" (¶97) | Code | DONE | One CSV per session (timestamp, raw, voltage, lead_off, label, trial) plus a JSON metadata file written on stop ([recordings.py:84-140](neuro-project/backend/app/storage/recordings.py:84)). Test `test_lifespan_shutdown_flushes_recording` passed. | Nothing. |
| C4 | Data flow: ESP32 → computer → dashboard (¶68, ¶97) | Code | DONE | USB serial text lines → parser ([serial_reader.py:137-178](neuro-project/backend/app/acquisition/serial_reader.py:137)) → WebSocket JSON about 15 times a second ([websocket.py:33-54](neuro-project/backend/app/api/websocket.py:33)) → React. Parser tests passed. | Nothing. |
| C5 | "compares new recordings with the person's baseline" (¶97) | Code | NOT DONE | Same as A4: no baseline is ever set ([inference.py:66-71](neuro-project/backend/app/ml/inference.py:66)). | Fix the sentence (fix list #3). |
| C6 | ML classifies windows into three states (eyes open, eyes closed, rest) using Extra Trees, chosen over logistic regression and SVM (¶98) | Code | PARTIAL | Four classes are defined, including BLINK ([schemas.py:30](neuro-project/backend/app/ml/schemas.py:30)). Three models are compared and the best is chosen automatically on every retrain ([train.py:46-79](neuro-project/backend/app/ml/train.py:46), [train.py:173-190](neuro-project/backend/app/ml/train.py:173)). The saved model is Extra Trees with 3 classes, **balanced accuracy 0.449** (chance is 0.333) and training accuracy 0.983 ([model_metadata.json](neuro-project/data/models/model_metadata.json)). It was trained on data that appears to be synthetic or replayed. | Report the accuracy honestly, or remove the claim (fix list #7). |
| C7 | "filtering, signal quality checks" (¶99, Table 8 ¶224) | Code | DONE | 0-100 quality score ([signal_quality.py:8-42](neuro-project/backend/app/signal_processing/signal_quality.py:8)). | Nothing. |

## Section 5: Method

| No. | Paper claim | Type | Status | Evidence | What I must do |
|---|---|---|---|---|---|
| S1 | 20 volunteers in 4 groups with the ages and genders in Table 2 (¶102-118) | Study | NEEDS MY CHECK | The code stores no age, gender or group (only `participant_alias`, [recordings.py:31](neuro-project/backend/app/storage/recordings.py:31)). | Check against your signed forms and notes. |
| S2 | Each participant agreed after an explanation and could stop at any time (¶120) | Study | NEEDS MY CHECK | Appendix A is a blank form. | Confirm you have signed forms (and parent forms for under-18s), and say who approved the study, if anyone. |
| S3 | "quiet room with the same electrode positions" (¶123) | Study | NEEDS MY CHECK | Not in the data. | Confirm from your notes. |
| S4 | Baseline 5 min, after-condition 5 min (¶123, ¶127) | Study / Code | NEEDS MY CHECK (code: PARTIAL) | The app has no 5-minute timer. Guided trials last 2 + 5 + 3 s with at most 20 trials (about 3.3 min) ([protocols.py:11](neuro-project/backend/app/experiments/protocols.py:11), [protocols.py:24-49](neuro-project/backend/app/experiments/protocols.py:24), [manager.py:135-139](neuro-project/backend/app/experiments/manager.py:135)). "Start recording" runs until you stop it. **No 5-minute sessions exist in `data/raw`.** | Show the recordings, or change the durations. |
| S5 | Electrode placement: yellow electrode mid-forehead two finger widths above the eyebrows, others behind the ears (¶124) | Hardware / Study | NEEDS MY CHECK | Not checkable from code. | Confirm from your notes or photos. No new placement on anyone until the safety question is resolved. |
| S6 | Click "Start Experiment" (¶126) | Code | NOT DONE | No such button exists. The buttons are "Start recording" and "Start Eyes open / closed / Blink / All states" ([DashboardSidebar.tsx:266](neuro-project/frontend/src/components/DashboardSidebar.tsx:266), [DashboardSidebar.tsx:307](neuro-project/frontend/src/components/DashboardSidebar.tsx:307)). | Use the real button name. |
| S7 | "stop the experiment and save the volunteer's baseline for later comparison" (¶127) | Code | NOT DONE | There is no save-baseline feature. Stopping saves a CSV and JSON only ([recordings.py:131-140](neuro-project/backend/app/storage/recordings.py:131)). | Reword (fix list #6). |
| S8 | After-condition recording includes eyes-open, eyes-closed and blinking tasks (¶128) | Code | DONE | The "All states" protocol has EYES_OPEN, EYES_CLOSED, BLINK and REST ([protocols.py:42-49](neuro-project/backend/app/experiments/protocols.py:42)). The test `test_all_protocols_registered` passed. | Confirm you actually ran it (Study). |
| S9 | Nap of [30 to 60] minutes, then a 5-minute recording (¶129) | Study | NEEDS MY CHECK | The paper still has a placeholder. No nap data is in `data/raw`. | Fill in the real nap length, or remove the step. |
| S10 | "Compare both new recordings with the baseline" (¶130) | Code | NOT DONE | See A4. | Say how you did it (tool). |
| S11 | No caffeine, energy drinks, alcohol or smoking (¶132) | Study | NEEDS MY CHECK | Appendix B asks about caffeine. | Confirm from completed questionnaires. |
| S12 | Stress ratings 1-10 (Table 4, App. B) | Study | NEEDS MY CHECK | The code has no stress field. | Show the completed questionnaires. |
| S13 | Air and loud-sound windows excluded (asked in your request; **not mentioned in the paper**) | Code / Study | NOT DONE (code) / NEEDS MY CHECK | No code detects or flags air movement or sound. The only flags are lead-off, clipping, movement and blink ([artifacts.py:62-113](neuro-project/backend/app/signal_processing/artifacts.py:62)). | If you removed these by hand, describe how. If you didn't, don't claim it. |

## Section 5.4: Data analysis

| No. | Paper claim | Type | Status | Evidence | What I must do |
|---|---|---|---|---|---|
| C8 | 0.5-45 Hz band-pass, fourth-order Butterworth (¶134, ¶72) | Code | DONE | `butter(4, [0.5, 45])` ([filters.py:11-20](neuro-project/backend/app/signal_processing/filters.py:11)). Direct test: 4 filter sections; −3.01 dB at 0.5 Hz and 45 Hz, 0 dB at 10 Hz. Applied forward and backward on analysis windows ([inference.py:84](neuro-project/backend/app/ml/inference.py:84)). | Optionally add "applied forward and backward (zero-phase)". |
| C9 | 50 Hz notch filter (¶134, Table 8) | Code | DONE | `iirnotch(50, Q=30)` ([filters.py:23-27](neuro-project/backend/app/signal_processing/filters.py:23), [config.py:28-29](neuro-project/backend/app/config.py:28)). Direct test: −240 dB at 50 Hz, −2.3 dB at 49 and 51 Hz. | Optionally add "Q = 30". |
| C10 | Bands δ 0.5-4, θ 4-8, α 8-13, β 13-30, γ 30-45 Hz (¶134) | Code | DONE | [config.py:31-35](neuro-project/backend/app/config.py:31). The 5 `test_band_dominance` tests passed (2, 6, 10, 20 and 35 Hz tones each land in the right band). | Nothing. |
| C11 | Clipping: more than 0.5% of samples at ≤0.02 V or ≥3.25 V (¶135) | Code | DONE | [artifacts.py:20-22](neuro-project/backend/app/signal_processing/artifacts.py:20), [artifacts.py:75-77](neuro-project/backend/app/signal_processing/artifacts.py:75). `test_clipping_at_rail` passed. | Nothing. |
| C12 | Blinks 0.05-0.6 s, more than 6 × noise, at least 40 µV at the converter input; longer deflections = movement (¶135) | Code | DONE | [artifacts.py:24-30](neuro-project/backend/app/signal_processing/artifacts.py:24), [artifacts.py:91-112](neuro-project/backend/app/signal_processing/artifacts.py:91). Movement means longer than 0.6 s. A fourth flag, lead-off, also exists ([artifacts.py:67-68](neuro-project/backend/app/signal_processing/artifacts.py:67)). `test_recent_blink_detected`, `test_step_is_movement_not_blink` and `test_lead_off_artifact` passed. | Say "four problems" (include lead-off). |
| C13 | Flagged windows left out of averages (¶135 placeholder; Table 8 "Flagged affected windows") | Code | NOT DONE | Flags are shown but **not** excluded. Band power keeps updating during lead-off, movement and blinks ([inference.py:86-89](neuro-project/backend/app/ml/inference.py:86)). During clipping the previous values are reused ([service.py:428-430](neuro-project/backend/app/service.py:428)). Experiment summaries average every window ([service.py:292-304](neuro-project/backend/app/service.py:292), [summary.py:40-45](neuro-project/backend/app/experiments/summary.py:40)). Only ML training drops lead-off and clipped data ([dataset.py:94-96](neuro-project/backend/app/ml/dataset.py:94), [dataset.py:133-135](neuro-project/backend/app/ml/dataset.py:133)). | Fill the placeholder truthfully (fix list #5). |
| C14 | Welch's method, FFT on overlapping 2-second segments, averaged (¶136) | Code | DONE | `nperseg = 2·fs`, 50% overlap, Hann window ([psd.py:19-29](neuro-project/backend/app/signal_processing/psd.py:19)), applied to 6 s windows ([config.py:45](neuro-project/backend/app/config.py:45)). Direct test: 0.5 Hz bin spacing, which means 2 s segments. An independent recalculation matched the app to within 0.001%. | Optionally add "Hann window, 50% overlap, 6-second windows". |
| C15 | Each person compared with their own baseline before comparing people (¶137) | Code / Study | NOT DONE (code) / NEEDS MY CHECK | The code has no per-person or between-person comparison. | Say which tool you used, if you did this. |
| C16 | Change (%) = (new − baseline) ÷ baseline × 100; example 20 → 15 = −25% (¶138-139) | Code | PARTIAL | The example arithmetic is right (`percent_change(15, 20)` = −25.0). But the app divides by `max(abs(baseline), 1e-6)` ([normalization.py:8-10](neuro-project/backend/app/signal_processing/normalization.py:8)). Direct test: `percent_change(2e-9, 1e-9)` gives **0.1%** instead of 100%. A zero baseline gives 500,000,000%. Real band powers here are about 1e-9 V², so the app's percent is wrong, and the dashboard never uses it anyway (row A4). | State the tool you used and how you handled a zero baseline (fix list #4). |

## Section 6: Results

| No. | Paper claim | Type | Status | Evidence | What I must do |
|---|---|---|---|---|---|
| R1 | "Each value in the tables is a group average" (¶141) | Code / Study | NOT DONE (code) | The code has no groups ([recordings.py:25-36](neuro-project/backend/app/storage/recordings.py:25)). | Say the tool used, and fill the tables from real data. |
| R2 | Alpha and beta before, after and after nap, by group (Table 3) | Study | NEEDS MY CHECK | The table is empty. The app gives per-window band power only. | Fill from real recordings only. |
| R3 | Beta/alpha ratio before, after and after nap (Table 4) | Code / Study | NOT DONE (code) | No beta/alpha ratio exists in the code (repo-wide search). The ML uses log α/β, which is a different measure ([features.py:121](neuro-project/backend/app/signal_processing/features.py:121)). | Calculate it outside the app and say so. |
| R4 | Recovery after nap, ages and genders (Tables 5-7) | Study | NEEDS MY CHECK | Empty tables; no supporting data in the repo. | Fill from real data, or remove. |
| R5 | Existing saved results reflect real recordings | Study | NOT DONE | Earlier analysis: no CSV in `data/raw` matches real ADS1015 output. `17c7654fb95f` is the firmware's fallback sine ([main.cpp:303-318](neuro-project/firmware/esp32/src/main.cpp:303)). `95d5310e9006` has software-generated timestamps ([playback_source.py:143-146](neuro-project/backend/app/acquisition/playback_source.py:143)). Some files contain ADC counts above the chip's maximum of 2047. | Don't use these files for results. |

## Sections 8-11, References and Appendices

| No. | Paper claim | Type | Status | Evidence | What I must do |
|---|---|---|---|---|---|
| E1 | Blinks and movement: "Flagged affected windows in software" (Table 8) | Code | PARTIAL | Flagged: DONE (C12). Excluded: NOT DONE (C13). | Add "but not removed from averages". |
| E2 | Mains noise: "Used a 50 Hz notch filter" (Table 8) | Code | DONE | See C9. | Nothing. |
| E3 | Poor contact: cleaned skin with sanitizer (Table 8) | Study | NEEDS MY CHECK | Lead-off is detected in software ([main.cpp:353-375](neuro-project/firmware/esp32/src/main.cpp:353)). | Confirm from your notes. |
| E4 | ML "can classify a state wrongly" (¶225) | Code | DONE | 45% balanced accuracy (C6). | Nothing. |
| E5 | Code at github.com/jamekim2024-art/EEG_DIY (App. D) | Code | DONE | `git remote -v` gives this URL. | Make sure the repository is public if reviewers need it. |
| E6 | Appendix E raw data table | Study | NOT DONE | The table is empty. | Fill from real recordings. |
| T1 | ML training is covered by passing tests | Code | PARTIAL | `test_train_synthetic_models` passes. **3 tests in `tests/test_labeled_training.py` fail:** the test patches `dataset.RAW_DIR` ([test_labeled_training.py:41-48](neuro-project/tests/test_labeled_training.py:41)), but the dataset code finds files through `session_paths`, which still uses the real `RAW_DIR` ([session_paths.py:7-14](neuro-project/backend/app/storage/session_paths.py:7)). | Fix the test (or the path lookup) before claiming the labeled training is tested. |

---

## Claims to fix or remove before publishing (most serious first)

1. **Human recordings with a bench-only device** (¶8, ¶102, ¶121, ¶123-131). Your own documents forbid connecting a person, and safety is unresolved.
   *Corrected sentence:* "The device's wiring documentation marks it as a bench-only prototype without electrical isolation or safety testing; [state exactly what was done with participants and what safeguards were used]." Get a qualified review before any further recording.
2. **"I recorded 20 participants" with no matching data** (¶8, ¶102, Tables 2-7, App. E). The repo holds no 20-person or 5-minute recordings, and the existing files appear synthetic.
   *Corrected sentence:* "I recorded [number] participants; the recordings are stored at [location]." Otherwise remove the results claims until the data exists.
3. **The software compares with the baseline** (¶9, ¶97, ¶130).
   *Corrected sentence:* "The software saves each recording as a CSV file and measures the power of each band; I compared each recording with that person's baseline afterwards in [tool]."
4. **Percent change** (¶137-139). The app's version is wrong for small band powers, and the dashboard never shows it.
   *Corrected sentence:* "Change (%) was calculated in [tool] as (new − baseline) ÷ baseline × 100; when a baseline value was zero, the change was reported as undefined."
5. **Flagged windows excluded** (¶135 placeholder, Table 8).
   *Corrected sentence:* "The software flagged these windows on the dashboard but did not remove them from the band-power averages; [describe any manual exclusion, including air and loud-sound periods]."
6. **5-minute recordings, the "Start Experiment" button and the "save baseline" step** (¶123, ¶126-127).
   *Corrected sentence:* "I clicked 'Start recording', recorded for 5 minutes timed by [method], then clicked 'Stop recording'; the software saved the session as a CSV file, which I used as the baseline."
7. **ML description** (¶98).
   *Corrected sentence:* "The machine learning part sorts 2-second windows into eyes open, eyes closed, rest and blink. It compares logistic regression, a support vector machine and Extra Trees using cross-validation that holds out whole trials; Extra Trees scored best, with 45% balanced accuracy against 33% chance, so it is not yet reliable."
8. **Sample rate** (¶72).
   *Corrected sentence:* "The firmware targets 500 samples per second; because the 115200-baud USB link limits throughput, the measured rate was about [rate from H8] samples per second."
9. **Group averages, beta/alpha ratio and per-person comparison** (¶137, ¶141, Table 4).
   *Corrected sentence:* "I exported each recording's band powers and calculated beta/alpha ratios, per-person changes and group averages in [tool]."
10. **Battery in Table 1 vs USB power in ¶121.** Make the power description consistent: "[Describe what the battery powered, or remove it from Table 1]."
11. **Synchronization and channel count** (¶68, ¶228).
    *Corrected sentences:* "The ESP32 reads the converter and timestamps each sample." / "My device records one channel from three electrodes."

*Items 3-8 are the same corrections you approved earlier. A tracked-changes copy containing them passed validation, but it is **not** saved over your paper, because this request said not to edit it. It is still in the scratchpad.*
