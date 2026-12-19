#include "web.h"
#include <WebServer.h>
#include <WiFi.h>
#include <time.h>
#include "konfig.h"
#include "netz.h"
#include "sensor.h"
#include "mqtt.h"
#include "zelt.h"
#include "update.h"
#include "version.h"
#include "webseite.h"   // erzeugt aus web/index.html (werkzeug/webseite.py)
const char *neustartGrund();   // main.cpp

// Der Kern bricht eine Uebertragung ab, sobald 5 s nichts ankommt. Bei schwachem WLAN reicht das fuer kein Update.
class Webserver : public WebServer {
public:
  using WebServer::WebServer;
  void mehrGeduld() { _currentClient.setTimeout(30); }   // Sekunden, nur fuer diese Verbindung
};
static Webserver server(80);
static uint32_t s_neustartUm = 0;
static bool s_updateGut = false, s_updateErlaubt = false;

bool webNeustartFaellig() { return s_neustartUm && (int32_t)(millis() - s_neustartUm) >= 0; }
static void neustartPlanen(uint32_t inMs = 1500) { s_neustartUm = millis() + inMs; }

// ------------------------------------------------------------------ Hilfen

static String jsonText(const String &s) {
  String o = "\"";
  for (char c : s) {
    if (c == '"' || c == '\\') { o += '\\'; o += c; }
    else if ((uint8_t)c < 0x20) { char b[8]; snprintf(b, sizeof(b), "\\u%04x", c); o += b; }
    else o += c;
  }
  return o + "\"";
}

static bool gleich(const String &a, const String &b) {   // konstante Laufzeit
  size_t n = max(a.length(), b.length());
  uint8_t d = a.length() != b.length();
  for (size_t i = 0; i < n; i++) d |= (uint8_t)(i < a.length() ? a[i] : 0) ^ (uint8_t)(i < b.length() ? b[i] : 0);
  return d == 0;
}

// Schutz gegen fremde Webseiten (CSRF): eigener Header ist Pflicht, Passwort falls gesetzt
static bool berechtigt() {
  if (!server.hasHeader("X-FloraSpec") && !server.hasHeader("X-WlanBewegung")) {   // zweiter: Programme von früher
    server.send(403, "application/json", "{\"fehler\":\"Anfrage ohne Kennung abgelehnt\"}");
    return false;
  }
  if (konfig.webPass.isEmpty()) return true;
  if (gleich(server.header("X-Passwort"), konfig.webPass)) return true;
  delay(800);   // Bremse gegen Durchprobieren
  server.send(401, "application/json", "{\"fehler\":\"Passwort falsch\",\"passwort\":true}");
  return false;
}

static void sende(const String &json, int code = 200) {
  server.sendHeader("Cache-Control", "no-store");
  server.send(code, "application/json", json);
}
static void fehler(const String &text, int code = 400) { sende("{\"fehler\":" + jsonText(text) + "}", code); }

static const char *zustandText(SensorZustand z) {
  switch (z) {
    case SZ_AUS: return "aus";
    case SZ_START: return "start";
    case SZ_KALIBRIERT: return "kalibrierung";
    case SZ_RUHE: return "ruhe";
    case SZ_BEWEGUNG: return "bewegung";
    case SZ_ZU_WENIG: return "zuwenig";
  }
  return "?";
}

// ------------------------------------------------------------------ Seiten

static void seiteHaupt() {
  server.sendHeader("Content-Encoding", "gzip");
  server.sendHeader("Cache-Control", "no-cache");
  server.send_P(200, "text/html; charset=utf-8", (const char *)WEBSEITE_GZ, WEBSEITE_GZ_LEN);
}

// Live-Daten: Zustand + neue Verlaufswerte seit "seit" + Unterträger
static void apiLive() {
  SensorStatus st;
  sensorStatus(st);
  uint32_t seit = server.hasArg("seit") ? strtoul(server.arg("seit").c_str(), nullptr, 10) : 0;
  static float werte[480];
  uint32_t letzte = 0;
  int n = sensorVerlauf(seit, werte, 480, letzte);
  uint8_t sp[SENSOR_TRAEGER];
  int ns = sensorSpektrum(sp, SENSOR_TRAEGER);

  String s;
  s.reserve(600 + n * 7 + ns * 4);
  char b[240];
  snprintf(b, sizeof(b),
           "{\"zustand\":\"%s\",\"bewegung\":%s,\"wert\":%.3f,\"schwelle\":%.3f,\"pps\":%.0f,\"pakete\":%u,\"gesendet\":%u,"
           "\"rssi\":%d,\"kalib\":%u,\"kalibWarten\":%u,\"fest\":%s,",
           zustandText(st.zustand), st.bewegung ? "true" : "false", st.wert, st.schwelle, st.pps, st.pakete, st.gesendet,
           st.rssi, st.kalibFortschritt, st.kalibWartenS, konfig.schwelleFest > 0 ? "true" : "false");
  s += b;
  snprintf(b, sizeof(b), "\"ereignisse\":%u,\"seitWechsel\":%u,\"nr\":%u,\"verlauf\":[", st.bewegungenHeute,
           st.seitAenderungS, letzte);
  s += b;
  for (int i = 0; i < n; i++) {
    if (i) s += ',';
    s += String(werte[i], 3);
  }
  s += "],\"ap\":\"" + macText(sensorStation()) + "\",\"kanal\":" + String(WiFi.channel());
  // Nachbar-Strecken (gleiche Folgenummern wie "verlauf")
  s += ",\"nachbarn\":[";
  int nbAnz = sensorNachbarAnzahl();
  for (int i = 0; i < nbAnz; i++) {
    uint8_t mac[6];
    float pps;
    int8_t rssi;
    sensorNachbarInfo(i, mac, pps, rssi);
    int m = sensorNachbarVerlauf(i, seit, werte, 480);
    if (i) s += ',';
    s += "{\"mac\":\"" + macText(mac) + "\",\"pps\":" + String(pps, 0) + ",\"rssi\":" + String(rssi);
    if (server.hasArg("diag")) {
      extern volatile uint32_t g_nbDiagAnz[SENSOR_NACHBARN][2], g_nbDiagRate[SENSOR_NACHBARN][32], g_nbDiagLen[SENSOR_NACHBARN];
      extern volatile int32_t g_nbDiagRssi[SENSOR_NACHBARN][2];
      s += ",\"diag\":{\"ofdm\":" + String(g_nbDiagAnz[i][0]) + ",\"ht\":" + String(g_nbDiagAnz[i][1]) +
           ",\"rssiOfdm\":" + String(g_nbDiagAnz[i][0] ? g_nbDiagRssi[i][0] / (int32_t)g_nbDiagAnz[i][0] : 0) +
           ",\"rssiHt\":" + String(g_nbDiagAnz[i][1] ? g_nbDiagRssi[i][1] / (int32_t)g_nbDiagAnz[i][1] : 0) +
           ",\"len\":" + String(g_nbDiagLen[i]) + ",\"raten\":[";
      for (int k = 0; k < 32; k++) { if (k) s += ','; s += String(g_nbDiagRate[i][k]); }
      s += "]}";
    }
    s += ",\"verlauf\":[";
    for (int j = 0; j < m; j++) {
      if (j) s += ',';
      s += werte[j] < 0 ? String("-1") : String(werte[j], 3);
    }
    s += "]}";
  }
  s += "]";
  {
    ZeltStatus z;
    zeltStatus(z);
    char zb[260];
    snprintf(zb, sizeof(zb),
             ",\"zelt\":{\"zustand\":\"%s\",\"offen\":%s,\"pegel\":%.2f,\"zu\":%.2f,\"auf\":%.2f,\"anteil\":%.2f,"
             "\"lern\":%u,\"lerntAuf\":%s,\"oeffnungen\":%u,\"seitWechsel\":%u}",
             zeltZustandText(z.zustand), z.offen ? "true" : "false", z.pegel, z.zu, z.auf, z.anteil, z.lernFortschritt,
             z.lerntAuf ? "true" : "false", z.oeffnungen, z.seitWechselS);
    s += zb;
  }
  s += ",\"traeger\":[";
  for (int i = 0; i < ns; i++) {
    if (i) s += ',';
    s += sp[i];
  }
  s += "]}";
  sende(s);
}

static void apiStatus() {
  String s = "{\"version\":\"" FW_VERSION "\",\"typ\":\"waechter\",\"chip\":\"" FW_CHIP "\",\"name\":" + jsonText(konfig.hostname);
  s += ",\"mac\":\"" + WiFi.macAddress() + "\"";
  s += ",\"passwort\":" + String(konfig.webPass.length() ? "true" : "false");
  s += ",\"eingerichtet\":" + String(konfig.ssid.length() ? "true" : "false");
  time_t t = time(nullptr);
  s += ",\"zeit\":" + String(t > 1700000000 ? (uint32_t)t : 0);
  s += ",\"laufzeit\":" + String(millis() / 1000);
  s += ",\"wlan\":{\"status\":" + jsonText(netzStatusText()) + ",\"ssid\":" + jsonText(konfig.ssid);
  s += ",\"rssi\":" + String(netzImHeimnetz() ? WiFi.RSSI() : 0);
  s += ",\"ip\":" + jsonText(netzImHeimnetz() ? WiFi.localIP().toString() : "");
  s += ",\"router\":" + jsonText(netzImHeimnetz() ? WiFi.gatewayIP().toString() : "");
  s += ",\"kanal\":" + String(WiFi.channel()) + ",\"bssid\":" + jsonText(netzImHeimnetz() ? macText(WiFi.BSSID()) : "");
  s += ",\"ap\":" + String(netzApAktiv() ? "true" : "false") + ",\"apName\":" + jsonText(netzApName());
  s += ",\"trennungen\":" + String(netzTrennungen());
  s += ",\"sendeleistung\":" + String(netzSendeleistung() / 4.0f, 2) + ",\"sendeleistungVorher\":" + String(netzSendeleistungVorher() / 4.0f, 2) + "}";
  s += ",\"mqtt\":" + jsonText(mqttStatusText());
  s += ",\"neustartGrund\":" + jsonText(neustartGrund());
  s += ",\"heap\":" + String(ESP.getFreeHeap()) + "}";
  sende(s);
}

static void apiEreignisse() {
  SensorEreignis e[40];
  int n = sensorEreignisse(e, 40);
  String s = "{\"jetzt\":" + String((uint32_t)time(nullptr)) + ",\"uptime\":" + String(millis() / 1000) + ",\"liste\":[";
  for (int i = 0; i < n; i++) {
    if (i) s += ',';
    char b[96];
    snprintf(b, sizeof(b), "{\"zeit\":%u,\"uptime\":%u,\"an\":%s,\"spitze\":%.2f}", (uint32_t)e[i].zeit, e[i].uptimeS,
             e[i].an ? "true" : "false", e[i].spitze);
    s += b;
  }
  s += "],\"zelt\":[";
  ZeltEreignis z[30];
  int nz = zeltEreignisse(z, 30);
  for (int i = 0; i < nz; i++) {
    if (i) s += ',';
    char b[96];
    snprintf(b, sizeof(b), "{\"zeit\":%u,\"uptime\":%u,\"offen\":%s,\"dauer\":%u}", (uint32_t)z[i].zeit, z[i].uptimeS,
             z[i].offen ? "true" : "false", z[i].dauerS);
    s += b;
  }
  sende(s + "]}");
}

static void apiEinstellungenLesen() {
  if (!berechtigt()) return;
  String s = "{\"ssid\":" + jsonText(konfig.ssid);
  s += ",\"hostname\":" + jsonText(konfig.hostname);
  s += ",\"empf\":" + String(konfig.empf) + ",\"nachlauf\":" + String(konfig.nachlauf);
  s += ",\"led\":" + String(konfig.led ? "true" : "false");
  s += ",\"ruhewert\":" + String(konfig.ruhewert, 3) + ",\"schwelle\":" + String(konfigSchwelle(), 3) + ",\"schwelleFest\":" + String(konfig.schwelleFest, 3);
  s += ",\"pps\":" + String(konfig.pps);
  s += ",\"mqttAn\":" + String(konfig.mqttAn ? "true" : "false") + ",\"mqttHost\":" + jsonText(konfig.mqttHost);
  s += ",\"mqttPort\":" + String(konfig.mqttPort) + ",\"mqttUser\":" + jsonText(konfig.mqttUser);
  s += ",\"mqttPassGesetzt\":" + String(konfig.mqttPass.length() ? "true" : "false");
  s += ",\"webPassGesetzt\":" + String(konfig.webPass.length() ? "true" : "false");
  s += ",\"apFest\":" + jsonText(konfig.apFest) + ",\"nachbarn\":" + jsonText(konfig.nachbarn);
  s += ",\"zeltAn\":" + String(konfig.zeltAn ? "true" : "false") + ",\"zeltZu\":" + String(konfig.zeltZu, 2) +
       ",\"zeltAuf\":" + String(konfig.zeltAuf, 2) + ",\"zeltMin\":" + String(konfig.zeltMin) +
       ",\"zeltStation\":" + jsonText(konfig.zeltStation);
  s += ",\"stationen\":[";
  for (int i = 0; i < apTabAnz; i++) {
    if (i) s += ',';
    s += "{\"bssid\":\"" + macText(apTab[i].bssid) + "\",\"ruhewert\":" + String(apTab[i].ruhe, 3) +
         ",\"schwelleFest\":" + String(apTab[i].sfest, 3) + "}";
  }
  s += "]}";
  sende(s);
}

static bool hostnameOk(const String &h) {
  if (h.isEmpty() || h.length() > 32 || h[0] == '-') return false;
  for (char c : h)
    if (!((c >= 'a' && c <= 'z') || (c >= '0' && c <= '9') || c == '-')) return false;
  return true;
}

// Formularfelder (application/x-www-form-urlencoded); nur mitgeschickte Felder werden geaendert
static void apiEinstellungenSchreiben() {
  if (!berechtigt()) return;
  Konfig neu = konfig;
  auto hat = [](const char *n) { return server.hasArg(n); };
  auto arg = [](const char *n) { String v = server.arg(n); v.trim(); return v; };
  if (hat("ssid")) neu.ssid = arg("ssid");
  if (hat("wlanPass") && server.arg("wlanPass").length()) neu.wlanPass = server.arg("wlanPass");
  if (hat("wlanOffen")) neu.wlanPass = "";
  if (hat("hostname")) { neu.hostname = arg("hostname"); neu.hostname.toLowerCase(); }
  if (hat("empf")) neu.empf = constrain(arg("empf").toInt(), 1, 10);
  if (hat("nachlauf")) neu.nachlauf = constrain(arg("nachlauf").toInt(), 1, 3600);
  if (hat("led")) neu.led = arg("led") == "1";
  if (hat("pps")) neu.pps = constrain(arg("pps").toInt(), 20, 200);
  if (hat("ruhewert")) neu.ruhewert = max(0.0f, arg("ruhewert").toFloat());
  if (hat("schwelleFest")) neu.schwelleFest = constrain(arg("schwelleFest").toFloat(), 0.0f, 100000.0f);
  if (hat("zeltAn")) neu.zeltAn = arg("zeltAn") == "1";
  if (hat("zeltMin")) neu.zeltMin = constrain(arg("zeltMin").toInt(), 1, 600);
  if (hat("zeltZu")) neu.zeltZu = constrain(arg("zeltZu").toFloat(), -110.0f, 0.0f);
  if (hat("zeltAuf")) neu.zeltAuf = constrain(arg("zeltAuf").toFloat(), -110.0f, 0.0f);
  if (hat("zeltStation")) { neu.zeltStation = arg("zeltStation"); neu.zeltStation.toLowerCase(); }
  if (hat("mqttAn")) neu.mqttAn = arg("mqttAn") == "1";
  if (hat("mqttHost")) neu.mqttHost = arg("mqttHost");
  if (hat("mqttPort")) neu.mqttPort = arg("mqttPort").toInt();
  if (hat("mqttUser")) neu.mqttUser = arg("mqttUser");
  if (hat("mqttPass") && server.arg("mqttPass").length()) neu.mqttPass = server.arg("mqttPass");
  if (hat("mqttPassLoeschen")) neu.mqttPass = "";
  if (hat("webPassNeu")) neu.webPass = server.arg("webPassNeu");
  if (hat("apFest")) {
    neu.apFest = arg("apFest");
    neu.apFest.toLowerCase();
    uint8_t m[6];
    if (neu.apFest.length() && !macLesen(neu.apFest, m)) return fehler("Zugangspunkt: MAC wie aa:bb:cc:dd:ee:ff angeben");
  }
  if (hat("nachbarn")) {
    neu.nachbarn = arg("nachbarn");
    neu.nachbarn.toLowerCase();
    if (neu.nachbarn.length() > 120) return fehler("Zu viele Nachbar-Melder (max. 4)");
  }

  if (neu.ssid.length() > 32) return fehler("WLAN-Name zu lang (max. 32 Zeichen)");
  if (neu.wlanPass.length() && (neu.wlanPass.length() < 8 || neu.wlanPass.length() > 63))
    return fehler("WLAN-Passwort muss 8–63 Zeichen haben");
  if (!hostnameOk(neu.hostname)) return fehler("Geraetename: nur a–z, 0–9 und -, max. 32");
  if (neu.mqttAn && neu.mqttHost.isEmpty()) return fehler("MQTT: Server fehlt");
  if (neu.mqttPort == 0) return fehler("MQTT-Port ungueltig");
  if (neu.webPass.length() > 64) return fehler("Web-Passwort zu lang");

  bool wlanNeu = neu.ssid != konfig.ssid || neu.wlanPass != konfig.wlanPass;
  bool messungNeu = neu.pps != konfig.pps;
  bool zeltRefNeu = neu.zeltZu != konfig.zeltZu || neu.zeltAuf != konfig.zeltAuf;
  bool apNeu = neu.apFest != konfig.apFest, nachbarnNeu = neu.nachbarn != konfig.nachbarn;
  bool neustart = (wlanNeu || neu.hostname != konfig.hostname || messungNeu) && netzImHeimnetz();
  bool mqttNeu = neu.mqttAn != konfig.mqttAn || neu.mqttHost != konfig.mqttHost || neu.mqttPort != konfig.mqttPort ||
                 neu.mqttUser != konfig.mqttUser || neu.mqttPass != konfig.mqttPass || neu.zeltAn != konfig.zeltAn;
  konfig = neu;
  konfigSpeichern();
  Serial.println("[WEB] Einstellungen gespeichert");
  if (mqttNeu) mqttNeuVerbinden();
  if (nachbarnNeu) sensorNachbarnSetzen();
  if (zeltRefNeu) zeltReferenzNeu();
  if (apNeu && !neustart && !wlanNeu) netzNeuAufbauen("Zugangspunkt geaendert");
  if (neustart) neustartPlanen();
  else if (wlanNeu && konfig.ssid.length()) netzJetztVerbinden();
  sende(String("{\"ok\":true,\"neustart\":") + (neustart ? "true" : "false") + ",\"verbinde\":" +
        (!neustart && wlanNeu ? "true" : "false") + "}");
}

static void apiKalibrieren() {
  if (!berechtigt()) return;
  int sek = server.hasArg("sekunden") ? server.arg("sekunden").toInt() : 20;
  sensorKalibrieren(sek, constrain(server.arg("warten").toInt(), 0, 300));
  sende("{\"ok\":true}");
}

// Zelt-Waechter anlernen: art=zu|auf, sekunden (3..60)
static void apiZeltAnlernen() {
  if (!berechtigt()) return;
  String art = server.arg("art");
  if (art != "zu" && art != "auf") return fehler("art muss zu oder auf sein");
  int sek = server.hasArg("sekunden") ? server.arg("sekunden").toInt() : 10;
  zeltAnlernen(art == "auf", sek);
  sende("{\"ok\":true}");
}

static void apiScan() {
  if (!berechtigt()) return;
  int n = WiFi.scanComplete();
  if (n == WIFI_SCAN_FAILED || (n >= 0 && server.hasArg("neu"))) {
    WiFi.scanDelete();
    WiFi.scanNetworks(true, false, false, 300);
    n = WIFI_SCAN_RUNNING;
  }
  if (n == WIFI_SCAN_RUNNING) return sende("{\"laeuft\":true}");
  String s = "{\"netze\":[";
  int anz = 0;
  for (int i = 0; i < n && i < 30; i++) {
    String name = WiFi.SSID(i);
    if (name.isEmpty()) continue;
    bool doppelt = false;
    for (int j = 0; j < i; j++)
      if (WiFi.SSID(j) == name) { doppelt = true; break; }
    if (doppelt) continue;
    if (anz++) s += ',';
    s += "{\"ssid\":" + jsonText(name) + ",\"rssi\":" + String(WiFi.RSSI(i)) +
         ",\"offen\":" + (WiFi.encryptionType(i) == WIFI_AUTH_OPEN ? "true" : "false") + "}";
  }
  // alle Stationen (FritzBox, Repeater ...) des eingestellten Netzes einzeln
  s += "],\"stationen\":[";
  anz = 0;
  for (int i = 0; i < n && i < 30; i++) {
    if (WiFi.SSID(i) != konfig.ssid) continue;
    if (anz++) s += ',';
    s += "{\"bssid\":\"" + macText(WiFi.BSSID(i)) + "\",\"kanal\":" + String(WiFi.channel(i)) +
         ",\"rssi\":" + String(WiFi.RSSI(i)) + "}";
  }
  sende(s + "]}");
}

static void apiAnmelden() {
  if (!berechtigt()) return;
  sende("{\"ok\":true}");
}

static void apiNeustart() {
  if (!berechtigt()) return;
  neustartPlanen();
  sende("{\"ok\":true}");
}

static void apiWerkseinstellung() {
  if (!berechtigt()) return;
  konfigLoeschen();
  neustartPlanen();
  sende("{\"ok\":true}");
}

// Firmware-Update: schickt FloraSpec (Modul „WLAN-Wächter“). Nur signiert, siehe update.cpp
static void updateFertig() {
  if (!s_updateErlaubt) return;   // Antwort wurde schon gesendet (401/403)
  if (!s_updateGut) return fehler("Update abgelehnt: " + (updateFehler().length() ? updateFehler() : String("keine Datei")), 400);
  sende("{\"ok\":true}");
  neustartPlanen(1000);
}

static void updateEmpfangen() {
  HTTPUpload &up = server.upload();
  if (up.status == UPLOAD_FILE_START) {
    s_updateGut = false;
    s_updateErlaubt = berechtigt();
    if (!s_updateErlaubt) return;
    sensorStopp();   // Funk entlasten; loop() startet die Messung danach wieder
    server.mehrGeduld();
    updateStart(server.header("X-FloraSpec-Signatur"));
  } else if (!s_updateErlaubt) {
    return;
  } else if (up.status == UPLOAD_FILE_WRITE) {
    updateDaten(up.buf, up.currentSize);
  } else if (up.status == UPLOAD_FILE_END) {
    s_updateGut = updateEnde();
  } else if (up.status == UPLOAD_FILE_ABORTED) {
    updateAbbrechen("abgebrochen");
  }
}

// Captive Portal: im Einrichtungsnetz alles auf die Startseite umleiten
static bool captiveUmleiten() {
  if (!netzApAktiv()) return false;
  String host = server.hostHeader();
  if (host == "192.168.4.1" || host == konfig.hostname + ".local" || host == WiFi.localIP().toString()) return false;
  server.sendHeader("Location", "http://192.168.4.1/", true);
  server.send(302, "text/plain", "");
  return true;
}

static void nichtGefunden() {
  if (captiveUmleiten()) return;
  server.send(404, "text/plain", "Nicht gefunden");
}

void webStart() {
  const char *kopf[] = {"X-FloraSpec", "X-WlanBewegung", "X-Passwort", "X-FloraSpec-Signatur"};
  server.collectHeaders(kopf, 4);
  server.on("/", HTTP_GET, []() { if (!captiveUmleiten()) seiteHaupt(); });
  server.on("/api/live", HTTP_GET, apiLive);
  server.on("/api/status", HTTP_GET, apiStatus);
  server.on("/api/ereignisse", HTTP_GET, apiEreignisse);
  server.on("/api/einstellungen", HTTP_GET, apiEinstellungenLesen);
  server.on("/api/einstellungen", HTTP_POST, apiEinstellungenSchreiben);
  server.on("/api/kalibrieren", HTTP_POST, apiKalibrieren);
  server.on("/api/scan", HTTP_GET, apiScan);
  server.on("/api/zelt/anlernen", HTTP_POST, apiZeltAnlernen);
  server.on("/api/anmelden", HTTP_POST, apiAnmelden);
  server.on("/api/neustart", HTTP_POST, apiNeustart);
  server.on("/api/werkseinstellung", HTTP_POST, apiWerkseinstellung);
  server.on("/api/update", HTTP_POST, updateFertig, updateEmpfangen);
  for (const char *pfad : {"/generate_204", "/gen_204", "/hotspot-detect.html", "/connecttest.txt", "/ncsi.txt", "/fwlink"})
    server.on(pfad, []() {
      if (!netzApAktiv()) return nichtGefunden();
      server.sendHeader("Location", "http://192.168.4.1/", true);
      server.send(302, "text/plain", "");
    });
  server.onNotFound(nichtGefunden);
  server.begin();
}

void webBearbeiten() { server.handleClient(); }
