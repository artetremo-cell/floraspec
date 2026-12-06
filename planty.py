#!/usr/bin/env python3
"""Alter Startname von FloraSpec (früher „Planty healthcare“).

Ältere Verknüpfungen, Autostart-Dienste und Windows-Updates rufen noch planty.py auf – diese Datei startet
einfach floraspec.py. Neue Installationen benutzen floraspec.py direkt.
"""
import runpy
from pathlib import Path

runpy.run_path(str(Path(__file__).resolve().parent / "floraspec.py"), run_name="__main__")
