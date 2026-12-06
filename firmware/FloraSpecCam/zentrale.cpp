// Zentrale des selbstständigen Verbunds (floraspec-11) – läuft nur auf der Server-Kamera (Kamera mit SD-Karte, Rolle 1).
//
//   - Pläne: je Mitglied ein Aufnahmeplan auf der SD-Karte (/floraspec/verbund/p-<Name>.txt). FloraSpec oder die App
//     schreiben ihn (POST /verbund/mitglied), die Mitglieder holen ihn alle 10 Minuten ab (GET /verbund/plan,
//     HMAC wie beim Foto senden). Das Abholen ist zugleich ihr Lebenszeichen.
//   - Mitglieder: Kameras und Sensor-ESPs, die sich mit dem Verbund-Schlüssel ausgewiesen haben
//     (/floraspec/verbund/mitglieder.txt). GET /verbund/mitglieder zeigt sie mit „zuletzt gesehen“ und letzten Messwerten.
//   - Messwerte: Sensor-ESPs (oder Kameras mit Sensor) schicken POST /verbund/messwert (HMAC), der Server hängt sie an
//     /floraspec/verbund/w-<Name>.csv an (Zeit, Güte der Zeit, Werte). GET /verbund/werte liefert die Datei stückweise.
//   - Warnungen ohne Handy und PC: Mitglied meldet sich nicht, SD-Karte fast voll, Messwert außerhalb der Grenzen –
//     direkt von der Kamera per Telegram und/oder ntfy (HTTPS, Zertifikate per Mozilla-Liste geprüft). Standard: aus.
//     Zugangsdaten (Bot-Token, ntfy-Adresse) liegen im internen Flash (NVS), nicht auf der herausnehmbaren SD-Karte.
#include "verbund_intern.h"
#include "diagnose.h"
#include "konfig.h"
#include <Preferences.h>
#include <SD_MMC.h>
#include <WiFi.h>
#include <NetworkClientSecure.h>
#include "SHA2Builder.h"
#include "freertos/FreeRTOS.h"
#include "freertos/semphr.h"

extern const char *floraspecFirmware;

#define MITGLIEDER_MAX 16
#define WERTE_MAX 240                 // Länge eines Messwert-Datensatzes (z. B. „temp=21.5&rlf=55&co2=800“)
#define WERTE_DATEI_MAX (512UL * 1024)
#define WERTE_STUECK 16384
#define GRENZEN_MAX 12

struct Mitglied {
  char k[33];
  uint8_t typ;                        // 1 = Kamera, 2 = Sensor
  uint32_t zuletzt;                   // uptime (s) des letzten Lebenszeichens, 0 = seit dem Start nicht gesehen
  char fw[20];
  char werte[WERTE_MAX + 1];
  uint32_t werteZeit;                 // Unix-Zeit der letzten Werte (0 = unbekannt)
  bool stillGemeldet;
};
static Mitglied mitglieder[MITGLIEDER_MAX];
static int mitgliederAnzahl = 0;
static SemaphoreHandle_t zsperre = nullptr;
static bool gestartet = false;

static struct {
  bool an = false;
  char tgToken[64] = "";
  char tgChat[24] = "";
  char ntfy[128] = "";
  uint32_t stillMin = 60;
  uint32_t sdProzent = 90;
  bool englisch = false;
  char grenzen[320] = "";             // „Name:Wert:min:max;…“ – leere min/max = keine Grenze
} warn;
static bool grenzAlarm[MITGLIEDER_MAX][GRENZEN_MAX];
static bool sdGemeldet = false;
static char warteschlange[4][200];    // noch nicht verschickte Warnungen (Internet weg …)
static int wsAnzahl = 0;
static char letzterVersand[48] = "";  // für die Diagnose: ok / Fehler

// ------------------------------------------------------------------ Hilfen

// Wert aus der Anfrage holen und %-/+-Kodierung auflösen
bool urlWert(const char *q, const char *k, char *aus, size_t n) {
  char roh[1000];
  if (httpd_query_key_value(q, k, roh, sizeof(roh)) != ESP_OK) return false;
  size_t j = 0;
  for (size_t i = 0; roh[i] && j + 1 < n; i++) {
    if (roh[i] == '%' && isxdigit((unsigned char)roh[i + 1]) && isxdigit((unsigned char)roh[i + 2])) {
      char h[3] = {roh[i + 1], roh[i + 2], 0};
      aus[j++] = (char)strtol(h, nullptr, 16);
      i += 2;
    } else {
      aus[j++] = roh[i] == '+' ? ' ' : roh[i];
    }
  }
  aus[j] = 0;
  return true;
}

// Ein Stück des Inhalts empfangen. Kommt EMPFANG_VERSUCHE × recv_wait_timeout lang (Standard 5 s, zusammen 20 s)
// kein einziges Byte, gilt die Übertragung als abgebrochen. Vorher stand hier überall „bei Zeitüberschreitung weiter
// warten“ – ohne Ende: Ein Client, der eine Länge ankündigt und dann nichts schickt, hielt den Webserver (ein Task
// für alle Anfragen) für immer fest, bei /verbund/foto sogar samt der Dateisperre (auch ohne Passwort, z. B.
// /konto/koppeln oder /verbund/foto mit falschem HMAC).
#define EMPFANG_VERSUCHE 4
int httpEmpfangen(httpd_req_t *req, char *puffer, size_t n) {
  for (int versuch = 0; versuch < EMPFANG_VERSUCHE; versuch++) {
    int r = httpd_req_recv(req, puffer, n);
    if (r != HTTPD_SOCK_ERR_TIMEOUT) return r;
  }
  return HTTPD_SOCK_ERR_TIMEOUT;
}

// Inhalt einer POST-Anfrage lesen (Formular „a=1&b=2“ oder Text), höchstens n-1 Zeichen. false = zu groß/abgebrochen.
bool inhaltLesen(httpd_req_t *req, char *aus, size_t n) {
  if (req->content_len >= n) return false;
  size_t gelesen = 0;
  while (gelesen < req->content_len) {
    int r = httpEmpfangen(req, aus + gelesen, req->content_len - gelesen);
    if (r <= 0) return false;
    gelesen += r;
  }
  aus[gelesen] = 0;
  return true;
}

static bool nurZeichen(const char *t, const char *erlaubt, size_t max) {
  size_t n = strlen(t);
  if (n > max) return false;
  for (size_t i = 0; i < n; i++)
    if (!isalnum((unsigned char)t[i]) && !strchr(erlaubt, t[i])) return false;
  return true;
}

static void shaHex(const uint8_t *d, size_t n, char *aus) {
  SHA256Builder sha;
  sha.begin();
  sha.add(d, n);
  sha.calculate();
  sha.getChars(aus);
  for (int i = 0; aus[i]; i++) aus[i] = tolower((unsigned char)aus[i]);
}

static void pfad(char *aus, size_t n, const char *art, const char *k) {
  snprintf(aus, n, ZENTRALE_ORDNER "/%s-%s.%s", art, k, art[0] == 'w' ? "csv" : "txt");
}

static fs::FS &sd() { return *pufferSpeicherFs(); }

// ------------------------------------------------------------------ Mitglieder

static Mitglied *mitgliedSuchen(const char *k) {
  for (int i = 0; i < mitgliederAnzahl; i++)
    if (!strcasecmp(mitglieder[i].k, k)) return &mitglieder[i];
  return nullptr;
}

static void mitgliederSpeichern() {             // unter dateiSperre aufrufen
  File f = sd().open(ZENTRALE_ORDNER "/mitglieder.neu", "w");
  if (!f) return;
  for (int i = 0; i < mitgliederAnzahl; i++) f.printf("%s %d\n", mitglieder[i].k, mitglieder[i].typ);
  f.close();
  sd().remove(ZENTRALE_ORDNER "/mitglieder.txt");
  sd().rename(ZENTRALE_ORDNER "/mitglieder.neu", ZENTRALE_ORDNER "/mitglieder.txt");
}

static void warnungMerken(const char *text);
static const char *tx(const char *de, const char *en) { return warn.englisch ? en : de; }

void zentraleGesehen(const char *k, int typ, const char *fw) {
  if (!gestartet || !verbundNameGueltig(k)) return;
  bool neu = false, wieder = false;
  xSemaphoreTake(zsperre, portMAX_DELAY);
  Mitglied *m = mitgliedSuchen(k);
  if (!m && mitgliederAnzahl < MITGLIEDER_MAX) {
    m = &mitglieder[mitgliederAnzahl++];
    memset(m, 0, sizeof(*m));
    strncpy(m->k, k, sizeof(m->k) - 1);
    neu = true;
  }
  if (m) {
    if (m->typ != typ) neu = true;
    m->typ = typ;
    m->zuletzt = pufferUptime() ? pufferUptime() : 1;
    if (fw && fw[0]) strncpy(m->fw, fw, sizeof(m->fw) - 1);
    wieder = m->stillGemeldet;
    m->stillGemeldet = false;
  }
  xSemaphoreGive(zsperre);
  if (neu) {
    dateiSperren();
    xSemaphoreTake(zsperre, portMAX_DELAY);
    mitgliederSpeichern();
    xSemaphoreGive(zsperre);
    dateiFreigeben();
  }
  if (wieder) {
    char t[120];
    snprintf(t, sizeof(t), tx("✅ %s meldet sich wieder.", "✅ %s is back online."), k);
    warnungMerken(t);
  }
}

static void mitgliederLaden() {
  dateiSperren();
  File f = sd().open(ZENTRALE_ORDNER "/mitglieder.txt", "r");
  while (f && f.available() && mitgliederAnzahl < MITGLIEDER_MAX) {
    String z = f.readStringUntil('\n');
    int leer = z.indexOf(' ');
    if (leer < 1) continue;
    String k = z.substring(0, leer);
    if (!verbundNameGueltig(k.c_str())) continue;
    Mitglied &m = mitglieder[mitgliederAnzahl++];
    memset(&m, 0, sizeof(m));
    strncpy(m.k, k.c_str(), sizeof(m.k) - 1);
    m.typ = z.substring(leer + 1).toInt() == 2 ? 2 : 1;
  }
  if (f) f.close();
  dateiFreigeben();
}

// ------------------------------------------------------------------ Pläne

static bool planGueltig(const char *p) {         // nur Plan-Zeichen: Namen, Zahlen, = & -
  return strlen(p) <= 400 && nurZeichen(p, "=&-_", 400);
}

static void planLesen(const char *k, char *aus, size_t n) {
  char p[64];
  pfad(p, sizeof(p), "p", k);
  aus[0] = 0;
  dateiSperren();
  File f = sd().open(p, "r");
  if (f) {
    size_t l = f.readBytes(aus, n - 1);
    aus[l] = 0;
    f.close();
  }
  dateiFreigeben();
  if (!planGueltig(aus)) aus[0] = 0;
}

// GET /verbund/plan?k=<Name>&s=<Einmal-Zahl>&h=HMAC("G|s|k|fw")&fw=<Firmware> – ein Mitglied holt seinen Plan
static esp_err_t plan_holen_handler(httpd_req_t *req) {
  if (!verbundIstServer()) return httpd_resp_send_404(req);
  char q[220], k[33], s[40], h[70], fw[20], text[600], soll[65];
  if (httpd_req_get_url_query_str(req, q, sizeof(q)) != ESP_OK || httpd_query_key_value(q, "k", k, sizeof(k)) != ESP_OK
      || httpd_query_key_value(q, "s", s, sizeof(s)) != ESP_OK || httpd_query_key_value(q, "h", h, sizeof(h)) != ESP_OK
      || !verbundNameGueltig(k))
    return httpd_resp_send_404(req);
  if (httpd_query_key_value(q, "fw", fw, sizeof(fw)) != ESP_OK || !nurZeichen(fw, "-.", 19)) fw[0] = 0;
  if (!verbundNonceEinloesen(s)) return verbundAbweisen(req, "Einmal-Zahl unbekannt");
  snprintf(text, sizeof(text), "G|%s|%s|%s", s, k, fw);
  verbundHmac(text, soll);
  if (!verbundGleich(h, soll)) return verbundAbweisen(req, "Schluessel falsch");
  zentraleGesehen(k, 1, fw);
  char plan[420], beweis[65], json[600];
  planLesen(k, plan, sizeof(plan));
  snprintf(text, sizeof(text), "P|%s|%s|%s", s, k, plan);
  verbundHmac(text, beweis);
  snprintf(json, sizeof(json), "{\"ok\":1,\"plan\":\"%s\",\"beweis\":\"%s\"}", plan, beweis);
  return jsonSenden(req, json);
}

// POST /verbund/mitglied?k=<Name>, Inhalt = Plan („an=1&iv=30…“) – Plan für ein Mitglied (oder den Server selbst)
// POST /verbund/mitglied?k=<Name>&weg=1[&werte=1] – Mitglied vergessen (Plan, Eintrag; Messwerte nur mit werte=1)
static esp_err_t mitglied_handler(httpd_req_t *req) {
  char q[96], k[33], plan[420], weg[4];
  if (httpd_req_get_url_query_str(req, q, sizeof(q)) != ESP_OK || httpd_query_key_value(q, "k", k, sizeof(k)) != ESP_OK
      || !verbundNameGueltig(k)) {
    if (!erlaubt(req, "einstellungen")) return ESP_OK;
    return httpd_resp_send_404(req);
  }
  bool loeschen = httpd_query_key_value(q, "weg", weg, sizeof(weg)) == ESP_OK && !strcmp(weg, "1");
  if (!erlaubt(req, loeschen ? "kameras" : "einstellungen")) return ESP_OK;
  if (!verbundIstServer()) return httpd_resp_send_404(req);
  char p[64];
  pfad(p, sizeof(p), "p", k);
  if (loeschen) {
    xSemaphoreTake(zsperre, portMAX_DELAY);
    Mitglied *m = mitgliedSuchen(k);
    if (m) {
      int i = m - mitglieder;
      memmove(&mitglieder[i], &mitglieder[i + 1], (mitgliederAnzahl - i - 1) * sizeof(Mitglied));
      memmove(&grenzAlarm[i], &grenzAlarm[i + 1], (mitgliederAnzahl - i - 1) * sizeof(grenzAlarm[0]));
      mitgliederAnzahl--;
    }
    xSemaphoreGive(zsperre);
    char w[4], wp[64];
    bool werteWeg = httpd_query_key_value(q, "werte", w, sizeof(w)) == ESP_OK && !strcmp(w, "1");
    dateiSperren();
    sd().remove(p);
    if (werteWeg) {
      pfad(wp, sizeof(wp), "w", k);
      sd().remove(wp);
      snprintf(wp, sizeof(wp), ZENTRALE_ORDNER "/w-%s.alt.csv", k);
      sd().remove(wp);
    }
    xSemaphoreTake(zsperre, portMAX_DELAY);
    mitgliederSpeichern();
    xSemaphoreGive(zsperre);
    dateiFreigeben();
    return jsonSenden(req, "{\"ok\":1}");
  }
  if (!inhaltLesen(req, plan, sizeof(plan)) || !planGueltig(plan)) {
    httpd_resp_set_status(req, "400 Bad Request");
    return httpd_resp_send(req, "Plan ungueltig", HTTPD_RESP_USE_STRLEN);
  }
  dateiSperren();
  File f = sd().open(p, "w");
  bool ok = f && f.print(plan) == strlen(plan);
  if (f) f.close();
  dateiFreigeben();
  if (!strcasecmp(k, konfig.name)) pufferPlanAnwenden(plan);   // der Server selbst: gleich übernehmen
  return jsonSenden(req, ok ? "{\"ok\":1}" : "{\"ok\":0}");
}

// GET /verbund/mitglieder – alle Mitglieder mit Plan, „zuletzt gesehen“ (Sekunden, -1 = seit dem Start nicht) und Werten
static esp_err_t mitglieder_handler(httpd_req_t *req) {
  if (!erlaubt(req, "")) return ESP_OK;
  if (!verbundIstServer()) return httpd_resp_send_404(req);
  httpd_resp_set_type(req, "application/json");
  char teil[900], plan[420];
  planLesen(konfig.name, plan, sizeof(plan));
  snprintf(teil, sizeof(teil), "{\"server\":\"%s\",\"fw\":\"%s\",\"zeit\":%lu,\"zeit_q\":\"%c\",\"plan\":\"%s\",\"mitglieder\":[",
           konfig.name, floraspecFirmware, (unsigned long)pufferJetzt(), pufferZeitQ(), plan);
  httpd_resp_send_chunk(req, teil, HTTPD_RESP_USE_STRLEN);
  Mitglied *kopie = (Mitglied *)malloc(sizeof(Mitglied) * MITGLIEDER_MAX);
  if (!kopie) return httpd_resp_send_chunk(req, "]}", HTTPD_RESP_USE_STRLEN), httpd_resp_send_chunk(req, NULL, 0);
  xSemaphoreTake(zsperre, portMAX_DELAY);
  int n = mitgliederAnzahl;
  memcpy(kopie, mitglieder, sizeof(Mitglied) * n);
  xSemaphoreGive(zsperre);
  for (int i = 0; i < n; i++) {
    Mitglied &m = kopie[i];
    planLesen(m.k, plan, sizeof(plan));
    snprintf(teil, sizeof(teil),
             "%s{\"k\":\"%s\",\"typ\":%d,\"zuletzt_s\":%ld,\"fw\":\"%s\",\"plan\":\"%s\",\"werte\":\"%s\",\"werte_t\":%lu}",
             i ? "," : "", m.k, m.typ, m.zuletzt ? (long)(pufferUptime() - m.zuletzt) : -1L, m.fw, plan, m.werte,
             (unsigned long)m.werteZeit);
    httpd_resp_send_chunk(req, teil, HTTPD_RESP_USE_STRLEN);
  }
  free(kopie);
  httpd_resp_send_chunk(req, "]}", HTTPD_RESP_USE_STRLEN);
  return httpd_resp_send_chunk(req, NULL, 0);
}

// ------------------------------------------------------------------ Messwerte

static bool werteGueltig(const char *w) {        // name=zahl&name=zahl…, Namen a–z 0–9 _, Zahlen mit - und .
  size_t n = strlen(w);
  if (!n || n > WERTE_MAX) return false;
  bool imWert = false;
  size_t teil = 0;
  for (size_t i = 0; i < n; i++) {
    char c = w[i];
    if (c == '=') {
      if (imWert || !teil) return false;
      imWert = true;
      teil = 0;
    } else if (c == '&') {
      if (!imWert || !teil) return false;
      imWert = false;
      teil = 0;
    } else if (imWert ? (isdigit((unsigned char)c) || c == '-' || c == '.') : (islower((unsigned char)c) || isdigit((unsigned char)c) || c == '_')) {
      if (++teil > 16) return false;
    } else {
      return false;
    }
  }
  return imWert && teil;
}

// POST /verbund/messwert?k=<Name>&s=<Einmal-Zahl>&h=HMAC("M|s|k|SHA-256 des Inhalts")&fw=…  Inhalt: temp=21.5&rlf=55
static esp_err_t messwert_handler(httpd_req_t *req) {
  if (!verbundIstServer()) return httpd_resp_send_404(req);
  char q[220], k[33], s[40], h[70], fw[20], text[200], soll[65], werte[WERTE_MAX + 1];
  if (httpd_req_get_url_query_str(req, q, sizeof(q)) != ESP_OK || httpd_query_key_value(q, "k", k, sizeof(k)) != ESP_OK
      || httpd_query_key_value(q, "s", s, sizeof(s)) != ESP_OK || httpd_query_key_value(q, "h", h, sizeof(h)) != ESP_OK
      || !verbundNameGueltig(k))
    return httpd_resp_send_404(req);
  if (httpd_query_key_value(q, "fw", fw, sizeof(fw)) != ESP_OK || !nurZeichen(fw, "-.", 19)) fw[0] = 0;
  if (req->content_len < 3 || req->content_len > WERTE_MAX) {
    httpd_resp_set_status(req, "400 Bad Request");
    return httpd_resp_send(req, "Groesse passt nicht", HTTPD_RESP_USE_STRLEN);
  }
  if (!verbundNonceEinloesen(s)) return verbundAbweisen(req, "Einmal-Zahl unbekannt");
  size_t gelesen = 0;
  while (gelesen < req->content_len) {
    int n = httpEmpfangen(req, werte + gelesen, req->content_len - gelesen);
    if (n <= 0) return httpd_resp_send_500(req);
    gelesen += n;
  }
  werte[gelesen] = 0;
  char pruef[65];
  shaHex((const uint8_t *)werte, gelesen, pruef);
  snprintf(text, sizeof(text), "M|%s|%s|%s", s, k, pruef);
  verbundHmac(text, soll);
  if (!verbundGleich(h, soll)) return verbundAbweisen(req, "Schluessel falsch");
  if (!werteGueltig(werte)) {
    httpd_resp_set_status(req, "400 Bad Request");
    return httpd_resp_send(req, "Werte ungueltig", HTTPD_RESP_USE_STRLEN);
  }
  zentraleGesehen(k, 2, fw);
  uint32_t t = pufferJetzt();
  xSemaphoreTake(zsperre, portMAX_DELAY);
  Mitglied *m = mitgliedSuchen(k);
  if (m) {
    strcpy(m->werte, werte);
    m->werteZeit = t;
  }
  xSemaphoreGive(zsperre);
  char p[64], alt[64];
  pfad(p, sizeof(p), "w", k);
  snprintf(alt, sizeof(alt), ZENTRALE_ORDNER "/w-%s.alt.csv", k);
  dateiSperren();
  File f = sd().open(p, "a");
  bool ok = f && f.printf("%lu\t%c\t%s\n", (unsigned long)t, pufferZeitQ(), werte) > 0;
  size_t groesse = f ? f.size() : 0;
  if (f) f.close();
  if (groesse > WERTE_DATEI_MAX) {               // zu groß: eine ältere Datei behalten, die noch ältere fällt weg
    sd().remove(alt);
    sd().rename(p, alt);
  }
  dateiFreigeben();
  if (!ok) return httpd_resp_send_500(req);
  char beweis[65], json[200];
  snprintf(text, sizeof(text), "MOK|%s|%s", s, pruef);
  verbundHmac(text, beweis);
  snprintf(json, sizeof(json), "{\"ok\":1,\"zeit\":%lu,\"beweis\":\"%s\"}", (unsigned long)t, beweis);
  return jsonSenden(req, json);
}

// GET /verbund/werte?k=<Name>&ab=<Byte>[&alt=1] – Messwert-Datei stückweise (höchstens 16 KB je Abruf).
// Kopfzeilen: X-FloraSpec-Groesse (ganze Datei). alt=1: die ältere Datei (nach dem Wechsel bei 512 KB).
static esp_err_t werte_handler(httpd_req_t *req) {
  if (!erlaubt(req, "klima")) return ESP_OK;
  if (!verbundIstServer()) return httpd_resp_send_404(req);
  char q[96], k[33], v[16];
  if (httpd_req_get_url_query_str(req, q, sizeof(q)) != ESP_OK || httpd_query_key_value(q, "k", k, sizeof(k)) != ESP_OK
      || !verbundNameGueltig(k))
    return httpd_resp_send_404(req);
  long ab = 0;
  if (httpd_query_key_value(q, "ab", v, sizeof(v)) == ESP_OK) ab = atol(v);
  bool alt = httpd_query_key_value(q, "alt", v, sizeof(v)) == ESP_OK && !strcmp(v, "1");
  char p[64];
  if (alt) snprintf(p, sizeof(p), ZENTRALE_ORDNER "/w-%s.alt.csv", k);
  else pfad(p, sizeof(p), "w", k);
  char *puffer = (char *)malloc(4096);
  if (!puffer) return httpd_resp_send_500(req);
  dateiSperren();
  File f = sd().open(p, "r");
  size_t groesse = f ? f.size() : 0;
  char gr[16];
  snprintf(gr, sizeof(gr), "%u", (unsigned)groesse);
  httpd_resp_set_type(req, "text/plain");
  httpd_resp_set_hdr(req, "X-FloraSpec-Groesse", gr);
  esp_err_t res = ESP_OK;
  if (f && ab >= 0 && (size_t)ab < groesse && f.seek(ab)) {
    size_t rest = WERTE_STUECK, n;
    while (res == ESP_OK && rest && (n = f.read((uint8_t *)puffer, rest < 4096 ? rest : 4096)) > 0) {
      res = httpd_resp_send_chunk(req, puffer, n);
      rest -= n;
    }
  }
  if (f) f.close();
  dateiFreigeben();
  free(puffer);
  if (res == ESP_OK) res = httpd_resp_send_chunk(req, NULL, 0);
  return res;
}

// ------------------------------------------------------------------ Warnungen

static Preferences wprefs;

static void warnLaden() {
  warn.an = wprefs.getBool("an", false);
  wprefs.getString("tgt", warn.tgToken, sizeof(warn.tgToken));
  wprefs.getString("tgc", warn.tgChat, sizeof(warn.tgChat));
  wprefs.getString("ntfy", warn.ntfy, sizeof(warn.ntfy));
  warn.stillMin = wprefs.getUInt("still", 60);
  warn.sdProzent = wprefs.getUInt("sd", 90);
  warn.englisch = wprefs.getBool("en", false);
  wprefs.getString("gr", warn.grenzen, sizeof(warn.grenzen));
}

static void warnungMerken(const char *text) {
  if (!warn.an || (!warn.tgToken[0] && !warn.ntfy[0])) return;
  xSemaphoreTake(zsperre, portMAX_DELAY);
  if (wsAnzahl == 4) {                           // voll: älteste fällt raus
    memmove(warteschlange[0], warteschlange[1], sizeof(warteschlange[0]) * 3);
    wsAnzahl = 3;
  }
  strncpy(warteschlange[wsAnzahl], text, sizeof(warteschlange[0]) - 1);
  warteschlange[wsAnzahl][sizeof(warteschlange[0]) - 1] = 0;
  wsAnzahl++;
  xSemaphoreGive(zsperre);
}

static void jsonText(String &s, const char *t) {
  for (const char *c = t; *c; c++) {
    if (*c == '"' || *c == '\\') { s += '\\'; s += *c; }
    else if ((unsigned char)*c < 0x20) s += ' ';
    else s += *c;
  }
}

// Eine HTTPS-Anfrage (POST) an einen Dienst im Internet, Zertifikat gegen die Mozilla-Liste geprüft. true bei 2xx.
static bool httpsPost(const char *host, const char *pfad, const char *kopfzeilen, const String &inhalt) {
  NetworkClientSecure c;
  c.useBuiltinCACertBundle();
  c.setTimeout(15000);
  if (!c.connect(host, 443)) {
    snprintf(letzterVersand, sizeof(letzterVersand), "%s nicht erreichbar", host);
    return false;
  }
  c.printf("POST %s HTTP/1.1\r\nHost: %s\r\n%sContent-Length: %u\r\nConnection: close\r\n\r\n", pfad, host, kopfzeilen,
           (unsigned)inhalt.length());
  c.print(inhalt);
  String status = c.readStringUntil('\n');
  c.stop();
  bool ok = status.startsWith("HTTP/1.1 2");
  status.trim();
  snprintf(letzterVersand, sizeof(letzterVersand), "%s %s", host, ok ? "ok" : status.c_str());
  return ok;
}

static bool versenden(const char *text) {
  bool ok = true;
  if (warn.tgToken[0] && warn.tgChat[0]) {
    String inhalt = "{\"chat_id\":\"";
    jsonText(inhalt, warn.tgChat);
    inhalt += "\",\"text\":\"🌱 FloraSpec: ";
    jsonText(inhalt, text);
    inhalt += "\"}";
    char p[100];
    snprintf(p, sizeof(p), "/bot%s/sendMessage", warn.tgToken);
    ok = httpsPost("api.telegram.org", p, "Content-Type: application/json\r\n", inhalt) && ok;
  }
  if (warn.ntfy[0]) {                             // https://host/thema
    char host[80];
    const char *start = warn.ntfy + 8, *strich = strchr(start, '/');
    if (strich && (size_t)(strich - start) < sizeof(host)) {
      memcpy(host, start, strich - start);
      host[strich - start] = 0;
      ok = httpsPost(host, strich, "Title: FloraSpec\r\nTags: seedling\r\nContent-Type: text/plain; charset=utf-8\r\n",
                     String(text)) && ok;
    }
  }
  return ok;
}

static bool grenzeLesen(const char *regel, char *k, char *name, float *mini, float *maxi, bool *hatMin, bool *hatMax) {
  // „Kamera:temp:10:30“ – min oder max darf leer sein
  char kopie[80];
  strncpy(kopie, regel, sizeof(kopie) - 1);
  kopie[sizeof(kopie) - 1] = 0;
  char *teile[4];
  int n = 0;
  char *p = kopie;
  for (; n < 4; n++) {
    teile[n] = p;
    char *dp = strchr(p, ':');
    if (!dp) { n++; break; }
    *dp = 0;
    p = dp + 1;
  }
  if (n != 4 || !verbundNameGueltig(teile[0]) || !teile[1][0] || strlen(teile[1]) > 16) return false;
  strcpy(k, teile[0]);
  strcpy(name, teile[1]);
  *hatMin = teile[2][0];
  *hatMax = teile[3][0];
  *mini = atof(teile[2]);
  *maxi = atof(teile[3]);
  return true;
}

static bool wertHolen(const char *werte, const char *name, float *w) {
  size_t l = strlen(name);
  for (const char *p = werte; p && *p; p = strchr(p, '&') ? strchr(p, '&') + 1 : nullptr) {
    if (!strncmp(p, name, l) && p[l] == '=') {
      *w = atof(p + l + 1);
      return true;
    }
  }
  return false;
}

static void pruefen() {
  if (!warn.an) return;
  uint32_t u = pufferUptime();
  char t[200];
  // Mitglied meldet sich nicht (nach dem Start des Servers erst, wenn es so lange nie gesehen wurde)
  xSemaphoreTake(zsperre, portMAX_DELAY);
  for (int i = 0; i < mitgliederAnzahl; i++) {
    Mitglied &m = mitglieder[i];
    uint32_t seit = m.zuletzt ? u - m.zuletzt : u;
    if (!m.stillGemeldet && seit > warn.stillMin * 60) {
      m.stillGemeldet = true;
      snprintf(t, sizeof(t),
               tx("⚠️ %s %s meldet sich seit %lu Minuten nicht.", "⚠️ %s %s has not reported for %lu minutes."),
               m.typ == 2 ? tx("Sensor", "Sensor") : tx("Kamera", "Camera"), m.k, (unsigned long)(seit / 60));
      xSemaphoreGive(zsperre);
      warnungMerken(t);
      xSemaphoreTake(zsperre, portMAX_DELAY);
    }
  }
  xSemaphoreGive(zsperre);
  // SD-Karte fast voll
  uint64_t gesamt = SD_MMC.totalBytes(), belegt = SD_MMC.usedBytes();
  if (gesamt) {
    uint32_t prozent = (uint32_t)(belegt * 100 / gesamt);
    if (!sdGemeldet && prozent >= warn.sdProzent) {
      sdGemeldet = true;
      snprintf(t, sizeof(t), tx("💾 SD-Karte der Server-Kamera %s ist zu %lu %% voll.", "💾 SD card of server camera %s is %lu %% full."),
               konfig.name, (unsigned long)prozent);
      warnungMerken(t);
    } else if (sdGemeldet && prozent + 5 < warn.sdProzent) {
      sdGemeldet = false;
    }
  }
  // Grenzwerte der letzten Messwerte
  char kopie[sizeof(warn.grenzen)];
  strcpy(kopie, warn.grenzen);
  int nr = 0;
  for (char *regel = strtok(kopie, ";"); regel && nr < GRENZEN_MAX; regel = strtok(nullptr, ";"), nr++) {
    char k[33], name[17];
    float mini, maxi, w;
    bool hatMin, hatMax;
    if (!grenzeLesen(regel, k, name, &mini, &maxi, &hatMin, &hatMax)) continue;
    xSemaphoreTake(zsperre, portMAX_DELAY);
    Mitglied *m = mitgliedSuchen(k);
    bool da = m && m->werte[0] && wertHolen(m->werte, name, &w);
    int i = m ? m - mitglieder : 0;
    xSemaphoreGive(zsperre);
    if (!da) continue;
    bool raus = (hatMin && w < mini) || (hatMax && w > maxi);
    if (raus && !grenzAlarm[i][nr]) {
      grenzAlarm[i][nr] = true;
      snprintf(t, sizeof(t), tx("🌡️ %s: %s = %.1f (erlaubt %s … %s)", "🌡️ %s: %s = %.1f (allowed %s … %s)"), k, name, w,
               hatMin ? String(mini, 1).c_str() : "–", hatMax ? String(maxi, 1).c_str() : "–");
      warnungMerken(t);
    } else if (!raus && grenzAlarm[i][nr]) {
      grenzAlarm[i][nr] = false;
      snprintf(t, sizeof(t), tx("✅ %s: %s wieder im Bereich (%.1f)", "✅ %s: %s back in range (%.1f)"), k, name, w);
      warnungMerken(t);
    }
  }
}

static void zentraleAufgabe(void *) {
  uint32_t zuletztGeprueft = 0;
  for (;;) {
    vTaskDelay(pdMS_TO_TICKS(5000));
    if (!verbundIstServer()) continue;
    uint32_t u = pufferUptime();
    if (u - zuletztGeprueft >= 30) {
      zuletztGeprueft = u;
      pruefen();
    }
    if (wsAnzahl && WiFi.status() == WL_CONNECTED) {
      char text[200];
      xSemaphoreTake(zsperre, portMAX_DELAY);
      strcpy(text, warteschlange[0]);
      xSemaphoreGive(zsperre);
      if (versenden(text)) {
        xSemaphoreTake(zsperre, portMAX_DELAY);
        memmove(warteschlange[0], warteschlange[1], sizeof(warteschlange[0]) * 3);
        wsAnzahl--;
        xSemaphoreGive(zsperre);
      } else {
        diagFehler("warnung", letzterVersand);
        vTaskDelay(pdMS_TO_TICKS(60000));        // Internet weg? später noch einmal
      }
    }
  }
}

// GET /verbund/warnung – Einstellungen (ohne Geheimnisse). POST /verbund/warnung mit Formular-Inhalt an=0|1&tg_token=…
//   &tg_chat=…&ntfy=https://ntfy.sh/<Thema>&still=<min>&sd=<%>&en=0|1&grenzen=Name:wert:min:max;…&test=1
// Leere tg_token/ntfy löschen den Eintrag. test=1 verschickt sofort eine Probe-Nachricht.
static esp_err_t warnung_handler(httpd_req_t *req) {
  if (!erlaubt(req, "einstellungen")) return ESP_OK;
  if (!verbundIstServer()) return httpd_resp_send_404(req);
  char q[1000], v[330];
  bool test = false;
  if (req->method == HTTP_POST) {
    if (!inhaltLesen(req, q, sizeof(q))) {
      httpd_resp_set_status(req, "400 Bad Request");
      return httpd_resp_send(req, "zu gross", HTTPD_RESP_USE_STRLEN);
    }
    if (urlWert(q, "an", v, sizeof(v))) wprefs.putBool("an", warn.an = !strcmp(v, "1"));
    if (urlWert(q, "tg_token", v, sizeof(v)) && (!v[0] || (nurZeichen(v, ":_-", 63) && strchr(v, ':'))))
      wprefs.putString("tgt", strcpy(warn.tgToken, v));
    if (urlWert(q, "tg_chat", v, sizeof(v)) && nurZeichen(v, "-@_", 23)) wprefs.putString("tgc", strcpy(warn.tgChat, v));
    if (urlWert(q, "ntfy", v, sizeof(v)) && (!v[0] || (!strncmp(v, "https://", 8) && strchr(v + 8, '/') && strlen(v) < 128
                                                       && nurZeichen(v + 8, ".-_/:", 119))))
      wprefs.putString("ntfy", strcpy(warn.ntfy, v));
    if (urlWert(q, "still", v, sizeof(v)) && atoi(v) >= 10 && atoi(v) <= 1440) wprefs.putUInt("still", warn.stillMin = atoi(v));
    if (urlWert(q, "sd", v, sizeof(v)) && atoi(v) >= 50 && atoi(v) <= 99) wprefs.putUInt("sd", warn.sdProzent = atoi(v));
    if (urlWert(q, "en", v, sizeof(v))) wprefs.putBool("en", warn.englisch = !strcmp(v, "1"));
    if (urlWert(q, "grenzen", v, sizeof(v)) && strlen(v) < sizeof(warn.grenzen) && nurZeichen(v, ":;-._", sizeof(warn.grenzen) - 1)) {
      wprefs.putString("gr", strcpy(warn.grenzen, v));
      memset(grenzAlarm, 0, sizeof(grenzAlarm));
    }
    test = urlWert(q, "test", v, sizeof(v)) && !strcmp(v, "1");
  }
  bool testOk = false;
  if (test) testOk = versenden(tx("Probe-Nachricht der Server-Kamera – Warnungen kommen an.",
                                  "Test message from the server camera – alerts are working."));
  char host[80] = "";
  if (warn.ntfy[0]) {
    const char *start = warn.ntfy + 8, *strich = strchr(start, '/');
    size_t l = strich ? (size_t)(strich - start) : strlen(start);
    if (l < sizeof(host)) memcpy(host, start, l), host[l] = 0;
  }
  String s = "{\"an\":";
  s += warn.an ? 1 : 0;
  s += ",\"telegram\":";
  s += warn.tgToken[0] && warn.tgChat[0] ? 1 : 0;
  s += ",\"ntfy\":";
  s += warn.ntfy[0] ? 1 : 0;
  s += ",\"ntfy_host\":\"";
  jsonText(s, host);
  s += "\",\"still\":";
  s += warn.stillMin;
  s += ",\"sd\":";
  s += warn.sdProzent;
  s += ",\"en\":";
  s += warn.englisch ? 1 : 0;
  s += ",\"grenzen\":\"";
  jsonText(s, warn.grenzen);
  s += "\",\"warteschlange\":";
  s += wsAnzahl;
  s += ",\"letzter_versand\":\"";
  jsonText(s, letzterVersand);
  s += "\"";
  if (test) {
    s += ",\"test\":";
    s += testOk ? 1 : 0;
  }
  s += "}";
  return jsonSenden(req, s.c_str());
}

// ------------------------------------------------------------------ Start, Diagnose, Werksreset

void zentraleStart() {
  zsperre = xSemaphoreCreateMutex();
  wprefs.begin("zentrale", false);
  warnLaden();
  if (!pufferHatSd()) return;                    // ohne SD-Karte kann die Kamera kein Server sein
  dateiSperren();
  if (!sd().exists(ZENTRALE_ORDNER)) sd().mkdir(ZENTRALE_ORDNER);
  dateiFreigeben();
  mitgliederLaden();
  gestartet = true;
  xTaskCreatePinnedToCore(zentraleAufgabe, "zentrale", 12288, nullptr, 1, nullptr, 1);
}

int zentraleDiagnoseJson(char *p, size_t n) {
  int m = snprintf(p, n, "\"z_server\":%d,\"z_mitglieder\":%d,\"z_warnung\":%d,\"z_warteschlange\":%d,\"z_letzter_versand\":\"%s\",",
                   verbundIstServer() ? 1 : 0, mitgliederAnzahl, warn.an ? 1 : 0, wsAnzahl, letzterVersand);
  if (m < 0 || (size_t)m >= n) return m;
  return m + kontenDiagnoseJson(p + m, n - m);
}

void zentraleWerkReset() {
  Preferences p;
  if (p.begin("zentrale", false)) {
    p.clear();
    p.end();
  }
  fs::FS *f = pufferSpeicherFs();
  if (!f || !pufferHatSd()) return;
  // Pläne und Mitgliederliste weg; Fotos und Messwerte bleiben (wie die Fotos der Kamera selbst)
  std::vector<String> weg;
  dateiSperren();
  File d = f->open(ZENTRALE_ORDNER);
  for (File e = d ? d.openNextFile() : File(); e; e = d.openNextFile()) {
    const char *n = strrchr(e.name(), '/') ? strrchr(e.name(), '/') + 1 : e.name();
    if (!strncmp(n, "p-", 2) || !strcmp(n, "mitglieder.txt")) weg.push_back(String(ZENTRALE_ORDNER "/") + n);
    e.close();
  }
  if (d) d.close();
  for (auto &w : weg) f->remove(w);
  dateiFreigeben();
}

void zentraleHandlerRegistrieren(httpd_handle_t server) {
  static const httpd_uri_t uris[] = {
    {.uri = "/verbund/plan", .method = HTTP_GET, .handler = plan_holen_handler, .user_ctx = NULL},
    {.uri = "/verbund/mitglied", .method = HTTP_POST, .handler = mitglied_handler, .user_ctx = NULL},
    {.uri = "/verbund/mitglieder", .method = HTTP_GET, .handler = mitglieder_handler, .user_ctx = NULL},
    {.uri = "/verbund/messwert", .method = HTTP_POST, .handler = messwert_handler, .user_ctx = NULL},
    {.uri = "/verbund/werte", .method = HTTP_GET, .handler = werte_handler, .user_ctx = NULL},
    {.uri = "/verbund/warnung", .method = HTTP_GET, .handler = warnung_handler, .user_ctx = NULL},
    {.uri = "/verbund/warnung", .method = HTTP_POST, .handler = warnung_handler, .user_ctx = NULL},
  };
  for (auto &u : uris)
    if (httpd_register_uri_handler(server, &u) != ESP_OK) diagFehler("server_start", u.uri);
}
