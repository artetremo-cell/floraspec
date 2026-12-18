# Mitgelieferte Module

Hier liegen die Module, die mit FloraSpec ausgeliefert werden – je Modul ein Ordner `<id>/` mit `modul.json`,
`__init__.py` (Funktion `einrichten(fs)`) und `signatur.json`. Hochgeladene Module landen dagegen im Datenordner
unter `daten/module_installiert/`. Gleiche id an beiden Orten: die höhere Version gewinnt.

- Signieren (offizieller Schlüssel, liegt nur beim Entwickler): `python3 werkzeuge/modul_packen.py module/<id> --ins-verzeichnis`
  – nach JEDER Änderung an einer Datei des Moduls neu signieren, sonst gilt es als verändert (fremd).
- Als Datei zum Hochladen: `python3 werkzeuge/modul_packen.py module/<id>` → `<id>-<version>.fsmod`
- Beispiel für alle Einhängepunkte: `tests/module/hallo/`. Schnittstelle: `bausteine/module.py` (Klasse `ModulKontext`).
- Verwaltung im Browser: Einstellungen → Wartung → Module (`/module`).
