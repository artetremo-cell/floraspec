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


def letzte_tage(werte, tage=3):
    """Die Werte [(zeit, …)] der letzten Tage vor dem neuesten – nach Zeit statt Anzahl, damit auch bei kurzem
    Foto-Intervall ein Wert von vor 24 Stunden dabei ist."""
    if not werte:
        return []
    ab = (datetime.fromisoformat(werte[-1][0]) - timedelta(days=tage)).isoformat()
    return [x for x in werte if x[0] >= ab]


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
