# Kern-Modul „kamera“ von FloraSpec: fotografieren und auswerten, Prüfungen nach jedem Foto.
# Läuft im gemeinsamen Namensraum (modul.json → "bausteine"); Regeln: bausteine/README.md, Abschnitt „Kern-Module“.

def archiv_pruefen(cfg, st, zeit, quelle):
    """Behält pro Tag das Foto, das der Archiv-Uhrzeit am nächsten liegt."""
    hh, mm = map(int, cfg["archiv_uhrzeit"].split(":"))
    ziel = zeit.replace(hour=hh, minute=mm, second=0, microsecond=0)
    abstand = abs((zeit - ziel).total_seconds())
    tag = zeit.strftime("%Y-%m-%d")
    bisher = st["archiv"].get(tag)
    if bisher is not None and bisher <= abstand:
        return
    ordner = Path(os.path.expanduser(cfg["archiv_ordner"]))
    ordner.mkdir(parents=True, exist_ok=True)
    tmp = ordner / f".{tag}.tmp"
    tmp.write_bytes(quelle)
    ersetzen(tmp, ordner / f"{tag}.jpg")
    st["archiv"][tag] = abstand
    speichere_status(st)


def erreichbarkeit_merken(ok, fehler=""):
    """Merkt sich, ob die Kamera antwortet, und protokolliert Ausfall und Rückkehr je einmal."""
    e = erreichbarkeit()
    jetzt = datetime.now().replace(microsecond=0)
    if ok:
        if e.get("fehler_seit"):
            dauer = (jetzt - datetime.fromisoformat(e["fehler_seit"])).total_seconds() / 60
            melde(f"Kamera wieder erreichbar (war {dauer:.0f} Min. weg)")
            if e.get("gewarnt"):
                benachrichtigen(T("kamera_zurueck.titel"), T("kamera_zurueck.text", minuten=f"{dauer:.0f}"),
                                nachsehen=False)
        e = {"letzter_erfolg": jetzt.isoformat()}
    else:
        e.setdefault("fehler_seit", jetzt.isoformat())
        e["letzter_fehler"] = fehler[:200]
        dauer = (jetzt - datetime.fromisoformat(e["fehler_seit"])).total_seconds() / 60
        grenze = lade_config()["kamera_warnung_minuten"]
        if dauer >= grenze and not e.get("gewarnt"):
            e["gewarnt"] = True
            melde(f"WARNUNG: Kamera seit {dauer:.0f} Min. nicht erreichbar – bitte prüfen "
                  f"(Strom, Kabel, WLAN; notfalls kurz ab- und wieder anstecken)")
            benachrichtigen(T("kamera_weg.titel", minuten=f"{dauer:.0f}"), T("kamera_weg.text"))
    json_schreiben(P().erreichbar, e)


def eine_runde(anzahl=1):
    """Fotografiert (anzahl Fotos am Stück) und wertet jedes aus. Gibt die Anzahl zurück."""
    cfg = lade_config()
    with P().foto_sperre:
        fokus_automatisch(cfg)
        try:
            fotos = foto_machen(cfg, anzahl)
        except Exception as e:
            erreichbarkeit_merken(False, str(e))
            raise
    erreichbarkeit_merken(True)
    for zeit, daten in fotos:
        auswerten(cfg, zeit, daten)
    aufraeumen(cfg)
    if fotos:
        ausloesen("foto.neu", kamera=P().id, zeit=fotos[-1][0].isoformat(), anzahl=len(fotos))
    return len(fotos)


def arbeitsfoto_schreiben(datei, inhalt):
    """Messbild ablegen. „Messbilder löschen“ entfernt auch leere Tagesordner – evtl. genau zwischen Anlegen und Schreiben."""
    for versuch in range(3):
        datei.parent.mkdir(parents=True, exist_ok=True)
        try:
            return datei.write_bytes(inhalt)
        except FileNotFoundError:
            if versuch == 2:
                raise


def auswerten(cfg, zeit, daten, nachtrag=False):
    """nachtrag=True: Foto aus dem Fotospeicher der Kamera (aufgenommen, als FloraSpec nicht erreichbar war) – wird
    gemessen und archiviert, löst aber keine Prüfungen/Warnungen aus (die wären längst überholt)."""
    # Gemessen wird das gespeicherte Arbeitsfoto (800x600) – genau wie bei „Alle Fotos neu messen“,
    # damit live gemessene und neu gemessene Werte exakt übereinstimmen.
    ordner = P().fotos / zeit.strftime("%Y-%m-%d")
    datei = ordner / zeit.strftime("%H%M%S.jpg")
    puffer = io.BytesIO()
    Image.open(io.BytesIO(daten)).convert("RGB").resize(ANALYSE_GROESSE, Image.LANCZOS).save(puffer, "JPEG", quality=88)
    arbeitsfoto_schreiben(datei, puffer.getvalue())
    # aus dem Speicher messen, nicht aus der Datei: „Messbilder löschen“ kann sie in diesem Moment wegräumen
    bild = Image.open(puffer).convert("RGB")
    marke = marke_im_bild(cfg, bild)
    versatz = (0.0, 0.0)
    if not nachtrag:
        try:
            versatz = wackel_versatz(cfg, zeit, bild, marke)
        except Exception as e:
            melde(f"Wackel-Ausgleich fehlgeschlagen: {e!r}")
    blatt = modul_an("blatt")               # Blattfläche misst das Modul „Blatterkennung“ – ohne es nur Fotos
    if blatt:
        erg = messen(bild, cfg, punkte_verschieben(punkte_fuer(zeit.isoformat()), versatz))
    else:
        erg = {"helligkeit": sum(ImageStat.Stat(bild).mean) / 3, "flaeche": 0.0, "einzeln": [], "verbunden": "",
               "maske": None}
    helligkeit, flaeche = erg["helligkeit"], erg["flaeche"]
    hell = helligkeit >= cfg["min_helligkeit"]
    gemessen = hell and blatt
    gelb, gelb_m = gelb_anteil(bild, erg["maske"]) if gemessen else (0.0, None)
    zeile = {"zeit": zeit.isoformat(), "datei": str(datei.relative_to(P().fotos).as_posix()),
             "flaeche_prozent": f"{flaeche:.4f}", "helligkeit": f"{helligkeit:.1f}",
             "gemessen": int(gemessen), "gelb_prozent": f"{gelb:.2f}" if gemessen else "",
             "verbunden": erg["verbunden"] if gemessen else "",
             "marke": f"{marke['groesse']:.3f}" if marke and not marke["schief"] else "",
             "versatz": f"{versatz[0]:g},{versatz[1]:g}" if versatz != (0.0, 0.0) else ""}
    for i, v in enumerate(erg["einzeln"], 1):
        zeile[f"pflanze{i}_prozent"] = "" if v is None or not gemessen else f"{v:.4f}"
    with P().sperre:
        # Wurde der Grow abgeschlossen (oder auf Freecam umgestellt), während das Foto lief? Dann gehört es
        # zu keinem Grow mehr – sonst stünde es als erste (falsche) Messung im nächsten Grow.
        jetzt_cfg = lade_config()
        if not jetzt_cfg["grow_laeuft"] or jetzt_cfg.get("modus") == "frei":
            datei.unlink(missing_ok=True)
            try:
                ordner.rmdir()
            except OSError:
                pass
            melde(f"Foto von {zeit:%H:%M:%S} verworfen – der Grow wurde inzwischen abgeschlossen")
            return
        csv_spalten_pruefen()
        neu = not P().mess_csv.exists()
        if not neu:
            with P().mess_csv.open("rb") as f:          # letzte Zeile abgerissen? → neue Zeile beginnen
                f.seek(0, os.SEEK_END)
                if f.tell():
                    f.seek(-1, os.SEEK_END)
                    if f.read(1) != b"\n":
                        with P().mess_csv.open("ab") as g:
                            g.write(b"\r\n")
        with P().mess_csv.open("a", newline="", encoding="utf-8") as f:
            wr = csv.DictWriter(f, FELDER, restval="")
            if neu:
                wr.writeheader()
            wr.writerow(zeile)
        if hell:
            archiv_pruefen(cfg, lade_status(), zeit, daten)
    if hell and not nachtrag:
        try:
            kamera_bewegung_pruefen(cfg, zeit, bild)
        except Exception as e:
            melde(f"Prüfung „Kamera bewegt“ fehlgeschlagen: {e!r}")
        if gemessen:
            haken("foto_hell", cfg=cfg, zeit=zeit, daten=daten, bild=bild)    # Module (z. B. Beschnitt prüfen), einhaengen.py
        try:
            marke_zaehlen(cfg, zeit, marke)
        except Exception as e:
            melde(f"Bezugsmarke zählen fehlgeschlagen: {e!r}")
        if gemessen:                        # geregelt wird nach den Blättern – das kann nur die Blatterkennung
            try:
                belichtung_nachregeln(cfg, zeit, bild, ImageChops.lighter(erg["maske"], gelb_m), helligkeit)
            except Exception as e:
                melde(f"Belichtung nachregeln fehlgeschlagen: {e!r}")
    if gemessen:
        einzeln = ""
        if len(cfg["pflanzen"]) > 1:
            verbunden = {nr for g in erg["verbunden"].split(",") for nr in g.split("+") if nr}
            if len(cfg["pflanzen"]) <= 4:
                einzeln = " – " + ", ".join(
                    f"{p['name']}: " + (f"{v:.2f} %" if v is not None else
                                        "zusammen" if str(i) in verbunden else "nicht gefunden")
                    for i, (p, v) in enumerate(zip(cfg["pflanzen"], erg["einzeln"]), 1))
            else:                                   # viele Pflanzen: nur zählen (Einzelwerte stehen in der CSV)
                e_, z_ = sum(v is not None for v in erg["einzeln"]), len(verbunden)
                einzeln = (f" – {len(cfg['pflanzen'])} Pflanzen: {e_} einzeln, {z_} zusammen, "
                           f"{len(cfg['pflanzen']) - e_ - z_} nicht gefunden")
        melde(("Foto aus dem Kameraspeicher " + f"({zeit:%d.%m. %H:%M})" if nachtrag else "Foto")
              + f": Blattfläche {flaeche:.2f} % (Helligkeit {helligkeit:.0f})" + einzeln
              + (f", davon gelb {gelb:.1f} %" if gelb >= 1 else ""))
        if nachtrag:
            return
        einmessen_melden()
        zusammenwachsen_melden(cfg, erg)
    elif hell:
        melde(f"Foto {f'aus dem Kameraspeicher ({zeit:%d.%m. %H:%M}) ' if nachtrag else ''}gespeichert "
              f"(Helligkeit {helligkeit:.0f}) – Blattfläche nicht gemessen, Modul Blatterkennung ist aus")
    else:
        melde(f"Foto {f'aus dem Kameraspeicher ({zeit:%d.%m. %H:%M}) ' if nachtrag else ''}zu dunkel "
              f"(Helligkeit {helligkeit:.0f}) – nicht gemessen")
    if nachtrag:
        return
    try:
        pruefen(cfg)
    except Exception as e:
        melde(f"Fehler bei den Prüfungen: {e}")
    try:
        einfach_melden(cfg, lese_messungen())       # einfache Ansicht: gebündelt, höchstens alle 6 Std. je Pflanze
    except Exception as e:
        melde(f"Fehler bei der Zusammenfassung (einfache Ansicht): {e!r}")


def zusammenwachsen_melden(cfg, erg):
    """Einmaliger Hinweis, wenn Pflanzen zu einer Fläche zusammenwachsen (oder eine verschwindet)."""
    namen = [p["name"] for p in cfg["pflanzen"]]
    bekannt = set(zustand("verbunden_gemeldet") or [])
    neu = [g for g in erg["verbunden"].split(",") if g and g not in bekannt]
    if neu:                                         # eine Warnung je Foto, auch wenn mehrere Gruppen neu sind
        nrn = sorted({int(i) for g in neu for i in g.split("+")})
        wer = (T("wort.und").join(namen[i - 1] for i in nrn) if len(nrn) <= 4
               else T("warn.verbunden_viele", n=len(nrn), nummern=", ".join(map(str, nrn))))
        warnen("verbunden", "warn.verbunden", {"wer": wer})
        zustand("verbunden_gemeldet", sorted(bekannt | set(neu)))


def einmessen_melden():
    """Protokolliert den Maßstab, sobald nach dem Umhängen genug helle Fotos da sind."""
    if not lade_positionen():
        return
    messungen = lese_messungen()
    infos = korrigiere(messungen)
    letzte = infos[-1]
    hell = [m for m in messungen if m["zaehlt"] and m["position"] == letzte["nr"]]
    if len(hell) != EINMESS_FOTOS:
        return
    if letzte["vorher"] is None:
        melde(f"Kamera-Position {letzte['nr']}: keine Messung von vorher – Maßstab bleibt ×{letzte['faktor']:.3f}")
    else:
        melde(f"Kamera-Position {letzte['nr']} eingemessen: Pflanzen im Bild vorher {letzte['vorher_roh']:.2f} %, "
              f"jetzt {letzte['nachher']:.2f} % → Maßstab ×{letzte['faktor']:.3f} gegenüber Position 1")
        werte = [float(m["flaeche_prozent"]) for m in hell]
        streuung = (max(werte) - min(werte)) / max(statistics.median(werte), 1e-9)
        verhaeltnis = letzte["nachher"] / max(letzte["vorher_roh"], 1e-9)
        # Selbst umgehängt (Knopf „Kamera umhängen“): man steht gerade davor und sieht den Hinweis in der App –
        # kein Telegram/Desktop. Nur nach automatisch erkannter Bewegung (niemand da) wird gemeldet.
        selbst = not lade_positionen()[-1].get("automatisch")
        if streuung > 0.10:
            warnen("einmessen", "warn.einmessen_unsicher",
                   {"n": len(werte), "von": f"{min(werte):.2f}", "bis": f"{max(werte):.2f}"}, hell[-1],
                   melden=not selbst)
        elif not 0.5 <= verhaeltnis <= 2.0:
            warnen("einmessen", "warn.massstab_kleiner" if verhaeltnis < 1 else "warn.massstab_groesser",
                   {"vorher": f"{letzte['vorher_roh']:.2f}", "nachher": f"{letzte['nachher']:.2f}"},
                   hell[-1], melden=not selbst)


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
