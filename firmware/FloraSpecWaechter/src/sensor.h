// Bewegungserkennung aus WLAN-Kanalmessungen (CSI)
//
// Prinzip: Der ESP schickt ~100 Leerpakete/s an den Router. Jede Bestaetigung (ACK) des Routers
// liefert eine Kanalmessung ueber 51 Unterträger (Staerke je Frequenz-Schnipsel).
// Bewegt sich etwas im Raum, aendern sich die Reflexionswege und damit das Muster.
// Messwert = mittlere zeitliche Schwankung der (normierten) Unterträger-Staerken
// ueber ein 1-Sekunden-Fenster. Liegt er ueber der Schwelle -> Bewegung.
#pragma once
#include <Arduino.h>

#define SENSOR_TRAEGER 51        // genutzte Unterträger (LLTF, ohne Rand/Mitte)

enum SensorZustand : uint8_t {
  SZ_AUS = 0,        // kein WLAN / Messung gestoppt
  SZ_START,          // Fenster fuellt sich
  SZ_KALIBRIERT,     // Kalibrierung laeuft
  SZ_RUHE,
  SZ_BEWEGUNG,
  SZ_ZU_WENIG,       // zu wenige Messpakete (Router antwortet nicht?)
};

struct SensorStatus {
  SensorZustand zustand;
  bool bewegung;
  float wert;            // aktueller Messwert
  float schwelle;        // aktuelle Schwelle (0 = nicht kalibriert)
  float pps;             // empfangene Messpakete pro Sekunde
  uint32_t pakete;       // gesamt
  uint32_t gesendet;     // Messpakete gesendet
  int8_t rssi;           // Signalstaerke der letzten Messung
  uint8_t kalibFortschritt;  // 0..100
  uint16_t kalibWartenS;     // Kalibrierung beginnt in so vielen Sekunden (0 = nicht geplant)
  uint32_t bewegungenHeute;  // Anzahl Bewegungs-Ereignisse seit Start
  uint32_t seitAenderungS;   // Sekunden seit letztem Zustandswechsel
};

void sensorStart();               // nach WLAN-Verbindung aufrufen
void sensorStopp();               // bei Trennung
void sensorTick();                // 1x pro Sekunde (Routerwechsel pruefen, Protokoll)
void sensorKalibrieren(uint16_t sekunden, uint16_t warten = 0);   // warten = Zeit zum Rausgehen
void sensorStatus(SensorStatus &s);
// letzte normierte Unterträger-Staerken (fuer die Anzeige), liefert Anzahl
int sensorSpektrum(uint8_t *aus, int max);
// Verlauf: Messwerte im 250-ms-Takt; liefert Werte mit Folgenummer > seit
int sensorVerlauf(uint32_t seit, float *werte, int max, uint32_t &letzteNr);

// Nachbar-Strecken: Messpakete anderer Melder (konfig.nachbarn) werden mitgehoert und genauso
// ausgewertet -> zusaetzliche Messstrecken Melder<->Melder (fuer die Ortung am PC).
// Werte im selben 250-ms-Takt und mit denselben Folgenummern wie sensorVerlauf; -1 = keine Daten.
#define SENSOR_NACHBARN 4
void sensorNachbarnSetzen();      // nach Aenderung von konfig.nachbarn
int sensorNachbarAnzahl();
void sensorNachbarInfo(int i, uint8_t *mac, float &pps, int8_t &rssi);
int sensorNachbarVerlauf(int i, uint32_t seit, float *werte, int max);
const uint8_t *sensorStation();   // BSSID des Zugangspunkts, zu dem gemessen wird

// Ereignisliste (Bewegung an/aus mit Zeit)
struct SensorEreignis {
  time_t zeit;        // 0 = Uhr noch nicht gestellt
  uint32_t uptimeS;
  bool an;
  float spitze;       // hoechster Messwert waehrend der Bewegung
};
int sensorEreignisse(SensorEreignis *aus, int max);   // neueste zuerst

// Rueckmeldung bei Zustandswechsel (fuer MQTT / LED)
typedef void (*SensorWechselFn)(bool bewegung, float wert);
void sensorBeiWechsel(SensorWechselFn fn);
