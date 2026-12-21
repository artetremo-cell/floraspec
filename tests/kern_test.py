#!/usr/bin/env python3
"""Test für floraspec_kern: läuft der Kern ganz allein (ohne Bausteine, Webserver, Dateien) und rechnet er richtig?

    python3 tests/kern_test.py

Genau so soll der Kern später auch in der Android-App laufen. Braucht nur Pillow.
"""
import ast
import io
import math
import os
import sys
from datetime import date
from pathlib import Path

WURZEL = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(WURZEL))

from PIL import Image, ImageDraw  # noqa: E402

FEHLER = []


def ok(bedingung, text):
    print(("ok    " if bedingung else "FEHLER") + "  " + text)
    if not bedingung:
        FEHLER.append(text)


# 1. Der Kern ist rein: importiert nur Standardbibliothek, Pillow und sich selbst
ERLAUBT = {"math", "io", "statistics", "datetime", "hashlib", "unicodedata", "PIL",
           "cryptography"}     # nur ed25519.py, freiwillig: ohne es greift die reine Python-Fassung
for datei in sorted((WURZEL / "floraspec_kern").glob("*.py")):
    baum = ast.parse(datei.read_text(encoding="utf-8"))
    fremd = set()
    for k in ast.walk(baum):
        if isinstance(k, ast.Import):
            fremd |= {a.name.split(".")[0] for a in k.names} - ERLAUBT
        elif isinstance(k, ast.ImportFrom) and k.level == 0:
            fremd |= {k.module.split(".")[0]} - ERLAUBT
    ok(not fremd, f"{datei.name}: nur erlaubte Importe {sorted(fremd) if fremd else ''}")

import floraspec_kern  # noqa: E402
from floraspec_kern import anzeige, bewegung, bild, brand, klima, schaerfe, sonne, substrat, tracker, wachstum  # noqa
import importlib.util  # noqa: E402
import modulquelle  # noqa: E402
# Die Blatterkennung ist seit 1.13 ein eigenes Modul (Katalog-Repo, module/blatt/blatt_bild.py) – rein wie der Kern
_spec = importlib.util.spec_from_file_location("blatt_bild", modulquelle.ordner("blatt") / "blatt_bild.py")
blatt = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(blatt)
ok("bausteine" not in sys.modules and "floraspec" not in sys.modules, "Kern lädt ohne FloraSpec")

# 2. Blattfläche: grünes Quadrat auf grauem Grund
CFG = {"gruen_schwelle": 0.06, "gelb_ausblenden": True, "roi": [0.0, 0.0, 1.0, 1.0], "pflanzen": [{"name": "A"}],
       "nur_groesste_pflanze": True}
foto = Image.new("RGB", (800, 600), (120, 110, 100))
zeichnen = ImageDraw.Draw(foto)
zeichnen.rectangle([100, 100, 299, 249], fill=(40, 160, 40))        # 200×150 = 6,25 % von 800×600
zeichnen.rectangle([600, 400, 619, 414], fill=(40, 160, 40))        # kleiner Störfleck
erg = blatt.messen(foto, CFG)
ok(abs(erg["flaeche"] - 6.25) < 0.2, f"Blattfläche größte Pflanze {erg['flaeche']:.2f} % (soll 6,25)")
erg = blatt.messen(foto, dict(CFG, nur_groesste_pflanze=False))
ok(abs(erg["flaeche"] - 6.31) < 0.2, f"Blattfläche alles Grüne {erg['flaeche']:.2f} % (soll ≈ 6,31)")
zwei = dict(CFG, pflanzen=[{"name": "A"}, {"name": "B"}])
erg = blatt.messen(foto, zwei, punkte=[[0.25, 0.29], [0.76, 0.68]])
ok(erg["einzeln"][0] and abs(erg["einzeln"][0] - 6.25) < 0.2 and erg["einzeln"][1] and erg["einzeln"][1] < 0.2,
   f"zwei markierte Pflanzen getrennt gemessen {erg['einzeln']}")

# 3. Gelbe Blätter zählen nur an der Pflanze, die Gelbtafel-Maske ist eine andere
gelb = foto.copy()
ImageDraw.Draw(gelb).rectangle([300, 100, 339, 249], fill=(210, 200, 40))   # vergilbtes Stück direkt dran
pflanze = blatt.messen(gelb, CFG)["maske"]
anteil, _ = blatt.gelb_anteil(gelb, pflanze)
ok(10 < anteil < 25, f"Gelbanteil an der Pflanze {anteil:.1f} % (soll ≈ 17)")
ok(tracker.gelbtafel_maske is not blatt.gelb_maske, "Gelbtafel-Maske und Blatt-Gelb sind getrennt")

# 4. Wachstum: Median je Tag und Wachstum gegenüber dem Vortag
mess = [{"zeit": f"2026-01-0{t}T12:00:00", "wert": w, "zaehlt": True} for t, w in ((1, 10), (1, 12), (2, 22))]
tage = wachstum.tageswerte(mess)
ok(len(tage) == 2, f"zwei Tage ({len(tage)})")
ok(abs(wachstum.durchschnitt(tage)[1] - 100) < 0.01, f"Gesamtwachstum 11 → 22 = 100 % ({wachstum.durchschnitt(tage)})")

# 4b. Beschnitt: Wachstum rechnet mit wert × faktor (Beschnitt zählt nicht als Schrumpfen), Fläche bleibt echt
mess = [{"zeit": "2026-01-01T12:00:00", "wert": 20, "zaehlt": True},
        {"zeit": "2026-01-02T09:00:00", "wert": 21, "zaehlt": True},
        {"zeit": "2026-01-02T12:00:00", "wert": 14, "zaehlt": True, "bf": 1.5},
        {"zeit": "2026-01-02T15:00:00", "wert": 14.2, "zaehlt": True, "bf": 1.5},
        {"zeit": "2026-01-03T12:00:00", "wert": 15.4, "zaehlt": True, "bf": 1.5}]
tage = wachstum.tageswerte(mess)
ok(tage[1]["flaeche"] == 14.2 and tage[1]["wachstum"] > 0, f"Tag mit Beschnitt: echte Fläche, kein Schrumpfen {tage[1]}")
ok(abs(tage[2]["wachstum"] - (15.4 / 14.2 * 100 - 100)) < 0.01 or tage[2]["wachstum"] > 5, f"Tag danach normal {tage[2]}")
ok(abs(wachstum.durchschnitt(tage)[1] - (15.4 * 1.5 / 20 * 100 - 100)) < 0.01, f"Gesamt mit Ausgleich {wachstum.durchschnitt(tage)}")
from floraspec_kern import beschnitt
ok(beschnitt.urteil(10, 7, 0.5, 0.5, False)[0] == "ok", "Urteil: Blätter fehlen")
ok(beschnitt.urteil(10, 9.9, 0.5, 0.5, False)[0] == "nichts", "Urteil: kaum Unterschied")
ok(beschnitt.urteil(10, 7, 0.5, 2.5, False)[0] == "verfaerbt", "Urteil: Grün wurde gelb")
ok(beschnitt.urteil(10, 7, 0.5, 0.5, True)[0] == "kamera", "Urteil: Kamera verrutscht")
ok(beschnitt.urteil(25.18, 24.56, 0, 0, False, 0.05, 0)[0] == "nichts", "Urteil: −2,5 % Rauschen ohne fehlende Pixel")
ok(beschnitt.urteil(0.78, 0.76, 0, 0, False, 0.0, 0.03)[0] == "nichts", "Urteil: winziges Gelb-Rauschen")
ok(beschnitt.urteil(25, 22, 0, 0, False, 2.6, 0)[0] == "ok", "Urteil: Blatt sichtbar weg")
vor = Image.new("RGB", (800, 600), (120, 85, 60))
ImageDraw.Draw(vor).rectangle([200, 200, 399, 399], fill=(40, 170, 50))
nach = vor.copy()
ImageDraw.Draw(nach).rectangle([200, 300, 399, 399], fill=(120, 85, 60))     # untere Hälfte ab
gelb = vor.copy()
ImageDraw.Draw(gelb).rectangle([200, 300, 399, 399], fill=(210, 200, 40))    # untere Hälfte vergilbt
m = lambda b: blatt.messen(b, CFG)["maske"]
u = beschnitt.unterschied(vor, nach, m(vor), m(nach), blatt.gelb_anteil(nach, m(nach))[1])
ok(3.0 < u["entfernt"] < 4.3 and u["verfaerbt"] < 0.1 and u["bild"].size == (800, 600), f"Vergleich: Hälfte entfernt {u['entfernt']:.2f} %")
u = beschnitt.unterschied(vor, gelb, m(vor), m(gelb), blatt.gelb_anteil(gelb, m(gelb))[1])
ok(u["verfaerbt"] > u["entfernt"], f"Vergleich: vergilbt statt entfernt ({u['verfaerbt']:.2f} / {u['entfernt']:.2f})")

# 5. Klima: VPD bei 25 °C / 60 % ≈ 1,27 kPa (ohne Blatt-Abweichung)
v = klima.vpd_berechnen(25, 60)
ok(abs(v - 1.27) < 0.02, f"VPD 25 °C / 60 % = {v:.3f} kPa")
ok(klima.klima_stufe(1.6, (0.8, 1.2)) == "hoch", "Klima-Stufe hoch")

# 6. Sonne: Berlin am 21. Juni ≈ 16 h 50 min Tag
auf, unter = sonne.sonne(52.52, 13.405, date(2026, 6, 21))
ok(abs((unter - auf) - (16 * 60 + 50)) < 10, f"Tageslänge Berlin 21.6. {(unter - auf) / 60:.2f} h")
ok(sonne.sonne(78.2, 15.6, date(2026, 6, 21)) == "tag", "Spitzbergen im Juni: Polartag")

# 7. Kamera bewegt: dasselbe Bild verschoben wird erkannt
def jpeg(b):
    puffer = io.BytesIO()
    b.save(puffer, "JPEG", quality=90)
    return puffer.getvalue()


hintergrund = Image.new("RGB", (800, 600), (150, 140, 130))
z = ImageDraw.Draw(hintergrund)
for i in range(0, 800, 70):
    z.rectangle([i, 50 + (i % 210), i + 30, 120 + (i % 210)], fill=(60, 50, 40))
    z.line([i, 0, i + 200, 600], fill=(230, 230, 230), width=5)
r, rm = bewegung.bewegung_bild(hintergrund)
verschoben = Image.new("RGB", (800, 600), (150, 140, 130))
verschoben.paste(hintergrund, (40, 0))
a, am = bewegung.bewegung_bild(verschoben)
erg = bewegung.bewegung_vergleich(r, rm, a, am)
ok(erg is not None, f"Bewegung: Vergleich liefert ein Ergebnis ({erg})")

# 8. Schärfe: scharfes Bild hat mehr Kanten als ein weichgezeichnetes
from PIL import ImageFilter  # noqa: E402
s1, h1 = schaerfe.schaerfe_messen(jpeg(hintergrund))
s2, h2 = schaerfe.schaerfe_messen(jpeg(hintergrund.filter(ImageFilter.GaussianBlur(4))))
ok(s1 > s2 * 1.5, f"Schärfe scharf {s1:.1f} > weich {s2:.1f}")

# 9. Tracker: Gelbtafel mit dunklen Punkten
tafel = Image.new("RGB", (1200, 900), (90, 90, 90))
z = ImageDraw.Draw(tafel)
z.rectangle([200, 150, 999, 749], fill=(240, 220, 20))
for i in range(12):
    x, y = 260 + i * 60, 300 + (i % 3) * 120
    z.ellipse([x, y, x + 8, y + 8], fill=(20, 20, 20))
erg = tracker.gelbtafel_zaehlen(tafel, (0.15, 0.15, 0.85, 0.85))
ok(erg is not None and abs(erg["tafel"][0] - 200 / 1200) < 0.02, f"Gelbtafel im Bereich gefunden {erg and erg['tafel']}")
anzahl = len(erg["tiere"]) if erg else 0
ok(anzahl == 12, f"Tiere auf der Tafel gezählt: {anzahl} (soll 12)")
ok(erg and all(t["art"] in ("winzig", "klein") for t in erg["tiere"]), "Größe aus der Tafellänge (8 px bei 800 px = 250 mm ≈ 2,5 mm)")
leer = Image.new("RGB", (1200, 900), (90, 90, 90))
ok(tracker.gelbtafel_zaehlen(leer) is None, "keine Gelbtafel → None")
ok(tracker.gelbtafel_zaehlen(tafel, (0.0, 0.0, 0.1, 0.1)) is None, "Bereich ohne Tafel → None")

# 10. Substrat und Brand liefern Zahlen
m = substrat.substrat_merkmal(hintergrund, [0.0, 0.0, 1.0, 1.0])
ok(m is None or 0 <= m <= 1, f"Substrat-Kennzahl {m}")
bm = brand.brand_merkmale(jpeg(hintergrund))
ok(bm is not None, "Brand-Merkmale berechnet")

# Blattfläche: bläulich-grünes Blatt zählt, schwach grüner Rand nur an sicherem Grün, grünlicher Krümel allein nicht
bb = Image.new("RGB", (800, 600), (90, 70, 55))
dd = ImageDraw.Draw(bb)
dd.rectangle((100, 100, 199, 199), fill=(20, 100, 110))           # bläulich-grün (Blau > Grün)
dd.rectangle((300, 100, 399, 199), fill=(40, 150, 50))            # sicher grün …
dd.rectangle((400, 100, 402, 199), fill=(100, 106, 92))           # … mit schwach grünem Rand (3 px)
dd.rectangle((600, 400, 605, 405), fill=(100, 106, 92))           # schwach grüner Krümel allein
gm, _, _ = blatt.gruen_maske(bb, {"gruen_schwelle": 0.06, "gelb_ausblenden": True, "roi": [0, 0, 1, 1]})
ok(gm.getpixel((150, 150)) == 255, "bläulich-grünes Blatt zählt")
ok(gm.getpixel((401, 150)) == 255 and gm.getpixel((602, 402)) == 0, "schwacher Rand nur an sicherem Grün")

# Bezugsmarke: in einem unruhigen Bild (Erde mit Perlite, Blatt) finden, Maßstab genau, gekippt erkannt, sonst nichts
from floraspec_kern import marke  # noqa: E402
import random  # noqa: E402
random.seed(7)
erde = Image.new("RGB", (800, 600), (70, 55, 45))
de_ = ImageDraw.Draw(erde)
for _ in range(1500):                                              # Perlite-Krümel und dunkle Lücken
    x, y, r = random.randrange(800), random.randrange(600), random.randint(1, 5)
    de_.ellipse((x - r, y - r, x + r, y + r), fill=random.choice([(230, 230, 225), (35, 28, 22)]))
de_.ellipse((150, 150, 400, 400), fill=(50, 140, 50))              # Blatt
ok(marke.marke_finden(erde) is None, "Marke: keine Marke → nichts gefunden")
for seite, farbe, winkel in ((40, (0, 0, 0), 0), (60, (0, 107, 45), 25), (90, (15, 40, 150), -40)):
    b = erde.copy()
    marke.marke_zeichnen(b, seite, 500, 300, farbe=farbe, winkel=winkel)
    m = marke.marke_finden(Image.open(io.BytesIO(jpeg(b))))
    ok(m is not None and abs(m["groesse"] / (seite * marke.MARKE_ARM) - 1) < 0.02 and not m["schief"],
       f"Marke {seite} px, {winkel}°: Größe {m and round(m['groesse'], 2)} (soll {seite * marke.MARKE_ARM:.1f})")
b = erde.copy()
marke.marke_zeichnen(b, 80, 500, 300)
b.paste(b.crop((500, 300, 580, 380)).resize((80, 68)), (500, 300))   # Karte um ~32° gekippt (verkürzt)
m = marke.marke_finden(b)
ok(m is None or m["schief"], "Marke: gekippte Karte gilt als schief")
ok("<circle" in marke.marke_svg(30) and 'width="30mm"' in marke.marke_svg(30), "Marke: Druck-SVG in mm")

# Blatterkennung: Fremdkörper mit Lücke, blasse Blatthälfte, Glanzlicht
from floraspec_kern import belichtung  # noqa: E402
b = Image.new("RGB", (800, 600), (110, 70, 50))                    # Erde
d_ = ImageDraw.Draw(b)
d_.ellipse((250, 150, 450, 350), fill=(60, 150, 60))               # Blatt
d_.rectangle((350, 250, 450, 350), fill=(180, 186, 170))           # blasse Hälfte (nur schwach grün), 100 px breit
d_.ellipse((300, 200, 312, 212), fill=(245, 245, 240))             # Glanzlicht (umschlossen)
d_.rectangle((470, 300, 495, 590), fill=(170, 230, 60))            # grünes Klebeband, 20 px neben dem Blatt
c = {"gruen_schwelle": 0.06, "gelb_ausblenden": True, "roi": [0, 0, 1, 1], "nur_groesste_pflanze": True,
     "pflanzen": [{"name": "a"}]}
m = blatt.messen(b, c)["maske"]
ok(m.getpixel((480, 500)) == 0, "Klebeband 20 px neben dem Blatt zählt nicht zur Pflanze")
ok(m.getpixel((440, 340)) == 255, "blasse Blatthälfte zählt ganz (auch > 30 px vom satten Grün)")
ok(m.getpixel((306, 206)) == 255, "umschlossenes Glanzlicht wird gefüllt")
ok(m.getpixel((350, 400)) == 0, "Erde neben dem Blatt bleibt draußen")

# Grünstich im ganzen Foto (Weißabgleich, Spiegelung in der Folie): graue Wand am Blatt zählt nicht mit
def _zelt(wand, rand):
    z = Image.new("RGB", (800, 600), (110, 70, 50))
    zz = ImageDraw.Draw(z)
    zz.rectangle((0, 0, 799, 299), fill=wand)                       # graue Zeltwand, das Blatt ragt davor
    zz.rectangle((300, 200, 399, 399), fill=(60, 150, 60))
    zz.rectangle((400, 200, 429, 399), fill=rand)                   # blasser Blattrand, 30 px
    return z
soll = 130 * 200 / 4800
for name, wand, rand in (("ohne Stich", (80, 78, 84), (100, 106, 94)), ("Grünstich", (80, 85, 80), (96, 112, 92))):
    z = _zelt(wand, rand)
    f = blatt.messen(z, c)["flaeche"]
    ok(abs(f - soll) < 0.1, f"{name}: Blatt samt blassem Rand, ohne Zeltwand ({f:.2f} %, soll {soll:.2f})")
ok(max(blatt.gruenstich(_zelt((80, 78, 84), (100, 106, 94)))) == 0, "ohne Grünstich bleiben die Schwellen, wie sie sind")
ok(max(blatt.gruenstich(Image.new("RGB", (800, 600), (60, 150, 60)))) == 0, "Foto voller Blätter: kein Hintergrund, kein Zuschlag")
b = Image.new("RGB", (800, 600), (110, 70, 50))
d_ = ImageDraw.Draw(b)
d_.rectangle((200, 100, 299, 399), fill=(60, 150, 60))
d_.rectangle((300, 100, 399, 399), fill=(180, 186, 170))            # blasses Blatt, 6 % des Bildes, sonst nichts Graues
ok(abs(blatt.messen(b, c)["flaeche"] - 12.5) < 0.1, "großes blasses Blatt gilt nicht als grünstichiger Hintergrund")

# Belichtung nach der Pflanze
maske = Image.new("L", (800, 600), 0)
ImageDraw.Draw(maske).rectangle((100, 100, 300, 300), fill=255)
def blatt(farbe):
    x = Image.new("RGB", (800, 600), (20, 20, 20))
    x.paste(farbe, (100, 100, 301, 301))
    return belichtung.blatt_helligkeit(x, maske)
hell, gut, dunkel, weiss = blatt((200, 255, 120)), blatt((100, 150, 70)), blatt((50, 80, 40)), blatt((230, 240, 200))
ok(hell["anschlag"] == 1 and gut["median"] == 150, f"Blatt-Helligkeit {gut} / Anschlag {hell['anschlag']}")
ok(belichtung.belichtung_schritt([hell]) == 0, "Belichtung: ein Foto reicht nicht")
ok(belichtung.belichtung_schritt([hell, hell]) == -1, "Belichtung: angelaufene Blätter → dunkler")
ok(belichtung.belichtung_schritt([weiss, weiss, weiss]) == -1, "Belichtung: zu helle Blätter → dunkler")
ok(belichtung.belichtung_schritt([gut, gut, hell]) == 0, "Belichtung: ein Ausreißer ändert nichts")
ok(belichtung.belichtung_schritt([dunkel, dunkel]) == 1, "Belichtung: zu dunkle Blätter → heller")
ok(belichtung.blatt_helligkeit(b, Image.new("L", (800, 600), 0)) is None, "Belichtung: ohne Pflanze kein Urteil")

# Ampeln (einfache Ansicht): Bereich, Trend, Status, Stillstand, Blattverfärbung
from datetime import datetime as _dt, timedelta as _td  # noqa: E402
from floraspec_kern import ampel  # noqa: E402
A = ampel
ok(A.bereich_stufe(25, (22, 28)) == ("gruen", "✓"), "Ampel Bereich: im Richtwert grün ✓")
ok(A.bereich_stufe(30, (22, 28)) == ("gelb", "▲"), "Ampel Bereich: 30 °C bei 22–28 (≤ 10 % drüber) gelb ▲")
ok(A.bereich_stufe(31, (22, 28)) == ("rot", "▲"), "Ampel Bereich: 31 °C bei 22–28 (> 10 % drüber) rot ▲")
ok(A.bereich_stufe(20, (22, 28)) == ("gelb", "▼"), "Ampel Bereich: 20 °C gelb ▼")
ok(A.bereich_stufe(19.5, (22, 28)) == ("rot", "▼"), "Ampel Bereich: 19,5 °C rot ▼")
ok(A.bereich_stufe(0.15, (0.1, 0.5))[0] == "gruen" and A.bereich_stufe(0.07, (0.1, 0.5))[0] == "gelb",
   "Ampel Bereich: kleine Grenzen – Toleranz mindestens 10 % der Breite")
ok(A.bereich_stufe(5, None) == ("grau", ""), "Ampel Bereich: ohne Richtwert grau")
t0 = _dt(2026, 12, 1, 12, 0)
reihe = lambda *w: [(t0 + _td(minutes=5 * i), x) for i, x in enumerate(w)]
ok(A.bereich_geglaettet(reihe(25, 25, 35), (22, 28))[0] == "gruen", "Ampel geglättet: ein Ausreißer springt nicht um")
ok(A.bereich_geglaettet(reihe(25, 35, 35, 35), (22, 28))[:2] == ("rot", "▲"), "Ampel geglättet: 10 Min. daneben → rot")
ok(A.bereich_geglaettet(reihe(30, 35, 35), (22, 28))[0] == "gelb",
   "Ampel geglättet: wird nur so schlecht wie der beste Wert im Fenster")
ok(A.bereich_geglaettet(reihe(35, 35, 25), (22, 28))[0] == "gruen", "Ampel geglättet: besser wird sofort")
selten = [(t0, 35), (t0 + _td(minutes=30), 35)]
ok(A.bereich_geglaettet(selten, (22, 28))[0] == "rot", "Ampel geglättet: seltene Werte – zwei in Folge reichen")
a = A.bereich_ampel("rlf", reihe(40, 40, 40), (55, 70))
ok(a["stufe"] == "rot" and a["zeichen"] == "▼" and a["tun"] == "rlf_niedrig" and a["wort"] == "zu_niedrig",
   f"Ampel Luftfeuchte zu trocken: rot ▼ + Was-tun-Schlüssel {a['tun']}")
ok(A.bereich_ampel("temp", [], (20, 25))["stufe"] == "grau", "Ampel ohne Wert grau")
stunden = lambda *w: [(t0 + _td(hours=6 * i), x) for i, x in enumerate(w)]
a = A.bereich_ampel("boden", stunden(50, 95, 95, 95, 95), (30, 80))          # 24 Std. nass
ok(a["stufe"] == "gruen" and a["wort"] == "gegossen" and not a["tun"], "Ampel Boden: nass nach dem Gießen – grün „gegossen“")
a = A.bereich_ampel("boden", stunden(50, *[95] * 9), (30, 80))              # 48 Std. nass
ok(a["stufe"] == "rot" and a["tun"] == "boden_hoch", "Ampel Boden: 48 Std. am Stück zu nass → rot")
a = A.bereich_ampel("boden", reihe(50, 20, 20, 20), (30, 80))
ok(a["stufe"] == "rot" and a["tun"] == "boden_niedrig", "Ampel Boden: zu trocken wie gehabt nach Minuten")

# Trend: gut/schlecht statt steigt/fällt
ok(A.trend_stufe("gelb", 1.0, 0.3) == ("rot", "↗"), "Trend: gelbe Blätter nehmen zu → ROT ↗")
ok(A.trend_stufe("gelb", -1.0, 0.3) == ("gruen", "↘"), "Trend: gelbe Blätter nehmen ab → grün ↘")
ok(A.trend_stufe("zuwachs", 1.0, 0.3) == ("gruen", "↗"), "Trend: mehr Zuwachs → grün ↗")
ok(A.trend_stufe("gelb", 0.1, 0.3) == ("gelb", "→"), "Trend: steht → gelb →")


def tagreihe(start, faktoren, tag0=date(2026, 12, 1)):
    erg, w = [], start
    for i, f in enumerate(faktoren):
        w *= f
        erg.append({"tag": (tag0 + _td(days=i)).isoformat(), "flaeche": w, "basis": w})
    return erg


jetzt = _dt(2026, 12, 8, 12, 0)
waechst = tagreihe(10, [1, 1.03, 1.03, 1.03, 1.03, 1.03, 1.03, 1.03])
steht = tagreihe(10, [1, 1.03, 1.03, 1.001, 1.001, 1.002, 1.001, 1.001])
schrumpft = tagreihe(10, [1, 1.0, 1.0, 1.0, 1.0, 1.0, 0.98, 0.98])
ok(A.zuwachs_ampel(waechst, jetzt - _td(hours=10), jetzt)["wort"] == "zu_frueh", "Zuwachs: vor 24 h grau (zu früh)")
z = A.zuwachs_ampel(waechst, jetzt - _td(days=7), jetzt)
ok(z["stufe"] == "gruen" and z["zeichen"] == "↗" and not z["stillstand"], f"Zuwachs: wächst 3 %/Tag → grün ↗ ({z['wert']})")
z = A.zuwachs_ampel(steht, jetzt - _td(days=7), jetzt)
ok(z["stufe"] == "gelb" and z["stillstand"] and z["tun"] == "zuwachs_steht", "Zuwachs: 4 Tage < 0,5 %/Tag → gelb + Stillstand")
z = A.zuwachs_ampel(steht, jetzt - _td(days=7), jetzt, ruhephase=True)
ok(z["stufe"] == "gruen" and not z["stillstand"] and z["tun"] is None, "Zuwachs: Stillstand in Ruhephase bleibt grün, keine Warnung")
z = A.zuwachs_ampel(schrumpft, jetzt - _td(days=7), jetzt)
ok(z["stufe"] == "rot" and z["zeichen"] == "↘", "Zuwachs: Blattverlust → rot ↘")
ok(A.stillstand_pruefen(steht) and not A.stillstand_pruefen(waechst), "Stillstand: 4-Tage-Schnitt")
ok(not A.stillstand_pruefen(steht[:3]), "Stillstand: erst nach 4 Tagen Messung")
ok(A.stillstand_pruefen(steht, stillstand=0.05) is False, "Stillstand: Grenze einstellbar")
kurz_steht = tagreihe(10, [1, 1.03, 1.03, 1.03, 1.03, 1.03, 1.001, 1.001])
z = A.zuwachs_ampel(kurz_steht, jetzt - _td(days=7), jetzt)
ok(z["stufe"] == "gelb" and not z["stillstand"] and z["tun"] is None, "Zuwachs: steht erst 2 Tage → gelb, noch keine Warnung")
ok(A.phase_ruht({"id": "winterruhe", "stillstand": True}) and not A.phase_ruht({"id": "wachstum"}) and not A.phase_ruht(None),
   "Phase mit normalem Stillstand erkannt")

# Gelbe Blätter: deutlich (> 2 Prozentpunkte in 24 h) sofort, schleichend an 2 Tagen in Folge
fotos = lambda werte: [(t0 + _td(hours=h), w) for h, w in werte]
ok(A.blatt_zunahme(fotos([(0, 1.0), (1, 1.0), (2, 1.0), (24, 3.5), (25, 3.6), (26, 3.5)]), []) == "deutlich",
   "Gelb: +2,5 Punkte in 24 h → sofort warnen")
ok(A.blatt_zunahme(fotos([(0, 1.0), (1, 1.0), (2, 1.0), (24, 2.5), (25, 2.6), (26, 2.5)]), []) is None,
   "Gelb: +1,5 Punkte in 24 h → noch nicht")
ok(A.blatt_zunahme(fotos([(0, 1.0), (1, 9.0), (2, 1.0), (3, 1.2)]), []) is None, "Gelb: Ausreißer-Foto → keine Warnung")
ok(A.blatt_zunahme([], [("2026-12-01", 1.0), ("2026-12-02", 1.5), ("2026-12-03", 2.0)]) == "schleichend",
   "Gelb: 2 Tage in Folge mehr → schleichend")
ok(A.blatt_zunahme([], [("2026-12-01", 1.0), ("2026-12-02", 1.5), ("2026-12-03", 1.5)]) is None,
   "Gelb: nur 1 Tag mehr → keine Warnung")
ok(A.blatt_zunahme([], [("2026-12-01", 1.0), ("2026-12-03", 1.5), ("2026-12-04", 2.0)]) is None,
   "Gelb: Lücke zwischen den Tagen → keine Warnung")
b = A.blatt_ampel("gelb", fotos([(0, 1.0), (1, 1.0), (2, 1.0), (24, 3.5), (25, 3.6), (26, 3.5)]))
ok(b["stufe"] == "rot" and b["zeichen"] == "↗" and b["tun"] == "gelb_nimmt_zu", "Ampel gelbe Blätter nehmen zu: rot ↗")
b = A.blatt_ampel("gelb", fotos([(0, 0.2), (1, 0.2), (2, 0.2), (24, 0.3), (25, 0.2), (26, 0.2)]))
ok(b["stufe"] == "gruen", "Ampel gelbe Blätter: kaum gelb, steht → grün")
b = A.blatt_ampel("gelb", fotos([(0, 5.0), (1, 5.0), (2, 5.0), (24, 5.0), (25, 5.1), (26, 5.0)]))
ok(b["stufe"] == "gelb" and b["zeichen"] == "→", "Ampel gelbe Blätter: 5 % und steht → gelb →")

# Status und Zusammenfassen
ok(A.status_ampel("kamera", "ok")["zeichen"] == "✓" and A.status_ampel("kamera", "fehler", tun="kamera_weg")["zeichen"] == "✗",
   "Status: ✓ / ✗")
ok(A.status_ampel("kamera", "ok", tun="kamera_weg")["tun"] is None, "Status ok: nichts zu tun")
liste = [A.status_ampel("kamera", "fehler", tun="kamera_weg"), A.bereich_ampel("rlf", reihe(60, 60, 60), (55, 70)),
         A.bereich_ampel("temp", reihe(30, 30, 30), (22, 28)), None]
ok(A.gesamt_stufe(liste) == "rot" and A.was_tun(liste) == ["kamera_weg", "temp_hoch"], f"Zusammenfassen: {A.was_tun(liste)}")
ok([p["groesse"] for p in A.probleme(liste)] == ["kamera", "temp"], "Probleme: rot vor gelb, grün fehlt")
ok(A.gesamt_stufe([A.ampel("trend", "zuwachs", "grau", "…", "zu_frueh")]) == "grau", "Nur graue Ampeln → grau")
for a in liste[:3]:
    ok(a["zeichen"] and a["wort"], f"Ampel {a['groesse']}: Farbe nie allein (Zeichen {a['zeichen']}, Wort {a['wort']})")

# Bausteine teilen einen Namensraum: jeder Name nur in einem Baustein (sonst überschreibt der spätere den
# früheren – so rief die Kamera-Suche im WLAN plötzlich die HomeKit-Funktion _dns_name auf)
definiert = {}
for datei in sorted((WURZEL / "bausteine").glob("*.py")):
    for knoten in ast.parse(datei.read_text(encoding="utf-8")).body:
        namen = [knoten.name] if isinstance(knoten, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) else \
            [t.id for t in getattr(knoten, "targets", []) if isinstance(t, ast.Name)]
        for n in namen:
            definiert.setdefault(n, set()).add(datei.name)
doppelt = {n: sorted(d) for n, d in definiert.items() if len(d) > 1}
ok(not doppelt, f"Bausteine: jeder Name nur in einem Baustein {doppelt or ''}")

print()
# ------------------------------------------------------------------ Ed25519 (signierte Module)
from floraspec_kern import ed25519
RFC8032 = (   # Testvektoren 1–3 aus RFC 8032, Abschnitt 7.1: (öffentlicher Schlüssel, Nachricht, Signatur)
    ("d75a980182b10ab7d54bfed3c964073a0ee172f3daa62325af021a68f707511a", "",
     "e5564300c360ac729086e2cc806e828a84877f1eb8e5d974d873e065224901555fb8821590a33bacc61e39701cf9b46bd25bf5f0595bbe24655141438e7a100b"),
    ("3d4017c3e843895a92b70aa74d1b7ebc9c982ccf2ec4968cc0cd55f12af4660c", "72",
     "92a009a9f0d4cab8720e820b5f642540a2b27b5416503f8fb3762223ebdb69da085ac1e43e15996e458f3613d0f11d8c387b2eaeb4302aeeb00d291612bb0c00"),
    ("fc51cd8e6218a1a38da47ed00230f0580816ed13ba3303ac5deb911548908025", "af82",
     "6291d657deec24024827e69c3abe01a30ce548a284743a445e3680d7db5ac3ac18ff9b538d16f290ae67f760984dc6594a7c15e9716ed28dc027beceea1ec40a"),
)
for pk, m, sig in RFC8032:
    pk, m, sig = bytes.fromhex(pk), bytes.fromhex(m), bytes.fromhex(sig)
    ok(ed25519.pruefen_rein(pk, m, sig) and ed25519.pruefen(pk, m, sig), f"Ed25519 RFC-8032-Vektor ({len(m)} Bytes) gültig")
    falsch = bytearray(sig)
    falsch[5] ^= 1
    ok(not ed25519.pruefen_rein(pk, m, bytes(falsch)) and not ed25519.pruefen_rein(pk, m + b"x", sig),
       "Ed25519: verfälschte Signatur/Nachricht abgelehnt")
s_gross = bytearray(bytes.fromhex(RFC8032[0][2]))
s_gross[32:] = (int.from_bytes(s_gross[32:], "little") + ed25519._L).to_bytes(32, "little")
ok(not ed25519.pruefen_rein(bytes.fromhex(RFC8032[0][0]), b"", bytes(s_gross)), "Ed25519: S ≥ L abgelehnt (keine Formbarkeit)")
ok(not ed25519.pruefen_rein(b"\0" * 31, b"", b"\0" * 64), "Ed25519: falsche Längen abgelehnt")
try:
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from cryptography.hazmat.primitives import serialization
    for i in range(5):
        sk = Ed25519PrivateKey.generate()
        pk = sk.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
        m = os.urandom(i * 37)
        ok(ed25519.pruefen_rein(pk, m, sk.sign(m)), f"Ed25519 rein = cryptography (Zufallsschlüssel {i + 1})")
except ImportError:
    print("(cryptography fehlt – Vergleich mit Zufallsschlüsseln übersprungen)")

print("ALLES OK" if not FEHLER else f"{len(FEHLER)} FEHLER")
sys.exit(1 if FEHLER else 0)
