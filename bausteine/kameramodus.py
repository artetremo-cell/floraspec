# Baustein von FloraSpec: Kameramodus: Pflanzenkamera oder Freecam (Fotos ohne Messung – Modul „freecam“).
# Kein eigenständiges Modul: floraspec.py lädt alle Bausteine der Reihe nach in einen gemeinsamen
# Namensraum (wie früher die eine große Datei). Reihenfolge und Übersicht: bausteine/README.md

# Eine Kamera ohne Grow: nur Livebild und – wenn gewünscht – Fotos nach festem Zeitplan (z. B. als Überwachungs-
# kamera). Fotos in voller Auflösung: <Ordner>/JJJJ-MM-TT/HH-MM-SS.jpg. Keine Messung, keine Pflanzen.
def frei_ordner(cfg):
    return Path(os.path.expanduser(cfg["archiv_ordner"]))


def frei_tage(cfg):
    """Tage (Ordner JJJJ-MM-TT) mit Freecam-Fotos, neueste zuerst."""
    o = frei_ordner(cfg)
    if not o.is_dir():
        return []
    return sorted((d.name for d in o.iterdir() if d.is_dir() and TAG_ORDNER.fullmatch(d.name)), reverse=True)


def frei_fotos(cfg, tag):
    """Fotos eines Tages, älteste zuerst (nur von FloraSpec gemachte)."""
    d = frei_ordner(cfg) / tag
    if not TAG_ORDNER.fullmatch(tag) or not d.is_dir():
        return []
    return sorted(f.name for f in d.iterdir() if f.is_file() and FREI_DATEI.fullmatch(f.name))


def tracker_an(cfg):
    """Trackercam: Freecam, die nach Tracker-Plan fotografiert (Gelbtafel, Hygrometer, Erde – was markiert ist).
    Die Auswertung bringt das Modul „tracker“; ist es aus, bleibt die Kamera eine gewöhnliche Freecam."""
    return cfg.get("modus") == "frei" and bool(cfg.get("tracker")) and modul_an("tracker") and modul_an("freecam")


def frei_intervall(cfg):
    """Minuten zwischen zwei Fotos einer Freecam – ein Modul darf den Plan bestimmen (Tracker), sonst wie eingestellt.
    Ohne das Modul „freecam“: 0 (keine Fotos, auch die Kamera selbst macht dann keine)."""
    if not modul_an("freecam"):
        return 0
    for iv in haken("frei_intervall", cfg):
        if iv is not None:
            return int(iv)
    return int(cfg.get("frei_intervall") or 0)


def frei_zeiten(cfg):
    """Aufnahmezeiten (Unix) der Freecam-Fotos der letzten 3 Tage – um Doppelte aus dem Kameraspeicher zu erkennen."""
    erg = []
    for tag in frei_tage(cfg)[:3]:
        for name in frei_fotos(cfg, tag):
            try:
                erg.append(datetime.fromisoformat(f"{tag}T{name[:8].replace('-', ':')}").timestamp())
            except ValueError:
                pass
    return erg


def modus_setzen(modus):
    """Pflanzenkamera ↔ Freecam ↔ Trackercam (Freecam mit Tracker-Plan). Nur ohne laufenden Grow; Fotos und Daten
    bleiben, wo sie sind."""
    cfg = lade_config()
    if modus not in ("frei", "pflanzen", "tracker") or (modus == "tracker" and not modul_an("tracker")) \
            or (modus != "pflanzen" and not modul_an("freecam")):
        raise ValueError(T("http.nicht_gefunden"))
    tracker = modus == "tracker"
    if modus == "tracker":
        modus = "frei"
    if modus == cfg.get("modus", "pflanzen") and (modus == "pflanzen" or tracker == bool(cfg.get("tracker"))):
        return
    if cfg["grow_laeuft"] or pause_info():
        raise ValueError(T("frei.erst_abschliessen"))
    cfg.update(modus=modus, grow_laeuft=False, einrichtung="")
    if modus == "frei":
        cfg["tracker"] = tracker
    speichere_config(cfg)
    melde("Kamera wird jetzt als Trackercam genutzt (Gelbtafel, Hygrometer, Erde)" if tracker else
          "Kamera wird jetzt als Freecam genutzt (Livebild und Fotos nach Plan)" if modus == "frei"
          else "Kamera wird wieder als Pflanzenkamera genutzt – neuen Grow einrichten")
    P().jetzt_foto.set()


def frei_pause_html():
    """Karte für eine Freecam, solange das Modul „freecam“ aus ist: Sie macht keine Fotos, alte Fotos bleiben liegen."""
    e = html.escape
    c = lade_config()
    an = f'<a href="/module"><button type="button">🧩 {T("modus.zu_modulen")}</button></a>' if darf_pfad("GET", "/module") else ""
    return (f'<div class="karte"><div class="klein">📹 {e(c["name"])}</div><h2 style="margin:4px 0 8px">{T("modus.frei_aus_titel")}</h2>'
            f'<p>{T("modus.frei_aus_text", ordner=e(str(frei_ordner(c))))}</p><div style="display:flex;gap:8px;flex-wrap:wrap">{an}'
            f'<form method="post" action="/modus" style="margin:0"><input type="hidden" name="modus" value="pflanzen">'
            f'<button class="zweit">🌱 {T("frei.zurueck_knopf")}</button></form></div></div>')


def frei_start(tag=""):
    """Übersicht einer Kamera im Modus „frei“."""
    if modul_an("freecam"):
        return seite_frei(tag)
    return seite(T("seite.uebersicht"), frei_pause_html() + netz_status(), aktiv="start")


def frei_karte_html(kam):
    """Karte einer Freecam auf „Alle Kameras“ und beim Workspace."""
    if modul_an("freecam"):
        return frei_karte(kam)
    return (f'<a href="{kam.basis}/" style="text-decoration:none;color:inherit"><div class="karte kamkarte"><div class="oben">📹 '
            f'{html.escape(kamera_name(kam))}</div><p class="klein">{T("modus.frei_aus_titel")}</p></div></a>')
