// Sensoren an der Kamera – siehe sensoren.h
#include "sensoren.h"
#include "puffer.h"
#include "diagnose.h"
#include <DHT.h>
#include <math.h>

#define DHT_ALLE_MS 30000         // DHT22 höchstens alle 2 s; alle 30 s reicht für FloraSpec
#define DHT_GUELTIG_MS 120000     // ältere Werte meldet /status nicht mehr
#define BODEN_PROBEN 32
#define BODEN_MAX_STREUUNG 150    // mV – darüber rauscht ein offener Eingang (Sensor nicht gesteckt, ±300 mV und mehr).
                                  // Ein gesteckter Sensor streut am Tisch ~15 mV, im Zelt bei schwachem WLAN (volle
                                  // Sendeleistung stört den ADC) 70–100 mV – darum robust gemessen, siehe bodenMessen()
#define BODEN_MIN_MV 500          // darunter: kein Signal (Sensor fehlt oder Kabel ab)

static DHT dht(SENSOR_DHT_PIN, DHT22);
static portMUX_TYPE werteSperre = portMUX_INITIALIZER_UNLOCKED;
static SensorWerte werte = {false, NAN, NAN, false, -1, 0};
static uint32_t dhtZeit = 0;      // millis() der letzten gültigen Messung
static uint32_t dhtFehlerSerie = 0;

static void dhtMessen() {
  // Der DHT-Treiber sperrt für ~5 ms die Interrupts: nicht mitten in eine Kamera-Aufnahme hinein
  if (xSemaphoreTake(kameraSperre, pdMS_TO_TICKS(5000)) != pdTRUE) return;
  bool ok = dht.read(true);
  float t = ok ? dht.readTemperature() : NAN, h = ok ? dht.readHumidity() : NAN;
  xSemaphoreGive(kameraSperre);
  if (ok && isfinite(t) && isfinite(h) && t > -40 && t < 80 && h >= 0 && h <= 100) {
    portENTER_CRITICAL(&werteSperre);
    werte.temp = t;
    werte.rlf = h;
    portEXIT_CRITICAL(&werteSperre);
    dhtZeit = millis();
    if (dhtFehlerSerie >= 10) Serial.println("DHT22 liefert wieder Werte");
    dhtFehlerSerie = 0;
  } else if (++dhtFehlerSerie == 10 && dhtZeit) {   // nur melden, wenn er schon einmal ging (kein DHT = kein Fehler)
    Serial.println("DHT22 antwortet nicht mehr");
    diagFehler("dht22");
  }
}

// Robust gegen Funk-Spitzen: Proben sortieren, Mittel nur über die mittlere Hälfte, Streuung aus dem Quartilsabstand
// (IQR / 1,35 entspricht bei normalem Rauschen der Standardabweichung) – einzelne Ausreißer zählen so nicht.
static void bodenMessen() {
  int werteMv[BODEN_PROBEN];
  for (int i = 0; i < BODEN_PROBEN; i++) {
    werteMv[i] = analogReadMilliVolts(SENSOR_BODEN_PIN);
    delay(10);
  }
  for (int i = 1; i < BODEN_PROBEN; i++)
    for (int j = i; j > 0 && werteMv[j] < werteMv[j - 1]; j--) { int t = werteMv[j]; werteMv[j] = werteMv[j - 1]; werteMv[j - 1] = t; }
  int summe = 0;
  for (int i = BODEN_PROBEN / 4; i < BODEN_PROBEN * 3 / 4; i++) summe += werteMv[i];
  int mittel = summe / (BODEN_PROBEN / 2);
  int streuung = (int)((werteMv[BODEN_PROBEN * 3 / 4] - werteMv[BODEN_PROBEN / 4]) / 1.35f);
  portENTER_CRITICAL(&werteSperre);
  werte.bodenMv = mittel;
  werte.bodenStreuung = streuung;
  werte.bodenDa = streuung <= BODEN_MAX_STREUUNG && mittel >= BODEN_MIN_MV;
  portEXIT_CRITICAL(&werteSperre);
}

static void sensorAufgabe(void *) {
  vTaskDelay(pdMS_TO_TICKS(2500));              // DHT22 braucht nach dem Einschalten ~2 s
  uint32_t letzteDht = 0;
  bool erste = true;
  for (;;) {
    if (erste || millis() - letzteDht >= DHT_ALLE_MS) {
      dhtMessen();
      letzteDht = millis();
    }
    bodenMessen();
    if (erste) {
      SensorWerte w = sensorWerte();
      if (w.dhtOk) Serial.printf("DHT22: %.1f °C, %.1f %%\n", w.temp, w.rlf);
      else Serial.println("DHT22: keine Antwort (nicht angeschlossen?)");
      Serial.printf("Bodenfeuchte: %d mV (Streuung %d mV) – %s\n", w.bodenMv, w.bodenStreuung,
                    w.bodenDa ? "Sensor erkannt" : "kein Sensor erkannt");
      erste = false;
    }
    vTaskDelay(pdMS_TO_TICKS(10000));
  }
}

void sensorStart() {
  pinMode(SENSOR_BODEN_PIN, INPUT);
  analogSetPinAttenuation(SENSOR_BODEN_PIN, ADC_11db);   // bis ~3,1 V
  dht.begin();
  xTaskCreatePinnedToCore(sensorAufgabe, "sensoren", 4096, nullptr, 1, nullptr, 0);
}

SensorWerte sensorWerte() {
  portENTER_CRITICAL(&werteSperre);
  SensorWerte w = werte;
  portEXIT_CRITICAL(&werteSperre);
  w.dhtOk = dhtZeit && millis() - dhtZeit < DHT_GUELTIG_MS;
  return w;
}

int sensorStatusJson(char *p, size_t n) {
  SensorWerte w = sensorWerte();
  int k = 0;
  if (w.dhtOk) k += snprintf(p + k, n - k, ",\"temperatur\":%.1f,\"luftfeuchte\":%.1f", w.temp, w.rlf);
  if (w.bodenMv >= 0 && (size_t)k < n)
    k += snprintf(p + k, n - k, ",\"boden_mv\":%d,\"boden_streuung\":%d,\"boden_da\":%s", w.bodenMv, w.bodenStreuung,
                  w.bodenDa ? "true" : "false");
  return (size_t)k < n ? k : (int)n - 1;
}
