# Baustein von FloraSpec: Belichtung nach der Pflanze: Helligkeit der Blätter je Foto, Korrektur langsam nachregeln.
# Kein eigenständiges Modul: floraspec.py lädt alle Bausteine der Reihe nach in einen gemeinsamen
# Namensraum (wie früher die eine große Datei). Reihenfolge und Übersicht: bausteine/README.md

BELICHTUNG_VERLAUF = 6                  # so viele Urteile je Stufe merken


def belichtung_zustand(neu=None):
    """belichtung.json der Kamera: {"verlauf": [...], "geaendert": ISO-Zeit, "von": n, "nach": n}.
    neu: Zustand speichern."""
    datei = P().ordner / "belichtung.json"
    if neu is not None:
        json_schreiben(datei, neu)
        return neu
    try:
        z = json.loads(datei.read_text(encoding="utf-8"))
        return z if isinstance(z, dict) else {}
    except (OSError, ValueError):
        return {}


def belichtung_geaendert_seit():
    """Zeitpunkt (ISO) der letzten automatischen Änderung oder "" – Sprungprüfungen vergleichen nur Fotos danach."""
    return str(belichtung_zustand().get("geaendert") or "")


def belichtung_nachregeln(cfg, zeit, bild, maske, helligkeit):
    """Nach jedem gemessenen Foto: Blätter zu hell (Gelb wird grün, blasse Blätter grau) oder zu dunkel (Rauschen)?
    Dann die Korrektur der Kamera-Automatik um eine Stufe verstellen – höchstens einmal je MIN_FOTOS Fotos.
    Nur mit Schalter belichtung_regeln und Belichtung „Automatisch“."""
    stufe = int(cfg.get("helligkeit_korrektur", 0))
    z = belichtung_zustand()
    if "stufe" in z and z["stufe"] != stufe:
        # Korrektur wurde von Hand (Einstellungen) verstellt: dieses Foto ist das erste mit der neuen Stufe –
        # die Sprungprüfung vergleicht nur ab hier (sonst gälte die neue Helligkeit als Sprung der Blattfläche)
        z.update(geaendert=(zeit - timedelta(seconds=1)).isoformat(), von=z["stufe"], nach=stufe)
    z["stufe"] = stufe
    if not int(cfg.get("belichtung_regeln", 0)) or cfg.get("belichtung") == "manuell":
        belichtung_zustand(z)
        return
    from floraspec_kern.belichtung import blatt_helligkeit, belichtung_schritt
    werte = blatt_helligkeit(bild, maske)
    if werte is None:
        belichtung_zustand(z)
        return
    # nur Urteile bei der jetzigen Stufe zählen (auch wenn jemand die Korrektur von Hand verstellt hat)
    verlauf = [w for w in z.get("verlauf", []) if w.get("stufe") == stufe]
    verlauf = (verlauf + [{"zeit": zeit.isoformat(), "stufe": stufe, **werte}])[-BELICHTUNG_VERLAUF:]
    z["verlauf"] = verlauf
    schritt = belichtung_schritt(verlauf)
    lo, hi = bereich("helligkeit_korrektur", kamera_info().get("sensor"))
    neu = min(hi, max(lo, stufe + schritt))
    if schritt < 0 and helligkeit < cfg["min_helligkeit"] * 1.5:
        neu = stufe                         # Bild insgesamt schon dunkel: nicht unter „zu dunkel zum Messen“ drücken
    if neu == stufe:
        belichtung_zustand(z)
        return
    c = lade_config()
    c["helligkeit_korrektur"] = neu
    speichere_config(c)
    z.update(verlauf=[], geaendert=datetime.now().replace(microsecond=0).isoformat(), von=stufe, nach=neu, stufe=neu)
    belichtung_zustand(z)
    letzte = verlauf[-1]
    melde(f"Belichtung nachgeregelt: Korrektur {stufe:+d} → {neu:+d} (Blätter "
          + ("zu hell" if neu < stufe else "zu dunkel")
          + f": Helligkeit {letzte['median']}, {letzte['anschlag'] * 100:.1f} % am Anschlag) – ab dem nächsten Foto")


def belichtung_regeln_umstellen():
    """Einmalig beim Update: Kameras, die es schon gab, behalten ihre Belichtung (Schalter aus) – neue Kameras
    regeln ab Werk nach (STANDARD)."""
    with config_sperre:
        roh = lade_gesamt()
        if roh.get("belichtung_regeln_eingefuehrt") or not CONFIG.exists():
            return
        for e in roh.get("kameras", []):
            e.setdefault("belichtung_regeln", 0)
        roh["belichtung_regeln_eingefuehrt"] = 1
        speichere_gesamt(roh)
