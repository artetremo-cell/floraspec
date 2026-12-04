#!/usr/bin/env python3
"""Baut die PlantyCam-Firmware für eine Kamera – mit eigenem Zertifikat und Kamera-Passwort.

    python3 firmware/kamera.py bauen esp32cam                    # nur bauen
    python3 firmware/kamera.py bauen esp32cam2 --leds-aus        # LEDs aus (diymore/Freenove ESP32-S3 CAM)
    python3 firmware/kamera.py bauen esp32cam --hochladen /dev/ttyACM0
    python3 firmware/kamera.py zeigen esp32cam                   # Adresse, Passwort, Fingerabdruck anzeigen

Beim ersten Bauen entstehen in firmware/geheim/<name>/ ein Schlüssel, ein Zertifikat (25 Jahre gültig)
und ein zufälliges Kamera-Passwort. Spätere Builds verwenden dieselben – die Kamera behält beim
Neu-Flashen also Passwort und Fingerabdruck. firmware/geheim/ gehört NICHT ins Repository (.gitignore).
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


def geheimnisse(name):
    """Schlüssel, Zertifikat und Passwort der Kamera – beim ersten Mal erzeugt, danach wiederverwendet."""
    d = GEHEIM / name
    d.mkdir(parents=True, exist_ok=True)
    schluessel, zert, pw = d / "schluessel.pem", d / "zertifikat.pem", d / "passwort.txt"
    if not schluessel.exists() or not zert.exists():
        openssl = programm("openssl")
        subprocess.run([openssl, "genpkey", "-algorithm", "EC", "-pkeyopt", "ec_paramgen_curve:P-256",
                        "-out", str(schluessel)], check=True, capture_output=True)
        subprocess.run([openssl, "req", "-x509", "-key", str(schluessel), "-out", str(zert), "-days", "9125",
                        "-subj", f"/CN={name}.local/O=Planty healthcare",
                        "-addext", f"subjectAltName=DNS:{name}.local,DNS:{name}"], check=True, capture_output=True)
        schluessel.chmod(0o600)
        print(f"Neues Zertifikat für {name} erzeugt.")
    if not pw.exists():
        pw.write_text(secrets.token_urlsafe(24) + "\n")
        pw.chmod(0o600)
        print(f"Neues Kamera-Passwort für {name} erzeugt.")
    return schluessel.read_text(), zert.read_text(), pw.read_text().strip()


def c_text(pem):
    return "\n".join(f'  "{zeile}\\n"' for zeile in pem.strip().splitlines())


def fingerabdruck(zert_pem):
    return hashlib.sha256(ssl.PEM_cert_to_DER_cert(zert_pem)).hexdigest()


def zeigen(name):
    schluessel, zert, pw = geheimnisse(name)
    fp = fingerabdruck(zert)
    print(f"""
In Planty bei der Kamera eintragen (Einstellungen → Kamera):
  Adresse:         https://{name}.local
  Kamera-Passwort: {pw}
Fingerabdruck des Zertifikats (Planty merkt ihn sich beim ersten Kontakt):
  {':'.join(fp[i:i + 2] for i in range(0, 16, 2))}…  (SHA-256 {fp})
""")


def bauen(name, leds_aus, port):
    schluessel, zert, pw = geheimnisse(name)
    kopf = SKETCH / "kamera_geheim.h"
    kopf.write_text(f"""// Von firmware/kamera.py erzeugt – enthält Geheimnisse, nicht ins Repository!
#pragma once
#define KAMERA_PASSWORT "{pw}"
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
    zeigen(name)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("aktion", choices=("bauen", "zeigen"))
    ap.add_argument("name", help="Netzwerkname der Kamera, z. B. esp32cam (→ https://esp32cam.local)")
    ap.add_argument("--leds-aus", action="store_true", help="RGB- und blaue LED abschalten")
    ap.add_argument("--hochladen", metavar="PORT", help="nach dem Bauen auf die Kamera laden, z. B. /dev/ttyACM0")
    a = ap.parse_args()
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,30}", a.name):
        sys.exit("Name: nur Kleinbuchstaben, Ziffern und Bindestrich (z. B. esp32cam)")
    if a.aktion == "zeigen":
        zeigen(a.name)
    else:
        bauen(a.name, a.leds_aus, a.hochladen)


if __name__ == "__main__":
    main()
