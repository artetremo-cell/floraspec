// Copyright 2015-2016 Espressif Systems (Shanghai) PTE LTD
//
// Licensed under the Apache License, Version 2.0 (the "License");
// you may not use this file except in compliance with the License.
// You may obtain a copy of the License at
//
//     http://www.apache.org/licenses/LICENSE-2.0
//
// Unless required by applicable law or agreed to in writing, software
// distributed under the License is distributed on an "AS IS" BASIS,
// WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
// See the License for the specific language governing permissions and
// limitations under the License.
//
// Geändert für FloraSpec (2026): Aus dem Webserver des Beispiels „CameraWebServer“
// ist eine schlanke, abgesicherte Schnittstelle nur für FloraSpec geworden:
//   - nur HTTPS (Port 443, eigenes Zertifikat je Kamera aus der FloraSpec-Konfiguration), kein HTTP mehr
//   - jede Anfrage braucht das Kamera-Passwort (Header „Authorization: Bearer …“); in der Firmware
//     steht nur sein SHA-256-Hash, nicht das Passwort selbst
//   - keine Webseite, kein Livestream: nur /capture (Foto), /status und /control
//     (alle Bildeinstellungen der früheren Kamera-Webseite, ohne Testbild und Register-Zugriff)
//   - /status meldet zusätzlich Name, Sensor, Chip, PSRAM, WLAN-Stärke, uptime_s, reset_grund und firmware
//   - floraspec-6: Fokusmotor (OV5640 „AF“) über /control?var=fokus&val=0…1023 – Linsenposition direkt im Sensor
//     setzen (VCM-Register laut Datenblatt), ohne die Autofokus-Firmware des Herstellers; scharfgestellt wird in
//     FloraSpec (Kontrast-Autofokus). /status meldet "af" (1 = Sensor kann es) und "fokus" (-1 = noch nicht gesetzt)
//   - floraspec-7: Fotospeicher (puffer.cpp) – /puffer/plan, /liste, /foto, /loeschen, /zeit; Kamerazugriffe über
//     kameraSperre, damit eigene Fotos und Anfragen von FloraSpec sich nicht in die Quere kommen; /status meldet "puffer"
//   - floraspec-7: Firmware-Update über WLAN (ota.cpp, POST /ota)
//   - floraspec-8: Kamera-Verbund (puffer.cpp): Server-Kamera sammelt Notfall-Fotos der anderen, Uhrzeit-Abgleich
//   - floraspec-9: Diagnose (diagnose.cpp): GET /diagnose – Temperatur, WLAN, Speicher, Fehlerliste, optional INA219
//   - floraspec-10: POST /werkreset (einrichtung.cpp) – Werkseinstellungen wie 7 s BOOT-Taster
//   - floraspec-11: selbstständiger Verbund (zentrale.cpp) und Konten für die App (konten.cpp): außer dem
//     Kamera-Passwort (FloraSpec, darf alles) gibt es Geräte-Schlüssel (Authorization: Token …) mit Rechten je Rolle
//   - floraspec-13: Sicherheit – Empfang mit Zeitgrenze (hängende Clients blockieren den Server nicht mehr),
//     Recht „Konten“ verwaltet nur Rollen, die nicht mehr dürfen als die eigene
//   - floraspec-14: Sensoren an der Kamera (sensoren.cpp) – /status meldet "temperatur", "luftfeuchte" (DHT22),
//     "boden_mv", "boden_streuung", "boden_da" (Bodenfeuchte), solange Werte da sind
//   - floraspec-16: Sicherheit – Firmware-Updates nur noch signiert (signatur_schluessel.h), Verbund-Foto mit Ausweis
//     vor dem Inhalt (Parameter a), bis zu 4 Kopplungsanfragen (BOOT nur bei genau einer), Bluetooth-Code je Kamera

#include "Arduino.h"
#include "esp_https_server.h"
#include "esp_timer.h"
#include "WiFi.h"
#include "esp_camera.h"
#include "sdkconfig.h"
#include "board_config.h"
#include "SHA2Builder.h"
#include "konfig.h"          // Name, Zertifikat, Schlüssel, Passwort-Hash – von FloraSpec beim Einbinden geschrieben
#include "puffer.h"
#include "diagnose.h"
#include "einrichtung.h"
#include "verbund_intern.h"
#include "sensoren.h"
#include <sys/socket.h>
#include <arpa/inet.h>
void otaHandlerRegistrieren(httpd_handle_t server);   // ota.cpp

#define FLORASPEC_FIRMWARE "floraspec-17"
const char *floraspecFirmware = FLORASPEC_FIRMWARE;

extern int letzterResetGrund;
static httpd_handle_t floraspec_httpd = NULL;
static int fokusWert = -1;

// Linse eines OV5640 mit Fokusmotor verfahren: 10-Bit-Strom für den Schwingspulenmotor (VCM),
// 0x3603[5:0] = Bit 9..4, 0x3602[7:4] = Bit 3..0 (die übrigen Bits bleiben, wie sie sind)
static int fokusSetzen(sensor_t *s, int wert) {
  if (s->id.PID != OV5640_PID) return -1;
  if (wert < 0) wert = 0;
  if (wert > 1023) wert = 1023;
  if (s->set_reg(s, 0x3603, 0x3F, (wert >> 4) & 0x3F) < 0) return -1;
  if (s->set_reg(s, 0x3602, 0xF0, (wert & 0x0F) << 4) < 0) return -1;
  fokusWert = wert;
  return 0;
}

// Passwort prüfen: Hash vergleichen, ohne durch die Laufzeit zu verraten, ab welchem Byte er abweicht
static bool passwortRichtig(const char *pw) {
  unsigned char h[32];
  SHA256Builder sha;
  sha.begin();
  sha.add((const uint8_t *)pw, strlen(pw));
  sha.calculate();
  sha.getBytes(h);
  unsigned char unterschied = 0;
  for (int i = 0; i < 32; i++) unterschied |= h[i] ^ konfig.passwortHash[i];
  return !unterschied;
}

bool floraspecErlaubt(httpd_req_t *req) {
  char kopf[160];
  if (httpd_req_get_hdr_value_str(req, "Authorization", kopf, sizeof(kopf)) == ESP_OK
      && !strncmp(kopf, "Bearer ", 7) && passwortRichtig(kopf + 7)) {
    pufferKontakt();              // FloraSpec ist da: die Kamera muss nicht selbst fotografieren
    return true;
  }
  char ip[48] = "";                       // Diagnose: von wo kam die falsche Anfrage?
  struct sockaddr_in6 adr;
  socklen_t l = sizeof(adr);
  if (getpeername(httpd_req_to_sockfd(req), (struct sockaddr *)&adr, &l) == 0) {
    if (adr.sin6_family == AF_INET6 && IN6_IS_ADDR_V4MAPPED(&adr.sin6_addr))
      inet_ntop(AF_INET, &adr.sin6_addr.un.u32_addr[3], ip, sizeof(ip));
    else if (adr.sin6_family == AF_INET6)
      inet_ntop(AF_INET6, &adr.sin6_addr, ip, sizeof(ip));
    else if (adr.sin6_family == AF_INET)
      inet_ntop(AF_INET, &((struct sockaddr_in *)&adr)->sin_addr, ip, sizeof(ip));
  }
  diagFehler("passwort_falsch", ip);
  vTaskDelay(700 / portTICK_PERIOD_MS);   // Passwörter durchprobieren wird langsam
  httpd_resp_set_status(req, "401 Unauthorized");
  httpd_resp_send(req, "Passwort fehlt oder falsch", HTTPD_RESP_USE_STRLEN);
  return false;
}

static esp_err_t capture_handler(httpd_req_t *req) {
  if (!erlaubt(req, "fotos")) return ESP_OK;
  if (xSemaphoreTake(kameraSperre, pdMS_TO_TICKS(20000)) != pdTRUE) return httpd_resp_send_500(req);
  camera_fb_t *fb = esp_camera_fb_get();
  if (!fb) {
    xSemaphoreGive(kameraSperre);
    diagFehler("foto_fehler", "capture");
    httpd_resp_send_500(req);
    return ESP_FAIL;
  }
  httpd_resp_set_type(req, "image/jpeg");
  esp_err_t res = httpd_resp_send(req, (const char *)fb->buf, fb->len);
  esp_camera_fb_return(fb);
  xSemaphoreGive(kameraSperre);
  return res;
}

static esp_err_t cmd_handler(httpd_req_t *req) {
  if (!erlaubt(req, "kameras")) return ESP_OK;
  char buf[96], variable[32], value[16];
  if (httpd_req_get_url_query_str(req, buf, sizeof(buf)) != ESP_OK
      || httpd_query_key_value(buf, "var", variable, sizeof(variable)) != ESP_OK
      || httpd_query_key_value(buf, "val", value, sizeof(value)) != ESP_OK) {
    httpd_resp_send_404(req);
    return ESP_OK;
  }
  int val = atoi(value);
  sensor_t *s = esp_camera_sensor_get();
  int res = 0;
  if (xSemaphoreTake(kameraSperre, pdMS_TO_TICKS(20000)) != pdTRUE) return httpd_resp_send_500(req);
  if (!strcmp(variable, "framesize")) {
    if (s->pixformat == PIXFORMAT_JPEG) res = s->set_framesize(s, (framesize_t)val);
  } else if (!strcmp(variable, "quality")) res = s->set_quality(s, val);
  else if (!strcmp(variable, "brightness")) res = s->set_brightness(s, val);
  else if (!strcmp(variable, "contrast")) res = s->set_contrast(s, val);
  else if (!strcmp(variable, "saturation")) res = s->set_saturation(s, val);
  else if (!strcmp(variable, "sharpness")) res = s->set_sharpness(s, val);
  else if (!strcmp(variable, "denoise")) res = s->set_denoise(s, val);
  else if (!strcmp(variable, "special_effect")) res = s->set_special_effect(s, val);
  else if (!strcmp(variable, "wb_mode")) res = s->set_wb_mode(s, val);
  else if (!strcmp(variable, "awb_gain")) res = s->set_awb_gain(s, val);
  else if (!strcmp(variable, "bpc")) res = s->set_bpc(s, val);
  else if (!strcmp(variable, "wpc")) res = s->set_wpc(s, val);
  else if (!strcmp(variable, "raw_gma")) res = s->set_raw_gma(s, val);
  else if (!strcmp(variable, "lenc")) res = s->set_lenc(s, val);
  else if (!strcmp(variable, "dcw")) res = s->set_dcw(s, val);
  else if (!strcmp(variable, "awb")) res = s->set_whitebal(s, val);
  else if (!strcmp(variable, "aec")) res = s->set_exposure_ctrl(s, val);
  else if (!strcmp(variable, "aec2")) res = s->set_aec2(s, val);
  else if (!strcmp(variable, "ae_level")) res = s->set_ae_level(s, val);
  else if (!strcmp(variable, "aec_value")) res = s->set_aec_value(s, val);
  else if (!strcmp(variable, "agc")) res = s->set_gain_ctrl(s, val);
  else if (!strcmp(variable, "agc_gain")) res = s->set_agc_gain(s, val);
  else if (!strcmp(variable, "gainceiling")) res = s->set_gainceiling(s, (gainceiling_t)val);
  else if (!strcmp(variable, "hmirror")) res = s->set_hmirror(s, val);
  else if (!strcmp(variable, "vflip")) res = s->set_vflip(s, val);
  else if (!strcmp(variable, "fokus")) res = fokusSetzen(s, val);
  else res = -1;
  xSemaphoreGive(kameraSperre);
  if (res < 0) return httpd_resp_send_500(req);
  return httpd_resp_send(req, NULL, 0);
}

static esp_err_t status_handler(httpd_req_t *req) {
  if (!erlaubt(req, "")) return ESP_OK;
  char json[2600];
  sensor_t *s = esp_camera_sensor_get();
  camera_sensor_info_t *info = esp_camera_sensor_get_info(&s->id);
  snprintf(json, sizeof(json),
           "{\"name\":\"%s\",\"sensor\":\"%s\",\"sensor_pid\":%u,\"chip\":\"%s\",\"psram_mb\":%u,\"rssi\":%d,"
           "\"firmware\":\"%s\",\"framesize\":%u,\"quality\":%u,\"brightness\":%d,\"contrast\":%d,"
           "\"saturation\":%d,\"sharpness\":%d,\"denoise\":%u,\"special_effect\":%u,\"wb_mode\":%u,"
           "\"awb\":%u,\"awb_gain\":%u,\"aec\":%u,\"aec2\":%u,\"ae_level\":%d,\"aec_value\":%u,"
           "\"agc\":%u,\"agc_gain\":%u,\"gainceiling\":%u,\"bpc\":%u,\"wpc\":%u,\"raw_gma\":%u,"
           "\"lenc\":%u,\"dcw\":%u,\"hmirror\":%u,\"vflip\":%u,\"uptime_s\":%lu,\"reset_grund\":%d,"
           "\"af\":%d,\"fokus\":%d,\"puffer\":\"%s\"",
           konfig.name, info ? info->name : "?", (unsigned)s->id.PID, ESP.getChipModel(),
           (unsigned)(ESP.getPsramSize() / (1024 * 1024)), (int)WiFi.RSSI(),
           FLORASPEC_FIRMWARE, s->status.framesize, s->status.quality, s->status.brightness, s->status.contrast,
           s->status.saturation, s->status.sharpness, s->status.denoise, s->status.special_effect,
           s->status.wb_mode, s->status.awb, s->status.awb_gain, s->status.aec, s->status.aec2,
           s->status.ae_level, s->status.aec_value, s->status.agc, s->status.agc_gain, s->status.gainceiling,
           s->status.bpc, s->status.wpc, s->status.raw_gma, s->status.lenc, s->status.dcw, s->status.hmirror,
           s->status.vflip, (unsigned long)(esp_timer_get_time() / 1000000ULL), letzterResetGrund,
           s->id.PID == OV5640_PID ? 1 : 0, fokusWert, pufferSpeicherArt());
  size_t n = strlen(json);
  if (aufruferChef()) n += snprintf(json + n, sizeof(json) - n, ",\"ble_code\":\"%s\"", bleCode());
  n += sensorStatusJson(json + n, sizeof(json) - n - 2);
  strcpy(json + n, "}");
  httpd_resp_set_type(req, "application/json");
  return httpd_resp_send(req, json, HTTPD_RESP_USE_STRLEN);
}

void startCameraServer() {
  httpd_ssl_config_t conf = HTTPD_SSL_CONFIG_DEFAULT();
  conf.servercert = (const uint8_t *)konfig.zertifikat;
  conf.servercert_len = strlen(konfig.zertifikat) + 1;
  conf.prvtkey_pem = (const uint8_t *)konfig.schluessel;
  conf.prvtkey_len = strlen(konfig.schluessel) + 1;
  conf.httpd.stack_size = 12288;          // TLS braucht mehr Stapel als einfaches HTTP
  conf.httpd.max_open_sockets = 3;
  conf.httpd.lru_purge_enable = true;     // hängende Verbindungen machen Platz für neue
  conf.httpd.max_uri_handlers = 40;
  conf.httpd.uri_match_fn = httpd_uri_match_wildcard;   // für /konto/*

  httpd_uri_t status_uri = {.uri = "/status", .method = HTTP_GET, .handler = status_handler, .user_ctx = NULL};
  httpd_uri_t cmd_uri = {.uri = "/control", .method = HTTP_GET, .handler = cmd_handler, .user_ctx = NULL};
  httpd_uri_t capture_uri = {.uri = "/capture", .method = HTTP_GET, .handler = capture_handler, .user_ctx = NULL};

  log_i("Starte HTTPS-Server auf Port %u", conf.port_secure);
  if (httpd_ssl_start(&floraspec_httpd, &conf) == ESP_OK) {
    httpd_register_uri_handler(floraspec_httpd, &status_uri);
    httpd_register_uri_handler(floraspec_httpd, &cmd_uri);
    httpd_register_uri_handler(floraspec_httpd, &capture_uri);
    pufferHandlerRegistrieren(floraspec_httpd);
    otaHandlerRegistrieren(floraspec_httpd);
    diagHandlerRegistrieren(floraspec_httpd);
    werkresetHandlerRegistrieren(floraspec_httpd);
    zentraleHandlerRegistrieren(floraspec_httpd);
    kontenHandlerRegistrieren(floraspec_httpd);
    sensorHandlerRegistrieren(floraspec_httpd);
  } else {
    diagFehler("server_start");
  }
}

void setupLedFlash() {
#if defined(LED_GPIO_NUM)
  pinMode(LED_GPIO_NUM, OUTPUT);   // Blitz-LED wird nicht gebraucht: aus
  digitalWrite(LED_GPIO_NUM, LOW);
#endif
}
