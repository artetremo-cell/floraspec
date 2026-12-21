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

import modulquelle  # noqa: E402
modulquelle.bereitstellen(os.environ["FLORASPEC_DATEN"])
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

# ------------------------------------------------------------------ Kern-Module (Schritt 8)
print("— Kern-Module —")
KERN = ("brand", "demo", "beschnitt", "tracker", "display", "steckdosen", "smarthome")
ok(all(fs.BAUSTEIN_STATUS.get(m) == ("an", "") and m in fs.BAUSTEIN_GELADEN for m in KERN),
   f"mitgelieferte Kern-Module beim Start geladen ({', '.join(KERN)})")
ok(all(fs.modul_an(m) for m in KERN) and not fs.modul_an("gibtsnicht"), "modul_an() kennt sie")
ok(callable(getattr(fs, "brand_schleife", None)) and any(f["herkunft"] == "brand" for f in fs.KAMERA_FAEDEN)
   and fs.ROUTEN[("POST", "kamera", "/brand")]["herkunft"] == "brand", "Anmeldungen eines Kern-Moduls tragen seine Herkunft")

aufrufe = []
echt_tr = {n: getattr(fs, n) for n in ("anzeige_auswerten", "substrat_auswerten", "schaedlinge_nebenbei")}
fs.anzeige_auswerten = lambda *a: (_ for _ in ()).throw(RuntimeError("Anzeige kaputt"))
fs.substrat_auswerten = lambda *a: aufrufe.append("substrat")
fs.schaedlinge_nebenbei = lambda *a: aufrufe.append("gelbtafel")
fs.haken("foto_hell", cfg={}, zeit=None, daten=b"", bild=None)
for n, f in echt_tr.items():
    setattr(fs, n, f)
ok(aufrufe == ["substrat", "gelbtafel"], "Tracker: Fehler beim Ablesen hält Erde und Gelbtafel nicht auf")


def kern_modul(mid, code, **steckbrief):
    return dict(modul(mid, api="1.1", bausteine=["teil.py"], **steckbrief), **{"teil.py": code.encode()})


def ablegen(dateien):
    ziel = fs.MODUL_INSTALLIERT / json.loads(dateien["modul.json"])["id"]
    shutil.rmtree(ziel, ignore_errors=True)
    for n, d in dateien.items():
        (ziel / n).parent.mkdir(parents=True, exist_ok=True)
        (ziel / n).write_bytes(d)


ablegen(kern_modul("fremdkern", "FREMD_KERN = 1\n"))
ns = dict(vars(fs))
status_vorher = dict(fs.BAUSTEIN_STATUS)
fs.bausteinmodule_laden(ns)
ok(fs.BAUSTEIN_STATUS["fremdkern"][0] == "fehler" and "FREMD_KERN" not in ns,
   "fremdes Modul mit „bausteine“ wird nicht in den Kern geladen")
if SK:
    from cryptography.hazmat.primitives import serialization
    echt = fs.MODUL_SCHLUESSEL_OFFIZIELL
    fs.MODUL_SCHLUESSEL_OFFIZIELL = SK.public_key().public_bytes(serialization.Encoding.Raw,
                                                                 serialization.PublicFormat.Raw).hex()
    try:
        ablegen(entwickler_signieren(kern_modul("testkern", "TEST_KERN = 1\nroute('GET', '/testkern', lambda a: 'x', ALLE)\n"), SK))
        ablegen(entwickler_signieren(kern_modul("kaputtkern", "route('GET', '/kaputtkern', lambda a: 'x', ALLE)\n"
                                                "KAPUTT_HALB = 1\nSTANDARD['kaputt_x'] = 1\nFAQ_THEMEN.append('kaputt')\n"
                                                "melde = None\n1/0\n"), SK))
        ablegen(entwickler_signieren(kern_modul("braucht_kaputt", "BRAUCHT = 1\n", braucht={"kaputtkern": ""}), SK))
        ablegen(entwickler_signieren(kern_modul("auskern", "AUS_KERN = 1\n", standard_an=False), SK))
        ns = dict(vars(fs))
        fs.bausteinmodule_laden(ns)
        st = fs.BAUSTEIN_STATUS
        ok(st["testkern"] == ("an", "") and ns.get("TEST_KERN") == 1 and ("GET", "global", "/testkern") in fs.ROUTEN,
           "offizielles Kern-Modul: Code im Namensraum, Adresse angemeldet")
        ok(st["kaputtkern"][0] == "fehler" and "ZeroDivisionError" in st["kaputtkern"][1]
           and ("GET", "global", "/kaputtkern") not in fs.ROUTEN, "Fehler beim Laden: Modul aus, seine Anmeldungen entfernt")
        ok("KAPUTT_HALB" not in ns and "kaputt_x" not in fs.STANDARD and "kaputt" not in fs.FAQ_THEMEN
           and ns["melde"] is fs.melde, "… und seine halben Namen und Listeneinträge zurückgenommen")
        ok(st["braucht_kaputt"][0] in ("abhaengig", "fehler") and "BRAUCHT" not in ns, "was ein kaputtes Modul braucht, bleibt aus")
        ok(st["auskern"] == ("aus", "") and "AUS_KERN" not in ns, "ausgeschaltetes Kern-Modul wird nicht geladen")
        fs.json_schreiben(fs.MODUL_ZUSTAND, {"module": {"auskern": {"an": True}, "testkern": {"an": False}}})
        ns = dict(vars(fs))
        fs.bausteinmodule_laden(ns)
        ok(fs.BAUSTEIN_STATUS["auskern"] == ("an", "") and ns.get("AUS_KERN") == 1 and fs.BAUSTEIN_STATUS["testkern"][0] == "aus",
           "Ein/Aus aus module.json gilt beim nächsten Laden")
        ns = dict(vars(fs))
        fs.bausteinmodule_laden(ns, alle=True)
        ok(ns.get("TEST_KERN") == 1, "alle=True (Sprachprüfung) lädt auch ausgeschaltete")
    finally:
        fs.MODUL_SCHLUESSEL_OFFIZIELL = echt
        fs.MODUL_ZUSTAND.unlink(missing_ok=True)
for mid in ("testkern", "kaputtkern", "braucht_kaputt", "auskern", "fremdkern"):
    fs.BAUSTEIN_GELADEN.pop(mid, None)
fs.BAUSTEIN_STATUS.clear()
fs.BAUSTEIN_STATUS.update(status_vorher)
shutil.rmtree(fs.MODUL_INSTALLIERT, ignore_errors=True)

# ------------------------------------------------------------------ Katalog (Schritt 10)
print("— Katalog —")
KATALOG_DIR = Path(tempfile.mkdtemp(prefix="floraspec-katalog-"))
shutil.copy(HALLO, KATALOG_DIR / "hallo-1.0.0.fsmod")


def katalog_bauen(schluessel, ziel=KATALOG_DIR / "katalog.json"):
    r = subprocess.run([sys.executable, str(WURZEL / "werkzeuge" / "katalog_bauen.py"), str(KATALOG_DIR / "hallo-1.0.0.fsmod"),
                        "-o", str(ziel)] + (["--schluessel", str(schluessel)] if schluessel else []),
                       capture_output=True, text=True)
    return r.returncode == 0


if SK:
    from cryptography.hazmat.primitives import serialization
    pem = KATALOG_DIR / "test.pem"
    pem.write_bytes(SK.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                     serialization.NoEncryption()))
    pk = SK.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw).hex()
    ok(katalog_bauen(pem, KATALOG_DIR / "test-katalog.json"), "werkzeuge/katalog_bauen.py baut einen Katalog")
    roh = (KATALOG_DIR / "test-katalog.json").read_bytes()
    k = fs.katalog_pruefen(roh, schluessel=pk)
    ok(len(k["module"]) == 1 and k["module"][0]["id"] == "hallo" and k["module"][0]["url"] == "hallo-1.0.0.fsmod"
       and k["module"][0]["sha256"] == __import__("hashlib").sha256(HALLO.read_bytes()).hexdigest(), "Katalog geprüft: Eintrag mit SHA-256")
    for name, kaputt in (("falscher Schlüssel", None), ("veränderter Inhalt", roh.replace(b"hallo-1.0.0", b"boese-1.0.0")),
                         ("kein JSON", b"<html>"), ("andere Signatur", roh.replace(b'"signatur": "', b'"signatur": "00'))):
        try:
            fs.katalog_pruefen(kaputt or roh, schluessel=None if kaputt is None else pk)
            ok(False, f"Katalog abgelehnt: {name}")
        except fs.ModulFehler:
            ok(True, f"Katalog abgelehnt: {name}")
else:
    print("(cryptography fehlt – Katalog-Signatur übersprungen)")
OFFIZIELL_PEM = Path(os.environ.get("FLORASPEC_MODUL_SIGNATUR") or
                     Path.home() / "Schreibtisch/Projekte/Meine Infos/backup schlüssel global/planty/modul-signatur.pem")
MIT_KATALOG = bool(SK) and OFFIZIELL_PEM.exists() and katalog_bauen(None)
if not MIT_KATALOG:
    print("(offizieller Schlüssel fehlt – Katalog im laufenden FloraSpec übersprungen)")

# ================================================================== Teil 2: im laufenden FloraSpec
print("— Teil 2: im laufenden FloraSpec —")
daten = Path(tempfile.mkdtemp(prefix="floraspec-module-srv-"))
port = freier_port()
# eine Kamera ohne Gerät dahinter, mit laufendem Grow (System-Seite und Kamera-Übersicht gibt es erst damit;
# Fotos schlagen fehl, das ist hier egal)
(daten / "config.json").write_text(json.dumps({"web_port": port, "kameras": [
    {"id": "kamera-1", "name": "Testkamera", "kamera_url": "http://127.0.0.1:9", "benachrichtigen": False,
     "grow_laeuft": True, "pflanzen": [{"name": "A"}]}]}), encoding="utf-8")
modulquelle.bereitstellen(daten)            # wie aus dem Katalog installiert (seit 1.13 nicht mehr mitgeliefert)
umgebung = dict(os.environ, PYTHONIOENCODING="utf-8", LC_ALL="de_DE.UTF-8",   # geprüft werden deutsche Texte, auch auf englischen Rechnern
                FLORASPEC_DATEN=str(daten), FLORASPEC_BILDER=str(daten / "bilder"),
                FLORASPEC_MODUL_EINRICHTEN_S="3",          # hängendes Modul nach 3 s abschalten
                FLORASPEC_MODUL_KATALOG=(KATALOG_DIR / "katalog.json").as_uri())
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

    # Kern-Modul telegram: Formulare unter /konto/ und /telegram kommen beim Modul an (nicht in der alten Kette des Webservers)
    konto = lambda: json.loads((daten / "config.json").read_text(encoding="utf-8"))["konten"][0]
    t = b.post("/konto/ntfy", {"ntfy": "http://unsicher.example/x"})[2].decode("utf-8", "replace")
    ok("https://server/thema" in t and not konto().get("ntfy"), "Modul telegram: ntfy ohne https abgelehnt, Meldung auf der Konto-Seite")
    code, _, t = b.post("/konto/telegram/link", {})
    ok(code == 200 and "Telegram ist noch nicht eingerichtet" in t.decode("utf-8", "replace"), "Modul telegram: Verbinden ohne Bot erklärt sich")
    code, _, t = b.post("/telegram", {"token": "kaputt", "an": "on"})
    ok(code == 200 and "Bot-Token aus" in t.decode("utf-8", "replace"), "Modul telegram: ungültiger Bot-Token abgelehnt")
    t = b.get("/konto")[2].decode("utf-8", "replace")
    ok('action="/konto/ntfy#telegram"' in t and 'href="/konto#telegram"' in t, "Modul telegram: Karte und Menüpunkt beim Konto")

    # Einrichtungs-Assistent „Was hast du?“ (Schritt 9)
    t = b.get("/assistent")[2].decode("utf-8", "replace")
    ok(all(f'value="{p}"' in t for p in ("kamera", "sicherheit", "steuerung", "anzeige")) and 'href="/assistent"' in
       b.get("/module")[2].decode("utf-8", "replace"), "Assistent zeigt die Pakete, Seite Module verlinkt ihn")
    WW = modulquelle.da("wlan_waechter")     # geparkt, nur lokal beim Entwickler
    ok('value="sicherheit" checked' in t, "Paket Sicherheit gilt als gewählt (Brand an, WLAN-Wächter ab Werk aus)")
    vorher = starts()
    code, _, t = b.post("/assistent", {"aktion": "fertig", "paket": ["kamera"]})
    ok(NEUSTART.replace("/module", "/assistent/fertig") in t.decode("utf-8", "replace") and neustart_abwarten(vorher),
       "Pakete abgewählt → Neustart, danach zur Fertig-Seite")
    z = json.loads((daten / "daten" / "module.json").read_text(encoding="utf-8"))["module"]
    ok(all(z.get(m, {}).get("an") is False for m in ("steckdosen", "smarthome", "display", "brand")) and "beschnitt" not in z
       and "wlan_waechter" not in z, "abgewählte Pakete aus, schon gewählte unverändert")
    ok(b.get("/steckdosen")[0] == 404, "Steckdosen-Seite nach Abwahl weg")
    t = b.get("/assistent/fertig")[2].decode("utf-8", "replace")
    ok('href="/usb"' in t and 'href="/workspaces"' in t and "/m/wlan_waechter/" not in t,
       "Fertig-Seite mit nächsten Schritten (ohne den des ausgeschalteten WLAN-Wächters)")
    ok('value="steuerung" checked' not in b.get("/assistent")[2].decode("utf-8", "replace"), "Steuerung jetzt abgewählt")
    vorher = starts()
    code, _, t = b.post("/assistent", {"aktion": "fertig", "paket": ["kamera", "sicherheit", "steuerung", "anzeige"]})
    ok(neustart_abwarten(vorher) and b.get("/steckdosen")[0] == 200, "Paket wieder gewählt → Steckdosen zurück")
    z = json.loads((daten / "daten" / "module.json").read_text(encoding="utf-8"))
    ok(all(z["module"][m]["an"] for m in ("steckdosen", "smarthome", "display", "brand") + ("wlan_waechter",) * WW)
       and z["assistent"]["fertig"], "neu gewählte Pakete: alle ihre Module an (auch der ab Werk aus), Assistent gemerkt")
    ok(not WW or 'href="/m/wlan_waechter/"' in b.get("/assistent/fertig")[2].decode("utf-8", "replace"),
       "nächster Schritt eines Moduls (fs.assistent_schritt) erscheint, sobald es läuft")
    code, url, _ = b.post("/assistent", {"aktion": "spaeter"})
    ok(code == 200 and url == "/", "„Später“ ändert nichts und führt zur Übersicht")

    # Katalog (Schritt 10): laden, installieren
    t = b.get("/module")[2].decode("utf-8", "replace")
    ok('action="/module/katalog"' in t, "Seite Module: Knopf „Katalog laden“")
    if MIT_KATALOG:
        t = b.post("/module/katalog", {})[2].decode("utf-8", "replace")
        ok("hallo" in t and 'action="/module/katalog/installieren"' in t, "Katalog geladen: hallo verfügbar")
        t = b.post("/module/katalog/installieren", {"modul": "hallo", "login_passwort": "falsch"})[2].decode("utf-8", "replace")
        ok(not (installiert / "hallo").exists(), "Installieren aus dem Katalog braucht das Passwort")
        echt = (KATALOG_DIR / "hallo-1.0.0.fsmod").read_bytes()
        (KATALOG_DIR / "hallo-1.0.0.fsmod").write_bytes(echt + b"x")
        t = b.post("/module/katalog/installieren", {"modul": "hallo", "login_passwort": pw})[2].decode("utf-8", "replace")
        ok(not (installiert / "hallo").exists() and "Prüfsumme" in t, "falsches Paket (Prüfsumme) wird nicht installiert")
        (KATALOG_DIR / "hallo-1.0.0.fsmod").write_bytes(echt)
        vorher = starts()
        t = b.post("/module/katalog/installieren", {"modul": "hallo", "login_passwort": pw})[2].decode("utf-8", "replace")
        ok(NEUSTART in t and neustart_abwarten(vorher) and (installiert / "hallo" / "modul.json").exists(),
           "hallo aus dem Katalog installiert, Neustart")
        ok("installiert (aktuell)" in b.get("/module")[2].decode("utf-8", "replace"), "Katalog zeigt hallo als aktuell")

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
        shutil.rmtree(KATALOG_DIR, ignore_errors=True)

print("ALLES OK" if not FEHLER else f"{len(FEHLER)} FEHLER: " + "; ".join(FEHLER))
sys.exit(1 if FEHLER else 0)
