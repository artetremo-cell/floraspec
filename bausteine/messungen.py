# Baustein von FloraSpec: Messungen: CSV, Einmessen/Korrektur, Erreichbarkeit, auswerten() nach jedem Foto.
# Kein eigenständiges Modul: floraspec.py lädt alle Bausteine der Reihe nach in einen gemeinsamen
# Namensraum (wie früher die eine große Datei). Reihenfolge und Übersicht: bausteine/README.md

def lese_messungen():
    if not P().mess_csv.exists():
        return []
    with P().mess_csv.open(newline="", encoding="utf-8") as f:
        return [z for z in csv.DictReader(f) if zeile_ok(z)]


def zeile_ok(z):
    """Vollständige Messzeile? Ein Stromausfall mitten im Schreiben kann eine halbe Zeile hinterlassen."""
    try:
        datetime.fromisoformat(z.get("zeit") or "")
        float(z.get("flaeche_prozent") or "")
        float(z.get("helligkeit") or "")
    except ValueError:
        return False
    return z.get("gemessen") in ("0", "1") and bool(z.get("datei"))


def csv_spalten_pruefen():
    """Ältere messungen.csv bekommen die neuen Spalten (leer) – einmalig, nichts geht verloren."""
    if P().mess_csv.exists():
        with P().mess_csv.open(newline="", encoding="utf-8") as f:
            kopf = next(csv.reader(f), [])
        if kopf and kopf != FELDER:
            schreibe_messungen(lese_messungen())


def schreibe_messungen(zeilen):
    tmp = P().mess_csv.with_suffix(".tmp")
    with tmp.open("w", newline="", encoding="utf-8") as f:
        wr = csv.DictWriter(f, FELDER, extrasaction="ignore", restval="")
        wr.writeheader()
        wr.writerows(zeilen)
        f.flush()
        os.fsync(f.fileno())                    # wie json_schreiben: Stromausfall darf die Messwerte nicht leeren
    ersetzen(tmp, P().mess_csv)


def lade_ausschluss(pfad=None):
    return set(json_lesen(pfad or P().ausschluss, {}).get("zeiten", []))


def speichere_ausschluss(zeiten, pfad=None):
    json_schreiben(pfad or P().ausschluss, {"zeiten": sorted(zeiten)})


def foto_werten(zeit, werten):
    """Schließt eine Messung aus (werten=False) oder nimmt sie wieder auf. Nichts wird gelöscht."""
    with P().sperre:
        aus = lade_ausschluss()
        (aus.discard if werten else aus.add)(zeit)
        speichere_ausschluss(aus)
    melde(f"Foto {zeit.replace('T', ' ')} " + ("wird wieder gewertet" if werten else "wird nicht gewertet"))
    if not werten:
        warnungen_erledigen(lambda w: w.get("foto_zeit") == zeit, "Foto wird nicht gewertet")


def lade_kamera_json(pfad=None):
    """kamera.json: Umhängungen der Kamera ("positionen") und die Markierungen der Pflanzen
    ("start_punkte" für Position 1, "punkte" in jeder späteren Position)."""
    return json_lesen(pfad or P().kamera, {})


def lade_positionen(pfad=None):
    return lade_kamera_json(pfad).get("positionen", [])


def speichere_positionen(pos, pfad=None, start_punkte=False):
    """Schreibt die Positionen; start_punkte=False lässt die Markierungen von Position 1 unverändert."""
    pfad = pfad or P().kamera
    d = lade_kamera_json(pfad)
    d["positionen"] = sorted(pos, key=lambda p: p["seit"])
    if start_punkte is not False:
        d["start_punkte"] = start_punkte
    json_schreiben(pfad, d)


def punkte_fuer(zeit=None, kj=None):
    """Markierungen der Pflanzen an der Kamera-Position, die zum Zeitpunkt zeit (ISO-Text) galt.
    zeit=None: aktuelle Position. None = keine Markierung (eine Pflanze, größte Fläche)."""
    kj = lade_kamera_json() if kj is None else kj
    gueltig = [p for p in sorted(kj.get("positionen", []), key=lambda p: p["seit"])
               if zeit is None or p["seit"] <= zeit]
    for p in reversed(gueltig):
        if "punkte" in p:
            return p["punkte"]
    return kj.get("start_punkte")


def datei_zeit(datei):
    """'2026-12-03/233002.jpg' → '2026-12-03T23:30:02'."""
    tag, rest = datei.split("/")[-2:]
    return f"{tag}T{rest[0:2]}:{rest[2:4]}:{rest[4:6]}"


def einzelwerte(m):
    """Rohwerte je Pflanze einer Messung (None = zusammengewachsen bzw. nicht gefunden)."""
    w = [m.get(f"pflanze{i}_prozent") or "" for i in range(1, MAX_PFLANZEN + 1)]
    if not any(w) and not m.get("verbunden"):
        # ältere Zeilen / eine Pflanze; 0 = Markierung hat nichts gefunden → kein Einzelwert
        f = float(m["flaeche_prozent"])
        return [f if f > 0 else None]
    return [float(v) if v else None for v in w]


EINMESS_FOTOS = SERIE   # so viele helle Fotos vor/nach dem Umhängen werden verglichen


def korrigiere(messungen, positionen=None, ausschluss=None, beschnitte=None):
    """Rechnet die Blattfläche über Kamera-Umhängungen hinweg auf einen Maßstab um.

    Nach jedem Umhängen wird die Fläche vorher (Median der letzten 3 hellen Fotos,
    normalerweise die Serie direkt vor dem Umhängen) mit der Fläche nachher (Median
    der ersten 3 hellen Fotos, die Serie direkt danach) verglichen. Daraus
    ergibt sich ein Faktor, mit dem alle späteren Werte multipliziert werden – so
    läuft die Kurve ohne Sprung weiter. Die Rohwerte in messungen.csv bleiben unverändert.
    Verglichen wird die Fläche aller Pflanzen zusammen; der Faktor gilt für jede einzelne.
    Ergänzt jede Messung um "position" (1, 2, …), "wert" (umgerechnete Gesamtfläche) und
    "werte" (umgerechnet je Pflanze, None = zusammengewachsen/nicht gefunden).
    Beschnitte (aus kamera.json, bei einem archivierten Grow mitgeben): "bf"/"bfw" = Ausgleich fürs Wachstum,
    Fotos während des Schneidens zählen nicht (beschnitt_faktoren())."""
    if positionen is None:
        positionen = lade_positionen()
        if beschnitte is None:
            beschnitte = lade_beschnitte()
    if ausschluss is None:
        ausschluss = lade_ausschluss()
    for m in messungen:
        m["ausgeschlossen"] = m["zeit"] in ausschluss
        m["zaehlt"] = m["gemessen"] == "1" and not m["ausgeschlossen"]
    beschnitt_fenster(messungen, beschnitte or [])
    marke_faktoren(messungen, positionen)          # Bezugsmarke: Maßstab je Foto (m["mk"], sonst 1.0)
    grenzen = sorted(p["seit"] for p in positionen)
    infos = [{"nr": 1, "seit": None, "notiz": "", "faktor": 1.0, "vorher": None, "nachher": None}]
    for i, p in enumerate(sorted(positionen, key=lambda p: p["seit"])):
        infos.append({"nr": i + 2, "seit": p["seit"], "notiz": p.get("notiz", ""),
                      "faktor": None, "vorher": None, "nachher": None})
    for m in messungen:
        m["position"] = 1 + sum(1 for g in grenzen if m["zeit"] >= g)
    hell = [m for m in messungen if m["zaehlt"]]
    for info in infos:
        nr = info["nr"]
        eigene = [m for m in hell if m["position"] == nr]
        if nr > 1:
            alte = [m for m in hell if m["position"] == nr - 1][-EINMESS_FOTOS:]
            vorher = [m["wert"] for m in alte]
            nachher = [float(m["flaeche_prozent"]) * m["mk"] for m in eigene][:EINMESS_FOTOS]
            faktor = infos[nr - 2]["faktor"]
            # vorher 0 % (z. B. kaputte Kamera vor dem Tausch): kein Maßstab ×0 – dann bleibt der bisherige
            if vorher and nachher and statistics.median(nachher) > 0 and statistics.median(vorher) > 0:
                info["vorher"] = statistics.median(vorher)
                info["nachher"] = statistics.median(nachher)
                info["vorher_roh"] = statistics.median(float(m["flaeche_prozent"]) for m in alte)
                faktor = info["vorher"] / info["nachher"]
            info["faktor"] = faktor
        for m in eigene:
            m["wert"] = float(m["flaeche_prozent"]) * m["mk"] * info["faktor"]
            m["werte"] = [None if v is None else v * m["mk"] * info["faktor"] for v in einzelwerte(m)]
    for m in messungen:
        m.setdefault("wert", None)
        m.setdefault("werte", [])
    beschnitt_faktoren(messungen, beschnitte or [])
    return infos


def pflanzen_wert(i):
    """Wert-Funktion für tageswerte(): Pflanze Nr. i+1."""
    return lambda m: m["werte"][i] if i < len(m["werte"]) else None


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


def erreichbarkeit():
    return json_lesen(P().erreichbar, {})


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


def kamera_ausfall():
    """Liefert (seit, Minuten, Fehler), wenn die Kamera länger als erlaubt nicht antwortet."""
    e = erreichbarkeit()
    cfg = lade_config()
    aktiv = cfg.get("frei_intervall") if cfg.get("modus") == "frei" else cfg["grow_laeuft"]
    if not e.get("fehler_seit") or pause_info() or not aktiv:
        return None
    seit = datetime.fromisoformat(e["fehler_seit"])
    minuten = (datetime.now() - seit).total_seconds() / 60
    if minuten < cfg["kamera_warnung_minuten"]:
        return None
    return seit, minuten, e.get("letzter_fehler", "")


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


def auswerten(cfg, zeit, daten, nachtrag=False):
    """nachtrag=True: Foto aus dem Fotospeicher der Kamera (aufgenommen, als FloraSpec nicht erreichbar war) – wird
    gemessen und archiviert, löst aber keine Prüfungen/Warnungen aus (die wären längst überholt)."""
    # Gemessen wird das gespeicherte Arbeitsfoto (800x600) – genau wie bei „Alle Fotos neu messen“,
    # damit live gemessene und neu gemessene Werte exakt übereinstimmen.
    ordner = P().fotos / zeit.strftime("%Y-%m-%d")
    ordner.mkdir(parents=True, exist_ok=True)
    datei = ordner / zeit.strftime("%H%M%S.jpg")
    Image.open(io.BytesIO(daten)).convert("RGB").resize(ANALYSE_GROESSE, Image.LANCZOS).save(
        datei, "JPEG", quality=88)
    bild = Image.open(datei).convert("RGB")
    marke = marke_im_bild(cfg, bild)
    versatz = (0.0, 0.0)
    if not nachtrag:
        try:
            versatz = wackel_versatz(cfg, zeit, bild, marke)
        except Exception as e:
            melde(f"Wackel-Ausgleich fehlgeschlagen: {e!r}")
    erg = messen(bild, cfg, punkte_verschieben(punkte_fuer(zeit.isoformat()), versatz))
    helligkeit, flaeche = erg["helligkeit"], erg["flaeche"]
    gemessen = helligkeit >= cfg["min_helligkeit"]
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
        if gemessen:
            archiv_pruefen(cfg, lade_status(), zeit, daten)
    if gemessen and not nachtrag:
        try:
            anzeige_auswerten(cfg, zeit, daten)
        except Exception as e:
            melde(f"Anzeige ablesen fehlgeschlagen: {e}")
        try:
            kamera_bewegung_pruefen(cfg, zeit, bild)
        except Exception as e:
            melde(f"Prüfung „Kamera bewegt“ fehlgeschlagen: {e!r}")
        try:
            beschnitt_offen()
        except Exception as e:
            melde(f"Beschnitt prüfen fehlgeschlagen: {e!r}")
        try:
            marke_zaehlen(cfg, zeit, marke)
        except Exception as e:
            melde(f"Bezugsmarke zählen fehlgeschlagen: {e!r}")
        try:
            substrat_auswerten(cfg, zeit, bild)
        except Exception as e:
            melde(f"Substrat auswerten fehlgeschlagen: {e!r}")
        try:
            schaedlinge_nebenbei(cfg, zeit, bild)
        except Exception as e:
            melde(f"Gelbtafel zählen fehlgeschlagen: {e!r}")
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
