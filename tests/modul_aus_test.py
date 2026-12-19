#!/usr/bin/env python3
"""Jedes Kern-Modul einzeln ausschalten (und einmal alle): Alle Seiten müssen trotzdem gehen.

    python3 tests/modul_aus_test.py [modul …]

Der Systemtest prüft nur „alle an“ und „alle aus“. Hier fällt auf, wenn ein Modul oder der Kern ein anderes Modul
benutzt, ohne vorher modul_an() zu fragen. Je Fall ein eigenes FloraSpec (höchstens 4 gleichzeitig) mit einer
Grow-Kamera samt Klimawerten, einer Freecam und einer Trackercam (alle ohne Gerät dahinter).
"""
import json
import os
import re
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path

HIER = Path(__file__).resolve().parent
WURZEL = HIER.parent
sys.path.insert(0, str(HIER))
from systemtest import Browser, durchklicken, erreichbar, freier_port, warten  # noqa: E402

KERN = sorted(p.parent.name for p in (WURZEL / "module").glob("*/modul.json")
              if json.loads(p.read_text(encoding="utf-8")).get("bausteine"))
PW = "Modul-Test #1"


def fall(aus):
    """FloraSpec ohne die Module in aus starten und durchklicken → (Name, [(gut, Text)])."""
    name = "alle an" if not aus else "alle aus" if len(aus) == len(KERN) else "ohne " + ", ".join(aus)
    erg = []
    ok = lambda b, t: erg.append((bool(b), t)) or bool(b)
    daten = Path(tempfile.mkdtemp(prefix="floraspec-modul-aus-"))
    port = freier_port()
    kamera = {"kamera_url": "http://127.0.0.1:9", "benachrichtigen": False}
    (daten / "config.json").write_text(json.dumps({"web_port": port, "kameras": [
        {**kamera, "id": "kamera-1", "name": "Zelt", "grow_laeuft": True, "grow_start": "2026-01-01T00:00:00",
         "pflanzen": [{"name": "A"}, {"name": "B"}], "boden_trocken_mv": 2800, "boden_nass_mv": 1200},
        {**kamera, "id": "kamera-2", "name": "Wohnzimmer", "modus": "frei", "frei_intervall": 60},
        {**kamera, "id": "kamera-3", "name": "Falle", "modus": "frei", "tracker": True, "anzeige_an": True}]}), encoding="utf-8")
    (daten / "daten" / "kameras" / "kamera-1").mkdir(parents=True)
    ordner = daten / "daten" / "kameras" / "kamera-1"
    zeiten = [(datetime.now() - timedelta(hours=h)).isoformat(timespec="seconds") for h in (3, 2, 1)]
    (ordner / "klima.json").write_text(json.dumps({"eintraege": [
        {"id": f"k{i}", "zeit": z, "temp": 24.5, "rlf": 60, "pflanze": 0, "quelle": "manuell"} for i, z in enumerate(zeiten)]}))
    (ordner / "boden.json").write_text(json.dumps([{"zeit": z, "mv": 2000, "quelle": "kamera"} for z in zeiten]))
    (daten / "daten" / "module.json").write_text(json.dumps({"module": {m: {"an": m not in aus} for m in KERN}}))
    ausgabe = daten / "ausgabe.txt"
    log = open(ausgabe, "w", encoding="utf-8")
    proc = subprocess.Popen([sys.executable, str(WURZEL / "floraspec.py")], stdout=log, stderr=subprocess.STDOUT, env=dict(
        os.environ, PYTHONIOENCODING="utf-8", FLORASPEC_DATEN=str(daten), FLORASPEC_BILDER=str(daten / "bilder")))
    try:
        if not ok(warten(lambda: erreichbar(port) or proc.poll() is not None, 90) and proc.poll() is None, "startet"):
            return name, erg + [(False, ausgabe.read_text(encoding="utf-8", errors="replace")[-800:])]
        b = Browser(f"https://127.0.0.1:{port}")
        b.post("/login", {"benutzer": "admin", "passwort": "admin"})
        b.post("/zugang-einrichten", {"benutzer": "tester", "passwort": PW, "passwort2": PW})
        html_ = lambda pfad: b.get(pfad)[2].decode("utf-8", "replace")
        for ansicht in ("erweitert", "einfach"):
            b.post("/konto/ansicht", {"ansicht": ansicht})
            n, probleme = durchklicken(b)
            probleme = [x for x in probleme if not re.match(r"502 /k/[^/]+/(live|vorschau|tracker)\.jpg", x)]   # keine Kamera da
            ok(n >= 12 and not probleme, f"{ansicht}: {n} Seiten, Probleme: {probleme[:6] or 'keine'}")
        b.post("/konto/ansicht", {"ansicht": "erweitert"})
        # Richtwerte (Phase, Profil) gehören zum Kern und lassen sich immer speichern
        t = b.post("/k/kamera-1/klima/einstellung", {"zurueck": "einstellungen", "profil": "", "phase": "",
                                                     "blatt_abweichung": "1.5"})
        kam = lambda i: json.loads((daten / "config.json").read_text(encoding="utf-8"))["kameras"][i]
        ok(t[0] == 200 and kam(0).get("blatt_abweichung") == 1.5, "Richtwerte speichern")
        ok(('href="/k/kamera-1/klima"' in html_("/k/kamera-1/")) == ("sensoren" not in aus), "Klima-Seite im Menü passt zum Modul")
        ok((b.get("/usb")[0] == 200) == ("einbinden" not in aus) and b.get("/einrichten")[0] == 200, "Einbinden-Seite nur mit Modul, Formular immer")
        ok((b.get("/k/kamera-1/klima")[0] == 200) == ("sensoren" not in aus), "Klima-Seite nur mit Modul")
        if "sensoren" in aus:
            ok(len(json.loads((ordner / "klima.json").read_text())["eintraege"]) == 3, "Klimawerte bleiben erhalten")
        if "freecam" in aus:
            t = html_("/k/kamera-2/")
            ok('name="modus" value="pflanzen"' in t and "Module" in t, "Freecam: Pausen-Karte mit Weg zurück")
            ok(b.post("/k/kamera-2/jetzt", {})[0] < 500, "Freecam: „Foto jetzt“ ohne Modul bricht nicht")
            b.post("/k/kamera-1/modus", {"modus": "frei"})
            ok(kam(0).get("modus", "pflanzen") != "frei", "Freecam: neue gibt es ohne Modul nicht")
            b.post("/k/kamera-2/modus", {"modus": "pflanzen"})
            ok(kam(1).get("modus", "pflanzen") == "pflanzen" and b.get("/k/kamera-2/")[0] == 200, "Freecam: zurück zur Pflanzenkamera")
        text = ausgabe.read_text(encoding="utf-8", errors="replace")
        schlecht = [z for z in text.splitlines() if re.search(r"Traceback|NameError|AttributeError|KeyError|TypeError|Modul \S+: Fehler|"
                                                              r"Modul \S+ abgeschaltet", z)]
        ok(not schlecht, f"keine Fehler im Protokoll {schlecht[:5] or ''}")
    except Exception as ex:                 # noqa: BLE001
        ok(False, f"Abbruch: {type(ex).__name__}: {ex}")
    finally:
        proc.terminate()
        try:
            proc.wait(20)
        except subprocess.TimeoutExpired:
            proc.kill()
        log.close()
    return name, erg


def main():
    faelle = [[m] for m in (sys.argv[1:] or KERN)] + ([] if sys.argv[1:] else [list(KERN), []])
    fehler = 0
    with ThreadPoolExecutor(4) as pool:
        for name, erg in pool.map(fall, faelle):
            print(f"— {name} —")
            for gut, text in erg:
                print(("ok    " if gut else "FEHLER") + "  " + text, flush=True)
                fehler += not gut
    print("ALLES OK" if not fehler else f"{fehler} FEHLER")
    return 1 if fehler else 0


if __name__ == "__main__":
    sys.exit(main())
