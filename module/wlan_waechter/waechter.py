# WLAN-Wächter: Sensoren abfragen und auswerten (ohne Oberfläche). Die laufende Abfrage liest nur; verstellt wird am Sensor
# nur auf Knopfdruck: senden() und firmware_starten().
import json
import re
import threading
import time
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

TAKT = 2.0                  # Sekunden zwischen zwei Abfragen
GERAETE_NEU = 10.0          # so oft die Geräteliste neu lesen
ZEITLEISTE_JE_STUNDE = 30   # mehr Einträge je Sensor schreibt er nicht (flatternder oder bösartiger Sensor)
RAUSGEHEN = 60             # Raum: so lange nach dem Scharfstellen noch keine Meldung
RUHE_ZEITLEISTE = 300       # Bewegung kommt erst nach so viel Ruhe wieder in die Zeitleiste
PRUEFEN_NACH = 600          # so oft nachsehen, ob unter der Adresse noch derselbe Sensor antwortet
SENSOREN_MAX = 16
UPDATE_WARTEN = 120         # so lange darf ein Sensor nach dem Firmware-Update wegbleiben
CHIPS = ("esp32", "esp32s3")
ARTEN = ("zelt", "raum")
ADRESSE = re.compile(r"[A-Za-z0-9][A-Za-z0-9.-]{0,62}")
STANDARD = {"zeitplan": False, "von": "22:00", "bis": "06:00", "pause_min": 5, "weg_min": 5, "weg_melden": True, "offen_min": 0}


def minuten(text):
    """„22:30“ → Minuten seit Mitternacht, sonst None"""
    m = re.fullmatch(r"([01]?\d|2[0-3]):([0-5]\d)", str(text))
    return int(m[1]) * 60 + int(m[2]) if m else None


def im_zeitplan(an, von, bis, jetzt):
    v, b = minuten(von), minuten(bis)
    if not an or v is None or b is None or v == b:
        return True
    m = jetzt.hour * 60 + jetzt.minute
    return v <= m < b if v < b else m >= v or m < b


def zahl(x, standard=0.0):
    """Zahl aus einer fremden Antwort – alles Unpassende (Text, NaN, riesig) wird zum Standardwert."""
    ok = isinstance(x, (int, float)) and not isinstance(x, bool) and abs(x) < 1e9
    return float(x) if ok else standard


def firmware_nr(version):
    """„waechter-3“ → 3; die alte Firmware „WLAN-Bewegung“ 0.x und alles Unbekannte → 0"""
    m = re.fullmatch(r"waechter-(\d{1,5})", str(version))
    return int(m[1]) if m else 0


class Sensor:
    """Laufzustand eines Sensors (nur im Speicher)."""

    def __init__(self, gid):
        self.gid = gid
        self.adresse = ""
        self.online = None          # None = noch nie gehört
        self.fremd = False          # unter der Adresse antwortet ein anderer Sensor
        self.gesehen = 0.0
        self.fehler_seit = 0.0
        self.geprueft = 0.0
        self.offen = None           # Zelt: True/False, None = unbekannt
        self.offen_seit = 0.0
        self.offen_gemeldet = False
        self.erinnert = None        # offen_seit der Öffnung, an die schon erinnert wurde
        self.eintraege = deque(maxlen=ZEITLEISTE_JE_STUNDE)
        self.zelt = ""              # Zustand laut Sensor: zu, offen, anlernen, lernt, station, keinedaten, aus
        self.bewegung = False
        self.bewegung_gemeldet = False
        self.war_scharf = None      # None = seit dem Start noch nicht gesehen
        self.scharf_ab = 0.0
        self.bewegung_zuletzt = 0.0
        self.zaehler = None
        self.spitze = 0.0           # größter Wert der laufenden Minute
        self.minute = 0
        self.rssi = None
        self.version = ""
        self.chip = ""
        self.alarm_zuletzt = 0.0
        self.weg_gemeldet = False


class Waechter:
    def __init__(self, fs, groesse_bewegung, groesse_offen):
        self.fs, self.g_bewegung, self.g_offen = fs, groesse_bewegung, groesse_offen
        self.sperre = threading.RLock()
        self.sensoren = {}
        self.geraete = []
        self.neu_lesen = threading.Event()
        self.db_fehler = 0.0
        self.updates = {}           # Sensor-id → {"laeuft", "fehler", "ergebnis"}

    # --- Geräte
    def finden(self, gid):
        g = next((g for g in self.fs.geraete() if g["id"] == gid), None)
        if not g:
            raise ValueError(self.fs.T("f.unbekannt"))
        return g

    def pruefen(self, adresse):
        """Antwortet dort ein WLAN-Wächter? → (Adresse, Name, Kennung, Art-Vorschlag). Sonst ValueError."""
        adresse = re.sub(r"^https?://", "", adresse.strip()).strip("/")
        if not ADRESSE.fullmatch(adresse):
            raise ValueError(self.fs.T("f.adresse"))
        try:
            status = self.fs.lan_json(adresse, "/api/status", 4)
            live = self.fs.lan_json(adresse, "/api/live", 4)
        except OSError:
            raise ValueError(self.fs.T("f.keine_antwort")) from None
        if not isinstance(status.get("mac"), str) or "bewegung" not in live:
            raise ValueError(self.fs.T("f.kein_waechter"))
        zelt = live.get("zelt") if isinstance(live.get("zelt"), dict) else {}
        return (adresse, str(status.get("name") or "")[:40], status["mac"].lower()[:17],
                "zelt" if zelt.get("zustand", "aus") != "aus" else "raum")

    def speichern(self, gid, aendern, **felder):
        """Einstellungen eines Sensors ändern: aendern(dict) bearbeitet sie."""
        with self.sperre:
            g = self.finden(gid)
            aendern(g["einstellungen"])
            self.fs.geraet_speichern("sensor", gid, einstellungen=g["einstellungen"], **felder)
        self.neu_lesen.set()

    # --- am Sensor etwas ändern (nur auf Knopfdruck)
    def ganzzahl(self, text, lo, hi):
        if not text.isascii() or not text.isdigit() or not lo <= int(text[:6]) <= hi:
            raise ValueError(self.fs.T("f.zahl"))
        return int(text)

    def _kopf(self, g):
        pw = g["einstellungen"].get("passwort")
        return {"X-FloraSpec": "1", "X-WlanBewegung": "1",      # zweiter: Firmware 0.x
                **({"X-Passwort": self.fs.geheim_lesen(pw)} if pw else {})}

    def _derselbe(self, g):
        """Status des Sensors – ValueError, wenn er nicht antwortet oder inzwischen ein anderer unter der Adresse steht."""
        try:
            status = self.fs.lan_json(g["einstellungen"].get("adresse", ""), "/api/status", 4)
        except (OSError, ValueError):
            raise ValueError(self.fs.T("f.keine_antwort")) from None
        if str(status.get("mac", "")).lower() != g["einstellungen"].get("mac"):
            raise ValueError(self.fs.T("s.fremd"))
        return status

    def lesen(self, g, pfad):
        """Geschützte Angaben des Sensors lesen (das Passwort geht nur an den richtigen Sensor)."""
        if self._derselbe(g).get("passwort") is True and not g["einstellungen"].get("passwort"):
            raise ValueError(self.fs.T("f.passwort"))
        try:
            return self.fs.lan_json(g["einstellungen"]["adresse"], pfad, 4, kopf=self._kopf(g))
        except (OSError, ValueError):
            raise ValueError(self.fs.T("f.passwort" if g["einstellungen"].get("passwort") else "f.keine_antwort")) from None

    def senden(self, g, pfad, felder=None, timeout=6, kopf=None, datei=None):
        self._derselbe(g)
        try:
            status, antwort = self.fs.lan_post(g["einstellungen"]["adresse"], pfad, felder, {**self._kopf(g), **(kopf or {})}, timeout, datei)
        except OSError:
            raise ValueError(self.fs.T("f.keine_antwort")) from None
        if status == 401:
            raise ValueError(self.fs.T("f.passwort"))
        if status != 200:
            raise ValueError(self.fs.T("f.abgelehnt", text=str(antwort.get("fehler") or f"HTTP {status}")[:120]))
        return antwort

    # --- Firmware
    def firmware_info(self, chip):
        """firmware.json der mitgelieferten Firmware für diesen Chip, {} wenn es keine gibt"""
        try:
            return json.loads((self.fs.ordner / "firmware" / chip / "firmware.json").read_text(encoding="utf-8")) if chip in CHIPS else {}
        except (OSError, ValueError):
            return {}

    def firmware_starten(self, g):
        status = self._derselbe(g)
        fw = self.firmware_info(status.get("chip"))
        if not fw:
            raise ValueError(self.fs.T("fw.alt"))
        if fw["nr"] <= firmware_nr(status.get("version")):
            raise ValueError(self.fs.T("fw.aktuell"))
        with self.sperre:
            if self.updates.get(g["id"], {}).get("laeuft"):
                return
            self.updates[g["id"]] = {"laeuft": True}
        threading.Thread(target=self._firmware_lauf, args=(g, fw), daemon=True, name="wlan-waechter-firmware").start()

    def _firmware_lauf(self, g, fw):
        erg = {"laeuft": False}
        try:
            daten = (self.fs.ordner / "firmware" / fw["chip"] / "firmware.bin").read_bytes()
            self.senden(g, "/api/update", timeout=300,   # bei −80 dBm dauert es rund zwei Minuten
                         kopf={"X-FloraSpec-Signatur": fw["signatur"]}, datei=("firmware", daten))
            ende, version = time.monotonic() + UPDATE_WARTEN, None
            while time.monotonic() < ende and version != fw["version"]:
                time.sleep(1)
                try:
                    version = self._derselbe(g).get("version")
                except ValueError:
                    pass
            if version != fw["version"]:
                raise ValueError(self.fs.T("fw.nicht_zurueck"))
            erg["ergebnis"] = self.fs.T("fw.fertig", neu=version)
            with self.sperre:
                if g["id"] in self.sensoren:
                    self.sensoren[g["id"]].version = version
            self.fs.melde(f"Sensor {g['id']}: Firmware {version}")
        except (OSError, ValueError) as ex:
            rssi = self.zustand(g["id"]).rssi
            schwach = str(ex) == self.fs.T("f.keine_antwort") and rssi is not None and rssi <= -70
            erg["fehler"] = str(ex)[:300] + (" " + self.fs.T("fw.schwach", dbm=round(rssi)) if schwach else "")
            self.fs.melde(f"Sensor {g['id']}: Firmware-Update fehlgeschlagen: {erg['fehler']}")
        finally:
            self.updates[g["id"]] = erg

    def zustand(self, gid):
        with self.sperre:
            return self.sensoren.get(gid) or Sensor(gid)

    # --- Schleife
    def schleife(self):
        gelesen = 0.0
        with ThreadPoolExecutor(max_workers=8, thread_name_prefix="wlan-waechter") as pool:
            while True:
                start = time.monotonic()
                if self.neu_lesen.is_set() or start - gelesen > GERAETE_NEU or not gelesen:
                    self.neu_lesen.clear()
                    self.geraete, gelesen = self.fs.geraete(), start
                    with self.sperre:
                        da = {g["id"] for g in self.geraete}
                        self.sensoren = {k: s for k, s in self.sensoren.items() if k in da}
                list(pool.map(self._runde, self.geraete))
                self.neu_lesen.wait(max(0.2, TAKT - (time.monotonic() - start)) if self.geraete else GERAETE_NEU)

    def _runde(self, g):
        try:
            self.abfragen(g, time.time())
        except Exception as ex:         # noqa: BLE001 – ein Sensor darf die anderen nicht aufhalten
            self.fs.melde(f"Sensor {g['id']}: {type(ex).__name__}: {str(ex)[:200]}")

    def abfragen(self, g, jetzt):
        """Eine Abfrage eines Sensors samt Auswertung."""
        e = g["einstellungen"]
        with self.sperre:
            s = self.sensoren.setdefault(g["id"], Sensor(g["id"]))
            if s.adresse != e.get("adresse"):
                s = self.sensoren[g["id"]] = Sensor(g["id"])
                s.adresse = e.get("adresse", "")
        try:
            if s.online is not True or jetzt - s.geprueft > PRUEFEN_NACH:
                status = self.fs.lan_json(s.adresse, "/api/status", 3)
                mac = str(status.get("mac", "")).lower()
                s.version, s.chip = str(status.get("version", ""))[:20], status.get("chip") if status.get("chip") in CHIPS else ""
                s.fremd, s.geprueft = bool(e.get("mac")) and mac != e["mac"], jetzt
                if s.fremd:
                    raise ValueError("anderer Sensor")
            d = self.fs.lan_json(s.adresse, "/api/live?seit=4294967295", 3)
            if "bewegung" not in d:
                raise ValueError("keine Wächter-Antwort")
        except (OSError, ValueError):
            return self._weg(g, s, jetzt)
        self._da(g, s, jetzt)
        s.rssi = zahl(d.get("rssi"), None)
        if e.get("art") == "zelt":
            self._zelt(g, s, d.get("zelt") if isinstance(d.get("zelt"), dict) else {}, jetzt)
        else:
            self._raum(g, s, d, jetzt)

    def _weg(self, g, s, jetzt):
        if self.updates.get(g["id"], {}).get("laeuft"):     # startet gerade mit neuer Firmware
            return
        s.fehler_seit = s.fehler_seit or jetzt
        grenze = max(1, zahl(self.fs.einstellung("weg_min"), 5)) * 60
        if jetzt - s.fehler_seit < (grenze if s.online is not None else 0):
            return
        s.online = s.bewegung = s.bewegung_gemeldet = False
        if not s.weg_gemeldet and jetzt - s.fehler_seit >= grenze:
            s.weg_gemeldet = True
            self._zeitleiste(g, self.fs.T("z.weg", name=g["name"]))
            if self.fs.einstellung("weg_melden") and g["einstellungen"].get("scharf"):
                self._melden(g, "m.weg")

    def _da(self, g, s, jetzt):
        if s.weg_gemeldet:
            self._zeitleiste(g, self.fs.T("z.wieder_da", name=g["name"]))
        s.online, s.gesehen, s.fehler_seit, s.weg_gemeldet = True, jetzt, 0.0, False

    def _zelt(self, g, s, z, jetzt):
        s.zelt = str(z.get("zustand") or "aus")[:20]
        if s.zelt not in ("zu", "offen"):       # lernt, andere Station …: keine Aussage, alter Stand bleibt unbestätigt
            return
        offen = s.zelt == "offen"
        if offen != s.offen:
            erstes_mal, s.offen = s.offen is None, offen
            # nur beim ersten Kontakt gilt die Angabe des Sensors, danach zählt die eigene Uhr
            s.offen_seit = jetzt - (min(max(0, zahl(z.get("seitWechsel"))), 30 * 86400) if erstes_mal else 0) if offen else 0.0
            s.offen_gemeldet = False
            self._messwert(g, self.g_offen, 1 if offen else 0)
            if not erstes_mal:                  # Stand beim Start ist kein neues Ereignis
                self._zeitleiste(g, self.fs.T("z.offen" if offen else "z.zu", name=g["name"]))
                self.fs.ausloesen("zelt_offen" if offen else "zelt_zu", workspace=g.get("workspace"), geraet=g["id"])
            else:
                s.offen_gemeldet = True
        if offen and not s.offen_gemeldet:
            s.offen_gemeldet = self._alarm(g, s, "m.offen", jetzt)
        lang = zahl(self.fs.einstellung("offen_min"))
        if offen and lang > 0 and s.erinnert != s.offen_seit and jetzt - s.offen_seit >= lang * 60:
            s.erinnert = s.offen_seit           # einmal je Öffnung. Erinnerung „vergessen zuzumachen?“ kommt auch unscharf
            self._melden(g, "m.lange_offen", minuten=int((jetzt - s.offen_seit) / 60))

    def _raum(self, g, s, d, jetzt):
        scharf = self.scharf(g, jetzt)
        if scharf and s.war_scharf is False:
            s.scharf_ab = jetzt + RAUSGEHEN     # wer scharf stellt, steht meist noch im Raum
        s.war_scharf = scharf
        roh = zahl(d.get("ereignisse"), None)
        neu = s.zaehler if roh is None else int(roh)    # zählt Bewegungen mit: auch kurze zwischen zwei Abfragen gehen nicht verloren
        verpasst = s.zaehler is not None and neu is not None and neu > s.zaehler
        s.zaehler = neu
        bewegung = d.get("bewegung") is True or verpasst
        wert = max(0.0, min(zahl(d.get("wert")), 1e5))
        s.spitze = max(s.spitze, wert)
        if int(jetzt // 60) != s.minute:
            if s.minute:
                self._messwert(g, self.g_bewegung, round(s.spitze, 1))
            s.minute, s.spitze = int(jetzt // 60), wert
        if bewegung:
            if jetzt - s.bewegung_zuletzt > RUHE_ZEITLEISTE:
                self._zeitleiste(g, self.fs.T("z.bewegung", name=g["name"]))
            if not s.bewegung:
                self.fs.ausloesen("bewegung", workspace=g.get("workspace"), geraet=g["id"])
                s.bewegung_gemeldet = False
            if not s.bewegung_gemeldet and not s.scharf_ab - RAUSGEHEN <= jetzt < s.scharf_ab:    # auch, wenn sie unscharf oder in der Pause begann
                s.bewegung_gemeldet = self._alarm(g, s, "m.bewegung", jetzt)
            s.bewegung_zuletzt = jetzt
        s.bewegung = bewegung

    # --- Melden
    def scharf(self, g, jetzt=None):
        f = self.fs.einstellung
        return bool(g["einstellungen"].get("scharf")) and im_zeitplan(
            f("zeitplan"), f("von"), f("bis"), datetime.fromtimestamp(jetzt) if jetzt else datetime.now())

    def _alarm(self, g, s, text, jetzt):
        """Melden, wenn scharf und die Pause seit der letzten Meldung um ist → ob gemeldet wurde."""
        if not self.scharf(g, jetzt) or 0 <= jetzt - s.alarm_zuletzt < zahl(self.fs.einstellung("pause_min"), 5) * 60:
            return False
        s.alarm_zuletzt = jetzt
        self._melden(g, text)
        return True

    def _melden(self, g, text, **werte):
        self.fs.benachrichtigen(self.fs.T(text + ".titel"), self.fs.T(text, name=g["name"], **werte), workspace=g.get("workspace"))

    def _zeitleiste(self, g, text):
        s, jetzt = self.zustand(g["id"]), time.monotonic()
        if not g.get("workspace") or len(s.eintraege) == s.eintraege.maxlen and jetzt - s.eintraege[0] < 3600:
            return
        s.eintraege.append(jetzt)
        self.fs.zeitleiste(g["workspace"], text)

    def _messwert(self, g, groesse, wert):
        if not g.get("workspace"):
            return
        try:
            self.fs.messwert(g["workspace"], groesse, wert, geraet=g["id"], name=g["name"])
        except Exception as ex:         # noqa: BLE001 – Platte voll, Workspace gerade gelöscht: Melden ist wichtiger
            if time.monotonic() - self.db_fehler > 3600 or not self.db_fehler:
                self.db_fehler = time.monotonic()
                self.fs.melde(f"Messwert nicht gespeichert: {type(ex).__name__}: {str(ex)[:150]}")

    # --- für andere Module
    def zelt_offen(self, workspace):
        """True = mindestens ein Zelt-Sensor dieses Workspace meldet offen, False = alle zu, None = unbekannt."""
        stand = [self.zustand(g["id"]) for g in self.geraete
                 if g.get("workspace") == workspace and g["einstellungen"].get("art") == "zelt"]
        bekannt = [s.offen for s in stand if s.online and s.zelt in ("zu", "offen")]
        return any(bekannt) if bekannt else None
