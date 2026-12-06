# Baustein von FloraSpec: Freecam: Fotos ohne Messung, Modus-Wahl.
# Kein eigenständiges Modul: floraspec.py lädt alle Bausteine der Reihe nach in einen gemeinsamen
# Namensraum (wie früher die eine große Datei). Reihenfolge und Übersicht: bausteine/README.md

# Eine Kamera ohne Grow: nur Livebild und – wenn gewünscht – Fotos nach festem Zeitplan (z. B. als Überwachungs-
# kamera). Fotos in voller Auflösung: <Ordner>/JJJJ-MM-TT/HH-MM-SS.jpg. Keine Messung, keine Pflanzen.
def frei_ordner(cfg):
    return Path(os.path.expanduser(cfg["archiv_ordner"]))


def intervall_text(minuten):
    if not minuten:
        return T("frei.intervall_aus")
    if minuten == 1:
        return T("frei.jede_minute")
    if minuten < 60:
        return T("frei.alle_minuten", n=minuten)
    if minuten == 60:
        return T("frei.jede_stunde")
    if minuten == 1440:
        return T("frei.einmal_am_tag")
    return T("frei.alle_stunden", n=f"{minuten / 60:g}")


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


def frei_foto():
    """Ein Foto in voller Auflösung speichern – ohne Auswertung."""
    cfg = lade_config()
    with P().foto_sperre:
        try:
            zeit, daten = foto_machen(cfg, 1)[0]
        except Exception as e:
            erreichbarkeit_merken(False, str(e))
            raise
    erreichbarkeit_merken(True)
    return frei_ablegen(cfg, zeit, daten)


def frei_ablegen(cfg, zeit, daten):
    """Foto in den Freecam-Ordner (Tag/HH-MM-SS.jpg); eingerichtete Tracker (Gelbtafel, Hygrometer, Erde) gleich auswerten."""
    ordner = frei_ordner(cfg) / zeit.strftime("%Y-%m-%d")
    ordner.mkdir(parents=True, exist_ok=True)
    ziel = freier_name(ordner / zeit.strftime("%H-%M-%S.jpg"))
    tmp = ordner / f".{ziel.name}.tmp"
    tmp.write_bytes(daten)
    ersetzen(tmp, ziel)
    frei_aufraeumen(cfg)
    if gelbtafel_aktiv(cfg):
        try:
            tracker_auswerten(cfg, zeit, ziel)
        except Exception as e:
            melde(f"Tracker: Auswerten fehlgeschlagen: {e!r}")
    if cfg.get("anzeige_an"):
        try:
            anzeige_auswerten(cfg, zeit, daten)
        except Exception as e:
            melde(f"Anzeige ablesen fehlgeschlagen: {e!r}")
    if substrat_aktiv(cfg):
        try:
            with Image.open(io.BytesIO(daten)) as b:
                substrat_auswerten(cfg, zeit, b.convert("RGB"))
        except Exception as e:
            melde(f"Substrat auswerten fehlgeschlagen: {e!r}")
    return ziel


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


def frei_aufraeumen(cfg):
    """Löscht Freecam-Fotos, die älter sind als eingestellt (0 = nie) – nur FloraSpec-eigene Dateien."""
    tage = int(cfg.get("frei_tage") or 0)
    if not tage:
        return
    grenze = (date.today() - timedelta(days=tage)).isoformat()
    n = 0
    for tag in frei_tage(cfg):
        if tag >= grenze:
            continue
        d = frei_ordner(cfg) / tag
        for name in frei_fotos(cfg, tag):
            (d / name).unlink(missing_ok=True)
            n += 1
        try:
            d.rmdir()                       # nur, wenn nichts anderes drin liegt
        except OSError:
            pass
    if n:
        melde(f"Aufgeräumt: {n} Freecam-Fotos gelöscht (älter als {tage} Tage)")


def frei_warten_und_fotografieren():
    """Wartet bis zum nächsten Termin (festes Raster ab Mitternacht) und macht dann ein Foto.
    Werden die Einstellungen geändert, kommt es ohne Foto zurück und plant neu."""
    cfg = lade_config()
    P().nur_planen = False
    iv = tracker_intervall(cfg) * 60
    if not iv:
        P().jetzt_foto.wait(30)
        P().jetzt_foto.clear()
        return
    if erreichbarkeit().get("fehler_seit"):
        iv = min(iv, 300)                   # Kamera weg: alle 5 Min. nachsehen, ob sie wieder da ist
    jetzt = datetime.now()
    mitternacht = jetzt.replace(hour=0, minute=0, second=0, microsecond=0)
    s = (jetzt - mitternacht).total_seconds()
    ziel = (mitternacht + timedelta(seconds=s + iv - s % iv)).timestamp()
    geweckt = P().jetzt_foto.wait(max(0, ziel - time.time()))
    P().jetzt_foto.clear()
    if geweckt or lade_config().get("modus") != "frei":
        return
    haupt = zusatz_haupt(lade_config())
    if haupt and mit_kamera(haupt, lambda: im_dunkeln(lade_config(), datetime.now())):
        return                              # Zusatzkamera: im Dunkeln des Grows keine Fotos (wie die Hauptkamera)
    if kamera_immer(lade_config()):         # die Kamera fotografiert selbst auf die SD-Karte – kurz danach abholen
        threading.Timer(90, P().puffer_wecken.set).start()
        return
    try:
        frei_foto()
    except Exception as e:
        melde(f"Fehler beim Foto: {e}")


def frei_art_text(c):
    """„🪰 Trackercam“ bzw. „📹 Freecam“."""
    return f'🪰 {T("tracker.trackercam")}' if tracker_an(c) else f'📹 {T("frei.titel")}'


def frei_felder(c):
    """Eigene Einstellungen der Freecam (Teil des Einstellungsformulars)."""
    e = html.escape
    wahl = "".join(f'<option value="{m}"{" selected" if str(m) == str(c.get("frei_intervall")) else ""}>'
                   f'{e(intervall_text(m))}</option>' for m in FREI_INTERVALLE)
    an = c["benachrichtigen"] not in (False, "", None)
    return (f'<fieldset><legend>📹 {T("frei.titel")}{hilfe_knopf("freecam")}</legend>'
            f'<label>{T("frei.feld_intervall")}</label><select name="frei_intervall">{wahl}</select>'
            f'<label>{T("frei.feld_ordner")}</label><input type="text" name="archiv_ordner" value="{e(str(c["archiv_ordner"] or ""))}" '
            f'placeholder="{e(T("form.archiv_ordner_leer"))}">'
            f'<label>{T("frei.feld_tage")}</label><input type="number" name="frei_tage" value="{e(str(c.get("frei_tage", 0)))}" '
            f'required min="0" max="365"><div class="klein">{T("frei.tage_hilfe")}</div>'
            f'<label>{T("form.kamera_warnung")}</label><input type="number" name="kamera_warnung_minuten" '
            f'value="{e(str(c["kamera_warnung_minuten"]))}" required min="10" max="1440">'
            f'<label><input type="checkbox" name="benachrichtigen" {"checked" if an else ""}> {T("form.desktop")}</label>'
            + zusatz_auswahl(c) + f'</fieldset>'
            f'<fieldset><legend>🪰 {T("tracker.titel")}</legend>'
            f'<label><input type="checkbox" name="tracker"{" checked" if c.get("tracker") else ""}> {T("tracker.feld_an")}</label>'
            f'<div class="klein">{T("tracker.feld_hilfe")}</div>'
            f'<label>{T("tracker.feld_fotos")}</label><input type="number" name="tracker_fotos_tag" '
            f'value="{e(str(c.get("tracker_fotos_tag", 10)))}" required min="2" max="48"></fieldset>')


def zusatz_auswahl(c):
    """Freecam-Einstellung: als Zusatzkamera zu einem Grow gehören (weitere Ansicht derselben Pflanzen)."""
    e = html.escape
    eigene = _aktuell.get()
    grows = [(k, mit_kamera(k, lade_config)) for k in KAMERAS.values() if k is not eigene and kamera_modus(k) == "pflanzen"]
    wahl = f'<option value="">{T("zusatz.keiner")}</option>' + "".join(
        f'<option value="{e(k.id)}"{" selected" if c.get("zusatz_zu") == k.id else ""}>{e(ck["name"])}</option>' for k, ck in grows)
    return (f'<label>{T("zusatz.feld")}</label><select name="zusatz_zu">{wahl}</select>'
            f'<div class="klein">{T("zusatz.feld_hilfe")}</div>')


def frei_lesen(form, c, kamera_id):
    wert = lambda k: form.get(k, [""])[0].strip()
    neu = {}
    try:
        neu["frei_intervall"] = int(wert("frei_intervall"))
    except ValueError:
        neu["frei_intervall"] = -1
    if neu["frei_intervall"] not in FREI_INTERVALLE:
        raise ValueError(T("fehler.frei_intervall"))
    for k, lo, hi, titel in (("frei_tage", 0, 365, T("frei.feld_tage")),
                             ("kamera_warnung_minuten", 10, 1440, T("feld.kamera_warnung")),
                             ("tracker_fotos_tag", 2, 48, T("tracker.feld_fotos"))):
        try:
            v = int(wert(k))
        except ValueError:
            raise ValueError(T("fehler.zahl", feld=titel)) from None
        if not lo <= v <= hi:
            raise ValueError(T("fehler.bereich", feld=titel, von=lo, bis=hi))
        neu[k] = v
    neu["archiv_ordner"] = archiv_ordner_lesen(wert("archiv_ordner"), c["name"], kamera_id)
    neu["benachrichtigen"] = "benachrichtigen" in form
    neu["tracker"] = "tracker" in form
    z = wert("zusatz_zu")
    if z and (z == kamera_id or z not in KAMERAS or kamera_modus(KAMERAS[z]) != "pflanzen"):
        raise ValueError(T("usb.ziel_fehlt"))
    neu["zusatz_zu"] = z
    return neu


def modus_setzen(modus):
    """Pflanzenkamera ↔ Freecam ↔ Trackercam (Freecam mit Tracker-Plan). Nur ohne laufenden Grow; Fotos und Daten
    bleiben, wo sie sind."""
    cfg = lade_config()
    if modus not in ("frei", "pflanzen", "tracker"):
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


def seite_frei(tag="", meldung="", fehler=False):
    """Übersicht der Freecam: Livebild, letztes Foto, Fotos eines Tages (als Tracker: dazu die Gelbtafel)."""
    cfg = lade_config()
    e = html.escape
    tage = frei_tage(cfg)
    tag = tag if tag in tage else (tage[0] if tage else "")
    fotos = frei_fotos(cfg, tag) if tag else []
    neuestes = ""
    if tage:
        letzte = frei_fotos(cfg, tage[0])
        if letzte:
            neuestes = f"{tage[0]}/{letzte[-1]}"
    if tracker_an(cfg):
        infos = [T("tracker.plan_alarm", n=TRACKER_ALARM_MIN) if tracker_stand().get("alarm")
                 else T("tracker.plan", n=int(cfg.get("tracker_fotos_tag") or 10))]
    else:
        infos = [T("frei.plan", plan=intervall_text(int(cfg.get("frei_intervall") or 0)))]
    if gelbtafel_aktiv(cfg) and tracker_stand().get("liste"):
        neuestes_zeigen = False             # das neueste Foto zeigt die Gelbtafel-Karte schon (mit Markierungen)
    else:
        neuestes_zeigen = True
    if neuestes:
        infos.append(T("frei.letztes", zeit=f"{neuestes[:10]} {neuestes[11:19].replace('-', ':')}"))
    held = f"""<div class="karte"><div class="klein">{frei_art_text(cfg)} · {e(cfg["name"])}</div>
<h2 style="margin:4px 0 8px">{e(cfg["name"])}{hilfe_knopf("freecam")}</h2>
<div class="infos">{"".join(f'<span class="info">{e(t)}</span>' for t in infos)}</div>
{live_html()}
{f'<p class="klein">{T("frei.neuestes")}</p><a href="/freifoto?f={urllib.parse.quote(neuestes)}" target="_blank">'
 f'<img class="foto" src="/freifoto?f={urllib.parse.quote(neuestes)}" alt=""></a>' if neuestes and neuestes_zeigen else ""}</div>"""
    if not tage:
        galerie = f'<p>{T("frei.keine")}</p>'
    else:
        wahl = "".join(f'<option value="{t}"{" selected" if t == tag else ""}>{t}</option>' for t in tage)
        zeigen = list(reversed(fotos))[:60]
        bilder = "".join(
            f'<a href="/freifoto?f={urllib.parse.quote(tag + "/" + f)}" target="_blank" title="{e(f[:8].replace("-", ":"))}">'
            f'<img src="/freifoto?f={urllib.parse.quote(tag + "/" + f)}&amp;klein=1" alt="" loading="lazy" '
            f'style="width:100%;border-radius:6px"><div class="klein" style="text-align:center">{e(f[:8].replace("-", ":"))}</div></a>'
            for f in zeigen)
        galerie = (f'<form method="get" action="/" style="margin:0 0 10px"><label>{T("frei.tag")}</label>'
                   f'<select name="tag" onchange="this.form.submit()">{wahl}</select></form>'
                   f'<p class="klein">{T("frei.anzahl", n=len(fotos))}'
                   + (" " + T("frei.nur_neueste", n=len(zeigen)) if len(fotos) > len(zeigen) else "")
                   + f'<br>{T("frei.ordner", pfad=e(str(frei_ordner(cfg))))}</p>'
                   f'<div style="display:grid;grid-template-columns:repeat(auto-fill,minmax(150px,1fr));gap:8px">{bilder}</div>')
    if tracker_an(cfg) or any(tracker_status(cfg).values()):
        held += tracker_ueberblick(cfg)
    if meldung:
        held = f'<div class="karte"><p class="{"minus" if fehler else "plus"}" style="margin:0"><b>{e(meldung)}</b></p></div>' + held
    return seite(T("seite.uebersicht"), held + netz_status() + f'<div class="karte"><h3 style="margin-top:0">🖼 {T("frei.fotos")}</h3>{galerie}</div>'
                 + f"""<div class="karte"><h3 style="margin-top:0">{T("start.protokoll")}{hilfe_knopf("protokoll")}</h3>
<pre>{e(chr(10).join(reversed(P().log)))}</pre></div>""", nachladen=True, aktiv="start")


def frei_karte(kam):
    """Karte einer Freecam auf „Alle Kameras“."""
    token = _aktuell.set(kam)
    try:
        cfg = lade_config()
        e = html.escape
        tage = frei_tage(cfg)
        letzte = frei_fotos(cfg, tage[0]) if tage else []
        bild = (f'<img class="foto" src="{kam.basis}/freifoto?f={urllib.parse.quote(tage[0] + "/" + letzte[-1])}&amp;klein=1">'
                if letzte else "")
        hinweis = T("alle.ausfall") if kamera_ausfall() else ""
        if tracker_an(cfg):
            s = tracker_stand()
            letzte = next((x for x in reversed(s.get("liste") or []) if x.get("n") is not None), None)
            if s.get("alarm"):
                hinweis = (hinweis + " " if hinweis else "") + "🚨 " + T("tracker.alarm_kurz", neu=s["alarm"]["n"] - s["alarm"]["basis"])
            elif letzte:
                bild += f'<p class="klein">🪰 {T("tracker.kurz", anzahl=tiere_anzahl(letzte["n"]))}</p>'
        return f"""<a href="{kam.basis}/" style="text-decoration:none;color:inherit">
<div class="karte kamkarte"><div class="oben">{"🪰" if tracker_an(cfg) else "📹"} {e(cfg["name"])}</div>
<h3 style="margin:2px 0 10px">{T("tracker.trackercam") if tracker_an(cfg) else T("frei.titel")}</h3>{bild}
{f'<p style="color:var(--minus)"><b>{e(hinweis)}</b></p>' if hinweis else ""}
<p class="klein">{e(T("frei.plan", plan=intervall_text(int(cfg.get("frei_intervall") or 0))))}<br>{e(cfg["kamera_url"])}</p></div></a>"""
    finally:
        _aktuell.reset(token)
