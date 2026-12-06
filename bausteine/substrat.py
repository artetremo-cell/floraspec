# Baustein von Planty healthcare: Substrat feucht/trocken (App-Seite).
# Kein eigenständiges Modul: planty.py lädt alle Bausteine der Reihe nach in einen gemeinsamen
# Namensraum (wie früher die eine große Datei). Reihenfolge und Übersicht: bausteine/README.md

# Nasse Erde ist dunkler als trockene, Perlite/Sand-Krümel bleiben hell. Gemessen wird darum im markierten Erdbereich
# (ohne Grünes): Median der Helligkeit geteilt durch die hellsten 5 % – das gleicht Belichtung und Lampe aus.
# Beim Einmessen sagt man Planty „ist gerade feucht“ bzw. „ist gerade trocken“; dazwischen wird eingeordnet.
SUBSTRAT_MAX = 3000


def lade_substrat():
    return json_lesen(P().ordner / "substrat.json", [])


def substrat_auswerten(cfg, zeit, bild):
    f = substrat_merkmal(bild, cfg.get("substrat_rechteck"))
    if f is None:
        return
    with P().sperre:
        liste = lade_substrat()
        liste = (liste + [{"zeit": zeit.isoformat(), "f": f}])[-SUBSTRAT_MAX:]
        json_schreiben(P().ordner / "substrat.json", liste)
    anteil, stufe = substrat_einordnen(cfg, f)
    if anteil is None or not cfg.get("substrat_warnen"):
        return
    vorher = substrat_einordnen(cfg, liste[-2]["f"])[0] if len(liste) > 1 else None
    if anteil < 0.2 and vorher is not None and vorher < 0.2 and not zustand("substrat_trocken"):
        zustand("substrat_trocken", True)
        warnen("substrat_trocken", "warn.substrat_trocken", {"prozent": f"{anteil * 100:.0f}"})
    elif anteil > 0.5 and zustand("substrat_trocken"):
        zustand("substrat_trocken", False)
        warnungen_erledigen(lambda w: w["art"] == "substrat_trocken", "Substrat wieder feucht")


def substrat_kachel(c):
    liste = lade_substrat()
    if not c.get("substrat_rechteck"):
        return (f'<a class="kachel" href="/substrat" style="text-decoration:none;color:inherit"><div class="titel">🟫 {T("substrat.titel")}</div>'
                f'<div class="zahl">–</div><div class="klein">{T("substrat.einrichten")}</div></a>')
    x = liste[-1] if liste else None
    anteil, stufe = substrat_einordnen(c, x["f"] if x else None)
    if anteil is None:
        zahl, unter = "?", T("substrat.einmessen") if x else T("substrat.noch_kein_wert")
    else:
        farbe = {"feucht": "var(--plus)", "mittel": "var(--akzent)", "trocken": "var(--gefahr)"}[stufe]
        zahl = f'<span style="color:{farbe}">{T("substrat.stufe_" + stufe)}</span>'
        unter = T("substrat.anteil", prozent=f"{anteil * 100:.0f}", zeit=html.escape(datum_zeit_kurz(x["zeit"])))
    return (f'<a class="kachel" href="/substrat" style="text-decoration:none;color:inherit"><div class="titel">🟫 {T("substrat.titel")}</div>'
            f'<div class="zahl">{zahl}</div><div class="klein">{unter}</div></a>')


def substrat_diagramm(c, liste):
    """Verlauf der letzten 3 Tage (Kennzahl bzw. eingeordnet 0–100 %)."""
    grenze = (datetime.now() - timedelta(days=3)).isoformat()
    punkte = [x for x in liste if x["zeit"] >= grenze]
    if len(punkte) < 2:
        return ""
    eingemessen = substrat_einordnen(c, punkte[-1]["f"])[0] is not None
    werte = [(substrat_einordnen(c, x["f"])[0] * 100 if eingemessen else x["f"] * 100) for x in punkte]
    t0 = datetime.fromisoformat(punkte[0]["zeit"]).timestamp()
    t1 = max(t0 + 1, datetime.fromisoformat(punkte[-1]["zeit"]).timestamp())
    lo, hi = (0, 100) if eingemessen else (min(werte) - 2, max(werte) + 2)
    pts = " ".join(f"{(datetime.fromisoformat(x['zeit']).timestamp() - t0) / (t1 - t0) * 600:.1f},"
                   f"{150 - (v - lo) / max(1e-6, hi - lo) * 140:.1f}" for x, v in zip(punkte, werte))
    unten, oben = (T("substrat.stufe_trocken"), T("substrat.stufe_feucht")) if eingemessen else (T("substrat.heller"), T("substrat.dunkler"))
    if not eingemessen:
        unten, oben = oben, unten
    return (f'<svg viewBox="0 0 600 160" style="width:100%;height:auto;background:var(--bg);border-radius:8px">'
            f'<polyline fill="none" stroke="var(--akzent)" stroke-width="2" points="{pts}"/>'
            f'<text x="4" y="14" font-size="11" fill="currentColor">{html.escape(oben)}</text>'
            f'<text x="4" y="156" font-size="11" fill="currentColor">{html.escape(unten)}</text></svg>')


def seite_substrat(meldung="", fehler=False):
    c = lade_config()
    e = html.escape
    liste = lade_substrat()
    meldung = f'<p class="{"minus" if fehler else "plus"}"><b>{e(meldung)}</b></p>' if meldung else ""
    m = [x for x in lese_messungen() if x.get("gemessen") == "1"]
    foto = f'/foto?f={urllib.parse.quote(m[-1]["datei"])}' if m else ""
    r = c.get("substrat_rechteck") or []
    aktuell = liste[-1] if liste else None
    anteil, stufe = substrat_einordnen(c, aktuell["f"] if aktuell else None)
    if aktuell is None:
        stand = T("substrat.noch_kein_wert")
    elif anteil is None:
        stand = T("substrat.wert_roh", f=f'{aktuell["f"]:.3f}', zeit=e(datum_zeit_kurz(aktuell["zeit"])))
    else:
        stand = T("substrat.wert", stufe=T("substrat.stufe_" + stufe), prozent=f"{anteil * 100:.0f}",
                  zeit=e(datum_zeit_kurz(aktuell["zeit"])))
    n_nass, n_trocken = len(c.get("substrat_nass") or []), len(c.get("substrat_trocken") or [])
    rahmen_js = """<script>(function(){var bild=document.getElementById("sub-bild"),rahmen=document.getElementById("sub-rahmen"),
k=document.getElementById("sub-kasten"),feld=document.getElementById("substrat_rechteck"),start=null;if(!bild)return;
function zeigen(){var v=feld.value.split(",").map(Number);if(v.length!=4||isNaN(v[0])){k.hidden=true;return}k.hidden=false;
k.style.left=v[0]*100+"%";k.style.top=v[1]*100+"%";k.style.width=(v[2]-v[0])*100+"%";k.style.height=(v[3]-v[1])*100+"%"}
function pos(ev){var r=bild.getBoundingClientRect();return[Math.min(1,Math.max(0,(ev.clientX-r.left)/r.width)),Math.min(1,Math.max(0,(ev.clientY-r.top)/r.height))]}
rahmen.addEventListener("pointerdown",function(ev){ev.preventDefault();start=pos(ev);rahmen.setPointerCapture(ev.pointerId)});
rahmen.addEventListener("pointermove",function(ev){if(!start)return;var p=pos(ev);feld.value=[Math.min(start[0],p[0]),Math.min(start[1],p[1]),
Math.max(start[0],p[0]),Math.max(start[1],p[1])].map(function(x){return x.toFixed(4)}).join(",");zeigen()});
rahmen.addEventListener("pointerup",function(){start=null});zeigen()})()</script>"""
    bild_html = (f'<div id="sub-rahmen" style="position:relative;display:inline-block;max-width:100%;touch-action:none;cursor:crosshair;user-select:none">'
                 f'<img id="sub-bild" src="{foto}" alt="" draggable="false" style="display:block;max-width:100%;height:auto">'
                 f'<div id="sub-kasten" hidden style="position:absolute;border:3px solid #8a5a2b;pointer-events:none;box-sizing:border-box"></div></div>'
                 if foto else f'<p>{T("substrat.kein_foto")}</p>')
    oben = f"""<div class="karte"><h3 style="margin-top:0">🟫 {T("substrat.titel")}</h3>{meldung}
<p><b>{stand}</b></p>{substrat_diagramm(c, liste)}
<form method="post" action="/substrat" style="margin-top:12px"><p>{T("substrat.einmessen_text")}</p>
<p style="display:flex;gap:8px;flex-wrap:wrap"><button name="aktion" value="nass"{"" if aktuell else " disabled"}>💧 {T("substrat.ist_feucht")} ({n_nass})</button>
<button name="aktion" value="trocken"{"" if aktuell else " disabled"}>☀ {T("substrat.ist_trocken")} ({n_trocken})</button>
<button name="aktion" value="vergessen" class="gefahr" onclick="return confirm({e(json.dumps(T("substrat.vergessen_frage")))})">{T("substrat.vergessen")}</button></p></form></div>"""
    bereich = f"""<div class="karte"><h3 style="margin-top:0">{T("substrat.bereich_titel")}</h3><p>{T("substrat.bereich_text")}</p>
<form method="post" action="/substrat">{bild_html}
<input type="hidden" id="substrat_rechteck" name="substrat_rechteck" value="{",".join(f"{v:g}" for v in r)}">
<label><input type="checkbox" name="substrat_warnen"{" checked" if c.get("substrat_warnen") else ""}> {T("substrat.warnen")}</label>
<p><button name="aktion" value="speichern">{T("knopf.speichern")}</button></p></form></div>{rahmen_js}"""
    inhalt = (oben + bereich) if r else (bereich + oben)         # erst den Erdbereich markieren, dann einmessen
    return seite(T("substrat.titel"), inhalt, aktiv="substrat")


def substrat_post(form):
    wert = lambda k: form.get(k, [""])[0].strip()
    c = lade_config()
    aktion = wert("aktion")
    if aktion in ("nass", "trocken"):
        liste = lade_substrat()
        if not liste or datetime.now() - datetime.fromisoformat(liste[-1]["zeit"]) > timedelta(hours=3):
            raise ValueError(T("substrat.kein_frischer_wert"))
        schl = f"substrat_{aktion}"
        c[schl] = ((c.get(schl) or []) + [liste[-1]["f"]])[-10:]
        speichere_config(c)
        melde(f"Substrat eingemessen: „{'feucht' if aktion == 'nass' else 'trocken'}“ = {liste[-1]['f']:.3f}")
        return T("substrat.gemerkt")
    if aktion == "vergessen":
        c.update(substrat_nass=[], substrat_trocken=[])
        speichere_config(c)
        melde("Substrat: Einmessen zurückgesetzt")
        return T("substrat.vergessen_ok")
    if aktion == "speichern":
        text = wert("substrat_rechteck")
        r = []
        if text:
            try:
                r = [round(float(x), 4) for x in text.split(",")]
            except ValueError:
                r = []
            if len(r) != 4 or not (0 <= r[0] < r[2] <= 1 and 0 <= r[1] < r[3] <= 1) or (r[2] - r[0]) * (r[3] - r[1]) < 0.002:
                raise ValueError(T("substrat.bereich_ungueltig"))
        if r != c.get("substrat_rechteck"):
            c.update(substrat_nass=[], substrat_trocken=[])      # anderer Bereich: alte Einmessung passt nicht mehr
            json_schreiben(P().ordner / "substrat.json", [])
        c.update(substrat_rechteck=r, substrat_warnen="substrat_warnen" in form)
        speichere_config(c)
        if r:
            m = [x for x in lese_messungen() if x.get("gemessen") == "1"]
            if m:                                                 # gleich einen ersten Wert vom letzten Foto
                try:
                    with Image.open(P().fotos / m[-1]["datei"]) as b:
                        substrat_auswerten(c, datetime.fromisoformat(m[-1]["zeit"]), b)
                except OSError:
                    pass
        return T("substrat.gespeichert")
    raise ValueError(T("http.nicht_gefunden"))
