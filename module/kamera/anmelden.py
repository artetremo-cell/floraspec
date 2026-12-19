# Kern-Modul „kamera“ von FloraSpec: Adressen, Fäden und Hilfe.
# Läuft im gemeinsamen Namensraum (modul.json → "bausteine"); Regeln: bausteine/README.md, Abschnitt „Kern-Module“.


# ------------------------------------------------------------------ Seiten und Bilder
def _kamera_weg(a, e):
    return a.handler.senden(T("http.kamera_weg", fehler=e), "text/plain; charset=utf-8", 502)


def _live_jpg(a):
    try:
        bild = livebild(lade_config())
        if not bild.startswith(b"\xff\xd8"):    # nur JPEG weitergeben – nie beliebige Antworten aus dem Netz
            raise ValueError("kein JPEG")
    except Exception as e:
        return _kamera_weg(a, e)
    return bild, "image/jpeg"


def _schaerfe_jpg(a):
    try:
        daten = livebild(lade_config())
        wert, hell = schaerfe_messen(daten, schaerfe_bereich(punkte_fuer()))
    except Exception as e:
        return _kamera_weg(a, e)
    return daten, "image/jpeg", [("X-FloraSpec-Schaerfe", str(wert)), ("X-FloraSpec-Helligkeit", str(hell))]


def _vorschau_jpg(a):
    cfg = lade_config()
    q = a.query
    if "test" in q:            # Testfoto mit den Werten aus dem Formular (noch nicht gespeichert)
        cfg.update(bild_werte_lesen(q.get, streng=False, sensor=kamera_info().get("sensor")))
    try:
        with P().foto_sperre:
            daten = foto_machen(cfg, 1)[0][1]
    except Exception as e:
        return _kamera_weg(a, e)
    puffer = io.BytesIO()
    Image.open(io.BytesIO(daten)).convert("RGB").resize(ANALYSE_GROESSE, Image.LANCZOS).save(puffer, "JPEG", quality=85)
    return puffer.getvalue(), "image/jpeg"


def _fokus_status(a):
    zustand = dict(AUTOFOKUS.get(P().id, {"laeuft": False, "prozent": 0, "meldung": "", "fehler": False}))
    if not zustand["laeuft"] and not zustand["fehler"]:
        zustand["wert"] = lade_config().get("fokus_wert")
    return zustand


# ------------------------------------------------------------------ Formulare
def _tauschen_post(a):
    umhaengen_starten(tausch=True)
    a.handler.umleiten(neue_kamera_ziel(P().id))


def _jetzt_post(a):
    cfg = lade_config()
    try:
        if cfg.get("modus") == "frei":          # Freecam/Tracker: ein Foto außer der Reihe (Tracker zählt gleich)
            if modul_an("freecam"):
                frei_foto()
        elif cfg["grow_laeuft"] and not pause_info():
            eine_runde()
    except Exception as e:
        melde(f"Fehler beim Foto: {e}")
    return Umleitung("/")


def _fokus_post(a):
    meldung, fehler, als_json = fokus_post(a.formular_alle)
    if als_json:
        a.handler.senden(json.dumps({"ok": not fehler, "meldung": meldung}), "application/json; charset=utf-8",
                         400 if fehler else 200)
        return None
    return seite_schaerfe(meldung, fehler)


def _kamera_update_post(a):
    try:
        kamera_update_starten(a.formular_alle, a.ip)
    except ValueError as e:
        return seite_einstellungen(kfw=(str(e), True))
    return Umleitung("/einstellungen#firmware")


def _ausrichten_post(a):
    try:
        ausrichten_speichern(a.formular_alle)
    except ValueError as e:
        return seite_ausrichten(str(e))
    return Umleitung("/")


def _neuberechnen_post(a):
    return seite_einstellungen(T("meldung.neu_messen_gestartet" if neu_messen_starten() else "meldung.neu_messen_laeuft"))


route("GET", "/bezugsmarke", lambda a: seite_bezugsmarke(), ALLE)
for _pfad, _fn, _recht in (
        ("/live.jpg", _live_jpg, ALLE), ("/vorschau.jpg", _vorschau_jpg, "einstellungen"),
        ("/schaerfe", lambda a: seite_schaerfe(), "einstellungen"), ("/schaerfe.jpg", _schaerfe_jpg, "einstellungen"),
        ("/fokus/status", _fokus_status, "einstellungen"),
        ("/umhaengen", lambda a: seite_umhaengen(), "grow"), ("/ausrichten", lambda a: seite_ausrichten(), "grow")):
    route("GET", _pfad, _fn, _recht, ebene="kamera")
for _pfad, _fn, _recht in (
        ("/jetzt", _jetzt_post, "fotos"), ("/tauschen", _tauschen_post, "kameras"), ("/fokus", _fokus_post, "einstellungen"),
        ("/kamera_update", _kamera_update_post, "kameras"),
        ("/puffer", lambda a: seite_einstellungen(puffer=puffer_post(a.formular_alle)), "einstellungen"),
        ("/neuberechnen", _neuberechnen_post, "einstellungen"), ("/ausrichten", _ausrichten_post, "grow"),
        ("/umhaengen/start", lambda a: umhaengen_starten() or Umleitung("/umhaengen"), "grow"),
        ("/umhaengen/abbrechen", lambda a: umhaengen_abbrechen() and None or Umleitung("/"), "grow")):
    route("POST", _pfad, _fn, _recht, ebene="kamera")


# ------------------------------------------------------------------ Fäden und Haken
def _kamera_wechsel(kid):
    """Platz hat eine andere Kamera bekommen oder wurde gelöscht: laufende Zustände vergessen."""
    AUTOFOKUS.pop(kid, None)
    KAMERA_UPDATE.pop(kid, None)


kamera_faden_anmelden("foto", aufnahme_schleife)
kamera_faden_anmelden("puffer", puffer_schleife)
haken_anmelden("kamera_wechsel", _kamera_wechsel)
sprachschluessel_anmelden(lambda: {f"fokus.modus_{m}" for m in FOKUS_MODI} | {f"marke.licht.{x}" for x, _ in MARKE_LICHT}
                          | {f"marke.{x}.{v}" for v, _ in MARKE_VARIANTEN for x in ("farbe", "fuer")})
HILFE_THEMEN[HILFE_THEMEN.index("licht") + 1:HILFE_THEMEN.index("licht") + 1] = [
    "fotos", "bild", "belichtung", "bildwerte", "farbe", "experte", "aufbewahrung", "erkennung",
    "neu_messen", "umhaengen", "ausrichten", "livebild", "schaerfe", "kamera_weg"]
FAQ_THEMEN[FAQ_THEMEN.index("kameras") + 1:FAQ_THEMEN.index("kameras") + 1] = ["linse", "autofokus", "wackeln"]
