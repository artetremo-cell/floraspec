// Firmware-Update über WLAN: nur signierte FloraSpec-Wächter-Firmware für diesen Chip, keine ältere.
#pragma once
#include <Arduino.h>

bool updateStart(const String &signatur);              // Signatur: ECDSA-P256 (DER) als Hex
bool updateDaten(const uint8_t *daten, size_t n);
bool updateEnde();                                     // prüft Kennung + Signatur, erst dann wird umgeschaltet
void updateAbbrechen(const char *grund);
const String &updateFehler();

// Neue Firmware gilt erst als gut, wenn sie ins Heimnetz kommt; sonst startet nach 5 min wieder die alte.
void updateBewaehrung(bool imHeimnetz);                // 1x pro Sekunde
