#!/usr/bin/env python3
"""Baut die FloraSpec-Display-Firmware und legt sie fertig in firmware/bin/ ab – nur für Entwickler.

    python3 firmware/display.py bauen

Zum Einrichten eines Displays braucht man das nicht: FloraSpec bringt die fertige Firmware mit und spielt sie
über USB auf (Weboberfläche → System → Display). Die Firmware enthält keine Geheimnisse; Name, WLAN und den
Schlüssel für die signierten Sendungen erzeugt FloraSpec beim Einrichten neu und schreibt sie in die Partition
„floraspec“.
Braucht: arduino-cli mit dem Kern esp32:esp32 (getestet mit 4.0.0) und den Bibliotheken LovyanGFX und ArduinoJson.
"""
import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

ORDNER = Path(__file__).resolve().parent
SKETCH = ORDNER / "FloraSpecDisplay"
ZIEL = ORDNER / "bin" / "cyd-display"
FQBN = "esp32:esp32:esp32:PartitionScheme=custom,FlashSize=4M"


# Firmware-Updates über WLAN nehmen Kamera (ab floraspec-16) und Display (ab display-4) nur signiert an. Der private
# Schlüssel gehört NICHT ins Repo; der öffentliche steht in signatur_schluessel.h.
SIGNATUR_SCHLUESSEL = Path(os.environ.get("FLORASPEC_SIGNATUR") or
                           Path.home() / "Schreibtisch" / "backup schlüssel global" / "planty" / "firmware-signatur.pem")


def signieren(firmware):
    """ECDSA-P256-Signatur (DER, hex) über die SHA-256 der Firmware – oder "" ohne Schlüssel (dann nur per USB)."""
    if not SIGNATUR_SCHLUESSEL.exists():
        print(f"WARNUNG: kein Signaturschlüssel ({SIGNATUR_SCHLUESSEL}) – Firmware unsigniert, Update nur per USB")
        return ""
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    schluessel = serialization.load_pem_private_key(SIGNATUR_SCHLUESSEL.read_bytes(), password=None)
    return schluessel.sign(firmware.read_bytes(), ec.ECDSA(hashes.SHA256())).hex()


def programm(name):
    pfad = shutil.which(name) or (str(Path.home() / ".local/bin" / name)
                                  if (Path.home() / ".local/bin" / name).exists() else None)
    if not pfad:
        sys.exit(f"{name} nicht gefunden.")
    return pfad


def partition(name):
    for zeile in (SKETCH / "partitions.csv").read_text().splitlines():
        teile = [t.strip() for t in zeile.split(",")]
        if teile and teile[0] == name:
            return int(teile[3], 16), int(teile[4], 16)
    sys.exit(f"Partition {name} fehlt in partitions.csv")


def bauen():
    build = SKETCH / "build"
    pfade = f"-ffile-prefix-map={Path.home()}=~"         # keine Ordnerpfade (Benutzername!) in der Firmware
    eigenschaften = [a for art in ("c", "cpp", "S") for a in ("--build-property", f"compiler.{art}.extra_flags={pfade}")]
    subprocess.run([programm("arduino-cli"), "compile", "--fqbn", FQBN, "--build-path", str(build), *eigenschaften,
                    str(SKETCH)], check=True)
    ZIEL.mkdir(parents=True, exist_ok=True)
    boot_app0 = next(Path.home().glob(".arduino15/packages/esp32/hardware/esp32/*/tools/partitions/boot_app0.bin"))
    teile = [("0x1000", build / "FloraSpecDisplay.ino.bootloader.bin", "bootloader.bin"),
             ("0x8000", build / "FloraSpecDisplay.ino.partitions.bin", "partitionen.bin"),
             ("0xe000", boot_app0, "boot_app0.bin"),
             ("0x10000", build / "FloraSpecDisplay.ino.bin", "firmware.bin")]
    for _, quelle, name in teile:
        shutil.copyfile(quelle, ZIEL / name)
    version = next(z for z in (SKETCH / "FloraSpecDisplay.ino").read_text().splitlines()
                   if z.startswith("#define VERSION")).split('"')[1]
    start, groesse = partition("floraspec")
    (ZIEL / "firmware.json").write_text(json.dumps({
        "version": version, "chip": "esp32", "flash_groesse": "4MB", "flash_modus": "dio", "flash_takt": "40m",
        "teile": [{"adresse": a, "datei": n} for a, _, n in teile],
        "konfig_adresse": hex(start), "konfig_groesse": groesse,
        "sha256": hashlib.sha256((ZIEL / "firmware.bin").read_bytes()).hexdigest(),
        "signatur": signieren(ZIEL / "firmware.bin"),
        "board": "ESP32-2432S028R („Cheap Yellow Display“, ILI9341 320x240, XPT2046-Touch)"}, indent=2) + "\n")
    print(f"Fertig: {ZIEL} (Firmware {version})")


if __name__ == "__main__":
    if sys.argv[1:] != ["bauen"]:
        sys.exit(__doc__)
    bauen()
