#!/usr/bin/env python3
"""FloraSpec – misst das Wachstum von Pflanzen mit ESP32-Kameras (je Kamera 1–16 Pflanzen).

Läuft als Dienst: macht in festen Abständen ein Foto, zählt die grünen
Pixel (sichtbare Blattfläche von oben), berechnet daraus das Wachstum
pro Tag in % und legt pro Tag ein Foto im Archivordner ab.
Weboberfläche: https://localhost:8090 (Anmeldung mit Benutzername und Passwort)

Nur Python-Standardbibliothek + Pillow (python3-pil).

Aufbau (Übersicht: bausteine/README.md):
  floraspec_kern/  eigenständiges Paket mit der reinen Bildauswertung (ohne Webserver und Dateien) – auch für die App
  bausteine/    das Grundprogramm nach Themen; diese Datei lädt die Bausteine der Reihe nach in EINEN gemeinsamen
                Namensraum (so, als stünde alles wie früher in einer Datei), danach die eingeschalteten Kern-Module
                aus module/ (Kamera-Extras, Sensoren, Steckdosen …) und startet dann main().
"""
import os
import sys
from pathlib import Path

# Übergang vom alten Namen: Umgebungsvariablen PLANTY_* gelten weiter, solange FLORASPEC_* nicht gesetzt ist
for _k in [k for k in os.environ if k.startswith("PLANTY_")]:  # ALT_PLANTY
    os.environ.setdefault("FLORASPEC_" + _k[7:], os.environ[_k])

_ORDNER = Path(__file__).resolve().parent
sys.dont_write_bytecode = True      # keine __pycache__-Ordner im Programmordner (unter Windows evtl. schreibgeschützt)
# Das eingebettete Python unter Windows (python3XX._pth) nimmt den Ordner des Skripts nicht in den Suchpfad auf
if str(_ORDNER) not in sys.path:
    sys.path.insert(0, str(_ORDNER))

BAUSTEINE = (
    "grundlagen",
    "analyse",
    "sprache",
    "einhaengen",
    "konfiguration",
    "workspaces",
    "messwerte",
    "kamera",
    "belichtung",
    "fokus",
    "messungen",
    "warnungen",
    "nachrichten",
    "speicherplatz",
    "ausreisser",
    "bewegung",
    "marke",
    "licht",
    "grow",
    "beschnitt",
    "tagebuch",
    "grows",
    "netzwerk",
    "dienst",
    "aufnahme",
    "freecam",
    "zugang",
    "konten",
    "rechte",
    "ansicht",
    "steckbrief",
    "tls",
    "zertifikat",
    "werksreset",
    "usb",
    "kamera_wlan",
    "wlan",
    "aussehen",
    "hilfe",
    "oberflaeche",
    "suche",
    "uebersicht",
    "workspace_seiten",
    "einfach",
    "anordnung",
    "kalender",
    "pflanzenprofile",
    "klima",
    "boden",
    "sensoren",
    "einstellungen",
    "navigation",
    "einrichten",
    "fehlerbericht",
    "update",
    "puffer",
    "verbund",
    "kamera_ota",
    "kameras_verwalten",
    "geraete",
    "module",
    "katalog",
    "assistent",
    "webserver",
    "start",
)


def _bausteine_laden(namensraum):
    for name in BAUSTEINE:
        pfad = _ORDNER / "bausteine" / f"{name}.py"
        exec(compile(pfad.read_text(encoding="utf-8"), str(pfad), "exec"), namensraum)


_bausteine_laden(globals())
# Kern-Module (offizielle Module mit "bausteine" in modul.json) laufen im selben Namensraum – nur die eingeschalteten
bausteinmodule_laden(globals(), alle="--sprachen-pruefen" in sys.argv)  # noqa: F821 – kommt aus bausteine/module.py

if __name__ == "__main__":
    main()  # noqa: F821 – kommt aus bausteine/start.py
