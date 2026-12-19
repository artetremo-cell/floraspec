// FloraSpec Wächter – Zelt-/Tür-Wächter und Bewegungsmelder über WLAN-Kanalmessungen (CSI) für ESP32 und ESP32-S3
//
// Ablauf: mit dem Heim-WLAN verbinden -> ~100 Leerpakete/s an den Router -> jede Bestaetigung (ACK) liefert eine
// Kanalmessung (CSI) -> Auswerte-Task (Kern 1) bildet daraus einen Messwert -> Bewegung ja/nein.
// Anzeige und Einstellungen im Browser (http://floraspec-waechter-xxxx.local) oder im FloraSpec-Modul „WLAN-Wächter“, optional MQTT/Home Assistant.
#include <Arduino.h>
#include <WiFi.h>
#include "konfig.h"
#include "netz.h"
#include "sensor.h"
#include "web.h"
#include "mqtt.h"
#include "zelt.h"
#include "update.h"
#include "version.h"

#define PIN_BOOT 0
#define PIN_LED 2

SET_LOOP_TASK_STACK_SIZE(12 * 1024);   // Signaturprüfung beim Update läuft in loop()

static volatile bool s_bewegung = false;

static void beiWechsel(bool bewegung, float) {
  s_bewegung = bewegung;
  mqttZustandGeaendert();
}

static void beiZeltWechsel(bool) { mqttZustandGeaendert(); }

const char *neustartGrund() {
  switch (esp_reset_reason()) {
    case ESP_RST_POWERON: return "Strom an";
    case ESP_RST_EXT: return "Reset-Taste";
    case ESP_RST_SW: return "Neustart (Software)";
    case ESP_RST_PANIC: return "Absturz";
    case ESP_RST_INT_WDT: return "Watchdog (Interrupt)";
    case ESP_RST_TASK_WDT: return "Watchdog (Task)";
    case ESP_RST_WDT: return "Watchdog";
    case ESP_RST_BROWNOUT: return "Unterspannung";
    default: return "unbekannt";
  }
}

void setup() {
  Serial.begin(115200);
  delay(50);
  Serial.printf("\n\nFloraSpec Waechter %s (%s) startet (Neustart-Grund: %s)\n", FW_VERSION, FW_CHIP, neustartGrund());
  pinMode(PIN_BOOT, INPUT_PULLUP);
  pinMode(PIN_LED, OUTPUT);
  digitalWrite(PIN_LED, LOW);

  konfigLaden();
  Serial.printf("[KONFIG] WLAN \"%s\", Empfindlichkeit %u, Ruhewert %.3f\n", konfig.ssid.c_str(), konfig.empf,
                konfig.ruhewert);
  sensorBeiWechsel(beiWechsel);
  zeltBeiWechsel(beiZeltWechsel);
  netzStart();
  webStart();
  mqttStart();
}

void loop() {
  static uint32_t letzterTick = 0, verbundenSeit = 0, bootGedruecktSeit = 0;
  webBearbeiten();
  netzDnsBearbeiten();
  mqttLoop();

  uint32_t ms = millis();
  if (ms - letzterTick >= 1000) {
    letzterTick = ms;
    netzTick();

    // Messung nur im Heimnetz (2 s nach der Verbindung, bis DHCP/ARP fertig sind)
    if (netzImHeimnetz()) {
      if (!verbundenSeit) verbundenSeit = ms;
      if (ms - verbundenSeit > 2000) sensorStart();
    } else {
      verbundenSeit = 0;
      sensorStopp();
    }
    sensorTick();
    updateBewaehrung(netzImHeimnetz());

    // BOOT-Taste 5 s halten = Werkseinstellungen (z. B. Web-Passwort vergessen)
    if (digitalRead(PIN_BOOT) == LOW) {
      if (!bootGedruecktSeit) bootGedruecktSeit = ms;
      else if (ms - bootGedruecktSeit > 5000) {
        Serial.println("[BOOT] Taste gehalten -> Werkseinstellungen");
        konfigLoeschen();
        delay(300);
        ESP.restart();
      }
    } else bootGedruecktSeit = 0;

    if (webNeustartFaellig()) {
      Serial.println("[SYSTEM] Neustart");
      delay(200);
      ESP.restart();
    }
  }

  // LED: an bei Bewegung; waehrend der Kalibrierung langsames Blinken
  if (konfig.led) {
    SensorStatus st;
    sensorStatus(st);
    ZeltStatus zs;
    zeltStatus(zs);
    // Zelt-Waechter an: LED = Zelt offen (schnelles Blinken beim Anlernen); sonst LED = Bewegung
    bool an = konfig.zeltAn || zs.zustand == ZZ_LERNT
                  ? zs.offen || (zs.zustand == ZZ_LERNT && (ms / 150) % 2)
                  : st.bewegung || (st.zustand == SZ_KALIBRIERT && (ms / 500) % 2) || (st.kalibWartenS && (ms / 250) % 4 == 0);
    digitalWrite(PIN_LED, an ? HIGH : LOW);
  } else {
    digitalWrite(PIN_LED, LOW);
  }
  delay(2);
}
