# Baustein von FloraSpec: Home Assistant über MQTT – eigener kleiner MQTT-3.1.1-Client (nur ausgehend, ohne
# Zusatzpaket) mit „MQTT Discovery“: Home Assistant legt die Geräte von selbst an.
# Kein eigenständiges Modul: floraspec.py lädt alle Bausteine der Reihe nach in einen gemeinsamen
# Namensraum (wie früher die eine große Datei). Reihenfolge und Übersicht: bausteine/README.md
#
# Themen (praefix standardmäßig „floraspec“):
#   <praefix>/status                 online/offline (Letzter Wille, behalten)
#   <praefix>/<geraet>/zustand       JSON mit den Werten (behalten), z. B. {"temp": 24.1, "rlf": 58.0, "vpd": 1.21}
#   <praefix>/<geraet>/setzen        ON/OFF von Home Assistant (nur Steckdosen)
#   <discovery>/<komponente>/floraspec_<geraet>_<wert>/config   Beschreibung für Home Assistant (behalten)
# Verschwindet ein Gerät, schickt FloraSpec eine leere config – Home Assistant entfernt die Entität dann.
# Kommt Home Assistant neu hoch (<discovery>/status = online), schickt FloraSpec alle Beschreibungen noch einmal.
MQTT_TAKT_S = 30                    # Werte spätestens so oft senden (sonst sofort, wenn SH_ZAEHLER weiterzählt)
MQTT_KEEPALIVE_S = 60
MQTT_STATUS = {"verbunden": False, "fehler": "", "seit": "", "gesendet": 0, "empfangen": 0}
# Wert → (Komponente, Einheit, device_class, state_class, Symbol)
MQTT_WERTE = {
    "temp": ("sensor", "°C", "temperature", "measurement", None),
    "rlf": ("sensor", "%", "humidity", "measurement", None),
    "vpd": ("sensor", "kPa", "pressure", "measurement", "mdi:water-percent-alert"),
    "boden": ("sensor", "%", "moisture", "measurement", None),
    "tag": ("sensor", None, None, "measurement", "mdi:sprout"),
    "watt": ("sensor", "W", "power", "measurement", None),
    "kwh_heute": ("sensor", "kWh", "energy", "total_increasing", None),
}


class MqttFehler(Exception):
    pass


class MqttVerbindung:
    """Eine Verbindung zum Broker (QoS 0 senden, QoS 0 abonnieren, Letzter Wille)."""

    def __init__(self, host, port, tls=False, tls_pruefen=True, benutzer="", passwort="", client_id="floraspec",
                 wille=None, keepalive=MQTT_KEEPALIVE_S, timeout=10):
        self.host, self.port, self.tls, self.tls_pruefen = host, int(port), tls, tls_pruefen
        self.benutzer, self.passwort, self.client_id = benutzer, passwort, client_id
        self.wille, self.keepalive, self.timeout = wille, keepalive, timeout
        self.sock = None
        self.puffer = b""
        self.paket_nr = 0
        self.schreib_sperre = threading.Lock()
        self.letzte_sendung = time.time()

    @staticmethod
    def _text(s):
        b = s.encode() if isinstance(s, str) else bytes(s)
        if len(b) > 65535:
            raise MqttFehler("Feld zu lang")
        return struct.pack(">H", len(b)) + b

    @staticmethod
    def _laenge(n):
        aus = b""
        while True:
            b, n = n % 128, n // 128
            aus += bytes([b | (0x80 if n else 0)])
            if not n:
                return aus

    def _paket(self, kopf, inhalt):
        return bytes([kopf]) + self._laenge(len(inhalt)) + inhalt

    def _senden(self, daten):
        with self.schreib_sperre:
            if not self.sock:
                raise MqttFehler("nicht verbunden")
            self.sock.sendall(daten)
            self.letzte_sendung = time.time()

    def verbinden(self):
        roh = socket.create_connection((self.host, self.port), timeout=self.timeout)
        try:
            if self.tls:
                ctx = ssl.create_default_context()
                if not self.tls_pruefen:
                    ctx.check_hostname = False
                    ctx.verify_mode = ssl.CERT_NONE
                roh = ctx.wrap_socket(roh, server_hostname=self.host)
            self.sock = roh
            flags = 0x02                                   # clean session
            nutz = self._text(self.client_id)
            if self.wille:
                thema, inhalt, behalten = self.wille
                flags |= 0x04 | (0x20 if behalten else 0)
                nutz += self._text(thema) + self._text(inhalt)
            if self.benutzer:
                flags |= 0x80
                nutz += self._text(self.benutzer)
                if self.passwort:
                    flags |= 0x40
                    nutz += self._text(self.passwort)
            var = self._text("MQTT") + bytes([4, flags]) + struct.pack(">H", self.keepalive)
            self._senden(self._paket(0x10, var + nutz))
            art, inhalt = self.lesen(self.timeout)
            if art != 0x20 or len(inhalt) < 2:
                raise MqttFehler("keine Antwort auf CONNECT")
            if inhalt[1] != 0:
                raise MqttFehler({1: "Protokoll abgelehnt", 2: "Client-ID abgelehnt", 3: "Broker nicht bereit",
                                  4: "Benutzer oder Passwort falsch", 5: "nicht berechtigt"}.get(inhalt[1], f"Fehler {inhalt[1]}"))
        except Exception:
            self.schliessen()
            raise

    def senden(self, thema, inhalt, behalten=False):
        b = inhalt.encode() if isinstance(inhalt, str) else bytes(inhalt)
        self._senden(self._paket(0x30 | (0x01 if behalten else 0), self._text(thema) + b))

    def abonnieren(self, themen):
        self.paket_nr = self.paket_nr % 65535 + 1
        nutz = b"".join(self._text(t) + b"\x00" for t in themen)
        self._senden(self._paket(0x82, struct.pack(">H", self.paket_nr) + nutz))

    def ping(self):
        self._senden(b"\xc0\x00")

    def lesen(self, timeout):
        """Ein Paket → (Typ-Byte & 0xF0, Inhalt) oder (None, b"") nach timeout. Eingehende PUBLISH mit QoS 1
        werden bestätigt; Typ 0x30 liefert (0x30, (thema, inhalt))."""
        ende = time.time() + timeout
        while True:
            paket = self._aus_puffer()
            if paket:
                return paket
            rest = ende - time.time()
            if rest <= 0:
                return None, b""
            self.sock.settimeout(rest)
            try:
                stueck = self.sock.recv(65536)
            except (socket.timeout, ssl.SSLWantReadError):
                return None, b""
            if not stueck:
                raise MqttFehler("Broker hat die Verbindung beendet")
            self.puffer += stueck
            if len(self.puffer) > 2_000_000:
                raise MqttFehler("zu große Nachricht")

    def _aus_puffer(self):
        p = self.puffer
        if len(p) < 2:
            return None
        n, mal, i = 0, 1, 1
        while True:
            if i >= len(p):
                return None
            n += (p[i] & 0x7F) * mal
            mal *= 128
            if not p[i] & 0x80:
                break
            i += 1
            if i > 4:
                raise MqttFehler("kaputtes Paket")
        if len(p) < i + 1 + n:
            return None
        kopf, inhalt = p[0], p[i + 1:i + 1 + n]
        self.puffer = p[i + 1 + n:]
        art = kopf & 0xF0
        if art == 0x30:
            qos = (kopf >> 1) & 3
            tl = struct.unpack(">H", inhalt[:2])[0]
            thema = inhalt[2:2 + tl].decode("utf-8", "replace")
            rest = inhalt[2 + tl:]
            if qos:
                nr, rest = rest[:2], rest[2:]
                if qos == 1:
                    self._senden(self._paket(0x40, nr))
            return 0x30, (thema, rest)
        return art, inhalt

    def schliessen(self):
        s, self.sock = self.sock, None
        if s:
            try:
                with self.schreib_sperre:
                    s.sendall(b"\xe0\x00")                 # DISCONNECT: ohne Letzten Willen gehen
            except OSError:
                pass
            try:
                s.close()
            except OSError:
                pass


# ------------------------------------------------------------------ Home Assistant
def _mqtt_objekt(gid, wert=""):
    return "floraspec_" + (gid + ("_" + wert if wert else "")).replace("-", "_")


def mqtt_beschreibungen(geraete, st):
    """{config-Thema: JSON} für alle Geräte (Home Assistant MQTT Discovery)."""
    p, disc = st["mqtt"]["praefix"], st["mqtt"]["discovery"]
    verf = {"availability_topic": f"{p}/status", "payload_available": "online", "payload_not_available": "offline"}
    aus = {}
    sw = (floraspec_version() or "?").split(" ")[0][:40]
    modelle = {"klima": T("sh.modell.klima"), "boden": T("sh.modell.boden"), "grow": T("sh.modell.grow"),
               "steckdose": T("sh.modell.steckdose")}
    for g in geraete:
        geraet = {"identifiers": [_mqtt_objekt(g["id"])], "name": g["name"], "manufacturer": "FloraSpec",
                  "model": modelle.get(g["art"], g["art"]), "sw_version": sw}
        zustand = f"{p}/{g['id']}/zustand"
        if g["art"] == "steckdose":
            obj = _mqtt_objekt(g["id"])
            aus[f"{disc}/switch/{obj}/config"] = dict(
                verf, name=None, unique_id=obj, object_id=obj, device=geraet, state_topic=zustand,
                command_topic=f"{p}/{g['id']}/setzen", payload_on="ON", payload_off="OFF",
                value_template="{{ 'ON' if value_json.an else 'OFF' }}",
                icon="mdi:lightbulb" if g.get("aufgabe") == "licht" else "mdi:power-socket-eu")
        for wert in g["werte"]:
            if wert not in MQTT_WERTE:
                continue
            komp, einheit, klasse, art, symbol = MQTT_WERTE[wert]
            obj = _mqtt_objekt(g["id"], wert)
            b = dict(verf, name=T("sh.wert." + wert), unique_id=obj, object_id=obj, device=geraet, state_topic=zustand,
                     value_template="{{ value_json.%s }}" % wert, state_class=art)
            if einheit:
                b["unit_of_measurement"] = einheit
            if klasse:
                b["device_class"] = klasse
            if symbol:
                b["icon"] = symbol
            aus[f"{disc}/{komp}/{obj}/config"] = b
    return {k: json.dumps(v, ensure_ascii=False) for k, v in aus.items()}


def mqtt_zustand(g):
    w = {k: v for k, v in g["werte"].items() if v is not None}
    if g.get("zeit"):
        w["zeit"] = g["zeit"]
    if g["art"] == "steckdose":
        w["erreichbar"] = g.get("erreichbar", False)
    return json.dumps(w, ensure_ascii=False)


def _mqtt_befehl(thema, inhalt, st):
    p = st["mqtt"]["praefix"]
    teile = thema.split("/")
    if len(teile) == len(p.split("/")) + 2 and thema.startswith(p + "/") and teile[-1] == "setzen":
        gid = teile[-2]
        an = inhalt.strip().upper() in (b"ON", b"1", b"TRUE")
        try:
            smarthome_schalten(gid, an, "Home Assistant")
        except (ValueError, TuyaFehler, OSError) as e:
            melde(f"Home Assistant: {gid} schalten ging nicht: {e}")
            smarthome_wecken()                              # alten Zustand zurückmelden


def mqtt_eine_verbindung(st, stand):
    """Verbinden, beschreiben, Werte senden, Befehle annehmen – bis Einstellungen sich ändern oder Fehler."""
    m = st["mqtt"]
    p, disc = m["praefix"], m["discovery"]
    v = MqttVerbindung(m["host"], m["port"], m["tls"], m["tls_pruefen"], m["benutzer"], m["passwort"],
                       client_id="floraspec-" + hashlib.sha256(str(DATEN).encode()).hexdigest()[:10],
                       wille=(f"{p}/status", "offline", True))
    v.verbinden()
    MQTT_STATUS.update(verbunden=True, fehler="", seit=datetime.now().isoformat(timespec="seconds"))
    melde(f"Home Assistant: mit MQTT-Broker {m['host']}:{m['port']} verbunden")
    try:
        v.abonnieren([f"{p}/+/setzen", f"{disc}/status"])
        v.senden(f"{p}/status", "online", True)
        alte_themen = set(json_lesen(DATEN / "smarthome_mqtt.json", {}).get("themen") or [])
        gesendet_cfg, gesendet_zustand = {}, {}
        naechste = 0.0
        befehle = []
        zaehler = -1
        while SH_STAND["nr"] == stand and lade_smarthome()["mqtt"]["an"]:
            if time.time() >= naechste or SH_ZAEHLER["n"] != zaehler:
                zaehler = SH_ZAEHLER["n"]
                geraete = smarthome_geraete(frisch=True)
                cfg = mqtt_beschreibungen(geraete, st)
                for thema, inhalt in cfg.items():
                    if gesendet_cfg.get(thema) != inhalt:
                        v.senden(thema, inhalt, True)
                        MQTT_STATUS["gesendet"] += 1
                for thema in (alte_themen | set(gesendet_cfg)) - set(cfg):
                    if thema.startswith(disc + "/"):
                        v.senden(thema, b"", True)          # Gerät verschwunden → in Home Assistant entfernen
                if set(cfg) != alte_themen:
                    json_schreiben(DATEN / "smarthome_mqtt.json", {"themen": sorted(cfg)})
                    alte_themen = set(cfg)
                gesendet_cfg = cfg
                for g in geraete:
                    z = mqtt_zustand(g)
                    if gesendet_zustand.get(g["id"]) != z or time.time() >= naechste:
                        v.senden(f"{p}/{g['id']}/zustand", z, True)
                        gesendet_zustand[g["id"]] = z
                        MQTT_STATUS["gesendet"] += 1
                naechste = time.time() + MQTT_TAKT_S
            if time.time() - v.letzte_sendung > MQTT_KEEPALIVE_S / 2:
                v.ping()
            art, inhalt = v.lesen(1.0)
            if art == 0x30:
                thema, nutz = inhalt
                MQTT_STATUS["empfangen"] += 1
                if thema == f"{disc}/status":
                    if nutz.strip() == b"online":             # Home Assistant neu gestartet → alles noch einmal
                        gesendet_cfg, gesendet_zustand, naechste = {}, {}, 0.0
                elif len(befehle) < 20:
                    t = threading.Thread(target=_mqtt_befehl, args=(thema, nutz[:20], st), daemon=True, name="mqtt-befehl")
                    t.start()
                    befehle = [x for x in befehle + [t] if x.is_alive()]
        if not lade_smarthome()["mqtt"]["an"]:
            v.senden(f"{p}/status", "offline", True)
    finally:
        v.schliessen()
        MQTT_STATUS["verbunden"] = False


def mqtt_schleife():
    pause = 5
    while True:
        st = lade_smarthome()
        stand = SH_STAND["nr"]
        if not st["mqtt"]["an"] or not st["mqtt"]["host"]:
            MQTT_STATUS.update(verbunden=False, fehler="")
            for _ in range(30):
                if SH_STAND["nr"] != stand:
                    break
                time.sleep(1)
            continue
        try:
            mqtt_eine_verbindung(st, stand)
            pause = 5
            continue
        except (OSError, MqttFehler, ssl.SSLError, ValueError) as e:
            if MQTT_STATUS.get("fehler") != str(e):
                melde(f"Home Assistant: MQTT-Verbindung: {e}")
            MQTT_STATUS.update(verbunden=False, fehler=str(e) or type(e).__name__)
        except Exception as e:                              # die Schleife darf nie sterben
            melde(f"Home Assistant: {e}")
            MQTT_STATUS.update(verbunden=False, fehler=str(e))
        ende = time.time() + pause
        while time.time() < ende and SH_STAND["nr"] == stand:
            time.sleep(1)
        pause = min(pause * 2, 300)


aufgabe_anmelden("smarthome-mqtt", mqtt_schleife)       # startet start.py (bausteine/einhaengen.py)
