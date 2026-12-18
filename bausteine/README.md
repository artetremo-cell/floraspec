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

## Prüfen

- `python3 tests/systemtest.py` und `LANG=en_US.UTF-8 python3 tests/systemtest.py --sprache en`
- `python3 tests/regression_test.py`: Fehler, die es schon einmal gab (schnell, ohne Webserver).
- `python3 tests/module_test.py`: Modulverwaltung (Signatur, Hochladen, Bestätigen, Lader, FAQ der Module), ~1 Min.
- `python3 floraspec.py --sprachen-pruefen` liest alle Bausteine und den Kern nach benutzten Texten durch.

## floraspec_kern

| Modul | Inhalt | Zeilen |
|---|---|---|
| `bild.py` | Blattfläche: grüne und gelbe Pixel, zusammenhängende Flächen, Pflanzen-Markierungen, Overlay-Bild | 337 |
| `wachstum.py` | Wachstum: Tageswerte (Median) und durchschnittliches Wachstum pro Tag | 54 |
| `schaerfe.py` | Schärfe und Helligkeit eines Fotos (Schärfe-Assistent, Kontrast-Autofokus) | 33 |
| `bewegung.py` | Kamera bewegt? Kantenbild des Hintergrunds und Vergleich mit einem Referenzbild | 63 |
| `marke.py` | Bezugsmarke (3 Punkte im L) finden, Druck-SVG | 212 |
| `sonne.py` | Sonnenauf- und -untergang (NOAA-Formel, offline) | 29 |
| `klima.py` | Klima: Sättigungsdampfdruck, VPD, Einordnung gegenüber Richtwerten | 25 |
| `tracker.py` | Tracker: Gelbtafel im markierten Bereich finden (darf pendeln), Tiere gegen den Ortshintergrund zählen und nach Größe einordnen (ohne KI) | 153 |
| `anzeige.py` | Anzeige ablesen: 7-Segment-Ziffern eines Thermo-/Hygrometers im Foto | 193 |
| `substrat.py` | Substrat: Kennzahl der Erdoberfläche (feucht/trocken) und Einordnung | 47 |
| `brand.py` | Rauch- und Flammenverdacht: Merkmale eines Bildes und Vergleich mit früheren Bildern | 51 |
| `belichtung.py` | Belichtung nach der Pflanze: Helligkeit der Blätter (inkl. Gelb), Urteil dunkler/heller | 54 |
| `qr.py` | QR-Code (Byte-Modus, Fehlerkorrektur M, Version 1–10) als Matrix oder SVG – für den Smart-Life-Login | 239 |
| `beschnitt.py` | Beschneiden: Foto vorher/nachher vergleichen (entfernt, verfärbt, neu), Vergleichsbild, Urteil (Blätter weg / nur verfärbt / Kamera verrutscht / nichts) | 61 |
| `ampel.py` | Ampeln für die einfache Ansicht: Bereich (Richtwert ±10 %, geglättet), Trend (gut/schlecht je Größe), Status, Stillstand beim Zuwachs, Zunahme gelber Blätter, „Was ist zu tun?“-Schlüssel | 298 |
| `ed25519.py` | Ed25519-Signaturen prüfen (RFC 8032), rein in Python; nimmt `cryptography`, wenn vorhanden – für signierte Module | 100 |
| `modulpaket.py` | Inhalt eines Moduls für die Signatur (sortierte Dateiliste mit SHA-256), Dateinamen prüfen, Versionen vergleichen – gleiche Rechnung in FloraSpec und `werkzeuge/modul_packen.py` | 90 |

## Bausteine (in Ladereihenfolge)

| Baustein | Inhalt | Zeilen |
|---|---|---|
| `grundlagen.py` | Grundlagen: Importe, Datenorte, Standard-Einstellungen, Kamera-Objekt, Protokoll | 390 |
| `analyse.py` | Auswertung: bindet floraspec_kern ein (reine Bildauswertung, auch für die App) | 22 |
| `sprache.py` | Sprachpakete und T() für alle Texte | 142 |
| `einhaengen.py` | Einhängepunkte: Sammelstellen, an denen sich Bausteine und Module anmelden – Hintergrundaufgaben, Adressen mit Recht (`route`), Menü-Blöcke, Einstellungs-Themen, Übersicht, Karten der Einfachen Ansicht, Gerätetypen, Ereignisse, Zusatztexte; `CHEF`/`ALLE` | 353 |
| `konfiguration.py` | Konfiguration, verschlüsselte Felder, Änderungsprotokoll, JSON sicher schreiben/lesen | 388 |
| `workspaces.py` | Workspaces (Zelt, Beet …): Licht, Standort, Pflanzen, Durchgang; Brücke zu den Kamera-Einträgen, Datenumzug, Geräte der Module | 494 |
| `messwerte.py` | Messwert-Speicher und Zeitleiste je Workspace (SQLite) | 328 |
| `kamera.py` | Kamera: Verbindung (HTTPS, Zertifikat), Bildeinstellungen, Foto machen, Livebild | 450 |
| `belichtung.py` | Belichtung nach der Pflanze: Korrektur der Kamera-Automatik langsam nachregeln, Umstellung beim Update | 79 |
| `fokus.py` | Schärfe & Fokus: Autofokus (OV5640) und Schärfe-Assistent | 239 |
| `messungen.py` | Messungen: CSV, Einmessen/Korrektur, Erreichbarkeit, auswerten() nach jedem Foto | 412 |
| `warnungen.py` | Warnungen: speichern, Desktop-Meldung, benachrichtigen, Prüfungen nach jedem Foto | 268 |
| `telegram.py` | Telegram: Bot, Verbinden-Links, Versand, Karten auf Einstellungen/Konto | 551 |
| `speicherplatz.py` | Speicherplatz: Wächter, Messbilder löschen | 196 |
| `ausreisser.py` | Ausreißer: nachmessen, dann glauben (Blattfläche und Klima) | 185 |
| `bewegung.py` | Kamera bewegt? (App-Seite: Referenzbild, Prüfung, neu einmessen) | 92 |
| `marke.py` | Wackelige Halterung und Bezugsmarke: Ausgleich je Foto, Druckvorlage, Overlay | 231 |
| `licht.py` | Licht: Lichtplan, Sonnenzeiten, Ort suchen, Lichtkontrolle | 179 |
| `grow.py` | Grow: Umhängen, Starten, Aufräumen, Neu berechnen, Abschließen, Fortsetzen, CSV | 540 |
| `beschnitt.py` | Beschneiden: Pause zum Schneiden, Vorher/Nachher-Prüfung mit Tagebuch-Eintrag, Nachtragen, Ausgleich im Wachstum | 412 |
| `tagebuch.py` | Tagebuch je Grow | 368 |
| `grows.py` | Grows: Liste, Download (ZIP), Löschen | 174 |
| `netzwerk.py` | Netzwerk: Zugriff im WLAN | 55 |
| `dienst.py` | Dienst: Neustart, Beenden, Öffnen | 126 |
| `aufnahme.py` | Aufnahme: Uhr abwarten, Foto-Schleife je Kamera | 148 |
| `freecam.py` | Freecam: Fotos ohne Messung, Modus-Wahl | 316 |
| `tracker.py` | Tracker (App-Seite): Gelbtafel-Kamera, Befall melden, Karten | 257 |
| `zugang.py` | Zugang: Passwörter, Sitzungen, Login-Sperre | 198 |
| `konten.py` | Konten: Chef, Rollen (bis 4, je 20 Mitglieder) mit Rechten, Erstanmeldung, Konto-Seite | 836 |
| `rechte.py` | Rechte: welche Seite/welcher Knopf welches Recht braucht (eine Tabelle für Webserver und Ausblenden) | 159 |
| `ansicht.py` | Ansicht je Konto: einfach (Ampeln, wenige Einstellungen) oder erweitert; Gäste immer einfach; Tabelle NUR_ERWEITERT für Einstellungen, Menü, Suche und das Lesen der Formulare; Umschalter | 139 |
| `steckbrief.py` | Steckbrief: Profilbild und Aufgabe (Jobbeschreibung) je Konto | 109 |
| `tls.py` | HTTPS: eigene Zertifizierungsstelle (Name Constraints), Server-Zertifikat, TLS-Kontext, Server mit Verbindungsgrenzen | 368 |
| `zertifikat.py` | Zertifikat eintragen: Seite /zertifikat, Download, Eintragen per Knopf/Startmenü | 110 |
| `werksreset.py` | Werksreset | 100 |
| `usb.py` | Kamera per USB einbinden (flashen mit esptool) | 509 |
| `kamera_wlan.py` | Kamera im WLAN einbinden (Einrichtungsmodus ab floraspec-10: mDNS-Suche, Bestätigung per BOOT-Taster) | 288 |
| `wlan.py` | WLAN der Kameras: Netze suchen, speichern | 155 |
| `aussehen.py` | Aussehen: Hintergrund, eigenes Logo, Abzeichen | 263 |
| `demo.py` | Demo: Bildergalerie vor dem ersten Login, Democam ohne eigene Kamera | 70 |
| `hilfe.py` | Hilfe (?-Knöpfe) und FAQ | 97 |
| `oberflaeche.py` | Weboberfläche: CSS, Menüleiste, Seitenrahmen seite() | 247 |
| `suche.py` | Suche (Strg+K) und Teil-Nachladen | 224 |
| `uebersicht.py` | Übersicht: Hinweise, Diagramme, Pflanzen-Chips, Startseite, Alle Kameras | 607 |
| `workspace_seiten.py` | Seiten `/workspaces` und `/w/<id>/` | 290 |
| `einfach.py` | Einfache Ansicht: Ampel-Karte je Pflanze (Verlauf als Farbband), Einrichtungs-Assistent mit 4 Fragen, gebündelte Nachrichten (≤ 1 je Pflanze / 6 Std.), „⚙ angepasst“ und „Alles auf Standard“ | 705 |
| `anordnung.py` | Übersicht frei anordnen: Blöcke, Kacheln und Infos je Konto verschieben und ausblenden | 137 |
| `kalender.py` | Kalender: Termine, Aufträge, Bestätigen, Erinnerungen per Telegram | 658 |
| `pflanzenprofile.py` | Pflanzenprofile | 392 |
| `klima.py` | Klima: Temperatur, Luftfeuchte, VPD, Richtwerte, Klima-Seite | 550 |
| `boden.py` | Sensoren an der Kamera: Bodenfeuchte (Einmessen, Karte, Warnung), Abgleich Temperatur/Luftfeuchte, Messwerte aus dem Kameraspeicher | 491 |
| `sensoren.py` | Mehrere Sensoren je Kamera (ab floraspec-17, automatisch erkannt): Hauptsensoren, Rohwerte aller Sensoren, Karte „Sensoren an der Kamera“, Abgleich/Einmessen weiterer Sensoren | 758 |
| `anzeige.py` | Anzeige ablesen (App-Seite): Einrichten, Auswerten nach jedem Foto | 129 |
| `substrat.py` | Substrat feucht/trocken (App-Seite) | 129 |
| `tracker_einrichten.py` | Tracker einrichten: Gelbtafel, Hygrometer und Erde auf einem Foto markieren, Trackercam-Übersicht | 354 |
| `einstellungen.py` | Einstellungen: Formular, Prüfen, Reiter Grow/Kamera, System-Seite, Änderungsprotokoll | 731 |
| `einrichten.py` | Einrichten: neue Kamera, neuer Grow, Pflanzen markieren | 204 |
| `fehlerbericht.py` | Fehlerbericht | 242 |
| `update.py` | Update (nur auf Knopfdruck) und Sicherung | 421 |
| `brand.py` | Rauch- und Flammenverdacht (App-Seite: Schleife, Melden) | 110 |
| `puffer.py` | Fotospeicher der Kamera (ab floraspec-7) | 405 |
| `verbund.py` | Kamera-Verbund (ab floraspec-8), selbstständiger Verbund, Warnungen und Handys an der Server-Kamera (ab floraspec-11) | 589 |
| `kamera_ota.py` | Kamera-Firmware über WLAN aktualisieren | 135 |
| `kameras_verwalten.py` | Kameras zuordnen und löschen | 340 |
| `geraete.py` | Gerätestatus: Diagnose der Kameras (Temperatur, WLAN, Speicher, Fehlerliste, Strom/INA219), des FloraSpec-Rechners, der Steckdosen und Displays | 541 |
| `display.py` | Display (CYD): per USB einrichten, Werte und Vorschaubild signiert ans Display schicken, Seite /display | 779 |
| `steckdosen.py` | Steckdosen: Tuya lokal (3.3/3.4/3.5), Shelly, Tasmota; Smart-Life-QR-Login, Lichtplan/Zeitplan/Intervall/Klima-Regel, Strom, Seite /steckdosen | 1276 |
| `smarthome.py` | Smarthome: gemeinsame Geräteliste (Klima, Boden, Durchgang, Steckdosen) für alle Anbindungen, Schalten, Siri-Fragen und Schlüssel (/api/smarthome), Seite /smarthome mit Anleitungen; alle Anbindungen ab Werk aus | 602 |
| `smarthome_mqtt.py` | Home Assistant: eigener MQTT-3.1.1-Client (ohne Zusatzpaket), MQTT Discovery, Befehle für Steckdosen | 336 |
| `smarthome_homekit.py` | Apple Home: eigene HomeKit-Bridge (HAP über IP: mDNS, SRP-Koppeln, pair-verify, ChaCha20-Poly1305, Ereignisse) | 989 |
| `module.py` | Module: Lader (Signatur/Vertrauen, API-Version, Abhängigkeiten, Fehler schalten nur das Modul ab), Schnittstelle `fs` (ModulKontext), Seiten `/m/<id>/…`, Seite „Module“ (ein/aus, hochladen, fremde bestätigen), FAQ/Anleitungen der Module | 762 |
| `webserver.py` | Webserver: Sicherheits-Kopfzeilen und Handler (alle Routen) | 1407 |
| `start.py` | Start: alte Daten umziehen, main() | 145 |
