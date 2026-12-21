<p align="center"><picture><source media="(prefers-color-scheme: dark)" srcset="marke/floraspec-logo-quer-hell.svg"><img src="marke/floraspec-logo-quer.svg" alt="FloraSpec" width="420"></picture></p>

<p align="center"><b>Messen statt raten: FloraSpec behält deine Pflanzen im Blick – von der Fensterbank bis zum Gewächshaus.<br>Mit Kameras, Sensoren und deinem Team. Lokal, ohne Cloud, ohne Abo.</b></p>

<p align="center"><a href="README.md">🇬🇧 English</a> · <a href="docs/HANDBUCH.md">📖 Handbuch</a> · <a href="https://github.com/artetremo-cell/floraspec/releases">⬇ Download</a> · <a href="https://github.com/artetremo-cell/floraspec/issues">🐞 Problem melden</a> · <a href="https://discord.gg/wp8vjTJ9bn">💬 Discord</a></p>

> [!WARNING]
> **Beta – work in progress.** FloraSpec ist ein Hobbyprojekt, an dem noch fleißig gearbeitet wird. Es läuft bei mir jeden Tag, ist aber **keine fertige Software**: Rechne mit Fehlern und Änderungen von Version zu Version. Bitte verlass dich bei nichts Wichtigem darauf, sichere Fotos, die dir wichtig sind, und [melde Probleme](https://github.com/artetremo-cell/floraspec/issues) – das hilft sehr.

<p align="center"><img src="marke/demo/uebersicht.jpg" alt="Übersicht eines Pflanzenplatzes: Wachstum, Blattfläche, Klima und Diagramme" width="860"></p>

## Was ist FloraSpec?

FloraSpec ist ein Überwachungswerkzeug für **Pflanzen aller Art**. Es misst alles, was sich an und um eine Pflanze messen lässt – Wachstum, Blattfarbe, Licht, Temperatur, Luftfeuchte, Bodenfeuchte – und sagt dir rechtzeitig, wenn etwas nicht stimmt. Du musst kein Profi sein: FloraSpec ist genauso für Menschen gedacht, deren Daumen nicht ganz so grün ist.

**Für wen?**
- 🪴 **Zuhause** – die Orchidee auf der Fensterbank, Monstera, Kakteen, Kräuter in der Küche
- 🍅 **Balkon, Garten und Gewächshaus** – Hobbygärtner, Selbstversorger, Permakultur
- 🌹 **Züchter und Sammler** – Rosen, Orchideen, Chilis, Bonsai, Raritäten
- 🏡 **Vereine und Gemeinschaftsgärten** – Kleingarten-, Züchter- und Anbauvereine aller Art, mit Rollen, Kalender und Aufgaben
- 🔬 **Profis und Indoor-Anbau** – Kunstlicht, Klimasteuerung, viele Plätze gleichzeitig, egal welche Pflanze

**Wie?**

- **📷 Kameras** messen von oben die Blattfläche und zeigen das **Wachstum pro Tag in %**. Sie warnen bei gelben Blättern, ausgefallenem Licht oder Rauch und machen nebenbei einen Zeitraffer.
- **🌡 Sensoren und Werte**: Temperatur, Luftfeuchte, VPD mit Richtwerten je Phase, Bodenfeuchte. Sensoren steckst du direkt an die Kamera, FloraSpec erkennt sie selbst; oder es liest ein Hygrometer im Kamerabild ab, oder du trägst Werte von Hand ein. **Auch ganz ohne Kamera** nutzbar: Tagebuch, Klima und Kalender laufen trotzdem. Eigenständige Sensor-ESP32s sind geplant.
- **🔌 Schalten**: Licht, Lüfter, Heizung oder Pumpe über WLAN-Steckdosen, nach Zeitplan oder Messwert.
- **👥 Für Teams**: du bist Chef und legst bis zu 4 Rollen mit eigenen Rechten an, jede Person mit Profilbild und Aufgabe, dazu ein **Kalender** mit Aufträgen, Zusagen und Erinnerungen per **Telegram**.

Alles läuft auf deinem eigenen Rechner oder Raspberry Pi. Keine Cloud, kein Konto bei irgendwem, keine Daten, die das Haus verlassen.

## Ein Blick hinein

| | |
|:---:|:---:|
| <img src="marke/demo/alle.jpg" alt="Alle Kameras" width="420"><br>**Alle Pflanzenplätze auf einen Blick** | <img src="marke/demo/klima.jpg" alt="Klima und VPD" width="420"><br>**Klima & VPD mit Richtwerten** |
| <img src="marke/demo/kalender.jpg" alt="Kalender" width="420"><br>**Kalender mit Aufträgen und Erinnerungen** | <img src="marke/demo/tagebuch.jpg" alt="Tagebuch" width="420"><br>**Tagebuch mit Fotos** |
| <img src="marke/demo/telegram.jpg" alt="Konten" width="420"><br>**Team: Chef und Rollen** | <img src="marke/demo/handy.jpg" alt="Auf dem Handy" width="200"><br>**Auch auf dem Handy** |

*Bilder mit Beispieldaten. Vor der ersten Anmeldung zeigt FloraSpec sie auch selbst unter „Demo ansehen“.*

## Was FloraSpec kann

**📈 Wachstum messen**
- Foto alle 30 Minuten, Blattfläche je Pflanze (bis zu 16 pro Kamera), Wachstum pro Tag, Durchschnitt und Gesamt
- Diagramme, Overlay zum Prüfen der Erkennung, ein Tagesfoto in voller Auflösung für den Zeitraffer
- Kamera höher hängen ohne Sprung in der Kurve; nach Updates der Erkennung misst FloraSpec von selbst neu

**🌡 Klima, Sensoren und Pflanzenprofile**
- Temperatur, Luftfeuchte und **VPD** mit Richtwerten je Phase und für Tag und Nacht, Kälte- und Hitzewarnung
- Pflanzenprofile mit Richtwerten je Phase – 57 eingebaut (Kräuter, Gemüse, Beeren, Obstbäume, Blumen, Zimmerpflanzen, Kakteen, Sammelprofile für Fensterbrett, Balkon und Garten) plus Cannabis, eigene für jede Pflanze anlegen, importieren, exportieren
- Hygrometer im Kamerabild automatisch ablesen, Substrat feucht oder trocken, Gelbtafel-Tracker für Schädlinge

**🔔 Warnungen – auf dem Desktop, per Telegram oder ntfy**
- Kamera weg, Licht aus oder Lampe ausgefallen, gelbe Blätter (auch wenn sie langsam mehr werden), Wachstum steht still, Sprünge, Speicher knapp
- 🔥 Rauch- und Flammenverdacht als Zusatz (kein Ersatz für einen Rauchmelder!)
- Jede Person bekommt nur, was sie betrifft

**👥 Team und Organisation**
- **Chef und Rollen**: allein ganz ohne Kontenverwaltung; im Team bis zu 4 frei benannte Rollen mit frei wählbaren Rechten, je bis zu 20 Mitglieder, auf Wunsch nur für bestimmte Workspaces; Chef-Platz übergebbar
- **📅 Kalender**: Aufträge vergeben und bestätigen lassen, offene Einträge zum Eintragen, Erinnerung 15, 30 oder 60 Minuten vorher – bestätigen geht auch direkt in Telegram
- Profilbild und Aufgabe für jede Person, Änderungsprotokoll

**🌱 Durchgänge und Tagebuch**
- **🏠 Workspaces**: Zelt, Beet, Balkon oder Raum ist der Mittelpunkt, nicht die Kamera. Jeder Workspace hat Licht, Standort, Pflanzen und Messwerte, dazu beliebige Kameras und Sensoren – oder gar keine Kamera
- Tagebuch mit Fotos, Suche und Notizen für den nächsten Durchgang (z. B. die nächste Saison)
- Abgeschlossene Durchgänge als ZIP herunterladen, fortsetzen oder löschen

**🔌 Steckdosen, Smarthome und Displays**
- **WLAN-Steckdosen** direkt im Heimnetz: Tuya/Smart Life, dazu Shelly und Tasmota (noch ungetestet) – Lichtplan, Zeitplan, Intervall oder Klima-Regel, mit Stromverbrauch und Höchstdauer
- **Home Assistant** (MQTT) und **Apple Home / Siri** – ab Werk aus, mit Anleitung
- **Touch-Displays** mit Klima und Vorschaubild: 2,8″ („Cheap Yellow Display“) oder 7″
- **📡 WLAN-Wächter** (ab Werk aus): merkt mit ESP32-Sensoren an den Funkwellen, ob ein Zelt offen steht oder sich im Raum etwas bewegt – ohne Kamera. Praktische Hilfe, keine Alarmanlage. Firmware ist dabei: ESP32 oder ESP32-S3 anstecken, FloraSpec spielt sie auf.

**🧩 Einfach zu bedienen**
- **Module**: Herunterladen musst du nur das Grundprogramm – Kamera, Sensoren, Steckdosen, Smarthome, Displays, Telegram … kommen aus dem Modul-Katalog; der Assistent „Was hast du?“ installiert das Passende
- **📚 Modul-Katalog**: weitere Module wie den **Gießplan** auf Knopfdruck nachladen ([Katalog](https://github.com/floraspec-app/module)). Eigene Module sind möglich ([Anleitung](docs/MODULE-ENTWICKELN.md))
- **🚦 Einfache und erweiterte Ansicht** je Konto: einfach = je Pflanze eine Karte mit Ampeln (🟢 🟡 🔴 plus Zeichen und Wort) und einem klaren Satz „Was ist zu tun?“, Einrichtung in 4 Fragen, gebündelte Nachrichten; erweitert = alle Zahlen, Diagramme und Einstellungen. Umschalten jederzeit, nichts geht verloren
- Einrichtungsassistent, Suche über alle Einstellungen (Strg+K), ein **?** an jeder Einstellung, FAQ und Schritt-für-Schritt-Anleitungen in der App
- Übersicht frei anordnen, helles und dunkles Design, eigener Hintergrund, Deutsch und Englisch
- Läuft im Browser – am PC, auf dem Tablet und auf dem Handy im WLAN

**🔒 Sicher und privat**
- HTTPS, Passwörter nur als Hash, Sperre nach Fehlversuchen, aus dem Internet unerreichbar
- Kameras werden per USB eingebunden: eigener Schlüssel, eigenes Zertifikat und ein Passwort, das niemand sieht
- Der Browser führt nur Skripte aus, die FloraSpec selbst gekennzeichnet hat; Module und Geräte-Firmware sind signiert
- Updates nur auf Knopfdruck und nur, wenn geprüft ist, dass sie wirklich aus diesem Repository stammen

👉 Jede Funktion im Detail: **[Handbuch](docs/HANDBUCH.md)**

## Schnellstart

**Windows 10/11:** Unter [Releases](https://github.com/artetremo-cell/floraspec/releases) `FloraSpec-Setup-<Version>.exe` herunterladen und starten – alles Nötige ist dabei. Meldet Windows „Der Computer wurde durch Windows geschützt“: *Weitere Informationen → Trotzdem ausführen* (der Installer ist nicht kostenpflichtig signiert).

**Linux:**

```bash
sudo apt install git python3-pil esptool
git clone https://github.com/artetremo-cell/floraspec.git
cd floraspec
./install.sh --autostart      # Desktop-Verknüpfung, startet nach jeder Anmeldung
```

**Raspberry Pi:** genauso, dazu ein paar Tipps für den Dauerbetrieb – siehe [Handbuch → Raspberry Pi](docs/HANDBUCH.md#raspberry-pi).

Danach **https://localhost:8090** öffnen. Warnt der Browser vor dem Zertifikat: FloraSpecs eigenes Zertifikat einmal je Gerät eintragen (Link auf der Anmeldeseite, unter Windows macht das der Installer) – dann ist Ruhe. Verschlüsselt ist die Verbindung so oder so. Dann führt der Assistent durch alles Weitere.

## Was du brauchst

| | |
|---|---|
| **Einen Rechner, der durchläuft** | Linux, Windows 10/11 oder ein Raspberry Pi (ab Pi 3B+ oder Zero 2 W). Python 3.8+ und Pillow – sonst nichts. |
| **Optional: Kamera** | ESP32-S3-Kameramodul mit PSRAM (z. B. „ESP32-S3 CAM N16R8“ mit OV3660 oder OV5640), ein USB-Netzteil und eine feste Halterung über den Pflanzen. FloraSpec spielt die Firmware selbst auf – ohne Arduino und ohne Programmieren. |
| **Optional: Sensoren** | Direkt an die Kamera: DHT22 und kapazitive Bodenfeuchte-Sensoren (getestet), dazu DHT11, DS18B20, SHT3x/SHT4x, AHT20 und BME280 (eingebaut, noch ungetestet). Wie man sie anschließt, erklären die **📘 Anleitungen** in der App. |
| **Optional: Steckdosen, Display** | WLAN-Steckdosen (Tuya/Smart Life, Shelly, Tasmota) und ein Touch-Display (ESP32-2432S028R oder ESP32-S3-Touch-LCD-7B). |
| **Optional: Telegram** | Für Warnungen und Erinnerungen aufs Handy über einen eigenen Bot. |
| **Optional: ntfy** | Warnungen als Push aufs Handy über die App „ntfy“ – je Konto einschaltbar, ab Werk aus. |

## Die FloraSpec-Familie

| | |
|---|---|
| **[FloraSpec für Android](https://github.com/floraspec-app/floraspec-android)** | Nur mit dem Handy: Foto machen, Befund bekommen, Wachstum verfolgen |
| **[FloraSpec Scout](https://github.com/floraspec-app/floraspec-scout)** | Findet heraus, welche Pins an deinem ESP32 frei sind, mit Verkabelungsanleitung |
| **[FloraSpec Guard](https://github.com/floraspec-app/floraspec-guard)** | Eigenständiger Wächter für einen Pflanzenplatz mit Display, Sensor und Kamera, ganz ohne PC |
| **[Modul-Katalog](https://github.com/floraspec-app/module)** | Zusatzmodule für FloraSpec |

## Hilfe

- In FloraSpec: das **?** an jeder Einstellung, dazu **❓ FAQ** und **📘 Anleitungen** im Menü **❔ Hilfe**
- Das **[Handbuch](docs/HANDBUCH.md)** mit allen Details
- Fragen, Ideen, Austausch: unser **[Discord-Server](https://discord.gg/wp8vjTJ9bn)** (Deutsch und Englisch)
- Fehler gefunden? **🐞 Fehler melden** beim Protokoll füllt einen Bericht vor (ohne persönliche Daten) – oder direkt ein [Issue](https://github.com/artetremo-cell/floraspec/issues) anlegen

## Über das Projekt

> **Neuer Name:** FloraSpec hieß bis Dezember 2026 **Planty healthcare**. Planty ist nicht verschwunden – Planty ist jetzt unser Maskottchen 🌱. Bestehende Installationen und Kameras laufen nach dem Update einfach weiter – dieses erste Update aber von Hand installieren ([so geht's](docs/HANDBUCH.md#update--sicherung)), der Update-Knopf von Planty-Versionen findet das umbenannte Projekt nicht.

FloraSpec ist zusammen mit **Claude** (KI-Assistent von Anthropic) in [Claude Code](https://claude.com/claude-code) entstanden. Ich habe beschrieben, was ich brauche, Claude hat bestehende Ansätze recherchiert, das Programm geschrieben und mit meiner Kamera getestet, und ich habe es ausprobiert und Rückmeldung gegeben.

Unten rechts auf jeder Seite sind wir beide zu sehen – *vibecoding is cool*. Der Schriftzug ist in der Schrift [Caveat](https://github.com/googlefonts/caveat) gesetzt (SIL Open Font License), das Muster im Hintergrund hat Claude gezeichnet.

Für Entwickler: Aufbau des Programms im [Handbuch → Programmaufbau](docs/HANDBUCH.md#programmaufbau), Tests mit `python3 tests/systemtest.py`, Demo-Bilder mit `python3 werkzeuge/demo_bilder.py`.

## Lizenz

**[PolyForm Noncommercial 1.0.0](LICENSE.md)** (außer der Kamera-Firmware in `firmware/`, die unter der [Apache License 2.0](firmware/LICENSE-APACHE-2.0.txt) steht): Nutzen, Ändern und Weitergeben ist für **nicht-kommerzielle** Zwecke frei. Bei der Weitergabe den Lizenztext (oder dessen URL) und die Zeile `Required Notice` beilegen.

**Kommerzielle Nutzung** braucht eine eigene Lizenz. Kontakt: **artetremo@gmail.com**

© 2026 yingasamo
