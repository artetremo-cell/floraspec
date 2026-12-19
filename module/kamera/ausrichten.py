# Kern-Modul „kamera“ von FloraSpec: Pflanzen im Bild markieren.
# Läuft im gemeinsamen Namensraum (modul.json → "bausteine"); Regeln: bausteine/README.md, Abschnitt „Kern-Module“.

def seite_ausrichten(meldung=""):
    """Frisches Foto anzeigen, Pflanzen anklicken – beim Einrichten, nach dem Umhängen oder zum Korrigieren."""
    c = lade_config()
    n = len(c["pflanzen"])
    if c["einrichtung"] and not c["grow_laeuft"]:
        modus, alt = "start", []
    elif umhaengen_pause():
        modus, alt = "umhaengen", punkte_fuer() or []
    elif c["grow_laeuft"]:
        modus, alt = "korrigieren", punkte_fuer() or []
    else:
        return seite(T("seite.markieren"), f'<div class="karte"><p>{T("ausrichten.kein_grow")} '
                     f'<a href="/einrichten">{T("hinweis.kein_grow.knopf")}</a></p></div>', hinweise=False)
    titel = {"start": T("ausrichten.titel_start"), "umhaengen": T("ausrichten.titel_umhaengen"),
             "korrigieren": T("ausrichten.titel_korrigieren")}[modus]
    knopf = {"start": T("ausrichten.knopf_start"), "umhaengen": T("ausrichten.knopf_umhaengen"),
             "korrigieren": T("ausrichten.knopf_korrigieren")}[modus]
    erklaerung = T("ausrichten.erklaerung_mehrere") if n > 1 else T("ausrichten.erklaerung_eine")
    zusatz = ""
    if modus == "umhaengen":
        roi_gesetzt = c["roi"] != [0.0, 0.0, 1.0, 1.0]
        zusatz = (f'<label>{T("ausrichten.notiz")}</label><input type="text" name="notiz" maxlength="200">'
                  f'<label><input type="checkbox" name="roi_zuruecksetzen" {"checked" if roi_gesetzt else ""}>'
                  f' {T("ausrichten.roi_zurueck")}{" " + T("ausrichten.roi_gesetzt") if roi_gesetzt else ""}</label>')
    # „</“ maskieren: Ein Pflanzenname wie „</script>“ darf das Skript nicht beenden
    js = lambda v: json.dumps(v).replace("<", "\\u003c")
    namen = js([p["name"] for p in c["pflanzen"]])
    texte = js({"klick": T("ausrichten.js_klick"), "alle": T("ausrichten.js_alle"),
                "eine": T("ausrichten.js_eine"), "fehlt": T("ausrichten.js_fehlt"),
                "holen": T("ausrichten.foto_holen"), "weg": T("ausrichten.kamera_weg")})
    return seite(T("seite.markieren"), f"""<div class="karte"><h2 style="margin-top:0">{titel}{hilfe_knopf("ausrichten")}</h2>
{f'<p class="minus"><b>{html.escape(meldung)}</b></p>' if meldung else ""}
<p>{T("ausrichten.anleitung")} {erklaerung}</p>{live_html()}
<p><button type="button" {bei_ereignis("click", "neuesFoto")}>{T("ausrichten.neues_foto")}</button>
{f'<button type="button" {bei_ereignis("click", "letzterWeg")}>{T("ausrichten.letzte_weg")}</button> ' if n > 1 else ""}<button type="button" class="gefahr" {bei_ereignis("click", "alleWeg")}>{T("ausrichten.loeschen")}</button>
<b id="ansage" style="margin-left:10px"></b></p>
<div style="position:relative;max-width:800px">
<img id="bild" src="/vorschau.jpg" style="width:100%;border-radius:8px;cursor:crosshair;display:block;min-height:120px;background:var(--bg)"
 alt="">
<div id="marken" style="position:absolute;inset:0;pointer-events:none"></div></div>
<form method="post" action="/ausrichten" {bei_ereignis("submit", "pruefen")}>
<input type="hidden" name="punkte" id="punkte">{zusatz}
<p><button>{knopf}</button> <a href="/">{T("knopf.abbrechen")}</a></p></form></div>
{SKRIPT}
const n={n}, gr=n>4?22:28, namen={namen}, farben={json.dumps([pflanzen_farbe(i) for i in range(1, MAX_PFLANZEN + 1)])}, texte={texte};
let pts={json.dumps([p for p in alt if p])};
const bild=document.getElementById('bild');
bild.alt=texte.holen;
bild.addEventListener('error',()=>{{bild.alt=texte.weg}});
if(bild.complete&&!bild.naturalWidth)bild.alt=texte.weg;
function neuesFoto(){{bild.alt=texte.holen;bild.src=bild.src.split('?')[0]+'?t='+Date.now()}}
function zeichnen(){{
 document.getElementById('marken').innerHTML=pts.map((p,i)=>`<div style="position:absolute;left:${{p[0]*100}}%;top:${{p[1]*100}}%;
 transform:translate(-50%,-50%);width:${{gr}}px;height:${{gr}}px;border-radius:50%;background:${{farben[i]}};border:2px solid #fff;
 color:${{farben[i]=='#8c97a3'?'#000':'#fff'}};font-weight:700;font-size:${{n>4?12:16}}px;text-align:center;line-height:${{gr}}px;box-shadow:0 0 4px #000">${{i+1}}</div>`).join('');
 document.getElementById('punkte').value=pts.map(p=>p[0].toFixed(4)+','+p[1].toFixed(4)).join(';');
 document.getElementById('ansage').textContent=pts.length<n?
  texte.klick.replace('{{name}}',namen[pts.length]).replace('{{nr}}',pts.length+1).replace('{{n}}',n):
  (n>1?texte.alle:texte.eine);
}}
bild.addEventListener('click',e=>{{const r=bild.getBoundingClientRect(),p=[(e.clientX-r.left)/r.width,(e.clientY-r.top)/r.height];
 if(pts.length<n)pts.push(p);else{{let j=0,d=9;pts.forEach((q,i)=>{{const dd=(q[0]-p[0])**2+(q[1]-p[1])**2;if(dd<d){{d=dd;j=i}}}});pts[j]=p}}
 zeichnen()}});
function pruefen(){{if(n>1&&pts.length<n){{alert(texte.fehlt.replace('{{n}}',n));return false}}return true}}
aktion({{neuesFoto:neuesFoto,pruefen:pruefen,letzterWeg:()=>{{pts.pop();zeichnen()}},alleWeg:()=>{{pts=[];zeichnen()}}}});
zeichnen();
</script>""", hinweise=False)


def punkte_lesen(text, n):
    """'x,y;x,y' → [[x, y], …] (Anteile 0–1). Eine Pflanze: Markierung freiwillig (None)."""
    pts = []
    for teil in filter(None, text.split(";")):
        try:
            x, y = (float(v) for v in teil.split(","))
        except ValueError:
            raise ValueError(T("fehler.markierung_unlesbar")) from None
        if not (0 <= x <= 1 and 0 <= y <= 1):
            raise ValueError(T("fehler.markierung_aussen"))
        pts.append([round(x, 4), round(y, 4)])
    if len(pts) > n or (n > 1 and len(pts) != n):
        raise ValueError(T("fehler.markierung_anzahl", n=n))
    return pts or None


def ausrichten_speichern(form):
    c = lade_config()
    wert = lambda k: form.get(k, [""])[0].strip()
    punkte = punkte_lesen(wert("punkte"), len(c["pflanzen"]))
    if c["einrichtung"] and not c["grow_laeuft"]:
        grow_starten(punkte)
    elif umhaengen_pause():
        umhaengen_fertig(wert("notiz"), "roi_zuruecksetzen" in form, punkte)
    elif c["grow_laeuft"]:
        punkte_korrigieren(punkte)
    else:
        raise ValueError(T("fehler.kein_grow"))
