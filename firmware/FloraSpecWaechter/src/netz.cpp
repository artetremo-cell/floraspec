#include "netz.h"
#include <WiFi.h>
#include <DNSServer.h>
#include <ESPmDNS.h>
#include <esp_wifi.h>
#include <time.h>
#include "konfig.h"

static DNSServer s_dns;
static bool s_ap = false;
static bool s_mdns = false;
static uint32_t s_letzterVersuchMs = 0;
static uint32_t s_getrenntSeitMs = 0;      // 0 = verbunden
static uint32_t s_apOhneGastSeitMs = 0;
static volatile bool s_neuAnfordern = false;
static const char *s_neuGrund = "";
static volatile uint32_t s_trennungen = 0;
static volatile int s_letzterGrund = 0;
static bool s_warVerbunden = false;
static volatile bool s_jetztVerbinden = false;
static uint32_t s_testBisMs = 0;
static bool s_apNachTest = false;          // Einrichtungs-WLAN fuer den Verbindungstest kurz aus

String netzApName() {
  uint8_t mac[6];
  WiFi.macAddress(mac);
  char buf[32];
  snprintf(buf, sizeof(buf), "FloraSpec-Waechter-%02X%02X", mac[4], mac[5]);
  return String(buf);
}

static void apStarten() {
  if (s_ap) return;
  WiFi.mode(WIFI_AP_STA);   // STA-Teil fuer die Netzsuche
  WiFi.softAPConfig(IPAddress(192, 168, 4, 1), IPAddress(192, 168, 4, 1), IPAddress(255, 255, 255, 0));
  // Ist das Heimnetz schon verbunden, muss der AP auf dessen Kanal (sonst springt er hin und her)
  int kanal = (WiFi.status() == WL_CONNECTED && WiFi.channel() > 0) ? WiFi.channel() : 1;
  WiFi.softAP(netzApName().c_str(), nullptr, kanal);   // offen: nur zur Einrichtung
  s_dns.setErrorReplyCode(DNSReplyCode::NoError);
  s_dns.start(53, "*", IPAddress(192, 168, 4, 1));
  s_ap = true;
  s_apOhneGastSeitMs = millis();
  Serial.printf("[NETZ] Einrichtungs-WLAN \"%s\" aktiv, http://192.168.4.1\n", netzApName().c_str());
}

static void apStoppen() {
  if (!s_ap) return;
  s_dns.stop();
  WiFi.softAPdisconnect(true);
  WiFi.mode(WIFI_STA);
  s_ap = false;
  Serial.println("[NETZ] Einrichtungs-WLAN aus");
}

// Fester Zugangspunkt: nach 3 vergeblichen Versuchen (~90 s) wird ersatzweise jeder Sender des Netzes
// genommen (Melder bleibt erreichbar); alle 15 min wird der feste wieder versucht.
static int s_festFehlversuche = 0;
static uint32_t s_festVersuchMs = 0;

// Trotz Sortierung nach Staerke landet etwa jeder dritte Start beim schwachen Sender eines Mesh-Netzes (gemessen: -80 statt
// -52 dBm). Darum nach dem Start bis zu zweimal neu suchen. Wer nur schwachen Empfang hat, verliert damit ein paar Sekunden.
static const int SCHWACH_DBM = -70;
static int s_nachsuchen = 2;

static void staVerbinden() {
  if (konfig.ssid.isEmpty()) return;
  WiFi.disconnect(false, false);
  delay(100);
  WiFi.setHostname(konfig.hostname.c_str());
  // alle Kanaele absuchen und den staerksten Sender nehmen (Mesh/Repeater, Kanalwechsel der FRITZ!Box)
  WiFi.setScanMethod(WIFI_ALL_CHANNEL_SCAN);
  WiFi.setSortMethod(WIFI_CONNECT_AP_BY_SIGNAL);
  uint8_t fest[6];
  if (konfig.apFest.length() && macLesen(konfig.apFest, fest) && s_festFehlversuche < 3) {
    s_festFehlversuche++;
    s_festVersuchMs = millis();
    Serial.printf("[NETZ] verbinde mit festem Zugangspunkt %s (Versuch %d)\n", konfig.apFest.c_str(), s_festFehlversuche);
    WiFi.begin(konfig.ssid.c_str(), konfig.wlanPass.c_str(), 0, fest);
  } else {
    WiFi.begin(konfig.ssid.c_str(), konfig.wlanPass.c_str());
  }
  s_letzterVersuchMs = millis();
}

static int s_txVorher = -1;   // in 0,25 dBm, vor dem Hochsetzen

static void wlanEreignis(WiFiEvent_t ev, WiFiEventInfo_t info) {
  if (ev == ARDUINO_EVENT_WIFI_STA_DISCONNECTED) {
    s_letzterGrund = info.wifi_sta_disconnected.reason;
    if (s_warVerbunden) { s_trennungen++; s_warVerbunden = false; }
  } else if (ev == ARDUINO_EVENT_WIFI_STA_GOT_IP) {
    s_warVerbunden = true;
    // Sendeleistung fest auf Maximum (19,5 dBm): Nachbar-Melder sollen die Messpakete laut hoeren
    int8_t tx = 0;
    if (esp_wifi_get_max_tx_power(&tx) == ESP_OK && s_txVorher < 0) s_txVorher = tx;
    esp_wifi_set_max_tx_power(78);
  }
}

int netzSendeleistungVorher() { return s_txVorher; }
int netzSendeleistung() { int8_t tx = 0; return esp_wifi_get_max_tx_power(&tx) == ESP_OK ? tx : -1; }

// Der Arduino-Kern startet den WLAN-Treiber mit A-MPDU (Paketbuendelung). Fuer gebuendelte Pakete
// liefert der ESP32 keine Kanalmessung (CSI) -> Treiber einmal ohne A-MPDU neu initialisieren.
// Dann kann der Router keine Block-Ack-Vereinbarung treffen und schickt jedes Paket einzeln.
static void wlanOhneBuendelung() {
  WiFi.mode(WIFI_STA);          // sorgt dafuer, dass der Arduino-Kern seine Grundinitialisierung macht
  esp_wifi_stop();
  esp_wifi_deinit();
  wifi_init_config_t cfg = WIFI_INIT_CONFIG_DEFAULT();
  cfg.ampdu_rx_enable = 0;
  cfg.ampdu_tx_enable = 0;
  esp_err_t e = esp_wifi_init(&cfg);
  esp_wifi_set_storage(WIFI_STORAGE_RAM);
  esp_wifi_set_mode(WIFI_MODE_STA);
  // feste, niedrige Senderate (HT20 MCS0, 6,5 Mbit/s): sonst faellt die Ratenanpassung bis auf
  // 11b herunter; ausserdem brauchen die Null-Data-Messpakete eine feste OFDM-Rate
  esp_err_t r = esp_wifi_config_80211_tx_rate(WIFI_IF_STA, WIFI_PHY_RATE_MCS0_LGI);
  esp_wifi_start();
  Serial.printf("[NETZ] WLAN-Treiber ohne A-MPDU neu gestartet (%d), Senderate MCS0 (%d)\n", e, r);
}

void netzStart() {
  WiFi.persistent(false);
  wlanOhneBuendelung();
  WiFi.onEvent(wlanEreignis);
  WiFi.setHostname(konfig.hostname.c_str());
  wifi_country_t land = {"DE", 1, 13, 20, WIFI_COUNTRY_POLICY_MANUAL};
  if (konfig.ssid.isEmpty()) {
    apStarten();
  } else {
    WiFi.mode(WIFI_STA);
    staVerbinden();
    s_getrenntSeitMs = millis();
  }
  esp_wifi_set_country(&land);
  WiFi.setSleep(false);       // kein Stromsparen: sonst kommen die Messpakete unregelmaessig
  WiFi.setAutoReconnect(true);
  configTzTime("CET-1CEST,M3.5.0,M10.5.0/3", "pool.ntp.org", "time.cloudflare.com", "fritz.box");
}

bool netzImHeimnetz() { return WiFi.status() == WL_CONNECTED && WiFi.localIP() != IPAddress(0, 0, 0, 0); }
bool netzApAktiv() { return s_ap; }
uint32_t netzTrennungen() { return s_trennungen; }
int netzLetzterGrund() { return s_letzterGrund; }

void netzJetztVerbinden() { s_jetztVerbinden = true; }

void netzNeuAufbauen(const char *grund) {
  s_festFehlversuche = 0;
  s_neuGrund = grund;
  s_neuAnfordern = true;
}

void netzDnsBearbeiten() {
  if (s_ap) s_dns.processNextRequest();
}

void netzTick() {
  uint32_t ms = millis();
  if (konfig.ssid.isEmpty()) return;   // reiner Einrichtungsmodus

  if (s_jetztVerbinden) {
    s_jetztVerbinden = false;
    Serial.printf("[NETZ] verbinde mit \"%s\"\n", konfig.ssid.c_str());
    // Im AP+STA-Doppelbetrieb scheitert die Anmeldung oft (Grund 2/39, Kanalwechsel).
    // Darum Einrichtungs-WLAN fuer den Test kurz abschalten und danach wieder oeffnen.
    if (s_ap) {
      delay(300);   // Antwort an den Browser noch rausschicken
      apStoppen();
      s_apNachTest = true;
    }
    staVerbinden();
    s_testBisMs = ms + 25000;
    if (!s_getrenntSeitMs) s_getrenntSeitMs = ms;
  }

  // Ende des Verbindungstests: Einrichtungs-WLAN wieder an (bei Erfolg auf dem Heimnetz-Kanal,
  // damit die Seite die IP anzeigen kann; schaltet sich dann nach 2 min ohne Gast ab)
  if (s_apNachTest && (netzImHeimnetz() || (int32_t)(ms - s_testBisMs) >= 0)) {
    s_apNachTest = false;
    Serial.printf("[NETZ] Test %s, Einrichtungs-WLAN wieder an\n", netzImHeimnetz() ? "ok" : "fehlgeschlagen");
    apStarten();
  }

  if (s_neuAnfordern) {
    s_neuAnfordern = false;
    Serial.printf("[NETZ] WLAN wird neu aufgebaut (%s)\n", s_neuGrund);
    staVerbinden();
  }

  if (netzImHeimnetz()) {
    if (s_getrenntSeitMs) {
      Serial.printf("[NETZ] verbunden: %s (%s, Kanal %d), IP %s, RSSI %d\n", WiFi.SSID().c_str(),
                    macText(WiFi.BSSID()).c_str(), WiFi.channel(), WiFi.localIP().toString().c_str(), WiFi.RSSI());
      s_getrenntSeitMs = 0;
      if (WiFi.RSSI() >= SCHWACH_DBM) s_nachsuchen = 0;
      if (s_nachsuchen > 0 && konfig.apFest.isEmpty() && !s_ap) {
        s_nachsuchen--;
        Serial.println("[NETZ] schwacher Sender, suche noch einmal nach einem staerkeren");
        staVerbinden();
        return;
      }
    }
    // fester Zugangspunkt gewuenscht, aber ersatzweise woanders verbunden -> alle 15 min neu versuchen
    uint8_t fest[6];
    if (konfig.apFest.length() && macLesen(konfig.apFest, fest)) {
      if (memcmp(WiFi.BSSID(), fest, 6) == 0) s_festFehlversuche = 0;
      else if ((int32_t)(ms - s_festVersuchMs) > (int32_t)(15UL * 60UL * 1000UL)) {
        Serial.println("[NETZ] versuche wieder den festen Zugangspunkt");
        s_festFehlversuche = 0;
        staVerbinden();
        return;
      }
    }
    if (!s_mdns) {
      s_mdns = MDNS.begin(konfig.hostname.c_str());
      if (s_mdns) MDNS.addService("http", "tcp", 80);
    }
    // Ersatz-Einrichtungsnetz abschalten, sobald niemand mehr dran ist (2 min)
    if (s_ap) {
      if (WiFi.softAPgetStationNum() > 0) s_apOhneGastSeitMs = ms;
      // vorzeichenbehaftet: apStarten() kann s_apOhneGastSeitMs NACH ms gesetzt haben
      else if ((int32_t)(ms - s_apOhneGastSeitMs) > (int32_t)(2UL * 60UL * 1000UL)) apStoppen();
    }
    return;
  }

  // nicht verbunden
  if (!s_getrenntSeitMs) {
    s_getrenntSeitMs = ms;
    Serial.printf("[NETZ] WLAN getrennt (Grund %d)\n", s_letzterGrund);
  }
  if (s_mdns) { MDNS.end(); s_mdns = false; }

  // nach 3 min ohne Heimnetz: Einrichtungsnetz zusaetzlich oeffnen (z. B. neues WLAN-Passwort)
  if (!s_ap && (int32_t)(ms - s_getrenntSeitMs) > (int32_t)(3UL * 60UL * 1000UL)) apStarten();

  // Ist jemand im Einrichtungsnetz, keine Verbindungsversuche (die stoeren den AP-Kanal)
  if (s_ap && WiFi.softAPgetStationNum() > 0 && (int32_t)(ms - s_testBisMs) > 0) return;

  // komplett neu verbinden (reconnect() allein haengt gern fest): im Test alle 10 s, sonst alle 30 s
  bool imTest = (int32_t)(ms - s_testBisMs) < 0;
  // vorzeichenbehaftet: staVerbinden() setzt s_letzterVersuchMs ggf. erst NACH ms (im selben Durchlauf)
  if ((int32_t)(ms - s_letzterVersuchMs) > (int32_t)(imTest ? 10000 : 30000)) staVerbinden();
}

String netzStatusText() {
  if (konfig.ssid.isEmpty()) return "Einrichtung";
  if (netzImHeimnetz()) return "verbunden";
  return "getrennt";
}
