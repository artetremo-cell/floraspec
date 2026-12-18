#!/usr/bin/env python3
"""Test der Modulverwaltung (modularer Umbau, Schritt 4): Signatur/Vertrauen, Installieren, Lader, Seiten, FAQ.

    python3 tests/module_test.py

Teil 1 ruft die Funktionen direkt auf, Teil 2 startet FloraSpec mit leerem Datenordner und spielt im Browser durch:
offizielles Modul hochladen → läuft (Seite, Menü, FAQ, Suche, Aufgabe), aus/ein, fremdes Modul → Warnung +
Bestätigung, verändertes fremdes Modul → neue Bestätigung, kaputtes Modul → nur es selbst ist aus.
Braucht für die Entwickler-Signatur `cryptography` (sonst wird dieser Teil übersprungen).
"""
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

HIER = Path(__file__).resolve().parent
WURZEL = HIER.parent
sys.path.insert(0, str(WURZEL))
sys.path.insert(0, str(HIER))
D = Path(tempfile.mkdtemp(prefix="floraspec-module-"))
os.environ["FLORASPEC_DATEN"] = str(D)
os.environ["FLORASPEC_BILDER"] = str(D / "bilder")

import floraspec as fs  # noqa: E402
from floraspec_kern import modulpaket  # noqa: E402
from systemtest import Browser, erreichbar, freier_port, warten  # noqa: E402

FEHLER = []
HALLO = HIER / "module" / "hallo.fsmod"


def ok(bedingung, text):
    print(("ok    " if bedingung else "FEHLER") + "  " + text, flush=True)
    if not bedingung:
        FEHLER.append(text)
    return bedingung


def zip_lesen(daten):
    with zipfile.ZipFile(io.BytesIO(daten)) as z:
        return {n: z.read(n) for n in z.namelist()}


def zip_bauen(dateien):
    puffer = io.BytesIO()
    with zipfile.ZipFile(puffer, "w") as z:
        for n, d in dateien.items():
            z.writestr(n, d)
    return puffer.getvalue()


def modul(mid, init="def einrichten(fs):\n    pass\n", **steckbrief):
    m = {"id": mid, "name": mid, "version": "1.0.0", "api": "1.0", **steckbrief}
    return {"modul.json": json.dumps(m).encode(), "__init__.py": init.encode()}


def entwickler_signieren(dateien, sk):
    from cryptography.hazmat.primitives import serialization
    pk = sk.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw).hex()
    inhalt = modulpaket.inhalt(dateien)
    sig = sk.sign(modulpaket.nachricht(inhalt, "autor")).hex()
    return dict(dateien, **{"signatur.json": json.dumps({"format": 1, "signaturen": [
        {"art": "autor", "schluessel": pk, "signatur": sig}]}).encode()})


# ================================================================== Teil 1: Funktionen direkt
print("— Teil 1: Signatur, Steckbrief, Installieren —")
hallo = zip_lesen(HALLO.read_bytes())
v = fs.modul_vertrauen(hallo)
ok(v["stufe"] == "offiziell" and not v["kaputt"], "hallo.fsmod ist offiziell signiert")
verfaelscht = dict(hallo, **{"zaehler.py": b"TAKTE = {'n': 1000}\n"})
v = fs.modul_vertrauen(verfaelscht)
ok(v["stufe"] == "fremd" and v["kaputt"], "verändertes offizielles Modul → fremd + „Signatur passt nicht“")
ok(fs.modul_vertrauen(dict(hallo, **{"neu.py": b"x=1"}))["stufe"] == "fremd", "untergeschobene Datei macht Signatur ungültig")
sig = json.loads(hallo["signatur.json"])
sig["signaturen"][0]["art"] = "geprueft"
ok(fs.modul_vertrauen(dict(hallo, **{"signatur.json": json.dumps(sig).encode()}))["stufe"] == "fremd",
   "Signatur-Art lässt sich nicht umetikettieren")
ok(fs.modul_vertrauen(dict(hallo, **{"signatur.json": b"{kaputt"}))["kaputt"], "kaputte signatur.json → fremd/kaputt, kein Absturz")
ohne = {k: v for k, v in hallo.items() if k != "signatur.json"}
v = fs.modul_vertrauen(ohne)
ok(v["stufe"] == "fremd" and not v["kaputt"] and len(v["kennung"]) == 64, "unsigniert → fremd mit Kennung")
try:
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    SK = Ed25519PrivateKey.generate()
    v = fs.modul_vertrauen(entwickler_signieren(ohne, SK))
    ok(v["stufe"] == "entwickler" and v["schluessel"], "mit Entwickler-Schlüssel → Stufe entwickler")
except ImportError:
    SK = None
    print("(cryptography fehlt – Entwickler-Signatur übersprungen)")

for bed, soll in ((">=1.0", True), ("<1.0", False), (">=1.0,<2", True), ("==1.0.0", True), ("1.1", False), ("", True)):
    ok(modulpaket.version_passt("1.0.0", bed) == soll, f"Version 1.0.0 passt zu {bed!r}: {soll}")
for schlecht in ("../x.py", "/abs.py", "a/../../b", "a\\b", "C:x", "a//b", "a/./b"):
    ok(not modulpaket.pfad_ok(schlecht), f"Dateiname {schlecht!r} abgelehnt")

for name, daten in (("../boese.py", b"x"), ("modul.json", b"{}")):
    try:
        fs.modul_installieren(zip_bauen(dict(modul("boese"), **{name: daten})))
        ok(False, f"Paket mit {name} abgelehnt")
    except fs.ModulFehler:
        ok(not (D / "boese.py").exists() and not (fs.MODUL_INSTALLIERT / "boese").exists(), f"Paket mit {name} abgelehnt")
try:
    fs.modul_installieren(b"kein zip")
    ok(False, "kein ZIP abgelehnt")
except fs.ModulFehler:
    ok(True, "kein ZIP abgelehnt")
ok(fs.recht_fuer("POST", "/module/hochladen") == fs.CHEF and fs.recht_fuer("POST", "/module/bestaetigen") == fs.CHEF
   and fs.recht_fuer("POST", "/module/schalten") == "system" and fs.recht_fuer("GET", "/module") == "system"
   and fs.recht_fuer("GET", "/m/gibtsnicht/") == fs.CHEF, "Rechte: Module verwalten = system, fremder Code = nur Chef")
shutil.rmtree(fs.MODUL_INSTALLIERT, ignore_errors=True)

# ================================================================== Teil 2: im laufenden FloraSpec
print("— Teil 2: im laufenden FloraSpec —")
daten = Path(tempfile.mkdtemp(prefix="floraspec-module-srv-"))
port = freier_port()
# eine Kamera ohne Gerät dahinter, mit laufendem Grow (System-Seite und Kamera-Übersicht gibt es erst damit;
# Fotos schlagen fehl, das ist hier egal)
(daten / "config.json").write_text(json.dumps({"web_port": port, "kameras": [
    {"id": "kamera-1", "name": "Testkamera", "kamera_url": "http://127.0.0.1:9", "benachrichtigen": False,
     "grow_laeuft": True, "pflanzen": [{"name": "A"}]}]}), encoding="utf-8")
umgebung = dict(os.environ, PYTHONIOENCODING="utf-8", FLORASPEC_DATEN=str(daten), FLORASPEC_BILDER=str(daten / "bilder"),
                FLORASPEC_MODUL_EINRICHTEN_S="3")          # hängendes Modul nach 3 s abschalten
ausgabe = daten / "ausgabe.txt"
log = open(ausgabe, "w", encoding="utf-8")
proc = subprocess.Popen([sys.executable, str(WURZEL / "floraspec.py")], stdout=log, stderr=subprocess.STDOUT, env=umgebung)
starts = lambda: ausgabe.read_text(encoding="utf-8", errors="replace").count("Weboberfläche:")
installiert = daten / "daten" / "module_installiert"
pw = "Modul-Test #1"
NEUSTART = 'location.href="/module"'          # Skript der Seite „startet neu“


def neustart_abwarten(vorher):
    return warten(lambda: starts() > vorher and erreichbar(port), 90, 0.5)


def hochladen(b, inhalt, name="x.fsmod"):
    vorher = starts()
    code, _, t = b.post_datei("/module/hochladen", {"login_passwort": pw}, "paket", name, inhalt)
    t = t.decode("utf-8", "replace")
    neu = NEUSTART in t and neustart_abwarten(vorher)
    return code, t, neu


try:
    ok(warten(lambda: erreichbar(port), 60), "FloraSpec startet")
    b = Browser(f"https://127.0.0.1:{port}")
    b.post("/login", {"benutzer": "admin", "passwort": "admin"})
    b.post("/zugang-einrichten", {"benutzer": "tester", "passwort": pw, "passwort2": pw})
    code, _, t = b.get("/module")
    t = t.decode("utf-8", "replace")
    ok(code == 200 and 'action="/module/hochladen"' in t, "Seite Module erreichbar (leer, mit Hochladen)")
    ok("/module" in b.get("/system")[2].decode("utf-8", "replace"), "Einstellungen → Wartung verlinkt Module")

    # offizielles Modul
    code, t, neu = hochladen(b, HALLO.read_bytes(), "hallo.fsmod")
    ok(neu and (installiert / "hallo" / "modul.json").exists(), "hallo.fsmod hochgeladen, FloraSpec neu gestartet")
    code, _, t = b.get("/m/hallo/")
    t = t.decode("utf-8", "replace")
    ok(code == 200 and "👋 Hallo" in t and 'action="/m/hallo/gruss"' in t, "Modul-Seite /m/hallo/ im FloraSpec-Rahmen")
    ok('href="/m/hallo/"' in b.get("/")[2].decode("utf-8", "replace"), "Menüpunkt des Moduls im Menü")
    ok(warten(lambda: json.loads(b.get("/m/hallo/stand.json")[2])["takte"] >= 2, 10), "Hintergrundaufgabe des Moduls läuft")
    code, url, _ = b.post("/m/hallo/gruss", {"gruss": "Servus <b>"})
    t = b.get("/m/hallo/")[2].decode("utf-8", "replace")
    ok(code == 200 and url.startswith("/m/hallo") and "Servus &lt;b&gt;" in t, "Formular des Moduls speichert Einstellung (maskiert)")
    faq = b.get("/faq")[2].decode("utf-8", "replace")
    ok('id="m-hallo-was"' in faq and "Hallo-Modul" in faq, "FAQ zeigt die Frage des Moduls")
    ok('id="m-hallo-schritte"' in b.get("/anleitungen")[2].decode("utf-8", "replace"), "Anleitungen zeigen die des Moduls")
    ok("/faq#m-hallo-was" in b.get("/suche.json")[2].decode("utf-8", "replace"), "Suche findet die FAQ des Moduls")
    t = b.get("/module")[2].decode("utf-8", "replace")
    ok("✅" in t and 'value="0"' in t, "Module: hallo offiziell, läuft, Ausschalten-Knopf")
    t = b.get("/system")[2].decode("utf-8", "replace")
    ok('data-bereich="m-hallo-gruss"' in t and "Hallo-Gruß" in t and 'action="/m/hallo/gruss"' in t,
       "Einstellungs-Thema des Moduls auf der System-Seite")
    ok('href="/system#m-hallo-gruss"' in t and "einst.kat.module" not in t, "Thema in Seitenleiste/Menü (Kategorie Module)")
    ok("/system#m-hallo-gruss" in b.get("/suche.json")[2].decode("utf-8", "replace"), "Suche findet das Thema des Moduls")
    t = b.get("/")[2].decode("utf-8", "replace")
    ok('data-herkunft="hallo"' in t and "Servus &lt;b&gt;" in t and 'href="/m/hallo/"' in t and "Servus <b>" not in t,
       "einfache Ansicht: deklarative Karte des Moduls gezeichnet (maskiert)")
    k = json.loads(b.get("/einfach/karten.json")[2])
    ok(len(k) == 1 and k[0]["herkunft"] == "hallo" and k[0]["ampeln"][0]["stufe"] == "gruen" and k[0]["ampeln"][0]["zeichen"] == "✓",
       "/einfach/karten.json liefert die Karte als Daten (für die App)")
    t = b.get("/geraete")[2].decode("utf-8", "replace")
    ok('data-geraet="m-hallo-test-1"' in t and "Hallo-Gerät" in t and "Servus &lt;b&gt;" in t and "🟢" in t,
       "Gerätestatus: Gerät des Moduls als eigener Reiter (Zeilen als Daten, maskiert)")
    b.post("/konto/ansicht", {"ansicht": "erweitert", "weiter": "/konto"})
    ok('id="hallo-karte"' in b.get("/")[2].decode("utf-8", "replace"), "erweiterte Ansicht: Karte des Moduls auf der Startseite")
    t = b.get("/k/kamera-1/")[2].decode("utf-8", "replace")
    ok('id="hallo-kachel-kamera-1"' in t and 'data-ub="m-hallo-kachel"' in t and 'data-ub-name="Hallo-Gruß"' in t,
       "Kachel des Moduls in der Kamera-Übersicht (anordenbar, mit Namen)")

    # ausschalten → weg (auch aus FAQ), einschalten → wieder da
    vorher = starts()
    b.post("/module/schalten", {"modul": "hallo", "an": "0"})
    ok(neustart_abwarten(vorher), "ausschalten → Neustart")
    ok(b.get("/m/hallo/")[0] != 200 and 'id="m-hallo-was"' not in b.get("/faq")[2].decode("utf-8", "replace")
       and 'href="/m/hallo/"' not in b.get("/")[2].decode("utf-8", "replace")
       and "m-hallo-gruss" not in b.get("/system")[2].decode("utf-8", "replace"), "ausgeschaltet: Seite, Menü, Thema und FAQ weg")
    vorher = starts()
    b.post("/module/schalten", {"modul": "hallo", "an": "1"})
    ok(neustart_abwarten(vorher) and b.get("/m/hallo/")[0] == 200, "wieder eingeschaltet")

    # fremdes, unsigniertes Modul
    fremd = modul("fremd", "def einrichten(fs):\n    fs.seite('/', lambda a: 'fremd-laeuft')\n",
                  berechtigungen=["meldungen"])
    code, t, neu = hochladen(b, zip_bauen(fremd))
    ok(neu, "fremdes Modul hochgeladen")
    t = b.get("/module")[2].decode("utf-8", "replace")
    ok("Code von Dritten" in t or "Third-party code" in t, "fremdes Modul: Warnung „Code von Dritten“")
    ok(b.get("/m/fremd/")[0] != 200, "fremdes Modul läuft vor der Bestätigung nicht")
    vorher = starts()
    b.post("/module/schalten", {"modul": "fremd", "an": "1"})
    ok(starts() == vorher and b.get("/m/fremd/")[0] != 200, "Einschalten umgeht die Bestätigung nicht")
    code, _, t = b.post("/module/bestaetigen", {"modul": "fremd", "verstanden": "1", "login_passwort": "falsch"})
    ok(NEUSTART not in t.decode("utf-8", "replace"), "Bestätigen mit falschem Passwort abgelehnt")
    vorher = starts()
    b.post("/module/bestaetigen", {"modul": "fremd", "verstanden": "1", "login_passwort": pw})
    ok(neustart_abwarten(vorher) and b.get("/m/fremd/")[2] == b"fremd-laeuft", "nach Bestätigung läuft das fremde Modul")
    # Inhalt geändert (z. B. jemand tauscht Dateien im Datenordner) → neue Bestätigung
    (installiert / "fremd" / "__init__.py").write_text("def einrichten(fs):\n    fs.seite('/', lambda a: 'veraendert')\n",
                                                        encoding="utf-8")
    vorher = starts()
    b.post("/module/schalten", {"modul": "hallo", "an": "1"})     # irgendein Neustart
    ok(neustart_abwarten(vorher) and b.get("/m/fremd/")[0] != 200, "verändertes fremdes Modul braucht neue Bestätigung")

    # Entwickler-Signatur: einmal bestätigen, Update desselben Entwicklers ohne neue Bestätigung
    if SK:
        dev = entwickler_signieren(modul("dev", "def einrichten(fs):\n    fs.seite('/', lambda a: 'v1')\n"), SK)
        hochladen(b, zip_bauen(dev))
        vorher = starts()
        b.post("/module/bestaetigen", {"modul": "dev", "verstanden": "1", "login_passwort": pw})
        ok(neustart_abwarten(vorher) and b.get("/m/dev/")[2] == b"v1", "Entwickler-Modul nach Bestätigung")
        dev2 = entwickler_signieren(modul("dev", "def einrichten(fs):\n    fs.seite('/', lambda a: 'v2')\n",
                                          version="1.1.0"), SK)
        hochladen(b, zip_bauen(dev2))
        ok(b.get("/m/dev/")[2] == b"v2", "Update vom selben Entwickler läuft ohne neue Bestätigung")

    # Module untereinander: Partner nutzt die freigegebene Funktion von hallo und hört auf dessen Ereignis
    partner = modul("partner", """
ZAEHLER = {"n": 0}

def einrichten(fs):
    fs.seite("/", lambda a: "gruss=" + fs.modul("hallo").gruss())
    fs.seite("/zaehler", lambda a: {"n": ZAEHLER["n"]})
    fs.seite("/innereien", lambda a: str(fs.modul("hallo").einrichten))
    fs.ereignis("hallo.gespeichert", lambda d: ZAEHLER.update(n=ZAEHLER["n"] + 1))
""", braucht={"hallo": ">=1.0"})
    hochladen(b, zip_bauen(partner))
    vorher = starts()
    b.post("/module/bestaetigen", {"modul": "partner", "verstanden": "1", "login_passwort": pw})
    ok(neustart_abwarten(vorher) and b.get("/m/partner/")[2].startswith(b"gruss=Servus"), "Modul ruft freigegebene Funktion eines anderen auf")
    ok(b.get("/m/partner/innereien")[0] == 500, "nicht freigegebene Funktionen bleiben verborgen")
    b.post("/m/hallo/gruss", {"gruss": "Moin"})
    ok(warten(lambda: json.loads(b.get("/m/partner/zaehler")[2])["n"] == 1, 10), "Ereignis hallo.gespeichert kommt beim Partner an")
    t = b.get("/konto")[2].decode("utf-8", "replace")
    ok("Hallo-Gruß ändern" in t and 'value="m_hallo_gruss_aendern"' in t, "eigenes Recht des Moduls in der Rollenverwaltung")
    ok(fs.recht_fuer("POST", "/m/hallo/gruss") is not None, "(Rechte-Prüfung kennt Modul-Adressen)")

    # hängendes Modul: nach der Zeitgrenze aus, FloraSpec startet trotzdem
    haengt = modul("haengt", "import time\n\ndef einrichten(fs):\n    time.sleep(999)\n")
    hochladen(b, zip_bauen(haengt))
    vorher = starts()
    b.post("/module/bestaetigen", {"modul": "haengt", "verstanden": "1", "login_passwort": pw})
    ok(neustart_abwarten(vorher) and "einrichten()" in b.get("/module")[2].decode("utf-8", "replace"),
       "hängendes Modul wird nach der Zeitgrenze abgeschaltet")

    # kaputtes Modul + fehlende Abhängigkeit: nur diese sind aus, der Rest läuft
    kaputt = modul("kaputt", "def einrichten(fs):\n    raise RuntimeError('absichtlich')\n")
    braucht = modul("braucht", braucht={"gibtsnicht": ">=1.0"})
    for paket in (kaputt, braucht):
        hochladen(b, zip_bauen(paket))
        vorher = starts()
        b.post("/module/bestaetigen", {"modul": paket["modul.json"] and json.loads(paket["modul.json"])["id"],
                                        "verstanden": "1", "login_passwort": pw})
        neustart_abwarten(vorher)
    t = b.get("/module")[2].decode("utf-8", "replace")
    ok("absichtlich" in t and "gibtsnicht" in t, "kaputtes Modul und fehlende Abhängigkeit werden angezeigt")
    ok(b.get("/m/hallo/")[0] == 200 and b.get("/")[0] == 200, "FloraSpec und andere Module laufen trotzdem")

    # entfernen
    vorher = starts()
    b.post("/module/entfernen", {"modul": "kaputt", "login_passwort": pw})
    ok(neustart_abwarten(vorher) and not (installiert / "kaputt").exists(), "Modul entfernt")
finally:
    if erreichbar(port):
        subprocess.run([sys.executable, str(WURZEL / "floraspec.py"), "--beenden"], env=umgebung, capture_output=True,
                       timeout=60)
    if proc.poll() is None:
        proc.kill()
    log.close()
    text = ausgabe.read_text(encoding="utf-8", errors="replace")
    ok("Traceback" not in text, "keine Python-Fehler in der Ausgabe von FloraSpec")
    if FEHLER:
        print("---- Ausgabe von FloraSpec ----\n" + text[-5000:])
    else:
        shutil.rmtree(daten, ignore_errors=True)
        shutil.rmtree(D, ignore_errors=True)

print("ALLES OK" if not FEHLER else f"{len(FEHLER)} FEHLER: " + "; ".join(FEHLER))
sys.exit(1 if FEHLER else 0)
