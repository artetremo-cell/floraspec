# Planty healthcare – https://github.com/artetremo-cell/planty-healthcare (PolyForm Noncommercial 1.0.0)
"""Rauch- und Flammenverdacht: Merkmale eines Bildes und Vergleich mit früheren Bildern.

Teil von planty_kern: reine Auswertung ohne Webserver, Dateien oder Planty-Zustand –
läuft genauso in Planty (PC/Pi) und später in der Android-App."""
import io
import statistics
from PIL import Image, ImageChops, ImageFilter
from .bild import pixel


BRAND_GROESSE = (320, 240)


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
