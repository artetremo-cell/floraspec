// Einstellungen (NVS, Namensraum "wlanbew")
#pragma once
#include <Arduino.h>

struct Konfig {
  String ssid;
  String wlanPass;
  String hostname;
  String webPass;        // leer = Einstellungen ohne Passwort
  uint8_t empf;          // Empfindlichkeit 1..10 (10 = sehr empfindlich)
  uint16_t nachlauf;     // Sekunden, die "Bewegung" nach der letzten Bewegung stehen bleibt
  bool led;              // LED an GPIO2 zeigt Bewegung
  float ruhewert;        // Kalibrierung: typischer Messwert im leeren Raum (0 = nicht kalibriert)
  float schwelleFest;    // >0 = feste Schwelle (von Hand), 0 = automatisch aus Ruhewert x Empfindlichkeit
  String apFest;         // "" = Zugangspunkt automatisch, sonst BSSID "aa:bb:cc:dd:ee:ff" (FritzBox/Repeater)
  String nachbarn;       // MACs anderer Melder (Komma-getrennt), deren Messpakete mitgemessen werden
  bool zeltAn;           // Zelt-/Tür-Wächter (Standard: aus)
  float zeltZu;          // angelernter Pegel „zu“ (dBm, 0 = nicht angelernt)
  float zeltAuf;         // angelernter Pegel „auf“ (dBm, 0 = nicht angelernt -> zu + 4 dB)
  uint16_t zeltMin;      // Sekunden, die der Pegel jenseits der Schwelle liegen muss, bis „offen“ gemeldet wird
  String zeltStation;    // BSSID, zu der angelernt wurde ("" = jede)
  uint16_t pps;          // Messungen pro Sekunde (Null-Data-Pakete an den Router)
  bool mqttAn;           // Anbindung an MQTT / Home Assistant (Standard: aus)
  String mqttHost;
  uint16_t mqttPort;
  String mqttUser;
  String mqttPass;
};

extern Konfig konfig;

void konfigLaden();
void konfigSpeichern();
void konfigLoeschen();
String standardHostname();
float konfigSchwelle();

// Kalibrierung je Zugangspunkt: Ruhewert + feste Schwelle gelten fuer die Strecke zu EINER Station.
// konfigStation() beim (Wieder-)Verbinden: sichert die Werte der alten Station, laedt die der neuen
// (unbekannte Station -> Ruhewert 0 = wird neu kalibriert).
#define AP_TAB_N 6
struct ApEintrag {
  uint8_t bssid[6];
  float ruhe;
  float sfest;
};
extern ApEintrag apTab[AP_TAB_N];
extern int apTabAnz;
void konfigStation(const uint8_t *bssid);
bool macLesen(const String &text, uint8_t *mac);   // "aa:bb:cc:dd:ee:ff" -> 6 Bytes
String macText(const uint8_t *mac);  // feste Schwelle oder aus Ruhewert und Empfindlichkeit
