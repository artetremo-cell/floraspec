// MQTT / Home Assistant (nur wenn in den Einstellungen eingeschaltet; Standard: aus)
#include "mqtt.h"
#include <WiFi.h>
#include <PubSubClient.h>
#include "konfig.h"
#include "netz.h"
#include "sensor.h"
#include "zelt.h"
#include "version.h"

static WiFiClient s_netz;
static PubSubClient s_mqtt(s_netz);
static uint32_t s_letzterVersuch = 0, s_letzterWert = 0;
static volatile bool s_zustandSenden = false;
static bool s_discoveryGesendet = false;
static String s_basis;

static String basis() { return "floraspec-waechter/" + konfig.hostname; }

static void discoverySenden() {
  String id = konfig.hostname;
  String dev = "\"device\":{\"identifiers\":[\"" + id + "\"],\"name\":\"" + id +
               "\",\"model\":\"WLAN-Waechter\",\"manufacturer\":\"FloraSpec\",\"sw_version\":\"" FW_VERSION "\"}";
  String verf = ",\"availability_topic\":\"" + s_basis + "/online\"";
  String b = "{\"name\":\"Bewegung\",\"unique_id\":\"" + id + "_bewegung\",\"device_class\":\"motion\",\"state_topic\":\"" +
             s_basis + "/bewegung\"" + verf + "," + dev + "}";
  s_mqtt.publish(("homeassistant/binary_sensor/" + id + "/bewegung/config").c_str(), b.c_str(), true);
  String w = "{\"name\":\"Messwert\",\"unique_id\":\"" + id + "_wert\",\"state_topic\":\"" + s_basis +
             "/wert\",\"state_class\":\"measurement\",\"entity_category\":\"diagnostic\"" + verf + "," + dev + "}";
  s_mqtt.publish(("homeassistant/sensor/" + id + "/wert/config").c_str(), w.c_str(), true);
  String zt = ("homeassistant/binary_sensor/" + id + "/zelt/config");
  if (konfig.zeltAn) {
    String z = "{\"name\":\"Zelt offen\",\"unique_id\":\"" + id + "_zelt\",\"device_class\":\"opening\",\"state_topic\":\"" +
               s_basis + "/zelt\"" + verf + "," + dev + "}";
    s_mqtt.publish(zt.c_str(), z.c_str(), true);
  } else {
    s_mqtt.publish(zt.c_str(), "", true);   // Zelt-Waechter aus -> Entitaet entfernen
  }
  s_discoveryGesendet = true;
}

void mqttStart() {
  s_mqtt.setBufferSize(768);
}

void mqttZustandGeaendert() { s_zustandSenden = true; }

void mqttNeuVerbinden() {
  if (s_mqtt.connected()) s_mqtt.disconnect();
  s_letzterVersuch = 0;
  s_discoveryGesendet = false;
}

String mqttStatusText() {
  if (!konfig.mqttAn) return "aus";
  return s_mqtt.connected() ? "verbunden" : "nicht verbunden";
}

void mqttLoop() {
  if (!konfig.mqttAn || konfig.mqttHost.isEmpty() || !netzImHeimnetz()) {
    if (s_mqtt.connected()) s_mqtt.disconnect();
    return;
  }
  uint32_t ms = millis();
  if (!s_mqtt.connected()) {
    if (s_letzterVersuch && ms - s_letzterVersuch < 15000) return;
    s_letzterVersuch = ms;
    s_basis = basis();
    s_mqtt.setServer(konfig.mqttHost.c_str(), konfig.mqttPort);
    s_netz.setTimeout(3);
    bool ok = s_mqtt.connect(konfig.hostname.c_str(), konfig.mqttUser.length() ? konfig.mqttUser.c_str() : nullptr,
                             konfig.mqttPass.length() ? konfig.mqttPass.c_str() : nullptr,
                             (s_basis + "/online").c_str(), 0, true, "offline");
    if (!ok) {
      Serial.printf("[MQTT] Verbindung zu %s:%u fehlgeschlagen (%d)\n", konfig.mqttHost.c_str(), konfig.mqttPort,
                    s_mqtt.state());
      return;
    }
    Serial.println("[MQTT] verbunden");
    s_mqtt.publish((s_basis + "/online").c_str(), "online", true);
    discoverySenden();
    s_zustandSenden = true;
  }
  s_mqtt.loop();
  SensorStatus st;
  sensorStatus(st);
  if (s_zustandSenden) {
    s_zustandSenden = false;
    s_mqtt.publish((s_basis + "/bewegung").c_str(), st.bewegung ? "ON" : "OFF", true);
    if (konfig.zeltAn) {
      ZeltStatus z;
      zeltStatus(z);
      s_mqtt.publish((s_basis + "/zelt").c_str(), z.offen ? "ON" : "OFF", true);
    }
  }
  if (ms - s_letzterWert > 5000) {
    s_letzterWert = ms;
    char buf[16];
    snprintf(buf, sizeof(buf), "%.2f", st.wert);
    s_mqtt.publish((s_basis + "/wert").c_str(), buf);
  }
}
