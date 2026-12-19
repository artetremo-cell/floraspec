# Baustein von FloraSpec: Einrichten: neue Kamera, neuer Grow, Pflanzen markieren.
# Kein eigenständiges Modul: floraspec.py lädt alle Bausteine der Reihe nach in einen gemeinsamen
# Namensraum (wie früher die eine große Datei). Reihenfolge und Übersicht: bausteine/README.md

def startprotokoll(c):
    tage = lambda v: f"nach {v} Tagen löschen" if int(v or 0) else "nie löschen"
    gn = f" „{c['grow_name']}“" if c["grow_name"] else ""
    herkunft = {"samen": " (Samen)", "steckling": " (Steckling)"}
    return (f"Startprotokoll Grow{gn}: {len(c['pflanzen'])} Pflanze(n) – "
            + ", ".join(f"{i}. {p['name']} [{sorte_text(p)}]{herkunft.get(p.get('herkunft', ''), '')}"
                        + (f" gesetzt {p['keimung']}" if p.get("keimung") else "")
                        for i, p in enumerate(c["pflanzen"], 1))
            + f"; Standort {c.get('standort', 'innen')}, {c.get('licht_art', 'kunstlicht')}"
            + (f", Lampe {c['lampe']}" if c.get("lampe") else "")
            + (f", Ort {c.get('ort') or '?'} ({c['koordinaten']})" if c.get("koordinaten") and c.get("licht_art") == "tageslicht" else "")
            + f"; Licht {licht_text(c)}; Kamera {c['kamera_url']}, Foto alle {c['intervall_minuten']} Min.; "
            f"Tagesfoto {c['archiv_uhrzeit']} → {c['archiv_ordner']}; Arbeitsfotos {tage(c['arbeitsfotos_tage'])}, "
            f"Tagesfotos {tage(c['tagesfotos_tage'])}; Warnungen: Kamera nach {c['kamera_warnung_minuten']} Min., "
            f"Licht {'an' if c['licht_ueberwachen'] else 'aus'}, Gelb ab {c['gelb_warnung_prozent']:g} %, "
            f"Sprung ab {c['sprung_warnung_prozent']:g} %, Desktop-Meldung {'an' if c['benachrichtigen'] else 'aus'}")


def seite_einrichten(meldung="", form=None):
    """Einrichtung: neue Kamera (alle Einstellungen) oder neuer Grow (Pflanzen und Licht)."""
    kam = _aktuell.get()
    if kam is None:
        c = copy.deepcopy(STANDARD)
        c["name"] = T("kamera.standardname", nr=len(KAMERAS) + 1)
        c["pflanzen"] = [{"name": T("pflanze.standardname", nr=1), "art": ""}]
        c["archiv_ordner"] = ""
        if KAMERAS:
            c["kamera_url"] = f"https://floraspec-cam{len(KAMERAS) + 1}.local"
        abschnitte = ABSCHNITTE
        erst = not KAMERAS
        titel = T("einrichten.willkommen") if erst else T("einrichten.neue_kamera")
        intro = f"<p>{T('einrichten.intro')}</p>"
        if erst:
            intro = f"<p>{T('einrichten.intro_erst')}</p>" + intro
    else:
        if ansicht_einfach():
            return seite_einrichten_einfach(meldung, form)
        c = lade_config()
        if c["grow_laeuft"]:
            return seite(T("seite.neuer_grow"), f'<div class="karte"><p>{T("einrichten.laeuft_schon")}</p></div>')
        if not form:
            c["grow_name"] = ""
        abschnitte = ("pflanzen", "licht")
        titel = T("einrichten.neuer_grow")
        tage = lambda v: T("einrichten.loeschen_nach", n=v) if int(v or 0) else T("einrichten.nie_loeschen")
        intro = (f"<p>{T('einrichten.grow_intro')}</p><p class=\"klein\">"
                 + T("einrichten.bleibt", n=c["intervall_minuten"], uhr=c["archiv_uhrzeit"],
                     ordner=html.escape(c["archiv_ordner"]), arbeit=tage(c["arbeitsfotos_tage"]),
                     tages=tage(c["tagesfotos_tage"]))
                 + "</p>")
    if form:
        c = form_werte(c, form)
    gemerkt = tagebuch_gemerkt_html(mit_knopf=False) if kam else ""
    frei = ""
    if kam and modul_an("freecam"):
        frei = f"""<div class="karte"><h3 style="margin-top:0">📹 {T("frei.statt_titel")}{hilfe_knopf("freecam")}</h3>
<p>{T("frei.statt_text")}</p><form method="post" action="/modus" style="margin:0;display:flex;gap:8px;flex-wrap:wrap">
<button name="modus" value="frei">📹 {T("frei.statt_knopf")}</button>
{f'<button name="modus" value="tracker" class="zweit">🪰 {T("tracker.statt_knopf")}</button>' if modul_an("tracker") and modul_an("freecam") else ""}</form>
{f'<p class="klein" style="margin-bottom:0">{T("tracker.statt_text")}</p>' if modul_an("tracker") and modul_an("freecam") else ""}</div>"""
    return seite(titel, gemerkt + f"""<div class="karte"><h2 style="margin-top:0">{titel}{hilfe_knopf("einrichten")}</h2>{intro}
{f'<p class="minus"><b>{html.escape(meldung)}</b></p>' if meldung else ""}
<form method="post" action="/einrichten">{formular(c, abschnitte, anzahl_waehlbar=True, schritte=True, ohne_kamera=kam is None)}
<p><button>{T("einrichten.weiter")}</button></p></form></div>{frei}""", hinweise=False)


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
<p><button type="button" onclick="neuesFoto()">{T("ausrichten.neues_foto")}</button>
{f'<button type="button" onclick="pts.pop();zeichnen()">{T("ausrichten.letzte_weg")}</button> ' if n > 1 else ""}<button type="button" class="gefahr" onclick="pts=[];zeichnen()">{T("ausrichten.loeschen")}</button>
<b id="ansage" style="margin-left:10px"></b></p>
<div style="position:relative;max-width:800px">
<img id="bild" src="/vorschau.jpg" style="width:100%;border-radius:8px;cursor:crosshair;display:block;min-height:120px;background:var(--bg)"
 alt="" onerror="this.alt=texte.weg">
<div id="marken" style="position:absolute;inset:0;pointer-events:none"></div></div>
<form method="post" action="/ausrichten" onsubmit="return pruefen()">
<input type="hidden" name="punkte" id="punkte">{zusatz}
<p><button>{knopf}</button> <a href="/">{T("knopf.abbrechen")}</a></p></form></div>
<script>
const n={n}, gr=n>4?22:28, namen={namen}, farben={json.dumps([pflanzen_farbe(i) for i in range(1, MAX_PFLANZEN + 1)])}, texte={texte};
let pts={json.dumps([p for p in alt if p])};
const bild=document.getElementById('bild');
bild.alt=texte.holen;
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


def kamera_anlegen(form):
    """Erste Einrichtung einer Kamera: alle Einstellungen, danach Pflanzen markieren."""
    c = copy.deepcopy(STANDARD)
    c["archiv_ordner"] = ""
    neu = formular_lesen(form, c, ABSCHNITTE, anzahl_waehlbar=True)
    with config_sperre:
        roh = lade_gesamt()
        vorhanden = {e["id"] for e in roh["kameras"]}
        n = 1
        while f"kamera-{n}" in vorhanden or (KAMERA_ORDNER / f"kamera-{n}").exists():
            n += 1
        kid = f"kamera-{n}"
        if neu["kamera_url"]:
            roh["kameras"].append({"id": kid, **neu, "grow_laeuft": False, "einrichtung": "ausrichten"})
        else:       # Grow ohne Kamera (Tagebuch, Klima, Kalender; Kamera oder Sensoren später zuordnen): läuft sofort
            roh["kameras"].append({"id": kid, **neu, "grow_laeuft": True, "einrichtung": "",
                                   "grow_start": datetime.now().replace(microsecond=0).isoformat()})
        speichere_gesamt(roh)
    kam = kamera_starten(kid)
    token = _aktuell.set(kam)
    try:
        melde(f"Kamera „{neu['name']}“ angelegt ({neu['kamera_url']})")
        melde(startprotokoll(lade_config()))
    finally:
        _aktuell.reset(token)
    melde(f"Kamera „{neu['name']}“ angelegt ({kid})")
    return kam


def grow_einrichten(form):
    """Neuer Grow an einer eingerichteten Kamera: Pflanzen und Lichtplan, dann markieren."""
    c = lade_config()
    if c["grow_laeuft"]:
        raise ValueError(T("fehler.grow_laeuft"))
    c.update(formular_lesen(form, c, ("pflanzen", "licht"), anzahl_waehlbar=True))
    c["einrichtung"] = "ausrichten"
    speichere_config(c)
    melde(startprotokoll(c))
