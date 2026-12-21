#!/usr/bin/env python3
"""Regressionstest: Fehler, die es schon einmal gab (Fehlerprüfung Dezember 2026), dürfen nicht wiederkommen.

    python3 tests/regression_test.py

Ruft die Funktionen direkt auf (ohne Webserver und Kamera), Daten in einem temporären Ordner.
"""
import io
import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import zipfile
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

WURZEL = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(WURZEL))
D = Path(tempfile.mkdtemp(prefix="floraspec-regression-"))
os.environ["FLORASPEC_DATEN"] = str(D)
os.environ["FLORASPEC_BILDER"] = str(D / "bilder")

import modulquelle  # noqa: E402
modulquelle.bereitstellen(os.environ["FLORASPEC_DATEN"])
import floraspec as fs  # noqa: E402

FEHLER = []
JETZT = datetime.now().replace(microsecond=0)
fs.desktop_meldung = lambda *a, **k: None


def ok(bedingung, text):
    print(("ok    " if bedingung else "FEHLER") + "  " + text)
    if not bedingung:
        FEHLER.append(text)


def neu(pflanzen=1, **kamera):
    """Frische Kamera mit laufendem Durchgang (Tomate)."""
    (D / "config.json").write_text(json.dumps({
        "web_port": 1, "konten": [{"id": "k1", "rolle": "chef", "hash": "x", "name": "", "ansicht": "einfach"}],
        "kameras": [{"id": "kamera-1", "name": "Z", "kamera_url": "http://127.0.0.1:9", "benachrichtigen": False,
                     "archiv_ordner": str(D / "archiv"), "grow_laeuft": True, "phase": "wachstum",
                     "pflanzen": [{"name": "AB"[i], "art": "tomate"} for i in range(pflanzen)], **kamera}]}))
    kam = fs.Kamera("kamera-1")
    for datei in kam.ordner.glob("*.json"):
        datei.unlink()
    kam.mess_csv.unlink(missing_ok=True)
    fs.KAMERAS["kamera-1"] = kam
    fs._aktuell.set(kam)
    return kam


def messung(zeit, flaeche, **mehr):
    r = {k: "" for k in fs.FELDER}
    r.update(zeit=zeit.isoformat(), datei=zeit.strftime("%Y-%m-%d/%H%M%S.jpg"), flaeche_prozent=f"{flaeche:.4f}",
             helligkeit="120", gemessen="1", gelb_prozent="0.20", **mehr)
    return r


def klima(*werte):
    fs.speichere_klima([{"id": str(i), "zeit": (JETZT - timedelta(hours=h)).isoformat(), "temp": t, "rlf": 60.0,
                         "pflanze": p, "quelle": q} for i, (h, t, p, q) in enumerate(sorted(werte, reverse=True))])


def ampel(groesse, pflanze=0):
    p = fs.kamera_ampeln(fs.lade_config())[pflanze]
    return next(a for a in p["ampeln"] if a["groesse"] == groesse)


# Einfache Übersicht: zweite Pflanze am ersten Tag
kam = neu(pflanzen=2)
fs.schreibe_messungen([messung(JETZT - timedelta(hours=h), 10 - 0.04 * (20 - h), pflanze1_prozent="5",
                               pflanze2_prozent=f"{5 - 0.02 * (20 - h):.4f}") for h in (20, 15, 10, 3, 0)])
fs.json_schreiben(kam.ordner / "boden.json",
                  [{"zeit": (JETZT - timedelta(hours=h)).isoformat(), "mv": 1500} for h in (3, 1, 0)])
ok([ampel("zuwachs", i)["stufe"] for i in (0, 1)] == ["grau", "grau"], "Wachstum am ersten Tag bei jeder Pflanze „zu früh“")

# Alter Handwert verdeckt keine frischen Sensorwerte
neu()
klima((240, 22.0, 1, "manuell"), (1, 40.0, 0, "kamera"), (0.5, 40.0, 0, "kamera"), (0.1, 40.0, 0, "kamera"))
ok(ampel("temp")["stufe"] == "rot", "Frischer Sensorwert zählt vor altem Handwert der Pflanze")

# Nacht ohne Ort und Lichtplan
c = {"licht_art": "beides"}
ok(fs.klima_tageszeit(c, datetime(2026, 12, 1, 3)) == "nacht" and fs.klima_tageszeit(c, datetime(2026, 12, 1, 12)) == "tag",
   "Tageslicht ohne Ort: 22 bis 6 Uhr gilt als Nacht")
ok(fs.tageszeit(c, datetime(2026, 12, 1, 3)) is None and
   fs.klima_tageszeit({"licht_art": "kunstlicht"}, datetime(2026, 12, 1, 3)) is None,
   "Für Steckdosen und Kunstlicht ohne Plan bleibt die Nacht unbekannt")

# Kälte erreicht Konten in der einfachen Ansicht sofort, anderes bleibt gebündelt
neu()
k = fs.lade_konten()[0]
ok(fs.nachricht_fuer(k, "kaelte", "kamera-1") and fs.nachricht_fuer(k, "hitze", "kamera-1")
   and not fs.nachricht_fuer(k, "gelb", "kamera-1") and not fs.nachricht_fuer(k, "boden_trocken", "kamera-1"),
   "Einfache Ansicht: Kälte/Hitze sofort, der Rest zusammengefasst")
k2 = {**k, "ansicht": "erweitert"}
ok(all(fs.nachricht_fuer(k2, a, "kamera-1") for a in ("boden_trocken", "sensor_still", "kamera_bewegt")),
   "Erde trocken, Sensor still und Kamera bewegt gibt es als Nachricht")

# Wiederkehrendes Problem, während ein anderes bestehen bleibt
echt = fs.kamera_ampeln, fs.einfach_empfaenger, fs.nachricht_zustellen
gesendet = []
fs.einfach_empfaenger = lambda kid: [{"id": "x", "ansicht": "einfach"}]
fs.nachricht_zustellen = lambda konten, n, foto=None: gesendet.append(n)


def runde(*tun):
    fs.kamera_ampeln = lambda c, m=None, kam=None: [{"nr": 1, "name": "A", "tun": list(tun), "ampeln": [
        fs.ampel_kern.ampel("bereich", t.split("_")[0], "rot", "x", "zu_hoch", t, 1) for t in tun]}]
    n = len(gesendet)
    fs.einfach_melden(fs.lade_config(), [])
    w = fs.lade_warnungen()
    for x in w["zustand"].get("einfach_gemeldet", {}).values():     # einen Tag später
        x["zeit"] = (datetime.fromisoformat(x["zeit"]) - timedelta(hours=24)).isoformat()
    fs.speichere_warnungen(w)
    return len(gesendet) - n


b, t = "boden_hoch", "temp_hoch"
ok([runde(b), runde(b, t), runde(b), runde(b, t), runde(b, t), runde(), runde(t)] == [1, 1, 0, 1, 0, 0, 1],
   "Wiederkehrendes Problem wird neu gemeldet, bestehendes nicht")
fs.kamera_ampeln, fs.einfach_empfaenger, fs.nachricht_zustellen = echt

# Sensorausfall: erst beim zweiten Abruf, Entwarnung bei neuem Wert
neu(sensor_haupt={"klima": "dht-1"})
klima((5, 22.0, 0, "kamera"))
arten = lambda: [w["art"] for w in fs.offene_warnungen()]
fs.sensor_still_pruefen()
erst = arten()
fs.zustand("sensor_still_seit", (JETZT - timedelta(minutes=30)).isoformat())
fs.sensor_still_pruefen()
fs.sensor_still_pruefen()
ok(erst == [] and arten() == ["sensor_still"] and ampel("technik")["wort"] == "sensor_still",
   "Stiller Klimasensor wird einmal gemeldet, aber nicht gleich beim ersten Abruf")
klima((5, 22.0, 0, "kamera"), (0, 22.0, 0, "kamera"))
fs.sensor_still_pruefen()
ok(arten() == [] and ampel("technik")["stufe"] == "gruen", "Sensor meldet wieder: Warnung erledigt")

# Abschließen und fortsetzen
start = (JETZT - timedelta(days=7)).replace(hour=10)
neu(grow_start=start.isoformat(), grow_beginn=(JETZT - timedelta(days=46)).date().isoformat(), profil="tomate",
    klima_vergleich=False)
fs.schreibe_messungen([messung(start + timedelta(minutes=10), 5)])
ok(fs.tagebuch_kontext("")[1] == fs.grow_tag(fs.lade_config(), [])[1], "Tagebuch zählt die Tage wie die Übersicht")
name = fs.grow_abschliessen("T")
fs.grow_fortsetzen(name)
c = fs.lade_config()
ok((fs.grow_tag(c, [])[0], c["phase"], c["profil"], c["klima_vergleich"]) == (47, "wachstum", "tomate", False),
   "Fortsetzen stellt Startdatum, Phase, Profil und Vergleich wieder her")

# Zwei Beschnitte kurz nacheinander
tag = datetime(2026, 12, 10)
ms = [messung(tag.replace(hour=10 + i), v) for i, v in enumerate((30, 30, 30, 28, 25, 25, 25))]
schnitte = [{"id": "1", "start": "2026-12-10T12:30:00", "ende": "2026-12-10T13:00:00"},
            {"id": "2", "start": "2026-12-10T13:30:00", "ende": "2026-12-10T14:00:00"}]
fs.korrigiere(ms, [], set(), schnitte)
ok(abs(ms[-1]["bf"] - 1.2) < 0.001, "Zwei Beschnitte kurz nacheinander: Rückgang nur einmal ausgeglichen")
ms = [messung(tag.replace(hour=10 + i), v) for i, v in enumerate((30, 30, 30, 25, 25, 25))]
fs.korrigiere(ms, [], set(), [{"id": "1", "start": "2026-12-10T12:10:00", "ende": "2026-12-10T12:20:00"},
                              {"id": "2", "start": "2026-12-10T12:30:00", "ende": "2026-12-10T12:40:00"}])
ok(abs(ms[-1]["bf"] - 1.2) < 0.001, "… auch ganz ohne Foto dazwischen")
ok(fs._zeit_lesen("2026-12-10T10:00:00Z").tzinfo is None, "Zeit mit Zeitzone wird in Ortszeit umgerechnet")

# Gelb-Zunahme bei kurzem Foto-Intervall
w = [((JETZT - timedelta(minutes=5 * i)).isoformat(), 12.0 if i < 40 else 1.0) for i in range(1500)][::-1]
ok(fs.ampel_kern.blatt_zunahme(fs.letzte_tage(w), []) == "deutlich" and len(fs.letzte_tage(w)) < 1000,
   "Gelb-Zunahme fällt auch bei 5 Minuten Intervall auf")

# Alles auf Standard je Sensor
for sensor, soll in (("OV5640", 2), ("OV3660", fs.STANDARD["bild_saettigung"])):
    kam = neu(bild_saettigung=1)
    fs.json_schreiben(kam.ordner / "kamera_info.json", {"sensor": sensor})
    vorher = fs.kamera_info().get("sensor")
    fs.alles_auf_standard()
    ok(vorher == sensor and fs.lade_config()["bild_saettigung"] == soll and not fs.angepasste_einstellungen(fs.lade_config()),
       f"Alles auf Standard: Startwert passend zum Sensor {sensor}")

# Ungültige Formulare
neu()
c = fs.lade_config()
werte = fs.form_werte(c, {"anzahl": ["50000"], "blatt_abweichung": ["abc"], "intervall_minuten": ["15"], "name": ["X"]})
ok(len(werte["pflanzen"]) == fs.MAX_PFLANZEN, "Pflanzenzahl aus dem Formular ist begrenzt")
ok(werte["blatt_abweichung"] == c["blatt_abweichung"] and werte["intervall_minuten"] == 15 and werte["name"] == "X",
   "Unsinn in Zahlenfeldern wird nicht übernommen, der Rest schon")

# Geheimnisse und Tempo
ok("enc1:b" not in str(fs.aenderungen_vergleich({"konten": [{"id": "a", "ntfy": "enc1:a"}]},
                                                 {"konten": [{"id": "a", "ntfy": "enc1:b"}]})),
   "ntfy-Adresse erscheint nicht im Änderungsprotokoll")
c = fs.lade_config()
fs.klima_ziel(c)
t0 = time.perf_counter()
for _ in range(100):
    fs.klima_ziel(c)
ok(time.perf_counter() - t0 < 0.5, "Richtwerte lesen nicht jedes Mal alle Profile neu")

# Pentest Dezember 2026
class Umleiter(BaseHTTPRequestHandler):
    pfade = []

    def do_GET(self):
        self.pfade.append(self.path)
        self.send_response(302 if self.path == "/start" else 200)
        self.send_header("Location", "/relay/0?turn=on")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def log_message(self, *a):
        pass


server = ThreadingHTTPServer(("127.0.0.1", 0), Umleiter)
threading.Thread(target=server.serve_forever, daemon=True).start()
try:
    fs.url_ohne_umleitung(f"http://127.0.0.1:{server.server_port}/start", 5)
    code = 200
except urllib.error.HTTPError as e:
    code = e.code
try:
    fs.kamera_anfrage({"kamera_url": f"http://127.0.0.1:{server.server_port}"}, "/start", 5)
    kamera = "gefolgt"
except fs.KameraHttpFehler:
    kamera = "abgelehnt"
server.shutdown()
ok(code == 302 and kamera == "abgelehnt" and set(Umleiter.pfade) == {"/start"},
   "Weiterleitungen von ntfy-Servern und Kameras werden nicht befolgt")

senden, frei = [], threading.Event()
fs.ntfy_senden = lambda *a: (senden.append(a), frei.wait(5))
for _ in range(20):
    fs.ntfy_testen("k1", "https://ntfy.example/x")
time.sleep(0.2)
ok(len(senden) == 1 and socket.gethostname() not in str(senden), "Testnachricht: je Konto nur eine gleichzeitig, ohne Rechnernamen")
frei.set()

M = "multipart/form-data; boundary=----abc"
teil = lambda kopf, inhalt: b"------abc\r\nContent-Disposition: form-data; " + kopf + b"\r\n\r\n" + inhalt + b"\r\n"
bild = bytes(range(256)) * 4 + b"\r\n\r\n--ab"
felder, dateien = fs.multipart_lesen(M, teil('name="text"'.encode(), "Grüße\r\nZeile 2".encode())
                                     + teil('name="f"; filename="Blüte; a.jpg"\r\nContent-Type: image/jpeg'.encode(), bild)
                                     + teil(b'name="leer"; filename=""', b"") + b"------abc--\r\n")
ok(felder == {"text": ["Grüße\r\nZeile 2"]} and dateien == [("Blüte; a.jpg", bild)], "Datei-Upload wird richtig zerlegt")


def ungueltig(daten, typ=M):
    try:
        fs.multipart_lesen(typ, daten)
    except ValueError:
        return True
    return False


ok(ungueltig(teil(b'name="a"', b"") * 1000 + b"------abc--") and ungueltig(b"Unsinn\n" * 100)
   and ungueltig(teil(b'name="a"', b"x")) and ungueltig(b"", "multipart/form-data"),
   "Uploads mit zu vielen Teilen oder ohne Ende werden abgelehnt")
ok(fs.upload_grenze("/k/kamera-1/tagebuch") == 60_000_000 and fs.upload_grenze("/konto/abmelden_alle") == fs.POST_MAX_BYTES,
   "Große Uploads nur auf den Seiten dafür")

neu()
ok("UNSINN" not in fs.kamera_diagnose_html(fs.P(), {"quelle": "diagnose", "uptime_s": "UNSINN", "temp": [1]})
   .replace("&#x27;UNSINN&#x27;", ""), "Unsinn in der Diagnose einer Kamera legt die Geräte-Seite nicht lahm")
n = len(list(fs.SICHERUNG_ORDNER.glob("*.zip")))
fs.alles_auf_standard()
threads = [threading.Thread(target=fs.sicherung_anlegen) for _ in range(4)]
[x.start() for x in threads]
[x.join() for x in threads]
zips = list(fs.SICHERUNG_ORDNER.glob("*.zip"))
ok(fs.alles_auf_standard() == (0, None) and all(zipfile.is_zipfile(z) for z in zips) and len(zips) >= n + 4
   and not list(fs.SICHERUNG_ORDNER.glob("*.tmp")), "Gleichzeitige Sicherungen stören sich nicht, ohne Änderung keine neue")

# Maßstab nach dem Umhängen: selbst umgehängt = nur Hinweis in der App, automatisch erkannt = Telegram
gesendet = []
fs.nachricht_verteilen = lambda art, *a, **k: gesendet.append(art)
for automatisch, erwartet in ((None, []), ("bewegung", ["einmessen"])):
    kam = neu()
    gesendet.clear()
    um = JETZT - timedelta(hours=1)
    fs.speichere_positionen([dict({"seit": um.isoformat(), "notiz": "", "punkte": [[0.5, 0.5]]},
                                  **({"automatisch": automatisch} if automatisch else {}))])
    fs.schreibe_messungen([messung(um - timedelta(minutes=m), 28) for m in (3, 2, 1)]
                          + [messung(um + timedelta(minutes=m), 11.6) for m in (1, 2, 3)])
    fs.einmessen_melden()
    w = [x for x in fs.lade_warnungen()["liste"] if x["offen"]]
    ok(len(w) == 1 and w[0]["schluessel"] == "warn.massstab_kleiner" and gesendet == erwartet,
       f"Maßstab nach Umhängen ({automatisch or 'selbst'}): Hinweis „kleiner“, Telegram {erwartet or 'nein'}")

# Module: gegenseitiges „kann“ ist kein Kreis, „braucht“ lädt immer zuerst (kamera/freecam standen auf „Fehler“)
r, kreis = fs.modul_reihenfolge({"kamera": {"kann": {"freecam": ""}}, "freecam": {"braucht": {"kamera": ""}},
                                 "a": {"kann": {"b": ""}}, "b": {"kann": {"a": ""}}})
ok(not kreis and sorted(r) == ["a", "b", "freecam", "kamera"] and r.index("kamera") < r.index("freecam"),
   f"Module: „kann“ macht keinen Kreis, „braucht“ lädt zuerst {r}")
r, kreis = fs.modul_reihenfolge({"x": {"braucht": {"y": ""}}, "y": {"braucht": {"x": ""}}, "z": {}})
ok(r == ["z"] and kreis == {"x", "y"}, "Module: gegenseitiges „braucht“ ist ein Kreis")

# ------------------------------------------------------------------ Prüfung nach dem modularen Umbau (19.12.2026)
# Git darf Module nie umwandeln (CRLF unter Windows → keine Signatur passt mehr → alle Kern-Module aus)
ga = (WURZEL / ".gitattributes").read_text(encoding="utf-8").splitlines()
ok("module/** -text" in ga and not any(b"\r\n" in f.read_bytes() for f in (WURZEL / "module").rglob("*.py")),
   "Module: Zeilenenden bleiben unverändert (.gitattributes)")

# Verbund: Freecam-Fotos bleiben auf der Server-Kamera, solange das Modul „freecam“ aus ist
foto = io.BytesIO()
fs.Image.new("RGB", (64, 48), (90, 120, 60)).save(foto, "JPEG")
foto = foto.getvalue()
merk = {n: getattr(fs, n) for n in ("kamera_anfrage", "verbund_rolle", "verbund_selbst", "verbund_kamera", "firmware_nr", "modul_an",
                                    "verbund_foto_verarbeiten")}
kam = neu()
(D / "config.json").write_text(json.dumps({"web_port": 1, "kameras": [
    {"id": "kamera-1", "name": "Server", "kamera_url": "http://127.0.0.1:9"},
    {"id": "kamera-2", "name": "Frei", "kamera_url": "http://frei.local", "modus": "frei"}]}))
frei_kam = fs.KAMERAS["kamera-2"] = fs.Kamera("kamera-2")
aus, rufe, geholt, liste = {"freecam"}, [], [], [{"n": "V00000007-frei.jpg", "k": "frei", "t": int(time.time()) - 3600, "g": len(foto), "q": "p"}]


def falsche_anfrage(cfg, pfad, *a, **kw):
    rufe.append(pfad)
    if pfad.startswith("/verbund/liste"):
        ab = int(pfad.split("ab=")[1]) if "ab=" in pfad else 0
        return json.dumps({"id": "x", "anzahl": len(liste), "fotos": [f for f in liste if int(f["n"][1:9]) >= ab]}).encode()
    if pfad.startswith("/verbund/loeschen"):
        liste.clear()
    return foto


for n, f in (("kamera_anfrage", falsche_anfrage), ("verbund_rolle", lambda *a: 1), ("firmware_nr", lambda x: 99),
             ("verbund_kamera", lambda n: frei_kam), ("modul_an", lambda m: m not in aus),
             ("verbund_foto_verarbeiten", lambda *a: geholt.append(a[3]) or True)):
    setattr(fs, n, f)
for selbst in (False, True):
    fs.verbund_selbst = lambda: selbst
    fs.puffer_zustand_merken(verbund_id="x", verbund_bis=0, verbund_offen=0)
    liste[:] = [{"n": "V00000007-frei.jpg", "k": "frei", "t": int(time.time()) - 3600, "g": len(foto), "q": "p"}]
    aus.add("freecam"), rufe.clear(), geholt.clear()
    n = fs.verbund_abholen(fs.lade_config())
    ok(n == 0 and not any("loeschen" in r or "/foto" in r for r in rufe) and liste,
       f"Verbund ({'selbstständig' if selbst else 'Notfall'}): Freecam-Foto bleibt liegen, solange das Modul aus ist")
    fs.puffer_zustand_merken(verbund_bis=20 if selbst else 0)        # inzwischen kamen neuere Fotos anderer Kameras
    aus.clear()
    ok(fs.verbund_abholen(fs.lade_config()) == 1 and geholt == ["V00000007-frei.jpg"], "… und wird danach geholt")
for n, f in merk.items():
    setattr(fs, n, f)
fs.KAMERAS.pop("kamera-2")

fs._konto.set({"id": "k1", "rolle": "chef", "name": "", "benutzer_hash": ""})      # sonst blendet seite() alle Formulare aus
# Grow ohne Kamera: Abschließen sichert Tagebuch und Klima, der nächste Grow fängt leer an, Fortsetzen holt alles zurück
beginn = (JETZT - timedelta(days=5)).isoformat()
kam = neu(kamera_url="", grow_start=beginn, grow_name="Ohne")
t = (JETZT - timedelta(days=2)).isoformat()
fs.json_schreiben(kam.tagebuch, {"eintraege": [{"id": "t1", "zeit": t, "text": "gegossen", "pflanzen": [1], "fotos": []}]})
fs.json_schreiben(kam.klima, {"eintraege": [{"id": "k1", "zeit": t, "temp": 24, "rlf": 60, "pflanze": 0, "quelle": "manuell"}]})
name = fs.grow_abschliessen("Ohne")
g = [x for x in fs.grows_liste() if not x["laufend"]]
ok(name and len(g) == 1 and g[0]["von"] == beginn[:10] and g[0]["tage"] == 6 and not kam.tagebuch.exists(),
   f"Grow ohne Kamera: abgeschlossen und im Archiv ({name})")
ok("grow_loeschen" in fs.seite_grows() and "/grow.csv" not in fs.seite_grows(), "… auf der Grows-Seite, ohne leere CSV")
fs.grow_fortsetzen(name)
ok(fs.lade_config()["grow_laeuft"] and fs.lade_config()["grow_start"] == beginn and "gegossen" in kam.tagebuch.read_text()
   and "k1" in kam.klima.read_text() and not (kam.grows / name).exists(), "… und lässt sich fortsetzen")
kam = neu(kamera_url="", grow_start=beginn)
for f in (kam.tagebuch, kam.klima):
    f.unlink(missing_ok=True)
ok(fs.grow_abschliessen("Leer") is None, "Grow ganz ohne Daten: kein leerer Archiv-Eintrag")

# Update: nur das echte Repository, beim Konto oder nach dem Umzug bei der Organisation
echt_json = fs.github_json
try:
    for name, besitzer, nr, gut in (("artetremo-cell/floraspec", 286244923, fs.REPO_ID, True), ("floraspec-app/floraspec", 370893325, fs.REPO_ID, True),
                                    ("floraspec-app/floraspec", 286244923, fs.REPO_ID, False), ("artetremo-cell/floraspec", 1, fs.REPO_ID, False),
                                    ("fremd/floraspec", 370893325, fs.REPO_ID, False), ("floraspec-app/floraspec", 370893325, 5, False)):
        fs.github_json = lambda pfad: {"id": nr, "full_name": name, "owner": {"id": besitzer}}
        try:
            fs.repo_pruefen()
            durch = True
        except ValueError:
            durch = False
        ok(durch == gut, f"Update-Quelle {name} (Besitzer {besitzer}, Nr. {nr}): {'erlaubt' if gut else 'abgelehnt'}")
finally:
    fs.github_json = echt_json

# module.json mit falschen Typen darf den Start nicht verhindern
vorher = fs.MODUL_ZUSTAND.read_text() if fs.MODUL_ZUSTAND.exists() else None
for inhalt in ({"module": {"kamera": None, "brand": "x", "demo": {"an": False}}}, [], {"module": []}):
    fs.json_schreiben(fs.MODUL_ZUSTAND, inhalt)
    ok(all(isinstance(e, dict) for e in fs.modul_zustand()["module"].values()), f"module.json {str(inhalt)[:40]} → brauchbarer Zustand")
fs.MODUL_ZUSTAND.unlink() if vorher is None else fs.MODUL_ZUSTAND.write_text(vorher)

# Beschädigtes oder fremdes installiertes Modul verdrängt nie das mitgelieferte offizielle
m = lambda v, stufe, **k: {"steckbrief": {"version": v, "api": fs.MODUL_API, **k}, "vertrauen": {"stufe": stufe}, "fehler": ""}
ok(not fs._verdraengt(m("9.0.0", "fremd"), m("1.0.0", "offiziell")) and not fs._verdraengt(m("9.0.0", "offiziell", api="9.9"), m("1.0.0", "offiziell"))
   and fs._verdraengt(m("1.0.1", "offiziell"), m("1.0.0", "offiziell")) and not fs._verdraengt(m("1.0.0", "offiziell"), m("1.0.0", "offiziell")),
   "Module: nur ein brauchbares offizielles mit höherer Version ersetzt das mitgelieferte")

# Pakete: Sicherheit (brand) braucht die Kamera – sie geht mit an; wartende Module gelten nicht als gewählt
merk = dict(fs.MODULE)
geschaltet = {}
echt_aendern, fs.modul_zustand_aendern = fs.modul_zustand_aendern, lambda mid, **w: geschaltet.update({mid: w["an"]})
try:
    for st_kamera, st_brand, wahl, soll in (("an", "an", {"sicherheit"}, {}), ("aus", "abhaengig", {"sicherheit"}, {"kamera": True}),
                                            ("aus", "abhaengig", set(), {}), ("an", "an", set(), {"kamera": False, "brand": False})):
        fs.MODULE.clear()
        fs.MODULE.update({mid: {"status": s, "steckbrief": {"name": mid, "pakete": [p], "braucht": b}} for mid, s, p, b in (
            ("kamera", st_kamera, "kamera", {}), ("brand", st_brand, "sicherheit", {"kamera": ""}))})
        geschaltet.clear()
        fs.pakete_waehlen(wahl)
        ok(geschaltet == soll, f"Pakete {sorted(wahl) or 'keine'} bei kamera={st_kamera}, brand={st_brand} → {geschaltet or 'nichts geändert'}")
    ok(fs.modul_gebraucht_von("kamera") == ["brand"] and fs.modul_braucht("brand") == ["kamera"], "Module: wer braucht wen")
finally:
    fs.modul_zustand_aendern = echt_aendern
    fs.MODULE.clear()
    fs.MODULE.update(merk)

# OV5640 ohne Fokusmotor: abwählbar, danach keine Linsen-Befehle mehr; ein erfolgloser Suchlauf trägt es selbst ein
kam = neu(fokus_modus="manuell", fokus_wert=300)
fs.json_schreiben(kam.ordner / "kamera_info.json", {"sensor": "OV5640", "af": 1, "firmware": "floraspec-17"})
ok(fs.fokus_moeglich() and "fokus" in fs.belichtung_soll(fs.lade_config()) and 'name="fokus_wert"' in fs.seite_schaerfe(), "Fokusmotor: erst einmal möglich")
fs.fokus_post({"aktion": ["motor"], "motor": ["nein"]})
ok(not fs.fokus_moeglich() and "fokus" not in fs.belichtung_soll(fs.lade_config()) and fs.lade_config()["fokus_modus"] == "aus"
   and 'name="fokus_wert"' not in fs.seite_schaerfe() and 'value="ja"' in fs.seite_schaerfe(), "Fokusmotor abgewählt: kein Autofokus, keine Linsen-Befehle")
fs.fokus_post({"aktion": ["motor"], "motor": ["ja"]})
ok(fs.fokus_moeglich(), "Fokusmotor: lässt sich zurücknehmen")
echt_lauf = fs.autofokus_lauf


def ohne_motor(*a, **k):
    raise fs.KeinFokusmotor("kein Motor")


fs.autofokus_lauf = ohne_motor
cfg = {**fs.lade_config(), "fokus_modus": "auto"}
fs.fokus_automatisch(cfg)
fs.autofokus_lauf = echt_lauf
ok(fs.lade_config()["fokus_motor"] == "nein" and cfg["fokus_modus"] == "aus", "Suchlauf ohne Unterschied: als „ohne Motor“ eingetragen")

# Zweiter Sprung, während die Warnung zum ersten noch offen ist: eigene Warnung, Nachtragen schlägt den zweiten vor
neu(sprung_warnung_prozent=25)
echt_nach, fs.nachmessen_planen = fs.nachmessen_planen, lambda *a: None
fotos_ = []
for min_, f_ in ((300, 22.2), (270, 22.1), (240, 22.1), (210, 15.0), (200, 15.1), (170, 15.1), (140, 15.1), (110, 7.7),
                 (100, 7.7), (70, 7.6)):
    z_ = JETZT - timedelta(minutes=min_)
    fotos_.append(messung(z_, f_))
    fs.schreibe_messungen(fotos_)
    ms_ = fs.lese_messungen()
    fs.korrigiere(ms_)
    fs.flaeche_ausreisser_pruefen(fs.lade_config(), ms_, ms_[-1], z_)
fs.nachmessen_planen = echt_nach
spr = [(w["werte"]["vorher"], w["werte"]["jetzt"]) for w in fs.offene_warnungen() if w["art"] == "sprung"]
ok(spr == [("22.10", "15.10"), ("15.10", "7.70")], f"zwei Sprünge, zwei Warnungen, keine doppelt ({spr})")
ok(fs.beschnitt_vorschlag() == ((JETZT - timedelta(minutes=140) + timedelta(seconds=1)).isoformat(),
                                (JETZT - timedelta(minutes=110)).isoformat()),
   f"Nachtragen schlägt den letzten Sprung vor ({fs.beschnitt_vorschlag()})")

# Unlesbare config.json: klare Meldung statt Absturz mit Fehlerspur, Datei bleibt unangetastet
D2 = Path(tempfile.mkdtemp(prefix="floraspec-kaputt-"))
(D2 / "config.json").write_text('{"kameras": [', encoding="utf-8")
r = subprocess.run([sys.executable, str(WURZEL / "floraspec.py")], capture_output=True, text=True, encoding="utf-8", timeout=60,
                   env=dict(os.environ, FLORASPEC_DATEN=str(D2), FLORASPEC_BILDER=str(D2 / "bilder"), PYTHONIOENCODING="utf-8"))
ok(r.returncode == 2 and "Traceback" not in r.stdout + r.stderr and "sicherungen" in r.stdout
   and (D2 / "config.json").read_text(encoding="utf-8") == '{"kameras": [', "kaputte config.json: verständliche Meldung, nichts überschrieben")

print()
if FEHLER:
    print(f"{len(FEHLER)} FEHLER")
    sys.exit(1)
print("Alles in Ordnung.")
