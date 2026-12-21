# FloraSpec – https://github.com/artetremo-cell/floraspec (PolyForm Noncommercial 1.0.0)
"""Allgemeine Bild-Werkzeuge: Analysegröße, Raster, zusammenhängende Flächen, Pflanzen-Markierungen, Farben.

Die Blatterkennung selbst (Grün/Gelb, Blattfläche, Overlay) ist seit 1.13 das Modul „blatt“ (Katalog).

Teil von floraspec_kern: reine Auswertung ohne Webserver, Dateien oder FloraSpec-Zustand –
läuft genauso in FloraSpec (PC/Pi) und später in der Android-App."""
import math
import io
from statistics import median
from PIL import Image, ImageChops, ImageDraw, ImageFilter


# je Pflanze (Overlay / Diagramm) – kein Grün (Pflanzen), Orange (gelbe Blätter) oder Gelb (Messbereich);
# ab der 9. Pflanze wiederholen sich die Farben, die Nummer unterscheidet sie
FARBEN = [(255, 0, 255), (0, 190, 255), (255, 60, 60), (60, 100, 255),
          (150, 70, 255), (255, 110, 180), (255, 255, 255), (120, 20, 80)]
FARBEN_CSS = ["#d61fd6", "#0aa2dc", "#e04040", "#4064ff", "#9646ff", "#ff5fae", "#8c97a3", "#8a2a64"]


def pflanzen_farbe(i, css=True):
    """Farbe der Pflanze Nr. i (ab 1)."""
    liste = FARBEN_CSS if css else FARBEN
    return liste[(i - 1) % len(liste)]
GROB = (200, 150)                   # Raster für zusammenhängende Flächen
SUCHRADIUS = 25                     # so weit (Rasterpunkte) darf eine Markierung neben der Pflanze liegen
ANALYSE_GROESSE = (800, 600)
BRUECKE = 3                         # Lücken bis ~1 Rasterpunkt (4 px) gelten als zusammenhängend – größere nicht:
                                    # sonst hängt grünes Klebeband, ein Gießschlauch oder Folienrauschen an der Pflanze
def pixel(bild):
    """Alle Pixel eines Bildes (Pillow ≥ 12: get_flattened_data, getdata fällt in Pillow 14 weg)."""
    return bild.get_flattened_data() if hasattr(bild, "get_flattened_data") else bild.getdata()


def komponenten(maske):
    """Zusammenhängende grüne Flächen auf einem groben Raster (Blätter einer Pflanze werden
    leicht verbunden). Gibt (Label je Rasterpunkt, {Label: Größe}) zurück.
    Vorher fallen Krümel unter 3 px weg (Öffnen): Grünstich-Rauschen in Folie, Zeltwand und Schatten würde sonst
    über das grobe Raster mal an der Pflanze hängen und mal nicht – die Fläche spränge von Foto zu Foto."""
    kw, kh = GROB
    maske = maske.filter(ImageFilter.MinFilter(3)).filter(ImageFilter.MaxFilter(3))
    klein = maske.resize((kw, kh), Image.BOX).point(lambda v: 255 if v > 20 else 0)
    klein = klein.filter(ImageFilter.MaxFilter(BRUECKE))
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
