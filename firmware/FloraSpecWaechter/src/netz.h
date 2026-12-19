// WLAN: Heimnetz (STA) + Einrichtungsnetz (AP mit Captive Portal)
#pragma once
#include <Arduino.h>

void netzStart();
void netzTick();                              // 1x pro Sekunde
void netzDnsBearbeiten();                     // oft (Captive-Portal-DNS)
bool netzImHeimnetz();                        // STA verbunden mit IP
bool netzApAktiv();
String netzApName();
void netzJetztVerbinden();                    // neue Zugangsdaten sofort testen (Einrichtung)
void netzNeuAufbauen(const char *grund);      // threadsicher, wird im Dienst-Task ausgefuehrt
String netzStatusText();
uint32_t netzTrennungen();
int netzSendeleistung();          // 0,25 dBm
int netzSendeleistungVorher();
int netzLetzterGrund();
