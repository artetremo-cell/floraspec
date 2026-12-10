// Konten auf der Server-Kamera (floraspec-11) – für die App, die ohne PC direkt mit dem Verbund spricht.
//
// Aufbau wie in PC-FloraSpec: ein Chef (darf alles, kann übergeben), bis zu 4 Rollen mit frei wählbaren Rechten
// (dieselben Rechte-Namen wie in FloraSpec), Konten ohne Rolle sehen nur den Zustand. Ein Konto hat Geräte (Handys).
// Jedes Gerät weist sich mit einem eigenen Geräte-Schlüssel aus (Kopfzeile „Authorization: Token <64 Hex-Zeichen>“);
// auf der SD-Karte steht nur sein SHA-256-Hash (/floraspec/verbund/konten.txt).
//
// Koppeln: Das Handy erzeugt seinen Schlüssel selbst und schickt ihn mit POST /konto/koppeln (über HTTPS). Die Anfrage
// wartet 3 Minuten auf die Freigabe – entweder kurz auf den BOOT-Taster der Server-Kamera drücken (LED blinkt grün)
// oder ein Chef/Konto mit dem Recht „Konten“ gibt sie in der App frei. Beide Seiten zeigen denselben 4-stelligen Code
// (aus dem Hash des Schlüssels), damit man sieht, dass es die richtige Anfrage ist. Gibt es noch keinen Chef, wird das
// erste per BOOT-Taster freigegebene Gerät Chef (wer an die Kamera kommt, kann sie ohnehin zurücksetzen).
// Ab floraspec-16 bis zu 4 Anfragen (je Absender-IP eine); BOOT gibt nur frei, wenn genau eine wartet.
// FloraSpec (PC) benutzt weiterhin das Kamera-Passwort und darf damit alles (wie der Chef).
#include "verbund_intern.h"
#include "diagnose.h"
#include "einrichtung.h"
#include "SHA2Builder.h"
#include "freertos/FreeRTOS.h"
#include "freertos/semphr.h"
#include <vector>
#include "lwip/sockets.h"

bool floraspecErlaubt(httpd_req_t *req);           // app_httpd.cpp

#define ROLLEN_MAX 4
#define KONTEN_MAX 81                           // Chef + 4 Rollen × 20 (wie FloraSpec)
#define GERAETE_MAX 40
#define CHEF 255
#define ANFRAGE_MS (3UL * 60 * 1000)
#define KONTEN_DATEI ZENTRALE_ORDNER "/konten.txt"

static const char *RECHTE[] = {"tagebuch", "klima", "warnungen", "fotos", "herunterladen", "kalender",
                               "grow", "einstellungen", "kameras", "system", "konten", "angemeldet_bleiben"};
static const int RECHTE_N = sizeof(RECHTE) / sizeof(RECHTE[0]);

struct Rolle { bool da; char name[25]; uint16_t rechte; };
struct Konto { char name[33]; uint8_t rolle; };          // 0 = keine Rolle, 1–4, CHEF
struct Geraet { char konto[33]; char name[33]; uint8_t hash[32]; uint32_t seit; };

static Rolle rollen[ROLLEN_MAX];
static Konto *konten = nullptr;                  // im PSRAM
static int kontenN = 0;
static Geraet *geraete = nullptr;
static int geraeteN = 0;
static SemaphoreHandle_t ksperre = nullptr;
static bool geladen = false;
// Bis zu 4 Kopplungsanfragen gleichzeitig, je Absender-IP eine (vorher gab es nur einen Platz: ein Gerät im Netz
// konnte ihn dauerhaft belegen, und ein BOOT-Druck gab einfach die Anfrage frei, die gerade wartete – evtl. die
// eines fremden Geräts). Der BOOT-Taster gibt jetzt nur frei, wenn genau EINE Anfrage wartet; sonst nur die App per Code.
#define ANFRAGEN_MAX 4
struct Anfrage {
  bool da;
  uint32_t ms;
  uint8_t hash[32];
  char geraet[33];
  char konto[33];
  char code[5];
  uint32_t ip;
};
static Anfrage anfragen[ANFRAGEN_MAX];

static bool anfrageGilt(const Anfrage &a) { return a.da && millis() - a.ms <= ANFRAGE_MS; }
static int anfragenOffen() {
  int n = 0;
  for (auto &a : anfragen) n += anfrageGilt(a) ? 1 : 0;
  return n;
}
static Anfrage *anfrageVonHash(const uint8_t *h) {
  for (auto &a : anfragen)
    if (anfrageGilt(a) && !memcmp(a.hash, h, 32)) return &a;
  return nullptr;
}
// nullptr, wenn kein oder mehr als ein Eintrag den Code hat (dann ablehnen und neu koppeln)
static Anfrage *anfrageVonCode(const char *code, bool *doppelt) {
  Anfrage *treffer = nullptr;
  *doppelt = false;
  for (auto &a : anfragen)
    if (anfrageGilt(a) && !strcmp(a.code, code)) {
      if (treffer) *doppelt = true;
      treffer = &a;
    }
  return *doppelt ? nullptr : treffer;
}
static Anfrage *ersteAnfrage() {
  for (auto &a : anfragen)
    if (anfrageGilt(a)) return &a;
  return nullptr;
}

// Wer fragt gerade? (der Webserver bearbeitet Anfragen nacheinander in einem Task)
static uint8_t aufruferRolle = 0;
static char aufruferKonto[33] = "";
static bool aufruferPasswort = false;

// ------------------------------------------------------------------ Hilfen

static void hashVon(const char *token, uint8_t *h) {
  SHA256Builder sha;
  sha.begin();
  sha.add((const uint8_t *)token, strlen(token));
  sha.calculate();
  sha.getBytes(h);
}

static void hex(const uint8_t *d, size_t n, char *aus) {
  for (size_t i = 0; i < n; i++) sprintf(aus + 2 * i, "%02x", d[i]);
}

static void codeVon(const uint8_t *h, char *aus) { snprintf(aus, 5, "%04u", (unsigned)(((h[0] << 8) | h[1]) % 10000)); }

static bool tokenGueltig(const char *t) {
  if (strlen(t) != 64) return false;
  for (int i = 0; i < 64; i++)
    if (!isxdigit((unsigned char)t[i])) return false;
  return true;
}

// Namen: druckbare Zeichen (auch Umlaute), keine Steuerzeichen, kein Tab/Anführungszeichen/Backslash, 1–32 Bytes
static bool nameGut(const char *n) {
  size_t l = strlen(n);
  if (!l || l > 32 || n[0] == ' ') return false;
  for (size_t i = 0; i < l; i++)
    if ((unsigned char)n[i] < 0x20 || n[i] == '"' || n[i] == '\\' || n[i] == 0x7f) return false;
  return true;
}

static void jsonText(String &s, const char *t) {
  s += '"';
  for (const char *c = t; *c; c++) {
    if (*c == '"' || *c == '\\') { s += '\\'; s += *c; }
    else if ((unsigned char)*c < 0x20) s += ' ';
    else s += *c;
  }
  s += '"';
}

static int rechtNr(const char *r) {
  for (int i = 0; i < RECHTE_N; i++)
    if (!strcmp(RECHTE[i], r)) return i;
  return -1;
}

static bool darf(uint8_t rolle, const char *recht) {
  if (rolle == CHEF) return true;
  if (!recht[0]) return true;                    // "" = jedes gekoppelte Gerät
  int nr = rechtNr(recht);
  if (nr < 0 || rolle < 1 || rolle > ROLLEN_MAX || !rollen[rolle - 1].da) return false;
  return rollen[rolle - 1].rechte & (1 << nr);
}

static Konto *kontoSuchen(const char *name) {
  for (int i = 0; i < kontenN; i++)
    if (!strcmp(konten[i].name, name)) return &konten[i];
  return nullptr;
}

static bool chefDa() {
  for (int i = 0; i < kontenN; i++)
    if (konten[i].rolle == CHEF) return true;
  return false;
}

// Darf der Aufrufer Konten dieser Rolle verwalten (Gerät freigeben, Rolle setzen, umbenennen, löschen, Geräte
// entfernen)? Der Chef immer; wer nur das Recht „Konten“ hat, nur Rollen, die nicht mehr dürfen als seine eigene –
// wie rolle_erreichbar() in FloraSpec. Sonst könnte er sich selbst (oder ein zweites Handy unter dem Namen eines
// anderen Kontos, auch des Chefs) mehr Rechte verschaffen. 0 = Konto ohne Rolle (darf nur ansehen).
static bool rolleVerwaltbar(uint8_t rolle) {
  if (aufruferRolle == CHEF) return true;
  if (rolle == CHEF || rolle > ROLLEN_MAX) return false;
  if (aufruferRolle < 1 || aufruferRolle > ROLLEN_MAX || !rollen[aufruferRolle - 1].da) return false;
  if (rolle == 0) return true;
  if (!rollen[rolle - 1].da) return false;
  return (rollen[rolle - 1].rechte & ~rollen[aufruferRolle - 1].rechte) == 0;
}

static int mitgliederVonRolle(uint8_t r) {
  int n = 0;
  for (int i = 0; i < kontenN; i++) n += konten[i].rolle == r;
  return n;
}

// ------------------------------------------------------------------ Laden / Speichern (unter ksperre)

static void speichern() {
  fs::FS *fs = pufferSpeicherFs();
  if (!fs || !pufferHatSd()) return;
  String s;
  s.reserve(4096);
  char z[200], h[65];
  for (int i = 0; i < ROLLEN_MAX; i++)
    if (rollen[i].da) {
      snprintf(z, sizeof(z), "R\t%d\t%x\t%s\n", i + 1, rollen[i].rechte, rollen[i].name);
      s += z;
    }
  for (int i = 0; i < kontenN; i++) {
    snprintf(z, sizeof(z), "K\t%d\t%s\n", konten[i].rolle, konten[i].name);
    s += z;
  }
  for (int i = 0; i < geraeteN; i++) {
    hex(geraete[i].hash, 32, h);
    snprintf(z, sizeof(z), "G\t%s\t%lu\t%s\t%s\n", h, (unsigned long)geraete[i].seit, geraete[i].konto, geraete[i].name);
    s += z;
  }
  dateiSperren();
  File f = fs->open(ZENTRALE_ORDNER "/konten.neu", "w");
  bool ok = f && f.print(s) == s.length();
  if (f) f.close();
  if (ok) {
    fs->remove(KONTEN_DATEI);
    fs->rename(ZENTRALE_ORDNER "/konten.neu", KONTEN_DATEI);
  } else {
    diagFehler("konten", "speichern");
  }
  dateiFreigeben();
}

static void laden() {
  fs::FS *fs = pufferSpeicherFs();
  memset(rollen, 0, sizeof(rollen));
  kontenN = geraeteN = 0;
  if (!fs || !pufferHatSd()) return;
  dateiSperren();
  File f = fs->open(KONTEN_DATEI, "r");
  while (f && f.available()) {
    String z = f.readStringUntil('\n');
    std::vector<String> t;
    int a = 0;
    for (int b; (b = z.indexOf('\t', a)) >= 0; a = b + 1) t.push_back(z.substring(a, b));
    t.push_back(z.substring(a));
    if (t[0] == "R" && t.size() == 4) {
      int id = t[1].toInt();
      if (id < 1 || id > ROLLEN_MAX || !nameGut(t[3].c_str())) continue;
      Rolle &r = rollen[id - 1];
      r.da = true;
      r.rechte = strtoul(t[2].c_str(), nullptr, 16) & ((1 << RECHTE_N) - 1);
      strncpy(r.name, t[3].c_str(), sizeof(r.name) - 1);
    } else if (t[0] == "K" && t.size() == 3 && kontenN < KONTEN_MAX && nameGut(t[2].c_str())) {
      Konto &k = konten[kontenN++];
      memset(&k, 0, sizeof(k));
      int r = t[1].toInt();
      k.rolle = r == CHEF ? CHEF : (r >= 1 && r <= ROLLEN_MAX ? r : 0);
      strncpy(k.name, t[2].c_str(), sizeof(k.name) - 1);
    } else if (t[0] == "G" && t.size() == 5 && geraeteN < GERAETE_MAX && t[1].length() == 64) {
      Geraet &g = geraete[geraeteN++];
      memset(&g, 0, sizeof(g));
      for (int i = 0; i < 32; i++) g.hash[i] = strtoul(t[1].substring(2 * i, 2 * i + 2).c_str(), nullptr, 16);
      g.seit = t[2].toInt();
      strncpy(g.konto, t[3].c_str(), sizeof(g.konto) - 1);
      strncpy(g.name, t[4].c_str(), sizeof(g.name) - 1);
    }
  }
  if (f) f.close();
  dateiFreigeben();
  // Rollen von Konten ohne gültige Rolle zurücksetzen, Geräte ohne Konto entfernen
  for (int i = 0; i < kontenN; i++)
    if (konten[i].rolle != CHEF && konten[i].rolle && !rollen[konten[i].rolle - 1].da) konten[i].rolle = 0;
  for (int i = geraeteN - 1; i >= 0; i--)
    if (!kontoSuchen(geraete[i].konto)) memmove(&geraete[i], &geraete[i + 1], (--geraeteN - i) * sizeof(Geraet));
}

// ------------------------------------------------------------------ Prüfen

static Geraet *geraetVonToken(const char *token) {
  uint8_t h[32];
  hashVon(token, h);
  for (int i = 0; i < geraeteN; i++) {
    unsigned char d = 0;
    for (int j = 0; j < 32; j++) d |= geraete[i].hash[j] ^ h[j];
    if (!d) return &geraete[i];
  }
  return nullptr;
}

bool aufruferChef() { return aufruferRolle == CHEF; }   // nach erlaubt(): Kamera-Passwort oder Chef

bool erlaubt(httpd_req_t *req, const char *recht) {
  char kopf[100];
  aufruferPasswort = false;
  aufruferRolle = 0;
  aufruferKonto[0] = 0;
  if (recht && geladen && httpd_req_get_hdr_value_str(req, "Authorization", kopf, sizeof(kopf)) == ESP_OK
      && !strncmp(kopf, "Token ", 6)) {
    bool ok = false, bekannt = false;
    if (verbundIstServer() && tokenGueltig(kopf + 6)) {
      xSemaphoreTake(ksperre, portMAX_DELAY);
      Geraet *g = geraetVonToken(kopf + 6);
      Konto *k = g ? kontoSuchen(g->konto) : nullptr;
      if (k) {
        bekannt = true;
        aufruferRolle = k->rolle;
        strcpy(aufruferKonto, k->name);
        ok = darf(k->rolle, recht);
      }
      xSemaphoreGive(ksperre);
    }
    if (ok) return true;
    if (bekannt) {
      httpd_resp_set_status(req, "403 Forbidden");
      httpd_resp_send(req, "Keine Berechtigung", HTTPD_RESP_USE_STRLEN);
      return false;
    }
    diagFehler("geraet_unbekannt");
    vTaskDelay(pdMS_TO_TICKS(700));
    httpd_resp_set_status(req, "401 Unauthorized");
    httpd_resp_send(req, "Geraet unbekannt", HTTPD_RESP_USE_STRLEN);
    return false;
  }
  if (!floraspecErlaubt(req)) return false;
  aufruferPasswort = true;
  aufruferRolle = CHEF;
  return true;
}

// ------------------------------------------------------------------ Freigabe

// unter ksperre; rolleNeu gilt nur, wenn das Konto neu angelegt wird
static const char *freigeben(Anfrage &anfrage, uint8_t rolleNeu, bool perTaster) {
  if (!anfrageGilt(anfrage)) return "keine Anfrage";
  if (geraeteN >= GERAETE_MAX) return "zu viele Geraete";
  const char *name = anfrage.konto[0] ? anfrage.konto : anfrage.geraet;
  Konto *k = kontoSuchen(name);
  if (!chefDa()) {
    if (!perTaster && !aufruferPasswort) return "erst Chef per BOOT-Taster";
    if (!k) {
      if (kontenN >= KONTEN_MAX) return "zu viele Konten";
      k = &konten[kontenN++];
      memset(k, 0, sizeof(*k));
      strcpy(k->name, name);
    }
    k->rolle = CHEF;
  } else if (!perTaster && k && !rolleVerwaltbar(k->rolle)) {
    // Den Namen des Kontos wählt, wer die Kopplung anfragt (ohne Anmeldung) – ein Gerät für ein Konto mit mehr
    // Rechten (oder den Chef) darf nur freigeben, wer dieses Konto auch verwalten darf
    return "Keine Berechtigung fuer dieses Konto";
  } else if (!k) {
    if (kontenN >= KONTEN_MAX) return "zu viele Konten";
    if (rolleNeu == CHEF || (rolleNeu && (rolleNeu > ROLLEN_MAX || !rollen[rolleNeu - 1].da))) rolleNeu = 0;
    if (!perTaster && !rolleVerwaltbar(rolleNeu)) return "Keine Berechtigung fuer diese Rolle";
    if (rolleNeu && mitgliederVonRolle(rolleNeu) >= 20) return "Rolle voll";
    k = &konten[kontenN++];
    memset(k, 0, sizeof(*k));
    strcpy(k->name, name);
    k->rolle = rolleNeu;
  }
  Geraet &g = geraete[geraeteN++];
  memset(&g, 0, sizeof(g));
  strcpy(g.konto, k->name);
  strcpy(g.name, anfrage.geraet);
  memcpy(g.hash, anfrage.hash, 32);
  g.seit = pufferJetzt();
  anfrage.da = false;
  speichern();
  tasterLedAnfrage(anfragenOffen() > 0);
  Serial.printf("Konten: Gerät „%s“ für „%s“ freigegeben%s\n", g.name, g.konto, perTaster ? " (BOOT-Taster)" : "");
  return nullptr;
}

static void kontenAufgabe(void *) {
  uint32_t taster = tasterKurzZuletzt();
  for (;;) {
    vTaskDelay(pdMS_TO_TICKS(200));
    uint32_t t = tasterKurzZuletzt();
    xSemaphoreTake(ksperre, portMAX_DELAY);
    bool warAn = false;
    for (auto &a : anfragen)
      if (a.da && !anfrageGilt(a)) {   // abgelaufen
        a.da = false;
        warAn = true;
      }
    if (warAn) tasterLedAnfrage(anfragenOffen() > 0);
    if (t != taster) {
      taster = t;
      Anfrage *a = ersteAnfrage();
      if (anfragenOffen() > 1)
        Serial.println("Konten: mehrere Kopplungsanfragen – BOOT gibt keine frei, bitte in der App per Code freigeben");
      else if (a && (int32_t)(t - a->ms) > 0) freigeben(*a, 0, true);
    }
    xSemaphoreGive(ksperre);
  }
}

// ------------------------------------------------------------------ Schnittstelle /konto/…

static esp_err_t fehler(httpd_req_t *req, const char *status, const char *text) {
  httpd_resp_set_status(req, status);
  return httpd_resp_send(req, text, HTTPD_RESP_USE_STRLEN);
}

static esp_err_t ok(httpd_req_t *req) { return jsonSenden(req, "{\"ok\":1}"); }

static uint32_t absenderIp(httpd_req_t *req) {
  struct sockaddr_in6 adr;
  socklen_t l = sizeof(adr);
  if (getpeername(httpd_req_to_sockfd(req), (struct sockaddr *)&adr, &l) != 0) return 0;
  if (adr.sin6_family == AF_INET6) return adr.sin6_addr.un.u32_addr[3];
  return ((struct sockaddr_in *)&adr)->sin_addr.s_addr;
}

// POST /konto/koppeln  token=<64 Hex>&geraet=<Name>&konto=<Name> – ohne Anmeldung
static esp_err_t koppeln(httpd_req_t *req) {
  char inhalt[300], token[70], geraet[40], konto[40];
  vTaskDelay(pdMS_TO_TICKS(300));
  if (!inhaltLesen(req, inhalt, sizeof(inhalt)) || !urlWert(inhalt, "token", token, sizeof(token)) || !tokenGueltig(token)
      || !urlWert(inhalt, "geraet", geraet, sizeof(geraet)) || !nameGut(geraet))
    return fehler(req, "400 Bad Request", "token/geraet fehlt");
  if (!urlWert(inhalt, "konto", konto, sizeof(konto)) || !konto[0]) konto[0] = 0;
  else if (!nameGut(konto)) return fehler(req, "400 Bad Request", "konto ungueltig");
  uint8_t h[32];
  hashVon(token, h);
  char json[120];
  xSemaphoreTake(ksperre, portMAX_DELAY);
  if (geraetVonToken(token)) {
    xSemaphoreGive(ksperre);
    return jsonSenden(req, "{\"ok\":1,\"schon\":1}");
  }
  if (geraeteN >= GERAETE_MAX) {
    xSemaphoreGive(ksperre);
    return fehler(req, "507 Insufficient Storage", "zu viele Geraete");
  }
  uint32_t ip = absenderIp(req);
  Anfrage *frei = anfrageVonHash(h);
  if (frei) {                                   // dieselbe Anfrage noch einmal: Code wiederholen, Frist NICHT verlängern
    snprintf(json, sizeof(json), "{\"ok\":1,\"code\":\"%s\",\"wartet_s\":%lu,\"chef_da\":%d}", frei->code,
             (unsigned long)((ANFRAGE_MS - (millis() - frei->ms)) / 1000), chefDa() ? 1 : 0);
    xSemaphoreGive(ksperre);
    return jsonSenden(req, json);
  }
  for (auto &a : anfragen)                      // je Absender nur eine Anfrage: eine neue ersetzt die alte
    if (anfrageGilt(a) && a.ip == ip) a.da = false;
  for (auto &a : anfragen)
    if (!anfrageGilt(a)) { frei = &a; break; }
  if (!frei) {
    xSemaphoreGive(ksperre);
    return fehler(req, "409 Conflict", "zu viele Anfragen warten");
  }
  Anfrage &anfrage = *frei;
  anfrage.ip = ip;
  anfrage.da = true;
  anfrage.ms = millis();
  memcpy(anfrage.hash, h, 32);
  strcpy(anfrage.geraet, geraet);
  strcpy(anfrage.konto, konto);
  codeVon(h, anfrage.code);
  snprintf(json, sizeof(json), "{\"ok\":1,\"code\":\"%s\",\"wartet_s\":%lu,\"chef_da\":%d}", anfrage.code,
           (unsigned long)(ANFRAGE_MS / 1000), chefDa() ? 1 : 0);
  Serial.printf("Konten: Gerät „%s“ möchte koppeln (Code %s) – BOOT kurz drücken oder in der App freigeben\n", geraet,
                anfrage.code);
  xSemaphoreGive(ksperre);
  tasterLedAnfrage(true);
  return jsonSenden(req, json);
}

// GET /konto/ich – mit Geräte-Schlüssel: Konto, Rolle, Rechte. Während die Anfrage wartet: 202 + Code
static esp_err_t ich(httpd_req_t *req) {
  char kopf[100];
  if (httpd_req_get_hdr_value_str(req, "Authorization", kopf, sizeof(kopf)) == ESP_OK && !strncmp(kopf, "Token ", 6)
      && tokenGueltig(kopf + 6)) {
    uint8_t h[32];
    hashVon(kopf + 6, h);
    xSemaphoreTake(ksperre, portMAX_DELAY);
    Anfrage *a = anfrageVonHash(h);
    bool wartet = a != nullptr;
    char code[5] = "";
    if (a) strcpy(code, a->code);
    xSemaphoreGive(ksperre);
    if (wartet) {
      char json[60];
      snprintf(json, sizeof(json), "{\"wartet\":1,\"code\":\"%s\"}", code);
      httpd_resp_set_status(req, "202 Accepted");
      return jsonSenden(req, json);
    }
  }
  if (!erlaubt(req, "")) return ESP_OK;
  String s = "{\"konto\":";
  jsonText(s, aufruferPasswort ? "FloraSpec" : aufruferKonto);
  s += ",\"chef\":";
  s += aufruferRolle == CHEF ? 1 : 0;
  s += ",\"rolle\":";
  s += aufruferRolle == CHEF ? 0 : aufruferRolle;
  s += ",\"rechte\":[";
  xSemaphoreTake(ksperre, portMAX_DELAY);
  bool erstes = true;
  for (int i = 0; i < RECHTE_N; i++)
    if (darf(aufruferRolle, RECHTE[i])) {
      if (!erstes) s += ',';
      jsonText(s, RECHTE[i]);
      erstes = false;
    }
  xSemaphoreGive(ksperre);
  s += "]}";
  return jsonSenden(req, s.c_str());
}

// GET /konto/liste – Rollen, Konten, Geräte (ohne Hashes) und die wartende Anfrage
static esp_err_t liste(httpd_req_t *req) {
  if (!erlaubt(req, "konten")) return ESP_OK;
  String s;
  s.reserve(6000);
  char z[80], h[65];
  s = "{\"rechte_alle\":[";
  for (int i = 0; i < RECHTE_N; i++) {
    if (i) s += ',';
    jsonText(s, RECHTE[i]);
  }
  s += "],\"rollen\":[";
  xSemaphoreTake(ksperre, portMAX_DELAY);
  bool erstes = true;
  for (int i = 0; i < ROLLEN_MAX; i++) {
    if (!rollen[i].da) continue;
    snprintf(z, sizeof(z), "%s{\"id\":%d,\"name\":", erstes ? "" : ",", i + 1);
    s += z;
    jsonText(s, rollen[i].name);
    s += ",\"rechte\":[";
    bool e2 = true;
    for (int j = 0; j < RECHTE_N; j++)
      if (rollen[i].rechte & (1 << j)) {
        if (!e2) s += ',';
        jsonText(s, RECHTE[j]);
        e2 = false;
      }
    s += "]}";
    erstes = false;
  }
  s += "],\"konten\":[";
  for (int i = 0; i < kontenN; i++) {
    s += i ? ",{\"name\":" : "{\"name\":";
    jsonText(s, konten[i].name);
    s += ",\"rolle\":";
    s += konten[i].rolle == CHEF ? String("\"chef\"") : String(konten[i].rolle);
    s += ",\"geraete\":[";
    bool e2 = true;
    for (int j = 0; j < geraeteN; j++) {
      if (strcmp(geraete[j].konto, konten[i].name)) continue;
      hex(geraete[j].hash, 4, h);
      snprintf(z, sizeof(z), "%s{\"id\":\"%s\",\"seit\":%lu,\"name\":", e2 ? "" : ",", h, (unsigned long)geraete[j].seit);
      s += z;
      jsonText(s, geraete[j].name);
      s += '}';
      e2 = false;
    }
    s += "]}";
  }
  // "anfrage" = die erste wartende (für ältere Apps), "anfragen" = alle
  auto anfrageJson = [&](const Anfrage &a) {
    s += "{\"geraet\":";
    jsonText(s, a.geraet);
    s += ",\"konto\":";
    jsonText(s, a.konto);
    snprintf(z, sizeof(z), ",\"code\":\"%s\",\"alter_s\":%lu}", a.code, (unsigned long)((millis() - a.ms) / 1000));
    s += z;
  };
  s += "],\"anfrage\":";
  if (Anfrage *a = ersteAnfrage()) anfrageJson(*a);
  else s += "null";
  s += ",\"anfragen\":[";
  bool ea = true;
  for (auto &a : anfragen)
    if (anfrageGilt(a)) {
      if (!ea) s += ',';
      anfrageJson(a);
      ea = false;
    }
  s += "]";
  s += ",\"chef_da\":";
  s += chefDa() ? 1 : 0;
  xSemaphoreGive(ksperre);
  s += "}";
  return jsonSenden(req, s.c_str());
}

static uint8_t rolleAusText(const char *v) {
  if (!strcmp(v, "chef")) return CHEF;
  int r = atoi(v);
  return r >= 1 && r <= ROLLEN_MAX ? r : 0;
}

// POST /konto/freigeben  code=1234&rolle=0..4  bzw.  POST /konto/ablehnen
static esp_err_t freigeben_handler(httpd_req_t *req, bool ja) {
  if (!erlaubt(req, "konten")) return ESP_OK;
  char inhalt[100], code[8] = "", rolle[8] = "0";
  if (!inhaltLesen(req, inhalt, sizeof(inhalt))) return fehler(req, "400 Bad Request", "zu gross");
  urlWert(inhalt, "code", code, sizeof(code));
  urlWert(inhalt, "rolle", rolle, sizeof(rolle));
  xSemaphoreTake(ksperre, portMAX_DELAY);
  const char *f = nullptr;
  bool doppelt;
  Anfrage *a = anfrageVonCode(code, &doppelt);
  if (doppelt && ja) f = "Code doppelt - Anfrage ablehnen und neu koppeln";
  else if (doppelt) {                           // ablehnen geht auch bei doppeltem Code: dann beide
    for (auto &x : anfragen)
      if (anfrageGilt(x) && !strcmp(x.code, code)) x.da = false;
    tasterLedAnfrage(anfragenOffen() > 0);
  } else if (!a) f = "Code passt nicht";
  else if (!ja) {
    a->da = false;
    tasterLedAnfrage(anfragenOffen() > 0);
  } else {
    uint8_t r = rolleAusText(rolle);
    if (r != 0 && aufruferRolle != CHEF && r == CHEF) r = 0;
    f = freigeben(*a, r == CHEF ? 0 : r, false);
  }
  xSemaphoreGive(ksperre);
  return f ? fehler(req, "409 Conflict", f) : ok(req);
}

// POST /konto/rolle  id=1..4&name=…&rechte=fotos,klima  bzw.  id=…&weg=1 – nur der Chef
static esp_err_t rolle_handler(httpd_req_t *req) {
  if (!erlaubt(req, "chef")) return ESP_OK;
  char inhalt[400], v[300], name[40];
  if (!inhaltLesen(req, inhalt, sizeof(inhalt)) || !urlWert(inhalt, "id", v, sizeof(v))) return fehler(req, "400 Bad Request", "id fehlt");
  int id = atoi(v);
  if (id < 1 || id > ROLLEN_MAX) return fehler(req, "400 Bad Request", "id 1-4");
  xSemaphoreTake(ksperre, portMAX_DELAY);
  Rolle &r = rollen[id - 1];
  if (urlWert(inhalt, "weg", v, sizeof(v)) && !strcmp(v, "1")) {
    r.da = false;
    for (int i = 0; i < kontenN; i++)
      if (konten[i].rolle == id) konten[i].rolle = 0;
  } else {
    if (urlWert(inhalt, "name", name, sizeof(name))) {
      if (!nameGut(name) || strlen(name) > 24) {
        xSemaphoreGive(ksperre);
        return fehler(req, "400 Bad Request", "name ungueltig");
      }
      strcpy(r.name, name);
    } else if (!r.da) {
      snprintf(r.name, sizeof(r.name), "Rolle %d", id);
    }
    if (urlWert(inhalt, "rechte", v, sizeof(v))) {
      r.rechte = 0;
      for (char *t = strtok(v, ","); t; t = strtok(nullptr, ",")) {
        int nr = rechtNr(t);
        if (nr >= 0) r.rechte |= 1 << nr;
      }
    }
    r.da = true;
  }
  speichern();
  xSemaphoreGive(ksperre);
  return ok(req);
}

// POST /konto/konto  name=…&rolle=0..4|chef[&neu=<neuer Name>]  bzw.  name=…&weg=1
// Chef übergeben (rolle=chef) und den Chef ändern darf nur der Chef; sonst reicht das Recht „Konten“. Das Chef-Konto
// löschen kann nur FloraSpec mit dem Kamera-Passwort (danach wird das nächste per BOOT-Taster freigegebene Handy Chef).
static esp_err_t konto_handler(httpd_req_t *req) {
  if (!erlaubt(req, "konten")) return ESP_OK;
  char inhalt[300], name[40], v[40];
  if (!inhaltLesen(req, inhalt, sizeof(inhalt)) || !urlWert(inhalt, "name", name, sizeof(name)) || !nameGut(name))
    return fehler(req, "400 Bad Request", "name fehlt");
  const char *f = nullptr;
  xSemaphoreTake(ksperre, portMAX_DELAY);
  Konto *k = kontoSuchen(name);
  bool chef = aufruferRolle == CHEF;
  if (k && k->rolle == CHEF && !chef) f = "nur der Chef";
  else if (k && !rolleVerwaltbar(k->rolle)) f = "Keine Berechtigung fuer dieses Konto";
  else if (urlWert(inhalt, "weg", v, sizeof(v)) && !strcmp(v, "1")) {
    if (!k) f = "Konto unbekannt";
    else if (k->rolle == CHEF && !aufruferPasswort) f = "erst Chef uebergeben";   // FloraSpec (Kamera-Passwort) darf
    else {
      for (int i = geraeteN - 1; i >= 0; i--)
        if (!strcmp(geraete[i].konto, k->name)) memmove(&geraete[i], &geraete[i + 1], (--geraeteN - i) * sizeof(Geraet));
      int i = k - konten;
      memmove(&konten[i], &konten[i + 1], (--kontenN - i) * sizeof(Konto));
    }
  } else {
    if (!k) {
      if (kontenN >= KONTEN_MAX) f = "zu viele Konten";
      else {
        k = &konten[kontenN++];
        memset(k, 0, sizeof(*k));
        strcpy(k->name, name);
      }
    }
    if (!f && urlWert(inhalt, "rolle", v, sizeof(v))) {
      uint8_t r = rolleAusText(v);
      if (r == CHEF) {
        if (!chef) f = "nur der Chef";
        else {
          for (int i = 0; i < kontenN; i++)
            if (konten[i].rolle == CHEF) konten[i].rolle = 0;      // es gibt nur einen Chef
          k->rolle = CHEF;
        }
      } else if (k->rolle == CHEF) {
        f = "erst Chef uebergeben";
      } else if (r && !rollen[r - 1].da) {
        f = "Rolle unbekannt";
      } else if (!rolleVerwaltbar(r)) {
        f = "Keine Berechtigung fuer diese Rolle";
      } else if (r && r != k->rolle && mitgliederVonRolle(r) >= 20) {
        f = "Rolle voll";
      } else {
        k->rolle = r;
      }
    }
    if (!f && urlWert(inhalt, "neu", v, sizeof(v))) {
      if (!nameGut(v) || kontoSuchen(v)) f = "neuer Name ungueltig oder vergeben";
      else {
        for (int i = 0; i < geraeteN; i++)
          if (!strcmp(geraete[i].konto, k->name)) strcpy(geraete[i].konto, v);
        strcpy(k->name, v);
      }
    }
  }
  if (!f) speichern();
  xSemaphoreGive(ksperre);
  return f ? fehler(req, "409 Conflict", f) : ok(req);
}

// POST /konto/geraet_weg  id=<8 Hex aus der Liste> – Gerät entfernen. Ohne id: das anfragende Gerät meldet sich ab.
static esp_err_t geraet_weg_handler(httpd_req_t *req) {
  if (!erlaubt(req, "")) return ESP_OK;
  char inhalt[100], id[12] = "", h[9];
  if (!inhaltLesen(req, inhalt, sizeof(inhalt))) return fehler(req, "400 Bad Request", "zu gross");
  urlWert(inhalt, "id", id, sizeof(id));
  char kopf[100] = "";
  httpd_req_get_hdr_value_str(req, "Authorization", kopf, sizeof(kopf));
  const char *f = "Geraet unbekannt";
  xSemaphoreTake(ksperre, portMAX_DELAY);
  for (int i = 0; i < geraeteN; i++) {
    hex(geraete[i].hash, 4, h);
    bool selbst = !id[0] && !strncmp(kopf, "Token ", 6) && geraetVonToken(kopf + 6) == &geraete[i];
    if (!selbst && (!id[0] || strcmp(id, h))) continue;
    Konto *k = kontoSuchen(geraete[i].konto);
    if (!selbst && !darf(aufruferRolle, "konten")) f = "Keine Berechtigung";
    else if (!selbst && k && k->rolle == CHEF && aufruferRolle != CHEF) f = "nur der Chef";
    else if (!selbst && k && !rolleVerwaltbar(k->rolle)) f = "Keine Berechtigung fuer dieses Konto";
    else {
      memmove(&geraete[i], &geraete[i + 1], (--geraeteN - i) * sizeof(Geraet));
      speichern();
      f = nullptr;
    }
    break;
  }
  xSemaphoreGive(ksperre);
  return f ? fehler(req, "409 Conflict", f) : ok(req);
}

static esp_err_t konto_verteiler(httpd_req_t *req) {
  if (!verbundIstServer() || !geladen) return httpd_resp_send_404(req);
  const char *u = req->uri + 7;                  // nach „/konto/“
  size_t l = strcspn(u, "?");
  auto ist = [&](const char *n) { return strlen(n) == l && !strncmp(u, n, l); };
  if (req->method == HTTP_POST) {
    if (ist("koppeln")) return koppeln(req);
    if (ist("freigeben")) return freigeben_handler(req, true);
    if (ist("ablehnen")) return freigeben_handler(req, false);
    if (ist("rolle")) return rolle_handler(req);
    if (ist("konto")) return konto_handler(req);
    if (ist("geraet_weg")) return geraet_weg_handler(req);
  } else {
    if (ist("ich")) return ich(req);
    if (ist("liste")) return liste(req);
  }
  return httpd_resp_send_404(req);
}

// ------------------------------------------------------------------ Start

void kontenStart() {
  ksperre = xSemaphoreCreateMutex();
  konten = (Konto *)ps_calloc(KONTEN_MAX, sizeof(Konto));
  geraete = (Geraet *)ps_calloc(GERAETE_MAX, sizeof(Geraet));
  if (!konten || !geraete || !pufferHatSd()) return;
  xSemaphoreTake(ksperre, portMAX_DELAY);
  laden();
  xSemaphoreGive(ksperre);
  geladen = true;
  xTaskCreate(kontenAufgabe, "konten", 4096, nullptr, 1, nullptr);
}

int kontenDiagnoseJson(char *p, size_t n) {
  return snprintf(p, n, "\"konten\":%d,\"geraete\":%d,\"chef_da\":%d", geladen ? kontenN : 0, geladen ? geraeteN : 0,
                  geladen && chefDa() ? 1 : 0);
}

void kontenWerkReset() {
  fs::FS *fs = pufferSpeicherFs();
  if (!fs || !pufferHatSd()) return;
  dateiSperren();
  fs->remove(KONTEN_DATEI);
  dateiFreigeben();
}

void kontenHandlerRegistrieren(httpd_handle_t server) {
  static const httpd_uri_t uris[] = {
    {.uri = "/konto/*", .method = HTTP_GET, .handler = konto_verteiler, .user_ctx = NULL},
    {.uri = "/konto/*", .method = HTTP_POST, .handler = konto_verteiler, .user_ctx = NULL},
  };
  for (auto &u : uris)
    if (httpd_register_uri_handler(server, &u) != ESP_OK) diagFehler("server_start", u.uri);
}
