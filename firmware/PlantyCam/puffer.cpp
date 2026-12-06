// Fotospeicher der Kamera – siehe puffer.h
#include "puffer.h"
#include "puffer_exif.h"
#include "esp_camera.h"
#include "esp_timer.h"
#include "esp_random.h"
#include <Preferences.h>
#include <FS.h>
#include <SD_MMC.h>
#include <LittleFS.h>
#include <sys/time.h>
#include <vector>
#include <algorithm>
#include <WiFi.h>
#include <NetworkClientSecure.h>
#include <ESPmDNS.h>
#include "konfig.h"

// diymore/Freenove ESP32-S3 CAM: microSD-Steckplatz im 1-Bit-Modus
#define SD_CLK 39
#define SD_CMD 38
#define SD_D0 40

#define ORDNER "/planty"
#define RESERVE_SD (2UL * 1024 * 1024)         // so viel bleibt frei
#define RESERVE_INTERN (1200UL * 1024)          // LittleFS wird fast voll sehr langsam
#define ZEIT_SICHERN_S 300                      // so oft die Uhrzeit für nach einem Neustart merken
#define LISTE_MAX 50
#define NOTFALL_INTERVALL_MIN 60                // ohne SD-Karte: höchstens 1 Foto pro Stunde (Notfallmodus)
#define INTERN_RING_PROZENT 80                  // ohne SD-Karte: ab dieser Belegung ersetzt jedes neue Foto das älteste

bool plantyErlaubt(httpd_req_t *req);           // app_httpd.cpp

SemaphoreHandle_t kameraSperre = nullptr;
static SemaphoreHandle_t dateiSperre = nullptr;
static Preferences prefs;
static fs::FS *speicher = nullptr;
static const char *speicherArt = "keiner";
static char speicherId[17] = "";

// Plan von Planty (bleibt über Neustarts erhalten)
static struct {
  bool an = false;
  bool behalten = false;
  bool immer = false;           // „Kamera fotografiert immer selbst“: auch wenn Planty da ist (Planty holt nur ab)
  uint32_t intervall = 30;      // Minuten
  uint32_t warten = 45;         // Minuten ohne Planty, bis die Kamera selbst fotografiert
  int framesize = FRAMESIZE_UXGA;
  int dunkelVon = -1, dunkelBis = -1;   // Minuten ab Mitternacht (Ortszeit), -1 = immer fotografieren
  int32_t tz = 0;               // Ortszeit − UTC in Sekunden
} plan;

static uint32_t bootNr = 0;
static uint32_t seq = 0;                 // laufende Nummer des nächsten Fotos
static char zeitQ = 'u';                 // p = von Planty, e = nach Neustart geschätzt, u = unbekannt
static volatile int64_t kontaktUs = 0;   // letzte Anfrage von Planty (esp_timer)
static bool voll = false;
static uint32_t fotosSeitStart = 0;

// Kamera-Verbund (planty-8): eine Kamera mit SD-Karte sammelt („Server“), die anderen schicken ihr im Notfall
// ihre Fotos und holen sich dort die Uhrzeit. Siehe unten „Kamera-Verbund“.
static struct {
  int rolle = 0;                // 0 = keine, 1 = Server (nimmt Fotos an), 2 = schickt Fotos an den Server
  char host[64] = "";           // Server-Kamera, z. B. planty-cam1.local
  char fp[65] = "";             // SHA-256 ihres Zertifikats (hex) – nur mit diesem Zertifikat wird gesendet
  char schluessel[65] = "";     // gemeinsamer Verbund-Schlüssel (von Planty erzeugt)
} verbund;
static uint32_t vGesendet = 0, vFehler = 0, vEmpfangen = 0, vSeq = 1;
static char vLetzterFehler[40] = "";
static bool verbundSenden(const uint8_t *kopf, const uint8_t *bild, size_t laenge);
static void verbundZeitHolen();

static uint32_t uptimeS() { return (uint32_t)(esp_timer_get_time() / 1000000ULL); }
static uint32_t jetzt() { return zeitQ == 'u' ? 0 : (uint32_t)time(nullptr); }

const char *pufferSpeicherArt() { return speicherArt; }
bool pufferAktiv() { return plan.an && speicher; }
void pufferKontakt() { kontaktUs = esp_timer_get_time(); }

static void planLaden() {
  plan.an = prefs.getBool("an", false);
  plan.behalten = prefs.getBool("beh", false);
  plan.immer = prefs.getBool("immer", false);
  plan.intervall = prefs.getUInt("iv", 30);
  plan.warten = prefs.getUInt("warten", 45);
  plan.framesize = prefs.getInt("fs", FRAMESIZE_UXGA);
  plan.dunkelVon = prefs.getInt("dvon", -1);
  plan.dunkelBis = prefs.getInt("dbis", -1);
  plan.tz = prefs.getInt("tz", 0);
  verbund.rolle = prefs.getInt("vrol", 0);
  if (prefs.isKey("vhost")) prefs.getString("vhost", verbund.host, sizeof(verbund.host));
  if (prefs.isKey("vfp")) prefs.getString("vfp", verbund.fp, sizeof(verbund.fp));
  if (prefs.isKey("vkey")) prefs.getString("vkey", verbund.schluessel, sizeof(verbund.schluessel));
}

static void planSpeichern() {
  prefs.putBool("an", plan.an);
  prefs.putBool("beh", plan.behalten);
  prefs.putBool("immer", plan.immer);
  prefs.putUInt("iv", plan.intervall);
  prefs.putUInt("warten", plan.warten);
  prefs.putInt("fs", plan.framesize);
  prefs.putInt("dvon", plan.dunkelVon);
  prefs.putInt("dbis", plan.dunkelBis);
  prefs.putInt("tz", plan.tz);
  prefs.putInt("vrol", verbund.rolle);
  prefs.putString("vhost", verbund.host);
  prefs.putString("vfp", verbund.fp);
  prefs.putString("vkey", verbund.schluessel);
}

void pufferZeitSichern() {
  if (zeitQ == 'u') return;
  prefs.putUInt("lzeit", (uint32_t)time(nullptr));
  prefs.putChar("lq", zeitQ);
}

static void uhrStellen(uint32_t t) {
  struct timeval tv = {(time_t)t, 0};
  settimeofday(&tv, nullptr);
}

static void speicherOeffnen() {
  SD_MMC.setPins(SD_CLK, SD_CMD, SD_D0);
  if (SD_MMC.begin("/sdcard", true) && SD_MMC.cardType() != CARD_NONE) {
    speicher = &SD_MMC;
    speicherArt = "sd";
  } else if (LittleFS.begin(true, "/fotos", 10, "fotos")) {
    speicher = &LittleFS;
    speicherArt = "intern";
  } else {
    Serial.println("Fotospeicher: weder SD-Karte noch interner Speicher nutzbar");
    return;
  }
  if (!speicher->exists(ORDNER)) speicher->mkdir(ORDNER);
  // Kennung dieses Speichers: Planty merkt sich je Speicher, was es schon abgeholt hat
  File f = speicher->open(ORDNER "/id.txt", "r");
  if (f) {
    size_t n = f.readBytes(speicherId, 16);
    speicherId[n] = 0;
    f.close();
  }
  if (strlen(speicherId) != 16) {
    snprintf(speicherId, sizeof(speicherId), "%08lx%08lx", (unsigned long)esp_random(), (unsigned long)esp_random());
    f = speicher->open(ORDNER "/id.txt", "w");
    if (f) { f.print(speicherId); f.close(); }
  }
  Serial.printf("Fotospeicher: %s, %llu von %llu Bytes belegt\n", speicherArt,
                speicher == &SD_MMC ? SD_MMC.usedBytes() : (uint64_t)LittleFS.usedBytes(),
                speicher == &SD_MMC ? SD_MMC.totalBytes() : (uint64_t)LittleFS.totalBytes());
}

static uint64_t gesamtBytes() {
  if (speicher == &SD_MMC) return SD_MMC.totalBytes();
  if (speicher == &LittleFS) return LittleFS.totalBytes();
  return 0;
}

static uint64_t freiBytes() {
  if (speicher == &SD_MMC) return SD_MMC.totalBytes() - SD_MMC.usedBytes();
  if (speicher == &LittleFS) return LittleFS.totalBytes() - LittleFS.usedBytes();
  return 0;
}

static bool nameGueltig(const char *n) {        // nur „F12345678.jpg“ – kein Weg aus dem Ordner hinaus
  if (strlen(n) != 13 || n[0] != 'F' || strcmp(n + 9, ".jpg")) return false;
  for (int i = 1; i < 9; i++)
    if (n[i] < '0' || n[i] > '9') return false;
  return true;
}

static uint32_t nameNr(const char *n) { return strtoul(n + 1, nullptr, 10); }

static bool imDunkeln(uint32_t t) {
  if (!t || plan.dunkelVon < 0 || plan.dunkelBis < 0 || plan.dunkelVon == plan.dunkelBis) return false;
  int m = (int)((((int64_t)t + plan.tz) % 86400 + 86400) % 86400 / 60);
  if (plan.dunkelVon < plan.dunkelBis) return m >= plan.dunkelVon && m < plan.dunkelBis;
  return m >= plan.dunkelVon || m < plan.dunkelBis;     // über Mitternacht
}

// Nächster Aufnahmezeitpunkt: mit Uhrzeit auf demselben Raster ab Mitternacht wie Planty (z. B. :00 und :30),
// ohne Uhrzeit einfach alle intervall Minuten ab jetzt. Rückgabe: Sekunden seit Start (uptime).
static uint32_t naechsteAufnahme() {
  uint32_t minuten = plan.intervall ? plan.intervall : 30;
  if (speicher == &LittleFS && minuten < NOTFALL_INTERVALL_MIN) minuten = NOTFALL_INTERVALL_MIN;
  uint32_t iv = minuten * 60;
  uint32_t t = jetzt();
  if (!t) return uptimeS() + iv;
  int64_t lokal = (int64_t)t + plan.tz;
  int64_t ziel = (lokal / iv + 1) * iv;
  for (int i = 0; i < 200 && imDunkeln((uint32_t)(ziel - plan.tz)); i++) ziel += iv;
  return uptimeS() + (uint32_t)(ziel - lokal);
}

// Ohne SD-Karte (Ringspeicher): ab INTERN_RING_PROZENT Belegung die ältesten Fotos löschen, bis wieder Platz ist
static void altesteLoeschen() {
  if (speicher != &LittleFS) return;
  uint64_t gesamt = LittleFS.totalBytes();
  for (int runde = 0; runde < 20 && LittleFS.usedBytes() * 100 > gesamt * INTERN_RING_PROZENT; runde++) {
    uint32_t aeltestes = UINT32_MAX;
    xSemaphoreTake(dateiSperre, portMAX_DELAY);
    File d = speicher->open(ORDNER);
    for (File f = d.openNextFile(); f; f = d.openNextFile()) {
      const char *n = strrchr(f.name(), '/') ? strrchr(f.name(), '/') + 1 : f.name();
      if (nameGueltig(n) && nameNr(n) < aeltestes) aeltestes = nameNr(n);
      f.close();
    }
    d.close();
    bool weg = false;
    if (aeltestes != UINT32_MAX) {
      char pfad[40];
      snprintf(pfad, sizeof(pfad), ORDNER "/F%08lu.jpg", (unsigned long)aeltestes);
      weg = speicher->remove(pfad);
      if (weg) Serial.printf("Speicher zu %d %% voll – ältestes Foto gelöscht: %s\n", INTERN_RING_PROZENT, pfad);
    }
    xSemaphoreGive(dateiSperre);
    if (!weg) break;
  }
}

// Foto machen und ablegen: als Verbund-Kamera erst an die Server-Kamera schicken, sonst (oder wenn das nicht
// klappt) in den eigenen Speicher – das ist der Notfallmodus des Verbunds.
static void fotoSpeichern() {
  if (!speicher) return;
  bool senden = verbund.rolle == 2 && verbund.host[0] && WiFi.status() == WL_CONNECTED;
  if (!senden) {
    altesteLoeschen();
    uint64_t reserve = speicher == &SD_MMC ? RESERVE_SD : RESERVE_INTERN;
    if (freiBytes() < reserve + 600 * 1024) {
      if (!voll) Serial.println("Fotospeicher voll – keine weiteren Fotos, bis Planty sie abholt");
      voll = true;
      return;
    }
    voll = false;
  }
  if (xSemaphoreTake(kameraSperre, pdMS_TO_TICKS(20000)) != pdTRUE) return;
  sensor_t *s = esp_camera_sensor_get();
  int alt = s->status.framesize;
  if (alt != plan.framesize) {
    s->set_framesize(s, (framesize_t)plan.framesize);
    delay(1500);
  }
  for (int i = 0; i < 2; i++) {                 // erste Bilder verwerfen (Belichtung regelt nach)
    camera_fb_t *weg = esp_camera_fb_get();
    if (weg) esp_camera_fb_return(weg);
  }
  uint32_t t = jetzt();
  uint32_t u = uptimeS();
  camera_fb_t *fb = esp_camera_fb_get();
  uint8_t kopf[PUFFER_EXIF_LAENGE];
  uint8_t *bild = nullptr;
  size_t laenge = 0;
  if (fb && fb->len > 4 && fb->buf[0] == 0xFF && fb->buf[1] == 0xD8) {
    puffer_exif_bauen(kopf, bootNr, u, t, t ? zeitQ : 'u', plan.tz);
    laenge = fb->len - 2;                         // ohne SOI – das steckt im Kopf
    bild = (uint8_t *)ps_malloc(laenge);
    if (bild) memcpy(bild, fb->buf + 2, laenge);
  }
  if (fb) esp_camera_fb_return(fb);
  if (alt != plan.framesize) s->set_framesize(s, (framesize_t)alt);
  xSemaphoreGive(kameraSperre);
  if (!bild) {
    Serial.println("Foto fehlgeschlagen");
    return;
  }
  fotosSeitStart++;
  if (senden && verbundSenden(kopf, bild, laenge)) {
    free(bild);
    Serial.println("Foto an die Server-Kamera geschickt");
    return;
  }
  if (senden) {                                   // Server nicht erreichbar: Notfall – selbst speichern
    altesteLoeschen();
    uint64_t reserve = speicher == &SD_MMC ? RESERVE_SD : RESERVE_INTERN;
    voll = freiBytes() < reserve + 600 * 1024;
    if (voll) {
      free(bild);
      return;
    }
  }
  char name[40];
  snprintf(name, sizeof(name), ORDNER "/F%08lu.jpg", (unsigned long)seq);
  bool ok = false;
  xSemaphoreTake(dateiSperre, portMAX_DELAY);
  File f = speicher->open(name, "w");
  if (f) {
    ok = f.write(kopf, sizeof(kopf)) == sizeof(kopf) && f.write(bild, laenge) == laenge;
    f.close();
    if (!ok) speicher->remove(name);
  }
  xSemaphoreGive(dateiSperre);
  free(bild);
  if (ok) {
    seq++;
    prefs.putUInt("seq", seq);
    pufferZeitSichern();
    Serial.printf("Foto gespeichert: %s\n", name);
  } else {
    Serial.println("Foto speichern fehlgeschlagen");
  }
}

static void pufferAufgabe(void *) {
  uint32_t naechste = 0, zeitGesichert = uptimeS(), zeitGeholt = 0;
  bool selbst = false;
  for (;;) {
    vTaskDelay(pdMS_TO_TICKS(1000));
    uint32_t u = uptimeS();
    if (u - zeitGesichert >= ZEIT_SICHERN_S) {
      pufferZeitSichern();
      zeitGesichert = u;
    }
    // Verbund: ohne genaue Uhrzeit (Neustart ohne Planty) sie bei der Server-Kamera holen
    if (verbund.rolle == 2 && zeitQ != 'p' && (!zeitGeholt || u - zeitGeholt >= 600) && WiFi.status() == WL_CONNECTED) {
      zeitGeholt = u ? u : 1;
      verbundZeitHolen();
    }
    bool ohnePlanty = (esp_timer_get_time() - kontaktUs) / 1000000LL > (int64_t)plan.warten * 60;
    if (!pufferAktiv() || !(ohnePlanty || plan.immer)) {
      selbst = false;
      continue;
    }
    if (!selbst) {                               // Planty ist gerade weggefallen: ab dem nächsten Rasterpunkt
      selbst = true;
      naechste = naechsteAufnahme();
      Serial.println(plan.immer ? "Kamera fotografiert selbst (Modus „immer“)"
                                : "Planty meldet sich nicht – Kamera fotografiert selbst weiter");
    }
    if (u >= naechste) {
      if (!imDunkeln(jetzt())) fotoSpeichern();
      naechste = naechsteAufnahme();
    }
  }
}

void pufferStart() {
  kameraSperre = xSemaphoreCreateMutex();
  dateiSperre = xSemaphoreCreateMutex();
  prefs.begin("puffer", false);
  bootNr = prefs.getUInt("boot", 0) + 1;
  prefs.putUInt("boot", bootNr);
  seq = prefs.getUInt("seq", 1);
  planLaden();
  // Uhrzeit nach dem Neustart schätzen: zuletzt gemerkte Zeit (höchstens ZEIT_SICHERN_S alt) + Startdauer.
  // Planty berichtigt das beim Abholen mit der genauen Laufzeit.
  uint32_t lzeit = prefs.getUInt("lzeit", 0);
  if (lzeit) {
    // Nach einem Neustart per Software läuft die Uhr im RTC weiter – dann ist sie genauer als die gemerkte Zeit
    uint32_t rtc = (uint32_t)time(nullptr);
    if (rtc < lzeit || rtc > lzeit + 86400) uhrStellen(lzeit + 5);
    zeitQ = 'e';
  }
  kontaktUs = esp_timer_get_time();
  speicherOeffnen();
  if (speicher) {                                // laufende Nummer nie hinter vorhandene Dateien zurück
    File d = speicher->open(ORDNER);
    for (File f = d.openNextFile(); f; f = d.openNextFile()) {
      const char *n = strrchr(f.name(), '/') ? strrchr(f.name(), '/') + 1 : f.name();
      if (nameGueltig(n) && nameNr(n) >= seq) seq = nameNr(n) + 1;
      f.close();
    }
    d.close();
  }
  if (speicher == &SD_MMC) {                     // Verbund: Nummer der gesammelten Fotos fortsetzen
    if (!speicher->exists(ORDNER "/v")) speicher->mkdir(ORDNER "/v");
    File d = speicher->open(ORDNER "/v");
    for (File f = d.openNextFile(); f; f = d.openNextFile()) {
      const char *n = strrchr(f.name(), '/') ? strrchr(f.name(), '/') + 1 : f.name();
      if (n[0] == 'V' && strtoul(n + 1, nullptr, 10) >= vSeq) vSeq = strtoul(n + 1, nullptr, 10) + 1;
      f.close();
    }
    d.close();
  }
  // TLS (Verbund) braucht mehr Stapel als nur Fotos speichern
  xTaskCreatePinnedToCore(pufferAufgabe, "puffer", 16384, nullptr, 1, nullptr, 1);
}

// ------------------------------------------------------------------ Schnittstelle für Planty

static bool zahl(const char *query, const char *k, long *wert) {
  char v[24];
  if (httpd_query_key_value(query, k, v, sizeof(v)) != ESP_OK) return false;
  char *ende;
  *wert = strtol(v, &ende, 10);
  return *ende == 0 && ende != v;
}

static esp_err_t json_senden(httpd_req_t *req, const char *json) {
  httpd_resp_set_type(req, "application/json");
  return httpd_resp_send(req, json, HTTPD_RESP_USE_STRLEN);
}

// Kopf aller Antworten: Zustand von Speicher, Uhr und Plan
static int zustandJson(char *p, size_t n) {
  return snprintf(p, n,
                  "\"speicher\":\"%s\",\"id\":\"%s\",\"gesamt\":%llu,\"frei\":%llu,\"voll\":%d,\"boot\":%lu,"
                  "\"uptime_s\":%lu,\"zeit\":%lu,\"zeit_q\":\"%c\",\"an\":%d,\"immer\":%d,\"behalten\":%d,\"intervall\":%lu,"
                  "\"warten\":%lu,\"naechste_nr\":%lu,\"fotos_seit_start\":%lu,\"ring_prozent\":%d,\"notfall_min\":%d",
                  speicherArt, speicherId, (unsigned long long)gesamtBytes(), (unsigned long long)freiBytes(), voll ? 1 : 0,
                  (unsigned long)bootNr, (unsigned long)uptimeS(), (unsigned long)jetzt(), zeitQ, plan.an ? 1 : 0, plan.immer ? 1 : 0,
                  plan.behalten ? 1 : 0, (unsigned long)plan.intervall, (unsigned long)plan.warten, (unsigned long)seq,
                  (unsigned long)fotosSeitStart, INTERN_RING_PROZENT, NOTFALL_INTERVALL_MIN);
}

// /puffer/plan?zeit=<Unix>&tz=<s>&an=0|1&iv=<min>&warten=<min>&fs=<framesize>&dvon=<min>&dbis=<min>&beh=0|1
static esp_err_t plan_handler(httpd_req_t *req) {
  if (!plantyErlaubt(req)) return ESP_OK;
  char q[480];
  if (httpd_req_get_url_query_str(req, q, sizeof(q)) != ESP_OK) q[0] = 0;
  long v;
  if (zahl(q, "zeit", &v) && v > 1700000000L) {
    uhrStellen((uint32_t)v);
    zeitQ = 'p';
  }
  if (zahl(q, "tz", &v) && v >= -14 * 3600 && v <= 14 * 3600) plan.tz = v;
  if (zahl(q, "an", &v)) plan.an = v != 0;
  if (zahl(q, "beh", &v)) plan.behalten = v != 0;
  if (zahl(q, "immer", &v)) plan.immer = v != 0;
  if (zahl(q, "iv", &v) && v >= 1 && v <= 1440) plan.intervall = v;
  if (zahl(q, "warten", &v) && v >= 5 && v <= 2880) plan.warten = v;
  if (zahl(q, "fs", &v) && v >= 0 && v < FRAMESIZE_INVALID) plan.framesize = v;
  if (zahl(q, "dvon", &v) && v >= -1 && v < 1440) plan.dunkelVon = v;
  if (zahl(q, "dbis", &v) && v >= -1 && v < 1440) plan.dunkelBis = v;
  verbundPlan(q);
  planSpeichern();
  pufferZeitSichern();
  char json[800];
  json[0] = '{';
  int n = zustandJson(json + 1, sizeof(json) - 3);
  n += snprintf(json + 1 + n, sizeof(json) - 3 - n,
                ",\"verbund\":%d,\"v_gesendet\":%lu,\"v_fehler\":%lu,\"v_empfangen\":%lu,\"v_letzter_fehler\":\"%s\"",
                verbund.rolle, (unsigned long)vGesendet, (unsigned long)vFehler, (unsigned long)vEmpfangen, vLetzterFehler);
  strcpy(json + 1 + n, "}");
  return json_senden(req, json);
}

// /puffer/liste?ab=<Nr>&max=<n>: gespeicherte Fotos ab Nummer ab, älteste zuerst, höchstens LISTE_MAX
static esp_err_t liste_handler(httpd_req_t *req) {
  if (!plantyErlaubt(req)) return ESP_OK;
  char q[64];
  long ab = 0, max = LISTE_MAX;
  if (httpd_req_get_url_query_str(req, q, sizeof(q)) == ESP_OK) {
    zahl(q, "ab", &ab);
    zahl(q, "max", &max);
  }
  if (max < 0 || max > LISTE_MAX) max = LISTE_MAX;
  std::vector<uint32_t> nummern;
  size_t anzahl = 0;
  if (speicher) {
    xSemaphoreTake(dateiSperre, portMAX_DELAY);
    File d = speicher->open(ORDNER);
    for (File f = d.openNextFile(); f; f = d.openNextFile()) {
      const char *n = strrchr(f.name(), '/') ? strrchr(f.name(), '/') + 1 : f.name();
      if (nameGueltig(n)) {
        anzahl++;
        if (nameNr(n) >= (uint32_t)ab) nummern.push_back(nameNr(n));
      }
      f.close();
    }
    d.close();
    xSemaphoreGive(dateiSperre);
  }
  std::sort(nummern.begin(), nummern.end());
  if (nummern.size() > (size_t)max) nummern.resize(max);
  httpd_resp_set_type(req, "application/json");
  char teil[640];
  int n = snprintf(teil, sizeof(teil), "{\"anzahl\":%u,", (unsigned)anzahl);
  zustandJson(teil + n, sizeof(teil) - n);
  httpd_resp_send_chunk(req, teil, HTTPD_RESP_USE_STRLEN);
  httpd_resp_send_chunk(req, ",\"fotos\":[", HTTPD_RESP_USE_STRLEN);
  bool erstes = true;
  for (uint32_t nr : nummern) {
    char pfad[40];
    snprintf(pfad, sizeof(pfad), ORDNER "/F%08lu.jpg", (unsigned long)nr);
    uint8_t kopf[PUFFER_EXIF_LAENGE];
    size_t groesse = 0, gelesen = 0;
    xSemaphoreTake(dateiSperre, portMAX_DELAY);
    File f = speicher->open(pfad, "r");
    if (f) {
      groesse = f.size();
      gelesen = f.read(kopf, sizeof(kopf));
      f.close();
    }
    xSemaphoreGive(dateiSperre);
    uint32_t b = 0, u = 0, t = 0;
    char zq = '?';
    if (!puffer_exif_lesen(kopf, gelesen, &b, &u, &t, &zq)) zq = '?';
    snprintf(teil, sizeof(teil), "%s{\"n\":\"F%08lu.jpg\",\"g\":%u,\"b\":%lu,\"u\":%lu,\"t\":%lu,\"q\":\"%c\"}",
             erstes ? "" : ",", (unsigned long)nr, (unsigned)groesse, (unsigned long)b, (unsigned long)u,
             (unsigned long)t, zq == '"' || zq == '\\' ? '?' : zq);
    erstes = false;
    httpd_resp_send_chunk(req, teil, HTTPD_RESP_USE_STRLEN);
  }
  httpd_resp_send_chunk(req, "]}", HTTPD_RESP_USE_STRLEN);
  return httpd_resp_send_chunk(req, NULL, 0);
}

static bool nameAusAnfrage(httpd_req_t *req, char *pfad, size_t platz, char *zusatz = nullptr, size_t zplatz = 0) {
  char q[96], n[24];
  if (httpd_req_get_url_query_str(req, q, sizeof(q)) != ESP_OK
      || httpd_query_key_value(q, "n", n, sizeof(n)) != ESP_OK) return false;
  if (zusatz) strncpy(zusatz, q, zplatz - 1), zusatz[zplatz - 1] = 0;
  if (!strcmp(n, "alle")) {
    strncpy(pfad, "alle", platz);
    return true;
  }
  if (!nameGueltig(n)) return false;
  snprintf(pfad, platz, ORDNER "/%s", n);
  return true;
}

// /puffer/foto?n=F00000012.jpg
static esp_err_t foto_handler(httpd_req_t *req) {
  if (!plantyErlaubt(req)) return ESP_OK;
  char pfad[40];
  if (!speicher || !nameAusAnfrage(req, pfad, sizeof(pfad)) || !strcmp(pfad, "alle")) return httpd_resp_send_404(req);
  uint8_t *puffer = (uint8_t *)malloc(8192);
  if (!puffer) return httpd_resp_send_500(req);
  xSemaphoreTake(dateiSperre, portMAX_DELAY);
  File f = speicher->open(pfad, "r");
  if (!f) {
    xSemaphoreGive(dateiSperre);
    free(puffer);
    return httpd_resp_send_404(req);
  }
  char laenge[16];
  snprintf(laenge, sizeof(laenge), "%u", (unsigned)f.size());
  httpd_resp_set_type(req, "image/jpeg");
  httpd_resp_set_hdr(req, "X-Planty-Groesse", laenge);
  esp_err_t res = ESP_OK;
  size_t n;
  while (res == ESP_OK && (n = f.read(puffer, 8192)) > 0) res = httpd_resp_send_chunk(req, (const char *)puffer, n);
  f.close();
  xSemaphoreGive(dateiSperre);
  free(puffer);
  if (res == ESP_OK) res = httpd_resp_send_chunk(req, NULL, 0);
  return res;
}

// /puffer/loeschen?n=F00000012.jpg oder n=alle
static esp_err_t loeschen_handler(httpd_req_t *req) {
  if (!plantyErlaubt(req)) return ESP_OK;
  char pfad[40];
  if (!speicher || !nameAusAnfrage(req, pfad, sizeof(pfad))) return httpd_resp_send_404(req);
  unsigned geloescht = 0;
  xSemaphoreTake(dateiSperre, portMAX_DELAY);
  if (!strcmp(pfad, "alle")) {
    std::vector<String> namen;
    File d = speicher->open(ORDNER);
    for (File f = d.openNextFile(); f; f = d.openNextFile()) {
      const char *n = strrchr(f.name(), '/') ? strrchr(f.name(), '/') + 1 : f.name();
      if (nameGueltig(n)) namen.push_back(String(ORDNER "/") + n);
      f.close();
    }
    d.close();
    for (auto &n : namen) geloescht += speicher->remove(n) ? 1 : 0;
  } else {
    geloescht = speicher->remove(pfad) ? 1 : 0;
  }
  xSemaphoreGive(dateiSperre);
  voll = false;
  char json[40];
  snprintf(json, sizeof(json), "{\"geloescht\":%u}", geloescht);
  return json_senden(req, json);
}

// /puffer/zeit?n=F00000012.jpg&t=<Unix>&q=p|e: Aufnahmezeit im Foto berichtigen (an Ort und Stelle)
static esp_err_t zeit_handler(httpd_req_t *req) {
  if (!plantyErlaubt(req)) return ESP_OK;
  char pfad[40], q[96], qq[4];
  long t;
  if (!speicher || !nameAusAnfrage(req, pfad, sizeof(pfad), q, sizeof(q)) || !strcmp(pfad, "alle")
      || !zahl(q, "t", &t) || t < 1700000000L || httpd_query_key_value(q, "q", qq, sizeof(qq)) != ESP_OK
      || (qq[0] != 'p' && qq[0] != 'e') || qq[1]) {
    return httpd_resp_send_404(req);
  }
  bool ok = false;
  xSemaphoreTake(dateiSperre, portMAX_DELAY);
  File f = speicher->open(pfad, "r+");
  if (f) {
    uint8_t kopf[PUFFER_EXIF_LAENGE];
    uint32_t b, u, alt;
    char altq;
    if (f.read(kopf, sizeof(kopf)) == sizeof(kopf) && puffer_exif_lesen(kopf, sizeof(kopf), &b, &u, &alt, &altq)) {
      puffer_exif_zeit(kopf, b, u, (uint32_t)t, qq[0], plan.tz);
      ok = f.seek(0) && f.write(kopf, sizeof(kopf)) == sizeof(kopf);
    }
    f.close();
  }
  xSemaphoreGive(dateiSperre);
  if (!ok) return httpd_resp_send_500(req);
  return json_senden(req, "{\"ok\":1}");
}

// ------------------------------------------------------------------ Kamera-Verbund (planty-8)
// Eine Kamera mit SD-Karte ist „Server“: Sie nimmt Fotos der anderen Kameras an (POST /verbund/foto, nur mit dem
// Verbund-Schlüssel) und legt sie in /planty/v ab. Die anderen schicken ihre Notfall-Fotos (Planty meldet sich
// nicht) dorthin – nur über HTTPS und nur, wenn das Zertifikat der Server-Kamera den von Planty genannten
// Fingerabdruck hat. Klappt das nicht, speichern sie selbst (wie ohne Verbund). Ohne genaue Uhrzeit holen sie sich
// die Zeit beim Server. Ist Planty wieder da, holt es die gesammelten Fotos dort ab (/verbund/liste, /foto, /loeschen)
// und ordnet sie der richtigen Kamera zu. Alles über WLAN (Bluetooth wäre für Fotos zu langsam).
// Plan-Werte: vrol=0|1|2, vhost=<Name der Server-Kamera>, vfp=<SHA-256 ihres Zertifikats>, vkey=<Schlüssel>
static bool zeichenGueltig(const char *t, const char *erlaubt, size_t min, size_t max) {
  size_t n = strlen(t);
  if (n < min || n > max) return false;
  for (size_t i = 0; i < n; i++)
    if (!isalnum((unsigned char)t[i]) && !strchr(erlaubt, t[i])) return false;
  return true;
}

void verbundPlan(const char *q) {
  long v;
  char text[80];
  if (!zahl(q, "vrol", &v) || v < 0 || v > 2) return;     // ältere Planty-Version: Verbund nicht anfassen
  if (v == 1 && speicher != &SD_MMC) v = 0;                // Server nur mit SD-Karte
  verbund.rolle = v;
  if (httpd_query_key_value(q, "vhost", text, sizeof(text)) == ESP_OK && zeichenGueltig(text, ".-", 0, 63))
    strcpy(verbund.host, text);
  if (httpd_query_key_value(q, "vfp", text, sizeof(text)) == ESP_OK && zeichenGueltig(text, "", 0, 64))
    strcpy(verbund.fp, text);
  if (httpd_query_key_value(q, "vkey", text, sizeof(text)) == ESP_OK && zeichenGueltig(text, "", 0, 64))
    strcpy(verbund.schluessel, text);
  if (verbund.rolle == 2 && (strlen(verbund.fp) != 64 || strlen(verbund.schluessel) < 32 || !verbund.host[0]))
    verbund.rolle = 0;
}

static void uhrVomServer(uint32_t t, char q) {
  if (t < 1700000000UL) return;
  if ((q == 'p' && zeitQ != 'p') || (q == 'e' && zeitQ == 'u')) {
    uhrStellen(t);
    zeitQ = q;
    pufferZeitSichern();
    Serial.printf("Uhrzeit von der Server-Kamera übernommen (%c)\n", q);
  }
}

static void vFehlerMerken(const char *text) {
  vFehler++;
  strncpy(vLetzterFehler, text, sizeof(vLetzterFehler) - 1);
  Serial.printf("Verbund: %s\n", text);
}

// Verbindung zur Server-Kamera (HTTPS, Zertifikat per Fingerabdruck geprüft)
static bool verbundVerbinden(NetworkClientSecure &c) {
  static IPAddress ip;
  static uint32_t ipZeit = 0;
  c.setInsecure();                               // keine CA – geprüft wird gleich der Fingerabdruck
  c.setTimeout(20);
  const char *punkt = strstr(verbund.host, ".local");
  if (punkt && punkt[6] == 0) {                  // mDNS-Namen selbst auflösen (5 Min. merken)
    if (!ipZeit || uptimeS() - ipZeit > 300 || ip == IPAddress()) {
      char kurz[64];
      strncpy(kurz, verbund.host, punkt - verbund.host);
      kurz[punkt - verbund.host] = 0;
      ip = MDNS.queryHost(kurz, 3000);
      ipZeit = uptimeS();
    }
    if (ip == IPAddress()) {
      vFehlerMerken("Server-Kamera nicht gefunden");
      return false;
    }
    if (!c.connect(ip, 443)) {
      ipZeit = 0;
      vFehlerMerken("Server-Kamera nicht erreichbar");
      return false;
    }
  } else if (!c.connect(verbund.host, 443)) {
    vFehlerMerken("Server-Kamera nicht erreichbar");
    return false;
  }
  if (!c.verify(verbund.fp, nullptr)) {
    c.stop();
    vFehlerMerken("falsches Zertifikat");
    return false;
  }
  return true;
}

// Antwort lesen: Statuszeile + JSON mit "zeit" und "q" (Uhr der Server-Kamera)
static bool verbundAntwort(NetworkClientSecure &c) {
  String status = c.readStringUntil('\n');
  bool ok = status.startsWith("HTTP/1.1 200");
  String rest = c.readString();
  int z = rest.indexOf("\"zeit\":"), q = rest.indexOf("\"q\":\"");
  if (ok && z >= 0 && q >= 0) uhrVomServer(strtoul(rest.c_str() + z + 7, nullptr, 10), rest[q + 5]);
  if (!ok) {
    status.trim();
    vFehlerMerken(status.length() ? status.c_str() : "keine Antwort");
  }
  c.stop();
  return ok;
}

static bool verbundSenden(const uint8_t *kopf, const uint8_t *bild, size_t laenge) {
  NetworkClientSecure c;
  if (!verbundVerbinden(c)) return false;
  c.printf("POST /verbund/foto?k=%s HTTP/1.1\r\nHost: %s\r\nX-Planty-Verbund: %s\r\nContent-Type: image/jpeg\r\n"
           "Content-Length: %u\r\nConnection: close\r\n\r\n",
           konfig.name, verbund.host, verbund.schluessel, (unsigned)(PUFFER_EXIF_LAENGE + laenge));
  bool ok = c.write(kopf, PUFFER_EXIF_LAENGE) == PUFFER_EXIF_LAENGE;
  for (size_t pos = 0; ok && pos < laenge; pos += 4096) {
    size_t n = laenge - pos < 4096 ? laenge - pos : 4096;
    ok = c.write(bild + pos, n) == n;
  }
  if (!ok) {
    c.stop();
    vFehlerMerken("Übertragung abgebrochen");
    return false;
  }
  if (!verbundAntwort(c)) return false;
  vGesendet++;
  return true;
}

static void verbundZeitHolen() {
  NetworkClientSecure c;
  if (!verbundVerbinden(c)) return;
  c.printf("GET /verbund/zeit HTTP/1.1\r\nHost: %s\r\nX-Planty-Verbund: %s\r\nConnection: close\r\n\r\n",
           verbund.host, verbund.schluessel);
  verbundAntwort(c);
}

// --- Server-Seite
static bool verbundErlaubt(httpd_req_t *req) {
  char kopf[72];
  size_t soll = strlen(verbund.schluessel);
  if (verbund.rolle == 1 && soll >= 32
      && httpd_req_get_hdr_value_str(req, "X-Planty-Verbund", kopf, sizeof(kopf)) == ESP_OK) {
    unsigned char d = strlen(kopf) != soll;
    for (size_t i = 0; i < soll; i++) d |= (unsigned char)(kopf[i] ^ verbund.schluessel[i]);
    if (!d) return true;
  }
  vTaskDelay(700 / portTICK_PERIOD_MS);
  httpd_resp_set_status(req, "401 Unauthorized");
  httpd_resp_send(req, "Verbund-Schluessel fehlt oder falsch", HTTPD_RESP_USE_STRLEN);
  return false;
}

static esp_err_t zeitAntwort(httpd_req_t *req) {
  char json[64];
  snprintf(json, sizeof(json), "{\"ok\":1,\"zeit\":%lu,\"q\":\"%c\"}", (unsigned long)jetzt(), zeitQ);
  return json_senden(req, json);
}

// GET /verbund/zeit – Uhrzeit für die anderen Kameras
static esp_err_t vzeit_handler(httpd_req_t *req) {
  if (!verbundErlaubt(req)) return ESP_OK;
  return zeitAntwort(req);
}

// POST /verbund/foto?k=<Name der Kamera> – Foto (mit Planty-Kopf) einer anderen Kamera annehmen
static esp_err_t vannehmen_handler(httpd_req_t *req) {
  if (!verbundErlaubt(req)) return ESP_OK;
  char q[64], k[33];
  if (httpd_req_get_url_query_str(req, q, sizeof(q)) != ESP_OK || httpd_query_key_value(q, "k", k, sizeof(k)) != ESP_OK
      || !zeichenGueltig(k, "-", 1, 32))
    return httpd_resp_send_404(req);
  size_t gesamt = req->content_len;
  if (gesamt < PUFFER_EXIF_LAENGE + 100 || gesamt > 6 * 1024 * 1024) {
    httpd_resp_set_status(req, "400 Bad Request");
    return httpd_resp_send(req, "Groesse passt nicht", HTTPD_RESP_USE_STRLEN);
  }
  if (speicher != &SD_MMC || freiBytes() < RESERVE_SD + gesamt + 600 * 1024) {
    httpd_resp_set_status(req, "507 Insufficient Storage");
    return httpd_resp_send(req, "Server-Kamera voll", HTTPD_RESP_USE_STRLEN);
  }
  uint8_t *puffer = (uint8_t *)malloc(4096);
  if (!puffer) return httpd_resp_send_500(req);
  // Kopf ganz lesen: hat die sendende Kamera keine genaue Zeit, gilt die des Servers (Foto ist gerade entstanden)
  size_t gelesen = 0;
  while (gelesen < PUFFER_EXIF_LAENGE) {
    int n = httpd_req_recv(req, (char *)puffer + gelesen, PUFFER_EXIF_LAENGE - gelesen);
    if (n == HTTPD_SOCK_ERR_TIMEOUT) continue;
    if (n <= 0) { free(puffer); return httpd_resp_send_500(req); }
    gelesen += n;
  }
  uint32_t b, u, t;
  char zq;
  if (!puffer_exif_lesen(puffer, PUFFER_EXIF_LAENGE, &b, &u, &t, &zq)) {
    free(puffer);
    httpd_resp_set_status(req, "400 Bad Request");
    return httpd_resp_send(req, "kein Planty-Foto", HTTPD_RESP_USE_STRLEN);
  }
  if (zq != 'p' && zeitQ == 'p') puffer_exif_zeit(puffer, b, u, jetzt(), 'p', plan.tz);
  char pfad[64], tmp[64];
  snprintf(pfad, sizeof(pfad), ORDNER "/v/V%08lu-%s.jpg", (unsigned long)vSeq, k);
  snprintf(tmp, sizeof(tmp), ORDNER "/v/neu.tmp");
  bool ok = false;
  xSemaphoreTake(dateiSperre, portMAX_DELAY);
  File f = speicher->open(tmp, "w");
  if (f) {
    ok = f.write(puffer, PUFFER_EXIF_LAENGE) == PUFFER_EXIF_LAENGE;
    while (ok && gelesen < gesamt) {
      int n = httpd_req_recv(req, (char *)puffer, gesamt - gelesen < 4096 ? gesamt - gelesen : 4096);
      if (n == HTTPD_SOCK_ERR_TIMEOUT) continue;
      ok = n > 0 && f.write(puffer, n) == (size_t)n;
      gelesen += n > 0 ? n : 0;
    }
    f.close();
    ok = ok && speicher->rename(tmp, pfad);
    if (!ok) speicher->remove(tmp);
  }
  xSemaphoreGive(dateiSperre);
  free(puffer);
  if (!ok) return httpd_resp_send_500(req);
  vSeq++;
  vEmpfangen++;
  Serial.printf("Verbund: Foto von %s angenommen (%s)\n", k, pfad);
  return zeitAntwort(req);
}

static bool vNameGueltig(const char *n) {       // „V12345678-<Kamera>.jpg“
  size_t l = strlen(n);
  if (l < 15 || l > 50 || n[0] != 'V' || n[9] != '-' || strcmp(n + l - 4, ".jpg")) return false;
  for (int i = 1; i < 9; i++)
    if (!isdigit((unsigned char)n[i])) return false;
  for (size_t i = 10; i < l - 4; i++)
    if (!isalnum((unsigned char)n[i]) && n[i] != '-') return false;
  return true;
}

static bool vPfad(httpd_req_t *req, char *pfad, size_t platz) {
  char q[96], n[56];
  if (httpd_req_get_url_query_str(req, q, sizeof(q)) != ESP_OK || httpd_query_key_value(q, "n", n, sizeof(n)) != ESP_OK
      || !vNameGueltig(n))
    return false;
  snprintf(pfad, platz, ORDNER "/v/%s", n);
  return true;
}

// GET /verbund/liste – für Planty: gesammelte Fotos (älteste zuerst, höchstens LISTE_MAX)
static esp_err_t vliste_handler(httpd_req_t *req) {
  if (!plantyErlaubt(req)) return ESP_OK;
  std::vector<String> namen;
  if (speicher == &SD_MMC) {
    xSemaphoreTake(dateiSperre, portMAX_DELAY);
    File d = speicher->open(ORDNER "/v");
    for (File f = d ? d.openNextFile() : File(); f; f = d.openNextFile()) {
      const char *n = strrchr(f.name(), '/') ? strrchr(f.name(), '/') + 1 : f.name();
      if (vNameGueltig(n)) namen.push_back(n);
      f.close();
    }
    if (d) d.close();
    xSemaphoreGive(dateiSperre);
  }
  std::sort(namen.begin(), namen.end());
  size_t anzahl = namen.size();
  if (namen.size() > LISTE_MAX) namen.resize(LISTE_MAX);
  char teil[200];
  snprintf(teil, sizeof(teil), "{\"verbund\":%d,\"anzahl\":%u,\"empfangen\":%lu,\"fotos\":[", verbund.rolle,
           (unsigned)anzahl, (unsigned long)vEmpfangen);
  httpd_resp_set_type(req, "application/json");
  httpd_resp_send_chunk(req, teil, HTTPD_RESP_USE_STRLEN);
  bool erstes = true;
  for (auto &n : namen) {
    uint8_t kopf[PUFFER_EXIF_LAENGE];
    size_t groesse = 0, gelesen = 0;
    xSemaphoreTake(dateiSperre, portMAX_DELAY);
    File f = speicher->open(String(ORDNER "/v/") + n, "r");
    if (f) {
      groesse = f.size();
      gelesen = f.read(kopf, sizeof(kopf));
      f.close();
    }
    xSemaphoreGive(dateiSperre);
    uint32_t b = 0, u = 0, t = 0;
    char zq = '?';
    if (!puffer_exif_lesen(kopf, gelesen, &b, &u, &t, &zq) || zq == '"' || zq == '\\') zq = '?';
    String k = n.substring(10, n.length() - 4);
    snprintf(teil, sizeof(teil), "%s{\"n\":\"%s\",\"k\":\"%s\",\"g\":%u,\"t\":%lu,\"q\":\"%c\"}", erstes ? "" : ",",
             n.c_str(), k.c_str(), (unsigned)groesse, (unsigned long)t, zq);
    erstes = false;
    httpd_resp_send_chunk(req, teil, HTTPD_RESP_USE_STRLEN);
  }
  httpd_resp_send_chunk(req, "]}", HTTPD_RESP_USE_STRLEN);
  return httpd_resp_send_chunk(req, NULL, 0);
}

// GET /verbund/foto?n=… – für Planty
static esp_err_t vfoto_handler(httpd_req_t *req) {
  if (!plantyErlaubt(req)) return ESP_OK;
  char pfad[80];
  if (speicher != &SD_MMC || !vPfad(req, pfad, sizeof(pfad))) return httpd_resp_send_404(req);
  uint8_t *puffer = (uint8_t *)malloc(8192);
  if (!puffer) return httpd_resp_send_500(req);
  xSemaphoreTake(dateiSperre, portMAX_DELAY);
  File f = speicher->open(pfad, "r");
  if (!f) {
    xSemaphoreGive(dateiSperre);
    free(puffer);
    return httpd_resp_send_404(req);
  }
  httpd_resp_set_type(req, "image/jpeg");
  esp_err_t res = ESP_OK;
  size_t n;
  while (res == ESP_OK && (n = f.read(puffer, 8192)) > 0) res = httpd_resp_send_chunk(req, (const char *)puffer, n);
  f.close();
  xSemaphoreGive(dateiSperre);
  free(puffer);
  if (res == ESP_OK) res = httpd_resp_send_chunk(req, NULL, 0);
  return res;
}

// GET /verbund/loeschen?n=… – für Planty, nach dem Abholen
static esp_err_t vloeschen_handler(httpd_req_t *req) {
  if (!plantyErlaubt(req)) return ESP_OK;
  char pfad[80];
  if (speicher != &SD_MMC || !vPfad(req, pfad, sizeof(pfad))) return httpd_resp_send_404(req);
  xSemaphoreTake(dateiSperre, portMAX_DELAY);
  bool weg = speicher->remove(pfad);
  xSemaphoreGive(dateiSperre);
  return json_senden(req, weg ? "{\"geloescht\":1}" : "{\"geloescht\":0}");
}

void pufferHandlerRegistrieren(httpd_handle_t server) {
  static const httpd_uri_t uris[] = {
    {.uri = "/puffer/plan", .method = HTTP_GET, .handler = plan_handler, .user_ctx = NULL},
    {.uri = "/puffer/liste", .method = HTTP_GET, .handler = liste_handler, .user_ctx = NULL},
    {.uri = "/puffer/foto", .method = HTTP_GET, .handler = foto_handler, .user_ctx = NULL},
    {.uri = "/puffer/loeschen", .method = HTTP_GET, .handler = loeschen_handler, .user_ctx = NULL},
    {.uri = "/puffer/zeit", .method = HTTP_GET, .handler = zeit_handler, .user_ctx = NULL},
    {.uri = "/verbund/zeit", .method = HTTP_GET, .handler = vzeit_handler, .user_ctx = NULL},
    {.uri = "/verbund/foto", .method = HTTP_POST, .handler = vannehmen_handler, .user_ctx = NULL},
    {.uri = "/verbund/liste", .method = HTTP_GET, .handler = vliste_handler, .user_ctx = NULL},
    {.uri = "/verbund/foto", .method = HTTP_GET, .handler = vfoto_handler, .user_ctx = NULL},
    {.uri = "/verbund/loeschen", .method = HTTP_GET, .handler = vloeschen_handler, .user_ctx = NULL},
  };
  for (auto &u : uris) httpd_register_uri_handler(server, &u);
}
