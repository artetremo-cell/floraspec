// FloraSpecCam – Kamera-Firmware für FloraSpec
// Basiert auf dem Beispiel "CameraWebServer" aus arduino-esp32 von Espressif Systems,
// Lizenz: Apache License 2.0 (siehe ../LICENSE-APACHE-2.0.txt).
// Geändert für FloraSpec (2026, yingasamo, mit Claude):
//   - keine Zugangsdaten in der Firmware: Name, WLAN, Zertifikat, Schlüssel und Passwort-Hash
//     schreibt FloraSpec beim Einbinden in die Partition „floraspec“ (konfig.cpp), je Kamera neu erzeugt
//   - fester Netzwerkname per mDNS, LEDs abschaltbar (beides aus der Konfiguration)
//   - Selbstheilung: Wachhund (enableLoopWDT), Neustart nach 60 s ohne WLAN,
//     höchstens 30 s Warten aufs WLAN beim Start
//   - Grund des letzten Neustarts für /status (letzterResetGrund)
//   - Neustart, wenn der Kamerasensor beim Start nicht anspringt (statt still offline zu bleiben)
//   - Sicherheit: nur noch HTTPS mit Kamera-Passwort, keine Kamera-Webseite und kein Livestream
//     (siehe app_httpd.cpp); Zertifikat, Schlüssel und Passwort-Hash schreibt FloraSpec beim Einbinden
//   - floraspec-7: Fotospeicher (puffer.cpp): ohne FloraSpec selbst weiterfotografieren (SD-Karte oder interner Flash).
//     Ist er eingeschaltet, startet die Kamera auch ohne WLAN und startet bei WLAN-Ausfall erst nach
//     WLAN_NEUSTART_PUFFER_MS neu (dazwischen nur neu verbinden) – sonst ginge die Uhrzeit verloren
//   - floraspec-9: Diagnose (diagnose.cpp) – Temperatur, WLAN-Abbrüche, Speicher, letzte 20 Fehler für FloraSpec
//   - floraspec-10: BOOT-Taster + Einrichtungsmodus (einrichtung.cpp) – 7 s = Werkseinstellungen, kurz = bestätigen;
//     ohne Konfiguration WLAN per WPS/Bluetooth, dann Einbinden übers WLAN mit Tastendruck als Bestätigung
//   - floraspec-11: selbstständiger Verbund – NTP-Uhr, Mitglieder schicken jedes Foto an die Server-Kamera und holen
//     dort ihren Plan, Sensor-Messwerte, Warnungen direkt von der Server-Kamera, Konten für die App (zentrale.cpp,
//     konten.cpp)
//   - floraspec-14: DHT22 (GPIO 21) und Bodenfeuchte (GPIO 1) an der Kamera (sensoren.cpp); mit Fotospeicher
//     schreibt die Kamera die Messwerte alle 10 Min. auch auf ihren Speicher (puffer.cpp, /puffer/messwerte)
//   - floraspec-17: Sensoren werden automatisch erkannt (DHT22/DHT11, DS18B20, analog, I²C: SHT3x/SHT4x/AHT/BME280),
//     mehrere je Kamera; /status „sensoren“, /sensoren/suchen, 9. Spalte in messwerte.csv

#include <Arduino.h>
#include "esp_camera.h"
#include <WiFi.h>

// ===========================
// Select camera model in board_config.h
// ===========================
#include "board_config.h"

// Name, WLAN, Zertifikat, Schlüssel und Passwort-Hash schreibt FloraSpec beim Einbinden in die
// Partition „floraspec“ – siehe konfig.cpp. In der Firmware selbst steht nichts davon.
#include "konfig.h"
#include "puffer.h"
#include "diagnose.h"
#include "einrichtung.h"
#include "verbund_intern.h"
#include "sensoren.h"
#include <ESPmDNS.h>
#include "esp_system.h"

// Diagnose für FloraSpec: Grund des letzten Neustarts (esp_reset_reason_t), über /status abrufbar
int letzterResetGrund = 0;

// Selbstheilung: so lange ohne WLAN → Neustart
#define WLAN_NEUSTART_MS 60000
#define WLAN_START_MAX_MS 30000
#define WLAN_NEUSTART_PUFFER_MS (30UL * 60 * 1000)   // mit Fotospeicher: erst nach 30 Min. neu starten
#define WLAN_NEU_VERBINDEN_MS 60000
static bool mdnsLaeuft = false;

// diymore/Freenove ESP32-S3 CAM: RGB-LED (WS2812) an GPIO48, blaue LED an GPIO2.
// Die rote Power-LED ist fest verdrahtet und per Software nicht abschaltbar.
void ledsAus() {
  rgbLedWrite(48, 0, 0, 0);
  pinMode(2, OUTPUT);
  digitalWrite(2, LOW);
}

void startCameraServer();
void setupLedFlash();

void setup() {
  Serial.begin(115200);
  Serial.println();
  letzterResetGrund = (int)esp_reset_reason();
  Serial.printf("Neustart-Grund: %d\n", letzterResetGrund);
  diagStart(letzterResetGrund);
  tasterStart();                  // BOOT-Taster: kurz = bestätigen, 7 s = Werkseinstellungen
  if (!konfigLaden()) {
    // Noch nicht eingebunden (oder Werksreset): WLAN per WPS/Bluetooth holen, dann von FloraSpec übers WLAN
    // einbinden lassen – oder in FloraSpec „Kamera per USB einbinden“. Kehrt nie zurück.
    einrichtungLaufen();
  }
  if (konfig.ledsAus) ledsAus();

  camera_config_t config;
  config.ledc_channel = LEDC_CHANNEL_0;
  config.ledc_timer = LEDC_TIMER_0;
  config.pin_d0 = Y2_GPIO_NUM;
  config.pin_d1 = Y3_GPIO_NUM;
  config.pin_d2 = Y4_GPIO_NUM;
  config.pin_d3 = Y5_GPIO_NUM;
  config.pin_d4 = Y6_GPIO_NUM;
  config.pin_d5 = Y7_GPIO_NUM;
  config.pin_d6 = Y8_GPIO_NUM;
  config.pin_d7 = Y9_GPIO_NUM;
  config.pin_xclk = XCLK_GPIO_NUM;
  config.pin_pclk = PCLK_GPIO_NUM;
  config.pin_vsync = VSYNC_GPIO_NUM;
  config.pin_href = HREF_GPIO_NUM;
  config.pin_sccb_sda = SIOD_GPIO_NUM;
  config.pin_sccb_scl = SIOC_GPIO_NUM;
  config.pin_pwdn = PWDN_GPIO_NUM;
  config.pin_reset = RESET_GPIO_NUM;
  config.xclk_freq_hz = 20000000;
  config.frame_size = FRAMESIZE_UXGA;
  config.pixel_format = PIXFORMAT_JPEG;  // for streaming
  //config.pixel_format = PIXFORMAT_RGB565; // for face detection/recognition
  config.grab_mode = CAMERA_GRAB_WHEN_EMPTY;
  config.fb_location = CAMERA_FB_IN_PSRAM;
  config.jpeg_quality = 12;
  config.fb_count = 1;
  config.jpeg_buffer_size = 0;

  // if PSRAM IC present, init with UXGA resolution and higher JPEG quality
  //                      for larger pre-allocated frame buffer.
  if (config.pixel_format == PIXFORMAT_JPEG) {
    if (psramFound()) {
      config.jpeg_quality = 10;
      config.fb_count = 2;
      config.grab_mode = CAMERA_GRAB_LATEST;
    } else {
      // Limit the frame size when PSRAM is not available
      config.frame_size = FRAMESIZE_SVGA;
      config.fb_location = CAMERA_FB_IN_DRAM;
    }
  } else {
    // Best option for face detection/recognition
    config.frame_size = FRAMESIZE_240X240;
#if CONFIG_IDF_TARGET_ESP32S3
    config.fb_count = 2;
#endif
  }

#if defined(CAMERA_MODEL_ESP_EYE)
  pinMode(13, INPUT_PULLUP);
  pinMode(14, INPUT_PULLUP);
#endif

  // camera init
  esp_err_t err = esp_camera_init(&config);
  if (err != ESP_OK) {
    // Selbstheilung: meist nur ein kurzer Spannungseinbruch oder Wackelkontakt am Kamerakabel.
    // Ohne Neustart bliebe die Kamera bis zum Abstecken offline (kein WLAN, kein Server).
    Serial.printf("Kamera-Start fehlgeschlagen (0x%x) – Neustart in 10 s\n", err);
    char code[12];
    snprintf(code, sizeof(code), "0x%x", err);
    diagFehler("kamera_start", code);
    diagSichern();
    delay(10000);
    ESP.restart();
  }

  sensor_t *s = esp_camera_sensor_get();
  // initial sensors are flipped vertically and colors are a bit saturated
  if (s->id.PID == OV3660_PID) {
    s->set_vflip(s, 1);        // flip it back
    s->set_brightness(s, 1);   // up the brightness just a bit
    s->set_saturation(s, -2);  // lower the saturation
  }
  // Startauflösung VGA: reicht fürs Livebild in FloraSpec, FloraSpec schaltet für Fotos selbst um
  if (config.pixel_format == PIXFORMAT_JPEG) {
    s->set_framesize(s, FRAMESIZE_VGA);
  }

  // Fotospeicher (SD-Karte oder intern) und eigener Aufnahme-Plan – läuft auch ohne WLAN
  pufferStart();
  zentraleStart();                // Server des Verbunds: Pläne, Mitglieder, Messwerte, Warnungen (nur mit SD-Karte)
  kontenStart();                  // Konten/Geräte für die App (nur mit SD-Karte)
  sensorStart();                  // Sensoren suchen und messen (falls angeschlossen)

#if defined(CAMERA_MODEL_M5STACK_WIDE) || defined(CAMERA_MODEL_M5STACK_ESP32CAM)
  s->set_vflip(s, 1);
  s->set_hmirror(s, 1);
#endif

#if defined(CAMERA_MODEL_ESP32S3_EYE)
  s->set_vflip(s, 1);
#endif

// Setup LED FLash if LED pin is defined in camera_pins.h
#if defined(LED_GPIO_NUM)
  setupLedFlash();
#endif

  WiFi.setHostname(konfig.name);
  WiFi.setAutoReconnect(true);
  WiFi.begin(konfig.ssid, konfig.wlanPasswort);
  WiFi.setSleep(false);
  pufferNtpStart();               // Uhrzeit per NTP, sobald WLAN da ist (auch ohne FloraSpec)

  Serial.print("WiFi connecting");
  unsigned long wlanStart = millis();
  while (WiFi.status() != WL_CONNECTED) {
    delay(500);
    Serial.print(".");
    if (millis() - wlanStart > WLAN_START_MAX_MS) {   // nicht ewig warten
      if (pufferAktiv()) {                            // fotografiert ohnehin selbst – WLAN kommt später
        Serial.println("\nWLAN nicht erreichbar – Kamera fotografiert selbst, WLAN wird weiter versucht");
        break;
      }
      Serial.println("\nWLAN nicht erreichbar – Neustart");
      diagFehler("wlan_start");
      diagSichern();
      ESP.restart();
    }
  }
  Serial.println("");
  if (WiFi.status() == WL_CONNECTED) {
    Serial.println("WiFi connected");
    if (MDNS.begin(konfig.name)) MDNS.addService("https", "tcp", 443);
    mdnsLaeuft = true;
  }
  startCameraServer();
  if (konfig.ledsAus) ledsAus();

  Serial.print("Kamera bereit: https://");
  Serial.print(WiFi.localIP());
  Serial.println(" (nur für FloraSpec, mit Kamera-Passwort)");

  // Wachhund: hängt das System, kommt loop() nicht mehr dran → automatischer Neustart
  enableLoopWDT();
}

void loop() {
  // Der Webserver läuft in eigenen Tasks. Hier nur die Selbstheilung:
  // WLAN länger als WLAN_NEUSTART_MS weg → Neustart (die Verbindung kommt sonst
  // nach manchen Störungen nicht von allein zurück).
  // Mit Fotospeicher: erst nach WLAN_NEUSTART_PUFFER_MS, dazwischen jede Minute neu verbinden.
  static unsigned long wlanWegSeit = 0, verbindenVersucht = 0;
  if (WiFi.status() != WL_CONNECTED) {
    if (!wlanWegSeit) wlanWegSeit = verbindenVersucht = millis();
    unsigned long grenze = pufferAktiv() ? WLAN_NEUSTART_PUFFER_MS : WLAN_NEUSTART_MS;
    if (millis() - wlanWegSeit > grenze) {
      Serial.println("WLAN zu lange weg – Neustart");
      pufferZeitSichern();        // genaue Uhrzeit fürs Weiterfotografieren nach dem Neustart
      diagFehler("wlan_neustart");
      diagSichern();
      ESP.restart();
    }
    if (millis() - verbindenVersucht > WLAN_NEU_VERBINDEN_MS) {
      verbindenVersucht = millis();
      WiFi.disconnect();
      WiFi.begin(konfig.ssid, konfig.wlanPasswort);
    }
  } else {
    wlanWegSeit = 0;
    if (!mdnsLaeuft && MDNS.begin(konfig.name)) {
      MDNS.addService("https", "tcp", 443);
      mdnsLaeuft = true;
    }
  }
  diagLoop();
  delay(1000);
}
