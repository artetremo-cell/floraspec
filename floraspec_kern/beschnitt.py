# FloraSpec – https://github.com/artetremo-cell/floraspec (PolyForm Noncommercial 1.0.0)
"""Beschneiden: Foto vor und nach dem Schneiden vergleichen – fehlen wirklich Blätter, oder sind welche nur
gelb/braun geworden, oder ist die Kamera verrutscht?

Teil von floraspec_kern: reine Auswertung ohne Webserver, Dateien oder FloraSpec-Zustand –
läuft genauso in FloraSpec (PC/Pi) und später in der Android-App."""
from PIL import Image, ImageChops, ImageFilter

TOLERANZ_PX = 7             # Blätter rutschen beim Schneiden ein paar Pixel: so weit daneben gilt „noch da“
NICHTS_PROZENT = 2.0        # weniger Rückgang der Blattfläche (relativ) = nichts Messbares entfernt
MIN_PIXEL = 0.05            # % des Bildes: weniger „entfernt“/„verfärbt“ ist Rauschen (echte Fotos ohne Schnitt: ≤ 0,05)
BELEG = 0.3                 # so viel des Rückgangs muss im Bild sichtbar fehlen …
RAUSCHEN_PROZENT = 5.0      # … solange der Rückgang im Bereich des Messrauschens (Belichtung, Weißabgleich) liegt
GELB_ANTEIL = 0.5           # ist mindestens so viel des fehlenden Grüns nachher gelb/braun: Verfärbung statt Schnitt


def unterschied(vorher, nachher, maske_vorher, maske_nachher, gelb_nachher):
    """Pixelvergleich zweier Fotos derselben Kamera. Masken: Pflanze (255) bzw. Gelb nachher.
    Ergebnis in % des Bildes: entfernt (vorher Pflanze, nachher weder Pflanze noch Gelb in der Nähe),
    verfaerbt (vorher Pflanze, nachher gelb), neu (nachher Pflanze, vorher nicht in der Nähe) – und ein Bild:
    das Foto von vorher, entfernte Stellen rot, verfärbte orange, verbliebene Pflanze leicht grün."""
    groesse = maske_vorher.size
    vorher = vorher.convert("RGB").resize(groesse)
    weit = TOLERANZ_PX * 2 + 1
    nachher_nah = ImageChops.lighter(maske_nachher, gelb_nachher).filter(ImageFilter.MaxFilter(weit))
    vorher_nah = maske_vorher.filter(ImageFilter.MaxFilter(weit))
    # Ränder ausfransen lassen: einzelne Pixel am Blattrand sind Rauschen, kein Schnitt
    entfernt = ImageChops.subtract(maske_vorher, nachher_nah).filter(ImageFilter.MinFilter(3)).filter(ImageFilter.MaxFilter(3))
    verfaerbt = ImageChops.multiply(maske_vorher, gelb_nachher)
    neu = ImageChops.subtract(maske_nachher, vorher_nah).filter(ImageFilter.MinFilter(3)).filter(ImageFilter.MaxFilter(3))
    n = groesse[0] * groesse[1]
    anteil = lambda m: m.histogram()[255] / n * 100

    grau = vorher.convert("L").convert("RGB")
    bild = Image.blend(grau, vorher, 0.35)
    flaeche = lambda farbe: Image.new("RGB", groesse, farbe)
    bild = Image.composite(Image.blend(bild, flaeche((40, 200, 70)), 0.35), bild, maske_vorher)
    bild = Image.composite(Image.blend(bild, flaeche((255, 150, 0)), 0.7), bild, verfaerbt)
    bild = Image.composite(Image.blend(bild, flaeche((255, 0, 40)), 0.75), bild, entfernt)
    return {"entfernt": anteil(entfernt), "verfaerbt": anteil(verfaerbt), "neu": anteil(neu), "bild": bild}


def urteil(flaeche_vorher, flaeche_nachher, gelb_vorher, gelb_nachher, kamera_bewegt, entfernt=None, verfaerbt=None):
    """Was ist zwischen vorher und nachher passiert? Flächen und Gelb in % des Bildes (Gelb absolut, nicht als Anteil
    der Pflanze – der stiege schon, weil grüne Blätter fehlen); entfernt/verfaerbt aus unterschied() (None = kein
    Bildvergleich möglich). Liefert (stufe, rueckgang in % der Blattfläche):
    "kamera" – Bild verschoben, Vergleich unzuverlässig (eher Kamera umhängen);
    "nichts" – kein messbarer Rückgang (oder nur Messrauschen ohne sichtbar fehlende Blätter);
    "verfaerbt" – das fehlende Grün ist großteils gelb/braun geworden; "ok" – Blätter fehlen wirklich."""
    rueckgang = (1 - flaeche_nachher / flaeche_vorher) * 100 if flaeche_vorher > 0 else 0.0
    weniger = flaeche_vorher - flaeche_nachher
    if kamera_bewegt:
        return "kamera", rueckgang
    if rueckgang < NICHTS_PROZENT:
        return "nichts", rueckgang
    if entfernt is not None and (entfernt < MIN_PIXEL or (entfernt < BELEG * weniger and rueckgang < RAUSCHEN_PROZENT)):
        return "nichts", rueckgang          # Fläche etwas kleiner (Belichtung), aber im Bild fehlt nichts
    if gelb_nachher - gelb_vorher >= GELB_ANTEIL * weniger or (
            verfaerbt is not None and verfaerbt >= max(MIN_PIXEL, GELB_ANTEIL * weniger) and verfaerbt > (entfernt or 0)):
        return "verfaerbt", rueckgang
    return "ok", rueckgang
