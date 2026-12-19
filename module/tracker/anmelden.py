# Kern-Modul „tracker“ von FloraSpec: Anmeldungen (Seiten, Kacheln, Einstellungs-Themen, Haken nach jedem Foto).
# Das Modul bündelt, was FloraSpec aus einem Foto zusätzlich herausliest: Gelbtafel zählen (tracker.py), Hygrometer-
# Anzeige ablesen (anzeige.py), Erde feucht/trocken (substrat.py) – eingerichtet auf einer gemeinsamen Seite
# (tracker_einrichten.py). Eine Freecam mit Tracker-Plan heißt Trackercam (tracker_an() steht im Kern, kameramodus.py).

STANDARD.update({
    "anzeige_an": False,            # Hygrometer-Anzeige im Bild bei jedem Foto ablesen
    "anzeige_temp": [],             # Rechteck x1,y1,x2,y2 (Anteil des Bildes) um die Temperatur-Ziffern
    "anzeige_rlf": [],              # … um die Luftfeuchte-Ziffern
    "anzeige_drehung": 0,           # Drehung der Anzeige im Bild (0/90/180/270°, beim Speichern erkannt)
    "anzeige_fuer": 0,              # Werte gelten für: 0 = ganzer Grow, sonst Pflanze Nr.
    "substrat_rechteck": [],        # Bereich x1,y1,x2,y2 (Anteil des Bildes) mit freier Erde für „feucht/trocken“
    "substrat_nass": [],            # Messwerte, bei denen der Nutzer „ist gerade feucht“ gesagt hat
    "substrat_trocken": [],         # … „ist gerade trocken“
    "substrat_warnen": False,       # Hinweis in der App, wenn die Oberfläche trocken wird (nicht per Telegram)
    "tracker_schwelle": 3,          # so viele neue Tiere seit „gesehen“ gelten als Befall
    "tracker_laenge_mm": 250,       # lange Seite der Gelbtafel (für die grobe Größe der Tiere)
    "tracker_breite_mm": 100,       # kurze Seite (Maßstab, wenn die Tafel oben/unten aus dem Bild ragt)
    "gelbtafel_bereich": [],        # Bereich x1,y1,x2,y2, in dem die Gelbtafel hängt (Tracker einrichten)
    # gelbtafel_an / substrat_an stehen absichtlich nicht hier: fehlen sie, gilt der Stand von vor „Tracker
    # einrichten“ (alte Trackercams zählen weiter, markierte Erde bleibt an) – siehe gelbtafel_aktiv(), substrat_aktiv()
})


def _tracker_einrichten_seite(a):
    if "neu" in a.query:
        P().anzeige_bild = None
    return seite_tracker_einrichten()


def _tracker_bild(a):
    try:
        return tracker_bild_jpeg("neu" in a.query), "image/jpeg"
    except Exception as e:
        a.handler.senden(T("http.kamera_weg", fehler=e), "text/plain; charset=utf-8", 502)


def _tracker_einrichten_post(a):
    try:
        meldung, neu, erg = tracker_einrichten_post(a.formular_alle)
    except (KameraFehler, ValueError) as e:
        return seite_tracker_einrichten(str(e), True)      # Formular kann kaputt sein: gespeicherte Werte
    except Exception as e:
        return seite_tracker_einrichten(T("http.kamera_weg", fehler=e), True)
    return seite_tracker_einrichten(meldung, False, neu, erg)


def _substrat_post(a):
    try:
        return seite_substrat(substrat_post(a.formular_alle))
    except ValueError as e:
        return seite_substrat(str(e), True)


def _tracker_post(a):
    try:
        text = tracker_post(a.formular_alle)
        return seite_frei("", text) if modul_an("freecam") else Umleitung("/")
    except ValueError as e:
        return seite_frei("", str(e), True) if modul_an("freecam") else Umleitung("/")


def _einzeln(text, fn, *args):
    """Jeder Schritt für sich – ein Fehler beim Ablesen darf Erde und Gelbtafel nicht aufhalten (wie früher im Kern)."""
    try:
        fn(*args)
    except Exception as e:              # noqa: BLE001
        melde(f"{text} fehlgeschlagen: {e!r}")


def _nach_hellem_foto(cfg, zeit, daten, bild, **_):
    _einzeln("Anzeige ablesen", anzeige_auswerten, cfg, zeit, daten)
    _einzeln("Substrat auswerten", substrat_auswerten, cfg, zeit, bild)
    _einzeln("Gelbtafel zählen", schaedlinge_nebenbei, cfg, zeit, bild)


def _substrat_frei(cfg, zeit, daten):
    with Image.open(io.BytesIO(daten)) as b:
        substrat_auswerten(cfg, zeit, b.convert("RGB"))


def _nach_freifoto(cfg, zeit, pfad, daten, **_):
    if gelbtafel_aktiv(cfg):
        _einzeln("Tracker: Auswerten", tracker_auswerten, cfg, zeit, pfad)
    if cfg.get("anzeige_an"):
        _einzeln("Anzeige ablesen", anzeige_auswerten, cfg, zeit, daten)
    if substrat_aktiv(cfg):
        _einzeln("Substrat auswerten", _substrat_frei, cfg, zeit, daten)


def _frei_felder(c):
    e = html.escape
    return (f'<fieldset><legend>🪰 {T("tracker.titel")}</legend>'
            f'<label><input type="checkbox" name="tracker"{" checked" if c.get("tracker") else ""}> {T("tracker.feld_an")}</label>'
            f'<div class="klein">{T("tracker.feld_hilfe")}</div>'
            f'<label>{T("tracker.feld_fotos")}</label><input type="number" name="tracker_fotos_tag" '
            f'value="{e(str(c.get("tracker_fotos_tag", 10)))}" required min="2" max="48"></fieldset>')


def _frei_lesen(form, c):
    try:
        v = int(form.get("tracker_fotos_tag", [""])[0].strip())
    except ValueError:
        raise ValueError(T("fehler.zahl", feld=T("tracker.feld_fotos"))) from None
    if not 2 <= v <= 48:
        raise ValueError(T("fehler.bereich", feld=T("tracker.feld_fotos"), von=2, bis=48))
    return {"tracker_fotos_tag": v, "tracker": "tracker" in form}


for _pfad, _fn, _recht in (("/tracker_einrichten", _tracker_einrichten_seite, "einstellungen"),
                           ("/tracker.jpg", _tracker_bild, "einstellungen"),
                           ("/substrat", lambda a: seite_substrat(), ALLE),
                           ("/anzeige", lambda a: Umleitung("/tracker_einrichten"), "einstellungen")):   # alte Adresse
    route("GET", _pfad, _fn, _recht, ebene="kamera")
route("POST", "/tracker_einrichten", _tracker_einrichten_post, "einstellungen", ebene="kamera")
route("POST", "/substrat", _substrat_post, "einstellungen", ebene="kamera")
route("POST", "/tracker", _tracker_post, "warnungen", ebene="kamera")
haken_anmelden("foto_hell", _nach_hellem_foto)
haken_anmelden("frei_foto", _nach_freifoto)
haken_anmelden("frei_intervall", lambda cfg: tracker_intervall(cfg) if tracker_an(cfg) else None)
haken_anmelden("frei_felder", _frei_felder)
haken_anmelden("frei_lesen", _frei_lesen)
uebersicht_anmelden("kacheln", "substrat", lambda kid: substrat_kachel(lade_config()))
uebersicht_anmelden("kacheln", "gelbtafel", lambda kid: gelbtafel_kachel(lade_config()))
einst_thema_anmelden("grow", "tracker", "🔎", lambda: tracker_einrichten_karte(lade_config()), "einstellungen", ort="k",
                     nach="richtwerte")
einst_thema_anmelden("sensoren", "anzeige", "📟", lambda: anzeige_karte(), "einstellungen", ort="k", nach="abgleich")
if modul_an("freecam"):                  # Trackercam = Freecam mit Tracker-Plan
    USB_VERWENDUNGEN.append("tracker")
NUR_ERWEITERT.update({"tracker", "anzeige"})
HILFE_THEMEN.extend(["anzeige", "tracker_einrichten", "tracker", "substrat"])
sprachschluessel_anmelden(lambda: ({"usb.verwendung_tracker"} | {f"substrat.stufe_{st}" for _, st in SUBSTRAT_STUFEN} | {f"tracker.art_{a}" for a in TRACKER_ARTEN}
                                   | {f"te.werkzeug_{w}" for w, _, _ in TRACKER_WERKZEUGE} | {f"te.{a}" for a, _ in TRACKER_ARTEN_EIN}))
