// FloraSpec-Kopf (EXIF) für Fotos, die die Kamera selbst speichert – reines C, ohne Arduino, damit es sich auch am
// PC testen lässt. Aufbau mit festen Stellen: Die Aufnahmezeit lässt sich später an Ort und Stelle berichtigen
// (ein paar Bytes überschreiben), ohne die Datei neu zu schreiben.
//
// Datei = FF D8 | APP1 „Exif“ (PUFFER_EXIF_LAENGE Bytes ab Dateibeginn, SOI eingerechnet) | JPEG ohne sein SOI
// Beschreibung (ImageDescription, 64 Bytes) = "planty b=<Neustart> u=<Sekunden seit Start> t=<Unix-Zeit> q=<p|e|u>"
//   q = p: Zeit kam von FloraSpec (genau), e: nach einem Neustart geschätzt, u: unbekannt (t = 0)
// DateTime und DateTimeOriginal = Ortszeit "JJJJ:MM:TT HH:MM:SS" (für Fotoprogramme)
#pragma once
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <time.h>

#define PUFFER_EXIF_LAENGE 186     // 2 (SOI) + 2 (APP1) + 2 (Länge) + 6 ("Exif\0\0") + 174 (TIFF)
#define PUFFER_TIFF 12             // TIFF-Kopf beginnt hier
#define PUFFER_BESCHREIBUNG (PUFFER_TIFF + 50)
#define PUFFER_BESCHREIBUNG_LAENGE 64
#define PUFFER_DATUM (PUFFER_TIFF + 114)
#define PUFFER_DATUM_ORIGINAL (PUFFER_TIFF + 154)

static inline void puffer_w16(uint8_t *p, uint16_t v) { p[0] = v & 0xFF; p[1] = v >> 8; }
static inline void puffer_w32(uint8_t *p, uint32_t v) { for (int i = 0; i < 4; i++) p[i] = (v >> (8 * i)) & 0xFF; }

static inline void puffer_eintrag(uint8_t *p, uint16_t tag, uint16_t typ, uint32_t anzahl, uint32_t wert) {
  puffer_w16(p, tag); puffer_w16(p + 2, typ); puffer_w32(p + 4, anzahl); puffer_w32(p + 8, wert);
}

// Zeit- und Beschreibungsfelder (auch zum Berichtigen): t = Unix-Zeit (0 = unbekannt), tz = Abstand zu UTC in s
static inline void puffer_exif_zeit(uint8_t *kopf, uint32_t boot, uint32_t uptime_s, uint32_t t, char q, int32_t tz) {
  char text[PUFFER_BESCHREIBUNG_LAENGE];
  memset(text, ' ', sizeof(text));
  int n = snprintf(text, sizeof(text), "planty b=%05lu u=%010lu t=%010lu q=%c",
                   (unsigned long)boot, (unsigned long)uptime_s, (unsigned long)t, q);
  if (n >= 0 && n < (int)sizeof(text) - 1) text[n] = ' ';
  text[sizeof(text) - 1] = 0;
  memcpy(kopf + PUFFER_BESCHREIBUNG, text, sizeof(text));
  char datum[20] = "0000:00:00 00:00:00";
  if (t) {
    time_t lokal = (time_t)t + tz;
    struct tm z;
    gmtime_r(&lokal, &z);
    snprintf(datum, sizeof(datum), "%04d:%02d:%02d %02d:%02d:%02d", z.tm_year + 1900, z.tm_mon + 1, z.tm_mday,
             z.tm_hour, z.tm_min, z.tm_sec);
  }
  memcpy(kopf + PUFFER_DATUM, datum, 20);
  memcpy(kopf + PUFFER_DATUM_ORIGINAL, datum, 20);
}

// Ganzen Kopf bauen (kopf muss PUFFER_EXIF_LAENGE Bytes haben)
static inline void puffer_exif_bauen(uint8_t *kopf, uint32_t boot, uint32_t uptime_s, uint32_t t, char q, int32_t tz) {
  memset(kopf, 0, PUFFER_EXIF_LAENGE);
  kopf[0] = 0xFF; kopf[1] = 0xD8; kopf[2] = 0xFF; kopf[3] = 0xE1;
  uint16_t laenge = PUFFER_EXIF_LAENGE - 4;                 // zählt sich selbst mit, ohne Marker und SOI
  kopf[4] = laenge >> 8; kopf[5] = laenge & 0xFF;
  memcpy(kopf + 6, "Exif\0\0", 6);
  uint8_t *t0 = kopf + PUFFER_TIFF;
  memcpy(t0, "II*\0", 4);
  puffer_w32(t0 + 4, 8);
  // IFD0 bei 8: 3 Einträge → Daten ab 8 + 2 + 36 + 4 = 50
  puffer_w16(t0 + 8, 3);
  puffer_eintrag(t0 + 10, 0x010E, 2, PUFFER_BESCHREIBUNG_LAENGE, 50);   // ImageDescription → 50..113
  puffer_eintrag(t0 + 22, 0x0132, 2, 20, 114);                          // DateTime → 114..133
  puffer_eintrag(t0 + 34, 0x8769, 4, 1, 134);                           // Exif-IFD bei 134
  puffer_w32(t0 + 46, 0);
  // Exif-IFD bei 134: 1 Eintrag → Daten ab 134 + 2 + 12 + 4 = 152 … aufgerundet auf 154 (gerade Adresse)
  puffer_w16(t0 + 134, 1);
  puffer_eintrag(t0 + 136, 0x9003, 2, 20, 154);                         // DateTimeOriginal → 154..173
  puffer_w32(t0 + 148, 0);
  puffer_exif_zeit(kopf, boot, uptime_s, t, q, tz);
}

// Kopf einer gespeicherten Datei lesen; false = keine FloraSpec-Datei
static inline int puffer_exif_lesen(const uint8_t *kopf, size_t n, uint32_t *boot, uint32_t *uptime_s, uint32_t *t, char *q) {
  if (n < PUFFER_EXIF_LAENGE || kopf[0] != 0xFF || kopf[1] != 0xD8) return 0;
  char text[PUFFER_BESCHREIBUNG_LAENGE + 1];
  memcpy(text, kopf + PUFFER_BESCHREIBUNG, PUFFER_BESCHREIBUNG_LAENGE);
  text[PUFFER_BESCHREIBUNG_LAENGE] = 0;
  unsigned long b, u, z;
  char qq;
  if (sscanf(text, "planty b=%lu u=%lu t=%lu q=%c", &b, &u, &z, &qq) != 4) return 0;
  *boot = b; *uptime_s = u; *t = z; *q = qq;
  return 1;
}
