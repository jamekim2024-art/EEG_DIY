# Wiring (ESP32-only, hardware revision 2)

**Contract:** [EEG_Hardware_Cursor.md](../../EEG_Hardware_Cursor.md) at repo root  
**Full ADS1015 checklist:** [ADS1015_WIRING.md](ADS1015_WIRING.md)

## Signal path

**On the built board: TO CONFIRM** (see [ADS1015_WIRING.md](ADS1015_WIRING.md#signal-path-to-confirm)). The contract gives:

AD8232 OUT → 1 kΩ → ADS1015 A0, with 10 nF ceramic (103) from A0 to GND.  
Optional LM358 buffer is **not** connected to A0 in the primary path.

Capacitors: 10 nF (103) from A0 to GND, 0.47 µF from 3V3 to GND, 0.1 µF between LM358 pins 8 and 4.

## ESP32 pin map

| ESP32 | Connect to |
|-------|------------|
| 3.3 V | AD8232 3.3 V, ADS1015 VDD |
| GND | AD8232 GND, ADS1015 GND/ADDR (ADDR → GND = 0x48) |
| GPIO21 | ADS1015 SDA |
| GPIO22 | ADS1015 SCL |
| GPIO32 | AD8232 LO+ |
| GPIO33 | AD8232 LO− |
| GPIO27 | AD8232 SDN (HIGH = sensor enabled) |
| GPIO25 | LED anode via 330 Ω (cathode GND) |
| GPIO26 | Buzzer NPN base via 1 kΩ (see below) |

### Active buzzer + NPN (default firmware = DC drive)

```
ESP32 3.3V (or 5V) ──► buzzer (+)
buzzer (−)         ──► NPN collector  (side pin)
NPN emitter        ──► ESP32 GND
GPIO26 ── 1 kΩ ──► NPN base (middle pin)
NPN base ── 10 kΩ ──► GND   (optional)
```

**Common mistake (silent):** collector to GND and emitter to buzzer (−). That is backwards — the load must be on the **collector**, emitter on **GND**.

**If it only beeps when you touch the 1 kΩ (base) to buzzer (−):** the NPN+buzzer are OK. The other end of the 1 kΩ is not on **GPIO26**, or that pin is not HIGH. Connect 1 kΩ → pin silk **26 / D26**. During **Test buzzer**, GPIO26 should measure ~3.3 V for ~3 s.

**Quick bench check:** temporarily take the 1 kΩ off GPIO26 and touch that free end to **3.3 V**. Continuous beep = hardware OK; silence = still a collector/emitter or buzzer supply problem.

Passive piezo only (no NPN): GPIO26 → piezo → GND, and rebuild with `-DBUZZER_DRIVE_DC=0` for a 2700 Hz tone.

**ADS1015 signal (contract path, TO CONFIRM):** AD8232 OUT → 1 kΩ → A0, with 10 nF (103) from A0 to GND.

## ADC settings (firmware)

- ADS1015 `GAIN_ONE` (±4.096 V scale; input must stay 0–3.3 V)
- Conversion rate 1600 SPS; host stream target **500 Hz**
- Serial **460800** — CSV `timestamp_us,raw,voltage,lead_off`
- No samples without the ADS1015; the test wave runs only after `cmd testwave on`
- LED: electrode contact only; fast blink = ADS1015 missing

Expect `# ADS1015 detected at 0x48` after power-on.