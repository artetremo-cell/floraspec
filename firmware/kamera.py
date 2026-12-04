#!/usr/bin/env python3
"""Baut die PlantyCam-Firmware für eine Kamera – mit eigenem Zertifikat und Kamera-Passwort.

    python3 firmware/kamera.py bauen planty-cam1                    # nur bauen
    python3 firmware/kamera.py bauen planty-cam2 --leds-aus        # LEDs aus (diymore/Freenove ESP32-S3 CAM)
    python3 firmware/kamera.py bauen planty-cam1 --hochladen /dev/ttyACM0
    python3 firmware/kamera.py zeigen planty-cam1                   # Adresse und Fingerabdruck anzeigen
    python3 firmware/kamera.py neues-passwort planty-cam1           # Passwort vergessen: neues erzeugen (dann neu flashen)

Beim ersten Bauen entstehen in firmware/geheim/<name>/ ein Schlüssel, ein Zertifikat (25 Jahre gültig)
und ein zufälliges Kamera-Passwort. Das Passwort wird EINMAL angezeigt (in Planty eintragen) und nirgends
im Klartext gespeichert – weder hier noch in der Firmware, beide kennen nur seinen SHA-256-Hash.
Spätere Builds verwenden dieselben Daten – die Kamera behält beim Neu-Flashen also Passwort und
Fingerabdruck. firmware/geheim/ gehört NICHT ins Repository (.gitignore).
Braucht: arduino-cli mit dem Kern esp32:esp32 und openssl.
"""
import argparse
import hashlib
import re
import secrets
import shutil
import ssl
import subprocess
import sys
from pathlib import Path

ORDNER = Path(__file__).resolve().parent
SKETCH = ORDNER / "PlantyCam"
GEHEIM = ORDNER / "geheim"
FQBN = "esp32:esp32:esp32s3:PSRAM=opi,FlashSize=16M,CDCOnBoot=cdc,PartitionScheme=huge_app"


def programm(name):
    pfad = shutil.which(name) or (str(Path.home() / ".local/bin" / name)
                                  if (Path.home() / ".local/bin" / name).exists() else None)
    if not pfad:
        sys.exit(f"{name} nicht gefunden – bitte installieren (siehe README, Abschnitt Kamera einrichten).")
    return pfad


def neues_passwort(d):
    pw = secrets.token_urlsafe(24)
    hashdatei = d / "passwort.sha256"
    hashdatei.write_text(hashlib.sha256(pw.encode()).hexdigest() + "\n")
    hashdatei.chmod(0o600)
    return pw


def geheimnisse(name):
    """Schlüssel, Zertifikat und Passwort-Hash der Kamera – beim ersten Mal erzeugt, danach wiederverwendet.
    Gibt zusätzlich das Passwort im Klartext zurück, aber nur wenn es gerade neu erzeugt wurde (sonst None)."""
    d = GEHEIM / name
    d.mkdir(parents=True, exist_ok=True)
    schluessel, zert, hashdatei = d / "schluessel.pem", d / "zertifikat.pem", d / "passwort.sha256"
    if not schluessel.exists() or not zert.exists():
        openssl = programm("openssl")
        subprocess.run([openssl, "genpkey", "-algorithm", "EC", "-pkeyopt", "ec_paramgen_curve:P-256",
                        "-out", str(schluessel)], check=True, capture_output=True)
        subprocess.run([openssl, "req", "-x509", "-key", str(schluessel), "-out", str(zert), "-days", "9125",
                        "-subj", f"/CN={name}.local/O=Planty healthcare",
                        "-addext", f"subjectAltName=DNS:{name}.local,DNS:{name}"], check=True, capture_output=True)
        schluessel.chmod(0o600)
        print(f"Neues Zertifikat für {name} erzeugt.")
    pw = None
    alt = d / "passwort.txt"                 # ältere Version hat das Passwort im Klartext abgelegt
    if alt.exists() and not hashdatei.exists():
        hashdatei.write_text(hashlib.sha256(alt.read_text().strip().encode()).hexdigest() + "\n")
        hashdatei.chmod(0o600)
    if not hashdatei.exists():
        pw = neues_passwort(d)
        print(f"Neues Kamera-Passwort für {name} erzeugt.")
    return schluessel.read_text(), zert.read_text(), bytes.fromhex(hashdatei.read_text().strip()), pw


def c_text(pem):
    return "\n".join(f'  "{zeile}\\n"' for zeile in pem.strip().splitlines())


def fingerabdruck(zert_pem):
    return hashlib.sha256(ssl.PEM_cert_to_DER_cert(zert_pem)).hexdigest()


def zeigen(name, pw=None):
    schluessel, zert, _, neu = geheimnisse(name)
    pw = pw or neu
    fp = fingerabdruck(zert)
    if pw:
        zeile = f"""  Kamera-Passwort: {pw}
                   ↑ wird NUR JETZT angezeigt und nirgends gespeichert – gleich in Planty eintragen!"""
    else:
        zeile = ("  Kamera-Passwort: (unverändert – steht verschlüsselt in Planty. Vergessen? "
                 f"python3 firmware/kamera.py neues-passwort {name}, dann neu flashen)")
    print(f"""
In Planty bei der Kamera eintragen (Einstellungen → Kamera):
  Adresse:         https://{name}.local
{zeile}
Fingerabdruck des Zertifikats (Planty merkt ihn sich beim ersten Kontakt):
  {':'.join(fp[i:i + 2] for i in range(0, 16, 2))}…  (SHA-256 {fp})
""")


def bauen(name, leds_aus, port):
    schluessel, zert, pw_hash, pw = geheimnisse(name)
    kopf = SKETCH / "kamera_geheim.h"
    kopf.write_text(f"""// Von firmware/kamera.py erzeugt – enthält Geheimnisse, nicht ins Repository!
#pragma once
static const unsigned char KAMERA_PASSWORT_HASH[32] = {{{", ".join(f"0x{b:02x}" for b in pw_hash)}}};
static const char KAMERA_ZERTIFIKAT[] =
{c_text(zert)};
static const char KAMERA_SCHLUESSEL[] =
{c_text(schluessel)};
""")
    cli = programm("arduino-cli")
    flags = f'-DCAM_NAME="{name}"' + (" -DLEDS_AUS=1" if leds_aus else "")
    build = SKETCH / "build" / name
    try:
        subprocess.run([cli, "compile", "--fqbn", FQBN, "--build-path", str(build),
                        "--build-property", f"compiler.cpp.extra_flags={flags}", str(SKETCH)], check=True)
        if port:
            subprocess.run([cli, "upload", "--fqbn", FQBN, "--build-path", str(build), "-p", port, str(SKETCH)],
                           check=True)
            print("Hochgeladen. Falls die Kamera nicht startet: USB-Kabel kurz ab- und wieder anstecken.")
    finally:
        kopf.unlink(missing_ok=True)       # Geheimnisse nicht im Sketch-Ordner liegen lassen
    zeigen(name, pw)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("aktion", choices=("bauen", "zeigen", "neues-passwort"))
    ap.add_argument("name", help="Netzwerkname der Kamera, z. B. planty-cam1 (→ https://planty-cam1.local)")
    ap.add_argument("--leds-aus", action="store_true", help="RGB- und blaue LED abschalten")
    ap.add_argument("--hochladen", metavar="PORT", help="nach dem Bauen auf die Kamera laden, z. B. /dev/ttyACM0")
    a = ap.parse_args()
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,30}", a.name):
        sys.exit("Name: nur Kleinbuchstaben, Ziffern und Bindestrich (z. B. planty-cam1)")
    if a.aktion == "zeigen":
        zeigen(a.name)
    elif a.aktion == "neues-passwort":
        d = GEHEIM / a.name
        d.mkdir(parents=True, exist_ok=True)
        (d / "passwort.txt").unlink(missing_ok=True)
        zeigen(a.name, neues_passwort(d))
        print("Jetzt die Kamera neu flashen (bauen … --hochladen …), erst dann gilt das neue Passwort.")
    else:
        bauen(a.name, a.leds_aus, a.hochladen)


if __name__ == "__main__":
    main()
