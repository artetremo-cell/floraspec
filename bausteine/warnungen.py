# Baustein von FloraSpec: Warnungen: speichern, Desktop-Meldung, benachrichtigen, Prüfungen nach jedem Foto.
# Kein eigenständiges Modul: floraspec.py lädt alle Bausteine der Reihe nach in einen gemeinsamen
# Namensraum (wie früher die eine große Datei). Reihenfolge und Übersicht: bausteine/README.md

NOTFALL_NACHRICHTEN = set()        # Arten, die an jeden verbundenen Chat gehen, egal was dort ausgewählt ist (Module tragen ein)

def lade_warnungen():
    w = json_lesen(P().warnungen, {})
    w.setdefault("liste", [])
    w.setdefault("zustand", {})
    return w


def speichere_warnungen(w):
    json_schreiben(P().warnungen, w)


def offene_warnungen():
    return [w for w in lade_warnungen()["liste"] if w.get("offen")]


def warnen(art, schluessel, werte=None, messung=None, foto_pfad=None, melden=True):
    """Legt eine Warnung an (oben auf der Seite, im Protokoll, Desktop, Telegram). Gespeichert wird der
    Schlüssel ins Sprachpaket (<schluessel>.titel / .text) mit den Werten – angezeigt in der gewählten Sprache.
    melden=False: nur Hinweis in der App und im Protokoll, kein Desktop/Telegram/ntfy (wer gerade davorsteht)."""
    werte = {k: str(v) for k, v in (werte or {}).items()}
    titel, text = T(schluessel + ".titel", **werte), T(schluessel + ".text", **werte)
    with P().warn_sperre:
        w = lade_warnungen()
        nr = max((x["id"] for x in w["liste"]), default=0) + 1
        eintrag = {"id": nr, "zeit": datetime.now().replace(microsecond=0).isoformat(),
                   "art": art, "schluessel": schluessel, "werte": werte, "offen": True}
        if messung:
            eintrag.update(foto=messung["datei"], foto_zeit=messung["zeit"])
        w["liste"].append(eintrag)
        speichere_warnungen(w)
    melde(f"WARNUNG: {titel} – {text}")
    if not melden:
        return
    foto = P().fotos / messung["datei"] if messung and messung.get("datei") else foto_pfad
    benachrichtigen(titel, text, foto, nachsehen=art != "verbunden", art=art)


WINDOWS_MELDUNG = r"""
[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] > $null
[Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType = WindowsRuntime] > $null
$x = New-Object Windows.Data.Xml.Dom.XmlDocument
$x.LoadXml($env:FLORASPEC_MELDUNG)
$app = '{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\WindowsPowerShell\v1.0\powershell.exe'
[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier($app).Show([Windows.UI.Notifications.ToastNotification]::new($x))
"""


def desktop_meldung(titel, text):
    """Benachrichtigung auf dem Bildschirm: Linux notify-send, Windows Infobereich (über PowerShell, ohne Fenster).
    Läuft nebenher – fehlt das Werkzeug (Raspberry Pi ohne Desktop), passiert einfach nichts."""
    try:
        if os.name == "nt":
            xml = (f"<toast><visual><binding template=\"ToastGeneric\"><text>{html.escape(titel)}</text>"
                   f"<text>{html.escape(text)}</text></binding></visual></toast>")
            subprocess.Popen(["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                              "-Command", WINDOWS_MELDUNG], env=dict(os.environ, FLORASPEC_MELDUNG=xml),
                             stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             **OHNE_FENSTER)
        else:
            subprocess.run(["notify-send", "-a", "FloraSpec", "-i", str(BASIS / "icon.svg"), titel, text],
                           timeout=5, capture_output=True)
    except Exception:
        pass


def benachrichtigen(titel, text, foto=None, nachsehen=True, art="kamera_weg"):
    """Meldung als Desktop-Benachrichtigung (je Kamera abschaltbar) und über die Meldewege (Telegram …) an alle Konten,
    die diese Art von Nachricht für diese Kamera bekommen sollen (legt ein Admin unter Konten fest)."""
    cfg = lade_config()
    if cfg["benachrichtigen"] or art in NOTFALL_NACHRICHTEN:
        desktop_meldung(f"FloraSpec: {cfg['name']} – {titel}", text)
    nachricht_verteilen(art, P().id, nachricht_html(cfg["name"], titel, text, nachsehen), foto)


def benachrichtigen_allgemein(titel, text, art, workspace=None):
    """Meldung, die keine bestimmte Kamera betrifft: Desktop (wenn bei einer Kamera eingeschaltet) und Telegram
    an alle Konten mit dieser Nachrichtenart (Speicher, Anmeldungen, Zugang)."""
    kameras = lade_gesamt().get("kameras", [])
    if not kameras or any(e.get("benachrichtigen", True) for e in kameras):
        desktop_meldung(f"FloraSpec – {titel}", text)
    nachricht_verteilen(art, None, nachricht_html(socket.gethostname(), titel, text), workspace=workspace)


def warnungen_erledigen(passt, grund, nr=None):
    """Schließt offene Warnungen, auf die passt(w) zutrifft (oder die mit Nummer nr)."""
    with P().warn_sperre:
        w = lade_warnungen()
        erledigt = []
        for x in w["liste"]:
            if x.get("offen") and (x["id"] == nr if nr is not None else passt(x)):
                x["offen"] = False
                x["erledigt"] = f"{datetime.now():%Y-%m-%dT%H:%M:%S} {grund}"
                erledigt.append(warnung_texte(x)[0])
        if erledigt:
            speichere_warnungen(w)
    for t in erledigt:
        melde(f"Warnung erledigt ({grund}): {t}")


def zustand(schluessel, wert=None):
    """Kleiner Merker in warnungen.json, damit jede Warnung nur einmal kommt."""
    with P().warn_sperre:
        w = lade_warnungen()
        if wert is None:
            return w["zustand"].get(schluessel)
        w["zustand"][schluessel] = wert
        speichere_warnungen(w)


def pruefen(cfg):
    """Nach jedem Foto: Sprung in der Blattfläche, Gelbanteil, Licht aus."""
    messungen = lese_messungen()
    if not messungen:
        return
    korrigiere(messungen)
    neu = messungen[-1]
    jetzt = datetime.fromisoformat(neu["zeit"])

    if neu["gemessen"] == "1":
        # Licht ist an → offene Lichtwarnungen erledigen sich von selbst
        warnungen_erledigen(lambda w: w["art"] in ("licht_aus", "licht_morgen"), "Licht ist wieder an")
        if zustand("licht_gewarnt"):
            zustand("licht_gewarnt", False)

    if neu["zaehlt"]:
        # 1. Sprung: Vergleich mit den letzten Fotos derselben Kamera-Position (höchstens 3 Std. alt). Ein Sprung
        # wird erst geglaubt, wenn ein Kontrollfoto 10 Min. später ihn bestätigt – sonst war es ein Ausreißer
        # (Hand im Bild, Blatt bewegt, Lichtblitz): vermerkt, aber nicht gewertet.
        if bewegung_offen():
            return                      # Kamera bewegt? Erst das Kontrollfoto abwarten – kein Sprung-Alarm
        if flaeche_ausreisser_pruefen(cfg, messungen, neu, jetzt):
            return
        # 2. Gelb: Median der letzten 3 Fotos, damit ein einzelnes Foto keinen Alarm macht
        grenze = cfg["gelb_warnung_prozent"]
        letzte = [float(m["gelb_prozent"]) for m in messungen if m["zaehlt"] and m.get("gelb_prozent")][-3:]
        if grenze > 0 and len(letzte) == 3:
            gelb = statistics.median(letzte)
            if gelb >= grenze and not zustand("gelb_gewarnt"):
                zustand("gelb_gewarnt", True)
                warnen("gelb", "warn.gelb", {"prozent": f"{gelb:.0f}"}, neu)
            elif gelb < grenze * 0.7 and zustand("gelb_gewarnt"):
                zustand("gelb_gewarnt", False)
                melde(f"Gelbanteil wieder unter {grenze} % ({gelb:.1f} %)")
        # 3. Gelbe Blätter nehmen zu, 4. Wachstum steht still (beide Ansichten)
        blatt_zunahme_pruefen(cfg, messungen, neu)
        stillstand_warnung_pruefen(cfg, messungen, neu)

    # 5. Licht aus, obwohl es an sein sollte (nur wenn dunkle Fotos kommen, die Kamera also läuft)
    if not cfg["licht_ueberwachen"] or neu["gemessen"] == "1" or zustand("licht_gewarnt"):
        return
    if any(w["art"] == "licht_morgen" for w in offene_warnungen()):
        return                       # schon von der Lichtkontrolle gemeldet
    if licht_plan(cfg):
        # Mit Lichtplan (auch Dauerlicht): zwei dunkle Fotos hintereinander in der Lichtphase
        vorher = messungen[-2] if len(messungen) > 1 else None
        if (vorher and vorher["gemessen"] != "1" and not vorher["ausgeschlossen"]
                and not im_dunkeln(cfg, datetime.fromisoformat(vorher["zeit"])) and not im_dunkeln(cfg, jetzt)):
            zustand("licht_gewarnt", True)
            warnen("licht_aus", "warn.licht_phase", {"zeit1": f"{datetime.fromisoformat(vorher['zeit']):%H:%M}",
                                                      "zeit2": f"{jetzt:%H:%M}", "plan": licht_text(cfg)}, neu)
        return
    # Ohne Lichtplan: Licht länger aus als erlaubt – nur bei Kunstlicht (draußen ist es nachts eben dunkel)
    if cfg.get("licht_art", "kunstlicht") != "kunstlicht":
        return
    stunden = cfg["licht_warnung_stunden"]
    hell = [m for m in messungen if m["gemessen"] == "1"]
    seit = datetime.fromisoformat(hell[-1]["zeit"]) if hell else None
    # Das letzte helle Foto kann bis zu einem Intervall vor dem Ausschalten liegen
    spielraum = timedelta(minutes=int(cfg["intervall_minuten"]) + LICHT_KONTROLLE)
    if stunden > 0 and seit and jetzt - seit > timedelta(hours=stunden) + spielraum:
        zustand("licht_gewarnt", True)
        dauer = (jetzt - seit).total_seconds() / 3600
        warnen("licht_aus", "warn.licht_lange", {"stunden": f"{dauer:.0f}", "seit": f"{seit:%d.%m. %H:%M}"}, neu)


BLATT_WARN_STUNDEN = 24             # Zunahme gelber Blätter: höchstens einmal in so vielen Stunden melden


def letzte_tage(werte, tage=3):
    """Die Werte [(zeit, …)] der letzten Tage vor dem neuesten – nach Zeit statt Anzahl, damit auch bei kurzem
    Foto-Intervall ein Wert von vor 24 Stunden dabei ist."""
    if not werte:
        return []
    ab = (datetime.fromisoformat(werte[-1][0]) - timedelta(days=tage)).isoformat()
    return [x for x in werte if x[0] >= ab]


def blatt_zunahme_pruefen(cfg, messungen, neu):
    """Gelbe Blätter nehmen zu: deutlich (mehr als 2 Prozentpunkte in 24 h) sofort, schleichend erst, wenn sie an
    2 Tagen in Folge zunehmen (floraspec_kern/ampel.py). Höchstens einmal in BLATT_WARN_STUNDEN."""
    if not cfg.get("grow_laeuft"):
        return
    werte = [(m["zeit"], float(m["gelb_prozent"])) for m in messungen if m["zaehlt"] and m.get("gelb_prozent")]
    if len(werte) < 3:
        return
    tage = {}
    for z, w in werte:
        tage.setdefault(z[:10], []).append(w)
    art = ampel_kern.blatt_zunahme(letzte_tage(werte), [(t, statistics.median(v)) for t, v in sorted(tage.items())])
    if not art:
        return
    letzte = zustand("gelb_zunahme_gewarnt")
    try:
        if letzte and datetime.fromisoformat(neu["zeit"]) - datetime.fromisoformat(letzte) < timedelta(hours=BLATT_WARN_STUNDEN):
            return
    except ValueError:
        pass
    zustand("gelb_zunahme_gewarnt", neu["zeit"])
    jetzt = statistics.median(w for _, w in werte[-3:])
    schluessel = {"deutlich": "warn.gelb_deutlich", "schleichend": "warn.gelb_schleichend"}[art]
    warnen("gelb_zunahme", schluessel, {"prozent": zahl_text(jetzt, 1)}, neu)


def stillstand_warnung_pruefen(cfg, messungen, neu):
    """Wachstum steht still: frühestens nach 24 h Messung bewertet, Warnung, wenn die Blattfläche 4 Tage lang im
    Schnitt weniger als stillstand_prozent (Standard 0,5 %) pro Tag zulegt – außer in Phasen, in denen Stillstand
    laut Profil normal ist (Winterruhe, Reife, späte Blüte …). Einmal je Stillstand; wächst es wieder, ist er vorbei."""
    if not cfg.get("grow_laeuft"):
        return
    grenze = float(cfg.get("stillstand_prozent", STANDARD["stillstand_prozent"]))
    tage = tageswerte(messungen)
    still = grenze > 0 and ampel_kern.stillstand_pruefen(tage, grenze)
    if still and ampel_kern.phase_ruht(grow_phase(cfg)):
        still = False
    if still and not zustand("stillstand_gewarnt"):
        zustand("stillstand_gewarnt", neu["zeit"])
        warnen("stillstand", "warn.stillstand", {"tage": ampel_kern.STILLSTAND_TAGE, "prozent": zahl_text(grenze, 1)}, neu)
    elif not still and zustand("stillstand_gewarnt"):
        zustand("stillstand_gewarnt", "")
        warnungen_erledigen(lambda w: w["art"] == "stillstand", "wächst wieder")


def warnung_texte(w):
    """(Titel, Text) einer Warnung in der gewählten Sprache (ältere Einträge: so wie gespeichert)."""
    if w.get("schluessel"):
        werte = w.get("werte") or {}
        return T(w["schluessel"] + ".titel", **werte), T(w["schluessel"] + ".text", **werte)
    return w.get("titel", ""), w.get("text", "")


def warn_hinweis():
    offen = offene_warnungen()
    if not offen:
        return ""
    teile = []
    for w in reversed(offen):
        titel, text = warnung_texte(w)
        foto = ""
        if w.get("foto") and (P().fotos / w["foto"]).exists():
            q = urllib.parse.quote(w["foto"])
            foto = (f'<a href="/overlay?f={q}" target="_blank"><img src="/overlay?f={q}" '
                    f'style="width:160px;border-radius:6px;float:right;margin-left:12px"></a>')
        nicht_werten = ""
        if w["art"] == "sprung" and w.get("foto_zeit"):
            nicht_werten = (f'<form method="post" action="/werten" style="margin:0;display:inline">'
                            f'<input type="hidden" name="zeit" value="{html.escape(w["foto_zeit"])}">'
                            f'<input type="hidden" name="werten" value="0">'
                            f'<button class="gefahr">{T("warnung.nicht_werten")}</button></form> ')
        faq = (f'<p class="klein"><a href="/faq#wackeln">{T("faq.wackeln.link")}</a></p>'
               if w["art"] in ("kamera_bewegt", "einmessen") else "")
        teile.append(f"""<div class="karte" style="border:3px solid #e69500;overflow:auto">{foto}
<h3 style="margin-top:0">⚠ {html.escape(titel)}{hilfe_knopf("warnung")}</h3>
<p>{html.escape(text)}</p>{faq}
<p class="klein">{w["zeit"].replace("T", " ")[:16]}</p>
{nicht_werten}<form method="post" action="/warnung/ok" style="margin:0;display:inline">
<input type="hidden" name="id" value="{w["id"]}"><button>{T("warnung.ok")}</button></form></div>""")
    return "".join(teile)
