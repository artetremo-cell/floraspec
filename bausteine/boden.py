# Baustein von FloraSpec: Sensoren an der Kamera (ab Firmware floraspec-14) – Bodenfeuchte, Abgleich von
# Temperatur/Luftfeuchte über Referenzpunkte – und Messwerte aus dem Kameraspeicher.
# Kein eigenständiges Modul: floraspec.py lädt alle Bausteine der Reihe nach in einen gemeinsamen
# Namensraum (wie früher die eine große Datei). Reihenfolge und Übersicht: bausteine/README.md

BODEN_ALT_STD = 6                     # älterer Wert: Hinweis
BODEN_MIN_ABSTAND_MV = 200            # trocken und nass müssen sich so weit unterscheiden


def lade_boden(ordner=None):
    return [x for x in json_lesen((ordner or P().ordner) / "boden.json", []) if isinstance(x, dict) and "mv" in x]


def boden_prozent(c, mv):
    """0–100 nach dem Einmessen, sonst None."""
    tr, na = c.get("boden_trocken_mv") or 0, c.get("boden_nass_mv") or 0
    if not tr or not na or tr - na < BODEN_MIN_ABSTAND_MV or mv is None:
        return None
    return max(0.0, min(100.0, (tr - mv) / (tr - na) * 100))


SENSOR_SPANNE = {"temp": 3.0, "rlf": 10.0}      # so weit müssen Rohwerte auseinander liegen für eine Gerade


def _abgleich_formel(punkte, art):
    """[(roh, ref)] → (steigung, versatz)."""
    if not punkte:
        return 1.0, 0.0
    versatz = sum(ref - roh for roh, ref in punkte) / len(punkte)
    rohe = [roh for roh, _ in punkte]
    if len(punkte) < 2 or max(rohe) - min(rohe) < SENSOR_SPANNE[art]:
        return 1.0, versatz
    mx, my = sum(rohe) / len(punkte), sum(ref for _, ref in punkte) / len(punkte)
    sxx = sum((r - mx) ** 2 for r in rohe)
    m = sum((roh - mx) * (ref - my) for roh, ref in punkte) / sxx
    if not 0.7 <= m <= 1.3:
        return 1.0, versatz
    return m, my - m * mx


def haupt_formeln_manuell(c):
    """Abgleich des Hauptsensors aus seinen Referenzpunkten (sensor_ref)."""
    pkt = [p for p in c.get("sensor_ref") or [] if isinstance(p, dict)]
    return {art: _abgleich_formel([(p["roh"][i], p["ref"][i]) for p in pkt], art) for i, art in enumerate(("temp", "rlf"))}


def sensor_formeln(c):
    """Abgleich des Hauptsensors – mit Kontrollsensor (sensoren.py) aus den gemeinsamen Messungen."""
    haupt = sensor_haupt(c).get("klima")
    return sensor_formeln_fuer(c, haupt) if haupt else haupt_formeln_manuell(c)


def sensor_abgleich(c, temp, rlf):
    """Rohwerte des Sensors an der Kamera → abgeglichene Werte (gerundet, Luftfeuchte 1–100)."""
    f = sensor_formeln(c)
    t = f["temp"][0] * float(temp) + f["temp"][1]
    h = f["rlf"][0] * float(rlf) + f["rlf"][1]
    return round(t, 1), round(max(1.0, min(100.0, h)), 1)


def sensor_pflanze(c, art):
    """Pflanze Nr. (1…), der der Sensor „klima“ oder „boden“ zugeordnet ist – 0 = ganzer Grow / keine Angabe."""
    try:
        nr = int(c.get(f"{art}_sensor_pflanze") or 0)
    except (TypeError, ValueError):
        return 0
    return nr if 0 <= nr <= len(c.get("pflanzen") or []) else 0
