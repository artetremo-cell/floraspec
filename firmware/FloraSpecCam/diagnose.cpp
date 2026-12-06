// Diagnose der Kamera – siehe diagnose.h
#include "diagnose.h"
#include "esp_timer.h"
#include "esp_system.h"
#include "esp_camera.h"
#include <Preferences.h>
#include <WiFi.h>
#include <sys/socket.h>
#include <arpa/inet.h>

bool floraspecErlaubt(httpd_req_t *req);   // app_httpd.cpp
#include "verbund_intern.h"
extern const char *floraspecFirmware;      // app_httpd.cpp

#define FEHLER_MAX 20
#define SPEICHERN_ABSTAND_S 60          // höchstens so oft die Fehlerliste in den Flash schreiben …
#define NUR_ZAEHLEN_ABSTAND_S 600       // … und nur so oft, wenn ein Fehler sich bloß wiederholt hat
#define TEMP_ABSTAND_S 30

// Pins, die auf der ESP32-S3-CAM (Pinbelegung ESP32-S3-EYE) frei und unkritisch sind: nicht Kamera (4–18 außer 14),
// nicht SD-Karte (38–40), nicht Flash/PSRAM (26–37), nicht USB (19/20), keine Strapping-Pins (0, 3, 45, 46), keine LED.
static const int SICHERE_PINS[] = {1, 14, 21, 41, 42, 47};

struct Fehler {
  uint32_t zeit;        // Unix-Zeit (0 = Uhr war noch nicht gestellt)
  uint32_t up;          // Laufzeit in s
  uint16_t boot;        // Start-Nummer
  uint16_t anzahl;      // so oft hintereinander
  char code[20];
  char detail[40];
};

static Preferences dprefs;
static Fehler fehler[FEHLER_MAX];
static int fehlerAnzahl = 0;
static bool fehlerNeu = false, fehlerGezaehlt = false;
static uint32_t gespeichertUm = 0;
static uint16_t bootNr = 0;
static int resetGrund = 0;
static SemaphoreHandle_t sperre = nullptr;

// Temperatur und WLAN-Abbrüche überstehen Neustarts per Software (Absturz, Wachhund, Selbstheilung) im RTC-Speicher,
// nach Strom aus/an beginnen sie neu.
#define RTC_MAGIC 0x504C4E54
RTC_NOINIT_ATTR static struct {
  uint32_t magic;
  int16_t wert[24];         // höchste Temperatur je Stunde, Zehntel °C
  uint32_t stempel[24];     // Unix-Stunde, 0 = Uhr unbekannt (gilt nur für diesen Start)
  uint32_t wlanAbbrueche;
} rtc;
static float tempJetzt = NAN, tempMaxStart = NAN;
static volatile uint32_t wlanAbbrueche = 0, wlanVerbundenSeit = 0;
static volatile int wlanLetzterGrund = 0;
static volatile bool wlanVerbunden = false;

// INA219 (optional): Spannung und Strom an einem Shunt (die üblichen Module: 0,1 Ω)
static struct {
  int sda = -1, scl = -1, adr = 0;
  uint32_t shuntMilliOhm = 100;
} ina;

static uint32_t uptimeS() { return (uint32_t)(esp_timer_get_time() / 1000000ULL); }
static uint32_t unixJetzt() {
  time_t t = time(nullptr);
  return t > 1700000000 ? (uint32_t)t : 0;
}

// ------------------------------------------------------------------ Fehlerliste

static void fehlerSpeichern() {
  dprefs.putBytes("f", fehler, sizeof(Fehler) * fehlerAnzahl);
  dprefs.putUChar("fn", fehlerAnzahl);
  fehlerNeu = fehlerGezaehlt = false;
  gespeichertUm = uptimeS() ? uptimeS() : 1;
}

void diagFehler(const char *code, const char *detail) {
  if (!sperre) return;
  xSemaphoreTake(sperre, portMAX_DELAY);
  Fehler *letzter = fehlerAnzahl ? &fehler[fehlerAnzahl - 1] : nullptr;
  if (letzter && !strncmp(letzter->code, code, sizeof(letzter->code) - 1) && letzter->boot == bootNr) {
    if (letzter->anzahl < 65535) letzter->anzahl++;      // derselbe Fehler noch einmal: nur zählen
    letzter->zeit = unixJetzt();
    letzter->up = uptimeS();
    strlcpy(letzter->detail, detail ? detail : "", sizeof(letzter->detail));
    fehlerGezaehlt = true;
  } else {
    if (fehlerAnzahl == FEHLER_MAX) {
      memmove(fehler, fehler + 1, sizeof(Fehler) * (FEHLER_MAX - 1));
      fehlerAnzahl--;
    }
    Fehler &f = fehler[fehlerAnzahl++];
    memset(&f, 0, sizeof(f));
    f.zeit = unixJetzt();
    f.up = uptimeS();
    f.boot = bootNr;
    f.anzahl = 1;
    strlcpy(f.code, code, sizeof(f.code));
    strlcpy(f.detail, detail ? detail : "", sizeof(f.detail));
    fehlerNeu = true;
  }
  xSemaphoreGive(sperre);
  Serial.printf("Fehler gemerkt: %s %s\n", code, detail ? detail : "");
}

void diagSichern() {
  if (!sperre) return;
  xSemaphoreTake(sperre, portMAX_DELAY);
  if (fehlerNeu || fehlerGezaehlt) fehlerSpeichern();
  xSemaphoreGive(sperre);
}

// ------------------------------------------------------------------ Temperatur und WLAN

static void tempMessen() {
  float t = temperatureRead();
  if (isnan(t) || t < -40 || t > 150) return;
  tempJetzt = t;
  if (isnan(tempMaxStart) || t > tempMaxStart) tempMaxStart = t;
  uint32_t unix = unixJetzt();
  uint32_t stunde = unix ? unix / 3600 : 0;
  int platz = unix ? stunde % 24 : (uptimeS() / 3600) % 24;
  int16_t z = (int16_t)lroundf(t * 10);
  if (rtc.stempel[platz] != stunde || (!unix && rtc.wert[platz] == INT16_MIN)) {
    rtc.stempel[platz] = stunde;
    rtc.wert[platz] = z;
  } else if (z > rtc.wert[platz]) {
    rtc.wert[platz] = z;
  }
}

static float tempMax24() {
  uint32_t unix = unixJetzt();
  uint32_t stunde = unix / 3600;
  int16_t m = INT16_MIN;
  for (int i = 0; i < 24; i++) {
    if (rtc.wert[i] == INT16_MIN) continue;
    bool gilt = rtc.stempel[i] == 0 || (unix && stunde - rtc.stempel[i] < 24);
    if (gilt && rtc.wert[i] > m) m = rtc.wert[i];
  }
  return m == INT16_MIN ? NAN : m / 10.0f;
}

static void wlanEreignis(arduino_event_id_t ereignis, arduino_event_info_t info) {
  if (ereignis == ARDUINO_EVENT_WIFI_STA_GOT_IP) {
    wlanVerbunden = true;
    wlanVerbundenSeit = uptimeS();
  } else if (ereignis == ARDUINO_EVENT_WIFI_STA_DISCONNECTED) {
    wlanLetzterGrund = info.wifi_sta_disconnected.reason;
    if (wlanVerbunden) {                 // nur echte Abbrüche zählen, nicht jeden vergeblichen Verbindungsversuch
      wlanVerbunden = false;
      wlanAbbrueche++;
      rtc.wlanAbbrueche++;
    }
  }
}

// ------------------------------------------------------------------ INA219 (I²C per Software: kein Treiber-Streit
// mit der Kamera, die ihren eigenen I²C-Bus belegt)

static void sdaHoch() { pinMode(ina.sda, INPUT_PULLUP); }
static void sdaTief() { pinMode(ina.sda, OUTPUT); digitalWrite(ina.sda, LOW); }
static void sclHoch() {
  pinMode(ina.scl, INPUT_PULLUP);
  for (int i = 0; i < 100 && !digitalRead(ina.scl); i++) delayMicroseconds(5);   // Clock-Stretching
}
static void sclTief() { pinMode(ina.scl, OUTPUT); digitalWrite(ina.scl, LOW); }
static void warte() { delayMicroseconds(5); }

static void i2cStart() { sdaHoch(); sclHoch(); warte(); sdaTief(); warte(); sclTief(); }
static void i2cStopp() { sdaTief(); warte(); sclHoch(); warte(); sdaHoch(); warte(); }

static bool i2cSchreiben(uint8_t b) {
  for (int i = 7; i >= 0; i--) {
    if (b & (1 << i)) sdaHoch(); else sdaTief();
    warte(); sclHoch(); warte(); sclTief();
  }
  sdaHoch(); warte(); sclHoch(); warte();
  bool ack = !digitalRead(ina.sda);
  sclTief();
  return ack;
}

static uint8_t i2cLesen(bool ack) {
  uint8_t b = 0;
  sdaHoch();
  for (int i = 7; i >= 0; i--) {
    warte(); sclHoch(); warte();
    if (digitalRead(ina.sda)) b |= 1 << i;
    sclTief();
  }
  if (ack) sdaTief(); else sdaHoch();
  warte(); sclHoch(); warte(); sclTief(); sdaHoch();
  return b;
}

static bool inaRegister(int adr, uint8_t reg, uint16_t *wert) {
  i2cStart();
  bool ok = i2cSchreiben(adr << 1) && i2cSchreiben(reg);
  i2cStopp();
  if (!ok) return false;
  i2cStart();
  if (!i2cSchreiben((adr << 1) | 1)) { i2cStopp(); return false; }
  uint8_t hi = i2cLesen(true), lo = i2cLesen(false);
  i2cStopp();
  *wert = (hi << 8) | lo;
  return true;
}

static bool pinSicher(int p) {
  for (int s : SICHERE_PINS) if (s == p) return true;
  return false;
}

static int inaSuchen() {               // Adresse 0x40–0x4F (je nach Lötbrücken A0/A1)
  for (int a = 0x40; a <= 0x4F; a++) {
    uint16_t w;
    if (inaRegister(a, 0x00, &w)) return a;
  }
  return 0;
}

// ------------------------------------------------------------------ Start und Schleife

void diagStart(int grund) {
  sperre = xSemaphoreCreateMutex();
  resetGrund = grund;
  dprefs.begin("diag", false);
  bootNr = dprefs.getUShort("boot", 0) + 1;
  dprefs.putUShort("boot", bootNr);
  fehlerAnzahl = dprefs.getUChar("fn", 0);
  if (fehlerAnzahl > FEHLER_MAX || dprefs.getBytes("f", fehler, sizeof(Fehler) * fehlerAnzahl) != sizeof(Fehler) * fehlerAnzahl)
    fehlerAnzahl = 0;
  for (int i = 0; i < fehlerAnzahl; i++) {          // Texte sicher abschließen (Flash könnte Unsinn enthalten)
    fehler[i].code[sizeof(fehler[i].code) - 1] = 0;
    fehler[i].detail[sizeof(fehler[i].detail) - 1] = 0;
  }
  ina.sda = dprefs.getChar("ina_sda", -1);
  ina.scl = dprefs.getChar("ina_scl", -1);
  ina.adr = dprefs.getUChar("ina_adr", 0);
  ina.shuntMilliOhm = dprefs.getUShort("ina_mohm", 100);
  if (!pinSicher(ina.sda) || !pinSicher(ina.scl) || ina.sda == ina.scl) ina.sda = ina.scl = -1;

  if (rtc.magic != RTC_MAGIC || grund == ESP_RST_POWERON) {
    memset(&rtc, 0, sizeof(rtc));
    rtc.magic = RTC_MAGIC;
    for (int i = 0; i < 24; i++) rtc.wert[i] = INT16_MIN;
  }
  for (int i = 0; i < 24; i++)                       // Werte ohne Uhrzeit gelten nur für ihren Start
    if (rtc.stempel[i] == 0) rtc.wert[i] = INT16_MIN;

  // Ungewollte Neustarts als Fehler merken (Absturz, Wachhund, Spannungseinbruch …)
  switch (grund) {
    case ESP_RST_PANIC: case ESP_RST_INT_WDT: case ESP_RST_TASK_WDT: case ESP_RST_WDT:
    case ESP_RST_BROWNOUT: case ESP_RST_CPU_LOCKUP: {
      char d[8];
      snprintf(d, sizeof(d), "%d", grund);
      diagFehler("neustart", d);
      break;
    }
    default: break;
  }
  WiFi.onEvent(wlanEreignis);
  tempMessen();
}

void diagLoop() {
  static uint32_t tempUm = 0;
  uint32_t u = uptimeS();
  if (u - tempUm >= TEMP_ABSTAND_S) {
    tempUm = u;
    tempMessen();
  }
  xSemaphoreTake(sperre, portMAX_DELAY);
  uint32_t seit = u - gespeichertUm;
  if ((fehlerNeu && (!gespeichertUm || seit >= SPEICHERN_ABSTAND_S)) || (fehlerGezaehlt && seit >= NUR_ZAEHLEN_ABSTAND_S))
    fehlerSpeichern();
  xSemaphoreGive(sperre);
}

// ------------------------------------------------------------------ Schnittstelle für FloraSpec

static void zahlOderNull(char *aus, size_t n, float w) {
  if (isnan(w)) snprintf(aus, n, "null");
  else snprintf(aus, n, "%.1f", w);
}

static void jsonText(String &s, const char *t) {   // Text als JSON-String (Steuerzeichen und " \ maskiert)
  s += '"';
  for (const char *c = t; *c; c++) {
    if (*c == '"' || *c == '\\') { s += '\\'; s += *c; }
    else if ((unsigned char)*c < 0x20) s += ' ';
    else s += *c;
  }
  s += '"';
}

// GET /diagnose
static esp_err_t diagnose_handler(httpd_req_t *req) {
  if (!erlaubt(req, "system")) return ESP_OK;
  char t1[12], t2[12], t3[12], teil[700];
  zahlOderNull(t1, sizeof(t1), tempJetzt);
  zahlOderNull(t2, sizeof(t2), tempMax24());
  zahlOderNull(t3, sizeof(t3), tempMaxStart);
  String s;
  s.reserve(4096);
  snprintf(teil, sizeof(teil),
           "{\"firmware\":\"%s\",\"chip\":\"%s\",\"chip_rev\":%d,\"kerne\":%d,\"mhz\":%lu,\"sdk\":\"%s\","
           "\"flash_mb\":%lu,\"uptime_s\":%lu,\"boot\":%u,\"reset_grund\":%d,"
           "\"temp\":%s,\"temp_max_24h\":%s,\"temp_max_start\":%s,"
           "\"wlan\":%d,\"rssi\":%d,\"kanal\":%d,\"wlan_abbrueche\":%lu,\"wlan_abbrueche_gesamt\":%lu,"
           "\"wlan_letzter_grund\":%d,\"wlan_verbunden_s\":%lu,"
           "\"heap_frei\":%lu,\"heap_min\":%lu,\"heap_block\":%lu,\"psram_frei\":%lu,\"psram_gesamt\":%lu,",
           floraspecFirmware, ESP.getChipModel(), (int)ESP.getChipRevision(), (int)ESP.getChipCores(),
           (unsigned long)ESP.getCpuFreqMHz(), ESP.getSdkVersion(), (unsigned long)(ESP.getFlashChipSize() / (1024 * 1024)),
           (unsigned long)uptimeS(), (unsigned)bootNr, resetGrund, t1, t2, t3,
           WiFi.status() == WL_CONNECTED ? 1 : 0, (int)WiFi.RSSI(), (int)WiFi.channel(),
           (unsigned long)wlanAbbrueche, (unsigned long)rtc.wlanAbbrueche, wlanLetzterGrund,
           (unsigned long)(wlanVerbunden ? uptimeS() - wlanVerbundenSeit : 0),
           (unsigned long)ESP.getFreeHeap(), (unsigned long)ESP.getMinFreeHeap(), (unsigned long)ESP.getMaxAllocHeap(),
           (unsigned long)ESP.getFreePsram(), (unsigned long)ESP.getPsramSize());
  s += teil;
  sensor_t *sen = esp_camera_sensor_get();
  camera_sensor_info_t *info = sen ? esp_camera_sensor_get_info(&sen->id) : nullptr;
  snprintf(teil, sizeof(teil), "\"sensor\":\"%s\",", info ? info->name : "?");
  s += teil;
  pufferDiagnoseJson(teil, sizeof(teil));
  s += teil;
  // INA219
  if (ina.sda >= 0) {
    uint16_t shunt = 0, bus = 0;
    bool ok = false;
    xSemaphoreTake(sperre, portMAX_DELAY);
    if (!ina.adr) ina.adr = inaSuchen();
    if (ina.adr) ok = inaRegister(ina.adr, 0x01, &shunt) && inaRegister(ina.adr, 0x02, &bus);
    xSemaphoreGive(sperre);
    if (ok) {
      float strom = (int16_t)shunt * 10.0f / ina.shuntMilliOhm;    // 10 µV je Schritt → mA
      float spannung = (bus >> 3) * 4.0f;                          // 4 mV je Schritt
      snprintf(teil, sizeof(teil),
               ",\"ina\":{\"sda\":%d,\"scl\":%d,\"adr\":%d,\"ok\":1,\"spannung_mv\":%.0f,\"strom_ma\":%.1f,\"leistung_mw\":%.0f,"
               "\"shunt_mohm\":%lu,\"ueberlauf\":%d}",
               ina.sda, ina.scl, ina.adr, spannung, strom, spannung * strom / 1000.0f,
               (unsigned long)ina.shuntMilliOhm, bus & 1);
    } else {
      snprintf(teil, sizeof(teil), ",\"ina\":{\"sda\":%d,\"scl\":%d,\"adr\":%d,\"ok\":0}", ina.sda, ina.scl, ina.adr);
    }
    s += teil;
  }
  // Fehlerliste, neueste zuerst
  s += ",\"fehler\":[";
  xSemaphoreTake(sperre, portMAX_DELAY);
  for (int i = fehlerAnzahl - 1; i >= 0; i--) {
    const Fehler &f = fehler[i];
    snprintf(teil, sizeof(teil), "%s{\"zeit\":%lu,\"up\":%lu,\"boot\":%u,\"anzahl\":%u,\"code\":",
             i == fehlerAnzahl - 1 ? "" : ",", (unsigned long)f.zeit, (unsigned long)f.up, (unsigned)f.boot, (unsigned)f.anzahl);
    s += teil;
    jsonText(s, f.code);
    s += ",\"detail\":";
    jsonText(s, f.detail);
    s += '}';
  }
  xSemaphoreGive(sperre);
  s += "]}";
  httpd_resp_set_type(req, "application/json");
  return httpd_resp_send(req, s.c_str(), s.length());
}

// GET /diagnose/ina?sda=<pin>&scl=<pin>[&mohm=<Shunt in mΩ>] – sda=-1 schaltet aus. Nur sichere Pins.
static esp_err_t ina_handler(httpd_req_t *req) {
  if (!erlaubt(req, "system")) return ESP_OK;
  char q[64], v[12];
  int sda = -1, scl = -1, mohm = ina.shuntMilliOhm;
  if (httpd_req_get_url_query_str(req, q, sizeof(q)) == ESP_OK) {
    if (httpd_query_key_value(q, "sda", v, sizeof(v)) == ESP_OK) sda = atoi(v);
    if (httpd_query_key_value(q, "scl", v, sizeof(v)) == ESP_OK) scl = atoi(v);
    if (httpd_query_key_value(q, "mohm", v, sizeof(v)) == ESP_OK) mohm = atoi(v);
  }
  if (sda != -1 && (!pinSicher(sda) || !pinSicher(scl) || sda == scl)) {
    httpd_resp_set_status(req, "400 Bad Request");
    return httpd_resp_send(req, "Pin nicht erlaubt", HTTPD_RESP_USE_STRLEN);
  }
  if (mohm < 1 || mohm > 10000) mohm = 100;
  xSemaphoreTake(sperre, portMAX_DELAY);
  if (ina.sda >= 0) { pinMode(ina.sda, INPUT); pinMode(ina.scl, INPUT); }   // alte Pins freigeben
  ina.sda = sda;
  ina.scl = sda == -1 ? -1 : scl;
  ina.shuntMilliOhm = mohm;
  ina.adr = ina.sda >= 0 ? inaSuchen() : 0;
  dprefs.putChar("ina_sda", ina.sda);
  dprefs.putChar("ina_scl", ina.scl);
  dprefs.putUChar("ina_adr", ina.adr);
  dprefs.putUShort("ina_mohm", ina.shuntMilliOhm);
  char json[80];
  snprintf(json, sizeof(json), "{\"sda\":%d,\"scl\":%d,\"adr\":%d}", ina.sda, ina.scl, ina.adr);
  xSemaphoreGive(sperre);
  httpd_resp_set_type(req, "application/json");
  return httpd_resp_send(req, json, HTTPD_RESP_USE_STRLEN);
}

// GET /diagnose/leeren – Fehlerliste löschen (nach dem Lesen, auf Wunsch in FloraSpec)
static esp_err_t leeren_handler(httpd_req_t *req) {
  if (!erlaubt(req, "system")) return ESP_OK;
  xSemaphoreTake(sperre, portMAX_DELAY);
  fehlerAnzahl = 0;
  fehlerSpeichern();
  xSemaphoreGive(sperre);
  httpd_resp_set_type(req, "application/json");
  return httpd_resp_send(req, "{\"ok\":1}", HTTPD_RESP_USE_STRLEN);
}

void diagHandlerRegistrieren(httpd_handle_t server) {
  static const httpd_uri_t uris[] = {
    {.uri = "/diagnose", .method = HTTP_GET, .handler = diagnose_handler, .user_ctx = NULL},
    {.uri = "/diagnose/ina", .method = HTTP_GET, .handler = ina_handler, .user_ctx = NULL},
    {.uri = "/diagnose/leeren", .method = HTTP_GET, .handler = leeren_handler, .user_ctx = NULL},
  };
  for (auto &u : uris) httpd_register_uri_handler(server, &u);
}
