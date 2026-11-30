/*
 * ============================================================
 * ESP32-WROOM-32 — Biosignal acquisition (standalone)
 * ============================================================
 *
 * No Arduino Mega / no LCD in this build.
 *
 * Role:
 *   - Read AD8232 conditioned output via ADS1015 (A0)
 *   - Sample at ~250 Hz (micros timing, non-blocking)
 *   - Read AD8232 lead-off (LO+, LO-)
 *   - Status LED + buzzer for lead-off
 *   - Stream CSV over USB Serial
 *
 * CSV: timestamp_us,raw,voltage,lead_off
 * Diagnostics start with '#'
 *
 * SAFETY: Educational prototype only — NOT a medical device.
 * Do not attach electrodes to a person while USB / mains-connected
 * equipment is connected.
 * ============================================================
 */

#include <Arduino.h>
#include <Wire.h>
#include <Adafruit_ADS1X15.h>

// ------------------------------------------------------------
// Pin map (ESP32-WROOM-32 only)
// ------------------------------------------------------------

static const int PIN_SDA = 21;
static const int PIN_SCL = 22;

static const int PIN_LO_PLUS = 32;   // AD8232 LO+
static const int PIN_LO_MINUS = 34;  // AD8232 LO- (input-only GPIO)

static const int PIN_LED = 2;        // status LED (via resistor)
static const int PIN_BUZZER = 4;     // active buzzer via NPN
static const int PIN_ADS_VDD = 19;   // 3.3V to ADS1015 VDD

// ------------------------------------------------------------
// Sampling: 250 Hz => 4000 us
// ------------------------------------------------------------

static const uint32_t SAMPLE_RATE_HZ = 250;
static const uint32_t SAMPLE_INTERVAL_US = 1000000UL / SAMPLE_RATE_HZ;
static const uint32_t HEARTBEAT_INTERVAL_MS = 5000;

static const uint8_t ADS_ADDRS[] = {0x48, 0x49, 0x4A, 0x4B};
static const uint32_t I2C_HZ = 50000UL;

Adafruit_ADS1015 ads;
static uint8_t adsI2cAddr = 0x48;
static int pinSda = PIN_SDA;
static int pinScl = PIN_SCL;

static uint32_t nextSampleUs = 0;
static uint32_t lastHeartbeatMs = 0;
static uint32_t sampleCount = 0;
static bool acquisitionEnabled = false;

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

static void powerAds1015() {
  pinMode(PIN_ADS_VDD, OUTPUT);
  digitalWrite(PIN_ADS_VDD, HIGH);
  diag("ADS1015 power ON (GPIO19 = 3.3V). Also OK to use ESP32 3.3V pin for VDD.");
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
    diag("I2C scan: no devices found");
    diag("ADS1015 LED is often dim or missing; measure 3.3V on VDD");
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
      return true;
    }
    delay(40);
  }
  return false;
}

static bool initAds1015() {
  const int maps[][2] = {{PIN_SDA, PIN_SCL}, {PIN_SCL, PIN_SDA}};
  for (uint8_t m = 0; m < 2; m++) {
    startI2C(maps[m][0], maps[m][1]);
    scanI2C();
    for (uint8_t i = 0; i < sizeof(ADS_ADDRS); i++) {
      if (tryBeginAds(ADS_ADDRS[i])) {
        Serial.print(F("# ADS1015 detected at 0x"));
        printHexAddr(adsI2cAddr);
        Serial.print(F(" SDA=GPIO"));
        Serial.print(pinSda);
        Serial.print(F(" SCL=GPIO"));
        Serial.println(pinScl);
        return true;
      }
    }
    if (m == 0) {
      diag("No ADS1015 on GPIO21/22 — retrying swapped SDA/SCL");
    }
  }
  return false;
}

static void haltAdsMissing() {
  diag("ERROR: ADS1015 not found on I2C");
  diag("Check: VDD=ESP32 3.3V (not 5V), GND, SDA, SCL, ADDR=GND");
  diag("Tried GPIO21/22 and swapped 22/21, addresses 0x48-0x4B");
  diag("Acquisition stopped. Reset after fixing wiring.");
  acquisitionEnabled = false;

  while (true) {
    setStatusLED(true);
    delay(200);
    setStatusLED(false);
    delay(200);
    diag("waiting — ADS1015 still missing");
  }
}

void setup() {
  Serial.begin(115200);
  delay(1000);

  pinMode(PIN_LO_PLUS, INPUT);
  pinMode(PIN_LO_MINUS, INPUT);
  pinMode(PIN_LED, OUTPUT);
  pinMode(PIN_BUZZER, OUTPUT);
  setStatusLED(false);
  setBuzzer(false);

  diag("ESP32 standalone biosignal firmware");
  diag("No Mega / no LCD in this build");
  diag("Educational prototype — NOT a medical device");

  powerAds1015();
  delay(150);

  if (!initAds1015()) {
    haltAdsMissing();
  }

  diag("ADS1015 ready, gain=GAIN_ONE");
  diag("Sample rate target: 250 Hz");
  Serial.println(F("# timestamp_us,raw,voltage,lead_off"));

  setStatusLED(true);
  acquisitionEnabled = true;
  nextSampleUs = micros();
  lastHeartbeatMs = millis();
}

void loop() {
  if (!acquisitionEnabled) {
    return;
  }

  const uint32_t nowUs = micros();

  if ((int32_t)(nowUs - nextSampleUs) >= 0) {
    const uint32_t timestampUs = nowUs;

    const bool leadOff =
        (digitalRead(PIN_LO_PLUS) == HIGH) ||
        (digitalRead(PIN_LO_MINUS) == HIGH);

    const int16_t raw = ads.readADC_SingleEnded(0);
    const float voltage = ads.computeVolts(raw);

    Serial.print(timestampUs);
    Serial.print(',');
    Serial.print(raw);
    Serial.print(',');
    Serial.print(voltage, 6);
    Serial.print(',');
    Serial.println(leadOff ? 1 : 0);

    // Serial Plotter friendly (Arduino IDE 2 labeled series)
    Serial.print(F("voltage:"));
    Serial.print(voltage, 6);
    Serial.print(F(",raw:"));
    Serial.print(raw);
    Serial.print(F(",lead_off:"));
    Serial.println(leadOff ? 1 : 0);

    // Lead-off indicators (Mega/LCD removed)
    if (leadOff) {
      setStatusLED(false);
      setBuzzer(true);
    } else {
      setStatusLED(true);
      setBuzzer(false);
    }

    sampleCount++;
    nextSampleUs += SAMPLE_INTERVAL_US;
    if ((int32_t)(nowUs - nextSampleUs) > (int32_t)(SAMPLE_INTERVAL_US * 4)) {
      nextSampleUs = nowUs + SAMPLE_INTERVAL_US;
      diag("timing resync (host/USB backlog)");
    }
  }

  const uint32_t nowMs = millis();
  if ((nowMs - lastHeartbeatMs) >= HEARTBEAT_INTERVAL_MS) {
    lastHeartbeatMs = nowMs;
    Serial.print(F("# heartbeat samples="));
    Serial.println(sampleCount);
  }
}
