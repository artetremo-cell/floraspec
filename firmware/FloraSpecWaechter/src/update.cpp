#include "update.h"
#include <Update.h>
#include <esp_ota_ops.h>
#include "mbedtls/sha256.h"
#include "signatur_schluessel.h"
#include "version.h"

const char FW_KENNUNG[] = FW_KENNUNG_ANFANG FW_TEXT(FW_NR) "|";

static mbedtls_sha256_context s_sha;
static bool s_laeuft = false;
static String s_fehler, s_signatur;
static size_t s_bytes = 0;
static bool s_drauf = false;      // neue Firmware liegt bereit, es fehlt nur der Neustart
// Suche nach der Kennung, auch über Paketgrenzen hinweg
static size_t s_treffer = 0;
static int s_nr = -1;            // gefundene Nummer, -1 = noch keine
static int s_lese = -1;          // Ziffern werden gelesen

static size_t kennungLaenge() {  // Teil bis vor der Nummer. Kein zweites Textstück: es stünde sonst auch in der Datei
  static size_t n = 0;
  if (!n) {
    int striche = 0;
    while (striche < 3) if (FW_KENNUNG[n++] == '|') striche++;
  }
  return n;
}

static void kennungSuchen(const uint8_t *d, size_t n) {
  for (size_t i = 0; i < n && s_nr < 0; i++) {
    char c = (char)d[i];
    if (s_lese >= 0) {
      if (c >= '0' && c <= '9' && s_lese < 100000) { s_lese = s_lese * 10 + (c - '0'); continue; }
      if (c == '|' && s_lese > 0) s_nr = s_lese;
      s_lese = -1;
      s_treffer = 0;
      continue;
    }
    if (c == FW_KENNUNG[s_treffer]) {
      if (++s_treffer == kennungLaenge()) s_lese = 0;
    } else {
      s_treffer = c == FW_KENNUNG[0] ? 1 : 0;
    }
  }
}

void updateAbbrechen(const char *grund) {
  if (s_laeuft) {
    Update.abort();
    mbedtls_sha256_free(&s_sha);
  }
  s_laeuft = false;
  s_fehler = grund;
  Serial.printf("[UPDATE] abgelehnt: %s\n", grund);
}

// Läuft diese Firmware noch auf Probe (frisch aufgespielt, noch nicht bewährt)?
static bool aufProbe() {
  esp_ota_img_states_t z;
  return esp_ota_get_state_partition(esp_ota_get_running_partition(), &z) == ESP_OK && z == ESP_OTA_IMG_PENDING_VERIFY;
}

bool updateStart(const String &signatur) {
  if (s_laeuft) updateAbbrechen("neu begonnen");
  s_fehler = "";
  s_signatur = signatur;
  s_bytes = 0;
  s_treffer = 0;
  s_nr = s_lese = -1;
  if (signatur.length() < 16) { updateAbbrechen("Firmware nicht signiert"); return false; }
  // Update.begin() und jedes write() überschreiben die andere Firmware. Auf Probe ist das die einzige, zu der es zurückgeht.
  // Dasselbe gilt fuer ein zweites Update vor dem Neustart: Es ueberschriebe den Eintrag der laufenden Firmware.
  if (s_drauf) { updateAbbrechen("Update ist schon drauf, Neustart laeuft"); return false; }
  if (aufProbe()) { updateAbbrechen("neue Firmware ist noch auf Probe, bitte gleich nochmal"); return false; }
  if (!Update.begin(UPDATE_SIZE_UNKNOWN, U_FLASH)) { updateAbbrechen(Update.errorString()); return false; }
  mbedtls_sha256_init(&s_sha);
  mbedtls_sha256_starts_ret(&s_sha, 0);
  s_laeuft = true;
  return true;
}

bool updateDaten(const uint8_t *daten, size_t n) {
  if (!s_laeuft) return false;
  if (!n) return true;
  if (!s_bytes && daten[0] != 0xE9) { updateAbbrechen("keine ESP32-Firmware"); return false; }
  s_bytes += n;
  mbedtls_sha256_update_ret(&s_sha, daten, n);
  kennungSuchen(daten, n);
  if (Update.write(const_cast<uint8_t *>(daten), n) != n) { updateAbbrechen(Update.errorString()); return false; }
  return true;
}

bool updateEnde() {
  if (!s_laeuft) return false;
  uint8_t hash[32];
  char hx[65];
  mbedtls_sha256_finish_ret(&s_sha, hash);
  for (int i = 0; i < 32; i++) snprintf(hx + 2 * i, 3, "%02x", hash[i]);
  if (s_nr < 0) { updateAbbrechen("keine Waechter-Firmware fuer diesen Chip"); return false; }
  if (s_nr < FW_NR) { updateAbbrechen("aeltere Firmware"); return false; }
  if (!firmwareSignaturOk(hx, s_signatur.c_str())) { updateAbbrechen("Signatur ungueltig"); return false; }
  if (!Update.end(true)) { updateAbbrechen(Update.errorString()); return false; }
  mbedtls_sha256_free(&s_sha);
  s_laeuft = false;
  s_drauf = true;
  Serial.printf("[UPDATE] waechter-%d geprueft, %u Bytes\n", s_nr, (unsigned)s_bytes);
  return true;
}

const String &updateFehler() { return s_fehler; }

// Der Arduino-Kern würde eine neue Firmware sofort beim Start für gut erklären – das übernimmt updateBewaehrung()
extern "C" bool verifyRollbackLater() { return true; }

void updateBewaehrung(bool imHeimnetz) {
  static bool fertig = false;
  if (fertig) return;
  if (!aufProbe()) {
    fertig = true;
    return;
  }
  if (imHeimnetz && millis() > 20000) {
    esp_ota_mark_app_valid_cancel_rollback();
    Serial.println("[UPDATE] neue Firmware laeuft, bleibt");
    fertig = true;
  } else if (millis() > 5UL * 60UL * 1000UL) {
    Serial.println("[UPDATE] kein Heimnetz mit neuer Firmware -> zurueck zur alten");
    esp_ota_mark_app_invalid_rollback_and_reboot();
    fertig = true;                  // keine alte Firmware da
  }
}
