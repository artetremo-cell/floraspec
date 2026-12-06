// Planty-Konfiguration der Kamera: Name, WLAN, Zertifikat, Schlüssel und Passwort-Hash.
// Planty schreibt sie beim Einbinden in die Partition „planty“ (siehe partitions.csv) – die Firmware selbst
// enthält keine Geheimnisse, jede Kamera bekommt ihre eigenen.
#pragma once
#include <Arduino.h>

struct PlantyKonfig {
  bool ok = false;
  char name[33] = "planty-cam";
  char ssid[33] = "";
  char wlanPasswort[65] = "";
  uint8_t passwortHash[32] = {0};
  bool ledsAus = false;
  char *zertifikat = nullptr;   // PEM, nullterminiert
  char *schluessel = nullptr;   // PEM, nullterminiert
};

extern PlantyKonfig konfig;
bool konfigLaden();
// Einträge (Typ | Länge | Daten, Aufbau siehe konfig.cpp) mit Kopf und Prüfsumme in die Partition „planty“ schreiben
bool konfigSchreiben(const uint8_t *eintraege, size_t n);
bool konfigLoeschen();
