#!/usr/bin/env python3
"""Modul-Katalog bauen und offiziell signieren (katalog.json für die Modulverwaltung, Schritt 10).

    python3 werkzeuge/katalog_bauen.py *.fsmod -o katalog.json
    python3 werkzeuge/katalog_bauen.py *.fsmod -o katalog.json --basis https://github.com/floraspec-app/module/releases/download/v1/

Ohne --basis stehen die Pakete relativ zum Katalog (gleicher Ordner bzw. gleiches GitHub-Release – so ist es gedacht:
katalog.json und alle .fsmod als Dateien eines Releases, FloraSpec lädt „releases/latest/download/katalog.json“).
Schlüssel wie bei modul_packen.py (offiziell, nie ins Repo; --schluessel für Tests).
"""
import argparse
import hashlib
import io
import json
import sys
import zipfile
from datetime import datetime, timezone
from pathlib import Path

WURZEL = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(WURZEL))
sys.path.insert(0, str(WURZEL / "werkzeuge"))
from floraspec_kern import modulpaket  # noqa: E402
from modul_packen import OFFIZIELL, schluessel_laden  # noqa: E402


def eintrag(pfad, basis):
    daten = Path(pfad).read_bytes()
    with zipfile.ZipFile(io.BytesIO(daten)) as z:
        m = json.loads(z.read("modul.json"))
    return {"id": m["id"], "version": m["version"], "api": m.get("api", "1.0"), "name": m.get("name", m["id"]),
            "beschreibung": m.get("beschreibung", ""), "autor": m.get("autor", ""), "pakete": m.get("pakete", []), "braucht": m.get("braucht", {}),
            "url": basis + Path(pfad).name, "sha256": hashlib.sha256(daten).hexdigest(), "groesse": len(daten)}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("pakete", nargs="+", help=".fsmod-Dateien")
    ap.add_argument("-o", "--ausgabe", default="katalog.json")
    ap.add_argument("--basis", default="", help="Adresse vor dem Dateinamen (Standard: relativ zum Katalog)")
    ap.add_argument("--schluessel", help="anderer Ed25519-Schlüssel (PEM), z. B. für Tests")
    args = ap.parse_args()
    module = sorted((eintrag(p, args.basis) for p in args.pakete), key=lambda m: m["id"])
    ids = [m["id"] for m in module]
    if len(ids) != len(set(ids)):
        sys.exit("jede Modul-id darf nur einmal im Katalog stehen")
    text = json.dumps({"erstellt": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"), "module": module},
                      ensure_ascii=False, indent=1)
    sk = schluessel_laden(args.schluessel or OFFIZIELL)
    sig = sk.sign(modulpaket.katalog_nachricht(text)).hex()
    Path(args.ausgabe).write_text(json.dumps({"format": modulpaket.KATALOG_FORMAT, "katalog": text, "signatur": sig},
                                             ensure_ascii=False), encoding="utf-8")
    liste = ", ".join(m["id"] + " " + m["version"] for m in module)
    print(f"{args.ausgabe}: {len(module)} Module ({liste})")


if __name__ == "__main__":
    main()
