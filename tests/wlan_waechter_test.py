#!/usr/bin/env python3
"""Modul WLAN-Wächter: Auswertung, Geräte, Meldungen, Rechte – gegen nachgebaute Sensoren (kein echtes Gerät nötig).

    python3 tests/wlan_waechter_test.py
"""
import json
import os
import shutil
import sys
import tempfile
import threading
import types
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

WURZEL = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(WURZEL))
D = Path(tempfile.mkdtemp(prefix="floraspec-waechter-"))
os.environ["FLORASPEC_DATEN"] = str(D)
os.environ["FLORASPEC_BILDER"] = str(D / "bilder")

import floraspec as fs  # noqa: E402

FEHLER = []


def ok(b, text):
    print(("ok    " if b else "FEHLER") + "  " + text)
    if not b:
        FEHLER.append(text)


SENSOREN = {}           # Adresse → {"mac", "live"}
PFADE = []


class Fake(BaseHTTPRequestHandler):
    def do_GET(self):
        PFADE.append((self.command, self.path))
        s = SENSOREN.get(self.headers["Host"])
        if s is None:
            return self.send_error(404)
        d = {"mac": s["mac"], "name": "wlanbewegung", "version": "0.4.0"} if self.path == "/api/status" else s["live"]
        roh = d if isinstance(d, bytes) else json.dumps(d).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(roh)))
        self.end_headers()
        self.wfile.write(roh)

    def do_POST(self):
        PFADE.append((self.command, self.path))
        self.send_error(405)

    def log_message(self, *a):
        pass


server = ThreadingHTTPServer(("127.0.0.1", 0), Fake)
threading.Thread(target=server.serve_forever, daemon=True).start()
echt = fs.steckdose_ip_im_lan
fs.LAN_PORT = server.server_port
fs.steckdose_ip_im_lan = lambda a: "127.0.0.1" if a.startswith("10.0.0.") else echt(a)
MELDUNGEN = []
fs.desktop_meldung = lambda *a, **k: None
fs.benachrichtigen_allgemein = lambda titel, text, art, workspace=None: MELDUNGEN.append((titel, text, art, workspace))

fs.DATEN.mkdir(parents=True)
(D / "config.json").write_text(json.dumps({"kameras": []}), encoding="utf-8")
fs.sprachen_laden()
fs.workspaces_umziehen()
fs.module_laden()
ok(fs.MODULE["wlan_waechter"]["status"] == "aus" and fs.MODULE["wlan_waechter"]["vertrauen"]["stufe"] == "offiziell",
   "mitgeliefert, gültig signiert und ab Werk AUS")
(D / "daten").mkdir(exist_ok=True)
z = fs.modul_zustand()
z["module"]["wlan_waechter"] = {"an": True}
fs.json_schreiben(fs.MODUL_ZUSTAND if hasattr(fs, "MODUL_ZUSTAND") else fs.DATEN / "module.json", z)
fs.module_laden()
e = fs.MODULE["wlan_waechter"]
ok(e["status"] == "an", f"eingeschaltet ({e['fehler']})")
k = e["kontext"]
w = next(f for n, f in k._neu["aufgaben"]).__self__
ws = fs.workspace_anlegen("Zelt", "zelt")
ws2 = fs.workspace_anlegen("Keller", "raum")


def post(pfad, **form):
    r = fs.route_finden("POST", f"/m/wlan_waechter{pfad}")
    return r["fn"](types.SimpleNamespace(form=form, query={}, workspace=None))


def fehlgeschlagen(antwort):
    return isinstance(antwort, str) and "--gefahr);padding" in antwort


def live(zelt="aus", bewegung=False, ereignisse=0, wert=5.0):
    return {"bewegung": bewegung, "wert": wert, "rssi": -60, "ereignisse": ereignisse,
            "zelt": {"zustand": zelt, "offen": zelt == "offen", "seitWechsel": 5}}


SENSOREN["10.0.0.1"] = {"mac": "AA:00:00:00:00:01", "live": live("zu")}
SENSOREN["10.0.0.2"] = {"mac": "AA:00:00:00:00:02", "live": live()}
SENSOREN["10.0.0.9"] = {"mac": "AA:00:00:00:00:09", "live": {"x": 1}}

# ---------------------------------------------------------------- Anlegen
for adresse, text in (("8.8.8.8", "Internet-Adresse"), ("127.0.0.1", "dieser Rechner"), ("a b/../", "Unsinn"), ("10.0.0.9", "fremdes Gerät"),
                      ("10.0.0.77", "niemand da"), ("10.0.0.1:22", "anderer Port"), ("x@10.0.0.1", "Anmeldedaten in der Adresse")):
    ok(fehlgeschlagen(post("/neu", adresse=adresse, workspace=ws)) and not k.geraete(), f"abgelehnt: {text}")
post("/neu", adresse="http://10.0.0.1/", name="<b>Tür</b>", workspace=ws)
post("/neu", adresse="10.0.0.2", name="Keller", workspace=ws2)
zelt, raum = k.geraete()
ok(zelt["einstellungen"]["art"] == "zelt" and raum["einstellungen"]["art"] == "raum", "Aufgabe wird am Sensor erkannt")
ok(not zelt["einstellungen"]["scharf"] and zelt["workspace"] == ws, "neu = unscharf, am Workspace")
ok(fehlgeschlagen(post("/neu", adresse="10.0.0.1", workspace=ws)), "derselbe Sensor zweimal: abgelehnt")
ok(fehlgeschlagen(post("/neu", adresse="10.0.0.2", workspace="ws-99")), "unbekannter Workspace abgelehnt")
try:
    fs.workspace_loeschen(ws)
    ok(False, "Workspace mit Sensor nicht löschbar")
except ValueError:
    ok(True, "Workspace mit Sensor nicht löschbar")

# ---------------------------------------------------------------- Auswertung
T0 = datetime(2026, 12, 1, 12, 0).timestamp()


def runde(g, t, **l):
    g = next(x for x in k.geraete() if x["id"] == g["id"])
    if l:
        SENSOREN[g["einstellungen"]["adresse"]]["live"] = live(**l)
    w.abfragen(g, T0 + t)
    return w.zustand(g["id"])


texte = lambda wid: [x["text"] for x in fs.zeitleiste(wid, modul="wlan_waechter")]
s = runde(zelt, 0)
ok(s.offen is False and not texte(ws) and not MELDUNGEN, "Stand beim Start ist kein Ereignis")
w.geraete = k.geraete()
ok(w.zelt_offen(ws) is False and w.zelt_offen(ws2) is None, "Auskunft für andere Module")
runde(zelt, 10, zelt="offen")
ok(texte(ws) == ["<b>Tür</b>: Zelt geöffnet"] and not MELDUNGEN, "unscharf: Zeitleiste ja, Meldung nein")
ok(fs.messwert_aktuell(ws, "m_wlan_waechter_offen")["wert"] == 1, "Messwert „offen“ gespeichert")
runde(zelt, 20, zelt="zu")
post("/scharf", id=zelt["id"], an="1")
runde(zelt, 30, zelt="offen")
runde(zelt, 32)
ok(len(MELDUNGEN) == 1 and MELDUNGEN[0][2:] == ("modul", ws), "scharf: genau eine Meldung, mit Workspace")
runde(zelt, 40, zelt="zu")
runde(zelt, 50, zelt="offen")
ok(len(MELDUNGEN) == 1, "Pause zwischen Meldungen gilt")
runde(zelt, 60, zelt="lernt")
ok(w.zelt_offen(ws) is None and len(MELDUNGEN) == 1, "lernt/unklar: keine Aussage")
runde(zelt, 70, zelt="zu", bewegung=True, ereignisse=50)
ok(len(MELDUNGEN) == 1 and not any("Bewegung" in t for t in texte(ws)), "Ventilator im Zelt zählt nicht als Bewegung")
regeln = dict(von="22:00", bis="06:00", pause_min="0", offen_min="10", weg_min="5", weg_melden="1")
post("/regeln", zeitplan="1", **regeln)
runde(zelt, 80, zelt="offen")
ok(len(MELDUNGEN) == 1, "außerhalb des Zeitplans keine Meldung")
runde(zelt, 80 + 601)
runde(zelt, 80 + 700)
ok(len(MELDUNGEN) == 2 and "offen" in MELDUNGEN[1][1], "Erinnerung „steht lange offen“ genau einmal")
for falsch in (dict(regeln, von="25:00"), dict(regeln, weg_min="0"), dict(regeln, pause_min="99999"), dict(regeln, pause_min="²")):
    ok(fehlgeschlagen(post("/regeln", **falsch)), "ungültige Regel abgelehnt")
post("/regeln", **regeln)

MELDUNGEN.clear()
post("/scharf", id=raum["id"], an="1")
runde(raum, 0, ereignisse=3)
ok(not MELDUNGEN, "Raum ruhig")
runde(raum, 2, ereignisse=4)
ok(len(MELDUNGEN) == 1, "kurze Bewegung zwischen zwei Abfragen geht nicht verloren")
runde(raum, 4, ereignisse=4, bewegung=True)
ok(len(MELDUNGEN) == 1, "dieselbe Bewegung meldet nur einmal")
runde(raum, 70, ereignisse=4, wert=12.0)
runde(raum, 130, ereignisse=4)
ok(fs.messwert_aktuell(ws2, "m_wlan_waechter_bewegung")["wert"] == 12.0, "Bewegungsstärke je Minute gespeichert")
for kaputt in (b"kein json", b"[1,2]", {"bewegung": "ja", "wert": "viel", "ereignisse": None, "zelt": [1]}, {"bewegung": False, "wert": 1e99}):
    SENSOREN["10.0.0.2"]["live"] = kaputt
    runde(raum, 140)
ok(len(MELDUNGEN) == 1, "unsinnige Antworten: kein Absturz, kein Fehlalarm")

# ---------------------------------------------------------------- Dauerbewegung, Scharfstellen, Speicher voll, Uhr
MELDUNGEN.clear()
post("/scharf", id=raum["id"], an="0")
for t in range(150, 160, 2):
    runde(raum, t, bewegung=True, ereignisse=5)
post("/scharf", id=raum["id"], an="1")
runde(raum, 160, bewegung=True, ereignisse=5)
runde(raum, 200, bewegung=True, ereignisse=5)
ok(not MELDUNGEN, "nach dem Scharfstellen eine Minute Zeit zum Rausgehen")
runde(raum, 222, bewegung=True, ereignisse=5)
runde(raum, 224, bewegung=True, ereignisse=5)
ok(len(MELDUNGEN) == 1, "Dauerbewegung, die unscharf begann, wird gemeldet – einmal")
runde(raum, 226, ereignisse=5)
echt_db, fs._mit_db = fs._mit_db, lambda *a: (_ for _ in ()).throw(fs.sqlite3.OperationalError("disk is full"))
runde(raum, 300, bewegung=True, ereignisse=6)
fs._mit_db = echt_db
ok(len(MELDUNGEN) == 2, "Speicher voll: Bewegung wird trotzdem gemeldet")
runde(raum, 302, ereignisse=6)
runde(raum, 302 - 86400, bewegung=True, ereignisse=7)
ok(len(MELDUNGEN) == 3, "Uhr springt zurück: Meldung kommt trotzdem")
runde(raum, 190, ereignisse=7)

# ---------------------------------------------------------------- bösartiger Sensor
MELDUNGEN.clear()
post("/scharf", id=zelt["id"], an="0")
for i in range(150):
    SENSOREN["10.0.0.1"]["live"] = dict(live(), zelt={"zustand": "offen" if i % 2 else "zu", "seitWechsel": 99999999})
    runde(zelt, 2000 + 2 * i)
ok(not MELDUNGEN and len(texte(ws)) <= 45, f"flatternder Sensor flutet weder Meldungen ({len(MELDUNGEN)}) noch Zeitleiste ({len(texte(ws))})")
post("/scharf", id=zelt["id"], an="1")
SENSOREN["10.0.0.1"]["live"] = b'{"a":' + b"[" * 60000
runde(zelt, 2400)
runde(zelt, 2400 + 301)
ok(w.zustand(zelt["id"]).online is False and len(MELDUNGEN) == 1, "tief verschachtelte Antwort zählt als Ausfall")
ok(fehlgeschlagen(post("/neu", adresse="10.0.0.1")), "… und wird beim Anlegen sauber abgelehnt")
SENSOREN["10.0.0.1"]["live"] = live("zu")

# ---------------------------------------------------------------- Ausfall, anderer Sensor
MELDUNGEN.clear()
del SENSOREN["10.0.0.2"]
runde(raum, 200)
ok(w.zustand(raum["id"]).online is True, "ein Aussetzer ist noch kein Ausfall")
runde(raum, 200 + 301)
runde(raum, 200 + 400)
ok(w.zustand(raum["id"]).online is False and len(MELDUNGEN) == 1, "Ausfall nach 5 min genau einmal gemeldet")
SENSOREN["10.0.0.2"] = {"mac": "AA:00:00:00:00:77", "live": live(bewegung=True, ereignisse=9)}
runde(raum, 700)
ok(w.zustand(raum["id"]).fremd and len(MELDUNGEN) == 1, "anderer Sensor unter der Adresse: erkannt, seine Werte zählen nicht")
SENSOREN["10.0.0.2"] = {"mac": "AA:00:00:00:00:02", "live": live()}
runde(raum, 710)
ok(w.zustand(raum["id"]).online is True and "Keller antwortet wieder" in texte(ws2), "wieder da")

# ---------------------------------------------------------------- Anzeige und Rechte
h = fs.seite_workspace(ws)
ok("&lt;b&gt;Tür" in h and "<b>Tür</b>" not in h, "Namen werden maskiert")
ok(not fs.MODULE["wlan_waechter"]["fehler"] and len(k._neu["faq"]) == 4, "FAQ da")
ok(fs.karten_daten()[0]["ampeln"][1]["stufe"] == "gruen", "Karte der einfachen Ansicht")
ROLLE = {"id": "r1", "name": "Keller", "rechte": ["kameras", "m_wlan_waechter_schalten"], "workspaces": [ws2]}
roh = fs.lade_gesamt()
roh["rollen"] = [ROLLE]
roh["konten"] = [{"id": "k2", "benutzer": "x", "rolle": "r1", "name": "X"}]
fs.speichere_gesamt(roh)
konto = next(x for x in fs.lade_konten() if x["id"] == "k2")
marke = fs._konto.set(konto)
try:
    ok([g["id"] for g in k.geraete()] == [raum["id"]] and [x["id"] for x in k.workspaces()] == [ws2], "Rolle sieht nur ihren Workspace")
    ok(fehlgeschlagen(post("/scharf", id=zelt["id"], an="0")), "fremder Sensor lässt sich nicht unscharf stellen")
    ok(not fs.darf_pfad("POST", "/m/wlan_waechter/neu") and not fs.darf_pfad("POST", "/m/wlan_waechter/regeln") and fs.darf_pfad("POST", "/m/wlan_waechter/scharf"), "begrenzte Rolle: schalten ja, verwalten nein")
    ok(zelt["id"] not in json.dumps(fs.route_finden("GET", "/m/wlan_waechter/stand.json")["fn"](None)), "Live-Stand ohne fremde Sensoren")
    ok(not fs.lade_workspace(ws) and not fs.messreihen(ws) and not fs.zeitleiste(ws), "fremder Workspace: nichts lesbar")
finally:
    fs._konto.reset(marke)
ok(next(g for g in k.geraete() if g["id"] == zelt["id"])["einstellungen"]["scharf"], "Zelt-Sensor ist noch scharf")
ok(all(m == "GET" for m, _ in PFADE), "am Sensor wird nur gelesen")
post("/loeschen", id=zelt["id"])
ok(len(k.geraete()) == 1, "Sensor entfernt")

server.shutdown()
shutil.rmtree(D, ignore_errors=True)
print("ALLES OK" if not FEHLER else f"{len(FEHLER)} FEHLER: " + "; ".join(FEHLER))
sys.exit(1 if FEHLER else 0)
