"""Seit 1.13 bringt FloraSpec nur noch das Demo-Modul mit – alle anderen Module kommen aus dem Katalog.
Die Tests legen sie deshalb wie eine Katalog-Installation in <Datenordner>/daten/module_installiert/.

Quelle: FLORASPEC_MODUL_QUELLE oder der Ordner module/ des Katalog-Repos neben diesem Projekt
(…/FloraSpec/floraspec-module/module). Nur signierte Module (mit signatur.json) werden übernommen."""
import os
import shutil
from pathlib import Path

WURZEL = Path(__file__).resolve().parent.parent
QUELLE = Path(os.environ.get("FLORASPEC_MODUL_QUELLE") or WURZEL.parent / "floraspec-module" / "module")


def module_ids():
    """ids aller signierten Module im Katalog-Repo (ohne Zusatzmodule ohne Signatur, z. B. giessplan)."""
    if not QUELLE.is_dir():
        raise SystemExit(f"Modul-Quelle fehlt: {QUELLE} – Katalog-Repo floraspec-module daneben auschecken "
                         "oder FLORASPEC_MODUL_QUELLE setzen")
    return sorted(p.parent.name for p in QUELLE.glob("*/signatur.json") if (p.parent / "modul.json").is_file())


def ordner(mid):
    return QUELLE / mid


def bereitstellen(datenort, ids=None):
    """Module nach <datenort>/daten/module_installiert/ kopieren (datenort = FLORASPEC_DATEN). → Liste der ids"""
    ziel = Path(datenort) / "daten" / "module_installiert"
    ziel.mkdir(parents=True, exist_ok=True)
    ids = module_ids() if ids is None else list(ids)
    for mid in ids:
        shutil.rmtree(ziel / mid, ignore_errors=True)
        shutil.copytree(QUELLE / mid, ziel / mid, ignore=shutil.ignore_patterns("__pycache__"))
    return ids
