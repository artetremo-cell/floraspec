# Baustein von FloraSpec: Apple Home (HomeKit) – FloraSpec meldet sich im WLAN als HomeKit-Bridge. Danach stehen
# Klima-Werte und Steckdosen in der Home-App, und Siri beantwortet „Wie warm ist es bei Lucy?“ oder schaltet
# „Licht Zelt aus“ – lokal im WLAN, ohne HomePod und ohne Cloud.
# Kein eigenständiges Modul: floraspec.py lädt alle Bausteine der Reihe nach in einen gemeinsamen
# Namensraum (wie früher die eine große Datei). Reihenfolge und Übersicht: bausteine/README.md
#
# Eigene Umsetzung des HomeKit Accessory Protocol (HAP über IP) mit dem Paket cryptography – kein Zusatzpaket:
#   Bonjour (mDNS, _hap._tcp)        HkMdns: beantwortet Anfragen im WLAN, kündigt sich an, verabschiedet sich
#   Koppeln (/pair-setup)            SRP-6a (3072 Bit, SHA-512) mit dem Code aus der Seite /smarthome, danach
#                                    Ed25519-Schlüssel beider Seiten austauschen
#   Verbinden (/pair-verify)         X25519, danach jede Nachricht mit ChaCha20-Poly1305 (je Richtung eigener Schlüssel)
#   /accessories, /characteristics   Geräte und Werte als JSON; Ereignisse (EVENT/1.0) bei Änderungen
#   /pairings                        weitere iPhones des Zuhauses hinzufügen/entfernen (nur Verwalter)
# Zuordnung: Gerät „klima“ → Temperatursensor + Luftfeuchtesensor, „boden“ → Luftfeuchtesensor (abschaltbar),
# „steckdose“ → Lampe (Aufgabe Licht) oder Steckdose. Jede Smarthome-ID bekommt einmal eine feste aid (homekit.json).
HK_DATEI = DATEN / "homekit.json"
HK_STATUS = {"laeuft": False, "fehler": "", "verbindungen": 0, "port": 0}
HK_EREIGNIS_TAKT_S = 5
HK_MAX_VERBINDUNGEN = 16
HK_MAX_PAARE = 16
HK_SETUP_MAX_VERSUCHE = 100
HK_UNGUELTIGE_CODES = {"00000000", "11111111", "22222222", "33333333", "44444444", "55555555", "66666666",
                       "77777777", "88888888", "99999999", "12345678", "87654321"}
_hk_sperre = threading.RLock()
_hk_lauf = {"server": None, "mdns": None, "verbindungen": set(), "setup": None, "stand": -1}

# HAP: TLV-Typen, Fehler, Dienste und Eigenschaften (Apple-Kurzform der UUIDs)
TLV_METHODE, TLV_ID, TLV_SALT, TLV_PUB, TLV_BEWEIS, TLV_DATEN, TLV_STATUS, TLV_FEHLER = 0, 1, 2, 3, 4, 5, 6, 7
TLV_SIGNATUR, TLV_RECHTE, TLV_TRENNER = 0x0A, 0x0B, 0xFF
HK_F_UNBEKANNT, HK_F_AUTH, HK_F_VOLL, HK_F_ZU_OFT, HK_F_NICHT_JETZT, HK_F_BESCHAEFTIGT = 1, 2, 4, 5, 6, 7
SRP_N = int("FFFFFFFFFFFFFFFFC90FDAA22168C234C4C6628B80DC1CD129024E088A67CC74020BBEA63B139B22514A08798E3404DDEF9519B3CD"
            "3A431B302B0A6DF25F14374FE1356D6D51C245E485B576625E7EC6F44C42E9A637ED6B0BFF5CB6F406B7EDEE386BFB5A899FA5AE9F"
            "24117C4B1FE649286651ECE45B3DC2007CB8A163BF0598DA48361C55D39A69163FA8FD24CF5F83655D23DCA3AD961C62F356208552"
            "BB9ED529077096966D670C354E4ABC9804F1746C08CA18217C32905E462E36CE3BE39E772C180E86039B2783A2EC07A28FB5C55DF0"
            "6F4C52C9DE2BCBF6955817183995497CEA956AE515D2261898FA051015728E5A8AAAC42DAD33170D04507A33A85521ABDF1CBA64EC"
            "FB850458DBEF0A8AEA71575D060C7DB3970F85A6E1E4C7ABF5AE8CDB0933D71E8C94E04A25619DCEE3D2261AD2EE6BF12FFA06D98A"
            "0864D87602733EC86A64521F2B18177B200CBBE117577A615D6C770988C0BAD946E208E24FA074E5AB3143DB5BFCE0FD108E4B82D1"
            "20A93AD2CAFFFFFFFFFFFFFFFF", 16)
SRP_G = 5
SRP_LAENGE = 384


def _hk_bytes(n, laenge=None):
    return n.to_bytes(laenge or max(1, (n.bit_length() + 7) // 8), "big")


def _hk_h(*teile):
    return hashlib.sha512(b"".join(teile)).digest()


def _hk_hkdf(schluessel, salz, info):
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.kdf.hkdf import HKDF
    return HKDF(algorithm=hashes.SHA512(), length=32, salt=salz, info=info).derive(schluessel)


def _hk_nonce(text):
    return b"\x00" * (12 - len(text)) + text


def tlv_lesen(daten):
    """TLV8 → {typ: bytes} (aufeinanderfolgende Stücke desselben Typs werden zusammengesetzt)."""
    aus, i, letzter = {}, 0, None
    while i + 2 <= len(daten):
        t, n = daten[i], daten[i + 1]
        wert = daten[i + 2:i + 2 + n]
        if len(wert) != n:
            raise ValueError("TLV abgeschnitten")
        aus[t] = aus[t] + wert if t == letzter and t in aus else wert
        letzter = t
        i += 2 + n
    return aus


def tlv(*paare):
    aus = bytearray()
    for t, wert in paare:
        if isinstance(wert, int):
            wert = bytes([wert])
        if not wert:
            aus += bytes([t, 0])
        for j in range(0, len(wert), 255):
            stueck = wert[j:j + 255]
            aus += bytes([t, len(stueck)]) + stueck
    return bytes(aus)


class HkSrp:
    """SRP-6a-Server wie HomeKit (RFC 5054, 3072 Bit, g = 5, SHA-512, Benutzer „Pair-Setup“)."""

    def __init__(self, code, salz=None, b=None):
        self.salz = salz or secrets.token_bytes(16)
        x = int.from_bytes(_hk_h(self.salz, _hk_h(b"Pair-Setup:" + code.encode())), "big")
        self.v = pow(SRP_G, x, SRP_N)
        self.k = int.from_bytes(_hk_h(_hk_bytes(SRP_N), _hk_bytes(SRP_G, SRP_LAENGE)), "big")
        self.b = b or int.from_bytes(secrets.token_bytes(32), "big")
        self.B = (self.k * self.v + pow(SRP_G, self.b, SRP_N)) % SRP_N
        self.B_b = _hk_bytes(self.B, SRP_LAENGE)
        self.K = None

    def pruefen(self, A_b, M1):
        """Beweis des iPhones prüfen → eigener Beweis (HAMK) oder None."""
        if len(A_b) > SRP_LAENGE:
            return None
        A = int.from_bytes(A_b, "big")
        if A % SRP_N == 0:                              # RFC 5054: sonst wäre der Schlüssel für jeden berechenbar
            return None
        A_b = _hk_bytes(A, SRP_LAENGE)
        u = int.from_bytes(_hk_h(A_b, self.B_b), "big")
        if u == 0:
            return None
        S = pow(A * pow(self.v, u, SRP_N) % SRP_N, self.b, SRP_N)
        K = _hk_h(_hk_bytes(S, SRP_LAENGE))
        hn, hg = _hk_h(_hk_bytes(SRP_N)), _hk_h(_hk_bytes(SRP_G))
        gruppe = bytes(a ^ b for a, b in zip(hn, hg))
        M = _hk_h(gruppe, _hk_h(b"Pair-Setup"), self.salz, A_b, self.B_b, K)
        if not hmac.compare_digest(M, M1):
            return None
        self.K = K
        return _hk_h(A_b, M, K)


# ------------------------------------------------------------------ Zustand (homekit.json)
def _hk_code_neu():
    while True:
        z = f"{secrets.randbelow(10 ** 8):08d}"
        if z not in HK_UNGUELTIGE_CODES:
            return f"{z[:3]}-{z[3:5]}-{z[5:]}"


def hk_daten():
    """homekit.json lesen; beim ersten Mal Kennung, Kopplungscode und Schlüssel anlegen."""
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from cryptography.hazmat.primitives import serialization
    with _hk_sperre:
        d = json_lesen(HK_DATEI, {})
        if not d.get("geraet_id") or not d.get("ltsk"):
            sk = Ed25519PrivateKey.generate()
            roh = sk.private_bytes(serialization.Encoding.Raw, serialization.PrivateFormat.Raw, serialization.NoEncryption())
            d = {"geraet_id": ":".join(f"{b:02X}" for b in secrets.token_bytes(6)), "setup_code": _hk_code_neu(),
                 "setup_id": "".join(secrets.choice("0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ") for _ in range(4)),
                 "ltsk": verschluesseln(roh.hex()), "paare": {}, "aids": {}, "naechste_aid": 2, "konfig_nr": 1,
                 "db": "", "versuche": 0}
            json_schreiben(HK_DATEI, d, geheim=True)
        d.setdefault("paare", {})
        d.setdefault("aids", {})
        return d


def hk_speichern(aendern):
    with _hk_sperre:
        d = hk_daten()
        erg = aendern(d)
        json_schreiben(HK_DATEI, d, geheim=True)
        return erg


def _hk_schluessel(d):
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from cryptography.hazmat.primitives import serialization
    sk = Ed25519PrivateKey.from_private_bytes(bytes.fromhex(entschluesseln(d["ltsk"])))
    return sk, sk.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)


def hk_gekoppelt():
    return bool(hk_daten()["paare"])


def hk_setup_uri(d=None):
    """X-HM://… für den QR-Code (Kategorie Bridge, Kopplung über IP)."""
    d = d or hk_daten()
    wert = (2 << 31) | (2 << 27) | int(d["setup_code"].replace("-", ""))
    zeichen, text = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ", ""
    while wert:
        wert, r = divmod(wert, 36)
        text = zeichen[r] + text
    return "X-HM://" + text.rjust(9, "0") + d["setup_id"]


def hk_zuruecksetzen():
    """Alle Kopplungen und den Code verwerfen (neuer Code, neue Kennung – das iPhone sieht ein neues Gerät)."""
    with _hk_sperre:
        HK_DATEI.unlink(missing_ok=True)
        for v in list(_hk_lauf["verbindungen"]):
            v.schliessen()
    melde("Apple Home: Kopplung zurückgesetzt")
    SH_STAND["nr"] += 1


# ------------------------------------------------------------------ Geräte → HAP-Datenbank
def _hk_firmware():
    m = re.search(r"(\d+)\.(\d+)\.(\d+)", floraspec_version() or "")
    return ".".join(m.groups()) if m else "1.0.0"


def _hk_info(name, modell, seriennr, fw):
    return {"iid": 1, "type": "3E", "characteristics": [
        {"iid": 2, "type": "14", "format": "bool", "perms": ["pw"]},
        {"iid": 3, "type": "20", "format": "string", "perms": ["pr"], "value": "FloraSpec"},
        {"iid": 4, "type": "21", "format": "string", "perms": ["pr"], "value": modell},
        {"iid": 5, "type": "23", "format": "string", "perms": ["pr"], "value": name[:64]},
        {"iid": 6, "type": "30", "format": "string", "perms": ["pr"], "value": seriennr[:64]},
        {"iid": 7, "type": "52", "format": "string", "perms": ["pr"], "value": fw}]}


def _hk_dienste(g, boden_an):
    """Dienste eines Geräts: [(Dienst-Typ, [(iid, Typ, Format, Rechte, Zusatz, Wert-Schlüssel)])] – iid ab 8."""
    temp = ("11", "float", ["pr", "ev"], {"unit": "celsius", "minValue": -50, "maxValue": 100, "minStep": 0.1}, "temp")
    rlf = ("10", "float", ["pr", "ev"], {"unit": "percentage", "minValue": 0, "maxValue": 100, "minStep": 1}, "rlf")
    if g["art"] == "klima":
        return [("8A", [(9, *temp)]), ("82", [(11, *rlf)])]
    if g["art"] == "boden" and boden_an:
        return [("82", [(9, "10", "float", ["pr", "ev"], {"unit": "percentage", "minValue": 0, "maxValue": 100,
                                                          "minStep": 1}, "boden")])]
    if g["art"] == "steckdose":
        an = ("25", "bool", ["pr", "pw", "ev"], {}, "an")
        if g.get("aufgabe") == "licht":
            return [("43", [(9, *an)])]
        return [("47", [(9, *an), (10, "26", "bool", ["pr", "ev"], {}, "in_benutzung")])]
    return []


def hk_datenbank():
    """→ (Liste der Accessories für /accessories, {(aid, iid): (gerät-id, wert-schlüssel, format)}, Geräte nach id).
    Neue Geräte bekommen eine neue aid; ändert sich der Aufbau, zählt konfig_nr (c#) hoch."""
    st = lade_smarthome()
    geraete = [g for g in smarthome_geraete() if _hk_dienste(g, st["homekit"]["boden"])]
    d = hk_daten()
    if any(g["id"] not in d["aids"] for g in geraete):
        def neu(x):
            for g in geraete:
                if g["id"] not in x["aids"]:
                    x["aids"][g["id"]] = x["naechste_aid"]
                    x["naechste_aid"] += 1
        hk_speichern(neu)
        d = hk_daten()
    fw = _hk_firmware()
    zubehoer = [{"aid": 1, "services": [_hk_info("FloraSpec", "Bridge", d["geraet_id"], fw),
                                        {"iid": 8, "type": "A2", "characteristics": [
                                            {"iid": 9, "type": "37", "format": "string", "perms": ["pr"], "value": "1.1.0"}]}]}]
    karte, nach_id = {}, {g["id"]: g for g in geraete}
    for g in sorted(geraete, key=lambda x: d["aids"][x["id"]]):
        aid = d["aids"][g["id"]]
        modell = {"klima": T("sh.modell.klima"), "boden": T("sh.modell.boden"), "steckdose": T("sh.modell.steckdose")}[g["art"]]
        dienste = [_hk_info(g["name"], modell, g["id"], fw)]
        for nr, (typ, eig) in enumerate(_hk_dienste(g, st["homekit"]["boden"])):
            liste = []
            for iid, ctyp, fmt, rechte, extra, schluessel in eig:
                liste.append(dict({"iid": iid, "type": ctyp, "format": fmt, "perms": rechte}, **extra))
                karte[(aid, iid)] = (g["id"], schluessel, fmt)
            dienste.append({"iid": 8 + nr * 2 if g["art"] == "klima" else 8, "type": typ, "characteristics": liste,
                            **({"primary": True} if nr == 0 else {})})
        zubehoer.append({"aid": aid, "services": dienste})
    aufbau = hashlib.sha256(json.dumps([[a["aid"], [[x["type"], [c["type"] for c in x["characteristics"]]] for x in a["services"]],
                                          a["services"][0]["characteristics"][3]["value"]] for a in zubehoer]).encode()).hexdigest()
    if aufbau != d.get("db"):
        def zaehlen(x):
            x["db"] = aufbau
            x["konfig_nr"] = x["konfig_nr"] % 65535 + 1
        hk_speichern(zaehlen)
        m = _hk_lauf.get("mdns")
        if m:
            m.ankuendigen()
    return zubehoer, karte, nach_id


def _hk_wert(g, schluessel, fmt):
    if g is None:
        return None
    w = g["werte"]
    if schluessel == "in_benutzung":
        return bool(w.get("an")) and (not _zahl_ok(w.get("watt")) or w["watt"] > 0.5)
    v = w.get(schluessel)
    if fmt == "bool":
        return bool(v)
    if not _zahl_ok(v):
        return None
    return round(max(-50.0, min(100.0, float(v))), 1)


# ------------------------------------------------------------------ Bonjour (mDNS)
def _dns_name_bauen(name):
    aus = b""
    for teil in name.rstrip(".").split("."):
        b = teil.encode()[:63]
        aus += bytes([len(b)]) + b
    return aus + b"\x00"


def _dns_name_lesen(daten, i, tiefe=0):
    teile = []
    while True:
        if i >= len(daten) or tiefe > 20:
            raise ValueError("DNS-Name kaputt")
        n = daten[i]
        if n == 0:
            return ".".join(teile), i + 1
        if n & 0xC0 == 0xC0:
            ziel = ((n & 0x3F) << 8) | daten[i + 1]
            rest, _ = _dns_name_lesen(daten, ziel, tiefe + 1)
            return ".".join(teile + ([rest] if rest else [])), i + 2
        teile.append(daten[i + 1:i + 1 + n].decode("utf-8", "replace"))
        i += 1 + n


def eigene_ip():
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("10.254.254.254", 1))
            ip = s.getsockname()[0]
        return ip if not ip.startswith("127.") else ""
    except OSError:
        return ""


class HkMdns:
    """Kleiner mDNS-Responder nur für den eigenen HomeKit-Dienst (läuft neben Avahi/Bonjour des Systems)."""

    def __init__(self, port):
        self.port = port
        d = hk_daten()
        kurz = d["geraet_id"].replace(":", "")[-4:]
        self.instanz = f"FloraSpec {kurz}._hap._tcp.local"
        self.rechner = f"floraspec-{kurz.lower()}.local"
        self.laeuft = True
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        if hasattr(socket, "SO_REUSEPORT"):
            try:
                self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEPORT, 1)
            except OSError:
                pass
        self.sock.bind(("", 5353))
        self.ip = eigene_ip()
        self._gruppe_beitreten()
        self.sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 255)
        self.sock.settimeout(1.0)

    def _gruppe_beitreten(self):
        try:
            self.sock.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP,
                                 socket.inet_aton("224.0.0.251") + socket.inet_aton(self.ip or "0.0.0.0"))
        except OSError:
            pass
        if self.ip:
            try:
                self.sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_IF, socket.inet_aton(self.ip))
            except OSError:
                pass

    def txt(self):
        d = hk_daten()
        sh = base64.b64encode(hashlib.sha512((d["setup_id"] + d["geraet_id"]).encode()).digest()[:4]).decode()
        werte = {"c#": d["konfig_nr"], "ff": 0, "id": d["geraet_id"], "md": "FloraSpec", "pv": "1.1", "s#": 1,
                 "sf": 0 if d["paare"] else 1, "ci": 2, "sh": sh}
        aus = b""
        for k, v in werte.items():
            b = f"{k}={v}".encode()
            aus += bytes([len(b)]) + b
        return aus

    def _rr(self, name, typ, daten, ttl, eindeutig=True):
        klasse = 0x8001 if eindeutig else 0x0001
        return _dns_name_bauen(name) + struct.pack(">HHIH", typ, klasse, ttl, len(daten)) + daten

    def eintraege(self, ttl_faktor=1):
        ip = self.ip or "0.0.0.0"
        return {
            "ptr": self._rr("_hap._tcp.local", 12, _dns_name_bauen(self.instanz), 4500 * ttl_faktor, False),
            "srv": self._rr(self.instanz, 33, struct.pack(">HHH", 0, 0, self.port) + _dns_name_bauen(self.rechner), 120 * ttl_faktor),
            "txt": self._rr(self.instanz, 16, self.txt(), 4500 * ttl_faktor),
            "a": self._rr(self.rechner, 1, socket.inet_aton(ip), 120 * ttl_faktor),
            "dienste": self._rr("_services._dns-sd._udp.local", 12, _dns_name_bauen("_hap._tcp.local"), 4500 * ttl_faktor, False),
        }

    def _paket(self, antworten, zusatz=(), kennung=0, fragen=b"", n_fragen=0):
        kopf = struct.pack(">HHHHHH", kennung, 0x8400, n_fragen, len(antworten), 0, len(zusatz))
        return kopf + fragen + b"".join(antworten) + b"".join(zusatz)

    def ankuendigen(self, abschied=False):
        neu = eigene_ip()
        if neu and neu != self.ip:
            self.ip = neu
            self._gruppe_beitreten()
        e = self.eintraege(0 if abschied else 1)
        try:
            self.sock.sendto(self._paket([e["ptr"], e["srv"], e["txt"], e["a"]]), ("224.0.0.251", 5353))
        except OSError:
            pass

    def antwort(self, daten, absender):
        try:                                               # nur aus dem lokalen Netz (RFC 6762): sonst ließe sich die
            quelle = ipaddress.ip_address(absender[0].split("%")[0])   # Antwort als Reflexion missbrauchen
        except ValueError:
            return
        if not (quelle.is_private or quelle.is_link_local or quelle.is_loopback):
            return
        if len(daten) < 12:
            return
        kennung, flags, n_fragen = struct.unpack(">HHH", daten[:6])
        if flags & 0x8000:                                 # Antworten anderer: nicht für uns
            return
        i, wahl = 12, []
        e = self.eintraege()
        start_fragen = i
        for _ in range(min(n_fragen, 20)):
            name, i = _dns_name_lesen(daten, i)
            if i + 4 > len(daten):
                return
            qtyp = struct.unpack(">H", daten[i:i + 2])[0]
            i += 4
            n = name.lower()
            if n == "_hap._tcp.local" and qtyp in (12, 255):
                wahl += ["ptr"]
            elif n == "_services._dns-sd._udp.local" and qtyp in (12, 255):
                wahl += ["dienste"]
            elif n == self.instanz.lower():
                wahl += {33: ["srv"], 16: ["txt"], 255: ["srv", "txt"]}.get(qtyp, [])
            elif n == self.rechner.lower() and qtyp in (1, 255):
                wahl += ["a"]
        if not wahl:
            return
        antworten = [e[k] for k in dict.fromkeys(wahl)]
        zusatz = [e[k] for k in ("srv", "txt", "a") if k not in wahl and ("ptr" in wahl or "srv" in wahl)]
        if absender[1] != 5353:                            # „Legacy Unicast“: direkte Antwort mit Frage und Kennung
            paket = self._paket(antworten, zusatz, kennung, daten[start_fragen:i], min(n_fragen, 20))
            self.sock.sendto(paket, absender)
        else:
            self.sock.sendto(self._paket(antworten, zusatz), ("224.0.0.251", 5353))

    def schleife(self):
        self.ankuendigen()
        naechste, abstand = time.time() + 1, 1
        while self.laeuft:
            if time.time() >= naechste:                    # ankündigen: nach 1, 2, 4 … s, dann alle 20 min
                self.ankuendigen()
                abstand = min(abstand * 2, 1200)
                naechste = time.time() + abstand
            try:
                daten, absender = self.sock.recvfrom(9000)
            except socket.timeout:
                continue
            except OSError:
                if not self.laeuft:
                    break
                time.sleep(1)
                continue
            try:
                self.antwort(daten, absender)
            except (ValueError, IndexError, struct.error, OSError, UnicodeError):
                pass

    def stoppen(self):
        self.ankuendigen(abschied=True)
        self.laeuft = False
        try:
            self.sock.close()
        except OSError:
            pass


# ------------------------------------------------------------------ Verbindung (HTTP, ab pair-verify verschlüsselt)
HK_HTTP_TEXT = {200: "OK", 204: "No Content", 207: "Multi-Status", 400: "Bad Request", 404: "Not Found",
                405: "Method Not Allowed", 422: "Unprocessable Entity", 470: "Connection Authorization Required",
                500: "Internal Server Error", 503: "Service Unavailable"}


class HkVerbindung:
    def __init__(self, sock, adresse):
        self.sock, self.adresse = sock, adresse
        self.puffer, self.klar = b"", b""
        self.lesen_schluessel = self.schreiben_schluessel = None
        self.zaehler_ein = self.zaehler_aus = 0
        self.schreib_sperre = threading.Lock()
        self.paar_id, self.admin = None, False
        self.verify = None                                  # Zwischenstand von /pair-verify
        self.abos = set()                                   # (aid, iid) mit Ereignissen
        self.gesendet = {}
        self.offen = True

    # --- Rohdaten
    def _empfangen(self):
        stueck = self.sock.recv(65536)
        if not stueck:
            raise ConnectionError("geschlossen")
        self.puffer += stueck
        if len(self.puffer) > 1_000_000:
            raise ConnectionError("zu viel")

    def _entschluesseln(self):
        from cryptography.hazmat.primitives.ciphers.aead import ChaCha20Poly1305
        while len(self.puffer) >= 2:
            n = struct.unpack("<H", self.puffer[:2])[0]
            if n > 1024:
                raise ConnectionError("Rahmen zu groß")
            if len(self.puffer) < 2 + n + 16:
                return
            rahmen, self.puffer = self.puffer[:2 + n + 16], self.puffer[2 + n + 16:]
            nonce = struct.pack("<LQ", 0, self.zaehler_ein)
            self.zaehler_ein += 1
            self.klar += ChaCha20Poly1305(self.lesen_schluessel).decrypt(nonce, rahmen[2:], rahmen[:2])

    def _roh_senden(self, daten):
        from cryptography.hazmat.primitives.ciphers.aead import ChaCha20Poly1305
        with self.schreib_sperre:
            if self.schreiben_schluessel:
                aus = bytearray()
                for j in range(0, len(daten), 1024):
                    stueck = daten[j:j + 1024]
                    laenge = struct.pack("<H", len(stueck))
                    nonce = struct.pack("<LQ", 0, self.zaehler_aus)
                    self.zaehler_aus += 1
                    aus += laenge + ChaCha20Poly1305(self.schreiben_schluessel).encrypt(nonce, stueck, laenge)
                daten = bytes(aus)
            self.sock.sendall(daten)

    # --- HTTP
    def anfrage(self):
        """Nächste HTTP-Anfrage → (Methode, Pfad, Kopf, Inhalt)."""
        while True:
            quelle = self.klar if self.lesen_schluessel else self.puffer
            ende = quelle.find(b"\r\n\r\n")
            if ende >= 0:
                zeilen = quelle[:ende].decode("latin-1").split("\r\n")
                teile = zeilen[0].split(" ")
                if len(teile) < 2:
                    raise ConnectionError("kaputte Anfrage")
                kopf = {}
                for z in zeilen[1:]:
                    if ":" in z:
                        k, v = z.split(":", 1)
                        kopf[k.strip().lower()] = v.strip()
                laenge = int(kopf.get("content-length") or 0)
                if laenge < 0 or laenge > 100_000:
                    raise ConnectionError("Inhalt zu groß")
                if len(quelle) >= ende + 4 + laenge:
                    inhalt = quelle[ende + 4:ende + 4 + laenge]
                    rest = quelle[ende + 4 + laenge:]
                    if self.lesen_schluessel:
                        self.klar = rest
                    else:
                        self.puffer = rest
                    return teile[0], teile[1], kopf, inhalt
            elif len(quelle) > 16384:
                raise ConnectionError("Kopf zu groß")
            self._empfangen()
            if self.lesen_schluessel:
                self._entschluesseln()

    def antworten(self, code, inhalt=b"", typ="application/hap+json"):
        kopf = f"HTTP/1.1 {code} {HK_HTTP_TEXT.get(code, 'OK')}\r\n"
        if code != 204:
            kopf += f"Content-Type: {typ}\r\nContent-Length: {len(inhalt)}\r\n"
        self._roh_senden((kopf + "\r\n").encode() + (inhalt if code != 204 else b""))

    def ereignis(self, werte):
        inhalt = json.dumps({"characteristics": werte}, separators=(",", ":")).encode()
        self._roh_senden(f"EVENT/1.0 200 OK\r\nContent-Type: application/hap+json\r\nContent-Length: {len(inhalt)}\r\n\r\n"
                         .encode() + inhalt)

    def schliessen(self):
        self.offen = False
        try:
            self.sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        try:
            self.sock.close()
        except OSError:
            pass


# ------------------------------------------------------------------ Koppeln
def _hk_pair_setup(v, inhalt):
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    from cryptography.hazmat.primitives.ciphers.aead import ChaCha20Poly1305
    from cryptography.exceptions import InvalidSignature, InvalidTag
    t = tlv_lesen(inhalt)
    zustand = t.get(TLV_STATUS, b"\x00")[0]
    setup = _hk_lauf.get("setup")
    if zustand == 1:
        d = hk_daten()
        if d["paare"]:
            return tlv((TLV_STATUS, 2), (TLV_FEHLER, HK_F_NICHT_JETZT))
        if d.get("versuche", 0) >= HK_SETUP_MAX_VERSUCHE:
            return tlv((TLV_STATUS, 2), (TLV_FEHLER, HK_F_ZU_OFT))
        if setup and setup["v"] is not v and time.time() - setup["zeit"] < 60 and setup["v"].offen:
            return tlv((TLV_STATUS, 2), (TLV_FEHLER, HK_F_BESCHAEFTIGT))
        srp = HkSrp(d["setup_code"])
        _hk_lauf["setup"] = {"v": v, "srp": srp, "zeit": time.time(), "schritt": 2}
        return tlv((TLV_STATUS, 2), (TLV_SALT, srp.salz), (TLV_PUB, srp.B_b))
    if not setup or setup["v"] is not v:
        return tlv((TLV_STATUS, zustand + 1), (TLV_FEHLER, HK_F_UNBEKANNT))
    if zustand == 3 and setup["schritt"] == 2:
        hamk = setup["srp"].pruefen(t.get(TLV_PUB, b""), t.get(TLV_BEWEIS, b""))
        if not hamk:
            hk_speichern(lambda x: x.__setitem__("versuche", x.get("versuche", 0) + 1))
            _hk_lauf["setup"] = None
            melde(f"Apple Home: Kopplung von {v.adresse[0]} mit falschem Code abgelehnt")
            return tlv((TLV_STATUS, 4), (TLV_FEHLER, HK_F_AUTH))
        setup["schritt"] = 4
        return tlv((TLV_STATUS, 4), (TLV_BEWEIS, hamk))
    if zustand == 5 and setup["schritt"] == 4:
        K = setup["srp"].K
        schl = _hk_hkdf(K, b"Pair-Setup-Encrypt-Salt", b"Pair-Setup-Encrypt-Info")
        try:
            sub = tlv_lesen(ChaCha20Poly1305(schl).decrypt(_hk_nonce(b"PS-Msg05"), t.get(TLV_DATEN, b""), None))
            ios_id, ios_pk, sig = sub[TLV_ID], sub[TLV_PUB], sub[TLV_SIGNATUR]
            x = _hk_hkdf(K, b"Pair-Setup-Controller-Sign-Salt", b"Pair-Setup-Controller-Sign-Info")
            Ed25519PublicKey.from_public_bytes(ios_pk).verify(sig, x + ios_id + ios_pk)
        except (InvalidTag, InvalidSignature, KeyError, ValueError):
            _hk_lauf["setup"] = None
            return tlv((TLV_STATUS, 6), (TLV_FEHLER, HK_F_AUTH))
        d = hk_daten()
        sk, pk = _hk_schluessel(d)
        acc_id = d["geraet_id"].encode()
        x = _hk_hkdf(K, b"Pair-Setup-Accessory-Sign-Salt", b"Pair-Setup-Accessory-Sign-Info")
        sub = tlv((TLV_ID, acc_id), (TLV_PUB, pk), (TLV_SIGNATUR, sk.sign(x + acc_id + pk)))
        enc = ChaCha20Poly1305(schl).encrypt(_hk_nonce(b"PS-Msg06"), sub, None)

        def eintragen(x):
            x["paare"][ios_id.decode("utf-8", "replace")] = {"pk": ios_pk.hex(), "admin": True}
            x["versuche"] = 0
        hk_speichern(eintragen)
        _hk_lauf["setup"] = None
        melde(f"Apple Home: mit {v.adresse[0]} gekoppelt")
        m = _hk_lauf.get("mdns")
        if m:
            m.ankuendigen()
        return tlv((TLV_STATUS, 6), (TLV_DATEN, enc))
    _hk_lauf["setup"] = None
    return tlv((TLV_STATUS, zustand + 1), (TLV_FEHLER, HK_F_UNBEKANNT))


def _hk_pair_verify(v, inhalt):
    """→ (Antwort, Schlüssel für danach oder None)."""
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey
    from cryptography.hazmat.primitives.ciphers.aead import ChaCha20Poly1305
    from cryptography.hazmat.primitives import serialization
    from cryptography.exceptions import InvalidSignature, InvalidTag
    t = tlv_lesen(inhalt)
    zustand = t.get(TLV_STATUS, b"\x00")[0]
    if zustand == 1:
        ios_pub = t.get(TLV_PUB, b"")
        if len(ios_pub) != 32:
            return tlv((TLV_STATUS, 2), (TLV_FEHLER, HK_F_UNBEKANNT)), None
        d = hk_daten()
        sk, _ = _hk_schluessel(d)
        eigen = X25519PrivateKey.generate()
        eigen_pub = eigen.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
        geteilt = eigen.exchange(X25519PublicKey.from_public_bytes(ios_pub))
        acc_id = d["geraet_id"].encode()
        schl = _hk_hkdf(geteilt, b"Pair-Verify-Encrypt-Salt", b"Pair-Verify-Encrypt-Info")
        sub = tlv((TLV_ID, acc_id), (TLV_SIGNATUR, sk.sign(eigen_pub + acc_id + ios_pub)))
        enc = ChaCha20Poly1305(schl).encrypt(_hk_nonce(b"PV-Msg02"), sub, None)
        v.verify = {"geteilt": geteilt, "ios_pub": ios_pub, "eigen_pub": eigen_pub, "schl": schl}
        return tlv((TLV_STATUS, 2), (TLV_PUB, eigen_pub), (TLV_DATEN, enc)), None
    if zustand == 3 and v.verify:
        vf, v.verify = v.verify, None
        try:
            sub = tlv_lesen(ChaCha20Poly1305(vf["schl"]).decrypt(_hk_nonce(b"PV-Msg03"), t.get(TLV_DATEN, b""), None))
            ios_id, sig = sub[TLV_ID], sub[TLV_SIGNATUR]
            paar = hk_daten()["paare"].get(ios_id.decode("utf-8", "replace"))
            if not paar:
                raise KeyError("unbekannt")
            Ed25519PublicKey.from_public_bytes(bytes.fromhex(paar["pk"])).verify(sig, vf["ios_pub"] + ios_id + vf["eigen_pub"])
        except (InvalidTag, InvalidSignature, KeyError, ValueError):
            return tlv((TLV_STATUS, 4), (TLV_FEHLER, HK_F_AUTH)), None
        v.paar_id, v.admin = ios_id.decode("utf-8", "replace"), bool(paar.get("admin"))
        return tlv((TLV_STATUS, 4)), vf["geteilt"]
    v.verify = None
    return tlv((TLV_STATUS, zustand + 1), (TLV_FEHLER, HK_F_UNBEKANNT)), None


def _hk_pairings(v, inhalt):
    t = tlv_lesen(inhalt)
    methode = t.get(TLV_METHODE, b"\x00")[0]
    if not v.admin:
        return tlv((TLV_STATUS, 2), (TLV_FEHLER, HK_F_AUTH))
    if methode == 3:                                       # hinzufügen
        pid, pk = t.get(TLV_ID, b"").decode("utf-8", "replace"), t.get(TLV_PUB, b"")
        admin = bool(t.get(TLV_RECHTE, b"\x00")[0] & 1)
        if not pid or len(pk) != 32:
            return tlv((TLV_STATUS, 2), (TLV_FEHLER, HK_F_UNBEKANNT))

        def add(x):
            alt = x["paare"].get(pid)
            if alt and alt["pk"] != pk.hex():
                return HK_F_UNBEKANNT
            if not alt and len(x["paare"]) >= HK_MAX_PAARE:
                return HK_F_VOLL
            x["paare"][pid] = {"pk": pk.hex(), "admin": admin}
            return 0
        fehler = hk_speichern(add)
        return tlv((TLV_STATUS, 2), (TLV_FEHLER, fehler)) if fehler else tlv((TLV_STATUS, 2))
    if methode == 4:                                       # entfernen
        pid = t.get(TLV_ID, b"").decode("utf-8", "replace")
        hk_speichern(lambda x: x["paare"].pop(pid, None))
        melde(f"Apple Home: Kopplung {pid[:8]}… entfernt")
        for andere in list(_hk_lauf["verbindungen"]):
            if andere.paar_id == pid and andere is not v:
                andere.schliessen()
        if v.paar_id == pid:
            v.offen = False                               # nach der Antwort schließen
        if not hk_daten()["paare"]:
            m = _hk_lauf.get("mdns")
            if m:
                m.ankuendigen()
        return tlv((TLV_STATUS, 2))
    if methode == 5:                                       # auflisten
        teile = [(TLV_STATUS, 2)]
        for n, (pid, p) in enumerate(hk_daten()["paare"].items()):
            if n:
                teile.append((TLV_TRENNER, b""))
            teile += [(TLV_ID, pid.encode()), (TLV_PUB, bytes.fromhex(p["pk"])), (TLV_RECHTE, 1 if p.get("admin") else 0)]
        return tlv(*teile)
    return tlv((TLV_STATUS, 2), (TLV_FEHLER, HK_F_UNBEKANNT))


# ------------------------------------------------------------------ Eigenschaften lesen/schreiben
def _hk_lesen(ids, meta=False, ev=False, v=None, db=None):
    zubehoer, karte, nach_id = db or hk_datenbank()
    beschreibung = {(a["aid"], c["iid"]): c for a in zubehoer for s in a["services"] for c in s["characteristics"]}
    aus, fehler = [], False
    for aid, iid in ids:
        c = beschreibung.get((aid, iid))
        if not c:
            aus.append({"aid": aid, "iid": iid, "status": -70409})
            fehler = True
            continue
        if "pr" not in c["perms"]:
            aus.append({"aid": aid, "iid": iid, "status": -70405})
            fehler = True
            continue
        e = {"aid": aid, "iid": iid}
        if (aid, iid) in karte:
            gid, schluessel, fmt = karte[(aid, iid)]
            e["value"] = _hk_wert(nach_id.get(gid), schluessel, fmt)
            if e["value"] is None:
                e["value"] = 0 if fmt == "float" else False
        else:
            e["value"] = c.get("value")
        if meta:
            e.update({k: c[k] for k in ("format", "unit", "minValue", "maxValue", "minStep", "perms", "type") if k in c})
        if ev and v is not None:
            e["ev"] = (aid, iid) in v.abos
        aus.append(e)
    if fehler:
        for e in aus:
            e.setdefault("status", 0)
    return aus, fehler


def _hk_schreiben(v, liste):
    db = hk_datenbank()
    zubehoer, karte, _ = db
    beschreibung = {(a["aid"], c["iid"]): c for a in zubehoer for s in a["services"] for c in s["characteristics"]}
    antworten, fehler = [], False
    for x in liste[:50]:
        try:
            aid, iid = int(x["aid"]), int(x["iid"])
        except (KeyError, TypeError, ValueError):
            fehler = True
            continue
        c = beschreibung.get((aid, iid))
        status = 0
        if not c:
            status = -70409
        elif "ev" in x:
            if "ev" not in c["perms"]:
                status = -70406
            elif x["ev"]:
                v.abos.add((aid, iid))
                if (aid, iid) in karte:                    # Stand beim Abonnieren: Ereignis erst bei Änderung
                    v.gesendet[(aid, iid)] = _hk_lesen([(aid, iid)], db=db)[0][0].get("value")
            else:
                v.abos.discard((aid, iid))
        if "value" in x and status == 0 and c:
            if "pw" not in c["perms"]:
                status = -70404
            elif c["type"] == "14":                        # „Identifizieren“: nichts zu tun
                melde("Apple Home: Identifizieren")
            elif (aid, iid) in karte and karte[(aid, iid)][1] == "an":
                try:
                    smarthome_schalten(karte[(aid, iid)][0], bool(x["value"]), "Apple Home")
                    v.gesendet[(aid, iid)] = bool(x["value"])
                except (ValueError, TuyaFehler, OSError) as e:
                    melde(f"Apple Home: schalten ging nicht: {e}")
                    status = -70402
            else:
                status = -70404
        fehler = fehler or status != 0
        antworten.append({"aid": aid, "iid": iid, "status": status})
    return antworten, fehler


def _hk_ids(text):
    ids = []
    for teil in (text or "").split(",")[:100]:
        a, _, i = teil.partition(".")
        if a.isdigit() and i.isdigit():
            ids.append((int(a), int(i)))
    return ids


def hk_bearbeiten(v):
    from cryptography.hazmat.primitives.ciphers.aead import ChaCha20Poly1305  # noqa: F401 (früh prüfen)
    while v.offen:
        methode, pfad, kopf, inhalt = v.anfrage()
        u = urllib.parse.urlparse(pfad)
        tlv_typ = "application/pairing+tlv8"
        if u.path == "/pair-setup" and methode == "POST":
            v.antworten(200, _hk_pair_setup(v, inhalt), tlv_typ)
            continue
        if u.path == "/pair-verify" and methode == "POST":
            antwort, geteilt = _hk_pair_verify(v, inhalt)
            v.antworten(200, antwort, tlv_typ)
            if geteilt:                                    # ab jetzt verschlüsselt
                v.lesen_schluessel = _hk_hkdf(geteilt, b"Control-Salt", b"Control-Write-Encryption-Key")
                v.schreiben_schluessel = _hk_hkdf(geteilt, b"Control-Salt", b"Control-Read-Encryption-Key")
                v.klar, v.zaehler_ein, v.zaehler_aus = b"", 0, 0
                v._entschluesseln()                         # schon mitgeschickte (verschlüsselte) Bytes
                try:
                    v.sock.settimeout(None)                 # gekoppelte iPhones halten die Verbindung lange offen
                except OSError:
                    pass
            continue
        if u.path == "/identify" and methode == "POST":
            if hk_gekoppelt():
                v.antworten(400, json.dumps({"status": -70401}).encode())
            else:
                melde("Apple Home: Identifizieren")
                v.antworten(204)
            continue
        if not v.lesen_schluessel:
            v.antworten(470, json.dumps({"status": -70401}).encode())
            continue
        if u.path == "/accessories" and methode == "GET":
            db = hk_datenbank()
            zubehoer = db[0]
            ids = [(a["aid"], c["iid"]) for a in zubehoer for s in a["services"] for c in s["characteristics"]
                   if "pr" in c["perms"] and "value" not in c]
            werte = {(w["aid"], w["iid"]): w.get("value") for w in _hk_lesen(ids, db=db)[0]}
            for a in zubehoer:                              # aktuelle Werte eintragen
                for s in a["services"]:
                    for c in s["characteristics"]:
                        if (a["aid"], c["iid"]) in werte:
                            c["value"] = werte[(a["aid"], c["iid"])]
            v.antworten(200, json.dumps({"accessories": zubehoer}, separators=(",", ":")).encode())
        elif u.path == "/characteristics" and methode == "GET":
            q = urllib.parse.parse_qs(u.query)
            werte, fehler = _hk_lesen(_hk_ids(q.get("id", [""])[0]), q.get("meta", ["0"])[0] == "1"
                                      or q.get("type", ["0"])[0] == "1", q.get("ev", ["0"])[0] == "1", v)
            v.antworten(207 if fehler else 200, json.dumps({"characteristics": werte}, separators=(",", ":")).encode())
        elif u.path == "/characteristics" and methode == "PUT":
            try:
                liste = json.loads(inhalt or b"{}").get("characteristics") or []
            except (ValueError, AttributeError):
                v.antworten(400, json.dumps({"status": -70410}).encode())
                continue
            antworten, fehler = _hk_schreiben(v, liste if isinstance(liste, list) else [])
            if fehler:
                v.antworten(207, json.dumps({"characteristics": antworten}, separators=(",", ":")).encode())
            else:
                v.antworten(204)
        elif u.path == "/prepare" and methode == "PUT":
            v.antworten(200, json.dumps({"status": 0}).encode())
        elif u.path == "/pairings" and methode == "POST":
            v.antworten(200, _hk_pairings(v, inhalt), tlv_typ)
        else:
            v.antworten(404, json.dumps({"status": -70409}).encode())


def _hk_verbindung_laufen(v):
    _hk_lauf["verbindungen"].add(v)
    HK_STATUS["verbindungen"] = len(_hk_lauf["verbindungen"])
    try:
        hk_bearbeiten(v)
    except (ConnectionError, OSError, ValueError, UnicodeError, struct.error, IndexError):
        pass                                            # kaputte Anfrage (z. B. leeres TLV): still schließen
    except Exception as e:
        if v.offen:
            melde(f"Apple Home: Verbindung {v.adresse[0]}: {type(e).__name__}: {e}")
    finally:
        v.schliessen()
        _hk_lauf["verbindungen"].discard(v)
        HK_STATUS["verbindungen"] = len(_hk_lauf["verbindungen"])
        if _hk_lauf.get("setup") and _hk_lauf["setup"]["v"] is v:
            _hk_lauf["setup"] = None


def _hk_ereignisse():
    """Geänderte Werte an alle Verbindungen mit Abo schicken."""
    verbindungen = [v for v in list(_hk_lauf["verbindungen"]) if v.abos and v.schreiben_schluessel and v.offen]
    if not verbindungen:
        return
    alle = sorted({k for v in verbindungen for k in v.abos})
    werte, _ = _hk_lesen(alle)
    nach = {(w["aid"], w["iid"]): w.get("value") for w in werte if "value" in w}
    for v in verbindungen:
        for k in v.abos:                                   # gerade abonniert: erst ab der nächsten Änderung melden
            if k in nach and k not in v.gesendet:
                v.gesendet[k] = nach[k]
        neu = [{"aid": a, "iid": i, "value": nach[(a, i)]} for (a, i) in sorted(v.abos)
               if (a, i) in nach and v.gesendet.get((a, i)) != nach[(a, i)]]
        if not neu:
            continue
        try:
            v.ereignis(neu)
            for e in neu:
                v.gesendet[(e["aid"], e["iid"])] = e["value"]
        except OSError:
            v.schliessen()


def homekit_starten(port):
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server.bind(("0.0.0.0", port))
    server.listen(8)
    server.settimeout(1.0)
    mdns = HkMdns(port)
    _hk_lauf.update(server=server, mdns=mdns)
    threading.Thread(target=mdns.schleife, daemon=True, name="homekit-mdns").start()
    HK_STATUS.update(laeuft=True, fehler="", port=port)
    melde(f"Apple Home: HomeKit-Bridge läuft auf Port {port}")
    return server, mdns


def homekit_stoppen():
    server, mdns = _hk_lauf.get("server"), _hk_lauf.get("mdns")
    _hk_lauf.update(server=None, mdns=None)
    if mdns:
        mdns.stoppen()
    if server:
        try:
            server.close()
        except OSError:
            pass
    for v in list(_hk_lauf["verbindungen"]):
        v.schliessen()
    HK_STATUS.update(laeuft=False, port=0)


def homekit_schleife():
    while True:
        st = lade_smarthome()
        stand = SH_STAND["nr"]
        if not st["homekit"]["an"]:
            HK_STATUS.update(laeuft=False, fehler="")
            while SH_STAND["nr"] == stand:
                time.sleep(1)
            continue
        try:
            server, _ = homekit_starten(int(st["homekit"]["port"]))
        except (OSError, ValueError) as e:
            HK_STATUS.update(laeuft=False, fehler=str(e))
            melde(f"Apple Home: Start ging nicht: {e}")
            ende = time.time() + 60
            while time.time() < ende and SH_STAND["nr"] == stand:
                time.sleep(1)
            continue
        try:
            hk_datenbank()                                  # aids vergeben, c# stimmt schon bei der Ankündigung
            naechstes, zaehler = time.time() + HK_EREIGNIS_TAKT_S, SH_ZAEHLER["n"]
            while SH_STAND["nr"] == stand:
                try:
                    sock, adresse = server.accept()
                except socket.timeout:
                    sock = None
                if sock:
                    if len(_hk_lauf["verbindungen"]) >= HK_MAX_VERBINDUNGEN:
                        sock.close()
                    else:
                        sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                        sock.settimeout(60)                 # ohne Kopplung nicht ewig offen halten
                        threading.Thread(target=_hk_verbindung_laufen, args=(HkVerbindung(sock, adresse),),
                                         daemon=True, name="homekit-verbindung").start()
                if time.time() >= naechstes or SH_ZAEHLER["n"] != zaehler:
                    zaehler = SH_ZAEHLER["n"]
                    naechstes = time.time() + HK_EREIGNIS_TAKT_S
                    try:
                        hk_datenbank()
                        _hk_ereignisse()
                    except Exception as e:                  # die Schleife darf nie sterben
                        melde(f"Apple Home: {e}")
        finally:
            homekit_stoppen()


aufgabe_anmelden("smarthome-homekit", homekit_schleife)       # startet start.py (bausteine/einhaengen.py)
