# Baustein von FloraSpec: Grundlagen: Importe, Datenorte, Standard-Einstellungen, Kamera-Objekt, Protokoll.
# Kein eigenständiges Modul: floraspec.py lädt alle Bausteine der Reihe nach in einen gemeinsamen
# Namensraum (wie früher die eine große Datei). Reihenfolge und Übersicht: bausteine/README.md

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
import platform
import shutil
import statistics
import struct
import sys
import tempfile
import threading
import time
import unicodedata
import uuid
import contextvars
import copy
import functools
import re
import secrets
import select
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

from PIL import Image, ImageChops, ImageOps, ImageStat

# Bilder über 60 Megapixel nirgends entpacken (Kamera, Tagebuch, Logo, Hintergrund): Eine manipulierte Kamera oder
# Datei mit riesigen Maßen bei winziger Dateigröße („Dekompressionsbombe“) würde sonst Gigabytes Speicher belegen.
Image.MAX_IMAGE_PIXELS = 60_000_000
warnings.simplefilter("error", Image.DecompressionBombWarning)

BASIS = Path(__file__).resolve().parent

# Skripte und <style>-Blöcke laufen nur mit einem Einmal-Code (Content-Security-Policy, webserver.py): Jede Seite bekommt
# einen neuen, Handler.senden() setzt ihn an die Stelle dieser Marke. Die Marke selbst ist geheim (je Programmstart neu) und
# verlässt FloraSpec nie – eingeschleustes <script> oder onclick="…" hat also keinen gültigen Code und läuft nicht.
# Deshalb: eigene Skripte immer mit SKRIPT statt <script> beginnen, Stile mit STIL, Klicks mit bei_ereignis().
NONCE_MARKE = "fs-nonce-" + secrets.token_hex(16)
SKRIPT = f'<script nonce="{NONCE_MARKE}">'
STIL = f'<style nonce="{NONCE_MARKE}">'


def bei_ereignis(art, name, *werte):
    """Ersatz für onclick="…": bei_ereignis("click", "hilfe", "kamera") → Attribute für ein Element. Ruft die Funktion auf,
    die ein Skript der Seite mit aktion({hilfe:function(el,thema){…}}) angemeldet hat. art: click, change, input, submit."""
    if art not in ("click", "change", "input", "submit"):
        raise ValueError(f"unbekanntes Ereignis {art!r}")
    daten = f' data-a="{html.escape(json.dumps(werte))}"' if werte else ""
    return f'data-{art}="{html.escape(name)}"{daten}'


def _installiert():
    """installiert.json legt der Windows-Installer neben floraspec.py (Sprache aus dem Installer). Dann liegen
    die Daten nicht beim Programm (Programmordner ist evtl. schreibgeschützt und wird bei Updates ersetzt)."""
    try:
        return json.loads((BASIS / "installiert.json").read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return None


INSTALLIERT = _installiert()


def alt_oder_neu(neu, alt):
    """Übergang vom alten Namen (Planty healthcare): Gibt es den alten Ordner schon und den neuen noch nicht
    (oder nur leer), bleibt es beim alten – nichts wird verschoben, keine Daten gehen verloren."""
    neu, alt = Path(neu), Path(alt)
    try:
        if alt.is_dir() and (not neu.exists() or (neu.is_dir() and not any(neu.iterdir()))):
            return alt
    except OSError:
        pass
    return neu


def _datenort():
    """Wo config.json und daten/ liegen: FLORASPEC_DATEN (falls gesetzt), bei einer installierten Version der
    Benutzer-Datenordner (Windows: %LOCALAPPDATA%\\FloraSpec), sonst wie bisher der Programmordner.
    Installationen von vor der Umbenennung behalten ihren Ordner (%LOCALAPPDATA%\\Planty healthcare usw.)."""
    if os.environ.get("FLORASPEC_DATEN"):
        return Path(os.environ["FLORASPEC_DATEN"]).expanduser()
    if INSTALLIERT is None:
        return BASIS
    if os.name == "nt":
        lokal = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
        return alt_oder_neu(lokal / "FloraSpec", lokal / "Planty healthcare")  # ALT_PLANTY
    xdg = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    return alt_oder_neu(xdg / "floraspec", xdg / "planty-healthcare")  # ALT_PLANTY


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
    "kamera_url": "https://floraspec-cam1.local",
    "kamera_passwort": "",          # Kamera-Passwort (FloraSpecCam-Firmware ab floraspec-2, von firmware/kamera.py)
    "kamera_zertifikat": "",        # SHA-256 des Kamera-Zertifikats, beim ersten Kontakt gemerkt
    "belichtung": "auto",           # "auto" (Kamera regelt selbst) oder "manuell" (feste Werte, gleichmäßigere Fotos)
    "helligkeit_korrektur": 0,      # Automatik: -5 (dunkler) … +5 (heller)
    "belichtung_regeln": 1,         # Automatik: FloraSpec stellt die Korrektur nach der Helligkeit der Blätter (bausteine/belichtung.py)
    "belichtungszeit": 300,         # manuell: 0–1536 (Belichtungszeit der Kamera)
    "verstaerkung": 0,              # manuell: 0–64 (Verstärkung, macht heller, aber körniger)
    "pflanzen": [{"name": "Pflanze 1", "art": ""}], # 1–16 Pflanzen im Bild dieser Kamera (je Grow)
    "grow_laeuft": False,           # False = kein Grow eingerichtet → keine Fotos
    "einrichtung": "",              # "ausrichten" = Einrichtung fast fertig, Pflanzen noch markieren
    "grow_name": "",
    "grow_start": "",
    "grow_beginn": "",              # Startdatum laut Einrichtungs-Assistent (nur für „Tag n“), "" = Start der Messung
    "intervall_minuten": 30,
    "foto_aufloesung": 15,          # 15 = UXGA 1600x1200 (esp32-camera framesize)
    "archiv_ordner": None,          # None = <Bilder-Ordner>/FloraSpec/<Name>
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
    "stillstand_prozent": 0.5,      # Stillstand: 4 Tage im Schnitt weniger Zuwachs pro Tag als so viel % (0 = keine Warnung)
    "benachrichtigen": True,        # Warnungen auch als Desktop-Benachrichtigung
    "modus": "pflanzen",            # "pflanzen" (Grow, Wachstum messen) oder "frei" (Freecam: Livebild + Fotos nach Plan)
    "frei_intervall": 60,           # Freecam: alle so viele Minuten ein Foto (0 = keine automatischen Fotos)
    "frei_tage": 0,                 # Freecam: Fotos nach so vielen Tagen löschen (0 = nie)
    "profil": "",                   # Pflanzenprofil (id, siehe lade_profile); "" = automatisch über die Pflanzenart
    "phase": "",                    # Phase im Profil, bei Cannabis "wachstum", "fruehe_bluete", "bluete", "endbluete"
    "klima_vergleich": True,        # Klimawerte mit den Richtwerten der Phase vergleichen
    "klima_warnen": True,           # Kälte-/Hitzewarnung nach den Grenzen des Pflanzenprofils
    "blatt_abweichung": 2.0,        # VPD: Blatt so viel °C kühler als die Luft
    "boden_trocken_mv": 0,          # Bodensensor an der Kamera: eingemessener Wert „trocken“ in mV (0 = nicht eingemessen)
    "boden_nass_mv": 0,             # … „nass“
    "boden_warnen": False,          # Warnung, wenn die Erde laut Bodensensor trocken wird
    "boden_warn_prozent": 25,       # … unter so viel %
    "klima_sensor_name": "",        # Name des Temperatur-/Luftfeuchte-Sensors an der Kamera (Display, Klima-Seite)
    "klima_sensor_pflanze": 0,      # seine Werte gelten für: 0 = ganzer Grow, sonst Pflanze Nr.
    "boden_sensor_name": "",        # Name des Bodensensors an der Kamera
    "boden_sensor_pflanze": 0,      # er steckt bei: 0 = keine Angabe, sonst Pflanze Nr.
    "sensor_ref": [],               # Abgleich Temperatur/Luftfeuchte des Sensors an der Kamera: [{zeit, roh:[t,h], ref:[t,h]}]
    "sensor_haupt": {},             # ab floraspec-17: Hauptsensor je Art {"klima": id, "boden": id} (siehe sensoren.py)
    "sensoren_extra": {},           # … Einstellungen der weiteren Sensoren {id: {name, ref, trocken, nass}}
    "fokus_modus": "aus",           # Kameras mit Fokusmotor (OV5640 AF): "aus", "auto" (täglich scharfstellen), "manuell"
    "fokus_motor": "",              # OV5640 gibt es mit und ohne Motor, die Firmware kann es nicht erkennen: "nein" = keiner da
    "fokus_wert": 400,              # Linsenposition 0–1023 (wird vor jedem Foto gesetzt, außer bei „aus“)
    "puffer_an": True,              # Kamera (ab floraspec-7) fotografiert selbst weiter, wenn FloraSpec nicht erreichbar ist
    "puffer_behalten": False,       # abgeholte Fotos auf der SD-Karte der Kamera lassen (sonst dort löschen)
    "kamera_immer": False,          # Kamera fotografiert immer selbst auf die SD-Karte, FloraSpec holt nur ab
    "bewegung_pruefen": True,       # jedes Foto mit der Referenz vergleichen: Kamera verrutscht → automatisch neu einmessen
    "halterung_wackelt": False,     # kleine Bewegungen still ausgleichen (Markierungen je Foto mitschieben), keine Warnung
    "bezugsmarke": False,           # Karte mit 3 Punkten im Bild: Maßstab und Lage je Foto (bausteine/marke.py)
    "tracker": False,               # Freecam als Trackercam: Fotos nach Tracker-Plan (Gelbtafel, Hygrometer, Erde)
    "tracker_fotos_tag": 10,        # so viele Fotos am Tag (bei Befall alle 30 Min.)
    # Einstellungen von Kern-Modulen (Tracker, Anzeige, Substrat …) trägt das Modul selbst in STANDARD ein
}
FREI_INTERVALLE = (0, 1, 2, 5, 10, 15, 30, 60, 120, 180, 240, 360, 480, 720, 1440)
FREI_DATEI = re.compile(r"\d{2}-\d{2}-\d{2}(?: \(\d+\))?\.jpg")     # von der Freecam gemachte Fotos
TAG_ORDNER = re.compile(r"\d{4}-\d{2}-\d{2}")
MAX_PFLANZEN = 16                       # mehr lassen sich auf einem Foto kaum noch getrennt erkennen
STANDORTE = ("innen", "gewaechshaus", "aussen")
LICHTARTEN = ("kunstlicht", "tageslicht", "beides")
HERKUNFT = ("", "samen", "steckling")   # je Pflanze: "" = keine Angabe
ART_STANDARD = ""                       # Pflanzenart, wenn nichts eingetragen ist (früher "Cannabis", siehe lade_gesamt)
CANNABIS_NAMEN = ("cannabis", "hanf", "hemp", "marihuana", "marijuana")   # dann: Photo oder Auto wählbar
CANNABIS_TYPEN = ("", "photo", "auto")
KEIMUNG_MAX_TAGE = 365                  # Saatdatum höchstens so lange zurück
LICHT_MIN_STUNDEN = 6               # Lichtplan von 6/18 bis 24/0 (Dauerlicht)
ABSCHNITTE = ("kamera", "pflanzen", "licht", "fotos", "belichtung", "aufbewahrung", "warnungen", "erkennung")
EINSTELLUNGEN = tuple(a for a in ABSCHNITTE if a != "warnungen")   # Einstellungsseite je Kamera (Warnungen: /system)
LICHT_KONTROLLE = 10                # Minuten nach dem Einschalten: erstes Foto des Tages
# Einstellungen für das ganze Programm
# Alle Bildeinstellungen der früheren Kamera-Webseite (OV3660), die FloraSpec vor jedem Foto setzt:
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
# Abweichende Startwerte je Sensor (sonst die aus BILD). OV5640: mit Sättigung −2 (Standard aus dem OV3660-Beispiel)
# ist das Bild so blass, dass helle Blattstellen nicht mehr als grün gelten – mit +2 wird die Blattfläche lückenlos
# erkannt (getestet 12/2026 mit OV5640 ohne AF im Zelt).
SENSOR_STANDARD = {"OV5640": {"bild_saettigung": 2}}


def bild_standard(k, sensor):
    """Startwert einer Bildeinstellung für diesen Sensor."""
    return SENSOR_STANDARD.get((sensor or "").upper(), {}).get(k, STANDARD[k])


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
          + [f"pflanze{i}_prozent" for i in range(1, MAX_PFLANZEN + 1)] + ["verbunden", "marke", "versatz"])



def log_umziehen(ordner):
    """Protokoll heißt seit der Umbenennung floraspec.log – ein altes planty.log wird einmal umbenannt."""
    neu, alt = Path(ordner) / "floraspec.log", Path(ordner) / "planty.log"  # ALT_PLANTY
    try:
        if alt.is_file() and not neu.exists():
            alt.rename(neu)
    except OSError:
        pass
    return neu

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
        self.logdatei = log_umziehen(self.ordner)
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
        self.wecker_module = {}                         # name → Event für die Fäden der Module (kamera_faden_anmelden)
        self.basis = f"/k/{pid}"                      # Adresse in der Weboberfläche
        self.sperre = threading.Lock()
        self.rechnet = threading.Lock()               # „Alle Fotos neu messen“ läuft
        self.rechnet_stand = None                     # (erledigt, gesamt) während des Neu-Messens
        self.foto_sperre = threading.Lock()           # nie zwei Aufnahmen gleichzeitig
        self.jetzt_foto = threading.Event()
        self.nur_planen = False                       # geweckt, nur um den Aufnahmeplan neu zu berechnen
        self.log = deque(maxlen=200)
        self.ordner.mkdir(parents=True, exist_ok=True)
        self.fotos.mkdir(exist_ok=True)

    def wecker(self, name):
        """Event, mit dem ein Modul seinen Faden dieser Kamera aufweckt (z. B. nach dem Einschalten)."""
        return self.wecker_module.setdefault(name, threading.Event())

    def alle_wecken(self):
        for ev in (self.jetzt_foto, self.puffer_wecken, *list(self.wecker_module.values())):
            ev.set()

    def starten(self):
        pid = self.id
        mit_kamera(self, log_laden, self.log, self.logdatei)
        for f in KAMERA_FAEDEN:                     # Fäden der Module je Kamera (einhaengen.kamera_faden_anmelden)
            threading.Thread(target=f["fn"], args=(self,), daemon=True, name=f"{pid}-{f['name']}").start()


class KameraListe(dict):
    """id → Kamera. Gehört die laufende Anfrage zu einem Konto, dessen Rolle auf einzelne Workspaces beschränkt ist,
    gibt es die übrigen Kameras für sie nicht – so gilt die Grenze überall, ohne dass jede Seite daran denken muss.
    Hintergrund-Fäden und der Chef sehen alle."""
    def _sichtbar(self, kid):
        grenze = kamera_grenze()
        return grenze is None or kid in grenze

    def _ids(self):
        grenze = kamera_grenze()
        return [k for k in dict.keys(self) if grenze is None or k in grenze]

    def __getitem__(self, k):
        if not self._sichtbar(k):
            raise KeyError(k)
        return dict.__getitem__(self, k)

    def get(self, k, standard=None):
        return dict.get(self, k, standard) if dict.__contains__(self, k) and self._sichtbar(k) else standard

    def __contains__(self, k):
        return dict.__contains__(self, k) and self._sichtbar(k)

    def __iter__(self):
        return iter(self._ids())

    def keys(self):
        return self._ids()

    def values(self):
        return [dict.__getitem__(self, k) for k in self._ids()]

    def items(self):
        return [(k, dict.__getitem__(self, k)) for k in self._ids()]

    def __len__(self):
        return len(self._ids())

    def __bool__(self):
        return bool(self._ids())


KAMERAS = KameraListe()                        # id → Kamera
_aktuell = contextvars.ContextVar("kamera", default=None)
_client_ip = contextvars.ContextVar("client_ip", default="")    # IP der laufenden Anfrage (für „nur am Gerät“)
class _KeineUmleitung(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None                         # → HTTPError mit dem 3xx-Code


def url_ohne_umleitung(anfrage, timeout, **tls):
    """Wie urllib.request.urlopen, folgt aber keiner Weiterleitung: Bei Adressen, die jemand einträgt (ntfy, Kamera),
    könnte ein fremder Server FloraSpec sonst auf Geräte im Heimnetz lenken."""
    teile = [_KeineUmleitung()] + ([urllib.request.HTTPSHandler(**tls)] if tls else [])
    return urllib.request.build_opener(*teile).open(anfrage, timeout=timeout)


config_sperre = threading.Lock()
global_log = deque(maxlen=200)
GLOBAL_LOGDATEI = log_umziehen(DATEN)


def P():
    """Die Kamera, um die es gerade geht (je Aufnahme-Thread bzw. Webanfrage gesetzt)."""
    kam = _aktuell.get()
    if kam is None:
        raise RuntimeError("keine Kamera gewählt")
    return kam


def melde(text):
    """Schreibt eine Zeile ins dauerhafte Protokoll der Kamera (sonst ins allgemeine)."""
    text = str(text).replace("\r", " ").replace("\n", " ⏎ ")          # eine Meldung = eine Zeile (keine gefälschten Zeilen)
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


REPO_URL = "https://github.com/artetremo-cell/floraspec"
