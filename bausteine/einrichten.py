# Baustein von FloraSpec: Einrichten: neuer Platz, neuer Grow (Pflanzen markieren: Modul „kamera“).
# Kein eigenständiges Modul: floraspec.py lädt alle Bausteine der Reihe nach in einen gemeinsamen
# Namensraum (wie früher die eine große Datei). Reihenfolge und Übersicht: bausteine/README.md

def startprotokoll(c):
    tage = lambda v: f"nach {v} Tagen löschen" if int(v or 0) else "nie löschen"
    gn = f" „{c['grow_name']}“" if c["grow_name"] else ""
    herkunft = {"samen": " (Samen)", "steckling": " (Steckling)"}
    return (f"Startprotokoll Grow{gn}: {len(c['pflanzen'])} Pflanze(n) – "
            + ", ".join(f"{i}. {p['name']} [{sorte_text(p)}]{herkunft.get(p.get('herkunft', ''), '')}"
                        + (f" gesetzt {p['keimung']}" if p.get("keimung") else "")
                        for i, p in enumerate(c["pflanzen"], 1))
            + f"; Standort {c.get('standort', 'innen')}, {c.get('licht_art', 'kunstlicht')}"
            + (f", Lampe {c['lampe']}" if c.get("lampe") else "")
            + (f", Ort {c.get('ort') or '?'} ({c['koordinaten']})" if c.get("koordinaten") and c.get("licht_art") == "tageslicht" else "")
            + f"; Licht {licht_text(c)}; Kamera {c['kamera_url']}, Foto alle {c['intervall_minuten']} Min.; "
            f"Tagesfoto {c['archiv_uhrzeit']} → {c['archiv_ordner']}; Arbeitsfotos {tage(c['arbeitsfotos_tage'])}, "
            f"Tagesfotos {tage(c['tagesfotos_tage'])}; Warnungen: Kamera nach {c['kamera_warnung_minuten']} Min., "
            f"Licht {'an' if c['licht_ueberwachen'] else 'aus'}, Gelb ab {c['gelb_warnung_prozent']:g} %, "
            f"Sprung ab {c['sprung_warnung_prozent']:g} %, Desktop-Meldung {'an' if c['benachrichtigen'] else 'aus'}")


def seite_einrichten(meldung="", form=None):
    """Einrichtung: neue Kamera (alle Einstellungen) oder neuer Grow (Pflanzen und Licht)."""
    kam = _aktuell.get()
    if kam is None:
        c = copy.deepcopy(STANDARD)
        c["name"] = T("kamera.standardname", nr=len(KAMERAS) + 1)
        c["pflanzen"] = [{"name": T("pflanze.standardname", nr=1), "art": ""}]
        c["archiv_ordner"] = ""
        if not modul_an("kamera"):
            c.update(kamera_url="", _ohne_kamera=True)
        elif KAMERAS:
            c["kamera_url"] = f"https://floraspec-cam{len(KAMERAS) + 1}.local"
        abschnitte = ABSCHNITTE
        erst = not KAMERAS
        titel = T("einrichten.willkommen") if erst else T("einrichten.neue_kamera")
        intro = f"<p>{T('einrichten.intro')}</p>"
        if erst:
            intro = f"<p>{T('einrichten.intro_erst')}</p>" + intro
    else:
        if ansicht_einfach():
            return seite_einrichten_einfach(meldung, form)
        c = lade_config()
        if c["grow_laeuft"]:
            return seite(T("seite.neuer_grow"), f'<div class="karte"><p>{T("einrichten.laeuft_schon")}</p></div>')
        if not form:
            c["grow_name"] = ""
        abschnitte = ("pflanzen", "licht")
        titel = T("einrichten.neuer_grow")
        tage = lambda v: T("einrichten.loeschen_nach", n=v) if int(v or 0) else T("einrichten.nie_loeschen")
        intro = (f"<p>{T('einrichten.grow_intro')}</p><p class=\"klein\">"
                 + T("einrichten.bleibt", n=c["intervall_minuten"], uhr=c["archiv_uhrzeit"],
                     ordner=html.escape(c["archiv_ordner"]), arbeit=tage(c["arbeitsfotos_tage"]),
                     tages=tage(c["tagesfotos_tage"]))
                 + "</p>")
    if form:
        c = form_werte(c, form)
    gemerkt = tagebuch_gemerkt_html(mit_knopf=False) if kam else ""
    frei = ""
    if kam and modul_an("freecam"):
        frei = f"""<div class="karte"><h3 style="margin-top:0">📹 {T("frei.statt_titel")}{hilfe_knopf("freecam")}</h3>
<p>{T("frei.statt_text")}</p><form method="post" action="/modus" style="margin:0;display:flex;gap:8px;flex-wrap:wrap">
<button name="modus" value="frei">📹 {T("frei.statt_knopf")}</button>
{f'<button name="modus" value="tracker" class="zweit">🪰 {T("tracker.statt_knopf")}</button>' if modul_an("tracker") and modul_an("freecam") else ""}</form>
{f'<p class="klein" style="margin-bottom:0">{T("tracker.statt_text")}</p>' if modul_an("tracker") and modul_an("freecam") else ""}</div>"""
    return seite(titel, gemerkt + f"""<div class="karte"><h2 style="margin-top:0">{titel}{hilfe_knopf("einrichten")}</h2>{intro}
{f'<p class="minus"><b>{html.escape(meldung)}</b></p>' if meldung else ""}
<form method="post" action="/einrichten">{formular(c, abschnitte, anzahl_waehlbar=True, schritte=True, ohne_kamera=kam is None)}
<p><button>{T("einrichten.weiter")}</button></p></form></div>{frei}""", hinweise=False)


def kamera_anlegen(form):
    """Erste Einrichtung einer Kamera: alle Einstellungen, danach Pflanzen markieren."""
    c = copy.deepcopy(STANDARD)
    c["archiv_ordner"] = ""
    neu = formular_lesen(form, c, ABSCHNITTE, anzahl_waehlbar=True)
    with config_sperre:
        roh = lade_gesamt()
        vorhanden = {e["id"] for e in roh["kameras"]}
        n = 1
        while f"kamera-{n}" in vorhanden or (KAMERA_ORDNER / f"kamera-{n}").exists():
            n += 1
        kid = f"kamera-{n}"
        if "archiv_ordner" not in neu:          # Modul „kamera“ aus: Ordner trotzdem festlegen (falls es später angeht)
            neu["archiv_ordner"] = archiv_ordner_lesen("", neu["name"], None)
        if hat_kamera(neu):
            roh["kameras"].append({"id": kid, **neu, "grow_laeuft": False, "einrichtung": "ausrichten"})
        else:       # Grow ohne Kamera (Tagebuch, Klima, Kalender; Kamera oder Sensoren später zuordnen): läuft sofort
            roh["kameras"].append({"id": kid, **neu, "grow_laeuft": True, "einrichtung": "",
                                   "grow_start": datetime.now().replace(microsecond=0).isoformat()})
        speichere_gesamt(roh)
    kam = kamera_starten(kid)
    token = _aktuell.set(kam)
    try:
        melde(f"Kamera „{neu['name']}“ angelegt ({neu['kamera_url']})")
        melde(startprotokoll(lade_config()))
    finally:
        _aktuell.reset(token)
    melde(f"Kamera „{neu['name']}“ angelegt ({kid})")
    if not hat_kamera(neu):                 # läuft sofort (mit Kamera meldet es grow_starten nach dem Markieren)
        ausloesen("durchgang.gestartet", kamera=kid)
    return kam


def grow_einrichten(form):
    """Neuer Grow an einer eingerichteten Kamera: Pflanzen und Lichtplan, dann markieren."""
    c = lade_config()
    if c["grow_laeuft"]:
        raise ValueError(T("fehler.grow_laeuft"))
    c.update(formular_lesen(form, c, ("pflanzen", "licht"), anzahl_waehlbar=True))
    c["einrichtung"] = "ausrichten" if hat_kamera(c) else ""
    speichere_config(c)
    melde(startprotokoll(c))
    if not hat_kamera(c):
        grow_starten(None)                  # ohne Kamera gibt es nichts zu markieren: läuft sofort
