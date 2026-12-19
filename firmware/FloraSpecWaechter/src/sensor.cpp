#include "sensor.h"
#include <WiFi.h>
#include <esp_wifi.h>
#include <math.h>
#include <time.h>
#include "konfig.h"
#include "zelt.h"

// ------------------------------------------------------------------ Datenwege
// WLAN-Task (CSI-Rueckruf) -> Warteschlange -> Auswerte-Task (Kern 1)

struct Messung {
  uint32_t ms;
  int8_t rssi;
  uint8_t quelle;   // 0 = eigene Strecke (ACK vom Router), 1.. = Nachbar-Melder
  uint8_t amp[SENSOR_TRAEGER];
};

static QueueHandle_t s_queue = nullptr;
static TaskHandle_t s_task = nullptr;
static uint8_t s_bssid[6];
static volatile bool s_laeuft = false;
static portMUX_TYPE s_mux = portMUX_INITIALIZER_UNLOCKED;
static SensorWechselFn s_wechselFn = nullptr;

// Zaehler (nur grob, fuer die Anzeige)
static volatile uint32_t s_pakete = 0, s_verworfen = 0, s_ueberlauf = 0;
static volatile int8_t s_rssi = 0;
static volatile uint32_t s_csiAlle = 0, s_csiFremd = 0, s_csiKurz = 0;

// Fenster (Auswerte-Task)
static float *s_ring = nullptr;       // [s_fenster][SENSOR_TRAEGER] normierte Staerken
static int s_fenster = 0, s_ringPos = 0, s_ringAnz = 0;
static double s_sum[SENSOR_TRAEGER], s_sq[SENSOR_TRAEGER];
static uint32_t s_seitNeuRechnung = 0;
static uint32_t s_letztesPaketMs = 0;

// Ergebnisse (geschuetzt durch s_mux)
static SensorStatus s_st = {};
static uint8_t s_spektrum[SENSOR_TRAEGER];
#define VERLAUF_N 480                  // 2 min bei 4 Werten/s
static float s_verlauf[VERLAUF_N];
static uint32_t s_verlaufNr = 0;       // Folgenummer des naechsten Werts
#define EREIGNIS_N 40
static SensorEreignis s_ereignis[EREIGNIS_N];
static int s_ereignisAnz = 0, s_ereignisPos = 0;

// Bewegungslogik
static int s_ueberInFolge = 0;
static uint32_t s_letztUeberMs = 0, s_wechselMs = 0;
static float s_spitze = 0;

// Kalibrierung
#define KALIB_MAX 480
static float *s_kalib = nullptr;
static int s_kalibAnz = 0, s_kalibSoll = 0;
static volatile uint16_t s_kalibAnfrage = 0;   // Sekunden, von aussen angefordert
static volatile uint32_t s_kalibAbMs = 0;      // frühestens dann (Zeit zum Rausgehen)
static bool s_autoKalibGemacht = false;

// Paketrate: Pakete je 250-ms-Schritt, ueber 1 s gemittelt
static uint32_t s_paketeSchritt[4] = {0, 0, 0, 0};
static int s_schrittPos = 0;
static uint32_t s_paketeImSchritt = 0;

// Empfangspegel fuer den Zelt-Waechter: Summe/Anzahl je 250-ms-Schritt, Mittel ueber 12 Schritte (3 s)
#define PEGEL_SCHRITTE 12
static int32_t s_rssiSumme = 0;
static uint32_t s_rssiAnz = 0;
static int32_t s_pegelSum[PEGEL_SCHRITTE];
static uint32_t s_pegelAnz[PEGEL_SCHRITTE];
static int s_pegelPos = 0;

// Nachbar-Strecken (Auswerte-Task; Ergebnisse unter s_mux)
// Nachbar-Pakete kommen oft nur knapp ueber dem Rauschen an (-85..-90 dBm gemessen). Darum anderes Mass
// als bei der eigenen Strecke: erst je 250 ms mitteln (Rauschen ~/25), dann Schwankung dieser
// Mittelwerte ueber 2 s (8 Viertel). Bewegung (langsam) bleibt drin, weisses Rauschen faellt fast weg.
#define NB_VIERTEL 8
struct Nachbar {
  uint8_t mac[6];
  float sum[NB_VIERTEL][SENSOR_TRAEGER];   // Summe normierter Staerken je 250-ms-Viertel
  uint16_t anz[NB_VIERTEL];
  int8_t rssi;
  float pps;
};
static Nachbar s_nb[SENSOR_NACHBARN];
static volatile int s_nbAnz = 0;
static int s_viertel = 0;
static float s_nbVerlauf[SENSOR_NACHBARN][VERLAUF_N];
static volatile uint32_t s_nbPakete = 0;
// Diagnose je Nachbar: [0] = OFDM ohne HT, [1] = HT; Summe RSSI, Anzahl; Rate/MCS-Histogramm grob
volatile uint32_t g_nbDiagAnz[SENSOR_NACHBARN][2];
volatile int32_t g_nbDiagRssi[SENSOR_NACHBARN][2];
volatile uint32_t g_nbDiagRate[SENSOR_NACHBARN][32];
volatile uint32_t g_nbDiagLen[SENSOR_NACHBARN];

// ------------------------------------------------------------------ Empfang
// Messverkehr: Wir schicken ~100 leere Datenpakete (Null-Data) pro Sekunde an den Router. Er
// bestaetigt jedes mit einem ACK - immer als OFDM (6 Mbit/s), egal wie schlecht er die Verbindung
// gerade einschaetzt. Die Kanalmessung (CSI) des ACKs ist unser Messwert.
// ACKs haben keine Absenderadresse; der Mithoermodus liefert auch ACKs an andere Geraete.
// Darum: Mithoer-Rueckruf meldet den Zeitstempel jedes ACKs AN UNS, der CSI-Rueckruf ordnet ueber
// denselben Empfangszeitstempel zu (Reihenfolge der beiden Rueckrufe ist egal).

static uint8_t s_eigeneMac[6];
#define ZUORD_N 8
static uint32_t s_ackZeit[ZUORD_N];          // Zeitstempel eigener ACKs (Mithoer-Rueckruf kam zuerst)
static int s_ackPos = 0;
static Messung s_offen[ZUORD_N];             // Messungen, deren ACK-Zuordnung noch fehlt
static uint32_t s_offenZeit[ZUORD_N];
static bool s_offenBelegt[ZUORD_N];
static int s_offenPos = 0;
static volatile uint32_t s_zugeordnet = 0;

static void messungAbgeben(const Messung &m) {
  if (xQueueSend(s_queue, &m, 0) != pdTRUE) s_ueberlauf++;
  s_zugeordnet++;
}

static void csiRueckruf(void *ctx, wifi_csi_info_t *info) {
  if (!s_laeuft || !info || !info->buf) return;
  s_csiAlle++;
  if (info->len < 128) { s_csiKurz++; return; }
  static const uint8_t null6[6] = {0};
  uint8_t quelle = 0;
  if (memcmp(info->mac, null6, 6) != 0) {
    // Paket mit Absender: Messpaket eines Nachbar-Melders? (HT MCS0 oder OFDM, aber kein 11b)
    for (int i = 0; i < s_nbAnz; i++)
      if (memcmp(info->mac, s_nb[i].mac, 6) == 0) { quelle = i + 1; break; }
    if (!quelle) { s_csiFremd++; return; }
    if (info->rx_ctrl.sig_mode == 0 && info->rx_ctrl.rate < 8) { s_verworfen++; return; }
    int ht = info->rx_ctrl.sig_mode ? 1 : 0;
    g_nbDiagAnz[quelle - 1][ht]++;
    g_nbDiagRssi[quelle - 1][ht] += info->rx_ctrl.rssi;
    g_nbDiagRate[quelle - 1][(ht ? 16 + (info->rx_ctrl.mcs & 15) : (info->rx_ctrl.rate & 15))]++;
    g_nbDiagLen[quelle - 1] = info->len;
  } else if (info->rx_ctrl.sig_mode != 0 || info->rx_ctrl.rate < 8) {
    // ACKs kommen als OFDM ohne HT; 11b (DSSS) hat kein Trainingsfeld
    s_verworfen++;
    return;
  }

  Messung m;
  m.ms = millis();
  m.rssi = info->rx_ctrl.rssi;
  m.quelle = quelle;
  const int8_t *b = info->buf;   // je Unterträger: Imaginaer, Real; Reihenfolge 0..31, -32..-1
  int j = 0;
  for (int i = 2; i <= 26; i++) {   // +2..+26 (Traeger 1 kann ungueltig sein, 0 = Mitte)
    float im = b[2 * i], re = b[2 * i + 1];
    m.amp[j++] = (uint8_t)lroundf(sqrtf(re * re + im * im));
  }
  for (int i = 38; i <= 63; i++) {  // -26..-1
    float im = b[2 * i], re = b[2 * i + 1];
    m.amp[j++] = (uint8_t)lroundf(sqrtf(re * re + im * im));
  }
  if (quelle) {
    if (xQueueSend(s_queue, &m, 0) != pdTRUE) s_ueberlauf++;
    s_nbPakete++;
    return;
  }
  uint32_t ts = info->rx_ctrl.timestamp;
  for (int i = 0; i < ZUORD_N; i++)
    if (s_ackZeit[i] == ts && ts) { s_ackZeit[i] = 0; messungAbgeben(m); return; }
  s_offen[s_offenPos] = m;
  s_offenZeit[s_offenPos] = ts;
  s_offenBelegt[s_offenPos] = true;
  s_offenPos = (s_offenPos + 1) % ZUORD_N;
}

static void mithoerRueckruf(void *buf, wifi_promiscuous_pkt_type_t typ) {
  if (!s_laeuft || typ != WIFI_PKT_CTRL) return;
  const wifi_promiscuous_pkt_t *p = (const wifi_promiscuous_pkt_t *)buf;
  const uint8_t *d = p->payload;
  if (p->rx_ctrl.sig_len < 10 || d[0] != 0xD4) return;          // ACK
  if (memcmp(d + 4, s_eigeneMac, 6) != 0) return;               // an uns?
  uint32_t ts = p->rx_ctrl.timestamp;
  for (int i = 0; i < ZUORD_N; i++)
    if (s_offenBelegt[i] && s_offenZeit[i] == ts) { s_offenBelegt[i] = false; messungAbgeben(s_offen[i]); return; }
  s_ackZeit[s_ackPos] = ts;
  s_ackPos = (s_ackPos + 1) % ZUORD_N;
}

// ------------------------------------------------------------------ Null-Data (Messverkehr ohne IP)
// Leeres Datenpaket an den Router; dessen ACK kommt immer als OFDM (6 Mbit/s) und liefert die Messung.
static TaskHandle_t s_nullTask = nullptr;
static volatile uint32_t s_nullOk = 0, s_nullFehler = 0;

static void nullSendeTask(void *) {
  uint8_t f[24] = {0x48, 0x01};   // Typ Daten / Untertyp Null, ToDS=1
  uint8_t eigen[6];
  esp_wifi_get_mac(WIFI_IF_STA, eigen);
  memcpy(f + 4, s_bssid, 6);      // Empfaenger = Router
  memcpy(f + 10, eigen, 6);       // Absender = wir
  memcpy(f + 16, s_bssid, 6);     // BSSID
  TickType_t takt = xTaskGetTickCount();
  for (;;) {
    vTaskDelayUntil(&takt, pdMS_TO_TICKS(1000 / konfig.pps));
    if (!s_laeuft) continue;
    if (esp_wifi_80211_tx(WIFI_IF_STA, f, sizeof(f), true) == ESP_OK) s_nullOk++;
    else s_nullFehler++;
  }
}

// ------------------------------------------------------------------ Auswertung

static void fensterLeeren() {
  s_ringPos = s_ringAnz = 0;
  memset(s_sum, 0, sizeof(s_sum));
  memset(s_sq, 0, sizeof(s_sq));
  s_seitNeuRechnung = 0;
}

static void fensterNeuRechnen() {   // gegen schleichende Rundungsfehler
  memset(s_sum, 0, sizeof(s_sum));
  memset(s_sq, 0, sizeof(s_sq));
  for (int r = 0; r < s_ringAnz; r++) {
    int idx = (s_ringPos - 1 - r + s_fenster) % s_fenster;
    float *v = s_ring + idx * SENSOR_TRAEGER;
    for (int k = 0; k < SENSOR_TRAEGER; k++) { s_sum[k] += v[k]; s_sq[k] += (double)v[k] * v[k]; }
  }
  s_seitNeuRechnung = 0;
}

static void messungAufnehmen(const Messung &m) {
  // Pause zu lang -> altes Fenster passt nicht mehr
  if (s_letztesPaketMs && m.ms - s_letztesPaketMs > 1000) fensterLeeren();
  s_letztesPaketMs = m.ms;

  // Normieren: geteilt durch den Mittelwert -> unabhaengig von der automatischen Verstaerkung
  float mittel = 0;
  for (int k = 0; k < SENSOR_TRAEGER; k++) mittel += m.amp[k];
  mittel /= SENSOR_TRAEGER;
  if (mittel < 2) { s_verworfen++; return; }

  float *v = s_ring + s_ringPos * SENSOR_TRAEGER;
  if (s_ringAnz == s_fenster) {   // aeltesten Eintrag herausrechnen
    for (int k = 0; k < SENSOR_TRAEGER; k++) { s_sum[k] -= v[k]; s_sq[k] -= (double)v[k] * v[k]; }
  } else {
    s_ringAnz++;
  }
  for (int k = 0; k < SENSOR_TRAEGER; k++) {
    float n = m.amp[k] / mittel;
    if (n > 4) n = 4;                         // Ausreisser kappen
    v[k] = n;
    s_sum[k] += n;
    s_sq[k] += (double)n * n;
  }
  s_ringPos = (s_ringPos + 1) % s_fenster;
  if (++s_seitNeuRechnung >= 4000) fensterNeuRechnen();

  s_pakete++;
  s_paketeImSchritt++;
  s_rssi = m.rssi;
  s_rssiSumme += m.rssi;
  s_rssiAnz++;
  portENTER_CRITICAL(&s_mux);
  memcpy(s_spektrum, m.amp, SENSOR_TRAEGER);
  portEXIT_CRITICAL(&s_mux);
}

static void nachbarAufnehmen(const Messung &m) {
  Nachbar &nb = s_nb[m.quelle - 1];
  float mittel = 0;
  for (int k = 0; k < SENSOR_TRAEGER; k++) mittel += m.amp[k];
  mittel /= SENSOR_TRAEGER;
  if (mittel < 2) return;
  float *su = nb.sum[s_viertel];
  for (int k = 0; k < SENSOR_TRAEGER; k++) {
    float n = m.amp[k] / mittel;
    if (n > 4) n = 4;
    su[k] += n;
  }
  nb.anz[s_viertel]++;
  nb.rssi = m.rssi;
}

// Schwankung der 250-ms-Mittelwerte ueber die letzten 8 Viertel (2 s); Viertel mit < 5 Paketen zaehlen nicht
static float nachbarWert(Nachbar &nb) {
  uint32_t n1 = 0;
  for (int i = 0; i < 4; i++) n1 += nb.anz[(s_viertel - i + NB_VIERTEL) % NB_VIERTEL];
  nb.pps = n1;
  int q[NB_VIERTEL], nq = 0;
  for (int i = 0; i < NB_VIERTEL; i++)
    if (nb.anz[i] >= 5) q[nq++] = i;
  if (nq < 5) return -1;
  double summe = 0;
  for (int k = 0; k < SENSOR_TRAEGER; k++) {
    double s = 0, sq = 0;
    for (int j = 0; j < nq; j++) {
      double m = nb.sum[q[j]][k] / nb.anz[q[j]];
      s += m;
      sq += m * m;
    }
    double mw = s / nq, var = sq / nq - mw * mw;
    if (var > 0) summe += var;
  }
  return (float)(summe / SENSOR_TRAEGER * 10000.0);
}

static float messwert() {
  if (s_ringAnz < 2) return 0;
  double n = s_ringAnz, summe = 0;
  for (int k = 0; k < SENSOR_TRAEGER; k++) {
    double m = s_sum[k] / n;
    double var = s_sq[k] / n - m * m;
    if (var > 0) summe += var;
  }
  return (float)(summe / SENSOR_TRAEGER * 10000.0);   // Skalierung nur fuer lesbare Zahlen
}

static void ereignisMerken(bool an, float spitze) {
  SensorEreignis &e = s_ereignis[s_ereignisPos];
  time_t jetzt = time(nullptr);
  e.zeit = jetzt > 1700000000 ? jetzt : 0;
  e.uptimeS = millis() / 1000;
  e.an = an;
  e.spitze = spitze;
  s_ereignisPos = (s_ereignisPos + 1) % EREIGNIS_N;
  if (s_ereignisAnz < EREIGNIS_N) s_ereignisAnz++;
}

static void schrittAuswerten() {   // alle 250 ms
  uint32_t ms = millis();
  // Paketrate
  s_paketeSchritt[s_schrittPos] = s_paketeImSchritt;
  s_paketeImSchritt = 0;
  s_schrittPos = (s_schrittPos + 1) % 4;
  float pps = s_paketeSchritt[0] + s_paketeSchritt[1] + s_paketeSchritt[2] + s_paketeSchritt[3];

  // Zelt-Waechter: Pegel ueber 3 s (braucht mind. 30 % der Soll-Messungen)
  s_pegelSum[s_pegelPos] = s_rssiSumme;
  s_pegelAnz[s_pegelPos] = s_rssiAnz;
  s_pegelPos = (s_pegelPos + 1) % PEGEL_SCHRITTE;
  s_rssiSumme = 0;
  s_rssiAnz = 0;
  {
    int64_t su = 0;
    uint32_t an = 0;
    for (int i = 0; i < PEGEL_SCHRITTE; i++) { su += s_pegelSum[i]; an += s_pegelAnz[i]; }
    bool ok = an >= (uint32_t)(konfig.pps * 3 * 0.3f);
    zeltSchritt(an ? (float)su / an : 0, ok, s_bssid);
  }

  float wert = messwert();
  float schwelle = konfigSchwelle();
  SensorZustand z;
  bool bereit = s_ringAnz >= s_fenster * 7 / 10;

  // Kalibrierung angefordert?
  if (s_kalibAnfrage && (int32_t)(ms - s_kalibAbMs) >= 0) {
    s_kalibSoll = min((int)s_kalibAnfrage * 4, KALIB_MAX);
    s_kalibAnz = 0;
    s_kalibAnfrage = 0;
    Serial.printf("[SENSOR] Kalibrierung %d s\n", s_kalibSoll / 4);
  }
  // erste Inbetriebnahme: automatisch kalibrieren, sobald Daten fliessen
  if (!s_autoKalibGemacht && konfig.ruhewert <= 0 && bereit && !s_kalibSoll && ms > 15000) {
    s_autoKalibGemacht = true;
    s_kalibSoll = 20 * 4;
    s_kalibAnz = 0;
    Serial.println("[SENSOR] noch nicht kalibriert -> automatische Kalibrierung (20 s)");
  }

  if (pps < konfig.pps * 0.3f) {
    z = SZ_ZU_WENIG;
  } else if (!bereit) {
    z = SZ_START;
  } else if (s_kalibSoll) {
    z = SZ_KALIBRIERT;
    s_kalib[s_kalibAnz++] = wert;
    if (s_kalibAnz >= s_kalibSoll) {
      // Ruhewert = Median der Messungen im leeren Raum (robust gegen einzelne Ausreisser)
      std::sort(s_kalib, s_kalib + s_kalibAnz);
      float median = s_kalib[s_kalibAnz / 2];
      konfig.ruhewert = max(median, 0.05f);
      konfig.schwelleFest = 0;   // neu kalibriert = Schwelle wieder automatisch
      konfigSpeichern();
      Serial.printf("[SENSOR] kalibriert: Ruhewert %.3f (min %.3f, 95 %% %.3f, max %.3f), Schwelle %.3f\n",
                    konfig.ruhewert, s_kalib[0], s_kalib[(s_kalibAnz * 95) / 100], s_kalib[s_kalibAnz - 1],
                    konfigSchwelle());
      s_kalibSoll = 0;
      s_ueberInFolge = 0;
    }
  } else if (schwelle <= 0) {
    z = SZ_START;
  } else {
    z = SZ_RUHE;
  }

  // Bewegungslogik (nur mit Schwelle und genug Daten)
  bool bewegungAlt = s_st.bewegung, bewegung = bewegungAlt;
  if (z == SZ_RUHE) {
    if (wert > schwelle) {
      s_letztUeberMs = ms;
      if (++s_ueberInFolge >= 2) bewegung = true;   // 2 Schritte in Folge = 0,5 s
    } else {
      s_ueberInFolge = 0;
    }
    if (bewegung && ms - s_letztUeberMs > (uint32_t)konfig.nachlauf * 1000UL) bewegung = false;
    if (bewegung) {
      z = SZ_BEWEGUNG;
      if (wert > s_spitze) s_spitze = wert;
    }
  } else if (z != SZ_START) {
    // waehrend Kalibrierung / Datenmangel keine Meldung
    bewegung = false;
    s_ueberInFolge = 0;
  }

  if (bewegung != bewegungAlt) {
    s_wechselMs = ms;
    ereignisMerken(bewegung, bewegung ? wert : s_spitze);
    if (bewegung) s_spitze = wert;
    Serial.printf("[SENSOR] %s (Wert %.2f, Schwelle %.2f)\n", bewegung ? "BEWEGUNG" : "ruhig", wert, schwelle);
  }

  portENTER_CRITICAL(&s_mux);
  s_st.zustand = z;
  if (bewegung && !bewegungAlt) s_st.bewegungenHeute++;
  s_st.bewegung = bewegung;
  s_st.wert = wert;
  s_st.schwelle = schwelle;
  s_st.pps = pps;
  s_st.kalibFortschritt = s_kalibSoll ? (uint8_t)(s_kalibAnz * 100 / s_kalibSoll) : 0;
  s_verlauf[s_verlaufNr % VERLAUF_N] = wert;
  portEXIT_CRITICAL(&s_mux);

  // Nachbar-Strecken: Wert ueber die letzten 4 Viertel, dann naechstes Viertel leeren
  float nbWert[SENSOR_NACHBARN];
  int nbAnz = s_nbAnz;
  for (int i = 0; i < nbAnz; i++) nbWert[i] = nachbarWert(s_nb[i]);
  s_viertel = (s_viertel + 1) % NB_VIERTEL;
  for (int i = 0; i < nbAnz; i++) {
    memset(s_nb[i].sum[s_viertel], 0, sizeof(s_nb[i].sum[0]));
    s_nb[i].anz[s_viertel] = 0;
  }
  portENTER_CRITICAL(&s_mux);
  for (int i = 0; i < SENSOR_NACHBARN; i++) s_nbVerlauf[i][s_verlaufNr % VERLAUF_N] = i < nbAnz ? nbWert[i] : -1;
  s_verlaufNr++;
  portEXIT_CRITICAL(&s_mux);

  if (bewegung != bewegungAlt && s_wechselFn) s_wechselFn(bewegung, wert);
}

static void auswerteTask(void *) {
  Messung m;
  uint32_t naechsterSchritt = millis() + 250;
  for (;;) {
    if (xQueueReceive(s_queue, &m, pdMS_TO_TICKS(20)) == pdTRUE) {
      if (s_laeuft) {
        if (m.quelle == 0) messungAufnehmen(m);
        else if (m.quelle <= s_nbAnz) nachbarAufnehmen(m);
      }
    }
    uint32_t ms = millis();
    if ((int32_t)(ms - naechsterSchritt) >= 0) {
      naechsterSchritt += 250;
      if ((int32_t)(ms - naechsterSchritt) > 1000) naechsterSchritt = ms + 250;   // nach Haengern nicht aufholen
      if (s_laeuft) schrittAuswerten();
    }
  }
}

// ------------------------------------------------------------------ oeffentlich

void sensorStart() {
  if (s_laeuft) return;
  if (!s_queue) s_queue = xQueueCreate(160, sizeof(Messung));
  if (!s_kalib) s_kalib = (float *)malloc(KALIB_MAX * sizeof(float));
  int fenster = konfig.pps;   // 1 Sekunde
  if (!s_ring || fenster != s_fenster) {
    free(s_ring);
    s_fenster = fenster;
    s_ring = (float *)malloc(sizeof(float) * s_fenster * SENSOR_TRAEGER);
  }
  if (!s_ring || !s_queue || !s_kalib) { Serial.println("[SENSOR] kein Speicher"); return; }
  fensterLeeren();
  s_letztesPaketMs = 0;
  memset(s_pegelSum, 0, sizeof(s_pegelSum));
  memset(s_pegelAnz, 0, sizeof(s_pegelAnz));
  s_rssiSumme = 0;
  s_rssiAnz = 0;
  xQueueReset(s_queue);
  if (!s_task) xTaskCreatePinnedToCore(auswerteTask, "auswertung", 4096, nullptr, 3, &s_task, 1);

  memcpy(s_bssid, WiFi.BSSID(), 6);
  konfigStation(s_bssid);              // Kalibrierung dieser Station laden (unbekannt -> neu kalibrieren)
  s_autoKalibGemacht = false;
  s_kalibSoll = s_kalibAnz = 0;
  s_ueberInFolge = 0;
  sensorNachbarnSetzen();
  wifi_csi_config_t cfg = {};
  cfg.lltf_en = true;            // nur das Legacy-Trainingsfeld: steckt in jedem OFDM-Paket
  cfg.htltf_en = false;
  cfg.stbc_htltf2_en = false;
  cfg.ltf_merge_en = false;
  cfg.channel_filter_en = false;
  cfg.manu_scale = false;
  cfg.shift = 0;
  esp_err_t e1 = esp_wifi_set_csi_config(&cfg);
  esp_err_t e2 = esp_wifi_set_csi_rx_cb(csiRueckruf, nullptr);
  esp_wifi_get_mac(WIFI_IF_STA, s_eigeneMac);
  memset(s_ackZeit, 0, sizeof(s_ackZeit));
  memset(s_offenBelegt, 0, sizeof(s_offenBelegt));
  // Mithoeren: ACKs (Steuerpakete) fuer die eigene Strecke, Datenpakete fuer die Messpakete der Nachbarn
  wifi_promiscuous_filter_t pf = {WIFI_PROMIS_FILTER_MASK_CTRL | WIFI_PROMIS_FILTER_MASK_DATA};
  esp_wifi_set_promiscuous_filter(&pf);
  wifi_promiscuous_filter_t cf = {WIFI_PROMIS_CTRL_FILTER_MASK_ACK};
  esp_wifi_set_promiscuous_ctrl_filter(&cf);
  esp_wifi_set_promiscuous_rx_cb(mithoerRueckruf);
  esp_wifi_set_promiscuous(true);
  esp_err_t e3 = esp_wifi_set_csi(true);
  if (e1 || e2 || e3) Serial.printf("[SENSOR] CSI-Fehler %d %d %d\n", e1, e2, e3);
  s_laeuft = true;
  if (!s_nullTask) xTaskCreatePinnedToCore(nullSendeTask, "nulldata", 3072, nullptr, 4, &s_nullTask, 0);
  Serial.printf("[SENSOR] gestartet, Router %02x:%02x:%02x:%02x:%02x:%02x, Kanal %d\n", s_bssid[0], s_bssid[1],
                s_bssid[2], s_bssid[3], s_bssid[4], s_bssid[5], WiFi.channel());
}

void sensorStopp() {
  if (!s_laeuft) return;
  s_laeuft = false;
  esp_wifi_set_csi(false);
  esp_wifi_set_promiscuous(false);
  portENTER_CRITICAL(&s_mux);
  s_st.zustand = SZ_AUS;
  bool war = s_st.bewegung;
  s_st.bewegung = false;
  portEXIT_CRITICAL(&s_mux);
  if (war && s_wechselFn) s_wechselFn(false, 0);
  Serial.println("[SENSOR] gestoppt");
}

void sensorTick() {
  // Router gewechselt (Mesh/Repeater)? Dann neu starten, sonst filtern wir den falschen Absender
  if (s_laeuft && memcmp(WiFi.BSSID(), s_bssid, 6) != 0) {
    Serial.println("[SENSOR] Router gewechselt -> Neustart der Messung");
    sensorStopp();
    sensorStart();
  }
  static uint32_t zaehler = 0;
  if (s_laeuft && ++zaehler % 10 == 0) {
    static uint32_t alt = 0, altCsi = 0;
    static uint32_t altNb = 0;
    Serial.printf("[SENSOR] Messungen/s %.1f (CSI %.1f, Nachbarn %.1f, gesendet %u, Fehler %u, fremd %u, verworfen %u, "
                  "Ueberlauf %u), Wert %.3f, Schwelle %.3f\n", (s_zugeordnet - alt) / 10.0f, (s_csiAlle - altCsi) / 10.0f,
                  (s_nbPakete - altNb) / 10.0f, s_nullOk, s_nullFehler, s_csiFremd, s_verworfen, s_ueberlauf, s_st.wert,
                  s_st.schwelle);
    alt = s_zugeordnet;
    altCsi = s_csiAlle;
    altNb = s_nbPakete;
  }
}

void sensorKalibrieren(uint16_t sekunden, uint16_t warten) {
  s_kalibAnfrage = 0;
  s_kalibAbMs = millis() + min<uint32_t>(warten, 300) * 1000UL;
  s_kalibAnfrage = constrain(sekunden, 5, 120);
}

void sensorStatus(SensorStatus &s) {
  portENTER_CRITICAL(&s_mux);
  s = s_st;
  portEXIT_CRITICAL(&s_mux);
  s.pakete = s_pakete;
  s.gesendet = s_nullOk;
  s.rssi = s_rssi;
  int32_t rest = (int32_t)(s_kalibAbMs - millis());
  s.kalibWartenS = s_kalibAnfrage && rest > 0 ? (rest + 999) / 1000 : 0;
  s.seitAenderungS = (millis() - s_wechselMs) / 1000;
  if (!s_laeuft) s.zustand = SZ_AUS;
}

int sensorSpektrum(uint8_t *aus, int max) {
  int n = min(max, SENSOR_TRAEGER);
  portENTER_CRITICAL(&s_mux);
  memcpy(aus, s_spektrum, n);
  portEXIT_CRITICAL(&s_mux);
  return n;
}

static uint32_t verlaufStart(uint32_t seit, int max, uint32_t ende) {
  uint32_t start = seit + 1;
  if (seit == 0 || ende - start > VERLAUF_N) start = ende > VERLAUF_N ? ende - VERLAUF_N : 0;
  if (ende - start > (uint32_t)max) start = ende - max;
  return start;
}

int sensorVerlauf(uint32_t seit, float *werte, int max, uint32_t &letzteNr) {
  portENTER_CRITICAL(&s_mux);
  uint32_t ende = s_verlaufNr;   // naechste Nummer
  int n = 0;
  for (uint32_t i = verlaufStart(seit, max, ende); i < ende; i++) werte[n++] = s_verlauf[i % VERLAUF_N];
  portEXIT_CRITICAL(&s_mux);
  letzteNr = ende ? ende - 1 : 0;
  return n;
}

int sensorNachbarVerlauf(int nb, uint32_t seit, float *werte, int max) {
  if (nb < 0 || nb >= SENSOR_NACHBARN) return 0;
  portENTER_CRITICAL(&s_mux);
  uint32_t ende = s_verlaufNr;
  int n = 0;
  for (uint32_t i = verlaufStart(seit, max, ende); i < ende; i++) werte[n++] = s_nbVerlauf[nb][i % VERLAUF_N];
  portEXIT_CRITICAL(&s_mux);
  return n;
}

void sensorNachbarnSetzen() {
  // Liste aus konfig.nachbarn; waehrenddessen nichts zuordnen
  int alt = s_nbAnz;
  s_nbAnz = 0;
  delay(30);
  uint8_t eigen[6];
  esp_wifi_get_mac(WIFI_IF_STA, eigen);
  int n = 0;
  String rest = konfig.nachbarn;
  while (rest.length() && n < SENSOR_NACHBARN) {
    int k = rest.indexOf(',');
    String t = k < 0 ? rest : rest.substring(0, k);
    rest = k < 0 ? "" : rest.substring(k + 1);
    t.trim();
    t.toLowerCase();
    uint8_t mac[6];
    if (!macLesen(t, mac) || memcmp(mac, eigen, 6) == 0) continue;
    memset(&s_nb[n], 0, sizeof(Nachbar));
    memcpy(s_nb[n].mac, mac, 6);
    n++;
  }
  portENTER_CRITICAL(&s_mux);
  for (int i = 0; i < SENSOR_NACHBARN; i++)
    for (int j = 0; j < VERLAUF_N; j++) s_nbVerlauf[i][j] = -1;
  portEXIT_CRITICAL(&s_mux);
  s_nbAnz = n;
  if (n != alt || n) Serial.printf("[SENSOR] %d Nachbar-Melder\n", n);
}

int sensorNachbarAnzahl() { return s_nbAnz; }

void sensorNachbarInfo(int i, uint8_t *mac, float &pps, int8_t &rssi) {
  memcpy(mac, s_nb[i].mac, 6);
  pps = s_nb[i].pps;
  rssi = s_nb[i].rssi;
}

const uint8_t *sensorStation() { return s_bssid; }

int sensorEreignisse(SensorEreignis *aus, int max) {
  portENTER_CRITICAL(&s_mux);
  int n = min(max, s_ereignisAnz);
  for (int i = 0; i < n; i++) aus[i] = s_ereignis[(s_ereignisPos - 1 - i + EREIGNIS_N) % EREIGNIS_N];
  portEXIT_CRITICAL(&s_mux);
  return n;
}

void sensorBeiWechsel(SensorWechselFn fn) { s_wechselFn = fn; }
