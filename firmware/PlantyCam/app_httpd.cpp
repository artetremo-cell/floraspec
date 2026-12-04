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
// Geändert für Planty healthcare (2026): Aus dem Webserver des Beispiels „CameraWebServer“
// ist eine schlanke, abgesicherte Schnittstelle nur für Planty geworden:
//   - nur HTTPS (Port 443, eigenes Zertifikat je Kamera aus kamera_geheim.h), kein HTTP mehr
//   - jede Anfrage braucht das Kamera-Passwort (Header „Authorization: Bearer …“)
//   - keine Webseite, kein Livestream: nur /capture (Foto), /status und /control
//     (nur die Einstellungen, die Planty braucht)
//   - /status meldet zusätzlich uptime_s, reset_grund und firmware

#include "Arduino.h"
#include "esp_https_server.h"
#include "esp_timer.h"
#include "esp_camera.h"
#include "sdkconfig.h"
#include "board_config.h"
#include "kamera_geheim.h"   // KAMERA_PASSWORT, KAMERA_ZERTIFIKAT, KAMERA_SCHLUESSEL – von kamera.py erzeugt

#define PLANTY_FIRMWARE "planty-2"

extern int letzterResetGrund;
static httpd_handle_t planty_httpd = NULL;

// Passwort prüfen, ohne durch die Laufzeit zu verraten, ab welchem Zeichen es nicht passt
static bool gleich(const char *a, const char *b) {
  size_t la = strlen(a), lb = strlen(b);
  unsigned char unterschied = la != lb;
  for (size_t i = 0; i < la; i++) unterschied |= (unsigned char)(a[i] ^ b[i % (lb ? lb : 1)]);
  return !unterschied;
}

static bool erlaubt(httpd_req_t *req) {
  char kopf[160];
  if (httpd_req_get_hdr_value_str(req, "Authorization", kopf, sizeof(kopf)) == ESP_OK
      && !strncmp(kopf, "Bearer ", 7) && gleich(kopf + 7, KAMERA_PASSWORT)) {
    return true;
  }
  vTaskDelay(700 / portTICK_PERIOD_MS);   // Passwörter durchprobieren wird langsam
  httpd_resp_set_status(req, "401 Unauthorized");
  httpd_resp_send(req, "Passwort fehlt oder falsch", HTTPD_RESP_USE_STRLEN);
  return false;
}

static esp_err_t capture_handler(httpd_req_t *req) {
  if (!erlaubt(req)) return ESP_OK;
  camera_fb_t *fb = esp_camera_fb_get();
  if (!fb) {
    log_e("Camera capture failed");
    httpd_resp_send_500(req);
    return ESP_FAIL;
  }
  httpd_resp_set_type(req, "image/jpeg");
  esp_err_t res = httpd_resp_send(req, (const char *)fb->buf, fb->len);
  esp_camera_fb_return(fb);
  return res;
}

static esp_err_t cmd_handler(httpd_req_t *req) {
  if (!erlaubt(req)) return ESP_OK;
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
  if (!strcmp(variable, "framesize")) {
    if (s->pixformat == PIXFORMAT_JPEG) res = s->set_framesize(s, (framesize_t)val);
  } else if (!strcmp(variable, "quality")) res = s->set_quality(s, val);
  else if (!strcmp(variable, "brightness")) res = s->set_brightness(s, val);
  else if (!strcmp(variable, "contrast")) res = s->set_contrast(s, val);
  else if (!strcmp(variable, "saturation")) res = s->set_saturation(s, val);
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
  else res = -1;
  if (res < 0) return httpd_resp_send_500(req);
  return httpd_resp_send(req, NULL, 0);
}

static esp_err_t status_handler(httpd_req_t *req) {
  if (!erlaubt(req)) return ESP_OK;
  char json[640];
  sensor_t *s = esp_camera_sensor_get();
  snprintf(json, sizeof(json),
           "{\"firmware\":\"%s\",\"framesize\":%u,\"quality\":%u,\"brightness\":%d,\"contrast\":%d,"
           "\"saturation\":%d,\"awb\":%u,\"aec\":%u,\"aec2\":%u,\"ae_level\":%d,\"aec_value\":%u,"
           "\"agc\":%u,\"agc_gain\":%u,\"gainceiling\":%u,\"hmirror\":%u,\"vflip\":%u,"
           "\"uptime_s\":%lu,\"reset_grund\":%d}",
           PLANTY_FIRMWARE, s->status.framesize, s->status.quality, s->status.brightness, s->status.contrast,
           s->status.saturation, s->status.awb, s->status.aec, s->status.aec2, s->status.ae_level,
           s->status.aec_value, s->status.agc, s->status.agc_gain, s->status.gainceiling, s->status.hmirror,
           s->status.vflip, (unsigned long)(esp_timer_get_time() / 1000000ULL), letzterResetGrund);
  httpd_resp_set_type(req, "application/json");
  return httpd_resp_send(req, json, HTTPD_RESP_USE_STRLEN);
}

void startCameraServer() {
  httpd_ssl_config_t conf = HTTPD_SSL_CONFIG_DEFAULT();
  conf.servercert = (const uint8_t *)KAMERA_ZERTIFIKAT;
  conf.servercert_len = sizeof(KAMERA_ZERTIFIKAT);
  conf.prvtkey_pem = (const uint8_t *)KAMERA_SCHLUESSEL;
  conf.prvtkey_len = sizeof(KAMERA_SCHLUESSEL);
  conf.httpd.stack_size = 12288;          // TLS braucht mehr Stapel als einfaches HTTP
  conf.httpd.max_open_sockets = 3;
  conf.httpd.lru_purge_enable = true;     // hängende Verbindungen machen Platz für neue
  conf.httpd.max_uri_handlers = 4;

  httpd_uri_t status_uri = {.uri = "/status", .method = HTTP_GET, .handler = status_handler, .user_ctx = NULL};
  httpd_uri_t cmd_uri = {.uri = "/control", .method = HTTP_GET, .handler = cmd_handler, .user_ctx = NULL};
  httpd_uri_t capture_uri = {.uri = "/capture", .method = HTTP_GET, .handler = capture_handler, .user_ctx = NULL};

  log_i("Starte HTTPS-Server auf Port %u", conf.port_secure);
  if (httpd_ssl_start(&planty_httpd, &conf) == ESP_OK) {
    httpd_register_uri_handler(planty_httpd, &status_uri);
    httpd_register_uri_handler(planty_httpd, &cmd_uri);
    httpd_register_uri_handler(planty_httpd, &capture_uri);
  } else {
    log_e("HTTPS-Server startet nicht");
  }
}

void setupLedFlash() {
#if defined(LED_GPIO_NUM)
  pinMode(LED_GPIO_NUM, OUTPUT);   // Blitz-LED wird nicht gebraucht: aus
  digitalWrite(LED_GPIO_NUM, LOW);
#endif
}
