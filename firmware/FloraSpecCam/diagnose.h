// Diagnose der Kamera (ab floraspec-9): Chiptemperatur (mit Spitze der letzten 24 h), WLAN (Stärke, Abbrüche),
// Laufzeit, Neustartgrund, freier Speicher, Zustand des Fotospeichers, Aufgabe und die letzten 20 Fehler
// (bleiben über Neustarts erhalten). Optional misst ein INA219 Spannung und Strom (Pins in FloraSpec wählbar).
// FloraSpec fragt das über GET /diagnose ab (mit Kamera-Passwort) und zeigt es auf der Seite „Gerätestatus“.
#pragma once
#include <Arduino.h>
#include "esp_http_server.h"

void diagStart(int resetGrund);                              // ganz am Anfang von setup()
void diagLoop();                                             // aus loop(), etwa jede Sekunde
void diagFehler(const char *code, const char *detail = "");  // Fehler merken (Code für FloraSpec, Detail kurz)
void diagSichern();                                          // vor einem gewollten Neustart: Fehlerliste sichern
void diagHandlerRegistrieren(httpd_handle_t server);

// aus puffer.cpp: Speicher, Plan und Verbund als JSON-Stück (ohne Klammern)
int pufferDiagnoseJson(char *p, size_t n);
