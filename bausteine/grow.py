# Baustein von FloraSpec: Grow: Starten, Abschließen, Fortsetzen, Pause, CSV (Umhängen, Neu messen: Modul „kamera“).
# Kein eigenständiges Modul: floraspec.py lädt alle Bausteine der Reihe nach in einen gemeinsamen
# Namensraum (wie früher die eine große Datei). Reihenfolge und Übersicht: bausteine/README.md

def pause_info():
    return json_lesen(P().pause, None)


def umhaengen_pause():
    """Pause zum Umhängen/Tauschen (nicht zum Beschneiden) oder None."""
    p = pause_info()
    return p if p and not p.get("beschnitt") else None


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
    melde("Einrichtung fertig – Grow läuft" + (", erstes Foto wird gemacht" if hat_kamera(cfg) else ""))
    ausloesen("durchgang.gestartet", kamera=P().id)
    if not hat_kamera(cfg):
        return
    try:
        eine_runde()
    except Exception as e:
        melde(f"Fehler beim Foto: {e}")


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


def grow_zeitraum_ohne_fotos(cfg):
    """(von, bis) eines laufenden Grows ohne Foto-Messungen, zu dem es trotzdem Daten gibt (Tagebuch, Klima, Boden,
    Sensorwerte …) – sonst None."""
    zeiten = []
    for pfad in (P().tagebuch, P().klima, *(P().ordner / n for n in GROW_DATEIEN)):
        d = json_lesen(pfad, None) if pfad.is_file() else None
        liste = (d.get("eintraege") or d.get("liste")) if isinstance(d, dict) else d
        zeiten += [str(x["zeit"])[:10] for x in liste if isinstance(x, dict) and x.get("zeit")] if isinstance(liste, list) else []
    zeiten = [z for z in zeiten if re.fullmatch(r"\d{4}-\d\d-\d\d", z)]
    if not zeiten:
        return None
    return min([*zeiten, *([cfg["grow_start"][:10]] if cfg.get("grow_start") else [])]), max(max(zeiten), date.today().isoformat())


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
        zeitraum = ((messungen[0]["zeit"][:10], messungen[-1]["zeit"][:10]) if messungen
                    else grow_zeitraum_ohne_fotos(cfg) if cfg["grow_laeuft"] else None)
        if zeitraum:
            von, bis = zeitraum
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
            if modul_an("blatt"):              # MESS_VERSION kommt aus dem Modul Blatterkennung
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
    if zeitraum:
        melde(f"Grow abgeschlossen ({len(messungen)} Messungen, {len(tagesfotos)} Tagesfotos) – "
              f"gesichert als „{name}“. Kein Grow läuft, bis ein neuer eingerichtet ist")
        ausloesen("durchgang.abgeschlossen", kamera=P().id, name=name)
        return name
    melde("Grow beendet (es gab noch keine Messungen und keine Einträge)")
    ausloesen("durchgang.abgeschlossen", kamera=P().id, name="")
    return None


def grow_fortsetzen(name):
    """Holt einen abgeschlossenen Grow zurück und lässt ihn weiterlaufen.
    Messungen, die seit dem Abschluss dazugekommen sind, werden angehängt."""
    cfg = lade_config()
    quelle = (P().grows / name).resolve()
    if P().grows.resolve() != quelle.parent or not any((quelle / n).is_file() for n in ("messungen.csv", "grow.json")):
        raise ValueError(T("fehler.grow_unbekannt"))
    schnappschuss = {}
    if (quelle / "grow.json").is_file():
        schnappschuss = json.loads((quelle / "grow.json").read_text(encoding="utf-8"))
    if (cfg["grow_laeuft"] and schnappschuss.get("pflanzen")
            and len(schnappschuss["pflanzen"]) != len(cfg["pflanzen"])):
        raise ValueError(T("fehler.fortsetzen_anzahl", jetzt=len(cfg["pflanzen"]), alt=len(schnappschuss["pflanzen"])))
    with P().sperre:
        # 1. Messungen zusammenführen (nach Zeit sortiert, doppelte Zeiten nur einmal)
        alt = []
        if (quelle / "messungen.csv").is_file():        # fehlt bei einem Grow ohne Kamera
            with (quelle / "messungen.csv").open(newline="", encoding="utf-8") as f:
                alt = list(csv.DictReader(f))
        neu = lese_messungen()
        zeilen = {z["zeit"]: z for z in alt}
        zeilen.update({z["zeit"]: z for z in neu})
        if zeilen:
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
    if modul_an("kamera") and modul_an("blatt") and schnappschuss.get("mess_version") != MESS_VERSION:     # mit einer älteren Messung gemessen: angleichen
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
