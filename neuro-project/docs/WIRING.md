# Wiring (ESP32-only, hardware revision 1)

**Contract:** [EEG_Hardware_Cursor.md](../../EEG_Hardware_Cursor.md) at repo root  
**Full ADS1015 checklist:** [ADS1015_WIRING.md](ADS1015_WIRING.md)

## Signal path

AD8232 OUT → 1 kΩ → ADS1015 A0 → 10 nF (103) to GND.  
Optional LM358 buffer is **not** connected to A0 in the primary path.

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
| GPIO26 | NPN base via 1 kΩ (buzzer low-side switch) |

NPN: emitter GND, collector to buzzer (−). Base 10 kΩ to GND is **optional** (firmware holds GPIO26 low at boot). Buzzer (+) to suitable supply. **Active buzzer** only; no flyback diode.

**ADS1015 signal (direct path):** AD8232 OUT → 1 kΩ → A0, with 10 nF (103) from A0 to GND.

## ADC settings (firmware)

- ADS1015 `GAIN_ONE` (±4.096 V scale; input must stay 0–3.3 V)
- Conversion rate 1600 SPS; host stream target **500 Hz**
- Serial **115200** — CSV `timestamp_us,raw,voltage,lead_off`

Expect `# ADS1015 detected at 0x48` after power-on.