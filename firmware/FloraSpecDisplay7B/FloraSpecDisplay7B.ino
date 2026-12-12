// FloraSpec Display 7" – Anzeige für FloraSpec auf dem ESP32-S3-7"-Board (Waveshare ESP32-S3-Touch-LCD-7B bzw. der
// baugleiche diymore-Nachbau: 1024x600 RGB-Panel, GT911-Touch, IO-Expander an 0x24, ESP32-S3 N16R8).
// Teil von FloraSpec (yingasamo, mit Claude), Lizenz wie das Repo.
//
// Gleiche Aufgabe und gleiches Protokoll wie die CYD-Firmware (firmware/FloraSpecDisplay), nur größer:
// - je Kamera eine Seite (großes Vorschaubild, Temperatur, Luftfeuchte, VPD in der Farbe der Einordnung, weitere
//   Sensoren), danach „Alle Sensoren“. Antippen rechts = weiter, ganz links = zurück.
// - FloraSpec schickt jede Minute signiert die Werte (POST /daten) und fehlende Vorschaubilder (POST /bild?id=…),
//   HMAC-SHA256 über "POST <pfad>\n<zeit>\n<sha256>", Zeit streng steigend. Ohne Schlüssel keine Daten.
// - Name, WLAN und Schlüssel stehen in der Partition „floraspec“ (schreibt FloraSpec beim Einrichten per USB).
// - Vorschaubilder liegen nur im PSRAM, nie im Flash: Flash-Schreiben hält den Bildspeicher kurz an und lässt das
//   Panel flackern. Nach einem Neustart schickt FloraSpec die Bilder einfach neu.
// - Flackerfrei: zwei Bildspeicher im PSRAM, gezeichnet wird immer in den unsichtbaren, umgeschaltet beim Bildwechsel.
//   Panel, Zeichnen und Touch laufen auf Kern 0 (dort liegt auch der Interrupt des Panels), das Netz auf Kern 1.
// - Lang drücken (1,5 s, ein Finger) = Anzeige aus, Antippen weckt. Drei Finger 2 s halten = um 180° drehen
//   (bleibt gespeichert). Aus nach der in FloraSpec eingestellten Zeit ohne Berührung.
// - Firmware-Update über WLAN: POST /ota mit X-Zeit, X-Sha256, X-Signatur (HMAC) und X-FloraSpec-Signatur
//   (ECDSA des Releases, signatur_schluessel.h) – beides wird geprüft, bevor etwas geschrieben wird.
//   display7b-1/-2 stürzten beim Update ab (Löschen auf einen Schlag) – von dort aus einmal per USB neu einrichten.
// - USB-Konsole (UART-Buchse 115200 Baud und native USB-Buchse): info, tipp, zurueck, lang, drehen, bild.
#define LGFX_USE_V1
#include <LovyanGFX.hpp>
#include <Wire.h>
#include <WiFi.h>
#include <ESPmDNS.h>
#include <ArduinoJson.h>
#include <esp_partition.h>
#include <esp_wifi.h>
#include <Preferences.h>
#include <esp_ota_ops.h>
#include <esp_task_wdt.h>
#include <esp_lcd_panel_rgb.h>
#include <esp_lcd_panel_ops.h>
#include "signatur_schluessel.h"
#include "SHA2Builder.h"
#include <sys/time.h>
#include <time.h>
#include <vector>
#include <map>
#include "schriften.h"

#define VERSION "display7b-3"

constexpr int BREITE = 1024, HOEHE = 600;

// ---------- Konsole auf beiden USB-Buchsen ----------
// Gebaut mit „USB CDC On Boot“: Serial = native USB-Buchse (USB-Serial-JTAG), Serial0 = UART-Buchse (CH343).
struct Konsole : public Print {
  size_t write(uint8_t b) override { Serial0.write(b); if (Serial) Serial.write(b); return 1; }
  size_t write(const uint8_t* d, size_t n) override {
    Serial0.write(d, n);
    if (Serial) Serial.write(d, n);
    return n;
  }
  bool vonUsb = false;                        // letzte Eingabe kam von der nativen USB-Buchse
  int lesen() {
    if (Serial0.available()) { vonUsb = false; return Serial0.read(); }
    if (Serial.available()) { vonUsb = true; return Serial.read(); }
    return -1;
  }
} konsole;

// ---------- Board: IO-Expander, GT911, RGB-Panel ----------
constexpr int I2C_SDA = 8, I2C_SCL = 9, TP_INT = 4;
constexpr uint8_t GT911 = 0x5D, EXPANDER = 0x24;
constexpr int EX_TP_RST = 1, EX_LICHT = 2, EX_SD_CS = 4, EX_USB = 5, EX_LCD_VDD = 6;   // Bits am Expander
uint8_t expOut = 0xFF;

void expSchreiben() {
  Wire.beginTransmission(EXPANDER); Wire.write(0x02); Wire.write(0xFF); Wire.endTransmission();
  Wire.beginTransmission(EXPANDER); Wire.write(0x03); Wire.write(expOut); Wire.endTransmission();
}
void expBit(int bit, bool an) { if (an) expOut |= 1 << bit; else expOut &= ~(1 << bit); expSchreiben(); }
void licht(bool an) { expBit(EX_LICHT, an); }

int gtMaxX = BREITE, gtMaxY = HOEHE;
bool gtLesen(uint16_t reg, uint8_t* buf, size_t n) {
  Wire.beginTransmission(GT911); Wire.write(reg >> 8); Wire.write(reg & 0xFF);
  if (Wire.endTransmission(false) != 0) return false;
  if (Wire.requestFrom((int)GT911, (int)n) != (int)n) return false;
  for (size_t i = 0; i < n; i++) buf[i] = Wire.read();
  return true;
}
void gtSchreiben8(uint16_t reg, uint8_t v) {
  Wire.beginTransmission(GT911); Wire.write(reg >> 8); Wire.write(reg & 0xFF); Wire.write(v); Wire.endTransmission();
}
void touchStart() {
  pinMode(TP_INT, OUTPUT); digitalWrite(TP_INT, LOW);   // INT low beim Reset -> Adresse 0x5D
  expBit(EX_TP_RST, false); delay(20);
  expBit(EX_TP_RST, true); delay(60);
  pinMode(TP_INT, INPUT); delay(50);
  uint8_t c[4];
  bool ok = gtLesen(0x8048, c, 4);
  if (ok) { int mx = c[0] | (c[1] << 8), my = c[2] | (c[3] << 8); if (mx > 0 && my > 0) { gtMaxX = mx; gtMaxY = my; } }
  konsole.printf("GT911 %s %dx%d\n", ok ? "ok" : "fehlt", gtMaxX, gtMaxY);
}
bool gedreht = false;
// Finger auf dem Panel: Anzahl (0 = keiner) und Lage des ersten in Bildschirm-Koordinaten. -1 = keine neue Meldung.
int touchLesen(int& x, int& y) {
  uint8_t st, b[8];
  if (!gtLesen(0x814E, &st, 1) || !(st & 0x80)) return -1;
  int n = st & 0x0F; if (n > 5) n = 5;
  if (n && !gtLesen(0x814F, b, 8)) n = 0;
  gtSchreiben8(0x814E, 0);
  if (n) {
    x = (int32_t)(b[1] | (b[2] << 8)) * BREITE / gtMaxX; y = (int32_t)(b[3] | (b[4] << 8)) * HOEHE / gtMaxY;
    if (gedreht) { x = BREITE - 1 - x; y = HOEHE - 1 - y; }
  }
  return n;
}

esp_lcd_panel_handle_t panel;
uint16_t* fbs[2] = { nullptr, nullptr };
int hinten = 1;
SemaphoreHandle_t vsyncSem;
LGFX_Sprite anzeige;                          // zeichnet in den unsichtbaren Bildspeicher
bool IRAM_ATTR vsyncCb(esp_lcd_panel_handle_t, const esp_lcd_rgb_panel_event_data_t*, void*) {
  BaseType_t w = pdFALSE; xSemaphoreGiveFromISR(vsyncSem, &w); return w == pdTRUE;
}
void anzeigeStart() {
  esp_lcd_rgb_panel_config_t c = {};
  c.clk_src = LCD_CLK_SRC_DEFAULT;
  c.timings.pclk_hz = 30000000;
  c.timings.h_res = BREITE; c.timings.v_res = HOEHE;
  c.timings.hsync_pulse_width = 162; c.timings.hsync_back_porch = 152; c.timings.hsync_front_porch = 48;
  c.timings.vsync_pulse_width = 45; c.timings.vsync_back_porch = 13; c.timings.vsync_front_porch = 3;
  c.timings.flags.pclk_active_neg = 1;
  c.data_width = 16;
  c.in_color_format = LCD_COLOR_FMT_RGB565; c.out_color_format = LCD_COLOR_FMT_RGB565;
  c.num_fbs = 2;
  // Zwischenpuffer im internen RAM: die Bildhöhe muss eine GERADE Anzahl davon ergeben (Teiler von HOEHE/2),
  // sonst steht oben ein fester Streifen mit altem Inhalt.
  int zeilen = 20;
  c.bounce_buffer_size_px = BREITE * zeilen;
  c.dma_burst_size = 64;
  c.hsync_gpio_num = GPIO_NUM_46; c.vsync_gpio_num = GPIO_NUM_3;
  c.de_gpio_num = GPIO_NUM_5; c.pclk_gpio_num = GPIO_NUM_7; c.disp_gpio_num = GPIO_NUM_NC;
  const int d[16] = { 14, 38, 18, 17, 10, 39, 0, 45, 48, 47, 21, 1, 2, 42, 41, 40 };   // B0-4, G0-5, R0-4
  for (int i = 0; i < 16; i++) c.data_gpio_nums[i] = (gpio_num_t)d[i];
  c.flags.fb_in_psram = 1;
  esp_err_t fe = esp_lcd_new_rgb_panel(&c, &panel);
  while (fe != ESP_OK && zeilen > 5) {        // zu wenig internes RAM: kleinerer Teiler von 300
    zeilen = zeilen == 20 ? 15 : zeilen == 15 ? 10 : 5;
    c.bounce_buffer_size_px = BREITE * zeilen; fe = esp_lcd_new_rgb_panel(&c, &panel);
  }
  ESP_ERROR_CHECK(fe);
  vsyncSem = xSemaphoreCreateBinary();
  esp_lcd_rgb_panel_event_callbacks_t cbs = {};
  cbs.on_vsync = vsyncCb;
  esp_lcd_rgb_panel_register_event_callbacks(panel, &cbs, nullptr);
  ESP_ERROR_CHECK(esp_lcd_panel_reset(panel));
  ESP_ERROR_CHECK(esp_lcd_panel_init(panel));
  void *f0 = nullptr, *f1 = nullptr;
  esp_lcd_rgb_panel_get_frame_buffer(panel, 2, &f0, &f1);
  fbs[0] = (uint16_t*)f0; fbs[1] = (uint16_t*)f1;
  memset(fbs[0], 0, BREITE * HOEHE * 2); memset(fbs[1], 0, BREITE * HOEHE * 2);
  hinten = 1;
  anzeige.setColorDepth(lgfx::rgb565_nonswapped);
  anzeige.setBuffer(fbs[hinten], BREITE, HOEHE);
  anzeige.setRotation(gedreht ? 2 : 0);
  konsole.printf("Panel 30 MHz, Zwischenpuffer %d Zeilen\n", zeilen);
}
// Fertig gezeichneten Hinterpuffer zeigen (Umschalten beim nächsten Bildwechsel) und tauschen.
void zeigen() {
  xSemaphoreTake(vsyncSem, 0);
  esp_lcd_panel_draw_bitmap(panel, 0, 0, BREITE, HOEHE, fbs[hinten]);
  xSemaphoreTake(vsyncSem, pdMS_TO_TICKS(60));
  hinten ^= 1;
  anzeige.setBuffer(fbs[hinten], BREITE, HOEHE);
  anzeige.setRotation(gedreht ? 2 : 0);
}

// Farben (wie die CYD-Firmware / FloraSpec Guard)
const uint16_t HINTERGRUND = 0x0841, KACHEL = 0x18E3, KOPF = 0x10A2, TEXT = 0xFFFF, GEDIMMT = 0x8410, SCHWARZ = 0x0000;
const uint16_t GRUEN = 0x2E89, GELB = 0xFE60, ROT = 0xE8E4, BLAU = 0x3D9F;

// ---------- Konfiguration aus der Partition „floraspec“ (gleicher Aufbau wie CYD und Kameras) ----------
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

// ---------- gemeinsam zwischen Netz-Task (Kern 1) und Anzeige (Kern 0) ----------
SemaphoreHandle_t sperre;                     // schützt neuDoc und die Bildablage
JsonDocument* neuDoc = nullptr;
struct Bild { uint8_t* daten; size_t laenge; };
std::map<String, Bild> bilder;                // Vorschaubild-id → JPEG im PSRAM
volatile bool bildNeu = false, wlanOk = false, kontaktJe = false;
volatile uint32_t kontaktMs = 0;
char ipText[20] = "";
const int BILD_W = 576, BILD_H = 432;         // Vorschaubild (4:3), FloraSpec schickt es schon in dieser Größe
const size_t BILD_MAX = 200 * 1024, BILDER_MAX = 16;

// ---------- Netz: kleiner eigener HTTP-Server (feste Grenzen und Zeitlimits) ----------
WiFiServer server(80);
uint32_t letzteZeit = 0;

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
volatile int otaProzent = -1;
volatile bool otaBildBereit = false;          // Anzeige zeigt den Update-Bildschirm, Schreiben darf beginnen
void wdtNormal() {
  esp_task_wdt_config_t wdt = { .timeout_ms = 5000, .idle_core_mask = (1 << 0) | (1 << 1), .trigger_panic = true };
  esp_task_wdt_reconfigure(&wdt);
}
void otaEmpfangen(WiFiClient& c, size_t laenge, const char* sollHash) {
  const esp_partition_t* ziel = esp_ota_get_next_update_partition(nullptr);
  if (!ziel || laenge < 100000 || laenge > ziel->size) return antwort(c, 413, "Too Large", "{\"fehler\":\"Größe passt nicht\"}");
  otaBildBereit = false; otaProzent = 0;
  for (uint32_t t = millis(); !otaBildBereit && millis() - t < 4000;) delay(20);   // erst Hinweis, dann Balken
  // Kern 0 ist beim Update voll ausgelastet (Panel-Interrupt, WLAN-Empfang, Flash-Pausen): dessen Leerlauf-Task kommt
  // dann über 5 s nicht dran, und der Task-Wächter startet neu. Während des Updates nur Kern 1 überwachen, 30 s Frist.
  esp_task_wdt_config_t wdt = { .timeout_ms = 30000, .idle_core_mask = 1 << 1, .trigger_panic = true };
  esp_task_wdt_reconfigure(&wdt);
  // Sektor für Sektor löschen, während geschrieben wird – nicht alles auf einmal: das hält Kern 0 sekundenlang an,
  // und der Task-Wächter startet das Display neu (Fehler in display7b-1/-2).
  esp_ota_handle_t ota;
  if (esp_ota_begin(ziel, OTA_WITH_SEQUENTIAL_WRITES, &ota) != ESP_OK) { otaProzent = -1; wdtNormal(); return antwort(c, 500, "Error", "{\"fehler\":\"esp_ota_begin\"}"); }
  uint8_t* puffer = (uint8_t*)malloc(4096);
  if (!puffer) { esp_ota_abort(ota); otaProzent = -1; wdtNormal(); return antwort(c, 503, "No Memory", "{}"); }
  konsole.printf("Firmware-Update: %u Bytes\n", (unsigned)laenge);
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
  if (!ok) { esp_ota_abort(ota); otaProzent = -1; wdtNormal(); konsole.println("Update abgebrochen"); return antwort(c, 400, "Bad Request", "{\"fehler\":\"Übertragung abgebrochen\"}"); }
  sha.calculate(); char ist[65]; sha.getChars(ist);
  if (strcasecmp(ist, sollHash)) { esp_ota_abort(ota); otaProzent = -1; wdtNormal(); return antwort(c, 400, "Bad Request", "{\"fehler\":\"Prüfsumme falsch\"}"); }
  if (esp_ota_end(ota) != ESP_OK || esp_ota_set_boot_partition(ziel) != ESP_OK) { otaProzent = -1; wdtNormal(); return antwort(c, 400, "Bad Request", "{\"fehler\":\"Firmware ungültig\"}"); }
  antwort(c, 200, "OK", "{\"ok\":true,\"neustart\":true}");
  c.flush(); delay(500); c.stop();
  konsole.println("Firmware-Update übernommen – Neustart");
  delay(1000);
  ESP.restart();
}
bool bildIdOk(const char* id) {
  size_t n = strlen(id); if (n < 8 || n > 16) return false;
  for (size_t i = 0; i < n; i++) if (!isxdigit((unsigned char)id[i]) || isupper((unsigned char)id[i])) return false;
  return true;
}

void anfrage(WiFiClient& c) {
  uint32_t bis = millis() + 8000;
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
      JsonDocument d; d["geraet"] = "floraspec-display"; d["typ"] = "7b"; d["version"] = VERSION; d["name"] = konfig.name;
      d["eingerichtet"] = konfig.ok; d["laufzeit_s"] = millis() / 1000; d["rssi"] = WiFi.RSSI(); d["ota"] = 1;
      d["gedreht"] = gedreht; d["bild_b"] = BILD_W; d["bild_h"] = BILD_H;
      String t; serializeJson(d, t); return antwort(c, 200, "OK", t);
    }
    if (!strcmp(pfad, "/")) return antwort(c, 200, "OK", "FloraSpec Display 7\" " VERSION "\n", "text/plain; charset=utf-8");
    return antwort(c, 404, "Not Found", "{}");
  }
  if (strcmp(methode, "POST")) return antwort(c, 405, "Method Not Allowed", "{}");
  if (!strcmp(pfad, "/ota")) {
    if (!konfig.ok) return antwort(c, 503, "Not Configured", "{}");
    for (char* p = hash; *p; p++) *p = tolower((unsigned char)*p);
    if (!signaturHashOk("/ota", zeit, hash, sig)) { konsole.println("Update mit falscher Signatur abgelehnt"); return antwort(c, 401, "Unauthorized", "{}"); }
    if (zeit <= letzteZeit) return antwort(c, 409, "Old", "{}");
    letzteZeit = zeit;
    if (!laengeDa) return antwort(c, 411, "Length Required", "{}");
    if (!firmwareSignaturOk(hash, fwSig)) { konsole.println("Update ohne gültige Firmware-Signatur abgelehnt"); return antwort(c, 403, "Forbidden", "{\"fehler\":\"Firmware nicht signiert\"}"); }
    return otaEmpfangen(c, laenge, hash);
  }
  bool istDaten = !strcmp(pfad, "/daten"), istBild = !strncmp(pfad, "/bild?id=", 9);
  if (!istDaten && !istBild) return antwort(c, 404, "Not Found", "{}");
  if (!konfig.ok) return antwort(c, 503, "Not Configured", "{}");
  if (istBild && !bildIdOk(pfad + 9)) return antwort(c, 400, "Bad Request", "{}");
  size_t grenze = istDaten ? 65536 : BILD_MAX;
  if (!laengeDa || laenge == 0 || laenge > grenze) return antwort(c, 413, "Too Large", "{}");
  uint8_t* inhalt = (uint8_t*)ps_malloc(laenge + 1);
  if (!inhalt) return antwort(c, 503, "No Memory", "{}");
  size_t da = 0;
  while (da < laenge && (int32_t)(millis() - bis) < 0) {
    int n = c.read(inhalt + da, laenge - da);
    if (n > 0) da += n; else { if (!c.connected()) break; delay(2); }
  }
  if (da < laenge) { free(inhalt); return; }
  inhalt[laenge] = 0;
  if (!signaturOk(pfad, zeit, inhalt, laenge, sig)) { free(inhalt); konsole.println("Sendung mit falscher Signatur abgelehnt"); return antwort(c, 401, "Unauthorized", "{}"); }
  if (zeit <= letzteZeit) { free(inhalt); return antwort(c, 409, "Old", "{}"); }
  letzteZeit = zeit;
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
      benutzt.push_back(id);
      if (!bilder.count(id)) fehlt.add(id);
    }
    for (auto it = bilder.begin(); it != bilder.end();) {   // nicht mehr gebrauchte Vorschaubilder freigeben
      if (std::find(benutzt.begin(), benutzt.end(), it->first) == benutzt.end()) { free(it->second.daten); it = bilder.erase(it); }
      else ++it;
    }
    JsonDocument* alt = neuDoc; neuDoc = d;
    xSemaphoreGive(sperre);
    delete alt;
    String t; serializeJson(a, t); return antwort(c, 200, "OK", t);
  }
  // Vorschaubild (JPEG, 576 x 432)
  if (laenge < 4 || inhalt[0] != 0xFF || inhalt[1] != 0xD8) { free(inhalt); return antwort(c, 400, "Bad Request", "{}"); }
  xSemaphoreTake(sperre, portMAX_DELAY);
  bool platz = bilder.count(pfad + 9) || bilder.size() < BILDER_MAX;
  if (platz) {
    auto it = bilder.find(pfad + 9);
    if (it != bilder.end()) free(it->second.daten);
    bilder[pfad + 9] = { inhalt, laenge };
  }
  xSemaphoreGive(sperre);
  if (!platz) { free(inhalt); return antwort(c, 507, "Storage Full", "{}"); }
  bildNeu = true;
  antwort(c, 200, "OK", "{\"ok\":true}");
}

void netzTask(void*) {
  WiFi.setHostname(konfig.name);
  WiFi.mode(WIFI_STA);
  esp_wifi_set_country_code("DE", true);
  WiFi.setSleep(false);
  WiFi.setAutoReconnect(true);
  WiFi.setScanMethod(WIFI_ALL_CHANNEL_SCAN);
  WiFi.setSortMethod(WIFI_CONNECT_AP_BY_SIGNAL);
  WiFi.begin(konfig.ssid, konfig.pw);
  bool serverAn = false, mdnsAn = false; uint32_t versuch = millis(), schwachSeit = 0;
  for (;;) {
    if (WiFi.status() == WL_CONNECTED) {
      if (!wlanOk) { strncpy(ipText, WiFi.localIP().toString().c_str(), sizeof ipText - 1); konsole.printf("WLAN verbunden: %s (%d dBm)\n", ipText, WiFi.RSSI()); }
      wlanOk = true;
      if (!serverAn) { server.begin(); serverAn = true; }
      if (!mdnsAn) { mdnsAn = MDNS.begin(konfig.name); if (mdnsAn) MDNS.addService("http", "tcp", 80); }
      WiFiClient c = server.accept();
      if (c) { anfrage(c); c.flush(); c.stop(); }
      // Der ESP32 wechselt von selbst nie den Zugangspunkt: 3 Min. unter -80 dBm → um ≥ 8 dB stärkeren suchen.
      int rssi = WiFi.RSSI();
      if (rssi > -80) schwachSeit = 0;
      else if (!schwachSeit) schwachSeit = millis();
      else if (millis() - schwachSeit > 180000) {
        schwachSeit = 0;
        int n = WiFi.scanNetworks(false, false, false, 120), best = -1;
        for (int i = 0; i < n; i++)
          if (WiFi.SSID(i) == konfig.ssid && WiFi.RSSI(i) >= rssi + 8 && (best < 0 || WiFi.RSSI(i) > WiFi.RSSI(best))) best = i;
        if (best >= 0) {
          konsole.printf("WLAN schwach (%d dBm), wechsle zu %s (%d dBm)\n", rssi, WiFi.BSSIDstr(best).c_str(), WiFi.RSSI(best));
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
JsonDocument* doc = nullptr;
int seite = 0;
bool anzeigeAn = true;
uint32_t letzteAktion = 0;
int ausMin = 5;
LGFX_Sprite bildSprite;                       // entpacktes Vorschaubild der aktuellen Seite (PSRAM)
String bildId; bool bildDa = false;
// Aufteilung (1024 x 600)
const int KOPF_H = 72, RAND = 16;
const int BX = RAND, BY = KOPF_H + 14;                          // Vorschaubild 576 x 432
const int SX = BX + BILD_W + 16, SW = BREITE - RAND - SX;       // rechte Spalte (400 px)
const int KACHEL_H = 118, KACHEL_ABST = 10;
const int ZEILEN_ALLE = 7;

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

// Zeichen außerhalb von Latin-1 auf die Zusatzplätze der Schrift legen (siehe firmware/schrift.py)
String latin(String t) { t.replace("\xE2\x80\x93", "\xC2\x96"); t.replace("\xE2\x80\xA6", "\xC2\x85"); return t; }
String kuerzen(String t, int px) {
  if (anzeige.textWidth(t) <= px) return t;
  while (t.length() && anzeige.textWidth(t + "\xC2\x85") > px) { int l = t.length() - 1; while (l > 0 && (t[l] & 0xC0) == 0x80) l--; t.remove(l); }
  return t + "\xC2\x85";
}
void schreib(const String& t0, int x, int y, const lgfx::GFXfont* f, uint16_t farbe, textdatum_t datum = textdatum_t::middle_left, int maxPx = 0) {
  anzeige.setFont(f); anzeige.setTextColor(farbe); anzeige.setTextDatum(datum);
  String t = latin(t0);
  anzeige.drawString(maxPx ? kuerzen(t, maxPx) : t, x, y);
}
int breite(const String& t, const lgfx::GFXfont* f) { anzeige.setFont(f); return anzeige.textWidth(latin(t)); }

void kopfzeile(const String& titel, int nr, int von) {
  anzeige.fillRect(0, 0, BREITE, KOPF_H, KOPF);
  String rechts = offline() ? String(txt("offline", "offline")) : uhrText();
  int rb = breite(rechts, &Fett36);
  String seitenText = von > 1 ? String(nr) + " / " + String(von) : "";
  int sb = seitenText.length() ? breite(seitenText, &Text26) + 28 : 0;
  int y = KOPF_H / 2 + 4;                     // etwas tiefer: oberer Rand des Panels ist leicht verdeckt
  schreib(titel, RAND + 8, y, &Fett36, TEXT, textdatum_t::middle_left, BREITE - 2 * RAND - rb - sb - 40);
  schreib(rechts, BREITE - RAND - 8, y, &Fett36, offline() ? ROT : TEXT, textdatum_t::middle_right);
  if (sb) schreib(seitenText, BREITE - RAND - 8 - rb - 28, y, &Text26, GEDIMMT, textdatum_t::middle_right);
}

void wertKachel(int y, const char* titel, const String& wert, const String& einheit, uint16_t hg) {
  bool farbig = hg != KACHEL;
  anzeige.fillRoundRect(SX, y, SW, KACHEL_H, 14, hg);
  uint16_t tf = farbig ? SCHWARZ : TEXT;
  schreib(titel, SX + 18, y + 24, &Text26, farbig ? SCHWARZ : GEDIMMT);
  int w = breite(wert, &Fett56), e = einheit.length() ? breite(einheit, &Fett28) + 10 : 0;
  int x = SX + (SW - w - e) / 2;
  schreib(wert, x, y + 76, &Fett56, tf);
  if (e) schreib(einheit, x + w + 10, y + 84, &Fett28, tf);
}

void bildLaden(const char* id) {
  if (bildId == id) return;
  bildId = id; bildDa = false;
  if (!bildIdOk(id)) return;
  if (!bildSprite.getBuffer()) {
    bildSprite.setPsram(true); bildSprite.setColorDepth(lgfx::rgb565_nonswapped);
    if (!bildSprite.createSprite(BILD_W, BILD_H)) { konsole.println("Kein Speicher für das Vorschaubild"); return; }
  }
  xSemaphoreTake(sperre, portMAX_DELAY);
  auto it = bilder.find(id);
  if (it != bilder.end()) {
    bildSprite.fillScreen(KACHEL);
    bildDa = bildSprite.drawJpg(it->second.daten, it->second.laenge, 0, 0, BILD_W, BILD_H);
  }
  xSemaphoreGive(sperre);
}

// Eine Zeile „Name · Pflanze  …  Werte“ (Klima) – x0..x1 ist der Platz
void zeileKlima(int x0, int x1, int y, JsonObject w, const String& links) {
  const char* s = w["s"] | "";
  uint16_t f = stufeFarbe(s);
  int pw = 96, px = x1 - pw;
  anzeige.fillRoundRect(px, y - 17, pw, 34, 17, f == KACHEL ? HINTERGRUND : f);
  schreib(w["v"] | "–", px + pw / 2, y, &Fett22, f == KACHEL ? TEXT : SCHWARZ, textdatum_t::middle_center);
  schreib(w["h"] | "–", px - 12, y, &Fett22, BLAU, textdatum_t::middle_right);
  int hb = 74;
  schreib(w["t"] | "–", px - 12 - hb - 12, y, &Fett22, TEXT, textdatum_t::middle_right);
  int tb = 76;
  schreib(links, x0, y, &Text20, TEXT, textdatum_t::middle_left, px - 12 - hb - 12 - tb - 12 - x0);
}
void zeileBoden(int x0, int x1, int y, JsonObject b, const String& links) {
  bool warn = b["x"] | false;
  int p = b["pr"] | -1, bw = 130, bx = x1 - bw;
  if (p >= 0) {
    anzeige.drawRoundRect(bx, y - 11, bw, 22, 7, GEDIMMT);
    anzeige.fillRoundRect(bx + 3, y - 8, max(3, (bw - 6) * min(p, 100) / 100), 16, 5, warn ? GELB : BLAU);
  }
  int rechts = p >= 0 ? bx - 12 : x1;
  schreib(b["w"] | "–", rechts, y, &Fett22, warn ? GELB : TEXT, textdatum_t::middle_right);
  schreib(links, x0, y, &Text20, TEXT, textdatum_t::middle_left, rechts - 100 - x0);
}
// „Sensor · Pflanze“ – heißt der Sensor wie seine Pflanze, nur einmal
String namePflanze(JsonObject x) {
  String n = x["n"] | "", p = x["p"] | "";
  if (!p.length() || p.equalsIgnoreCase(n)) return n.length() ? n : p;
  return n.length() ? n + " · " + p : p;
}
// Überschrift einer Kamera-Seite: Name des Durchgangs (von FloraSpec als „titel“), sonst Name der Kamera
String seitenTitel(JsonObject s) { const char* t = s["titel"] | ""; return t[0] ? String(t) : String(s["name"] | "?"); }

void kameraSeite(int nr) {
  JsonObject s = (*doc)["seiten"][nr];
  kopfzeile(seitenTitel(s), seite + 1, anzahlSeiten());
  if (bildDa) bildSprite.pushSprite(&anzeige, BX, BY);
  else {
    anzeige.fillRoundRect(BX, BY, BILD_W, BILD_H, 14, KACHEL);
    schreib(txt("kein_foto", "kein Foto"), BX + BILD_W / 2, BY + BILD_H / 2, &Text26, GEDIMMT, textdatum_t::middle_center);
  }
  const char* fz = s["foto"] | "";
  if (bildDa && fz[0]) {
    int w = breite(fz, &Text20) + 20;
    anzeige.fillRoundRect(BX + 10, BY + BILD_H - 42, w, 32, 9, HINTERGRUND);
    schreib(fz, BX + 20, BY + BILD_H - 26, &Text20, (s["foto_alt"] | false) ? GELB : TEXT);
  }
  JsonArray w = s["w"].as<JsonArray>(), b = s["b"].as<JsonArray>();
  JsonObject h = w.size() ? w[0].as<JsonObject>() : JsonObject();
  int ky = BY;
  wertKachel(ky, txt("temp", "Temperatur"), h ? (h["t"] | "–") : "–", "", KACHEL); ky += KACHEL_H + KACHEL_ABST;
  wertKachel(ky, txt("rlf", "Luftfeuchte"), h ? (h["h"] | "–") : "–", "", KACHEL); ky += KACHEL_H + KACHEL_ABST;
  wertKachel(ky, txt("vpd", "VPD"), h ? (h["v"] | "–") : "–", h ? "kPa" : "", h ? stufeFarbe(h["s"] | "") : KACHEL);
  ky += KACHEL_H + KACHEL_ABST;
  // unter den Kacheln: zu wem die großen Werte gehören (rechte Spalte), unter dem Bild die weiteren Sensoren
  if (h) {
    schreib(namePflanze(h), SX + 4, ky + 14, &Text20, GEDIMMT, textdatum_t::middle_left, SW - 110);
    schreib(h["z"] | "", BREITE - RAND - 4, ky + 14, &Text20, (h["a"] | false) ? GELB : GEDIMMT, textdatum_t::middle_right);
  }
  // weitere Sensoren: unter dem Bild (eine Zeile) und rechts unter der Zuordnung (bis zu zwei Zeilen)
  struct Platz { int x0, x1, y; };
  std::vector<Platz> plaetze = { { BX + 4, BX + BILD_W - 4, BY + BILD_H + 34 }, { SX + 4, BREITE - RAND - 4, ky + 52 } };
  if (ky + 92 < HOEHE - 10) plaetze.push_back({ SX + 4, BREITE - RAND - 4, ky + 92 });
  // Bodensensoren zuerst (unter dem Foto: Pflanze und Bodenfeuchte), danach weitere Klima-Sensoren
  struct Eintrag { JsonObject o; bool boden; };
  std::vector<Eintrag> liste;
  for (JsonObject x : b) liste.push_back({ x, true });
  for (size_t k = 1; k < w.size(); k++) liste.push_back({ w[k], false });
  int rest = liste.size(), i = 0;
  if (!h && !b.size()) schreib(txt("keine_werte", "keine Sensorwerte"), BX + 4, BY + BILD_H + 34, &Text20, GEDIMMT);
  for (; i < rest && i < (int)plaetze.size(); i++) {
    if (i == (int)plaetze.size() - 1 && rest - i > 1) break;   // letzter Platz: Hinweis „+n weitere“
    Platz& pl = plaetze[i];
    if (liste[i].boden) zeileBoden(pl.x0, pl.x1, pl.y, liste[i].o, namePflanze(liste[i].o));
    else zeileKlima(pl.x0, pl.x1, pl.y, liste[i].o, namePflanze(liste[i].o));
  }
  if (i < rest) schreib("+" + String(rest - i) + " " + txt("mehr", "weitere auf der letzten Seite"),
                        plaetze[i].x0, plaetze[i].y, &Text20, GEDIMMT, textdatum_t::middle_left, plaetze[i].x1 - plaetze[i].x0);
}

void alleSeite(int teil) {
  std::vector<Zeile> z = alleZeilen();
  kopfzeile(txt("alle", "Alle Sensoren"), seite + 1, anzahlSeiten());
  if (z.empty()) { schreib(txt("keine_werte", "keine Sensorwerte"), BREITE / 2, HOEHE / 2, &Fett28, GEDIMMT, textdatum_t::middle_center); return; }
  const int ZH = 66, Y0 = KOPF_H + 14;
  for (int k = 0; k < ZEILEN_ALLE; k++) {
    int idx = teil * ZEILEN_ALLE + k;
    if (idx >= (int)z.size()) break;
    Zeile& r = z[idx];
    int y = Y0 + k * (ZH + 7);
    anzeige.fillRoundRect(RAND, y, BREITE - 2 * RAND, ZH, 12, KACHEL);
    String name = seitenTitel(r.seite) + " · " + (r.eintrag["n"] | "");
    String unter = String(r.eintrag["p"] | "");
    const char* zt = r.eintrag["z"] | "";
    schreib(name, RAND + 18, y + 22, &Fett28, TEXT, textdatum_t::middle_left, 560);
    if (unter.length() || zt[0]) {
      schreib(unter, RAND + 18, y + 50, &Text20, GEDIMMT, textdatum_t::middle_left, 340);
      int uw = unter.length() ? min(340, breite(unter, &Text20)) + 16 : 0;
      schreib(zt, RAND + 18 + uw, y + 50, &Text20, (r.eintrag["a"] | false) ? GELB : GEDIMMT);
    }
    int xr = BREITE - RAND - 18;
    if (r.boden) {
      bool warn = r.eintrag["x"] | false; int p = r.eintrag["pr"] | -1;
      if (p >= 0) {
        anzeige.drawRoundRect(xr - 200, y + 21, 200, 24, 8, GEDIMMT);
        anzeige.fillRoundRect(xr - 197, y + 24, max(3, 194 * min(p, 100) / 100), 18, 6, warn ? GELB : BLAU);
      }
      schreib(r.eintrag["w"] | "–", p >= 0 ? xr - 220 : xr, y + ZH / 2, &Fett28, warn ? GELB : TEXT, textdatum_t::middle_right);
    } else {
      uint16_t f = stufeFarbe(r.eintrag["s"] | "");
      anzeige.fillRoundRect(xr - 120, y + 13, 120, 40, 20, f == KACHEL ? HINTERGRUND : f);
      schreib(r.eintrag["v"] | "–", xr - 60, y + ZH / 2, &Fett28, f == KACHEL ? TEXT : SCHWARZ, textdatum_t::middle_center);
      schreib(r.eintrag["h"] | "–", xr - 140, y + ZH / 2, &Fett28, BLAU, textdatum_t::middle_right);
      schreib(r.eintrag["t"] | "–", xr - 260, y + ZH / 2, &Fett28, TEXT, textdatum_t::middle_right);
    }
  }
}

void warteSeite() {
  kopfzeile("FloraSpec Display", 1, 1);
  schreib("FloraSpec", BREITE / 2, 230, &Fett80, GRUEN, textdatum_t::middle_center);
  String a, b;
  if (!konfig.ok) { a = "Nicht eingerichtet"; b = "FloraSpec > System > Display: per USB einrichten"; }
  else if (!wlanOk) { a = "WLAN " + String(konfig.ssid) + " …"; b = String(konfig.name); }
  else { a = "Warte auf FloraSpec …"; b = String(konfig.name) + ".local  ·  " + ipText; }
  schreib(a, BREITE / 2, 360, &Fett36, TEXT, textdatum_t::middle_center, BREITE - 60);
  schreib(b, BREITE / 2, 410, &Text26, GEDIMMT, textdatum_t::middle_center, BREITE - 60);
  schreib(VERSION, BREITE / 2, HOEHE - 30, &Text20, GEDIMMT, textdatum_t::middle_center);
}

void seiteZeichnen() {
  anzeige.fillScreen(HINTERGRUND);
  int k = anzahlKameras();
  if (doc && seite < k) bildLaden((*doc)["seiten"][seite]["bild"] | "");
  if (!doc) warteSeite();
  else if (seite < k) kameraSeite(seite);
  else alleSeite(seite - k);
}
void zeichnen() { if (anzeigeAn) { seiteZeichnen(); zeigen(); } }

void anzeigeSchalten(bool an) {
  if (an == anzeigeAn) return;
  anzeigeAn = an;
  if (an) { zeichnen(); licht(true); } else licht(false);
  letzteAktion = millis();
  konsole.println(an ? "Anzeige an" : "Anzeige aus");
}
void drehen() {
  gedreht = !gedreht;
  Preferences p; p.begin("anzeige", false); p.putBool("gedreht", gedreht); p.end();
  anzeige.setRotation(gedreht ? 2 : 0);
  if (!anzeigeAn) anzeigeSchalten(true); else zeichnen();
  letzteAktion = millis();
  konsole.printf("Gedreht: %d\n", (int)gedreht);
}

// Firmware-Update: Beim Flash-Schreiben kann das Panel den Bildspeicher nicht lesen und wiederholt Stücke anderer
// Zeilen. Unsichtbar bleibt das nur, wenn ALLE Zeilen gleich aussehen – deshalb erst 2 s ein Hinweis mit Text, dann
// ein Balken über die ganze Höhe, der von links nach rechts wächst (jede Zeile identisch, keine Schrift).
const uint16_t OTA_HG = 0x0841, OTA_VG = 0x2E89;
void otaHinweis() {
  anzeige.fillScreen(HINTERGRUND);
  anzeige.fillRect(0, 0, BREITE, KOPF_H, KOPF);
  schreib("Firmware-Update …", BREITE / 2, KOPF_H / 2 + 4, &Fett36, TEXT, textdatum_t::middle_center);
  schreib("Gleich füllt sich der Bildschirm grün – nicht ausstecken.", BREITE / 2, HOEHE / 2, &Text26, TEXT, textdatum_t::middle_center);
  schreib("Danach startet das Display neu.", BREITE / 2, HOEHE / 2 + 44, &Text26, GEDIMMT, textdatum_t::middle_center);
  zeigen();
}
int otaSpalte = 0;                            // so weit ist der Balken schon gezeichnet
void otaBalken(int prozent) {
  int bis = BREITE * prozent / 100;
  for (int i = 0; i < 2; i++) {               // direkt in beide Puffer (kein Umschalten nötig)
    for (int y = 0; y < HOEHE; y++) {
      uint16_t* z = fbs[i] + y * BREITE;
      if (otaSpalte == 0) for (int x = 0; x < BREITE; x++) z[x] = OTA_HG;
      for (int x = otaSpalte; x < bis; x++) z[gedreht ? BREITE - 1 - x : x] = OTA_VG;
    }
  }
  otaSpalte = max(bis, 1);
}

// ---------- USB-Konsole ----------
volatile int fern = 0;                        // 1 tipp, 2 lang, 3 drehen, 4 zurück
void bildschirmfoto() {
  // Format: "BILD 1024 600\n" + 1024*600 Pixel RGB565 little-endian (sichtbarer Puffer) + "\nENDE"
  // nur an die Buchse, von der der Befehl kam (die UART-Buchse braucht dafür gut 100 s)
  Stream& aus = konsole.vonUsb ? (Stream&)Serial : (Stream&)Serial0;
  if (konsole.vonUsb) Serial.setTxTimeoutMs(2000);
  aus.printf("BILD %d %d\n", BREITE, HOEHE);
  const uint8_t* fb = (const uint8_t*)fbs[hinten ^ 1];
  const size_t n = (size_t)BREITE * HOEHE * 2;
  for (size_t i = 0; i < n; i += 4096) aus.write(fb + i, min((size_t)4096, n - i));
  aus.println("\nENDE");
  if (konsole.vonUsb) { Serial.flush(); Serial.setTxTimeoutMs(0); }
}
void konsoleLesen() {
  static char zeile[64]; static int n = 0;
  int ch;
  while ((ch = konsole.lesen()) >= 0) {
    if (ch == '\r') continue;
    if (ch != '\n') { if (n < 63) zeile[n++] = ch; continue; }
    zeile[n] = 0; n = 0;
    if (!strcmp(zeile, "info")) {
      konsole.printf("FloraSpec Display 7\" %s, eingerichtet=%d, name=%s, wlan=%d ip=%s rssi=%d, seite=%d/%d, kameras=%d, bilder=%u, "
                     "kontakt vor %lus, an=%d, gedreht=%d, heap %u (Block %u), psram frei %u\n",
                     VERSION, konfig.ok, konfig.name, (int)wlanOk, ipText, WiFi.RSSI(), seite + 1, anzahlSeiten(), anzahlKameras(),
                     (unsigned)bilder.size(), kontaktJe ? (millis() - kontaktMs) / 1000 : 0, anzeigeAn, (int)gedreht,
                     ESP.getFreeHeap(), heap_caps_get_largest_free_block(MALLOC_CAP_INTERNAL), ESP.getFreePsram());
    } else if (!strcmp(zeile, "tipp")) { fern = 1; konsole.println("ok"); }
    else if (!strcmp(zeile, "lang")) { fern = 2; konsole.println("ok"); }
    else if (!strcmp(zeile, "drehen")) { fern = 3; konsole.println("ok"); }
    else if (!strcmp(zeile, "zurueck")) { fern = 4; konsole.println("ok"); }
    else if (!strcmp(zeile, "bild")) bildschirmfoto();
    else if (zeile[0]) konsole.println("Befehle: info, tipp, zurueck, lang, drehen, bild");
  }
}

void anzeigeTask(void*) {
  Wire.begin(I2C_SDA, I2C_SCL, 400000);
  expOut = 0xFF;
  expOut &= ~(1 << EX_USB);                   // USB-Buchse statt CAN
  expOut &= ~(1 << EX_LICHT);                 // Licht erst an, wenn das Bild steht
  expSchreiben();
  touchStart();
  anzeigeStart();                             // Panel hier anlegen: sein Interrupt läuft dann auf Kern 0
  expBit(EX_LCD_VDD, true);
  seiteZeichnen(); zeigen();
  licht(true);
  letzteAktion = millis();
  if (konfig.ok) xTaskCreatePinnedToCore(netzTask, "netz", 8192, nullptr, 1, nullptr, 1);

  int finger = 0, tx = 0, ty = 0, startX = 0;
  uint32_t fingerSeit = 0; bool langErledigt = false; int maxFinger = 0;
  uint32_t letztePruefung = 0; String stand;
  int otaGezeigt = -1;
  for (;;) {
    konsoleLesen();
    // Firmware-Update läuft: nur noch den Vorhang zeichnen
    int op = otaProzent;
    if (op != otaGezeigt) {
      if (op >= 0) {
        if (otaGezeigt < 0) {
          if (!anzeigeAn) { anzeigeAn = true; licht(true); }
          otaHinweis(); vTaskDelay(pdMS_TO_TICKS(2000));
          otaSpalte = 0; otaBalken(0);
          esp_lcd_rgb_panel_set_pclk(panel, 16000000);   // weniger Arbeit für Kern 0, solange geschrieben wird
          otaBildBereit = true;
        } else otaBalken(op);
      } else { otaSpalte = 0; esp_lcd_rgb_panel_set_pclk(panel, 30000000); zeichnen(); }
      otaGezeigt = op;
    }
    if (otaGezeigt >= 0) { vTaskDelay(pdMS_TO_TICKS(20)); continue; }

    JsonDocument* neu = nullptr;
    if (neuDoc) { xSemaphoreTake(sperre, portMAX_DELAY); neu = neuDoc; neuDoc = nullptr; xSemaphoreGive(sperre); }
    if (neu) {
      delete doc; doc = neu;
      ausMin = constrain((int)((*doc)["aus_min"] | 5), 0, 240);
      if (seite >= anzahlSeiten()) seite = 0;
      bildId = "-";
      zeichnen();
    }
    if (bildNeu) { bildNeu = false; bildId = "-"; zeichnen(); }

    // Touch: Antippen (kurz) = weiter bzw. links zurück; lang = aus; drei Finger 2 s = drehen
    int x, y, n = touchLesen(x, y);
    int f = fern; fern = 0;
    if (f == 3) drehen();
    if (n >= 0) {
      if (n > 0 && finger == 0) { fingerSeit = millis(); langErledigt = false; maxFinger = n; startX = x; }
      if (n > 0) { tx = x; ty = y; if (n > maxFinger) maxFinger = n; }
      if (n > 0 && !langErledigt && millis() - fingerSeit > 1500 && maxFinger == 1 && anzeigeAn) { langErledigt = true; anzeigeSchalten(false); }
      if (n > 0 && !langErledigt && millis() - fingerSeit > 2000 && maxFinger >= 3) { langErledigt = true; drehen(); }
      if (n == 0 && finger > 0 && !langErledigt) {       // losgelassen: Antippen
        if (!anzeigeAn) anzeigeSchalten(true);
        else if (anzahlSeiten() > 1 && maxFinger == 1) {
          seite = startX < BREITE / 4 ? (seite + anzahlSeiten() - 1) % anzahlSeiten() : (seite + 1) % anzahlSeiten();
          zeichnen();
        }
        letzteAktion = millis();
      }
      if (n > 0) letzteAktion = millis();
      finger = n;
    } else if (finger > 0 && !langErledigt && millis() - fingerSeit > 1500 && maxFinger == 1 && anzeigeAn) {
      langErledigt = true; anzeigeSchalten(false);        // Finger liegt still (keine neuen Meldungen)
    }
    if (f == 1 || f == 4) {
      if (!anzeigeAn) anzeigeSchalten(true);
      else { seite = f == 4 ? (seite + anzahlSeiten() - 1) % anzahlSeiten() : (seite + 1) % anzahlSeiten(); zeichnen(); }
      letzteAktion = millis();
    }
    if (f == 2) anzeigeSchalten(!anzeigeAn);

    if (anzeigeAn && ausMin > 0 && (int32_t)(millis() - letzteAktion) > (int32_t)(ausMin * 60000)) anzeigeSchalten(false);

    // Uhr / offline / WLAN-Stand: nur neu zeichnen, wenn sich etwas geändert hat
    if (millis() - letztePruefung > 2000) {
      letztePruefung = millis();
      String s = String(offline()) + uhrText() + wlanOk + ipText;
      if (s != stand) { stand = s; zeichnen(); }
    }
    vTaskDelay(pdMS_TO_TICKS(15));
  }
}

void setup() {
  Serial0.begin(115200);
  Serial.setTxTimeoutMs(0);                   // native USB ohne offenes Terminal: nicht warten
  Serial.begin();
  delay(100);
  konsole.println("\nFloraSpec Display 7\" " VERSION);
  sperre = xSemaphoreCreateMutex();
  { Preferences p; p.begin("anzeige", true); gedreht = p.getBool("gedreht", false); p.end(); }
  konfigLaden();
  konsole.printf("Konfiguration: %s (%s)\n", konfig.ok ? "ok" : "fehlt", konfig.name);
  xTaskCreatePinnedToCore(anzeigeTask, "anzeige", 16384, nullptr, 2, nullptr, 0);
}

void loop() { vTaskDelete(nullptr); }
