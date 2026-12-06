# Planty healthcare – https://github.com/artetremo-cell/planty-healthcare (PolyForm Noncommercial 1.0.0)
"""Tracker: Gelbtafel im markierten Bereich finden, Tiere darauf grob zählen und nach Größe einordnen (ohne KI).

Teil von planty_kern: reine Auswertung ohne Webserver, Dateien oder Planty-Zustand –
läuft genauso in Planty (PC/Pi) und später in der Android-App."""
from PIL import Image, ImageChops, ImageDraw, ImageFilter


TRACKER_BREITE = 900                    # Tafel für die Zählung auf diese Breite bringen
TRACKER_KLASSEN = ((1.6, "winzig"), (3.2, "klein"), (6.5, "mittel"), (1e9, "gross"))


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


def _ortswert(kanal, groesse=7):
    """Ortshintergrund ohne kleine Flecken (Tiere): verkleinern, Max-Filter, weichzeichnen, wieder vergrößern."""
    w, h = kanal.size
    k = kanal.resize((max(4, w // 4), max(4, h // 4)), Image.BOX).filter(ImageFilter.MaxFilter(groesse))
    return k.filter(ImageFilter.GaussianBlur(3)).resize((w, h), Image.BILINEAR)


def _kleiner_als(a, b, faktor):
    """Maske: 255, wo a < faktor · b."""
    return ImageChops.subtract(b.point(lambda x: int(x * faktor)), a).point(lambda x: 255 if x > 0 else 0)


def _tafel_flaeche(hsv, rand=0.015):
    """(Maske der Tafel ohne ihren Rand in voller Größe, Kasten x1, y1, x2, y2 in Pixeln) – oder None.
    Gearbeitet wird auf einem Viertel der Größe: Farbton der Tafel bestimmen (nur ähnliche Töne gehören dazu, keine
    Blätter dahinter), größte Fläche nehmen, ihre Löcher (Tiere, Schrift) füllen und den Rand abziehen."""
    w, h = hsv.size
    kw, kh = max(8, w // 4), max(8, h // 4)
    hh, s, v = hsv.resize((kw, kh), Image.BOX).split()
    satt_hell = ImageChops.multiply(s.point(lambda x: 255 if x >= 55 else 0), v.point(lambda x: 255 if x >= 90 else 0))
    grob = ImageChops.multiply(hh.point(lambda x: 255 if 12 <= x <= 55 else 0), satt_hell)    # gelb bis orange
    toene = sorted(x for x, m in zip(hh.tobytes(), grob.tobytes()) if m)
    if len(toene) < 0.05 * kw * kh:
        return None
    ton = toene[len(toene) // 2]
    m = ImageChops.multiply(hh.point(lambda x: 255 if abs(x - ton) <= 7 else 0), satt_hell)
    m = m.filter(ImageFilter.MaxFilter(3)).filter(ImageFilter.MinFilter(3))
    teile = flaechen(m.tobytes(), kw, kh)
    if not teile:
        return None
    n, a, b, c, d, _, _ = max(teile)
    if n < 0.03 * kw * kh or min(c - a, d - b) < 3:
        return None
    rahmen = Image.new("L", (kw + 2, kh + 2), 0)
    rahmen.paste(m, (1, 1))
    ImageDraw.floodfill(rahmen, (0, 0), 128)             # von außen erreichbar = keine Tafel
    innen = rahmen.crop((1, 1, kw + 1, kh + 1)).point(lambda x: 0 if x == 128 else 255)
    daten = m.tobytes()
    start = next((x, y) for y in range(b, d + 1) for x in range(a, c + 1) if daten[y * kw + x])
    ImageDraw.floodfill(innen, start, 200)              # nur die größte Fläche
    innen = innen.point(lambda x: 255 if x == 200 else 0)
    x1, y1, x2, y2 = innen.getbbox()
    r = max(1, round(rand * max(kw, kh)))
    innen = innen.filter(ImageFilter.MinFilter(2 * r + 1)).resize((w, h), Image.NEAREST)
    return innen, (x1 * w / kw, y1 * h / kh, x2 * w / kw, y2 * h / kh)


def _mm_je_pixel(kasten, w, h, laenge_mm, breite_mm):
    """Maßstab aus einer Seite der Tafel, die ganz im Bild ist. Ist eine Seite abgeschnitten (Tafel ragt aus dem Bild
    oder dem markierten Bereich), sagt die andere, welche Seite man sieht: die kürzere ganze ist die Breite."""
    x1, y1, x2, y2 = kasten
    bw, bh = x2 - x1, y2 - y1
    tol_x, tol_y = max(2, 0.02 * w), max(2, 0.02 * h)
    quer_ganz = x1 > tol_x and x2 < w - tol_x
    hoch_ganz = y1 > tol_y and y2 < h - tol_y
    if quer_ganz and hoch_ganz:
        return laenge_mm / max(bw, bh, 1)
    if quer_ganz:
        return (breite_mm if bh > bw else laenge_mm) / max(bw, 1)
    if hoch_ganz:
        return (breite_mm if bw > bh else laenge_mm) / max(bh, 1)
    return laenge_mm / max(bw, bh, 1)                   # nur grob: Tafel ragt überall hinaus


def gelbtafel_zaehlen(bild, bereich=None, laenge_mm=250, breite_mm=100, spielraum=0.08):
    """Tiere auf der Gelbtafel im markierten Bereich (x1, y1, x2, y2 als Anteil des Bildes; None = ganzes Bild).
    Der Bereich wird um den Spielraum vergrößert: Eine Tafel, die im Luftzug pendelt, bleibt so drin.
    Ergebnis {"tiere": [{"x", "y" (Anteil des ganzen Bildes), "mm", "art"}], "tafel": (x1, y1, x2, y2)} – oder None,
    wenn keine Tafel zu sehen ist (Licht aus, verdeckt, verrutscht).
    Gezählt wird gegen den Ortshintergrund (nicht gegen eine feste Helligkeit): Lichtflecken, Schatten und eine
    unscharfe Kamera stören so kaum. Dunkle Punkte = Trauermücken, Blattläuse, Thripse …; helle = Weiße Fliege."""
    W, H = bild.size
    x1, y1, x2, y2 = bereich or (0.0, 0.0, 1.0, 1.0)
    dx, dy = (x2 - x1) * spielraum, (y2 - y1) * spielraum
    px = (max(0, int((x1 - dx) * W)), max(0, int((y1 - dy) * H)),
          min(W, max(int((x1 - dx) * W) + 8, int((x2 + dx) * W))), min(H, max(int((y1 - dy) * H) + 8, int((y2 + dy) * H))))
    aus = bild.convert("RGB").crop(px)
    f = min(1.0, TRACKER_BREITE / max(aus.size))
    if f < 1:
        aus = aus.resize((max(8, round(aus.width * f)), max(8, round(aus.height * f))), Image.BOX)
    w, h = aus.size
    hsv = aus.convert("HSV")
    t = _tafel_flaeche(hsv)
    if not t:
        return None
    innen, kasten = t
    L, S = aus.convert("L"), hsv.getchannel("S")
    ort_l = _ortswert(L)
    dunkel = ImageChops.multiply(_kleiner_als(L, ort_l, 0.80), innen)
    weiss = ImageChops.multiply(ImageChops.multiply(_kleiner_als(S, _ortswert(S), 0.5),
                                                    ImageChops.invert(_kleiner_als(L, ort_l, 0.92))), innen)
    mm_px = _mm_je_pixel(kasten, w, h, laenge_mm, breite_mm)
    lang_px = max(kasten[2] - kasten[0], kasten[3] - kasten[1])
    tiere = []
    for maske, hellart in ((dunkel, False), (weiss, True)):
        for n, a, b, c, d, sx, sy in flaechen(maske.tobytes(), w, h, 3):
            lang, kurz = max(c - a + 1, d - b + 1), min(c - a + 1, d - b + 1)
            if lang > 0.06 * lang_px or (lang >= 6 * kurz and lang > 12):
                continue                # Gitterlinie, Schrift, Kabel, Lichtfleck
            mm = round(lang * mm_px, 1)
            art = "hell" if hellart else next(k for grenze, k in TRACKER_KLASSEN if mm < grenze)
            tiere.append({"x": round((px[0] + sx / n / f) / W, 4), "y": round((px[1] + sy / n / f) / H, 4), "mm": mm, "art": art})
    tafel = (round((px[0] + kasten[0] / f) / W, 4), round((px[1] + kasten[1] / f) / H, 4),
             round((px[0] + kasten[2] / f) / W, 4), round((px[1] + kasten[3] / f) / H, 4))
    return {"tiere": tiere, "tafel": tafel}
