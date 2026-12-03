# 🌱 Planty healthcare

**[🇬🇧 English version](README.md)**

Misst, wie schnell deine Pflanze wächst, mit einem günstigen **ESP32-Kameramodul**.
Planty macht alle 30 Minuten ein Foto von oben, misst die sichtbare Blattfläche und zeigt das **Wachstum pro Tag in %** auf einer kleinen Webseite. Pro Tag wird ein Foto in einem Ordner deiner Wahl aufgehoben. So entsteht über Wochen ein Zeitraffer deiner Pflanze.

## Funktionen

- **Mehrere Pflanzen**, je eine Kamera: Übersicht aller Pflanzen, und für jede Pflanze eigene Einstellungen, Messwerte, Grows, Protokoll und Tagesfoto-Ordner
- Automatische Fotos in festem Abstand (Standard alle 30 Min., jeweils zur vollen und halben Stunde)
- Erkennung der Blattfläche (grüne Pixel) mit Vorschau, was gemessen wird
- Wachstum pro Tag in %, durchschnittliches Wachstum pro Tag, Gesamtwachstum seit Beginn
- Diagramme: Blattfläche über die Zeit und Wachstum pro Tag
- Ein Tagesfoto (das nächste an einer Uhrzeit deiner Wahl, Standard 12:00) in voller Auflösung, gespeichert in deinem Ordner als `JJJJ-MM-TT.jpg`
- Fotos bei ausgeschaltetem Licht werden erkannt und übersprungen
- Warnung oben auf der Seite, wenn die Kamera länger nicht antwortet (Standard 60 Min.); Planty versucht es alle 5 Minuten weiter und macht von selbst weiter
- **Warnungen** oben auf der Seite, im Protokoll und als Desktop-Benachrichtigung (jeweils abschaltbar):
  - Blattfläche springt von Foto zu Foto um mehr als 25 % (Hand, Etikett oder Gelbtafel im Bild, Kamera verrutscht)
  - Einmessen nach dem Umhängen unsicher (Fotos passen nicht zusammen oder ungewöhnlicher Maßstab)
  - Mehr als 10 % der Pflanze sind gelb (Hinweis auf Mangel oder Stress; im Overlay orange markiert)
  - Licht länger als 12 Stunden aus
- **Schaltzeiten des Lichts** (optional): im Dunkeln keine Fotos, und 10 Minuten nach dem Einschalten eine Lichtkontrolle: Ist das Licht an, und ist es so hell und gleichmäßig verteilt wie am Vortag (z. B. eine von mehreren Lampen ausgefallen)?
- Ignoriert Nachbarpflanzen (gemessen wird nur die größte grüne Fläche), Messbereich einstellbar
- Alle gespeicherten Fotos nach geänderten Einstellungen neu messen
- **Dieses Foto nicht werten**: z. B. wenn eine Hand im Bild ist oder die Kamera nicht auf die Pflanze zeigt. Foto und Rohwert bleiben erhalten, fließen aber nicht in Kurve und Wachstum ein (rückgängig machbar)
- Messwerte als CSV (Download-Link auf der Seite) und ein dauerhaftes Protokoll
- Knopf **Kamera umhängen**: Hängst du die Kamera höher, weil die Pflanze wächst, misst Planty neu ein und die Wachstumskurve läuft ohne Sprung weiter. Jedes Umhängen wird im Protokoll vermerkt und im Diagramm mit 📷 markiert
- Knopf **Neuer Grow**: schließt den laufenden Grow ab und beginnt eine neue Messreihe. Es wird nichts gelöscht, der alte Grow bleibt in eigenen Ordnern erhalten
- Helles, dunkles oder automatisches Design (richtet sich nach der Systemeinstellung), wählbar oben rechts
- Keine Cloud, kein Konto, alles bleibt auf deinem Rechner

## Hardware-Voraussetzungen

| Teil | Hinweise |
|---|---|
| **ESP32-Kameramodul** mit WLAN | Getestet mit einem **ESP32-S3 CAM (N16R8, 16 MB Flash, 8 MB PSRAM) mit OV3660-Sensor**. Andere ESP32-CAM-Boards (z. B. AI-Thinker ESP32-CAM mit OV2640) sollten auch gehen. Für hohe Auflösungen wird PSRAM gebraucht. |
| **Firmware** | Die Planty-Firmware aus diesem Repository (empfohlen) oder das Beispiel *CameraWebServer* von Espressif. Planty nutzt die HTTP-Adressen `/capture`, `/status` und `/control`. Siehe unten. |
| **USB-Netzteil** für die Kamera | 5 V, mindestens 1 A empfohlen. Ein kurzes, dickes Kabel nehmen: Bei dünnen oder langen Kabeln kann die Spannung bei Fotos und WLAN-Spitzen einbrechen, dann hängt sich das ESP32 auf. |
| **Halterung** | Die Kamera muss **fest und gerade über der Pflanze** hängen. Verrutscht sie, springen die Messwerte. |
| **Rechner** im selben WLAN/Netzwerk | Auf ihm läuft Planty. Linux (getestet mit Linux Mint 22); das Python-Programm selbst läuft auch auf anderen Systemen, nur `install.sh` ist Linux-spezifisch. Ein Raspberry Pi geht auch. |
| *Empfohlen:* gleichmäßiges Licht | Eine Pflanzenlampe liefert viel ruhigere Messwerte als wechselndes Tageslicht. |

### Software

- Python 3.8 oder neuer
- Pillow: `sudo apt install python3-pil`
- Sonst nichts: kein OpenCV, kein numpy, kein Web-Framework.

### Kamera einrichten

**Empfohlen: die Planty-Firmware** in [`firmware/PlantyCam`](firmware/PlantyCam). Das ist das Beispiel *CameraWebServer* von Espressif mit ein paar Ergänzungen:

- fester Name im Netzwerk, die Kamera ist unter `http://esp32cam.local` erreichbar
- **Selbstheilung**: Ein Wachhund startet die Kamera neu, wenn sie hängt, und nach 60 s ohne WLAN startet sie ebenfalls neu (statt hängen zu bleiben, bis man sie absteckt)
- **Neustart-Diagnose**: `/status` meldet zusätzlich Laufzeit und Grund des letzten Neustarts. Planty schreibt jeden Neustart ins Protokoll, z. B. „Grund: Spannungseinbruch“ (Netzteil oder Kabel zu schwach)
- die LEDs lassen sich abschalten (`-DLEDS_AUS=1`)

1. `arduino-cli` (oder die Arduino IDE) mit dem Boardpaket **esp32** von Espressif installieren (getestet mit 4.0.0).
2. `firmware/PlantyCam/wlan_daten.beispiel.h` im selben Ordner nach `wlan_daten.h` kopieren und WLAN-Name und Passwort eintragen. Diese Datei wird von git ignoriert.
3. In `board_config.h` das Kameramodell wählen (für die ESP32-S3 CAM: `CAMERA_MODEL_ESP32S3_EYE`, ist schon eingestellt).
4. Die Kamera mit einem **Datenkabel** anschließen (reine Ladekabel gehen nicht) und aufspielen:
   ```bash
   cd firmware/PlantyCam
   arduino-cli compile --fqbn esp32:esp32:esp32s3:PSRAM=opi,FlashSize=16M,CDCOnBoot=cdc,PartitionScheme=huge_app --build-path build .
   arduino-cli upload  --fqbn esp32:esp32:esp32s3:PSRAM=opi,FlashSize=16M,CDCOnBoot=cdc,PartitionScheme=huge_app --build-path build -p /dev/ttyACM0 .
   ```
   Startet das Aufspielen nicht: **BOOT** gedrückt halten, **RST** drücken, BOOT loslassen und noch einmal versuchen. Anderer Name als `esp32cam`: beim `compile` `--build-property 'compiler.cpp.extra_flags=-DCAM_NAME="meinecam"'` anhängen.
5. `http://esp32cam.local` im Browser öffnen und prüfen, ob das Bild deine Pflanze zeigt.

Die Firmware basiert auf dem Beispiel von Espressif und steht unter der **Apache License 2.0** ([`firmware/LICENSE-APACHE-2.0.txt`](firmware/LICENSE-APACHE-2.0.txt)), nicht unter der Lizenz des restlichen Planty. Die Änderungen stehen oben in `PlantyCam.ino` und `app_httpd.cpp`.

**Alternative:** Das unveränderte Beispiel *CameraWebServer* von Espressif (*Datei → Beispiele → ESP32 → Camera → CameraWebServer*) geht auch. Dann nimmst du die IP-Adresse der Kamera, und Selbstheilung und Neustart-Diagnose fehlen.

## Installation

```bash
git clone https://github.com/artetremo-cell/planty-healthcare.git
cd planty-healthcare
./install.sh               # Desktop-Verknüpfung + Menüeintrag
./install.sh --autostart   # optional: zusätzlich nach jeder Anmeldung im Hintergrund laufen
```

Doppelklick auf **Planty healthcare** auf dem Schreibtisch: Planty startet (falls es noch nicht läuft) und öffnet **http://localhost:8090** im Browser.

Ohne Installer: `python3 planty.py`, dann http://localhost:8090 öffnen.

> Planty misst nur, solange es läuft. Ohne `--autostart` läuft es ab dem Doppelklick bis zum Abmelden oder Neustart.

## Bedienung

1. **Einstellungen** öffnen und mindestens die **Kamera-Adresse** und den **Ordner für die Tagesfotos** eintragen.
2. **Jetzt ein Foto machen** klicken und das rechte Bild prüfen: Die Pflanze sollte magenta eingefärbt sein, sonst nichts.
   - Zu wenig erkannt → *Grün-Schwelle* senken, z. B. 0.04
   - Erde oder Topf erkannt → erhöhen, z. B. 0.08
   - Eine andere Pflanze im Bild → *Messbereich* setzen (wird als gelber Rahmen angezeigt)
3. Laufen lassen. Ab dem zweiten Tag gibt es eine Wachstumszahl.

### Mehrere Pflanzen

Die Startseite zeigt alle Pflanzen. Unter **Pflanze hinzufügen** einen Namen und die Adresse ihrer Kamera eintragen, z. B. `http://esp32cam2.local` (mit der Planty-Firmware jeder Kamera einen eigenen Namen geben: `-DCAM_NAME="esp32cam2"`, siehe oben). Eine neue Pflanze startet pausiert: Kamera ausrichten, im Livebild prüfen und **Fertig – Kamera ausgerichtet** drücken. Erst dann wird gemessen, damit sie zwischendurch nicht den Schreibtisch misst.

Jede Pflanze hat ihre eigene Einstellungsseite (Name, Kamera, Tagesfoto-Ordner, …), eigene Grows und ein eigenes Protokoll. Die Daten von `pflanze-2` liegen in `daten/pflanzen/pflanze-2/`.

### Kamera umhängen

Wächst die Pflanze, muss die Kamera irgendwann höher. Danach wirkt die Pflanze im Bild kleiner, und die Kurve würde einbrechen. So vermeidest du das:

1. **Bevor du die Kamera anfasst**, auf der Übersicht **📷 Kamera umhängen** und dann **Umhängen starten** drücken. Planty macht 3 Fotos von der alten Position und pausiert die automatische Aufnahme.
2. Kamera umhängen und ausrichten (Livebild auf der Webseite der Kamera prüfen). Solange steht oben auf jeder Seite ein Hinweis.
3. Im Hinweis auf **Fertig – Kamera umgehängt** drücken. Optional eine Notiz eintragen, z. B. „20 cm höher“, und den Messbereich zurücksetzen. Planty macht 3 Fotos von der neuen Position und vergleicht sie mit den 3 Fotos von vorher (jeweils der Median). Das Verhältnis ist der Maßstab. Alle späteren Werte werden damit multipliziert und bleiben so mit Kamera-Position 1 vergleichbar. Die automatische Aufnahme läuft weiter.

Doch nicht umgehängt? **Abbrechen – nicht umgehängt** setzt die Aufnahme einfach fort. Wer „Fertig“ vergisst: Nach 2 Stunden schließt Planty das Umhängen automatisch ab (wurde die Kamera nicht bewegt, ergibt sich einfach ein Maßstab von etwa ×1,0).

Der Grow läuft dabei weiter. Die Rohwerte in `messungen.csv` werden nie verändert. Der CSV-Download enthält zwei zusätzliche Spalten, `kamera_position` und `flaeche_umgerechnet`. Ist beim Umhängen das Licht aus, misst Planty mit den nächsten hellen Fotos ein. Du kannst die Kamera beliebig oft umhängen. Die Seite listet alle Positionen mit ihrem Maßstab auf.

### Neuen Grow beginnen

Unter **Einstellungen → Neuer Grow** kannst du dem fertigen Grow einen Namen geben und **Grow abschließen und neu starten** drücken. Der Zeitraum wird automatisch angehängt, z. B. `Sämling Nr. 1 – 2026-12-03 bis 2027-02-15` (ohne Namen: `Grow – …`). Das Datumsformat kannst du dort wählen: `2026-12-03` (sortiert sich im Dateimanager richtig) oder `03.12.2026`. Planty

- verschiebt die Messwerte und Arbeitsfotos nach `daten/pflanzen/<id>/grows/<Name>/`,
- verschiebt die Tagesfotos in deinem Tagesfoto-Ordner in einen Unterordner `<Name>/`,
- beginnt sofort eine neue Messreihe mit einem frischen Foto.

Gelöscht wird nichts. Frühere Grows stehen auf der Einstellungsseite, jeweils mit CSV-Download.

### Aus Versehen abgeschlossen?

In der Liste neben dem Grow auf **Fortsetzen** drücken. Planty holt Messwerte, Arbeitsfotos und Tagesfotos zurück und misst weiter. Was seit dem Abschluss gemessen wurde, wird angehängt. Gibt es für einen Tag zwei Tagesfotos, bleibt das näher an der Tagesfoto-Uhrzeit `JJJJ-MM-TT.jpg`, das andere liegt daneben als `JJJJ-MM-TT (ersetzt).jpg`. Die Ordner des Grows, deren Name jetzt einen veralteten Zeitraum zeigt, werden entfernt, sobald sie leer sind. Liegt noch etwas anderes darin (z. B. eine selbst abgelegte Datei), bleibt der Ordner erhalten und heißt dann `… (fortgesetzt am <Datum>)`.

Läuft gerade eine andere Pflanze, diese vorher mit „Grow abschließen“ sichern und danach den alten Grow fortsetzen.

### Einstellungen

Alle Einstellungen gibt es auf der Webseite. Sie werden in `config.json` gespeichert (entsteht beim ersten Start, gehört nicht zum Repository). Sie gelten je Pflanze, außer `web_adresse` und `web_port`. `name` ist der Name der Pflanze.

| Einstellung | Standard | Bedeutung |
|---|---|---|
| `kamera_url` | `http://esp32cam.local` | Adresse der Kamera |
| `intervall_minuten` | `30` | Minuten zwischen zwei Fotos |
| `archiv_ordner` | `<Bilder>/Planty healthcare` | Ordner für die Tagesfotos |
| `archiv_uhrzeit` | `12:00` | Das Foto, das dieser Uhrzeit am nächsten liegt, wird behalten |
| `gruen_schwelle` | `0.06` | Grün-Schwelle (Excess-Green-Index) |
| `min_helligkeit` | `40` | Dunklere Fotos (0–255) gelten als „Licht aus“ und werden nicht gemessen |
| `roi` | `[0, 0, 1, 1]` | Messbereich x1, y1, x2, y2 als Anteil des Bildes |
| `nur_groesste_pflanze` | `true` | Nur die größte zusammenhängende grüne Fläche messen |
| `licht_an`, `licht_aus` | leer | Schaltzeiten der Lampe (HH:MM). Dazwischen keine Fotos, 10 Min. nach „an“ Lichtkontrolle |
| `licht_warnung_stunden` | `12` | Warnung, wenn das Licht länger aus ist (0 = keine) |
| `gelb_warnung_prozent` | `10` | Warnung, wenn so viel % der Pflanze gelb sind (Median der letzten 3 Fotos; 0 = keine) |
| `sprung_warnung_prozent` | `25` | Warnung, wenn die Blattfläche gegenüber den Fotos der letzten 3 Std. so stark springt (0 = keine) |
| `gelb_ausblenden` | `true` | Gelbes (Gelbtafeln, Etiketten) nicht mitzählen: Grün muss Rot um 10 % übertreffen. Stark vergilbte Blätter zählen dann auch weniger |
| `foto_aufloesung` | `15` | *framesize* der Kamera für die Fotos. 15 = UXGA 1600×1200 beim aktuellen esp32-camera-Treiber; ältere Treiber zählen anders (auf der Webseite der Kamera nachsehen). |
| `arbeitsfotos_tage` | `0` | Arbeitsfotos nach so vielen Tagen löschen (0 = behalten) |
| `web_adresse` | `127.0.0.1` | `0.0.0.0` macht die Seite für andere Geräte im Netzwerk erreichbar (es gibt **kein Passwort**) |
| `web_port` | `8090` | Port der Webseite |
| `kamera_warnung_minuten` | `60` | Warnung, wenn die Kamera so viele Minuten nicht antwortet |
| `datumsformat` | `iso` | Datumsformat im Ordnernamen eines abgeschlossenen Grows: `iso` = 2026-12-03, `de` = 03.12.2026 |

### Dateien

| Pfad | Inhalt |
|---|---|
| `daten/pflanzen/<id>/messungen.csv` | Eine Zeile pro Foto: Zeit, Datei, Blattfläche in %, Helligkeit, gemessen ja/nein, Gelbanteil der Pflanze in % |
| `daten/pflanzen/<id>/fotos/` | Arbeitsfotos (800×600) zum Messen und Neu-Messen |
| `daten/pflanzen/<id>/erreichbar.json`, `kamera_laufzeit.json` | Erreichbarkeit der Kamera und zuletzt gesehene Laufzeit (für Warnung und Neustart-Erkennung) |
| `daten/pflanzen/<id>/ausgeschlossen.json` | Fotos, die nicht gewertet werden |
| `daten/pflanzen/<id>/kamera.json` | Zeitpunkte, an denen die Kamera umgehängt wurde (mit Notiz) |
| `daten/pflanzen/<id>/grows/<Name>/` | Abgeschlossene Grows: deren `messungen.csv`, `fotos/` und `kamera.json` |
| `daten/pflanzen/<id>/warnungen.json` | Alle Warnungen, offene und gesehene |
| `daten/pflanzen/<id>/planty.log` | Dauerhaftes Protokoll: jedes Foto mit Blattfläche, übersprungene dunkle Fotos, Fehler, geänderte Einstellungen |
| dein Ordner für die Tagesfotos | `JJJJ-MM-TT.jpg`, ein Foto pro Tag in voller Auflösung |

## So wird gemessen

1. Jedes Pixel wird mit dem **Excess-Green-Index** `(2G − R − B) / (R + G + B)` geprüft. Liegt der Wert über der Schwelle, zählt es als Pflanze. Dieser Farbindex ist eine Standardmethode in der Pflanzenvermessung und recht unempfindlich gegen Helligkeitsschwankungen.
2. Optional wird nur die größte zusammenhängende grüne Fläche behalten (entfernt Nachbarpflanzen und Störpixel).
3. Die Blattfläche ist der Anteil der Pflanzenpixel am Bild (bzw. am Messbereich).
4. Pro Tag zählt der **Median** aller Fotos bei eingeschaltetem Licht. Einzelne schlechte Fotos und Blattbewegungen im Tagesverlauf fallen so kaum ins Gewicht.
5. **Wachstum pro Tag** = Median heute ÷ Median am Vortag − 1. Fehlen Tage, wird die durchschnittliche Tagesrate über die Lücke angezeigt. Für den laufenden Tag wird der bisherige Tag mit dem Vortag bis zur gleichen Uhrzeit verglichen.

Die Blattfläche von oben hängt gut mit der Pflanzenmasse zusammen, besonders bei jungen Pflanzen. Zu beachten:

- Wächst die Pflanze auf die Kamera zu, wirkt sie etwas größer, als sie ist. Die Zahlen zeigen den Trend, nicht die exakte Masse.
- Ist die Pflanze breiter als das Bild, steigt der Wert nicht mehr. Dann die Kamera höher hängen und **📷 Kamera umhängen** nutzen.
- Blätter, die sich überdecken, zählen nur einmal.
- Nach Änderungen an Messbereich oder Schwelle **Alle Fotos neu messen** drücken, sonst passen alte und neue Werte nicht zusammen.

## Über das Projekt

Planty healthcare ist zusammen mit **Claude** (KI-Assistent von Anthropic) in [Claude Code](https://claude.com/claude-code) entstanden. Ich habe beschrieben, was ich brauche, Claude hat bestehende Ansätze recherchiert, das Programm geschrieben und mit meiner Kamera getestet, und ich habe es ausprobiert und Rückmeldung gegeben.

## Lizenz

**[PolyForm Noncommercial 1.0.0](LICENSE.md)** (außer der Firmware in `firmware/`, siehe oben): Nutzen, Ändern und Weitergeben ist für **nicht-kommerzielle** Zwecke frei. Bei der Weitergabe den Lizenztext (oder dessen URL) und die Zeile `Required Notice` beilegen.

**Kommerzielle Nutzung** braucht eine eigene Lizenz. Kontakt: **artetremo@gmail.com**

© 2026 yingasamo
