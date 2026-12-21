# FloraSpec – Handbuch

**[← Zurück zur Startseite](../README.de.md)** · **[🇬🇧 English manual](MANUAL.md)**

Alles im Detail: jede Funktion, Hardware, Installation, Bedienung und wie gemessen wird. In FloraSpec selbst erklären die **?**-Knöpfe jede Einstellung direkt, das Menü oben rechts führt zu **❓ FAQ** und **📘 Anleitungen**.

## Funktionen

- **Einrichtungsassistent** beim ersten Start und für jeden neuen Durchgang: Schritt für Schritt Kamera, Pflanzen, Lichtplan, Fotos, Aufbewahrung, Warnungen und Erkennung einstellen. Zum Schluss die Pflanzen im Bild anklicken, dann startet die Messung. Alles wird als **Startprotokoll** ins Protokoll geschrieben
- **Bis zu 16 Pflanzen pro Kamera**: Jede Pflanze wird per Klick im Bild markiert und einzeln gemessen, solange sie getrennt steht. Wachsen Pflanzen zusammen, misst FloraSpec für sie nur noch die **gemeinsame Blattfläche (Gesamtmasse)** und sagt einmal Bescheid. Trennen sie sich wieder, gibt es automatisch wieder Einzelwerte
- **Standort und Herkunft**: je Kamera innen, Gewächshaus oder außen, Kunstlicht, Tageslicht oder beides (z. B. Gewächshaus) und die verwendete Lampe, je Pflanze Art (z. B. Orchidee, Tomate, Rose – passt sie zu einem Pflanzenprofil, gelten dessen Richtwerte; nur bei Cannabis zusätzlich Photoperiodisch oder Autoflower), Sorte (z. B. „San Marzano“) und Samen oder Steckling – steht in der Übersicht. Bei Samen lässt sich das Saatdatum eintragen: Der Durchgang zählt dann ab diesem Tag, die Tage bis zum ersten Kamerafoto erscheinen als Keimphase. Bei Tageslicht gibt es keinen Lichtplan und keine Lichtwarnungen (draußen ist es nachts eben dunkel), dunkle Fotos werden einfach nicht gemessen. Mit eingetragenem Ort (z. B. „Hamburg“, einmalig über OpenStreetMap gesucht, oder direkt Breite, Länge) berechnet FloraSpec Sonnenauf- und -untergang selbst – ohne Internet – und macht nachts gar keine Fotos
- **Tagebuch** je Durchgang: Gedanken, Beobachtungen, Pflege und Probleme mit Datum, betroffenen Pflanzen und Fotos (vom Handy hochladen oder das aktuelle Kamerafoto anhängen). Durchsuchbar und nach Art filterbar, nach Durchgangstagen sortiert. Mit 📌 gemerkte Notizen erscheinen beim nächsten Durchgang wieder; beim Abschließen wandert das Tagebuch mit ins Archiv
- **🌡 Klima & VPD**: Temperatur und Luftfeuchte von Hand eintragen – für den ganzen Durchgang oder einzelne Pflanzen. FloraSpec berechnet das **VPD** (Dampfdruckdefizit am Blatt, Blatt standardmäßig 2 °C kühler als die Luft) und zeigt den Verlauf der letzten 14 Tage. Bei Cannabis lässt sich die **Phase** wählen (Wachstum, Frühe Blüte, Blüte, Endblüte); dann vergleicht FloraSpec jeden Wert mit üblichen Richtwerten (✓ / ↓ / ↑, abschaltbar). Mit einem **Sensor direkt an der Kamera** (z. B. DHT22) kommen Temperatur/Luftfeuchte von selbst (siehe [Sensoren an der Kamera](#sensoren-an-der-kamera)) – oder FloraSpec liest ein Hygrometer im Kamerabild selbst ab (siehe [Hygrometer im Bild ablesen](#hygrometer-im-bild-ablesen))
- **💧 VPD auf einen Blick**: Die Übersicht zeigt den aktuellen VPD als große Kachel – farbig mit „im/unter/über dem Richtwert“, dazu Temperatur, Luftfeuchte und Zeitpunkt (Hinweis, wenn der Wert älter als 6 Std. ist)
- **📚 Pflanzenprofile**: Phasen einer Pflanze mit Richtwerten für VPD, Temperatur und Luftfeuchte – eingebaut 57 Profile – von Basilikum, Tomate (Sorte „Harzfeuer“) und Orchidee (Phalaenopsis) über Gemüse, Beeren, Obstbäume, Balkon- und Zimmerpflanzen bis zu Sammelprofilen für Fensterbrett, Balkon und Garten – plus Cannabis – bearbeitbar, „Zurücksetzen“ holt die Auslieferungswerte zurück; eigene im Editor anlegen oder als `.json` importieren/exportieren (z. B. Tomate, Basilikum, Orchidee). Je Phase wahlweise **🌙 Nachtwerte** (gelten, wenn die Lampe laut Lichtplan aus ist, bei Tageslicht mit Ort nach Sonnenuntergang) und empfohlene **💡 Lichtstunden** (Hinweis, wenn Lichtplan oder Tageslänge nicht passen), fürs Profil eine **❄ Kälte- und 🔥 Hitzegrenze** mit Warnung (Desktop, Telegram). FloraSpec wählt das Profil automatisch über die Pflanzenart: Beim Einrichten des Durchgangs schlägt das Feld „Art“ deine Profile vor, zeigt unter jeder Pflanze, welches Profil passt (sonst „Profil anlegen“), und Profil und Startphase lassen sich gleich mit auswählen. **Draußen** ist der Richtwert-Vergleich anfangs aus (dort lässt sich nichts regeln), die Kälte-/Hitzewarnung gilt überall; drinnen und im **Gewächshaus** wird verglichen
- **🔍 Schärfe & Fokus**: Live-Schärfemessung zum Scharfstellen der Linse von Hand und **Autofokus** für Kameras mit Fokusmotor (OV5640 AF, ab Firmware floraspec-6) – siehe [Schärfe & Fokus](#schärfe--fokus)
- **❓ FAQ** im Menü: Was ist ein ESP32, welche Kamera wofür, Anleitung zum Scharfstellen, Autofokus
- **Mehrere Kameras**: Übersicht aller Kameras, für jede eigene Einstellungen, Messwerte, Durchgänge, Protokoll und Tagesfoto-Ordner
- Automatische Fotos in festem Abstand (Standard alle 30 Min., jeweils zur vollen und halben Stunde)
- Erkennung der Blattfläche (grüne Pixel) mit Vorschau, was gemessen wird
- Wachstum pro Tag in %, durchschnittliches Wachstum pro Tag, Gesamtwachstum seit Beginn
- Diagramme: Blattfläche über die Zeit und Wachstum pro Tag
- Ein Tagesfoto (das nächste an einer Uhrzeit deiner Wahl, Standard 12:00) in voller Auflösung, gespeichert in deinem Ordner als `JJJJ-MM-TT.jpg`
- Fotos bei ausgeschaltetem Licht werden erkannt und übersprungen
- Warnung oben auf der Seite, wenn die Kamera länger nicht antwortet (Standard 60 Min.); FloraSpec versucht es alle 5 Minuten weiter und macht von selbst weiter
- **Warnungen** oben auf der Seite, im Protokoll, als Desktop-Benachrichtigung und **aufs Handy per Telegram** mit aktuellem Foto (jeweils abschaltbar):
  - Blattfläche springt von Foto zu Foto um mehr als 25 % (Hand, Etikett oder Gelbtafel im Bild, Kamera verrutscht)
  - Einmessen nach dem Umhängen unsicher (Fotos passen nicht zusammen oder ungewöhnlicher Maßstab) – nach eigenem Umhängen nur als Hinweis in der App, Telegram nur nach automatisch erkannter Kamerabewegung
  - Mehr als 10 % der Pflanze sind gelb (Hinweis auf Mangel oder Stress; im Overlay orange markiert)
  - Licht ist aus, obwohl laut Lichtplan Lichtphase ist (zwei dunkle Fotos hintereinander)
  - Pflanzen sind zusammengewachsen (einmalig, nur zur Info)
  - Speicherplatz wird knapp (Grenze einstellbar) oder ist voll
  - **🔥 Rauch- oder Flammenverdacht** (abschaltbar, Standard aus) – siehe [Rauch und Flammen](#rauch-und-flammen)
- **Lichtplan** von 24/0 (Dauerlicht) bis 6/18: im Dunkeln keine Fotos, und 10 Minuten nach dem Einschalten eine Lichtkontrolle: Ist das Licht an, und ist es so hell und gleichmäßig verteilt wie am Vortag (z. B. eine von mehreren Lampen ausgefallen)?
- Ignoriert Nachbarpflanzen und Störflecken (gemessen wird nur, was zu einer markierten Pflanze gehört), Messbereich einstellbar
- **Aufbewahrung der Fotos einstellbar**: Arbeitsfotos und Tagesfotos getrennt nach 1–90 Tagen löschen, 0 = nie (Standard). Dazu Knöpfe, um die Messbilder sofort zu löschen: alle, alle außer den letzten 24 Std. oder alle außer den letzten 7 Tagen. Die Messwerte bleiben immer erhalten
- **Speicherwarnung**: wenn der Speicherplatz knapp wird (Grenze einstellbar) und wenn er voll ist, beides abschaltbar
- **Robust im Dauerbetrieb**: Dateien werden so geschrieben, dass ein Stromausfall sie nicht beschädigt, und nach unerwarteten Fehlern macht FloraSpec von selbst weiter
- Alle gespeicherten Fotos nach geänderten Einstellungen neu messen
- **Dieses Foto nicht werten**: z. B. wenn eine Hand im Bild ist oder die Kamera nicht auf die Pflanze zeigt. Foto und Rohwert bleiben erhalten, fließen aber nicht in Kurve und Wachstum ein (rückgängig machbar)
- Messwerte als CSV (Download-Link auf der Seite) und ein dauerhaftes Protokoll
- **⬆ Update & Sicherung** (Einstellungen): neue Version direkt von GitHub – nur auf Knopfdruck, nie automatisch. FloraSpec prüft, dass es das echte Repository ist (feste GitHub-Nummer, nur HTTPS zu GitHub, Prüfsumme bzw. Commit wie von GitHub genannt). Vorher eine Sicherung als ZIP herunterladen oder automatisch anlegen lassen
- Knopf **🐞 Fehler melden** (beim Protokoll): FloraSpec trägt System, Version und Kameras ein und hängt das Protokoll an – Persönliches (IP-/MAC-Adressen, Rechner- und Benutzernamen …) ist durch Platzhalter ersetzt. Du wählst, wohin der Bericht geht: das vorausgefüllte GitHub-Fehlerformular oder das Forum #bug-reports im FloraSpec-Discord. FloraSpec selbst verschickt nichts
- Knopf **Kamera umhängen**: Hängst du die Kamera höher, weil die Pflanze wächst, misst FloraSpec neu ein und die Wachstumskurve läuft ohne Sprung weiter. Jedes Umhängen wird im Protokoll vermerkt und im Diagramm mit 📷 markiert
- **Durchgänge herunterladen und löschen**: Liste aller Durchgänge (sortierbar), jeder Durchgang oder alles auf einmal als ZIP – auf Wunsch auch auf Handy oder Laptop im WLAN – und alte Durchgänge endgültig löschen
- Knopf **Durchgang abschließen**: sichert den laufenden Durchgang komplett in eigene Ordner (nichts wird gelöscht), danach richtest du den nächsten Durchgang ein
- **Kamera tauschen**: Geht eine Kamera kaputt, kommt eine neue per USB an ihren Platz – der Durchgang läuft ohne Sprung weiter
- **Freecam**: eine Kamera ohne Durchgang – nur Livebild und Fotos nach Zeitplan (jede Minute bis einmal am Tag), z. B. als Überwachungskamera
- Helles, dunkles oder automatisches Design (richtet sich nach der Systemeinstellung), wählbar im Konto-Menü (rechts oben) oder unter ⚙ Einstellungen › Aussehen; Hintergrund mit fein gezeichneten Blättern und Blüten oder einem eigenen Bild (Vereinslogo, Katzenfoto …)
- **Sprache wählbar** (Deutsch, Englisch) im Konto-Menü oder unter ⚙ Einstellungen › Aussehen – gilt auch für Warnungen und Telegram. Alle Texte stehen in Sprachdateien, eigene Sprachen lassen sich einfach dazupacken (siehe [Eigene Sprache](#eigene-sprache))
- **Chef und Rollen**: Wer FloraSpec einrichtet, ist der **Chef** und darf alles. Allein gärtnern? Dann bleibt alles schlicht. Sollen andere mitmachen, legt der Chef bis zu **4 Rollen** mit frei wählbarem Namen und frei wählbaren Rechten an, je Rolle bis zu **20 Mitglieder**. Den Chef-Platz kann der Chef weitergeben (siehe [Team: Chef und Rollen](#team-chef-und-rollen))
- **Aufgeräumtes Menü wie in großen Programmen**: **🏠 Übersicht** (Alle Kameras ▸ Kamera ▸ Ansicht/Einstellungen/Livebild/…, Alle Sensoren ▸ Sensor ▸ Ansicht/Einstellungen, Displays, Kalender, Gerätestatus, Übersicht anpassen), **🌱 Durchgang** (alles zu den Pflanzen der gewählten Kamera samt Einstellungen), **⚙ Einstellungen** (Bereich ▸ Thema), Suche, **❔ Hilfe** und dein Konto. Mit der Maus darüberfahren öffnet die Untermenüs, ein Klick führt zur Seite; auf dem Handy klappt der kleine Pfeil sie auf. **Alle Einstellungen an einem Ort** mit Seitenleiste: 📷 Kamera, 🌱 Durchgang & Pflanzen, 🌡 Sensoren & Display, ⚠ Warnungen & Nachrichten, 🔌 Geräte & Netzwerk, 👥 Konten & Zugang, 🖌 Aussehen, 🛠 Wartung – je ein Thema auf einmal; was zu zwei Bereichen gehört, steht in beiden. Neue Seite **🌡 Alle Sensoren** mit neuesten Werten, Pflanze und Links
- **🔍 Suche** oben in jeder Seite (**Strg+K** oder **/**): findet jede Einstellung, Kameras, Pflanzen, Durchgänge, Tagebucheinträge, Hilfe und FAQ und springt direkt zum Feld
- **📜 Änderungsprotokoll**: jede Änderung an den Einstellungen mit wer, wann, von wo und was (alt → neu) – mit dem Recht „System“
- **Mehrere Konten**: Neue Konten bekommen einen Einmal-Code (24 Std., nur einmal gültig) und legen ihre Zugangsdaten selbst fest (siehe [Team](#team-chef-und-rollen))
- **Geschützt**: Anmeldung mit Benutzernamen und sicherem Passwort (8–256 Zeichen mit Buchstaben, Zahlen und Sonderzeichen), Weboberfläche über HTTPS, Sperre nach Fehlversuchen. Die Verbindung zur Kamera ist ebenfalls verschlüsselt und mit Kamera-Passwort gesichert (siehe [Sicherheit](#sicherheit))
- **Kamera per USB einbinden**: FloraSpec spielt die Firmware selbst auf (auch vom Raspberry Pi) und gibt jeder Kamera eigene Schlüssel und ein eigenes Passwort, das niemand zu sehen bekommt;
- **Alle Bildregler** je Kamera (Belichtung, Nachtmodus, Helligkeit, Kontrast, Farbe, Weißabgleich …), passend zum Sensor, mit Testfoto; Anzeige, welche Kamera angeschlossen ist; **Livebild** zum Ausrichten der Kamera direkt in FloraSpec
- Keine Cloud, kein Konto bei irgendwem, alles bleibt auf deinem Rechner

## Hardware-Voraussetzungen

| Teil | Hinweise |
|---|---|
| **ESP32-Kameramodul** mit WLAN | Getestet mit einem **ESP32-S3 CAM (N16R8, 16 MB Flash, 8 MB PSRAM) mit OV3660-Sensor**. Andere ESP32-CAM-Boards (z. B. AI-Thinker ESP32-CAM mit OV2640) sollten auch gehen. Für hohe Auflösungen wird PSRAM gebraucht. |
| **Firmware** | Die FloraSpec-Firmware aus diesem Repository (verschlüsselt, mit Kamera-Passwort). Das Beispiel *CameraWebServer* von Espressif geht zur Not auch, dann aber unverschlüsselt. Siehe unten. |
| **USB-Netzteil** für die Kamera | 5 V, mindestens 1 A empfohlen. Ein kurzes, dickes Kabel nehmen: Bei dünnen oder langen Kabeln kann die Spannung bei Fotos und WLAN-Spitzen einbrechen, dann hängt sich das ESP32 auf. |
| **Halterung** | Die Kamera muss **fest und gerade über der Pflanze** hängen. Verrutscht sie, springen die Messwerte. |
| **Rechner** im selben WLAN/Netzwerk | Auf ihm läuft FloraSpec. Linux (getestet mit Linux Mint 22) oder Windows 10/11 (Installer, siehe [Windows](#windows)). Ein Raspberry Pi geht auch, siehe [Raspberry Pi](#raspberry-pi). |
| *Empfohlen:* gleichmäßiges Licht | Eine Pflanzenlampe liefert viel ruhigere Messwerte als wechselndes Tageslicht. |

### Software

- Python 3.8 oder neuer
- openssl (unter Linux fast immer schon da; für HTTPS und die Kamera-Zertifikate)
- esptool, zum Einbinden der Kameras per USB: `sudo apt install esptool` (Windows: im Installer enthalten)
- Pillow: `sudo apt install python3-pil` (Windows: im Installer enthalten)
- Sonst nichts: kein OpenCV, kein numpy, kein Web-Framework.

### Kamera einrichten

**Die Kamera wird in FloraSpec eingebunden – per USB, mit einem Klick.** FloraSpec bringt die fertige Firmware ([`firmware/FloraSpecCam`](../firmware/FloraSpecCam)) mit und spielt sie selbst auf. Arduino, Programmieren oder Kommandozeile sind nicht nötig, das geht auch auf dem Raspberry Pi.

0. Einmalig unten auf der Seite unter **📶 WLAN der Kameras** WLAN-Name und Passwort eintragen. **📡 Netze suchen** listet die WLANs, die der Rechner sieht. Ein Tipp übernimmt den Namen, reine 5-GHz-Netze sind ausgegraut, weil die Kamera nur 2,4 GHz kann. Mit **👁 Schlüssel beim Tippen anzeigen** lassen sich lange Schlüssel prüfen. Das Passwort wird nur verschlüsselt gespeichert und nie wieder angezeigt; ändern und löschen geht nur mit deinem FloraSpec-Passwort.
1. Die Kamera mit einem **Datenkabel** (reine Ladekabel gehen nicht) an den Rechner stecken, auf dem FloraSpec läuft.
2. In FloraSpec **🏠 Alle Kameras → 🔌 Kamera per USB einbinden**. Die Seite zeigt angesteckte Geräte, die eine ESP32-Kamera sein können.
3. **🔍 Prüfen**: FloraSpec liest Chip, Speicher und MAC-Adresse aus – geschrieben wird dabei nichts.
4. Auswählen, ob es eine **neue Kamera** ist oder eine bestehende **ersetzt/erneuert** wird, Netzwerkname (`floraspec-cam1`, `floraspec-cam2` …) angeben, Löschen bestätigen, dein FloraSpec-Passwort eingeben und **⚡ Löschen und einbinden**.
5. Nach 1–2 Minuten steht da „Fertig“ und welcher Sensor sich gemeldet hat. Kamera abziehen, ans Netzteil hängen, mit **📹 Livebild** ausrichten.

**Sicherheit beim Einbinden:**

- **Für jede Kamera neue Geheimnisse:** FloraSpec erzeugt beim Einbinden einen eigenen Schlüssel, ein Zertifikat und ein zufälliges Kamera-Passwort. Der Schlüssel existiert danach **nur in der Kamera**, die Kamera kennt vom Passwort **nur den Hash**, FloraSpec speichert das Passwort verschlüsselt und kennt den Fingerabdruck der Kamera von Anfang an. Kein Mensch sieht oder tippt das Passwort, und in der Firmware-Datei selbst steht nichts Geheimes.
- **Nichts passiert von selbst:** Angesteckte USB-Geräte werden nur angezeigt. Gelöscht und bespielt wird nur das Gerät, das geprüft und ausdrücklich bestätigt wurde – und nur, wenn am Anschluss noch dieselbe MAC-Adresse steckt. Dafür muss man angemeldet sein **und** das FloraSpec-Passwort noch einmal eingeben – ein offen gelassenes Gerät reicht nicht. Falsche Eingaben zählen als Fehlversuch (gleiche Sperre wie bei der Anmeldung).
- **Verloren oder geklaut?** Einfach neu einbinden: Die alte Kamera bzw. ihr Passwort ist danach wertlos.

Unter Linux und auf dem Raspberry Pi einmalig nötig: `sudo apt install esptool` und den Benutzer in die Gruppe `dialout` aufnehmen (`sudo usermod -aG dialout $USER`, neu anmelden). Unter Windows ist esptool im Installer enthalten.

**BOOT-Taster an der Kamera (ab Firmware floraspec-10):**

- **Kurz drücken** (unter 1,5 s) = **bestätigen**, z. B. „ja, diese Kamera in FloraSpec einbinden“. Die LED blitzt kurz auf.
- **Gedrückt halten**: ab 2 s blinkt die LED gelb, ab **7 s leuchtet sie rot** → jetzt loslassen = **Werkseinstellungen**. Gelöscht werden Name, WLAN, Zertifikat, Schlüssel, Passwort-Hash, Aufnahmeplan und Verbund. **Firmware, gespeicherte Fotos (SD-Karte oder intern) und die Fehlerliste bleiben.** Vor 7 s loslassen bricht ab.

**Ohne USB: Kamera im WLAN einbinden (ab Firmware floraspec-10).** Eine Kamera ohne Einrichtung (neu oder nach den Werkseinstellungen) geht in den **Einrichtungsmodus** – die LED blinkt blau:

1. **Ins WLAN bringen** – zwei Wege, beide laufen gleichzeitig:
   - **WPS:** innerhalb von 2 Minuten die WPS-Taste am Router drücken (FRITZ!Box: WLAN → Sicherheit → WPS-Schnellverbindung, oder die WPS-/Connect-Taste am Gerät).
   - **Bluetooth:** 15 Minuten lang mit dem Handy, z. B. mit der App **„ESP BLE Provisioning“** von Espressif (Android/iOS): Gerät **PROV_FloraSpec_…** wählen, Benutzer `wifiprov`, Passwort = **Bluetooth-Code** der Kamera (ab floraspec-16: jede Kamera hat ihren eigenen, er steht unter **🩺 Gerätestatus** im Reiter der Kamera und bleibt auch nach dem Werksreset gleich; bei einer nie eingebundenen Kamera steht er nur in der USB-Ausgabe als `FLORASPEC-BLE-CODE:…`. Ältere Firmware: Passwort `floraspeccam`, bis `planty-11` **PROV_Planty_…** mit `plantycam`), dann WLAN und WLAN-Passwort eingeben. Die FloraSpec-App übernimmt das später selbst.
   - Fenster abgelaufen (kurzes blaues Blinken alle 3 s)? Kurz BOOT drücken – es geht von vorn los.
2. Ist die Kamera im WLAN, **leuchtet die LED blau**. Sie hat jetzt selbst einen Schlüssel und ein Zertifikat erzeugt – der Schlüssel verlässt sie nie.
3. In FloraSpec **🔌 Kamera einbinden** → Karte **📶 Neue Kamera im WLAN**: Die Kamera erscheint als `floraspec-neu-xxxx`. **Auswählen**, Platz und Netzwerkname angeben, FloraSpec-Passwort eingeben, **Einbinden**.
4. **Die LED blinkt grün: jetzt kurz BOOT drücken.** Erst dann übernimmt die Kamera Name und Passwort und startet als normale FloraSpec-Kamera neu (3 Minuten Zeit, sonst passiert nichts).

Sicherheit: FloraSpec merkt sich beim Auswählen den Fingerabdruck des Kamera-Zertifikats und schickt nur Name, LED-Wunsch und den Hash eines neuen Zufallspassworts. Ohne den Tastendruck an der Kamera wird nichts übernommen – so kann niemand im WLAN unbemerkt eine fremde Kamera unterschieben oder eine neue Kamera „wegschnappen“. Wartet schon eine andere Anfrage, lehnt die Kamera jede weitere ab. Das Bluetooth-Passwort ist bewusst fest und öffentlich: Es verschlüsselt die Verbindung, ersetzt aber nicht den Tastendruck.

Die Firmware kann:

- **verschlüsselt**: Die Kamera spricht nur HTTPS mit ihrem eigenen Zertifikat. FloraSpec lehnt jedes andere Gerät unter der Adresse ab
- **Kamera-Passwort**: Ohne das Passwort liefert die Kamera weder Fotos noch Einstellungen. Es gibt **keine eigene Webseite und keinen Livestream** auf der Kamera – Livebild und alle Bildregler gibt es in FloraSpec
- fester Name im Netzwerk, z. B. `https://floraspec-cam1.local`
- **Selbstheilung**: Ein Wachhund startet die Kamera neu, wenn sie hängt, und nach 60 s ohne WLAN startet sie ebenfalls neu (statt hängen zu bleiben, bis man sie absteckt)
- **Neustart-Diagnose**: `/status` meldet zusätzlich Laufzeit und Grund des letzten Neustarts. FloraSpec schreibt jeden Neustart ins Protokoll, z. B. „Grund: Spannungseinbruch“ (Netzteil oder Kabel zu schwach)
- die LEDs lassen sich abschalten

Passende Kameras: ESP32-S3 mit 16 MB Flash und 8 MB PSRAM (z. B. „ESP32-S3 CAM“ N16R8, Pinbelegung wie ESP32-S3-EYE, Sensor OV3660/OV2640/OV5640). **Für Entwickler:** Die fertige Firmware in `firmware/bin/` entsteht mit `python3 firmware/kamera.py bauen` (braucht `arduino-cli` mit dem Boardpaket esp32 4.0.0). Name, WLAN, Zertifikat, Schlüssel und Passwort-Hash stehen nicht in der Firmware, sondern in einer eigenen Flash-Partition („floraspec“), die FloraSpec beim Einbinden schreibt (Aufbau in `konfig.cpp`).

Die Firmware basiert auf dem Beispiel von Espressif und steht unter der **Apache License 2.0** ([`firmware/LICENSE-APACHE-2.0.txt`](../firmware/LICENSE-APACHE-2.0.txt)), nicht unter der Lizenz des restlichen FloraSpec. Die Änderungen stehen oben in `FloraSpecCam.ino` und `app_httpd.cpp`.

**Alte Firmware oder Espressif-Beispiel:** Kameras mit Adresse `http://…` funktionieren weiter, aber unverschlüsselt und ohne Passwort – die Einstellungen zeigen dann eine Warnung. Zum Umstellen die Kamera per USB neu einbinden (als „ersetzt“ für ihren Platz).

## Installation

```bash
git clone https://github.com/artetremo-cell/floraspec.git
cd floraspec
./install.sh               # Desktop-Verknüpfung + Menüeintrag
./install.sh --autostart   # optional: zusätzlich nach jeder Anmeldung im Hintergrund laufen
```

Doppelklick auf **FloraSpec** auf dem Schreibtisch: FloraSpec startet (falls es noch nicht läuft) und öffnet **https://localhost:8090** im Browser.

Ohne Installer: `python3 floraspec.py`, dann https://localhost:8090 öffnen.

Beim ersten Aufruf warnt der Browser, die Verbindung sei nicht sicher. Das liegt daran, dass FloraSpec sein Zertifikat selbst ausstellt – für Heimnetz-Adressen wie `localhost`, `….local` oder `192.168.…` stellt keine öffentliche Stelle (z. B. Let's Encrypt) Zertifikate aus. Verschlüsselt ist die Verbindung trotzdem. **Damit die Warnung ganz verschwindet:** FloraSpecs Zertifikat einmal je Gerät eintragen – siehe [Zertifikat eintragen](#zertifikat-eintragen-keine-browser-warnung). Bis dahin einmal **Erweitert → Risiko akzeptieren und fortfahren** (Firefox) bzw. **Erweitert → Weiter zu localhost** (Chrome). Danach legst du **Benutzername und Passwort** fest (siehe [Sicherheit](#sicherheit)).

> FloraSpec misst nur, solange es läuft. Ohne `--autostart` läuft es ab dem Doppelklick bis zum Abmelden oder Neustart.

### Windows

**Am einfachsten: der Installer.** Unter [Releases](https://github.com/artetremo-cell/floraspec/releases) `FloraSpec-Setup-<Version>.exe` herunterladen (derzeit eine **Beta**) und starten (Windows 10/11, 64 Bit). Python, Pillow, esptool und alles andere sind dabei – sonst muss nichts installiert werden.

- Windows meldet evtl. **„Der Computer wurde durch Windows geschützt“**: Der Installer ist (noch) nicht mit einem Code-Signing-Zertifikat signiert. **Weitere Informationen → Trotzdem ausführen.**
- Der Installer bietet an, **FloraSpecs Zertifikat einzutragen** (angehakt lassen, Windows fragt einmal nach – mit „Ja“ bestätigen). Dann warnen Edge und Chrome nicht mehr. Später geht das auch über Startmenü → **FloraSpec – Zertifikat eintragen**.
- Der Installer fragt nach der **Sprache** (Deutsch/Englisch) und dem **Ordner**. Ohne Admin-Rechte installiert er nur für dich (`%LOCALAPPDATA%\Programs\FloraSpec`), mit Admin-Rechten geht auch „für alle Benutzer“ (`Programme`).
- Optionen: **Verknüpfung auf dem Desktop** und **bei der Anmeldung automatisch starten** (empfohlen – FloraSpec fotografiert nur, solange es läuft). Im Startmenü: *FloraSpec*, *FloraSpec beenden*, *FloraSpec-Datenordner*, *Zugang zurücksetzen* und *Deinstallieren*.
- Deine **Daten** (Einstellungen, Zugang, Messwerte, Fotos, Durchgänge) liegen in `%LOCALAPPDATA%\FloraSpec`, getrennt vom Programm: Updates lassen sie in Ruhe. Beim Deinstallieren wirst du gefragt, ob sie mit weg sollen (Standard: behalten). Die Tagesfotos landen im Ordner *Bilder* (auch wenn der in OneDrive liegt).
- **Update:** in FloraSpec unter *⚙ Einstellungen › 🛠 Wartung* (sucht nur auf Knopfdruck, prüft die Datei, startet danach neu) – oder den neueren Installer selbst starten. Ein laufendes FloraSpec wird beendet und danach neu gestartet.
- **Zugriff im WLAN** (⚙ Einstellungen › 👥 Konten & Zugang › 📶 Zugriff im WLAN): Beim Einschalten fragt Windows einmal, ob *Python* im Netzwerk kommunizieren darf – *private Netzwerke* erlauben.
- Desktop-Benachrichtigungen erscheinen im Windows-Infobereich. Die Kamera-Adresse `https://floraspec-cam1.local` funktioniert unter Windows 10/11. Wenn nicht, die IP-Adresse der Kamera eintragen (steht in der Fritzbox bzw. im Router).
- Passwort vergessen: Startmenü → *FloraSpec – Zugang zurücksetzen*.

**Ohne Installer (aus dem Quellcode):** Python 3.11+ von [python.org](https://www.python.org/downloads/) installieren (**„Add python.exe to PATH“** anhaken), dann `py -m pip install pillow cryptography esptool` und im FloraSpec-Ordner `py floraspec.py --oeffnen`. Die Daten liegen dann neben `floraspec.py`. Installer selbst bauen: `powershell -ExecutionPolicy Bypass -File windows\bauen.ps1 -Version 1.0.0` (braucht Inno Setup 6, wird bei Bedarf automatisch installiert).

### Raspberry Pi

FloraSpec braucht nur Python und Pillow und läuft gut auf einem Raspberry Pi – z. B. als stiller Dauerläufer im Regal, im Gewächshaus oder im Vereinsheim.

**Welcher Pi?** Pi 4 oder Pi 5 sind ideal, ein Pi 3B+ oder Zero 2 W reicht auch. 512 MB Arbeitsspeicher genügen (FloraSpec braucht um die 60–70 MB). Das Auswerten eines Fotos dauert auf einem schnellen PC etwa 0,2 s, auf einem Pi 4 also grob 1–1,5 s und auf einem Pi 3B+ / Zero 2 W 2–4 s (geschätzt) – bei einem Foto alle 30 Minuten kein Problem. „Alle Fotos neu messen“ dauert entsprechend länger: bei einem Durchgang von 3 Monaten (rund 4300 Fotos) auf einem Pi 4 etwa 1–2 Stunden. Das läuft im Hintergrund, Fotos und Weboberfläche gehen dabei weiter. Den allerersten Pi und den ersten Pi Zero empfehlen wir nicht, die sind zu langsam.

**Betriebssystem:** Raspberry Pi OS (mit oder ohne Desktop), „Bookworm“ (Python 3.11) oder „Trixie“ (Python 3.13) – Python ist schon dabei. Für HTTPS braucht FloraSpec `openssl`, das ist vorinstalliert.

**1. Installieren** (im Terminal bzw. per SSH):

```bash
sudo apt update
sudo apt install -y git python3-pil esptool
sudo usermod -aG dialout $USER     # Kameras per USB einbinden; danach neu anmelden
git clone https://github.com/artetremo-cell/floraspec.git
cd floraspec
```

**2. Vom PC oder Handy aus erreichbar machen.** Normalerweise ist die Weboberfläche nur auf dem Rechner selbst erreichbar. Bei einer **Neuinstallation** vor dem ersten Start:

```bash
echo '{"web_adresse": "0.0.0.0", "kameras": []}' > config.json
```

Läuft FloraSpec schon, geht das einfacher auf der Webseite unter **⚙ Einstellungen › 👥 Konten & Zugang › 📶 Zugriff im WLAN** (oder in `config.json` `"web_adresse"` auf `"0.0.0.0"` setzen und FloraSpec neu starten). Die Seite gibt es dann unter **https://raspberrypi.local:8090** (bzw. `https://<Name-des-Pi>.local:8090` oder `https://<IP-Adresse>:8090`), mit Anmeldung. Trotzdem nur im eigenen Heimnetz verwenden und im Router **keinen** Port freigeben. Telegram funktioniert trotzdem, das läuft nur nach außen.

**3. Automatisch starten.**

```bash
./install.sh --autostart
sudo loginctl enable-linger $USER
```

Der erste Befehl richtet FloraSpec als Hintergrunddienst ein. Der zweite sorgt dafür, dass er **gleich beim Hochfahren** startet, auch wenn sich niemand anmeldet (wichtig, wenn der Pi ohne Bildschirm läuft). Nützliche Befehle:

```bash
systemctl --user status floraspec      # läuft es?
journalctl --user -u floraspec -f      # Protokoll live ansehen (Strg+C beendet)
systemctl --user restart floraspec     # neu starten
```

**4. Aktualisieren:** im Browser unter *⚙ Einstellungen › 🛠 Wartung* (nur auf Knopfdruck, holt die geprüfte Version von GitHub und startet neu) – oder von Hand:

```bash
cd ~/floraspec && git pull && systemctl --user restart floraspec
```

**Tipps für den Dauerbetrieb**

- **Netzteil:** Das offizielle Netzteil (oder ein gleich starkes) verwenden. Zu schwache Netzteile sind die häufigste Ursache für Abstürze und kaputte SD-Karten.
- **SD-Karte:** Eine Markenkarte (A1/A2) nehmen, besser noch eine USB-SSD. FloraSpec legt seine Dateien so ab, dass ein Stromausfall sie nicht beschädigt. Sollte doch einmal eine Zustandsdatei kaputt sein, legt FloraSpec sie als `….kaputt` beiseite und macht weiter.
- **Speicherplatz:** Ein Messbild hat etwa 100 KB, das sind rund 4–5 MB pro Tag und Kamera (bei Fotos alle 30 Min.), also etwa 400 MB für einen Durchgang von 3 Monaten, dazu ein Tagesfoto pro Tag. Die [Speicherwarnung](#speicherplatz) sagt rechtzeitig Bescheid. Unter **⚙ Einstellungen › 📷 Kamera › Aufbewahrung** kannst du alte Messbilder automatisch oder per Knopf löschen.
- **Ohne Desktop** gibt es keine Desktop-Benachrichtigungen: Für Warnungen aufs Handy [Telegram](#warnungen-aufs-handy-telegram) einrichten.
- Die Tagesfotos landen ohne Desktop in `~/Pictures/FloraSpec/<Name der Kamera>` (in den Einstellungen änderbar).
- Die Kamera-Adresse `https://floraspec-cam1.local` funktioniert auf Raspberry Pi OS ohne Weiteres.
- **Uhrzeit:** Ein Pi hat keine Uhr mit Batterie. Nach dem Einschalten wartet FloraSpec mit dem ersten Foto, bis die Uhrzeit aus dem Internet gestellt ist (höchstens 10 Minuten), damit kein Foto eine falsche Zeit bekommt. Die Weboberfläche ist sofort erreichbar.

## Bedienung

### Erster Start

**Zuerst der eigene Zugang:** Mit Benutzer `admin` und Passwort `admin` anmelden – das gilt nur einmal, nur 60 Minuten nach dem Start und nur, bis du sofort danach dein eigenes Konto mit Benutzernamen und Passwort anlegst. Damit bist du der **Chef** und darfst alles. Andere Konten und Rollen brauchst du nur, wenn noch jemand mitmachen soll ([Team](#team-chef-und-rollen)). Vorher geht nichts anderes, auch kein WLAN und keine Kamera. Also gleich nach dem Start erledigen, damit dir niemand im Netz zuvorkommt.

Danach öffnet sich der **Einrichtungsassistent**. Er geht alle Einstellungen einmal durch:

1. **Kamera**: Name (z. B. „Fensterbank Küche“) und Adresse
2. **Durchgang und Pflanzen**: wie viele Pflanzen die Kamera sieht (1–16) und wie sie heißen
3. **Licht**: wann das Licht angeht und wie viele Stunden es an ist (24/0 bis 6/18)
4. **Fotos**: Abstand, Uhrzeit und Ordner der Tagesfotos
5. **Aufbewahrung**: nach wie vielen Tagen Arbeitsfotos und Tagesfotos gelöscht werden (0 = nie)
6. **Warnungen**: was gemeldet werden soll
7. **Erkennung**: die Standardwerte passen meistens

Danach kommt ein frisches Foto: **Kamera ausrichten**, auf **Neues Foto** drücken und die **Mitte jeder Pflanze anklicken** (bei einer Pflanze freiwillig). **Fertig – Messung starten** macht das erste Foto, ab dann misst FloraSpec von allein.

Dann das rechte Bild auf der Übersicht prüfen: Jede Pflanze sollte in ihrer Farbe eingefärbt sein, sonst nichts.
- Zu wenig erkannt → in den Einstellungen *Grün-Schwelle* senken, z. B. 0.04
- Erde oder Topf erkannt → erhöhen, z. B. 0.08
- Eine Pflanze „nicht gefunden“ → **Einstellungen → 🌱 Durchgang → Pflanzen neu markieren**

Ab dem zweiten Tag gibt es eine Wachstumszahl.

### Mehrere Pflanzen pro Kamera

Sieht eine Kamera mehrere Pflanzen, gehört zu jeder Pflanze die grüne Fläche unter ihrer Markierung (oder die nächstgelegene). Die Übersicht zeigt oben alle Pflanzen zusammen und darunter jede einzeln, mit eigener Farbe, Kurve und Status.

Wachsen zwei Pflanzen so weit zusammen, dass sich ihre Blätter im Bild berühren, kann FloraSpec nicht mehr sagen, welches Blatt zu welcher Pflanze gehört. Ab dann zählt für diese Pflanzen nur noch ihre **gemeinsame Blattfläche (Gesamtmasse)**. Die Gesamtkurve oben läuft ganz normal weiter, nur die Einzelkurven enden. FloraSpec meldet das einmal. Trennen sich die Pflanzen wieder (z. B. weil du sie auseinanderrückst), gibt es automatisch wieder Einzelwerte.

### Mehrere Kameras

Die Startseite zeigt alle Kameras. Neue Kameras kommen über **🔌 Kamera per USB einbinden** dazu (siehe [Kamera einrichten](#kamera-einrichten)), jede mit eigenem Namen (`floraspec-cam2`, `floraspec-cam3` …). Jede Kamera hat eigene Einstellungen, Durchgänge, ein eigenes Protokoll und einen eigenen Tagesfoto-Ordner. Die Daten von `kamera-2` liegen in `daten/kameras/kamera-2/`.

### Kamera umhängen

Wächst die Pflanze, muss die Kamera irgendwann höher. Danach wirkt die Pflanze im Bild kleiner, und die Kurve würde einbrechen. So vermeidest du das:

1. **Bevor du die Kamera anfasst**, auf der Übersicht **📷 Kamera umhängen** und dann **Umhängen starten** drücken. FloraSpec macht 3 Fotos von der alten Position und pausiert die automatische Aufnahme.
2. Kamera umhängen und ausrichten (mit **📹 Livebild** auf der Seite prüfen). Solange steht oben auf jeder Seite ein Hinweis.
3. Im Hinweis auf **Fertig** drücken, auf dem frischen Foto die Pflanzen neu markieren und **Fertig – Kamera umgehängt** drücken. Optional eine Notiz eintragen, z. B. „20 cm höher“, und den Messbereich zurücksetzen. FloraSpec macht 3 Fotos von der neuen Position und vergleicht sie mit den 3 Fotos von vorher (jeweils der Median). Das Verhältnis ist der Maßstab. Alle späteren Werte werden damit multipliziert und bleiben so mit Kamera-Position 1 vergleichbar. Die automatische Aufnahme läuft weiter.

Doch nicht umgehängt? **Abbrechen – nicht umgehängt** setzt die Aufnahme einfach fort. Wer „Fertig“ vergisst: Nach 2 Stunden schließt FloraSpec das Umhängen automatisch ab (wurde die Kamera nicht bewegt, ergibt sich einfach ein Maßstab von etwa ×1,0).

Der Durchgang läuft dabei weiter. Die Rohwerte in `messungen.csv` werden nie verändert. Der CSV-Download enthält zwei zusätzliche Spalten, `kamera_position` und `flaeche_umgerechnet`. Ist beim Umhängen das Licht aus, misst FloraSpec mit den nächsten hellen Fotos ein. Du kannst die Kamera beliebig oft umhängen. Die Seite listet alle Positionen mit ihrem Maßstab auf.

### Kamera tauschen

Ist eine Kamera kaputt (oder soll eine bessere her), auf der Übersicht **🔁 Kamera tauschen** drücken. FloraSpec pausiert die Aufnahme und öffnet **Kamera per USB einbinden** mit dieser Kamera als Ziel. Die neue Kamera übernimmt den Platz der alten. Danach wie beim Umhängen: aufhängen, ausrichten, **Fertig**, Pflanzen markieren. FloraSpec misst den Maßstab der neuen Kamera ein, und die Kurve läuft ohne Sprung weiter. Bis die neue Kamera eingebunden ist, wartet FloraSpec ohne Zeitlimit. Lieferte die alte Kamera zuletzt nur noch unbrauchbare Fotos (0 % Blattfläche), bleibt der bisherige Maßstab.

### Kameras zuordnen und löschen

Jede Kamera lässt sich jederzeit einem anderen Platz geben: **🏠 Übersicht › Alle Kameras › (Kamera) › 🔀 Zuordnen/Löschen** (oder unter ⚙ Einstellungen › 📷 Kamera › **Tauschen & Umhängen**). Ein *Platz* ist ein Durchgang bzw. eine Freecam mit allen Daten, die *Kamera* ist das Gerät. Mögliche Ziele:

- **ein anderer Platz**: Beide tauschen ihre Kameras, nichts geht verloren. Läuft dort ein Durchgang, pausiert die Aufnahme wie beim Kamera-Tausch, bis die neue Kamera ausgerichtet ist (spätestens nach 2 Stunden geht es automatisch weiter).
- **ein neuer Durchgang** oder **eine neue Freecam**: FloraSpec legt einen neuen Platz an. Der bisherige Platz behält seine Daten, hat aber keine Kamera mehr. Über **Kamera hierher holen** bekommt er wieder eine.

Typischer Fall: Eine neue Kamera wurde per USB eingebunden und hängt in keinem Durchgang. Auf ihrer Übersicht **Kamera einem bestehenden Durchgang zuordnen** wählen, den Durchgang auswählen und „Platz danach löschen“ anhaken. Dann übernimmt der Durchgang die neue Kamera, und die alte verschwindet aus FloraSpec.

**Mehrere Kameras an einer Pflanze**: Wächst eine Pflanze aus dem Bild, kommt eine weitere Kamera dazu. Ziel **zusätzlich an <Durchgang>** macht sie zur *Zusatzkamera*. Das ist eine Freecam, deren Fotos auch in der Übersicht des Durchgangs erscheinen. Sie fotografiert im Takt des Durchgangs und nicht, während dort das Licht aus ist. Gemessen und gewarnt wird weiter über die Hauptkamera. **Zur Hauptkamera machen** tauscht die beiden Kameras, danach wird wie beim Kamera-Tausch neu ausgerichtet. In den Freecam-Einstellungen lässt sich die Zugehörigkeit jederzeit ändern.

**Platz löschen** entfernt einen Platz mit seiner Kamera. Dafür ist das FloraSpec-Passwort nötig, bei einem laufenden Durchgang zusätzlich eine Bestätigung. Alle Daten (Durchgänge, Messungen, Tagebuch) wandern vorher nach `sicherungen/geloeschte-kamera-<Name>-<Zeit>`. Tagesfotos im Archivordner bleiben, wo sie sind.

### Freecam

Eine Kamera ohne Durchgang: nur **Livebild** und auf Wunsch **Fotos nach Zeitplan** (jede Minute bis einmal am Tag), z. B. als Überwachungskamera. Wählbar beim Einbinden per USB („Wofür wird die neue Kamera genutzt?“) oder auf der Seite „Neuer Durchgang“ einer Kamera ohne laufenden Durchgang. Die Fotos (volle Auflösung) landen im eingestellten Ordner, je Tag ein Unterordner (`JJJJ-MM-TT/HH-MM-SS.jpg`). Gelöscht wird nur, wenn du „Fotos löschen nach … Tagen“ einstellst. Antwortet die Kamera nicht, warnt FloraSpec wie bei jeder Kamera. Zurück zur Pflanzenkamera geht es in den Einstellungen.

### Logo und Hintergrund

**Eigenes Logo:** Oben links auf jeder Seite sitzt ein runder Rahmen – standardmäßig mit dem FloraSpec-Logo. Unter **⚙ Einstellungen › 🖌 Aussehen › 🖼 Logo & Hintergrund** kannst du ein eigenes Bild hineinsetzen (Foto deiner Pflanze, Vereinslogo …; wird rund zugeschnitten, auf 512 Pixel verkleinert und ohne Metadaten gespeichert), zum FloraSpec-Logo zurückkehren oder den Rahmen ganz ausschalten. Das eigene Bild ist nur nach dem Anmelden zu sehen.

**Hintergrund:** Unter **⚙ Einstellungen › 🖌 Aussehen › 🖼 Logo & Hintergrund**: das FloraSpec-Muster (Standard), ein eigenes Bild (füllend, gekachelt oder einmal in der Mitte, z. B. ein Logo) oder kein Hintergrund, dazu die Stärke. Hochgeladene Bilder dürfen höchstens 15 MB groß sein. FloraSpec verkleinert sie auf höchstens 2560 Pixel und speichert sie ohne Ortsdaten und andere Metadaten. Das eigene Bild ist nur nach dem Anmelden zu sehen.

### Durchgang abschließen und neuen Durchgang beginnen

Unter **Einstellungen → 🌱 Durchgang → Durchgang abschließen** kannst du dem fertigen Durchgang einen Namen geben (vorbelegt mit dem Namen aus der Einrichtung). Der Zeitraum wird automatisch angehängt, z. B. `Sämling Nr. 1 – 2026-12-03 bis 2027-02-15`. Das

- verschiebt die Messwerte, Arbeitsfotos und Einstellungen des Durchgangs nach `daten/kameras/<id>/grows/<Name>/`,
- verschiebt die Tagesfotos in deinem Tagesfoto-Ordner in einen Unterordner `<Name>/`,
- hält die Kamera an, bis du den **neuen Durchgang eingerichtet** hast. Der Assistent fragt dann nur noch Pflanzen und Lichtplan ab, die übrigen Einstellungen der Kamera bleiben.

Gelöscht wird nichts. Frühere Durchgänge stehen unter **📦 Durchgänge** (siehe [Durchgänge herunterladen und löschen](#durchgänge-herunterladen-und-löschen)).

### Aus Versehen abgeschlossen?

Unter **📦 Durchgänge** neben dem Durchgang auf **Fortsetzen** drücken. FloraSpec holt Messwerte, Arbeitsfotos, Tagesfotos, Warnungen, Pflanzen und Lichtplan zurück und misst weiter. Was seit dem Abschluss gemessen wurde, wird angehängt. Gibt es für einen Tag zwei Tagesfotos, bleibt das näher an der Tagesfoto-Uhrzeit, das andere heißt danach `JJJJ-MM-TT (ersetzt).jpg`.

### Durchgänge herunterladen und löschen

Unter **📦 Durchgänge** (oben im Menü jeder Kamera) stehen alle Durchgänge dieser Kamera: der laufende und die abgeschlossenen, mit Name, Zeitraum, Anzahl Tage und Messungen und dem Platz, den sie belegen. Sortieren lässt sich die Liste nach neuesten oder ältesten zuerst, nach Name oder nach Größe (die Wahl merkt sich der Browser).

- **⬇ ZIP** lädt einen Durchgang komplett herunter: Messwerte (roh als `messungen.csv` und mit Kamera-Umrechnung als `messwerte_umgerechnet.csv`), Messbilder (`fotos/`), Tagesfotos (`tagesfotos/`), Tagebuch mit Fotos, Warnungen und Einstellungen (`grow.json`). Das ZIP wird beim Herunterladen gepackt, es braucht also keinen zusätzlichen Platz auf der Platte (auch auf dem Raspberry Pi kein Problem). Bei vielen Fotos dauert es eine Weile.
- **Alles herunterladen** packt alle Durchgänge der Kamera in ein ZIP, jeden in einen eigenen Ordner.
- **CSV** lädt nur die Messwerte.
- **Fortsetzen** holt einen abgeschlossenen Durchgang zurück (siehe oben).
- **🗑 Löschen** entfernt einen abgeschlossenen Durchgang **endgültig**: Messwerte, Messbilder, Tagebuch und seine Tagesfotos. Vorher kommt eine Warnung, denn weg ist weg. Am besten vorher als ZIP herunterladen. Den laufenden Durchgang kann man hier nicht löschen.

**Herunterladen auf Handy oder Laptop über das WLAN:** Unter **⚙ Einstellungen › 👥 Konten & Zugang › 📶 Zugriff im WLAN** den Haken setzen und speichern. FloraSpec startet kurz neu und ist dann im ganzen Heimnetz erreichbar, z. B. unter `https://<Rechnername>.local:8090` oder `https://<IP-Adresse>:8090` (beides steht auf der Seite). Hinein kommt nur, wer Benutzername und Passwort kennt. Trotzdem nur im eigenen Heimnetz verwenden und im Router keinen Port freigeben. Auf dem Handy kommt beim ersten Aufruf dieselbe Zertifikatswarnung wie oben – einmal [Zertifikat eintragen](#zertifikat-eintragen-keine-browser-warnung), dann ist sie weg. Wer das nicht dauerhaft will, schaltet den Zugriff nach dem Herunterladen wieder aus. Läuft auf dem Rechner eine Firewall (z. B. `ufw`), muss Port 8090 im Heimnetz erlaubt sein.

### Warnungen aufs Handy (Telegram)

FloraSpec kann jede Warnung über einen eigenen Telegram-Bot aufs Handy schicken, mit dem Foto, um das es geht (z. B. „12 % der Pflanzen sind gelb – schau bitte mal nach dem Rechten“). Dazu kommen Meldungen, wenn die Kamera nicht erreichbar ist und wenn sie wieder da ist. Das läuft **nur nach außen**: FloraSpec schickt die Nachricht an Telegram, Telegram stellt sie zu. FloraSpec bleibt von außen unerreichbar, im Router muss nichts geöffnet werden.

**Den Bot richtet der Chef (oder wer das Recht „System“ hat) einmal ein:**

1. In Telegram **@BotFather** öffnen, `/newbot` schicken, Namen und Benutzernamen (endet auf „bot“) wählen. BotFather antwortet mit einem **Token**.
2. In FloraSpec unter **⚙ Einstellungen › ⚠ Warnungen & Nachrichten › 📨 Telegram** den Token eintragen und speichern.

**Wer bekommt was** legt der Chef (oder wer Mitglieder verwalten darf) unter **👤 Konto → Team & Rollen** fest: bei jedem Konto 📱 aufklappen.

- **🌱 Pflanzen:** Blätter werden gelb, Blattfläche springt, Pflanzen zusammengewachsen, Licht aus, Lichtkontrolle am Morgen – für alle, die sich um die Pflanzen kümmern.
- **🔧 Technik:** Kamera nicht erreichbar/wieder da, fremdes Kamera-Zertifikat, Maßstab nach dem Umhängen unsicher, Speicherplatz, viele falsche Anmeldungen, Zugang eingerichtet – für alle, die sich um die Technik kümmern.
- Darunter lässt sich jede Nachricht einzeln wählen, dazu die **Kameras**, von denen Nachrichten kommen (Speicher und Anmeldungen betreffen keine Kamera).
- Ohne Auswahl bekommen der Chef und Rollen mit den Rechten „Kameras“ oder „System“ alles, alle anderen die Pflanzen-Nachrichten.

**Jede Person verbindet ihr eigenes Telegram:** auf der eigenen Konto-Seite (oben rechts auf den Namen) **Telegram verbinden** – oder der Chef erzeugt in der Kontenliste einen **Verbinden-Link** und schickt ihn der Person. Link auf dem Handy öffnen, im Bot auf **Start** tippen, fertig (FloraSpec erkennt das nach wenigen Sekunden). Der Link gilt 7 Tage und verbindet genau dieses Konto.

**Testnachricht senden** (Einstellungen) geht an dein eigenes, verbundenes Telegram, mit dem letzten Foto der Kamera.

Token und Chats stehen nur verschlüsselt in `config.json`. Ist das Internet kurz weg, versucht FloraSpec es noch dreimal (über etwa 12 Minuten). Wer vor Dezember 2026 schon einen Chat eingerichtet hatte: Er gehört jetzt zum Chef-Konto und bekommt weiter alles.

### Speicherplatz

Unter **⚙ Einstellungen › ⚠ Warnungen & Nachrichten › 💽 Speicherplatz** siehst du, wie viel Platz auf den Laufwerken frei ist, auf die FloraSpec schreibt (Datenordner und Ordner der Tagesfotos). FloraSpec prüft das alle 5 Minuten und warnt oben auf jeder Seite, als Desktop-Benachrichtigung und – falls eingerichtet und das Internet da ist – per Telegram:

- **Speicher knapp**: weniger frei als eingestellt (Standard 2 GB), abschaltbar.
- **Speicher voll**: weniger als 200 MB frei – dann können bald keine Fotos mehr gespeichert werden. Eigene Warnung, ebenfalls abschaltbar.

Jede Stufe meldet sich einmal. Die Warnung verschwindet von selbst, sobald wieder genug Platz ist. Die Einstellung gilt für alle Kameras.

Platz schaffen geht unter **⚙ Einstellungen › 📷 Kamera › Aufbewahrung**: Dort stehen Anzahl und Größe der Messbilder des laufenden Durchgangs, mit drei Knöpfen: **alle außer den letzten 24 Std.**, **alle außer den letzten 7 Tagen** oder **alle** löschen. Die Messwerte bleiben erhalten. Tagesfotos, Tagebuch und abgeschlossene Durchgänge werden nicht angefasst. Gelöschte Messbilder lassen sich aber nicht mehr ansehen oder neu messen.

### Eigene Sprache

Alle Texte der Oberfläche, der Warnungen und der Telegram-Nachrichten stehen in `sprachen/<code>.json` (`de.json`, `en.json`). So kommt eine neue Sprache dazu:

1. `sprachen/en.json` kopieren, z. B. nach `sprachen/fr.json`.
2. `_name` auf den Namen der Sprache setzen (z. B. `"Français"`) und die Texte übersetzen. Platzhalter wie `{n}` oder `{bot}` bleiben genau so stehen. Manche Texte enthalten HTML (`<b>`, `<a …>`), das bleibt ebenfalls.
3. Prüfen: `python3 floraspec.py --sprachen-pruefen` zeigt je Sprache, welche Texte fehlen und wo Platzhalter nicht passen.
4. Die Webseite neu laden: Die Sprache erscheint in der Auswahl oben rechts (Änderungen an den Dateien gelten sofort, ein Neustart ist nicht nötig).

Fehlt in einem Paket ein Text, nimmt FloraSpec den englischen, dann den deutschen. Das Protokoll (`floraspec.log`) bleibt deutsch, es dient der Fehlersuche. Über ein neues Sprachpaket als Pull Request freuen wir uns. Sprachdateien enthalten HTML, also nur Pakete aus vertrauenswürdiger Quelle verwenden.

### Bild und Belichtung

Unter **⚙ Einstellungen › 📷 Kamera › Bild & Belichtung** gibt es alle Regler der früheren Kamera-Webseite – **je Kamera eigene**, dauerhaft gespeichert und vor jedem Foto an die Kamera geschickt (auch nach einem Neustart der Kamera):

- **Belichtung:** automatisch mit Korrektur (dunkler/heller), Nachtmodus und Höchstverstärkung, oder manuell mit fester Belichtungszeit und Verstärkung – feste Werte machen die Messungen unter einer Pflanzenlampe besonders gleichmäßig
- **Bild:** Helligkeit, Kontrast, Farbsättigung, Schärfe, Rauschunterdrückung, JPEG-Qualität, Auflösung der Fotos
- **Farbe:** automatischer Weißabgleich, Weißabgleich-Modus (hilft unter lila LED-Licht), Effekte (nur in der Anzeige: FloraSpec legt sie als Filter über Fotos und Livebild, das Foto selbst und die Messung bleiben unverändert)
- **Für Fortgeschrittene:** Spiegeln, Drehen, Linsen- und Gamma-Korrektur, Pixelfehler-Korrektur, DCW

Oben steht, welche Kamera angeschlossen ist (Name, Sensor, Chip, WLAN-Stärke, Firmware). Regler und Bereiche passen sich dem Sensor an (OV2640, OV3660, OV5640). **📷 Testfoto mit diesen Werten** zeigt das Ergebnis vor dem Speichern, **↺ Alle auf Standard** stellt die Startwerte der Kamera wieder her. Bei einer **OV5640** startet die Sättigung auf **+2** (mit dem allgemeinen −2 ist ihr Bild so blass, dass helle Blattstellen nicht als grün erkannt werden); das gilt für neu erkannte Kameras, selbst gespeicherte Werte bleiben.

### Schärfe & Fokus

*⚙ Einstellungen › 📷 Kamera › 🔍 Livebild & Schärfe* (Recht „Einstellungen“):

- **Live-Messung:** FloraSpec holt laufend Bilder und misst die Kantenschärfe im gelben Rahmen (um die markierten Pflanzen, sonst die Bildmitte). Großer Wert, Balken bis zum besten bisher gemessenen Wert und Trend (↑ schärfer / ↓ unschärfer) – damit lässt sich eine **feste Linse von Hand** genau einstellen. Schritt-für-Schritt-Anleitung in der **❓ FAQ**.
- **Autofokus** (nur Kameras mit Fokusmotor, z. B. **OV5640 AF**; den OV5640 gibt es auch ohne, dann **Hat keinen Fokusmotor** drücken; Kamera-Firmware **floraspec-6** oder neuer – ältere Kameras per USB neu einbinden): FloraSpec fährt die Linse in Schritten durch, misst jeweils die Schärfe und nimmt die beste Stelle (Kontrast-Autofokus, ca. 30 s). Modi: **Automatisch** (einmal am Tag bei Licht neu scharfstellen), **Fest** (Position per Regler, bewegt die Linse sofort) oder **Aus**. Die Position wird vor jedem Foto gesetzt. Die Firmware stellt den Linsenmotor direkt über die Register des Sensors (ohne die Autofokus-Firmware des Herstellers). *Neu und erst mit simulierter Kamera getestet.*

### Kamera-Firmware aktualisieren

FloraSpec bringt die passende Kamera-Firmware mit, also auch bei jedem FloraSpec-Update. Hat eine Kamera eine ältere Version, erscheint auf ihrer Übersicht ein Hinweis. Unter **Einstellungen → 📷 Kamera → 🔄 Firmware** spielst du die neue Version **per WLAN** auf (ab Kamera-Firmware floraspec-7, mit FloraSpec-Passwort). Die Kamera prüft Prüfsumme und **Signatur** (ab floraspec-16 nimmt sie nur Firmware an, die mit dem Schlüssel der FloraSpec-Releases signiert ist – auch wer das Kamera-Passwort kennt, kann ihr keine fremde Firmware unterschieben), startet neu und meldet sich mit der neuen Version zurück. Name, WLAN, Schlüssel und Fotos im Kameraspeicher bleiben erhalten. Ältere Kameras einmal per USB neu einbinden. Bringt ein FloraSpec-Update neue Kamera-Firmware mit (für Kameras und daran angeschlossene Sensoren), steht das auf der Update-Seite samt der betroffenen Kameras. *Auf zwei echten Kameras getestet (floraspec-7 → floraspec-8).*

### Gerätestatus

Unter **🏠 Übersicht › 🩺 Gerätestatus** (oder **⚙ Einstellungen › 📷 Kamera › 🩺 Gerätestatus**) hat jedes Gerät einen eigenen Reiter. **Kameras** (ab Firmware floraspec-9) melden Chiptemperatur mit dem Höchstwert der letzten 24 Stunden, WLAN-Signal, WLAN-Abbrüche samt letztem Grund, Laufzeit und Grund des letzten Neustarts, freien Arbeitsspeicher, den Fotospeicher (SD-Karte oder intern), ihre Aufgabe (Growcam/Freecam/Tracker, Verbund, „fotografiert gerade selbst“) und die **letzten 20 Fehler**. Die Fehlerliste bleibt auf der Kamera auch über Neustarts erhalten, so sieht man z. B. nachträglich einen Spannungseinbruch in der Nacht oder Anfragen mit falschem Passwort (mit Absender-IP). Die **Stromaufnahme** schätzt FloraSpec aus dem, was an ist (≈ 1 W). Genau misst sie ein **INA219**-Modul in der 5-V-Leitung, angeschlossen an zwei freie Pins (GPIO 1, 14, 21, 41, 42 oder 47). Der Reiter **FloraSpec** zeigt Version, Laufzeit, Arbeitsspeicher, Last, Temperatur und Plattenplatz des Rechners und die letzten Fehler aus dem Protokoll. 🟢 gut · 🟡 im Auge behalten · 🔴 kümmern. *Auf zwei echten Kameras getestet; INA219 nur ohne Modul (wird sauber als „nicht gefunden“ gemeldet).*

### Fotospeicher in der Kamera

Kamera-Firmware **floraspec-7** oder neuer (ältere Kameras per USB neu einbinden). Ist FloraSpec nicht erreichbar (PC aus, WLAN weg …), fotografiert die Kamera selbst weiter und lässt die Dunkelzeiten aus. Sie beginnt damit, wenn sich FloraSpec ein Foto-Intervall plus 15 Minuten lang nicht gemeldet hat. FloraSpec schickt ihr alle 5 Minuten den aktuellen Plan (Uhrzeit, Intervall, Auflösung, Lichtzeiten); das ist zugleich das Lebenszeichen.
- **Mit microSD-Karte:** gleicher Takt wie FloraSpec. Optional **„auf der SD-Karte behalten“**: Die Fotos bleiben dann auf der Karte, FloraSpec holt jedes trotzdem nur einmal ab.
- **Ohne Karte (Notfallmodus):** interner Speicher (8 MB), höchstens 1 Foto pro Stunde. Ab 80 % Belegung ersetzt jedes neue Foto das älteste, der Speicher läuft also nie über.
- Ist FloraSpec wieder da, holt es die Fotos ab, wertet sie wie eigene aus (ohne nachträgliche Warnungen), sortiert sie an der richtigen Stelle der Messreihe ein und löscht sie dann auf der Kamera.
- **Uhrzeit:** Jedes Foto trägt die Neustart-Nummer und Laufzeit der Kamera im EXIF-Kopf. Nach einem Neustart rechnet FloraSpec die echte Aufnahmezeit daraus zurück und berichtigt sie im Foto, bei „behalten“ auch auf der Karte. Geschätzte Zeiten stehen im Protokoll.
- **Kamera fotografiert immer selbst** (nur mit SD-Karte): FloraSpec macht dann keine eigenen Fotos mehr, die Kamera fotografiert im eingestellten Takt auf die Karte, und FloraSpec holt alle paar Minuten bzw. gleich nach dem Start ab. FloraSpec muss also nicht dauernd laufen, beim nächsten Start wird alles nachgeholt. Belichtung und Bildregler gibt FloraSpec bei jedem Abgleich an die Kamera; der Autofokus läuft in diesem Modus nicht. Ohne Karte fotografiert FloraSpec automatisch wieder selbst.
- Knöpfe unter **⚙ Einstellungen › 📷 Kamera › 💾 Speicherkarte**: ein/aus, behalten, „Jetzt abholen“, „Alle Fotos auf der Kamera löschen“.
- SD-Steckplatz: diymore/Freenove ESP32-S3 CAM (1-Bit-Modus, GPIO 39/38/40). *Auf zwei echten Kameras erkannt (microSD 4 GB).*

### Update & Sicherung

*⚙ Einstellungen › 🛠 Wartung* (Recht „System“):

- **Nach Updates suchen** fragt GitHub nach der neuesten Version – nur wenn du klickst. FloraSpec sucht und installiert nie von selbst.
- **Echtheit:** FloraSpec fragt über die feste Nummer des Original-Repositorys (ein Nachbau oder ein umgeleiteter Name hätte eine andere), nur per HTTPS mit geprüftem Zertifikat und nur bei GitHub-Adressen. Der Windows-Installer muss genau die SHA-256-Prüfsumme haben, die GitHub für ihn nennt, und vom Projekt hochgeladen sein. Bei einem `git clone` (Linux, Raspberry Pi) muss der geholte Stand genau der Commit sein, den GitHub für die Version meldet; es wird nur vorgespult – eigene Änderungen werden nie überschrieben.
- **Installieren** braucht dein FloraSpec-Passwort. Windows: der Installer läuft mit kleinem Fortschrittsfenster und startet FloraSpec danach neu. Linux/Pi: FloraSpec startet nach dem Update neu.
- **Sicherung:** vor einem Update sinnvoll. Als ZIP herunterladen (ohne oder mit Messbildern) oder per Häkchen vor dem Update automatisch anlegen lassen (`<Datenordner>/sicherungen/`, wird nie automatisch gelöscht). Sie enthält Einstellungen, Konten, Kameras, WLAN, Messwerte, Tagebuch, Durchgänge – auch verschlüsselte Passwörter samt Schlüssel, also gut aufbewahren. Zurückholen: FloraSpec beenden, `config.json` und `daten/` aus dem ZIP in den Datenordner kopieren, starten.
- **Umstieg von Planty healthcare** (alter Name bis Dezember 2026): Der Update-Knopf einer Planty-Version findet FloraSpec nicht (er erwartet noch den alten Namen des Repositorys) – einmal von Hand aktualisieren. Windows: `FloraSpec-Setup-….exe` von den [Releases](https://github.com/artetremo-cell/floraspec/releases) herunterladen und starten. Linux/Pi: im Programmordner `git pull` und danach `./install.sh` (ersetzt den alten Dienst `planty-healthcare` durch `floraspec`). Daten, Zugang, Kameras und Tagesfotos bleiben, wo sie sind; danach geht der Update-Knopf wieder. Kameras mit Firmware `planty-…` laufen weiter, die Nummer zählt einfach weiter (`floraspec-12` folgt auf `planty-11`).

### Module: an- und abschalten, was du brauchst

FloraSpec besteht aus einem Grundprogramm (Pflanzen, Workspaces, Licht, Tagebuch, Kalender, Konten, Demo-Galerie) und Modulen. Seit Version 1.13 lädst du nur noch das Grundprogramm herunter; alle Module (Kamera, Sensoren, Steckdosen, Smarthome, Displays, Telegram …) kommen aus dem **Modul-Katalog**. Unter **⚙ Einstellungen → 🧩 Module** schaltest du jedes einzeln ab und wieder an oder entfernst es; danach startet FloraSpec kurz neu. Deine Daten bleiben dabei erhalten.

- **Einrichtungs-Assistent „Was hast du?“:** fragt beim ersten Start nach Kamera, Sensoren, Steckdosen usw. und installiert die passenden Module aus dem Katalog (dafür einmal dein Passwort; braucht Internet). Er lässt sich auf der Module-Seite jederzeit wieder öffnen.
- **Update von 1.12 oder älter:** Was du an Modulen benutzt hast, bleibt. Linux/Pi (Git) übernimmt sie ohne Internet aus dem alten Stand; unter Windows erscheint einmal die Karte **Module aus dem Katalog nachholen** – ein Klick mit Passwort, fertig.
- **Ohne Internet:** Module als `.fsmod`-Datei von der [Katalog-Seite](https://github.com/floraspec-app/module/releases/latest) herunterladen und unter Module → **Hochladen** installieren.
- **Abhängigkeiten:** Freecam, Tracker, Beschneiden, Rauch/Flammen und Verbund brauchen das Kamera-Modul. Beim Installieren aus dem Katalog kommt das Nötige mit; beim Ausschalten steht da, was mit ausfällt; beim Einschalten geht das Nötige mit an.
- **Ohne Kamera-Modul** ist jeder Platz ein Durchgang ohne Kamera: Tagebuch, Klima und Kalender laufen weiter, alte Fotos und Messwerte bleiben.
- **Blatterkennung** ist ein eigenes Modul: Sie misst auf jedem Foto Blattfläche und gelbe Blätter, zeichnet das Messbild und regelt die Belichtung nach den Blättern. Ohne sie macht die Kamera nur Fotos (Tagesfotos, Zeitraffer); Beschneiden braucht sie. Schaltest du sie später ein, misst FloraSpec die Fotos des laufenden Durchgangs nach.
- **Modul-Katalog:** **Katalog laden** holt die Liste offizieller Zusatzmodule von GitHub – nur, wenn du drückst. FloraSpec prüft Signatur und Prüfsumme, Installieren braucht dein Passwort. Dort stehen alle offiziellen Module, z. B. auch der **Gießplan** (merkt sich je Workspace, wann zuletzt gegossen wurde); Updates einzelner Module kommen ebenfalls von dort.
- **Fremde Module** laufen erst, wenn der Chef sie mit Passwort bestätigt hat. Installiere nur, wem du vertraust: Ein Modul kann alles, was FloraSpec kann.
- Ist ein Modul beschädigt, steht oben auf jeder Seite ein roter Hinweis.

### Hilfe

An fast jedem Abschnitt steht ein kleines **?** (die Hilfe zur gerade offenen Seite steht im Menü ❔ Hilfe). Es öffnet ein Fenster mit der Hilfe zum Thema – was es tut, wann man es braucht, worauf man achten sollte. Unten im Fenster führt **📖 Alle Hilfethemen** zum Verzeichnis. Die Texte stehen in den Sprachdateien (`hilfe.*`).

### Team: Chef und Rollen

Oben rechts auf deinen Namen (👤) klicken → Seite **Konto**. Dort änderst du deinen eigenen Zugang; darunter steht **👥 Team & Rollen**.

- **Chef:** Wer FloraSpec einrichtet, ist der Chef und darf alles. Gärtnerst du allein, siehst du hier nur einen Knopf **➕ Rolle hinzufügen** – sonst nichts.
- **Rollen** (bis zu 4, nur der Chef legt sie an): Namen frei wählen (z. B. *Gärtner*, *Technik*, *Familie*, *Gießdienst*) und Rechte anhaken. **Ansehen dürfen alle:** Übersicht, Fotos, Livebild, Klima, Tagebuch, frühere Durchgänge und Kalender, dazu Eigenes (Profilbild, Aufgabe, Passwort, Telegram, Anordnung der Übersicht, Kalender-Aufträge bestätigen). Die Rechte:

  | Recht | erlaubt |
  |---|---|
  | Tagebuch schreiben | Einträge anlegen, bearbeiten, löschen, merken |
  | Klima eintragen | Temperatur/Luftfeuchte von Hand eintragen und löschen |
  | Warnungen erledigen | Warnungen bestätigen, Fotos nicht werten, Schädlingsbefall „gesehen“ |
  | Foto jetzt | sofort ein Foto aufnehmen |
  | Herunterladen | Durchgänge als ZIP, Messwerte als CSV, Pflanzenprofile |
  | Kalender-Aufträge | Termine und Aufträge für andere anlegen/löschen |
  | Durchgänge führen | Durchgang einrichten, abschließen, fortsetzen, löschen, Pflanzen markieren, umhängen |
  | Einstellungen | Einstellungen von Durchgang und Kamera (Licht, Bild, Fokus, Warnungen, Anzeige, Substrat, Pflanzenprofile) |
  | Kameras | einbinden (USB), WLAN, Verbund, Firmware, zuordnen, tauschen, löschen |
  | System | Telegram-Bot, Zugriff im WLAN, Aussehen, Speicherplatz, Sprache, Update, Sicherung, Protokolle, Beenden |
  | Mitglieder verwalten | Leute einladen, verschieben, löschen – nur in Rollen, die nicht mehr dürfen als die eigene |
  | Angemeldet bleiben | bis 7 Tage angemeldet bleiben; ohne: jedes Mal anmelden, nach 30 Min. ohne Nutzung abgemeldet |

  Was ein Konto nicht darf, blendet FloraSpec aus, und FloraSpec lehnt solche Anfragen auch direkt ab. Änderungen an einer Rolle gelten sofort. Eine Rolle lässt sich löschen, wenn niemand mehr darin ist. Nur der Chef darf den Werksreset. Auf Wunsch gilt eine Rolle nur für **bestimmte Workspaces**: Sie sieht und bedient dann nur diese mit ihren Kameras, Technik und Konten sind für sie gesperrt. Der Feueralarm geht trotzdem an alle.
- **Mitglieder** (bis zu 20 je Rolle): bei der Rolle **➕ Person einladen**, eintragen, für wen es ist, mit deinem Passwort bestätigen. FloraSpec zeigt einen **Einmal-Code** (`XXXX-XXXX-XXXX-XXXX`), der 24 Stunden und nur einmal gilt. Die Person gibt ihn auf der Anmeldeseite unter **Einmal-Code bekommen?** ein und legt sofort Benutzernamen und Passwort fest. Unter **Ändern …** beim Konto: **Neuer Einmal-Code** (Passwort vergessen), **In Rolle** verschieben, Aufgabe setzen, **Löschen** (meldet sofort überall ab).
- **Chef-Platz übergeben:** z. B. richtet jemand aus der IT alles ein und übergibt dann an die Person, die das Ganze betreut. Der bisherige Chef wählt, in welche Rolle er selbst wechselt; zurück geht es nur, wenn der neue Chef wieder übergibt.
- **📜 Änderungsprotokoll** (⚙ Einstellungen › 🛠 Wartung): jede Änderung an den Einstellungen mit Zeit, Konto, IP-Adresse und alt → neu. Passwörter, Token und Kontonamen erscheinen nur als „•••“. Sichtbar mit dem Recht „System“.
- **Umstellung von älteren Versionen:** Das älteste Admin-Konto wird Chef, weitere Admins kommen in die Rolle **Admin** (alle Rechte), Wächter in die Rolle **Wächter** (nur ansehen). Die alten Profile (Einzel/Wächter/Mega) gibt es nicht mehr.

### Zertifikat eintragen (keine Browser-Warnung)

FloraSpec verschlüsselt jede Verbindung. Für Adressen im Heimnetz (`localhost`, `<Rechner>.local`, `192.168.…`) stellt aber keine öffentliche Stelle wie Let's Encrypt Zertifikate aus – deshalb hat FloraSpec eine **eigene kleine Zertifizierungsstelle**. Trägst du sie einmal auf einem Gerät ein, warnt der Browser dort nicht mehr, auch wenn FloraSpec sein Server-Zertifikat später selbst erneuert.

- **Wo:** Seite **🔏 Zertifikat eintragen** (Link auf der Anmeldeseite, unter 👤 Konto → Mein Zugang und unter ⚙ Einstellungen › Konten & Zugang › Zugriff im WLAN), Adresse `/zertifikat`. Dort gibt es die Datei `floraspec-ca.crt`, ihren Fingerabdruck und Schritt-für-Schritt-Anleitungen für Windows, Mac, Firefox, Chrome unter Linux, Android und iPhone/iPad.
- **Am FloraSpec-Rechner selbst** geht es mit einem Klick (**Auf diesem Rechner eintragen**): Windows trägt es für deinen Benutzer ein (fragt einmal nach), unter Linux trägt FloraSpec es für Chrome/Chromium und Firefox ein (braucht `sudo apt install libnss3-tools`). Unter Windows auch über den Installer oder Startmenü → **FloraSpec – Zertifikat eintragen**; von Hand: `floraspec.py --zertifikat-eintragen`.
- **Sicher eingeschränkt:** Die Zertifizierungsstelle darf nur für diesen Rechner und private Adressen unterschreiben (X.509 *Name Constraints*). Für Banken, Shops oder andere Seiten gilt sie nicht – selbst wenn jemand ihren Schlüssel (`daten/tls/ca-schluessel.pem`, nur für deinen Benutzer lesbar) stehlen würde.
- **Fingerabdruck vergleichen:** Auf anderen Geräten vor dem Eintragen kurz mit dem Fingerabdruck vergleichen, den die Seite direkt am FloraSpec-Rechner zeigt.
- **Neu eintragen** musst du nur nach einem Werksreset oder wenn der Rechner umbenannt wurde (dann erzeugt FloraSpec eine neue Zertifizierungsstelle).

### Sicherheit

- **Erstanmeldung `admin`/`admin`:** gilt nur, solange noch kein eigener Zugang eingerichtet ist (neue Installation oder nach dem Zurücksetzen), nur 60 Minuten nach dem Start bzw. Zurücksetzen, und erlaubt nichts außer dem Festlegen eigener Zugangsdaten. Solange jemand einrichtet, nimmt FloraSpec `admin`/`admin` von keinem anderen Gerät an; danach ist es weg. `admin` als neues Passwort wird abgelehnt. Kommt dir jemand zuvor (admin/admin geht nicht mehr, obwohl du nichts eingerichtet hast): am Rechner zurücksetzen – das geht nur dort, nicht übers Netz.
- **Anmeldung:** Jedes Konto meldet sich mit eigenem Benutzernamen und Passwort an. Passwörter müssen 8 bis 256 Zeichen lang sein und Buchstaben, Zahlen und Sonderzeichen enthalten, aber nicht den Benutzernamen. Ändern unter **👤 Konto → 🔐 Mein Zugang** (dafür das aktuelle Passwort eingeben; deine anderen Geräte werden dabei abgemeldet).
- **Angemeldet bleiben** (Chef und Rollen mit diesem Recht; alle anderen melden sich immer neu an und werden nach 30 Min. Leerlauf abgemeldet): Ohne Haken endet die Anmeldung, wenn der Browser geschlossen wird (spätestens nach 12 Std. ohne Benutzung). Mit Haken bleibt man angemeldet, aber **höchstens 7 Tage**, danach muss man sich in jedem Fall neu anmelden. Oben rechts **Abmelden**, unter 👤 Konto **Meine anderen Geräte abmelden**.
- **Fehlversuche:** Nach 5 falschen Anmeldungen wartet FloraSpec 30 s, danach immer länger (bis 15 Min.). Nach 10 Fehlversuchen kommt eine Benachrichtigung (Desktop und Telegram). Jeder Fehlversuch steht mit IP-Adresse im Protokoll. Nur eine richtige Anmeldung des Chefs setzt den Zähler zurück (die eines anderen Kontos nicht – sonst ließe sich die Sperre damit umgehen); sonst verfallen Fehlversuche nach 24 Std. ohne neuen.
- **Passwort vergessen:** Der Chef (oder wer Mitglieder verwalten darf) gibt dir einen neuen Einmal-Code. Am Rechner, auf dem FloraSpec läuft: `python3 floraspec.py --zugang-zuruecksetzen` – mit Benutzernamen bekommt dieses Konto ein neues Passwort, Enter entfernt das Chef-Konto und schaltet die Erstanmeldung `admin`/`admin` ein (wer sich so anmeldet, ist der neue Chef). Rollen und Mitglieder bleiben, alle Geräte werden abgemeldet.
- **HTTPS:** Die Weboberfläche ist verschlüsselt (TLS 1.2/1.3, nur ECDHE mit AES-GCM oder ChaCha20). Das Server-Zertifikat stellt FloraSpecs eigene, auf diesen Rechner beschränkte Zertifizierungsstelle aus (`daten/tls/`, beim ersten Start erzeugt, erneuert sich selbst) – einmal je Gerät [eintragen](#zertifikat-eintragen-keine-browser-warnung), dann warnt kein Browser mehr. Wer `http://` aufruft, wird umgeleitet.
- **Kamera:** Mit der FloraSpec-Firmware ist auch die Verbindung zur Kamera verschlüsselt und durch das Kamera-Passwort geschützt. Meldet sich unter der Kamera-Adresse ein Gerät mit anderem Zertifikat, macht FloraSpec keine Fotos mehr und warnt. Beim Einbinden per USB trägt FloraSpec den neuen Fingerabdruck selbst ein. Nur wenn die Kamera außerhalb von FloraSpec neu bespielt wurde: in den Einstellungen bei der Kamera **Neuem Zertifikat vertrauen** drücken.
- **Verbindung zur Kamera:** TLS 1.2 mit ECDHE (Forward Secrecy) und AES-256-GCM, Zertifikat per Fingerabdruck fest gemerkt, Kamera-Passwort mit 256 Bit Zufall. Wer im WLAN mithört, sieht nur verschlüsselte Daten; ein Gerät, das sich als Kamera ausgibt, wird abgelehnt. Antworten über 16 MB und Bilder über 60 Megapixel nimmt FloraSpec nicht an (kein Speicher-Überlauf durch ein fremdes Gerät).
- **Grenzen, ehrlich gesagt:** Wer eine Kamera **in die Hand bekommt**, kann ihren Speicher über USB auslesen – darin stehen das WLAN-Passwort und der Schlüssel dieser einen Kamera (nicht das Kamera-Passwort, nur sein Hash). Deshalb: Kameras in ein **eigenes Gäste- oder IoT-WLAN** stecken und eine verlorene Kamera durch Neueinbinden ersetzen (die alte wird damit wertlos). Und: Wer Zugriff auf das Benutzerkonto des Rechners hat, auf dem FloraSpec läuft, kommt auch an `daten/geheim.key` – den Rechner also selbst gut schützen.
- **FloraSpec beenden / neu starten:** **⚙ Einstellungen › 🛠 Wartung → ⏹ Beenden & Neustart** hält FloraSpec an oder startet es neu, nur mit deinem FloraSpec-Passwort. Laufende Fotos werden noch abgewartet. Als Autostart-Dienst (Linux/Pi) bleibt FloraSpec danach aus, bis du `systemctl --user start floraspec` eingibst oder den Rechner neu startest. Unter Windows startest du es wieder über das Startmenü.
- **Werksreset:** **⚙ Einstellungen › 🛠 Wartung → 🧨 Werksreset** löscht alle Daten (Einstellungen, Zugang, WLAN, Messwerte, Fotos, Durchgänge, Protokolle, Schlüssel, Zertifikate; auf Wunsch die Tagesfotos – dort nur FloraSpec-eigene Dateien) und startet neu mit der Erstanmeldung. Nur Sprache und Erreichbarkeit im WLAN bleiben. Geht **nur am Gerät selbst** (Browser auf dem Rechner mit FloraSpec), nur als Chef und nur mit deinem Benutzernamen und Passwort. Raspberry Pi ohne Bildschirm: FloraSpec beenden, `python3 floraspec.py --werksreset`.
- **Browser-Schutz:** FloraSpec lässt sich nicht in fremde Seiten einbetten (Clickjacking), führt nur die eigenen, mit einem Einmal-Code gekennzeichneten Skripte aus und schickt Formulare nur an sich selbst (strenge Content-Security-Policy: eingeschleuster Code läuft im Browser nicht), weist Anfragen fremder Webseiten (Origin/Sec-Fetch-Site) und fremder Namen (DNS-Rebinding) ab und verrät keine Versionsnummern. Ein Gerät darf höchstens 48 Verbindungen gleichzeitig offen halten, alle zusammen 300; die Anmeldesperre zählt bei IPv6 je Netz (/64), damit wechselnde Adressen sie nicht umgehen.
- **Nichts im Klartext:** Passwörter sind nur als Hash (scrypt) gespeichert, Benutzernamen verschlüsselt, Einmal-Codes nur als Hash. Kamera-Passwörter, das gemerkte WLAN-Passwort und der Telegram-Token samt Chats stehen verschlüsselt in `config.json`, der Schlüssel getrennt in `daten/geheim.key` (beide nur für deinen Benutzer lesbar). Im Protokoll stehen keine Benutzernamen, und in Downloads von Durchgängen (ZIP) keine Kamera-Passwörter.

### Tracker einrichten (Gelbtafel, Hygrometer, Erde)

Jede Kamera kann nebenbei drei Dinge beobachten: eine **🪰 Gelbtafel**, ein **📟 Hygrometer** und die **🟫 Erde**. Keiner dieser Tracker ist von sich aus an. Unter **⚙ Einstellungen › 🌱 Durchgang & Pflanzen › 🔎 Tracker → 🔎 Tracker einrichten** holt FloraSpec ein frisches Foto. Oben wählst du, was du markierst, und ziehst im Foto einen Rahmen darum (Maus oder Finger). Markieren schaltet den Tracker ein; der Haken im Formular darunter schaltet ihn wieder aus, ohne den Rahmen zu verlieren. **Testen** zeigt, was FloraSpec auf dem Foto erkennt (Tafel gestrichelt, gezählte Tiere rot/blau, abgelesene Werte, Erd-Kennzahl), **Speichern** übernimmt alles.

**Trackercam:** Eine Kamera, die nur beobachten soll, bindest du direkt als Trackercam ein: beim Einbinden per USB (Verwendung „🪰 Trackercam“, auch über **🏠 Übersicht › Alle Kameras › 🪰 Neue Trackercam**), beim Zuordnen einer Kamera („als neue Trackercam“) oder auf der Seite „Neuer Durchgang“ einer Kamera ohne Durchgang (**Als Trackercam nutzen**). Danach landest du gleich auf „Tracker einrichten“. Eine Trackercam fotografiert ca. 10-mal am Tag (bei Befall alle 30 Minuten) und zeigt auf ihrer Übersicht die Karten der eingeschalteten Tracker. Gehört sie als Zusatzkamera zu einem Durchgang, gehen die Hygrometer-Werte in dessen Klima.

### Sensoren an der Kamera

Ab Kamera-Firmware **floraspec-17** findet die Kamera angesteckte Sensoren selbst (ESP32-S3 CAM, Pinbelegung ESP32-S3-EYE), egal an welchem freien Pin: **GPIO 21, 47, 14, 41, 42**, analog nur **GPIO 1 und 3**. Eingebaut sind DHT22/DHT11, DS18B20, SHT3x/SHT4x, AHT20, BME280 und kapazitive Bodenfeuchte-Sensoren; an echter Hardware getestet sind bisher DHT22 und Bodenfeuchte. Auch mehrere Sensoren je Kamera gehen, jeder mit eigenem Namen. So schließt du die beiden getesteten an:

| Sensor | Anschluss |
|---|---|
| **DHT22** (Temperatur + Luftfeuchte) | DATA → **GPIO 21**, + → 3V3, − → GND (Pull-up 10 kΩ, auf 3-Pin-Modulen schon drauf) |
| **Kapazitiver Bodenfeuchte-Sensor** | AOUT → **GPIO 1**, VCC → 3V3, GND → GND |

- Ohne Sensoren ändert sich nichts. Die Kamera misst alle 30 s (DHT22) bzw. 10 s (Boden), nie mitten in eine Aufnahme hinein.
- Temperatur und Luftfeuchte landen bei laufendem Durchgang wie gewohnt unter **🌡 Klima** (Quelle „Sensor (Kamera)“, höchstens alle 25 Minuten).
- **Abgleich** (DHT22 sind ungenau): Karte **🎚 Temperatur/Luftfeuchte abgleichen** auf der Klima-Seite. Gutes Hygrometer neben den Sensor legen, ein paar Minuten warten, seine Werte eintragen → **Referenzpunkt speichern**. Ein Punkt ergibt einen festen Ausgleich, mehrere Punkte bei verschiedenem Klima (z. B. Lampe an/aus, mindestens 3 °C bzw. 10 % auseinander) eine Ausgleichsgerade. Die Rohwerte bleiben gespeichert, bisherige Sensorwerte des Durchgangs werden bei jeder Änderung neu berechnet.
- Die **Bodenfeuchte** hat auf der Klima-Seite eine eigene Karte mit Verlauf. Einmessen: Sensor in die Luft halten → **Ist gerade trocken**, dann ins Wasserglas (nur bis zur Linie) oder in frisch gegossene Erde → **Ist gerade nass**. Danach zeigt FloraSpec Prozent statt mV und warnt auf Wunsch, wenn die Erde trocken wird. Ein nicht gesteckter Sensor (rauschender oder fehlender Wert) wird erkannt und nicht eingetragen.
- **Mit Fotospeicher** (⚙ Einstellungen › 📷 Kamera › 💾 Speicherkarte) schreibt die Kamera die Messwerte alle 10 Minuten auch auf ihre SD-Karte (bzw. den internen Speicher). FloraSpec holt sie mit den Fotos nach – Lücken, in denen der PC aus war, füllen sich so von selbst. Die Datei bleibt auf der Kamera (auf SD rund zwei Jahre, dann rollt sie).

- **Namen und Pflanze**: Karte **🏷 Sensoren benennen** auf der Klima-Seite. Name (z. B. „Zelt oben“) und Pflanze je Sensor erscheinen auf dem Display; die Werte des Klima-Sensors gelten danach für die gewählte Pflanze (sonst für den ganzen Durchgang).

### Display (Touch-Display mit Klima und Vorschaubild)

Es gibt zwei passende Displays: das **ESP32-2432S028R** („Cheap Yellow Display“, 2,8″ Touch, ca. 10 €) und das **7″-Display ESP32-S3-Touch-LCD-7B** (1024×600, lässt sich nur an- und ausschalten, nicht dimmen). Das kleine zeigt je Kamera eine Seite: Vorschaubild (etwa 40 % der Anzeige), **Temperatur**, **Luftfeuchte** und **VPD** – farbig hinterlegt wie in FloraSpec (grün = im Richtwert der Phase, gelb = bis 0,2 kPa daneben, rot = weiter daneben, grau = kein Richtwert) – und darunter die übrigen Sensoren dieser Kamera (Bodenfeuchte, Werte je Pflanze). **Antippen** = nächste Kamera; nach der letzten Kamera kommt **Alle Sensoren**, dann wieder die erste Kamera.

- **Einrichten:** ⚙ Einstellungen › 🌡 Sensoren & Display › 🖥 Display → Display per USB-Datenkabel an den FloraSpec-Rechner → **Prüfen** → Name, Bestätigung, eigenes Passwort → **Display einrichten**. FloraSpec spielt die mitgelieferte Firmware auf und gibt dem Display das WLAN der Kameras und einen neuen Schlüssel.
- **Ablauf:** FloraSpec schickt jede Minute die Werte und bei neuen Fotos das Vorschaubild ans Display (nur von FloraSpec zum Display, signiert; „Zugriff im WLAN“ muss nicht an sein). Kommt 5 Minuten nichts, steht oben rot „offline“.
- **Anzeige aus:** nach der eingestellten Zeit ohne Berührung (Standard 5 Min., 0 = bleibt an). **BOOT-Knopf** kurz drücken = aus/an, Antippen weckt.
- Pro Display einstellbar: Helligkeit, Aus-Zeit, welche Kameras, Adresse (normalerweise `<name>.local`, sonst die IP, die das Display beim Warten anzeigt).
- Firmware selbst bauen (nur Entwickler): `python3 firmware/display.py bauen`.

### WLAN-Wächter (Zelt offen? Bewegung im Raum?)

Ein Modul, das ab Werk aus ist (⚙ Einstellungen → 🧩 Module). Kleine ESP32-Sensoren merken an den WLAN-Funkwellen, ob ein Zelt offen steht oder sich im Raum etwas bewegt – ohne Kamera, Bilder oder Töne, alles bleibt im Heimnetz.

- **Zelt:** Grow-Zelte sind innen mit Folie beschichtet, die WLAN dämpft. Liegt der Sensor im Zelt, kommt bei offener Tür mehr Signal an. Den Unterschied lernt er einmal an. FloraSpec erinnert auf Wunsch, wenn das Zelt zu lange offen steht.
- **Raum:** Scharf stellen, eine Minute Zeit zum Rausgehen, danach meldet FloraSpec Bewegung.
- **Sensor einrichten:** klassischen ESP32 oder ESP32-S3 (mind. 4 MB Speicher, sonst keine Teile) an den FloraSpec-Rechner stecken → 🏠 Übersicht › 📡 WLAN-Wächter › **Neuen Sensor per USB einrichten**. Firmware, gespeichertes WLAN und ein eigenes Passwort kommen automatisch drauf; danach reicht ein USB-Netzteil. C3, C6 und S2 gehen nicht.
- **Zelt anlernen** (beim Sensor auf **Einrichten**): Zelt schließen → „Zelt ist jetzt ZU“, 10 s warten; Zelt öffnen → „Zelt ist jetzt OFFEN“, 10 s warten. Ab 3 dB Unterschied ist es zuverlässig, sonst einen anderen Platz probieren.
- **Raum kalibrieren:** „Kalibrieren starten“, innerhalb von 20 s rausgehen, dann misst er 20 s den leeren Raum. Beim Durchlaufen muss die Kurve über die gestrichelte Linie steigen. Zu viele Meldungen: Empfindlichkeit senken.
- **Neu anlernen** nach jedem Umstellen von Sensor oder Router, nicht nach Stromausfall oder Update.
- **Grenzen:** eine praktische Hilfe, keine Alarmanlage. Funkwellen gehen durch Wände; Leute im Nebenraum, Haustiere oder ein Ventilator können Fehlalarme auslösen.
- **Firmware-Updates** kommen mit dem Modul und laufen über WLAN (Einrichten › Technik). Der Sensor nimmt nur signierte Wächter-Firmware für seinen Chip und keine ältere; kommt er mit der neuen nicht ins WLAN, startet nach 5 Minuten die alte. Bei sehr schwachem WLAN (um −80 dBm) kann die Übertragung abreißen; die alte läuft dann weiter. Nochmal versuchen oder den Sensor fürs Update näher an den Router holen.
- **Ohne FloraSpec-USB:** Ein Sensor ohne WLAN öffnet das Netz `FloraSpec-Waechter-XXXX` (Seite `192.168.4.1`). BOOT 5 s halten = Werkseinstellungen. MQTT/Home Assistant geht über die Seite des Sensors, ab Werk aus.
- Firmware selbst bauen (nur Entwickler, PlatformIO): `python3 firmware/waechter.py`, Quelltext in [`firmware/FloraSpecWaechter`](../firmware/FloraSpecWaechter).

### Steckdosen (Licht, Lüfter & Co. schalten)

FloraSpec schaltet WLAN-Steckdosen direkt im Heimnetz – ohne Cloud dazwischen: **Tuya / Smart Life** (getestet mit ANTELA, Protokoll 3.5), dazu **Shelly** und **Tasmota** (eingebaut, aber noch ungetestet). Menü: ⚙ Einstellungen › 🔌 Geräte & Netzwerk › 🔌 Steckdosen oder 🏠 Übersicht › 🔌 Steckdosen.

- **Tuya einbinden (ohne Entwicklerkonto):** In der Smart-Life-App „Ich“ → Zahnrad → „Konto und Sicherheit“ → **User Code**. Den Code in FloraSpec eintragen → **QR-Code anzeigen** → in der App „Ich“ → Scan-Symbol oben rechts → scannen und bestätigen. FloraSpec holt einmalig Geräteliste und Local Keys (verschlüsselt gespeichert), sucht die Steckdosen im WLAN und zeigt sie zum Übernehmen an. Neu gekoppelte Steckdose = neuer Schlüssel → Schritt wiederholen.
- **Aufgabe und Kamera:** Licht, Abluft, Umluft, Heizung, Kühlung, Befeuchter, Entfeuchter, Bewässerung oder Sonstiges; die Kamera liefert Lichtplan und Messwerte, Warnungen erscheinen bei ihr.
- **Modi:** *Von Hand* (Knöpfe), *Lichtplan der Kamera* (auch 24/0), *Zeitplan* (bis 6 Fenster, auch über Mitternacht), *Intervall* (z. B. 15 Min. an / 45 Min. aus, wahlweise nur bei Licht), *Klima-Regel* (Temperatur, Luftfeuchte, VPD oder Bodenfeuchte über/unter einer Schwelle, mit Abstand gegen ständiges Klicken, Mindestpause, Tageszeit und Verhalten bei Sensorausfall). Neu eingebundene Steckdosen bleiben, wie sie sind, bis du einen Knopf drückst oder einen Modus wählst.
- **Übersteuern:** In den automatischen Modi schalten die Knöpfe für die gewählte Zeit (15 Min. bis 8 Std.), danach gilt wieder der Modus; „Wieder automatisch“ beendet das sofort. Wird die Steckdose in der App oder am Knopf umgeschaltet, greift FloraSpec eine Stunde lang nicht ein.
- **Sicherheit & Warnungen:** Höchstdauer am Stück (z. B. Pumpe), Warnung „kaum Strom“ (Lampe an, aber unter X Watt → kaputt?), Warnung bei nicht erreichbarer Steckdose (Desktop, Telegram-Nachricht „Steckdose“).
- **Strom:** Steckdosen mit Messung zeigen Watt, Volt, mA und den Verbrauch des Tages (aufsummiert, 62 Tage in `daten/steckdosen.json`).
- **Cloud abklemmen:** Tuya-Steckdosen melden sich weiter bei Tuya. Wer das nicht will, sperrt ihnen im Router das Internet (FRITZ!Box: Kindersicherung → „gesperrt“) – FloraSpec schaltet weiter, die App geht dann nur noch zu Hause, Zeitpläne in der Steckdose selbst können falsch laufen.
- IP-Adresse gewechselt? FloraSpec sucht Tuya-Steckdosen von selbst neu (Rundruf auf UDP 6666/6667/7000) oder per Knopf **Im WLAN suchen**.

### Hygrometer im Bild ablesen

Liegt ein Thermo-/Hygrometer mit Ziffernanzeige (LCD, 7-Segment) im Kamerabild, liest FloraSpec es bei jedem Foto ab. Unter **🔎 Tracker einrichten** je ein Rechteck nur um die Ziffern der Temperatur und der Luftfeuchte ziehen (ohne % und °C), **Testen** – FloraSpec zeigt, was es erkennt, und findet die Drehung (0/90/180/270°) selbst; ergeben mehrere Drehungen gültige Zahlen (z. B. 52 und auf dem Kopf 25), fragt FloraSpec nach. Dann speichern („Hygrometer ablesen“ ist durchs Markieren schon angehakt).

- Abgelesen wird nur bei Licht, höchstens alle 25 Minuten, Quelle „Anzeige (Kamera)“. Unmögliche Werte werden verworfen, große Sprünge (über 8 °C oder 25 %) erst übernommen, wenn das nächste Foto sie bestätigt. Ist die Anzeige nicht mehr lesbar (verdeckt, verschoben, Kamera umgehängt), sagt es die Klima-Seite.
- Gut lesbar: Display zur Kamera, keine Spiegelung, Ziffern mindestens etwa 30 Pixel hoch. Sehr kleine Nachkommastellen mancher Geräte sind im Kamerabild meist nicht lesbar – dann wird ganzzahlig abgelesen.
- Alles mit Pillow, ohne zusätzliche Programme – läuft auch unter Windows und auf dem Raspberry Pi.

### Ausreißer: erst nachmessen, dann glauben

Springt die Blattfläche plötzlich (ab der eingestellten Sprung-Grenze, sonst ab 25 %) oder fällt ein automatischer Klimawert (Sensor an der Kamera, abgelesene Anzeige) aus dem Rahmen (mehr als 5 °C oder 15 % rLF), glaubt FloraSpec dem Wert nicht sofort. 10 Minuten später macht es ein Kontrollfoto bzw. eine Kontrollmessung und vergleicht vorher, verdächtig und nachher:

- **Kontrolle sieht aus wie vorher**: Der Wert war ein Ausreißer, zum Beispiel eine Hand im Bild, ein Blatt vor der Linse oder ein Lesefehler. FloraSpec vermerkt ihn mit Zeitstempel in der Karte **🧐 Ausreißer** auf der Übersicht und im Protokoll. In Tageswerte, Diagramme und Warnungen geht er nicht ein. Ein Foto lässt sich trotzdem jederzeit wieder werten.
- **Kontrolle bestätigt den Sprung**: Der Wert ist echt. Erst jetzt kommen Sprung-, Kälte- oder Hitzewarnung, damit nicht jeder Ausreißer einen Telegram-Alarm auslöst.

### Kamera-Verbund (Notfall ohne FloraSpec)

Unter **⚙ Einstellungen › 🔌 Geräte & Netzwerk › 🔗 Kamera-Verbund** wählst du eine Kamera mit SD-Karte als **Server-Kamera**. Meldet sich FloraSpec länger nicht (PC aus, FloraSpec beendet …), fotografieren die Kameras wie bisher selbst weiter. Im Verbund schicken sie ihre Fotos aber über WLAN an die Server-Kamera und holen sich dort auch die Uhrzeit, falls sie ohne FloraSpec neu gestartet sind. Die Verbindung ist verschlüsselt (HTTPS), und beide Seiten weisen sich mit einem eigenen Verbund-Schlüssel aus, den FloraSpec erzeugt (HMAC mit Einmal-Zahl je Foto, der Schlüssel selbst geht nie über die Leitung). Ein falscher „Server“ bekommt so keine Fotos untergeschoben, kann keine Uhrzeit vorgeben und keinen Empfang vortäuschen. Im Zweifel behält die Kamera das Foto. *Auf zwei echten Kameras getestet.* Ist die Server-Kamera nicht erreichbar, speichert jede Kamera selbst (Notfallmodus wie ohne Verbund). Läuft FloraSpec wieder, holt es alles bei der Server-Kamera ab und ordnet jedes Foto der Kamera zu, die es gemacht hat. Voraussetzung ist die Kamera-Firmware **floraspec-8** (Update per WLAN unter ⚙ Einstellungen › Kamera › Firmware).

Warum WLAN und nicht Bluetooth: Fotos sind 200 KB bis 1 MB groß, dafür ist Bluetooth zu langsam. Tiefschlaf gibt es nicht, weil die Kameras am Netzteil hängen und jederzeit erreichbar sein müssen.

### Selbstständiger Verbund (ab Firmware floraspec-11)

Mit dem Haken **Selbstständiger Verbund** brauchen die Kameras FloraSpec nicht mehr – die Grundlage für die FloraSpec-App, bei der das Handy nur ab und zu vorbeischaut:

- **Uhrzeit aus dem Netz:** Jede Kamera stellt ihre Uhr selbst per NTP (erst beim Router, z. B. `fritz.box`, sonst `pool.ntp.org`).
- **Jede Kamera fotografiert selbst** nach ihrem Plan und schickt **jedes Foto sofort an die Server-Kamera**. Ist die Server-Kamera weg, legt sie es in ihren eigenen Speicher und **liefert nach**, sobald der Server wieder da ist (auch nach einem Neustart). Kameras ohne SD-Karte puffern im internen Speicher (8 MB, etwa 25–50 Fotos).
- **Pläne auf der Server-Kamera:** FloraSpec legt den Aufnahmeplan jeder Kamera (Intervall, Auflösung, Dunkelzeit …) auf der SD-Karte der Server-Kamera ab. Die Kameras holen ihn dort alle 10 Minuten ab – das ist zugleich ihr Lebenszeichen. So kann später auch die App die Einstellungen ändern, ohne dass der PC läuft.
- **FloraSpec holt nur ab und löscht nicht:** Die SD-Karte der Server-Kamera ist ein rollendes Archiv (für FloraSpec und die App). Wird sie fast voll, löscht die Server-Kamera selbst die ältesten Fotos. Frische Fotos wertet FloraSpec wie eigene aus (mit Warnungen), nachgelieferte als Nachtrag. Erreicht eine Kamera den Server über eine Stunde nicht, holt FloraSpec ihre Fotos direkt bei ihr ab (sie bleiben dort und gehen später trotzdem noch an den Server).
- **Sensoren als Mitglieder:** Sensor-ESPs (ohne Kamera) schicken ihre Messwerte mit dem Verbund-Schlüssel an die Server-Kamera (`POST /verbund/messwert`, z. B. `temp=21.5&rlf=55`). Sie stehen in der Mitgliederliste mit „zuletzt gemeldet“ und den letzten Werten. *Bisher nur mit simuliertem Sensor getestet – die Firmware für Sensor-ESPs kommt mit den Sensoren.*
- **Warnungen direkt von der Server-Kamera** (Standard aus): meldet sich eine Kamera oder ein Sensor nicht mehr, ist die SD-Karte fast voll oder fällt ein Messwert aus dem Rahmen, schickt die Server-Kamera selbst eine Nachricht – per Telegram (der Bot von FloraSpec an den Chat des Chefs) und/oder **ntfy**. Bot-Token und ntfy-Adresse liegen im internen Speicher der Kamera, nicht auf der herausnehmbaren SD-Karte. **Speichern und Probe-Nachricht schicken** testet den Weg.
- **Handys (App) an der Server-Kamera:** Jedes Handy koppelt sich mit einem eigenen Geräte-Schlüssel (auf der SD-Karte steht nur ein Hash). Freigeben: hier in FloraSpec, in der App durch den Chef oder mit einem **kurzen Druck auf den BOOT-Taster** der Server-Kamera, während ihre LED grün blinkt (3 Minuten). Beide Seiten zeigen denselben 4-stelligen Code. Das erste per Taster freigegebene Handy wird Chef. Die Rollen (Name + Rechte) überträgt FloraSpec automatisch auf die Server-Kamera; ein Handy darf dort nur, was seine Rolle darf (z. B. nur Fotos ansehen). FloraSpec selbst benutzt weiter das Kamera-Passwort.

Kameras mit älterer Firmware arbeiten im Verbund weiter wie oben (Notfall-Fotos). *Auf zwei echten Kameras getestet (Fotos, Nachliefern, Pläne, Konten und Rechte, simulierter Sensor).*

### Gelbtafel-Tracker (Schädlinge zählen)

Unter **🔎 Tracker einrichten** einen Rahmen großzügig um die ganze Gelbtafel ziehen und die Maße der Tafel eintragen. FloraSpec sucht die Tafel bei jedem Foto innerhalb dieses Rahmens neu – sie darf also im Luftzug der Lüftung pendeln – und vergleicht jeden Punkt mit seiner Umgebung, so dass Lichtflecken und eine leicht unscharfe Kamera kaum stören. Ragt die Tafel oben oder unten aus dem Bild, dient die kurze Seite als Maßstab. FloraSpec zählt die Tiere darauf und ordnet sie grob nach Größe ein: winzig (Thripse?), klein (Trauermücken, Blattläuse?), mittel, groß und hell (Weiße Fliege?). Gedruckte Gitterlinien und der Tafelrand werden ignoriert. Das ist eine grobe Zählung ohne KI, Arten sind nur Anhaltspunkte.

- Ca. **10 Fotos am Tag** (einstellbar). Fotos ohne neue Tiere werden wieder gelöscht, sobald das nächste kommt. Das erste Foto des Tages und das neueste bleiben immer.
- **Befall** (ab 3 neuen Tieren seit dem letzten „gesehen“, einstellbar): Hinweis in der App, **nicht per Telegram**. Ab dann macht FloraSpec alle 30 Minuten ein Foto, bis du **Gesehen, kümmere mich** (ab dann zählen nur neue Tiere) oder **Ignorieren** (24 Std. keine neue Warnung) drückst.
- Neue oder gereinigte Tafel (deutlich weniger Tiere): FloraSpec zählt von da an neu.
- Gilt für **Trackercams** (eigener Foto-Plan, siehe oben). **Growcams** zählen eine markierte Gelbtafel bei jedem Foto mit, zeigen die Zahl als Kachel in der Übersicht und geben bei deutlich mehr Tieren einen Hinweis in der App; ihr Foto-Plan ändert sich nicht.
- **Speicher:** Freecams und Tracker haben jetzt auch den Reiter 💾 Kameraspeicher. Im **Notfall** (FloraSpec nicht erreichbar) fotografiert die Kamera selbst weiter, und FloraSpec holt die Fotos später ab. Mit **immer selbst auf SD** fotografiert die Kamera immer selbst.
- **KI später:** Ist die Umgebungsvariable `FLORASPEC_KI_URL` gesetzt, schickt FloraSpec jedes Tracker-Foto dorthin (`POST`, `image/jpeg`) und übernimmt die Antwort `{"tiere": [{"x": 0–1, "y": 0–1, "art": "…", "mm": 2.5, "sicher": 0.9}]}` statt der eigenen Zählung. Ist die Adresse nicht erreichbar, zählt FloraSpec wieder selbst.

### Substrat feucht oder trocken

Unter **🔎 Tracker einrichten** markierst du im Foto ein Stück freie Erde (Werkzeug 🟫 Erde). Eingemessen wird danach auf der Seite **🌱 Durchgang → 🟫 Substrat**, die erst erscheint, wenn die Bodenfeuchte eingeschaltet ist. Ab dann misst FloraSpec bei jedem hellen Foto, wie dunkel die Oberfläche ist. Nasse Erde ist dunkler, und als Bezug dienen die hellsten Stellen im Bild (Perlite, Topfrand, Etiketten), damit Lampe und Belichtung nicht stören. Zum Einordnen misst du ein: direkt nach dem Gießen **ist gerade feucht** drücken, kurz vor dem nächsten Gießen **ist gerade trocken**. Mehrmals drücken macht es genauer. Danach zeigt die Übersicht eine Kachel **feucht / mittel / trocken** mit Prozentwert, und die Substrat-Seite zeigt den Verlauf der letzten 3 Tage. Auf Wunsch kommt ein Hinweis in der App (nicht per Telegram), wenn die Oberfläche trocken wird. Das gilt nur für die oberste Schicht, tiefer kann die Erde noch feucht sein.

### Kamera aus Versehen bewegt?

Wird die Kamera angestoßen, stimmt der Maßstab nicht mehr. Ohne Gegenmaßnahme springt dann die Blattfläche und es kommen Fehlalarme. FloraSpec vergleicht darum jedes helle Foto mit dem Foto davor. Dabei zählen nur die Kanten im Hintergrund wie Topfrand, Zeltwand, Hygrometer oder eine Marke auf der Erde. Alles Grüne wird ausgeblendet, weil die Pflanze ja wächst. Langsame Änderungen über den Tag fallen so nicht auf, plötzliche Sprünge schon.

Sieht ein Foto plötzlich anders aus, macht FloraSpec nach 10 Minuten ein Kontrollfoto. Bis dahin gibt es keinen Sprung-Alarm.

- **Kontrollfoto passt wieder**: Es war nur kurz etwas im Bild, FloraSpec macht nichts.
- **Kontrollfoto bleibt verändert**: Die Kamera wurde verschoben, näher oder weiter weg gehängt, oder im Zelt wurde etwas umgestellt. FloraSpec beginnt dann automatisch eine neue Kamera-Position wie beim Umhängen und misst den Maßstab neu ein. Die Markierungen der Pflanzen verschiebt FloraSpec mit, und die Kurve läuft ohne Sprung weiter. Dazu kommt ein Hinweis **Kamera bewegt?** in der App, aber nicht per Telegram.

Am zuverlässigsten klappt das, wenn neben der Pflanze etwas Festes im Bild ist. Im Zweifel hilft eine kleine bunte Marke (ein Stück Plastik), die auf der Erde liegt. Abschalten lässt sich die Prüfung unter **Einstellungen → Durchgang → Messung**.

### Rauch und Flammen

> [!CAUTION]
> **Kein Ersatz für einen Rauchmelder.** Ein echter Rauchmelder (gern vernetzt) im Raum – bei Lampen und Technik direkt daneben – bleibt Pflicht – die Kamera ist nur ein Zusatz.

**⚙ Einstellungen › ⚠ Warnungen & Nachrichten › 🔥 Rauch & Flammen** einschalten. Dann holt FloraSpec alle 2 Minuten ein kleines Bild in der Livebild-Auflösung (ohne die Auflösung umzuschalten) und vergleicht es mit den letzten unauffälligen Bildern:

- **Flammen:** neue, sehr helle, rot-orange-gelbe Flecken, die vorher nicht da waren – auch bei ausgeschaltetem Licht. Sehr kleine Flammen (unter etwa 15×25 Pixel im Livebild) übersieht die Prüfung.
- **Rauch:** das Bild wird plötzlich dunstig – Kanten und Farben verschwinden bei ähnlicher Helligkeit. Im Dunkeln nicht erkennbar.
- **Gegen Fehlalarme:** jeder Verdacht wird nach 4 Sekunden mit einem zweiten Bild geprüft, Rauch zusätzlich bei der nächsten Prüfung. Licht an/aus, heller werdendes Licht, eine Hand im Bild oder ein unscharfes Bild lösen keinen Alarm aus. Bei anhaltendem Verdacht höchstens alle 30 Minuten eine neue Meldung.
- **Meldung:** oben auf der Seite, als Desktop-Benachrichtigung (auch wenn diese sonst aus ist) und per Telegram mit Foto an **alle** verbundenen Konten – unabhängig davon, welche Nachrichten sie sonst bekommen. Das Foto bleibt in `daten/kameras/<id>/brand/`.
- **Aus heißt aus:** Ist die Prüfung ausgeschaltet (oder die Kamera wird gerade umgehängt), holt FloraSpec dafür keine Bilder.

### Eigene Kamera-Firmware mit Klimawerten

Werte von Hand trägst du unter **🌡 Klima** ein, Sensoren an der FloraSpec-Kamera werden von selbst erkannt ([Sensoren an der Kamera](#sensoren-an-der-kamera)). Nutzt du eine eigene Firmware, muss sie Temperatur und Luftfeuchte nur in `/status` mitschicken:

```json
{"temperatur": 24.5, "luftfeuchte": 58.0}
```

(auch `temperature`/`humidity` werden erkannt). FloraSpec prüft die Werte auf Plausibilität (−20…60 °C, 1…100 %) und trägt sie mit Quelle „Sensor (Kamera)“ ein.

### Kalender und Aufgaben

**📅 Kalender** im Menü 🏠 (für alle Konten). Wer das Recht „Kalender-Aufträge“ hat, vergibt **Aufträge** an bestimmte Personen („Jörg, 16:00 gießen“), die Person **bestätigt oder lehnt ab** – auf der Seite oder per Knopf direkt in Telegram. Lehnt jemand ab, erfährt es der Admin. **Offene Einträge** („Ernte Samstag 10:00“, optional mit begrenzten Plätzen) sind für alle, die Zeit haben: einfach eintragen. Termine lassen sich täglich oder wöchentlich wiederholen (auf Wunsch bis zu einem Datum) und einer Kamera bzw. einem Durchgang zuordnen.

**Erinnerungen:** Wer zugesagt hat oder eingetragen ist, wählt 15, 30 und/oder 60 Minuten vorher eine Erinnerung per Telegram. Die nächsten Termine stehen auch auf der Übersicht.

**Sicher von unterwegs bestätigen:** FloraSpec holt die Antworten selbst bei Telegram ab – es braucht keinen offenen Port und bleibt aus dem Internet unerreichbar. Jeder Knopf ist an Termin, Aktion und Chat gebunden und mit einem geheimen Schlüssel signiert (HMAC); FloraSpec nimmt ihn nur aus dem privaten Chat des verbundenen Kontos an.

### Profilbild und Aufgabe

Unter **👤 Konto → Profil** kann jede Person ein **Profilbild** hochladen (wird quadratisch zugeschnitten, verkleinert und ohne Metadaten gespeichert, sichtbar nur für angemeldete Konten) und eine **Aufgabe** eintragen, z. B. „Gießdienst Raum 2“. Admins können die Aufgabe auch für andere setzen. Bild und Aufgabe erscheinen in der Kontenliste und im Kalender.

### Übersicht anpassen

Auf der Übersicht einer Kamera **✏️ Anpassen** drücken: Blöcke (Fotos, Diagramme, Tagebuch, Klima, Termine …), Kacheln und Infos lassen sich **verschieben** (ziehen oder ↑/↓) und mit **👁 ausblenden**. **Speichern** merkt die Anordnung für dein Konto (für alle Kameras), **Standard** stellt sie zurück.

### Workspaces: mehrere Plätze gleichzeitig – auch ohne Kamera

Ein **Workspace** ist ein Ort, an dem etwas wächst: ein Zelt, ein Beet, ein Balkon. Licht, Standort, Pflanzen, Messwerte und der laufende Durchgang gehören zum Workspace; Kameras und Sensoren werden ihm zugeordnet. So laufen mehrere Räume, Zelte oder Beete nebeneinander (z. B. im Verein oder für Tomaten, Kräuter und Chili).

- **Mehrere Kameras im selben Zelt:** **Kamera hierher holen** – sie teilen sich dann Licht, Standort und Durchgang, behalten aber ihre eigenen Pflanzen und Fotos.
- **Ganz ohne Kamera:** **Workspace anlegen**, Pflanzen eintragen, Durchgang starten. Tagebuch, Klima und Kalender funktionieren sofort, eine Kamera kann später dazukommen.
- **Mehrere Sensoren messen dasselbe?** Mit **Als Hauptwert nehmen** wählst du, welcher Wert auf der Übersicht steht.
- **Nach dem Update auf 1.12** fragt FloraSpec einmal, welche Kameras zusammengehören. Nichts geht verloren, und du kannst es später ändern.

### Demo vor der ersten Anmeldung

Solange noch kein Konto eingerichtet ist, zeigt die Anmeldeseite **✨ Demo ansehen**: eine Bildergalerie von FloraSpec mit Beispieldaten. Die Bilder liegen in `marke/demo/` und entstehen mit `python3 werkzeuge/demo_bilder.py` – nach spürbaren Änderungen am Aussehen neu aufnehmen. Ist noch keine Kamera eingerichtet, zeigt die Übersicht eine **Democam** („Hier könnte deine eigene Kamera hängen“), ein Klick führt zum Einbinden der ersten Kamera.

### FAQ und Anleitungen

Im Menü **❔ Hilfe**: **❓ FAQ** (Einstellungen und was sie bedeuten, ESP32 und Module, Kameras, Scharfstellen, Pins, Anschlussarten, Dupont-Kabel, Sensoren anbringen) und **📘 Anleitungen** (Pinbelegung finden, Temperatur/Luftfeuchte per I²C, DS18B20, Bodenfeuchte, DHT22 – Schritt für Schritt).

### Neu messen nach einem Update

Ändert ein Update die Messung oder Erkennung, misst FloraSpec die Fotos des laufenden Durchgangs danach **von selbst neu** (im Hintergrund, mit Fortschritt auf der Übersicht). Von Hand geht das jederzeit unter **Einstellungen → 🌱 Durchgang → Erkennung → Alle Fotos neu messen**.

### Einstellungen

Alle Einstellungen gibt es auf der Webseite. Sie werden in `config.json` gespeichert (entsteht beim ersten Start, gehört nicht zum Repository). Sie gelten je Kamera, außer `web_adresse`, `web_port`, `sprache`, `telegram`, `speicher`, `zugang` und `profil`.

| Einstellung | Standard | Bedeutung |
|---|---|---|
| `name` | `Kamera 1` | Name der Kamera bzw. des Platzes |
| `phase` | leer | aktuelle Phase im Pflanzenprofil, z. B. Tomate: `keimung`, `jungpflanze`, `wachstum`, `bluete`, `reife` (Richtwerte für Klima) |
| `klima_vergleich` | `true` | Klimawerte mit den Richtwerten der Phase vergleichen (nachts mit den Nachtwerten) |
| `klima_warnen` | `true` | Kälte-/Hitzewarnung nach den Grenzen des Pflanzenprofils |
| `blatt_abweichung` | `2.0` | VPD: Blatt so viel °C kühler als die Luft |
| `anzeige_an`, `anzeige_temp`, `anzeige_rlf`, `anzeige_drehung`, `anzeige_fuer` | aus | Hygrometer-Anzeige im Bild ablesen: an/aus, Rechtecke (Anteil des Bildes), Drehung, für wen |
| `gelbtafel_an`, `gelbtafel_bereich` | aus | Gelbtafel zählen: an/aus, Rahmen (Anteil des Bildes). Fehlt `gelbtafel_an`, zählen alte Trackercams auf dem ganzen Bild |
| `tracker_laenge_mm`, `tracker_breite_mm`, `tracker_schwelle` | `250`, `100`, `3` | Maße der Gelbtafel, Befall ab so vielen neuen Tieren |
| `substrat_an`, `substrat_rechteck` | aus | Bodenfeuchte: an/aus, Erdbereich |
| `tracker`, `tracker_fotos_tag` | `false`, `10` | Freecam als Trackercam, Fotos pro Tag |
| `brand_an` | `false` | Rauch- und Flammenverdacht alle 2 Minuten prüfen |
| `fokus_modus` | `"aus"` | Kameras mit Fokusmotor: `"aus"`, `"auto"` (täglich scharfstellen) oder `"manuell"` |
| `fokus_wert` | `400` | Linsenposition 0–1023 (bei `auto` von FloraSpec gesetzt) |
| `kamera_url` | `https://floraspec-cam1.local` | Adresse der Kamera (`http://` nur für alte Firmware, unverschlüsselt) |
| `kamera_passwort` | leer | Kamera-Passwort (trägt FloraSpec beim Einbinden per USB ein, verschlüsselt) |
| `kamera_zertifikat` | leer | Fingerabdruck des Kamera-Zertifikats, beim ersten Kontakt gemerkt |
| `belichtung` | `auto` | `auto` oder `manuell` |
| `helligkeit_korrektur` | `0` | Bei Automatik: dunkler (−) bis heller (+), Bereich je nach Sensor |
| `belichtungszeit`, `verstaerkung` | `300`, `0` | Bei manueller Belichtung (Bereich je nach Sensor) |
| `bild_…` | Startwerte der Kamera | Bildregler: `bild_helligkeit`, `bild_kontrast`, `bild_saettigung`, `bild_schaerfe`, `bild_entrauschen`, `bild_qualitaet`, `bild_nachtmodus`, `bild_verstaerkung_max`, `bild_weissabgleich`, `bild_wb_verstaerkung`, `bild_wb_modus`, `bild_effekt`, `bild_spiegeln`, `bild_kopfueber`, `bild_linse`, `bild_gamma`, `bild_bpc`, `bild_wpc`, `bild_dcw` |
| `pflanzen` | eine | Namen der 1–16 Pflanzen dieses Durchgangs, je Pflanze `art` (Pflanzenart, Freitext; leer = keine Angabe – Einträge aus Versionen bis 1.6 ohne `art` gelten als `Cannabis`), `typ` (`photo`, `auto` oder leer – nur bei Cannabis), `sorte` (Freitext), `herkunft`: `samen`, `steckling` oder leer, und `keimung` (Saatdatum `JJJJ-MM-TT`, nur bei Samen) (Anzahl nur mit neuem Durchgang änderbar) |
| `grow_name` | leer | Name des laufenden Durchgangs (wird beim Abschließen zum Ordnernamen) |
| `intervall_minuten` | `30` | Minuten zwischen zwei Fotos |
| `archiv_ordner` | `<Bilder>/FloraSpec/<Name>` | Ordner für die Tagesfotos (je Kamera ein eigener) |
| `archiv_uhrzeit` | `12:00` | Das Foto, das dieser Uhrzeit am nächsten liegt, wird behalten |
| `standort` | `innen` | `innen`, `gewaechshaus` oder `aussen` (draußen: Klimavergleich beim Umstellen aus) |
| `licht_art` | `kunstlicht` | `kunstlicht`, `tageslicht` (kein Lichtplan, keine Lichtwarnungen) oder `beides` (Lichtplan freiwillig) |
| `lampe` | leer | Verwendete Lampe, Freitext (nur zur Info) |
| `ort` | leer | Name des Orts zu den Koordinaten (nur Anzeige; die Ortssuche fragt einmalig bei OpenStreetMap) |
| `koordinaten` | leer | Nur bei Tageslicht: `Breite, Länge` (z. B. `52.5, 13.4`) – Fotos nur zwischen Sonnenauf- und -untergang, lokal berechnet |
| `licht_an`, `licht_stunden` | – | Lichtplan: Licht an um HH:MM, so viele Stunden an (6–24, 24 = Dauerlicht). `licht_aus` wird daraus berechnet |
| `licht_ueberwachen` | `true` | Lichtkontrolle 10 Min. nach dem Einschalten, Warnung bei Licht aus in der Lichtphase |
| `gelb_warnung_prozent` | `10` | Warnung, wenn so viel % der Blattfläche gelb sind (Median der letzten 3 Fotos; 0 = keine) |
| `sprung_warnung_prozent` | `25` | Warnung, wenn die Blattfläche gegenüber den Fotos der letzten 3 Std. so stark springt (0 = keine) |
| `kamera_warnung_minuten` | `60` | Warnung, wenn die Kamera so viele Minuten nicht antwortet |
| `benachrichtigen` | `true` | Warnungen auch als Desktop-Benachrichtigung (Linux) |
| `arbeitsfotos_tage` | `0` | Arbeitsfotos nach so vielen Tagen löschen (1–90, 0 = nie) |
| `tagesfotos_tage` | `0` | Tagesfotos nach so vielen Tagen löschen (1–90, 0 = nie) |
| `gruen_schwelle` | `0.06` | Grün-Schwelle (Excess-Green-Index) |
| `min_helligkeit` | `40` | Dunklere Fotos (0–255) gelten als „Licht aus“ und werden nicht gemessen |
| `roi` | `[0, 0, 1, 1]` | Messbereich x1, y1, x2, y2 als Anteil des Bildes |
| `nur_groesste_pflanze` | `true` | Eine Pflanze ohne Markierung: nur die größte zusammenhängende grüne Fläche messen |
| `gelb_ausblenden` | `true` | Gelbes (Gelbtafeln, Etiketten) nicht mitzählen: Grün muss Rot um 10 % übertreffen. Stark vergilbte Blätter zählen dann auch weniger |
| `datumsformat` | `iso` | Datumsformat im Ordnernamen eines abgeschlossenen Durchgangs: `iso` = 2026-12-03, `de` = 03.12.2026 |
| `foto_aufloesung` | `15` | *framesize* der Kamera für die Fotos. 15 = UXGA 1600×1200 beim aktuellen esp32-camera-Treiber; ältere Treiber zählen anders. Nur in `config.json` |
| `web_adresse` | `127.0.0.1` | `0.0.0.0` macht die Seite für andere Geräte im Netzwerk erreichbar (mit Anmeldung). Schalter unter ⚙ Einstellungen › Konten & Zugang › Zugriff im WLAN |
| `web_port` | `8090` | Port der Webseite. Nur in `config.json` |
| `sprache` | nach Systemsprache | `de`, `en` oder ein eigenes Sprachpaket (Auswahl im Konto-Menü oder unter ⚙ Einstellungen › Aussehen) |
| `telegram` | aus | Bot-Token, Bot-Name und an/aus für Warnungen aufs Handy (für alle Kameras); die Chats und wer was bekommt stehen bei den Konten |
| `konten` | – | Konten (Rolle, verschlüsselter Benutzername, Passwort-Hash). Verwalten auf der Seite 👤 Konto oder mit `--zugang-zuruecksetzen` |
| `speicher` | an, 2 GB, an | Speicherwarnung für alle Kameras: `warnen` (knapp), `grenze_gb`, `voll_warnen` (unter 200 MB) |

### Dateien

Die Pfade gelten ab dem FloraSpec-Ordner. Mit dem Windows-Installer liegen `config.json` und `daten/` stattdessen in `%LOCALAPPDATA%\FloraSpec` (Startmenü → *FloraSpec-Datenordner*).

| Pfad | Inhalt |
|---|---|
| `daten/kameras/<id>/messungen.csv` | Eine Zeile pro Foto: Zeit, Datei, Blattfläche aller Pflanzen in %, Helligkeit, gemessen ja/nein, Gelbanteil in %, Blattfläche je Pflanze (`pflanze1_prozent` …, leer = zusammengewachsen) und welche Pflanzen zusammengewachsen sind (`verbunden`, z. B. `1+2`) |
| `daten/kameras/<id>/fotos/` | Arbeitsfotos (800×600) zum Messen und Neu-Messen |
| `daten/kameras/<id>/erreichbar.json`, `kamera_laufzeit.json` | Erreichbarkeit der Kamera und zuletzt gesehene Laufzeit (für Warnung und Neustart-Erkennung) |
| `daten/kameras/<id>/ausgeschlossen.json` | Fotos, die nicht gewertet werden |
| `daten/kameras/<id>/kamera.json` | Markierungen der Pflanzen und Zeitpunkte, an denen die Kamera umgehängt wurde (mit Notiz und neuen Markierungen) |
| `daten/kameras/<id>/grows/<Name>/` | Abgeschlossene Durchgänge: deren `messungen.csv`, `fotos/`, `kamera.json`, `warnungen.json`, Tagebuch und Einstellungen (`grow.json`) |
| `daten/kameras/<id>/tagebuch.json`, `tagebuch/` | Tagebuch des laufenden Durchgangs und die Fotos dazu (abgeschlossene Durchgänge: in deren Ordner) |
| `daten/kameras/<id>/warnungen.json` | Alle Warnungen, offene und gesehene |
| `daten/kameras/<id>/floraspec.log` | Dauerhaftes Protokoll: jedes Foto mit Blattfläche, übersprungene dunkle Fotos, Fehler, geänderte Einstellungen |
| `daten/kameras/<id>/klima.json` | Temperatur, Luftfeuchte (von Hand oder Sensor) des laufenden Durchgangs; wandert beim Abschließen mit ins Archiv |
| `daten/aenderungen.jsonl` | Änderungsprotokoll der Einstellungen (ab 3 MB nach `aenderungen.1.jsonl`) |
| `daten/kameras/<id>/anzeige.json` | Letztes Ablesen der Hygrometer-Anzeige (für die Statuszeile) |
| `daten/kameras/<id>/brand/` | Fotos von Rauch-/Flammenverdacht (werden nie automatisch gelöscht) |
| `daten/sitzungen.json` | Angemeldete Geräte (nur Hashes der Anmelde-Tokens) |
| `daten/tls/` | FloraSpecs Zertifizierungsstelle (`ca.pem`, `ca-schluessel.pem`) sowie Zertifikat und Schlüssel für HTTPS |
| `firmware/bin/` | Fertige Kamera-Firmware (ohne Geheimnisse), die FloraSpec beim Einbinden aufspielt |
| `daten/geheim.key` | Schlüssel, mit dem Kamera-Passwörter und Telegram-Token in `config.json` verschlüsselt sind |
| `sicherungen/` | Sicherungen vor Updates (ZIP, nur wenn beim Update angehakt; werden nie automatisch gelöscht) |
| `update/` | vom Update-Knopf heruntergeladener Windows-Installer (wird beim nächsten Start entfernt) |
| `daten/kameras/<id>/kamera_info.json` | Was für eine Kamera zuletzt geantwortet hat (Name, Sensor, Chip, WLAN, Firmware) |
| `daten/kameras/<id>/fokus.json` | Letzter Autofokus (Zeit, Linsenposition, Schärfe) |
| `daten/speicher.json` | Letzte Stufe der Speicherwarnung (ok, knapp, voll) |
| `daten/kameras/<id>/status.json` | Welches Tagesfoto für welchen Tag archiviert wurde |
| `daten/kameras/<id>/pause.json` | Gibt es nur, solange die Kamera umgehängt, getauscht oder eingerichtet wird (Aufnahme pausiert) |
| `daten/hintergrund/` | Eigenes Hintergrundbild (falls in den Einstellungen gewählt) |
| `….kaputt` | Beschädigte Zustandsdatei, die FloraSpec beiseitegelegt hat (z. B. nach einem Stromausfall). Kann gelöscht werden |
| `sprachen/<code>.json` | Sprachpakete (alle Texte der Oberfläche, Warnungen und Telegram) |
| dein Ordner für die Tagesfotos | `JJJJ-MM-TT.jpg`, ein Foto pro Tag in voller Auflösung |

## So wird gemessen

1. Jedes Pixel wird mit dem **Excess-Green-Index** `(2G − R − B) / (R + G + B)` geprüft. Liegt der Wert über der Schwelle, zählt es als Pflanze. Dieser Farbindex ist eine Standardmethode in der Pflanzenvermessung und recht unempfindlich gegen Helligkeitsschwankungen.
2. Benachbarte grüne Pixel werden zu Flächen zusammengefasst. Zu jeder markierten Pflanze gehört die Fläche unter ihrer Markierung (oder die nächstgelegene). Andere Flächen (Nachbarpflanzen, Störpixel) zählen nicht. Ohne Markierung bei einer Pflanze: die größte Fläche. Liegen zwei Markierungen auf derselben Fläche, sind die Pflanzen zusammengewachsen.
3. Die Blattfläche ist der Anteil der Pflanzenpixel am Bild (bzw. am Messbereich).
4. Pro Tag zählt der **Median** aller Fotos bei eingeschaltetem Licht. Einzelne schlechte Fotos und Blattbewegungen im Tagesverlauf fallen so kaum ins Gewicht.
5. **Wachstum pro Tag** = Median heute ÷ Median am Vortag − 1. Fehlen Tage, wird die durchschnittliche Tagesrate über die Lücke angezeigt. Für den laufenden Tag wird der bisherige Tag mit dem Vortag bis zur gleichen Uhrzeit verglichen.

Die Blattfläche von oben hängt gut mit der Pflanzenmasse zusammen, besonders bei jungen Pflanzen. Zu beachten:

- Wächst die Pflanze auf die Kamera zu, wirkt sie etwas größer, als sie ist. Die Zahlen zeigen den Trend, nicht die exakte Masse.
- Ist die Pflanze breiter als das Bild, steigt der Wert nicht mehr. Dann die Kamera höher hängen und **📷 Kamera umhängen** nutzen.
- Blätter, die sich überdecken, zählen nur einmal.
- Leichte Bewegung durch einen Ventilator stört kaum: In einem Test mit 15 Fotos im Abstand von 1,5 s bewegten sich die Blattränder sichtbar, die gemessene Fläche schwankte aber nur um 0,1 % (Standardabweichung). Größer ist der Effekt, wenn Blätter sich im Tagesverlauf heben und senken. Deshalb zählt der Median aller Fotos eines Tages, und für den laufenden Tag wird mit dem Vortag bis zur gleichen Uhrzeit verglichen.
- Nach Änderungen an Messbereich oder Schwelle **Alle Fotos neu messen** drücken, sonst passen alte und neue Werte nicht zusammen.

## Programmaufbau

`floraspec.py` ist nur noch die Startdatei. Das Programm steckt in drei Ordnern (Übersicht: [`bausteine/README.md`](../bausteine/README.md)):

- **`floraspec_kern/`**: eigenständiges Python-Paket mit der reinen Bildauswertung (Blattfläche, Gelbanteil, Tracker, Bewegung, Schärfe, Hygrometer ablesen, Substrat, Rauch/Flammen, VPD, Sonnenzeiten). Ohne Webserver, Dateien oder Einstellungen, nur Pillow. Es soll später auch in einer Android-App laufen. Test: `python3 tests/kern_test.py`
- **`bausteine/`**: der Rest des Programms, je Thema eine Datei (Kamera, Messungen, Telegram, Konten, Klima, Webserver …). `floraspec.py` lädt sie in einen gemeinsamen Namensraum, als stünde alles in einer Datei.
- **`module/`**: alles, was man abschalten kann, je Modul ein Ordner: Kamera, Sensoren, Freecam, Tracker, Beschneiden, Rauch/Flammen, Steckdosen, Display, Smarthome, Telegram/ntfy, WLAN-Wächter, Verbund, Einbinden, Demo. Offizielle Module sind signiert; ist eines aus, gibt es seine Seiten nicht. Übersicht: [`module/README.md`](../module/README.md)
