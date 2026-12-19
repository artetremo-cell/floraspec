# Baustein von FloraSpec: Messungen: CSV, Markierungen, Korrektur über Umhängungen, Erreichbarkeit (auswerten: Modul „kamera“).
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


def erreichbarkeit():
    return json_lesen(P().erreichbar, {})


def kamera_ausfall():
    """Liefert (seit, Minuten, Fehler), wenn die Kamera länger als erlaubt nicht antwortet."""
    if not modul_an("kamera"):
        return None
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
