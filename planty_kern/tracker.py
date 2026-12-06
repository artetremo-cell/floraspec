# Planty healthcare – https://github.com/artetremo-cell/planty-healthcare (PolyForm Noncommercial 1.0.0)
"""Tracker: Gelbtafel finden, Tiere darauf grob zählen und nach Größe einordnen (ohne KI).

Teil von planty_kern: reine Auswertung ohne Webserver, Dateien oder Planty-Zustand –
läuft genauso in Planty (PC/Pi) und später in der Android-App."""
from PIL import Image, ImageChops, ImageFilter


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
