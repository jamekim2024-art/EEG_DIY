# EEG/ECG prototype — hardware contract (revision 2)

## Scope and safety
Synthetic-signal bench testing only. Never attach this breadboard to a person, even on battery power. This is not a validated EEG or medical device. AD8232 is an ECG front end; its onboard filters may attenuate EEG bands. The circuit has been built on a breadboard, but its electrical safety has not been checked by a qualified person (see Build status). Assumptions: classic ESP32-WROOM DevKit, ADS1015 breakout, AD8232 breakout, LM358P DIP-8, NPN transistor, active buzzer, capacitor marking 103 (10 nF). Confirm exact part markings and ratings before powering.

## Build status (updated 28 December 2026)
- Built: the ESP32, AD8232, ADS1015, LED and buzzer circuit is assembled on a breadboard. Which signal path to A0 the board uses is TO CONFIRM (see [ADS1015_WIRING.md](neuro-project/docs/ADS1015_WIRING.md)).
- Participants: 20 people were planned, reduced to 16 because of electrode cost. Recordings were saved for 14 adults, including the researcher. No recording was saved for the other two. This was not a safety test or a validation.
- Recordings: the 21 files on the project computer were checked in full on 30 December 2026. 8 hold a firmware test wave (three different versions), 5 hold a signal made by software, and 8 hold no usable data. No body signal was found in any of them. File list: [analysis/README.md](analysis/README.md). These are not the study's files (confirmed by the researcher). The recordings of the 14 adults are stored elsewhere and have not been checked; what they contain is TO CONFIRM.
- Study data: all values in the study tables and charts are simulated. They were generated from the firmware test signal (`mode=fallback`), not from brain recordings.
- Power: the laptop ran on battery with the charger not connected. The circuit has no electrical isolation, so battery power does not make it safe to connect to a person.
- Not done yet: electrical safety review (isolation, leakage current, power), calibration to microvolts at the electrodes, and comparison with a known EEG device.
- Until the safety review is done, do not connect the device to anyone else.

## Wiring netlist (power OFF during assembly)
Use red for 3.3 V, black for GND, orange for 5 V, green for analog, blue for SDA and yellow for SCL. Breadboard rails may be split; check continuity. GPIO numbers are not physical header positions.

| From | To | Notes |
|---|---|---|
| ESP32 3V3 | AD8232 3.3V; ADS1015 VDD | Never apply 5 V to these pins |
| ESP32 GND | AD8232 GND; ADS1015 GND; LM358 pin 4; LED cathode; NPN emitter | Common ground |
| GPIO21 | ADS1015 SDA | I2C, pull-ups to 3.3 V if not on module |
| GPIO22 | ADS1015 SCL | I2C, pull-ups to 3.3 V if not on module |
| ADS1015 ADDR | GND | Address 0x48 |
| GPIO32 | AD8232 LO+ | Input |
| GPIO33 | AD8232 LO- | Input |
| GPIO27 | AD8232 SDN | Output HIGH enables sensor; if module ties SDN high, leave GPIO27 disconnected |
| AD8232 OUT | 1 kΩ resistor, then ADS1015 A0 | Primary acquisition path |
| A0 | 103 ceramic capacitor, other leg GND | 10 nF; nonpolar |
| 3V3 | 0.47 µF capacitor, other leg GND | Near AD8232; positive to 3V3 if polarized |
| GPIO25 | 330 Ω resistor, then LED anode | Cathode to GND |
| GPIO26 | 1 kΩ resistor, then NPN base | Verify transistor pinout |
| NPN base | 10 kΩ to GND (optional) | Recommended; current firmware also uses GPIO26 pulldown at boot |
| NPN collector | Buzzer negative | Low-side switch |
| Buzzer positive | Supply matching buzzer rating | **Active buzzer** (built-in oscillator): no flyback diode |
| LM358 pin 8 | Regulated 5 V bench rail | Common ground with ESP32; do not feed 5 V to GPIO |
| LM358 pin 8 | 0.1 µF capacitor, other leg pin 4 | Decoupling; observe polarity if applicable |
| LM358 pin 3 | AD8232 OUT | Optional parallel buffer experiment |
| LM358 pin 2 | LM358 pin 1 | Unity gain feedback |
| LM358 pin 1 | Test point only | Do not connect to ADC until voltage range verified and protection designed |
| LM358 pin 5 | GND | Unused amplifier input |
| LM358 pin 6 | LM358 pin 7 | Unused amplifier feedback |

ADS1015 A1/A2/A3/ALRT: unconnected. AD8232 electrode connector: no human connection; use a suitable isolated simulator per module documentation. LM358 is optional; its output is not in the primary ADC path because of clipping and overvoltage concerns. The 1 kΩ/10 nF filter cutoff is approximately 15.9 kHz; it is not an EEG anti-alias filter.

## Assembly and test order
1. Disconnect power. Identify board labels and transistor datasheet. Establish ground and 3.3 V rails; check for shorts.
2. Connect ADS1015 power, ADDR and I2C. Power on without other loads and scan for 0x48. Power off again.
3. Wire AD8232, capacitors and A0 filter. Check the ADC input stays between GND and 3.3 V. Use synthetic input only.
4. Wire LED, then transistor and buzzer. Test each separately; confirm buzzer current and base drive are compatible. Keep buzzer wiring away from analog input.
5. Add optional LM358 across breadboard center gap, notch up. Pins 1–4 run down left, 8–5 down right. Verify 5 V rail and buffer output with a meter. Keep output disconnected from ADC.
6. Verify sampling with a known safe synthetic waveform, then check dashboard, FFT and alert behavior. Do not claim brain-wave detection from this test.

## Cursor AI firmware and application notes
- Preserve the pin map above. Use Arduino ESP32 or adapt the existing framework after inspecting repository; do not overwrite working code blindly.
- Initialize Wire.begin(21,22); ADS1015 address 0x48; PGA ±4.096 V (2 mV/count); ADC inputs still limited to 0–3.3 V. Set ADC conversion rate 1600 SPS and target acquisition 500 Hz using monotonic timestamps. Record actual timing and dropped samples.
- GPIO32/33 inputs; GPIO27 output HIGH only if wired; GPIO25/26 outputs LOW at boot. Treat lead-off as invalid acquisition when asserted; simulator behavior depends on module.
- Read A0; preserve raw counts and volts; remove DC offset digitally. Do not assume electrode gain or convert to input microvolts without calibration. Implement optional digital 0.5–45 Hz bandpass and 50 Hz interference rejection if appropriate. Digital filtering cannot undo aliasing; validate analog bandwidth separately.
- FFT: 512 samples, Hann window, actual sampling frequency; resolution about 0.98 Hz at 500 Hz. Compute band power (delta 0.5–4, theta 4–8, alpha 8–13, beta 13–30, gamma 30–45 Hz) with nonoverlapping boundaries. Flag limited low-frequency resolution. Do not infer mental state or diagnosis.
- Stream batches over Wi-Fi/WebSocket with timestamp, sequence, raw count, voltage, lead-off flags, sample rate, clipping flag and source (ads1015 or test_wave). Separate acquisition from networking using a bounded queue. Dashboard shows waveform, spectrum, band powers, connection status and test-mode label.
- LED indicates electrode contact only; a fast blink means the ADS1015 is missing. Buzzer is a short nonblocking test/status alert only; avoid activating during sensitive measurements. No medical alarm claims.
- Existing LCD: model and interface unknown. Preserve existing working LCD code; if I2C, verify voltage and address before sharing bus.
- Acceptance: I2C scan succeeds; known synthetic frequencies match FFT within bin resolution; no unexplained clipping; sample timing measured; disconnect/reconnect handled; LED and buzzer respond to test commands; no human testing.
