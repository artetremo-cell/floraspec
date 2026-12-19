#include "konfig.h"
#include <Preferences.h>
#include <WiFi.h>

#include <esp_partition.h>
#include <esp_rom_crc.h>

Konfig konfig;
ApEintrag apTab[AP_TAB_N];
int apTabAnz = 0;
static uint8_t s_station[6];
static bool s_stationGueltig = false;

bool macLesen(const String &text, uint8_t *mac) {
  unsigned int b[6];
  if (text.length() != 17 || sscanf(text.c_str(), "%2x:%2x:%2x:%2x:%2x:%2x", &b[0], &b[1], &b[2], &b[3], &b[4], &b[5]) != 6)
    return false;
  for (int i = 0; i < 6; i++) mac[i] = b[i];
  return true;
}

String macText(const uint8_t *mac) {
  char buf[18];
  snprintf(buf, sizeof(buf), "%02x:%02x:%02x:%02x:%02x:%02x", mac[0], mac[1], mac[2], mac[3], mac[4], mac[5]);
  return String(buf);
}

static int apSuchen(const uint8_t *bssid) {
  for (int i = 0; i < apTabAnz; i++)
    if (memcmp(apTab[i].bssid, bssid, 6) == 0) return i;
  return -1;
}

// aktuelle Kalibrierung in die Tabelle der aktuellen Station uebernehmen
static void apEintragen() {
  if (!s_stationGueltig) return;
  int i = apSuchen(s_station);
  if (i < 0) {
    if (apTabAnz == AP_TAB_N) {   // voll: aeltesten Eintrag verwerfen
      memmove(&apTab[0], &apTab[1], sizeof(ApEintrag) * (AP_TAB_N - 1));
      apTabAnz--;
    }
    i = apTabAnz++;
    memcpy(apTab[i].bssid, s_station, 6);
  }
  apTab[i].ruhe = konfig.ruhewert;
  apTab[i].sfest = konfig.schwelleFest;
}

void konfigStation(const uint8_t *bssid) {
  if (s_stationGueltig && memcmp(s_station, bssid, 6) == 0) return;
  apEintragen();   // Werte der bisherigen Station sichern
  memcpy(s_station, bssid, 6);
  s_stationGueltig = true;
  int i = apSuchen(bssid);
  if (i >= 0) {
    konfig.ruhewert = apTab[i].ruhe;
    konfig.schwelleFest = apTab[i].sfest;
    Serial.printf("[KONFIG] Station %s: Ruhewert %.3f, feste Schwelle %.3f\n", macText(bssid).c_str(),
                  konfig.ruhewert, konfig.schwelleFest);
  } else if (apTabAnz == 0) {
    // erste Station ueberhaupt (z. B. nach Update von 0.2.0): bisherige Kalibrierung gehoert zu ihr
    Serial.printf("[KONFIG] Station %s uebernimmt bisherige Kalibrierung\n", macText(bssid).c_str());
  } else {
    konfig.ruhewert = 0;
    konfig.schwelleFest = 0;
    Serial.printf("[KONFIG] neue Station %s -> wird kalibriert\n", macText(bssid).c_str());
  }
  konfigSpeichern();
}

static const char *NS = "wlanbew";   // Name aus der Zeit vor FloraSpec: bleibt, sonst wäre beim Update alles Angelernte weg

String standardHostname() {
  uint8_t mac[6];
  WiFi.macAddress(mac);
  char buf[32];
  snprintf(buf, sizeof(buf), "floraspec-waechter-%02x%02x", mac[4], mac[5]);
  return String(buf);
}

// Einrichtung per USB: FloraSpec schreibt Name, WLAN und Passwort in die Partition „floraspec“ (Aufbau wie bei Kamera und
// Display: "PLNT", u16 Version, u32 Länge, Einträge u8 Typ + u16 Länge + Daten, CRC32). Wird einmal übernommen und dann
// gelöscht, damit „Werkseinstellungen“ wirklich alles vergisst.
static void usbEinrichtungUebernehmen() {
  const esp_partition_t *t = esp_partition_find_first(ESP_PARTITION_TYPE_DATA, (esp_partition_subtype_t)0x40, "floraspec");
  if (!t) return;                                  // z. B. per WLAN von „WLAN-Bewegung“ aktualisiert
  static uint8_t d[1024];
  if (esp_partition_read(t, 0, d, sizeof(d)) != ESP_OK || memcmp(d, "PLNT", 4) != 0) return;
  uint32_t n, crc;
  memcpy(&n, d + 6, 4);
  bool gut = d[4] == 1 && d[5] == 0 && n <= sizeof(d) - 14;
  if (gut) {
    memcpy(&crc, d + 10 + n, 4);
    gut = esp_rom_crc32_le(0, d, 10 + n) == crc;
  }
  if (gut) {
    Preferences p;
    p.begin(NS, false);
    for (uint32_t i = 10; i + 3 <= 10 + n;) {
      uint8_t typ = d[i];
      uint16_t l = d[i + 1] | d[i + 2] << 8;
      i += 3;
      if (i + l > 10 + n) break;
      String wert;
      wert.concat((const char *)d + i, l);
      i += l;
      const char *feld = typ == 1 ? "host" : typ == 2 ? "ssid" : typ == 3 ? "wpass" : typ == 9 ? "webpw" : nullptr;
      if (feld) p.putString(feld, wert);
    }
    p.end();
    Serial.println("[KONFIG] Einrichtung per USB uebernommen");
  }
  memset(d, 0, sizeof(d));
  esp_partition_erase_range(t, 0, t->size);
}

void konfigLaden() {
  usbEinrichtungUebernehmen();
  Preferences p;
  p.begin(NS, true);
  konfig.ssid = p.getString("ssid", "");
  konfig.wlanPass = p.getString("wpass", "");
  konfig.hostname = p.getString("host", "");
  konfig.webPass = p.getString("webpw", "");
  konfig.empf = p.getUChar("empf", 5);
  konfig.nachlauf = p.getUShort("nach", 10);
  konfig.led = p.getBool("led", true);
  konfig.ruhewert = p.getFloat("ruhe", 0.0f);
  konfig.schwelleFest = p.getFloat("sfest", 0.0f);
  konfig.apFest = p.getString("apfest", "");
  konfig.nachbarn = p.getString("nachb", "");
  apTabAnz = constrain(p.getUChar("apanz", 0), 0, AP_TAB_N);
  if (apTabAnz && p.getBytes("aptab", apTab, sizeof(ApEintrag) * apTabAnz) != sizeof(ApEintrag) * apTabAnz) apTabAnz = 0;
  konfig.zeltAn = p.getBool("zan", false);
  konfig.zeltZu = p.getFloat("zzu", 0.0f);
  konfig.zeltAuf = p.getFloat("zauf", 0.0f);
  konfig.zeltMin = p.getUShort("zmin", 3);
  konfig.zeltStation = p.getString("zstat", "");
  konfig.pps = p.getUShort("pps", 100);
  konfig.mqttAn = p.getBool("mqtt", false);
  konfig.mqttHost = p.getString("mhost", "");
  konfig.mqttPort = p.getUShort("mport", 1883);
  konfig.mqttUser = p.getString("muser", "");
  konfig.mqttPass = p.getString("mpass", "");
  p.end();
  // leer oder noch der frühere Standardname („WLAN-Bewegung“ 0.x) -> neuer Standardname
  String neu = standardHostname();
  if (konfig.hostname.isEmpty() || konfig.hostname == "wlanbewegung" + neu.substring(neu.length() - 5)) konfig.hostname = neu;
  konfig.empf = constrain(konfig.empf, 1, 10);
  konfig.pps = constrain(konfig.pps, 20, 200);
  konfig.nachlauf = constrain(konfig.nachlauf, 1, 3600);
  konfig.zeltMin = constrain(konfig.zeltMin, 1, 600);
}

void konfigSpeichern() {
  Preferences p;
  p.begin(NS, false);
  p.putString("ssid", konfig.ssid);
  p.putString("wpass", konfig.wlanPass);
  p.putString("host", konfig.hostname);
  p.putString("webpw", konfig.webPass);
  p.putUChar("empf", konfig.empf);
  p.putUShort("nach", konfig.nachlauf);
  p.putBool("led", konfig.led);
  p.putFloat("ruhe", konfig.ruhewert);
  p.putFloat("sfest", konfig.schwelleFest);
  p.putString("apfest", konfig.apFest);
  p.putString("nachb", konfig.nachbarn);
  apEintragen();
  p.putUChar("apanz", apTabAnz);
  if (apTabAnz) p.putBytes("aptab", apTab, sizeof(ApEintrag) * apTabAnz);
  p.putBool("zan", konfig.zeltAn);
  p.putFloat("zzu", konfig.zeltZu);
  p.putFloat("zauf", konfig.zeltAuf);
  p.putUShort("zmin", konfig.zeltMin);
  p.putString("zstat", konfig.zeltStation);
  p.putUShort("pps", konfig.pps);
  p.putBool("mqtt", konfig.mqttAn);
  p.putString("mhost", konfig.mqttHost);
  p.putUShort("mport", konfig.mqttPort);
  p.putString("muser", konfig.mqttUser);
  p.putString("mpass", konfig.mqttPass);
  p.end();
}

void konfigLoeschen() {
  Preferences p;
  p.begin(NS, false);
  p.clear();
  p.end();
}

// Schwelle = Ruhewert * Faktor. Empfindlichkeit 10 -> Faktor 1,5 ; 5 -> 3,5 ; 1 -> 5,1
// Eine feste Schwelle (von Hand gesetzt) hat Vorrang; Kalibrieren setzt sie wieder auf automatisch.
float konfigSchwelle() {
  if (konfig.schwelleFest > 0) return konfig.schwelleFest;
  if (konfig.ruhewert <= 0) return 0;
  float faktor = 1.5f + (10 - konfig.empf) * 0.4f;
  return konfig.ruhewert * faktor;
}
