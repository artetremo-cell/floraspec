# FloraSpec – https://github.com/artetremo-cell/floraspec (PolyForm Noncommercial 1.0.0)
"""Bezugsmarke: drei Punkte im rechten Winkel (L) auf einer hellen Karte – Maßstab und Lage im Bild.

Teil von floraspec_kern: reine Auswertung ohne Webserver, Dateien oder FloraSpec-Zustand.

Wozu: Hängt die Kamera nicht ganz starr, ändert sich mit jedem Wackeln ein wenig der Abstand zur Pflanze – die
Blattfläche (Anteil am Bild) schwankt mit, ohne dass die Pflanze gewachsen wäre. Die Marke wächst nicht: Wird sie im
Bild größer oder kleiner, kam die Kamera näher oder ging weiter weg, und FloraSpec rechnet die Fläche darauf um.
Wo sie liegt, zeigt außerdem, wie weit das Bild verrutscht ist (Markierungen der Pflanzen mitschieben).

Die Karte (Seite S): Punkte mit Durchmesser MARKE_PUNKT·S an drei Ecken eines Quadrats mit Seite MARKE_ARM·S,
Rest hell. Die Druckgröße ist egal (verglichen werden nur Fotos untereinander) – nur nicht verzerren.

Erkennung ohne Farbvorgabe: Ein Punkt ist ein runder Fleck, der in mindestens einem Farbkanal deutlich dunkler ist
als seine helle Umgebung. So geht Schwarz unter jedem Licht und farbige Punkte, wenn die Lampe deren Farbe kaum
enthält (z. B. grün unter Lila-Licht, blau unter Natriumdampf) – dann wirken sie ebenfalls fast schwarz."""
import math

from PIL import Image, ImageChops, ImageFilter

MARKE_ARM = 0.6          # Abstand Eckpunkt → Nachbarpunkt (Mitte zu Mitte), Anteil der Kartenseite
MARKE_PUNKT = 0.17       # Punktdurchmesser, Anteil der Kartenseite
MARKE_RAND = (1 - MARKE_ARM) / 2   # Mitte des Eckpunkts vom Kartenrand
_VERH = MARKE_PUNKT / MARKE_ARM    # Durchmesser / Arm – daran erkennt man die eigene Marke

MARKE_MIN_PUNKT = 5      # kleiner (Pixel Durchmesser) wird die Mitte zu ungenau
MARKE_MAX_PUNKT = 60
_DUNKEL = 0.62           # Punkt: Kanal unter 62 % der hellen Umgebung
_HELL_MIN = 60           # Umgebung muss in diesem Kanal mindestens so hell sein (sonst zählt der Kanal nicht)


def _maske(rgb):
    """(Maske dunkler Flecken, Dunkelheit) – beides L in Bildgröße."""
    w, h = rgb.size
    s = 4
    klein = rgb.resize((max(1, w // s), max(1, h // s)), Image.BOX)
    # helle Umgebung: Maximum in ±~18 px (auf 1/4 verkleinert, 9er-Filter) – Punkte bis ~36 px Durchmesser werden
    # davon ganz überdeckt; größere ziehen die Umgebung über einen zweiten, gröberen Durchgang
    umg = klein.filter(ImageFilter.MaxFilter(9))
    if max(w, h) > 400:
        umg = ImageChops.lighter(umg, klein.filter(ImageFilter.MaxFilter(15)).filter(ImageFilter.MinFilter(3)))
    umg = umg.resize((w, h), Image.BILINEAR)
    maske = dunkel = None
    for c in range(3):
        k, u = rgb.getchannel(c), umg.getchannel(c)
        grenze = u.point(lambda v: int(v * _DUNKEL) if v >= _HELL_MIN else 0)
        m = ImageChops.subtract(grenze, k).point(lambda v: 255 if v > 0 else 0)
        d = ImageChops.multiply(ImageChops.subtract(u, k), m)    # wie viel dunkler (nur in der Maske)
        maske = m if maske is None else ImageChops.lighter(maske, m)
        dunkel = d if dunkel is None else ImageChops.lighter(dunkel, d)
    return maske, dunkel


def _flecken(maske, dunkel):
    """Zusammenhängende dunkle Flecken passender Größe und Form: [(x, y, r, n)] mit gewichteter Mitte."""
    w, h = maske.size
    m = bytearray(maske.tobytes())
    dk = dunkel.tobytes()
    amin = math.pi * (MARKE_MIN_PUNKT / 2) ** 2 * 0.6
    amax = math.pi * (MARKE_MAX_PUNKT / 2) ** 2 * 1.3
    flecken = []
    start = m.find(255)
    while start != -1:
        stapel = [start]
        m[start] = 0
        pix = []
        zu_gross = False
        while stapel:
            i = stapel.pop()
            pix.append(i)
            if len(pix) > amax:
                zu_gross = True            # weiter füllen (damit der Fleck verschwindet), aber nicht mehr merken
            x = i % w
            for j in ((i - 1) if x > 0 else -1, (i + 1) if x < w - 1 else -1, i - w, i + w):
                if 0 <= j < w * h and m[j]:
                    m[j] = 0
                    stapel.append(j)
        start = m.find(255, start + 1)
        n = len(pix)
        if zu_gross or n < amin:
            continue
        xs = [i % w for i in pix]
        ys = [i // w for i in pix]
        bw, bh = max(xs) - min(xs) + 1, max(ys) - min(ys) + 1
        if max(bw, bh) > 1.6 * min(bw, bh) or n < 0.55 * bw * bh:
            continue                       # nicht rund genug
        g = [dk[i] + 1 for i in pix]
        sg = sum(g)
        flecken.append((sum(x * v for x, v in zip(xs, g)) / sg, sum(y * v for y, v in zip(ys, g)) / sg,
                        math.sqrt(n / math.pi), n))
    return flecken


def _hell(maske, x, y):
    w, h = maske.size
    xi, yi = int(round(x)), int(round(y))
    if not (0 <= xi < w and 0 <= yi < h):
        return None
    return maske.getpixel((xi, yi)) == 0


def _karte_ok(maske, grau, hell_grenze, a, b, c):
    """Zwischen den Punkten und rund um jeden Punkt muss die Karte hell sein (keine weiteren Flecken) – und zwar
    hell wie Papier: unter den hellsten Stellen des Bildes, deutlich heller als die Punkte."""
    proben, dunkel_n = 0, 0
    helligkeit = []
    d = (b[0] + c[0] - a[0], b[1] + c[1] - a[1])        # leere vierte Ecke
    strecken = ((a, b), (a, c), (b, c), (b, d), (c, d))
    for p, q in strecken:
        for i in range(3, 8):
            t = i / 10
            hell = _hell(maske, p[0] + (q[0] - p[0]) * t, p[1] + (q[1] - p[1]) * t)
            if hell is None:
                return False
            proben += 1
            dunkel_n += not hell
            helligkeit.append(grau.getpixel((int(p[0] + (q[0] - p[0]) * t), int(p[1] + (q[1] - p[1]) * t))))
    for p in (a, b, c):
        rr = p[2] * 1.9
        for k in range(12):
            wnk = k * math.pi / 6
            hell = _hell(maske, p[0] + rr * math.cos(wnk), p[1] + rr * math.sin(wnk))
            if hell is None:
                return False
            proben += 1
            dunkel_n += not hell
    if dunkel_n > 0.08 * proben:
        return False
    helligkeit.sort()
    karte = helligkeit[len(helligkeit) // 2]
    punkte = max(grau.getpixel((int(p[0]), int(p[1]))) for p in (a, b, c))
    return karte >= hell_grenze and punkte <= 0.75 * karte


def marke_finden(bild):
    """Sucht die Bezugsmarke. Liefert None oder ein dict:
    punkte: [(x, y) Ecke, (x, y), (x, y)] in Pixeln von bild; groesse: √(Fläche des Punkte-Quadrats) in Pixeln –
    das Maß für den Abstand der Kamera (Fläche im Bild ∝ groesse²); mitte: (x, y); punkt_px: Punktdurchmesser;
    schief: Arme ungleich lang oder kein rechter Winkel (Karte gekippt/verbogen – Maßstab dann unsicher)."""
    rgb = bild.convert("RGB")
    maske, dunkel = _maske(rgb)
    flecken = _flecken(maske, dunkel)
    if len(flecken) < 3:
        return None
    grau = rgb.convert("L")
    hist = grau.histogram()
    n, summe, hell_grenze = sum(hist), 0, 255
    for v in range(255, -1, -1):           # Papier gehört zum hellsten Viertel des Bildes
        summe += hist[v]
        if summe >= 0.25 * n:
            hell_grenze = v
            break
    if len(flecken) > 400:                 # sehr unruhiges Bild: die rundesten/größten zuerst reichen
        flecken = sorted(flecken, key=lambda f: -f[3])[:400]
    bestes = None
    for a in flecken:
        soll = 2 * a[2] / _VERH
        nah = [f for f in flecken if f is not a and 0.6 < f[2] / a[2] < 1.6
               and 0.65 * soll < math.hypot(f[0] - a[0], f[1] - a[1]) < 1.5 * soll]
        for i, b in enumerate(nah):
            vb = (b[0] - a[0], b[1] - a[1])
            lb = math.hypot(*vb)
            for c in nah[i + 1:]:
                vc = (c[0] - a[0], c[1] - a[1])
                lc = math.hypot(*vc)
                verh = lb / lc
                cos = (vb[0] * vc[0] + vb[1] * vc[1]) / (lb * lc)
                if not (0.88 < verh < 1.14) or abs(cos) > 0.15:
                    continue
                r = (a[2] + b[2] + c[2]) / 3
                arm = math.sqrt(abs(vb[0] * vc[1] - vb[1] * vc[0]))
                fehler = abs(math.log(verh)) + abs(cos) + abs(math.log(2 * r / arm / _VERH)) * 0.5
                if bestes and fehler >= bestes[0]:
                    continue
                if not _karte_ok(maske, grau, hell_grenze, a, b, c):
                    continue
                bestes = (fehler, a, b, c, arm, r, verh, cos)
    if not bestes:
        return None
    _, a, b, c, arm, r, verh, cos = bestes
    return {"punkte": [(a[0], a[1]), (b[0], b[1]), (c[0], c[1])], "groesse": arm,
            "mitte": ((a[0] + b[0] + c[0]) / 3, (a[1] + b[1] + c[1]) / 3), "punkt_px": 2 * r,
            "schief": abs(math.log(verh)) > 0.06 or abs(cos) > 0.1}


def marke_svg(seite_mm, farbe="#000", karte="#fff", rahmen=True):
    """Die Karte als SVG in Millimetern (für die Druckvorlage)."""
    s = seite_mm
    r = MARKE_PUNKT * s / 2
    p1, p2 = MARKE_RAND * s, (MARKE_RAND + MARKE_ARM) * s
    kreise = "".join(f'<circle cx="{x:.2f}" cy="{y:.2f}" r="{r:.2f}" fill="{farbe}"/>'
                     for x, y in ((p1, p1), (p2, p1), (p1, p2)))
    linie = f' stroke="#999" stroke-width="0.2" stroke-dasharray="1,1"' if rahmen else ""
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{s}mm" height="{s}mm" viewBox="0 0 {s} {s}">'
            f'<rect x="0.1" y="0.1" width="{s - 0.2:.2f}" height="{s - 0.2:.2f}" fill="{karte}"{linie}/>{kreise}</svg>')


def marke_zeichnen(bild, seite_px, x, y, farbe=(0, 0, 0), karte=(255, 255, 255), winkel=0.0):
    """Zeichnet die Karte ins Bild (Tests): linke obere Ecke bei (x, y), gedreht um winkel Grad."""
    from PIL import ImageDraw
    gross = 4
    s = seite_px * gross
    k = Image.new("RGBA", (s, s), karte + (255,))
    d = ImageDraw.Draw(k)
    r = MARKE_PUNKT * s / 2
    for px, py in ((MARKE_RAND, MARKE_RAND), (MARKE_RAND + MARKE_ARM, MARKE_RAND), (MARKE_RAND, MARKE_RAND + MARKE_ARM)):
        d.ellipse((px * s - r, py * s - r, px * s + r, py * s + r), fill=farbe + (255,))
    k = k.resize((seite_px, seite_px), Image.LANCZOS)
    if winkel:
        k = k.rotate(winkel, resample=Image.BICUBIC, expand=True)
    bild.paste(k, (int(x), int(y)), k)
    return bild
