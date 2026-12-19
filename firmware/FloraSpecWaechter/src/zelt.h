// Zelt-/Tür-Wächter: meldet, ob ein Growzelt (oder Schrank, Tür ...) offen ist.
//
// Prinzip (Test 2026-12-18, Melder im Growzelt mit Mylar-Auskleidung): Das Zelt dämpft den Funk wie ein halber
// Faradayscher Käfig. Offen kam das Signal der FritzBox dauerhaft ~6 dB stärker an (−64 → −58 dBm), Lüfter im
// Zelt störten nicht, Rumlaufen vor dem Zelt änderte den Mittelwert kaum (nur kurze Zacken).
// Darum hier KEIN Schwankungsmaß, sondern der Empfangspegel der ACKs (~100/s), gemittelt über 3 s, verglichen
// mit angelernten Pegeln für „zu“ und „auf“. Offen = Pegel liegt mindestens zeltMin Sekunden jenseits von 60 %
// des Wegs von „zu“ nach „auf“; zu wieder unter 40 % (Hysterese). „zu“ wird langsam nachgeführt (Drift).
#pragma once
#include <Arduino.h>

enum ZeltZustand : uint8_t {
  ZZ_AUS = 0,      // Zelt-Wächter ausgeschaltet
  ZZ_ANLERNEN,     // „zu“ noch nicht angelernt
  ZZ_LERNT,        // Anlernen läuft
  ZZ_STATION,      // verbunden mit anderer Station als beim Anlernen -> Pegel nicht vergleichbar
  ZZ_KEINE_DATEN,  // zu wenige Messungen
  ZZ_ZU,
  ZZ_OFFEN,
};

struct ZeltStatus {
  ZeltZustand zustand;
  bool offen;
  float pegel;          // aktueller Pegel (dBm, Mittel 3 s), 0 = keiner
  float zu, auf;        // Referenzen (auf = 0: nicht angelernt -> zu + 4 dB angenommen)
  float anteil;         // 0 = wie zu, 1 = wie auf
  uint8_t lernFortschritt;
  bool lerntAuf;
  uint32_t oeffnungen;  // seit Start
  uint32_t seitWechselS;
};

struct ZeltEreignis {
  time_t zeit;          // 0 = Uhr noch nicht gestellt
  uint32_t uptimeS;
  bool offen;
  uint32_t dauerS;      // beim Schließen: wie lange offen
};

// vom Sensor alle 250 ms: Pegel (Mittel 3 s), gueltig = genug Messungen; bssid = aktuelle Station
void zeltSchritt(float pegel, bool gueltig, const uint8_t *bssid);
void zeltAnlernen(bool auf, uint16_t sekunden);
void zeltStatus(ZeltStatus &s);
int zeltEreignisse(ZeltEreignis *aus, int max);   // neueste zuerst
const char *zeltZustandText(ZeltZustand z);

void zeltReferenzNeu();   // nach Ändern von zeltZu/zeltAuf von außen

typedef void (*ZeltWechselFn)(bool offen);
void zeltBeiWechsel(ZeltWechselFn fn);
