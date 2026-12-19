# Kern-Modul „steckdosen“ von FloraSpec: Steckdosen – schaltbare WLAN-Steckdosen (Tuya/Smart Life lokal, Shelly, Tasmota) mit
# Lichtplan, Zeitplan, Intervall und Klima-Regel, Strommessung und Verbrauch.
# Läuft wie ein Baustein im gemeinsamen Namensraum (module/README.md, „Kern-Module“). Die Netz-Helfer
# (steckdose_ip_im_lan, _st_http, TuyaFehler) stehen im Kern (bausteine/netzwerk.py), weil Module sie über fs.lan_json nutzen.
#
# Tuya: FloraSpec spricht die Steckdose direkt im WLAN an (Port 6668, Protokoll 3.3/3.4/3.5, AES mit dem „Local
# Key“), ohne Tuya-Cloud und ohne Zusatzpaket. Getestet mit 3.5 (ANTELA Smart Plug EU, Dezember 2026); 3.3/3.4 nach
# Protokollbeschreibung (tinytuya), ungetestet. Den Local Key holt FloraSpec einmalig über den Smart-Life-QR-Login
# (wie Home Assistant: User Code aus der App, QR-Code scannen) – kein Tuya-Entwicklerkonto nötig. Shelly (Gen1 und
# Gen2+) und Tasmota über ihre HTTP-Schnittstelle ohne Passwort – ungetestet.
# Eine Runde alle STECKDOSEN_TAKT Sekunden: Zustand und Strom lesen, Soll nach Modus berechnen, nötigenfalls schalten.
# Schaltet jemand in der App oder am Taster um, lässt FloraSpec das STECKDOSE_FREMD_MIN Minuten so stehen.

STECKDOSEN_TAKT = int(os.environ.get("FLORASPEC_STECKDOSEN_TAKT") or 30)
STECKDOSEN_MAX = 16
TUYA_PORT = int(os.environ.get("FLORASPEC_TUYA_PORT") or 6668)    # Umgebungsvariable nur für Tests
STECKDOSE_TYPEN = ("tuya", "shelly", "tasmota")
STECKDOSE_AUFGABEN = ("licht", "abluft", "umluft", "heizung", "kuehlung", "befeuchter", "entfeuchter", "bewaesserung",
                      "sonstiges")
STECKDOSE_SYMBOL = {"licht": "💡", "abluft": "🌀", "umluft": "🍃", "heizung": "🔥", "kuehlung": "❄", "befeuchter": "💧",
                    "entfeuchter": "🏜", "bewaesserung": "🚿", "sonstiges": "🔌"}
STECKDOSE_MODI = ("hand", "licht", "zeit", "intervall", "klima")
STECKDOSE_GROESSEN = ("temp", "rlf", "vpd", "boden")
STECKDOSE_ZEITEN_MAX = 6
STECKDOSE_FREMD_MIN = 60                     # von Hand umgeschaltet: so lange greift FloraSpec nicht ein
STECKDOSE_SENSOR_ALT_S = 15 * 60             # älter = Sensor gilt als ausgefallen (Klima-Regel)
STECKDOSE_KLIMA_TAKT_S = 60                  # Kamera-/status für die Klima-Regel höchstens so oft holen
STECKDOSE_WEG_RUNDEN = 4                     # so viele Runden nicht erreichbar → Warnung
STECKDOSE_SUCHEN_S = 300                     # nicht erreichbare Tuya-Steckdose: so oft im WLAN neu suchen
STECKDOSE_VERBRAUCH_TAGE = 62
STECKDOSE_STANDARD = {
    "name": "", "typ": "tuya", "adresse": "", "tuya_id": "", "schluessel": "", "version": "", "kamera": "", "aufgabe": "sonstiges",
    "modus": "hand", "hand_an": None, "zeiten": [["06:00", "18:00"]], "iv_an": 15, "iv_aus": 45, "iv_nur_licht": False,
    "kl_groesse": "temp", "kl_richtung": "ueber", "kl_schwelle": 28.0, "kl_abstand": 1.0, "kl_tageszeit": "immer",
    "kl_ausfall": "aus", "min_schalt_min": 2, "max_an_min": 0, "licht_min_w": 0, "uebersteuern_bis": 0,
    "uebersteuern_an": False,
}
STECKDOSEN_ZUSTAND = {}                      # id → {ok, fehler, an, watt, volt, ma, zeit, …} (nur im Speicher)
STECKDOSEN_WECKEN = threading.Event()
_steckdosen_sperre = threading.Lock()
_st_klima_cache = {}                         # Kamera-id → (zeit, werte)
_st_suche = {"zeit": 0.0, "noetig": False}   # Suche im WLAN: eine für alle, außerhalb der Schleifen-Sperre
SMARTLIFE = {"laeuft": False, "qr": "", "fehler": "", "geraete": None, "bis": 0, "lauf": 0}
SMARTLIFE_CLIENT = "HA_3y9q4ak7g4ephrvke"   # öffentliche Client-ID der Home-Assistant-Tuya-Integration
SMARTLIFE_SCHEMA = "haauthorize"
SMARTLIFE_HOST = "https://apigw.iotbing.com"
_smartlife_sperre = threading.Lock()


# ------------------------------------------------------------------ Einstellungen
def lade_steckdosen():
    liste = []
    for d in lade_gesamt().get("steckdosen") or []:
        if isinstance(d, dict) and d.get("id"):
            e = {**copy.deepcopy(STECKDOSE_STANDARD), **d}
            e["name"] = str(e.get("name") or e["id"])
            liste.append(e)
    if kamera_grenze() is not None:                 # Rolle auf Workspaces beschränkt: nur deren Steckdosen
        liste = [e for e in liste if e.get("kamera") in KAMERAS]
    return liste


def steckdosen_speichern(aendern):
    """aendern(liste) bekommt die Liste der Steckdosen und ändert sie an Ort und Stelle."""
    with config_sperre:
        roh = lade_gesamt()
        liste = [d for d in roh.get("steckdosen") or [] if isinstance(d, dict) and d.get("id")]
        aendern(liste)
        roh["steckdosen"] = liste
        speichere_gesamt(roh)


def _st_eintrag_aendern(sid, **neu):
    def aendern(liste):
        for d in liste:
            if d["id"] == sid:
                d.update(neu)
    steckdosen_speichern(aendern)


def freie_steckdosen_id(liste):
    n = 1
    while f"s{n}" in {d["id"] for d in liste}:
        n += 1
    return f"s{n}"


STECKDOSEN_SICHERN_S = 300                   # Verbrauch höchstens so oft auf die Platte (schont SD-Karten)
_st_speicher = {"daten": None, "geschrieben": 0.0, "zustand": ""}


def _st_daten():
    """Verbrauch und gemerkter Zustand – im Speicher, beim ersten Mal aus daten/steckdosen.json."""
    if _st_speicher["daten"] is None:
        _st_speicher["daten"] = json_lesen(DATEN / "steckdosen.json", {})
        _st_speicher["zustand"] = json.dumps(_st_speicher["daten"].get("zustand"), sort_keys=True)
    return _st_speicher["daten"]


def _st_daten_schreiben(daten, sofort=True):
    """Sichern: sofort, wenn sich der gemerkte Zustand geändert hat, sonst höchstens alle STECKDOSEN_SICHERN_S."""
    zustand = json.dumps(daten.get("zustand"), sort_keys=True)
    if not sofort and zustand == _st_speicher["zustand"] and time.time() - _st_speicher["geschrieben"] < STECKDOSEN_SICHERN_S:
        return
    json_schreiben(DATEN / "steckdosen.json", daten)
    _st_speicher.update(daten=daten, geschrieben=time.time(), zustand=zustand)


# ------------------------------------------------------------------ Tuya lokal
_TUYA_P55, _TUYA_S55, _TUYA_P66, _TUYA_S66 = 0x55AA, 0xAA55, 0x6699, 0x9966
_TUYA_OHNE_KOPF = {0x0A, 0x10, 0x12, 0x09, 0x03, 0x04, 0x05}
_TUYA_UDP_SCHLUESSEL = hashlib.md5(b"yGAdlopoPVldABfn").digest()


def _tuya_ecb(key, daten, verschl=True):
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
    c = Cipher(algorithms.AES(key), modes.ECB())
    if verschl:
        n = 16 - len(daten) % 16
        e = c.encryptor()
        return e.update(daten + bytes([n]) * n) + e.finalize()
    d = c.decryptor()
    roh = d.update(daten) + d.finalize()
    return roh[:-roh[-1]] if roh and 1 <= roh[-1] <= 16 else roh


def _tuya_ecb_roh(key, daten):
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
    e = Cipher(algorithms.AES(key), modes.ECB()).encryptor()
    return e.update(daten) + e.finalize()


def _tuya_gcm():
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    return AESGCM


class TuyaGeraet:
    """Eine Verbindung zu einer Tuya-Steckdose (je Abfrage neu aufgebaut)."""

    def __init__(self, dev_id, ip, local_key, version="3.5", timeout=5):
        self.id, self.ip, self.key = dev_id, ip, local_key.encode()
        self.version, self.timeout = str(version), timeout
        self.seq, self.sitzung, self.sock = 1, None, None
        self.frist = None                   # Gesamtfrist je Abfrage (time.time()), gesetzt in _anfrage
        if len(self.key) != 16:
            raise TuyaFehler(T("st.fehler_schluessel_laenge"))

    def _packen(self, cmd, nutz):
        v = self.version
        if v == "3.5":
            if cmd not in _TUYA_OHNE_KOPF:
                nutz = b"3.5" + bytes(12) + nutz
            kopf = struct.pack(">IHIII", _TUYA_P66, 0, self.seq, cmd, len(nutz) + 28)
            iv = os.urandom(12)
            daten = kopf + iv + _tuya_gcm()(self.sitzung).encrypt(iv, nutz, kopf[4:]) + struct.pack(">I", _TUYA_S66)
        else:
            key = self.sitzung if v == "3.4" else self.key
            if v == "3.4":
                if cmd not in _TUYA_OHNE_KOPF:
                    nutz = b"3.4" + bytes(12) + nutz
                nutz, ende = _tuya_ecb(key, nutz), 32
            else:
                nutz, ende = _tuya_ecb(key, nutz), 4
                if cmd not in _TUYA_OHNE_KOPF:
                    nutz = v.encode() + bytes(12) + nutz
            roh = struct.pack(">4I", _TUYA_P55, self.seq, cmd, len(nutz) + ende + 4) + nutz
            pruef = (hmac.new(key, roh, hashlib.sha256).digest() if v == "3.4"
                     else struct.pack(">I", zlib.crc32(roh) & 0xFFFFFFFF))
            daten = roh + pruef + struct.pack(">I", _TUYA_S55)
        self.seq += 1
        return daten

    def _genau(self, n):
        puffer = b""
        while len(puffer) < n:
            # Gesamtfrist statt nur Frist je recv(): ein (bösartiges) Gerät, das alle paar Sekunden ein Byte schickt,
            # hielte sonst die Steckdosen-Schleife (und mit ihrer Sperre auch Schalten/Entfernen im Browser) ewig fest
            if self.frist is not None:
                rest = self.frist - time.time()
                if rest <= 0:
                    raise socket.timeout()
                self.sock.settimeout(min(rest, self.timeout))
            teil = self.sock.recv(n - len(puffer))
            if not teil:
                raise TuyaFehler(T("st.fehler_getrennt"))
            puffer += teil
        return puffer

    def _empfangen(self):
        """→ (cmd, Klartext) des nächsten Rahmens."""
        anfang = self._genau(4)
        if anfang == struct.pack(">I", _TUYA_P66):
            rest = self._genau(14)
            _, _, cmd, laenge = struct.unpack(">HIII", rest)
            if laenge > 65536:
                raise TuyaFehler(T("st.fehler_antwort"))
            koerper = self._genau(laenge + 4)
            try:
                klar = _tuya_gcm()(self.sitzung or self.key).decrypt(koerper[:12], koerper[12:laenge], rest)
            except Exception:
                raise TuyaFehler(T("st.fehler_schluessel")) from None
            return cmd, klar
        if anfang != struct.pack(">I", _TUYA_P55):
            raise TuyaFehler(T("st.fehler_antwort"))
        _, cmd, laenge = struct.unpack(">3I", self._genau(12))
        if laenge > 65536:
            raise TuyaFehler(T("st.fehler_antwort"))
        koerper = self._genau(laenge)
        nutz = koerper[4:-(36 if self.version == "3.4" else 8)]          # Rückgabecode und Prüfsumme weg
        if nutz[:3] in (b"3.3", b"3.2", b"3.1"):
            nutz = nutz[15:]
        if self.version == "3.4" or (nutz and nutz[:1] != b"{"):
            try:
                nutz = _tuya_ecb(self.sitzung if self.version == "3.4" else self.key, nutz, verschl=False)
            except ValueError:
                raise TuyaFehler(T("st.fehler_schluessel")) from None
        return cmd, nutz

    def _verbinden(self):
        self.sock = socket.create_connection((self.ip, TUYA_PORT), timeout=self.timeout)
        self.seq = 1
        if self.version in ("3.4", "3.5"):
            self.sitzung = self.key
            n_lokal = os.urandom(16)
            self.sock.sendall(self._packen(0x03, n_lokal))
            cmd, antw = self._empfangen()
            if len(antw) > 48 and antw[:4] == bytes(4):
                antw = antw[4:]
            if cmd != 0x04 or len(antw) < 48:
                raise TuyaFehler(T("st.fehler_aushandeln"))
            n_fern = antw[:16]
            if not hmac.compare_digest(antw[16:48], hmac.new(self.key, n_lokal, hashlib.sha256).digest()):
                raise TuyaFehler(T("st.fehler_schluessel"))
            self.sock.sendall(self._packen(0x05, hmac.new(self.key, n_fern, hashlib.sha256).digest()))
            x = bytes(a ^ b for a, b in zip(n_lokal, n_fern))
            self.sitzung = (_tuya_ecb_roh(self.key, x) if self.version == "3.4"
                            else _tuya_gcm()(self.key).encrypt(n_lokal[:12], x, None)[:16])

    @staticmethod
    def _json(klar):
        i = klar.find(b"{")
        if i < 0:
            return None
        try:
            j = json.loads(klar[i:klar.rfind(b"}") + 1])
        except ValueError:
            return None
        if not isinstance(j, dict):
            return None
        if "dps" not in j and isinstance(j.get("data"), dict):
            j["dps"] = j["data"].get("dps") or {}
        return j

    def _anfrage(self, cmd, nutz, fertig):
        """Schickt den Befehl und sammelt die dps aller Antworten, bis fertig(dps) stimmt."""
        try:
            self.frist = time.time() + 2 * self.timeout          # Verbinden + Aushandeln + Antworten zusammen
            self._verbinden()
            self.sock.sendall(self._packen(cmd, json.dumps(nutz, separators=(",", ":")).encode()))
            dps, ende = {}, time.time() + self.timeout
            while time.time() < ende:
                _, klar = self._empfangen()
                j = self._json(klar)
                if j and isinstance(j.get("dps"), dict):
                    dps.update(j["dps"])
                if fertig(dps):
                    return dps
            raise TuyaFehler(T("st.fehler_keine_antwort"))
        except socket.timeout:
            raise TuyaFehler(T("st.fehler_keine_antwort")) from None
        finally:
            self.schliessen()

    def schliessen(self):
        if self.sock:
            try:
                self.sock.close()
            except OSError:
                pass
        self.sock = None

    def status(self):
        if self.version in ("3.4", "3.5"):
            return self._anfrage(0x10, {}, lambda d: "1" in d)
        t = str(int(time.time()))
        return self._anfrage(0x0A, {"gwId": self.id, "devId": self.id, "uid": self.id, "t": t}, lambda d: "1" in d)

    def setzen(self, an):
        t = int(time.time())
        if self.version in ("3.4", "3.5"):
            return self._anfrage(0x0D, {"protocol": 5, "t": t, "data": {"dps": {"1": bool(an)}}}, lambda d: "1" in d)
        return self._anfrage(0x07, {"devId": self.id, "uid": self.id, "t": str(t), "dps": {"1": bool(an)}},
                             lambda d: "1" in d)


def tuya_messwerte(dps):
    """dps einer Steckdose → {an, watt, volt, ma} (Strom nur bei Steckdosen mit Messung)."""
    w = {"an": bool(dps.get("1")) if isinstance(dps.get("1"), bool) else None, "watt": None, "volt": None, "ma": None}
    for p_w, p_ma, p_v in (("19", "18", "20"), ("5", "4", "6")):     # neue Belegung, ältere Steckdosen
        if isinstance(dps.get(p_w), (int, float)) and isinstance(dps.get(p_v), (int, float)):
            w.update(watt=dps[p_w] / 10, volt=dps[p_v] / 10,
                     ma=dps[p_ma] if isinstance(dps.get(p_ma), (int, float)) else None)
            break
    return w


def tuya_udp_lesen(daten):
    """Rundruf einer Tuya-Steckdose (Port 6666/6667/7000) → dict mit gwId, ip, version – oder None."""
    try:
        if daten[:4] == struct.pack(">I", _TUYA_P66):
            _, _, _, laenge = struct.unpack(">HIII", daten[4:18])
            koerper = daten[18:18 + laenge]
            klar = _tuya_gcm()(_TUYA_UDP_SCHLUESSEL).decrypt(koerper[:12], koerper[12:laenge], daten[4:18])
        elif daten[:4] == struct.pack(">I", _TUYA_P55):
            nutz = daten[20:-8]
            klar = nutz if nutz[:1] == b"{" else _tuya_ecb(_TUYA_UDP_SCHLUESSEL, nutz, verschl=False)
        else:
            return None
        i = klar.find(b"{")
        j = json.loads(klar[i:klar.rfind(b"}") + 1])
        return j if isinstance(j, dict) and j.get("gwId") and j.get("ip") else None
    except Exception:
        return None


def _st_ipv4(text):
    try:
        return isinstance(ipaddress.ip_address(text), ipaddress.IPv4Address)
    except ValueError:
        return False


def tuya_suchen(dauer=12):
    """Lauscht dauer Sekunden auf Rundrufe von Tuya-Geräten im WLAN → {gwId: {"ip", "version"}}."""
    gefunden = {}
    socks = []
    for port in (6666, 6667, 7000):
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
            s.bind(("", port))
            s.setblocking(False)
            socks.append(s)
        except OSError:
            s.close()
    if not socks:
        raise TuyaFehler(T("st.fehler_suche_port"))
    try:
        # Geräte mit 3.5 antworten auf eine Anfrage an Port 7000 sofort (sonst kommt der Rundruf alle paar Sekunden)
        anfrage = json.dumps({"from": "app", "ip": ""}).encode()
        kopf = struct.pack(">IHIII", _TUYA_P66, 0, 0, 0x25, len(anfrage) + 28)
        iv = os.urandom(12)
        paket = kopf + iv + _tuya_gcm()(_TUYA_UDP_SCHLUESSEL).encrypt(iv, anfrage, kopf[4:]) + struct.pack(">I", _TUYA_S66)
        try:
            socks[0].sendto(paket, ("255.255.255.255", 7000))
        except OSError:
            pass
        ende = time.time() + dauer
        while time.time() < ende:
            bereit, _, _ = select.select(socks, [], [], 0.5)
            for s in bereit:
                try:
                    daten, absender = s.recvfrom(4096)
                except OSError:
                    continue
                j = tuya_udp_lesen(daten)
                # Der Schlüssel der Rundrufe ist öffentlich: jeder im WLAN kann „Gerät X ist jetzt unter Adresse Y“
                # rufen. Darum zählt nur, was ein Gerät über sich selbst sagt (Absender = gemeldete IPv4-Adresse) –
                # sonst ließe sich die Steckdose auf beliebige Adressen/Namen (auch im Internet) umbiegen.
                if j and str(j["ip"]) == absender[0] and _st_ipv4(absender[0]):
                    gefunden[str(j["gwId"])] = {"ip": str(j["ip"]), "version": str(j.get("version") or "3.3")}
    finally:
        for s in socks:
            s.close()
    return gefunden


# ------------------------------------------------------------------ Shelly / Tasmota (HTTP, ungetestet)
def shelly_gen(adresse):
    j = _st_http(adresse, "/shelly")
    return int(j.get("gen") or 1) if isinstance(j, dict) else 1


def steckdose_lesen(d):
    """Zustand und Strom einer Steckdose → {an, watt, volt, ma}. TuyaFehler/OSError/ValueError bei Problemen."""
    typ = d.get("typ")
    if typ == "tuya":
        if not d.get("adresse") or not d.get("schluessel"):
            raise TuyaFehler(T("st.fehler_unvollstaendig"))
        return tuya_messwerte(TuyaGeraet(d["tuya_id"], d["adresse"], d["schluessel"], d.get("version") or "3.5").status())
    if typ == "shelly":
        if shelly_gen(d["adresse"]) >= 2:
            j = _st_http(d["adresse"], "/rpc/Switch.GetStatus?id=0")
            a = j.get("current")
            return {"an": bool(j.get("output")), "watt": j.get("apower"), "volt": j.get("voltage"),
                    "ma": round(a * 1000) if isinstance(a, (int, float)) else None}
        j = _st_http(d["adresse"], "/status")
        relais = (j.get("relays") or [{}])[0]
        meter = (j.get("meters") or [{}])[0]
        return {"an": bool(relais.get("ison")), "watt": meter.get("power"), "volt": None, "ma": None}
    if typ == "tasmota":
        j = _st_http(d["adresse"], "/cm?cmnd=Power")
        an = j.get("POWER", j.get("POWER1"))
        e = (_st_http(d["adresse"], "/cm?cmnd=Status%208").get("StatusSNS") or {}).get("ENERGY") or {}
        a = e.get("Current")
        return {"an": str(an).upper() == "ON", "watt": e.get("Power"), "volt": e.get("Voltage"),
                "ma": round(a * 1000) if isinstance(a, (int, float)) else None}
    raise ValueError(T("st.fehler_typ"))


def steckdose_setzen(d, an):
    typ = d.get("typ")
    if typ == "tuya":
        TuyaGeraet(d["tuya_id"], d["adresse"], d["schluessel"], d.get("version") or "3.5").setzen(an)
    elif typ == "shelly":
        if shelly_gen(d["adresse"]) >= 2:
            _st_http(d["adresse"], f"/rpc/Switch.Set?id=0&on={'true' if an else 'false'}")
        else:
            _st_http(d["adresse"], f"/relay/0?turn={'on' if an else 'off'}")
    elif typ == "tasmota":
        _st_http(d["adresse"], f"/cm?cmnd=Power%20{'On' if an else 'Off'}")
    else:
        raise ValueError(T("st.fehler_typ"))


def tuya_version_finden(d):
    """Unbekannte Protokollversion: der Reihe nach probieren → Version oder None."""
    for v in ("3.5", "3.4", "3.3"):
        try:
            TuyaGeraet(d["tuya_id"], d["adresse"], d["schluessel"], v, timeout=3).status()
            return v
        except (TuyaFehler, OSError, ValueError):
            continue
    return None


# ------------------------------------------------------------------ Soll-Zustand
def _st_minuten(text):
    m = re.fullmatch(r"([01]?[0-9]|2[0-3]):([0-5][0-9])", str(text or ""), re.ASCII)
    return int(m.group(1)) * 60 + int(m.group(2)) if m else None


def _st_im_fenster(m, an, aus):
    if an == aus:
        return True
    return an <= m < aus if an < aus else (m >= an or m < aus)


def steckdose_soll(d, jetzt, ist, kam_cfg=None, werte=None):
    """Was die Steckdose jetzt sein soll → (True/False/None, Grund). None = nicht eingreifen.
    kam_cfg: Einstellungen der zugeordneten Kamera (Lichtplan, Tageszeit); werte: {groesse: (wert, alter_s)}."""
    if float(d.get("uebersteuern_bis") or 0) > jetzt.timestamp():
        return bool(d.get("uebersteuern_an")), "uebersteuert"
    modus = d.get("modus")
    m = jetzt.hour * 60 + jetzt.minute
    if modus == "hand":
        return (None, "hand") if d.get("hand_an") is None else (bool(d["hand_an"]), "hand")
    if modus == "licht":
        plan = licht_plan(kam_cfg) if kam_cfg else None
        if not plan:
            return None, "kein_plan"
        return _st_im_fenster(m, *plan), "licht"
    if modus == "zeit":
        for an, aus in d.get("zeiten") or []:
            a, b = _st_minuten(an), _st_minuten(aus)
            if a is not None and b is not None and _st_im_fenster(m, a, b):
                return True, "zeit"
        return False, "zeit"
    if modus == "intervall":
        if d.get("iv_nur_licht") and kam_cfg and tageszeit(kam_cfg, jetzt) == "nacht":
            return False, "nacht"
        an_min, aus_min = max(1, int(d.get("iv_an") or 1)), max(0, int(d.get("iv_aus") or 0))
        return int(jetzt.timestamp() // 60) % (an_min + aus_min) < an_min, "intervall"
    if modus == "klima":
        tz = d.get("kl_tageszeit") or "immer"
        if tz != "immer" and kam_cfg and tageszeit(kam_cfg, jetzt) not in (tz, None):
            return False, "tageszeit"
        wert, alter = (werte or {}).get(d.get("kl_groesse"), (None, None))
        if wert is None or alter is None or alter > STECKDOSE_SENSOR_ALT_S:
            ausfall = d.get("kl_ausfall") or "aus"
            return (None if ausfall == "halten" else ausfall == "an"), "sensor_fehlt"
        s, abstand = float(d.get("kl_schwelle")), abs(float(d.get("kl_abstand") or 0))
        if d.get("kl_richtung") == "unter":
            if wert <= s:
                return True, "klima"
            if wert >= s + abstand:
                return False, "klima"
        else:
            if wert >= s:
                return True, "klima"
            if wert <= s - abstand:
                return False, "klima"
        return ist, "klima_halten"
    return None, ""


def steckdose_klimawerte(kam):
    """Aktuelle Werte der Kamera für die Klima-Regel: {groesse: (wert, alter_s)} – höchstens jede Minute frisch geholt,
    sonst (Kamera beschäftigt/weg) die zuletzt gemerkten Werte mit ihrem Alter."""
    jetzt = time.time()
    alt = _st_klima_cache.get(kam.id)
    if alt and jetzt - alt[0] < STECKDOSE_KLIMA_TAKT_S:
        return {k: (v, a + jetzt - alt[0]) for k, (v, a) in alt[1].items()}

    def holen():
        c = lade_config()
        if P().foto_sperre.acquire(timeout=2):          # nicht mitten in eine Aufnahme; sonst gemerkte Werte
            try:
                kamera_info_merken(json.loads(kamera_anfrage(c, "/status", 8)))
            except Exception:
                pass
            finally:
                P().foto_sperre.release()
        info = kamera_info()
        try:
            alter = max(0.0, (datetime.now() - datetime.fromisoformat(info.get("zeit") or "")).total_seconds())
        except ValueError:
            return {}
        werte = {}
        t, h = sensor_wert(info, "temp"), sensor_wert(info, "rlf")
        if t is not None and h is not None:
            t, h = sensor_abgleich(c, t, h)
            werte.update(temp=(t, alter), rlf=(h, alter), vpd=(vpd_berechnen(t, h, c.get("blatt_abweichung", 2.0)), alter))
        if info.get("boden_da") and isinstance(info.get("boden_mv"), int):
            pr = boden_prozent(c, info["boden_mv"])
            if pr is not None:
                werte["boden"] = (pr, alter)
        return werte
    werte = mit_kamera(kam, holen)
    _st_klima_cache[kam.id] = (jetzt, werte)
    return werte


# ------------------------------------------------------------------ Schleife
def _st_warnen(d, schluessel, **werte):
    kam = KAMERAS.get(d.get("kamera") or "")
    werte = dict(werte, name=d.get("name") or d["id"])
    if kam:
        mit_kamera(kam, warnen, "steckdose", schluessel, werte)
    else:
        melde(f"WARNUNG: {T(schluessel + '.titel', **werte)} – {T(schluessel + '.text', **werte)}")
        benachrichtigen_allgemein(T(schluessel + ".titel", **werte), T(schluessel + ".text", **werte), "steckdose")


def _st_verbrauch_dazu(daten, sid, wh):
    tag = date.today().isoformat()
    v = daten.setdefault("verbrauch", {}).setdefault(sid, {})
    v[tag] = round(float(v.get(tag) or 0) + wh, 3)
    grenze = (date.today() - timedelta(days=STECKDOSE_VERBRAUCH_TAGE)).isoformat()
    for t in [t for t in v if t < grenze]:
        del v[t]


def steckdose_runde_eine(d, jetzt, daten):
    """Eine Steckdose: lesen, Verbrauch, fremdes Umschalten erkennen, Soll berechnen, schalten, Warnungen."""
    if d["id"] not in STECKDOSEN_ZUSTAND:                 # nach einem Neustart: „an seit“ und Höchstdauer-Sperre zurück
        gemerkt = (daten.get("zustand") or {}).get(d["id"]) or {}
        STECKDOSEN_ZUSTAND[d["id"]] = {"fehlversuche": 0, **{k: gemerkt[k] for k in ("an_seit", "max_sperre") if k in gemerkt}}
    z = STECKDOSEN_ZUSTAND[d["id"]]
    ts = jetzt.timestamp()
    try:
        w = steckdose_lesen(d)
    except (TuyaFehler, OSError, ValueError, json.JSONDecodeError) as e:
        z.update(ok=False, fehler=str(e)[:200])
        z["fehlversuche"] = z.get("fehlversuche", 0) + 1
        if z["fehlversuche"] == STECKDOSE_WEG_RUNDEN:
            _st_warnen(d, "warnung.steckdose_weg", fehler=z["fehler"])
        if d.get("typ") == "tuya":
            _st_suche["noetig"] = True
        return
    if z.get("fehlversuche", 0) >= STECKDOSE_WEG_RUNDEN:
        melde(f"Steckdose {d['name']} wieder erreichbar")
    letzte = z.get("zeit")
    if letzte and isinstance(w.get("watt"), (int, float)):
        _st_verbrauch_dazu(daten, d["id"], w["watt"] * min(ts - letzte, 3 * STECKDOSEN_TAKT) / 3600)
    war_an = z.get("an")
    z.update(ok=True, fehler="", fehlversuche=0, zeit=ts, **w)
    ist = w["an"]
    if ist and not war_an and not z.get("an_seit"):
        z["an_seit"] = ts
    elif not ist:
        z.pop("an_seit", None)
    # in der App oder am Taster umgeschaltet?
    befohlen = z.get("befohlen")
    if befohlen is not None and ist is not None and ist != befohlen and ts - z.get("befohlen_zeit", 0) >= 1:
        z["fremd_bis"] = ts + STECKDOSE_FREMD_MIN * 60
        z["befohlen"] = ist
        melde(f"Steckdose {d['name']} wurde außerhalb von FloraSpec {'ein' if ist else 'aus'}geschaltet – "
              f"FloraSpec lässt sie {STECKDOSE_FREMD_MIN} Minuten so")
    kam = KAMERAS.get(d.get("kamera") or "")
    kam_cfg = mit_kamera(kam, lade_config) if kam else None
    werte = steckdose_klimawerte(kam) if kam and d.get("modus") == "klima" else None
    soll, grund = steckdose_soll(d, jetzt, ist, kam_cfg, werte)
    z["grund"] = grund
    if z.get("fremd_bis", 0) > ts and grund != "uebersteuert":
        soll = None
        z["grund"] = "fremd"
    # Sicherheit: höchstens max_an_min am Stück an (z. B. Pumpe)
    max_an = int(d.get("max_an_min") or 0)
    if max_an and soll:
        if z.get("max_sperre") or (ist and ts - z.get("an_seit", ts) > max_an * 60):
            if not z.get("max_sperre"):
                _st_warnen(d, "warnung.steckdose_max", minuten=max_an)
            z["max_sperre"] = True
            soll, z["grund"] = False, "max"
    elif soll is False:
        z["max_sperre"] = False
    if soll is not None and ist is not None and soll != ist:
        min_s = int(d.get("min_schalt_min") or 0) * 60 if grund in ("klima", "sensor_fehlt") else 0
        if ts - z.get("schalt_zeit", 0) >= min_s:
            try:
                steckdose_setzen(d, soll)
                z["schalt_zeit"] = ts
                neu = steckdose_lesen(d)["an"]                  # folgt sie wirklich (Kindersicherung, Taster gesperrt)?
                z.update(befohlen=neu, befohlen_zeit=ts, an=neu)
                if neu != soll:
                    z.update(ok=False, fehler=T("st.folgt_nicht"))
                    melde(f"Steckdose {d['name']}: folgt dem Schaltbefehl nicht")
                else:
                    if soll:
                        z["an_seit"] = ts
                    else:
                        z.pop("an_seit", None)
                    melde(f"Steckdose {d['name']} {'ein' if soll else 'aus'} ({T('st.grund.' + (z['grund'] or 'hand'))})")
            except (TuyaFehler, OSError, ValueError, TypeError, KeyError) as e:
                z.update(ok=False, fehler=str(e)[:200])
                melde(f"Steckdose {d['name']}: Schalten ging nicht: {e}")
    elif befohlen is None and ist is not None:
        z.update(befohlen=ist, befohlen_zeit=ts)
    # Lampe an, braucht aber kaum Strom?
    min_w = float(d.get("licht_min_w") or 0)
    if min_w and z.get("an") and isinstance(z.get("watt"), (int, float)) and ts - z.get("an_seit", ts) > 60:
        if z["watt"] < min_w:
            z["wenig_strom"] = z.get("wenig_strom", 0) + 1
            if z["wenig_strom"] == 3:
                _st_warnen(d, "warnung.steckdose_strom", watt=f'{z["watt"]:g}', min=f"{min_w:g}")
        else:
            z["wenig_strom"] = 0


def steckdosen_runde(nur_id=None):
    jetzt = datetime.now()
    with _steckdosen_sperre:
        daten = _st_daten()
        for d in lade_steckdosen():
            if nur_id and d["id"] != nur_id:
                continue
            try:
                steckdose_runde_eine(d, jetzt, daten)
            except Exception as e:                       # eine kaputte Steckdose darf die anderen nicht aufhalten
                melde(f"Steckdose {d.get('name')}: {e}")
            z = STECKDOSEN_ZUSTAND.get(d["id"], {})
            daten.setdefault("zustand", {})[d["id"]] = {k: z[k] for k in ("an_seit", "max_sperre") if z.get(k)}
        _st_daten_schreiben(daten, sofort=False)


def steckdosen_schleife():
    while True:
        try:
            if lade_steckdosen():
                steckdosen_runde()
                if _st_suche["noetig"] and time.time() - _st_suche["zeit"] > STECKDOSE_SUCHEN_S:
                    _st_suche.update(noetig=False, zeit=time.time())
                    steckdosen_neu_suchen()
        except Exception as e:                           # die Schleife darf nie sterben
            melde(f"Steckdosen: {e}")
        STECKDOSEN_WECKEN.wait(STECKDOSEN_TAKT)
        STECKDOSEN_WECKEN.clear()


def steckdosen_neu_suchen():
    """Tuya-Steckdosen im WLAN suchen und geänderte IP-Adressen/Versionen eintragen → Anzahl gefundener eigener."""
    tuya = [d for d in lade_steckdosen() if d.get("typ") == "tuya" and d.get("tuya_id")]
    if not tuya:
        return 0
    gefunden = tuya_suchen()
    neu = {}
    for d in tuya:
        g = gefunden.get(d["tuya_id"])
        if not g:
            continue
        # Protokoll nur nach oben (Firmware-Update der Steckdose), nie zurück auf das schwächere 3.3: ein gefälschter
        # Rundruf könnte sonst FloraSpec dazu bringen, unverschlüsselte Antworten ohne Schlüssel zu glauben
        alt_v = d.get("version") if d.get("version") in ("3.3", "3.4", "3.5") else ""
        version = g["version"] if g["version"] in ("3.3", "3.4", "3.5") and g["version"] >= alt_v else alt_v
        if g["ip"] != d.get("adresse") or version != d.get("version"):
            neu[d["id"]] = {"ip": g["ip"], "version": version}

    def aendern(liste):
        for d in liste:
            if d["id"] in neu:
                d.update(adresse=neu[d["id"]]["ip"], version=neu[d["id"]]["version"])
    if neu:
        steckdosen_speichern(aendern)
        for d in tuya:
            if d["id"] in neu:
                melde(f"Steckdose {d['name']}: jetzt {neu[d['id']]['ip']} (Protokoll {neu[d['id']]['version']})")
    return sum(1 for d in tuya if d["tuya_id"] in gefunden)


# ------------------------------------------------------------------ Smart Life (Local Keys holen)
def _sl_zufall(n):
    zeichen = "ABCDEFGHJKMNPQRSTWXYZabcdefhijkmnprstwxyz2345678"
    return "".join(secrets.choice(zeichen) for _ in range(n))


def _sl_json(url, methode="GET", kopf=None, timeout=20):
    anfrage = urllib.request.Request(url, method=methode, headers=dict(kopf or {}, **{"User-Agent": "floraspec"}))
    with urllib.request.urlopen(anfrage, timeout=timeout) as r:
        return json.loads(r.read(4 * 1024 * 1024))


def _sl_anfrage(endpunkt, token, pfad, params=None):
    """Signierte Anfrage an die Smart-Life-Schnittstelle (wie tuya-device-sharing-sdk), Antwort entschlüsselt."""
    AESGCM = _tuya_gcm()
    rid = str(uuid.uuid4())
    hash_key = hashlib.md5((rid + token["refresh_token"]).encode()).hexdigest()
    geheim = hmac.new(rid.encode(), hash_key.encode(), hashlib.sha256).hexdigest()[:16].encode()
    query = ""
    url = endpunkt.rstrip("/") + pfad
    if params:
        nonce = _sl_zufall(12).encode()
        klar = json.dumps(params, separators=(",", ":")).encode()
        query = (base64.b64encode(nonce) + base64.b64encode(AESGCM(geheim).encrypt(nonce, klar, None))).decode()
        url += "?" + urllib.parse.urlencode({"encdata": query})
    kopf = {"X-appKey": SMARTLIFE_CLIENT, "X-requestId": rid, "X-sid": "", "X-time": str(int(time.time() * 1000)),
            "X-token": token["access_token"]}
    zeichen = "||".join(f"{k}={kopf[k]}" for k in ("X-appKey", "X-requestId", "X-sid", "X-time", "X-token") if kopf[k])
    kopf["X-sign"] = hmac.new(hash_key.encode(), (zeichen + query).encode(), hashlib.sha256).hexdigest()
    antw = _sl_json(url, kopf=kopf)
    if not antw.get("success"):
        raise ValueError(T("st.sl_fehler", grund=str(antw.get("msg") or antw.get("code"))[:200]))
    erg = antw.get("result")
    if isinstance(erg, str) and erg:
        roh = base64.b64decode(erg)
        erg = json.loads(AESGCM(geheim).decrypt(roh[:12], roh[12:], None))
    return erg


def smartlife_starten(user_code):
    """QR-Code holen; ein Hintergrund-Thread wartet auf den Scan und lädt danach die Geräte."""
    if not re.fullmatch(r"[A-Za-z0-9]{4,32}", user_code or ""):
        raise ValueError(T("st.sl_code_ungueltig"))
    with _smartlife_sperre:
        if SMARTLIFE["laeuft"]:
            raise ValueError(T("st.sl_laeuft"))
        try:
            antw = _sl_json(f"{SMARTLIFE_HOST}/v1.0/m/life/home-assistant/qrcode/tokens?" + urllib.parse.urlencode(
                {"clientid": SMARTLIFE_CLIENT, "usercode": user_code, "schema": SMARTLIFE_SCHEMA}), methode="POST")
        except (OSError, ValueError) as e:
            raise ValueError(T("st.sl_netz", grund=e)) from None
        if not antw.get("success"):
            raise ValueError(T("st.sl_fehler", grund=str(antw.get("msg") or antw.get("code"))[:200]))
        qr = antw["result"]["qrcode"]
        SMARTLIFE.update(laeuft=True, qr=f"tuyaSmart--qrLogin?token={qr}", fehler="", geraete=None,
                         bis=time.time() + 300, lauf=SMARTLIFE["lauf"] + 1)
        lauf = SMARTLIFE["lauf"]
    threading.Thread(target=_smartlife_warten, args=(qr, user_code, lauf), daemon=True, name="smartlife").start()


def _smartlife_warten(qr, user_code, lauf=0):
    aktuell = lambda: SMARTLIFE["lauf"] == lauf          # abgebrochen und neu gestartet: dieser Faden ist überholt
    try:
        while time.time() < SMARTLIFE["bis"] and SMARTLIFE["laeuft"] and aktuell():
            time.sleep(3)
            try:
                antw = _sl_json(f"{SMARTLIFE_HOST}/v1.0/m/life/home-assistant/qrcode/tokens/{urllib.parse.quote(qr)}?"
                                + urllib.parse.urlencode({"clientid": SMARTLIFE_CLIENT, "usercode": user_code}))
            except (OSError, ValueError):       # kurzer Netzaussetzer: weiter warten statt den Login abzubrechen
                continue
            if isinstance(antw, dict) and antw.get("success"):
                info = antw.get("result") or {}
                break
        else:
            if SMARTLIFE["laeuft"] and aktuell():
                SMARTLIFE.update(laeuft=False, fehler=T("st.sl_zeit"), qr="")
            return
        if not str(info.get("endpoint") or "").startswith("https://"):
            raise ValueError("endpoint")
        token = {"access_token": info["access_token"], "refresh_token": info["refresh_token"]}
        geraete = []
        for heim in _sl_anfrage(info["endpoint"], token, "/v1.0/m/life/users/homes") or []:
            for g in _sl_anfrage(info["endpoint"], token, "/v1.0/m/life/ha/home/devices",
                                 {"homeId": str(heim.get("ownerId"))}) or []:
                if g.get("id") and g.get("local_key"):
                    geraete.append({"id": str(g["id"]), "name": steckdose_name(g.get("name")) or str(g["id"])[:40],
                                    "schluessel": str(g["local_key"]), "kategorie": str(g.get("category") or ""),
                                    "produkt": str(g.get("product_name") or "")[:80], "online": bool(g.get("online"))})
        try:
            gefunden = tuya_suchen(10)
        except (TuyaFehler, OSError):
            gefunden = {}
        for g in geraete:
            if g["id"] in gefunden:
                g.update(adresse=gefunden[g["id"]]["ip"], version=gefunden[g["id"]]["version"])
        if not aktuell():
            return
        SMARTLIFE.update(laeuft=False, qr="", geraete=geraete)
        melde(f"Smart Life: {len(geraete)} Gerät(e) gefunden")
    except Exception as e:
        if aktuell():
            SMARTLIFE.update(laeuft=False, qr="", fehler=T("st.sl_fehler", grund=str(e)[:200]))


def smartlife_uebernehmen(form):
    """Angehakte Geräte aus dem Smart-Life-Ergebnis als Steckdosen eintragen (vorhandene: Schlüssel/IP erneuern)."""
    gewaehlt = set(form.get("geraet", []))
    geraete = [g for g in SMARTLIFE.get("geraete") or [] if g["id"] in gewaehlt]
    if not geraete:
        raise ValueError(T("st.sl_nichts"))

    def aendern(liste):
        for g in geraete:
            d = next((x for x in liste if x.get("typ") == "tuya" and x.get("tuya_id") == g["id"]), None)
            if d:
                d.update(schluessel=g["schluessel"], **({"adresse": g["adresse"], "version": g["version"]}
                                                         if g.get("adresse") else {}))
                continue
            if len(liste) >= STECKDOSEN_MAX:
                raise ValueError(T("st.zu_viele", n=STECKDOSEN_MAX))
            aufgabe = "licht" if "licht" in g["name"].lower() or "light" in g["name"].lower() else "sonstiges"
            liste.append({"id": freie_steckdosen_id(liste), "name": g["name"], "typ": "tuya", "tuya_id": g["id"],
                          "schluessel": g["schluessel"], "adresse": g.get("adresse", ""), "version": g.get("version", ""),
                          "aufgabe": aufgabe, "modus": "hand", "produkt": g["produkt"]})
    steckdosen_speichern(aendern)
    SMARTLIFE.update(geraete=None)
    melde(f"Smart Life: {len(geraete)} Steckdose(n) übernommen")
    STECKDOSEN_WECKEN.set()
    return len(geraete)


# ------------------------------------------------------------------ Formulare
def steckdose_name(text):
    """Name ohne Steuerzeichen (Zeilenumbrüche fälschten sonst Protokollzeilen), höchstens 40 Zeichen."""
    return "".join(ch for ch in str(text or "") if unicodedata.category(ch)[0] != "C").strip()[:40]


_ST_ADRESSE = re.compile(r"[A-Za-z0-9][A-Za-z0-9.\-]{0,62}")


def steckdose_neu(form):
    wert = lambda k: form.get(k, [""])[0].strip()
    typ = wert("typ")
    if typ not in STECKDOSE_TYPEN:
        raise ValueError(T("st.fehler_typ"))
    adresse = wert("adresse")
    if adresse and not _ST_ADRESSE.fullmatch(adresse):
        raise ValueError(T("display.adresse_ungueltig"))
    neu = {"typ": typ, "adresse": adresse, "name": steckdose_name(wert("name")) or T("st.standardname"), "modus": "hand",
           "aufgabe": "sonstiges"}
    if typ == "tuya":
        tid, key = wert("tuya_id"), wert("schluessel")
        if not re.fullmatch(r"[A-Za-z0-9]{10,40}", tid):
            raise ValueError(T("st.fehler_id"))
        if len(key.encode()) != 16:
            raise ValueError(T("st.fehler_schluessel_laenge"))
        neu.update(tuya_id=tid, schluessel=key)
        if not adresse:
            g = tuya_suchen().get(tid)
            if not g:
                raise ValueError(T("st.fehler_nicht_gefunden"))
            neu.update(adresse=g["ip"], version=g["version"])
        else:
            neu["version"] = tuya_version_finden({**neu}) or ""
            if not neu["version"]:
                raise ValueError(T("st.fehler_verbindung"))
    elif not adresse:
        raise ValueError(T("display.adresse_ungueltig"))
    else:
        try:
            steckdose_lesen(neu)
        except (OSError, ValueError) as e:
            raise ValueError(T("st.fehler_http", fehler=e)) from None

    def aendern(liste):
        if len(liste) >= STECKDOSEN_MAX:
            raise ValueError(T("st.zu_viele", n=STECKDOSEN_MAX))
        if typ == "tuya" and any(x.get("tuya_id") == neu["tuya_id"] for x in liste):
            raise ValueError(T("st.schon_da"))
        liste.append({"id": freie_steckdosen_id(liste), **neu})
    steckdosen_speichern(aendern)
    melde(f"Steckdose {neu['name']} ({typ}) eingetragen")
    STECKDOSEN_WECKEN.set()


def _st_zahl(form, k, lo, hi, ganz=False):
    roh = form.get(k, [""])[0].strip().replace(",", ".")
    try:
        v = int(roh) if ganz else float(roh)
    except ValueError:
        raise ValueError(T("klima.fehler_zahl")) from None
    if not lo <= v <= hi or (not ganz and not math.isfinite(v)):
        raise ValueError(T("klima.fehler_zahl"))
    return v


def steckdose_einstellungen(form):
    wert = lambda k: form.get(k, [""])[0].strip()
    sid = wert("id")
    alt = next((d for d in lade_steckdosen() if d["id"] == sid), None)
    if not alt:
        raise ValueError(T("st.unbekannt"))
    neu = {"name": steckdose_name(wert("name")) or alt["name"]}
    if wert("kamera") and wert("kamera") not in KAMERAS:
        raise ValueError(T("st.unbekannt"))
    neu["kamera"] = wert("kamera")
    if wert("aufgabe") in STECKDOSE_AUFGABEN:
        neu["aufgabe"] = wert("aufgabe")
    modus = wert("modus")
    if modus not in STECKDOSE_MODI:
        raise ValueError(T("st.fehler_modus"))
    if modus in ("licht",) and not neu["kamera"]:
        raise ValueError(T("st.fehler_kamera_noetig"))
    if modus == "klima" and not neu["kamera"]:
        raise ValueError(T("st.fehler_kamera_noetig"))
    neu["modus"] = modus
    if modus == "hand" and alt["modus"] != "hand":
        neu["hand_an"] = None                           # alter Knopfdruck gilt nicht mehr – bleibt, wie sie ist
    adresse = wert("adresse")
    if adresse and not _ST_ADRESSE.fullmatch(adresse):
        raise ValueError(T("display.adresse_ungueltig"))
    if adresse:
        neu["adresse"] = adresse
    zeiten = []
    for an, aus in zip(form.get("zeit_an", []), form.get("zeit_aus", [])):
        an, aus = an.strip(), aus.strip()
        if not an and not aus:
            continue
        if _st_minuten(an) is None or _st_minuten(aus) is None:
            raise ValueError(T("st.fehler_zeit"))
        zeiten.append([f"{_st_minuten(x) // 60:02d}:{_st_minuten(x) % 60:02d}" for x in (an, aus)])
    if modus == "zeit" and not zeiten:
        raise ValueError(T("st.fehler_zeit"))
    neu["zeiten"] = zeiten[:STECKDOSE_ZEITEN_MAX] or alt["zeiten"]
    neu.update(iv_an=_st_zahl(form, "iv_an", 1, 1440, True), iv_aus=_st_zahl(form, "iv_aus", 0, 1440, True),
               iv_nur_licht="iv_nur_licht" in form)
    if wert("kl_groesse") in STECKDOSE_GROESSEN:
        neu["kl_groesse"] = wert("kl_groesse")
    neu["kl_richtung"] = "unter" if wert("kl_richtung") == "unter" else "ueber"
    neu["kl_schwelle"] = _st_zahl(form, "kl_schwelle", -20, 100)
    neu["kl_abstand"] = _st_zahl(form, "kl_abstand", 0, 50)
    neu["kl_tageszeit"] = wert("kl_tageszeit") if wert("kl_tageszeit") in ("immer", "tag", "nacht") else "immer"
    neu["kl_ausfall"] = wert("kl_ausfall") if wert("kl_ausfall") in ("aus", "an", "halten") else "aus"
    neu.update(min_schalt_min=_st_zahl(form, "min_schalt_min", 0, 120, True),
               max_an_min=_st_zahl(form, "max_an_min", 0, 1440, True),
               licht_min_w=_st_zahl(form, "licht_min_w", 0, 5000))
    _st_eintrag_aendern(sid, **neu)
    STECKDOSEN_ZUSTAND.get(sid, {}).pop("fremd_bis", None)
    STECKDOSEN_WECKEN.set()


def steckdose_schalten(form):
    """Knopf An/Aus: im Modus „von Hand“ der neue Zustand, sonst Übersteuern für die gewählte Zeit."""
    wert = lambda k: form.get(k, [""])[0].strip()
    d = next((x for x in lade_steckdosen() if x["id"] == wert("id")), None)
    if not d:
        raise ValueError(T("st.unbekannt"))
    an = wert("an") == "1"
    if d["modus"] == "hand":
        _st_eintrag_aendern(d["id"], hand_an=an, uebersteuern_bis=0)
    else:
        minuten = _st_zahl(form, "minuten", 1, 24 * 60, True) if wert("minuten") else 60
        _st_eintrag_aendern(d["id"], uebersteuern_bis=time.time() + minuten * 60, uebersteuern_an=an)
    STECKDOSEN_ZUSTAND.get(d["id"], {}).pop("fremd_bis", None)
    steckdosen_runde(d["id"])
    z = STECKDOSEN_ZUSTAND.get(d["id"], {})
    if not z.get("ok"):
        raise ValueError(T("st.nicht_erreicht", fehler=z.get("fehler") or "?"))


def steckdose_automatik(sid):
    _st_eintrag_aendern(sid, uebersteuern_bis=0)
    STECKDOSEN_ZUSTAND.get(sid, {}).pop("fremd_bis", None)
    steckdosen_runde(sid)


def steckdose_entfernen(sid):
    # unter der Sperre der Schleife: eine gerade laufende Runde schriebe sonst ihre alte Kopie (mit dieser Steckdose)
    # zurück, und Verbrauch/Zustand der entfernten Steckdose wären wieder da
    with _steckdosen_sperre:
        steckdosen_speichern(lambda liste: liste.__setitem__(slice(None), [d for d in liste if d["id"] != sid]))
        STECKDOSEN_ZUSTAND.pop(sid, None)
        daten = _st_daten()
        (daten.get("verbrauch") or {}).pop(sid, None)
        (daten.get("zustand") or {}).pop(sid, None)
        _st_daten_schreiben(daten)
    melde(f"Steckdose {sid} entfernt")


# ------------------------------------------------------------------ Seite
def _st_zahl_text(v, n=1):
    return f"{v:.{n}f}".replace(".", "," if SPRACHE["code"] == "de" else ".")


def steckdose_verbrauch(sid, tage=1):
    """Wh der letzten tage Tage (heute zählt mit)."""
    v = (_st_daten().get("verbrauch") or {}).get(sid) or {}
    grenze = (date.today() - timedelta(days=tage - 1)).isoformat()
    return sum(float(x) for t, x in v.items() if t >= grenze)


def steckdose_modus_text(d, kam_namen):
    m = d.get("modus")
    kam = kam_namen.get(d.get("kamera") or "", "")
    if m == "licht":
        return T("st.modus_text.licht", kamera=html.escape(kam))
    if m == "zeit":
        return T("st.modus_text.zeit", zeiten=", ".join(f"{a}–{b}" for a, b in d.get("zeiten") or []))
    if m == "intervall":
        return T("st.modus_text.intervall", an=d["iv_an"], aus=d["iv_aus"]) + (
            " " + T("st.modus_text.nur_licht") if d.get("iv_nur_licht") else "")
    if m == "klima":
        einheit = {"temp": "°C", "rlf": "%", "vpd": "kPa", "boden": "%"}[d["kl_groesse"]]
        return T("st.modus_text.klima_" + d["kl_richtung"], groesse=T("st.groesse." + d["kl_groesse"]),
                 schwelle=_st_zahl_text(float(d["kl_schwelle"]), 2 if d["kl_groesse"] == "vpd" else 1), einheit=einheit,
                 kamera=html.escape(kam))
    return T("st.modus_text.hand")


def _st_zeile(d, kam_namen, darf_einst):
    e = html.escape
    z = STECKDOSEN_ZUSTAND.get(d["id"], {})
    if z.get("ok"):
        zustand_ = ('<span class="plus"><b>● ' + T("st.an") + '</b></span>' if z.get("an")
                    else '<span class="klein"><b>○ ' + T("st.aus") + '</b></span>')
        mess = [f'{_st_zahl_text(z["watt"])} W' if isinstance(z.get("watt"), (int, float)) else "",
                f'{_st_zahl_text(z["volt"])} V' if isinstance(z.get("volt"), (int, float)) else "",
                f'{z["ma"]} mA' if isinstance(z.get("ma"), (int, float)) else ""]
        if isinstance(z.get("watt"), (int, float)):
            mess.append(T("st.heute", kwh=_st_zahl_text(steckdose_verbrauch(d["id"]) / 1000, 2)))
        zustand_ += f' <span class="klein">{" · ".join(x for x in mess if x)}</span>'
    elif z.get("ok") is False:
        zustand_ = f'<span class="minus">⚠ {e(z.get("fehler") or "?")}</span>'
    else:
        zustand_ = f'<span class="klein">{T("st.noch_nicht")}</span>'
    grund = z.get("grund") or ""
    hinweis = ""
    if float(d.get("uebersteuern_bis") or 0) > time.time():
        bis = datetime.fromtimestamp(float(d["uebersteuern_bis"]))
        hinweis = (f'<p style="color:var(--warnung)">✋ {T("st.uebersteuert", zustand=T("st.an") if d.get("uebersteuern_an") else T("st.aus"), bis=f"{bis:%H:%M}")}'
                   f' <form method="post" action="/steckdosen/automatik" style="display:inline;margin:0">'
                   f'<input type="hidden" name="id" value="{e(d["id"])}"><button class="zweit">↩ {T("st.automatik")}</button></form></p>')
    elif grund == "fremd":
        hinweis = f'<p style="color:var(--warnung)">✋ {T("st.fremd", minuten=STECKDOSE_FREMD_MIN)}</p>'
    elif grund in ("kein_plan", "sensor_fehlt", "max"):
        hinweis = f'<p style="color:var(--warnung)">⚠ {T("st.grund_lang." + grund)}</p>'
    knoepfe = ""
    if darf_einst:
        dauer = "" if d["modus"] == "hand" else (
            f'<select name="minuten" style="width:auto">' + "".join(
                f'<option value="{m}"{" selected" if m == 60 else ""}>{T("st.fuer_min", n=m) if m < 60 else T("st.fuer_std", n=m // 60)}</option>'
                for m in (15, 30, 60, 120, 240, 480)) + '</select>')
        knoepfe = (f'<form method="post" action="/steckdosen/schalten" style="display:flex;gap:8px;flex-wrap:wrap;align-items:center;margin:8px 0">'
                   f'<input type="hidden" name="id" value="{e(d["id"])}">'
                   f'<button name="an" value="1">● {T("st.einschalten")}</button>'
                   f'<button name="an" value="0" class="zweit">○ {T("st.ausschalten")}</button>{dauer}'
                   + (f'<span class="klein">{T("st.uebersteuern_hilfe")}</span>' if dauer else "") + '</form>')
    typ_text = {"tuya": "Tuya", "shelly": "Shelly", "tasmota": "Tasmota"}[d["typ"]]
    extra = " · ".join(x for x in (typ_text + (f' {e(d.get("version") or "")}' if d["typ"] == "tuya" else ""),
                                   e(d.get("adresse") or ""), e(d.get("produkt") or "")) if x)
    return f"""<div class="karte" id="steckdose-{e(d["id"])}"><h3 style="margin-top:0">{STECKDOSE_SYMBOL.get(d["aufgabe"], "🔌")} {e(d["name"])}
<span class="klein">· {T("st.aufgabe." + d["aufgabe"])}</span></h3>
<p>{zustand_}</p><p class="klein">{steckdose_modus_text(d, kam_namen)} · {extra}</p>{hinweis}{knoepfe}
{steckdose_formular(d) if darf_pfad("POST", "/steckdosen/speichern") else ""}</div>"""


def steckdose_formular(d):
    e = html.escape
    sel = lambda wert, aktuell: " selected" if wert == aktuell else ""
    kam_opt = f'<option value="">{T("st.keine_kamera")}</option>' + "".join(
        f'<option value="{e(k.id)}"{sel(k.id, d.get("kamera"))}>{e(kamera_name(k))}</option>' for k in KAMERAS.values())
    aufg_opt = "".join(f'<option value="{a}"{sel(a, d["aufgabe"])}>{STECKDOSE_SYMBOL[a]} {T("st.aufgabe." + a)}</option>'
                       for a in STECKDOSE_AUFGABEN)
    modus_opt = "".join(f'<option value="{m}"{sel(m, d["modus"])}>{T("st.modus." + m)}</option>' for m in STECKDOSE_MODI)
    zeiten = (d.get("zeiten") or []) + [["", ""]] * (STECKDOSE_ZEITEN_MAX - len(d.get("zeiten") or []))
    zeit_felder = "".join(
        f'<div style="display:flex;gap:8px;align-items:center"><input type="time" name="zeit_an" value="{e(a)}"> – '
        f'<input type="time" name="zeit_aus" value="{e(b)}"></div>' for a, b in zeiten[:STECKDOSE_ZEITEN_MAX])
    gr_opt = "".join(f'<option value="{g}"{sel(g, d["kl_groesse"])}>{T("st.groesse." + g)}</option>' for g in STECKDOSE_GROESSEN)
    ri_opt = "".join(f'<option value="{r}"{sel(r, d["kl_richtung"])}>{T("st.richtung." + r)}</option>' for r in ("ueber", "unter"))
    tz_opt = "".join(f'<option value="{t}"{sel(t, d["kl_tageszeit"])}>{T("st.tageszeit." + t)}</option>' for t in ("immer", "tag", "nacht"))
    af_opt = "".join(f'<option value="{a}"{sel(a, d["kl_ausfall"])}>{T("st.ausfall." + a)}</option>' for a in ("aus", "an", "halten"))
    sid = e(d["id"])
    zahl = lambda v: f"{float(v):g}"
    return f"""<details><summary>⚙ {T("nav.einstellungen_kurz")}</summary>
<form method="post" action="/steckdosen/speichern" class="st-form"><input type="hidden" name="id" value="{sid}">
<div class="zwei" style="gap:0 12px"><div><label>{T("st.name")}</label><input type="text" name="name" value="{e(d["name"])}" maxlength="40"></div>
<div><label>{T("st.aufgabe_feld")}</label><select name="aufgabe">{aufg_opt}</select></div>
<div><label>{T("st.kamera")}</label><select name="kamera">{kam_opt}</select><div class="klein">{T("st.kamera_hilfe")}</div></div>
<div><label>{T("st.modus_feld")}</label><select name="modus" {bei_ereignis("change", "stModus")}>{modus_opt}</select></div></div>
<div data-modus="zeit"><label>{T("st.zeiten")}</label>{zeit_felder}<div class="klein">{T("st.zeiten_hilfe")}</div></div>
<div data-modus="intervall" class="zwei" style="gap:0 12px"><div><label>{T("st.iv_an")}</label><input type="number" name="iv_an" min="1" max="1440" value="{int(d["iv_an"])}"></div>
<div><label>{T("st.iv_aus")}</label><input type="number" name="iv_aus" min="0" max="1440" value="{int(d["iv_aus"])}"></div>
<div><label><input type="checkbox" name="iv_nur_licht"{" checked" if d.get("iv_nur_licht") else ""}> {T("st.iv_nur_licht")}</label></div></div>
<div data-modus="klima"><div class="zwei" style="gap:0 12px">
<div><label>{T("st.kl_groesse")}</label><select name="kl_groesse">{gr_opt}</select></div>
<div><label>{T("st.kl_richtung")}</label><select name="kl_richtung">{ri_opt}</select></div>
<div><label>{T("st.kl_schwelle")}</label><input type="text" inputmode="decimal" name="kl_schwelle" value="{zahl(d["kl_schwelle"])}"></div>
<div><label>{T("st.kl_abstand")}</label><input type="text" inputmode="decimal" name="kl_abstand" value="{zahl(d["kl_abstand"])}">
<div class="klein">{T("st.kl_abstand_hilfe")}</div></div>
<div><label>{T("st.kl_tageszeit")}</label><select name="kl_tageszeit">{tz_opt}</select></div>
<div><label>{T("st.kl_ausfall")}</label><select name="kl_ausfall">{af_opt}</select></div>
<div><label>{T("st.min_schalt")}</label><input type="number" name="min_schalt_min" min="0" max="120" value="{int(d["min_schalt_min"])}">
<div class="klein">{T("st.min_schalt_hilfe")}</div></div></div></div>
<p data-modus="licht" class="klein">{T("st.licht_hilfe")}</p>
<h4 style="margin-bottom:0">🛡 {T("st.sicherheit")}</h4>
<div class="zwei" style="gap:0 12px"><div><label>{T("st.max_an")}</label><input type="number" name="max_an_min" min="0" max="1440" value="{int(d["max_an_min"])}">
<div class="klein">{T("st.max_an_hilfe")}</div></div>
<div><label>{T("st.licht_min_w")}</label><input type="text" inputmode="decimal" name="licht_min_w" value="{zahl(d["licht_min_w"])}">
<div class="klein">{T("st.licht_min_w_hilfe")}</div></div>
<div><label>{T("st.adresse")}</label><input type="text" name="adresse" value="{e(d.get("adresse") or "")}" maxlength="63">
<div class="klein">{T("st.adresse_hilfe")}</div></div></div>
<p style="display:flex;gap:8px;flex-wrap:wrap"><button>💾 {T("knopf.speichern")}</button>
<button formaction="/steckdosen/loeschen" class="gefahr" data-frage="{e(T("st.loeschen_frage"))}">🗑 {T("st.loeschen")}</button></p>
</form></details>"""


_ST_SKRIPT = SKRIPT + """
function stModus(s){var f=s.form;f.querySelectorAll('[data-modus]').forEach(function(x){x.hidden=x.dataset.modus!==s.value})}
document.querySelectorAll('.st-form select[name=modus]').forEach(stModus);
aktion({stModus:stModus});
</script>"""


def _smartlife_karte():
    e = html.escape
    if SMARTLIFE["laeuft"] and SMARTLIFE["qr"]:
        return (f'<div class="karte" id="smartlife"><h3 style="margin-top:0">📱 {T("st.sl_titel")}</h3>'
                f'<p>{T("st.sl_scannen")}</p><div style="background:#fff;display:inline-block;padding:8px;border-radius:8px">'
                f'{qr_svg(SMARTLIFE["qr"], modul=5)}</div><p class="klein">{T("st.sl_warten")}</p>'
                f'<form method="post" action="/steckdosen/smartlife/abbrechen"><button class="zweit">{T("knopf.abbrechen")}</button></form>'
                + SKRIPT + 'setInterval(function(){fetch("/steckdosen/smartlife.json").then(r=>r.json()).then(j=>{if(!j.laeuft)location.reload()})},3000)</script></div>')
    if SMARTLIFE["laeuft"]:
        return f'<div class="karte"><p>{T("st.sl_laedt")}</p>{SKRIPT}setTimeout(function(){{location.reload()}},3000)</script></div>'
    if SMARTLIFE.get("geraete") is not None:
        vorhanden = {d.get("tuya_id") for d in lade_steckdosen()}
        zeilen = "".join(
            f'<tr><td><input type="checkbox" name="geraet" value="{e(g["id"])}"{" checked" if g["kategorie"] in ("cz", "pc", "kg") else ""}></td>'
            f'<td><b>{e(g["name"])}</b><div class="klein">{e(g["produkt"])}</div></td>'
            f'<td>{e(g.get("adresse") or T("st.sl_nicht_im_wlan"))}</td>'
            f'<td>{"✅ " + T("st.sl_schon_da") if g["id"] in vorhanden else ""}</td></tr>' for g in SMARTLIFE["geraete"])
        return (f'<div class="karte" id="smartlife"><h3 style="margin-top:0">📱 {T("st.sl_titel")}</h3><p>{T("st.sl_ergebnis")}</p>'
                f'<form method="post" action="/steckdosen/smartlife/uebernehmen"><div style="overflow-x:auto"><table>'
                f'<tr><th></th><th>{T("st.name")}</th><th>{T("st.adresse")}</th><th></th></tr>{zeilen}</table></div>'
                f'<p class="klein">{T("st.sl_kategorie_hilfe")}</p>'
                f'<p style="display:flex;gap:8px"><button>✅ {T("st.sl_uebernehmen")}</button>'
                f'<button formaction="/steckdosen/smartlife/abbrechen" class="zweit">{T("knopf.abbrechen")}</button></p></form></div>')
    return ""


def seite_steckdosen(meldung="", fehler=False):
    e = html.escape
    if meldung:
        farbe = "var(--gefahr)" if fehler else "var(--plus)"
        meldung = f'<p style="border-left:4px solid {farbe};padding:6px 10px;background:var(--bg)"><b>{e(meldung)}</b></p>'
    elif SMARTLIFE.get("fehler"):
        meldung = f'<p style="border-left:4px solid var(--gefahr);padding:6px 10px;background:var(--bg)"><b>{e(SMARTLIFE["fehler"])}</b></p>'
        SMARTLIFE["fehler"] = ""
    kopf = (f'<div class="karte"><h2 style="margin-top:0">🔌 {T("st.titel")}</h2>{meldung}<p>{T("st.intro")}</p>'
            f'<p class="klein">{T("st.hinweis_ungetestet")}</p></div>')
    kam_namen = {k.id: kamera_name(k) for k in KAMERAS.values()}
    darf_einst = darf_pfad("POST", "/steckdosen/schalten")
    liste = "".join(_st_zeile(d, kam_namen, darf_einst) for d in lade_steckdosen())
    neu = ""
    if darf_pfad("POST", "/steckdosen/neu"):
        neu = f"""<div class="karte" id="neu"><h3 style="margin-top:0">➕ {T("st.neu")}</h3>
<h4>📱 {T("st.sl_titel")}</h4><p>{T("st.sl_text")}</p>
<form method="post" action="/steckdosen/smartlife/start" style="display:flex;gap:8px;flex-wrap:wrap;align-items:end">
<div><label>{T("st.sl_code")}</label><input type="text" name="user_code" maxlength="32" required autocomplete="off" style="width:14em"></div>
<button>📱 {T("st.sl_start")}</button></form><p class="klein">{T("st.sl_hinweis")}</p>
<details><summary>{T("st.von_hand")}</summary>
<form method="post" action="/steckdosen/neu"><label>{T("st.typ")}</label>
<select name="typ"><option value="tuya">Tuya / Smart Life</option><option value="shelly">Shelly ({T("st.ungetestet")})</option>
<option value="tasmota">Tasmota ({T("st.ungetestet")})</option></select>
<label>{T("st.name")}</label><input type="text" name="name" maxlength="40">
<label>{T("st.adresse")}</label><input type="text" name="adresse" maxlength="63"><div class="klein">{T("st.adresse_neu_hilfe")}</div>
<label>{T("st.tuya_id")}</label><input type="text" name="tuya_id" maxlength="40" autocomplete="off">
<label>{T("st.tuya_schluessel")}</label><input type="password" name="schluessel" maxlength="16" autocomplete="off">
<div class="klein">{T("st.tuya_hand_hilfe")}</div><p><button>➕ {T("st.eintragen")}</button></p></form></details>
<p class="klein">{T("st.china_hinweis")}</p></div>"""
    suchen = (f'<form method="post" action="/steckdosen/suchen"><button class="zweit">🔍 {T("st.suchen")}</button>'
              f' <span class="klein">{T("st.suchen_hilfe")}</span></form>') if lade_steckdosen() and darf_pfad("POST", "/steckdosen/suchen") else ""
    return seite(T("st.titel"), kopf + _smartlife_karte() + liste + (f'<div class="karte">{suchen}</div>' if suchen else "")
                 + neu + _ST_SKRIPT, aktiv="steckdosen")


def steckdosen_post(handler, pfad, form):
    """POST /steckdosen/… – gibt die Antwort des Handlers zurück."""
    wert = lambda k: form.get(k, [""])[0].strip()
    try:
        if wert("id") and not any(d["id"] == wert("id") for d in lade_steckdosen()):
            raise ValueError(T("st.unbekannt"))
        if pfad == "/steckdosen/neu":
            steckdose_neu(form)
            return handler.senden(seite_steckdosen(T("st.eingetragen")))
        if pfad == "/steckdosen/speichern":
            steckdose_einstellungen(form)
            return handler.senden(seite_steckdosen(T("meldung.gespeichert")))
        if pfad == "/steckdosen/schalten":
            steckdose_schalten(form)
        elif pfad == "/steckdosen/automatik":
            steckdose_automatik(wert("id"))
        elif pfad == "/steckdosen/loeschen":
            steckdose_entfernen(wert("id"))
        elif pfad == "/steckdosen/suchen":
            n = steckdosen_neu_suchen()
            STECKDOSEN_WECKEN.set()
            return handler.senden(seite_steckdosen(T("st.gesucht", n=n)))
        elif pfad == "/steckdosen/smartlife/start":
            smartlife_starten(wert("user_code"))
        elif pfad == "/steckdosen/smartlife/abbrechen":
            SMARTLIFE.update(laeuft=False, qr="", geraete=None, fehler="", lauf=SMARTLIFE["lauf"] + 1)
        elif pfad == "/steckdosen/smartlife/uebernehmen":
            n = smartlife_uebernehmen(form)
            return handler.senden(seite_steckdosen(T("st.sl_uebernommen", n=n)))
        else:
            return handler.senden(T("http.nicht_gefunden"), "text/plain; charset=utf-8", 404)
    except (ValueError, TuyaFehler, OSError) as e:
        return handler.senden(seite_steckdosen(str(e), True))
    return handler.weiter("/steckdosen")


def smartlife_status_json():
    return json.dumps({"laeuft": SMARTLIFE["laeuft"]})


aufgabe_anmelden("steckdosen", steckdosen_schleife)       # startet start.py (bausteine/einhaengen.py)


# Adressen (bausteine/einhaengen.py)
route("GET", "/steckdosen", lambda a: seite_steckdosen(), ("kameras", "einstellungen"))
route("GET", "/steckdosen/smartlife.json", lambda a: (smartlife_status_json(), "application/json; charset=utf-8"), "kameras")


def steckdose_diagnose_html(d, kam_namen):
    e = html.escape
    z = STECKDOSEN_ZUSTAND.get(d["id"], {})
    link = (f' <a class="klein-knopf" href="/steckdosen#steckdose-{e(d["id"])}">⚙ {T("geraet.st_oeffnen")}</a>'
            if darf_pfad("GET", "/steckdosen") else "")
    teile = [f'<h3 style="margin-top:0">{STECKDOSE_SYMBOL.get(d["aufgabe"], "🔌")} {e(d["name"])}{link}</h3>']
    zl = []
    if z.get("ok"):
        an = z.get("an")
        zl.append(zeile(T("geraet.st_zustand"), f'<b>{T("st.an") if an else T("st.aus")}</b>'
                        + (f' · {T("geraet.st_an_seit", dauer=dauer_kurz(time.time() - z["an_seit"]))}' if an and z.get("an_seit") else ""),
                        0, T("geraet.stand", zeit=_vor_text(z.get("zeit")))))
    elif z.get("ok") is False:
        zl.append(zeile(T("geraet.st_zustand"), f'<b class="minus">{T("geraet.st_nicht_erreichbar")}</b>',
                        2 if z.get("fehlversuche", 0) >= STECKDOSE_WEG_RUNDEN else 1,
                        e(z.get("fehler") or "?") + " · " + T("geraet.st_fehlversuche", n=int(z.get("fehlversuche") or 0))
                        + (" · " + T("geraet.stand", zeit=_vor_text(z.get("zeit"))) if z.get("zeit") else "")))
    else:
        zl.append(zeile(T("geraet.st_zustand"), T("st.noch_nicht")))
    grund = z.get("grund") or ""
    if float(d.get("uebersteuern_bis") or 0) > time.time():
        bis = datetime.fromtimestamp(float(d["uebersteuern_bis"]))
        zl.append(zeile(T("geraet.st_steuerung"), "✋ " + T("st.uebersteuert", zustand=T("st.an") if d.get("uebersteuern_an") else T("st.aus"),
                                                          bis=f"{bis:%H:%M}"), 1))
    elif grund == "fremd":
        zl.append(zeile(T("geraet.st_steuerung"), "✋ " + T("st.fremd", minuten=STECKDOSE_FREMD_MIN), 1))
    elif grund in ("kein_plan", "sensor_fehlt", "max"):
        zl.append(zeile(T("geraet.st_steuerung"), T("st.grund_lang." + grund), 2 if grund == "max" else 1))
    zl.append(zeile(T("geraet.aufgabe"), e(T("st.aufgabe." + d["aufgabe"])) + " · " + steckdose_modus_text(d, kam_namen)))
    if d.get("kamera"):
        zl.append(zeile(T("st.kamera"), e(kam_namen.get(d["kamera"]) or d["kamera"])))
    typ = {"tuya": "Tuya", "shelly": "Shelly", "tasmota": "Tasmota"}.get(d.get("typ"), "?")
    if d.get("typ") == "tuya":
        typ += " · " + T("geraet.st_protokoll", v=e(d.get("version") or "?"))
    zl.append(zeile(T("geraet.st_geraet"), typ + (f' · {e(d["produkt"])}' if d.get("produkt") else "")))
    zl.append(zeile(T("st.adresse"), e(d.get("adresse") or "–")))
    teile.append(f'<h4>{T("geraet.allgemein")}</h4>' + tabelle(zl))
    # Strom
    zl = []
    if z.get("ok"):
        mess = [f'{_st_zahl_text(z["watt"])} W' if isinstance(z.get("watt"), (int, float)) else "",
                f'{_st_zahl_text(z["volt"])} V' if isinstance(z.get("volt"), (int, float)) else "",
                f'{z["ma"]} mA' if isinstance(z.get("ma"), (int, float)) else ""]
        mess = " · ".join(x for x in mess if x)
        stufe = None
        min_w = float(d.get("licht_min_w") or 0)
        if min_w and z.get("an") and isinstance(z.get("watt"), (int, float)):
            stufe = 2 if z["watt"] < min_w else 0
        zl.append(zeile(T("geraet.st_jetzt"), mess or T("geraet.st_kein_messen"), stufe,
                        T("geraet.st_min_w", w=f"{min_w:g}") if min_w else ""))
    verbrauch = (_st_daten().get("verbrauch") or {}).get(d["id"])
    if verbrauch:
        zl.append(zeile(T("geraet.st_verbrauch"), T("geraet.st_verbrauch_wert",
                                                     heute=_st_zahl_text(steckdose_verbrauch(d["id"], 1) / 1000, 2),
                                                     woche=_st_zahl_text(steckdose_verbrauch(d["id"], 7) / 1000, 2),
                                                     monat=_st_zahl_text(steckdose_verbrauch(d["id"], 30) / 1000, 2))))
    if zl:
        teile.append(f'<h4>{T("geraet.strom")}</h4>' + tabelle(zl))
    # Sicherheit
    zl = []
    max_an = int(d.get("max_an_min") or 0)
    zl.append(zeile(T("st.max_an"), (T("geraet.st_minuten", n=max_an) if max_an else T("geraet.st_keine_grenze"))
                    + (f' · <b>{T("geraet.st_gesperrt")}</b>' if z.get("max_sperre") else ""),
                    2 if z.get("max_sperre") else None))
    teile.append(f'<h4>🛡 {T("st.sicherheit")}</h4>' + tabelle(zl))
    return "".join(teile)


def _steckdosen_geraete():
    kam_namen = {k.id: kamera_name(k) for k in KAMERAS.values()}
    return [{"id": d["id"], "name": d["name"], "symbol": STECKDOSE_SYMBOL.get(d["aufgabe"], "🔌"),
             "html": steckdose_diagnose_html(d, kam_namen)} for d in lade_steckdosen()]


def _nav_steckdosen(m):
    if not _darf("/steckdosen"):
        return ""
    e = html.escape
    st_eintraege = _a("/steckdosen", "🔌 " + T("nav.alle_steckdosen"), m["aktiv"] == "steckdosen") + "".join(
        _a(f"/steckdosen#steckdose-{e(d['id'])}", STECKDOSE_SYMBOL.get(d["aufgabe"], "🔌") + " " + e(d["name"]))
        for d in lade_steckdosen())
    return _unter(_a("/steckdosen", "🔌 " + T("nav.steckdosen"), m["aktiv"] == "steckdosen"), st_eintraege)


for _p in ("neu", "speichern", "schalten", "automatik", "loeschen", "suchen", "smartlife/start", "smartlife/abbrechen",
           "smartlife/uebernehmen"):
    route("POST", f"/steckdosen/{_p}", lambda a: steckdosen_post(a.handler, a.pfad, a.formular_alle),
          ("kameras", "einstellungen") if _p in ("schalten", "automatik") else "kameras")
menue_anmelden("uebersicht", _nav_steckdosen, 400)
geraetetyp_anmelden("st", _steckdosen_geraete, ("kameras", "einstellungen"))   # Reiter-ids „st-…“ wie bisher
einst_thema_anmelden("geraete", "steckdosen", "🔌", None, ("kameras", "einstellungen"), ort="/steckdosen", nach=("display", "verbund"))
NUR_ERWEITERT.add("steckdosen")
sprachschluessel_anmelden(lambda: (
    {f"st.aufgabe.{a}" for a in STECKDOSE_AUFGABEN} | {f"st.modus.{m}" for m in STECKDOSE_MODI}
    | {f"st.groesse.{g}" for g in STECKDOSE_GROESSEN} | {f"st.richtung.{r}" for r in ("ueber", "unter")}
    | {f"st.modus_text.klima_{r}" for r in ("ueber", "unter")} | {f"st.tageszeit.{x}" for x in ("immer", "tag", "nacht")}
    | {f"st.ausfall.{x}" for x in ("aus", "an", "halten")} | {f"st.grund_lang.{x}" for x in ("kein_plan", "sensor_fehlt", "max")}
    | {f"st.grund.{x}" for x in ("hand", "uebersteuert", "licht", "zeit", "intervall", "nacht", "klima", "klima_halten",
                                 "tageszeit", "sensor_fehlt", "max", "fremd", "kein_plan")}
    | {f"warnung.steckdose_{x}.{y}" for x in ("weg", "strom", "max") for y in ("titel", "text")}))
