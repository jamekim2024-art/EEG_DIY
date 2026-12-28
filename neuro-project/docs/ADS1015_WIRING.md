# ADS1015 wiring checklist (ESP32)

If serial shows **`# ERROR: ADS1015 not found`** (no samples are sent, the LED blinks fast) or the dashboard says **ADS1015: Not detected**, check every row below.

Educational prototype only — not a medical device. Bench-only: do not connect it to a person.

---

## ADS1015 → ESP32 (required)

| ADS1015 pin | Connect to | Notes |
|-------------|------------|--------|
| **VDD** | ESP32 **3.3 V** pin | Never 5 V on the ADS1015 |
| **GND** | ESP32 **GND** | Must share ground with ESP32, AD8232, LM358 |
| **SDA** | ESP32 **GPIO21** | Do not swap with SCL |
| **SCL** | ESP32 **GPIO22** | |
| **ADDR** | **GND** | I2C address = **0x48** (firmware default) |
| **A0** | AD8232 **OUTPUT** | Path **TO CONFIRM**, see [Signal path](#signal-path-to-confirm) |
| **A1, A2, A3** | *(leave unconnected)* | |

### Capacitors

| Part | Connection |
|------|------------|
| 10 nF ceramic (103) | Between **A0** and **GND** |
| 0.47 µF | Between **3V3** and **GND** |
| 0.1 µF | Between LM358 **pin 8** and **pin 4** |

### I2C pull-ups (if scan finds nothing)

Many breakouts have pull-ups already. If **I2C scan: no devices found**, add:

| From | To |
|------|-----|
| **4.7 kΩ** | SDA → 3.3V |
| **4.7 kΩ** | SCL → 3.3V |

---

## ADDR pin → I2C address

| ADDR wired to | Address |
|---------------|---------|
| GND | **0x48** (use this) |
| VDD | 0x49 |
| SDA | 0x4A |
| SCL | 0x4B |

Firmware tries **all four** addresses automatically.

---

## Signal path: TO CONFIRM

Earlier versions of this file showed two different paths. Which one the built board uses must be checked with the power off:

- **Path 1 (contract, revision 2):** AD8232 OUTPUT → 1 kΩ → ADS1015 A0
- **Path 2:** AD8232 OUTPUT → LM358 pin 3; LM358 pins 1 and 2 tied → ADS1015 A0

Path 2 needs care: with 5 V on pin 8, the LM358 output can go above the 3.3 V limit of A0. The contract says not to connect it to the ADC until its voltage range is verified.

Same for both paths:

```
LM358 pin 8 → 5 V (if fitted)
LM358 pin 4 → GND
AD8232 3.3V → ESP32 3V3
AD8232 GND → ESP32 GND
```

---

## Quick tests

1. **Serial Monitor 460800** after reset — look for:
   - `# I2C device at 0x48` → wiring OK
   - `# I2C scan: no devices found` → power, SDA, SCL, or pull-ups
   - `# ADS1015 detected at 0x48` → ready to sample

2. **Multimeter**
   - ADS1015 VDD ≈ 3.3 V to GND
   - SDA/SCL idle ≈ 3.3 V (with pull-ups)

3. **Dashboard**
   - Connect **COM5** → System status → **ADS1015: Detected**

---

## Common mistakes

| Mistake | Symptom |
|---------|---------|
| SDA and SCL swapped | No I2C devices |
| ADDR floating (not tied to GND) | Wrong address / not found |
| No common GND | Random I2C failures |
| ADS1015 on 5 V | Chip not seen or damaged |
| Loose breadboard jumpers | Intermittent “not found” |
| Using COM4 (Intel) instead of COM5 (CP210x) | No serial / wrong port |

---

## Pin map (copy-paste)

```
ADS1015 VDD  → ESP32 3V3
ADS1015 GND  → ESP32 GND
ADS1015 SDA  → ESP32 GPIO21
ADS1015 SCL  → ESP32 GPIO22
ADS1015 ADDR → GND
ADS1015 A0   → TO CONFIRM (1 kΩ from AD8232 OUTPUT, or LM358 pin 1)
```

See also: [WIRING.md](WIRING.md) for the AD8232, LED and buzzer. The older [biosignal-project wiring](../../biosignal-project/docs/WIRING.md) is outdated.
