# Planty healthcare – https://github.com/artetremo-cell/planty-healthcare (PolyForm Noncommercial 1.0.0)
"""Substrat: Kennzahl der Erdoberfläche (feucht/trocken) und Einordnung.

Teil von planty_kern: reine Auswertung ohne Webserver, Dateien oder Planty-Zustand –
läuft genauso in Planty (PC/Pi) und später in der Android-App."""
import statistics


SUBSTRAT_STUFEN = ((0.66, "feucht"), (0.33, "mittel"), (-1, "trocken"))


def substrat_merkmal(bild, rechteck):
    """Kennzahl der Erdoberfläche (0–1, kleiner = dunkler = feuchter) oder None (zu wenig freie Erde zu sehen)."""
    if len(rechteck or []) != 4:
        return None
    w, h = bild.size
    x1, y1, x2, y2 = rechteck
    ausschnitt = bild.convert("RGB").crop((int(x1 * w), int(y1 * h), max(int(x1 * w) + 1, int(x2 * w)),
                                           max(int(y1 * h) + 1, int(y2 * h))))
    if ausschnitt.width * ausschnitt.height > 40000:
        ausschnitt.thumbnail((200, 200))
    hell = sorted(0.299 * r + 0.587 * g + 0.114 * b for r, g, b in ausschnitt.getdata()
                  if not (2 * g - r - b > 0.04 * (r + g + b) or (r > 150 and g > 130 and b < 0.6 * g)))   # Grün, Gelbtafel
    if len(hell) < 200:
        return None
    # Bezug: die hellsten 2 % des ganzen Bildes (Perlite, Topfrand, Etiketten) – gleicht Belichtung und Lampe aus,
    # auch wenn in der Erde selbst keine hellen Krümel liegen
    hist = bild.convert("L").histogram()
    rest, oben = sum(hist) * 0.02, 255
    while oben > 0 and rest > 0:
        rest -= hist[oben]
        oben -= 1
    if oben < 20:
        return None                     # zu dunkel (Licht aus)
    return round(min(1.5, hell[len(hell) // 2] / oben), 4)


def substrat_einordnen(cfg, f):
    """(Anteil 0–1 zwischen trocken und feucht, Stufe) oder (None, None) ohne Einmessen."""
    nass, trocken = cfg.get("substrat_nass") or [], cfg.get("substrat_trocken") or []
    if f is None or not nass or not trocken:
        return None, None
    n, t = statistics.median(nass), statistics.median(trocken)
    if abs(t - n) < 0.01:
        return None, None
    anteil = min(1.0, max(0.0, (t - f) / (t - n)))
    return anteil, next(stufe for grenze, stufe in SUBSTRAT_STUFEN if anteil >= grenze)
