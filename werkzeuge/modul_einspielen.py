#!/usr/bin/env python3
"""Ein signiertes Modul (Ordner aus dem Katalog-Repo) in eine FloraSpec-Installation einspielen – für die Entwicklung,
ohne Katalog und ohne Hochladen im Browser. Danach FloraSpec neu starten.

    python3 werkzeuge/modul_einspielen.py ../floraspec-module/module/kamera                  # Datenort = Programmordner
    python3 werkzeuge/modul_einspielen.py ../floraspec-module/module/kamera --daten ~/x     # FLORASPEC_DATEN

Prüft vorher die offizielle Signatur (nach jeder Änderung: werkzeuge/modul_packen.py <ordner> --ins-verzeichnis).
"""
import argparse
import json
import shutil
import sys
from pathlib import Path

WURZEL = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(WURZEL))
from floraspec_kern import ed25519, modulpaket  # noqa: E402

OFFIZIELL = "30ce1b2acebebef756b8b0a6bdab7e1616e203a14e1dad97945041c28dd76c5e"     # wie MODUL_SCHLUESSEL_OFFIZIELL


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("ordner", nargs="+", type=Path)
    ap.add_argument("--daten", type=Path, default=WURZEL, help="Datenort (enthält config.json und daten/)")
    args = ap.parse_args()
    ziel = args.daten.expanduser() / "daten" / "module_installiert"
    for ordner in args.ordner:
        dateien = {p.relative_to(ordner).as_posix(): p.read_bytes() for p in ordner.rglob("*")
                   if p.is_file() and "__pycache__" not in p.parts}
        inhalt = modulpaket.inhalt(dateien)
        sig = json.loads(dateien.get(modulpaket.SIGNATUR_DATEI, b'{"signaturen": []}'))["signaturen"]
        if not any(s["art"] == "autor" and s["schluessel"] == OFFIZIELL and ed25519.pruefen(
                bytes.fromhex(OFFIZIELL), modulpaket.nachricht(inhalt, "autor"), bytes.fromhex(s["signatur"])) for s in sig):
            sys.exit(f"{ordner}: keine gültige offizielle Signatur – erst werkzeuge/modul_packen.py {ordner} --ins-verzeichnis")
        m = json.loads(dateien["modul.json"])
        ziel.mkdir(parents=True, exist_ok=True)
        neu = ziel / f".neu-{m['id']}"
        shutil.rmtree(neu, ignore_errors=True)
        shutil.copytree(ordner, neu, ignore=shutil.ignore_patterns("__pycache__"))
        shutil.rmtree(ziel / m["id"], ignore_errors=True)
        neu.rename(ziel / m["id"])
        print(f"{m['id']} {m['version']} → {ziel / m['id']}")


if __name__ == "__main__":
    main()
