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

import modulquelle  # noqa: E402
if not modulquelle.da("wlan_waechter"):        # geparkt und nur lokal beim Entwickler (tests/modulquelle.py)
    print("(Modul wlan_waechter nicht da – übersprungen)")
    sys.exit(0)
modulquelle.bereitstellen(os.environ["FLORASPEC_DATEN"])
import floraspec as fs  # noqa: E402

FEHLER = []


def ok(b, text):
    print(("ok    " if b else "FEHLER") + "  " + text)
    if not b:
        FEHLER.append(text)


SENSOREN = {}           # Adresse → {"mac", "live", "version", "chip", "passwort", "einst"}
PFADE = []
GESENDET = []           # (Adresse, Pfad, Kopfzeilen, Rumpf) der POST-Anfragen an Sensoren


class Fake(BaseHTTPRequestHandler):
    def do_GET(self):
        PFADE.append((self.command, self.path))
        s = SENSOREN.get(self.headers["Host"])
        if s is None:
            return self.send_error(404)
        d = s["live"]
        if self.path == "/api/status":
            d = {"mac": s["mac"], "name": "wlanbewegung", "version": s.get("version", "0.4.0"), "passwort": bool(s.get("passwort"))}
            d.update({"chip": s["chip"]} if s.get("chip") else {})
        elif self.path == "/api/einstellungen":
            if s.get("passwort") and self.headers["X-Passwort"] != s["passwort"]:
                return self.send_error(401)
            d = {"empf": 7, "nachlauf": 10, "zeltMin": 3, "led": True}
        roh = d if isinstance(d, bytes) else json.dumps(d).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(roh)))
        self.end_headers()
        self.wfile.write(roh)

    def do_POST(self):
        rumpf = self.rfile.read(int(self.headers["Content-Length"]))
        GESENDET.append((self.headers["Host"], self.path, dict(self.headers), rumpf))
        s = SENSOREN[self.headers["Host"]]
        if s.get("stumm"):                      # Verbindung reißt ab
            return
        falsch = s.get("passwort") and self.headers["X-Passwort"] != s["passwort"]
        status = 401 if falsch else 400 if s.get("stur") else 200
        if status == 200 and self.path == "/api/update":
            s["version"] = s["nach_update"]
        roh = json.dumps({"ok": True} if status == 200 else {"fehler": "<b>nein</b>"}).encode()
        self.send_response(status)
        self.send_header("Content-Length", str(len(roh)))
        self.end_headers()
        self.wfile.write(roh)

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

fs.DATEN.mkdir(parents=True, exist_ok=True)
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
ok(not fs.MODULE["wlan_waechter"]["fehler"] and len(k._neu["faq"]) == 7 and len(k._neu["anleitungen"]) == 3, "FAQ und Anleitungen da")
ok(fs.karten_daten()[0]["ampeln"][1]["stufe"] == "gruen", "Karte der einfachen Ansicht")
ROLLE = {"id": "r1", "name": "Keller", "rechte": ["kameras", "m_wlan_waechter_schalten"], "workspaces": [ws2]}
roh = fs.lade_gesamt()
roh["rollen"] = [ROLLE]
roh["konten"] = [{"id": "k1", "benutzer": "c", "rolle": "chef", "name": "C"}, {"id": "k2", "benutzer": "x", "rolle": "r1", "name": "X"}]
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
ok(not GESENDET, "die laufende Überwachung liest nur")

# ---------------------------------------------------------------- Einrichten: anlernen, kalibrieren, Passwort
def holen(pfad, **query):
    return fs.route_finden("GET", f"/m/wlan_waechter{pfad}")["fn"](types.SimpleNamespace(form={}, query=query, workspace=None))


def post(pfad, **form):     # noqa: F811 – wie oben, mit .wert() und .ip wie die echte Anfrage
    a = types.SimpleNamespace(form=form, query={}, workspace=None, ip="127.0.0.1", wert=lambda x: str(form.get(x, "")).strip())
    return fs.route_finden("POST", f"/m/wlan_waechter{pfad}")["fn"](a)


letzte = lambda: (GESENDET[-1][1], dict(fs.urllib.parse.parse_qsl(GESENDET[-1][3].decode())))
zid, rid = zelt["id"], raum["id"]
chef = fs._konto.set(next(x for x in fs.lade_konten() if x["id"] == "k1"))       # der Rechte-Filter zeigt Formulare nur mit Konto
SENSOREN["10.0.0.1"]["live"] = live("zu")
h = holen("/sensor", id=zid)
ok("Zelt ist jetzt ZU" in h and 'name="empf"' not in h and "&lt;b&gt;Tür" in h and "<b>Tür</b>" not in h, "Seite Zelt: anlernen, keine Empfindlichkeit, Name maskiert")
h = holen("/sensor", id=rid)
ok("Kalibrieren starten" in h and 'name="empf" min="1" max="10" value="7"' in h and "jetzt ZU" not in h, "Seite Raum: kalibrieren, Werte vom Sensor")
ok("gibt es nicht" in holen("/sensor", id="x"), "unbekannter Sensor: Meldung")
post("/lernen", id=zid, was="zu")
ok(letzte() == ("/api/zelt/anlernen", {"art": "zu", "sekunden": "10"}) and GESENDET[-1][2].get("X-FloraSpec") == "1", "„zu“ anlernen geht an den Sensor")
n = len(GESENDET)
ok(fehlgeschlagen(post("/lernen", id=zid, was="quatsch")) and len(GESENDET) == n, "unbekanntes Anlernen abgelehnt")
w.zustand(rid).version = "0.4.0"
ok(fehlgeschlagen(post("/kalibrieren", id=rid)) and len(GESENDET) == n, "alte Firmware: erst aktualisieren")
w.zustand(rid).version = "waechter-1"
post("/kalibrieren", id=rid)
ok(letzte() == ("/api/kalibrieren", {"sekunden": "20", "warten": "20"}), "Kalibrieren mit Zeit zum Rausgehen")
post("/einstellen", id=rid, empf="3", nachlauf="15", led="1")
ok(letzte()[1] == {"empf": "3", "nachlauf": "15", "led": "1", "schwelleFest": "0"}, "Feineinstellung Raum")
n = len(GESENDET)
for falsch in ({"empf": "11", "nachlauf": "5"}, {"empf": "5", "nachlauf": "0"}, {"empf": "²", "nachlauf": "5"}, {}):
    ok(fehlgeschlagen(post("/einstellen", id=rid, **falsch)), "ungültige Feineinstellung abgelehnt")
ok(len(GESENDET) == n, "… und nichts gesendet")
post("/einstellen", id=zid, zeltMin="5")
ok(letzte()[1] == {"zeltMin": "5", "led": "0"}, "Feineinstellung Zelt")
SENSOREN["10.0.0.1"]["live"] = dict(live("lernt"), zelt={"zustand": "lernt", "zu": -64, "auf": -58, "pegel": -60, "lern": 40})
SENSOREN["10.0.0.2"]["live"] = dict(live(), zustand="zuwenig", kalib=30)
ok(holen("/live.json", id=rid)["misst"], "Funkaussetzer beim Kalibrieren gilt nicht als fertig")
d = holen("/live.json", id=zid)
ok(d["misst"] and d["prozent"] == 40 and d["guete"].startswith("✅"), "Live-Anzeige beim Anlernen")
SENSOREN["10.0.0.1"]["live"] = dict(live(), zelt={"zustand": "zu", "zu": -64, "auf": -63})
ok(holen("/live.json", id=zid)["guete"].startswith("❌"), "zu kleiner Unterschied wird gesagt")
SENSOREN["10.0.0.1"]["live"] = {"bewegung": 1, "wert": "x", "verlauf": ["<script>", None, 1e99], "zelt": 5, "kalib": [1]}
ok(json.dumps(holen("/live.json", id=zid)).count("script") == 0, "Live-Anzeige: unsinnige Werte werden zu 0")
SENSOREN["10.0.0.1"].update(live=live("zu"), stur=True)
h = post("/lernen", id=zid, was="zu")
ok(fehlgeschlagen(h) and "&lt;b&gt;nein" in h and "<b>nein</b>" not in h, "Ablehnung des Sensors wird maskiert gezeigt")
del SENSOREN["10.0.0.1"]["stur"]

SENSOREN["10.0.0.1"]["passwort"] = "geheim123"
ok("verlangt ein Passwort" in holen("/sensor", id=zid), "Passwort nötig: Hinweis")
ok(fehlgeschlagen(post("/lernen", id=zid, was="zu")), "ohne Passwort abgelehnt")
post("/aendern", id=zid, name="Tür", adresse="10.0.0.1", art="zelt", workspace=ws, passwort="geheim123")
gespeichert = next(g for g in k.geraete() if g["id"] == zid)["einstellungen"]["passwort"]
ok("geheim123" not in gespeichert and "geheim123" not in (D / "config.json").read_text(), "Passwort liegt nur verschlüsselt")
post("/lernen", id=zid, was="auf")
ok(letzte()[1]["art"] == "auf" and GESENDET[-1][2].get("X-Passwort") == "geheim123", "mit Passwort geht es")
SENSOREN["10.0.0.1"]["mac"] = "AA:00:00:00:00:66"
n = len(GESENDET)
ok(fehlgeschlagen(post("/lernen", id=zid, was="zu")) and len(GESENDET) == n, "anderer Sensor unter der Adresse bekommt weder Befehl noch Passwort")
SENSOREN["10.0.0.1"]["mac"] = "AA:00:00:00:00:01"
post("/aendern", id=zid, name="Tür", adresse="10.0.0.1", art="raum", workspace=ws)
ok(letzte() == ("/api/einstellungen", {"zeltAn": "0"}), "Aufgabe ändern stellt auch den Sensor um")
post("/aendern", id=zid, name="Tür", adresse="10.0.0.1", art="zelt", workspace=ws)

# ---------------------------------------------------------------- Firmware
def update_warten(gid):
    for _ in range(100):
        if not w.updates[gid]["laeuft"]:
            return w.updates[gid]
        threading.Event().wait(0.1)


ordner = k.ordner / "firmware"
for chip in ("esp32", "esp32s3"):
    fw, bild = json.loads((ordner / chip / "firmware.json").read_text()), (ordner / chip / "firmware.bin").read_bytes()
    ok(fs.hashlib.sha256(bild).hexdigest() == fw["sha256"] and bild.count(f"FLORASPEC-FW|waechter|{chip}|{fw['nr']}|".encode()) == 1, f"mitgelieferte Firmware {chip}: Prüfsumme und Kennung")
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    quelle = (modulquelle.GEPARKT / "firmware/FloraSpecWaechter/src/signatur_schluessel.h").read_text()
    pem = "".join(z.split('"')[1].replace("\\n", "\n") for z in quelle.splitlines() if z.strip().startswith('"') and ("KEY" in z or z.strip().endswith(('\\n"',))))
    serialization.load_pem_public_key(pem.encode()).verify(bytes.fromhex(fw["signatur"]), bild, ec.ECDSA(hashes.SHA256()))
    ok(True, f"mitgelieferte Firmware {chip}: Signatur gültig")
n = len(GESENDET)
ok(fehlgeschlagen(post("/firmware", id=zid)) and len(GESENDET) == n, "Vorab-Firmware ohne Chip-Angabe: kein Update aufs Geratewohl")
SENSOREN["10.0.0.1"].update(version=fw["version"], chip="esp32")
ok(fehlgeschlagen(post("/firmware", id=zid)) and len(GESENDET) == n, "schon aktuell: kein Update")
SENSOREN["10.0.0.1"].update(version="waechter-0", nach_update=fw["version"])
post("/firmware", id=zid)
z = update_warten(zid)
bild = (ordner / "esp32/firmware.bin").read_bytes()
ok(z.get("ergebnis") and bild in GESENDET[-1][3] and GESENDET[-1][2].get("X-FloraSpec-Signatur") == json.loads((ordner / "esp32/firmware.json").read_text())["signatur"], "Update: richtige Datei mit Signatur, neue Version bestätigt")
SENSOREN["10.0.0.1"].update(version="waechter-0", stur=True)
post("/firmware", id=zid)
ok("abgelehnt" in update_warten(zid)["fehler"], "abgelehntes Update wird gemeldet")
del SENSOREN["10.0.0.1"]["stur"]
SENSOREN["10.0.0.1"]["stumm"] = True
for dbm, hinweis in ((-50, False), (-81, True)):
    w.zustand(zid).rssi = float(dbm)
    post("/firmware", id=zid)
    ok(("-81 dBm" in update_warten(zid)["fehler"]) == hinweis, f"Update reißt ab bei {dbm} dBm: Hinweis auf schwaches WLAN {'ja' if hinweis else 'nein'}")
del SENSOREN["10.0.0.1"]["stumm"]

# ---------------------------------------------------------------- per USB einrichten (nachgebautes esptool)
BEFEHLE, STECKT = [], {"chip": "ESP32-D0WD-V3 (revision v3.1)", "mac": "AA:BB:CC:DD:EE:01"}


def esptool(argumente, timeout=0, fortschritt=None):
    BEFEHLE.append(argumente)
    if "write_flash" in argumente:
        STECKT["konfig"] = Path(argumente[-1]).read_bytes()
        fortschritt("Writing at 0x1000... (50 %)", 50.0)
    return [f"Chip is {STECKT['chip']}", "Detected flash size: 4MB", f"MAC: {STECKT['mac']}"]


def bestaetigen(ip, pw):
    if pw != "richtig":
        raise ValueError("falsch")


fs.esptool_lauf, fs.esptool_befehl, fs.login_bestaetigen = esptool, lambda: ["esptool"], bestaetigen
fs.usb_geraete = lambda: [{"port": "/dev/ttyUSB9", "art": "CH340", "produkt": "<i>x", "zugriff": True}]
roh = fs.lade_gesamt()
roh["wlan"] = {"ssid": "Testnetz", "passwort": "wlan-geheim"}
fs.speichere_gesamt(roh)
ein = sys.modules["floraspec_modul_wlan_waechter.einstellen"]
ein.USB_WARTEN_S = 0
ok("&lt;i&gt;x" in holen("/usb") and "wlan-geheim" not in holen("/usb"), "USB-Seite: Geräte maskiert, kein WLAN-Passwort")
gut = dict(port="/dev/ttyUSB9", mac="aa:bb:cc:dd:ee:01", name="Neu", art="raum", workspace=ws2, bestaetigt="1", login_passwort="richtig")
ok(fehlgeschlagen(post("/usb/starten", **gut)), "ohne Prüfung wird nichts bespielt")
ok(fehlgeschlagen(post("/usb/pruefen", port="/dev/sda")), "fremder Anschluss abgelehnt")
for chip in ("ESP32-C3 (QFN32)", "ESP32-S2", "ESP32-C6"):
    STECKT["chip"] = chip
    post("/usb/pruefen", port="/dev/ttyUSB9")
    ok(chip.split()[0] in holen("/usb") and 'name="bestaetigt"' not in holen("/usb") and fehlgeschlagen(post("/usb/starten", **gut)), f"{chip.split()[0]} passt nicht")
STECKT["chip"] = "ESP32-D0WD-V3 (revision v3.1)"
post("/usb/pruefen", port="/dev/ttyUSB9")
for fehlt in ("bestaetigt", "login_passwort", "mac"):
    ok(fehlgeschlagen(post("/usb/starten", **{**gut, fehlt: ""})), f"ohne {fehlt} wird nichts bespielt")
ok(not any("erase_flash" in b for b in BEFEHLE), "bis hierher nichts gelöscht")
post("/usb/starten", **gut)
for _ in range(100):
    if not k.usb.stand()["laeuft"]:
        break
    threading.Event().wait(0.1)
z = k.usb.stand()
neu = next((g for g in k.geraete() if g["einstellungen"]["mac"] == "aa:bb:cc:dd:ee:01"), None)
ok(z["ergebnis"] and not z["fehler"] and neu and neu["workspace"] == ws2 and neu["einstellungen"]["art"] == "raum", f"bespielt und eingetragen {z['fehler']}")
pw = k.geheim_lesen(neu["einstellungen"]["passwort"])
b = STECKT["konfig"]
ok(b.startswith(b"PLNT") and b"floraspec-waechter-ee01" in b and b"Testnetz" in b and b"wlan-geheim" in b and pw.encode() in b and len(pw) >= 12, "Konfiguration: Name, WLAN, eigenes Passwort")
ok(int.from_bytes(b[-4:], "little") == fs.zlib.crc32(b[:-4]), "Konfiguration: Prüfsumme")
ok([a for a in BEFEHLE[-1] if str(a).endswith("firmware.bin")] == [str(ordner / "esp32/firmware.bin")], "richtige Firmware für den Chip")
ok("wlan-geheim" not in holen("/usb") and pw not in json.dumps(z), "Passwörter stehen nicht auf der Seite")
try:
    fs.ModulKontext({**e, "vertrauen": {"stufe": "fremd"}}).usb
    ok(False, "fremdes Modul darf nicht an USB")
except PermissionError:
    ok(True, "fremdes Modul darf nicht an USB")
marke = fs._konto.set(next(x for x in fs.lade_konten() if x["id"] == "k2"))
try:
    ok(not fs.darf_pfad("GET", "/m/wlan_waechter/usb") and not fs.darf_pfad("POST", "/m/wlan_waechter/usb/starten"), "USB nur mit Recht „system“")
    n = len(GESENDET)
    ok(fehlgeschlagen(post("/lernen", id=zid, was="zu")) and len(GESENDET) == n and holen("/live.json", id=zid).get("fehler"), "Sensor eines fremden Workspace: kein Anlernen, keine Live-Werte")
finally:
    fs._konto.reset(marke)
post("/loeschen", id=neu["id"])
post("/loeschen", id=zelt["id"])
ok(len(k.geraete()) == 1, "Sensor entfernt")

server.shutdown()
shutil.rmtree(D, ignore_errors=True)
print("ALLES OK" if not FEHLER else f"{len(FEHLER)} FEHLER: " + "; ".join(FEHLER))
sys.exit(1 if FEHLER else 0)
