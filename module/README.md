# Module

Seit FloraSpec 1.13 bringt das Programm **nur noch das Demo-Modul** (`demo/`) mit. Alle anderen offiziellen Module
(Kamera, Sensoren, Steckdosen, Smarthome, Displays, Telegram, Tracker …) liegen im Katalog-Repo
[`floraspec-app/module`](https://github.com/floraspec-app/module) unter `module/<id>/` und kommen per
**Modul-Katalog** oder Einrichtungs-Assistent auf den Rechner. Installierte Module liegen im Datenordner unter
`daten/module_installiert/`. Gleiche id an beiden Orten: die höhere Version gewinnt – ein offizielles Modul ersetzt aber nur
ein brauchbares offizielles (beschädigte oder fremde Dateien schalten nie ein mitgeliefertes ab).

Je Modul ein Ordner `<id>/` mit `modul.json`, `__init__.py` (Funktion `einrichten(fs)`) und `signatur.json`.

- Signieren (offizieller Schlüssel, liegt nur beim Entwickler): `python3 werkzeuge/modul_packen.py <ordner> --ins-verzeichnis`
  – nach JEDER Änderung an einer Datei des Moduls neu signieren, sonst gilt es als verändert (fremd).
- Als Datei zum Hochladen: `python3 werkzeuge/modul_packen.py <ordner>` → `<id>-<version>.fsmod`
- In eine laufende Installation einspielen (Entwicklung, ohne Katalog): `python3 werkzeuge/modul_einspielen.py <ordner> [--daten <Datenort>]`, danach FloraSpec neu starten.
- Update über den Katalog: `version` in `modul.json` erhöhen, signieren, im Katalog-Repo `python3 bauen.py <FloraSpec>` + Release.
- Update von 1.12: Beim ersten Start übernimmt FloraSpec die früher mitgelieferten Module, die an waren (`module_umzug()` in `bausteine/module.py`).
- Tests holen die Module aus dem Katalog-Repo daneben (`tests/modulquelle.py`, sonst `FLORASPEC_MODUL_QUELLE`).
- Anleitung für eigene Module: `docs/MODULE-ENTWICKELN.md`, Vorlage `beispiele/giessplan/`; jeder Einhängepunkt einmal: `tests/module/hallo/`. Schnittstelle: `bausteine/module.py` (Klasse `ModulKontext`).
- Verwaltung im Browser: Einstellungen → Module (`/module`), dort auch Modul-Katalog und Einrichtungs-Assistent (`/assistent`).
- Katalog bauen: `python3 werkzeuge/katalog_bauen.py *.fsmod -o katalog.json` (offizieller Schlüssel).

## Schnittstelle API 1.5 (was `fs` in `einrichten(fs)` kann)

| Aufruf | Wofür |
|---|---|
| `fs.seite(pfad, fn, recht=None)` / `fs.post(pfad, fn, recht="system")` | Seite / Formular unter `/m/<id>/<pfad>`; `fn(anfrage)` → HTML, dict (JSON), `(bytes, typ)` oder `fs.umleiten(…)`; `anfrage.query`, `.form`, `.dateien`, `.konto` |
| `fs.rahmen(titel, inhalt)` | fertige FloraSpec-Seite um eigenes HTML (Menü, Hell/Dunkel, Rechte-Filter) |
| `fs.menue(titel, pfad, symbol, recht, bereich="uebersicht", reihenfolge=700)` | Menüpunkt (Bereiche: uebersicht, hilfe, konto) |
| `fs.einstellungen({...})`, `fs.einstellung(name)`, `fs.einstellungen_setzen({...})` | eigene Einstellungen mit Standardwerten |
| `fs.einstellungs_thema(key, titel, fn, symbol, text, kategorie="module", recht="system")` | Thema in den Einstellungen (Seitenleiste, Menü, Suche, /system) |
| `fs.uebersicht(key, titel, fn, ort="alle")` | Karte auf der Startseite (`alle`) oder Block/Kachel in jeder Kamera-Übersicht (`bloecke`/`kacheln`, `fn(kamera_id)`), frei anordenbar |
| `fs.karten(fn)` | Karten der Einfachen Ansicht als **Daten** (Titel, Ampeln, Text, Knopf) – zeichnet der Kern, später auch die App |
| `fs.geraetetyp(typ, fn, recht="kameras")` | Geräte auf der Seite Gerätestatus (Zustandszeilen als Daten) |
| `fs.workspaces()`, `fs.seite/post(…, ebene="workspace")`, `fs.workspace_adresse(ws, pfad)`, `fs.uebersicht(…, ort="workspace")` | *1.1:* Workspaces auflisten, Seiten unter `/w/<ws>/m/<id>/…` (`anfrage.workspace`), Karte auf der Workspace-Seite |
| `fs.geraete()`, `fs.geraet_speichern(typ, gid=None, name, symbol, workspace, einstellungen)`, `fs.geraet_loeschen(gid)` | *1.1:* eigene Geräte, einem Workspace zugeordnet |
| `fs.messwert(ws, groesse, wert, geraet, name)`, `fs.messwert_aktuell(ws, groesse, hoechstens_min)`, `fs.groesse(key, titel, einheit, nachkomma)` | *1.1:* gemeinsamer Messwert-Speicher, eigene Messgrößen |
| `fs.zeitleiste(ws, text)`, `fs.benachrichtigen(titel, text, workspace)` | *1.1:* Zeitleiste des Workspace; Meldung auf Desktop/Telegram/ntfy |
| `fs.lan_json(adresse, pfad, timeout)` | *1.1:* JSON von einem Gerät im Heimnetz holen (nur private Adressen, ohne Weiterleitung) |
| `fs.lan_json(…, kopf={…})`, `fs.lan_post(adresse, pfad, felder, kopf, timeout, datei)` | *1.5:* mit eigenen Kopfzeilen lesen; Formular oder Datei an ein Gerät im Heimnetz schicken → `(Status, dict)` |
| `fs.usb` | *1.5, nur offizielle Module:* ESP32 per USB prüfen und bespielen (`pruefen`, `starten`, `stand`, `fertig`, `geraete`, `bereit`; `EspUsb` in `bausteine/flashen.py`). Das WLAN setzt FloraSpec selbst ein, das Modul sieht das Passwort nie |
| `fs.geheim(text)` / `fs.geheim_lesen(text)` | *1.1:* Passwörter verschlüsselt ablegen |
| `fs.assistent_schritt(key, titel, text, pfad="/", recht="kameras")` | *1.2:* nächster Schritt nach dem Einrichtungs-Assistenten (z. B. „Sensor anlernen“) |
| `fs.meldeweg(key, senden, hat)` | *1.3:* eigener Weg für Warnungen: `senden(konten, titel, text, foto)`, `hat(konto)`; konten = `{"id", "name"}` |
| `fs.skript(js)`, `fs.stil(css)` | *1.4:* Skript bzw. CSS mit Einmal-Code – nacktes `<script>`/`<style>` blockiert der Browser |
| `fs.bei(art, name, *werte)` | *1.4:* Attribute statt `onclick="…"`; die Funktion meldet dein Skript mit `aktion({name:function(el,…){…}})` an |
| `fs.aufgabe(fn, name)` | Hintergrund-Faden, wird nach Absturz neu gestartet |
| `fs.ereignis(art, fn)` / `fs.ausloesen(was, **daten)` | Ereignisse: `foto.neu`, `durchgang.gestartet`, `durchgang.abgeschlossen`, `stunde`, `tag`, `module.geladen`, `messwert.neu` (`workspace, groesse, wert, quelle, pflanze, zeit`), `sensor.geaendert` (`kamera`), eigene `<id>.<was>` |
| `fs.recht(key, titel, text)` | eigenes Recht für die Rollenverwaltung → id für `recht=` |
| `fs.oeffentlich({...})` / `fs.modul(id)` | Funktionen für andere Module freigeben / nutzen (nur mit `braucht`/`kann` in modul.json) |
| `fs.faq(key, frage, antwort)`, `fs.anleitung(key, titel, text)` | Hilfe des Moduls – nur sichtbar, solange es läuft |
| `fs.T(schluessel)`, `fs.e(text)`, `fs.adresse(pfad)`, `fs.daten`, `fs.melde(text)` | Texte aus `sprachen/`, HTML-Maskierung, eigene Adressen, eigener Datenordner, Protokoll |

Ein Fehler in `einrichten()` (oder länger als 20 s) schaltet nur dieses Modul ab; Fehler in Seiten, Menü, Karten,
Ereignissen usw. landen im Protokoll mit dem Namen des Moduls, der Rest von FloraSpec läuft weiter.

## Kern-Module (nur offiziell signiert)

Die meisten mitgelieferten Module sind **Kern-Module**: frühere Bausteine von FloraSpec, die jetzt einzeln an- und
ausschaltbar sind (Liste mit Inhalt: `bausteine/README.md`, Tabelle „Kern-Module“). Ihr `modul.json` nennt in
`"bausteine"` die Python-Dateien, die FloraSpec **vor** dem Start in seinen gemeinsamen Namensraum lädt (wie die Dateien in
`bausteine/`). Sie haben damit vollen Zugriff auf den Kern und melden sich mit den Funktionen aus `bausteine/einhaengen.py` an
(`route()`, `einst_thema_anmelden()`, `haken_anmelden()` …; Übersicht in `bausteine/README.md`, Abschnitt „Kern-Module“).

- Nur **offiziell signierte** Module dürfen das; ein fremdes Modul mit `"bausteine"` wird nicht geladen. Module von Dritten
  benutzen ausschließlich `fs` (oben).
- Ist ein Kern-Modul aus, existieren seine Namen nicht. Der Kern prüft `modul_an("id")` oder benutzt Haken.
- Die Signatur gilt für die genauen Bytes: `.gitattributes` verhindert, dass Git unter Windows Zeilenenden umwandelt.
- Fällt ein mitgeliefertes Modul aus (beschädigt, Datei fehlt), steht das als rote Karte auf jeder Seite und es gibt eine Meldung.
- Ein-/Ausschalten, Installieren und Updates gelten wie bei allen Modulen erst nach dem Neustart.
- `__init__.py` mit `einrichten(fs)` gibt es trotzdem (für fs-Anmeldungen, darf leer sein).
- Texte: `sprachen/de.json` + `en.json` des Moduls, Schlüssel wie bisher (z. B. `brand.titel`), gelesen mit dem normalen `T()`.
