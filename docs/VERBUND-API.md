# Schnittstelle der Server-Kamera (Firmware floraspec-11)

Für die FloraSpec-App, Sensor-ESPs und alle, die an den Kamera-Verbund andocken wollen. Alles läuft über **HTTPS auf
Port 443** mit dem Zertifikat der Kamera (selbst ausgestellt; FloraSpec prüft den SHA-256-Fingerabdruck, die App merkt
sich ihn beim Koppeln). Antworten sind JSON, wenn nicht anders angegeben.

## Ausweis

| Wer | Wie | darf |
|---|---|---|
| FloraSpec (PC) | `Authorization: Bearer <Kamera-Passwort>` | alles (wie der Chef) |
| Handy (App) | `Authorization: Token <Geräte-Schlüssel, 64 Hex-Zeichen>` | je nach Konto/Rolle (s. u.) |
| Mitglied (Kamera, Sensor) | HMAC-SHA256 mit dem Verbund-Schlüssel über eine Einmal-Zahl | nur Verbund-Aufrufe |

Falscher Ausweis: `401` (mit 0,7 s Verzögerung), richtiges Gerät ohne Recht: `403`.

### Rechte (dieselben Namen wie in FloraSpec)

`tagebuch`, `klima`, `warnungen`, `fotos`, `herunterladen`, `kalender`, `grow`, `einstellungen`, `kameras`, `system`,
`konten`, `angemeldet_bleiben`. Der Chef darf alles. Konten ohne Rolle sehen nur den Zustand.

| Aufruf | Recht |
|---|---|
| `GET /status`, `GET /verbund/mitglieder`, `GET /konto/ich` | jedes gekoppelte Gerät |
| `GET /capture`, `/puffer/liste`, `/puffer/foto`, `/verbund/liste`, `/verbund/foto` | `fotos` |
| `GET /verbund/werte` | `klima` |
| `POST /verbund/mitglied` (Plan), `GET/POST /verbund/warnung` | `einstellungen` |
| `GET /control`, `/puffer/loeschen`, `/puffer/zeit`, `/verbund/loeschen`, `POST /verbund/mitglied?weg=1` | `kameras` |
| `GET /diagnose`, `/diagnose/ina`, `/diagnose/leeren` | `system` |
| `GET /konto/liste`, `POST /konto/freigeben`, `/konto/ablehnen`, `/konto/konto` | `konten` |
| `POST /konto/rolle`, Chef übergeben | nur Chef |
| `GET /puffer/plan`, `POST /ota`, `POST /werkreset` | nur Kamera-Passwort |

## Handy koppeln

1. Handy erzeugt 32 Zufallsbytes → `token` (64 Hex-Zeichen, klein). Code zum Vergleichen: die ersten beiden Bytes von
   `SHA-256(token als ASCII)` als Zahl, `% 10000`, vierstellig mit Nullen.
2. `POST /konto/koppeln`, Inhalt `token=…&geraet=<Gerätename>&konto=<Kontoname>` (Formular) →
   `{"ok":1,"code":"1234","wartet_s":180,"chef_da":0|1}`. Ab floraspec-16 warten bis zu 4 Anfragen, je Absender-IP
   eine (eine neue ersetzt die alte; sind alle Plätze belegt: `409`). Dieselbe Anfrage noch einmal verlängert die Frist nicht.
3. Freigabe innerhalb von 3 Minuten: kurz auf BOOT drücken (LED blinkt grün; ab floraspec-16 nur, wenn genau EINE Anfrage
   wartet – sonst gibt BOOT nichts frei) oder `POST /konto/freigeben` mit
   `code=1234&rolle=0..4` durch ein Gerät mit Recht `konten` bzw. FloraSpec. Gibt es noch keinen Chef, wird das Konto Chef
   (nur per Taster oder FloraSpec).
4. Das Handy fragt `GET /konto/ich` (mit `Token`): `202 {"wartet":1,"code":…}` solange offen, danach
   `{"konto":…,"chef":0|1,"rolle":n,"rechte":[…]}`.
5. Abmelden: `POST /konto/geraet_weg` ohne `id` (mit dem eigenen Token).

Verwaltung: `GET /konto/liste` (Rollen, Konten, Geräte mit 8-stelliger `id`, `anfrage` = erste wartende, `anfragen` = alle;
haben zwei denselben Code, lässt sich nur noch ablehnen),
`POST /konto/rolle` (`id=1..4&name=…&rechte=fotos,klima` bzw. `id=…&weg=1`),
`POST /konto/konto` (`name=…&rolle=0..4|chef[&neu=<Name>]` bzw. `name=…&weg=1`),
`POST /konto/geraet_weg` (`id=<8 Hex>`). Auf der SD-Karte steht nur `SHA-256(token)`.
Wer nur das Recht `konten` hat (nicht Chef), verwaltet nur Konten, deren Rolle nicht mehr darf als seine eigene (Konten ohne Rolle immer): Geräte freigeben, Rolle setzen, umbenennen, löschen, Geräte entfernen – sonst `409`. Das gilt auch für den Kontonamen, den eine Kopplungsanfrage mitbringt (ab floraspec-13).

## Mitglieder (Kameras, Sensor-ESPs)

Jeder Aufruf beginnt mit einer Einmal-Zahl:

`GET /verbund/hallo?c=<16–32 Hex, eigene Zufallszahl>` → `{"s":"<Einmal-Zahl>","zeit":<Unix>,"q":"p|e|u","beweis":H}`
mit `H = HMAC(Schlüssel, "S|c|s|zeit|q")` – so weist sich der Server aus. `s` gilt 2 Minuten und nur einmal.

| Aufruf | HMAC-Text der Anfrage (`h=`) | Beweis in der Antwort |
|---|---|---|
| `POST /verbund/foto?k=<Name>&s=…&h=…&a=…&frisch=0|1&fw=…`, Inhalt = Foto (FloraSpec-EXIF-Kopf + JPEG) | `C|s|k|SHA-256(Inhalt)|frisch`, dazu ab floraspec-16 Pflicht `a = HMAC("A|s|k|Länge des Inhalts")` (wird vor dem Inhalt geprüft) | `OK|s|SHA-256(Inhalt)` |
| `GET /verbund/plan?k=…&s=…&h=…&fw=…` | `G|s|k|fw` | `P|s|k|plan` (Antwort `{"plan":"an=1&iv=30…"}`) |
| `POST /verbund/messwert?k=…&s=…&h=…&fw=…`, Inhalt `temp=21.5&rlf=55` | `M|s|k|SHA-256(Inhalt)` | `MOK|s|SHA-256(Inhalt)` |

`HMAC` = HMAC-SHA256 mit dem Verbund-Schlüssel (ASCII), Ausgabe 64 Hex-Zeichen klein. `k` = Name des Mitglieds
(`A–Z a–z 0–9 -`, 1–32). Messwerte: Namen `a–z 0–9 _` (bis 16), Zahlen mit `-` und `.`, zusammen höchstens 240 Zeichen.

## Abholen (FloraSpec, App)

- `GET /verbund/liste?ab=<Nr>` → `{"anzahl","naechste_nr","id"(SD-Karte),"vsel","fotos":[{"n":"V00000012-<Kamera>.jpg","k","g","t","q"}]}`
  (höchstens 50, älteste zuerst). Im selbstständigen Verbund merkt sich jeder Abholer die letzte Nummer und löscht nicht.
- `GET /verbund/foto?n=…` → JPEG. Eigene Fotos der Server-Kamera: `GET /puffer/liste?ab=<Nr>`, `GET /puffer/foto?n=F….jpg`.
- `GET /verbund/mitglieder` → Server, Plan, und je Mitglied `k`, `typ` (1 Kamera, 2 Sensor), `zuletzt_s` (-1 = seit dem
  Start nicht), `fw`, `plan`, `werte`, `werte_t`.
- `GET /verbund/werte?k=<Name>&ab=<Byte>[&alt=1]` → Text, je Zeile `Unix-Zeit<TAB>q<TAB>Werte`, höchstens 16 KB je Abruf,
  Kopfzeile `X-FloraSpec-Groesse`. Ab 512 KB wird die Datei zu `alt` (eine ältere bleibt).

## Einstellen

- `POST /verbund/mitglied?k=<Name>`, Inhalt = Plan (`tz`, `an`, `iv`, `warten`, `fs`, `dvon`, `dbis`, `beh`, `immer`,
  `vsel`). Für den Server selbst gilt der Plan sofort, Mitglieder holen ihn innerhalb von 10 Minuten.
- `POST /verbund/mitglied?k=<Name>&weg=1[&werte=1]` – Mitglied vergessen (mit `werte=1` auch seine Messwerte).
- `GET /verbund/warnung` / `POST /verbund/warnung` (Formular): `an`, `tg_token`, `tg_chat`, `ntfy` (`https://host/thema`),
  `still` (Minuten), `sd` (%), `en` (0/1), `grenzen` (`Name:wert:min:max;…`, min/max dürfen leer sein), `test=1`.
