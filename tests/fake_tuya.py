"""Attrappe einer Tuya-Steckdose (Protokoll 3.3 oder 3.5) für die Tests: lauscht auf einem TCP-Port, spricht das
Protokoll mit dem Local Key, merkt sich Schalter (dp 1) und liefert Strom (dp 18/19/20, nur wenn an).

    st = FakeTuya("3.5", "0123456789abcdef"); st.starten(); … st.port, st.dps, st.befehle
"""
import hashlib
import hmac
import json
import os
import socket
import struct
import threading
import zlib

from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM


def _ecb(key, daten, verschl=True):
    c = Cipher(algorithms.AES(key), modes.ECB())
    if verschl:
        n = 16 - len(daten) % 16
        e = c.encryptor()
        return e.update(daten + bytes([n]) * n) + e.finalize()
    d = c.decryptor()
    roh = d.update(daten) + d.finalize()
    return roh[:-roh[-1]]


class FakeTuya:
    def __init__(self, version, key, watt=120.0):
        self.version, self.key, self.watt = version, key.encode(), watt
        self.dps = {"1": False, "9": 0, "18": 0, "19": 0, "20": 2310, "26": 0, "38": "memory"}
        self.befehle = []                       # ("status"|"setzen", wert)
        self.sperre = threading.Lock()
        self.srv = socket.socket()
        self.srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.srv.bind(("127.0.0.1", 0))
        self.port = self.srv.getsockname()[1]

    def schalter(self, an):
        """Wie ein Druck auf den Knopf der Steckdose (oder die App)."""
        with self.sperre:
            self.dps["1"] = bool(an)
            self._strom()

    def _strom(self):
        an = self.dps["1"]
        self.dps.update({"19": int(self.watt * 10) if an else 0, "18": int(self.watt / 0.231) if an else 0})

    def starten(self):
        self.srv.listen(5)
        threading.Thread(target=self._schleife, daemon=True).start()
        return self

    def _schleife(self):
        while True:
            try:
                c, _ = self.srv.accept()
            except OSError:
                return
            threading.Thread(target=self._verbindung, args=(c,), daemon=True).start()

    # --- Rahmen ---
    def _genau(self, c, n):
        b = b""
        while len(b) < n:
            t = c.recv(n - len(b))
            if not t:
                raise ConnectionError
            b += t
        return b

    def _lesen(self, c, sitzung):
        anfang = self._genau(c, 4)
        if self.version == "3.5":
            rest = self._genau(c, 14)
            _, seq, cmd, laenge = struct.unpack(">HIII", rest)
            k = self._genau(c, laenge + 4)
            return cmd, AESGCM(sitzung).decrypt(k[:12], k[12:laenge], rest)
        seq, cmd, laenge = struct.unpack(">3I", self._genau(c, 12))
        k = self._genau(c, laenge)
        nutz = k[:-8]
        if nutz[:3] == b"3.3":
            nutz = nutz[15:]
        return cmd, _ecb(self.key, nutz, False) if nutz else nutz

    def _senden(self, c, sitzung, cmd, nutz, seq=1):
        if self.version == "3.5":
            nutz = bytes(4) + nutz                           # Rückgabecode 0
            kopf = struct.pack(">IHIII", 0x6699, 0, seq, cmd, len(nutz) + 28)
            iv = os.urandom(12)
            c.sendall(kopf + iv + AESGCM(sitzung).encrypt(iv, nutz, kopf[4:]) + struct.pack(">I", 0x9966))
            return
        nutz = _ecb(self.key, nutz) if nutz else b""
        if cmd == 0x08:
            nutz = b"3.3" + bytes(12) + nutz
        roh = struct.pack(">4I", 0x55AA, seq, cmd, len(nutz) + 12) + struct.pack(">I", 0) + nutz
        c.sendall(roh + struct.pack(">I", zlib.crc32(roh) & 0xFFFFFFFF) + struct.pack(">I", 0xAA55))

    def _verbindung(self, c):
        c.settimeout(10)
        sitzung = self.key
        try:
            while True:
                cmd, klar = self._lesen(c, sitzung)
                if cmd == 0x03:                                          # Schlüssel aushandeln (3.5)
                    n_c, n_d = klar[:16], os.urandom(16)
                    self._senden(c, sitzung, 0x04, n_d + hmac.new(self.key, n_c, hashlib.sha256).digest())
                    cmd, klar = self._lesen(c, sitzung)
                    if cmd != 0x05 or klar[:32] != hmac.new(self.key, n_d, hashlib.sha256).digest():
                        return
                    x = bytes(a ^ b for a, b in zip(n_c, n_d))
                    sitzung = AESGCM(self.key).encrypt(n_c[:12], x, None)[:16]
                    continue
                if klar[:3] in (b"3.5", b"3.4"):
                    klar = klar[15:]
                j = json.loads(klar or b"{}")
                if cmd in (0x10, 0x0A):
                    with self.sperre:
                        self.befehle.append(("status", None))
                        self._strom()
                        antwort = {"dps": dict(self.dps)}
                    self._senden(c, sitzung, cmd, json.dumps(antwort).encode())
                elif cmd in (0x0D, 0x07):
                    dps = (j.get("data") or {}).get("dps") or j.get("dps") or {}
                    with self.sperre:
                        if "1" in dps:
                            self.dps["1"] = bool(dps["1"])
                            self.befehle.append(("setzen", self.dps["1"]))
                        self._strom()
                    self._senden(c, sitzung, cmd, b"")
                    melden = {"protocol": 4, "t": 1, "data": {"dps": {"1": self.dps["1"]}}}
                    self._senden(c, sitzung, 0x08, json.dumps(melden).encode())
        except Exception:                   # falscher Schlüssel, Verbindung weg: einfach auflegen
            pass
        finally:
            c.close()
