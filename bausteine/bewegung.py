# Baustein von FloraSpec: Kamera bewegt? (App-Seite: Referenzbild, Prüfung, neu einmessen).
# Kein eigenständiges Modul: floraspec.py lädt alle Bausteine der Reihe nach in einen gemeinsamen
# Namensraum (wie früher die eine große Datei). Reihenfolge und Übersicht: bausteine/README.md

def bewegung_zustand():
    return json_lesen(P().ordner / "bewegung.json", {})


def bewegung_referenz_setzen(kanten, maske, zeit, position, z=None):
    """Referenz = das letzte unauffällige Foto. Verglichen wird immer damit: Langsame Änderungen (Pflanze, Licht
    im Tagesverlauf, ein Topf rutscht millimeterweise) ziehen die Referenz mit, nur plötzliche Sprünge fallen auf."""
    kanten.save(P().ordner / "bewegung_ref.png")
    maske.save(P().ordner / "bewegung_maske.png")
    z = z if z is not None else bewegung_zustand()
    if z.get("position") != position:
        z["basis"] = []
    z.update(referenz=zeit.isoformat(), position=position)
    z.pop("verdacht", None)
    json_schreiben(P().ordner / "bewegung.json", z)


def kamera_bewegung_pruefen(cfg, zeit, bild):
    """Nach jedem hellen Foto eines laufenden Grows. Liefert "ok", "verdacht" (Kontrollfoto geplant) oder "bewegt"."""
    if not cfg.get("bewegung_pruefen", True):
        return "ok"
    with P().sperre:
        position = 1 + len(lade_positionen())
    kanten, maske = bewegung_bild(bild)
    z = bewegung_zustand()
    try:
        ref = Image.open(P().ordner / "bewegung_ref.png").convert("L")
        ref_m = Image.open(P().ordner / "bewegung_maske.png").convert("L")
        if ref.size != BEWEGUNG_GROESSE or ref_m.size != BEWEGUNG_GROESSE:
            raise OSError
    except OSError:
        ref = None
    if ref is None or z.get("position") != position:
        bewegung_referenz_setzen(kanten, maske, zeit, position, z)
        return "ok"
    dx, dy, best, null, anteil = bewegung_vergleich(ref, ref_m, kanten, maske)
    if anteil < BEWEGUNG_MIN_FLAECHE or null >= 1e9:
        return "ok"                                 # kaum Hintergrund zu sehen – kein Urteil, Referenz bleibt
    basis = z.get("basis", [])
    ueblich = statistics.median(basis) if len(basis) >= 3 else None
    if cfg.get("halterung_wackelt"):
        # Wackelige Halterung: kleine Bewegungen gleicht wackel_versatz() je Foto aus – gemeldet wird nur, was
        # darüber hinausgeht (Sprung bis an den Rand des Suchbereichs, Bild ganz anders: abgestürzt, umgestellt)
        verschoben = max(abs(dx), abs(dy)) >= WACKEL_GRENZE and best < null * BEWEGUNG_BESSER
        anders = (ueblich is not None and null > max(ueblich * WACKEL_ANDERS, ueblich + 25)
                  and best > ueblich * WACKEL_ANDERS)
    else:
        verschoben = max(abs(dx), abs(dy)) >= BEWEGUNG_MIN_PX and best < null * BEWEGUNG_BESSER
        anders = ueblich is not None and null > max(ueblich * BEWEGUNG_ANDERS, ueblich + 10) and best > ueblich * BEWEGUNG_ANDERS
    if not (verschoben or anders):
        z["basis"] = (basis + [round(null, 2)])[-30:]
        if z.get("verdacht"):
            melde("Kamera doch nicht bewegt – das Kontrollfoto passt wieder zum Foto davor")
        bewegung_referenz_setzen(kanten, maske, zeit, position, z)
        return "ok"
    v = z.get("verdacht")
    frisch = v and zeit - datetime.fromisoformat(v["zeit"]) <= timedelta(hours=AUSREISSER_MAX_STD)
    if not frisch:
        z["verdacht"] = {"zeit": zeit.isoformat(), "dx": dx, "dy": dy, "verschoben": verschoben}
        json_schreiben(P().ordner / "bewegung.json", z)
        melde(f"Bild weicht plötzlich vom Foto davor ab (Abweichung {null:.1f}, üblich {ueblich or 0:.1f}; verschoben "
              f"{dx * 100 / BEWEGUNG_GROESSE[0]:+.1f} % / {dy * 100 / BEWEGUNG_GROESSE[1]:+.1f} %) – Kamera bewegt? "
              f"Kontrollfoto in {nachmessen_text()}")
        nachmessen_planen(P(), "bewegung")
        return "verdacht"
    # bestätigt: neue Kamera-Position ab dem ersten veränderten Foto, Markierungen mitverschieben
    fx, fy = dx / BEWEGUNG_GROESSE[0], dy / BEWEGUNG_GROESSE[1]
    with P().sperre:
        pos = lade_positionen()
        alte = punkte_fuer(v["zeit"]) or []
        neue = ([[round(min(1, max(0, q[0] + fx)), 4), round(min(1, max(0, q[1] + fy)), 4)] if q else q for q in alte]
                if verschoben else alte)
        pos.append({"seit": v["zeit"], "notiz": T("bewegung.notiz"), "punkte": neue, "automatisch": "bewegung"})
        speichere_positionen(pos)
    ausreisser_offen("flaeche", loeschen=True)
    bewegung_referenz_setzen(kanten, maske, zeit, position + 1)
    richtung = (T("bewegung.verschoben", x=f"{fx * 100:+.0f}", y=f"{fy * 100:+.0f}") if verschoben
                else T("bewegung.verdreht"))
    warnen("kamera_bewegt", "warn.kamera_bewegt", {"zeit": v["zeit"][11:16], "richtung": richtung, "nr": position + 1})
    return "bewegt"


def bewegung_offen():
    try:
        v = bewegung_zustand().get("verdacht")
        return bool(v) and datetime.now() - datetime.fromisoformat(v["zeit"]) <= timedelta(hours=AUSREISSER_MAX_STD)
    except (KeyError, ValueError):
        return False
