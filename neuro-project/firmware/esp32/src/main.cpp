/*
 * ESP32-WROOM-32 — Biosignal acquisition (neuro-project)
 * Pin map per EEG_Hardware_Cursor.md revision 1
 * CSV: timestamp_us,raw,voltage,lead_off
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
static const uint32_t SAMPLE_INTERVAL_US = 1000000UL / SAMPLE_RATE_HZ;
static const uint32_t HEARTBEAT_INTERVAL_MS = 5000;
static const uint32_t I2C_HZ = 100000UL;
static const uint32_t I2C_HZ_SLOW = 50000UL;
static const uint32_t I2C_POWER_UP_MS = 250;
// Uncomment if NPN base has external 10 kΩ to GND (otherwise firmware holds GPIO26 low at boot).
// #define BUZZER_USE_EXTERNAL_BASE_PULLUP
static const uint32_t LABEL_CUE_BEEP_MS = 450;
static const uint32_t BOOT_SELFTEST_BEEP_MS = 120;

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
static bool prevLeadOff = false;
static uint32_t buzzerUntilMs = 0;
static bool buzzerLeadHold = false;
static bool leadOffLatched = false;
static uint32_t leadHighSinceMs = 0;
static uint32_t leadLowSinceMs = 0;
static const uint32_t LEAD_DEBOUNCE_MS = 250;
static const uint32_t LEAD_RELEASE_DEBOUNCE_MS = 400;
static bool lastEmittedLeadOff = false;
static bool bootAdsRetryDone = false;
static uint32_t bootMs = 0;
static uint32_t i2cClockHz = I2C_HZ;
static String hostLineBuf;

static void delayService(uint32_t ms);

static void diag(const char *msg) {
  Serial.print(F("# "));
  Serial.println(msg);
}

static void setStatusLED(bool on) {
  digitalWrite(PIN_LED, on ? HIGH : LOW);
}

static void setBuzzer(bool on) {
  digitalWrite(PIN_BUZZER, on ? HIGH : LOW);
}

static void initBuzzerGpio() {
#ifndef BUZZER_USE_EXTERNAL_BASE_PULLUP
  pinMode(PIN_BUZZER, INPUT_PULLDOWN);
  digitalWrite(PIN_BUZZER, LOW);
#endif
  pinMode(PIN_BUZZER, OUTPUT);
  digitalWrite(PIN_BUZZER, LOW);
#ifdef ESP32
  gpio_set_drive_capability((gpio_num_t)PIN_BUZZER, GPIO_DRIVE_CAP_3);
#endif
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

static bool tryBeginAds(uint8_t addr) {
  for (uint8_t attempt = 0; attempt < 3; attempt++) {
    if (ads.begin(addr, &Wire)) {
      adsI2cAddr = addr;
      ads.setGain(GAIN_ONE);
      ads.setDataRate(RATE_ADS1015_1600SPS);
      return true;
    }
    delayService(40);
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
  diag("ADS1015 not found — no samples until I2C OK (VDD 3.3V, ADDR GND, SDA 21, SCL 22)");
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

static void applyBuzzerOutput() {
  const uint32_t nowMs = millis();
  if (buzzerUntilMs != 0 && nowMs < buzzerUntilMs) {
    setBuzzer(true);
    return;
  }
  if (buzzerUntilMs != 0 && nowMs >= buzzerUntilMs) {
    buzzerUntilMs = 0;
  }
  setBuzzer(buzzerLeadHold);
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
  Serial.print(F(" fallback=0"));
  Serial.print(F(" lead="));
  Serial.println(lastEmittedLeadOff ? 1 : 0);
}

static void updateLeadFeedback(bool leadOff) {
  setStatusLED(!leadOff);
  buzzerLeadHold = leadOff;
  applyBuzzerOutput();
  prevLeadOff = leadOff;
}

void setup() {
  initBuzzerGpio();
  Serial.begin(115200);
  delay(1000);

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

  delay(150);

  adsReady = initAds1015();
  if (!adsReady) {
    startI2C(PIN_SDA, PIN_SCL, I2C_HZ);
    adsMissingHint();
  }

  diag("Sample rate target: 500 Hz (ADS1015 conversion 1600 SPS)");
  Serial.println(F("# timestamp_us,raw,voltage,lead_off"));

  acquisitionEnabled = true;
  setStatusLED(true);
  scheduleBuzzerMs(BOOT_SELFTEST_BEEP_MS);
  diag("buzzer self-test beep at boot — if silent, check GPIO26, NPN, buzzer supply (often 5 V)");
  nextSampleUs = micros();
  lastHeartbeatMs = millis();
  bootMs = millis();
}

void loop() {
  if (!acquisitionEnabled) return;

  pollHostCommands();
  tickBuzzer();

  if (!adsReady && !bootAdsRetryDone && (millis() - bootMs) >= 2000) {
    bootAdsRetryDone = true;
    pollHostCommands();
    tickBuzzer();
    adsReady = initAds1015();
    if (adsReady) {
      diag("ADS1015 recovered — switching to real ADC (boot retry)");
      diag("mode=ads");
    }
  }

  const uint32_t nowUs = micros();
  if ((int32_t)(nowUs - nextSampleUs) >= 0) {
    const bool leadOff = readLeadOffDebounced();
    lastEmittedLeadOff = leadOff;

    if (adsReady) {
      const int16_t raw = ads.readADC_SingleEnded(0);
      const float voltage = ads.computeVolts(raw);
      emitSample(nowUs, raw, voltage, leadOff);
      sampleCount++;
    }

    updateLeadFeedback(leadOff);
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
    if (!adsReady) {
      Serial.println(F(" mode=waiting_ads"));
      if (initAds1015()) {
        adsReady = true;
        diag("ADS1015 recovered — switching to real ADC");
        diag("mode=ads");
      } else {
        startI2C(PIN_SDA, PIN_SCL, i2cClockHz);
      }
    } else {
      Serial.print(F(" mode=ads addr=0x"));
      printHexAddr(adsI2cAddr);
      Serial.println();
    }
    emitStatusHeartbeat();
  }
}