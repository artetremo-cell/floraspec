# Modul „tracker“ von FloraSpec: Anzeige ablesen (App-Seite): Einrichten, Auswerten nach jedem Foto.
# Kern-Modul: läuft wie ein Baustein im gemeinsamen Namensraum (module/README.md); Anmeldungen: anmelden.py.

def anzeige_zustand():
    return json_lesen(P().ordner / "anzeige.json", {})


def anzeige_auswerten(cfg, zeit, daten):
    """Nach jedem Foto (Licht an, Grow läuft): Anzeige ablesen und als Klimawert merken."""
    if not cfg.get("anzeige_an") or not (cfg.get("anzeige_temp") or cfg.get("anzeige_rlf")):
        return
    zustand = anzeige_zustand()
    try:
        erg = anzeige_lesen(Image.open(io.BytesIO(daten)).convert("RGB"), cfg, cfg.get("anzeige_drehung", 0))
    except Exception as e:
        erg = {}
        melde(f"Anzeige ablesen: {e}")
    werte = {k: erg[k] for k in ("temp", "rlf") if k in erg}
    zustand["zuletzt"] = {"zeit": zeit.isoformat(), **werte}
    noetig = [k for k in ("temp", "rlf") if cfg.get(f"anzeige_{k}")]
    if len(werte) < len(noetig):
        zustand.setdefault("fehler_seit", zeit.isoformat())
        json_schreiben(P().ordner / "anzeige.json", zustand)
        return
    zustand.pop("fehler_seit", None)
    # nur ein Feld markiert? Den anderen Wert vom letzten Eintrag übernehmen geht nicht – VPD braucht beide
    if len(werte) < 2:
        json_schreiben(P().ordner / "anzeige.json", zustand)
        return
    zustand.pop("kandidat", None)
    json_schreiben(P().ordner / "anzeige.json", zustand)
    haupt = zusatz_haupt(cfg)          # Trackercam als Zusatzkamera: Werte gehören zum Klima dieses Grows
    if haupt:
        # Kontrollfoto nach einem Ausreißer-Verdacht macht diese Kamera (sie sieht die Anzeige), nicht die des Grows
        mit_kamera(haupt, anzeige_eintragen, werte, zeit, cfg.get("anzeige_fuer", 0), foto_kam=P())
    else:
        anzeige_eintragen(werte, zeit, cfg.get("anzeige_fuer", 0))


def anzeige_eintragen(werte, zeit, fuer, foto_kam=None):
    """Abgelesene Werte ins Klima der aktuellen Kamera – höchstens alle KLIMA_SENSOR_MIN Minuten.
    foto_kam: Kamera, die die Anzeige fotografiert (Zusatzkamera), falls nicht die aktuelle."""
    if not modul_an("sensoren"):              # ohne Klima-Modul: nur der zuletzt abgelesene Wert, kein Verlauf
        return
    vorher = next((x for x in reversed(lade_klima()) if x.get("quelle") == "anzeige"), None)
    if (not ausreisser_offen("klima_anzeige") and vorher
            and datetime.now() - datetime.fromisoformat(vorher["zeit"]) < timedelta(minutes=KLIMA_SENSOR_MIN - 5)):
        return
    # unglaubwürdiger Sprung? Erst glauben, wenn die Kontrollmessung (Foto 10 Min. später) ihn bestätigt
    for w in klima_plausibel(werte, "anzeige", zeit.replace(microsecond=0), foto_kam):
        try:
            klima_eintragen(w["temp"], w["rlf"], fuer, zeit=w["zeit"], quelle="anzeige")
        except ValueError as e:
            melde(f"Anzeige: Wert verworfen ({e})")


def bild_daten_url(bild, breite=320):
    import base64
    b = bild.convert("RGB")
    if b.width > breite:
        b = b.resize((breite, max(1, int(b.height * breite / b.width))))
    puffer = io.BytesIO()
    b.save(puffer, "PNG")
    return "data:image/png;base64," + base64.b64encode(puffer.getvalue()).decode()


def anzeige_foto(neu=False):
    """Foto (volle Auflösung) für die Einrichtung – im Speicher gehalten, damit Markieren und Testen dasselbe Bild
    benutzen."""
    kam = P()
    if neu or not getattr(kam, "anzeige_bild", None):
        with kam.foto_sperre:
            kam.anzeige_bild = foto_machen(lade_config(), 1)[0][1]
    return kam.anzeige_bild


def anzeige_einstellungen_lesen(form, n_pflanzen):
    wert = lambda k: form.get(k, [""])[0].strip()
    neu = {}
    for art in ("temp", "rlf"):
        roh = wert(f"anzeige_{art}")
        if not roh:
            neu[f"anzeige_{art}"] = []
            continue
        try:
            r = [round(float(v), 4) for v in roh.split(",")]
        except ValueError:
            raise ValueError(T("anzeige.fehler_feld")) from None
        if len(r) != 4 or not (0 <= r[0] < r[2] <= 1 and 0 <= r[1] < r[3] <= 1):
            raise ValueError(T("anzeige.fehler_feld"))
        neu[f"anzeige_{art}"] = r
    d = wert("drehung_wahl") or wert("anzeige_drehung")
    neu["anzeige_drehung"] = int(d) if d in ("0", "90", "180", "270") else None
    try:
        neu["anzeige_fuer"] = int(wert("anzeige_fuer") or 0)
    except ValueError:
        neu["anzeige_fuer"] = 0
    if not 0 <= neu["anzeige_fuer"] <= n_pflanzen:
        neu["anzeige_fuer"] = 0
    neu["anzeige_an"] = "anzeige_an" in form
    return neu


def anzeige_stand_html(c):
    """Stand des Ablesens als kleine Zeile."""
    return f'<p class="klein" style="margin-bottom:0">{anzeige_stand_text(c)}</p>'


def anzeige_stand_text(c):
    z = anzeige_zustand()
    if not c.get("anzeige_an"):
        text = T("anzeige.aus")
    elif z.get("fehler_seit"):
        text = '<span class="minus">' + T("anzeige.fehler_seit", zeit=html.escape(datum_zeit_kurz(z["fehler_seit"]))) + "</span>"
    elif z.get("zuletzt"):
        l = z["zuletzt"]
        text = T("anzeige.zuletzt", zeit=html.escape(datum_zeit_kurz(l["zeit"])),
                 temp=f'{l.get("temp", 0):g}', rlf=f'{l.get("rlf", 0):g}')
    else:
        text = T("anzeige.wartet")
    return text


def anzeige_karte():
    """Kleine Karte auf der Klima-Seite (nur mit Recht Einstellungen): Stand des Ablesens, Link zur Einrichtung."""
    text = anzeige_stand_text(lade_config())
    return (f'<div class="karte"><div style="display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap">'
            f'<h3 style="margin:0">📟 {T("anzeige.titel")}{hilfe_knopf("anzeige")}</h3>'
            f'<a href="/tracker_einrichten"><button type="button">{T("anzeige.einrichten")}</button></a></div>'
            f'<p class="klein" style="margin-bottom:0">{text}</p></div>')
