#!/usr/bin/env python3
"""Systemtest für FloraSpec – läuft unter Linux und Windows (auch automatisch auf GitHub).

Startet eine Fake-Kamera und ein FloraSpec mit leerem Datenordner, richtet Zugang und Kamera ein, wartet auf das
erste Foto, ruft alle Seiten auf (Admin), schickt die wichtigsten Formulare ab, schließt einen Grow ab und setzt
ihn fort, lädt ein ZIP, startet FloraSpec über die Einstellungen neu und beendet es mit --beenden.

    python tests/systemtest.py                       # testet ../floraspec.py mit diesem Python
    python tests/systemtest.py --floraspec X --python Y --ohne-datenordner   # z. B. die installierte Version

Braucht nur Pillow (für das Testbild). Exit-Code 0 = alles in Ordnung.
"""
import argparse
import hashlib
import html
import http.client
import http.cookiejar
import http.server
import io
import csv
import json
import os
import re
import shutil
import socket
import ssl
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from datetime import datetime, timedelta
from html.parser import HTMLParser
from pathlib import Path

HIER = Path(__file__).resolve().parent
sys.path.insert(0, str(HIER))
FEHLER = []


def ok(bedingung, text):
    print(("  ok   " if bedingung else "  FEHLER ") + text, flush=True)
    if not bedingung:
        FEHLER.append(text)
    return bedingung


def kontext_ohne_pruefung():
    k = ssl.create_default_context()
    k.check_hostname, k.verify_mode = False, ssl.CERT_NONE          # selbst ausgestelltes Zertifikat
    return k


def freier_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


# ------------------------------------------------------------------ Fake-Kamera
# Hygrometer im Bild: „63 %“ und „26 °C“ als 7-Segment-Anzeige, um 90° gedreht hingelegt
LCD_FELDER = {}


def lcd_anzeige():
    from PIL import Image, ImageDraw
    segmente = {"2": "abged", "3": "abgcd", "6": "afgedc"}
    hoehe, breite, dicke = 80, 40, 9
    lcd = Image.new("RGB", (330, 120), (196, 196, 186))
    d = ImageDraw.Draw(lcd)

    def ziffer(z, x, y):
        w, h, t = breite, hoehe, dicke
        s = {"a": (t, 0, w - t, t), "d": (t, h - t, w - t, h), "g": (t, h // 2 - t // 2, w - t, h // 2 + t // 2),
             "f": (0, t, t, h // 2 - t // 2), "b": (w - t, t, w, h // 2 - t // 2),
             "e": (0, h // 2 + t // 2, t, h - t), "c": (w - t, h // 2 + t // 2, w, h - t)}
        for k in segmente[z]:
            x0, y0, x1, y1 = s[k]
            d.rectangle([x + x0, y + y0, x + x1, y + y1], fill=(35, 40, 35))
    felder = {}
    for art, text, x in (("rlf", "63", 20), ("temp", "26", 190)):
        for i, z in enumerate(text):
            ziffer(z, x + i * (breite + 18), 20)
        felder[art] = (x - 8, 12, x + 2 * breite + 18 + 8, 20 + hoehe + 8)
    d.text((140, 85), "%", fill=(35, 40, 35))
    return lcd.rotate(90, expand=True), felder, lcd.size


def testbild():
    from PIL import Image, ImageDraw
    b = Image.new("RGB", (1600, 1200), (120, 85, 60))            # Erde
    d = ImageDraw.Draw(b)
    d.ellipse([600, 400, 1000, 800], fill=(40, 170, 50))        # eine Pflanze
    d.ellipse([900, 350, 1100, 550], fill=(60, 190, 70))
    lcd, felder, (w, h) = lcd_anzeige()
    x0, y0 = 150, 700
    b.paste(lcd, (x0, y0))
    for art, (a, o, z, u) in felder.items():   # Rechteck nach der Drehung um 90° (gegen den Uhrzeigersinn)
        LCD_FELDER[art] = ",".join(f"{v:.4f}" for v in ((x0 + o) / 1600, (y0 + w - z) / 1200,
                                                         (x0 + u) / 1600, (y0 + w - a) / 1200))
    puffer = io.BytesIO()
    b.save(puffer, "JPEG", quality=85)
    return puffer.getvalue()


def testbild_hand():
    """Testbild mit einem großen grünen Fleck über der Pflanze (z. B. ein Blatt direkt vor der Linse)."""
    from PIL import Image, ImageDraw
    b = Image.open(io.BytesIO(testbild())).convert("RGB")
    ImageDraw.Draw(b).ellipse([450, 250, 1250, 1000], fill=(50, 180, 60))
    puffer = io.BytesIO()
    b.save(puffer, "JPEG", quality=85)
    return puffer.getvalue()


def testbild_verschoben(dx=80, dy=40):
    """Dasselbe Bild, aber die Kamera ist verrutscht (Inhalt um dx/dy Pixel verschoben)."""
    from PIL import Image
    b = Image.open(io.BytesIO(testbild())).convert("RGB")
    neu = Image.new("RGB", b.size, (120, 85, 60))
    neu.paste(b, (dx, dy))
    puffer = io.BytesIO()
    neu.save(puffer, "JPEG", quality=85)
    return puffer.getvalue()


def testbild_beschnitten(stufe=1, dx=0, dy=0):
    """Testbild mit abgeschnittenen Blättern (stufe 1: untere Hälfte der Pflanze weg, 2: dazu links oben),
    auf Wunsch zusätzlich verrutscht."""
    from PIL import Image, ImageDraw
    b = Image.open(io.BytesIO(testbild())).convert("RGB")
    d = ImageDraw.Draw(b)
    if stufe >= 1:
        d.rectangle([600, 640, 1000, 800], fill=(120, 85, 60))
    if stufe >= 2:
        d.rectangle([600, 400, 790, 640], fill=(120, 85, 60))
    if dx or dy:
        neu = Image.new("RGB", b.size, (120, 85, 60))
        neu.paste(b, (dx, dy))
        b = neu
    puffer = io.BytesIO()
    b.save(puffer, "JPEG", quality=85)
    return puffer.getvalue()


def testbild_flamme():
    """Testbild mit einer hellen orange-gelben „Flamme“ oben rechts."""
    from PIL import Image, ImageDraw, ImageFilter
    b = Image.open(io.BytesIO(testbild())).convert("RGB")
    d = ImageDraw.Draw(b)
    d.ellipse([1250, 150, 1350, 330], fill=(255, 110, 20))
    d.ellipse([1275, 200, 1325, 310], fill=(255, 210, 100))
    puffer = io.BytesIO()
    b.filter(ImageFilter.GaussianBlur(2)).save(puffer, "JPEG", quality=85)
    return puffer.getvalue()


FAKE = {"bild": None, "abrufe": 0,      # Fake-Kamera: aktuelles Bild und Zahl der /capture-Abrufe
        "af": False, "fokus": -1, "unscharf": {},   # Fokusmotor (OV5640 AF): scharf bei Linsenposition 600
        "firmware": "floraspec-5",
        # Fotospeicher (floraspec-7): Fotos {Name: Bytes}, Neustart-Nr., Startzeit (→ uptime), letzter Plan, Aufrufe
        "puffer": {}, "verbund": {}, "boot": 3,
        # selbstständiger Verbund (floraspec-11): Pläne je Mitglied, Mitglieder, Warnungen, Konten, POSTs an /konto/…
        "v_plaene": {}, "mitglieder": [], "warnung": {"an": 0, "telegram": 0, "ntfy": 0, "letzter_versand": ""},
        "warnung_posts": [], "konten": {"rollen": [], "konten": [], "anfrage": None, "chef_da": 0}, "konto_posts": [], "start": time.time() - 7200, "speicher": "intern", "plan": None, "zeit_aufrufe": [],
        "naechste_nr": 1, "ota_neu": "",
        "boden": None, "messwerte": [],         # Bodensensor (mV, None = keiner) und Messwerte im Kameraspeicher (floraspec-14)
        "sensoren": None, "suchen": [],         # Liste aller Sensoren und Aufrufe von /sensoren/suchen (floraspec-17)
        # Diagnose (floraspec-9): INA219-Pins und Fehlerliste
        "ina": {"sda": -1, "scl": -1}, "diag_fehler": [
            {"zeit": int(time.time()) - 3600, "up": 120, "boot": 3, "anzahl": 1, "code": "neustart", "detail": "9"},
            {"zeit": int(time.time()) - 600, "up": 4000, "boot": 3, "anzahl": 4, "code": "passwort_falsch", "detail": "192.0.2.7"}]}
FAKE_SCHARF_BEI = 600


def fake_bild():
    """Bild der Fake-Kamera – mit Fokusmotor umso unschärfer, je weiter die Linse von FAKE_SCHARF_BEI weg ist."""
    if not FAKE["af"] or FAKE["fokus"] < 0:
        return FAKE["bild"]
    from PIL import Image, ImageFilter
    radius = round(abs(FAKE["fokus"] - FAKE_SCHARF_BEI) / 40, 1)
    if (FAKE["bild"], radius) not in FAKE["unscharf"]:
        puffer = io.BytesIO()
        Image.open(io.BytesIO(FAKE["bild"])).filter(ImageFilter.GaussianBlur(radius)).save(puffer, "JPEG", quality=90)
        FAKE["unscharf"] = {(FAKE["bild"], radius): puffer.getvalue()}
    return FAKE["unscharf"][(FAKE["bild"], radius)]


def puffer_kopf(boot, uptime, t, q, tz=0):
    """FloraSpec-EXIF-Kopf wie firmware/FloraSpecCam/puffer_exif.h (gleiche Bytes)."""
    import struct
    k = bytearray(186)
    k[0:6] = b"\xff\xd8\xff\xe1" + struct.pack(">H", 182)
    k[6:12] = b"Exif\0\0"
    t0 = 12
    k[t0:t0 + 8] = b"II*\0" + struct.pack("<I", 8)
    eintrag = lambda tag, typ, n, wert: struct.pack("<HHII", tag, typ, n, wert)
    k[t0 + 8:t0 + 50] = (struct.pack("<H", 3) + eintrag(0x010E, 2, 64, 50) + eintrag(0x0132, 2, 20, 114)
                         + eintrag(0x8769, 4, 1, 134) + struct.pack("<I", 0))
    k[t0 + 134:t0 + 152] = struct.pack("<H", 1) + eintrag(0x9003, 2, 20, 154) + struct.pack("<I", 0)
    text = f"planty b={boot:05d} u={uptime:010d} t={t:010d} q={q}".encode().ljust(63) + b"\0"
    k[62:126] = text
    datum = (time.strftime("%Y:%m:%d %H:%M:%S", time.gmtime(t + tz)) if t else "0000:00:00 00:00:00").encode() + b"\0"
    k[126:146] = k[166:186] = datum
    return bytes(k)


def puffer_foto(boot, uptime, t, q):
    """Foto im Fotospeicher der Fake-Kamera ablegen (wie die Firmware: Kopf + JPEG ohne SOI)."""
    name = f"F{FAKE['naechste_nr']:08d}.jpg"
    FAKE["naechste_nr"] += 1
    FAKE["puffer"][name] = puffer_kopf(boot, uptime, t, q) + FAKE["bild"][2:]
    return name


def fake_uptime():
    return int(time.time() - FAKE["start"])


def fake_puffer(pfad, q):
    """/puffer/… der Fake-Kamera. Gibt (Daten, Typ) oder None (404) zurück."""
    import re as _re
    zustand = {"speicher": FAKE["speicher"], "id": "fakeid0123456789", "gesamt": 12_000_000, "frei": 9_000_000,
               "voll": 0, "boot": FAKE["boot"], "uptime_s": fake_uptime(), "zeit": int(time.time()), "zeit_q": "p",
               "an": int((FAKE["plan"] or {}).get("an", ["0"])[0]), "behalten": 0, "intervall": 30, "warten": 45,
               "naechste_nr": FAKE["naechste_nr"], "fotos_seit_start": 0}
    if pfad == "/puffer/messwerte":
        ab = int(q.get("ab", ["0"])[0])
        return "".join(z + "\n" for z in FAKE["messwerte"]
                       if not z.split(",")[0].isdigit() or int(z.split(",")[0]) > ab).encode(), "text/csv"
    if pfad == "/puffer/plan":
        FAKE["plan"] = q
        FAKE.setdefault("plaene", []).append(q)
        if "vrol" in q:
            zustand["verbund"] = int(q["vrol"][0])
        return json.dumps(zustand).encode(), "application/json"
    if pfad == "/puffer/liste":
        ab, anzahl = int(q.get("ab", ["0"])[0]), int(q.get("max", ["50"])[0])
        fotos = []
        for n in sorted(FAKE["puffer"]):
            if int(n[1:9]) >= ab and len(fotos) < anzahl:
                m = _re.match(rb"planty b=(\d+) u=(\d+) t=(\d+) q=(.)", FAKE["puffer"][n][62:126])
                fotos.append({"n": n, "g": len(FAKE["puffer"][n]), "b": int(m.group(1)), "u": int(m.group(2)),
                              "t": int(m.group(3)), "q": m.group(4).decode()})
        return json.dumps(dict(zustand, anzahl=len(FAKE["puffer"]), fotos=fotos)).encode(), "application/json"
    n = q.get("n", [""])[0]
    if pfad == "/puffer/loeschen":
        weg = list(FAKE["puffer"]) if n == "alle" else [n] if n in FAKE["puffer"] else []
        for x in weg:
            del FAKE["puffer"][x]
        return json.dumps({"geloescht": len(weg)}).encode(), "application/json"
    if n not in FAKE["puffer"]:
        return None
    if pfad == "/puffer/foto":
        return FAKE["puffer"][n], "image/jpeg"
    if pfad == "/puffer/zeit":
        alt = FAKE["puffer"][n]
        m = _re.match(rb"planty b=(\d+) u=(\d+)", alt[62:126])
        FAKE["zeit_aufrufe"].append((n, int(q["t"][0]), q["q"][0]))
        FAKE["puffer"][n] = puffer_kopf(int(m.group(1)), int(m.group(2)), int(q["t"][0]), q["q"][0]) + alt[186:]
        return b'{"ok":1}', "application/json"
    return None


def fake_verbund(pfad, q):
    """/verbund/… der Fake-Kamera (Server-Kamera ab floraspec-8, selbstständig ab floraspec-11)."""
    n = q.get("n", [""])[0]
    if pfad == "/verbund/liste":
        ab = int(q.get("ab", ["0"])[0])
        fotos = [{"n": k, "k": k[10:-4], "g": len(v), "t": int(v[62:126].split(b"t=")[1][:10]), "q": "p"}
                 for k, v in sorted(FAKE["verbund"].items()) if int(k[1:9]) >= ab]
        return json.dumps({"verbund": 1, "anzahl": len(fotos), "empfangen": len(fotos), "id": "fakesd0123456789",
                           "fotos": fotos}).encode(), "application/json"
    if pfad == "/verbund/mitglieder":
        return json.dumps({"server": "fakecam", "mitglieder": FAKE["mitglieder"]}).encode(), "application/json"
    if pfad == "/verbund/warnung":
        return json.dumps(FAKE["warnung"]).encode(), "application/json"
    if pfad == "/verbund/foto" and n in FAKE["verbund"]:
        return FAKE["verbund"][n], "image/jpeg"
    if pfad == "/verbund/loeschen":
        return json.dumps({"geloescht": int(FAKE["verbund"].pop(n, None) is not None)}).encode(), "application/json"
    return None


TG = {"gesendet": [], "updates": [], "id": 0}


def fake_telegram(port):
    """Telegram-Bot-API zum Testen: merkt sich gesendete Nachrichten, liefert vorbereitete Updates."""
    class H(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_POST(self):
            methode = self.path.rsplit("/", 1)[-1]
            laenge = int(self.headers.get("Content-Length") or 0)
            roh = self.rfile.read(laenge)
            felder = {k: v[0] for k, v in urllib.parse.parse_qs(roh.decode("utf-8", "replace")).items()} \
                if "urlencoded" in (self.headers.get("Content-Type") or "") else {}
            if methode == "getMe":
                erg = {"username": "testbot", "id": 42}
            elif methode == "getUpdates":
                erg, TG["updates"] = TG["updates"], []
            else:
                TG["gesendet"].append((methode, felder))
                erg = {"message_id": len(TG["gesendet"])} if methode.startswith("send") else True
            daten = json.dumps({"ok": True, "result": erg}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(daten)))
            self.end_headers()
            self.wfile.write(daten)

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", port), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()


def tg_update(**teil):
    TG["id"] += 1
    TG["updates"].append(dict(teil, update_id=TG["id"]))


def fake_kamera(port):
    FAKE["bild"] = testbild()

    class H(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            pfad = self.path.split("?")[0]
            if pfad == "/status":
                daten, typ = json.dumps({"framesize": 13, "name": "fakecam", "sensor": "OV3660", "chip": "ESP32-S3",
                                         "psram_mb": 8, "rssi": -55, "firmware": FAKE["firmware"], "uptime_s": 999999,
                                         "reset_grund": 1, "temperatur": 24.5, "luftfeuchte": 58.0,
                                         "af": 1 if FAKE["af"] else 0, "fokus": FAKE["fokus"],
                                         **({"boden_mv": FAKE["boden"], "boden_streuung": 9, "boden_da": True}
                                            if FAKE["boden"] else {}),
                                         **({"sensoren": FAKE["sensoren"], "sensor_suche": False}
                                            if FAKE["sensoren"] is not None else {})}).encode(), "application/json"
            elif pfad == "/sensoren/suchen" and FAKE["sensoren"] is not None:
                FAKE["suchen"].append(urllib.parse.urlsplit(self.path).query)
                daten, typ = b'{"ok":true}', "application/json"
            elif pfad == "/capture":
                FAKE["abrufe"] += 1
                daten, typ = fake_bild(), "image/jpeg"
            elif pfad == "/control":
                q = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
                FAKE.setdefault("control", {})[q.get("var", [""])[0]] = q.get("val", [""])[0]
                if q.get("var") == ["fokus"]:
                    if not FAKE["af"]:
                        self.send_response(500)
                        self.end_headers()
                        return
                    FAKE["fokus"] = int(q["val"][0])
                daten, typ = b"", "text/plain"
            elif pfad.startswith("/diagnose") and FAKE["firmware"] == FAKE["ota_neu"]:
                q = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
                if pfad == "/diagnose/ina":
                    FAKE["ina"] = {"sda": int(q["sda"][0]), "scl": int(q["scl"][0])}
                    daten = json.dumps(dict(FAKE["ina"], adr=64 if FAKE["ina"]["sda"] >= 0 else 0)).encode()
                elif pfad == "/diagnose/leeren":
                    FAKE["diag_fehler"] = []
                    daten = b'{"ok":1}'
                else:
                    d = {"firmware": FAKE["firmware"], "chip": "ESP32-S3", "kerne": 2, "mhz": 240, "sensor": "OV3660",
                         "uptime_s": fake_uptime(), "boot": FAKE["boot"], "reset_grund": 9, "temp": 47.25,
                         "temp_max_24h": 52.0, "temp_max_start": 49.5, "wlan": 1, "rssi": -61, "kanal": 6,
                         "wlan_abbrueche": 2, "wlan_abbrueche_gesamt": 5, "wlan_letzter_grund": 200, "wlan_verbunden_s": 3000,
                         "heap_frei": 150000, "heap_min": 90000, "heap_block": 60000, "psram_frei": 7000000,
                         "psram_gesamt": 8388608, "speicher": FAKE["speicher"], "sd_typ": "SDHC/SDXC",
                         "speicher_gesamt": 4000000000, "speicher_frei": 3000000000, "voll": 0, "plan_an": 1, "immer": 0,
                         "intervall": 30, "selbst": 0, "fotos_seit_start": 3, "zeit_q": "p", "verbund": 0,
                         "fehler": FAKE["diag_fehler"]}
                    if FAKE["ina"]["sda"] >= 0:
                        d["ina"] = dict(FAKE["ina"], adr=64, ok=1, spannung_mv=5080, strom_ma=231.4, leistung_mw=1175,
                                        shunt_mohm=100, ueberlauf=0)
                    daten = json.dumps(d).encode()
                typ = "application/json"
            elif pfad == "/konto/liste" and FAKE["firmware"] == FAKE["ota_neu"]:
                daten, typ = json.dumps(FAKE["konten"]).encode(), "application/json"
            elif pfad.startswith("/verbund/") and FAKE["firmware"] == FAKE["ota_neu"]:
                erg = fake_verbund(pfad, urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query))
                if erg is None:
                    self.send_response(404)
                    self.end_headers()
                    return
                daten, typ = erg
            elif pfad.startswith("/puffer/") and FAKE["firmware"] in ("floraspec-7", "floraspec-14", FAKE["ota_neu"]):
                erg = fake_puffer(pfad, urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query))
                if erg is None:
                    self.send_response(404)
                    self.end_headers()
                    return
                daten, typ = erg
            else:
                self.send_response(404)
                self.end_headers()
                return
            self.antwort(daten, typ)

        def do_POST(self):
            import hashlib
            daten = self.rfile.read(int(self.headers.get("Content-Length") or 0))
            pfad = self.path.split("?")[0]
            if FAKE["firmware"] == FAKE["ota_neu"] and pfad in ("/verbund/mitglied", "/verbund/warnung") or pfad.startswith("/konto/"):
                q = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
                if pfad == "/verbund/mitglied":
                    if q.get("weg") == ["1"]:
                        FAKE["v_plaene"].pop(q["k"][0], None)
                    else:
                        FAKE["v_plaene"][q["k"][0]] = daten.decode()
                    return self.antwort(b'{"ok":1}', "application/json")
                felder = {k: v[0] for k, v in urllib.parse.parse_qs(daten.decode()).items()}
                if pfad == "/verbund/warnung":
                    FAKE["warnung_posts"].append(felder)
                    FAKE["warnung"] = {"an": int(felder.get("an", 0)), "telegram": int(bool(felder.get("tg_token"))),
                                       "ntfy": int(bool(felder.get("ntfy"))), "letzter_versand": "api.telegram.org ok"}
                    if felder.get("test"):
                        FAKE["warnung"]["test"] = 1
                    return self.antwort(json.dumps(FAKE["warnung"]).encode(), "application/json")
                FAKE["konto_posts"].append((pfad, felder))
                return self.antwort(b'{"ok":1}', "application/json")
            if self.path != "/ota" or FAKE["firmware"] != "floraspec-7":
                self.send_response(404)
                self.end_headers()
                return
            if hashlib.sha256(daten).hexdigest() != self.headers.get("X-FloraSpec-Sha256"):
                self.send_response(400)
                self.end_headers()
                return
            FAKE["firmware"] = FAKE["ota_neu"]
            self.antwort(b'{"ok":1,"neustart":1}', "application/json")

        def antwort(self, daten, typ):
            self.send_response(200)
            self.send_header("Content-Type", typ)
            self.send_header("Content-Length", str(len(daten)))
            self.end_headers()
            try:
                self.wfile.write(daten)
            except (BrokenPipeError, ConnectionResetError):
                pass                    # FloraSpec bricht zu große Antworten ab (Test „über 16 MB“)

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", port), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


KW = {"anfrage": None, "bestaetigt": False, "druecken": True}


def fake_einrichtung(port, zert, schl):
    """Attrappe einer FloraSpecCam im Einrichtungsmodus (floraspec-10): /einrichtung, nach dem „Tastendruck“ /status."""
    import hashlib

    class H(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def senden(self, code, daten, typ="application/json"):
            if not isinstance(daten, bytes):
                daten = json.dumps(daten).encode()
            self.send_response(code)
            self.send_header("Content-Type", typ)
            self.send_header("Content-Length", str(len(daten)))
            self.end_headers()
            self.wfile.write(daten)

        def do_GET(self):
            if self.path == "/einrichtung":
                return self.senden(200, {"modus": "einrichtung", "mac": "aa:bb:cc:dd:ee:ff", "firmware": "floraspec-10",
                                         "anfrage": int(bool(KW["anfrage"])), "bestaetigt": int(KW["bestaetigt"]), "rssi": -50})
            if KW["bestaetigt"] and (self.path == "/status" or self.path.startswith("/capture")):
                pw = self.headers.get("Authorization", "")[7:]
                if hashlib.sha256(pw.encode()).digest() != KW["anfrage"][1]:
                    return self.senden(401, {})
                if self.path == "/status":
                    return self.senden(200, {"name": KW["anfrage"][0], "sensor": "OV3660", "firmware": "floraspec-10",
                                             "rssi": -50, "uptime_s": 5, "reset_grund": 3})
                return self.senden(200, fake_bild(), "image/jpeg")
            self.senden(404, {})

        def do_POST(self):
            if self.path != "/einrichtung":
                return self.senden(404, {})
            roh = self.rfile.read(int(self.headers.get("Content-Length", 0)))
            werte, i = {}, 0
            while i + 3 <= len(roh):
                t, n = roh[i], roh[i + 1] | roh[i + 2] << 8
                werte[t] = roh[i + 3:i + 3 + n]
                i += 3 + n
            neu = (werte.get(1, b"").decode(), werte.get(6), werte.get(7))
            if KW["anfrage"] and KW["anfrage"] != neu:
                return self.senden(409, {"fehler": "besetzt"})
            KW["anfrage"] = neu
            if KW["druecken"]:
                threading.Timer(2, lambda: KW.update(bestaetigt=True)).start()
            self.senden(202, {"warte": "taster"})

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", port), H)
    k = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    k.load_cert_chain(zert, schl)
    srv.socket = k.wrap_socket(srv.socket, server_side=True)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


# ------------------------------------------------------------------ Browser-Ersatz
class Browser:
    def __init__(self, basis):
        self.basis = basis
        kontext = ssl.create_default_context()
        kontext.check_hostname = False
        kontext.verify_mode = ssl.CERT_NONE                    # selbst ausgestelltes Zertifikat
        self.op = urllib.request.build_opener(urllib.request.HTTPSHandler(context=kontext),
                                              urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))

    def _auf(self, anfrage):
        try:
            r = self.op.open(anfrage, timeout=120)
            return r.status, r.geturl().replace(self.basis, ""), r.read()
        except urllib.error.HTTPError as e:
            return e.code, anfrage.full_url.replace(self.basis, ""), e.read()
        except (urllib.error.URLError, ConnectionError, ssl.SSLError, TimeoutError) as e:
            return 0, anfrage.full_url.replace(self.basis, ""), str(e).encode()

    def get(self, pfad):
        return self._auf(urllib.request.Request(self.basis + pfad))

    def kopfzeilen(self, pfad):
        """GET → (Status, Kopfzeilen) – z. B. für Werte, die FloraSpec im Kopf mitschickt."""
        try:
            with self.op.open(urllib.request.Request(self.basis + pfad), timeout=120) as r:
                r.read()
                return r.status, r.headers
        except urllib.error.HTTPError as e:
            return e.code, e.headers

    def post(self, pfad, daten):
        return self._auf(urllib.request.Request(self.basis + pfad, urllib.parse.urlencode(daten, doseq=True).encode()))

    def post_datei(self, pfad, daten, feld, dateiname, inhalt):
        """Formular mit Datei (multipart/form-data) – wie ein Upload im Browser."""
        grenze = "----floraspec-test-grenze"
        teile = [f'--{grenze}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode() for k, v in daten.items()]
        teile.append(f'--{grenze}\r\nContent-Disposition: form-data; name="{feld}"; filename="{dateiname}"\r\n'
                     f'Content-Type: image/png\r\n\r\n'.encode() + inhalt + b"\r\n")
        koerper = b"".join(teile) + f"--{grenze}--\r\n".encode()
        anfrage = urllib.request.Request(self.basis + pfad, koerper,
                                         headers={"Content-Type": f"multipart/form-data; boundary={grenze}"})
        return self._auf(anfrage)


class Formulare(HTMLParser):
    """Liest Formulare samt aktueller Werte – zum unveränderten Abschicken. Felder mit form="<id>" gehören wie im
    Browser zu dem Formular mit dieser id, egal wo sie auf der Seite stehen."""

    def __init__(self):
        super().__init__()
        self.liste, self.akt, self.auswahl, self.text = [], None, None, None
        self.extern, self.ziel = {}, None       # form-id → Felder; Ziel des gerade gelesenen Feldes

    def ablage(self):
        return self.ziel if self.ziel is not None else (self.akt["felder"] if self.akt is not None else None)

    def close(self):
        super().close()
        for f in self.liste:
            f["felder"] += self.extern.get(f.get("id"), [])

    def handle_starttag(self, tag, a):
        a = dict(a)
        if tag == "form":
            self.akt = {"action": a.get("action", ""), "method": (a.get("method") or "get").lower(), "felder": [],
                        "id": a.get("id")}
            self.liste.append(self.akt)
        if tag in ("input", "select", "textarea"):
            self.ziel = self.extern.setdefault(a["form"], []) if a.get("form") else None
        if self.ablage() is None:
            return
        if tag == "input" and a.get("name"):
            art = (a.get("type") or "text").lower()
            if art in ("checkbox", "radio") and "checked" not in a:
                return
            if art in ("submit", "button", "file", "image"):
                return
            self.ablage().append((a["name"], a.get("value") or ("on" if art in ("checkbox", "radio") else "")))
        elif tag == "select" and a.get("name"):
            self.auswahl = [a["name"], None, None]
        elif tag == "option" and self.auswahl is not None:
            if self.auswahl[2] is None:
                self.auswahl[2] = a.get("value", "")
            if "selected" in a:
                self.auswahl[1] = a.get("value", "")
        elif tag == "textarea" and a.get("name"):
            self.text = [a["name"], ""]

    def handle_data(self, d):
        if self.text is not None:
            self.text[1] += d

    def handle_endtag(self, tag):
        if tag == "select" and self.auswahl and self.ablage() is not None:
            n, gew, erste = self.auswahl
            self.ablage().append((n, gew if gew is not None else (erste or "")))
            self.auswahl = None
        elif tag == "textarea" and self.text and self.ablage() is not None:
            self.ablage().append(tuple(self.text))
            self.text = None
        elif tag == "form":
            self.akt = None


def formular(b, seite, endung):
    code, url, inhalt = b.get(seite)
    p = Formulare()
    p.feed(inhalt.decode("utf-8", "replace"))
    p.close()
    for f in p.liste:
        if f["action"].split("#")[0].split("?")[0].endswith(endung):
            return urllib.parse.urljoin(url, f["action"].split("#")[0]), f["felder"]
    return None, None


def abschicken(b, seite, endung, aenderungen=None, weg=()):
    ziel, felder = formular(b, seite, endung)
    if not ok(ziel is not None, f"Formular {endung} auf {seite} gefunden"):
        return 0, "", ""
    aenderungen = aenderungen or {}
    felder = [(k, v) for k, v in felder if k not in aenderungen and k not in weg] + list(aenderungen.items())
    code, url, inhalt = b.post(ziel, felder)
    return code, url, inhalt.decode("utf-8", "replace")


def durchklicken(b, start="/"):
    """Alle Links und Bilder der eigenen Seite aufrufen. Gibt (Anzahl, Probleme) zurück."""
    gesehen, offen, probleme = set(), [start], []
    while offen:
        pfad = offen.pop()
        if pfad in gesehen or "abmelden" in pfad or ".zip" in pfad:
            continue
        gesehen.add(pfad)
        code, url, inhalt = b.get(pfad)
        if code != 200:
            text = re.sub(r"<[^>]+>", " ", inhalt.decode("utf-8", "replace")) if code >= 500 else ""
            probleme.append(f"{code} {pfad}" + (f" ({' '.join(text.split())[-200:]})" if text else ""))
            continue
        if not inhalt[:300].lstrip().lower().startswith(b"<!doctype"):
            continue
        for m in re.finditer(r'(?:href|src)="([^"#]*)', inhalt.decode("utf-8", "replace")):
            ziel = html.unescape(m.group(1))
            if ziel and not ziel.startswith(("http:", "https:", "mailto:", "javascript:", "data:", "tg:")):
                offen.append(urllib.parse.urljoin(url, ziel))
    return len(gesehen), probleme


# ------------------------------------------------------------------ Ablauf
def lese_csv(pfad):
    with open(pfad, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def warten(bedingung, sekunden, schritt=0.5):
    ende = time.time() + sekunden
    while time.time() < ende:
        if bedingung():
            return True
        time.sleep(schritt)
    return False


def raster_abwarten(vorlauf=90, nachlauf=20, intervall_min=30):
    """Zur vollen/halben Stunde (Raster des Standard-Intervalls) macht FloraSpec sein reguläres Foto. Prüfungen, die
    Zeilen der Messreihe zählen, würden dieses zusätzliche Foto mitzählen (so wackelte die CI). Darum vor solchen
    Prüfungen: ist der nächste Rasterzeitpunkt nah, bis kurz danach warten."""
    iv = intervall_min * 60
    t = time.time()
    lokal = t - time.mktime(time.localtime(t)[:3] + (0, 0, 0, 0, 0, -1))    # Sekunden seit lokaler Mitternacht
    bis = iv - lokal % iv
    if bis < vorlauf or iv - bis < nachlauf:
        rest = (bis if bis < vorlauf else 0) + nachlauf
        print(f"  …   warte {rest:.0f} s auf das reguläre Rasterfoto", flush=True)
        time.sleep(rest)


def teil(text, marke, laenge):
    """Abschnitt nach einer Marke in einer Seite ("" wenn die Marke fehlt – dann zeigt ok() den Fehler statt IndexError)."""
    stuecke = text.split(marke, 1)
    return stuecke[1][:laenge] if len(stuecke) == 2 else ""


def zertifikat_pruefen(port):
    """Safari auf iPhone/iPad verweigert Server-Zertifikate, die länger als 825 Tage gelten, keinen Zweck „Server“
    haben oder als Zertifizierungsstelle markiert sind – dann gibt es nicht einmal „Trotzdem öffnen“."""
    kontext = ssl.create_default_context()
    kontext.check_hostname = False
    kontext.verify_mode = ssl.CERT_NONE
    with socket.create_connection(("127.0.0.1", port), timeout=10) as roh, \
            kontext.wrap_socket(roh, server_hostname="localhost") as t:
        der = t.getpeercert(binary_form=True)
    try:
        from cryptography import x509
        from cryptography.x509.oid import ExtendedKeyUsageOID
    except ImportError:
        print("  (Zertifikat nicht geprüft – Python-Paket cryptography fehlt)")
        return
    z = x509.load_der_x509_certificate(der)
    tage = (z.not_valid_after_utc - z.not_valid_before_utc).days if hasattr(z, "not_valid_after_utc") else \
        (z.not_valid_after - z.not_valid_before).days
    ok(tage <= 825, f"Zertifikat höchstens 825 Tage gültig (Apple) – {tage} Tage")
    try:
        eku = list(z.extensions.get_extension_for_class(x509.ExtendedKeyUsage).value)
    except x509.ExtensionNotFound:
        eku = []
    ok(ExtendedKeyUsageOID.SERVER_AUTH in eku, "Zertifikat mit Verwendungszweck „Server“ (Apple)")
    try:
        ca = z.extensions.get_extension_for_class(x509.BasicConstraints).value.ca
    except x509.ExtensionNotFound:
        ca = False
    ok(not ca, "Zertifikat ist kein CA-Zertifikat (Apple)")


def eigene_ipv4():
    """Die Netzwerkadresse dieses Rechners (wie ein Handy im WLAN sie aufruft), sonst None."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("10.254.254.254", 1))
            ip = s.getsockname()[0]
        return None if ip.startswith("127.") else ip
    except OSError:
        return None


def erreichbar(port):
    try:
        socket.create_connection(("127.0.0.1", port), timeout=1).close()
        return True
    except OSError:
        return False


def main():
    for strom in (sys.stdout, sys.stderr):          # Windows-Konsole (cp1252) kennt nicht jedes Zeichen
        try:
            strom.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    ap = argparse.ArgumentParser()
    ap.add_argument("--floraspec", default=str(HIER.parent / "floraspec.py"))
    ap.add_argument("--python", default=sys.executable)
    ap.add_argument("--ohne-datenordner", action="store_true",
                    help="keinen eigenen Datenordner setzen (für die installierte Version: deren Standardort)")
    ap.add_argument("--sprache", default="", help="erwartete Sprache der Oberfläche (de/en)")
    ap.add_argument("--nur-start", action="store_true", help="nur starten, Login-Seite (Sprache) prüfen, beenden")
    args = ap.parse_args()

    port, kamport, tgport, kwport = freier_port(), freier_port(), freier_port(), freier_port()
    fake_kamera(kamport)
    fake_telegram(tgport)
    umgebung = dict(os.environ, PYTHONIOENCODING="utf-8")
    umgebung["FLORASPEC_TELEGRAM_API"] = f"http://127.0.0.1:{tgport}/bot{{token}}/{{methode}}"
    umgebung["FLORASPEC_TEST_KWLAN_URL"] = f"https://127.0.0.1:{kwport}"   # Kamera im WLAN einbinden → Attrappe
    umgebung["FLORASPEC_BRAND_SEKUNDEN"] = "2"            # Rauch-/Flammenprüfung im Test alle 2 s
    umgebung["FLORASPEC_NACHMESSEN_S"] = "4"              # Ausreißer: Kontrollfoto nach 4 s statt 10 Min.
    umgebung["FLORASPEC_PUFFER_DOPPELT_S"] = "1"          # Fotospeicher: Fotos dürfen dicht an FloraSpec-Fotos liegen
    from fake_tuya import FakeTuya
    steckdose = FakeTuya("3.5", "0123456789abcdef").starten()     # Tuya-Steckdose (Attrappe)
    umgebung["FLORASPEC_TUYA_PORT"] = str(steckdose.port)
    umgebung["FLORASPEC_STECKDOSEN_TAKT"] = "2"           # Steckdosen-Runde alle 2 s statt 30 s
    # Kamera-Firmware-Update: FloraSpec bringt im Test eine „neuere“ Firmware mit (Kopie mit höherer Versionsnummer)
    fw_test = Path(tempfile.mkdtemp(prefix="floraspec-fw-"))
    fw_echt = Path(args.floraspec).parent / "firmware" / "bin" / "esp32s3-cam"
    for f in fw_echt.glob("*"):
        shutil.copy(f, fw_test / f.name)
    fw_json = json.loads((fw_test / "firmware.json").read_text(encoding="utf-8"))
    FAKE["ota_neu"] = "floraspec-" + str(int(fw_json["version"].split("-")[1]) + 1)
    fw_json["version"] = FAKE["ota_neu"]
    (fw_test / "firmware.json").write_text(json.dumps(fw_json), encoding="utf-8")
    umgebung["FLORASPEC_FIRMWARE_ORDNER"] = str(fw_test)
    if args.ohne_datenordner:
        if os.name == "nt":
            daten = Path(os.environ["LOCALAPPDATA"]) / "FloraSpec"
        else:
            daten = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share") / "floraspec"
    else:
        daten = Path(tempfile.mkdtemp(prefix="floraspec-test-"))
        umgebung["FLORASPEC_DATEN"] = str(daten)
        umgebung["FLORASPEC_BILDER"] = str(daten / "bilder")     # Tagesfotos nicht in den echten Bilder-Ordner
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import modulquelle                  # seit 1.13 kommen die Module aus dem Katalog: wie installiert bereitlegen
        modulquelle.bereitstellen(daten)
    daten.mkdir(parents=True, exist_ok=True)
    roh = json.loads((daten / "config.json").read_text(encoding="utf-8")) if (daten / "config.json").exists() else {}
    roh.update(web_port=port)
    roh.setdefault("kameras", [])
    (daten / "config.json").write_text(json.dumps(roh), encoding="utf-8")
    print(f"FloraSpec: {args.floraspec}\nPython: {args.python}\nDaten:  {daten}\nPort {port}, Fake-Kamera {kamport}")

    neben = [Path(args.floraspec).parent / n for n in ("daten", "config.json")]
    neben_vorher = [x.exists() for x in neben]
    log = open(daten / "systemtest-ausgabe.txt", "w", encoding="utf-8")
    proc = subprocess.Popen([args.python, args.floraspec], stdout=log, stderr=subprocess.STDOUT, env=umgebung)
    try:
        if not ok(warten(lambda: erreichbar(port), 60), "FloraSpec startet und lauscht auf dem Port"):
            return
        b = Browser(f"https://127.0.0.1:{port}")
        code, url, inhalt = b.get("/login")
        ok(code == 200 and b"<form" in inhalt, "Login-Seite über HTTPS")
        zertifikat_pruefen(port)
        if args.sprache:
            m = re.search(r'<html lang="([a-z]+)"', inhalt.decode("utf-8", "replace"))
            ok(m and m.group(1) == args.sprache, f"Oberfläche in Sprache {args.sprache} (ist: {m and m.group(1)})")
        if args.nur_start:
            r = subprocess.run([args.python, args.floraspec, "--beenden"], env=umgebung, capture_output=True, timeout=60)
            ok(r.returncode == 0 and not erreichbar(port), "--beenden")
            return

        # Demo vor dem ersten Login
        code, _, text = b.get("/login")
        ok(code == 200 and 'href="/demo"' in text.decode("utf-8", "replace"), "Demo-Knopf vor dem ersten Login")
        code, _, text = b.get("/demo")
        ok(code == 200 and "demo.zurueck" not in text.decode("utf-8", "replace"), "Demo-Seite ohne Anmeldung")
        bild = re.search(r'src="(/demo/[a-z]+\.jpg)"', text.decode("utf-8", "replace"))
        ok(bild and b.get(bild.group(1))[0] == 200 and b.get("/demo/..%2Fconfig.jpg")[0] == 404
           and b.get("/demo/nix.jpg")[0] == 404, "Demo-Bilder")

        # Zugang
        code, url, _ = b.post("/login", {"benutzer": "admin", "passwort": "pässwort"})
        ok(code == 200 and "login" in url, "Erstanmeldung mit falschem Passwort (Umlaut) ohne Absturz")
        code, url, _ = b.post("/login", {"benutzer": "admin", "passwort": "admin"})
        ok(url.startswith("/zugang-einrichten"), "Erstanmeldung admin/admin")
        pw = "Grüne Wiese #13"
        ok('name="profil"' not in b.get("/zugang-einrichten")[2].decode("utf-8", "replace"), "Ersteinrichtung ohne Profil-Wahl")
        code, url, _ = b.post("/zugang-einrichten", {"benutzer": "tester", "passwort": pw, "passwort2": pw})
        ok(code == 200 and "zugang" not in url, "eigene Zugangsdaten festgelegt (Chef)")
        chef = next(k for k in json.loads((daten / "config.json").read_text(encoding="utf-8"))["konten"] if k["rolle"] == "chef")
        ok(chef.get("ansicht") == "einfach", "Neue Installation: Chef startet mit der einfachen Ansicht")
        # die folgenden Prüfungen gelten der erweiterten Ansicht (einfache: eigener Teil weiter unten)
        code, url, _ = b.post("/konto/ansicht", {"ansicht": "erweitert", "weiter": "/konto"})
        ok(code == 200 and url == "/konto", "Ansicht auf „erweitert“ umgeschaltet, zurück zur Seite")
        if os.name != "nt":
            ok((daten / "config.json").stat().st_mode & 0o077 == 0 and not list(daten.glob(".config.json.*.tmp")),
               "config.json (Passwort-Hashes) nur für den eigenen Benutzer lesbar")
        t = b.get("/konto")[2].decode("utf-8", "replace")
        ok('action="/konto/rolle' in t and 'action="/konto/neu' not in t and "<table" not in t.split('id="konten"')[-1],
           "Allein: nur „Rolle hinzufügen“, keine Kontenverwaltung sichtbar")
        code, _, text = b.get("/")
        ok(code == 200 and "democam" in text.decode("utf-8", "replace"), "Democam ohne eigene Kamera")
        ok('href="/demo"' not in b.get("/login")[2].decode("utf-8", "replace"), "Demo-Knopf nach dem ersten Login weg")

        # Kamera einrichten
        code, url, text = abschicken(b, "/einrichten", "/einrichten",
                                     {"kamera_url": f"http://127.0.0.1:{kamport}", "name": "Testzelt äöü",
                                      "licht_an": "00:00", "licht_stunden": "24"})
        ok(code == 200 and "/ausrichten" in url, f"Kamera angelegt (→ {url})")
        code, url, text = b.post("/k/kamera-1/ausrichten", {"punkte": ""})
        ok(code == 200, "Pflanze markiert, Grow gestartet")
        hat_foto = warten(lambda: b.get("/k/kamera-1/daten.csv")[2].count(b"\n") >= 2, 90, 1)
        ok(hat_foto, "erstes Foto gemacht und gemessen")

        # Zweite Kamera mit 15 Pflanzen (z. B. eine Aussaat in einem Topf)
        code, url, text = abschicken(b, "/einrichten", "/einrichten",
                                     {"kamera_url": f"http://127.0.0.1:{kamport}", "name": "Aussaat",
                                      "licht_an": "00:00", "licht_stunden": "24", "anzahl": "15"})
        ok(code == 200 and "/k/kamera-2/ausrichten" in url, f"Kamera mit 15 Pflanzen angelegt (→ {url})")
        punkte = ";".join(f"{0.3 + 0.1 * (i % 5):.4f},{0.35 + 0.12 * (i // 5):.4f}" for i in range(15))
        code, url, text = b.post("/k/kamera-2/ausrichten", {"punkte": punkte})
        ok(code == 200 and "ausrichten" not in url, "15 Pflanzen markiert, Grow gestartet")
        csv2 = lambda: b.get("/k/kamera-2/daten.csv")[2].decode("utf-8", "replace")
        ok(warten(lambda: csv2().count("\n") >= 2, 90, 1) and "pflanze15_prozent" in csv2(),
           "15 Pflanzen gemessen (Spalten bis pflanze15_prozent)")

        # Alles aufrufen
        anzahl, probleme = durchklicken(b)
        ok(not probleme and anzahl >= 12, f"{anzahl} Seiten/Bilder aufgerufen, Probleme: {probleme or 'keine'}")
        for pfad in ("/k/kamera-1/live.jpg", "/k/kamera-1/vorschau.jpg", "/k/kamera-1/einstellungen", "/konto",
                     "/usb", "/hilfe?t=login"):
            code, _, _ = b.get(pfad)
            ok(code == 200, f"GET {pfad}")
        code, _, fb = b.get("/fehlerbericht")
        fb = fb.decode("utf-8", "replace")
        ok(code == 200 and "fbSenden" in fb and "bug.yml" in fb and "kamera-2" in fb and "===== floraspec.log" in fb,
           "Fehlerbericht-Seite (System, Kameras, Protokoll)")

        # Einstellungs-Zentrale: Seitenleiste mit Kategorien; Kamera-Themen unter /k/<id>/einstellungen, der Rest unter /system
        code, _, t = b.get("/k/kamera-1/einstellungen")
        t = t.decode("utf-8", "replace")
        ok(code == 200 and 'id="einst-leiste"' in t and 'data-bereich="_start"' in t and 'data-bereich="licht"' in t
           and 'data-bereich="firmware"' in t and 'data-bereich="sensornamen"' in t and 'data-bereich="richtwerte"' in t
           and 'data-bereich="protokoll"' not in t and 'href="/system#telegram"' in t and 'data-thema="telegram"' in t
           and 'name="gelb_warnung_prozent"' not in t and 'form="einst"' in t, "Einstellungen der Kamera mit Seitenleiste und Sensor-Themen")
        code, _, t = b.get("/system")
        t = t.decode("utf-8", "replace")
        ok(code == 200 and all(f'data-bereich="{r}"' in t for r in ("kameraliste", "warnungen", "konten", "darstellung", "protokoll", "werksreset"))
           and 'action="/k/kamera-1/warnungen"' in t and 'action="/k/kamera-1/warnungen"' in t and 'action="/k/kamera-2/warnungen"' in t
           and 'action="/telegram#telegram"' in t and 'data-kam="/einstellungen#licht"' in t and "?anpassen=1" in t,
           "System-Seite: Themen für ganz FloraSpec, Kamera-Themen als Links, Übersicht anpassen")
        # Menüleiste: Übersicht ▸ Alle Kameras ▸ Kamera ▸ Ansicht/Einstellungen, Alle Sensoren, Einstellungen ▸ Kategorien
        t = b.get("/k/kamera-1/")[2].decode("utf-8", "replace").split("<main>", 1)[0]
        ok('data-dd="uebersicht"' in t and 'data-dd="grow"' in t and 'data-dd="einstellungen"' in t and 'data-dd="hilfe"' in t
           and 'href="/k/kamera-2/einstellungen"' in t and 'href="/sensoren"' in t and 'href="/k/kamera-1/?anpassen=1"' in t
           and 'href="/k/kamera-1/einstellungen#sensornamen"' in t and 'class="mi-auf"' in t, "Menüleiste mit Untermenüs")
        code, _, t = b.get("/sensoren")
        t = t.decode("utf-8", "replace")
        ok(code == 200 and 'id="kamera-1-klima"' in t and 'href="/k/kamera-1/einstellungen#sensornamen"' in t, "Seite Alle Sensoren")
        code, _, t = abschicken(b, "/k/kamera-1/einstellungen", "/klima/sensornamen", {"klima_sensor_name": "Zelt oben"})
        k1 = next(e for e in json.loads((daten / "config.json").read_text(encoding="utf-8"))["kameras"] if e["id"] == "kamera-1")
        ok(code == 200 and 'id="einst-leiste"' in t and k1.get("klima_sensor_name") == "Zelt oben",
           "Sensor benennen aus den Einstellungen, danach zurück in den Einstellungen")
        ok("Zelt oben" in b.get("/sensoren")[2].decode("utf-8", "replace"), "Alle Sensoren zeigt den neuen Namen")
        # Kameraname mit HTML/Skript (darf jedes Konto mit Recht „Einstellungen“ setzen): nirgends roh auf der Seite
        boese = '</title></script><img src=x onerror=alert(1)>'
        abschicken(b, "/k/kamera-2/einstellungen", "/einstellungen", {"name": boese})
        k2 = next(e for e in json.loads((daten / "config.json").read_text(encoding="utf-8"))["kameras"] if e["id"] == "kamera-2")
        roh = [b.get(p)[2].decode("utf-8", "replace") for p in ("/k/kamera-2/einstellungen", "/kamera_verwalten?kamera=kamera-2",
                                                                "/k/kamera-2/", "/system", "/")]
        ok(k2.get("name") == boese and all("<img src=x" not in t for t in roh),
           "Kameraname mit HTML wird überall maskiert (Seitentitel, Skript der Einstellungen)")
        abschicken(b, "/k/kamera-2/einstellungen", "/einstellungen", {"name": "Aussaat"})
        k = b.get("/konto")[2].decode("utf-8", "replace")
        ok('data-kam="/einstellungen#kamera"' in k and 'href="/system#warnungen"' in k and 'id="suche"' in k,
           "Menü auf der Konto-Seite: Kamera-Einstellungen, System, Suche")
        # Warnungen je Kamera unter System speichern
        def lade_kamera(i):
            """Kamera-Eintrag samt der Werte ihres Workspace (Licht, Ort, Pflanzen … stehen seit Datenversion 2 dort)"""
            roh_ = json.loads((daten / "config.json").read_text(encoding="utf-8"))
            e_ = next((e for e in roh_["kameras"] if e["id"] == i), None)
            w_ = next((w for w in roh_.get("workspaces") or [] if e_ and w["id"] == e_.get("workspace")), {})
            pfl = {p["id"]: p for p in w_.get("pflanzen") or []}
            return {} if not e_ else {**{k: v for k, v in w_.items() if k not in ("id", "name")}, **e_,
                           "pflanzen": [pfl[p] for p in e_.get("pflanzen_ids") or [] if p in pfl]}
        code, _, t = abschicken(b, "/system", "/k/kamera-2/warnungen", {"gelb_warnung_prozent": "33"})
        ok(code == 200 and 'value="33"' in t and lade_kamera("kamera-2").get("gelb_warnung_prozent") == 33,
           "System: Warnungen von Kamera 2 gespeichert")
        code, _, t = abschicken(b, "/system", "/k/kamera-2/warnungen", {"gelb_warnung_prozent": "300"})
        ok(code == 200 and lade_kamera("kamera-2").get("gelb_warnung_prozent") == 33, "System: ungültige Warn-Grenze abgelehnt")
        # Suche: Einstellungen (jedes Feld), Seiten, Kameras, Hilfe
        code, _, j = b.get("/suche.json")
        idx = json.loads(j) if code == 200 else []
        urls = {x["u"] for x in idx}
        ok(code == 200 and "/k/kamera-1/einstellungen#kamera_passwort" in urls and "/k/kamera-1/einstellungen#intervall_minuten" in urls
           and "/system#telegram" in urls and "/k/kamera-1/tagebuch" in urls and any(u.startswith("#hilfe:") for u in urls)
           and "/system#warn-kamera-2" in urls and "/k/kamera-1/einstellungen#puffer" in urls,
           f"Suche: Index mit {len(idx)} Einträgen")

        # Chef und Rollen: bis zu 4 Rollen mit frei wählbaren Rechten, je Rolle bis zu 20 Mitglieder
        def konto_neu(rolle, name, br=None, mit_pw=pw):
            t = (br or b).post("/konto/neu", {"rolle": rolle, "bezeichnung": name, "aktuell": mit_pw})[2].decode("utf-8", "replace")
            m = re.search(r'user-select:all">([^<]{12,60})</p>', t)
            return m.group(1) if m else None

        def rolle_neu(name, rechte=()):
            b.post("/konto/rolle", {"aktion": "neu", "name": name, "recht": list(rechte), "aktuell": pw})
            return next((r["id"] for r in json.loads((daten / "config.json").read_text(encoding="utf-8")).get("rollen", [])
                         if r["name"] == name), None)
        rid_w = rolle_neu("Wächter")
        rid_g = rolle_neu("Gärtner", ("tagebuch", "klima", "warnungen", "konten"))
        rid_v = rolle_neu("Voll")
        rid_4 = rolle_neu("Vier", ("einstellungen",))
        ok(all((rid_w, rid_g, rid_v, rid_4)) and rolle_neu("Fünf") is None, "Rollen: 4 gehen, die fünfte wird abgelehnt")
        ok(rolle_neu("Chef") is None and rolle_neu("gärtner") is None, "Rollen: Name „Chef“ und doppelte Namen abgelehnt")
        ok(konto_neu("chef", "Zweiter Chef") is None, "Chef gibt es nur einmal")
        voll = [konto_neu(rid_v, f"Mitglied {i}") for i in range(1, 22)]
        ok(all(voll[:20]) and voll[20] is None, "Rolle: 20 Mitglieder, das 21. wird abgelehnt")
        b.post("/konto/rolle", {"aktion": "loeschen", "id": rid_v, "aktuell": pw})
        ok(any(r["id"] == rid_v for r in json.loads((daten / "config.json").read_text(encoding="utf-8"))["rollen"]),
           "Rolle mit Mitgliedern lässt sich nicht löschen")
        codes = [konto_neu(rid_w, f"Wächter {i}") for i in range(1, 3)]
        w = Browser(f"https://127.0.0.1:{port}")
        w.post("/einloesen", {"code": html.unescape(codes[0])})
        wpw = "Gieß Kanne #77"
        w.post("/zugang-einrichten", {"benutzer": "waechter1", "passwort": wpw, "passwort2": wpw})
        g = Browser(f"https://127.0.0.1:{port}")
        g.post("/einloesen", {"code": html.unescape(konto_neu(rid_g, "Gärtner 1"))})
        gpw = "Grün Topf #42!"
        g.post("/zugang-einrichten", {"benutzer": "gaertner1", "passwort": gpw, "passwort2": gpw})
        ok(konto_neu(rid_w, "von Gärtner", g, gpw) is not None, "Recht „Mitglieder“: Einladen in Rolle mit weniger Rechten")
        ok(konto_neu(rid_4, "Hochstapler", g, gpw) is None, "Recht „Mitglieder“: nicht in Rolle mit Rechten, die man selbst nicht hat")
        ok(g.post("/konto/rolle", {"aktion": "neu", "name": "Eigene", "aktuell": gpw})[0] == 403, "Rollen anlegen nur der Chef")
        ok(g.get("/k/kamera-1/einstellungen")[1].endswith("/k/kamera-1/") and w.get("/system")[1] == "/",
           "Ohne Recht keine Einstellungen/System-Seite")
        tb_g, tb_w = (x.get("/k/kamera-1/tagebuch")[2].decode("utf-8", "replace") for x in (g, w))
        ok('action="/k/kamera-1/tagebuch"' in tb_g and 'action="/k/kamera-1/tagebuch"' not in tb_w,
           "Tagebuch-Formular nur mit Recht „Tagebuch“")
        ok(w.post("/k/kamera-1/jetzt", {})[0] == 403, "Ohne Recht: POST abgelehnt (403)")
        # Menü zeigt je Rolle nur, was sie öffnen darf: kein Link im Menü führt zu einer Umleitung
        for wer, br in (("Wächter", w), ("Gärtner", g)):
            kopf = br.get("/k/kamera-1/")[2].decode("utf-8", "replace").split("<main>", 1)[0]
            links = sorted({html.unescape(x).split("#")[0] for x in re.findall(r'<a[^>]*href="(/[^"]*)"', kopf)} - {""})
            falsch = [x for x in links if br.get(x)[1].split("?")[0] != x.split("?")[0]]
            ok(links and not falsch, f"Menü {wer}: {len(links)} Links, alle erlaubt {falsch or ''}")
        ok(w.post("/konto/ansicht", {"ansicht": "erweitert", "weiter": "/"})[0] == 400
           and '<form method="post" action="/konto/ansicht"' not in w.get("/k/kamera-1/")[2].decode("utf-8", "replace"),
           "Gast (Rolle ohne Rechte): kein Umschalten, kein Schalter")
        b.post("/konto/rolle", {"aktion": "speichern", "id": rid_w, "name": "Wächter", "recht": ["einstellungen"], "aktuell": pw})
        ok(w.post("/konto/ansicht", {"ansicht": "erweitert", "weiter": "/"})[0] == 200, "Kein Gast mehr: Umschalten geht")
        ok(w.get("/k/kamera-1/einstellungen")[0] == 200 and "/einstellungen" in w.get("/k/kamera-1/einstellungen")[1],
           "Rechte einer Rolle gelten sofort")
        url_k1 = lade_kamera("kamera-1")["kamera_url"]
        t = w.get("/k/kamera-1/einstellungen")[2].decode("utf-8", "replace")
        abschicken(w, "/k/kamera-1/einstellungen", "/einstellungen", {"kamera_url": "https://boese.example", "kamera_passwort": "x"})
        ok('name="kamera_url"' not in t and lade_kamera("kamera-1")["kamera_url"] == url_k1,
           "Recht „Einstellungen“ ohne „Kameras“: Kamera-Adresse/Passwort nicht änderbar (kein Passwort an fremde Adresse)")
        # Foto-Ordner nur mit Recht „System“: FloraSpec schreibt dort hinein und löscht alte Tagesfotos
        archiv_k1 = lade_kamera("kamera-1")["archiv_ordner"]
        fremd_ordner = daten / "fremder-ordner"
        abschicken(w, "/k/kamera-1/einstellungen", "/einstellungen", {"archiv_ordner": str(fremd_ordner), "tagesfotos_tage": "1"})
        ok('name="archiv_ordner"' not in t and lade_kamera("kamera-1")["archiv_ordner"] == archiv_k1 and not fremd_ordner.exists(),
           "Recht „Einstellungen“ ohne „System“: Foto-Ordner nicht änderbar")
        # Aufräumen löscht im Tagesfoto-Ordner nur Dateinamen, die FloraSpec selbst vergibt
        fremd, eigen = Path(archiv_k1) / "2001-01-01 Urlaub.jpg", Path(archiv_k1) / "2001-01-02.jpg"
        for f in (fremd, eigen):
            f.write_bytes(b"\xff\xd8\xff\xd9")
        abschicken(b, "/k/kamera-1/einstellungen", "/einstellungen", {"tagesfotos_tage": "1"})
        b.post("/k/kamera-1/jetzt", {})
        ok(fremd.exists() and not eigen.exists(), "Aufräumen: alte Tagesfotos weg, fremde Datei mit Datum im Namen bleibt")
        fremd.unlink(missing_ok=True)
        abschicken(b, "/k/kamera-1/einstellungen", "/einstellungen", {"tagesfotos_tage": "0"})
        b.post("/konto/rolle", {"aktion": "speichern", "id": rid_w, "name": "Wächter", "aktuell": pw})
        ok(w.get("/k/kamera-1/einstellungen")[1].endswith("/k/kamera-1/"), "Recht wieder entzogen")
        b.post("/konto/rolle", {"aktion": "loeschen", "id": rid_4, "aktuell": pw})
        ok(not any(r["id"] == rid_4 for r in json.loads((daten / "config.json").read_text(encoding="utf-8"))["rollen"]),
           "Leere Rolle gelöscht")
        v = http.client.HTTPSConnection("127.0.0.1", port, context=kontext_ohne_pruefung(), timeout=30)
        v.request("POST", "/login", body=urllib.parse.urlencode({"benutzer": "waechter1", "passwort": wpw, "merken": "on"}),
                  headers={"Host": f"localhost:{port}", "Content-Type": "application/x-www-form-urlencoded"})
        r = v.getresponse()
        r.read()
        ok(r.status == 303 and "Max-Age" not in (r.getheader("Set-Cookie") or "x"),
           "Wächter: kein „angemeldet bleiben“ (Sitzungs-Cookie)")

        # Änderungsprotokoll
        code, _, t = b.get("/aenderungen")
        t = t.decode("utf-8", "replace")
        ok(code == 200 and "tester" in t and "rollen" in t and "kamera_passwort" not in t.split("FloraSpec")[0],
           "Änderungsprotokoll (wer, was)")
        code, url, _ = w.get("/aenderungen")
        ok("/aenderungen" not in url, "Änderungsprotokoll nicht für Wächter")

        # Klima & VPD (Sensorwerte der Fake-Kamera + von Hand)
        code, url, _ = b.post("/k/kamera-1/klima", {"temp": "25,5", "rlf": "60", "pflanze": "1"})
        code, _, t = b.get("/k/kamera-1/klima")
        t = t.decode("utf-8", "replace")
        ok(code == 200 and ("25,5 °C" in t or "25.5 °C" in t) and "kPa" in t and ("Sensor (Kamera)" in t or "sensor (camera)" in t),
           "Klima: Wert von Hand und vom Sensor der Kamera, VPD berechnet")
        b.post("/k/kamera-1/klima/einstellung", {"profil": "cannabis", "phase": "bluete", "klima_vergleich": "on", "blatt_abweichung": "2"})
        t = b.get("/k/kamera-1/")[2].decode("utf-8", "replace")
        ok("🎯" in b.get("/k/kamera-1/klima")[2].decode("utf-8", "replace") and "VPD" in t, "Klima: Phase mit Richtwerten, Karte in der Übersicht")
        ok(b.post("/k/kamera-1/klima", {"temp": "99", "rlf": "60"})[0] == 200 and
           b.get("/k/kamera-1/klima")[2].decode("utf-8", "replace").count("99,0 °C") + b.get("/k/kamera-1/klima")[2].decode("utf-8", "replace").count("99.0 °C") == 0,
           "Klima: unsinnige Werte abgelehnt")
        ok(w.get("/k/kamera-1/klima")[0] == 200 and 'action="/k/kamera-1/klima"' not in w.get("/k/kamera-1/klima")[2].decode("utf-8", "replace"),
           "Klima: Wächter sieht Werte, kann nichts eintragen")

        # Sensoren an der Kamera (floraspec-14): Messwerte aus dem Kameraspeicher, Bodenfeuchte, Einmessen
        fw_vorher = FAKE["firmware"]
        FAKE["firmware"] = "floraspec-14"
        b.post("/k/kamera-1/jetzt", {})                 # FloraSpec merkt sich die neue Firmware
        jetzt = int(time.time())
        FAKE["messwerte"] = [f"{jetzt + 60},p,3,100,21.0,50.0,1500,1", f"{jetzt + 120},p,3,160,,,1200,0", "kaputt"]
        b.post("/k/kamera-1/puffer", {"aktion": "abholen"})
        b.post("/k/kamera-1/puffer", {"aktion": "abholen"})     # zweimal: nichts doppelt
        t = b.get("/k/kamera-1/klima")[2].decode("utf-8", "replace")
        ok("1500 mV" in t and t.count("1200 mV") == 0 and t.count("21,0 °C") + t.count("21.0 °C") == 0,
           "Messwerte aus dem Kameraspeicher: Bodenwert nachgetragen, Klima nicht doppelt, Sensor „nicht gesteckt“ ignoriert")
        FAKE["boden"] = 2200
        code, _, t = b.post("/k/kamera-1/klima/boden", {"aktion": "trocken"})
        FAKE["boden"] = 1000
        code2, _, t = b.post("/k/kamera-1/klima/boden", {"aktion": "nass"})
        t = t.decode("utf-8", "replace")
        ok(code == 200 and code2 == 200 and "100 %" in t and "1000 mV" in t, "Bodenfeuchte: trocken/nass eingemessen, Prozent angezeigt")
        t = b.post("/k/kamera-1/klima/boden", {"aktion": "speichern", "boden_trocken_mv": "1000", "boden_nass_mv": "950"})[2].decode("utf-8", "replace")
        ok("200 mV" in t, "Bodenfeuchte: zu dicht beieinander abgelehnt")
        ok(w.post("/k/kamera-1/klima/boden", {"aktion": "trocken"})[0] in (302, 303, 403) or
           "boden_trocken_mv" not in w.get("/k/kamera-1/klima")[2].decode("utf-8", "replace"), "Bodenfeuchte: Wächter kann nicht einmessen")
        # Abgleich Temperatur/Luftfeuchte: Fake-Sensor zeigt 24,5 °C / 58 %, Referenz 23,5 °C / 62 %
        t = b.post("/k/kamera-1/klima/sensor", {"aktion": "punkt", "ref_temp": "23,5", "ref_rlf": "62"})[2].decode("utf-8", "replace")
        ok(("−1,0 °C" in t or "-1,0 °C" in t or "-1.0 °C" in t) and ("+4,0 %" in t or "+4.0 %" in t)
           and ("<b>23,5 °C / 62,0 %</b>" in t or "<b>23.5 °C / 62.0 %</b>" in t), "Sensor-Abgleich: Referenzpunkt → fester Ausgleich")
        ok(t.count("24,5 °C") + t.count("24.5 °C") == 2 and ("Sensorwerte neu berechnet" in t or "sensor values recalculated" in t),
           "Sensor-Abgleich: bisherige Sensorwerte neu berechnet (nur noch Meldung + Rohwert-Zeile zeigen 24,5)")
        t = b.post("/k/kamera-1/klima/sensor", {"aktion": "loeschen", "nr": "0"})[2].decode("utf-8", "replace")
        ok("<b>24,5 °C / 58,0 %</b>" in t or "<b>24.5 °C / 58.0 %</b>" in t, "Sensor-Abgleich: Punkt gelöscht, wieder Rohwerte")

        # Mehrere Sensoren (floraspec-17): erkannte Liste, Hauptsensoren, weitere Sensoren, Abgleich/Einmessen je Sensor
        FAKE["firmware"] = "floraspec-17"
        FAKE["sensoren"] = [
            {"id": "dht22-21", "typ": "dht22", "pin": 21, "ok": True, "temp": 22.0, "rlf": 50.0},
            {"id": "dht22-47", "typ": "dht22", "pin": 47, "ok": True, "temp": 26.0, "rlf": 40.0},
            {"id": "ds18b20-14", "typ": "ds18b20", "pin": 14, "ok": True, "temp": 18.0},
            {"id": "bme280-41-42-76", "typ": "bme280", "pin": 41, "pin2": 42, "adr": 118, "ok": False},
            {"id": "analog-1", "typ": "analog", "pin": 1, "ok": True, "mv": 1800, "streuung": 5, "da": True},
            {"id": "analog-3", "typ": "analog", "pin": 3, "ok": True, "mv": 2500, "streuung": 5, "da": True},
            {"id": "<script>", "typ": "dht22", "pin": 1}]
        kam1 = lambda: next(e for e in json.loads((daten / "config.json").read_text(encoding="utf-8"))["kameras"]
                            if e["id"] == "kamera-1")
        sw_datei = daten / "daten" / "kameras" / "kamera-1" / "sensorwerte.json"
        b.post("/k/kamera-1/jetzt", {})
        ok(kam1().get("sensor_haupt") == {"klima": "dht22-21", "boden": "analog-1"}, "Sensoren: erste erkannte = Hauptsensoren")
        t = b.get("/k/kamera-1/klima")[2].decode("utf-8", "replace")
        ok('id="sensor-namen"' in t and "DS18B20 · GPIO 14" in t and "I²C 41/42 (0x76)" in t and "&lt;script&gt;" not in t
           and ("26,0 °C / 40,0 %" in t or "26.0 °C / 40.0 %" in t),
           "Sensoren: Karte zeigt alle (ungültige Einträge fallen weg), weitere Sensoren mit Wert")
        kl = json.loads((daten / "daten" / "kameras" / "kamera-1" / "klima.json").read_text(encoding="utf-8"))["eintraege"]
        ki = json.loads((daten / "daten" / "kameras" / "kamera-1" / "kamera_info.json").read_text(encoding="utf-8"))
        ok(ki.get("temperatur") == 22.0 and ki.get("luftfeuchte") == 50.0 and ki.get("sensor_klima") == "dht22-21"
           and all(x.get("sensor") == "dht22-21" for x in kl if x.get("quelle") == "kamera"),
           "Sensoren: Werte des Hauptsensors statt der alten Felder, bisherige Sensorwerte ihm zugeordnet")
        sw = json.loads(sw_datei.read_text(encoding="utf-8")) if sw_datei.exists() else []
        ok(sw and set(sw[-1]["werte"]) == {"dht22-21", "dht22-47", "ds18b20-14", "analog-1", "analog-3"},
           "Sensoren: Rohwerte aller gültigen Sensoren in sensorwerte.json")
        code, _, t = b.post("/k/kamera-1/klima/sensornamen", {"sensorliste": "1", "aktion": "speichern", "haupt_klima": "dht22-47",
                                                            "haupt_boden": "analog-1", "name_dht22-21": "Unten",
                                                            "name_dht22-47": "Oben", "name_ds18b20-14": "Wasser"})
        k = kam1()
        ok(code == 200 and k["sensor_haupt"]["klima"] == "dht22-47" and k.get("klima_sensor_name") == "Oben"
           and k["sensoren_extra"]["dht22-21"]["name"] == "Unten" and k["sensoren_extra"]["ds18b20-14"]["name"] == "Wasser",
           "Sensoren: Hauptsensor gewechselt, Namen je Sensor")
        t = b.post("/k/kamera-1/klima/sensornamen", {"sensorliste": "1", "haupt_klima": "ds18b20-14"})[2].decode("utf-8", "replace")
        ok(kam1()["sensor_haupt"]["klima"] == "dht22-47" and ("Aufgabe" in t or "role" in t),
           "Sensoren: nur-Temperatur-Sensor kann nicht Hauptsensor Klima werden")
        t = b.post("/k/kamera-1/klima/sensor", {"sensor": "dht22-21", "aktion": "punkt", "ref_temp": "21", "ref_rlf": "55"})[2].decode("utf-8", "replace")
        t2 = b.post("/k/kamera-1/klima/sensor", {"sensor": "ds18b20-14", "aktion": "punkt", "ref_temp": "19,5"})[2].decode("utf-8", "replace")
        k = kam1()
        ok(k["sensoren_extra"]["dht22-21"]["ref"][0]["roh"] == [22.0, 50.0] and k["sensoren_extra"]["ds18b20-14"]["ref"][0]["ref"] == [19.5]
           and not k.get("sensor_ref") and ("21,0 °C / 55,0 %" in t2 or "21.0 °C / 55.0 %" in t2) and ("19,5 °C" in t2 or "19.5 °C" in t2),
           "Sensoren: Abgleich je weiterem Sensor (mit und ohne Luftfeuchte)")
        b.post("/k/kamera-1/klima/boden", {"sensor": "analog-3", "aktion": "trocken"})
        ok(kam1()["sensoren_extra"]["analog-3"].get("trocken") == 2500 and not kam1().get("boden_trocken_mv") == 2500,
           "Sensoren: weiterer Bodensensor eingemessen, Hauptsensor unberührt")
        b.post("/k/kamera-1/klima/sensornamen", {"sensorliste": "1", "haupt_klima": "dht22-21"})
        k = kam1()
        ok(k["sensor_haupt"]["klima"] == "dht22-21" and k.get("klima_sensor_name") == "Unten" and k["sensor_ref"][0]["ref"] == [21.0, 55.0]
           and k["sensoren_extra"]["dht22-47"]["name"] == "Oben", "Sensoren: zurückgewechselt – Name und Abgleich wandern mit")
        ok(w.post("/k/kamera-1/klima/sensornamen", {"sensorliste": "1", "haupt_klima": "dht22-47"})[0] in (200, 302, 303, 403)
           and kam1()["sensor_haupt"]["klima"] == "dht22-21", "Sensoren: Wächter kann den Hauptsensor nicht wechseln")
        # Zuordnung je Sensor: weiterer Klima-Sensor → eigener Klima-Verlauf; Kontrolle gleicht einen anderen an
        b.post("/k/kamera-1/klima/sensornamen", {"sensorliste": "1", "aktion": "speichern", "rolle_dht22-47": "0",
                                                 "rolle_ds18b20-14": "k:dht22-21", "rolle_dht22-21": "m"})
        k = kam1()
        ok(k["sensoren_extra"]["dht22-47"].get("pflanze") == 0 and k["sensoren_extra"]["ds18b20-14"].get("kontrolle") == "dht22-21"
           and k.get("klima_sensor_pflanze") == 0, "Sensoren: Zuordnung je Sensor (Durchgang, Kontrolle; Hauptsensor nie „nur mitmessen“)")
        t = b.post("/k/kamera-1/klima/sensornamen", {"sensorliste": "1", "rolle_dht22-47": "k:ds18b20-14"})[2].decode("utf-8", "replace")
        ok(not kam1()["sensoren_extra"]["dht22-47"].get("kontrolle") and ("Kontrolle braucht" in t or "control needs" in t),
           "Sensoren: Kontrolle einer Kontrolle abgelehnt")
        jetzt_ = datetime.now().replace(microsecond=0)
        sw_datei.write_text(json.dumps([{"zeit": (jetzt_ - timedelta(hours=4 - i)).isoformat(), "werte": {
            "dht22-21": {"t": 22.0, "h": 50.0}, "dht22-47": {"t": 26.0, "h": 40.0}, "ds18b20-14": {"t": 18.0}}} for i in range(3)]),
            encoding="utf-8")
        b.post("/k/kamera-1/jetzt", {})
        kl = json.loads((daten / "daten" / "kameras" / "kamera-1" / "klima.json").read_text(encoding="utf-8"))["eintraege"]
        oben = [x for x in kl if x.get("sensor") == "dht22-47"]
        ok(oben and oben[-1]["roh"] == [26.0, 40.0] and oben[-1]["pflanze"] == 0 and not any(x.get("sensor") == "ds18b20-14" for x in kl),
           "Sensoren: weiterer Sensor mit Zuordnung trägt eigene Klima-Werte ein, Kontrolle nicht")
        haupt_ = [x for x in kl if x.get("sensor") == "dht22-21" and x.get("roh")]
        ok(haupt_ and all(x["temp"] == round(x["roh"][0] - 2.5, 1) and x["rlf"] == round(x["roh"][1] + 5, 1) for x in haupt_),
           "Sensoren: Kontrolle gleicht den Hauptsensor an (22,0 → 19,5 wie die Kontrolle mit eigenem Abgleich), Verlauf neu berechnet")
        t = b.get("/k/kamera-1/klima")[2].decode("utf-8", "replace")
        ok("⚖" in t and ("Gleicht sich automatisch" in t or "Adjusts itself" in t) and ("Kontrolle für" in t or "Control for" in t),
           "Sensoren: Hinweis auf den Abgleich über die Kontrolle")
        b.post("/k/kamera-1/klima/sensornamen", {"sensorliste": "1", "rolle_ds18b20-14": "m", "rolle_dht22-47": "m"})
        kl = json.loads((daten / "daten" / "kameras" / "kamera-1" / "klima.json").read_text(encoding="utf-8"))["eintraege"]
        haupt_ = [x for x in kl if x.get("sensor") == "dht22-21" and x.get("roh")]
        ok(haupt_ and all(x["temp"] == round(x["roh"][0] - 1, 1) for x in haupt_),
           "Sensoren: Kontrolle entfernt – wieder Abgleich von Hand, Werte neu berechnet")
        b.post("/k/kamera-1/klima/sensornamen", {"sensorliste": "1", "aktion": "suchen"})
        ok(FAKE["suchen"] == ["neu=1"], "Sensoren: Neu suchen an die Kamera geschickt")
        FAKE.update(firmware=fw_vorher, boden=None, messwerte=[], sensoren=None)
        b.post("/k/kamera-1/jetzt", {})

        # Pflanzenprofile: Editor, Export, Import, Auswahl unter Klima
        t = b.get("/k/kamera-1/profile")[2].decode("utf-8", "replace")
        ok("Cannabis" in t and "/profile/export?id=cannabis" in t, "Profile: Liste mit eingebautem Cannabis-Profil")
        mitgeliefert = sorted(p.stem for p in (Path(args.floraspec).resolve().parent / "pflanzenprofile_eingebaut").glob("*.json"))
        fehlen = [x for x in mitgeliefert if f"/profile/export?id={x}" not in t]
        ok(len(mitgeliefert) >= 50 and not fehlen and "/profile/loeschen" not in t,
           f"Profile: alle {len(mitgeliefert)} mitgelieferten eingebaut (nicht löschbar)" + (f" – FEHLEN: {fehlen}" if fehlen else ""))
        roh = b.get("/k/kamera-1/profile/export?id=basilikum")[2]
        b.post_datei("/k/kamera-1/profile/import", {}, "datei", "basilikum.json", roh)
        ok("id=basilikum-2" in b.get("/k/kamera-1/profile")[2].decode("utf-8", "replace"), "Profile: Import eines eingebauten Profils als Kopie")
        b.post("/k/kamera-1/profile/loeschen", {"id": "basilikum-2"})
        tomate_alt = json.loads(b.get("/k/kamera-1/profile/export?id=tomate")[2])
        b.post("/k/kamera-1/profile/speichern", {"id": "tomate", "name": "Tomate", "namen": "paradeiser", "kaelte": "8",
               **{f"{k}_{x}_0": v for k, (von, bis) in (("vpd", ("0.5", "1")), ("temp", ("20", "26")), ("rlf", ("60", "75")))
                  for x, v in (("von", von), ("bis", bis))}, "ph_name_0": "Alles"})
        t = b.get("/k/kamera-1/profile")[2].decode("utf-8", "replace")
        ok("Zurücksetzen" in t or "Reset" in t, "Profile: eingebautes Profil geändert → „Zurücksetzen“")
        b.post("/k/kamera-1/profile/loeschen", {"id": "tomate"})
        ok(json.loads(b.get("/k/kamera-1/profile/export?id=tomate")[2]) == tomate_alt, "Profile: Zurücksetzen stellt das eingebaute Profil wieder her")
        tomate = {"name": "Testtomate", "namen": "testtomato",
                  "ph_name_0": "Jungpflanze", "vpd_von_0": "0,6", "vpd_bis_0": "1", "temp_von_0": "20",
                  "temp_bis_0": "25", "rlf_von_0": "60", "rlf_bis_0": "75",
                  "ph_name_1": "Fruchtbildung", "vpd_von_1": "0.9", "vpd_bis_1": "1.3", "temp_von_1": "21",
                  "temp_bis_1": "27", "rlf_von_1": "55", "rlf_bis_1": "70"}
        t = b.post("/k/kamera-1/profile/speichern", tomate)[2].decode("utf-8", "replace")
        ok("/profile/export?id=testtomate" in t, "Profile: neues Profil im Editor gespeichert")
        t = b.post("/k/kamera-1/profile/speichern", dict(tomate, id="testtomate", vpd_von_1="2", vpd_bis_1="1"))[2].decode("utf-8", "replace")
        ok('name="ph_name"' in t and "Fruchtbildung" in t and 'value="1,3"' not in t, "Profile: falscher Bereich abgelehnt, Editor behält die Eingaben")
        code, _, roh = b.get("/k/kamera-1/profile/export?id=testtomate")
        export = json.loads(roh)
        ok(code == 200 and export["floraspec_profil"] == 2 and [p["id"] for p in export["phasen"]] == ["jungpflanze", "fruchtbildung"]
           and export["phasen"][1]["vpd"] == [0.9, 1.3], "Profile: Export als JSON (fehlerhafte Änderung nicht gespeichert)")
        t = b.post_datei("/k/kamera-1/profile/import", {}, "datei", "testtomate.json", roh)[2].decode("utf-8", "replace")
        ok("id=testtomate-2" in t, "Profile: Import legt bei gleicher id eine Kopie an")
        t = b.post_datei("/k/kamera-1/profile/import", {}, "datei", "x.json", b"{kaputt")[2].decode("utf-8", "replace")
        ok('class="minus"' in t, "Profile: kaputte Datei abgelehnt")
        # Ein Profil (auch importiert) mit „</script>“ im Namen darf auf der Klima-Seite kein Skript einschleusen
        boese = {"floraspec_profil": 2, "id": "xss-test", "name": "XSS</script><script>xssa()</script>",
                 "phasen": [{"id": "p1", "name": "P</script><script>xssb()</script>", "vpd": [0.5, 1], "temp": [20, 25], "rlf": [50, 60]}]}
        b.post_datei("/k/kamera-1/profile/import", {}, "datei", "xss.json", json.dumps(boese).encode())
        t = b.get("/k/kamera-1/klima")[2].decode("utf-8", "replace")
        ok("xss-test" in t and "<script>xssa()" not in t and "<script>xssb()" not in t,
           "Profile: Name mit </script> bricht auf der Klima-Seite nicht aus dem Skript aus (XSS)")
        b.post("/k/kamera-1/profile/loeschen", {"id": "xss-test"})
        b.post("/k/kamera-1/klima/einstellung", {"profil": "testtomate", "phase": "fruchtbildung", "klima_vergleich": "on", "blatt_abweichung": "2"})
        t = b.get("/k/kamera-1/klima")[2].decode("utf-8", "replace")
        ok("🎯" in t and "Fruchtbildung" in t, "Profile: eigenes Profil unter Klima gewählt, Richtwerte der Phase")
        # Format 2: Nachtwerte, Lichtstunden, Kälte-/Hitzegrenze
        nacht = dict(tomate, id="testtomate", kaelte="10", hitze="32", nacht_1="on", n_vpd_von_1="0,3", n_vpd_bis_1="0,6",
                     n_temp_von_1="15", n_temp_bis_1="19", n_rlf_von_1="60", n_rlf_bis_1="75",
                     licht_von_1="14", licht_bis_1="18")
        t = b.post("/k/kamera-1/profile/speichern", dict(nacht, licht_von_0="16", licht_bis_0="12"))[2].decode("utf-8", "replace")
        ok('class="minus"' in t and 'name="nacht" checked' in t, "Profile: falsche Lichtstunden abgelehnt, Nachtwerte bleiben im Editor")
        t = b.post("/k/kamera-1/profile/speichern", dict(nacht, kaelte="35"))[2].decode("utf-8", "replace")
        ok('class="minus"' in t, "Profile: Kältegrenze über dem erlaubten Bereich abgelehnt")
        b.post("/k/kamera-1/profile/speichern", nacht)
        export = json.loads(b.get("/k/kamera-1/profile/export?id=testtomate")[2])
        ok(export["floraspec_profil"] == 2 and export.get("kaelte") == 10 and export.get("hitze") == 32
           and export["phasen"][1].get("nacht", {}).get("temp") == [15, 19] and export["phasen"][1].get("licht") == [14, 18]
           and "nacht" not in export["phasen"][0] and "licht" not in export["phasen"][0],
           "Profile: Nachtwerte, Lichtstunden und Grenzen gespeichert und exportiert")
        b.post("/k/kamera-1/klima/einstellung", {"profil": "testtomate", "phase": "fruchtbildung", "klima_vergleich": "on",
                                                 "klima_warnen": "on", "blatt_abweichung": "2"})
        t = b.get("/k/kamera-1/klima")[2].decode("utf-8", "replace")
        ok("🌙" in t and ("Nachts" in t or "At night" in t) and "14–18" in t and ("unter 10 °C" in t or "below 10 °C" in t),
           "Klima: Tag- und Nachtwerte, Lichtstunden und Grenzen der Phase angezeigt")
        b.post("/k/kamera-1/klima", {"temp": "5", "rlf": "60", "pflanze": "0"})
        t = b.get("/k/kamera-1/")[2].decode("utf-8", "replace")
        ok("Zu kalt" in t or "Too cold" in t, "Klima: Kältewarnung nach der Profil-Grenze")
        b.post("/k/kamera-1/klima/einstellung", {"profil": "cannabis", "phase": "bluete", "klima_vergleich": "on", "blatt_abweichung": "2"})
        # Einstellungen/Grow-Einrichtung: Art ↔ Profil, Profil und Startphase direkt wählbar
        t = b.get("/k/kamera-1/einstellungen")[2].decode("utf-8", "replace")
        ok('id="pp-wahl"' in t and '<option value="testtomate"' in t and ('<option value="Tomate">' in t or '<option value="Tomato">' in t)
           and '<option value="bluete" selected>' in t and 'href="/k/kamera-1/profile?bearbeiten="' in t,
           "Einstellungen: Profil und Phase wählbar, Profile als Art-Vorschläge, Phase bleibt erhalten")
        abschicken(b, "/k/kamera-1/einstellungen", "/einstellungen", {"profil": "testtomate", "phase": "fruchtbildung"})
        t = b.get("/k/kamera-1/klima")[2].decode("utf-8", "replace")
        ok("Fruchtbildung" in t and "🎯" in t, "Einstellungen: Profil und Phase gespeichert, gelten unter Klima")
        abschicken(b, "/k/kamera-1/einstellungen", "/einstellungen", {"profil": "", "phase": "gibtsnicht"})
        t = b.get("/k/kamera-1/klima")[2].decode("utf-8", "replace").split("<main>", 1)[-1]
        ok("🎯" not in t, "Einstellungen: unbekannte Phase wird verworfen")
        b.post("/k/kamera-1/klima/einstellung", {"profil": "cannabis", "phase": "bluete", "klima_vergleich": "on", "blatt_abweichung": "2"})
        t = b.get("/k/kamera-1/profile?bearbeiten=&name=Gurke")[2].decode("utf-8", "replace")
        ok('name="name" value="Gurke"' in t, "Profile: „Profil anlegen“ aus der Einrichtung übernimmt den Namen der Art")
        b.post("/k/kamera-1/profile/loeschen", {"id": "testtomate-2"})
        ok("id=testtomate-2" not in b.get("/k/kamera-1/profile")[2].decode("utf-8", "replace"), "Profile: löschen")
        ok("profile/speichern" not in w.get("/k/kamera-1/profile?bearbeiten=testtomate")[2].decode("utf-8", "replace"),
           "Profile: nicht für Wächter")

        # Tracker einrichten: alle drei Tracker sind aus, bis man sie markiert
        t = b.get("/k/kamera-1/einstellungen")[2].decode("utf-8", "replace")
        ok('data-bereich="tracker"' in t and 'href="/k/kamera-1/tracker_einrichten"' in t, "Einstellungen: Kachel Tracker mit Link zur Einrichtung")
        k1 = lade_kamera("kamera-1")
        ok(not k1.get("gelbtafel_an") and not k1.get("anzeige_an") and not k1.get("substrat_rechteck"), "Tracker: von sich aus alle aus")
        t = b.get("/k/kamera-1/")[2].decode("utf-8", "replace").split("<main>", 1)[-1]     # ohne Menü (Sensoren, Trackercam)
        ok("🟫" not in t and "🪰" not in t, "Übersicht: keine Kacheln für nicht eingerichtete Tracker "
           + repr([t[max(0, i - 80):i + 40] for i in (t.find("🟫"), t.find("🪰")) if i >= 0]))
        code, url, _ = b.get("/k/kamera-1/anzeige")
        ok(code == 200 and url.endswith("/tracker_einrichten"), "alte Adresse /anzeige führt zu „Tracker einrichten“")
        t = b.get("/k/kamera-1/tracker_einrichten")[2].decode("utf-8", "replace")
        ok('id="te-bild"' in t and 'name="gelbtafel_bereich"' in t and 'name="anzeige_temp"' in t and 'name="substrat_rechteck"' in t
           and 'id="te-neu"' in t, "Tracker einrichten: Foto, Rahmen für Gelbtafel, Hygrometer und Erde, „Neues Foto“")
        code, url, jpg = b.get("/k/kamera-1/tracker.jpg")
        ok(code == 200 and jpg[:2] == b"\xff\xd8", "Tracker einrichten: Foto zum Markieren")
        vorher = FAKE["abrufe"]
        ok(b.get("/k/kamera-1/tracker.jpg?neu=1&t=1")[0] == 200 and FAKE["abrufe"] > vorher, "„Neues Foto“ holt ein frisches Bild")
        code, _, t = abschicken(b, "/k/kamera-1/tracker_einrichten", "/tracker_einrichten", {"aktion": "speichern", "gelbtafel_an": "on"})
        ok(not lade_kamera("kamera-1").get("gelbtafel_an") and ("nicht markiert" in t or "not marked" in t),
           "Gelbtafel einschalten ohne Rahmen wird abgelehnt")
        # Anzeige im Bild ablesen (Hygrometer der Fake-Kamera, um 90° gedreht)
        felder = {"anzeige_temp": LCD_FELDER["temp"], "anzeige_rlf": LCD_FELDER["rlf"], "anzeige_drehung": ""}
        code, _, t = abschicken(b, "/k/kamera-1/tracker_einrichten", "/tracker_einrichten", dict(felder, aktion="testen"))
        ok("26 °C" in t and "63 %" in t, "Anzeige ablesen: Test liest 26 °C und 63 %")
        ok(not lade_kamera("kamera-1").get("anzeige_temp"), "Testen speichert nichts")
        abschicken(b, "/k/kamera-1/tracker_einrichten", "/tracker_einrichten", dict(felder, aktion="speichern", anzeige_an="on"))
        ok(lade_kamera("kamera-1").get("anzeige_an") is True and lade_kamera("kamera-1").get("anzeige_drehung") in (90, 270),
           f"Hygrometer gespeichert (Drehung 90° erkannt: {lade_kamera('kamera-1').get('anzeige_drehung')}, an {lade_kamera('kamera-1').get('anzeige_an')})")
        b.post("/k/kamera-1/jetzt", {})
        t = b.get("/k/kamera-1/klima")[2].decode("utf-8", "replace")
        ok(("Anzeige (Kamera)" in t or "display (camera)" in t) and ("26,0 °C" in t or "26.0 °C" in t),
           "Anzeige: bei jedem Foto abgelesen und unter Klima eingetragen")
        ok(w.get("/k/kamera-1/tracker_einrichten")[0] != 200 or "anzeige_temp" not in w.get("/k/kamera-1/tracker_einrichten")[2].decode("utf-8", "replace"),
           "Tracker einrichten: nicht für Wächter")

        # Logo: FloraSpec-Logo auf der Anmeldeseite und als Tab-Symbol, runder Rahmen oben links (eigenes Bild, aus)
        anon = Browser(f"https://127.0.0.1:{port}")
        t = anon.get("/login")[2].decode("utf-8", "replace")
        ok("/marke/floraspec-logo-quer.svg" in t and 'rel="icon"' in t and 'class="eigenlogo"' in t,
           "Logo: Anmeldeseite mit FloraSpec-Logo, Tab-Symbol und Rahmen")
        ok(anon.get("/marke/floraspec-app-icon.svg")[0] == 200, "Logo: Dateien ohne Anmeldung abrufbar")
        from PIL import Image
        puffer = io.BytesIO()
        Image.new("RGB", (900, 700), (60, 160, 70)).save(puffer, "PNG")
        b.post_datei("/k/kamera-1/logo", {"aktion": "speichern", "logo_an": "on"}, "logo", "pflanze.png", puffer.getvalue())
        t = b.get("/k/kamera-1/")[2].decode("utf-8", "replace")
        m = re.search(r'src="(/logo/logo-[0-9a-f]{8}\.(?:jpg|png))"', t)
        ok(m is not None and 'class="titel-zeichen"' in t, "Logo: eigenes Bild im Rahmen, FloraSpec-Zeichen dann im Titel")
        if m:
            code, _, bild = b.get(m.group(1))
            groesse = Image.open(io.BytesIO(bild)).size if code == 200 else (0, 0)
            ok(code == 200 and max(groesse) <= 512, f"Logo: eigenes Bild verkleinert ({groesse[0]}×{groesse[1]})")
            ok(w.get(m.group(1))[0] == 200, "Logo: Wächter sieht das eigene Bild")
            ok(m.group(1) not in anon.get("/login")[2].decode("utf-8", "replace"), "Logo: eigenes Bild nicht auf der Anmeldeseite")
        b.post_datei("/k/kamera-1/logo", {"aktion": "speichern"}, "logo", "", b"")
        t = b.get("/k/kamera-1/")[2].decode("utf-8", "replace")
        ok('class="eigenlogo' not in t and 'class="titel-zeichen"' in t, "Logo: Rahmen ausschaltbar")
        b.post("/k/kamera-1/logo", {"aktion": "loeschen"})
        b.post("/k/kamera-1/logo", {"aktion": "speichern", "logo_an": "on"})
        ok("/marke/floraspec-icon.svg" in b.get("/k/kamera-1/")[2].decode("utf-8", "replace"), "Logo: zurück zum FloraSpec-Logo")

        # Rauch-/Flammenverdacht (Prüfabstand im Test 2 s): Flamme wird gemeldet, ausgeschaltet keine Prüfbilder mehr
        b.post("/k/kamera-1/brand", {"brand_an": "on"})
        time.sleep(7)                                   # ein paar unauffällige Bilder als Vergleich
        FAKE["bild"] = testbild_flamme()
        gemeldet = False
        for _ in range(20):
            time.sleep(1)
            if "FLAMMENVERDACHT" in b.get("/k/kamera-1/")[2].decode("utf-8", "replace") or \
                    "FLAME SUSPICION" in b.get("/k/kamera-1/")[2].decode("utf-8", "replace"):
                gemeldet = True
                break
        FAKE["bild"] = testbild()
        ok(gemeldet, "Rauch/Flammen: Flamme im Bild wird gemeldet")
        b.post("/k/kamera-1/brand", {})
        vorher, ruhig = FAKE["abrufe"], 0
        for _ in range(30):                             # eine gerade laufende Prüfung darf noch zu Ende gehen
            time.sleep(1)
            ruhig = ruhig + 1 if FAKE["abrufe"] == vorher else 0
            vorher = FAKE["abrufe"]
            if ruhig >= 3:
                break
        time.sleep(8)
        ok(ruhig >= 3 and FAKE["abrufe"] == vorher, "Rauch/Flammen: ausgeschaltet keine Prüfbilder mehr")

        # VPD gut sichtbar in der Übersicht (Klimawert wurde oben eingetragen)
        t = b.get("/k/kamera-1/")[2].decode("utf-8", "replace")
        kacheln = t.split('data-liste="kacheln"', 1)[-1].split('class="karte"', 1)[0]
        ok('class="kachel" href="/k/kamera-1/klima"' in kacheln and "kPa" in kacheln, "VPD-Kachel in der Übersicht")

        # FAQ für alle Konten, Anleitung zeigt die eigenen Kameras
        code, _, t = b.get("/faq")
        t = t.decode("utf-8", "replace")
        ok(code == 200 and all(f'id="{k}"' in t for k in ("esp32", "kameras", "linse", "autofokus"))
           and "OV3660" in t and "/k/kamera-1/schaerfe" in t, "FAQ mit Anleitung und eigenen Kameras")
        code, url, t = w.get("/faq")
        t = t.decode("utf-8", "replace")
        ok(code == 200 and url.endswith("/faq") and 'id="autofokus"' in t and "/schaerfe" not in t, "FAQ für Wächter (ohne Admin-Links)")
        ok('href="/faq"' in b.get("/k/kamera-1/")[2].decode("utf-8", "replace"), "FAQ im Menü (ohne Kamera-Präfix)")
        ok(all(f'id="{k}"' in t for k in ("einstellen", "dupont", "pins", "module", "verbindungen", "anbringen")),
           "FAQ: Einstellungen, Dupont, Pins, Module, Anschlussarten, Anbringen")
        for wer in (b, w):
            code, url, t = wer.get("/anleitungen")
            t = t.decode("utf-8", "replace")
            ok(code == 200 and url.endswith("/anleitungen") and all(f'id="{k}"' in t for k in ("pinbelegung", "i2c_klima", "ds18b20", "bodenfeuchte"))
               and "GPIO 21" in t, "Anleitungen erreichbar" + (" (Wächter)" if wer is w else ""))
        ok('href="/anleitungen"' in b.get("/k/kamera-1/")[2].decode("utf-8", "replace"), "Anleitungen im Menü (ohne Kamera-Präfix)")

        # Steckbrief: Profilbild und Aufgabe
        puffer = io.BytesIO()
        bild = Image.new("RGB", (640, 400), (200, 60, 90))
        exif = Image.Exif()
        exif[0x010E] = "GEHEIM-ORT"
        bild.save(puffer, "JPEG", exif=exif)
        t = b.post_datei("/konto/steckbrief", {"aktion": "speichern", "job": "Gießdienst <b>Raum 2</b>"}, "bild", "ich.jpg",
                         puffer.getvalue())[2].decode("utf-8", "replace")
        m = re.search(r'src="(/profilbild/p-[0-9a-f]{12}\.jpg)"', t)
        ok(m and "Gießdienst &lt;b&gt;Raum 2&lt;/b&gt;" in t, "Steckbrief: Bild und Aufgabe gespeichert (Text maskiert)")
        code, _, roh = b.get(m.group(1)) if m else (0, "", b"")
        ok(code == 200 and Image.open(io.BytesIO(roh)).size == (256, 256) and b"GEHEIM-ORT" not in roh,
           "Steckbrief: Bild quadratisch 256 px, ohne Metadaten")
        ok(m and not anon.get(m.group(1))[2].startswith(b"\xff\xd8") and w.get(m.group(1))[2].startswith(b"\xff\xd8")
           and b.get("/profilbild/p-000000000000.jpg")[0] == 404,
           "Steckbrief: Bild nur nach Anmeldung")
        ok("Gießdienst" not in (daten / "config.json").read_text(encoding="utf-8"), "Steckbrief: Aufgabe verschlüsselt gespeichert")
        t = b.post_datei("/konto/steckbrief", {"aktion": "speichern"}, "bild", "x.jpg", b"kein bild")[2].decode("utf-8", "replace")
        ok("class=\"karte\" id=\"steckbrief\"" in t and m and m.group(1) in t, "Steckbrief: kaputtes Bild abgelehnt, altes bleibt")
        b.post("/konto/steckbrief", {"aktion": "bild_weg"})
        ok(m and b.get(m.group(1))[0] == 404, "Steckbrief: Bild entfernt")
        # Profilbild mit 49 MP (als PNG nur wenige KB) darf jedes Konto hochladen: ohne große Speicherspitze
        puffer = io.BytesIO()
        Image.new("RGB", (7000, 7000), (40, 160, 40)).save(puffer, "PNG")
        status = Path(f"/proc/{proc.pid}/status")
        speicher = lambda feld: int(next(z.split()[1] for z in status.read_text().splitlines() if z.startswith(feld))) // 1024
        if status.exists():
            Path(f"/proc/{proc.pid}/clear_refs").write_text("5")          # Spitzenwert (VmHWM) zurücksetzen
            vorher = speicher("VmRSS")
        code = w.post_datei("/konto/steckbrief", {"aktion": "speichern"}, "bild", "gross.png", puffer.getvalue())[0]
        ok(code == 200 and re.search(r'src="(/profilbild/p-[0-9a-f]{12}\.jpg)"', w.get("/konto")[2].decode("utf-8", "replace")),
           "Steckbrief: großes Profilbild angenommen")
        if status.exists():
            ok(speicher("VmHWM") - vorher < 350, f"Steckbrief: großes Profilbild ohne Speicherspitze ({speicher('VmHWM') - vorher} MB mehr)")
        w.post("/konto/steckbrief", {"aktion": "bild_weg"})

        # Kalender: Aufträge, offene Einträge, Bestätigen per Telegram-Knopf, Erinnerungen
        b.post("/telegram", {"token": "123456:" + "A" * 35, "an": "on"})

        def tg_verbinden(br, chat):
            br.post("/konto/telegram/link", {})
            code = re.search(r"t\.me/testbot\?start=([A-Za-z0-9_-]+)", br.get("/konto")[2].decode("utf-8", "replace"))
            tg_update(message={"text": f"/start {code.group(1) if code else ''}", "chat": {"id": chat, "first_name": "T"}})
            return br.post("/konto/telegram/pruefen", {})[2].decode("utf-8", "replace")
        tg_verbinden(b, 1001)
        tg_verbinden(w, 2002)
        verbunden = lambda: sum(1 for k in json.loads((daten / "config.json").read_text(encoding="utf-8"))["konten"]
                                if (k.get("telegram") or {}).get("chat"))
        ok(warten(lambda: verbunden() >= 2, 30), "Telegram: Chef und Wächter verbunden")
        konten_ids = {k.get("rolle"): k["id"] for k in json.loads((daten / "config.json").read_text(encoding="utf-8"))["konten"]
                      if k.get("hash")}
        wid = konten_ids[rid_w]
        morgen = (datetime.now() + timedelta(days=1)).strftime("%Y-%m-%d")
        TG["gesendet"].clear()
        t = b.post("/kalender/neu", {"titel": "Gießen <b>Zelt</b>", "datum": morgen, "uhrzeit": "16:00", "art": "auftrag",
                                     "an": wid, "kamera": "kamera-1"})[2].decode("utf-8", "replace")
        ok("Gießen &lt;b&gt;Zelt&lt;/b&gt;" in t and "kal-raster" in t, "Kalender: Auftrag angelegt (Titel maskiert)")
        kal = lambda: json.loads((daten / "daten" / "kalender.json").read_text(encoding="utf-8"))
        eintrag = kal()["eintraege"][-1]
        warten(lambda: any(m == "sendMessage" and f.get("chat_id") == "2002" for m, f in TG["gesendet"]), 30)
        nachricht = next((f for m, f in TG["gesendet"] if m == "sendMessage" and f.get("chat_id") == "2002"), {})
        knoepfe = [k for r in json.loads(nachricht.get("reply_markup") or '{"inline_keyboard":[]}')["inline_keyboard"] for k in r]
        daten_b = next((k["callback_data"] for k in knoepfe if k["callback_data"].split("|")[2] == "b"), "")
        ok(daten_b and "&lt;b&gt;" in nachricht.get("text", "") and not any(f.get("chat_id") == "1001" for m, f in TG["gesendet"]),
           "Kalender: Auftrag per Telegram mit Knöpfen nur an die beauftragte Person")
        # gefälschte Knöpfe: falsche Prüfsumme, fremder Chat, Gruppe
        teile = (daten_b or "x|x|x|x").split("|")
        tg_update(callback_query={"id": "c1", "from": {"id": 2002}, "message": {"message_id": 5, "chat": {"id": 2002}},
                                  "data": "|".join(teile[:2] + ["a", teile[3]])})
        tg_update(callback_query={"id": "c2", "from": {"id": 1001}, "message": {"message_id": 6, "chat": {"id": 1001}}, "data": daten_b})
        tg_update(callback_query={"id": "c3", "from": {"id": 3003}, "message": {"message_id": 7, "chat": {"id": 2002}}, "data": daten_b})
        w.post("/konto/telegram/pruefen", {})
        ok(kal()["eintraege"][-1]["an"][wid] == "offen", "Kalender: gefälschte/fremde Telegram-Knöpfe abgelehnt")
        tg_update(callback_query={"id": "c4", "from": {"id": 2002}, "message": {"message_id": 5, "chat": {"id": 2002}}, "data": daten_b})
        w.post("/konto/telegram/pruefen", {})
        ok(kal()["eintraege"][-1]["an"][wid] == "bestaetigt"
           and any(m == "editMessageText" and f.get("chat_id") == "2002" for m, f in TG["gesendet"]),
           "Kalender: per Telegram-Knopf bestätigt, Nachricht aktualisiert")
        tw = w.get("/kalender")[2].decode("utf-8", "replace")
        ok('action="/kalender/erinnerung"' in tw and 'action="/kalender/neu"' not in tw and "✅" in tw,
           "Kalender: Wächter sieht eigene Knöpfe, aber kein Anlegen")
        ok(w.post("/kalender/neu", {"titel": "x", "datum": morgen, "uhrzeit": "10:00", "art": "offen"})[0] == 403
           and w.post("/kalender/loeschen", {"id": eintrag["id"]})[0] == 403, "Kalender: Wächter darf nicht anlegen/löschen")
        w.post("/kalender/antwort", {"id": eintrag["id"], "aktion": "ablehnen"})
        ok(kal()["eintraege"][-1]["an"][wid] == "abgelehnt", "Kalender: auf der Seite abgelehnt")
        warten(lambda: any(m == "sendMessage" and f.get("chat_id") == "1001" for m, f in TG["gesendet"]), 10)
        ok(any(m == "sendMessage" and f.get("chat_id") == "1001" for m, f in TG["gesendet"]), "Kalender: Admin erfährt die Absage")
        # Offener Eintrag in 10 Minuten, eintragen, Erinnerung 15 Min. → kommt sofort
        bald = datetime.now() + timedelta(minutes=10)
        b.post("/kalender/neu", {"titel": "Ernte", "datum": bald.strftime("%Y-%m-%d"), "uhrzeit": bald.strftime("%H:%M"),
                                 "art": "offen", "plaetze": "1"})
        ernte = kal()["eintraege"][-1]
        w.post("/kalender/antwort", {"id": ernte["id"], "aktion": "eintragen"})
        t = b.post("/kalender/antwort", {"id": ernte["id"], "aktion": "eintragen"})[2].decode("utf-8", "replace")
        ok(kal()["eintraege"][-1]["dabei"] == [wid], "Kalender: offener Eintrag, Plätze begrenzt")
        TG["gesendet"].clear()
        w.post("/kalender/erinnerung", {"id": ernte["id"], "min": ["15", "99"]})
        ok(kal()["eintraege"][-1]["erinnerung"] == {wid: [15]}, "Kalender: Erinnerung gewählt (nur 15/30/60)")
        warten(lambda: any(f.get("chat_id") == "2002" and "15" in f.get("text", "") for m, f in TG["gesendet"]), 45)
        ok(any(f.get("chat_id") == "2002" and "15" in f.get("text", "") for m, f in TG["gesendet"]), "Kalender: Erinnerung per Telegram")
        n = len(TG["gesendet"])
        ok("Ernte" in b.get("/k/kamera-1/")[2].decode("utf-8", "replace"), "Kalender: nächste Termine in der Übersicht")
        b.post("/kalender/loeschen", {"id": ernte["id"]})
        warten(lambda: len(TG["gesendet"]) > n, 10)
        ok(all(e["id"] != ernte["id"] for e in kal()["eintraege"]) and len(TG["gesendet"]) > n,
           "Kalender: gelöscht, Absage verschickt")

        # Übersicht anpassen (je Konto, auch Wächter)
        t = b.get("/k/kamera-1/")[2].decode("utf-8", "replace")
        ok('data-liste="bloecke"' in t and 'data-ub="kacheln"' in t and 'data-ub="vpd"' in t, "Übersicht: anordenbare Teile")
        reihe = {"bloecke": {"reihe": ["kopf", "protokoll", "diagramme"], "aus": ["tage", "kopf"]},
                 "kacheln": {"reihe": ["flaeche", "wachstum"], "aus": ["gesamt"]}, "boese": {"reihe": ["<x>"]}}
        code, url, t = b.post("/konto/uebersicht", {"anordnung": json.dumps(reihe), "weiter": "/k/kamera-1/"})
        t = t.decode("utf-8", "replace")
        ok(code == 200 and url.endswith("/k/kamera-1/") and t.index('data-ub="protokoll"') < t.index('data-ub="diagramme"')
           and t.index('data-ub="flaeche"') < t.index('data-ub="wachstum"') and 'data-ub="tage" data-ub-name' in t
           and re.search(r'class="ub-teil ub-aus" data-ub="tage"[^>]* hidden', t) and 'class="ub-teil" data-ub="kopf"' in t
           and re.search(r'class="ub-teil ub-aus" data-ub="gesamt"', t) and "boese" not in json.dumps(json.loads((daten / "config.json").read_text(encoding="utf-8"))),
           "Übersicht: Reihenfolge/Ausblenden gespeichert (Kopf bleibt, Unbekanntes verworfen)")
        tw = w.get("/k/kamera-1/")[2].decode("utf-8", "replace")      # Wächter ist wieder Gast: einfache Ansicht
        ok('data-ub="protokoll"' not in tw and 'class="karte ek"' in tw and 'class="ea ' in tw
           and '<form method="post" action="/konto/ansicht"' not in tw, "Gast sieht die einfache Übersicht (Ampel-Karten, kein Umschalter)")
        g.post("/konto/ansicht", {"ansicht": "erweitert", "weiter": "/"})
        tg = g.get("/k/kamera-1/")[2].decode("utf-8", "replace")
        ok(tg.index('data-ub="diagramme"') < tg.index('data-ub="protokoll"'), "Übersicht: Anordnung gilt nur für das eigene Konto")
        code, url, _ = w.post("/konto/uebersicht", {"anordnung": json.dumps({"bloecke": {"reihe": ["klima"], "aus": []}}),
                                                     "weiter": "//boese.example/"})
        ok(code == 200 and "boese" not in url, "Übersicht: Wächter darf anpassen, Weiterleitung nur auf FloraSpec")
        b.post("/konto/uebersicht", {"anordnung": "", "weiter": "/"})
        t = b.get("/k/kamera-1/")[2].decode("utf-8", "replace")
        ok(t.index('data-ub="diagramme"') < t.index('data-ub="protokoll"') and " ub-aus" not in t, "Übersicht: zurück auf Standard")

        # Schärfe-Assistent (feste Linse) und Autofokus (Fake-Kamera mit Fokusmotor)
        code, _, t = b.get("/k/kamera-1/schaerfe")
        t = t.decode("utf-8", "replace")
        ok(code == 200 and 'id="sch-bild"' in t and "/faq#linse" in t and 'action="/k/kamera-1/fokus"' not in t,
           "Schärfe-Assistent (feste Linse: ohne Autofokus-Teil)")
        code, kopf = b.kopfzeilen("/k/kamera-1/schaerfe.jpg")
        wert = kopf.get("X-FloraSpec-Schaerfe") or ""
        ok(code == 200 and wert.isdigit() and int(wert) > 0, f"Live-Schärfewert ({wert})")
        ok(w.get("/k/kamera-1/schaerfe")[1].endswith("/k/kamera-1/"), "Schärfe-Assistent nicht für Wächter")
        FAKE["af"] = True
        b.post("/k/kamera-1/jetzt", {})                 # Kamera meldet jetzt „af“
        code, _, t = b.get("/k/kamera-1/schaerfe")
        ok('action="/k/kamera-1/fokus"' in t.decode("utf-8", "replace"), "Autofokus-Teil bei Kamera mit Fokusmotor")
        b.post("/k/kamera-1/fokus", {"aktion": "bewegen", "fokus_wert": "123"})
        ok(FAKE["fokus"] == 123, "Linse per Regler sofort bewegt")
        b.post("/k/kamera-1/fokus", {"aktion": "auto"})
        zustand = {}
        for _ in range(120):
            time.sleep(1)
            zustand = json.loads(b.get("/k/kamera-1/fokus/status")[2])
            if not zustand.get("laeuft"):
                break
        ok(not zustand.get("fehler") and abs(int(zustand.get("wert") or 0) - FAKE_SCHARF_BEI) <= 32,
           f"Autofokus findet die scharfe Stelle ({zustand.get('wert')}, soll {FAKE_SCHARF_BEI})")
        b.post("/k/kamera-1/fokus", {"aktion": "speichern", "fokus_modus": "manuell", "fokus_wert": "300"})
        b.post("/k/kamera-1/jetzt", {})
        ok(FAKE["fokus"] == 300, "fester Fokus wird vor dem Foto gesetzt")
        b.post("/k/kamera-1/fokus", {"aktion": "speichern", "fokus_modus": "aus", "fokus_wert": "300"})
        FAKE.update(af=False, fokus=-1)
        b.post("/k/kamera-1/jetzt", {})

        # Fotospeicher der Kamera (floraspec-7): Fotos, die die Kamera ohne FloraSpec gemacht hat, abholen und auswerten
        FAKE["firmware"] = "floraspec-7"
        b.post("/k/kamera-1/jetzt", {})                 # FloraSpec merkt sich die neue Firmware
        t = b.get("/k/kamera-1/einstellungen")[2].decode("utf-8", "replace")
        ok('data-bereich="puffer"' in t and 'action="/k/kamera-1/puffer"' in t, "Karte „Fotospeicher in der Kamera“")
        zeilen = lambda: [z.split(",")[0] for z in b.get("/k/kamera-1/daten.csv")[2].decode("utf-8").splitlines()[1:]]
        belegt = {z[:19] for z in zeilen()}
        jetzt, up = int(time.time()), fake_uptime()
        frei = [s_ for s_ in range(40, 4, -3)
                if time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(jetzt - s_)) not in belegt][:3]
        # 1) aus diesem Start, Uhr nur geschätzt (falsch) → genau aus der Laufzeit
        # 2) aus diesem Start, Uhr unbekannt → genau aus der Laufzeit
        # 3) aus diesem Start mit Zeit von FloraSpec
        # 4) älterer Start, liegt (laut Laufzeit) vor dem Grow-Beginn → nicht gewertet, aber von der Kamera gelöscht
        puffer_foto(FAKE["boot"], up - frei[0], jetzt - frei[0], "p")
        puffer_foto(FAKE["boot"] - 1, 500, jetzt - frei[0], "e")
        puffer_foto(FAKE["boot"], up - frei[1], jetzt - 86400, "e")
        puffer_foto(FAKE["boot"], up - frei[2], 0, "u")
        erwartet = [time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(jetzt - s_)) for s_ in frei]
        code, _, t = b.post("/k/kamera-1/puffer", {"aktion": "abholen"})
        neu = zeilen()
        dazu = [datetime.fromisoformat(z).timestamp() for z in neu if z[:19] not in belegt]
        ok(code == 200 and len(dazu) == 3 and all(any(abs(z - datetime.fromisoformat(e).timestamp()) <= 2 for z in dazu)
                                                  for e in erwartet),
           f"Fotos aus dem Kameraspeicher mit berichtigter Zeit ausgewertet ({erwartet} in CSV)")
        ok(neu == sorted(neu), "Messreihe nach dem Nachtragen zeitlich sortiert")
        ok(not FAKE["puffer"], "abgeholte Fotos auf der Kamera gelöscht")
        # Automatisch: FloraSpec schickt den Plan (Lebenszeichen) und holt dabei Neues ab
        name = puffer_foto(FAKE["boot"], fake_uptime() - 3, 0, "u")
        b.post("/k/kamera-1/puffer", {"aktion": "speichern", "puffer_an": "on"})
        ok(warten(lambda: not FAKE["puffer"] and FAKE["plan"], 30), "Plan an die Kamera geschickt, neues Foto automatisch abgeholt")
        plan = FAKE["plan"] or {}
        ok(plan.get("an") == ["1"] and abs(int(plan.get("zeit", ["0"])[0]) - time.time()) < 60 and plan.get("iv")
           and plan.get("fs"), f"Plan: an, Uhrzeit, Intervall, Auflösung ({ {k: v[0] for k, v in plan.items()} })")
        # SD-Karte: behalten – nur die Zeit wird auf der Kamera berichtigt, nichts doppelt ausgewertet
        FAKE["speicher"] = "sd"
        b.post("/k/kamera-1/puffer", {"aktion": "speichern", "puffer_an": "on"})
        warten(lambda: "SD" in b.get("/k/kamera-1/einstellungen")[2].decode("utf-8", "replace"), 20)
        b.post("/k/kamera-1/puffer", {"aktion": "speichern", "puffer_an": "on", "puffer_behalten": "on"})
        # Der Hintergrund-Abgleich kann noch mit der alten Einstellung laufen und würde das Foto abholen und löschen:
        # erst weiter, wenn die Kamera den Plan mit „behalten“ bekommen hat (langsame Windows-Läufer)
        ok(warten(lambda: (FAKE["plan"] or {}).get("beh") == ["1"], 30), "Plan mit „behalten“ an die Kamera geschickt")
        raster_abwarten()
        belegt = zeilen()
        vorher = len(belegt)
        # Eine Sekunde wählen, in der (±1 s) noch kein Foto liegt – sonst wertet FloraSpec es zu Recht als doppelt nicht
        # aus (so wackelte die Windows-CI: das automatisch abgeholte Foto von eben lag zufällig genau dort)
        belegt = {datetime.fromisoformat(z[:19]).timestamp() for z in belegt}
        jetzt = time.time()
        abstand = next(s_ for s_ in range(20, 80) if all(abs(jetzt - s_ - v) > 2 for v in belegt))
        name = puffer_foto(FAKE["boot"], fake_uptime() - abstand, 1000000000 + 7, "e")
        b.post("/k/kamera-1/puffer", {"aktion": "abholen"})
        ok(name in FAKE["puffer"] and len(zeilen()) == vorher + 1, "SD-Karte „behalten“: Foto bleibt auf der Kamera")
        ok(FAKE["zeit_aufrufe"] and FAKE["zeit_aufrufe"][-1][0] == name and FAKE["zeit_aufrufe"][-1][2] == "p"
           and abs(FAKE["zeit_aufrufe"][-1][1] - time.time()) < 30, "Aufnahmezeit auch auf der Kamera berichtigt")
        b.post("/k/kamera-1/puffer", {"aktion": "abholen"})
        ok(len(zeilen()) == vorher + 1, "behaltenes Foto wird nicht ein zweites Mal ausgewertet")
        code, _, t = b.post("/k/kamera-1/puffer", {"aktion": "loeschen"})
        ok(code == 200 and not FAKE["puffer"], "„Alle Fotos auf der Kamera löschen“")
        b.post("/k/kamera-1/puffer", {"aktion": "speichern", "puffer_an": "on"})

        # Gerätestatus mit alter Firmware: nur /status, Hinweis aufs Update
        t = b.get("/geraete")[2].decode("utf-8", "replace")
        ok('data-reiter="floraspec"' in t and 'id="geraet-kamera-1"' in t and "floraspecTeil(" in t and "Python" in t,
           "Gerätestatus: Reiter FloraSpec + Kamera, Kamera wird im Hintergrund abgefragt")
        t = b.get("/geraete?holen=kamera-1")[2].decode("utf-8", "replace")
        ok("/k/kamera-1/einstellungen#firmware" in teil(t, 'id="geraet-kamera-1"', 4000) and "-55 dBm" in t,
           "Gerätestatus mit alter Firmware: Werte aus /status + Hinweis aufs Update")

        # Kamera-Firmware über WLAN aktualisieren
        t = b.get("/k/kamera-1/")[2].decode("utf-8", "replace")
        ok("#firmware" in t and FAKE["ota_neu"] in t, "Hinweis auf neue Kamera-Firmware auf der Übersicht")
        t = b.get("/k/kamera-1/einstellungen")[2].decode("utf-8", "replace")
        ok('data-bereich="firmware"' in t and 'action="/k/kamera-1/kamera_update"' in t, "Knopf „Kamera-Firmware aktualisieren“")
        code, _, t = b.post("/k/kamera-1/kamera_update", {"login_passwort": "falsch"})
        ok(FAKE["firmware"] == "floraspec-7" and "minus" in t.decode("utf-8", "replace"), "Firmware-Update nur mit FloraSpec-Passwort")
        b.post("/k/kamera-1/kamera_update", {"login_passwort": pw})
        ok(warten(lambda: FAKE["firmware"] == FAKE["ota_neu"], 60), "Firmware per WLAN zur Kamera übertragen (Prüfsumme stimmt)")
        ok(warten(lambda: "✅" in teil(b.get("/k/kamera-1/einstellungen")[2].decode("utf-8", "replace"), 'id="kamera-firmware"', 3000), 60),
           "Kamera meldet sich mit neuer Firmware zurück")

        # Gerätestatus mit floraspec-9: Diagnose, Fehlerliste, INA219
        t = teil(b.get("/geraete?holen=kamera-1")[2].decode("utf-8", "replace"), 'id="geraet-kamera-1"', 20000)
        ok("47.2 °C" in t and "52.0 °C" in t and "-61 dBm" in t and "192.0.2.7" in t and "🔴" in t and 'data-laeuft="0"' in t,
           "Gerätestatus: Temperatur mit 24-h-Spitze, WLAN, Fehlerliste, ungewollter Neustart rot")
        ok("mA" in t and "W" in t and 'action="/geraete/ina"' in t, "Gerätestatus: Strom geschätzt + INA219-Formular")
        b.post("/geraete/ina", {"kamera": "kamera-1", "sda": "4", "scl": "5", "mohm": "100"})
        ok(FAKE["ina"]["sda"] == -1, "INA219: Kamera-Pins (4/5) werden abgelehnt")
        code, _, t = b.post("/geraete/ina", {"kamera": "kamera-1", "sda": "41", "scl": "42", "mohm": "100"})
        t = t.decode("utf-8", "replace")
        ok(FAKE["ina"] == {"sda": 41, "scl": 42} and "0x40" in t and "231 mA" in t, "INA219 an GPIO 41/42: gefunden und gemessen")
        b.post("/geraete/ina", {"kamera": "kamera-1", "sda": "-1", "scl": "-1", "mohm": "100"})
        ok(FAKE["ina"]["sda"] == -1, "INA219 ausschalten")
        b.post("/geraete/leeren", {"kamera": "kamera-1"})
        ok(FAKE["diag_fehler"] == [], "Fehlerliste der Kamera leeren")

        # Modus „Kamera fotografiert immer selbst“ (nur mit SD-Karte): FloraSpec holt nur ab
        FAKE["speicher"] = "sd"
        b.post("/k/kamera-1/puffer", {"aktion": "speichern", "puffer_an": "on", "kamera_immer": "on"})
        ok(warten(lambda: (FAKE["plan"] or {}).get("immer") == ["1"], 30), "Plan an die Kamera: immer selbst fotografieren")
        code, _, t = b.get("/k/kamera-1/einstellungen")
        t = t.decode("utf-8", "replace")
        ok("📷" in teil(t, 'data-bereich="puffer"', 6000) and 'name="kamera_immer" checked' in t,
           f"Immer-Modus als aktiv angezeigt (HTTP {code}, {len(t)} Zeichen)")
        raster_abwarten()
        vorher = len(zeilen())
        # eine Sekunde ohne eigenes FloraSpec-Foto wählen, sonst gilt das Kamerafoto zu Recht als doppelt
        belegt, jetzt = {z[:19] for z in zeilen()}, int(time.time())
        s_ = next(x for x in range(25, 90) if not any(time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(jetzt - x + d)) in belegt
                                                       for d in (-2, -1, 0, 1, 2)))
        puffer_foto(FAKE["boot"], fake_uptime() - s_, jetzt - s_, "p")
        b.post("/k/kamera-1/puffer", {"aktion": "speichern", "puffer_an": "on", "kamera_immer": "on"})
        ok(warten(lambda: not FAKE["puffer"] and len(zeilen()) == vorher + 1, 30), "Foto der Kamera automatisch abgeholt und gemessen")
        b.post("/k/kamera-1/puffer", {"aktion": "speichern", "puffer_an": "on"})
        ok(warten(lambda: (FAKE["plan"] or {}).get("immer") == ["0"], 30), "Immer-Modus aus: FloraSpec fotografiert wieder selbst")

        # Bild-Effekt nur in der Anzeige: Kamera bekommt immer special_effect=0, die Seite einen CSS-Filter
        FAKE.setdefault("control", {})["special_effect"] = "5"           # als hätte eine alte Version ihn gesetzt
        abschicken(b, "/k/kamera-1/einstellungen", "/einstellungen", {"bild_effekt": "2"})
        b.post("/k/kamera-1/jetzt", {})
        ok(warten(lambda: FAKE["control"].get("special_effect") == "0", 30), "Effekt geht nie an die Kamera (special_effect=0)")
        t = b.get("/k/kamera-1/")[2].decode("utf-8", "replace")
        ok("filter:grayscale(1)" in t, "Effekt als Filter über den Fotos der Übersicht")
        abschicken(b, "/k/kamera-1/einstellungen", "/einstellungen", {"bild_effekt": "0"})
        ok("<main>" in (t := b.get("/k/kamera-1/")[2].decode("utf-8", "replace")) and "filter:" not in teil(t, "<main>", 300),
           "ohne Effekt kein Filter")

        # Ausreißer: Blattfläche springt → Kontrollfoto nach (im Test) 4 s → sieht aus wie vorher → nicht gewertet
        ausr = daten / "daten" / "kameras" / "kamera-1" / "ausreisser.json"
        normal = FAKE["bild"]
        FAKE["bild"] = testbild_hand()
        b.post("/k/kamera-1/jetzt", {})
        ok(warten(lambda: ausr.exists() and json.loads(ausr.read_text(encoding="utf-8")).get("offen", {}).get("flaeche"), 30),
           "Sprung der Blattfläche: Verdacht, Kontrollfoto geplant")
        FAKE["bild"] = normal
        ok(warten(lambda: json.loads(ausr.read_text(encoding="utf-8"))["liste"], 40), "Kontrollfoto: Ausreißer vermerkt")
        a_ = json.loads(ausr.read_text(encoding="utf-8"))["liste"][-1]
        aus_ = json.loads((daten / "daten" / "kameras" / "kamera-1" / "ausgeschlossen.json").read_text(encoding="utf-8"))["zeiten"]
        ok(a_["zeit"] in aus_ and a_["wert"] > a_["vorher"], f"Ausreißer wird nicht gewertet ({a_})")
        t = b.get("/k/kamera-1/")[2].decode("utf-8", "replace")
        ok("🧐" in t and a_["zeit"][11:16] in t, "Übersicht zeigt den Ausreißer mit Uhrzeit")
        ok(not any(w.get("art") == "sprung" for w in json.loads((daten / "daten" / "kameras" / "kamera-1" / "warnungen.json")
                                                                  .read_text(encoding="utf-8")).get("liste", [])
                   if w.get("foto_zeit") == a_["zeit"]), "kein Sprung-Alarm für den Ausreißer")

        # Kamera bewegt: Bild verschoben → Verdacht → Kontrollfoto auch verschoben → neue Position, kein Sprung-Alarm
        kj = lambda: json.loads((daten / "daten" / "kameras" / "kamera-1" / "kamera.json").read_text(encoding="utf-8"))
        warn1 = lambda: json.loads((daten / "daten" / "kameras" / "kamera-1" / "warnungen.json").read_text(encoding="utf-8"))["liste"]
        b.post("/k/kamera-1/jetzt", {})                 # frisches unauffälliges Foto als Referenz
        time.sleep(3)
        vorher_pos = len(kj().get("positionen", []))
        FAKE["bild"] = testbild_verschoben()
        b.post("/k/kamera-1/jetzt", {})
        ok(warten(lambda: len(kj().get("positionen", [])) == vorher_pos + 1, 60), "verschobene Kamera: neue Position nach dem Kontrollfoto")
        # FloraSpec speichert erst die Position, dann die Referenz, dann die Warnung – also kurz auf alles warten
        ok(warten(lambda: kj()["positionen"][-1].get("automatisch") == "bewegung"
                  and any(w["art"] == "kamera_bewegt" for w in warn1()), 30)
           and not any(w["art"] == "sprung" and w.get("offen") for w in warn1()),
           f"Hinweis „Kamera bewegt?“, kein Sprung-Alarm ({[(w['art'], w.get('offen')) for w in warn1()][-4:]})")
        FAKE["bild"] = normal
        b.post("/k/kamera-1/jetzt", {})
        ok(warten(lambda: len(kj().get("positionen", [])) == vorher_pos + 2, 60), "zurückgeschoben: wieder neue Position")
        for w in warn1():
            if w["art"] == "kamera_bewegt" and w.get("offen"):
                b.post("/k/kamera-1/warnung/ok", {"id": str(w["id"])})

        # Beschneiden: Start → Fotos vorher + Pause → Blätter ab → Fertig → Fotos nachher, Vergleich, Tagebuch, kein Alarm
        pause1 = daten / "daten" / "kameras" / "kamera-1" / "pause.json"
        ausr_offen = lambda: json.loads(ausr.read_text(encoding="utf-8")).get("offen", {}).get("flaeche")
        tb1 = lambda: json.loads((daten / "daten" / "kameras" / "kamera-1" / "tagebuch.json").read_text(encoding="utf-8"))["eintraege"]
        sprung_offen = lambda: [w for w in warn1() if w["art"] == "sprung" and w.get("offen")]
        b.post("/k/kamera-1/jetzt", {})
        time.sleep(3)
        t = b.get("/k/kamera-1/beschneiden")[2].decode("utf-8", "replace")
        ok("/beschneiden/start" in t and "nachtragen" in t, "Seite Beschneiden mit Start und Nachtragen")
        ok("/beschneiden" in b.get("/k/kamera-1/")[2].decode("utf-8", "replace"), "Knopf Beschneiden in der Übersicht")
        n_vor = len(zeilen())
        b.post("/k/kamera-1/beschneiden/start", {})
        ok(pause1.exists() and json.loads(pause1.read_text()).get("beschnitt") and len(zeilen()) >= n_vor + 3,
           "Beschneiden gestartet: Fotos von vorher, Aufnahme pausiert")
        t = b.get("/k/kamera-1/")[2].decode("utf-8", "replace")
        ok("/beschneiden/fertig" in t and "/ausrichten" not in teil(t, "/beschneiden/fertig", 600),
           "Hinweis oben: Fertig – geschnitten (ohne Pflanzen markieren)")
        FAKE["bild"] = testbild_beschnitten(1)
        b.post("/k/kamera-1/beschneiden/fertig", {"notiz": "Testschnitt"})
        ok(not pause1.exists(), "Fertig: Pause beendet")
        bs = kj().get("beschnitte", [])
        p_ = (bs[-1] if bs else {}).get("pruefung", {})
        ok(p_.get("stufe") == "ok" and p_.get("rueckgang", 0) > 25 and p_.get("entfernt", 0) > 1 and not p_.get("bewegt"),
           f"Vergleich: Blätter wirklich entfernt ({p_})")
        e_ = next((e for e in tb1() if e.get("beschnitt") == bs[-1]["id"]), None) if bs else None
        ok(e_ and e_["art"] == "pflege" and e_["fotos"] and "Testschnitt" in e_["text"], "Tagebuch: Pflege-Eintrag mit Vergleichsbild")
        ok(not ausr_offen() and not sprung_offen(), "kein Sprung-Verdacht, kein Alarm nach dem Beschneiden")
        b.post("/k/kamera-1/jetzt", {})
        time.sleep(3)
        ok(not ausr_offen() and not sprung_offen(), "nächstes Foto nach dem Beschneiden: kein Sprung")
        t = b.get("/k/kamera-1/beschneiden")[2].decode("utf-8", "replace")
        ok("Testschnitt" in t and "tagebuch.jpg" in t, "Liste der Beschnitte mit Ergebnis und Bild")
        ok("✂️" in teil(b.get("/k/kamera-1/")[2].decode("utf-8", "replace"), "<svg", 200000), "Diagramm/Tage zeigen ✂️")
        # Kamera beim Schneiden verrutscht → Warnstufe „kamera“
        b.post("/k/kamera-1/beschneiden/start", {})
        FAKE["bild"] = testbild_beschnitten(1, 80, 40)
        b.post("/k/kamera-1/beschneiden/fertig", {})
        p_ = kj()["beschnitte"][-1].get("pruefung", {})
        ok(p_.get("stufe") == "kamera" and p_.get("bewegt"), f"verrutschte Kamera wird erkannt ({p_})")
        b.post("/k/kamera-1/beschneiden/loeschen", {"id": kj()["beschnitte"][-1]["id"]})
        ok(len(kj()["beschnitte"]) == 1, "Beschnitt gelöscht")
        # Abbrechen trägt nichts ein
        b.post("/k/kamera-1/beschneiden/start", {})
        b.post("/k/kamera-1/beschneiden/abbrechen", {})
        ok(not pause1.exists() and len(kj()["beschnitte"]) == 1, "Abbrechen: nichts eingetragen, Aufnahme läuft")
        FAKE["bild"] = testbild_beschnitten(1)
        b.post("/k/kamera-1/jetzt", {})
        time.sleep(8)                                        # verschoben → zurück: Bewegungs-Kontrolle abklingen lassen
        # Ohne Knopf geschnitten: Sprung-Alarm → nachtragen (Zeitraum aus der Warnung) → Alarm erledigt
        for w in warn1():
            if w.get("offen") and w["art"] in ("kamera_bewegt", "sprung"):
                b.post("/k/kamera-1/warnung/ok", {"id": str(w["id"])})
        FAKE["bild"] = testbild_beschnitten(2)
        b.post("/k/kamera-1/jetzt", {})
        ok(warten(lambda: sprung_offen(), 40), "ohne Knopf geschnitten: Sprung-Alarm")
        t = b.get("/k/kamera-1/beschneiden")[2].decode("utf-8", "replace")
        w_ = sprung_offen()[-1]
        ok('name="ende" value="' in t and 'name="start" value="' in t, "Nachtragen: Zeitraum aus der Sprung-Warnung vorgeschlagen")
        code, _, t = abschicken(b, "/k/kamera-1/beschneiden", "/beschneiden/nachtragen", {"notiz": "nachgetragen-test"})
        bs = kj()["beschnitte"]
        ok(len(bs) == 2 and bs[-1].get("nachgetragen") and bs[-1].get("pruefung", {}).get("stufe") == "ok"
           and bs[-1]["pruefung"].get("entfernt", 0) > 1,
           f"Beschnitt nachgetragen und verglichen ({bs[-1].get('pruefung')})")
        ok(not sprung_offen(), "Sprung-Warnung durch das Nachtragen erledigt")
        code, _, t = b.post("/k/kamera-1/beschneiden/nachtragen", {"start": "2001-01-01T10:00", "ende": "2001-01-01T11:00"})
        ok('<p class="minus"><b>' in t.decode("utf-8", "replace") and len(kj()["beschnitte"]) == 2, "Nachtragen vor dem Grow abgelehnt")
        FAKE["bild"] = normal
        b.post("/k/kamera-1/jetzt", {})
        time.sleep(8)
        for w in warn1():
            if w.get("offen") and w["art"] in ("kamera_bewegt", "sprung"):
                b.post("/k/kamera-1/warnung/ok", {"id": str(w["id"])})

        # Substrat feucht/trocken: Bereich unter „Tracker einrichten“ markieren, einmessen (dunkle Erde = feucht, helle = trocken)
        t = b.get("/k/kamera-1/substrat")[2].decode("utf-8", "replace")
        ok("tracker_einrichten" in t and 'value="nass"' not in t, "Seite Substrat: nicht eingerichtet → Hinweis auf „Tracker einrichten“")
        b.get("/k/kamera-1/tracker.jpg?neu=1&t=2")
        code, _, t = abschicken(b, "/k/kamera-1/tracker_einrichten", "/tracker_einrichten",
                                {"aktion": "speichern", "substrat_rechteck": "0.05,0.05,0.3,0.3", "substrat_an": "on"})
        sub = lambda: json.loads((daten / "daten" / "kameras" / "kamera-1" / "substrat.json").read_text(encoding="utf-8"))
        ok(lade_kamera("kamera-1")["substrat_rechteck"] == [0.05, 0.05, 0.3, 0.3] and lade_kamera("kamera-1")["substrat_an"] is True and sub(),
           "Erdbereich gespeichert, erster Wert vom Einrichtungsfoto")
        ok(lade_kamera("kamera-1").get("anzeige_an") is True, "Hygrometer bleibt dabei eingerichtet")
        abschicken(b, "/k/kamera-1/tracker_einrichten", "/tracker_einrichten",
                   {"aktion": "speichern", "substrat_rechteck": "0.9,0.9,0.91,0.91", "substrat_an": "on"})
        ok(lade_kamera("kamera-1")["substrat_rechteck"] == [0.05, 0.05, 0.3, 0.3], "zu kleiner Erdbereich abgelehnt")
        b.post("/k/kamera-1/substrat", {"aktion": "nass"})
        k1 = lade_kamera("kamera-1")
        ok(len(k1["substrat_nass"]) == 1, "„ist gerade feucht“ gemerkt")
        from PIL import Image as _I
        hell = _I.open(io.BytesIO(normal)).convert("RGB")
        hell.paste((175, 140, 110), (0, 0, 600, 450))           # Erde oben links trocken (heller), ein paar helle Krümel bleiben
        for x_ in range(20, 580, 40):
            hell.paste((235, 235, 230), (x_, 200, x_ + 6, 206))
        pu = io.BytesIO(); hell.save(pu, "JPEG", quality=90)
        FAKE["bild"] = pu.getvalue()
        n_ = len(sub())
        b.post("/k/kamera-1/jetzt", {})
        ok(warten(lambda: len(sub()) > n_, 30), "Substratwert mit dem nächsten Foto")
        b.post("/k/kamera-1/substrat", {"aktion": "trocken"})
        k1 = lade_kamera("kamera-1")
        ok(len(k1["substrat_trocken"]) == 1 and k1["substrat_trocken"][0] != k1["substrat_nass"][0], f"„ist gerade trocken“ gemerkt ({k1['substrat_nass']} / {k1['substrat_trocken']})")
        t = b.get("/k/kamera-1/")[2].decode("utf-8", "replace")
        ok("🟫" in t, "Kachel Substrat in der Übersicht")
        FAKE["bild"] = normal
        b.post("/k/kamera-1/jetzt", {})
        time.sleep(8)                                        # Bewegungs-/Ausreißer-Kontrolle des veränderten Bildes abklingen lassen

        # WLAN der Kameras: Netze suchen (JSON, je nach Rechner auch leer/Fehler) und Schlüssel sichtbar schalten
        code, _, t = b.get("/wlan/netze.json")
        d = json.loads(t)
        ok(code == 200 and isinstance(d.get("netze"), list), f"WLAN-Suche antwortet ({len(d.get('netze', []))} Netze)")
        t = b.get("/system")[2].decode("utf-8", "replace")
        ok('class="wlan-suchen"' in t and 'class="wlan-zeigen"' in t and "wlan-warn" in t, "WLAN-Karte: Suchen und Schlüssel anzeigen")

        # Kameras zuordnen (Tausch, neue Freecam, Kamera holen) und Plätze löschen
        url_von = lambda i: (lade_kamera(i) or {}).get("kamera_url")
        code, url, text = abschicken(b, "/einrichten", "/einrichten",
                                     {"kamera_url": f"http://localhost:{kamport}", "name": "Neue Kamera",
                                      "licht_an": "00:00", "licht_stunden": "24"})
        ok(code == 200 and "/k/kamera-3/ausrichten" in url, f"dritte Kamera angelegt (→ {url})")
        code, _, t = b.get("/kamera_verwalten?kamera=kamera-3")
        t = t.decode("utf-8", "replace")
        ok(code == 200 and 'value="kamera-2"' in t and 'value="frei_neu"' in t and 'action="/kamera_loeschen"' in t,
           "Seite „Kamera verwalten“ mit Zielen und Löschen")
        code, _, t = b.post("/kamera_zuordnen", {"quelle": "kamera-3", "ziel": "kamera-2", "login_passwort": "falsch"})
        ok(url_von("kamera-2") == f"http://127.0.0.1:{kamport}", "Zuordnen mit falschem Passwort abgelehnt")
        code, url, t = b.post("/kamera_zuordnen", {"quelle": "kamera-3", "ziel": "kamera-2", "login_passwort": pw})
        ok(url_von("kamera-2") == f"http://localhost:{kamport}" and url_von("kamera-3") == f"http://127.0.0.1:{kamport}",
           "Zuordnen an einen Grow tauscht die Kameras")
        pause2 = daten / "daten" / "kameras" / "kamera-2" / "pause.json"
        ok("/k/kamera-2/umhaengen" in url and pause2.exists() and json.loads(pause2.read_text()).get("eingebunden"),
           f"laufender Grow pausiert bis zum Ausrichten (→ {url})")
        b.post("/k/kamera-2/umhaengen/abbrechen", {})
        code, url, t = b.post("/kamera_zuordnen", {"quelle": "kamera-3", "ziel": "frei_neu", "name": "Testfrei",
                                                   "login_passwort": pw})
        k4 = lade_kamera("kamera-4") or {}
        ok(k4.get("modus") == "frei" and k4.get("name") == "Testfrei" and k4.get("kamera_url") == f"http://127.0.0.1:{kamport}"
           and url_von("kamera-3") == "", "Kamera als neue Freecam: neuer Platz, alter Platz ohne Kamera")
        t = b.get("/k/kamera-3/")[2].decode("utf-8", "replace")
        ok("/kamera_verwalten?kamera=kamera-3" in t and "/k/kamera-3/kamera_verwalten" not in t, "Platz ohne Kamera: Hinweis „Kamera hierher holen“")
        t = b.get("/k/kamera-3/einstellungen")[2].decode("utf-8", "replace")
        code, _, t = abschicken(b, "/k/kamera-3/einstellungen", "/einstellungen")
        ok(code == 200 and url_von("kamera-3") == "", "Einstellungen eines Platzes ohne Kamera speicherbar")
        b.post("/kamera_zuordnen", {"quelle": "kamera-4", "ziel": "kamera-3", "login_passwort": pw})
        ok(url_von("kamera-3") == f"http://127.0.0.1:{kamport}" and url_von("kamera-4") == "", "Kamera zurück geholt")
        t = b.get("/kamera_verwalten?kamera=kamera-3")[2].decode("utf-8", "replace")
        ok('value="zusatz:kamera-1"' in t and 'value="zusatz:kamera-2"' in t, "Ziel „zusätzlich an Grow“ angeboten")
        code, url, t = b.post("/kamera_zuordnen", {"quelle": "kamera-3", "ziel": "zusatz:kamera-1", "login_passwort": pw})
        k3 = lade_kamera("kamera-3") or {}
        ok(k3.get("modus") == "frei" and k3.get("zusatz_zu") == "kamera-1" and url_von("kamera-3") == f"http://127.0.0.1:{kamport}",
           "frische Kamera wird Zusatzkamera am Grow (behält ihre Kamera)")
        t = b.get("/k/kamera-1/")[2].decode("utf-8", "replace")
        ok('href="/k/kamera-3/"' in t and "/k/kamera-1/k/" not in t, "Übersicht des Grows zeigt die Zusatzkamera")
        t = b.get("/k/kamera-3/einstellungen")[2].decode("utf-8", "replace")
        ok('<option value="kamera-1" selected>' in t, "Freecam-Einstellungen: Zugehörigkeit wählbar")
        code, _, t = abschicken(b, "/k/kamera-3/einstellungen", "/einstellungen", {"zusatz_zu": ""})
        ok((lade_kamera("kamera-3") or {}).get("zusatz_zu") == "", "Zusatzkamera wieder eigenständig")
        abschicken(b, "/k/kamera-3/einstellungen", "/einstellungen", {"zusatz_zu": "kamera-1"})
        ok((lade_kamera("kamera-3") or {}).get("zusatz_zu") == "kamera-1", "Zusatzkamera per Einstellung zugeordnet")
        # Grow ganz ohne Kamera (Multigrow: Tagebuch, Klima, Kalender je Raum/Beet)
        code, url, t = abschicken(b, "/einrichten", "/einrichten", {"name": "Beet ohne Kamera", "ohne_kamera": "on",
                                                                     "licht_an": "06:00", "licht_stunden": "12"})
        k5 = lade_kamera("kamera-5") or {}
        ok(code == 200 and url.endswith("/k/kamera-5/") and k5.get("kamera_url") == "" and k5.get("grow_laeuft"),
           f"Grow ohne Kamera angelegt und gestartet (→ {url})")
        ok(any(x in t for x in ("läuft ohne Kamera", "runs without a camera")) and b.get("/k/kamera-5/tagebuch")[0] == 200
           and b.get("/k/kamera-5/klima")[0] == 200, "Grow ohne Kamera: Übersicht, Tagebuch, Klima")
        # „Alles auf Standard“: Feineinstellung abweichen lassen, zurücksetzen (vorher Sicherung)
        abschicken(b, "/k/kamera-1/einstellungen", "/einstellungen", {"archiv_uhrzeit": "11:30"})
        t = b.get("/k/kamera-1/einstellungen")[2].decode("utf-8", "replace")
        ok((lade_kamera("kamera-1") or {}).get("archiv_uhrzeit") == "11:30" and 'id="standard"' in t
           and 'action="/k/kamera-1/standard"' in t, "Feineinstellungen: Abweichung erkannt, Knopf „Alles auf Standard“")
        vorher = len(list((daten / "sicherungen").glob("floraspec-sicherung-*.zip")))
        code, url, t = b.post("/k/kamera-1/standard", {})
        ok(code == 200 and (lade_kamera("kamera-1") or {}).get("archiv_uhrzeit") == "12:00"
           and len(list((daten / "sicherungen").glob("floraspec-sicherung-*.zip"))) == vorher + 1,
           "Alles auf Standard: zurückgesetzt, vorher Sicherung angelegt")
        # Einfache Ansicht: Einrichtungs-Assistent (4 Fragen) am Grow ohne Kamera
        b.post("/k/kamera-5/abschliessen", {"name": "Beet 1"})
        b.post("/konto/ansicht", {"ansicht": "einfach", "weiter": "/"})
        t = b.get("/k/kamera-5/einrichten")[2].decode("utf-8", "replace")
        ok('name="pflanze"' in t and 'list="ew-pflanzen"' in t and 'name="ort"' in t and 'name="start"' in t
           and 'name="warnung"' in t and 'name="licht_stunden"' not in t, "Einfache Ansicht: Assistent mit 4 Fragen")
        code, url, t = b.post("/k/kamera-5/einrichten", {"pflanze": "Tomate", "ort": "draussen", "warnung": "ntfy",
                                                          "ntfy": "http://unsicher.example/x"})
        ok(code == 200 and not (lade_kamera("kamera-5") or {}).get("grow_laeuft") and b"ntfy" in t,
           "Assistent: ntfy nur mit https")
        start = (datetime.now() - timedelta(days=20)).date().isoformat()
        code, url, t = b.post("/k/kamera-5/einrichten", {"pflanze": "Tomate", "ort": "draussen", "start": start,
                                                          "warnung": "ntfy", "ntfy": "https://ntfy.invalid/fs-systemtest"})
        k5 = lade_kamera("kamera-5") or {}
        roh = (daten / "config.json").read_text(encoding="utf-8")
        ok(code == 200 and k5.get("grow_laeuft") and k5.get("standort") == "aussen" and k5.get("licht_art") == "tageslicht"
           and k5.get("klima_vergleich") is False and k5.get("grow_beginn") == start and k5.get("phase") == "jungpflanze"
           and (k5.get("pflanzen") or [{}])[0].get("art") == "Tomate" and "fs-systemtest" not in roh,
           "Assistent: Grow läuft (draußen, Startdatum, Phase passend, ntfy verschlüsselt beim Konto)")
        # Workspaces im Browser: Liste, ohne Kamera anlegen, Durchgang, Grenzen, löschen
        b.post("/konto/ansicht", {"ansicht": "erweitert", "weiter": "/"})
        code, url, t = b.post("/workspaces/neu", {"name": "Testbeet <b>", "art": "beet", "standort": "aussen"})
        wurl = re.search(r"/w/ws-\d+/", url)
        ok(code == 200 and wurl and "Testbeet &lt;b&gt;" in t.decode("utf-8", "replace"), "Workspace ohne Kamera angelegt, Name maskiert")
        wurl = wurl.group(0) if wurl else "/w/ws-0/"
        t = b.post(wurl + "durchgang/start", {"name": "Sommer", "pflanzen": "Salat, Kopfsalat\nRadi"})[2].decode("utf-8", "replace")
        ok("Sommer" in t and "Salat" in t and "Radi" in t, "Workspace: Durchgang ohne Kamera gestartet")
        b.post(wurl + "loeschen", {})
        ok(b.get(wurl)[0] == 200, "Workspace mit laufendem Durchgang lässt sich nicht löschen")
        b.post(wurl + "durchgang/ende", {"name": "Sommer 1"})
        t = b.get(wurl)[2].decode("utf-8", "replace")
        ok("Sommer 1" in t and "durchgang/start" in t, "Workspace: Durchgang abgeschlossen und im Archiv")
        ok(wurl in b.get("/workspaces")[2].decode("utf-8", "replace"), "Workspace in der Liste")
        b.post(wurl + "loeschen", {})
        ok(b.get(wurl)[0] == 404 and b.get("/w/ws-99/")[0] == 404 and b.get("/w/../system")[0] in (303, 400, 403, 404)
           and b.post("/w/ws-99/speichern", {"name": "x"})[0] == 404, "Workspace gelöscht; unbekannte Adressen → 404")
        ok(all(b.get(f"/w/{(lade_kamera(k) or {}).get('workspace')}/")[0] == 200 for k in ("kamera-1", "kamera-5")), "Workspace-Seiten der Kameras")
        b.post("/konto/ansicht", {"ansicht": "einfach", "weiter": "/"})
        t = b.get("/k/kamera-5/")[2].decode("utf-8", "replace")
        ok('class="karte ek"' in t and ("Tag 21" in t or "Day 21" in t), "Einfache Übersicht: Pflanzenkarte, Tag ab Startdatum")
        ok(any(k.get("ntfy") for k in json.loads((daten / "config.json").read_text(encoding="utf-8"))["konten"]),
           "ntfy beim Konto eingetragen")
        b.post("/konto/ntfy", {"ntfy": ""})
        ok(not any(k.get("ntfy") for k in json.loads((daten / "config.json").read_text(encoding="utf-8"))["konten"]),
           "ntfy wieder aus")
        b.post("/konto/ansicht", {"ansicht": "erweitert", "weiter": "/"})
        b.post("/kamera_loeschen", {"kamera": "kamera-5", "login_passwort": pw, "grow_verwerfen": "1"})
        ok(not lade_kamera("kamera-5"), "Grow ohne Kamera gelöscht")
        code, url, t = b.post("/kamera_loeschen", {"kamera": "kamera-4", "login_passwort": "falsch"})
        ok(lade_kamera("kamera-4"), "Löschen mit falschem Passwort abgelehnt")
        code, url, t = b.post("/kamera_loeschen", {"kamera": "kamera-4", "login_passwort": pw})
        sich = list((daten / "sicherungen").glob("geloeschte-kamera-*"))
        ok(not lade_kamera("kamera-4") and not (daten / "daten" / "kameras" / "kamera-4").exists() and sich
           and "kamera_passwort" not in (sich[0] / "eintrag.json").read_text(encoding="utf-8")
           and b.get("/k/kamera-4/")[0] == 404, "Platz gelöscht, Daten in der Sicherung (ohne Geheimnisse)")
        b.post("/kamera_loeschen", {"kamera": "kamera-2", "login_passwort": pw})
        ok(lade_kamera("kamera-2"), "Platz mit laufendem Grow nur mit Bestätigung löschbar")
        code_, _, t_ = b.get("/display")
        t_ = t_.decode("utf-8", "replace")
        ok(code_ == 200 and "display-" in t_ and "display7b-" in t_ and "ESP32-S3-Touch-LCD-7B" in t_,
           "Display-Seite lädt, Firmware für CYD und 7\"-Display mitgeliefert")
        # Steckdosen: Tuya-Attrappe von Hand eintragen, schalten, Zeitplan, fremd umgeschaltet, Automatik, entfernen
        st_cfg = lambda: json.loads((daten / "config.json").read_text(encoding="utf-8")).get("steckdosen") or []
        st_seite = lambda: b.get("/steckdosen")[2].decode("utf-8", "replace")
        b.post("/steckdosen/neu", {"typ": "tuya", "name": "Testlampe", "adresse": "127.0.0.1",
                                   "tuya_id": "bf0000test0000000001", "schluessel": "0123456789abcdef"})
        sd = st_cfg()
        ok(len(sd) == 1 and sd[0]["version"] == "3.5" and sd[0]["schluessel"].startswith("enc1:")
           and "0123456789abcdef" not in (daten / "config.json").read_text(encoding="utf-8"),
           "Steckdose eingetragen: Protokoll 3.5 erkannt, Local Key verschlüsselt gespeichert")
        ok(warten(lambda: "Testlampe" in st_seite() and any(x in st_seite() for x in ("○ aus", "○ off")), 15)
           and steckdose.dps["1"] is False, "Steckdosen-Seite zeigt den Zustand, von Hand ohne Knopfdruck bleibt sie aus")
        sid_ = sd[0]["id"] if sd else "s1"
        b.post("/steckdosen/schalten", {"id": sid_, "an": "1"})
        ok(steckdose.dps["1"] is True and warten(lambda: any(x in st_seite() for x in ("120,0 W", "120.0 W")), 10),
           "Einschalten per Knopf, Strommessung 120 W sichtbar")
        jetzt_ = datetime.now()
        fenster_ = [(jetzt_ + timedelta(hours=2)).strftime("%H:%M"), (jetzt_ + timedelta(hours=3)).strftime("%H:%M")]
        einst_ = {"id": sid_, "name": "Testlampe", "aufgabe": "licht", "kamera": "", "modus": "zeit",
                  "zeit_an": [fenster_[0]], "zeit_aus": [fenster_[1]], "iv_an": "15", "iv_aus": "45",
                  "kl_groesse": "temp", "kl_richtung": "ueber", "kl_schwelle": "28", "kl_abstand": "1",
                  "kl_tageszeit": "immer", "kl_ausfall": "aus", "min_schalt_min": "2", "max_an_min": "0",
                  "licht_min_w": "0", "adresse": "127.0.0.1"}
        b.post("/steckdosen/speichern", einst_)
        ok(warten(lambda: steckdose.dps["1"] is False, 15), "Zeitplan (Fenster in 2 Stunden): Steckdose geht aus")
        steckdose.schalter(True)                                 # jemand drückt den Knopf an der Steckdose
        time.sleep(7)
        ok(steckdose.dps["1"] is True and any(x in st_seite() for x in ("am Knopf umgeschaltet", "with the button")),
           "Am Knopf eingeschaltet: FloraSpec lässt sie an und zeigt den Hinweis")
        b.post("/steckdosen/automatik", {"id": sid_})
        ok(warten(lambda: steckdose.dps["1"] is False, 10), "„Wieder automatisch“: Zeitplan gilt wieder")
        b.post("/steckdosen/schalten", {"id": sid_, "an": "1", "minuten": "15"})
        ok(steckdose.dps["1"] is True and any(x in st_seite() for x in ("Von Hand an bis", "Manually on until")),
           "Übersteuern für 15 Minuten")
        geraete_ = lambda: b.get("/geraete")[2].decode("utf-8", "replace")
        ok(warten(lambda: (lambda t: f'data-geraet="st-{sid_}"' in t and "Testlampe" in t
                           and any(x in t for x in ("120,0 W", "120.0 W")) and any(x in t for x in ("Zustand", "State")))(geraete_()), 15),
           "Gerätestatus: Reiter für die Steckdose mit Zustand und Strom")
        code_, _, t_ = b.post("/steckdosen/speichern", dict(einst_, modus="klima"))
        ok(any(x in t_.decode("utf-8", "replace") for x in ("muss eine Kamera", "need a camera")),
           "Klima-Regel ohne Kamera abgelehnt")
        ok(b.get("/steckdosen/smartlife.json")[2] == b'{"laeuft": false}', "Smart-Life-Status (ohne Anmeldung)")
        code_, _, t_ = b.post("/steckdosen/smartlife/start", {"user_code": "x y"})
        ok(any(x in t_.decode("utf-8", "replace") for x in ("Buchstaben und Ziffern", "letters and digits")),
           "Smart Life: ungültiger User Code abgelehnt")
        b.post("/steckdosen/loeschen", {"id": sid_})
        ok(not st_cfg(), "Steckdose entfernt")
        # Smarthome: ab Werk alles aus, Schlüssel für Kurzbefehle, Schnittstelle nur mit Schlüssel
        sh_ = b.get("/smarthome")
        sh_t = sh_[2].decode("utf-8", "replace")
        ok(sh_[0] == 200 and 'action="/smarthome/mqtt"' in sh_t and 'action="/smarthome/homekit"' in sh_t
           and 'name="an" checked' not in sh_t, "Smarthome-Seite: Home Assistant und Apple Home ab Werk aus")
        code_, _, t_ = b.post("/smarthome/mqtt", {"an": "on", "host": ""})
        ok(any(x in t_.decode("utf-8", "replace") for x in ("Adresse des MQTT-Brokers eintragen", "enter the MQTT broker")),
           "Home Assistant ohne Broker-Adresse abgelehnt")
        code_, _, t_ = b.post("/smarthome/schluessel/neu", {"name": "Test-iPhone"})
        m_ = re.search(r"<code[^>]*>([0-9a-f]{48})</code>", t_.decode("utf-8", "replace"))
        ok(code_ == 200 and m_, "Schlüssel für Kurzbefehle angelegt und einmal angezeigt")
        sh_tok = m_.group(1) if m_ else "x"

        def sh_api(pfad, tok, daten=None):
            r_ = urllib.request.Request(b.basis + pfad, daten, headers={"Authorization": "Bearer " + tok})
            return b._auf(r_)
        code_, _, t_ = sh_api("/api/smarthome/frage?text=" + urllib.parse.quote("Wie warm ist es?"), sh_tok)
        ok(code_ == 200 and t_, f"Siri-Frage mit Schlüssel beantwortet: {t_.decode('utf-8', 'replace')[:80]}")
        ok(sh_api("/api/smarthome/frage?text=x", "0" * 48)[0] == 401, "Siri-Frage mit falschem Schlüssel: 401")
        ok(b"Test-iPhone" not in b.get("/smarthome")[2] or sh_tok not in b.get("/smarthome")[2].decode(), "Schlüssel steht danach nicht mehr auf der Seite")
        code_, _, t_ = sh_api("/api/smarthome/geraete", sh_tok)
        sh_liste = json.loads(t_ or b"{}").get("geraete") if code_ == 200 else None
        print("     Smarthome-Geräte:", [(g["id"], g["art"], g["name"]) for g in sh_liste or []])
        ok(isinstance(sh_liste, list) and any(g["art"] == "klima" for g in sh_liste) and any(g["art"] == "boden" for g in sh_liste),
           "Geräteliste als JSON mit Schlüssel (Klima und Boden der Testkamera)")
        ok(sh_api("/api/smarthome/schalten", sh_tok, b"id=st-s1&an=1")[0] == 403, "Schlüssel ohne Schaltrecht darf nicht schalten")
        sh_id = json.loads((daten / "daten" / "smarthome.json").read_text(encoding="utf-8"))["schluessel"][0]["id"]
        b.post("/smarthome/schluessel/loeschen", {"id": sh_id})
        ok(sh_api("/api/smarthome/frage?text=x", sh_tok)[0] == 401, "gelöschter Schlüssel gilt nicht mehr")
        # Kamera im WLAN einbinden (Einrichtungsmodus ab floraspec-10) – Attrappe mit FloraSpecs eigenem Zertifikat
        tls_ = daten / "daten" / "tls"
        fake_einrichtung(kwport, str(tls_ / "zertifikat.pem"), str(tls_ / "schluessel.pem"))
        pem_ = (tls_ / "zertifikat.pem").read_text(encoding="utf-8")
        fp_ = hashlib.sha256(ssl.PEM_cert_to_DER_cert(pem_[:pem_.index("-----END CERTIFICATE-----") + 25])).hexdigest()
        ok(b.get("/usb/wlan_geraete")[0] == 200, "WLAN-Kameraliste (mDNS-Suche) lädt")
        usb_ = lambda: b.get("/usb")[2].decode("utf-8", "replace")
        einbinden_ = {"ziel": "neu", "verwendung": "frei", "platz": "WLAN-Test", "name": "floraspec-wlan1", "leds_aus": "on",
                      "login_passwort": pw}
        KW.update(anfrage=("fremd", b"x" * 32, b"\0"), druecken=False)       # eine fremde Anfrage wartet schon
        b.post("/usb/wlan_waehlen", {"ip": f"127.0.0.1:{kwport}"})
        t = usb_()
        ok("aa:bb:cc:dd:ee:ff" in t and "/usb/wlan_einbinden" in t, "WLAN-Kamera ausgewählt, Formular da")
        b.post("/usb/wlan_einbinden", einbinden_)
        ok(warten(lambda: "/usb/fertig" in usb_(), 30)
           and any(x in usb_() for x in ("wartet schon", "already waiting")), "WLAN-Einbinden: besetzte Kamera abgelehnt")
        KW.update(anfrage=None, druecken=True)
        b.post("/usb/wlan_waehlen", {"ip": f"127.0.0.1:{kwport}"})   # ohne „fertig“: altes Ergebnis darf nicht stören
        ok("/usb/wlan_einbinden" in usb_(), "WLAN-Kamera erneut ausgewählt: Formular statt altem Ergebnis")
        b.post("/usb/wlan_einbinden", einbinden_)
        ok(warten(lambda: any(x in usb_() for x in ("meldet sich verschlüsselt", "reports in encrypted", "is connected and")), 60),
           "WLAN-Einbinden: Tastendruck bestätigt, Kamera meldet sich")
        neu_ = [k_ for k_ in json.loads((daten / "config.json").read_text(encoding="utf-8"))["kameras"]
                if k_.get("kamera_url") == f"https://127.0.0.1:{kwport}"]
        ok(len(neu_) == 1 and neu_[0].get("kamera_zertifikat") == fp_ and neu_[0].get("name") == "WLAN-Test"
           and neu_[0].get("modus") == "frei" and len(neu_[0].get("kamera_passwort") or "") > 20,
           "WLAN-Einbinden: Platz mit gemerktem Fingerabdruck und neuem Passwort angelegt")
        b.post("/usb/fertig", {})
        if neu_:
            b.post("/kamera_loeschen", {"kamera": neu_[0]["id"], "login_passwort": pw})
        # Tracker: Freecam fotografiert eine Gelbtafel und zählt Tiere; Befall → Warnung (nur App), 30-Min.-Takt
        from PIL import ImageDraw as _D, Image as _I

        def tafel(n_tiere):
            t_ = _I.new("RGB", (1600, 1200), (90, 70, 50))
            d_ = _D.Draw(t_)
            d_.rectangle((300, 200, 1300, 800), fill=(235, 215, 25))
            for i_ in range(n_tiere):
                x_, y_ = 360 + (i_ % 12) * 75, 260 + (i_ // 12) * 70
                d_.ellipse((x_ - 5, y_ - 3, x_ + 5, y_ + 3), fill=(25, 20, 20))
            pu_ = io.BytesIO()
            t_.save(pu_, "JPEG", quality=92)
            return pu_.getvalue()
        abschicken(b, "/k/kamera-3/einstellungen", "/einstellungen", {"zusatz_zu": "", "tracker": "on"})
        ok((lade_kamera("kamera-3") or {}).get("tracker") is True, "Freecam als Trackercam eingestellt")
        t = b.get("/k/kamera-3/")[2].decode("utf-8", "replace")
        ok("Trackercam" in t or "Tracker camera" in t, "Trackercam heißt auch so")
        t = b.get("/k/kamera-3/einstellungen")[2].decode("utf-8", "replace")
        ok('action="/k/kamera-3/puffer"' in t, "Freecam: Einstellungen zum Kameraspeicher (Notfall / immer SD)")
        tr = lambda: json.loads((daten / "daten" / "kameras" / "kamera-3" / "tracker.json").read_text(encoding="utf-8"))
        alt_bild = FAKE["bild"]
        FAKE["bild"] = tafel(5)
        t = b.get("/k/kamera-3/tracker_einrichten?neu=1")[2].decode("utf-8", "replace")
        ok('name="gelbtafel_bereich"' in t, "Trackercam: Seite „Tracker einrichten“")
        code, _, t = abschicken(b, "/k/kamera-3/tracker_einrichten", "/tracker_einrichten",
                                {"aktion": "testen", "gelbtafel_bereich": "0.15,0.12,0.85,0.72", "tracker_schwelle": "3"})
        ok(("5 Tiere" in t or "5 insects" in t) and "stroke-dasharray" in t, "Gelbtafel testen: 5 Tiere, Tafel markiert")
        abschicken(b, "/k/kamera-3/tracker_einrichten", "/tracker_einrichten",
                   {"aktion": "speichern", "gelbtafel_bereich": "0.15,0.12,0.85,0.72", "gelbtafel_an": "on", "tracker_schwelle": "3"})
        ok(lade_kamera("kamera-3").get("gelbtafel_an") is True and lade_kamera("kamera-3")["gelbtafel_bereich"] == [0.15, 0.12, 0.85, 0.72],
           "Gelbtafel eingerichtet")
        # Das automatische Foto (festes Raster ab Mitternacht) soll beim Zählen der Fotos unten nicht dazwischenkommen
        rest_ = 300 - time.time() % 300
        if rest_ < 30:
            time.sleep(rest_ + 5)
        for f_ in Path(lade_kamera("kamera-3")["archiv_ordner"]).expanduser().glob("*/*.jpg"):
            f_.unlink()
        b.post("/k/kamera-3/jetzt", {})
        ok(tr()["liste"][-1].get("n") == 5 and tr()["basis"] == 5, f"Gelbtafel erkannt, 5 Tiere gezählt ({tr()['liste'][-1].get('n')})")
        time.sleep(1.1)
        b.post("/k/kamera-3/jetzt", {})
        s_ = tr()
        frei3 = Path(lade_kamera("kamera-3")["archiv_ordner"]).expanduser()
        ok(s_["liste"][-1]["n"] == 5 and len(list(frei3.glob("*/*.jpg"))) == 2,
           "unauffälliges Foto bleibt, solange es das neueste ist")
        time.sleep(1.1)
        FAKE["bild"] = tafel(11)
        b.post("/k/kamera-3/jetzt", {})
        s_ = tr()
        ok(s_.get("alarm") and s_["alarm"]["n"] == 11 and len(list(frei3.glob("*/*.jpg"))) == 2,
           "Befall erkannt, unauffälliges Foto davor gelöscht")
        w_ = json.loads((daten / "daten" / "kameras" / "kamera-3" / "warnungen.json").read_text(encoding="utf-8"))
        ok(any(x["art"] == "schaedlinge" and x["offen"] for x in w_["liste"]), "Befall-Warnung in der App")
        t = b.get("/k/kamera-3/")[2].decode("utf-8", "replace")
        ok('value="gesehen"' in t and "<rect" in t, "Tracker-Karte mit Knöpfen und markierten Tieren")
        b.post("/k/kamera-3/tracker", {"aktion": "gesehen"})
        s_ = tr()
        w_ = json.loads((daten / "daten" / "kameras" / "kamera-3" / "warnungen.json").read_text(encoding="utf-8"))
        ok(not s_.get("alarm") and s_["basis"] == 11 and not any(x["art"] == "schaedlinge" and x["offen"] for x in w_["liste"]),
           "„gesehen“: Alarm aus, ab jetzt zählen nur neue Tiere")
        FAKE["bild"] = alt_bild
        # Sensor-Karten stehen auch in den Freecam-Einstellungen – ihre Formulare dürfen nicht ins Leere (404) gehen
        code, _, t = b.post("/k/kamera-3/klima/sensornamen", {"klima_sensor_name": "Zelt Freecam", "klima_sensor_pflanze": "0",
                                                               "zurueck": "einstellungen"})
        ok(code == 200 and (lade_kamera("kamera-3") or {}).get("klima_sensor_name") == "Zelt Freecam",
           f"Freecam: Sensornamen aus den Einstellungen gespeichert ({code})")

        b.post("/kamera_loeschen", {"kamera": "kamera-3", "login_passwort": pw})
        ok(not lade_kamera("kamera-3") and "kamera-3" not in b.get("/system")[2].decode("utf-8", "replace"),
           "frische Kamera ohne Grow gelöscht")
        time.sleep(1)
        ok("KameraEntfernt" not in (daten / "systemtest-ausgabe.txt").read_text(encoding="utf-8", errors="replace"),
           "Fäden gelöschter Kameras enden still")

        # Kamera-Verbund: Server-Kamera sammelt Notfall-Fotos der anderen, FloraSpec holt sie ab und ordnet sie zu
        t = b.get("/system")[2].decode("utf-8", "replace")
        ok('action="/verbund"' in t and 'data-bereich="verbund"' in t, "System: Karte Kamera-Verbund")
        FAKE["speicher"] = "sd"
        b.post("/k/kamera-2/puffer", {"aktion": "abholen"})        # Speicherart (SD) bei FloraSpec bekannt machen
        b.post("/k/kamera-2/puffer", {"aktion": "speichern", "puffer_an": "on"})
        b.post("/verbund", {"server": "kamera-2"})
        roh = json.loads((daten / "config.json").read_text(encoding="utf-8"))
        ok(roh.get("verbund", {}).get("server") == "kamera-2" and roh["verbund"].get("schluessel")
           and len(roh["verbund"]["schluessel"]) != 32, "Server-Kamera gespeichert, Verbund-Schlüssel verschlüsselt")
        ok(warten(lambda: any(p_.get("vrol") == ["1"] and len(p_.get("vkey", [""])[0]) == 32 for p_ in FAKE.get("plaene", [])), 20),
           "Server-Kamera bekommt Rolle und Schlüssel im Plan")
        schl_ = next(p_["vkey"][0] for p_ in reversed(FAKE["plaene"]) if p_.get("vkey"))
        ok(schl_ not in (daten / "daten" / "aenderungen.jsonl").read_text(encoding="utf-8"),
           "Verbund-Schlüssel steht nicht im Änderungsprotokoll")
        host1 = urllib.parse.urlsplit(url_von("kamera-1")).hostname.split(".")[0]
        raster_abwarten()
        n1 = len(lese_csv(daten / "daten" / "kameras" / "kamera-1" / "messungen.csv"))
        start_ = lade_kamera("kamera-1").get("grow_start") or ""
        t_v = int(time.time()) - 20                           # nach dem Grow-Start und nicht gleichzeitig mit einem anderen Foto
        if start_:
            t_v = max(t_v, int(time.mktime(time.strptime(start_[:19], "%Y-%m-%dT%H:%M:%S"))) + 2)
        belegt = {int(time.mktime(time.strptime(m_["zeit"][:19], "%Y-%m-%dT%H:%M:%S")))
                  for m_ in lese_csv(daten / "daten" / "kameras" / "kamera-1" / "messungen.csv")}
        while any(abs(t_v - x_) < 3 for x_ in belegt):
            t_v += 1
        FAKE["verbund"][f"V00000001-{host1}.jpg"] = puffer_kopf(7, 100, t_v, "p") + FAKE["bild"][2:]
        FAKE["verbund"]["V00000002-unbekannt.jpg"] = puffer_kopf(7, 100, t_v, "p") + FAKE["bild"][2:]
        b.post("/k/kamera-2/puffer", {"aktion": "abholen"})
        m1 = lese_csv(daten / "daten" / "kameras" / "kamera-1" / "messungen.csv")
        ok(len(m1) == n1 + 1 and any(m_["zeit"] == time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(t_v)) for m_ in m1),
           f"Verbund-Foto der richtigen Kamera zugeordnet und ausgewertet ({n1} → {len(m1)})")
        ok(list(FAKE["verbund"]) == ["V00000002-unbekannt.jpg"], "abgeholtes Foto auf der Server-Kamera gelöscht, unbekanntes bleibt")

        # Selbstständiger Verbund (floraspec-11): Pläne auf der Server-Kamera, Abholen ohne Löschen, Warnungen, Handys
        csv1 = daten / "daten" / "kameras" / "kamera-1" / "messungen.csv"
        FAKE["v_plaene"].clear()
        FAKE["konten"] = {"rollen": [{"id": 1, "name": "Gäste", "rechte": ["fotos"]}],
                          "konten": [{"name": "Oma <b>x</b>", "rolle": 1, "geraete": [{"id": "abcd1234", "name": "Omas Handy", "seit": 0}]}],
                          "anfrage": {"geraet": "Testhandy", "konto": "Tester", "code": "4711", "alter_s": 3}, "chef_da": 1}
        b.post("/k/kamera-1/jetzt", {})     # Firmware-Stand (nach dem OTA-Test) frisch – davon hängt „selbstständig“ ab
        b.post("/verbund", {"aktion": "server", "server": "kamera-2", "selbst": "on"})
        ok(json.loads((daten / "config.json").read_text(encoding="utf-8"))["verbund"].get("selbst") is True,
           "selbstständiger Verbund gespeichert")
        ok(warten(lambda: any(p_.get("vsel") == ["1"] for p_ in FAKE.get("plaene", [])[-6:]), 20), "Kameras bekommen vsel=1 im Plan")
        ok(warten(lambda: any("vsel=1" in v_ and "immer=1" in v_ and "an=" in v_ for v_ in FAKE["v_plaene"].values()), 90),
           "Pläne der Mitglieder liegen auf der Server-Kamera: " + str(FAKE["v_plaene"])[:160])
        ok(warten(lambda: any(p_ == "/konto/rolle" for p_, _ in FAKE["konto_posts"]), 20), "Rollen aus FloraSpec an die Server-Kamera übertragen")
        raster_abwarten()
        n1 = len(lese_csv(csv1))
        t_s = int(time.time()) - 10                          # nach dem Grow-Start, frisch, nicht zeitgleich mit anderen
        start_ = lade_kamera("kamera-1").get("grow_start") or ""
        if start_:
            t_s = max(t_s, int(time.mktime(time.strptime(start_[:19], "%Y-%m-%dT%H:%M:%S"))) + 2)
        belegt = {int(time.mktime(time.strptime(m_["zeit"][:19], "%Y-%m-%dT%H:%M:%S"))) for m_ in lese_csv(csv1)}
        while any(abs(t_s - x_) < 3 for x_ in belegt):
            t_s += 1
        FAKE["verbund"][f"V00000005-{host1}.jpg"] = puffer_kopf(7, 100, t_s, "p") + FAKE["bild"][2:]
        b.post("/k/kamera-2/puffer", {"aktion": "abholen"})
        ok(len(lese_csv(csv1)) == n1 + 1, f"selbstständig: Verbund-Foto ausgewertet ({n1} → {len(lese_csv(csv1))})")
        ok(f"V00000005-{host1}.jpg" in FAKE["verbund"], "… und bleibt auf der Server-Kamera (Archiv für FloraSpec und App)")
        b.post("/k/kamera-2/puffer", {"aktion": "abholen"})
        ok(len(lese_csv(csv1)) == n1 + 1, "… und wird nicht zweimal abgeholt (Nummer gemerkt)")
        t = b.get("/system")[2].decode("utf-8", "replace")
        ok("4711" in t and "Omas Handy" in t and "Oma &lt;b&gt;x&lt;/b&gt;" in t, "System: Kopplungsanfrage und Handys der Server-Kamera (maskiert)")
        b.post("/verbund", {"aktion": "geraet_freigeben", "code": "4711", "rolle": "1"})
        ok(("/konto/freigeben", {"code": "4711", "rolle": "1"}) in FAKE["konto_posts"], "Handy-Freigabe an die Server-Kamera geschickt")
        # Recht „Konten“ ohne Chef: FloraSpec spricht mit dem Kamera-Passwort (darf dort alles) – deshalb nur Konten und
        # Rollen, die nicht mehr dürfen als die eigene. Den Kontonamen einer Kopplungsanfrage wählt der Anfragende selbst.
        g_rechte = ["tagebuch", "klima", "warnungen", "konten"]
        b.post("/konto/rolle", {"aktion": "speichern", "id": rid_g, "name": "Gärtner", "recht": g_rechte + ["kameras"], "aktuell": pw})
        FAKE["konten"]["konten"].append({"name": "Chef-Handy", "rolle": "chef", "geraete": [{"id": "c0ffee00", "name": "Chefs Handy", "seit": 0}]})
        FAKE["konten"]["anfrage"] = {"geraet": "Fremdes Handy", "konto": "Chef-Handy", "code": "4712", "alter_s": 3}
        n_k = len(FAKE["konto_posts"])
        g.post("/verbund", {"aktion": "geraet_freigeben", "code": "4712", "rolle": "0"})
        g.post("/verbund", {"aktion": "konto_weg", "name": "Chef-Handy"})
        g.post("/verbund", {"aktion": "geraet_weg", "id": "c0ffee00"})
        ok(len(FAKE["konto_posts"]) == n_k, "Recht „Konten“: kein Handy für das Chef-Konto der Kamera, Chef-Konto bleibt")
        g.post("/verbund", {"aktion": "konto_rolle", "name": "Oma <b>x</b>", "rolle": "2"})
        ok(FAKE["konto_posts"][n_k:] == [("/konto/konto", {"name": "Oma <b>x</b>", "rolle": "2"})],
           "Recht „Konten“: Rolle mit nicht mehr Rechten als der eigenen geht")
        b.post("/konto/rolle", {"aktion": "speichern", "id": rid_g, "name": "Gärtner", "recht": g_rechte, "aktuell": pw})
        FAKE["konten"]["anfrage"] = {"geraet": "Testhandy", "konto": "Tester", "code": "4711", "alter_s": 3}
        b.post("/verbund", {"aktion": "warnung", "an": "on", "ntfy": "https://ntfy.sh/floraspec-test_1", "still": "45", "sd": "85"})
        w_ = FAKE["warnung_posts"][-1] if FAKE["warnung_posts"] else {}
        ok(w_.get("an") == "1" and w_.get("ntfy") == "https://ntfy.sh/floraspec-test_1" and w_.get("still") == "45"
           and w_.get("sd") == "85" and "test" not in w_, "Warnungen der Server-Kamera eingestellt: " + str(w_)[:120])
        n_w = len(FAKE["warnung_posts"])
        t = b.post("/verbund", {"aktion": "warnung", "ntfy": "javascript:alert(1)"})[2].decode("utf-8", "replace")
        ok(len(FAKE["warnung_posts"]) == n_w and "https://server/" in t, "ungültige ntfy-Adresse abgewiesen")
        b.post("/verbund", {"aktion": "warnung_test", "an": "on", "still": "45", "sd": "85"})
        ok(FAKE["warnung_posts"][-1].get("test") == "1", "Probe-Nachricht angestoßen")
        b.post("/verbund", {"aktion": "warnung", "still": "60", "sd": "90"})
        ok(FAKE["warnung_posts"][-1].get("an") == "0", "Warnungen wieder aus")
        FAKE["speicher"] = "intern"
        b.post("/verbund", {"server": "kamera-1"})
        ok(json.loads((daten / "config.json").read_text(encoding="utf-8"))["verbund"]["server"] == "kamera-2",
           "Kamera ohne SD/HTTPS kann nicht Server werden")
        b.post("/verbund", {"server": ""})
        FAKE["verbund"].clear()
        FAKE["speicher"] = "intern"

        # Sicherheit: Kopfzeilen gegen Einbetten/fremde Skripte, fremde Seiten und fremde Namen werden abgewiesen
        kontext = kontext_ohne_pruefung()

        def roh(methode, pfad, kopf):
            v = http.client.HTTPSConnection("127.0.0.1", port, context=kontext, timeout=30)
            v.request(methode, pfad, body=b"" if methode == "POST" else None, headers=kopf)
            r = v.getresponse()
            r.read()
            v.close()
            return r
        r = roh("GET", "/login", {"Host": f"localhost:{port}"})
        ok(r.getheader("X-Frame-Options") == "DENY" and "frame-ancestors 'none'" in (r.getheader("Content-Security-Policy") or "")
           and r.getheader("X-Content-Type-Options") == "nosniff" and "Python" not in (r.getheader("Server") or ""),
           "Sicherheits-Kopfzeilen (CSP, X-Frame-Options, nosniff, keine Versionsangabe)")
        ok(roh("GET", "/login", {"Host": "angreifer.example"}).status == 403, "fremder Host-Name abgewiesen (DNS-Rebinding)")
        for kopf in ({"Origin": "https://angreifer.example"}, {"Origin": "null"}, {"Sec-Fetch-Site": "cross-site"}):
            ok(roh("POST", "/login", dict(kopf, Host=f"localhost:{port}")).status == 403, f"POST von fremder Seite abgewiesen ({kopf})")

        # Formulare
        code, url, text = abschicken(b, "/k/kamera-1/einstellungen", "/einstellungen")
        ok(code == 200 and "nicht gespeichert" not in text and "not saved" not in text, "Einstellungen gespeichert")
        code, url, text = abschicken(b, "/k/kamera-1/tagebuch", "/tagebuch", {"text": "Gegossen – 1 Liter, pH 6,2 üöä"})
        ok(code == 200 and "Gegossen" in b.get("/k/kamera-1/tagebuch")[2].decode("utf-8"), "Tagebucheintrag")
        # 6 große Fotos (36 MP, als PNG nur wenige KB) in einem Eintrag: werden einzeln verkleinert, nicht alle auf einmal im Speicher
        from PIL import Image
        puffer = io.BytesIO()
        Image.new("RGB", (6000, 6000), (40, 160, 40)).save(puffer, "PNG")
        grenze = "----floraspec-test-grenze"
        koerper = (f'--{grenze}\r\nContent-Disposition: form-data; name="text"\r\n\r\nGroße Fotos\r\n'.encode()
                   + b"".join(f'--{grenze}\r\nContent-Disposition: form-data; name="foto"; filename="g{i}.png"\r\n'
                              f'Content-Type: image/png\r\n\r\n'.encode() + puffer.getvalue() + b"\r\n" for i in range(6))
                   + f"--{grenze}--\r\n".encode())
        status = Path(f"/proc/{proc.pid}/status")
        speicher = lambda feld: int(next(z.split()[1] for z in status.read_text().splitlines() if z.startswith(feld))) // 1024
        if status.exists():
            Path(f"/proc/{proc.pid}/clear_refs").write_text("5")          # Spitzenwert (VmHWM) zurücksetzen
            vorher = speicher("VmRSS")
        code, url, _ = b._auf(urllib.request.Request(b.basis + "/k/kamera-1/tagebuch", koerper,
                                                     headers={"Content-Type": f"multipart/form-data; boundary={grenze}"}))
        tb = json.loads((daten / "daten" / "kameras" / "kamera-1" / "tagebuch.json").read_text(encoding="utf-8"))["eintraege"]
        groesse = [Image.open(daten / "daten" / "kameras" / "kamera-1" / "tagebuch" / f).size for e in tb if e["text"] == "Große Fotos"
                   for f in e["fotos"]]
        ok(code == 200 and len(groesse) == 6 and all(max(g) <= 1600 for g in groesse), "Tagebuch: 6 große Fotos verkleinert gespeichert")
        if status.exists():
            ok(speicher("VmHWM") - vorher < 600, f"Tagebuch: 6 große Fotos ohne Speicherspitze ({speicher('VmHWM') - vorher} MB mehr)")
        code, url, text = b.post("/k/kamera-1/jetzt", {})
        ok(code == 200, "Foto jetzt")
        code, url, inhalt = b.get("/k/kamera-1/grow.zip?name=")
        try:
            namen = zipfile.ZipFile(io.BytesIO(inhalt)).namelist()
        except zipfile.BadZipFile:
            namen = []
        ok(any(n.endswith("messungen.csv") for n in namen) and any(n.endswith("klima.json") for n in namen),
           f"ZIP-Download mit Klimawerten ({len(namen)} Dateien)")
        # Update & Sicherung (ohne GitHub zu fragen: Suchen/Installieren nur auf Knopfdruck)
        code, _, upd = b.get("/update")
        upd = upd.decode("utf-8", "replace")
        ok(code == 200 and 'action="/sicherung.zip"' in upd and "/k/kamera-1/update" not in b.get("/k/kamera-1/einstellungen")[2].decode("utf-8", "replace"),
           "Update-Seite, Link aus den Einstellungen ohne Kamera-Präfix")
        for komplett in (False, True):
            code, url, inhalt = b.post("/sicherung.zip", {"login_passwort": pw, "komplett": "1" if komplett else "0"})
            try:
                namen = zipfile.ZipFile(io.BytesIO(inhalt)).namelist()
            except zipfile.BadZipFile:
                namen = []
            fotos = [n for n in namen if "/fotos/" in n]
            ok("config.json" in namen and "daten/geheim.key" in namen and "daten/sitzungen.json" not in namen
               and any(n.endswith("messungen.csv") for n in namen) and bool(fotos) == komplett,
               f"Sicherung{' komplett' if komplett else ''} ({len(namen)} Dateien, {len(fotos)} Messbilder)")
        code, url, inhalt = b.post("/sicherung.zip", {"login_passwort": "falsch", "komplett": "1"})
        ok(code == 200 and not inhalt.startswith(b"PK"), "Sicherung ohne richtiges Passwort abgelehnt")
        code, url, text = b.post("/update/installieren", {"tag": "v99.0.0", "login_passwort": pw})
        text = text.decode("utf-8", "replace")
        ok(code == 200 and ("zuerst nach Updates" in text or "check for updates first" in text),
           "Update installiert nichts, ohne vorher gesucht zu haben")
        k1 = daten / "daten" / "kameras" / "kamera-1"
        # wie nach einem Update, dessen „neu messen“ noch nicht fertig ist: die Fotos sind mit Messversion 1 gemessen
        (k1 / "messversion.json").write_text('{"version": 1}', encoding="utf-8")
        code, url, text = b.post("/k/kamera-1/abschliessen", {"name": "Test-Grow"})
        ok(code == 200 and "/einrichten" in url, "Grow abgeschlossen")
        archiv1 = next((d for d in (k1 / "grows").iterdir() if d.name.startswith("Test-Grow")), None)
        ok(archiv1 is not None and json.loads((archiv1 / "grow.json").read_text(encoding="utf-8")).get("mess_version") == 1
           and json.loads((k1 / "messversion.json").read_text(encoding="utf-8")).get("version") != 1,
           "Grow abgeschlossen: Archiv merkt die Messversion, mit der wirklich gemessen wurde")
        if archiv1 is not None:             # Verlauf in tracker.json: beim Fortsetzen zusammenführen, nicht wegwerfen
            (archiv1 / "tracker.json").write_text(json.dumps({"liste": [{"zeit": "2026-01-01T10:00:00", "n": 2}],
                                                              "basis": 2, "alarm": None, "ruhe_bis": ""}), encoding="utf-8")
            (k1 / "tracker.json").write_text(json.dumps({"liste": [{"zeit": "2026-01-02T10:00:00", "n": 4}],
                                                         "basis": 4, "alarm": None, "ruhe_bis": ""}), encoding="utf-8")
        ok(not any((k1 / n).exists() for n in ("bewegung.json", "bewegung_ref.png", "ausreisser.json", "boden.json",
                                                 "anzeige.json", "substrat.json"))
           and archiv1 is not None and (archiv1 / "boden.json").exists(),
           "Grow abgeschlossen: Bewegungs-Referenz, Ausreißer und Sensorwerte des alten Grows weg (Bodenwerte im Archiv)")
        ziel, felder = formular(b, "/k/kamera-1/grows", "/fortsetzen")
        if ok(ziel is not None, "abgeschlossener Grow in der Liste"):
            code, url, text = b.post(ziel, felder)
            ok(code == 200 and b.get("/k/kamera-1/daten.csv")[2].count(b"\n") >= 2, "Grow fortgesetzt, Messwerte zurück")
            ok((k1 / "boden.json").exists(), "Grow fortgesetzt, Bodenwerte zurück")
            tj = json.loads((k1 / "tracker.json").read_text(encoding="utf-8")) if (k1 / "tracker.json").exists() else {}
            ok([x.get("n") for x in tj.get("liste", [])] == [2, 4] and tj.get("basis") == 4,
               "Grow fortgesetzt: Tracker-Verlauf zusammengeführt, Zustand von jetzt")
            (k1 / "tracker.json").unlink(missing_ok=True)
            ok(any("älteren Messung" in z or "older measurement" in z for z in
                   (daten / "daten" / "kameras" / "kamera-1" / "floraspec.log").read_text(encoding="utf-8").splitlines()[-30:]),
               "Grow fortgesetzt: mit älterer Messversion gemessen → wird neu gemessen")
            t = b.get("/k/kamera-1/klima")[2].decode("utf-8", "replace")
            ok("25,5 °C" in t or "25.5 °C" in t, "Grow fortgesetzt, Klimawerte zurück")

        # Fremdes Gerät unter der Kamera-Adresse: riesige Antwort bzw. Bild mit riesigen Maßen wird abgelehnt
        FAKE["bild"] = b"\xff\xd8" + b"\0" * (17 * 1024 * 1024)
        ok(b.get("/k/kamera-1/live.jpg")[0] == 502, "Kamera-Antwort über 16 MB abgelehnt")
        puffer = io.BytesIO()
        Image.new("L", (9000, 9000)).save(puffer, "JPEG", quality=1)
        FAKE["bild"] = puffer.getvalue()
        ok(b.get("/k/kamera-1/vorschau.jpg")[0] == 502, "Kamerabild über 60 Megapixel abgelehnt (Dekompressionsbombe)")
        FAKE["bild"] = testbild()

        # Chef-Platz übergeben und zurück
        gid = next(k["id"] for k in json.loads((daten / "config.json").read_text(encoding="utf-8"))["konten"] if k.get("rolle") == rid_g and k.get("hash"))
        tid = next(k["id"] for k in json.loads((daten / "config.json").read_text(encoding="utf-8"))["konten"] if k.get("rolle") == "chef")
        ok(g.post("/konto/chef", {"ziel": gid, "meine_rolle": rid_g, "aktuell": gpw})[0] == 403, "Chef übergeben: nur der Chef")
        b.post("/konto/chef", {"ziel": gid, "meine_rolle": rid_g, "aktuell": pw})
        rollen_jetzt = {k["id"]: k.get("rolle") for k in json.loads((daten / "config.json").read_text(encoding="utf-8"))["konten"]}
        ok(rollen_jetzt[gid] == "chef" and rollen_jetzt[tid] == rid_g and b.get("/system")[1] == "/"
           and g.get("/system")[0] == 200, "Chef übergeben: neuer Chef darf alles, alter ist in seiner neuen Rolle")
        g.post("/konto/chef", {"ziel": tid, "meine_rolle": rid_g, "aktuell": gpw})
        ok(json.loads((daten / "config.json").read_text(encoding="utf-8"))["konten"] and b.get("/system")[0] == 200,
           "Chef-Platz zurückgegeben")
        ok(b.post("/k/kamera-1/klima", {"temp": "x" * 1_100_000})[0] == 413,
           "Formular über 1 MB ohne Datei-Upload abgelehnt")
        ok(b.post("/k/kamera-1/klima", {f"f{i}": "1" for i in range(6000)})[0] == 413,
           "Formular mit über 5000 Feldern abgelehnt")
        FAKE_ALT = FAKE["bild"]
        FAKE["bild"] = b"<html>intern</html>"
        ok(b.get("/k/kamera-1/live.jpg")[0] == 502, "Livebild gibt nur JPEG weiter (keine beliebige Antwort aus dem Netz)")
        FAKE["bild"] = FAKE_ALT

        # Login-Sperre: ein Wächter kann sie nicht umgehen, indem er sich zwischendurch selbst anmeldet
        # (am Ende, weil 127.0.0.1 danach gesperrt ist – der Neustart unten hebt die Sperre wieder auf)
        Browser(f"https://127.0.0.1:{port}").post("/login", {"benutzer": "tester", "passwort": pw})
        for i in range(4):
            Browser(f"https://127.0.0.1:{port}").post("/login", {"benutzer": "tester", "passwort": f"geraten {i}"})
        Browser(f"https://127.0.0.1:{port}").post("/login", {"benutzer": "waechter1", "passwort": wpw})
        Browser(f"https://127.0.0.1:{port}").post("/login", {"benutzer": "tester", "passwort": "geraten 5"})
        code, url, text = Browser(f"https://127.0.0.1:{port}").post("/login", {"benutzer": "tester", "passwort": pw})
        ok("login" in url, "Login-Sperre greift trotz Wächter-Anmeldung zwischendurch")

        # Neustart (Zugriff im WLAN an und wieder aus)
        protokoll =daten / "daten" / "floraspec.log"          # FloraSpecs eigenes Protokoll (auch mit pythonw.exe)
        starts = lambda: protokoll.read_text(encoding="utf-8", errors="replace").count("Weboberfläche:")
        for an in (True, False):
            vorher = starts()
            code, url, seite = b.post("/k/kamera-1/netzwerk", {"wlan": "on"} if an else {})
            ziel = re.search(r'location\.href="([^"#]+)', seite.decode("utf-8", "replace"))
            neu = warten(lambda: starts() > vorher and erreichbar(port), 90, 1)
            if ziel and neu:
                code, _, _ = b.get(ziel.group(1))
                ok(code == 200, f"Neustart-Seite leitet auf eine gültige Seite weiter ({ziel.group(1)} → {code})")
            if neu:
                bs = Browser(f"https://127.0.0.1:{port}")
                bs.post("/login", {"benutzer": "tester", "passwort": pw})
                for pfad in ("/", "/k/kamera-1/"):
                    s = bs.get(pfad)[2].decode("utf-8", "replace")
                    st = re.search(r'data-wlan="(an|aus)"(.*?)</div>', s, re.S)
                    richtig = bool(st) and st.group(1) == ("an" if an else "aus") and \
                        ((f":{port}" in st.group(2)) == an)
                    ok(richtig, f"Übersicht {pfad} zeigt Zugriff im WLAN „{'an' if an else 'aus'}“"
                                f"{' mit Adressen' if an else ' ohne Adresse'}")
            if an and neu:
                for adresse in ("[::1]", eigene_ipv4()):
                    if adresse:
                        c = Browser(f"https://{adresse}:{port}").get("/login")[0]
                        ok(c == 200, f"mit Zugriff im WLAN erreichbar über {adresse} ({c})")
            if not ok(neu, f"Neustart nach „Zugriff im WLAN {'an' if an else 'aus'}“"):
                print("---- Ende von daten/floraspec.log ----\n" + "\n".join(
                    protokoll.read_text(encoding="utf-8", errors="replace").splitlines()[-15:]))
                break
        b2 = Browser(f"https://127.0.0.1:{port}")
        code, url, _ = b2.post("/login", {"benutzer": "tester", "passwort": pw})
        ok(code == 200 and "login" not in url, "Anmeldung nach dem Neustart")

        # Datenort
        ok((daten / "config.json").exists() and (daten / "daten" / "kameras" / "kamera-1").is_dir(),
           "Daten im Datenordner")
        if not args.ohne_datenordner:
            ok([x.exists() for x in neben] == neben_vorher, "nichts neben floraspec.py angelegt (Daten nur im Datenordner)")

        # Knopf „Neu starten“ / „FloraSpec beenden“ (System → Wartung)
        t = b.get("/system")[2].decode("utf-8", "replace")
        ok('action="/floraspec_dienst"' in t, "System: Karte Beenden/Neustart")
        b.post("/floraspec_dienst", {"aktion": "beenden", "login_passwort": "falsch"})
        time.sleep(3)
        ok(erreichbar(port), "Beenden mit falschem Passwort abgelehnt")
        # Kern-Module (mit "bausteine"; mitgeliefert oder installiert) alle aus: Neustart über den Knopf, dann muss FloraSpec ohne sie laufen
        kern_module = sorted({f.parent.name for w in (Path(args.floraspec).parent / "module", daten / "daten" / "module_installiert")
                              for f in w.glob("*/modul.json") if json.loads(f.read_text(encoding="utf-8")).get("bausteine")})
        modul_zustand = daten / "daten" / "module.json"
        zustand_vorher = modul_zustand.read_bytes() if modul_zustand.exists() else None
        modul_zustand.write_text(json.dumps({"module": {m: {"an": False} for m in kern_module}, "umzug": {"fehlend": []}}),
                                 encoding="utf-8")
        log_vorher = len(protokoll.read_text(encoding="utf-8", errors="replace"))
        vorher = starts()
        code, _, t = b.post("/floraspec_dienst", {"aktion": "neustart", "login_passwort": pw})
        ok(code == 200 and warten(lambda: starts() > vorher and erreichbar(port), 90, 1), "Knopf „Neu starten“")
        if kern_module:
            bo = Browser(f"https://127.0.0.1:{port}")
            bo.post("/login", {"benutzer": "tester", "passwort": pw})
            t = bo.get("/module")[2].decode("utf-8", "replace")
            ok(all(f'id="modul-{m}"' in t for m in kern_module), f"Seite Module zeigt die Kern-Module ({', '.join(kern_module)})")
            anzahl, probleme = durchklicken(bo)
            ok(not probleme and anzahl >= 12, f"ohne Kern-Module: {anzahl} Seiten/Bilder aufgerufen, Probleme: {probleme or 'keine'}")
            for pfad in ("/system", "/k/kamera-1/einstellungen", "/einfach/karten.json", "/suche.json", "/geraete"):
                ok(bo.get(pfad)[0] == 200, f"ohne Kern-Module: GET {pfad}")
            zeilen_vorher = bo.get("/k/kamera-1/daten.csv")[2].count(b"\n")
            code_jetzt = bo.post("/k/kamera-1/jetzt", {})[0]       # Fotos macht das Kamera-Modul – ohne es: nichts, aber kein Fehler
            time.sleep(8)
            ok(code_jetzt in (200, 404) and bo.get("/k/kamera-1/daten.csv")[2].count(b"\n") == zeilen_vorher,
               f"ohne Kern-Module: „Foto jetzt“ macht kein Foto und keinen Fehler ({code_jetzt})")
            neu_im_log = protokoll.read_text(encoding="utf-8", errors="replace")[log_vorher:]
            fehler_zeilen = [z for z in neu_im_log.splitlines() if re.search(r"NameError|Traceback|Fehler (im|in|auf|bei|beim)", z)]
            ok(not fehler_zeilen, f"ohne Kern-Module: keine Fehler im Protokoll {fehler_zeilen[:5] or ''}")
            if zustand_vorher is None:
                modul_zustand.unlink()
            else:
                modul_zustand.write_bytes(zustand_vorher)
        code, _, t = b.post("/floraspec_dienst", {"aktion": "beenden", "login_passwort": pw})
        ok(code == 200 and warten(lambda: not erreichbar(port) and proc.poll() is not None, 90, 1)
           and proc.returncode == 0, f"Knopf „FloraSpec beenden“ (Exit-Code {proc.returncode})")

        # Beenden
        r = subprocess.run([args.python, args.floraspec, "--beenden"], env=umgebung, capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=60)
        ok(r.returncode == 0 and not erreichbar(port), f"--beenden ({(r.stdout or r.stderr).strip()})")
    finally:
        if erreichbar(port):
            subprocess.run([args.python, args.floraspec, "--beenden"], env=umgebung, capture_output=True, timeout=60)
        if proc.poll() is None:
            proc.kill()
        log.close()
        ausgabe = (daten / "systemtest-ausgabe.txt").read_text(encoding="utf-8", errors="replace")
        ok("Traceback" not in ausgabe, "keine Python-Fehler in der Ausgabe von FloraSpec")
        print("---- Ausgabe von FloraSpec ----\n" + ausgabe[-6000:])
        shutil.rmtree(fw_test, ignore_errors=True)
        if not args.ohne_datenordner and not FEHLER:
            shutil.rmtree(daten, ignore_errors=True)               # Testordner nur bei Erfolg aufräumen
    print(f"\n{'ALLES OK' if not FEHLER else f'{len(FEHLER)} FEHLER: ' + '; '.join(FEHLER)}")
    sys.exit(1 if FEHLER else 0)


if __name__ == "__main__":
    main()
