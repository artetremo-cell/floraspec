// Sensoren an der Kamera mit automatischer Erkennung – siehe sensoren.h
#include "sensoren.h"
#include "puffer.h"
#include "diagnose.h"
#include "verbund_intern.h"
#include <Preferences.h>
#include <Wire.h>
#include <driver/gpio.h>
#include <math.h>

#define MESS_ALLE_MS 30000        // Temperatur/Luftfeuchte: alle 30 s (DHT22 höchstens alle 2 s)
#define GUELTIG_MS 120000         // ältere Werte meldet /status nicht mehr
#define SUCHE_ALLE_MS 300000      // freie Pins nach neu eingesteckten Sensoren absuchen
#define FEHLER_MELDEN 10          // so viele Fehlmessungen hintereinander → Diagnose-Fehler
#define BODEN_PROBEN 32
#define BODEN_MAX_STREUUNG 150    // mV – darüber rauscht ein offener Eingang (Sensor nicht gesteckt, ±300 mV und mehr).
                                  // Ein gesteckter Sensor streut am Tisch ~15 mV, im Zelt bei schwachem WLAN (volle
                                  // Sendeleistung stört den ADC) 70–100 mV – darum robust gemessen, siehe analogMessen()
#define BODEN_MIN_MV 500          // darunter: kein Signal (Sensor fehlt oder Kabel ab)
#define ANALOG_ERKENNEN_MIN 300   // Erkennung: ruhige Spannung in diesem Bereich = analoger Sensor. Darüber liegt eine
#define ANALOG_ERKENNEN_MAX 3000  // Leitung mit Pull-up (DHT, 1-Wire, I²C) – die ist digital.
#define SPRUNG_TEMP 5.0f          // größerer Sprung zur letzten Messung: erst glauben, wenn die nächste ihn bestätigt
#define SPRUNG_RLF 20.0f

static const uint8_t PINS[] = SENSOR_PINS;
static Sensor liste[SENSOR_MAX];
static uint32_t zeit[SENSOR_MAX];       // millis() der letzten gültigen Messung
static uint16_t fehler[SENSOR_MAX];
static float verdacht[SENSOR_MAX][2];   // unbestätigter Sprung (temp, rlf)
static int anzahl = 0;
static portMUX_TYPE werteSperre = portMUX_INITIALIZER_UNLOCKED;
static portMUX_TYPE zeitkritisch = portMUX_INITIALIZER_UNLOCKED;
static volatile bool sucheAngefordert = false, sucheNeu = false, sucheLaeuft = false;
static Preferences sprefs;
static TaskHandle_t aufgabe = nullptr;

const char *sensorTypName(uint8_t typ) {
  switch (typ) {
    case ST_DHT22: return "dht22";
    case ST_DHT11: return "dht11";
    case ST_DS18B20: return "ds18b20";
    case ST_ANALOG: return "analog";
    case ST_SHT3X: return "sht3x";
    case ST_SHT4X: return "sht4x";
    case ST_AHT: return "aht";
    case ST_BME280: return "bme280";
    case ST_BMP280: return "bmp280";
    default: return "?";
  }
}

static bool istI2c(uint8_t typ) { return typ >= ST_SHT3X; }

void sensorId(const Sensor &s, char *p, size_t n) {
  if (istI2c(s.typ)) snprintf(p, n, "%s-%u-%u-%02x", sensorTypName(s.typ), s.pin, s.pin2, s.adr);
  else snprintf(p, n, "%s-%u", sensorTypName(s.typ), s.pin);
}

static Sensor neuerSensor(uint8_t typ, uint8_t pin, uint8_t pin2 = 0, uint8_t adr = 0) {
  Sensor s = {};
  s.typ = typ; s.pin = pin; s.pin2 = pin2; s.adr = adr;
  s.temp = s.rlf = s.druck = NAN;
  s.mv = -1;
  return s;
}

// ------------------------------------------------------------------ DHT22 / DHT11 (eigenes Lesen: rohe 5 Bytes)
static int32_t pulsDauer(uint8_t pin, int pegel) {   // µs, solange der Pegel anliegt; -1 = Zeitüberschreitung
  uint32_t t0 = micros();
  while (gpio_get_level((gpio_num_t)pin) == pegel)
    if (micros() - t0 > 300) return -1;
  return micros() - t0;
}

// lang = 20 ms Startsignal (DHT11 braucht ≥ 18 ms), sonst 1,1 ms (DHT22). 0 = gelesen, 1 = keine Antwort, 2 = Lesefehler
static int dhtRoh(uint8_t pin, bool lang, uint8_t d[5]) {
  pinMode(pin, INPUT_PULLUP);
  delay(2);
  pinMode(pin, OUTPUT);
  digitalWrite(pin, LOW);
  if (lang) delay(20);
  else delayMicroseconds(1100);
  pinMode(pin, INPUT_PULLUP);
  delayMicroseconds(40);
  int32_t takte[80];
  bool antwort = true, gut = true;
  portENTER_CRITICAL(&zeitkritisch);
  if (pulsDauer(pin, 1) < 0 || pulsDauer(pin, 0) < 0 || pulsDauer(pin, 1) < 0) antwort = false;   // Antwort 80/80 µs
  else
    for (int i = 0; i < 80 && gut; i += 2) {
      takte[i] = pulsDauer(pin, 0);
      takte[i + 1] = pulsDauer(pin, 1);
      if (takte[i] < 0 || takte[i + 1] < 0) gut = false;
    }
  portEXIT_CRITICAL(&zeitkritisch);
  if (!antwort) return 1;
  if (!gut) return 2;
  memset(d, 0, 5);
  for (int i = 0; i < 40; i++)
    if (takte[2 * i + 1] > takte[2 * i]) d[i / 8] |= 0x80 >> (i % 8);
  return ((uint8_t)(d[0] + d[1] + d[2] + d[3]) == d[4]) ? 0 : 2;
}

static bool alsDht22(const uint8_t d[5], float *t, float *h) {
  *h = ((d[0] << 8) | d[1]) * 0.1f;
  *t = (((d[2] & 0x7f) << 8) | d[3]) * 0.1f * ((d[2] & 0x80) ? -1 : 1);
  return *h >= 0 && *h <= 100 && *t > -40 && *t < 80;
}

static bool alsDht11(const uint8_t d[5], float *t, float *h) {
  *h = d[0] + d[1] * 0.1f;
  *t = (d[2] + (d[3] & 0x0f) * 0.1f) * ((d[3] & 0x80) ? -1 : 1);
  return d[1] == 0 && *h >= 5 && *h <= 95 && *t > -20 && *t < 60;   // DHT11: Luftfeuchte ganzzahlig
}

// Erkennung: DHT22 antwortet auf das kurze Startsignal. Ein DHT11, der auch darauf antwortet, liefert als DHT22
// gelesen unmögliche Werte (Luftfeuchte = Byte·25,6) – dann ist es ein DHT11.
static uint8_t dhtErkennen(uint8_t pin) {
  uint8_t d[5];
  float t, h;
  for (int versuch = 0; versuch < 2; versuch++) {
    if (versuch) delay(2100);
    int r = dhtRoh(pin, false, d);
    if (r == 0) {
      if (alsDht22(d, &t, &h)) return ST_DHT22;
      if (alsDht11(d, &t, &h)) return ST_DHT11;
    }
    if (r == 1) {
      if (dhtRoh(pin, true, d) == 0) {
        if (alsDht22(d, &t, &h)) return ST_DHT22;
        if (alsDht11(d, &t, &h)) return ST_DHT11;
      }
      return ST_KEIN;   // auch auf das lange Signal nichts: kein DHT
    }
  }
  return ST_KEIN;
}

// ------------------------------------------------------------------ DS18B20 (1-Wire, ein Sensor je Pin, Skip ROM)
static void owModus(uint8_t pin) {
  gpio_reset_pin((gpio_num_t)pin);
  gpio_set_direction((gpio_num_t)pin, GPIO_MODE_INPUT_OUTPUT_OD);
  gpio_set_pull_mode((gpio_num_t)pin, GPIO_PULLUP_ONLY);
  gpio_set_level((gpio_num_t)pin, 1);
}

static bool owReset(uint8_t pin) {
  gpio_set_level((gpio_num_t)pin, 0);
  delayMicroseconds(480);
  portENTER_CRITICAL(&zeitkritisch);
  gpio_set_level((gpio_num_t)pin, 1);
  delayMicroseconds(70);
  bool da = gpio_get_level((gpio_num_t)pin) == 0;
  portEXIT_CRITICAL(&zeitkritisch);
  delayMicroseconds(410);
  return da && gpio_get_level((gpio_num_t)pin) == 1;   // danach muss die Leitung wieder frei sein
}

static void owBit(uint8_t pin, bool b) {
  portENTER_CRITICAL(&zeitkritisch);
  gpio_set_level((gpio_num_t)pin, 0);
  delayMicroseconds(b ? 6 : 60);
  gpio_set_level((gpio_num_t)pin, 1);
  portEXIT_CRITICAL(&zeitkritisch);
  delayMicroseconds(b ? 64 : 10);
}

static bool owLesen(uint8_t pin) {
  portENTER_CRITICAL(&zeitkritisch);
  gpio_set_level((gpio_num_t)pin, 0);
  delayMicroseconds(3);
  gpio_set_level((gpio_num_t)pin, 1);
  delayMicroseconds(10);
  bool b = gpio_get_level((gpio_num_t)pin);
  portEXIT_CRITICAL(&zeitkritisch);
  delayMicroseconds(53);
  return b;
}

static void owSchreiben(uint8_t pin, uint8_t v) {
  for (int i = 0; i < 8; i++) owBit(pin, (v >> i) & 1);
}

static uint8_t owByte(uint8_t pin) {
  uint8_t v = 0;
  for (int i = 0; i < 8; i++)
    if (owLesen(pin)) v |= 1 << i;
  return v;
}

static uint8_t crc8Dallas(const uint8_t *d, int n) {
  uint8_t crc = 0;
  for (int i = 0; i < n; i++) {
    uint8_t b = d[i];
    for (int j = 0; j < 8; j++) {
      uint8_t mix = (crc ^ b) & 1;
      crc >>= 1;
      if (mix) crc ^= 0x8c;
      b >>= 1;
    }
  }
  return crc;
}

static uint8_t dsFamilie[SENSOR_MAX];   // 0x28 DS18B20, 0x22 DS1822, 0x10 DS18S20 (halbe Grad)

static uint8_t dsErkennen(uint8_t pin) {   // Familiencode oder 0
  owModus(pin);
  uint8_t rom[8] = {};
  bool ok = owReset(pin);
  if (ok) {
    owSchreiben(pin, 0x33);   // Read ROM (nur ein Sensor am Pin)
    for (auto &b : rom) b = owByte(pin);
  }
  gpio_reset_pin((gpio_num_t)pin);
  if (!ok || crc8Dallas(rom, 7) != rom[7]) return 0;
  return (rom[0] == 0x28 || rom[0] == 0x22 || rom[0] == 0x10) ? rom[0] : 0;
}

static bool dsMessen(uint8_t pin, uint8_t familie, float *t) {
  owModus(pin);
  bool ok = owReset(pin);
  if (ok) {
    owSchreiben(pin, 0xcc);   // Skip ROM
    owSchreiben(pin, 0x44);   // Messung starten (12 bit: bis 750 ms)
    uint32_t t0 = millis();
    while (!owLesen(pin) && millis() - t0 < 1000) vTaskDelay(pdMS_TO_TICKS(10));
    ok = owReset(pin);
  }
  uint8_t d[9] = {};
  if (ok) {
    owSchreiben(pin, 0xcc);
    owSchreiben(pin, 0xbe);   // Scratchpad lesen
    for (auto &b : d) b = owByte(pin);
  }
  if (!ok || crc8Dallas(d, 8) != d[8] || (d[0] == 0xff && d[1] == 0xff)) return false;
  int16_t roh = (int16_t)((d[1] << 8) | d[0]);
  *t = familie == 0x10 ? roh * 0.5f : roh / 16.0f;
  return *t > -55 && *t < 125 && !(roh == 0x0550 && familie != 0x10);   // 85,0 °C = Einschaltwert, keine Messung
}

// ------------------------------------------------------------------ analog
static void analogMessen(uint8_t pin, int *mittel, int *streuung) {
  // Robust gegen Funk-Spitzen: Proben sortieren, Mittel nur über die mittlere Hälfte, Streuung aus dem Quartilsabstand
  // (IQR / 1,35 entspricht bei normalem Rauschen der Standardabweichung) – einzelne Ausreißer zählen so nicht.
  int w[BODEN_PROBEN];
  pinMode(pin, INPUT);
  analogSetPinAttenuation(pin, ADC_11db);   // bis ~3,1 V
  for (int i = 0; i < BODEN_PROBEN; i++) {
    w[i] = analogReadMilliVolts(pin);
    delay(10);
  }
  for (int i = 1; i < BODEN_PROBEN; i++)
    for (int j = i; j > 0 && w[j] < w[j - 1]; j--) { int t = w[j]; w[j] = w[j - 1]; w[j - 1] = t; }
  int summe = 0;
  for (int i = BODEN_PROBEN / 4; i < BODEN_PROBEN * 3 / 4; i++) summe += w[i];
  *mittel = summe / (BODEN_PROBEN / 2);
  *streuung = (int)((w[BODEN_PROBEN * 3 / 4] - w[BODEN_PROBEN / 4]) / 1.35f);
}

static bool istAdc1(uint8_t pin) { return pin >= 1 && pin <= 10; }

// ------------------------------------------------------------------ I²C (Wire = Port 0; die Kamera nutzt Port 1)
static uint8_t crc8Sensirion(const uint8_t *d, int n) {
  uint8_t crc = 0xff;
  for (int i = 0; i < n; i++) {
    crc ^= d[i];
    for (int j = 0; j < 8; j++) crc = (crc & 0x80) ? (crc << 1) ^ 0x31 : crc << 1;
  }
  return crc;
}

static bool i2cStart(uint8_t sda, uint8_t scl) {
  if (!Wire.begin(sda, scl, 100000)) return false;
  Wire.setTimeOut(30);
  return true;
}

static void i2cEnde(uint8_t sda, uint8_t scl) {
  Wire.end();
  pinMode(sda, INPUT);
  pinMode(scl, INPUT);
}

static bool i2cSchreiben(uint8_t adr, const uint8_t *d, int n) {
  Wire.beginTransmission(adr);
  Wire.write(d, n);
  return Wire.endTransmission() == 0;
}

static bool i2cLesen(uint8_t adr, uint8_t *d, int n) {
  if (Wire.requestFrom(adr, (uint8_t)n) != n) return false;
  for (int i = 0; i < n; i++) d[i] = Wire.read();
  return true;
}

static bool i2cRegister(uint8_t adr, uint8_t reg, uint8_t *d, int n) {
  Wire.beginTransmission(adr);
  Wire.write(reg);
  if (Wire.endTransmission(false) != 0) return false;
  return i2cLesen(adr, d, n);
}

static bool shtLesen(uint8_t adr, bool sht4, float *t, float *h) {
  uint8_t cmd3[2] = {0x24, 0x00}, cmd4 = 0xfd, d[6];
  if (!(sht4 ? i2cSchreiben(adr, &cmd4, 1) : i2cSchreiben(adr, cmd3, 2))) return false;
  delay(sht4 ? 12 : 20);
  if (!i2cLesen(adr, d, 6) || crc8Sensirion(d, 2) != d[2] || crc8Sensirion(d + 3, 2) != d[5]) return false;
  *t = -45 + 175.0f * ((d[0] << 8) | d[1]) / 65535.0f;
  float rh = ((d[3] << 8) | d[4]) / 65535.0f;
  *h = sht4 ? -6 + 125 * rh : 100 * rh;
  *h = constrain(*h, 0.0f, 100.0f);
  return true;
}

static bool ahtLesen(uint8_t adr, float *t, float *h) {
  uint8_t st;
  if (!i2cLesen(adr, &st, 1)) return false;
  if (!(st & 0x08)) {                       // nicht kalibriert: AHT20 0xBE, AHT10 0xE1
    uint8_t init20[3] = {0xbe, 0x08, 0x00}, init10[3] = {0xe1, 0x08, 0x00};
    if (!i2cSchreiben(adr, init20, 3)) i2cSchreiben(adr, init10, 3);
    delay(15);
  }
  uint8_t mess[3] = {0xac, 0x33, 0x00}, d[6];
  if (!i2cSchreiben(adr, mess, 3)) return false;
  uint32_t t0 = millis();
  do {
    delay(20);
    if (!i2cLesen(adr, d, 6)) return false;
  } while ((d[0] & 0x80) && millis() - t0 < 200);
  if (d[0] & 0x80) return false;
  uint32_t rh = ((uint32_t)d[1] << 12) | ((uint32_t)d[2] << 4) | (d[3] >> 4);
  uint32_t tr = ((uint32_t)(d[3] & 0x0f) << 16) | ((uint32_t)d[4] << 8) | d[5];
  *h = rh * 100.0f / 1048576.0f;
  *t = tr * 200.0f / 1048576.0f - 50;
  return *h >= 0 && *h <= 100 && *t > -40 && *t < 85;
}

struct BmeKal {
  uint16_t T1, P1; int16_t T2, T3, P2, P3, P4, P5, P6, P7, P8, P9;
  uint8_t H1, H3; int16_t H2, H4, H5; int8_t H6;
  bool gelesen;
};
static BmeKal bmeKal[SENSOR_MAX];

static bool bmeKalLesen(uint8_t adr, bool mitFeuchte, BmeKal &k) {
  uint8_t c[26];
  if (!i2cRegister(adr, 0x88, c, 24)) return false;
  auto u = [&](int i) { return (uint16_t)(c[i] | (c[i + 1] << 8)); };
  k.T1 = u(0); k.T2 = (int16_t)u(2); k.T3 = (int16_t)u(4);
  k.P1 = u(6); k.P2 = (int16_t)u(8); k.P3 = (int16_t)u(10); k.P4 = (int16_t)u(12); k.P5 = (int16_t)u(14);
  k.P6 = (int16_t)u(16); k.P7 = (int16_t)u(18); k.P8 = (int16_t)u(20); k.P9 = (int16_t)u(22);
  if (mitFeuchte) {
    uint8_t h1, e[7];
    if (!i2cRegister(adr, 0xa1, &h1, 1) || !i2cRegister(adr, 0xe1, e, 7)) return false;
    k.H1 = h1;
    k.H2 = (int16_t)(e[0] | (e[1] << 8));
    k.H3 = e[2];
    k.H4 = (int16_t)((e[3] << 4) | (e[4] & 0x0f));
    k.H5 = (int16_t)((e[5] << 4) | (e[4] >> 4));
    k.H6 = (int8_t)e[6];
  }
  k.gelesen = k.T1 != 0 && k.P1 != 0;
  return k.gelesen;
}

static bool bmeLesen(uint8_t adr, bool mitFeuchte, BmeKal &k, float *t, float *h, float *p) {
  if (!k.gelesen && !bmeKalLesen(adr, mitFeuchte, k)) return false;
  uint8_t hum[2] = {0xf2, 0x01}, meas[2] = {0xf4, 0x25};   // je 1× Überabtastung, Einzelmessung (forced)
  if (mitFeuchte && !i2cSchreiben(adr, hum, 2)) return false;
  if (!i2cSchreiben(adr, meas, 2)) return false;
  uint8_t st = 0x08;
  uint32_t t0 = millis();
  do {
    delay(10);
    if (!i2cRegister(adr, 0xf3, &st, 1)) return false;
  } while ((st & 0x08) && millis() - t0 < 200);
  uint8_t d[8];
  if (!i2cRegister(adr, 0xf7, d, mitFeuchte ? 8 : 6)) return false;
  int32_t adcP = ((int32_t)d[0] << 12) | ((int32_t)d[1] << 4) | (d[2] >> 4);
  int32_t adcT = ((int32_t)d[3] << 12) | ((int32_t)d[4] << 4) | (d[5] >> 4);
  if (adcT == 0x80000) return false;   // Messung abgeschaltet / nicht fertig
  // Ausgleichsformeln aus dem Bosch-Datenblatt (Gleitkomma-Fassung)
  double v1 = (adcT / 16384.0 - k.T1 / 1024.0) * k.T2;
  double v2 = (adcT / 131072.0 - k.T1 / 8192.0) * (adcT / 131072.0 - k.T1 / 8192.0) * k.T3;
  double tFein = v1 + v2;
  *t = tFein / 5120.0;
  v1 = tFein / 2.0 - 64000.0;
  v2 = v1 * v1 * k.P6 / 32768.0;
  v2 = v2 + v1 * k.P5 * 2.0;
  v2 = v2 / 4.0 + k.P4 * 65536.0;
  v1 = (k.P3 * v1 * v1 / 524288.0 + k.P2 * v1) / 524288.0;
  v1 = (1.0 + v1 / 32768.0) * k.P1;
  if (v1 != 0) {
    double pa = 1048576.0 - adcP;
    pa = (pa - v2 / 4096.0) * 6250.0 / v1;
    v1 = k.P9 * pa * pa / 2147483648.0;
    v2 = pa * k.P8 / 32768.0;
    pa = pa + (v1 + v2 + k.P7) / 16.0;
    *p = pa / 100.0;
  } else {
    *p = NAN;
  }
  if (mitFeuchte) {
    int32_t adcH = ((int32_t)d[6] << 8) | d[7];
    double vh = tFein - 76800.0;
    vh = (adcH - (k.H4 * 64.0 + k.H5 / 16384.0 * vh)) *
         (k.H2 / 65536.0 * (1.0 + k.H6 / 67108864.0 * vh * (1.0 + k.H3 / 67108864.0 * vh)));
    vh = vh * (1.0 - k.H1 * vh / 524288.0);
    *h = constrain((float)vh, 0.0f, 100.0f);
  }
  return *t > -40 && *t < 85;
}

// Alle bekannten Adressen an einem Pinpaar durchprobieren; gefundene Sensoren → aus[], Anzahl zurück
static int i2cErkennen(uint8_t sda, uint8_t scl, Sensor *aus, int platz) {
  if (!i2cStart(sda, scl)) return 0;
  int n = 0;
  const uint8_t adressen[] = {0x44, 0x45, 0x38, 0x76, 0x77};
  for (uint8_t a : adressen) {
    if (n >= platz) break;
    Wire.beginTransmission(a);
    if (Wire.endTransmission() != 0) continue;
    float t, h, p;
    uint8_t typ = ST_KEIN;
    if (a == 0x44 || a == 0x45) {
      if (shtLesen(a, true, &t, &h)) typ = ST_SHT4X;
      else {
        delay(5);
        if (shtLesen(a, false, &t, &h)) typ = ST_SHT3X;
      }
    } else if (a == 0x38) {
      if (ahtLesen(a, &t, &h)) typ = ST_AHT;
    } else {
      uint8_t id = 0;
      if (i2cRegister(a, 0xd0, &id, 1)) typ = id == 0x60 ? ST_BME280 : (id >= 0x56 && id <= 0x58) ? ST_BMP280 : ST_KEIN;
    }
    if (typ != ST_KEIN) aus[n++] = neuerSensor(typ, sda, scl, a);
  }
  i2cEnde(sda, scl);
  return n;
}

// Interner Pull-down gegen externen Pull-up: Leitung bleibt High → da hängt etwas mit Pull-up (I²C-Modul)
static bool hatPullup(uint8_t pin) {
  pinMode(pin, INPUT_PULLDOWN);
  delay(3);
  bool hoch = digitalRead(pin);
  pinMode(pin, INPUT);
  return hoch;
}

// ------------------------------------------------------------------ Liste, Speichern, Suche
static bool pinBelegt(uint8_t pin) {
  for (int i = 0; i < anzahl; i++)
    if (liste[i].pin == pin || (istI2c(liste[i].typ) && liste[i].pin2 == pin)) return true;
  return false;
}

static void listeSpeichern() {
  uint8_t roh[SENSOR_MAX * 5] = {};
  for (int i = 0; i < anzahl; i++) {
    roh[i * 5] = liste[i].typ; roh[i * 5 + 1] = liste[i].pin; roh[i * 5 + 2] = liste[i].pin2;
    roh[i * 5 + 3] = liste[i].adr; roh[i * 5 + 4] = dsFamilie[i];
  }
  sprefs.begin("sensoren", false);
  sprefs.putBytes("liste", roh, anzahl * 5);
  sprefs.end();
}

static void listeLaden() {
  uint8_t roh[SENSOR_MAX * 5];
  sprefs.begin("sensoren", true);
  size_t n = sprefs.getBytesLength("liste");
  if (n > sizeof(roh)) n = 0;
  if (n) sprefs.getBytes("liste", roh, n);
  sprefs.end();
  anzahl = 0;
  for (size_t i = 0; i + 5 <= n && anzahl < SENSOR_MAX; i += 5) {
    if (roh[i] == ST_KEIN || roh[i] > ST_BMP280) continue;
    liste[anzahl] = neuerSensor(roh[i], roh[i + 1], roh[i + 2], roh[i + 3]);
    dsFamilie[anzahl] = roh[i + 4];
    anzahl++;
  }
}

static void hinzufuegen(const Sensor &s, uint8_t familie = 0) {
  if (anzahl >= SENSOR_MAX) return;
  portENTER_CRITICAL(&werteSperre);
  liste[anzahl] = s;
  zeit[anzahl] = 0;
  fehler[anzahl] = 0;
  verdacht[anzahl][0] = verdacht[anzahl][1] = NAN;
  dsFamilie[anzahl] = familie;
  bmeKal[anzahl].gelesen = false;
  anzahl++;
  portEXIT_CRITICAL(&werteSperre);
  char id[32];
  sensorId(s, id, sizeof(id));
  Serial.printf("Sensor erkannt: %s\n", id);
}

// Freie Pins absuchen. Reihenfolge je Pin: analog (nur ADC1, ohne die Leitung zu treiben) → DHT → DS18B20;
// danach I²C an den übrigen Pins mit externem Pull-up.
static bool suchen() {
  int vorher = anzahl;
  for (uint8_t pin : PINS) {
    if (pinBelegt(pin) || anzahl >= SENSOR_MAX) continue;
    if (istAdc1(pin)) {
      int m, s;
      analogMessen(pin, &m, &s);
      if (m >= ANALOG_ERKENNEN_MIN && m <= ANALOG_ERKENNEN_MAX && s <= BODEN_MAX_STREUUNG) {
        hinzufuegen(neuerSensor(ST_ANALOG, pin));
        continue;
      }
    }
    if (xSemaphoreTake(kameraSperre, pdMS_TO_TICKS(5000)) != pdTRUE) continue;
    uint8_t typ = dhtErkennen(pin);
    uint8_t familie = typ == ST_KEIN ? dsErkennen(pin) : 0;
    xSemaphoreGive(kameraSperre);
    pinMode(pin, INPUT);
    if (typ != ST_KEIN) hinzufuegen(neuerSensor(typ, pin));
    else if (familie) hinzufuegen(neuerSensor(ST_DS18B20, pin), familie);
  }
  uint8_t frei[sizeof(PINS)];
  int nf = 0;
  for (uint8_t pin : PINS)
    if (!pinBelegt(pin) && hatPullup(pin)) frei[nf++] = pin;
  for (int a = 0; a < nf; a++)
    for (int b = 0; b < nf; b++) {
      if (a == b || pinBelegt(frei[a]) || pinBelegt(frei[b]) || anzahl >= SENSOR_MAX) continue;
      Sensor gef[4];
      int n = i2cErkennen(frei[a], frei[b], gef, min(4, SENSOR_MAX - anzahl));
      for (int i = 0; i < n; i++) hinzufuegen(gef[i]);
    }
  if (anzahl != vorher) listeSpeichern();
  return anzahl != vorher;
}

// ------------------------------------------------------------------ Messen
static void ergebnis(int i, bool ok, float t, float h, float p) {
  if (ok) {
    // Sprung gegen die letzte gültige Messung? Erst die nächste Messung muss ihn bestätigen.
    Sensor &s = liste[i];
    bool frisch = zeit[i] && millis() - zeit[i] < GUELTIG_MS;
    bool sprung = frisch && ((isfinite(t) && isfinite(s.temp) && fabsf(t - s.temp) > SPRUNG_TEMP) ||
                             (isfinite(h) && isfinite(s.rlf) && fabsf(h - s.rlf) > SPRUNG_RLF));
    if (sprung) {
      bool bestaetigt = isfinite(verdacht[i][0]) && fabsf(t - verdacht[i][0]) <= 1.0f &&
                        (!isfinite(h) || fabsf(h - verdacht[i][1]) <= 3.0f);
      if (!bestaetigt) {
        verdacht[i][0] = t;
        verdacht[i][1] = h;
        return;
      }
    }
    verdacht[i][0] = verdacht[i][1] = NAN;
    portENTER_CRITICAL(&werteSperre);
    s.temp = t;
    s.rlf = h;
    s.druck = p;
    portEXIT_CRITICAL(&werteSperre);
    zeit[i] = millis();
    char id[32];
    sensorId(liste[i], id, sizeof(id));
    if (fehler[i] >= FEHLER_MELDEN) Serial.printf("Sensor %s liefert wieder Werte\n", id);
    fehler[i] = 0;
  } else if (++fehler[i] == FEHLER_MELDEN) {
    char id[32];
    sensorId(liste[i], id, sizeof(id));
    Serial.printf("Sensor %s antwortet nicht mehr\n", id);
    diagFehler("sensor", id);
  }
}

static void messen(int i) {
  Sensor &s = liste[i];
  float t = NAN, h = NAN, p = NAN;
  bool ok = false;
  switch (s.typ) {
    case ST_DHT22:
    case ST_DHT11: {
      // Das Lesen sperrt für ~5 ms die Interrupts: nicht mitten in eine Kamera-Aufnahme hinein
      if (xSemaphoreTake(kameraSperre, pdMS_TO_TICKS(5000)) != pdTRUE) return;
      uint8_t d[5];
      int r = dhtRoh(s.pin, s.typ == ST_DHT11, d);
      xSemaphoreGive(kameraSperre);
      ok = r == 0 && (s.typ == ST_DHT22 ? alsDht22(d, &t, &h) : alsDht11(d, &t, &h));
      break;
    }
    case ST_DS18B20:
      if (xSemaphoreTake(kameraSperre, pdMS_TO_TICKS(5000)) != pdTRUE) return;
      ok = dsMessen(s.pin, dsFamilie[i], &t);
      xSemaphoreGive(kameraSperre);
      pinMode(s.pin, INPUT);
      break;
    case ST_SHT3X:
    case ST_SHT4X:
    case ST_AHT:
    case ST_BME280:
    case ST_BMP280:
      if (!i2cStart(s.pin, s.pin2)) break;
      if (s.typ == ST_SHT3X || s.typ == ST_SHT4X) ok = shtLesen(s.adr, s.typ == ST_SHT4X, &t, &h);
      else if (s.typ == ST_AHT) ok = ahtLesen(s.adr, &t, &h);
      else ok = bmeLesen(s.adr, s.typ == ST_BME280, bmeKal[i], &t, &h, &p);
      i2cEnde(s.pin, s.pin2);
      break;
    default:
      return;
  }
  ergebnis(i, ok, t, h, p);
}

static void analogAlle() {
  for (int i = 0; i < anzahl; i++) {
    if (liste[i].typ != ST_ANALOG) continue;
    int m, s;
    analogMessen(liste[i].pin, &m, &s);
    portENTER_CRITICAL(&werteSperre);
    liste[i].mv = m;
    liste[i].streuung = s;
    liste[i].da = s <= BODEN_MAX_STREUUNG && m >= BODEN_MIN_MV;
    portEXIT_CRITICAL(&werteSperre);
    zeit[i] = millis();
  }
}

static void sensorAufgabe(void *) {
  vTaskDelay(pdMS_TO_TICKS(2500));              // DHT22 braucht nach dem Einschalten ~2 s
  uint32_t letzteMessung = 0, letzteSuche = 0;
  bool erste = true;
  for (;;) {
    if (erste || sucheAngefordert || millis() - letzteSuche >= SUCHE_ALLE_MS) {
      sucheLaeuft = true;
      if (sucheNeu) {
        portENTER_CRITICAL(&werteSperre);
        anzahl = 0;
        portEXIT_CRITICAL(&werteSperre);
        listeSpeichern();
        Serial.println("Sensoren: alle vergessen, suche neu");
        sucheNeu = false;
      }
      sucheAngefordert = false;
      if (erste) {
        // Gemerkte Sensoren zuerst messen; wer nicht antwortet, bleibt trotzdem (Wackelkontakt ≠ abgebaut)
        for (int i = 0; i < anzahl; i++) {
          if (liste[i].typ == ST_DHT22 || liste[i].typ == ST_DHT11) vTaskDelay(pdMS_TO_TICKS(100));
          if (liste[i].typ != ST_ANALOG) messen(i);
        }
        analogAlle();
      }
      bool neu = suchen();
      letzteSuche = millis();
      sucheLaeuft = false;
      if (neu || erste) {
        analogAlle();
        for (int i = 0; i < anzahl; i++)
          if (liste[i].typ != ST_ANALOG && !zeit[i]) messen(i);
        Serial.printf("Sensoren: %d erkannt\n", anzahl);
        for (int i = 0; i < anzahl; i++) {
          char id[32];
          sensorId(liste[i], id, sizeof(id));
          const Sensor &s = liste[i];
          if (s.typ == ST_ANALOG) Serial.printf("  %s: %d mV (Streuung %d mV) – %s\n", id, s.mv, s.streuung,
                                                s.da ? "Sensor steckt" : "kein Signal");
          else Serial.printf("  %s: %.1f °C, %.1f %%%s\n", id, s.temp, s.rlf, zeit[i] ? "" : " (keine Antwort)");
        }
      }
      erste = false;
      letzteMessung = millis();
    }
    if (millis() - letzteMessung >= MESS_ALLE_MS) {
      for (int i = 0; i < anzahl; i++)
        if (liste[i].typ != ST_ANALOG) messen(i);
      letzteMessung = millis();
    }
    analogAlle();
    ulTaskNotifyTake(pdTRUE, pdMS_TO_TICKS(10000));   // /sensoren/suchen weckt sofort
  }
}

void sensorStart() {
  listeLaden();
  for (int i = 0; i < SENSOR_MAX; i++) verdacht[i][0] = verdacht[i][1] = NAN;
  xTaskCreatePinnedToCore(sensorAufgabe, "sensoren", 6144, nullptr, 1, &aufgabe, 0);
}

int sensorListe(Sensor *aus, int max) {
  portENTER_CRITICAL(&werteSperre);
  int n = min(anzahl, max);
  for (int i = 0; i < n; i++) {
    aus[i] = liste[i];
    aus[i].ok = zeit[i] && millis() - zeit[i] < GUELTIG_MS && (liste[i].typ != ST_ANALOG || liste[i].mv >= 0);
  }
  portEXIT_CRITICAL(&werteSperre);
  return n;
}

SensorWerte sensorWerte() {
  Sensor l[SENSOR_MAX];
  int n = sensorListe(l, SENSOR_MAX);
  SensorWerte w = {false, NAN, NAN, false, -1, 0};
  for (int i = 0; i < n; i++) {
    if (!w.dhtOk && l[i].ok && isfinite(l[i].temp) && isfinite(l[i].rlf)) {
      w.dhtOk = true;
      w.temp = l[i].temp;
      w.rlf = l[i].rlf;
    }
    if (w.bodenMv < 0 && l[i].typ == ST_ANALOG && l[i].mv >= 0) {
      w.bodenMv = l[i].mv;
      w.bodenStreuung = l[i].streuung;
      w.bodenDa = l[i].da;
    }
  }
  return w;
}

int sensorStatusJson(char *p, size_t n) {
  SensorWerte w = sensorWerte();
  size_t k = 0;
  auto dazu = [&](const char *fmt, auto... a) {
    if (k < n) k += snprintf(p + k, n - k, fmt, a...);
  };
  if (w.dhtOk) dazu(",\"temperatur\":%.1f,\"luftfeuchte\":%.1f", w.temp, w.rlf);
  if (w.bodenMv >= 0)
    dazu(",\"boden_mv\":%d,\"boden_streuung\":%d,\"boden_da\":%s", w.bodenMv, w.bodenStreuung, w.bodenDa ? "true" : "false");
  Sensor l[SENSOR_MAX];
  int m = sensorListe(l, SENSOR_MAX);
  dazu(",\"sensor_suche\":%s,\"sensoren\":[", sucheLaeuft || sucheAngefordert ? "true" : "false");
  for (int i = 0; i < m; i++) {
    char id[32];
    sensorId(l[i], id, sizeof(id));
    dazu("%s{\"id\":\"%s\",\"typ\":\"%s\",\"pin\":%u", i ? "," : "", id, sensorTypName(l[i].typ), l[i].pin);
    if (istI2c(l[i].typ)) dazu(",\"pin2\":%u,\"adr\":%u", l[i].pin2, l[i].adr);
    dazu(",\"ok\":%s", l[i].ok ? "true" : "false");
    if (l[i].typ == ST_ANALOG) {
      if (l[i].mv >= 0) dazu(",\"mv\":%d,\"streuung\":%d,\"da\":%s", l[i].mv, l[i].streuung, l[i].da ? "true" : "false");
    } else if (l[i].ok) {
      if (isfinite(l[i].temp)) dazu(",\"temp\":%.1f", l[i].temp);
      if (isfinite(l[i].rlf)) dazu(",\"rlf\":%.1f", l[i].rlf);
      if (isfinite(l[i].druck)) dazu(",\"druck\":%.1f", l[i].druck);
    }
    dazu("}");
  }
  dazu("]");
  if (k >= n) {   // zu lang: lieber ohne Liste als kaputtes JSON
    k = 0;
    if (w.dhtOk) dazu(",\"temperatur\":%.1f,\"luftfeuchte\":%.1f", w.temp, w.rlf);
    if (w.bodenMv >= 0)
      dazu(",\"boden_mv\":%d,\"boden_streuung\":%d,\"boden_da\":%s", w.bodenMv, w.bodenStreuung, w.bodenDa ? "true" : "false");
  }
  return k < n ? (int)k : 0;
}

int sensorCsv(char *p, size_t n) {
  Sensor l[SENSOR_MAX];
  int m = sensorListe(l, SENSOR_MAX);
  size_t k = 0;
  p[0] = 0;
  for (int i = 0; i < m && k < n; i++) {
    if (!l[i].ok) continue;
    char id[32];
    sensorId(l[i], id, sizeof(id));
    k += snprintf(p + k, n - k, "%s%s=", k ? ";" : "", id);
    if (k >= n) break;
    if (l[i].typ == ST_ANALOG) k += snprintf(p + k, n - k, "m%dd%d", l[i].mv, l[i].da ? 1 : 0);
    else {
      if (isfinite(l[i].temp) && k < n) k += snprintf(p + k, n - k, "t%.1f", l[i].temp);
      if (isfinite(l[i].rlf) && k < n) k += snprintf(p + k, n - k, "h%.1f", l[i].rlf);
      if (isfinite(l[i].druck) && k < n) k += snprintf(p + k, n - k, "p%.1f", l[i].druck);
    }
  }
  if (k >= n) {
    p[0] = 0;
    return 0;
  }
  return (int)k;
}

// /sensoren/suchen[?neu=1]: Suche anstoßen (läuft im Hintergrund, Ergebnis in /status „sensoren“, „sensor_suche“)
static esp_err_t suchen_handler(httpd_req_t *req) {
  if (!erlaubt(req, "system")) return ESP_OK;
  char q[24] = "";
  httpd_req_get_url_query_str(req, q, sizeof(q));
  if (strstr(q, "neu=1")) sucheNeu = true;
  sucheAngefordert = true;
  if (aufgabe) xTaskNotifyGive(aufgabe);
  httpd_resp_set_type(req, "application/json");
  return httpd_resp_sendstr(req, "{\"ok\":true}");
}

void sensorHandlerRegistrieren(httpd_handle_t server) {
  httpd_uri_t u = {.uri = "/sensoren/suchen", .method = HTTP_GET, .handler = suchen_handler, .user_ctx = NULL};
  if (httpd_register_uri_handler(server, &u) != ESP_OK) diagFehler("server_start", u.uri);
}
