# Baustein von Planty healthcare: Tracker einrichten – Gelbtafel, Hygrometer und Erde auf einem Foto markieren.
# Kein eigenständiges Modul: planty.py lädt alle Bausteine der Reihe nach in einen gemeinsamen
# Namensraum (wie früher die eine große Datei). Reihenfolge und Übersicht: bausteine/README.md

# Jede Kamera (Growcam wie Trackercam) kann drei Tracker haben. Keiner ist von sich aus an: Man markiert auf einem
# frischen Foto, wo die Gelbtafel hängt, wo Temperatur und Luftfeuchte auf dem Hygrometer stehen und wo freie Erde zu
# sehen ist – was markiert und eingeschaltet ist, wertet Planty ab dann bei jedem Foto aus.
#   🪰 Gelbtafel  → gelbtafel_an, gelbtafel_bereich, tracker_laenge_mm/tracker_breite_mm, tracker_schwelle
#   📟 Hygrometer → anzeige_an, anzeige_temp, anzeige_rlf, anzeige_drehung, anzeige_fuer (bausteine/anzeige.py)
#   🟫 Erde       → substrat_an, substrat_rechteck, substrat_warnen (bausteine/substrat.py)
TRACKER_WERKZEUGE = (("gelbtafel", "#e0a800", "gelbtafel_bereich"), ("temp", "#d9480f", "anzeige_temp"),
                     ("rlf", "#1971c2", "anzeige_rlf"), ("erde", "#8a5a2b", "substrat_rechteck"))
TRACKER_ARTEN_EIN = (("gelbtafel", "🪰"), ("anzeige", "📟"), ("substrat", "🟫"))


def tracker_status(c):
    """{"gelbtafel"|"anzeige"|"substrat": True/False} – was bei dieser Kamera eingeschaltet ist."""
    return {"gelbtafel": gelbtafel_aktiv(c), "anzeige": bool(c.get("anzeige_an")), "substrat": substrat_aktiv(c)}


def tracker_einrichten_karte(c):
    """Karte in den Einstellungen (Reiter Grow bzw. Trackercam): Stand der drei Tracker, Knopf zur Einrichtung."""
    st = tracker_status(c)
    zeilen = "".join(f'<li>{sym} {T("te." + art)}: <b class="{"plus" if st[art] else ""}">'
                     f'{T("te.an") if st[art] else T("te.aus")}</b></li>' for art, sym in TRACKER_ARTEN_EIN)
    return (f'<div class="karte"><h3 style="margin-top:0">🔎 {T("te.titel")}{hilfe_knopf("tracker_einrichten")}</h3>'
            f'<p>{T("te.karte_text")}</p><ul style="margin:0 0 10px;padding-left:20px">{zeilen}</ul>'
            f'<p style="margin:0"><a href="/tracker_einrichten"><button type="button">🔎 {T("te.knopf")}</button></a></p></div>')


def _rechteck(text, fehler):
    """'x1,y1,x2,y2' → [x1, y1, x2, y2] (Anteile 0–1), '' → []."""
    if not text:
        return []
    try:
        r = [round(float(v), 4) for v in text.split(",")]
    except ValueError:
        raise ValueError(fehler) from None
    if len(r) != 4 or not (0 <= r[0] < r[2] <= 1 and 0 <= r[1] < r[3] <= 1):
        raise ValueError(fehler)
    return r


def tracker_einrichten_lesen(form, c):
    """Formular der Einrichtungsseite prüfen → geänderte Einstellungen."""
    wert = lambda k: form.get(k, [""])[0].strip()
    neu = {"gelbtafel_bereich": _rechteck(wert("gelbtafel_bereich"), T("te.fehler_feld")),
           "substrat_rechteck": _rechteck(wert("substrat_rechteck"), T("te.fehler_feld")),
           "gelbtafel_an": "gelbtafel_an" in form, "substrat_an": "substrat_an" in form,
           "substrat_warnen": "substrat_warnen" in form}
    r = neu["substrat_rechteck"]
    if r and (r[2] - r[0]) * (r[3] - r[1]) < 0.002:
        raise ValueError(T("substrat.bereich_ungueltig"))
    g = neu["gelbtafel_bereich"]
    if g and (g[2] - g[0]) * (g[3] - g[1]) < 0.01:
        raise ValueError(T("te.fehler_tafel_klein"))
    for k, lo, hi, titel in (("tracker_laenge_mm", 30, 2000, T("te.laenge")), ("tracker_breite_mm", 20, 2000, T("te.breite")),
                             ("tracker_schwelle", 1, 500, T("tracker.feld_schwelle"))):
        try:
            v = int(wert(k))
        except ValueError:
            raise ValueError(T("fehler.zahl", feld=titel)) from None
        if not lo <= v <= hi:
            raise ValueError(T("fehler.bereich", feld=titel, von=lo, bis=hi))
        neu[k] = v
    if neu["tracker_breite_mm"] > neu["tracker_laenge_mm"]:
        neu["tracker_laenge_mm"], neu["tracker_breite_mm"] = neu["tracker_breite_mm"], neu["tracker_laenge_mm"]
    neu.update(anzeige_einstellungen_lesen(form, tracker_pflanzen_anzahl(c)))
    return neu


def tracker_pflanzen_anzahl(c):
    """Pflanzen, für die Klimawerte gelten können: die des eigenen Grows bzw. bei einer Zusatz-Trackercam die des
    Grows, zu dem sie gehört; eine freie Trackercam hat keine (Werte gelten fürs ganze Zelt)."""
    if c.get("modus") != "frei":
        return len(c["pflanzen"])
    haupt = zusatz_haupt(c)
    return len(mit_kamera(haupt, lade_config)["pflanzen"]) if haupt else 0


def tracker_testen(neu, c):
    """Alles Markierte auf dem Einrichtungsfoto auswerten (ohne zu speichern)."""
    test = dict(c, **neu)
    bild = Image.open(io.BytesIO(anzeige_foto())).convert("RGB")
    erg = {}
    if neu["gelbtafel_bereich"]:
        erg["gelbtafel"] = gelbtafel_im_bild(test, bild) or {"tiere": None}
    if neu["anzeige_temp"] or neu["anzeige_rlf"]:
        erg["anzeige"] = anzeige_lesen(bild, test, neu["anzeige_drehung"])
    if neu["substrat_rechteck"]:
        erg["erde"] = substrat_merkmal(bild, neu["substrat_rechteck"])
    return erg, bild


def tracker_einrichten_post(form):
    """aktion "testen": nur auswerten und zeigen; "speichern": übernehmen. → (Meldung, Werte, Ergebnis)."""
    c = lade_config()
    aktion = form.get("aktion", [""])[0]
    if aktion not in ("testen", "speichern"):
        raise ValueError(T("http.nicht_gefunden"))
    neu = tracker_einrichten_lesen(form, c)
    if aktion == "speichern" and neu["gelbtafel_an"] and not neu["gelbtafel_bereich"]:
        raise ValueError(T("te.fehler_tafel"))
    if aktion == "speichern" and neu["substrat_an"] and not neu["substrat_rechteck"]:
        raise ValueError(T("te.fehler_erde"))
    if neu["anzeige_an"] and (not neu["anzeige_temp"] or not neu["anzeige_rlf"]) and aktion == "speichern":
        raise ValueError(T("anzeige.fehler_beide"))
    markiert = any(neu[k] for k in ("gelbtafel_bereich", "anzeige_temp", "anzeige_rlf", "substrat_rechteck"))
    erg = tracker_testen(neu, c)[0] if markiert else {}
    a = erg.get("anzeige")
    if a is not None:
        if a.get("unsicher") and aktion == "speichern" and neu["anzeige_an"]:
            raise ValueError(T("anzeige.fehler_drehung"))
        if not a.get("unsicher"):
            neu["anzeige_drehung"] = a["drehung"]
    if aktion == "testen":
        return T("te.getestet"), neu, erg
    with P().sperre:
        c = lade_config()
        if neu["substrat_rechteck"] != c.get("substrat_rechteck"):
            neu.update(substrat_nass=[], substrat_trocken=[])     # anderer Bereich: alte Einmessung passt nicht mehr
            json_schreiben(P().ordner / "substrat.json", [])
        if neu["gelbtafel_bereich"] != c.get("gelbtafel_bereich"):
            json_schreiben(P().ordner / "schaedlinge.json", {})   # andere Tafel/anderer Ausschnitt: neu zählen
            s = tracker_stand()
            s.update(basis=None, alarm=None)
            json_schreiben(P().ordner / "tracker.json", s)
        if neu["anzeige_temp"] != c.get("anzeige_temp") or neu["anzeige_rlf"] != c.get("anzeige_rlf"):
            json_schreiben(P().ordner / "anzeige.json", {})
        c.update(neu)
        speichere_config(c)
    if neu["substrat_rechteck"] and erg.get("erde") is not None:     # gleich ein erster Wert vom Einrichtungsfoto
        with P().sperre:
            liste = lade_substrat()
            if not liste:
                json_schreiben(P().ordner / "substrat.json", [{"zeit": datetime.now().replace(microsecond=0).isoformat(),
                                                               "f": erg["erde"]}])
    melde("Tracker eingerichtet: " + ", ".join(
        f"{name} {'an' if an else 'aus'}" for name, an in (("Gelbtafel", neu["gelbtafel_an"]), ("Hygrometer", neu["anzeige_an"]),
                                                          ("Erde", neu["substrat_an"]))))
    return T("te.gespeichert"), None, erg


def tracker_ergebnis_html(c, erg):
    """Ergebnis des Tests: Gelbtafel (Anzahl, Arten), Hygrometer (Werte, Ausschnitte, ggf. Drehung wählen), Erde."""
    e = html.escape
    teile = []
    g = erg.get("gelbtafel")
    if g is not None:
        if g["tiere"] is None:
            teile.append(f'<p>🪰 <b class="minus">{T("te.keine_tafel")}</b></p>')
        else:
            gefunden = T("te.tafel_gefunden_eins") if len(g["tiere"]) == 1 else T("te.tafel_gefunden", n=len(g["tiere"]))
            teile.append(f'<p>🪰 <b class="plus">{gefunden}</b>'
                         f'<br><span class="klein">{e(tiere_text(g["tiere"]))} · {T("te.tafel_markiert")}</span></p>')
    a = erg.get("anzeige")
    if a is not None:
        zeilen = ""
        for art, einheit in (("temp", "°C"), ("rlf", "%")):
            if not c.get(f"anzeige_{art}"):
                continue
            w = a.get(art)
            wert_text = (f'<b class="plus">{w:g} {einheit}</b>' if w is not None
                         else f'<b class="minus">{T("anzeige.nicht_lesbar")}</b>')
            bild = a["bilder"].get(art)
            zeilen += (f'<div style="display:flex;gap:12px;align-items:center;margin:6px 0;flex-wrap:wrap">'
                       f'<span style="min-width:150px">📟 {T("klima." + art)}: {wert_text}</span>'
                       + (f'<img src="{bild_daten_url(bild, 220)}" alt="" style="max-height:70px;background:#000;border-radius:4px">' if bild else "")
                       + "</div>")
        if a.get("unsicher"):
            knoepfe = "".join(
                f'<button form="te-form" name="drehung_wahl" value="{d}" style="margin:4px 6px 0 0">{d}°: '
                f'{"–" if t is None else f"{t:g} °C"} · {"–" if r is None else f"{r:g} %"}</button>'
                for d, t, r in a["unsicher"])
            zeilen = f'<p class="minus"><b>{T("anzeige.unsicher")}</b></p><p>{knoepfe}</p>' + zeilen
        else:
            zeilen += f'<p class="klein">{T("anzeige.ergebnis", drehung=a["drehung"])} · {T("anzeige.ergebnis_text")}</p>'
        teile.append(zeilen)
    if "erde" in erg:
        f = erg["erde"]
        if f is None:
            teile.append(f'<p>🟫 <b class="minus">{T("te.erde_nichts")}</b></p>')
        else:
            anteil, stufe = substrat_einordnen(c, f)
            text = (T("substrat.wert", stufe=T("substrat.stufe_" + stufe), prozent=f"{anteil * 100:.0f}", zeit=T("te.jetzt"))
                    if anteil is not None else T("te.erde_wert", f=f"{f:.3f}"))
            teile.append(f'<p>🟫 <b class="plus">{text}</b></p>')
    if not teile:
        return ""
    return f'<div class="karte" id="te-ergebnis"><h3 style="margin-top:0">🔎 {T("te.ergebnis")}</h3>{"".join(teile)}</div>'


def seite_tracker_einrichten(meldung="", fehler=False, werte=None, erg=None):
    c = dict(lade_config(), **(werte or {}))
    e = html.escape
    frei = c.get("modus") == "frei"
    meldung = f'<div class="karte"><p class="{"minus" if fehler else "plus"}" style="margin:0"><b>{e(meldung)}</b></p></div>' if meldung else ""
    feld = lambda k: ",".join(f"{v:g}" for v in (c.get(k) or []))
    st = tracker_status(c) if werte is None else {"gelbtafel": c.get("gelbtafel_an"), "anzeige": c.get("anzeige_an"),
                                                  "substrat": c.get("substrat_an")}
    # Marken des Tests (gefundene Tafel und Tiere) über dem Foto
    marken = ""
    g = (erg or {}).get("gelbtafel")
    if g and g.get("tiere") is not None:
        x1, y1, x2, y2 = g["tafel"]
        marken = (f'<rect x="{x1 * 1000:.0f}" y="{y1 * 1000:.0f}" width="{(x2 - x1) * 1000:.0f}" height="{(y2 - y1) * 1000:.0f}" '
                  f'fill="none" stroke="#e0a800" stroke-dasharray="8 6" stroke-width="2" vector-effect="non-scaling-stroke"/>'
                  + "".join(f'<rect x="{t["x"] * 1000 - 9:.0f}" y="{t["y"] * 1000 - 12:.0f}" width="18" height="24" fill="none" '
                            f'stroke="{"#1e88e5" if t["art"] == "hell" else "#e53935"}" stroke-width="2" vector-effect="non-scaling-stroke"/>'
                            for t in g["tiere"]))
    werkzeuge = "".join(
        f'<label class="te-werkzeug" style="display:inline-flex;align-items:center;gap:6px;margin:0 12px 6px 0">'
        f'<input type="radio" name="te-werkzeug" value="{w}"{" checked" if i == 0 else ""}>'
        f'<span style="width:14px;height:14px;border:3px solid {farbe};border-radius:3px;display:inline-block"></span>'
        f'{T("te.werkzeug_" + w)}</label>' for i, (w, farbe, _) in enumerate(TRACKER_WERKZEUGE))
    kaesten = "".join(
        f'<div id="te-kasten-{w}" hidden style="position:absolute;border:3px solid {farbe};pointer-events:none;box-sizing:border-box">'
        f'<span style="background:{farbe};color:#fff;font-size:12px;padding:0 4px;position:absolute;top:-18px;left:-3px;white-space:nowrap">'
        f'{T("te.werkzeug_" + w)}</span></div>' for w, farbe, _ in TRACKER_WERKZEUGE)
    versteckt = "".join(f'<input type="hidden" id="te-{w}" name="{k}" value="{feld(k)}" data-an="{"anzeige_an" if w in ("temp", "rlf") else "substrat_an" if w == "erde" else "gelbtafel_an"}">'
                        for w, _, k in TRACKER_WERKZEUGE)
    haken = lambda name, an, text: f'<label><input type="checkbox" name="{name}" id="{name}"{" checked" if an else ""}> <b>{text}</b></label>'
    zahl = lambda name, titel, wert, lo, hi: (f'<label>{titel}</label><input type="number" name="{name}" value="{e(str(wert))}" '
                                             f'required min="{lo}" max="{hi}">')
    dreh = c.get("anzeige_drehung") if c.get("anzeige_temp") or werte is not None else None
    drehungen = (f'<option value="">{T("anzeige.drehung_auto")}</option>'
                 + "".join(f'<option value="{d}"{" selected" if dreh == d else ""}>{d}°</option>' for d in (0, 90, 180, 270)))
    n_pfl = tracker_pflanzen_anzahl(c)
    if n_pfl:
        pc = c if not frei else mit_kamera(zusatz_haupt(c), lade_config)
        fuer = (f'<label>{T("anzeige.fuer")}</label><select name="anzeige_fuer">'
                + "".join(f'<option value="{i}"{" selected" if c.get("anzeige_fuer", 0) == i else ""}>{e(klima_fuer_text(pc, i))}</option>'
                          for i in range(n_pfl + 1)) + '</select>')
    else:
        fuer = '<input type="hidden" name="anzeige_fuer" value="0">'
    klima_ziel_text = ""
    if frei:
        haupt = zusatz_haupt(c)
        klima_ziel_text = (f'<div class="klein">{T("te.klima_zu", grow=e(kamera_name(haupt)))}</div>' if haupt
                           else f'<div class="klein">{T("te.klima_eigen")}</div>')
    erde_link = ("" if not c.get("substrat_rechteck") else
                 f'<p class="klein"><a href="/substrat">🟫 {T("te.erde_einmessen")}</a></p>')
    masken = f"""
<fieldset data-te="gelbtafel"><legend>🪰 {T("te.gelbtafel")}{hilfe_knopf("tracker")}</legend>
{haken("gelbtafel_an", st["gelbtafel"], T("te.gelbtafel_an"))}<div class="klein">{T("te.gelbtafel_hilfe")}</div>
<div class="zwei" style="gap:0 12px"><div>{zahl("tracker_laenge_mm", T("te.laenge"), c.get("tracker_laenge_mm", 250), 30, 2000)}</div>
<div>{zahl("tracker_breite_mm", T("te.breite"), c.get("tracker_breite_mm", 100), 20, 2000)}</div></div>
{zahl("tracker_schwelle", T("tracker.feld_schwelle"), c.get("tracker_schwelle", 3), 1, 500)}</fieldset>
<fieldset data-te="anzeige"><legend>📟 {T("te.anzeige")}{hilfe_knopf("anzeige")}</legend>
{haken("anzeige_an", st["anzeige"], T("te.anzeige_an"))}<div class="klein">{T("te.anzeige_hilfe")}</div>{klima_ziel_text}
<div class="zwei" style="gap:0 12px"><div><label>{T("anzeige.drehung")}</label><select name="anzeige_drehung">{drehungen}</select></div>
<div>{fuer}</div></div></fieldset>
<fieldset data-te="substrat"><legend>🟫 {T("te.erde")}{hilfe_knopf("substrat")}</legend>
{haken("substrat_an", st["substrat"], T("te.erde_an"))}<div class="klein">{T("substrat.bereich_text")}</div>
<label><input type="checkbox" name="substrat_warnen"{" checked" if c.get("substrat_warnen") else ""}> {T("substrat.warnen")}</label>{erde_link}</fieldset>"""
    texte = json.dumps({"laedt": T("anzeige.laedt"), "fehler": T("anzeige.foto_fehler")}).replace("<", "\\u003c")
    js = (f"<script>var TE={texte};</script>" + """<script>
(function(){
 var bild=document.getElementById("te-bild"),rahmen=document.getElementById("te-rahmen"),start=null,
     marken=document.getElementById("te-marken");
 function werkzeug(){return document.querySelector('input[name="te-werkzeug"]:checked').value}
 function zeigen(){document.querySelectorAll('input[data-an]').forEach(function(f){
   var w=f.id.slice(3),k=document.getElementById("te-kasten-"+w),v=f.value.split(",").map(Number);
   if(v.length!=4||isNaN(v[0])){k.hidden=true;return}
   k.hidden=false;k.style.left=v[0]*100+"%";k.style.top=v[1]*100+"%";k.style.width=(v[2]-v[0])*100+"%";k.style.height=(v[3]-v[1])*100+"%";});}
 function pos(ev){var r=bild.getBoundingClientRect();return[Math.min(1,Math.max(0,(ev.clientX-r.left)/r.width)),Math.min(1,Math.max(0,(ev.clientY-r.top)/r.height))]}
 rahmen.addEventListener("pointerdown",function(ev){ev.preventDefault();start=pos(ev);rahmen.setPointerCapture(ev.pointerId)});
 rahmen.addEventListener("pointermove",function(ev){if(!start)return;var p=pos(ev),f=document.getElementById("te-"+werkzeug());
   f.value=[Math.min(start[0],p[0]),Math.min(start[1],p[1]),Math.max(start[0],p[0]),Math.max(start[1],p[1])].map(function(x){return x.toFixed(4)}).join(",");
   if(marken)marken.style.display="none";zeigen()});
 rahmen.addEventListener("pointerup",function(){if(!start)return;start=null;
   var f=document.getElementById("te-"+werkzeug()),an=document.getElementById(f.dataset.an);
   if(f.value&&an)an.checked=true;                          // markiert = eingeschaltet (abschalten geht mit dem Haken)
   if(werkzeug()=="temp"&&!document.getElementById("te-rlf").value)document.querySelector('input[name="te-werkzeug"][value="rlf"]').checked=true;});
 document.getElementById("te-loeschen").addEventListener("click",function(){
   var f=document.getElementById("te-"+werkzeug());f.value="";var an=document.getElementById(f.dataset.an);
   if(an&&f.dataset.an!="anzeige_an")an.checked=false;
   if(an&&f.dataset.an=="anzeige_an"&&!document.getElementById("te-temp").value&&!document.getElementById("te-rlf").value)an.checked=false;
   zeigen()});
 var neu=document.getElementById("te-neu"),hinweis=document.getElementById("te-neu-text"),hinweisText=hinweis.textContent;
 neu.addEventListener("click",function(){
   neu.disabled=true;hinweis.textContent=TE.laedt;bild.style.opacity=".45";
   var b=new Image();
   b.onload=function(){bild.src=b.src;bild.style.opacity="";neu.disabled=false;hinweis.textContent=hinweisText;
     var e=document.getElementById("te-ergebnis");if(e)e.hidden=true;if(marken)marken.style.display="none"};
   b.onerror=function(){bild.style.opacity="";neu.disabled=false;hinweis.textContent=TE.fehler};
   b.src=bild.src.split("?")[0]+"?neu=1&t="+Date.now();
 });
 zeigen();
})();
</script>""")
    inhalt = f"""{meldung}{tracker_ergebnis_html(c, erg) if erg else ""}<div class="karte"><h2 style="margin-top:0">🔎 {T("te.titel")}{hilfe_knopf("tracker_einrichten")}</h2>
<p>{T("te.text_frei") if frei else T("te.text")}</p>
<form method="post" action="/tracker_einrichten" id="te-form">
<p style="margin:0 0 4px"><b>{T("te.werkzeug")}</b></p><div>{werkzeuge}<button type="button" id="te-loeschen" class="zweit">{T("te.rahmen_weg")}</button></div>
<div id="te-rahmen" style="position:relative;display:inline-block;max-width:100%;touch-action:none;cursor:crosshair;user-select:none;margin-top:8px">
<img id="te-bild" src="/tracker.jpg?t={int(time.time())}" alt="{e(T("anzeige.laedt"))}" draggable="false" style="display:block;max-width:100%;height:auto;min-height:120px;background:var(--bg)">
{kaesten}<svg id="te-marken" viewBox="0 0 1000 1000" preserveAspectRatio="none" style="position:absolute;inset:0;width:100%;height:100%;pointer-events:none">{marken}</svg></div>
<p style="display:flex;gap:10px;align-items:center;flex-wrap:wrap"><button type="button" id="te-neu">📷 {T("anzeige.neues_foto")}</button>
<span class="klein" id="te-neu-text">{T("anzeige.neues_foto_hilfe")}</span></p>
<p class="klein">{T("te.ziehen")}</p>{versteckt}{masken}
<p style="display:flex;gap:8px;flex-wrap:wrap"><button name="aktion" value="testen" class="zweit">🔎 {T("te.testen")}</button>
<button name="aktion" value="speichern">💾 {T("knopf.speichern")}</button></p></form></div>{js}"""
    return seite(T("te.titel"), inhalt, aktiv="tracker")


def tracker_bild_jpeg(neu=False):
    """Einrichtungsfoto (volle Auflösung im Speicher) verkleinert fürs Markieren – Seitenverhältnis bleibt."""
    with Image.open(io.BytesIO(anzeige_foto(neu))) as b:
        b = b.convert("RGB")
        b.thumbnail((1000, 1000), Image.LANCZOS)
        puffer = io.BytesIO()
        b.save(puffer, "JPEG", quality=85)
    return puffer.getvalue()


# --- Trackercam: Übersicht ---------------------------------------------------------------------------------------

def tracker_klima_karte(cfg):
    """Trackercam ohne Grow: zuletzt abgelesene Temperatur/Luftfeuchte (mit VPD)."""
    if not cfg.get("anzeige_an"):
        return ""
    haupt = zusatz_haupt(cfg)
    e = html.escape
    if haupt:
        return (f'<div class="karte"><h3 style="margin-top:0">📟 {T("te.anzeige")}</h3>'
                f'<p>{T("te.klima_zu", grow=e(kamera_name(haupt)))} <a href="{haupt.basis}/klima">{T("te.zum_klima")}</a></p>'
                f'{anzeige_stand_html(cfg)}</div>')
    liste = [x for x in lade_klima() if x.get("quelle") == "anzeige"]
    if not liste:
        stand = f'<p>{T("tracker.noch_nichts")}</p>'
    else:
        x = liste[-1]
        vpd = vpd_berechnen(x["temp"], x["rlf"], cfg.get("blatt_abweichung", 2.0))
        stand = (f'<p><b style="font-size:1.4em">{x["temp"]:g} °C · {x["rlf"]:g} %</b> '
                 f'<span class="klein">VPD {vpd:.2f} kPa · {e(datum_zeit_kurz(x["zeit"]))}</span></p>')
    return f'<div class="karte"><h3 style="margin-top:0">📟 {T("te.anzeige")}</h3>{stand}{anzeige_stand_html(cfg)}</div>'


def tracker_ueberblick(cfg):
    """Oben auf der Seite einer Trackercam: Hinweis, wenn noch nichts eingerichtet ist, sonst die Karten der Tracker."""
    st = tracker_status(cfg)
    teile = []
    if not any(st.values()):
        teile.append(f'<div class="karte" style="border:2px solid var(--akzent)"><h3 style="margin-top:0">🔎 {T("te.noch_nichts_titel")}</h3>'
                     f'<p>{T("te.noch_nichts")}</p><p style="margin:0"><a href="/tracker_einrichten"><button type="button">🔎 {T("te.knopf")}</button></a></p></div>')
        return "".join(teile)
    if st["gelbtafel"]:
        teile.append(tracker_karte(cfg))
    if st["anzeige"]:
        teile.append(tracker_klima_karte(cfg))
    if st["substrat"]:
        teile.append(f'<div class="kacheln" style="margin-bottom:16px">{substrat_kachel(cfg)}</div>')
    return "".join(teile)
