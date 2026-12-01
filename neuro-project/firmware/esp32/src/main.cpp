/*
 * ESP32-WROOM-32 — Biosignal acquisition (neuro-project)
 * Pin map per EEG_Hardware_Cursor.md revision 1
 * CSV: timestamp_us,raw,voltage,lead_off
 */

#include <Arduino.h>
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
static const uint32_t LEAD_OFF_BEEP_MS = 180;
static const uint32_t LABEL_CUE_BEEP_MS = 250;

static const uint8_t ADS_ADDRS[] = {0x48, 0x49, 0x4A, 0x4B};

Adafruit_ADS1015 ads;
static uint8_t adsI2cAddr = 0x48;
static int pinSda = PIN_SDA;
static int pinScl = PIN_SCL;

static uint32_t nextSampleUs = 0;
static uint32_t lastHeartbeatMs = 0;
static uint32_t sampleCount = 0;
static bool acquisitionEnabled = false;
static bool adsFallbackMode = false;
static bool prevLeadOff = false;
static uint32_t buzzerUntilMs = 0;
static bool leadOffLatched = false;
static uint32_t leadHighSinceMs = 0;
static uint32_t leadLowSinceMs = 0;
static const uint32_t LEAD_DEBOUNCE_MS = 250;
static const uint32_t LEAD_RELEASE_DEBOUNCE_MS = 400;
static bool lastEmittedLeadOff = false;
static String hostLineBuf;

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

static void startI2C(int sda, int scl) {
  pinSda = sda;
  pinScl = scl;
  i2cBusRecover(sda, scl);
  delay(10);
  Wire.begin(sda, scl, I2C_HZ);
  Wire.setTimeOut(100);
  delay(80);
}

static void scanI2C() {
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
  if (found == 0) {
    diag("I2C scan: no devices — check VDD=3.3V, GND, SDA/SCL, ADDR");
  } else {
    Serial.print(F("# I2C scan: "));
    Serial.print(found);
    Serial.println(F(" device(s) found"));
  }
}

static bool tryBeginAds(uint8_t addr) {
  for (uint8_t attempt = 0; attempt < 3; attempt++) {
    if (ads.begin(addr, &Wire)) {
      adsI2cAddr = addr;
      ads.setGain(GAIN_ONE);
      ads.setDataRate(RATE_ADS1015_1600SPS);
      return true;
    }
    delay(40);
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
  for (uint8_t m = 0; m < 2; m++) {
    startI2C(maps[m][0], maps[m][1]);
    scanI2C();
    if (probeAdsOnCurrentBus()) {
      return true;
    }
    if (m == 0) {
      diag("No ADS1015 on GPIO21/22 — retrying swapped SDA/SCL");
    }
  }
  return false;
}

static void startFallbackMode() {
  adsFallbackMode = true;
  diag("mode=fallback");
  diag("ADS1015 not found — FALLBACK: synthetic waveform @ 500 Hz");
  diag("Lead-off, LED, buzzer still work (GPIO32/33). Fix I2C when ready.");
  diag("Power: ADS1015 VDD must be ESP32 3.3V (not 5V). ADDR -> GND.");
}

static void fallbackSample(int16_t *rawOut, float *voltOut) {
  const float t = sampleCount / (float)SAMPLE_RATE_HZ;
  const float v = 1.65f + 160e-6f * sinf(2.0f * PI * 10.0f * t);
  *voltOut = v;
  *rawOut = (int16_t)(v * 2048.0f);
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

static void scheduleBuzzerMs(uint32_t durationMs) {
  const uint32_t nowMs = millis();
  const uint32_t until = nowMs + durationMs;
  if (buzzerUntilMs < until) {
    buzzerUntilMs = until;
    setBuzzer(true);
  }
}

static void tickBuzzer() {
  const uint32_t nowMs = millis();
  if (buzzerUntilMs != 0 && nowMs >= buzzerUntilMs) {
    setBuzzer(false);
    buzzerUntilMs = 0;
  }
}

static void pulseBuzzerCue() { scheduleBuzzerMs(LABEL_CUE_BEEP_MS); }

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

static void emitStatusHeartbeat() {
  Serial.print(F("# status ads="));
  Serial.print(adsFallbackMode ? 0 : 1);
  Serial.print(F(" fallback="));
  Serial.print(adsFallbackMode ? 1 : 0);
  Serial.print(F(" lead="));
  Serial.println(lastEmittedLeadOff ? 1 : 0);
}

static void updateLeadFeedback(bool leadOff) {
  if (leadOff) {
    setStatusLED(false);
  } else {
    setStatusLED(true);
  }

  if (leadOff && !prevLeadOff) {
    scheduleBuzzerMs(LEAD_OFF_BEEP_MS);
  }
  tickBuzzer();
  prevLeadOff = leadOff;
}

void setup() {
  Serial.begin(115200);
  delay(1000);

  pinMode(PIN_LO_PLUS, INPUT_PULLDOWN);
  pinMode(PIN_LO_MINUS, INPUT_PULLDOWN);
  pinMode(PIN_AD8232_SDN, OUTPUT);
  digitalWrite(PIN_AD8232_SDN, HIGH);
  pinMode(PIN_LED, OUTPUT);
  pinMode(PIN_BUZZER, OUTPUT);
  setStatusLED(false);
  setBuzzer(false);

  diag("neuro-project ESP32 firmware (hardware rev 1)");
  diag("Educational prototype — NOT a medical device");
  diag("ADS1015 VDD: wire module VDD to ESP32 3.3V pin");

  delay(150);

  if (initAds1015()) {
    adsFallbackMode = false;
  } else {
    startI2C(PIN_SDA, PIN_SCL);
    startFallbackMode();
  }

  diag("Sample rate target: 500 Hz (ADS1015 conversion 1600 SPS)");
  Serial.println(F("# timestamp_us,raw,voltage,lead_off"));

  acquisitionEnabled = true;
  setStatusLED(true);
  nextSampleUs = micros();
  lastHeartbeatMs = millis();
}

void loop() {
  if (!acquisitionEnabled) return;

  pollHostCommands();
  tickBuzzer();

  const uint32_t nowUs = micros();
  if ((int32_t)(nowUs - nextSampleUs) >= 0) {
    const bool leadOff = readLeadOffDebounced();
    lastEmittedLeadOff = leadOff;

    int16_t raw;
    float voltage;
    if (adsFallbackMode) {
      fallbackSample(&raw, &voltage);
    } else {
      raw = ads.readADC_SingleEnded(0);
      voltage = ads.computeVolts(raw);
    }

    emitSample(nowUs, raw, voltage, leadOff);
    updateLeadFeedback(leadOff);

    sampleCount++;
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
      emitStatusHeartbeat();
      if (initAds1015()) {
        adsFallbackMode = false;
        diag("ADS1015 recovered — switching to real ADC");
        diag("mode=ads");
      } else {
        startI2C(PIN_SDA, PIN_SCL);
      }
    } else {
      Serial.print(F(" mode=ads addr=0x"));
      printHexAddr(adsI2cAddr);
      Serial.println();
    }
    emitStatusHeartbeat();
  }
}