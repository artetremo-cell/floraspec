#!/usr/bin/env python3
"""Workspaces: Datenumzug, Brücke zu den Kamera-Einträgen, Durchgänge, Messwert-Speicher (ohne Webserver und Kamera).

    python3 tests/workspaces_test.py
"""
import copy
import json
import os
import shutil
import sys
import tempfile
from datetime import datetime, timedelta
from pathlib import Path

WURZEL = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(WURZEL))
D = Path(tempfile.mkdtemp(prefix="floraspec-workspaces-"))
os.environ["FLORASPEC_DATEN"] = str(D)
os.environ["FLORASPEC_BILDER"] = str(D / "bilder")

import modulquelle  # noqa: E402
modulquelle.bereitstellen(os.environ["FLORASPEC_DATEN"])
import floraspec as fs  # noqa: E402

FEHLER = []
JETZT = datetime.now().replace(microsecond=0)
fs.desktop_meldung = lambda *a, **k: None
fs.sprachen_laden()


def ok(b, text):
    print(("ok    " if b else "FEHLER") + "  " + text)
    if not b:
        FEHLER.append(text)


def datei():
    return json.loads((D / "config.json").read_text(encoding="utf-8"))


def kam(i):
    return next(e for e in datei()["kameras"] if e["id"] == i)


def cfg(i):
    return fs.mit_kamera(fs.KAMERAS[i], fs.lade_config)


def setzen(i, **werte):
    def innen():
        c = fs.lade_config()
        c.update(werte)
        fs.speichere_config(c)
    fs.mit_kamera(fs.KAMERAS[i], innen)


def aufbau(kameras, **mehr):
    shutil.rmtree(D / "daten", ignore_errors=True)
    fs._db_bereit.clear()
    fs.DATEN.mkdir(parents=True)
    (D / "config.json").write_text(json.dumps({"web_port": 1, "kameras": kameras, **mehr}), encoding="utf-8")
    fs.KAMERAS.clear()
    for e in kameras:
        fs.KAMERAS[e["id"]] = fs.Kamera(e["id"])


K1 = {"id": "kamera-1", "name": "rechts", "kamera_url": "", "grow_laeuft": True, "grow_start": "2026-12-10T01:00:00",
      "grow_name": "Eins", "phase": "wachstum", "profil": "", "licht_an": "00:00", "licht_stunden": 24, "standort": "innen",
      "pflanzen": [{"name": "Lucy", "art": "tomate"}], "archiv_ordner": str(D / "a1"), "koordinaten": "50, 8"}
K2 = {"id": "kamera-2", "name": "links", "kamera_url": "", "grow_laeuft": True, "grow_start": "2026-12-11T02:00:00",
      "grow_name": "Zwei", "phase": "bluete", "profil": "", "licht_an": "06:00", "licht_stunden": 18, "standort": "innen",
      "pflanzen": [{"name": "Yuna", "art": "basilikum"}], "archiv_ordner": str(D / "a2")}
K3 = {"id": "kamera-3", "name": "Detail", "kamera_url": "", "modus": "frei", "zusatz_zu": "kamera-1", "grow_laeuft": False,
      "licht_an": "09:00", "archiv_ordner": str(D / "a3")}

# ---------------------------------------------------------------- Umzug
aufbau(copy.deepcopy([K3, K1, K2]))
alt_grow = fs.KAMERAS["kamera-1"].grows / "Alt"
alt_grow.mkdir(parents=True)
(alt_grow / "klima.json").write_text(json.dumps({"eintraege": [
    {"id": "x", "zeit": "2026-06-01T12:00:00", "temp": 20.0, "rlf": 50.0, "pflanze": 0, "quelle": "manuell"}]}))
(alt_grow / "grow.json").write_text(json.dumps({"pflanzen": [{"name": "Alte"}]}))
(fs.KAMERAS["kamera-1"].ordner / "klima.json").write_text(json.dumps({"eintraege": [
    {"id": "y", "zeit": "2026-12-12T12:00:00", "temp": 24.5, "rlf": 55.0, "pflanze": 1, "quelle": "manuell"}]}))
vorher = {e["id"]: e for e in fs.lade_gesamt()["kameras"]}
fs.workspaces_umziehen()
d = datei()
ok(d["datenversion"] == 2 and len(d["workspaces"]) == 2, "Umzug: zwei Workspaces für zwei Hauptkameras")
ok(kam("kamera-3")["workspace"] == kam("kamera-1")["workspace"], "Zusatzkamera kommt in den Workspace ihres Durchgangs")
ok(not any(f in e for e in d["kameras"] for f in fs.WS_FELDER + ("pflanzen",)), "Ort/Licht/Pflanzen stehen nicht mehr bei der Kamera")
w1 = next(w for w in d["workspaces"] if w["id"] == kam("kamera-1")["workspace"])
ok(w1["name"] == "rechts" and w1["licht_stunden"] == 24 and w1["durchgang"]["start"] == K1["grow_start"], "Workspace hat Name, Licht, Durchgang")
ok(w1["pflanzen"][0]["id"].startswith("p-") and w1["pflanzen"][0]["name"] == "Lucy", "Pflanze hat eine feste id")
for i in ("kamera-1", "kamera-2"):
    c = cfg(i)
    ok(all(c[k] == v for k, v in vorher[i].items() if k != "pflanzen") and c["pflanzen"][0]["name"] == vorher[i]["pflanzen"][0]["name"],
       f"{i}: lade_config liefert nach dem Umzug dieselben Werte")
ok(cfg("kamera-3")["licht_an"] == "00:00", "Zusatzkamera nutzt den Lichtplan ihres Durchgangs")
ok(d.get("workspaces_frage") is True, "Umzug merkt die Frage, welche Kameras zusammengehören")
ok(len(list(fs.SICHERUNG_ORDNER.glob("*.zip"))) == 1, "Sicherung vor dem Umzug")
stand = (D / "config.json").read_bytes()
fs.workspaces_umziehen()
ok((D / "config.json").read_bytes() == stand, "zweiter Umzug ändert nichts")
roh = fs.lade_gesamt()
fs.speichere_gesamt(roh)
ok(json.loads(stand) == datei(), "Laden + Speichern ohne Änderung: Datei bleibt inhaltlich gleich")

# ---------------------------------------------------------------- Messwerte
fs.messwerte_uebernehmen()
ws1, ws2 = kam("kamera-1")["workspace"], kam("kamera-2")["workspace"]
r = fs.messreihen(ws1)
pid = datei()["workspaces"][0]["pflanzen"][0]["id"] if datei()["workspaces"][0]["id"] == ws1 else datei()["workspaces"][1]["pflanzen"][0]["id"]
ok({(x["groesse"], x["pflanze"]) for x in r} == {("temp", ""), ("rlf", ""), ("temp", pid), ("rlf", pid)},
   "Klima aus Archiv und laufendem Durchgang übernommen, Pflanze über feste id")
fs.mit_kamera(fs.KAMERAS["kamera-1"], fs.klima_eintragen, 26, 60)
ok(fs.messwert_aktuell(ws1, "temp")["wert"] == 26.0, "neuer Klimawert steht sofort im Messwert-Speicher")
eid = fs.mit_kamera(fs.KAMERAS["kamera-1"], fs.lade_klima)[-1]["id"]
fs.mit_kamera(fs.KAMERAS["kamera-1"], fs.klima_loeschen, eid)
haupt = fs.hauptreihe(ws1, "temp")
ok([w for _, w in fs.messwert_verlauf(haupt["id"])] == [20.0], "gelöschter Wert verschwindet, Archivwert bleibt")
setzen("kamera-1", boden_trocken_mv=2200, boden_nass_mv=900, boden_sensor_pflanze=1)
fs.mit_kamera(fs.KAMERAS["kamera-1"], fs.boden_eintragen, 1550)
b = fs.hauptreihe(ws1, "boden")
ok(b and round(b["wert"]) == 50 and b["pflanze"] == pid, "Bodenfeuchte in % an der Pflanze")
fs.messwert_eintragen(ws2, "temp", 21.25, "test", name="Fühler", zeit=JETZT - timedelta(minutes=30))
ok(fs.messwert_aktuell(ws2, "temp", 60)["name"] == "Fühler" and fs.messwert_aktuell(ws2, "temp", 10) is None, "Modul-Messwert, Alter geprüft")
for falsch in (float("nan"), "abc"):
    try:
        fs.messwert_eintragen(ws2, "temp", falsch, "test")
        ok(False, f"{falsch} abgelehnt")
    except ValueError:
        ok(True, f"{falsch} abgelehnt")
(fs.MESSWERTE_DB).write_bytes(b"kaputt" * 500)
fs._db_bereit.clear()
fs.messwerte_uebernehmen()
ok(fs.hauptreihe(ws1, "temp") is not None and list(fs.DATEN.glob("messwerte.db.kaputt*")), "kaputter Speicher: beiseite und neu aufgebaut")

# ---------------------------------------------------------------- Änderungen über die Brücke
setzen("kamera-1", licht_an="08:00", kamera_warnung_minuten=90)
ok(datei()["workspaces"][[w["id"] for w in datei()["workspaces"]].index(ws1)]["licht_an"] == "08:00" and cfg("kamera-3")["licht_an"] == "08:00",
   "Lichtplan über die Kamera geändert → gilt im ganzen Workspace")
ok(cfg("kamera-2")["licht_an"] == "06:00" and kam("kamera-1")["kamera_warnung_minuten"] == 90, "anderer Workspace unberührt, Gerätewert bei der Kamera")
alt_c = cfg("kamera-3")
fs.workspace_aendern(ws1, lambda w, roh: w.update(licht_an="10:00"))
ok(cfg("kamera-1")["licht_an"] == "10:00", "Änderung am Workspace kommt bei der Kamera an")
alt_c["frei_tage"] = 5
fs.mit_kamera(fs.KAMERAS["kamera-3"], fs.speichere_config, alt_c)
ok(cfg("kamera-1")["licht_an"] == "10:00" and cfg("kamera-3")["frei_tage"] == 5, "veralteter Stand einer Kamera überschreibt den Workspace nicht")
setzen("kamera-1", pflanzen=[{"name": "Lucy 2", "art": "tomate"}])
ok(cfg("kamera-1")["pflanzen"][0]["id"] == pid, "Pflanze umbenannt: id bleibt")

# ---------------------------------------------------------------- Zusammenlegen
fs.workspaces_gruppieren({"kamera-1": "a", "kamera-2": "a"})
d = datei()
ok(len(d["workspaces"]) == 1 and "workspaces_frage" not in d, "zusammengelegt: ein Workspace, Frage erledigt")
w = d["workspaces"][0]
ok({p["name"] for p in w["pflanzen"]} == {"Lucy 2", "Yuna"} and w["durchgang"]["start"] == K1["grow_start"], "beide Pflanzen, ein Durchgang mit frühestem Start")
ok(cfg("kamera-1")["pflanzen"][0]["name"] == "Lucy 2" and cfg("kamera-2")["pflanzen"][0]["name"] == "Yuna", "jede Kamera sieht ihre Pflanze")
ok(cfg("kamera-1")["phase"] == "wachstum" and cfg("kamera-2")["phase"] == "bluete", "abweichende Phase bleibt bei der Pflanze")
ok(cfg("kamera-2")["licht_an"] == "10:00", "Licht gilt wie im Ziel-Workspace")
ok(any(x["name"] == "Fühler" or x["quelle"] == "test" for x in fs.messreihen(ws1)) is False and fs.messreihen(ws1), "Messwerte der Kameras ziehen mit")
setzen("kamera-2", phase="endbluete")
ok(cfg("kamera-1")["phase"] == "wachstum" and cfg("kamera-2")["phase"] == "endbluete", "Phase je Pflanze änderbar")

# ---------------------------------------------------------------- Abschließen
fs.durchgang_abschliessen(ws1, "Fertig")
d = datei()
w = d["workspaces"][0]
ok("durchgang" not in w and not any(e.get("grow_laeuft") for e in d["kameras"]), "Abschließen beendet den Durchgang an allen Kameras")
ok(len(w["archiv"]) == 1 and w["archiv"][0]["name"] == "Fertig" and len(w["archiv"][0]["pflanzen"]) == 2, "ein Archiv-Eintrag mit beiden Pflanzen")
alte = {p["id"] for p in w["pflanzen"]}
setzen("kamera-1", pflanzen=[{"name": "Neu", "art": "tomate"}], einrichtung="ausrichten", grow_name="Zweiter")
setzen("kamera-1", grow_laeuft=True, einrichtung="", grow_start=fs._jetzt_text())
ok(cfg("kamera-1")["pflanzen"][0]["id"] not in alte and datei()["workspaces"][0]["durchgang"]["start"] == cfg("kamera-1")["grow_start"],
   "neuer Durchgang: neue Pflanzen-id und neuer Start")

# ---------------------------------------------------------------- ohne Kamera
wid = fs.workspace_anlegen("Beet", "beet", "aussen")
fs.durchgang_starten(wid, "Sommer", [{"name": "Salat", "art": "salat"}])
w = fs.lade_workspace(wid)
ok(w["durchgang"]["eigen"] and w["pflanzen"][0]["name"] == "Salat" and w["grow_name"] == "Sommer", "Durchgang ohne Kamera")
fs.speichere_gesamt(fs.lade_gesamt())
ok(fs.lade_workspace(wid)["durchgang"], "… überlebt fremdes Speichern")
for fn, args, text in ((fs.workspace_loeschen, (wid,), "Löschen bei laufendem Durchgang"), (fs.workspace_anlegen, ("beet",), "doppelter Name"),
                       (fs.workspace_anlegen, ("a\u202eb",), "unsichtbare Zeichen im Namen"), (fs.durchgang_starten, (wid, "", [{"name": "x"}]), "zweiter Durchgang")):
    try:
        fn(*args)
        ok(False, text + " abgelehnt")
    except ValueError:
        ok(True, text + " abgelehnt")
fs.durchgang_abschliessen(wid)
fs.workspace_loeschen(wid)
neu = fs.workspace_anlegen("Beet 2")
ok(neu != wid and not fs.zeitleiste(neu), "gelöschte Nummer wird nie wieder vergeben")

# ---------------------------------------------------------------- trennen, Kamera löschen
ziel = fs.kamera_in_workspace("kamera-2", "neu")
ok(cfg("kamera-2")["workspace"] == ziel != ws1 and len(datei()["workspaces"]) == 3, "Kamera wieder in eigenen Workspace getrennt")
fs.kamera_loeschen("kamera-2", grow_verwerfen=True)
ok(not any(w["id"] == ziel for w in datei()["workspaces"]), "automatischer Workspace verschwindet mit seiner Kamera")
ok(any(w["id"] == neu for w in datei()["workspaces"]), "von Hand angelegter leerer Workspace bleibt")

# ================================================================ Funde der Prüfung vom 2026-12-19
KX = [dict(copy.deepcopy(K1)), dict(copy.deepcopy(K2))]


def frisch(**mehr):
    aufbau(copy.deepcopy(KX), **mehr)
    fs.workspaces_sicherung()
    fs.workspaces_umziehen()
    fs.messwerte_uebernehmen()
    return kam("kamera-1")["workspace"], kam("kamera-2")["workspace"]


def klima(i, *werte):
    for zeit, t in werte:
        fs.mit_kamera(fs.KAMERAS[i], lambda: fs.speichere_klima(fs.lade_klima() + [
            {"id": zeit, "zeit": zeit, "temp": t, "rlf": 50.0, "pflanze": 0, "quelle": "manuell"}]))


def db_kaputt(an):
    if an:
        fs._mit_db_echt = fs._mit_db
        def wirft(*a):
            raise fs.sqlite3.OperationalError("database or disk is full")
        fs._mit_db = wirft
    else:
        fs._mit_db = fs._mit_db_echt


# Speicher nicht beschreibbar: Abschließen, Löschen, Umhängen laufen trotzdem durch und werden nachgeholt
w1, w2 = frisch()
klima("kamera-1", ("2026-12-12T10:00:00", 20.0))
db_kaputt(True)
fs.mit_kamera(fs.KAMERAS["kamera-1"], fs.grow_abschliessen, "X")
ok(not kam("kamera-1")["grow_laeuft"], "Speicher voll: Abschließen geht durch")
fs.kamera_in_workspace("kamera-2", w1)
fs.kamera_loeschen("kamera-2", grow_verwerfen=True)
ok("kamera-2" not in fs.KAMERAS and len(datei()["kameras"]) == 1, "Speicher voll: Kamera löschen geht durch")
db_kaputt(False)
ok((fs.DATEN / "messwerte.nachholen").exists(), "… und ist zum Nachholen gemerkt")
fs.messwerte_uebernehmen()
ok(not (fs.DATEN / "messwerte.nachholen").exists(), "… nachgeholt")

# Umzug: ältere config.json, die vorher schon einmal gespeichert wird
aufbau(copy.deepcopy(KX))
fs.workspaces_sicherung()
fs.speichere_gesamt(fs.lade_gesamt())
fs.workspaces_umziehen()
ok(datei().get("workspaces_frage") and datei()["datenversion"] == 2 and (fs.DATEN / "config.vor-workspaces.json").exists(),
   "Umzug mit früherem Speichern: Kopie und Frage sind da")
echt_s = fs.sicherung_anlegen


def platte_voll():
    raise OSError(28, "No space left on device")


fs.sicherung_anlegen = platte_voll
frisch()
ok(datei()["datenversion"] == 2, "volle Sicherung scheitert: FloraSpec startet trotzdem, mit Kopie der Einstellungen")
fs.sicherung_anlegen = echt_s

# Archiv und Zeitleiste ziehen beim Zusammenlegen mit
w1, w2 = frisch()
fs.durchgang_abschliessen(w2, "Alter Grow")
fs.kamera_in_workspace("kamera-2", w1)
ok([a["name"] for a in fs.lade_workspace(w1)["archiv"]] == ["Alter Grow"] and any("Alter Grow" in x["text"] for x in fs.zeitleiste(w1)),
   "Zusammenlegen: früheres Archiv und Zeitleiste bleiben")
# Zusatzkamera: Messreihen ziehen mit
w1, w2 = frisch()
klima("kamera-2", ("2026-12-12T10:00:00", 21.0))
setzen("kamera-2", zusatz_zu="kamera-1", modus="frei")
ok(kam("kamera-2")["workspace"] == w1 and any(r["wert"] == 21.0 for r in fs.messreihen(w1)), "wird Zusatzkamera: Messreihen ziehen mit")
ok(cfg("kamera-2")["pflanzen"] is not None, "Freecam behält eine Pflanzenliste")

# Abweichende Phase/Profil bei neuen Pflanzen, Phase nach dem Ende leer
w1, w2 = frisch()
fs.kamera_in_workspace("kamera-2", w1)
setzen("kamera-2", pflanzen=cfg("kamera-2")["pflanzen"] + [{"name": "Dazu", "art": "basilikum"}], phase="bluete")
ok(cfg("kamera-2")["phase"] == "bluete" and cfg("kamera-1")["phase"] == "wachstum", "neue Pflanze übernimmt die Phase ihrer Kamera")
fs.durchgang_abschliessen(w1, "Erster")
ok(fs.lade_workspace(w1).get("phase") == "" and not cfg("kamera-2")["phase"], "Phase nach dem Ende leer")
# nur eine Kamera startet neu: alte Pflanzen zählen nicht mit
setzen("kamera-1", pflanzen=[{"name": "Neu1"}], einrichtung="ausrichten")
setzen("kamera-1", grow_laeuft=True, einrichtung="", grow_start="2026-12-15T00:00:00")
fs.durchgang_abschliessen(w1, "Zweiter")
ok([p["name"] for p in fs.lade_workspace(w1)["archiv"][-1]["pflanzen"]] == ["Neu1"], "Archiv enthält nur beteiligte Pflanzen")
# Fortsetzen öffnet denselben Eintrag
n = len(fs.lade_workspace(w1)["archiv"])
setzen("kamera-1", grow_laeuft=True, grow_start="2026-12-15T00:00:00", grow_name="Zweiter")
ok(len(fs.lade_workspace(w1)["archiv"]) == n - 1, "Fortsetzen: Durchgang aus dem Archiv wieder geöffnet")

# gelöschte Kamera, Nummer neu vergeben
w1, w2 = frisch()
fs.kamera_in_workspace("kamera-2", w1)
klima("kamera-2", ("2026-12-12T10:00:00", 21.0), ("2026-12-12T11:00:00", 22.0))
fs.kamera_loeschen("kamera-2", grow_verwerfen=True)
roh = fs.lade_gesamt()
roh["kameras"].append({**fs.STANDARD, "id": "kamera-2", "name": "neu", "workspace": w1, "pflanzen": []})
fs.speichere_gesamt(roh)
fs.KAMERAS["kamera-2"] = fs.Kamera("kamera-2")
klima("kamera-2", ("2026-12-13T10:00:00", 30.0))
alle = sorted(w for r in fs.messreihen(w1) if r["groesse"] == "temp" for _, w in fs.messwert_verlauf(r["id"]))
ok(alle == [21.0, 22.0, 30.0], f"neue Kamera mit alter Nummer löscht keine alten Werte {alle}")

# kaputter Archivwert hält nichts auf; Pflanzen ohne id bleiben getrennt
aufbau(copy.deepcopy(KX))
g = fs.KAMERAS["kamera-1"].grows / "Alt"
g.mkdir(parents=True)
(g / "klima.json").write_text(json.dumps({"eintraege": [
    {"id": "a", "zeit": "2026-06-01T12:00:00", "temp": None, "rlf": 50.0, "pflanze": 0}, {"id": "b", "zeit": "unsinn", "temp": 1, "rlf": 2, "pflanze": 0},
    {"id": "c", "zeit": "2026-06-01T13:00:00", "temp": 11.0, "rlf": 50.0, "pflanze": 1}, {"id": "d", "zeit": "2026-06-01T13:00:00", "temp": 12.0, "rlf": 50.0, "pflanze": 2}]}))
(g / "grow.json").write_text(json.dumps({"pflanzen": [{"name": "A"}, {"name": "B"}]}))
fs.workspaces_umziehen()
fs.messwerte_uebernehmen()
alle = sorted(w for r in fs.messreihen(kam("kamera-1")["workspace"]) if r["groesse"] == "temp" for _, w in fs.messwert_verlauf(r["id"]))
ok(alle == [11.0, 12.0], f"kaputter Archivwert übersprungen, Pflanzen ohne id getrennt {alle}")

# ================================================================ Rollen-Grenze (Pentest 2026-12-19)
w1, w2 = frisch()
roh = fs.lade_gesamt()
roh["rollen"] = [{"id": "r1", "name": "Nur 1", "rechte": list(fs.RECHTE), "workspaces": [w1]}, {"id": "r2", "name": "Nur 2", "rechte": [], "workspaces": [w2]}]
roh["konten"] = [{"id": f"k{i}", "benutzer": f"u{i}", "name": f"U{i}", "rolle": r, "hash": "x", "salz": "x"}
                 for i, r in enumerate(("chef", "r1", "r2", "gibtsnicht"))]
fs.speichere_gesamt(roh)
konto = {k["id"]: k for k in fs.lade_konten()}


def als(kid, fn):
    marke = fs._konto.set(konto[kid])
    try:
        return fn()
    finally:
        fs._konto.reset(marke)


ok(als("k1", lambda: list(fs.KAMERAS)) == ["kamera-1"] and len(als("k0", lambda: list(fs.KAMERAS))) == 2, "Rolle sieht nur die Kameras ihres Workspace")
ok(als("k3", lambda: (list(fs.KAMERAS), fs.lade_workspaces())) == ([], []), "Konto mit verschwundener Rolle sieht nichts")
ok(all(not als("k1", lambda: fs.darf_pfad("POST", "/k/kamera-1" + p)) and als("k0", lambda: fs.darf_pfad("POST", "/k/kamera-1" + p)) for p in fs.POST_FUER_ALLE),
   "Pflanzenprofile (gelten für alle) ändert keine begrenzte Rolle")
termin = {"id": "t", "titel": "x", "kamera": "kamera-2", "start": "2027-01-01T10:00"}
ok([k for k in ("k0", "k1", "k2") if fs.termin_fuer(termin, konto[k])] == ["k0", "k2"], "Termin-Nachrichten nur an Konten, die die Kamera sehen")
ok([k["id"] for k in als("k1", lambda: fs.konten_im_kalender(list(konto.values())))] == ["k0", "k1"], "Kalender: fremde Konten nicht auswählbar")
tech = {"telegram": {"arten": list(fs.ALLE_NACHRICHTEN), "arten_stand": 99}}
ok([fs.nachricht_fuer({**konto[k], **tech}, "modul") for k in ("k0", "k1")] == [True, False]
   and fs.nachricht_fuer({**konto["k1"], **tech}, "modul", workspace=w1) and not fs.nachricht_fuer({**konto["k1"], **tech}, "modul", workspace=w2)
   and fs.nachricht_fuer(konto["k1"], "brand", "kamera-2"), "Meldungen folgen der Grenze, Feueralarm geht an alle")

shutil.rmtree(D, ignore_errors=True)
print("ALLES OK" if not FEHLER else f"{len(FEHLER)} FEHLER: " + "; ".join(FEHLER))
sys.exit(1 if FEHLER else 0)
