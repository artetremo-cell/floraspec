// Firmware-Update über WLAN (ab floraspec-7): FloraSpec schickt die neue Firmware per POST /ota (mit Kamera-Passwort,
// über HTTPS). Sie wird in den freien App-Bereich (app0/app1) geschrieben, ihre SHA-256 mit dem Header
// X-FloraSpec-Sha256 verglichen und erst dann als Start-Firmware gesetzt. Name, WLAN, Zertifikat, Schlüssel,
// Passwort-Hash (Partition „floraspec“) und gespeicherte Fotos bleiben dabei erhalten.
// Ab floraspec-16 muss die Firmware signiert sein (Kopfzeile X-FloraSpec-Signatur, ECDSA P-256 über die SHA-256,
// siehe signatur_schluessel.h). Die Signatur wird geprüft, BEVOR etwas in den Flash geschrieben wird.
#include <Arduino.h>
#include "esp_http_server.h"
#include "esp_ota_ops.h"
#include "SHA2Builder.h"
#include "puffer.h"
#include "diagnose.h"
#include "verbund_intern.h"   // httpEmpfangen
#include "signatur_schluessel.h"

bool floraspecErlaubt(httpd_req_t *req);

static esp_err_t ota_fehler(httpd_req_t *req, const char *text) {
  diagFehler("ota", text);
  httpd_resp_set_status(req, "400 Bad Request");
  return httpd_resp_send(req, text, HTTPD_RESP_USE_STRLEN);
}

static esp_err_t ota_handler(httpd_req_t *req) {
  if (!floraspecErlaubt(req)) return ESP_OK;
  char soll[65];
  if ((httpd_req_get_hdr_value_str(req, "X-FloraSpec-Sha256", soll, sizeof(soll)) != ESP_OK || strlen(soll) != 64) &&
      (httpd_req_get_hdr_value_str(req, "X-Planty-Sha256", soll, sizeof(soll)) != ESP_OK || strlen(soll) != 64))  // ALT_PLANTY
    return ota_fehler(req, "X-FloraSpec-Sha256 fehlt");
  char sig[200];
  if (httpd_req_get_hdr_value_str(req, "X-FloraSpec-Signatur", sig, sizeof(sig)) != ESP_OK)
    return ota_fehler(req, "Firmware nicht signiert – nur signierte FloraSpec-Firmware (sonst per USB aufspielen)");
  if (!firmwareSignaturOk(soll, sig)) return ota_fehler(req, "Signatur der Firmware falsch – nicht übernommen");
  const esp_partition_t *ziel = esp_ota_get_next_update_partition(NULL);
  if (!ziel) return ota_fehler(req, "kein Update-Bereich (Kamera einmal per USB neu einbinden)");
  size_t gesamt = req->content_len;
  if (gesamt < 100000 || gesamt > ziel->size) return ota_fehler(req, "Firmware-Größe passt nicht");
  esp_ota_handle_t ota;
  if (esp_ota_begin(ziel, gesamt, &ota) != ESP_OK) return ota_fehler(req, "esp_ota_begin fehlgeschlagen");
  uint8_t *puffer = (uint8_t *)malloc(4096);
  if (!puffer) {
    esp_ota_abort(ota);
    return httpd_resp_send_500(req);
  }
  SHA256Builder sha;
  sha.begin();
  size_t gelesen = 0;
  bool ok = true;
  while (gelesen < gesamt) {
    int n = httpEmpfangen(req, (char *)puffer, gesamt - gelesen < 4096 ? gesamt - gelesen : 4096);
    if (n <= 0 || esp_ota_write(ota, puffer, n) != ESP_OK) { ok = false; break; }
    sha.add(puffer, n);
    gelesen += n;
  }
  free(puffer);
  if (!ok) {
    esp_ota_abort(ota);
    return ota_fehler(req, "Übertragung abgebrochen");
  }
  sha.calculate();
  char ist[65];
  sha.getChars(ist);
  if (strcasecmp(ist, soll)) {
    esp_ota_abort(ota);
    return ota_fehler(req, "Prüfsumme falsch – Firmware nicht übernommen");
  }
  if (esp_ota_end(ota) != ESP_OK || esp_ota_set_boot_partition(ziel) != ESP_OK)
    return ota_fehler(req, "Firmware ungültig – nicht übernommen");
  httpd_resp_set_type(req, "application/json");
  httpd_resp_send(req, "{\"ok\":1,\"neustart\":1}", HTTPD_RESP_USE_STRLEN);
  Serial.println("Firmware-Update übernommen – Neustart");
  pufferZeitSichern();
  diagSichern();
  delay(1500);
  ESP.restart();
  return ESP_OK;
}

void otaHandlerRegistrieren(httpd_handle_t server) {
  static const httpd_uri_t uri = {.uri = "/ota", .method = HTTP_POST, .handler = ota_handler, .user_ctx = NULL};
  httpd_register_uri_handler(server, &uri);
}
