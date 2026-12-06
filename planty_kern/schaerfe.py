# Planty healthcare – https://github.com/artetremo-cell/planty-healthcare (PolyForm Noncommercial 1.0.0)
"""Schärfe und Helligkeit eines Fotos (Schärfe-Assistent, Kontrast-Autofokus).

Teil von planty_kern: reine Auswertung ohne Webserver, Dateien oder Planty-Zustand –
läuft genauso in Planty (PC/Pi) und später in der Android-App."""
import io
from PIL import Image, ImageFilter, ImageStat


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
