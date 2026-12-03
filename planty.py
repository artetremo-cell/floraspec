#!/usr/bin/env python3
"""Planty healthcare – misst das Wachstum von Pflanzen mit ESP32-Kameras (eine Kamera je Pflanze).

Läuft als Dienst: macht in festen Abständen ein Foto, zählt die grünen
Pixel (sichtbare Blattfläche von oben), berechnet daraus das Wachstum
pro Tag in % und legt pro Tag ein Foto im Archivordner ab.
Weboberfläche: http://localhost:8090

Nur Python-Standardbibliothek + Pillow (python3-pil).
"""
import csv
import html
import io
import json
import os
import shutil
import statistics
import sys
import threading
import time
import contextvars
import re
import socket
import ipaddress
import subprocess
import urllib.parse
import urllib.request
from collections import deque
from datetime import date, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from PIL import Image, ImageChops, ImageFilter, ImageStat

BASIS = Path(__file__).resolve().parent
CONFIG = BASIS / "config.json"
DATEN = BASIS / "daten"
PFLANZEN_ORDNER = DATEN / "pflanzen"   # je Pflanze ein Unterordner mit allen Daten
PAUSE_MAX_MIN = 120                # danach wird das Umhängen automatisch abgeschlossen
SERIE = 3                          # Fotos direkt vor und direkt nach dem Umhängen

# Einstellungen je Pflanze
STANDARD = {
    "name": "Pflanze",
    "kamera_url": "http://esp32cam.local",
    "intervall_minuten": 30,
    "foto_aufloesung": 15,          # 15 = UXGA 1600x1200 (esp32-camera framesize)
    "archiv_ordner": None,          # None = <Bilder-Ordner>/Planty healthcare/<Name>
    "archiv_uhrzeit": "12:00",      # dieses Tagesfoto kommt ins Archiv (nächstliegendes)
    "gruen_schwelle": 0.06,         # Excess-Green (2g-r-b)/(r+g+b)
    "min_helligkeit": 40,           # dunklere Fotos (Licht aus) werden nicht gemessen
    "roi": [0.0, 0.0, 1.0, 1.0],    # Messbereich x1,y1,x2,y2 als Anteil des Bildes
    "nur_groesste_pflanze": True,   # Nachbarpflanzen / Störflecken ignorieren
    "gelb_ausblenden": True,        # Gelbes (Gelbtafeln, Etiketten) zählt nicht: Grün muss Rot um 10 % übertreffen
    "arbeitsfotos_tage": 0,         # 0 = Arbeitsfotos nie löschen
    "kamera_warnung_minuten": 60,   # so lange ohne Foto → Warnung oben auf der Seite
    "datumsformat": "iso",          # Ordnername beim Abschluss: "iso" = 2026-12-03, "de" = 03.12.2026
    "licht_an": "",                 # Schaltzeiten der Lampe "HH:MM" (leer = unbekannt). Dazwischen
    "licht_aus": "",                #   keine Fotos, und LICHT_KONTROLLE Min. nach „an“ eine Lichtkontrolle
    "licht_warnung_stunden": 12,    # Warnung, wenn das Licht länger aus ist (0 = aus)
    "gelb_warnung_prozent": 10,     # Warnung, wenn so viel der Pflanze gelb ist (0 = aus)
    "sprung_warnung_prozent": 25,   # Warnung, wenn die Blattfläche von Foto zu Foto so stark springt (0 = aus)
}
LICHT_KONTROLLE = 10                # Minuten nach dem Einschalten: erstes Foto des Tages
# Einstellungen für das ganze Programm
STANDARD_GLOBAL = {
    "web_adresse": "127.0.0.1",     # "0.0.0.0" = auch vom Handy im WLAN erreichbar
    "web_port": 8090,
}

FELDER = ["zeit", "datei", "flaeche_prozent", "helligkeit", "gemessen", "gelb_prozent"]
ANALYSE_GROESSE = (800, 600)


class Pflanze:
    """Alles, was zu einer Pflanze (= einer Kamera) gehört: Dateien, Sperren, Protokoll."""

    def __init__(self, pid):
        self.id = pid
        self.ordner = PFLANZEN_ORDNER / pid
        self.fotos = self.ordner / "fotos"            # Arbeitsfotos (800x600)
        self.mess_csv = self.ordner / "messungen.csv"
        self.status = self.ordner / "status.json"
        self.ausschluss = self.ordner / "ausgeschlossen.json"  # nicht gewertete Fotos
        self.kamera = self.ordner / "kamera.json"     # Zeitpunkte, an denen die Kamera umgehängt wurde
        self.laufzeit = self.ordner / "kamera_laufzeit.json"   # Neustarts der Kamera erkennen
        self.erreichbar = self.ordner / "erreichbar.json"      # seit wann die Kamera nicht antwortet
        self.pause = self.ordner / "pause.json"       # existiert, solange die Kamera umgehängt wird
        self.grows = self.ordner / "grows"            # abgeschlossene Grows
        self.logdatei = self.ordner / "planty.log"
        self.warnungen = self.ordner / "warnungen.json"  # Warnungen (offen und gesehen)
        self.warn_sperre = threading.Lock()
        self.basis = f"/p/{pid}"                      # Adresse in der Weboberfläche
        self.sperre = threading.Lock()
        self.rechnet = threading.Lock()               # „Alle Fotos neu messen“ läuft
        self.foto_sperre = threading.Lock()           # nie zwei Aufnahmen gleichzeitig
        self.jetzt_foto = threading.Event()
        self.nur_planen = False                       # geweckt, nur um den Aufnahmeplan neu zu berechnen
        self.log = deque(maxlen=200)
        self.ordner.mkdir(parents=True, exist_ok=True)
        self.fotos.mkdir(exist_ok=True)


PFLANZEN = {}                                   # id → Pflanze
_aktuell = contextvars.ContextVar("pflanze", default=None)
config_sperre = threading.Lock()
global_log = deque(maxlen=200)
GLOBAL_LOGDATEI = DATEN / "planty.log"


def P():
    """Die Pflanze, um die es gerade geht (je Aufnahme-Thread bzw. Webanfrage gesetzt)."""
    pf = _aktuell.get()
    if pf is None:
        raise RuntimeError("keine Pflanze gewählt")
    return pf


def melde(text):
    """Schreibt eine Zeile ins dauerhafte Protokoll der Pflanze (sonst ins allgemeine)."""
    zeile = f"{datetime.now():%Y-%m-%d %H:%M:%S}  {text}"
    pf = _aktuell.get()
    ziel, datei = (pf.log, pf.logdatei) if pf else (global_log, GLOBAL_LOGDATEI)
    ziel.append(zeile)
    print((f"[{pf.id}] " if pf else "") + zeile, flush=True)
    try:
        with datei.open("a") as f:
            f.write(zeile + "\n")
    except OSError:
        pass


def log_laden(ziel, datei):
    """Holt die letzten Protokollzeilen nach einem Neustart zurück."""
    if datei.exists():
        with datei.open(errors="replace") as f:
            ziel.extend(z.rstrip("\n") for z in deque(f, maxlen=ziel.maxlen))


# ---------------------------------------------------------------- Konfiguration
def bilder_ordner():
    try:
        import subprocess
        p = subprocess.run(["xdg-user-dir", "PICTURES"], capture_output=True, text=True).stdout.strip()
        if p and p != str(Path.home()):
            return Path(p)
    except OSError:
        pass
    return Path.home() / "Pictures"


def lade_gesamt():
    if CONFIG.exists():
        return json.loads(CONFIG.read_text())
    return {"pflanzen": []}


def speichere_gesamt(roh):
    tmp = CONFIG.with_suffix(".tmp")
    tmp.write_text(json.dumps(roh, indent=2, ensure_ascii=False) + "\n")
    tmp.replace(CONFIG)


def web_config():
    roh = lade_gesamt()
    return {k: roh.get(k, v) for k, v in STANDARD_GLOBAL.items()}


def lade_config():
    """Einstellungen der aktuellen Pflanze (plus die allgemeinen)."""
    pf = P()
    roh = lade_gesamt()
    cfg = dict(STANDARD)
    cfg.update(web_config())
    cfg.update(next((e for e in roh["pflanzen"] if e["id"] == pf.id), {}))
    if not cfg["archiv_ordner"]:
        cfg["archiv_ordner"] = str(bilder_ordner() / "Planty healthcare" / ordnername(cfg["name"]))
    return cfg


def speichere_config(cfg):
    pf = P()
    with config_sperre:
        roh = lade_gesamt()
        eintrag = {"id": pf.id}
        eintrag.update({k: v for k, v in cfg.items() if k not in STANDARD_GLOBAL and k != "id"})
        roh["pflanzen"] = [eintrag if e["id"] == pf.id else e for e in roh["pflanzen"]]
        speichere_gesamt(roh)


def lade_status():
    if P().status.exists():
        return json.loads(P().status.read_text())
    return {"archiv": {}}


def speichere_status(st):
    P().status.write_text(json.dumps(st, indent=2, ensure_ascii=False) + "\n")


# ---------------------------------------------------------------- Kamera
def hole(url, timeout=15):
    with urllib.request.urlopen(url, timeout=timeout) as r:
        return r.read()


# esp_reset_reason_t der ESP32-Firmware
NEUSTART_GRUENDE = {
    1: "Strom eingeschaltet / angesteckt", 2: "Reset-Taste", 3: "Neustart durch die Software (z. B. Selbstheilung)",
    4: "Absturz", 5: "Wachhund (Interrupt)", 6: "Wachhund (System hing)", 7: "Wachhund",
    9: "Spannungseinbruch (Netzteil/Kabel zu schwach)", 11: "über USB", 12: "über JTAG",
    14: "Stromstörung", 15: "Prozessor hing",
}


def neustart_pruefen(status):
    """Erkennt Neustarts der Kamera (Laufzeit wird kleiner) und protokolliert den Grund.
    Funktioniert nur mit der Planty-Kamera-Firmware, die uptime_s/reset_grund meldet."""
    if "uptime_s" not in status:
        return
    jetzt = int(status["uptime_s"])
    vorher = None
    if P().laufzeit.exists():
        vorher = json.loads(P().laufzeit.read_text()).get("uptime_s")
    P().laufzeit.write_text(json.dumps({"uptime_s": jetzt, "reset_grund": status.get("reset_grund")}))
    if vorher is not None and jetzt < vorher:
        grund = status.get("reset_grund")
        text = NEUSTART_GRUENDE.get(grund, f"Code {grund}")
        melde(f"Kamera wurde neu gestartet (vor {jetzt // 60} Min.) – Grund: {text}")


def foto_machen(cfg, anzahl=1):
    """Holt Fotos in hoher Auflösung und stellt danach die alte Auflösung
    (für den Livestream) wieder her. Die Auflösung wird nur einmal umgeschaltet,
    auch bei mehreren Fotos – häufiges Umschalten kann die ESP32-CAM aufhängen.
    Gibt eine Liste von (Zeitpunkt, JPEG-Daten) zurück."""
    basis = cfg["kamera_url"].rstrip("/")
    alt = None
    try:
        status = json.loads(hole(basis + "/status", 5))
        alt = status.get("framesize")
        neustart_pruefen(status)
    except Exception:
        pass
    ziel = cfg["foto_aufloesung"]
    try:
        if alt != ziel:
            hole(f"{basis}/control?var=framesize&val={ziel}", 5)
            time.sleep(1.5)
        # erste Bilder nach dem Umschalten verwerfen (Belichtung regelt nach)
        for _ in range(2):
            hole(basis + "/capture")
        fotos = []
        for i in range(anzahl):
            if i:
                time.sleep(1.5)     # Kamera Luft lassen, eindeutige Dateinamen (Sekunden)
            zeit = datetime.now().replace(microsecond=0)
            daten = hole(basis + "/capture")
            Image.open(io.BytesIO(daten)).verify()
            fotos.append((zeit, daten))
    finally:
        if alt is not None and alt != ziel:
            try:
                hole(f"{basis}/control?var=framesize&val={alt}", 5)
            except Exception:
                pass
    return fotos


# ---------------------------------------------------------------- Analyse
def maske_berechnen(bild, cfg):
    """Liefert (Maske, Helligkeit, Flächenanteil in %) für ein Bild."""
    bild = bild.convert("RGB")
    if bild.size != ANALYSE_GROESSE:
        bild = bild.resize(ANALYSE_GROESSE, Image.BILINEAR)
    w, h = bild.size
    px = bild.getdata()
    th = cfg["gruen_schwelle"]
    gr = 1.1 if cfg.get("gelb_ausblenden", True) else 0.0
    x1, y1, x2, y2 = cfg["roi"]
    rx1, ry1, rx2, ry2 = int(x1 * w), int(y1 * h), int(x2 * w), int(y2 * h)
    werte = bytearray(w * h)
    summe = 0
    for i, (r, g, b) in enumerate(px):
        s = r + g + b
        summe += s
        if s > 60 and (2 * g - r - b) > th * s and g > r * gr:
            y, x = divmod(i, w)
            if rx1 <= x < rx2 and ry1 <= y < ry2:
                werte[i] = 255
    helligkeit = summe / (3 * w * h)
    maske = Image.frombytes("L", (w, h), bytes(werte))
    if cfg["nur_groesste_pflanze"]:
        maske = groesste_flaeche(maske)
    roi_pixel = max(1, (rx2 - rx1) * (ry2 - ry1))
    flaeche = maske.histogram()[255] / roi_pixel * 100
    return maske, helligkeit, flaeche


def groesste_flaeche(maske):
    """Behält nur die größte zusammenhängende grüne Fläche (die Pflanze)."""
    kw, kh = 200, 150
    klein = maske.resize((kw, kh), Image.BOX).point(lambda v: 255 if v > 20 else 0)
    klein = klein.filter(ImageFilter.MaxFilter(5))  # Blätter verbinden
    p = bytearray(klein.tobytes())
    label = [0] * (kw * kh)
    groesste, groesste_n, aktuell = 0, 0, 0
    for start in range(kw * kh):
        if p[start] and not label[start]:
            aktuell += 1
            label[start] = aktuell
            stapel, n = [start], 0
            while stapel:
                i = stapel.pop()
                n += 1
                y, x = divmod(i, kw)
                for j in (i - 1 if x else -1, i + 1 if x < kw - 1 else -1,
                          i - kw if y else -1, i + kw if y < kh - 1 else -1):
                    if j >= 0 and p[j] and not label[j]:
                        label[j] = aktuell
                        stapel.append(j)
            if n > groesste_n:
                groesste, groesste_n = aktuell, n
    if not groesste:
        return maske
    behalten = Image.frombytes("L", (kw, kh),
                               bytes(255 if l == groesste else 0 for l in label))
    behalten = behalten.resize(maske.size, Image.NEAREST)
    return Image.composite(maske, Image.new("L", maske.size, 0), behalten)


def gelb_maske(bild):
    """Gelbe Pixel: Rot und Grün etwa gleich, kaum Blau, nicht zu dunkel."""
    w, h = bild.size
    out = bytearray(w * h)
    for i, (r, g, b) in enumerate(bild.getdata()):
        s = r + g + b
        if s > 150 and r * 0.7 < g <= r * 1.1 and b < 0.75 * min(r, g) and (r + g - 2 * b) > 0.25 * s:
            out[i] = 255
    return Image.frombytes("L", (w, h), bytes(out))


def gelb_anteil(bild, pflanze):
    """Anteil gelber Fläche an der Pflanze in % und die Maske dazu. Gezählt wird nur Gelb,
    das an der Pflanze hängt (vergilbte Blätter) – eine Gelbtafel daneben zählt nicht."""
    bild = bild.convert("RGB")
    if bild.size != ANALYSE_GROESSE:
        bild = bild.resize(ANALYSE_GROESSE, Image.BILINEAR)
    gelb = gelb_maske(bild)
    leer = Image.new("L", bild.size, 0)
    if not pflanze.getbbox() or not gelb.getbbox():
        return 0.0, leer
    kw, kh = 200, 150
    klein = lambda m: m.resize((kw, kh), Image.BOX).point(lambda v: 255 if v > 20 else 0)
    kp, kg = klein(pflanze), klein(gelb)
    p = bytearray(ImageChops.lighter(kp, kg).filter(ImageFilter.MaxFilter(3)).tobytes())
    saat = kp.tobytes()
    drin = bytearray(kw * kh)
    stapel = [i for i in range(kw * kh) if saat[i] and p[i]]
    for i in stapel:
        drin[i] = 255
    while stapel:
        i = stapel.pop()
        y, x = divmod(i, kw)
        for j in (i - 1 if x else -1, i + 1 if x < kw - 1 else -1,
                  i - kw if y else -1, i + kw if y < kh - 1 else -1):
            if j >= 0 and p[j] and not drin[j]:
                drin[j] = 255
                stapel.append(j)
    bereich = Image.frombytes("L", (kw, kh), bytes(drin)).resize(bild.size, Image.NEAREST)
    gelb = ImageChops.multiply(gelb, bereich)
    ng, npf = gelb.histogram()[255], pflanze.histogram()[255]
    return (ng / (ng + npf) * 100 if ng + npf else 0.0), gelb


def overlay(pfad, cfg):
    bild = Image.open(pfad).convert("RGB").resize(ANALYSE_GROESSE)
    maske, _, _ = maske_berechnen(bild, cfg)
    _, gelb = gelb_anteil(bild, maske)
    farbig = bild.copy()
    farbig.paste((255, 0, 255), mask=maske)
    farbig.paste((255, 140, 0), mask=gelb)
    erg = Image.blend(bild, farbig, 0.55)
    # Messbereich einzeichnen
    from PIL import ImageDraw
    x1, y1, x2, y2 = cfg["roi"]
    w, h = erg.size
    if (x1, y1, x2, y2) != (0, 0, 1, 1):
        ImageDraw.Draw(erg).rectangle([x1 * w, y1 * h, x2 * w - 1, y2 * h - 1],
                                      outline=(255, 220, 0), width=3)
    puffer = io.BytesIO()
    erg.save(puffer, "JPEG", quality=85)
    return puffer.getvalue()


# ---------------------------------------------------------------- Messungen
def lese_messungen():
    if not P().mess_csv.exists():
        return []
    with P().mess_csv.open(newline="") as f:
        return list(csv.DictReader(f))


def csv_spalten_pruefen():
    """Ältere messungen.csv bekommen die neuen Spalten (leer) – einmalig, nichts geht verloren."""
    if P().mess_csv.exists():
        with P().mess_csv.open(newline="") as f:
            kopf = next(csv.reader(f), [])
        if kopf and kopf != FELDER:
            schreibe_messungen(lese_messungen())


def schreibe_messungen(zeilen):
    tmp = P().mess_csv.with_suffix(".tmp")
    with tmp.open("w", newline="") as f:
        wr = csv.DictWriter(f, FELDER, extrasaction="ignore", restval="")
        wr.writeheader()
        wr.writerows(zeilen)
    tmp.replace(P().mess_csv)


def lade_ausschluss(pfad=None):
    pfad = pfad or P().ausschluss
    if pfad.exists():
        return set(json.loads(pfad.read_text()).get("zeiten", []))
    return set()


def speichere_ausschluss(zeiten, pfad=None):
    (pfad or P().ausschluss).write_text(json.dumps({"zeiten": sorted(zeiten)}, indent=2) + "\n")


def foto_werten(zeit, werten):
    """Schließt eine Messung aus (werten=False) oder nimmt sie wieder auf. Nichts wird gelöscht."""
    with P().sperre:
        aus = lade_ausschluss()
        (aus.discard if werten else aus.add)(zeit)
        speichere_ausschluss(aus)
    melde(f"Foto {zeit.replace('T', ' ')} " + ("wird wieder gewertet" if werten else "wird nicht gewertet"))
    if not werten:
        warnungen_erledigen(lambda w: w.get("foto_zeit") == zeit, "Foto wird nicht gewertet")


def lade_positionen(pfad=None):
    pfad = pfad or P().kamera
    if pfad.exists():
        return json.loads(pfad.read_text()).get("positionen", [])
    return []


def speichere_positionen(pos, pfad=None):
    (pfad or P().kamera).write_text(json.dumps({"positionen": sorted(pos, key=lambda p: p["seit"])},
                                           indent=2, ensure_ascii=False) + "\n")


EINMESS_FOTOS = SERIE   # so viele helle Fotos vor/nach dem Umhängen werden verglichen


def korrigiere(messungen, positionen=None, ausschluss=None):
    """Rechnet die Blattfläche über Kamera-Umhängungen hinweg auf einen Maßstab um.

    Nach jedem Umhängen wird die Fläche vorher (Median der letzten 3 hellen Fotos,
    normalerweise die Serie direkt vor dem Umhängen) mit der Fläche nachher (Median
    der ersten 3 hellen Fotos, die Serie direkt danach) verglichen. Daraus
    ergibt sich ein Faktor, mit dem alle späteren Werte multipliziert werden – so
    läuft die Kurve ohne Sprung weiter. Die Rohwerte in messungen.csv bleiben unverändert.
    Ergänzt jede Messung um "position" (1, 2, …) und "wert" (umgerechnete Fläche)."""
    if positionen is None:
        positionen = lade_positionen()
    if ausschluss is None:
        ausschluss = lade_ausschluss()
    for m in messungen:
        m["ausgeschlossen"] = m["zeit"] in ausschluss
        m["zaehlt"] = m["gemessen"] == "1" and not m["ausgeschlossen"]
    grenzen = sorted(p["seit"] for p in positionen)
    infos = [{"nr": 1, "seit": None, "notiz": "", "faktor": 1.0, "vorher": None, "nachher": None}]
    for i, p in enumerate(sorted(positionen, key=lambda p: p["seit"])):
        infos.append({"nr": i + 2, "seit": p["seit"], "notiz": p.get("notiz", ""),
                      "faktor": None, "vorher": None, "nachher": None})
    for m in messungen:
        m["position"] = 1 + sum(1 for g in grenzen if m["zeit"] >= g)
    hell = [m for m in messungen if m["zaehlt"]]
    for info in infos:
        nr = info["nr"]
        eigene = [m for m in hell if m["position"] == nr]
        if nr > 1:
            alte = [m for m in hell if m["position"] == nr - 1][-EINMESS_FOTOS:]
            vorher = [m["wert"] for m in alte]
            nachher = [float(m["flaeche_prozent"]) for m in eigene][:EINMESS_FOTOS]
            faktor = infos[nr - 2]["faktor"]
            if vorher and nachher and statistics.median(nachher) > 0:
                info["vorher"] = statistics.median(vorher)
                info["nachher"] = statistics.median(nachher)
                info["vorher_roh"] = statistics.median(float(m["flaeche_prozent"]) for m in alte)
                faktor = info["vorher"] / info["nachher"]
            info["faktor"] = faktor
        for m in eigene:
            m["wert"] = float(m["flaeche_prozent"]) * info["faktor"]
    for m in messungen:
        m.setdefault("wert", None)
    return infos


def tageswerte(messungen):
    """Median der Blattfläche pro Tag und Wachstum gegenüber dem Vortag."""
    tage = {}
    for m in messungen:
        if m["zaehlt"]:
            tage.setdefault(m["zeit"][:10], []).append(m["wert"])
    erg, vorher = [], None
    heute = date.today().isoformat()
    for tag in sorted(tage):
        werte = tage[tag]
        med = statistics.median(werte)
        wachstum = None
        if vorher and vorher[1] > 0:
            ref = vorher[1]
            if tag == heute:
                # Tag läuft noch: mit dem Vortag bis zur gleichen Uhrzeit vergleichen,
                # sonst verfälschen die fehlenden Nachmittagswerte das Ergebnis
                uhr = datetime.now().strftime("%H:%M:%S")
                frueh = [m["wert"] for m in messungen
                         if m["zaehlt"] and m["zeit"][:10] == vorher[0]
                         and m["zeit"][11:19] <= uhr]
                if frueh:
                    ref = statistics.median(frueh)
            luecke = (date.fromisoformat(tag) - date.fromisoformat(vorher[0])).days
            if ref > 0:
                wachstum = ((med / ref) ** (1 / luecke) - 1) * 100
        erg.append({"tag": tag, "flaeche": med, "anzahl": len(werte),
                    "wachstum": wachstum, "laeuft": tag == heute})
        vorher = (tag, med)
    return erg


def archiv_pruefen(cfg, st, zeit, quelle):
    """Behält pro Tag das Foto, das der Archiv-Uhrzeit am nächsten liegt."""
    hh, mm = map(int, cfg["archiv_uhrzeit"].split(":"))
    ziel = zeit.replace(hour=hh, minute=mm, second=0, microsecond=0)
    abstand = abs((zeit - ziel).total_seconds())
    tag = zeit.strftime("%Y-%m-%d")
    bisher = st["archiv"].get(tag)
    if bisher is not None and bisher <= abstand:
        return
    ordner = Path(os.path.expanduser(cfg["archiv_ordner"]))
    ordner.mkdir(parents=True, exist_ok=True)
    tmp = ordner / f".{tag}.tmp"
    tmp.write_bytes(quelle)
    tmp.replace(ordner / f"{tag}.jpg")
    st["archiv"][tag] = abstand
    speichere_status(st)


def erreichbarkeit():
    if P().erreichbar.exists():
        return json.loads(P().erreichbar.read_text())
    return {}


def erreichbarkeit_merken(ok, fehler=""):
    """Merkt sich, ob die Kamera antwortet, und protokolliert Ausfall und Rückkehr je einmal."""
    e = erreichbarkeit()
    jetzt = datetime.now().replace(microsecond=0)
    if ok:
        if e.get("fehler_seit"):
            dauer = (jetzt - datetime.fromisoformat(e["fehler_seit"])).total_seconds() / 60
            melde(f"Kamera wieder erreichbar (war {dauer:.0f} Min. weg)")
        e = {"letzter_erfolg": jetzt.isoformat()}
    else:
        e.setdefault("fehler_seit", jetzt.isoformat())
        e["letzter_fehler"] = fehler[:200]
        dauer = (jetzt - datetime.fromisoformat(e["fehler_seit"])).total_seconds() / 60
        grenze = lade_config()["kamera_warnung_minuten"]
        if dauer >= grenze and not e.get("gewarnt"):
            e["gewarnt"] = True
            melde(f"WARNUNG: Kamera seit {dauer:.0f} Min. nicht erreichbar – bitte prüfen "
                  f"(Strom, Kabel, WLAN; notfalls kurz ab- und wieder anstecken)")
    P().erreichbar.write_text(json.dumps(e, indent=2, ensure_ascii=False) + "\n")


def kamera_ausfall():
    """Liefert (seit, Minuten, Fehler), wenn die Kamera länger als erlaubt nicht antwortet."""
    e = erreichbarkeit()
    if not e.get("fehler_seit") or pause_info():
        return None
    seit = datetime.fromisoformat(e["fehler_seit"])
    minuten = (datetime.now() - seit).total_seconds() / 60
    if minuten < lade_config()["kamera_warnung_minuten"]:
        return None
    return seit, minuten, e.get("letzter_fehler", "")


def eine_runde(anzahl=1):
    """Fotografiert (anzahl Fotos am Stück) und wertet jedes aus. Gibt die Anzahl zurück."""
    cfg = lade_config()
    with P().foto_sperre:
        try:
            fotos = foto_machen(cfg, anzahl)
        except Exception as e:
            erreichbarkeit_merken(False, str(e))
            raise
    erreichbarkeit_merken(True)
    for zeit, daten in fotos:
        auswerten(cfg, zeit, daten)
    aufraeumen(cfg)
    return len(fotos)


def auswerten(cfg, zeit, daten):
    # Gemessen wird das gespeicherte Arbeitsfoto (800x600) – genau wie bei „Alle Fotos neu messen“,
    # damit live gemessene und neu gemessene Werte exakt übereinstimmen.
    ordner = P().fotos / zeit.strftime("%Y-%m-%d")
    ordner.mkdir(parents=True, exist_ok=True)
    datei = ordner / zeit.strftime("%H%M%S.jpg")
    Image.open(io.BytesIO(daten)).convert("RGB").resize(ANALYSE_GROESSE, Image.LANCZOS).save(
        datei, "JPEG", quality=88)
    bild = Image.open(datei).convert("RGB")
    maske, helligkeit, flaeche = maske_berechnen(bild, cfg)
    gemessen = helligkeit >= cfg["min_helligkeit"]
    gelb = gelb_anteil(bild, maske)[0] if gemessen else 0.0
    with P().sperre:
        csv_spalten_pruefen()
        neu = not P().mess_csv.exists()
        with P().mess_csv.open("a", newline="") as f:
            wr = csv.DictWriter(f, FELDER)
            if neu:
                wr.writeheader()
            wr.writerow({"zeit": zeit.isoformat(), "datei": str(datei.relative_to(P().fotos)),
                         "flaeche_prozent": f"{flaeche:.4f}",
                         "helligkeit": f"{helligkeit:.1f}", "gemessen": int(gemessen),
                         "gelb_prozent": f"{gelb:.2f}" if gemessen else ""})
        if gemessen:
            archiv_pruefen(cfg, lade_status(), zeit, daten)
    if gemessen:
        melde(f"Foto: Blattfläche {flaeche:.2f} % (Helligkeit {helligkeit:.0f})"
              + (f", davon gelb {gelb:.1f} %" if gelb >= 1 else ""))
        einmessen_melden()
    else:
        melde(f"Foto zu dunkel (Helligkeit {helligkeit:.0f}) – nicht gemessen")
    try:
        pruefen(cfg)
    except Exception as e:
        melde(f"Fehler bei den Prüfungen: {e}")


def einmessen_melden():
    """Protokolliert den Maßstab, sobald nach dem Umhängen genug helle Fotos da sind."""
    if not lade_positionen():
        return
    messungen = lese_messungen()
    infos = korrigiere(messungen)
    letzte = infos[-1]
    hell = [m for m in messungen if m["zaehlt"] and m["position"] == letzte["nr"]]
    if len(hell) != EINMESS_FOTOS:
        return
    if letzte["vorher"] is None:
        melde(f"Kamera-Position {letzte['nr']}: keine Messung von vorher – Maßstab bleibt ×{letzte['faktor']:.3f}")
    else:
        melde(f"Kamera-Position {letzte['nr']} eingemessen: Pflanze im Bild vorher {letzte['vorher_roh']:.2f} %, "
              f"jetzt {letzte['nachher']:.2f} % → Maßstab ×{letzte['faktor']:.3f} gegenüber Position 1")
        werte = [float(m["flaeche_prozent"]) for m in hell]
        streuung = (max(werte) - min(werte)) / max(statistics.median(werte), 1e-9)
        verhaeltnis = letzte["nachher"] / max(letzte["vorher_roh"], 1e-9)
        if streuung > 0.10:
            warnen("einmessen", "Einmessen unsicher – Fotos nach dem Umhängen passen nicht zusammen",
                   f"Die {len(werte)} Fotos nach dem Umhängen zeigen {min(werte):.2f} bis {max(werte):.2f} % – "
                   "hat die Kamera noch gewackelt oder war etwas im Bild? Overlay prüfen; notfalls nochmal umhängen.",
                   hell[-1])
        elif not 0.5 <= verhaeltnis <= 2.0:
            warnen("einmessen", "Ungewöhnlicher Maßstab nach dem Umhängen",
                   f"Vorher {letzte['vorher_roh']:.2f} %, nachher {letzte['nachher']:.2f} % der Bildfläche. "
                   "Bitte im Overlay prüfen, ob wirklich die Pflanze erkannt wird (und nicht z. B. ein Etikett).",
                   hell[-1])


# ---------------------------------------------------------------- Warnungen
def lade_warnungen():
    if P().warnungen.exists():
        return json.loads(P().warnungen.read_text())
    return {"liste": [], "zustand": {}}


def speichere_warnungen(w):
    tmp = P().warnungen.with_suffix(".tmp")
    tmp.write_text(json.dumps(w, indent=2, ensure_ascii=False) + "\n")
    tmp.replace(P().warnungen)


def offene_warnungen():
    return [w for w in lade_warnungen()["liste"] if w.get("offen")]


def warnen(art, titel, text, messung=None):
    """Legt eine Warnung an (oben auf der Seite, im Protokoll, als Desktop-Benachrichtigung)."""
    with P().warn_sperre:
        w = lade_warnungen()
        nr = max((x["id"] for x in w["liste"]), default=0) + 1
        eintrag = {"id": nr, "zeit": datetime.now().replace(microsecond=0).isoformat(),
                   "art": art, "titel": titel, "text": text, "offen": True}
        if messung:
            eintrag.update(foto=messung["datei"], foto_zeit=messung["zeit"])
        w["liste"].append(eintrag)
        speichere_warnungen(w)
    melde(f"WARNUNG: {titel} – {text}")
    try:
        name = lade_config()["name"]
        subprocess.run(["notify-send", "-a", "Planty healthcare", "-i", str(BASIS / "icon.svg"),
                        f"Planty: {name} – {titel}", text], timeout=5, capture_output=True)
    except Exception:
        pass


def warnungen_erledigen(passt, grund, nr=None):
    """Schließt offene Warnungen, auf die passt(w) zutrifft (oder die mit Nummer nr)."""
    with P().warn_sperre:
        w = lade_warnungen()
        erledigt = []
        for x in w["liste"]:
            if x.get("offen") and (x["id"] == nr if nr is not None else passt(x)):
                x["offen"] = False
                x["erledigt"] = f"{datetime.now():%Y-%m-%dT%H:%M:%S} {grund}"
                erledigt.append(x["titel"])
        if erledigt:
            speichere_warnungen(w)
    for t in erledigt:
        melde(f"Warnung erledigt ({grund}): {t}")


def zustand(schluessel, wert=None):
    """Kleiner Merker in warnungen.json, damit jede Warnung nur einmal kommt."""
    with P().warn_sperre:
        w = lade_warnungen()
        if wert is None:
            return w["zustand"].get(schluessel)
        w["zustand"][schluessel] = wert
        speichere_warnungen(w)


def pruefen(cfg):
    """Nach jedem Foto: Sprung in der Blattfläche, Gelbanteil, Licht zu lange aus."""
    messungen = lese_messungen()
    if not messungen:
        return
    korrigiere(messungen)
    neu = messungen[-1]
    jetzt = datetime.fromisoformat(neu["zeit"])

    if neu["gemessen"] == "1":
        # Licht ist an → offene Lichtwarnungen erledigen sich von selbst
        warnungen_erledigen(lambda w: w["art"] in ("licht_aus", "licht_morgen"), "Licht ist wieder an")
        zustand("licht_gewarnt", False)

    if neu["zaehlt"]:
        # 1. Sprung: Vergleich mit den letzten Fotos derselben Kamera-Position (höchstens 3 Std. alt)
        grenze = cfg["sprung_warnung_prozent"] / 100
        vorige = [m for m in messungen[:-1] if m["zaehlt"] and m["position"] == neu["position"]
                  and jetzt - datetime.fromisoformat(m["zeit"]) <= timedelta(hours=3)][-3:]
        if grenze > 0 and vorige and not any(w["art"] == "sprung" for w in offene_warnungen()):
            vorher = statistics.median(float(m["flaeche_prozent"]) for m in vorige)
            jetzt_wert = float(neu["flaeche_prozent"])
            if vorher > 0 and abs(jetzt_wert / vorher - 1) > grenze:
                warnen("sprung", f"Blattfläche springt um {(jetzt_wert / vorher - 1) * 100:+.0f} %",
                       f"Eben {jetzt_wert:.2f} %, kurz davor {vorher:.2f} %. So schnell wächst keine Pflanze – "
                       "ist etwas im Bild (Hand, Etikett, Gelbtafel), hat sich die Kamera bewegt oder hängt die "
                       "Pflanze anders? Wenn das Foto falsch ist: „Foto nicht werten“.", neu)
        # 2. Gelb: Median der letzten 3 Fotos, damit ein einzelnes Foto keinen Alarm macht
        grenze = cfg["gelb_warnung_prozent"]
        letzte = [float(m["gelb_prozent"]) for m in messungen if m["zaehlt"] and m.get("gelb_prozent")][-3:]
        if grenze > 0 and len(letzte) == 3:
            gelb = statistics.median(letzte)
            if gelb >= grenze and not zustand("gelb_gewarnt"):
                zustand("gelb_gewarnt", True)
                warnen("gelb", f"{gelb:.0f} % der Pflanze sind gelb",
                       "Vergilbte Blätter können auf Nährstoffmangel (oft Stickstoff), zu viel oder zu wenig "
                       "Wasser, Lichtstress oder Wurzelprobleme hinweisen. Im Overlay ist das Gelb orange markiert.",
                       neu)
            elif gelb < grenze * 0.7 and zustand("gelb_gewarnt"):
                zustand("gelb_gewarnt", False)
                melde(f"Gelbanteil wieder unter {grenze} % ({gelb:.1f} %)")

    # 3. Licht zu lange aus (nur wenn tatsächlich dunkle Fotos kommen, die Kamera also läuft)
    stunden = cfg["licht_warnung_stunden"]
    if stunden > 0 and neu["gemessen"] != "1" and not zustand("licht_gewarnt"):
        hell = [m for m in messungen if m["gemessen"] == "1"]
        seit = datetime.fromisoformat(hell[-1]["zeit"]) if hell else None
        # Das letzte helle Foto kann bis zu einem Intervall vor dem Ausschalten liegen
        spielraum = timedelta(minutes=int(cfg["intervall_minuten"]) + LICHT_KONTROLLE)
        if seit and jetzt - seit > timedelta(hours=stunden) + spielraum:
            zustand("licht_gewarnt", True)
            dauer = (jetzt - seit).total_seconds() / 3600
            warnen("licht_aus", f"Licht seit über {dauer:.0f} Stunden aus",
                   f"Das letzte helle Foto ist vom {seit:%d.%m. %H:%M}. Zeitschaltuhr, Lampe und Stecker prüfen.",
                   neu)


def licht_plan(cfg):
    """(an, aus) in Minuten seit Mitternacht, oder None, wenn keine Schaltzeiten eingetragen sind."""
    try:
        an = [int(v) for v in cfg["licht_an"].split(":")]
        aus = [int(v) for v in cfg["licht_aus"].split(":")]
        return an[0] * 60 + an[1], aus[0] * 60 + aus[1]
    except (ValueError, IndexError, AttributeError):
        return None


def im_dunkeln(cfg, t):
    """True, wenn t zwischen „aus“ und „an“ + LICHT_KONTROLLE liegt (dann kein Foto)."""
    plan = licht_plan(cfg)
    if not plan or plan[0] == plan[1]:
        return False
    an, aus = plan
    bis = (an + LICHT_KONTROLLE) % 1440
    m = t.hour * 60 + t.minute + t.second / 60
    return aus <= m < bis if aus < bis else (m >= aus or m < bis)


def naechste_kontrolle(cfg, nach):
    """Zeitpunkt der nächsten Lichtkontrolle (LICHT_KONTROLLE Min. nach dem Einschalten)."""
    plan = licht_plan(cfg)
    if not plan or plan[0] == plan[1]:
        return None
    t = nach.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(minutes=plan[0] + LICHT_KONTROLLE)
    while t <= nach:
        t += timedelta(days=1)
    return t


def licht_kontrolle(cfg):
    """Erstes Foto nach dem Einschalten: ist das Licht an, und zwar überall?"""
    messungen = lese_messungen()
    if not messungen:
        return
    korrigiere(messungen)
    neu = messungen[-1]
    plan = licht_plan(cfg)
    if not plan:
        return
    an = f"{plan[0] // 60:02d}:{plan[0] % 60:02d}"
    if neu["gemessen"] != "1":
        warnen("licht_morgen", f"Licht ist um {an} nicht angegangen",
               f"Das Kontrollfoto {LICHT_KONTROLLE} Min. nach dem Einschalten ist dunkel "
               f"(Helligkeit {float(neu['helligkeit']):.0f}). Zeitschaltuhr, Lampe und Stecker prüfen.", neu)
        return
    # Vergleich mit den hellen Fotos vom Vortag an derselben Kamera-Position: Gesamthelligkeit und
    # Helligkeitsverteilung im Bild (3×3 Felder). Fällt eine von mehreren Lampen aus, wird ein Teil
    # des Bildes dunkler – das fällt auch auf, wenn die Kamera die Belichtung nachregelt.
    jetzt = datetime.fromisoformat(neu["zeit"])
    ref = [m for m in messungen[:-1] if m["gemessen"] == "1" and m["position"] == neu["position"]
           and not m["ausgeschlossen"] and timedelta(hours=2) < jetzt - datetime.fromisoformat(m["zeit"]) < timedelta(hours=36)][-6:]
    hell = float(neu["helligkeit"])
    if len(ref) < 2:
        melde(f"Lichtkontrolle {an}: Licht ist an (Helligkeit {hell:.0f}) – noch keine Vergleichsfotos")
        return
    ref_hell = statistics.median(float(m["helligkeit"]) for m in ref)

    def felder(datei):
        g = Image.open(P().fotos / datei).convert("L")
        w, h = g.size
        v = [ImageStat.Stat(g.crop((x * w // 3, y * h // 3, (x + 1) * w // 3, (y + 1) * h // 3))).mean[0]
             for y in range(3) for x in range(3)]
        mittel = sum(v) / 9 or 1
        return [a / mittel for a in v]
    try:
        jetzt_f = felder(neu["datei"])
        ref_f = [statistics.median(sp) for sp in zip(*(felder(m["datei"]) for m in ref))]
        abweichung = max(abs(a / b - 1) for a, b in zip(jetzt_f, ref_f))
    except OSError:
        abweichung = 0
    if hell < ref_hell * 0.7 or abweichung > 0.25:
        warnen("licht_morgen", "Licht ist an, aber nicht wie sonst – evtl. nicht alle Lampen an",
               f"Helligkeit {hell:.0f} (sonst {ref_hell:.0f}), Verteilung im Bild weicht um bis zu "
               f"{abweichung * 100:.0f} % ab. Sind alle Lampen an? Hat jemand die Lampe verstellt?", neu)
    else:
        melde(f"Lichtkontrolle {an}: Licht ist an (Helligkeit {hell:.0f}, sonst {ref_hell:.0f})")


def pause_info():
    if P().pause.exists():
        return json.loads(P().pause.read_text())
    return None


def serie(grund):
    """Mehrere Fotos kurz hintereinander, damit der Vergleich vorher/nachher robust ist.
    Gibt zurück, wie viele geklappt haben."""
    try:
        return eine_runde(SERIE)
    except Exception as e:
        melde(f"Fehler bei den Fotos ({grund}): {e}")
        return 0


def umhaengen_starten():
    """Schritt 1: Fotos von der alten Position machen, dann Aufnahme pausieren."""
    if pause_info():
        return
    ok = serie("vorher")
    P().pause.write_text(json.dumps({"seit": datetime.now().replace(microsecond=0).isoformat()}))
    if ok:
        melde(f"Kamera umhängen gestartet: {ok} Fotos von der alten Position gemacht, "
              f"automatische Aufnahme pausiert")
    else:
        melde("Kamera umhängen gestartet, aber die Kamera war nicht erreichbar – zum Einmessen "
              "werden die letzten Fotos vor dem Start verwendet. Automatische Aufnahme pausiert")


def umhaengen_abbrechen():
    if pause_info():
        P().pause.unlink(missing_ok=True)
        melde("Kamera umhängen abgebrochen – Aufnahme läuft weiter")


def umhaengen_fertig(notiz="", roi_zuruecksetzen=False, automatisch=False):
    """Schritt 2: neue Position vermerken, Fotos machen, Aufnahme fortsetzen."""
    pause = pause_info()
    if (pause and pause.get("einrichten")) or not lese_messungen():
        # Neue Pflanze: Kamera wurde zum ersten Mal ausgerichtet – keine Umhängung
        P().pause.unlink(missing_ok=True)
        melde("Kamera eingerichtet – Messung startet")
        try:
            eine_runde()
        except Exception as e:
            melde(f"Fehler beim Foto: {e}")
        return
    with P().sperre:
        pos = lade_positionen()
        pos.append({"seit": datetime.now().replace(microsecond=0).isoformat(), "notiz": notiz[:200]})
        speichere_positionen(pos)
    nr = len(pos) + 1
    extra = ""
    if roi_zuruecksetzen:
        cfg = lade_config()
        if cfg["roi"] != [0.0, 0.0, 1.0, 1.0]:
            cfg["roi"] = [0.0, 0.0, 1.0, 1.0]
            speichere_config(cfg)
            extra = ", Messbereich auf ganzes Bild zurückgesetzt"
    dauer = ""
    if pause:
        minuten = (datetime.now() - datetime.fromisoformat(pause["seit"])).total_seconds() / 60
        dauer = f" nach {minuten:.0f} Min. Pause"
    wie = f"automatisch abgeschlossen (nach {PAUSE_MAX_MIN} Min.)" if automatisch else "umgehängt"
    melde(f"Kamera {wie} → Position {nr}" + (f" ({notiz})" if notiz else "") + extra + dauer)
    P().pause.unlink(missing_ok=True)
    if not serie("nachher"):
        melde("Kamera nach dem Umhängen nicht erreichbar – eingemessen wird mit den nächsten "
              "hellen Fotos, sobald sie wieder antwortet")


def aufraeumen(cfg):
    tage = cfg["arbeitsfotos_tage"]
    if not tage:
        return
    grenze = (date.today() - timedelta(days=tage)).isoformat()
    for ordner in P().fotos.iterdir():
        if ordner.is_dir() and ordner.name < grenze:
            shutil.rmtree(ordner)


def neu_berechnen():
    """Misst alle gespeicherten Arbeitsfotos mit den aktuellen Einstellungen neu.
    Rechnet ohne Sperre (dauert bei vielen Fotos lange, neue Fotos sollen nicht warten)
    und schreibt nur kurz am Ende – Messungen, die währenddessen dazukommen, bleiben erhalten."""
    if not P().rechnet.acquire(blocking=False):
        return
    try:
        cfg = lade_config()
        start = time.time()
        neu = {}
        alle = lese_messungen()
        melde(f"Neu messen gestartet: {len(alle)} Fotos")
        for i, z in enumerate(alle, 1):
            pfad = P().fotos / z["datei"]
            if pfad.exists():
                bild = Image.open(pfad).convert("RGB")
                maske, hell, fl = maske_berechnen(bild, cfg)
                gemessen = hell >= cfg["min_helligkeit"]
                neu[z["zeit"]] = {"flaeche_prozent": f"{fl:.4f}", "helligkeit": f"{hell:.1f}",
                                  "gemessen": str(int(gemessen)),
                                  "gelb_prozent": f"{gelb_anteil(bild, maske)[0]:.2f}" if gemessen else ""}
            if i % 500 == 0:
                melde(f"Neu messen: {i} von {len(alle)} Fotos")
        with P().sperre:
            zeilen = lese_messungen()
            for z in zeilen:
                z.update(neu.get(z["zeit"], {}))
            schreibe_messungen(zeilen)
        melde(f"Neu berechnet: {len(neu)} Messungen ({time.time() - start:.0f} s)")
    finally:
        P().rechnet.release()


def ordnername(text):
    text = "".join(c for c in text if c not in '/\\:*?"<>|').strip(" .")
    return text[:80]


DATUMSFORMATE = {"iso": "2026-12-03", "de": "03.12.2026"}


def datum_text(iso, fmt):
    if fmt == "de":
        j, m, t = iso.split("-")
        return f"{t}.{m}.{j}"
    return iso


TAGESFOTO_MUSTER = "[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]*.jpg"   # inkl. „… (ersetzt).jpg“


def freier_name(pfad):
    """pfad, oder „name (2).jpg“, „name (3).jpg“ … falls schon vorhanden."""
    n = 2
    kandidat = pfad
    while kandidat.exists():
        if pfad.suffix.lower() == ".jpg":
            kandidat = pfad.with_name(f"{pfad.stem} ({n}){pfad.suffix}")
        else:
            kandidat = pfad.with_name(f"{pfad.name} ({n})")
        n += 1
    return kandidat


def neuer_grow(name="", datumsformat=None):
    """Sichert den laufenden Grow komplett (Messungen, Arbeitsfotos, Tagesfotos)
    in eigene Ordner und beginnt eine neue Messreihe. Es wird nichts gelöscht."""
    cfg = lade_config()
    if datumsformat in DATUMSFORMATE and datumsformat != cfg["datumsformat"]:
        cfg["datumsformat"] = datumsformat
        speichere_config(cfg)
    fmt = cfg["datumsformat"]
    with P().sperre:
        messungen = lese_messungen()
        if not messungen:
            raise ValueError("Es gibt noch keine Messungen – nichts zu sichern.")
        von, bis = messungen[0]["zeit"][:10], messungen[-1]["zeit"][:10]
        zeitraum = f"{datum_text(von, fmt)} bis {datum_text(bis, fmt)}"   # nur Datum
        name = f"{ordnername(name) or 'Grow'} – {zeitraum}"
        ziel, n = P().grows / name, 2
        while ziel.exists():
            ziel, n = P().grows / f"{name} ({n})", n + 1
        name = ziel.name
        ziel.mkdir(parents=True)
        for quelle in (P().mess_csv, P().fotos, P().status, P().kamera, P().ausschluss, P().warnungen):
            if quelle.exists():
                shutil.move(str(quelle), str(ziel / quelle.name))
        P().fotos.mkdir(parents=True, exist_ok=True)
        # Tagesfotos im Archivordner in einen Unterordner verschieben
        archiv = Path(os.path.expanduser(cfg["archiv_ordner"]))
        tagesfotos = sorted(archiv.glob(TAGESFOTO_MUSTER)) if archiv.is_dir() else []
        if tagesfotos:
            unter = archiv / name
            unter.mkdir(exist_ok=True)
            for f in tagesfotos:
                shutil.move(str(f), str(unter / f.name))
    melde(f"Neuer Grow gestartet – bisheriger Grow ({len(messungen)} Messungen, "
          f"{len(tagesfotos)} Tagesfotos) gesichert als „{name}“")
    return name


def grow_fortsetzen(name):
    """Holt einen abgeschlossenen Grow zurück und lässt ihn weiterlaufen.
    Messungen, die seit dem Abschluss dazugekommen sind, werden angehängt."""
    cfg = lade_config()
    quelle = (P().grows / name).resolve()
    if P().grows.resolve() != quelle.parent or not (quelle / "messungen.csv").is_file():
        raise ValueError("Diesen Grow gibt es nicht.")
    with P().sperre:
        # 1. Messungen zusammenführen (nach Zeit sortiert, doppelte Zeiten nur einmal)
        with (quelle / "messungen.csv").open(newline="") as f:
            alt = list(csv.DictReader(f))
        neu = lese_messungen()
        zeilen = {z["zeit"]: z for z in alt}
        zeilen.update({z["zeit"]: z for z in neu})
        schreibe_messungen([zeilen[k] for k in sorted(zeilen)])
        # 2. Arbeitsfotos zurückholen
        if (quelle / "fotos").is_dir():
            for f in sorted((quelle / "fotos").rglob("*.jpg")):
                ziel = P().fotos / f.relative_to(quelle / "fotos")
                ziel.parent.mkdir(parents=True, exist_ok=True)
                if not ziel.exists():
                    shutil.move(str(f), str(ziel))
        # 3. Tagesfotos zurückholen; gibt es den Tag schon, gewinnt das Foto näher an der Archiv-Uhrzeit
        st_alt = {"archiv": {}}
        if (quelle / "status.json").is_file():
            st_alt = json.loads((quelle / "status.json").read_text())
        st = lade_status()
        archiv = Path(os.path.expanduser(cfg["archiv_ordner"]))
        unter = archiv / name
        zurueck = 0
        if unter.is_dir():
            for f in sorted(unter.glob(TAGESFOTO_MUSTER)):
                tag = f.stem[:10]
                ziel = archiv / f.name
                if f.stem == tag and ziel.exists():
                    # Für diesen Tag gibt es schon ein Tagesfoto: das näher an der
                    # Archiv-Uhrzeit bleibt, das andere wird zu „TAG (ersetzt).jpg“.
                    a, b = st_alt["archiv"].get(tag), st["archiv"].get(tag)
                    if a is not None and (b is None or a < b):
                        ziel.replace(freier_name(archiv / f"{tag} (ersetzt).jpg"))
                        st["archiv"][tag] = a
                    else:
                        ziel = archiv / f"{tag} (ersetzt).jpg"
                shutil.move(str(f), str(freier_name(ziel)))
                zurueck += 1
        for tag, a in st_alt["archiv"].items():
            st["archiv"].setdefault(tag, a)
        speichere_status(st)
        # Ausgeschlossene Fotos zusammenführen
        aus_alt = lade_ausschluss(quelle / "ausgeschlossen.json")
        if aus_alt:
            speichere_ausschluss(aus_alt | lade_ausschluss())
        # Kamera-Umhängungen zusammenführen
        pos_alt = lade_positionen(quelle / "kamera.json")
        if pos_alt:
            pos = {p["seit"]: p for p in pos_alt + lade_positionen()}
            speichere_positionen(list(pos.values()))
        # 4. Aufräumen: die übernommenen Dateien und leere Ordner entfernen, damit kein
        #    Ordner mit veraltetem Zeitraum im Namen übrig bleibt. Liegt noch etwas anderes
        #    darin (z. B. von Hand abgelegt), bleibt der Ordner erhalten, bekommt aber den
        #    Zusatz „(fortgesetzt am …)“.
        for datei in ("messungen.csv", "status.json", "kamera.json", "ausgeschlossen.json"):
            (quelle / datei).unlink(missing_ok=True)
        heute = datum_text(date.today().isoformat(), cfg["datumsformat"])
        for ordner in (quelle, unter):
            if ordner.is_dir():
                for d in sorted(ordner.rglob("*"), reverse=True):
                    if d.is_dir() and not any(d.iterdir()):
                        d.rmdir()
                if not any(ordner.iterdir()):
                    ordner.rmdir()
                else:
                    rest = freier_name(ordner.with_name(f"{ordner.name} (fortgesetzt am {heute})"))
                    ordner.rename(rest)
                    melde(f"Ordner „{ordner.name}“ war nicht leer – umbenannt in „{rest.name}“")
    melde(f"Grow „{name}“ fortgesetzt: {len(alt)} alte + {len(neu)} neue Messungen, "
          f"{zurueck} Tagesfotos zurückgeholt")


def csv_export(ordner):
    """messungen.csv eines Grows plus Kamera-Position und umgerechnete Fläche."""
    pfad = ordner / "messungen.csv"
    if not pfad.exists():
        return b""
    with pfad.open(newline="") as f:
        zeilen = list(csv.DictReader(f))
    korrigiere(zeilen, lade_positionen(ordner / "kamera.json"), lade_ausschluss(ordner / "ausgeschlossen.json"))
    puffer = io.StringIO()
    wr = csv.writer(puffer)
    wr.writerow(FELDER + ["kamera_position", "flaeche_umgerechnet", "ausgeschlossen"])
    for z in zeilen:
        wr.writerow([z[k] for k in FELDER] + [z["position"],
                    "" if z["wert"] is None else f"{z['wert']:.4f}", int(z["ausgeschlossen"])])
    return puffer.getvalue().encode()


def fruehere_grows():
    if not P().grows.is_dir():
        return []
    erg = []
    for d in sorted(P().grows.iterdir()):
        csvd = d / "messungen.csv"
        if d.is_dir() and csvd.exists():
            with csvd.open(newline="") as f:
                zeilen = list(csv.DictReader(f))
            erg.append({"name": d.name, "messungen": len(zeilen),
                        "tage": len({z["zeit"][:10] for z in zeilen})})
    return erg


def aufnahme_schleife(pf):
    _aktuell.set(pf)
    log_laden(pf.log, pf.logdatei)
    kontrolle = nur_planen = nach_pause = False
    while True:
        pause = pause_info()
        if pause:
            nach_pause = True
            P().nur_planen = False
            # Kamera wird gerade umgehängt: nicht fotografieren. Wer das Abschließen
            # vergisst, bekommt es nach PAUSE_MAX_MIN automatisch erledigt.
            alter = (datetime.now() - datetime.fromisoformat(pause["seit"])).total_seconds()
            if alter >= PAUSE_MAX_MIN * 60 and not pause.get("einrichten"):
                try:
                    umhaengen_fertig(automatisch=True)
                except Exception as e:
                    melde(f"Fehler beim automatischen Abschließen: {e}")
            else:
                P().jetzt_foto.wait(30)
                P().jetzt_foto.clear()
                continue
        else:
            cfg = lade_config()
            # Nach einer Pause hat „Fertig“ die Fotos schon gemacht (bzw. „Abbrechen“ braucht
            # keins) – also kein Extra-Foto außer der Reihe, nur den Plan neu berechnen.
            if kontrolle or not (nur_planen or nach_pause or im_dunkeln(cfg, datetime.now())):
                try:
                    eine_runde()
                    if kontrolle:
                        licht_kontrolle(cfg)
                except Exception as e:
                    melde(f"Fehler beim Foto: {e}")
            nach_pause = False
        cfg = lade_config()
        # auf festes Raster legen (z. B. :00 und :30), damit die Zeiten jeden Tag gleich sind.
        # Antwortet die Kamera nicht, alle 5 Minuten neu versuchen, damit die Lücke klein bleibt.
        # Mit Schaltzeiten: im Dunkeln kein Foto, dafür ein Kontrollfoto kurz nach dem Einschalten.
        iv = max(1, int(cfg["intervall_minuten"])) * 60
        if erreichbarkeit().get("fehler_seit"):
            iv = min(iv, 300)
        jetzt = time.time()
        ziel = jetzt + iv - (jetzt % iv)
        for _ in range(2000):
            if not im_dunkeln(cfg, datetime.fromtimestamp(ziel)):
                break
            ziel += iv
        k = naechste_kontrolle(cfg, datetime.now())
        kontrolle = bool(k) and k.timestamp() <= ziel
        if kontrolle:
            ziel = k.timestamp()
        P().jetzt_foto.wait(max(0, ziel - time.time()))
        nur_planen = P().nur_planen
        P().nur_planen = False
        if P().jetzt_foto.is_set():      # vorzeitig geweckt (z. B. neuer Grow) → normales Foto
            kontrolle = False
        P().jetzt_foto.clear()


# ---------------------------------------------------------------- Weboberfläche
HELL = ("--bg:#f4f6f2;--karte:#fff;--text:#1d2a1d;--leise:#667;--linie:#e3e7e0;--kopf:#2f5d34;"
        "--kopf-link:#cfe8cf;--akzent:#2f5d34;--punkt:#9cc79f;--plus:#23802f;--minus:#b3261e;"
        "--balken:#3f8f47;--balken-neg:#c0504d;--achse:#999;--feld:#fff;--schatten:#0002;--gefahr:#b3261e")
DUNKEL = ("--bg:#111611;--karte:#1b221b;--text:#e2ece2;--leise:#9aa89a;--linie:#2c372c;--kopf:#1d3a21;"
          "--kopf-link:#a9d8ad;--akzent:#4f9a57;--punkt:#62a069;--plus:#72d27d;--minus:#ff8a80;"
          "--balken:#58b062;--balken-neg:#e07470;--achse:#5c6b5c;--feld:#232c23;--schatten:#0008;--gefahr:#d9534f")
CSS = f"""
:root{{{HELL};color-scheme:light}}
html[data-thema=dunkel]{{{DUNKEL};color-scheme:dark}}
@media(prefers-color-scheme:dark){{html[data-thema=auto]{{{DUNKEL};color-scheme:dark}}}}
body{{font-family:system-ui,sans-serif;margin:0;background:var(--bg);color:var(--text)}}
header{{background:var(--kopf);color:#fff;padding:14px 24px;display:flex;align-items:baseline;gap:20px;flex-wrap:wrap}}
header h1{{margin:0;font-size:22px}} header a{{color:var(--kopf-link)}}
header select{{margin-left:auto;background:transparent;color:#fff;border:1px solid var(--kopf-link);border-radius:6px;padding:4px 6px}}
header select option{{color:#000}}
main{{max-width:1150px;margin:auto;padding:20px;display:grid;grid-template-columns:minmax(0,1fr);gap:20px}}
.karte{{background:var(--karte);border-radius:10px;padding:18px;box-shadow:0 1px 3px var(--schatten)}}
.reihe{{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:14px}}
.zahl{{font-size:34px;font-weight:700}} .klein{{color:var(--leise);font-size:13px}}
.plus{{color:var(--plus)}} .minus{{color:var(--minus)}}
a{{color:var(--plus)}}
table{{border-collapse:collapse;width:100%}} td,th{{padding:6px 10px;border-bottom:1px solid var(--linie);text-align:right}}
td:first-child,th:first-child{{text-align:left}}
img.foto{{width:100%;border-radius:8px}}
.zwei{{display:grid;grid-template-columns:1fr 1fr;gap:20px}} @media(max-width:800px){{.zwei{{grid-template-columns:1fr}}}}
button,input[type=submit]{{background:var(--akzent);color:#fff;border:0;border-radius:6px;padding:8px 14px;cursor:pointer}}
button.gefahr{{background:var(--gefahr)}}
label{{display:block;margin:8px 0 2px;font-size:14px}}
input[type=text],input[type=number]{{width:100%;padding:6px;box-sizing:border-box;background:var(--feld);color:var(--text);border:1px solid var(--linie);border-radius:4px}}
pre{{font-size:12px;max-height:220px;overflow:auto;background:var(--bg);padding:8px}}
svg .leise{{fill:var(--leise)}} svg .text{{fill:var(--text)}}
"""


def seite(titel, inhalt, nachladen=False):
    """Gemeinsamer Rahmen aller Seiten inkl. Hell/Dunkel-Auswahl (im Browser gespeichert).
    Auf Pflanzenseiten bekommen alle Links/Formulare die Adresse der Pflanze vorangestellt."""
    neu = "<script>setTimeout(()=>location.reload(),300000)</script>" if nachladen else ""
    pf = _aktuell.get()
    if pf:
        inhalt = ausfall_hinweis() + pause_hinweis() + warn_hinweis() + inhalt
        inhalt = re.sub(r'(href|action|src)="/(?!/)', lambda m: f'{m.group(1)}="{pf.basis}/', inhalt)
        name = html.escape(lade_config()["name"])
        menue = (f'<a href="/">Alle Pflanzen</a><b>{name}</b><a href="{pf.basis}/">Übersicht</a>'
                 f'<a href="{pf.basis}/einstellungen">Einstellungen</a>')
        titel = f"{name} – {titel}"
    else:
        menue = '<a href="/">Alle Pflanzen</a>'
    return f"""<!DOCTYPE html><html lang="de" data-thema="auto"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<script>document.documentElement.dataset.thema=localStorage.getItem("planty-thema")||"auto"</script>
<title>{titel}</title><style>{CSS}</style></head><body>
<header><h1>🌱 Planty healthcare</h1>{menue}
<select id="thema" title="Darstellung" onchange="localStorage.setItem('planty-thema',this.value);document.documentElement.dataset.thema=this.value">
<option value="auto">◐ Automatisch</option><option value="hell">☀ Hell</option><option value="dunkel">☾ Dunkel</option></select></header>
<script>document.getElementById("thema").value=document.documentElement.dataset.thema</script>
<main>{inhalt}</main>{neu}</body></html>"""


def ausfall_hinweis():
    ausfall = kamera_ausfall()
    if not ausfall:
        return ""
    seit, minuten, fehler = ausfall
    c = lade_config()
    dauer = f"{minuten / 60:.1f} Std." if minuten >= 120 else f"{minuten:.0f} Min."
    return f"""<div class="karte" style="border:3px solid var(--gefahr)">
<h3 style="margin-top:0">⚠ Kamera nicht erreichbar – seit {seit:%d.%m. %H:%M} ({dauer})</h3>
<p>Seitdem gibt es keine neuen Fotos und Messwerte. Planty versucht es alle 5 Minuten weiter und
macht automatisch weiter, sobald die Kamera wieder antwortet.</p>
<p>Prüfen: Hat die Kamera Strom? Ist sie im WLAN (<a href="{html.escape(c["kamera_url"])}" target="_blank">{html.escape(c["kamera_url"])}</a>
öffnen)? Hilft nichts, die Kamera kurz vom Strom trennen und wieder anstecken.</p>
<p class="klein">Letzte Fehlermeldung: {html.escape(fehler)}</p></div>"""


def warn_hinweis():
    offen = offene_warnungen()
    if not offen:
        return ""
    teile = []
    for w in reversed(offen):
        foto = ""
        if w.get("foto") and (P().fotos / w["foto"]).exists():
            q = urllib.parse.quote(w["foto"])
            foto = (f'<a href="/overlay?f={q}" target="_blank"><img src="/overlay?f={q}" '
                    f'style="width:160px;border-radius:6px;float:right;margin-left:12px"></a>')
        nicht_werten = ""
        if w["art"] == "sprung" and w.get("foto_zeit"):
            nicht_werten = (f'<form method="post" action="/werten" style="margin:0;display:inline">'
                            f'<input type="hidden" name="zeit" value="{html.escape(w["foto_zeit"])}">'
                            f'<input type="hidden" name="werten" value="0">'
                            f'<button class="gefahr">Foto nicht werten</button></form> ')
        teile.append(f"""<div class="karte" style="border:3px solid #e69500;overflow:auto">{foto}
<h3 style="margin-top:0">⚠ {html.escape(w["titel"])}</h3>
<p>{html.escape(w["text"])}</p>
<p class="klein">{w["zeit"].replace("T", " ")[:16]}</p>
{nicht_werten}<form method="post" action="/warnung/ok" style="margin:0;display:inline">
<input type="hidden" name="id" value="{w["id"]}"><button>OK, gesehen</button></form></div>""")
    return "".join(teile)


def pause_hinweis():
    pause = pause_info()
    if not pause:
        return ""
    c = lade_config()
    seit = datetime.fromisoformat(pause["seit"])
    ende = seit + timedelta(minutes=PAUSE_MAX_MIN)
    roi_gesetzt = c["roi"] != [0.0, 0.0, 1.0, 1.0]
    if pause.get("einrichten"):
        kurl = html.escape(c["kamera_url"])
        return f"""<div class="karte" style="border:3px solid var(--akzent)">
<h3 style="margin-top:0">🆕 Kamera einrichten – gemessen wird erst nach „Fertig“</h3>
<p>Hänge die Kamera <b>gerade von oben</b> über die Pflanze, sodass die ganze Pflanze mit etwas Rand im Bild ist.
Prüfe das im Livebild: <a href="{kurl}" target="_blank">{kurl}</a> (dort „Start Stream“).
Wenn alles passt, auf <b>Fertig</b> drücken – dann macht Planty das erste Foto und misst ab jetzt automatisch.</p>
<form method="post" action="/umhaengen/fertig" style="margin:0"><button>Fertig – Kamera ausgerichtet</button></form>
</div>"""
    return f"""<div class="karte" style="border:3px solid var(--gefahr)">
<h3 style="margin-top:0">📷 Kamera wird umgehängt – automatische Aufnahme pausiert seit {seit:%H:%M}</h3>
<p>Kamera jetzt umhängen und ausrichten (Livebild: <a href="{html.escape(c["kamera_url"])}" target="_blank">{html.escape(c["kamera_url"])}</a>).
Wenn sie hängt, hier auf <b>Fertig</b> drücken. Planty macht dann {SERIE} Fotos von der neuen Position und misst den Maßstab neu ein.</p>
<form method="post" action="/umhaengen/fertig">
<label>Notiz (optional), z. B. „20 cm höher gehängt“</label>
<input type="text" name="notiz" maxlength="200">
<label><input type="checkbox" name="roi_zuruecksetzen" {"checked" if roi_gesetzt else ""}>
 Messbereich auf ganzes Bild zurücksetzen{" (aktuell gesetzt)" if roi_gesetzt else ""}</label>
<p><button>Fertig – Kamera umgehängt</button></p></form>
<form method="post" action="/umhaengen/abbrechen" style="margin:0"
 onsubmit="return confirm('Kamera wurde nicht umgehängt – Aufnahme einfach fortsetzen?')">
<button class="gefahr">Abbrechen – nicht umgehängt</button>
<span class="klein">Wird bis {ende:%H:%M} nicht auf Fertig gedrückt, schließt Planty das Umhängen automatisch ab.</span></form>
</div>"""


def svg_diagramme(tage, messungen, infos=()):
    """Zwei SVG-Diagramme: Blattfläche (Messpunkte + Tagesmedian) und Wachstum/Tag."""
    W, H, L, R, O, U = 1060, 260, 55, 15, 15, 30
    pw, ph = W - L - R, H - O - U
    punkte = [(datetime.fromisoformat(m["zeit"]), m["wert"])
              for m in messungen if m["zaehlt"]]
    if not punkte:
        return "<p>Noch keine Messungen.</p>"
    t0, t1 = punkte[0][0], punkte[-1][0]
    span = max(1, (t1 - t0).total_seconds())
    ymax = max(p[1] for p in punkte) * 1.1 or 1

    def X(t):
        return L + (t - t0).total_seconds() / span * pw

    def Y(v, mx=ymax):
        return O + ph - v / mx * ph

    teile = [f'<svg viewBox="0 0 {W} {H}" width="100%" style="font-size:11px">']
    for k in range(5):
        v = ymax * k / 4
        teile.append(f'<line x1="{L}" x2="{W-R}" y1="{Y(v):.1f}" y2="{Y(v):.1f}" style="stroke:var(--linie)"/>'
                     f'<text x="{L-6}" y="{Y(v)+4:.1f}" text-anchor="end" class="leise">{v:.1f}%</text>')
    for info in infos[1:]:      # Kamera umgehängt: gestrichelte Linie
        x = X(datetime.fromisoformat(info["seit"]))
        if L <= x <= W - R:
            teile.append(f'<line x1="{x:.1f}" x2="{x:.1f}" y1="{O}" y2="{O+ph}" style="stroke:var(--leise)" '
                         f'stroke-dasharray="4 4"><title>Kamera umgehängt {info["seit"].replace("T", " ")}'
                         f'{" – " + html.escape(info["notiz"]) if info["notiz"] else ""}</title></line>'
                         f'<text x="{x+4:.1f}" y="{O+12}" class="leise">📷 {info["nr"]}</text>')
    for p in punkte:
        teile.append(f'<circle cx="{X(p[0]):.1f}" cy="{Y(p[1]):.1f}" r="2" style="fill:var(--punkt)"/>')
    med = [(datetime.fromisoformat(t["tag"] + "T12:00:00"), t["flaeche"]) for t in tage]
    if len(med) > 1:
        teile.append('<polyline fill="none" style="stroke:var(--akzent)" stroke-width="2.5" points="' +
                     " ".join(f"{X(t):.1f},{Y(v):.1f}" for t, v in med) + '"/>')
    schritt = max(1, len(tage) // 12)
    for t in tage[::schritt]:
        x = X(datetime.fromisoformat(t["tag"] + "T12:00:00"))
        if L <= x <= W - R:
            teile.append(f'<text x="{x:.1f}" y="{H-8}" text-anchor="middle" class="leise">{t["tag"][5:]}</text>')
    teile.append(f'<text x="{L}" y="{O-3}" class="leise">Blattfläche (Anteil am Bild{", umgerechnet auf Kamera-Position 1" if len(infos) > 1 else ""}) – Punkte: Einzelfotos, Linie: Tagesmedian{", 📷 = Kamera umgehängt" if len(infos) > 1 else ""}</text></svg>')

    # Wachstum pro Tag als Balken
    wt = [t for t in tage if t["wachstum"] is not None]
    if wt:
        oben = max(0, max(t["wachstum"] for t in wt)) * 1.15
        unten = min(0, min(t["wachstum"] for t in wt)) * 1.15
        bereich = (oben - unten) or 1
        null = O + oben / bereich * ph
        bw = pw / len(wt)
        teile.append(f'<svg viewBox="0 0 {W} {H}" width="100%" style="font-size:11px">')
        teile.append(f'<line x1="{L}" x2="{W-R}" y1="{null:.1f}" y2="{null:.1f}" style="stroke:var(--achse)"/>')
        for v in (oben, unten):
            if v:
                y = null - v / bereich * ph
                teile.append(f'<text x="{L-6}" y="{y+4:.1f}" text-anchor="end" class="leise">{v:+.0f}%</text>')
        for i, t in enumerate(wt):
            h_ = t["wachstum"] / bereich * ph
            x = L + i * bw + bw * 0.15
            farbe = "var(--balken)" if h_ >= 0 else "var(--balken-neg)"
            teile.append(f'<rect x="{x:.1f}" y="{min(null, null-h_):.1f}" width="{bw*0.7:.1f}" '
                         f'height="{abs(h_):.1f}" style="fill:{farbe}"><title>{t["tag"]}: {t["wachstum"]:+.1f} %</title></rect>')
            if len(wt) <= 31:
                teile.append(f'<text x="{x+bw*0.35:.1f}" y="{(null-h_-4) if h_>=0 else (null-h_+12):.1f}" '
                             f'text-anchor="middle" class="text">{t["wachstum"]:+.0f}</text>')
            if i % max(1, len(wt) // 12) == 0:
                teile.append(f'<text x="{x+bw*0.35:.1f}" y="{H-8}" text-anchor="middle" class="leise">{t["tag"][5:]}</text>')
        teile.append(f'<text x="{L}" y="{O-3}" class="leise">Wachstum pro Tag in % (Tagesmedian gegenüber Vortag)</text></svg>')
    return "".join(teile)


def seite_start():
    cfg = lade_config()
    messungen = lese_messungen()
    infos = korrigiere(messungen)
    tage = tageswerte(messungen)
    umgehaengt = {i["seit"][:10] for i in infos[1:]}
    letzte = messungen[-1] if messungen else None
    heute = tage[-1] if tage else None
    gemessen = [t for t in tage if t["wachstum"] is not None]
    schnitt = None
    if len(tage) >= 2 and tage[0]["flaeche"] > 0:
        n = (date.fromisoformat(tage[-1]["tag"]) - date.fromisoformat(tage[0]["tag"])).days
        schnitt = ((tage[-1]["flaeche"] / tage[0]["flaeche"]) ** (1 / n) - 1) * 100
        gesamt = (tage[-1]["flaeche"] / tage[0]["flaeche"] - 1) * 100

    def pct(v):
        if v is None:
            return "–"
        return f'<span class="{"plus" if v >= 0 else "minus"}">{v:+.1f} %</span>'

    kacheln = [
        ("Wachstum heute", pct(heute["wachstum"]) if heute else "–",
         ("erster Messtag – Wachstum ab morgen" if heute and len(tage) == 1
          else "vorläufig – bis jetzt vs. gestern bis zur gleichen Uhrzeit" if heute and heute["laeuft"]
          else "Tagesmedian vs. Vortag") + (f" ({heute['anzahl']} Fotos)" if heute else "")),
        ("Ø pro Tag", pct(schnitt), f"seit {tage[0]['tag']}" if tage else ""),
        ("Gesamt", pct(gesamt) if schnitt is not None else "–", "seit Messbeginn"),
        ("Blattfläche", f"{heute['flaeche']:.2f} %" if heute else "–",
         f"umgerechnet auf Kamera-Position 1 (jetzt Position {len(infos)})" if len(infos) > 1 else "Anteil am Bild"),
    ]
    k_html = "".join(f'<div><div class="klein">{a}</div><div class="zahl">{b}</div>'
                     f'<div class="klein">{c}</div></div>' for a, b, c in kacheln)

    zeilen = "".join(
        f'<tr><td>{t["tag"]}{" (läuft)" if t["laeuft"] else ""}{" 📷" if t["tag"] in umgehaengt else ""}</td><td>{t["flaeche"]:.2f} %</td><td>{pct(t["wachstum"])}</td>'
        f'<td>{t["anzahl"]}</td></tr>' for t in reversed(tage))
    foto = ""
    if letzte:
        q = urllib.parse.quote(letzte["datei"])
        aus = letzte["ausgeschlossen"]
        foto = (f'<div class="zwei"><div><div class="klein">Letztes Foto {letzte["zeit"].replace("T", " ")}'
                f' – Helligkeit {letzte["helligkeit"]}{" – <b>wird nicht gewertet</b>" if aus else ""}</div>'
                f'<img class="foto" src="/foto?f={q}"></div>'
                f'<div><div class="klein">Erkannte Pflanze (magenta), gelbe Blattteile (orange) – so wird gemessen</div>'
                f'<img class="foto" src="/overlay?f={q}"></div></div>'
                f'<form method="post" action="/werten" style="margin:8px 0 0">'
                f'<input type="hidden" name="zeit" value="{html.escape(letzte["zeit"])}">'
                f'<input type="hidden" name="werten" value="{1 if aus else 0}">'
                f'<button class="{"" if aus else "gefahr"}" title="Z. B. wenn eine Hand im Bild ist oder die Kamera '
                f'nicht auf die Pflanze zeigt. Foto und Rohwert bleiben erhalten.">'
                f'{"Foto wieder werten" if aus else "Dieses Foto nicht werten"}</button></form>')
    return seite("Übersicht", f"""
<div class="karte reihe">{k_html}</div>
<div class="karte">{svg_diagramme(tage, messungen, infos)}</div>
<div class="karte">{foto}
<div style="margin-top:12px;display:flex;gap:10px;align-items:center;flex-wrap:wrap">
<form method="post" action="/jetzt" style="margin:0"><button>Jetzt ein Foto machen</button></form>
<a href="/umhaengen"><button type="button">📷 Kamera umhängen</button></a>
<span class="klein">nächstes Foto automatisch alle {cfg["intervall_minuten"]} Min.</span></div></div>
<div class="karte"><h3 style="margin-top:0">Tage</h3><table><tr><th>Tag</th><th>Blattfläche</th>
<th>Wachstum</th><th>Fotos</th></tr>{zeilen}</table></div>
<div class="karte"><h3 style="margin-top:0">Protokoll</h3>
<p class="klein">Vollständig in <code>daten/pflanzen/{P().id}/planty.log</code>, Warnungen in <code>warnungen.json</code> – alle Messwerte als Tabelle:
<a href="/daten.csv" download="planty-messungen.csv">messungen.csv herunterladen</a></p><pre>{html.escape(chr(10).join(reversed(P().log)))}</pre></div>
""", nachladen=True)


def seite_umhaengen():
    c = lade_config()
    infos = korrigiere(lese_messungen())
    roi_gesetzt = c["roi"] != [0.0, 0.0, 1.0, 1.0]
    liste = "".join(
        f'<tr><td>📷 {i["nr"]}</td><td>{i["seit"].replace("T", " ") if i["seit"] else "Messbeginn"}</td>'
        f'<td>×{i["faktor"]:.3f}</td><td>{html.escape(i["notiz"])}</td></tr>' for i in infos)
    tabelle = f"""<h4>Kamera-Positionen in diesem Grow</h4>
<table><tr><th>Position</th><th>seit</th><th>Maßstab</th><th>Notiz</th></tr>{liste}</table>
<p class="klein">Maßstab: damit werden die Werte dieser Position multipliziert, um sie mit Position 1 vergleichbar zu machen.</p>"""
    if pause_info():   # Schritt 2 steht im Hinweis oben auf der Seite
        return seite("Kamera umhängen", f'<div class="karte">{tabelle}</div>')
    return seite("Kamera umhängen", f"""<div class="karte">
<h3 style="margin-top:0">📷 Kamera umhängen</h3>
<p>Wenn die Pflanze wächst, muss die Kamera irgendwann höher oder woanders hin. Danach wirkt die Pflanze
im Bild kleiner oder größer, und die Kurve würde springen. So läuft der Grow einfach weiter:</p>
<ol><li><b>Bevor du die Kamera anfasst</b>, hier auf <b>Umhängen starten</b> drücken. Planty macht {SERIE} Fotos
von der alten Position und pausiert die automatische Aufnahme.</li>
<li>Kamera umhängen und ausrichten.</li>
<li>Auf <b>Fertig – Kamera umgehängt</b> drücken (erscheint dann oben auf jeder Seite). Planty macht {SERIE} Fotos
von der neuen Position, vergleicht vorher und nachher und rechnet ab jetzt alle Werte auf denselben Maßstab um.</li></ol>
<p class="klein">Die Originalwerte bleiben in <code>messungen.csv</code> erhalten. Das Umhängen wird im Protokoll
und im Diagramm (📷) vermerkt. Vergisst du „Fertig“, schließt Planty nach {PAUSE_MAX_MIN // 60} Stunden automatisch ab.
Ist das Licht aus, wird mit den nächsten hellen Fotos eingemessen.</p>
<form method="post" action="/umhaengen/start" style="margin:0">
<p><button>Umhängen starten</button> <a href="/">Abbrechen</a></p></form>
{tabelle}
</div>""")


def seite_einstellungen(meldung=""):
    c = lade_config()
    e = html.escape

    def feld(name, titel, wert, typ="text", extra=""):
        return (f'<label>{titel}</label><input type="{typ}" name="{name}" '
                f'value="{e(str(wert))}" {extra}>')
    roi = ",".join(f"{v:g}" for v in c["roi"])
    anzahl_jetzt = len(lese_messungen())
    grows = "".join(
        f'<tr><td>{e(g["name"])}</td><td>{g["tage"]}</td><td>{g["messungen"]}</td>'
        f'<td><a href="/grow.csv?name={urllib.parse.quote(g["name"])}" download="{e(g["name"])}.csv">CSV</a></td>'
        f'<td><form method="post" action="/fortsetzen" style="margin:0" '
        f'onsubmit="return confirm(\'Diesen Grow wieder aufnehmen und weiterlaufen lassen? '
        f'Die {anzahl_jetzt} Messungen der aktuellen Messreihe werden angehängt.\')">'
        f'<input type="hidden" name="name" value="{e(g["name"])}"><button>Fortsetzen</button></form></td></tr>'
        for g in fruehere_grows())
    fmt_opt = "".join(f'<option value="{k}"{" selected" if c["datumsformat"] == k else ""}>{v}</option>'
                      for k, v in DATUMSFORMATE.items())
    return seite("Einstellungen", f"""<div class="karte"><p><b>{e(meldung)}</b></p>
<form method="post" action="/einstellungen">
{feld("name", "Name der Pflanze", c["name"])}
{feld("archiv_ordner", "Ordner für die Tagesfotos (ein Foto pro Tag)", c["archiv_ordner"])}
{feld("archiv_uhrzeit", "Uhrzeit des Tagesfotos (das nächstliegende Foto wird behalten)", c["archiv_uhrzeit"])}
{feld("intervall_minuten", "Foto alle … Minuten", c["intervall_minuten"], "number", 'min="5"')}
{feld("kamera_url", "Kamera-Adresse", c["kamera_url"])}
{feld("roi", "Messbereich x1,y1,x2,y2 (0–1, z. B. 0.1,0,1,1 schneidet links 10 % ab)", roi)}
{feld("gruen_schwelle", "Grün-Schwelle (kleiner = mehr wird als Pflanze erkannt)", c["gruen_schwelle"], "number", 'step="0.01"')}
{feld("min_helligkeit", "Mindesthelligkeit (darunter = Licht aus, keine Messung)", c["min_helligkeit"], "number")}
{feld("kamera_warnung_minuten", "Warnung, wenn die Kamera so viele Minuten nicht antwortet", c["kamera_warnung_minuten"], "number", 'min="10"')}
<div class="zwei"><div>{feld("licht_an", "Licht an um (HH:MM, leer = unbekannt)", c["licht_an"], "text", 'placeholder="z. B. 06:00"')}</div>
<div>{feld("licht_aus", "Licht aus um (HH:MM)", c["licht_aus"], "text", 'placeholder="z. B. 00:00"')}</div></div>
<p class="klein">Mit Schaltzeiten macht Planty im Dunkeln keine Fotos und prüft {LICHT_KONTROLLE} Minuten nach dem Einschalten,
ob das Licht an ist – und ob es so hell und gleichmäßig ist wie am Vortag (z. B. eine von mehreren Lampen aus).</p>
{feld("licht_warnung_stunden", "Warnung, wenn das Licht länger aus ist als … Stunden (0 = keine)", c["licht_warnung_stunden"], "number", 'min="0" step="0.5"')}
{feld("gelb_warnung_prozent", "Warnung, wenn mehr als … % der Pflanze gelb sind (0 = keine)", c["gelb_warnung_prozent"], "number", 'min="0"')}
{feld("sprung_warnung_prozent", "Warnung, wenn die Blattfläche von Foto zu Foto um mehr als … % springt (0 = keine)", c["sprung_warnung_prozent"], "number", 'min="0"')}
<label><input type="checkbox" name="nur_groesste_pflanze" {"checked" if c["nur_groesste_pflanze"] else ""}>
 Nur die größte grüne Fläche messen (Nachbarpflanzen ignorieren)</label>
<label><input type="checkbox" name="gelb_ausblenden" {"checked" if c["gelb_ausblenden"] else ""}>
 Gelbes nicht als Pflanze zählen (Gelbtafeln, Etiketten) – danach „Alle Fotos neu messen“</label>
<p><input type="submit" value="Speichern"></p></form>
<form method="post" action="/neuberechnen"><button>Alle Fotos mit diesen Einstellungen neu messen</button></form>
<p class="klein">Nach Änderungen an Messbereich oder Schwelle neu messen, sonst passen alte und neue Werte nicht zusammen.
Das Ergebnis siehst du im Overlay auf der Übersicht.</p></div>
<div class="karte"><h3 style="margin-top:0">Neuer Grow</h3>
<p>Beginnt eine neue Messreihe, z. B. für eine neue Pflanze. <b>Es wird nichts gelöscht:</b>
alle Messwerte und Fotos des bisherigen Grows werden in <code>daten/grows/&lt;Name&gt;</code> gesichert,
die Tagesfotos kommen in einen Unterordner <code>&lt;Name&gt;</code> im Tagesfoto-Ordner.</p>
<form method="post" action="/neuergrow" onsubmit="return confirm('Bisherigen Grow sichern und neue Messreihe beginnen?')">
<label>Name für den bisherigen Grow – der Zeitraum wird automatisch angehängt,
z. B. „Sämling Nr. 1 – 2026-12-03 bis 2027-02-15“ (leer = „Grow – …“)</label>
<input type="text" name="name" placeholder="z. B. Sämling Nr. 1">
<label>Datumsformat im Ordnernamen</label>
<select name="datumsformat" style="padding:6px;background:var(--feld);color:var(--text);border:1px solid var(--linie);border-radius:4px">{fmt_opt}</select>
<p><button class="gefahr">Grow abschließen und neu starten</button></p></form>
{"<h4>Frühere Grows</h4><table><tr><th>Name</th><th>Tage</th><th>Messungen</th><th></th><th></th></tr>" + grows + "</table>" if grows else ""}
{"""<p class="klein"><b>Aus Versehen abgeschlossen?</b> „Fortsetzen“ holt den Grow mit allen Messwerten und Fotos zurück
und lässt ihn weiterlaufen. Was seit dem Abschluss gemessen wurde, wird angehängt. Läuft gerade eine andere Pflanze,
diese vorher mit „Grow abschließen“ sichern.</p>""" if grows else ""}
</div>
""")


def pflanze_kurz(pf):
    """Kennzahlen einer Pflanze für die Übersicht."""
    token = _aktuell.set(pf)
    try:
        cfg = lade_config()
        messungen = lese_messungen()
        korrigiere(messungen)
        tage = tageswerte(messungen)
        letzte = messungen[-1] if messungen else None
        heute = tage[-1] if tage else None
        hinweis = ""
        pause = pause_info()
        if pause and pause.get("einrichten"):
            hinweis = "🆕 Kamera einrichten – noch keine Messung"
        elif pause:
            hinweis = "📷 Kamera wird gerade umgehängt"
        elif kamera_ausfall():
            hinweis = "⚠ Kamera nicht erreichbar"
        elif offene_warnungen():
            hinweis = "⚠ " + offene_warnungen()[-1]["titel"]
        return {"pf": pf, "name": cfg["name"], "kamera": cfg["kamera_url"], "letzte": letzte,
                "heute": heute, "hinweis": hinweis, "tage": len(tage)}
    finally:
        _aktuell.reset(token)


def seite_alle(meldung=""):
    karten = []
    for pf in PFLANZEN.values():
        k = pflanze_kurz(pf)
        bild = ""
        if k["letzte"]:
            q = urllib.parse.quote(k["letzte"]["datei"])
            bild = f'<img class="foto" src="{pf.basis}/foto?f={q}">'
        w = k["heute"]["wachstum"] if k["heute"] else None
        wachstum = "–" if w is None else f'<span class="{"plus" if w >= 0 else "minus"}">{w:+.1f} %</span>'
        flaeche = f'{k["heute"]["flaeche"]:.2f} %' if k["heute"] else "–"
        karten.append(f"""<a href="{pf.basis}/" style="text-decoration:none;color:inherit">
<div class="karte"><h3 style="margin-top:0">🌱 {html.escape(k["name"])}</h3>{bild}
{f'<p style="color:var(--minus)"><b>{html.escape(k["hinweis"])}</b></p>' if k["hinweis"] else ""}
<div class="reihe" style="margin-top:10px"><div><div class="klein">Wachstum heute</div><div class="zahl" style="font-size:26px">{wachstum}</div></div>
<div><div class="klein">Blattfläche</div><div class="zahl" style="font-size:26px">{flaeche}</div></div></div>
<p class="klein">{html.escape(k["kamera"])} · {k["tage"]} {"Tag" if k["tage"] == 1 else "Tage"} gemessen</p></div></a>""")
    return seite("Alle Pflanzen", f"""
<div style="display:grid;grid-template-columns:repeat(auto-fill,minmax(min(100%,340px),1fr));gap:20px">{"".join(karten)}</div>
<div class="karte"><h3 style="margin-top:0">Pflanze hinzufügen</h3>
<p><b>{html.escape(meldung)}</b></p>
<p>Jede Pflanze braucht ihre eigene Kamera. Fotos, Messwerte, Grows und Tagesfotos werden getrennt gespeichert.</p>
<form method="post" action="/neue_pflanze">
<label>Name</label><input type="text" name="name" maxlength="60" placeholder="z. B. Zelt links">
<label>Kamera-Adresse</label><input type="text" name="kamera_url" placeholder="http://esp32cam2.local">
<p><button>Hinzufügen</button></p></form></div>
<div class="karte"><h3 style="margin-top:0">Protokoll (allgemein)</h3><pre>{html.escape(chr(10).join(reversed(global_log)))}</pre></div>
""", nachladen=True)


def pflanze_anlegen(name, kamera_url):
    if not kamera_url.startswith(("http://", "https://")):
        raise ValueError("Kamera-Adresse bitte mit http:// angeben")
    with config_sperre:
        roh = lade_gesamt()
        vorhanden = {e["id"] for e in roh["pflanzen"]}
        n = 1
        while f"pflanze-{n}" in vorhanden:
            n += 1
        pid = f"pflanze-{n}"
        name = name.strip()[:60] or f"Pflanze {n}"
        roh["pflanzen"].append({"id": pid, "name": name, "kamera_url": kamera_url.rstrip("/")})
        speichere_gesamt(roh)
    # Neue Pflanze startet pausiert, bis die Kamera ausgerichtet ist (sonst misst sie z. B. den Schreibtisch)
    neu = Pflanze(pid)
    neu.pause.write_text(json.dumps({"seit": datetime.now().replace(microsecond=0).isoformat(),
                                     "einrichten": True}))
    pf = pflanze_starten(pid)
    token = _aktuell.set(pf)
    try:
        melde(f"Pflanze „{name}“ angelegt (Kamera {kamera_url})")
    finally:
        _aktuell.reset(token)
    melde(f"Pflanze „{name}“ angelegt ({pid})")
    return pf


def pflanze_starten(pid):
    pf = PFLANZEN[pid] = Pflanze(pid)
    threading.Thread(target=aufnahme_schleife, args=(pf,), daemon=True, name=pid).start()
    return pf


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def senden(self, inhalt, typ="text/html; charset=utf-8", code=200):
        if isinstance(inhalt, str):
            inhalt = inhalt.encode()
        self.send_response(code)
        self.send_header("Content-Type", typ)
        self.send_header("Content-Length", str(len(inhalt)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(inhalt)

    def weiter(self, ziel="/"):
        pf = _aktuell.get()
        if pf and ziel.startswith("/") and not ziel.startswith("/p/"):
            ziel = pf.basis + ziel
        self.send_response(303)
        self.send_header("Location", ziel)
        self.end_headers()

    def foto_pfad(self, q):
        f = urllib.parse.parse_qs(q).get("f", [""])[0]
        pfad = (P().fotos / f).resolve()
        if P().fotos.resolve() not in pfad.parents or not pfad.is_file():
            return None
        return pfad

    def pflanze_waehlen(self):
        """/p/<id>/rest → Pflanze setzen, Pfad ohne Präfix zurückgeben. Sonst None."""
        u = urllib.parse.urlparse(self.path)
        teile = u.path.split("/", 3)
        if len(teile) >= 3 and teile[1] == "p":
            pf = PFLANZEN.get(teile[2])
            if not pf:
                return False
            _aktuell.set(pf)
            return "/" + (teile[3] if len(teile) > 3 else "")
        return None

    def erlaubt(self):
        """Schutz vor fremden Webseiten: Eine Seite im Internet darf Planty nicht über den
        Browser fernsteuern (Formular an 127.0.0.1 schicken) und nicht über einen auf
        127.0.0.1 umgebogenen Namen (DNS-Rebinding) lesen."""
        host = (self.headers.get("Host") or "").rsplit(":", 1)[0].strip("[]").lower()
        eigene = {"localhost", socket.gethostname().lower(), socket.gethostname().lower() + ".local"}
        try:
            ipaddress.ip_address(host)
        except ValueError:
            if host not in eigene:
                return False
        if self.command == "POST":
            herkunft = self.headers.get("Origin")
            if herkunft and urllib.parse.urlparse(herkunft).netloc != self.headers.get("Host"):
                return False
        return True

    def do_GET(self):
        if not self.erlaubt():
            return self.senden("verboten", "text/plain", 403)
        u = urllib.parse.urlparse(self.path)
        pfad = self.pflanze_waehlen()
        if pfad is False:
            return self.senden("Diese Pflanze gibt es nicht.", "text/plain; charset=utf-8", 404)
        if pfad is None:
            if u.path == "/":
                return self.senden(seite_alle())
            return self.senden("nicht gefunden", "text/plain", 404)
        u = u._replace(path=pfad)
        try:
            if u.path == "/":
                self.senden(seite_start())
            elif u.path == "/einstellungen":
                self.senden(seite_einstellungen())
            elif u.path == "/umhaengen":
                self.senden(seite_umhaengen())
            elif u.path in ("/foto", "/overlay"):
                pfad = self.foto_pfad(u.query)
                if not pfad:
                    return self.senden("nicht gefunden", "text/plain", 404)
                daten = pfad.read_bytes() if u.path == "/foto" else overlay(pfad, lade_config())
                self.senden(daten, "image/jpeg")
            elif u.path == "/grow.csv":
                name = urllib.parse.parse_qs(u.query).get("name", [""])[0]
                pfad = (P().grows / name / "messungen.csv").resolve()
                if P().grows.resolve() not in pfad.parents or not pfad.is_file():
                    return self.senden("nicht gefunden", "text/plain", 404)
                self.senden(csv_export(pfad.parent), "text/csv; charset=utf-8")
            elif u.path == "/daten.csv":
                self.senden(csv_export(P().ordner), "text/csv; charset=utf-8")
            else:
                self.senden("nicht gefunden", "text/plain", 404)
        except Exception as e:
            self.senden(f"Fehler: {html.escape(str(e))}", code=500)

    def do_POST(self):
        if not self.erlaubt():
            return self.senden("verboten", "text/plain", 403)
        try:
            self.post()
        except Exception as e:
            try:
                melde(f"Fehler bei {self.path}: {e}")
                self.senden(f"Fehler: {html.escape(str(e))}", "text/plain; charset=utf-8", 500)
            except Exception:
                pass

    def post(self):
        laenge = int(self.headers.get("Content-Length", 0))
        form = urllib.parse.parse_qs(self.rfile.read(laenge).decode())
        wert = lambda k: form.get(k, [""])[0].strip()
        pfad = self.pflanze_waehlen()
        if pfad is False:
            return self.senden("Diese Pflanze gibt es nicht.", "text/plain; charset=utf-8", 404)
        if pfad is None:
            if self.path == "/neue_pflanze":
                try:
                    pf = pflanze_anlegen(wert("name"), wert("kamera_url"))
                    return self.weiter(pf.basis + "/")
                except Exception as e:
                    return self.senden(seite_alle(f"Nicht angelegt: {e}"))
            return self.senden("nicht gefunden", "text/plain", 404)
        self.path = pfad
        if self.path == "/jetzt":
            if not pause_info():
                try:
                    eine_runde()
                except Exception as e:
                    melde(f"Fehler beim Foto: {e}")
            return self.weiter("/")
        if self.path == "/werten":
            if wert("zeit"):
                foto_werten(wert("zeit"), wert("werten") == "1")
            return self.weiter("/")
        if self.path == "/warnung/ok":
            if wert("id").isdigit():
                warnungen_erledigen(None, "gesehen", int(wert("id")))
            return self.weiter("/")
        if self.path == "/umhaengen/start":
            umhaengen_starten()
            return self.weiter("/umhaengen")
        if self.path == "/umhaengen/fertig":
            if pause_info():
                umhaengen_fertig(wert("notiz"), "roi_zuruecksetzen" in form)
            return self.weiter("/")
        if self.path == "/umhaengen/abbrechen":
            umhaengen_abbrechen()
            return self.weiter("/")
        if self.path == "/fortsetzen":
            try:
                grow_fortsetzen(wert("name"))
                return self.senden(seite_einstellungen(f"„{wert('name')}“ läuft wieder weiter."))
            except Exception as e:
                return self.senden(seite_einstellungen(f"Nicht ausgeführt: {e}"))
        if self.path == "/neuergrow":
            try:
                name = neuer_grow(wert("name"), wert("datumsformat"))
                P().jetzt_foto.set()   # neue Messreihe gleich mit einem Foto beginnen
                return self.senden(seite_einstellungen(f"Gesichert als „{name}“ – neue Messreihe läuft."))
            except Exception as e:
                return self.senden(seite_einstellungen(f"Nicht ausgeführt: {e}"))
        if self.path == "/neuberechnen":
            if P().rechnet.locked():
                return self.senden(seite_einstellungen("Neu messen läuft schon – Fortschritt im Protokoll."))
            kontext = contextvars.copy_context()
            threading.Thread(target=kontext.run, args=(neu_berechnen,), daemon=True).start()
            return self.senden(seite_einstellungen(
                "Neu messen läuft im Hintergrund – bei vielen Fotos kann das dauern. "
                "Fortschritt und Ende stehen im Protokoll auf der Übersicht."))
        if self.path == "/einstellungen":
            c = lade_config()
            try:
                roi = [float(v) for v in wert("roi").split(",")]
                if len(roi) != 4 or not (0 <= roi[0] < roi[2] <= 1 and 0 <= roi[1] < roi[3] <= 1):
                    raise ValueError("Messbereich: vier Zahlen 0–1, x1<x2, y1<y2")
                hh, mm = map(int, wert("archiv_uhrzeit").split(":"))
                if not (0 <= hh < 24 and 0 <= mm < 60):
                    raise ValueError("Uhrzeit bitte als HH:MM")
                licht = {}
                for k in ("licht_an", "licht_aus"):
                    v = wert(k)
                    if v:
                        lh, lm = map(int, v.split(":"))
                        if not (0 <= lh < 24 and 0 <= lm < 60):
                            raise ValueError("Schaltzeiten bitte als HH:MM")
                        v = f"{lh:02d}:{lm:02d}"
                    licht[k] = v
                if bool(licht["licht_an"]) != bool(licht["licht_aus"]):
                    raise ValueError("Bitte beide Schaltzeiten eintragen (oder beide leer lassen)")
                kurl = wert("kamera_url").rstrip("/") or STANDARD["kamera_url"]
                if not kurl.startswith(("http://", "https://")):
                    raise ValueError("Kamera-Adresse bitte mit http:// angeben")
                ordner = Path(os.path.expanduser(wert("archiv_ordner")))
                if not ordner.is_absolute():
                    raise ValueError("Ordner bitte als vollständigen Pfad angeben")
                ordner.mkdir(parents=True, exist_ok=True)
                c.update({
                    "name": wert("name")[:60] or c["name"],
                    "archiv_ordner": str(ordner),
                    "archiv_uhrzeit": f"{hh:02d}:{mm:02d}",
                    "intervall_minuten": max(5, int(wert("intervall_minuten"))),
                    "kamera_url": kurl,
                    "roi": roi,
                    "gruen_schwelle": float(wert("gruen_schwelle")),
                    "min_helligkeit": float(wert("min_helligkeit")),
                    "kamera_warnung_minuten": max(10, int(wert("kamera_warnung_minuten"))),
                    "nur_groesste_pflanze": "nur_groesste_pflanze" in form,
                    "gelb_ausblenden": "gelb_ausblenden" in form,
                    "licht_warnung_stunden": max(0.0, float(wert("licht_warnung_stunden") or 0)),
                    "gelb_warnung_prozent": max(0.0, float(wert("gelb_warnung_prozent") or 0)),
                    "sprung_warnung_prozent": max(0.0, float(wert("sprung_warnung_prozent") or 0)),
                    **licht,
                })
                speichere_config(c)
                P().nur_planen = True   # Aufnahmeplan sofort neu berechnen, ohne Foto
                P().jetzt_foto.set()
                melde("Einstellungen gespeichert")
                return self.senden(seite_einstellungen("Gespeichert."))
            except Exception as e:
                return self.senden(seite_einstellungen(f"Nicht gespeichert: {e}"))
        self.senden("nicht gefunden", "text/plain", 404)


def alte_daten_umziehen():
    """Bis Dezember 2026 gab es nur eine Pflanze: Daten lagen direkt in daten/, die
    Einstellungen flach in config.json. Das wird einmalig zu „Pflanze 1“ – nur verschoben."""
    roh = lade_gesamt() if CONFIG.exists() else None
    if roh is not None and "pflanzen" in roh:
        return
    eintrag = {"id": "pflanze-1", "name": "Pflanze 1"}
    neu = {"pflanzen": [eintrag]}
    for k, v in (roh or {}).items():
        (neu if k in STANDARD_GLOBAL else eintrag)[k] = v
    ziel = PFLANZEN_ORDNER / "pflanze-1"
    ziel.mkdir(parents=True, exist_ok=True)
    verschoben = []
    for name in ("messungen.csv", "fotos", "status.json", "ausgeschlossen.json", "kamera.json",
                 "kamera_laufzeit.json", "erreichbar.json", "pause.json", "grows", "planty.log"):
        quelle = DATEN / name
        if quelle.exists() and not (ziel / name).exists():
            shutil.move(str(quelle), str(ziel / name))
            verschoben.append(name)
    speichere_gesamt(neu)
    if verschoben:
        melde(f"Daten auf mehrere Pflanzen umgestellt: {', '.join(verschoben)} → daten/pflanzen/pflanze-1/")


def laeuft_schon(cfg):
    adr = "127.0.0.1" if cfg["web_adresse"] == "0.0.0.0" else cfg["web_adresse"]
    try:
        socket.create_connection((adr, cfg["web_port"]), timeout=1).close()
        return True
    except OSError:
        return False


def oeffnen(cfg):
    """Für die Desktop-Verknüpfung: startet den Dienst, falls er noch nicht läuft,
    und öffnet die Weboberfläche im Browser."""
    import subprocess
    import webbrowser
    if not laeuft_schon(cfg):
        subprocess.Popen([sys.executable, str(Path(__file__).resolve())],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         stdin=subprocess.DEVNULL, start_new_session=True)
        for _ in range(50):
            time.sleep(0.2)
            if laeuft_schon(cfg):
                break
    adr = "localhost" if cfg["web_adresse"] in ("0.0.0.0", "127.0.0.1") else cfg["web_adresse"]
    webbrowser.open(f"http://{adr}:{cfg['web_port']}/")


def main():
    DATEN.mkdir(exist_ok=True)
    cfg = web_config()
    if "--oeffnen" in sys.argv:
        oeffnen(cfg)
        return
    if laeuft_schon(cfg):
        print(f"Planty healthcare läuft schon auf Port {cfg['web_port']}.")
        return
    log_laden(global_log, GLOBAL_LOGDATEI)
    alte_daten_umziehen()
    if not lade_gesamt()["pflanzen"]:
        roh = lade_gesamt()
        roh["pflanzen"] = [{"id": "pflanze-1", "name": "Pflanze 1"}]
        speichere_gesamt(roh)
    if "--einmal" in sys.argv:
        for e in lade_gesamt()["pflanzen"]:
            _aktuell.set(Pflanze(e["id"]))
            eine_runde()
        return
    for e in lade_gesamt()["pflanzen"]:
        pflanze_starten(e["id"])
    srv = ThreadingHTTPServer((cfg["web_adresse"], cfg["web_port"]), Handler)
    melde(f"Weboberfläche: http://{cfg['web_adresse']}:{cfg['web_port']} – "
          f"{len(PFLANZEN)} Pflanze(n): {', '.join(PFLANZEN)}")
    srv.serve_forever()


if __name__ == "__main__":
    main()
