# Baustein von Planty healthcare: Anzeige ablesen (App-Seite): Einrichten, Auswerten nach jedem Foto.
# Kein eigenständiges Modul: planty.py lädt alle Bausteine der Reihe nach in einen gemeinsamen
# Namensraum (wie früher die eine große Datei). Reihenfolge und Übersicht: bausteine/README.md

def anzeige_zustand():
    return json_lesen(P().ordner / "anzeige.json", {})


def anzeige_auswerten(cfg, zeit, daten):
    """Nach jedem Foto (Licht an, Grow läuft): Anzeige ablesen und als Klimawert merken."""
    if not cfg.get("anzeige_an") or not (cfg.get("anzeige_temp") or cfg.get("anzeige_rlf")):
        return
    zustand = anzeige_zustand()
    try:
        erg = anzeige_lesen(Image.open(io.BytesIO(daten)).convert("RGB"), cfg, cfg.get("anzeige_drehung", 0))
    except Exception as e:
        erg = {}
        melde(f"Anzeige ablesen: {e}")
    werte = {k: erg[k] for k in ("temp", "rlf") if k in erg}
    zustand["zuletzt"] = {"zeit": zeit.isoformat(), **werte}
    noetig = [k for k in ("temp", "rlf") if cfg.get(f"anzeige_{k}")]
    if len(werte) < len(noetig):
        zustand.setdefault("fehler_seit", zeit.isoformat())
        json_schreiben(P().ordner / "anzeige.json", zustand)
        return
    zustand.pop("fehler_seit", None)
    # nur ein Feld markiert? Den anderen Wert vom letzten Eintrag übernehmen geht nicht – VPD braucht beide
    if len(werte) < 2:
        json_schreiben(P().ordner / "anzeige.json", zustand)
        return
    vorher = next((x for x in reversed(lade_klima()) if x.get("quelle") == "anzeige"), None)
    if (not ausreisser_offen("klima_anzeige") and vorher
            and datetime.now() - datetime.fromisoformat(vorher["zeit"]) < timedelta(minutes=KLIMA_SENSOR_MIN - 5)):
        json_schreiben(P().ordner / "anzeige.json", zustand)
        return
    zustand.pop("kandidat", None)
    json_schreiben(P().ordner / "anzeige.json", zustand)
    # unglaubwürdiger Sprung? Erst glauben, wenn die Kontrollmessung (Foto 10 Min. später) ihn bestätigt
    for w in klima_plausibel(werte, "anzeige", zeit.replace(microsecond=0)):
        try:
            klima_eintragen(w["temp"], w["rlf"], cfg.get("anzeige_fuer", 0), zeit=w["zeit"], quelle="anzeige")
        except ValueError as e:
            melde(f"Anzeige: Wert verworfen ({e})")


def bild_daten_url(bild, breite=320):
    import base64
    b = bild.convert("RGB")
    if b.width > breite:
        b = b.resize((breite, max(1, int(b.height * breite / b.width))))
    puffer = io.BytesIO()
    b.save(puffer, "PNG")
    return "data:image/png;base64," + base64.b64encode(puffer.getvalue()).decode()


def anzeige_foto(neu=False):
    """Foto (volle Auflösung) für die Einrichtung – im Speicher gehalten, damit Markieren und Testen dasselbe Bild
    benutzen."""
    kam = P()
    if neu or not getattr(kam, "anzeige_bild", None):
        with kam.foto_sperre:
            kam.anzeige_bild = foto_machen(lade_config(), 1)[0][1]
    return kam.anzeige_bild


def anzeige_einstellungen_lesen(form):
    wert = lambda k: form.get(k, [""])[0].strip()
    neu = {}
    for art in ("temp", "rlf"):
        roh = wert(f"anzeige_{art}")
        if not roh:
            neu[f"anzeige_{art}"] = []
            continue
        try:
            r = [round(float(v), 4) for v in roh.split(",")]
        except ValueError:
            raise ValueError(T("anzeige.fehler_feld")) from None
        if len(r) != 4 or not (0 <= r[0] < r[2] <= 1 and 0 <= r[1] < r[3] <= 1):
            raise ValueError(T("anzeige.fehler_feld"))
        neu[f"anzeige_{art}"] = r
    d = wert("drehung_wahl") or wert("anzeige_drehung")
    neu["anzeige_drehung"] = int(d) if d in ("0", "90", "180", "270") else None
    try:
        neu["anzeige_fuer"] = int(wert("anzeige_fuer") or 0)
    except ValueError:
        neu["anzeige_fuer"] = 0
    if not 0 <= neu["anzeige_fuer"] <= len(lade_config()["pflanzen"]):
        neu["anzeige_fuer"] = 0
    neu["anzeige_an"] = "anzeige_an" in form
    return neu


def anzeige_speichern(form, aktion):
    """aktion "testen": nur ablesen und zeigen; "speichern": Felder, Drehung, an/aus übernehmen."""
    neu = anzeige_einstellungen_lesen(form)
    test = dict(lade_config(), **neu)
    erg = None
    if neu["anzeige_temp"] or neu["anzeige_rlf"]:
        erg = anzeige_lesen(Image.open(io.BytesIO(anzeige_foto())).convert("RGB"), test, neu["anzeige_drehung"])
        if erg.get("unsicher") and aktion == "speichern":
            raise ValueError(T("anzeige.fehler_drehung"))
        if not erg.get("unsicher"):
            neu["anzeige_drehung"] = erg["drehung"]
    elif neu["anzeige_an"]:
        raise ValueError(T("anzeige.fehler_kein_feld"))
    if aktion == "speichern":
        if neu["anzeige_an"] and (not neu["anzeige_temp"] or not neu["anzeige_rlf"]):
            raise ValueError(T("anzeige.fehler_beide"))
        cfg = lade_config()
        cfg.update(neu)
        speichere_config(cfg)
        json_schreiben(P().ordner / "anzeige.json", {})
        melde(f"Anzeige ablesen {'an' if neu['anzeige_an'] else 'aus'} (Drehung {neu['anzeige_drehung']}°)")
    return neu, erg


def anzeige_karte():
    """Kleine Karte auf der Klima-Seite (nur Admins): Stand des Ablesens, Link zur Einrichtung."""
    c = lade_config()
    z = anzeige_zustand()
    if not c.get("anzeige_an"):
        text = T("anzeige.aus")
    elif z.get("fehler_seit"):
        text = '<span class="minus">' + T("anzeige.fehler_seit", zeit=html.escape(datum_zeit_kurz(z["fehler_seit"]))) + "</span>"
    elif z.get("zuletzt"):
        l = z["zuletzt"]
        text = T("anzeige.zuletzt", zeit=html.escape(datum_zeit_kurz(l["zeit"])),
                 temp=f'{l.get("temp", 0):g}', rlf=f'{l.get("rlf", 0):g}')
    else:
        text = T("anzeige.wartet")
    return (f'<div class="karte"><div style="display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap">'
            f'<h3 style="margin:0">📟 {T("anzeige.titel")}{hilfe_knopf("anzeige")}</h3>'
            f'<a href="/anzeige"><button type="button">{T("anzeige.einrichten")}</button></a></div>'
            f'<p class="klein" style="margin-bottom:0">{text}</p></div>')


def seite_anzeige(meldung="", fehler=False, werte=None, erg=None):
    c = dict(lade_config(), **(werte or {}))
    e = html.escape
    meldung = f'<p class="{"minus" if fehler else "plus"}"><b>{e(meldung)}</b></p>' if meldung else ""
    feld = lambda art: ",".join(f"{v:g}" for v in (c.get(f"anzeige_{art}") or []))
    # noch nie eingerichtet: Drehung automatisch erkennen lassen
    dreh = c.get("anzeige_drehung") if werte is not None or lade_config().get("anzeige_temp") else None
    drehungen = (f'<option value="">{T("anzeige.drehung_auto")}</option>'
                 + "".join(f'<option value="{d}"{" selected" if dreh == d else ""}>{d}°</option>'
                           for d in (0, 90, 180, 270)))
    fuer = "".join(f'<option value="{i}"{" selected" if c.get("anzeige_fuer", 0) == i else ""}>{e(klima_fuer_text(c, i))}</option>'
                   for i in range(len(c["pflanzen"]) + 1))
    ergebnis = ""
    if erg is not None:
        zeilen = ""
        for art, einheit in (("temp", "°C"), ("rlf", "%")):
            if not c.get(f"anzeige_{art}"):
                continue
            w = erg.get(art)
            wert_text = (f'<b class="plus">{w:g} {einheit}</b>' if w is not None
                         else f'<b class="minus">{T("anzeige.nicht_lesbar")}</b>')
            bild = erg["bilder"].get(art)
            zeilen += (f'<div style="display:flex;gap:12px;align-items:center;margin:6px 0;flex-wrap:wrap">'
                       f'<span style="min-width:150px">{T("klima." + art)}: {wert_text}</span>'
                       + (f'<img src="{bild_daten_url(bild, 220)}" alt="" style="max-height:70px;background:#000;border-radius:4px">' if bild else "")
                       + "</div>")
        wahl = ""
        if erg.get("unsicher"):
            knoepfe = "".join(
                f'<button form="anzeige-form" name="drehung_wahl" value="{d}" style="margin:4px 6px 0 0">{d}°: '
                f'{"–" if t is None else f"{t:g} °C"} · {"–" if r is None else f"{r:g} %"}</button>'
                for d, t, r in erg["unsicher"])
            wahl = f'<p class="minus"><b>{T("anzeige.unsicher")}</b></p><p>{knoepfe}</p>'
        ergebnis = (f'<div class="karte" id="anz-ergebnis"><h3 style="margin-top:0">🔎 {T("anzeige.ergebnis", drehung=erg["drehung"])}</h3>{wahl}{zeilen}'
                    f'<p class="klein">{T("anzeige.ergebnis_text")}</p></div>')
    js_text = lambda t: json.dumps(t).replace("<", "\\u003c")
    laedt, fehler_text = js_text(T("anzeige.laedt")), js_text(T("anzeige.foto_fehler"))
    js = (f"<script>var LAEDT={laedt},FEHLER={fehler_text};</script>"
          + """<script>
(function(){
 var bild=document.getElementById("anz-bild"),rahmen=document.getElementById("anz-rahmen"),start=null;
 function feld(){return document.querySelector('input[name="anz-feld"]:checked').value}
 function zeigen(){["temp","rlf"].forEach(function(a){
   var v=document.getElementById("anzeige_"+a).value.split(",").map(Number),k=document.getElementById("kasten-"+a);
   if(v.length!=4||isNaN(v[0])){k.hidden=true;return}
   k.hidden=false;k.style.left=v[0]*100+"%";k.style.top=v[1]*100+"%";k.style.width=(v[2]-v[0])*100+"%";k.style.height=(v[3]-v[1])*100+"%";});}
 function pos(ev){var r=bild.getBoundingClientRect();return[Math.min(1,Math.max(0,(ev.clientX-r.left)/r.width)),Math.min(1,Math.max(0,(ev.clientY-r.top)/r.height))]}
 rahmen.addEventListener("pointerdown",function(ev){ev.preventDefault();start=pos(ev);rahmen.setPointerCapture(ev.pointerId)});
 rahmen.addEventListener("pointermove",function(ev){if(!start)return;var p=pos(ev);
   document.getElementById("anzeige_"+feld()).value=[Math.min(start[0],p[0]),Math.min(start[1],p[1]),Math.max(start[0],p[0]),Math.max(start[1],p[1])].map(function(x){return x.toFixed(4)}).join(",");zeigen()});
 rahmen.addEventListener("pointerup",function(){start=null;var f=document.querySelectorAll('input[name="anz-feld"]');
   if(f[0].checked&&!document.getElementById("anzeige_rlf").value){f[1].checked=true}});
 document.getElementById("anz-loeschen").addEventListener("click",function(){document.getElementById("anzeige_"+feld()).value="";zeigen()});
 // Neues Foto: nur das Bild tauschen – die gesetzten Rahmen bleiben stehen und lassen sich danach anpassen
 var neu=document.getElementById("anz-neu"),hinweis=document.getElementById("anz-neu-text"),hinweisText=hinweis.textContent;
 neu.addEventListener("click",function(){
   neu.disabled=true;hinweis.textContent=LAEDT;bild.style.opacity=".45";
   var b=new Image();
   b.onload=function(){bild.src=b.src;bild.style.opacity="";neu.disabled=false;hinweis.textContent=hinweisText;var e=document.getElementById("anz-ergebnis");if(e)e.hidden=true};
   b.onerror=function(){bild.style.opacity="";neu.disabled=false;hinweis.textContent=FEHLER};
   b.src=bild.src.split("?")[0]+"?neu=1&t="+Date.now();
 });
 zeigen();
})();
</script>""")
    kasten = lambda art, farbe: (f'<div id="kasten-{art}" hidden style="position:absolute;border:3px solid {farbe};'
                                 f'pointer-events:none;box-sizing:border-box"><span style="background:{farbe};color:#fff;'
                                 f'font-size:12px;padding:0 4px;position:absolute;top:-18px;left:-3px">{T("klima." + art + "_kurz")}</span></div>')
    inhalt = f"""{ergebnis}<div class="karte"><h3 style="margin-top:0">📟 {T("anzeige.titel")}{hilfe_knopf("anzeige")}</h3>{meldung}
<p>{T("anzeige.text")}</p>
<form method="post" action="/anzeige" id="anzeige-form">
<p><label style="display:inline"><input type="radio" name="anz-feld" value="temp" checked> {T("anzeige.feld_temp")}</label> &nbsp;
<label style="display:inline"><input type="radio" name="anz-feld" value="rlf"> {T("anzeige.feld_rlf")}</label> &nbsp;
<button type="button" id="anz-loeschen">{T("anzeige.feld_loeschen")}</button></p>
<div id="anz-rahmen" style="position:relative;display:inline-block;max-width:100%;touch-action:none;cursor:crosshair;user-select:none">
<img id="anz-bild" src="/anzeige.jpg?t={int(time.time())}" alt="" draggable="false" style="display:block;max-width:100%;height:auto">
{kasten("temp", "#d9480f")}{kasten("rlf", "#1971c2")}</div>
<p style="display:flex;gap:10px;align-items:center;flex-wrap:wrap"><button type="button" id="anz-neu">📷 {T("anzeige.neues_foto")}</button>
<span class="klein" id="anz-neu-text">{T("anzeige.neues_foto_hilfe")}</span></p>
<p class="klein">{T("anzeige.ziehen")}</p>
<input type="hidden" id="anzeige_temp" name="anzeige_temp" value="{feld("temp")}">
<input type="hidden" id="anzeige_rlf" name="anzeige_rlf" value="{feld("rlf")}">
<div class="zwei" style="gap:0 12px"><div><label>{T("anzeige.drehung")}</label><select name="anzeige_drehung">{drehungen}</select></div>
<div><label>{T("anzeige.fuer")}</label><select name="anzeige_fuer">{fuer}</select></div></div>
<label><input type="checkbox" name="anzeige_an"{" checked" if c.get("anzeige_an") else ""}> {T("anzeige.an")}</label>
<p style="display:flex;gap:8px;flex-wrap:wrap"><button name="aktion" value="testen">🔎 {T("anzeige.testen")}</button>
<button name="aktion" value="speichern">{T("knopf.speichern")}</button></p></form></div>{js}"""
    return seite(T("anzeige.titel"), inhalt, aktiv="klima")
