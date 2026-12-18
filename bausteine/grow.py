# Baustein von FloraSpec: Grow: Umhängen, Starten, Aufräumen, Neu berechnen, Abschließen, Fortsetzen, CSV.
# Kein eigenständiges Modul: floraspec.py lädt alle Bausteine der Reihe nach in einen gemeinsamen
# Namensraum (wie früher die eine große Datei). Reihenfolge und Übersicht: bausteine/README.md

def pause_info():
    return json_lesen(P().pause, None)


def serie(grund):
    """Mehrere Fotos kurz hintereinander, damit der Vergleich vorher/nachher robust ist.
    Gibt zurück, wie viele geklappt haben."""
    try:
        return eine_runde(SERIE)
    except Exception as e:
        melde(f"Fehler bei den Fotos ({grund}): {e}")
        return 0


def umhaengen_starten(tausch=False):
    """Schritt 1: Fotos von der alten Position machen, dann Aufnahme pausieren.
    tausch=True: Die Kamera wird gegen eine neue getauscht (kaputt?) – ist sie schon weg, keine Fotos versuchen."""
    if pause_info() or not lade_config()["grow_laeuft"]:
        return
    ok = 0 if tausch and erreichbarkeit().get("fehler_seit") else serie("vorher")
    pause = {"seit": datetime.now().replace(microsecond=0).isoformat()}
    if tausch:
        pause["tausch"] = True
    json_schreiben(P().pause, pause)
    P().puffer_wecken.set()             # Kamera soll in der Pause nicht selbst fotografieren
    if tausch:
        melde(f"Kamera tauschen gestartet ({ok} Fotos von der alten Kamera) – automatische Aufnahme pausiert, "
              f"bis die neue Kamera eingebunden und ausgerichtet ist")
    elif ok:
        melde(f"Kamera umhängen gestartet: {ok} Fotos von der alten Position gemacht, "
              f"automatische Aufnahme pausiert")
    else:
        melde("Kamera umhängen gestartet, aber die Kamera war nicht erreichbar – zum Einmessen "
              "werden die letzten Fotos vor dem Start verwendet. Automatische Aufnahme pausiert")


def umhaengen_pause():
    """Pause zum Umhängen/Tauschen (nicht zum Beschneiden) oder None."""
    p = pause_info()
    return p if p and not p.get("beschnitt") else None


def umhaengen_abbrechen():
    if beschnitt_pause():
        return beschnitt_abbrechen()
    if pause_info():
        P().pause.unlink(missing_ok=True)
        melde("Kamera umhängen abgebrochen – Aufnahme läuft weiter")


def umhaengen_fertig(notiz="", roi_zuruecksetzen=False, punkte="alt", automatisch=False):
    """Schritt 2: neue Position (mit den neu gesetzten Markierungen) vermerken, Fotos machen,
    Aufnahme fortsetzen. punkte="alt": Markierungen der alten Position übernehmen."""
    pause = pause_info()
    with P().sperre:
        if punkte == "alt":
            punkte = punkte_fuer()
        pos = lade_positionen()
        # Die neue Position beginnt nach dem letzten Foto der alten (gleiche Sekunde → +1 s),
        # sonst zählt das letzte „vorher“-Foto schon zur neuen Position
        seit = datetime.now().replace(microsecond=0)
        alle = lese_messungen()
        if alle:
            seit = max(seit, datetime.fromisoformat(alle[-1]["zeit"]) + timedelta(seconds=1))
        pos.append({"seit": seit.isoformat(), "notiz": notiz[:200], "punkte": punkte})
        speichere_positionen(pos)
    nr = len(pos) + 1
    extra = ""
    if roi_zuruecksetzen:
        cfg = lade_config()
        if cfg["roi"] != [0.0, 0.0, 1.0, 1.0]:
            cfg["roi"] = [0.0, 0.0, 1.0, 1.0]
            speichere_config(cfg)
            extra = ", Messbereich auf ganzes Bild zurückgesetzt"
    dauer = ""
    if pause:
        minuten = (datetime.now() - datetime.fromisoformat(pause["seit"])).total_seconds() / 60
        dauer = f" nach {minuten:.0f} Min. Pause"
    wie = f"automatisch abgeschlossen (nach {PAUSE_MAX_MIN} Min.)" if automatisch else "umgehängt"
    melde(f"Kamera {wie} → Position {nr}" + (f" ({notiz})" if notiz else "") + extra + dauer)
    if automatisch and len(lade_config()["pflanzen"]) > 1:
        melde("Hinweis: Die Markierungen der Pflanzen wurden von der alten Position übernommen – "
              "bitte unter Einstellungen → „Pflanzen neu markieren“ prüfen")
    P().pause.unlink(missing_ok=True)
    if not serie("nachher"):
        melde("Kamera nach dem Umhängen nicht erreichbar – eingemessen wird mit den nächsten "
              "hellen Fotos, sobald sie wieder antwortet")


def punkte_korrigieren(punkte):
    """Markierungen der aktuellen Kamera-Position ersetzen (z. B. falsch geklickt)."""
    with P().sperre:
        kj = lade_kamera_json()
        pos = kj.get("positionen", [])
        if pos:
            pos[-1]["punkte"] = punkte
            speichere_positionen(pos)
        else:
            speichere_positionen(pos, start_punkte=punkte)
    melde("Markierungen der Pflanzen geändert – für ältere Fotos dieser Position "
          "„Alle Fotos neu messen“ in den Einstellungen")


GROW_WARN_MERKER = ("gelb_gewarnt", "licht_gewarnt", "verbunden_gemeldet", "boden_trocken", "substrat_trocken",
                    "gelb_zunahme_gewarnt", "stillstand_gewarnt", "einfach_gemeldet", "sensor_still_seit", "sensor_still_gewarnt")


def grow_starten(punkte):
    """Letzter Schritt der Einrichtung: Pflanzen sind markiert → Grow läuft, erstes Foto."""
    cfg = lade_config()
    with P().sperre:
        speichere_positionen([], start_punkte=punkte)
        bewegung_zuruecksetzen()            # sonst vergleicht „Kamera bewegt?“ mit dem letzten Foto des alten Grows
        for n in GROW_DATEIEN:              # Reste eines Grows, der nicht abgeschlossen wurde (z. B. alte Version)
            if n in ("ausreisser.json", "anzeige.json"):
                (P().ordner / n).unlink(missing_ok=True)
    with P().warn_sperre:                   # „nur einmal warnen“-Merker gehören zum alten Grow (Abschluss ohne Messungen
        w = lade_warnungen()                # verschiebt warnungen.json nicht)
        if any(k in w["zustand"] for k in GROW_WARN_MERKER):
            w["zustand"] = {k: v for k, v in w["zustand"].items() if k not in GROW_WARN_MERKER}
            speichere_warnungen(w)
    cfg.update(grow_laeuft=True, einrichtung="", grow_start=datetime.now().replace(microsecond=0).isoformat())
    speichere_config(cfg)
    P().pause.unlink(missing_ok=True)
    melde("Einrichtung fertig – Grow läuft, erstes Foto wird gemacht")
    ausloesen("durchgang.gestartet", kamera=P().id)
    try:
        eine_runde()
    except Exception as e:
        melde(f"Fehler beim Foto: {e}")


def aufraeumen(cfg):
    """Löscht Fotos, die älter sind als eingestellt (0 = nie). Die Messwerte bleiben immer erhalten."""
    heute = date.today()
    arbeit = tages = 0
    tage = int(cfg["arbeitsfotos_tage"] or 0)
    if tage:
        grenze = (heute - timedelta(days=tage)).isoformat()
        for ordner in P().fotos.iterdir():
            if ordner.is_dir() and re.fullmatch(r"\d{4}-\d{2}-\d{2}", ordner.name) and ordner.name < grenze:
                arbeit += sum(1 for _ in ordner.glob("*.jpg"))
                shutil.rmtree(ordner)
    tage = int(cfg["tagesfotos_tage"] or 0)
    archiv = Path(os.path.expanduser(cfg["archiv_ordner"]))
    if tage and archiv.is_dir():
        grenze = (heute - timedelta(days=tage)).isoformat()
        for f in archiv.glob(TAGESFOTO_MUSTER):
            if f.name[:10] < grenze and TAGESFOTO_NAME.fullmatch(f.name):
                f.unlink()
                tages += 1
    if arbeit or tages:
        melde(f"Aufgeräumt: {arbeit} Arbeitsfotos und {tages} Tagesfotos gelöscht "
              f"(älter als {cfg['arbeitsfotos_tage']} bzw. {cfg['tagesfotos_tage']} Tage)")


def neu_berechnen():
    """Misst alle gespeicherten Arbeitsfotos mit den aktuellen Einstellungen neu.
    Rechnet ohne Sperre (dauert bei vielen Fotos lange, neue Fotos sollen nicht warten)
    und schreibt nur kurz am Ende – Messungen, die währenddessen dazukommen, bleiben erhalten."""
    if not P().rechnet.acquire(blocking=False):
        return False
    try:
        cfg = lade_config()
        kj = lade_kamera_json()
        start = time.time()
        neu = {}
        alle = lese_messungen()
        grow = (cfg["grow_laeuft"], cfg["grow_start"])   # wird der Grow inzwischen abgeschlossen: Ergebnis verwerfen
        melde(f"Neu messen gestartet: {len(alle)} Fotos")
        P().rechnet_stand = (0, len(alle))
        defekt = 0
        for i, z in enumerate(alle, 1):
            P().rechnet_stand = (i, len(alle))
            if i % 50 == 0:
                c = lade_config()
                if (c["grow_laeuft"], c["grow_start"]) != grow:
                    break
            pfad = P().fotos / z["datei"]
            if pfad.exists():
                try:
                    bild = Image.open(pfad).convert("RGB")
                except OSError as e:               # ein kaputtes Foto: alter Wert bleibt, der Rest wird neu gemessen
                    defekt += 1
                    if defekt <= 3:
                        melde(f"Neu messen: Foto {z['datei']} nicht lesbar ({e}) – alter Wert bleibt")
                    continue
                marke = marke_im_bild(cfg, bild)     # Marke neu suchen; der Versatz (Wackeln) bleibt wie gemessen
                erg = messen(bild, cfg, punkte_verschieben(punkte_fuer(z["zeit"], kj), versatz_lesen(z.get("versatz"))))
                gemessen = erg["helligkeit"] >= cfg["min_helligkeit"]
                werte = {"flaeche_prozent": f"{erg['flaeche']:.4f}", "helligkeit": f"{erg['helligkeit']:.1f}",
                         "gemessen": str(int(gemessen)),
                         "gelb_prozent": f"{gelb_anteil(bild, erg['maske'])[0]:.2f}" if gemessen else "",
                         "verbunden": erg["verbunden"] if gemessen else "",
                         "marke": f"{marke['groesse']:.3f}" if marke and not marke["schief"] else ""}
                for k in range(1, MAX_PFLANZEN + 1):
                    v = erg["einzeln"][k - 1] if k <= len(erg["einzeln"]) else None
                    werte[f"pflanze{k}_prozent"] = "" if v is None or not gemessen else f"{v:.4f}"
                neu[z["zeit"]] = werte
            if i % 500 == 0:
                melde(f"Neu messen: {i} von {len(alle)} Fotos")
        with P().sperre:
            c = lade_config()
            if (c["grow_laeuft"], c["grow_start"]) != grow:
                melde("Neu messen abgebrochen – der Grow wurde inzwischen abgeschlossen oder gewechselt")
                return False
            zeilen = lese_messungen()
            for z in zeilen:
                z.update(neu.get(z["zeit"], {}))
            schreibe_messungen(zeilen)
        melde(f"Neu berechnet: {len(neu)} Messungen ({time.time() - start:.0f} s)")
        json_schreiben(P().ordner / "messversion.json", {"version": MESS_VERSION})
        return True
    finally:
        P().rechnet_stand = None
        P().rechnet.release()


def neu_messen_starten():
    """Startet „Alle Fotos neu messen“ im Hintergrund (für die Kamera der aktuellen Anfrage bzw. des Fadens)."""
    if P().rechnet.locked():
        return False
    kontext = contextvars.copy_context()
    threading.Thread(target=kontext.run, args=(neu_berechnen,), daemon=True, name=P().id + "-neu").start()
    return True


def messversion_pruefen():
    """Nach einem Update, das die Messung verändert (MESS_VERSION), alle Fotos des laufenden Grows neu messen,
    damit alte und neue Werte zusammenpassen. Ohne laufenden Grow oder ohne Fotos nur den Stand merken."""
    datei = P().ordner / "messversion.json"
    if json_lesen(datei, {}).get("version") == MESS_VERSION:
        return
    if lade_config().get("grow_laeuft") and P().mess_csv.exists() and any(P().fotos.iterdir()):
        melde(f"Neue Messversion {MESS_VERSION}: alle Fotos des laufenden Grows werden neu gemessen")
        neu_messen_starten()
    else:
        json_schreiben(datei, {"version": MESS_VERSION})


WINDOWS_RESERVIERT = {"CON", "PRN", "AUX", "NUL"} | {f"{a}{i}" for a in ("COM", "LPT") for i in range(1, 10)}


def ordnername(text):
    text = "".join(c for c in text if c not in '/\\:*?"<>|' and ord(c) >= 32).strip(" .")[:80].strip(" .")
    if text.split(".")[0].upper() in WINDOWS_RESERVIERT:      # unter Windows verbotene Ordnernamen
        text = "_" + text
    return text


DATUMSFORMATE = {"iso": "2026-12-03", "de": "03.12.2026"}


def datum_text(iso, fmt):
    if fmt == "de":
        j, m, t = iso.split("-")
        return f"{t}.{m}.{j}"
    return iso


TAGESFOTO_MUSTER = "[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]*.jpg"   # inkl. „… (ersetzt).jpg“
# genau die Namen, die FloraSpec selbst vergibt – nur solche löscht das Aufräumen (fremde „2020-07-14 Urlaub.jpg“ nie)
TAGESFOTO_NAME = re.compile(r"\d{4}-\d{2}-\d{2}(?: \(ersetzt\))?(?: \(\d+\))?\.jpg")


def freier_name(pfad):
    """pfad, oder „name (2).jpg“, „name (3).jpg“ … falls schon vorhanden."""
    n = 2
    kandidat = pfad
    while kandidat.exists():
        if pfad.suffix.lower() == ".jpg":
            kandidat = pfad.with_name(f"{pfad.stem} ({n}){pfad.suffix}")
        else:
            kandidat = pfad.with_name(f"{pfad.name} ({n})")
        n += 1
    return kandidat


# Daten, die zu einem Grow gehören (außer Messungen, Fotos, Tagebuch, Klima): beim Abschließen mitsichern, beim
# Fortsetzen zurückholen. Listen mit "zeit" (auch die "liste" in tracker.json/ausreisser.json) werden zusammengeführt,
# alles andere nur zurückgelegt, wenn nichts Neues da ist.
GROW_DATEIEN = ("boden.json", "substrat.json", "schaedlinge.json", "tracker.json", "anzeige.json", "ausreisser.json",
                "sensorwerte.json")


def bewegung_zuruecksetzen():
    """„Kamera bewegt?“ beginnt neu: das nächste Foto wird die Referenz."""
    for n in ("bewegung.json", "bewegung_ref.png", "bewegung_maske.png"):
        (P().ordner / n).unlink(missing_ok=True)


def grow_dateien_zurueckholen(quelle):
    def zusammen(a, b):                     # nach Zeit sortiert, doppelte Zeiten nur einmal (die neuere Datei gewinnt)
        zeilen = {str(x.get("zeit")): x for x in a + b if isinstance(x, dict)}
        return [zeilen[k] for k in sorted(zeilen)]
    for n in GROW_DATEIEN:
        alt_pfad, jetzt_pfad = quelle / n, P().ordner / n
        if not alt_pfad.is_file():
            continue
        alt = json_lesen(alt_pfad, None)
        jetzt = json_lesen(jetzt_pfad, None) if jetzt_pfad.is_file() else None
        if isinstance(alt, list) and isinstance(jetzt, list):
            json_schreiben(jetzt_pfad, zusammen(alt, jetzt))
        elif (isinstance(alt, dict) and isinstance(jetzt, dict) and isinstance(alt.get("liste"), list)
              and isinstance(jetzt.get("liste"), list)):
            # Zustand mit Verlauf (tracker.json, ausreisser.json): Zustand von jetzt, Verlauf von beiden
            json_schreiben(jetzt_pfad, {**jetzt, "liste": zusammen(alt["liste"], jetzt["liste"])})
        elif jetzt is None and alt is not None:
            json_schreiben(jetzt_pfad, alt)
        alt_pfad.unlink()


def grow_abschliessen(name="", datumsformat=None):
    """Sichert den laufenden Grow komplett (Messungen, Arbeitsfotos, Tagesfotos, Einstellungen)
    in eigene Ordner. Danach läuft kein Grow, bis ein neuer eingerichtet ist. Nichts wird gelöscht."""
    cfg = lade_config()
    if datumsformat in DATUMSFORMATE and datumsformat != cfg["datumsformat"]:
        cfg["datumsformat"] = datumsformat
    fmt = cfg["datumsformat"]
    name = ordnername(name) or cfg["grow_name"] or T("start.grow")
    tagesfotos, messungen = [], []
    with P().sperre:
        messungen = lese_messungen()
        if messungen:
            von, bis = messungen[0]["zeit"][:10], messungen[-1]["zeit"][:10]
            name = f"{name} – {datum_text(von, fmt)} bis {datum_text(bis, fmt)}"   # nur Datum
            ziel, n = P().grows / name, 2
            while ziel.exists():
                ziel, n = P().grows / f"{name} ({n})", n + 1
            name = ziel.name
            ziel.mkdir(parents=True)
            for quelle in (P().mess_csv, P().fotos, P().status, P().kamera, P().ausschluss, P().warnungen,
                           P().tagebuch, P().tagebuch_fotos, P().klima, *(P().ordner / n for n in GROW_DATEIEN)):
                if quelle.exists():
                    verschieben(str(quelle), str(ziel / quelle.name))
            # Einstellungen des Grows mitsichern (Pflanzen, Lichtplan …) – für „Fortsetzen“
            schnappschuss = {k: v for k, v in cfg.items() if k not in STANDARD_GLOBAL and k not in GEHEIME_FELDER}
            schnappschuss["grow_ende"] = datetime.now().replace(microsecond=0).isoformat()
            # Stand, mit dem die Fotos dieses Grows wirklich gemessen sind – läuft „neu messen“ nach einem Update noch
            # (bricht beim Abschließen ab), ist es der alte, und „Fortsetzen“ misst dann neu
            schnappschuss["mess_version"] = json_lesen(P().ordner / "messversion.json", {}).get("version", MESS_VERSION)
            json_schreiben(P().ordner / "messversion.json", {"version": MESS_VERSION})   # keine Fotos mehr da
            json_schreiben(ziel / "grow.json", schnappschuss)
            P().fotos.mkdir(parents=True, exist_ok=True)
            # Tagesfotos im Archivordner in einen Unterordner verschieben
            archiv = Path(os.path.expanduser(cfg["archiv_ordner"]))
            tagesfotos = sorted(archiv.glob(TAGESFOTO_MUSTER)) if archiv.is_dir() else []
            if tagesfotos:
                unter = archiv / name
                unter.mkdir(exist_ok=True)
                for f in tagesfotos:
                    verschieben(str(f), str(unter / f.name))
        else:
            P().kamera.unlink(missing_ok=True)
        bewegung_zuruecksetzen()
        # noch unter der Sperre: ein Foto, das gerade ausgewertet wird, sieht danach „kein Grow“ (auswerten)
        spiegel_abschliessen(P().id)
        cfg.update(grow_laeuft=False, einrichtung="", grow_start="")
        if not durchgang_kameras(cfg.get("workspace"), ausser=P().id):     # Name, Phase … gelten für den ganzen Workspace:
            cfg.update(grow_name="", grow_beginn="", phase="")             # erst mit der letzten Kamera zurücksetzen
        speichere_config(cfg)
    P().pause.unlink(missing_ok=True)
    if messungen:
        melde(f"Grow abgeschlossen ({len(messungen)} Messungen, {len(tagesfotos)} Tagesfotos) – "
              f"gesichert als „{name}“. Kein Grow läuft, bis ein neuer eingerichtet ist")
        ausloesen("durchgang.abgeschlossen", kamera=P().id, name=name)
        return name
    melde("Grow beendet (es gab noch keine Messungen)")
    ausloesen("durchgang.abgeschlossen", kamera=P().id, name="")
    return None


def grow_fortsetzen(name):
    """Holt einen abgeschlossenen Grow zurück und lässt ihn weiterlaufen.
    Messungen, die seit dem Abschluss dazugekommen sind, werden angehängt."""
    cfg = lade_config()
    quelle = (P().grows / name).resolve()
    if P().grows.resolve() != quelle.parent or not (quelle / "messungen.csv").is_file():
        raise ValueError(T("fehler.grow_unbekannt"))
    schnappschuss = {}
    if (quelle / "grow.json").is_file():
        schnappschuss = json.loads((quelle / "grow.json").read_text(encoding="utf-8"))
    if (cfg["grow_laeuft"] and schnappschuss.get("pflanzen")
            and len(schnappschuss["pflanzen"]) != len(cfg["pflanzen"])):
        raise ValueError(T("fehler.fortsetzen_anzahl", jetzt=len(cfg["pflanzen"]), alt=len(schnappschuss["pflanzen"])))
    with P().sperre:
        # 1. Messungen zusammenführen (nach Zeit sortiert, doppelte Zeiten nur einmal)
        with (quelle / "messungen.csv").open(newline="", encoding="utf-8") as f:
            alt = list(csv.DictReader(f))
        neu = lese_messungen()
        zeilen = {z["zeit"]: z for z in alt}
        zeilen.update({z["zeit"]: z for z in neu})
        schreibe_messungen([zeilen[k] for k in sorted(zeilen)])
        # 2. Arbeitsfotos zurückholen
        if (quelle / "fotos").is_dir():
            for f in sorted((quelle / "fotos").rglob("*.jpg")):
                ziel = P().fotos / f.relative_to(quelle / "fotos")
                ziel.parent.mkdir(parents=True, exist_ok=True)
                if not ziel.exists():
                    verschieben(str(f), str(ziel))
        # 3. Tagesfotos zurückholen; gibt es den Tag schon, gewinnt das Foto näher an der Archiv-Uhrzeit
        st_alt = {"archiv": {}}
        if (quelle / "status.json").is_file():
            st_alt = json.loads((quelle / "status.json").read_text(encoding="utf-8"))
        st = lade_status()
        archiv = Path(os.path.expanduser(cfg["archiv_ordner"]))
        unter = archiv / name
        zurueck = 0
        if unter.is_dir():
            for f in sorted(unter.glob(TAGESFOTO_MUSTER)):
                tag = f.stem[:10]
                ziel = archiv / f.name
                if f.stem == tag and ziel.exists():
                    # Für diesen Tag gibt es schon ein Tagesfoto: das näher an der
                    # Archiv-Uhrzeit bleibt, das andere wird zu „TAG (ersetzt).jpg“.
                    a, b = st_alt["archiv"].get(tag), st["archiv"].get(tag)
                    if a is not None and (b is None or a < b):
                        ziel.replace(freier_name(archiv / f"{tag} (ersetzt).jpg"))
                        st["archiv"][tag] = a
                    else:
                        ziel = archiv / f"{tag} (ersetzt).jpg"
                verschieben(str(f), str(freier_name(ziel)))
                zurueck += 1
        for tag, a in st_alt["archiv"].items():
            st["archiv"].setdefault(tag, a)
        speichere_status(st)
        # Ausgeschlossene Fotos zusammenführen
        aus_alt = lade_ausschluss(quelle / "ausgeschlossen.json")
        if aus_alt:
            speichere_ausschluss(aus_alt | lade_ausschluss())
        # Warnungen (Verlauf) zurückholen bzw. mit den aktuellen zusammenführen
        w_alt_pfad = quelle / "warnungen.json"
        if w_alt_pfad.is_file():
            w_alt = json.loads(w_alt_pfad.read_text(encoding="utf-8"))
            with P().warn_sperre:
                w = lade_warnungen()
                liste = w_alt.get("liste", []) + w["liste"]
                for i, x in enumerate(liste, 1):
                    x["id"] = i
                w = {"liste": liste, "zustand": {**w_alt.get("zustand", {}), **w["zustand"]}}
                speichere_warnungen(w)
            w_alt_pfad.unlink()
        # Tagebuch zurückholen bzw. mit dem aktuellen zusammenführen
        tagebuch_zurueckholen(quelle)
        klima_zurueckholen(quelle)
        with P().klima_sperre:              # boden.json schreibt der Sensor unter dieser Sperre
            grow_dateien_zurueckholen(quelle)
            spiegel_aktualisieren("boden", lade_boden())
        # Kamera-Umhängungen und Markierungen zusammenführen
        kj_alt = lade_kamera_json(quelle / "kamera.json")
        kj = lade_kamera_json()
        if cfg["grow_laeuft"]:
            # Es läuft schon ein neuer Grow: Ab seinem Beginn gelten seine eigenen Markierungen, und
            # der Maßstab wird wie nach einem Umhängen eingemessen (falls die Kamera anders hing).
            beginn = cfg["grow_start"] or (neu[0]["zeit"] if neu else datetime.now().replace(microsecond=0).isoformat())
            grenze = {"seit": beginn, "notiz": "neuer Grow, alter fortgesetzt", "punkte": kj.get("start_punkte")}
            pos = {p["seit"]: p for p in kj_alt.get("positionen", []) + [grenze] + kj.get("positionen", [])}
            speichere_positionen(list(pos.values()), start_punkte=kj_alt.get("start_punkte"))
        elif kj_alt:
            pos = {p["seit"]: p for p in kj_alt.get("positionen", []) + kj.get("positionen", [])}
            speichere_positionen(list(pos.values()),
                                 start_punkte=kj_alt.get("start_punkte", kj.get("start_punkte")))
        schnitte = {b["id"]: b for b in lade_beschnitte(quelle / "kamera.json") + lade_beschnitte()}
        if schnitte:
            speichere_beschnitte(list(schnitte.values()))
        # 4. Aufräumen: die übernommenen Dateien und leere Ordner entfernen, damit kein
        #    Ordner mit veraltetem Zeitraum im Namen übrig bleibt. Liegt noch etwas anderes
        #    darin (z. B. von Hand abgelegt), bleibt der Ordner erhalten, bekommt aber den
        #    Zusatz „(fortgesetzt am …)“.
        for datei in ("messungen.csv", "status.json", "kamera.json", "ausgeschlossen.json", "grow.json"):
            (quelle / datei).unlink(missing_ok=True)
        heute = datum_text(date.today().isoformat(), cfg["datumsformat"])
        for ordner in (quelle, unter):
            if ordner.is_dir():
                for d in sorted(ordner.rglob("*"), reverse=True):
                    if d.is_dir() and not any(d.iterdir()):
                        d.rmdir()
                if not any(ordner.iterdir()):
                    ordner.rmdir()
                else:
                    rest = freier_name(ordner.with_name(f"{ordner.name} (fortgesetzt am {heute})"))
                    ordner.rename(rest)
                    melde(f"Ordner „{ordner.name}“ war nicht leer – umbenannt in „{rest.name}“")
    if not cfg["grow_laeuft"]:
        # Es lief kein Grow: Pflanzen, Lichtplan und Name des alten Grows wieder übernehmen
        gemeinsam = durchgang_kameras(cfg.get("workspace"), ausser=P().id)  # im Workspace läuft schon ein Durchgang:
        for k in ("pflanzen", "grow_start") if gemeinsam else (               # dessen Ort, Licht, Phase und Name bleiben
                  "pflanzen", "grow_name", "grow_start", "licht_an", "licht_aus", "licht_stunden",
                  "standort", "licht_art", "lampe", "koordinaten", "ort",
                  "phase", "profil", "grow_beginn", "klima_vergleich"):
            if k in schnappschuss:
                cfg[k] = schnappschuss[k]
        cfg.update(grow_laeuft=True, einrichtung="")
        speichere_config(cfg)
    else:
        # Lief schon ein neuer Grow: der Grow beginnt jetzt wieder mit dem alten Start („Tag X“)
        alt_start = schnappschuss.get("grow_start") or (alt[0]["zeit"] if alt else "")
        if alt_start and (not cfg["grow_start"] or alt_start < cfg["grow_start"]):
            cfg["grow_start"] = alt_start
            beginn = [d for d in (schnappschuss.get("grow_beginn"), cfg.get("grow_beginn")) if d]
            cfg["grow_beginn"] = min(beginn) if beginn else ""
            speichere_config(cfg)
    melde(f"Grow „{name}“ fortgesetzt: {len(alt)} alte + {len(neu)} neue Messungen, "
          f"{zurueck} Tagesfotos zurückgeholt")
    if schnappschuss.get("mess_version") != MESS_VERSION:     # mit einer älteren Messung gemessen: angleichen
        melde("Der fortgesetzte Grow wurde mit einer älteren Messung gemessen – alle Fotos werden neu gemessen")
        neu_messen_starten()


def csv_export(ordner):
    """messungen.csv eines Grows plus Kamera-Position und umgerechnete Fläche."""
    pfad = ordner / "messungen.csv"
    if not pfad.exists():
        return b""
    with pfad.open(newline="", encoding="utf-8") as f:
        zeilen = list(csv.DictReader(f))
    korrigiere(zeilen, lade_positionen(ordner / "kamera.json"), lade_ausschluss(ordner / "ausgeschlossen.json"),
               lade_beschnitte(ordner / "kamera.json"))
    puffer = io.StringIO()
    wr = csv.writer(puffer)
    wr.writerow(FELDER + ["kamera_position", "flaeche_umgerechnet", "ausgeschlossen"])
    for z in zeilen:
        wr.writerow([z.get(k, "") for k in FELDER] + [z["position"],
                    "" if z["wert"] is None else f"{z['wert']:.4f}", int(z["ausgeschlossen"])])
    return puffer.getvalue().encode()


def seite_umhaengen():
    c = lade_config()
    infos = korrigiere(lese_messungen())
    liste = "".join(
        f'<tr><td>📷 {i["nr"]}</td><td>{i["seit"].replace("T", " ") if i["seit"] else T("umhaengen.messbeginn")}</td>'
        f'<td>×{i["faktor"]:.3f}</td><td>{html.escape(i["notiz"])}</td></tr>' for i in infos)
    tabelle = f"""<h4>{T("umhaengen.positionen")}</h4>
<table><tr><th>{T("umhaengen.position")}</th><th>{T("umhaengen.seit")}</th><th>{T("umhaengen.massstab")}</th><th>{T("umhaengen.notiz")}</th></tr>{liste}</table>
<p class="klein">{T("umhaengen.massstab_hilfe")}</p>"""
    if pause_info() or not c["grow_laeuft"]:   # Schritt 2 steht im Hinweis oben auf der Seite
        return seite(T("seite.umhaengen"), f'<div class="karte">{tabelle}</div>')
    return seite(T("seite.umhaengen"), f"""<div class="karte">
<h3 style="margin-top:0">{T("umhaengen.titel")}{hilfe_knopf("umhaengen")}</h3>
{T("umhaengen.anleitung", n=SERIE, stunden=PAUSE_MAX_MIN // 60)}
<form method="post" action="/umhaengen/start" style="margin:0">
<p><button>{T("umhaengen.starten")}</button> <a href="/">{T("knopf.abbrechen")}</a></p></form>
{tabelle}
</div>""")
