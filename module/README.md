# Mitgelieferte Module

Hier liegen die Module, die mit FloraSpec ausgeliefert werden – je Modul ein Ordner `<id>/` mit `modul.json`,
`__init__.py` (Funktion `einrichten(fs)`) und `signatur.json`. Hochgeladene Module landen dagegen im Datenordner
unter `daten/module_installiert/`. Gleiche id an beiden Orten: die höhere Version gewinnt.

- Signieren (offizieller Schlüssel, liegt nur beim Entwickler): `python3 werkzeuge/modul_packen.py module/<id> --ins-verzeichnis`
  – nach JEDER Änderung an einer Datei des Moduls neu signieren, sonst gilt es als verändert (fremd).
- Als Datei zum Hochladen: `python3 werkzeuge/modul_packen.py module/<id>` → `<id>-<version>.fsmod`
- Beispiel für alle Einhängepunkte: `tests/module/hallo/`. Schnittstelle: `bausteine/module.py` (Klasse `ModulKontext`).
- Verwaltung im Browser: Einstellungen → Wartung → Module (`/module`).

## Schnittstelle API 1 (was `fs` in `einrichten(fs)` kann)

| Aufruf | Wofür |
|---|---|
| `fs.seite(pfad, fn, recht=None)` / `fs.post(pfad, fn, recht="einstellungen")` | Seite / Formular unter `/m/<id>/<pfad>`; `fn(anfrage)` → HTML, dict (JSON), `(bytes, typ)` oder `fs.umleiten(…)`; `anfrage.query`, `.form`, `.dateien`, `.konto` |
| `fs.rahmen(titel, inhalt)` | fertige FloraSpec-Seite um eigenes HTML (Menü, Hell/Dunkel, Rechte-Filter) |
| `fs.menue(titel, pfad, symbol, recht, bereich="uebersicht", reihenfolge=700)` | Menüpunkt (Bereiche: uebersicht, hilfe, konto) |
| `fs.einstellungen({...})`, `fs.einstellung(name)`, `fs.einstellungen_setzen({...})` | eigene Einstellungen mit Standardwerten |
| `fs.einstellungs_thema(key, titel, fn, symbol, text, kategorie="module", recht="system")` | Thema in den Einstellungen (Seitenleiste, Menü, Suche, /system) |
| `fs.uebersicht(key, titel, fn, ort="alle")` | Karte auf der Startseite (`alle`) oder Block/Kachel in jeder Kamera-Übersicht (`bloecke`/`kacheln`, `fn(kamera_id)`), frei anordenbar |
| `fs.karten(fn)` | Karten der Einfachen Ansicht als **Daten** (Titel, Ampeln, Text, Knopf) – zeichnet der Kern, später auch die App |
| `fs.geraetetyp(typ, fn, recht="kameras")` | Geräte auf der Seite Gerätestatus (Zustandszeilen als Daten) |
| `fs.aufgabe(fn, name)` | Hintergrund-Faden, wird nach Absturz neu gestartet |
| `fs.ereignis(art, fn)` / `fs.ausloesen(was, **daten)` | Ereignisse: `foto.neu`, `durchgang.gestartet`, `durchgang.abgeschlossen`, `stunde`, `tag`, `module.geladen`, eigene `<id>.<was>` |
| `fs.recht(key, titel, text)` | eigenes Recht für die Rollenverwaltung → id für `recht=` |
| `fs.oeffentlich({...})` / `fs.modul(id)` | Funktionen für andere Module freigeben / nutzen (nur mit `braucht`/`kann` in modul.json) |
| `fs.faq(key, frage, antwort)`, `fs.anleitung(key, titel, text)` | Hilfe des Moduls – nur sichtbar, solange es läuft |
| `fs.T(schluessel)`, `fs.e(text)`, `fs.adresse(pfad)`, `fs.daten`, `fs.melde(text)` | Texte aus `sprachen/`, HTML-Maskierung, eigene Adressen, eigener Datenordner, Protokoll |

Ein Fehler in `einrichten()` (oder länger als 20 s) schaltet nur dieses Modul ab; Fehler in Seiten, Menü, Karten,
Ereignissen usw. landen im Protokoll mit dem Namen des Moduls, der Rest von FloraSpec läuft weiter.
