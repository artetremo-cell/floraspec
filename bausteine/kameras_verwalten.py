# Baustein von FloraSpec: Kameras zuordnen und löschen.
# Kein eigenständiges Modul: floraspec.py lädt alle Bausteine der Reihe nach in einen gemeinsamen
# Namensraum (wie früher die eine große Datei). Reihenfolge und Übersicht: bausteine/README.md

# Ein Eintrag in config.json („kamera-1“ …) ist ein Platz: Grow bzw. Freecam mit allen Daten. Die Kamera-Hardware
# (Adresse, Passwort, Zertifikat und was FloraSpec über das Gerät weiß) lässt sich jederzeit einem anderen Platz geben;
# der bisherige Platz bekommt dann dessen Kamera (Tausch) oder bleibt ohne Kamera, bis wieder eine zugeordnet wird.
HARDWARE_FELDER = ("kamera_url", "kamera_passwort", "kamera_zertifikat")
HARDWARE_DATEIEN = ("kamera_info.json", "kamera_laufzeit.json", "erreichbar.json", "puffer.json")
ZUORDNEN_NEU = ("frei_neu", "grow_neu", "tracker_neu")
verwalten_sperre = threading.Lock()


def mit_kamera(kam, f, *args, **kw):
    """f() mit dieser Kamera als „aktueller“ ausführen (z. B. von der System-Seite aus)."""
    token = _aktuell.set(kam)
    try:
        return f(*args, **kw)
    finally:
        _aktuell.reset(token)


def neue_kamera_id(roh):
    vorhanden = {e["id"] for e in roh["kameras"]}
    n = 1
    while f"kamera-{n}" in vorhanden or (KAMERA_ORDNER / f"kamera-{n}").exists():
        n += 1
    return f"kamera-{n}"


def platz_beschreibung(c):
    """Kurzbeschreibung eines Platzes für Auswahllisten: Name · Grow/Pflanzen bzw. Freecam."""
    if zusatz_haupt(c):
        art = T("zusatz.an", grow=kamera_name(zusatz_haupt(c)))
    elif c.get("modus") == "frei":
        art = T("kameras.freecam")
    elif c["grow_laeuft"]:
        namen = ", ".join(p.get("name", "") for p in c["pflanzen"][:4]) + (" …" if len(c["pflanzen"]) > 4 else "")
        art = f'{c["grow_name"] or T("kameras.grow_laeuft")} ({namen})'
    else:
        art = T("kameras.kein_grow")
    return f'{c["name"]} · {art}'


def zusatz_haupt(c):
    """Freecam als Zusatzkamera eines Grows: die Kamera (Platz) des Grows, sonst None."""
    return KAMERAS.get(c.get("zusatz_zu") or "") if c.get("modus") == "frei" else None


def zusatz_kameras(kid):
    """Zusatzkameras, die an diesem Grow hängen."""
    return [k for k in list(KAMERAS.values()) if k.id != kid and mit_kamera(k, lade_config).get("zusatz_zu") == kid
            and kamera_modus(k) == "frei"]


def zusatz_karte():
    """Übersicht eines Grows: das neueste Foto jeder Zusatzkamera (weitere Ansichten derselben Pflanzen)."""
    e = html.escape
    teile = []
    for k in zusatz_kameras(P().id):
        c = mit_kamera(k, lade_config)
        bild = f'<p class="klein">{T("zusatz.noch_kein_foto")}</p>'
        for tag in frei_tage(c)[:2]:
            fotos = frei_fotos(c, tag)
            if fotos:
                f = urllib.parse.quote(f"{tag}/{fotos[-1]}")
                bild = (f'<a href="{k.basis}/"><img class="foto" src="{k.basis}/freifoto?f={f}&klein=1" loading="lazy"></a>'
                        f'<div class="klein">{e(tag)} {e(fotos[-1][:8].replace("-", ":"))}</div>')
                break
        verwalten = (f' · <a href="/kamera_verwalten?kamera={urllib.parse.quote(k.id)}">{T("zusatz.zur_haupt")}</a>'
                     if darf_pfad("GET", "/kamera_verwalten") else "")
        teile.append(f'<div><b>📹 {e(c["name"])}</b>{bild}<p class="klein"><a href="{k.basis}/">{T("zusatz.ansehen")}</a>'
                     f'{verwalten}</p></div>')
    if not teile:
        return ""
    return (f'<div class="karte"><h3 style="margin-top:0">📹 {T("zusatz.titel")}</h3><p class="klein">{T("zusatz.text")}</p>'
            f'<div class="zwei">{"".join(teile)}</div></div>')


def hardware_text(c):
    if not c.get("kamera_url"):
        return T("zuordnen.keine_kamera_kurz")
    return urllib.parse.urlsplit(c["kamera_url"]).hostname or c["kamera_url"]


def _hardware_tauschen(a, b):
    """Kamera-Hardware zwischen zwei Plätzen tauschen (b=None: Platz a gibt seine Kamera ab → leer).
    Nur unter verwalten_sperre und mit beiden foto_sperren aufrufen."""
    for name in HARDWARE_DATEIEN:
        pa, pb = a.ordner / name, (b.ordner / name if b else None)
        tmp = a.ordner / (name + ".tausch")
        if pa.exists():
            os.replace(pa, tmp)
        if pb and pb.exists():
            os.replace(pb, pa)
        if tmp.exists():
            if pb:
                os.replace(tmp, pb)
            else:
                tmp.unlink()


def _nach_neuer_hardware(kam, alt_url):
    """Platz hat eine andere Kamera bekommen: laufender Grow → wie beim Kamera-Tausch neu ausrichten/einmessen."""
    def innen():
        c = lade_config()
        haken("kamera_wechsel", kam.id)
        kam.anzeige_bild = None
        zustand("zertifikat_fremd", "")
        if not c["kamera_url"]:
            melde(f"Kamera {alt_url or '–'} wurde einem anderen Platz zugeordnet – hier ist jetzt keine Kamera")
        else:
            melde(f"Kamera zugeordnet: {c['kamera_url']} (vorher {alt_url or 'keine'})")
        if not modul_an("kamera"):
            pass                                # ohne Fotos gibt es nichts auszurichten
        elif c.get("modus") != "frei" and c["grow_laeuft"] and c["kamera_url"]:
            pause = umhaengen_pause() or {"seit": datetime.now().replace(microsecond=0).isoformat(), "tausch": True}
            pause["eingebunden"] = datetime.now().replace(microsecond=0).isoformat()
            json_schreiben(kam.pause, pause)
            melde("Neue Kamera am laufenden Grow: Aufnahme pausiert, bis sie ausgerichtet ist "
                  f"(„Kamera umhängen → Fertig“, sonst automatisch nach {PAUSE_MAX_MIN} Min.)")
        elif c.get("modus") != "frei" and c["grow_laeuft"] and not c["kamera_url"]:
            if not pause_info():
                json_schreiben(kam.pause, {"seit": datetime.now().replace(microsecond=0).isoformat(), "tausch": True})
                melde("Grow ohne Kamera: Aufnahme pausiert, bis eine Kamera zugeordnet ist")
    mit_kamera(kam, innen)
    kam.alle_wecken()


def kamera_zuordnen(quelle, ziel, name="", ip="", passwort=None, entfernen=False):
    """Die Kamera von Platz quelle wandert nach ziel: eine andere Platz-ID (Tausch der Kameras), „frei_neu“ (neue
    Freecam) oder „grow_neu“ (neuer Platz für einen neuen Grow). entfernen=True: Platz quelle danach löschen.
    Gibt die ID des Platzes zurück, der jetzt die Kamera hat."""
    if passwort is not None:
        login_bestaetigen(ip, passwort)
    with verwalten_sperre:
        a = KAMERAS.get(quelle)
        if not a:
            raise ValueError(T("usb.ziel_fehlt"))
        ca = mit_kamera(a, lade_config)
        if (ziel.startswith("zusatz:") or ziel in ("frei_neu", "tracker_neu")) and not modul_an("freecam"):
            raise ValueError(T("usb.ziel_fehlt"))
        if ziel.startswith("zusatz:"):
            haupt = KAMERAS.get(ziel[7:])
            ch = mit_kamera(haupt, lade_config) if haupt and haupt is not a else None
            if not ch or ch.get("modus", "pflanzen") != "pflanzen":
                raise ValueError(T("usb.ziel_fehlt"))
            if not ca["kamera_url"]:
                raise ValueError(T("zuordnen.quelle_leer"))
            if ca.get("modus") == "frei" or not (ca["grow_laeuft"] or pause_info_von(a)):
                # Platz ohne laufenden Grow (frisch eingebunden, Freecam): wird selbst zur Zusatzkamera
                def umstellen():
                    c = lade_config()
                    c.update(modus="frei", zusatz_zu=haupt.id, einrichtung="", grow_laeuft=False,
                             frei_intervall=c.get("frei_intervall") if c.get("modus") == "frei" else ch["intervall_minuten"])
                    if c["frei_intervall"] not in FREI_INTERVALLE:
                        c["frei_intervall"] = 30
                    speichere_config(c)
                mit_kamera(a, umstellen)
                a.jetzt_foto.set()
                melde(f"„{ca['name']}“ ist jetzt Zusatzkamera an „{ch['name']}“")
                ziel_id = quelle
                entfernen = False
            else:
                ziel_id = None
        else:
            ziel_id = None
        if ziel_id:
            pass
        elif ziel in ZUORDNEN_NEU or ziel.startswith("zusatz:"):
            if not ca["kamera_url"]:
                raise ValueError(T("zuordnen.quelle_leer"))
            with config_sperre:
                roh = lade_gesamt()
                kid = neue_kamera_id(roh)
                eintrag = {"id": kid, "name": (name.strip()[:60] or f'{ca["name"]} 2'), "grow_laeuft": False,
                           "modus": "pflanzen" if ziel == "grow_neu" else "frei", "tracker": ziel == "tracker_neu"}
                if ziel.startswith("zusatz:"):
                    eintrag.update(zusatz_zu=ziel[7:], frei_intervall=ch["intervall_minuten"]
                                   if ch["intervall_minuten"] in FREI_INTERVALLE else 30)
                eintrag.update({k: ca.get(k, "") for k in HARDWARE_FELDER})
                for e in roh["kameras"]:
                    if e["id"] == quelle:
                        e.update({k: "" for k in HARDWARE_FELDER})
                roh["kameras"].append(eintrag)
                speichere_gesamt(roh)
            b = kamera_starten(kid, starten=False)
            with a.foto_sperre, b.foto_sperre:
                _hardware_tauschen(a, b)
            b.starten()
            _nach_neuer_hardware(a, ca["kamera_url"])
            _nach_neuer_hardware(b, "")
            ziel_id = kid
        else:
            b = KAMERAS.get(ziel)
            if not b or ziel == quelle:
                raise ValueError(T("usb.ziel_fehlt"))
            cb = mit_kamera(b, lade_config)
            if not ca["kamera_url"] and not cb["kamera_url"]:
                raise ValueError(T("zuordnen.quelle_leer"))
            with a.foto_sperre, b.foto_sperre:
                with config_sperre:
                    roh = lade_gesamt()
                    ea = next(e for e in roh["kameras"] if e["id"] == quelle)
                    eb = next(e for e in roh["kameras"] if e["id"] == ziel)
                    for k in HARDWARE_FELDER:
                        ea[k], eb[k] = cb.get(k, ""), ca.get(k, "")
                    speichere_gesamt(roh)
                _hardware_tauschen(a, b)
            _nach_neuer_hardware(a, ca["kamera_url"])
            _nach_neuer_hardware(b, cb["kamera_url"])
            ziel_id = ziel
        melde(f"Kamera von „{ca['name']}“ ({quelle}) → {ziel_id}")
    if entfernen:
        kamera_loeschen(quelle)
    return ziel_id


def pause_info_von(kam):
    return json_lesen(kam.pause, None)


def kamera_sicherung_ordner(kid, name):
    zeit = datetime.now().strftime("%Y%m%d-%H%M%S")
    return freier_name(SICHERUNG_ORDNER / f"geloeschte-kamera-{ordnername(name) or kid}-{zeit}")   # zwei in derselben Sekunde


def kamera_loeschen(kid, ip="", passwort=None, grow_verwerfen=False):
    """Platz (Kamera-Eintrag) entfernen: Fäden stoppen, Eintrag aus der config, Ordner mit allen Daten (Grows,
    Messungen, Tagebuch) in eine Sicherung verschieben. Tagesfotos im Archivordner bleiben, wo sie sind."""
    if passwort is not None:
        login_bestaetigen(ip, passwort)
    with verwalten_sperre:
        kam = KAMERAS.get(kid)
        if not kam:
            raise ValueError(T("usb.ziel_fehlt"))
        c = mit_kamera(kam, lade_config)
        if c["grow_laeuft"] and c.get("modus") != "frei" and not grow_verwerfen:
            raise ValueError(T("loeschen.grow_laeuft"))
        for k in zusatz_kameras(kid):
            def loesen():
                c2 = lade_config()
                c2["zusatz_zu"] = ""
                speichere_config(c2)
            mit_kamera(k, loesen)
        with kam.foto_sperre, kam.sperre:
            kam.entfernt = True
            with config_sperre:
                roh = lade_gesamt()
                eintrag = next((e for e in roh["kameras"] if e["id"] == kid), {})
                roh["kameras"] = [e for e in roh["kameras"] if e["id"] != kid]
                speichere_gesamt(roh)
            KAMERAS.pop(kid, None)
            messwerte_stilllegen(kid)
        kam.alle_wecken()
        ziel = kamera_sicherung_ordner(kid, c["name"])
        ziel.parent.mkdir(parents=True, exist_ok=True)
        if kam.ordner.exists():
            verschieben(kam.ordner, ziel)
        ziel.mkdir(parents=True, exist_ok=True)
        json_schreiben(ziel / "eintrag.json", {k: v for k, v in eintrag.items() if k not in GEHEIME_FELDER})
        for k in lade_konten():
            t = konto_nachrichten(k)
            if t["kameras"] and kid in t["kameras"]:
                konto_nachrichten_aendern(k["id"], kameras=[i for i in t["kameras"] if i != kid])
        haken("kamera_wechsel", kid)
    melde(f"Kamera „{c['name']}“ ({kid}, {c['kamera_url'] or 'ohne Kamera'}) gelöscht – Daten gesichert in {ziel}")
    return ziel


def freie_kameras():
    """Plätze mit Kamera, aber ohne Aufgabe (Pflanzenmodus ohne Grow und ohne Einrichtung) – z. B. frisch eingebunden."""
    frei = []
    for k in KAMERAS.values():
        c = mit_kamera(k, lade_config)
        if c["kamera_url"] and c.get("modus", "pflanzen") == "pflanzen" and not c["grow_laeuft"] and not c["einrichtung"]:
            frei.append(k)
    return frei


def seite_kamera_verwalten(kid, meldung="", fehler=False):
    """Eine Kamera einem anderen Platz zuordnen (Grow, neue Freecam, neuer Grow) oder den Platz löschen."""
    e = html.escape
    kam = KAMERAS.get(kid)
    if not kam:
        return None
    c = mit_kamera(kam, lade_config)
    andere = [(k, mit_kamera(k, lade_config)) for k in KAMERAS.values() if k is not kam]
    hat = bool(c["kamera_url"])
    pw = (f'<label>{T("usb.login_passwort")}</label>'
          f'<input type="password" name="login_passwort" required autocomplete="current-password">')
    if hat:
        optionen = "".join(
            f'<label style="display:block;margin:6px 0"><input type="radio" name="ziel" value="{e(k.id)}" required> '
            f'{T("zuordnen.an_platz", platz=e(platz_beschreibung(ck)))}<span class="klein"> – '
            + (T("zuordnen.tausch_mit", kamera=e(hardware_text(ck))) if ck["kamera_url"] else T("zuordnen.platz_leer"))
            + '</span></label>' for k, ck in andere)
        optionen += "".join(
            f'<label style="display:block;margin:6px 0"><input type="radio" name="ziel" value="zusatz:{e(k.id)}" required> '
            f'➕ {T("zuordnen.zusatz", grow=e(ck["name"]))}<span class="klein"> – {T("zuordnen.zusatz_hilfe")}</span></label>'
            for k, ck in andere if modul_an("freecam") and ck.get("modus", "pflanzen") == "pflanzen" and (ck["grow_laeuft"] or ck["einrichtung"]))
        optionen += (f'<label style="display:block;margin:6px 0"><input type="radio" name="ziel" value="grow_neu" required> '
                     f'🌱 {T("zuordnen.grow_neu")}</label>'
                     + (f'<label style="display:block;margin:6px 0"><input type="radio" name="ziel" value="frei_neu" required> '
                        f'📹 {T("zuordnen.frei_neu")}</label>' if modul_an("freecam") else "")
                     + (f'<label style="display:block;margin:6px 0"><input type="radio" name="ziel" value="tracker_neu" required> '
                        f'🪰 {T("zuordnen.tracker_neu")}</label>' if modul_an("tracker") and modul_an("freecam") else "") +
                     f'<label>{T("zuordnen.neuer_name")}</label><input type="text" name="name" maxlength="60" '
                     f'placeholder="{e(T("zuordnen.neuer_name_bsp"))}">')
        zuordnen = f"""<div class="karte"><h3 style="margin-top:0">🔀 {T("zuordnen.titel")}</h3>
<p>{T("zuordnen.text", kamera=f"<b>{e(hardware_text(c))}</b>", platz=f"<b>{e(c['name'])}</b>")}</p>
<form method="post" action="/kamera_zuordnen"><input type="hidden" name="quelle" value="{e(kid)}">{optionen}
<label style="display:block;margin:10px 0"><input type="checkbox" name="entfernen" value="1"> {T("zuordnen.entfernen", platz=e(c["name"]))}</label>
<p class="klein">{T("zuordnen.hinweis")}</p>{pw}
<p><button>🔀 {T("zuordnen.knopf")}</button></p></form></div>"""
    else:
        quellen = [(k, ck) for k, ck in andere if ck["kamera_url"]]
        usb_knopf = (f'<p><a href="/usb?kamera={e(urllib.parse.quote(kid))}"><button type="button">🔌 {T("usb.knopf")}</button></a></p>'
                     if modul_an("einbinden") else "")
        optionen = "".join(
            f'<label style="display:block;margin:6px 0"><input type="radio" name="quelle" value="{e(k.id)}" required> '
            f'📷 {e(hardware_text(ck))} <span class="klein">({e(platz_beschreibung(ck))})</span></label>' for k, ck in quellen)
        zuordnen = f"""<div class="karte"><h3 style="margin-top:0">🔀 {T("zuordnen.holen_titel")}</h3>
<p>{T("zuordnen.holen_text", platz=f"<b>{e(c['name'])}</b>")}</p>""" + (f"""
<form method="post" action="/kamera_zuordnen"><input type="hidden" name="ziel" value="{e(kid)}">{optionen}{pw}
<p><button>🔀 {T("zuordnen.knopf")}</button></p></form>""" if quellen else f'<p>{T("zuordnen.keine_quellen")}</p>') + f"""
{usb_knopf}</div>"""
    laeuft = c["grow_laeuft"] and c.get("modus") != "frei"
    loeschen = f"""<div class="karte" style="border:2px solid var(--gefahr)"><h3 style="margin-top:0">🗑 {T("loeschen.titel")}</h3>
<p>{T("loeschen.text", platz=f"<b>{e(c['name'])}</b>", ordner=f"<code>{e(str(SICHERUNG_ORDNER))}</code>")}</p>
<form method="post" action="/kamera_loeschen" onsubmit="return confirm({e(json.dumps(T("loeschen.frage", platz=c["name"])))})">
<input type="hidden" name="kamera" value="{e(kid)}">""" + (
        f'<p class="minus">{T("loeschen.grow_warnung")}</p><label style="display:block;margin:6px 0">'
        f'<input type="checkbox" name="grow_verwerfen" value="1" required> {T("loeschen.grow_verstanden")}</label>'
        if laeuft else "") + f"""{pw}<p><button class="gefahr">🗑 {T("loeschen.knopf")}</button></p></form></div>"""
    kopf = (f'<p><a href="/system#kameraliste">← {T("nav.system")}</a> · '
            f'<a href="{kam.basis}/">{T("nav.uebersicht")}</a></p>')
    meld = (f'<div class="karte" style="border:2px solid {"var(--gefahr)" if fehler else "var(--akzent)"}">{e(meldung)}</div>'
            if meldung else "")
    return seite(T("zuordnen.seite", platz=c["name"]),
                 f'<h2>📷 {e(c["name"])} <span class="klein">({e(hardware_text(c))})</span></h2>{kopf}{meld}{zuordnen}{loeschen}',
                 aktiv="system")
