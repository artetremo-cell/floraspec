# Smarthome-Anbindungen (Stand Dezember 2026)

FloraSpec gibt aktuelle Werte und Steckdosen an Smarthome-Systeme weiter. **Jede Anbindung ist ab Werk aus** und lässt
sich einzeln wieder abschalten (Seite `/smarthome`). FloraSpec selbst muss dafür weiterlaufen: Das Smarthome zeigt
nur an und schaltet. Messen, Fotos, Warnungen und die Steckdosen-Pläne bleiben in FloraSpec.

| Anbindung | Weg | Datei | Stand |
|---|---|---|---|
| Home Assistant | MQTT 3.1.1 mit MQTT Discovery, nur ausgehend | `module/smarthome/smarthome_mqtt.py` | fertig, getestet gegen Schein-Broker und amqtt |
| Apple Home / Siri | HomeKit-Bridge (HAP über IP), lokal im WLAN | `module/smarthome/smarthome_homekit.py` | fertig, getestet mit eigenem Test-Controller und aiohomekit (Bonjour, Koppeln, Lesen, Schalten, Ereignisse); echtes iPhone steht noch aus |
| Siri-Kurzbefehle, eigene Programme | `GET/POST /api/smarthome/…` mit Schlüssel | `module/smarthome/smarthome.py` | fertig |
| Alexa / Google Home direkt | Matter (Bridge) | – | vorbereitet (siehe unten) |

## Gemeinsame Geräteliste

`smarthome_geraete()` ist die einzige Stelle, die festlegt, was nach außen geht. Alle Anbindungen (auch Matter später)
lesen nur daraus. Ein Gerät:

```json
{"id": "kamera-1-klima0", "art": "klima", "name": "Lucy", "kamera": "kamera-1",
 "zeit": "2026-12-13T10:00:00", "alt": false, "werte": {"temp": 24.3, "rlf": 58.0, "vpd": 1.21}}
```

| art | id | werte | Name (Standard) |
|---|---|---|---|
| `klima` | `<kamera>-klima<pflanze>` (Hauptsensor), `<kamera>-klima<pflanze>-<sensor>` (weitere) | `temp` °C, `rlf` %, `vpd` kPa | Pflanze; ganzer Durchgang mit nur einer Pflanze: deren Name, sonst Kameraname; zwei Sensoren für dasselbe Ziel: + Sensorname |
| `boden` | `<kamera>-boden`, `<kamera>-boden-<sensor>` | `boden` % (nur eingemessen) | „<Pflanze> Boden“ bzw. „<Pflanze> <Sensorname>“ |
| `grow` | `<kamera>-grow` | `tag` | Name des Durchgangs |
| `steckdose` | `st-<steckdosen-id>` | `an`, `watt`, `kwh_heute` | Name der Steckdose |

- IDs bleiben gleich, solange Kamera/Sensor/Steckdose gleich bleiben (Räume und Automationen hängen daran).
- Werte älter als 2 Tage fallen weg, ältere als 6 Stunden tragen `"alt": true`.
- Namen überschreiben und Geräte ausblenden: Seite `/smarthome` (`smarthome.json`: `namen`, `aus`).
- Schalten nur über `smarthome_schalten(id, an)`: Modus „von Hand“ = neuer Zustand, sonst Übersteuern für
  `uebersteuern_min` Minuten (Standard 60), danach gilt wieder der Plan.
- `smarthome_wecken()` nach jeder Änderung: MQTT und HomeKit senden dann sofort.

## Schnittstelle für Kurzbefehle und eigene Programme

Kopf `Authorization: Bearer <Schlüssel>` (Schlüssel auf `/smarthome` anlegen, nur einmal sichtbar, gespeichert als
SHA-256). Falscher Schlüssel: 401 nach 0,7 s, nach 20 Fehlversuchen je IP 10 Minuten nur noch 401.

| Aufruf | Antwort |
|---|---|
| `GET /api/smarthome/frage?text=Wie warm ist es bei Lucy` | Antwortsatz (Text, Sprache von FloraSpec); schaltet Steckdosen bei „an/ein/aus“, wenn der Schlüssel schalten darf |
| `GET /api/smarthome/geraete` | `{"geraete": [...]}` wie oben |
| `POST /api/smarthome/schalten` (`id=st-s1&an=1`) | Text; 403 ohne Schaltrecht |

## Vorbereitung Matter (Alexa, Google Home, SmartThings)

Ziel: FloraSpec als **Matter-Bridge** über WLAN. Ein Matter-fähiger Lautsprecher reicht als Controller (Echo Dot ab
4. Generation, z. B. Modell B7W64E, Nest Mini 2. Generation, Nest Hub), ein extra Hub ist nicht nötig. Apple bräuchte für
Matter einen HomePod/Apple TV, dafür gibt es schon HomeKit direkt.

Abbildung der Geräteliste (Matter Device Types):

| art | Matter-Gerät | Cluster |
|---|---|---|
| `klima` | Temperature Sensor (0x0302) + Humidity Sensor (0x0307) als zwei Endpunkte unter einem Bridged Node | Temperature Measurement (Wert × 100), Relative Humidity Measurement (Wert × 100) |
| `boden` | Humidity Sensor (0x0307), Name „… Boden“ (Bodensensor-Typ erst in neueren Matter-Versionen, von Alexa noch nicht sicher unterstützt) | Relative Humidity Measurement |
| `steckdose` | On/Off Light (0x0100) bei Aufgabe Licht, sonst On/Off Plug-in Unit (0x010A) | On/Off, optional Electrical Power Measurement |
| `grow` | – (kein passender Typ) | – |
| alle | Bridged Node (0x0013) | Bridged Device Basic Information (Name = `name`, UniqueID = `id`) |

Offene Punkte, bevor gebaut wird:

1. **Umsetzung:** Matter in reinem Python gibt es nicht als Gerät/Bridge (nur Controller). Möglichkeiten:
   a) kleiner Begleitprozess mit matter.js (Node.js), der `/api/smarthome/geraete` liest und über `/api/smarthome/schalten`
   schaltet; braucht Node.js im Windows-Installer und auf dem Pi.
   b) Matter-Bridge auf einem ESP32 (esp-matter), der dieselbe Schnittstelle nutzt, ohne Zusatz auf dem PC, aber eigene
   Hardware.
   Die Schnittstelle oben ist für beide schon passend (Schlüssel mit Schaltrecht).
2. **Zertifizierung:** Ohne CSA-Zertifizierung meldet sich das Gerät mit einer Test-Hersteller-ID. Google Home und
   SmartThings zeigen dann eine Warnung, Alexa muss mit dem echten Echo getestet werden.
3. **Werte-Aktualisierung bei Alexa:** Es gibt Berichte, dass Alexa Temperaturen von Bridges nur träge nachlädt. Das muss
   man am echten Gerät messen.
4. **Opt-in:** wie die anderen Anbindungen eigener Schalter auf `/smarthome`, ab Werk aus.
