# FloraSpec – https://github.com/artetremo-cell/floraspec (PolyForm Noncommercial 1.0.0)
"""Ampeln: grün/gelb/rot statt Prozentwerten – für die einfache Ansicht (und später Display und App).

Teil von floraspec_kern: reine Auswertung ohne Webserver, Dateien oder FloraSpec-Zustand –
läuft genauso in FloraSpec (PC/Pi) und später in der Android-App.

Drei Arten:
- BEREICH (Temperatur, Luftfeuchte, VPD, Bodenfeuchte, Lichtstunden): grün im Richtwert, gelb bis 10 % daneben,
  rot weiter daneben – immer mit ▲ (zu hoch) oder ▼ (zu niedrig). Verschlechtert wird erst, wenn der Wert eine
  Weile danebenliegt (gegen Flackern), besser wird es sofort.
- TREND (Blattzuwachs, gelbe Blätter, braune Ränder): bewertet gut/schlecht, NICHT steigt/fällt. Pro Größe ist
  fest hinterlegt, ob „mehr“ gut ist (MEHR_IST_GUT). Das Zeichen ↗ → ↘ zeigt, wohin sich der Wert bewegt.
- STATUS (Kamera, Sensor, Licht wie geplant): ✓ / ! / ✗.

Die Farbe ist nie die einzige Information: Jede Ampel hat ein Zeichen und einen Wort-Schlüssel. Texte kennt der
Kern nicht – er liefert Schlüssel ins Sprachpaket („ampel.wort.…“, „ampel.tun.…“), FloraSpec übersetzt sie.
"""
from datetime import date, datetime, timedelta

GRUEN, GELB, ROT, GRAU = "gruen", "gelb", "rot", "grau"
SCHWERE = {GRAU: 0, GRUEN: 1, GELB: 2, ROT: 3}
ZEICHEN_STATUS = {GRUEN: "✓", GELB: "!", ROT: "✗", GRAU: "–"}
HOCH, NIEDRIG = "▲", "▼"
STEIGT, STEHT, FAELLT = "↗", "→", "↘"

TOLERANZ = 0.10             # gelb bis 10 % außerhalb des Richtwerts, darüber rot
GLAETTEN_MIN = 10           # so viele Minuten muss ein Wert schlechter sein, bevor die Ampel schlechter wird
BODEN_NASS_STD = 48     # Boden zu nass zählt erst nach so vielen Stunden am Stück (nach dem Gießen ist er das immer)

# Trend: ist „mehr“ gut? (zuwachs = Blattfläche wächst; gelb/braun = Anteil verfärbter Blätter)
MEHR_IST_GUT = {"zuwachs": True, "gelb": False, "braun": False}

# Zuwachs / Stillstand (gilt in beiden Ansichten)
ZUWACHS_ERST_STD = 24       # erst nach so vielen Stunden Messung wird der Zuwachs bewertet
STILLSTAND_TAGE = 4         # so lange ohne (nennenswerten) Zuwachs → Warnung
STILLSTAND_PROZENT = 0.5    # „minimal“: im Schnitt unter so viel % Blattfläche pro Tag (einstellbar)
VERLUST_PROZENT = 0.5       # schrumpft die Blattfläche im Schnitt stärker als so viel % pro Tag: rot

# Gelbe Blätter / braune Ränder (Prozentpunkte des Bildanteils der Pflanzen)
BLATT_DEUTLICH_PP = 2.0     # mehr als so viel Zunahme in 24 h: sofort warnen
BLATT_SCHLEICHEND_PP = 0.3  # Zunahme von Tag zu Tag ab so viel gilt als „nimmt zu“ (darunter: Rauschen)
BLATT_SCHLEICHEND_TAGE = 2  # schleichende Zunahme an so vielen Tagen in Folge: warnen


def ampel(art, groesse, stufe, zeichen, wort, tun=None, wert=None, **mehr):
    """Eine Ampel als dict – überall dasselbe Format (auch für Display und App):
    art: "bereich" | "trend" | "status"; groesse: z. B. "temp"; stufe: gruen/gelb/rot/grau;
    zeichen: ▲ ▼ ✓ ↗ … ; wort: Schlüssel-Teil für „ampel.wort.<wort>“;
    tun: Schlüssel-Teil für „ampel.tun.<tun>“ (Was ist zu tun?) oder None, wenn nichts zu tun ist."""
    a = {"art": art, "groesse": groesse, "stufe": stufe, "zeichen": zeichen, "wort": wort, "tun": tun, "wert": wert}
    a.update(mehr)
    return a


# ------------------------------------------------------------------ BEREICH
def toleranz(ziel, anteil=TOLERANZ):
    """Wie weit „knapp daneben“ reicht: 10 % der jeweiligen Grenze, aber mindestens 10 % der Breite des Bereichs
    (sonst wäre bei Grenzen nahe 0 – VPD 0,1 kPa, Winterruhe 0 °C – schon ein Hauch daneben rot)."""
    lo, hi = ziel
    breite = abs(hi - lo) * anteil
    return max(abs(lo) * anteil, breite), max(abs(hi) * anteil, breite)


def bereich_stufe(wert, ziel, anteil=TOLERANZ):
    """(stufe, zeichen) eines Werts gegenüber dem Richtwert (von, bis). Kein Richtwert → grau."""
    if wert is None or not ziel:
        return GRAU, ""
    lo, hi = ziel
    t_lo, t_hi = toleranz(ziel, anteil)
    if wert > hi:
        return (GELB if wert - hi <= t_hi else ROT), HOCH
    if wert < lo:
        return (GELB if lo - wert <= t_lo else ROT), NIEDRIG
    return GRUEN, "✓"


def bereich_geglaettet(werte, ziel, minuten=GLAETTEN_MIN, anteil=TOLERANZ, minuten_hoch=None):
    """werte: [(zeit, wert)] aufsteigend (zeit: datetime oder ISO-Text). Ergebnis (stufe, zeichen, letzter Wert).
    Die Ampel zeigt die schlechteste Stufe, bei der die Werte schon seit mindestens `minuten` ohne Unterbrechung
    mindestens so schlecht sind (erster schlechter Wert ≥ `minuten` vor dem neuesten). Ein einzelner Ausreißer
    springt also nicht um, bei seltenen Messungen braucht es zwei in Folge. Besser wird sie sofort.
    Das Zeichen (▲/▼) kommt vom neuesten Wert. minuten_hoch: eigene Wartezeit, wenn der Wert zu HOCH ist (Boden nach
    dem Gießen)."""
    werte = [(_zeit(z), w) for z, w in werte if w is not None]
    if not werte:
        return GRAU, "", None
    letzt_zeit, letzt = werte[-1]
    stufe, zeichen = bereich_stufe(letzt, ziel, anteil)
    if stufe in (GRUEN, GRAU):
        return stufe, zeichen, letzt
    if zeichen == HOCH and minuten_hoch is not None:
        minuten = minuten_hoch
    schwere = [(z, SCHWERE[bereich_stufe(w, ziel, anteil)[0]]) for z, w in werte]
    for kandidat in (ROT, GELB):
        if SCHWERE[kandidat] > SCHWERE[stufe]:
            continue
        beginn = None
        for z, s in reversed(schwere):
            if s < SCHWERE[kandidat]:
                break
            beginn = z
        if beginn is not None and letzt_zeit - beginn >= timedelta(minutes=minuten):
            return kandidat, zeichen, letzt
    return GRUEN, "✓", letzt


def bereich_ampel(groesse, werte, ziel, minuten=GLAETTEN_MIN, anteil=TOLERANZ, minuten_hoch=None):
    """Ampel für temp, rlf, vpd, boden, licht. tun-Schlüssel: „<groesse>_hoch“ / „<groesse>_niedrig“.
    Boden: zu nass erst nach BODEN_NASS_STD am Stück (vorher grün „frisch gegossen“)."""
    if groesse == "boden" and minuten_hoch is None:
        minuten_hoch = BODEN_NASS_STD * 60
    stufe, zeichen, letzt = bereich_geglaettet(werte, ziel, minuten, anteil, minuten_hoch)
    if stufe == GRAU:
        return ampel("bereich", groesse, GRAU, "–", "kein_wert" if letzt is None else "kein_richtwert", wert=letzt)
    if stufe == GRUEN:
        wartet = groesse == "boden" and bereich_stufe(letzt, ziel, anteil)[1] == HOCH   # zu nass, noch keine 48 Std.
        return ampel("bereich", groesse, GRUEN, "✓", "gegossen" if wartet else "passt", wert=letzt, ziel=list(ziel))
    richtung = "hoch" if zeichen == HOCH else "niedrig"
    return ampel("bereich", groesse, stufe, zeichen, "zu_" + richtung, f"{groesse}_{richtung}", wert=letzt,
                 ziel=list(ziel))


# ------------------------------------------------------------------ TREND
def trend_zeichen(aenderung, schwelle):
    if aenderung is None:
        return STEHT
    if aenderung > schwelle:
        return STEIGT
    if aenderung < -schwelle:
        return FAELLT
    return STEHT


def trend_stufe(groesse, aenderung, schwelle):
    """gut/schlecht nach MEHR_IST_GUT: wird besser = grün, steht = gelb, wird schlechter = rot."""
    zeichen = trend_zeichen(aenderung, schwelle)
    if zeichen == STEHT:
        return GELB, zeichen
    besser = (zeichen == STEIGT) == MEHR_IST_GUT[groesse]
    return (GRUEN if besser else ROT), zeichen


def zuwachs_ampel(tage, gemessen_seit=None, jetzt=None, ruhephase=False, stillstand=STILLSTAND_PROZENT,
                  stillstand_tage=STILLSTAND_TAGE):
    """Ampel „Wachstum“ aus den Tageswerten (wachstum.tageswerte, mit "basis" = Beschnitt-Ausgleich).
    grün ↗ wächst, gelb → steht (unter `stillstand` % pro Tag), rot ↘ schrumpft (Blattverlust).
    gemessen_seit: erstes gewertetes Foto – vorher als 24 h: grau („noch zu früh“).
    ruhephase: Stillstand ist laut Profil normal → steht = grün, schrumpft = gelb, keine Warnung."""
    jetzt = _zeit(jetzt) if jetzt else datetime.now()
    if gemessen_seit is None or jetzt - _zeit(gemessen_seit) < timedelta(hours=ZUWACHS_ERST_STD) or len(tage) < 2:
        return ampel("trend", "zuwachs", GRAU, "…", "zu_frueh")
    # Ø der letzten (bis zu) 2 Tage – ein einzelner Tag schwankt zu sehr
    schnitt = durchschnitt_seit(tage, 2)
    if schnitt is None:
        return ampel("trend", "zuwachs", GRAU, "…", "zu_frueh")
    still = stillstand_pruefen(tage, stillstand, stillstand_tage)
    if schnitt >= stillstand:
        stufe, zeichen, wort, tun = GRUEN, STEIGT, "waechst", None
    elif schnitt > -VERLUST_PROZENT:
        stufe, zeichen, wort, tun = GELB, STEHT, "steht", ("zuwachs_steht" if still else None)
    else:
        stufe, zeichen, wort, tun = ROT, FAELLT, "schrumpft", "zuwachs_schrumpft"
    if ruhephase:
        if stufe == GELB:
            stufe, wort, tun = GRUEN, "ruht", None
        elif stufe == ROT:
            stufe, tun = GELB, None
        still = False
    # steht erst kurz (noch keine STILLSTAND_TAGE): gelb, aber noch nichts zu tun – beobachten
    return ampel("trend", "zuwachs", stufe, zeichen, wort, tun, wert=round(schnitt, 2), stillstand=still)


def durchschnitt_seit(tage, n_tage):
    """Ø Wachstum pro Tag in % über die letzten n_tage (Kalendertage) – mit Beschnitt-Ausgleich („basis“)."""
    b = lambda t: t.get("basis", t["flaeche"])
    if len(tage) < 2:
        return None
    ende = tage[-1]
    stichtag = date.fromisoformat(ende["tag"]) - timedelta(days=n_tage)
    vorher = [t for t in tage[:-1] if date.fromisoformat(t["tag"]) >= stichtag] or [tage[-2]]
    start = vorher[0]
    n = (date.fromisoformat(ende["tag"]) - date.fromisoformat(start["tag"])).days
    if n <= 0 or b(start) <= 0:
        return None
    return ((b(ende) / b(start)) ** (1 / n) - 1) * 100


def stillstand_pruefen(tage, stillstand=STILLSTAND_PROZENT, stillstand_tage=STILLSTAND_TAGE):
    """True, wenn der Zuwachs über die letzten `stillstand_tage` Tage im Schnitt unter `stillstand` % pro Tag liegt.
    Braucht Tageswerte, die mindestens so viele Tage zurückreichen (sonst False)."""
    b = lambda t: t.get("basis", t["flaeche"])
    if len(tage) < 2:
        return False
    ende = date.fromisoformat(tage[-1]["tag"])
    start = next((t for t in reversed(tage[:-1])
                  if (ende - date.fromisoformat(t["tag"])).days >= stillstand_tage), None)
    if not start or b(start) <= 0:
        return False
    n = (ende - date.fromisoformat(start["tag"])).days
    schnitt = ((b(tage[-1]) / b(start)) ** (1 / n) - 1) * 100
    return schnitt < stillstand


def blatt_ampel(groesse, werte, jetzt=None):
    """Ampel für gelbe Blätter / braune Ränder aus [(zeit, Prozent)] aufsteigend. Vergleicht den Stand jetzt
    (Median der letzten 3 Werte) mit dem vor 24 h. Nimmt der Anteil zu: rot ↗, nimmt ab: grün ↘, steht: gelb –
    außer es ist (fast) nichts verfärbt: dann grün."""
    werte = [(_zeit(z), w) for z, w in werte if w is not None]
    if len(werte) < 3:
        return ampel("trend", groesse, GRAU, "…", "zu_frueh")
    jetzt_w = _median([w for _, w in werte[-3:]])
    vorher = _wert_vor(werte, timedelta(hours=24))
    if vorher is None:
        return ampel("trend", groesse, GRAU, "…", "zu_frueh", wert=round(jetzt_w, 2))
    aenderung = jetzt_w - vorher
    stufe, zeichen = trend_stufe(groesse, aenderung, BLATT_SCHLEICHEND_PP)
    if stufe == GELB and jetzt_w < 1.0:
        stufe = GRUEN                        # kaum Verfärbung und keine Zunahme: alles gut
    wort = {GRUEN: "gesund" if zeichen != FAELLT else "besser", GELB: "steht", ROT: "nimmt_zu"}[stufe]
    tun = f"{groesse}_nimmt_zu" if stufe == ROT else None
    return ampel("trend", groesse, stufe, zeichen, wort, tun, wert=round(jetzt_w, 2), aenderung=round(aenderung, 2))


def blatt_zunahme(werte, tage):
    """Warnung für gelbe Blätter / braune Ränder (gilt in beiden Ansichten):
    werte: [(zeit, Prozent)] aufsteigend (einzelne Fotos), tage: [(tag, Median-Prozent)] aufsteigend.
    "deutlich" – mehr als BLATT_DEUTLICH_PP Prozentpunkte Zunahme in 24 h (Median der letzten 3 Fotos gegen den
    Stand vor 24 h); "schleichend" – an BLATT_SCHLEICHEND_TAGE Tagen in Folge mehr als BLATT_SCHLEICHEND_PP
    gegenüber dem Vortag; sonst None."""
    werte = [(_zeit(z), w) for z, w in werte if w is not None]
    if len(werte) >= 3:
        jetzt_w = _median([w for _, w in werte[-3:]])
        vorher = _wert_vor(werte, timedelta(hours=24))
        if vorher is not None and jetzt_w - vorher > BLATT_DEUTLICH_PP:
            return "deutlich"
    tage = [(t, w) for t, w in tage if w is not None]
    n = BLATT_SCHLEICHEND_TAGE
    if len(tage) >= n + 1:
        letzte = tage[-(n + 1):]
        luecke = (date.fromisoformat(str(letzte[-1][0])[:10]) - date.fromisoformat(str(letzte[0][0])[:10])).days
        if luecke == n and all(b[1] - a[1] > BLATT_SCHLEICHEND_PP for a, b in zip(letzte, letzte[1:])):
            return "schleichend"
    return None


# ------------------------------------------------------------------ STATUS
def status_ampel(groesse, zustand, wort=None, tun=None):
    """zustand: "ok" | "warnung" | "fehler" | None (unbekannt). groesse z. B. "kamera", "sensor", "licht"."""
    stufe = {"ok": GRUEN, "warnung": GELB, "fehler": ROT}.get(zustand, GRAU)
    standard = {GRUEN: "ok", GELB: "pruefen", ROT: "fehler", GRAU: "unbekannt"}[stufe]
    return ampel("status", groesse, stufe, ZEICHEN_STATUS[stufe], wort or standard,
                 tun if stufe in (GELB, ROT) else None)


# ------------------------------------------------------------------ Zusammenfassen
def gesamt_stufe(ampeln):
    """Schlechteste Stufe aller Ampeln (grau zählt nicht; nur graue → grau)."""
    stufen = [a["stufe"] for a in ampeln if a and a["stufe"] != GRAU]
    return max(stufen, key=SCHWERE.get) if stufen else GRAU


def was_tun(ampeln):
    """Schlüssel „Was ist zu tun?“ aller Ampeln mit Handlungsbedarf, rot vor gelb, ohne doppelte."""
    liste = sorted((a for a in ampeln if a and a.get("tun") and a["stufe"] in (GELB, ROT)),
                   key=lambda a: -SCHWERE[a["stufe"]])
    return list(dict.fromkeys(a["tun"] for a in liste))


def probleme(ampeln):
    """Ampeln, die gerade nicht grün (und nicht grau) sind – rot zuerst. Für die Sammelmeldung."""
    return sorted((a for a in ampeln if a and a["stufe"] in (GELB, ROT)), key=lambda a: -SCHWERE[a["stufe"]])


def phase_ruht(phase):
    """Ist Stillstand in dieser Profil-Phase normal (späte Blüte, Winterruhe, Reife …)? Angabe "stillstand": true."""
    return bool(phase and phase.get("stillstand"))


# ------------------------------------------------------------------ Hilfen
def _zeit(z):
    return z if isinstance(z, datetime) else datetime.fromisoformat(str(z))


def _median(liste):
    s = sorted(liste)
    m = len(s) // 2
    return s[m] if len(s) % 2 else (s[m - 1] + s[m]) / 2


def _wert_vor(werte, abstand):
    """Median der (bis zu 3) Werte rund um „neuester Zeitpunkt − abstand“ – oder None, wenn die Messung nicht so
    weit zurückreicht."""
    ziel = werte[-1][0] - abstand
    davor = [i for i, (z, _) in enumerate(werte) if z <= ziel]
    if not davor:
        return None
    i = davor[-1]
    return _median([w for _, w in werte[max(0, i - 1):i + 2]])
