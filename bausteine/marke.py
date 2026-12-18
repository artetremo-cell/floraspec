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

WACKEL_ANKER = "wackel_anker.png"
WACKEL_ANKER_MASKE = "wackel_anker_maske.png"
MARKE_SPANNE = (0.85, 1.18)      # Größe gegenüber dem Bezug: außerhalb davon ist etwas anderes passiert – nicht umrechnen
MARKE_FEHLT_STD = 3              # so lange (helle Fotos) nicht gefunden → Warnung
MARKE_KLEIN_PX = 20              # Punktabstand darunter: wird ungenau → größere Karte empfehlen
WACKEL_GRENZE = BEWEGUNG_SUCHE - 1   # Versatz am Rand des Suchbereichs: weiter kann FloraSpec nicht folgen
WACKEL_ANDERS = 6                # wackelige Halterung: erst so viel schlechter als üblich gilt als „Bild ganz anders“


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


def marke_im_bild(cfg, bild):
    """Bezugsmarke im (800x600-)Arbeitsfoto, falls eingeschaltet; sonst/nicht gefunden None."""
    if not cfg.get("bezugsmarke"):
        return None
    try:
        return marke_finden(bild)
    except Exception as e:                  # die Messung selbst darf daran nie scheitern
        melde(f"Bezugsmarke suchen fehlgeschlagen: {e!r}")
        return None


def _wackel_zustand():
    return json_lesen(P().ordner / "wackeln.json", {})


def _anker_kennung(position):
    """Ändert sich, wenn die Markierungen der Position neu gesetzt werden – dann neuer Anker."""
    return f"{position}:{json.dumps(punkte_fuer(), sort_keys=True)}"


def wackel_versatz(cfg, zeit, bild, marke):
    """Versatz (dx, dy) dieses Fotos gegenüber dem Anker der aktuellen Kamera-Position (nur bei wackeliger Halterung).
    Mit Bezugsmarke: aus ihrer Lage (genau). Sonst: Hintergrund wie bei „Kamera bewegt?“ (auf ~0,6 % genau)."""
    if not cfg.get("halterung_wackelt"):
        return 0.0, 0.0
    with P().sperre:
        position = 1 + len(lade_positionen())
    kennung = _anker_kennung(position)
    z = _wackel_zustand()
    w, h = bild.size
    kanten, maske = bewegung_bild(bild)
    if z.get("kennung") != kennung:
        kanten.save(P().ordner / WACKEL_ANKER)
        maske.save(P().ordner / WACKEL_ANKER_MASKE)
        z = {"kennung": kennung, "seit": zeit.isoformat()}
        if marke:
            z["marke"] = [marke["mitte"][0] / w, marke["mitte"][1] / h]
        json_schreiben(P().ordner / "wackeln.json", z)
        return 0.0, 0.0
    if marke and z.get("marke"):
        return round(marke["mitte"][0] / w - z["marke"][0], 4), round(marke["mitte"][1] / h - z["marke"][1], 4)
    try:
        ref = Image.open(P().ordner / WACKEL_ANKER).convert("L")
        ref_m = Image.open(P().ordner / WACKEL_ANKER_MASKE).convert("L")
    except OSError:
        z["kennung"] = ""
        json_schreiben(P().ordner / "wackeln.json", z)
        return 0.0, 0.0
    dx, dy, best, null, anteil = bewegung_vergleich(ref, ref_m, kanten, maske)
    if anteil < BEWEGUNG_MIN_FLAECHE or null >= 1e9:
        return 0.0, 0.0
    fx, fy = round(dx / BEWEGUNG_GROESSE[0], 4), round(dy / BEWEGUNG_GROESSE[1], 4)
    if max(abs(dx), abs(dy)) >= WACKEL_GRENZE and not z.get("am_rand"):
        melde(f"Halterung wackelt: Bild um {fx * 100:+.0f} % / {fy * 100:+.0f} % gegenüber dem Anker verrutscht – "
              "mehr kann FloraSpec nicht ausgleichen (Kamera umhängen oder fester anbringen)")
        z["am_rand"] = True
        json_schreiben(P().ordner / "wackeln.json", z)
    if marke and not z.get("marke"):         # Marke erst jetzt im Bild: ab hier sie als Anker (auf den Anker umgerechnet)
        z["marke"] = [marke["mitte"][0] / w - fx, marke["mitte"][1] / h - fy]
        json_schreiben(P().ordner / "wackeln.json", z)
    return fx, fy


def marke_zaehlen(cfg, zeit, marke):
    """Nach jedem hellen Foto (live): Marke eingeschaltet, aber länger nicht gefunden → Warnung; wieder da → erledigt."""
    if not cfg.get("bezugsmarke"):
        return
    pfad = P().ordner / "marke.json"
    z = json_lesen(pfad, {})
    if marke:
        if z.get("fehlt_seit"):
            json_schreiben(pfad, {})
            if z.get("gewarnt"):
                warnungen_erledigen(lambda w: w.get("schluessel") == "warn.marke_fehlt", "Marke wieder gefunden")
        return
    if not z.get("fehlt_seit"):
        json_schreiben(pfad, {"fehlt_seit": zeit.isoformat()})
        return
    seit = datetime.fromisoformat(z["fehlt_seit"])
    if not z.get("gewarnt") and zeit - seit >= timedelta(hours=MARKE_FEHLT_STD):
        z["gewarnt"] = True
        json_schreiben(pfad, z)
        warnen("einmessen", "warn.marke_fehlt", {"seit": f"{seit:%H:%M}"})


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


def marke_zeichnen_overlay(jpeg, bild):
    """Erkannte Bezugsmarke ins Overlay zeichnen (Ringe um die Punkte, L-Linien). Nicht gefunden: unverändert."""
    m = marke_finden(bild)
    if not m:
        return jpeg
    from PIL import ImageDraw
    erg = Image.open(io.BytesIO(jpeg)).convert("RGB")
    sx, sy = erg.width / bild.width, erg.height / bild.height
    d = ImageDraw.Draw(erg)
    pk = [(x * sx, y * sy) for x, y in m["punkte"]]
    farbe = (255, 170, 0) if m["schief"] else (0, 230, 255)
    a, b, c = pk                            # Kartenrand aus den Punkten hochgerechnet
    u, v = (b[0] - a[0], b[1] - a[1]), (c[0] - a[0], c[1] - a[1])
    r_ = MARKE_RAND / MARKE_ARM
    ecken = [(a[0] + u[0] * s + v[0] * t, a[1] + u[1] * s + v[1] * t)
             for s, t in ((-r_, -r_), (1 + r_, -r_), (1 + r_, 1 + r_), (-r_, 1 + r_))]
    d.line(ecken + ecken[:1], fill=(0, 0, 0), width=5)
    d.line(ecken + ecken[:1], fill=farbe, width=2)
    for q in pk[1:]:
        d.line([pk[0], q], fill=(0, 0, 0), width=5)
        d.line([pk[0], q], fill=farbe, width=2)
    r = m["punkt_px"] * sx / 2 + 5
    for x, y in pk:
        d.ellipse([x - r - 1, y - r - 1, x + r + 1, y + r + 1], outline=(0, 0, 0), width=5)
        d.ellipse([x - r, y - r, x + r, y + r], outline=farbe, width=3)
    puffer = io.BytesIO()
    erg.save(puffer, "JPEG", quality=85)
    return puffer.getvalue()


def marke_status_html(cfg):
    """Zeile unter dem Schalter: wird die Marke auf dem letzten Foto gefunden, wie groß, gerade?"""
    messungen = lese_messungen()
    letzte = next((m for m in reversed(messungen) if m["gemessen"] == "1"), None)
    if not letzte or not (P().fotos / letzte["datei"]).exists():
        return ""
    try:
        m = marke_finden(Image.open(P().fotos / letzte["datei"]).convert("RGB"))
    except OSError:
        return ""
    zeit = letzte["zeit"][11:16]
    if not m:
        return f'<div class="klein">🔍 {T("marke.nicht_gefunden", zeit=zeit)}</div>'
    teile = [T("marke.gefunden", zeit=zeit, px=f"{m['groesse']:.0f}", punkt=f"{m['punkt_px']:.0f}")]
    if m["groesse"] < MARKE_KLEIN_PX:
        teile.append(T("marke.klein"))
    if m["schief"]:
        teile.append(T("marke.schief"))
    q = urllib.parse.quote(letzte["datei"])
    return (f'<div class="klein">✅ {" ".join(teile)} <a href="/overlay?f={q}" target="_blank">{T("marke.overlay")}</a></div>')


MARKE_VARIANTEN = (("schwarz", "#000000"), ("gruen", "#006b2d"), ("blau", "#0f2896"), ("rot", "#dc1e1e"))
MARKE_GROESSEN = (30, 40, 50)
# Erkennung je Lichtart (Simulation mit echten Fotos, siehe floraspec_kern/marke.py): ✓ geht, ✗ geht nicht
MARKE_LICHT = (("weiss", "✓✓✓✓"), ("warm", "✓✓✓✓"), ("lila", "✓✓✓✓"), ("hps", "✓✓✓✓"),
               ("rot", "✓✓✓✗"), ("blau", "✓✓✗✓"))


def seite_bezugsmarke():
    """Druckvorlage mit Erklärung: Varianten je Licht, Größen, Tipps (wasserfest, fest, gerade)."""
    e = html.escape
    kopf = "".join(f'<th>{T("marke.farbe." + v)}</th>' for v, _ in MARKE_VARIANTEN)
    zeilen = "".join(f'<tr><td>{T("marke.licht." + l)}</td>'
                     + "".join(f'<td style="text-align:center">{z}</td>' for z in werte) + "</tr>"
                     for l, werte in MARKE_LICHT)
    tabelle = f'<table class="marke-tab"><tr><th>{T("marke.licht_spalte")}</th>{kopf}</tr>{zeilen}</table>'
    boegen = []
    for v, farbe in MARKE_VARIANTEN:
        karten = "".join(f'<div class="marke-karte">{marke_svg(s, farbe)}<div class="klein">{s // 10} cm</div></div>'
                         for s in MARKE_GROESSEN for _ in range(2))
        boegen.append(f'<div class="karte marke-bogen"><h3 style="margin-top:0">{T("marke.farbe." + v)} – '
                      f'{e(T("marke.fuer." + v))}</h3><div class="marke-reihe">{karten}</div></div>')
    stil = ('<style>.marke-tab{border-collapse:collapse;margin:8px 0}.marke-tab td,.marke-tab th{border-bottom:1px solid var(--linie);'
            'padding:4px 10px;text-align:left}.marke-reihe{display:flex;flex-wrap:wrap;gap:6mm;align-items:flex-end}'
            '.marke-karte{text-align:center}.marke-karte svg{display:block;background:#fff}'
            '@media print{body *{visibility:hidden}.marke-druck,.marke-druck *{visibility:visible}'
            '.marke-druck{position:absolute;left:0;top:0;width:100%}.marke-bogen{break-inside:avoid;border:none;box-shadow:none;'
            'background:#fff;color:#000}.kein-druck{display:none}}</style>')
    inhalt = (f'<div class="karte"><h2 style="margin-top:0">🎯 {T("marke.titel")}</h2>{T("marke.intro")}'
              f'<h3>{T("marke.groesse_titel")}</h3>{T("marke.groesse_text")}'
              f'<h3>{T("marke.licht_titel")}</h3>{T("marke.licht_text")}{tabelle}'
              f'<h3>{T("marke.tipps_titel")}</h3>{T("marke.tipps")}'
              f'<p class="kein-druck"><button type="button" onclick="window.print()">🖨 {T("marke.drucken")}</button></p></div>'
              f'<div class="marke-druck">{"".join(boegen)}</div>' + stil)
    return seite(T("marke.titel"), inhalt, aktiv="faq")


# Adressen (bausteine/einhaengen.py)
route("GET", "/bezugsmarke", lambda a: seite_bezugsmarke(), ALLE)
