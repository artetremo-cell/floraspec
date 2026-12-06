// Liest die FloraSpec-Konfiguration aus der Partition „floraspec“.
// Aufbau: "PLNT" | Version (u16) | Länge n (u32) | n Bytes Einträge | CRC32 (über alles davor)
// Eintrag: Typ (u8) | Länge (u16) | Daten. Alle Zahlen little-endian.
#include "konfig.h"
#include "esp_partition.h"

FloraSpecKonfig konfig;

static uint32_t crc32(const uint8_t *d, size_t n, uint32_t crc = 0xFFFFFFFF) {
  for (size_t i = 0; i < n; i++) {
    crc ^= d[i];
    for (int k = 0; k < 8; k++) crc = (crc >> 1) ^ (0xEDB88320 & (0 - (crc & 1)));
  }
  return crc;
}

static void textKopieren(char *ziel, size_t platz, const uint8_t *d, size_t n) {
  size_t m = n < platz - 1 ? n : platz - 1;
  memcpy(ziel, d, m);
  ziel[m] = 0;
}

static char *textNeu(const uint8_t *d, size_t n) {
  char *t = (char *)malloc(n + 1);
  if (!t) return nullptr;
  memcpy(t, d, n);
  t[n] = 0;
  return t;
}

// Kameras von vor der Umbenennung haben den Bereich noch unter dem alten Namen „planty“ in der Partitionstabelle
// (OTA ändert die Tabelle nicht) – gleiche Stelle, gleicher Inhalt.
static const esp_partition_t *konfigPartition() {
  const esp_partition_t *p = esp_partition_find_first(ESP_PARTITION_TYPE_DATA, (esp_partition_subtype_t)0x40, "floraspec");
  if (!p) p = esp_partition_find_first(ESP_PARTITION_TYPE_DATA, (esp_partition_subtype_t)0x40, "planty");  // ALT_PLANTY
  return p;
}

bool konfigLaden() {
  const esp_partition_t *p = konfigPartition();
  if (!p) return false;
  uint8_t kopf[10];
  if (esp_partition_read(p, 0, kopf, sizeof(kopf)) != ESP_OK || memcmp(kopf, "PLNT", 4)) return false;
  uint16_t version = kopf[4] | (kopf[5] << 8);
  uint32_t n = kopf[6] | (kopf[7] << 8) | (kopf[8] << 16) | ((uint32_t)kopf[9] << 24);
  if (version != 1 || n > p->size - 14) return false;
  uint8_t *b = (uint8_t *)malloc(n + 4);
  if (!b) return false;
  bool gut = esp_partition_read(p, 10, b, n + 4) == ESP_OK;
  uint32_t soll = b[n] | (b[n + 1] << 8) | (b[n + 2] << 16) | ((uint32_t)b[n + 3] << 24);
  gut = gut && ((crc32(b, n, crc32(kopf, sizeof(kopf))) ^ 0xFFFFFFFF) == soll);
  bool hashDa = false;
  for (size_t i = 0; gut && i + 3 <= n;) {
    uint8_t typ = b[i];
    size_t l = b[i + 1] | (b[i + 2] << 8);
    const uint8_t *d = b + i + 3;
    if (i + 3 + l > n) { gut = false; break; }
    switch (typ) {
      case 1: textKopieren(konfig.name, sizeof(konfig.name), d, l); break;
      case 2: textKopieren(konfig.ssid, sizeof(konfig.ssid), d, l); break;
      case 3: textKopieren(konfig.wlanPasswort, sizeof(konfig.wlanPasswort), d, l); break;
      case 4: konfig.zertifikat = textNeu(d, l); break;
      case 5: konfig.schluessel = textNeu(d, l); break;
      case 6: if (l == 32) { memcpy(konfig.passwortHash, d, 32); hashDa = true; } break;
      case 7: konfig.ledsAus = l && d[0]; break;
    }
    i += 3 + l;
  }
  memset(b, 0, n + 4);              // Geheimnisse nicht länger als nötig im Speicher
  free(b);
  konfig.ok = gut && hashDa && konfig.zertifikat && konfig.schluessel && konfig.ssid[0];
  return konfig.ok;
}

bool konfigSchreiben(const uint8_t *eintraege, size_t n) {
  const esp_partition_t *p = konfigPartition();
  if (!p || n + 14 > p->size) return false;
  uint8_t *b = (uint8_t *)malloc(n + 14);
  if (!b) return false;
  memcpy(b, "PLNT", 4);
  b[4] = 1; b[5] = 0;
  for (int i = 0; i < 4; i++) b[6 + i] = (n >> (8 * i)) & 0xFF;
  memcpy(b + 10, eintraege, n);
  uint32_t crc = crc32(b, n + 10) ^ 0xFFFFFFFF;
  for (int i = 0; i < 4; i++) b[n + 10 + i] = (crc >> (8 * i)) & 0xFF;
  bool ok = esp_partition_erase_range(p, 0, p->size) == ESP_OK && esp_partition_write(p, 0, b, n + 14) == ESP_OK;
  memset(b, 0, n + 14);
  free(b);
  return ok;
}

bool konfigLoeschen() {
  const esp_partition_t *p = konfigPartition();
  return p && esp_partition_erase_range(p, 0, p->size) == ESP_OK;
}
