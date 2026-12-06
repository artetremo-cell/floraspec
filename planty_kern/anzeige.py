# Planty healthcare – https://github.com/artetremo-cell/planty-healthcare (PolyForm Noncommercial 1.0.0)
"""Anzeige ablesen: 7-Segment-Ziffern eines Thermo-/Hygrometers im Foto.

Teil von planty_kern: reine Auswertung ohne Webserver, Dateien oder Planty-Zustand –
läuft genauso in Planty (PC/Pi) und später in der Android-App."""
from PIL import Image, ImageChops, ImageFilter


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
