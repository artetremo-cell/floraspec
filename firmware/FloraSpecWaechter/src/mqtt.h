// MQTT mit Home-Assistant-Discovery (opt-in)
#pragma once
#include <Arduino.h>

void mqttStart();
void mqttLoop();                 // oft aufrufen (Hauptschleife)
void mqttZustandGeaendert();     // Bewegung an/aus -> sofort senden
void mqttNeuVerbinden();         // nach Aenderung der Einstellungen
String mqttStatusText();
