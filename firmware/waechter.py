#!/usr/bin/env python3
"""Baut die Firmware „FloraSpec Wächter“ und legt sie fertig und signiert in das Modul wlan_waechter – nur für Entwickler.

    python3 firmware/waechter.py            (danach das Modul neu signieren: werkzeuge/modul_packen.py … --ins-verzeichnis)

Quelltext: firmware/FloraSpecWaechter (Version in src/version.h), Ergebnis: module/wlan_waechter/firmware/<chip>/.
Die Firmware enthält keine Geheimnisse; Name, WLAN und Passwort schreibt FloraSpec beim Einrichten per USB dazu.
Braucht PlatformIO („pio“ im Pfad oder Umgebungsvariable PIO)."""
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from display import signieren  # noqa: E402

PROJEKT = Path(__file__).resolve().parent / "FloraSpecWaechter"
ZIEL = PROJEKT.parent.parent / "module" / "wlan_waechter" / "firmware"
CHIPS = {"esp32": "0x1000", "esp32s3": "0x0"}        # Chip → Adresse des Bootloaders


def main():
    pio = os.environ.get("PIO") or shutil.which("pio") or sys.exit("PlatformIO („pio“) nicht gefunden – PIO=/pfad/zu/pio setzen")
    nr = int(re.search(r"#define FW_NR (\d+)", (PROJEKT / "src/version.h").read_text())[1])
    subprocess.run([pio, "run", "-d", PROJEKT], check=True)
    kern = Path(os.environ.get("PLATFORMIO_CORE_DIR") or Path.home() / ".platformio")
    for chip, bootloader in CHIPS.items():
        bau, ziel = PROJEKT / ".pio/build" / chip, ZIEL / chip
        shutil.rmtree(ziel, ignore_errors=True)
        ziel.mkdir(parents=True)
        teile = [(bootloader, bau / "bootloader.bin", "bootloader.bin"), ("0x8000", bau / "partitions.bin", "partitionen.bin"),
                 ("0xe000", kern / "packages/framework-arduinoespressif32/tools/partitions/boot_app0.bin", "boot_app0.bin"),
                 ("0x10000", bau / "firmware.bin", "firmware.bin")]
        for _, quelle, name in teile:
            daten = quelle.read_bytes()
            if str(Path.home()).encode() in daten:
                sys.exit(f"{quelle}: enthält den Pfad des Benutzerordners")
            (ziel / name).write_bytes(daten)
        daten = (ziel / "firmware.bin").read_bytes()
        if daten.count(b"FLORASPEC-FW|") != 1 or daten.count(f"FLORASPEC-FW|waechter|{chip}|{nr}|".encode()) != 1:
            sys.exit(f"{chip}: Kennung steht nicht genau einmal in der Firmware")
        signatur = signieren(ziel / "firmware.bin") or sys.exit("Ohne Signatur nimmt kein Sensor die Firmware an.")
        (ziel / "firmware.json").write_text(json.dumps({
            "version": f"waechter-{nr}", "nr": nr, "chip": chip, "flash_modus": "dio", "flash_takt": "40m" if chip == "esp32" else "80m",
            "flash_groesse": "4MB", "teile": [{"adresse": a, "datei": n} for a, _, n in teile],
            "konfig_adresse": "0x3d0000", "konfig_groesse": 4096,
            "sha256": hashlib.sha256(daten).hexdigest(), "signatur": signatur}, indent=1) + "\n", encoding="utf-8")
        print(f"{ziel}: waechter-{nr}, {len(daten)} Bytes")


if __name__ == "__main__":
    main()
