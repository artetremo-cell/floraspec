# Baustein von FloraSpec: mehrere Sensoren an einer Kamera (ab Firmware floraspec-17 erkennt die Kamera sie selbst).
# Kein eigenständiges Modul: floraspec.py lädt alle Bausteine der Reihe nach in einen gemeinsamen
# Namensraum (wie früher die eine große Datei). Reihenfolge und Übersicht: bausteine/README.md
#
# Die Kamera meldet in /status eine Liste "sensoren" ([{id, typ, pin, ok, temp, rlf, druck, mv, da}]). Je Kamera gibt
# es einen Hauptsensor für Klima und einen für Boden (config "sensor_haupt"): Seine Werte laufen wie bisher in
# klima.json/boden.json (VPD, Warnungen, Display, Abgleich mit den alten Schlüsseln klima_sensor_name, sensor_ref,
# boden_trocken_mv …). sensoren_anwenden() schreibt dafür die alten Felder "temperatur"/"luftfeuchte"/"boden_mv" in
# /status nach dem Hauptsensor um – der übrige Code merkt nichts von mehreren Sensoren.
# Alle Sensoren (auch die Hauptsensoren) landen zusätzlich als Rohwerte in sensorwerte.json des Grows – für den
# Vergleich (z. B. oben/unten im Zelt). Weitere Sensoren haben eigene Namen, eigenen Abgleich und eigenes Einmessen
# (config "sensoren_extra" {id: {name, ref, trocken, nass}}). Beim Wechsel des Hauptsensors tauschen die Einstellungen
# zwischen den alten Schlüsseln und sensoren_extra.
# Zuordnung je Sensor: ganzer Durchgang / eine Pflanze (Klima-Sensoren tragen dann eigene Werte in klima.json ein,
# Feld "sensor"), „nur mitmessen“ (nur sensorwerte.json) oder Kontrolle für einen anderen Temperatur-Sensor
# (sensoren_extra[id]["kontrolle"] = Ziel). Der Zielsensor gleicht sich dann von selbst an die Kontrolle an: aus den
# gemeinsamen Messungen der letzten KONTROLLE_TAGE Tage wird seine Abgleich-Formel berechnet (statt der von Hand
# aufgenommenen Referenzpunkte). Echt geeicht ist damit nichts – aber die Sensoren sind sich einig.
SENSOREN_FIRMWARE = 17               # ab dieser Kamera-Firmware: Liste "sensoren", /sensoren/suchen
SENSOR_TYPEN = {                     # typ → (Anzeige, Art): klima = Temperatur + Luftfeuchte, temp = nur Temperatur
    "dht22": ("DHT22", "klima"), "dht11": ("DHT11", "klima"), "sht3x": ("SHT3x", "klima"), "sht4x": ("SHT4x", "klima"),
    "aht": ("AHT10/AHT20", "klima"), "bme280": ("BME280", "klima"), "bmp280": ("BMP280", "temp"),
    "ds18b20": ("DS18B20", "temp"), "analog": ("analog", "boden"),
}
# Einstellungen des Hauptsensors (alte Schlüssel) ↔ Einstellungen eines weiteren Sensors in sensoren_extra
HAUPT_SCHLUESSEL = {
    "klima": {"klima_sensor_name": "name", "klima_sensor_pflanze": "pflanze", "sensor_ref": "ref"},
    "boden": {"boden_sensor_name": "name", "boden_sensor_pflanze": "pflanze", "boden_trocken_mv": "trocken",
              "boden_nass_mv": "nass"},
}
KONTROLLE_TAGE = 7                   # gemeinsame Messungen von Sensor und Kontrolle aus diesem Zeitraum
KONTROLLE_MIN_PAARE = 3              # erst ab so vielen gemeinsamen Messungen gleicht die Kontrolle ab
_kontrolle_cache = {}


def _zahl_ok(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def sensor_liste(quelle=None):
    """Erkannte Sensoren aus /status oder kamera_info (geprüft, unbekannte Typen fallen weg)."""
    roh = (quelle if quelle is not None else kamera_info()).get("sensoren")
    if not isinstance(roh, list):
        return []
    aus = []
    for s in roh[:16]:
        if (isinstance(s, dict) and isinstance(s.get("id"), str) and re.fullmatch(r"[a-z0-9-]{3,40}", s["id"])
                and s.get("typ") in SENSOR_TYPEN):
            aus.append(s)
    return aus


def sensor_art(s):
    return SENSOR_TYPEN.get(s.get("typ"), ("", ""))[1]


def sensor_typ_text(s):
    """„DHT22 · GPIO 21“, „analog · GPIO 1“, „BME280 · I²C 41/42 (0x76)“."""
    name = SENSOR_TYPEN.get(s.get("typ"), (str(s.get("typ")), ""))[0]
    if s.get("typ") == "analog":
        name = T("sensoren.typ_analog")
    if isinstance(s.get("pin2"), int):
        try:
            adr = f'0x{int(s.get("adr") or 0):02x}'
        except (TypeError, ValueError):                  # Unsinn von der Kamera: Seite trotzdem zeigen
            adr = "?"
        return f'{name} · I²C {s.get("pin")}/{s.get("pin2")} ({adr})'
    return f'{name} · GPIO {s.get("pin")}'


def sensor_haupt(c):
    h = c.get("sensor_haupt")
    return {k: v for k, v in h.items() if isinstance(v, str)} if isinstance(h, dict) else {}


def sensor_extra(c, sid):
    e = (c.get("sensoren_extra") or {}).get(sid)
    return dict(e) if isinstance(e, dict) else {}


def sensor_einstellung(c, sid, art, feld):
    """Eine Einstellung (name, pflanze, ref, trocken, nass) – beim Hauptsensor aus den alten Schlüsseln."""
    if sensor_haupt(c).get(art) == sid:
        alt = next(k for k, v in HAUPT_SCHLUESSEL[art].items() if v == feld)
        return c.get(alt)
    return sensor_extra(c, sid).get(feld)


def sensor_name(c, s):
    art = "boden" if sensor_art(s) == "boden" else "klima"
    return sensor_einstellung(c, s["id"], art, "name") or sensor_typ_text(s)


def sensor_kontrolle_von(c, sid):
    """Der Kontrollsensor, an den sich sid angleicht (der erste, falls mehrere) – oder None."""
    haupt = set(sensor_haupt(c).values())
    for k in sorted(c.get("sensoren_extra") or {}):
        if k != sid and k not in haupt and sensor_extra(c, k).get("kontrolle") == sid:
            return k
    return None


def ist_haupt_eintrag(x, haupt):
    """Klima-Eintrag des (aktuellen) Hauptsensors? Weitere Sensoren tragen ab ihrer Zuordnung eigene Werte ein."""
    return x.get("quelle") == "kamera" and x.get("sensor", haupt) == haupt


def klima_eintrag_name(c, x):
    """Name des Sensors, von dem ein Klima-Eintrag der Kamera stammt."""
    haupt = sensor_haupt(c).get("klima")
    sid = x.get("sensor")
    if not sid or sid == haupt:
        return c.get("klima_sensor_name") or T("display.sensor_klima")
    return sensor_extra(c, sid).get("name") or sid


def klima_eintraege_markieren(sid):
    """Bisherige Sensorwerte im laufenden Grow gehören zum ersten Hauptsensor (für den Abgleich)."""
    with P().klima_sperre:
        liste = lade_klima()
        n = 0
        for x in liste:
            if x.get("quelle") == "kamera" and "sensor" not in x:
                x["sensor"] = sid
                n += 1
        if n:
            speichere_klima(liste)


def sensoren_anwenden(status):
    """/status mit Liste "sensoren": Hauptsensoren festlegen (erstmals: der jeweils erste) und die alten Felder
    temperatur/luftfeuchte/boden_* nach ihnen umschreiben (verändert status). Ohne Liste (alte Firmware): nichts."""
    if not isinstance(status, dict) or not isinstance(status.get("sensoren"), list):
        return status
    liste = sensor_liste(status)
    c = lade_config()
    haupt = sensor_haupt(c)
    neu = False
    for art in ("klima", "boden"):
        passend = [s for s in liste if sensor_art(s) == art]
        if passend and not haupt.get(art):
            haupt[art] = passend[0]["id"]
            neu = True
            if art == "klima":
                klima_eintraege_markieren(haupt[art])
            melde(f"Hauptsensor {art}: {haupt[art]}")
    if neu:
        c["sensor_haupt"] = haupt
        speichere_config(c)
    for f in ("temperatur", "luftfeuchte", "sensor_klima", "boden_mv", "boden_streuung", "boden_da"):
        status.pop(f, None)
    k = next((s for s in liste if s["id"] == haupt.get("klima")), None)
    if k and k.get("ok") is True and _zahl_ok(k.get("temp")) and _zahl_ok(k.get("rlf")):
        status.update(temperatur=float(k["temp"]), luftfeuchte=float(k["rlf"]), sensor_klima=k["id"])
    b = next((s for s in liste if s["id"] == haupt.get("boden")), None)
    if b and isinstance(b.get("mv"), int) and not isinstance(b.get("mv"), bool):
        status.update(boden_mv=b["mv"], boden_streuung=b.get("streuung") if isinstance(b.get("streuung"), int) else 0,
                      boden_da=b.get("da") is True and b.get("ok") is True)
    return status


# ------------------------------------------------------------------ Abgleich je Sensor
def sensor_formeln_manuell(c, sid):
    """Abgleich aus den von Hand aufgenommenen Referenzpunkten (ohne Kontrolle)."""
    if sensor_haupt(c).get("klima") == sid:
        return haupt_formeln_manuell(c)
    pkt = [p for p in sensor_extra(c, sid).get("ref") or [] if isinstance(p, dict)]
    f = {"temp": _abgleich_formel([(p["roh"][0], p["ref"][0]) for p in pkt], "temp")}
    hp = [(p["roh"][1], p["ref"][1]) for p in pkt if len(p["roh"]) > 1 and len(p["ref"]) > 1
          and p["roh"][1] is not None and p["ref"][1] is not None]
    f["rlf"] = _abgleich_formel(hp, "rlf")
    return f


def sensor_kontrolle_formeln(c, sid):
    """Abgleich von sid an seine Kontrolle: {"kontrolle", "paare"[, "temp"[, "rlf"]]} oder None ohne Kontrolle.
    Formeln erst ab KONTROLLE_MIN_PAARE gemeinsamen Messungen. Referenz = Kontrolle mit ihrem eigenen Abgleich."""
    kid = sensor_kontrolle_von(c, sid)
    if not kid:
        return None
    try:
        st = (P().ordner / "sensorwerte.json").stat()
        stempel = (st.st_mtime_ns, st.st_size)
    except OSError:
        return {"kontrolle": kid, "paare": 0}
    fk = sensor_formeln_manuell(c, kid)
    schluessel = (P().id, sid, kid, stempel, repr(fk), datetime.now().strftime("%Y-%m-%d %H"))
    if schluessel in _kontrolle_cache:
        return _kontrolle_cache[schluessel]
    grenze = (datetime.now() - timedelta(days=KONTROLLE_TAGE)).isoformat()
    tp, hp = [], []
    for x in lade_sensorwerte():
        if x["zeit"] < grenze:
            continue
        a, k = x["werte"].get(sid), x["werte"].get(kid)
        if not (isinstance(a, dict) and isinstance(k, dict) and _zahl_ok(a.get("t")) and _zahl_ok(k.get("t"))):
            continue
        tp.append((a["t"], fk["temp"][0] * k["t"] + fk["temp"][1]))
        if _zahl_ok(a.get("h")) and _zahl_ok(k.get("h")):
            hp.append((a["h"], fk["rlf"][0] * k["h"] + fk["rlf"][1]))
    erg = {"kontrolle": kid, "paare": len(tp)}
    if len(tp) >= KONTROLLE_MIN_PAARE:
        erg["temp"] = _abgleich_formel(tp, "temp")
        if len(hp) >= KONTROLLE_MIN_PAARE:
            erg["rlf"] = _abgleich_formel(hp, "rlf")
    if len(_kontrolle_cache) > 64:
        _kontrolle_cache.clear()
    _kontrolle_cache[schluessel] = erg
    return erg


def sensor_formeln_fuer(c, sid):
    """Abgleich eines Sensors: von Hand – außer dort, wo eine Kontrolle schon genug gemeinsame Messungen hat."""
    f = sensor_formeln_manuell(c, sid)
    auto = sensor_kontrolle_formeln(c, sid)
    if auto:
        f.update({k: auto[k] for k in ("temp", "rlf") if k in auto})
    return f


def sensor_abgleich_fuer(c, sid, temp, rlf=None):
    """Rohwerte eines beliebigen Sensors → abgeglichen (Luftfeuchte None bei Sensoren nur für Temperatur)."""
    f = sensor_formeln_fuer(c, sid)
    t = round(f["temp"][0] * float(temp) + f["temp"][1], 1)
    if rlf is None:
        return t, None
    return t, round(max(1.0, min(100.0, f["rlf"][0] * float(rlf) + f["rlf"][1])), 1)


def boden_prozent_fuer(c, sid, mv):
    if sensor_haupt(c).get("boden") == sid:
        return boden_prozent(c, mv)
    e = sensor_extra(c, sid)
    return boden_prozent({"boden_trocken_mv": e.get("trocken") or 0, "boden_nass_mv": e.get("nass") or 0}, mv)


# ------------------------------------------------------------------ Rohwerte aller Sensoren (sensorwerte.json)
def lade_sensorwerte(ordner=None):
    return [x for x in json_lesen((ordner or P().ordner) / "sensorwerte.json", [])
            if isinstance(x, dict) and isinstance(x.get("zeit"), str) and isinstance(x.get("werte"), dict)]


def sensor_rohwerte(s):
    """Ein Sensor aus /status → {"t", "h"} bzw. {"mv", "da"} – None, wenn er gerade nichts Gültiges meldet."""
    if s.get("ok") is not True:
        return None
    if sensor_art(s) == "boden":
        mv = s.get("mv")
        if isinstance(mv, int) and not isinstance(mv, bool) and 0 < mv < 4000:
            return {"mv": mv, "da": s.get("da") is True}
        return None
    t, h = s.get("temp"), s.get("rlf")
    if not _zahl_ok(t) or not -40 < t < 85:
        return None
    w = {"t": round(float(t), 1)}
    if sensor_art(s) == "klima" and _zahl_ok(h) and 0 <= h <= 100:
        w["h"] = round(float(h), 1)
    return w
