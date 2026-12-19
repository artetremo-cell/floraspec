# Baustein von FloraSpec: Beschnitt-Ausgleich im Wachstum (eingetragene Beschnitte zählen nicht als Schrumpfen).
# Kein eigenständiges Modul: floraspec.py lädt alle Bausteine der Reihe nach in einen gemeinsamen
# Namensraum (wie früher die eine große Datei). Reihenfolge und Übersicht: bausteine/README.md
#
# Beschnitte stehen in kamera.json ("beschnitte"). Eintragen, Prüfen und die Seite /beschneiden bringt das Modul
# „beschnitt“ (module/beschnitt/). Die Rechnung bleibt im Kern: Wer das Modul ausschaltet, behält richtige
# Wachstumswerte für schon eingetragene Beschnitte.

BESCHNITT_MAX_FAKTOR = 3.0              # mehr als 2/3 der Blattfläche auf einmal: eher ein Messfehler, nicht ausgleichen


def lade_beschnitte(pfad=None):
    return [b for b in lade_kamera_json(pfad).get("beschnitte", [])
            if isinstance(b, dict) and b.get("id") and b.get("start") and b.get("ende")]


def speichere_beschnitte(liste, pfad=None):
    pfad = pfad or P().kamera
    d = lade_kamera_json(pfad)
    d["beschnitte"] = sorted(liste, key=lambda b: b["ende"])
    json_schreiben(pfad, d)


def beschnitt_ende_letzter():
    """Ende des letzten Beschnitts (ISO) oder "" – die Sprungprüfung vergleicht nur Fotos danach."""
    return max((b["ende"] for b in lade_beschnitte()), default="")


def beschnitt_fenster(messungen, beschnitte):
    """Fotos während des Schneidens (nur beim Nachtragen möglich: Hände im Bild) zählen nicht."""
    for b in beschnitte:
        for m in messungen:
            if b["start"] <= m["zeit"] < b["ende"]:
                m["zaehlt"] = False
                m["beim_schneiden"] = True


def beschnitt_vorher_nachher(messungen, b, beschnitte=()):
    """Die hellen, gewerteten Fotos direkt vor und direkt nach einem Beschnitt (je bis zu EINMESS_FOTOS).
    beschnitte: alle Beschnitte – Fotos jenseits des nächsten Beschnitts gehören nicht mehr dazu, sonst würde bei
    zwei kurz aufeinander folgenden derselbe Rückgang doppelt ausgeglichen."""
    hell = [m for m in messungen if m["zaehlt"] and m.get("wert") is not None]
    alte = [m for m in hell if m["zeit"] < b["start"]]
    neue = [m for m in hell if m["zeit"] >= b["ende"]]
    andere = [x for x in beschnitte if x["id"] != b["id"]]
    if alte:
        ab = max((x["ende"] for x in andere if x["ende"] <= alte[-1]["zeit"]), default="")
        alte = [m for m in alte if m["zeit"] >= ab]
    naechster = min((x["start"] for x in andere if x["start"] >= b["ende"]), default=None)
    if naechster:
        neue = [m for m in neue if m["zeit"] < naechster]
    return alte[-EINMESS_FOTOS:], neue[:EINMESS_FOTOS]


def beschnitt_faktoren(messungen, beschnitte):
    """Setzt m["bf"] (alle Pflanzen) und m["bfw"] (je Pflanze): Mit diesem Faktor rechnet das Wachstum, als wäre
    nichts abgeschnitten worden – der Beschnitt zählt nicht als Schrumpfen, das Wachstum danach zählt normal.
    Faktor = Fläche vorher / nachher (Median der Fotos direkt davor/danach), nie unter 1. Die angezeigte
    Blattfläche bleibt der echte Wert. Liefert je Beschnitt {"id", "vorher", "nachher", "faktor"}."""
    for m in messungen:
        m["bf"] = 1.0
        m["bfw"] = [1.0] * len(m.get("werte") or [])
    infos = []
    for b in sorted(beschnitte, key=lambda b: b["ende"]):
        alte, neue = beschnitt_vorher_nachher(messungen, b, beschnitte)
        info = {"id": b["id"], "vorher": None, "nachher": None, "faktor": 1.0, "faktoren": []}
        if alte and neue:
            v, n = statistics.median(m["wert"] for m in alte), statistics.median(m["wert"] for m in neue)
            info.update(vorher=v, nachher=n)
            if v > 0 and n > 0:
                info["faktor"] = min(BESCHNITT_MAX_FAKTOR, max(1.0, v / n))
            for i in range(max(len(m["werte"]) for m in alte + neue)):
                va = [m["werte"][i] for m in alte if i < len(m["werte"]) and m["werte"][i]]
                na = [m["werte"][i] for m in neue if i < len(m["werte"]) and m["werte"][i]]
                f = info["faktor"]
                if va and na:
                    f = min(BESCHNITT_MAX_FAKTOR, max(1.0, statistics.median(va) / statistics.median(na)))
                info["faktoren"].append(f)
        for m in messungen:
            if m["zeit"] >= b["ende"]:
                m["bf"] *= info["faktor"]
                m["bfw"] = [x * (info["faktoren"][i] if i < len(info["faktoren"]) else info["faktor"])
                            for i, x in enumerate(m["bfw"])]
        infos.append(info)
    return infos


def pflanzen_faktor(i):
    """Faktor-Funktion für tageswerte(): Beschnitt-Ausgleich der Pflanze Nr. i+1."""
    return lambda m: m["bfw"][i] if i < len(m.get("bfw") or []) else m.get("bf", 1.0)


def beschnitt_pause():
    p = pause_info()
    return p if p and p.get("beschnitt") else None


def beschnitt_abbrechen():
    if beschnitt_pause():
        P().pause.unlink(missing_ok=True)
        melde("Beschneiden abgebrochen – nichts eingetragen, Aufnahme läuft weiter")


