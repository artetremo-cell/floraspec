# Baustein von FloraSpec: Übersicht: Hinweise, Diagramme, Pflanzen-Chips, Startseite, Alle Kameras.
# Kein eigenständiges Modul: floraspec.py lädt alle Bausteine der Reihe nach in einen gemeinsamen
# Namensraum (wie früher die eine große Datei). Reihenfolge und Übersicht: bausteine/README.md

def kamera_modus(kam):
    token = _aktuell.set(kam)
    try:
        return lade_config().get("modus", "pflanzen")
    finally:
        _aktuell.reset(token)


def log_seit_start(cfg):
    """Protokollzeilen dieser Kamera ab dem Start des laufenden Grows (ohne Zeilen des vorigen Grows)."""
    start = (cfg.get("grow_start") or "").replace("T", " ") if cfg.get("grow_laeuft") else ""
    return [z for z in P().log if not start or z[:19] >= start[:19]]


def kamera_symbol(kam):
    """📷 Growcam, 📹 Freecam, 🪰 Trackercam."""
    c = mit_kamera(kam, lade_config)
    return "🪰" if tracker_an(c) else "📹" if c.get("modus") == "frei" else "📷"


def kamera_name(kam):
    """Name einer Kamera, auch wenn gerade eine andere (oder keine) gewählt ist."""
    token = _aktuell.set(kam)
    try:
        return lade_config()["name"]
    except Exception:
        return kam.id
    finally:
        _aktuell.reset(token)


def ausfall_hinweis():
    ausfall = kamera_ausfall()
    if not ausfall:
        return ""
    seit, minuten, fehler = ausfall
    c = lade_config()
    dauer = T("zeit.stunden", n=f"{minuten / 60:.1f}") if minuten >= 120 else T("zeit.minuten", n=f"{minuten:.0f}")
    kurl = html.escape(c["kamera_url"])
    return f"""<div class="karte" style="border:3px solid var(--gefahr)">
<h3 style="margin-top:0">{T("ausfall.titel", seit=f"{seit:%d.%m. %H:%M}", dauer=dauer)}{hilfe_knopf("kamera_weg")}</h3>
<p>{T("ausfall.text")}</p>
<p>{T("ausfall.pruefen", link=f'<code>{kurl}</code>')}</p>
<p class="klein">{T("ausfall.fehler")} {html.escape(fehler)}</p></div>"""


def leer_hinweis():
    """Platz ohne Kamera (sie wurde einem anderen Platz gegeben): Kamera hierher holen."""
    if lade_config()["kamera_url"] or not modul_an("kamera"):
        return ""
    ohne = not lese_messungen()            # noch nie eine Kamera: Grow bewusst ohne Kamera angelegt
    return f"""<div class="karte" style="border:3px solid var(--akzent)">
<h3 style="margin-top:0">{T("zuordnen.leer_titel")}</h3><p>{T("zuordnen.ohne_text") if ohne else T("zuordnen.leer_text")}</p>
<p><a href="/kamera_verwalten?kamera={urllib.parse.quote(P().id)}"><button type="button">🔀 {T("zuordnen.holen_titel")}</button></a></p></div>"""


def grow_hinweis():
    """Hinweis oben: kein Grow, Einrichtung fast fertig oder Lichtplan fehlt."""
    c = lade_config()
    if not c["kamera_url"] and modul_an("kamera"):
        return leer_hinweis()
    if c["grow_laeuft"]:
        if licht_plan(c) or c.get("licht_art", "kunstlicht") != "kunstlicht":
            return ""
        return f"""<div class="karte" style="border:3px solid #e69500">
<h3 style="margin-top:0">{T("hinweis.lichtplan.titel")}</h3>
<p>{T("hinweis.lichtplan.text")}</p></div>"""
    if c["einrichtung"] and modul_an("kamera"):
        return f"""<div class="karte" style="border:3px solid var(--akzent)">
<h3 style="margin-top:0">{T("hinweis.markieren.titel")}</h3>
<p>{T("hinweis.markieren.text")}</p><p><a href="/ausrichten"><button type="button">{T("hinweis.markieren.knopf")}</button></a></p></div>"""
    verwalten = f"/kamera_verwalten?kamera={urllib.parse.quote(P().id)}"
    return f"""<div class="karte" style="border:3px solid var(--akzent)">
<h3 style="margin-top:0">{T("hinweis.kein_grow.titel")}</h3>
<p>{T("hinweis.kein_grow.text")}</p>
<p><a href="/einrichten"><button type="button">{T("hinweis.kein_grow.knopf")}</button></a>
<a href="{verwalten}"><button type="button">🔀 {T("zuordnen.frei_knopf")}</button></a></p></div>"""


def neu_messen_hinweis():
    """Solange „Alle Fotos neu messen“ läuft: Fortschritt zeigen (alte und neue Werte sind bis dahin gemischt)."""
    stand = P().rechnet_stand
    if not stand:
        return ""
    return (f'<div class="karte" style="border:3px solid var(--akzent)"><p>🔁 <b>{T("neu_messen.laeuft", fertig=stand[0], gesamt=stand[1])}</b> '
            f'<span class="klein">{T("neu_messen.laeuft_text")}</span></p></div>')


def pause_hinweis():
    pause = pause_info()
    if not pause:
        return ""
    karte = haken_html("pause_karte", pause)    # z. B. Beschneiden (Modul beschnitt)
    if karte:
        return karte
    if not modul_an("kamera"):
        return ""
    seit = datetime.fromisoformat(pause["seit"])
    ende = datetime.fromisoformat(pause.get("eingebunden") or pause["seit"]) + timedelta(minutes=PAUSE_MAX_MIN)
    if pause.get("tausch"):
        titel = T("pause.tausch_titel", seit=f"{seit:%H:%M}")
        text = (f'<p>{T("pause.tausch_text")}</p><p>'
                + (f'<a href="/usb?kamera={html.escape(P().id)}"><button type="button">🔌 {T("pause.tausch_usb")}</button></a> '
                   if modul_an("einbinden") else "")
                + f'<a href="/kamera_verwalten?kamera={urllib.parse.quote(P().id)}">'
                f'<button type="button">🔀 {T("zuordnen.holen_titel")}</button></a></p>')
        auto = T("pause.automatisch", ende=f"{ende:%H:%M}") if pause.get("eingebunden") else T("pause.tausch_wartet")
    else:
        titel = T("pause.titel", seit=f"{seit:%H:%M}")
        text = f'<p>{T("pause.text", n=SERIE)}</p>'
        auto = T("pause.automatisch", ende=f"{ende:%H:%M}")
    return f"""<div class="karte" style="border:3px solid var(--gefahr)">
<h3 style="margin-top:0">{titel}{hilfe_knopf("umhaengen")}</h3>
{text}{live_html()}
<p><a href="/ausrichten"><button type="button">{T("pause.fertig")}</button></a></p>
<form method="post" action="/umhaengen/abbrechen" style="margin:0"
 onsubmit="return confirm({html.escape(json.dumps(T("pause.abbrechen_frage")))})">
<button class="gefahr">{T("pause.abbrechen")}</button>
<span class="klein">{auto}</span></form>
</div>"""


def svg_diagramme(tage, messungen, infos=()):
    """Blattfläche aller Pflanzen zusammen (Messpunkte + Tagesmedian) und Wachstum/Tag."""
    punkte = [(datetime.fromisoformat(m["zeit"]), m["wert"]) for m in messungen if m["zaehlt"]]
    if not punkte:
        return f"<p>{T('start.keine_messungen')}</p>"
    serie_ = {"name": "", "farbe": "var(--akzent)", "punkt": "var(--punkt)", "punkte": punkte, "tage": tage}
    return svg_flaeche([serie_], infos, T("diagramm.blattflaeche"), lade_beschnitte()) + svg_wachstum(tage)


def svg_flaeche(serien, infos, titel, schnitte=()):
    """Liniendiagramm über die Zeit: Punkte = Einzelfotos, Linie = Tagesmedian, je Serie eine Farbe."""
    W, H, L, R, O, U = 1060, 260, 55, 15, 15, 30
    pw, ph = W - L - R, H - O - U
    alle = [p for s in serien for p in s["punkte"]]
    if not alle:
        return ""
    t0, t1 = min(p[0] for p in alle), max(p[0] for p in alle)
    span = max(1, (t1 - t0).total_seconds())
    ymax = max(p[1] for p in alle) * 1.1 or 1

    def X(t):
        return L + (t - t0).total_seconds() / span * pw

    def Y(v):
        return O + ph - v / ymax * ph

    teile = [f'<svg viewBox="0 0 {W} {H}" width="100%" style="font-size:11px">']
    for k in range(5):
        v = ymax * k / 4
        teile.append(f'<line x1="{L}" x2="{W-R}" y1="{Y(v):.1f}" y2="{Y(v):.1f}" style="stroke:var(--linie)"/>'
                     f'<text x="{L-6}" y="{Y(v)+4:.1f}" text-anchor="end" class="leise">{v:.1f}%</text>')
    for info in infos[1:]:      # Kamera umgehängt: gestrichelte Linie
        x = X(datetime.fromisoformat(info["seit"]))
        if L <= x <= W - R:
            notiz = " – " + html.escape(info["notiz"]) if info["notiz"] else ""
            teile.append(f'<line x1="{x:.1f}" x2="{x:.1f}" y1="{O}" y2="{O+ph}" style="stroke:var(--leise)" '
                         f'stroke-dasharray="4 4"><title>{T("diagramm.umgehaengt")} {info["seit"].replace("T", " ")}'
                         f'{notiz}</title></line>'
                         + (f'<text x="{x+4:.1f}" y="{O+12}" class="leise">📷 {info["nr"]}</text>' if x < W - R - 40 else
                            f'<text x="{x-4:.1f}" y="{O+12}" text-anchor="end" class="leise">📷 {info["nr"]}</text>'))
    for b in schnitte:          # beschnitten: gepunktete Linie
        x = X(datetime.fromisoformat(b["ende"]))
        if L <= x <= W - R:
            notiz = " – " + html.escape(b["notiz"]) if b.get("notiz") else ""
            teile.append(f'<line x1="{x:.1f}" x2="{x:.1f}" y1="{O}" y2="{O+ph}" style="stroke:var(--plus)" '
                         f'stroke-dasharray="2 3"><title>{T("diagramm.beschnitten")} {b["ende"][:16].replace("T", " ")}'
                         f'{notiz}</title></line>'
                         + (f'<text x="{x+4:.1f}" y="{O+26}" class="leise">✂️</text>' if x < W - R - 40 else
                            f'<text x="{x-4:.1f}" y="{O+26}" text-anchor="end" class="leise">✂️</text>'))
    for s in serien:
        for t, v in s["punkte"]:
            teile.append(f'<circle cx="{X(t):.1f}" cy="{Y(v):.1f}" r="2" style="fill:{s["punkt"]}"/>')
        med = [(datetime.fromisoformat(t["tag"] + "T12:00:00"), t["flaeche"]) for t in s["tage"]]
        if len(med) > 1:
            teile.append(f'<polyline fill="none" style="stroke:{s["farbe"]}" stroke-width="2.5" points="' +
                         " ".join(f"{X(t):.1f},{Y(v):.1f}" for t, v in med) + '"/>')
    tage = sorted({t["tag"] for s in serien for t in s["tage"]})
    for tag in tage[::max(1, len(tage) // 12)]:
        x = X(datetime.fromisoformat(tag + "T12:00:00"))
        if L <= x <= W - R:
            teile.append(f'<text x="{x:.1f}" y="{H-8}" text-anchor="middle" class="leise">{tag[5:]}</text>')
    legende = "".join(f'<tspan style="fill:{s["farbe"]}"> ● {html.escape(s["name"])}</tspan>' for s in serien if s["name"])
    beschriftung = (T("diagramm.legende_umgehaengt", titel=titel) if len(infos) > 1
                    else T("diagramm.legende", titel=titel))
    teile.append(f'<text x="{L}" y="{O-3}" class="leise">{beschriftung}{legende}</text></svg>')
    return "".join(teile)


def svg_wachstum(tage):
    """Wachstum pro Tag als Balken."""
    W, H, L, R, O, U = 1060, 260, 55, 15, 15, 30
    ph, pw = H - O - U, W - L - R
    wt = [t for t in tage if t["wachstum"] is not None]
    if not wt:
        return ""
    oben = max(0, max(t["wachstum"] for t in wt)) * 1.15
    unten = min(0, min(t["wachstum"] for t in wt)) * 1.15
    bereich = (oben - unten) or 1
    null = O + oben / bereich * ph
    bw = pw / len(wt)
    teile = [f'<svg viewBox="0 0 {W} {H}" width="100%" style="font-size:11px">',
             f'<line x1="{L}" x2="{W-R}" y1="{null:.1f}" y2="{null:.1f}" style="stroke:var(--achse)"/>']
    for v in (oben, unten):
        if v:
            y = null - v / bereich * ph
            teile.append(f'<text x="{L-6}" y="{y+4:.1f}" text-anchor="end" class="leise">{v:+.0f}%</text>')
    for i, t in enumerate(wt):
        h_ = t["wachstum"] / bereich * ph
        x = L + i * bw + bw * 0.15
        farbe = "var(--balken)" if h_ >= 0 else "var(--balken-neg)"
        teile.append(f'<rect x="{x:.1f}" y="{min(null, null-h_):.1f}" width="{bw*0.7:.1f}" '
                     f'height="{abs(h_):.1f}" style="fill:{farbe}"><title>{t["tag"]}: {t["wachstum"]:+.1f} %</title></rect>')
        if len(wt) <= 31:
            teile.append(f'<text x="{x+bw*0.35:.1f}" y="{(null-h_-4) if h_>=0 else (null-h_+12):.1f}" '
                         f'text-anchor="middle" class="text">{t["wachstum"]:+.0f}</text>')
        if i % max(1, len(wt) // 12) == 0:
            teile.append(f'<text x="{x+bw*0.35:.1f}" y="{H-8}" text-anchor="middle" class="leise">{t["tag"][5:]}</text>')
    teile.append(f'<text x="{L}" y="{O-3}" class="leise">{T("diagramm.wachstum")}</text></svg>')
    return "".join(teile)


def licht_jetzt(cfg, jetzt=None):
    """Kurzer Text, ob gerade Licht ist – nach dem Lichtplan."""
    plan = licht_plan(cfg)
    if not plan:
        art = cfg.get("licht_art", "kunstlicht")
        s = sonnenzeiten(cfg)
        if s is not None:
            return "☀ " + sonne_text(s)
        return {"tageslicht": T("licht.jetzt_tageslicht"), "beides": T("licht.jetzt_beides")}.get(art, T("licht.fehlt"))
    an, aus = plan
    if an == aus:
        return T("licht.dauer")
    jetzt = jetzt or datetime.now()
    m = jetzt.hour * 60 + jetzt.minute
    z = lambda v: f"{v // 60:02d}:{v % 60:02d}"
    hell = an <= m < aus if an < aus else (m >= an or m < aus)
    return T("licht.ist_an", aus=z(aus)) if hell else T("licht.ist_aus", an=z(an))


def grow_startdatum(cfg, start):
    """Tag 1: frühestes aus Grow-Start, Keimung der Pflanzen und Startdatum aus dem Einrichtungs-Assistenten."""
    d = grow_beginn(cfg.get("pflanzen") or [], start)[0]
    try:
        frueher = date.fromisoformat(cfg.get("grow_beginn") or "")
        d = min(d, frueher) if d else frueher
    except ValueError:
        pass
    return d


def grow_tag(cfg, messungen):
    """(Tag-Nummer, Startdatum) des laufenden Grows, Tag 1 = Starttag (bzw. Tag der Aussaat)."""
    start = cfg.get("grow_start") or (messungen[0]["zeit"] if messungen else "")
    d = grow_startdatum(cfg, start)
    if not d:
        return None, None
    return (date.today() - d).days + 1, d


def pflanzen_chips(cfg, messungen, tage, mini=False):
    """Namensschilder der Pflanzen in ihrer Farbe, mit Blattfläche und Wachstum von heute."""
    n = len(cfg["pflanzen"])
    if n == 1:
        h = tage[-1] if tage and tage[-1]["laeuft"] else None
        werte = [(cfg["pflanzen"][0]["name"], pflanzen_farbe(1), h, "")]
    else:
        werte = []
        for name, farbe, t, st, art in pflanzen_status(cfg, messungen):
            h = t[-1] if t and t[-1]["laeuft"] else None
            werte.append((name, farbe, h, "" if art == "einzeln" else st))
    teile = []
    for i, (name, farbe, h, st) in enumerate(werte):
        hk = herkunft_text(cfg["pflanzen"][i].get("herkunft", ""))
        if hk:
            name = f"{name} · {hk}"
        zeile = html.escape(sorte_text(cfg["pflanzen"][i])) + "<br>"
        zeile += (f'{h["flaeche"]:.2f} % · {pct(h["wachstum"])}' if h else T("chip.kein_wert"))
        if st:
            zeile += f'<br>{html.escape(st)}'
        teile.append(f'<div class="chip" style="--f:{farbe}"><b>🌱 {html.escape(name)}</b>'
                     f'<span class="klein">{zeile}</span></div>')
    return f'<div class="chips{" mini" if mini else ""}">{"".join(teile)}</div>'


def herkunft_text(h, leer=False):
    """„🌰 Samen“, „✂️ Steckling“ – keine Angabe: "" (bzw. „–“ in der Auswahl)."""
    if h == "samen":
        return T("herkunft.samen")
    if h == "steckling":
        return T("herkunft.steckling")
    return T("herkunft.leer") if leer else ""


def ist_cannabis(art):
    return (art or ART_STANDARD).strip().lower() in CANNABIS_NAMEN


def typ_text(typ, leer=False):
    if typ == "photo":
        return T("typ.photo")
    if typ == "auto":
        return T("typ.auto")
    return T("typ.leer") if leer else ""


def sorte_text(pflanze):
    """„Tomate · San Marzano“, bei Cannabis mit Typ „Cannabis (Autoflower) · …“ – ohne eingetragene Art nur die Sorte."""
    art = pflanze.get("art") or ART_STANDARD
    typ = typ_text(pflanze.get("typ", "")) if ist_cannabis(art) else ""
    return " · ".join(filter(None, (f"{art} ({typ})" if typ else art, pflanze.get("sorte", ""))))


def keim_datum(pflanzen):
    """Frühestes Saatdatum der Samen-Pflanzen (date) oder None."""
    daten = []
    for p in pflanzen:
        if p.get("herkunft") == "samen" and p.get("keimung"):
            try:
                daten.append(date.fromisoformat(p["keimung"]))
            except ValueError:
                pass
    return min(daten) if daten else None


def grow_beginn(pflanzen, kamera_start):
    """(Grow-Beginn, Kamera-Beginn) als date. Vorgekeimte Samen verschieben den Beginn nach vorn;
    die Tage dazwischen sind die Keimphase (außerhalb der Kamera)."""
    try:
        kamera = datetime.fromisoformat(kamera_start).date() if kamera_start else None
    except ValueError:
        kamera = None
    keim = keim_datum(pflanzen)
    beginn = min(x for x in (kamera, keim) if x) if (kamera or keim) else None
    return beginn, kamera


def standort_text(cfg):
    """z. B. „🏠 Innen · 💡 Kunstlicht“."""
    s = {"aussen": T("anzeige.aussen"), "gewaechshaus": T("anzeige.gewaechshaus")}.get(cfg.get("standort"), T("anzeige.innen"))
    art = cfg.get("licht_art") or "kunstlicht"
    a = {"tageslicht": T("anzeige.tageslicht"), "beides": T("anzeige.beides")}.get(art, T("anzeige.kunstlicht"))
    return f"{s} · {a}"


def lampe_text(cfg):
    if cfg.get("lampe") and cfg.get("licht_art") != "tageslicht":
        return T("anzeige.lampe", lampe=cfg["lampe"])
    return ""


def wachstum_titel(tag):
    """„Wachstum heute“ – oder das Datum, wenn heute noch kein Wert da ist (z. B. Kamera aus)."""
    if not tag or tag["laeuft"]:
        return T("start.wachstum_heute")
    return T("start.wachstum_am", datum=f"{tag['tag'][8:10]}.{tag['tag'][5:7]}.")


def pct(v):
    if v is None:
        return "–"
    return f'<span class="{"plus" if v >= 0 else "minus"}">{v:+.1f} %</span>'


def pflanzen_status(cfg, messungen):
    """Je Pflanze: (Name, Farbe, Tageswerte, Status-Text, Art) – Status aus dem letzten hellen Foto.
    Art: "keine" (noch keine Messung), "verbunden", "fehlt" (Markierung findet nichts), "einzeln"."""
    letzte = next((m for m in reversed(messungen) if m["zaehlt"]), None)
    gruppen = [g.split("+") for g in (letzte or {}).get("verbunden", "").split(",") if g]
    namen = [p["name"] for p in cfg["pflanzen"]]
    erg = []
    for i, name in enumerate(namen):
        nr = str(i + 1)
        gruppe = next((g for g in gruppen if nr in g), None)
        if letzte is None:
            art, status = "keine", T("status.keine_messung")
        elif gruppe:
            art = "verbunden"
            andere = [namen[int(g) - 1] for g in gruppe if g != nr]
            status = (T("status.verbunden", mit=T("wort.und").join(andere)) if len(andere) <= 3
                      else T("status.verbunden_viele", n=len(andere)))
        elif i >= len(letzte["werte"]) or letzte["werte"][i] is None:
            art, status = "fehlt", T("status.nicht_gefunden")
        else:
            art, status = "einzeln", T("status.einzeln")
        erg.append((name, pflanzen_farbe(i + 1), tageswerte(messungen, pflanzen_wert(i), pflanzen_faktor(i)), status, art))
    return erg


def seite_start(tag=""):
    cfg = lade_config()
    if cfg.get("modus") == "frei":
        return frei_start(tag)
    if ansicht_einfach():
        return seite_start_einfach()
    messungen = lese_messungen()
    if not cfg["grow_laeuft"] and not messungen:
        grows = fruehere_grows()
        return seite(T("seite.uebersicht"), f'<div class="karte"><p>{T("start.leer")}</p>'
                     + (f'<p class="klein">{T("start.fruehere", n=len(grows))}</p>' if grows else "")
                     + '</div>' + netz_status(), aktiv="start")
    infos = korrigiere(messungen)
    tage = tageswerte(messungen)
    umgehaengt = {i["seit"][:10] for i in infos[1:]}
    beschnitten = {b["ende"][:10] for b in lade_beschnitte()}
    letzte = messungen[-1] if messungen else None
    heute = tage[-1] if tage else None
    n = len(cfg["pflanzen"])
    schnitt, gesamt = durchschnitt(tage)
    zusammen = T("start.alle_zusammen") if n > 1 else ""

    if heute and len(tage) == 1:
        unter = T("start.erster_tag")
    elif heute and heute["laeuft"]:
        unter = T("start.vorlaeufig")
    else:
        unter = T("start.tagesmedian")
    kacheln = [
        (wachstum_titel(heute) + zusammen, pct(heute["wachstum"]) if heute else "–",
         unter + (" " + T("start.fotos_anzahl", n=heute["anzahl"]) if heute else "")),
        (T("start.schnitt"), pct(schnitt), T("start.seit", tag=tage[0]["tag"]) if len(tage) > 1 else T("start.ab_zwei_tagen")),
        (T("start.gesamt"), pct(gesamt), T("start.seit_beginn") if len(tage) > 1 else T("start.ab_zwei_tagen")),
        (T("start.blattflaeche") + zusammen, f"{heute['flaeche']:.2f} %" if heute else "–",
         T("start.umgerechnet", nr=len(infos)) if len(infos) > 1 else T("start.anteil")),
    ]
    symbole = ["📈", "📅", "🏁", "🍃"]
    k_teile = {i: f'<div class="kachel"><div class="titel">{s} {a}</div><div class="zahl">{b}</div><div class="klein">{c}</div></div>'
               for i, s, (a, b, c) in zip(("wachstum", "schnitt", "gesamt", "flaeche"), symbole, kacheln)}
    tag, seit = grow_tag(cfg, messungen)
    infos_k = {}
    if tag:
        infos_k["tag"] = T("start.tag", tag=tag, seit=f"{seit:%d.%m.%Y}")
    beginn, kamera = grow_beginn(cfg["pflanzen"], cfg.get("grow_start") or (messungen[0]["zeit"] if messungen else ""))
    keim_tage = (kamera - beginn).days if beginn and kamera else 0
    if keim_tage > 0:
        infos_k["keimphase"] = T("start.keimphase", n=keim_tage)
    infos_k["standort"] = standort_text(cfg)
    if lampe_text(cfg):
        infos_k["lampe"] = lampe_text(cfg)
    if not cfg["grow_laeuft"]:
        infos_k["licht"] = T("start.kein_grow_aktiv")
    elif licht_plan(cfg) or sonnenzeiten(cfg) is not None or cfg.get("licht_art", "kunstlicht") == "kunstlicht":
        infos_k["licht"] = licht_jetzt(cfg)      # Tageslicht ohne Lichtplan steht schon beim Standort
    infos_k["intervall"] = T("start.intervall", n=cfg["intervall_minuten"])
    if letzte:
        infos_k["letztes_foto"] = T("start.letztes_foto_um", zeit=letzte["zeit"][11:16])
    vorschau = (f'<img src="/foto?f={urllib.parse.quote(letzte["datei"])}" alt="">' if letzte else "")
    grow_name = html.escape(cfg["grow_name"]) or (T("start.mein_grow") if n == 1 else T("start.n_pflanzen", n=n))
    held = f"""<div class="held"><div class="text">
<div class="oben">📷 {html.escape(cfg["name"])} · {T("start.grow") if cfg["grow_laeuft"] else T("start.grow_abgeschlossen")}</div>
<h2>{grow_name}{hilfe_knopf("uebersicht")} {ub_knopf()}</h2>
{ub_anordnen("infos", {i: f'<span class="info">{html.escape(t)}</span>' for i, t in infos_k.items()}, "infos infos-liste", "span")}
{pflanzen_chips(cfg, messungen, tage)}</div>{vorschau}</div>"""

    pflanzen_html = ""
    if n > 1:
        status = pflanzen_status(cfg, messungen)
        zeilen_p = ""
        serien = []
        for i, (name, farbe, tage_p, st, art) in enumerate(status):
            h = tage_p[-1] if tage_p and tage_p[-1]["laeuft"] else None
            s_p, _ = durchschnitt(tage_p)
            fl = "%.2f %%" % h["flaeche"] if h else "–"
            hk = herkunft_text(cfg["pflanzen"][i].get("herkunft", ""))
            zeilen_p += (f'<tr><td><span style="color:{farbe}">●</span> {i + 1}. {html.escape(name)}'
                         f'{" <span class=klein>" + hk + "</span>" if hk else ""}'
                         f'<br><span class="klein">{html.escape(sorte_text(cfg["pflanzen"][i]))}</span></td>'
                         f'<td>{fl}</td><td>{pct(h["wachstum"]) if h else "–"}</td>'
                         f'<td>{pct(s_p)}</td><td class="klein">{html.escape(st)}</td></tr>')
            punkte_p = [(datetime.fromisoformat(m["zeit"]), m["werte"][i]) for m in messungen
                        if m["zaehlt"] and i < len(m["werte"]) and m["werte"][i] is not None]
            serien.append({"name": name, "farbe": farbe, "punkt": farbe, "punkte": punkte_p, "tage": tage_p})
        verbunden = any(art == "verbunden" for *_, art in status)
        pflanzen_html = f"""<div class="karte"><h3 style="margin-top:0">{T("start.einzeln.titel")}{hilfe_knopf("werte")}</h3>
<table><tr><th>{T("start.einzeln.pflanze")}</th><th>{T("start.einzeln.flaeche")}</th><th>{T("start.einzeln.wachstum")}</th><th>{T("start.schnitt")}</th><th>{T("start.einzeln.status")}</th></tr>{zeilen_p}</table>
{f'<p class="klein">{T("start.einzeln.verbunden")}</p>' if verbunden else ''}
{svg_flaeche(serien, infos, T("diagramm.je_pflanze"), lade_beschnitte())}</div>"""

    zeilen = "".join(
        f'<tr><td>{t["tag"]}{" " + T("start.laeuft") if t["laeuft"] else ""}{" 📷" if t["tag"] in umgehaengt else ""}{" ✂️" if t["tag"] in beschnitten else ""}</td><td>{t["flaeche"]:.2f} %</td><td>{pct(t["wachstum"])}</td>'
        f'<td>{t["anzahl"]}</td></tr>' for t in reversed(tage))
    if keim_tage > 0:
        erster = date.fromisoformat(tage[0]["tag"]) if tage else kamera
        for i in range((erster - beginn).days - 1, -1, -1):
            d = beginn + timedelta(days=i)
            zeilen += (f'<tr style="color:var(--leise)"><td>{d.isoformat()}</td>'
                       f'<td colspan="3">{T("start.keimphase_zeile") if d < kamera else "–"}</td></tr>')
    foto = ""
    if letzte:
        q = urllib.parse.quote(letzte["datei"])
        aus = letzte["ausgeschlossen"]
        legende = T("start.legende_mehrere") if n > 1 else T("start.legende_eine")
        foto = (f'<div class="zwei"><div><div class="klein">{T("start.letztes_foto", zeit=letzte["zeit"].replace("T", " "), hell=letzte["helligkeit"])}'
                f'{" – <b>" + T("start.nicht_gewertet") + "</b>" if aus else ""}</div>'
                f'<img class="foto" src="/foto?f={q}"></div>'
                f'<div><div class="klein">{legende}</div>'
                f'<img class="foto" src="/overlay?f={q}"></div></div>'
                f'<form method="post" action="/werten" style="margin:8px 0 0">'
                f'<input type="hidden" name="zeit" value="{html.escape(letzte["zeit"])}">'
                f'<input type="hidden" name="werten" value="{1 if aus else 0}">'
                f'<button class="{"" if aus else "gefahr"}" title="{T("start.nicht_werten_hilfe")}">'
                f'{T("start.wieder_werten") if aus else T("start.nicht_werten")}</button></form>')
    knoepfe = ""
    if cfg["grow_laeuft"] and modul_an("kamera"):
        foto_knoepfe = f"""<form method="post" action="/jetzt" style="margin:0"><button>{T("start.jetzt_foto")}</button></form>
<a href="/umhaengen"><button type="button">{T("start.umhaengen")}</button></a>"""
        tausch_knopf = f"""<form method="post" action="/tauschen" style="margin:0" onsubmit="return confirm({html.escape(json.dumps(T("start.tauschen_frage")))})">
<button title="{html.escape(T("start.tauschen_hilfe"))}">{T("start.tauschen")}</button></form>"""
        knoepfe = f"""<div style="margin-top:12px;display:flex;gap:10px;align-items:center;flex-wrap:wrap">
{foto_knoepfe}
{f'<a href="/beschneiden"><button type="button">{T("start.beschneiden")}</button></a>' if modul_an("beschnitt") else ""}
{tausch_knopf}
<span class="klein">{T("start.foto_licht", n=cfg["intervall_minuten"], licht=html.escape(licht_text(cfg)))}</span></div>"""
    protokoll = (f'<div class="karte"><h3 style="margin-top:0">{T("start.protokoll")}{hilfe_knopf("protokoll")}</h3>'
                 f'<p class="klein">{T("start.protokoll_hilfe", pfad=f"daten/kameras/{P().id}/floraspec.log")} '
                 f'<a href="/daten.csv" download="floraspec-messungen.csv">{T("start.csv")}</a></p>'
                 f'<p><a href="/fehlerbericht"><button type="button">{T("fb.knopf")}</button></a></p>'
                 f'<pre>{html.escape(chr(10).join(reversed(log_seit_start(cfg))))}</pre></div>')
    tage_html = (f'<div class="karte"><h3 style="margin-top:0">{T("start.tage")}{zusammen}{hilfe_knopf("werte")}</h3><table><tr>'
                 f'<th>{T("start.tage.tag")}</th><th>{T("start.tage.flaeche")}</th><th>{T("start.tage.wachstum")}</th>'
                 f'<th>{T("start.tage.fotos")}</th></tr>{zeilen}</table></div>')
    k_teile.update(uebersicht_teile("kacheln", P().id))       # angemeldete Kacheln (Module)
    bloecke = {
        "kopf": held, "netz": netz_status(), "kacheln": ub_anordnen("kacheln", k_teile, "kacheln"),
        "diagramme": f'<div class="karte">{svg_diagramme(tage, messungen, infos)}</div>', "pflanzen": pflanzen_html,
        "foto": f'<div class="karte">{foto}{knoepfe}</div>' if foto or knoepfe else "", "zusatz": zusatz_karte(),
        "ausreisser": ausreisser_karte(), "tagebuch": tagebuch_karte(),
        "kalender": kalender_karte(), "tage": tage_html, "protokoll": protokoll,
    }
    bloecke.update(uebersicht_teile("bloecke", P().id))       # angemeldete Blöcke (Module)
    return seite(T("seite.uebersicht"), ub_anordnen("bloecke", bloecke) + ub_js(), nachladen=True, aktiv="start")


def kamera_kurz(kam):
    """Kennzahlen einer Kamera für die Übersicht."""
    token = _aktuell.set(kam)
    try:
        cfg = lade_config()
        messungen = lese_messungen()
        korrigiere(messungen)
        tage = tageswerte(messungen)
        hinweis = ""
        pause = pause_info()
        if not cfg["grow_laeuft"]:
            hinweis = T("alle.markieren") if cfg["einrichtung"] else T("alle.kein_grow")
        elif pause:
            hinweis = T("alle.beschneiden") if pause.get("beschnitt") else T("alle.umhaengen")
        elif kamera_ausfall():
            hinweis = T("alle.ausfall")
        elif offene_warnungen():
            hinweis = "⚠ " + warnung_texte(offene_warnungen()[-1])[0]
        return {"chips": pflanzen_chips(cfg, messungen, tage, mini=True), "tag": grow_tag(cfg, messungen)[0],
                "kam": kam, "cfg": cfg, "letzte": messungen[-1] if messungen else None,
                "heute": tage[-1] if tage else None, "hinweis": hinweis, "tage": len(tage),
                "licht": licht_text(cfg), "standort": " · ".join(filter(None, (standort_text(cfg), lampe_text(cfg))))}
    finally:
        _aktuell.reset(token)


def kamera_leer_karte(kam):
    """Einfache Ansicht: Kamera ohne Grow."""
    return (f'<a href="{kam.basis}/" style="text-decoration:none;color:inherit"><div class="karte kamkarte">'
            f'<div class="oben">📷 {html.escape(kamera_name(kam))}</div><p>{T("alle.kein_grow")}</p></div></a>')


def seite_alle(meldung=""):
    karten = []
    einfach = ansicht_einfach()
    for kam in KAMERAS.values():
        if kamera_modus(kam) == "frei":
            karten.append(frei_karte_html(kam))
            continue
        if einfach:                     # einfache Ansicht: je Pflanze eine Ampel-Karte
            karten.append(einfach_karten(kam) or kamera_leer_karte(kam))
            continue
        k = kamera_kurz(kam)
        c = k["cfg"]
        bild = ""
        if k["letzte"]:
            q = urllib.parse.quote(k["letzte"]["datei"])
            bild = f'<img class="foto" src="{kam.basis}/foto?f={q}">'
        w = k["heute"]["wachstum"] if k["heute"] else None
        flaeche = f'{k["heute"]["flaeche"]:.2f} %' if k["heute"] else "–"
        n = len(c["pflanzen"])
        zus = " " + T("alle.zusammen") if n > 1 else ""
        grow = html.escape(c["grow_name"]) or (T("alle.grow_laeuft") if c["grow_laeuft"] else T("alle.kein_grow_kurz"))
        tag = " · " + T("alle.tag", n=k["tag"]) if k["tag"] and c["grow_laeuft"] else ""
        gemessen = T("alle.tage_gemessen_1") if k["tage"] == 1 else T("alle.tage_gemessen", n=k["tage"])
        karten.append(f"""<a href="{kam.basis}/" style="text-decoration:none;color:inherit">
<div class="karte kamkarte"><div class="oben">📷 {html.escape(c["name"])}</div>
<h3 style="margin:2px 0 10px">🌿 {grow}<span class="klein" style="font-weight:400">{tag}</span></h3>{bild}
<div style="margin-top:10px">{k["chips"]}</div>
{f'<p style="color:var(--minus)"><b>{html.escape(k["hinweis"])}</b></p>' if k["hinweis"] else ""}
<div style="margin-top:10px;display:grid;grid-template-columns:1fr 1fr;gap:14px"><div><div class="klein">{wachstum_titel(k["heute"])}{zus}</div><div class="zahl" style="font-size:26px">{pct(w)}</div></div>
<div><div class="klein">{T("start.blattflaeche")}{zus}</div><div class="zahl" style="font-size:26px">{flaeche}</div></div></div>
<p class="klein">{html.escape(k["standort"])}<br>{html.escape(c["kamera_url"])} · {T("alle.licht", plan=html.escape(k["licht"]))} · {gemessen}</p></div></a>""")
    erste = next(iter(KAMERAS.values()), None)
    protokoll = (f'<div class="karte"><h3 style="margin-top:0">{T("alle.protokoll")}{hilfe_knopf("protokoll")}</h3>'
                 f'<p><a href="/fehlerbericht"><button type="button">{T("fb.knopf")}</button></a></p>'
                 f'<pre>{html.escape(chr(10).join(reversed(global_log)))}</pre></div>')
    return seite(T("seite.alle"), f"""
{workspaces_frage_karte()}{netz_status(erste.basis + "/einstellungen" if erste else "")}
<div style="display:grid;grid-template-columns:repeat(auto-fill,minmax(min(100%,340px),1fr));gap:20px">{assistent_karte()}{democam_karte()}{"".join(karten)}{"".join(workspace_karte(w) for w in lade_workspaces() if not w["kameras"])}{einfach_zusatz_karten() if einfach else "".join(uebersicht_teile("alle").values())}</div>
<div class="karte"><h3 style="margin-top:0">{T("alle.hinzufuegen")}{hilfe_knopf("alle")}</h3>
{f'<p><b>{html.escape(meldung)}</b></p>' if meldung else ""}
<p>{T("alle.hinzufuegen_text")}</p>
<p>{f'<a href="/usb"><button type="button">🔌 {T("usb.knopf")}</button></a> ' if modul_an("einbinden") else ""}<a href="/einrichten"><button type="button">{T("alle.hinzufuegen_knopf")}</button></a></p>
{f'<p class="klein">{T("usb.knopf_hilfe")}</p>' if modul_an("einbinden") else ""}</div>
{"" if einfach or not darf("system") else protokoll}""", nachladen=True, aktiv="alle")


def democam_karte():
    """Noch keine Kamera: ein Platzhalter, der zur Einrichtung einer frischen Kamera führt (nur Admins)."""
    if KAMERAS or not darf("kameras"):
        return ""
    return f"""<a href="{neue_kamera_ziel()}" style="text-decoration:none;color:inherit"><div class="karte kamkarte democam">
<div class="oben">📷 {T("demo.cam_name")}</div><h3 style="margin:2px 0 10px">🌱 {T("demo.cam_titel")}</h3>
<div class="democam-bild"><img src="/marke/floraspec-icon.svg" alt=""></div>
<p>{T("demo.cam_text")}</p><p><span class="knopf-look">🔌 {T("demo.cam_knopf")}</span></p></div></a>
<style>.democam{{border:3px dashed var(--akzent);opacity:.92}}.democam:hover{{opacity:1}}.democam-bild{{display:flex;justify-content:center;
align-items:center;aspect-ratio:4/3;border-radius:10px;background:var(--bg)}}.democam-bild img{{width:38%;opacity:.55}}
.knopf-look{{display:inline-block;background:var(--akzent);color:#fff;border-radius:8px;padding:8px 14px;font-weight:600}}</style>"""
