# Bausteine von FloraSpec

Bis Dezember 2026 stand das ganze Programm in einer Datei (`floraspec.py`, fast 14 000 Zeilen). Jetzt ist es nach
Themen aufgeteilt:

- **`floraspec_kern/`** – ein echtes, eigenständiges Python-Paket mit der reinen Bildauswertung (Blattfläche, Gelb,
  Tracker, Bewegung, Schärfe, Anzeige ablesen, Substrat, Brand, Klima-Formeln, Sonnenzeiten). Es kennt weder
  Webserver noch Dateien, Einstellungen oder Texte – Bilder und Zahlen rein, Ergebnisse raus. Genau dieses Paket
  soll später auch in der Android-App laufen (Python per Chaquopy), damit es die Auswertung nur einmal gibt.
- **`bausteine/`** – der Rest des Programms, je Thema eine Datei. `floraspec.py` lädt sie in der Reihenfolge der
  Liste `BAUSTEINE` in **einen gemeinsamen Namensraum**: Alles verhält sich so, als stünde es wie früher in einer
  Datei. Jeder Baustein kann jede Funktion eines anderen benutzen, ohne Import.

## Regeln

- Neuer Code kommt in den Baustein, zu dessen Thema er gehört (Logik und die Karten/Seiten dazu zusammen).
- Neue Seiten, Menüpunkte, Einstellungs-Themen, Hintergrundaufgaben usw. **anmelden** (`bausteine/einhaengen.py`: `route()`,
  `menue_anmelden()`, `aufgabe_anmelden()` …) statt sie in webserver/navigation/start fest einzutragen – so wie Module.
- Skripte immer mit `SKRIPT` statt `<script>` beginnen, Stile mit `STIL` statt `<style>`, Klicks mit `bei_ereignis()` statt
  `onclick="…"`, Rückfragen mit `data-frage="…"` – alles andere blockiert der Browser (Content-Security-Policy, Erklärung in
  `grundlagen.py`). `tests/csp_test.py` findet Verstöße.
- Neuer Baustein: Datei anlegen und in `BAUSTEINE` in `floraspec.py` eintragen. Die Reihenfolge zählt nur für Code,
  der schon beim Laden läuft (z. B. Konstanten, die aus anderen Konstanten berechnet werden). Funktionen dürfen
  alles aufrufen, was irgendein Baustein definiert.
- Jeder Name wird nur in einem Baustein definiert. Sonst überschreibt der spätere den früheren, und genau so ein
  Fehler steckte vor der Aufteilung in `gelb_maske()`.
- `floraspec_kern` bleibt rein: kein `T()`, keine Dateien, keine Einstellungen, kein Zugriff auf Bausteine. Was eine
  Kern-Funktion braucht, bekommt sie als Argument. Die Bausteine holen den Kern in `bausteine/analyse.py`.
- Bausteine sind keine Module: nicht `import`ieren und keinen Docstring an den Dateianfang schreiben (er würde
  `__doc__` des gemeinsamen Namensraums überschreiben). Der Kopf ist ein Kommentar.
- Python 3.11 muss reichen (Raspberry Pi OS): keine f-Strings mit denselben Anführungszeichen innen wie außen.

## Kern-Module (seit Schritt 8 des modularen Umbaus)

Fachliche Zusätze, die nicht jeder braucht, liegen nicht mehr hier, sondern als **Kern-Module** in `module/<id>/`
(seit 1.13 nur noch `demo` im Hauptprojekt, alle anderen im Katalog-Repo `floraspec-module/module/<id>/`):
`beschnitt`, `brand`, `demo`, `display`, `einbinden`, `freecam`, `kamera`, `sensoren`, `smarthome`, `steckdosen`, `telegram`, `tracker`, `verbund` (Tabelle unten).
Ihr Code läuft genauso im gemeinsamen Namensraum (Liste `"bausteine"` in `modul.json`), aber nur, wenn das Modul an ist.
Daraus folgen zwei Regeln für den Kern:

- **Der Kern ruft nie direkt eine Funktion eines Kern-Moduls auf.** Entweder fragt er `modul_an("id")` (z. B. bevor er einen
  Link auf eine Seite des Moduls zeigt) oder er bietet einen **Haken** an, an dem sich das Modul anmeldet.
- Ein Kern-Modul darf alles aus dem Kern benutzen, aber nichts aus einem anderen Kern-Modul, das es nicht in `braucht`
  (oder mit `modul_an()`-Prüfung in `kann`) nennt.

Ohne das Modul `kamera` ist jeder Platz ein „Grow ohne Kamera“: `hat_kamera(c)` fragt, ob es eine benutzbare Kamera gibt,
`abschnitte_da()`/`KAMERA_THEMEN` (ansicht.py) blenden Formular-Abschnitte und Themen aus. Gespeicherte Werte bleiben.
Einen Link auf „Neue Kamera“ immer mit `neue_kamera_ziel()` bauen.

`tests/modul_aus_test.py` startet FloraSpec einmal ohne jedes einzelne Kern-Modul, ohne alle und mit allen und klickt in
beiden Ansichten alle Seiten durch. Nach jeder Änderung an einem Modul oder an dessen Nahtstellen laufen lassen (~1 Min).

Der Systemtest startet am Ende ohne alle Kern-Module neu, klickt alle Seiten durch und drückt „Foto jetzt“ (ohne Kamera-Modul: kein Foto, kein Fehler) – so fällt auf, wenn der
Kern doch noch einen Namen eines Moduls braucht.

### Haken (`haken_anmelden(name, fn)`, `haken(name, …)` in `einhaengen.py`)

| Haken | Wer ruft | Argumente → Ergebnis |
|---|---|---|
| `foto_hell` | `auswerten()` (Modul `kamera`) nach jedem hellen, gemessenen Foto | `cfg, zeit, daten, bild` (Schlüsselwörter) |
| `frei_foto` | `frei_ablegen()` (Modul `freecam`) nach jedem Freecam-Foto | `cfg, zeit, pfad, daten` |
| `frei_intervall` | `frei_intervall(cfg)` | `cfg` → Minuten oder `None` (das erste Nicht-None gilt) |
| `frei_felder` / `frei_lesen` | Einstellungsformular der Freecam | `c` → HTML / `form, c` → dict mit neuen Werten |
| `pause_karte` | Hinweis oben auf jeder Seite während einer Pause | `pause` → HTML oder "" |
| `pause_abgelaufen` | Aufnahme-Schleife, wenn eine Pause zu lange dauert | `pause` → True, wenn das Modul sie beendet hat |
| `oeffentlich_get` | Webserver vor der Anmeldung | `handler, url` → True, wenn beantwortet |
| `login_unten` | Login-Seite | → HTML |
| `kamera_status` | Kern oder Modul hat `/status` eines Geräts gelesen | `status` (dict mit Sensorwerten) |
| `kamera_wechsel` | Platz hat eine andere Kamera bekommen oder wurde gelöscht | `kamera_id` |
| `alle_sensoren` | Seite „Alle Sensoren“ | → HTML-Karte |
| `kalender_nachricht` | Kalender, wenn ein Termin mit jemandem geteilt wird | `konto_id, text, e, termin` |
| `kalender_hinweis` | Kalender-Seite und Termin-Formular | `"seite"`/`"formular", konto` → HTML |
| `umstellen` | beim Laden der Konten: alte Einträge des Moduls umziehen | – |
| `konto_karten` / `konten_hinweis` | Seite „Mein Konto“ / „Konten“ | → HTML |
| `konten_spalte` | Tabelle der Konten | ohne Argument: Überschrift, mit `konto`: Zelle |
| `ew_wege` / `ew_pruefen` / `ew_setzen` | einfacher Assistent, Schritt „Warnungen“ | `wert` → (Wege, Felder) / `weg, wert` → Fehlertext / `weg, wert` → nächste Adresse |

Weitere Einhängepunkte für Kern-Module: `kamera_faden_anmelden(name, fn)` (Faden je Kamera, `kam.wecker(name)` weckt ihn),
`einst_thema_anmelden(..., ort="k"|"s"|"/pfad", nach=…)` (Kategorie auch als Tupel), `einst_meldung(schlüssel)`,
`oeffentlich_post_anmelden("/api/…", fn)`, `sprachschluessel_anmelden(fn)` (zusammengesetzte Textschlüssel für
`--sprachen-pruefen`), dazu die Listen `NUR_ERWEITERT`, `HILFE_THEMEN`, `FAQ_THEMEN`, `USB_VERWENDUNGEN`,
`NOTFALL_NACHRICHTEN` und `STANDARD` (Einstellungen je Kamera), in die ein Kern-Modul beim Laden einträgt.

## Prüfen

- `python3 tests/systemtest.py` und `LANG=en_US.UTF-8 python3 tests/systemtest.py --sprache en`
- `python3 tests/regression_test.py`: Fehler, die es schon einmal gab (schnell, ohne Webserver).
- `python3 tests/blatt_aus_test.py`: Kamera ohne Blatterkennung – Fotos ja, Messung nein, keine Fehler (~5 s).
- `python3 tests/katalog_test.py`: neue Installation nur mit Demo, Assistent und Katalog installieren mit Abhängigkeiten, Umzug von 1.12 (~1 Min).
- `python3 tests/module_test.py`: Modulverwaltung (Signatur, Hochladen, Bestätigen, Lader, Kern-Module, Einrichtungs-Assistent, Katalog, FAQ der Module), ~2 Min.
- `python3 tests/modul_aus_test.py [modul …]`: jedes Kern-Modul einzeln aus, alle aus, alle an.
- `python3 tests/beispielmodul_test.py`: Beispielmodul `beispiele/giessplan` läuft mit der aktuellen Schnittstelle (~5 s).
- `python3 floraspec.py --sprachen-pruefen` liest alle Bausteine und den Kern nach benutzten Texten durch.

## floraspec_kern

| Modul | Inhalt | Zeilen |
|---|---|---|
| `bild.py` | Bild-Werkzeuge: Analysegröße, Raster, zusammenhängende Flächen, Pflanzen-Markierungen, Farben (die Blatterkennung selbst ist seit 1.13 das Modul `blatt`) | 101 |
| `wachstum.py` | Wachstum: Tageswerte (Median) und durchschnittliches Wachstum pro Tag | 54 |
| `schaerfe.py` | Schärfe und Helligkeit eines Fotos (Schärfe-Assistent, Kontrast-Autofokus) | 33 |
| `bewegung.py` | Kamera bewegt? Kantenbild des Hintergrunds und Vergleich mit einem Referenzbild | 63 |
| `marke.py` | Bezugsmarke (3 Punkte im L) finden, Druck-SVG | 212 |
| `sonne.py` | Sonnenauf- und -untergang (NOAA-Formel, offline) | 29 |
| `klima.py` | Klima: Sättigungsdampfdruck, VPD, Einordnung gegenüber Richtwerten | 25 |
| `belichtung.py` | Belichtung nach der Pflanze: Helligkeit der Blätter (inkl. Gelb), Urteil dunkler/heller | 54 |
| `qr.py` | QR-Code (Byte-Modus, Fehlerkorrektur M, Version 1–10) als Matrix oder SVG – für den Smart-Life-Login | 239 |
| `beschnitt.py` | Beschnitt-Ausgleich im Wachstum (eingetragene Beschnitte zählen nicht als Schrumpfen); Eintragen/Prüfen bringt das Modul `beschnitt` | 95 |
| `ampel.py` | Ampeln für die einfache Ansicht: Bereich (Richtwert ±10 %, geglättet), Trend (gut/schlecht je Größe), Status, Stillstand beim Zuwachs, Zunahme gelber Blätter, „Was ist zu tun?“-Schlüssel | 298 |
| `ed25519.py` | Ed25519-Signaturen prüfen (RFC 8032), rein in Python; nimmt `cryptography`, wenn vorhanden – für signierte Module | 100 |
| `modulpaket.py` | Inhalt eines Moduls für die Signatur (sortierte Dateiliste mit SHA-256), Dateinamen prüfen, Versionen vergleichen – gleiche Rechnung in FloraSpec und `werkzeuge/modul_packen.py` | 90 |

## Kern-Module (`module/<id>/` im Katalog-Repo, `demo` hier)

| Modul | Inhalt | braucht | Zeilen |
|---|---|---|---|
| `blatt` | Blatterkennung: Blattfläche je Pflanze, gelbe Blätter, Messbild (`/overlay`), `MESS_VERSION`; das Kamera-Modul misst nur mit ihr (`modul_an("blatt")`), ohne sie nur Fotos. Einstellungen „Erkennung“ nur mit ihr (`THEMA_MODUL` in ansicht.py). | `kamera` | 315 |
| `beschnitt` | Pause zum Schneiden mit Fotos vorher/nachher: FloraSpec prüft, ob wirklich Blätter fehlen, trägt es ins Tagebuch ein und zählt den Schnitt nicht als Schrumpfen. | `kamera`, `blatt` | 349 |
| `brand` | Die Kamera prüft alle 2 Minuten, ob im Bild Flammen oder Rauch auftauchen, und meldet es sofort an alle – als Zusatz zum Rauchmelder, nie statt ihm. | `kamera` | 131 |
| `demo` | Zeigt vor dem ersten Login in Bildern, was FloraSpec kann (Seite /demo ohne Anmeldung). | – | 80 |
| `display` | ESP32-Displays (CYD, 7-Zoll-Board) per USB einrichten; FloraSpec schickt ihnen Klima, Boden und ein Vorschaubild – signiert, mit Firmware-Update über WLAN. | – | 853 |
| `einbinden` | Neue Kameras per USB bespielen oder im WLAN finden und sicher einbinden – mit eigenem Zertifikat und Passwort je Kamera. | – | 745 |
| `freecam` | Kamera ohne Pflanzen: Livebild und Fotos nach festem Plan, auch als Zusatzkamera für einen Durchgang. | `kamera` | 243 |
| `kamera` | Fotos nach Plan (Blattfläche misst `blatt`), Livebild, Schärfe, Fotospeicher und Firmware der Kameras. Ohne dieses Modul sind alle Plätze Grows ohne Kamera – Tagebuch, Klima und Kalender laufen weiter. | – | 2522 |
| `sensoren` | Temperatur, Luftfeuchte, VPD und Bodenfeuchte: messen, von Hand eintragen, abgleichen, warnen – mit Verlauf und Richtwerten. | – | 1566 |
| `smarthome` | Gibt Klima, Boden, Durchgang und Steckdosen an Home Assistant (MQTT), Apple Home (HomeKit) und Kurzbefehle/Siri weiter. Alle Anbindungen ab Werk aus. | – | 1945 |
| `steckdosen` | WLAN-Steckdosen (Tuya/Smart Life lokal, Shelly, Tasmota) nach Lichtplan, Zeitplan, Intervall oder Klima-Regel schalten, mit Stromverbrauch. | – | 1335 |
| `telegram` | Schickt Warnungen mit Foto, Kalender-Aufträge und Erinnerungen aufs Handy – über deinen eigenen Telegram-Bot oder über ntfy. Ohne dieses Modul stehen Warnungen nur in der App. | – | 723 |
| `tracker` | Liest zusätzlich aus dem Foto: Tiere auf der Gelbtafel zählen (Befall melden), Thermo-/Hygrometer-Anzeige ablesen, Erde feucht oder trocken. Dazu die Trackercam (Freecam nach Tracker-Plan). | `kamera` | 996 |
| `verbund` | Mehrere Kameras helfen sich: Eine mit SD-Karte sammelt die Fotos der anderen, wenn FloraSpec aus ist – auf Wunsch arbeiten sie ganz selbstständig. | `kamera` | 614 |

## Bausteine (in Ladereihenfolge)

| Baustein | Inhalt | Zeilen |
|---|---|---|
| `grundlagen.py` | Grundlagen: Importe, Datenorte, Standard-Einstellungen, Kamera-Objekt, Protokoll | 426 |
| `analyse.py` | Auswertung: bindet floraspec_kern ein (reine Bildauswertung, auch für die App) | 22 |
| `sprache.py` | Sprachpakete und T() für alle Texte | 164 |
| `einhaengen.py` | Einhängepunkte: Sammelstellen, an denen sich Bausteine und Module anmelden – Hintergrundaufgaben, Adressen mit Recht (`route`), Menü-Blöcke, Einstellungs-Themen, Übersicht, Karten der Einfachen Ansicht, Gerätetypen, Ereignisse, Zusatztexte; `CHEF`/`ALLE` | 482 |
| `konfiguration.py` | Konfiguration, verschlüsselte Felder, Änderungsprotokoll, JSON sicher schreiben/lesen | 394 |
| `workspaces.py` | Workspaces (Zelt, Beet …): Licht, Standort, Pflanzen, Durchgang; Brücke zu den Kamera-Einträgen, Datenumzug, Geräte der Module | 564 |
| `messwerte.py` | Messwert-Speicher und Zeitleiste je Workspace (SQLite) | 386 |
| `kamera.py` | Verbindung zu den Geräten (HTTPS, gemerktes Zertifikat, `/status`), Kamera-Infos, Firmware-Versionen, `hat_kamera()`; fotografieren und messen macht das Modul `kamera` | 200 |
| `messungen.py` | Messungen lesen und schreiben (CSV), Markierungen, Korrektur über Umhängungen hinweg, Erreichbarkeit | 192 |
| `warnungen.py` | Warnungen: speichern, anzeigen, Desktop-Meldung, `benachrichtigen()` | 159 |
| `nachrichten.py` | Nachrichten aufs Handy: wer bekommt was; die Wege (Telegram, ntfy) bringt das Modul `telegram` | 137 |
| `speicherplatz.py` | Speicherplatz: Wächter, Messbilder löschen | 199 |
| `ausreisser.py` | Ausreißer: merken und anzeigen (nachmessen: Module `kamera` und `sensoren`) | 57 |
| `marke.py` | Bezugsmarke und wackelnde Halterung: gespeicherte Werte je Foto verrechnen | 53 |
| `licht.py` | Licht: Lichtplan, Sonnenzeiten, Ort suchen | 118 |
| `grow.py` | Grow: Starten, Abschließen, Fortsetzen, Pause, CSV | 349 |
| `beschnitt.py` | Beschnitt-Ausgleich im Wachstum (eingetragene Beschnitte zählen nicht als Schrumpfen); Eintragen/Prüfen bringt das Modul `beschnitt` | 103 |
| `tagebuch.py` | Tagebuch je Grow | 370 |
| `grows.py` | Grows: Liste, Download (ZIP), Löschen | 187 |
| `netzwerk.py` | Netzwerk: Zugriff im WLAN; Anfragen an Geräte im Heimnetz (`lan_anfrage`, `lan_post`) | 145 |
| `dienst.py` | Dienst: Neustart, Beenden, Öffnen | 126 |
| `kameramodus.py` | Modus eines Platzes (Pflanzen, Freecam, Tracker) und Freecam-Ordner; Hinweiskarte, wenn das Modul `freecam` aus ist | 103 |
| `zugang.py` | Zugang: Passwörter, Sitzungen, Login-Sperre | 198 |
| `konten.py` | Konten: Chef, Rollen (bis 4, je 20 Mitglieder) mit Rechten, Erstanmeldung, Konto-Seite | 893 |
| `rechte.py` | Rechte: welche Seite/welcher Knopf welches Recht braucht (eine Tabelle für Webserver und Ausblenden) | 153 |
| `ansicht.py` | Ansicht je Konto: einfach (Ampeln, wenige Einstellungen) oder erweitert; Gäste immer einfach; Tabelle NUR_ERWEITERT für Einstellungen, Menü, Suche und das Lesen der Formulare; Umschalter | 149 |
| `steckbrief.py` | Steckbrief: Profilbild und Aufgabe (Jobbeschreibung) je Konto | 109 |
| `tls.py` | HTTPS: eigene Zertifizierungsstelle (Name Constraints), Server-Zertifikat, TLS-Kontext, Server mit Verbindungsgrenzen | 368 |
| `zertifikat.py` | Zertifikat eintragen: Seite /zertifikat, Download, Eintragen per Knopf/Startmenü | 110 |
| `werksreset.py` | Werksreset | 101 |
| `flashen.py` | Werkzeug zum Bespielen per USB (esptool) für die Module `einbinden` und `display`, `EspUsb` (= `fs.usb`), `neue_kamera_ziel()` | 277 |
| `wlan.py` | WLAN der Kameras: Netze suchen, speichern | 155 |
| `aussehen.py` | Aussehen: Hintergrund, eigenes Logo, Abzeichen | 263 |
| `hilfe.py` | Hilfe (?-Knöpfe) und FAQ | 106 |
| `oberflaeche.py` | Weboberfläche: CSS, Menüleiste, Seitenrahmen seite() | 247 |
| `navigation.py` | Navigation: Menüleiste mit Untermenüs, Einstellungs-Zentrale (Seitenleiste, Startseite) | 552 |
| `suche.py` | Suche (Strg+K) und Teil-Nachladen | 241 |
| `uebersicht.py` | Übersicht: Hinweise, Diagramme, Pflanzen-Chips, Startseite, Alle Kameras | 628 |
| `workspace_seiten.py` | Seiten `/workspaces` und `/w/<id>/` | 290 |
| `einfach.py` | Einfache Ansicht: Ampel-Karte je Pflanze (Verlauf als Farbband), Einrichtungs-Assistent mit 4 Fragen, gebündelte Nachrichten (≤ 1 je Pflanze / 6 Std.), „⚙ angepasst“ und „Alles auf Standard“ | 723 |
| `anordnung.py` | Übersicht frei anordnen: Blöcke, Kacheln und Infos je Konto verschieben und ausblenden | 143 |
| `kalender.py` | Kalender: Termine, Aufträge, Bestätigen, Erinnerungen per Telegram | 594 |
| `pflanzenprofile.py` | Pflanzenprofile | 392 |
| `klima.py` | Klima: Werte lesen, VPD, Richtwerte der Phase (Seite und Eintragen: Modul `sensoren`) | 196 |
| `boden.py` | Bodenfeuchte und Abgleich: Werte lesen und umrechnen | 67 |
| `sensoren.py` | Mehrere Sensoren je Gerät: erkennen, Hauptsensoren, Namen | 258 |
| `einstellungen.py` | Einstellungen: Formular, Prüfen, Reiter Grow/Kamera, System-Seite, Änderungsprotokoll | 746 |
| `einrichten.py` | Einrichten: neuer Platz, neuer Grow | 116 |
| `fehlerbericht.py` | Fehlerbericht | 246 |
| `update.py` | Update (nur auf Knopfdruck) und Sicherung | 442 |
| `kameras_verwalten.py` | Kameras zuordnen und löschen | 332 |
| `geraete.py` | Gerätestatus: Diagnose der Kameras (Temperatur, WLAN, Speicher, Fehlerliste, Strom/INA219), des FloraSpec-Rechners, der Steckdosen und Displays | 443 |
| `module.py` | Module: Lader (Signatur/Vertrauen, API-Version, Abhängigkeiten, Fehler schalten nur das Modul ab), Schnittstelle `fs` (ModulKontext), Seiten `/m/<id>/…`, Seite „Module“ (ein/aus, hochladen, fremde bestätigen), FAQ/Anleitungen der Module | 1091 |
| `katalog.py` | Modul-Katalog: signierte Liste von GitHub (nur auf Knopfdruck), Prüfung Signatur + SHA-256, Installieren/Update aus der Liste | 158 |
| `assistent.py` | Einrichtungs-Assistent „Was hast du?“: Pakete (Module nach `pakete` in modul.json) ein-/ausschalten, nächste Schritte (Kern + `fs.assistent_schritt`) | 176 |
| `webserver.py` | Webserver: Sicherheits-Kopfzeilen und Handler (alle Routen) | 1107 |
| `start.py` | Start: alte Daten umziehen, main() | 165 |
