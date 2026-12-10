// BOOT-Taster und Einrichtungsmodus (ab floraspec-10) – Ablauf siehe einrichtung.h
#include "einrichtung.h"
#include "konfig.h"
#include "diagnose.h"
#include "verbund_intern.h"   // httpEmpfangen
#include "puffer.h"
#include <WiFi.h>
#include <WiFiProv.h>
#include <ESPmDNS.h>
#include <Preferences.h>
#include "esp_wps.h"
#include "esp_wifi.h"
#include "esp_mac.h"
#include "esp_random.h"
#include "esp_https_server.h"
#include "esp_srp.h"
#include "psa/crypto.h"
#include "mbedtls/pk.h"
#include "mbedtls/x509_crt.h"

extern const char *floraspecFirmware;

#define TASTER_PIN 0
#define LED_PIN 48
#define HELL 40                                   // LED-Helligkeit (0–255), die WS2812 blendet sonst
#define WARNEN_MS 2000                            // ab hier blinkt es gelb
#define RESET_MS 7000                             // ab hier rot: loslassen = Werkseinstellungen
#define KURZ_MAX_MS 1500                          // kürzer = Bestätigen
#define WPS_MS (2UL * 60 * 1000)
#define BLE_MS (15UL * 60 * 1000)
#define ANFRAGE_MS (3UL * 60 * 1000)              // so lange wartet eine Anfrage von FloraSpec auf den Tastendruck
#define WLAN_WEG_MS 60000
#define BLE_BENUTZER "wifiprov"                   // Vorgabe der Espressif-Apps

enum LedArt : uint8_t { LED_AUS, LED_SUCHT, LED_BEREIT, LED_ANFRAGE, LED_RUHE, LED_FERTIG };
static volatile LedArt ledArt = LED_AUS;
static volatile uint32_t kurzZuletzt = 0;
static volatile bool kurzNeu = false;

uint32_t tasterKurzZuletzt() { return kurzZuletzt; }
void tasterLedAnfrage(bool an) { ledArt = an ? LED_ANFRAGE : LED_AUS; }

static void led(uint8_t r, uint8_t g, uint8_t b) { rgbLedWrite(LED_PIN, r, g, b); }

// Bluetooth-Code (ab floraspec-16; vorher fest und öffentlich „floraspeccam“ – jeder in Funkreichweite konnte der
// Kamera im Einrichtungsmodus sein eigenes WLAN unterschieben). Jede Kamera würfelt ihn einmal selbst und behält ihn
// im NVS-Bereich „blepop“, den auch der Werksreset nicht löscht. Erfahren kann ihn nur, wer die Kamera schon hat:
// FloraSpec (mit Kamera-Passwort über /status, Anzeige unter Geräte) oder wer am USB-Kabel mitliest.
const char *bleCode() {
  static char code[11] = "";
  if (code[0]) return code;
  Preferences p;
  if (p.begin("blepop", false)) {
    if (p.getString("pop", code, sizeof(code)) != 10) {
      static const char ZEICHEN[] = "abcdefghjkmnpqrstuvwxyz23456789";   // ohne l/i/o/0/1 (verwechselbar)
      for (int i = 0; i < 10; i++) code[i] = ZEICHEN[esp_random() % (sizeof(ZEICHEN) - 1)];
      code[10] = 0;
      p.putString("pop", code);
    }
    p.end();
  }
  return code;
}

// wlanBehalten: WLAN-Name und -Passwort für den Einrichtungsmodus aufheben – die Kamera ist danach gleich
// wieder im WLAN und kann in FloraSpec neu eingebunden werden (nur über FloraSpec, nicht über den Taster)
static void werkReset(bool wlanBehalten = false) {
  Serial.println("Werkseinstellungen – Name, Schlüssel und Plan werden gelöscht");
  diagFehler(wlanBehalten ? "werkreset_wlan" : "werkreset");
  diagSichern();
  konfigLoeschen();
  pufferWerkReset();
  Preferences e;
  if (e.begin("einr", false)) {
    e.clear();
    if (wlanBehalten && konfig.ssid[0]) {
      e.putString("ssid", konfig.ssid);
      e.putString("pw", konfig.wlanPasswort);
    }
    e.end();
  }
  esp_wifi_restore();                       // gespeichertes WLAN des ESP vergessen
  for (int i = 0; i < 3; i++) {
    led(HELL, 0, 0);
    delay(200);
    led(0, 0, 0);
    delay(200);
  }
  ESP.restart();
}

// Muster der Status-LED (nur im Einrichtungsmodus; im Normalbetrieb bleibt sie aus)
static void ledMuster(uint32_t t) {
  switch (ledArt) {
    case LED_SUCHT:   (t / 500) % 2 ? led(0, 0, 0) : led(0, 0, HELL); break;             // blau blinkend
    case LED_BEREIT:  led(0, 0, HELL / 2); break;                                         // blau
    case LED_ANFRAGE: (t / 150) % 2 ? led(0, 0, 0) : led(0, HELL, 0); break;              // grün, schnell
    case LED_RUHE:    t % 3000 < 80 ? led(0, 0, HELL) : led(0, 0, 0); break;              // kurzes Blau alle 3 s
    case LED_FERTIG:  led(0, HELL, 0); break;                                             // grün
    default:          led(0, 0, 0); break;
  }
}

static void tasterAufgabe(void *) {
  pinMode(TASTER_PIN, INPUT_PULLUP);
  uint32_t seit = 0, blitzBis = 0;
  bool vorher = true;                        // LED war von uns an → einmal ausschalten
  for (;;) {
    uint32_t jetzt = millis();
    bool unten = digitalRead(TASTER_PIN) == LOW;
    if (unten && !seit) seit = jetzt ? jetzt : 1;
    if (!unten && seit) {
      uint32_t d = jetzt - seit;
      seit = 0;
      if (d >= RESET_MS) werkReset(false);
      if (d >= 30 && d < KURZ_MAX_MS) {
        kurzZuletzt = jetzt ? jetzt : 1;
        kurzNeu = true;
        blitzBis = jetzt + 400;
        Serial.println("BOOT-Taster: kurz gedrückt (bestätigt)");
      }
    }
    bool an = true;
    if (seit && jetzt - seit >= RESET_MS) led(HELL, 0, 0);                                // rot: jetzt loslassen
    else if (seit && jetzt - seit >= WARNEN_MS) (jetzt / 125) % 2 ? led(0, 0, 0) : led(HELL, HELL / 2, 0);
    else if (jetzt < blitzBis) led(0, HELL, HELL / 2);                                     // kurz bestätigt
    else if (ledArt != LED_AUS) ledMuster(jetzt);
    else {
      an = false;
      if (vorher) led(0, 0, 0);
    }
    vorher = an;
    vTaskDelay(pdMS_TO_TICKS(20));
  }
}

// POST /werkreset (mit Kamera-Passwort): dasselbe wie 7 s BOOT – z. B. wenn FloraSpec die Kamera entfernt.
// POST /werkreset?wlan=behalten: WLAN bleibt, die Kamera wartet gleich im WLAN aufs neue Einbinden.
bool floraspecErlaubt(httpd_req_t *req);
static esp_err_t werkreset_handler(httpd_req_t *req) {
  if (!floraspecErlaubt(req)) return ESP_OK;
  httpd_resp_set_type(req, "application/json");
  httpd_resp_send(req, "{\"ok\":1,\"neustart\":1}", HTTPD_RESP_USE_STRLEN);
  char q[32] = "", w[12] = "";
  static bool behalten;
  behalten = httpd_req_get_url_query_str(req, q, sizeof(q)) == ESP_OK && httpd_query_key_value(q, "wlan", w, sizeof(w)) == ESP_OK
             && !strcmp(w, "behalten");
  xTaskCreate([](void *) { delay(1500); werkReset(behalten); }, "werkreset", 6144, nullptr, 2, nullptr);
  return ESP_OK;
}

void werkresetHandlerRegistrieren(httpd_handle_t server) {
  static const httpd_uri_t uri = {.uri = "/werkreset", .method = HTTP_POST, .handler = werkreset_handler, .user_ctx = nullptr};
  if (httpd_register_uri_handler(server, &uri) != ESP_OK) diagFehler("server_start", "werkreset");
}

void tasterStart() {
  xTaskCreate(tasterAufgabe, "taster", 6144, nullptr, 2, nullptr);
}

// ===================== Einrichtungsmodus =====================

static Preferences einr;
static char ssid[33] = "", wpw[65] = "";
static char *zert = nullptr, *schl = nullptr;
static char mdnsName[24], macText[18];
static volatile bool wlanDa = false;
static volatile bool wpsAn = false;
static uint32_t fensterStart = 0;
static bool fensterOffen = false;
static httpd_handle_t srv = nullptr;
static SemaphoreHandle_t sperre;
static struct {
  bool da;
  uint32_t zeit;
  char name[33];
  uint8_t hash[32];
  bool ledsAus;
} anfrage;
static volatile bool bestaetigt = false;

static void wpsStarten() {
  esp_wps_config_t c;
  memset(&c, 0, sizeof(c));
  c.wps_type = WPS_TYPE_PBC;
  snprintf(c.factory_info.manufacturer, sizeof(c.factory_info.manufacturer), "FloraSpec");
  snprintf(c.factory_info.model_number, sizeof(c.factory_info.model_number), "%s", floraspecFirmware);
  snprintf(c.factory_info.model_name, sizeof(c.factory_info.model_name), "FloraSpecCam");
  snprintf(c.factory_info.device_name, sizeof(c.factory_info.device_name), "%s", mdnsName);
  if (esp_wifi_wps_enable(&c) != ESP_OK) return;
#if ESP_IDF_VERSION >= ESP_IDF_VERSION_VAL(6, 0, 0)
  if (esp_wifi_wps_start() == ESP_OK) wpsAn = true;
#else
  if (esp_wifi_wps_start(0) == ESP_OK) wpsAn = true;
#endif
}

static void wpsStoppen() {
  if (!wpsAn) return;
  wpsAn = false;
  esp_wifi_wps_disable();
}

static void wlanEreignis(arduino_event_id_t ereignis, arduino_event_info_t) {
  switch (ereignis) {
    case ARDUINO_EVENT_WPS_ER_SUCCESS:
      Serial.println("WPS: WLAN-Daten vom Router bekommen");
      wpsStoppen();
      WiFi.begin();
      break;
    case ARDUINO_EVENT_WPS_ER_FAILED:
    case ARDUINO_EVENT_WPS_ER_TIMEOUT:
      wpsStoppen();
      if (fensterOffen && millis() - fensterStart < WPS_MS) wpsStarten();     // innerhalb der 2 Minuten weiter
      break;
    case ARDUINO_EVENT_PROV_CRED_RECV:
      Serial.println("Bluetooth: WLAN-Daten bekommen");
      wpsStoppen();                          // WPS würde das Verbinden stören
      break;
    case ARDUINO_EVENT_PROV_CRED_FAIL:
      Serial.println("Bluetooth: WLAN-Daten passen nicht");
      break;
    case ARDUINO_EVENT_WIFI_STA_GOT_IP:
      wlanDa = true;
      break;
    default: break;
  }
}

static void fensterOeffnen() {
  char ble[24];
  snprintf(ble, sizeof(ble), "PROV_FloraSpec_%s", mdnsName + 14);
  const char *pop = bleCode();
  Serial.printf("Einrichtung: WPS 2 Min. und Bluetooth „%s“ 15 Min. – WLAN-Daten werden gesucht\n", ble);
  Serial.printf("FLORASPEC-BLE-CODE:%s\n", pop);
  // Bluetooth-Einrichtung (Espressif-Protokoll, Sicherheit 2 = SRP6a + AES-GCM). Benutzer „wifiprov“, Passwort =
  // Bluetooth-Code dieser Kamera (bleCode) – ohne ihn kommt niemand in Funkreichweite an die Einrichtung.
  // Salt + Verifier rechnet die Kamera selbst aus. Bluetooth-Speicher wird danach freigegeben;
  // ein neues Fenster gibt es nur über einen Neustart.
  static protocomm_security2_params_t sec2;
  char *salt = nullptr, *verifier = nullptr;
  int vlen = 0;
  if (esp_srp_gen_salt_verifier(BLE_BENUTZER, strlen(BLE_BENUTZER), pop, strlen(pop),
                                &salt, 16, &verifier, &vlen) == ESP_OK) {
    sec2 = {.salt = salt, .salt_len = 16, .verifier = verifier, .verifier_len = (uint16_t)vlen};
    WiFiProv.beginProvision(NETWORK_PROV_SCHEME_BLE, NETWORK_PROV_SCHEME_HANDLER_FREE_BTDM, NETWORK_PROV_SECURITY_2,
                            (const char *)&sec2, ble, nullptr, nullptr, true);
  } else {
    diagFehler("einrichtung", "srp");
  }
  fensterStart = millis();
  fensterOffen = true;
  wpsStarten();
  ledArt = LED_SUCHT;
}

static void fensterSchliessen() {
  if (!fensterOffen) return;
  fensterOffen = false;
  wpsStoppen();
  WiFiProv.endProvision();
}

static int zufall(void *, unsigned char *b, size_t n) {
  esp_fill_random(b, n);
  return 0;
}

// Eigenes Schlüsselpaar (P-256) + selbst ausgestelltes Zertifikat. FloraSpec merkt sich beim Einbinden den
// Fingerabdruck des Zertifikats – der private Schlüssel verlässt die Kamera nie.
static bool schluesselErzeugen() {
  if (psa_crypto_init() != PSA_SUCCESS) return false;
  psa_key_attributes_t a = PSA_KEY_ATTRIBUTES_INIT;
  psa_set_key_type(&a, PSA_KEY_TYPE_ECC_KEY_PAIR(PSA_ECC_FAMILY_SECP_R1));
  psa_set_key_bits(&a, 256);
  psa_set_key_usage_flags(&a, PSA_KEY_USAGE_SIGN_HASH | PSA_KEY_USAGE_EXPORT);
  psa_set_key_algorithm(&a, PSA_ALG_ECDSA(PSA_ALG_SHA_256));
  mbedtls_svc_key_id_t id;
  if (psa_generate_key(&a, &id) != PSA_SUCCESS) return false;
  mbedtls_pk_context pk;
  mbedtls_pk_init(&pk);
  int r = mbedtls_pk_copy_from_psa(id, &pk);
  psa_destroy_key(id);
  schl = (char *)calloc(1, 800);
  zert = (char *)calloc(1, 1500);
  if (!r) r = mbedtls_pk_write_key_pem(&pk, (unsigned char *)schl, 800);
  mbedtls_x509write_cert c;
  mbedtls_x509write_crt_init(&c);
  if (!r) {
    char dn[80];
    snprintf(dn, sizeof(dn), "CN=%s.local,O=FloraSpec", mdnsName);
    uint8_t seriennr[16];
    zufall(nullptr, seriennr, sizeof(seriennr));
    seriennr[0] = (seriennr[0] & 0x7F) | 0x01;
    mbedtls_x509write_crt_set_version(&c, MBEDTLS_X509_CRT_VERSION_3);
    mbedtls_x509write_crt_set_md_alg(&c, MBEDTLS_MD_SHA256);
    mbedtls_x509write_crt_set_subject_key(&c, &pk);
    mbedtls_x509write_crt_set_issuer_key(&c, &pk);
    r = mbedtls_x509write_crt_set_subject_name(&c, dn);
    if (!r) r = mbedtls_x509write_crt_set_issuer_name(&c, dn);
    if (!r) r = mbedtls_x509write_crt_set_serial_raw(&c, seriennr, sizeof(seriennr));
    if (!r) r = mbedtls_x509write_crt_set_validity(&c, "20260101000000", "20510101000000");
    if (!r) r = mbedtls_x509write_crt_pem(&c, (unsigned char *)zert, 1500);
  }
  mbedtls_x509write_crt_free(&c);
  mbedtls_pk_free(&pk);
  if (r) {
    Serial.printf("Schlüssel erzeugen fehlgeschlagen: -0x%x\n", -r);
    diagFehler("schluessel", "");
    return false;
  }
  einr.putString("zert", zert);
  einr.putString("schl", schl);
  return true;
}

static bool schluesselHolen() {
  if (einr.isKey("zert") && einr.isKey("schl")) {
    String z = einr.getString("zert"), s = einr.getString("schl");
    zert = strdup(z.c_str());
    schl = strdup(s.c_str());
    if (zert && schl && strstr(zert, "BEGIN CERTIFICATE")) return true;
  }
  return schluesselErzeugen();
}

static void eintrag(uint8_t *&p, uint8_t typ, const void *d, size_t n) {
  *p++ = typ;
  *p++ = n & 0xFF;
  *p++ = (n >> 8) & 0xFF;
  memcpy(p, d, n);
  p += n;
}

// Bestätigte Anfrage übernehmen: alles in die Partition „floraspec“, dann Neustart als normale Kamera
static void uebernehmen() {
  size_t n = 7 * 3 + strlen(anfrage.name) + strlen(ssid) + strlen(wpw) + strlen(zert) + strlen(schl) + 32 + 1;
  uint8_t *b = (uint8_t *)malloc(n), *p = b;
  if (!b) ESP.restart();
  uint8_t leds = anfrage.ledsAus ? 1 : 0;
  eintrag(p, 1, anfrage.name, strlen(anfrage.name));
  eintrag(p, 2, ssid, strlen(ssid));
  eintrag(p, 3, wpw, strlen(wpw));
  eintrag(p, 4, zert, strlen(zert));
  eintrag(p, 5, schl, strlen(schl));
  eintrag(p, 6, anfrage.hash, 32);
  eintrag(p, 7, &leds, 1);
  bool ok = konfigSchreiben(b, p - b);
  memset(b, 0, n);
  free(b);
  if (!ok) {
    diagFehler("einrichtung", "schreiben");
    bestaetigt = false;
    return;
  }
  Serial.printf("Eingebunden als „%s“ – Neustart\n", anfrage.name);
  einr.clear();
  diagSichern();
  delay(4000);                               // FloraSpec sieht in der Zwischenzeit „bestätigt“
  ESP.restart();
}

static esp_err_t json(httpd_req_t *req, const char *status, const char *text) {
  httpd_resp_set_status(req, status);
  httpd_resp_set_type(req, "application/json");
  return httpd_resp_send(req, text, HTTPD_RESP_USE_STRLEN);
}

static esp_err_t info_handler(httpd_req_t *req) {
  char t[256];
  xSemaphoreTake(sperre, portMAX_DELAY);
  bool offen = anfrage.da && millis() - anfrage.zeit < ANFRAGE_MS;
  snprintf(t, sizeof(t), "{\"modus\":\"einrichtung\",\"mac\":\"%s\",\"firmware\":\"%s\",\"anfrage\":%d,"
           "\"bestaetigt\":%d,\"name\":\"%s\",\"rssi\":%d}",
           macText, floraspecFirmware, offen ? 1 : 0, bestaetigt ? 1 : 0, offen ? anfrage.name : "", (int)WiFi.RSSI());
  xSemaphoreGive(sperre);
  return json(req, "200 OK", t);
}

static bool nameGueltig(const char *n) {
  size_t l = strlen(n);
  if (!l || l > 31 || !isalnum((unsigned char)n[0])) return false;
  for (size_t i = 0; i < l; i++)
    if (!(islower((unsigned char)n[i]) || isdigit((unsigned char)n[i]) || n[i] == '-')) return false;
  return true;
}

// Body: Einträge Typ | Länge (u16) | Daten – 1 = Name, 6 = Passwort-Hash (32 Bytes), 7 = LEDs aus (1 Byte)
static esp_err_t anfrage_handler(httpd_req_t *req) {
  uint8_t b[160];
  if (req->content_len > sizeof(b)) return json(req, "400 Bad Request", "{\"fehler\":\"zu_gross\"}");
  size_t gelesen = 0;
  while (gelesen < req->content_len) {
    int r = httpEmpfangen(req, (char *)b + gelesen, req->content_len - gelesen);
    if (r <= 0) return ESP_FAIL;
    gelesen += r;
  }
  char name[33] = "";
  uint8_t hash[32];
  bool hashDa = false, ledsAus = false;
  for (size_t i = 0; i + 3 <= gelesen;) {
    size_t l = b[i + 1] | (b[i + 2] << 8);
    const uint8_t *d = b + i + 3;
    if (i + 3 + l > gelesen) return json(req, "400 Bad Request", "{\"fehler\":\"aufbau\"}");
    if (b[i] == 1 && l < sizeof(name)) {
      memcpy(name, d, l);
      name[l] = 0;
    } else if (b[i] == 6 && l == 32) {
      memcpy(hash, d, 32);
      hashDa = true;
    } else if (b[i] == 7 && l == 1) {
      ledsAus = d[0];
    }
    i += 3 + l;
  }
  if (!nameGueltig(name) || !hashDa) return json(req, "400 Bad Request", "{\"fehler\":\"daten\"}");
  xSemaphoreTake(sperre, portMAX_DELAY);
  bool offen = anfrage.da && millis() - anfrage.zeit < ANFRAGE_MS;
  bool gleich = offen && !strcmp(anfrage.name, name) && !memcmp(anfrage.hash, hash, 32) && anfrage.ledsAus == ledsAus;
  esp_err_t e;
  if (bestaetigt || (offen && !gleich)) {
    // Eine andere Anfrage wartet schon: nicht überschreiben (sonst könnte sich jemand dazwischendrängeln)
    e = json(req, "409 Conflict", "{\"fehler\":\"besetzt\"}");
  } else {
    if (!gleich) {
      strlcpy(anfrage.name, name, sizeof(anfrage.name));
      memcpy(anfrage.hash, hash, 32);
      anfrage.ledsAus = ledsAus;
      anfrage.zeit = millis();
      anfrage.da = true;
      kurzNeu = false;                         // nur ein Druck NACH der Anfrage zählt
      ledArt = LED_ANFRAGE;
      Serial.printf("FloraSpec möchte die Kamera als „%s“ einbinden – zum Bestätigen kurz BOOT drücken\n", name);
    }
    e = json(req, "202 Accepted", "{\"warte\":\"taster\"}");
  }
  memset(hash, 0, sizeof(hash));
  xSemaphoreGive(sperre);
  return e;
}

static void serverStarten() {
  httpd_ssl_config_t conf = HTTPD_SSL_CONFIG_DEFAULT();
  conf.servercert = (const uint8_t *)zert;
  conf.servercert_len = strlen(zert) + 1;
  conf.prvtkey_pem = (const uint8_t *)schl;
  conf.prvtkey_len = strlen(schl) + 1;
  conf.httpd.stack_size = 12288;
  conf.httpd.max_open_sockets = 3;
  conf.httpd.lru_purge_enable = true;
  if (httpd_ssl_start(&srv, &conf) != ESP_OK) {
    diagFehler("server_start", "einrichtung");
    return;
  }
  static const httpd_uri_t info = {.uri = "/einrichtung", .method = HTTP_GET, .handler = info_handler, .user_ctx = nullptr};
  static const httpd_uri_t post = {.uri = "/einrichtung", .method = HTTP_POST, .handler = anfrage_handler, .user_ctx = nullptr};
  httpd_register_uri_handler(srv, &info);
  httpd_register_uri_handler(srv, &post);
}

void einrichtungLaufen() {
  sperre = xSemaphoreCreateMutex();
  einr.begin("einr", false);
  uint8_t mac[6];
  esp_read_mac(mac, ESP_MAC_WIFI_STA);
  snprintf(mdnsName, sizeof(mdnsName), "floraspec-neu-%02x%02x", mac[4], mac[5]);
  snprintf(macText, sizeof(macText), "%02x:%02x:%02x:%02x:%02x:%02x", mac[0], mac[1], mac[2], mac[3], mac[4], mac[5]);
  Serial.printf("FloraSpecCam %s: keine Konfiguration – Einrichtungsmodus (%s)\n", floraspecFirmware, mdnsName);
  WiFi.onEvent(wlanEreignis);
  WiFi.setHostname(mdnsName);
  ledArt = LED_SUCHT;

  // WLAN aus einer früheren Einrichtung (Kamera wurde vor dem Einbinden neu gestartet)?
  if (einr.isKey("ssid")) {
    einr.getString("ssid", ssid, sizeof(ssid));
    einr.getString("pw", wpw, sizeof(wpw));
    WiFi.mode(WIFI_STA);
    WiFi.begin(ssid, wpw);
    for (uint32_t t = millis(); !wlanDa && millis() - t < 30000;) delay(200);
    if (!wlanDa) {
      WiFi.disconnect(true);
      delay(200);
    }
  }
  if (!wlanDa) fensterOeffnen();
  while (!wlanDa) {
    if (fensterOffen && wpsAn && millis() - fensterStart > WPS_MS) wpsStoppen();
    if (fensterOffen && millis() - fensterStart > BLE_MS) {
      fensterSchliessen();
      ledArt = LED_RUHE;
      Serial.println("Einrichtungsfenster zu – kurz BOOT drücken für ein neues");
    }
    if (!fensterOffen && kurzNeu) ESP.restart();
    delay(100);
  }
  fensterSchliessen();
  strlcpy(ssid, WiFi.SSID().c_str(), sizeof(ssid));
  strlcpy(wpw, WiFi.psk().c_str(), sizeof(wpw));
  einr.putString("ssid", ssid);
  einr.putString("pw", wpw);
  Serial.printf("Im WLAN „%s“: %s – erzeuge Schlüssel …\n", ssid, WiFi.localIP().toString().c_str());
  if (!schluesselHolen()) {
    delay(5000);
    ESP.restart();
  }
  if (MDNS.begin(mdnsName)) {
    MDNS.addService("floraspec-einr", "tcp", 443);
    MDNS.addServiceTxt("floraspec-einr", "tcp", "mac", (const char *)macText);
    MDNS.addServiceTxt("floraspec-einr", "tcp", "fw", floraspecFirmware);
  }
  serverStarten();
  ledArt = LED_BEREIT;
  Serial.printf("Bereit: FloraSpec findet die Kamera als %s.local – „Kamera im WLAN einbinden“\n", mdnsName);
  enableLoopWDT();

  uint32_t wegSeit = 0;
  for (;;) {
    if (WiFi.status() != WL_CONNECTED) {
      if (!wegSeit) wegSeit = millis();
      if (millis() - wegSeit > WLAN_WEG_MS) ESP.restart();
    } else {
      wegSeit = 0;
    }
    xSemaphoreTake(sperre, portMAX_DELAY);
    bool offen = anfrage.da && millis() - anfrage.zeit < ANFRAGE_MS;
    if (anfrage.da && !offen && !bestaetigt) {
      anfrage.da = false;
      ledArt = LED_BEREIT;
    }
    bool los = offen && kurzNeu && !bestaetigt;
    if (los) bestaetigt = true;
    kurzNeu = false;
    xSemaphoreGive(sperre);
    if (los) {
      ledArt = LED_FERTIG;
      uebernehmen();
      if (!bestaetigt) ledArt = LED_ANFRAGE;
    }
    feedLoopWDT();
    delay(50);
  }
}
