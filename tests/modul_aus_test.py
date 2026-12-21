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
import shutil
import subprocess
import sys
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HIER = Path(__file__).resolve().parent
WURZEL = HIER.parent
sys.path.insert(0, str(HIER))
from systemtest import Browser, durchklicken, erreichbar, freier_port, warten  # noqa: E402
import modulquelle  # noqa: E402

# Kern-Module: das mitgelieferte Demo-Modul + die aus dem Katalog-Repo (seit 1.13, siehe modulquelle.py)
ORDNER = {p.parent.name: p.parent for w in (WURZEL / "module", modulquelle.QUELLE, modulquelle.GEPARKT) for p in w.glob("*/modul.json")}
KERN = sorted(m for m, o in ORDNER.items() if json.loads((o / "modul.json").read_text(encoding="utf-8")).get("bausteine"))
BRAUCHT = {m: set(json.loads((ORDNER[m] / "modul.json").read_text(encoding="utf-8")).get("braucht", {})) for m in KERN}
PW = "Modul-Test #1"
SCHLUESSEL = {k for f in [WURZEL / "sprachen" / "de.json", *(o / "sprachen" / "de.json" for o in ORDNER.values())] if f.is_file()
              for k in json.loads(f.read_text(encoding="utf-8")) if "." in k}


class Leser(Browser):
    """Browser, der auf jeder Seite nach rohen Textschlüsseln (fehlender Text) und toten FAQ-Sprungzielen sucht."""

    def __init__(self, *a):
        super().__init__(*a)
        self.roh, self.tot = set(), set()

    def get(self, pfad, *a, **k):
        erg = super().get(pfad, *a, **k)
        t = erg[2].decode("utf-8", "replace") if erg[2][:400].lstrip().lower().startswith(b"<!doctype") else ""
        sichtbar = re.sub(r"<(script|style|pre|code)\b.*?</\1>", " ", t, flags=re.S)
        self.roh |= {(pfad, w) for w in re.findall(r"[a-z_]+(?:\.[a-z0-9_]+)+", re.sub(r"<[^>]+>", " ", sichtbar)) if w in SCHLUESSEL}
        if pfad.split("?")[0] in ("/faq", "/anleitungen"):
            self.tot |= {(pfad, z) for z in re.findall(r'href="#(\w+)"', sichtbar) if f'id="{z}"' not in t}
        return erg


def sensor_geraet():
    """Nachgestelltes Gerät, das nur Sensorwerte liefert → (Server, Liste der gefragten Pfade)."""
    anfragen = []

    class Geraet(BaseHTTPRequestHandler):
        def do_GET(self):
            anfragen.append(self.path)
            gut = self.path == "/status"
            daten = json.dumps({"name": "sensor", "firmware": "floraspec-9", "temperatur": 23.4, "luftfeuchte": 55}).encode() if gut else b"-"
            self.send_response(200 if gut else 404)
            self.send_header("Content-Length", str(len(daten)))
            self.end_headers()
            self.wfile.write(daten)

        def log_message(self, *a):
            pass
    srv = ThreadingHTTPServer(("127.0.0.1", 0), Geraet)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, anfragen


def fall(aus):
    """FloraSpec ohne die Module in aus starten und durchklicken → (Name, [(gut, Text)])."""
    name = "alle an" if not aus else "alle aus" if len(aus) == len(KERN) else "ohne " + ", ".join(aus)
    erg = []
    ok = lambda b, t: erg.append((bool(b), t)) or bool(b)
    daten = Path(tempfile.mkdtemp(prefix="floraspec-modul-aus-"))
    port = freier_port()
    kamera = {"kamera_url": "http://127.0.0.1:9", "benachrichtigen": False}
    geraet, anfragen = sensor_geraet()
    (daten / "config.json").write_text(json.dumps({"web_port": port, "kameras": [
        {**kamera, "id": "kamera-1", "name": "Zelt", "grow_laeuft": True, "grow_start": "2026-01-01T00:00:00",
         "pflanzen": [{"name": "A"}, {"name": "B"}], "boden_trocken_mv": 2800, "boden_nass_mv": 1200},
        {**kamera, "id": "kamera-2", "name": "Wohnzimmer", "modus": "frei", "frei_intervall": 60},
        {**kamera, "id": "kamera-3", "name": "Falle", "modus": "frei", "tracker": True, "anzeige_an": True},
        {**kamera, "id": "kamera-4", "name": "Sensorplatz", "kamera_url": f"http://127.0.0.1:{geraet.server_port}",
         "grow_laeuft": True, "grow_start": "2026-01-01T00:00:00", "pflanzen": [{"name": "C"}], "bild_helligkeit": 1}]}), encoding="utf-8")
    (daten / "daten" / "kameras" / "kamera-1").mkdir(parents=True)
    ordner = daten / "daten" / "kameras" / "kamera-1"
    zeiten = [(datetime.now() - timedelta(hours=h)).isoformat(timespec="seconds") for h in (3, 2, 1)]
    (ordner / "klima.json").write_text(json.dumps({"eintraege": [
        {"id": f"k{i}", "zeit": z, "temp": 24.5, "rlf": 60, "pflanze": 0, "quelle": "manuell"} for i, z in enumerate(zeiten)]}))
    (ordner / "boden.json").write_text(json.dumps([{"zeit": z, "mv": 2000, "quelle": "kamera"} for z in zeiten]))
    modulquelle.bereitstellen(daten)
    (daten / "daten" / "module.json").write_text(json.dumps({"module": {m: {"an": m not in aus} for m in KERN}}))
    ausgabe = daten / "ausgabe.txt"
    log = open(ausgabe, "w", encoding="utf-8")
    proc = subprocess.Popen([sys.executable, str(WURZEL / "floraspec.py")], stdout=log, stderr=subprocess.STDOUT, env=dict(
        os.environ, PYTHONIOENCODING="utf-8", FLORASPEC_DATEN=str(daten), FLORASPEC_BILDER=str(daten / "bilder")))
    try:
        if not ok(warten(lambda: erreichbar(port) or proc.poll() is not None, 90) and proc.poll() is None, "startet"):
            return name, erg + [(False, ausgabe.read_text(encoding="utf-8", errors="replace")[-800:])]
        b = Leser(f"https://127.0.0.1:{port}")
        b.post("/login", {"benutzer": "admin", "passwort": "admin"})
        b.post("/zugang-einrichten", {"benutzer": "tester", "passwort": PW, "passwort2": PW})
        html_ = lambda pfad: b.get(pfad)[2].decode("utf-8", "replace")
        for ansicht in ("erweitert", "einfach"):
            b.post("/konto/ansicht", {"ansicht": ansicht})
            n, probleme = durchklicken(b)
            probleme = [x for x in probleme if not re.match(r"502 /k/[^/]+/(live|vorschau|tracker)\.jpg", x)]   # keine Kamera da
            ok(n >= 12 and not probleme, f"{ansicht}: {n} Seiten, Probleme: {probleme[:6] or 'keine'}")
        b.post("/konto/ansicht", {"ansicht": "erweitert"})
        for seite in ("/module", "/assistent", "/faq", "/anleitungen"):
            b.get(seite)
        ok(not b.roh, f"keine rohen Textschlüssel auf den Seiten {sorted(b.roh)[:5] or ''}")
        ok(not b.tot, f"keine toten Sprungziele in der Hilfe {sorted(b.tot)[:5] or ''}")
        ok("Module ausgefallen" not in html_("/") and "Modules not working" not in html_("/"), "kein falscher Ausfall-Hinweis")
        t = b.post("/k/kamera-2/profile/speichern", {"name": "Testprofil", "id": ""})
        ok(t[0] != 404, f"Pflanzenprofil von der Freecam-Seite aus speichern ({t[0]})")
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
        if "kamera" in aus:
            alle = [b.get("/k/kamera-1" + x)[0] for x in ("/ausrichten", "/umhaengen", "/schaerfe", "/live.jpg", "/vorschau.jpg")]
            ok(set(alle) == {404}, f"Kamera: Seiten des Moduls gibt es nicht {alle}")
            for x in ("/jetzt", "/tauschen", "/umhaengen/start", "/neuberechnen"):
                ok(b.post("/k/kamera-1" + x, {})[0] == 404, f"Kamera: {x} gibt es nicht")
            ok(not (ordner / "pause.json").exists(), "Kamera: keine Aufnahme-Pause entstanden")
            form = {"name": "Sensorplatz neu", "kamera_url": f"http://127.0.0.1:{geraet.server_port}", "grow_name": "Test",
                    "pflanze1": "C", "art1": "Tomate", "standort": "innen", "licht_art": "kunstlicht", "licht_an": "06:00",
                    "licht_stunden": "18"}
            vorher = kam(3)
            t = b.post("/k/kamera-4/einstellungen", form)
            ok(kam(3)["name"] == "Sensorplatz neu" and 'value="Test"' in html_("/k/kamera-4/einstellungen"),
               "Kamera: Einstellungen speichern geht " + "".join(re.findall(r'class="minus"><b>([^<]*)', t[2].decode("utf-8", "replace"))[:1]))
            ok(all(kam(3).get(k) == v for k, v in vorher.items() if k.startswith(("bild_", "archiv", "roi", "intervall"))),
               "Kamera: Bild- und Foto-Einstellungen bleiben gespeichert")
            ziel = b.post("/einrichten", {**form, "name": "Neuer Platz", "ohne_kamera": "on", "anzahl": "1", "kamera_warnung_minuten": "60",
                                         "gelb_warnung_prozent": "10", "sprung_warnung_prozent": "25"})
            neu = kam(-1)
            ok(ziel[0] in (200, 302, 303) and neu["name"] == "Neuer Platz" and neu["grow_laeuft"] and not neu.get("einrichtung"),
               "Kamera: neuer Grow läuft sofort, ohne Markieren")
            b.post("/k/kamera-4/abschliessen", {"name": "Alt"})
            ok(not kam(3)["grow_laeuft"] and "/einrichten" in html_("/k/kamera-4/"), "Kamera: abschließen geht, „Neuer Grow“ wird angeboten")
            if "sensoren" not in aus:
                ok("Alt" in html_("/k/kamera-4/grows"), "Kamera: abgeschlossener Grow mit Sensorwerten steht im Archiv")
            b.post("/k/kamera-4/einrichten", {**form, "anzahl": "1"})
            ok(kam(3)["grow_laeuft"] and b.get("/k/kamera-4/")[0] == 200, "Kamera: nächster Grow läuft sofort")
            ok(not any(x.startswith(("/capture", "/control", "/puffer")) for x in anfragen), f"Kamera: Gerät wird nie nach Fotos gefragt {sorted(set(anfragen))}")
            if "sensoren" not in aus:
                alles = "".join(f.read_text(encoding="utf-8") for f in (daten / "daten" / "kameras" / "kamera-4").rglob("klima.json"))
                ok("23.4" in alles, "Kamera: Sensorwerte des Geräts kommen trotzdem an")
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
        # Modulverwaltung: nichts steht auf „Fehler“, und nur Module, die ein ausgeschaltetes brauchen, sind abhängig aus
        zeile = next((z for z in text.splitlines() if " Module: " in z), "")
        stand = dict(re.findall(r"(\w+) \((\w+)\)", zeile))
        soll = {m for m in KERN if m not in aus and BRAUCHT[m] & set(aus)}
        ok(zeile and "fehler" not in stand.values() and {m for m, s in stand.items() if s == "abhaengig"} == soll,
           f"Modulverwaltung zeigt den richtigen Stand {stand}")
    except Exception as ex:                 # noqa: BLE001
        ok(False, f"Abbruch: {type(ex).__name__}: {ex}")
    finally:
        geraet.shutdown()
        proc.terminate()
        try:
            proc.wait(20)
        except subprocess.TimeoutExpired:
            proc.kill()
        log.close()
    return name, erg


def fall_kaputt():
    """Beschädigtes Kamera-Modul: FloraSpec läuft weiter, sagt es aber deutlich auf jeder Seite."""
    erg = []
    ok = lambda b, t: erg.append((bool(b), t))
    code, daten = (Path(tempfile.mkdtemp(prefix="floraspec-modul-kaputt-")) / n for n in ("code", "daten"))
    shutil.copytree(WURZEL, code, ignore=shutil.ignore_patterns(".git", "firmware", "docs", "daten", "__pycache__"))
    daten.mkdir()
    installiert = daten / "daten" / "module_installiert"
    modulquelle.bereitstellen(daten)
    (installiert / "telegram" / "Thumbs.db").write_bytes(b"x")     # legt Windows selbst an: darf nichts ausmachen
    with open(installiert / "kamera" / "foto.py", "ab") as f:
        f.write(b"# veraendert\n")
    port = freier_port()
    (daten / "config.json").write_text(json.dumps({"web_port": port, "kameras": [
        {"id": "kamera-1", "name": "Zelt", "kamera_url": "http://127.0.0.1:9", "benachrichtigen": False, "grow_laeuft": True,
         "pflanzen": [{"name": "A"}]}]}), encoding="utf-8")
    with open(daten / "ausgabe.txt", "w", encoding="utf-8") as log:
        proc = subprocess.Popen([sys.executable, str(code / "floraspec.py")], stdout=log, stderr=subprocess.STDOUT, env=dict(
            os.environ, PYTHONIOENCODING="utf-8", FLORASPEC_DATEN=str(daten), FLORASPEC_BILDER=str(daten / "bilder")))
        try:
            ok(warten(lambda: erreichbar(port) or proc.poll() is not None, 90) and proc.poll() is None, "startet trotzdem")
            b = Leser(f"https://127.0.0.1:{port}")
            b.post("/login", {"benutzer": "admin", "passwort": "admin"})
            b.post("/zugang-einrichten", {"benutzer": "tester", "passwort": PW, "passwort2": PW})
            for seite in ("/k/kamera-1/", "/system", "/kalender"):
                t = b.get(seite)[2].decode("utf-8", "replace")
                ok("🧩 Module ausgefallen: Kamera" in t or "🧩 Modules not working: Camera" in t, f"roter Hinweis auf {seite}")
            t = b.get("/module")[2].decode("utf-8", "replace")
            ok(not b.roh, f"Fehlertexte übersetzt {sorted(b.roh)[:4] or ''}")
            z = next((z for z in (daten / "ausgabe.txt").read_text(encoding="utf-8").splitlines() if " Module: " in z), "")
            ok("kamera (fehler)" in z and "telegram (" not in z, "nur kamera und was es braucht fällt aus, Thumbs.db stört nicht")
        except Exception as ex:             # noqa: BLE001
            ok(False, f"Abbruch: {type(ex).__name__}: {ex}")
        finally:
            proc.terminate()
            try:
                proc.wait(20)
            except subprocess.TimeoutExpired:
                proc.kill()
    return "kamera beschädigt", erg


def main():
    faelle = [[m] for m in (sys.argv[1:] or KERN)] + ([] if sys.argv[1:] else [list(KERN), []])
    fehler = 0
    with ThreadPoolExecutor(4) as pool:
        for name, erg in [*pool.map(fall, faelle), *([] if sys.argv[1:] else [fall_kaputt()])]:
            print(f"— {name} —")
            for gut, text in erg:
                print(("ok    " if gut else "FEHLER") + "  " + text, flush=True)
                fehler += not gut
    print("ALLES OK" if not fehler else f"{fehler} FEHLER")
    return 1 if fehler else 0


if __name__ == "__main__":
    sys.exit(main())
