// Version und Kennung der Firmware. FW_NR bei jeder Veröffentlichung hochzählen.
#pragma once
#include "sdkconfig.h"

#define FW_NR 1
#define FW_TEXT_(x) #x
#define FW_TEXT(x) FW_TEXT_(x)
#define FW_VERSION "waechter-" FW_TEXT(FW_NR)
#define FW_CHIP CONFIG_IDF_TARGET

// Steht genau einmal in jeder Firmware-Datei und ist damit mitsigniert. Beim Update sucht der Sensor sie in der neuen
// Datei: Nur Wächter-Firmware für denselben Chip und nicht älter als die laufende wird angenommen.
#define FW_KENNUNG_ANFANG "FLORASPEC-FW|waechter|" FW_CHIP "|"
extern const char FW_KENNUNG[];     // FW_KENNUNG_ANFANG + Nummer + "|" (update.cpp)
