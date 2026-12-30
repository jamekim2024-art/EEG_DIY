# EEG_DIY

A do-it-yourself EEG/ECG **bench prototype**: one ESP32, an AD8232 amplifier and an ADS1015 converter, with a dashboard on the computer.

> **Bench-only. Do not connect this device to a person, even on battery power.** The circuit has no electrical isolation and its safety has not been checked by a qualified person. It is not a medical device and not a validated EEG. See [EEG_Hardware_Cursor.md](EEG_Hardware_Cursor.md).

## Current design (ESP32 only)

| Part | Role | Power |
|------|------|-------|
| ESP32-WROOM DevKit | Sampling, USB data, LED and buzzer | USB |
| AD8232 module | ECG front end with lead-off pins | ESP32 3V3 |
| ADS1015 module | 12-bit I2C converter, address 0x48 | ESP32 3V3 |
| LED | Electrode contact only; fast blink = ADS1015 missing | GPIO25 |
| Active buzzer with NPN transistor | Electrode contact alert and cue beeps | GPIO26 drives the transistor |
| LM358 | Optional buffer | 5 V bench rail |

### Wiring summary

The full netlist and the test order are in [EEG_Hardware_Cursor.md](EEG_Hardware_Cursor.md). Wire with the power off.

| From | To |
|------|----|
| ADS1015 VDD | ESP32 3V3 (never 5 V) |
| ADS1015 SDA / SCL | GPIO21 / GPIO22 |
| ADS1015 ADDR | GND |
| AD8232 3.3V | ESP32 3V3 |
| AD8232 LO+ / LO- | GPIO32 / GPIO33 |
| AD8232 SDN | GPIO27 |
| AD8232 OUTPUT to ADS1015 A0 | **TO CONFIRM:** directly through 1 kOhm, or through the LM358 ([details](neuro-project/docs/ADS1015_WIRING.md)) |
| 10 nF ceramic (103) | A0 to GND |
| 0.47 uF | 3V3 to GND |
| 0.1 uF | LM358 pin 8 to pin 4 |
| All grounds | Common GND |

### Software

Firmware, backend and dashboard are in [neuro-project](neuro-project/README.md). The serial speed is 460800 baud. Lines are `timestamp_us,raw,voltage,lead_off`; lines that start with `#` are status messages.

- Without the ADS1015 the firmware sends no samples, prints an error and keeps retrying.
- The test wave runs only after the command `cmd testwave on`. Recording it needs test mode, and it is saved as `test_wave`.

### Study version

The paper describes the code at tag `study-version` (commit 9181364). No body signal was found in the 21 recording files on the project computer: they hold test waves, software signals or no usable data. They are not the study's files, which are stored elsewhere; what those contain is TO CONFIRM. See [analysis/README.md](analysis/README.md) and the Build status in [EEG_Hardware_Cursor.md](EEG_Hardware_Cursor.md).

### Folders

| Folder | Content |
|--------|---------|
| `neuro-project/` | Current firmware, backend and dashboard |
| `analysis/` | Check of the firmware test wave |
| `biosignal-project/` | Older ESP32-only version (outdated wiring) |
| `EEG_DIY.ino`, `EEG_DIY_Mega/` | Earlier two-board design |

---

## Earlier design

This is the first version, with an Arduino Mega and an LCD. It is kept for reference and is **no longer used**. Its pins differ from the current design. The bench-only warning above applies to it too.

Dual-board EEG monitor:

- **ESP32**: AD8232 lead detection + ADS1015 ADC + USB CSV logging
- **Arduino Mega R3**: LCD, LED, and buzzer on 5 V

### Why two boards?

The original design powered the LCD, ADS1015, AD8232, LED, and buzzer from the ESP32 3.3 V pin. That regulator is limited to about 500 mA. A 16x2 LCD backlight alone can draw 50-120 mA, and the LCD logic is much more reliable at **5 V**. When everything was stacked on the ESP32, the AD8232 could still appear to work while the LCD and other peripherals brown out and stay off.

Moving display and alert hardware to the Mega gives:

- Stable **5 V** for the LCD
- More current headroom from the Mega regulator
- ESP32 focused on sampling and serial output

### Microcontrollers and modules

| Part | Role | Powered from |
|------|------|--------------|
| ESP32 dev board | Main sampler, USB logging, talks to Mega | USB 5 V -> onboard 3.3 V |
| AD8232 module | ECG/EEG front-end, lead-off pins | ESP32 3.3 V |
| ADS1015 module | 12-bit I2C ADC for AD8232 output | ESP32 3.3 V |
| Arduino Mega R3 | LCD, LED, buzzer | USB 5 V or 7-12 V VIN |
| 16x2 LCD (HD44780) | On-screen voltage and status | Mega 5 V |
| LED | Lead connected indicator | Mega GPIO |
| Buzzer | Lead-off alert | Mega GPIO |

### Wiring

#### Common ground (required)

Connect **ESP32 GND** and **Mega GND** together.

#### ESP32 side

| ESP32 pin | Connect to |
|-----------|------------|
| 3.3 V | AD8232 3.3 V, ADS1015 VCC |
| GND | AD8232 GND, ADS1015 GND, Mega GND |
| GPIO 21 | ADS1015 SDA |
| GPIO 22 | ADS1015 SCL |
| GPIO 32 | AD8232 LO+ |
| GPIO 34 | AD8232 LO- |
| AD8232 OUTPUT | ADS1015 A0 |
| GPIO 17 (TX2) | Mega pin 19 (RX1) |
| GPIO 16 (RX2) | optional, not used in this build |
| USB | PC power + serial monitor |

Do **not** power the LCD from the ESP32 3.3 V pin anymore.

#### Arduino Mega side

| Mega pin | Connect to |
|----------|------------|
| 5 V | LCD VCC, LCD backlight (A/+) if separate |
| GND | LCD GND, LED cathode side, buzzer GND |
| 19 (RX1) | ESP32 GPIO 17 (TX2) |
| 12 | LCD RS |
| 11 | LCD E |
| 5 | LCD D4 |
| 4 | LCD D5 |
| 3 | LCD D6 |
| 2 | LCD D7 |
| 8 | LED anode through 220 ohm resistor |
| 10 | Buzzer signal / active buzzer + |

#### LCD contrast

Connect LCD pin **V0/VO** to the wiper of a 10K potentiometer. Pot ends go to 5 V and GND. Without this, the LCD can look blank even when powered.

#### Serial link note

Only ESP32 TX -> Mega RX is required. ESP32 outputs 3.3 V logic, which the Mega accepts as HIGH on RX1. Do not connect Mega TX to ESP32 RX unless you add a level shifter.

### Power options

**Recommended**

1. Power ESP32 from USB.
2. Power Mega from a separate USB cable or 7-12 V on VIN.
3. Tie both grounds together.

**Minimum**

- One USB supply to the Mega for LCD power.
- ESP32 on its own USB for programming and CSV output.

### Upload

#### ESP32

1. Open `EEG_DIY.ino` in Arduino IDE.
2. Install libraries: **Adafruit ADS1X15**.
3. Board: your ESP32 model.
4. Upload over USB.

#### Arduino Mega

1. Open `EEG_DIY_Mega/EEG_DIY_Mega.ino`.
2. Board: **Arduino Mega or Mega 2560**.
3. Upload over USB.

Upload the ESP32 sketch first, then the Mega sketch.

### Serial protocol (ESP32 -> Mega)

| Line | Meaning |
|------|---------|
| `R,READY` | Acquisition started |
| `E,ADC` | ADS1015 not found |
| `S,<lead>,<voltage>,<counter>` | Status update every 250 ms |

Example: `S,0,1.23,5678`

### USB CSV output (ESP32)

115200 baud:

```text
time_us,raw,voltage,lead_off
```

### Expected behavior

1. Mega LCD shows `NEURO V1 / WAIT ESP32`.
2. After ESP32 starts, Mega shows `READY / MEGA + ESP32`.
3. With electrodes connected, LCD shows voltage and `RUN`.
4. With lead off, LED turns off and buzzer turns on.
