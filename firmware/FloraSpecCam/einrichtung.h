// BOOT-Taster und Einrichtungsmodus (ab floraspec-10)
//
// BOOT-Taster (GPIO0), in jedem Zustand:
//   - kurz drücken (unter 1,5 s): Bestätigen – z. B. „diese Kamera in FloraSpec einbinden“ (LED blinkt grün)
//   - gedrückt halten: ab 2 s blinkt die LED gelb, ab 7 s leuchtet sie rot → loslassen = Werkseinstellungen:
//     Name, WLAN, Zertifikat, Schlüssel, Passwort-Hash, Aufnahmeplan und Verbund werden gelöscht.
//     Firmware, gespeicherte Fotos (SD-Karte / intern) und die Fehlerliste der Diagnose bleiben.
//     Vor 7 s loslassen = abgebrochen, es passiert nichts.
//
// Einrichtungsmodus (keine Konfiguration, z. B. nach dem Werksreset):
//   1. WLAN holen – zwei Wege gleichzeitig: WPS (2 Minuten, Taste am Router drücken) und Bluetooth
//      (15 Minuten, Espressif-Einrichtungsprotokoll „Security 2“, Gerätename „PROV_FloraSpec_xxxx“,
//      Benutzer „wifiprov“, Passwort = Bluetooth-Code der Kamera, siehe bleCode()). LED blinkt blau.
//   2. Im WLAN: Die Kamera erzeugt selbst Schlüssel + Zertifikat (der Schlüssel verlässt sie nie) und meldet sich
//      per mDNS als „floraspec-neu-xxxx“ (Dienst _floraspec-einr._tcp). LED leuchtet blau.
//   3. FloraSpec schickt Name, Passwort-Hash und LED-Wunsch (POST /einrichtung). LED blinkt grün:
//      kurz auf BOOT drücken → übernommen, Neustart als normale FloraSpec-Kamera.
#pragma once
#include <Arduino.h>

void tasterStart();             // ganz am Anfang von setup(): Taster + Status-LED überwachen
uint32_t tasterKurzZuletzt();   // millis() des letzten kurzen Drucks (0 = noch nie)
void tasterLedAnfrage(bool an); // LED blinkt grün: eine Anfrage wartet auf kurzen Druck (z. B. Handy koppeln)
const char *bleCode();          // Bluetooth-Code dieser Kamera (10 Zeichen, bleibt auch nach dem Werksreset)
#include "esp_http_server.h"
void werkresetHandlerRegistrieren(httpd_handle_t server);   // POST /werkreset (mit Kamera-Passwort)
void einrichtungLaufen();       // ohne Konfiguration statt des normalen Starts – kehrt nie zurück
