#include "zelt.h"
#include <time.h>
#include <algorithm>
#include "konfig.h"

static portMUX_TYPE s_mux = portMUX_INITIALIZER_UNLOCKED;
static ZeltStatus s_st = {};
static ZeltWechselFn s_wechselFn = nullptr;
static uint32_t s_wechselMs = 0, s_offenSeitMs = 0;
static uint32_t s_jenseitsMs = 0;   // seit wann der Pegel auf der anderen Seite der Schwelle liegt (0 = nicht)
static float s_zuDrift = 0;         // nachgeführter Pegel „zu“ (0 = noch aus konfig übernehmen)

// Anlernen
#define LERN_MAX 240   // 60 s bei 4 Werten/s
static float s_lern[LERN_MAX];
static int s_lernAnz = 0, s_lernSoll = 0;
static volatile uint16_t s_lernAnfrage = 0;
static volatile bool s_lernAufAnfrage = false;
static bool s_lernAuf = false;

#define EREIGNIS_N 30
static ZeltEreignis s_ereignis[EREIGNIS_N];
static int s_ereignisAnz = 0, s_ereignisPos = 0;

static const float ANNAHME_ABSTAND = 4.0f;   // dB, wenn „auf“ noch nicht angelernt
static const float AUF_AB = 0.6f, ZU_UNTER = 0.4f;

const char *zeltZustandText(ZeltZustand z) {
  switch (z) {
    case ZZ_AUS: return "aus";
    case ZZ_ANLERNEN: return "anlernen";
    case ZZ_LERNT: return "lernt";
    case ZZ_STATION: return "station";
    case ZZ_KEINE_DATEN: return "keinedaten";
    case ZZ_ZU: return "zu";
    case ZZ_OFFEN: return "offen";
  }
  return "?";
}

static void ereignisMerken(bool offen, uint32_t dauerS) {
  ZeltEreignis &e = s_ereignis[s_ereignisPos];
  time_t jetzt = time(nullptr);
  e.zeit = jetzt > 1700000000 ? jetzt : 0;
  e.uptimeS = millis() / 1000;
  e.offen = offen;
  e.dauerS = dauerS;
  s_ereignisPos = (s_ereignisPos + 1) % EREIGNIS_N;
  if (s_ereignisAnz < EREIGNIS_N) s_ereignisAnz++;
}

static bool stationPasst(const uint8_t *bssid) {
  uint8_t m[6];
  if (konfig.zeltStation.isEmpty() || !macLesen(konfig.zeltStation, m)) return true;   // ohne Angabe: jede
  return memcmp(m, bssid, 6) == 0;
}

void zeltSchritt(float pegel, bool gueltig, const uint8_t *bssid) {
  uint32_t ms = millis();
  bool offenAlt = s_st.offen, offen = offenAlt;
  ZeltZustand z;

  if (s_lernAnfrage) {
    s_lernSoll = std::min((int)s_lernAnfrage * 4, LERN_MAX);
    s_lernAuf = s_lernAufAnfrage;
    s_lernAnz = 0;
    s_lernAnfrage = 0;
    Serial.printf("[ZELT] lerne \"%s\" (%d s)\n", s_lernAuf ? "auf" : "zu", s_lernSoll / 4);
  }

  if (!konfig.zeltAn && !s_lernSoll) {
    z = ZZ_AUS;
    offen = false;
  } else if (!gueltig) {
    z = s_lernSoll ? ZZ_LERNT : ZZ_KEINE_DATEN;   // Zustand „offen“ bleibt bei kurzen Aussetzern stehen
  } else if (s_lernSoll) {
    z = ZZ_LERNT;
    s_lern[s_lernAnz++] = pegel;
    if (s_lernAnz >= s_lernSoll) {
      std::sort(s_lern, s_lern + s_lernAnz);
      float median = s_lern[s_lernAnz / 2];
      if (s_lernAuf) {
        konfig.zeltAuf = median;
      } else {
        konfig.zeltZu = median;
        s_zuDrift = median;
        konfig.zeltStation = macText(bssid);
        offen = false;   // wer „zu“ anlernt, hat das Zelt zu
      }
      konfig.zeltAn = true;
      konfigSpeichern();
      Serial.printf("[ZELT] angelernt \"%s\" = %.2f dBm (Spanne %.2f .. %.2f)\n", s_lernAuf ? "auf" : "zu", median,
                    s_lern[0], s_lern[s_lernAnz - 1]);
      s_lernSoll = 0;
      s_jenseitsMs = 0;
    }
  } else if (konfig.zeltZu == 0) {
    z = ZZ_ANLERNEN;
    offen = false;
  } else if (!stationPasst(bssid)) {
    z = ZZ_STATION;
    offen = false;
  } else {
    if (s_zuDrift == 0) s_zuDrift = konfig.zeltZu;
    float zu = s_zuDrift;
    float auf = konfig.zeltAuf != 0 ? konfig.zeltAuf : zu + ANNAHME_ABSTAND;
    float abstand = auf - zu;
    if (fabsf(abstand) < 1.0f) abstand = abstand < 0 ? -1.0f : 1.0f;   // zu wenig Unterschied angelernt
    float anteil = (pegel - zu) / abstand;
    s_st.anteil = anteil;
    bool jenseits = offenAlt ? anteil < ZU_UNTER : anteil > AUF_AB;
    if (jenseits) {
      if (!s_jenseitsMs) s_jenseitsMs = ms;
      // öffnen nach zeltMin s, schließen etwas schneller (mind. 2 s)
      uint32_t noetig = offenAlt ? std::max<uint32_t>(2, konfig.zeltMin / 2) * 1000UL : konfig.zeltMin * 1000UL;
      if (ms - s_jenseitsMs >= noetig) { offen = !offenAlt; s_jenseitsMs = 0; }
    } else {
      s_jenseitsMs = 0;
    }
    // Drift: im geschlossenen, ruhigen Zustand „zu“ langsam nachführen (Zeitkonstante ~10 min)
    if (!offen && anteil < 0.3f && anteil > -0.5f) s_zuDrift += (pegel - s_zuDrift) / 2400.0f;
    z = offen ? ZZ_OFFEN : ZZ_ZU;
  }

  if (offen != offenAlt) {
    uint32_t dauer = offenAlt && s_offenSeitMs ? (ms - s_offenSeitMs) / 1000 : 0;
    if (offen) { s_offenSeitMs = ms; }
    ereignisMerken(offen, dauer);
    s_wechselMs = ms;
    Serial.printf("[ZELT] %s (Pegel %.2f dBm, zu %.2f, auf %.2f)\n", offen ? "OFFEN" : "zu", pegel, s_zuDrift,
                  konfig.zeltAuf);
  }

  portENTER_CRITICAL(&s_mux);
  if (offen && !offenAlt) s_st.oeffnungen++;
  s_st.zustand = z;
  s_st.offen = offen;
  s_st.pegel = gueltig ? pegel : 0;
  s_st.zu = s_zuDrift != 0 ? s_zuDrift : konfig.zeltZu;
  s_st.auf = konfig.zeltAuf;
  s_st.lernFortschritt = s_lernSoll ? (uint8_t)(s_lernAnz * 100 / s_lernSoll) : 0;
  s_st.lerntAuf = s_lernAuf;
  portEXIT_CRITICAL(&s_mux);

  if (offen != offenAlt && s_wechselFn) s_wechselFn(offen);
}

void zeltAnlernen(bool auf, uint16_t sekunden) {
  s_lernAufAnfrage = auf;
  s_lernAnfrage = constrain(sekunden, 3, 60);
}

void zeltStatus(ZeltStatus &s) {
  portENTER_CRITICAL(&s_mux);
  s = s_st;
  portEXIT_CRITICAL(&s_mux);
  s.seitWechselS = (millis() - s_wechselMs) / 1000;
}

int zeltEreignisse(ZeltEreignis *aus, int max) {
  portENTER_CRITICAL(&s_mux);
  int n = std::min(max, s_ereignisAnz);
  for (int i = 0; i < n; i++) aus[i] = s_ereignis[(s_ereignisPos - 1 - i + EREIGNIS_N) % EREIGNIS_N];
  portEXIT_CRITICAL(&s_mux);
  return n;
}

void zeltBeiWechsel(ZeltWechselFn fn) { s_wechselFn = fn; }

// Nach dem Ändern der Referenzen von außen (Einstellungen): Drift neu ab angelerntem Wert
void zeltReferenzNeu() { s_zuDrift = 0; s_jenseitsMs = 0; }
