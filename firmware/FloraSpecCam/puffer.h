// Fotospeicher der Kamera (floraspec-7): Meldet sich FloraSpec länger nicht (PC aus, WLAN weg …), fotografiert die
// Kamera nach dem zuletzt von FloraSpec geschickten Plan selbst weiter und legt die Fotos auf die SD-Karte – ohne
// Karte in den internen Flash (Partition „fotos“, 8 MB). Ist FloraSpec wieder da, holt es die Fotos ab, wertet sie
// aus und löscht sie dann auf der Kamera (außer „auf der SD-Karte behalten“ ist an).
#pragma once
#include <Arduino.h>
#include "esp_http_server.h"
#include "freertos/FreeRTOS.h"
#include "freertos/semphr.h"

extern SemaphoreHandle_t kameraSperre;     // nie zwei Zugriffe auf den Kamerasensor gleichzeitig

void pufferStart();                        // in setup(), nach dem Kamerastart (geht auch ohne WLAN)
void pufferKontakt();                      // bei jeder Anfrage mit richtigem Passwort: FloraSpec ist da
bool pufferAktiv();                        // Plan eingeschaltet (dann übersteht die Kamera auch längere WLAN-Ausfälle)
void pufferZeitSichern();                  // vor einem gewollten Neustart: Uhrzeit für danach merken
const char *pufferSpeicherArt();           // "sd", "intern" oder "keiner"
void pufferHandlerRegistrieren(httpd_handle_t server);
void verbundPlan(const char *query);           // Kamera-Verbund (floraspec-8): Rolle, Server, Schlüssel aus dem Plan
void pufferWerkReset();                        // Werksreset: Plan und Verbund vergessen (Fotos + Zähler bleiben)
void pufferNtpStart();                         // floraspec-11: Uhrzeit per NTP (Router, sonst pool.ntp.org)
