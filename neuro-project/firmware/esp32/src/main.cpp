/*
 * ESP32-WROOM-32 — Biosignal acquisition (neuro-project)
 * Pin map per EEG_Hardware_Cursor.md revision 1
 * CSV: timestamp_us,raw,voltage,lead_off @ 230400 baud, 500 Hz
 */

#include <Arduino.h>
#include <driver/gpio.h>
#include <Wire.h>
#include <Adafruit_ADS1X15.h>
#include <math.h>

static const int PIN_SDA = 21;
static const int PIN_SCL = 22;
static const int PIN_LO_PLUS = 32;
static const int PIN_LO_MINUS = 33;
static const int PIN_AD8232_SDN = 27;
static const int PIN_LED = 25;
static const int PIN_BUZZER = 26;

static const uint32_t SAMPLE_RATE_HZ = 500;
static const uint32_t SAMPLE_INTERVAL_US = 1000000UL / SAMPLE_RATE_HZ;  // 2000 us per sample
// 115200 baud carries only ~11.5 kB/s, i.e. ~430 CSV lines/s of ~27 bytes, so the
// old firmware could never reach 500 Hz (measured 434-443 Hz). 230400 gives ~850
// lines/s of headroom. The backend default (config.serial_baud) must match.
static const uint32_t SERIAL_BAUD = 230400;
// Re-arm ADS1015 continuous mode this often, in case the chip browned out and
// fell back to its power-on single-shot mode (it would then stop converting).
static const uint32_t ADS_REARM_MS = 5000;
static const uint32_t HEARTBEAT_INTERVAL_MS = 5000;
static const uint32_t I2C_HZ = 100000UL;
static const uint32_t I2C_HZ_SLOW = 50000UL;
static const uint32_t I2C_POWER_UP_MS = 250;
// Uncomment if NPN base has external 10 kΩ to GND (otherwise firmware holds GPIO26 low at boot).
// #define BUZZER_USE_EXTERNAL_BASE_PULLUP
// Default drive is PWM tone (~2.7 kHz). Passive passive piezo is silent with DC HIGH.
// For a true active buzzer + NPN only, add build flag: -DBUZZER_DRIVE_DC=1
#ifndef BUZZER_DRIVE_DC
#define BUZZER_DRIVE_DC 0
#endif
static const int BUZZER_LEDC_CH = 0;
static const int BUZZER_TONE_HZ = 2700;
static const uint32_t LABEL_CUE_BEEP_MS = 800;
static const uint32_t LABEL_CUE_SUPPRESS_LEAD_MS = 950;
static const uint32_t BOOT_SELFTEST_BEEP_MS = 600;

static const uint8_t ADS_ADDRS[] = {0x48, 0x49, 0x4A, 0x4B};

Adafruit_ADS1015 ads;
static uint8_t adsI2cAddr = 0x48;
static int pinSda = PIN_SDA;
static int pinScl = PIN_SCL;

static uint32_t nextSampleUs = 0;
static uint32_t lastHeartbeatMs = 0;
static uint32_t sampleCount = 0;
static bool acquisitionEnabled = false;
static bool adsReady = false;
static bool adsFallbackMode = false;
static bool prevLeadOff = false;
static uint32_t buzzerUntilMs = 0;
/** While set, lead-off continuous buzz is suppressed so trial cue beeps are audible. */
static uint32_t suppressLeadHoldUntilMs = 0;
static bool buzzerLeadHold = false;
static bool leadOffLatched = false;
static uint32_t leadHighSinceMs = 0;
static uint32_t leadLowSinceMs = 0;
static const uint32_t LEAD_DEBOUNCE_MS = 40;
static const uint32_t LEAD_RELEASE_DEBOUNCE_MS = 60;
static bool lastEmittedLeadOff = false;
static float fallbackPhase = 0.0f;
static uint32_t bootMs = 0;
static uint32_t lastAdsQuickProbeMs = 0;
static const uint32_t ADS_QUICK_PROBE_MS = 15000;
static uint32_t i2cClockHz = I2C_HZ;
static String hostLineBuf;

static void delayService(uint32_t ms);
static void pollHostCommands();
static void tickBuzzer();

static void diag(const char *msg) {
  Serial.print(F("# "));
  Serial.println(msg);
}

static void setStatusLED(bool on) {
  digitalWrite(PIN_LED, on ? HIGH : LOW);
}

static bool buzzerOutputOn = false;

static void setBuzzer(bool on) {
  if (on == buzzerOutputOn) {
    return;
  }
  buzzerOutputOn = on;
#if BUZZER_DRIVE_DC
  // Re-assert OUTPUT every time — leftover LEDC attach from older firmware can mute DC drive.
  pinMode(PIN_BUZZER, OUTPUT);
  digitalWrite(PIN_BUZZER, on ? HIGH : LOW);
#else
  if (on) {
    // 50 % square wave — audible on passive piezo and most active modules via NPN.
    ledcWriteTone(BUZZER_LEDC_CH, BUZZER_TONE_HZ);
  } else {
    ledcWriteTone(BUZZER_LEDC_CH, 0);
    ledcWrite(BUZZER_LEDC_CH, 0);
  }
#endif
}

static void initBuzzerGpio() {
#if !BUZZER_DRIVE_DC
  ledcSetup(BUZZER_LEDC_CH, BUZZER_TONE_HZ, 8);
  ledcAttachPin(PIN_BUZZER, BUZZER_LEDC_CH);
  ledcWrite(BUZZER_LEDC_CH, 0);
#else
  // Pure digital drive for active buzzer + NPN. Do not attach LEDC to this pin.
  pinMode(PIN_BUZZER, OUTPUT);
  digitalWrite(PIN_BUZZER, LOW);
#ifdef ESP32
  gpio_set_drive_capability((gpio_num_t)PIN_BUZZER, GPIO_DRIVE_CAP_3);
#endif
#endif
  buzzerOutputOn = false;
}

static void printHexAddr(uint8_t addr) {
  if (addr < 16) Serial.print('0');
  Serial.print(addr, HEX);
}

static void i2cBusRecover(int sda, int scl) {
  Wire.end();
  pinMode(sda, INPUT_PULLUP);
  pinMode(scl, OUTPUT);
  for (int i = 0; i < 9; i++) {
    digitalWrite(scl, HIGH);
    delayMicroseconds(5);
    if (digitalRead(sda) == HIGH) {
      break;
    }
    digitalWrite(scl, LOW);
    delayMicroseconds(5);
  }
  pinMode(sda, OUTPUT);
  digitalWrite(sda, LOW);
  delayMicroseconds(5);
  digitalWrite(scl, HIGH);
  delayMicroseconds(5);
  digitalWrite(sda, HIGH);
  delayMicroseconds(5);
  pinMode(sda, INPUT_PULLUP);
  pinMode(scl, INPUT_PULLUP);
}

static void startI2C(int sda, int scl, uint32_t hz) {
  pinSda = sda;
  pinScl = scl;
  i2cClockHz = hz;
  i2cBusRecover(sda, scl);
  delayService(10);
  Wire.begin(sda, scl, hz);
  Wire.setTimeOut(100);
  pinMode(sda, INPUT_PULLUP);
  pinMode(scl, INPUT_PULLUP);
  delayService(I2C_POWER_UP_MS);
  Serial.print(F("# i2c_pins sda=GPIO"));
  Serial.print(pinSda);
  Serial.print(F(" scl=GPIO"));
  Serial.print(pinScl);
  Serial.print(F(" hz="));
  Serial.println(hz);
}

static uint8_t scanI2C() {
  Serial.print(F("# I2C scan begin SDA=GPIO"));
  Serial.print(pinSda);
  Serial.print(F(" SCL=GPIO"));
  Serial.println(pinScl);
  uint8_t found = 0;
  for (uint8_t addr = 1; addr < 127; addr++) {
    Wire.beginTransmission(addr);
    if (Wire.endTransmission() == 0) {
      Serial.print(F("# I2C device at 0x"));
      printHexAddr(addr);
      Serial.println();
      found++;
    }
  }
  Serial.print(F("# i2c_last_scan count="));
  Serial.println(found);
  if (found == 0) {
    diag("I2C scan: no devices — check VDD=3.3V, GND, SDA/SCL, ADDR");
  } else {
    Serial.print(F("# I2C scan: "));
    Serial.print(found);
    Serial.println(F(" device(s) found"));
  }
  return found;
}

/**
 * Put the ADS1015 in continuous-conversion mode on A0 at 1600 SPS.
 * A new conversion is ready every 625 us, so each 2 ms sample only needs ONE
 * short I2C read of the conversion register (~0.5 ms at 100 kHz) instead of the
 * old single-shot cycle (write config + thresholds, poll, read: ~2 ms), which
 * alone used up the whole 2 ms sample budget.
 */
static void startAdsContinuous() {
  ads.startADCReading(ADS1X15_REG_CONFIG_MUX_SINGLE_0, /*continuous=*/true);
  delayMicroseconds(1300);  // let the first two conversions finish
}

static bool tryBeginAds(uint8_t addr) {
  for (uint8_t attempt = 0; attempt < 3; attempt++) {
    if (ads.begin(addr, &Wire)) {
      adsI2cAddr = addr;
      ads.setGain(GAIN_ONE);
      ads.setDataRate(RATE_ADS1015_1600SPS);
      startAdsContinuous();
      return true;
    }
    delayService(40);
  }
  return false;
}

static bool quickTryBeginAds(uint8_t addr) {
  if (ads.begin(addr, &Wire)) {
    adsI2cAddr = addr;
    ads.setGain(GAIN_ONE);
    ads.setDataRate(RATE_ADS1015_1600SPS);
    startAdsContinuous();
    return true;
  }
  return false;
}

/** Fast single-pass ADS check — no I2C rescan, for heartbeat while in fallback. */
static bool quickProbeAds() {
  pollHostCommands();
  tickBuzzer();
  for (uint8_t i = 0; i < sizeof(ADS_ADDRS); i++) {
    if (quickTryBeginAds(ADS_ADDRS[i])) {
      Serial.print(F("# ADS1015 detected at 0x"));
      printHexAddr(adsI2cAddr);
      Serial.println(F(" (quick probe)"));
      diag("mode=ads");
      return true;
    }
  }
  return false;
}

static bool probeAdsOnCurrentBus() {
  for (uint8_t i = 0; i < sizeof(ADS_ADDRS); i++) {
    const uint8_t addr = ADS_ADDRS[i];
    if (tryBeginAds(addr)) {
      Serial.print(F("# ADS1015 detected at 0x"));
      printHexAddr(addr);
      Serial.print(F(" SDA=GPIO"));
      Serial.print(pinSda);
      Serial.print(F(" SCL=GPIO"));
      Serial.println(pinScl);
      diag("mode=ads");
      return true;
    }
  }
  return false;
}

static bool initAds1015() {
  const int maps[][2] = {{PIN_SDA, PIN_SCL}, {PIN_SCL, PIN_SDA}};
  const uint32_t clocks[] = {I2C_HZ, I2C_HZ_SLOW};
  for (uint8_t m = 0; m < 2; m++) {
    for (uint8_t c = 0; c < sizeof(clocks) / sizeof(clocks[0]); c++) {
      startI2C(maps[m][0], maps[m][1], clocks[c]);
      const uint8_t found = scanI2C();
      if (probeAdsOnCurrentBus()) {
        return true;
      }
      if (found > 0) {
        diag("I2C device(s) seen but ADS1015 begin failed — check ADDR and wiring");
      }
    }
    if (m == 0) {
      diag("No ADS1015 on GPIO21/22 — retrying swapped SDA/SCL");
    }
  }
  return false;
}

static void adsMissingHint() {
  diag("ADS1015 not found — using synthetic fallback so bands/trace stay live");
}

static void startFallbackMode() {
  adsFallbackMode = true;
  adsReady = false;
  diag("mode=fallback");
}

static void emitSample(uint32_t timestampUs, int16_t raw, float voltage, bool leadOff) {
  Serial.print(timestampUs);
  Serial.print(',');
  Serial.print(raw);
  Serial.print(',');
  Serial.print(voltage, 6);
  Serial.print(',');
  Serial.println(leadOff ? 1 : 0);

#if OUTPUT_PLOTTER
  Serial.print(F("voltage:"));
  Serial.print(voltage, 6);
  Serial.print(F(",raw:"));
  Serial.print(raw);
  Serial.print(F(",lead_off:"));
  Serial.println(leadOff ? 1 : 0);
#endif
}

static void fallbackSample(uint32_t timestampUs, bool leadOff) {
  // Multi-tone mid-rail waveform so alpha/beta/theta bars all move without ADS1015.
  const float dt = 1.0f / (float)SAMPLE_RATE_HZ;
  fallbackPhase += 2.0f * (float)M_PI * 10.0f * dt;
  if (fallbackPhase > 2.0f * (float)M_PI) {
    fallbackPhase -= 2.0f * (float)M_PI;
  }
  const float ac =
      0.12f * sinf(fallbackPhase) +
      0.06f * sinf(fallbackPhase * 2.0f) +
      0.04f * sinf(fallbackPhase * 0.6f);
  const float voltage = 1.65f + ac;
  const int16_t raw = (int16_t)lroundf((voltage / 4.096f) * 2048.0f);
  emitSample(timestampUs, raw, voltage, leadOff);
  sampleCount++;
}

static void applyBuzzerOutput() {
  const uint32_t nowMs = millis();
  const bool leadHoldActive = buzzerLeadHold && nowMs >= suppressLeadHoldUntilMs;
  if (buzzerUntilMs != 0 && nowMs < buzzerUntilMs) {
    setBuzzer(true);
    return;
  }
  if (buzzerUntilMs != 0 && nowMs >= buzzerUntilMs) {
    buzzerUntilMs = 0;
  }
  setBuzzer(leadHoldActive);
}

static void scheduleBuzzerMs(uint32_t durationMs) {
  const uint32_t nowMs = millis();
  const uint32_t until = nowMs + durationMs;
  if (buzzerUntilMs < until) {
    buzzerUntilMs = until;
  }
  setBuzzer(true);
}

static void tickBuzzer() { applyBuzzerOutput(); }

static void pulseBuzzerCue() {
  const uint32_t nowMs = millis();
  if (suppressLeadHoldUntilMs < nowMs + LABEL_CUE_SUPPRESS_LEAD_MS) {
    suppressLeadHoldUntilMs = nowMs + LABEL_CUE_SUPPRESS_LEAD_MS;
  }
  scheduleBuzzerMs(LABEL_CUE_BEEP_MS);
  diag("buzzer cue");
}

static bool readLeadOffDebounced() {
  const bool rawHigh =
      (digitalRead(PIN_LO_PLUS) == HIGH) || (digitalRead(PIN_LO_MINUS) == HIGH);
  const uint32_t nowMs = millis();
  if (rawHigh) {
    leadLowSinceMs = 0;
    if (leadHighSinceMs == 0) {
      leadHighSinceMs = nowMs;
    }
    if ((nowMs - leadHighSinceMs) >= LEAD_DEBOUNCE_MS) {
      leadOffLatched = true;
    }
  } else {
    leadHighSinceMs = 0;
    if (leadLowSinceMs == 0) {
      leadLowSinceMs = nowMs;
    }
    if ((nowMs - leadLowSinceMs) >= LEAD_RELEASE_DEBOUNCE_MS) {
      leadOffLatched = false;
    }
  }
  return leadOffLatched;
}

static void pollHostCommands() {
  while (Serial.available() > 0) {
    const char c = Serial.read();
    if (c == '\n' || c == '\r') {
      if (hostLineBuf.length() == 0) {
        continue;
      }
      hostLineBuf.trim();
      hostLineBuf.toLowerCase();
      if (hostLineBuf == "buzz" || hostLineBuf.endsWith("cmd buzz") ||
          hostLineBuf.indexOf("cmd buzz") >= 0) {
        pulseBuzzerCue();
      } else if (hostLineBuf.indexOf("cmd buzzhold") >= 0 || hostLineBuf == "buzzhold") {
        // 3 s continuous HIGH on GPIO26 — measure ~3.3 V on the 1 kΩ ESP32 side with a meter.
        scheduleBuzzerMs(3000);
        diag("buzzer HOLD 3s — GPIO26 must read ~3.3V; 1k other end must be on that pin");
      }
      hostLineBuf = "";
    } else if (hostLineBuf.length() < 64) {
      hostLineBuf += c;
    }
  }
}

/** Yield during long delays so host ``cmd buzz`` still triggers beeps while I2C init runs. */
static void delayService(uint32_t ms) {
  const uint32_t t0 = millis();
  while (millis() - t0 < ms) {
    pollHostCommands();
    tickBuzzer();
    delay(5);
  }
}

static void emitStatusHeartbeat() {
  Serial.print(F("# status ads="));
  Serial.print(adsReady ? 1 : 0);
  Serial.print(F(" fallback="));
  Serial.print(adsFallbackMode ? 1 : 0);
  Serial.print(F(" lead="));
  Serial.println(lastEmittedLeadOff ? 1 : 0);
}

static void updateLeadFeedback(bool leadOff) {
  setStatusLED(!leadOff);
  buzzerLeadHold = leadOff;
  if (!leadOff) {
    suppressLeadHoldUntilMs = 0;
    applyBuzzerOutput();
  } else {
    applyBuzzerOutput();
  }
  if (leadOff != prevLeadOff) {
    lastEmittedLeadOff = leadOff;
    emitStatusHeartbeat();
  }
  prevLeadOff = leadOff;
}

void setup() {
  initBuzzerGpio();
  Serial.begin(SERIAL_BAUD);
  delay(1000);

  // LO HIGH = lead off; pulldown = quiet when pins float before AD8232 drives them.
  pinMode(PIN_LO_PLUS, INPUT_PULLDOWN);
  pinMode(PIN_LO_MINUS, INPUT_PULLDOWN);
  pinMode(PIN_AD8232_SDN, OUTPUT);
  digitalWrite(PIN_AD8232_SDN, HIGH);
  pinMode(PIN_LED, OUTPUT);
  setStatusLED(false);
  setBuzzer(false);

  diag("neuro-project ESP32 firmware (hardware rev 1)");
  diag("Educational prototype — NOT a medical device");
  diag("ADS1015 VDD: wire module VDD to ESP32 3.3V pin");
#if BUZZER_DRIVE_DC
  diag("buzzer drive=dc GPIO26 — self-test ~0.6s; if silent: 5V supply, NPN pinout, 470ohm base");
#else
  diag("buzzer drive=tone 2700Hz GPIO26 — self-test ~0.6s; if silent: wire piezo GPIO26<->GND or NPN+5V active");
#endif

  // Beep before I2C scan so a silent board is obvious without waiting on ADS init.
  scheduleBuzzerMs(BOOT_SELFTEST_BEEP_MS);
  delayService(BOOT_SELFTEST_BEEP_MS + 50);
  buzzerUntilMs = 0;
  setBuzzer(false);

  delay(50);

  adsReady = initAds1015();
  if (adsReady) {
    adsFallbackMode = false;
  } else {
    startI2C(PIN_SDA, PIN_SCL, I2C_HZ);
    adsMissingHint();
    startFallbackMode();
  }

  diag("Sample rate target: 500 Hz (ADS1015 continuous 1600 SPS, serial 230400)");
  Serial.println(F("# timestamp_us,raw,voltage,lead_off"));

  acquisitionEnabled = true;
  setStatusLED(true);
  nextSampleUs = micros();
  lastHeartbeatMs = millis();
  bootMs = millis();
}

void loop() {
  if (!acquisitionEnabled) return;

  pollHostCommands();
  tickBuzzer();

  // Lead-off checked every loop so LED/buzzer track electrodes even between samples.
  {
    const bool leadOff = readLeadOffDebounced();
    lastEmittedLeadOff = leadOff;
    updateLeadFeedback(leadOff);
  }

  const uint32_t nowUs = micros();
  if ((int32_t)(nowUs - nextSampleUs) >= 0) {
    const bool leadOff = lastEmittedLeadOff;
    if (adsReady) {
      // Continuous mode: read the newest finished conversion (at most 625 us old).
      const int16_t raw = ads.getLastConversionResults();
      const float voltage = ads.computeVolts(raw);
      emitSample(nowUs, raw, voltage, leadOff);
      sampleCount++;
    } else {
      fallbackSample(nowUs, leadOff);
    }

    nextSampleUs += SAMPLE_INTERVAL_US;
    if ((int32_t)(nowUs - nextSampleUs) > (int32_t)(SAMPLE_INTERVAL_US * 4)) {
      nextSampleUs = nowUs + SAMPLE_INTERVAL_US;
    }
  }

  const uint32_t nowMs = millis();
  if ((nowMs - lastHeartbeatMs) >= HEARTBEAT_INTERVAL_MS) {
    lastHeartbeatMs = nowMs;
    Serial.print(F("# heartbeat samples="));
    Serial.print(sampleCount);
    if (adsFallbackMode) {
      Serial.println(F(" mode=fallback"));
      if ((nowMs - lastAdsQuickProbeMs) >= ADS_QUICK_PROBE_MS) {
        lastAdsQuickProbeMs = nowMs;
        if (quickProbeAds()) {
          adsReady = true;
          adsFallbackMode = false;
          diag("ADS1015 recovered — switching to real ADC");
        }
      }
    } else {
      Serial.print(F(" mode=ads addr=0x"));
      printHexAddr(adsI2cAddr);
      Serial.println();
      static uint32_t lastRearmMs = 0;
      if ((nowMs - lastRearmMs) >= ADS_REARM_MS) {
        lastRearmMs = nowMs;
        startAdsContinuous();
      }
    }
    emitStatusHeartbeat();
  }
}