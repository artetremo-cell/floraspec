// Sensoren an der Kamera (ab floraspec-17 mit automatischer Erkennung).
// Die Kamera sucht beim Start an allen freien Pins (SENSOR_PINS) selbst, was angeschlossen ist:
//   - DHT22/AM2302 und DHT11 (Temperatur + Luftfeuchte, ein Datenpin)
//   - DS18B20 (nur Temperatur, 1-Wire, ein Sensor je Pin)
//   - analoger Sensor (kapazitive Bodenfeuchte) – nur GPIO 1 und 3 (ADC1; ADC2 geht nicht zusammen mit WLAN)
//   - I²C an zwei Pins mit Pull-up: SHT3x, SHT4x (0x44/0x45), AHT10/AHT20/DHT20 (0x38), BME280/BMP280 (0x76/0x77)
// Gefundene Sensoren merkt sie sich (NVS) und prüft sie beim nächsten Start zuerst; alle SUCHE_ALLE_MS sucht sie an
// den noch freien Pins nach neu eingesteckten. /sensoren/suchen?neu=1 vergisst alle und sucht komplett neu.
// Ohne angeschlossene Sensoren passiert nichts: /status meldet dann einfach keine Werte.
#pragma once
#include <Arduino.h>
#include <esp_http_server.h>

// Freie Pins auf dem ESP32-S3 CAM (Pinbelegung ESP32-S3-EYE): nicht Kamera, nicht SD (38–40), nicht Flash/PSRAM,
// nicht USB (19/20), nicht Strapping (0, 45, 46), nicht LEDs (2 blau, 48 RGB). Reihenfolge = Suchreihenfolge.
#define SENSOR_PINS {21, 47, 14, 1, 3, 41, 42}
#define SENSOR_MAX 8

enum SensorTyp : uint8_t {
  ST_KEIN = 0, ST_DHT22, ST_DHT11, ST_DS18B20, ST_ANALOG, ST_SHT3X, ST_SHT4X, ST_AHT, ST_BME280, ST_BMP280
};

struct Sensor {
  uint8_t typ, pin, pin2, adr;   // I²C: pin = SDA, pin2 = SCL, adr = Adresse; sonst pin2 = adr = 0
  bool ok;                       // letzte Messung gültig und frisch
  float temp, rlf, druck;        // °C, %, hPa – NAN, wenn der Sensor das nicht misst oder noch nichts kam
  int mv, streuung;              // nur analog: Mittelwert / Streuung in mV
  bool da;                       // nur analog: Sensor steckt (Spannung plausibel und ruhig)
};

// Alte Sicht (bis floraspec-16): erster Sensor mit Temperatur + Luftfeuchte, erster analoger Sensor
struct SensorWerte {
  bool dhtOk;
  float temp, rlf;
  bool bodenDa;
  int bodenMv;           // -1 = kein analoger Sensor / noch nicht gemessen
  int bodenStreuung;
};

void sensorStart();                          // in setup(), nach pufferStart() (braucht kameraSperre)
SensorWerte sensorWerte();
int sensorListe(Sensor *aus, int max);       // Kopie der erkannten Sensoren
void sensorId(const Sensor &s, char *p, size_t n);   // z. B. „dht22-21“, „analog-1“, „bme280-41-42-76“
const char *sensorTypName(uint8_t typ);
int sensorStatusJson(char *p, size_t n);     // ,"temperatur":…,"luftfeuchte":…,"boden_mv":…,"sensoren":[…] (beginnt mit Komma)
int sensorCsv(char *p, size_t n);            // „dht22-21=t21.5h50.1;analog-1=m2180d1“ für messwerte.csv
void sensorHandlerRegistrieren(httpd_handle_t server);
