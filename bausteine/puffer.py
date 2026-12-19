# Baustein von FloraSpec: Fotospeicher der Kamera (ab floraspec-7).
# Kein eigenständiges Modul: floraspec.py lädt alle Bausteine der Reihe nach in einen gemeinsamen
# Namensraum (wie früher die eine große Datei). Reihenfolge und Übersicht: bausteine/README.md

# Meldet sich FloraSpec länger nicht bei der Kamera (PC aus, WLAN weg …), fotografiert sie nach dem zuletzt geschickten
# Plan selbst weiter – auf die SD-Karte, ohne Karte in ihren internen Speicher (8 MB). FloraSpec schickt den Plan alle
# PUFFER_ABSTAND_S Sekunden (das ist zugleich das Lebenszeichen) und holt danach gespeicherte Fotos ab: in
# Aufnahme-Reihenfolge, Zeit berichtigt, ausgewertet wie ein eigenes Foto, dann auf der Kamera gelöscht – außer
# „auf der SD-Karte behalten“ ist an (dann wird dort nur die Zeit im Foto berichtigt).
PUFFER_FIRMWARE = 7
PUFFER_ABSTAND_S = 300
PUFFER_WARTEN_MIN = 15              # so lange über das Foto-Intervall hinaus, bis die Kamera selbst fotografiert
PUFFER_DOPPELT_S = int(os.environ.get("FLORASPEC_PUFFER_DOPPELT_S") or 90)   # gibt es schon ein Foto so nah an dieser
#                                                                           Zeit, wird das gespeicherte nicht gewertet
PUFFER_EXIF_LAENGE = 186            # siehe firmware/FloraSpecCam/puffer_exif.h
PUFFER_BESCHREIBUNG = (62, 64)      # Stelle und Länge der Beschreibung „planty b=… u=… t=… q=…“ (Kennzeichen bleibt)
PUFFER_DATUM = (126, 166)           # DateTime und DateTimeOriginal (je 20 Bytes, Ortszeit)
PUFFER_NAME = re.compile(r"F\d{8}\.jpg")


def firmware_nr(text):
    m = re.fullmatch(r"(?:floraspec|planty)-(\d+)", str(text or ""))  # ALT_PLANTY: Firmware vor der Umbenennung
    return int(m.group(1)) if m else 0


# Kamera-Verbund = Modul „verbund“. Ohne das Modul ist keine Kamera im Verbund – und das wird ihr auch gesagt.
def im_verbund_rolle():
    """0 = kein Verbund, 1 = Server-Kamera, 2 = liefert an die Server-Kamera."""
    return verbund_rolle() if modul_an("verbund") else 0


def im_verbund_selbst():
    return modul_an("verbund") and verbund_selbst()


def im_verbund_plan():
    """Verbund-Teil von /puffer/plan. Ohne Modul: „kein Verbund“ (nur an Firmware, die das Feld kennt)."""
    if modul_an("verbund"):
        return verbund_plan_werte()
    fw = firmware_nr(kamera_info().get("firmware"))
    return {**({"vrol": 0} if fw >= 8 else {}), **({"vsel": 0} if fw >= 11 else {})}


def puffer_zustand():
    return json_lesen(P().ordner / "puffer.json", {})


def puffer_zustand_merken(**neu):
    z = puffer_zustand()
    z.update(neu)
    json_schreiben(P().ordner / "puffer.json", z)
    return z


def puffer_auswertbar(cfg):
    """Fotos gehören gerade zu einem Grow: läuft, keine Pause (Umhängen), keine Einrichtung.
    Freecam/Tracker: wenn sie nach Plan fotografiert (die Fotos landen dann im Freecam-Ordner)."""
    if cfg.get("modus") == "frei":
        return bool(frei_intervall(cfg))
    return bool(cfg["grow_laeuft"] and cfg.get("modus") != "frei" and not cfg.get("einrichtung") and not pause_info())


def puffer_soll_an(cfg):
    """Soll die Kamera selbst weiterfotografieren? Im selbstständigen Verbund immer (wenn es etwas aufzunehmen gibt)."""
    return (bool(cfg.get("puffer_an")) or im_verbund_selbst()) and puffer_auswertbar(cfg)


def puffer_dunkel(cfg):
    """(von, bis) in Minuten ab Mitternacht, in denen die Kamera nicht fotografieren soll; (-1, -1) = immer."""
    if cfg.get("modus") == "frei":          # Freecam: rund um die Uhr; als Zusatzkamera wie ihr Grow
        haupt = zusatz_haupt(cfg)
        return mit_kamera(haupt, lambda: puffer_dunkel(lade_config())) if haupt else (-1, -1)
    s = sonnenzeiten(cfg)
    if s is not None:
        if s == "tag":
            return -1, -1
        if s == "nacht":
            return 0, 1439
        return int(s[1]) % 1440, int(s[0]) % 1440
    plan = licht_plan(cfg)
    if not plan or plan[0] == plan[1]:
        return -1, -1
    return plan[1], plan[0]


def kamera_immer(cfg):
    """Modus „Kamera fotografiert immer selbst“ wirksam? Nur mit SD-Karte (ohne Karte: FloraSpec fotografiert wieder).
    Im selbstständigen Verbund (floraspec-11) immer – die Fotos gehen an die Server-Kamera, FloraSpec holt sie dort ab."""
    if im_verbund_selbst():
        return True
    return bool(cfg.get("kamera_immer") and cfg.get("puffer_an") and puffer_moeglich(cfg)
                and puffer_zustand().get("speicher") == "sd")


def puffer_plan(cfg, an=None):
    von, bis = puffer_dunkel(cfg)
    iv = max(1, min(1440, frei_intervall(cfg) if cfg.get("modus") == "frei" else int(cfg["intervall_minuten"])))
    tz = int(datetime.now().astimezone().utcoffset().total_seconds())
    return {"zeit": int(time.time()), "tz": tz, "an": int(puffer_soll_an(cfg) if an is None else an), "iv": iv,
            "warten": min(2880, iv + PUFFER_WARTEN_MIN), "fs": int(cfg["foto_aufloesung"]), "dvon": von, "dbis": bis,
            "beh": int(puffer_behalten(cfg)), "immer": int(kamera_immer(cfg)), **im_verbund_plan()}


def puffer_behalten(cfg):
    """Fotos nach dem Abholen auf der Kamera lassen? Eingestellt – oder die Server-Kamera im selbstständigen Verbund
    (ihre SD-Karte ist das Archiv für FloraSpec UND die App, sie räumt selbst auf, wenn sie voll wird)."""
    return bool(cfg.get("puffer_behalten")) or (im_verbund_selbst() and im_verbund_rolle() == 1)


def puffer_moeglich(cfg):
    return firmware_nr(kamera_info().get("firmware")) >= PUFFER_FIRMWARE


def puffer_zeiten(fotos, boot, uptime, jetzt):
    """Aufnahmezeit jedes gespeicherten Fotos (Unix-Zeit, Art "p" genau / "e" geschätzt). Gerechnet wird je
    Kamerastart (Neustart-Nr. b) mit dessen Startzeit: Foto-Zeit = Start + Laufzeit beim Foto (u).
    - Laufender Start: Start = jetzt − Laufzeit jetzt – genau, auch wenn die Kamera die Uhr nur geschätzt hatte.
    - Frühere Starts, neueste zuerst: Start aus dem letzten Foto mit Zeit von FloraSpec (t − u), sonst aus dem letzten
      mit geschätzter Zeit; ohne jede Zeit (oder wenn er dann in den nächsten Start hineinragte): direkt vor dem
      nächsten Start. Abstände der Fotos innerhalb eines Starts stimmen immer (Laufzeit der Kamera)."""
    nach_start = {}
    for i, f in enumerate(fotos):
        nach_start.setdefault(f["b"], []).append(i)
    erg = [None] * len(fotos)
    naechster = jetzt - uptime
    for b in sorted(nach_start, reverse=True):
        nummern = nach_start[b]
        if b == boot:
            start, q = jetzt - uptime, "p"
        else:
            letzte_u = max(fotos[i]["u"] for i in nummern)
            start = q = None
            for art in ("p", "e"):
                mit_zeit = [i for i in nummern if fotos[i].get("t") and fotos[i].get("q") == art]
                if mit_zeit:
                    letztes = max(mit_zeit, key=lambda i: fotos[i]["u"])
                    start, q = fotos[letztes]["t"] - fotos[letztes]["u"], art
                    break
            if start is None or start + letzte_u >= naechster:
                start, q = naechster - letzte_u - 1, "e"
        for i in nummern:
            erg[i] = (min(start + fotos[i]["u"], jetzt), q)
        naechster = min(naechster, start)
    return erg


def puffer_exif_zeit(daten, t, q):
    """Zeit im FloraSpec-Kopf des Fotos berichtigen (wie die Kamera bei /puffer/zeit) – Beschreibung, DateTime und
    DateTimeOriginal. Fotos ohne FloraSpec-Kopf bleiben, wie sie sind."""
    stelle, laenge = PUFFER_BESCHREIBUNG
    roh = daten[stelle:stelle + laenge]
    m = re.match(rb"planty b=(\d+) u=(\d+) t=\d+ q=.", roh)
    if len(daten) < PUFFER_EXIF_LAENGE or daten[:4] != b"\xff\xd8\xff\xe1" or not m:
        return daten
    text = f"planty b={int(m.group(1)):05d} u={int(m.group(2)):010d} t={int(t):010d} q={q}".encode()
    text = text.ljust(laenge - 1)[:laenge - 1] + b"\0"
    datum = datetime.fromtimestamp(t).strftime("%Y:%m:%d %H:%M:%S").encode() + b"\0"
    neu = bytearray(daten)
    neu[stelle:stelle + laenge] = text
    for d in PUFFER_DATUM:
        neu[d:d + 20] = datum
    return bytes(neu)


def puffer_abholen(cfg):
    """Gespeicherte Fotos von der Kamera holen und auswerten. Gibt (abgeholt, gewertet) zurück."""
    abgeholt = gewertet = 0
    if not puffer_auswertbar(cfg):          # Fotos bleiben auf der Kamera, bis sie wieder zu einem Grow passen
        return abgeholt, gewertet
    z = puffer_zustand()
    frei = cfg.get("modus") == "frei"
    vorher_zeiten = frei_zeiten(cfg) if frei else [datetime.fromisoformat(m["zeit"]).timestamp() for m in lese_messungen()]
    behalten = puffer_behalten(cfg)
    immer = kamera_immer(cfg)
    for _ in range(100_000):
        liste = json.loads(kamera_anfrage(cfg, f"/puffer/liste?ab={z.get('bis', 0) + 1}", 20))
        if liste.get("id") != z.get("liste_id"):          # andere SD-Karte / neu formatiert: von vorn
            if z.get("liste_id") is not None and z.get("bis"):
                melde("Kameraspeicher gewechselt (andere SD-Karte oder neu eingerichtet) – Fotos darauf werden neu abgeholt")
            z = puffer_zustand_merken(liste_id=liste.get("id"), bis=0)
            continue
        fotos = [f for f in liste.get("fotos", []) if PUFFER_NAME.fullmatch(str(f.get("n", "")))
                 and int(f["n"][1:9]) > z.get("bis", 0)]
        if not fotos:
            # Alles bis zur nächsten Nummer ist erledigt (die Kamera zählt erst nach fertig geschriebenem Foto hoch)
            if int(liste.get("naechste_nr", 1)) - 1 > z.get("bis", 0):
                puffer_zustand_merken(bis=int(liste["naechste_nr"]) - 1)
            break
        # selbstständiges Mitglied (Server lange weg): nichts löschen – es liefert die Fotos später noch an den Server
        sd_behalten = (behalten and liste.get("speicher") == "sd") or (im_verbund_selbst() and im_verbund_rolle() == 2)
        zeiten = puffer_zeiten(fotos, liste["boot"], liste["uptime_s"], time.time())
        for f, (t, q) in zip(fotos, zeiten):
            daten = kamera_anfrage(cfg, "/puffer/foto?n=" + f["n"], 60)
            if len(daten) != f["g"]:
                raise OSError(f"{f['n']}: {len(daten)} statt {f['g']} Bytes übertragen")
            try:
                Image.open(io.BytesIO(daten)).verify()
                kaputt = False
            except Exception:
                kaputt = True
            t = int(t)
            zeit = datetime.fromtimestamp(t)
            if kaputt:
                melde(f"Foto {f['n']} aus dem Kameraspeicher ist beschädigt – übersprungen")
            elif frei:
                daten = puffer_exif_zeit(daten, t, q)
                if any(abs(v - t) < PUFFER_DOPPELT_S for v in vorher_zeiten):
                    melde(f"Foto {f['n']} ({zeit:%d.%m. %H:%M}) aus dem Kameraspeicher: gibt es schon")
                else:
                    frei_ablegen(lade_config(), zeit, daten)
                    vorher_zeiten.append(t)
                    gewertet += 1
            else:
                daten = puffer_exif_zeit(daten, t, q)
                doppelt = any(abs(v - t) < PUFFER_DOPPELT_S for v in vorher_zeiten)
                start = cfg.get("grow_start") or ""
                if q == "e":
                    melde(f"Foto {f['n']}: Aufnahmezeit nach einem Neustart der Kamera geschätzt ({zeit:%d.%m. %H:%M})")
                if doppelt or (start and zeit.isoformat() < start) or not puffer_auswertbar(lade_config()):
                    melde(f"Foto {f['n']} ({zeit:%d.%m. %H:%M}) aus dem Kameraspeicher nicht gewertet – "
                          + ("es gibt schon ein Foto von da" if doppelt else "gehört zu keinem laufenden Grow"))
                else:
                    # Modus „immer selbst“: frische Fotos wie eigene auswerten (mit Prüfungen und Warnungen)
                    frisch = immer and time.time() - t < 2 * 60 * max(1, int(cfg["intervall_minuten"]))
                    auswerten(cfg, zeit, daten, nachtrag=not frisch)
                    vorher_zeiten.append(t)
                    gewertet += 1
            if sd_behalten:
                if not kaputt and (t != f.get("t") or q != f.get("q")):
                    kamera_anfrage(cfg, f"/puffer/zeit?n={f['n']}&t={t}&q={q}", 15)
            else:
                kamera_anfrage(cfg, "/puffer/loeschen?n=" + f["n"], 15)
            abgeholt += 1
            z = puffer_zustand_merken(bis=int(f["n"][1:9]))
    try:                                            # Sensorwerte aus dem Kameraspeicher (ab floraspec-14)
        messwerte_abholen(lade_config())
    except (OSError, http.client.HTTPException, KameraHttpFehler, ValueError) as e:
        melde(f"Messwerte aus dem Kameraspeicher nicht abgeholt: {e}")
    if gewertet:
        with P().sperre:                            # nachgeholte Fotos an die richtige Stelle der Zeitreihe
            zeilen = lese_messungen()
            if any(a["zeit"] > b["zeit"] for a, b in zip(zeilen, zeilen[1:])):
                schreibe_messungen(sorted(zeilen, key=lambda m: m["zeit"]))
    return abgeholt, gewertet


def puffer_abgleich(cfg, an=None):
    """Plan schicken (= Lebenszeichen), Zustand merken und gespeicherte Fotos abholen."""
    immer = kamera_immer(cfg)
    try:
        antwort = json.loads(kamera_anfrage(cfg, "/puffer/plan?" + urllib.parse.urlencode(puffer_plan(cfg, an), safe=":"), 10))
        if immer:                       # FloraSpec fotografiert nicht selbst: Bildeinstellungen hier an die Kamera geben
            with P().foto_sperre:
                status = json.loads(kamera_anfrage(cfg, "/status", 5))
                neustart_pruefen(status)
                kamera_info_merken(status)
                klima_aus_status(status)
                boden_aus_status(status)
                sensorwerte_aus_status(status)
                sensor_still_pruefen()
                bild_einstellungen_anwenden(cfg, status)
    except (OSError, http.client.HTTPException, KameraHttpFehler, ValueError) as e:
        if immer:
            erreichbarkeit_merken(False, str(e))
        raise
    if immer:
        erreichbarkeit_merken(True)
    if not immer and antwort.get("boot") is not None and antwort.get("boot") != puffer_zustand().get("info_boot"):
        # Kamera neu gestartet (z. B. Firmware-Update per WLAN): Firmware-Stand neu lesen – sonst bliebe er bei
        # Kameras, bei denen FloraSpec selten selbst fotografiert (Tracker, Freecam), veraltet, und der selbstständige
        # Verbund (ab floraspec-11) würde nicht erkannt
        try:
            with P().foto_sperre:
                kamera_info_merken(json.loads(kamera_anfrage(cfg, "/status", 5)))
            puffer_zustand_merken(info_boot=antwort.get("boot"))
        except (OSError, http.client.HTTPException, KameraHttpFehler, ValueError):
            pass
    z = puffer_zustand_merken(speicher=antwort.get("speicher"), frei=antwort.get("frei"), gesamt=antwort.get("gesamt"),
                              voll=antwort.get("voll"), an=antwort.get("an"), behalten=antwort.get("behalten"),
                              immer=antwort.get("immer", 0), verbund=antwort.get("verbund"),
                              v_gesendet=antwort.get("v_gesendet"), v_fehler=antwort.get("v_fehler"),
                              v_letzter_fehler=antwort.get("v_letzter_fehler"), vsel=antwort.get("vsel", 0),
                              v_offen=antwort.get("v_offen", 0), v_server_ok_s=antwort.get("v_server_ok_s", -1),
                              zeit=datetime.now().replace(microsecond=0).isoformat(), fehler="")
    if antwort.get("verbund") == 1:         # Server-Kamera: Pläne hinterlegen, gesammelte Fotos der anderen abholen
        if modul_an("verbund"):
            verbund_server_abgleich(cfg)
    if antwort.get("id") == z.get("liste_id") and antwort.get("naechste_nr", 0) <= z.get("bis", 0) + 1:
        try:                                        # keine neuen Fotos (z. B. nachts) – Messwerte trotzdem ab und zu
            messwerte_abholen(cfg, nur_alle_min=30)
        except (OSError, http.client.HTTPException, KameraHttpFehler, ValueError) as e:
            melde(f"Messwerte aus dem Kameraspeicher nicht abgeholt: {e}")
        return                                      # nichts Neues auf der Kamera
    if (im_verbund_selbst() and im_verbund_rolle() == 2
            and not (int(antwort.get("v_offen") or 0) and not 0 <= int(antwort.get("v_server_ok_s", -1)) < VERBUND_NACH_FLORASPEC_S)):
        return              # selbstständiges Mitglied: liefert an die Server-Kamera, FloraSpec holt es dort ab – außer der
        #                     Server ist seit über einer Stunde nicht erreichbar (dann direkt, die Fotos bleiben dort)
    if not puffer_auswertbar(cfg):
        return
    with P().foto_sperre:
        abgeholt, gewertet = puffer_abholen(lade_config())
    if abgeholt:
        melde(f"{abgeholt} Fotos aus dem Kameraspeicher abgeholt, {gewertet} davon ausgewertet")
        if lade_config().get("modus") == "frei":
            return
        if immer:
            aufraeumen(lade_config())       # sonst macht das eine_runde() nach jedem eigenen Foto
        try:
            pruefen(lade_config())
        except Exception as e:
            melde(f"Fehler bei den Prüfungen: {e}")
    if antwort.get("voll"):
        melde("Kameraspeicher ist voll – die Kamera hat zuletzt keine Fotos mehr speichern können")


def puffer_loeschen_alle(cfg):
    antwort = json.loads(kamera_anfrage(cfg, "/puffer/loeschen?n=alle", 60))
    melde(f"Alle Fotos auf der Kamera gelöscht ({antwort.get('geloescht', 0)})")
    liste = json.loads(kamera_anfrage(cfg, "/puffer/liste?max=0", 15))
    puffer_zustand_merken(liste_id=liste.get("id"), bis=max(0, int(liste.get("naechste_nr", 1)) - 1), voll=0)
    return antwort.get("geloescht", 0)


def puffer_schleife(kam):
    """Eigener Faden je Kamera: alle PUFFER_ABSTAND_S Sekunden abgleichen. Ältere Firmware: nichts tun."""
    _aktuell.set(kam)
    gesendet_aus = False
    while True:
        try:
            cfg = lade_config()
            if not puffer_moeglich(cfg):
                pass
            elif puffer_soll_an(cfg) or im_verbund_rolle() == 1:   # Server-Kamera: immer abgleichen (Verbund-Fotos)
                puffer_abgleich(cfg)
                gesendet_aus = False
            elif not gesendet_aus:              # Pause, kein Grow, Freecam, ausgeschaltet: Kamera soll nicht selbst
                puffer_abgleich(cfg, an=False)  # fotografieren – einmal sagen (und Liegengebliebenes abholen)
                gesendet_aus = True
        except KameraFehler:
            pass                                # Passwort/Zertifikat – dafür gibt es eigene Warnungen
        except (OSError, http.client.HTTPException, KameraHttpFehler, ValueError) as e:
            puffer_zustand_merken(fehler=str(e)[:200])
        except KameraEntfernt:
            return
        except Exception as e:
            melde(f"Kameraspeicher: {e!r}")
        if kam.puffer_wecken.wait(PUFFER_ABSTAND_S):
            gesendet_aus = False
        kam.puffer_wecken.clear()


def puffer_karte(meldung="", fehler=False):
    c = lade_config()
    e = html.escape
    meldung = f'<p class="{"minus" if fehler else "plus"}"><b>{e(meldung)}</b></p>' if meldung else ""
    info = kamera_info()
    z = puffer_zustand()
    fw = info.get("firmware") or ""
    if firmware_nr(fw) < PUFFER_FIRMWARE:
        stand = f'<p class="minus">{T("puffer.firmware_alt", firmware=e(fw or "?"))}</p>'
    elif not z.get("speicher"):
        stand = f'<p>{T("puffer.noch_nicht")}</p>'
    elif z["speicher"] == "keiner":
        stand = f'<p class="minus">{T("puffer.kein_speicher")}</p>'
    else:
        werte = {"frei": platz_text(z.get("frei") or 0), "gesamt": platz_text(z.get("gesamt") or 0),
                 "fotos": int((z.get("frei") or 0) / 250_000)}
        stand = "<p>" + (T("puffer.sd", **werte) if z["speicher"] == "sd" else T("puffer.intern", **werte)) + "</p>"
        if z.get("voll"):
            stand += f'<p class="minus"><b>{T("puffer.voll")}</b></p>'
        if z.get("fehler"):
            stand += f'<p class="klein">{T("puffer.letzter_fehler", fehler=e(z["fehler"]))}</p>'
    sd = z.get("speicher") == "sd"
    frage = json.dumps(T("puffer.loeschen_frage"))
    return f"""<div class="karte"><h3 style="margin-top:0">📥 {T("puffer.titel")}</h3>{meldung}
<p>{T("puffer.text", minuten=PUFFER_WARTEN_MIN)}</p>{stand}
<form method="post" action="/puffer"><input type="hidden" name="aktion" value="speichern">
<label><input type="checkbox" name="puffer_an"{" checked" if c.get("puffer_an") else ""}> {T("puffer.an")}</label><br>
<label><input type="checkbox" name="puffer_behalten"{" checked" if c.get("puffer_behalten") else ""}{"" if sd else " disabled"}> {T("puffer.behalten")}</label>
<p class="klein">{T("puffer.behalten_hilfe")}</p>
<label><input type="checkbox" name="kamera_immer"{" checked" if c.get("kamera_immer") else ""}{"" if sd else " disabled"}> {T("puffer.immer")}</label>
<p class="klein">{T("puffer.immer_hilfe")}</p>{f'<p class="plus"><b>{T("puffer.immer_aktiv")}</b></p>' if kamera_immer(c) else ""}
<p><button>{T("knopf.speichern")}</button></p></form>
<form method="post" action="/puffer" style="display:inline"><input type="hidden" name="aktion" value="abholen">
<button>📥 {T("puffer.abholen")}</button></form>
<form method="post" action="/puffer" style="display:inline" onsubmit="return confirm({e(frage)})">
<input type="hidden" name="aktion" value="loeschen"><button class="gefahr">🗑 {T("puffer.loeschen")}</button></form></div>"""


def puffer_post(form):
    """Formular der Karte „Fotospeicher in der Kamera“. Gibt (Meldung, Fehler) zurück."""
    aktion = (form.get("aktion") or [""])[0]
    cfg = lade_config()
    if aktion == "speichern":
        cfg["puffer_an"] = "puffer_an" in form
        if puffer_zustand().get("speicher") == "sd" or "puffer_behalten" in form:
            cfg["puffer_behalten"] = "puffer_behalten" in form
            cfg["kamera_immer"] = "kamera_immer" in form
        speichere_config(cfg)
        melde(f"Kameraspeicher: selbst weiterfotografieren {'an' if cfg['puffer_an'] else 'aus'}, "
              f"auf SD-Karte behalten {'an' if cfg['puffer_behalten'] else 'aus'}, "
              f"Kamera fotografiert immer selbst {'an' if cfg.get('kamera_immer') else 'aus'}")
        P().puffer_wecken.set()
        return T("puffer.gespeichert"), False
    if not puffer_moeglich(cfg):
        return T("puffer.firmware_alt", firmware=html.escape(kamera_info().get("firmware") or "?")), True
    try:
        if aktion == "abholen":
            with P().foto_sperre:
                abgeholt, gewertet = puffer_abholen(cfg)
            if abgeholt:
                melde(f"{abgeholt} Fotos aus dem Kameraspeicher abgeholt, {gewertet} davon ausgewertet")
            n = verbund_abholen(cfg) if modul_an("verbund") else 0
            abgeholt, gewertet = abgeholt + n, gewertet + n
            return T("puffer.abgeholt", n=abgeholt, gewertet=gewertet), False
        if aktion == "loeschen":
            with P().foto_sperre:
                n = puffer_loeschen_alle(cfg)
            return T("puffer.geloescht", n=n), False
    except KameraFehler as e:
        return str(e), True
    except (OSError, http.client.HTTPException, KameraHttpFehler, ValueError) as e:
        return T("puffer.nicht_erreichbar", fehler=str(e)[:200]), True
    return "", False
