# Eigene Module für FloraSpec entwickeln

FloraSpec besteht aus einem **Grundprogramm** (Kameras und Pflanzen, Workspaces, Klima, Pflanzenprofile, Einfache
Ansicht, Tagebuch, Kalender, Konten) und **Modulen**, die man ein- und ausschaltet oder nachinstalliert. Ein Modul
ist ein Ordner mit Python-Code und Texten. Diese Anleitung zeigt, wie du eins baust, testest und weitergibst.

Vorlage: **`beispiele/giessplan/`** – ein kleines, vollständiges Modul (Gießplan je Workspace mit Ampel, Einstellungen,
Zeitleiste, Meldung, Hilfe). Kopier den Ordner und bau ihn um. Vollständige Liste aller Aufrufe:
[`module/README.md`](../module/README.md) („Schnittstelle“).

## 1. Aufbau

```
giessplan/
├── modul.json          Steckbrief
├── __init__.py         def einrichten(fs): … – hier meldet sich das Modul an
├── sprachen/de.json    Texte (Schlüssel → Text), Pflicht
├── sprachen/en.json    dieselben Schlüssel auf Englisch
└── …                   weitere .py-Dateien (from . import teil), Bilder, Firmware …
```

`modul.json`:

```json
{
  "id": "giessplan",                       // a–z, 0–9, _ ; 2–32 Zeichen, eindeutig
  "name": {"de": "Gießplan", "en": "Watering plan"},
  "version": "1.0.0",                      // höhere Version = Update
  "api": "1.2",                            // welche Schnittstelle du brauchst (läuft auf jedem Kern 1.x ≥ 1.2)
  "autor": "Dein Name",
  "beschreibung": {"de": "…", "en": "…"},
  "berechtigungen": ["meldungen"],         // was du tust – wird vor dem Bestätigen angezeigt
  "braucht": {"anderes_modul": ">=1.0"},   // optional: ohne das läuft dein Modul nicht
  "kann": {"steckdosen": ""},              // optional: benutzt es, wenn vorhanden
  "pakete": ["steuerung"],                 // optional: erscheint im Einrichtungs-Assistenten unter diesem Paket
  "standard_an": true                      // nur für offizielle Module: ab Werk an?
}
```

(Kommentare sind nur hier zur Erklärung – JSON selbst kennt keine.)

## 2. `einrichten(fs)`

FloraSpec ruft beim Start `einrichten(fs)` auf. Darin meldest du an, was dein Modul kann – es läuft nichts „von
allein“. `fs` ist deine einzige Verbindung zu FloraSpec:

```python
def einrichten(fs):
    fs.einstellungen({"tage": 3, "erinnern": False})              # Standardwerte
    fs.menue("name", "/", symbol="💧")                              # Menüpunkt → /m/giessplan/
    fs.seite("/", lambda a: uebersicht(fs))                         # GET-Seite
    fs.seite("/", lambda a: seite(fs, a.workspace), ebene="workspace")   # /w/<ws>/m/giessplan/
    fs.post("/gegossen", lambda a: gegossen(fs, a.workspace), recht=fs.recht("giessen", "recht.titel"),
            ebene="workspace")
    fs.karten(lambda: karten(fs))                                   # Einfache Ansicht (Daten, kein HTML)
    fs.ereignis("tag", lambda daten: erinnern(fs))                  # einmal am Tag
    fs.faq("was", "faq.was.frage", "faq.was.antwort")
```

Wichtig:

- **Nur `fs` benutzen.** Greif nicht in FloraSpec-Interna (`import floraspec` o. Ä.) – die ändern sich ohne Ankündigung,
  `fs` dagegen bleibt in allen 1.x-Versionen gleich (neue Versionen fügen nur hinzu).
- **Texte** kommen aus `sprachen/*.json` über `fs.T("schluessel", platzhalter=wert)`. Titel in `menue`, `faq`,
  `einstellungs_thema` usw. sind Textschlüssel.
- **HTML**: fremden Text immer mit `fs.e(text)` maskieren. `fs.rahmen(titel, inhalt)` setzt deine Seite in den
  FloraSpec-Rahmen (Menü, Hell/Dunkel).
- **Skripte und Klicks** (ab API 1.4, also `"api": "1.4"` angeben): FloraSpec lässt im Browser nur Skripte mit einem
  Einmal-Code laufen. Ein nacktes `<script>` oder `onclick="…"` wird deshalb **still blockiert**. Stattdessen:

  ```python
  f'<button type="button" {fs.bei("click", "giessen", 3)}>💧</button>'      # statt onclick="giessen(3)"
  + fs.skript('aktion({giessen:function(knopf,menge){knopf.textContent=menge+" l"}})')   # statt <script>…</script>
  + fs.stil('.gruen{color:green}')                                          # statt <style>…</style>
  f'<form method="post" action="…" data-frage="{fs.e(frage)}">'             # vorher nachfragen, statt onsubmit="return confirm(…)"
  ```

  `fs.bei` kennt `click`, `change`, `input` und `submit`. Gibt die Funktion `false` zurück, unterbleibt die normale Wirkung
  (Link folgen, Formular senden). Daten für das Skript mit `json.dumps(...).replace("<", "\\u003c")` einsetzen.
  `style="…"` direkt an Elementen geht weiter. Meldet der Browser in der Konsole „Content-Security-Policy“, fehlt hier etwas.
- **Rechte**: `fs.seite` ist ohne Angabe für jedes angemeldete Konto sichtbar, `fs.post` ohne Angabe „system“ (Einstellungen für ganz FloraSpec) – gib für alles andere ein passendes Recht an.
  Eigene Rechte mit `fs.recht(...)` erscheinen in der Rollenverwaltung.
- **Daten** gehören in `fs.daten` (eigener Ordner, bleibt beim Update erhalten). Erst in eine Hilfsdatei schreiben,
  dann umbenennen – dann geht bei einem Stromausfall nichts kaputt.
- **Meldungen, Netzwerk, Steuerung ab Werk aus.** Wer etwas will, schaltet es ein.
- **Fehler** in deinem Modul legen nur dein Modul lahm: Ein Fehler in `einrichten()` (oder länger als 20 s) schaltet
  es ab, Fehler in Seiten, Karten oder Ereignissen landen mit deinem Modulnamen im Protokoll.
- **Hintergrund**: `fs.aufgabe(fn)` startet einen Faden (wird nach einem Absturz neu gestartet), `fs.ereignis("stunde"
  | "tag" | "foto.neu" | …)` ruft dich bei Ereignissen auf.

### Karten für die Einfache Ansicht

Karten sind **Daten**, kein HTML – FloraSpec zeichnet sie (später auch die Android-App):

```python
{"titel": "Gießplan", "symbol": "💧",
 "ampeln": [{"name": "Zelt", "stufe": "gelb", "wort": "vor 3 Tagen", "tun": "Gießen und eintragen."}],
 "knopf": {"text": "Öffnen", "ziel": fs.workspace_adresse(wid, "/")}}
```

`stufe`: `gruen`, `gelb`, `rot` oder `grau`.

## 3. Ausprobieren

1. Ordner nach `<Datenordner>/daten/module_installiert/<id>/` kopieren – oder packen und hochladen (Schritt 4).
   Datenordner: bei einem Git-Checkout der Programmordner, bei installierten Versionen `~/.local/share/floraspec`
   (Windows: `%LOCALAPPDATA%\FloraSpec`), oder wohin `FLORASPEC_DATEN` zeigt.
2. FloraSpec neu starten. Unter **Einstellungen → Module** erscheint dein Modul als **fremdes Modul** mit Warnung;
   einmal bestätigen (Chef-Konto + Passwort).
3. Nach jeder Änderung neu starten. Ändert sich der Inhalt eines unsignierten Moduls, fragt FloraSpec erneut – mit
   eigenem Entwickler-Schlüssel (unten) nicht.

Ein automatischer Test lohnt sich: `tests/beispielmodul_test.py` zeigt, wie man ein Modul ohne Browser lädt und
seine Seiten, Karten und Ereignisse aufruft.

## 4. Packen, signieren, weitergeben

```bash
python3 werkzeuge/modul_packen.py --neuer-schluessel ~/mein-modulschluessel.pem   # einmal; gut aufheben, nie teilen
python3 werkzeuge/modul_packen.py mein_modul --schluessel ~/mein-modulschluessel.pem
# → mein_modul-1.0.0.fsmod
```

Die `.fsmod`-Datei lädt man unter **Einstellungen → Module → Modul hochladen** hoch. Signaturstufen:

| Stufe | Bedeutung | Verhalten |
|---|---|---|
| ✅ offiziell | vom FloraSpec-Projekt signiert | läuft ohne Nachfrage |
| ☑️ geprüft | fremdes Modul, vom FloraSpec-Projekt gegengezeichnet | läuft ohne Nachfrage |
| 🔑 Entwickler | mit deinem Schlüssel signiert | einmal bestätigen; Updates mit demselben Schlüssel ohne Nachfrage |
| ⚠️ fremd | unsigniert oder Inhalt passt nicht zur Signatur | bestätigen, nach jeder Änderung erneut |

**Ehrlicher Hinweis:** Module laufen im selben Python-Prozess wie FloraSpec. `berechtigungen` sind eine Ansage, keine
Sperre – deshalb die Warnung bei fremden Modulen. Installier nur Module, deren Herkunft du vertraust.

## 5. Modul-Katalog

Offizielle (und gegengezeichnete) Module stehen im **Modul-Katalog**: einer signierten Liste `katalog.json`, die
zusammen mit den `.fsmod`-Dateien an einem GitHub-Release hängt. FloraSpec lädt sie nur auf Knopfdruck
(Einstellungen → Module → Katalog laden), prüft die Signatur und beim Installieren Größe und SHA-256 jedes Pakets.

Katalog bauen (nur mit dem offiziellen Schlüssel):

```bash
python3 werkzeuge/katalog_bauen.py dist/*.fsmod -o dist/katalog.json
# dann katalog.json + alle .fsmod als Dateien eines Releases hochladen
```

Willst du dein Modul in den Katalog bringen: Quelltext öffentlich machen und im FloraSpec-Discord bzw. als Issue
melden; nach einer Durchsicht wird es gegengezeichnet („geprüft“) und aufgenommen.

## 6. Versionen und Updates

- Neue Version = höhere `version` in `modul.json`. Gleiche id: die höhere Version gewinnt.
- `api`: Kern 1.x führt nur Neues ein, ein Modul mit `"api": "1.0"` läuft auch auf 1.4. Verlangt dein Modul eine neuere
  API als der Kern hat, bleibt es mit Hinweis aus.
- Installieren, Entfernen, Ein- und Ausschalten gelten nach dem Neustart (macht FloraSpec selbst).

## 7. Kern-Module (nur für das FloraSpec-Projekt)

Die offiziellen Module `kamera`, `sensoren`, `beschnitt`, `tracker`, `brand`, `display`, `steckdosen`, `smarthome`,
`telegram`, `freecam`, `einbinden`, `verbund` und das mitgelieferte `demo` sind **Kern-Module**: offiziell signiert,
mit `"bausteine"` in `modul.json`, und ihr Code läuft direkt im Namensraum von FloraSpec (wie früher als Baustein).
Das ist nur für offizielle Module erlaubt; fremde Module mit `"bausteine"` lädt FloraSpec nicht. Seit 1.13 liegt ihr
Quelltext im Katalog-Repo [`floraspec-app/module`](https://github.com/floraspec-app/module) (`module/<id>/`), im
Hauptprojekt nur noch `module/demo/`. Details: `module/README.md` und `bausteine/README.md`.
