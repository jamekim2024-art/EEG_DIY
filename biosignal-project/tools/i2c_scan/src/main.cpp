/*
 * ESP32 I2C scanner — ADS1015 wiring diagnostic
 * Tries GPIO21/22 and swapped 22/21. SDA/SCL need pull-ups (module or 4.7k to 3.3V).
 */

#include <Arduino.h>
#include <Wire.h>

static const uint32_t I2C_HZ = 50000UL;

static void recover(int sda, int scl) {
  Wire.end();
  pinMode(sda, INPUT_PULLUP);
  pinMode(scl, OUTPUT);
  for (int i = 0; i < 9; i++) {
    digitalWrite(scl, HIGH);
    delayMicroseconds(5);
    if (digitalRead(sda) == HIGH) break;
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

static uint8_t scan(int sda, int scl) {
  recover(sda, scl);
  delay(10);
  Wire.begin(sda, scl, I2C_HZ);
  Wire.setTimeOut(100);
  delay(50);

  Serial.print(F("# --- scan SDA=GPIO"));
  Serial.print(sda);
  Serial.print(F(" SCL=GPIO"));
  Serial.print(scl);
  Serial.println(F(" ---"));

  uint8_t found = 0;
  for (uint8_t addr = 1; addr < 127; addr++) {
    Wire.beginTransmission(addr);
    if (Wire.endTransmission() == 0) {
      Serial.print(F("# found 0x"));
      if (addr < 16) Serial.print('0');
      Serial.println(addr, HEX);
      found++;
    }
  }
  if (found == 0) {
    Serial.println(F("# no I2C devices — VDD=3.3V, GND, SDA, SCL, ADDR=GND"));
    Serial.println(F("# ADS1015 LED is often dim or missing; measure 3.3V on VDD"));
  }
  return found;
}

void setup() {
  Serial.begin(115200);
  delay(1000);
  Serial.println(F("# I2C scanner ready (tries 21/22 and swapped 22/21)"));
}

void loop() {
  uint8_t n = scan(21, 22);
  if (n == 0) {
    scan(22, 21);
  }
  delay(2000);
}
