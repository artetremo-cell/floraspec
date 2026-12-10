// Gemeinsame Teile des Kamera-Verbunds für puffer.cpp (Fotospeicher, Mitglied-Seite), zentrale.cpp (Server-Seite:
// Pläne, Mitglieder, Messwerte, Warnungen) und konten.cpp (Konten und Geräte für die App). Nur innerhalb der Firmware.
#pragma once
#include <Arduino.h>
#include <FS.h>
#include "esp_http_server.h"

// ---- puffer.cpp
fs::FS *pufferSpeicherFs();                       // nullptr, SD-Karte oder interner Flash
bool pufferHatSd();
void dateiSperren();
void dateiFreigeben();
uint32_t pufferUptime();                         // Sekunden seit dem Start
uint32_t pufferJetzt();                          // Unix-Zeit, 0 = unbekannt
char pufferZeitQ();                              // p = genau (FloraSpec/NTP/Server), e = geschätzt, u = unbekannt
bool pufferPlanAnwenden(const char *plan);       // Plan-Werte (an, iv, …, vsel) wie /puffer/plan – ohne Uhr und Schlüssel
void verbundHmac(const char *text, char *aus);   // HMAC-SHA256 mit dem Verbund-Schlüssel, 64 Hex-Zeichen + 0
bool verbundGleich(const char *a, const char *b);// zeitkonstanter Vergleich
bool verbundNonceEinloesen(const char *s);       // Server: Einmal-Zahl aus /verbund/hallo gültig? (danach verbraucht)
bool verbundIstServer();
bool verbundNameGueltig(const char *k);          // Name eines Mitglieds: A–Z a–z 0–9 -, 1–32 Zeichen
esp_err_t verbundAbweisen(httpd_req_t *req, const char *grund);
esp_err_t jsonSenden(httpd_req_t *req, const char *json);

// ---- zentrale.cpp (nur auf der Server-Kamera aktiv)
#define ZENTRALE_ORDNER "/floraspec/verbund"
void zentraleStart();                            // nach pufferStart()
void zentraleGesehen(const char *k, int typ, const char *fw);   // typ: 1 = Kamera, 2 = Sensor
void zentraleHandlerRegistrieren(httpd_handle_t server);
int zentraleDiagnoseJson(char *p, size_t n);
bool urlWert(const char *q, const char *k, char *aus, size_t n);   // Wert aus „a=1&b=2“, %-kodiert aufgelöst
bool inhaltLesen(httpd_req_t *req, char *aus, size_t n);          // POST-Inhalt als Text
int httpEmpfangen(httpd_req_t *req, char *puffer, size_t n);     // httpd_req_recv mit Zeitgrenze (≤ 0 = abgebrochen)
void zentraleWerkReset();                        // Einstellungen des Verbunds und Konten vergessen (Fotos/Messwerte bleiben)

// ---- konten.cpp
// Darf diese Anfrage das? Kamera-Passwort (FloraSpec) darf alles; Geräte-Schlüssel der App je nach Konto/Rolle.
// recht = nullptr: nur mit Kamera-Passwort. Bei Nein ist die Antwort (401/403) schon geschickt.
bool erlaubt(httpd_req_t *req, const char *recht);
bool aufruferChef();
void kontenStart();
void kontenHandlerRegistrieren(httpd_handle_t server);
void kontenWerkReset();
int kontenDiagnoseJson(char *p, size_t n);
