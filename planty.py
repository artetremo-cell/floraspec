#!/usr/bin/env python3
"""Planty healthcare – misst das Wachstum von Pflanzen mit ESP32-Kameras (je Kamera 1–16 Pflanzen).

Läuft als Dienst: macht in festen Abständen ein Foto, zählt die grünen
Pixel (sichtbare Blattfläche von oben), berechnet daraus das Wachstum
pro Tag in % und legt pro Tag ein Foto im Archivordner ab.
Weboberfläche: https://localhost:8090 (Anmeldung mit Benutzername und Passwort)

Nur Python-Standardbibliothek + Pillow (python3-pil).
"""
import csv
import hashlib
import hmac
import html
import html.parser
import http.client
import io
import json
import math
import os
import shutil
import statistics
import struct
import sys
import tempfile
import threading
import time
import contextvars
import copy
import functools
import re
import secrets
import socket
import ssl
import base64
import binascii
import ipaddress
import subprocess
import urllib.error
import urllib.parse
import urllib.request
import warnings
import zipfile
import zlib
from collections import deque
from datetime import date, datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from PIL import Image, ImageChops, ImageFilter, ImageOps, ImageStat

# Bilder über 60 Megapixel nirgends entpacken (Kamera, Tagebuch, Logo, Hintergrund): Eine manipulierte Kamera oder
# Datei mit riesigen Maßen bei winziger Dateigröße („Dekompressionsbombe“) würde sonst Gigabytes Speicher belegen.
Image.MAX_IMAGE_PIXELS = 60_000_000
warnings.simplefilter("error", Image.DecompressionBombWarning)

BASIS = Path(__file__).resolve().parent


def _installiert():
    """installiert.json legt der Windows-Installer neben planty.py (Sprache aus dem Installer). Dann liegen
    die Daten nicht beim Programm (Programmordner ist evtl. schreibgeschützt und wird bei Updates ersetzt)."""
    try:
        return json.loads((BASIS / "installiert.json").read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return None


INSTALLIERT = _installiert()


def _datenort():
    """Wo config.json und daten/ liegen: PLANTY_DATEN (falls gesetzt), bei einer installierten Version der
    Benutzer-Datenordner (Windows: %LOCALAPPDATA%\\Planty healthcare), sonst wie bisher der Programmordner."""
    if os.environ.get("PLANTY_DATEN"):
        return Path(os.environ["PLANTY_DATEN"]).expanduser()
    if INSTALLIERT is None:
        return BASIS
    if os.name == "nt":
        return Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local") / "Planty healthcare"
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share") / "planty-healthcare"


DATENORT = _datenort()
DATENORT.mkdir(parents=True, exist_ok=True)
CONFIG = DATENORT / "config.json"
DATEN = DATENORT / "daten"
# Windows: ohne das öffnet jeder Aufruf eines Hilfsprogramms (esptool, openssl …) kurz ein schwarzes Fenster
OHNE_FENSTER = {"creationflags": 0x08000000} if os.name == "nt" else {}     # CREATE_NO_WINDOW
KAMERA_ORDNER = DATEN / "kameras"     # je Kamera ein Unterordner mit allen Daten
PAUSE_MAX_MIN = 120                # danach wird das Umhängen automatisch abgeschlossen
SERIE = 3                          # Fotos direkt vor und direkt nach dem Umhängen

# Einstellungen je Kamera
STANDARD = {
    "name": "Kamera",               # Name der Kamera bzw. des Platzes, z. B. „Zelt links“
    "kamera_url": "https://planty-cam1.local",
    "kamera_passwort": "",          # Kamera-Passwort (PlantyCam-Firmware ab planty-2, von firmware/kamera.py)
    "kamera_zertifikat": "",        # SHA-256 des Kamera-Zertifikats, beim ersten Kontakt gemerkt
    "belichtung": "auto",           # "auto" (Kamera regelt selbst) oder "manuell" (feste Werte, gleichmäßigere Fotos)
    "helligkeit_korrektur": 0,      # Automatik: -5 (dunkler) … +5 (heller)
    "belichtungszeit": 300,         # manuell: 0–1536 (Belichtungszeit der Kamera)
    "verstaerkung": 0,              # manuell: 0–64 (Verstärkung, macht heller, aber körniger)
    "pflanzen": [{"name": "Pflanze 1"}],   # 1–16 Pflanzen im Bild dieser Kamera (je Grow)
    "grow_laeuft": False,           # False = kein Grow eingerichtet → keine Fotos
    "einrichtung": "",              # "ausrichten" = Einrichtung fast fertig, Pflanzen noch markieren
    "grow_name": "",
    "grow_start": "",
    "intervall_minuten": 30,
    "foto_aufloesung": 15,          # 15 = UXGA 1600x1200 (esp32-camera framesize)
    "archiv_ordner": None,          # None = <Bilder-Ordner>/Planty healthcare/<Name>
    "archiv_uhrzeit": "12:00",      # dieses Tagesfoto kommt ins Archiv (nächstliegendes)
    "gruen_schwelle": 0.06,         # Excess-Green (2g-r-b)/(r+g+b)
    "min_helligkeit": 40,           # dunklere Fotos (Licht aus) werden nicht gemessen
    "roi": [0.0, 0.0, 1.0, 1.0],    # Messbereich x1,y1,x2,y2 als Anteil des Bildes
    "nur_groesste_pflanze": True,   # eine Pflanze ohne Markierung: Nachbarpflanzen / Störflecken ignorieren
    "gelb_ausblenden": True,        # Gelbes (Gelbtafeln, Etiketten) zählt nicht: Grün muss Rot um 10 % übertreffen
    "arbeitsfotos_tage": 0,         # Arbeitsfotos nach so vielen Tagen löschen (1–90, 0 = nie)
    "tagesfotos_tage": 0,           # Tagesfotos im Archivordner nach so vielen Tagen löschen (0 = nie)
    "kamera_warnung_minuten": 60,   # so lange ohne Foto → Warnung oben auf der Seite
    "datumsformat": "iso",          # Ordnername beim Abschluss: "iso" = 2026-12-03, "de" = 03.12.2026
    "standort": "innen",            # "innen" (Zelt, Raum), "gewaechshaus" oder "aussen" (Garten, Balkon – Klimavergleich anfangs aus)
    "licht_art": "kunstlicht",      # "kunstlicht", "tageslicht" (kein Lichtplan) oder "beides" (Lichtplan freiwillig)
    "lampe": "",                    # verwendete Lampe, Freitext (nur zur Info)
    "koordinaten": "",              # "Breite, Länge" – bei Tageslicht: nachts keine Fotos (Sonnenzeiten berechnet)
    "ort": "",                      # Name zu den Koordinaten (nur zur Anzeige, einmalig über OpenStreetMap gesucht)
    "licht_an": "",                 # Lampe an um "HH:MM" (leer = unbekannt)
    "licht_stunden": None,          # Stunden Licht pro Tag, 6–24 (24 = Dauerlicht)
    "licht_aus": "",                # ergibt sich aus an + Stunden (ältere Einstellungen: von Hand)
    "licht_ueberwachen": True,      # Lichtkontrolle nach dem Einschalten + Warnung bei Licht aus in der Lichtphase
    "licht_warnung_stunden": 12,    # nur ohne Lichtplan: Warnung, wenn das Licht länger aus ist (0 = aus)
    "gelb_warnung_prozent": 10,     # Warnung, wenn so viel der Pflanzen gelb ist (0 = aus)
    "sprung_warnung_prozent": 25,   # Warnung, wenn die Blattfläche von Foto zu Foto so stark springt (0 = aus)
    "benachrichtigen": True,        # Warnungen auch als Desktop-Benachrichtigung
    "modus": "pflanzen",            # "pflanzen" (Grow, Wachstum messen) oder "frei" (Freecam: Livebild + Fotos nach Plan)
    "frei_intervall": 60,           # Freecam: alle so viele Minuten ein Foto (0 = keine automatischen Fotos)
    "frei_tage": 0,                 # Freecam: Fotos nach so vielen Tagen löschen (0 = nie)
    "profil": "",                   # Pflanzenprofil (id, siehe lade_profile); "" = automatisch über die Pflanzenart
    "phase": "",                    # Phase im Profil, bei Cannabis "wachstum", "fruehe_bluete", "bluete", "endbluete"
    "klima_vergleich": True,        # Klimawerte mit den Richtwerten der Phase vergleichen
    "klima_warnen": True,           # Kälte-/Hitzewarnung nach den Grenzen des Pflanzenprofils
    "blatt_abweichung": 2.0,        # VPD: Blatt so viel °C kühler als die Luft
    "anzeige_an": False,            # Hygrometer-Anzeige im Bild bei jedem Foto ablesen
    "anzeige_temp": [],             # Rechteck x1,y1,x2,y2 (Anteil des Bildes) um die Temperatur-Ziffern
    "anzeige_rlf": [],              # … um die Luftfeuchte-Ziffern
    "anzeige_drehung": 0,           # Drehung der Anzeige im Bild (0/90/180/270°, beim Speichern erkannt)
    "anzeige_fuer": 0,              # Werte gelten für: 0 = ganzer Grow, sonst Pflanze Nr.
    "brand_an": False,              # Rauch-/Flammenverdacht alle 2 Min. prüfen (aus = keine Prüfbilder)
    "fokus_modus": "aus",           # Kameras mit Fokusmotor (OV5640 AF): "aus", "auto" (täglich scharfstellen), "manuell"
    "fokus_wert": 400,              # Linsenposition 0–1023 (wird vor jedem Foto gesetzt, außer bei „aus“)
    "puffer_an": True,              # Kamera (ab planty-7) fotografiert selbst weiter, wenn Planty nicht erreichbar ist
    "puffer_behalten": False,       # abgeholte Fotos auf der SD-Karte der Kamera lassen (sonst dort löschen)
    "kamera_immer": False,          # Kamera fotografiert immer selbst auf die SD-Karte, Planty holt nur ab
    "bewegung_pruefen": True,       # jedes Foto mit der Referenz vergleichen: Kamera verrutscht → automatisch neu einmessen
    "substrat_rechteck": [],        # Bereich x1,y1,x2,y2 (Anteil des Bildes) mit freier Erde für „feucht/trocken“
    "substrat_nass": [],            # Messwerte, bei denen der Nutzer „ist gerade feucht“ gesagt hat
    "substrat_trocken": [],         # … „ist gerade trocken“
    "substrat_warnen": False,
    "tracker": False,               # Freecam als Tracker: Gelbtafel fotografieren und Schädlinge zählen
    "tracker_fotos_tag": 10,        # so viele Fotos am Tag (bei Befall alle 30 Min.)
    "tracker_schwelle": 3,          # so viele neue Tiere seit „gesehen“ gelten als Befall
    "tracker_laenge_mm": 250,       # lange Seite der Gelbtafel (für die grobe Größe der Tiere)
    "schaedlinge_pruefen": True,    # Pflanzenkameras: Gelbtafel im Bild mitzählen (nur Hinweis in der App)       # Hinweis in der App, wenn die Oberfläche trocken wird (nicht per Telegram)
}
FREI_INTERVALLE = (0, 1, 2, 5, 10, 15, 30, 60, 120, 180, 240, 360, 480, 720, 1440)
FREI_DATEI = re.compile(r"\d{2}-\d{2}-\d{2}(?: \(\d+\))?\.jpg")     # von der Freecam gemachte Fotos
TAG_ORDNER = re.compile(r"\d{4}-\d{2}-\d{2}")
MAX_PFLANZEN = 16                       # mehr lassen sich auf einem Foto kaum noch getrennt erkennen
STANDORTE = ("innen", "gewaechshaus", "aussen")
LICHTARTEN = ("kunstlicht", "tageslicht", "beides")
HERKUNFT = ("", "samen", "steckling")   # je Pflanze: "" = keine Angabe
ART_STANDARD = "Cannabis"               # Pflanzenart, wenn nichts eingetragen ist
CANNABIS_NAMEN = ("cannabis", "hanf", "hemp", "marihuana", "marijuana")   # dann: Photo oder Auto wählbar
CANNABIS_TYPEN = ("", "photo", "auto")
KEIMUNG_MAX_TAGE = 365                  # Saatdatum höchstens so lange zurück
LICHT_MIN_STUNDEN = 6               # Lichtplan von 6/18 bis 24/0 (Dauerlicht)
# je Pflanze (Overlay / Diagramm) – kein Grün (Pflanzen), Orange (gelbe Blätter) oder Gelb (Messbereich);
# ab der 9. Pflanze wiederholen sich die Farben, die Nummer unterscheidet sie
FARBEN = [(255, 0, 255), (0, 190, 255), (255, 60, 60), (60, 100, 255),
          (150, 70, 255), (255, 110, 180), (255, 255, 255), (120, 20, 80)]
FARBEN_CSS = ["#d61fd6", "#0aa2dc", "#e04040", "#4064ff", "#9646ff", "#ff5fae", "#8c97a3", "#8a2a64"]


def pflanzen_farbe(i, css=True):
    """Farbe der Pflanze Nr. i (ab 1)."""
    liste = FARBEN_CSS if css else FARBEN
    return liste[(i - 1) % len(liste)]
ABSCHNITTE = ("kamera", "pflanzen", "licht", "fotos", "belichtung", "aufbewahrung", "warnungen", "erkennung")
EINSTELLUNGEN = tuple(a for a in ABSCHNITTE if a != "warnungen")   # Einstellungsseite je Kamera (Warnungen: /system)
GROB = (200, 150)                   # Raster für zusammenhängende Flächen
SUCHRADIUS = 25                     # so weit (Rasterpunkte) darf eine Markierung neben der Pflanze liegen
LICHT_KONTROLLE = 10                # Minuten nach dem Einschalten: erstes Foto des Tages
# Einstellungen für das ganze Programm
# Alle Bildeinstellungen der früheren Kamera-Webseite (OV3660), die Planty vor jedem Foto setzt:
# (Schlüssel in config.json, Name bei der Kamera, Art, Bereich bzw. Auswahl, Standard der Kamera nach dem Start)
BILD = [
    ("bild_helligkeit", "brightness", "regler", (-3, 3), 1),
    ("bild_kontrast", "contrast", "regler", (-3, 3), 0),
    ("bild_saettigung", "saturation", "regler", (-4, 4), -2),
    ("bild_schaerfe", "sharpness", "regler", (-3, 3), 1),
    ("bild_entrauschen", "denoise", "regler", (0, 8), 0),
    ("bild_qualitaet", "quality", "regler", (4, 63), 10),
    ("bild_nachtmodus", "aec2", "schalter", None, 0),
    ("bild_verstaerkung_max", "gainceiling", "zahl", (0, 511), 248),
    ("bild_weissabgleich", "awb", "schalter", None, 1),
    ("bild_wb_verstaerkung", "awb_gain", "schalter", None, 0),
    ("bild_wb_modus", "wb_mode", "auswahl", (0, 1, 2, 3, 4), 0),
    ("bild_effekt", "special_effect", "auswahl", (0, 1, 2, 3, 4, 5, 6), 0),
    ("bild_bpc", "bpc", "schalter", None, 1),
    ("bild_wpc", "wpc", "schalter", None, 1),
    ("bild_gamma", "raw_gma", "schalter", None, 1),
    ("bild_linse", "lenc", "schalter", None, 1),
    ("bild_dcw", "dcw", "schalter", None, 1),
    ("bild_spiegeln", "hmirror", "schalter", None, 0),
    ("bild_kopfueber", "vflip", "schalter", None, 1),
]
BELICHTUNG_BEREICH = {"helligkeit_korrektur": (-5, 5), "belichtungszeit": (0, 1536), "verstaerkung": (0, 64)}
# Was jeder Sensor kann (wie auf der früheren Kamera-Webseite): Bereich je Einstellung, None = gibt es nicht.
# Unbekannte Sensoren werden wie der OV3660 behandelt.
SENSOREN = {
    "OV2640": {"brightness": (-2, 2), "contrast": (-2, 2), "saturation": (-2, 2), "sharpness": None, "denoise": None,
               "ae_level": (-2, 2), "aec_value": (0, 1200), "agc_gain": (0, 30), "gainceiling": (0, 6)},
    "OV3660": {"brightness": (-3, 3), "contrast": (-3, 3), "saturation": (-4, 4), "sharpness": (-3, 3), "denoise": (0, 8),
               "ae_level": (-5, 5), "aec_value": (0, 1536), "agc_gain": (0, 64), "gainceiling": (0, 511)},
    "OV5640": {"brightness": (-3, 3), "contrast": (-3, 3), "saturation": (-4, 4), "sharpness": (-3, 3), "denoise": (0, 8),
               "ae_level": (-5, 5), "aec_value": (0, 1920), "agc_gain": (0, 64), "gainceiling": (0, 511)},
}
BELICHTUNG_VAR = {"helligkeit_korrektur": "ae_level", "belichtungszeit": "aec_value", "verstaerkung": "agc_gain"}


def sensor_bereiche(sensor):
    return SENSOREN.get((sensor or "").upper(), SENSOREN["OV3660"])


def bereich(k, sensor):
    """Bereich einer Einstellung (Schlüssel aus BILD/BELICHTUNG_BEREICH) für diesen Sensor; None = nicht vorhanden."""
    b = sensor_bereiche(sensor)
    if k in BELICHTUNG_VAR:
        return b.get(BELICHTUNG_VAR[k], BELICHTUNG_BEREICH[k])
    eintrag = next(e for e in BILD if e[0] == k)
    return b.get(eintrag[1], eintrag[3]) if eintrag[1] in b else eintrag[3]
FOTO_AUFLOESUNGEN = {10: "640×480", 11: "800×600", 12: "1024×768", 13: "1280×720", 14: "1280×1024",
                     15: "1600×1200", 16: "1920×1080", 19: "2048×1536"}
STANDARD.update({k: std for k, _, _, _, std in BILD})

STANDARD_GLOBAL = {
    "web_adresse": "127.0.0.1",     # "0.0.0.0" = auch vom Handy im WLAN erreichbar
    "web_port": 8090,
    "sprache": None,                # "de", "en" … (sprachen/<code>.json); None = nach Systemsprache
}

FELDER = (["zeit", "datei", "flaeche_prozent", "helligkeit", "gemessen", "gelb_prozent"]
          + [f"pflanze{i}_prozent" for i in range(1, MAX_PFLANZEN + 1)] + ["verbunden"])
ANALYSE_GROESSE = (800, 600)


class Kamera:
    """Alles, was zu einer Kamera (mit ihren 1–4 Pflanzen) gehört: Dateien, Sperren, Protokoll."""

    def __init__(self, pid):
        self.id = pid
        self.ordner = KAMERA_ORDNER / pid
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
        self.tagebuch = self.ordner / "tagebuch.json"   # Tagebuch des laufenden Grows
        self.tagebuch_fotos = self.ordner / "tagebuch"  # Fotos dazu
        self.tagebuch_sperre = threading.Lock()
        self.klima = self.ordner / "klima.json"         # Temperatur/Luftfeuchte des laufenden Grows
        self.klima_sperre = threading.Lock()
        self.anzeige_bild = None
        self.entfernt = False                           # Kamera wurde gelöscht: alle Fäden beenden sich
        self.puffer_wecken = threading.Event()          # Fotospeicher der Kamera sofort abgleichen
        self.brand_wecken = threading.Event()           # Rauch-/Flammenprüfung ein- oder ausgeschaltet                        # Foto zum Einrichten der Anzeige (volle Auflösung)
        self.basis = f"/k/{pid}"                      # Adresse in der Weboberfläche
        self.sperre = threading.Lock()
        self.rechnet = threading.Lock()               # „Alle Fotos neu messen“ läuft
        self.foto_sperre = threading.Lock()           # nie zwei Aufnahmen gleichzeitig
        self.jetzt_foto = threading.Event()
        self.nur_planen = False                       # geweckt, nur um den Aufnahmeplan neu zu berechnen
        self.log = deque(maxlen=200)
        self.ordner.mkdir(parents=True, exist_ok=True)
        self.fotos.mkdir(exist_ok=True)

    def starten(self):
        pid = self.id
        threading.Thread(target=aufnahme_schleife, args=(self,), daemon=True, name=pid).start()
        threading.Thread(target=brand_schleife, args=(self,), daemon=True, name=pid + "-brand").start()
        threading.Thread(target=puffer_schleife, args=(self,), daemon=True, name=pid + "-puffer").start()


KAMERAS = {}                                   # id → Kamera
_aktuell = contextvars.ContextVar("kamera", default=None)
_client_ip = contextvars.ContextVar("client_ip", default="")    # IP der laufenden Anfrage (für „nur am Gerät“)
config_sperre = threading.Lock()
global_log = deque(maxlen=200)
GLOBAL_LOGDATEI = DATEN / "planty.log"


def P():
    """Die Kamera, um die es gerade geht (je Aufnahme-Thread bzw. Webanfrage gesetzt)."""
    kam = _aktuell.get()
    if kam is None:
        raise RuntimeError("keine Kamera gewählt")
    return kam


def melde(text):
    """Schreibt eine Zeile ins dauerhafte Protokoll der Kamera (sonst ins allgemeine)."""
    zeile = f"{datetime.now():%Y-%m-%d %H:%M:%S}  {text}"
    kam = _aktuell.get()
    ziel, datei = (kam.log, kam.logdatei) if kam else (global_log, GLOBAL_LOGDATEI)
    ziel.append(zeile)
    print((f"[{kam.id}] " if kam else "") + zeile, flush=True)
    try:
        with datei.open("a", encoding="utf-8") as f:
            f.write(zeile + "\n")
    except OSError:
        pass


def log_laden(ziel, datei):
    """Holt die letzten Protokollzeilen nach einem Neustart zurück."""
    if datei.exists():
        with datei.open(encoding="utf-8", errors="replace") as f:
            ziel.extend(z.rstrip("\n") for z in deque(f, maxlen=ziel.maxlen))


# ---------------------------------------------------------------- Sprache
# Alle Texte der Oberfläche, Warnungen und Telegram-Nachrichten stehen in sprachen/<code>.json.
# Eigene Sprache: en.json kopieren (z. B. nach fr.json), "_name" und die Texte übersetzen, Planty neu
# starten. Fehlt ein Text, nimmt Planty Englisch, dann Deutsch. Prüfen: planty.py --sprachen-pruefen
# Das Protokoll (planty.log) bleibt deutsch – es dient der Fehlersuche.
SPRACH_ORDNER = BASIS / "sprachen"
SPRACHE = {"code": "de"}                 # gewählte Sprache (config.json „sprache“)
_pakete = {}                             # code → (Änderungszeit, Texte)


def sprachen_laden():
    """Liest die Sprachpakete (neu) ein, wenn sie sich geändert haben – Übersetzer sehen Änderungen sofort."""
    vorhanden = set()
    for f in SPRACH_ORDNER.glob("*.json"):
        vorhanden.add(f.stem)
        try:
            zeit = f.stat().st_mtime
            if f.stem in _pakete and _pakete[f.stem][0] == zeit:
                continue
            daten = json.loads(f.read_text(encoding="utf-8"))
            if not isinstance(daten, dict):
                raise ValueError("kein JSON-Objekt")
            _pakete[f.stem] = (zeit, daten)
        except (OSError, ValueError) as e:
            print(f"Sprachpaket {f.name} wird ignoriert: {e}", flush=True)
    for code in list(_pakete):
        if code not in vorhanden:
            del _pakete[code]


def sprachen():
    """[(code, Name)] aller Sprachpakete, z. B. [("de", "Deutsch"), ("en", "English")]."""
    return sorted((c, str(d[1].get("_name", c))) for c, d in _pakete.items())


def T(schluessel, **werte):
    """Text in der gewählten Sprache; {platzhalter} werden mit werte gefüllt."""
    for code in (SPRACHE["code"], "en", "de"):
        text = _pakete.get(code, (0, {}))[1].get(schluessel)
        if isinstance(text, str):
            break
    else:
        return schluessel
    if werte:
        try:
            return text.format(**werte)
        except (KeyError, ValueError, IndexError):
            return text
    return text


def standard_sprache():
    """Die im Installer gewählte Sprache; sonst Deutsch, wenn das System deutsch eingestellt ist, sonst Englisch."""
    if isinstance(INSTALLIERT, dict) and INSTALLIERT.get("sprache") in ("de", "en"):
        return INSTALLIERT["sprache"]
    lang = os.environ.get("LC_ALL") or os.environ.get("LC_MESSAGES") or os.environ.get("LANG") or ""
    if not lang:
        try:
            import locale
            lang = locale.getlocale()[0] or ""
        except (ValueError, ImportError):
            pass
    return "de" if lang.lower().startswith(("de", "german")) else "en"


def sprache_setzen(code):
    if code not in _pakete:
        raise ValueError(code)
    with config_sperre:
        roh = lade_gesamt()
        roh["sprache"] = code
        speichere_gesamt(roh)
    SPRACHE["code"] = code


def sprachen_pruefen():
    """planty.py --sprachen-pruefen: Welche Texte fehlen in welchem Sprachpaket, wo passen Platzhalter nicht?"""
    sprachen_laden()
    quelle = Path(__file__).read_text(encoding="utf-8")
    benutzt = set(re.findall(r"""\bT\(\s*["']([^"']+)["']""", quelle))
    for k in re.findall(r"""\bwarnen\(\s*["'][^"']+["']\s*,\s*["']([^"']+)["']""", quelle):
        benutzt |= {k + ".titel", k + ".text"}
    benutzt |= {f"nachricht.{a}" for a in ALLE_NACHRICHTEN} | {f"nachricht.gruppe.{g}" for g in NACHRICHTEN}
    for k in HILFE_THEMEN:                      # Hilfethemen (Fenster hinter den ?-Knöpfen)
        benutzt |= {f"hilfe.{k}.titel", f"hilfe.{k}.text"}
    # zusammengesetzte Schlüssel (T("kachel." + b) usw.)
    benutzt |= {f"kachel.{k}{x}" for k in KACHEL_IDS for x in ("", "_text")}
    benutzt |= {f"nav.system_{b}" for b in SYSTEM_BEREICHE}
    benutzt |= {f"substrat.stufe_{st}" for _, st in SUBSTRAT_STUFEN}
    benutzt |= {f"tracker.art_{a}" for a in TRACKER_ARTEN}
    benutzt |= {f"pp.wert_{k}" for k in PROFIL_GRENZEN}
    benutzt |= {f"klima.phase_{p}" for p in PHASEN} | {f"klima.quelle_{q}" for q in KLIMA_QUELLEN}
    benutzt |= {f"klima.stufe_{x}" for x in ("ok", "niedrig", "hoch")}
    benutzt |= {f"profil.{p}{x}" for p in PROFILE for x in ("", "_text")} | {f"profil.grenzen_{p}" for p in PROFILE}
    benutzt |= {f"warnung.brand_{a}.{x}" for a in ("flamme", "rauch") for x in ("titel", "text")}
    benutzt |= {f"faq.{k}.{x}" for k in FAQ_THEMEN for x in ("frage", "antwort")}
    benutzt |= {f"fokus.modus_{m}" for m in FOKUS_MODI}
    benutzt = {k for k in benutzt if not k.endswith((".", "_"))}
    fehlende_knoepfe = [k for k in HILFE_THEMEN if f'hilfe_knopf("{k}")' not in quelle]
    if fehlende_knoepfe:
        print("Hilfethemen ohne ?-Knopf:", ", ".join(fehlende_knoepfe))
    platz = lambda s: set(re.findall(r"\{(\w+)\}", s))
    de = _pakete.get("de", (0, {}))[1]
    ok = True
    for code, name in sprachen():
        texte = _pakete[code][1]
        fehlt = sorted(k for k in benutzt if k not in texte)
        unbenutzt = sorted(k for k in texte if not k.startswith("_") and k not in benutzt)
        falsch = sorted(k for k in texte if k in de and not k.startswith("_") and isinstance(texte[k], str)
                        and platz(texte[k]) != platz(de[k]))
        print(f"{code} ({name}): {len(texte)} Texte – {len(fehlt)} fehlen, {len(falsch)} mit anderen Platzhaltern, "
              f"{len(unbenutzt)} unbenutzt")
        for titel, liste in (("fehlt", fehlt), ("Platzhalter", falsch), ("unbenutzt", unbenutzt)):
            for k in liste:
                print(f"   {titel}: {k}")
        ok = ok and not fehlt and not falsch
    return ok


# ---------------------------------------------------------------- Konfiguration
@functools.lru_cache(maxsize=1)
def bilder_ordner():
    """Bilder-Ordner des Benutzers (einmal ermittelt – lade_config() ruft das sehr oft auf)."""
    if os.environ.get("PLANTY_BILDER"):         # z. B. für Tests: Tagesfotos nicht in den echten Bilder-Ordner
        return Path(os.environ["PLANTY_BILDER"])
    if os.name == "nt":                 # echter Ordner „Bilder“ – auch wenn er in OneDrive umgeleitet ist
        try:
            import ctypes
            import uuid
            guid = (ctypes.c_byte * 16).from_buffer_copy(uuid.UUID("{33E28130-4E1E-4676-835A-98395C3BC3BB}").bytes_le)
            puffer = ctypes.c_wchar_p()                                          # FOLDERID_Pictures
            if ctypes.windll.shell32.SHGetKnownFolderPath(ctypes.byref(guid), 0, None, ctypes.byref(puffer)) == 0:
                pfad = Path(puffer.value)
                ctypes.windll.ole32.CoTaskMemFree(puffer)
                return pfad
        except Exception:
            pass
        return Path.home() / "Pictures"
    try:
        p = subprocess.run(["xdg-user-dir", "PICTURES"], capture_output=True, text=True,
                           timeout=5).stdout.strip()
        if p and p != str(Path.home()):
            return Path(p)
    except (OSError, subprocess.SubprocessError):
        pass
    return Path.home() / "Pictures"


# Geheimnisse, die Planty selbst wieder braucht (Kamera-Passwort, Telegram-Token), stehen verschlüsselt in
# config.json – der Schlüssel liegt getrennt in daten/geheim.key. So steht nichts davon im Klartext in
# Dateien, die man mal kopiert, herumschickt oder sichert. Das Login-Passwort und der Benutzername sind
# gar nicht gespeichert, nur ihre Hashes (siehe Zugang).
GEHEIM_SCHLUESSEL = DATEN / "geheim.key"
GEHEIM_PRAEFIX = "enc1:"
GEHEIME_FELDER = ("kamera_passwort", "kamera_zertifikat")    # nie in Grow-Schnappschüsse/ZIPs
_geheim_sperre = threading.Lock()


def geheim_schluessel():
    with _geheim_sperre:
        if not GEHEIM_SCHLUESSEL.exists():
            DATEN.mkdir(exist_ok=True)
            tmp = GEHEIM_SCHLUESSEL.with_name(".geheim.key.tmp")
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "wb") as f:
                f.write(secrets.token_bytes(32))
                f.flush()
                os.fsync(f.fileno())
            ersetzen(tmp, GEHEIM_SCHLUESSEL)
        return GEHEIM_SCHLUESSEL.read_bytes()


def _schluesselstrom(k, nonce, n):
    strom = b""
    zaehler = 0
    while len(strom) < n:
        strom += hmac.new(k, nonce + zaehler.to_bytes(4, "big"), hashlib.sha256).digest()
        zaehler += 1
    return strom[:n]


def verschluesseln(text):
    """HMAC-SHA256 im Zählermodus + HMAC-Prüfsumme (nur Standardbibliothek, kein Zusatzpaket nötig)."""
    if not text:
        return ""
    import base64
    s = geheim_schluessel()
    k_enc = hmac.new(s, b"planty-enc", hashlib.sha256).digest()
    k_mac = hmac.new(s, b"planty-mac", hashlib.sha256).digest()
    nonce = secrets.token_bytes(16)
    daten = text.encode()
    chiffre = bytes(a ^ b for a, b in zip(daten, _schluesselstrom(k_enc, nonce, len(daten))))
    pruef = hmac.new(k_mac, nonce + chiffre, hashlib.sha256).digest()[:16]
    return GEHEIM_PRAEFIX + base64.urlsafe_b64encode(nonce + chiffre + pruef).decode()


def entschluesseln(wert):
    if not isinstance(wert, str) or not wert.startswith(GEHEIM_PRAEFIX):
        return wert or ""                         # noch unverschlüsselt (alte config.json) – beim Speichern verschlüsselt
    import base64
    try:
        roh = base64.urlsafe_b64decode(wert[len(GEHEIM_PRAEFIX):])
        nonce, chiffre, pruef = roh[:16], roh[16:-16], roh[-16:]
        s = geheim_schluessel()
        k_enc = hmac.new(s, b"planty-enc", hashlib.sha256).digest()
        k_mac = hmac.new(s, b"planty-mac", hashlib.sha256).digest()
        if not hmac.compare_digest(hmac.new(k_mac, nonce + chiffre, hashlib.sha256).digest()[:16], pruef):
            raise ValueError
        return bytes(a ^ b for a, b in zip(chiffre, _schluesselstrom(k_enc, nonce, len(chiffre)))).decode()
    except (ValueError, TypeError):
        melde("WARNUNG: Ein gespeichertes Geheimnis lässt sich nicht entschlüsseln (daten/geheim.key fehlt oder "
              "gehört nicht zu dieser config.json) – bitte Kamera-Passwort bzw. Telegram-Token neu eintragen")
        return ""


def lade_gesamt():
    if not CONFIG.exists():
        return {"kameras": []}
    roh = json.loads(CONFIG.read_text(encoding="utf-8"))
    for e in roh.get("kameras", []):
        if "kamera_passwort" in e:
            e["kamera_passwort"] = entschluesseln(e["kamera_passwort"])
    if isinstance(roh.get("telegram"), dict) and "token" in roh["telegram"]:
        roh["telegram"]["token"] = entschluesseln(roh["telegram"]["token"])
    if isinstance(roh.get("wlan"), dict) and "passwort" in roh["wlan"]:
        roh["wlan"]["passwort"] = entschluesseln(roh["wlan"]["passwort"])
    if isinstance(roh.get("verbund"), dict) and roh["verbund"].get("schluessel"):
        roh["verbund"]["schluessel"] = entschluesseln(roh["verbund"]["schluessel"])
    return roh


def speichere_gesamt(roh):
    try:
        aenderungen_merken(lade_gesamt(), roh)
    except Exception as e:                  # das Protokoll darf das Speichern nie verhindern
        melde(f"Änderungsprotokoll: {e}")
    roh = copy.deepcopy(roh)
    for e in roh.get("kameras", []):
        if e.get("kamera_passwort"):
            e["kamera_passwort"] = verschluesseln(e["kamera_passwort"])
    if isinstance(roh.get("telegram"), dict) and roh["telegram"].get("token"):
        roh["telegram"]["token"] = verschluesseln(roh["telegram"]["token"])
    if isinstance(roh.get("wlan"), dict) and roh["wlan"].get("passwort"):
        roh["wlan"]["passwort"] = verschluesseln(roh["wlan"]["passwort"])
    if isinstance(roh.get("verbund"), dict) and roh["verbund"].get("schluessel"):
        roh["verbund"]["schluessel"] = verschluesseln(roh["verbund"]["schluessel"])
    json_schreiben(CONFIG, roh, geheim=True)


# ---------------------------------------------------------------- Änderungsprotokoll (nur für Admins sichtbar)
# Jede Änderung an config.json: wer (Konto), wann, von wo, was (alt → neu). Geheimes erscheint nur als „geändert“.
AENDERUNGEN = DATEN / "aenderungen.jsonl"
AENDERUNGEN_MAX_BYTES = 3_000_000            # danach → aenderungen.1.jsonl (die vorletzte Datei wird ersetzt)
aenderungs_sperre = threading.Lock()
AENDERUNG_GEHEIM = {"passwort", "kamera_passwort", "schluessel", "token", "hash", "benutzer_hash", "code", "link", "chat",
                    "chat_id", "chat_name", "einladung"}
AENDERUNG_KONTO_VERSCHLUESSELT = {"name", "bezeichnung"}
AENDERUNG_INTERN = {"version", "geaendert", "erstellt", "eingeloest", "zugang_zurueckgesetzt"}


def _flach(wert, pfad, aus):
    if isinstance(wert, dict):
        for k, v in wert.items():
            _flach(v, f"{pfad}.{k}" if pfad else str(k), aus)
    elif isinstance(wert, list) and wert and all(isinstance(x, dict) for x in wert):
        for i, x in enumerate(wert, 1):
            if "id" in x:
                _flach({k: v for k, v in x.items() if k != "id"}, f"{pfad}[{x['id']}]", aus)
            else:
                _flach(x, f"{pfad}[{i}]", aus)
    else:
        aus[pfad] = wert


AENDERUNG_NEU, AENDERUNG_WEG = "\x00neu", "\x00weg"      # Marker, beim Anzeigen übersetzt


def aenderungen_vergleich(alt, neu):
    """[(Pfad, alt, neu)] – Geheimes als „••• geändert“, interne Zeitstempel weggelassen."""
    a, n = {}, {}
    _flach(alt or {}, "", a)
    _flach(neu or {}, "", n)
    erg = []
    # neue oder gelöschte Kamera/Konto als eine Zeile statt Dutzender Einzelwerte
    gruppe = lambda pfad: (m.group(0) if (m := re.match(r"(kameras\.[^.]+|konten\[[^\]]+\])", pfad)) else None)
    ga, gn = {gruppe(x) for x in a} - {None}, {gruppe(x) for x in n} - {None}
    for g in sorted(gn - ga):
        erg.append((g, "", AENDERUNG_NEU))
    for g in sorted(ga - gn):
        erg.append((g, AENDERUNG_WEG, ""))
    for pfad in sorted(set(a) | set(n)):
        va, vn = a.get(pfad), n.get(pfad)
        if va == vn or gruppe(pfad) in (gn ^ ga) or {repr(va), repr(vn)} <= {"None", "[]", "{}"}:
            continue
        letzter = re.split(r"[.\[]", pfad)[-1].rstrip("]")
        if letzter in AENDERUNG_INTERN:
            continue
        if letzter in AENDERUNG_GEHEIM or (pfad.startswith("konten") and letzter in AENDERUNG_KONTO_VERSCHLUESSELT):
            erg.append((pfad, "•••" if va not in (None, "") else "", "•••" if vn not in (None, "") else ""))
            continue
        text = lambda v: "" if v is None else (v if isinstance(v, str) else json.dumps(v, ensure_ascii=False))[:160]
        erg.append((pfad, text(va), text(vn)))
    return erg


def aenderungen_merken(alt, neu):
    liste = aenderungen_vergleich(alt, neu)
    if not liste:
        return
    k = _konto.get()
    eintrag = {"zeit": datetime.now().replace(microsecond=0).isoformat(), "konto": (k or {}).get("id"),
               "wer": verschluesseln(konto_name(k)) if k else "", "ip": _client_ip.get(),
               "aenderungen": liste[:200]}
    with aenderungs_sperre:
        DATEN.mkdir(parents=True, exist_ok=True)
        try:
            if AENDERUNGEN.stat().st_size > AENDERUNGEN_MAX_BYTES:
                ersetzen(AENDERUNGEN, AENDERUNGEN.with_name("aenderungen.1.jsonl"))
        except FileNotFoundError:
            pass
        with AENDERUNGEN.open("a", encoding="utf-8") as f:
            f.write(json.dumps(eintrag, ensure_ascii=False) + "\n")
            f.flush()
            os.fsync(f.fileno())


def aenderungen_lesen():
    """Alle Einträge, neueste zuerst."""
    erg = []
    for datei in (AENDERUNGEN.with_name("aenderungen.1.jsonl"), AENDERUNGEN):
        try:
            with datei.open(encoding="utf-8") as f:
                for zeile in f:
                    try:
                        e = json.loads(zeile)
                    except ValueError:
                        continue                # z. B. halbe Zeile nach Stromausfall
                    if isinstance(e, dict) and isinstance(e.get("aenderungen"), list):
                        erg.append(e)
        except FileNotFoundError:
            pass
    return erg[::-1]


def verschieben(quelle, ziel):
    """shutil.move – unter Windows mit Wiederholung, falls gerade ein Foto darin geöffnet ist."""
    for versuch in range(40):
        try:
            return shutil.move(str(quelle), str(ziel))
        except PermissionError:
            if os.name != "nt" or versuch == 39:
                raise
            time.sleep(0.05 * (1 + versuch // 10))


def ersetzen(tmp, ziel):
    """tmp → ziel (atomar). Windows lässt eine Datei nicht ersetzen, solange sie gerade jemand liest (Webseite,
    Virenscanner) – dann kurz warten und noch einmal versuchen."""
    for versuch in range(40):
        try:
            os.replace(tmp, ziel)
            return
        except PermissionError:
            if os.name != "nt" or versuch == 39:
                raise
            time.sleep(0.05 * (1 + versuch // 10))


def json_schreiben(pfad, daten, einrueckung=2, geheim=False):
    """Schreibt JSON sicher: erst in eine Hilfsdatei, dann umbenennen. Fällt mitten im Schreiben
    der Strom aus (z. B. beim Raspberry Pi), bleibt die alte Datei vollständig erhalten."""
    tmp = pfad.with_name(f".{pfad.name}.{threading.get_ident()}.tmp")
    with tmp.open("w", encoding="utf-8") as f:
        if geheim:
            try:
                os.chmod(tmp, 0o600)        # Passwort-Hash, Kamera-Passwörter, Telegram-Token: nur für dich lesbar
            except OSError:
                pass
        f.write(json.dumps(daten, indent=einrueckung, ensure_ascii=False) + "\n")
        f.flush()
        os.fsync(f.fileno())
    ersetzen(tmp, pfad)


def json_lesen(pfad, standard):
    """Liest eine Zustandsdatei; fehlt sie → standard. Ist sie kaputt (z. B. leer nach einem
    Stromausfall), wird sie als „<name>.kaputt“ beiseitegelegt und standard genommen – sonst
    blieben Fotos und Weboberfläche stehen, bis jemand die Datei von Hand löscht."""
    try:
        daten = json.loads(pfad.read_text(encoding="utf-8"))
        if isinstance(standard, dict) and not isinstance(daten, dict):
            raise ValueError("kein JSON-Objekt")
        return daten
    except FileNotFoundError:
        return standard
    except ValueError as e:                     # auch UnicodeDecodeError
        kaputt = freier_name(pfad.with_name(pfad.name + ".kaputt"))
        try:
            pfad.replace(kaputt)
        except OSError:
            pass
        melde(f"WARNUNG: {pfad.name} war beschädigt ({e}) – beiseitegelegt als {kaputt.name}, "
              f"Planty macht ohne weiter")
        return standard


def web_config():
    roh = lade_gesamt()
    cfg = {k: roh.get(k, v) for k, v in STANDARD_GLOBAL.items()}
    cfg["sprache"] = cfg["sprache"] or standard_sprache()
    return cfg


class KameraEntfernt(BaseException):
    """Die Kamera wurde gelöscht – ihre Fäden (Aufnahme, Brand, Speicher) beenden sich. BaseException, damit kein
    allgemeines „except Exception“ sie abfängt und weiterläuft."""


def lade_config():
    """Einstellungen der aktuellen Kamera (plus die allgemeinen)."""
    kam = P()
    if kam.entfernt:
        raise KameraEntfernt(kam.id)
    roh = lade_gesamt()
    cfg = copy.deepcopy(STANDARD)
    cfg.update(web_config())
    cfg.update(copy.deepcopy(next((e for e in roh["kameras"] if e["id"] == kam.id), {})))
    if not cfg["archiv_ordner"]:
        cfg["archiv_ordner"] = str(standard_archiv(cfg["name"]))
    return cfg


def standard_archiv(name):
    return bilder_ordner() / "Planty healthcare" / ordnername(name)


def speichere_config(cfg):
    kam = P()
    with config_sperre:
        roh = lade_gesamt()
        eintrag = {"id": kam.id}
        eintrag.update({k: v for k, v in cfg.items() if k not in STANDARD_GLOBAL and k != "id"})
        roh["kameras"] = [eintrag if e["id"] == kam.id else e for e in roh["kameras"]]
        speichere_gesamt(roh)


def lade_status():
    st = json_lesen(P().status, {})
    st.setdefault("archiv", {})
    return st


def speichere_status(st):
    json_schreiben(P().status, st)


# ---------------------------------------------------------------- Kamera
class KameraFehler(Exception):
    """Kamera antwortet, aber Planty darf/soll nicht weitermachen (Passwort falsch, fremdes Zertifikat)."""


def fingerabdruck_kurz(fp):
    return ":".join(fp[i:i + 2] for i in range(0, 16, 2)) + "…"


def zertifikat_pruefen(cfg, fp):
    """Vertrauen beim ersten Kontakt: Der Fingerabdruck des Kamera-Zertifikats wird gemerkt. Meldet sich
    später ein anderes Gerät unter der Adresse (oder die Kamera wurde mit neuem Zertifikat geflasht),
    verweigert Planty die Verbindung, bis man dem neuen Zertifikat in den Einstellungen vertraut."""
    gemerkt = cfg.get("kamera_zertifikat") or ""
    if not gemerkt:
        neu = lade_config()
        neu["kamera_zertifikat"] = fp
        speichere_config(neu)
        cfg["kamera_zertifikat"] = fp
        melde(f"Kamera-Zertifikat gemerkt (Fingerabdruck {fingerabdruck_kurz(fp)})")
        return
    if hmac.compare_digest(gemerkt, fp):
        return
    if zustand("zertifikat_fremd") != fp:
        zustand("zertifikat_fremd", fp)
        warnen("zertifikat", "warn.zertifikat", {"alt": fingerabdruck_kurz(gemerkt), "neu": fingerabdruck_kurz(fp)})
    raise KameraFehler(T("kamera.zertifikat_fremd"))


def kamera_tls():
    """TLS zur Kamera: nur TLS 1.2 oder neuer und nur Verfahren mit Forward Secrecy und AES-GCM/ChaCha20.
    Das Zertifikat ist selbst ausgestellt – geprüft wird stattdessen sein Fingerabdruck (zertifikat_pruefen)."""
    k = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    k.check_hostname = False
    k.verify_mode = ssl.CERT_NONE
    k.minimum_version = ssl.TLSVersion.TLSv1_2
    k.set_ciphers("ECDHE+AESGCM:ECDHE+CHACHA20")
    return k


KAMERA_MAX_BYTES = 16 * 1024 * 1024    # ein Foto (bis 5 MP) hat wenige MB – mehr schickt nur eine kaputte/fremde Kamera


def kamera_lesen(r):
    """Antwort der Kamera lesen, aber höchstens KAMERA_MAX_BYTES – sonst könnte ein fremdes Gerät unter der
    Kamera-Adresse Planty mit endlosen Daten den Arbeitsspeicher füllen."""
    daten = r.read(KAMERA_MAX_BYTES + 1)
    if len(daten) > KAMERA_MAX_BYTES:
        raise KameraFehler(T("kamera.antwort_zu_gross", mb=KAMERA_MAX_BYTES // (1024 * 1024)))
    return daten


def kamera_anfrage(cfg, pfad, timeout=15, methode="GET", daten=None, kopf=None):
    """Holt pfad (z. B. "/capture") von der Kamera. https:// (Planty-Firmware ab planty-2): verschlüsselt, mit
    Kamera-Passwort und geprüftem Zertifikat. http://: ältere Firmware ohne Schutz (geht weiter, bis neu geflasht).
    methode="POST" mit daten (bytes): z. B. Firmware-Update (/ota)."""
    if not cfg.get("kamera_url"):
        raise KameraFehler(T("zuordnen.keine_kamera"))
    url = urllib.parse.urlsplit(cfg["kamera_url"].rstrip("/") + pfad)
    if url.scheme != "https":
        anfrage = urllib.request.Request(url.geturl(), data=daten, headers=dict(kopf or {}), method=methode)
        try:
            with urllib.request.urlopen(anfrage, timeout=timeout) as r:
                return kamera_lesen(r)
        except urllib.error.HTTPError as e:
            raise KameraHttpFehler(f"HTTP {e.code}: {e.read(300).decode('utf-8', 'replace')}") from None
    kontext = kamera_tls()
    verbindung = http.client.HTTPSConnection(url.hostname, url.port or 443, timeout=timeout, context=kontext)
    try:
        verbindung.connect()
        zertifikat_pruefen(cfg, hashlib.sha256(verbindung.sock.getpeercert(binary_form=True)).hexdigest())
        verbindung.request(methode, url.path + (f"?{url.query}" if url.query else ""), body=daten,
                           headers=dict(kopf or {}, Authorization="Bearer " + (cfg.get("kamera_passwort") or "")))
        antwort = verbindung.getresponse()
        daten = kamera_lesen(antwort)
    finally:
        verbindung.close()
    if antwort.status == 401:
        raise KameraFehler(T("kamera.passwort_falsch"))
    if antwort.status != 200:
        raise KameraHttpFehler(f"HTTP {antwort.status}" + (f": {daten[:300].decode('utf-8', 'replace')}"
                                                          if methode == "POST" else ""))
    return daten


class KameraHttpFehler(Exception):
    """Kamera antwortet mit einem Fehler (z. B. eine Einstellung, die dieser Sensor nicht kennt)."""


_regler_gemeldet = set()


def kamera_info_merken(status):
    """Was für eine Kamera da hängt (Name, Sensor, Chip, WLAN …) – für die Anzeige in den Einstellungen."""
    info = {k: status[k] for k in ("name", "sensor", "chip", "psram_mb", "rssi", "firmware", "uptime_s", "af")
            if k in status}
    info["zeit"] = datetime.now().replace(microsecond=0).isoformat()
    json_schreiben(P().ordner / "kamera_info.json", info)


def kamera_info():
    return json_lesen(P().ordner / "kamera_info.json", {})


def kamera_info_html(info):
    """Eine Zeile: planty-cam1 · OV3660 · ESP32-S3 · 8 MB PSRAM · WLAN gut (−55 dBm) · Firmware planty-3."""
    if not info:
        return f'<p class="klein">{T("kamerainfo.unbekannt")}</p>'
    teile = []
    if info.get("name"):
        teile.append(f'<b>{html.escape(str(info["name"]))}</b>')
    if info.get("sensor"):
        teile.append(T("kamerainfo.sensor", sensor=html.escape(str(info["sensor"]))))
    if info.get("chip"):
        teile.append(html.escape(str(info["chip"])) + (f' · {int(info["psram_mb"])} MB PSRAM' if info.get("psram_mb") else ""))
    if "rssi" in info:
        r = int(info["rssi"])
        guete = (T("kamerainfo.wlan_sehr_gut") if r >= -55 else T("kamerainfo.wlan_gut") if r >= -67
                 else T("kamerainfo.wlan_maessig") if r >= -75 else T("kamerainfo.wlan_schwach"))
        teile.append(T("kamerainfo.wlan", guete=guete, rssi=r))
    teile.append(T("kamerainfo.firmware", fw=html.escape(str(info.get("firmware") or T("kamerainfo.fremd")))))
    return (f'<p style="background:var(--bg);border-radius:8px;padding:8px 10px">📷 {" · ".join(teile)}'
            f'<br><span class="klein">{T("kamerainfo.stand", zeit=datum_zeit_kurz(info.get("zeit")))}</span></p>')


def belichtung_soll(cfg):
    """Alle Bildeinstellungen, wie die Kamera sie haben soll: Belichtung (Automatik mit Korrektur oder fest)
    und die Bildwerte (Helligkeit, Kontrast, Weißabgleich, Nachtmodus …)."""
    sensor = kamera_info().get("sensor") if _aktuell.get() else None
    soll = {}

    def setzen(k, var, standard):
        b = bereich(k, sensor)
        if var in sensor_bereiche(sensor) and b is None:
            return                                   # gibt es bei diesem Sensor nicht
        v = int(cfg.get(k, standard))
        soll[var] = min(b[1], max(b[0], v)) if b else v
    for k, var, _, _, std in BILD:
        setzen(k, var, std)
    if "special_effect" in soll:
        soll["special_effect"] = 0                   # Effekte nur in der Anzeige (CSS-Filter), nie im Foto
    if fokus_moeglich() and cfg.get("fokus_modus") in ("auto", "manuell"):
        soll["fokus"] = min(FOKUS_MAX, max(0, int(cfg.get("fokus_wert", STANDARD["fokus_wert"]))))
    if cfg.get("belichtung") == "manuell":
        soll.update(aec=0, agc=0)
        setzen("belichtungszeit", "aec_value", 300)
        setzen("verstaerkung", "agc_gain", 0)
    else:
        soll.update(aec=1, agc=1)
        setzen("helligkeit_korrektur", "ae_level", 0)
    return soll


def bild_werte_lesen(holen, streng=True, sensor=None):
    """Bild- und Belichtungswerte aus einem Formular bzw. den Testfoto-Parametern. holen(name) → Text oder None.
    streng: Fehler melden (Einstellungen speichern); sonst passend machen (Testfoto)."""
    neu = {"belichtung": "manuell" if holen("belichtung") == "manuell" else "auto"}

    def zahl(k, lo, hi, titel):
        try:
            v = int(float((holen(k) or "").replace(",", ".")))
        except ValueError:
            if streng:
                raise ValueError(T("fehler.zahl", feld=titel)) from None
            return STANDARD.get(k, 0)
        if not lo <= v <= hi:
            if streng:
                raise ValueError(T("fehler.bereich", feld=titel, von=lo, bis=hi))
            v = min(hi, max(lo, v))
        return v
    titel = {"helligkeit_korrektur": T("form.helligkeit_korrektur"), "belichtungszeit": T("form.belichtungszeit"),
             "verstaerkung": T("form.verstaerkung")}
    for k in BELICHTUNG_BEREICH:
        lo, hi = bereich(k, sensor)
        neu[k] = zahl(k, lo, hi, titel[k])
    for k, _, art, auswahl, _ in BILD:
        if art == "schalter":
            neu[k] = 1 if holen(k) else 0
        elif art == "auswahl":
            v = holen(k)
            neu[k] = int(v) if v and v.lstrip("-").isdigit() and int(v) in auswahl else STANDARD[k]
        elif bereich(k, sensor) is not None and holen(k) is not None:
            neu[k] = zahl(k, *bereich(k, sensor), bild_titel(k))
    a = holen("foto_aufloesung")
    if a and a.isdigit() and int(a) in FOTO_AUFLOESUNGEN:
        neu["foto_aufloesung"] = int(a)
    return neu


def livebild(cfg):
    """Schnelles Bild in der aktuellen (kleinen) Auflösung der Kamera – zum Ausrichten, ohne umzuschalten."""
    if not P().foto_sperre.acquire(timeout=20):
        raise KameraFehler(T("kamera.beschaeftigt"))
    try:
        return kamera_anfrage(cfg, "/capture", 8)
    finally:
        P().foto_sperre.release()


# ---------------------------------------------------------------- Schärfe & Fokus
# Die meisten ESP32-Kameras haben eine fest eingeschraubte Linse (von Hand drehbar) – dafür misst der
# Schärfe-Assistent live, wie scharf das Bild ist. Kameras mit Fokusmotor (OV5640 „AF“) stellt Planty selbst
# scharf: Linse in Schritten verfahren, jeweils die Schärfe messen, die beste Stelle nehmen (Kontrast-Autofokus,
# ohne die Autofokus-Firmware des Sensorherstellers). Ab Kamera-Firmware planty-6.
FOKUS_MAX = 1023
FOKUS_MODI = ("aus", "auto", "manuell")
FOKUS_TAGE = 1                          # Automatik: so oft neu scharfstellen (dazu beim Umschalten und auf Knopfdruck)
FOKUS_MIN_HELL = 35                     # dunklere Bilder taugen nicht zum Scharfstellen (Licht aus)
FOKUS_MIN_UNTERSCHIED = 1.12            # beste/schlechteste Schärfe – darunter bewegt sich keine Linse
AUTOFOKUS = {}                          # Kamera-ID → {"laeuft", "prozent", "meldung", "fehler", "ergebnis"}
autofokus_sperre = threading.Lock()


def fokus_moeglich(info=None):
    """Hat diese Kamera einen Fokusmotor, den die Firmware steuern kann? (meldet /status „af“: 1)"""
    info = (kamera_info() if _aktuell.get() else {}) if info is None else info
    return bool(info.get("af"))


def schaerfe_bereich(punkte=None):
    """Messbereich (links, oben, rechts, unten als Anteil 0–1): um die markierten Pflanzen, sonst die Bildmitte."""
    if punkte:
        xs, ys = [p[0] for p in punkte], [p[1] for p in punkte]
        rand = 0.15
        b = [max(0.0, min(xs) - rand), max(0.0, min(ys) - rand), min(1.0, max(xs) + rand), min(1.0, max(ys) + rand)]
        if b[2] - b[0] >= 0.1 and b[3] - b[1] >= 0.1:
            return b
    return [0.25, 0.25, 0.75, 0.75]


def schaerfe_messen(daten, bereich=None):
    """JPEG → (Schärfe, Helligkeit). Schärfe = Stärke der Kanten im Messbereich, geteilt durch die Helligkeit
    (heller ≠ schärfer). Nur innerhalb einer Messreihe mit gleicher Auflösung und gleichem Licht vergleichbar."""
    with Image.open(io.BytesIO(daten)) as roh:
        bild = roh.convert("L")
    x1, y1, x2, y2 = bereich or schaerfe_bereich()
    w, h = bild.size
    bild = bild.crop((int(x1 * w), int(y1 * h), max(int(x1 * w) + 8, int(x2 * w)), max(int(y1 * h) + 8, int(y2 * h))))
    if bild.width > 900:                     # große Fotos: gleiche Rechenzeit wie beim Livebild
        bild = bild.resize((900, max(8, round(bild.height * 900 / bild.width))), Image.BILINEAR)
    hell = ImageStat.Stat(bild).mean[0]
    kanten = ImageStat.Stat(bild.filter(ImageFilter.FIND_EDGES).crop((1, 1, bild.width - 1, bild.height - 1))).rms[0]
    return round(kanten / max(hell, 10.0) * 1000), round(hell)


def fokus_setzen(cfg, wert):
    kamera_anfrage(cfg, f"/control?var=fokus&val={min(FOKUS_MAX, max(0, int(wert)))}", 5)


def autofokus_lauf(cfg, fortschritt=None):
    """Kontrast-Autofokus (Aufrufer hält P().foto_sperre): grob in 64er-Schritten, dann fein um das Beste herum.
    Gibt (Position, Schärfe) zurück; ValueError mit lesbarem Text, wenn es nicht geht (zu dunkel, kein Motor)."""
    bereich = schaerfe_bereich(punkte_fuer())
    werte = {}
    alt = int(cfg.get("fokus_wert", STANDARD["fokus_wert"]))

    def messen(pos):
        fokus_setzen(cfg, pos)
        time.sleep(0.25)                     # Linse einschwingen lassen
        kamera_anfrage(cfg, "/capture", 8)   # Bild aus dem Puffer der Kamera ist noch von vorher
        werte[pos], hell = schaerfe_messen(kamera_anfrage(cfg, "/capture", 8), bereich)
        return hell
    grob = list(range(0, FOKUS_MAX, 64)) + [FOKUS_MAX]
    for i, pos in enumerate(grob):
        hell = messen(pos)
        if i == 0 and hell < FOKUS_MIN_HELL:
            fokus_setzen(cfg, alt)
            raise ValueError(T("fokus.zu_dunkel"))
        if fortschritt:
            fortschritt(int(70 * (i + 1) / len(grob)))
    beste = max(werte, key=werte.get)
    fein = [p for p in range(max(0, beste - 48), min(FOKUS_MAX, beste + 48) + 1, 16) if p not in werte]
    for i, pos in enumerate(fein):
        messen(pos)
        if fortschritt:
            fortschritt(70 + int(30 * (i + 1) / max(1, len(fein))))
    beste = max(werte, key=werte.get)
    if werte[beste] < FOKUS_MIN_UNTERSCHIED * max(1, min(werte.values())):
        fokus_setzen(cfg, alt)
        raise ValueError(T("fokus.kein_motor"))
    fokus_setzen(cfg, beste)
    return beste, werte[beste]


def autofokus_speichern(pos, schaerfe):
    with config_sperre:
        roh = lade_gesamt()
        for e in roh["kameras"]:
            if e["id"] == P().id:
                e["fokus_wert"] = pos
        speichere_gesamt(roh)
    json_schreiben(P().ordner / "fokus.json", {"zeit": datetime.now().replace(microsecond=0).isoformat(),
                                               "wert": pos, "schaerfe": schaerfe})
    melde(f"Autofokus: Linse auf {pos} von {FOKUS_MAX} (Schärfe {schaerfe})")


def autofokus_starten():
    """Knopf „Jetzt scharfstellen“: Suchlauf im Hintergrund, Fortschritt über AUTOFOKUS[Kamera-ID]."""
    kid = P().id
    with autofokus_sperre:
        if AUTOFOKUS.get(kid, {}).get("laeuft"):
            return
        AUTOFOKUS[kid] = {"laeuft": True, "prozent": 0, "meldung": "", "fehler": False}

    def lauf():
        zustand = AUTOFOKUS[kid]
        try:
            if not P().foto_sperre.acquire(timeout=180):
                raise ValueError(T("kamera.beschaeftigt"))
            try:
                pos, schaerfe = autofokus_lauf(lade_config(), lambda n: zustand.update(prozent=n))
            finally:
                P().foto_sperre.release()
            autofokus_speichern(pos, schaerfe)
            zustand.update(meldung=T("fokus.fertig", wert=pos, max=FOKUS_MAX), fehler=False)
        except Exception as e:
            zustand.update(meldung=str(e), fehler=True)
            melde(f"Autofokus nicht möglich: {e}")
        finally:
            zustand.update(laeuft=False, prozent=100)
    threading.Thread(target=contextvars.copy_context().run, args=(lauf,), daemon=True, name=f"autofokus-{kid}").start()


def fokus_automatisch(cfg):
    """Vor einem Foto (Aufrufer hält P().foto_sperre): bei Fokus „auto“ einmal am Tag neu scharfstellen."""
    if cfg.get("fokus_modus") != "auto" or not fokus_moeglich():
        return
    zuletzt = json_lesen(P().ordner / "fokus.json", {}).get("zeit", "")
    try:
        if zuletzt and datetime.now() - datetime.fromisoformat(zuletzt) < timedelta(days=FOKUS_TAGE):
            return
    except ValueError:
        pass
    try:
        autofokus_speichern(*autofokus_lauf(cfg))
        cfg["fokus_wert"] = lade_config()["fokus_wert"]
    except ValueError as e:
        if str(e) == T("fokus.kein_motor"):          # nicht jedes Foto wieder probieren
            json_schreiben(P().ordner / "fokus.json", {"zeit": datetime.now().replace(microsecond=0).isoformat(),
                                                       "fehler": str(e)})
            melde(f"Autofokus: {e}")
    except Exception as e:
        melde(f"Autofokus übersprungen: {e}")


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
    vorher = json_lesen(P().laufzeit, {}).get("uptime_s")
    json_schreiben(P().laufzeit, {"uptime_s": jetzt, "reset_grund": status.get("reset_grund")})
    if vorher is not None and jetzt < vorher:
        grund = status.get("reset_grund")
        text = NEUSTART_GRUENDE.get(grund, f"Code {grund}" if grund is not None else "unbekannt")
        melde(f"Kamera wurde neu gestartet (vor {jetzt // 60} Min.) – Grund: {text}")


def bild_einstellungen_anwenden(cfg, status):
    """Belichtung und Bildregler, die von den Einstellungen abweichen, an die Kamera schicken. True = etwas geändert."""
    umgestellt = False
    for var, wert in belichtung_soll(cfg).items():
        if status.get(var) != wert:
            try:
                kamera_anfrage(cfg, f"/control?var={var}&val={wert}", 5)
                umgestellt = True
            except KameraHttpFehler as e:       # Sensor kennt die Einstellung nicht – Foto trotzdem machen
                if var not in _regler_gemeldet:
                    _regler_gemeldet.add(var)
                    melde(f"Kamera übernimmt die Einstellung {var}={wert} nicht ({e})")
    return umgestellt


def foto_machen(cfg, anzahl=1):
    """Holt Fotos in hoher Auflösung und stellt danach die alte Auflösung (fürs Livebild) wieder her.
    Die Auflösung wird nur einmal umgeschaltet, auch bei mehreren Fotos – häufiges Umschalten kann die
    ESP32-CAM aufhängen. Vorher wird die Belichtung (Automatik oder fest) eingestellt, falls nötig.
    Gibt eine Liste von (Zeitpunkt, JPEG-Daten) zurück."""
    status = {}
    try:
        status = json.loads(kamera_anfrage(cfg, "/status", 5))
        neustart_pruefen(status)
        kamera_info_merken(status)
        klima_aus_status(status)
    except KameraFehler:
        raise                       # Passwort falsch / fremdes Zertifikat: gar nicht erst weiterprobieren
    except Exception:
        pass
    alt = status.get("framesize")
    ziel = cfg["foto_aufloesung"]
    try:
        umgestellt = bild_einstellungen_anwenden(cfg, status)
        if alt != ziel:
            kamera_anfrage(cfg, f"/control?var=framesize&val={ziel}", 5)
            umgestellt = True
        if umgestellt:
            time.sleep(1.5)
        # erste Bilder nach dem Umschalten verwerfen (Belichtung regelt nach)
        for _ in range(2):
            kamera_anfrage(cfg, "/capture")
        fotos = []
        for i in range(anzahl):
            if i:
                time.sleep(1.5)     # Kamera Luft lassen, eindeutige Dateinamen (Sekunden)
            zeit = datetime.now().replace(microsecond=0)
            daten = kamera_anfrage(cfg, "/capture")
            Image.open(io.BytesIO(daten)).verify()
            fotos.append((zeit, daten))
    finally:
        if alt is not None and alt != ziel:
            try:
                kamera_anfrage(cfg, f"/control?var=framesize&val={alt}", 5)
            except Exception:
                pass
    return fotos


# ---------------------------------------------------------------- Analyse
def pixel(bild):
    """Alle Pixel eines Bildes (Pillow ≥ 12: get_flattened_data, getdata fällt in Pillow 14 weg)."""
    return bild.get_flattened_data() if hasattr(bild, "get_flattened_data") else bild.getdata()


def gruen_maske(bild, cfg):
    """Grüne Pixel im Messbereich → (Maske, Helligkeit, Anzahl Pixel im Messbereich)."""
    w, h = bild.size
    px = pixel(bild)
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
    return Image.frombytes("L", (w, h), bytes(werte)), helligkeit, max(1, (rx2 - rx1) * (ry2 - ry1))


def komponenten(maske):
    """Zusammenhängende grüne Flächen auf einem groben Raster (Blätter einer Pflanze werden
    leicht verbunden). Gibt (Label je Rasterpunkt, {Label: Größe}) zurück."""
    kw, kh = GROB
    klein = maske.resize((kw, kh), Image.BOX).point(lambda v: 255 if v > 20 else 0)
    klein = klein.filter(ImageFilter.MaxFilter(5))
    p = klein.tobytes()
    label = [0] * (kw * kh)
    groessen, aktuell = {}, 0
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
            groessen[aktuell] = n
    return label, groessen


def naechste_komponente(label, punkt, radius=SUCHRADIUS):
    """Die Fläche unter der Markierung einer Pflanze – oder die nächstgelegene im Umkreis
    (die Markierung muss nicht genau auf dem Stängel sitzen). 0 = nichts gefunden."""
    kw, kh = GROB
    x = min(kw - 1, max(0, int(punkt[0] * kw)))
    y = min(kh - 1, max(0, int(punkt[1] * kh)))
    if label[y * kw + x]:
        return label[y * kw + x]
    beste, abstand = 0, radius ** 2
    for i, l in enumerate(label):
        if l:
            yy, xx = divmod(i, kw)
            d = (xx - x) ** 2 + (yy - y) ** 2
            if d < abstand:
                beste, abstand = l, d
    return beste


def suchradien(punkte):
    """Wie weit jede Markierung neben ihrer Pflanze liegen darf: höchstens SUCHRADIUS, bei eng stehenden
    Pflanzen (z. B. 15 Keimlinge in einem Topf) nur bis zur halben Entfernung zur nächsten Markierung –
    sonst „findet“ eine Markierung, deren Pflanze gerade nicht zu sehen ist, die Nachbarpflanze."""
    kw, kh = GROB
    pts = [(p[0] * kw, p[1] * kh) if p else None for p in punkte]
    erg = []
    for i, a in enumerate(pts):
        andere = [math.dist(a, b) for j, b in enumerate(pts) if a and b and j != i]
        erg.append(max(3, min(SUCHRADIUS, int(min(andere) / 2))) if andere else SUCHRADIUS)
    return erg


def komponenten_maske(maske, label, ids):
    """Nur die Pixel der Maske, die zu den Flächen ids gehören."""
    kw, kh = GROB
    ids = set(ids)
    bereich = Image.frombytes("L", (kw, kh), bytes(255 if l in ids else 0 for l in label))
    return Image.composite(maske, Image.new("L", maske.size, 0), bereich.resize(maske.size, Image.NEAREST))


def messen(bild, cfg, punkte=None):
    """Misst ein Foto. punkte = Markierung je Pflanze ([x, y] als Anteil des Bildes) oder None.

    Jede Pflanze ist die grüne Fläche unter (bzw. nahe) ihrer Markierung. Solange die Pflanzen
    getrennt stehen, bekommt jede ihren eigenen Wert. Sind zwei oder mehr zu einer Fläche
    zusammengewachsen, lässt sich nicht mehr sagen, welches Blatt zu wem gehört: Dann gibt es
    für diese Pflanzen nur noch die gemeinsame Fläche (in „flaeche“), einzeln None.
    Ergebnis: maske (alle Pflanzen), helligkeit, flaeche (alle zusammen, % des Messbereichs),
    einzeln (je Pflanze % oder None), verbunden (z. B. "1+2"), teile [(Maske, [Pflanzen-Nr.])]."""
    bild = bild.convert("RGB")
    if bild.size != ANALYSE_GROESSE:
        bild = bild.resize(ANALYSE_GROESSE, Image.BILINEAR)
    maske, hell, roi_pixel = gruen_maske(bild, cfg)
    n = max(1, len(cfg["pflanzen"]))
    punkte = [p for p in (punkte or [])][:n]
    erg = {"helligkeit": hell, "einzeln": [None] * n, "verbunden": "", "teile": []}
    if n == 1 and not (punkte and punkte[0]):
        # Eine Pflanze ohne Markierung: größte grüne Fläche (oder alles Grüne)
        if cfg["nur_groesste_pflanze"]:
            label, groessen = komponenten(maske)
            if groessen:
                maske = komponenten_maske(maske, label, [max(groessen, key=groessen.get)])
        f = maske.histogram()[255] / roi_pixel * 100
        erg.update(maske=maske, flaeche=f, einzeln=[f], teile=[(maske, [1])])
        return erg
    label, _ = komponenten(maske)
    zu = {}                                   # Fläche → Nummern der Pflanzen darauf
    radien = suchradien(punkte)
    for i, p in enumerate(punkte, 1):
        if p:
            k = naechste_komponente(label, p, radien[i - 1])
            if k:
                zu.setdefault(k, []).append(i)
    gesamt = Image.new("L", maske.size, 0)
    for k, nrn in zu.items():
        m = komponenten_maske(maske, label, [k])
        if len(nrn) == 1:
            erg["einzeln"][nrn[0] - 1] = m.histogram()[255] / roi_pixel * 100
        erg["teile"].append((m, nrn))
        gesamt = ImageChops.lighter(gesamt, m)
    erg["verbunden"] = ",".join("+".join(map(str, nrn)) for nrn in sorted(zu.values()) if len(nrn) > 1)
    erg.update(maske=gesamt, flaeche=gesamt.histogram()[255] / roi_pixel * 100)
    return erg


def gelb_maske(bild):
    """Gelbe Pixel: Rot und Grün etwa gleich, kaum Blau, nicht zu dunkel. Braune Erde, Holz und Karton
    (Grün deutlich unter Rot bzw. zu blass/zu dunkel) zählen nicht – sie liegen oft direkt an der Pflanze."""
    w, h = bild.size
    out = bytearray(w * h)
    for i, (r, g, b) in enumerate(pixel(bild)):
        s = r + g + b
        if s > 240 and r * 0.8 < g <= r * 1.1 and b < 0.75 * min(r, g) and (r + g - 2 * b) > 0.3 * s:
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


def overlay(pfad, cfg, punkte=None):
    from PIL import ImageDraw, ImageFont
    bild = Image.open(pfad).convert("RGB").resize(ANALYSE_GROESSE)
    erg = messen(bild, cfg, punkte)
    _, gelb = gelb_anteil(bild, erg["maske"])
    farbig = bild.copy()
    for m, nrn in erg["teile"]:
        farbig.paste(pflanzen_farbe(nrn[0], css=False), mask=m)
    farbig.paste((255, 140, 0), mask=gelb)
    ergebnis = Image.blend(bild, farbig, 0.55)
    zeichnen = ImageDraw.Draw(ergebnis)
    w, h = ergebnis.size
    x1, y1, x2, y2 = cfg["roi"]
    if (x1, y1, x2, y2) != (0, 0, 1, 1):      # Messbereich einzeichnen
        zeichnen.rectangle([x1 * w, y1 * h, x2 * w - 1, y2 * h - 1], outline=(255, 220, 0), width=3)
    viele = len(punkte or []) > 4               # viele Pflanzen: kleinere Markierungen
    rm = 11 if viele else 13
    try:
        schrift = ImageFont.load_default(size=14 if viele else 18)
    except TypeError:                          # Pillow < 10.1
        schrift = ImageFont.load_default()
    for i, p in enumerate(punkte or [], 1):    # Markierungen der Pflanzen
        if p:
            x, y = p[0] * w, p[1] * h
            hell = pflanzen_farbe(i, css=False) == (255, 255, 255)
            schrift_farbe, rand = ((0, 0, 0), (0, 0, 0)) if hell else ((255, 255, 255), (255, 255, 255))
            zeichnen.ellipse([x - rm, y - rm, x + rm, y + rm], fill=pflanzen_farbe(i, css=False), outline=rand, width=2)
            try:
                zeichnen.text((x, y), str(i), fill=schrift_farbe, font=schrift, anchor="mm")
            except ValueError:                 # ältere Pillow (z. B. Raspberry Pi OS): Bitmap-Schrift ohne anchor
                zeichnen.text((x - 3 * len(str(i)), y - 6), str(i), fill=schrift_farbe, font=schrift)
    puffer = io.BytesIO()
    ergebnis.save(puffer, "JPEG", quality=85)
    return puffer.getvalue()


# ---------------------------------------------------------------- Messungen
def lese_messungen():
    if not P().mess_csv.exists():
        return []
    with P().mess_csv.open(newline="", encoding="utf-8") as f:
        return [z for z in csv.DictReader(f) if zeile_ok(z)]


def zeile_ok(z):
    """Vollständige Messzeile? Ein Stromausfall mitten im Schreiben kann eine halbe Zeile hinterlassen."""
    try:
        datetime.fromisoformat(z.get("zeit") or "")
        float(z.get("flaeche_prozent") or "")
        float(z.get("helligkeit") or "")
    except ValueError:
        return False
    return z.get("gemessen") in ("0", "1") and bool(z.get("datei"))


def csv_spalten_pruefen():
    """Ältere messungen.csv bekommen die neuen Spalten (leer) – einmalig, nichts geht verloren."""
    if P().mess_csv.exists():
        with P().mess_csv.open(newline="", encoding="utf-8") as f:
            kopf = next(csv.reader(f), [])
        if kopf and kopf != FELDER:
            schreibe_messungen(lese_messungen())


def schreibe_messungen(zeilen):
    tmp = P().mess_csv.with_suffix(".tmp")
    with tmp.open("w", newline="", encoding="utf-8") as f:
        wr = csv.DictWriter(f, FELDER, extrasaction="ignore", restval="")
        wr.writeheader()
        wr.writerows(zeilen)
        f.flush()
        os.fsync(f.fileno())                    # wie json_schreiben: Stromausfall darf die Messwerte nicht leeren
    ersetzen(tmp, P().mess_csv)


def lade_ausschluss(pfad=None):
    return set(json_lesen(pfad or P().ausschluss, {}).get("zeiten", []))


def speichere_ausschluss(zeiten, pfad=None):
    json_schreiben(pfad or P().ausschluss, {"zeiten": sorted(zeiten)})


def foto_werten(zeit, werten):
    """Schließt eine Messung aus (werten=False) oder nimmt sie wieder auf. Nichts wird gelöscht."""
    with P().sperre:
        aus = lade_ausschluss()
        (aus.discard if werten else aus.add)(zeit)
        speichere_ausschluss(aus)
    melde(f"Foto {zeit.replace('T', ' ')} " + ("wird wieder gewertet" if werten else "wird nicht gewertet"))
    if not werten:
        warnungen_erledigen(lambda w: w.get("foto_zeit") == zeit, "Foto wird nicht gewertet")


def lade_kamera_json(pfad=None):
    """kamera.json: Umhängungen der Kamera ("positionen") und die Markierungen der Pflanzen
    ("start_punkte" für Position 1, "punkte" in jeder späteren Position)."""
    return json_lesen(pfad or P().kamera, {})


def lade_positionen(pfad=None):
    return lade_kamera_json(pfad).get("positionen", [])


def speichere_positionen(pos, pfad=None, start_punkte=False):
    """Schreibt die Positionen; start_punkte=False lässt die Markierungen von Position 1 unverändert."""
    pfad = pfad or P().kamera
    d = lade_kamera_json(pfad)
    d["positionen"] = sorted(pos, key=lambda p: p["seit"])
    if start_punkte is not False:
        d["start_punkte"] = start_punkte
    json_schreiben(pfad, d)


def punkte_fuer(zeit=None, kj=None):
    """Markierungen der Pflanzen an der Kamera-Position, die zum Zeitpunkt zeit (ISO-Text) galt.
    zeit=None: aktuelle Position. None = keine Markierung (eine Pflanze, größte Fläche)."""
    kj = lade_kamera_json() if kj is None else kj
    gueltig = [p for p in sorted(kj.get("positionen", []), key=lambda p: p["seit"])
               if zeit is None or p["seit"] <= zeit]
    for p in reversed(gueltig):
        if "punkte" in p:
            return p["punkte"]
    return kj.get("start_punkte")


def datei_zeit(datei):
    """'2026-12-03/233002.jpg' → '2026-12-03T23:30:02'."""
    tag, rest = datei.split("/")[-2:]
    return f"{tag}T{rest[0:2]}:{rest[2:4]}:{rest[4:6]}"


def einzelwerte(m):
    """Rohwerte je Pflanze einer Messung (None = zusammengewachsen bzw. nicht gefunden)."""
    w = [m.get(f"pflanze{i}_prozent") or "" for i in range(1, MAX_PFLANZEN + 1)]
    if not any(w) and not m.get("verbunden"):
        # ältere Zeilen / eine Pflanze; 0 = Markierung hat nichts gefunden → kein Einzelwert
        f = float(m["flaeche_prozent"])
        return [f if f > 0 else None]
    return [float(v) if v else None for v in w]


EINMESS_FOTOS = SERIE   # so viele helle Fotos vor/nach dem Umhängen werden verglichen


def korrigiere(messungen, positionen=None, ausschluss=None):
    """Rechnet die Blattfläche über Kamera-Umhängungen hinweg auf einen Maßstab um.

    Nach jedem Umhängen wird die Fläche vorher (Median der letzten 3 hellen Fotos,
    normalerweise die Serie direkt vor dem Umhängen) mit der Fläche nachher (Median
    der ersten 3 hellen Fotos, die Serie direkt danach) verglichen. Daraus
    ergibt sich ein Faktor, mit dem alle späteren Werte multipliziert werden – so
    läuft die Kurve ohne Sprung weiter. Die Rohwerte in messungen.csv bleiben unverändert.
    Verglichen wird die Fläche aller Pflanzen zusammen; der Faktor gilt für jede einzelne.
    Ergänzt jede Messung um "position" (1, 2, …), "wert" (umgerechnete Gesamtfläche) und
    "werte" (umgerechnet je Pflanze, None = zusammengewachsen/nicht gefunden)."""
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
            # vorher 0 % (z. B. kaputte Kamera vor dem Tausch): kein Maßstab ×0 – dann bleibt der bisherige
            if vorher and nachher and statistics.median(nachher) > 0 and statistics.median(vorher) > 0:
                info["vorher"] = statistics.median(vorher)
                info["nachher"] = statistics.median(nachher)
                info["vorher_roh"] = statistics.median(float(m["flaeche_prozent"]) for m in alte)
                faktor = info["vorher"] / info["nachher"]
            info["faktor"] = faktor
        for m in eigene:
            m["wert"] = float(m["flaeche_prozent"]) * info["faktor"]
            m["werte"] = [None if v is None else v * info["faktor"] for v in einzelwerte(m)]
    for m in messungen:
        m.setdefault("wert", None)
        m.setdefault("werte", [])
    return infos


def tageswerte(messungen, wert=lambda m: m["wert"]):
    """Median der Blattfläche pro Tag und Wachstum gegenüber dem Vortag.
    wert: welche Zahl einer Messung (Standard: alle Pflanzen zusammen)."""
    tage = {}
    for m in messungen:
        if m["zaehlt"] and wert(m) is not None:
            tage.setdefault(m["zeit"][:10], []).append(wert(m))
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
                frueh = [wert(m) for m in messungen
                         if m["zaehlt"] and wert(m) is not None and m["zeit"][:10] == vorher[0]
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


def pflanzen_wert(i):
    """Wert-Funktion für tageswerte(): Pflanze Nr. i+1."""
    return lambda m: m["werte"][i] if i < len(m["werte"]) else None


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
    ersetzen(tmp, ordner / f"{tag}.jpg")
    st["archiv"][tag] = abstand
    speichere_status(st)


def erreichbarkeit():
    return json_lesen(P().erreichbar, {})


def erreichbarkeit_merken(ok, fehler=""):
    """Merkt sich, ob die Kamera antwortet, und protokolliert Ausfall und Rückkehr je einmal."""
    e = erreichbarkeit()
    jetzt = datetime.now().replace(microsecond=0)
    if ok:
        if e.get("fehler_seit"):
            dauer = (jetzt - datetime.fromisoformat(e["fehler_seit"])).total_seconds() / 60
            melde(f"Kamera wieder erreichbar (war {dauer:.0f} Min. weg)")
            if e.get("gewarnt"):
                benachrichtigen(T("kamera_zurueck.titel"), T("kamera_zurueck.text", minuten=f"{dauer:.0f}"),
                                nachsehen=False)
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
            benachrichtigen(T("kamera_weg.titel", minuten=f"{dauer:.0f}"), T("kamera_weg.text"))
    json_schreiben(P().erreichbar, e)


def kamera_ausfall():
    """Liefert (seit, Minuten, Fehler), wenn die Kamera länger als erlaubt nicht antwortet."""
    e = erreichbarkeit()
    cfg = lade_config()
    aktiv = cfg.get("frei_intervall") if cfg.get("modus") == "frei" else cfg["grow_laeuft"]
    if not e.get("fehler_seit") or pause_info() or not aktiv:
        return None
    seit = datetime.fromisoformat(e["fehler_seit"])
    minuten = (datetime.now() - seit).total_seconds() / 60
    if minuten < cfg["kamera_warnung_minuten"]:
        return None
    return seit, minuten, e.get("letzter_fehler", "")


def eine_runde(anzahl=1):
    """Fotografiert (anzahl Fotos am Stück) und wertet jedes aus. Gibt die Anzahl zurück."""
    cfg = lade_config()
    with P().foto_sperre:
        fokus_automatisch(cfg)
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


def auswerten(cfg, zeit, daten, nachtrag=False):
    """nachtrag=True: Foto aus dem Fotospeicher der Kamera (aufgenommen, als Planty nicht erreichbar war) – wird
    gemessen und archiviert, löst aber keine Prüfungen/Warnungen aus (die wären längst überholt)."""
    # Gemessen wird das gespeicherte Arbeitsfoto (800x600) – genau wie bei „Alle Fotos neu messen“,
    # damit live gemessene und neu gemessene Werte exakt übereinstimmen.
    ordner = P().fotos / zeit.strftime("%Y-%m-%d")
    ordner.mkdir(parents=True, exist_ok=True)
    datei = ordner / zeit.strftime("%H%M%S.jpg")
    Image.open(io.BytesIO(daten)).convert("RGB").resize(ANALYSE_GROESSE, Image.LANCZOS).save(
        datei, "JPEG", quality=88)
    bild = Image.open(datei).convert("RGB")
    erg = messen(bild, cfg, punkte_fuer(zeit.isoformat()))
    helligkeit, flaeche = erg["helligkeit"], erg["flaeche"]
    gemessen = helligkeit >= cfg["min_helligkeit"]
    gelb = gelb_anteil(bild, erg["maske"])[0] if gemessen else 0.0
    zeile = {"zeit": zeit.isoformat(), "datei": str(datei.relative_to(P().fotos).as_posix()),
             "flaeche_prozent": f"{flaeche:.4f}", "helligkeit": f"{helligkeit:.1f}",
             "gemessen": int(gemessen), "gelb_prozent": f"{gelb:.2f}" if gemessen else "",
             "verbunden": erg["verbunden"] if gemessen else ""}
    for i, v in enumerate(erg["einzeln"], 1):
        zeile[f"pflanze{i}_prozent"] = "" if v is None or not gemessen else f"{v:.4f}"
    with P().sperre:
        # Wurde der Grow abgeschlossen (oder auf Freecam umgestellt), während das Foto lief? Dann gehört es
        # zu keinem Grow mehr – sonst stünde es als erste (falsche) Messung im nächsten Grow.
        jetzt_cfg = lade_config()
        if not jetzt_cfg["grow_laeuft"] or jetzt_cfg.get("modus") == "frei":
            datei.unlink(missing_ok=True)
            try:
                ordner.rmdir()
            except OSError:
                pass
            melde(f"Foto von {zeit:%H:%M:%S} verworfen – der Grow wurde inzwischen abgeschlossen")
            return
        csv_spalten_pruefen()
        neu = not P().mess_csv.exists()
        if not neu:
            with P().mess_csv.open("rb") as f:          # letzte Zeile abgerissen? → neue Zeile beginnen
                f.seek(0, os.SEEK_END)
                if f.tell():
                    f.seek(-1, os.SEEK_END)
                    if f.read(1) != b"\n":
                        with P().mess_csv.open("ab") as g:
                            g.write(b"\r\n")
        with P().mess_csv.open("a", newline="", encoding="utf-8") as f:
            wr = csv.DictWriter(f, FELDER, restval="")
            if neu:
                wr.writeheader()
            wr.writerow(zeile)
        if gemessen:
            archiv_pruefen(cfg, lade_status(), zeit, daten)
    if gemessen and not nachtrag:
        try:
            anzeige_auswerten(cfg, zeit, daten)
        except Exception as e:
            melde(f"Anzeige ablesen fehlgeschlagen: {e}")
        try:
            kamera_bewegung_pruefen(cfg, zeit, bild)
        except Exception as e:
            melde(f"Prüfung „Kamera bewegt“ fehlgeschlagen: {e!r}")
        try:
            substrat_auswerten(cfg, zeit, bild)
        except Exception as e:
            melde(f"Substrat auswerten fehlgeschlagen: {e!r}")
        try:
            schaedlinge_nebenbei(cfg, zeit, bild)
        except Exception as e:
            melde(f"Gelbtafel zählen fehlgeschlagen: {e!r}")
    if gemessen:
        einzeln = ""
        if len(cfg["pflanzen"]) > 1:
            verbunden = {nr for g in erg["verbunden"].split(",") for nr in g.split("+") if nr}
            if len(cfg["pflanzen"]) <= 4:
                einzeln = " – " + ", ".join(
                    f"{p['name']}: " + (f"{v:.2f} %" if v is not None else
                                        "zusammen" if str(i) in verbunden else "nicht gefunden")
                    for i, (p, v) in enumerate(zip(cfg["pflanzen"], erg["einzeln"]), 1))
            else:                                   # viele Pflanzen: nur zählen (Einzelwerte stehen in der CSV)
                e_, z_ = sum(v is not None for v in erg["einzeln"]), len(verbunden)
                einzeln = (f" – {len(cfg['pflanzen'])} Pflanzen: {e_} einzeln, {z_} zusammen, "
                           f"{len(cfg['pflanzen']) - e_ - z_} nicht gefunden")
        melde(("Foto aus dem Kameraspeicher " + f"({zeit:%d.%m. %H:%M})" if nachtrag else "Foto")
              + f": Blattfläche {flaeche:.2f} % (Helligkeit {helligkeit:.0f})" + einzeln
              + (f", davon gelb {gelb:.1f} %" if gelb >= 1 else ""))
        if nachtrag:
            return
        einmessen_melden()
        zusammenwachsen_melden(cfg, erg)
    else:
        melde(f"Foto {f'aus dem Kameraspeicher ({zeit:%d.%m. %H:%M}) ' if nachtrag else ''}zu dunkel "
              f"(Helligkeit {helligkeit:.0f}) – nicht gemessen")
    if nachtrag:
        return
    try:
        pruefen(cfg)
    except Exception as e:
        melde(f"Fehler bei den Prüfungen: {e}")


def zusammenwachsen_melden(cfg, erg):
    """Einmaliger Hinweis, wenn Pflanzen zu einer Fläche zusammenwachsen (oder eine verschwindet)."""
    namen = [p["name"] for p in cfg["pflanzen"]]
    bekannt = set(zustand("verbunden_gemeldet") or [])
    neu = [g for g in erg["verbunden"].split(",") if g and g not in bekannt]
    if neu:                                         # eine Warnung je Foto, auch wenn mehrere Gruppen neu sind
        nrn = sorted({int(i) for g in neu for i in g.split("+")})
        wer = (T("wort.und").join(namen[i - 1] for i in nrn) if len(nrn) <= 4
               else T("warn.verbunden_viele", n=len(nrn), nummern=", ".join(map(str, nrn))))
        warnen("verbunden", "warn.verbunden", {"wer": wer})
        zustand("verbunden_gemeldet", sorted(bekannt | set(neu)))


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
        melde(f"Kamera-Position {letzte['nr']} eingemessen: Pflanzen im Bild vorher {letzte['vorher_roh']:.2f} %, "
              f"jetzt {letzte['nachher']:.2f} % → Maßstab ×{letzte['faktor']:.3f} gegenüber Position 1")
        werte = [float(m["flaeche_prozent"]) for m in hell]
        streuung = (max(werte) - min(werte)) / max(statistics.median(werte), 1e-9)
        verhaeltnis = letzte["nachher"] / max(letzte["vorher_roh"], 1e-9)
        if streuung > 0.10:
            warnen("einmessen", "warn.einmessen_unsicher",
                   {"n": len(werte), "von": f"{min(werte):.2f}", "bis": f"{max(werte):.2f}"}, hell[-1])
        elif not 0.5 <= verhaeltnis <= 2.0:
            warnen("einmessen", "warn.massstab",
                   {"vorher": f"{letzte['vorher_roh']:.2f}", "nachher": f"{letzte['nachher']:.2f}"}, hell[-1])


# ---------------------------------------------------------------- Warnungen
def lade_warnungen():
    w = json_lesen(P().warnungen, {})
    w.setdefault("liste", [])
    w.setdefault("zustand", {})
    return w


def speichere_warnungen(w):
    json_schreiben(P().warnungen, w)


def offene_warnungen():
    return [w for w in lade_warnungen()["liste"] if w.get("offen")]


def warnen(art, schluessel, werte=None, messung=None, foto_pfad=None):
    """Legt eine Warnung an (oben auf der Seite, im Protokoll, Desktop, Telegram). Gespeichert wird der
    Schlüssel ins Sprachpaket (<schluessel>.titel / .text) mit den Werten – angezeigt in der gewählten Sprache."""
    werte = {k: str(v) for k, v in (werte or {}).items()}
    titel, text = T(schluessel + ".titel", **werte), T(schluessel + ".text", **werte)
    with P().warn_sperre:
        w = lade_warnungen()
        nr = max((x["id"] for x in w["liste"]), default=0) + 1
        eintrag = {"id": nr, "zeit": datetime.now().replace(microsecond=0).isoformat(),
                   "art": art, "schluessel": schluessel, "werte": werte, "offen": True}
        if messung:
            eintrag.update(foto=messung["datei"], foto_zeit=messung["zeit"])
        w["liste"].append(eintrag)
        speichere_warnungen(w)
    melde(f"WARNUNG: {titel} – {text}")
    foto = P().fotos / messung["datei"] if messung and messung.get("datei") else foto_pfad
    benachrichtigen(titel, text, foto, nachsehen=art != "verbunden", art=art)


WINDOWS_MELDUNG = r"""
[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] > $null
[Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType = WindowsRuntime] > $null
$x = New-Object Windows.Data.Xml.Dom.XmlDocument
$x.LoadXml($env:PLANTY_MELDUNG)
$app = '{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\WindowsPowerShell\v1.0\powershell.exe'
[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier($app).Show([Windows.UI.Notifications.ToastNotification]::new($x))
"""


def desktop_meldung(titel, text):
    """Benachrichtigung auf dem Bildschirm: Linux notify-send, Windows Infobereich (über PowerShell, ohne Fenster).
    Läuft nebenher – fehlt das Werkzeug (Raspberry Pi ohne Desktop), passiert einfach nichts."""
    try:
        if os.name == "nt":
            xml = (f"<toast><visual><binding template=\"ToastGeneric\"><text>{html.escape(titel)}</text>"
                   f"<text>{html.escape(text)}</text></binding></visual></toast>")
            subprocess.Popen(["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                              "-Command", WINDOWS_MELDUNG], env=dict(os.environ, PLANTY_MELDUNG=xml),
                             stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             **OHNE_FENSTER)
        else:
            subprocess.run(["notify-send", "-a", "Planty healthcare", "-i", str(BASIS / "icon.svg"), titel, text],
                           timeout=5, capture_output=True)
    except Exception:
        pass


def benachrichtigen(titel, text, foto=None, nachsehen=True, art="kamera_weg"):
    """Meldung als Desktop-Benachrichtigung (je Kamera abschaltbar) und über Telegram an alle Konten,
    die diese Art von Nachricht für diese Kamera bekommen sollen (legt ein Admin unter Konten fest)."""
    cfg = lade_config()
    if cfg["benachrichtigen"] or art in NOTFALL_NACHRICHTEN:
        desktop_meldung(f"Planty: {cfg['name']} – {titel}", text)
    telegram_verteilen(art, P().id, telegram_text(cfg["name"], titel, text, nachsehen), foto)


# ---------------------------------------------------------------- Telegram
# Planty schickt nur Nachrichten an Telegram (ausgehend, HTTPS). Von außen ist nichts erreichbar,
# es muss kein Port geöffnet werden. Token und Chat-ID stehen in config.json (nicht im Repository).
TELEGRAM_API = "https://api.telegram.org/bot{token}/{methode}"
TELEGRAM_TOKEN_MUSTER = re.compile(r"^\d{5,}:[A-Za-z0-9_-]{30,}$")


# Wer welche Nachrichten bekommt, legt ein Admin je Konto fest (Seite 👤 Konto → Konten): Gruppen „Pflanzen“
# (wer sich um die Pflanzen kümmert) und „Technik“ (wer sich um Kameras, Rechner und Zugang kümmert), darunter jede
# Nachricht einzeln, dazu die Kameras. Jede Person verbindet ihr eigenes Telegram über einen Link mit Code.
NACHRICHTEN = {
    "pflanzen": ("gelb", "sprung", "verbunden", "licht_aus", "licht_morgen", "kaelte", "hitze"),
    "technik": ("kamera_weg", "zertifikat", "einmessen", "speicher", "anmeldung", "zugang"),
}
ALLE_NACHRICHTEN = [a for gruppe in NACHRICHTEN.values() for a in gruppe]
# Später dazugekommene Nachrichten: wer die Pflanzen-Nachrichten schon bekommt, bekommt sie auch (einmalig ergänzt)
NACHRICHTEN_NEU = {2: ("kaelte", "hitze")}
NACHRICHTEN_STAND = max(NACHRICHTEN_NEU)
TELEGRAM_LINK_TAGE = 7                  # so lange gilt ein Verbinden-Link
TELEGRAM_WECKEN = threading.Event()     # sofort nach „/start <Code>“ sehen (neuer Link, „Prüfen“)
_tg_abholen = {"offset": None, "fehler": "", "sperre": threading.Lock()}


def lade_telegram():
    """Der Bot (gilt für alle): Token, Name, Versand an/aus. Die Chats stehen bei den Konten."""
    t = lade_gesamt().get("telegram") or {}
    return {"token": t.get("token", ""), "an": bool(t.get("an")), "bot_name": t.get("bot_name", "")}


def konto_telegram(k):
    """Telegram-Einstellungen eines Kontos (lesbar): chat, chat_name, arten, kameras (None = alle), link, link_bis.
    Ohne Festlegung: Admins bekommen alles, Wächter die Pflanzen-Nachrichten."""
    t = k.get("telegram") if isinstance(k.get("telegram"), dict) else {}
    arten = t.get("arten")
    if not isinstance(arten, list):
        arten = list(ALLE_NACHRICHTEN) if k.get("rolle") == "admin" else list(NACHRICHTEN["pflanzen"])
    else:
        stand = t.get("arten_stand", 1)
        for s, dazu in NACHRICHTEN_NEU.items():
            if stand < s and any(a in arten for a in NACHRICHTEN["pflanzen"]):
                arten = arten + [a for a in dazu if a not in arten]
    kameras = t.get("kameras")
    return {"chat": entschluesseln(t.get("chat")) or "", "chat_name": entschluesseln(t.get("chat_name")) or "",
            "arten": [a for a in arten if a in ALLE_NACHRICHTEN],
            "kameras": kameras if isinstance(kameras, list) else None,
            "link": entschluesseln(t.get("link")) or "", "link_bis": float(t.get("link_bis") or 0)}


def telegram_konto_aendern(kid, **neu):
    """Telegram-Teil eines Kontos ändern. chat/chat_name/link werden verschlüsselt, None löscht einen Eintrag."""
    def aendern(e):
        t = e.get("telegram") if isinstance(e.get("telegram"), dict) else {}
        for k, v in neu.items():
            if v is None:
                t.pop(k, None)
            elif k in ("chat", "chat_name", "link"):
                t[k] = verschluesseln(str(v))
            else:
                t[k] = v
        e["telegram"] = t
    konto_aendern(kid, aendern)


def telegram_empfaenger(art, kamera_id=None):
    """Chats, die diese Nachricht bekommen sollen. kamera_id=None: betrifft keine bestimmte Kamera."""
    chats = []
    for k in lade_konten():
        t = konto_telegram(k)
        notfall = art in NOTFALL_NACHRICHTEN             # Brandverdacht: an alle, egal was ausgewählt ist
        if (t["chat"] and (notfall or art in t["arten"]) and t["chat"] not in chats
                and (notfall or kamera_id is None or t["kameras"] is None or kamera_id in t["kameras"])):
            chats.append(t["chat"])
    return chats


def telegram_verteilen(art, kamera_id, nachricht, foto=None):
    """Schickt die Nachricht im Hintergrund an jeden passenden Chat."""
    tg = lade_telegram()
    if not (tg["an"] and tg["token"]):
        return
    for chat in telegram_empfaenger(art, kamera_id):
        threading.Thread(target=contextvars.copy_context().run, args=(telegram_mit_wiederholung, tg, chat, nachricht, foto),
                         daemon=True).start()


def telegram_link_neu(kid):
    """Neuer Verbinden-Link für ein Konto (der Code steht verschlüsselt beim Konto, damit Admin und Person ihn
    wieder ansehen können). Gibt den Code zurück."""
    code = secrets.token_urlsafe(18)                 # Zeichen, die Telegram im Start-Parameter erlaubt
    telegram_konto_aendern(kid, link=code, link_bis=time.time() + TELEGRAM_LINK_TAGE * 86400)
    TELEGRAM_WECKEN.set()
    return code


def telegram_link_url(bot, code):
    return f"https://t.me/{urllib.parse.quote(bot)}?start={code}"


def telegram_abholen():
    """Sieht nach, ob jemand seinen Verbinden-Link geöffnet und im Bot auf „Start“ getippt hat (Telegram schickt
    dann „/start <Code>“). Nur ausgehend (getUpdates), Planty bleibt von außen unerreichbar.
    Gibt die Liste der neu verbundenen Konten zurück."""
    tg = lade_telegram()
    offen = {}
    for k in lade_konten():
        t = konto_telegram(k)
        if t["link"] and t["link_bis"] > time.time():
            offen[t["link"]] = k
    if not tg["token"] or not offen:
        return []
    with _tg_abholen["sperre"]:
        felder = {"timeout": 0, "allowed_updates": json.dumps(["message"])}
        if _tg_abholen["offset"] is not None:
            felder["offset"] = _tg_abholen["offset"]
        updates = telegram_api(tg["token"], "getUpdates", felder) or []
        neu = []
        for u in updates:
            _tg_abholen["offset"] = max(_tg_abholen["offset"] or 0, int(u.get("update_id", 0)) + 1)
            m = u.get("message") or {}
            teile = (m.get("text") or "").strip().split(maxsplit=1)
            chat = m.get("chat") or {}
            if len(teile) != 2 or teile[0] not in ("/start", f"/start@{tg['bot_name']}") or "id" not in chat:
                continue
            # als Bytes vergleichen: compare_digest wirft bei Text mit Umlauten (jeder kann dem Bot so etwas schicken)
            eingabe = teile[1].strip().encode()
            k = next((k for c, k in offen.items() if hmac.compare_digest(c.encode(), eingabe)), None)
            if not k:
                continue
            name = chat.get("first_name") or chat.get("title") or chat.get("username") or str(chat["id"])
            telegram_konto_aendern(k["id"], chat=str(chat["id"]), chat_name=name, link=None, link_bis=None)
            offen = {c: x for c, x in offen.items() if x["id"] != k["id"]}
            melde(f"Telegram mit Konto {k['id']} verbunden")
            neu.append(k)
            try:
                telegram_senden(tg, str(chat["id"]), telegram_text(socket.gethostname(), T("telegram.verbunden_titel"),
                                T("telegram.verbunden_text", name=konto_name(k)), nachsehen=False))
            except ValueError as e:
                melde(f"Telegram: Begrüßung nicht verschickt ({e})")
        return neu


def telegram_waechter():
    """Läuft im Hintergrund: Solange ein Verbinden-Link offen ist, alle 15 Sekunden nachsehen."""
    while True:
        warten = 300
        try:
            if any(konto_telegram(k)["link_bis"] > time.time() for k in lade_konten()):
                warten = 15
                telegram_abholen()
            _tg_abholen["fehler"] = ""
        except Exception as e:
            if str(e) != _tg_abholen["fehler"]:          # nicht alle 15 s dieselbe Zeile ins Protokoll
                _tg_abholen["fehler"] = str(e)
                melde(f"Telegram: Verbinden-Links nicht abrufbar ({e})")
        TELEGRAM_WECKEN.wait(warten)
        TELEGRAM_WECKEN.clear()


def telegram_umstellen():
    """Bis Dezember 2026 gab es einen Chat für alles. Er gehört jetzt zum ersten Admin-Konto (bekommt alles)."""
    with config_sperre:
        roh = lade_gesamt()
        t = roh.get("telegram")
        if not (isinstance(t, dict) and t.get("chat_id")):
            return
        admin = next((k for k in konten_roh(roh) if k.get("rolle") == "admin" and k.get("hash")), None)
        if not admin:
            return                                   # erst, wenn es ein Admin-Konto gibt
        admin["telegram"] = {"chat": verschluesseln(str(t["chat_id"])),
                             "chat_name": verschluesseln(t.get("chat_name") or str(t["chat_id"])),
                             "arten": list(ALLE_NACHRICHTEN)}
        for k in ("chat_id", "chat_name"):
            t.pop(k, None)
        speichere_gesamt(roh)
    melde(f"Telegram: bisheriger Chat gehört jetzt zum Konto {admin['id']} (bekommt alle Nachrichten)")


class TelegramFehler(ValueError):
    def __init__(self, text, netz=False):
        super().__init__(text)
        self.netz = netz                # Internet weg → Wiederholen lohnt sich


def telegram_api(token, methode, felder, foto=None, timeout=20):
    """Ruft die Bot-API auf. foto = (Dateiname, JPEG-Daten) → multipart. Fehler → ValueError mit Text."""
    url = TELEGRAM_API.format(token=token, methode=methode)
    if foto:
        grenze = f"----planty{int(time.time() * 1000)}"
        teile = []
        for k, v in felder.items():
            teile.append(f'--{grenze}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode())
        teile.append(f'--{grenze}\r\nContent-Disposition: form-data; name="photo"; filename="{foto[0]}"\r\n'
                     f'Content-Type: image/jpeg\r\n\r\n'.encode() + foto[1] + b"\r\n")
        teile.append(f"--{grenze}--\r\n".encode())
        daten, typ = b"".join(teile), f"multipart/form-data; boundary={grenze}"
    else:
        daten, typ = urllib.parse.urlencode(felder).encode(), "application/x-www-form-urlencoded"
    anfrage = urllib.request.Request(url, daten, {"Content-Type": typ})
    try:
        with urllib.request.urlopen(anfrage, timeout=timeout) as r:
            antwort = json.loads(r.read())
    except urllib.error.HTTPError as e:
        try:
            antwort = json.loads(e.read())
        except ValueError:
            raise TelegramFehler(T("telegram.fehler_code", code=e.code)) from None
    except (urllib.error.URLError, OSError) as e:
        raise TelegramFehler(T("telegram.fehler_netz", grund=getattr(e, "reason", e)), netz=True) from None
    if not antwort.get("ok"):
        if antwort.get("error_code") in (401, 404):
            raise TelegramFehler(T("telegram.fehler_token"))
        raise TelegramFehler(T("telegram.fehler_meldung", text=antwort.get("description", "?")))
    return antwort.get("result")


def telegram_text(kamera, titel, text, nachsehen=True):
    e = html.escape
    symbol = "⚠️" if nachsehen else "ℹ️"
    return (f"🌱 <b>Planty · {e(kamera)}</b>\n{symbol} <b>{e(titel)}</b>\n\n{e(text)}"
            + ("\n\n" + T("telegram.nachsehen") if nachsehen else ""))


def telegram_senden(tg, chat, nachricht, foto=None):
    """Schickt die Nachricht an einen Chat – mit Foto (Pfad), falls vorhanden. Foto-Beschriftung max. 1024 Zeichen."""
    felder = {"chat_id": chat, "parse_mode": "HTML"}
    if foto and Path(foto).is_file() and len(nachricht) <= 1024:
        telegram_api(tg["token"], "sendPhoto", dict(felder, caption=nachricht),
                     (Path(foto).name, Path(foto).read_bytes()))
    else:
        telegram_api(tg["token"], "sendMessage", dict(felder, text=nachricht[:4096]))
        if foto and Path(foto).is_file():
            telegram_api(tg["token"], "sendPhoto", felder, (Path(foto).name, Path(foto).read_bytes()))


def telegram_mit_wiederholung(tg, chat, nachricht, foto=None):
    """Im Hintergrund: bis zu 4 Versuche (Internet kurz weg), Fehler ins Protokoll."""
    for warten in (0, 30, 120, 600):
        time.sleep(warten)
        try:
            telegram_senden(tg, chat, nachricht, foto)
            return
        except ValueError as e:
            fehler = str(e)
            if not getattr(e, "netz", False):
                break                   # z. B. falscher Token – Wiederholen hilft nicht
    melde(f"Telegram-Nachricht nicht verschickt: {fehler}")


# ---------------------------------------------------------------- Speicherplatz
# Gilt für alle Kameras: Planty prüft regelmäßig den freien Platz dort, wo es schreibt (daten/ und die
# Archivordner), und warnt einmal bei „knapp“ und – falls gewünscht – noch einmal bei „voll“.
SPEICHER_STANDARD = {"warnen": True, "grenze_gb": 2.0, "voll_warnen": True}
SPEICHER_VOLL_MB = 200              # darunter gilt der Speicher als voll (neue Fotos schlagen bald fehl)
SPEICHER_PRUEFEN_MIN = 5
SPEICHER_ZUSTAND = DATEN / "speicher.json"
SPEICHER_WECKEN = threading.Event()  # sofort neu prüfen (nach Einstellungen oder Löschen)
STUFEN = ("ok", "knapp", "voll")


def lade_speicher():
    s = dict(SPEICHER_STANDARD)
    gespeichert = lade_gesamt().get("speicher")
    if isinstance(gespeichert, dict):
        s.update(gespeichert)
    return s


def speicher_orte():
    """[(Ordner, frei in Bytes)] – je Laufwerk einmal, auf das Planty schreibt (daten/ und Archivordner)."""
    ordner = [DATEN]
    for e in lade_gesamt().get("kameras", []):
        a = e.get("archiv_ordner") or str(standard_archiv(e.get("name") or "Kamera"))
        ordner.append(Path(os.path.expanduser(a)))
    erg, geraete = [], set()
    for o in ordner:
        vorhanden = o
        while not vorhanden.exists() and vorhanden != vorhanden.parent:
            vorhanden = vorhanden.parent        # Archivordner noch nicht angelegt → Laufwerk darüber
        try:
            geraet = vorhanden.stat().st_dev
            if geraet in geraete:
                continue
            geraete.add(geraet)
            erg.append((o, shutil.disk_usage(vorhanden).free))
        except OSError:
            continue
    return erg


def platz_text(b):
    if b >= 1e9:
        return f"{b / 1e9:.1f} GB"
    return f"{b / 1e6:.0f} MB" if b >= 1e6 else f"{b / 1e3:.0f} KB"


def speicher_stufe(frei, s, alt="ok"):
    """ok/knapp/voll. Zurück zu einer niedrigeren Stufe erst mit 10 % Luft, damit es nicht hin- und herspringt."""
    def grenze(bytes_, stufe):
        return bytes_ * (1.1 if STUFEN.index(alt) >= STUFEN.index(stufe) else 1)
    if s["voll_warnen"] and frei < grenze(SPEICHER_VOLL_MB * 1e6, "voll"):
        return "voll"
    if s["warnen"] and frei < grenze(float(s["grenze_gb"]) * 1e9, "knapp"):
        return "knapp"
    return "ok"


def speicher_pruefen():
    orte = speicher_orte()
    if not orte:
        return
    ordner, frei = min(orte, key=lambda x: x[1])
    z = json_lesen(SPEICHER_ZUSTAND, {})
    alt = z.get("stufe") if z.get("stufe") in STUFEN else "ok"
    neu = speicher_stufe(frei, lade_speicher(), alt)
    if neu == alt:
        return
    json_schreiben(SPEICHER_ZUSTAND, {"stufe": neu, "seit": datetime.now().replace(microsecond=0).isoformat(),
                                      "frei": frei, "ordner": str(ordner)})
    if STUFEN.index(neu) > STUFEN.index(alt):
        werte = {"frei": platz_text(frei), "ordner": str(ordner)}
        if neu == "voll":
            titel, text = T("speicher.voll.titel", **werte), T("speicher.voll.text", **werte)
        else:
            titel, text = T("speicher.knapp.titel", **werte), T("speicher.knapp.text", **werte)
        melde(f"WARNUNG: Speicherplatz {neu} – noch {platz_text(frei)} frei ({ordner})")
        benachrichtigen_allgemein(titel, text, "speicher")
    else:
        melde(f"Speicherplatz {'wieder ausreichend' if neu == 'ok' else 'nur noch knapp statt voll'}: "
              f"{platz_text(frei)} frei ({ordner})")


def benachrichtigen_allgemein(titel, text, art):
    """Meldung, die keine bestimmte Kamera betrifft: Desktop (wenn bei einer Kamera eingeschaltet) und Telegram
    an alle Konten mit dieser Nachrichtenart (Speicher, Anmeldungen, Zugang)."""
    kameras = lade_gesamt().get("kameras", [])
    if not kameras or any(e.get("benachrichtigen", True) for e in kameras):
        desktop_meldung(f"Planty – {titel}", text)
    telegram_verteilen(art, None, telegram_text(socket.gethostname(), titel, text))


def speicher_waechter():
    while True:
        try:
            speicher_pruefen()
        except Exception as e:
            melde(f"Fehler bei der Speicherprüfung: {e!r}")
        SPEICHER_WECKEN.wait(SPEICHER_PRUEFEN_MIN * 60)
        SPEICHER_WECKEN.clear()


def speicher_formular(form):
    """POST /speicher: Einstellungen der Speicherwarnung (gilt für alle Kameras)."""
    try:
        grenze = float(form.get("grenze_gb", [""])[0].strip().replace(",", "."))
        if not 0.5 <= grenze <= 10000:
            raise ValueError
    except ValueError:
        raise ValueError(T("speicher.fehler_grenze")) from None
    s = {"warnen": "warnen" in form, "grenze_gb": grenze, "voll_warnen": "voll_warnen" in form}
    with config_sperre:
        roh = lade_gesamt()
        roh["speicher"] = s
        speichere_gesamt(roh)
    SPEICHER_WECKEN.set()
    melde(f"Speicherwarnung: {'an' if s['warnen'] else 'aus'} (unter {grenze:g} GB), "
          f"bei vollem Speicher: {'an' if s['voll_warnen'] else 'aus'}")
    return T("speicher.ok")


def messbilder():
    """[(Datei, Aufnahmezeit)] der Arbeitsfotos (Messbilder) des laufenden Grows; fremde Dateien zählen nicht."""
    erg = []
    for f in sorted(P().fotos.rglob("*.jpg")):
        try:
            erg.append((f, datetime.fromisoformat(datei_zeit(f.relative_to(P().fotos).as_posix()))))
        except (ValueError, IndexError):
            pass
    return erg


def messbilder_info():
    """(Anzahl, Bytes) der Messbilder dieser Kamera."""
    n = groesse = 0
    for f, _ in messbilder():
        try:
            groesse += f.stat().st_size
            n += 1
        except OSError:
            pass
    return n, groesse


def messbilder_loeschen(behalten_tage):
    """Löscht Messbilder des laufenden Grows: behalten_tage=0 alle, sonst bleiben die der letzten Tage.
    Messwerte, Tagesfotos, Tagebuch und abgeschlossene Grows bleiben unberührt. Gibt (Anzahl, Bytes) zurück."""
    grenze = datetime.now() - timedelta(days=behalten_tage)
    n = groesse = 0
    for f, zeit in messbilder():                # nur Planty-Fotos, fremde Dateien bleiben
        if behalten_tage and zeit >= grenze:
            continue
        try:
            groesse += f.stat().st_size
            f.unlink()
            n += 1
        except OSError:
            pass
    for d in P().fotos.iterdir():
        if d.is_dir() and not any(d.iterdir()):
            d.rmdir()
    wie = {0: "alle", 1: "alle außer den letzten 24 Std."}.get(behalten_tage,
                                                             f"alle außer den letzten {behalten_tage} Tage")
    melde(f"Messbilder gelöscht ({wie}): {n} Fotos, {platz_text(groesse)} – Messwerte bleiben erhalten")
    SPEICHER_WECKEN.set()
    return n, groesse


def speicher_hinweis():
    """Hinweis oben auf jeder Seite, solange der Speicher knapp oder voll ist."""
    z = json_lesen(SPEICHER_ZUSTAND, {})
    if z.get("stufe") not in ("knapp", "voll"):
        return ""
    orte = speicher_orte()
    ordner, frei = min(orte, key=lambda x: x[1]) if orte else (z.get("ordner", ""), z.get("frei", 0))
    werte = {"frei": platz_text(frei), "ordner": html.escape(str(ordner))}
    if z["stufe"] == "voll":
        titel, text, farbe = T("speicher.voll.titel", **werte), T("speicher.voll.text", **werte), "var(--gefahr)"
    else:
        titel, text, farbe = T("speicher.knapp.titel", **werte), T("speicher.knapp.text", **werte), "#e69500"
    return f"""<div class="karte" style="border:3px solid {farbe}">
<h3 style="margin-top:0">💾 {titel}</h3><p>{text}</p></div>"""


def speicher_karte(meldung="", fehler=False):
    """Einstellungen der Speicherwarnung (gilt für alle Kameras) mit dem aktuellen freien Platz."""
    s = lade_speicher()
    e = html.escape
    zeilen = "".join(f"<tr><td>{e(str(o))}</td><td>{platz_text(f)}</td></tr>" for o, f in speicher_orte())
    if meldung:
        farbe = "var(--gefahr)" if fehler else "var(--plus)"
        meldung = (f'<p style="border-left:4px solid {farbe};padding:6px 10px;background:var(--bg)">'
                   f'<b>{e(meldung)}</b></p>')
    return f"""<div class="karte" id="speicher"><h3 style="margin-top:0">{T("speicher.titel")}{hilfe_knopf("speicher")}</h3>
{meldung}<p class="klein">{T("speicher.erklaerung", minuten=SPEICHER_PRUEFEN_MIN)}</p>
<table><tr><th>{T("speicher.ordner")}</th><th>{T("speicher.frei")}</th></tr>{zeilen}</table>
<form method="post" action="/speicher#speicher">
<label><input type="checkbox" name="warnen" {"checked" if s["warnen"] else ""}> {T("speicher.warnen")}</label>
<label>{T("speicher.grenze")}</label>
<input type="number" name="grenze_gb" value="{s["grenze_gb"]:g}" step="0.1" min="0.5" max="10000" required>
<label><input type="checkbox" name="voll_warnen" {"checked" if s["voll_warnen"] else ""}> {T("speicher.voll_warnen", mb=SPEICHER_VOLL_MB)}</label>
<p><button>{T("knopf.speichern")}</button></p></form></div>"""


def warnungen_erledigen(passt, grund, nr=None):
    """Schließt offene Warnungen, auf die passt(w) zutrifft (oder die mit Nummer nr)."""
    with P().warn_sperre:
        w = lade_warnungen()
        erledigt = []
        for x in w["liste"]:
            if x.get("offen") and (x["id"] == nr if nr is not None else passt(x)):
                x["offen"] = False
                x["erledigt"] = f"{datetime.now():%Y-%m-%dT%H:%M:%S} {grund}"
                erledigt.append(warnung_texte(x)[0])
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
    """Nach jedem Foto: Sprung in der Blattfläche, Gelbanteil, Licht aus."""
    messungen = lese_messungen()
    if not messungen:
        return
    korrigiere(messungen)
    neu = messungen[-1]
    jetzt = datetime.fromisoformat(neu["zeit"])

    if neu["gemessen"] == "1":
        # Licht ist an → offene Lichtwarnungen erledigen sich von selbst
        warnungen_erledigen(lambda w: w["art"] in ("licht_aus", "licht_morgen"), "Licht ist wieder an")
        if zustand("licht_gewarnt"):
            zustand("licht_gewarnt", False)

    if neu["zaehlt"]:
        # 1. Sprung: Vergleich mit den letzten Fotos derselben Kamera-Position (höchstens 3 Std. alt). Ein Sprung
        # wird erst geglaubt, wenn ein Kontrollfoto 10 Min. später ihn bestätigt – sonst war es ein Ausreißer
        # (Hand im Bild, Blatt bewegt, Lichtblitz): vermerkt, aber nicht gewertet.
        if bewegung_offen():
            return                      # Kamera bewegt? Erst das Kontrollfoto abwarten – kein Sprung-Alarm
        if flaeche_ausreisser_pruefen(cfg, messungen, neu, jetzt):
            return
        # 2. Gelb: Median der letzten 3 Fotos, damit ein einzelnes Foto keinen Alarm macht
        grenze = cfg["gelb_warnung_prozent"]
        letzte = [float(m["gelb_prozent"]) for m in messungen if m["zaehlt"] and m.get("gelb_prozent")][-3:]
        if grenze > 0 and len(letzte) == 3:
            gelb = statistics.median(letzte)
            if gelb >= grenze and not zustand("gelb_gewarnt"):
                zustand("gelb_gewarnt", True)
                warnen("gelb", "warn.gelb", {"prozent": f"{gelb:.0f}"}, neu)
            elif gelb < grenze * 0.7 and zustand("gelb_gewarnt"):
                zustand("gelb_gewarnt", False)
                melde(f"Gelbanteil wieder unter {grenze} % ({gelb:.1f} %)")

    # 3. Licht aus, obwohl es an sein sollte (nur wenn dunkle Fotos kommen, die Kamera also läuft)
    if not cfg["licht_ueberwachen"] or neu["gemessen"] == "1" or zustand("licht_gewarnt"):
        return
    if any(w["art"] == "licht_morgen" for w in offene_warnungen()):
        return                       # schon von der Lichtkontrolle gemeldet
    if licht_plan(cfg):
        # Mit Lichtplan (auch Dauerlicht): zwei dunkle Fotos hintereinander in der Lichtphase
        vorher = messungen[-2] if len(messungen) > 1 else None
        if (vorher and vorher["gemessen"] != "1" and not vorher["ausgeschlossen"]
                and not im_dunkeln(cfg, datetime.fromisoformat(vorher["zeit"])) and not im_dunkeln(cfg, jetzt)):
            zustand("licht_gewarnt", True)
            warnen("licht_aus", "warn.licht_phase", {"zeit1": f"{datetime.fromisoformat(vorher['zeit']):%H:%M}",
                                                      "zeit2": f"{jetzt:%H:%M}", "plan": licht_text(cfg)}, neu)
        return
    # Ohne Lichtplan: Licht länger aus als erlaubt – nur bei Kunstlicht (draußen ist es nachts eben dunkel)
    if cfg.get("licht_art", "kunstlicht") != "kunstlicht":
        return
    stunden = cfg["licht_warnung_stunden"]
    hell = [m for m in messungen if m["gemessen"] == "1"]
    seit = datetime.fromisoformat(hell[-1]["zeit"]) if hell else None
    # Das letzte helle Foto kann bis zu einem Intervall vor dem Ausschalten liegen
    spielraum = timedelta(minutes=int(cfg["intervall_minuten"]) + LICHT_KONTROLLE)
    if stunden > 0 and seit and jetzt - seit > timedelta(hours=stunden) + spielraum:
        zustand("licht_gewarnt", True)
        dauer = (jetzt - seit).total_seconds() / 3600
        warnen("licht_aus", "warn.licht_lange", {"stunden": f"{dauer:.0f}", "seit": f"{seit:%d.%m. %H:%M}"}, neu)


NACHMESSEN_MIN = int(os.environ.get("PLANTY_NACHMESSEN_S") or 600) / 60   # Kontrollfoto/-messung nach einem Ausreißer
AUSREISSER_GRENZE = 0.25                # ohne Sprung-Warnung: ab so viel Abweichung nachmessen
AUSREISSER_MAX_STD = 2                  # so lange wartet ein Verdacht höchstens auf seine Kontrolle
KLIMA_SPRUNG = {"temp": 5.0, "rlf": 15.0}   # größere Sprünge von Messung zu Messung: erst nachmessen


def nachmessen_text():
    return f"{NACHMESSEN_MIN:g} Min." if NACHMESSEN_MIN >= 1 else f"{NACHMESSEN_MIN * 60:.0f} s"


# ---------------------------------------------------------------- Kamera bewegt?
# Wird die Kamera aus Versehen angestoßen, stimmt der Maßstab nicht mehr – die Blattfläche springt und es kämen
# Fehlalarme. Planty vergleicht darum jedes helle Foto mit einem Referenzbild derselben Kamera-Position: nur die
# Kanten des Hintergrunds (Topfrand, Zeltwand, Erde, eine Marke auf der Erde), alles Grüne wird ausgeblendet,
# weil die Pflanze ja wächst. Liegt das Bild verschoben, misst Planty 10 Min. später nach; bleibt es verschoben,
# beginnt automatisch eine neue Kamera-Position (wie beim Umhängen: neu einmessen, Markierungen mitverschoben).
BEWEGUNG_GROESSE = (160, 120)
BEWEGUNG_SUCHE = 12                     # Pixel in BEWEGUNG_GROESSE (±7,5 % der Bildbreite)
BEWEGUNG_MIN_PX = 3                     # ab dieser Verschiebung (≈ 2 %) gilt die Kamera als bewegt
BEWEGUNG_BESSER = 0.8                   # verschoben passt deutlich besser als unverschoben
BEWEGUNG_ANDERS = 2.5                   # ohne passende Verschiebung: so viel schlechter als üblich = verdreht/gekippt
BEWEGUNG_MIN_FLAECHE = 0.25             # so viel des Bildes muss Hintergrund (nicht grün) sein, sonst kein Urteil


def bewegung_bild(bild):
    """Kantenbild (L) und Maske (L, 255 = ignorieren: Grünes und Rand) in BEWEGUNG_GROESSE."""
    klein = bild.convert("RGB").resize(BEWEGUNG_GROESSE, Image.BILINEAR)
    grau = klein.convert("L").filter(ImageFilter.GaussianBlur(1))
    kanten = ImageOps.autocontrast(grau.filter(ImageFilter.FIND_EDGES), cutoff=1)
    w, h = BEWEGUNG_GROESSE
    m = bytearray(w * h)
    for i, (r, g, b) in enumerate(klein.getdata()):
        su = r + g + b
        if su > 60 and (2 * g - r - b) > 0.04 * su:
            m[i] = 255
    maske = Image.frombytes("L", (w, h), bytes(m)).filter(ImageFilter.MaxFilter(5))
    rand = Image.new("L", (w, h), 255)
    rand.paste(0, (2, 2, w - 2, h - 2))
    return kanten, ImageChops.lighter(maske, rand)


def bewegung_vergleich(ref, ref_m, akt, akt_m):
    """Beste Verschiebung (dx, dy) des aktuellen Bildes gegenüber der Referenz: akt(x + dx, y + dy) ≈ ref(x, y).
    Liefert (dx, dy, Abweichung bei bester Verschiebung, Abweichung unverschoben, Anteil Hintergrund)."""
    w, h = ref.size
    gueltig_anteil = 1 - ImageChops.lighter(ref_m, akt_m).histogram()[255] / (w * h)

    def abw(dx, dy):
        a = (max(0, -dx), max(0, -dy), w - max(0, dx), h - max(0, dy))       # Bereich in ref
        b = (a[0] + dx, a[1] + dy, a[2] + dx, a[3] + dy)                     # derselbe Bereich in akt
        d = ImageChops.difference(ref.crop(a), akt.crop(b))
        gueltig = ImageOps.invert(ImageChops.lighter(ref_m.crop(a), akt_m.crop(b)))
        if gueltig.histogram()[255] < 0.1 * w * h:
            return 1e9
        return ImageStat.Stat(d, mask=gueltig.point(lambda v: 255 if v == 255 else 0)).mean[0]
    werte = {}
    for schritt, um, mitte in ((3, BEWEGUNG_SUCHE, (0, 0)), (1, 2, None)):
        if mitte is None:
            mitte = min(werte, key=werte.get)
        for dy in range(mitte[1] - um, mitte[1] + um + 1, schritt):
            for dx in range(mitte[0] - um, mitte[0] + um + 1, schritt):
                if (dx, dy) not in werte and abs(dx) <= BEWEGUNG_SUCHE and abs(dy) <= BEWEGUNG_SUCHE:
                    werte[(dx, dy)] = abw(dx, dy)
    werte.setdefault((0, 0), abw(0, 0))
    dx, dy = min(werte, key=werte.get)
    return dx, dy, werte[(dx, dy)], werte[(0, 0)], gueltig_anteil


def bewegung_zustand():
    return json_lesen(P().ordner / "bewegung.json", {})


def bewegung_referenz_setzen(kanten, maske, zeit, position, z=None):
    """Referenz = das letzte unauffällige Foto. Verglichen wird immer damit: Langsame Änderungen (Pflanze, Licht
    im Tagesverlauf, ein Topf rutscht millimeterweise) ziehen die Referenz mit, nur plötzliche Sprünge fallen auf."""
    kanten.save(P().ordner / "bewegung_ref.png")
    maske.save(P().ordner / "bewegung_maske.png")
    z = z if z is not None else bewegung_zustand()
    if z.get("position") != position:
        z["basis"] = []
    z.update(referenz=zeit.isoformat(), position=position)
    z.pop("verdacht", None)
    json_schreiben(P().ordner / "bewegung.json", z)


def kamera_bewegung_pruefen(cfg, zeit, bild):
    """Nach jedem hellen Foto eines laufenden Grows. Liefert "ok", "verdacht" (Kontrollfoto geplant) oder "bewegt"."""
    if not cfg.get("bewegung_pruefen", True):
        return "ok"
    with P().sperre:
        position = 1 + len(lade_positionen())
    kanten, maske = bewegung_bild(bild)
    z = bewegung_zustand()
    try:
        ref = Image.open(P().ordner / "bewegung_ref.png").convert("L")
        ref_m = Image.open(P().ordner / "bewegung_maske.png").convert("L")
        if ref.size != BEWEGUNG_GROESSE or ref_m.size != BEWEGUNG_GROESSE:
            raise OSError
    except OSError:
        ref = None
    if ref is None or z.get("position") != position:
        bewegung_referenz_setzen(kanten, maske, zeit, position, z)
        return "ok"
    dx, dy, best, null, anteil = bewegung_vergleich(ref, ref_m, kanten, maske)
    if anteil < BEWEGUNG_MIN_FLAECHE or null >= 1e9:
        return "ok"                                 # kaum Hintergrund zu sehen – kein Urteil, Referenz bleibt
    basis = z.get("basis", [])
    ueblich = statistics.median(basis) if len(basis) >= 3 else None
    verschoben = max(abs(dx), abs(dy)) >= BEWEGUNG_MIN_PX and best < null * BEWEGUNG_BESSER
    anders = ueblich is not None and null > max(ueblich * BEWEGUNG_ANDERS, ueblich + 10) and best > ueblich * BEWEGUNG_ANDERS
    if not (verschoben or anders):
        z["basis"] = (basis + [round(null, 2)])[-30:]
        if z.get("verdacht"):
            melde("Kamera doch nicht bewegt – das Kontrollfoto passt wieder zum Foto davor")
        bewegung_referenz_setzen(kanten, maske, zeit, position, z)
        return "ok"
    v = z.get("verdacht")
    frisch = v and zeit - datetime.fromisoformat(v["zeit"]) <= timedelta(hours=AUSREISSER_MAX_STD)
    if not frisch:
        z["verdacht"] = {"zeit": zeit.isoformat(), "dx": dx, "dy": dy, "verschoben": verschoben}
        json_schreiben(P().ordner / "bewegung.json", z)
        melde(f"Bild weicht plötzlich vom Foto davor ab (Abweichung {null:.1f}, üblich {ueblich or 0:.1f}; verschoben "
              f"{dx * 100 / BEWEGUNG_GROESSE[0]:+.1f} % / {dy * 100 / BEWEGUNG_GROESSE[1]:+.1f} %) – Kamera bewegt? "
              f"Kontrollfoto in {nachmessen_text()}")
        nachmessen_planen(P(), "bewegung")
        return "verdacht"
    # bestätigt: neue Kamera-Position ab dem ersten veränderten Foto, Markierungen mitverschieben
    fx, fy = dx / BEWEGUNG_GROESSE[0], dy / BEWEGUNG_GROESSE[1]
    with P().sperre:
        pos = lade_positionen()
        alte = punkte_fuer(v["zeit"]) or []
        neue = ([[round(min(1, max(0, q[0] + fx)), 4), round(min(1, max(0, q[1] + fy)), 4)] if q else q for q in alte]
                if verschoben else alte)
        pos.append({"seit": v["zeit"], "notiz": T("bewegung.notiz"), "punkte": neue, "automatisch": "bewegung"})
        speichere_positionen(pos)
    ausreisser_offen("flaeche", loeschen=True)
    bewegung_referenz_setzen(kanten, maske, zeit, position + 1)
    richtung = (T("bewegung.verschoben", x=f"{fx * 100:+.0f}", y=f"{fy * 100:+.0f}") if verschoben
                else T("bewegung.verdreht"))
    warnen("kamera_bewegt", "warn.kamera_bewegt", {"zeit": v["zeit"][11:16], "richtung": richtung, "nr": position + 1})
    return "bewegt"


def bewegung_offen():
    try:
        v = bewegung_zustand().get("verdacht")
        return bool(v) and datetime.now() - datetime.fromisoformat(v["zeit"]) <= timedelta(hours=AUSREISSER_MAX_STD)
    except (KeyError, ValueError):
        return False


def lade_ausreisser():
    return json_lesen(P().ordner / "ausreisser.json", {"liste": [], "offen": {}})


def ausreisser_merken(art, zeit, text_werte):
    """Atypischen Wert mit Zeitstempel vermerken (er fließt nicht in Tageswerte und Diagramme ein)."""
    d = lade_ausreisser()
    d["liste"] = (d["liste"] + [{"art": art, "zeit": zeit, **text_werte}])[-200:]
    json_schreiben(P().ordner / "ausreisser.json", d)


def ausreisser_offen(art, wert=None, loeschen=False):
    d = lade_ausreisser()
    if loeschen:
        d["offen"].pop(art, None)
    elif wert is not None:
        d["offen"][art] = wert
    else:
        return d["offen"].get(art)
    json_schreiben(P().ordner / "ausreisser.json", d)


def nachmessen_planen(kam, art):
    """In NACHMESSEN_MIN Minuten noch einmal messen: Foto (Blattfläche, Anzeige) bzw. Sensor abfragen."""
    def los():
        if kam.entfernt:
            return
        if art == "kamera":
            token = _aktuell.set(kam)
            try:
                cfg = lade_config()
                klima_aus_status(json.loads(kamera_anfrage(cfg, "/status", 10)), nachpruefen=True)
            except Exception as e:
                melde(f"Nachmessen (Sensor) nicht möglich: {e}")
            finally:
                _aktuell.reset(token)
        else:
            kam.jetzt_foto.set()            # Aufnahme-Faden macht sofort ein Foto (auch für die Anzeige)
    t = threading.Timer(NACHMESSEN_MIN * 60, los)
    t.daemon = True
    t.start()


def flaeche_ausreisser_pruefen(cfg, messungen, neu, jetzt):
    """True = Prüfungen für dieses Foto abbrechen (Verdacht offen oder Foto als Ausreißer ausgeschlossen)."""
    grenze = cfg["sprung_warnung_prozent"] / 100
    pruef_grenze = grenze if grenze > 0 else AUSREISSER_GRENZE
    jetzt_wert = float(neu["flaeche_prozent"])
    offen = ausreisser_offen("flaeche")
    if offen:
        try:
            alt = jetzt - datetime.fromisoformat(offen["zeit"]) > timedelta(hours=AUSREISSER_MAX_STD)
        except (KeyError, ValueError):
            alt = True
        ausreisser_offen("flaeche", loeschen=True)
        if not alt and offen["zeit"] != neu["zeit"]:
            vorher, verdacht = offen["vorher"], offen["wert"]
            if vorher > 0 and abs(jetzt_wert / vorher - 1) <= pruef_grenze / 2 and \
                    abs(jetzt_wert - vorher) < abs(jetzt_wert - verdacht):
                # Kontrollfoto sieht aus wie vorher → das verdächtige Foto war ein Ausreißer
                foto_werten(offen["zeit"], False)
                ausreisser_merken("flaeche", offen["zeit"], {"wert": round(verdacht, 2), "vorher": round(vorher, 2),
                                                             "nachher": round(jetzt_wert, 2)})
                melde(f"Ausreißer: Foto {offen['zeit'][11:16]} ({verdacht:.2f} % statt ~{vorher:.2f} %) – "
                      f"Kontrollfoto zeigt {jetzt_wert:.2f} %, wird nicht gewertet")
                return False
            # bestätigt: der Sprung ist echt
            melde(f"Sprung bestätigt: Kontrollfoto zeigt {jetzt_wert:.2f} % (vorher ~{vorher:.2f} %)")
            if grenze > 0 and abs(jetzt_wert / vorher - 1) > grenze \
                    and not any(w["art"] == "sprung" for w in offene_warnungen()):
                warnen("sprung", "warn.sprung", {"prozent": f"{(jetzt_wert / vorher - 1) * 100:+.0f}",
                                                  "jetzt": f"{jetzt_wert:.2f}", "vorher": f"{vorher:.2f}"}, neu)
            return False
    vorige = [m for m in messungen[:-1] if m["zaehlt"] and m["position"] == neu["position"]
              and jetzt - datetime.fromisoformat(m["zeit"]) <= timedelta(hours=3)][-3:]
    if not vorige:
        return False
    vorher = statistics.median(float(m["flaeche_prozent"]) for m in vorige)
    if vorher > 0 and abs(jetzt_wert / vorher - 1) > pruef_grenze:
        ausreisser_offen("flaeche", {"zeit": neu["zeit"], "wert": jetzt_wert, "vorher": vorher})
        melde(f"Blattfläche springt von ~{vorher:.2f} % auf {jetzt_wert:.2f} % – Kontrollfoto in {nachmessen_text()}")
        nachmessen_planen(P(), "flaeche")
        return True
    return False


def klima_plausibel(werte, quelle, zeit, kam=None):
    """Automatische Klimawerte (Sensor, Anzeige): Fällt ein Wert aus dem Rahmen, wird er erst nach einer
    Kontrollmessung NACHMESSEN_MIN Minuten später geglaubt. Liefert die Liste der Werte zum Eintragen:
    [] (Verdacht offen), [werte] oder [verdacht, werte] (Sprung bestätigt)."""
    art = "klima_" + quelle
    offen = ausreisser_offen(art)
    nah = lambda a, b, teiler=1: all(abs(a[k] - b[k]) <= KLIMA_SPRUNG[k] / teiler for k in ("temp", "rlf"))
    vorher = next((x for x in reversed(lade_klima()) if x.get("quelle") == quelle), None)
    if vorher and zeit - datetime.fromisoformat(vorher["zeit"]) > timedelta(hours=3):
        vorher = None
    if offen:
        ausreisser_offen(art, loeschen=True)
        try:
            frisch = zeit - datetime.fromisoformat(offen["zeit"]) <= timedelta(hours=AUSREISSER_MAX_STD)
        except (KeyError, ValueError):
            frisch = False
        if frisch:
            if nah(werte, offen, 2):
                melde(f"Klimawert bestätigt ({werte['temp']:g} °C / {werte['rlf']:g} %)")
                return [offen, {**werte, "zeit": zeit.isoformat(timespec="seconds")}]
            if vorher and nah(werte, vorher):
                ausreisser_merken(art, offen["zeit"], {"temp": offen["temp"], "rlf": offen["rlf"],
                                                       "vorher": f'{vorher["temp"]:g} °C / {vorher["rlf"]:g} %',
                                                       "nachher": f'{werte["temp"]:g} °C / {werte["rlf"]:g} %'})
                melde(f"Ausreißer: {offen['temp']:g} °C / {offen['rlf']:g} % um {offen['zeit'][11:16]} – "
                      f"Kontrolle zeigt {werte['temp']:g} °C / {werte['rlf']:g} %, wird nicht eingetragen")
                return [{**werte, "zeit": zeit.isoformat(timespec="seconds")}]
    if vorher and not nah(werte, vorher):
        ausreisser_offen(art, {**werte, "zeit": zeit.isoformat(timespec="seconds")})
        melde(f"Klimawert {werte['temp']:g} °C / {werte['rlf']:g} % weicht stark ab – Kontrollmessung in {nachmessen_text()}")
        nachmessen_planen(kam or P(), quelle)
        return []
    return [{**werte, "zeit": zeit.isoformat(timespec="seconds")}]


def ausreisser_karte():
    """Übersicht: zuletzt verworfene Ausreißer (7 Tage) mit Zeitstempel."""
    grenze = (datetime.now() - timedelta(days=7)).isoformat()
    liste = [a for a in lade_ausreisser()["liste"] if a.get("zeit", "") >= grenze][-8:]
    if not liste:
        return ""
    zeilen = ""
    for a in reversed(liste):
        if a["art"] == "flaeche":
            was = T("ausreisser.flaeche", wert=zahl_text(a["wert"], 2), vorher=zahl_text(a["vorher"], 2),
                    nachher=zahl_text(a["nachher"], 2))
        else:
            was = T("ausreisser.klima", wert=f'{a["temp"]:g} °C / {a["rlf"]:g} %', vorher=a["vorher"], nachher=a["nachher"])
        zeilen += f'<tr><td style="white-space:nowrap">{html.escape(a["zeit"][:16].replace("T", " "))}</td><td>{html.escape(was)}</td></tr>'
    return (f'<div class="karte"><h3 style="margin-top:0">🧐 {T("ausreisser.titel")}</h3>'
            f'<p class="klein">{T("ausreisser.text", min=f"{max(1, round(NACHMESSEN_MIN))}")}</p><table>{zeilen}</table></div>')


def licht_plan(cfg):
    """(an, aus) in Minuten seit Mitternacht; an == aus heißt Dauerlicht (24 Stunden).
    None, wenn kein Lichtplan eingetragen ist (bei Tageslicht gibt es nie einen)."""
    if cfg.get("licht_art") == "tageslicht":
        return None
    try:
        h, m = (int(v) for v in cfg["licht_an"].split(":"))
        an = h * 60 + m
        if cfg.get("licht_stunden") not in (None, ""):
            return an, int(round(an + float(cfg["licht_stunden"]) * 60)) % 1440
        h, m = (int(v) for v in cfg["licht_aus"].split(":"))
        return an, h * 60 + m
    except (ValueError, AttributeError, KeyError, TypeError):
        return None


def licht_stunden(cfg):
    plan = licht_plan(cfg)
    if not plan:
        return None
    return ((plan[1] - plan[0]) % 1440) / 60 or 24


def licht_text(cfg):
    plan = licht_plan(cfg)
    if not plan:
        art = cfg.get("licht_art", "kunstlicht")
        s = sonnenzeiten(cfg)
        if s is not None:
            return T("licht.text_tageslicht") + ", " + sonne_text(s)
        return {"tageslicht": T("licht.text_tageslicht"), "beides": T("licht.text_beides")}.get(art, T("licht.unbekannt"))
    st = licht_stunden(cfg)
    if st == 24:
        return T("licht.text_dauer")
    z = lambda m: f"{m // 60:02d}:{m % 60:02d}"
    return T("licht.text", plan=f"{st:g}/{24 - st:g}", an=z(plan[0]), aus=z(plan[1]))


def koordinaten_lesen(text):
    """„52.52, 13.40“, „52,5 13,4“ (Google Maps, deutsches Komma) → (breite, laenge); ValueError sonst."""
    zahlen = re.findall(r"-?\d+(?:[.,]\d+)?", text or "")
    if len(zahlen) != 2:
        raise ValueError
    breite, laenge = (float(z.replace(",", ".")) for z in zahlen)
    if not (-90 <= breite <= 90 and -180 <= laenge <= 180):
        raise ValueError
    return breite, laenge


def sonne(breite, laenge, tag):
    """Sonnenauf- und -untergang (Ortszeit, Minuten seit Mitternacht) nach der NOAA-Näherung, auf 1–2 Min. genau.
    "tag" = Sonne geht nicht unter (Polartag), "nacht" = geht nicht auf. Ganz ohne Internet."""
    g = 2 * math.pi / 365 * (tag.timetuple().tm_yday - 1)
    zeitgl = 229.18 * (0.000075 + 0.001868 * math.cos(g) - 0.032077 * math.sin(g)
                       - 0.014615 * math.cos(2 * g) - 0.040849 * math.sin(2 * g))
    dekl = (0.006918 - 0.399912 * math.cos(g) + 0.070257 * math.sin(g) - 0.006758 * math.cos(2 * g)
            + 0.000907 * math.sin(2 * g) - 0.002697 * math.cos(3 * g) + 0.00148 * math.sin(3 * g))
    b = math.radians(breite)
    x = math.cos(math.radians(90.833)) / (math.cos(b) * math.cos(dekl)) - math.tan(b) * math.tan(dekl)
    if x < -1:
        return "tag"
    if x > 1:
        return "nacht"
    w = math.degrees(math.acos(x))
    mitternacht = datetime(tag.year, tag.month, tag.day, tzinfo=timezone.utc)
    def ortszeit(utc_min):
        lokal = (mitternacht + timedelta(minutes=utc_min)).astimezone()
        return (lokal.date() - tag).days * 1440 + lokal.hour * 60 + lokal.minute + lokal.second / 60
    return ortszeit(720 - 4 * (laenge + w) - zeitgl), ortszeit(720 - 4 * (laenge - w) - zeitgl)


REPO_URL = "https://github.com/artetremo-cell/planty-healthcare"
ORT_SUCHE = "https://nominatim.openstreetmap.org/search"


def ort_suchen(name):
    """Ortsname → bis zu 5 Treffer [{"name", "koord"}] über OpenStreetMap (Nominatim).
    Nur beim Eintragen; danach rechnet Planty mit den gespeicherten Koordinaten offline.
    ValueError mit lesbarem Text, wenn das Netz fehlt."""
    url = ORT_SUCHE + "?" + urllib.parse.urlencode({"q": name, "format": "jsonv2", "limit": 5,
                                                    "addressdetails": 1, "featureType": "settlement"})
    anfrage = urllib.request.Request(url, headers={
        "User-Agent": f"planty-healthcare ({REPO_URL})",
        "Accept-Language": f"{SPRACHE['code']},en"})
    try:
        with urllib.request.urlopen(anfrage, timeout=10) as r:
            daten = json.loads(r.read())
    except (urllib.error.URLError, OSError, ValueError) as e:
        raise ValueError(T("fehler.ort_netz", grund=getattr(e, "reason", e))) from None
    treffer = []
    for d in daten if isinstance(daten, list) else []:
        try:
            breite, laenge = float(d["lat"]), float(d["lon"])
        except (KeyError, TypeError, ValueError):
            continue
        a = d.get("address") or {}
        teile = [d.get("name") or d.get("display_name", "").split(",")[0], a.get("state"), a.get("country")]
        name_neu = ", ".join(dict.fromkeys(x for x in teile if x))
        koord = f"{breite:.2f}, {laenge:.2f}"
        if all(x["koord"] != koord for x in treffer):
            treffer.append({"name": name_neu[:100], "koord": koord})
    return treffer


def sonnenzeiten(cfg, tag=None):
    """Sonne für diese Kamera (nur bei Tageslicht mit Koordinaten), sonst None."""
    if cfg.get("licht_art") != "tageslicht" or not cfg.get("koordinaten"):
        return None
    try:
        return sonne(*koordinaten_lesen(cfg["koordinaten"]), tag or date.today())
    except ValueError:
        return None


def sonne_text(s):
    if s == "tag":
        return T("sonne.polartag")
    if s == "nacht":
        return T("sonne.polarnacht")
    z = lambda m: f"{int(m) % 1440 // 60:02d}:{int(m) % 60:02d}"
    return T("sonne.zeiten", auf=z(s[0]), unter=z(s[1]))


def im_dunkeln(cfg, t):
    """True, wenn t zwischen „aus“ und „an“ + LICHT_KONTROLLE liegt (dann kein Foto).
    Bei Tageslicht mit Koordinaten: zwischen Sonnenuntergang und -aufgang."""
    s = sonnenzeiten(cfg, t.date())
    if s is not None:
        if s in ("tag", "nacht"):
            return s == "nacht"
        m = t.hour * 60 + t.minute + t.second / 60
        return not (s[0] <= m < s[1])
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
    if not messungen or not cfg["licht_ueberwachen"]:
        return
    korrigiere(messungen)
    neu = messungen[-1]
    plan = licht_plan(cfg)
    if not plan:
        return
    an = f"{plan[0] // 60:02d}:{plan[0] % 60:02d}"
    if neu["gemessen"] != "1":
        warnen("licht_morgen", "warn.licht_morgen",
               {"an": an, "minuten": LICHT_KONTROLLE, "hell": f"{float(neu['helligkeit']):.0f}"}, neu)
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
        abweichung = max((abs(a / b - 1) for a, b in zip(jetzt_f, ref_f) if b > 0.01), default=0)
    except OSError:
        abweichung = 0
    if hell < ref_hell * 0.7 or abweichung > 0.25:
        warnen("licht_morgen", "warn.licht_anders",
               {"hell": f"{hell:.0f}", "sonst": f"{ref_hell:.0f}", "abweichung": f"{abweichung * 100:.0f}"}, neu)
    else:
        melde(f"Lichtkontrolle {an}: Licht ist an (Helligkeit {hell:.0f}, sonst {ref_hell:.0f})")


def pause_info():
    return json_lesen(P().pause, None)


def serie(grund):
    """Mehrere Fotos kurz hintereinander, damit der Vergleich vorher/nachher robust ist.
    Gibt zurück, wie viele geklappt haben."""
    try:
        return eine_runde(SERIE)
    except Exception as e:
        melde(f"Fehler bei den Fotos ({grund}): {e}")
        return 0


def umhaengen_starten(tausch=False):
    """Schritt 1: Fotos von der alten Position machen, dann Aufnahme pausieren.
    tausch=True: Die Kamera wird gegen eine neue getauscht (kaputt?) – ist sie schon weg, keine Fotos versuchen."""
    if pause_info() or not lade_config()["grow_laeuft"]:
        return
    ok = 0 if tausch and erreichbarkeit().get("fehler_seit") else serie("vorher")
    pause = {"seit": datetime.now().replace(microsecond=0).isoformat()}
    if tausch:
        pause["tausch"] = True
    json_schreiben(P().pause, pause)
    P().puffer_wecken.set()             # Kamera soll in der Pause nicht selbst fotografieren
    if tausch:
        melde(f"Kamera tauschen gestartet ({ok} Fotos von der alten Kamera) – automatische Aufnahme pausiert, "
              f"bis die neue Kamera eingebunden und ausgerichtet ist")
    elif ok:
        melde(f"Kamera umhängen gestartet: {ok} Fotos von der alten Position gemacht, "
              f"automatische Aufnahme pausiert")
    else:
        melde("Kamera umhängen gestartet, aber die Kamera war nicht erreichbar – zum Einmessen "
              "werden die letzten Fotos vor dem Start verwendet. Automatische Aufnahme pausiert")


def umhaengen_abbrechen():
    if pause_info():
        P().pause.unlink(missing_ok=True)
        melde("Kamera umhängen abgebrochen – Aufnahme läuft weiter")


def umhaengen_fertig(notiz="", roi_zuruecksetzen=False, punkte="alt", automatisch=False):
    """Schritt 2: neue Position (mit den neu gesetzten Markierungen) vermerken, Fotos machen,
    Aufnahme fortsetzen. punkte="alt": Markierungen der alten Position übernehmen."""
    pause = pause_info()
    with P().sperre:
        if punkte == "alt":
            punkte = punkte_fuer()
        pos = lade_positionen()
        # Die neue Position beginnt nach dem letzten Foto der alten (gleiche Sekunde → +1 s),
        # sonst zählt das letzte „vorher“-Foto schon zur neuen Position
        seit = datetime.now().replace(microsecond=0)
        alle = lese_messungen()
        if alle:
            seit = max(seit, datetime.fromisoformat(alle[-1]["zeit"]) + timedelta(seconds=1))
        pos.append({"seit": seit.isoformat(), "notiz": notiz[:200], "punkte": punkte})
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
    if automatisch and len(lade_config()["pflanzen"]) > 1:
        melde("Hinweis: Die Markierungen der Pflanzen wurden von der alten Position übernommen – "
              "bitte unter Einstellungen → „Pflanzen neu markieren“ prüfen")
    P().pause.unlink(missing_ok=True)
    if not serie("nachher"):
        melde("Kamera nach dem Umhängen nicht erreichbar – eingemessen wird mit den nächsten "
              "hellen Fotos, sobald sie wieder antwortet")


def punkte_korrigieren(punkte):
    """Markierungen der aktuellen Kamera-Position ersetzen (z. B. falsch geklickt)."""
    with P().sperre:
        kj = lade_kamera_json()
        pos = kj.get("positionen", [])
        if pos:
            pos[-1]["punkte"] = punkte
            speichere_positionen(pos)
        else:
            speichere_positionen(pos, start_punkte=punkte)
    melde("Markierungen der Pflanzen geändert – für ältere Fotos dieser Position "
          "„Alle Fotos neu messen“ in den Einstellungen")


def grow_starten(punkte):
    """Letzter Schritt der Einrichtung: Pflanzen sind markiert → Grow läuft, erstes Foto."""
    cfg = lade_config()
    with P().sperre:
        speichere_positionen([], start_punkte=punkte)
    cfg.update(grow_laeuft=True, einrichtung="", grow_start=datetime.now().replace(microsecond=0).isoformat())
    speichere_config(cfg)
    P().pause.unlink(missing_ok=True)
    melde("Einrichtung fertig – Grow läuft, erstes Foto wird gemacht")
    try:
        eine_runde()
    except Exception as e:
        melde(f"Fehler beim Foto: {e}")


def aufraeumen(cfg):
    """Löscht Fotos, die älter sind als eingestellt (0 = nie). Die Messwerte bleiben immer erhalten."""
    heute = date.today()
    arbeit = tages = 0
    tage = int(cfg["arbeitsfotos_tage"] or 0)
    if tage:
        grenze = (heute - timedelta(days=tage)).isoformat()
        for ordner in P().fotos.iterdir():
            if ordner.is_dir() and re.fullmatch(r"\d{4}-\d{2}-\d{2}", ordner.name) and ordner.name < grenze:
                arbeit += sum(1 for _ in ordner.glob("*.jpg"))
                shutil.rmtree(ordner)
    tage = int(cfg["tagesfotos_tage"] or 0)
    archiv = Path(os.path.expanduser(cfg["archiv_ordner"]))
    if tage and archiv.is_dir():
        grenze = (heute - timedelta(days=tage)).isoformat()
        for f in archiv.glob(TAGESFOTO_MUSTER):
            if f.name[:10] < grenze:
                f.unlink()
                tages += 1
    if arbeit or tages:
        melde(f"Aufgeräumt: {arbeit} Arbeitsfotos und {tages} Tagesfotos gelöscht "
              f"(älter als {cfg['arbeitsfotos_tage']} bzw. {cfg['tagesfotos_tage']} Tage)")


def neu_berechnen():
    """Misst alle gespeicherten Arbeitsfotos mit den aktuellen Einstellungen neu.
    Rechnet ohne Sperre (dauert bei vielen Fotos lange, neue Fotos sollen nicht warten)
    und schreibt nur kurz am Ende – Messungen, die währenddessen dazukommen, bleiben erhalten."""
    if not P().rechnet.acquire(blocking=False):
        return
    try:
        cfg = lade_config()
        kj = lade_kamera_json()
        start = time.time()
        neu = {}
        alle = lese_messungen()
        grow = (cfg["grow_laeuft"], cfg["grow_start"])   # wird der Grow inzwischen abgeschlossen: Ergebnis verwerfen
        melde(f"Neu messen gestartet: {len(alle)} Fotos")
        for i, z in enumerate(alle, 1):
            if i % 50 == 0:
                c = lade_config()
                if (c["grow_laeuft"], c["grow_start"]) != grow:
                    break
            pfad = P().fotos / z["datei"]
            if pfad.exists():
                bild = Image.open(pfad).convert("RGB")
                erg = messen(bild, cfg, punkte_fuer(z["zeit"], kj))
                gemessen = erg["helligkeit"] >= cfg["min_helligkeit"]
                werte = {"flaeche_prozent": f"{erg['flaeche']:.4f}", "helligkeit": f"{erg['helligkeit']:.1f}",
                         "gemessen": str(int(gemessen)),
                         "gelb_prozent": f"{gelb_anteil(bild, erg['maske'])[0]:.2f}" if gemessen else "",
                         "verbunden": erg["verbunden"] if gemessen else ""}
                for k in range(1, MAX_PFLANZEN + 1):
                    v = erg["einzeln"][k - 1] if k <= len(erg["einzeln"]) else None
                    werte[f"pflanze{k}_prozent"] = "" if v is None or not gemessen else f"{v:.4f}"
                neu[z["zeit"]] = werte
            if i % 500 == 0:
                melde(f"Neu messen: {i} von {len(alle)} Fotos")
        with P().sperre:
            c = lade_config()
            if (c["grow_laeuft"], c["grow_start"]) != grow:
                melde("Neu messen abgebrochen – der Grow wurde inzwischen abgeschlossen oder gewechselt")
                return
            zeilen = lese_messungen()
            for z in zeilen:
                z.update(neu.get(z["zeit"], {}))
            schreibe_messungen(zeilen)
        melde(f"Neu berechnet: {len(neu)} Messungen ({time.time() - start:.0f} s)")
    finally:
        P().rechnet.release()


WINDOWS_RESERVIERT = {"CON", "PRN", "AUX", "NUL"} | {f"{a}{i}" for a in ("COM", "LPT") for i in range(1, 10)}


def ordnername(text):
    text = "".join(c for c in text if c not in '/\\:*?"<>|' and ord(c) >= 32).strip(" .")[:80].strip(" .")
    if text.split(".")[0].upper() in WINDOWS_RESERVIERT:      # unter Windows verbotene Ordnernamen
        text = "_" + text
    return text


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


def grow_abschliessen(name="", datumsformat=None):
    """Sichert den laufenden Grow komplett (Messungen, Arbeitsfotos, Tagesfotos, Einstellungen)
    in eigene Ordner. Danach läuft kein Grow, bis ein neuer eingerichtet ist. Nichts wird gelöscht."""
    cfg = lade_config()
    if datumsformat in DATUMSFORMATE and datumsformat != cfg["datumsformat"]:
        cfg["datumsformat"] = datumsformat
    fmt = cfg["datumsformat"]
    name = ordnername(name) or cfg["grow_name"] or "Grow"
    tagesfotos, messungen = [], []
    with P().sperre:
        messungen = lese_messungen()
        if messungen:
            von, bis = messungen[0]["zeit"][:10], messungen[-1]["zeit"][:10]
            name = f"{name} – {datum_text(von, fmt)} bis {datum_text(bis, fmt)}"   # nur Datum
            ziel, n = P().grows / name, 2
            while ziel.exists():
                ziel, n = P().grows / f"{name} ({n})", n + 1
            name = ziel.name
            ziel.mkdir(parents=True)
            for quelle in (P().mess_csv, P().fotos, P().status, P().kamera, P().ausschluss, P().warnungen,
                           P().tagebuch, P().tagebuch_fotos, P().klima):
                if quelle.exists():
                    verschieben(str(quelle), str(ziel / quelle.name))
            # Einstellungen des Grows mitsichern (Pflanzen, Lichtplan …) – für „Fortsetzen“
            schnappschuss = {k: v for k, v in cfg.items() if k not in STANDARD_GLOBAL and k not in GEHEIME_FELDER}
            schnappschuss["grow_ende"] = datetime.now().replace(microsecond=0).isoformat()
            json_schreiben(ziel / "grow.json", schnappschuss)
            P().fotos.mkdir(parents=True, exist_ok=True)
            # Tagesfotos im Archivordner in einen Unterordner verschieben
            archiv = Path(os.path.expanduser(cfg["archiv_ordner"]))
            tagesfotos = sorted(archiv.glob(TAGESFOTO_MUSTER)) if archiv.is_dir() else []
            if tagesfotos:
                unter = archiv / name
                unter.mkdir(exist_ok=True)
                for f in tagesfotos:
                    verschieben(str(f), str(unter / f.name))
        else:
            P().kamera.unlink(missing_ok=True)
        # noch unter der Sperre: ein Foto, das gerade ausgewertet wird, sieht danach „kein Grow“ (auswerten)
        cfg.update(grow_laeuft=False, einrichtung="", grow_name="", grow_start="", phase="")
        speichere_config(cfg)
    P().pause.unlink(missing_ok=True)
    if messungen:
        melde(f"Grow abgeschlossen ({len(messungen)} Messungen, {len(tagesfotos)} Tagesfotos) – "
              f"gesichert als „{name}“. Kein Grow läuft, bis ein neuer eingerichtet ist")
        return name
    melde("Grow beendet (es gab noch keine Messungen)")
    return None


def grow_fortsetzen(name):
    """Holt einen abgeschlossenen Grow zurück und lässt ihn weiterlaufen.
    Messungen, die seit dem Abschluss dazugekommen sind, werden angehängt."""
    cfg = lade_config()
    quelle = (P().grows / name).resolve()
    if P().grows.resolve() != quelle.parent or not (quelle / "messungen.csv").is_file():
        raise ValueError(T("fehler.grow_unbekannt"))
    schnappschuss = {}
    if (quelle / "grow.json").is_file():
        schnappschuss = json.loads((quelle / "grow.json").read_text(encoding="utf-8"))
    if (cfg["grow_laeuft"] and schnappschuss.get("pflanzen")
            and len(schnappschuss["pflanzen"]) != len(cfg["pflanzen"])):
        raise ValueError(T("fehler.fortsetzen_anzahl", jetzt=len(cfg["pflanzen"]), alt=len(schnappschuss["pflanzen"])))
    with P().sperre:
        # 1. Messungen zusammenführen (nach Zeit sortiert, doppelte Zeiten nur einmal)
        with (quelle / "messungen.csv").open(newline="", encoding="utf-8") as f:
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
                    verschieben(str(f), str(ziel))
        # 3. Tagesfotos zurückholen; gibt es den Tag schon, gewinnt das Foto näher an der Archiv-Uhrzeit
        st_alt = {"archiv": {}}
        if (quelle / "status.json").is_file():
            st_alt = json.loads((quelle / "status.json").read_text(encoding="utf-8"))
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
                verschieben(str(f), str(freier_name(ziel)))
                zurueck += 1
        for tag, a in st_alt["archiv"].items():
            st["archiv"].setdefault(tag, a)
        speichere_status(st)
        # Ausgeschlossene Fotos zusammenführen
        aus_alt = lade_ausschluss(quelle / "ausgeschlossen.json")
        if aus_alt:
            speichere_ausschluss(aus_alt | lade_ausschluss())
        # Warnungen (Verlauf) zurückholen bzw. mit den aktuellen zusammenführen
        w_alt_pfad = quelle / "warnungen.json"
        if w_alt_pfad.is_file():
            w_alt = json.loads(w_alt_pfad.read_text(encoding="utf-8"))
            with P().warn_sperre:
                w = lade_warnungen()
                liste = w_alt.get("liste", []) + w["liste"]
                for i, x in enumerate(liste, 1):
                    x["id"] = i
                w = {"liste": liste, "zustand": {**w_alt.get("zustand", {}), **w["zustand"]}}
                speichere_warnungen(w)
            w_alt_pfad.unlink()
        # Tagebuch zurückholen bzw. mit dem aktuellen zusammenführen
        tagebuch_zurueckholen(quelle)
        klima_zurueckholen(quelle)
        # Kamera-Umhängungen und Markierungen zusammenführen
        kj_alt = lade_kamera_json(quelle / "kamera.json")
        kj = lade_kamera_json()
        if cfg["grow_laeuft"]:
            # Es läuft schon ein neuer Grow: Ab seinem Beginn gelten seine eigenen Markierungen, und
            # der Maßstab wird wie nach einem Umhängen eingemessen (falls die Kamera anders hing).
            beginn = cfg["grow_start"] or (neu[0]["zeit"] if neu else datetime.now().replace(microsecond=0).isoformat())
            grenze = {"seit": beginn, "notiz": "neuer Grow, alter fortgesetzt", "punkte": kj.get("start_punkte")}
            pos = {p["seit"]: p for p in kj_alt.get("positionen", []) + [grenze] + kj.get("positionen", [])}
            speichere_positionen(list(pos.values()), start_punkte=kj_alt.get("start_punkte"))
        elif kj_alt:
            pos = {p["seit"]: p for p in kj_alt.get("positionen", []) + kj.get("positionen", [])}
            speichere_positionen(list(pos.values()),
                                 start_punkte=kj_alt.get("start_punkte", kj.get("start_punkte")))
        # 4. Aufräumen: die übernommenen Dateien und leere Ordner entfernen, damit kein
        #    Ordner mit veraltetem Zeitraum im Namen übrig bleibt. Liegt noch etwas anderes
        #    darin (z. B. von Hand abgelegt), bleibt der Ordner erhalten, bekommt aber den
        #    Zusatz „(fortgesetzt am …)“.
        for datei in ("messungen.csv", "status.json", "kamera.json", "ausgeschlossen.json", "grow.json"):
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
    if not cfg["grow_laeuft"]:
        # Es lief kein Grow: Pflanzen, Lichtplan und Name des alten Grows wieder übernehmen
        for k in ("pflanzen", "grow_name", "grow_start", "licht_an", "licht_aus", "licht_stunden",
                  "standort", "licht_art", "lampe", "koordinaten", "ort"):
            if k in schnappschuss:
                cfg[k] = schnappschuss[k]
        cfg.update(grow_laeuft=True, einrichtung="")
        speichere_config(cfg)
    else:
        # Lief schon ein neuer Grow: der Grow beginnt jetzt wieder mit dem alten Start („Tag X“)
        alt_start = schnappschuss.get("grow_start") or (alt[0]["zeit"] if alt else "")
        if alt_start and (not cfg["grow_start"] or alt_start < cfg["grow_start"]):
            cfg["grow_start"] = alt_start
            speichere_config(cfg)
    melde(f"Grow „{name}“ fortgesetzt: {len(alt)} alte + {len(neu)} neue Messungen, "
          f"{zurueck} Tagesfotos zurückgeholt")


def csv_export(ordner):
    """messungen.csv eines Grows plus Kamera-Position und umgerechnete Fläche."""
    pfad = ordner / "messungen.csv"
    if not pfad.exists():
        return b""
    with pfad.open(newline="", encoding="utf-8") as f:
        zeilen = list(csv.DictReader(f))
    korrigiere(zeilen, lade_positionen(ordner / "kamera.json"), lade_ausschluss(ordner / "ausgeschlossen.json"))
    puffer = io.StringIO()
    wr = csv.writer(puffer)
    wr.writerow(FELDER + ["kamera_position", "flaeche_umgerechnet", "ausgeschlossen"])
    for z in zeilen:
        wr.writerow([z.get(k, "") for k in FELDER] + [z["position"],
                    "" if z["wert"] is None else f"{z['wert']:.4f}", int(z["ausgeschlossen"])])
    return puffer.getvalue().encode()


TAGEBUCH_ARTEN = ("notiz", "beobachtung", "pflege", "problem")
TAGEBUCH_SYMBOL = {"notiz": "📝", "beobachtung": "👀", "pflege": "💧", "problem": "⚠️"}
TAGEBUCH_MAX_FOTOS = 6              # je Eintrag
TAGEBUCH_FOTO_PIXEL = 1600          # längste Seite hochgeladener Fotos


def tagebuch_ordner(grow=""):
    """Ordner mit tagebuch.json: der laufende Grow ("") oder ein abgeschlossener."""
    if not grow:
        return P().ordner
    d = (P().grows / grow).resolve()
    if d.parent != P().grows.resolve() or not d.is_dir():
        raise ValueError(T("fehler.grow_unbekannt"))
    return d


def lade_tagebuch(ordner=None):
    try:
        d = json.loads(((ordner or P().ordner) / "tagebuch.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return [e for e in d.get("eintraege", []) if isinstance(e, dict) and e.get("id")] if isinstance(d, dict) else []


def speichere_tagebuch(eintraege, ordner=None):
    datei = (ordner or P().ordner) / "tagebuch.json"
    eintraege.sort(key=lambda e: e["zeit"])
    json_schreiben(datei, {"eintraege": eintraege}, einrueckung=1)


def tagebuch_bild_lesen(daten):
    """Bytes → Bild, gedreht nach EXIF (Handyfotos). ValueError, wenn es kein Bild ist."""
    try:
        bild = Image.open(io.BytesIO(daten))
        if bild.width * bild.height > 60_000_000:     # > 60 Megapixel: kein Handyfoto, würde den Pi lahmlegen
            raise ValueError
        return ImageOps.exif_transpose(bild).convert("RGB")
    except Exception:
        raise ValueError(T("fehler.tagebuch_bild")) from None


def tagebuch_foto_speichern(bild, ordner, zeit):
    """Bild verkleinert als JPEG in ordner/tagebuch – gibt den Dateinamen zurück."""
    bild.thumbnail((TAGEBUCH_FOTO_PIXEL, TAGEBUCH_FOTO_PIXEL), Image.LANCZOS)
    (ordner / "tagebuch").mkdir(exist_ok=True)
    ziel = freier_name(ordner / "tagebuch" / f"{zeit[:19].replace(':', '').replace('T', '_')}.jpg")
    bild.save(ziel, "JPEG", quality=85)
    return ziel.name


def tagebuch_kamerafoto():
    """Aktuelles Foto der Kamera (volle Auflösung); antwortet sie nicht, das letzte Arbeitsfoto."""
    try:
        with P().foto_sperre:
            return foto_machen(lade_config(), 1)[0][1]
    except Exception as e:
        melde(f"Tagebuch: Kamera antwortet nicht ({e}) – nehme das letzte Foto")
    for m in reversed(lese_messungen()):
        f = P().fotos / m["datei"]
        if f.is_file():
            return f.read_bytes()
    return None


def tagebuch_speichern(felder, dateien):
    """Neuer oder geänderter Eintrag aus dem Formular. Gibt (grow, id) zurück."""
    wert = lambda k: (felder.get(k) or [""])[0].strip()
    grow = wert("grow")
    ordner = tagebuch_ordner(grow)
    text = wert("text")[:5000]
    if not text:
        raise ValueError(T("fehler.tagebuch_text"))
    try:
        zeit = datetime.fromisoformat(wert("zeit")).replace(second=0, microsecond=0).isoformat()
    except ValueError:
        zeit = datetime.now().replace(second=0, microsecond=0).isoformat()
    art = wert("art") if wert("art") in TAGEBUCH_ARTEN else "notiz"
    pflanzen = sorted({int(x) for x in felder.get("pflanze", []) if x.isdigit() and 1 <= int(x) <= MAX_PFLANZEN})
    with P().tagebuch_sperre:
        eintraege = lade_tagebuch(ordner)
        alt = next((e for e in eintraege if e["id"] == wert("id")), None) if wert("id") else None
        if wert("id") and not alt:
            raise ValueError(T("fehler.tagebuch_weg"))
        fotos = [f for f in (alt or {}).get("fotos", []) if f not in felder.get("foto_weg", [])]
        weg = [f for f in (alt or {}).get("fotos", []) if f not in fotos]
        neue = [d for _, d in dateien]
        if wert("kamerafoto") == "on" and not grow:
            k = tagebuch_kamerafoto()
            if k:
                neue.insert(0, k)
        if len(fotos) + len(neue) > TAGEBUCH_MAX_FOTOS:
            raise ValueError(T("fehler.tagebuch_fotos", n=TAGEBUCH_MAX_FOTOS))
        bilder = [tagebuch_bild_lesen(d) for d in neue]      # erst alle prüfen, dann speichern
        for b in bilder:
            fotos.append(tagebuch_foto_speichern(b, ordner, zeit))
        e = alt or {"id": os.urandom(4).hex(), "erstellt": datetime.now().replace(microsecond=0).isoformat()}
        e.update(zeit=zeit, art=art, text=text, pflanzen=pflanzen, fotos=fotos, merken=wert("merken") == "on")
        if alt:
            e["geaendert"] = datetime.now().replace(microsecond=0).isoformat()
        else:
            eintraege.append(e)
        speichere_tagebuch(eintraege, ordner)
        for f in weg:
            (ordner / "tagebuch" / f).unlink(missing_ok=True)
    melde(("Tagebuch: Eintrag geändert" if alt else "Tagebuch: neuer Eintrag")
          + (f" ({len(fotos)} Foto(s))" if fotos else "") + (f" – Grow „{grow}“" if grow else ""))
    return grow, e["id"]


def tagebuch_loeschen(grow, eid):
    ordner = tagebuch_ordner(grow)
    with P().tagebuch_sperre:
        eintraege = lade_tagebuch(ordner)
        e = next((x for x in eintraege if x["id"] == eid), None)
        if not e:
            return
        eintraege.remove(e)
        speichere_tagebuch(eintraege, ordner)
        for f in e.get("fotos", []):
            (ordner / "tagebuch" / f).unlink(missing_ok=True)
    melde("Tagebuch: Eintrag gelöscht")


def tagebuch_merken(grow, eid, merken):
    ordner = tagebuch_ordner(grow)
    with P().tagebuch_sperre:
        eintraege = lade_tagebuch(ordner)
        for e in eintraege:
            if e["id"] == eid:
                e["merken"] = merken
        speichere_tagebuch(eintraege, ordner)


def tagebuch_gemerkt():
    """Alle gemerkten Einträge dieser Kamera (laufender und frühere Grows): [(grow, eintrag)], neueste zuerst."""
    erg = [("", e) for e in lade_tagebuch() if e.get("merken")]
    if P().grows.is_dir():
        for d in P().grows.iterdir():
            if d.is_dir():
                erg += [(d.name, e) for e in lade_tagebuch(d) if e.get("merken")]
    return sorted(erg, key=lambda x: x[1]["zeit"], reverse=True)


def tagebuch_zurueckholen(quelle):
    """Beim Fortsetzen: Einträge und Fotos des alten Grows zu den aktuellen holen."""
    alt = lade_tagebuch(quelle)
    with P().tagebuch_sperre:
        jetzt = lade_tagebuch()
        ids = {e["id"] for e in jetzt}
        for e in alt:
            neu_namen = []
            for f in e.get("fotos", []):
                q = quelle / "tagebuch" / f
                if q.is_file():
                    P().tagebuch_fotos.mkdir(exist_ok=True)
                    ziel = freier_name(P().tagebuch_fotos / f)
                    verschieben(str(q), str(ziel))
                    neu_namen.append(ziel.name)
            e["fotos"] = neu_namen
            if e["id"] in ids:
                e["id"] = os.urandom(4).hex()
            jetzt.append(e)
        if alt:
            speichere_tagebuch(jetzt)
    (quelle / "tagebuch.json").unlink(missing_ok=True)


def multipart_lesen(typ, daten):
    """multipart/form-data → ({name: [werte]}, [(dateiname, bytes)]) – für Fotos im Tagebuch."""
    from email import policy
    from email.parser import BytesParser
    nachricht = BytesParser(policy=policy.HTTP).parsebytes(
        b"Content-Type: " + typ.encode("latin-1") + b"\r\nMIME-Version: 1.0\r\n\r\n" + daten)
    felder, dateien = {}, []
    for teil in nachricht.iter_parts():
        name = teil.get_param("name", header="content-disposition")
        if not name:
            continue
        inhalt = teil.get_payload(decode=True) or b""
        if teil.get_filename() is not None:
            if inhalt:
                dateien.append((teil.get_filename(), inhalt))
        else:
            felder.setdefault(name, []).append(inhalt.decode("utf-8", "replace"))
    return felder, dateien


def fruehere_grows():
    if not P().grows.is_dir():
        return []
    erg = []
    for d in sorted(P().grows.iterdir()):
        csvd = d / "messungen.csv"
        if d.is_dir() and csvd.exists():
            with csvd.open(newline="", encoding="utf-8") as f:
                zeilen = list(csv.DictReader(f))
            erg.append({"name": d.name, "messungen": len(zeilen),
                        "tage": len({z["zeit"][:10] for z in zeilen})})
    return erg


# ---------------------------------------------------------------- Grows: Liste, Download (ZIP), Löschen
def datei_groesse(dateien):
    n = 0
    for f in dateien:
        try:
            if f.is_file():
                n += f.stat().st_size
        except OSError:
            pass
    return n


def ordner_groesse(*ordner):
    return sum(datei_groesse(o.rglob("*")) for o in ordner if o and o.is_dir())


def archiv_von(cfg):
    return Path(os.path.expanduser(cfg["archiv_ordner"]))


def grow_pfad(name):
    """Ordner eines abgeschlossenen Grows – nur echte Unterordner von grows/ (Schutz vor „../“)."""
    d = (P().grows / name).resolve() if name else None
    if not d or d.parent != P().grows.resolve() or not d.is_dir():
        raise ValueError(T("fehler.grow_unbekannt"))
    return d


def grows_liste():
    """Alle Grows dieser Kamera: der laufende (falls es Messungen gibt) und die abgeschlossenen,
    je mit Name, Zeitraum, Tagen, Messungen und Größe auf der Platte (inkl. Tagesfotos)."""
    cfg = lade_config()
    archiv = archiv_von(cfg)

    def eintrag(name, zeilen, groesse, laufend):
        zeiten = sorted(z["zeit"] for z in zeilen if z.get("zeit"))
        return {"name": name, "laufend": laufend, "von": zeiten[0][:10] if zeiten else "",
                "bis": zeiten[-1][:10] if zeiten else "", "tage": len({z[:10] for z in zeiten}),
                "messungen": len(zeilen), "groesse": groesse}
    erg = []
    jetzt = lese_messungen()
    if jetzt or cfg["grow_laeuft"]:
        tagesfotos = archiv.glob(TAGESFOTO_MUSTER) if archiv.is_dir() else []
        erg.append(eintrag(cfg["grow_name"] or T("grows.laufend_name"), jetzt,
                           ordner_groesse(P().fotos, P().tagebuch_fotos) + datei_groesse(tagesfotos), True))
    if P().grows.is_dir():
        for d in sorted(P().grows.iterdir()):
            if not d.is_dir():
                continue
            zeilen = []
            if (d / "messungen.csv").is_file():
                with (d / "messungen.csv").open(newline="", encoding="utf-8") as f:
                    zeilen = list(csv.DictReader(f))
            erg.append(eintrag(d.name, zeilen, ordner_groesse(d, archiv / d.name), False))
    return erg


def zip_teile(name=""):
    """[(Pfad im ZIP, Datei oder bytes)] eines Grows – name="" ist der laufende Grow.
    Enthält Messwerte (roh und umgerechnet), Messbilder, Tagesfotos, Tagebuch, Warnungen und Einstellungen."""
    cfg = lade_config()
    archiv = archiv_von(cfg)
    teile = []

    def ordner_dazu(ordner, ziel, muster="*"):
        if ordner.is_dir():
            for f in sorted(ordner.rglob(muster)):
                if f.is_file():
                    teile.append((f"{ziel}/{f.relative_to(ordner).as_posix()}".lstrip("/"), f))
    if not name:
        quelle = P().ordner
        for n in ("messungen.csv", "kamera.json", "ausgeschlossen.json", "warnungen.json", "tagebuch.json", "klima.json",
                  "status.json"):
            if (quelle / n).is_file():
                teile.append((n, quelle / n))
        ordner_dazu(P().fotos, "fotos")
        ordner_dazu(P().tagebuch_fotos, "tagebuch")
        if archiv.is_dir():
            teile += [(f"tagesfotos/{f.name}", f) for f in sorted(archiv.glob(TAGESFOTO_MUSTER))]
        schnappschuss = {k: v for k, v in cfg.items() if k not in STANDARD_GLOBAL and k not in GEHEIME_FELDER}
        teile.append(("grow.json", (json.dumps(schnappschuss, indent=2, ensure_ascii=False) + "\n").encode()))
    else:
        quelle = grow_pfad(name)
        ordner_dazu(quelle, "")
        ordner_dazu(archiv / quelle.name, "tagesfotos")
    teile.append(("messwerte_umgerechnet.csv", csv_export(quelle)))
    return teile


def grow_loeschen(name):
    """Löscht einen abgeschlossenen Grow endgültig: seinen Ordner (Messwerte, Messbilder, Tagebuch …) und
    seine Tagesfotos im Unterordner des Tagesfoto-Ordners. Gibt die frei gewordenen Bytes zurück."""
    d = grow_pfad(name)
    archiv = archiv_von(lade_config())
    unter = archiv / d.name
    groesse = ordner_groesse(d, unter)
    with P().sperre, P().tagebuch_sperre:
        shutil.rmtree(d)
        if unter.is_dir() and unter.resolve().parent == archiv.resolve():
            for f in unter.glob(TAGESFOTO_MUSTER):    # nur Planty-Tagesfotos, Eigenes bleibt liegen
                f.unlink()
            try:
                unter.rmdir()
            except OSError:
                melde(f"Ordner „{unter}“ enthält noch andere Dateien – bleibt erhalten")
    melde(f"Grow „{d.name}“ endgültig gelöscht ({platz_text(groesse)} frei geworden)")
    SPEICHER_WECKEN.set()
    return groesse


def netz_adressen():
    """Adressen, unter denen Handy oder Laptop im WLAN Planty erreichen (wenn freigegeben)."""
    port = web_config()["web_port"]
    art = "https" if TLS["an"] else "http"
    erg = [f"{art}://{socket.gethostname()}.local:{port}"]
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("10.254.254.254", 1))          # UDP: es wird nichts gesendet, nur die eigene IP ermittelt
            ip = s.getsockname()[0]
        if not ip.startswith("127."):
            erg.append(f"{art}://{ip}:{port}")
    except OSError:
        pass
    return erg


def im_wlan():
    return web_config()["web_adresse"] not in ("127.0.0.1", "localhost", "::1")


def neu_starten():
    """Startet Planty neu (nach Änderung der Netzwerk-Einstellung). Wartet laufende Fotos ab."""
    melde("Neustart, damit die Netzwerk-Einstellung gilt")
    for k in KAMERAS.values():
        k.foto_sperre.acquire(timeout=60)
    neu_ausfuehren()


def neu_ausfuehren():
    """Startet Planty im selben Prozess neu (Linux). Unter Windows ist os.execv ein neuer Prozess – der wartet
    dank --neustart, bis dieser hier den Port freigegeben hat."""
    befehl = ([sys.executable, str(Path(__file__).resolve())]
              + [a for a in sys.argv[1:] if a not in ("--oeffnen", "--neustart")] + ["--neustart"])
    if os.name == "nt":
        # Windows kennt kein echtes execv (es wird nur nachgeahmt, mit pythonw.exe unzuverlässig): neuen,
        # abgekoppelten Prozess starten und diesen hier beenden – der neue wartet, bis der Port frei ist
        subprocess.Popen(befehl, creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP,
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True)
        os._exit(0)
    os.execv(sys.executable, befehl)


_uhr = {"geprueft": False, "sperre": threading.Lock()}
UHR_WARTEN_MIN = 10


def uhr_synchron():
    """True/False laut systemd (timedatectl), None = unbekannt (kein systemd, Windows) oder keine Zeit-Synchronisierung
    eingeschaltet – dann wird nicht gewartet."""
    try:
        aus = subprocess.run(["timedatectl", "show", "-p", "NTP", "-p", "NTPSynchronized"],
                             capture_output=True, text=True, timeout=5).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    werte = dict(z.split("=", 1) for z in aus.splitlines() if "=" in z)
    if werte.get("NTP") != "yes":
        return None
    return werte.get("NTPSynchronized") == "yes"


def uhr_abwarten():
    """Ein Raspberry Pi hat (ohne Uhr-Batterie) keine laufende Uhr: Nach dem Einschalten steht sie auf dem letzten
    Herunterfahren, bis sie übers Netz gestellt ist. Ein Foto in dieser Zeit bekäme eine falsche Uhrzeit (falscher
    Tag, Lichtplan passt nicht → falsche Warnung „Licht aus“). Darum vor dem ersten Foto kurz warten –
    höchstens UHR_WARTEN_MIN Minuten, danach geht es trotzdem los. Gilt einmal für alle Kameras."""
    with _uhr["sperre"]:
        if _uhr["geprueft"]:
            return
        if uhr_synchron() is False:
            melde(f"Uhrzeit noch nicht aus dem Netz gestellt – erstes Foto erst danach (höchstens {UHR_WARTEN_MIN} Min.)")
            ende = time.monotonic() + UHR_WARTEN_MIN * 60
            while time.monotonic() < ende and uhr_synchron() is False:
                time.sleep(5)
            melde("Uhrzeit gestellt – Aufnahme startet" if uhr_synchron() is not False else
                  f"Uhrzeit nach {UHR_WARTEN_MIN} Min. immer noch nicht gestellt – Aufnahme startet trotzdem")
        _uhr["geprueft"] = True


def aufnahme_schleife(kam):
    """Läuft für immer: Ein unerwarteter Fehler (volle Festplatte, kaputte Datei …) darf die Fotos
    nicht still und dauerhaft beenden – die Weboberfläche liefe sonst weiter, als wäre alles gut."""
    _aktuell.set(kam)
    log_laden(kam.log, kam.logdatei)
    uhr_abwarten()
    while True:
        try:
            _aufnahme(kam)
        except KameraEntfernt:
            return
        except Exception as e:
            melde(f"Fehler in der Aufnahme: {e!r} – neuer Versuch in 1 Minute")
            import traceback
            traceback.print_exc()
            time.sleep(60)


def _aufnahme(kam):
    kontrolle = nur_planen = nach_pause = False
    while True:
        if not lade_config().get("kamera_url"):
            # Keine Kamera zugeordnet (wurde einem anderen Grow gegeben): warten, bis wieder eine da ist
            nach_pause = True
            P().nur_planen = False
            P().jetzt_foto.wait(30)
            P().jetzt_foto.clear()
            continue
        if lade_config().get("modus") == "frei":
            frei_warten_und_fotografieren()
            nach_pause = True           # zurück im Pflanzenmodus: kein Foto außer der Reihe
            continue
        if not lade_config()["grow_laeuft"]:
            # Kein Grow (noch nicht eingerichtet oder abgeschlossen): keine Fotos
            nach_pause = True
            P().nur_planen = False
            P().jetzt_foto.wait(30)
            P().jetzt_foto.clear()
            continue
        pause = pause_info()
        if pause:
            nach_pause = True
            P().nur_planen = False
            # Kamera wird gerade umgehängt: nicht fotografieren. Wer das Abschließen
            # vergisst, bekommt es nach PAUSE_MAX_MIN automatisch erledigt.
            # Beim Kamera-Tausch läuft die Frist erst, wenn die neue Kamera eingebunden ist
            beginn = pause.get("eingebunden") or pause["seit"]
            alter = (datetime.now() - datetime.fromisoformat(beginn)).total_seconds()
            if alter >= PAUSE_MAX_MIN * 60 and not (pause.get("tausch") and not pause.get("eingebunden")):
                try:
                    umhaengen_fertig(automatisch=True)
                except Exception as e:
                    melde(f"Fehler beim automatischen Abschließen: {e}")
                # Die Fotos nach dem Umhängen sind gemacht; das nächste planmäßige Foto
                # soll aber stattfinden (sonst fiele es wegen nach_pause aus)
                nach_pause = False
            else:
                P().jetzt_foto.wait(30)
                P().jetzt_foto.clear()
                continue
        else:
            cfg = lade_config()
            # Nach einer Pause hat „Fertig“ die Fotos schon gemacht (bzw. „Abbrechen“ braucht
            # keins) – also kein Extra-Foto außer der Reihe, nur den Plan neu berechnen.
            if kamera_immer(cfg):
                # Die Kamera fotografiert selbst (zur gleichen Rasterzeit) – kurz danach abholen lassen
                threading.Timer(90, P().puffer_wecken.set).start()
            elif kontrolle or not (nur_planen or nach_pause or im_dunkeln(cfg, datetime.now())):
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
        # Raster ab Mitternacht Ortszeit (nicht UTC), z. B. alle 2 Std. → 00:00, 02:00 … auch nach der Zeitumstellung
        jetzt = datetime.now()
        mitternacht = jetzt.replace(hour=0, minute=0, second=0, microsecond=0)
        s = (jetzt - mitternacht).total_seconds()
        ziel = (mitternacht + timedelta(seconds=s + iv - s % iv)).timestamp()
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
        if P().jetzt_foto.is_set():      # vorzeitig geweckt (z. B. Einstellungen) → normales Foto
            kontrolle = False
        P().jetzt_foto.clear()


# ---------------------------------------------------------------- Freecam
# Eine Kamera ohne Grow: nur Livebild und – wenn gewünscht – Fotos nach festem Zeitplan (z. B. als Überwachungs-
# kamera). Fotos in voller Auflösung: <Ordner>/JJJJ-MM-TT/HH-MM-SS.jpg. Keine Messung, keine Pflanzen.
def frei_ordner(cfg):
    return Path(os.path.expanduser(cfg["archiv_ordner"]))


def intervall_text(minuten):
    if not minuten:
        return T("frei.intervall_aus")
    if minuten == 1:
        return T("frei.jede_minute")
    if minuten < 60:
        return T("frei.alle_minuten", n=minuten)
    if minuten == 60:
        return T("frei.jede_stunde")
    if minuten == 1440:
        return T("frei.einmal_am_tag")
    return T("frei.alle_stunden", n=f"{minuten / 60:g}")


def frei_tage(cfg):
    """Tage (Ordner JJJJ-MM-TT) mit Freecam-Fotos, neueste zuerst."""
    o = frei_ordner(cfg)
    if not o.is_dir():
        return []
    return sorted((d.name for d in o.iterdir() if d.is_dir() and TAG_ORDNER.fullmatch(d.name)), reverse=True)


def frei_fotos(cfg, tag):
    """Fotos eines Tages, älteste zuerst (nur von Planty gemachte)."""
    d = frei_ordner(cfg) / tag
    if not TAG_ORDNER.fullmatch(tag) or not d.is_dir():
        return []
    return sorted(f.name for f in d.iterdir() if f.is_file() and FREI_DATEI.fullmatch(f.name))


def frei_foto():
    """Ein Foto in voller Auflösung speichern – ohne Auswertung."""
    cfg = lade_config()
    with P().foto_sperre:
        try:
            zeit, daten = foto_machen(cfg, 1)[0]
        except Exception as e:
            erreichbarkeit_merken(False, str(e))
            raise
    erreichbarkeit_merken(True)
    return frei_ablegen(cfg, zeit, daten)


def frei_ablegen(cfg, zeit, daten):
    """Foto in den Freecam-Ordner (Tag/HH-MM-SS.jpg); als Tracker gleich die Gelbtafel zählen."""
    ordner = frei_ordner(cfg) / zeit.strftime("%Y-%m-%d")
    ordner.mkdir(parents=True, exist_ok=True)
    ziel = freier_name(ordner / zeit.strftime("%H-%M-%S.jpg"))
    tmp = ordner / f".{ziel.name}.tmp"
    tmp.write_bytes(daten)
    ersetzen(tmp, ziel)
    frei_aufraeumen(cfg)
    if tracker_an(cfg):
        try:
            tracker_auswerten(cfg, zeit, ziel)
        except Exception as e:
            melde(f"Tracker: Auswerten fehlgeschlagen: {e!r}")
    return ziel


def frei_zeiten(cfg):
    """Aufnahmezeiten (Unix) der Freecam-Fotos der letzten 3 Tage – um Doppelte aus dem Kameraspeicher zu erkennen."""
    erg = []
    for tag in frei_tage(cfg)[:3]:
        for name in frei_fotos(cfg, tag):
            try:
                erg.append(datetime.fromisoformat(f"{tag}T{name[:8].replace('-', ':')}").timestamp())
            except ValueError:
                pass
    return erg


def frei_aufraeumen(cfg):
    """Löscht Freecam-Fotos, die älter sind als eingestellt (0 = nie) – nur Planty-eigene Dateien."""
    tage = int(cfg.get("frei_tage") or 0)
    if not tage:
        return
    grenze = (date.today() - timedelta(days=tage)).isoformat()
    n = 0
    for tag in frei_tage(cfg):
        if tag >= grenze:
            continue
        d = frei_ordner(cfg) / tag
        for name in frei_fotos(cfg, tag):
            (d / name).unlink(missing_ok=True)
            n += 1
        try:
            d.rmdir()                       # nur, wenn nichts anderes drin liegt
        except OSError:
            pass
    if n:
        melde(f"Aufgeräumt: {n} Freecam-Fotos gelöscht (älter als {tage} Tage)")


def frei_warten_und_fotografieren():
    """Wartet bis zum nächsten Termin (festes Raster ab Mitternacht) und macht dann ein Foto.
    Werden die Einstellungen geändert, kommt es ohne Foto zurück und plant neu."""
    cfg = lade_config()
    P().nur_planen = False
    iv = tracker_intervall(cfg) * 60
    if not iv:
        P().jetzt_foto.wait(30)
        P().jetzt_foto.clear()
        return
    if erreichbarkeit().get("fehler_seit"):
        iv = min(iv, 300)                   # Kamera weg: alle 5 Min. nachsehen, ob sie wieder da ist
    jetzt = datetime.now()
    mitternacht = jetzt.replace(hour=0, minute=0, second=0, microsecond=0)
    s = (jetzt - mitternacht).total_seconds()
    ziel = (mitternacht + timedelta(seconds=s + iv - s % iv)).timestamp()
    geweckt = P().jetzt_foto.wait(max(0, ziel - time.time()))
    P().jetzt_foto.clear()
    if geweckt or lade_config().get("modus") != "frei":
        return
    haupt = zusatz_haupt(lade_config())
    if haupt and mit_kamera(haupt, lambda: im_dunkeln(lade_config(), datetime.now())):
        return                              # Zusatzkamera: im Dunkeln des Grows keine Fotos (wie die Hauptkamera)
    if kamera_immer(lade_config()):         # die Kamera fotografiert selbst auf die SD-Karte – kurz danach abholen
        threading.Timer(90, P().puffer_wecken.set).start()
        return
    try:
        frei_foto()
    except Exception as e:
        melde(f"Fehler beim Foto: {e}")


# ---------------------------------------------------------------- Tracker: Gelbtafeln – Schädlinge zählen (grob, ohne KI)
# Gelbtafeln fangen Trauermücken, Weiße Fliegen, Thripse, Blattläuse … Planty sucht die Tafel (große, kräftig gelbe,
# rechteckige Fläche), zählt darauf dunkle und helle Punkte und ordnet sie grob nach Größe ein. Gedruckte Gitterlinien
# und der Tafelrand fallen raus (zu lang/dünn bzw. am Rand). Eine echte Bestimmung kann später ein KI-Modell liefern:
# Ist PLANTY_KI_URL gesetzt, schickt Planty das Foto dorthin (POST image/jpeg) und nimmt dessen Antwort
# {"tiere": [{"x": 0–1, "y": 0–1, "art": "…", "mm": Zahl, "sicher": 0–1}, …]} statt der eigenen Zählung.
TRACKER_ALARM_MIN = 30                  # bei Befall alle 30 Min. ein Foto – bis „gesehen“ oder „ignorieren“
TRACKER_BREITE = 900                    # Tafel für die Zählung auf diese Breite bringen
TRACKER_MAX = 3000                      # so viele Zählungen merken
TRACKER_KLASSEN = ((1.6, "winzig"), (3.2, "klein"), (6.5, "mittel"), (1e9, "gross"))
TRACKER_ARTEN = ("winzig", "klein", "mittel", "gross", "hell")


def gelbtafel_maske(bild):
    """255 = kräftiges Gelb (Farbton etwa 40–70°, satt und hell), sonst 0."""
    h, s, v = bild.convert("HSV").split()
    return ImageChops.multiply(ImageChops.multiply(h.point(lambda x: 255 if 27 <= x <= 50 else 0),
                                                   s.point(lambda x: 255 if x >= 100 else 0)),
                               v.point(lambda x: 255 if x >= 100 else 0))


def flaechen(daten, w, h, mindest=1):
    """Zusammenhängende Punkte (4er-Nachbarschaft) einer Maske (bytes, ≠0 = gesetzt).
    Gibt [(Anzahl, x1, y1, x2, y2, Summe x, Summe y)] zurück."""
    gesehen = bytearray(w * h)
    erg = []
    for start in range(w * h):
        if not daten[start] or gesehen[start]:
            continue
        gesehen[start] = 1
        stapel = [start]
        n = sx = sy = 0
        x1, y1, x2, y2 = w, h, 0, 0
        while stapel:
            i = stapel.pop()
            y, x = divmod(i, w)
            n += 1
            sx += x
            sy += y
            x1, x2, y1, y2 = min(x1, x), max(x2, x), min(y1, y), max(y2, y)
            for j in (i - 1 if x else -1, i + 1 if x < w - 1 else -1, i - w if y else -1, i + w if y < h - 1 else -1):
                if j >= 0 and daten[j] and not gesehen[j]:
                    gesehen[j] = 1
                    stapel.append(j)
        if n >= mindest:
            erg.append((n, x1, y1, x2, y2, sx, sy))
    return erg


def gelbtafel_finden(bild, mindest_anteil=0.02):
    """Bereich (x1, y1, x2, y2 als Anteil des Bildes) der größten Gelbtafel im Bild – oder None."""
    klein = bild.convert("RGB").resize((120, 90), Image.BOX)
    m = gelbtafel_maske(klein).filter(ImageFilter.MaxFilter(3)).filter(ImageFilter.MinFilter(3))
    teile = flaechen(m.tobytes(), 120, 90)
    if not teile:
        return None
    n, x1, y1, x2, y2, _, _ = max(teile)
    kasten = (x2 - x1 + 1) * (y2 - y1 + 1)
    if n < mindest_anteil * 120 * 90 or n < 0.6 * kasten or min(x2 - x1, y2 - y1) < 3:
        return None                     # zu klein oder nicht rechteckig (z. B. gelbe Blätter)
    return (round((x1 + 1) / 120, 4), round((y1 + 1) / 90, 4), round(x2 / 120, 4), round(y2 / 90, 4))


def tiere_zaehlen(bild, box, laenge_mm=250):
    """Punkte auf der Gelbtafel: [{"x", "y" (Anteil des ganzen Bildes), "mm", "art"}] – oder None (keine Tafel zu sehen).
    laenge_mm: lange Seite der Tafel (für die Größe der Tiere)."""
    w, h = bild.size
    x1, y1, x2, y2 = box
    px = (int(x1 * w), int(y1 * h), max(int(x1 * w) + 2, int(x2 * w)), max(int(y1 * h) + 2, int(y2 * h)))
    tafel = bild.convert("RGB").crop(px)
    if tafel.width > TRACKER_BREITE:
        tafel = tafel.resize((TRACKER_BREITE, max(2, round(tafel.height * TRACKER_BREITE / tafel.width))), Image.BOX)
    tw, th = tafel.size
    gelb = gelbtafel_maske(tafel).tobytes()
    hell = tafel.convert("L").tobytes()
    sat = tafel.convert("HSV").getchannel("S").tobytes()
    werte = sorted(hell[i] for i in range(0, tw * th, 7) if gelb[i])
    if len(werte) < 0.3 * tw * th / 7:
        return None                     # kaum Gelb: Tafel verdeckt, dunkel oder nicht im Bild
    gelb_hell = werte[len(werte) // 2]
    dunkel = bytes(1 if (not g and v < 0.6 * gelb_hell) else 0 for g, v in zip(gelb, hell))
    weiss = bytes(1 if (not g and s < 70 and v > 0.92 * gelb_hell) else 0 for g, v, s in zip(gelb, hell, sat))
    mm_px = laenge_mm / max(tw, th)     # die lange Seite der Tafel füllt die Breite/Höhe des Ausschnitts
    tiere = []
    for maske, hellart in ((dunkel, False), (weiss, True)):
        for n, a, b, c, d, sx, sy in flaechen(maske, tw, th, 3):
            bw, bh = c - a + 1, d - b + 1
            lang, kurz = max(bw, bh), min(bw, bh)
            if a == 0 or b == 0 or c == tw - 1 or d == th - 1:
                continue                # am Rand: Tafelrand, Halter, Klammer
            if lang > 0.06 * max(tw, th) or (lang >= 6 * kurz and lang > 12):
                continue                # Gitterlinie, Schrift, Kabel
            mm = round(lang * mm_px, 1)
            art = "hell" if hellart else next(k for grenze, k in TRACKER_KLASSEN if mm < grenze)
            tiere.append({"x": round((px[0] + (sx / n) * (px[2] - px[0]) / tw) / w, 4),
                          "y": round((px[1] + (sy / n) * (px[3] - px[1]) / th) / h, 4), "mm": mm, "art": art})
    return tiere


def tracker_an(cfg):
    return cfg.get("modus") == "frei" and bool(cfg.get("tracker"))


def tracker_stand():
    return json_lesen(P().ordner / "tracker.json", {"liste": [], "basis": None, "alarm": None, "ruhe_bis": ""})


def tracker_intervall(cfg):
    """Minuten zwischen zwei Fotos: Tracker ca. N am Tag (bei Befall alle 30 Min.), sonst wie eingestellt."""
    if not tracker_an(cfg):
        return int(cfg.get("frei_intervall") or 0)
    if tracker_stand().get("alarm"):
        return TRACKER_ALARM_MIN
    return max(30, 1440 // max(1, int(cfg.get("tracker_fotos_tag") or 10)))


def schaedlinge_ki(daten):
    """Schnittstelle für ein späteres KI-Modell (siehe oben). None = nicht eingerichtet oder Fehler (dann grob zählen)."""
    url = os.environ.get("PLANTY_KI_URL", "").strip()
    if not url or not daten:
        return None
    try:
        anfrage = urllib.request.Request(url, data=daten, headers={"Content-Type": "image/jpeg"}, method="POST")
        with urllib.request.urlopen(anfrage, timeout=60) as r:
            antwort = json.loads(r.read(2_000_000))
        tiere = []
        for t in antwort.get("tiere", [])[:2000]:
            x, y = float(t["x"]), float(t["y"])
            if 0 <= x <= 1 and 0 <= y <= 1:
                tiere.append({"x": round(x, 4), "y": round(y, 4), "mm": round(float(t.get("mm") or 0), 1),
                              "art": str(t.get("art") or "?")[:40], "sicher": round(float(t.get("sicher") or 0), 2)})
        return tiere
    except Exception as e:
        melde(f"KI-Erkennung ({url}) nicht erreichbar oder falsche Antwort – zähle grob selbst: {e!r}"[:300])
        return None


def tracker_zaehlen(cfg, bild, daten=None):
    """(Tiere, Tafelbereich, Quelle "ki"/"grob") – Tiere None: keine Gelbtafel zu sehen."""
    box = gelbtafel_finden(bild, 0.01)
    ki = schaedlinge_ki(daten)
    if ki is not None:
        return ki, box, "ki"
    if not box:
        return None, None, ""
    return tiere_zaehlen(bild, box, int(cfg.get("tracker_laenge_mm") or 250)), box, "grob"


def tiere_text(tiere):
    """„3 × klein (Trauermücke?), 1 × hell (Weiße Fliege?)“"""
    zahl = {}
    for t in tiere:
        zahl[t["art"]] = zahl.get(t["art"], 0) + 1
    return ", ".join(f"{n} × " + (T(f"tracker.art_{a}") if a in TRACKER_ARTEN else a)
                     for a, n in sorted(zahl.items(), key=lambda x: -x[1])) or "–"


def tracker_auswerten(cfg, zeit, pfad):
    """Gelbtafel auf einem neuen Foto zählen. Unauffällige Fotos (keine neuen Tiere) werden gelöscht, sobald das
    nächste kommt – das neueste und das erste des Tages bleiben. Viele neue Tiere seit „gesehen“: Warnung (nur App)
    und alle 30 Min. ein Foto, bis man „gesehen, kümmere mich“ oder „ignorieren“ drückt."""
    daten = pfad.read_bytes()
    with Image.open(io.BytesIO(daten)) as b:
        bild = b.convert("RGB")
    tiere, box, quelle = tracker_zaehlen(cfg, bild, daten)
    warnung = None
    with P().sperre:
        s = tracker_stand()
        liste = s.get("liste") or []
        e = {"zeit": zeit.replace(microsecond=0).isoformat(), "datei": f"{pfad.parent.name}/{pfad.name}"}
        liste.append(e)
        liste.sort(key=lambda x: x["zeit"])
        neuestes = liste[-1] is e
        vorher = next((x for x in reversed(liste[:liste.index(e)]) if x.get("n") is not None), None)
        if tiere is None:
            e.update(n=None, auffaellig=True)
            if not vorher or liste[liste.index(e) - 1].get("n") is not None:
                melde("Tracker: keine Gelbtafel im Bild gefunden (verdeckt, zu dunkel oder verrutscht?)")
        else:
            n = len(tiere)
            e.update(n=n, tiere=tiere[:500], box=box, quelle=quelle)
            basis = s.get("basis")
            if neuestes and (basis is None or n < basis - 2):
                if basis is not None:
                    melde(f"Tracker: {n} statt {basis} Tiere – neue oder gereinigte Gelbtafel? Zähle ab jetzt neu.")
                basis = s["basis"] = n
            if neuestes and s.get("alarm"):
                s["alarm"]["n"] = n
            elif neuestes and basis is not None and n - basis >= int(cfg.get("tracker_schwelle") or 3) \
                    and (s.get("ruhe_bis") or "") < e["zeit"]:
                s["alarm"] = {"seit": e["zeit"], "basis": basis, "n": n}
                warnung = {"neu": n - basis, "n": n, "arten": tiere_text(tiere)}
            e["auffaellig"] = bool(s.get("alarm")) or vorher is None or n > vorher["n"] or vorher["zeit"][:10] != e["zeit"][:10]
            if neuestes and vorher and not vorher.get("auffaellig") and vorher.get("datei"):
                alt = frei_ordner(cfg) / vorher["datei"]
                if FREI_DATEI.fullmatch(alt.name) and TAG_ORDNER.fullmatch(alt.parent.name):
                    alt.unlink(missing_ok=True)
                vorher["datei"] = ""
                vorher.pop("tiere", None)
        s["liste"] = liste[-TRACKER_MAX:]
        json_schreiben(P().ordner / "tracker.json", s)
    if warnung:
        warnen("schaedlinge", "warn.schaedlinge", warnung, foto_pfad=pfad)
        P().jetzt_foto.set()                # neu planen: ab jetzt alle 30 Min.
    return tiere


def tracker_post(form):
    aktion = (form.get("aktion") or [""])[0]
    if aktion not in ("gesehen", "ignorieren"):
        raise ValueError(T("http.nicht_gefunden"))
    with P().sperre:
        s = tracker_stand()
        n = next((x["n"] for x in reversed(s.get("liste") or []) if x.get("n") is not None), s.get("basis"))
        s.update(basis=n, alarm=None)
        if aktion == "ignorieren":
            s["ruhe_bis"] = (datetime.now() + timedelta(hours=24)).replace(microsecond=0).isoformat()
        json_schreiben(P().ordner / "tracker.json", s)
    warnungen_erledigen(lambda w: w["art"] == "schaedlinge",
                        "Tracker: gesehen" if aktion == "gesehen" else "Tracker: ignoriert")
    melde("Tracker: Befall gesehen – zähle ab jetzt neue Tiere" if aktion == "gesehen"
          else "Tracker: Befall ignoriert – 24 Std. keine neue Warnung")
    P().jetzt_foto.set()                    # wieder normaler Plan
    return T("tracker.gesehen_ok") if aktion == "gesehen" else T("tracker.ignoriert_ok")


def tracker_karte(cfg):
    e = html.escape
    s = tracker_stand()
    liste = s.get("liste") or []
    letzte = next((x for x in reversed(liste) if x.get("n") is not None), None)
    plan = (T("tracker.plan_alarm", n=TRACKER_ALARM_MIN) if s.get("alarm")
            else T("tracker.plan", n=int(cfg.get("tracker_fotos_tag") or 10)))
    if liste and liste[-1].get("n") is None:
        stand = f'<p class="minus"><b>{T("tracker.keine_tafel")}</b></p>'
    elif not letzte:
        stand = f'<p>{T("tracker.noch_nichts")}</p>'
    else:
        stand = (f'<p><b>{T("tracker.stand", n=letzte["n"], neu=max(0, letzte["n"] - (s.get("basis") or 0)))}</b></p>'
                 f'<p class="klein">{e(tiere_text(letzte.get("tiere") or []))} · {e(datum_zeit_kurz(letzte["zeit"]))}'
                 f'{" · KI" if letzte.get("quelle") == "ki" else ""}</p>')
    alarm = ""
    if s.get("alarm"):
        a = s["alarm"]
        alarm = (f'<div style="border:2px solid var(--gefahr);border-radius:10px;padding:10px 12px;margin:8px 0">'
                 f'<p style="margin:0 0 8px"><b>🚨 {T("tracker.alarm", neu=a["n"] - a["basis"], seit=e(datum_zeit_kurz(a["seit"])))}</b></p>'
                 f'<form method="post" action="/tracker" style="display:flex;gap:8px;flex-wrap:wrap;margin:0">'
                 f'<button name="aktion" value="gesehen">👀 {T("tracker.gesehen")}</button>'
                 f'<button name="aktion" value="ignorieren" class="zweit">🙈 {T("tracker.ignorieren")}</button></form></div>')
    elif (s.get("ruhe_bis") or "") > datetime.now().isoformat():
        alarm = f'<p class="klein">🙈 {T("tracker.ruhe", bis=e(datum_zeit_kurz(s["ruhe_bis"])))}</p>'
    bild = ""
    mit_foto = next((x for x in reversed(liste) if x.get("datei") and (frei_ordner(cfg) / x["datei"]).is_file()), None)
    if mit_foto:
        marken = "".join(
            f'<rect x="{t["x"] * 1000 - 9:.0f}" y="{t["y"] * 1000 - 12:.0f}" width="18" height="24" fill="none" '
            f'stroke="{"#1e88e5" if t["art"] == "hell" else "#e53935"}" stroke-width="2" vector-effect="non-scaling-stroke"/>'
            for t in mit_foto.get("tiere") or [])
        url = f'/freifoto?f={urllib.parse.quote(mit_foto["datei"])}'
        bild = (f'<div style="position:relative;max-width:100%"><a href="{url}" target="_blank">'
                f'<img class="foto" src="{url}" alt="" style="display:block"></a>'
                f'<svg viewBox="0 0 1000 1000" preserveAspectRatio="none" style="position:absolute;inset:0;width:100%;height:100%;pointer-events:none">'
                f'{marken}</svg></div><p class="klein">{T("tracker.markiert")}</p>')
    grenze = (datetime.now() - timedelta(days=7)).isoformat()
    punkte = [x for x in liste if x.get("n") is not None and x["zeit"] >= grenze]
    verlauf = ""
    if len(punkte) >= 2:
        t0 = datetime.fromisoformat(punkte[0]["zeit"]).timestamp()
        t1 = max(t0 + 1, datetime.fromisoformat(punkte[-1]["zeit"]).timestamp())
        hoch = max(1, max(x["n"] for x in punkte))
        pts = " ".join(f'{(datetime.fromisoformat(x["zeit"]).timestamp() - t0) / (t1 - t0) * 600:.1f},'
                       f'{150 - x["n"] / hoch * 140:.1f}' for x in punkte)
        verlauf = (f'<svg viewBox="0 0 600 160" style="width:100%;height:auto;background:var(--bg);border-radius:8px">'
                   f'<polyline fill="none" stroke="var(--akzent)" stroke-width="2" points="{pts}"/>'
                   f'<text x="4" y="14" font-size="11" fill="currentColor">{hoch}</text>'
                   f'<text x="4" y="156" font-size="11" fill="currentColor">0 · {T("tracker.verlauf")}</text></svg>')
    return (f'<div class="karte"><h3 style="margin-top:0">🪰 {T("tracker.titel")}</h3><p class="klein">{e(plan)}</p>'
            f'{alarm}{stand}{bild}{verlauf}<form method="post" action="/jetzt" style="margin-top:10px">'
            f'<button class="zweit">📸 {T("tracker.jetzt")}</button></form></div>')


# Nebenbei auf Pflanzenkameras: Ist eine Gelbtafel im Bild, wird sie mitgezählt. Die Kamera macht dabei nichts anders
# (kein 30-Min.-Takt) – es gibt nur einen Hinweis in der App, wenn deutlich mehr Tiere drauf sind.
def schaedlinge_nebenbei(cfg, zeit, bild):
    if not cfg.get("schaedlinge_pruefen", True):
        return
    box = gelbtafel_finden(bild, 0.015)
    if not box:
        return
    tiere = tiere_zaehlen(bild, box, int(cfg.get("tracker_laenge_mm") or 250))
    if tiere is None:
        return
    n = len(tiere)
    warnung = None
    with P().sperre:
        s = json_lesen(P().ordner / "schaedlinge.json", {})
        basis = s.get("basis")
        if basis is None or n < basis - 2:
            basis = n
        if n - basis >= int(cfg.get("tracker_schwelle") or 3):
            warnung = {"neu": n - basis, "n": n, "arten": tiere_text(tiere)}
            basis = n                       # nächster Hinweis erst bei weiteren neuen Tieren
        json_schreiben(P().ordner / "schaedlinge.json", {"basis": basis, "n": n, "zeit": zeit.replace(microsecond=0).isoformat(),
                                                         "arten": tiere_text(tiere)})
    if warnung:
        warnen("schaedlinge", "warn.schaedlinge_pflanze", warnung)


def frei_felder(c):
    """Eigene Einstellungen der Freecam (Teil des Einstellungsformulars)."""
    e = html.escape
    wahl = "".join(f'<option value="{m}"{" selected" if str(m) == str(c.get("frei_intervall")) else ""}>'
                   f'{e(intervall_text(m))}</option>' for m in FREI_INTERVALLE)
    an = c["benachrichtigen"] not in (False, "", None)
    return (f'<fieldset><legend>📹 {T("frei.titel")}{hilfe_knopf("freecam")}</legend>'
            f'<label>{T("frei.feld_intervall")}</label><select name="frei_intervall">{wahl}</select>'
            f'<label>{T("frei.feld_ordner")}</label><input type="text" name="archiv_ordner" value="{e(str(c["archiv_ordner"] or ""))}" '
            f'placeholder="{e(T("form.archiv_ordner_leer"))}">'
            f'<label>{T("frei.feld_tage")}</label><input type="number" name="frei_tage" value="{e(str(c.get("frei_tage", 0)))}" '
            f'required min="0" max="365"><div class="klein">{T("frei.tage_hilfe")}</div>'
            f'<label>{T("form.kamera_warnung")}</label><input type="number" name="kamera_warnung_minuten" '
            f'value="{e(str(c["kamera_warnung_minuten"]))}" required min="10" max="1440">'
            f'<label><input type="checkbox" name="benachrichtigen" {"checked" if an else ""}> {T("form.desktop")}</label>'
            + zusatz_auswahl(c) + f'</fieldset>'
            f'<fieldset><legend>🪰 {T("tracker.titel")}</legend>'
            f'<label><input type="checkbox" name="tracker"{" checked" if c.get("tracker") else ""}> {T("tracker.feld_an")}</label>'
            f'<div class="klein">{T("tracker.feld_hilfe")}</div>'
            f'<label>{T("tracker.feld_fotos")}</label><input type="number" name="tracker_fotos_tag" '
            f'value="{e(str(c.get("tracker_fotos_tag", 10)))}" required min="2" max="48">'
            f'<label>{T("tracker.feld_schwelle")}</label><input type="number" name="tracker_schwelle" '
            f'value="{e(str(c.get("tracker_schwelle", 3)))}" required min="1" max="500">'
            f'<label>{T("tracker.feld_laenge")}</label><input type="number" name="tracker_laenge_mm" '
            f'value="{e(str(c.get("tracker_laenge_mm", 250)))}" required min="30" max="2000"></fieldset>')


def zusatz_auswahl(c):
    """Freecam-Einstellung: als Zusatzkamera zu einem Grow gehören (weitere Ansicht derselben Pflanzen)."""
    e = html.escape
    eigene = _aktuell.get()
    grows = [(k, mit_kamera(k, lade_config)) for k in KAMERAS.values() if k is not eigene and kamera_modus(k) == "pflanzen"]
    wahl = f'<option value="">{T("zusatz.keiner")}</option>' + "".join(
        f'<option value="{e(k.id)}"{" selected" if c.get("zusatz_zu") == k.id else ""}>{e(ck["name"])}</option>' for k, ck in grows)
    return (f'<label>{T("zusatz.feld")}</label><select name="zusatz_zu">{wahl}</select>'
            f'<div class="klein">{T("zusatz.feld_hilfe")}</div>')


def frei_lesen(form, c, kamera_id):
    wert = lambda k: form.get(k, [""])[0].strip()
    neu = {}
    try:
        neu["frei_intervall"] = int(wert("frei_intervall"))
    except ValueError:
        neu["frei_intervall"] = -1
    if neu["frei_intervall"] not in FREI_INTERVALLE:
        raise ValueError(T("fehler.frei_intervall"))
    for k, lo, hi, titel in (("frei_tage", 0, 365, T("frei.feld_tage")),
                             ("kamera_warnung_minuten", 10, 1440, T("feld.kamera_warnung")),
                             ("tracker_fotos_tag", 2, 48, T("tracker.feld_fotos")),
                             ("tracker_schwelle", 1, 500, T("tracker.feld_schwelle")),
                             ("tracker_laenge_mm", 30, 2000, T("tracker.feld_laenge"))):
        try:
            v = int(wert(k))
        except ValueError:
            raise ValueError(T("fehler.zahl", feld=titel)) from None
        if not lo <= v <= hi:
            raise ValueError(T("fehler.bereich", feld=titel, von=lo, bis=hi))
        neu[k] = v
    neu["archiv_ordner"] = archiv_ordner_lesen(wert("archiv_ordner"), c["name"], kamera_id)
    neu["benachrichtigen"] = "benachrichtigen" in form
    neu["tracker"] = "tracker" in form
    z = wert("zusatz_zu")
    if z and (z == kamera_id or z not in KAMERAS or kamera_modus(KAMERAS[z]) != "pflanzen"):
        raise ValueError(T("usb.ziel_fehlt"))
    neu["zusatz_zu"] = z
    return neu


def modus_setzen(modus):
    """Pflanzenkamera ↔ Freecam. Nur ohne laufenden Grow; Fotos und Daten bleiben, wo sie sind."""
    cfg = lade_config()
    if modus not in ("frei", "pflanzen"):
        raise ValueError(T("http.nicht_gefunden"))
    if modus == cfg.get("modus", "pflanzen"):
        return
    if cfg["grow_laeuft"] or pause_info():
        raise ValueError(T("frei.erst_abschliessen"))
    cfg.update(modus=modus, grow_laeuft=False, einrichtung="")
    speichere_config(cfg)
    melde("Kamera wird jetzt als Freecam genutzt (Livebild und Fotos nach Plan)" if modus == "frei"
          else "Kamera wird wieder als Pflanzenkamera genutzt – neuen Grow einrichten")
    P().jetzt_foto.set()


def seite_frei(tag="", meldung="", fehler=False):
    """Übersicht der Freecam: Livebild, letztes Foto, Fotos eines Tages (als Tracker: dazu die Gelbtafel)."""
    cfg = lade_config()
    e = html.escape
    tage = frei_tage(cfg)
    tag = tag if tag in tage else (tage[0] if tage else "")
    fotos = frei_fotos(cfg, tag) if tag else []
    neuestes = ""
    if tage:
        letzte = frei_fotos(cfg, tage[0])
        if letzte:
            neuestes = f"{tage[0]}/{letzte[-1]}"
    infos = [T("frei.plan", plan=intervall_text(int(cfg.get("frei_intervall") or 0)))]
    if neuestes:
        infos.append(T("frei.letztes", zeit=f"{neuestes[:10]} {neuestes[11:19].replace('-', ':')}"))
    held = f"""<div class="karte"><div class="klein">📹 {e(cfg["name"])} · {T("frei.titel")}</div>
<h2 style="margin:4px 0 8px">{e(cfg["name"])}{hilfe_knopf("freecam")}</h2>
<div class="infos">{"".join(f'<span class="info">{e(t)}</span>' for t in infos)}</div>
{live_html()}
{f'<p class="klein">{T("frei.neuestes")}</p><a href="/freifoto?f={urllib.parse.quote(neuestes)}" target="_blank">'
 f'<img class="foto" src="/freifoto?f={urllib.parse.quote(neuestes)}" alt=""></a>' if neuestes else ""}</div>"""
    if not tage:
        galerie = f'<p>{T("frei.keine")}</p>'
    else:
        wahl = "".join(f'<option value="{t}"{" selected" if t == tag else ""}>{t}</option>' for t in tage)
        zeigen = list(reversed(fotos))[:60]
        bilder = "".join(
            f'<a href="/freifoto?f={urllib.parse.quote(tag + "/" + f)}" target="_blank" title="{e(f[:8].replace("-", ":"))}">'
            f'<img src="/freifoto?f={urllib.parse.quote(tag + "/" + f)}&amp;klein=1" alt="" loading="lazy" '
            f'style="width:100%;border-radius:6px"><div class="klein" style="text-align:center">{e(f[:8].replace("-", ":"))}</div></a>'
            for f in zeigen)
        galerie = (f'<form method="get" action="/" style="margin:0 0 10px"><label>{T("frei.tag")}</label>'
                   f'<select name="tag" onchange="this.form.submit()">{wahl}</select></form>'
                   f'<p class="klein">{T("frei.anzahl", n=len(fotos))}'
                   + (" " + T("frei.nur_neueste", n=len(zeigen)) if len(fotos) > len(zeigen) else "")
                   + f'<br>{T("frei.ordner", pfad=e(str(frei_ordner(cfg))))}</p>'
                   f'<div style="display:grid;grid-template-columns:repeat(auto-fill,minmax(150px,1fr));gap:8px">{bilder}</div>')
    if tracker_an(cfg):
        held += tracker_karte(cfg)
    if meldung:
        held = f'<div class="karte"><p class="{"minus" if fehler else "plus"}" style="margin:0"><b>{e(meldung)}</b></p></div>' + held
    return seite(T("seite.uebersicht"), held + netz_status() + f'<div class="karte"><h3 style="margin-top:0">🖼 {T("frei.fotos")}</h3>{galerie}</div>'
                 + f"""<div class="karte"><h3 style="margin-top:0">{T("start.protokoll")}{hilfe_knopf("protokoll")}</h3>
<pre>{e(chr(10).join(reversed(P().log)))}</pre></div>""", nachladen=True, aktiv="start")


def frei_karte(kam):
    """Karte einer Freecam auf „Alle Kameras“."""
    token = _aktuell.set(kam)
    try:
        cfg = lade_config()
        e = html.escape
        tage = frei_tage(cfg)
        letzte = frei_fotos(cfg, tage[0]) if tage else []
        bild = (f'<img class="foto" src="{kam.basis}/freifoto?f={urllib.parse.quote(tage[0] + "/" + letzte[-1])}&amp;klein=1">'
                if letzte else "")
        hinweis = T("alle.ausfall") if kamera_ausfall() else ""
        if tracker_an(cfg):
            s = tracker_stand()
            letzte = next((x for x in reversed(s.get("liste") or []) if x.get("n") is not None), None)
            if s.get("alarm"):
                hinweis = (hinweis + " " if hinweis else "") + "🚨 " + T("tracker.alarm_kurz", neu=s["alarm"]["n"] - s["alarm"]["basis"])
            elif letzte:
                bild += f'<p class="klein">🪰 {T("tracker.kurz", n=letzte["n"])}</p>'
        return f"""<a href="{kam.basis}/" style="text-decoration:none;color:inherit">
<div class="karte kamkarte"><div class="oben">📹 {e(cfg["name"])}</div>
<h3 style="margin:2px 0 10px">{T("frei.titel")}</h3>{bild}
{f'<p style="color:var(--minus)"><b>{e(hinweis)}</b></p>' if hinweis else ""}
<p class="klein">{e(T("frei.plan", plan=intervall_text(int(cfg.get("frei_intervall") or 0))))}<br>{e(cfg["kamera_url"])}</p></div></a>"""
    finally:
        _aktuell.reset(token)


# ---------------------------------------------------------------- Zugang (Login) und HTTPS
# Ein Profil (Benutzername + Passwort, frei wählbar) schützt die ganze Weboberfläche. Gespeichert wird nur ein
# scrypt-Hash des Passworts. Nach dem Anmelden hält ein zufälliges Sitzungs-Token im Cookie die Anmeldung:
# ohne „Angemeldet bleiben“ bis der Browser geschlossen wird (und höchstens 12 Std. ohne Benutzung),
# mit „Angemeldet bleiben“ höchstens 7 Tage – danach muss man sich in jedem Fall neu anmelden.
# Die Weboberfläche läuft über HTTPS mit einem selbst ausgestellten Zertifikat (daten/tls/).
SITZUNGEN = DATEN / "sitzungen.json"
SITZUNG_COOKIE = "planty_sitzung"
SITZUNG_MAX_TAGE = 7
SITZUNG_LEERLAUF_STD = 12
SITZUNG_LEERLAUF_WAECHTER_MIN = 30      # Wächter: kein „angemeldet bleiben“, nach 30 Min. Pause neu anmelden
sitzungs_sperre = threading.Lock()
TLS_ORDNER = DATEN / "tls"
TLS = {"an": False, "fingerabdruck": ""}
EINFACHE_PASSWOERTER = {"0000", "1111", "1234", "12345", "123456", "1234567", "12345678", "123456789", "password",
                        "passwort", "admin", "qwertz", "qwerty", "hallo", "geheim", "planty", "letmein", "abc123",
                        "cannabis", "weed", "test", "ganja", "iloveyou", "sommer", "schatz", "fussball"}
LOGIN_FREI_VERSUCHE = 5                  # danach wachsende Wartezeit (30 s, 60 s, … höchstens 15 Min.)
fehlversuche = {}                        # IP → (Anzahl, gesperrt bis, letzter Fehlversuch) – alles time.time()
FEHLVERSUCHE_VERGESSEN_STD = 24          # so lange ohne neuen Fehlversuch → Zähler wieder bei 0
fehl_sperre = threading.Lock()
pruef_sperre = threading.Lock()          # Passwörter nur nacheinander prüfen (Sperre greift auch bei Parallelversuchen)


def passwort_hash(pw):
    salz = secrets.token_bytes(16)
    try:
        h = hashlib.scrypt(pw.encode(), salt=salz, n=2 ** 14, r=8, p=1, dklen=32)
        return f"scrypt$16384$8$1${salz.hex()}${h.hex()}"
    except (AttributeError, ValueError):          # Python ohne scrypt (selten): PBKDF2
        h = hashlib.pbkdf2_hmac("sha256", pw.encode(), salz, 600_000)
        return f"pbkdf2$600000${salz.hex()}${h.hex()}"


def passwort_pruefen(pw, gespeichert):
    try:
        t = gespeichert.split("$")
        if t[0] == "scrypt":
            neu = hashlib.scrypt(pw.encode(), salt=bytes.fromhex(t[4]), n=int(t[1]), r=int(t[2]), p=int(t[3]),
                                 dklen=len(t[5]) // 2)
            soll = t[5]
        elif t[0] == "pbkdf2":
            neu = hashlib.pbkdf2_hmac("sha256", pw.encode(), bytes.fromhex(t[2]), int(t[1]))
            soll = t[3]
        else:
            return False
        return hmac.compare_digest(neu.hex(), soll)
    except (ValueError, IndexError, AttributeError):
        return False


# ---- Konten: Admins dürfen alles, Wächter nur ansehen (Bilder und Infos zu Kameras, Pflanzen, Grows).
# Neue Konten legt ein Admin an; die Person bekommt einen Einmal-Code (24 Std., nur einmal gültig) und legt
# damit selbst Benutzernamen und Passwort fest. Benutzernamen liegen verschlüsselt, Passwörter nur als Hash.
ROLLEN = ("admin", "waechter")
# Profil (bei der Ersteinrichtung gewählt, in den Einstellungen änderbar): wie viele Konten es geben darf.
# None = unbegrenzt
PROFILE = {"einzel": {"admin": 1, "waechter": 0},
           "waechter": {"admin": 1, "waechter": 3},
           "mega": {"admin": 10, "waechter": None}}


def profil_passend(konten):
    """Kleinstes Profil, in das die vorhandenen Konten passen (für Installationen von vor den Profilen)."""
    for name, grenzen in PROFILE.items():
        if all(grenzen[r] is None or sum(1 for k in konten if k.get("rolle") == r) <= grenzen[r] for r in ROLLEN):
            return name
    return "mega"


def lade_profil():
    roh = lade_gesamt()
    p = roh.get("profil")
    return p if p in PROFILE else profil_passend(konten_roh(roh))


def profil_text(p):
    return T(f"profil.{p}") if p in PROFILE else p


def profil_fehler(profil, konten, dazu=None):
    """Fehlertext, wenn die Konten (plus ein weiteres mit Rolle dazu) nicht ins Profil passen, sonst ""."""
    grenzen = PROFILE[profil]
    for r in ROLLEN:
        n = sum(1 for k in konten if k.get("rolle") == r) + (1 if dazu == r else 0)
        if grenzen[r] is not None and n > grenzen[r]:
            if grenzen[r] == 0:
                return T("profil.keine_waechter", profil=profil_text(profil))
            return T("profil.zu_viele", profil=profil_text(profil), rolle=rolle_text(r), n=grenzen[r])
    return ""


def profil_setzen(profil):
    if profil not in PROFILE:
        raise ValueError(T("profil.fehlt"))
    with config_sperre:
        roh = lade_gesamt()
        fehler = profil_fehler(profil, konten_roh(roh))
        if fehler:
            raise ValueError(fehler + " " + T("profil.erst_loeschen"))
        roh["profil"] = profil
        speichere_gesamt(roh)


def profil_auswahl(aktuell=""):
    """Radioknöpfe mit kurzer Beschreibung (Ersteinrichtung und Einstellungen)."""
    return "".join(
        f'<label style="display:block;border:1px solid var(--linie);border-radius:10px;padding:8px 12px;margin:6px 0;'
        f'cursor:pointer"><input type="radio" name="profil" value="{p}" required{" checked" if p == aktuell else ""}> '
        f'<b>{T(f"profil.{p}")}</b><br><span class="klein">{T(f"profil.{p}_text")}</span></label>' for p in PROFILE)
KONTEN_MAX = 50
CODE_ZEICHEN = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"       # ohne 0/O und 1/I – gut abzuschreiben
CODE_GUELTIG_STD = 24
PFLICHT_MIN = 30            # so lange gilt eine Anmeldung, mit der man nur Zugangsdaten festlegen kann
PW_MIN, PW_MAX = 8, 256
_konto = contextvars.ContextVar("konto", default=None)     # angemeldetes Konto der laufenden Anfrage
_attrappe = []


def konten_roh(roh):
    liste = roh.get("konten")
    return [k for k in liste if isinstance(k, dict) and k.get("id")] if isinstance(liste, list) else []


def konto_lesbar(k):
    k = dict(k)
    k["name"] = entschluesseln(k.get("name")) or ""
    k["bezeichnung"] = entschluesseln(k.get("bezeichnung")) or ""
    return k


def lade_konten():
    return [konto_lesbar(k) for k in konten_roh(lade_gesamt())]


def eingerichtet(k):
    return bool(k.get("hash"))


def admin_da():
    return any(k.get("rolle") == "admin" and eingerichtet(k) for k in lade_konten())


def ist_admin():
    k = _konto.get()
    return bool(k) and k.get("rolle") == "admin"


def rolle_text(rolle):
    return {"admin": T("rolle.admin"), "waechter": T("rolle.waechter")}.get(rolle, rolle or "")


def konto_name(k):
    return k.get("name") or k.get("bezeichnung") or T("konten.ohne_name")


def konto_aendern(kid, aendern):
    """aendern(eintrag) bearbeitet den gespeicherten Eintrag; aendern=None löscht das Konto."""
    with config_sperre:
        roh = lade_gesamt()
        liste = konten_roh(roh)
        treffer = [i for i, k in enumerate(liste) if k["id"] == kid]
        if not treffer:
            raise ValueError(T("konten.unbekannt"))
        if aendern is None:
            liste.pop(treffer[0])
        else:
            aendern(liste[treffer[0]])
        roh["konten"] = liste
        speichere_gesamt(roh)


def passwort_fehler(pw, name=""):
    """Regeln für alle Konten: 8–256 Zeichen mit Buchstaben, Zahlen und Sonderzeichen. Liste der Verstöße."""
    f = []
    if not PW_MIN <= len(pw) <= PW_MAX:
        f.append(T("pw.laenge", min=PW_MIN, max=PW_MAX))
    if not any(c.isalpha() for c in pw):
        f.append(T("pw.buchstabe"))
    if not any(c.isdigit() for c in pw):
        f.append(T("pw.zahl"))
    if not any(not c.isalnum() and not c.isspace() for c in pw):
        f.append(T("pw.sonderzeichen"))
    if len(name) >= 3 and name.casefold() in pw.casefold():
        f.append(T("pw.name"))
    if len(set(pw)) < 5 or pw.casefold() in EINFACHE_PASSWOERTER:
        f.append(T("pw.einfach"))
    return f


def name_pruefen(name, kid=None):
    name = name.strip()
    if not name or len(name) > 60 or any(ord(c) < 32 for c in name):
        raise ValueError(T("zugang.fehler_name"))
    if any(k["id"] != kid and k["name"].casefold() == name.casefold() for k in lade_konten()):
        raise ValueError(T("konten.name_vergeben"))
    return name


def zugangsdaten_pruefen(name, pw, pw2, kid=None):
    """Neue Zugangsdaten prüfen. Gibt den bereinigten Benutzernamen zurück, Fehler → ValueError."""
    name = name_pruefen(name, kid)
    if pw != pw2:
        raise ValueError(T("zugang.fehler_gleich"))
    fehler = passwort_fehler(pw, name)
    if fehler:
        raise ValueError(T("pw.unsicher") + " " + " · ".join(fehler))
    return name


def konto_zugang_setzen(kid, name=None, pw=None):
    """Neuer Benutzername und/oder neues Passwort. Neue Version → alle Sitzungen des Kontos enden."""
    version = secrets.token_hex(8)

    def aendern(e):
        if name is not None:
            e["name"] = verschluesseln(name)
            e.pop("benutzer_hash", None)
        if pw is not None:
            e["hash"] = passwort_hash(pw)
            e.pop("pw_neu", None)
        e.pop("einladung", None)
        e.pop("eingeloest", None)
        e.update(version=version, geaendert=datetime.now().replace(microsecond=0).isoformat())
    konto_aendern(kid, aendern)
    return version


def code_schluessel(code):
    return token_schluessel(re.sub(r"[^A-Z0-9]", "", code.upper()))


def code_vergeben(e):
    """Neuer Einmal-Code für den Eintrag e (gespeichert wird nur sein Hash). Gibt den Code zurück."""
    roh = "".join(secrets.choice(CODE_ZEICHEN) for _ in range(16))        # 80 Bit
    e["einladung"] = {"code": code_schluessel(roh), "bis": time.time() + CODE_GUELTIG_STD * 3600}
    e.pop("eingeloest", None)
    return "-".join(roh[i:i + 4] for i in range(0, 16, 4))


def konto_anlegen(rolle, bezeichnung):
    """Neues Konto (noch ohne Zugangsdaten) mit Einmal-Code. Gibt (Konto-ID, Code) zurück."""
    if rolle not in ROLLEN:
        raise ValueError(T("konten.rolle_fehlt"))
    fehler = profil_fehler(lade_profil(), konten_roh(lade_gesamt()), dazu=rolle)
    if fehler:
        raise ValueError(fehler)
    bezeichnung = bezeichnung.strip()
    if not bezeichnung or len(bezeichnung) > 60 or any(ord(c) < 32 for c in bezeichnung):
        raise ValueError(T("konten.bezeichnung_fehlt"))
    jetzt = datetime.now().replace(microsecond=0).isoformat()
    e = {"id": secrets.token_hex(4), "rolle": rolle, "bezeichnung": verschluesseln(bezeichnung),
         "version": secrets.token_hex(8), "erstellt": jetzt, "geaendert": jetzt}
    code = code_vergeben(e)
    with config_sperre:
        roh = lade_gesamt()
        liste = konten_roh(roh)
        if len(liste) >= KONTEN_MAX:
            raise ValueError(T("konten.zu_viele", n=KONTEN_MAX))
        roh["konten"] = liste + [e]
        speichere_gesamt(roh)
    return e["id"], code


def konto_code_neu(kid):
    code = []
    konto_aendern(kid, lambda e: code.append(code_vergeben(e)))
    return code[0]


def code_einloesen(code):
    """Einmal-Code prüfen und sofort entwerten. Gibt das Konto zurück, sonst None."""
    schl = code_schluessel(code)
    with config_sperre:
        roh = lade_gesamt()
        liste = konten_roh(roh)
        for e in liste:
            ein = e.get("einladung")
            if isinstance(ein, dict) and hmac.compare_digest(str(ein.get("code", "")), schl):
                if ein.get("bis", 0) < time.time():
                    return None
                e.pop("einladung")
                e["eingeloest"] = datetime.now().replace(microsecond=0).isoformat()
                roh["konten"] = liste
                speichere_gesamt(roh)
                return konto_lesbar(e)
    return None


def anmelden_pruefen(name, pw):
    """Konto zu Benutzername und Passwort, sonst None. Es wird immer ein Passwort-Hash geprüft –
    die Antwortzeit verrät nicht, ob es den Benutzernamen gibt."""
    name = name.strip()
    kandidat = None
    for k in lade_konten():
        if not eingerichtet(k):
            continue
        if k["name"]:
            gleich = hmac.compare_digest(k["name"].casefold().encode(), name.casefold().encode())
        else:                                   # Zugang von vor Dezember 2026: Name nur als Hash bekannt
            gleich = bool(k.get("benutzer_hash")) and passwort_pruefen(name, k["benutzer_hash"])
        if gleich:
            kandidat = k
            break
    if not _attrappe:
        _attrappe.append(passwort_hash(secrets.token_hex(16)))
    ok = passwort_pruefen(pw, kandidat["hash"] if kandidat else _attrappe[0])
    return kandidat if kandidat and ok else None


def datum_zeit_kurz(iso):
    return (iso or "")[:16].replace("T", " ")


def geheimnisse_aufraeumen():
    """Beim Start: Geheimnisse in config.json verschlüsseln (falls noch Klartext von älteren Versionen) und
    Kamera-Passwörter aus alten Grow-Schnappschüssen entfernen."""
    with config_sperre:
        if CONFIG.exists():
            speichere_gesamt(lade_gesamt())
    for g in DATEN.glob("kameras/*/grows/*/grow.json"):
        d = json_lesen(g, {})
        if any(k in d for k in GEHEIME_FELDER):
            for k in GEHEIME_FELDER:
                d.pop(k, None)
            json_schreiben(g, d)
    zugang_umstellen()
    konten_umstellen()
    telegram_umstellen()


def protokoll_namen_entfernen():
    """Ältere Versionen haben Benutzernamen ins Protokoll geschrieben – einmalig herausnehmen."""
    if not GLOBAL_LOGDATEI.exists():
        return
    text = GLOBAL_LOGDATEI.read_text(encoding="utf-8", errors="replace")
    neu = re.sub(r"Angemeldet: .*? von ", "Angemeldet von ", text)
    neu = re.sub(r" \(Benutzername „[^\n]*?“, (\d+)\. Fehlversuch\)", r" (\1. Fehlversuch)", neu)
    neu = re.sub(r"Zugang eingerichtet \(Benutzer „[^\n]*?“, von ", "Zugang eingerichtet (von ", neu)
    neu = re.sub(r"Zugang geändert \(Benutzer „[^\n]*?“\)", "Zugang geändert", neu)
    if neu != text:
        tmp = GLOBAL_LOGDATEI.with_name(".planty.log.tmp")
        tmp.write_text(neu, encoding="utf-8")
        ersetzen(tmp, GLOBAL_LOGDATEI)


def zugang_umstellen():
    """Ältere Version hat den Benutzernamen im Klartext gespeichert: in einen Hash umwandeln."""
    with config_sperre:
        roh = lade_gesamt()
        z = roh.get("zugang")
        if not (isinstance(z, dict) and z.get("benutzer") and z.get("hash")):
            return
        roh["zugang"] = {"benutzer_hash": passwort_hash(z["benutzer"]), "hash": z["hash"],
                         "geaendert": z.get("geaendert", "")}
        speichere_gesamt(roh)
    melde("Zugang umgestellt: Benutzername wird jetzt nur noch als Hash gespeichert")


def konten_umstellen():
    """Bis Dezember 2026 gab es nur einen Zugang. Er wird zum ersten Admin-Konto – mit der Pflicht, ein
    Passwort nach den strengeren Regeln festzulegen. Dabei werden alle Geräte abgemeldet."""
    with config_sperre:
        roh = lade_gesamt()
        z = roh.get("zugang")
        if not isinstance(z, dict):
            return
        liste = konten_roh(roh)
        if z.get("benutzer_hash") and z.get("hash"):
            liste.append({"id": secrets.token_hex(4), "rolle": "admin", "benutzer_hash": z["benutzer_hash"],
                          "hash": z["hash"], "version": secrets.token_hex(8), "pw_neu": True,
                          "erstellt": z.get("geaendert", ""), "geaendert": z.get("geaendert", "")})
        if z.get("zurueckgesetzt"):
            roh["zugang_zurueckgesetzt"] = z["zurueckgesetzt"]
        roh["konten"] = liste
        roh.pop("zugang")
        speichere_gesamt(roh)
    json_schreiben(SITZUNGEN, {})
    melde("Zugang auf Konten umgestellt (Admin/Wächter) – alle Geräte abgemeldet, neues Passwort nötig")


# ---- Erstanmeldung: admin / admin, nur solange noch kein eigener Zugang eingerichtet ist
# Sicherungen, damit niemand zuvorkommt: gilt nur ERST_FENSTER_MIN nach dem Start bzw. Zurücksetzen; nach dem
# Anmelden ist nur das Festlegen eigener Zugangsdaten möglich (kein WLAN, keine Kameras); solange diese
# Einrichtungs-Sitzung läuft, nimmt Planty admin/admin von keinem anderen Gerät an; danach ist admin/admin weg.
ERST_BENUTZER = ERST_PASSWORT = "admin"
ERST_FENSTER_MIN = 60
EINRICHTUNG_MIN = 30
EINRICHTUNG = {"token": "", "bis": 0.0, "ip": ""}
PROZESS_START = time.time()


def erst_fenster_bis():
    """Bis wann admin/admin gilt (0 = gar nicht, weil es schon ein Admin-Konto gibt)."""
    if admin_da():
        return 0
    beginn = PROZESS_START
    zurueck = lade_gesamt().get("zugang_zurueckgesetzt")
    if zurueck:
        try:
            beginn = max(beginn, datetime.fromisoformat(zurueck).timestamp())
        except (ValueError, TypeError):
            pass
    return beginn + ERST_FENSTER_MIN * 60


def einrichtung_aktiv(token=None):
    """Läuft eine Einrichtungs-Sitzung (optional: genau diese)?"""
    with sitzungs_sperre:
        if EINRICHTUNG["bis"] < time.time():
            EINRICHTUNG.update(token="", bis=0.0, ip="")
            return False
        if token is None:
            return True
        return bool(token) and hmac.compare_digest(EINRICHTUNG["token"], token_schluessel(token))


def zugang_zuruecksetzen():
    """Alle Admin-Konten weg, alle abgemeldet – danach gilt wieder die Erstanmeldung admin/admin.
    Wächter-Konten bleiben (sie können ohnehin nichts verändern)."""
    with config_sperre:
        roh = lade_gesamt()
        roh["konten"] = [k for k in konten_roh(roh) if k.get("rolle") != "admin"]
        roh["zugang_zurueckgesetzt"] = datetime.now().replace(microsecond=0).isoformat()
        speichere_gesamt(roh)
    json_schreiben(SITZUNGEN, {})


def token_schluessel(token):
    return hashlib.sha256(token.encode()).hexdigest()   # gespeichert wird nur der Hash des Tokens


def sitzung_gueltig(e, jetzt):
    try:
        start = datetime.fromisoformat(e["start"])
        if jetzt - start > timedelta(days=SITZUNG_MAX_TAGE):
            return False
        if e.get("nur_zugang") and jetzt - start > timedelta(minutes=PFLICHT_MIN):
            return False
        if not e.get("merken") and jetzt - datetime.fromisoformat(e["zuletzt"]) > timedelta(hours=SITZUNG_LEERLAUF_STD):
            return False
        return True
    except (KeyError, TypeError, ValueError):
        return False


def sitzung_neu(k, merken, ip, nur_zugang=False):
    """Neue Anmeldung für Konto k. nur_zugang: taugt nur zum Festlegen der eigenen Zugangsdaten."""
    token = secrets.token_urlsafe(32)
    jetzt = datetime.now().replace(microsecond=0)
    with sitzungs_sperre:
        d = {s: v for s, v in json_lesen(SITZUNGEN, {}).items() if isinstance(v, dict) and sitzung_gueltig(v, jetzt)}
        d[token_schluessel(token)] = {"konto": k["id"], "version": k.get("version"),
                                      "start": jetzt.isoformat(), "zuletzt": jetzt.isoformat(),
                                      "merken": bool(merken) and not nur_zugang, "ip": ip,
                                      "nur_zugang": bool(nur_zugang)}
        json_schreiben(SITZUNGEN, d)
    return token


def sitzung_pruefen(token):
    """(Konto, Sitzung), wenn die Anmeldung gültig ist, sonst None. Endet, sobald das Konto gelöscht ist oder
    neue Zugangsdaten hat. Die letzte Benutzung wird höchstens alle 5 Min. gespeichert."""
    if not token:
        return None
    konten = {k["id"]: k for k in lade_konten()}
    schl = token_schluessel(token)
    jetzt = datetime.now().replace(microsecond=0)
    with sitzungs_sperre:
        d = json_lesen(SITZUNGEN, {})
        e = d.get(schl)
        if not isinstance(e, dict):
            return None
        k = konten.get(e.get("konto"))
        waechter_abgelaufen = k and k.get("rolle") != "admin" and (
            e.get("merken") or jetzt - datetime.fromisoformat(e["zuletzt"]) > timedelta(minutes=SITZUNG_LEERLAUF_WAECHTER_MIN))
        if not k or not sitzung_gueltig(e, jetzt) or e.get("version") != k.get("version") or waechter_abgelaufen:
            d.pop(schl, None)
            json_schreiben(SITZUNGEN, d)
            return None
        if jetzt - datetime.fromisoformat(e["zuletzt"]) > timedelta(minutes=5):
            e["zuletzt"] = jetzt.isoformat()
            json_schreiben(SITZUNGEN, d)
    return k, e


def sitzungen_beenden(kid=None, ausser=None, version=None):
    """Meldet die Geräte eines Kontos ab (kid=None: aller Konten) – außer der Sitzung ausser (die bekommt
    ggf. die neue Version des Kontos). Gibt die Anzahl der abgemeldeten Geräte zurück."""
    schl = token_schluessel(ausser) if ausser else None
    with sitzungs_sperre:
        d = json_lesen(SITZUNGEN, {})
        bleibt = {}
        for t, e in d.items():
            if not isinstance(e, dict):
                continue
            if t == schl:
                if version:
                    e["version"] = version
                bleibt[t] = e
            elif kid is not None and e.get("konto") != kid:
                bleibt[t] = e
        json_schreiben(SITZUNGEN, bleibt)
        return len(d) - len(bleibt)


def cookie_text(token, merken=False):
    teile = [f"{SITZUNG_COOKIE}={token}", "Path=/", "HttpOnly", "SameSite=Strict"]
    if TLS["an"]:
        teile.append("Secure")
    if merken:
        teile.append(f"Max-Age={SITZUNG_MAX_TAGE * 86400}")
    elif not token:
        teile.append("Max-Age=0")
    return "; ".join(teile)


def sperr_schluessel(ip):
    """Fehlversuche zählen je Gerät – bei IPv6 je /64-Netz: ein Gerät hat dort beliebig viele Adressen und
    könnte die Sperre sonst durch Adresswechsel umgehen."""
    try:
        a = ipaddress.ip_address(ip)
    except ValueError:
        return ip
    if a.version == 6 and not a.ipv4_mapped and not a.is_loopback:
        return str(ipaddress.ip_network(f"{a}/64", strict=False))
    return str(getattr(a, "ipv4_mapped", None) or a)


def login_wartezeit(ip):
    ip = sperr_schluessel(ip)
    with fehl_sperre:
        bis = fehlversuche.get(ip, (0, 0, 0))[1]
    return max(0, int(bis - time.time() + 0.999))


def login_fehlschlag(ip):
    roh_ip, ip = ip, sperr_schluessel(ip)
    jetzt = time.time()
    with fehl_sperre:
        for k in [k for k, v in fehlversuche.items() if jetzt - v[2] > FEHLVERSUCHE_VERGESSEN_STD * 3600]:
            del fehlversuche[k]              # Alte Einträge weg – die Liste wächst nicht endlos
        n = fehlversuche.get(ip, (0, 0, 0))[0] + 1
        bis = jetzt + min(900, 30 * 2 ** (n - LOGIN_FREI_VERSUCHE)) if n >= LOGIN_FREI_VERSUCHE else 0
        fehlversuche[ip] = (n, bis, jetzt)
    melde(f"Anmeldung fehlgeschlagen von {roh_ip} ({n}. Fehlversuch)")   # eingegebene Daten nie ins Protokoll
    if n == 10:
        benachrichtigen_allgemein(T("zugang.angriff.titel"), T("zugang.angriff.text", ip=roh_ip, n=n), "anmeldung")


def login_erfolg(ip, k=None):
    """Richtig angemeldet: Fehlversuche dieses Geräts vergessen – aber nur bei einem Admin-Konto (oder der
    Erstanmeldung). Sonst könnte ein Wächter zwischen je 4 geratenen Admin-Passwörtern kurz sich selbst
    anmelden und so die Sperre endlos umgehen. Fehlversuche verfallen ohnehin nach 24 Std. Ruhe."""
    if k is not None and k.get("rolle") != "admin":
        return
    ip = sperr_schluessel(ip)
    with fehl_sperre:
        fehlversuche.pop(ip, None)


def login_bestaetigen(ip, passwort):
    """Heikle Änderungen (WLAN, Kamera löschen und einbinden) nur mit dem aktuellen Planty-Passwort –
    auch wer an einem offen gelassenen, angemeldeten Gerät sitzt, kann sie so nicht machen.
    Falsche Eingaben zählen als Fehlversuch (gleiche Sperre wie bei der Anmeldung)."""
    with pruef_sperre:
        if login_wartezeit(ip):
            raise ValueError(T("zugang.gesperrt", s=login_wartezeit(ip)))
        k = _konto.get()
        if not k or not passwort or not passwort_pruefen(passwort, k["hash"]):
            login_fehlschlag(ip)
            raise ValueError(T("zugang.aktuell_falsch"))


TLS_VERSION = 2          # 2: Apple-tauglich (≤ 825 Tage, serverAuth, kein CA) – ältere werden beim Start ersetzt
TLS_TAGE = 825           # Apple (iPhone/iPad/Mac) lehnt länger gültige Server-Zertifikate ganz ab
TLS_ERNEUERN_TAGE = 30   # so lange vor Ablauf erzeugt Planty selbst ein neues (ohne Neustart)


def tls_erzeugen(zert, schl):
    """Selbst ausgestelltes Server-Zertifikat (openssl oder das Python-Paket cryptography). False, wenn beides fehlt.
    Nach den Regeln von Apple – sonst verweigert Safari auf iPhone/iPad die Verbindung ohne „Trotzdem öffnen“:
    höchstens 825 Tage gültig, Verwendungszweck „Server“, kein Zertifizierungsstellen-Zertifikat."""
    name = socket.gethostname()
    ips = ["127.0.0.1"] + [a.split("://")[1].rsplit(":", 1)[0] for a in netz_adressen()[1:]]
    openssl = shutil.which("openssl")
    if openssl:
        with tempfile.TemporaryDirectory() as d:
            konf = Path(d) / "planty.cnf"
            konf.write_text(
                "[req]\ndistinguished_name = dn\nx509_extensions = ext\nprompt = no\n"
                f"[dn]\nCN = {name}\nO = Planty healthcare\n"
                "[ext]\nbasicConstraints = critical, CA:FALSE\nkeyUsage = critical, digitalSignature\n"
                "extendedKeyUsage = serverAuth\nsubjectKeyIdentifier = hash\n"
                f"subjectAltName = DNS:localhost, DNS:{name}, DNS:{name}.local, "
                + ", ".join(f"IP:{ip}" for ip in ips) + "\n", encoding="utf-8")
            subprocess.run([openssl, "req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:prime256v1",
                            "-nodes", "-keyout", str(schl), "-out", str(zert), "-days", str(TLS_TAGE),
                            "-config", str(konf)], check=True, capture_output=True, timeout=60, **OHNE_FENSTER)
        return True
    try:
        from cryptography import x509
        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.hazmat.primitives.asymmetric import ec
        from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID
    except ImportError:
        return False
    schluessel = ec.generate_private_key(ec.SECP256R1())
    n = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, name),
                   x509.NameAttribute(NameOID.ORGANIZATION_NAME, "Planty healthcare")])
    jetzt = datetime.now(timezone.utc)
    z = (x509.CertificateBuilder().subject_name(n).issuer_name(n).public_key(schluessel.public_key())
         .serial_number(x509.random_serial_number()).not_valid_before(jetzt - timedelta(days=1))
         .not_valid_after(jetzt + timedelta(days=TLS_TAGE - 1))
         .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
         .add_extension(x509.KeyUsage(digital_signature=True, content_commitment=False, key_encipherment=False,
                                      data_encipherment=False, key_agreement=False, key_cert_sign=False,
                                      crl_sign=False, encipher_only=False, decipher_only=False), critical=True)
         .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
         .add_extension(x509.SubjectKeyIdentifier.from_public_key(schluessel.public_key()), critical=False)
         .add_extension(x509.SubjectAlternativeName(
             [x509.DNSName("localhost"), x509.DNSName(name), x509.DNSName(name + ".local")]
             + [x509.IPAddress(ipaddress.ip_address(ip)) for ip in ips]), critical=False)
         .sign(schluessel, hashes.SHA256()))
    schl.write_bytes(schluessel.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                              serialization.NoEncryption()))
    zert.write_bytes(z.public_bytes(serialization.Encoding.PEM))
    return True


def tls_dateien():
    """Zertifikat und Schlüssel der Weboberfläche. Erzeugt sie neu, wenn sie fehlen, nach alter Art erzeugt sind
    (vor Apple-Regeln) oder bald ablaufen. None, wenn kein Zertifikat erzeugt werden kann (dann ohne HTTPS)."""
    zert, schl, info = TLS_ORDNER / "zertifikat.pem", TLS_ORDNER / "schluessel.pem", TLS_ORDNER / "info.json"
    stand = json_lesen(info, {}) if info.exists() else {}
    try:
        bis = datetime.fromisoformat(stand.get("bis", ""))
    except ValueError:
        bis = None
    if (zert.exists() and schl.exists() and stand.get("version") == TLS_VERSION and bis
            and bis - datetime.now() > timedelta(days=TLS_ERNEUERN_TAGE)):
        return zert, schl
    TLS_ORDNER.mkdir(parents=True, exist_ok=True)
    neu_z, neu_s = TLS_ORDNER / ".zertifikat.neu.pem", TLS_ORDNER / ".schluessel.neu.pem"
    if not tls_erzeugen(neu_z, neu_s):
        return (zert, schl) if zert.exists() and schl.exists() else None
    try:
        neu_s.chmod(0o600)
    except OSError:
        pass
    ersetzen(neu_s, schl)
    ersetzen(neu_z, zert)
    jetzt = datetime.now().replace(microsecond=0)
    json_schreiben(info, {"version": TLS_VERSION, "erstellt": jetzt.isoformat(),
                          "bis": (jetzt + timedelta(days=TLS_TAGE - 1)).isoformat()})
    melde(f"Zertifikat für HTTPS erzeugt (daten/tls/, gültig {TLS_TAGE} Tage) – Browser fragen beim nächsten "
          f"Aufruf einmal neu nach")
    return zert, schl


def tls_kontext_laden(srv, dateien):
    kontext = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    kontext.minimum_version = ssl.TLSVersion.TLSv1_2
    # TLS 1.2 nur mit Forward Secrecy und AEAD (kein CBC/SHA-1) – können alle Browser der letzten 10 Jahre
    kontext.set_ciphers("ECDHE+AESGCM:ECDHE+CHACHA20")
    kontext.load_cert_chain(*map(str, dateien))
    srv.tls_kontext = kontext                       # gilt ab der nächsten Verbindung
    TLS["an"] = True
    TLS["fingerabdruck"] = hashlib.sha256(ssl.PEM_cert_to_DER_cert(dateien[0].read_text())).hexdigest()


def tls_starten(srv):
    """HTTPS einschalten, falls ein Zertifikat da ist bzw. erzeugt werden kann; danach täglich prüfen, ob es bald
    abläuft (dann neues Zertifikat, ohne Neustart)."""
    try:
        dateien = tls_dateien()
        if not dateien:
            melde("WARNUNG: Kein openssl und kein Python-Paket „cryptography“ – Weboberfläche läuft UNVERSCHLÜSSELT")
            return
        tls_kontext_laden(srv, dateien)
    except Exception as e:
        melde(f"WARNUNG: HTTPS konnte nicht eingeschaltet werden ({e}) – Weboberfläche läuft UNVERSCHLÜSSELT")
        return

    def waechter():
        while True:
            time.sleep(86400)
            try:
                alt = TLS["fingerabdruck"]
                dateien = tls_dateien()
                if dateien:
                    tls_kontext_laden(srv, dateien)
                    if TLS["fingerabdruck"] != alt:
                        melde("HTTPS-Zertifikat erneuert")
            except Exception as e:
                melde(f"WARNUNG: HTTPS-Zertifikat nicht erneuert ({e})")
    threading.Thread(target=waechter, daemon=True, name="tls").start()


def http_umleiten(sock):
    """Jemand ruft http://… auf: freundlich auf https://… umleiten (gleicher Port)."""
    try:
        zeilen = sock.recv(8192).decode("latin-1", "replace").split("\r\n")
        teile = zeilen[0].split(" ")
        pfad = teile[1] if len(teile) > 1 and re.fullmatch(r"/[!-~]*", teile[1]) else "/"
        host = next((z.split(":", 1)[1].strip() for z in zeilen[1:] if z.lower().startswith("host:")), "localhost")
        if not re.fullmatch(r"[A-Za-z0-9.\-:\[\]]{1,255}", host):
            host = "localhost"
        sock.sendall(f"HTTP/1.1 302 Found\r\nLocation: https://{host}{pfad}\r\nContent-Length: 0\r\n"
                     f"Connection: close\r\n\r\n".encode("latin-1"))
    except OSError:
        pass


def sicheres_ziel(ziel):
    """Nur Pfade auf Planty selbst (kein „//andere-seite“) – nach dem Login dorthin zurück."""
    return ziel if re.fullmatch(r"/(?![/\\])[!-~]*", ziel or "") else "/"


class PlantyServer(ThreadingHTTPServer):
    """Webserver mit HTTPS. Die Verschlüsselung wird erst im Thread der Anfrage aufgebaut (ein langsamer
    oder abgebrochener Browser hält so niemanden auf); unverschlüsselte Anfragen werden umgeleitet."""
    daemon_threads = True
    tls_kontext = None

    def __init__(self, adresse, handler):
        # „Zugriff im WLAN“: auf IPv4 UND IPv6 lauschen. Handys fragen nach <rechner>.local und bekommen oft nur
        # IPv6-Adressen – mit reinem IPv4 (0.0.0.0) liefe der Aufruf dann ins Leere.
        if adresse[0] in ("0.0.0.0", "::") and socket.has_dualstack_ipv6():
            self.address_family = socket.AF_INET6
            adresse = ("::", adresse[1])
        super().__init__(adresse, handler)
    # Unter Windows heißt SO_REUSEADDR „Port teilen“: ein zweites Programm könnte sich still danebensetzen
    allow_reuse_address = os.name != "nt"

    def handle_error(self, request, client_address):
        # abgebrochene Verbindungen (Browser schließt, Handy verliert WLAN, Zertifikatswarnung) sind normal
        fehler = sys.exc_info()[1]
        if isinstance(fehler, (ConnectionError, ssl.SSLError, TimeoutError)):
            return
        super().handle_error(request, client_address)

    def server_bind(self):
        if self.address_family == socket.AF_INET6:
            self.socket.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 0)     # IPv4 kommt als ::ffff:… mit
        if os.name == "nt" and hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()

    # Ein Gerät im WLAN darf nicht mit Tausenden offener Verbindungen Speicher und Threads aufbrauchen
    # (wichtig auf dem Raspberry Pi). Browser brauchen höchstens ~6–10 gleichzeitig.
    MAX_VERBINDUNGEN_JE_GERAET = 48
    MAX_VERBINDUNGEN_GESAMT = 300          # auch viele Geräte (oder viele IPv4-Adressen) zusammen nicht mehr
    _verbindungen = {}
    _verbindungen_sperre = threading.Lock()

    def process_request(self, request, client_address):
        schluessel = sperr_schluessel(client_address[0])
        with self._verbindungen_sperre:
            n = self._verbindungen.get(schluessel, 0)
            if (n >= self.MAX_VERBINDUNGEN_JE_GERAET
                    or sum(self._verbindungen.values()) >= self.MAX_VERBINDUNGEN_GESAMT):
                self.shutdown_request(request)
                return
            self._verbindungen[schluessel] = n + 1
        try:
            super().process_request(request, client_address)
        except Exception:
            self._verbindung_weg(schluessel)
            raise

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self._verbindung_weg(sperr_schluessel(client_address[0]))

    def _verbindung_weg(self, schluessel):
        with self._verbindungen_sperre:
            n = self._verbindungen.get(schluessel, 1) - 1
            if n > 0:
                self._verbindungen[schluessel] = n
            else:
                self._verbindungen.pop(schluessel, None)

    def finish_request(self, request, client_address):
        if self.tls_kontext is None:
            return super().finish_request(request, client_address)
        request.settimeout(30)
        try:
            erstes = request.recv(1, socket.MSG_PEEK)
        except OSError:
            return
        if not erstes:
            return
        if erstes != b"\x16":                      # kein TLS-Handshake → war http://
            return http_umleiten(request)
        try:
            tls = self.tls_kontext.wrap_socket(request, server_side=True)
        except (ssl.SSLError, OSError):
            return                                 # z. B. Browser bricht wegen der Zertifikatswarnung ab
        try:
            self.RequestHandlerClass(tls, client_address, self)
        finally:
            try:
                tls.close()
            except OSError:
                pass


def seite_login(meldung="", weiter="/", benutzer="", code_meldung=""):
    e = html.escape
    meldung = f'<p class="minus"><b>{e(meldung)}</b></p>' if meldung else ""
    if not admin_da():
        bis = erst_fenster_bis()
        if bis > time.time():
            meldung = (f'<div style="border-left:4px solid #e69500;padding:6px 10px;background:var(--bg)">'
                       f'{T("zugang.erst_hinweis", min=max(1, int((bis - time.time()) // 60)))}</div>' + meldung)
        else:
            meldung = f'<p class="minus"><b>{T("zugang.erst_abgelaufen", min=ERST_FENSTER_MIN)}</b></p>' + meldung
    code_meldung = f'<p class="minus"><b>{e(code_meldung)}</b></p>' if code_meldung else ""
    return seite(T("seite.login"), f"""<div class="karte" style="max-width:420px;margin:30px auto">
<img class="login-logo hell" src="/marke/planty-logo-quer.svg" alt="Planty healthcare"><img class="login-logo dunkel" src="/marke/planty-logo-quer-hell.svg" alt="Planty healthcare">
<h2 style="margin-top:0">🔐 {T("zugang.login_titel")}{hilfe_knopf("login")}</h2>{meldung}
<form method="post" action="/login"><input type="hidden" name="weiter" value="{e(weiter)}">
<label>{T("zugang.benutzer")}</label><input type="text" name="benutzer" value="{e(benutzer)}" autocomplete="username" required autofocus>
<label>{T("zugang.passwort")}</label><input type="password" name="passwort" autocomplete="current-password" required>
<label><input type="checkbox" name="merken"> {T("zugang.merken", tage=SITZUNG_MAX_TAGE)}</label>
<p><button>{T("zugang.anmelden")}</button></p></form>
<details{" open" if code_meldung else ""} style="margin:14px 0 8px"><summary style="cursor:pointer">🔑 {T("konten.code_einloesen")}</summary>
{code_meldung}<form method="post" action="/einloesen"><label>{T("konten.code")}</label>
<input type="text" name="code" autocomplete="off" autocapitalize="characters" spellcheck="false" maxlength="40"
 placeholder="XXXX-XXXX-XXXX-XXXX" style="font-family:ui-monospace,monospace;letter-spacing:1px" required>
<p><button>{T("konten.code_knopf")}</button></p></form></details>
<p class="klein">{T("zugang.vergessen")}</p></div>""", oeffentlich=True)


def passwort_felder(neu=True):
    hinweis = T("zugang.passwort_neu_leer") if not neu else ""
    r = {"laenge": T("pw.laenge", min=PW_MIN, max=PW_MAX), "buchstabe": T("pw.buchstabe"), "zahl": T("pw.zahl"),
         "sonder": T("pw.sonderzeichen"), "name": T("pw.name")}
    # Vorab-Anzeige im Browser; verbindlich prüft Planty beim Speichern
    js = ("<script>function staerke(f){var p=f.passwort.value,n=(f.benutzer&&f.benutzer.value||'').trim().toLowerCase(),"
          f"w=[],r={json.dumps(r, ensure_ascii=False)};if(p){{if(p.length<{PW_MIN}||p.length>{PW_MAX})w.push(r.laenge);"
          "if(!/\\p{L}/u.test(p))w.push(r.buchstabe);if(!/\\p{Nd}/u.test(p))w.push(r.zahl);"
          "if(!/[^\\p{L}\\p{N}\\s]/u.test(p))w.push(r.sonder);if(n.length>=3&&p.toLowerCase().indexOf(n)>=0)w.push(r.name)}"
          "var s=document.getElementById('staerke');s.className='klein '+(w.length?'minus':'plus');"
          f"s.textContent=w.length?{json.dumps(T('pw.fehlt_noch'))}+' '+w.join(' · '):(p?{json.dumps(T('pw.ok'))}:'')}}</script>")
    return (f'<label>{T("zugang.passwort_neu")}</label><input type="password" name="passwort" autocomplete="new-password" '
            f'maxlength="{PW_MAX}" {"required " if neu else ""}oninput="staerke(this.form)" placeholder="{html.escape(hinweis)}">'
            f'<label>{T("zugang.passwort_wiederholen")}</label><input type="password" name="passwort2" '
            f'autocomplete="new-password" maxlength="{PW_MAX}" {"required " if neu else ""}>'
            f'<p class="klein" id="staerke"></p><p class="klein">{T("pw.regeln", min=PW_MIN, max=PW_MAX)}</p>' + js)


def seite_zugang_einrichten(meldung="", benutzer="", k=None, profil=""):
    """Zugangsdaten festlegen: erstes Admin-Konto (nach admin/admin, k=None), nach einem Einmal-Code oder
    wenn das Konto ein neues Passwort braucht (k = das Konto)."""
    e = html.escape
    meldung = f'<p class="minus"><b>{e(meldung)}</b></p>' if meldung else ""
    if k is None:
        titel, text = T("zugang.einrichten_titel"), T("zugang.einrichten_text")
        frist, knopf = T("zugang.einrichten_frist", min=EINRICHTUNG_MIN), T("zugang.einrichten_knopf")
    else:
        if k.get("pw_neu"):
            titel, text = T("konten.pflicht_titel"), T("konten.pflicht_text")
        else:
            titel, text = T("konten.willkommen_titel"), T("konten.willkommen_text", rolle=e(rolle_text(k.get("rolle"))))
        frist, knopf = T("konten.pflicht_frist", min=PFLICHT_MIN), T("konten.knopf_speichern")
        benutzer = benutzer or k.get("name", "")
    return seite(T("seite.zugang"), f"""<div class="karte" style="max-width:520px;margin:30px auto">
<img class="login-logo hell" src="/marke/planty-logo-quer.svg" alt="Planty healthcare"><img class="login-logo dunkel" src="/marke/planty-logo-quer-hell.svg" alt="Planty healthcare">
<h2 style="margin-top:0">🔐 {titel}{hilfe_knopf("zugang")}</h2>
<p>{text}</p><p class="klein">{frist}</p>{meldung}
<form method="post" action="/zugang-einrichten">
{f'<h3>{T("profil.waehlen")}</h3><p class="klein">{T("profil.waehlen_text")}</p>{profil_auswahl(profil)}' if k is None else ""}
<label>{T("zugang.benutzer")}</label><input type="text" name="benutzer" value="{e(benutzer)}" autocomplete="username" maxlength="60" required autofocus>
{passwort_felder()}
<p><button>{knopf}</button></p></form></div>""", oeffentlich=True)


def zugang_karte(meldung="", fehler=False):
    """Eigenes Konto: Benutzername/Passwort ändern, eigene andere Geräte abmelden, Stand der Verschlüsselung."""
    k = _konto.get() or {}
    e = html.escape
    if meldung:
        farbe = "var(--gefahr)" if fehler else "var(--plus)"
        meldung = (f'<p style="border-left:4px solid {farbe};padding:6px 10px;background:var(--bg)">'
                   f'<b>{e(meldung)}</b></p>')
    if TLS["an"]:
        tls = T("zugang.tls_an", fp=fingerabdruck_kurz(TLS["fingerabdruck"]))
    else:
        tls = f'<span class="minus">{T("zugang.tls_aus")}</span>'
    return f"""<div class="karte" id="zugang"><h3 style="margin-top:0">{T("zugang.titel")}{hilfe_knopf("zugang")}</h3>
{meldung}<p>{T("konten.ich", name=e(konto_name(k)), rolle=e(rolle_text(k.get("rolle"))))}<br>
<span class="klein">{T("zugang.eingerichtet", datum=e(datum_zeit_kurz(k.get("geaendert", ""))))}</span></p>
<p class="klein">🔒 {tls}</p>
<form method="post" action="/konto/zugang#zugang">
<label>{T("zugang.passwort_aktuell")}</label><input type="password" name="aktuell" autocomplete="current-password" required>
<label>{T("zugang.benutzer_neu")}</label><input type="text" name="benutzer" autocomplete="off" maxlength="60" placeholder="{e(T("zugang.benutzer_neu_leer"))}">
{passwort_felder(neu=False)}
<p><button>{T("knopf.speichern")}</button></p></form>
<form method="post" action="/konto/abmelden_alle" style="margin:0"
 onsubmit="return confirm({e(json.dumps(T("zugang.alle_abmelden_frage")))})"><button class="gefahr">{T("zugang.alle_abmelden")}</button></form>
<p class="klein">{T("zugang.hilfe", tage=SITZUNG_MAX_TAGE)}</p></div>"""


def konten_karte(meldung="", fehler=False, neu=None):
    """Nur Admins: Konten anlegen, Einmal-Codes, Rollen, löschen. neu = (Name, Code) direkt nach dem Erzeugen."""
    e = html.escape
    ich = (_konto.get() or {}).get("id")
    if meldung:
        farbe = "var(--gefahr)" if fehler else "var(--plus)"
        meldung = (f'<p style="border-left:4px solid {farbe};padding:6px 10px;background:var(--bg)">'
                   f'<b>{e(meldung)}</b></p>')
    code_box = ""
    if neu:
        bis = datetime.fromtimestamp(time.time() + CODE_GUELTIG_STD * 3600).strftime("%d.%m. %H:%M")
        code_box = (f'<div style="border:2px solid var(--plus);border-radius:10px;padding:10px 14px;margin:10px 0;'
                    f'background:var(--bg)"><b>{T("konten.code_fuer", name=e(neu[0]))}</b>'
                    f'<p style="font:700 26px/1.3 ui-monospace,monospace;letter-spacing:2px;margin:6px 0;user-select:all">'
                    f'{e(neu[1])}</p><p class="klein" style="margin:0">{T("konten.code_hinweis", bis=bis, std=CODE_GUELTIG_STD)}</p></div>')
    zeilen = ""
    tg = lade_telegram()
    bot = tg["bot_name"] if tg["token"] else ""
    for k in lade_konten():
        status = []
        ein = k.get("einladung") if isinstance(k.get("einladung"), dict) else None
        if eingerichtet(k):
            status.append(T("konten.status_pw_neu") if k.get("pw_neu")
                          else T("konten.status_aktiv", datum=e(datum_zeit_kurz(k.get("geaendert", "")))))
        elif k.get("eingeloest") and not ein:
            status.append(T("konten.status_eingeloest"))
        if ein:
            status.append(T("konten.status_code", bis=datetime.fromtimestamp(ein.get("bis", 0)).strftime("%d.%m. %H:%M"))
                          if ein.get("bis", 0) > time.time() else T("konten.status_abgelaufen"))
        name = e(konto_name(k)) + (f' <span class="klein">({e(k["bezeichnung"])})</span>'
                                    if k["name"] and k["bezeichnung"] and k["bezeichnung"] != k["name"] else "")
        if k["id"] == ich:
            aktion = f'<span class="klein">{T("konten.du")}</span>'
        else:
            wechsel = T("konten.zu_admin") if k.get("rolle") == "waechter" else T("konten.zu_waechter")
            aktion = (f'<details><summary style="cursor:pointer">{T("konten.aendern")}</summary>'
                      f'<form method="post" action="/konto/aendern#konten" style="text-align:left">'
                      f'<input type="hidden" name="id" value="{e(k["id"])}">'
                      f'<label>{T("zugang.passwort_aktuell")}</label>'
                      f'<input type="password" name="aktuell" autocomplete="current-password" required>'
                      f'<p style="display:flex;gap:6px;flex-wrap:wrap"><button name="aktion" value="code">🔑 {T("konten.neuer_code")}</button>'
                      f'<button name="aktion" value="rolle">{wechsel}</button>'
                      f'<button name="aktion" value="loeschen" class="gefahr" '
                      f'onclick="return confirm({e(json.dumps(T("konten.loeschen_frage")))})">🗑 {T("konten.loeschen")}</button></p>'
                      f'</form></details>')
        zeilen += (f'<tr><td>{"🛡" if k.get("rolle") == "admin" else "👁"} {name}</td><td style="text-align:left">'
                   f'{e(rolle_text(k.get("rolle")))}</td><td style="text-align:left">{" · ".join(status)}</td>'
                   f'<td style="text-align:left">{telegram_konto_html(k, bot) if bot else "–"}</td>'
                   f'<td style="text-align:left">{aktion}</td></tr>')
    return f"""<div class="karte" id="konten"><h3 style="margin-top:0">{T("konten.titel")}{hilfe_knopf("konten")}</h3>
<p>{T("konten.text")}</p>{meldung}{code_box}
<div style="overflow-x:auto"><table><tr><th>{T("konten.name")}</th><th style="text-align:left">{T("konten.rolle")}</th>
<th style="text-align:left">{T("konten.status")}</th><th style="text-align:left">{T("telegram.spalte")}</th><th></th></tr>{zeilen}</table></div>
{"" if bot else f'<p class="klein">{T("telegram.spalte_kein_bot")}</p>'}{TELEGRAM_JS}
<h4>{T("konten.neu_titel")}</h4>
<p class="klein">{T("profil.grenzen_" + lade_profil(), profil=profil_text(lade_profil()))}</p>
<form method="post" action="/konto/neu#konten">
<label>{T("konten.bezeichnung")}</label><input type="text" name="bezeichnung" maxlength="60" required>
<label>{T("konten.rolle")}</label><select name="rolle"><option value="waechter">{T("konten.rolle_waechter")}</option>
{"" if PROFILE[lade_profil()]["admin"] <= 1 else f'<option value="admin">{T("konten.rolle_admin")}</option>'}</select>
<label>{T("zugang.passwort_aktuell")}</label><input type="password" name="aktuell" autocomplete="current-password" required>
<p><button>➕ {T("konten.neu_knopf")}</button></p></form></div>"""


def seite_konto(zugang=("", False), konten=("", False), neu=None, telegram=("", False)):
    einzeln = lade_profil() == "einzel" and len(lade_konten()) <= 1
    verwaltung = ("" if not ist_admin() else
                  f'<div class="karte"><p>{T("profil.einzel_konten", profil=profil_text("einzel"))}</p>'
                  f'{f"<p><b>{html.escape(konten[0])}</b></p>" if konten[0] else ""}</div>' if einzeln
                  else konten_karte(*konten, neu=neu))
    inhalt = zugang_karte(*zugang) + telegram_eigen_karte(*telegram) + verwaltung
    return seite(T("seite.konto"), inhalt, aktiv="konto")


def konto_verweis():
    """Karte in den Einstellungen: Zugang und Konten stehen auf der eigenen Seite /konto."""
    return (f'<div class="karte" id="zugang"><h3 style="margin-top:0">{T("zugang.titel")}{hilfe_knopf("konten")}</h3>'
            f'<p>{T("konten.verweis_text")}</p><p><a href="/konto"><button type="button">👤 {T("konten.zur_seite")}'
            f'</button></a></p></div>')


WAECHTER_SEITEN = {"/", "/foto", "/substrat", "/overlay", "/live.jpg", "/freifoto", "/tagebuch", "/tagebuch.jpg", "/grows", "/klima"}


def waechter_darf(pfad, roh_pfad):
    """Was ein Wächter abrufen darf: Bilder und Infos – keine Einstellungen, Einrichtung, Downloads."""
    if pfad is None:
        return roh_pfad == "/" or roh_pfad.startswith(("/hintergrund/", "/logo/"))
    return pfad in WAECHTER_SEITEN


def nur_ansehen(inhalt):
    """Für Wächter: Formulare zum Ändern und Links zu Verwaltungsseiten ausblenden (Planty lehnt sie ohnehin ab)."""
    inhalt = re.sub(r'<form\b[^>]*method="post".*?</form>', "", inhalt, flags=re.S | re.I)
    return re.sub(r'<a\b[^>]*href="[^"]*(?:/einstellungen|/einrichten|/umhaengen|/ausrichten|/usb|/fehlerbericht|/update|/aenderungen|\.zip|\.csv|'
                  r'bearbeiten=|#formular)[^"]*"[^>]*>.*?</a>', "", inhalt, flags=re.S)


def zugang_cli():
    """planty.py --zugang-zuruecksetzen: am Rechner, wenn ein Admin sein Passwort vergessen hat."""
    import getpass
    konten_umstellen()
    print("Zugang von Planty healthcare zurücksetzen (alle Geräte werden abgemeldet).")
    print("Benutzernamen eingeben = neues Passwort für dieses Konto (gibt es ihn nicht: neues Admin-Konto).")
    print(f"Enter = alle Admin-Konten entfernen, danach Erstanmeldung admin/admin im Browser (innerhalb von")
    print(f"        {ERST_FENSTER_MIN} Minuten eigene Daten festlegen). Wächter-Konten bleiben.")
    benutzer = input("Benutzername (leer = admin/admin): ").strip()
    if not benutzer:
        zugang_zuruecksetzen()
        print(f"Zurückgesetzt. Im Browser mit admin / admin anmelden – innerhalb von {ERST_FENSTER_MIN} Minuten.")
        return
    print(T("pw.regeln", min=PW_MIN, max=PW_MAX))
    pw = getpass.getpass("Passwort: ")
    pw2 = getpass.getpass("Passwort wiederholen: ")
    vorhanden = next((k for k in lade_konten() if k["name"].casefold() == benutzer.casefold()), None)
    try:
        benutzer = zugangsdaten_pruefen(benutzer, pw, pw2, kid=vorhanden["id"] if vorhanden else None)
    except ValueError as e:
        sys.exit(str(e))
    if vorhanden:
        konto_zugang_setzen(vorhanden["id"], benutzer, pw)
        print(f"Neues Passwort gespeichert ({rolle_text(vorhanden.get('rolle'))}).")
    else:
        try:
            kid, _ = konto_anlegen("admin", benutzer)
        except ValueError as e:
            sys.exit(f"{e} – vorhandenen Benutzernamen eingeben oder Enter (admin/admin).")
        konto_zugang_setzen(kid, benutzer, pw)
        print("Neues Admin-Konto angelegt.")
    json_schreiben(SITZUNGEN, {})
    print("Anmelden im Browser mit den neuen Daten.")


# ---------------------------------------------------------------- Werksreset
def am_geraet(ip):
    """Kommt die Anfrage vom Rechner, auf dem Planty läuft? (localhost oder eine eigene Adresse dieses Rechners)"""
    try:
        a = ipaddress.ip_address(ip)
    except ValueError:
        return False
    if getattr(a, "ipv4_mapped", None):
        a = a.ipv4_mapped
    if a.is_loopback:
        return True
    try:                                    # nur eigene Adressen lassen sich binden
        with socket.socket(socket.AF_INET6 if a.version == 6 else socket.AF_INET, socket.SOCK_DGRAM) as so:
            so.bind((str(a), 0))
        return True
    except OSError:
        return False


def tagesfoto_ordner_alle():
    ordner = []
    for e in lade_gesamt().get("kameras", []):
        o = Path(os.path.expanduser(e.get("archiv_ordner") or str(standard_archiv(e.get("name", e["id"])))))
        if o not in ordner:
            ordner.append(o)
    return ordner


def werksreset_ausfuehren(tagesfotos):
    """Löscht alle Daten von Planty: Einstellungen, Zugang, Sitzungen, Schlüssel, Messungen, Fotos, Grows,
    Protokolle, Zertifikate – auf Wunsch auch die Tagesfotos (nur Planty-eigene Dateien). Gibt eine Zusammenfassung."""
    geloescht_tage = 0
    ordner = tagesfoto_ordner_alle() if tagesfotos else []
    alt = web_config()
    # bleibt: Erreichbarkeit im Netz und Sprache – sonst wäre z. B. ein Raspberry Pi ohne Bildschirm danach
    # nicht mehr erreichbar. Keine persönlichen Daten.
    bleibt = {k: alt[k] for k in ("web_adresse", "web_port", "sprache") if k in alt}
    with config_sperre:
        for datei in (GEHEIM_SCHLUESSEL, CONFIG):        # Schlüssel und Konfiguration erst überschreiben
            try:
                n = datei.stat().st_size
                with open(datei, "r+b") as f:
                    f.write(secrets.token_bytes(max(n, 64)))
                    f.flush()
                    os.fsync(f.fileno())
            except OSError:
                pass
        if DATEN.exists():
            shutil.rmtree(DATEN, ignore_errors=True)
        CONFIG.unlink(missing_ok=True)
        json_schreiben(CONFIG, dict(bleibt, kameras=[]), geheim=True)
        for o in ordner:
            if o.is_dir():
                for f in list(o.glob(TAGESFOTO_MUSTER)) + list(o.glob(".????-??-??.tmp")):
                    f.unlink(missing_ok=True)
                    geloescht_tage += 1
                for leer in (o, o.parent):
                    try:
                        leer.rmdir()                    # nur, wenn nichts anderes drin ist
                    except OSError:
                        break
    return geloescht_tage


def werksreset_karte(ip, meldung=""):
    e = html.escape
    meldung = f'<p class="minus"><b>{e(meldung)}</b></p>' if meldung else ""
    kopf = (f'<div class="karte" id="werksreset" style="border:2px solid var(--gefahr)">'
            f'<h3 style="margin-top:0">🧨 {T("reset.titel")}{hilfe_knopf("werksreset")}</h3>{meldung}<p>{T("reset.text")}</p>')
    if not am_geraet(ip):
        return kopf + f'<p class="klein">🔒 {T("reset.nur_am_geraet", port=web_config()["web_port"])}</p></div>'
    ordner = "".join(f"<li><code>{e(str(o))}</code></li>" for o in tagesfoto_ordner_alle())
    return kopf + f"""<form method="post" action="/werksreset" autocomplete="off"
 onsubmit="return confirm({e(json.dumps(T("reset.frage")))})">
<label><input type="checkbox" name="tagesfotos"> {T("reset.tagesfotos")}</label><ul class="klein">{ordner}</ul>
<label>{T("zugang.benutzer")}</label><input type="text" name="benutzer" autocomplete="off" required>
<label>{T("zugang.passwort")}</label><input type="password" name="passwort" autocomplete="current-password" required>
<label style="margin-top:10px"><input type="checkbox" name="verstanden" required> <b>{T("reset.verstanden")}</b></label>
<p><button class="gefahr">🧨 {T("reset.knopf")}</button></p></form></div>"""


def werksreset_cli():
    """planty.py --werksreset: am Rechner selbst (z. B. Raspberry Pi ohne Bildschirm, per SSH)."""
    if laeuft_schon(web_config()):
        sys.exit("Planty läuft gerade. Erst beenden (Linux: systemctl --user stop planty-healthcare, "
                 "Windows: Startmenü → Planty beenden), dann noch einmal.")
    print("WERKSRESET: Alle Daten von Planty werden gelöscht – Einstellungen, Zugang, Messungen, Fotos, Grows,")
    print("Protokolle, Schlüssel. Kameras müssen danach neu per USB eingebunden werden. Das lässt sich nicht rückgängig machen.")
    ordner = tagesfoto_ordner_alle()
    if ordner:
        print("Tagesfotos liegen in: " + ", ".join(str(o) for o in ordner))
    mit = input("Tagesfotos auch löschen? (j/N): ").strip().lower() in ("j", "ja", "y", "yes")
    if input("Zum Bestätigen ALLES LÖSCHEN eintippen: ").strip() != "ALLES LÖSCHEN":
        sys.exit("Abgebrochen – nichts gelöscht.")
    n = werksreset_ausfuehren(mit)
    print(f"Erledigt{f' ({n} Tagesfotos gelöscht)' if mit else ''}. Beim nächsten Start: Erstanmeldung mit admin / admin.")


# ---------------------------------------------------------------- Kamera per USB einbinden (flashen)
# Planty spielt die fertige PlantyCam-Firmware (firmware/bin/) über USB auf und erzeugt dabei für jede Kamera
# neue Geheimnisse: Schlüssel + Zertifikat (der Schlüssel existiert danach nur in der Kamera), ein zufälliges
# Kamera-Passwort (die Kamera bekommt nur seinen Hash) und schreibt sie zusammen mit Name und WLAN in die
# Partition „planty“. Nichts passiert automatisch: Geräte werden nur angezeigt; gelöscht und bespielt wird
# erst nach „Prüfen“, Bestätigung und Klick – und nur das geprüfte Gerät (gleiche MAC).
FIRMWARE_ORDNER = Path(os.environ.get("PLANTY_FIRMWARE_ORDNER")       # Umgebungsvariable nur für Tests
                       or Path(__file__).resolve().parent / "firmware" / "bin" / "esp32s3-cam")
USB_HERSTELLER = {"303a": "Espressif", "10c4": "Silicon Labs CP210x", "1a86": "WCH CH340/CH9102", "0403": "FTDI"}
FLASH = {"laeuft": False, "schritt": "", "prozent": 0, "log": [], "ergebnis": None, "fehler": "", "geprueft": None}
flash_sperre = threading.Lock()
ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")


def firmware_info():
    return json_lesen(FIRMWARE_ORDNER / "firmware.json", {})


def esptool_befehl():
    """esptool: als Python-Modul, als Programm (apt install esptool) oder aus der Arduino-Installation."""
    try:
        import esptool  # noqa: F401
        return [sys.executable, "-m", "esptool"]
    except ImportError:
        pass
    for name in ("esptool", "esptool.py"):
        if shutil.which(name):
            return [shutil.which(name)]
    arduino = sorted(Path.home().glob(".arduino15/packages/esp32/tools/esptool_py/*/esptool"))
    return [str(arduino[-1])] if arduino else None


def usb_geraete():
    """Angesteckte serielle USB-Geräte (nur anzeigen – es wird nichts darauf geschrieben)."""
    erg = []
    sysfs = Path("/sys/class/tty")
    if sysfs.is_dir():
        for tty in sorted(list(sysfs.glob("ttyACM*")) + list(sysfs.glob("ttyUSB*"))):
            try:
                d = (tty / "device").resolve()
            except OSError:
                continue
            while d != d.parent and not (d / "idVendor").exists():
                d = d.parent
            lies = lambda n: (d / n).read_text(errors="replace").strip() if (d / n).exists() else ""
            port = f"/dev/{tty.name}"
            erg.append({"port": port, "vid": lies("idVendor"), "pid": lies("idProduct"), "produkt": lies("product"),
                        "hersteller": lies("manufacturer"), "seriennr": lies("serial"),
                        "zugriff": os.access(port, os.R_OK | os.W_OK)})
    else:
        try:
            from serial.tools import list_ports
            for x in list_ports.comports():
                erg.append({"port": x.device, "vid": f"{x.vid:04x}" if x.vid else "", "pid": f"{x.pid:04x}" if x.pid else "",
                            "produkt": x.product or x.description or "", "hersteller": x.manufacturer or "",
                            "seriennr": x.serial_number or "", "zugriff": True})
        except ImportError:
            pass
    for g in erg:
        g["art"] = USB_HERSTELLER.get(g["vid"], "")
    return [g for g in erg if g["art"]]          # nur Geräte, die eine ESP32-Kamera sein können


def esptool_lauf(argumente, timeout=600, fortschritt=None):
    """Startet esptool, sammelt die Ausgabe (ohne Farbcodes) und meldet Prozentangaben."""
    befehl = esptool_befehl()
    if not befehl:
        raise RuntimeError(T("usb.kein_esptool"))
    proc = subprocess.Popen(befehl + argumente, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, **OHNE_FENSTER)
    ausgabe, zeile = [], b""
    ende = time.time() + timeout
    while True:
        b = proc.stdout.read1(256) if hasattr(proc.stdout, "read1") else proc.stdout.read(1)
        if not b:
            break
        zeile += b
        while re.search(rb"[\r\n]", zeile):
            teil, zeile = re.split(rb"[\r\n]", zeile, maxsplit=1)
            text = ANSI.sub("", teil.decode(errors="replace")).strip()
            if text:
                ausgabe.append(text)
                m = re.search(r"(\d+(?:\.\d+)?) ?%", text)
                if fortschritt:
                    fortschritt(text, float(m.group(1)) if m else None)
        if time.time() > ende:
            proc.kill()
            raise RuntimeError(T("usb.zeitueberschreitung"))
    rest = ANSI.sub("", zeile.decode(errors="replace")).strip()
    if rest:
        ausgabe.append(rest)
    if proc.wait() != 0:
        letzte = [z for z in ausgabe if "rror" in z or "ailed" in z] or ausgabe[-3:]
        raise RuntimeError(T("usb.esptool_fehler", text=" / ".join(letzte[-3:])))
    return ausgabe


def usb_pruefen(port):
    """Liest Chip, Speicher und MAC aus (schreibt nichts). Startet die Kamera danach neu."""
    if port not in {g["port"] for g in usb_geraete()}:
        raise ValueError(T("usb.unbekannt"))
    text = "\n".join(esptool_lauf(["--port", port, "--chip", "auto", "--before", "default_reset",
                                   "--after", "hard_reset", "flash_id"], timeout=90))
    chip = re.search(r"(?:Chip is|Chip type:)\s*(ESP32[-\w]*)", text)
    flash = re.search(r"Detected flash size:\s*(\w+)", text)
    mac = re.search(r"MAC:\s*([0-9a-fA-F:]{17})", text)
    psram = re.search(r"PSRAM (\d+MB)", text)
    info = {"port": port, "chip": chip.group(1) if chip else "?", "flash": flash.group(1) if flash else "?",
            "mac": mac.group(1).lower() if mac else "", "psram": psram.group(1) if psram else "",
            "zeit": time.time()}
    fw = firmware_info()
    info["passt"] = (info["chip"].upper() == "ESP32-S3" and info["flash"] == fw.get("flash_groesse", "16MB")
                     and bool(info["mac"]))
    with flash_sperre:
        FLASH["geprueft"] = info
    melde(f"USB-Gerät geprüft: {info['chip']}, {info['flash']} Flash, MAC {info['mac']} an {port}")
    return info


def zertifikat_neu(name):
    """Neuer EC-Schlüssel (P-256) und selbst ausgestelltes Zertifikat für name.local – nur im Speicher."""
    openssl = shutil.which("openssl")
    if openssl:
        with tempfile.TemporaryDirectory(prefix="planty-") as d:
            schl, zert = Path(d) / "s.pem", Path(d) / "z.pem"
            subprocess.run([openssl, "req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:prime256v1",
                            "-nodes", "-keyout", str(schl), "-out", str(zert), "-days", "9125",
                            "-subj", f"/CN={name}.local/O=Planty healthcare",
                            "-addext", f"subjectAltName=DNS:{name}.local,DNS:{name}"],
                           check=True, capture_output=True, timeout=60, **OHNE_FENSTER)
            return schl.read_bytes(), zert.read_bytes()
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID
    k = ec.generate_private_key(ec.SECP256R1())
    n = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, f"{name}.local")])
    jetzt = datetime.now(timezone.utc)
    z = (x509.CertificateBuilder().subject_name(n).issuer_name(n).public_key(k.public_key())
         .serial_number(x509.random_serial_number()).not_valid_before(jetzt - timedelta(days=1))
         .not_valid_after(jetzt + timedelta(days=9125))
         .add_extension(x509.SubjectAlternativeName([x509.DNSName(f"{name}.local"), x509.DNSName(name)]), False)
         .sign(k, hashes.SHA256()))
    return (k.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                            serialization.NoEncryption()), z.public_bytes(serialization.Encoding.PEM))


def konfig_blob(name, ssid, wlan_pw, zert, schl, pw_hash, leds_aus):
    """Inhalt der Partition „planty“ (Aufbau siehe firmware/PlantyCam/konfig.cpp)."""
    eintraege = [(1, name.encode()), (2, ssid.encode()), (3, wlan_pw.encode()), (4, zert), (5, schl),
                 (6, pw_hash), (7, bytes([1 if leds_aus else 0]))]
    nutz = b"".join(struct.pack("<BH", t, len(d)) + d for t, d in eintraege)
    kopf = b"PLNT" + struct.pack("<HI", 1, len(nutz))
    return kopf + nutz + struct.pack("<I", zlib.crc32(kopf + nutz) & 0xFFFFFFFF)


def kamera_status_direkt(url, passwort, fingerabdruck, timeout=8):
    """/status einer frisch eingebundenen Kamera – mit Passwort und dem bekannten Fingerabdruck."""
    u = urllib.parse.urlsplit(url)
    v = http.client.HTTPSConnection(u.hostname, u.port or 443, timeout=timeout, context=kamera_tls())
    try:
        v.connect()
        if not hmac.compare_digest(hashlib.sha256(v.sock.getpeercert(binary_form=True)).hexdigest(), fingerabdruck):
            raise KameraFehler(T("kamera.zertifikat_fremd"))
        v.request("GET", "/status", headers={"Authorization": "Bearer " + passwort})
        a = v.getresponse()
        daten = a.read()
        if a.status != 200:
            raise KameraHttpFehler(f"HTTP {a.status}")
        return json.loads(daten)
    finally:
        v.close()


def freier_kameraname(ausser_id=None):
    belegt = set()
    for e in lade_gesamt()["kameras"]:
        if e["id"] != ausser_id:
            belegt.add(urllib.parse.urlsplit(e.get("kamera_url", "")).hostname or "")
    n = 1
    while f"planty-cam{n}.local" in belegt:
        n += 1
    return f"planty-cam{n}"


def flash_job(port, mac, ziel, name, platz, ssid, wlan_pw, leds_aus, modus="pflanzen"):
    """Läuft im Hintergrund: prüfen, Geheimnisse erzeugen, löschen, bespielen, in Planty eintragen, warten."""
    def schritt(text, prozent=None):
        with flash_sperre:
            FLASH["schritt"] = text
            if prozent is not None:
                FLASH["prozent"] = prozent

    def log(text, prozent=None):
        with flash_sperre:
            if not re.search(r"\d+(\.\d+)? ?%", text) or not FLASH["log"] or not re.search(r"\d ?%", FLASH["log"][-1]):
                FLASH["log"].append(text)
            else:
                FLASH["log"][-1] = text
            FLASH["log"] = FLASH["log"][-60:]
            if prozent is not None:
                FLASH["prozent"] = FLASH.get("basis", 0) + prozent * FLASH.get("anteil", 0) / 100
    try:
        fw = firmware_info()
        schritt(T("usb.schritt_pruefen"), 2)
        info = usb_pruefen(port)
        if info["mac"] != mac:
            raise RuntimeError(T("usb.anderes_geraet"))
        if not info["passt"]:
            raise RuntimeError(T("usb.passt_nicht", chip=info["chip"], flash=info["flash"]))
        schritt(T("usb.schritt_geheimnisse"), 5)
        schl, zert = zertifikat_neu(name)
        fp = hashlib.sha256(ssl.PEM_cert_to_DER_cert(zert.decode())).hexdigest()
        passwort = secrets.token_urlsafe(32)
        blob = konfig_blob(name, ssid, wlan_pw, zert, schl, hashlib.sha256(passwort.encode()).digest(), leds_aus)
        schl = None
        with tempfile.TemporaryDirectory(prefix="planty-flash-") as d:
            konfig = Path(d) / "konfig.bin"
            fd = os.open(konfig, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "wb") as f:
                f.write(blob)
            try:
                schritt(T("usb.schritt_loeschen"), 8)
                FLASH.update(basis=8, anteil=25)
                esptool_lauf(["--port", port, "--chip", "esp32s3", "--before", "default_reset",
                              "--after", "no_reset", "erase_flash"], timeout=300, fortschritt=log)
                schritt(T("usb.schritt_schreiben", version=fw.get("version", "?")), 33)
                FLASH.update(basis=33, anteil=55)
                teile = []
                for t in fw["teile"]:
                    teile += [t["adresse"], str(FIRMWARE_ORDNER / t["datei"])]
                esptool_lauf(["--port", port, "--chip", "esp32s3", "--before", "default_reset", "--after", "hard_reset",
                              "write_flash", "--flash_mode", fw["flash_modus"], "--flash_freq", fw["flash_takt"],
                              "--flash_size", fw["flash_groesse"]] + teile + [fw["konfig_adresse"], str(konfig)],
                             timeout=600, fortschritt=log)
            finally:
                with open(konfig, "r+b") as f:         # Geheimnisse überschreiben, bevor die Datei verschwindet
                    f.write(b"\0" * len(blob))
                    f.flush()
                    os.fsync(f.fileno())
        blob = None
        schritt(T("usb.schritt_planty"), 90)
        url = f"https://{name}.local"
        if ziel == "neu":
            with config_sperre:
                roh = lade_gesamt()
                vorhanden = {e["id"] for e in roh["kameras"]}
                n = 1
                while f"kamera-{n}" in vorhanden or (KAMERA_ORDNER / f"kamera-{n}").exists():
                    n += 1
                kid = f"kamera-{n}"
                roh["kameras"].append({"id": kid, "name": platz or name, "kamera_url": url, "kamera_passwort": passwort,
                                       "kamera_zertifikat": fp, "grow_laeuft": False, "modus": modus})
                speichere_gesamt(roh)
            kamera_starten(kid)
        else:
            kid = ziel
            with config_sperre:
                roh = lade_gesamt()
                for e in roh["kameras"]:
                    if e["id"] == kid:
                        e.update(kamera_url=url, kamera_passwort=passwort, kamera_zertifikat=fp)
                speichere_gesamt(roh)
        token = _aktuell.set(KAMERAS[kid])
        tausch = False
        try:
            melde(f"Kamera per USB eingebunden: {name} (MAC {mac}, Firmware {fw.get('version')}, "
                  f"Fingerabdruck {fingerabdruck_kurz(fp)})")
            zustand("zertifikat_fremd", "")
            pause = pause_info()
            if pause and pause.get("tausch"):     # Kamera-Tausch: ab jetzt läuft die Frist fürs Ausrichten
                pause["eingebunden"] = datetime.now().replace(microsecond=0).isoformat()
                json_schreiben(P().pause, pause)
                tausch = True
            P().jetzt_foto.set()                  # Aufnahme neu planen (Freecam: gleich mit der neuen Kamera)
        finally:
            _aktuell.reset(token)
        passwort_kopie, passwort = passwort, None
        schritt(T("usb.schritt_warten"), 93)
        status, ende = None, time.time() + 120
        while time.time() < ende:
            try:
                status = kamera_status_direkt(url, passwort_kopie, fp)
                break
            except Exception:
                time.sleep(3)
        passwort_kopie = None
        if status:
            token = _aktuell.set(KAMERAS[kid])
            try:
                kamera_info_merken(status)
            finally:
                _aktuell.reset(token)
        with flash_sperre:
            FLASH.update(ergebnis={"kamera": kid, "name": name, "online": bool(status), "sensor": (status or {}).get("sensor", ""),
                                   "rssi": (status or {}).get("rssi"), "neu": ziel == "neu",
                                   "tausch": tausch, "frei": kamera_modus(KAMERAS[kid]) == "frei"},
                         schritt=T("usb.fertig") if status else T("usb.fertig_offline"), prozent=100)
    except Exception as e:
        melde(f"Kamera einbinden fehlgeschlagen: {e}")
        with flash_sperre:
            FLASH.update(fehler=str(e), schritt=T("usb.fehlgeschlagen"))
    finally:
        with flash_sperre:
            FLASH["laeuft"] = False
            FLASH["geprueft"] = None


def lade_wlan():
    w = lade_gesamt().get("wlan")
    return w if isinstance(w, dict) else {}


def usb_einbinden(form, ip):
    """Prüft die Eingaben und startet das Einbinden im Hintergrund."""
    wert = lambda k: form.get(k, [""])[0]
    with flash_sperre:
        if FLASH["laeuft"]:
            raise ValueError(T("usb.laeuft_schon"))
        g = FLASH["geprueft"]
    if not g or g["port"] != wert("port") or g["mac"] != wert("mac") or time.time() - g["zeit"] > 600:
        raise ValueError(T("usb.erst_pruefen"))
    if not g["passt"]:
        raise ValueError(T("usb.passt_nicht", chip=g["chip"], flash=g["flash"]))
    if "bestaetigt" not in form:
        raise ValueError(T("usb.bestaetigen_fehlt"))
    login_bestaetigen(ip, wert("login_passwort"))
    if not firmware_info().get("teile"):
        raise ValueError(T("usb.keine_firmware"))
    ziel = wert("ziel")
    ids = {e["id"] for e in lade_gesamt()["kameras"]}
    if ziel != "neu" and ziel not in ids:
        raise ValueError(T("usb.ziel_fehlt"))
    name = wert("name").strip().lower()
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,30}", name):
        raise ValueError(T("usb.name_ungueltig"))
    for e in lade_gesamt()["kameras"]:
        if e["id"] != ziel and urllib.parse.urlsplit(e.get("kamera_url", "")).hostname == f"{name}.local":
            raise ValueError(T("usb.name_belegt", name=name))
    platz = wert("platz").strip()[:60]
    gespeichert = lade_wlan()
    ssid, wlan_pw = gespeichert.get("ssid", ""), gespeichert.get("passwort", "")
    if not ssid:
        raise ValueError(T("wlan.fehlt"))
    with flash_sperre:
        FLASH.update(laeuft=True, schritt=T("usb.schritt_start"), prozent=0, log=[], ergebnis=None, fehler="")
    modus = "frei" if wert("verwendung") == "frei" else "pflanzen"
    threading.Thread(target=flash_job, args=(g["port"], g["mac"], ziel, name, platz, ssid, wlan_pw,
                                             "leds_aus" in form, modus), daemon=True, name="flashen").start()


def usb_geraete_html():
    e = html.escape
    geraete = usb_geraete()
    if not geraete:
        return f'<p class="klein">{T("usb.keine_geraete")}</p>'
    zeilen = ""
    for g in geraete:
        rechte = "" if g["zugriff"] else f'<br><span class="minus klein">{T("usb.keine_rechte")}</span>'
        zeilen += (f'<tr><td><code>{e(g["port"])}</code></td><td>{e(g["art"])}<br><span class="klein">{e(g["produkt"])}</span></td>'
                   f'<td><code>{e(g["seriennr"])}</code></td><td><form method="post" action="/usb/pruefen" style="margin:0">'
                   f'<input type="hidden" name="port" value="{e(g["port"])}"><button{" disabled" if not g["zugriff"] else ""}>'
                   f'🔍 {T("usb.pruefen")}</button></form>{rechte}</td></tr>')
    return (f'<table><tr><th>{T("usb.port")}</th><th>{T("usb.geraet")}</th><th>{T("usb.seriennr")}</th><th></th></tr>'
            f'{zeilen}</table>')


WLAN_SUCHE_S = 20


def _nmcli_felder(zeile):
    """nmcli -t trennt mit „:“ und schreibt „\\:“ für Doppelpunkte im Namen."""
    teile, akt, i = [], "", 0
    while i < len(zeile):
        z = zeile[i]
        if z == "\\" and i + 1 < len(zeile):
            akt += zeile[i + 1]
            i += 2
            continue
        if z == ":":
            teile.append(akt)
            akt = ""
        else:
            akt += z
        i += 1
    return teile + [akt]


def wlan_netze_lesen(art, text):
    """Ausgabe von nmcli bzw. netsh → [{"ssid", "signal", "sicher", "ghz24"}], stärkstes zuerst, je Name einmal."""
    netze = {}

    def dazu(ssid, signal, sicher, ghz24):
        if not ssid or len(ssid.encode()) > 32:
            return
        n = netze.setdefault(ssid, {"ssid": ssid, "signal": 0, "sicher": sicher, "ghz24": False})
        n["signal"] = max(n["signal"], signal)
        n["ghz24"] = n["ghz24"] or ghz24
        n["sicher"] = n["sicher"] or sicher
    if art == "nmcli":
        for zeile in text.splitlines():
            f = _nmcli_felder(zeile)
            if len(f) < 4:
                continue
            ssid, signal, sicher, freq = f[0], f[1], f[2], f[3]
            m = re.match(r"(\d+)", freq.strip())
            dazu(ssid, int(signal) if signal.isdigit() else 0, sicher not in ("", "--"),
                 bool(m) and int(m.group(1)) < 3000)
    else:                                   # netsh wlan show networks mode=bssid (Beschriftungen je nach Sprache)
        ssid, sicher = None, False
        for zeile in text.splitlines():
            m = re.match(r"^SSID \d+\s*:\s?(.*)$", zeile.strip())
            if m:
                ssid, sicher = m.group(1).strip(), False
                continue
            if ssid is None:
                continue
            m = re.match(r"^(?:Authentifizierung|Authentication|Authentification|Autenticación)\s*:\s*(.*)$", zeile.strip())
            if m:
                sicher = m.group(1).strip().lower() not in ("offen", "open", "ouvrir", "abierta")
                continue
            m = re.match(r"^Signal\s*:\s*(\d+)\s*%", zeile.strip())
            if m:
                signal = int(m.group(1))
                dazu(ssid, signal, sicher, False)
                continue
            m = re.match(r"^(?:Kanal|Channel|Canal|Canale)\s*:\s*(\d+)", zeile.strip())
            if m and ssid in netze:
                netze[ssid]["ghz24"] = netze[ssid]["ghz24"] or int(m.group(1)) <= 14
    return sorted(netze.values(), key=lambda n: (-n["ghz24"], -n["signal"], n["ssid"].lower()))


def wlan_netze():
    """Sichtbare WLANs dieses Rechners (Linux/Pi: NetworkManager, Windows: netsh). Fehler → {"fehler": …}."""
    if os.name == "nt":
        befehl, art = ["netsh", "wlan", "show", "networks", "mode=bssid"], "netsh"
    elif shutil.which("nmcli"):
        befehl, art = ["nmcli", "-t", "-f", "SSID,SIGNAL,SECURITY,FREQ", "dev", "wifi", "list", "--rescan", "auto"], "nmcli"
    else:
        return {"fehler": T("wlan.suche_nicht_moeglich"), "netze": []}
    try:
        r = subprocess.run(befehl, capture_output=True, timeout=WLAN_SUCHE_S, **OHNE_FENSTER)
    except (OSError, subprocess.TimeoutExpired):
        return {"fehler": T("wlan.suche_fehler"), "netze": []}
    text = r.stdout.decode("utf-8", "replace") if art == "nmcli" else r.stdout.decode(
        "utf-8" if r.stdout.startswith(b"\xef\xbb\xbf") else "oem" if os.name == "nt" else "utf-8", "replace")
    netze = wlan_netze_lesen(art, text)
    if r.returncode and not netze:
        return {"fehler": T("wlan.suche_fehler"), "netze": []}
    return {"netze": netze[:40]}


WLAN_JS = """<script>(function(){var k=document.currentScript.closest(".karte");
var pw=k.querySelector("input[name=wlan_passwort]"),zeigen=k.querySelector(".wlan-zeigen"),warn=k.querySelector(".wlan-warn");
zeigen.addEventListener("change",function(){pw.type=zeigen.checked?"text":"password";warn.hidden=!zeigen.checked});
var knopf=k.querySelector(".wlan-suchen"),liste=k.querySelector(".wlan-liste"),ssid=k.querySelector("input[name=ssid]");
knopf.addEventListener("click",function(){knopf.disabled=true;liste.textContent=knopf.dataset.laeuft;
fetch("/wlan/netze.json",{cache:"no-store",credentials:"same-origin"}).then(function(r){return r.json()}).then(function(d){
liste.textContent="";if(d.fehler){liste.textContent=d.fehler}else if(!d.netze.length){liste.textContent=knopf.dataset.keine}
d.netze.forEach(function(n){var b=document.createElement("button");b.type="button";b.className="tb-knopf";
b.textContent=(n.sicher?"🔒 ":"")+n.ssid+" · "+n.signal+" %"+(n.ghz24?"":" · "+knopf.dataset.nur5);b.disabled=!n.ghz24;
b.addEventListener("click",function(){ssid.value=n.ssid;pw.focus()});liste.appendChild(b)})})
.catch(function(){liste.textContent=knopf.dataset.fehler}).finally(function(){knopf.disabled=false})})})()</script>"""


def wlan_karte(meldung="", fehler=False, zurueck="/usb"):
    """Einrichtungsmaske fürs WLAN der Kameras. Das Passwort wird nie angezeigt und nur verschlüsselt gespeichert;
    ändern oder löschen nur mit dem aktuellen Planty-Passwort."""
    e = html.escape
    w = lade_wlan()
    if meldung:
        farbe = "var(--gefahr)" if fehler else "var(--plus)"
        meldung = f'<p style="border-left:4px solid {farbe};padding:6px 10px;background:var(--bg)"><b>{e(meldung)}</b></p>'
    stand = (T("wlan.stand", ssid=e(w["ssid"]), datum=e(datum_zeit_kurz(w["geaendert"])) if w.get("geaendert") else "–")
             if w.get("ssid") else T("wlan.stand_leer"))
    loeschen = (f'<button class="gefahr" name="aktion" value="loeschen" formnovalidate '
                f'onclick="return confirm({e(json.dumps(T("wlan.loeschen_frage")))})">{T("wlan.loeschen")}</button>'
                if w.get("ssid") else "")
    return f"""<div class="karte" id="wlan"><h3 style="margin-top:0">📶 {T("wlan.titel")}{hilfe_knopf("wlan")}</h3>{meldung}
<p>{stand}</p>
<form method="post" action="/wlan" autocomplete="off"><input type="hidden" name="zurueck" value="{e(zurueck)}">
<label>{T("usb.ssid")}</label><input type="text" name="ssid" value="{e(w.get("ssid", ""))}" maxlength="32" required>
<p style="margin:6px 0"><button type="button" class="wlan-suchen" data-laeuft="{e(T("wlan.suche_laeuft"))}" data-keine="{e(T("wlan.suche_keine"))}"
 data-fehler="{e(T("wlan.suche_fehler"))}" data-nur5="{e(T("wlan.nur_5ghz"))}">📡 {T("wlan.suchen")}</button>
<span class="klein">{T("wlan.suchen_hilfe")}</span></p><div class="wlan-liste klein" style="display:flex;flex-wrap:wrap;gap:6px"></div>
<label>{T("usb.wlan_passwort")}</label><input type="password" name="wlan_passwort" maxlength="63" autocomplete="new-password"
 spellcheck="false" autocapitalize="off" placeholder="{e(T("usb.wlan_gespeichert") if w.get("passwort") else "")}">
<label style="font-weight:normal"><input type="checkbox" class="wlan-zeigen"> 👁 {T("wlan.zeigen")}</label>
<div class="klein minus wlan-warn" hidden>⚠ {T("wlan.zeigen_warnung")}</div>
<label>{T("usb.login_passwort")}</label><input type="password" name="login_passwort" autocomplete="current-password" required>
<p class="klein">{T("wlan.hilfe")}</p>
<p><button name="aktion" value="speichern">{T("knopf.speichern")}</button> {loeschen}</p></form>{WLAN_JS}</div>"""


def wlan_speichern(form, ip):
    wert = lambda k: form.get(k, [""])[0]
    login_bestaetigen(ip, wert("login_passwort"))
    if wert("aktion") == "loeschen":
        with config_sperre:
            roh = lade_gesamt()
            roh.pop("wlan", None)
            speichere_gesamt(roh)
        melde("WLAN der Kameras gelöscht")
        return T("wlan.geloescht")
    ssid, pw = wert("ssid").strip(), wert("wlan_passwort")
    alt = lade_wlan()
    if not 1 <= len(ssid.encode()) <= 32:
        raise ValueError(T("usb.ssid_fehlt"))
    if not pw and ssid == alt.get("ssid"):
        pw = alt.get("passwort", "")          # leer = gespeichertes Passwort behalten
    if pw and not 8 <= len(pw) <= 63:
        raise ValueError(T("usb.wlan_passwort_laenge"))
    with config_sperre:
        roh = lade_gesamt()
        roh["wlan"] = {"ssid": ssid, "passwort": pw, "geaendert": datetime.now().replace(microsecond=0).isoformat()}
        speichere_gesamt(roh)
    melde("WLAN der Kameras geändert")                # Name und Passwort nie ins Protokoll
    return T("wlan.gespeichert")


def seite_usb(meldung="", fehler=False, kamera_id=None, wlan=("", False)):
    e = html.escape
    fw = firmware_info()
    werkzeug = esptool_befehl()
    with flash_sperre:
        zustand_ = {k: (copy.deepcopy(v) if isinstance(v, (dict, list)) else v) for k, v in FLASH.items()}
    if meldung:
        farbe = "var(--gefahr)" if fehler else "var(--plus)"
        meldung = f'<p style="border-left:4px solid {farbe};padding:6px 10px;background:var(--bg)"><b>{e(meldung)}</b></p>'
    hinweise = ""
    if not werkzeug:
        hinweise += f'<p class="minus">⚠ {T("usb.kein_esptool")}</p>'
    if not fw.get("teile"):
        hinweise += f'<p class="minus">⚠ {T("usb.keine_firmware")}</p>'
    kopf = (f'<div class="karte"><h2 style="margin-top:0">🔌 {T("usb.titel")}{hilfe_knopf("flashen")}</h2>{meldung}'
            f'<p>{T("usb.intro")}</p><p class="klein">{T("usb.firmware", version=e(fw.get("version", "?")), board=e(fw.get("board", "")))}</p>'
            f'{hinweise}</div>')
    # läuft gerade / Ergebnis
    if zustand_["laeuft"] or zustand_["ergebnis"] or zustand_["fehler"]:
        if zustand_["ergebnis"]:
            r = zustand_["ergebnis"]
            if r.get("frei"):
                ziel_, knopf = "/", T("usb.weiter_frei")
            elif r.get("tausch"):
                ziel_, knopf = "/", T("usb.weiter_tausch")
            elif r["neu"]:
                ziel_, knopf = "/einrichten", T("usb.weiter_grow")
            else:
                ziel_, knopf = "/einstellungen", T("usb.weiter_einstellungen")
            weiter = f'<a href="/k/{e(r["kamera"])}{ziel_}"><button type="button">{knopf}</button></a>'
            text = (T("usb.ergebnis_online", name=e(r["name"]), sensor=e(r["sensor"] or "?")) if r["online"]
                    else T("usb.ergebnis_offline", name=e(r["name"])))
            ende = f'<p>✅ {text}</p><form method="post" action="/usb/fertig" style="margin:0"><p>{weiter} <button type="submit">{T("usb.weitere")}</button></p></form>'
        elif zustand_["fehler"]:
            ende = (f'<p class="minus">❌ {e(zustand_["fehler"])}</p><form method="post" action="/usb/fertig">'
                    f'<button>{T("usb.nochmal")}</button></form>')
        else:
            ende = f'<p class="klein">{T("usb.nicht_abziehen")}</p>'
        log = e("\n".join(zustand_["log"][-12:]))
        lauf = (f'<div class="karte" id="lauf" data-laeuft="{1 if zustand_["laeuft"] else 0}"><h3 style="margin-top:0">{e(zustand_["schritt"])}</h3>'
                f'<div style="background:var(--bg);border-radius:6px;height:14px;overflow:hidden"><div style="background:var(--akzent);'
                f'height:100%;width:{int(zustand_["prozent"])}%"></div></div><pre class="klein" style="white-space:pre-wrap">{log}</pre>{ende}</div>')
        nachladen = teil_nachladen("lauf", "/usb", 1500) if zustand_["laeuft"] else ""
        return seite(T("seite.usb"), kopf + lauf + nachladen, hinweise=False)
    g = zustand_["geprueft"]
    form = ""
    if g and time.time() - g["zeit"] < 600:
        if not g["passt"]:
            form = f'<div class="karte"><p class="minus">⚠ {T("usb.passt_nicht", chip=e(g["chip"]), flash=e(g["flash"]))}</p></div>'
        else:
            kams = lade_gesamt()["kameras"]
            vorwahl = kamera_id if kamera_id in {k["id"] for k in kams} else "neu"
            optionen = "".join(f'<option value="{e(k["id"])}"{" selected" if k["id"] == vorwahl else ""}>'
                               f'{T("usb.ziel_ersetzt", name=e(k.get("name", k["id"])))}</option>' for k in kams)
            optionen += f'<option value="neu"{" selected" if vorwahl == "neu" else ""}>{T("usb.ziel_neu")}</option>'
            name = freier_kameraname(vorwahl if vorwahl != "neu" else None)
            for k in kams:
                h = urllib.parse.urlsplit(k.get("kamera_url", "")).hostname or ""
                if k["id"] == vorwahl and re.fullmatch(r"planty-cam\d+\.local", h):
                    name = h[:-6]
            w = lade_wlan()
            if not w.get("ssid"):
                form = (f'<div class="karte"><h3 style="margin-top:0">{T("usb.geprueft_titel")}</h3>'
                        f'<p>✅ <b>{e(g["chip"])}</b> · MAC <code>{e(g["mac"])}</code></p>'
                        f'<p class="minus">⚠ {T("wlan.fehlt")}</p></div>')
            else:
                form = f"""<div class="karte"><h3 style="margin-top:0">{T("usb.geprueft_titel")}</h3>
<p>✅ <b>{e(g["chip"])}</b> · {e(g["flash"])} Flash{" · PSRAM " + e(g["psram"]) if g["psram"] else ""} · MAC <code>{e(g["mac"])}</code> · <code>{e(g["port"])}</code></p>
<form method="post" action="/usb/einbinden"><input type="hidden" name="port" value="{e(g["port"])}"><input type="hidden" name="mac" value="{e(g["mac"])}">
<label>{T("usb.ziel")}</label><select name="ziel" onchange="document.getElementById('verwendung').style.display=this.value=='neu'?'':'none'">{optionen}</select>
<div id="verwendung"{"" if vorwahl == "neu" else ' style="display:none"'}><label>{T("usb.verwendung")}</label>
<label><input type="radio" name="verwendung" value="pflanzen" checked> {T("usb.verwendung_pflanzen")}</label>
<label><input type="radio" name="verwendung" value="frei"> {T("usb.verwendung_frei")}</label></div>
<label>{T("usb.platz")}</label><input type="text" name="platz" maxlength="60" placeholder="{e(T("form.kamera_name_bsp"))}">
<div class="klein">{T("usb.platz_hilfe")}</div>
<label>{T("usb.name")}</label><input type="text" name="name" value="{e(name)}" required pattern="[a-z0-9][a-z0-9\\-]{{0,30}}">
<div class="klein">{T("usb.name_hilfe")}</div>
<p>📶 {T("usb.wlan_nutzt", ssid=e(w.get("ssid", "")))} <a href="#wlan">{T("usb.wlan_aendern")}</a></p>
<label><input type="checkbox" name="leds_aus" checked> {T("usb.leds_aus")}</label>
<label style="margin-top:12px"><input type="checkbox" name="bestaetigt" required> <b>{T("usb.bestaetigen")}</b></label>
<label>{T("usb.login_passwort")}</label><input type="password" name="login_passwort" autocomplete="current-password" required>
<p><button class="gefahr">⚡ {T("usb.einbinden")}</button></p></form>
<p class="klein">{T("usb.sicherheit")}</p></div>"""
    liste = (f'<div class="karte"><h3 style="margin-top:0">{T("usb.geraete_titel")}</h3><div id="usb-liste">{usb_geraete_html()}</div>'
             f'<p class="klein">{T("usb.geraete_hilfe")}</p></div>'
             '<script>setInterval(function(){fetch("/usb/geraete").then(function(r){return r.text()}).then(function(t){'
             'var l=document.getElementById("usb-liste");if(l.innerHTML!==t)l.innerHTML=t})},3000)</script>')
    return seite(T("seite.usb"), kopf + form + liste + wlan_karte(*wlan, zurueck="/usb"), hinweise=False)


# ---------------------------------------------------------------- Hintergrund
# Standard: feines Muster aus Blättern und Blüten (muster.svg, als Maske – passt sich Hell/Dunkel an).
# Wahlweise ein eigenes Bild (Vereinslogo, Katzenfoto …) oder gar keiner. Gilt für alle Kameras.
HINTERGRUND_ORDNER = DATEN / "hintergrund"
HINTERGRUND_ARTEN = ("planty", "bild", "aus")
HINTERGRUND_ANORDNUNG = ("fuellen", "kacheln", "mitte")
HINTERGRUND_MAX_MB = 15                   # größer wird nicht angenommen
HINTERGRUND_MAX_PIXEL = 2560              # längste Seite des gespeicherten Bildes
MUSTER_GROESSE = 900                      # Kachelgröße von muster.svg


def lade_darstellung():
    d = lade_gesamt().get("darstellung")
    d = d if isinstance(d, dict) else {}
    erg = {"art": d.get("art") if d.get("art") in HINTERGRUND_ARTEN else "planty",
           "anordnung": d.get("anordnung") if d.get("anordnung") in HINTERGRUND_ANORDNUNG else "fuellen",
           "staerke": d.get("staerke") if isinstance(d.get("staerke"), int) and 5 <= d.get("staerke") <= 100 else 20,
           "bild": d.get("bild") or "",
           "logo_an": d.get("logo_an", True) is not False, "logo_bild": d.get("logo_bild") or ""}
    if erg["logo_bild"] and not (re.fullmatch(r"logo-[0-9a-f]{8}\.(jpg|png)", erg["logo_bild"])
                                 and (HINTERGRUND_ORDNER / erg["logo_bild"]).is_file()):
        erg["logo_bild"] = ""
    if erg["bild"] and not (re.fullmatch(r"hintergrund-[0-9a-f]{8}\.(jpg|png)", erg["bild"])
                            and (HINTERGRUND_ORDNER / erg["bild"]).is_file()):
        erg["bild"] = ""
    if erg["art"] == "bild" and not erg["bild"]:
        erg["art"] = "planty"
    return erg


def hintergrund_css(oeffentlich=False):
    """CSS für die Hintergrund-Ebene. Ohne Anmeldung (Login-Seite) nie das eigene Bild – das bleibt privat."""
    try:
        d = lade_darstellung()
    except Exception:
        d = {"art": "planty", "staerke": 20, "anordnung": "fuellen", "bild": "", "logo_an": True, "logo_bild": ""}
    art = "planty" if oeffentlich and d["art"] == "bild" else d["art"]
    if art == "aus":
        return ""
    ebene = f"body::before{{content:'';position:fixed;inset:0;z-index:-1;pointer-events:none;opacity:{d['staerke'] / 100:g};"
    if art == "planty":
        maske = f"url(/muster.svg) 0 0/{MUSTER_GROESSE}px {MUSTER_GROESSE}px repeat"
        return ebene + f"background:var(--muster);-webkit-mask:{maske};mask:{maske}}}"
    lage = {"fuellen": "center/cover no-repeat", "kacheln": "0 0/auto repeat",
            "mitte": "center/min(60vw,60vh) auto no-repeat"}[d["anordnung"]]
    return ebene + f"background:url(/hintergrund/{d['bild']}) {lage}}}"


def hintergrund_karte(meldung="", fehler=False):
    d = lade_darstellung()
    e = html.escape
    if meldung:
        farbe = "var(--gefahr)" if fehler else "var(--plus)"
        meldung = f'<p style="border-left:4px solid {farbe};padding:6px 10px;background:var(--bg)"><b>{e(meldung)}</b></p>'
    arten = {"planty": T("hg.art_planty"), "bild": T("hg.art_bild"), "aus": T("hg.art_aus")}
    wahl = "".join(f'<label><input type="radio" name="art" value="{k}"{" checked" if d["art"] == k else ""}> {v}</label>'
                   for k, v in arten.items())
    anordnung = {"fuellen": T("hg.fuellen"), "kacheln": T("hg.kacheln"), "mitte": T("hg.mitte")}
    anordnung = "".join(f'<option value="{k}"{" selected" if d["anordnung"] == k else ""}>{v}</option>'
                        for k, v in anordnung.items())
    jetzt = ""
    if d["bild"]:
        jetzt = (f'<p class="klein">{T("hg.aktuell")}<br><img src="/hintergrund/{e(d["bild"])}" alt="" '
                 f'style="max-width:220px;max-height:140px;border-radius:8px;margin-top:4px"></p>'
                 f'<button type="submit" name="aktion" value="loeschen" class="gefahr" formnovalidate>{T("hg.loeschen")}</button>')
    return f"""<div class="karte" id="hintergrund"><h3 style="margin-top:0">🎨 {T("hg.titel")}{hilfe_knopf("hintergrund")}</h3>{meldung}
<p>{T("hg.text")}</p>
<form method="post" action="/hintergrund#hintergrund" enctype="multipart/form-data">{wahl}
<label>{T("hg.datei")}</label><input type="file" name="bild" accept="image/jpeg,image/png,image/webp,image/gif">
<div class="klein">{T("hg.datei_hilfe", mb=HINTERGRUND_MAX_MB, px=HINTERGRUND_MAX_PIXEL)}</div>
<label>{T("hg.anordnung")}</label><select name="anordnung">{anordnung}</select>
<label>{T("hg.staerke")} <output id="hg-wert">{d["staerke"]} %</output></label>
<input type="range" name="staerke" min="5" max="100" step="5" value="{d["staerke"]}"
 oninput="document.getElementById('hg-wert').textContent=this.value+' %'">
<p><button name="aktion" value="speichern">{T("knopf.speichern")}</button> {jetzt}</p></form></div>"""


def bild_hochladen(daten, art, max_pixel):
    """Hochgeladenes Bild prüfen, verkleinern und ohne Metadaten (Ort, Kamera …) neu speichern →
    Dateiname „<art>-xxxxxxxx.png/jpg“ in HINTERGRUND_ORDNER. Ältere Bilder dieser Art werden ersetzt."""
    if len(daten) > HINTERGRUND_MAX_MB * 1024 * 1024:
        raise ValueError(T("hg.zu_gross", mb=HINTERGRUND_MAX_MB))
    try:
        bild = Image.open(io.BytesIO(daten))
        if bild.width * bild.height > 60_000_000:
            raise ValueError
        bild = ImageOps.exif_transpose(bild)
        bild.thumbnail((max_pixel, max_pixel), Image.LANCZOS)
    except Exception:
        raise ValueError(T("hg.kein_bild")) from None
    durchsichtig = bild.mode in ("RGBA", "LA") or (bild.mode == "P" and "transparency" in bild.info)
    HINTERGRUND_ORDNER.mkdir(parents=True, exist_ok=True)
    name = f"{art}-{secrets.token_hex(4)}.{'png' if durchsichtig else 'jpg'}"
    tmp = HINTERGRUND_ORDNER / f".{name}.tmp"
    if durchsichtig:                            # Logo mit durchsichtigem Rand: als PNG behalten
        bild.convert("RGBA").save(tmp, "PNG", optimize=True)
    else:
        bild.convert("RGB").save(tmp, "JPEG", quality=85, optimize=True)
    ersetzen(tmp, HINTERGRUND_ORDNER / name)
    for f in HINTERGRUND_ORDNER.glob(f"{art}-*"):
        if f.name != name:
            f.unlink(missing_ok=True)
    return name


def hintergrund_speichern(form, dateien):
    """Speichert die Auswahl; ein hochgeladenes Bild wird geprüft, verkleinert und ohne Metadaten
    (Ort, Kamera …) neu gespeichert. Gibt die Meldung zurück, Fehler → ValueError."""
    wert = lambda k: (form.get(k) or [""])[0].strip()
    d = lade_darstellung()
    if wert("aktion") == "loeschen":
        for f in HINTERGRUND_ORDNER.glob("hintergrund-*"):
            f.unlink(missing_ok=True)
        d.update(bild="", art="planty" if d["art"] == "bild" else d["art"])
        meldung = T("hg.geloescht")
    else:
        d["art"] = wert("art") if wert("art") in HINTERGRUND_ARTEN else d["art"]
        d["anordnung"] = wert("anordnung") if wert("anordnung") in HINTERGRUND_ANORDNUNG else d["anordnung"]
        try:
            d["staerke"] = min(100, max(5, int(wert("staerke"))))
        except ValueError:
            pass
        if dateien:
            d["bild"] = bild_hochladen(dateien[0][1], "hintergrund", HINTERGRUND_MAX_PIXEL)
            if wert("art") != "aus":
                d["art"] = "bild"           # neues Bild hochgeladen → auch anzeigen
        if d["art"] == "bild" and not d["bild"]:
            raise ValueError(T("hg.bild_fehlt"))
        meldung = T("hg.gespeichert")
    with config_sperre:
        roh = lade_gesamt()
        roh["darstellung"] = d
        speichere_gesamt(roh)
    melde(f"Hintergrund: {d['art']}" + (f" ({d['anordnung']}, {d['staerke']} %)" if d["art"] == "bild" else ""))
    return meldung


# ---------------------------------------------------------------- Eigenes Logo (runder Rahmen oben links)
# Standard: das Planty-Zeichen. Wahlweise ein eigenes Bild (Pflanzenfoto, Vereinslogo …) oder ganz aus.
# Das eigene Bild erscheint nur nach der Anmeldung – auf der Anmeldeseite immer das Planty-Zeichen.
LOGO_MAX_PIXEL = 512


def logo_rahmen_html(oeffentlich=False):
    d = lade_darstellung()
    if not d["logo_an"]:
        return ""
    if d["logo_bild"] and not oeffentlich:
        return (f'<a class="eigenlogo eigen" href="/" title="{html.escape(T("logo.start"))}">'
                f'<img src="/logo/{html.escape(d["logo_bild"])}" alt=""></a>')
    return (f'<a class="eigenlogo" href="/" title="Planty healthcare">'
            f'<img src="/marke/planty-icon.svg" alt="Planty healthcare"></a>')


def logo_karte(meldung="", fehler=False):
    d = lade_darstellung()
    e = html.escape
    if meldung:
        farbe = "var(--gefahr)" if fehler else "var(--plus)"
        meldung = f'<p style="border-left:4px solid {farbe};padding:6px 10px;background:var(--bg)"><b>{e(meldung)}</b></p>'
    vorschau = (f'/logo/{e(d["logo_bild"])}' if d["logo_bild"] else "/marke/planty-icon.svg")
    loeschen = (f' <button type="submit" name="aktion" value="loeschen" class="gefahr" formnovalidate>{T("logo.zuruecksetzen")}</button>'
                if d["logo_bild"] else "")
    return f"""<div class="karte" id="logo"><h3 style="margin-top:0">⭕ {T("logo.titel")}{hilfe_knopf("hintergrund")}</h3>{meldung}
<div style="display:flex;gap:16px;align-items:center;flex-wrap:wrap">
<span class="eigenlogo-vorschau{" eigen" if d["logo_bild"] else ""}"><img src="{vorschau}" alt=""></span>
<p style="flex:1;min-width:220px;margin:0">{T("logo.text")}</p></div>
<form method="post" action="/logo#hintergrund" enctype="multipart/form-data">
<label><input type="checkbox" name="logo_an"{" checked" if d["logo_an"] else ""}> {T("logo.an")}</label>
<label>{T("logo.datei")}</label><input type="file" name="logo" accept="image/jpeg,image/png,image/webp,image/gif">
<div class="klein">{T("logo.datei_hilfe", mb=HINTERGRUND_MAX_MB)}</div>
<p><button name="aktion" value="speichern">{T("knopf.speichern")}</button>{loeschen}</p></form></div>"""


def logo_speichern(form, dateien):
    wert = lambda k: (form.get(k) or [""])[0].strip()
    d = lade_darstellung()
    if wert("aktion") == "loeschen":
        for f in HINTERGRUND_ORDNER.glob("logo-*"):
            f.unlink(missing_ok=True)
        d["logo_bild"] = ""
        meldung = T("logo.zurueckgesetzt")
    else:
        d["logo_an"] = "logo_an" in form
        if dateien:
            d["logo_bild"] = bild_hochladen(dateien[0][1], "logo", LOGO_MAX_PIXEL)
            d["logo_an"] = True                 # neues Bild hochgeladen → auch anzeigen
        meldung = T("logo.gespeichert") if d["logo_an"] else T("logo.aus")
    with config_sperre:
        roh = lade_gesamt()
        roh["darstellung"] = d
        speichere_gesamt(roh)
    melde(f"Logo-Rahmen: {'aus' if not d['logo_an'] else ('eigenes Bild' if d['logo_bild'] else 'Planty')}")
    return meldung


# ---------------------------------------------------------------- Abzeichen und Link zum Repository
# Fest im Code (keine Einstellung): unten rechts wir beide – yingasamo und Claude – mit „vibecoding is cool“
# (Handschrift: Schrift „Caveat“, SIL Open Font License, als Bild), unten links der Link zum Quellcode.
MARKE_ORDNER = BASIS / "marke"
MARKE_DATEIEN = {"du.png": "image/png", "claude.svg": "image/svg+xml", "vibecoding.png": "image/png",
                 # Planty-Logo: Zeichen (durchsichtig), App-Symbol (Browser-Tab), Schriftzug für helle/dunkle Flächen
                 "planty-icon.svg": "image/svg+xml", "planty-app-icon.svg": "image/svg+xml",
                 "planty-app-icon-180.png": "image/png", "planty-logo-quer.svg": "image/svg+xml",
                 "planty-logo-quer-hell.svg": "image/svg+xml"}
GITHUB_ZEICHEN = ('<svg viewBox="0 0 16 16" width="14" height="14" aria-hidden="true"><path fill="currentColor" d="M8 0C3.58 0 0 '
                  '3.58 0 8c0 3.54 2.29 6.53 5.47 7.59.4.07.55-.17.55-.38 0-.19-.01-.82-.01-1.49-2.01.37-2.53-.49-2.69-.94-.09-.23-.48'
                  '-.94-.82-1.13-.28-.15-.68-.52-.01-.53.63-.01 1.08.58 1.23.82.72 1.21 1.87.87 2.33.66.07-.52.28-.87.51-1.07-1.78-.2-3.64'
                  '-.89-3.64-3.95 0-.87.31-1.59.82-2.15-.08-.2-.36-1.02.08-2.12 0 0 .67-.21 2.2.82.64-.18 1.32-.27 2-.27.68 0 1.36.09 2 .27'
                  ' 1.53-1.04 2.2-.82 2.2-.82.44 1.1.16 1.92.08 2.12.51.56.82 1.27.82 2.15 0 3.07-1.87 3.75-3.65 3.95.29.25.54.73.54 1.48 0'
                  ' 1.07-.01 1.93-.01 2.2 0 .21.15.46.55.38A8.013 8.013 0 0016 8c0-4.42-3.58-8-8-8z"/></svg>')


def marke_html():
    return (f'<a class="repo" href="{REPO_URL}" target="_blank" rel="noopener noreferrer" title="{html.escape(T("marke.repo_titel"))}">'
            f'{GITHUB_ZEICHEN}<span>{T("marke.repo")}</span></a>'
            '<div class="marke" title="yingasamo &amp; Claude"><div class="koepfe">'
            '<img src="/marke/du.png" alt="yingasamo"><img src="/marke/claude.svg" alt="Claude"></div>'
            '<span class="vibe" role="img" aria-label="vibecoding is cool"></span></div>')


# ---------------------------------------------------------------- Hilfe
# Kleine ?-Knöpfe überall auf den Seiten öffnen ein Fenster mit der Hilfe zum Thema. Die Texte stehen in
# den Sprachpaketen (hilfe.<thema>.titel / .text). [[thema]] im Text wird zum Link auf ein anderes Thema.
HILFE_THEMEN = ["uebersicht", "werte", "protokoll", "warnung", "kamera_weg", "tagebuch", "grows", "alle",
                "einstellungen", "kamera", "pflanzen", "licht", "fotos", "bild", "belichtung", "bildwerte", "farbe",
                "experte", "aufbewahrung", "warnungen", "erkennung", "neu_messen", "telegram", "speicher", "zugang",
                "netz", "konten", "abschliessen", "umhaengen", "ausrichten", "livebild", "einrichten", "login", "flashen", "wlan", "werksreset", "update", "klima", "anzeige", "brand",
                "freecam", "hintergrund", "schaerfe", "profile"]


def hilfe_knopf(thema):
    return (f'<button type="button" class="hilfe-knopf" onclick="hilfe(\'{thema}\')" '
            f'title="{T("hilfe.knopf")}" aria-label="{T("hilfe.knopf")}">?</button>')


def hilfe_json(thema):
    def links(text):
        return re.sub(r"\[\[(\w+)(?:\|([^\]]+))?\]\]",
                      lambda m: (f'<a href="#" onclick="hilfe(\'{m.group(1)}\');return false">'
                                 + (m.group(2) or T(f"hilfe.{m.group(1)}.titel")) + "</a>")
                      if m.group(1) in HILFE_THEMEN else m.group(0), text)
    if thema in HILFE_THEMEN:
        return {"titel": T(f"hilfe.{thema}.titel"), "text": links(T(f"hilfe.{thema}.text"))}
    liste = "".join(f'<li><a href="#" onclick="hilfe(\'{t}\');return false">{T(f"hilfe.{t}.titel")}</a></li>'
                    for t in HILFE_THEMEN)
    return {"titel": T("hilfe.verzeichnis"), "text": f"<ul>{liste}</ul>"}


def hilfe_rahmen():
    """Das Hilfefenster (einmal pro Seite) und das Skript dazu."""
    return (f'<dialog id="hilfe-dlg" onclick="if(event.target==this)this.close()"><div class="hilfe-kopf">'
            f'<b id="hilfe-titel"></b><button type="button" onclick="this.closest(\'dialog\').close()" '
            f'title="{T("hilfe.schliessen")}">✕</button></div><div id="hilfe-text"></div>'
            f'<p class="klein" style="margin:10px 0 0"><a href="#" onclick="hilfe(\'index\');return false">📖 '
            f'{T("hilfe.verzeichnis")}</a></p></dialog>'
            '<script>function hilfe(t){var d=document.getElementById("hilfe-dlg");fetch("/hilfe?t="+encodeURIComponent(t))'
            '.then(function(r){return r.json()}).then(function(j){document.getElementById("hilfe-titel").textContent=j.titel;'
            'var x=document.getElementById("hilfe-text");x.innerHTML=j.text;x.scrollTop=0;if(!d.open)d.showModal()})}</script>')


# ---------------------------------------------------------------- Weboberfläche
HELL = ("--bg:#e4eedd;--karte:#f2f7ec;--text:#1d2a1d;--leise:#667;--linie:#d3dfca;--kopf:#2f5d34;"
        "--kopf2:#4f8a3c;--kopf-link:#d9efd9;--held1:#d6e8cb;--held2:#edf5e6;--chip:#e3edda;--akzent:#2f5d34;--punkt:#9cc79f;--plus:#23802f;--minus:#b3261e;"
        "--balken:#3f8f47;--balken-neg:#c0504d;--achse:#999;--feld:#f9fcf5;--schatten:#0002;--gefahr:#b3261e;--muster:#2f5d34")
DUNKEL = ("--bg:#111611;--karte:#1b221b;--text:#e2ece2;--leise:#9aa89a;--linie:#2c372c;--kopf:#1d3a21;"
          "--kopf2:#2c5a2a;--kopf-link:#b9e2bc;--held1:#1f3320;--held2:#1a231a;--chip:#243024;--akzent:#4f9a57;--punkt:#62a069;--plus:#72d27d;--minus:#ff8a80;"
          "--balken:#58b062;--balken-neg:#e07470;--achse:#5c6b5c;--feld:#232c23;--schatten:#0008;--gefahr:#d9534f;--muster:#8fbf93")
CSS = f"""
:root{{{HELL};color-scheme:light}}
html[data-thema=dunkel]{{{DUNKEL};color-scheme:dark}}
@media(prefers-color-scheme:dark){{html[data-thema=auto]{{{DUNKEL};color-scheme:dark}}}}
body{{font-family:system-ui,sans-serif;margin:0;background:var(--bg);color:var(--text)}}
header{{background:linear-gradient(120deg,var(--kopf),var(--kopf2));color:#fff;padding:12px 24px;display:flex;align-items:center;gap:8px 14px;flex-wrap:wrap;box-shadow:0 2px 8px var(--schatten)}}
header h1{{margin:0 10px 0 0;font-size:22px;letter-spacing:.2px}}
nav{{display:flex;gap:6px;flex-wrap:wrap;align-items:center;flex:1}}
nav>a,.dd>summary{{color:var(--kopf-link);text-decoration:none;padding:6px 12px;border-radius:999px;font-size:15px;white-space:nowrap;cursor:pointer;list-style:none;user-select:none}}
.dd>summary::-webkit-details-marker{{display:none}} .dd>summary::after{{content:" ▾";font-size:11px;opacity:.8}}
nav>a:hover,.dd>summary:hover,.dd[open]>summary{{background:#ffffff1f;color:#fff}} nav>a.aktiv,.dd>summary.aktiv{{background:#ffffff2e;color:#fff;font-weight:600}}
.dd{{position:relative}} .dd[data-dd=kamera_wahl]>summary{{color:#fff;font-weight:600;border:1px solid #ffffff40}}
.dd.rechts{{margin-left:auto}} .dd.rechts .dd-menue{{left:auto;right:0}}
.dd-menue{{position:absolute;top:calc(100% + 6px);left:0;z-index:60;min-width:230px;max-height:75vh;overflow:auto;background:var(--karte);color:var(--text);
border-radius:12px;padding:6px;box-shadow:0 8px 28px var(--schatten),0 0 0 1px var(--linie)}}
.dd-menue a,.dd-zeile{{display:flex;align-items:center;gap:8px;padding:8px 12px;border-radius:8px;color:var(--text);text-decoration:none;font-size:15px;white-space:nowrap;margin:0}}
.dd-menue a:hover{{background:var(--chip)}} .dd-menue a.aktiv{{background:var(--chip);font-weight:600}}
.dd-menue hr{{border:0;border-top:1px solid var(--linie);margin:5px 4px}}
.dd-menue select{{margin:0;flex:1;background:var(--feld);color:var(--text);border:1px solid var(--linie);border-radius:6px;padding:4px 6px}}
.dd-menue .hilfe-knopf{{margin:0}} .dd-abmelden{{width:100%;text-align:left;background:transparent;color:var(--text);border:0;padding:0;font:inherit;cursor:pointer}}
.dd-zeile:has(.dd-abmelden):hover{{background:var(--chip)}}
.suche{{position:relative;flex:0 1 260px;min-width:150px}}
.suche input{{width:100%;box-sizing:border-box;margin:0;padding:7px 12px;border-radius:999px;border:1px solid #ffffff40;background:#ffffff1f;color:#fff;font-size:15px}}
.suche input::placeholder{{color:var(--kopf-link);opacity:.85}} .suche input:focus{{outline:none;background:var(--karte);color:var(--text)}}
#suche-liste{{position:absolute;top:calc(100% + 6px);left:0;z-index:70;width:min(460px,92vw);max-height:70vh;overflow:auto;background:var(--karte);color:var(--text);
border-radius:12px;padding:6px;box-shadow:0 8px 28px var(--schatten),0 0 0 1px var(--linie)}}
#suche-liste a{{display:block;padding:8px 10px;border-radius:8px;color:var(--text);text-decoration:none}}
#suche-liste a.an,#suche-liste a:hover{{background:var(--chip)}} #suche-liste small{{display:block;color:var(--leise);font-size:12px}}
#suche-liste .gruppe{{font-size:12px;color:var(--leise);font-weight:600;padding:8px 10px 2px;text-transform:uppercase;letter-spacing:.4px}}
#suche-liste .leer{{padding:10px;color:var(--leise)}}
.kopf-rechts{{margin-left:auto}} .kopf-rechts select{{background:transparent;color:#fff;border:1px solid var(--kopf-link);border-radius:6px;padding:4px 6px}}
.gefunden{{animation:gefunden 2.4s ease-out}} @keyframes gefunden{{0%,40%{{box-shadow:0 0 0 4px var(--akzent)}}100%{{box-shadow:0 0 0 0 transparent}}}}
@media(max-width:760px){{header{{padding:10px 12px}} .suche{{flex:1 1 100%;order:9}} .dd-menue{{position:fixed;left:10px;right:10px;top:auto;min-width:0}}
.dd.rechts .dd-menue{{left:10px;right:10px}} #suche-liste{{width:auto;left:0;right:0}}}}
.kopf-rechts select option{{color:#000}}
main{{max-width:1150px;margin:auto;padding:20px;display:grid;grid-template-columns:minmax(0,1fr);gap:20px}}
.karte{{background:var(--karte);border-radius:14px;padding:20px;box-shadow:0 1px 3px var(--schatten),0 4px 14px #0000000a}}
.karte h3{{font-size:18px}}
.held{{background:linear-gradient(135deg,var(--held1),var(--held2));border-radius:18px;padding:22px 24px;box-shadow:0 1px 3px var(--schatten);
display:flex;gap:22px;align-items:center;flex-wrap:wrap}}
.held .text{{flex:1 1 320px;min-width:0}}
.held h2{{margin:2px 0 6px;font-size:30px;line-height:1.15}}
.held img{{width:190px;height:142px;object-fit:cover;border-radius:14px;box-shadow:0 2px 10px var(--schatten)}}
@media(max-width:600px){{.held img{{width:100%;height:auto}}}}
.oben{{font-size:13px;text-transform:uppercase;letter-spacing:1px;color:var(--leise);font-weight:600}}
.infos{{display:flex;gap:8px;flex-wrap:wrap;margin:8px 0 12px}}
.info{{background:var(--karte);border-radius:999px;padding:4px 12px;font-size:14px;box-shadow:0 1px 2px var(--schatten)}}
.chips{{display:flex;gap:10px;flex-wrap:wrap}}
.chip{{background:var(--karte);border-radius:12px;padding:8px 14px 8px 10px;border-left:5px solid var(--f);box-shadow:0 1px 2px var(--schatten)}}
.chip b{{display:block;font-size:16px}} .chip .klein{{font-size:12px}}
.mini .chip{{padding:5px 10px 5px 8px;border-left-width:4px;background:var(--chip);box-shadow:none}} .mini .chip b{{font-size:14px}}
.kacheln{{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:14px}}
.kachel{{background:var(--karte);border-radius:14px;padding:16px 18px;box-shadow:0 1px 3px var(--schatten);border-top:4px solid var(--akzent)}}
.kachel .titel{{font-size:14px;color:var(--leise);font-weight:600}}
.kamkarte{{transition:transform .15s,box-shadow .15s}} .kamkarte:hover{{transform:translateY(-2px);box-shadow:0 6px 20px var(--schatten)}}
.reihe{{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:14px}}
.zahl{{font-size:34px;font-weight:700}} .klein{{color:var(--leise);font-size:13px}}
.hilfe-knopf{{display:inline-flex;align-items:center;justify-content:center;width:19px;height:19px;padding:0;margin-left:6px;border-radius:50%;background:transparent;border:1.5px solid var(--leise);color:var(--leise);font-size:12px;font-weight:700;line-height:1;cursor:pointer;vertical-align:middle;flex:none}}
.hilfe-knopf:hover{{background:var(--akzent);border-color:var(--akzent);color:#fff}}
#hilfe-dlg{{max-width:640px;width:calc(100% - 40px);max-height:80vh;border:0;border-radius:12px;padding:18px 20px;background:var(--karte);color:var(--text);box-shadow:0 10px 40px var(--schatten)}}
#hilfe-dlg::backdrop{{background:#0006}} #hilfe-text{{max-height:60vh;overflow:auto;line-height:1.5}}
.hilfe-kopf{{display:flex;justify-content:space-between;align-items:center;font-size:18px;margin-bottom:8px}}
.hilfe-kopf button{{background:transparent;color:var(--text);border:0;font-size:18px;cursor:pointer;padding:2px 6px}}
.plus{{color:var(--plus)}} .minus{{color:var(--minus)}}
a{{color:var(--plus)}}
table{{border-collapse:collapse;width:100%}} td,th{{padding:6px 10px;border-bottom:1px solid var(--linie);text-align:right}} table.links td,table.links th{{text-align:left}}
td:first-child,th:first-child{{text-align:left}}
img.foto{{width:100%;border-radius:8px}}
.zwei{{display:grid;grid-template-columns:1fr 1fr;gap:20px}} @media(max-width:800px){{.zwei{{grid-template-columns:1fr}}}}
button,input[type=submit]{{background:var(--akzent);color:#fff;border:0;border-radius:6px;padding:8px 14px;cursor:pointer}}
button.gefahr{{background:var(--gefahr)}}
label{{display:block;margin:8px 0 2px;font-size:14px}}
input[type=text],input[type=number],input[type=password]{{width:100%;padding:6px;box-sizing:border-box;background:var(--feld);color:var(--text);border:1px solid var(--linie);border-radius:4px}}
fieldset{{border:1px solid var(--linie);border-radius:8px;margin:0 0 16px;padding:8px 16px 14px}}
legend{{font-weight:700;padding:0 6px}}
select{{padding:6px;background:var(--feld);color:var(--text);border:1px solid var(--linie);border-radius:4px}}
textarea,input[type=datetime-local],input[type=date]{{width:100%;padding:6px;box-sizing:border-box;background:var(--feld);color:var(--text);border:1px solid var(--linie);border-radius:4px;font:inherit}}
textarea{{min-height:110px;resize:vertical}}
.eintrag{{border-left:4px solid var(--linie);padding:8px 0 8px 12px;margin:10px 0}}
.eintrag.problem{{border-left-color:var(--gefahr)}} .eintrag.pflege{{border-left-color:#3b82c4}} .eintrag.beobachtung{{border-left-color:var(--kopf2)}}
.eintrag .text{{white-space:pre-wrap;overflow-wrap:anywhere;margin:4px 0}}
.tb-fotos{{display:flex;gap:8px;flex-wrap:wrap;margin-top:6px}} .tb-fotos img{{height:110px;border-radius:6px;display:block}}
.tb-tag{{margin:22px 0 4px;font-size:1.05em}}
.tb-knopf{{background:none;border:0;color:var(--leise);cursor:pointer;padding:0 6px;font-size:.9em;text-decoration:underline}}
.tb-filter button{{background:var(--chip);color:var(--text);border:1px solid var(--linie);margin:2px}} .tb-filter button.an{{background:var(--akzent);color:#fff}}
input[type=time]{{padding:6px;background:var(--feld);color:var(--text);border:1px solid var(--linie);border-radius:4px}}
pre{{font-size:12px;max-height:220px;overflow:auto;background:var(--bg);padding:8px}}
main{{padding-bottom:84px}}
.repo,.marke{{position:fixed;bottom:8px;z-index:5;background:var(--karte);box-shadow:0 1px 4px var(--schatten);opacity:.92}}
.repo{{left:10px;display:flex;gap:6px;align-items:center;font-size:12px;padding:5px 10px;border-radius:999px;color:var(--text);text-decoration:none}}
.repo:hover{{opacity:1;color:var(--akzent)}}
.marke{{right:10px;display:flex;flex-direction:column;align-items:center;gap:2px;padding:5px 8px 3px;border-radius:12px;pointer-events:none}}
.marke .koepfe{{display:flex}} .marke img{{width:24px;height:24px;border-radius:50%;border:2px solid var(--karte)}} .marke img+img{{margin-left:-7px}}
.marke .vibe{{display:block;width:90px;height:16px;background:var(--text);-webkit-mask:url(/marke/vibecoding.png) center/contain no-repeat;mask:url(/marke/vibecoding.png) center/contain no-repeat}}
svg .leise{{fill:var(--leise)}} svg .text{{fill:var(--text)}}
"""


SPRACH_JS = """<script>function spracheWechseln(c){fetch('/sprache',{method:'POST',
headers:{'Content-Type':'application/x-www-form-urlencoded'},body:'sprache='+encodeURIComponent(c)}).then(function(){
var p=location.pathname,e=p.split('/').pop(),z={telegram:'einstellungen',neuberechnen:'einstellungen',
speicher:'einstellungen',messbilder_loeschen:'einstellungen',netzwerk:'einstellungen',kamera_vertrauen:'einstellungen',hintergrund:'einstellungen',fortsetzen:'grows',grow_loeschen:'grows'}[e];
if(z)p=p.slice(0,-e.length)+z;if(p.indexOf('/konto')==0)p='/konto';location.href=p})}</script>"""


LOGO_CSS = """
.eigenlogo,.eigenlogo-vorschau{width:64px;height:64px;border-radius:50%;background:#fff;border:3px solid var(--karte);
 box-shadow:0 1px 6px var(--schatten);overflow:hidden;display:flex;align-items:center;justify-content:center;flex:none}
.eigenlogo{position:absolute;top:10px;left:12px;z-index:6}
.eigenlogo img,.eigenlogo-vorschau img{width:80%;height:80%;object-fit:contain}
.eigenlogo.eigen img,.eigenlogo-vorschau.eigen img{width:100%;height:100%;object-fit:cover}
.eigenlogo-vorschau{width:96px;height:96px;position:static}
body.mit-logo header{padding-left:96px}
h1 .titel-zeichen{height:1.35em;vertical-align:-.32em;margin-right:8px;border-radius:24%}
.login-logo{display:block;width:min(300px,80%);margin:4px auto 14px}
.login-logo.dunkel{display:none}
html[data-thema=dunkel] .login-logo.hell{display:none} html[data-thema=dunkel] .login-logo.dunkel{display:block}
@media(prefers-color-scheme:dark){html[data-thema=auto] .login-logo.hell{display:none} html[data-thema=auto] .login-logo.dunkel{display:block}}
@media(max-width:600px){.eigenlogo{width:46px;height:46px;top:7px;left:7px} body.mit-logo header{padding-left:64px}}
"""
KACHEL_CSS = (".kacheln{display:grid;grid-template-columns:repeat(auto-fill,minmax(180px,1fr));gap:12px;margin-bottom:16px}"
              ".kachel{display:flex;flex-direction:column;gap:4px;padding:14px;border-radius:12px;background:var(--karte);"
              "border:1px solid var(--linie);text-decoration:none;color:inherit;box-shadow:0 1px 4px var(--schatten)}"
              ".kachel:hover{border-color:var(--akzent);transform:translateY(-1px)}"
              ".kachel-symbol{font-size:28px;line-height:1}"
              # Reiter (Einstellungen, System): Reiter oben, darunter die Themen des Reiters als Sprungmarken
              ".reiter-kopf{padding-bottom:14px}.reiter-leiste{display:flex;gap:6px;flex-wrap:wrap;border-bottom:2px solid var(--linie);margin-bottom:12px}"
              ".reiter-knopf{padding:9px 16px;border-radius:10px 10px 0 0;color:var(--leise);text-decoration:none;font-weight:600;"
              "margin-bottom:-2px;border-bottom:3px solid transparent}"
              ".reiter-knopf:hover{color:var(--text);background:var(--chip)}"
              ".reiter-knopf.aktiv{color:var(--akzent);border-bottom-color:var(--akzent)}"
              ".themen{display:flex;gap:6px;flex-wrap:wrap}.themen[hidden]{display:none}"
              ".themen a{padding:5px 12px;border-radius:999px;background:var(--chip);color:var(--text);text-decoration:none;font-size:14px}"
              ".themen a:hover{background:var(--akzent);color:#fff}"
              ".formular-karte fieldset{border:0;padding:0;margin:0}.formular-karte legend{font-size:18px;font-weight:700;padding:0;margin-bottom:6px}"
              ".speichern-leiste{position:sticky;bottom:0;z-index:20;display:flex;justify-content:flex-end;align-items:center;gap:12px;"
              "padding:12px 20px;margin:0 -4px;background:var(--karte);border-radius:14px 14px 0 0;box-shadow:0 -4px 16px var(--schatten)}"
              ".speichern-leiste button{font-size:16px;padding:9px 22px}"
              ".meldung-karte{border-left:5px solid var(--akzent)}.system-verweis{text-align:center}"
              "[data-bereich]{scroll-margin-top:12px}[data-bereich]>.karte+.karte{margin-top:20px}")


def thema_wahl():
    return (f'<select id="thema" title="{T("kopf.darstellung")}" onchange="localStorage.setItem(\'planty-thema\',this.value);'
            f'document.documentElement.dataset.thema=this.value"><option value="auto">{T("kopf.thema_auto")}</option>'
            f'<option value="hell">{T("kopf.thema_hell")}</option><option value="dunkel">{T("kopf.thema_dunkel")}</option></select>')


# Hilfe zur gerade offenen Seite (im Menü „Hilfe“), je hervorgehobenem Menüpunkt
SEITEN_HILFE = {"start": "uebersicht", "tagebuch": "tagebuch", "klima": "klima", "grows": "grows", "alle": "alle",
                "einstellungen": "einstellungen", "system": "einstellungen", "konto": "konten"}


def menue_html(kam, aktiv, waechter):
    """Obere Leiste: Kamera-Wahl, Grow, Kamera, System und Konto als Klapp-Menüs, dazu die Suche.
    Ohne gewählte Kamera (Alle Kameras, System, Konto …) führen Grow/Kamera zur zuletzt besuchten Kamera."""
    e = html.escape
    kams = list(KAMERAS.values())
    knopf = {"uebersicht": hilfe_knopf("uebersicht"), "tagebuch": hilfe_knopf("tagebuch"), "klima": hilfe_knopf("klima"),
             "grows": hilfe_knopf("grows"), "alle": hilfe_knopf("alle"), "einstellungen": hilfe_knopf("einstellungen"),
             "konten": hilfe_knopf("konten")}
    basis = kam.basis if kam else (kams[0].basis if kams else "")

    def link(href, text, an=False, kamera=False):
        """kamera=True: Adresse unter der Kamera – ohne gewählte Kamera ersetzt das Skript sie durch die zuletzt besuchte."""
        extra = f' data-kam="{e(href)}"' if kamera and not kam else ""
        ziel = basis + href if kamera else href
        return f'<a href="{e(ziel)}"{extra}{" class=aktiv" if an else ""}>{text}</a>'

    def klapp(name, titel, eintraege, an=False, rechts=False):
        return (f'<details class="dd{" rechts" if rechts else ""}" data-dd="{name}"><summary{" class=aktiv" if an else ""}>'
                f'{titel}</summary><div class="dd-menue">{eintraege}</div></details>')

    teile = []
    frei = kam is not None and lade_config().get("modus") == "frei"
    # 1) Welche Kamera? – immer sichtbar, damit klar ist, wo man gerade ist
    liste = "".join(f'<a href="{k.basis}/"{" class=aktiv" if k is kam else ""}>'
                    f'{"📹" if kamera_modus(k) == "frei" else "📷"} {e(kamera_name(k))}</a>' for k in kams)
    liste += ("<hr>" if kams else "") + link("/", T("nav.alle"), aktiv == "alle")
    if not waechter:
        liste += link("/usb", T("nav.neue_kamera")) if kams else link("/einrichten", T("nav.einrichten"))
    titel = (f'{"📹" if frei else "📷"} {e(lade_config()["name"])}' if kam else T("nav.alle"))
    teile.append(klapp("kamera_wahl", titel, liste, an=not kam and aktiv == "alle"))
    if kams:
        # 2) Grow: alles rund um die Pflanzen dieser Kamera
        if frei:
            teile.append(link("/", T("nav.uebersicht"), aktiv == "start", kamera=True))
        else:
            eintraege = (link("/", T("nav.uebersicht"), aktiv == "start", kamera=True)
                         + link("/tagebuch", T("nav.tagebuch"), aktiv == "tagebuch", kamera=True)
                         + link("/klima", T("nav.klima"), aktiv == "klima", kamera=True)
                         + link("/substrat", T("nav.substrat"), aktiv == "substrat", kamera=True)
                         + link("/grows", T("nav.grows"), aktiv == "grows", kamera=True))
            if not waechter:
                eintraege += "<hr>" + link("/einstellungen#grow", T("nav.grow_einstellungen"), kamera=True)
            teile.append(klapp("grow", T("nav.grow"), eintraege, an=aktiv in ("start", "tagebuch", "klima", "substrat", "grows")))
        # 3) Kamera: das Gerät selbst
        if not waechter:
            eintraege = (link("/schaerfe", T("nav.livebild"), aktiv == "schaerfe", kamera=True)
                         + link("/einstellungen#kamera", T("nav.kamera_einstellungen"), kamera=True)
                         + link("/einstellungen#bild", T("nav.bild"), kamera=True)
                         + link("/einstellungen#puffer", T("nav.speicherkarte"), kamera=True)
                         + link("/einstellungen#firmware", T("nav.firmware"), kamera=True)
                         + link("/einstellungen#tauschen", T("nav.tauschen"), kamera=True))
            teile.append(klapp("kamera", T("nav.kamera"), eintraege, an=aktiv in ("einstellungen", "schaerfe")))
    # 4) System: gilt für ganz Planty
    if not waechter:
        eintraege = "".join(link(f"/system#{b}", T(f"nav.system_{b}"))
                            for b in SYSTEM_BEREICHE)
        if kams:
            eintraege += link("/profile", T("nav.profile"), kamera=True)
        eintraege += "<hr>" + link("/update", T("nav.update"), aktiv == "update") + link("/aenderungen", T("nav.protokoll"), aktiv == "aenderungen")
        teile.append(klapp("system", T("nav.system"), eintraege, an=aktiv in ("system", "update", "aenderungen")))
    # 5) Suche
    teile.append(f'<div class="suche"><input type="search" id="suche" autocomplete="off" placeholder="{e(T("suche.platzhalter"))}" '
                 f'aria-label="{e(T("suche.titel"))}"><div id="suche-liste" hidden></div></div>')
    # 6) Konto & Hilfe (rechts): Konto, Hilfe, Sprache, Hell/Dunkel, Abmelden
    k = _konto.get() or {}
    hilfe = SEITEN_HILFE.get(aktiv)
    eintraege = (link("/konto", T("nav.konto"), aktiv == "konto") + link("/faq", T("nav.faq"), aktiv == "faq")
                 + (f'<span class="dd-zeile">{knopf[hilfe]} {T("nav.hilfe_seite")}</span>' if hilfe else "")
                 + f'<a href="#" onclick="hilfe(\'index\');return false">{T("nav.hilfe")}</a><hr>')
    if len(sprachen()) > 1 and not waechter:       # Sprache gilt für alle – Einstellung
        optionen = "".join(f'<option value="{e(c)}"{" selected" if c == SPRACHE["code"] else ""}>{e(n)}</option>'
                           for c, n in sprachen())
        eintraege += (f'<label class="dd-zeile">🌐 <select id="sprache" title="{T("kopf.sprache")}" '
                      f'onchange="spracheWechseln(this.value)">{optionen}</select></label>' + SPRACH_JS)
    eintraege += (f'<label class="dd-zeile">🌓 {thema_wahl()}</label>'
                  f'<form method="post" action="/abmelden" class="dd-zeile"><button class="dd-abmelden">'
                  f'🚪 {T("zugang.abmelden")}</button></form>')
    teile.append(klapp("konto", f'{"👁" if waechter else "🛡"} {e(konto_name(k))}', eintraege,
                       an=aktiv in ("konto", "faq"), rechts=True))
    skript = (f'<script>(function(){{var b=localStorage.getItem("planty-kamera"),basen={json.dumps([x.basis for x in kams])};'
              + (f'localStorage.setItem("planty-kamera","{kam.basis}");' if kam else
                 'if(basen.indexOf(b)>=0)document.querySelectorAll("a[data-kam]").forEach(function(a){a.href=b+a.dataset.kam});')
              + MENUE_JS + '})()</script>' + suche_js())
    return '<nav>' + "".join(teile) + '</nav>' + skript


# Klapp-Menüs: immer nur eines offen, Klick daneben oder Esc schließt; Strg+K bzw. „/“ springt in die Suche
MENUE_JS = """var dds=document.querySelectorAll("details.dd");
dds.forEach(function(d){d.addEventListener("toggle",function(){if(d.open)dds.forEach(function(x){if(x!==d)x.open=false})})});
document.addEventListener("click",function(ev){dds.forEach(function(d){if(!d.contains(ev.target))d.open=false})});
document.addEventListener("keydown",function(ev){if(ev.key==="Escape")dds.forEach(function(d){d.open=false})});
document.querySelectorAll(".dd-menue a[href*='#']").forEach(function(a){a.addEventListener("click",function(){dds.forEach(function(d){d.open=false})})});"""


# ---------------------------------------------------------------- Suche (Feld oben in der Leiste, Strg+K)
class _FelderFinden(html.parser.HTMLParser):
    """Liest aus einer fertigen Seite alle Eingabefelder mit ihrer Beschriftung, dazu die Überschriften – je Thema
    (data-bereich). So landet jede neue Einstellung von selbst in der Suche, ohne Liste, die man pflegen muss."""
    LEER = {"input", "br", "img", "hr", "meta", "link", "source"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.stapel = []            # (tag, Thema, id)
        self.text = None            # Text der gerade offenen Beschriftung/Überschrift
        self.label_feld = None      # Feld innerhalb der offenen <label>
        self.letzte = ""            # Beschriftung vor dem nächsten Feld (<label>Titel</label><input …>)
        self.treffer = []           # ((Thema, Karten-id), Titel, Feldname oder "")

    def thema(self):
        """(Thema, id der nächsten umgebenden Karte mit id)"""
        return (next((t for _, t, _ in reversed(self.stapel) if t), ""),
                next((i for _, _, i in reversed(self.stapel) if i), ""))

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag not in self.LEER:
            self.stapel.append((tag, a.get("data-bereich") or "", a.get("id") or ""))
        if tag in ("label", "h3", "legend", "summary"):
            self.text, self.label_feld = [], None
        elif tag in ("input", "select", "textarea") and a.get("name") and a.get("type") not in ("hidden", "submit", "button", "file"):
            if self.text is not None and self.stapel and any(t == "label" for t, _, _ in self.stapel):
                self.label_feld = a["name"]
            elif self.letzte:
                self.treffer.append((self.thema(), self.letzte, a["name"]))
                self.letzte = ""

    def handle_endtag(self, tag):
        if tag in ("label", "h3", "legend", "summary") and self.text is not None:
            titel = re.sub(r"\s+", " ", "".join(self.text)).strip(" ?:")
            self.text = None
            if titel and tag == "label":
                if self.label_feld:
                    self.treffer.append((self.thema(), titel, self.label_feld))
                else:
                    self.letzte = titel
            elif titel:
                self.treffer.append((self.thema(), titel, ""))
        if tag not in self.LEER:
            while self.stapel:
                if self.stapel.pop()[0] == tag:
                    break

    def handle_data(self, data):
        if self.text is not None:
            self.text.append(data)


def felder_finden(seite_html):
    p = _FelderFinden()
    p.feed(seite_html.split("<main>", 1)[-1].split("</main>", 1)[0])
    return p.treffer


def suchindex():
    """Alles, was die Suche findet: Seiten, Einstellungen (jedes Feld), Kameras, Pflanzen, Grows, Tagebuch, Hilfe, FAQ.
    Je Eintrag: g = Gruppe, t = Titel, u = Adresse, s = wo (Unterzeile), w = weitere Suchwörter."""
    admin = ist_admin()
    liste, gesehen = [], set()

    def neu(gruppe, titel, url, wo="", worte=""):
        titel = re.sub(r"<[^>]+>", "", str(titel)).strip()
        if titel and (titel, url) not in gesehen:
            gesehen.add((titel, url))
            liste.append({"g": gruppe, "t": titel, "u": url, "s": wo, "w": re.sub(r"<[^>]+>", " ", str(worte))[:300]})

    def themen_eintraege(seite_html, basis, wo, themen):
        """Erst die Themen (Sprungmarken), dann jedes Feld und jede Überschrift der Seite. Gibt es einen Feldnamen
        mehrmals (z. B. je Kamera), springt der Treffer zur Karte bzw. zum Thema statt zu irgendeinem gleichnamigen Feld."""
        for th, sym in themen:
            neu(T("suche.g_einstellungen"), f"{sym} {T('kachel.' + th)}", f"{basis}#{th}", wo, T("kachel." + th + "_text"))
        treffer = felder_finden(seite_html)
        anzahl = {}
        for _, _, feld in treffer:
            anzahl[feld] = anzahl.get(feld, 0) + 1
        kamera_von = {f"warn-{k.id}": k for k in KAMERAS.values()}
        for (thema_name, karte), titel, feld in treffer:
            bereich = T("kachel." + thema_name) if thema_name in KACHEL_IDS else ""
            unter = [wo, bereich]
            if karte in kamera_von:                 # Warnungen einer bestimmten Kamera
                unter.append(kamera_name(kamera_von[karte]))
                ziel = feld if feld and anzahl[feld] == 1 else karte
            else:
                ziel = feld if feld and anzahl[feld] == 1 else (karte or thema_name)
            url = f"{basis}#{ziel}"
            if not feld and any(x["u"] == url for x in liste):
                continue                            # Überschrift eines Themas, das schon als Sprungmarke drin ist
            neu(T("suche.g_einstellungen"), titel, url, " › ".join(x for x in unter if x))

    alt = _aktuell.get()
    try:
        for k in KAMERAS.values():
            _aktuell.set(k)
            c = lade_config()
            name = c["name"]
            frei = c.get("modus") == "frei"
            neu(T("suche.g_kameras"), f'{"📹" if frei else "📷"} {name}', k.basis + "/", c["kamera_url"] if admin else "",
                " ".join(p["name"] for p in c["pflanzen"]))
            seiten = [("nav.uebersicht", "/")] + ([] if frei else [("nav.tagebuch", "/tagebuch"), ("nav.klima", "/klima"), ("nav.grows", "/grows")])
            if admin:
                seiten += [("nav.livebild", "/schaerfe"), ("nav.profile", "/profile")] + ([] if frei else [("anzeige.titel", "/anzeige")])
            for schluessel, pfad in seiten:
                neu(T("suche.g_seiten"), T(schluessel), k.basis + pfad, name)
            if not frei:
                for i, pf in enumerate(c["pflanzen"], 1):
                    neu(T("suche.g_pflanzen"), f'🌱 {pf["name"]}', k.basis + "/", f'{name} · {sorte_text(pf)}',
                        " ".join(str(pf.get(x, "")) for x in ("art", "sorte")))
                if c.get("grow_name"):
                    neu(T("suche.g_grows"), f'📦 {c["grow_name"]}', k.basis + "/", f'{name} · {T("grows.laeuft")}')
                for g in fruehere_grows():
                    neu(T("suche.g_grows"), f'📦 {g["name"]}', k.basis + "/grows", name)
                for e in lade_tagebuch():
                    text = e.get("text", "")
                    if text:
                        neu(T("suche.g_tagebuch"), f'📓 {text[:70]}{"…" if len(text) > 70 else ""}',
                            f'{k.basis}/tagebuch#e-{e["id"]}', f'{name} · {str(e.get("zeit", ""))[:10]}', text)
            if admin:
                themen_eintraege(seite_einstellungen(), k.basis + "/einstellungen", f"⚙ {name}",
                                 REITER_FREI if frei else REITER_GROW + REITER_KAMERA)
        if admin and KAMERAS:
            _aktuell.set(None)
            themen_eintraege(seite_system(), "/system", "⚙ " + T("nav.system"),
                             [x for b in SYSTEM_BEREICHE for x in SYSTEM_THEMEN[b]])
            for schluessel, pfad in (("nav.update", "/update"), ("nav.protokoll", "/aenderungen"), ("nav.neue_kamera", "/usb")):
                neu(T("suche.g_seiten"), T(schluessel), pfad)
    finally:
        _aktuell.set(alt)
    neu(T("suche.g_seiten"), T("nav.alle"), "/")
    neu(T("suche.g_seiten"), T("nav.konto"), "/konto")
    for k in FAQ_THEMEN:
        neu(T("suche.g_hilfe"), "❓ " + T(f"faq.{k}.frage"), f"/faq#{k}", T("nav.faq"), T(f"faq.{k}.antwort"))
    for k in HILFE_THEMEN:
        neu(T("suche.g_hilfe"), "📖 " + T(f"hilfe.{k}.titel"), f"#hilfe:{k}", T("nav.hilfe"), T(f"hilfe.{k}.text"))
    return liste


SUCHE_JS = """<script>(function(){
var feld=document.getElementById("suche"),box=document.getElementById("suche-liste");if(!feld)return;
var hier=(location.pathname.match(/^\\/k\\/[^\\/]+/)||[""])[0],index=null,laden=null,auswahl=0,treffer=[],T=""" + "__SUCHE_TEXTE__" + """;
function norm(s){return (s||"").toLowerCase().normalize("NFD").replace(/[\\u0300-\\u036f]/g,"").replace(/ß/g,"ss")}
function holen(){if(!laden)laden=fetch("/suche.json").then(function(r){return r.json()}).then(function(d){
  index=d.map(function(x){x.nt=norm(x.t);x.na=norm(x.s+" "+x.g+" "+x.w);return x});suchen()});return laden}
function wert(x,woerter){var p=0;for(var i=0;i<woerter.length;i++){var w=woerter[i],j=x.nt.indexOf(w);
  if(j===0)p+=10;else if(j>0)p+=(x.nt.charAt(j-1)===" "?7:5);else if(x.na.indexOf(w)>=0)p+=1;else return 0}
  return p+(x.g===T.g_einstellungen?0.5:0)+(hier&&x.u.indexOf(hier+"/")===0?0.3:0)}
function suchen(){var q=norm(feld.value).trim();if(!q){box.hidden=true;return}
  if(!index){box.replaceChildren(neu("div","leer",T.laedt));box.hidden=false;holen();return}
  var woerter=q.split(/\\s+/);treffer=index.map(function(x){return [wert(x,woerter),x]}).filter(function(a){return a[0]>0})
    .sort(function(a,b){return b[0]-a[0]}).slice(0,40).map(function(a){return a[1]});
  auswahl=0;zeichnen()}
function neu(tag,klasse,text){var e=document.createElement(tag);if(klasse)e.className=klasse;if(text)e.textContent=text;return e}
function zeichnen(){box.replaceChildren();box.hidden=false;
  if(!treffer.length){box.append(neu("div","leer",T.nichts));return}
  var gruppen=[],nach={};treffer.forEach(function(x){if(!nach[x.g]){nach[x.g]=[];gruppen.push(x.g)}nach[x.g].push(x)});
  var reihe=[];gruppen.forEach(function(g){box.append(neu("div","gruppe",g));nach[g].forEach(function(x){
    var a=neu("a",reihe.length===auswahl?"an":"",x.t);a.setAttribute("href",x.u);a.dataset.n=reihe.length;
    if(x.s)a.append(neu("small","",x.s));box.append(a);reihe.push(x)})});
  treffer=reihe}
function oeffnen(x){box.hidden=true;feld.blur();
  if(x.u.indexOf("#hilfe:")===0){hilfe(x.u.slice(7));return}
  var u=new URL(x.u,location.href);
  if(u.pathname===location.pathname&&u.hash){if(location.hash===u.hash)location.hash="";location.hash=u.hash}else location.href=x.u}
feld.addEventListener("focus",function(){holen();if(feld.value)suchen()});
feld.addEventListener("input",suchen);
feld.addEventListener("keydown",function(ev){
  if(ev.key==="ArrowDown"||ev.key==="ArrowUp"){ev.preventDefault();if(!treffer.length)return;
    auswahl=(auswahl+(ev.key==="ArrowDown"?1:-1)+treffer.length)%treffer.length;zeichnen();
    var a=box.querySelector("a.an");if(a)a.scrollIntoView({block:"nearest"})}
  else if(ev.key==="Enter"){ev.preventDefault();if(treffer[auswahl])oeffnen(treffer[auswahl])}
  else if(ev.key==="Escape"){feld.value="";box.hidden=true;feld.blur()}});
box.addEventListener("mousedown",function(ev){var a=ev.target.closest("a[data-n]");if(a){ev.preventDefault();oeffnen(treffer[+a.dataset.n])}});
feld.addEventListener("blur",function(){setTimeout(function(){box.hidden=true},150)});
document.addEventListener("keydown",function(ev){var t=ev.target.tagName;
  if(((ev.ctrlKey||ev.metaKey)&&ev.key.toLowerCase()==="k")||(ev.key==="/"&&!/INPUT|TEXTAREA|SELECT/.test(t)&&!ev.target.isContentEditable)){
    ev.preventDefault();feld.focus();feld.select()}});
})()</script>"""


def suche_js():
    texte = {"laedt": T("suche.laedt"), "nichts": T("suche.nichts"), "g_einstellungen": T("suche.g_einstellungen")}
    return SUCHE_JS.replace("__SUCHE_TEXTE__", json.dumps(texte, ensure_ascii=False).replace("</", "<\\/"))


# Fortschritt (Einbinden per USB, Kamera-Firmware …) ohne die ganze Seite neu zu laden: Planty fragt die Seite im
# Hintergrund ab und tauscht nur den Kasten mit dieser id aus. Solange er data-laeuft="1" hat, geht es weiter.
TEIL_JS = """<script>function plantyTeil(id,url,ms){setTimeout(function(){fetch(url,{cache:"no-store",credentials:"same-origin"})
.then(function(r){if(!r.ok)throw r.status;return r.text()}).then(function(t){var alt=document.getElementById(id);if(!alt)return;
var neu=new DOMParser().parseFromString(t,"text/html").getElementById(id);if(!neu)return;alt.replaceWith(neu);
if(neu.dataset.laeuft==="1")plantyTeil(id,url,ms)}).catch(function(){plantyTeil(id,url,Math.min(ms*2,15000))})},ms)}</script>"""


def teil_nachladen(element_id, url, ms):
    return f'<script>plantyTeil({json.dumps(element_id)},{json.dumps(url)},{int(ms)})</script>'


# Bild-Effekte wirken nur in der Anzeige: Planty legt sie als CSS-Filter über Fotos und Livebild. Die Kamera
# fotografiert immer ohne Effekt – Messung, Tagesfotos und Archiv bleiben unverfälscht.
EFFEKT_FILTER = {1: "invert(1)", 2: "grayscale(1)", 3: "sepia(1) saturate(4) hue-rotate(-40deg)",
                 4: "sepia(1) saturate(3) hue-rotate(55deg)", 5: "sepia(1) saturate(4) hue-rotate(170deg)", 6: "sepia(1)"}
EFFEKT_ZIELE = "img.foto,#live,#testbild"


def effekt_css(cfg):
    try:
        f = EFFEKT_FILTER.get(int(cfg.get("bild_effekt") or 0))
    except (TypeError, ValueError):
        f = None
    return f"<style>{EFFEKT_ZIELE}{{filter:{f}}}</style>" if f else ""


def seite(titel, inhalt, nachladen=False, hinweise=True, aktiv="", oeffentlich=False):
    """Gemeinsamer Rahmen aller Seiten inkl. Hell/Dunkel- und Sprachauswahl.
    Auf Kameraseiten bekommen alle Links/Formulare die Adresse der Kamera vorangestellt.
    aktiv: hervorgehobener Menüpunkt ("start", "einstellungen", "alle")."""
    sprachen_laden()
    # Alle 5 Min. neu laden – aber nicht, während jemand tippt, ein Klappmenü offen ist oder der Tab im Hintergrund liegt
    neu = ("<script>setInterval(function(){var a=document.activeElement;if(document.hidden||(a&&/^(INPUT|TEXTAREA|SELECT)$/"
           ".test(a.tagName))||document.querySelector('details[open]'))return;location.reload()},300000)</script>"
           if nachladen else "") + TEIL_JS
    kam = _aktuell.get()
    if not TLS["an"]:
        inhalt = f'<div class="karte" style="border:3px solid var(--gefahr)"><p>⚠ {T("zugang.tls_aus")}</p></div>' + inhalt
    waechter = not oeffentlich and not ist_admin()
    if kam and not oeffentlich:
        kc = lade_config()
        frei = kc.get("modus") == "frei"
        if hinweise:
            inhalt = (speicher_hinweis() + ausfall_hinweis() + (leer_hinweis() if frei else grow_hinweis() + pause_hinweis())
                      + warn_hinweis() + firmware_hinweis() + inhalt)
        # /usb, /wlan, /werksreset, /system und /konto gibt es nur einmal (nicht je Kamera): nicht mit dem Kamera-Präfix versehen
        # nur echte HTML-Attribute (mit Leerraum davor) – nicht location.href="/…" oder bild.src="/…" im JavaScript
        inhalt = re.sub(r'(?<=\s)(href|formaction|action|src)="/(?!/|usb\b|wlan\b|werksreset\b|hintergrund/|konto\b|fehlerbericht\b|update\b|sicherung\.zip|aenderungen\b|profil\b|logo/|marke/|faq\b|system\b|suche\b|kamera_verwalten\b|kamera_zuordnen\b|kamera_loeschen\b|planty_dienst\b|verbund\b|k/)', lambda m: f'{m.group(1)}="{kam.basis}/', inhalt)
        titel = f"{html.escape(kc['name'])} – {titel}"
        inhalt = effekt_css(kc) + inhalt
    elif hinweise and not oeffentlich:
        inhalt = speicher_hinweis() + inhalt
    menue = f'<div class="kopf-rechts">{thema_wahl()}</div>' if oeffentlich else menue_html(kam, aktiv, waechter)
    if waechter and aktiv != "konto":
        inhalt = nur_ansehen(inhalt)
    rahmen = logo_rahmen_html(oeffentlich)
    # Planty-Zeichen im Titel, wenn der Rahmen es nicht schon zeigt (aus oder eigenes Bild)
    titel_zeichen = ("" if rahmen and 'eigen"' not in rahmen.split(">")[0]
                     else '<img class="titel-zeichen" src="/marke/planty-app-icon.svg" alt="">')
    return f"""<!DOCTYPE html><html lang="{html.escape(SPRACHE["code"])}" data-thema="auto"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<script>document.documentElement.dataset.thema=localStorage.getItem("planty-thema")||"auto"</script>
<title>{titel}</title><link rel="icon" href="/marke/planty-app-icon.svg" type="image/svg+xml">
<link rel="apple-touch-icon" href="/marke/planty-app-icon-180.png">
<style>{CSS}{KACHEL_CSS}{LOGO_CSS}{hintergrund_css(oeffentlich)}</style></head><body{' class="mit-logo"' if rahmen else ''}>
{rahmen}<header><h1><a href="/" style="color:inherit;text-decoration:none">{titel_zeichen}Planty healthcare</a></h1>{menue}</header>
<script>var th=document.getElementById("thema");if(th)th.value=document.documentElement.dataset.thema</script>
<main>{inhalt}</main>{marke_html()}{hilfe_rahmen()}{neu}</body></html>"""


def kamera_modus(kam):
    token = _aktuell.set(kam)
    try:
        return lade_config().get("modus", "pflanzen")
    finally:
        _aktuell.reset(token)


def kamera_name(kam):
    """Name einer Kamera, auch wenn gerade eine andere (oder keine) gewählt ist."""
    token = _aktuell.set(kam)
    try:
        return lade_config()["name"]
    except Exception:
        return kam.id
    finally:
        _aktuell.reset(token)


def ausfall_hinweis():
    ausfall = kamera_ausfall()
    if not ausfall:
        return ""
    seit, minuten, fehler = ausfall
    c = lade_config()
    dauer = T("zeit.stunden", n=f"{minuten / 60:.1f}") if minuten >= 120 else T("zeit.minuten", n=f"{minuten:.0f}")
    kurl = html.escape(c["kamera_url"])
    return f"""<div class="karte" style="border:3px solid var(--gefahr)">
<h3 style="margin-top:0">{T("ausfall.titel", seit=f"{seit:%d.%m. %H:%M}", dauer=dauer)}{hilfe_knopf("kamera_weg")}</h3>
<p>{T("ausfall.text")}</p>
<p>{T("ausfall.pruefen", link=f'<code>{kurl}</code>')}</p>
<p class="klein">{T("ausfall.fehler")} {html.escape(fehler)}</p></div>"""


def leer_hinweis():
    """Platz ohne Kamera (sie wurde einem anderen Platz gegeben): Kamera hierher holen."""
    if lade_config()["kamera_url"]:
        return ""
    return f"""<div class="karte" style="border:3px solid var(--akzent)">
<h3 style="margin-top:0">{T("zuordnen.leer_titel")}</h3><p>{T("zuordnen.leer_text")}</p>
<p><a href="/kamera_verwalten?kamera={urllib.parse.quote(P().id)}"><button type="button">🔀 {T("zuordnen.holen_titel")}</button></a></p></div>"""


def grow_hinweis():
    """Hinweis oben: kein Grow, Einrichtung fast fertig oder Lichtplan fehlt."""
    c = lade_config()
    if not c["kamera_url"]:
        return leer_hinweis()
    if c["grow_laeuft"]:
        if licht_plan(c) or c.get("licht_art", "kunstlicht") != "kunstlicht":
            return ""
        return f"""<div class="karte" style="border:3px solid #e69500">
<h3 style="margin-top:0">{T("hinweis.lichtplan.titel")}</h3>
<p>{T("hinweis.lichtplan.text")}</p></div>"""
    if c["einrichtung"]:
        return f"""<div class="karte" style="border:3px solid var(--akzent)">
<h3 style="margin-top:0">{T("hinweis.markieren.titel")}</h3>
<p>{T("hinweis.markieren.text")}</p><p><a href="/ausrichten"><button type="button">{T("hinweis.markieren.knopf")}</button></a></p></div>"""
    verwalten = f"/kamera_verwalten?kamera={urllib.parse.quote(P().id)}"
    return f"""<div class="karte" style="border:3px solid var(--akzent)">
<h3 style="margin-top:0">{T("hinweis.kein_grow.titel")}</h3>
<p>{T("hinweis.kein_grow.text")}</p>
<p><a href="/einrichten"><button type="button">{T("hinweis.kein_grow.knopf")}</button></a>
<a href="{verwalten}"><button type="button">🔀 {T("zuordnen.frei_knopf")}</button></a></p></div>"""


def warnung_texte(w):
    """(Titel, Text) einer Warnung in der gewählten Sprache (ältere Einträge: so wie gespeichert)."""
    if w.get("schluessel"):
        werte = w.get("werte") or {}
        return T(w["schluessel"] + ".titel", **werte), T(w["schluessel"] + ".text", **werte)
    return w.get("titel", ""), w.get("text", "")


def warn_hinweis():
    offen = offene_warnungen()
    if not offen:
        return ""
    teile = []
    for w in reversed(offen):
        titel, text = warnung_texte(w)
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
                            f'<button class="gefahr">{T("warnung.nicht_werten")}</button></form> ')
        teile.append(f"""<div class="karte" style="border:3px solid #e69500;overflow:auto">{foto}
<h3 style="margin-top:0">⚠ {html.escape(titel)}{hilfe_knopf("warnung")}</h3>
<p>{html.escape(text)}</p>
<p class="klein">{w["zeit"].replace("T", " ")[:16]}</p>
{nicht_werten}<form method="post" action="/warnung/ok" style="margin:0;display:inline">
<input type="hidden" name="id" value="{w["id"]}"><button>{T("warnung.ok")}</button></form></div>""")
    return "".join(teile)


def pause_hinweis():
    pause = pause_info()
    if not pause:
        return ""
    seit = datetime.fromisoformat(pause["seit"])
    ende = datetime.fromisoformat(pause.get("eingebunden") or pause["seit"]) + timedelta(minutes=PAUSE_MAX_MIN)
    if pause.get("tausch"):
        titel = T("pause.tausch_titel", seit=f"{seit:%H:%M}")
        text = (f'<p>{T("pause.tausch_text")}</p><p><a href="/usb?kamera={html.escape(P().id)}"><button type="button">'
                f'🔌 {T("pause.tausch_usb")}</button></a> <a href="/kamera_verwalten?kamera={urllib.parse.quote(P().id)}">'
                f'<button type="button">🔀 {T("zuordnen.holen_titel")}</button></a></p>')
        auto = T("pause.automatisch", ende=f"{ende:%H:%M}") if pause.get("eingebunden") else T("pause.tausch_wartet")
    else:
        titel = T("pause.titel", seit=f"{seit:%H:%M}")
        text = f'<p>{T("pause.text", n=SERIE)}</p>'
        auto = T("pause.automatisch", ende=f"{ende:%H:%M}")
    return f"""<div class="karte" style="border:3px solid var(--gefahr)">
<h3 style="margin-top:0">{titel}{hilfe_knopf("umhaengen")}</h3>
{text}{live_html()}
<p><a href="/ausrichten"><button type="button">{T("pause.fertig")}</button></a></p>
<form method="post" action="/umhaengen/abbrechen" style="margin:0"
 onsubmit="return confirm({html.escape(json.dumps(T("pause.abbrechen_frage")))})">
<button class="gefahr">{T("pause.abbrechen")}</button>
<span class="klein">{auto}</span></form>
</div>"""


def svg_diagramme(tage, messungen, infos=()):
    """Blattfläche aller Pflanzen zusammen (Messpunkte + Tagesmedian) und Wachstum/Tag."""
    punkte = [(datetime.fromisoformat(m["zeit"]), m["wert"]) for m in messungen if m["zaehlt"]]
    if not punkte:
        return f"<p>{T('start.keine_messungen')}</p>"
    serie_ = {"name": "", "farbe": "var(--akzent)", "punkt": "var(--punkt)", "punkte": punkte, "tage": tage}
    return svg_flaeche([serie_], infos, T("diagramm.blattflaeche")) + svg_wachstum(tage)


def svg_flaeche(serien, infos, titel):
    """Liniendiagramm über die Zeit: Punkte = Einzelfotos, Linie = Tagesmedian, je Serie eine Farbe."""
    W, H, L, R, O, U = 1060, 260, 55, 15, 15, 30
    pw, ph = W - L - R, H - O - U
    alle = [p for s in serien for p in s["punkte"]]
    if not alle:
        return ""
    t0, t1 = min(p[0] for p in alle), max(p[0] for p in alle)
    span = max(1, (t1 - t0).total_seconds())
    ymax = max(p[1] for p in alle) * 1.1 or 1

    def X(t):
        return L + (t - t0).total_seconds() / span * pw

    def Y(v):
        return O + ph - v / ymax * ph

    teile = [f'<svg viewBox="0 0 {W} {H}" width="100%" style="font-size:11px">']
    for k in range(5):
        v = ymax * k / 4
        teile.append(f'<line x1="{L}" x2="{W-R}" y1="{Y(v):.1f}" y2="{Y(v):.1f}" style="stroke:var(--linie)"/>'
                     f'<text x="{L-6}" y="{Y(v)+4:.1f}" text-anchor="end" class="leise">{v:.1f}%</text>')
    for info in infos[1:]:      # Kamera umgehängt: gestrichelte Linie
        x = X(datetime.fromisoformat(info["seit"]))
        if L <= x <= W - R:
            notiz = " – " + html.escape(info["notiz"]) if info["notiz"] else ""
            teile.append(f'<line x1="{x:.1f}" x2="{x:.1f}" y1="{O}" y2="{O+ph}" style="stroke:var(--leise)" '
                         f'stroke-dasharray="4 4"><title>{T("diagramm.umgehaengt")} {info["seit"].replace("T", " ")}'
                         f'{notiz}</title></line>'
                         + (f'<text x="{x+4:.1f}" y="{O+12}" class="leise">📷 {info["nr"]}</text>' if x < W - R - 40 else
                            f'<text x="{x-4:.1f}" y="{O+12}" text-anchor="end" class="leise">📷 {info["nr"]}</text>'))
    for s in serien:
        for t, v in s["punkte"]:
            teile.append(f'<circle cx="{X(t):.1f}" cy="{Y(v):.1f}" r="2" style="fill:{s["punkt"]}"/>')
        med = [(datetime.fromisoformat(t["tag"] + "T12:00:00"), t["flaeche"]) for t in s["tage"]]
        if len(med) > 1:
            teile.append(f'<polyline fill="none" style="stroke:{s["farbe"]}" stroke-width="2.5" points="' +
                         " ".join(f"{X(t):.1f},{Y(v):.1f}" for t, v in med) + '"/>')
    tage = sorted({t["tag"] for s in serien for t in s["tage"]})
    for tag in tage[::max(1, len(tage) // 12)]:
        x = X(datetime.fromisoformat(tag + "T12:00:00"))
        if L <= x <= W - R:
            teile.append(f'<text x="{x:.1f}" y="{H-8}" text-anchor="middle" class="leise">{tag[5:]}</text>')
    legende = "".join(f'<tspan style="fill:{s["farbe"]}"> ● {html.escape(s["name"])}</tspan>' for s in serien if s["name"])
    beschriftung = (T("diagramm.legende_umgehaengt", titel=titel) if len(infos) > 1
                    else T("diagramm.legende", titel=titel))
    teile.append(f'<text x="{L}" y="{O-3}" class="leise">{beschriftung}{legende}</text></svg>')
    return "".join(teile)


def svg_wachstum(tage):
    """Wachstum pro Tag als Balken."""
    W, H, L, R, O, U = 1060, 260, 55, 15, 15, 30
    ph, pw = H - O - U, W - L - R
    wt = [t for t in tage if t["wachstum"] is not None]
    if not wt:
        return ""
    oben = max(0, max(t["wachstum"] for t in wt)) * 1.15
    unten = min(0, min(t["wachstum"] for t in wt)) * 1.15
    bereich = (oben - unten) or 1
    null = O + oben / bereich * ph
    bw = pw / len(wt)
    teile = [f'<svg viewBox="0 0 {W} {H}" width="100%" style="font-size:11px">',
             f'<line x1="{L}" x2="{W-R}" y1="{null:.1f}" y2="{null:.1f}" style="stroke:var(--achse)"/>']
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
    teile.append(f'<text x="{L}" y="{O-3}" class="leise">{T("diagramm.wachstum")}</text></svg>')
    return "".join(teile)


def durchschnitt(tage):
    """(Ø Wachstum pro Tag, Gesamtwachstum) in % seit dem ersten Tag, oder (None, None)."""
    if len(tage) < 2 or tage[0]["flaeche"] <= 0:
        return None, None
    n = (date.fromisoformat(tage[-1]["tag"]) - date.fromisoformat(tage[0]["tag"])).days
    q = tage[-1]["flaeche"] / tage[0]["flaeche"]
    return (q ** (1 / n) - 1) * 100, (q - 1) * 100


def licht_jetzt(cfg, jetzt=None):
    """Kurzer Text, ob gerade Licht ist – nach dem Lichtplan."""
    plan = licht_plan(cfg)
    if not plan:
        art = cfg.get("licht_art", "kunstlicht")
        s = sonnenzeiten(cfg)
        if s is not None:
            return "☀ " + sonne_text(s)
        return {"tageslicht": T("licht.jetzt_tageslicht"), "beides": T("licht.jetzt_beides")}.get(art, T("licht.fehlt"))
    an, aus = plan
    if an == aus:
        return T("licht.dauer")
    jetzt = jetzt or datetime.now()
    m = jetzt.hour * 60 + jetzt.minute
    z = lambda v: f"{v // 60:02d}:{v % 60:02d}"
    hell = an <= m < aus if an < aus else (m >= an or m < aus)
    return T("licht.ist_an", aus=z(aus)) if hell else T("licht.ist_aus", an=z(an))


def grow_tag(cfg, messungen):
    """(Tag-Nummer, Startdatum) des laufenden Grows, Tag 1 = Starttag (bzw. Tag der Aussaat)."""
    start = cfg.get("grow_start") or (messungen[0]["zeit"] if messungen else "")
    d, _ = grow_beginn(cfg["pflanzen"], start)
    if not d:
        return None, None
    return (date.today() - d).days + 1, d


def pflanzen_chips(cfg, messungen, tage, mini=False):
    """Namensschilder der Pflanzen in ihrer Farbe, mit Blattfläche und Wachstum von heute."""
    n = len(cfg["pflanzen"])
    if n == 1:
        h = tage[-1] if tage and tage[-1]["laeuft"] else None
        werte = [(cfg["pflanzen"][0]["name"], pflanzen_farbe(1), h, "")]
    else:
        werte = []
        for name, farbe, t, st, art in pflanzen_status(cfg, messungen):
            h = t[-1] if t and t[-1]["laeuft"] else None
            werte.append((name, farbe, h, "" if art == "einzeln" else st))
    teile = []
    for i, (name, farbe, h, st) in enumerate(werte):
        hk = herkunft_text(cfg["pflanzen"][i].get("herkunft", ""))
        if hk:
            name = f"{name} · {hk}"
        zeile = html.escape(sorte_text(cfg["pflanzen"][i])) + "<br>"
        zeile += (f'{h["flaeche"]:.2f} % · {pct(h["wachstum"])}' if h else T("chip.kein_wert"))
        if st:
            zeile += f'<br>{html.escape(st)}'
        teile.append(f'<div class="chip" style="--f:{farbe}"><b>🌱 {html.escape(name)}</b>'
                     f'<span class="klein">{zeile}</span></div>')
    return f'<div class="chips{" mini" if mini else ""}">{"".join(teile)}</div>'


def herkunft_text(h, leer=False):
    """„🌰 Samen“, „✂️ Steckling“ – keine Angabe: "" (bzw. „–“ in der Auswahl)."""
    if h == "samen":
        return T("herkunft.samen")
    if h == "steckling":
        return T("herkunft.steckling")
    return T("herkunft.leer") if leer else ""


def ist_cannabis(art):
    return (art or ART_STANDARD).strip().lower() in CANNABIS_NAMEN


def typ_text(typ, leer=False):
    if typ == "photo":
        return T("typ.photo")
    if typ == "auto":
        return T("typ.auto")
    return T("typ.leer") if leer else ""


def sorte_text(pflanze):
    """„Cannabis (Autoflower) · AK-48 Auto (Zamnesia)“ – ohne eingetragene Art: Cannabis."""
    art = pflanze.get("art") or ART_STANDARD
    typ = typ_text(pflanze.get("typ", "")) if ist_cannabis(art) else ""
    return " · ".join(filter(None, (f"{art} ({typ})" if typ else art, pflanze.get("sorte", ""))))


def keim_datum(pflanzen):
    """Frühestes Saatdatum der Samen-Pflanzen (date) oder None."""
    daten = []
    for p in pflanzen:
        if p.get("herkunft") == "samen" and p.get("keimung"):
            try:
                daten.append(date.fromisoformat(p["keimung"]))
            except ValueError:
                pass
    return min(daten) if daten else None


def grow_beginn(pflanzen, kamera_start):
    """(Grow-Beginn, Kamera-Beginn) als date. Vorgekeimte Samen verschieben den Beginn nach vorn;
    die Tage dazwischen sind die Keimphase (außerhalb der Kamera)."""
    try:
        kamera = datetime.fromisoformat(kamera_start).date() if kamera_start else None
    except ValueError:
        kamera = None
    keim = keim_datum(pflanzen)
    beginn = min(x for x in (kamera, keim) if x) if (kamera or keim) else None
    return beginn, kamera


def standort_text(cfg):
    """z. B. „🏠 Innen · 💡 Kunstlicht“."""
    s = {"aussen": T("anzeige.aussen"), "gewaechshaus": T("anzeige.gewaechshaus")}.get(cfg.get("standort"), T("anzeige.innen"))
    art = cfg.get("licht_art") or "kunstlicht"
    a = {"tageslicht": T("anzeige.tageslicht"), "beides": T("anzeige.beides")}.get(art, T("anzeige.kunstlicht"))
    return f"{s} · {a}"


def lampe_text(cfg):
    if cfg.get("lampe") and cfg.get("licht_art") != "tageslicht":
        return T("anzeige.lampe", lampe=cfg["lampe"])
    return ""


def wachstum_titel(tag):
    """„Wachstum heute“ – oder das Datum, wenn heute noch kein Wert da ist (z. B. Kamera aus)."""
    if not tag or tag["laeuft"]:
        return T("start.wachstum_heute")
    return T("start.wachstum_am", datum=f"{tag['tag'][8:10]}.{tag['tag'][5:7]}.")


def pct(v):
    if v is None:
        return "–"
    return f'<span class="{"plus" if v >= 0 else "minus"}">{v:+.1f} %</span>'


def pflanzen_status(cfg, messungen):
    """Je Pflanze: (Name, Farbe, Tageswerte, Status-Text, Art) – Status aus dem letzten hellen Foto.
    Art: "keine" (noch keine Messung), "verbunden", "fehlt" (Markierung findet nichts), "einzeln"."""
    letzte = next((m for m in reversed(messungen) if m["zaehlt"]), None)
    gruppen = [g.split("+") for g in (letzte or {}).get("verbunden", "").split(",") if g]
    namen = [p["name"] for p in cfg["pflanzen"]]
    erg = []
    for i, name in enumerate(namen):
        nr = str(i + 1)
        gruppe = next((g for g in gruppen if nr in g), None)
        if letzte is None:
            art, status = "keine", T("status.keine_messung")
        elif gruppe:
            art = "verbunden"
            andere = [namen[int(g) - 1] for g in gruppe if g != nr]
            status = (T("status.verbunden", mit=T("wort.und").join(andere)) if len(andere) <= 3
                      else T("status.verbunden_viele", n=len(andere)))
        elif i >= len(letzte["werte"]) or letzte["werte"][i] is None:
            art, status = "fehlt", T("status.nicht_gefunden")
        else:
            art, status = "einzeln", T("status.einzeln")
        erg.append((name, pflanzen_farbe(i + 1), tageswerte(messungen, pflanzen_wert(i)), status, art))
    return erg


# ---------------------------------------------------------------- Pflanzenprofile
# Ein Profil = Name, weitere Namen (für die automatische Zuordnung über die Pflanzenart), Phasen mit Richtwerten
# (VPD, Temperatur, rLF), je Phase wahlweise eigene Nachtwerte ("nacht") und empfohlene Lichtstunden ("licht"),
# fürs ganze Profil wahlweise eine Kälte- und Hitzegrenze (Warnung, drinnen wie draußen). Eingebaut: Cannabis (PHASEN_ZIEL). Eigene und geänderte Profile liegen als JSON in
# PROFIL_ORDNER (gilt für alle Kameras); eine Datei mit der id eines eingebauten Profils ersetzt dieses.
PROFIL_ORDNER = DATENORT / "pflanzenprofile"
# Mit Planty ausgelieferte Profile (wie Cannabis eingebaut): eine JSON-Datei je Profil, Texte je Sprache unter
# "uebersetzungen" (fehlt die Sprache, gilt Englisch, sonst Deutsch)
PROFIL_EINGEBAUT_ORDNER = BASIS / "pflanzenprofile_eingebaut"
PROFIL_KERN = ("id", "name", "namen", "beschreibung", "kaelte", "hitze", "phasen")
PROFIL_FORMAT = 2                      # 2: Nachtwerte, Lichtstunden, Kälte-/Hitzegrenze (Format 1 wird weiter gelesen)
PROFIL_ID = re.compile(r"[a-z0-9][a-z0-9_-]{0,39}")
PROFIL_GRENZEN = {"vpd": (0.0, 5.0), "temp": (-10.0, 50.0), "rlf": (1.0, 100.0)}
PROFIL_LICHT = (0.0, 24.0)
PROFIL_KAELTE = (-10.0, 30.0)
PROFIL_HITZE = (15.0, 50.0)
PROFIL_MAX_PHASEN = 20
PROFIL_MAX_DATEI = 100_000


def profil_slug(text, vergeben=()):
    """„Frühe Blüte“ → „fruehe-bluete“, eindeutig gegenüber vergeben."""
    t = text.strip().lower()
    for a, b in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("ß", "ss")):
        t = t.replace(a, b)
    t = re.sub(r"[^a-z0-9]+", "-", t).strip("-")[:36] or "profil"
    neu, n = t, 2
    while neu in vergeben:
        neu, n = f"{t}-{n}", n + 1
    return neu


def profil_eingebaut():
    return {"id": "cannabis", "name": "Cannabis", "namen": list(CANNABIS_NAMEN),
            "beschreibung": T("pp.cannabis_text"), "eingebaut": True, **CANNABIS_GRENZEN,
            "phasen": [{"id": p, "name": T("klima.phase_" + p), **{k: list(v) for k, v in PHASEN_ZIEL[p].items()},
                        "nacht": {k: list(v) for k, v in PHASEN_NACHT[p].items()}}
                       for p in PHASEN]}


def profil_zahl(x):
    v = float(str(x).replace(",", "."))
    if not math.isfinite(v):
        raise ValueError
    return v


def profil_bereiche(quelle, pname):
    """{"vpd": [von, bis], "temp": …, "rlf": …} aus einer Phase (oder ihren Nachtwerten), geprüft."""
    if not isinstance(quelle, dict):
        raise ValueError(T("pp.fehler_format"))
    neu = {}
    for k, (unten, oben) in PROFIL_GRENZEN.items():
        try:
            von, bis = (profil_zahl(x) for x in quelle.get(k))
        except (TypeError, ValueError):
            raise ValueError(T("pp.fehler_zahl", phase=pname)) from None
        if not unten <= von <= bis <= oben:
            raise ValueError(T("pp.fehler_bereich", phase=pname, wert=T("pp.wert_" + k),
                               von=f"{unten:g}", bis=f"{oben:g}"))
        neu[k] = [round(von, 2), round(bis, 2)]
    return neu


def profil_pruefen(d):
    """Eingelesenes Profil (Datei, Import, Editor) prüfen und bereinigen – ValueError mit verständlichem Text."""
    if not isinstance(d, dict):
        raise ValueError(T("pp.fehler_format"))
    name = str(d.get("name", "")).strip()[:60]
    if not name:
        raise ValueError(T("pp.fehler_name"))
    pid = str(d.get("id", "")).strip().lower()
    if not PROFIL_ID.fullmatch(pid):
        pid = profil_slug(name)
    namen = d.get("namen", [])
    if isinstance(namen, str):
        namen = namen.split(",")
    if not isinstance(namen, list):
        raise ValueError(T("pp.fehler_format"))
    namen = list(dict.fromkeys(n for n in (str(x).strip().lower()[:40] for x in [name] + namen[:30]) if n))
    phasen_roh = d.get("phasen", [])
    if not isinstance(phasen_roh, list) or not 1 <= len(phasen_roh) <= PROFIL_MAX_PHASEN:
        raise ValueError(T("pp.fehler_phasen", n=PROFIL_MAX_PHASEN))
    phasen, ids = [], set()
    for ph in phasen_roh:
        if not isinstance(ph, dict):
            raise ValueError(T("pp.fehler_format"))
        pname = str(ph.get("name", "")).strip()[:40]
        if not pname:
            raise ValueError(T("pp.fehler_phase_name"))
        phid = str(ph.get("id", "")).strip().lower()
        if not PROFIL_ID.fullmatch(phid) or phid in ids:
            phid = profil_slug(pname, ids)
        ids.add(phid)
        neu = {"id": phid, "name": pname, **profil_bereiche(ph, pname)}
        if ph.get("nacht"):
            neu["nacht"] = profil_bereiche(ph["nacht"], f'{pname} ({T("pp.nacht")})')
        licht = ph.get("licht")
        if licht not in (None, "", []):
            try:
                von, bis = (profil_zahl(x) for x in licht)
            except (TypeError, ValueError):
                raise ValueError(T("pp.fehler_licht", phase=pname)) from None
            if not PROFIL_LICHT[0] <= von <= bis <= PROFIL_LICHT[1]:
                raise ValueError(T("pp.fehler_licht", phase=pname))
            neu["licht"] = [round(von, 2), round(bis, 2)]
        phasen.append(neu)
    erg = {"id": pid, "name": name, "namen": namen, "beschreibung": str(d.get("beschreibung", "")).strip()[:500]}
    for k, (unten, oben) in (("kaelte", PROFIL_KAELTE), ("hitze", PROFIL_HITZE)):
        v = d.get(k)
        if v in (None, ""):
            continue
        try:
            v = profil_zahl(v)
        except (TypeError, ValueError):
            v = None
        if v is None or not unten <= v <= oben:
            raise ValueError(T("pp.fehler_grenze", kv=f"{PROFIL_KAELTE[0]:g}", kb=f"{PROFIL_KAELTE[1]:g}",
                               hv=f"{PROFIL_HITZE[0]:g}", hb=f"{PROFIL_HITZE[1]:g}"))
        erg[k] = round(v, 1)
    if "kaelte" in erg and "hitze" in erg and erg["kaelte"] >= erg["hitze"]:
        raise ValueError(T("pp.fehler_grenze", kv=f"{PROFIL_KAELTE[0]:g}", kb=f"{PROFIL_KAELTE[1]:g}",
                           hv=f"{PROFIL_HITZE[0]:g}", hb=f"{PROFIL_HITZE[1]:g}"))
    erg["phasen"] = phasen
    return erg


def profile_mitgeliefert():
    """Profile aus PROFIL_EINGEBAUT_ORDNER, in der eingestellten Sprache. "_vergleich": dieselben Werte in allen
    Sprachen – eine unveränderte Kopie (z. B. früher importiert) gilt so nicht als „geändert“."""
    erg = []
    if not PROFIL_EINGEBAUT_ORDNER.is_dir():
        return erg
    code = SPRACHE["code"]
    for datei in sorted(PROFIL_EINGEBAUT_ORDNER.glob("*.json")):
        try:
            roh = json.loads(datei.read_text(encoding="utf-8"))
            uebers = roh.get("uebersetzungen") if isinstance(roh.get("uebersetzungen"), dict) else {}
            fassungen = {"de": roh}
            for c, u in uebers.items():
                if isinstance(u, dict):
                    namen_ph = u.get("phasen") if isinstance(u.get("phasen"), dict) else {}
                    fassungen[c] = {**roh, "name": u.get("name", roh.get("name")),
                                    "beschreibung": u.get("beschreibung", roh.get("beschreibung", "")),
                                    "phasen": [{**ph, "name": namen_ph.get(ph.get("id"), ph.get("name"))}
                                               for ph in roh.get("phasen", [])]}
            geprueft = {c: profil_pruefen(f) for c, f in fassungen.items()}
        except (OSError, ValueError, AttributeError, TypeError) as e:
            melde(f"Eingebautes Pflanzenprofil {datei.name} übersprungen: {e}")
            continue
        p = dict(geprueft.get(code) or geprueft.get("en") or geprueft["de"])
        if p["id"] != datei.stem:
            continue
        p.update(eingebaut=True, _vergleich=[profil_kern(x) for x in geprueft.values()])
        erg.append(p)
    return erg


def profil_kern(p):
    return {k: p[k] for k in PROFIL_KERN if k in p}


def lade_profile():
    """{id: Profil} – eingebaute zuerst (Cannabis, dann PROFIL_EINGEBAUT_ORDNER), dann eigene (gleiche id = eingebautes
    geändert, "geaendert": True; eine unveränderte Kopie wird übergangen)."""
    alle = {p["id"]: p for p in [profil_eingebaut()] + profile_mitgeliefert()}
    if PROFIL_ORDNER.is_dir():
        for datei in sorted(PROFIL_ORDNER.glob("*.json")):
            try:
                p = profil_pruefen(json.loads(datei.read_text(encoding="utf-8")))
            except (OSError, ValueError) as e:
                melde(f"Pflanzenprofil {datei.name} übersprungen: {e}")
                continue
            if p["id"] != datei.stem:
                continue
            if p["id"] in alle and alle[p["id"]].get("eingebaut"):
                if profil_kern(p) in alle[p["id"]].get("_vergleich", []):
                    continue
                p["geaendert"] = True
            alle[p["id"]] = p
    return alle


def profil_speichern(p):
    p = profil_pruefen(p)
    PROFIL_ORDNER.mkdir(parents=True, exist_ok=True)
    json_schreiben(PROFIL_ORDNER / f"{p['id']}.json", {"planty_profil": PROFIL_FORMAT, **p})
    return p


def profil_loeschen(pid):
    if PROFIL_ID.fullmatch(pid or ""):
        (PROFIL_ORDNER / f"{pid}.json").unlink(missing_ok=True)


def profil_export(p):
    return json.dumps({"planty_profil": PROFIL_FORMAT, **profil_kern(p)},
                      ensure_ascii=False, indent=2)


def grow_profil(c, profile=None):
    """Profil dieses Grows: fest gewählt (c["profil"]) oder automatisch über die Pflanzenart."""
    profile = profile if profile is not None else lade_profile()
    if c.get("profil") in profile:
        return profile[c["profil"]]
    if c.get("profil"):
        return None
    for pflanze in c["pflanzen"]:
        art = (pflanze.get("art") or ART_STANDARD).strip().lower()
        for p in profile.values():
            if art in p["namen"]:
                return p
    return None


def grow_phase(c, profil=None):
    """Eingestellte Phase im Profil des Grows (oder None)."""
    profil = profil or grow_profil(c)
    if profil:
        return next((ph for ph in profil["phasen"] if ph["id"] == c.get("phase")), None)
    return None


def seite_profile(meldung="", fehler=False, bearbeiten=None, name=""):
    e = html.escape
    profile = lade_profile()
    meldung = f'<p class="{"minus" if fehler else "plus"}"><b>{e(meldung)}</b></p>' if meldung else ""
    zeilen = []
    for p in profile.values():
        art = T("pp.eingebaut_geaendert") if p.get("geaendert") else T("pp.eingebaut") if p.get("eingebaut") else T("pp.eigenes")
        weg = ""
        if not p.get("eingebaut") or p.get("geaendert"):
            frage = T("pp.zuruecksetzen_frage") if p.get("geaendert") else T("pp.loeschen_frage", name=p["name"])
            weg = (f'<form method="post" action="/profile/loeschen" style="display:inline;margin:0" '
                   f'onsubmit="return confirm({e(json.dumps(frage))})"><input type="hidden" name="id" value="{e(p["id"])}">'
                   f'<button class="gefahr">{"↺ " + T("pp.zuruecksetzen") if p.get("geaendert") else "🗑 " + T("pp.loeschen")}</button></form>')
        zeilen.append(
            f'<tr><td style="text-align:left"><b>{e(p["name"])}</b><div class="klein">{e(", ".join(p["namen"]))}</div>'
            f'<div style="display:flex;flex-wrap:wrap;gap:6px;margin-top:6px">'
            f'<a href="/profile?bearbeiten={urllib.parse.quote(p["id"])}#editor"><button type="button">✏ {T("pp.bearbeiten")}</button></a>'
            f'<a href="/profile/export?id={urllib.parse.quote(p["id"])}"><button type="button">⬇ {T("pp.export")}</button></a>{weg}</div></td>'
            f'<td>{len(p["phasen"])}</td><td class="klein">{art}</td></tr>')
    liste = f"""<div class="karte"><h3 style="margin-top:0">📚 {T("pp.titel")}{hilfe_knopf("profile")}</h3>{meldung}
<p class="klein">{T("pp.einleitung")}</p>
<table><tr><th style="text-align:left">{T("pp.name")}</th><th>{T("pp.phasen")}</th><th>{T("pp.art")}</th></tr>
{"".join(zeilen)}</table>
<p><a href="/profile?bearbeiten=#editor"><button type="button">➕ {T("pp.neu")}</button></a></p></div>
<div class="karte"><h3 style="margin-top:0">⬆ {T("pp.import")}</h3><p class="klein">{T("pp.import_text")}</p>
<form method="post" action="/profile/import" enctype="multipart/form-data">
<input type="file" name="datei" accept=".json,application/json" required> <button>{T("pp.import_knopf")}</button></form></div>"""
    editor = ""
    if bearbeiten is not None:
        p = bearbeiten if isinstance(bearbeiten, dict) else profile.get(bearbeiten) or {
            "id": "", "name": name.strip()[:60], "namen": [], "beschreibung": "",
            "phasen": [{"id": "", "name": "", "vpd": ["", ""], "temp": ["", ""], "rlf": ["", ""]}]}
        z = lambda v: "" if v is None else v if isinstance(v, str) else f"{v:g}"

        def feld(n, v, s, unten, oben, pflicht=True, breite="5.5em"):
            return (f'<input type="number" name="{n}" value="{e(z(v))}" step="{s}" min="{unten:g}" max="{oben:g}"'
                    f'{" required" if pflicht else ""} inputmode="decimal" style="width:{breite}">')

        def reihe(ph):
            nacht = ph.get("nacht") if isinstance(ph.get("nacht"), dict) else None
            n = nacht or {k: ["", ""] for k in PROFIL_GRENZEN}
            licht = ph.get("licht") if isinstance(ph.get("licht"), list) and len(ph["licht"]) == 2 else ["", ""]
            titel = {"vpd": "VPD (kPa)", "temp": f'{T("klima.temp_kurz")} (°C)', "rlf": f'{T("klima.rlf_kurz")} (%)'}
            werte = "".join(
                f'<div><div class="klein"><b>{titel[k]}</b></div><div style="white-space:nowrap">☀ '
                f'{feld(k + "_von", ph[k][0], s, *PROFIL_GRENZEN[k])} – {feld(k + "_bis", ph[k][1], s, *PROFIL_GRENZEN[k])}</div>'
                f'<div class="nachtwerte"{"" if nacht else " hidden"} style="margin-top:4px;white-space:nowrap">🌙 '
                f'{feld("n_" + k + "_von", n[k][0], s, *PROFIL_GRENZEN[k], pflicht=bool(nacht))} – '
                f'{feld("n_" + k + "_bis", n[k][1], s, *PROFIL_GRENZEN[k], pflicht=bool(nacht))}</div></div>'
                for k, s in (("vpd", "0.05"), ("temp", "0.5"), ("rlf", "1")))
            werte += (f'<div><div class="klein"><b>💡 {T("pp.licht")}</b></div><div style="white-space:nowrap">'
                      f'{feld("licht_von", licht[0], "0.5", *PROFIL_LICHT, pflicht=False, breite="4.5em")} – '
                      f'{feld("licht_bis", licht[1], "0.5", *PROFIL_LICHT, pflicht=False, breite="4.5em")}</div></div>')
            return (f'<div class="phase" style="border:1px solid var(--linie);border-radius:10px;padding:10px 12px;margin:8px 0">'
                    f'<div style="display:flex;flex-wrap:wrap;gap:8px;align-items:center">'
                    f'<input type="hidden" name="ph_id" value="{e(ph["id"])}">'
                    f'<input name="ph_name" value="{e(ph["name"])}" maxlength="40" required placeholder="{e(T("pp.phase"))}" '
                    f'style="flex:1 1 12em;min-width:0;font-weight:600">'
                    '<span style="white-space:nowrap;display:flex;gap:4px">'
                    '<button type="button" onclick="phSchieben(this,-1)" title="↑">↑</button>'
                    '<button type="button" onclick="phSchieben(this,1)" title="↓">↓</button>'
                    f'<button type="button" class="gefahr" onclick="phWeg(this)" title="{T("pp.phase_weg")}">✕</button></span></div>'
                    f'<div style="display:flex;flex-wrap:wrap;gap:10px 22px;margin-top:8px">{werte}</div>'
                    f'<label class="klein" style="display:block;margin:8px 0 0;font-weight:normal">'
                    f'<input type="checkbox" name="nacht"{" checked" if nacht else ""} onchange="phNacht(this)"> '
                    f'🌙 {T("pp.nachtwerte")}</label></div>')
        leer = reihe({"id": "", "name": "", "vpd": ["", ""], "temp": ["", ""], "rlf": ["", ""]})
        namen = p["namen"] if isinstance(p["namen"], list) else p["namen"].split(",")
        weitere = ", ".join(n.strip() for n in namen if n.strip() and n.strip().lower() != p["name"].strip().lower())
        editor = f"""<div class="karte" id="editor"><h3 style="margin-top:0">✏ {T("pp.editor_neu") if not p["id"] else T("pp.editor", name=e(p["name"]))}</h3>
{f'<p class="klein">{T("pp.eingebaut_hinweis")}</p>' if p.get("eingebaut") and not p.get("geaendert") else ""}
<form method="post" action="/profile/speichern" onsubmit="return phNummern(this)">
<input type="hidden" name="id" value="{e(p["id"])}">
<label>{T("pp.name")}</label><input name="name" value="{e(p["name"])}" maxlength="60" required style="width:100%;max-width:28em;box-sizing:border-box">
<label>{T("pp.namen")}</label><input name="namen" value="{e(weitere)}" maxlength="600" style="width:100%;max-width:40em;box-sizing:border-box">
<div class="klein">{T("pp.namen_hilfe")}</div>
<label>{T("pp.beschreibung")}</label><textarea name="beschreibung" maxlength="500" rows="2">{e(p.get("beschreibung", ""))}</textarea>
<div style="display:flex;flex-wrap:wrap;gap:0 24px"><div><label>❄ {T("pp.kaelte")}</label>{feld("kaelte", p.get("kaelte"), "0.5", *PROFIL_KAELTE, pflicht=False, breite="7em")}</div>
<div><label>🔥 {T("pp.hitze")}</label>{feld("hitze", p.get("hitze"), "0.5", *PROFIL_HITZE, pflicht=False, breite="7em")}</div></div>
<div class="klein">{T("pp.grenzen_hilfe")}</div>
<label>{T("pp.phasen")}</label>
<div id="phasen">{"".join(reihe(ph) for ph in p["phasen"])}</div>
<div class="klein">{T("pp.nacht_hilfe")}</div>
<p><button type="button" onclick="phNeu()">➕ {T("pp.phase_neu")}</button></p>
<p style="display:flex;flex-wrap:wrap;gap:8px"><button>{T("knopf.speichern")}</button><a href="/profile"><button type="button">{T("pp.abbrechen")}</button></a></p></form></div>
<template id="phase-leer">{leer}</template>
<script>
function phNeu(){{const t=document.getElementById('phasen');if(t.querySelectorAll('.phase').length>={PROFIL_MAX_PHASEN})return;
t.appendChild(document.getElementById('phase-leer').content.firstElementChild.cloneNode(true))}}
function phNacht(c){{const z=c.closest('.phase');z.querySelectorAll('.nachtwerte').forEach(d=>{{d.hidden=!c.checked;
d.querySelectorAll('input').forEach(x=>{{x.required=c.checked;if(c.checked&&!x.value){{
const t=z.querySelector('[name^="'+x.name.slice(2).replace(/_\\d+$/,'')+'"]');if(t)x.value=t.value}}}})}})}}
function phWeg(b){{const t=document.getElementById('phasen');if(t.querySelectorAll('.phase').length>1)b.closest('.phase').remove()}}
function phSchieben(b,r){{const z=b.closest('.phase'),n=r<0?z.previousElementSibling:z.nextElementSibling;
if(n&&n.classList.contains('phase'))r<0?n.before(z):n.after(z)}}
function phNummern(f){{f.querySelectorAll('.phase').forEach((z,i)=>z.querySelectorAll('[name]').forEach(x=>{{
x.name=x.name.replace(/(_\\d+)?$/,'_'+i)}}));return true}}
</script>"""
    return seite(T("pp.titel"), liste + editor, aktiv="klima")


def profil_aus_formular(form):
    wert = lambda k: form.get(k, [""])[0].strip()
    nummern = sorted({int(m.group(1)) for k in form for m in [re.fullmatch(r"ph_name_(\d+)", k)] if m})
    phasen = []
    for i in nummern:
        ph = {"id": wert(f"ph_id_{i}"), "name": wert(f"ph_name_{i}"),
              **{k: [wert(f"{k}_von_{i}"), wert(f"{k}_bis_{i}")] for k in PROFIL_GRENZEN}}
        if f"nacht_{i}" in form:
            ph["nacht"] = {k: [wert(f"n_{k}_von_{i}"), wert(f"n_{k}_bis_{i}")] for k in PROFIL_GRENZEN}
        if wert(f"licht_von_{i}") or wert(f"licht_bis_{i}"):
            ph["licht"] = [wert(f"licht_von_{i}"), wert(f"licht_bis_{i}")]
        phasen.append(ph)
    alt = wert("id")
    roh = {"id": alt, "name": wert("name"), "namen": wert("namen"), "beschreibung": wert("beschreibung"),
           "kaelte": wert("kaelte"), "hitze": wert("hitze"), "phasen": phasen}
    if not alt:                                  # neues Profil: id aus dem Namen, nichts Vorhandenes überschreiben
        roh["id"] = profil_slug(wert("name"), lade_profile())
    elif not PROFIL_ID.fullmatch(alt):
        raise ValueError(T("pp.fehler_format"))
    return roh


def profil_importieren(dateien):
    if not dateien:
        raise ValueError(T("pp.fehler_datei"))
    name, daten = dateien[0]
    if len(daten) > PROFIL_MAX_DATEI:
        raise ValueError(T("pp.fehler_datei"))
    try:
        roh = json.loads(daten.decode("utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise ValueError(T("pp.fehler_datei")) from None
    if not isinstance(roh, dict) or "planty_profil" not in roh:
        raise ValueError(T("pp.fehler_datei"))
    p = profil_pruefen(roh)
    vorhanden = lade_profile()
    if p["id"] in vorhanden:                     # nichts still überschreiben: als Kopie mit neuer id
        p["id"] = profil_slug(p["id"], vorhanden)
        p["name"] = f'{p["name"]} ({T("pp.import_kopie")})'[:60]
    return profil_speichern(p)


# ---------------------------------------------------------------- Klima: Temperatur, Luftfeuchte, VPD
# Werte je Grow (pflanze 0) oder je Pflanze (1…), von Hand eingetragen oder (vorbereitet) von einem Sensor an der
# Kamera: Liefert /status der Kamera "temperatur" (°C) und "luftfeuchte" (%), merkt Planty sie bei jedem Foto
# (höchstens alle KLIMA_SENSOR_MIN Minuten) mit Quelle "kamera". Liegen in klima.json des Grows.
PHASEN = ("wachstum", "fruehe_bluete", "bluete", "endbluete")
# Richtwerte für Cannabis (übliche VPD-Tabellen, Blatt etwas kühler als die Luft) – Orientierung, keine Pflicht
PHASEN_ZIEL = {
    "wachstum": {"vpd": (0.8, 1.2), "temp": (22, 28), "rlf": (55, 70)},
    "fruehe_bluete": {"vpd": (1.0, 1.4), "temp": (22, 26), "rlf": (50, 60)},
    "bluete": {"vpd": (1.2, 1.5), "temp": (20, 26), "rlf": (45, 55)},
    "endbluete": {"vpd": (1.4, 1.6), "temp": (18, 24), "rlf": (35, 45)},
}
# nachts (Lampe aus bzw. nach Sonnenuntergang) etwa 4–6 °C kühler; VPD passend dazu, gleiche Blattabweichung
PHASEN_NACHT = {
    "wachstum": {"vpd": (0.45, 0.85), "temp": (18, 24), "rlf": (55, 70)},
    "fruehe_bluete": {"vpd": (0.65, 0.9), "temp": (18, 22), "rlf": (50, 60)},
    "bluete": {"vpd": (0.7, 0.95), "temp": (17, 21), "rlf": (45, 55)},
    "endbluete": {"vpd": (0.85, 1.1), "temp": (15, 20), "rlf": (35, 45)},
}
CANNABIS_GRENZEN = {"kaelte": 12.0, "hitze": 32.0}
KLIMA_SENSOR_MIN = 30
KLIMA_WARN_STUNDEN = 6               # Kälte-/Hitzewarnung je Art höchstens so oft, solange es nicht wieder passt
KLIMA_WARN_FRISCH = 2                # nur für Werte, die höchstens so viele Stunden alt sind (kein Alarm beim Nachtragen)
KLIMA_QUELLEN = ("manuell", "kamera", "anzeige")
KLIMA_MAX_EINTRAEGE = 20000
SENSOR_FELDER = {"temp": ("temperatur", "temperature", "temp_c"), "rlf": ("luftfeuchte", "humidity", "rh")}


def saettigungsdruck(t):
    """Sättigungsdampfdruck in kPa bei t °C (Tetens-Formel)."""
    return 0.61078 * math.exp(17.27 * t / (t + 237.3))


def vpd_berechnen(temp, rlf, abweichung=0.0):
    """Dampfdruckdefizit am Blatt in kPa: Blatt = Luft − abweichung (°C)."""
    return max(0.0, saettigungsdruck(temp - abweichung) - saettigungsdruck(temp) * rlf / 100)


def lade_klima(ordner=None):
    d = json_lesen((ordner or P().ordner) / "klima.json", {})
    return [x for x in d.get("eintraege", []) if isinstance(x, dict) and "temp" in x and "rlf" in x]


def speichere_klima(liste, ordner=None):
    json_schreiben((ordner or P().ordner) / "klima.json", {"eintraege": liste[-KLIMA_MAX_EINTRAEGE:]}, einrueckung=1)


def klima_eintragen(temp, rlf, pflanze=0, zeit=None, quelle="manuell"):
    """Neuer Messwert. ValueError mit lesbarem Text bei unsinnigen Werten."""
    try:
        temp = round(float(str(temp).replace(",", ".")), 1)
        rlf = round(float(str(rlf).replace(",", ".")), 1)
        pflanze = int(pflanze or 0)
    except ValueError:
        raise ValueError(T("klima.fehler_zahl")) from None
    if not -20 <= temp <= 60:
        raise ValueError(T("klima.fehler_temp"))
    if not 1 <= rlf <= 100:
        raise ValueError(T("klima.fehler_rlf"))
    if not 0 <= pflanze <= len(lade_config()["pflanzen"]):
        raise ValueError(T("klima.fehler_pflanze"))
    if zeit:
        try:
            zeit = datetime.fromisoformat(zeit).replace(second=0, microsecond=0)
        except ValueError:
            raise ValueError(T("klima.fehler_zeit")) from None
        if zeit > datetime.now() + timedelta(minutes=5):
            raise ValueError(T("klima.fehler_zukunft"))
    zeit = (zeit or datetime.now().replace(microsecond=0)).isoformat()
    e = {"id": secrets.token_hex(4), "zeit": zeit, "temp": temp, "rlf": rlf, "pflanze": pflanze, "quelle": quelle}
    k = _konto.get()
    if k and quelle == "manuell":                   # Sensor/Anzeige: kein Konto, auch wenn jemand das Foto auslöste
        e["konto"] = k["id"]
    with P().klima_sperre:
        liste = lade_klima()
        liste.append(e)
        liste.sort(key=lambda x: x["zeit"])
        speichere_klima(liste)
    klima_grenzen_pruefen(e)
    return e


def klima_grenzen_pruefen(e):
    """Kälte-/Hitzewarnung nach den Grenzen des Pflanzenprofils – drinnen wie draußen, auch ohne Richtwert-Vergleich.
    Nur für frische Werte; je Art höchstens alle KLIMA_WARN_STUNDEN Stunden. Erst wenn die Temperatur wieder
    mindestens 1 °C im Rahmen liegt, warnt die nächste Über-/Unterschreitung sofort."""
    c = lade_config()
    if not c.get("klima_warnen", True) or not c.get("grow_laeuft"):
        return
    p = grow_profil(c)
    if not p:
        return
    try:
        if datetime.now() - datetime.fromisoformat(e["zeit"]) > timedelta(hours=KLIMA_WARN_FRISCH):
            return
    except (KeyError, ValueError):
        return
    temp = e["temp"]
    for art, grenze, drueber, wieder_gut in (
            ("kaelte", p.get("kaelte"), lambda g: temp < g, lambda g: temp >= g + 1),
            ("hitze", p.get("hitze"), lambda g: temp > g, lambda g: temp <= g - 1)):
        if grenze is None:
            continue
        merker = f"{art}_gewarnt"
        if drueber(grenze):
            letzte = zustand(merker)
            try:
                if letzte and datetime.now() - datetime.fromisoformat(letzte) < timedelta(hours=KLIMA_WARN_STUNDEN):
                    continue
            except ValueError:
                pass
            zustand(merker, datetime.now().isoformat(timespec="seconds"))
            werte = {"temp": zahl_text(temp, 1), "grenze": zahl_text(grenze, 1), "profil": p["name"],
                     "fuer": klima_fuer_text(c, e.get("pflanze", 0))}
            if art == "kaelte":
                warnen("kaelte", "warn.kaelte", werte)
            else:
                warnen("hitze", "warn.hitze", werte)
        elif wieder_gut(grenze) and zustand(merker):
            zustand(merker, "")


def zahl_text(v, nachkomma=1):
    """Zahl in der Schreibweise der Sprache (deutsch mit Komma), ohne überflüssige Nullen."""
    s = f"{v:.{nachkomma}f}".rstrip("0").rstrip(".") if nachkomma else f"{v:.0f}"
    return s.replace(".", ",") if SPRACHE["code"] == "de" else s


def klima_loeschen(eid):
    with P().klima_sperre:
        liste = lade_klima()
        neu = [x for x in liste if x.get("id") != eid]
        if len(neu) != len(liste):
            speichere_klima(neu)


def klima_zurueckholen(quelle):
    """Beim Fortsetzen: Klimawerte des alten Grows zu den aktuellen holen."""
    alt = lade_klima(quelle)
    if alt:
        with P().klima_sperre:
            liste = alt + lade_klima()
            liste.sort(key=lambda x: x["zeit"])
            speichere_klima(liste)
    (quelle / "klima.json").unlink(missing_ok=True)


def sensor_wert(status, art):
    for name in SENSOR_FELDER[art]:
        v = status.get(name)
        if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v):
            return float(v)
    return None


def klima_aus_status(status, nachpruefen=False):
    """Vorbereitet für einen Sensor an der Kamera (z. B. SHT31/BME280 am ESP32): Werte aus /status übernehmen.
    nachpruefen=True: Kontrollmessung nach einem Ausreißer-Verdacht (ohne Mindestabstand)."""
    if not isinstance(status, dict) or not lade_config()["grow_laeuft"]:
        return
    temp, rlf = sensor_wert(status, "temp"), sensor_wert(status, "rlf")
    if temp is None or rlf is None:
        return
    letzte = next((x for x in reversed(lade_klima()) if x.get("quelle") == "kamera"), None)
    if (not nachpruefen and not ausreisser_offen("klima_kamera") and letzte
            and datetime.now() - datetime.fromisoformat(letzte["zeit"]) < timedelta(minutes=KLIMA_SENSOR_MIN - 5)):
        return
    try:
        werte = {"temp": round(float(temp), 1), "rlf": round(float(rlf), 1)}
    except (TypeError, ValueError):
        return
    for w in klima_plausibel(werte, "kamera", datetime.now().replace(microsecond=0)):
        try:
            klima_eintragen(w["temp"], w["rlf"], 0, zeit=w["zeit"], quelle="kamera")
        except ValueError as e:
            melde(f"Sensorwert verworfen ({w['temp']} °C, {w['rlf']} %): {e}")


def klima_stufe(wert, bereich):
    """"ok", "niedrig" oder "hoch" gegenüber dem Richtwert-Bereich."""
    if wert < bereich[0]:
        return "niedrig"
    if wert > bereich[1]:
        return "hoch"
    return "ok"


def tageszeit(cfg, t):
    """„tag“ oder „nacht“ zum Zeitpunkt t: nach dem Lichtplan (Lampe an/aus), ohne Plan nach der Sonne (bei Tages- oder
    Mischlicht mit Ort). None, wenn Planty es nicht weiß – dann gelten die Tageswerte."""
    m = t.hour * 60 + t.minute
    plan = licht_plan(cfg)
    if plan:
        an, aus = plan
        if an == aus:
            return "tag"
        return "tag" if (an <= m < aus if an < aus else (m >= an or m < aus)) else "nacht"
    if cfg.get("licht_art") in ("tageslicht", "beides") and cfg.get("koordinaten"):
        try:
            s = sonne(*koordinaten_lesen(cfg["koordinaten"]), t.date())
        except ValueError:
            return None
        if s in ("tag", "nacht"):
            return s
        return "tag" if s[0] <= m < s[1] else "nacht"
    return None


def klima_ziel(c, zeit=None):
    """Richtwerte der eingestellten Phase im Pflanzenprofil des Grows – nur mit eingeschaltetem Vergleich.
    Zum Zeitpunkt zeit (ISO-Text oder datetime, sonst jetzt): nachts die Nachtwerte der Phase, wenn es welche gibt
    (dann "ist_nacht": True im Ergebnis)."""
    if not c.get("klima_vergleich", True):
        return None
    ph = grow_phase(c)
    if not ph or not ph.get("nacht"):
        return ph
    if isinstance(zeit, str):
        try:
            zeit = datetime.fromisoformat(zeit)
        except ValueError:
            zeit = None
    if tageszeit(c, zeit or datetime.now()) == "nacht":
        return {**ph, **ph["nacht"], "ist_nacht": True}
    return ph


def licht_hinweis(c, ph):
    """Passt der Lichtplan (bei Tageslicht: die heutige Tageslänge) zu den Lichtstunden der Phase? Text oder ""."""
    if not ph or not ph.get("licht"):
        return ""
    von, bis = (zahl_text(v) for v in ph["licht"])
    st = licht_stunden(c)
    if st is not None:
        if ph["licht"][0] <= st <= ph["licht"][1]:
            return ""
        return T("klima.licht_passt_nicht", stunden=zahl_text(st), von=von, bis=bis)
    s = sonnenzeiten(c)
    if isinstance(s, tuple) and (s[1] - s[0]) / 60 < ph["licht"][0]:
        return T("klima.licht_tag_kurz", stunden=zahl_text((s[1] - s[0]) / 60), von=von, bis=bis)
    return ""


def klima_grenzen_text(profil):
    """„Warnt unter 10 °C und über 32 °C (Profil Tomate)“ – oder dass das Profil keine Grenzen hat."""
    if not profil:
        return T("klima.grenzen_kein_profil")
    teile = ([T("klima.grenze_kaelte", wert=zahl_text(profil["kaelte"]))] if profil.get("kaelte") is not None else []) \
        + ([T("klima.grenze_hitze", wert=zahl_text(profil["hitze"]))] if profil.get("hitze") is not None else [])
    if not teile:
        return T("klima.grenzen_keine", profil=profil["name"])
    return T("klima.grenzen", grenzen=T("wort.und").join(teile), profil=profil["name"])


def klima_wert_html(wert, einheit, ziel=None, nachkomma=1):
    text = f"{wert:.{nachkomma}f} {einheit}".replace(".", "," if SPRACHE["code"] == "de" else ".")
    if not ziel:
        return text
    stufe = klima_stufe(wert, ziel)
    farbe = {"ok": "var(--plus)", "niedrig": "var(--akzent)", "hoch": "var(--gefahr)"}[stufe]
    zeichen = {"ok": "✓", "niedrig": "↓", "hoch": "↑"}[stufe]
    return f'<span style="color:{farbe};font-weight:600" title="{T("klima.stufe_" + stufe)}">{text} {zeichen}</span>'


def klima_fuer_text(c, nr):
    if not nr:
        return T("klima.ganzer_grow")
    return c["pflanzen"][nr - 1]["name"] if nr <= len(c["pflanzen"]) else T("pflanze.standardname", nr=nr)


def klima_aktuell(c, liste):
    """Je Ziel (Grow, Pflanze) der neueste Wert: [(nr, eintrag)]."""
    neueste = {}
    for x in liste:
        neueste[x.get("pflanze", 0)] = x
    return sorted(neueste.items())


def klima_diagramm(c, liste, ziel):
    """VPD der letzten 14 Tage als kleines SVG, mit dem Richtwert-Band der Phase."""
    grenze = (datetime.now() - timedelta(days=14)).isoformat()
    punkte = [(datetime.fromisoformat(x["zeit"]), vpd_berechnen(x["temp"], x["rlf"], c.get("blatt_abweichung", 2.0)),
               x.get("pflanze", 0)) for x in liste if x["zeit"] >= grenze]
    if len(punkte) < 2:
        return f'<p class="klein">{T("klima.diagramm_wenig")}</p>'
    b, h, rand = 640, 220, 36
    t0, t1 = punkte[0][0], punkte[-1][0]
    spanne = max((t1 - t0).total_seconds(), 1)
    nacht = ziel.get("nacht") if ziel else None
    hoechst = max(2.0, max(v for _, v, _ in punkte) * 1.1, (ziel["vpd"][1] * 1.2) if ziel else 0,
                  (nacht["vpd"][1] * 1.2) if nacht else 0)
    x = lambda t: rand + (t - t0).total_seconds() / spanne * (b - rand - 10)
    y = lambda v: h - 24 - v / hoechst * (h - 34)
    svg = [f'<svg viewBox="0 0 {b} {h}" style="width:100%;max-width:{b}px;height:auto" role="img" '
           f'aria-label="{html.escape(T("klima.diagramm_titel"))}">']
    if ziel:
        svg.append(f'<rect x="{rand}" y="{y(ziel["vpd"][1]):.1f}" width="{b - rand - 10}" '
                   f'height="{y(ziel["vpd"][0]) - y(ziel["vpd"][1]):.1f}" fill="var(--plus)" opacity="0.15"/>')
    if nacht and nacht["vpd"] != ziel["vpd"]:
        svg.append(f'<rect x="{rand}" y="{y(nacht["vpd"][1]):.1f}" width="{b - rand - 10}" '
                   f'height="{y(nacht["vpd"][0]) - y(nacht["vpd"][1]):.1f}" fill="none" stroke="var(--akzent)" '
                   f'stroke-dasharray="5 4" opacity="0.8"/>'
                   f'<text x="{b - 12}" y="12" font-size="11" text-anchor="end" fill="var(--achse)">'
                   f'{html.escape(T("klima.diagramm_legende"))}</text>')
    for v in (0, 0.5, 1.0, 1.5, 2.0, 2.5, 3.0):
        if v <= hoechst:
            svg.append(f'<line x1="{rand}" x2="{b - 10}" y1="{y(v):.1f}" y2="{y(v):.1f}" stroke="var(--linie)" stroke-width="0.5"/>'
                       f'<text x="{rand - 4}" y="{y(v) + 4:.1f}" font-size="11" text-anchor="end" fill="var(--achse)">{v:g}</text>')
    for nr in sorted({p for _, _, p in punkte}):
        reihe = [(t, v) for t, v, p in punkte if p == nr]
        farbe = "var(--text)" if nr == 0 else pflanzen_farbe(nr)
        if len(reihe) > 1:
            svg.append(f'<polyline fill="none" stroke="{farbe}" stroke-width="2" points="'
                       + " ".join(f"{x(t):.1f},{y(v):.1f}" for t, v in reihe) + '"/>')
        svg += [f'<circle cx="{x(t):.1f}" cy="{y(v):.1f}" r="3" fill="{farbe}"/>' for t, v in reihe]
    svg.append(f'<text x="{rand}" y="{h - 6}" font-size="11" fill="var(--achse)">{t0:%d.%m. %H:%M}</text>'
               f'<text x="{b - 10}" y="{h - 6}" font-size="11" text-anchor="end" fill="var(--achse)">{t1:%d.%m. %H:%M}</text>'
               f'<text x="4" y="12" font-size="11" fill="var(--achse)">kPa</text></svg>')
    return "".join(svg)


VPD_ALT_STD = 6                      # älterer Wert: Hinweis in der Kachel


def vpd_kachel(c):
    """Große Kachel in der Übersicht: aktueller VPD (neuester Wert für den ganzen Grow, sonst der neueste überhaupt)."""
    liste = lade_klima()
    if not liste:
        return (f'<a class="kachel" href="/klima#formular" style="text-decoration:none;color:inherit">'
                f'<div class="titel">💧 {T("vpd.titel")}</div><div class="zahl">–</div>'
                f'<div class="klein">{T("vpd.eintragen")}</div></a>')
    gesamt = [x for x in liste if not x.get("pflanze")]
    x = (gesamt or liste)[-1]
    ziel = klima_ziel(c, x["zeit"])
    vpd = vpd_berechnen(x["temp"], x["rlf"], c.get("blatt_abweichung", 2.0))
    zahl_t = lambda v, n: f"{v:.{n}f}".replace(".", "," if SPRACHE["code"] == "de" else ".")
    zahl = f'{zahl_t(vpd, 2)} <span style="font-size:.55em">kPa</span>'
    if ziel:
        stufe = klima_stufe(vpd, ziel["vpd"])
        farbe = {"ok": "var(--plus)", "niedrig": "var(--akzent)", "hoch": "var(--gefahr)"}[stufe]
        zeichen = {"ok": "✓", "niedrig": "↓", "hoch": "↑"}[stufe]
        zahl = (f'<span style="color:{farbe};white-space:nowrap">{zahl}</span>'
                f'<div style="font-size:15px;font-weight:600;color:{farbe}">{zeichen} {T("klima.stufe_" + stufe)}</div>')
    unter = T("vpd.werte", temp=zahl_t(x["temp"], 1), rlf=zahl_t(x["rlf"], 0), zeit=html.escape(datum_zeit_kurz(x["zeit"])))
    if x.get("pflanze"):
        unter += " · " + html.escape(klima_fuer_text(c, x["pflanze"]))
    if ziel:
        unter += "<br>" + ("🌙 " if ziel.get("ist_nacht") else "") + T("vpd.ziel", von=zahl_t(ziel["vpd"][0], 1), bis=zahl_t(ziel["vpd"][1], 1))
    try:
        if datetime.now() - datetime.fromisoformat(x["zeit"]) > timedelta(hours=VPD_ALT_STD):
            unter += f'<br><span style="color:var(--akzent)">⏱ {T("vpd.alt", n=VPD_ALT_STD)}</span>'
    except ValueError:
        pass
    return (f'<a class="kachel" href="/klima" style="text-decoration:none;color:inherit" title="{html.escape(T("vpd.erklaerung"))}">'
            f'<div class="titel">💧 {T("vpd.titel")}</div><div class="zahl">{zahl}</div><div class="klein">{unter}</div></a>')


def klima_karte():
    """Kleine Karte in der Übersicht: neueste Werte mit VPD (und Vergleich mit der Phase)."""
    c = lade_config()
    liste = lade_klima()
    zeilen = "".join(
        f'<div style="margin-top:6px"><b>{html.escape(klima_fuer_text(c, nr))}</b>: '
        f'{klima_wert_html(x["temp"], "°C", ziel and ziel["temp"])} · {klima_wert_html(x["rlf"], "%", ziel and ziel["rlf"], 0)} · '
        f'VPD {klima_wert_html(vpd_berechnen(x["temp"], x["rlf"], c.get("blatt_abweichung", 2.0)), "kPa", ziel and ziel["vpd"], 2)}'
        f' <span class="klein">({"🌙 " if ziel and ziel.get("ist_nacht") else ""}{html.escape(datum_zeit_kurz(x["zeit"]))})</span></div>'
        for nr, x in klima_aktuell(c, liste) for ziel in [klima_ziel(c, x["zeit"])])
    ph = grow_phase(c)
    phase = f' <span class="klein">· {html.escape(ph["name"])}</span>' if ph else ""
    hinweis = licht_hinweis(c, ph)
    hinweis = f'<div class="klein" style="margin-top:6px;color:var(--akzent)">💡 {html.escape(hinweis)}</div>' if hinweis else ""
    return (f'<div class="karte"><div style="display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap">'
            f'<h3 style="margin:0">🌡 {T("klima.titel")}{phase}{hilfe_knopf("klima")}</h3>'
            f'<a href="/klima#formular"><button type="button">{T("klima.eintragen_kurz")}</button></a></div>'
            + (zeilen or f'<p class="klein">{T("klima.leer_kurz")}</p>') + hinweis + '</div>')


def seite_klima(meldung="", fehler=False):
    c = lade_config()
    e = html.escape
    liste = lade_klima()
    ziel = klima_ziel(c)
    phase_ziel = grow_phase(c) if ziel else None     # mit Tag- und Nachtwerten (Diagramm, Richtwerte)
    profile = lade_profile()
    profil = grow_profil(c, profile)
    abw = c.get("blatt_abweichung", 2.0)
    meldung = f'<p class="{"minus" if fehler else "plus"}"><b>{e(meldung)}</b></p>' if meldung else ""
    fuer = "".join(f'<option value="{i}">{e(klima_fuer_text(c, i))}</option>' for i in range(0, len(c["pflanzen"]) + 1))
    jetzt = datetime.now().strftime("%Y-%m-%dT%H:%M")
    eintragen = f"""<div class="karte" id="formular"><h3 style="margin-top:0">🌡 {T("klima.eintragen")}{hilfe_knopf("klima")}</h3>{meldung}
<form method="post" action="/klima"><div class="zwei" style="gap:0 12px">
<div><label>{T("klima.temp")}</label><input type="number" name="temp" step="0.1" min="-20" max="60" required inputmode="decimal"></div>
<div><label>{T("klima.rlf")}</label><input type="number" name="rlf" step="0.1" min="1" max="100" required inputmode="decimal"></div></div>
<div class="zwei" style="gap:0 12px"><div><label>{T("klima.fuer")}</label><select name="pflanze">{fuer}</select></div>
<div><label>{T("klima.zeit")}</label><input type="datetime-local" name="zeit" value="{jetzt}" max="{jetzt}"></div></div>
<p><button>➕ {T("klima.eintragen_knopf")}</button></p></form></div>"""
    auto = grow_profil({**c, "profil": ""}, profile)
    wahl = "".join(f'<option value="{e(p["id"])}"{" selected" if c.get("profil") == p["id"] else ""}>{e(p["name"])}</option>'
                   for p in profile.values())
    phasen = "".join(f'<option value="{e(ph["id"])}"{" selected" if c.get("phase") == ph["id"] else ""}>{e(ph["name"])}</option>'
                     for ph in (profil["phasen"] if profil else []))
    je_profil = {p["id"]: [[ph["id"], ph["name"]] for ph in p["phasen"]] for p in profile.values()}
    phase_felder = (
        f'<label>{T("pp.profil")}</label><select name="profil" id="profil-wahl" onchange="profilPhasen()">'
        f'<option value=""{"" if c.get("profil") in profile else " selected"}>'
        f'{e(T("pp.automatisch", name=auto["name"]) if auto else T("pp.automatisch_keins"))}</option>{wahl}</select>'
        + (f'<div class="klein"><a href="/profile">📚 {T("pp.verwalten")}</a></div>' if ist_admin() else "")
        + f'<div id="phase-feld"{"" if profil else " hidden"}><label>{T("klima.phase")}</label><select name="phase" id="phase-wahl">'
        f'<option value="">{T("klima.phase_keine")}</option>{phasen}</select></div>'
        f'<p class="klein" id="kein-profil"{" hidden" if profil else ""}>{T("klima.nur_cannabis")}</p>'
        f'<label><input type="checkbox" name="klima_vergleich"{" checked" if c.get("klima_vergleich", True) else ""}> {T("klima.vergleich")}</label>'
        + (f'<div class="klein">{T("klima.aussen_hinweis")}</div>' if c.get("standort") == "aussen" else "")
        + f'<label><input type="checkbox" name="klima_warnen"{" checked" if c.get("klima_warnen", True) else ""}> {T("klima.warnen")}</label>'
        f'<div class="klein">{e(klima_grenzen_text(profil))}</div>'
        f'<script>const jeProfil={json.dumps(je_profil)},autoProfil={json.dumps(auto["id"] if auto else "")},'
        f'keinePhase={json.dumps(T("klima.phase_keine"))};function profilPhasen(){{'
        f'const id=document.getElementById("profil-wahl").value||autoProfil,s=document.getElementById("phase-wahl"),l=jeProfil[id];'
        f'document.getElementById("phase-feld").hidden=!l;document.getElementById("kein-profil").hidden=!!l;'
        f'const alt=s.value;s.replaceChildren(new Option(keinePhase,""),...(l||[]).map(p=>new Option(p[1],p[0],false,p[0]===alt)))}}</script>')
    einstellung = f"""<div class="karte"><h3 style="margin-top:0">⚙ {T("klima.einstellung")}</h3>
<form method="post" action="/klima/einstellung">
{phase_felder}
<label>{T("klima.blatt")}</label><input type="number" name="blatt_abweichung" step="0.5" min="0" max="5" value="{abw:g}">
<div class="klein">{T("klima.blatt_hilfe")}</div>
<p><button>{T("knopf.speichern")}</button></p></form></div>"""
    aktuell = "".join(
        f'<tr><td style="text-align:left">{e(klima_fuer_text(c, nr))}</td><td>{klima_wert_html(x["temp"], "°C", ziel and ziel["temp"])}</td>'
        f'<td>{klima_wert_html(x["rlf"], "%", ziel and ziel["rlf"], 0)}</td>'
        f'<td>{klima_wert_html(vpd_berechnen(x["temp"], x["rlf"], abw), "kPa", ziel and ziel["vpd"], 2)}</td>'
        f'<td class="klein">{"🌙 " if ziel and ziel.get("ist_nacht") else ""}{e(datum_zeit_kurz(x["zeit"]))}</td></tr>'
        for nr, x in klima_aktuell(c, liste) for ziel in [klima_ziel(c, x["zeit"])])
    kopf = (f'<tr><th style="text-align:left">{T("klima.fuer")}</th><th>{T("klima.temp_kurz")}</th><th>{T("klima.rlf_kurz")}</th>'
            f'<th>VPD</th><th>{T("klima.zeit")}</th></tr>')
    soll = ""
    if phase_ziel:
        z = lambda b, n=1: f"{zahl_text(b[0], n)}–{zahl_text(b[1], n)}"
        nacht = phase_ziel.get("nacht")
        jetzt_nacht = bool(ziel.get("ist_nacht"))
        jetzt = f' <b>({T("klima.jetzt")})</b>'
        text = T("klima.soll", phase=e(phase_ziel["name"]), temp=z(phase_ziel["temp"]), rlf=z(phase_ziel["rlf"]),
                 vpd=z(phase_ziel["vpd"], 2))
        soll = f'<p class="klein">🎯 {("☀ " if nacht else "") + text}{jetzt if nacht and not jetzt_nacht else ""}'
        if nacht:
            soll += (f'<br>🌙 {T("klima.soll_nacht", temp=z(nacht["temp"]), rlf=z(nacht["rlf"]), vpd=z(nacht["vpd"], 2))}'
                     f'{jetzt if jetzt_nacht else ""}')
            if tageszeit(c, datetime.now()) is None:
                soll += f'<br><span style="color:var(--akzent)">{T("klima.nacht_unbekannt")}</span>'
        if phase_ziel.get("licht"):
            soll += "<br>💡 " + T("klima.soll_licht", von=zahl_text(phase_ziel["licht"][0]), bis=zahl_text(phase_ziel["licht"][1]))
        hinweis = licht_hinweis(c, phase_ziel)
        if hinweis:
            soll += f' <span style="color:var(--akzent)">– {e(hinweis)}</span>'
        soll += "</p>"
    uebersicht = f"""<div class="karte"><h3 style="margin-top:0">📊 {T("klima.aktuell")}</h3>{soll}
{f'<div style="overflow-x:auto"><table>{kopf}{aktuell}</table></div>' if aktuell else f'<p class="klein">{T("klima.leer")}</p>'}
{klima_diagramm(c, liste, phase_ziel) if liste else ""}</div>"""
    namen = {k["id"]: konto_name(k) for k in lade_konten()}
    zeilen = "".join(
        f'<tr><td class="klein">{e(datum_zeit_kurz(x["zeit"]))}</td><td style="text-align:left">{e(klima_fuer_text(c, x.get("pflanze", 0)))}</td>'
        f'<td>{klima_wert_html(x["temp"], "°C", ziel and ziel["temp"])}</td><td>{klima_wert_html(x["rlf"], "%", ziel and ziel["rlf"], 0)}</td>'
        f'<td>{klima_wert_html(vpd_berechnen(x["temp"], x["rlf"], abw), "kPa", ziel and ziel["vpd"], 2)}</td>'
        f'<td class="klein" style="text-align:left">{T("klima.quelle_" + x.get("quelle", "manuell")) if x.get("quelle") in KLIMA_QUELLEN else e(str(x.get("quelle")))}'
        f'{" · " + e(namen.get(x.get("konto"), "")) if x.get("konto") in namen else ""}</td>'
        f'<td><form method="post" action="/klima/loeschen" style="margin:0" onsubmit="return confirm({e(json.dumps(T("klima.loeschen_frage")))})">'
        f'<input type="hidden" name="id" value="{e(x.get("id", ""))}"><button class="gefahr" title="{T("klima.loeschen")}">🗑</button></form></td></tr>'
        for x in reversed(liste[-300:]) for ziel in [klima_ziel(c, x["zeit"])])
    verlauf = (f'<div class="karte"><h3 style="margin-top:0">📋 {T("klima.verlauf", n=len(liste))}</h3>'
               f'<div style="overflow-x:auto"><table><tr><th>{T("klima.zeit")}</th><th style="text-align:left">{T("klima.fuer")}</th>'
               f'<th>{T("klima.temp_kurz")}</th><th>{T("klima.rlf_kurz")}</th><th>VPD</th><th style="text-align:left">{T("klima.quelle")}</th><th></th></tr>'
               f'{zeilen}</table></div></div>') if liste else ""
    return seite(T("klima.titel"), eintragen + uebersicht + (anzeige_karte() if ist_admin() else "") + einstellung + verlauf,
                 aktiv="klima")


def klima_einstellung_speichern(form):
    wert = lambda k: form.get(k, [""])[0].strip()
    cfg = lade_config()
    profile = lade_profile()
    if wert("profil") and wert("profil") not in profile:
        raise ValueError(T("klima.fehler_phase"))
    neu = {**cfg, "profil": wert("profil"), "phase": wert("phase")}
    if wert("phase") and not grow_phase(neu, grow_profil(neu, profile)):
        raise ValueError(T("klima.fehler_phase"))
    cfg.update(profil=neu["profil"], phase=neu["phase"], klima_vergleich="klima_vergleich" in form,
               klima_warnen="klima_warnen" in form)
    try:
        abw = float(wert("blatt_abweichung").replace(",", ".") or 2)
    except ValueError:
        raise ValueError(T("klima.fehler_zahl")) from None
    if not 0 <= abw <= 5:
        raise ValueError(T("klima.fehler_blatt"))
    cfg["blatt_abweichung"] = abw
    speichere_config(cfg)


# ---------------------------------------------------------------- Anzeige ablesen (Hygrometer im Bild)
# Liegt ein Thermo-/Hygrometer mit LCD (7-Segment-Ziffern) im Bild, liest Planty Temperatur und Luftfeuchte bei
# jedem Foto ab. Der Admin zieht einmal je Wert ein Rechteck um die Ziffern; die Drehung der Anzeige (0/90/180/270°)
# erkennt Planty beim Speichern selbst. Nur Pillow, keine Texterkennung von außen.
SEGMENTE = {  # a b c d e f g → Ziffer
    (1, 1, 1, 1, 1, 1, 0): "0", (0, 1, 1, 0, 0, 0, 0): "1", (1, 1, 0, 1, 1, 0, 1): "2", (1, 1, 1, 1, 0, 0, 1): "3",
    (0, 1, 1, 0, 0, 1, 1): "4", (1, 0, 1, 1, 0, 1, 1): "5", (1, 0, 1, 1, 1, 1, 1): "6", (0, 0, 1, 1, 1, 1, 1): "6",
    (1, 1, 1, 0, 0, 0, 0): "7", (1, 1, 1, 0, 0, 1, 0): "7", (1, 1, 1, 1, 1, 1, 1): "8", (1, 1, 1, 1, 0, 1, 1): "9",
    (1, 1, 1, 0, 0, 1, 1): "9",
}
SEGMENT_ZONEN = (  # Anteil der Ziffernbox x1, y1, x2, y2 für a … g
    (0.25, 0.0, 0.75, 0.2), (0.65, 0.12, 1.0, 0.45), (0.65, 0.55, 1.0, 0.88), (0.25, 0.8, 0.75, 1.0),
    (0.0, 0.55, 0.35, 0.88), (0.0, 0.12, 0.35, 0.45), (0.25, 0.4, 0.75, 0.6))
ANZEIGE_GRENZEN = {"temp": (-20, 60), "rlf": (1, 100)}


def _otsu(hist):
    gesamt = sum(hist)
    summe = sum(i * h for i, h in enumerate(hist))
    sb = wb = 0
    best = (0, 0)
    for t in range(256):
        wb += hist[t]
        if not wb or wb == gesamt:
            continue
        sb += t * hist[t]
        v = wb * (gesamt - wb) * (sb / wb - (summe - sb) / (gesamt - wb)) ** 2
        if v > best[0]:
            best = (v, t)
    return best[1]


def segmente_binaer(grau):
    """Dunkle Segmente auf hellem LCD → 255. Verglichen wird mit der hellen Umgebung, damit ungleichmäßiges
    Licht und Spiegelungen nicht stören."""
    from PIL import ImageChops, ImageFilter
    g = grau.filter(ImageFilter.GaussianBlur(1))
    n = max(3, g.height // 5) | 1
    hell = g.filter(ImageFilter.MaxFilter(n)).filter(ImageFilter.BoxBlur(max(1, g.height // 6)))
    diff = ImageChops.subtract(hell, g)
    t = max(_otsu(diff.histogram()), 12)
    return diff.point(lambda v: 255 if v > t else 0)


def _spalten(b):
    w, h = b.size
    px = b.load()
    return [sum(1 for y in range(h) if px[x, y]) for x in range(w)]


def _laeufe(werte, mindest, luecke_max=1):
    erg, start, luecke, ende = [], None, 0, 0
    for i, v in enumerate(list(werte) + [0] * (luecke_max + 1)):
        if v >= mindest:
            start = i if start is None else start
            luecke, ende = 0, i
        elif start is not None:
            luecke += 1
            if luecke > luecke_max:
                erg.append((start, ende))
                start = None
    return erg


def _ziffer(b, box):
    """Segmente a … g in der Ziffernbox prüfen → Ziffer oder None."""
    x0, y0, x1, y1 = box
    w, h = x1 - x0 + 1, y1 - y0 + 1
    px = b.load()
    bits = []
    for zx0, zy0, zx1, zy1 in SEGMENT_ZONEN:
        xs = range(max(0, x0 + int(zx0 * w)), x0 + max(int(zx1 * w), int(zx0 * w) + 1))
        ys = range(y0 + int(zy0 * h), y0 + max(int(zy1 * h), int(zy0 * h) + 1))
        if not len(xs) or not len(ys):
            return None
        bits.append(int(sum(1 for x in xs for y in ys if px[x, y]) / (len(xs) * len(ys)) > 0.25))
    bits = tuple(bits)
    if bits in SEGMENTE:
        return SEGMENTE[bits]
    nah = {z for m, z in SEGMENTE.items() if sum(a != c for a, c in zip(m, bits)) == 1}
    return nah.pop() if len(nah) == 1 else None


def ziffern_lesen(bild):
    """7-Segment-Zahl in einem (schon gedrehten) Ausschnitt → (Zahl oder None, Binärbild, Zeichenboxen).
    Lieber gar kein Wert als ein falscher: Ist eine große Ziffer unlesbar, gibt es None."""
    g = bild.convert("L")
    if g.height < 90:
        g = g.resize((max(1, int(g.width * 90 / g.height)), 90), Image.BICUBIC)
    b = segmente_binaer(g)
    best = None
    for s in (0, -0.1, -0.2, -0.3, 0.1):                # kursive Ziffern (oben nach rechts) gerade rücken
        w, h = b.size
        bs = b.transform((w + int(abs(s) * h), h), Image.AFFINE, (1, s, -abs(s) * h if s > 0 else 0, 0, 1, 0),
                         fill=0)
        tinte = sum(1 for v in _spalten(bs) if v >= 2)  # gerade Ziffern belegen die wenigsten Spalten
        if best is None or tinte < best[0]:
            best = (tinte, bs)
    b = best[1]
    w, h = b.size
    px = b.load()
    zeichen = []
    for x0, x1 in _laeufe(_spalten(b), max(2, h * 0.03)):
        zeilen = [sum(1 for x in range(x0, x1 + 1) if px[x, y]) for y in range(h)]
        r = _laeufe(zeilen, 1, max(2, int(h * 0.08)))
        if r:
            y0, y1 = max(r, key=lambda t: t[1] - t[0])
            zeichen.append((x0, y0, x1, y1))
    if not zeichen:
        return None, b, []
    gross = max(z[3] - z[1] for z in zeichen)
    grosse = [z for z in zeichen if z[3] - z[1] >= 0.6 * gross]
    # gemeinsame Ziffernhöhe/-breite: „7“, „4“ oder „1“ haben keine Segmente ganz oben/unten bzw. links
    oben, unten = min(z[1] for z in grosse), max(z[3] for z in grosse)
    hoehe = unten - oben + 1
    breiten = [z[2] - z[0] + 1 for z in grosse if z[2] - z[0] + 1 >= 0.35 * hoehe]
    breite = max(breiten) if breiten else int(hoehe * 0.5)
    text, nachkomma = "", False
    for z in zeichen:
        hz, wz = z[3] - z[1] + 1, z[2] - z[0] + 1
        if hz < 0.25 * gross and wz < 0.25 * gross:     # Dezimalpunkt (unten) oder Störfleck
            if z[3] > h * 0.5 and text and not nachkomma:
                text, nachkomma = text + ".", True
            continue
        if hz < 0.3 * gross:
            if text:
                break
            continue
        schmal = wz < 0.3 * max(hz, hoehe if z in grosse else hz)
        if z in grosse:
            if nachkomma and text.endswith(".") is False and len(text.split(".")[1]):
                break                                   # große Ziffer nach Nachkommastellen: gehört nicht dazu
            if schmal:
                d = "1" if hz > 0.7 * hoehe else None
            else:
                d = _ziffer(b, (max(0, z[2] - breite + 1), oben, z[2], unten))
            if d is None:
                return None, b, zeichen
            text += d
        else:                                           # kleine Ziffern hinter großen: Nachkommastellen
            if not text:
                continue
            d = "1" if schmal else _ziffer(b, z)
            if d is None:
                break
            if not nachkomma:
                text, nachkomma = text + ".", True
            text += d
    text = text.rstrip(".")
    if not text or (len(text.split(".")[0]) > 1 and text.startswith("0")):
        return None, b, zeichen
    return float(text), b, zeichen


def anzeige_ausschnitt(bild, rechteck, drehung):
    w, h = bild.size
    x1, y1, x2, y2 = rechteck
    return bild.crop((int(x1 * w), int(y1 * h), int(x2 * w), int(y2 * h))).rotate(drehung, expand=True)


def anzeige_lesen(bild, cfg, drehung=None):
    """Liest Temperatur und Luftfeuchte aus dem Bild. drehung None = alle vier probieren, die glaubwürdigste nehmen.
    → {"drehung", "temp", "rlf", "bilder": {art: Binärbild}}"""
    felder = {art: cfg.get(f"anzeige_{art}") for art in ("temp", "rlf")}
    felder = {k: v for k, v in felder.items() if v and len(v) == 4}
    ergebnisse = []
    for d in ((drehung,) if drehung in (0, 90, 180, 270) else (0, 90, 180, 270)):
        erg = {"drehung": d, "bilder": {}}
        punkte = 0
        for art, r in felder.items():
            wert, binaer, _ = ziffern_lesen(anzeige_ausschnitt(bild, r, d))
            erg["bilder"][art] = binaer
            unten, oben = ANZEIGE_GRENZEN[art]
            if wert is not None and unten <= wert <= oben:
                erg[art] = wert
                punkte += len(str(wert).replace(".0", "").replace(".", "")) + 2
        ergebnisse.append((punkte, erg))
    if not ergebnisse:
        return {"drehung": drehung or 0, "bilder": {}}
    beste = max(p for p, _ in ergebnisse)
    erg = next(e for p, e in ergebnisse if p == beste)
    # Um 180° gedreht ergeben 7-Segment-Ziffern oft wieder eine Zahl (52 ↔ 25) – dann nicht raten, sondern fragen
    alle_felder = [e for p, e in ergebnisse if p == beste and all(a in e for a in felder)]
    if len(alle_felder) > 1:
        erg = dict(erg, unsicher=[(e["drehung"], e.get("temp"), e.get("rlf")) for e in alle_felder])
    return erg


def anzeige_zustand():
    return json_lesen(P().ordner / "anzeige.json", {})


def anzeige_auswerten(cfg, zeit, daten):
    """Nach jedem Foto (Licht an, Grow läuft): Anzeige ablesen und als Klimawert merken."""
    if not cfg.get("anzeige_an") or not (cfg.get("anzeige_temp") or cfg.get("anzeige_rlf")):
        return
    zustand = anzeige_zustand()
    try:
        erg = anzeige_lesen(Image.open(io.BytesIO(daten)).convert("RGB"), cfg, cfg.get("anzeige_drehung", 0))
    except Exception as e:
        erg = {}
        melde(f"Anzeige ablesen: {e}")
    werte = {k: erg[k] for k in ("temp", "rlf") if k in erg}
    zustand["zuletzt"] = {"zeit": zeit.isoformat(), **werte}
    noetig = [k for k in ("temp", "rlf") if cfg.get(f"anzeige_{k}")]
    if len(werte) < len(noetig):
        zustand.setdefault("fehler_seit", zeit.isoformat())
        json_schreiben(P().ordner / "anzeige.json", zustand)
        return
    zustand.pop("fehler_seit", None)
    # nur ein Feld markiert? Den anderen Wert vom letzten Eintrag übernehmen geht nicht – VPD braucht beide
    if len(werte) < 2:
        json_schreiben(P().ordner / "anzeige.json", zustand)
        return
    vorher = next((x for x in reversed(lade_klima()) if x.get("quelle") == "anzeige"), None)
    if (not ausreisser_offen("klima_anzeige") and vorher
            and datetime.now() - datetime.fromisoformat(vorher["zeit"]) < timedelta(minutes=KLIMA_SENSOR_MIN - 5)):
        json_schreiben(P().ordner / "anzeige.json", zustand)
        return
    zustand.pop("kandidat", None)
    json_schreiben(P().ordner / "anzeige.json", zustand)
    # unglaubwürdiger Sprung? Erst glauben, wenn die Kontrollmessung (Foto 10 Min. später) ihn bestätigt
    for w in klima_plausibel(werte, "anzeige", zeit.replace(microsecond=0)):
        try:
            klima_eintragen(w["temp"], w["rlf"], cfg.get("anzeige_fuer", 0), zeit=w["zeit"], quelle="anzeige")
        except ValueError as e:
            melde(f"Anzeige: Wert verworfen ({e})")


def bild_daten_url(bild, breite=320):
    import base64
    b = bild.convert("RGB")
    if b.width > breite:
        b = b.resize((breite, max(1, int(b.height * breite / b.width))))
    puffer = io.BytesIO()
    b.save(puffer, "PNG")
    return "data:image/png;base64," + base64.b64encode(puffer.getvalue()).decode()


def anzeige_foto(neu=False):
    """Foto (volle Auflösung) für die Einrichtung – im Speicher gehalten, damit Markieren und Testen dasselbe Bild
    benutzen."""
    kam = P()
    if neu or not getattr(kam, "anzeige_bild", None):
        with kam.foto_sperre:
            kam.anzeige_bild = foto_machen(lade_config(), 1)[0][1]
    return kam.anzeige_bild


def anzeige_einstellungen_lesen(form):
    wert = lambda k: form.get(k, [""])[0].strip()
    neu = {}
    for art in ("temp", "rlf"):
        roh = wert(f"anzeige_{art}")
        if not roh:
            neu[f"anzeige_{art}"] = []
            continue
        try:
            r = [round(float(v), 4) for v in roh.split(",")]
        except ValueError:
            raise ValueError(T("anzeige.fehler_feld")) from None
        if len(r) != 4 or not (0 <= r[0] < r[2] <= 1 and 0 <= r[1] < r[3] <= 1):
            raise ValueError(T("anzeige.fehler_feld"))
        neu[f"anzeige_{art}"] = r
    d = wert("drehung_wahl") or wert("anzeige_drehung")
    neu["anzeige_drehung"] = int(d) if d in ("0", "90", "180", "270") else None
    try:
        neu["anzeige_fuer"] = int(wert("anzeige_fuer") or 0)
    except ValueError:
        neu["anzeige_fuer"] = 0
    if not 0 <= neu["anzeige_fuer"] <= len(lade_config()["pflanzen"]):
        neu["anzeige_fuer"] = 0
    neu["anzeige_an"] = "anzeige_an" in form
    return neu


def anzeige_speichern(form, aktion):
    """aktion "testen": nur ablesen und zeigen; "speichern": Felder, Drehung, an/aus übernehmen."""
    neu = anzeige_einstellungen_lesen(form)
    test = dict(lade_config(), **neu)
    erg = None
    if neu["anzeige_temp"] or neu["anzeige_rlf"]:
        erg = anzeige_lesen(Image.open(io.BytesIO(anzeige_foto())).convert("RGB"), test, neu["anzeige_drehung"])
        if erg.get("unsicher") and aktion == "speichern":
            raise ValueError(T("anzeige.fehler_drehung"))
        if not erg.get("unsicher"):
            neu["anzeige_drehung"] = erg["drehung"]
    elif neu["anzeige_an"]:
        raise ValueError(T("anzeige.fehler_kein_feld"))
    if aktion == "speichern":
        if neu["anzeige_an"] and (not neu["anzeige_temp"] or not neu["anzeige_rlf"]):
            raise ValueError(T("anzeige.fehler_beide"))
        cfg = lade_config()
        cfg.update(neu)
        speichere_config(cfg)
        json_schreiben(P().ordner / "anzeige.json", {})
        melde(f"Anzeige ablesen {'an' if neu['anzeige_an'] else 'aus'} (Drehung {neu['anzeige_drehung']}°)")
    return neu, erg


def anzeige_karte():
    """Kleine Karte auf der Klima-Seite (nur Admins): Stand des Ablesens, Link zur Einrichtung."""
    c = lade_config()
    z = anzeige_zustand()
    if not c.get("anzeige_an"):
        text = T("anzeige.aus")
    elif z.get("fehler_seit"):
        text = '<span class="minus">' + T("anzeige.fehler_seit", zeit=html.escape(datum_zeit_kurz(z["fehler_seit"]))) + "</span>"
    elif z.get("zuletzt"):
        l = z["zuletzt"]
        text = T("anzeige.zuletzt", zeit=html.escape(datum_zeit_kurz(l["zeit"])),
                 temp=f'{l.get("temp", 0):g}', rlf=f'{l.get("rlf", 0):g}')
    else:
        text = T("anzeige.wartet")
    return (f'<div class="karte"><div style="display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap">'
            f'<h3 style="margin:0">📟 {T("anzeige.titel")}{hilfe_knopf("anzeige")}</h3>'
            f'<a href="/anzeige"><button type="button">{T("anzeige.einrichten")}</button></a></div>'
            f'<p class="klein" style="margin-bottom:0">{text}</p></div>')


def seite_schaerfe(meldung="", fehler=False):
    """Schärfe-Assistent (Linse von Hand drehen, Planty misst live) und – bei Kameras mit Fokusmotor – Autofokus."""
    c = lade_config()
    e = html.escape
    info = kamera_info()
    af = fokus_moeglich(info)
    sensor = str(info.get("sensor") or "")
    x1, y1, x2, y2 = schaerfe_bereich(punkte_fuer())
    if af:
        art = T("schaerfe.mit_motor")
    elif sensor.upper() == "OV5640":
        art = T("schaerfe.ov5640_ohne", fw=e(str(info.get("firmware") or "?")))
    else:
        art = T("schaerfe.ohne_motor", sensor=e(sensor or "?"))
    meldung_html = (f'<p class="{"minus" if fehler else "plus"}"><b>{e(meldung)}</b></p>' if meldung else "")
    assistent = f"""<div class="karte"><h3 style="margin-top:0">🔍 {T("schaerfe.titel")}{hilfe_knopf("schaerfe")}</h3>
{meldung_html}{kamera_info_html(info)}<p>{art}</p>
<p><button type="button" id="sch-knopf" onclick="schUmschalten()">▶ {T("schaerfe.start")}</button>
<button type="button" onclick="schBest=0;schZeigen()">{T("schaerfe.best_vergessen")}</button>
<a href="/faq#linse">{T("schaerfe.anleitung_link")}</a></p>
<div style="display:flex;gap:18px;flex-wrap:wrap;align-items:flex-start">
<div style="position:relative;max-width:640px;flex:1 1 320px"><img id="sch-bild" alt="" style="width:100%;border-radius:8px;background:var(--bg);min-height:120px;display:block">
<div title="{e(T("schaerfe.bereich"))}" style="position:absolute;left:{x1 * 100:.1f}%;top:{y1 * 100:.1f}%;width:{(x2 - x1) * 100:.1f}%;height:{(y2 - y1) * 100:.1f}%;border:2px dashed #ffd400;border-radius:6px;pointer-events:none"></div></div>
<div style="flex:1 1 220px;min-width:220px"><div class="klein">{T("schaerfe.wert")}</div>
<div id="sch-zahl" style="font-size:52px;font-weight:700;line-height:1.1">–</div>
<div id="sch-trend" style="font-size:20px;min-height:28px"></div>
<div style="background:var(--bg);border-radius:8px;height:22px;overflow:hidden;margin:8px 0"><div id="sch-balken" style="height:100%;width:0;background:var(--plus);transition:width .3s"></div></div>
<div class="klein" id="sch-best">{T("schaerfe.best_leer")}</div>
<div class="klein" id="sch-hinweis" style="margin-top:8px"></div></div></div>
<p class="klein">{T("schaerfe.erklaerung")}</p></div>"""
    fokus = ""
    if af:
        modus = c.get("fokus_modus", "aus")
        wert = int(c.get("fokus_wert", STANDARD["fokus_wert"]))
        letzt = json_lesen(P().ordner / "fokus.json", {})
        stand = ""
        if letzt.get("zeit"):
            stand = (T("fokus.stand_fehler", zeit=e(datum_zeit_kurz(letzt["zeit"])), fehler=e(letzt["fehler"])) if letzt.get("fehler")
                     else T("fokus.stand", zeit=e(datum_zeit_kurz(letzt["zeit"])), wert=int(letzt.get("wert", 0)), max=FOKUS_MAX))
        optionen = "".join(f'<option value="{m}"{" selected" if m == modus else ""}>{T("fokus.modus_" + m)}</option>' for m in FOKUS_MODI)
        fokus = f"""<div class="karte"><h3 style="margin-top:0">🎯 {T("fokus.titel")}</h3>
<form method="post" action="/fokus"><input type="hidden" name="aktion" value="speichern">
<label>{T("fokus.modus")}</label><select name="fokus_modus">{optionen}</select>
<label>{T("fokus.position", max=FOKUS_MAX)}</label>
<div style="display:flex;gap:10px;align-items:center"><input type="range" name="fokus_wert" id="fokus-wert" min="0" max="{FOKUS_MAX}" value="{wert}" style="flex:1"
oninput="this.nextElementSibling.value=this.value" onchange="fokusBewegen(this.value)"><output style="min-width:3em">{wert}</output></div>
<p class="klein">{T("fokus.position_hilfe")}</p>
<p><button>{T("fokus.speichern")}</button> <button type="button" id="af-knopf" onclick="autofokus()">⚡ {T("fokus.jetzt")}</button>
<span id="af-stand" class="klein">{stand}</span></p></form><p class="klein">{T("fokus.erklaerung")}</p></div>"""
    texte = json.dumps({"start": "▶ " + T("schaerfe.start"), "stop": "⏸ " + T("schaerfe.stop"), "besser": "↑ " + T("schaerfe.besser"),
                        "schlechter": "↓ " + T("schaerfe.schlechter"), "gleich": "→ " + T("schaerfe.gleich"),
                        "best": T("schaerfe.best"), "dunkel": T("schaerfe.dunkel"), "fehler": T("schaerfe.fehler"),
                        "af_laeuft": T("fokus.laeuft")}).replace("<", "\\u003c")
    skript = """<script>
const schT=%s;let schAn=false,schBest=0,schLetzt=[],schUrl=null,schVor=null;
function schZeigen(w){const z=document.getElementById("sch-zahl"),b=document.getElementById("sch-balken");
if(w!==undefined){z.textContent=w;schBest=Math.max(schBest,w)}
const jetzt=schLetzt.length?schLetzt.reduce((a,x)=>a+x,0)/schLetzt.length:0;
b.style.width=(schBest?Math.min(100,jetzt/schBest*100):0)+"%%";
document.getElementById("sch-best").textContent=schBest?schT.best.replace("{wert}",schBest):"";}
function schHolen(){if(!schAn)return;fetch("schaerfe.jpg?t="+Date.now()).then(r=>{if(!r.ok)throw new Error(r.status);
const w=+r.headers.get("X-Planty-Schaerfe"),h=+r.headers.get("X-Planty-Helligkeit");return r.blob().then(b=>({b,w,h}))})
.then(({b,w,h})=>{if(schUrl)URL.revokeObjectURL(schUrl);schUrl=URL.createObjectURL(b);document.getElementById("sch-bild").src=schUrl;
schLetzt.push(w);if(schLetzt.length>3)schLetzt.shift();const t=document.getElementById("sch-trend");
if(schVor!==null)t.textContent=w>schVor*1.03?schT.besser:w<schVor*0.97?schT.schlechter:schT.gleich;schVor=w;
document.getElementById("sch-hinweis").textContent=h<%d?schT.dunkel:"";schZeigen(w);setTimeout(schHolen,250)})
.catch(()=>{document.getElementById("sch-hinweis").textContent=schT.fehler;setTimeout(schHolen,3000)})}
function schUmschalten(){schAn=!schAn;document.getElementById("sch-knopf").textContent=schAn?schT.stop:schT.start;if(schAn){schVor=null;schHolen()}}
function fokusBewegen(v){fetch("fokus",{method:"POST",body:new URLSearchParams({aktion:"bewegen",fokus_wert:v})});schVor=null}
function autofokus(){const k=document.getElementById("af-knopf");k.disabled=true;
fetch("fokus",{method:"POST",body:new URLSearchParams({aktion:"auto"})}).then(()=>afStand())}
function afStand(){fetch("fokus/status").then(r=>r.json()).then(d=>{const s=document.getElementById("af-stand");
if(d.laeuft){s.textContent=schT.af_laeuft.replace("{prozent}",d.prozent);setTimeout(afStand,1000)}
else{s.textContent=d.meldung||"";document.getElementById("af-knopf").disabled=false;
if(!d.fehler&&d.wert!==undefined){const r=document.getElementById("fokus-wert");if(r){r.value=d.wert;r.nextElementSibling.value=d.wert}}}})}
</script>""" % (texte, FOKUS_MIN_HELL)
    return seite(T("schaerfe.titel"), assistent + fokus + skript, aktiv="einstellungen")


def fokus_post(form):
    """POST /k/<id>/fokus: aktion speichern (Formular), bewegen / auto (aus dem Skript, Antwort JSON).
    Gibt (Meldung, Fehler, als_json) zurück."""
    aktion = form.get("aktion", [""])[0]
    als_json = aktion in ("bewegen", "auto")
    if not fokus_moeglich():
        return T("fokus.nicht_moeglich"), True, als_json
    if aktion == "auto":
        autofokus_starten()
        return T("fokus.gestartet"), False, True
    try:
        wert = int(form.get("fokus_wert", [""])[0])
    except ValueError:
        return T("fehler.zahl", feld=T("fokus.position", max=FOKUS_MAX)), True, als_json
    if not 0 <= wert <= FOKUS_MAX:
        return T("fehler.bereich", feld=T("fokus.position", max=FOKUS_MAX), von=0, bis=FOKUS_MAX), True, als_json
    cfg = lade_config()
    if aktion == "bewegen":
        if AUTOFOKUS.get(P().id, {}).get("laeuft") or not P().foto_sperre.acquire(timeout=20):
            return T("kamera.beschaeftigt"), True, True
        try:
            fokus_setzen(cfg, wert)
        finally:
            P().foto_sperre.release()
        return "", False, True
    if aktion != "speichern":
        return T("http.nicht_gefunden"), True, False
    modus = form.get("fokus_modus", [""])[0]
    if modus not in FOKUS_MODI:
        return T("http.ungueltig"), True, False
    cfg.update(fokus_modus=modus, fokus_wert=wert)
    speichere_config(cfg)
    melde(f"Fokus: {modus}" + (f", Linse {wert}" if modus == "manuell" else ""))
    if modus == "auto":
        autofokus_starten()
        return T("fokus.gespeichert_auto"), False, False
    return T("meldung.gespeichert"), False, False


def seite_anzeige(meldung="", fehler=False, werte=None, erg=None):
    c = dict(lade_config(), **(werte or {}))
    e = html.escape
    meldung = f'<p class="{"minus" if fehler else "plus"}"><b>{e(meldung)}</b></p>' if meldung else ""
    feld = lambda art: ",".join(f"{v:g}" for v in (c.get(f"anzeige_{art}") or []))
    # noch nie eingerichtet: Drehung automatisch erkennen lassen
    dreh = c.get("anzeige_drehung") if werte is not None or lade_config().get("anzeige_temp") else None
    drehungen = (f'<option value="">{T("anzeige.drehung_auto")}</option>'
                 + "".join(f'<option value="{d}"{" selected" if dreh == d else ""}>{d}°</option>'
                           for d in (0, 90, 180, 270)))
    fuer = "".join(f'<option value="{i}"{" selected" if c.get("anzeige_fuer", 0) == i else ""}>{e(klima_fuer_text(c, i))}</option>'
                   for i in range(len(c["pflanzen"]) + 1))
    ergebnis = ""
    if erg is not None:
        zeilen = ""
        for art, einheit in (("temp", "°C"), ("rlf", "%")):
            if not c.get(f"anzeige_{art}"):
                continue
            w = erg.get(art)
            wert_text = (f'<b class="plus">{w:g} {einheit}</b>' if w is not None
                         else f'<b class="minus">{T("anzeige.nicht_lesbar")}</b>')
            bild = erg["bilder"].get(art)
            zeilen += (f'<div style="display:flex;gap:12px;align-items:center;margin:6px 0;flex-wrap:wrap">'
                       f'<span style="min-width:150px">{T("klima." + art)}: {wert_text}</span>'
                       + (f'<img src="{bild_daten_url(bild, 220)}" alt="" style="max-height:70px;background:#000;border-radius:4px">' if bild else "")
                       + "</div>")
        wahl = ""
        if erg.get("unsicher"):
            knoepfe = "".join(
                f'<button form="anzeige-form" name="drehung_wahl" value="{d}" style="margin:4px 6px 0 0">{d}°: '
                f'{"–" if t is None else f"{t:g} °C"} · {"–" if r is None else f"{r:g} %"}</button>'
                for d, t, r in erg["unsicher"])
            wahl = f'<p class="minus"><b>{T("anzeige.unsicher")}</b></p><p>{knoepfe}</p>'
        ergebnis = (f'<div class="karte" id="anz-ergebnis"><h3 style="margin-top:0">🔎 {T("anzeige.ergebnis", drehung=erg["drehung"])}</h3>{wahl}{zeilen}'
                    f'<p class="klein">{T("anzeige.ergebnis_text")}</p></div>')
    js_text = lambda t: json.dumps(t).replace("<", "\\u003c")
    laedt, fehler_text = js_text(T("anzeige.laedt")), js_text(T("anzeige.foto_fehler"))
    js = (f"<script>var LAEDT={laedt},FEHLER={fehler_text};</script>"
          + """<script>
(function(){
 var bild=document.getElementById("anz-bild"),rahmen=document.getElementById("anz-rahmen"),start=null;
 function feld(){return document.querySelector('input[name="anz-feld"]:checked').value}
 function zeigen(){["temp","rlf"].forEach(function(a){
   var v=document.getElementById("anzeige_"+a).value.split(",").map(Number),k=document.getElementById("kasten-"+a);
   if(v.length!=4||isNaN(v[0])){k.hidden=true;return}
   k.hidden=false;k.style.left=v[0]*100+"%";k.style.top=v[1]*100+"%";k.style.width=(v[2]-v[0])*100+"%";k.style.height=(v[3]-v[1])*100+"%";});}
 function pos(ev){var r=bild.getBoundingClientRect();return[Math.min(1,Math.max(0,(ev.clientX-r.left)/r.width)),Math.min(1,Math.max(0,(ev.clientY-r.top)/r.height))]}
 rahmen.addEventListener("pointerdown",function(ev){ev.preventDefault();start=pos(ev);rahmen.setPointerCapture(ev.pointerId)});
 rahmen.addEventListener("pointermove",function(ev){if(!start)return;var p=pos(ev);
   document.getElementById("anzeige_"+feld()).value=[Math.min(start[0],p[0]),Math.min(start[1],p[1]),Math.max(start[0],p[0]),Math.max(start[1],p[1])].map(function(x){return x.toFixed(4)}).join(",");zeigen()});
 rahmen.addEventListener("pointerup",function(){start=null;var f=document.querySelectorAll('input[name="anz-feld"]');
   if(f[0].checked&&!document.getElementById("anzeige_rlf").value){f[1].checked=true}});
 document.getElementById("anz-loeschen").addEventListener("click",function(){document.getElementById("anzeige_"+feld()).value="";zeigen()});
 // Neues Foto: nur das Bild tauschen – die gesetzten Rahmen bleiben stehen und lassen sich danach anpassen
 var neu=document.getElementById("anz-neu"),hinweis=document.getElementById("anz-neu-text"),hinweisText=hinweis.textContent;
 neu.addEventListener("click",function(){
   neu.disabled=true;hinweis.textContent=LAEDT;bild.style.opacity=".45";
   var b=new Image();
   b.onload=function(){bild.src=b.src;bild.style.opacity="";neu.disabled=false;hinweis.textContent=hinweisText;var e=document.getElementById("anz-ergebnis");if(e)e.hidden=true};
   b.onerror=function(){bild.style.opacity="";neu.disabled=false;hinweis.textContent=FEHLER};
   b.src=bild.src.split("?")[0]+"?neu=1&t="+Date.now();
 });
 zeigen();
})();
</script>""")
    kasten = lambda art, farbe: (f'<div id="kasten-{art}" hidden style="position:absolute;border:3px solid {farbe};'
                                 f'pointer-events:none;box-sizing:border-box"><span style="background:{farbe};color:#fff;'
                                 f'font-size:12px;padding:0 4px;position:absolute;top:-18px;left:-3px">{T("klima." + art + "_kurz")}</span></div>')
    inhalt = f"""{ergebnis}<div class="karte"><h3 style="margin-top:0">📟 {T("anzeige.titel")}{hilfe_knopf("anzeige")}</h3>{meldung}
<p>{T("anzeige.text")}</p>
<form method="post" action="/anzeige" id="anzeige-form">
<p><label style="display:inline"><input type="radio" name="anz-feld" value="temp" checked> {T("anzeige.feld_temp")}</label> &nbsp;
<label style="display:inline"><input type="radio" name="anz-feld" value="rlf"> {T("anzeige.feld_rlf")}</label> &nbsp;
<button type="button" id="anz-loeschen">{T("anzeige.feld_loeschen")}</button></p>
<div id="anz-rahmen" style="position:relative;display:inline-block;max-width:100%;touch-action:none;cursor:crosshair;user-select:none">
<img id="anz-bild" src="/anzeige.jpg?t={int(time.time())}" alt="" draggable="false" style="display:block;max-width:100%;height:auto">
{kasten("temp", "#d9480f")}{kasten("rlf", "#1971c2")}</div>
<p style="display:flex;gap:10px;align-items:center;flex-wrap:wrap"><button type="button" id="anz-neu">📷 {T("anzeige.neues_foto")}</button>
<span class="klein" id="anz-neu-text">{T("anzeige.neues_foto_hilfe")}</span></p>
<p class="klein">{T("anzeige.ziehen")}</p>
<input type="hidden" id="anzeige_temp" name="anzeige_temp" value="{feld("temp")}">
<input type="hidden" id="anzeige_rlf" name="anzeige_rlf" value="{feld("rlf")}">
<div class="zwei" style="gap:0 12px"><div><label>{T("anzeige.drehung")}</label><select name="anzeige_drehung">{drehungen}</select></div>
<div><label>{T("anzeige.fuer")}</label><select name="anzeige_fuer">{fuer}</select></div></div>
<label><input type="checkbox" name="anzeige_an"{" checked" if c.get("anzeige_an") else ""}> {T("anzeige.an")}</label>
<p style="display:flex;gap:8px;flex-wrap:wrap"><button name="aktion" value="testen">🔎 {T("anzeige.testen")}</button>
<button name="aktion" value="speichern">{T("knopf.speichern")}</button></p></form></div>{js}"""
    return seite(T("anzeige.titel"), inhalt, aktiv="klima")


# ---------------------------------------------------------------- Substrat feucht oder trocken?
# Nasse Erde ist dunkler als trockene, Perlite/Sand-Krümel bleiben hell. Gemessen wird darum im markierten Erdbereich
# (ohne Grünes): Median der Helligkeit geteilt durch die hellsten 5 % – das gleicht Belichtung und Lampe aus.
# Beim Einmessen sagt man Planty „ist gerade feucht“ bzw. „ist gerade trocken“; dazwischen wird eingeordnet.
SUBSTRAT_MAX = 3000
SUBSTRAT_STUFEN = ((0.66, "feucht"), (0.33, "mittel"), (-1, "trocken"))


def substrat_merkmal(bild, rechteck):
    """Kennzahl der Erdoberfläche (0–1, kleiner = dunkler = feuchter) oder None (zu wenig freie Erde zu sehen)."""
    if len(rechteck or []) != 4:
        return None
    w, h = bild.size
    x1, y1, x2, y2 = rechteck
    ausschnitt = bild.convert("RGB").crop((int(x1 * w), int(y1 * h), max(int(x1 * w) + 1, int(x2 * w)),
                                           max(int(y1 * h) + 1, int(y2 * h))))
    if ausschnitt.width * ausschnitt.height > 40000:
        ausschnitt.thumbnail((200, 200))
    hell = sorted(0.299 * r + 0.587 * g + 0.114 * b for r, g, b in ausschnitt.getdata()
                  if not (2 * g - r - b > 0.04 * (r + g + b) or (r > 150 and g > 130 and b < 0.6 * g)))   # Grün, Gelbtafel
    if len(hell) < 200:
        return None
    # Bezug: die hellsten 2 % des ganzen Bildes (Perlite, Topfrand, Etiketten) – gleicht Belichtung und Lampe aus,
    # auch wenn in der Erde selbst keine hellen Krümel liegen
    hist = bild.convert("L").histogram()
    rest, oben = sum(hist) * 0.02, 255
    while oben > 0 and rest > 0:
        rest -= hist[oben]
        oben -= 1
    if oben < 20:
        return None                     # zu dunkel (Licht aus)
    return round(min(1.5, hell[len(hell) // 2] / oben), 4)


def lade_substrat():
    return json_lesen(P().ordner / "substrat.json", [])


def substrat_einordnen(cfg, f):
    """(Anteil 0–1 zwischen trocken und feucht, Stufe) oder (None, None) ohne Einmessen."""
    nass, trocken = cfg.get("substrat_nass") or [], cfg.get("substrat_trocken") or []
    if f is None or not nass or not trocken:
        return None, None
    n, t = statistics.median(nass), statistics.median(trocken)
    if abs(t - n) < 0.01:
        return None, None
    anteil = min(1.0, max(0.0, (t - f) / (t - n)))
    return anteil, next(stufe for grenze, stufe in SUBSTRAT_STUFEN if anteil >= grenze)


def substrat_auswerten(cfg, zeit, bild):
    f = substrat_merkmal(bild, cfg.get("substrat_rechteck"))
    if f is None:
        return
    with P().sperre:
        liste = lade_substrat()
        liste = (liste + [{"zeit": zeit.isoformat(), "f": f}])[-SUBSTRAT_MAX:]
        json_schreiben(P().ordner / "substrat.json", liste)
    anteil, stufe = substrat_einordnen(cfg, f)
    if anteil is None or not cfg.get("substrat_warnen"):
        return
    vorher = substrat_einordnen(cfg, liste[-2]["f"])[0] if len(liste) > 1 else None
    if anteil < 0.2 and vorher is not None and vorher < 0.2 and not zustand("substrat_trocken"):
        zustand("substrat_trocken", True)
        warnen("substrat_trocken", "warn.substrat_trocken", {"prozent": f"{anteil * 100:.0f}"})
    elif anteil > 0.5 and zustand("substrat_trocken"):
        zustand("substrat_trocken", False)
        warnungen_erledigen(lambda w: w["art"] == "substrat_trocken", "Substrat wieder feucht")


def substrat_kachel(c):
    liste = lade_substrat()
    if not c.get("substrat_rechteck"):
        return (f'<a class="kachel" href="/substrat" style="text-decoration:none;color:inherit"><div class="titel">🟫 {T("substrat.titel")}</div>'
                f'<div class="zahl">–</div><div class="klein">{T("substrat.einrichten")}</div></a>')
    x = liste[-1] if liste else None
    anteil, stufe = substrat_einordnen(c, x["f"] if x else None)
    if anteil is None:
        zahl, unter = "?", T("substrat.einmessen") if x else T("substrat.noch_kein_wert")
    else:
        farbe = {"feucht": "var(--plus)", "mittel": "var(--akzent)", "trocken": "var(--gefahr)"}[stufe]
        zahl = f'<span style="color:{farbe}">{T("substrat.stufe_" + stufe)}</span>'
        unter = T("substrat.anteil", prozent=f"{anteil * 100:.0f}", zeit=html.escape(datum_zeit_kurz(x["zeit"])))
    return (f'<a class="kachel" href="/substrat" style="text-decoration:none;color:inherit"><div class="titel">🟫 {T("substrat.titel")}</div>'
            f'<div class="zahl">{zahl}</div><div class="klein">{unter}</div></a>')


def substrat_diagramm(c, liste):
    """Verlauf der letzten 3 Tage (Kennzahl bzw. eingeordnet 0–100 %)."""
    grenze = (datetime.now() - timedelta(days=3)).isoformat()
    punkte = [x for x in liste if x["zeit"] >= grenze]
    if len(punkte) < 2:
        return ""
    eingemessen = substrat_einordnen(c, punkte[-1]["f"])[0] is not None
    werte = [(substrat_einordnen(c, x["f"])[0] * 100 if eingemessen else x["f"] * 100) for x in punkte]
    t0 = datetime.fromisoformat(punkte[0]["zeit"]).timestamp()
    t1 = max(t0 + 1, datetime.fromisoformat(punkte[-1]["zeit"]).timestamp())
    lo, hi = (0, 100) if eingemessen else (min(werte) - 2, max(werte) + 2)
    pts = " ".join(f"{(datetime.fromisoformat(x['zeit']).timestamp() - t0) / (t1 - t0) * 600:.1f},"
                   f"{150 - (v - lo) / max(1e-6, hi - lo) * 140:.1f}" for x, v in zip(punkte, werte))
    unten, oben = (T("substrat.stufe_trocken"), T("substrat.stufe_feucht")) if eingemessen else (T("substrat.heller"), T("substrat.dunkler"))
    if not eingemessen:
        unten, oben = oben, unten
    return (f'<svg viewBox="0 0 600 160" style="width:100%;height:auto;background:var(--bg);border-radius:8px">'
            f'<polyline fill="none" stroke="var(--akzent)" stroke-width="2" points="{pts}"/>'
            f'<text x="4" y="14" font-size="11" fill="currentColor">{html.escape(oben)}</text>'
            f'<text x="4" y="156" font-size="11" fill="currentColor">{html.escape(unten)}</text></svg>')


def seite_substrat(meldung="", fehler=False):
    c = lade_config()
    e = html.escape
    liste = lade_substrat()
    meldung = f'<p class="{"minus" if fehler else "plus"}"><b>{e(meldung)}</b></p>' if meldung else ""
    m = [x for x in lese_messungen() if x.get("gemessen") == "1"]
    foto = f'/foto?f={urllib.parse.quote(m[-1]["datei"])}' if m else ""
    r = c.get("substrat_rechteck") or []
    aktuell = liste[-1] if liste else None
    anteil, stufe = substrat_einordnen(c, aktuell["f"] if aktuell else None)
    if aktuell is None:
        stand = T("substrat.noch_kein_wert")
    elif anteil is None:
        stand = T("substrat.wert_roh", f=f'{aktuell["f"]:.3f}', zeit=e(datum_zeit_kurz(aktuell["zeit"])))
    else:
        stand = T("substrat.wert", stufe=T("substrat.stufe_" + stufe), prozent=f"{anteil * 100:.0f}",
                  zeit=e(datum_zeit_kurz(aktuell["zeit"])))
    n_nass, n_trocken = len(c.get("substrat_nass") or []), len(c.get("substrat_trocken") or [])
    rahmen_js = """<script>(function(){var bild=document.getElementById("sub-bild"),rahmen=document.getElementById("sub-rahmen"),
k=document.getElementById("sub-kasten"),feld=document.getElementById("substrat_rechteck"),start=null;if(!bild)return;
function zeigen(){var v=feld.value.split(",").map(Number);if(v.length!=4||isNaN(v[0])){k.hidden=true;return}k.hidden=false;
k.style.left=v[0]*100+"%";k.style.top=v[1]*100+"%";k.style.width=(v[2]-v[0])*100+"%";k.style.height=(v[3]-v[1])*100+"%"}
function pos(ev){var r=bild.getBoundingClientRect();return[Math.min(1,Math.max(0,(ev.clientX-r.left)/r.width)),Math.min(1,Math.max(0,(ev.clientY-r.top)/r.height))]}
rahmen.addEventListener("pointerdown",function(ev){ev.preventDefault();start=pos(ev);rahmen.setPointerCapture(ev.pointerId)});
rahmen.addEventListener("pointermove",function(ev){if(!start)return;var p=pos(ev);feld.value=[Math.min(start[0],p[0]),Math.min(start[1],p[1]),
Math.max(start[0],p[0]),Math.max(start[1],p[1])].map(function(x){return x.toFixed(4)}).join(",");zeigen()});
rahmen.addEventListener("pointerup",function(){start=null});zeigen()})()</script>"""
    bild_html = (f'<div id="sub-rahmen" style="position:relative;display:inline-block;max-width:100%;touch-action:none;cursor:crosshair;user-select:none">'
                 f'<img id="sub-bild" src="{foto}" alt="" draggable="false" style="display:block;max-width:100%;height:auto">'
                 f'<div id="sub-kasten" hidden style="position:absolute;border:3px solid #8a5a2b;pointer-events:none;box-sizing:border-box"></div></div>'
                 if foto else f'<p>{T("substrat.kein_foto")}</p>')
    oben = f"""<div class="karte"><h3 style="margin-top:0">🟫 {T("substrat.titel")}</h3>{meldung}
<p><b>{stand}</b></p>{substrat_diagramm(c, liste)}
<form method="post" action="/substrat" style="margin-top:12px"><p>{T("substrat.einmessen_text")}</p>
<p style="display:flex;gap:8px;flex-wrap:wrap"><button name="aktion" value="nass"{"" if aktuell else " disabled"}>💧 {T("substrat.ist_feucht")} ({n_nass})</button>
<button name="aktion" value="trocken"{"" if aktuell else " disabled"}>☀ {T("substrat.ist_trocken")} ({n_trocken})</button>
<button name="aktion" value="vergessen" class="gefahr" onclick="return confirm({e(json.dumps(T("substrat.vergessen_frage")))})">{T("substrat.vergessen")}</button></p></form></div>"""
    bereich = f"""<div class="karte"><h3 style="margin-top:0">{T("substrat.bereich_titel")}</h3><p>{T("substrat.bereich_text")}</p>
<form method="post" action="/substrat">{bild_html}
<input type="hidden" id="substrat_rechteck" name="substrat_rechteck" value="{",".join(f"{v:g}" for v in r)}">
<label><input type="checkbox" name="substrat_warnen"{" checked" if c.get("substrat_warnen") else ""}> {T("substrat.warnen")}</label>
<p><button name="aktion" value="speichern">{T("knopf.speichern")}</button></p></form></div>{rahmen_js}"""
    inhalt = (oben + bereich) if r else (bereich + oben)         # erst den Erdbereich markieren, dann einmessen
    return seite(T("substrat.titel"), inhalt, aktiv="substrat")


def substrat_post(form):
    wert = lambda k: form.get(k, [""])[0].strip()
    c = lade_config()
    aktion = wert("aktion")
    if aktion in ("nass", "trocken"):
        liste = lade_substrat()
        if not liste or datetime.now() - datetime.fromisoformat(liste[-1]["zeit"]) > timedelta(hours=3):
            raise ValueError(T("substrat.kein_frischer_wert"))
        schl = f"substrat_{aktion}"
        c[schl] = ((c.get(schl) or []) + [liste[-1]["f"]])[-10:]
        speichere_config(c)
        melde(f"Substrat eingemessen: „{'feucht' if aktion == 'nass' else 'trocken'}“ = {liste[-1]['f']:.3f}")
        return T("substrat.gemerkt")
    if aktion == "vergessen":
        c.update(substrat_nass=[], substrat_trocken=[])
        speichere_config(c)
        melde("Substrat: Einmessen zurückgesetzt")
        return T("substrat.vergessen_ok")
    if aktion == "speichern":
        text = wert("substrat_rechteck")
        r = []
        if text:
            try:
                r = [round(float(x), 4) for x in text.split(",")]
            except ValueError:
                r = []
            if len(r) != 4 or not (0 <= r[0] < r[2] <= 1 and 0 <= r[1] < r[3] <= 1) or (r[2] - r[0]) * (r[3] - r[1]) < 0.002:
                raise ValueError(T("substrat.bereich_ungueltig"))
        if r != c.get("substrat_rechteck"):
            c.update(substrat_nass=[], substrat_trocken=[])      # anderer Bereich: alte Einmessung passt nicht mehr
            json_schreiben(P().ordner / "substrat.json", [])
        c.update(substrat_rechteck=r, substrat_warnen="substrat_warnen" in form)
        speichere_config(c)
        if r:
            m = [x for x in lese_messungen() if x.get("gemessen") == "1"]
            if m:                                                 # gleich einen ersten Wert vom letzten Foto
                try:
                    with Image.open(P().fotos / m[-1]["datei"]) as b:
                        substrat_auswerten(c, datetime.fromisoformat(m[-1]["zeit"]), b)
                except OSError:
                    pass
        return T("substrat.gespeichert")
    raise ValueError(T("http.nicht_gefunden"))


def tagebuch_karte():
    """Kleine Karte in der Übersicht: die letzten drei Einträge und ein Link zum Tagebuch."""
    eintraege = sorted(lade_tagebuch(), key=lambda x: x["zeit"], reverse=True)
    pflanzen, start = tagebuch_kontext("")
    fmt = lade_config()["datumsformat"]
    inhalt = "".join(f'<div class="klein" style="margin-top:8px">{datum_text(x["zeit"][:10], fmt)}</div>'
                     + tagebuch_eintrag_html(x, "", pflanzen, start, knoepfe=False) for x in eintraege[:3])
    return (f'<div class="karte"><div style="display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap">'
            f'<h3 style="margin:0">{T("tagebuch.titel")}{hilfe_knopf("tagebuch")}</h3><a href="/tagebuch#formular"><button type="button">'
            f'{T("tagebuch.neu_knopf")}</button></a></div>'
            + (inhalt + f'<p class="klein"><a href="/tagebuch">{T("tagebuch.alle_eintraege", n=len(eintraege))}</a></p>'
               if eintraege else f'<p class="klein">{T("tagebuch.leer_kurz")}</p>') + '</div>')


def seite_start(tag=""):
    cfg = lade_config()
    if cfg.get("modus") == "frei":
        return seite_frei(tag)
    messungen = lese_messungen()
    if not cfg["grow_laeuft"] and not messungen:
        grows = fruehere_grows()
        return seite(T("seite.uebersicht"), f'<div class="karte"><p>{T("start.leer")}</p>'
                     + (f'<p class="klein">{T("start.fruehere", n=len(grows))}</p>' if grows else "")
                     + '</div>' + netz_status(), aktiv="start")
    infos = korrigiere(messungen)
    tage = tageswerte(messungen)
    umgehaengt = {i["seit"][:10] for i in infos[1:]}
    letzte = messungen[-1] if messungen else None
    heute = tage[-1] if tage else None
    n = len(cfg["pflanzen"])
    schnitt, gesamt = durchschnitt(tage)
    zusammen = T("start.alle_zusammen") if n > 1 else ""

    if heute and len(tage) == 1:
        unter = T("start.erster_tag")
    elif heute and heute["laeuft"]:
        unter = T("start.vorlaeufig")
    else:
        unter = T("start.tagesmedian")
    kacheln = [
        (wachstum_titel(heute) + zusammen, pct(heute["wachstum"]) if heute else "–",
         unter + (" " + T("start.fotos_anzahl", n=heute["anzahl"]) if heute else "")),
        (T("start.schnitt"), pct(schnitt), T("start.seit", tag=tage[0]["tag"]) if tage else ""),
        (T("start.gesamt"), pct(gesamt), T("start.seit_beginn")),
        (T("start.blattflaeche") + zusammen, f"{heute['flaeche']:.2f} %" if heute else "–",
         T("start.umgerechnet", nr=len(infos)) if len(infos) > 1 else T("start.anteil")),
    ]
    symbole = ["📈", "📅", "🏁", "🍃"]
    k_html = "".join(f'<div class="kachel"><div class="titel">{s} {a}</div><div class="zahl">{b}</div>'
                     f'<div class="klein">{c}</div></div>' for s, (a, b, c) in zip(symbole, kacheln))
    tag, seit = grow_tag(cfg, messungen)
    infos_k = []
    if tag:
        infos_k.append(T("start.tag", tag=tag, seit=f"{seit:%d.%m.%Y}"))
    beginn, kamera = grow_beginn(cfg["pflanzen"], cfg.get("grow_start") or (messungen[0]["zeit"] if messungen else ""))
    keim_tage = (kamera - beginn).days if beginn and kamera else 0
    if keim_tage > 0:
        infos_k.append(T("start.keimphase", n=keim_tage))
    infos_k.append(standort_text(cfg))
    if lampe_text(cfg):
        infos_k.append(lampe_text(cfg))
    if not cfg["grow_laeuft"]:
        infos_k.append(T("start.kein_grow_aktiv"))
    elif licht_plan(cfg) or sonnenzeiten(cfg) is not None or cfg.get("licht_art", "kunstlicht") == "kunstlicht":
        infos_k.append(licht_jetzt(cfg))      # Tageslicht ohne Lichtplan steht schon beim Standort
    infos_k.append(T("start.intervall", n=cfg["intervall_minuten"]))
    if letzte:
        infos_k.append(T("start.letztes_foto_um", zeit=letzte["zeit"][11:16]))
    vorschau = (f'<img src="/foto?f={urllib.parse.quote(letzte["datei"])}" alt="">' if letzte else "")
    grow_name = html.escape(cfg["grow_name"]) or (T("start.mein_grow") if n == 1 else T("start.n_pflanzen", n=n))
    held = f"""<div class="held"><div class="text">
<div class="oben">📷 {html.escape(cfg["name"])} · {T("start.grow") if cfg["grow_laeuft"] else T("start.grow_abgeschlossen")}</div>
<h2>{grow_name}{hilfe_knopf("uebersicht")}</h2>
<div class="infos">{"".join(f'<span class="info">{html.escape(t)}</span>' for t in infos_k)}</div>
{pflanzen_chips(cfg, messungen, tage)}</div>{vorschau}</div>"""

    pflanzen_html = ""
    if n > 1:
        status = pflanzen_status(cfg, messungen)
        zeilen_p = ""
        serien = []
        for i, (name, farbe, tage_p, st, art) in enumerate(status):
            h = tage_p[-1] if tage_p and tage_p[-1]["laeuft"] else None
            s_p, _ = durchschnitt(tage_p)
            fl = "%.2f %%" % h["flaeche"] if h else "–"
            hk = herkunft_text(cfg["pflanzen"][i].get("herkunft", ""))
            zeilen_p += (f'<tr><td><span style="color:{farbe}">●</span> {i + 1}. {html.escape(name)}'
                         f'{" <span class=klein>" + hk + "</span>" if hk else ""}'
                         f'<br><span class="klein">{html.escape(sorte_text(cfg["pflanzen"][i]))}</span></td>'
                         f'<td>{fl}</td><td>{pct(h["wachstum"]) if h else "–"}</td>'
                         f'<td>{pct(s_p)}</td><td class="klein">{html.escape(st)}</td></tr>')
            punkte_p = [(datetime.fromisoformat(m["zeit"]), m["werte"][i]) for m in messungen
                        if m["zaehlt"] and i < len(m["werte"]) and m["werte"][i] is not None]
            serien.append({"name": name, "farbe": farbe, "punkt": farbe, "punkte": punkte_p, "tage": tage_p})
        verbunden = any(art == "verbunden" for *_, art in status)
        pflanzen_html = f"""<div class="karte"><h3 style="margin-top:0">{T("start.einzeln.titel")}{hilfe_knopf("werte")}</h3>
<table><tr><th>{T("start.einzeln.pflanze")}</th><th>{T("start.einzeln.flaeche")}</th><th>{T("start.einzeln.wachstum")}</th><th>{T("start.schnitt")}</th><th>{T("start.einzeln.status")}</th></tr>{zeilen_p}</table>
{f'<p class="klein">{T("start.einzeln.verbunden")}</p>' if verbunden else ''}
{svg_flaeche(serien, infos, T("diagramm.je_pflanze"))}</div>"""

    zeilen = "".join(
        f'<tr><td>{t["tag"]}{" " + T("start.laeuft") if t["laeuft"] else ""}{" 📷" if t["tag"] in umgehaengt else ""}</td><td>{t["flaeche"]:.2f} %</td><td>{pct(t["wachstum"])}</td>'
        f'<td>{t["anzahl"]}</td></tr>' for t in reversed(tage))
    if keim_tage > 0:
        erster = date.fromisoformat(tage[0]["tag"]) if tage else kamera
        for i in range((erster - beginn).days - 1, -1, -1):
            d = beginn + timedelta(days=i)
            zeilen += (f'<tr style="color:var(--leise)"><td>{d.isoformat()}</td>'
                       f'<td colspan="3">{T("start.keimphase_zeile") if d < kamera else "–"}</td></tr>')
    foto = ""
    if letzte:
        q = urllib.parse.quote(letzte["datei"])
        aus = letzte["ausgeschlossen"]
        legende = T("start.legende_mehrere") if n > 1 else T("start.legende_eine")
        foto = (f'<div class="zwei"><div><div class="klein">{T("start.letztes_foto", zeit=letzte["zeit"].replace("T", " "), hell=letzte["helligkeit"])}'
                f'{" – <b>" + T("start.nicht_gewertet") + "</b>" if aus else ""}</div>'
                f'<img class="foto" src="/foto?f={q}"></div>'
                f'<div><div class="klein">{legende}</div>'
                f'<img class="foto" src="/overlay?f={q}"></div></div>'
                f'<form method="post" action="/werten" style="margin:8px 0 0">'
                f'<input type="hidden" name="zeit" value="{html.escape(letzte["zeit"])}">'
                f'<input type="hidden" name="werten" value="{1 if aus else 0}">'
                f'<button class="{"" if aus else "gefahr"}" title="{T("start.nicht_werten_hilfe")}">'
                f'{T("start.wieder_werten") if aus else T("start.nicht_werten")}</button></form>')
    knoepfe = ""
    if cfg["grow_laeuft"]:
        knoepfe = f"""<div style="margin-top:12px;display:flex;gap:10px;align-items:center;flex-wrap:wrap">
<form method="post" action="/jetzt" style="margin:0"><button>{T("start.jetzt_foto")}</button></form>
<a href="/umhaengen"><button type="button">{T("start.umhaengen")}</button></a>
<form method="post" action="/tauschen" style="margin:0" onsubmit="return confirm({html.escape(json.dumps(T("start.tauschen_frage")))})">
<button title="{html.escape(T("start.tauschen_hilfe"))}">{T("start.tauschen")}</button></form>
<span class="klein">{T("start.foto_licht", n=cfg["intervall_minuten"], licht=html.escape(licht_text(cfg)))}</span></div>"""
    return seite(T("seite.uebersicht"), f"""
{held}
{netz_status()}
<div class="kacheln">{k_html}{vpd_kachel(cfg)}{substrat_kachel(cfg)}</div>
<div class="karte">{svg_diagramme(tage, messungen, infos)}</div>
{pflanzen_html}
<div class="karte">{foto}{knoepfe}</div>
{zusatz_karte()}
{ausreisser_karte()}
{tagebuch_karte()}
{klima_karte()}
<div class="karte"><h3 style="margin-top:0">{T("start.tage")}{zusammen}{hilfe_knopf("werte")}</h3><table><tr><th>{T("start.tage.tag")}</th><th>{T("start.tage.flaeche")}</th>
<th>{T("start.tage.wachstum")}</th><th>{T("start.tage.fotos")}</th></tr>{zeilen}</table></div>
<div class="karte"><h3 style="margin-top:0">{T("start.protokoll")}{hilfe_knopf("protokoll")}</h3>
<p class="klein">{T("start.protokoll_hilfe", pfad=f"daten/kameras/{P().id}/planty.log")}
<a href="/daten.csv" download="planty-messungen.csv">{T("start.csv")}</a></p>
<p><a href="/fehlerbericht"><button type="button">{T("fb.knopf")}</button></a></p><pre>{html.escape(chr(10).join(reversed(P().log)))}</pre></div>
""", nachladen=True, aktiv="start")


def tagebuch_kontext(grow):
    """(pflanzen, startdatum) des laufenden oder eines abgeschlossenen Grows – für Namen und „Tag X“."""
    if not grow:
        cfg = lade_config()
        start = cfg.get("grow_start") or ""
        pflanzen = cfg["pflanzen"]
        if not start:
            m = lese_messungen()
            start = m[0]["zeit"] if m else ""
    else:
        try:
            g = json.loads((tagebuch_ordner(grow) / "grow.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            g = {}
        pflanzen, start = g.get("pflanzen") or [], g.get("grow_start") or ""
    return pflanzen, grow_beginn(pflanzen, start)[0]


def tagebuch_eintrag_html(e, grow, pflanzen, start, knoepfe=True):
    art = e.get("art") if e.get("art") in TAGEBUCH_ARTEN else "notiz"
    arten = {"notiz": T("tagebuch.art.notiz"), "beobachtung": T("tagebuch.art.beobachtung"),
             "pflege": T("tagebuch.art.pflege").split(" (")[0], "problem": T("tagebuch.art.problem")}
    g = urllib.parse.quote(grow)
    pfl = "".join(f' <span style="color:{pflanzen_farbe(n)}">●</span> {html.escape(pflanzen[n - 1]["name"])}'
                  for n in e.get("pflanzen", []) if 1 <= n <= len(pflanzen))
    fotos = "".join(f'<a href="/tagebuch.jpg?grow={g}&f={urllib.parse.quote(f)}" target="_blank">'
                    f'<img src="/tagebuch.jpg?grow={g}&f={urllib.parse.quote(f)}" alt="" loading="lazy"></a>'
                    for f in e.get("fotos", []))
    k = ""
    if knoepfe:
        k = (f'<a class="tb-knopf" href="/tagebuch?grow={g}&bearbeiten={e["id"]}#formular">{T("tagebuch.bearbeiten")}</a>'
             f'<form method="post" action="/tagebuch/loeschen" style="display:inline;margin:0" '
             f'onsubmit="return confirm(tbTexte.loeschen)"><input type="hidden" name="grow" value="{html.escape(grow)}">'
             f'<input type="hidden" name="id" value="{e["id"]}"><button class="tb-knopf">{T("tagebuch.loeschen")}</button></form>')
    return (f'<div class="eintrag {art}" id="e-{e["id"]}" data-art="{art}">'
            f'<div class="klein">{e["zeit"][11:16]} · {TAGEBUCH_SYMBOL[art]} {arten[art]}'
            f'{" · 📌 " + T("tagebuch.gemerkt_kurz") if e.get("merken") else ""}{pfl} {k}</div>'
            f'<div class="text">{html.escape(e.get("text", ""))}</div>'
            + (f'<div class="tb-fotos">{fotos}</div>' if fotos else "") + '</div>')


def tagebuch_gemerkt_html(mit_knopf=True):
    gemerkt = tagebuch_gemerkt()
    if not gemerkt:
        return ""
    fmt = lade_config()["datumsformat"]
    zeilen = ""
    for grow, e in gemerkt:
        knopf = ""
        if mit_knopf:
            knopf = (f'<form method="post" action="/tagebuch/merken" style="display:inline;margin:0">'
                     f'<input type="hidden" name="grow" value="{html.escape(grow)}"><input type="hidden" name="id" value="{e["id"]}">'
                     f'<input type="hidden" name="merken" value="0"><button class="tb-knopf">{T("tagebuch.erledigt")}</button></form>')
        herkunft = html.escape(grow) if grow else T("tagebuch.dieser_grow")
        zeilen += (f'<div class="eintrag"><div class="klein">{datum_text(e["zeit"][:10], fmt)} · {herkunft} {knopf}</div>'
                   f'<div class="text">{html.escape(e.get("text", ""))}</div></div>')
    return (f'<div class="karte"><h3 style="margin-top:0">{T("tagebuch.gemerkt_titel")}</h3>'
            f'<p class="klein">{T("tagebuch.gemerkt_hilfe")}</p>{zeilen}</div>')


def seite_tagebuch(grow="", bearbeiten="", meldung="", form=None):
    cfg = lade_config()
    try:
        ordner = tagebuch_ordner(grow)
    except ValueError:
        grow, ordner = "", P().ordner
    pflanzen, start = tagebuch_kontext(grow)
    eintraege = lade_tagebuch(ordner)
    fmt = cfg["datumsformat"]
    e = html.escape
    # Auswahl: laufender Grow / frühere Grows
    grows = [g["name"] for g in fruehere_grows()]
    wahl = ""
    if grows:
        opts = f'<option value=""{"" if grow else " selected"}>{T("tagebuch.aktuell")}</option>' + "".join(
            f'<option value="{e(g)}"{" selected" if g == grow else ""}>{e(g)}</option>' for g in reversed(grows))
        wahl = (f'<select onchange="location.href=\'tagebuch?grow=\'+encodeURIComponent(this.value)" '
                f'style="max-width:100%">{opts}</select>')
    # Formular (neu oder bearbeiten)
    alt = next((x for x in eintraege if x["id"] == bearbeiten), None) if bearbeiten else None
    f = form or {}
    fw = lambda k, std="": (f.get(k) or [std])[0] if form else std
    text = fw("text", (alt or {}).get("text", ""))
    zeit = fw("zeit", ((alt or {}).get("zeit") or datetime.now().replace(second=0, microsecond=0).isoformat())[:16])
    art = fw("art", (alt or {}).get("art", "beobachtung"))
    gewaehlt = set(f.get("pflanze", [])) if form else {str(n) for n in (alt or {}).get("pflanzen", [])}
    merken = (fw("merken") == "on") if form else bool((alt or {}).get("merken"))
    arten = "".join(f'<option value="{a}"{" selected" if a == art else ""}>{TAGEBUCH_SYMBOL[a]} '
                    + {"notiz": T("tagebuch.art.notiz"), "beobachtung": T("tagebuch.art.beobachtung"),
                       "pflege": T("tagebuch.art.pflege"), "problem": T("tagebuch.art.problem")}[a] + '</option>'
                    for a in TAGEBUCH_ARTEN)
    pfl = ""
    if len(pflanzen) > 1:
        pfl = (f'<label>{T("tagebuch.pflanzen")}</label><div>' + "".join(
            f'<label style="display:inline;margin-right:14px"><input type="checkbox" name="pflanze" value="{i}"'
            f'{" checked" if str(i) in gewaehlt else ""}> <span style="color:{pflanzen_farbe(i)}">●</span> {e(x["name"])}</label>'
            for i, x in enumerate(pflanzen, 1)) + '</div>')
    vorhanden = ""
    if alt and alt.get("fotos"):
        g = urllib.parse.quote(grow)
        vorhanden = (f'<label>{T("tagebuch.fotos_vorhanden")}</label><div class="tb-fotos">' + "".join(
            f'<label style="text-align:center"><img src="/tagebuch.jpg?grow={g}&f={urllib.parse.quote(x)}" alt="">'
            f'<input type="checkbox" name="foto_weg" value="{e(x)}"> {T("tagebuch.foto_entfernen")}</label>'
            for x in alt["fotos"]) + '</div>')
    kamerafoto = ""
    if not grow and cfg["grow_laeuft"] and not alt:
        kamerafoto = (f'<label><input type="checkbox" name="kamerafoto"{" checked" if fw("kamerafoto") == "on" else ""}> '
                      f'{T("tagebuch.kamerafoto")}</label>')
    formular_html = f"""<div class="karte" id="formular"><h3 style="margin-top:0">{T("tagebuch.bearbeiten_titel") if alt else T("tagebuch.neu_titel")}</h3>
{f'<p class="minus"><b>{e(meldung)}</b></p>' if meldung else ""}
<form method="post" action="/tagebuch" enctype="multipart/form-data">
<input type="hidden" name="grow" value="{e(grow)}"><input type="hidden" name="id" value="{e(alt["id"]) if alt else ""}">
<textarea name="text" maxlength="5000" required placeholder="{e(T("tagebuch.text_bsp"))}">{e(text)}</textarea>
<div class="zwei"><div><label>{T("tagebuch.art")}</label><select name="art">{arten}</select></div>
<div><label>{T("tagebuch.zeit")}</label><input type="datetime-local" name="zeit" value="{e(zeit)}"></div></div>
{pfl}{vorhanden}
<label>{T("tagebuch.fotos", n=TAGEBUCH_MAX_FOTOS)}</label><input type="file" name="dateien" accept="image/*" multiple>
{kamerafoto}
<label><input type="checkbox" name="merken"{" checked" if merken else ""}> {T("tagebuch.merken")}</label>
<p><button>{T("tagebuch.speichern")}</button>
{f'<a href="/tagebuch?grow={urllib.parse.quote(grow)}" style="margin-left:12px">{T("tagebuch.abbrechen")}</a>' if alt else ""}</p>
</form></div>"""
    if not ist_admin():
        formular_html = ""              # Wächter: nur lesen (die Karte bliebe sonst leer stehen)
    # Liste: neueste zuerst, nach Tagen gruppiert
    liste, tag_vorher = "", None
    for x in sorted(eintraege, key=lambda x: x["zeit"], reverse=True):
        tag = x["zeit"][:10]
        if tag != tag_vorher:
            nr = ""
            if start:
                try:
                    d = (date.fromisoformat(tag) - start).days + 1
                    nr = T("tagebuch.tag_nr", nr=d) + " · " if d >= 1 else ""
                except ValueError:
                    pass
            liste += f'<h3 class="tb-tag" data-tag="{tag}">{nr}{datum_text(tag, fmt)}</h3>'
            tag_vorher = tag
        liste += tagebuch_eintrag_html(x, grow, pflanzen, start)
    filter_knoepfe = (f'<button type="button" class="an" data-f="">{T("tagebuch.alle")}</button>' + "".join(
        f'<button type="button" data-f="{a}">{TAGEBUCH_SYMBOL[a]}</button>' for a in TAGEBUCH_ARTEN))
    js_texte = json.dumps({"loeschen": T("tagebuch.loeschen_frage")}).replace("</", "<\\/")
    kopf = T("tagebuch.titel_grow", name=e(grow)) if grow else T("tagebuch.titel")
    return seite(T("seite.tagebuch"), f"""
{tagebuch_gemerkt_html() if not grow else ""}
<div class="karte"><div style="display:flex;gap:12px;align-items:center;flex-wrap:wrap;justify-content:space-between">
<h2 style="margin:0">{kopf}</h2>{wahl}</div>
<p class="klein">{T("tagebuch.hilfe")}</p></div>
{formular_html}
<div class="karte"><div class="tb-filter" style="display:flex;gap:8px;flex-wrap:wrap;align-items:center">
<input type="text" id="tb-suche" placeholder="{e(T("tagebuch.suche"))}" style="flex:1;min-width:160px">{filter_knoepfe}</div>
{liste or f'<p class="klein">{T("tagebuch.leer")}</p>'}
<p class="klein" id="tb-nichts" style="display:none">{T("tagebuch.nichts_gefunden")}</p></div>
<script>const tbTexte={js_texte};
(function(){{let art="";const s=document.getElementById("tb-suche");
function filtern(){{const q=s.value.toLowerCase();let n=0;
document.querySelectorAll(".eintrag[data-art]").forEach(d=>{{const ok=(!art||d.dataset.art==art)&&(!q||d.textContent.toLowerCase().includes(q));
d.style.display=ok?"":"none";if(ok)n++}});
document.querySelectorAll(".tb-tag").forEach(h=>{{let x=h.nextElementSibling,sicht=false;
while(x&&!x.classList.contains("tb-tag")){{if(x.style.display!="none")sicht=true;x=x.nextElementSibling}}h.style.display=sicht?"":"none"}});
document.getElementById("tb-nichts").style.display=n||!document.querySelector(".eintrag[data-art]")?"none":""}}
s.addEventListener("input",filtern);
document.querySelectorAll(".tb-filter button").forEach(b=>b.addEventListener("click",()=>{{art=b.dataset.f;
document.querySelectorAll(".tb-filter button").forEach(c=>c.classList.toggle("an",c==b));filtern()}}))}})()</script>
""", aktiv="tagebuch")


def seite_umhaengen():
    c = lade_config()
    infos = korrigiere(lese_messungen())
    liste = "".join(
        f'<tr><td>📷 {i["nr"]}</td><td>{i["seit"].replace("T", " ") if i["seit"] else T("umhaengen.messbeginn")}</td>'
        f'<td>×{i["faktor"]:.3f}</td><td>{html.escape(i["notiz"])}</td></tr>' for i in infos)
    tabelle = f"""<h4>{T("umhaengen.positionen")}</h4>
<table><tr><th>{T("umhaengen.position")}</th><th>{T("umhaengen.seit")}</th><th>{T("umhaengen.massstab")}</th><th>{T("umhaengen.notiz")}</th></tr>{liste}</table>
<p class="klein">{T("umhaengen.massstab_hilfe")}</p>"""
    if pause_info() or not c["grow_laeuft"]:   # Schritt 2 steht im Hinweis oben auf der Seite
        return seite(T("seite.umhaengen"), f'<div class="karte">{tabelle}</div>')
    return seite(T("seite.umhaengen"), f"""<div class="karte">
<h3 style="margin-top:0">{T("umhaengen.titel")}{hilfe_knopf("umhaengen")}</h3>
{T("umhaengen.anleitung", n=SERIE, stunden=PAUSE_MAX_MIN // 60)}
<form method="post" action="/umhaengen/start" style="margin:0">
<p><button>{T("umhaengen.starten")}</button> <a href="/">{T("knopf.abbrechen")}</a></p></form>
{tabelle}
</div>""")


def kamera_sicherheit_html(c):
    """Zeile in den Einstellungen: Ist die Verbindung zur Kamera verschlüsselt, welches Zertifikat ist gemerkt?"""
    if not c["kamera_url"]:
        return f'<p class="klein">{T("zuordnen.keine_kamera")}</p>'
    if not c["kamera_url"].startswith("https://"):
        return f'<p class="klein minus">⚠ {T("kamera.unverschluesselt")}</p>'
    if not c.get("kamera_zertifikat"):
        return f'<p class="klein">🔒 {T("kamera.verschluesselt_neu")}</p>'
    return (f'<p class="klein">🔒 {T("kamera.verschluesselt", fp=fingerabdruck_kurz(c["kamera_zertifikat"]))} '
            f'<button type="submit" formaction="/kamera_vertrauen" formnovalidate class="tb-knopf" '
            f'onclick="return confirm({html.escape(json.dumps(T("kamera.vertrauen_frage")))})">'
            f'{T("kamera.vertrauen")}</button></p>')


def live_html():
    """Knopf „Livebild“: zeigt laufend frische Bilder der Kamera (zum Ausrichten), nur solange eingeschaltet."""
    return (f'<p><button type="button" id="live-knopf" onclick="liveUmschalten()">📹 {T("live.an")}</button>{hilfe_knopf("livebild")}</p>'
            '<img id="live" alt="" style="max-width:100%;border-radius:8px;display:none">'
            '<script>var liveLauf=false;function liveUmschalten(){liveLauf=!liveLauf;var b=document.getElementById("live"),'
            'k=document.getElementById("live-knopf");k.textContent=liveLauf?' + json.dumps("⏹ " + T("live.aus")) + ':'
            + json.dumps("📹 " + T("live.an")) + ';b.style.display=liveLauf?"block":"none";if(liveLauf)liveNeu()}'
            'function liveNeu(){if(!liveLauf)return;var n=new Image();n.onload=function(){document.getElementById("live").src=n.src;'
            'setTimeout(liveNeu,300)};n.onerror=function(){setTimeout(liveNeu,3000)};n.src="live.jpg?t="+Date.now()}</script>')


def bild_titel(k):
    return {"bild_helligkeit": T("bild.helligkeit"), "bild_kontrast": T("bild.kontrast"),
            "bild_saettigung": T("bild.saettigung"), "bild_schaerfe": T("bild.schaerfe"),
            "bild_entrauschen": T("bild.entrauschen"), "bild_qualitaet": T("bild.qualitaet"),
            "bild_nachtmodus": T("bild.nachtmodus"), "bild_verstaerkung_max": T("bild.verstaerkung_max"),
            "bild_weissabgleich": T("bild.weissabgleich"), "bild_wb_verstaerkung": T("bild.wb_verstaerkung"),
            "bild_wb_modus": T("bild.wb_modus"), "bild_effekt": T("bild.effekt"), "bild_bpc": T("bild.bpc"),
            "bild_wpc": T("bild.wpc"), "bild_gamma": T("bild.gamma"), "bild_linse": T("bild.linse"),
            "bild_dcw": T("bild.dcw"), "bild_spiegeln": T("bild.spiegeln"),
            "bild_kopfueber": T("bild.kopfueber")}[k]


def bild_formular(c, testfoto=False):
    """Bild und Belichtung: alle Regler der früheren Kamera-Webseite, dauerhaft gespeichert und vor jedem
    Foto an die Kamera geschickt (auch nach einem Neustart der Kamera)."""
    e = html.escape
    art = {k: (a, b) for k, _, a, b, _ in BILD}
    info = kamera_info() if _aktuell.get() else {}
    sensor = info.get("sensor")

    def regler(k, lo, hi, titel=None):
        v = int(c.get(k, STANDARD[k]))
        return (f'<label>{titel or bild_titel(k)}</label><div style="display:flex;gap:10px;align-items:center">'
                f'<input type="range" name="{k}" min="{lo}" max="{hi}" value="{v}" style="flex:1" '
                f'oninput="this.nextElementSibling.value=this.value"><output style="min-width:3em">{v}</output></div>')

    def schalter(k):
        return (f'<label><input type="checkbox" name="{k}" value="1"{" checked" if int(c.get(k, STANDARD[k])) else ""}>'
                f' {bild_titel(k)}</label>')

    def auswahl(k, namen):
        v = int(c.get(k, STANDARD[k]))
        return (f'<label>{bild_titel(k)}</label><select name="{k}">'
                + "".join(f'<option value="{w}"{" selected" if w == v else ""}>{e(n)}</option>'
                          for w, n in zip(art[k][1], namen)) + "</select>")

    def regler_k(k):
        b = bereich(k, sensor)
        return regler(k, *b) if b else ""
    manuell = c.get("belichtung") == "manuell"
    aufl = int(c.get("foto_aufloesung", 15))
    aufl_html = (f'<label>{T("bild.aufloesung")}</label><select name="foto_aufloesung">'
                 + "".join(f'<option value="{w}"{" selected" if w == aufl else ""}>{n}</option>'
                           for w, n in FOTO_AUFLOESUNGEN.items()) + "</select>")
    lo, hi = bereich("bild_verstaerkung_max", sensor)
    kopf = (kamera_info_html(info) + f'<p><a href="/schaerfe"><button type="button">🔍 {T("schaerfe.titel")}</button></a> '
            f'<span class="klein">{T("schaerfe.link_hilfe")}</span></p><p class="klein">{T("bild.nur_diese_kamera")}'
            + (f' {T("bild.sensor_bereiche", sensor=e(sensor))}' if sensor else "") + "</p>") if _aktuell.get() else ""
    teil = (kopf + f'<h4 style="margin:4px 0">{T("bild.teil_belichtung")} {hilfe_knopf("belichtung")}</h4>'
            f'<label>{T("form.belichtung_modus")}</label><select name="belichtung" onchange="belichtungZeigen(this.value)">'
            f'<option value="auto"{"" if manuell else " selected"}>{T("form.belichtung_auto")}</option>'
            f'<option value="manuell"{" selected" if manuell else ""}>{T("form.belichtung_manuell")}</option></select>'
            f'<div id="bel-auto"{" style=display:none" if manuell else ""}>'
            + regler("helligkeit_korrektur", *bereich("helligkeit_korrektur", sensor), T("form.helligkeit_korrektur"))
            + schalter("bild_nachtmodus")
            + f'<label>{bild_titel("bild_verstaerkung_max")}</label><input type="number" name="bild_verstaerkung_max" '
              f'min="{lo}" max="{hi}" value="{int(c.get("bild_verstaerkung_max", STANDARD["bild_verstaerkung_max"]))}">'
            + f'</div><div id="bel-manuell"{"" if manuell else " style=display:none"}>'
            + regler("belichtungszeit", *bereich("belichtungszeit", sensor), T("form.belichtungszeit"))
            + regler("verstaerkung", *bereich("verstaerkung", sensor), T("form.verstaerkung"))
            + '</div>'
            + f'<h4 style="margin:14px 0 4px">{T("bild.teil_bild")} {hilfe_knopf("bildwerte")}</h4>'
            + "".join(regler_k(k) for k in ("bild_helligkeit", "bild_kontrast", "bild_saettigung", "bild_schaerfe",
                                            "bild_entrauschen", "bild_qualitaet"))
            + aufl_html
            + f'<h4 style="margin:14px 0 4px">{T("bild.teil_farbe")} {hilfe_knopf("farbe")}</h4>'
            + schalter("bild_weissabgleich") + schalter("bild_wb_verstaerkung")
            + auswahl("bild_wb_modus", [T("bild.wb_auto"), T("bild.wb_sonnig"), T("bild.wb_bewoelkt"),
                                        T("bild.wb_buero"), T("bild.wb_zuhause")])
            + auswahl("bild_effekt", [T("bild.effekt_keiner"), T("bild.effekt_negativ"), T("bild.effekt_grau"),
                                      T("bild.effekt_rot"), T("bild.effekt_gruen"), T("bild.effekt_blau"),
                                      T("bild.effekt_sepia")])
            + f'<div class="klein">{T("bild.effekt_hinweis")}</div>'
            + f'<details style="margin-top:10px"><summary>{T("bild.teil_experte")} {hilfe_knopf("experte")}</summary>'
            + "".join(schalter(k) for k in ("bild_spiegeln", "bild_kopfueber", "bild_linse", "bild_gamma",
                                             "bild_bpc", "bild_wpc", "bild_dcw"))
            + "</details>")
    standard = {k: STANDARD[k] for k in [b[0] for b in BILD] + list(BELICHTUNG_BEREICH) + ["foto_aufloesung"]}
    standard["belichtung"] = "auto"
    namen = json.dumps(["belichtung", "foto_aufloesung"] + list(BELICHTUNG_BEREICH) + [b[0] for b in BILD])
    js = ('<script>function belichtungZeigen(m){document.getElementById("bel-auto").style.display=m=="auto"?"":"none";'
          'document.getElementById("bel-manuell").style.display=m=="manuell"?"":"none"}'
          'function bildStandard(k){var f=k.form,s=' + json.dumps(standard) + ';for(var n in s){var x=f.elements[n];if(!x)continue;'
          'if(x.type=="checkbox")x.checked=!!s[n];else{x.value=s[n];if(x.nextElementSibling&&x.nextElementSibling.tagName=="OUTPUT")'
          'x.nextElementSibling.value=s[n]}}belichtungZeigen("auto")}</script>')
    knoepfe = f'<p><button type="button" onclick="bildStandard(this)">↺ {T("bild.standard")}</button>'
    if testfoto:
        knoepfe += (f' <button type="button" onclick="testfoto()">📷 {T("form.testfoto")}</button> '
                    f'<span class="klein" id="testinfo"></span></p><img id="testbild" alt="" '
                    f'style="max-width:100%;border-radius:8px;display:none">'
                    '<script>function testfoto(){var f=document.querySelector("[name=belichtung]").form,q=new URLSearchParams();'
                    + namen + '.forEach(function(n){var x=f.elements[n];if(!x)return;if(x.type=="checkbox"){if(x.checked)q.set(n,"1")}else q.set(n,x.value)});'
                    'q.set("test","1");var b=document.getElementById("testbild"),i=document.getElementById("testinfo");i.textContent='
                    + json.dumps(T("form.testfoto_laeuft")) + ';b.onload=function(){i.textContent="";b.style.display="block"};'
                    'b.onerror=function(){i.textContent=' + json.dumps(T("form.testfoto_fehler")) + '};'
                    'var ef=f.elements.bild_effekt;b.style.filter=ef?(' + json.dumps(EFFEKT_FILTER) + ')[ef.value]||"none":"none";'
                    'b.src="vorschau.jpg?"+q+"&t="+Date.now()}</script>')
    else:
        knoepfe += "</p>"
    return teil + js + f'<div class="klein">{T("form.belichtung_hilfe")}</div>' + knoepfe


def formular(c, abschnitte, anzahl_waehlbar=False, schritte=False, loeschen=False):
    """Eingabefelder für Einrichtung und Einstellungen – dieselben Felder an beiden Stellen.
    loeschen=True (nur Einstellungen): Knöpfe zum Löschen der Messbilder bei der Aufbewahrung."""
    e = html.escape

    def feld(name, titel, wert, typ="text", extra="", hilfe=""):
        if isinstance(wert, float) and wert.is_integer():
            wert = int(wert)                # 33 statt 33.0
        return (f'<label>{titel}</label><input type="{typ}" name="{name}" '
                f'value="{e("" if wert is None else str(wert))}" {extra}>'
                + (f'<div class="klein">{hilfe}</div>' if hilfe else ""))

    def haken(name, titel, an):
        return f'<label><input type="checkbox" name="{name}" {"checked" if an else ""}> {titel}</label>'

    teile = []
    if "kamera" in abschnitte:
        teile.append((T("form.kamera"),
                      feld("name", T("form.kamera_name"), c["name"],
                           extra=f'required maxlength="60" placeholder="{T("form.kamera_name_bsp")}"')
                      + feld("kamera_url", T("form.kamera_url"), c["kamera_url"],
                             extra=('required ' if c["kamera_url"] or not loeschen else '') + 'placeholder="https://planty-cam1.local"',
                             hilfe=T("form.kamera_url_hilfe"))
                      + f'<label>{T("form.kamera_passwort")}</label><input type="password" name="kamera_passwort" '
                        f'autocomplete="new-password" placeholder="{e(T("form.kamera_passwort_gespeichert") if c.get("kamera_passwort") else "")}">'
                      + f'<div class="klein">{T("form.kamera_passwort_hilfe")}</div>'
                      + (kamera_sicherheit_html(c) if loeschen else "")))
    if "pflanzen" in abschnitte:
        n = len(c["pflanzen"])
        inhalt = feld("grow_name", T("form.grow_name"), c["grow_name"],
                      extra=f'maxlength="60" placeholder="{T("form.grow_name_bsp")}"', hilfe=T("form.grow_name_hilfe"))
        if anzahl_waehlbar:
            opts = "".join(f'<option value="{i}"{" selected" if i == n else ""}>{i}</option>'
                           for i in range(1, MAX_PFLANZEN + 1))
            inhalt += (f'<label>{T("form.anzahl")}</label>'
                       f'<select name="anzahl" onchange="pflanzenZeigen(this.value)">{opts}</select>'
                       f'<div class="klein">{T("form.anzahl_hilfe")}</div>')
        for i in range(1, MAX_PFLANZEN + 1):
            if i > n and not anzahl_waehlbar:
                break
            name = c["pflanzen"][i - 1]["name"] if i <= n else T("pflanze.standardname", nr=i)
            herkunft = c["pflanzen"][i - 1].get("herkunft", "") if i <= n else ""
            typ = c["pflanzen"][i - 1].get("typ", "") if i <= n else ""
            hk = "".join(f'<option value="{h}"{" selected" if h == herkunft else ""}>{herkunft_text(h, leer=True)}</option>'
                         for h in HERKUNFT)
            inhalt += (f'<div class="pfl" data-nr="{i}"{"" if i <= n else " style=display:none"}>'
                       '<div style="display:grid;grid-template-columns:1fr auto;gap:0 10px;align-items:end"><div>'
                       + feld(f"pflanze{i}", f'<span style="color:{pflanzen_farbe(i)}">●</span> '
                              + T("form.pflanze_name", nr=i), name, extra='maxlength="40"')
                       + f'</div><div><label>{T("form.herkunft")}</label><select name="herkunft{i}" '
                       f'onchange="pflanzeExtras({i})">{hk}</select></div></div>'
                       + f'<div id="keim{i}">'
                       + feld(f"keimung{i}", T("form.keimung"), c["pflanzen"][i - 1].get("keimung", "") if i <= n else "",
                              "date", f'max="{date.today().isoformat()}"', hilfe=T("form.keimung_hilfe")) + '</div>'
                       + '<div class="zwei" style="gap:0 10px"><div>'
                       + feld(f"art{i}", T("form.art"), c["pflanzen"][i - 1].get("art", "") if i <= n else "",
                              extra=f'maxlength="40" list="arten" placeholder="{ART_STANDARD}" oninput="pflanzeExtras({i})"')
                       + f'<div class="klein" id="artprofil{i}"></div>'
                       + '</div><div>'
                       + feld(f"sorte{i}", T("form.sorte"), c["pflanzen"][i - 1].get("sorte", "") if i <= n else "",
                              extra=f'maxlength="80" placeholder="{html.escape(T("form.sorte_bsp"))}"')
                       + '</div></div>'
                       + f'<div id="typ{i}"><label>{T("form.typ")}</label><select name="typ{i}">'
                       + "".join(f'<option value="{x}"{" selected" if x == typ else ""}>{typ_text(x, leer=True)}</option>'
                                 for x in CANNABIS_TYPEN)
                       + '</select></div></div>')
        # Pflanzenart ↔ Pflanzenprofil: Vorschläge zuerst aus den Profilen, darunter je Pflanze, welches Profil passt
        profile = lade_profile()
        arten = list(dict.fromkeys([p["name"] for p in profile.values()]
                                   + [a.strip() for a in T("form.art_vorschlaege").split(",") if a.strip()]))
        inhalt += '<datalist id="arten">' + "".join(f'<option value="{html.escape(a)}">' for a in arten) + '</datalist>'
        wahl = "".join(f'<option value="{e(p["id"])}"{" selected" if c.get("profil") == p["id"] else ""}>{e(p["name"])}</option>'
                       for p in profile.values())
        # „Profil anlegen“: Profile gelten für alle Kameras, die Seite gibt es aber nur unter einer Kamera
        auto = grow_profil({**c, "profil": ""}, profile)
        auto_text = T("pp.automatisch", name=auto["name"]) if auto else T("pp.automatisch_keins")
        anlegen = ("/profile?bearbeiten=" if _aktuell.get() else
                   f"/k/{urllib.parse.quote(next(iter(KAMERAS)))}/profile?bearbeiten=" if KAMERAS else "")
        profil_block = (f'<div style="border-top:1px solid var(--linie);margin-top:14px;padding-top:4px">'
                   '<input type="hidden" name="profil_feld" value="1">'
                   f'<label>📚 {T("pp.profil")}</label><select name="profil" id="pp-wahl" onchange="ppAnzeigen()">'
                   f'<option value=""{"" if c.get("profil") in profile else " selected"}>{e(auto_text)}</option>{wahl}</select>'
                   f'<label>{T("form.startphase")}</label><select name="phase" id="pp-phase">'
                   f'<option value="">{T("klima.phase_keine")}</option>'
                   + "".join(f'<option value="{e(ph["id"])}"{" selected" if ph["id"] == c.get("phase") else ""}>{e(ph["name"])}</option>'
                             for ph in (grow_profil(c, profile) or {}).get("phasen", []))
                   + '</select>'
                   f'<div class="klein">{T("form.profil_hilfe")}</div>'
                   + (f'<a id="pp-anlegen" href="{e(anlegen)}" hidden></a>' if anlegen else "") + '</div>')
        pp_daten = [{"id": p["id"], "name": p["name"], "namen": p["namen"],
                     "phasen": [[ph["id"], ph["name"]] for ph in p["phasen"]]} for p in profile.values()]
        pp_texte = {"passt": T("form.art_profil", name="{name}"), "keins": T("form.art_kein_profil", art="{art}"),
                    "anlegen": T("form.profil_anlegen"), "auto": T("pp.automatisch", name="{name}"),
                    "auto_keins": T("pp.automatisch_keins"), "phase_keine": T("klima.phase_keine")}
        js = lambda d: json.dumps(d, ensure_ascii=False).replace("</", "<\\/")
        profil_block += ("<script>const ppDaten=" + js(pp_daten) + ",ppTexte=" + js(pp_texte)
                   + ",ppStandard=" + js(ART_STANDARD) + ",ppPhase=" + js(c.get("phase", "")) + ",ppMax=" + str(MAX_PFLANZEN) + """;
function ppFuer(art){const a=(art.trim()||ppStandard).toLowerCase();return ppDaten.find(p=>p.namen.includes(a))}
function ppAnzeigen(){const s=document.querySelector('[name=anzahl]'),n=s?+s.value:document.querySelectorAll('.pfl').length;
let auto=null;for(let i=1;i<=ppMax;i++){const a=document.querySelector('[name=art'+i+']'),d=document.getElementById('artprofil'+i);
if(!a||!d)continue;const p=ppFuer(a.value);if(i<=n&&p&&!auto)auto=p;d.replaceChildren();
const z=document.getElementById('pp-anlegen');if(p){d.textContent='📚 '+ppTexte.passt.replace('{name}',p.name)}else{
d.append(ppTexte.keins.replace('{art}',a.value.trim()||ppStandard)+' ');if(!z)continue;const l=document.createElement('a');
l.href=z.href+'&name='+encodeURIComponent(a.value.trim()||ppStandard)+'#editor';
l.target='_blank';l.rel='noopener';l.textContent=ppTexte.anlegen;d.append(l)}}
const w=document.getElementById('pp-wahl'),o=w.options[0];o.textContent=auto?ppTexte.auto.replace('{name}',auto.name):ppTexte.auto_keins;
const p=w.value?ppDaten.find(x=>x.id==w.value):auto,ph=document.getElementById('pp-phase'),alt=ph.value||ppPhase;
const l=p?p.phasen:[];ph.replaceChildren(new Option(ppTexte.phase_keine,''),...l.map(x=>new Option(x[1],x[0])));
ph.value=l.some(x=>x[0]==alt)?alt:(l.length?l[0][0]:'');ph.disabled=!l.length}
document.addEventListener('input',ev=>{if(/^art\\d+$/.test(ev.target.name||''))ppAnzeigen()});
document.addEventListener('change',ev=>{if((ev.target.name||'')=='anzahl')ppAnzeigen()});
ppAnzeigen()</script>""")
        inhalt += ("<script>const cannabisNamen=" + json.dumps(CANNABIS_NAMEN) + ";"
                   "function pflanzeExtras(i){const h=document.querySelector('[name=herkunft'+i+']'),"
                   "a=document.querySelector('[name=art'+i+']'),k=document.getElementById('keim'+i),"
                   "t=document.getElementById('typ'+i);if(!h||!a)return;"
                   "k.style.display=h.value=='samen'?'':'none';"
                   "t.style.display=cannabisNamen.includes((a.value.trim()||" + json.dumps(ART_STANDARD) + ").toLowerCase())?'':'none'}"
                   f"for(let i=1;i<={MAX_PFLANZEN};i++)pflanzeExtras(i)</script>")
        # viele gleiche Pflanzen (z. B. eine Aussaat): Angaben von Pflanze 1 auf alle übertragen
        inhalt += (f'<p id="wie1"{"" if n > 1 or anzahl_waehlbar else " hidden"}><button type="button" onclick="wieEins()">'
                   f'{T("form.wie_pflanze1")}</button></p>'
                   "<script>function wieEins(){const s=document.querySelector('[name=anzahl]'),"
                   f"n=s?+s.value:{n};for(let i=2;i<=n;i++){{for(const f of ['art','sorte','herkunft','keimung','typ'])"
                   "{const q=document.querySelector('[name='+f+'1]'),z=document.querySelector('[name='+f+i+']');"
                   "if(q&&z)z.value=q.value}pflanzeExtras(i)}if(window.ppAnzeigen)ppAnzeigen()}</script>")
        if anzahl_waehlbar:
            inhalt += ('<script>function pflanzenZeigen(n){document.querySelectorAll(".pfl").forEach('
                       'd=>d.style.display=+d.dataset.nr<=+n?"":"none");'
                       'document.getElementById("wie1").hidden=+n<2}pflanzenZeigen(document.querySelector("[name=anzahl]").value)</script>')
        else:
            inhalt += f'<div class="klein">{T("form.anzahl_fest")}</div>'
        teile.append((T("form.pflanzen"), inhalt + profil_block))
    if "licht" in abschnitte:
        st = licht_stunden(c)
        an = c["licht_an"] if licht_plan(c) else ""
        presets = "".join(f'<button type="button" onclick="lichtSetzen({h})">{h}/{24 - h}</button> '
                          for h in (24, 20, 18, 16, 12, 6))
        js_texte = json.dumps({"dauer": T("form.licht_js_dauer"), "aus": T("form.licht_js_aus")}).replace("</", "<\\/")
        art = c.get("licht_art") or "kunstlicht"
        texte = {"innen": T("form.standort.innen"), "gewaechshaus": T("form.standort.gewaechshaus"),
                 "aussen": T("form.standort.aussen"),
                 "kunstlicht": T("form.licht_art.kunstlicht"), "tageslicht": T("form.licht_art.tageslicht"),
                 "beides": T("form.licht_art.beides")}
        auswahl = lambda name, werte, jetzt, js: (
            f'<select name="{name}" onchange="{js}">'
            + "".join(f'<option value="{w}"{" selected" if w == jetzt else ""}>{texte[w]}</option>'
                      for w in werte) + '</select>')
        inhalt = ('<div class="zwei"><div>'
                  + f'<label>{T("form.standort")}</label>'
                  + auswahl("standort", STANDORTE, c.get("standort") or "innen", "standortGewaehlt(this.value)")
                  + f'<div class="klein" id="standort_hilfe">{T("form.standort_hilfe")}</div>'
                  + f'</div><div><label>{T("form.licht_art")}</label>'
                  + auswahl("licht_art", LICHTARTEN, art, "lichtartGewaehlt()")
                  + '</div></div><div id="lampe_feld">'
                  + feld("lampe", T("form.lampe"), c.get("lampe", ""), extra=f'maxlength="80" placeholder="{T("form.lampe_bsp")}"')
                  + f'</div><div id="licht_tag"><div class="klein" style="margin-top:10px">{T("form.lichtplan_tageslicht")}</div>'
                  + f'<label>{T("form.ort")}</label><div style="display:flex;gap:8px">'
                  + f'<input type="text" name="ort" value="{e(c.get("ort", ""))}" maxlength="100" '
                    f'placeholder="{e(T("form.ort_bsp"))}" oninput="ortGeaendert()" '
                    'onkeydown="if(event.key==\'Enter\'){event.preventDefault();ortSuchen()}">'
                  + f'<button type="button" onclick="ortSuchen()">{T("form.ort_suchen")}</button></div>'
                  + '<div class="klein" id="ort_treffer"></div>'
                  + feld("koordinaten", T("form.koordinaten"), c.get("koordinaten", ""),
                         extra='maxlength="40" placeholder="52.5, 13.4"', hilfe=T("form.koordinaten_hilfe")) + '</div>'
                  + f'<div id="lichtplan"><div class="klein" id="licht_frei" style="margin-top:10px">{T("form.lichtplan_beides")}</div>'
                  + '<div class="zwei"><div>'
                  + feld("licht_an", T("form.licht_an"), an, "time", 'oninput="lichtInfo()"')
                  + '</div><div>'
                  + feld("licht_stunden", T("form.licht_stunden", min=LICHT_MIN_STUNDEN),
                         "" if st is None else f"{st:g}", "number",
                         f'min="{LICHT_MIN_STUNDEN}" max="24" step="0.25" oninput="lichtInfo()"')
                  + f'</div></div><p>{presets}</p><div class="klein" id="licht_info"></div>'
                  + f'<div class="klein">{T("form.licht_hilfe", min=LICHT_KONTROLLE)}</div></div>'
                  + "<script>const lichtTexte=" + js_texte + """;
function lichtartGewaehlt(){const a=document.querySelector('[name=licht_art]').value;
document.getElementById('lichtplan').style.display=a=='tageslicht'?'none':'';
document.getElementById('lampe_feld').style.display=a=='tageslicht'?'none':'';
document.getElementById('licht_tag').style.display=a=='tageslicht'?'':'none';
document.getElementById('licht_frei').style.display=a=='beides'?'':'none'}
function standortGewaehlt(s){const l=document.querySelector('[name=licht_art]');
if(s!='innen'&&l.value=='kunstlicht')l.value='tageslicht';if(s=='innen'&&l.value=='tageslicht')l.value='kunstlicht';lichtartGewaehlt()}
lichtartGewaehlt();
const ortTexte=""" + json.dumps({"suche": T("form.ort_js_suche"), "keiner": T("form.ort_js_keiner"),
                                  "fehler": T("form.ort_js_fehler")}).replace("</", "<\\/") + """;
function ortGeaendert(){document.querySelector('[name=koordinaten]').value='';document.getElementById('ort_treffer').textContent=''}
function ortSuchen(){const q=document.querySelector('[name=ort]').value.trim(),o=document.getElementById('ort_treffer');
if(!q)return;o.textContent=ortTexte.suche;
fetch('/ort',{method:'POST',headers:{'Content-Type':'application/x-www-form-urlencoded'},body:'q='+encodeURIComponent(q)})
.then(r=>r.json()).then(d=>{if(d.fehler){o.textContent=d.fehler;return}
if(!d.treffer.length){o.textContent=ortTexte.keiner;return}
o.textContent='';d.treffer.forEach(x=>{const b=document.createElement('button');b.type='button';b.textContent=x.name;
b.onclick=()=>{document.querySelector('[name=ort]').value=x.name;document.querySelector('[name=koordinaten]').value=x.koord;
o.textContent='✓ '+x.name+' ('+x.koord+')'};o.appendChild(b);o.append(' ')})}).catch(()=>{o.textContent=ortTexte.fehler})}
function lichtSetzen(h){document.querySelector('[name=licht_stunden]').value=h;lichtInfo()}
function lichtInfo(){const a=document.querySelector('[name=licht_an]').value,
h=parseFloat(document.querySelector('[name=licht_stunden]').value),o=document.getElementById('licht_info');
if(isNaN(h)){o.textContent='';return}
if(h>=24){o.textContent=lichtTexte.dauer;return}
if(!a){o.textContent='';return}
const[s,m]=a.split(':').map(Number),x=(s*60+m+Math.round(h*60))%1440,z=v=>String(v).padStart(2,'0');
o.textContent=lichtTexte.aus.replace('{zeit}',z(Math.floor(x/60))+':'+z(x%60)).replace('{plan}',h+'/'+(24-h))}
lichtInfo()</script>""")
        teile.append((T("form.licht"), inhalt))
    if "fotos" in abschnitte:
        fmt = "".join(f'<option value="{k}"{" selected" if c["datumsformat"] == k else ""}>{v}</option>'
                      for k, v in DATUMSFORMATE.items())
        teile.append((T("form.fotos"),
                      feld("intervall_minuten", T("form.intervall"), c["intervall_minuten"], "number",
                           'required min="5" max="1440"')
                      + feld("archiv_uhrzeit", T("form.archiv_uhrzeit"), c["archiv_uhrzeit"], "time", "required")
                      + feld("archiv_ordner", T("form.archiv_ordner"), c["archiv_ordner"],
                             extra=f'placeholder="{e(T("form.archiv_ordner_leer"))}"')
                      + f'<label>{T("form.datumsformat")}</label><select name="datumsformat">{fmt}</select>'))
    if "belichtung" in abschnitte:
        teile.append((T("form.belichtung"), bild_formular(c, testfoto=loeschen)))
    if "aufbewahrung" in abschnitte:
        teile.append((T("form.aufbewahrung"),
                      feld("arbeitsfotos_tage", T("form.arbeitsfotos_tage"), c["arbeitsfotos_tage"], "number",
                           'required min="0" max="90"')
                      + feld("tagesfotos_tage", T("form.tagesfotos_tage"), c["tagesfotos_tage"], "number",
                             'required min="0" max="90"')
                      + f'<div class="klein">{T("form.aufbewahrung_hilfe")}</div>'
                      + (messbilder_knoepfe() if loeschen else "")))
    if "warnungen" in abschnitte:
        teile.append((T("form.warnungen"),
                      feld("kamera_warnung_minuten", T("form.kamera_warnung"), c["kamera_warnung_minuten"], "number",
                           'required min="10" max="1440"')
                      + haken("licht_ueberwachen", T("form.licht_ueberwachen"), c["licht_ueberwachen"])
                      + feld("gelb_warnung_prozent", T("form.gelb_warnung"), c["gelb_warnung_prozent"], "number",
                             'required min="0" max="100"')
                      + feld("sprung_warnung_prozent", T("form.sprung_warnung"), c["sprung_warnung_prozent"], "number",
                             'required min="0" max="500"')
                      + haken("benachrichtigen", T("form.desktop"), c["benachrichtigen"])))
    if "erkennung" in abschnitte:
        roi = ",".join(f"{v:g}" for v in c["roi"])
        teile.append((T("form.erkennung"),
                      feld("gruen_schwelle", T("form.gruen_schwelle"), c["gruen_schwelle"], "number",
                           'required step="0.01" min="0" max="1"')
                      + feld("min_helligkeit", T("form.min_helligkeit"), c["min_helligkeit"], "number",
                             'required min="0" max="255"')
                      + feld("roi", T("form.roi"), roi, extra="required")
                      + haken("nur_groesste_pflanze", T("form.nur_groesste"), c["nur_groesste_pflanze"])
                      + haken("gelb_ausblenden", T("form.gelb_ausblenden"), c["gelb_ausblenden"])
                      + haken("bewegung_pruefen", T("form.bewegung_pruefen"), c.get("bewegung_pruefen", True))
                      + f'<div class="klein">{T("form.bewegung_hilfe")}</div>'
                      + haken("schaedlinge_pruefen", T("form.schaedlinge_pruefen"), c.get("schaedlinge_pruefen", True))
                      + f'<div class="klein">{T("form.schaedlinge_hilfe")}</div>'))
    themen = {T("form.kamera"): "kamera", T("form.pflanzen"): "pflanzen", T("form.licht"): "licht",
              T("form.fotos"): "fotos", T("form.belichtung"): "bild", T("form.aufbewahrung"): "aufbewahrung",
              T("form.warnungen"): "warnungen", T("form.erkennung"): "erkennung"}
    knopf = {"kamera": hilfe_knopf("kamera"), "pflanzen": hilfe_knopf("pflanzen"), "licht": hilfe_knopf("licht"),
             "fotos": hilfe_knopf("fotos"), "bild": hilfe_knopf("bild"), "aufbewahrung": hilfe_knopf("aufbewahrung"),
             "warnungen": hilfe_knopf("warnungen"), "erkennung": hilfe_knopf("erkennung")}
    return "".join(f'<fieldset data-bereich="{themen.get(titel, "")}"><legend>{T("form.schritt", i=i, n=len(teile)) + " " if schritte else ""}{titel}'
                   f'{knopf.get(themen.get(titel), "")}</legend>'
                   f'{inhalt}</fieldset>' for i, (titel, inhalt) in enumerate(teile, 1))


def messbilder_knoepfe():
    """Löschknöpfe für die Messbilder. Sie stecken im Einstellungsformular und schicken es per formaction
    woandershin (formnovalidate: Pflichtfelder egal). formaction="/…" bekommt wie action="/…" in seite()
    die Adresse der Kamera vorangestellt."""
    n, groesse = messbilder_info()
    if not n:
        return f'<p class="klein">{T("messbilder.keine")}</p>'
    e = html.escape
    knoepfe = "".join(
        f'<button type="submit" class="gefahr" formaction="/messbilder_loeschen" formnovalidate name="behalten" '
        f'value="{wert}" onclick="return confirm({e(json.dumps(frage))})">{text}</button> '
        for wert, text, frage in (("1", T("messbilder.ausser_24h"), T("messbilder.frage_24h")),
                                  ("7", T("messbilder.ausser_7t"), T("messbilder.frage_7t")),
                                  ("0", T("messbilder.alle"), T("messbilder.frage_alle"))))
    return (f'<p style="margin-bottom:4px"><b>{T("messbilder.stand", n=n, groesse=platz_text(groesse))}</b><br>'
            f'<span class="klein">{T("messbilder.jetzt")}</span></p>'
            f'<p style="display:flex;gap:8px;flex-wrap:wrap;margin-top:4px">{knoepfe}</p>')


def formular_lesen(form, c, abschnitte, anzahl_waehlbar=False, kamera_id=None):
    """Prüft die Eingaben aus formular() und gibt die geänderten Einstellungen zurück.
    Fehler → ValueError mit verständlicher Meldung."""
    wert = lambda k: form.get(k, [""])[0].strip()

    def zahl(k, typ, lo, hi, titel):
        try:
            v = typ(wert(k).replace(",", "."))
        except ValueError:
            raise ValueError(T("fehler.zahl", feld=titel)) from None
        if not lo <= v <= hi:
            raise ValueError(T("fehler.bereich", feld=titel, von=f"{lo:g}", bis=f"{hi:g}"))
        return v

    def uhrzeit(k, titel):
        try:
            h, m = (int(v) for v in wert(k).split(":")[:2])
            if 0 <= h < 24 and 0 <= m < 60:
                return f"{h:02d}:{m:02d}"
        except ValueError:
            pass
        raise ValueError(T("fehler.uhrzeit", feld=titel))

    neu = {}
    if "kamera" in abschnitte:
        neu["name"] = wert("name")[:60]
        if not neu["name"]:
            raise ValueError(T("fehler.kamera_name"))
        url = wert("kamera_url").rstrip("/")
        # leer nur, wenn der Eintrag schon keine Kamera hat (sie wurde einem anderen Grow zugeordnet)
        if (url or c.get("kamera_url")) and not url.startswith(("http://", "https://")):
            raise ValueError(T("fehler.kamera_url"))
        neu["kamera_url"] = url
        pw = form.get("kamera_passwort", [""])[0]
        if pw:
            if not re.fullmatch(r"[!-~]{1,100}", pw):
                raise ValueError(T("fehler.kamera_passwort"))
            neu["kamera_passwort"] = pw
        if url != c.get("kamera_url"):
            neu["kamera_zertifikat"] = ""      # neue Adresse: Zertifikat beim nächsten Kontakt neu merken
    if "belichtung" in abschnitte:
        neu.update(bild_werte_lesen(lambda k: form[k][0].strip() if k in form else None,
                                    sensor=kamera_info().get("sensor") if _aktuell.get() else None))
    if "pflanzen" in abschnitte:
        n = zahl("anzahl", int, 1, MAX_PFLANZEN, T("feld.anzahl")) if anzahl_waehlbar else len(c["pflanzen"])
        neu["pflanzen"] = []
        for i in range(1, n + 1):
            herkunft = wert(f"herkunft{i}") if wert(f"herkunft{i}") in HERKUNFT else ""
            art = wert(f"art{i}")[:40] or ART_STANDARD
            keimung = ""
            if herkunft == "samen" and wert(f"keimung{i}"):
                try:
                    d = date.fromisoformat(wert(f"keimung{i}"))
                except ValueError:
                    raise ValueError(T("fehler.keimung", nr=i)) from None
                if not (date.today() - timedelta(days=KEIMUNG_MAX_TAGE) <= d <= date.today()):
                    raise ValueError(T("fehler.keimung_bereich", nr=i, tage=KEIMUNG_MAX_TAGE))
                keimung = d.isoformat()
            typ = wert(f"typ{i}") if ist_cannabis(art) and wert(f"typ{i}") in CANNABIS_TYPEN else ""
            neu["pflanzen"].append({"name": wert(f"pflanze{i}")[:40] or T("pflanze.standardname", nr=i),
                                    "herkunft": herkunft, "keimung": keimung, "art": art, "typ": typ,
                                    "sorte": wert(f"sorte{i}")[:80]})
        neu["grow_name"] = ordnername(wert("grow_name"))
        if "profil_feld" in form:                   # Pflanzenprofil und Startphase (wie unter Klima; leer = automatisch)
            profile = lade_profile()
            pid = wert("profil") if wert("profil") in profile else ""
            prof = grow_profil({**c, **neu, "profil": pid}, profile)
            phase = wert("phase") if prof and any(ph["id"] == wert("phase") for ph in prof["phasen"]) else ""
            neu.update(profil=pid, phase=phase)
    if "licht" in abschnitte:
        art = wert("licht_art") if wert("licht_art") in LICHTARTEN else "kunstlicht"
        standort = wert("standort") if wert("standort") in STANDORTE else "innen"
        if standort != (c.get("standort") or "innen"):
            # draußen lässt sich das Klima nicht regeln: Richtwert-Vergleich aus (Kälte-/Hitzewarnung bleibt), sonst an
            neu["klima_vergleich"] = standort != "aussen"
        neu.update(standort=standort, licht_art=art, lampe=wert("lampe")[:80])
        ort, koord = wert("ort")[:100], wert("koordinaten")
        if not koord and ort:
            try:
                koordinaten_lesen(ort)              # Koordinaten ins Ortsfeld getippt
                koord, ort = ort, ""
            except ValueError:
                pass
        if koord:
            try:
                breite, laenge = koordinaten_lesen(koord)
            except ValueError:
                raise ValueError(T("fehler.koordinaten")) from None
            koord = f"{breite:.2f}, {laenge:.2f}"     # auf ~1 km genug, mehr braucht es nicht
        elif ort and art == "tageslicht":
            treffer = ort_suchen(ort)               # „Suchen“ nicht geklickt: ersten Treffer nehmen
            if not treffer:
                raise ValueError(T("fehler.ort_unbekannt", ort=ort))
            ort, koord = treffer[0]["name"], treffer[0]["koord"]
        neu.update(ort=ort, koordinaten=koord)
        if art == "tageslicht" or (art == "beides" and not wert("licht_stunden")):
            neu.update(licht_an="", licht_stunden=None, licht_aus="")      # kein Lichtplan
        else:
            st = zahl("licht_stunden", float, LICHT_MIN_STUNDEN, 24, T("feld.licht_stunden"))
            an = uhrzeit("licht_an", T("feld.licht_an")) if (wert("licht_an") or st < 24) else "00:00"
            aus = (int(an[:2]) * 60 + int(an[3:]) + round(st * 60)) % 1440
            neu.update(licht_an=an, licht_stunden=st, licht_aus=f"{aus // 60:02d}:{aus % 60:02d}")
    if "fotos" in abschnitte:
        neu["intervall_minuten"] = zahl("intervall_minuten", int, 5, 1440, T("feld.intervall"))
        neu["archiv_uhrzeit"] = uhrzeit("archiv_uhrzeit", T("feld.archiv_uhrzeit"))
        neu["archiv_ordner"] = archiv_ordner_lesen(wert("archiv_ordner"), neu.get("name", c["name"]), kamera_id)
        neu["datumsformat"] = wert("datumsformat") if wert("datumsformat") in DATUMSFORMATE else "iso"
    if "aufbewahrung" in abschnitte:
        neu["arbeitsfotos_tage"] = zahl("arbeitsfotos_tage", int, 0, 90, T("feld.arbeitsfotos"))
        neu["tagesfotos_tage"] = zahl("tagesfotos_tage", int, 0, 90, T("feld.tagesfotos"))
    if "warnungen" in abschnitte:
        neu["kamera_warnung_minuten"] = zahl("kamera_warnung_minuten", int, 10, 1440, T("feld.kamera_warnung"))
        neu["licht_ueberwachen"] = "licht_ueberwachen" in form
        neu["gelb_warnung_prozent"] = zahl("gelb_warnung_prozent", float, 0, 100, T("feld.gelb_warnung"))
        neu["sprung_warnung_prozent"] = zahl("sprung_warnung_prozent", float, 0, 500, T("feld.sprung_warnung"))
        neu["benachrichtigen"] = "benachrichtigen" in form
    if "erkennung" in abschnitte:
        neu["gruen_schwelle"] = zahl("gruen_schwelle", float, 0, 1, T("feld.gruen_schwelle"))
        neu["min_helligkeit"] = zahl("min_helligkeit", float, 0, 255, T("feld.min_helligkeit"))
        try:
            roi = [float(v) for v in wert("roi").split(",")]
        except ValueError:
            roi = []
        if len(roi) != 4 or not (0 <= roi[0] < roi[2] <= 1 and 0 <= roi[1] < roi[3] <= 1):
            raise ValueError(T("fehler.roi"))
        neu["roi"] = roi
        neu["nur_groesste_pflanze"] = "nur_groesste_pflanze" in form
        neu["gelb_ausblenden"] = "gelb_ausblenden" in form
        neu["bewegung_pruefen"] = "bewegung_pruefen" in form
        neu["schaedlinge_pruefen"] = "schaedlinge_pruefen" in form
    return neu


def archiv_ordner_lesen(text, name, kamera_id):
    """Ordner für Tages- bzw. Freecam-Fotos prüfen und anlegen (leer = Standardordner)."""
    ordner = Path(os.path.expanduser(text)) if text else standard_archiv(name)
    if not ordner.is_absolute():
        raise ValueError(T("fehler.ordner_absolut"))
    for e in lade_gesamt()["kameras"]:
        anderer = e.get("archiv_ordner") or str(standard_archiv(e.get("name", "")))
        if e["id"] != kamera_id and Path(anderer).resolve() == ordner.resolve():
            raise ValueError(T("fehler.ordner_belegt", kamera=e.get("name")))
    ordner.mkdir(parents=True, exist_ok=True)
    return str(ordner)


def form_werte(c, form):
    """Nach einem Eingabefehler das Formular mit dem Eingegebenen wieder füllen."""
    c = copy.deepcopy(c)
    for k, v in form.items():
        if k in c and k != "roi" and not isinstance(c[k], (list, dict, bool)):
            c[k] = v[0]
    try:
        n = int(form.get("anzahl", [len(c["pflanzen"])])[0])
    except ValueError:
        n = len(c["pflanzen"])
    c["pflanzen"] = [{"name": form.get(f"pflanze{i}", [T("pflanze.standardname", nr=i)])[0],
                      "herkunft": form.get(f"herkunft{i}", [""])[0], "art": form.get(f"art{i}", [""])[0],
                      "sorte": form.get(f"sorte{i}", [""])[0], "keimung": form.get(f"keimung{i}", [""])[0],
                      "typ": form.get(f"typ{i}", [""])[0]} for i in range(1, n + 1)]
    if "min_helligkeit" in form:
        c["nur_groesste_pflanze"] = "nur_groesste_pflanze" in form
        c["gelb_ausblenden"] = "gelb_ausblenden" in form
        c["bewegung_pruefen"] = "bewegung_pruefen" in form
        c["schaedlinge_pruefen"] = "schaedlinge_pruefen" in form
    if "belichtung" in form:
        for k, _, art, _, _ in BILD:
            if art == "schalter":
                c[k] = 1 if k in form else 0
    if "gelb_warnung_prozent" in form:
        c["licht_ueberwachen"] = "licht_ueberwachen" in form
        c["benachrichtigen"] = "benachrichtigen" in form
    return c


def startprotokoll(c):
    tage = lambda v: f"nach {v} Tagen löschen" if int(v or 0) else "nie löschen"
    gn = f" „{c['grow_name']}“" if c["grow_name"] else ""
    herkunft = {"samen": " (Samen)", "steckling": " (Steckling)"}
    return (f"Startprotokoll Grow{gn}: {len(c['pflanzen'])} Pflanze(n) – "
            + ", ".join(f"{i}. {p['name']} [{sorte_text(p)}]{herkunft.get(p.get('herkunft', ''), '')}"
                        + (f" gesetzt {p['keimung']}" if p.get("keimung") else "")
                        for i, p in enumerate(c["pflanzen"], 1))
            + f"; Standort {c.get('standort', 'innen')}, {c.get('licht_art', 'kunstlicht')}"
            + (f", Lampe {c['lampe']}" if c.get("lampe") else "")
            + (f", Ort {c.get('ort') or '?'} ({c['koordinaten']})" if c.get("koordinaten") and c.get("licht_art") == "tageslicht" else "")
            + f"; Licht {licht_text(c)}; Kamera {c['kamera_url']}, Foto alle {c['intervall_minuten']} Min.; "
            f"Tagesfoto {c['archiv_uhrzeit']} → {c['archiv_ordner']}; Arbeitsfotos {tage(c['arbeitsfotos_tage'])}, "
            f"Tagesfotos {tage(c['tagesfotos_tage'])}; Warnungen: Kamera nach {c['kamera_warnung_minuten']} Min., "
            f"Licht {'an' if c['licht_ueberwachen'] else 'aus'}, Gelb ab {c['gelb_warnung_prozent']:g} %, "
            f"Sprung ab {c['sprung_warnung_prozent']:g} %, Desktop-Meldung {'an' if c['benachrichtigen'] else 'aus'}")


def seite_einrichten(meldung="", form=None):
    """Einrichtung: neue Kamera (alle Einstellungen) oder neuer Grow (Pflanzen und Licht)."""
    kam = _aktuell.get()
    if kam is None:
        c = copy.deepcopy(STANDARD)
        c["name"] = T("kamera.standardname", nr=len(KAMERAS) + 1)
        c["pflanzen"] = [{"name": T("pflanze.standardname", nr=1)}]
        c["archiv_ordner"] = ""
        if KAMERAS:
            c["kamera_url"] = f"https://planty-cam{len(KAMERAS) + 1}.local"
        abschnitte = ABSCHNITTE
        erst = not KAMERAS
        titel = T("einrichten.willkommen") if erst else T("einrichten.neue_kamera")
        intro = f"<p>{T('einrichten.intro')}</p>"
        if erst:
            intro = f"<p>{T('einrichten.intro_erst')}</p>" + intro
    else:
        c = lade_config()
        if c["grow_laeuft"]:
            return seite(T("seite.neuer_grow"), f'<div class="karte"><p>{T("einrichten.laeuft_schon")}</p></div>')
        if not form:
            c["grow_name"] = ""
        abschnitte = ("pflanzen", "licht")
        titel = T("einrichten.neuer_grow")
        tage = lambda v: T("einrichten.loeschen_nach", n=v) if int(v or 0) else T("einrichten.nie_loeschen")
        intro = (f"<p>{T('einrichten.grow_intro')}</p><p class=\"klein\">"
                 + T("einrichten.bleibt", n=c["intervall_minuten"], uhr=c["archiv_uhrzeit"],
                     ordner=html.escape(c["archiv_ordner"]), arbeit=tage(c["arbeitsfotos_tage"]),
                     tages=tage(c["tagesfotos_tage"]))
                 + "</p>")
    if form:
        c = form_werte(c, form)
    gemerkt = tagebuch_gemerkt_html(mit_knopf=False) if kam else ""
    frei = ""
    if kam:
        frei = f"""<div class="karte"><h3 style="margin-top:0">📹 {T("frei.statt_titel")}{hilfe_knopf("freecam")}</h3>
<p>{T("frei.statt_text")}</p><form method="post" action="/modus" style="margin:0"><input type="hidden" name="modus" value="frei">
<button>📹 {T("frei.statt_knopf")}</button></form></div>"""
    return seite(titel, gemerkt + f"""<div class="karte"><h2 style="margin-top:0">{titel}{hilfe_knopf("einrichten")}</h2>{intro}
{f'<p class="minus"><b>{html.escape(meldung)}</b></p>' if meldung else ""}
<form method="post" action="/einrichten">{formular(c, abschnitte, anzahl_waehlbar=True, schritte=True)}
<p><button>{T("einrichten.weiter")}</button></p></form></div>{frei}""", hinweise=False)


def seite_ausrichten(meldung=""):
    """Frisches Foto anzeigen, Pflanzen anklicken – beim Einrichten, nach dem Umhängen oder zum Korrigieren."""
    c = lade_config()
    n = len(c["pflanzen"])
    if c["einrichtung"] and not c["grow_laeuft"]:
        modus, alt = "start", []
    elif pause_info():
        modus, alt = "umhaengen", punkte_fuer() or []
    elif c["grow_laeuft"]:
        modus, alt = "korrigieren", punkte_fuer() or []
    else:
        return seite(T("seite.markieren"), f'<div class="karte"><p>{T("ausrichten.kein_grow")} '
                     f'<a href="/einrichten">{T("hinweis.kein_grow.knopf")}</a></p></div>', hinweise=False)
    titel = {"start": T("ausrichten.titel_start"), "umhaengen": T("ausrichten.titel_umhaengen"),
             "korrigieren": T("ausrichten.titel_korrigieren")}[modus]
    knopf = {"start": T("ausrichten.knopf_start"), "umhaengen": T("ausrichten.knopf_umhaengen"),
             "korrigieren": T("ausrichten.knopf_korrigieren")}[modus]
    erklaerung = T("ausrichten.erklaerung_mehrere") if n > 1 else T("ausrichten.erklaerung_eine")
    zusatz = ""
    if modus == "umhaengen":
        roi_gesetzt = c["roi"] != [0.0, 0.0, 1.0, 1.0]
        zusatz = (f'<label>{T("ausrichten.notiz")}</label><input type="text" name="notiz" maxlength="200">'
                  f'<label><input type="checkbox" name="roi_zuruecksetzen" {"checked" if roi_gesetzt else ""}>'
                  f' {T("ausrichten.roi_zurueck")}{" " + T("ausrichten.roi_gesetzt") if roi_gesetzt else ""}</label>')
    # „</“ maskieren: Ein Pflanzenname wie „</script>“ darf das Skript nicht beenden
    js = lambda v: json.dumps(v).replace("<", "\\u003c")
    namen = js([p["name"] for p in c["pflanzen"]])
    texte = js({"klick": T("ausrichten.js_klick"), "alle": T("ausrichten.js_alle"),
                "eine": T("ausrichten.js_eine"), "fehlt": T("ausrichten.js_fehlt"),
                "holen": T("ausrichten.foto_holen"), "weg": T("ausrichten.kamera_weg")})
    return seite(T("seite.markieren"), f"""<div class="karte"><h2 style="margin-top:0">{titel}{hilfe_knopf("ausrichten")}</h2>
{f'<p class="minus"><b>{html.escape(meldung)}</b></p>' if meldung else ""}
<p>{T("ausrichten.anleitung")} {erklaerung}</p>{live_html()}
<p><button type="button" onclick="neuesFoto()">{T("ausrichten.neues_foto")}</button>
{f'<button type="button" onclick="pts.pop();zeichnen()">{T("ausrichten.letzte_weg")}</button> ' if n > 1 else ""}<button type="button" class="gefahr" onclick="pts=[];zeichnen()">{T("ausrichten.loeschen")}</button>
<b id="ansage" style="margin-left:10px"></b></p>
<div style="position:relative;max-width:800px">
<img id="bild" src="/vorschau.jpg" style="width:100%;border-radius:8px;cursor:crosshair;display:block;min-height:120px;background:var(--bg)"
 alt="" onerror="this.alt=texte.weg">
<div id="marken" style="position:absolute;inset:0;pointer-events:none"></div></div>
<form method="post" action="/ausrichten" onsubmit="return pruefen()">
<input type="hidden" name="punkte" id="punkte">{zusatz}
<p><button>{knopf}</button> <a href="/">{T("knopf.abbrechen")}</a></p></form></div>
<script>
const n={n}, gr=n>4?22:28, namen={namen}, farben={json.dumps([pflanzen_farbe(i) for i in range(1, MAX_PFLANZEN + 1)])}, texte={texte};
let pts={json.dumps([p for p in alt if p])};
const bild=document.getElementById('bild');
bild.alt=texte.holen;
function neuesFoto(){{bild.alt=texte.holen;bild.src=bild.src.split('?')[0]+'?t='+Date.now()}}
function zeichnen(){{
 document.getElementById('marken').innerHTML=pts.map((p,i)=>`<div style="position:absolute;left:${{p[0]*100}}%;top:${{p[1]*100}}%;
 transform:translate(-50%,-50%);width:${{gr}}px;height:${{gr}}px;border-radius:50%;background:${{farben[i]}};border:2px solid #fff;
 color:${{farben[i]=='#8c97a3'?'#000':'#fff'}};font-weight:700;font-size:${{n>4?12:16}}px;text-align:center;line-height:${{gr}}px;box-shadow:0 0 4px #000">${{i+1}}</div>`).join('');
 document.getElementById('punkte').value=pts.map(p=>p[0].toFixed(4)+','+p[1].toFixed(4)).join(';');
 document.getElementById('ansage').textContent=pts.length<n?
  texte.klick.replace('{{name}}',namen[pts.length]).replace('{{nr}}',pts.length+1).replace('{{n}}',n):
  (n>1?texte.alle:texte.eine);
}}
bild.addEventListener('click',e=>{{const r=bild.getBoundingClientRect(),p=[(e.clientX-r.left)/r.width,(e.clientY-r.top)/r.height];
 if(pts.length<n)pts.push(p);else{{let j=0,d=9;pts.forEach((q,i)=>{{const dd=(q[0]-p[0])**2+(q[1]-p[1])**2;if(dd<d){{d=dd;j=i}}}});pts[j]=p}}
 zeichnen()}});
function pruefen(){{if(n>1&&pts.length<n){{alert(texte.fehlt.replace('{{n}}',n));return false}}return true}}
zeichnen();
</script>""", hinweise=False)


def punkte_lesen(text, n):
    """'x,y;x,y' → [[x, y], …] (Anteile 0–1). Eine Pflanze: Markierung freiwillig (None)."""
    pts = []
    for teil in filter(None, text.split(";")):
        try:
            x, y = (float(v) for v in teil.split(","))
        except ValueError:
            raise ValueError(T("fehler.markierung_unlesbar")) from None
        if not (0 <= x <= 1 and 0 <= y <= 1):
            raise ValueError(T("fehler.markierung_aussen"))
        pts.append([round(x, 4), round(y, 4)])
    if len(pts) > n or (n > 1 and len(pts) != n):
        raise ValueError(T("fehler.markierung_anzahl", n=n))
    return pts or None


def ausrichten_speichern(form):
    c = lade_config()
    wert = lambda k: form.get(k, [""])[0].strip()
    punkte = punkte_lesen(wert("punkte"), len(c["pflanzen"]))
    if c["einrichtung"] and not c["grow_laeuft"]:
        grow_starten(punkte)
    elif pause_info():
        umhaengen_fertig(wert("notiz"), "roi_zuruecksetzen" in form, punkte)
    elif c["grow_laeuft"]:
        punkte_korrigieren(punkte)
    else:
        raise ValueError(T("fehler.kein_grow"))


def kamera_anlegen(form):
    """Erste Einrichtung einer Kamera: alle Einstellungen, danach Pflanzen markieren."""
    c = copy.deepcopy(STANDARD)
    c["archiv_ordner"] = ""
    neu = formular_lesen(form, c, ABSCHNITTE, anzahl_waehlbar=True)
    with config_sperre:
        roh = lade_gesamt()
        vorhanden = {e["id"] for e in roh["kameras"]}
        n = 1
        while f"kamera-{n}" in vorhanden or (KAMERA_ORDNER / f"kamera-{n}").exists():
            n += 1
        kid = f"kamera-{n}"
        roh["kameras"].append({"id": kid, **neu, "grow_laeuft": False, "einrichtung": "ausrichten"})
        speichere_gesamt(roh)
    kam = kamera_starten(kid)
    token = _aktuell.set(kam)
    try:
        melde(f"Kamera „{neu['name']}“ angelegt ({neu['kamera_url']})")
        melde(startprotokoll(lade_config()))
    finally:
        _aktuell.reset(token)
    melde(f"Kamera „{neu['name']}“ angelegt ({kid})")
    return kam


def grow_einrichten(form):
    """Neuer Grow an einer eingerichteten Kamera: Pflanzen und Lichtplan, dann markieren."""
    c = lade_config()
    if c["grow_laeuft"]:
        raise ValueError(T("fehler.grow_laeuft"))
    c.update(formular_lesen(form, c, ("pflanzen", "licht"), anzahl_waehlbar=True))
    c["einrichtung"] = "ausrichten"
    speichere_config(c)
    melde(startprotokoll(c))


def telegram_karte(meldung="", fehler=False):
    """Einstellungen: der Bot für Warnungen aufs Handy (gilt für alle Kameras). Wer was bekommt: Seite Konto."""
    tg = lade_telegram()
    e = html.escape
    bot = tg["bot_name"]
    bot_link = (f'<a href="https://t.me/{e(bot)}" target="_blank"><b>@{e(bot)}</b></a>' if bot
                else T("telegram.dein_bot"))
    if tg["token"]:
        verbunden = sum(1 for k in lade_konten() if konto_telegram(k)["chat"])
        stand = T("telegram.stand_bot", bot=bot_link, n=verbunden)
        if not tg["an"]:
            stand += " " + T("telegram.stand_aus")
    else:
        stand = T("telegram.stand_nichts")
    if meldung:
        farbe = "var(--gefahr)" if fehler else "var(--plus)"
        meldung = (f'<p style="border-left:4px solid {farbe};padding:6px 10px;background:var(--bg)">'
                   f'<b>{e(meldung)}</b></p>')
    platzhalter = T("telegram.token_gespeichert") if tg["token"] else T("telegram.token_bsp")
    return f"""<div class="karte" id="telegram"><h3 style="margin-top:0">{T("telegram.titel")}{hilfe_knopf("telegram")}</h3>
{meldung}<p>{stand}</p>
<p class="klein">{T("telegram.erklaerung")}</p>
<ol class="klein">{T("telegram.schritte")}</ol>
<form method="post" action="/telegram#telegram">
<label>{T("telegram.token")}</label><input type="password" name="token" autocomplete="off" placeholder="{e(platzhalter)}">
<label><input type="checkbox" name="an" {"checked" if tg["an"] or not tg["token"] else ""}> {T("telegram.an")}</label>
<p style="display:flex;gap:8px;flex-wrap:wrap"><button name="aktion" value="speichern">{T("knopf.speichern")}</button>
<button name="aktion" value="test">{T("telegram.test")}</button></p></form>
<p><a href="/konto#konten"><button type="button">👥 {T("telegram.zu_konten")}</button></a></p>
<p class="klein">{T("telegram.geheim")}</p></div>"""


def telegram_formular(form):
    """POST /telegram: Bot speichern oder Testnachricht an den eigenen Chat. Prüft den Token bei Telegram
    (Bot-Name). Gibt die Meldung zurück, Fehler → ValueError."""
    wert = lambda k: form.get(k, [""])[0].strip()
    tg = lade_telegram()
    neuer_token = wert("token")
    if neuer_token:
        if not TELEGRAM_TOKEN_MUSTER.match(neuer_token):
            raise ValueError(T("telegram.fehler_token_form"))
        if neuer_token != tg["token"]:
            tg.update(token=neuer_token, bot_name="")
    if not tg["token"]:
        raise ValueError(T("telegram.fehler_kein_token"))
    tg["an"] = "an" in form
    if not tg["bot_name"]:
        ich = telegram_api(tg["token"], "getMe", {})
        tg["bot_name"] = ich.get("username", "")
    with config_sperre:
        roh = lade_gesamt()
        alt = roh.get("telegram") if isinstance(roh.get("telegram"), dict) else {}
        roh["telegram"] = dict(alt, **tg)
        speichere_gesamt(roh)
    bot = f"@{tg['bot_name']}"
    if wert("aktion") != "test":
        melde(f"Telegram: Bot gespeichert ({bot})" + ("" if tg["an"] else " – Versand ausgeschaltet"))
        return T("telegram.ok_gespeichert_bot", bot=bot) + ("" if tg["an"] else " " + T("telegram.ok_aus"))
    ich = konto_telegram(_konto.get() or {})
    if not ich["chat"]:
        raise ValueError(T("telegram.fehler_nicht_verbunden", bot=bot))
    cfg = lade_config()
    letzte = next((m for m in reversed(lese_messungen()) if m.get("datei")), None)
    foto = P().fotos / letzte["datei"] if letzte else None
    telegram_senden(tg, ich["chat"], telegram_text(cfg["name"], T("telegram.test_titel"), T("telegram.test_text"),
                                                  nachsehen=False), foto)
    melde("Telegram: Testnachricht verschickt")
    return T("telegram.ok_test", chat=ich["chat_name"] or ich["chat"])


def nachrichten_text(t):
    """Kurz, was ein Konto bekommt: „Pflanzen (alle), Technik: Kamera weg … · Kameras: Zelt links“."""
    teile = []
    for g, arten in NACHRICHTEN.items():
        an = [a for a in arten if a in t["arten"]]
        if len(an) == len(arten):
            teile.append(T("telegram.gruppe_alle", gruppe=T(f"nachricht.gruppe.{g}")))
        elif an:
            teile.append(T(f"nachricht.gruppe.{g}") + ": " + ", ".join(T(f"nachricht.{a}") for a in an))
    if not teile:
        return T("telegram.nichts_gewaehlt")
    if t["kameras"] is not None:
        namen = [kamera_name(KAMERAS[i]) for i in t["kameras"] if i in KAMERAS]
        teile.append(T("telegram.nur_kameras", kameras=", ".join(namen) or "–"))
    return " · ".join(teile)


def telegram_link_html(t, bot):
    """Der offene Verbinden-Link eines Kontos – zum Antippen auf dem Handy oder zum Weiterschicken."""
    if not (t["link"] and t["link_bis"] > time.time() and bot):
        return ""
    url = html.escape(telegram_link_url(bot, t["link"]))
    bis = datetime.fromtimestamp(t["link_bis"]).strftime("%d.%m. %H:%M")
    return (f'<div style="border:2px solid var(--plus);border-radius:10px;padding:10px 14px;margin:8px 0;background:var(--bg)">'
            f'<p style="margin:0 0 6px"><a href="{url}" target="_blank" rel="noopener"><button type="button">📱 {T("telegram.link_oeffnen")}</button></a></p>'
            f'<p style="margin:0;font-family:ui-monospace,monospace;font-size:13px;overflow-wrap:anywhere;user-select:all">{url}</p>'
            f'<p class="klein" style="margin:6px 0 0">{T("telegram.link_hinweis", bis=bis)}</p></div>')


def telegram_eigen_karte(meldung="", fehler=False):
    """Seite Konto: das eigene Telegram verbinden oder trennen; anzeigen, welche Nachrichten man bekommt."""
    e = html.escape
    k = _konto.get() or {}
    k = next((x for x in lade_konten() if x["id"] == k.get("id")), k)
    t = konto_telegram(k)
    tg = lade_telegram()
    if meldung:
        farbe = "var(--gefahr)" if fehler else "var(--plus)"
        meldung = f'<p style="border-left:4px solid {farbe};padding:6px 10px;background:var(--bg)"><b>{e(meldung)}</b></p>'
    kopf = f'<div class="karte" id="telegram"><h3 style="margin-top:0">📱 {T("telegram.konto_titel")}{hilfe_knopf("telegram")}</h3>{meldung}'
    if not tg["token"] or not tg["bot_name"]:
        return kopf + f'<p>{T("telegram.konto_kein_bot")}</p></div>'
    was = f'<p class="klein">{T("telegram.du_bekommst", was=e(nachrichten_text(t)))}'
    was += (" " + T("telegram.aendern_admin") if ist_admin() else " " + T("telegram.aendern_waechter")) + "</p>"
    if not tg["an"]:
        was += f'<p class="klein minus">{T("telegram.versand_aus")}</p>'
    if t["chat"]:
        return kopf + f"""<p>✅ {T("telegram.verbunden_mit", chat=e(t["chat_name"] or t["chat"]), bot=e("@" + tg["bot_name"]))}</p>{was}
<form method="post" action="/konto/telegram/trennen#telegram" style="margin:0"
 onsubmit="return confirm({e(json.dumps(T("telegram.trennen_frage")))})"><button class="gefahr">{T("telegram.trennen")}</button></form></div>"""
    link = telegram_link_html(t, tg["bot_name"])
    if link:
        knoepfe = (f'<form method="post" action="/konto/telegram/pruefen#telegram" style="margin:0;display:inline">'
                   f'<button>🔄 {T("telegram.pruefen")}</button></form> '
                   f'<form method="post" action="/konto/telegram/link#telegram" style="margin:0;display:inline">'
                   f'<button type="submit" class="tb-knopf">{T("telegram.link_neu")}</button></form>')
        return kopf + f'<p>{T("telegram.verbinden_schritte")}</p>{link}<p>{knoepfe}</p>{was}</div>'
    return kopf + (f'<p>{T("telegram.nicht_verbunden")}</p><form method="post" action="/konto/telegram/link#telegram">'
                   f'<button>📱 {T("telegram.verbinden")}</button></form>{was}</div>')


def telegram_konto_html(k, bot):
    """Kontenverwaltung (Admins): je Konto Telegram-Status, Link und welche Nachrichten von welchen Kameras."""
    e = html.escape
    t = konto_telegram(k)
    kid = e(k["id"])
    gruppen = ""
    for g, arten in NACHRICHTEN.items():
        alle = all(a in t["arten"] for a in arten)
        einzeln = "".join(f'<label style="margin:2px 0 2px 22px"><input type="checkbox" name="art" value="{a}" data-g="{g}"'
                          f'{" checked" if a in t["arten"] else ""} onchange="tgGruppe(this.form,\'{g}\')"> {T(f"nachricht.{a}")}</label>'
                          for a in arten)
        gruppen += (f'<label><input type="checkbox" data-gruppe="{g}"{" checked" if alle else ""} '
                    f'onchange="tgAlle(this)"> <b>{T(f"nachricht.gruppe.{g}")}</b></label>'
                    f'<details style="margin:0 0 6px 22px"><summary class="klein" style="cursor:pointer">{T("telegram.einzeln")}</summary>{einzeln}</details>')
    kams = "".join(f'<label style="display:inline;margin-right:14px"><input type="checkbox" name="kamera" value="{e(kam.id)}"'
                   f'{" checked" if t["kameras"] is None or kam.id in t["kameras"] else ""}> {e(kamera_name(kam))}</label>'
                   for kam in KAMERAS.values())
    if t["chat"]:
        status = f'✅ {T("telegram.verbunden_kurz", chat=e(t["chat_name"] or t["chat"]))}'
    elif t["link"] and t["link_bis"] > time.time():
        status = f'⏳ {T("telegram.link_offen")}'
    else:
        status = f'– {T("telegram.nicht_verbunden_kurz")}'
    link = telegram_link_html(t, bot) if not t["chat"] else ""
    knopf_link = ("" if t["chat"] or not bot else
                  f'<button name="aktion" value="link" formnovalidate>📱 {T("telegram.link_erzeugen")}</button>')
    knopf_trennen = ("" if not t["chat"] else
                     f'<button name="aktion" value="trennen" class="gefahr" formnovalidate '
                     f'onclick="return confirm({e(json.dumps(T("telegram.trennen_frage_admin")))})">{T("telegram.trennen")}</button>')
    return (f'<details><summary style="cursor:pointer">📱 {status}</summary>'
            f'<form method="post" action="/konto/telegram/einstellen#konten" style="text-align:left">'
            f'<input type="hidden" name="id" value="{kid}">{link}'
            f'<p class="klein" style="margin:6px 0">{T("telegram.welche")}</p>{gruppen}'
            f'<p class="klein" style="margin:6px 0 2px">{T("telegram.welche_kameras")}</p><div>{kams}</div>'
            f'<p style="display:flex;gap:6px;flex-wrap:wrap"><button name="aktion" value="speichern">{T("knopf.speichern")}</button>'
            f'{knopf_link}{knopf_trennen}</p></form></details>')


TELEGRAM_JS = ("<script>function tgAlle(c){c.form.querySelectorAll('[data-g='+c.dataset.gruppe+']').forEach("
               "function(x){x.checked=c.checked})}function tgGruppe(f,g){var l=f.querySelectorAll('[data-g='+g+']'),"
               "a=true;l.forEach(function(x){if(!x.checked)a=false});f.querySelector('[data-gruppe='+g+']').checked=a}</script>")


def seite_grows(meldung="", fehler=False):
    """Alle Grows der Kamera: sortierbar, als ZIP herunterladen, fortsetzen oder endgültig löschen."""
    cfg = lade_config()
    e = html.escape
    liste = grows_liste()
    datum = lambda iso: datum_text(iso, cfg["datumsformat"]) if iso else "–"
    anzahl_jetzt = len(lese_messungen())
    frage_f = T("grows.fortsetzen_frage") + (" " + T("grows.fortsetzen_anhaengen", n=anzahl_jetzt) if anzahl_jetzt else "")
    zeilen = []
    for g in liste:
        q = "" if g["laufend"] else urllib.parse.quote(g["name"])
        knoepfe = (f'<a href="/grow.zip?name={q}"><button type="button">⬇ {T("grows.zip")}</button></a> '
                   + (f'<a href="/daten.csv" download="{e(g["name"])}.csv">CSV</a>' if g["laufend"] else
                      f'<a href="/grow.csv?name={q}" download="{e(g["name"])}.csv">CSV</a>'))
        if not g["laufend"]:
            knoepfe += (f' <form method="post" action="/fortsetzen" style="margin:0;display:inline" '
                        f'onsubmit="return confirm({e(json.dumps(frage_f))})"><input type="hidden" name="name" '
                        f'value="{e(g["name"])}"><button>{T("grows.fortsetzen")}</button></form>'
                        f' <form method="post" action="/grow_loeschen" style="margin:0;display:inline" '
                        f'onsubmit="return confirm({e(json.dumps(T("grows.loeschen_frage", name=g["name"], groesse=platz_text(g["groesse"]))))})">'
                        f'<input type="hidden" name="name" value="{e(g["name"])}">'
                        f'<button class="gefahr">🗑 {T("grows.loeschen")}</button></form>')
        marke = f' <span class="info">{T("grows.laeuft")}</span>' if g["laufend"] else ""
        zeilen.append(f'<tr data-name="{e(g["name"].lower())}" data-start="{g["von"]}" data-groesse="{g["groesse"]}">'
                      f'<td><b>{e(g["name"])}</b>{marke}</td><td>{datum(g["von"])}</td><td>{datum(g["bis"])}</td>'
                      f'<td>{g["tage"]}</td><td>{g["messungen"]}</td><td>{platz_text(g["groesse"])}</td>'
                      f'<td style="white-space:nowrap;text-align:left">{knoepfe}</td></tr>')
    if meldung:
        farbe = "var(--gefahr)" if fehler else "var(--plus)"
        meldung = (f'<p style="border-left:4px solid {farbe};padding:6px 10px;background:var(--bg)">'
                   f'<b>{e(meldung)}</b></p>')
    if im_wlan():
        wlan = T("grows.wlan_an", adressen=" · ".join(f'<a href="{a}">{a}</a>' for a in netz_adressen()))
    else:
        wlan = T("grows.wlan_aus", link='<a href="/system#netz">' + T("netz.titel") + "</a>")
    if not liste:
        inhalt = f"<p>{T('grows.keine')}</p>"
    else:
        gesamt = sum(g["groesse"] for g in liste)
        optionen = "".join(f'<option value="{k}">{t}</option>' for k, t in (
            ("neu", T("grows.sort_neu")), ("alt", T("grows.sort_alt")), ("name", T("grows.sort_name")),
            ("groesse", T("grows.sort_groesse"))))
        inhalt = f"""<p style="display:flex;gap:12px;flex-wrap:wrap;align-items:center">
<a href="/alle_grows.zip"><button type="button">⬇ {T("grows.alles", n=len(liste), groesse=platz_text(gesamt))}</button></a>
<label style="margin:0">{T("grows.sortieren")} <select id="sortierung" onchange="growsSortieren(this.value)">{optionen}</select></label></p>
<div style="overflow-x:auto"><table id="grows"><tr><th>{T("grows.name")}</th><th>{T("grows.von")}</th><th>{T("grows.bis")}</th>
<th>{T("grows.tage")}</th><th>{T("grows.messungen")}</th><th>{T("grows.groesse")}</th><th></th></tr>{"".join(zeilen)}</table></div>
<script>function growsSortieren(art){{var z=[].slice.call(document.querySelectorAll('#grows tr[data-name]'));if(!z.length)return;
var t=z[0].parentNode;z.sort(function(a,b){{var A=a.dataset,B=b.dataset;
if(art=='alt')return A.start<B.start?-1:A.start>B.start?1:0;
if(art=='name')return A.name.localeCompare(B.name);
if(art=='groesse')return B.groesse-A.groesse;
return A.start<B.start?1:A.start>B.start?-1:0}});
z.forEach(function(r){{t.appendChild(r)}});localStorage.setItem('planty-grows-sortierung',art)}}
(function(){{var a=localStorage.getItem('planty-grows-sortierung')||'neu';document.getElementById('sortierung').value=a;growsSortieren(a)}})()</script>"""
    return seite(T("seite.grows"), f"""<div class="karte"><h3 style="margin-top:0">{T("grows.ueberschrift")}{hilfe_knopf("grows")}</h3>
{meldung}{inhalt}
<p class="klein">{T("grows.zip_hilfe")}</p>
<p class="klein">📶 {wlan}</p>
<p class="klein">{T("grows.hilfe")} {T("grows.loeschen_hilfe")}</p></div>""", aktiv="grows")


def netz_status(einstellungen="/einstellungen"):
    """Zeile für die Übersicht: Zugriff im WLAN an (mit den Adressen für Handy/Laptop) oder aus."""
    if im_wlan():
        adressen = " · ".join(f'<a href="{a}"><code>{a}</code></a>' for a in netz_adressen())
        text = T("netz.status_an", adressen=adressen)
        farbe = "var(--plus)"
    else:
        text = T("netz.status_aus")
        farbe = "var(--linie)"
    aendern = f' <a href="{einstellungen}#netzwerk" class="klein">{T("netz.status_aendern")}</a>' if einstellungen else ""
    return (f'<div class="karte" data-wlan="{"an" if im_wlan() else "aus"}" '
            f'style="border-left:4px solid {farbe};padding-top:10px;padding-bottom:10px">'
            f'{text}{aendern}</div>')


def netz_karte(meldung=""):
    """Schalter: Planty auch von anderen Geräten im WLAN erreichbar (gilt für alle Kameras)."""
    an = im_wlan()
    adressen = " · ".join(f'<a href="{a}">{a}</a>' for a in netz_adressen())
    stand = T("netz.stand_an", adressen=adressen) if an else T("netz.stand_aus")
    if meldung:
        meldung = (f'<p style="border-left:4px solid var(--plus);padding:6px 10px;background:var(--bg)">'
                   f'<b>{html.escape(meldung)}</b></p>')
    return f"""<div class="karte" id="netzwerk"><h3 style="margin-top:0">{T("netz.titel")}{hilfe_knopf("netz")}</h3>
{meldung}<p>{stand}</p>
<form method="post" action="/netzwerk#netzwerk"
 onsubmit="return confirm({html.escape(json.dumps(T("netz.frage")))})">
<label><input type="checkbox" name="wlan" {"checked" if an else ""}> {T("netz.schalter")}</label>
<p class="klein">{T("netz.hilfe")}</p>
<p><button>{T("knopf.speichern")}</button></p></form></div>"""


def als_dienst():
    """Läuft Planty als systemd-Dienst (Autostart unter Linux/Pi)?"""
    return bool(os.environ.get("INVOCATION_ID")) and os.name != "nt"


def wieder_starten_text():
    if os.name == "nt":
        return T("dienst.start_windows")
    if als_dienst():
        return T("dienst.start_dienst", befehl="systemctl --user start planty-healthcare")
    return T("dienst.start_hand", befehl=f'python3 "{Path(__file__).resolve()}"')


def dienst_karte(meldung=""):
    """Planty beenden (Dienst stoppen) oder neu starten – mit Planty-Passwort."""
    e = html.escape
    meldung = f'<p class="minus"><b>{e(meldung)}</b></p>' if meldung else ""
    return f"""<div class="karte"><h3 style="margin-top:0">⏹ {T("dienst.titel")}</h3>{meldung}
<p>{T("dienst.text")}</p><p class="klein">{T("dienst.wieder_starten")} {e(wieder_starten_text())}</p>
<form method="post" action="/planty_dienst" autocomplete="off">
<label>{T("usb.login_passwort")}</label><input type="password" name="login_passwort" autocomplete="current-password" required>
<p><button name="aktion" value="neustart">🔁 {T("dienst.neustart")}</button>
<button class="gefahr" name="aktion" value="beenden" onclick="return confirm({e(json.dumps(T("dienst.beenden_frage")))})">⏹ {T("dienst.beenden")}</button></p>
</form></div>"""


def dienst_ausfuehren(aktion):
    """Im Hintergrund: Antwort ausliefern, laufende Fotos abwarten, dann beenden (Exit 0 – systemd startet bei
    Restart=on-failure nicht neu) bzw. neu starten."""
    time.sleep(1.5)
    for k in list(KAMERAS.values()):
        k.foto_sperre.acquire(timeout=60)
    if aktion == "neustart":
        neu_ausfuehren()
    PID_DATEI.unlink(missing_ok=True)
    os._exit(0)


def update_karte():
    return (f'<div class="karte"><h3 style="margin-top:0">⬆ {T("upd.titel")}{hilfe_knopf("update")}</h3>'
            f'<p>{T("upd.karte_text")}</p><p><a href="/update"><button type="button">⬆ {T("upd.zur_seite")}</button>'
            f'</a></p></div>')


# Einstellungen je Kamera: zwei Reiter (Grow = die Pflanzen, Kamera = das Gerät); was für ganz Planty gilt, steht unter /system.
# (Thema, Symbol) – das Thema ist zugleich der Anker in der Adresse (#licht) und die Suche springt dorthin.
REITER_GROW = (("pflanzen", "🌱"), ("licht", "💡"), ("erkennung", "🔬"), ("abschluss", "📦"))
REITER_KAMERA = (("kamera", "📡"), ("tauschen", "🔁"), ("fotos", "📸"), ("aufbewahrung", "🗂"), ("bild", "🎨"),
                 ("puffer", "💾"), ("firmware", "🔄"))
REITER_FREI = (("frei", "📹"), ("kamera", "📡"), ("bild", "🎨"), ("puffer", "💾"), ("firmware", "🔄"), ("modus", "🌱"))
SYSTEM_BEREICHE = ("kameras", "warnungen", "zugang", "aussehen", "wartung")
SYSTEM_POSTS = ("/telegram", "/netzwerk", "/hintergrund", "/logo", "/speicher")   # gehen auch ohne /k/<id>/
SYSTEM_THEMEN = {"kameras": (("kameraliste", "📷"), ("usb", "🔌"), ("kamera_wlan", "📡"), ("verbund", "🔗")),
                 "warnungen": (("warnungen", "⚠"), ("telegram", "📨"), ("brand", "🔥"), ("speicher", "💾")),
                 "zugang": (("konten", "👥"), ("netz", "📶")),
                 "aussehen": (("hintergrund", "🖼"),),
                 "wartung": (("update", "⬆"), ("protokoll", "📜"), ("dienst", "⏹"), ("werksreset", "🧨"))}
# alte Anker der Einstellungsseite, die jetzt unter /system liegen
NACH_SYSTEM = {t: b for b, themen in SYSTEM_THEMEN.items() for t, _ in themen if t != "warnungen"} | {
    "netzwerk": "zugang", "warnungen": "warnungen"}
KACHEL_IDS = tuple(dict.fromkeys([t for t, _ in REITER_GROW + REITER_KAMERA + REITER_FREI]
                                 + [t for th in SYSTEM_THEMEN.values() for t, _ in th]))
FORM_BEREICHE = ("kamera", "pflanzen", "licht", "fotos", "bild", "aufbewahrung", "erkennung", "frei")


def reiter_rahmen(reiter, inhalt, titel, hilfe, meldung="", formular_ziel="", umleiten=None):
    """Seite mit Reitern (z. B. Grow | Kamera). reiter: [(id, Titel, ((Thema, Symbol), …))].
    Jedes Stück des Inhalts trägt data-bereich="<Thema>". Die Adresse merkt sich Reiter bzw. Thema (#bild → Reiter
    Kamera, scrollt zu „Bild“), die Zurück-Taste funktioniert, und die Suche springt mit #<feldname> direkt zu einem Feld.
    formular_ziel: Alle Felder der Formular-Themen gehören zu EINEM Formular (form="einst"), gespeichert wird mit der
    Leiste unten. umleiten: {alter Anker: neue Adresse}."""
    e = html.escape
    knoepfe = "".join(f'<a class="reiter-knopf" href="#{r}" data-reiter="{r}">{t}</a>' for r, t, _ in reiter)
    chips = "".join(f'<div class="themen" data-themen="{r}">'
                    + "".join(f'<a href="#{th}">{sym} {T("kachel." + th)}</a>' for th, sym in themen) + '</div>'
                    for r, _, themen in reiter)
    leiste = ""
    if formular_ziel:
        leiste = (f'<div class="speichern-leiste" id="speichern-leiste"><form id="einst" method="post" action="{e(formular_ziel)}"></form>'
                  f'<span class="klein" id="geaendert" hidden>● {T("einst.geaendert")}</span>'
                  f'<button form="einst" type="submit">💾 {T("knopf.speichern")}</button></div>')
    meldung = f'<div class="karte meldung-karte"><b>{e(meldung)}</b></div>' if meldung else ""
    daten = {r: [th for th, _ in themen] for r, _, themen in reiter}
    return f"""<div class="karte reiter-kopf"><h2 style="margin:0 0 10px">{titel}{hilfe_knopf(hilfe)}</h2>
<div class="reiter-leiste">{knoepfe}</div>{chips}</div>{meldung}
{inhalt}{leiste}
<script>(function(){{
var reiter={json.dumps(daten)},formular={json.dumps(list(FORM_BEREICHE))},umleiten={json.dumps(umleiten or {})},erst={json.dumps(reiter[0][0])};
function reiterVon(h){{
  if(!h)return erst;if(reiter[h])return h;
  for(var r in reiter)if(reiter[r].indexOf(h)>=0)return r;
  var el=document.getElementById(h)||document.querySelector('[name="'+CSS.escape(h)+'"]'),b=el&&el.closest("[data-bereich]");
  return b?reiterVon(b.dataset.bereich):erst;
}}
function zeigen(){{
  var h=decodeURIComponent(location.hash.slice(1));
  if(umleiten[h]){{location.replace(umleiten[h]);return}}
  var r=reiterVon(h),themen=reiter[r];
  document.querySelectorAll("[data-reiter]").forEach(function(x){{x.classList.toggle("aktiv",x.dataset.reiter===r)}});
  ["grow","kamera"].forEach(function(m){{var s=document.querySelector('details[data-dd="'+m+'"]>summary');
    if(s&&reiter[m])s.classList.toggle("aktiv",m===r)}});
  document.querySelectorAll("[data-themen]").forEach(function(x){{x.hidden=x.dataset.themen!==r}});
  document.querySelectorAll("[data-bereich]").forEach(function(x){{x.hidden=themen.indexOf(x.dataset.bereich)<0}});
  var l=document.getElementById("speichern-leiste");
  if(l)l.hidden=!themen.some(function(t){{return formular.indexOf(t)>=0}});
  var ziel=null;
  if(h&&h!==r)ziel=document.querySelector('[data-bereich="'+CSS.escape(h)+'"]')||document.getElementById(h)
    ||document.querySelector('[name="'+CSS.escape(h)+'"]');
  if(ziel){{
    var feld=ziel.matches("input,select,textarea")?ziel:null,mark=feld?(feld.closest("label,div")||feld):ziel;
    mark.scrollIntoView({{block:feld?"center":"start"}});mark.classList.remove("gefunden");void mark.offsetWidth;mark.classList.add("gefunden");
    if(feld&&feld.type!=="hidden")feld.focus({{preventScroll:true}});
  }}else window.scrollTo(0,0);
}}
window.addEventListener("hashchange",zeigen);zeigen();
document.querySelectorAll("form").forEach(function(f){{f.addEventListener("submit",function(){{
  var t=location.hash.slice(1);if(t&&f.getAttribute("action")&&f.action.indexOf("#")<0)f.action+="#"+t;}})}});
document.addEventListener("invalid",function(ev){{var b=ev.target.closest("[data-bereich]");
  if(b&&b.hidden)location.hash=b.dataset.bereich}},true);
var g=document.getElementById("geaendert");
if(g)document.addEventListener("input",function(ev){{if(ev.target.form&&ev.target.form.id==="einst")g.hidden=false}});
}})()</script>"""


def zum_formular(teil, form_id="einst"):
    """Alle Eingabefelder dieses Stücks gehören zum Formular form_id, wo auch immer sie auf der Seite stehen."""
    return re.sub(r'<(input|select|textarea|button)\b(?![^>]*\sform=)', rf'<\1 form="{form_id}"', teil)


def thema(name, *karten):
    return f'<div data-bereich="{name}">' + "".join(karten) + '</div>'


def formular_karte(c, abschnitt, extra=""):
    """Ein Abschnitt aus formular() als eigene Karte, Felder gehören zum Formular „einst“."""
    return f'<div class="karte formular-karte">{zum_formular(formular(c, (abschnitt,), loeschen=True))}{extra}</div>'


def tauschen_karte(c):
    """Kamera kaputt oder durch eine bessere ersetzt: Tausch starten (Aufnahme pausiert, dann neue Kamera einbinden)."""
    e = html.escape
    if c.get("modus") == "frei" or not c["grow_laeuft"]:
        knopf = f'<p class="klein">{T("tauschen.ohne_grow")}</p>'
    else:
        knopf = (f'<form method="post" action="/tauschen" style="margin:0" onsubmit="return confirm({e(json.dumps(T("start.tauschen_frage")))})">'
                 f'<button>{T("start.tauschen")}</button></form>')
    return (f'<div class="karte"><h3 style="margin-top:0">🔁 {T("tauschen.titel")}{hilfe_knopf("umhaengen")}</h3>'
            f'<p>{T("start.tauschen_hilfe")}</p><div style="display:flex;gap:10px;flex-wrap:wrap;align-items:center">{knopf}'
            + (f'<a href="/umhaengen"><button type="button">{T("start.umhaengen")}</button></a>' if c["grow_laeuft"] and c.get("modus") != "frei" else "")
            + f'<a href="/kamera_verwalten?kamera={urllib.parse.quote(P().id)}"><button type="button">🔀 {T("zuordnen.knopf_lang")}</button></a>'
            + '</div></div>')


def usb_karte():
    kam = _aktuell.get()
    ziel = f"/usb?kamera={urllib.parse.quote(kam.id)}" if kam else "/usb"
    return (f'<div class="karte"><h3 style="margin-top:0">🔌 {T("usb.neu_titel")}{hilfe_knopf("flashen")}</h3>'
            f'<p>{T("usb.neu_text")}</p><p><a href="{ziel}"><button type="button">🔌 {T("usb.knopf")}</button></a></p></div>')


def seite_einstellungen(meldung="", form=None, puffer=("", False), kfw=("", False)):
    """Einstellungen dieser Kamera in zwei Reitern: 🌱 Grow (Pflanzen, Licht, Messung, Abschluss) und 📷 Kamera
    (Verbindung, Tauschen, Fotos, Aufbewahrung, Bild, Speicherkarte, Firmware)."""
    c = lade_config()
    if form:
        c = form_werte(c, form)
    e = html.escape
    firmware = thema("firmware", kamera_update_karte(*kfw), usb_karte())
    kamera = thema("kamera", formular_karte(c, "kamera"))
    bild = thema("bild", formular_karte(c, "belichtung"))
    if c.get("modus") == "frei":
        inhalt = (thema("frei", f'<div class="karte formular-karte">{zum_formular(frei_felder(c))}</div>') + kamera + bild
                  + thema("puffer", puffer_karte(*puffer)) + firmware
                  + thema("modus", f"""<div class="karte"><h3 style="margin-top:0">🌱 {T("frei.zurueck_titel")}</h3><p>{T("frei.zurueck_text")}</p>
<form method="post" action="/modus" onsubmit="return confirm({e(json.dumps(T("frei.zurueck_frage")))})">
<input type="hidden" name="modus" value="pflanzen"><button>🌱 {T("frei.zurueck_knopf")}</button></form></div>"""))
        reiter = [("kamera", T("reiter.freecam"), REITER_FREI)]
    else:
        abschluss = ""
        if c["grow_laeuft"] or c["einrichtung"]:
            abschluss = f"""<p>{T("abschluss.text", pfad=f"daten/kameras/{P().id}/grows/&lt;Name&gt;")}</p>
<form method="post" action="/abschliessen" onsubmit="return confirm({e(json.dumps(T("abschluss.frage")))})">
<label>{T("abschluss.name")}</label>
<input type="text" name="name" value="{e(c["grow_name"])}" placeholder="{e(T("form.grow_name_bsp"))}">
<p><button class="gefahr">{T("abschluss.knopf")}</button></p></form>"""
        markieren = ""
        if c["grow_laeuft"]:
            markieren = (f'<p><a href="/ausrichten"><button type="button">{T("einstellungen.markieren")}</button></a> '
                         f'<span class="klein">{T("einstellungen.markieren_hilfe")}</span></p>')
        kein_grow = f"<p>{T('abschluss.kein_grow')} <a href='/einrichten'>{T('hinweis.kein_grow.knopf')}</a></p>"
        alte = fruehere_grows()
        tabelle = (f'<p><a href="/grows"><button type="button">📦 {T("grows.zur_seite", n=len(alte))}</button></a></p>'
                   if alte else "")
        neu_messen = (f'<div style="border-top:1px solid var(--linie);margin-top:14px;padding-top:12px">'
                      f'<form method="post" action="/neuberechnen"><button>{T("einstellungen.neu_messen")}</button>{hilfe_knopf("neu_messen")}</form>'
                      f'<p class="klein">{T("einstellungen.neu_messen_hilfe")}</p></div>')
        inhalt = (thema("pflanzen", formular_karte(c, "pflanzen", markieren))
                  + thema("licht", formular_karte(c, "licht"))
                  + thema("erkennung", formular_karte(c, "erkennung", neu_messen))
                  + thema("abschluss", f'<div class="karte"><h3 style="margin-top:0">{T("abschluss.titel")}{hilfe_knopf("abschliessen")}</h3>'
                                       f'{abschluss or kein_grow}{tabelle}</div>')
                  + kamera + thema("tauschen", tauschen_karte(c))
                  + thema("fotos", formular_karte(c, "fotos")) + thema("aufbewahrung", formular_karte(c, "aufbewahrung"))
                  + bild + thema("puffer", puffer_karte(*puffer)) + firmware)
        reiter = [("grow", T("reiter.grow"), REITER_GROW), ("kamera", T("reiter.kamera"), REITER_KAMERA)]
    verweis = (f'<p class="klein system-verweis">⚙ {T("einst.system_verweis")} '
               f'<a href="/system">{T("nav.system")}</a></p>')
    return seite(T("seite.einstellungen"),
                 reiter_rahmen(reiter, inhalt + verweis, f'⚙ {T("seite.einstellungen")}', "einstellungen", meldung,
                               formular_ziel="/einstellungen",
                               umleiten={a: f"/system#{b}" for a, b in NACH_SYSTEM.items()}),
                 aktiv="einstellungen")


def kameras_liste_karte():
    e = html.escape
    zeilen = []
    for k in KAMERAS.values():
        token = _aktuell.set(k)
        try:
            c = lade_config()
            info = kamera_info()
        finally:
            _aktuell.reset(token)
        frei = c.get("modus") == "frei"
        stand = (e(T("zusatz.an", grow=kamera_name(zusatz_haupt(c)))) if zusatz_haupt(c) else T("kameras.freecam") if frei else
                 (e(c["grow_name"]) or T("kameras.grow_laeuft")) if c["grow_laeuft"] else T("kameras.kein_grow"))
        zeilen.append(f'<tr><td><b>{"📹" if frei else "📷"} {e(c["name"])}</b><div class="klein">{e(c["kamera_url"] or T("zuordnen.keine_kamera_kurz"))}</div></td>'
                      f'<td>{stand}</td><td class="klein">{e(info.get("firmware") or "–")}</td>'
                      f'<td style="white-space:nowrap"><a href="{k.basis}/">{T("nav.uebersicht")}</a> · '
                      f'<a href="{k.basis}/einstellungen#kamera">{T("nav.kamera_einstellungen")}</a> · '
                      f'<a href="/kamera_verwalten?kamera={urllib.parse.quote(k.id)}">🔀 {T("zuordnen.kurz")}</a></td></tr>')
    tabelle = (f'<div style="overflow-x:auto"><table class="links"><tr><th>{T("kameras.name")}</th><th>{T("kameras.stand")}</th>'
               f'<th>{T("kameras.firmware")}</th><th></th></tr>{"".join(zeilen)}</table></div>' if zeilen
               else f'<p>{T("kameras.keine")}</p>')
    return (f'<div class="karte"><h3 style="margin-top:0">📷 {T("kameras.titel")}{hilfe_knopf("alle")}</h3>{tabelle}'
            f'<p><a href="/usb"><button type="button">➕ {T("nav.neue_kamera")}</button></a></p></div>')


def warnungen_karten(meldungen):
    """Warnungen und ihre Grenzen je Kamera (eigenes Formular je Kamera), dazu der Brandverdacht je Kamera."""
    e = html.escape
    warn, brand = [], []
    for k in KAMERAS.values():
        token = _aktuell.set(k)
        try:
            c = lade_config()
            m, fehler = meldungen.get(("warnungen", k.id), ("", False))
            mtext = f'<p class="{"minus" if fehler else "plus"}"><b>{e(m)}</b></p>' if m else ""
            fid = f"warn-{k.id}"
            if c.get("modus") != "frei":
                felder = re.sub(r"<legend>.*?</legend>", f'<legend>{"📹" if c.get("modus") == "frei" else "📷"} {e(c["name"])}</legend>',
                                zum_formular(formular(c, ("warnungen",)), fid + "-f"), count=1, flags=re.S)
                warn.append(f'<div class="karte formular-karte" id="{e(fid)}">{mtext}'
                            f'<form id="{e(fid)}-f" method="post" action="{k.basis}/warnungen"></form>' + felder
                            + f'<p><button form="{e(fid)}-f">💾 {T("knopf.speichern")}</button></p></div>')
            if c.get("modus") != "frei":        # Brandverdacht gibt es nur im Grow-Modus
                b = brand_karte(*meldungen.get(("brand", k.id), ("", False)))
                b = re.sub(r'(?<=\s)(action|href|formaction)="/(?!/)', lambda x: f'{x.group(1)}="{k.basis}/', b)
                brand.append(b.replace("</h3>", f' <span class="klein">– {e(c["name"])}</span></h3>', 1))
        finally:
            _aktuell.reset(token)
    hinweis = f'<p class="klein">{T("system.warnungen_text")}</p>'
    return (thema("warnungen", f'<div class="karte"><h3 style="margin-top:0">⚠ {T("form.warnungen")}{hilfe_knopf("warnungen")}</h3>{hinweis}</div>', *warn),
            thema("brand", *brand))


def seite_system(meldung="", telegram=("", False), speicher=("", False), netz="", wlan=("", False), reset="", dienst="",
                 hintergrund=("", False), profil=("", False), logo=("", False), meldungen=None, verbund=("", False)):
    """Alles, was für ganz Planty gilt (nicht für eine Kamera): Kameras, Warnungen, Zugang, Aussehen, Wartung."""
    warn, brand = warnungen_karten(meldungen or {})
    inhalt = (thema("kameraliste", kameras_liste_karte()) + thema("usb", usb_karte())
              + thema("kamera_wlan", wlan_karte(*wlan, zurueck="/system")) + thema("verbund", verbund_karte(*verbund))
              + warn + thema("telegram", telegram_karte(*telegram)) + brand + thema("speicher", speicher_karte(*speicher))
              + thema("konten", profil_karte(*profil), konto_verweis()) + thema("netz", netz_karte(netz))
              + thema("hintergrund", logo_karte(*logo), hintergrund_karte(*hintergrund))
              + thema("update", update_karte()) + thema("protokoll", aenderungen_karte()) + thema("dienst", dienst_karte(dienst))
              + thema("werksreset", werksreset_karte(_client_ip.get(), reset)))
    reiter = [(b, T("nav.system_" + b), SYSTEM_THEMEN[b]) for b in SYSTEM_BEREICHE]
    return seite(T("nav.system"), reiter_rahmen(reiter, inhalt, T("nav.system"), "einstellungen", meldung), aktiv="system")


def profil_karte(meldung="", fehler=False):
    aktuell = lade_profil()
    meldung = (f'<p class="{"minus" if fehler else ""}"><b>{html.escape(meldung)}</b></p>' if meldung else "")
    return f"""<div class="karte" id="profil"><h3 style="margin-top:0">👥 {T("profil.titel")}{hilfe_knopf("konten")}</h3>{meldung}
<p>{T("profil.aktuell", profil=profil_text(aktuell))}</p>
<form method="post" action="/profil">{profil_auswahl(aktuell)}
<p><button>{T("knopf.speichern")}</button></p></form></div>"""


def aenderungen_karte():
    return (f'<div class="karte"><h3 style="margin-top:0">📜 {T("aend.titel")}</h3><p>{T("aend.karte_text")}</p>'
            f'<p><a href="/aenderungen"><button type="button">📜 {T("aend.zur_seite")}</button></a></p></div>')


def seite_aenderungen(seite_nr=1):
    e = html.escape
    pro_seite = 100
    alle = aenderungen_lesen()
    seiten = max(1, -(-len(alle) // pro_seite))
    seite_nr = min(max(1, seite_nr), seiten)
    konten = {k["id"]: k for k in lade_konten()}
    namen = {k.id: kamera_name(k) for k in KAMERAS.values()}
    zeilen = ""
    for x in alle[(seite_nr - 1) * pro_seite:seite_nr * pro_seite]:
        if x.get("konto"):
            k = konten.get(x["konto"])
            wer = e(konto_name(k)) if k else e(entschluesseln(x.get("wer")) or "") + f' <span class="klein">({T("aend.geloescht")})</span>'
        else:
            wer = f'<i>{T("aend.automatisch")}</i>'
        was = ""
        for pfad, alt, neu in x["aenderungen"]:
            m = re.match(r"kameras\[([^\]]+)\]\.?(.*)", pfad)
            if m:
                pfad = f'📷 {namen.get(m.group(1), m.group(1))} · {m.group(2)}'
            if neu == AENDERUNG_NEU:
                was += f'<div><code>{e(pfad)}</code>: <span class="plus">{T("aend.angelegt")}</span></div>'
            elif alt == AENDERUNG_WEG:
                was += f'<div><code>{e(pfad)}</code>: <span class="minus">{T("aend.entfernt")}</span></div>'
            else:
                was += (f'<div><code>{e(pfad)}</code>: <span class="minus">{e(str(alt)) or "–"}</span> → '
                        f'<span class="plus">{e(str(neu)) or "–"}</span></div>')
        zeilen += (f'<tr><td style="white-space:nowrap;vertical-align:top">{e(datum_zeit_kurz(x.get("zeit", "")))}</td>'
                   f'<td style="vertical-align:top">{wer}<div class="klein">{e(x.get("ip") or "")}</div></td>'
                   f'<td style="text-align:left;word-break:break-word">{was}</td></tr>')
    blaettern = " ".join(f'<a href="/aenderungen?seite={i}"{" style=font-weight:700" if i == seite_nr else ""}>{i}</a>'
                         for i in range(1, seiten + 1)) if seiten > 1 else ""
    inhalt = f"""<div class="karte"><h3 style="margin-top:0">📜 {T("aend.titel")}</h3><p>{T("aend.text")}</p>
{f'<p>{blaettern}</p>' if blaettern else ""}
{f'<div style="overflow-x:auto"><table><tr><th>{T("aend.wann")}</th><th>{T("aend.wer")}</th><th style="text-align:left">{T("aend.was")}</th></tr>{zeilen}</table></div>' if zeilen else f'<p class="klein">{T("aend.leer")}</p>'}
</div>"""
    return seite(T("aend.titel"), inhalt, hinweise=False)


def kamera_kurz(kam):
    """Kennzahlen einer Kamera für die Übersicht."""
    token = _aktuell.set(kam)
    try:
        cfg = lade_config()
        messungen = lese_messungen()
        korrigiere(messungen)
        tage = tageswerte(messungen)
        hinweis = ""
        pause = pause_info()
        if not cfg["grow_laeuft"]:
            hinweis = T("alle.markieren") if cfg["einrichtung"] else T("alle.kein_grow")
        elif pause:
            hinweis = T("alle.umhaengen")
        elif kamera_ausfall():
            hinweis = T("alle.ausfall")
        elif offene_warnungen():
            hinweis = "⚠ " + warnung_texte(offene_warnungen()[-1])[0]
        return {"chips": pflanzen_chips(cfg, messungen, tage, mini=True), "tag": grow_tag(cfg, messungen)[0],
                "kam": kam, "cfg": cfg, "letzte": messungen[-1] if messungen else None,
                "heute": tage[-1] if tage else None, "hinweis": hinweis, "tage": len(tage),
                "licht": licht_text(cfg), "standort": " · ".join(filter(None, (standort_text(cfg), lampe_text(cfg))))}
    finally:
        _aktuell.reset(token)


# ---------------------------------------------------------------- Fehlerbericht
# Planty stellt einen Bericht zusammen (System, Version, geschwärztes Protokoll) – verschickt aber nichts selbst:
# Der Browser öffnet das Ziel bzw. kopiert den Text. Weiteres Ziel (z. B. neues soziales Netzwerk): Eintrag ergänzen.
#   art "github":    öffnet das Issue-Formular .github/ISSUE_TEMPLATE/bug.yml vorausgefüllt
#   art "kopieren":  kopiert den Bericht als Text (max Zeichen) und öffnet url; Protokoll als Datei anhängen
MELDEWEGE = [
    {"id": "github", "name": "GitHub", "symbol": "🐙", "art": "github", "url": REPO_URL + "/issues/new"},
    {"id": "discord", "name": "Discord", "symbol": "💬", "art": "kopieren", "max": 2000,
     "url": "https://discord.com/channels/1578478940560031849/1578489763307196557"},
]
# gleiche Texte wie die Auswahl im GitHub-Formular (bug.yml), damit das Vorausfüllen passt
FB_SYSTEME = ("Windows (Installer)", "Linux", "Raspberry Pi", "Anderes / Other")
FB_BEREICHE = ("Installation / Start", "Weboberfläche / Web interface", "Kamera / Camera (USB, WLAN, Firmware)",
               "Messung / Measurement", "Warnungen, Telegram / Warnings, Telegram", "Konten, Login / Accounts, login",
               "Grows, Tagebuch / Grows, diary", "Anderes / Other")
FB_ZEILEN = 150                  # je Protokolldatei
_FB_MUSTER = [
    (re.compile(r"\b\d{5,}:[A-Za-z0-9_-]{30,}"), "<token>"),                              # Telegram-Bot-Token
    (re.compile(r"(//)[^/\s:@]+:[^/\s@]+@"), r"\1<zugang>@"),                              # http://name:pw@…
    (re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+"), "<e-mail>"),
    (re.compile(r"\b(?:[0-9A-Fa-f]{2}:){7,}[0-9A-Fa-f]{2}…?"), "<fingerabdruck>"),
    (re.compile(r"\b(?:[0-9A-Fa-f]{2}[:-]){5}[0-9A-Fa-f]{2}\b"), "<mac>"),
    (re.compile(r"(?<![\d.])(?!127\.0\.0\.1(?![\d.])|0\.0\.0\.0(?![\d.]))(?:\d{1,3}\.){3}\d{1,3}(?![\d.])"), "<ip>"),
    (re.compile(r"(?<![\w:])[0-9A-Fa-f]{0,4}(?::[0-9A-Fa-f]{0,4}){2,7}(?![\w:])"),
     lambda m: "<ip>" if ("::" in m.group(0) and len(m.group(0)) > 2) or m.group(0).count(":") >= 4 else m.group(0)),
    (re.compile(r"\b[A-Za-z0-9-]+\.(?:local|lan|home|internal|localdomain|fritz\.box)\b", re.I), "<host>"),
    (re.compile(r"(/home/|/Users/|\\Users\\)[^/\\\s]+"), r"\1<benutzer>"),
    (re.compile(r"(Chat gefunden \()[^)]*\)"), r"\1<name>)"),
]


def schwaerzen(text):
    """Ersetzt Persönliches im Protokoll durch Platzhalter (IP, MAC, Rechnername, Benutzerordner, Token …)."""
    try:
        heim = str(Path.home())
        if len(heim) > 3:
            text = text.replace(heim, "~")
    except RuntimeError:
        pass
    for muster, ersatz in _FB_MUSTER:
        text = muster.sub(ersatz, text)
    text = text.replace("<ip><ip>", "<ip>")              # ::ffff:1.2.3.4
    rechner = socket.gethostname().split(".")[0]
    if len(rechner) >= 4 and rechner.casefold() not in ("planty", "localhost", "healthcare"):
        text = re.sub(rf"(?<![\w-]){re.escape(rechner)}(?![\w-])", "<rechner>", text, flags=re.I)
    return text


@functools.lru_cache(maxsize=1)
def planty_version():
    """Version aus dem Installer, sonst git describe (Git-Klon), sonst leer."""
    if isinstance(INSTALLIERT, dict) and INSTALLIERT.get("version"):
        return str(INSTALLIERT["version"])
    if (BASIS / ".git").exists():
        try:
            def git(*a):
                return subprocess.run(["git", "-C", str(BASIS), *a], capture_output=True, text=True, timeout=5,
                                      creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout.strip()
            v = git("describe", "--tags", "--always", "--dirty")
            if v:
                return f"{v} ({git('log', '-1', '--format=%cs')})"
        except (OSError, subprocess.SubprocessError):
            pass
    return ""


def system_angaben():
    """(Auswahl fürs GitHub-Formular, Klartext) – z. B. ("Raspberry Pi", "Raspberry Pi 4 Model B · Debian 12 · aarch64")."""
    import platform
    maschine = platform.machine()
    if os.name == "nt":
        rel, ver = platform.win32_ver()[:2]
        try:
            if rel == "10" and int(ver.split(".")[2]) >= 22000:
                rel = "11"
        except (IndexError, ValueError):
            pass
        return FB_SYSTEME[0], f"Windows {rel} (Build {ver}) · {maschine}"
    if sys.platform == "darwin":
        return FB_SYSTEME[3], f"macOS {platform.mac_ver()[0]} · {maschine}"
    name = platform.platform(terse=True)
    try:
        for zeile in Path("/etc/os-release").read_text(encoding="utf-8", errors="replace").splitlines():
            if zeile.startswith("PRETTY_NAME="):
                name = zeile.split("=", 1)[1].strip().strip('"')
    except OSError:
        pass
    try:
        modell = Path("/proc/device-tree/model").read_bytes().rstrip(b"\0").decode(errors="replace").strip()
    except OSError:
        modell = ""
    if modell.startswith("Raspberry Pi"):
        return FB_SYSTEME[2], f"{modell} · {name} · {maschine}"
    return FB_SYSTEME[1], f"{name} · {maschine}"


def kameras_angaben():
    """Eine Zeile je Kamera: Sensor, Chip, Firmware, Modus – ohne Namen und Adressen."""
    teile = []
    for kam in KAMERAS.values():
        token = _aktuell.set(kam)
        try:
            info = kamera_info()
            modus = lade_config().get("modus", "pflanzen")
        except Exception:
            info, modus = {}, "?"
        finally:
            _aktuell.reset(token)
        werte = [str(info[k]) for k in ("sensor", "chip", "firmware") if info.get(k)]
        teile.append(f"{kam.id}: " + " · ".join(werte + [modus]))
    return "; ".join(teile) or T("fb.keine_kamera")


def protokoll_auszug():
    """Letzte Zeilen aller Protokolle (allgemein + je Kamera), geschwärzt."""
    teile = []
    quellen = [("planty.log", GLOBAL_LOGDATEI)] + [(f"kameras/{k.id}/planty.log", k.logdatei) for k in KAMERAS.values()]
    for titel, datei in quellen:
        try:
            with datei.open(encoding="utf-8", errors="replace") as f:
                zeilen = "".join(deque(f, maxlen=FB_ZEILEN)).rstrip("\n")
        except OSError:
            continue
        if zeilen:
            teile.append(f"===== {titel} =====\n{zeilen}")
    return schwaerzen("\n\n".join(teile))


def meldeweg_hinweis(w):
    if w["id"] == "github":
        return T("fb.ziel_github")
    if w["id"] == "discord":
        return T("fb.ziel_discord")
    return T("fb.ziel_kopieren", name=html.escape(w["name"]))


FAQ_THEMEN = ["esp32", "kameras", "linse", "autofokus"]      # Reihenfolge = Reihenfolge auf der Seite


def faq_kameras_html():
    """Für die Anleitung: welche Kameras hier hängen und ob sie einen Fokusmotor haben."""
    zeilen = []
    for k in KAMERAS.values():
        info = json_lesen(k.ordner / "kamera_info.json", {})
        if not info.get("sensor"):
            fokus = T("faq.unbekannt")
        elif info.get("af"):
            fokus = T("faq.fokus_motor")
        else:
            fokus = T("faq.fokus_fest")
        zeilen.append(f'<li>{T("faq.kamera_zeile", name=html.escape(kamera_name(k)), sensor=html.escape(str(info.get("sensor") or "?")), fokus=fokus)}'
                      + (f' – <a href="{k.basis}/schaerfe">🔍 {T("schaerfe.titel")}</a>' if ist_admin() else "") + '</li>')
    if not zeilen:
        return ""
    return f'<div style="background:var(--bg);border-radius:8px;padding:8px 12px;margin:8px 0"><b>{T("faq.deine_kameras")}</b><ul style="margin:4px 0">{"".join(zeilen)}</ul></div>'


def seite_faq():
    teile = []
    for k in FAQ_THEMEN:
        extra = faq_kameras_html() if k == "linse" else ""
        teile.append(f'<details class="karte faq" id="{k}"><summary><b>{T(f"faq.{k}.frage")}</b></summary>'
                     f'<div class="faq-text">{extra}{T(f"faq.{k}.antwort")}</div></details>')
    inhalt = (f'<div class="karte"><h2 style="margin-top:0">❓ {T("faq.titel")}</h2><p>{T("faq.intro")}</p>'
              f'<p>' + " · ".join(f'<a href="#{k}" onclick="faqAuf(\'{k}\')">{T(f"faq.{k}.frage")}</a>' for k in FAQ_THEMEN) + '</p></div>'
              + "".join(teile)
              + '<style>details.faq summary{cursor:pointer;font-size:17px}details.faq[open] summary{margin-bottom:10px}'
                '.faq-text table{border-collapse:collapse;width:100%}.faq-text td,.faq-text th{border-bottom:1px solid var(--linie);'
                'padding:6px;text-align:left;vertical-align:top}.faq-text li{margin:4px 0}</style>'
              '<script>function faqAuf(k){const d=document.getElementById(k);if(d)d.open=true}'
              'if(location.hash)faqAuf(location.hash.slice(1));'
              'addEventListener("hashchange",function(){faqAuf(location.hash.slice(1))})</script>')
    return seite(T("faq.titel"), inhalt, aktiv="faq")


def seite_fehlerbericht():
    import platform
    e = html.escape
    art, detail = system_angaben()
    version = planty_version()
    try:
        import PIL
        pillow = PIL.__version__
    except Exception:
        pillow = "?"
    installation = (T("fb.inst_installer") if isinstance(INSTALLIERT, dict) else
                    T("fb.inst_git") if (BASIS / ".git").exists() else T("fb.inst_ordner"))
    planty = f"{version or T('fb.version_unbekannt')} · {installation} · Python {platform.python_version()} · Pillow {pillow}"
    kameras = kameras_angaben()
    daten = {"art": art, "detail": detail, "version": version, "planty": planty, "kameras": kameras,
             "wege": MELDEWEGE, "t": {
                 "fehlt": T("fb.fehlt"), "gekuerzt": T("fb.gekuerzt"), "log_datei": T("fb.log_datei"),
                 "md_system": T("fb.md_system"), "md_planty": T("fb.md_planty"), "md_kameras": T("fb.md_kameras"),
                 "md_bereich": T("fb.md_bereich"), "f_was": T("fb.f_was"), "f_erwartet": T("fb.f_erwartet"),
                 "f_schritte": T("fb.f_schritte"), "nicht_kopiert": T("fb.nicht_kopiert")},
             "kopiert": T("fb.kopiert"), "zu_lang": T("fb.zu_lang")}
    js_daten = json.dumps(daten, ensure_ascii=False).replace("<", "\\u003c")
    bereiche = "".join(f"<option>{e(b)}</option>" for b in FB_BEREICHE)
    ziele = "".join(
        f'<div style="margin:10px 0"><button type="button" onclick="fbSenden({i})">{e(w["symbol"])} '
        f'{T("fb.knopf_ziel", name=e(w["name"]))}</button><div class="klein">'
        f'{meldeweg_hinweis(w)}'
        f'</div></div>' for i, w in enumerate(MELDEWEGE))
    feld = 'style="width:100%;box-sizing:border-box"'
    inhalt = f"""<div class="karte"><h3 style="margin-top:0">{T("fb.titel")}</h3>
<p>{T("fb.intro")}</p>
<table class="klein"><tr><th style="text-align:left">{T("fb.md_system")}</th><td>{e(detail)}</td></tr>
<tr><th style="text-align:left">{T("fb.md_planty")}</th><td>{e(planty)}</td></tr>
<tr><th style="text-align:left">{T("fb.md_kameras")}</th><td>{e(kameras)}</td></tr></table></div>
<div class="karte">
<p><label>{T("fb.f_titel")}<br><input id="fb-titel" {feld} maxlength="120" placeholder="{e(T("fb.f_titel_ph"))}"></label></p>
<p><label>{T("fb.f_bereich")}<br><select id="fb-bereich" multiple size="{len(FB_BEREICHE)}" {feld}>{bereiche}</select></label></p>
<p><label>{T("fb.f_was")}<br><textarea id="fb-was" rows="5" {feld}></textarea></label></p>
<p><label>{T("fb.f_erwartet")}<br><textarea id="fb-erwartet" rows="3" {feld}></textarea></label></p>
<p><label>{T("fb.f_schritte")}<br><textarea id="fb-schritte" rows="4" {feld} placeholder="1. …&#10;2. …"></textarea></label></p></div>
<div class="karte"><h3 style="margin-top:0">{T("fb.log_titel")}</h3>
<p><label><input type="checkbox" id="fb-log-an" checked> {T("fb.log_an")}</label></p>
<p class="klein">{T("fb.log_hinweis")}</p>
<textarea id="fb-log" rows="14" spellcheck="false" style="width:100%;box-sizing:border-box;font-family:monospace;font-size:12px">{e(protokoll_auszug())}</textarea>
<p><button type="button" onclick="fbLogSpeichern()">{T("fb.log_laden")}</button></p></div>
<div class="karte"><h3 style="margin-top:0">{T("fb.ziel_titel")}</h3>{ziele}
<p id="fb-meldung" style="font-weight:600"></p>
<textarea id="fb-text" rows="12" readonly hidden style="width:100%;box-sizing:border-box;font-family:monospace;font-size:12px"></textarea></div>
<script>
const FB={js_daten};
function fbW(id){{return document.getElementById(id).value.trim()}}
function fbBereiche(){{return Array.from(document.getElementById("fb-bereich").selectedOptions).map(o=>o.text)}}
function fbLog(){{return document.getElementById("fb-log-an").checked?fbW("fb-log"):""}}
function fbLogSpeichern(){{
  const a=document.createElement("a");
  a.href=URL.createObjectURL(new Blob([fbW("fb-log")+"\\n"],{{type:"text/plain;charset=utf-8"}}));
  a.download="planty-protokoll.txt";document.body.appendChild(a);a.click();a.remove();
}}
function fbMeldung(t){{document.getElementById("fb-meldung").textContent=t}}
function fbText(){{
  const t=FB.t,b=fbBereiche(),z=[];
  z.push("**🐞 "+fbW("fb-titel")+"**");
  z.push("**"+t.md_system+":** "+FB.detail);
  z.push("**"+t.md_planty+":** "+FB.planty);
  z.push("**"+t.md_kameras+":** "+FB.kameras);
  if(b.length)z.push("**"+t.md_bereich+":** "+b.join(", "));
  z.push("","**"+t.f_was+"**",fbW("fb-was"));
  if(fbW("fb-erwartet"))z.push("","**"+t.f_erwartet+"**",fbW("fb-erwartet"));
  if(fbW("fb-schritte"))z.push("","**"+t.f_schritte+"**",fbW("fb-schritte"));
  if(fbLog())z.push("","📎 "+t.log_datei);
  return z.join("\\n");
}}
function fbGithub(w){{
  const p=new URLSearchParams({{template:"bug.yml",title:"[Bug] "+fbW("fb-titel"),system:FB.art,
    system_detail:FB.detail,version:FB.planty,kamera:FB.kameras,was:fbW("fb-was"),
    erwartet:fbW("fb-erwartet"),schritte:fbW("fb-schritte")}});
  const b=fbBereiche();if(b.length)p.set("bereich",b.join(","));
  let log=fbLog();
  if(log){{
    const platz=7000-(w.url+"?"+p.toString()).length;let gek=false;
    const fass=s=>(gek?FB.t.gekuerzt+"\\n":"")+"```\\n"+s+"\\n```";
    while(log&&encodeURIComponent(fass(log)).length>platz){{gek=true;const n=log.indexOf("\\n",Math.ceil(log.length/8));log=n<0?"":log.slice(n+1)}}
    if(log)p.set("protokoll",fass(log));
  }}
  window.open(w.url+"?"+p.toString(),"_blank","noopener");
}}
function fbKopieren(w){{
  const text=fbText(),f=document.getElementById("fb-text");
  f.hidden=false;f.value=text;
  const msg=(text.length>w.max?FB.zu_lang.replace("{{n}}",text.length).replace("{{max}}",w.max).replace("{{name}}",w.name)+" ":"")
    +FB.kopiert.replace("{{name}}",w.name);
  const zurueck=()=>{{f.select();try{{document.execCommand("copy");fbMeldung(msg)}}catch(e){{fbMeldung(FB.t.nicht_kopiert)}}}};
  if(navigator.clipboard)navigator.clipboard.writeText(text).then(()=>fbMeldung(msg),zurueck);else zurueck();
  if(fbLog())fbLogSpeichern();
  window.open(w.url,"_blank","noopener");
}}
function fbSenden(i){{
  if(!fbW("fb-titel")||!fbW("fb-was")){{fbMeldung(FB.t.fehlt);return}}
  const w=FB.wege[i];
  if(w.art==="github")fbGithub(w);else fbKopieren(w);
}}
</script>"""
    return seite(T("fb.titel"), inhalt, hinweise=False)


# ---------------------------------------------------------------- Update (nur auf Knopfdruck) und Sicherung
# Planty sucht nie von selbst nach Updates und installiert nie von selbst etwas. Auf Knopfdruck fragt es GitHub
# nach dem neuesten Release – und zwar über die feste Nummer des echten Repositorys (bleibt auch bei Umbenennung
# gleich, ein Nachbau hätte eine andere). Heruntergeladen wird nur per HTTPS mit geprüftem Zertifikat von GitHub
# selbst (auch Weiterleitungen nur zu GitHub-Adressen), der Installer muss die SHA-256-Prüfsumme haben, die
# GitHub für genau diese Datei nennt, ein Git-Stand muss denselben Commit ergeben, den GitHub für das Release-Tag
# meldet. Vorher kann (und sollte) man eine Sicherung machen.
REPO_ID = 1482433931                      # GitHub-Nummer von artetremo-cell/planty-healthcare (unveränderlich)
REPO_NAME = "artetremo-cell/planty-healthcare"
REPO_BESITZER_ID = 286244923              # GitHub-Nummer des Kontos artetremo-cell
GITHUB_API = "https://api.github.com"
UPDATE_HOSTS = {"api.github.com", "github.com", "codeload.github.com", "objects.githubusercontent.com",
                "release-assets.githubusercontent.com"}
UPDATE_HOCHLADER = {"github-actions[bot]", "artetremo-cell"}   # wer Installer an Releases hängen darf
INSTALLER_NAME = re.compile(r"Planty-healthcare-Setup-\d+\.\d+\.\d+(?:-[0-9A-Za-z.]+)?\.exe")
UPDATE_ORDNER = DATENORT / "update"
SICHERUNG_ORDNER = DATENORT / "sicherungen"
UPDATE = {"laeuft": False, "schritt": "", "prozent": 0, "fehler": "", "info": None, "fertig": False}
update_sperre = threading.Lock()


class _NurGithub(urllib.request.HTTPRedirectHandler):
    """Weiterleitungen nur per HTTPS und nur zu GitHub – sonst Abbruch."""
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        ziel = urllib.parse.urlparse(newurl)
        if ziel.scheme != "https" or ziel.hostname not in UPDATE_HOSTS:
            raise ValueError(T("upd.fremde_adresse", adresse=ziel.hostname or newurl[:80]))
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def github_holen(url, accept="application/vnd.github+json", ziel=None, max_bytes=5_000_000, fortschritt=None):
    """GET bei GitHub. Ohne ziel: Antwort als bytes; mit ziel (Datei): (Größe, SHA-256)."""
    teile = urllib.parse.urlparse(url)
    if teile.scheme != "https" or teile.hostname not in UPDATE_HOSTS:
        raise ValueError(T("upd.fremde_adresse", adresse=teile.hostname or url[:80]))
    oeffner = urllib.request.build_opener(_NurGithub(), urllib.request.HTTPSHandler(
        context=ssl.create_default_context()))
    anfrage = urllib.request.Request(url, headers={"User-Agent": f"planty-healthcare ({REPO_URL})",
                                                   "Accept": accept, "X-GitHub-Api-Version": "2022-11-28"})
    try:
        with oeffner.open(anfrage, timeout=30) as r:
            if ziel is None:
                daten = r.read(max_bytes + 1)
                if len(daten) > max_bytes:
                    raise ValueError(T("upd.zu_gross"))
                return daten
            gesamt = int(r.headers.get("Content-Length") or 0)
            h, n = hashlib.sha256(), 0
            with open(ziel, "wb") as f:
                while True:
                    stueck = r.read(1 << 16)
                    if not stueck:
                        break
                    n += len(stueck)
                    if n > max_bytes:
                        raise ValueError(T("upd.zu_gross"))
                    h.update(stueck)
                    f.write(stueck)
                    if fortschritt and gesamt:
                        fortschritt(n * 100 // gesamt)
                f.flush()
                os.fsync(f.fileno())
            return n, h.hexdigest()
    except urllib.error.HTTPError as e:
        if e.code in (403, 429):
            raise ValueError(T("upd.zu_oft")) from None
        raise ValueError(T("upd.netz", grund=f"HTTP {e.code}")) from None
    except (urllib.error.URLError, OSError) as e:
        raise ValueError(T("upd.netz", grund=getattr(e, "reason", e))) from None


def github_json(pfad):
    try:
        return json.loads(github_holen(GITHUB_API + pfad))
    except json.JSONDecodeError:
        raise ValueError(T("upd.antwort_kaputt")) from None


def version_teile(text):
    """"v1.2.3-beta.4" → vergleichbares Tupel (Vorabversionen vor der fertigen), None wenn keine Version."""
    m = re.fullmatch(r"v?(\d+)\.(\d+)\.(\d+)(?:-([0-9A-Za-z.]+))?", (text or "").strip())
    if not m:
        return None
    vorab = m.group(4)
    if vorab is None:
        rest = (1,)
    else:
        rest = (0,) + tuple((0, int(x), "") if x.isdigit() else (1, 0, x) for x in vorab.split("."))
    return (int(m.group(1)), int(m.group(2)), int(m.group(3))) + rest


def installationsart():
    """"windows" (Installer), "git" (Git-Klon, z. B. Linux/Raspberry Pi) oder "ordner" (kein Update per Knopf)."""
    if os.name == "nt" and isinstance(INSTALLIERT, dict):
        return "windows"
    if (BASIS / ".git").exists() and shutil.which("git"):
        return "git"
    return "ordner"


def git(*args, timeout=60):
    umgebung = dict(os.environ, GIT_TERMINAL_PROMPT="0", LC_ALL="C")
    r = subprocess.run(["git", "-C", str(BASIS), *args], capture_output=True, text=True, timeout=timeout,
                       env=umgebung, **OHNE_FENSTER)
    return r.returncode, r.stdout.strip(), r.stderr.strip()


def repo_pruefen():
    """Fragt GitHub über die feste Repository-Nummer und prüft Name und Besitzer – sonst ValueError."""
    repo = github_json(f"/repositories/{REPO_ID}")
    if (repo.get("id") != REPO_ID or repo.get("full_name") != REPO_NAME
            or (repo.get("owner") or {}).get("id") != REPO_BESITZER_ID):
        raise ValueError(T("upd.falsches_repo", name=str(repo.get("full_name"))[:80]))
    return repo


def update_suchen():
    """Sucht (nur auf Knopfdruck) das neueste Release. Ergebnis → UPDATE["info"], ValueError bei Problemen."""
    art = installationsart()
    if art == "ordner":
        raise ValueError(re.sub(r"<[^>]+>", "", T("upd.art_ordner")) + " " + REPO_URL + "/releases")
    repo_pruefen()
    releases = [r for r in github_json(f"/repositories/{REPO_ID}/releases?per_page=30")
                if isinstance(r, dict) and not r.get("draft") and version_teile(r.get("tag_name"))]
    if not releases:
        raise ValueError(T("upd.keine_releases"))
    neu = max(releases, key=lambda r: version_teile(r["tag_name"]))
    info = {"tag": neu["tag_name"], "name": str(neu.get("name") or neu["tag_name"])[:120],
            "notizen": str(neu.get("body") or "")[:4000], "vorab": bool(neu.get("prerelease")),
            "datum": str(neu.get("published_at") or "")[:10], "art": art, "neuer": False, "hinweis": "",
            "gesucht": datetime.now().strftime("%H:%M")}
    if art == "windows":
        jetzt = version_teile(INSTALLIERT.get("version"))
        info["neuer"] = jetzt is None or version_teile(neu["tag_name"]) > jetzt
        datei = next((a for a in neu.get("assets") or [] if INSTALLER_NAME.fullmatch(str(a.get("name")))), None)
        if info["neuer"]:
            if not datei:
                raise ValueError(T("upd.kein_installer", tag=neu["tag_name"]))
            digest = str(datei.get("digest") or "")
            if not re.fullmatch(r"sha256:[0-9a-f]{64}", digest):
                raise ValueError(T("upd.keine_pruefsumme"))
            if (datei.get("uploader") or {}).get("login") not in UPDATE_HOCHLADER:
                raise ValueError(T("upd.fremder_hochlader"))
            info.update(datei=datei["name"], groesse=int(datei.get("size") or 0), sha256=digest[7:],
                        url=f"{GITHUB_API}/repositories/{REPO_ID}/releases/assets/{int(datei['id'])}")
    else:
        code, kopf, _ = git("rev-parse", "HEAD")
        if code:
            raise ValueError(T("upd.git_fehler", text="rev-parse"))
        vergleich = None
        try:
            vergleich = github_json(f"/repositories/{REPO_ID}/compare/{kopf}...{urllib.parse.quote(neu['tag_name'])}")
        except ValueError:
            pass                                    # Commit gibt es auf GitHub nicht (eigene Änderungen)
        status = (vergleich or {}).get("status")
        info["neuer"] = status == "ahead"
        if status in ("behind", "identical"):
            info["hinweis"] = T("upd.git_aktuell")
        elif status != "ahead":
            info["hinweis"] = T("upd.git_eigene")
        if info["neuer"]:
            info["commit"] = github_json(f"/repositories/{REPO_ID}/commits/"
                                         f"{urllib.parse.quote(neu['tag_name'])}").get("sha", "")
            if not re.fullmatch(r"[0-9a-f]{40}", info["commit"]):
                raise ValueError(T("upd.antwort_kaputt"))
            unsauber = git("status", "--porcelain", "--untracked-files=no")[1]
            if unsauber:
                info["neuer"] = False
                info["hinweis"] = T("upd.git_geaendert")
    info["firmware"] = release_firmware(neu["tag_name"])
    with update_sperre:
        UPDATE.update(info=info, fehler="")
    return info


def release_firmware(tag):
    """Version der Kamera-Firmware, die ein Release mitbringt ("" = unbekannt) – für den Hinweis auf der Update-Seite."""
    try:
        roh = github_json(f"/repositories/{REPO_ID}/contents/firmware/bin/esp32s3-cam/firmware.json"
                          f"?ref={urllib.parse.quote(tag)}")
        fw = str(json.loads(base64.b64decode(str(roh.get("content") or ""))).get("version") or "")
    except (ValueError, TypeError, AttributeError, binascii.Error):
        return ""
    return fw if re.fullmatch(r"planty-\d+", fw) else ""


def release_firmware_hinweis(info):
    """Hinweis, wenn das Update neue Firmware für Kameras (und daran angeschlossene Sensoren) mitbringt."""
    neu = info.get("firmware") or ""
    if not firmware_nr(neu) or firmware_nr(neu) <= firmware_nr(firmware_mitgeliefert()):
        return ""
    betroffen = [name for _, name, fw in kameras_firmware() if firmware_nr(fw) and firmware_nr(neu) > firmware_nr(fw)]
    liste = ", ".join(html.escape(n) for n in betroffen) or T("kfw.keine_betroffen")
    return f'<p>📷 <b>{T("kfw.release", version=html.escape(neu))}</b><br>{T("kfw.release_kameras", kameras=liste)}</p>'



def sicherung_teile(komplett=False):
    """[(Pfad im ZIP, Datei)] für eine Sicherung des Datenordners: Einstellungen, Zugang, Schlüssel, Messwerte,
    Tagebuch, Grows … – ohne Messbilder (fotos/), außer komplett. Sitzungen und Laufzeitdateien bleiben weg."""
    weg = {"planty.pid", "sitzungen.json"}
    teile = [("config.json", CONFIG)] if CONFIG.is_file() else []
    if DATEN.is_dir():
        for f in sorted(DATEN.rglob("*")):
            rel = f.relative_to(DATEN)
            if (not f.is_file() or f.name in weg or f.suffix == ".tmp" or f.name.endswith(".kaputt")
                    or (not komplett and "fotos" in rel.parts[:-1])):
                continue
            teile.append(((Path("daten") / rel).as_posix(), f))
    return teile


def sicherung_name(komplett=False):
    v = re.sub(r"[^0-9A-Za-z.-]+", "_", planty_version().split(" ")[0]) or "unbekannt"
    return f"planty-sicherung-{datetime.now():%Y-%m-%d_%H-%M}-{v}{'-komplett' if komplett else ''}.zip"


def sicherung_anlegen():
    """Sicherung (ohne Messbilder) in <Datenordner>/sicherungen/ – vor einem Update. Gibt den Pfad zurück."""
    SICHERUNG_ORDNER.mkdir(mode=0o700, parents=True, exist_ok=True)
    ziel = SICHERUNG_ORDNER / sicherung_name()
    tmp = ziel.with_suffix(".tmp")
    tmp.touch(mode=0o600)                   # nur für den eigenen Benutzer lesbar (Schlüssel und Passwörter drin)
    os.chmod(tmp, 0o600)
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED, allowZip64=True) as z:
        for pfad, datei in sicherung_teile():
            try:
                z.write(datei, pfad)
            except FileNotFoundError:
                pass
    with open(tmp, "rb+") as f:
        os.fsync(f.fileno())
    os.replace(tmp, ziel)
    return ziel


def update_schritt(schritt, prozent=0):
    with update_sperre:
        UPDATE.update(schritt=schritt, prozent=prozent)


def update_starten(form, ip):
    """POST /update/installieren: Passwort prüfen und das Update im Hintergrund ausführen."""
    login_bestaetigen(ip, form.get("login_passwort", [""])[0])
    with update_sperre:
        info = UPDATE["info"]
        if UPDATE["laeuft"]:
            raise ValueError(T("upd.laeuft_schon"))
        if not info or not info.get("neuer") or info.get("tag") != form.get("tag", [""])[0]:
            raise ValueError(T("upd.erst_suchen"))
        UPDATE.update(laeuft=True, fehler="", schritt="", prozent=0, fertig=False)
    sichern = "sichern" in form
    melde(f"Update auf {info['tag']} gestartet von {ip}{' (mit Sicherung)' if sichern else ''}")
    threading.Thread(target=update_ausfuehren, args=(dict(info), sichern), daemon=True, name="update").start()


def update_ausfuehren(info, sichern):
    try:
        if sichern:
            update_schritt(T("upd.schritt_sichern"))
            melde(f"Sicherung vor dem Update: {sicherung_anlegen()}")
        # Noch einmal frisch prüfen – zwischen Suchen und Installieren könnte sich etwas geändert haben
        update_schritt(T("upd.schritt_pruefen"))
        repo_pruefen()
        if info["art"] == "windows":
            UPDATE_ORDNER.mkdir(parents=True, exist_ok=True)
            ziel = UPDATE_ORDNER / info["datei"]
            update_schritt(T("upd.schritt_laden"))
            n, sha = github_holen(info["url"], accept="application/octet-stream", ziel=ziel,
                                  max_bytes=300_000_000, fortschritt=lambda p: update_schritt(T("upd.schritt_laden"), p))
            if not hmac.compare_digest(sha, info["sha256"]) or (info["groesse"] and n != info["groesse"]):
                ziel.unlink(missing_ok=True)
                raise ValueError(T("upd.pruefsumme_falsch"))
            melde(f"Update {info['tag']}: Installer geladen, SHA-256 stimmt mit GitHub überein ({sha[:16]}…)")
            update_schritt(T("upd.schritt_installieren"), 100)
            with update_sperre:
                UPDATE["fertig"] = True
            time.sleep(2)                           # Antwortseite noch ausliefern
            for k in KAMERAS.values():
                k.foto_sperre.acquire(timeout=60)
            sprache = SPRACHE["code"] if SPRACHE["code"] in ("de", "en") else "en"
            # /SILENT: Fortschrittsfenster, keine Fragen; der Installer beendet Planty und startet es danach neu
            subprocess.Popen([str(ziel), "/SILENT", "/SUPPRESSMSGBOXES", "/NORESTART", f"/LANG={sprache}",
                              "/PLANTYNEUSTART=1"],
                             creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP,
                             stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             close_fds=True)
            os._exit(0)
        # Git: genau den Commit holen, den GitHub für das Tag meldet, nur vorspulen (nie etwas überschreiben)
        update_schritt(T("upd.schritt_laden"))
        if git("status", "--porcelain", "--untracked-files=no")[1]:
            raise ValueError(T("upd.git_geaendert"))
        code, _, fehler = git("fetch", "--no-tags", f"{REPO_URL}.git", f"refs/tags/{info['tag']}", timeout=300)
        if code:
            raise ValueError(T("upd.git_fehler", text=fehler[-300:]))
        geholt = git("rev-parse", "FETCH_HEAD^{commit}")[1]
        if not hmac.compare_digest(geholt, info["commit"]):
            raise ValueError(T("upd.pruefsumme_falsch"))
        if git("merge-base", "--is-ancestor", "HEAD", geholt)[0]:
            raise ValueError(T("upd.git_eigene"))
        update_schritt(T("upd.schritt_installieren"), 100)
        code, _, fehler = git("merge", "--ff-only", geholt)
        if code:
            raise ValueError(T("upd.git_fehler", text=fehler[-300:]))
        melde(f"Update auf {info['tag']} installiert (Commit {geholt[:12]}, von GitHub bestätigt) – Neustart")
        with update_sperre:
            UPDATE["fertig"] = True
        time.sleep(2)
        for k in KAMERAS.values():
            k.foto_sperre.acquire(timeout=60)
        neu_ausfuehren()
    except Exception as e:
        melde(f"Update fehlgeschlagen: {e}")
        with update_sperre:
            UPDATE.update(laeuft=False, fehler=str(e), schritt="", prozent=0, fertig=False)


def update_aufraeumen():
    """Beim Start: heruntergeladene Installer früherer Updates entfernen (nur Plantys eigene Dateien)."""
    if UPDATE_ORDNER.is_dir():
        for f in UPDATE_ORDNER.iterdir():
            if f.is_file() and INSTALLER_NAME.fullmatch(f.name):
                f.unlink(missing_ok=True)


def update_status():
    with update_sperre:
        z = dict(UPDATE)
    text = T("upd.fertig_neustart") if z["fertig"] else z["schritt"] + (f" {z['prozent']} %" if z["prozent"] else "")
    return json.dumps({"laeuft": z["laeuft"], "text": text})


def seite_update(meldung="", fehler=False):
    e = html.escape
    art = installationsart()
    with update_sperre:
        zustand = dict(UPDATE)
    info = zustand["info"]
    version = planty_version() or T("fb.version_unbekannt")
    art_text = {"windows": T("upd.art_windows"), "git": T("upd.art_git")}.get(art, "–")
    meldung = (f'<p class="{"minus" if fehler else ""}"><b>{e(meldung)}</b></p>' if meldung else "")
    if zustand["fehler"]:
        meldung += f'<p class="minus"><b>{T("upd.fehlgeschlagen", fehler=e(zustand["fehler"]))}</b></p>'
    # Sicherung
    groesse_klein = groesse_alles = 0
    for pfad, f in sicherung_teile(True):
        try:
            n = f.stat().st_size
        except OSError:
            continue
        groesse_alles += n
        if "fotos" not in Path(pfad).parts[1:-1]:
            groesse_klein += n
    vorhandene = sorted(SICHERUNG_ORDNER.glob("planty-sicherung-*.zip")) if SICHERUNG_ORDNER.is_dir() else []
    sicherung = f"""<div class="karte"><h3 style="margin-top:0">💾 {T("upd.sicherung_titel")}</h3>
<p>{T("upd.sicherung_text")}</p>
<form method="post" action="/sicherung.zip" autocomplete="off">
<label>{T("usb.login_passwort")}</label><input type="password" name="login_passwort" autocomplete="current-password" required>
<p><button name="komplett" value="0">⬇ {T("upd.sicherung_klein", groesse=platz_text(groesse_klein))}</button>
<button name="komplett" value="1">⬇ {T("upd.sicherung_komplett", groesse=platz_text(groesse_alles))}</button></p></form>
<p class="klein">{T("upd.sicherung_inhalt")}</p>
<p class="klein">🔒 {T("upd.sicherung_geheim")}</p>
<p class="klein">{T("upd.wiederherstellen", ordner=e(str(DATENORT)))}</p>
{f'<p class="klein">{T("upd.lokale_sicherungen", n=len(vorhandene), ordner=e(str(SICHERUNG_ORDNER)))}</p>' if vorhandene else ""}</div>"""
    # Update
    if zustand["laeuft"]:
        prozent = f" {zustand['prozent']} %" if zustand["prozent"] else ""
        text = T("upd.fertig_neustart") if zustand["fertig"] else e(zustand["schritt"]) + prozent
        # Planty startet gleich neu: so lange nachfragen, bis das neue Planty antwortet (kein Fehlerbild im Browser)
        teil = (f'<p><b id="upd-stand">⏳ {text}</b></p><p class="klein">{T("upd.nicht_schliessen")}</p>'
                '<script>setInterval(function(){fetch("/update/status",{cache:"no-store"}).then(function(r){'
                'return r.json()}).then(function(d){if(!d.laeuft)location.href="/update";'
                'else document.getElementById("upd-stand").textContent="⏳ "+d.text}).catch(function(){})},2000)</script>')
    elif art == "ordner":
        teil = f'<p>{T("upd.art_ordner")}</p><p><a href="{REPO_URL}/releases" target="_blank" rel="noopener">{REPO_URL}/releases</a></p>'
    else:
        teil = f"""<form method="post" action="/update/suchen"><button>🔍 {T("upd.suchen")}</button></form>
<p class="klein">{T("upd.nie_automatisch")}</p>"""
        if info:
            kopf = (f'<p><b>{T("upd.neueste", tag=e(info["tag"]), datum=e(info["datum"]))}</b>'
                    f'{" · " + T("upd.beta") if info["vorab"] else ""} <span class="klein">({T("upd.gesucht", zeit=e(info["gesucht"]))})</span></p>')
            notizen = (f'<details><summary>{T("upd.notizen")}</summary><pre style="white-space:pre-wrap">'
                       f'{e(info["notizen"])}</pre></details>' if info["notizen"] else "")
            if info["neuer"]:
                pruef = (T("upd.geprueft_windows", datei=e(info["datei"]), groesse=platz_text(info["groesse"]),
                           sha=e(info["sha256"])) if info["art"] == "windows"
                         else T("upd.geprueft_git", commit=e(info["commit"][:12])))
                teil += f"""{kopf}{notizen}
{release_firmware_hinweis(info)}
<p class="klein">✅ {T("upd.echt", repo=e(REPO_NAME), nummer=REPO_ID)}<br>{pruef}</p>
<form method="post" action="/update/installieren" autocomplete="off"
 onsubmit="return confirm({e(json.dumps(T("upd.frage", tag=info["tag"])))})">
<input type="hidden" name="tag" value="{e(info["tag"])}">
<label><input type="checkbox" name="sichern" checked> {T("upd.vorher_sichern", ordner=e(str(SICHERUNG_ORDNER)))}</label>
<p class="klein">{T("upd.ablauf_windows") if info["art"] == "windows" else T("upd.ablauf_git")}</p>
<label>{T("usb.login_passwort")}</label><input type="password" name="login_passwort" autocomplete="current-password" required>
<p><button>⬆ {T("upd.installieren", tag=e(info["tag"]))}</button></p></form>"""
            else:
                teil += kopf + f'<p>✅ {info["hinweis"] or T("upd.aktuell")}</p>' + notizen
    inhalt = f"""<div class="karte"><h3 style="margin-top:0">⬆ {T("upd.titel")}{hilfe_knopf("update")}</h3>{meldung}
<p>{T("upd.installiert", version=e(version), art=art_text)}</p>
<p class="klein">💡 {T("upd.erst_sichern")}</p>{teil}</div>
{sicherung}"""
    return seite(T("upd.titel"), inhalt, hinweise=False)


def seite_alle(meldung=""):
    karten = []
    for kam in KAMERAS.values():
        if kamera_modus(kam) == "frei":
            karten.append(frei_karte(kam))
            continue
        k = kamera_kurz(kam)
        c = k["cfg"]
        bild = ""
        if k["letzte"]:
            q = urllib.parse.quote(k["letzte"]["datei"])
            bild = f'<img class="foto" src="{kam.basis}/foto?f={q}">'
        w = k["heute"]["wachstum"] if k["heute"] else None
        flaeche = f'{k["heute"]["flaeche"]:.2f} %' if k["heute"] else "–"
        n = len(c["pflanzen"])
        zus = " " + T("alle.zusammen") if n > 1 else ""
        grow = html.escape(c["grow_name"]) or (T("alle.grow_laeuft") if c["grow_laeuft"] else T("alle.kein_grow_kurz"))
        tag = " · " + T("alle.tag", n=k["tag"]) if k["tag"] and c["grow_laeuft"] else ""
        gemessen = T("alle.tage_gemessen_1") if k["tage"] == 1 else T("alle.tage_gemessen", n=k["tage"])
        karten.append(f"""<a href="{kam.basis}/" style="text-decoration:none;color:inherit">
<div class="karte kamkarte"><div class="oben">📷 {html.escape(c["name"])}</div>
<h3 style="margin:2px 0 10px">🌿 {grow}<span class="klein" style="font-weight:400">{tag}</span></h3>{bild}
<div style="margin-top:10px">{k["chips"]}</div>
{f'<p style="color:var(--minus)"><b>{html.escape(k["hinweis"])}</b></p>' if k["hinweis"] else ""}
<div style="margin-top:10px;display:grid;grid-template-columns:1fr 1fr;gap:14px"><div><div class="klein">{wachstum_titel(k["heute"])}{zus}</div><div class="zahl" style="font-size:26px">{pct(w)}</div></div>
<div><div class="klein">{T("start.blattflaeche")}{zus}</div><div class="zahl" style="font-size:26px">{flaeche}</div></div></div>
<p class="klein">{html.escape(k["standort"])}<br>{html.escape(c["kamera_url"])} · {T("alle.licht", plan=html.escape(k["licht"]))} · {gemessen}</p></div></a>""")
    erste = next(iter(KAMERAS.values()), None)
    return seite(T("seite.alle"), f"""
{netz_status(erste.basis + "/einstellungen" if erste else "")}
<div style="display:grid;grid-template-columns:repeat(auto-fill,minmax(min(100%,340px),1fr));gap:20px">{"".join(karten)}</div>
<div class="karte"><h3 style="margin-top:0">{T("alle.hinzufuegen")}{hilfe_knopf("alle")}</h3>
{f'<p><b>{html.escape(meldung)}</b></p>' if meldung else ""}
<p>{T("alle.hinzufuegen_text")}</p>
<p><a href="/usb"><button type="button">🔌 {T("usb.knopf")}</button></a> <a href="/einrichten"><button type="button">{T("alle.hinzufuegen_knopf")}</button></a></p>
<p class="klein">{T("usb.knopf_hilfe")}</p></div>
<div class="karte"><h3 style="margin-top:0">{T("alle.protokoll")}{hilfe_knopf("protokoll")}</h3>
<p><a href="/fehlerbericht"><button type="button">{T("fb.knopf")}</button></a></p><pre>{html.escape(chr(10).join(reversed(global_log)))}</pre></div>
""", nachladen=True, aktiv="alle")


# ---------------------------------------------------------------- Rauch- und Flammenverdacht
# Zusätzlich zum Rauchmelder, nie statt ihm: Alle BRAND_MINUTEN holt Planty ein kleines Bild in der aktuellen
# (Livebild-)Auflösung – ohne die Auflösung umzuschalten – und vergleicht es mit den letzten unauffälligen Bildern.
#   Flammen: neue, sehr helle, warm gefärbte Flecken (rot/orange/gelb), die vorher nicht da waren.
#   Rauch:   das Bild wird plötzlich dunstig – viel weniger Kanten und Farbe bei ähnlicher Helligkeit.
# Jeder Verdacht wird mit einem zweiten Bild ein paar Sekunden später geprüft; Rauch muss zusätzlich bei der nächsten
# Prüfung noch da sein. Ist die Prüfung aus, holt Planty dafür auch keine Bilder.
BRAND_MINUTEN = 2
BRAND_ABSTAND_S = float(os.environ.get("PLANTY_BRAND_SEKUNDEN") or BRAND_MINUTEN * 60)   # Tests: kürzer
BRAND_BESTAETIGEN_S = 4
BRAND_WIEDERHOLEN_MIN = 30          # bei anhaltendem Verdacht höchstens so oft erneut melden
BRAND_GROESSE = (320, 240)
NOTFALL_NACHRICHTEN = ("brand",)    # gehen an jeden verbundenen Telegram-Chat, egal was dort ausgewählt ist


def brand_merkmale(daten):
    """JPEG → Merkmale eines verkleinerten Bildes: Helligkeit, Kanten, Farbsättigung, Maske warmer heller Flecken."""
    from PIL import ImageFilter
    bild = Image.open(io.BytesIO(daten)).convert("RGB").resize(BRAND_GROESSE, Image.BILINEAR)
    grau = bild.convert("L")
    hell = statistics.fmean(pixel(grau))
    kanten = statistics.fmean(pixel(grau.filter(ImageFilter.FIND_EDGES)))
    saett = statistics.fmean(pixel(bild.convert("HSV").getchannel("S")))
    warm = bytearray(len(pixel(grau)))
    for i, (r, g, b) in enumerate(pixel(bild)):
        if r >= 235 and g >= 70 and r - b >= 100:         # fast gesättigtes Rot, deutlich warm: Flammenfarben
            warm[i] = 255
    return {"hell": hell, "kanten": kanten, "saett": saett,
            "warm": Image.frombytes("L", BRAND_GROESSE, bytes(warm))}


def brand_vergleich(m, referenz):
    """Verdacht gegenüber den Referenzbildern → (art oder None, Kennzahlen). art: "flamme" oder "rauch"."""
    from PIL import ImageChops, ImageFilter
    if not referenz:
        return None, {}
    letzte = referenz[-1]
    alt_warm = letzte["warm"].filter(ImageFilter.MaxFilter(5))     # kleine Verschiebungen nicht als neu zählen
    neu_warm = ImageChops.subtract(m["warm"], alt_warm)
    anteil = neu_warm.histogram()[255] / (BRAND_GROESSE[0] * BRAND_GROESSE[1])
    ref_hell = statistics.median(r["hell"] for r in referenz)
    ref_kanten = statistics.median(r["kanten"] for r in referenz)
    ref_saett = statistics.median(r["saett"] for r in referenz)
    k = {"flamme": round(anteil * 100, 2), "kanten": round(m["kanten"] / max(ref_kanten, 0.1), 2),
         "farbe": round(m["saett"] / max(ref_saett, 0.1), 2), "hell": round(m["hell"] / max(ref_hell, 0.1), 2)}
    licht_wechsel = k["hell"] > 1.8 or k["hell"] < 0.55        # Licht an/aus: das ganze Bild ändert sich
    if 0.0008 <= anteil <= 0.25 and not licht_wechsel:
        return "flamme", k
    if (ref_hell >= 25 and m["hell"] >= 25 and k["kanten"] < 0.55 and k["farbe"] < 0.8
            and 0.8 <= k["hell"] <= 1.6 and ref_kanten >= 2):
        return "rauch", k
    return None, k


def brand_bild_holen(cfg):
    """Ein Bild in der aktuellen Auflösung – wartet nicht, wenn gerade ein Foto läuft (dann eben beim nächsten Mal)."""
    if not lade_config().get("brand_an"):
        return None
    if not P().foto_sperre.acquire(timeout=5):
        return None
    try:
        return kamera_anfrage(cfg, "/capture", 10)
    finally:
        P().foto_sperre.release()


def brand_melden(art, daten, kennzahlen):
    ordner = P().ordner / "brand"
    ordner.mkdir(parents=True, exist_ok=True)
    datei = ordner / datetime.now().strftime("%Y-%m-%d_%H-%M-%S.jpg")
    datei.write_bytes(daten)
    melde(f"BRANDVERDACHT ({art}): {kennzahlen}")
    warnen("brand", f"warnung.brand_{art}", foto_pfad=datei)


def brand_pruefen(kam, zustand):
    """Eine Prüfung. zustand (im Speicher je Kamera): referenz, rauch_vorher, gemeldet."""
    cfg = lade_config()
    daten = brand_bild_holen(cfg)
    if not daten:
        return
    m = brand_merkmale(daten)
    art, k = brand_vergleich(m, zustand["referenz"])
    if art:                                         # zweites Bild: hält der Verdacht?
        kam.brand_wecken.wait(BRAND_BESTAETIGEN_S)
        if not lade_config().get("brand_an"):       # inzwischen ausgeschaltet: kein weiteres Bild
            return
        daten2 = brand_bild_holen(cfg)
        if daten2:
            m2 = brand_merkmale(daten2)
            art2, k = brand_vergleich(m2, zustand["referenz"])
            if art2 == art:
                daten, m = daten2, m2
            else:
                art = None
        else:
            art = None
    if art == "rauch" and not zustand["rauch_vorher"]:
        zustand["rauch_vorher"] = True              # Rauch erst glauben, wenn er bei der nächsten Prüfung noch da ist
        melde(f"Rauchverdacht – wird in {BRAND_MINUTEN} Min. noch einmal geprüft ({k})")
        return
    if art:
        if time.time() - zustand["gemeldet"] >= BRAND_WIEDERHOLEN_MIN * 60:
            zustand["gemeldet"] = time.time()
            brand_melden(art, daten, k)
        return                                      # verdächtige Bilder nicht in die Referenz
    zustand["rauch_vorher"] = False
    if zustand["referenz"] and abs(m["hell"] / max(zustand["referenz"][-1]["hell"], 0.1) - 1) > 0.45:
        zustand["referenz"] = []                    # Licht an/aus: neu anfangen
    zustand["referenz"] = (zustand["referenz"] + [m])[-6:]


def brand_schleife(kam):
    """Eigener Faden je Kamera. Aus = keine Kamera-Anfragen, nur alle 30 s nachsehen, ob es eingeschaltet wurde."""
    _aktuell.set(kam)
    zustand = {"referenz": [], "rauch_vorher": False, "gemeldet": 0.0}
    while True:
        try:
            cfg = lade_config()
            if not cfg.get("brand_an") or pause_info() or not cfg.get("kamera_url"):
                zustand.update(referenz=[], rauch_vorher=False)
                kam.brand_wecken.wait(30)
                kam.brand_wecken.clear()
                continue
            beginn = time.time()
            try:
                brand_pruefen(kam, zustand)
            except KameraFehler:
                pass
            except (OSError, http.client.HTTPException, KameraHttpFehler):
                pass                                # Kamera gerade weg – dafür gibt es die eigene Warnung
            kam.brand_wecken.wait(max(1, BRAND_ABSTAND_S - (time.time() - beginn)))
            kam.brand_wecken.clear()
        except KameraEntfernt:
            return
        except Exception as e:
            melde(f"Rauch-/Flammenprüfung: {e!r}")
            time.sleep(60)


def brand_karte(meldung="", fehler=False):
    c = lade_config()
    meldung = f'<p class="{"minus" if fehler else "plus"}"><b>{html.escape(meldung)}</b></p>' if meldung else ""
    return f"""<div class="karte"><h3 style="margin-top:0">🔥 {T("brand.titel")}{hilfe_knopf("brand")}</h3>{meldung}
<p class="minus"><b>{T("brand.kein_ersatz")}</b></p><p>{T("brand.text", minuten=BRAND_MINUTEN)}</p>
<form method="post" action="/brand"><label><input type="checkbox" name="brand_an"{" checked" if c.get("brand_an") else ""}> {T("brand.an")}</label>
<p><button>{T("knopf.speichern")}</button></p></form></div>"""


# ---------------------------------------------------------------- Fotospeicher der Kamera (Firmware ab planty-7)
# Meldet sich Planty länger nicht bei der Kamera (PC aus, WLAN weg …), fotografiert sie nach dem zuletzt geschickten
# Plan selbst weiter – auf die SD-Karte, ohne Karte in ihren internen Speicher (8 MB). Planty schickt den Plan alle
# PUFFER_ABSTAND_S Sekunden (das ist zugleich das Lebenszeichen) und holt danach gespeicherte Fotos ab: in
# Aufnahme-Reihenfolge, Zeit berichtigt, ausgewertet wie ein eigenes Foto, dann auf der Kamera gelöscht – außer
# „auf der SD-Karte behalten“ ist an (dann wird dort nur die Zeit im Foto berichtigt).
PUFFER_FIRMWARE = 7
PUFFER_ABSTAND_S = 300
PUFFER_WARTEN_MIN = 15              # so lange über das Foto-Intervall hinaus, bis die Kamera selbst fotografiert
PUFFER_DOPPELT_S = int(os.environ.get("PLANTY_PUFFER_DOPPELT_S") or 90)   # gibt es schon ein Foto so nah an dieser
#                                                                           Zeit, wird das gespeicherte nicht gewertet
PUFFER_EXIF_LAENGE = 186            # siehe firmware/PlantyCam/puffer_exif.h
PUFFER_BESCHREIBUNG = (62, 64)      # Stelle und Länge der Beschreibung „planty b=… u=… t=… q=…“
PUFFER_DATUM = (126, 166)           # DateTime und DateTimeOriginal (je 20 Bytes, Ortszeit)
PUFFER_NAME = re.compile(r"F\d{8}\.jpg")


def firmware_nr(text):
    m = re.fullmatch(r"planty-(\d+)", str(text or ""))
    return int(m.group(1)) if m else 0


def puffer_zustand():
    return json_lesen(P().ordner / "puffer.json", {})


def puffer_zustand_merken(**neu):
    z = puffer_zustand()
    z.update(neu)
    json_schreiben(P().ordner / "puffer.json", z)
    return z


def puffer_auswertbar(cfg):
    """Fotos gehören gerade zu einem Grow: läuft, keine Pause (Umhängen), keine Einrichtung.
    Freecam/Tracker: wenn sie nach Plan fotografiert (die Fotos landen dann im Freecam-Ordner)."""
    if cfg.get("modus") == "frei":
        return bool(tracker_intervall(cfg))
    return bool(cfg["grow_laeuft"] and cfg.get("modus") != "frei" and not cfg.get("einrichtung") and not pause_info())


def puffer_soll_an(cfg):
    """Soll die Kamera selbst weiterfotografieren?"""
    return bool(cfg.get("puffer_an")) and puffer_auswertbar(cfg)


def puffer_dunkel(cfg):
    """(von, bis) in Minuten ab Mitternacht, in denen die Kamera nicht fotografieren soll; (-1, -1) = immer."""
    if cfg.get("modus") == "frei":          # Freecam: rund um die Uhr; als Zusatzkamera wie ihr Grow
        haupt = zusatz_haupt(cfg)
        return mit_kamera(haupt, lambda: puffer_dunkel(lade_config())) if haupt else (-1, -1)
    s = sonnenzeiten(cfg)
    if s is not None:
        if s == "tag":
            return -1, -1
        if s == "nacht":
            return 0, 1439
        return int(s[1]) % 1440, int(s[0]) % 1440
    plan = licht_plan(cfg)
    if not plan or plan[0] == plan[1]:
        return -1, -1
    return plan[1], plan[0]


def kamera_immer(cfg):
    """Modus „Kamera fotografiert immer selbst“ wirksam? Nur mit SD-Karte (ohne Karte: Planty fotografiert wieder)."""
    return bool(cfg.get("kamera_immer") and cfg.get("puffer_an") and puffer_moeglich(cfg)
                and puffer_zustand().get("speicher") == "sd")


def puffer_plan(cfg, an=None):
    von, bis = puffer_dunkel(cfg)
    iv = max(1, min(1440, tracker_intervall(cfg) if cfg.get("modus") == "frei" else int(cfg["intervall_minuten"])))
    tz = int(datetime.now().astimezone().utcoffset().total_seconds())
    return {"zeit": int(time.time()), "tz": tz, "an": int(puffer_soll_an(cfg) if an is None else an), "iv": iv,
            "warten": min(2880, iv + PUFFER_WARTEN_MIN), "fs": int(cfg["foto_aufloesung"]), "dvon": von, "dbis": bis,
            "beh": int(bool(cfg.get("puffer_behalten"))), "immer": int(kamera_immer(cfg)), **verbund_plan_werte()}


def puffer_moeglich(cfg):
    return firmware_nr(kamera_info().get("firmware")) >= PUFFER_FIRMWARE


def puffer_zeiten(fotos, boot, uptime, jetzt):
    """Aufnahmezeit jedes gespeicherten Fotos (Unix-Zeit, Art "p" genau / "e" geschätzt). Gerechnet wird je
    Kamerastart (Neustart-Nr. b) mit dessen Startzeit: Foto-Zeit = Start + Laufzeit beim Foto (u).
    - Laufender Start: Start = jetzt − Laufzeit jetzt – genau, auch wenn die Kamera die Uhr nur geschätzt hatte.
    - Frühere Starts, neueste zuerst: Start aus dem letzten Foto mit Zeit von Planty (t − u), sonst aus dem letzten
      mit geschätzter Zeit; ohne jede Zeit (oder wenn er dann in den nächsten Start hineinragte): direkt vor dem
      nächsten Start. Abstände der Fotos innerhalb eines Starts stimmen immer (Laufzeit der Kamera)."""
    nach_start = {}
    for i, f in enumerate(fotos):
        nach_start.setdefault(f["b"], []).append(i)
    erg = [None] * len(fotos)
    naechster = jetzt - uptime
    for b in sorted(nach_start, reverse=True):
        nummern = nach_start[b]
        if b == boot:
            start, q = jetzt - uptime, "p"
        else:
            letzte_u = max(fotos[i]["u"] for i in nummern)
            start = q = None
            for art in ("p", "e"):
                mit_zeit = [i for i in nummern if fotos[i].get("t") and fotos[i].get("q") == art]
                if mit_zeit:
                    letztes = max(mit_zeit, key=lambda i: fotos[i]["u"])
                    start, q = fotos[letztes]["t"] - fotos[letztes]["u"], art
                    break
            if start is None or start + letzte_u >= naechster:
                start, q = naechster - letzte_u - 1, "e"
        for i in nummern:
            erg[i] = (min(start + fotos[i]["u"], jetzt), q)
        naechster = min(naechster, start)
    return erg


def puffer_exif_zeit(daten, t, q):
    """Zeit im Planty-Kopf des Fotos berichtigen (wie die Kamera bei /puffer/zeit) – Beschreibung, DateTime und
    DateTimeOriginal. Fotos ohne Planty-Kopf bleiben, wie sie sind."""
    stelle, laenge = PUFFER_BESCHREIBUNG
    roh = daten[stelle:stelle + laenge]
    m = re.match(rb"planty b=(\d+) u=(\d+) t=\d+ q=.", roh)
    if len(daten) < PUFFER_EXIF_LAENGE or daten[:4] != b"\xff\xd8\xff\xe1" or not m:
        return daten
    text = f"planty b={int(m.group(1)):05d} u={int(m.group(2)):010d} t={int(t):010d} q={q}".encode()
    text = text.ljust(laenge - 1)[:laenge - 1] + b"\0"
    datum = datetime.fromtimestamp(t).strftime("%Y:%m:%d %H:%M:%S").encode() + b"\0"
    neu = bytearray(daten)
    neu[stelle:stelle + laenge] = text
    for d in PUFFER_DATUM:
        neu[d:d + 20] = datum
    return bytes(neu)


def puffer_abholen(cfg):
    """Gespeicherte Fotos von der Kamera holen und auswerten. Gibt (abgeholt, gewertet) zurück."""
    abgeholt = gewertet = 0
    if not puffer_auswertbar(cfg):          # Fotos bleiben auf der Kamera, bis sie wieder zu einem Grow passen
        return abgeholt, gewertet
    z = puffer_zustand()
    frei = cfg.get("modus") == "frei"
    vorher_zeiten = frei_zeiten(cfg) if frei else [datetime.fromisoformat(m["zeit"]).timestamp() for m in lese_messungen()]
    behalten = bool(cfg.get("puffer_behalten"))
    immer = kamera_immer(cfg)
    for _ in range(100_000):
        liste = json.loads(kamera_anfrage(cfg, f"/puffer/liste?ab={z.get('bis', 0) + 1}", 20))
        if liste.get("id") != z.get("liste_id"):          # andere SD-Karte / neu formatiert: von vorn
            if z.get("liste_id") is not None and z.get("bis"):
                melde("Kameraspeicher gewechselt (andere SD-Karte oder neu eingerichtet) – Fotos darauf werden neu abgeholt")
            z = puffer_zustand_merken(liste_id=liste.get("id"), bis=0)
            continue
        fotos = [f for f in liste.get("fotos", []) if PUFFER_NAME.fullmatch(str(f.get("n", "")))
                 and int(f["n"][1:9]) > z.get("bis", 0)]
        if not fotos:
            # Alles bis zur nächsten Nummer ist erledigt (die Kamera zählt erst nach fertig geschriebenem Foto hoch)
            if int(liste.get("naechste_nr", 1)) - 1 > z.get("bis", 0):
                puffer_zustand_merken(bis=int(liste["naechste_nr"]) - 1)
            break
        sd_behalten = behalten and liste.get("speicher") == "sd"
        zeiten = puffer_zeiten(fotos, liste["boot"], liste["uptime_s"], time.time())
        for f, (t, q) in zip(fotos, zeiten):
            daten = kamera_anfrage(cfg, "/puffer/foto?n=" + f["n"], 60)
            if len(daten) != f["g"]:
                raise OSError(f"{f['n']}: {len(daten)} statt {f['g']} Bytes übertragen")
            try:
                Image.open(io.BytesIO(daten)).verify()
                kaputt = False
            except Exception:
                kaputt = True
            t = int(t)
            zeit = datetime.fromtimestamp(t)
            if kaputt:
                melde(f"Foto {f['n']} aus dem Kameraspeicher ist beschädigt – übersprungen")
            elif frei:
                daten = puffer_exif_zeit(daten, t, q)
                if any(abs(v - t) < PUFFER_DOPPELT_S for v in vorher_zeiten):
                    melde(f"Foto {f['n']} ({zeit:%d.%m. %H:%M}) aus dem Kameraspeicher: gibt es schon")
                else:
                    frei_ablegen(lade_config(), zeit, daten)
                    vorher_zeiten.append(t)
                    gewertet += 1
            else:
                daten = puffer_exif_zeit(daten, t, q)
                doppelt = any(abs(v - t) < PUFFER_DOPPELT_S for v in vorher_zeiten)
                start = cfg.get("grow_start") or ""
                if q == "e":
                    melde(f"Foto {f['n']}: Aufnahmezeit nach einem Neustart der Kamera geschätzt ({zeit:%d.%m. %H:%M})")
                if doppelt or (start and zeit.isoformat() < start) or not puffer_auswertbar(lade_config()):
                    melde(f"Foto {f['n']} ({zeit:%d.%m. %H:%M}) aus dem Kameraspeicher nicht gewertet – "
                          + ("es gibt schon ein Foto von da" if doppelt else "gehört zu keinem laufenden Grow"))
                else:
                    # Modus „immer selbst“: frische Fotos wie eigene auswerten (mit Prüfungen und Warnungen)
                    frisch = immer and time.time() - t < 2 * 60 * max(1, int(cfg["intervall_minuten"]))
                    auswerten(cfg, zeit, daten, nachtrag=not frisch)
                    vorher_zeiten.append(t)
                    gewertet += 1
            if sd_behalten:
                if not kaputt and (t != f.get("t") or q != f.get("q")):
                    kamera_anfrage(cfg, f"/puffer/zeit?n={f['n']}&t={t}&q={q}", 15)
            else:
                kamera_anfrage(cfg, "/puffer/loeschen?n=" + f["n"], 15)
            abgeholt += 1
            z = puffer_zustand_merken(bis=int(f["n"][1:9]))
    if gewertet:
        with P().sperre:                            # nachgeholte Fotos an die richtige Stelle der Zeitreihe
            zeilen = lese_messungen()
            if any(a["zeit"] > b["zeit"] for a, b in zip(zeilen, zeilen[1:])):
                schreibe_messungen(sorted(zeilen, key=lambda m: m["zeit"]))
    return abgeholt, gewertet


def puffer_abgleich(cfg, an=None):
    """Plan schicken (= Lebenszeichen), Zustand merken und gespeicherte Fotos abholen."""
    immer = kamera_immer(cfg)
    try:
        antwort = json.loads(kamera_anfrage(cfg, "/puffer/plan?" + urllib.parse.urlencode(puffer_plan(cfg, an), safe=":"), 10))
        if immer:                       # Planty fotografiert nicht selbst: Bildeinstellungen hier an die Kamera geben
            with P().foto_sperre:
                status = json.loads(kamera_anfrage(cfg, "/status", 5))
                neustart_pruefen(status)
                kamera_info_merken(status)
                klima_aus_status(status)
                bild_einstellungen_anwenden(cfg, status)
    except (OSError, http.client.HTTPException, KameraHttpFehler, ValueError) as e:
        if immer:
            erreichbarkeit_merken(False, str(e))
        raise
    if immer:
        erreichbarkeit_merken(True)
    z = puffer_zustand_merken(speicher=antwort.get("speicher"), frei=antwort.get("frei"), gesamt=antwort.get("gesamt"),
                              voll=antwort.get("voll"), an=antwort.get("an"), behalten=antwort.get("behalten"),
                              immer=antwort.get("immer", 0), verbund=antwort.get("verbund"),
                              v_gesendet=antwort.get("v_gesendet"), v_fehler=antwort.get("v_fehler"),
                              v_letzter_fehler=antwort.get("v_letzter_fehler"),
                              zeit=datetime.now().replace(microsecond=0).isoformat(), fehler="")
    if antwort.get("verbund") == 1:         # Server-Kamera: gesammelte Fotos der anderen abholen
        verbund_abholen(cfg)
    if antwort.get("id") == z.get("liste_id") and antwort.get("naechste_nr", 0) <= z.get("bis", 0) + 1:
        return                                      # nichts Neues auf der Kamera
    if not puffer_auswertbar(cfg):
        return
    with P().foto_sperre:
        abgeholt, gewertet = puffer_abholen(lade_config())
    if abgeholt:
        melde(f"{abgeholt} Fotos aus dem Kameraspeicher abgeholt, {gewertet} davon ausgewertet")
        if lade_config().get("modus") == "frei":
            return
        if immer:
            aufraeumen(lade_config())       # sonst macht das eine_runde() nach jedem eigenen Foto
        try:
            pruefen(lade_config())
        except Exception as e:
            melde(f"Fehler bei den Prüfungen: {e}")
    if antwort.get("voll"):
        melde("Kameraspeicher ist voll – die Kamera hat zuletzt keine Fotos mehr speichern können")


def puffer_loeschen_alle(cfg):
    antwort = json.loads(kamera_anfrage(cfg, "/puffer/loeschen?n=alle", 60))
    melde(f"Alle Fotos auf der Kamera gelöscht ({antwort.get('geloescht', 0)})")
    liste = json.loads(kamera_anfrage(cfg, "/puffer/liste?max=0", 15))
    puffer_zustand_merken(liste_id=liste.get("id"), bis=max(0, int(liste.get("naechste_nr", 1)) - 1), voll=0)
    return antwort.get("geloescht", 0)


def puffer_schleife(kam):
    """Eigener Faden je Kamera: alle PUFFER_ABSTAND_S Sekunden abgleichen. Ältere Firmware: nichts tun."""
    _aktuell.set(kam)
    gesendet_aus = False
    while True:
        try:
            cfg = lade_config()
            if not puffer_moeglich(cfg):
                pass
            elif puffer_soll_an(cfg) or verbund_rolle() == 1:   # Server-Kamera: immer abgleichen (Verbund-Fotos)
                puffer_abgleich(cfg)
                gesendet_aus = False
            elif not gesendet_aus:              # Pause, kein Grow, Freecam, ausgeschaltet: Kamera soll nicht selbst
                puffer_abgleich(cfg, an=False)  # fotografieren – einmal sagen (und Liegengebliebenes abholen)
                gesendet_aus = True
        except KameraFehler:
            pass                                # Passwort/Zertifikat – dafür gibt es eigene Warnungen
        except (OSError, http.client.HTTPException, KameraHttpFehler, ValueError) as e:
            puffer_zustand_merken(fehler=str(e)[:200])
        except KameraEntfernt:
            return
        except Exception as e:
            melde(f"Kameraspeicher: {e!r}")
        if kam.puffer_wecken.wait(PUFFER_ABSTAND_S):
            gesendet_aus = False
        kam.puffer_wecken.clear()


# ---------------------------------------------------------------- Kamera-Verbund (ab Firmware planty-8)
# Eine Kamera mit SD-Karte wird „Server-Kamera“: Meldet sich Planty nicht (PC aus, Planty beendet …), schicken die
# anderen Kameras ihre Notfall-Fotos über WLAN dorthin (HTTPS, Zertifikat per Fingerabdruck geprüft, eigener
# Verbund-Schlüssel) und holen sich dort die Uhrzeit. Ist die Server-Kamera nicht erreichbar, speichert jede Kamera
# selbst (wie ohne Verbund). Läuft Planty wieder, holt es alles bei der Server-Kamera ab und ordnet jedes Foto der
# Kamera zu, die es gemacht hat. Tiefschlaf gibt es nicht: die Kameras hängen am Netzteil und müssen erreichbar sein.
VERBUND_FIRMWARE = 8
VERBUND_NAME = re.compile(r"V\d{8}-[A-Za-z0-9-]{1,32}\.jpg")


def verbund_einstellung():
    v = lade_gesamt().get("verbund") or {}
    return {"server": str(v.get("server") or ""), "schluessel": str(v.get("schluessel") or "")}


def verbund_rolle(kid=None):
    """0 = kein Verbund, 1 = Server-Kamera, 2 = schickt Notfall-Fotos an die Server-Kamera."""
    kid = kid or P().id
    server = verbund_einstellung()["server"]
    if not server or server not in KAMERAS:
        return 0
    return 1 if kid == server else 2


def verbund_server_bereit(kam):
    """(bereit, Grund) – kann diese Kamera Server sein? Braucht Firmware ≥ planty-8 und eine SD-Karte.
    (Damit die anderen ihr Fotos schicken, braucht sie außerdem HTTPS – siehe verbund_client_ziel.)"""
    if firmware_nr(mit_kamera(kam, kamera_info).get("firmware")) < VERBUND_FIRMWARE:
        return False, T("verbund.grund_firmware")
    if mit_kamera(kam, puffer_zustand).get("speicher") != "sd":
        return False, T("verbund.grund_sd")
    return True, ""


def verbund_plan_werte():
    """Zusätze für /puffer/plan. Nur an Firmware ≥ planty-8 – ältere verwerfen eine so lange Adresse ganz."""
    if firmware_nr(kamera_info().get("firmware")) < VERBUND_FIRMWARE:
        return {}
    v = verbund_einstellung()
    rolle = verbund_rolle()
    if rolle == 1:
        return {"vrol": 1, "vkey": v["schluessel"]}
    if rolle == 2:
        server = KAMERAS[v["server"]]
        sc = mit_kamera(server, lade_config)
        if (verbund_server_bereit(server)[0] and str(sc.get("kamera_url") or "").startswith("https://")
                and sc.get("kamera_zertifikat")):
            return {"vrol": 2, "vhost": urllib.parse.urlsplit(sc["kamera_url"]).hostname or "",
                    "vfp": sc["kamera_zertifikat"], "vkey": v["schluessel"]}
    return {"vrol": 0}


def verbund_kamera(name):
    """Die Kamera, deren Netzwerkname (bzw. Name in /status) name ist."""
    name = name.lower()
    for k in KAMERAS.values():
        host = (urllib.parse.urlsplit(str(mit_kamera(k, lade_config).get("kamera_url") or "")).hostname or "").lower()
        if host.split(".")[0] == name or str(mit_kamera(k, kamera_info).get("name") or "").lower() == name:
            return k
    return None


def verbund_foto_verarbeiten(daten, t, q, name):
    """Im Zusammenhang der Kamera, die das Foto gemacht hat: auswerten (Grow) bzw. ablegen (Freecam/Tracker)."""
    try:
        Image.open(io.BytesIO(daten)).verify()
    except Exception:
        melde(f"Foto {name} vom Verbund-Server ist beschädigt – übersprungen")
        return False
    if not t:
        t = int(time.time())
        melde(f"Foto {name} vom Verbund-Server ohne Aufnahmezeit – Abholzeit genommen")
    zeit = datetime.fromtimestamp(t)
    with P().foto_sperre:
        cfg = lade_config()
        if cfg.get("modus") == "frei":
            if any(abs(v - t) < PUFFER_DOPPELT_S for v in frei_zeiten(cfg)):
                return False
            frei_ablegen(cfg, zeit, daten)
        else:
            start = cfg.get("grow_start") or ""
            grund = ("es gibt schon ein Foto von da" if any(abs(datetime.fromisoformat(m["zeit"]).timestamp() - t) < PUFFER_DOPPELT_S
                                                            for m in lese_messungen())
                     else "vor dem Grow-Start" if start and zeit.isoformat() < start
                     else "kein laufender Grow (oder Pause)" if not puffer_auswertbar(cfg) else "")
            if grund:
                melde(f"Foto {name} ({zeit:%d.%m. %H:%M}) vom Verbund-Server nicht gewertet – {grund}")
                return False
            auswerten(cfg, zeit, daten, nachtrag=True)
            with P().sperre:
                zeilen = lese_messungen()
                if any(a["zeit"] > b["zeit"] for a, b in zip(zeilen, zeilen[1:])):
                    schreibe_messungen(sorted(zeilen, key=lambda m: m["zeit"]))
    melde(f"Foto vom {zeit:%d.%m. %H:%M} über die Server-Kamera nachgeholt" + ("" if q == "p" else " (Zeit geschätzt)"))
    return True


def verbund_abholen(cfg):
    """Auf der Server-Kamera: gesammelte Fotos der anderen abholen, zuordnen, dort löschen. Gibt die Anzahl zurück."""
    if verbund_rolle() != 1 or firmware_nr(kamera_info().get("firmware")) < VERBUND_FIRMWARE:
        return 0
    n = 0
    unbekannt = set()
    for _ in range(500):
        liste = json.loads(kamera_anfrage(cfg, "/verbund/liste", 20))
        puffer_zustand_merken(verbund_wartet=int(liste.get("anzahl") or 0), verbund_empfangen=int(liste.get("empfangen") or 0))
        erledigt = 0
        for f in liste.get("fotos", []):
            datei = str(f.get("n", ""))
            if not VERBUND_NAME.fullmatch(datei):
                continue
            ziel = verbund_kamera(str(f.get("k", "")))
            if ziel is None:
                unbekannt.add(str(f.get("k", "")))
                continue
            daten = kamera_anfrage(cfg, "/verbund/foto?n=" + urllib.parse.quote(datei), 60)
            if len(daten) != int(f.get("g") or -1):
                raise OSError(f"{datei}: {len(daten)} statt {f.get('g')} Bytes übertragen")
            try:
                mit_kamera(ziel, verbund_foto_verarbeiten, daten, int(f.get("t") or 0), str(f.get("q") or "u"), datei)
            except Exception as e:
                melde(f"Verbund: {datei} nicht verarbeitet: {e!r}")
                continue                    # bleibt auf der Server-Kamera
            kamera_anfrage(cfg, "/verbund/loeschen?n=" + urllib.parse.quote(datei), 15)
            erledigt += 1
        n += erledigt
        if not erledigt:
            break
    if unbekannt:
        melde(f"Verbund: Fotos von unbekannten Kameras bleiben auf der Server-Kamera: {', '.join(sorted(unbekannt))[:200]}")
    if n:
        melde(f"Verbund: {n} Fotos anderer Kameras von der Server-Kamera abgeholt")
        puffer_zustand_merken(verbund_wartet=max(0, int(puffer_zustand().get("verbund_wartet") or 0) - n))
    return n


def verbund_speichern(form):
    server = (form.get("server") or [""])[0].strip()
    if server and server not in KAMERAS:
        raise ValueError(T("http.nicht_gefunden"))
    if server:
        def auffrischen():                  # Firmware/Speicher frisch abfragen (vielleicht gerade aktualisiert)
            try:
                kamera_info_merken(json.loads(kamera_anfrage(lade_config(), "/status", 5)))
                puffer_zustand_merken(speicher=json.loads(kamera_anfrage(lade_config(), "/puffer/liste?max=0", 10)).get("speicher"))
            except Exception:
                pass
        mit_kamera(KAMERAS[server], auffrischen)
        bereit, grund = verbund_server_bereit(KAMERAS[server])
        if not bereit:
            raise ValueError(T("verbund.nicht_bereit", grund=grund))
    roh = lade_gesamt()
    v = roh.get("verbund") or {}
    v["server"] = server
    if not v.get("schluessel"):
        v["schluessel"] = secrets.token_hex(16)
    roh["verbund"] = v
    speichere_gesamt(roh)
    melde(f"Kamera-Verbund: Server-Kamera „{kamera_name(KAMERAS[server])}“" if server else "Kamera-Verbund aus")
    for k in KAMERAS.values():             # gleich den neuen Plan an alle Kameras
        k.puffer_wecken.set()
    return T("verbund.gespeichert")


def verbund_karte(meldung="", fehler=False):
    e = html.escape
    v = verbund_einstellung()
    meldung = f'<p class="{"minus" if fehler else "plus"}"><b>{e(meldung)}</b></p>' if meldung else ""
    wahl = f'<option value="">{T("verbund.aus")}</option>'
    zeilen = []
    for k in KAMERAS.values():
        bereit, grund = verbund_server_bereit(k)
        name = kamera_name(k)
        wahl += (f'<option value="{e(k.id)}"{" selected" if v["server"] == k.id else ""}{"" if bereit else " disabled"}>'
                 f'{e(name)}{"" if bereit else " – " + e(grund)}</option>')
        z = mit_kamera(k, puffer_zustand)
        fw = mit_kamera(k, kamera_info).get("firmware") or "–"
        rolle = verbund_rolle(k.id)
        if rolle == 1:
            stand = T("verbund.stand_server", wartet=int(z.get("verbund_wartet") or 0), empfangen=int(z.get("verbund_empfangen") or 0))
        elif rolle == 2 and firmware_nr(fw) >= VERBUND_FIRMWARE:
            stand = T("verbund.stand_client", gesendet=int(z.get("v_gesendet") or 0), fehler=int(z.get("v_fehler") or 0))
            if z.get("v_letzter_fehler"):
                stand += f' <span class="klein">({e(str(z["v_letzter_fehler"]))})</span>'
        elif rolle == 2:
            stand = T("verbund.grund_firmware")
        else:
            stand = "–"
        zeilen.append(f'<tr><td><b>{e(name)}</b></td><td class="klein">{e(fw)} · {e(str(z.get("speicher") or "?"))}</td><td>{stand}</td></tr>')
    tabelle = (f'<div style="overflow-x:auto"><table class="links"><tr><th>{T("kameras.name")}</th><th>{T("verbund.technik")}</th>'
               f'<th>{T("verbund.zustand")}</th></tr>{"".join(zeilen)}</table></div>' if zeilen else "")
    return f"""<div class="karte"><h3 style="margin-top:0">🔗 {T("verbund.titel")}</h3>{meldung}<p>{T("verbund.text")}</p>
<form method="post" action="/verbund"><label>{T("verbund.server")}</label><select name="server">{wahl}</select>
<p><button>{T("knopf.speichern")}</button></p></form>{tabelle}<p class="klein">{T("verbund.hinweis")}</p></div>"""


def puffer_karte(meldung="", fehler=False):
    c = lade_config()
    e = html.escape
    meldung = f'<p class="{"minus" if fehler else "plus"}"><b>{e(meldung)}</b></p>' if meldung else ""
    info = kamera_info()
    z = puffer_zustand()
    fw = info.get("firmware") or ""
    if firmware_nr(fw) < PUFFER_FIRMWARE:
        stand = f'<p class="minus">{T("puffer.firmware_alt", firmware=e(fw or "?"))}</p>'
    elif not z.get("speicher"):
        stand = f'<p>{T("puffer.noch_nicht")}</p>'
    elif z["speicher"] == "keiner":
        stand = f'<p class="minus">{T("puffer.kein_speicher")}</p>'
    else:
        werte = {"frei": platz_text(z.get("frei") or 0), "gesamt": platz_text(z.get("gesamt") or 0),
                 "fotos": int((z.get("frei") or 0) / 250_000)}
        stand = "<p>" + (T("puffer.sd", **werte) if z["speicher"] == "sd" else T("puffer.intern", **werte)) + "</p>"
        if z.get("voll"):
            stand += f'<p class="minus"><b>{T("puffer.voll")}</b></p>'
        if z.get("fehler"):
            stand += f'<p class="klein">{T("puffer.letzter_fehler", fehler=e(z["fehler"]))}</p>'
    sd = z.get("speicher") == "sd"
    frage = json.dumps(T("puffer.loeschen_frage"))
    return f"""<div class="karte"><h3 style="margin-top:0">📥 {T("puffer.titel")}</h3>{meldung}
<p>{T("puffer.text", minuten=PUFFER_WARTEN_MIN)}</p>{stand}
<form method="post" action="/puffer"><input type="hidden" name="aktion" value="speichern">
<label><input type="checkbox" name="puffer_an"{" checked" if c.get("puffer_an") else ""}> {T("puffer.an")}</label><br>
<label><input type="checkbox" name="puffer_behalten"{" checked" if c.get("puffer_behalten") else ""}{"" if sd else " disabled"}> {T("puffer.behalten")}</label>
<p class="klein">{T("puffer.behalten_hilfe")}</p>
<label><input type="checkbox" name="kamera_immer"{" checked" if c.get("kamera_immer") else ""}{"" if sd else " disabled"}> {T("puffer.immer")}</label>
<p class="klein">{T("puffer.immer_hilfe")}</p>{f'<p class="plus"><b>{T("puffer.immer_aktiv")}</b></p>' if kamera_immer(c) else ""}
<p><button>{T("knopf.speichern")}</button></p></form>
<form method="post" action="/puffer" style="display:inline"><input type="hidden" name="aktion" value="abholen">
<button>📥 {T("puffer.abholen")}</button></form>
<form method="post" action="/puffer" style="display:inline" onsubmit="return confirm({e(frage)})">
<input type="hidden" name="aktion" value="loeschen"><button class="gefahr">🗑 {T("puffer.loeschen")}</button></form></div>"""


def puffer_post(form):
    """Formular der Karte „Fotospeicher in der Kamera“. Gibt (Meldung, Fehler) zurück."""
    aktion = (form.get("aktion") or [""])[0]
    cfg = lade_config()
    if aktion == "speichern":
        cfg["puffer_an"] = "puffer_an" in form
        if puffer_zustand().get("speicher") == "sd" or "puffer_behalten" in form:
            cfg["puffer_behalten"] = "puffer_behalten" in form
            cfg["kamera_immer"] = "kamera_immer" in form
        speichere_config(cfg)
        melde(f"Kameraspeicher: selbst weiterfotografieren {'an' if cfg['puffer_an'] else 'aus'}, "
              f"auf SD-Karte behalten {'an' if cfg['puffer_behalten'] else 'aus'}, "
              f"Kamera fotografiert immer selbst {'an' if cfg.get('kamera_immer') else 'aus'}")
        P().puffer_wecken.set()
        return T("puffer.gespeichert"), False
    if not puffer_moeglich(cfg):
        return T("puffer.firmware_alt", firmware=html.escape(kamera_info().get("firmware") or "?")), True
    try:
        if aktion == "abholen":
            with P().foto_sperre:
                abgeholt, gewertet = puffer_abholen(cfg)
            if abgeholt:
                melde(f"{abgeholt} Fotos aus dem Kameraspeicher abgeholt, {gewertet} davon ausgewertet")
            n = verbund_abholen(cfg)
            abgeholt, gewertet = abgeholt + n, gewertet + n
            return T("puffer.abgeholt", n=abgeholt, gewertet=gewertet), False
        if aktion == "loeschen":
            with P().foto_sperre:
                n = puffer_loeschen_alle(cfg)
            return T("puffer.geloescht", n=n), False
    except KameraFehler as e:
        return str(e), True
    except (OSError, http.client.HTTPException, KameraHttpFehler, ValueError) as e:
        return T("puffer.nicht_erreichbar", fehler=str(e)[:200]), True
    return "", False


# ---------------------------------------------------------------- Kamera-Firmware über WLAN aktualisieren (ab planty-7)
# Planty bringt die Kamera-Firmware mit (firmware/bin/esp32s3-cam, kommt mit jedem Planty-Update). Ist sie neuer als
# die auf der Kamera, kann man sie per Knopf über WLAN aufspielen: POST /ota mit SHA-256, die Kamera prüft, startet
# neu und meldet sich mit der neuen Version. Name, WLAN, Schlüssel und gespeicherte Fotos bleiben erhalten.
OTA_FIRMWARE = 7                        # ab dieser Version kann die Kamera per WLAN aktualisiert werden
OTA_WARTEN_S = 150                      # so lange auf die neu gestartete Kamera warten
KAMERA_UPDATE = {}                      # Kamera-ID → {"laeuft", "schritt", "fehler", "ergebnis"}


def firmware_mitgeliefert():
    return str(firmware_info().get("version") or "")


def firmware_veraltet(fw):
    """True, wenn die mitgelieferte Firmware neuer ist als fw (nur Planty-Firmware, sonst False)."""
    return bool(firmware_nr(fw)) and firmware_nr(firmware_mitgeliefert()) > firmware_nr(fw)


def kameras_firmware():
    """[(ID, Name, Firmware)] aller Kameras – aus dem zuletzt gemerkten /status."""
    erg = []
    for e in lade_gesamt().get("kameras", []):
        info = json_lesen(KAMERA_ORDNER / e["id"] / "kamera_info.json", {})
        erg.append((e["id"], e.get("name") or e["id"], str(info.get("firmware") or "")))
    return erg


def kamera_update_lauf(kid):
    z = KAMERA_UPDATE[kid]
    try:
        cfg = lade_config()
        neu = firmware_mitgeliefert()
        daten = (FIRMWARE_ORDNER / "firmware.bin").read_bytes()
        pruefsumme = hashlib.sha256(daten).hexdigest()
        alt = kamera_info().get("firmware") or "?"
        with P().foto_sperre:                   # keine Fotos, solange die Kamera neue Firmware bekommt
            z["schritt"] = T("kfw.senden", groesse=platz_text(len(daten)))
            melde(f"Kamera-Firmware wird aktualisiert: {alt} → {neu}")
            kamera_anfrage(cfg, "/ota", 300, methode="POST", daten=daten,
                           kopf={"X-Planty-Sha256": pruefsumme, "Content-Type": "application/octet-stream"})
            z["schritt"] = T("kfw.neustart")
            time.sleep(8)
            ende, status = time.time() + OTA_WARTEN_S, None
            while time.time() < ende:
                try:
                    status = json.loads(kamera_anfrage(cfg, "/status", 5))
                    break
                except KameraFehler:
                    raise
                except Exception:
                    time.sleep(3)
            if status is None:
                raise OSError(T("kfw.nicht_zurueck", s=OTA_WARTEN_S))
            neustart_pruefen(status)
            kamera_info_merken(status)
        if status.get("firmware") != neu:
            raise OSError(T("kfw.version_falsch", ist=status.get("firmware") or "?", soll=neu))
        melde(f"Kamera-Firmware aktualisiert: jetzt {neu}")
        z["ergebnis"] = T("kfw.fertig", version=neu)
        P().puffer_wecken.set()
    except Exception as e:
        melde(f"Kamera-Firmware-Update fehlgeschlagen: {e}")
        z["fehler"] = str(e)[:300]
    finally:
        z["laeuft"] = False


def kamera_update_starten(form, ip):
    login_bestaetigen(ip, (form.get("login_passwort") or [""])[0])
    kid = P().id
    if KAMERA_UPDATE.get(kid, {}).get("laeuft"):
        raise ValueError(T("kfw.laeuft_schon"))
    fw = kamera_info().get("firmware")
    if firmware_nr(fw) < OTA_FIRMWARE:
        raise ValueError(T("kfw.nur_usb", firmware=fw or "?"))
    if not firmware_veraltet(fw):
        raise ValueError(T("kfw.aktuell", version=fw))
    KAMERA_UPDATE[kid] = {"laeuft": True, "schritt": T("kfw.start"), "fehler": "", "ergebnis": ""}
    threading.Thread(target=contextvars.copy_context().run, args=(kamera_update_lauf, kid), daemon=True,
                     name=f"kamera-update-{kid}").start()


def kamera_update_karte(meldung="", fehler=False):
    e = html.escape
    fw = kamera_info().get("firmware") or ""
    neu = firmware_mitgeliefert()
    z = KAMERA_UPDATE.get(P().id, {})
    meldung = f'<p class="{"minus" if fehler else "plus"}"><b>{e(meldung)}</b></p>' if meldung else ""
    if z.get("fehler"):
        meldung += f'<p class="minus"><b>{T("kfw.fehler", fehler=e(z["fehler"]))}</b></p>'
    elif z.get("ergebnis"):
        meldung += f'<p class="plus"><b>✅ {e(z["ergebnis"])}</b></p>'
    stand = f'<p>{T("kfw.stand", kamera=e(fw or "?"), neu=e(neu or "?"))}</p>'
    if z.get("laeuft"):
        teil = (f'<p><b>⏳ {e(z.get("schritt", ""))}</b></p><p class="klein">{T("kfw.nicht_ausstecken")}</p>'
                + teil_nachladen("kamera-firmware", f"{P().basis}/einstellungen", 3000))
    elif not fw:
        teil = f'<p>{T("kfw.unbekannt")}</p>'
    elif firmware_nr(fw) < OTA_FIRMWARE:
        teil = (f'<p>{T("kfw.nur_usb", firmware=e(fw))}</p>'
                f'<p><a href="/usb?kamera={e(P().id)}"><button type="button">🔌 {T("usb.knopf")}</button></a></p>')
    elif firmware_veraltet(fw):
        frage = json.dumps(T("kfw.frage", alt=fw, neu=neu))
        teil = f"""<p>{T("kfw.text")}</p>
<form method="post" action="/kamera_update" autocomplete="off" onsubmit="return confirm({e(frage)})">
<label>{T("usb.login_passwort")}</label><input type="password" name="login_passwort" autocomplete="current-password" required>
<p><button>🔄 {T("kfw.knopf", alt=e(fw), neu=e(neu))}</button></p></form>"""
    else:
        teil = f'<p>✅ {T("kfw.aktuell", version=e(fw))}</p>'
    return (f'<div class="karte" id="kamera-firmware" data-laeuft="{1 if z.get("laeuft") else 0}">'
            f'<h3 style="margin-top:0">🔄 {T("kfw.titel")}</h3>{meldung}{stand}{teil}</div>')


def firmware_hinweis():
    """Kameraseiten (nur Admins): Hinweis, wenn Planty neuere Kamera-Firmware mitbringt."""
    if not ist_admin():
        return ""
    fw = kamera_info().get("firmware") or ""
    if not firmware_veraltet(fw) or KAMERA_UPDATE.get(P().id, {}).get("laeuft"):
        return ""
    return (f'<div class="karte"><p>🔄 {T("kfw.hinweis", alt=html.escape(fw), neu=html.escape(firmware_mitgeliefert()))} '
            f'<a href="/einstellungen#firmware">{T("kfw.hinweis_link")}</a></p></div>')


def kamera_starten(pid, starten=True):
    kam = KAMERAS[pid] = Kamera(pid)
    if starten:
        kam.starten()
    return kam


# ---------------------------------------------------------------- Kameras zuordnen und löschen
# Ein Eintrag in config.json („kamera-1“ …) ist ein Platz: Grow bzw. Freecam mit allen Daten. Die Kamera-Hardware
# (Adresse, Passwort, Zertifikat und was Planty über das Gerät weiß) lässt sich jederzeit einem anderen Platz geben;
# der bisherige Platz bekommt dann dessen Kamera (Tausch) oder bleibt ohne Kamera, bis wieder eine zugeordnet wird.
HARDWARE_FELDER = ("kamera_url", "kamera_passwort", "kamera_zertifikat")
HARDWARE_DATEIEN = ("kamera_info.json", "kamera_laufzeit.json", "erreichbar.json", "puffer.json")
ZUORDNEN_NEU = ("frei_neu", "grow_neu")
verwalten_sperre = threading.Lock()


def mit_kamera(kam, f, *args, **kw):
    """f() mit dieser Kamera als „aktueller“ ausführen (z. B. von der System-Seite aus)."""
    token = _aktuell.set(kam)
    try:
        return f(*args, **kw)
    finally:
        _aktuell.reset(token)


def neue_kamera_id(roh):
    vorhanden = {e["id"] for e in roh["kameras"]}
    n = 1
    while f"kamera-{n}" in vorhanden or (KAMERA_ORDNER / f"kamera-{n}").exists():
        n += 1
    return f"kamera-{n}"


def platz_beschreibung(c):
    """Kurzbeschreibung eines Platzes für Auswahllisten: Name · Grow/Pflanzen bzw. Freecam."""
    if zusatz_haupt(c):
        art = T("zusatz.an", grow=kamera_name(zusatz_haupt(c)))
    elif c.get("modus") == "frei":
        art = T("kameras.freecam")
    elif c["grow_laeuft"]:
        namen = ", ".join(p.get("name", "") for p in c["pflanzen"][:4]) + (" …" if len(c["pflanzen"]) > 4 else "")
        art = f'{c["grow_name"] or T("kameras.grow_laeuft")} ({namen})'
    else:
        art = T("kameras.kein_grow")
    return f'{c["name"]} · {art}'


def zusatz_haupt(c):
    """Freecam als Zusatzkamera eines Grows: die Kamera (Platz) des Grows, sonst None."""
    return KAMERAS.get(c.get("zusatz_zu") or "") if c.get("modus") == "frei" else None


def zusatz_kameras(kid):
    """Zusatzkameras, die an diesem Grow hängen."""
    return [k for k in list(KAMERAS.values()) if k.id != kid and mit_kamera(k, lade_config).get("zusatz_zu") == kid
            and kamera_modus(k) == "frei"]


def zusatz_karte():
    """Übersicht eines Grows: das neueste Foto jeder Zusatzkamera (weitere Ansichten derselben Pflanzen)."""
    e = html.escape
    teile = []
    for k in zusatz_kameras(P().id):
        c = mit_kamera(k, lade_config)
        bild = f'<p class="klein">{T("zusatz.noch_kein_foto")}</p>'
        for tag in frei_tage(c)[:2]:
            fotos = frei_fotos(c, tag)
            if fotos:
                f = urllib.parse.quote(f"{tag}/{fotos[-1]}")
                bild = (f'<a href="{k.basis}/"><img class="foto" src="{k.basis}/freifoto?f={f}&klein=1" loading="lazy"></a>'
                        f'<div class="klein">{e(tag)} {e(fotos[-1][:8].replace("-", ":"))}</div>')
                break
        teile.append(f'<div><b>📹 {e(c["name"])}</b>{bild}<p class="klein"><a href="{k.basis}/">{T("zusatz.ansehen")}</a> · '
                     f'<a href="/kamera_verwalten?kamera={urllib.parse.quote(k.id)}">{T("zusatz.zur_haupt")}</a></p></div>')
    if not teile:
        return ""
    return (f'<div class="karte"><h3 style="margin-top:0">📹 {T("zusatz.titel")}</h3><p class="klein">{T("zusatz.text")}</p>'
            f'<div class="zwei">{"".join(teile)}</div></div>')


def hardware_text(c):
    if not c.get("kamera_url"):
        return T("zuordnen.keine_kamera_kurz")
    return urllib.parse.urlsplit(c["kamera_url"]).hostname or c["kamera_url"]


def _hardware_tauschen(a, b):
    """Kamera-Hardware zwischen zwei Plätzen tauschen (b=None: Platz a gibt seine Kamera ab → leer).
    Nur unter verwalten_sperre und mit beiden foto_sperren aufrufen."""
    for name in HARDWARE_DATEIEN:
        pa, pb = a.ordner / name, (b.ordner / name if b else None)
        tmp = a.ordner / (name + ".tausch")
        if pa.exists():
            os.replace(pa, tmp)
        if pb and pb.exists():
            os.replace(pb, pa)
        if tmp.exists():
            if pb:
                os.replace(tmp, pb)
            else:
                tmp.unlink()


def _nach_neuer_hardware(kam, alt_url):
    """Platz hat eine andere Kamera bekommen: laufender Grow → wie beim Kamera-Tausch neu ausrichten/einmessen."""
    def innen():
        c = lade_config()
        AUTOFOKUS.pop(kam.id, None)
        KAMERA_UPDATE.pop(kam.id, None)
        kam.anzeige_bild = None
        zustand("zertifikat_fremd", "")
        if not c["kamera_url"]:
            melde(f"Kamera {alt_url or '–'} wurde einem anderen Platz zugeordnet – hier ist jetzt keine Kamera")
        else:
            melde(f"Kamera zugeordnet: {c['kamera_url']} (vorher {alt_url or 'keine'})")
        if c.get("modus") != "frei" and c["grow_laeuft"] and c["kamera_url"]:
            pause = pause_info() or {"seit": datetime.now().replace(microsecond=0).isoformat(), "tausch": True}
            pause["eingebunden"] = datetime.now().replace(microsecond=0).isoformat()
            json_schreiben(kam.pause, pause)
            melde("Neue Kamera am laufenden Grow: Aufnahme pausiert, bis sie ausgerichtet ist "
                  f"(„Kamera umhängen → Fertig“, sonst automatisch nach {PAUSE_MAX_MIN} Min.)")
        elif c.get("modus") != "frei" and c["grow_laeuft"] and not c["kamera_url"]:
            if not pause_info():
                json_schreiben(kam.pause, {"seit": datetime.now().replace(microsecond=0).isoformat(), "tausch": True})
                melde("Grow ohne Kamera: Aufnahme pausiert, bis eine Kamera zugeordnet ist")
    mit_kamera(kam, innen)
    kam.jetzt_foto.set()
    kam.puffer_wecken.set()
    kam.brand_wecken.set()


def kamera_zuordnen(quelle, ziel, name="", ip="", passwort=None, entfernen=False):
    """Die Kamera von Platz quelle wandert nach ziel: eine andere Platz-ID (Tausch der Kameras), „frei_neu“ (neue
    Freecam) oder „grow_neu“ (neuer Platz für einen neuen Grow). entfernen=True: Platz quelle danach löschen.
    Gibt die ID des Platzes zurück, der jetzt die Kamera hat."""
    if passwort is not None:
        login_bestaetigen(ip, passwort)
    with verwalten_sperre:
        a = KAMERAS.get(quelle)
        if not a:
            raise ValueError(T("usb.ziel_fehlt"))
        ca = mit_kamera(a, lade_config)
        if ziel.startswith("zusatz:"):
            haupt = KAMERAS.get(ziel[7:])
            ch = mit_kamera(haupt, lade_config) if haupt and haupt is not a else None
            if not ch or ch.get("modus", "pflanzen") != "pflanzen":
                raise ValueError(T("usb.ziel_fehlt"))
            if not ca["kamera_url"]:
                raise ValueError(T("zuordnen.quelle_leer"))
            if ca.get("modus") == "frei" or not (ca["grow_laeuft"] or pause_info_von(a)):
                # Platz ohne laufenden Grow (frisch eingebunden, Freecam): wird selbst zur Zusatzkamera
                def umstellen():
                    c = lade_config()
                    c.update(modus="frei", zusatz_zu=haupt.id, einrichtung="", grow_laeuft=False,
                             frei_intervall=c.get("frei_intervall") if c.get("modus") == "frei" else ch["intervall_minuten"])
                    if c["frei_intervall"] not in FREI_INTERVALLE:
                        c["frei_intervall"] = 30
                    speichere_config(c)
                mit_kamera(a, umstellen)
                a.jetzt_foto.set()
                melde(f"„{ca['name']}“ ist jetzt Zusatzkamera an „{ch['name']}“")
                ziel_id = quelle
                entfernen = False
            else:
                ziel_id = None
        else:
            ziel_id = None
        if ziel_id:
            pass
        elif ziel in ZUORDNEN_NEU or ziel.startswith("zusatz:"):
            if not ca["kamera_url"]:
                raise ValueError(T("zuordnen.quelle_leer"))
            with config_sperre:
                roh = lade_gesamt()
                kid = neue_kamera_id(roh)
                eintrag = {"id": kid, "name": (name.strip()[:60] or f'{ca["name"]} 2'), "grow_laeuft": False,
                           "modus": "pflanzen" if ziel == "grow_neu" else "frei"}
                if ziel.startswith("zusatz:"):
                    eintrag.update(zusatz_zu=ziel[7:], frei_intervall=ch["intervall_minuten"]
                                   if ch["intervall_minuten"] in FREI_INTERVALLE else 30)
                eintrag.update({k: ca.get(k, "") for k in HARDWARE_FELDER})
                for e in roh["kameras"]:
                    if e["id"] == quelle:
                        e.update({k: "" for k in HARDWARE_FELDER})
                roh["kameras"].append(eintrag)
                speichere_gesamt(roh)
            b = kamera_starten(kid, starten=False)
            with a.foto_sperre, b.foto_sperre:
                _hardware_tauschen(a, b)
            b.starten()
            _nach_neuer_hardware(a, ca["kamera_url"])
            _nach_neuer_hardware(b, "")
            ziel_id = kid
        else:
            b = KAMERAS.get(ziel)
            if not b or ziel == quelle:
                raise ValueError(T("usb.ziel_fehlt"))
            cb = mit_kamera(b, lade_config)
            if not ca["kamera_url"] and not cb["kamera_url"]:
                raise ValueError(T("zuordnen.quelle_leer"))
            with a.foto_sperre, b.foto_sperre:
                with config_sperre:
                    roh = lade_gesamt()
                    ea = next(e for e in roh["kameras"] if e["id"] == quelle)
                    eb = next(e for e in roh["kameras"] if e["id"] == ziel)
                    for k in HARDWARE_FELDER:
                        ea[k], eb[k] = cb.get(k, ""), ca.get(k, "")
                    speichere_gesamt(roh)
                _hardware_tauschen(a, b)
            _nach_neuer_hardware(a, ca["kamera_url"])
            _nach_neuer_hardware(b, cb["kamera_url"])
            ziel_id = ziel
        melde(f"Kamera von „{ca['name']}“ ({quelle}) → {ziel_id}")
    if entfernen:
        kamera_loeschen(quelle)
    return ziel_id


def pause_info_von(kam):
    return json_lesen(kam.pause, None)


def kamera_sicherung_ordner(kid, name):
    zeit = datetime.now().strftime("%Y%m%d-%H%M%S")
    return SICHERUNG_ORDNER / f"geloeschte-kamera-{ordnername(name) or kid}-{zeit}"


def kamera_loeschen(kid, ip="", passwort=None, grow_verwerfen=False):
    """Platz (Kamera-Eintrag) entfernen: Fäden stoppen, Eintrag aus der config, Ordner mit allen Daten (Grows,
    Messungen, Tagebuch) in eine Sicherung verschieben. Tagesfotos im Archivordner bleiben, wo sie sind."""
    if passwort is not None:
        login_bestaetigen(ip, passwort)
    with verwalten_sperre:
        kam = KAMERAS.get(kid)
        if not kam:
            raise ValueError(T("usb.ziel_fehlt"))
        c = mit_kamera(kam, lade_config)
        if c["grow_laeuft"] and c.get("modus") != "frei" and not grow_verwerfen:
            raise ValueError(T("loeschen.grow_laeuft"))
        for k in zusatz_kameras(kid):
            def loesen():
                c2 = lade_config()
                c2["zusatz_zu"] = ""
                speichere_config(c2)
            mit_kamera(k, loesen)
        with kam.foto_sperre, kam.sperre:
            kam.entfernt = True
            with config_sperre:
                roh = lade_gesamt()
                eintrag = next((e for e in roh["kameras"] if e["id"] == kid), {})
                roh["kameras"] = [e for e in roh["kameras"] if e["id"] != kid]
                speichere_gesamt(roh)
            KAMERAS.pop(kid, None)
        for ev in (kam.jetzt_foto, kam.puffer_wecken, kam.brand_wecken):
            ev.set()
        ziel = kamera_sicherung_ordner(kid, c["name"])
        ziel.parent.mkdir(parents=True, exist_ok=True)
        if kam.ordner.exists():
            verschieben(kam.ordner, ziel)
        ziel.mkdir(parents=True, exist_ok=True)
        json_schreiben(ziel / "eintrag.json", {k: v for k, v in eintrag.items() if k not in GEHEIME_FELDER})
        for k in lade_konten():
            t = konto_telegram(k)
            if t["kameras"] and kid in t["kameras"]:
                telegram_konto_aendern(k["id"], kameras=[i for i in t["kameras"] if i != kid])
        AUTOFOKUS.pop(kid, None)
        KAMERA_UPDATE.pop(kid, None)
    melde(f"Kamera „{c['name']}“ ({kid}, {c['kamera_url'] or 'ohne Kamera'}) gelöscht – Daten gesichert in {ziel}")
    return ziel


def freie_kameras():
    """Plätze mit Kamera, aber ohne Aufgabe (Pflanzenmodus ohne Grow und ohne Einrichtung) – z. B. frisch eingebunden."""
    frei = []
    for k in KAMERAS.values():
        c = mit_kamera(k, lade_config)
        if c["kamera_url"] and c.get("modus", "pflanzen") == "pflanzen" and not c["grow_laeuft"] and not c["einrichtung"]:
            frei.append(k)
    return frei


def seite_kamera_verwalten(kid, meldung="", fehler=False):
    """Eine Kamera einem anderen Platz zuordnen (Grow, neue Freecam, neuer Grow) oder den Platz löschen."""
    e = html.escape
    kam = KAMERAS.get(kid)
    if not kam:
        return None
    c = mit_kamera(kam, lade_config)
    andere = [(k, mit_kamera(k, lade_config)) for k in KAMERAS.values() if k is not kam]
    hat = bool(c["kamera_url"])
    pw = (f'<label>{T("usb.login_passwort")}</label>'
          f'<input type="password" name="login_passwort" required autocomplete="current-password">')
    if hat:
        optionen = "".join(
            f'<label style="display:block;margin:6px 0"><input type="radio" name="ziel" value="{e(k.id)}" required> '
            f'{T("zuordnen.an_platz", platz=e(platz_beschreibung(ck)))}<span class="klein"> – '
            + (T("zuordnen.tausch_mit", kamera=e(hardware_text(ck))) if ck["kamera_url"] else T("zuordnen.platz_leer"))
            + '</span></label>' for k, ck in andere)
        optionen += "".join(
            f'<label style="display:block;margin:6px 0"><input type="radio" name="ziel" value="zusatz:{e(k.id)}" required> '
            f'➕ {T("zuordnen.zusatz", grow=e(ck["name"]))}<span class="klein"> – {T("zuordnen.zusatz_hilfe")}</span></label>'
            for k, ck in andere if ck.get("modus", "pflanzen") == "pflanzen" and (ck["grow_laeuft"] or ck["einrichtung"]))
        optionen += (f'<label style="display:block;margin:6px 0"><input type="radio" name="ziel" value="grow_neu" required> '
                     f'🌱 {T("zuordnen.grow_neu")}</label>'
                     f'<label style="display:block;margin:6px 0"><input type="radio" name="ziel" value="frei_neu" required> '
                     f'📹 {T("zuordnen.frei_neu")}</label>'
                     f'<label>{T("zuordnen.neuer_name")}</label><input type="text" name="name" maxlength="60" '
                     f'placeholder="{e(T("zuordnen.neuer_name_bsp"))}">')
        zuordnen = f"""<div class="karte"><h3 style="margin-top:0">🔀 {T("zuordnen.titel")}</h3>
<p>{T("zuordnen.text", kamera=f"<b>{e(hardware_text(c))}</b>", platz=f"<b>{e(c['name'])}</b>")}</p>
<form method="post" action="/kamera_zuordnen"><input type="hidden" name="quelle" value="{e(kid)}">{optionen}
<label style="display:block;margin:10px 0"><input type="checkbox" name="entfernen" value="1"> {T("zuordnen.entfernen", platz=e(c["name"]))}</label>
<p class="klein">{T("zuordnen.hinweis")}</p>{pw}
<p><button>🔀 {T("zuordnen.knopf")}</button></p></form></div>"""
    else:
        quellen = [(k, ck) for k, ck in andere if ck["kamera_url"]]
        optionen = "".join(
            f'<label style="display:block;margin:6px 0"><input type="radio" name="quelle" value="{e(k.id)}" required> '
            f'📷 {e(hardware_text(ck))} <span class="klein">({e(platz_beschreibung(ck))})</span></label>' for k, ck in quellen)
        zuordnen = f"""<div class="karte"><h3 style="margin-top:0">🔀 {T("zuordnen.holen_titel")}</h3>
<p>{T("zuordnen.holen_text", platz=f"<b>{e(c['name'])}</b>")}</p>""" + (f"""
<form method="post" action="/kamera_zuordnen"><input type="hidden" name="ziel" value="{e(kid)}">{optionen}{pw}
<p><button>🔀 {T("zuordnen.knopf")}</button></p></form>""" if quellen else f'<p>{T("zuordnen.keine_quellen")}</p>') + f"""
<p><a href="/usb?kamera={e(urllib.parse.quote(kid))}"><button type="button">🔌 {T("usb.knopf")}</button></a></p></div>"""
    laeuft = c["grow_laeuft"] and c.get("modus") != "frei"
    loeschen = f"""<div class="karte" style="border:2px solid var(--gefahr)"><h3 style="margin-top:0">🗑 {T("loeschen.titel")}</h3>
<p>{T("loeschen.text", platz=f"<b>{e(c['name'])}</b>", ordner=f"<code>{e(str(SICHERUNG_ORDNER))}</code>")}</p>
<form method="post" action="/kamera_loeschen" onsubmit="return confirm({e(json.dumps(T("loeschen.frage", platz=c["name"])))})">
<input type="hidden" name="kamera" value="{e(kid)}">""" + (
        f'<p class="minus">{T("loeschen.grow_warnung")}</p><label style="display:block;margin:6px 0">'
        f'<input type="checkbox" name="grow_verwerfen" value="1" required> {T("loeschen.grow_verstanden")}</label>'
        if laeuft else "") + f"""{pw}<p><button class="gefahr">🗑 {T("loeschen.knopf")}</button></p></form></div>"""
    kopf = (f'<p><a href="/system#kameraliste">← {T("nav.system")}</a> · '
            f'<a href="{kam.basis}/">{T("nav.uebersicht")}</a></p>')
    meld = (f'<div class="karte" style="border:2px solid {"var(--gefahr)" if fehler else "var(--akzent)"}">{e(meldung)}</div>'
            if meldung else "")
    return seite(T("zuordnen.seite", platz=c["name"]),
                 f'<h2>📷 {e(c["name"])} <span class="klein">({e(hardware_text(c))})</span></h2>{kopf}{meld}{zuordnen}{loeschen}',
                 aktiv="system")


# Für jede Antwort: Planty darf nicht in fremde Seiten eingebettet werden (Clickjacking), Formulare und Skripte nur
# von Planty selbst, keine Adressen an fremde Seiten weitergeben (Referer), Dateitypen nicht erraten.
SICHERHEITS_KOPF = (
    ("Content-Security-Policy", "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' "
     "'unsafe-inline'; img-src 'self' data: blob:; connect-src 'self'; object-src 'none'; base-uri 'none'; "
     "form-action 'self'; frame-ancestors 'none'"),
    ("X-Frame-Options", "DENY"),
    ("X-Content-Type-Options", "nosniff"),
    ("Referrer-Policy", "same-origin"),      # nicht no-referrer: dann schickt Firefox „Origin: null“ (CSRF-Schutz lehnt ab)
    ("Cross-Origin-Opener-Policy", "same-origin"),
    ("Cross-Origin-Resource-Policy", "same-origin"),
    ("Permissions-Policy", "camera=(), microphone=(), geolocation=(), payment=(), usb=()"),
)


class Handler(BaseHTTPRequestHandler):
    server_version = "Planty"                      # verrät weder Python- noch Planty-Version
    sys_version = ""

    def log_message(self, *a):
        pass

    def end_headers(self):
        for k, v in SICHERHEITS_KOPF:
            self.send_header(k, v)
        super().end_headers()

    timeout = 60                                   # hängende Verbindungen nicht ewig offen halten

    def setup(self):
        super().setup()
        ip = self.client_address[0]
        if ip.startswith("::ffff:") and "." in ip:        # IPv4 über den IPv6-Anschluss → wie gewohnt 192.168.…
            self.client_address = (ip[7:],) + tuple(self.client_address[1:])

    def system_antwort(self, **kw):
        """Antwort auf ein Formular der System-Seite: ohne Kamera-Präfix (die Seite gilt für alle Kameras)."""
        _aktuell.set(None)
        return self.senden(seite_system(**kw))

    def senden(self, inhalt, typ="text/html; charset=utf-8", code=200, kopf=()):
        if isinstance(inhalt, str):
            inhalt = inhalt.encode()
        self.send_response(code)
        for k, v in kopf:
            self.send_header(k, v)
        self.send_header("Content-Type", typ)
        self.send_header("Content-Length", str(len(inhalt)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(inhalt)

    def zip_senden(self, dateiname, gruppen):
        """Schickt ein ZIP direkt beim Packen (ohne Zwischendatei): braucht kaum Arbeitsspeicher und keinen
        Platz auf der Platte – wichtig auf dem Raspberry Pi. gruppen: [(Ordner im ZIP, [(Pfad, Datei|bytes)])]."""
        ersatz = "".join(c if c.isascii() and c.isprintable() and c not in '"\\' else "_" for c in dateiname)
        self.send_response(200)
        self.send_header("Content-Type", "application/zip")
        self.send_header("Content-Disposition",
                         f"attachment; filename=\"{ersatz}\"; filename*=UTF-8''{urllib.parse.quote(dateiname)}")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.close_connection = True              # Ende der Datei = Verbindung zu (Größe steht vorher nicht fest)
        try:
            with zipfile.ZipFile(self.wfile, "w", allowZip64=True) as z:
                for ordner, teile in gruppen:
                    for pfad, quelle in teile:
                        ziel = f"{ordner}/{pfad}" if ordner else pfad
                        art = zipfile.ZIP_STORED if ziel.lower().endswith(".jpg") else zipfile.ZIP_DEFLATED
                        if isinstance(quelle, bytes):
                            z.writestr(ziel, quelle, compress_type=art)
                        else:
                            try:
                                z.write(quelle, ziel, compress_type=art)
                            except FileNotFoundError:
                                pass                    # inzwischen gelöscht
        except (BrokenPipeError, ConnectionResetError):
            melde(f"Download „{dateiname}“ abgebrochen")

    def umleiten(self, ziel, cookie=None):
        """303 ohne Kamera-Präfix (für Login/Abmelden)."""
        self.send_response(303)
        if cookie is not None:
            self.send_header("Set-Cookie", cookie)
        self.send_header("Location", ziel)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def token(self):
        from http.cookies import CookieError, SimpleCookie
        c = SimpleCookie()
        try:
            c.load(self.headers.get("Cookie") or "")
        except CookieError:
            return ""
        m = c.get(SITZUNG_COOKIE)
        return m.value if m else ""

    def tor(self):
        """Nur mit Anmeldung weiter. True = angemeldet (Konto steht dann in _konto); sonst ist die Antwort schon
        verschickt. Wer nur Zugangsdaten festlegen darf (Einmal-Code, neues Passwort nötig), landet immer dort."""
        _konto.set(None)
        erg = sitzung_pruefen(self.token())
        if erg and not erg[1].get("nur_zugang"):
            _konto.set(erg[0])
            return True
        if self.command == "GET":
            if erg or (not admin_da() and einrichtung_aktiv(self.token())):
                self.umleiten("/zugang-einrichten")
            else:
                self.umleiten("/login?weiter=" + urllib.parse.quote(self.path))
        else:
            self.senden(T("zugang.abgelaufen"), "text/plain; charset=utf-8", 401)
        return False

    def oeffentlich_get(self, u):
        """Login und Ersteinrichtung des Zugangs (ohne Anmeldung erreichbar). True = beantwortet."""
        q = urllib.parse.parse_qs(u.query)
        if u.path.startswith("/marke/") and u.path[7:] in MARKE_DATEIEN:
            daten = (MARKE_ORDNER / u.path[7:]).read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", MARKE_DATEIEN[u.path[7:]])
            self.send_header("Content-Length", str(len(daten)))
            self.send_header("Cache-Control", "public, max-age=86400")
            self.end_headers()
            self.wfile.write(daten)
            return True
        if u.path == "/muster.svg":
            self.send_response(200)
            daten = (BASIS / "muster.svg").read_bytes()
            self.send_header("Content-Type", "image/svg+xml")
            self.send_header("Content-Length", str(len(daten)))
            self.send_header("Cache-Control", "public, max-age=86400")
            self.end_headers()
            self.wfile.write(daten)
            return True
        if u.path == "/hilfe":
            self.senden(json.dumps(hilfe_json(q.get("t", [""])[0]), ensure_ascii=False), "application/json; charset=utf-8")
            return True
        if u.path == "/login":
            erg = sitzung_pruefen(self.token())
            if erg and not erg[1].get("nur_zugang"):
                self.umleiten(sicheres_ziel(q.get("weiter", ["/"])[0]))
            elif erg or (not admin_da() and einrichtung_aktiv(self.token())):
                self.umleiten("/zugang-einrichten")
            else:
                self.senden(seite_login(weiter=sicheres_ziel(q.get("weiter", ["/"])[0])))
            return True
        if u.path == "/zugang-einrichten":
            erg = sitzung_pruefen(self.token())
            if erg and erg[1].get("nur_zugang"):
                self.senden(seite_zugang_einrichten(k=erg[0]))
            elif erg:
                self.umleiten("/")
            elif not admin_da() and einrichtung_aktiv(self.token()):
                self.senden(seite_zugang_einrichten())
            else:
                self.umleiten("/login")
            return True
        return False

    def oeffentlich_post(self, pfad, form):
        wert = lambda k: form.get(k, [""])[0]
        ip = self.client_address[0]
        if pfad == "/login":
            weiter = sicheres_ziel(wert("weiter"))
            with pruef_sperre:
                warte = login_wartezeit(ip)
                if warte:
                    return self.senden(seite_login(T("zugang.gesperrt", s=warte), weiter, wert("benutzer")))
                k = anmelden_pruefen(wert("benutzer"), wert("passwort"))
                if not k and not admin_da() and wert("benutzer").strip().lower() == ERST_BENUTZER:
                    return self.erstanmeldung(ip, wert("benutzer").strip(), wert("passwort"))
                if not k:
                    login_fehlschlag(ip)
                    return self.senden(seite_login(T("zugang.falsch"), weiter, wert("benutzer")))
            login_erfolg(ip, k)
            if not k["name"]:           # Zugang von vor Dezember 2026: Namen ab jetzt verschlüsselt merken
                name = wert("benutzer").strip()
                konto_aendern(k["id"], lambda e: (e.update(name=verschluesseln(name)), e.pop("benutzer_hash", None)))
            if k.get("pw_neu"):
                melde(f"Angemeldet von {ip} – Konto {k['id']} muss ein neues Passwort festlegen")
                return self.umleiten("/zugang-einrichten", cookie_text(sitzung_neu(k, False, ip, nur_zugang=True)))
            merken = "merken" in form and k.get("rolle") == "admin"      # Wächter melden sich jedes Mal an
            melde(f"Angemeldet von {ip} ({rolle_text(k.get('rolle'))})" + (" (angemeldet bleiben)" if merken else ""))
            return self.umleiten(weiter, cookie_text(sitzung_neu(k, merken, ip), merken))
        if pfad == "/einloesen":
            with pruef_sperre:
                warte = login_wartezeit(ip)
                if warte:
                    return self.senden(seite_login(code_meldung=T("zugang.gesperrt", s=warte)))
                code = wert("code").strip()
                k = code_einloesen(code) if 12 <= len(code) <= 40 else None
                if not k:
                    login_fehlschlag(ip)
                    return self.senden(seite_login(code_meldung=T("konten.code_falsch")))
            login_erfolg(ip, k)
            melde(f"Einmal-Code eingelöst von {ip} (Konto {k['id']}, {rolle_text(k.get('rolle'))})")
            return self.umleiten("/zugang-einrichten", cookie_text(sitzung_neu(k, False, ip, nur_zugang=True)))
        if pfad == "/zugang-einrichten":
            erg = sitzung_pruefen(self.token())
            if erg and erg[1].get("nur_zugang"):
                k = erg[0]
                try:
                    name = zugangsdaten_pruefen(wert("benutzer"), wert("passwort"), wert("passwort2"), kid=k["id"])
                    if eingerichtet(k) and passwort_pruefen(wert("passwort"), k["hash"]):
                        raise ValueError(T("konten.pw_gleich_alt"))
                except ValueError as e:
                    return self.senden(seite_zugang_einrichten(str(e), wert("benutzer"), k=k))
                konto_zugang_setzen(k["id"], name, wert("passwort"))
                sitzungen_beenden(k["id"])
                k = next(x for x in lade_konten() if x["id"] == k["id"])
                melde(f"Zugangsdaten festgelegt (Konto {k['id']}, {rolle_text(k.get('rolle'))}, von {ip})")
                return self.umleiten("/", cookie_text(sitzung_neu(k, False, ip)))
            if erg:
                return self.umleiten("/")
            if admin_da() or not einrichtung_aktiv(self.token()):
                return self.umleiten("/login")
            try:
                if wert("profil") not in PROFILE:
                    raise ValueError(T("profil.fehlt"))
                name = zugangsdaten_pruefen(wert("benutzer"), wert("passwort"), wert("passwort2"))
                profil_setzen(wert("profil"))
            except ValueError as e:
                return self.senden(seite_zugang_einrichten(str(e), wert("benutzer"), profil=wert("profil")))
            kid, _ = konto_anlegen("admin", name)
            konto_zugang_setzen(kid, name, wert("passwort"))
            with sitzungs_sperre:
                EINRICHTUNG.update(token="", bis=0.0, ip="")     # admin/admin ist ab jetzt weg
            melde(f"Zugang eingerichtet (von {ip}) – Erstanmeldung admin/admin abgeschaltet")
            benachrichtigen_allgemein(T("zugang.eingerichtet_titel"), T("zugang.eingerichtet_meldung", ip=ip), "zugang")
            k = next(x for x in lade_konten() if x["id"] == kid)
            return self.umleiten("/", cookie_text(sitzung_neu(k, False, ip)))
        return None

    def erstanmeldung(self, ip, benutzer, pw):
        """Anmeldung mit admin/admin, solange kein eigener Zugang existiert."""
        if time.time() > erst_fenster_bis():
            return self.senden(seite_login(T("zugang.erst_abgelaufen", min=ERST_FENSTER_MIN)))
        if not (hmac.compare_digest(benutzer.lower().encode(), ERST_BENUTZER.encode())    # Bytes: Umlaute erlaubt
                and hmac.compare_digest(pw.encode(), ERST_PASSWORT.encode())):
            login_fehlschlag(ip)
            return self.senden(seite_login(T("zugang.falsch"), "/", benutzer))
        if einrichtung_aktiv():
            melde(f"Erstanmeldung von {ip} abgelehnt – Einrichtung läuft schon auf einem anderen Gerät")
            return self.senden(seite_login(T("zugang.erst_belegt", min=EINRICHTUNG_MIN)))
        login_erfolg(ip)
        token = secrets.token_urlsafe(32)
        with sitzungs_sperre:
            EINRICHTUNG.update(token=token_schluessel(token), bis=time.time() + EINRICHTUNG_MIN * 60, ip=ip)
        melde(f"Erstanmeldung mit admin/admin von {ip} – jetzt eigene Zugangsdaten festlegen")
        return self.umleiten("/zugang-einrichten", cookie_text(token))

    def konto_post(self, pfad, form):
        """Eigenes Konto (alle) und Kontenverwaltung (nur Admins) – Seite /konto."""
        ich = _konto.get()
        ip = self.client_address[0]
        wert = lambda k: form.get(k, [""])[0]
        if pfad == "/konto/abmelden_alle":
            weg = sitzungen_beenden(ich["id"], ausser=self.token())
            melde(f"Andere Geräte von Konto {ich['id']} abgemeldet ({weg})")
            return self.senden(seite_konto(zugang=(T("zugang.alle_abgemeldet", n=weg), False)))
        if pfad.startswith("/konto/telegram/"):
            return self.telegram_post(pfad[len("/konto/telegram/"):], form, ich)
        if pfad not in ("/konto/zugang", "/konto/neu", "/konto/aendern"):
            return self.senden(T("http.nicht_gefunden"), "text/plain; charset=utf-8", 404)
        bereich = "zugang" if pfad == "/konto/zugang" else "konten"
        if bereich == "konten" and not ist_admin():
            return self.senden(T("http.keine_rechte"), "text/plain; charset=utf-8", 403)
        try:
            login_bestaetigen(ip, wert("aktuell"))
        except ValueError as e:
            return self.senden(seite_konto(**{bereich: (str(e), True)}))
        if pfad == "/konto/zugang":
            neuer_name, neues_pw, pw2 = wert("benutzer").strip(), wert("passwort"), wert("passwort2")
            try:
                if not (neuer_name or neues_pw or pw2):
                    raise ValueError(T("zugang.nichts_geaendert"))
                if neuer_name:
                    neuer_name = name_pruefen(neuer_name, ich["id"])
                if neues_pw or pw2:
                    if neues_pw != pw2:
                        raise ValueError(T("zugang.fehler_gleich"))
                    fehler = passwort_fehler(neues_pw, neuer_name or ich["name"])
                    if fehler:
                        raise ValueError(T("pw.unsicher") + " " + " · ".join(fehler))
                    if passwort_pruefen(neues_pw, ich["hash"]):
                        raise ValueError(T("konten.pw_gleich_alt"))
            except ValueError as e:
                return self.senden(seite_konto(zugang=(str(e), True)))
            version = konto_zugang_setzen(ich["id"], neuer_name or None, neues_pw or None)
            weg = sitzungen_beenden(ich["id"], ausser=self.token(), version=version)
            _konto.set(next(x for x in lade_konten() if x["id"] == ich["id"]))
            melde(f"Zugang geändert (Konto {ich['id']}: {'Benutzername' if neuer_name else ''}"
                  f"{' und ' if neuer_name and neues_pw else ''}{'Passwort' if neues_pw else ''}) – "
                  f"{weg} andere Sitzung(en) abgemeldet")
            return self.senden(seite_konto(zugang=(T("zugang.geaendert", n=weg), False)))
        if pfad == "/konto/neu":
            try:
                kid, code = konto_anlegen(wert("rolle"), wert("bezeichnung"))
            except ValueError as e:
                return self.senden(seite_konto(konten=(str(e), True)))
            melde(f"Konto angelegt ({rolle_text(wert('rolle'))}, {kid}) – Einmal-Code {CODE_GUELTIG_STD} Std. gültig")
            return self.senden(seite_konto(neu=(wert("bezeichnung").strip(), code)))
        k = next((x for x in lade_konten() if x["id"] == wert("id")), None)
        if not k or k["id"] == ich["id"]:
            return self.senden(seite_konto(konten=(T("konten.unbekannt"), True)))
        aktion = wert("aktion")
        if aktion == "code":
            code = konto_code_neu(k["id"])
            melde(f"Neuer Einmal-Code für Konto {k['id']} ({CODE_GUELTIG_STD} Std. gültig)")
            return self.senden(seite_konto(neu=(konto_name(k), code)))
        if aktion == "rolle":
            rolle = "admin" if k.get("rolle") == "waechter" else "waechter"
            fehler = profil_fehler(lade_profil(), [x for x in lade_konten() if x["id"] != k["id"]], dazu=rolle)
            if fehler:
                return self.senden(seite_konto(konten=(fehler, True)))
            konto_aendern(k["id"], lambda e: e.update(rolle=rolle))
            melde(f"Konto {k['id']} ist jetzt {rolle_text(rolle)}")
            return self.senden(seite_konto(konten=(T("konten.rolle_geaendert", name=konto_name(k),
                                                     rolle=rolle_text(rolle)), False)))
        if aktion == "loeschen":
            konto_aendern(k["id"], None)
            weg = sitzungen_beenden(k["id"])
            melde(f"Konto {k['id']} gelöscht ({weg} Gerät(e) abgemeldet)")
            return self.senden(seite_konto(konten=(T("konten.geloescht", name=konto_name(k)), False)))
        return self.senden(T("http.nicht_gefunden"), "text/plain; charset=utf-8", 404)

    def telegram_post(self, aktion, form, ich):
        """Eigenes Telegram verbinden/prüfen/trennen (alle Konten); für andere Konten und die Auswahl der
        Nachrichten (aktion „einstellen“) nur Admins."""
        wert = lambda k: form.get(k, [""])[0]
        if aktion != "einstellen":
            try:
                if aktion == "link":
                    if not lade_telegram()["bot_name"]:
                        raise ValueError(T("telegram.konto_kein_bot"))
                    telegram_link_neu(ich["id"])
                    return self.senden(seite_konto(telegram=(T("telegram.link_erzeugt"), False)))
                if aktion == "pruefen":
                    telegram_abholen()
                    # nach dem Stand fragen, nicht nach der Rückgabe: der Hintergrund-Thread kann schneller gewesen sein
                    jetzt = next((x for x in lade_konten() if x["id"] == ich["id"]), ich)
                    if konto_telegram(jetzt)["chat"]:
                        return self.senden(seite_konto(telegram=(T("telegram.jetzt_verbunden"), False)))
                    return self.senden(seite_konto(telegram=(T("telegram.noch_nicht"), True)))
                if aktion == "trennen":
                    telegram_konto_aendern(ich["id"], chat=None, chat_name=None)
                    melde(f"Telegram von Konto {ich['id']} getrennt")
                    return self.senden(seite_konto(telegram=(T("telegram.getrennt"), False)))
            except ValueError as e:
                return self.senden(seite_konto(telegram=(str(e), True)))
            return self.senden(T("http.nicht_gefunden"), "text/plain; charset=utf-8", 404)
        if not ist_admin():
            return self.senden(T("http.keine_rechte"), "text/plain; charset=utf-8", 403)
        k = next((x for x in lade_konten() if x["id"] == wert("id")), None)
        if not k:
            return self.senden(seite_konto(konten=(T("konten.unbekannt"), True)))
        unter = wert("aktion")
        if unter == "link":
            if not lade_telegram()["bot_name"]:
                return self.senden(seite_konto(konten=(T("telegram.konto_kein_bot"), True)))
            telegram_link_neu(k["id"])
            melde(f"Telegram-Verbinden-Link für Konto {k['id']} erzeugt ({TELEGRAM_LINK_TAGE} Tage gültig)")
            return self.senden(seite_konto(konten=(T("telegram.link_erzeugt_fuer", name=konto_name(k)), False)))
        if unter == "trennen":
            telegram_konto_aendern(k["id"], chat=None, chat_name=None)
            melde(f"Telegram von Konto {k['id']} getrennt (durch Konto {ich['id']})")
            return self.senden(seite_konto(konten=(T("telegram.getrennt_fuer", name=konto_name(k)), False)))
        arten = [a for a in ALLE_NACHRICHTEN if a in form.get("art", [])]
        kameras = [i for i in KAMERAS if i in form.get("kamera", [])]
        telegram_konto_aendern(k["id"], arten=arten, arten_stand=NACHRICHTEN_STAND, kameras=None if len(kameras) == len(KAMERAS) else kameras)
        melde(f"Telegram-Nachrichten für Konto {k['id']} geändert ({len(arten)} Arten, "
              f"{'alle Kameras' if len(kameras) == len(KAMERAS) else f'{len(kameras)} Kamera(s)'})")
        return self.senden(seite_konto(konten=(T("telegram.gespeichert_fuer", name=konto_name(k)), False)))

    def weiter(self, ziel="/"):
        kam = _aktuell.get()
        if kam and ziel.startswith("/") and not ziel.startswith("/k/"):
            ziel = kam.basis + ziel
        self.send_response(303)
        self.send_header("Location", ziel)
        self.end_headers()

    def foto_pfad(self, q):
        f = urllib.parse.parse_qs(q).get("f", [""])[0]
        pfad = (P().fotos / f).resolve()
        if P().fotos.resolve() not in pfad.parents or not pfad.is_file():
            return None
        return pfad

    def kamera_waehlen(self):
        """/k/<id>/rest → Kamera setzen, Pfad ohne Präfix zurückgeben. Sonst None (False = unbekannt)."""
        u = urllib.parse.urlparse(self.path)
        teile = u.path.split("/", 3)
        if len(teile) >= 3 and teile[1] == "k":
            kam = KAMERAS.get(teile[2])
            if not kam:
                return False
            _aktuell.set(kam)
            return "/" + (teile[3] if len(teile) > 3 else "")
        return None

    def erlaubt(self):
        """Schutz vor fremden Webseiten: Eine Seite im Internet darf Planty nicht über den
        Browser fernsteuern (Formular an 127.0.0.1 schicken) und nicht über einen auf
        127.0.0.1 umgebogenen Namen (DNS-Rebinding) lesen."""
        host = (self.headers.get("Host") or "").rsplit(":", 1)[0].strip("[]").lower()
        rechner = socket.gethostname().lower()
        eigene = {"localhost", rechner} | {rechner + e for e in (".local", ".lan", ".home", ".fritz.box",
                                                                ".speedport.ip", ".localdomain", ".home.arpa")}
        try:
            ipaddress.ip_address(host)
        except ValueError:
            if host not in eigene:
                return False
        if self.command == "POST":
            herkunft = self.headers.get("Origin")
            if herkunft and herkunft != f"{'https' if TLS['an'] else 'http'}://{self.headers.get('Host')}":
                return False                       # auch Schema muss passen (kein http://… an die https-Seite)
            if (self.headers.get("Sec-Fetch-Site") or "").lower() in ("cross-site", "same-site"):
                return False                       # Formular von einer anderen Seite (auch ohne Origin-Kopf)
        return True

    def do_GET(self):
        _client_ip.set(self.client_address[0])
        if not self.erlaubt():
            return self.senden(T("http.verboten"), "text/plain; charset=utf-8", 403)
        u = urllib.parse.urlparse(self.path)
        try:
            if self.oeffentlich_get(u) or not self.tor():
                return
            if u.path == "/konto":
                return self.senden(seite_konto())
            if u.path == "/faq":
                return self.senden(seite_faq())
            if u.path == "/fehlerbericht":
                return self.senden(seite_fehlerbericht()) if ist_admin() else self.umleiten("/")
            if u.path == "/aenderungen":
                if not ist_admin():
                    return self.umleiten("/")
                try:
                    nr = int(urllib.parse.parse_qs(u.query).get("seite", ["1"])[0])
                except ValueError:
                    nr = 1
                return self.senden(seite_aenderungen(nr))
            if u.path == "/suche.json":
                return self.senden(json.dumps(suchindex(), ensure_ascii=False), "application/json; charset=utf-8")
            if u.path == "/system":
                if not ist_admin():
                    return self.umleiten("/")
                return self.senden(seite_system()) if KAMERAS else self.weiter("/einrichten")
            if u.path in ("/update", "/update/status"):
                if not ist_admin():
                    return self.umleiten("/")
                if u.path == "/update/status":
                    return self.senden(update_status(), "application/json; charset=utf-8")
                return self.senden(seite_update())
            pfad = self.kamera_waehlen()
            if pfad is False:
                return self.senden(T("http.kamera_unbekannt"), "text/plain; charset=utf-8", 404)
            if pfad is not None and u.path == P().basis:
                # /k/<id> ohne „/“: relative Adressen (Livebild, Testfoto) zeigten sonst ins Leere
                return self.umleiten(P().basis + "/" + (f"?{u.query}" if u.query else ""))
            if not ist_admin() and not waechter_darf(pfad, u.path):
                return self.weiter("/") if pfad is not None else self.umleiten("/")
            if pfad is None:
                if u.path == "/":
                    return self.senden(seite_alle()) if KAMERAS or not ist_admin() else self.weiter("/einrichten")
                if u.path == "/einrichten":
                    return self.senden(seite_einrichten())
                if u.path == "/usb":
                    return self.senden(seite_usb(kamera_id=urllib.parse.parse_qs(u.query).get("kamera", [""])[0]))
                if u.path == "/usb/geraete":
                    return self.senden(usb_geraete_html())
                if u.path == "/wlan/netze.json":
                    return self.senden(json.dumps(wlan_netze(), ensure_ascii=False), "application/json; charset=utf-8")
                if u.path == "/kamera_verwalten":
                    inhalt = seite_kamera_verwalten(urllib.parse.parse_qs(u.query).get("kamera", [""])[0])
                    if inhalt is None:
                        return self.senden(T("http.kamera_unbekannt"), "text/plain; charset=utf-8", 404)
                    return self.senden(inhalt)
                if u.path.startswith("/logo/"):
                    d = lade_darstellung()
                    if not d["logo_bild"] or u.path != f"/logo/{d['logo_bild']}":
                        return self.senden(T("http.nicht_gefunden"), "text/plain; charset=utf-8", 404)
                    daten = (HINTERGRUND_ORDNER / d["logo_bild"]).read_bytes()
                    self.send_response(200)
                    self.send_header("Content-Type", "image/png" if d["logo_bild"].endswith(".png") else "image/jpeg")
                    self.send_header("Content-Length", str(len(daten)))
                    self.send_header("Cache-Control", "private, max-age=31536000, immutable")
                    self.end_headers()
                    self.wfile.write(daten)
                    return
                if u.path.startswith("/hintergrund/"):
                    d = lade_darstellung()
                    if not d["bild"] or u.path != f"/hintergrund/{d['bild']}":
                        return self.senden(T("http.nicht_gefunden"), "text/plain; charset=utf-8", 404)
                    daten = (HINTERGRUND_ORDNER / d["bild"]).read_bytes()
                    self.send_response(200)       # Name ändert sich mit jedem neuen Bild → darf zwischengespeichert werden
                    self.send_header("Content-Type", "image/png" if d["bild"].endswith(".png") else "image/jpeg")
                    self.send_header("Content-Length", str(len(daten)))
                    self.send_header("Cache-Control", "private, max-age=31536000, immutable")
                    self.end_headers()
                    self.wfile.write(daten)
                    return
                if u.path.startswith("/p/"):        # Adressen von vor Dezember 2026
                    return self.weiter("/")
                return self.senden(T("http.nicht_gefunden"), "text/plain; charset=utf-8", 404)
            frei = lade_config().get("modus") == "frei"
            if frei and pfad in ("/umhaengen", "/einrichten", "/ausrichten", "/tagebuch", "/klima", "/anzeige", "/substrat", "/anzeige.jpg", "/grows", "/foto",
                                 "/overlay", "/grow.zip", "/alle_grows.zip", "/grow.csv", "/daten.csv"):
                return self.weiter("/")
            if pfad == "/":
                return self.senden(seite_start(urllib.parse.parse_qs(u.query).get("tag", [""])[0]))
            if pfad == "/freifoto":
                q = urllib.parse.parse_qs(u.query)
                basis = frei_ordner(lade_config()).resolve()
                datei = (basis / q.get("f", [""])[0]).resolve()
                if (datei.parent.parent != basis or not TAG_ORDNER.fullmatch(datei.parent.name)
                        or not FREI_DATEI.fullmatch(datei.name) or not datei.is_file()):
                    return self.senden(T("http.nicht_gefunden"), "text/plain; charset=utf-8", 404)
                if "klein" in q:
                    puffer = io.BytesIO()
                    with Image.open(datei) as b:
                        b.draft("RGB", (480, 360))
                        b = b.convert("RGB")
                        b.thumbnail((480, 360))
                        b.save(puffer, "JPEG", quality=80)
                    return self.senden(puffer.getvalue(), "image/jpeg")
                return self.senden(datei.read_bytes(), "image/jpeg")
            seiten = {"/einstellungen": seite_einstellungen, "/umhaengen": seite_umhaengen,
                      "/einrichten": seite_einrichten, "/ausrichten": seite_ausrichten}
            if pfad in seiten:
                return self.senden(seiten[pfad]())
            if pfad == "/klima":
                return self.senden(seite_klima())
            if pfad == "/profile":
                q = urllib.parse.parse_qs(u.query, keep_blank_values=True)
                b = q.get("bearbeiten")
                return self.senden(seite_profile(bearbeiten=b[0] if b else None, name=q.get("name", [""])[0]))
            if pfad == "/profile/export":
                p = lade_profile().get(urllib.parse.parse_qs(u.query).get("id", [""])[0])
                if not p:
                    return self.senden(T("http.nicht_gefunden"), "text/plain; charset=utf-8", 404)
                return self.senden(profil_export(p), "application/json; charset=utf-8",
                                   kopf=(("Content-Disposition", f'attachment; filename="planty-profil-{p["id"]}.json"'),))
            if pfad == "/schaerfe":
                return self.senden(seite_schaerfe())
            if pfad == "/schaerfe.jpg":
                try:
                    daten = livebild(lade_config())
                    wert, hell = schaerfe_messen(daten, schaerfe_bereich(punkte_fuer()))
                except Exception as e:
                    return self.senden(T("http.kamera_weg", fehler=e), "text/plain; charset=utf-8", 502)
                return self.senden(daten, "image/jpeg", kopf=[("X-Planty-Schaerfe", str(wert)),
                                                               ("X-Planty-Helligkeit", str(hell))])
            if pfad == "/fokus/status":
                zustand = dict(AUTOFOKUS.get(P().id, {"laeuft": False, "prozent": 0, "meldung": "", "fehler": False}))
                if not zustand["laeuft"] and not zustand["fehler"]:
                    zustand["wert"] = lade_config().get("fokus_wert")
                return self.senden(json.dumps(zustand), "application/json; charset=utf-8")
            if pfad == "/substrat":
                return self.senden(seite_substrat())
            if pfad == "/anzeige":
                if "neu" in urllib.parse.parse_qs(u.query):
                    P().anzeige_bild = None
                return self.senden(seite_anzeige())
            if pfad == "/anzeige.jpg":
                try:
                    daten = anzeige_foto("neu" in urllib.parse.parse_qs(u.query))
                except Exception as e:
                    return self.senden(T("http.kamera_weg", fehler=e), "text/plain; charset=utf-8", 502)
                puffer = io.BytesIO()
                Image.open(io.BytesIO(daten)).convert("RGB").resize(ANALYSE_GROESSE, Image.LANCZOS).save(
                    puffer, "JPEG", quality=85)
                return self.senden(puffer.getvalue(), "image/jpeg")
            if pfad == "/tagebuch":
                q = urllib.parse.parse_qs(u.query)
                return self.senden(seite_tagebuch(q.get("grow", [""])[0],
                                                  q.get("bearbeiten", [""])[0] if ist_admin() else ""))
            if pfad == "/tagebuch.jpg":
                q = urllib.parse.parse_qs(u.query)
                try:
                    ordner = (tagebuch_ordner(q.get("grow", [""])[0]) / "tagebuch").resolve()
                except ValueError:
                    ordner = None
                datei = (ordner / q.get("f", [""])[0]).resolve() if ordner else None
                if not datei or datei.parent != ordner or not datei.is_file():
                    return self.senden(T("http.nicht_gefunden"), "text/plain; charset=utf-8", 404)
                return self.senden(datei.read_bytes(), "image/jpeg")
            if pfad in ("/foto", "/overlay"):
                datei = self.foto_pfad(u.query)
                if not datei:
                    return self.senden(T("http.nicht_gefunden"), "text/plain; charset=utf-8", 404)
                if pfad == "/foto":
                    return self.senden(datei.read_bytes(), "image/jpeg")
                try:
                    punkte = punkte_fuer(datei_zeit(datei.relative_to(P().fotos.resolve()).as_posix()))
                except ValueError:
                    punkte = punkte_fuer()
                return self.senden(overlay(datei, lade_config(), punkte), "image/jpeg")
            if pfad == "/live.jpg":
                try:
                    return self.senden(livebild(lade_config()), "image/jpeg")
                except Exception as e:
                    return self.senden(T("http.kamera_weg", fehler=e), "text/plain; charset=utf-8", 502)
            if pfad == "/vorschau.jpg":
                cfg = lade_config()
                q = urllib.parse.parse_qs(u.query)
                if "test" in q:            # Testfoto mit den Werten aus dem Formular (noch nicht gespeichert)
                    cfg.update(bild_werte_lesen(lambda k: q[k][0] if k in q else None, streng=False,
                                                sensor=kamera_info().get("sensor")))
                try:
                    with P().foto_sperre:
                        daten = foto_machen(cfg, 1)[0][1]
                except Exception as e:
                    return self.senden(T("http.kamera_weg", fehler=e), "text/plain; charset=utf-8", 502)
                puffer = io.BytesIO()
                Image.open(io.BytesIO(daten)).convert("RGB").resize(ANALYSE_GROESSE, Image.LANCZOS).save(
                    puffer, "JPEG", quality=85)
                return self.senden(puffer.getvalue(), "image/jpeg")
            if pfad == "/grow.csv":
                name = urllib.parse.parse_qs(u.query).get("name", [""])[0]
                datei = (P().grows / name / "messungen.csv").resolve()
                if P().grows.resolve() not in datei.parents or not datei.is_file():
                    return self.senden(T("http.nicht_gefunden"), "text/plain; charset=utf-8", 404)
                return self.senden(csv_export(datei.parent), "text/csv; charset=utf-8")
            if pfad == "/grows":
                return self.senden(seite_grows())
            if pfad == "/grow.zip":
                name = urllib.parse.parse_qs(u.query).get("name", [""])[0]
                try:
                    teile = zip_teile(name)
                except ValueError:
                    return self.senden(T("http.nicht_gefunden"), "text/plain; charset=utf-8", 404)
                titel = name or lade_config()["grow_name"] or T("grows.laufend_name")
                return self.zip_senden(f"Planty – {lade_config()['name']} – {titel}.zip", [(ordnername(titel), teile)])
            if pfad == "/alle_grows.zip":
                gruppen = [(ordnername(g["name"]), zip_teile("" if g["laufend"] else g["name"])) for g in grows_liste()]
                return self.zip_senden(f"Planty – {lade_config()['name']} – {T('grows.alle_name')}.zip", gruppen)
            if pfad == "/daten.csv":
                return self.senden(csv_export(P().ordner), "text/csv; charset=utf-8")
            self.senden(T("http.nicht_gefunden"), "text/plain; charset=utf-8", 404)
        except Exception as e:
            self.senden(T("http.fehler", fehler=html.escape(str(e))), code=500)

    def do_POST(self):
        _client_ip.set(self.client_address[0])
        if not self.erlaubt():
            return self.senden(T("http.verboten"), "text/plain; charset=utf-8", 403)
        try:
            self.post()
        except (ConnectionError, ssl.SSLError, TimeoutError):
            self.close_connection = True            # Browser hat die Verbindung abgebrochen – kein Fehler von Planty
        except Exception as e:
            try:
                melde(f"Fehler bei {self.path}: {e}")
                self.senden(T("http.fehler", fehler=e), "text/plain; charset=utf-8", 500)
            except Exception:
                pass

    def post(self):
        roh_pfad = urllib.parse.urlparse(self.path).path
        oeffentlich = roh_pfad in ("/login", "/zugang-einrichten", "/einloesen")
        laenge_text = (self.headers.get("Content-Length") or "0").strip()
        if not laenge_text.isdigit() or "chunked" in (self.headers.get("Transfer-Encoding") or "").lower():
            # negativ/unsinnig hieße „lesen bis die Verbindung zugeht“ – unbegrenzt Speicher, auch ohne Login
            self.close_connection = True
            return self.senden(T("http.ungueltig"), "text/plain; charset=utf-8", 400)
        laenge = int(laenge_text)
        eigenes = (roh_pfad == "/abmelden" or re.fullmatch(r"/k/[^/]+/abmelden", roh_pfad)
                   or roh_pfad.startswith("/konto/"))
        if not oeffentlich and (not self.tor() or not (ist_admin() or eigenes)):   # erst anmelden, dann Daten annehmen
            if 0 < laenge <= 10_000:
                self.rfile.read(laenge)             # kleine Formulare lesen, damit die Ablehnung sauber ankommt
            self.close_connection = True
            if _konto.get():                        # Wächter: darf nur ansehen
                self.senden(T("http.keine_rechte"), "text/plain; charset=utf-8", 403)
            return
        if oeffentlich and laenge > 10_000:
            return self.senden(T("http.zu_gross"), "text/plain; charset=utf-8", 413)
        if laenge > 60_000_000:
            return self.senden(T("http.zu_gross"), "text/plain; charset=utf-8", 413)
        roh = self.rfile.read(laenge)
        typ = self.headers.get("Content-Type", "")
        dateien = []
        if typ.startswith("multipart/form-data"):
            form, dateien = multipart_lesen(typ, roh)
        else:
            form = urllib.parse.parse_qs(roh.decode())
        wert = lambda k: form.get(k, [""])[0].strip()
        if oeffentlich:
            return self.oeffentlich_post(roh_pfad, form)
        if roh_pfad == "/abmelden" or re.fullmatch(r"/k/[^/]+/abmelden", roh_pfad):
            with sitzungs_sperre:
                d = json_lesen(SITZUNGEN, {})
                d.pop(token_schluessel(self.token()), None)
                json_schreiben(SITZUNGEN, d)
            melde("Abgemeldet")
            return self.umleiten("/login", cookie_text(""))
        if roh_pfad.startswith("/konto/"):
            return self.konto_post(roh_pfad, form)
        pfad = self.kamera_waehlen()
        if pfad is False:
            return self.senden(T("http.kamera_unbekannt"), "text/plain; charset=utf-8", 404)
        if pfad is None and roh_pfad in SYSTEM_POSTS and KAMERAS:
            _aktuell.set(next(iter(KAMERAS.values())))      # Einstellungen für alle: irgendeine Kamera als Rahmen
            pfad = roh_pfad
        if pfad is None:
            if self.path == "/sprache":
                try:
                    sprache_setzen(wert("sprache"))
                    melde(f"Sprache: {wert('sprache')}")
                except ValueError:
                    return self.senden(T("http.nicht_gefunden"), "text/plain; charset=utf-8", 404)
                return self.senden("ok", "text/plain")
            if self.path == "/ort":
                try:
                    antwort = {"treffer": ort_suchen(wert("q")[:100]) if wert("q") else []}
                except ValueError as e:
                    antwort = {"fehler": str(e)}
                return self.senden(json.dumps(antwort), "application/json; charset=utf-8")
            if roh_pfad == "/usb/pruefen":
                try:
                    with flash_sperre:
                        if FLASH["laeuft"]:
                            raise ValueError(T("usb.laeuft_schon"))
                    usb_pruefen(wert("port"))
                    return self.weiter("/usb")
                except (ValueError, RuntimeError) as e:
                    return self.senden(seite_usb(str(e), fehler=True))
            if roh_pfad == "/usb/einbinden":
                try:
                    usb_einbinden(form, self.client_address[0])
                    return self.weiter("/usb")
                except ValueError as e:
                    return self.senden(seite_usb(str(e), fehler=True))
            if roh_pfad == "/update/suchen":
                with update_sperre:
                    laeuft = UPDATE["laeuft"]
                if laeuft:
                    return self.senden(seite_update())
                try:
                    update_suchen()
                except ValueError as e:
                    with update_sperre:
                        UPDATE["info"] = None
                    return self.senden(seite_update(str(e), fehler=True))
                return self.senden(seite_update())
            if roh_pfad == "/profil":
                zurueck = urllib.parse.urlparse(self.headers.get("Referer") or "").path
                m = re.fullmatch(r"/k/([^/]+)/einstellungen", zurueck)
                kam = KAMERAS.get(m.group(1)) if m else next(iter(KAMERAS.values()), None)
                try:
                    profil_setzen(wert("profil"))
                    ergebnis = (T("profil.gespeichert", profil=profil_text(wert("profil"))), False)
                    melde(f"Profil: {wert('profil')}")
                except ValueError as e:
                    ergebnis = (str(e), True)
                if not kam or zurueck == "/konto":
                    return self.senden(seite_konto(konten=ergebnis))
                return self.system_antwort(profil=ergebnis)
            if roh_pfad == "/sicherung.zip":
                # enthält Schlüssel und verschlüsselte Passwörter (WLAN, Kameras) – nur mit dem Planty-Passwort
                try:
                    login_bestaetigen(self.client_address[0], wert("login_passwort"))
                except ValueError as e:
                    return self.senden(seite_update(str(e), fehler=True))
                komplett = wert("komplett") == "1"
                melde(f"Sicherung heruntergeladen{' (komplett)' if komplett else ''}")
                return self.zip_senden(sicherung_name(komplett), [("", sicherung_teile(komplett))])
            if roh_pfad == "/update/installieren":
                try:
                    update_starten(form, self.client_address[0])
                except ValueError as e:
                    return self.senden(seite_update(str(e), fehler=True))
                return self.senden(seite_update())
            if roh_pfad == "/werksreset":
                ip = self.client_address[0]
                zurueck = urllib.parse.urlparse(self.headers.get("Referer") or "").path
                m = re.fullmatch(r"/k/([^/]+)/einstellungen", zurueck)
                if m and m.group(1) in KAMERAS:
                    _aktuell.set(KAMERAS[m.group(1)])
                elif KAMERAS:
                    _aktuell.set(next(iter(KAMERAS.values())))
                try:
                    if not am_geraet(ip):
                        raise ValueError(T("reset.nur_am_geraet", port=web_config()["web_port"]))
                    if "verstanden" not in form:
                        raise ValueError(T("reset.verstanden_fehlt"))
                    if login_wartezeit(ip):
                        raise ValueError(T("zugang.gesperrt", s=login_wartezeit(ip)))
                    k = anmelden_pruefen(form.get("benutzer", [""])[0], form.get("passwort", [""])[0])
                    if not k or k["id"] != _konto.get()["id"]:
                        login_fehlschlag(ip)
                        raise ValueError(T("zugang.falsch"))
                except ValueError as e:
                    if not KAMERAS:
                        return self.senden(T("http.verboten") + " " + str(e), "text/plain; charset=utf-8", 403)
                    return self.system_antwort(reset=str(e))
                mit = "tagesfotos" in form
                melde(f"WERKSRESET von {ip} gestartet{' (mit Tagesfotos)' if mit else ''}")

                def ausfuehren():
                    time.sleep(1.5)                 # Antwort erst noch ausliefern
                    for k in KAMERAS.values():      # laufende Fotos abwarten, danach schreibt keine Kamera mehr
                        k.foto_sperre.acquire(timeout=60)
                    werksreset_ausfuehren(mit)
                    # direkt neu starten – ohne melde(), das würde daten/ sofort wieder anlegen
                    neu_ausfuehren()
                threading.Thread(target=ausfuehren, daemon=True, name="werksreset").start()
                self.senden(seite(T("reset.titel"), f'<div class="karte" style="max-width:520px;margin:30px auto">'
                                  f'<h2 style="margin-top:0">🧨 {T("reset.laeuft")}</h2><p>{T("reset.laeuft_text")}</p></div>'
                                  '<script>setTimeout(function(){location.href="/login"},8000)</script>',
                                  hinweise=False, oeffentlich=True), kopf=[("Set-Cookie", cookie_text(""))])
                return
            if roh_pfad == "/wlan":
                zurueck = form.get("zurueck", [""])[0]
                try:
                    ergebnis = (wlan_speichern(form, self.client_address[0]), False)
                except ValueError as e:
                    ergebnis = (str(e), True)
                if zurueck == "/system" or re.fullmatch(r"/k/([^/]+)/einstellungen", zurueck):
                    return self.system_antwort(wlan=ergebnis)
                return self.senden(seite_usb(wlan=ergebnis))
            if roh_pfad == "/verbund":
                try:
                    return self.system_antwort(verbund=(verbund_speichern(form), False))
                except ValueError as e:
                    return self.system_antwort(verbund=(str(e), True))
            if roh_pfad == "/planty_dienst":
                aktion = wert("aktion")
                try:
                    if aktion not in ("beenden", "neustart"):
                        raise ValueError(T("http.nicht_gefunden"))
                    login_bestaetigen(self.client_address[0], wert("login_passwort"))
                except ValueError as e:
                    return self.system_antwort(dienst=str(e))
                if aktion == "beenden":
                    melde(f"Planty wird von {self.client_address[0]} über die Weboberfläche beendet")
                    inhalt = (f'<h2 style="margin-top:0">⏹ {T("dienst.beendet")}</h2><p>{T("dienst.beendet_text")}</p>'
                              f'<p><b>{html.escape(wieder_starten_text())}</b></p>')
                else:
                    melde(f"Planty wird von {self.client_address[0]} über die Weboberfläche neu gestartet")
                    inhalt = (f'<h2 style="margin-top:0">🔁 {T("dienst.startet_neu")}</h2><p>{T("dienst.startet_neu_text")}</p>'
                              '<script>setTimeout(function(){setInterval(function(){fetch("/login",{cache:"no-store"})'
                              '.then(function(r){if(r.ok)location.href="/system#dienst"}).catch(function(){})},2000)},4000)</script>')
                self.senden(seite(T("dienst.titel"), f'<div class="karte" style="max-width:560px;margin:30px auto">{inhalt}</div>',
                                  hinweise=False, oeffentlich=True))
                threading.Thread(target=dienst_ausfuehren, args=(aktion,), daemon=True, name="dienst").start()
                return
            if roh_pfad == "/kamera_zuordnen":
                quelle = wert("quelle")
                try:
                    ziel = kamera_zuordnen(quelle, wert("ziel"), name=wert("name"), ip=self.client_address[0],
                                           passwort=wert("login_passwort"), entfernen=wert("entfernen") == "1")
                except ValueError as e:
                    seite_ = seite_kamera_verwalten(quelle if quelle in KAMERAS else wert("ziel"), str(e), True)
                    return self.senden(seite_ or str(e), code=200 if seite_ else 404)
                kam = KAMERAS[ziel]
                c = mit_kamera(kam, lade_config)
                if c.get("modus", "pflanzen") == "pflanzen" and not c["grow_laeuft"]:
                    return self.weiter(kam.basis + "/einrichten")
                if pause_info_von(kam):
                    return self.weiter(kam.basis + "/umhaengen")
                return self.weiter(kam.basis + "/")
            if roh_pfad == "/kamera_loeschen":
                kid = wert("kamera")
                try:
                    kamera_loeschen(kid, ip=self.client_address[0], passwort=wert("login_passwort"),
                                    grow_verwerfen=wert("grow_verwerfen") == "1")
                except ValueError as e:
                    seite_ = seite_kamera_verwalten(kid, str(e), True)
                    return self.senden(seite_ or str(e), code=200 if seite_ else 404)
                return self.weiter("/system#kameraliste" if KAMERAS else "/einrichten")
            if roh_pfad == "/usb/fertig":
                with flash_sperre:
                    if not FLASH["laeuft"]:
                        FLASH.update(ergebnis=None, fehler="", log=[], schritt="", prozent=0)
                return self.weiter("/usb")
            if self.path == "/einrichten":
                try:
                    kam = kamera_anlegen(form)
                    return self.weiter(kam.basis + "/ausrichten")
                except ValueError as e:
                    return self.senden(seite_einrichten(T("meldung.korrigieren", fehler=e), form))
            return self.senden(T("http.nicht_gefunden"), "text/plain; charset=utf-8", 404)
        cfg = lade_config()
        if cfg.get("modus") == "frei" and pfad not in (
                "/einstellungen", "/modus", "/telegram", "/speicher", "/kamera_vertrauen", "/puffer", "/tracker", "/jetzt",
                "/netzwerk", "/hintergrund", "/logo", "/fokus"):
            return self.senden(T("http.nicht_gefunden"), "text/plain; charset=utf-8", 404)
        if pfad == "/tracker":
            try:
                return self.senden(seite_frei("", tracker_post(form)))
            except ValueError as e:
                return self.senden(seite_frei("", str(e), True))
        if pfad == "/modus":
            try:
                modus_setzen(wert("modus"))
            except ValueError as e:
                return self.senden(seite_einstellungen(str(e)))
            return self.weiter("/" if wert("modus") == "frei" else "/einrichten")
        if pfad == "/tauschen":
            umhaengen_starten(tausch=True)
            return self.umleiten(f"/usb?kamera={urllib.parse.quote(P().id)}")
        if pfad == "/jetzt":
            if cfg.get("modus") == "frei":          # Freecam/Tracker: ein Foto außer der Reihe (Tracker zählt gleich)
                try:
                    frei_foto()
                except Exception as e:
                    melde(f"Fehler beim Foto: {e}")
                return self.weiter("/")
            if cfg["grow_laeuft"] and not pause_info():
                try:
                    eine_runde()
                except Exception as e:
                    melde(f"Fehler beim Foto: {e}")
            return self.weiter("/")
        if pfad == "/werten":
            if wert("zeit"):
                foto_werten(wert("zeit"), wert("werten") == "1")
            return self.weiter("/")
        if pfad == "/tagebuch":
            try:
                grow, eid = tagebuch_speichern(form, dateien)
                return self.weiter(f"/tagebuch?grow={urllib.parse.quote(grow)}#e-{eid}")
            except ValueError as e:
                return self.senden(seite_tagebuch(wert("grow"), wert("id"), T("meldung.korrigieren", fehler=e), form))
        if pfad == "/klima":
            try:
                klima_eintragen(wert("temp"), wert("rlf"), wert("pflanze") or 0, wert("zeit") or None)
            except ValueError as e:
                return self.senden(seite_klima(str(e), True))
            return self.weiter("/klima")
        if pfad == "/fokus":
            meldung, fehler, als_json = fokus_post(form)
            if als_json:
                return self.senden(json.dumps({"ok": not fehler, "meldung": meldung}), "application/json; charset=utf-8",
                                   400 if fehler else 200)
            return self.senden(seite_schaerfe(meldung, fehler))
        if pfad == "/kamera_update":
            try:
                kamera_update_starten(form, _client_ip.get())
            except ValueError as e:
                return self.senden(seite_einstellungen(kfw=(str(e), True)))
            return self.weiter("/einstellungen#firmware")
        if pfad == "/puffer":
            return self.senden(seite_einstellungen(puffer=puffer_post(form)))
        if pfad == "/brand":
            cfg = lade_config()
            cfg["brand_an"] = "brand_an" in form
            speichere_config(cfg)
            P().brand_wecken.set()
            melde(f"Rauch-/Flammenprüfung {'an' if cfg['brand_an'] else 'aus'}")
            return self.system_antwort(meldungen={("brand", P().id): (T("brand.an_ok") if cfg["brand_an"] else T("brand.aus_ok"), False)})
        if pfad == "/warnungen":
            try:
                cfg.update(formular_lesen(form, cfg, ("warnungen",), kamera_id=P().id))
            except ValueError as e:
                return self.system_antwort(meldungen={("warnungen", P().id): (T("meldung.nicht_gespeichert", fehler=e), True)})
            speichere_config(cfg)
            melde("Warnungen gespeichert")
            return self.system_antwort(meldungen={("warnungen", P().id): (T("meldung.gespeichert"), False)})
        if pfad == "/substrat":
            try:
                return self.senden(seite_substrat(substrat_post(form)))
            except ValueError as e:
                return self.senden(seite_substrat(str(e), True))
        if pfad == "/anzeige":
            aktion = wert("aktion") if wert("aktion") in ("testen", "speichern") else "testen"
            try:
                neu, erg = anzeige_speichern(form, aktion)
            except (KameraFehler, ValueError) as e:
                return self.senden(seite_anzeige(str(e), True))     # Formular kann kaputt sein: gespeicherte Werte zeigen
            except Exception as e:
                return self.senden(seite_anzeige(T("http.kamera_weg", fehler=e), True))
            if aktion == "speichern":
                return self.senden(seite_anzeige(T("anzeige.gespeichert"), False, None, erg))
            return self.senden(seite_anzeige("", False, neu, erg))
        if pfad == "/klima/loeschen":
            klima_loeschen(wert("id"))
            return self.weiter("/klima")
        if pfad == "/profile/speichern":
            entwurf = None
            try:
                entwurf = profil_aus_formular(form)
                p = profil_speichern(entwurf)
            except ValueError as e:
                return self.senden(seite_profile(str(e), True, entwurf))
            return self.senden(seite_profile(T("pp.gespeichert", name=p["name"])))
        if pfad == "/profile/import":
            try:
                p = profil_importieren(dateien)
            except ValueError as e:
                return self.senden(seite_profile(str(e), True))
            return self.senden(seite_profile(T("pp.importiert", name=p["name"])))
        if pfad == "/profile/loeschen":
            profil_loeschen(wert("id"))
            return self.weiter("/profile")
        if pfad == "/klima/einstellung":
            try:
                klima_einstellung_speichern(form)
            except ValueError as e:
                return self.senden(seite_klima(str(e), True))
            return self.weiter("/klima")
        if pfad == "/tagebuch/loeschen":
            try:
                tagebuch_loeschen(wert("grow"), wert("id"))
            except ValueError:
                pass
            return self.weiter(f"/tagebuch?grow={urllib.parse.quote(wert('grow'))}")
        if pfad == "/tagebuch/merken":
            try:
                tagebuch_merken(wert("grow"), wert("id"), wert("merken") == "1")
            except ValueError:
                pass
            return self.weiter("/tagebuch")
        if pfad == "/warnung/ok":
            if wert("id").isdigit():
                warnungen_erledigen(None, "gesehen", int(wert("id")))
            return self.weiter("/")
        if pfad == "/umhaengen/start":
            umhaengen_starten()
            return self.weiter("/umhaengen")
        if pfad == "/umhaengen/abbrechen":
            umhaengen_abbrechen()
            return self.weiter("/")
        if pfad == "/einrichten":
            try:
                grow_einrichten(form)
                return self.weiter("/ausrichten")
            except ValueError as e:
                return self.senden(seite_einrichten(T("meldung.korrigieren", fehler=e), form))
        if pfad == "/ausrichten":
            try:
                ausrichten_speichern(form)
                return self.weiter("/")
            except ValueError as e:
                return self.senden(seite_ausrichten(str(e)))
        if pfad == "/fortsetzen":
            try:
                grow_fortsetzen(wert("name"))
                P().jetzt_foto.set()
                return self.senden(seite_grows(T("meldung.fortgesetzt", name=wert("name"))))
            except Exception as e:
                return self.senden(seite_grows(T("meldung.nicht_ausgefuehrt", fehler=e), fehler=True))
        if pfad == "/grow_loeschen":
            try:
                groesse = grow_loeschen(wert("name"))
                return self.senden(seite_grows(T("grows.geloescht", name=wert("name"), groesse=platz_text(groesse))))
            except Exception as e:
                return self.senden(seite_grows(T("meldung.nicht_ausgefuehrt", fehler=e), fehler=True))
        if pfad == "/netzwerk":
            neu = "0.0.0.0" if "wlan" in form else "127.0.0.1"
            if neu == web_config()["web_adresse"]:
                return self.system_antwort(netz=T("netz.unveraendert"))
            with config_sperre:
                roh = lade_gesamt()
                roh["web_adresse"] = neu
                speichere_gesamt(roh)
            melde(f"Zugriff im WLAN {'eingeschaltet' if neu == '0.0.0.0' else 'ausgeschaltet'} (web_adresse {neu})")
            self.senden(seite(T("netz.titel"), f'<div class="karte"><p><b>{T("netz.neustart")}</b></p></div>'
                              f'<script>setTimeout(function(){{location.href="/system#netz"}},5000)</script>'))
            threading.Timer(1.0, neu_starten).start()
            return
        if pfad == "/abschliessen":
            grow_abschliessen(wert("name"))
            return self.weiter("/einrichten")
        if pfad == "/telegram":
            try:
                antwort = (telegram_formular(form), False)
            except ValueError as e:
                antwort = (str(e), True)
            return self.system_antwort(telegram=antwort)
        if pfad == "/kamera_vertrauen":
            cfg["kamera_zertifikat"] = ""
            speichere_config(cfg)
            zustand("zertifikat_fremd", "")
            warnungen_erledigen(lambda w: w["art"] == "zertifikat", "neuem Zertifikat vertraut")
            melde("Kamera-Zertifikat zurückgesetzt – das nächste wird gemerkt")
            P().jetzt_foto.set()
            return self.senden(seite_einstellungen(T("kamera.vertrauen_ok")))
        if pfad == "/hintergrund":
            try:
                antwort = (hintergrund_speichern(form, dateien), False)
            except ValueError as e:
                antwort = (str(e), True)
            return self.system_antwort(hintergrund=antwort)
        if pfad == "/logo":
            try:
                antwort = (logo_speichern(form, dateien), False)
            except ValueError as e:
                antwort = (str(e), True)
            return self.system_antwort(logo=antwort)
        if pfad == "/speicher":
            try:
                antwort = (speicher_formular(form), False)
            except ValueError as e:
                antwort = (str(e), True)
            return self.system_antwort(speicher=antwort)
        if pfad == "/messbilder_loeschen":
            tage = {"0": 0, "1": 1, "7": 7}.get(wert("behalten"))
            if tage is None:
                return self.senden(T("http.nicht_gefunden"), "text/plain; charset=utf-8", 404)
            n, groesse = messbilder_loeschen(tage)
            return self.senden(seite_einstellungen(T("messbilder.geloescht", n=n, groesse=platz_text(groesse))))
        if pfad == "/neuberechnen":
            if P().rechnet.locked():
                return self.senden(seite_einstellungen(T("meldung.neu_messen_laeuft")))
            kontext = contextvars.copy_context()
            threading.Thread(target=kontext.run, args=(neu_berechnen,), daemon=True).start()
            return self.senden(seite_einstellungen(T("meldung.neu_messen_gestartet")))
        if pfad == "/einstellungen":
            try:
                if cfg.get("modus") == "frei":
                    cfg.update(formular_lesen(form, cfg, ("kamera", "belichtung"), kamera_id=P().id))
                    cfg.update(frei_lesen(form, cfg, P().id))
                else:
                    cfg.update(formular_lesen(form, cfg, EINSTELLUNGEN, kamera_id=P().id))
            except ValueError as e:
                return self.senden(seite_einstellungen(T("meldung.nicht_gespeichert", fehler=e), form))
            speichere_config(cfg)
            P().nur_planen = True   # Aufnahmeplan sofort neu berechnen, ohne Foto
            P().jetzt_foto.set()
            melde("Einstellungen gespeichert")
            return self.senden(seite_einstellungen(T("meldung.gespeichert")))
        self.senden(T("http.nicht_gefunden"), "text/plain; charset=utf-8", 404)


def alte_daten_umziehen():
    """Bis Dezember 2026 gab es nur eine Pflanze: Daten lagen direkt in daten/, die
    Einstellungen flach in config.json. Das wird einmalig zu „Pflanze 1“ – nur verschoben."""
    roh = lade_gesamt() if CONFIG.exists() else None
    if roh is None:
        speichere_gesamt({"kameras": []})       # Neuinstallation: Einrichtung im Browser
        return
    if "pflanzen" in roh or "kameras" in roh:
        return
    eintrag = {"id": "pflanze-1", "name": "Pflanze 1"}
    neu = {"pflanzen": [eintrag]}
    for k, v in roh.items():
        (neu if k in STANDARD_GLOBAL else eintrag)[k] = v
    ziel = DATEN / "pflanzen" / "pflanze-1"
    ziel.mkdir(parents=True, exist_ok=True)
    verschoben = []
    for name in ("messungen.csv", "fotos", "status.json", "ausgeschlossen.json", "kamera.json",
                 "kamera_laufzeit.json", "erreichbar.json", "pause.json", "grows", "planty.log"):
        quelle = DATEN / name
        if quelle.exists() and not (ziel / name).exists():
            verschieben(str(quelle), str(ziel / name))
            verschoben.append(name)
    speichere_gesamt(neu)
    if verschoben:
        melde(f"Daten auf mehrere Pflanzen umgestellt: {', '.join(verschoben)} → daten/pflanzen/pflanze-1/")


def auf_kameras_umstellen():
    """Bis 4. Dezember 2026 war jede Kamera eine „Pflanze“ (daten/pflanzen/pflanze-N). Seitdem kann
    eine Kamera 1–4 Pflanzen erfassen: Aus jeder alten „Pflanze“ wird einmalig eine Kamera mit
    einer Pflanze. Es wird nur umbenannt und verschoben, nichts gelöscht."""
    roh = lade_gesamt()
    if "kameras" in roh:
        return
    kameras = []
    for e in roh.pop("pflanzen", []):
        alt_id = e.pop("id")
        nr = alt_id.rsplit("-", 1)[-1]
        kid = f"kamera-{nr}"
        quelle, ziel = DATEN / "pflanzen" / alt_id, KAMERA_ORDNER / kid
        if quelle.is_dir() and not ziel.exists():
            ziel.parent.mkdir(parents=True, exist_ok=True)
            verschieben(str(quelle), str(ziel))
        pflanze = e.get("name") or f"Pflanze {nr}"
        e["name"] = f"Kamera {nr}"
        e["pflanzen"] = [{"name": pflanze}]
        einrichten = False
        pause = ziel / "pause.json"
        if pause.exists() and json.loads(pause.read_text(encoding="utf-8")).get("einrichten"):
            pause.unlink()
            einrichten = True
        mess = ziel / "messungen.csv"
        e["grow_laeuft"] = mess.exists() and not einrichten
        e["einrichtung"] = "ausrichten" if einrichten else ""
        if mess.exists():
            with mess.open(newline="", encoding="utf-8") as f:
                erste = next(csv.DictReader(f), None)
            e["grow_start"] = erste["zeit"] if erste else ""
        kameras.append({"id": kid, **e})
    roh["kameras"] = kameras
    speichere_gesamt(roh)
    try:
        (DATEN / "pflanzen").rmdir()
    except OSError:
        pass
    if kameras:
        melde(f"Umgestellt auf Kameras mit mehreren Pflanzen: {', '.join(k['id'] for k in kameras)} "
              f"(Daten jetzt in daten/kameras/)")


PID_DATEI = DATEN / "planty.pid"


def beenden(cfg):
    """planty.py --beenden: hält ein laufendes Planty an (Windows: Startmenü „Planty beenden“, Deinstallation).
    True, wenn danach keins mehr läuft."""
    if not laeuft_schon(cfg):
        print("Planty läuft nicht.")
        return True
    try:
        pid = int(PID_DATEI.read_text(encoding="utf-8").strip())
    except (OSError, ValueError):
        print("Planty läuft, aber die Prozessnummer ist unbekannt (daten/planty.pid fehlt).")
        return False
    import signal
    try:
        os.kill(pid, signal.SIGTERM)
    except OSError as e:
        print(f"Konnte Planty (PID {pid}) nicht beenden: {e}")
        return False
    for _ in range(50):
        if not laeuft_schon(cfg):
            print("Planty beendet.")
            PID_DATEI.unlink(missing_ok=True)
            return True
        time.sleep(0.2)
    print("Planty antwortet noch – bitte gleich noch einmal versuchen.")
    return False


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
    import webbrowser
    if not laeuft_schon(cfg):
        extra = ({"creationflags": subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP}
                 if os.name == "nt" else {"start_new_session": True})
        subprocess.Popen([sys.executable, str(Path(__file__).resolve())],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         stdin=subprocess.DEVNULL, **extra)
        for _ in range(50):
            time.sleep(0.2)
            if laeuft_schon(cfg):
                break
    adr = "localhost" if cfg["web_adresse"] in ("0.0.0.0", "127.0.0.1") else cfg["web_adresse"]
    art = "https" if (TLS_ORDNER / "zertifikat.pem").exists() else "http"
    webbrowser.open(f"{art}://{adr}:{cfg['web_port']}/")


def main():
    for strom in (sys.stdout, sys.stderr):      # Windows-Konsole: Sonderzeichen nicht zum Absturz werden lassen
        try:
            strom.reconfigure(errors="replace")
        except (AttributeError, ValueError):
            pass
    DATEN.mkdir(exist_ok=True)
    if os.name != "nt":
        try:                     # Fotos, Protokolle, Sitzungen: andere Benutzer des Rechners (z. B. Pi) haben dort nichts zu suchen
            os.chmod(DATEN, 0o700)
        except OSError:
            pass
    if "--sprachen-pruefen" in sys.argv:
        sys.exit(0 if sprachen_pruefen() else 1)
    sprachen_laden()
    cfg = web_config()
    SPRACHE["code"] = cfg["sprache"] if cfg["sprache"] in _pakete else ("de" if "de" in _pakete else "en")
    if "--oeffnen" in sys.argv:
        oeffnen(cfg)
        return
    if "--zugang-zuruecksetzen" in sys.argv:
        zugang_cli()
        return
    if "--werksreset" in sys.argv:
        werksreset_cli()
        return
    if "--beenden" in sys.argv:
        sys.exit(0 if beenden(cfg) else 1)
    if "--neustart" in sys.argv:            # Neustart: der alte Prozess gibt den Port gleich frei
        for _ in range(100):
            if not laeuft_schon(cfg):
                break
            time.sleep(0.2)
    if laeuft_schon(cfg):
        print(f"Planty healthcare läuft schon auf Port {cfg['web_port']}.")
        return
    protokoll_namen_entfernen()
    log_laden(global_log, GLOBAL_LOGDATEI)
    alte_daten_umziehen()
    auf_kameras_umstellen()
    geheimnisse_aufraeumen()
    update_aufraeumen()
    if "--einmal" in sys.argv:
        for e in lade_gesamt()["kameras"]:
            _aktuell.set(Kamera(e["id"]))
            if lade_config()["grow_laeuft"]:
                eine_runde()
        return
    for e in lade_gesamt()["kameras"]:
        kamera_starten(e["id"])
    threading.Thread(target=speicher_waechter, daemon=True, name="speicher").start()
    threading.Thread(target=telegram_waechter, daemon=True, name="telegram").start()
    srv = PlantyServer((cfg["web_adresse"], cfg["web_port"]), Handler)
    PID_DATEI.write_text(str(os.getpid()), encoding="utf-8")
    tls_starten(srv)
    melde(f"Weboberfläche: {'https' if TLS['an'] else 'http'}://{cfg['web_adresse']}:{cfg['web_port']} – "
          f"{len(KAMERAS)} Kamera(s): {', '.join(KAMERAS) or 'noch keine – Einrichtung im Browser'}")
    srv.serve_forever()


if __name__ == "__main__":
    main()
