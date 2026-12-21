#!/usr/bin/env python3
"""Seit 1.13 bringt FloraSpec nur noch das Grundprogramm + Demo-Modul mit; alles andere kommt aus dem Modul-Katalog.

Prüft mit einem lokalen, offiziell signierten Katalog (file://):
  A) neue Installation: nur das Demo-Modul, keine Umzug-Karte
  B) Einrichtungs-Assistent installiert gewählte Pakete aus dem Katalog (mit Passwort, samt Abhängigkeiten, ein Neustart)
  C) Katalog: einzelnes Modul installieren, Abhängigkeit schon da
  D) Update einer alten Installation ohne Git (wie Windows): Reste im Programmordner werden übernommen, der Rest steht
     auf der Karte „aus dem Katalog nachholen“; ein Klick installiert, was im Katalog steht; was fehlt, bleibt auf der Karte

Braucht den offiziellen Modul-Schlüssel (sonst übersprungen) und das Katalog-Repo (tests/modulquelle.py). ~1–2 Min.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HIER = Path(__file__).resolve().parent
WURZEL = HIER.parent
sys.path.insert(0, str(HIER))
from systemtest import Browser, erreichbar, freier_port, warten  # noqa: E402
import modulquelle  # noqa: E402

OFFIZIELL_PEM = Path(os.environ.get("FLORASPEC_MODUL_SIGNATUR") or
                     Path.home() / "Schreibtisch/Projekte/Meine Infos/backup schlüssel global/planty/modul-signatur.pem")
PW = "Katalog-Test #1"
NEUSTART = 'location.href="'
NICHT_IM_KATALOG = "verbund"        # fehlt absichtlich im Test-Katalog
WW = modulquelle.da("wlan_waechter")  # geparkt, nur lokal beim Entwickler
fehler = 0


def ok(bed, text):
    global fehler
    fehler += not bed
    print(("ok      " if bed else "FEHLER  ") + text)
    return bed


if not OFFIZIELL_PEM.exists():
    print("(offizieller Modul-Schlüssel fehlt – Katalog-Test übersprungen)")
    sys.exit(0)

# ------------------------------------------------------------------ Katalog bauen
KATALOG = Path(tempfile.mkdtemp(prefix="floraspec-katalogtest-"))
IDS = [m for m in modulquelle.module_ids() if m != NICHT_IM_KATALOG]
for mid in IDS:
    subprocess.run([sys.executable, str(WURZEL / "werkzeuge" / "modul_packen.py"), str(modulquelle.ordner(mid))],
                   cwd=KATALOG, check=True, capture_output=True)
subprocess.run([sys.executable, str(WURZEL / "werkzeuge" / "katalog_bauen.py"), *map(str, sorted(KATALOG.glob("*.fsmod"))),
                "-o", str(KATALOG / "katalog.json")], check=True, capture_output=True)
k = json.loads(json.loads((KATALOG / "katalog.json").read_text(encoding="utf-8"))["katalog"])
ok(len(k["module"]) == len(IDS) and next(m for m in k["module"] if m["id"] == "brand")["braucht"] == {"kamera": ">=1.0"},
   f"Test-Katalog gebaut ({len(IDS)} Module, mit „braucht“)")


def config(daten, port, **mehr):
    (daten / "config.json").write_text(json.dumps(dict({"web_port": port, "kameras": []}, **mehr)), encoding="utf-8")


class Lauf:
    def __init__(self, name, code=WURZEL, vorbereiten=config):
        self.daten = Path(tempfile.mkdtemp(prefix=f"floraspec-katalogtest-{name}-"))
        self.port = freier_port()
        vorbereiten(self.daten, self.port)
        self.ausgabe = self.daten / "ausgabe.txt"
        self.log = open(self.ausgabe, "w", encoding="utf-8")
        self.umgebung = dict(os.environ, PYTHONIOENCODING="utf-8", LC_ALL="de_DE.UTF-8", FLORASPEC_DATEN=str(self.daten),
                             FLORASPEC_BILDER=str(self.daten / "bilder"),
                             FLORASPEC_MODUL_KATALOG=(KATALOG / "katalog.json").as_uri())
        self.code = code
        self.proc = subprocess.Popen([sys.executable, str(code / "floraspec.py")], stdout=self.log, stderr=subprocess.STDOUT,
                                     env=self.umgebung)
        self.installiert = self.daten / "daten" / "module_installiert"

    def starts(self):
        return self.ausgabe.read_text(encoding="utf-8", errors="replace").count("Weboberfläche:")

    def bereit(self):
        return warten(lambda: erreichbar(self.port) or self.proc.poll() is not None, 90) and self.proc.poll() is None

    def neustart_abwarten(self, vorher):
        return warten(lambda: self.starts() > vorher and erreichbar(self.port), 90, 0.5)

    def browser(self):
        b = Browser(f"https://127.0.0.1:{self.port}")
        b.post("/login", {"benutzer": "admin", "passwort": "admin"})
        b.post("/zugang-einrichten", {"benutzer": "chef", "passwort": PW, "passwort2": PW})
        return b

    def zustand(self):
        return json.loads((self.daten / "daten" / "module.json").read_text(encoding="utf-8"))

    def ende(self):
        self.proc.terminate()
        try:
            self.proc.wait(20)
        except subprocess.TimeoutExpired:
            self.proc.kill()
        self.log.close()

    def protokoll(self):
        return self.ausgabe.read_text(encoding="utf-8", errors="replace")[-1500:]


# ------------------------------------------------------------------ A–C: neue Installation
print("— A) neue Installation —")
lauf = Lauf("neu", vorbereiten=config)        # config.json nur mit Port: noch keine Konten = neue Installation
try:
    ok(lauf.bereit(), "startet")
    b = lauf.browser()
    t = b.get("/module")[2].decode("utf-8", "replace")
    ok("Demo-Galerie" in t and "Kamera-Extras" not in t and 'name="modul" value="kamera"' not in t,
       "Seite Module: nur das Demo-Modul ist installiert")
    ok(not lauf.installiert.exists() or not any(lauf.installiert.iterdir()), "nichts in module_installiert")
    ok(lauf.zustand().get("umzug", {}).get("fehlend") == [] and 'action="/module/umzug"' not in b.get("/")[2].decode("utf-8", "replace"),
       "neue Installation: kein Umzug, keine Karte")

    print("— B) Assistent installiert aus dem Katalog —")
    t = b.get("/assistent")[2].decode("utf-8", "replace")
    ok('" checked' not in t and "kommt aus dem Modul-Katalog" in t and 'name="login_passwort"' in t,
       "Assistent: nichts gewählt, Pakete kommen aus dem Katalog, Passwortfeld")
    b.post("/module/katalog", {})                       # Katalog bekannt → Assistent nennt die Module
    t = b.get("/assistent")[2].decode("utf-8", "replace")
    ok("⬇" in t and "Rauch" in t, "mit geladenem Katalog nennt der Assistent die Module (⬇)")
    t = b.post("/assistent", {"aktion": "fertig", "paket": ["anzeige", "sicherheit"], "login_passwort": "falsch"})[2].decode("utf-8", "replace")
    ok(not (lauf.installiert / "display").exists() and "Aus dem Katalog ließ sich nichts installieren" in t,
       "falsches Passwort: nichts installiert, Meldung")
    vorher = lauf.starts()
    t = b.post("/assistent", {"aktion": "fertig", "paket": ["anzeige", "sicherheit"], "login_passwort": PW})[2].decode("utf-8", "replace")
    ok(NEUSTART in t and lauf.neustart_abwarten(vorher), "Pakete gewählt → installiert, ein Neustart")
    da = sorted(p.name for p in lauf.installiert.iterdir() if not p.name.startswith("."))
    ok(da == ["brand", "display", "kamera"] + ["wlan_waechter"] * WW, f"Anzeige + Sicherheit + Abhängigkeit Kamera installiert {da}")
    t = b.get("/module")[2].decode("utf-8", "replace")
    t = b.get("/assistent/fertig")[2].decode("utf-8", "replace")
    ok(("/m/wlan_waechter/" in t) == WW and ("Rauch" in b.get("/module")[2].decode("utf-8", "replace")),
       "Module laufen nach dem Neustart")

    print("— C) Katalog: einzelnes Modul —")
    vorher = lauf.starts()
    t = b.post("/module/katalog/installieren", {"modul": "freecam", "login_passwort": PW})[2].decode("utf-8", "replace")
    ok("Installiert: freecam" in t and "kamera" not in t.split("Installiert:")[1][:40] and lauf.neustart_abwarten(vorher),
       "freecam installiert, Kamera war schon da (nicht noch einmal)")
    t = b.post("/module/katalog/installieren", {"modul": "freecam", "login_passwort": PW})[2].decode("utf-8", "replace")
    ok("schon in dieser oder einer neueren Version" in t, "zweimal installieren: Hinweis statt Neustart")
except Exception as ex:             # noqa: BLE001
    ok(False, f"Abbruch: {type(ex).__name__}: {ex}\n{lauf.protokoll()}")
finally:
    lauf.ende()

# ------------------------------------------------------------------ D: Update ohne Git (wie Windows)
print("— D) Update einer alten Installation ohne Git —")
code = Path(tempfile.mkdtemp(prefix="floraspec-katalogtest-code-")) / "code"
shutil.copytree(WURZEL, code, ignore=shutil.ignore_patterns(".git", "firmware", "docs", "daten", "__pycache__"))
shutil.copytree(modulquelle.ordner("kamera"), code / "module" / "kamera", ignore=shutil.ignore_patterns("__pycache__"))
(code / "module" / "telegram" / "__pycache__").mkdir(parents=True)        # Rest, den Git stehen lässt
(code / "module" / "telegram" / "__pycache__" / "x.pyc").write_bytes(b"x")


def alt(daten, port):
    config(daten, port)
    (daten / "daten").mkdir()
    (daten / "daten" / "module.json").write_text(json.dumps({"module": {"sensoren": {"an": False}}}), encoding="utf-8")


lauf = Lauf("alt", code=code, vorbereiten=alt)
try:
    ok(lauf.bereit(), "startet")
    z = lauf.zustand()
    erwartet = sorted(m for m in ("blatt", "beschnitt", "brand", "display", "einbinden", "freecam", "smarthome", "steckdosen",
                                  "telegram", "tracker", "verbund"))     # blatt: war bis 1.12 Teil der Kamera
    ok((lauf.installiert / "kamera" / "modul.json").exists(), "Rest im Programmordner (kamera) übernommen")
    ok(not (code / "module" / "kamera").exists() and not (code / "module" / "telegram").exists()
       and (code / "module" / "demo").exists(), "Reste im Programmordner aufgeräumt, Demo bleibt")
    ok(sorted(z["umzug"]["fehlend"]) == erwartet, f"fehlend: alle, die an waren (ohne sensoren, wlan_waechter) {z['umzug']['fehlend']}")
    b = lauf.browser()
    t = b.get("/")[2].decode("utf-8", "replace")
    ok('action="/module/umzug"' in t and "Module aus dem Katalog nachholen" in t, "Karte „aus dem Katalog nachholen“")
    vorher = lauf.starts()
    t = b.post("/module/umzug", {"login_passwort": PW})[2].decode("utf-8", "replace")
    ok(NEUSTART in t and lauf.neustart_abwarten(vorher), "ein Klick: installiert, Neustart")
    da = sorted(p.name for p in lauf.installiert.iterdir() if not p.name.startswith("."))
    ok(da == sorted(set(erwartet + ["kamera"]) - {NICHT_IM_KATALOG}), f"alles aus dem Katalog da {da}")
    t = b.get("/")[2].decode("utf-8", "replace")
    ok('action="/module/umzug"' in t and NICHT_IM_KATALOG in t.split("Module aus dem Katalog nachholen")[1][:600],
       "was nicht im Katalog steht, bleibt auf der Karte")
    t = b.post("/module/umzug/vergessen", {})[2].decode("utf-8", "replace")
    ok('action="/module/umzug"' not in b.get("/")[2].decode("utf-8", "replace"), "Hinweis ausblenden")
    ok(b.get("/steckdosen")[0] == 200, "übernommene Module laufen (Steckdosen)")
except Exception as ex:             # noqa: BLE001
    ok(False, f"Abbruch: {type(ex).__name__}: {ex}\n{lauf.protokoll()}")
finally:
    lauf.ende()

# ------------------------------------------------------------------ E: Update einer Git-Installation (offline)
print("— E) Update einer Git-Installation: an/aus bleibt —")
if (WURZEL / ".git").exists():
    daten = Path(tempfile.mkdtemp(prefix="floraspec-katalogtest-git-"))
    (daten / "config.json").write_text(json.dumps({"konten": [{"id": "k1", "rolle": "chef", "hash": "x", "name": ""}]}))
    (daten / "daten").mkdir()
    (daten / "daten" / "module.json").write_text(json.dumps({"module": {"kamera": {"an": False}, "sensoren": {"an": False}}}))
    r = subprocess.run([sys.executable, "-c", "import json, floraspec as fs; print('STATUS ' + json.dumps(fs.BAUSTEIN_STATUS, default=str))"],
                       cwd=WURZEL, capture_output=True, text=True, timeout=120,
                       env=dict(os.environ, FLORASPEC_DATEN=str(daten), FLORASPEC_BILDER=str(daten / "bilder"), PYTHONIOENCODING="utf-8"))
    status = json.loads(next((z[7:] for z in r.stdout.splitlines() if z.startswith("STATUS ")), "{}"))
    da = sorted(p.name for p in (daten / "daten" / "module_installiert").iterdir())
    z = json.loads((daten / "daten" / "module.json").read_text())
    ok(set(da) >= {"kamera", "blatt", "sensoren", "telegram"}, f"alle früher mitgelieferten übernommen {da}")   # aus der Geschichte
    ok(status.get("kamera", [""])[0] == "aus" and status.get("blatt", [""])[0] in ("aus", "abhaengig")
       and status.get("sensoren", [""])[0] == "aus" and status.get("telegram", [""])[0] == "an",
       f"an/aus wie vorher (Blatterkennung folgt der Kamera) {status}")
    ok("wlan_waechter" not in da and z["umzug"]["fehlend"] == [],
       "WLAN-Wächter (zurückgezogen, war aus) nicht übernommen, nichts fehlt")
    v = json.loads((daten / "daten" / "module_installiert" / "kamera" / "modul.json").read_text())["version"]
    ok(v >= "1.1.0", f"Kamera aus der Geschichte ist die neue Fassung ({v})")
    # Mindestversion: eine alte Kamera 1.0.x (z. B. aus einem alten Katalog) läuft mit diesem Kern nicht
    alt = daten / "daten" / "module_installiert" / "kamera" / "modul.json"
    m = json.loads(alt.read_text())
    (daten / "daten" / "module.json").write_text(json.dumps(dict(z, module={"kamera": {"an": True}})))
    r = subprocess.run([sys.executable, "-c", "import sys, json, floraspec as fs; print('STATUS ' + json.dumps(fs.BAUSTEIN_STATUS, default=str)); "
                        "print('ZUALT', fs.modul_zu_alt('kamera', '1.0.1'), fs.modul_zu_alt('kamera', '1.1.0'), fs.modul_zu_alt('telegram', '0.1'))"],
                       cwd=WURZEL, capture_output=True, text=True, timeout=120,
                       env=dict(os.environ, FLORASPEC_DATEN=str(daten), FLORASPEC_BILDER=str(daten / "bilder"), PYTHONIOENCODING="utf-8"))
    ok("ZUALT True False False" in r.stdout, "Mindestversion: Kamera 1.0.1 zu alt, 1.1.0 passt, andere ohne Grenze")
else:
    print("(kein Git – übersprungen)")

print("ALLES OK" if not fehler else f"{fehler} FEHLER")
sys.exit(1 if fehler else 0)
