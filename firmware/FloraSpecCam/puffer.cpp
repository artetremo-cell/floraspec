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
#include "SHA2Builder.h"
#include "diagnose.h"
#include "verbund_intern.h"
#include "esp_sntp.h"
#include "sensoren.h"

extern const char *floraspecFirmware;              // app_httpd.cpp

// diymore/Freenove ESP32-S3 CAM: microSD-Steckplatz im 1-Bit-Modus
#define SD_CLK 39
#define SD_CMD 38
#define SD_D0 40

#define ORDNER "/floraspec"
#define RESERVE_SD (2UL * 1024 * 1024)         // so viel bleibt frei
#define RESERVE_INTERN (1200UL * 1024)          // LittleFS wird fast voll sehr langsam
#define ZEIT_SICHERN_S 300                      // so oft die Uhrzeit für nach einem Neustart merken
#define LISTE_MAX 50
#define NOTFALL_INTERVALL_MIN 60                // ohne SD-Karte: höchstens 1 Foto pro Stunde (Notfallmodus)
#define INTERN_RING_PROZENT 80                  // ohne SD-Karte: ab dieser Belegung ersetzt jedes neue Foto das älteste
// floraspec-14: Messwerte der Sensoren an der Kamera (sensoren.cpp) – bei eingeschaltetem Fotospeicher alle
// MESS_ALLE_S in eine CSV-Datei, FloraSpec holt sie über /puffer/messwerte nach. Die Datei wird nie gelöscht,
// nur ab einer Größe zu messwerte-alt.csv (die ältere davor fällt weg) – so bleiben auf SD rund 2 Jahre erhalten.
#define MESS_DATEI ORDNER "/messwerte.csv"
#define MESS_ALT ORDNER "/messwerte-alt.csv"
#define MESS_ALLE_S 600
#define MESS_MAX_SD (2UL * 1024 * 1024)
#define MESS_MAX_INTERN (64UL * 1024)
#define MESS_ZEILEN_MAX 1500                    // je Abruf

bool floraspecErlaubt(httpd_req_t *req);           // app_httpd.cpp

SemaphoreHandle_t kameraSperre = nullptr;
static SemaphoreHandle_t dateiSperre = nullptr;
static Preferences prefs;
static fs::FS *speicher = nullptr;
static const char *speicherArt = "keiner";
static char speicherId[17] = "";

// Plan von FloraSpec (bleibt über Neustarts erhalten)
static struct {
  bool an = false;
  bool behalten = false;
  bool immer = false;           // „Kamera fotografiert immer selbst“: auch wenn FloraSpec da ist (FloraSpec holt nur ab)
  uint32_t intervall = 30;      // Minuten
  uint32_t warten = 45;         // Minuten ohne FloraSpec, bis die Kamera selbst fotografiert
  int framesize = FRAMESIZE_UXGA;
  int dunkelVon = -1, dunkelBis = -1;   // Minuten ab Mitternacht (Ortszeit), -1 = immer fotografieren
  int32_t tz = 0;               // Ortszeit − UTC in Sekunden
} plan;

static uint32_t bootNr = 0;
static uint32_t seq = 0;                 // laufende Nummer des nächsten Fotos
static char zeitQ = 'u';                 // p = von FloraSpec, e = nach Neustart geschätzt, u = unbekannt
static volatile int64_t kontaktUs = 0;   // letzte Anfrage von FloraSpec (esp_timer)
static bool voll = false;
static uint32_t fotosSeitStart = 0;
static bool selbst = false;              // fotografiert gerade selbst (FloraSpec fehlt oder Modus „immer“)

// Kamera-Verbund (floraspec-8): eine Kamera mit SD-Karte sammelt („Server“), die anderen schicken ihr im Notfall
// ihre Fotos und holen sich dort die Uhrzeit. Siehe unten „Kamera-Verbund“.
static struct {
  int rolle = 0;                // 0 = keine, 1 = Server (nimmt Fotos an), 2 = schickt Fotos an den Server
  char host[64] = "";           // Server-Kamera, z. B. floraspec-cam1.local (optional mit :Port, sonst 443)
  char fp[65] = "";             // SHA-256 ihres Zertifikats (hex) – nur mit diesem Zertifikat wird gesendet
  char schluessel[65] = "";     // gemeinsamer Verbund-Schlüssel (von FloraSpec erzeugt)
  bool sel = false;             // floraspec-11 „selbstständiger Verbund“: Mitglieder fotografieren immer selbst und schicken
                                // jedes Foto an den Server (eigener Speicher = Puffer, wird nachgeliefert)
} verbund;
static uint32_t vGesendet = 0, vFehler = 0, vEmpfangen = 0, vSeq = 1;
static uint32_t vNach = 0;               // selbstständig: erstes eigenes Foto, das noch an den Server muss
static uint32_t vPlanZeit = 0, vServerOk = 0;   // uptime: Plan zuletzt geholt / Server zuletzt erreicht
static volatile bool ntpNeu = false;     // NTP hat die Uhr gestellt (Rückruf aus dem lwIP-Task)
static volatile bool vPlanJetzt = false; // Verbund gerade (neu) eingestellt: Plan sofort beim Server holen
static char vLetzterFehler[40] = "";
static bool verbundSenden(const uint8_t *kopf, const uint8_t *bild, size_t laenge, bool frisch);
static void verbundZeitHolen();
static bool verbundPlanHolen();
static bool vNameGueltig(const char *n);
static void serverPlatzSchaffen(size_t brauche);
static struct { char n[33]; uint32_t u; } vNonces[8];   // Server: ausgegebene Einmal-Zahlen (je Foto eine)
static int vNonceNr = 0;

static uint32_t uptimeS() { return (uint32_t)(esp_timer_get_time() / 1000000ULL); }
static uint32_t jetzt() { return zeitQ == 'u' ? 0 : (uint32_t)time(nullptr); }

const char *pufferSpeicherArt() { return speicherArt; }
bool pufferAktiv() { return plan.an && speicher; }
void pufferKontakt() { kontaktUs = esp_timer_get_time(); }
fs::FS *pufferSpeicherFs() { return speicher; }
bool pufferHatSd() { return speicher == &SD_MMC; }
void dateiSperren() { xSemaphoreTake(dateiSperre, portMAX_DELAY); }
void dateiFreigeben() { xSemaphoreGive(dateiSperre); }
uint32_t pufferUptime() { return uptimeS(); }
uint32_t pufferJetzt() { return jetzt(); }
char pufferZeitQ() { return zeitQ; }
bool verbundIstServer() { return verbund.rolle == 1 && strlen(verbund.schluessel) >= 32 && speicher == &SD_MMC; }
static bool verbundSelbst() { return verbund.rolle == 2 && verbund.sel; }

// NTP (floraspec-11): Uhrzeit aus dem Internet bzw. vom Router – auch ohne FloraSpec, Handy und Server-Kamera genau
static void ntpGestellt(struct timeval *) { ntpNeu = true; }
void pufferNtpStart() {
  static bool laeuft = false;
  if (laeuft) return;
  laeuft = true;
  sntp_set_time_sync_notification_cb(ntpGestellt);
  configTime(0, 0, "fritz.box", "pool.ntp.org");
}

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
  verbund.sel = prefs.getBool("vsel", false);
  vNach = prefs.getUInt("vnach", 0);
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
  if (prefs.getBool("vsel", false) != verbund.sel) {
    // Selbstständig gerade eingeschaltet: alte Fotos im eigenen Speicher (Archiv bei „behalten“) nicht nachschicken
    if (verbund.sel) prefs.putUInt("vnach", vNach = seq);
    prefs.putBool("vsel", verbund.sel);
  }
}

void pufferWerkReset() {
  Preferences p;
  if (!p.begin("puffer", false)) return;
  static const char *schluessel[] = {"an", "beh", "immer", "iv", "warten", "fs", "dvon", "dbis", "tz",
                                     "vrol", "vhost", "vfp", "vkey", "vsel", "vnach", "vplan"};
  for (const char *k : schluessel) p.remove(k);
  p.end();
  zentraleWerkReset();
  kontenWerkReset();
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
    diagFehler("speicher_fehlt");
    return;
  }
  // Übergang: Speicher von vor der Umbenennung (Ordner /planty) einmal umbenennen – Fotos, Kennung und Verbund bleiben
  if (!speicher->exists(ORDNER) && speicher->exists("/planty")) {  // ALT_PLANTY
    Serial.printf("Fotospeicher: /planty → %s %s\n", ORDNER, speicher->rename("/planty", ORDNER) ? "umbenannt" : "NICHT umbenannt");
  }
  if (!speicher->exists(ORDNER)) speicher->mkdir(ORDNER);
  // Kennung dieses Speichers: FloraSpec merkt sich je Speicher, was es schon abgeholt hat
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

// Nächster Aufnahmezeitpunkt: mit Uhrzeit auf demselben Raster ab Mitternacht wie FloraSpec (z. B. :00 und :30),
// ohne Uhrzeit einfach alle intervall Minuten ab jetzt. Rückgabe: Sekunden seit Start (uptime).
static uint32_t naechsteAufnahme() {
  uint32_t minuten = plan.intervall ? plan.intervall : 30;
  // Ohne SD-Karte höchstens 1 Foto/h – außer im selbstständigen Verbund: dort ist der eigene Speicher nur Puffer
  if (speicher == &LittleFS && minuten < NOTFALL_INTERVALL_MIN && !verbundSelbst()) minuten = NOTFALL_INTERVALL_MIN;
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
// klappt) in den eigenen Speicher – das ist der Notfallmodus des Verbunds. Gesendet wird nur, solange sich FloraSpec
// nicht meldet (notfall) – sonst holt FloraSpec die Fotos ohnehin direkt ab.
// Selbstständiger Verbund: immer erst in den eigenen Speicher, verbundNachliefern() schickt es Sekunden später an den
// Server (dieselbe Strecke für frische und liegengebliebene Fotos).
static void fotoSpeichern(bool notfall) {
  if (!speicher) return;
  bool senden = notfall && !verbundSelbst() && verbund.rolle == 2 && verbund.host[0] && WiFi.status() == WL_CONNECTED;
  if (!senden) {
    altesteLoeschen();
    uint64_t reserve = speicher == &SD_MMC ? RESERVE_SD : RESERVE_INTERN;
    if (verbund.rolle == 1 && freiBytes() < reserve + 600 * 1024) serverPlatzSchaffen(600 * 1024);
    if (freiBytes() < reserve + 600 * 1024) {
      if (!voll) {
        Serial.println("Fotospeicher voll – keine weiteren Fotos, bis FloraSpec sie abholt");
        diagFehler("speicher_voll");
      }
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
    diagFehler("foto_fehler", "puffer");
    return;
  }
  fotosSeitStart++;
  if (senden && verbundSenden(kopf, bild, laenge, true)) {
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
    diagFehler("speichern_fehler", speicherArt);
  }
}

// Selbstständiger Verbund: ältestes noch nicht gesendetes eigenes Foto an den Server schicken. true = eins geschickt.
static bool verbundNachliefern() {
  uint32_t nr = UINT32_MAX;
  xSemaphoreTake(dateiSperre, portMAX_DELAY);
  File d = speicher->open(ORDNER);
  for (File f = d ? d.openNextFile() : File(); f; f = d.openNextFile()) {
    const char *n = strrchr(f.name(), '/') ? strrchr(f.name(), '/') + 1 : f.name();
    if (nameGueltig(n) && nameNr(n) >= vNach && nameNr(n) < nr) nr = nameNr(n);
    f.close();
  }
  if (d) d.close();
  uint8_t *daten = nullptr;
  size_t laenge = 0;
  char pfad[40];
  if (nr != UINT32_MAX) {
    snprintf(pfad, sizeof(pfad), ORDNER "/F%08lu.jpg", (unsigned long)nr);
    File f = speicher->open(pfad, "r");
    laenge = f ? f.size() : 0;
    if (laenge > PUFFER_EXIF_LAENGE + 100 && laenge < 6 * 1024 * 1024 && (daten = (uint8_t *)ps_malloc(laenge)))
      if (f.read(daten, laenge) != laenge) free(daten), daten = nullptr;
    if (f) f.close();
  }
  xSemaphoreGive(dateiSperre);
  if (nr == UINT32_MAX) {                        // nichts mehr da (z. B. von FloraSpec schon abgeholt)
    if (vNach != seq) prefs.putUInt("vnach", vNach = seq);
    return false;
  }
  if (!daten) {                                  // kaputt/leer: überspringen, sonst hängt alles daran fest
    diagFehler("verbund", "Foto nicht lesbar");
    prefs.putUInt("vnach", vNach = nr + 1);
    return false;
  }
  uint32_t b = 0, u = 0, t = 0;
  char q = 'u';
  puffer_exif_lesen(daten, laenge, &b, &u, &t, &q);
  bool frisch = b == bootNr && uptimeS() - u < 180;    // gerade entstanden (sonst nimmt der Server nicht seine Zeit)
  bool ok = verbundSenden(daten, daten + PUFFER_EXIF_LAENGE, laenge - PUFFER_EXIF_LAENGE, frisch);
  free(daten);
  if (!ok) return false;
  vServerOk = uptimeS();
  prefs.putUInt("vnach", vNach = nr + 1);
  if (!plan.behalten || speicher != &SD_MMC) {    // Archiv nur auf einer SD-Karte, sonst Platz für den Puffer
    xSemaphoreTake(dateiSperre, portMAX_DELAY);
    speicher->remove(pfad);
    xSemaphoreGive(dateiSperre);
  }
  Serial.printf("Verbund: %s an die Server-Kamera geliefert%s\n", pfad, frisch ? "" : " (nachgeliefert)");
  return true;
}

// Eine Zeile: Unix-Zeit,Zeitqualität,Neustart,Laufzeit_s,Temperatur,Luftfeuchte,Boden_mV,Boden_da (leer = kein Wert)
static void messwertSpeichern() {
  if (!speicher) return;
  SensorWerte w = sensorWerte();
  char zeile[400], t[12] = "", h[12] = "", b[8] = "", alle[300];
  // ab floraspec-17: 9. Spalte mit allen Sensoren (sensorCsv), nur wenn es welche gibt
  int na = sensorCsv(alle, sizeof(alle));
  if (!w.dhtOk && w.bodenMv < 0 && !na) return;
  if (w.dhtOk) {
    snprintf(t, sizeof(t), "%.1f", w.temp);
    snprintf(h, sizeof(h), "%.1f", w.rlf);
  }
  if (w.bodenMv >= 0) snprintf(b, sizeof(b), "%d", w.bodenMv);
  uint32_t jetztT = jetzt();
  snprintf(zeile, sizeof(zeile), "%lu,%c,%lu,%lu,%s,%s,%s,%s%s%s\n", (unsigned long)jetztT, jetztT ? zeitQ : 'u',
           (unsigned long)bootNr, (unsigned long)uptimeS(), t, h, b, w.bodenMv < 0 ? "" : (w.bodenDa ? "1" : "0"),
           na ? "," : "", na ? alle : "");
  xSemaphoreTake(dateiSperre, portMAX_DELAY);
  size_t grenze = speicher == &SD_MMC ? MESS_MAX_SD : MESS_MAX_INTERN;
  File f = speicher->open(MESS_DATEI, "r");
  size_t groesse = f ? f.size() : 0;
  if (f) f.close();
  if (groesse >= grenze) {
    speicher->remove(MESS_ALT);
    speicher->rename(MESS_DATEI, MESS_ALT);
  }
  bool ok = false;
  if (freiBytes() > 64 * 1024) {
    f = speicher->open(MESS_DATEI, "a");
    if (f) {
      ok = f.print(zeile) == strlen(zeile);
      f.close();
    }
  }
  xSemaphoreGive(dateiSperre);
  if (!ok) diagFehler("messwert_speichern", speicherArt);
}

static void pufferAufgabe(void *) {
  uint32_t naechste = 0, zeitGesichert = uptimeS(), zeitGeholt = 0, nachVersuch = 0, messZuletzt = 0;
  for (;;) {
    vTaskDelay(pdMS_TO_TICKS(1000));
    uint32_t u = uptimeS();
    // Messwerte: mit Fotospeicher alle MESS_ALLE_S (erste Zeile nach 60 s, wenn die Sensoren gemessen haben)
    if (pufferAktiv() && u >= 60 && (!messZuletzt || u - messZuletzt >= MESS_ALLE_S)) {
      messZuletzt = u;
      messwertSpeichern();
    }
    if (ntpNeu) {                                // Uhr per NTP gestellt: so genau wie von FloraSpec
      ntpNeu = false;
      if (zeitQ != 'p') Serial.println("Uhrzeit per NTP gestellt");
      zeitQ = 'p';
      pufferZeitSichern();
    }
    if (u - zeitGesichert >= ZEIT_SICHERN_S) {
      pufferZeitSichern();
      zeitGesichert = u;
    }
    bool wlan = WiFi.status() == WL_CONNECTED;
    // Verbund-Mitglied: alle 10 Min. Plan beim Server holen (= Lebenszeichen, dazu die Uhrzeit); ältere Server
    // (bis floraspec-10) kennen /verbund/plan nicht – dann wenigstens die Uhrzeit, solange sie nicht genau ist
    if (verbund.rolle == 2 && wlan && (!zeitGeholt || u - zeitGeholt >= 600 || vPlanJetzt)) {
      vPlanJetzt = false;
      zeitGeholt = u ? u : 1;
      if (verbundPlanHolen()) vServerOk = vPlanZeit = u;
      else if (zeitQ != 'p') verbundZeitHolen();
    }
    // Selbstständig: Fotos aus dem eigenen Speicher an den Server (nach einem Fehler erst 60 s später wieder)
    if (verbundSelbst() && wlan && speicher && vNach < seq && (!nachVersuch || u - nachVersuch >= 60)) {
      for (int i = 0; i < 5; i++) {
        if (!verbundNachliefern()) {
          if (vLetzterFehler[0]) nachVersuch = u ? u : 1;
          break;
        }
        nachVersuch = 0;
        vLetzterFehler[0] = 0;
      }
    }
    bool ohneFloraSpec = (esp_timer_get_time() - kontaktUs) / 1000000LL > (int64_t)plan.warten * 60;
    if (!pufferAktiv() || !(ohneFloraSpec || plan.immer || verbundSelbst())) {
      selbst = false;
      continue;
    }
    if (!selbst) {                               // FloraSpec ist gerade weggefallen: ab dem nächsten Rasterpunkt
      selbst = true;
      naechste = naechsteAufnahme();
      Serial.println(verbundSelbst() ? "Kamera fotografiert selbst (selbstständiger Verbund)"
                     : plan.immer ? "Kamera fotografiert selbst (Modus „immer“)"
                                  : "FloraSpec meldet sich nicht – Kamera fotografiert selbst weiter");
    }
    if (u >= naechste) {
      if (!imDunkeln(jetzt())) fotoSpeichern(ohneFloraSpec);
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
  // FloraSpec berichtigt das beim Abholen mit der genauen Laufzeit.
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

// ------------------------------------------------------------------ Schnittstelle für FloraSpec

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

// Für /diagnose: Speicher, Plan und Verbund
int pufferDiagnoseJson(char *p, size_t n) {
  const char *typ = "";
  if (speicher == &SD_MMC) {
    switch (SD_MMC.cardType()) {
      case CARD_MMC: typ = "MMC"; break;
      case CARD_SD: typ = "SDSC"; break;
      case CARD_SDHC: typ = "SDHC/SDXC"; break;
      default: typ = "?"; break;
    }
  }
  int m = snprintf(p, n,
                  "\"speicher\":\"%s\",\"sd_typ\":\"%s\",\"speicher_gesamt\":%llu,\"speicher_frei\":%llu,\"voll\":%d,"
                  "\"plan_an\":%d,\"immer\":%d,\"intervall\":%lu,\"selbst\":%d,\"fotos_seit_start\":%lu,\"zeit_q\":\"%c\","
                  "\"verbund\":%d,\"v_gesendet\":%lu,\"v_fehler\":%lu,\"v_empfangen\":%lu,\"vsel\":%d,\"v_offen\":%lu,",
                  speicherArt, typ, (unsigned long long)gesamtBytes(), (unsigned long long)freiBytes(), voll ? 1 : 0,
                  plan.an ? 1 : 0, plan.immer ? 1 : 0, (unsigned long)plan.intervall, selbst ? 1 : 0,
                  (unsigned long)fotosSeitStart, zeitQ, verbund.rolle, (unsigned long)vGesendet, (unsigned long)vFehler,
                  (unsigned long)vEmpfangen, verbund.sel ? 1 : 0,
                  (unsigned long)(seq > vNach && verbund.sel && verbund.rolle == 2 ? seq - vNach : 0));
  if (m < 0 || (size_t)m >= n) return m;
  return m + zentraleDiagnoseJson(p + m, n - m);
}

// Plan-Werte übernehmen – von FloraSpec (/puffer/plan) oder vom Server des Verbunds (/verbund/plan). Uhr und
// Verbund-Schlüssel gehören nicht dazu. vsel (selbstständiger Verbund) nur, wenn die Kamera Mitglied ist.
static void planWerte(const char *q) {
  long v;
  if (zahl(q, "tz", &v) && v >= -14 * 3600 && v <= 14 * 3600) plan.tz = v;
  if (zahl(q, "an", &v)) plan.an = v != 0;
  if (zahl(q, "beh", &v)) plan.behalten = v != 0;
  if (zahl(q, "immer", &v)) plan.immer = v != 0;
  if (zahl(q, "iv", &v) && v >= 1 && v <= 1440) plan.intervall = v;
  if (zahl(q, "warten", &v) && v >= 5 && v <= 2880) plan.warten = v;
  if (zahl(q, "fs", &v) && v >= 0 && v < FRAMESIZE_INVALID) plan.framesize = v;
  if (zahl(q, "dvon", &v) && v >= -1 && v < 1440) plan.dunkelVon = v;
  if (zahl(q, "dbis", &v) && v >= -1 && v < 1440) plan.dunkelBis = v;
  if (zahl(q, "vsel", &v)) verbund.sel = v != 0;
}

bool pufferPlanAnwenden(const char *plan) {
  if (strlen(plan) > 400) return false;
  planWerte(plan);
  planSpeichern();
  return true;
}

// /puffer/plan?zeit=<Unix>&tz=<s>&an=0|1&iv=<min>&warten=<min>&fs=<framesize>&dvon=<min>&dbis=<min>&beh=0|1
//   &immer=0|1&vrol=…&vhost=…&vfp=…&vkey=…&vsel=0|1
static esp_err_t plan_handler(httpd_req_t *req) {
  if (!floraspecErlaubt(req)) return ESP_OK;
  char q[480];
  if (httpd_req_get_url_query_str(req, q, sizeof(q)) != ESP_OK) q[0] = 0;
  long v;
  if (zahl(q, "zeit", &v) && v > 1700000000L) {
    uhrStellen((uint32_t)v);
    zeitQ = 'p';
  }
  planWerte(q);
  verbundPlan(q);
  planSpeichern();
  pufferZeitSichern();
  char json[900];
  json[0] = '{';
  int n = zustandJson(json + 1, sizeof(json) - 3);
  n += snprintf(json + 1 + n, sizeof(json) - 3 - n,
                ",\"verbund\":%d,\"v_gesendet\":%lu,\"v_fehler\":%lu,\"v_empfangen\":%lu,\"v_letzter_fehler\":\"%s\","
                "\"vsel\":%d,\"v_offen\":%lu,\"v_server_ok_s\":%ld,\"v_plan_s\":%ld",
                verbund.rolle, (unsigned long)vGesendet, (unsigned long)vFehler, (unsigned long)vEmpfangen, vLetzterFehler,
                verbund.sel ? 1 : 0, (unsigned long)(seq > vNach && verbund.sel ? seq - vNach : 0),
                vServerOk ? (long)(uptimeS() - vServerOk) : -1L, vPlanZeit ? (long)(uptimeS() - vPlanZeit) : -1L);
  strcpy(json + 1 + n, "}");
  return json_senden(req, json);
}

// /puffer/liste?ab=<Nr>&max=<n>: gespeicherte Fotos ab Nummer ab, älteste zuerst, höchstens LISTE_MAX
static esp_err_t liste_handler(httpd_req_t *req) {
  if (!erlaubt(req, "fotos")) return ESP_OK;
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

// /puffer/messwerte?ab=<Unix-Zeit>: gespeicherte Messwerte (CSV, siehe messwertSpeichern) mit Zeit > ab, älteste
// zuerst, höchstens MESS_ZEILEN_MAX Zeilen; Zeilen ohne bekannte Uhrzeit (t = 0) fehlen. Kopfzeile X-FloraSpec-Mehr: 1,
// wenn noch mehr da ist (dann mit ab = Zeit der letzten Zeile weiter).
static esp_err_t messwerte_handler(httpd_req_t *req) {
  if (!erlaubt(req, "fotos")) return ESP_OK;
  char q[48];
  long ab = 0;
  if (httpd_req_get_url_query_str(req, q, sizeof(q)) == ESP_OK) zahl(q, "ab", &ab);
  String aus;
  aus.reserve(MESS_ZEILEN_MAX * 48);
  int zeilen = 0;
  bool mehr = false;
  if (speicher) {
    xSemaphoreTake(dateiSperre, portMAX_DELAY);
    const char *dateien[] = {MESS_ALT, MESS_DATEI};
    for (const char *d : dateien) {
      File f = speicher->open(d, "r");
      if (!f) continue;
      while (f.available()) {
        String z = f.readStringUntil('\n');
        uint32_t t = strtoul(z.c_str(), nullptr, 10);
        if (!t || (long)t <= ab || z.length() < 8 || z.length() > 398) continue;
        if (zeilen >= MESS_ZEILEN_MAX) {
          mehr = true;
          break;
        }
        aus += z;
        aus += '\n';
        zeilen++;
      }
      f.close();
      if (mehr) break;
    }
    xSemaphoreGive(dateiSperre);
  }
  httpd_resp_set_type(req, "text/csv");
  httpd_resp_set_hdr(req, "X-FloraSpec-Mehr", mehr ? "1" : "0");
  return httpd_resp_send(req, aus.c_str(), aus.length());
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
  if (!erlaubt(req, "fotos")) return ESP_OK;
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
  httpd_resp_set_hdr(req, "X-FloraSpec-Groesse", laenge);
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
  if (!erlaubt(req, "kameras")) return ESP_OK;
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
  if (!erlaubt(req, "kameras")) return ESP_OK;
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

// ------------------------------------------------------------------ Kamera-Verbund (floraspec-8)
// Eine Kamera mit SD-Karte ist „Server“: Sie nimmt Fotos der anderen Kameras an (POST /verbund/foto, nur mit dem
// Verbund-Schlüssel) und legt sie in /floraspec/v ab. Die anderen schicken ihre Notfall-Fotos (FloraSpec meldet sich
// nicht) dorthin – über HTTPS, beide Seiten weisen sich mit dem Verbund-Schlüssel aus (HMAC, Einmal-Zahl). Klappt das nicht, speichern sie selbst (wie ohne Verbund). Ohne genaue Uhrzeit holen sie sich
// die Zeit beim Server. Ist FloraSpec wieder da, holt es die gesammelten Fotos dort ab (/verbund/liste, /foto, /loeschen)
// und ordnet sie der richtigen Kamera zu. Alles über WLAN (Bluetooth wäre für Fotos zu langsam).
// Plan-Werte: vrol=0|1|2, vhost=<Name der Server-Kamera>, vfp=<SHA-256 ihres Zertifikats>, vkey=<Schlüssel>
// Ausweis per HMAC mit Einmal-Zahl (GET /verbund/hallo, dann POST /verbund/foto) – siehe hmacHex.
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
  if (!zahl(q, "vrol", &v) || v < 0 || v > 2) return;     // ältere FloraSpec-Version: Verbund nicht anfassen
  if (v == 1 && speicher != &SD_MMC) v = 0;                // Server nur mit SD-Karte
  verbund.rolle = v;
  if (httpd_query_key_value(q, "vhost", text, sizeof(text)) == ESP_OK && zeichenGueltig(text, ".-:", 0, 63))
    strcpy(verbund.host, text);
  if (httpd_query_key_value(q, "vfp", text, sizeof(text)) == ESP_OK && zeichenGueltig(text, "", 0, 64))
    strcpy(verbund.fp, text);
  if (httpd_query_key_value(q, "vkey", text, sizeof(text)) == ESP_OK && zeichenGueltig(text, "", 0, 64))
    strcpy(verbund.schluessel, text);
  if (verbund.rolle == 2 && (strlen(verbund.fp) != 64 || strlen(verbund.schluessel) < 32 || !verbund.host[0]))
    verbund.rolle = 0;
  if (verbund.rolle == 2) vPlanJetzt = true;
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
  diagFehler("verbund", text);
}

// Ausweis im Verbund: HMAC-SHA256 mit dem Verbund-Schlüssel (der Schlüssel selbst geht nie über die Leitung).
// Jede Kamera beweist so, dass sie den Schlüssel kennt – ein falscher Server kann weder die Uhr verstellen noch
// einen Empfang vortäuschen (dann behält die Kamera das Foto), ein Fremder kann dem Server nichts unterschieben.
static void hmacHex(const char *text, char *aus) {
  uint8_t k[64] = {0}, h[32], ipad[64], opad[64];
  size_t kl = strlen(verbund.schluessel);
  memcpy(k, verbund.schluessel, kl > 64 ? 64 : kl);
  for (int i = 0; i < 64; i++) ipad[i] = k[i] ^ 0x36, opad[i] = k[i] ^ 0x5c;
  SHA256Builder a;
  a.begin();
  a.add(ipad, 64);
  a.add((const uint8_t *)text, strlen(text));
  a.calculate();
  a.getBytes(h);
  SHA256Builder b;
  b.begin();
  b.add(opad, 64);
  b.add(h, 32);
  b.calculate();
  b.getChars(aus);
  for (int i = 0; aus[i]; i++) aus[i] = tolower((unsigned char)aus[i]);
}

static bool gleichZeitkonstant(const char *a, const char *b) {
  size_t n = strlen(b);
  unsigned char d = strlen(a) != n;
  for (size_t i = 0; i < n; i++) d |= (unsigned char)(a[i] ^ b[i]);
  return !d && n;
}

static void zufallHex(char *aus, int bytes) {
  for (int i = 0; i < bytes; i++) sprintf(aus + 2 * i, "%02x", (unsigned)(esp_random() & 0xFF));
}

void verbundHmac(const char *text, char *aus) { hmacHex(text, aus); }
bool verbundGleich(const char *a, const char *b) { return gleichZeitkonstant(a, b); }
bool verbundNameGueltig(const char *k) { return zeichenGueltig(k, "-", 1, 32); }

bool verbundNonceEinloesen(const char *s) {       // höchstens 2 Min. alt, nur einmal gültig
  bool bekannt = false;
  for (auto &n : vNonces)
    if (n.n[0] && gleichZeitkonstant(s, n.n) && uptimeS() - n.u <= 120) {
      bekannt = true;
      n.n[0] = 0;
    }
  return bekannt;
}

static bool jsonText(const String &j, const char *feld, char *aus, size_t platz) {
  String such = String("\"") + feld + "\":\"";
  int a = j.indexOf(such);
  if (a < 0) return false;
  a += such.length();
  int e = j.indexOf('"', a);
  if (e < 0 || (size_t)(e - a) >= platz) return false;
  strncpy(aus, j.c_str() + a, e - a);
  aus[e - a] = 0;
  return true;
}

static uint32_t jsonZahl(const String &j, const char *feld) {
  String such = String("\"") + feld + "\":";
  int a = j.indexOf(such);
  return a < 0 ? 0 : strtoul(j.c_str() + a + such.length(), nullptr, 10);
}

// Verbindung zur Server-Kamera (HTTPS). Liefert die Bibliothek das Zertifikat, muss es den Fingerabdruck haben.
static bool verbundVerbinden(NetworkClientSecure &c) {
  static IPAddress ip;
  static uint32_t ipZeit = 0;
  c.setInsecure();                               // keine CA – ausgewiesen wird per HMAC (s. o.)
  c.setTimeout(20000);                           // Millisekunden (Kern 3.x/4.x)
  char host[64];
  strcpy(host, verbund.host);
  uint16_t port = 443;
  char *doppelpunkt = strchr(host, ':');
  if (doppelpunkt) {
    port = atoi(doppelpunkt + 1);
    *doppelpunkt = 0;
  }
  const char *punkt = strstr(host, ".local");
  if (punkt && punkt[6] == 0) {                  // mDNS-Namen selbst auflösen (5 Min. merken)
    if (!ipZeit || uptimeS() - ipZeit > 300 || ip == IPAddress()) {
      char kurz[64];
      strncpy(kurz, host, punkt - host);
      kurz[punkt - host] = 0;
      ip = MDNS.queryHost(kurz, 3000);
      ipZeit = uptimeS();
    }
    if (ip == IPAddress()) {
      vFehlerMerken("Server-Kamera nicht gefunden");
      return false;
    }
    if (!c.connect(ip, port)) {
      ipZeit = 0;
      vFehlerMerken("Server-Kamera nicht erreichbar");
      return false;
    }
  } else if (!c.connect(host, port)) {
    vFehlerMerken("Server-Kamera nicht erreichbar");
    return false;
  }
  if (c.getPeerCertificate() && strlen(verbund.fp) == 64 && !c.verify(verbund.fp, nullptr)) {
    c.stop();
    vFehlerMerken("falsches Zertifikat");
    return false;
  }
  return true;
}

// Antwort lesen: Statuszeile, Kopf (Content-Length), Inhalt – ohne auf das Schließen der Verbindung zu warten (der
// Webserver der Kamera lässt sie offen; readString() hinge sonst bis zur Zeitgrenze und hielte so lange TLS-Speicher)
static void antwortHolen(NetworkClientSecure &c, String &status, String &rest) {
  status = c.readStringUntil('\n');
  int laenge = -1;
  for (int i = 0; i < 40; i++) {
    String z = c.readStringUntil('\n');
    z.trim();
    if (!z.length()) break;
    if (z.length() > 15 && z.substring(0, 15).equalsIgnoreCase("content-length:")) laenge = z.substring(15).toInt();
  }
  rest = "";
  if (laenge >= 0 && laenge <= 4096) {
    rest.reserve(laenge);
    unsigned long start = millis();
    while ((int)rest.length() < laenge && millis() - start < 10000) {
      int b = c.read();
      if (b < 0) {
        if (!c.connected()) break;
        delay(5);
        continue;
      }
      rest += (char)b;
    }
  } else {
    rest = c.readString();
  }
  c.stop();
}

// Antwort lesen: true bei „200“, Inhalt (JSON) in rest
static bool verbundAntwort(NetworkClientSecure &c, String &rest) {
  String status;
  antwortHolen(c, status, rest);
  bool ok = status.startsWith("HTTP/1.1 200");
  if (!ok) {
    status.trim();
    vFehlerMerken(status.length() ? status.c_str() : "keine Antwort");
  }
  return ok;
}

// „Hallo“: Einmal-Zahl s vom Server holen, seine Antwort prüfen, Uhrzeit übernehmen
static bool verbundHallo(char *s, size_t platz) {
  NetworkClientSecure c;
  if (!verbundVerbinden(c)) return false;
  char nonce[33], text[200], soll[65], beweis[65], q[4];
  zufallHex(nonce, 16);
  c.printf("GET /verbund/hallo?c=%s HTTP/1.1\r\nHost: %s\r\nConnection: close\r\n\r\n", nonce, verbund.host);
  String rest;
  if (!verbundAntwort(c, rest)) return false;
  uint32_t zeit = jsonZahl(rest, "zeit");
  if (!jsonText(rest, "s", s, platz) || !jsonText(rest, "q", q, sizeof(q)) || !jsonText(rest, "beweis", beweis, sizeof(beweis))) {
    vFehlerMerken("Antwort unvollständig");
    return false;
  }
  snprintf(text, sizeof(text), "S|%s|%s|%lu|%s", nonce, s, (unsigned long)zeit, q);
  hmacHex(text, soll);
  if (!gleichZeitkonstant(beweis, soll)) {
    vFehlerMerken("Server weist sich nicht aus");
    return false;
  }
  uhrVomServer(zeit, q[0]);
  return true;
}

// frisch: gerade aufgenommen – dann darf der Server seine genaue Uhrzeit eintragen, falls die eigene ungenau ist
static bool verbundSenden(const uint8_t *kopf, const uint8_t *bild, size_t laenge, bool frisch) {
  char s[40], pruef[65], h[65], text[200];
  SHA256Builder sha;
  sha.begin();
  sha.add(kopf, PUFFER_EXIF_LAENGE);
  sha.add(bild, laenge);
  sha.calculate();
  sha.getChars(pruef);
  for (int i = 0; pruef[i]; i++) pruef[i] = tolower((unsigned char)pruef[i]);
  if (!verbundHallo(s, sizeof(s))) return false;
  snprintf(text, sizeof(text), "C|%s|%s|%s|%d", s, konfig.name, pruef, frisch ? 1 : 0);
  hmacHex(text, h);
  // ab floraspec-16: Ausweis schon VOR dem Inhalt (a = HMAC über Einmal-Zahl, Name, Länge) – der Server schafft erst
  // dann Platz auf seiner SD, wenn er weiß, dass das Foto von einem Mitglied kommt
  char a[65];
  snprintf(text, sizeof(text), "A|%s|%s|%u", s, konfig.name, (unsigned)(PUFFER_EXIF_LAENGE + laenge));
  hmacHex(text, a);
  NetworkClientSecure c;
  if (!verbundVerbinden(c)) return false;
  c.printf("POST /verbund/foto?k=%s&s=%s&h=%s&a=%s&frisch=%d&fw=%s HTTP/1.1\r\nHost: %s\r\nContent-Type: image/jpeg\r\n"
           "Content-Length: %u\r\nConnection: close\r\n\r\n",
           konfig.name, s, h, a, frisch ? 1 : 0, floraspecFirmware, verbund.host, (unsigned)(PUFFER_EXIF_LAENGE + laenge));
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
  String rest;
  if (!verbundAntwort(c, rest)) return false;
  char beweis[65], soll[65];
  snprintf(text, sizeof(text), "OK|%s|%s", s, pruef);
  hmacHex(text, soll);
  if (!jsonText(rest, "beweis", beweis, sizeof(beweis)) || !gleichZeitkonstant(beweis, soll)) {
    vFehlerMerken("Empfang nicht bestätigt");
    return false;                                // dann lieber selbst speichern
  }
  vGesendet++;
  return true;
}

static void verbundZeitHolen() {
  char s[40];
  verbundHallo(s, sizeof(s));
}

// Plan beim Server holen (floraspec-11): GET /verbund/plan?k=<Name>&s=<Einmal-Zahl>&h=HMAC("G|s|k|fw")&fw=<Firmware>.
// Antwort {"plan":"an=1&iv=30…","beweis":HMAC("P|s|k|plan")}. Leerer Plan = der Server hat keinen (dann bleibt der
// eigene). Zählt beim Server zugleich als Lebenszeichen. 404 = älterer Server ohne Plan-Verteilung.
static bool verbundPlanHolen() {
  char s[40], text[560], h[65];
  if (!verbundHallo(s, sizeof(s))) return false;
  snprintf(text, sizeof(text), "G|%s|%s|%s", s, konfig.name, floraspecFirmware);
  hmacHex(text, h);
  NetworkClientSecure c;
  if (!verbundVerbinden(c)) return false;
  c.printf("GET /verbund/plan?k=%s&s=%s&h=%s&fw=%s HTTP/1.1\r\nHost: %s\r\nConnection: close\r\n\r\n", konfig.name, s,
           h, floraspecFirmware, verbund.host);
  String status, rest;
  antwortHolen(c, status, rest);
  if (status.startsWith("HTTP/1.1 404")) return false;        // alter Server: kein Fehler
  if (!status.startsWith("HTTP/1.1 200")) {
    status.trim();
    vFehlerMerken(status.length() ? status.c_str() : "keine Antwort");
    return false;
  }
  char neu[420], beweis[65], soll[65];
  if (!jsonText(rest, "plan", neu, sizeof(neu)) || !jsonText(rest, "beweis", beweis, sizeof(beweis))) {
    vFehlerMerken("Plan unvollständig");
    return false;
  }
  snprintf(text, sizeof(text), "P|%s|%s|%s", s, konfig.name, neu);
  hmacHex(text, soll);
  if (!gleichZeitkonstant(beweis, soll)) {
    vFehlerMerken("Plan nicht vom Server");
    return false;
  }
  if (neu[0] && prefs.getString("vplan", "") != neu) {      // nur bei Änderung in den Flash schreiben
    pufferPlanAnwenden(neu);
    prefs.putString("vplan", neu);
    Serial.printf("Verbund: neuer Plan vom Server: %s\n", neu);
  }
  return true;
}

// --- Server-Seite
esp_err_t verbundAbweisen(httpd_req_t *req, const char *grund) {
  vTaskDelay(700 / portTICK_PERIOD_MS);          // Durchprobieren wird langsam
  httpd_resp_set_status(req, "401 Unauthorized");
  httpd_resp_send(req, grund, HTTPD_RESP_USE_STRLEN);
  return ESP_OK;
}

esp_err_t jsonSenden(httpd_req_t *req, const char *json) { return json_senden(req, json); }

// Server-Kamera fast voll: älteste Fotos löschen (gesammelte V… und eigene F…), bis wieder Platz für ein Foto plus
// 5 % der Karte frei ist. Im selbstständigen Verbund ist die SD-Karte ein rollendes Archiv – FloraSpec und App holen
// ab, ohne zu löschen (sonst fehlten die Fotos dem jeweils anderen).
static void serverPlatzSchaffen(size_t brauche) {
  if (speicher != &SD_MMC || !verbund.sel) return;       // sonst holt FloraSpec ab und löscht selbst
  uint64_t ziel = RESERVE_SD + brauche + 600 * 1024 + gesamtBytes() / 20;
  for (int runde = 0; runde < 50 && freiBytes() < ziel; runde++) {
    // Ein Durchgang über die Karte sammelt die 40 ältesten Fotos (nach Änderungszeit), dann werden sie gelöscht
    struct Alt { uint32_t t; char p[64]; };
    std::vector<Alt> alt;
    xSemaphoreTake(dateiSperre, portMAX_DELAY);
    const char *ordner[] = {ORDNER, ORDNER "/v"};
    for (const char *o : ordner) {
      File d = speicher->open(o);
      for (File f = d ? d.openNextFile() : File(); f; f = d.openNextFile()) {
        const char *n = strrchr(f.name(), '/') ? strrchr(f.name(), '/') + 1 : f.name();
        if (!f.isDirectory() && (nameGueltig(n) || vNameGueltig(n))) {
          Alt a;
          a.t = (uint32_t)f.getLastWrite();
          snprintf(a.p, sizeof(a.p), "%s/%s", o, n);
          if (alt.size() < 40 || a.t < alt.back().t) {
            auto pos = std::upper_bound(alt.begin(), alt.end(), a, [](const Alt &x, const Alt &y) { return x.t < y.t; });
            alt.insert(pos, a);
            if (alt.size() > 40) alt.pop_back();
          }
        }
        f.close();
      }
      if (d) d.close();
    }
    int weg = 0;
    for (auto &a : alt) {
      if (freiBytes() >= ziel) break;
      weg += speicher->remove(a.p) ? 1 : 0;
    }
    xSemaphoreGive(dateiSperre);
    if (!weg) break;
    Serial.printf("Server-Kamera fast voll – %d älteste Fotos gelöscht\n", weg);
  }
}

// GET /verbund/hallo?c=<Einmal-Zahl der Kamera> – Einmal-Zahl s für das nächste Foto, Uhrzeit, Beweis des Servers
static esp_err_t vhallo_handler(httpd_req_t *req) {
  char q[96], c[40];
  if (verbund.rolle != 1 || strlen(verbund.schluessel) < 32) return httpd_resp_send_404(req);
  if (httpd_req_get_url_query_str(req, q, sizeof(q)) != ESP_OK || httpd_query_key_value(q, "c", c, sizeof(c)) != ESP_OK
      || !zeichenGueltig(c, "", 16, 32))
    return httpd_resp_send_404(req);
  auto &n = vNonces[vNonceNr++ % 8];
  zufallHex(n.n, 16);
  n.u = uptimeS();
  char text[200], beweis[65], json[256];
  uint32_t zeit = jetzt();
  snprintf(text, sizeof(text), "S|%s|%s|%lu|%c", c, n.n, (unsigned long)zeit, zeitQ);
  hmacHex(text, beweis);
  snprintf(json, sizeof(json), "{\"ok\":1,\"s\":\"%s\",\"zeit\":%lu,\"q\":\"%c\",\"beweis\":\"%s\"}", n.n,
           (unsigned long)zeit, zeitQ, beweis);
  return json_senden(req, json);
}

// POST /verbund/foto?k=<Name>&s=<Einmal-Zahl>&h=<HMAC über s, Name, SHA-256 des Fotos>&a=<HMAC über s, Name, Länge>
// – Foto einer anderen Kamera. a wird geprüft, bevor irgendetwas auf die SD geschrieben oder Platz geschaffen wird
// (vorher konnte jeder im Netz mit einer Einmal-Zahl und großem Inhalt alte Archivfotos löschen lassen).
static esp_err_t vannehmen_handler(httpd_req_t *req) {
  char q[300], k[33], s[40], h[70], a[70];
  if (verbund.rolle != 1 || strlen(verbund.schluessel) < 32) return httpd_resp_send_404(req);
  if (httpd_req_get_url_query_str(req, q, sizeof(q)) != ESP_OK || httpd_query_key_value(q, "k", k, sizeof(k)) != ESP_OK
      || httpd_query_key_value(q, "s", s, sizeof(s)) != ESP_OK || httpd_query_key_value(q, "h", h, sizeof(h)) != ESP_OK
      || !zeichenGueltig(k, "-", 1, 32))
    return httpd_resp_send_404(req);
  if (!verbundNonceEinloesen(s)) return verbundAbweisen(req, "Einmal-Zahl unbekannt");
  {
    char text[120], soll[65];
    snprintf(text, sizeof(text), "A|%s|%s|%u", s, k, (unsigned)req->content_len);
    hmacHex(text, soll);
    if (httpd_query_key_value(q, "a", a, sizeof(a)) != ESP_OK)
      return verbundAbweisen(req, "Firmware des Mitglieds zu alt (ab floraspec-16)");
    if (!gleichZeitkonstant(a, soll)) return verbundAbweisen(req, "Schluessel falsch");
  }
  // ab floraspec-11 schickt die Kamera mit, ob das Foto gerade entstanden ist (steckt mit im HMAC); ältere: immer frisch
  char fr[4] = "", fw[20] = "";
  bool neuesFormat = httpd_query_key_value(q, "frisch", fr, sizeof(fr)) == ESP_OK;
  bool frisch = !neuesFormat || !strcmp(fr, "1");
  if (httpd_query_key_value(q, "fw", fw, sizeof(fw)) != ESP_OK || !zeichenGueltig(fw, "-.", 1, 19)) fw[0] = 0;
  size_t gesamt = req->content_len;
  if (gesamt < PUFFER_EXIF_LAENGE + 100 || gesamt > 6 * 1024 * 1024) {
    httpd_resp_set_status(req, "400 Bad Request");
    return httpd_resp_send(req, "Groesse passt nicht", HTTPD_RESP_USE_STRLEN);
  }
  if (speicher == &SD_MMC && freiBytes() < RESERVE_SD + gesamt + 600 * 1024) serverPlatzSchaffen(gesamt);
  if (speicher != &SD_MMC || freiBytes() < RESERVE_SD + gesamt + 600 * 1024) {
    httpd_resp_set_status(req, "507 Insufficient Storage");
    return httpd_resp_send(req, "Server-Kamera voll", HTTPD_RESP_USE_STRLEN);
  }
  uint8_t *puffer = (uint8_t *)malloc(4096);
  if (!puffer) return httpd_resp_send_500(req);
  size_t gelesen = 0;
  while (gelesen < PUFFER_EXIF_LAENGE) {
    int n = httpEmpfangen(req, (char *)puffer + gelesen, PUFFER_EXIF_LAENGE - gelesen);
    if (n <= 0) { free(puffer); return httpd_resp_send_500(req); }
    gelesen += n;
  }
  SHA256Builder sha;
  sha.begin();
  sha.add(puffer, PUFFER_EXIF_LAENGE);           // geprüft wird, was die Kamera geschickt hat
  uint32_t b, u, t;
  char zq;
  if (!puffer_exif_lesen(puffer, PUFFER_EXIF_LAENGE, &b, &u, &t, &zq)) {
    free(puffer);
    httpd_resp_set_status(req, "400 Bad Request");
    return httpd_resp_send(req, "kein FloraSpec-Foto", HTTPD_RESP_USE_STRLEN);
  }
  // Hat die sendende Kamera keine genaue Zeit, gilt die des Servers (wenn das Foto gerade entstanden ist)
  if (frisch && zq != 'p' && zeitQ == 'p') puffer_exif_zeit(puffer, b, u, jetzt(), 'p', plan.tz);
  char pfad[64], tmp[40];
  snprintf(pfad, sizeof(pfad), ORDNER "/v/V%08lu-%s.jpg", (unsigned long)vSeq, k);
  snprintf(tmp, sizeof(tmp), ORDNER "/v/neu.tmp");
  bool ok = false;
  xSemaphoreTake(dateiSperre, portMAX_DELAY);
  File f = speicher->open(tmp, "w");
  if (f) {
    ok = f.write(puffer, PUFFER_EXIF_LAENGE) == PUFFER_EXIF_LAENGE;
    while (ok && gelesen < gesamt) {
      int n = httpEmpfangen(req, (char *)puffer, gesamt - gelesen < 4096 ? gesamt - gelesen : 4096);
      ok = n > 0 && f.write(puffer, n) == (size_t)n;
      if (ok) sha.add(puffer, n);
      gelesen += n > 0 ? n : 0;
    }
    f.close();
  }
  free(puffer);
  char pruef[65], text[200], soll[65];
  sha.calculate();
  sha.getChars(pruef);
  for (int i = 0; pruef[i]; i++) pruef[i] = tolower((unsigned char)pruef[i]);
  if (neuesFormat) snprintf(text, sizeof(text), "C|%s|%s|%s|%d", s, k, pruef, frisch ? 1 : 0);
  else snprintf(text, sizeof(text), "C|%s|%s|%s", s, k, pruef);
  hmacHex(text, soll);
  bool echt = gleichZeitkonstant(h, soll);
  ok = ok && echt && speicher->rename(tmp, pfad);
  if (!ok) speicher->remove(tmp);
  xSemaphoreGive(dateiSperre);
  if (!echt) return verbundAbweisen(req, "Pruefsumme/Schluessel falsch");
  if (!ok) return httpd_resp_send_500(req);
  vSeq++;
  vEmpfangen++;
  zentraleGesehen(k, 1, fw);
  Serial.printf("Verbund: Foto von %s angenommen (%s)\n", k, pfad);
  char beweis[65], json[160];
  snprintf(text, sizeof(text), "OK|%s|%s", s, pruef);
  hmacHex(text, beweis);
  snprintf(json, sizeof(json), "{\"ok\":1,\"beweis\":\"%s\"}", beweis);
  return json_senden(req, json);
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

// GET /verbund/liste[?ab=<Nr>] – für FloraSpec und die App: gesammelte Fotos (älteste zuerst, höchstens LISTE_MAX).
// Mit ab nur Fotos ab dieser Nummer (selbstständiger Verbund: Abholer merken sich die Nummer, statt zu löschen).
static esp_err_t vliste_handler(httpd_req_t *req) {
  if (!erlaubt(req, "fotos")) return ESP_OK;
  char aq[48];
  long ab = 0;
  if (httpd_req_get_url_query_str(req, aq, sizeof(aq)) == ESP_OK) zahl(aq, "ab", &ab);
  std::vector<String> namen;
  if (speicher == &SD_MMC) {
    xSemaphoreTake(dateiSperre, portMAX_DELAY);
    File d = speicher->open(ORDNER "/v");
    for (File f = d ? d.openNextFile() : File(); f; f = d.openNextFile()) {
      const char *n = strrchr(f.name(), '/') ? strrchr(f.name(), '/') + 1 : f.name();
      if (vNameGueltig(n) && strtoul(n + 1, nullptr, 10) >= (unsigned long)ab) namen.push_back(n);
      f.close();
    }
    if (d) d.close();
    xSemaphoreGive(dateiSperre);
  }
  std::sort(namen.begin(), namen.end());
  size_t anzahl = namen.size();
  if (namen.size() > LISTE_MAX) namen.resize(LISTE_MAX);
  char teil[260];
  snprintf(teil, sizeof(teil), "{\"verbund\":%d,\"anzahl\":%u,\"empfangen\":%lu,\"naechste_nr\":%lu,\"id\":\"%s\",\"vsel\":%d,"
           "\"fotos\":[", verbund.rolle, (unsigned)anzahl, (unsigned long)vEmpfangen, (unsigned long)vSeq, speicherId,
           verbund.sel ? 1 : 0);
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

// GET /verbund/foto?n=… – für FloraSpec und die App
static esp_err_t vfoto_handler(httpd_req_t *req) {
  if (!erlaubt(req, "fotos")) return ESP_OK;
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

// GET /verbund/loeschen?n=… – nach dem Abholen (nicht im selbstständigen Verbund, dort bleibt die Karte Archiv)
static esp_err_t vloeschen_handler(httpd_req_t *req) {
  if (!erlaubt(req, "kameras")) return ESP_OK;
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
    {.uri = "/puffer/messwerte", .method = HTTP_GET, .handler = messwerte_handler, .user_ctx = NULL},
    {.uri = "/verbund/hallo", .method = HTTP_GET, .handler = vhallo_handler, .user_ctx = NULL},
    {.uri = "/verbund/foto", .method = HTTP_POST, .handler = vannehmen_handler, .user_ctx = NULL},
    {.uri = "/verbund/liste", .method = HTTP_GET, .handler = vliste_handler, .user_ctx = NULL},
    {.uri = "/verbund/foto", .method = HTTP_GET, .handler = vfoto_handler, .user_ctx = NULL},
    {.uri = "/verbund/loeschen", .method = HTTP_GET, .handler = vloeschen_handler, .user_ctx = NULL},
  };
  for (auto &u : uris) httpd_register_uri_handler(server, &u);
}
