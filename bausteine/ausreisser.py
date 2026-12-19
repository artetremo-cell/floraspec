# Baustein von FloraSpec: Ausreißer: merken und anzeigen (nachmessen: Module „kamera“ und „sensoren“).
# Kein eigenständiges Modul: floraspec.py lädt alle Bausteine der Reihe nach in einen gemeinsamen
# Namensraum (wie früher die eine große Datei). Reihenfolge und Übersicht: bausteine/README.md

NACHMESSEN_MIN = int(os.environ.get("FLORASPEC_NACHMESSEN_S") or 600) / 60   # Kontrollfoto/-messung nach einem Ausreißer
AUSREISSER_GRENZE = 0.25                # ohne Sprung-Warnung: ab so viel Abweichung nachmessen
AUSREISSER_MAX_STD = 2                  # so lange wartet ein Verdacht höchstens auf seine Kontrolle
KLIMA_SPRUNG = {"temp": 5.0, "rlf": 15.0}   # größere Sprünge von Messung zu Messung: erst nachmessen


def nachmessen_text():
    return f"{NACHMESSEN_MIN:g} Min." if NACHMESSEN_MIN >= 1 else f"{NACHMESSEN_MIN * 60:.0f} s"


def lade_ausreisser():
    return json_lesen(P().ordner / "ausreisser.json", {"liste": [], "offen": {}})


AUSREISSER_SPERRE = threading.Lock()    # Aufnahme-Faden und Nachmess-Timer schreiben dieselbe Datei


def ausreisser_merken(art, zeit, text_werte):
    """Atypischen Wert mit Zeitstempel vermerken (er fließt nicht in Tageswerte und Diagramme ein)."""
    with AUSREISSER_SPERRE:
        d = lade_ausreisser()
        d["liste"] = (d["liste"] + [{"art": art, "zeit": zeit, **text_werte}])[-200:]
        json_schreiben(P().ordner / "ausreisser.json", d)


def ausreisser_offen(art, wert=None, loeschen=False):
    with AUSREISSER_SPERRE:
        d = lade_ausreisser()
        if loeschen:
            d["offen"].pop(art, None)
        elif wert is not None:
            d["offen"][art] = wert
        else:
            return d["offen"].get(art)
        json_schreiben(P().ordner / "ausreisser.json", d)


def ausreisser_karte():
    """Übersicht: zuletzt verworfene Ausreißer (7 Tage) mit Zeitstempel."""
    grenze = (datetime.now() - timedelta(days=7)).isoformat()
    liste = [a for a in lade_ausreisser()["liste"] if a.get("zeit", "") >= grenze][-8:]
    if not liste:
        return ""
    zeilen = ""
    for a in reversed(liste):
        if a["art"] == "flaeche":
            was = T("ausreisser.flaeche", wert=zahl_text(a["wert"], 2), vorher=zahl_text(a["vorher"], 2),
                    nachher=zahl_text(a["nachher"], 2))
        else:
            was = T("ausreisser.klima", wert=f'{a["temp"]:g} °C / {a["rlf"]:g} %', vorher=a["vorher"], nachher=a["nachher"])
        zeilen += f'<tr><td style="white-space:nowrap">{html.escape(a["zeit"][:16].replace("T", " "))}</td><td>{html.escape(was)}</td></tr>'
    return (f'<div class="karte"><h3 style="margin-top:0">🧐 {T("ausreisser.titel")}</h3>'
            f'<p class="klein">{T("ausreisser.text", min=f"{max(1, round(NACHMESSEN_MIN))}")}</p><table>{zeilen}</table></div>')
