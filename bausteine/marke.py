# Baustein von FloraSpec: Wackelige Halterung und Bezugsmarke (Ausgleich je Foto, Druckvorlage, Overlay).
# Kein eigenständiges Modul: floraspec.py lädt alle Bausteine der Reihe nach in einen gemeinsamen
# Namensraum (wie früher die eine große Datei). Reihenfolge und Übersicht: bausteine/README.md
#
# Zwei Schalter je Kamera (Einstellungen › Erkennung):
#  halterung_wackelt – kleine Bewegungen sind normal: keine „Kamera bewegt?“-Warnung, kein automatisches Umhängen;
#                      stattdessen wird bei jedem Foto gemessen, wie weit das Bild gegenüber dem Anker der Position
#                      verrutscht ist, und die Markierungen der Pflanzen werden für dieses Foto mitgeschoben.
#  bezugsmarke       – eine Karte mit drei Punkten (floraspec_kern.marke) liegt im Bild: ihre Größe gibt den Maßstab
#                      je Foto (Fläche umrechnen, falls die Kamera näher kam), ihre Lage die Verschiebung.
# Je Foto stehen in messungen.csv: marke = Größe der Marke in Pixeln (800x600), versatz = "dx,dy" (Anteil des Bildes),
# um den die Markierungen verschoben wurden. „Alle Fotos neu messen“ sucht die Marke neu, der Versatz bleibt.

MARKE_SPANNE = (0.85, 1.18)      # Größe gegenüber dem Bezug: außerhalb davon ist etwas anderes passiert – nicht umrechnen


def versatz_lesen(text):
    try:
        x, y = (float(v) for v in (text or "").split(","))
        return x, y
    except ValueError:
        return 0.0, 0.0


def punkte_verschieben(punkte, versatz):
    """Markierungen (Anteile 0–1) um versatz (dx, dy) verschieben; None-Einträge bleiben."""
    if not punkte or not versatz or versatz == (0.0, 0.0):
        return punkte
    dx, dy = versatz
    return [[min(1, max(0, p[0] + dx)), min(1, max(0, p[1] + dy))] if p else p for p in punkte]


def marke_faktoren(messungen, positionen):
    """Je Messung den Faktor (Bezug/Größe)² aus der Bezugsmarke – Bezug = Median der ersten 3 Fotos mit Marke in
    derselben Kamera-Position. Ohne Marke (oder unplausibel) 1.0. Setzt m["mk"]."""
    grenzen = sorted(p["seit"] for p in positionen)
    bezug = {}
    for m in messungen:
        m["mk"] = 1.0
        try:
            g = float(m.get("marke") or 0)
        except ValueError:
            g = 0
        if g <= 0 or not m.get("zaehlt"):
            continue
        pos = 1 + sum(1 for x in grenzen if m["zeit"] >= x)
        b = bezug.setdefault(pos, [])
        if len(b) < 3:
            b.append(g)
        ref = statistics.median(b)
        if MARKE_SPANNE[0] <= ref / g <= MARKE_SPANNE[1]:
            m["mk"] = (ref / g) ** 2

