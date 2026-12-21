#!/usr/bin/env python3
"""Test für den Baustein Steckdosen: Tuya-Protokoll (3.3/3.5) gegen eine Attrappe, Soll-Zustand je Modus,
Rundrufe im WLAN, QR-Code.

    python3 tests/steckdosen_test.py

Braucht Pillow und cryptography (wie FloraSpec selbst). Der Webteil steckt im Systemtest.
"""
import hashlib
import json
import os
import struct
import sys
import tempfile
from datetime import datetime
from pathlib import Path

WURZEL = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(WURZEL))
sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ["FLORASPEC_DATEN"] = tempfile.mkdtemp(prefix="floraspec-steckdosen-")
os.environ["FLORASPEC_BILDER"] = os.path.join(os.environ["FLORASPEC_DATEN"], "bilder")

import modulquelle  # noqa: E402
modulquelle.bereitstellen(os.environ["FLORASPEC_DATEN"])
import floraspec as fs  # noqa: E402
from fake_tuya import FakeTuya  # noqa: E402

FEHLER = []


def ok(bedingung, text):
    print(("ok    " if bedingung else "FEHLER") + "  " + text)
    if not bedingung:
        FEHLER.append(text)


# 1. QR-Code: gleiche Matrix wie die Bibliothek „qrcode“ (Version und Maske fest, Werte vorher mit ihr berechnet)
for text, maske, version, soll in (
        (b"tuyaSmart--qrLogin?token=AY3dQwVd2xLDfnaYG1Pcb6TU", 2, 4,
         "4a79044dc1904e65da2626ac05b693c38118754b507f6d7e91083a060155b36d"),
        (b"https://example.org/" + b"x" * 150, 5, 9, "dcb36c89b76632de631c7a531ff4589e80109a2ff2dfe8b9e5dc0ad053257b5b")):
    m = fs.qr_matrix(text, maske=maske, version=version)
    ist = hashlib.sha256("".join("1" if x else "0" for r in m for x in r).encode()).hexdigest()
    ok(ist == soll, f"QR-Code Version {version}, Maske {maske} wie die Bibliothek qrcode")
ok(fs.qr_svg("x").startswith("<svg") and len(fs.qr_matrix("tuyaSmart--qrLogin?token=" + "a" * 32)) == 33
   and len(fs.qr_matrix("tuyaSmart--qrLogin?token=" + "a" * 40)) == 37,
   "QR-Code als SVG, Version passend zur Länge")

# 2. Tuya-Protokoll gegen die Attrappe
for version in ("3.5", "3.3"):
    st = FakeTuya(version, "0123456789abcdef").starten()
    fs.TUYA_PORT = st.port
    d = {"typ": "tuya", "tuya_id": "bf0000test0000000001", "adresse": "127.0.0.1", "schluessel": "0123456789abcdef",
         "version": version}
    w = fs.steckdose_lesen(d)
    ok(w["an"] is False and w["watt"] == 0 and w["volt"] == 231.0, f"{version}: Zustand lesen (aus, 0 W, 231 V)")
    fs.steckdose_setzen(d, True)
    w = fs.steckdose_lesen(d)
    ok(st.dps["1"] is True and w["an"] is True and w["watt"] == 120.0 and w["ma"] > 500, f"{version}: einschalten, 120 W")
    fs.steckdose_setzen(d, False)
    ok(st.dps["1"] is False and fs.steckdose_lesen(d)["an"] is False, f"{version}: ausschalten")
    try:
        fs.steckdose_lesen(dict(d, schluessel="falsch-falsch-xx"))
        ok(False, f"{version}: falscher Local Key fällt auf")
    except (fs.TuyaFehler, OSError, ValueError):
        ok(True, f"{version}: falscher Local Key fällt auf")
    ok(fs.tuya_version_finden(dict(d, version="")) == version, f"{version}: Protokollversion wird gefunden")

ok(fs.tuya_messwerte({"1": True, "4": 300, "5": 650, "6": 2299}) == {"an": True, "watt": 65.0, "volt": 229.9, "ma": 300},
   "Messwerte ältere Belegung (dp 4/5/6)")
ok(fs.tuya_messwerte({"1": False})["watt"] is None, "Steckdose ohne Messung: kein Watt")

# 3. Rundrufe (Suche im WLAN)
schl = hashlib.md5(b"yGAdlopoPVldABfn").digest()
info = json.dumps({"ip": "192.168.1.9", "gwId": "bfabc", "version": "3.5"}).encode()
kopf = struct.pack(">IHIII", 0x6699, 0, 1, 0x13, len(info) + 4 + 28)
iv = os.urandom(12)
from cryptography.hazmat.primitives.ciphers.aead import AESGCM  # noqa: E402
paket = kopf + iv + AESGCM(schl).encrypt(iv, bytes(4) + info, kopf[4:]) + struct.pack(">I", 0x9966)
ok((fs.tuya_udp_lesen(paket) or {}).get("gwId") == "bfabc", "Rundruf 3.5 (6699, GCM) gelesen")
info33 = json.dumps({"ip": "192.168.1.8", "gwId": "bfdef", "version": "3.3"}).encode()
nutz = fs._tuya_ecb(schl, info33)
paket = struct.pack(">4I", 0x55AA, 0, 0x13, len(nutz) + 12) + bytes(4) + nutz + bytes(4) + struct.pack(">I", 0xAA55)
ok((fs.tuya_udp_lesen(paket) or {}).get("ip") == "192.168.1.8", "Rundruf 3.3 (55AA, ECB) gelesen")
ok(fs.tuya_udp_lesen(b"Unsinn" * 10) is None, "Unsinn als Rundruf wird ignoriert")

# 4. Soll-Zustand je Modus
S = lambda **k: {**fs.STECKDOSE_STANDARD, **k}
um = lambda h, m=0: datetime(2026, 12, 12, h, m)
ok(fs.steckdose_soll(S(modus="hand"), um(12), True)[0] is None, "von Hand ohne Knopfdruck: nicht eingreifen")
ok(fs.steckdose_soll(S(modus="hand", hand_an=True), um(12), False)[0] is True, "von Hand: an")
z = S(modus="zeit", zeiten=[["06:00", "08:00"], ["20:00", "02:00"]])
ok([fs.steckdose_soll(z, um(h), False)[0] for h in (5, 7, 12, 21, 1, 2)] == [False, True, False, True, True, False],
   "Zeitplan mit zwei Fenstern, eins über Mitternacht")
iv_ = S(modus="intervall", iv_an=15, iv_aus=45)
an_ = sum(1 for m in range(60) if fs.steckdose_soll(iv_, um(10, m), False)[0])
ok(an_ == 15, f"Intervall 15/45: 15 von 60 Minuten an ({an_})")
cfg = {"licht_art": "kunstlicht", "licht_an": "18:00", "licht_stunden": 12}
li = S(modus="licht")
ok([fs.steckdose_soll(li, um(h), False, cfg)[0] for h in (17, 18, 23, 5, 6)] == [False, True, True, True, False],
   "Lichtplan 18:00 + 12 h")
ok(fs.steckdose_soll(li, um(3), False, dict(cfg, licht_stunden=24))[0] is True, "Lichtplan 24/0: immer an")
ok(fs.steckdose_soll(li, um(3), False, {"licht_art": "tageslicht"})[0] is None, "Tageslicht ohne Plan: nicht eingreifen")
ok(fs.steckdose_soll(S(modus="intervall", iv_nur_licht=True), um(10), False, cfg)[0] is False, "Intervall nur bei Licht: nachts aus")
kl = S(modus="klima", kl_groesse="temp", kl_richtung="ueber", kl_schwelle=28, kl_abstand=1)
w = lambda v: {"temp": (v, 30)}
ok([fs.steckdose_soll(kl, um(12), ist, None, w(v))[0] for v, ist in ((28.0, False), (27.5, True), (27.5, False), (27.0, True))]
   == [True, True, False, False], "Klima über 28 °C mit Abstand 1 (hält dazwischen den Zustand)")
ku = S(modus="klima", kl_groesse="rlf", kl_richtung="unter", kl_schwelle=50, kl_abstand=5)
ok([fs.steckdose_soll(ku, um(12), ist, None, {"rlf": (v, 10)})[0] for v, ist in ((49, False), (53, True), (55, True))]
   == [True, True, False], "Klima unter 50 % mit Abstand 5")
ok(fs.steckdose_soll(kl, um(12), True, None, {"temp": (30, 99999)})[0] is False, "Sensorwert zu alt: Ausfall = aus")
ok(fs.steckdose_soll(dict(kl, kl_ausfall="halten"), um(12), True, None, {})[0] is None, "Sensor fehlt, Ausfall = so lassen")
ok(fs.steckdose_soll(dict(kl, kl_tageszeit="nacht"), um(20), True, cfg, w(35))[0] is False, "Klima nur nachts: tagsüber aus")
ue = S(modus="zeit", zeiten=[], uebersteuern_bis=um(13).timestamp(), uebersteuern_an=True)
ok(fs.steckdose_soll(ue, um(12), False)[0] is True and fs.steckdose_soll(ue, um(14), False)[0] is False,
   "Übersteuern gilt bis zur eingestellten Zeit")

print()
if FEHLER:
    print(f"{len(FEHLER)} FEHLER")
    sys.exit(1)
print("Alles in Ordnung.")
