#!/usr/bin/env python3
"""FloraSpec-Modul packen und signieren (.fsmod = ZIP des Modulordners + signatur.json).

    python3 werkzeuge/modul_packen.py module/hallo                    # → hallo-1.0.0.fsmod, offiziell signiert
    python3 werkzeuge/modul_packen.py module/hallo --ins-verzeichnis  # signatur.json in den Ordner (mitgelieferte Module)
    python3 werkzeuge/modul_packen.py ordner --ohne-signatur          # unsigniert (fremdes Modul, zum Testen)
    python3 werkzeuge/modul_packen.py ordner --schluessel mein.pem    # mit eigenem Entwickler-Schlüssel
    python3 werkzeuge/modul_packen.py --gegenzeichnen fremd.fsmod     # fremdes Modul als „geprüft“ gegenzeichnen
    python3 werkzeuge/modul_packen.py --neuer-schluessel mein.pem     # Entwickler-Schlüssel erzeugen

Offizieller Schlüssel: ~/Schreibtisch/Projekte/Meine Infos/backup schlüssel global/planty/modul-signatur.pem
(oder Umgebungsvariable FLORASPEC_MODUL_SIGNATUR). Er kommt NIE ins Repo. Signieren braucht `cryptography`.
"""
import argparse
import io
import json
import os
import re
import shutil
import sys
import zipfile
from pathlib import Path

WURZEL = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(WURZEL))
from floraspec_kern import modulpaket  # noqa: E402

OFFIZIELL = Path(os.environ.get("FLORASPEC_MODUL_SIGNATUR") or
                 Path.home() / "Schreibtisch/Projekte/Meine Infos/backup schlüssel global/planty/modul-signatur.pem")
WEGLASSEN = {"__pycache__", ".git", ".DS_Store", "Thumbs.db"}


def schluessel_laden(pfad):
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    sk = serialization.load_pem_private_key(Path(pfad).read_bytes(), password=None)
    if not isinstance(sk, Ed25519PrivateKey):
        sys.exit(f"{pfad}: kein Ed25519-Schlüssel")
    return sk


def oeffentlich_hex(sk):
    from cryptography.hazmat.primitives import serialization
    return sk.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw).hex()


def signieren(sk, inhalt, art):
    return {"art": art, "schluessel": oeffentlich_hex(sk), "signatur": sk.sign(modulpaket.nachricht(inhalt, art)).hex()}


def ordner_lesen(ordner):
    dateien = {}
    for f in sorted(ordner.rglob("*")):
        rel = f.relative_to(ordner).as_posix()
        if any(t in WEGLASSEN for t in rel.split("/")) or f.suffix == ".pyc" or rel == modulpaket.SIGNATUR_DATEI:
            continue
        if f.is_symlink():
            sys.exit(f"Verknüpfung im Modul nicht erlaubt: {rel}")
        if f.is_file():
            dateien[rel] = f.read_bytes()
    return dateien


def steckbrief_pruefen(dateien):
    if "modul.json" not in dateien or "__init__.py" not in dateien:
        sys.exit("Ein Modul braucht modul.json und __init__.py")
    m = json.loads(dateien["modul.json"])
    if not re.fullmatch(r"[a-z][a-z0-9_]{1,31}", str(m.get("id", ""))):
        sys.exit("modul.json: id fehlt oder ungültig (a–z, 0–9, _, 2–32 Zeichen, beginnt mit Buchstabe)")
    for feld in ("name", "version", "api"):
        if not m.get(feld):
            sys.exit(f"modul.json: {feld} fehlt")
    return m


def packen(args):
    ordner = Path(args.ordner).resolve()
    dateien = ordner_lesen(ordner)
    m = steckbrief_pruefen(dateien)
    inhalt = modulpaket.inhalt(dateien)
    signaturen = []
    if not args.ohne_signatur:
        signaturen.append(signieren(schluessel_laden(args.schluessel or OFFIZIELL), inhalt, "autor"))
    sig = json.dumps({"format": modulpaket.FORMAT, "signaturen": signaturen}, indent=2) + "\n"
    if args.ins_verzeichnis:
        for p in ordner.rglob("__pycache__"):
            shutil.rmtree(p)
        (ordner / modulpaket.SIGNATUR_DATEI).write_text(sig, encoding="utf-8")
        print(f"{ordner / modulpaket.SIGNATUR_DATEI} geschrieben ({m['id']} {m['version']}, "
              f"{'unsigniert' if args.ohne_signatur else 'signiert'})")
        return
    ziel = Path(args.ausgabe or f"{m['id']}-{m['version']}.fsmod")
    with zipfile.ZipFile(ziel, "w", zipfile.ZIP_DEFLATED) as z:
        for rel, daten in dateien.items():
            z.writestr(rel, daten)
        z.writestr(modulpaket.SIGNATUR_DATEI, sig)
    print(f"{ziel} gebaut ({m['id']} {m['version']}, {len(dateien)} Dateien, "
          f"{'unsigniert' if args.ohne_signatur else 'signiert'})")


def gegenzeichnen(args):
    paket = Path(args.gegenzeichnen)
    with zipfile.ZipFile(paket) as z:
        dateien = {n: z.read(n) for n in z.namelist() if not n.endswith("/")}
    roh = json.loads(dateien.get(modulpaket.SIGNATUR_DATEI, b'{"signaturen": []}'))
    inhalt = modulpaket.inhalt(dateien)
    signaturen = [s for s in roh.get("signaturen", []) if s.get("art") != "geprueft"]
    signaturen.append(signieren(schluessel_laden(args.schluessel or OFFIZIELL), inhalt, "geprueft"))
    dateien[modulpaket.SIGNATUR_DATEI] = (json.dumps({"format": modulpaket.FORMAT, "signaturen": signaturen},
                                                     indent=2) + "\n").encode()
    puffer = io.BytesIO()
    with zipfile.ZipFile(puffer, "w", zipfile.ZIP_DEFLATED) as z:
        for rel, daten in dateien.items():
            z.writestr(rel, daten)
    ziel = Path(args.ausgabe or paket)
    ziel.write_bytes(puffer.getvalue())
    print(f"{ziel}: als „geprüft“ gegengezeichnet")


def neuer_schluessel(pfad):
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    sk = Ed25519PrivateKey.generate()
    pem = sk.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
    fd = os.open(pfad, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(pem)
    print(f"{pfad} angelegt – öffentlicher Teil: {oeffentlich_hex(sk)}\nDiese Datei geheim halten und sichern.")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("ordner", nargs="?")
    ap.add_argument("-o", "--ausgabe")
    ap.add_argument("--schluessel", help="privater Ed25519-Schlüssel (PEM); Standard: offizieller Schlüssel")
    ap.add_argument("--ohne-signatur", action="store_true")
    ap.add_argument("--ins-verzeichnis", action="store_true")
    ap.add_argument("--gegenzeichnen", metavar="FSMOD")
    ap.add_argument("--neuer-schluessel", metavar="PEM")
    args = ap.parse_args()
    if args.neuer_schluessel:
        return neuer_schluessel(args.neuer_schluessel)
    if args.gegenzeichnen:
        return gegenzeichnen(args)
    if not args.ordner:
        ap.error("Modulordner fehlt")
    packen(args)


if __name__ == "__main__":
    main()
