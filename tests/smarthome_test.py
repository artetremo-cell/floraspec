#!/usr/bin/env python3
"""Test für die Smarthome-Bausteine: Siri-Fragen, MQTT (Home Assistant) gegen einen Schein-Broker und HomeKit mit
einem selbst gebauten „iPhone“ (Koppeln mit SRP, Verbinden, Geräte lesen, Steckdose schalten, Ereignisse).

    python3 tests/smarthome_test.py

Braucht Pillow und cryptography (wie FloraSpec selbst).
"""
import hashlib
import json
import os
import secrets
import socket
import struct
import sys
import tempfile
import threading
import time
from pathlib import Path

WURZEL = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(WURZEL))
os.environ["FLORASPEC_DATEN"] = tempfile.mkdtemp(prefix="floraspec-smarthome-")
os.environ["FLORASPEC_BILDER"] = os.path.join(os.environ["FLORASPEC_DATEN"], "bilder")

import modulquelle  # noqa: E402
modulquelle.bereitstellen(os.environ["FLORASPEC_DATEN"])
import floraspec as fs  # noqa: E402
from cryptography.hazmat.primitives import serialization  # noqa: E402
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey  # noqa: E402
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey  # noqa: E402
from cryptography.hazmat.primitives.ciphers.aead import ChaCha20Poly1305  # noqa: E402

FEHLER = []


def ok(bedingung, text):
    print(("ok    " if bedingung else "FEHLER") + "  " + text)
    if not bedingung:
        FEHLER.append(text)


# ------------------------------------------------------------------ Schein-Geräte
GERAETE = [
    {"id": "kamera-1-klima0", "art": "klima", "name": "Lucy", "kamera": "kamera-1", "zeit": "2026-12-13T10:00:00",
     "alt": False, "werte": {"temp": 24.3, "rlf": 58.0, "vpd": 1.21}},
    {"id": "kamera-1-boden", "art": "boden", "name": "Lucy Boden", "kamera": "kamera-1", "zeit": "2026-12-13T10:00:00",
     "alt": False, "werte": {"boden": 41}},
    {"id": "kamera-1-grow", "art": "grow", "name": "Godfather", "kamera": "kamera-1", "zeit": "", "alt": False,
     "werte": {"tag": 4}},
    {"id": "st-s1", "art": "steckdose", "name": "Licht Zelt", "aufgabe": "licht", "modus": "licht", "erreichbar": True,
     "zeit": "", "alt": False, "werte": {"an": True, "watt": 120.0, "kwh_heute": 1.2}},
    {"id": "st-s2", "art": "steckdose", "name": "Abluft", "aufgabe": "abluft", "modus": "hand", "erreichbar": True,
     "zeit": "", "alt": False, "werte": {"an": False, "kwh_heute": 0.1}},
]
GESCHALTET = []


def schein_geraete(alle=False, frisch=False):
    st = fs.lade_smarthome()
    aus = []
    for g in GERAETE:
        g = dict(g, standardname=g["name"], aus=g["id"] in st["aus"])
        if st["namen"].get(g["id"]):
            g["name"] = st["namen"][g["id"]]
        if alle or not g["aus"]:
            aus.append(g)
    return aus


def schein_schalten(form):
    sid, an = form["id"][0], form["an"][0] == "1"
    GESCHALTET.append((sid, an, form["minuten"][0]))
    for g in GERAETE:
        if g["id"] == "st-" + sid:
            g["werte"]["an"] = an


fs.smarthome_geraete = schein_geraete
fs.steckdose_schalten = schein_schalten
fs.melde = lambda text: None

# ------------------------------------------------------------------ 1. Einstellungen: alles aus ab Werk
st = fs.lade_smarthome()
ok(not st["mqtt"]["an"] and not st["homekit"]["an"] and not st["schluessel"], "ab Werk: MQTT, HomeKit und Schlüssel aus")
fs.smarthome_speichern(lambda d: d["mqtt"].update(passwort="geheim123", benutzer="fs"))
roh = json.loads((fs.SMARTHOME_DATEI).read_text())
ok(roh["mqtt"]["passwort"].startswith("enc1:") and fs.lade_smarthome()["mqtt"]["passwort"] == "geheim123",
   "MQTT-Passwort verschlüsselt gespeichert, entschlüsselt gelesen")
if os.name == "posix":
    ok((fs.SMARTHOME_DATEI).stat().st_mode & 0o077 == 0, "smarthome.json nur für den Benutzer lesbar")

# ------------------------------------------------------------------ 2. Siri-Fragen
fs.sprachen_laden()
fs.sprache_setzen("de")
a = fs.smarthome_frage("Wie warm ist es bei Lucy?")
ok("24,3" in a and "Lucy" in a and "Boden" not in a, f"Temperatur bei Lucy: {a}")
a = fs.smarthome_frage("wie feucht ist der boden bei lucy")
ok("41" in a, f"Boden bei Lucy: {a}")
a = fs.smarthome_frage("Wie geht's Lucy")
ok("24,3" in a and "58" in a and "41" in a, f"Status Lucy (Klima + Boden): {a}")
a = fs.smarthome_frage("VPD bei Lucy")
ok("1,21" in a and "58" not in a, f"VPD: {a}")
a = fs.smarthome_frage("Ist das Licht Zelt an?")
ok("an" in a and "120" in a and not GESCHALTET, f"Frage nach Steckdose schaltet nicht: {a}")
a = fs.smarthome_frage("Schalte Licht Zelt aus", schalten_erlaubt=False)
ok(not GESCHALTET and "nicht" in a, f"Schlüssel ohne Schaltrecht: {a}")
a = fs.smarthome_frage("Schalte Licht Zelt aus")
ok(GESCHALTET[-1][:2] == ("s1", False) and GESCHALTET[-1][2] == "60", f"Licht Zelt aus (Übersteuern 60 min): {a}")
a = fs.smarthome_frage("Abluft einschalten")
ok(GESCHALTET[-1][:2] == ("s2", True), f"Abluft an: {a}")
a = fs.smarthome_frage("Welcher Tag im Durchgang?")
ok("4" in a, f"Tag im Durchgang: {a}")
fs.smarthome_speichern(lambda d: d["aus"].append("kamera-1-boden"))
a = fs.smarthome_frage("wie feucht ist der boden bei lucy")
ok("41" not in a, f"ausgeblendetes Gerät taucht nicht auf: {a}")
fs.smarthome_speichern(lambda d: d.__setitem__("aus", []))
try:
    fs.smarthome_schalten("kamera-1-klima0", True)
    ok(False, "Klima-Gerät lässt sich nicht schalten")
except ValueError:
    ok(True, "Klima-Gerät lässt sich nicht schalten")

# ------------------------------------------------------------------ 3. Schlüssel
tok, e = fs.smarthome_schluessel_neu("iPhone", False)
roh = (fs.SMARTHOME_DATEI).read_text()
ok(tok not in roh and hashlib.sha256(tok.encode()).hexdigest() in roh, "Schlüssel nur als SHA-256 gespeichert")
ok(fs.smarthome_schluessel_pruefen("Bearer " + tok, "1.2.3.4")["id"] == e["id"], "richtiger Schlüssel wird erkannt")
t0 = time.time()
ok(fs.smarthome_schluessel_pruefen("Bearer " + "0" * 48, "1.2.3.4") is None and time.time() - t0 >= 0.6,
   "falscher Schlüssel: abgelehnt und gebremst")


# ------------------------------------------------------------------ 4. MQTT gegen einen Schein-Broker
class ScheinBroker(threading.Thread):
    def __init__(self):
        super().__init__(daemon=True)
        self.server = socket.socket()
        self.server.bind(("127.0.0.1", 0))
        self.server.listen(1)
        self.port = self.server.getsockname()[1]
        self.connect, self.publish, self.abos = None, {}, []
        self.client = None

    def lesen(self, s):
        kopf = s.recv(1)
        if not kopf:
            raise ConnectionError
        n, mal = 0, 1
        while True:
            b = s.recv(1)[0]
            n += (b & 0x7F) * mal
            mal *= 128
            if not b & 0x80:
                break
        daten = b""
        while len(daten) < n:
            daten += s.recv(n - len(daten))
        return kopf[0], daten

    def senden_an_client(self, thema, inhalt):
        t = thema.encode()
        nutz = struct.pack(">H", len(t)) + t + inhalt
        self.client.sendall(bytes([0x30, len(nutz)]) + nutz)

    def run(self):
        s, _ = self.server.accept()
        self.client = s
        try:
            while True:
                kopf, daten = self.lesen(s)
                art = kopf & 0xF0
                if art == 0x10:
                    self.connect = daten
                    s.sendall(b"\x20\x02\x00\x00")
                elif art == 0x30:
                    tl = struct.unpack(">H", daten[:2])[0]
                    self.publish[daten[2:2 + tl].decode()] = (daten[2 + tl:], bool(kopf & 1))
                elif art == 0x80:
                    nr, rest = daten[:2], daten[2:]
                    while rest:
                        tl = struct.unpack(">H", rest[:2])[0]
                        self.abos.append(rest[2:2 + tl].decode())
                        rest = rest[3 + tl:]
                    s.sendall(b"\x90\x03" + nr + b"\x00")
                elif art == 0xC0:
                    s.sendall(b"\xd0\x00")
                elif art == 0xE0:
                    break
        except (ConnectionError, OSError, IndexError):
            pass


broker = ScheinBroker()
broker.start()
fs.smarthome_speichern(lambda d: d["mqtt"].update(an=True, host="127.0.0.1", port=broker.port, benutzer="fs",
                                                  passwort="geheim123"))
threading.Thread(target=fs.mqtt_schleife, daemon=True).start()
ende = time.time() + 10
while time.time() < ende and "floraspec/kamera-1-klima0/zustand" not in broker.publish:
    time.sleep(0.1)
c = broker.connect or b""
ok(b"MQTT" in c and b"fs" in c and b"geheim123" in c and b"floraspec/status" in c, "CONNECT mit Benutzer, Passwort und Letztem Willen")
ok(broker.publish.get("floraspec/status") == (b"online", True), "Status online (behalten)")
cfg = broker.publish.get("homeassistant/sensor/floraspec_kamera_1_klima0_temp/config")
cfgj = json.loads(cfg[0]) if cfg else {}
ok(cfgj.get("device_class") == "temperature" and cfgj.get("unit_of_measurement") == "°C" and cfg[1]
   and cfgj.get("state_topic") == "floraspec/kamera-1-klima0/zustand" and cfgj["device"]["name"] == "Lucy",
   "Discovery: Temperatur-Sensor für Lucy")
sw = broker.publish.get("homeassistant/switch/floraspec_st_s1/config")
swj = json.loads(sw[0]) if sw else {}
ok(swj.get("command_topic") == "floraspec/st-s1/setzen" and swj["device"]["name"] == "Licht Zelt", "Discovery: Schalter Licht Zelt")
zj = json.loads(broker.publish["floraspec/kamera-1-klima0/zustand"][0]) if "floraspec/kamera-1-klima0/zustand" in broker.publish else {}
ok(zj.get("temp") == 24.3 and zj.get("vpd") == 1.21, "Zustand Lucy: Werte als JSON")
ok("floraspec/+/setzen" in broker.abos and "homeassistant/status" in broker.abos, "abonniert Befehle und HA-Status")
anzahl = len(GESCHALTET)
broker.senden_an_client("floraspec/st-s1/setzen", b"ON")
ende = time.time() + 5
while time.time() < ende and len(GESCHALTET) == anzahl:
    time.sleep(0.1)
ok(len(GESCHALTET) > anzahl and GESCHALTET[-1][:2] == ("s1", True), "Befehl ON aus Home Assistant schaltet die Steckdose")
# Gerät verschwindet → leere config
weg = GERAETE.pop(1)
fs.smarthome_wecken()
ende = time.time() + 5
while time.time() < ende and broker.publish.get("homeassistant/sensor/floraspec_kamera_1_boden_boden/config", (b"x",))[0] != b"":
    time.sleep(0.1)
ok(broker.publish.get("homeassistant/sensor/floraspec_kamera_1_boden_boden/config", (b"x",))[0] == b"",
   "verschwundenes Gerät wird in Home Assistant entfernt (leere config)")
GERAETE.insert(1, weg)
fs.smarthome_speichern(lambda d: d["mqtt"].update(an=False))
ende = time.time() + 5
while time.time() < ende and fs.MQTT_STATUS["verbunden"]:
    time.sleep(0.1)
ok(not fs.MQTT_STATUS["verbunden"] and broker.publish.get("floraspec/status") == (b"offline", True),
   "abschalten: meldet offline und trennt")


# ------------------------------------------------------------------ 5. HomeKit mit einem Schein-iPhone
def tlv(*paare):
    return fs.tlv(*paare)


class SrpClient:
    def __init__(self, code):
        self.code = code
        self.a = int.from_bytes(secrets.token_bytes(32), "big")
        self.A = pow(fs.SRP_G, self.a, fs.SRP_N)
        self.A_b = self.A.to_bytes(384, "big")

    def beweis(self, salz, B_b):
        H = lambda *x: hashlib.sha512(b"".join(x)).digest()
        N, g = fs.SRP_N, fs.SRP_G
        k = int.from_bytes(H(N.to_bytes(384, "big"), g.to_bytes(384, "big")), "big")
        x = int.from_bytes(H(salz, H(b"Pair-Setup:" + self.code.encode())), "big")
        B = int.from_bytes(B_b, "big")
        u = int.from_bytes(H(self.A_b, B_b), "big")
        S = pow((B - k * pow(g, x, N)) % N, self.a + u * x, N)
        self.K = H(S.to_bytes(384, "big"))
        hn, hg = H(N.to_bytes(384, "big")), H(bytes([g]))
        self.M = H(bytes(a ^ b for a, b in zip(hn, hg)), H(b"Pair-Setup"), salz, self.A_b, B_b, self.K)
        return self.M


class ScheinIPhone:
    def __init__(self, port):
        self.s = socket.create_connection(("127.0.0.1", port), timeout=10)
        self.lesen_k = self.schreiben_k = None
        self.ein = self.aus = 0
        self.puffer = b""
        self.ereignisse = []

    def _roh(self, n):
        while len(self.puffer) < n:
            b = self.s.recv(65536)
            if not b:
                raise ConnectionError
            self.puffer += b
        x, self.puffer = self.puffer[:n], self.puffer[n:]
        return x

    def _klar_lesen(self):
        if not self.lesen_k:
            return self._roh(1)
        laenge = self._roh(2)
        n = struct.unpack("<H", laenge)[0]
        daten = self._roh(n + 16)
        nonce = struct.pack("<LQ", 0, self.ein)
        self.ein += 1
        return ChaCha20Poly1305(self.lesen_k).decrypt(nonce, daten, laenge)

    def antwort(self):
        buf = b""
        while b"\r\n\r\n" not in buf:
            buf += self._klar_lesen()
        kopf, rest = buf.split(b"\r\n\r\n", 1)
        zeilen = kopf.decode().split("\r\n")
        laenge = 0
        for z in zeilen[1:]:
            if z.lower().startswith("content-length:"):
                laenge = int(z.split(":")[1])
        while len(rest) < laenge:
            rest += self._klar_lesen()
        if not self.lesen_k and len(rest) > laenge:
            self.puffer = rest[laenge:] + self.puffer
        status = zeilen[0]
        if status.startswith("EVENT"):
            self.ereignisse.append(json.loads(rest[:laenge]))
            return self.antwort()
        return int(status.split(" ")[1]), rest[:laenge]

    def anfrage(self, methode, pfad, inhalt=b"", typ="application/pairing+tlv8"):
        daten = f"{methode} {pfad} HTTP/1.1\r\nHost: test\r\nContent-Type: {typ}\r\nContent-Length: {len(inhalt)}\r\n\r\n".encode() + inhalt
        if self.schreiben_k:
            laenge = struct.pack("<H", len(daten))
            nonce = struct.pack("<LQ", 0, self.aus)
            self.aus += 1
            daten = laenge + ChaCha20Poly1305(self.schreiben_k).encrypt(nonce, daten, laenge)
        self.s.sendall(daten)
        return self.antwort()


hk_sk = Ed25519PrivateKey.generate()
hk_pk = hk_sk.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
IOS_ID = b"11111111-2222-3333-4444-555555555555"


def koppeln(port, code):
    p = ScheinIPhone(port)
    code_, inhalt = p.anfrage("POST", "/pair-setup", tlv((6, 1), (0, 0)))
    t = fs.tlv_lesen(inhalt)
    if 7 in t:
        return t[7][0]
    srp = SrpClient(code)
    M = srp.beweis(t[2], t[3])
    _, inhalt = p.anfrage("POST", "/pair-setup", tlv((6, 3), (3, srp.A_b), (4, M)))
    t = fs.tlv_lesen(inhalt)
    if 7 in t:
        return t[7][0]
    x = fs._hk_hkdf(srp.K, b"Pair-Setup-Controller-Sign-Salt", b"Pair-Setup-Controller-Sign-Info")
    sub = tlv((1, IOS_ID), (3, hk_pk), (10, hk_sk.sign(x + IOS_ID + hk_pk)))
    schl = fs._hk_hkdf(srp.K, b"Pair-Setup-Encrypt-Salt", b"Pair-Setup-Encrypt-Info")
    enc = ChaCha20Poly1305(schl).encrypt(fs._hk_nonce(b"PS-Msg05"), sub, None)
    _, inhalt = p.anfrage("POST", "/pair-setup", tlv((6, 5), (5, enc)))
    t = fs.tlv_lesen(inhalt)
    sub = fs.tlv_lesen(ChaCha20Poly1305(schl).decrypt(fs._hk_nonce(b"PS-Msg06"), t[5], None))
    x = fs._hk_hkdf(srp.K, b"Pair-Setup-Accessory-Sign-Salt", b"Pair-Setup-Accessory-Sign-Info")
    Ed25519PublicKey.from_public_bytes(sub[3]).verify(sub[10], x + sub[1] + sub[3])
    return sub[3]


def verbinden(port, acc_pk):
    p = ScheinIPhone(port)
    eigen = X25519PrivateKey.generate()
    pub = eigen.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    _, inhalt = p.anfrage("POST", "/pair-verify", tlv((6, 1), (3, pub)))
    t = fs.tlv_lesen(inhalt)
    geteilt = eigen.exchange(X25519PublicKey.from_public_bytes(t[3]))
    schl = fs._hk_hkdf(geteilt, b"Pair-Verify-Encrypt-Salt", b"Pair-Verify-Encrypt-Info")
    sub = fs.tlv_lesen(ChaCha20Poly1305(schl).decrypt(fs._hk_nonce(b"PV-Msg02"), t[5], None))
    Ed25519PublicKey.from_public_bytes(acc_pk).verify(sub[10], t[3] + sub[1] + pub)
    sig = hk_sk.sign(pub + IOS_ID + t[3])
    enc = ChaCha20Poly1305(schl).encrypt(fs._hk_nonce(b"PV-Msg03"), tlv((1, IOS_ID), (10, sig)), None)
    _, inhalt = p.anfrage("POST", "/pair-verify", tlv((6, 3), (5, enc)))
    if 7 in fs.tlv_lesen(inhalt):
        return None
    p.lesen_k = fs._hk_hkdf(geteilt, b"Control-Salt", b"Control-Read-Encryption-Key")
    p.schreiben_k = fs._hk_hkdf(geteilt, b"Control-Salt", b"Control-Write-Encryption-Key")
    return p


ok(fs.hk_setup_uri({"setup_code": "518-08-582", "setup_id": "1QJ8"}) == "X-HM://0024BRZUU1QJ8",
   "Setup-URI für den QR-Code (Bridge, IP) wie HAP-python sie bildet")
with socket.socket() as s:
    s.bind(("127.0.0.1", 0))
    hk_port = s.getsockname()[1]
fs.HkMdns.__init__ = lambda self, port: (setattr(self, "laeuft", True), setattr(self, "port", port))[0]
fs.HkMdns.schleife = lambda self: None
fs.HkMdns.stoppen = lambda self: None
fs.HkMdns.ankuendigen = lambda self, abschied=False: None
fs.smarthome_speichern(lambda d: d["homekit"].update(an=True, port=hk_port))
threading.Thread(target=fs.homekit_schleife, daemon=True).start()
ende = time.time() + 10
while time.time() < ende and not fs.HK_STATUS["laeuft"]:
    time.sleep(0.1)
ok(fs.HK_STATUS["laeuft"], "HomeKit-Bridge startet nach dem Einschalten")
code = fs.hk_daten()["setup_code"]
falsch = "111-22-333" if code != "111-22-333" else "111-22-334"
ok(koppeln(hk_port, falsch) == fs.HK_F_AUTH, "Koppeln mit falschem Code: abgelehnt")
acc_pk = koppeln(hk_port, code)
ok(isinstance(acc_pk, bytes) and len(acc_pk) == 32 and fs.hk_gekoppelt(), "Koppeln mit richtigem Code (SRP, Ed25519)")
ok(koppeln(hk_port, code) == fs.HK_F_NICHT_JETZT, "zweites Koppeln abgelehnt, solange gekoppelt")
p = verbinden(hk_port, acc_pk)
ok(p is not None, "Verbinden (pair-verify) und verschlüsseln")
code_, inhalt = p.anfrage("GET", "/accessories")
zub = json.loads(inhalt)["accessories"] if code_ == 200 else []
namen = {next(c["value"] for c in a["services"][0]["characteristics"] if c["type"] == "23"): a for a in zub}
ok(code_ == 200 and {"FloraSpec", "Lucy", "Lucy Boden", "Licht Zelt", "Abluft"} <= set(namen) and "Godfather" not in namen,
   f"/accessories: Bridge, Lucy, Boden, Steckdosen ({', '.join(namen)})")
lucy = namen.get("Lucy", {"aid": 0, "services": []})
temp = next((c for s in lucy["services"] for c in s["characteristics"] if c["type"] == "11"), {})
ok(temp.get("value") == 24.3, "Lucy: Temperatursensor mit 24,3 °C")
ok(any(s["type"] == "43" for s in namen.get("Licht Zelt", {"services": []})["services"])
   and any(s["type"] == "47" for s in namen.get("Abluft", {"services": []})["services"]), "Licht als Lampe, Abluft als Steckdose")
licht = namen.get("Licht Zelt", {"aid": 0})["aid"]
code_, inhalt = p.anfrage("GET", f"/characteristics?id={licht}.9,{lucy['aid']}.11")
werte = {(w["aid"], w["iid"]): w["value"] for w in json.loads(inhalt)["characteristics"]} if code_ == 200 else {}
ok(code_ == 200 and werte.get((lucy["aid"], 11)) == 58.0, "Eigenschaften lesen (Luftfeuchte Lucy)")
anzahl = len(GESCHALTET)
code_, _ = p.anfrage("PUT", "/characteristics", json.dumps({"characteristics": [{"aid": licht, "iid": 9, "ev": True},
                                                                                 {"aid": lucy["aid"], "iid": 9, "ev": True}]}).encode(),
                     "application/hap+json")
ok(code_ == 204, "Ereignisse abonnieren")
code_, _ = p.anfrage("PUT", "/characteristics", json.dumps({"characteristics": [{"aid": licht, "iid": 9, "value": False}]}).encode(),
                     "application/hap+json")
ok(code_ == 204 and len(GESCHALTET) > anzahl and GESCHALTET[-1][:2] == ("s1", False), "Siri/Home: Licht Zelt ausschalten")
GERAETE[0]["werte"]["temp"] = 25.0
fs.smarthome_wecken()
p.s.settimeout(10)
try:
    p.antwort() if not p.ereignisse else None
except (socket.timeout, ValueError, IndexError):
    pass
ev = [w for e in p.ereignisse for w in e["characteristics"]]
ok(any(w["aid"] == lucy["aid"] and w["iid"] == 9 and w["value"] == 25.0 for w in ev), "Ereignis: neue Temperatur kommt von selbst")
roh = fs.HK_DATEI.read_text()
ok("enc1:" in roh and json.loads(roh)["ltsk"].startswith("enc1:"), "geheimer Schlüssel der Bridge verschlüsselt gespeichert")
fs.smarthome_speichern(lambda d: d["homekit"].update(an=False))
ende = time.time() + 5
while time.time() < ende and fs.HK_STATUS["laeuft"]:
    time.sleep(0.1)
try:
    socket.create_connection(("127.0.0.1", hk_port), timeout=2).close()
    zu = False
except OSError:
    zu = True
ok(not fs.HK_STATUS["laeuft"] and zu, "abschalten: Bridge aus, Port zu")

print()
if FEHLER:
    print(f"{len(FEHLER)} FEHLER")
    sys.exit(1)
print("alles ok")
