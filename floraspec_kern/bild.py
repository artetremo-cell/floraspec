# FloraSpec – https://github.com/artetremo-cell/floraspec (PolyForm Noncommercial 1.0.0)
"""Blattfläche: grüne und gelbe Pixel, zusammenhängende Flächen, Pflanzen-Markierungen, Overlay-Bild.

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
RAND_SCHWELLE = 0.02                # schwach grün (Blattrand, Halbschatten) …
RAND_SCHRITTE = 400                 # … zählt, solange es an sicherem Grün hängt (Obergrenze nur gegen Endlosschleifen;
                                    # starkes Licht: ganze Blatthälften sind nur blassgrün)
MIN_HELL = 120                      # R+G+B: dunklere Pixel zählen nie als grün (Farbrauschen der Kamera in dunklen
                                    # Töpfen/Zeltwand: (45,47,26) wäre sonst „grün“ und hing über den Rand an der Pflanze)
RAND_MIN_HELL = 200                 # schwach grün erst ab dieser Helligkeit (dunkles Grau mit Grünstich des Weißabgleichs)
STICH_MITTEN = (160, 250, 375, 570)  # Grünstich des Hintergrunds wird je Helligkeit (R+G+B) gemessen: Mitte der Bereiche …
STICH_GRENZEN = ((120, 200), (200, 300), (300, 450), (450, 690))     # … und ihre Grenzen
STICH_NORMAL = -0.02                # so grün darf neutrales Grau sein, ohne dass die Schwellen steigen
STICH_FAKTOR = 1.5                  # je Punkt Grünstich darüber steigen die Schwellen um das 1,5-Fache (die Folie streut)
STICH_MAX = 0.06                    # … aber höchstens um so viel
STICH_PIXEL = 0.025                 # so viel Hintergrund (Anteil des Bildes) braucht ein Helligkeitsbereich mindestens –
                                    # sonst gälte ein großes blasses Blatt selbst als „grünstichiger Hintergrund“
STICH_GESAMT = 0.1                  # … und so viel neutraler Hintergrund muss insgesamt da sein, sonst keine Korrektur
STARK_SCHWELLE = 0.15               # kräftig grün: entscheidet, welche Fläche „die Pflanze“ ist (nicht Folie/Kabel)
BRUECKE = 3                         # Lücken bis ~1 Rasterpunkt (4 px) gelten als zusammenhängend – größere nicht:
                                    # sonst hängt grünes Klebeband, ein Gießschlauch oder Folienrauschen an der Pflanze
LOCH_MAX = 0.005                    # Löcher in der Pflanze bis 0,5 % des Bildes werden gefüllt (Glanzlichter, blasse Flecken) …
LOCH_BRAUN = 0.3                    # … außer sie sind überwiegend braun (Erde zwischen den Blättern)


def pixel(bild):
    """Alle Pixel eines Bildes (Pillow ≥ 12: get_flattened_data, getdata fällt in Pillow 14 weg)."""
    return bild.get_flattened_data() if hasattr(bild, "get_flattened_data") else bild.getdata()


def gruenstich(bild):
    """Wie stark das ganze Foto grünstichig ist → Zuschlag auf die Grün-Schwellen je Helligkeit R+G+B (Liste 0…765).

    Der Weißabgleich der Kamera schwankt, und die Pflanze spiegelt sich in der Silberfolie: Dann sind auch graue
    Zeltwand und Lüftungsschlauch schwach grün und hingen über den Rand an der Pflanze. Gemessen wird am
    neutralen Hintergrund (grau, mit Abstand zu allem deutlich Grünen), Mittelwert = Median: Die grünsten Teile des
    Hintergrunds taugen nicht als Maß, dort liegen oft blasse Blätter. Ohne Grünstich ist der Zuschlag überall 0."""
    w, h = bild.size
    px = list(pixel(bild))
    gruen = bytes(255 if (s := r + g + b) > MIN_HELL and (2 * g - r - b) > 0.08 * s else 0 for r, g, b in px)
    nah = Image.frombytes("L", (w, h), gruen).filter(ImageFilter.MinFilter(3)).filter(ImageFilter.MaxFilter(21)).tobytes()
    bereich = [None] * 766
    werte = [[] for _ in STICH_GRENZEN]
    for (von, bis), liste in zip(STICH_GRENZEN, werte):
        for s in range(von + 1, bis + 1):
            bereich[s] = liste
    for (r, g, b), n in zip(px, nah):
        if not n:
            s = r + g + b
            liste = bereich[s]
            if liste is not None:
                gross = max(r, g, b)
                spanne = gross - min(r, g, b)
                if spanne < 0.25 * gross or spanne <= 24:
                    liste.append((2 * g - r - b) / s)
    if sum(map(len, werte)) < STICH_GESAMT * w * h:
        return [0.0] * 766
    zuschlag, z = [0.0] * len(werte), 0.0
    for i in range(len(werte) - 1, -1, -1):     # zu wenig Hintergrund dieser Helligkeit: Wert des nächsthelleren
        if len(werte[i]) > STICH_PIXEL * w * h:
            z = min(STICH_MAX, max(0.0, (median(werte[i]) - STICH_NORMAL) * STICH_FAKTOR))
        zuschlag[i] = z
    erg = []
    for s in range(766):
        if s <= STICH_MITTEN[0]:
            erg.append(zuschlag[0])
        elif s >= STICH_MITTEN[-1]:
            erg.append(zuschlag[-1])
        else:
            i = next(i for i in range(1, len(STICH_MITTEN)) if s <= STICH_MITTEN[i])
            a, b = STICH_MITTEN[i - 1], STICH_MITTEN[i]
            erg.append(zuschlag[i - 1] + (zuschlag[i] - zuschlag[i - 1]) * (s - a) / (b - a))
    return erg


def gruen_maske(bild, cfg, stark=False):
    """Grüne Pixel im Messbereich → (Maske, Helligkeit, Anzahl Pixel im Messbereich).
    stark=True: dazu als viertes die Maske der kräftig grünen Pixel (STARK_SCHWELLE)."""
    w, h = bild.size
    px = pixel(bild)
    th = cfg["gruen_schwelle"]
    gr = 1.1 if cfg.get("gelb_ausblenden", True) else 0.0
    x1, y1, x2, y2 = cfg["roi"]
    rx1, ry1, rx2, ry2 = int(x1 * w), int(y1 * h), int(x2 * w), int(y2 * h)
    werte = bytearray(w * h)
    schwach = bytearray(w * h)          # nur leicht grün: zählt nur, wenn es an sicherem Grün hängt
    kraeftig = bytearray(w * h) if stark else None
    summe = 0
    ths = min(th, RAND_SCHWELLE)
    stich = gruenstich(bild)
    for i, (r, g, b) in enumerate(px):
        s = r + g + b
        summe += s
        if s > MIN_HELL and (2 * g - r - b) > (ths + stich[s]) * s:
            y, x = divmod(i, w)
            if rx1 <= x < rx2 and ry1 <= y < ry2:
                if (2 * g - r - b) > (th + stich[s]) * s and g > r * gr:
                    werte[i] = 255
                    if stark and (2 * g - r - b) > STARK_SCHWELLE * s:
                        kraeftig[i] = 255
                elif s > RAND_MIN_HELL and b < g and (not gr or (g >= 0.97 * r and not ist_gelb(r, g, b))):
                    schwach[i] = 255
    helligkeit = summe / (3 * w * h)
    maske = Image.frombytes("L", (w, h), bytes(werte))
    if any(schwach):
        # Blattränder, helle Spitzen und Blätter im Halbschatten sind oft nur schwach grün (Weißabgleich der
        # Kamera, Reflexe, Unschärfe). Sie zählen mit, solange sie direkt an sicher erkanntem Grün hängen –
        # einzelne grünliche Krümel in der Erde bleiben draußen.
        schwach = Image.frombytes("L", (w, h), bytes(schwach))
        # Wächst so lange, bis nichts mehr dazukommt: Eine feste Schrittzahl schnitt große blasse Blattflächen
        # gerade ab (eckige Lücken im Overlay).
        for n in range(0, RAND_SCHRITTE, 10):
            vorher = maske
            for _ in range(10):
                maske = ImageChops.lighter(maske, ImageChops.multiply(maske.filter(ImageFilter.MaxFilter(3)), schwach))
            if not ImageChops.difference(maske, vorher).getbbox():
                break
    erg = (maske, helligkeit, max(1, (rx2 - rx1) * (ry2 - ry1)))
    return erg + (Image.frombytes("L", (w, h), bytes(kraeftig)),) if stark else erg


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


def loecher_fuellen(maske, bild):
    """Füllt Löcher in der Pflanzenmaske, die ringsum von Pflanze umschlossen sind: Glanzlichter und fast graue
    Stellen auf Blättern bei starkem Licht. Erde zwischen überlappenden Blättern (braun), große Löcher und gelbe
    Pixel (zählt gelb_anteil) bleiben draußen."""
    bb = maske.getbbox()
    if not bb:
        return maske
    x1, y1, _, _ = bb
    m = maske.crop(bb)
    w, h = m.size
    W = bild.size[0]
    p = m.tobytes()
    px = pixel(bild)
    groesste = LOCH_MAX * bild.size[0] * bild.size[1]
    neu = bytearray(p)
    gesehen = bytearray(w * h)
    for start in range(w * h):
        if p[start] or gesehen[start]:
            continue
        gesehen[start] = 1
        stapel, loch, rand = [start], [], False
        while stapel:
            i = stapel.pop()
            loch.append(i)
            y, x = divmod(i, w)
            if x == 0 or y == 0 or x == w - 1 or y == h - 1:
                rand = True
            for j in (i - 1 if x else -1, i + 1 if x < w - 1 else -1,
                      i - w if y else -1, i + w if y < h - 1 else -1):
                if j >= 0 and not p[j] and not gesehen[j]:
                    gesehen[j] = 1
                    stapel.append(j)
        if rand or len(loch) > groesste:
            continue
        farben = [px[(y1 + i // w) * W + x1 + i % w] for i in loch]
        if sum(1 for r, g, b in farben if r > 1.08 * g) > LOCH_BRAUN * len(loch):
            continue
        for i, (r, g, b) in zip(loch, farben):
            if not ist_gelb(r, g, b):
                neu[i] = 255
    erg = maske.copy()
    erg.paste(Image.frombytes("L", (w, h), bytes(neu)), bb[:2])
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
    maske, hell, roi_pixel, kraeftig = gruen_maske(bild, cfg, stark=True)
    n = max(1, len(cfg["pflanzen"]))
    punkte = [p for p in (punkte or [])][:n]
    erg = {"helligkeit": hell, "einzeln": [None] * n, "verbunden": "", "teile": []}
    if n == 1 and not (punkte and punkte[0]):
        # Eine Pflanze ohne Markierung: die Fläche mit den meisten kräftig grünen Pixeln (oder alles Grüne).
        # Nicht die mit den meisten Rasterpunkten: verstreutes Rauschen in der Silberfolie oder ein grünes Kabel
        # belegen viele Rasterpunkte, ein kleiner Keimling wenige – sie sind aber nur schwach grünlich.
        if cfg["nur_groesste_pflanze"]:
            label, groessen = komponenten(maske)
            if groessen:
                gewicht = dict.fromkeys(groessen, 0)
                for l, v in zip(label, kraeftig.resize(GROB, Image.BOX).tobytes()):
                    if l and v:
                        gewicht[l] += v
                maske = komponenten_maske(maske, label, [max(groessen, key=lambda k: (gewicht[k], groessen[k]))])
        maske = loecher_fuellen(maske, bild)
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
        m = loecher_fuellen(komponenten_maske(maske, label, [k]), bild)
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
        if ist_gelb(r, g, b):
            out[i] = 255
    return Image.frombytes("L", (w, h), bytes(out))


def ist_gelb(r, g, b):
    s = r + g + b
    return s > 240 and r * 0.8 < g <= r * 1.1 and b < 0.75 * min(r, g) and (r + g - 2 * b) > 0.3 * s


def gelb_anteil(bild, pflanze):
    """Anteil gelber Fläche an der Pflanze in % und die Maske dazu. Gezählt wird nur Gelb,
    das an der Pflanze hängt (vergilbte Blätter) – eine Gelbtafel daneben zählt nicht."""
    bild = bild.convert("RGB")
    if bild.size != ANALYSE_GROESSE:
        bild = bild.resize(ANALYSE_GROESSE, Image.BILINEAR)
    # Nur flächiges Gelb: dünne gelbliche Linien (Stängel, Blattadern, Ränder im Gegenlicht) fallen weg
    gelb = gelb_maske(bild).filter(ImageFilter.MinFilter(5)).filter(ImageFilter.MaxFilter(5))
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
