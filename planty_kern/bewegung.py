# Planty healthcare – https://github.com/artetremo-cell/planty-healthcare (PolyForm Noncommercial 1.0.0)
"""Kamera bewegt? Kantenbild des Hintergrunds und Vergleich mit einem Referenzbild.

Teil von planty_kern: reine Auswertung ohne Webserver, Dateien oder Planty-Zustand –
läuft genauso in Planty (PC/Pi) und später in der Android-App."""
from PIL import Image, ImageChops, ImageFilter, ImageOps, ImageStat


# Wird die Kamera aus Versehen angestoßen, stimmt der Maßstab nicht mehr – die Blattfläche springt und es kämen
# Fehlalarme. Planty vergleicht darum jedes helle Foto mit einem Referenzbild derselben Kamera-Position: nur die
# Kanten des Hintergrunds (Topfrand, Zeltwand, Erde, eine Marke auf der Erde), alles Grüne wird ausgeblendet,
# weil die Pflanze ja wächst. Liegt das Bild verschoben, misst Planty 10 Min. später nach; bleibt es verschoben,
# beginnt automatisch eine neue Kamera-Position (wie beim Umhängen: neu einmessen, Markierungen mitverschoben).
BEWEGUNG_GROESSE = (160, 120)
BEWEGUNG_SUCHE = 12                     # Pixel in BEWEGUNG_GROESSE (±7,5 % der Bildbreite)
BEWEGUNG_MIN_PX = 3                     # ab dieser Verschiebung (≈ 2 %) gilt die Kamera als bewegt
BEWEGUNG_BESSER = 0.8                   # verschoben passt deutlich besser als unverschoben
BEWEGUNG_ANDERS = 2.5                   # ohne passende Verschiebung: so viel schlechter als üblich = verdreht/gekippt
BEWEGUNG_MIN_FLAECHE = 0.25             # so viel des Bildes muss Hintergrund (nicht grün) sein, sonst kein Urteil


def bewegung_bild(bild):
    """Kantenbild (L) und Maske (L, 255 = ignorieren: Grünes und Rand) in BEWEGUNG_GROESSE."""
    klein = bild.convert("RGB").resize(BEWEGUNG_GROESSE, Image.BILINEAR)
    grau = klein.convert("L").filter(ImageFilter.GaussianBlur(1))
    kanten = ImageOps.autocontrast(grau.filter(ImageFilter.FIND_EDGES), cutoff=1)
    w, h = BEWEGUNG_GROESSE
    m = bytearray(w * h)
    for i, (r, g, b) in enumerate(klein.getdata()):
        su = r + g + b
        if su > 60 and (2 * g - r - b) > 0.04 * su:
            m[i] = 255
    maske = Image.frombytes("L", (w, h), bytes(m)).filter(ImageFilter.MaxFilter(5))
    rand = Image.new("L", (w, h), 255)
    rand.paste(0, (2, 2, w - 2, h - 2))
    return kanten, ImageChops.lighter(maske, rand)


def bewegung_vergleich(ref, ref_m, akt, akt_m):
    """Beste Verschiebung (dx, dy) des aktuellen Bildes gegenüber der Referenz: akt(x + dx, y + dy) ≈ ref(x, y).
    Liefert (dx, dy, Abweichung bei bester Verschiebung, Abweichung unverschoben, Anteil Hintergrund)."""
    w, h = ref.size
    gueltig_anteil = 1 - ImageChops.lighter(ref_m, akt_m).histogram()[255] / (w * h)

    def abw(dx, dy):
        a = (max(0, -dx), max(0, -dy), w - max(0, dx), h - max(0, dy))       # Bereich in ref
        b = (a[0] + dx, a[1] + dy, a[2] + dx, a[3] + dy)                     # derselbe Bereich in akt
        d = ImageChops.difference(ref.crop(a), akt.crop(b))
        gueltig = ImageOps.invert(ImageChops.lighter(ref_m.crop(a), akt_m.crop(b)))
        if gueltig.histogram()[255] < 0.1 * w * h:
            return 1e9
        return ImageStat.Stat(d, mask=gueltig.point(lambda v: 255 if v == 255 else 0)).mean[0]
    werte = {}
    for schritt, um, mitte in ((3, BEWEGUNG_SUCHE, (0, 0)), (1, 2, None)):
        if mitte is None:
            mitte = min(werte, key=werte.get)
        for dy in range(mitte[1] - um, mitte[1] + um + 1, schritt):
            for dx in range(mitte[0] - um, mitte[0] + um + 1, schritt):
                if (dx, dy) not in werte and abs(dx) <= BEWEGUNG_SUCHE and abs(dy) <= BEWEGUNG_SUCHE:
                    werte[(dx, dy)] = abw(dx, dy)
    werte.setdefault((0, 0), abw(0, 0))
    dx, dy = min(werte, key=werte.get)
    return dx, dy, werte[(dx, dy)], werte[(0, 0)], gueltig_anteil
