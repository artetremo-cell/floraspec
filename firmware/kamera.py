#!/usr/bin/env python3
"""Baut die FloraSpecCam-Firmware und legt sie fertig in firmware/bin/ ab – nur für Entwickler.

    python3 firmware/kamera.py bauen

Zum Einbinden einer Kamera braucht man das nicht: FloraSpec bringt die fertige Firmware mit und spielt sie
über USB auf (Weboberfläche → Alle Kameras → „Kamera per USB einbinden“). Die Firmware enthält keine
Geheimnisse; Name, WLAN, Zertifikat, Schlüssel und Passwort-Hash erzeugt FloraSpec beim Einbinden für jede
Kamera neu und schreibt sie in die Partition „floraspec“.
Braucht: arduino-cli mit dem Kern esp32:esp32 (getestet mit 4.0.0).
"""
import json
import shutil
import subprocess
import sys
from pathlib import Path

ORDNER = Path(__file__).resolve().parent
SKETCH = ORDNER / "FloraSpecCam"
ZIEL = ORDNER / "bin" / "esp32s3-cam"
FQBN = "esp32:esp32:esp32s3:PSRAM=opi,FlashSize=16M,CDCOnBoot=cdc,PartitionScheme=custom"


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
    build = SKETCH / "build" / "allgemein"
    # Eigene Ordnerpfade (Benutzername!) nicht in die Firmware schreiben: __FILE__ in Fehlermeldungen → „~/…“
    pfade = f"-ffile-prefix-map={Path.home()}=~"
    eigenschaften = [a for art in ("c", "cpp", "S") for a in ("--build-property", f"compiler.{art}.extra_flags={pfade}")]
    subprocess.run([programm("arduino-cli"), "compile", "--fqbn", FQBN, "--build-path", str(build), *eigenschaften,
                    str(SKETCH)], check=True)
    ZIEL.mkdir(parents=True, exist_ok=True)
    boot_app0 = next(Path.home().glob(".arduino15/packages/esp32/hardware/esp32/*/tools/partitions/boot_app0.bin"))
    teile = [("0x0", build / "FloraSpecCam.ino.bootloader.bin", "bootloader.bin"),
             ("0x8000", build / "FloraSpecCam.ino.partitions.bin", "partitionen.bin"),
             ("0xe000", boot_app0, "boot_app0.bin"),
             ("0x10000", build / "FloraSpecCam.ino.bin", "firmware.bin")]
    for _, quelle, name in teile:
        shutil.copyfile(quelle, ZIEL / name)
    version = next(z for z in (SKETCH / "app_httpd.cpp").read_text().splitlines()
                   if z.startswith("#define FLORASPEC_FIRMWARE")).split('"')[1]
    start, groesse = partition("floraspec")
    (ZIEL / "firmware.json").write_text(json.dumps({
        "version": version, "chip": "esp32s3", "flash_groesse": "16MB", "flash_modus": "dio", "flash_takt": "80m",
        "teile": [{"adresse": a, "datei": n} for a, _, n in teile],
        "konfig_adresse": hex(start), "konfig_groesse": groesse,
        "board": "ESP32-S3 CAM (N16R8, OV3660/OV2640/OV5640, Pinbelegung ESP32-S3-EYE)"}, indent=2) + "\n")
    print(f"Fertig: {ZIEL} (Firmware {version})")


if __name__ == "__main__":
    if sys.argv[1:] != ["bauen"]:
        sys.exit(__doc__)
    bauen()
