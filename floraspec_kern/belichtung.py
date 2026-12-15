# FloraSpec – https://github.com/artetremo-cell/floraspec (PolyForm Noncommercial 1.0.0)
"""Belichtung nach der Pflanze: wie hell die Blätter auf dem Foto sind und ob die Kamera nachregeln sollte.

Die Automatik der Kamera mittelt über das ganze Bild – dunkles Zelt, schwarzer Schlauch, helle Folie. Die Blätter
landen dabei oft zu hell im Bild: Gelb wird bei Überbelichtung grün (der Rotkanal läuft an), blasse Blätter grau.
FloraSpec weiß, wo die Pflanze ist, und stellt die Korrektur der Kamera so, dass die Blätter in einem guten Bereich
liegen. Gemessen am Beispiel (OV5640, 200 W Vollspektrum): Blätter um 130–160 → Gelb und Blattränder sauber;
über ~180 oder angelaufene Pixel → Gelb verschwindet; sehr dunkel (unter ~100) → Rauschen hängt sich an die Pflanze.

Teil von floraspec_kern: reine Auswertung ohne Webserver, Dateien oder FloraSpec-Zustand."""
import statistics
from PIL import ImageChops

ZIEL_MIN = 110          # Median des hellsten Farbkanals der Blattpixel: darunter heller stellen …
ZIEL_MAX = 170          # … darüber dunkler (Abstand > eine Stufe ≈ 25, damit nichts hin- und herpendelt)
ANSCHLAG = 250          # ab diesem Wert ist ein Kanal am Anschlag (Farbe geht verloren)
ANSCHLAG_MAX = 0.02     # mehr als 2 % der Blattpixel am Anschlag → dunkler
MIN_PIXEL = 300         # kleinere Pflanzen (800x600) geben kein verlässliches Urteil
FOTOS = 3               # Urteil aus dem Median der letzten Fotos (die Kamera-Automatik schwankt von Foto zu Foto)
MIN_FOTOS = 2           # so viele Fotos seit der letzten Änderung, bevor erneut geregelt wird


def blatt_helligkeit(bild, maske):
    """Helligkeit der Blätter: {"median": hellster Kanal (Median), "anschlag": Anteil am Anschlag, "pixel": Anzahl}
    oder None, wenn zu wenig Pflanze im Bild ist. maske: Pflanze inkl. gelber Blätter (L, 255 = Pflanze)."""
    r, g, b = bild.convert("RGB").split()
    hell = ImageChops.lighter(ImageChops.lighter(r, g), b)
    hist = hell.histogram(mask=maske.point(lambda v: 255 if v >= 128 else 0))
    n = sum(hist)
    if n < MIN_PIXEL:
        return None
    summe, median = 0, 0
    for wert, anzahl in enumerate(hist):
        summe += anzahl
        if summe * 2 >= n:
            median = wert
            break
    return {"median": median, "anschlag": round(sum(hist[ANSCHLAG:]) / n, 4), "pixel": n}


def belichtung_schritt(werte):
    """werte: Ergebnisse von blatt_helligkeit seit der letzten Änderung (neueste zuletzt).
    → -1 (dunkler), +1 (heller) oder 0 (passt / noch zu wenig Fotos)."""
    werte = [w for w in werte if w]
    if len(werte) < MIN_FOTOS:
        return 0
    letzte = werte[-FOTOS:]
    median = statistics.median(w["median"] for w in letzte)
    anschlag = statistics.median(w["anschlag"] for w in letzte)
    if median > ZIEL_MAX or anschlag > ANSCHLAG_MAX:
        return -1
    if median < ZIEL_MIN and anschlag <= ANSCHLAG_MAX / 4:
        return 1
    return 0
