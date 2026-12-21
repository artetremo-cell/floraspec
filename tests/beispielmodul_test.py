#!/usr/bin/env python3
"""Test des Beispielmoduls beispiele/giessplan (Schritt 10): lädt es wie ein hochgeladenes, bestätigtes fremdes Modul
und spielt alles einmal durch – so merkt man, wenn eine API-Änderung die Vorlage für Entwickler kaputt macht.

    python3 tests/beispielmodul_test.py        (~5 s)
"""
import json
import os
import shutil
import sys
import tempfile
import time
import types
from datetime import date, timedelta
from pathlib import Path

HIER = Path(__file__).resolve().parent
WURZEL = HIER.parent
sys.path.insert(0, str(WURZEL))
D = Path(tempfile.mkdtemp(prefix="floraspec-beispiel-"))
os.environ["FLORASPEC_DATEN"] = str(D)
os.environ["FLORASPEC_BILDER"] = str(D / "bilder")

import modulquelle  # noqa: E402
modulquelle.bereitstellen(os.environ["FLORASPEC_DATEN"])
import floraspec as fs  # noqa: E402

FEHLER = []


def ok(bedingung, text):
    print(("ok    " if bedingung else "FEHLER") + "  " + text, flush=True)
    if not bedingung:
        FEHLER.append(text)


MELDUNGEN = []
fs.benachrichtigen_allgemein = lambda titel, text, art, workspace=None: MELDUNGEN.append((titel, text, workspace))
fs.DATEN.mkdir(parents=True, exist_ok=True)
(D / "config.json").write_text(json.dumps({"kameras": []}), encoding="utf-8")
fs.sprachen_laden()
fs.workspaces_umziehen()
fs.module_laden()          # wie beim Start (danach liest jeder weitere Aufruf die Ordner neu)

quelle = WURZEL / "beispiele" / "giessplan"
de, en = (json.loads((quelle / "sprachen" / f"{l}.json").read_text(encoding="utf-8")) for l in ("de", "en"))
ok(set(de) == set(en), "Beispiel: deutsche und englische Texte vollständig")
ziel = fs.MODUL_INSTALLIERT / "giessplan"
shutil.copytree(quelle, ziel, ignore=shutil.ignore_patterns("__pycache__"))
v = fs.modul_vertrauen(fs.modul_dateien(ziel))
ok(v["stufe"] == "fremd", "unsigniert = fremdes Modul")
fs.module_laden()
ok(fs.MODULE["giessplan"]["status"] == "bestaetigen", "fremdes Modul wartet auf Bestätigung")
fs.modul_bestaetigen("giessplan")
fs.module_laden()
e = fs.MODULE["giessplan"]
ok(e["status"] == "an", f"Beispielmodul läuft nach Bestätigung ({e['fehler']})")

wid = fs.workspace_anlegen("Zelt", "zelt")


def karte():
    return next((k for k in fs.karten_daten() if k["herkunft"] == "giessplan"), None)


def post(pfad, ebene_wid=None, **form):
    voll = f"/w/{ebene_wid}/m/giessplan{pfad}" if ebene_wid else f"/m/giessplan{pfad}"
    r = fs.route_finden("POST", voll)
    return r["fn"](types.SimpleNamespace(form=form, query={}, workspace=ebene_wid))


k = karte()
ok(k and k["ampeln"][0]["stufe"] == "grau" and k["ampeln"][0]["name"] == "Zelt", "Einfache Ansicht: Ampel grau (nie gegossen)")
ok(fs.route_finden("GET", f"/w/{wid}/m/giessplan/") and fs.route_finden("GET", "/m/giessplan/"), "Seiten global + je Workspace")
antwort = post("/gegossen", wid)
ok(isinstance(antwort, fs.Umleitung) and karte()["ampeln"][0]["stufe"] == "gruen", "„Gerade gegossen“ → grün, zurück zur Seite")
ok(any(time.sleep(0.2) or fs.zeitleiste(wid, modul="giessplan") for _ in range(25)), "Eintrag in der Zeitleiste des Workspace")
daten = e["kontext"].daten / "gegossen.json"
daten.write_text(json.dumps({wid: (date.today() - timedelta(days=5)).isoformat()}), encoding="utf-8")
ok(karte()["ampeln"][0]["stufe"] == "rot" and karte()["ampeln"][0]["tun"], "5 Tage her bei Plan 3 → rot mit Hinweis")
erinnern = next(fn for art, fn in e["kontext"]._neu["ereignisse"] if art == "tag")
erinnern({})
ok(not MELDUNGEN, "Erinnerung ab Werk aus: keine Meldung")
post("/einstellungen", tage="7", erinnern="1")
ok(e["kontext"].einstellung("tage") == 7 and karte()["ampeln"][0]["stufe"] == "gruen", "Einstellungen gespeichert (7 Tage → grün)")
post("/einstellungen", tage="999", erinnern="1")
ok(e["kontext"].einstellung("tage") == 30, "Eingabe begrenzt (höchstens 30)")
post("/einstellungen", tage="2", erinnern="1")
erinnern({})
ok(len(MELDUNGEN) == 1 and MELDUNGEN[0][2] == wid and "Zelt" in MELDUNGEN[0][1], "eingeschaltet + überfällig → eine Meldung")
ok(any(s["herkunft"] == "giessplan" and s["ziel"] == "/m/giessplan/" for s in fs.ASSISTENT_SCHRITTE),
   "Schritt für den Einrichtungs-Assistenten angemeldet")
ok(any(f[1] == de["faq.was.frage"] for f in fs.modul_faq_liste()), "FAQ des Moduls angemeldet (Text aus sprachen/)")

shutil.rmtree(D, ignore_errors=True)
print("ALLES OK" if not FEHLER else f"{len(FEHLER)} FEHLER: " + "; ".join(FEHLER))
sys.exit(1 if FEHLER else 0)
