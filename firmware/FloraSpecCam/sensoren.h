// Sensoren an der Kamera (floraspec-14): DHT22 (Temperatur + Luftfeuchte) und kapazitiver Bodenfeuchte-Sensor.
// Auf dem ESP32-S3 CAM (Pinbelegung ESP32-S3-EYE) sind GPIO 21 und GPIO 1 frei (nicht Kamera, nicht SD-Karte):
//   DHT22 DATA → GPIO 21 (Pull-up 10 kΩ nach 3V3, auf 3-Pin-Modulen schon drauf), Bodenfeuchte AOUT → GPIO 1 (ADC1).
// Ohne angeschlossene Sensoren passiert nichts: /status meldet dann einfach keine Werte.
#pragma once
#include <Arduino.h>

#define SENSOR_DHT_PIN 21
#define SENSOR_BODEN_PIN 1

struct SensorWerte {
  bool dhtOk;            // letzte DHT-Messung gültig und höchstens 2 Min. alt
  float temp, rlf;       // °C, %
  bool bodenDa;          // ein Bodensensor steckt (Spannung plausibel und ruhig)
  int bodenMv;           // Mittelwert in mV (kleiner = feuchter), -1 = noch nicht gemessen
  int bodenStreuung;     // Standardabweichung in mV (offener Eingang rauscht stark)
};

void sensorStart();                          // in setup(), nach pufferStart() (braucht kameraSperre)
SensorWerte sensorWerte();
int sensorStatusJson(char *p, size_t n);     // ,"temperatur":…,"luftfeuchte":…,"boden_mv":…,"boden_da":… (beginnt mit Komma)
