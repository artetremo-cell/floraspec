// FloraSpec Display – Anzeige für FloraSpec auf dem „Cheap Yellow Display“ (ESP32-2432S028R: ILI9341 320x240,
// XPT2046-Touch, klassischer ESP32 mit 4 MB Flash). Teil von FloraSpec (yingasamo, mit Claude), Lizenz wie das Repo.
//
// - Zeigt je Kamera eine Seite: Vorschaubild, Temperatur, Luftfeuchte und VPD (farbig wie in FloraSpec) und die
//   übrigen Sensoren dieser Kamera (Bodenfeuchte, Werte je Pflanze). Antippen = nächste Kamera; nach der letzten
//   Kamera folgt die Liste aller Sensoren, dann wieder die erste Kamera.
// - Das Display holt nichts selbst: FloraSpec schickt jede Minute die Werte (POST /daten) und, wenn sich ein Foto
//   geändert hat, das Vorschaubild (POST /bild?id=…). Jede Sendung ist mit dem Schlüssel signiert, den FloraSpec beim
//   Einrichten per USB erzeugt hat (HMAC-SHA256 über Methode, Pfad, Zeit und SHA-256 des Inhalts); ältere oder
//   wiederholte Sendungen (Zeit nicht neuer als die letzte) werden abgelehnt. Ohne Schlüssel: keine Anzeige von Daten.
// - Keine Zugangsdaten in der Firmware: Name, WLAN und Schlüssel stehen in der Partition „floraspec“, die FloraSpec beim
//   Einrichten schreibt (gleicher Aufbau wie bei den Kameras, siehe firmware/FloraSpecCam/konfig.cpp).
// - Anzeige geht nach der in FloraSpec eingestellten Zeit (Standard 5 Min.) ohne Berührung aus. BOOT-Knopf kurz
//   drücken = aus/an, Antippen weckt. BOOT dreimal schnell = Bild um 180° drehen (USB-Kabel links oder rechts;
//   bleibt gespeichert, Touch wird mitgedreht). Flackerfrei: der Bildschirm wird in fünf Streifen erst in einen Speicher
//   gezeichnet und dann in einem Rutsch übertragen (nie erst löschen, dann malen).
// - Firmware-Update über WLAN (ab display-2; display-3 = erster Test des WLAN-Updates): POST /ota. Kopfzeilen X-Zeit, X-Sha256 (SHA-256 der Firmware) und
//   X-Signatur = HMAC über "POST /ota\n<zeit>\n<sha256>" – wird geprüft, BEVOR etwas geschrieben wird. Die Firmware
//   landet im freien App-Bereich, erst bei passender Prüfsumme wird sie Start-Firmware. Konfiguration bleibt erhalten.
//   Ab display-4 zusätzlich X-FloraSpec-Signatur: ECDSA-Signatur des Releases (signatur_schluessel.h), sonst abgelehnt.
// - USB-Konsole 115200 Baud: info, tipp, knopf, drehen, bild (Bildschirmfoto für Tests).
#define LGFX_USE_V1
#include <LovyanGFX.hpp>
#include <WiFi.h>
#include <ESPmDNS.h>
#include <LittleFS.h>
#include <ArduinoJson.h>
#include <esp_partition.h>
#include <esp_wifi.h>
#include <Preferences.h>
#include <esp_ota_ops.h>
#include "signatur_schluessel.h"
#include "SHA2Builder.h"
#include <sys/time.h>
#include <time.h>
#include <vector>
#include "schriften.h"

#define VERSION "display-5"

// ---------- Display ----------
class LGFX : public lgfx::LGFX_Device {
  lgfx::Panel_ILI9341 panel; lgfx::Bus_SPI bus; lgfx::Light_PWM light;
public:
  LGFX() {
    { auto c = bus.config(); c.spi_host = SPI2_HOST; c.spi_mode = 0; c.freq_write = 40000000; c.freq_read = 16000000;
      c.pin_sclk = 14; c.pin_mosi = 13; c.pin_miso = 12; c.pin_dc = 2; bus.config(c); panel.setBus(&bus); }
    { auto c = panel.config(); c.pin_cs = 15; c.pin_rst = -1; c.pin_busy = -1; c.panel_width = 240; c.panel_height = 320;
      c.readable = true; c.invert = false; c.rgb_order = false; c.bus_shared = false; panel.config(c); }
    { auto c = light.config(); c.pin_bl = 21; c.invert = false; c.freq = 44100; c.pwm_channel = 7; light.config(c); panel.setLight(&light); }
    setPanel(&panel);
  }
};
LGFX lcd;
LGFX_Sprite band(&lcd);
const int BAND_H = 48, BAENDER = 5;           // 5 Streifen à 320 x 48 Pixel

// Farben (wie FloraSpec Guard)
const uint16_t HINTERGRUND = 0x0841, KACHEL = 0x18E3, KOPF = 0x10A2, TEXT = TFT_WHITE, GEDIMMT = 0x8410;
const uint16_t GRUEN = 0x2E89, GELB = 0xFE60, ROT = 0xE8E4, BLAU = 0x3D9F;

// ---------- Touch (XPT2046 per Bit-Bang, Kalibrierung vom FloraSpec-Guard-Kopf) ----------
const int T_CLK = 25, T_MOSI = 32, T_MISO = 39, T_CS = 33;
const float KX = -0.0896, DX = 331.5, KY = -0.0671, DY = 256.7;
uint16_t xptRaw(uint8_t cmd) {
  for (int i = 7; i >= 0; i--) { digitalWrite(T_MOSI, (cmd >> i) & 1); digitalWrite(T_CLK, LOW); delayMicroseconds(5); digitalWrite(T_CLK, HIGH); delayMicroseconds(5); }
  digitalWrite(T_MOSI, LOW); digitalWrite(T_CLK, LOW);
  uint16_t v = 0;
  for (int i = 15; i >= 0; i--) { digitalWrite(T_CLK, HIGH); delayMicroseconds(5); digitalWrite(T_CLK, LOW); delayMicroseconds(5); v |= digitalRead(T_MISO) << i; }
  return v >> 4;
}
int median5(uint8_t cmd, int& spanne) {
  int v[5]; for (int i = 0; i < 5; i++) v[i] = xptRaw(cmd);
  for (int i = 1; i < 5; i++) for (int j = i; j > 0 && v[j] < v[j - 1]; j--) { int t = v[j]; v[j] = v[j - 1]; v[j - 1] = t; }
  spanne = v[3] - v[1]; return v[2];
}
bool gedreht = false;                         // Bild um 180° gedreht (Rotation 3 statt 1), gespeichert im NVS
bool beruehrt(int& sx, int& sy) {
  digitalWrite(T_CS, LOW);
  int z = xptRaw(0xB1) + 4095 - xptRaw(0xC1);
  bool ok = z >= 600;
  if (ok) {
    int sa, sb; int a = median5(0x91, sa), b = median5(0xD1, sb);
    int z2 = xptRaw(0xB1) + 4095 - xptRaw(0xC0);
    if (z2 < 600 || sa > 40 || sb > 40) ok = false;
    else {
      sx = constrain((int)(KX * a + DX), 0, 319); sy = constrain((int)(KY * b + DY), 0, 239);
      if (gedreht) { sx = 319 - sx; sy = 239 - sy; }
    }
  } else xptRaw(0xD0);
  digitalWrite(T_CS, HIGH);
  return ok;
}

// ---------- Konfiguration aus der Partition „floraspec“ ----------
// "PLNT" | Version (u16) | Länge n (u32) | Einträge | CRC32. Eintrag: Typ (u8) | Länge (u16) | Daten.
// Typen: 1 Name, 2 WLAN-Name, 3 WLAN-Passwort, 8 Schlüssel (32 Byte).
struct { char name[33] = ""; char ssid[33] = ""; char pw[65] = ""; uint8_t schluessel[32]; bool ok = false; } konfig;

uint32_t crc32(const uint8_t* d, size_t n, uint32_t crc = 0xFFFFFFFF) {
  for (size_t i = 0; i < n; i++) { crc ^= d[i]; for (int k = 0; k < 8; k++) crc = (crc >> 1) ^ (0xEDB88320 & (0 - (crc & 1))); }
  return crc;
}
void textKopieren(char* ziel, size_t platz, const uint8_t* d, size_t n) { size_t m = n < platz - 1 ? n : platz - 1; memcpy(ziel, d, m); ziel[m] = 0; }
bool konfigLaden() {
  const esp_partition_t* p = esp_partition_find_first(ESP_PARTITION_TYPE_DATA, (esp_partition_subtype_t)0x40, "floraspec");
  if (!p) return false;
  uint8_t kopf[10];
  if (esp_partition_read(p, 0, kopf, sizeof kopf) != ESP_OK || memcmp(kopf, "PLNT", 4)) return false;
  uint16_t version = kopf[4] | (kopf[5] << 8);
  uint32_t n = kopf[6] | (kopf[7] << 8) | (kopf[8] << 16) | ((uint32_t)kopf[9] << 24);
  if (version != 1 || n > p->size - 14) return false;
  uint8_t* b = (uint8_t*)malloc(n + 4);
  if (!b) return false;
  bool gut = esp_partition_read(p, 10, b, n + 4) == ESP_OK;
  uint32_t soll = b[n] | (b[n + 1] << 8) | (b[n + 2] << 16) | ((uint32_t)b[n + 3] << 24);
  gut = gut && ((crc32(b, n, crc32(kopf, sizeof kopf)) ^ 0xFFFFFFFF) == soll);
  bool schluesselDa = false;
  for (size_t i = 0; gut && i + 3 <= n;) {
    uint8_t typ = b[i]; size_t l = b[i + 1] | (b[i + 2] << 8); const uint8_t* d = b + i + 3;
    if (i + 3 + l > n) { gut = false; break; }
    if (typ == 1) textKopieren(konfig.name, sizeof konfig.name, d, l);
    else if (typ == 2) textKopieren(konfig.ssid, sizeof konfig.ssid, d, l);
    else if (typ == 3) textKopieren(konfig.pw, sizeof konfig.pw, d, l);
    else if (typ == 8 && l == 32) { memcpy(konfig.schluessel, d, 32); schluesselDa = true; }
    i += 3 + l;
  }
  memset(b, 0, n + 4); free(b);
  konfig.ok = gut && schluesselDa && konfig.name[0] && konfig.ssid[0];
  return konfig.ok;
}

// ---------- gemeinsam zwischen Netz-Task (Kern 0) und Anzeige (Kern 1) ----------
SemaphoreHandle_t sperre;                     // schützt neuDoc und das Dateisystem
JsonDocument* neuDoc = nullptr;               // vom Netz-Task fertig gelesene Daten, Anzeige übernimmt sie
volatile bool bildNeu = false, wlanOk = false, kontaktJe = false;
volatile uint32_t kontaktMs = 0;
char ipText[20] = "";

// ---------- Netz: kleiner eigener HTTP-Server (feste Grenzen und Zeitlimits, ein Client hängt nichts auf) ----------
WiFiServer server(80);
uint32_t letzteZeit = 0;                      // Zeit der letzten angenommenen Sendung (gegen Wiederholung)
uint32_t gesicherteZeit = 0;                  // ab display-5/display7b-6: letzteZeit übersteht einen Neustart
// Wiederholschutz dauerhaft: bei jedem Update sofort, sonst höchstens stündlich in den Flash (schont ihn). Ohne das
// ließe sich nach einem Neustart eine mitgeschnittene alte Sendung wiederholen – bei /ota eine ältere Firmware.
void zeitMerken(uint32_t zeit, bool sofort) {
  letzteZeit = zeit;
  if (!sofort && zeit - gesicherteZeit < 3600) return;
  Preferences p; p.begin("anzeige", false); p.putULong("zeit", zeit); p.end();
  gesicherteZeit = zeit;
}

bool zeileLesen(WiFiClient& c, char* buf, size_t max, uint32_t bis) {
  size_t n = 0;
  while ((int32_t)(millis() - bis) < 0) {
    int ch = c.read();
    if (ch < 0) { if (!c.connected()) return false; delay(2); continue; }
    if (ch == '\r') continue;
    if (ch == '\n') { buf[n] = 0; return true; }
    if (n + 1 >= max) return false;
    buf[n++] = (char)ch;
  }
  return false;
}
void antwort(WiFiClient& c, int code, const char* status, const String& inhalt, const char* typ = "application/json") {
  c.printf("HTTP/1.1 %d %s\r\nContent-Type: %s\r\nContent-Length: %u\r\nConnection: close\r\nCache-Control: no-store\r\n\r\n",
           code, status, typ, (unsigned)inhalt.length());
  c.print(inhalt);
}
void hexText(const uint8_t* d, size_t n, char* aus) { static const char* H = "0123456789abcdef"; for (size_t i = 0; i < n; i++) { aus[2 * i] = H[d[i] >> 4]; aus[2 * i + 1] = H[d[i] & 15]; } aus[2 * n] = 0; }
void sha256(const uint8_t* d, size_t n, uint8_t aus[32]) { SHA256Builder b; b.begin(); b.add(d, n); b.calculate(); b.getBytes(aus); }
// HMAC-SHA256 (RFC 2104) mit dem 32-Byte-Schlüssel aus der Konfiguration
void hmac256(const uint8_t* d, size_t n, uint8_t aus[32]) {
  uint8_t ipad[64], opad[64], innen[32];
  for (int i = 0; i < 64; i++) { uint8_t k = i < 32 ? konfig.schluessel[i] : 0; ipad[i] = k ^ 0x36; opad[i] = k ^ 0x5c; }
  SHA256Builder a; a.begin(); a.add(ipad, 64); a.add(d, n); a.calculate(); a.getBytes(innen);
  SHA256Builder b; b.begin(); b.add(opad, 64); b.add(innen, 32); b.calculate(); b.getBytes(aus);
}
bool signaturHashOk(const char* pfad, uint32_t zeit, const char* hx, const char* sig) {
  if (strlen(sig) != 64 || strlen(hx) != 64) return false;
  String nachricht = String("POST ") + pfad + "\n" + String(zeit) + "\n" + hx;
  uint8_t mac[32]; char soll[65];
  hmac256((const uint8_t*)nachricht.c_str(), nachricht.length(), mac); hexText(mac, 32, soll);
  uint8_t diff = 0; for (int i = 0; i < 64; i++) diff |= (uint8_t)(soll[i] ^ tolower((unsigned char)sig[i]));
  return diff == 0;
}
bool signaturOk(const char* pfad, uint32_t zeit, const uint8_t* inhalt, size_t laenge, const char* sig) {
  uint8_t h[32]; char hx[65];
  sha256(inhalt, laenge, h); hexText(h, 32, hx);
  return signaturHashOk(pfad, zeit, hx, sig);
}
volatile int otaProzent = -1;                 // läuft ein Update: 0–100 (Anzeige), sonst -1
// Firmware-Update: Kopf ist schon gelesen und geprüft; Inhalt direkt in den freien App-Bereich schreiben.
void otaEmpfangen(WiFiClient& c, size_t laenge, const char* sollHash) {
  const esp_partition_t* ziel = esp_ota_get_next_update_partition(nullptr);
  if (!ziel || laenge < 100000 || laenge > ziel->size) return antwort(c, 413, "Too Large", "{\"fehler\":\"Größe passt nicht\"}");
  esp_ota_handle_t ota;
  if (esp_ota_begin(ziel, laenge, &ota) != ESP_OK) return antwort(c, 500, "Error", "{\"fehler\":\"esp_ota_begin\"}");
  uint8_t* puffer = (uint8_t*)malloc(4096);
  if (!puffer) { esp_ota_abort(ota); return antwort(c, 503, "No Memory", "{}"); }
  Serial.printf("Firmware-Update: %u Bytes\n", (unsigned)laenge);
  otaProzent = 0;
  SHA256Builder sha; sha.begin();
  size_t da = 0; bool ok = true; uint32_t bis = millis() + 180000, still = millis();
  while (da < laenge) {
    if ((int32_t)(millis() - bis) >= 0 || millis() - still > 20000) { ok = false; break; }
    int n = c.read(puffer, laenge - da < 4096 ? laenge - da : 4096);
    if (n <= 0) { if (!c.connected() && !c.available()) { ok = false; break; } delay(2); continue; }
    if (esp_ota_write(ota, puffer, n) != ESP_OK) { ok = false; break; }
    sha.add(puffer, n); da += n; still = millis();
    otaProzent = (int)(da * 100 / laenge);
  }
  free(puffer);
  if (!ok) { esp_ota_abort(ota); otaProzent = -1; Serial.println("Update abgebrochen"); return antwort(c, 400, "Bad Request", "{\"fehler\":\"Übertragung abgebrochen\"}"); }
  sha.calculate(); char ist[65]; sha.getChars(ist);
  if (strcasecmp(ist, sollHash)) { esp_ota_abort(ota); otaProzent = -1; return antwort(c, 400, "Bad Request", "{\"fehler\":\"Prüfsumme falsch\"}"); }
  if (esp_ota_end(ota) != ESP_OK || esp_ota_set_boot_partition(ziel) != ESP_OK) { otaProzent = -1; return antwort(c, 400, "Bad Request", "{\"fehler\":\"Firmware ungültig\"}"); }
  antwort(c, 200, "OK", "{\"ok\":true,\"neustart\":true}");
  c.flush(); delay(500); c.stop();
  Serial.println("Firmware-Update übernommen – Neustart");
  delay(1000);
  ESP.restart();
}
bool bildIdOk(const char* id) {
  size_t n = strlen(id); if (n < 8 || n > 16) return false;
  for (size_t i = 0; i < n; i++) if (!isxdigit((unsigned char)id[i]) || isupper((unsigned char)id[i])) return false;
  return true;
}
String bildPfad(const char* id) { return String("/b/") + id + ".jpg"; }

void anfrage(WiFiClient& c) {
  uint32_t bis = millis() + 5000;
  char zeile[300];
  if (!zeileLesen(c, zeile, sizeof zeile, bis)) return;
  char methode[8] = "", pfad[64] = "";
  if (sscanf(zeile, "%7s %63s", methode, pfad) != 2) return antwort(c, 400, "Bad Request", "{}");
  size_t laenge = 0; bool laengeDa = false; uint32_t zeit = 0; char sig[72] = "", hash[72] = "", fwSig[200] = "";
  for (;;) {
    if (!zeileLesen(c, zeile, sizeof zeile, bis)) return;
    if (!zeile[0]) break;
    if (!strncasecmp(zeile, "Content-Length:", 15)) { laenge = strtoul(zeile + 15, nullptr, 10); laengeDa = true; }
    else if (!strncasecmp(zeile, "X-Zeit:", 7)) zeit = strtoul(zeile + 7, nullptr, 10);
    else if (!strncasecmp(zeile, "X-Signatur:", 11)) { const char* p = zeile + 11; while (*p == ' ') p++; strncpy(sig, p, sizeof sig - 1); }
    else if (!strncasecmp(zeile, "X-Sha256:", 9)) { const char* p = zeile + 9; while (*p == ' ') p++; strncpy(hash, p, sizeof hash - 1); }
    else if (!strncasecmp(zeile, "X-FloraSpec-Signatur:", 21)) { const char* p = zeile + 21; while (*p == ' ') p++; strncpy(fwSig, p, sizeof fwSig - 1); }
  }
  if (!strcmp(methode, "GET")) {
    if (!strcmp(pfad, "/status")) {
      JsonDocument d; d["geraet"] = "floraspec-display"; d["version"] = VERSION; d["name"] = konfig.name;
      d["eingerichtet"] = konfig.ok; d["laufzeit_s"] = millis() / 1000; d["rssi"] = WiFi.RSSI(); d["ota"] = 1;
      d["gedreht"] = gedreht;
      String t; serializeJson(d, t); return antwort(c, 200, "OK", t);
    }
    if (!strcmp(pfad, "/")) return antwort(c, 200, "OK", "FloraSpec Display " VERSION "\n", "text/plain; charset=utf-8");
    return antwort(c, 404, "Not Found", "{}");
  }
  if (strcmp(methode, "POST")) return antwort(c, 405, "Method Not Allowed", "{}");
  if (!strcmp(pfad, "/ota")) {
    if (!konfig.ok) return antwort(c, 503, "Not Configured", "{}");
    for (char* p = hash; *p; p++) *p = tolower((unsigned char)*p);
    if (!signaturHashOk("/ota", zeit, hash, sig)) { Serial.println("Update mit falscher Signatur abgelehnt"); return antwort(c, 401, "Unauthorized", "{}"); }
    if (zeit <= letzteZeit) return antwort(c, 409, "Old", "{}");
    zeitMerken(zeit, true);
    if (!laengeDa) return antwort(c, 411, "Length Required", "{}");
    // ab display-4: nur signierte FloraSpec-Firmware (signatur_schluessel.h) – geprüft, bevor geschrieben wird
    if (!firmwareSignaturOk(hash, fwSig)) { Serial.println("Update ohne gültige Firmware-Signatur abgelehnt"); return antwort(c, 403, "Forbidden", "{\"fehler\":\"Firmware nicht signiert\"}"); }
    return otaEmpfangen(c, laenge, hash);
  }
  bool istDaten = !strcmp(pfad, "/daten"), istBild = !strncmp(pfad, "/bild?id=", 9);
  if (!istDaten && !istBild) return antwort(c, 404, "Not Found", "{}");
  if (!konfig.ok) return antwort(c, 503, "Not Configured", "{}");
  if (istBild && !bildIdOk(pfad + 9)) return antwort(c, 400, "Bad Request", "{}");
  size_t grenze = istDaten ? 32768 : 49152;
  if (!laengeDa || laenge == 0 || laenge > grenze) return antwort(c, 413, "Too Large", "{}");
  uint8_t* inhalt = (uint8_t*)malloc(laenge + 1);
  if (!inhalt) return antwort(c, 503, "No Memory", "{}");
  size_t da = 0;
  while (da < laenge && (int32_t)(millis() - bis) < 0) {
    int n = c.read(inhalt + da, laenge - da);
    if (n > 0) da += n; else { if (!c.connected()) break; delay(2); }
  }
  if (da < laenge) { free(inhalt); return; }
  inhalt[laenge] = 0;
  if (!signaturOk(pfad, zeit, inhalt, laenge, sig)) { free(inhalt); Serial.println("Sendung mit falscher Signatur abgelehnt"); return antwort(c, 401, "Unauthorized", "{}"); }
  if (zeit <= letzteZeit) { free(inhalt); return antwort(c, 409, "Old", "{}"); }
  zeitMerken(zeit, false);
  struct timeval tv = { (time_t)zeit, 0 }; settimeofday(&tv, nullptr);
  kontaktMs = millis(); kontaktJe = true;
  if (istDaten) {
    JsonDocument* d = new JsonDocument();
    if (deserializeJson(*d, (const char*)inhalt, laenge) || !(*d)["seiten"].is<JsonArray>()) { delete d; free(inhalt); return antwort(c, 400, "Bad Request", "{}"); }
    free(inhalt);
    JsonDocument a; JsonArray fehlt = a["fehlt"].to<JsonArray>();
    std::vector<String> benutzt;
    xSemaphoreTake(sperre, portMAX_DELAY);
    for (JsonObject s : (*d)["seiten"].as<JsonArray>()) {
      const char* id = s["bild"] | "";
      if (!bildIdOk(id)) continue;
      benutzt.push_back(String(id) + ".jpg");
      if (!LittleFS.exists(bildPfad(id))) fehlt.add(id);
    }
    File ordner = LittleFS.open("/b");          // alte Vorschaubilder aufräumen
    std::vector<String> weg;
    if (ordner) for (File f = ordner.openNextFile(); f; f = ordner.openNextFile()) {
      String n = f.name(); f.close();
      if (std::find(benutzt.begin(), benutzt.end(), n) == benutzt.end()) weg.push_back("/b/" + n);
    }
    for (auto& w : weg) LittleFS.remove(w);
    JsonDocument* alt = neuDoc; neuDoc = d;
    xSemaphoreGive(sperre);
    delete alt;
    String t; serializeJson(a, t); return antwort(c, 200, "OK", t);
  }
  // Vorschaubild (JPEG, 192 x 144)
  if (laenge < 4 || inhalt[0] != 0xFF || inhalt[1] != 0xD8) { free(inhalt); return antwort(c, 400, "Bad Request", "{}"); }
  xSemaphoreTake(sperre, portMAX_DELAY);
  File f = LittleFS.open("/b/neu.tmp", "w");
  bool ok = f && f.write(inhalt, laenge) == laenge;
  if (f) f.close();
  if (ok) { LittleFS.remove(bildPfad(pfad + 9)); ok = LittleFS.rename("/b/neu.tmp", bildPfad(pfad + 9)); }
  else LittleFS.remove("/b/neu.tmp");
  xSemaphoreGive(sperre);
  free(inhalt);
  if (!ok) return antwort(c, 507, "Storage Full", "{}");
  bildNeu = true;
  antwort(c, 200, "OK", "{\"ok\":true}");
}

void netzTask(void*) {
  WiFi.setHostname(konfig.name);
  WiFi.mode(WIFI_STA);
  esp_wifi_set_country_code("DE", true);      // Kanäle 1–13 (FritzBox funkt evtl. auf 13)
  WiFi.setSleep(false);                        // eingehende Sendungen ohne Verzögerung annehmen
  WiFi.setAutoReconnect(true);
  WiFi.setScanMethod(WIFI_ALL_CHANNEL_SCAN);   // bei Repeater/Mesh den stärksten Zugangspunkt nehmen, nicht den ersten
  WiFi.setSortMethod(WIFI_CONNECT_AP_BY_SIGNAL);
  WiFi.begin(konfig.ssid, konfig.pw);
  bool serverAn = false, mdnsAn = false; uint32_t versuch = millis(), schwachSeit = 0;
  for (;;) {
    if (WiFi.status() == WL_CONNECTED) {
      if (!wlanOk) { strncpy(ipText, WiFi.localIP().toString().c_str(), sizeof ipText - 1); Serial.printf("WLAN verbunden: %s (%d dBm)\n", ipText, WiFi.RSSI()); }
      wlanOk = true;
      if (!serverAn) { server.begin(); serverAn = true; }
      if (!mdnsAn) { mdnsAn = MDNS.begin(konfig.name); if (mdnsAn) MDNS.addService("http", "tcp", 80); }
      WiFiClient c = server.accept();
      if (c) { anfrage(c); c.flush(); c.stop(); }
      // Der ESP32 wechselt von selbst nie den Zugangspunkt. Ist das Signal 3 Minuten lang schwach (unter -80 dBm),
      // nach einem um mindestens 8 dB stärkeren Zugangspunkt desselben WLANs suchen und dorthin wechseln.
      int rssi = WiFi.RSSI();
      if (rssi > -80) schwachSeit = 0;
      else if (!schwachSeit) schwachSeit = millis();
      else if (millis() - schwachSeit > 180000) {
        schwachSeit = 0;
        int n = WiFi.scanNetworks(false, false, false, 120), best = -1;
        for (int i = 0; i < n; i++)
          if (WiFi.SSID(i) == konfig.ssid && WiFi.RSSI(i) >= rssi + 8 && (best < 0 || WiFi.RSSI(i) > WiFi.RSSI(best))) best = i;
        if (best >= 0) {
          Serial.printf("WLAN schwach (%d dBm), wechsle zu %s (%d dBm)\n", rssi, WiFi.BSSIDstr(best).c_str(), WiFi.RSSI(best));
          uint8_t bssid[6]; memcpy(bssid, WiFi.BSSID(best), 6); int kanal = WiFi.channel(best);
          WiFi.scanDelete();
          WiFi.disconnect(); WiFi.begin(konfig.ssid, konfig.pw, kanal, bssid);
          versuch = millis(); wlanOk = false;
        } else WiFi.scanDelete();
      }
    } else {
      wlanOk = false;
      if (millis() - versuch > 20000) { versuch = millis(); WiFi.disconnect(); WiFi.begin(konfig.ssid, konfig.pw); }
    }
    vTaskDelay(pdMS_TO_TICKS(10));
  }
}

// ---------- Anzeige ----------
JsonDocument* doc = nullptr;                  // aktuelle Daten (nur Anzeige-Schleife)
int seite = 0;
bool anzeigeAn = true;
uint32_t letzteAktion = 0;
uint8_t helligkeit = 200; int ausMin = 5;
uint8_t* bildDaten = nullptr; size_t bildLaenge = 0; String bildId;   // Vorschaubild der aktuellen Seite
const int ZEILEN_ALLE = 6;                    // Zeilen je Seite „Alle Sensoren“
const int BX = 4, BY = 28, BW = 192, BH = 144; // Vorschaubild
const int KX0 = 200, KW = 116;                // Wert-Kacheln rechts daneben

const char* txt(const char* k, const char* standard) { return doc ? ((*doc)["t"][k] | standard) : standard; }
int anzahlKameras() { return doc ? (int)(*doc)["seiten"].as<JsonArray>().size() : 0; }
struct Zeile { JsonObject seite, eintrag; bool boden; };
std::vector<Zeile> alleZeilen() {
  std::vector<Zeile> z;
  if (!doc) return z;
  for (JsonObject s : (*doc)["seiten"].as<JsonArray>()) {
    for (JsonObject w : s["w"].as<JsonArray>()) z.push_back({ s, w, false });
    for (JsonObject b : s["b"].as<JsonArray>()) z.push_back({ s, b, true });
  }
  return z;
}
int anzahlSeiten() {
  if (!doc) return 1;
  int n = alleZeilen().size();
  return anzahlKameras() + max(1, (n + ZEILEN_ALLE - 1) / ZEILEN_ALLE);
}
bool offline() { return !kontaktJe || millis() - kontaktMs > 5 * 60000UL; }
String uhrText() {
  if (!kontaktJe || !doc) return "";
  time_t t = time(nullptr) + (long)((*doc)["offset"] | 0);
  struct tm z; gmtime_r(&t, &z); char b[8]; strftime(b, sizeof b, "%H:%M", &z); return b;
}
uint16_t stufeFarbe(const char* s) { return !strcmp(s, "ok") ? GRUEN : !strcmp(s, "nah") ? GELB : !strcmp(s, "weit") ? ROT : KACHEL; }

String kuerzen(LovyanGFX& d, String t, int px) {
  if (d.textWidth(t) <= px) return t;
  while (t.length() && d.textWidth(t + "..") > px) { int l = t.length() - 1; while (l > 0 && (t[l] & 0xC0) == 0x80) l--; t.remove(l); }
  return t + "..";
}
// Text an (x, y) im Bildschirm – oy = Oberkante des Streifens, in den gerade gezeichnet wird
void schreib(LovyanGFX& d, int oy, const String& t, int x, int y, const lgfx::GFXfont* f, uint16_t farbe, textdatum_t datum = textdatum_t::middle_left, int maxPx = 0) {
  if (y + 24 < oy || y - 24 > oy + BAND_H) return;
  d.setFont(f); d.setTextColor(farbe); d.setTextDatum(datum);
  d.drawString(maxPx ? kuerzen(d, t, maxPx) : t, x, y - oy);
}
bool sichtbar(int oy, int y, int h) { return y < oy + BAND_H && y + h > oy; }

void kopfzeile(LovyanGFX& d, int oy, const String& titel, int nr, int von) {
  if (!sichtbar(oy, 0, 24)) return;
  d.fillRect(0, -oy, 320, 24, KOPF);
  String rechts = offline() ? String(txt("offline", "offline")) : uhrText();
  d.setFont(&Fett16); int rb = d.textWidth(rechts);
  String seitenText = von > 1 ? String(nr) + "/" + String(von) : "";
  d.setFont(&Schrift12); int sb = seitenText.length() ? d.textWidth(seitenText) + 10 : 0;
  schreib(d, oy, titel, 6, 12, &Fett16, TEXT, textdatum_t::middle_left, 314 - rb - sb - 16);
  schreib(d, oy, rechts, 314, 12, &Fett16, offline() ? ROT : TEXT, textdatum_t::middle_right);
  if (sb) schreib(d, oy, seitenText, 314 - rb - 10, 12, &Schrift12, GEDIMMT, textdatum_t::middle_right);
}

void wertKachel(LovyanGFX& d, int oy, int y, const char* titel, const String& wert, const String& einheit, uint16_t hg) {
  if (!sichtbar(oy, y, 46)) return;
  bool farbig = hg != KACHEL;
  d.fillRoundRect(KX0, y - oy, KW, 46, 8, hg);
  uint16_t tf = farbig ? TFT_BLACK : TEXT;
  schreib(d, oy, titel, KX0 + 8, y + 10, &Schrift12, farbig ? TFT_BLACK : GEDIMMT);
  d.setFont(&Fett22); int w = d.textWidth(wert);
  d.setFont(&Schrift12); int e = einheit.length() ? d.textWidth(einheit) + 4 : 0;
  int x = KX0 + (KW - w - e) / 2;
  schreib(d, oy, wert, x, y + 31, &Fett22, tf);
  if (e) schreib(d, oy, einheit, x + w + 4, y + 34, &Schrift12, tf);
}

void bildLaden(const char* id) {
  if (bildId == id && bildDaten) return;
  free(bildDaten); bildDaten = nullptr; bildLaenge = 0; bildId = id;
  if (!bildIdOk(id)) return;
  xSemaphoreTake(sperre, portMAX_DELAY);
  File f = LittleFS.open(bildPfad(id), "r");
  if (f && f.size() > 0 && f.size() <= 49152) {
    bildDaten = (uint8_t*)malloc(f.size());
    if (bildDaten) bildLaenge = f.read(bildDaten, f.size());
  }
  if (f) f.close();
  xSemaphoreGive(sperre);
  if (bildDaten && bildLaenge < 4) { free(bildDaten); bildDaten = nullptr; bildLaenge = 0; }
}

// Kleine Zeile unter dem Bild bzw. in „Alle Sensoren“: Name links, Werte rechts
void zeileKlima(LovyanGFX& d, int oy, int y, JsonObject w, const String& links, int linksPx) {
  schreib(d, oy, links, 8, y, &Schrift16, TEXT, textdatum_t::middle_left, linksPx);
  const char* s = w["s"] | "";
  uint16_t f = stufeFarbe(s);
  if (sichtbar(oy, y - 10, 21)) d.fillRoundRect(256, y - 10 - oy, 58, 20, 10, f);
  schreib(d, oy, w["v"] | "–", 285, y, &Fett16, f == KACHEL ? TEXT : TFT_BLACK, textdatum_t::middle_center);
  schreib(d, oy, w["h"] | "–", 248, y, &Fett16, BLAU, textdatum_t::middle_right);
  schreib(d, oy, w["t"] | "–", 196, y, &Fett16, TEXT, textdatum_t::middle_right);
}
void zeileBoden(LovyanGFX& d, int oy, int y, JsonObject b, const String& links, int linksPx) {
  schreib(d, oy, links, 8, y, &Schrift16, TEXT, textdatum_t::middle_left, linksPx);
  bool warn = b["x"] | false;
  int p = b["pr"] | -1;
  if (p >= 0 && sichtbar(oy, y - 8, 17)) {
    d.drawRoundRect(214, y - 8 - oy, 100, 16, 5, GEDIMMT);
    d.fillRoundRect(216, y - 6 - oy, max(2, 96 * min(p, 100) / 100), 12, 4, warn ? GELB : BLAU);
  }
  schreib(d, oy, b["w"] | "–", p >= 0 ? 206 : 314, y, &Fett16, warn ? GELB : TEXT, textdatum_t::middle_right);
}

void kameraSeite(LovyanGFX& d, int oy, int nr) {
  JsonObject s = (*doc)["seiten"][nr];
  kopfzeile(d, oy, s["name"] | "?", seite + 1, anzahlSeiten());
  // Vorschaubild
  if (sichtbar(oy, BY, BH)) {
    if (bildDaten) {
      d.setClipRect(BX, max(0, BY - oy), BW, min(BAND_H, BY + BH - oy) - max(0, BY - oy));
      d.drawJpg(bildDaten, bildLaenge, BX, BY - oy);
      d.clearClipRect();
    } else {
      d.fillRoundRect(BX, BY - oy, BW, BH, 8, KACHEL);
      schreib(d, oy, txt("kein_foto", "kein Foto"), BX + BW / 2, BY + BH / 2, &Schrift16, GEDIMMT, textdatum_t::middle_center);
    }
    const char* fz = s["foto"] | "";
    if (bildDaten && fz[0]) {
      d.setFont(&Schrift12); int w = d.textWidth(fz) + 10;
      if (sichtbar(oy, BY + BH - 18, 16)) d.fillRoundRect(BX + 4, BY + BH - 20 - oy, w, 16, 5, HINTERGRUND);
      schreib(d, oy, fz, BX + 9, BY + BH - 12, &Schrift12, (s["foto_alt"] | false) ? GELB : TEXT);
    }
  }
  JsonArray w = s["w"].as<JsonArray>(), b = s["b"].as<JsonArray>();
  JsonObject h = w.size() ? w[0].as<JsonObject>() : JsonObject();
  wertKachel(d, oy, 28, txt("temp", "Temperatur"), h ? (h["t"] | "–") : "–", "", KACHEL);
  wertKachel(d, oy, 77, txt("rlf", "Luftfeuchte"), h ? (h["h"] | "–") : "–", "", KACHEL);
  wertKachel(d, oy, 126, txt("vpd", "VPD"), h ? (h["v"] | "–") : "–", h ? "kPa" : "", h ? stufeFarbe(h["s"] | "") : KACHEL);
  // Zeilen unter dem Bild: zu wem die großen Werte gehören, dann weitere Sensoren dieser Kamera
  int y = 186, frei = 3;
  if (h) {
    String wer = String(h["n"] | "");
    if (strlen(h["p"] | "")) wer += String(wer.length() ? " · " : "") + (h["p"] | "");
    schreib(d, oy, wer, 8, y, &Schrift16, GEDIMMT, textdatum_t::middle_left, 240);
    schreib(d, oy, h["z"] | "", 314, y, &Schrift16, (h["a"] | false) ? GELB : GEDIMMT, textdatum_t::middle_right);
    y += 20; frei--;
  } else if (!b.size()) {
    schreib(d, oy, txt("keine_werte", "keine Sensorwerte"), 8, y, &Schrift16, GEDIMMT);
  }
  int rest = max(0, (int)w.size() - 1) + (int)b.size(), i = 0;
  auto platz = [&]() { return frei > 1 || rest - i <= 1; };
  for (size_t k = 1; k < w.size() && frei && platz(); k++, i++, frei--, y += 20) {
    JsonObject x = w[k];
    zeileKlima(d, oy, y, x, String(x["n"] | "") + (strlen(x["p"] | "") ? String(" · ") + (x["p"] | "") : String("")), 140);
  }
  for (size_t k = 0; k < b.size() && frei && platz(); k++, i++, frei--, y += 20) {
    JsonObject x = b[k];
    zeileBoden(d, oy, y, x, String(x["n"] | "") + (strlen(x["p"] | "") ? String(" · ") + (x["p"] | "") : String("")), 150);
  }
  if (i < rest) schreib(d, oy, "+" + String(rest - i) + " " + txt("mehr", "weitere auf der letzten Seite"), 8, y, &Schrift12, GEDIMMT);
}

void alleSeite(LovyanGFX& d, int oy, int teil) {
  std::vector<Zeile> z = alleZeilen();
  kopfzeile(d, oy, txt("alle", "Alle Sensoren"), seite + 1, anzahlSeiten());
  if (z.empty()) { schreib(d, oy, txt("keine_werte", "keine Sensorwerte"), 160, 130, &Fett16, GEDIMMT, textdatum_t::middle_center); return; }
  for (int k = 0; k < ZEILEN_ALLE; k++) {
    int idx = teil * ZEILEN_ALLE + k;
    if (idx >= (int)z.size()) break;
    Zeile& r = z[idx];
    int y = 28 + k * 35;
    if (sichtbar(oy, y, 33)) d.fillRoundRect(2, y - oy, 316, 33, 6, KACHEL);
    String name = String(r.seite["name"] | "") + " · " + (r.eintrag["n"] | "");
    String unter = String(r.eintrag["p"] | "");
    const char* zt = r.eintrag["z"] | "";
    schreib(d, oy, name, 8, y + 10, &Fett16, TEXT, textdatum_t::middle_left, 186);
    if (unter.length() || zt[0]) {
      schreib(d, oy, unter, 8, y + 25, &Schrift12, GEDIMMT, textdatum_t::middle_left, 120);
      d.setFont(&Schrift12); int uw = unter.length() ? min(120, (int)d.textWidth(unter)) + 8 : 0;
      schreib(d, oy, zt, 8 + uw, y + 25, &Schrift12, (r.eintrag["a"] | false) ? GELB : GEDIMMT);
    }
    if (r.boden) {
      bool warn = r.eintrag["x"] | false; int p = r.eintrag["pr"] | -1;
      schreib(d, oy, r.eintrag["w"] | "–", 312, y + 10, &Fett16, warn ? GELB : TEXT, textdatum_t::middle_right);
      if (p >= 0 && sichtbar(oy, y + 20, 10)) {
        d.drawRoundRect(214, y + 20 - oy, 98, 10, 4, GEDIMMT);
        d.fillRoundRect(216, y + 22 - oy, max(2, 94 * min(p, 100) / 100), 6, 3, warn ? GELB : BLAU);
      }
    } else {
      uint16_t f = stufeFarbe(r.eintrag["s"] | "");
      schreib(d, oy, r.eintrag["t"] | "–", 248, y + 10, &Fett16, TEXT, textdatum_t::middle_right);
      schreib(d, oy, r.eintrag["h"] | "–", 248, y + 25, &Schrift12, BLAU, textdatum_t::middle_right);
      if (sichtbar(oy, y + 6, 23)) d.fillRoundRect(254, y + 6 - oy, 60, 22, 11, f == KACHEL ? HINTERGRUND : f);
      schreib(d, oy, r.eintrag["v"] | "–", 284, y + 17, &Fett16, f == KACHEL ? TEXT : TFT_BLACK, textdatum_t::middle_center);
    }
  }
}

void warteSeite(LovyanGFX& d, int oy) {
  kopfzeile(d, oy, "FloraSpec Display", 1, 1);
  schreib(d, oy, "FloraSpec", 160, 80, &Fett34, GRUEN, textdatum_t::middle_center);
  String a, b;
  if (!konfig.ok) { a = "Nicht eingerichtet"; b = "FloraSpec > System > Display per USB"; }
  else if (!wlanOk) { a = "WLAN " + String(konfig.ssid) + " ..."; b = String(konfig.name); }
  else { a = "Warte auf FloraSpec ..."; b = String(konfig.name) + ".local  ·  " + ipText; }
  schreib(d, oy, a, 160, 140, &Fett16, TEXT, textdatum_t::middle_center, 310);
  schreib(d, oy, b, 160, 168, &Schrift16, GEDIMMT, textdatum_t::middle_center, 310);
  schreib(d, oy, VERSION, 160, 225, &Schrift12, GEDIMMT, textdatum_t::middle_center);
}

void seiteZeichnen(LovyanGFX& d, int oy) {
  int k = anzahlKameras();
  if (doc && seite < k) bildLaden((*doc)["seiten"][seite]["bild"] | "");
  if (!doc) warteSeite(d, oy);
  else if (seite < k) kameraSeite(d, oy, seite);
  else alleSeite(d, oy, seite - k);
}

void zeichnen(uint8_t maske = 0x1F) {
  if (!anzeigeAn) return;
  for (int i = 0; i < BAENDER; i++) {
    if (!(maske & (1 << i))) continue;
    int oy = i * BAND_H;
    band.fillScreen(HINTERGRUND);
    seiteZeichnen(band, oy);
    band.pushSprite(0, oy);
  }
}

void anzeigeSchalten(bool an) {
  if (an == anzeigeAn) return;
  anzeigeAn = an;
  if (an) { lcd.wakeup(); zeichnen(); lcd.setBrightness(helligkeit); }
  else { lcd.setBrightness(0); lcd.sleep(); }
  letzteAktion = millis();
  Serial.println(an ? "Anzeige an" : "Anzeige aus");
}

void drehen() {
  gedreht = !gedreht;
  Preferences p; p.begin("anzeige", false); p.putBool("gedreht", gedreht); p.end();
  lcd.setRotation(gedreht ? 3 : 1);
  if (!anzeigeAn) anzeigeSchalten(true); else zeichnen();
  letzteAktion = millis();
  Serial.printf("Gedreht: %d\n", (int)gedreht);
}

// ---------- USB-Konsole ----------
volatile int fernTipp = 0;
void seiteZeichnen(LovyanGFX& d, int oy);
// Bildschirmfoto: dieselben Streifen noch einmal zeichnen und ihren Speicher schicken (das Panel lässt sich auf dem
// CYD nicht zuverlässig zurücklesen). Format: "BILD 320 240\n" + 320*240 Pixel RGB565 (big-endian) + "\nENDE".
void bildschirmfoto() {
  Serial.printf("BILD 320 240\n");
  for (int i = 0; i < BAENDER; i++) {
    band.fillScreen(HINTERGRUND);
    seiteZeichnen(band, i * BAND_H);
    Serial.write((const uint8_t*)band.getBuffer(), 320 * BAND_H * 2);
  }
  Serial.println("\nENDE");
}
void konsole() {
  static char zeile[64]; static int n = 0;
  while (Serial.available()) {
    char ch = Serial.read();
    if (ch == '\r') continue;
    if (ch != '\n') { if (n < 63) zeile[n++] = ch; continue; }
    zeile[n] = 0; n = 0;
    if (!strcmp(zeile, "info")) {
      Serial.printf("FloraSpec Display %s, eingerichtet=%d, name=%s, wlan=%d ip=%s rssi=%d, seite=%d/%d, kameras=%d, kontakt vor %lus, an=%d, heap %u (Block %u)\n",
                    VERSION, konfig.ok, konfig.name, (int)wlanOk, ipText, WiFi.RSSI(), seite + 1, anzahlSeiten(), anzahlKameras(),
                    kontaktJe ? (millis() - kontaktMs) / 1000 : 0, anzeigeAn, ESP.getFreeHeap(), ESP.getMaxAllocHeap());
    } else if (!strcmp(zeile, "tipp")) { fernTipp = 1; Serial.println("ok"); }
    else if (!strcmp(zeile, "knopf")) { fernTipp = 2; Serial.println("ok"); }
    else if (!strcmp(zeile, "drehen")) { fernTipp = 3; Serial.println("ok"); }
    else if (!strcmp(zeile, "bild")) bildschirmfoto();
    else if (zeile[0]) Serial.println("Befehle: info, tipp, knopf, drehen, bild");
  }
}

void setup() {
  Serial.begin(115200);
  Serial.println("\nFloraSpec Display " VERSION);
  pinMode(4, OUTPUT); pinMode(16, OUTPUT); pinMode(17, OUTPUT);
  digitalWrite(4, HIGH); digitalWrite(16, HIGH); digitalWrite(17, HIGH);   // RGB-LED aus
  pinMode(0, INPUT_PULLUP);
  pinMode(T_CLK, OUTPUT); pinMode(T_MOSI, OUTPUT); pinMode(T_CS, OUTPUT); pinMode(T_MISO, INPUT);
  digitalWrite(T_CS, HIGH); digitalWrite(T_CLK, LOW);
  sperre = xSemaphoreCreateMutex();
  { Preferences p; p.begin("anzeige", true); gedreht = p.getBool("gedreht", false);
    letzteZeit = gesicherteZeit = p.getULong("zeit", 0); p.end(); }
  lcd.init(); lcd.setRotation(gedreht ? 3 : 1); lcd.setBrightness(0);
  band.setColorDepth(16);
  if (!band.createSprite(320, BAND_H)) Serial.println("Kein Speicher für den Bildstreifen!");
  if (!LittleFS.begin(true)) Serial.println("LittleFS fehlt");
  LittleFS.mkdir("/b");
  konfigLaden();
  Serial.printf("Konfiguration: %s (%s)\n", konfig.ok ? "ok" : "fehlt", konfig.name);
  zeichnen();
  lcd.setBrightness(helligkeit);
  letzteAktion = millis();
  if (konfig.ok) xTaskCreatePinnedToCore(netzTask, "netz", 8192, nullptr, 1, nullptr, 0);
}

void loop() {
  konsole();
  // neue Daten von FloraSpec übernehmen
  JsonDocument* neu = nullptr;
  if (neuDoc) { xSemaphoreTake(sperre, portMAX_DELAY); neu = neuDoc; neuDoc = nullptr; xSemaphoreGive(sperre); }
  if (neu) {
    delete doc; doc = neu;
    helligkeit = constrain((int)((*doc)["hell"] | 200), 10, 255);
    ausMin = constrain((int)((*doc)["aus_min"] | 5), 0, 240);
    if (anzeigeAn) lcd.setBrightness(helligkeit);
    if (seite >= anzahlSeiten()) seite = 0;
    bildId = "-";                             // Bild der Seite neu laden (kann sich geändert haben)
    zeichnen();
  }
  if (bildNeu) { bildNeu = false; bildId = "-"; zeichnen(); }
  static int otaGezeigt = -1;
  if (otaProzent != otaGezeigt) {             // Update läuft: Fortschritt groß anzeigen, sonst nichts zeichnen
    otaGezeigt = otaProzent;
    if (otaGezeigt >= 0) {
      if (!anzeigeAn) anzeigeSchalten(true);
      lcd.fillScreen(HINTERGRUND);
      lcd.setTextDatum(textdatum_t::middle_center); lcd.setFont(&Fett16); lcd.setTextColor(TEXT);
      lcd.drawString("Firmware-Update ...", 160, 100);
      lcd.drawRect(40, 130, 240, 20, GEDIMMT); lcd.fillRect(42, 132, 236 * otaGezeigt / 100, 16, GRUEN);
      lcd.setFont(&Schrift12); lcd.setTextColor(GEDIMMT); lcd.drawString("Nicht ausstecken", 160, 175);
    } else zeichnen();
  }
  if (otaGezeigt >= 0) { delay(20); return; }

  // BOOT-Knopf: Klicks zählen; 450 ms nach dem letzten Klick auswerten. 1 = aus/an, 3 (oder mehr) = drehen.
  static bool knopfWar = false; static uint32_t knopfZeit = 0; static int klicks = 0;
  if (fernTipp == 3) { fernTipp = 0; drehen(); }
  bool knopf = digitalRead(0) == LOW || fernTipp == 2;
  if (knopf && !knopfWar && millis() - knopfZeit > 60) { knopfZeit = millis(); klicks++; }   // 60 ms entprellen
  knopfWar = knopf && fernTipp != 2;
  if (fernTipp == 2) fernTipp = 0;
  if (klicks && !knopfWar && millis() - knopfZeit > 450) {
    if (klicks == 1) anzeigeSchalten(!anzeigeAn);
    else if (klicks >= 3) drehen();
    klicks = 0;
  }

  static bool warGedrueckt = false; static uint32_t letzteBeruehrung = 0;
  int x, y;
  bool gedrueckt = beruehrt(x, y) || fernTipp == 1;
  if (gedrueckt && !warGedrueckt && millis() - letzteBeruehrung > 250) {
    letzteBeruehrung = millis();
    if (!anzeigeAn) anzeigeSchalten(true);   // dunkle Anzeige: Antippen weckt nur
    else { seite = (seite + 1) % anzahlSeiten(); letzteAktion = millis(); zeichnen(); }
  }
  warGedrueckt = gedrueckt && fernTipp != 1;
  if (fernTipp == 1) fernTipp = 0;

  if (anzeigeAn && ausMin > 0 && millis() - letzteAktion > (uint32_t)ausMin * 60000UL) anzeigeSchalten(false);

  // Kopfzeile (Uhr, offline) bzw. Warteseite nur neu zeichnen, wenn sich etwas geändert hat
  static uint32_t letztePruefung = 0; static String stand;
  if (millis() - letztePruefung > 2000) {
    letztePruefung = millis();
    String s = String(offline()) + uhrText() + wlanOk + ipText;
    if (s != stand) { stand = s; zeichnen(doc ? 0x01 : 0x1F); }
  }
  delay(10);
}
