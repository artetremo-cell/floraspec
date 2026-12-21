#!/usr/bin/env python3
"""Kamera-Modul ohne das Modul „Blatterkennung“ (blatt): Fotos werden gespeichert, aber nicht gemessen – ohne Fehler.
In-Prozess, ohne Webserver, ~5 s."""
import io
import json
import os
import sys
import tempfile
from datetime import datetime
from pathlib import Path

WURZEL = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(WURZEL))
D = Path(tempfile.mkdtemp(prefix="floraspec-blatt-aus-"))
os.environ["FLORASPEC_DATEN"] = str(D)
os.environ["FLORASPEC_BILDER"] = str(D / "bilder")

import modulquelle  # noqa: E402
modulquelle.bereitstellen(os.environ["FLORASPEC_DATEN"])
(D / "daten" / "module.json").write_text(json.dumps({"module": {"blatt": {"an": False}, "beschnitt": {"an": False}},
                                                     "umzug": {"fehlend": []}}))
(D / "config.json").write_text(json.dumps({
    "web_port": 1, "konten": [{"id": "k1", "rolle": "chef", "hash": "x", "name": "", "ansicht": "erweitert"}],
    "kameras": [{"id": "kamera-1", "name": "Z", "kamera_url": "http://127.0.0.1:9", "benachrichtigen": False,
                 "archiv_ordner": str(D / "archiv"), "grow_laeuft": True, "phase": "wachstum",
                 "pflanzen": [{"name": "A", "art": "tomate"}]}]}))
import floraspec as fs  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402

fehler = 0
fs.desktop_meldung = lambda *a, **k: None
protokoll = []
_melde = fs.melde
fs.melde = lambda text, *a, **k: (protokoll.append(text), _melde(text, *a, **k))


def ok(bed, text):
    global fehler
    fehler += not bed
    print(("ok      " if bed else "FEHLER  ") + text)


ok(fs.modul_an("kamera") and not fs.modul_an("blatt"), "Kamera an, Blatterkennung aus")
ok("messen" not in vars(fs) and "MESS_VERSION" not in vars(fs) and "gelb_anteil" not in vars(fs),
   "ohne Modul gibt es messen/gelb_anteil/MESS_VERSION nicht")
ok(fs.BAUSTEIN_STATUS.get("beschnitt", ("",))[0] in ("aus", "abhaengig"), "Beschneiden läuft ohne Blatterkennung nicht")

kam = fs.Kamera("kamera-1")
fs.KAMERAS["kamera-1"] = kam
fs._aktuell.set(kam)
bild = Image.new("RGB", (1600, 1200), (150, 140, 130))
ImageDraw.Draw(bild).ellipse([600, 400, 1000, 800], fill=(40, 160, 50))
puffer = io.BytesIO()
bild.save(puffer, "JPEG", quality=90)
zeit = datetime.now().replace(microsecond=0)
fs.auswerten(fs.lade_config(), zeit, puffer.getvalue())
zeilen = fs.lese_messungen()
ok(len(zeilen) == 1 and zeilen[0]["gemessen"] == "0" and float(zeilen[0]["helligkeit"]) > 100
   and not zeilen[0]["gelb_prozent"], f"Foto als Zeile gespeichert, nicht gemessen {zeilen[:1]}")
ok((kam.fotos / zeilen[0]["datei"]).exists(), "Arbeitsfoto liegt da")
ok(any("Blatterkennung ist aus" in z for z in protokoll), "Protokoll sagt, warum nicht gemessen wurde")
ok(not any("Fehler" in z or "fehlgeschlagen" in z for z in protokoll), f"keine Fehler {[z for z in protokoll if 'ehl' in z][:3]}")
ok(fs.neu_messen_starten() is False and fs.neu_berechnen() is False, "„Alle Fotos neu messen“ macht ohne Modul nichts")
fs.messversion_pruefen()
ok(not (kam.ordner / "messversion.json").exists(), "Messversion wird ohne Modul nicht angefasst")
ok(not fs.thema_sichtbar("erkennung") and fs.thema_sichtbar("fotos"), "Einstellungen: „Erkennung“ weg, „Fotos“ bleibt")
ok("erkennung" not in fs.abschnitte_da(fs.ABSCHNITTE) and "fotos" in fs.abschnitte_da(fs.ABSCHNITTE),
   "Formular-Abschnitte ohne Erkennung")

print("ALLES OK" if not fehler else f"{fehler} FEHLER")
sys.exit(1 if fehler else 0)
