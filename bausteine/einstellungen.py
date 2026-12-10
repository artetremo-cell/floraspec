# Baustein von FloraSpec: Einstellungen: Formular, Prüfen, Reiter Grow/Kamera, System-Seite, Änderungsprotokoll.
# Kein eigenständiges Modul: floraspec.py lädt alle Bausteine der Reihe nach in einen gemeinsamen
# Namensraum (wie früher die eine große Datei). Reihenfolge und Übersicht: bausteine/README.md

def formular(c, abschnitte, anzahl_waehlbar=False, schritte=False, loeschen=False, ohne_kamera=False):
    """Eingabefelder für Einrichtung und Einstellungen – dieselben Felder an beiden Stellen.
    loeschen=True (nur Einstellungen): Knöpfe zum Löschen der Messbilder bei der Aufbewahrung."""
    e = html.escape

    def feld(name, titel, wert, typ="text", extra="", hilfe=""):
        if isinstance(wert, float) and wert.is_integer():
            wert = int(wert)                # 33 statt 33.0
        return (f'<label>{titel}</label><input type="{typ}" name="{name}" '
                f'value="{e("" if wert is None else str(wert))}" {extra}>'
                + (f'<div class="klein">{hilfe}</div>' if hilfe else ""))

    def haken(name, titel, an):
        return f'<label><input type="checkbox" name="{name}" {"checked" if an else ""}> {titel}</label>'

    teile = []
    if "kamera" in abschnitte and not darf("kameras"):
        # Adresse und Passwort der Kamera nur mit dem Recht „Kameras“: Wer die Adresse auf ein fremdes Gerät
        # umbiegen kann, bekäme sonst beim nächsten Foto das Kamera-Passwort geschickt.
        teile.append((T("form.kamera"),
                      feld("name", T("form.kamera_name"), c["name"],
                           extra=f'required maxlength="60" placeholder="{T("form.kamera_name_bsp")}"')
                      + f'<label>{T("form.kamera_url")}</label><input type="text" value="{e(c["kamera_url"] or "")}" disabled>'
                      + f'<div class="klein">{T("form.kamera_nur_recht")}</div>'))
    elif "kamera" in abschnitte:
        teile.append((T("form.kamera"),
                      feld("name", T("form.kamera_name"), c["name"],
                           extra=f'required maxlength="60" placeholder="{T("form.kamera_name_bsp")}"')
                      + (f'<label style="font-weight:400"><input type="checkbox" name="ohne_kamera" id="ohne-kamera"'
                         f'{" checked" if c.get("_ohne_kamera") else ""} onchange="var u=this.form.kamera_url;u.required=!this.checked;'
                         f'u.disabled=this.checked"> {T("form.ohne_kamera")}</label><div class="klein">{T("form.ohne_kamera_hilfe")}</div>'
                         if ohne_kamera else "")
                      + feld("kamera_url", T("form.kamera_url"), c["kamera_url"],
                             extra=('required ' if c["kamera_url"] or not loeschen else '') + 'placeholder="https://floraspec-cam1.local"',
                             hilfe=T("form.kamera_url_hilfe"))
                      + f'<label>{T("form.kamera_passwort")}</label><input type="password" name="kamera_passwort" '
                        f'autocomplete="new-password" placeholder="{e(T("form.kamera_passwort_gespeichert") if c.get("kamera_passwort") else "")}">'
                      + f'<div class="klein">{T("form.kamera_passwort_hilfe")}</div>'
                      + (kamera_sicherheit_html(c) if loeschen else "")))
    if "pflanzen" in abschnitte:
        n = len(c["pflanzen"])
        inhalt = feld("grow_name", T("form.grow_name"), c["grow_name"],
                      extra=f'maxlength="60" placeholder="{T("form.grow_name_bsp")}"', hilfe=T("form.grow_name_hilfe"))
        if anzahl_waehlbar:
            opts = "".join(f'<option value="{i}"{" selected" if i == n else ""}>{i}</option>'
                           for i in range(1, MAX_PFLANZEN + 1))
            inhalt += (f'<label>{T("form.anzahl")}</label>'
                       f'<select name="anzahl" onchange="pflanzenZeigen(this.value)">{opts}</select>'
                       f'<div class="klein">{T("form.anzahl_hilfe")}</div>')
        for i in range(1, MAX_PFLANZEN + 1):
            if i > n and not anzahl_waehlbar:
                break
            name = c["pflanzen"][i - 1]["name"] if i <= n else T("pflanze.standardname", nr=i)
            herkunft = c["pflanzen"][i - 1].get("herkunft", "") if i <= n else ""
            typ = c["pflanzen"][i - 1].get("typ", "") if i <= n else ""
            hk = "".join(f'<option value="{h}"{" selected" if h == herkunft else ""}>{herkunft_text(h, leer=True)}</option>'
                         for h in HERKUNFT)
            inhalt += (f'<div class="pfl" data-nr="{i}"{"" if i <= n else " style=display:none"}>'
                       '<div style="display:grid;grid-template-columns:1fr auto;gap:0 10px;align-items:end"><div>'
                       + feld(f"pflanze{i}", f'<span style="color:{pflanzen_farbe(i)}">●</span> '
                              + T("form.pflanze_name", nr=i), name, extra='maxlength="40"')
                       + f'</div><div><label>{T("form.herkunft")}</label><select name="herkunft{i}" '
                       f'onchange="pflanzeExtras({i})">{hk}</select></div></div>'
                       + f'<div id="keim{i}">'
                       + feld(f"keimung{i}", T("form.keimung"), c["pflanzen"][i - 1].get("keimung", "") if i <= n else "",
                              "date", f'max="{date.today().isoformat()}"', hilfe=T("form.keimung_hilfe")) + '</div>'
                       + '<div class="zwei" style="gap:0 10px"><div>'
                       + feld(f"art{i}", T("form.art"), c["pflanzen"][i - 1].get("art", "") if i <= n else "",
                              extra=f'maxlength="40" list="arten" placeholder="{html.escape(T("form.art_bsp"))}" oninput="pflanzeExtras({i})"')
                       + f'<div class="klein" id="artprofil{i}"></div>'
                       + '</div><div>'
                       + feld(f"sorte{i}", T("form.sorte"), c["pflanzen"][i - 1].get("sorte", "") if i <= n else "",
                              extra=f'maxlength="80" placeholder="{html.escape(T("form.sorte_bsp"))}"')
                       + '</div></div>'
                       + f'<div id="typ{i}"><label>{T("form.typ")}</label><select name="typ{i}">'
                       + "".join(f'<option value="{x}"{" selected" if x == typ else ""}>{typ_text(x, leer=True)}</option>'
                                 for x in CANNABIS_TYPEN)
                       + '</select></div></div>')
        # Pflanzenart ↔ Pflanzenprofil: Vorschläge zuerst aus den Profilen, darunter je Pflanze, welches Profil passt
        profile = lade_profile()
        arten = list(dict.fromkeys([p["name"] for p in profile.values()]
                                   + [a.strip() for a in T("form.art_vorschlaege").split(",") if a.strip()]))
        inhalt += '<datalist id="arten">' + "".join(f'<option value="{html.escape(a)}">' for a in arten) + '</datalist>'
        wahl = "".join(f'<option value="{e(p["id"])}"{" selected" if c.get("profil") == p["id"] else ""}>{e(p["name"])}</option>'
                       for p in profile.values())
        # „Profil anlegen“: Profile gelten für alle Kameras, die Seite gibt es aber nur unter einer Kamera
        auto = grow_profil({**c, "profil": ""}, profile)
        auto_text = T("pp.automatisch", name=auto["name"]) if auto else T("pp.automatisch_keins")
        anlegen = ("/profile?bearbeiten=" if _aktuell.get() else
                   f"/k/{urllib.parse.quote(next(iter(KAMERAS)))}/profile?bearbeiten=" if KAMERAS else "")
        profil_block = (f'<div style="border-top:1px solid var(--linie);margin-top:14px;padding-top:4px">'
                   '<input type="hidden" name="profil_feld" value="1">'
                   f'<label>📚 {T("pp.profil")}</label><select name="profil" id="pp-wahl" onchange="ppAnzeigen()">'
                   f'<option value=""{"" if c.get("profil") in profile else " selected"}>{e(auto_text)}</option>{wahl}</select>'
                   f'<label>{T("form.startphase")}</label><select name="phase" id="pp-phase">'
                   f'<option value="">{T("klima.phase_keine")}</option>'
                   + "".join(f'<option value="{e(ph["id"])}"{" selected" if ph["id"] == c.get("phase") else ""}>{e(ph["name"])}</option>'
                             for ph in (grow_profil(c, profile) or {}).get("phasen", []))
                   + '</select>'
                   f'<div class="klein">{T("form.profil_hilfe")}</div>'
                   + (f'<a id="pp-anlegen" href="{e(anlegen)}" hidden></a>' if anlegen else "") + '</div>')
        pp_daten = [{"id": p["id"], "name": p["name"], "namen": p["namen"],
                     "phasen": [[ph["id"], ph["name"]] for ph in p["phasen"]]} for p in profile.values()]
        pp_texte = {"passt": T("form.art_profil", name="{name}"), "keins": T("form.art_kein_profil", art="{art}"),
                    "anlegen": T("form.profil_anlegen"), "auto": T("pp.automatisch", name="{name}"),
                    "auto_keins": T("pp.automatisch_keins"), "phase_keine": T("klima.phase_keine")}
        js = js_wert          # maskiert jedes „<“ (nicht nur „</“) – siehe oberflaeche.py
        profil_block += ("<script>const ppDaten=" + js(pp_daten) + ",ppTexte=" + js(pp_texte)
                   + ",ppStandard=" + js(ART_STANDARD) + ",ppPhase=" + js(c.get("phase", "")) + ",ppMax=" + str(MAX_PFLANZEN) + """;
function ppFuer(art){const a=(art.trim()||ppStandard).toLowerCase();return ppDaten.find(p=>p.namen.includes(a))}
function ppAnzeigen(){const s=document.querySelector('[name=anzahl]'),n=s?+s.value:document.querySelectorAll('.pfl').length;
let auto=null;for(let i=1;i<=ppMax;i++){const a=document.querySelector('[name=art'+i+']'),d=document.getElementById('artprofil'+i);
if(!a||!d)continue;if(!(a.value.trim()||ppStandard)){d.replaceChildren();continue}const p=ppFuer(a.value);if(i<=n&&p&&!auto)auto=p;d.replaceChildren();
const z=document.getElementById('pp-anlegen');if(p){d.textContent='📚 '+ppTexte.passt.replace('{name}',p.name)}else{
d.append(ppTexte.keins.replace('{art}',a.value.trim()||ppStandard)+' ');if(!z)continue;const l=document.createElement('a');
l.href=z.href+'&name='+encodeURIComponent(a.value.trim()||ppStandard)+'#editor';
l.target='_blank';l.rel='noopener';l.textContent=ppTexte.anlegen;d.append(l)}}
const w=document.getElementById('pp-wahl'),o=w.options[0];o.textContent=auto?ppTexte.auto.replace('{name}',auto.name):ppTexte.auto_keins;
const p=w.value?ppDaten.find(x=>x.id==w.value):auto,ph=document.getElementById('pp-phase'),alt=ph.value||ppPhase;
const l=p?p.phasen:[];ph.replaceChildren(new Option(ppTexte.phase_keine,''),...l.map(x=>new Option(x[1],x[0])));
ph.value=l.some(x=>x[0]==alt)?alt:(l.length?l[0][0]:'');ph.disabled=!l.length}
document.addEventListener('input',ev=>{if(/^art\\d+$/.test(ev.target.name||''))ppAnzeigen()});
document.addEventListener('change',ev=>{if((ev.target.name||'')=='anzahl')ppAnzeigen()});
ppAnzeigen()</script>""")
        inhalt += ("<script>const cannabisNamen=" + json.dumps(CANNABIS_NAMEN) + ";"
                   "function pflanzeExtras(i){const h=document.querySelector('[name=herkunft'+i+']'),"
                   "a=document.querySelector('[name=art'+i+']'),k=document.getElementById('keim'+i),"
                   "t=document.getElementById('typ'+i);if(!h||!a)return;"
                   "k.style.display=h.value=='samen'?'':'none';"
                   "t.style.display=cannabisNamen.includes((a.value.trim()||" + json.dumps(ART_STANDARD) + ").toLowerCase())?'':'none'}"
                   f"for(let i=1;i<={MAX_PFLANZEN};i++)pflanzeExtras(i)</script>")
        # viele gleiche Pflanzen (z. B. eine Aussaat): Angaben von Pflanze 1 auf alle übertragen
        inhalt += (f'<p id="wie1"{"" if n > 1 or anzahl_waehlbar else " hidden"}><button type="button" onclick="wieEins()">'
                   f'{T("form.wie_pflanze1")}</button></p>'
                   "<script>function wieEins(){const s=document.querySelector('[name=anzahl]'),"
                   f"n=s?+s.value:{n};for(let i=2;i<=n;i++){{for(const f of ['art','sorte','herkunft','keimung','typ'])"
                   "{const q=document.querySelector('[name='+f+'1]'),z=document.querySelector('[name='+f+i+']');"
                   "if(q&&z)z.value=q.value}pflanzeExtras(i)}if(window.ppAnzeigen)ppAnzeigen()}</script>")
        if anzahl_waehlbar:
            inhalt += ('<script>function pflanzenZeigen(n){document.querySelectorAll(".pfl").forEach('
                       'd=>d.style.display=+d.dataset.nr<=+n?"":"none");'
                       'document.getElementById("wie1").hidden=+n<2}pflanzenZeigen(document.querySelector("[name=anzahl]").value)</script>')
        else:
            inhalt += f'<div class="klein">{T("form.anzahl_fest")}</div>'
        teile.append((T("form.pflanzen"), inhalt + profil_block))
    if "licht" in abschnitte:
        st = licht_stunden(c)
        an = c["licht_an"] if licht_plan(c) else ""
        presets = "".join(f'<button type="button" onclick="lichtSetzen({h})">{h}/{24 - h}</button> '
                          for h in (24, 20, 18, 16, 12, 6))
        js_texte = json.dumps({"dauer": T("form.licht_js_dauer"), "aus": T("form.licht_js_aus")}).replace("</", "<\\/")
        art = c.get("licht_art") or "kunstlicht"
        texte = {"innen": T("form.standort.innen"), "gewaechshaus": T("form.standort.gewaechshaus"),
                 "aussen": T("form.standort.aussen"),
                 "kunstlicht": T("form.licht_art.kunstlicht"), "tageslicht": T("form.licht_art.tageslicht"),
                 "beides": T("form.licht_art.beides")}
        auswahl = lambda name, werte, jetzt, js: (
            f'<select name="{name}" onchange="{js}">'
            + "".join(f'<option value="{w}"{" selected" if w == jetzt else ""}>{texte[w]}</option>'
                      for w in werte) + '</select>')
        inhalt = ('<div class="zwei"><div>'
                  + f'<label>{T("form.standort")}</label>'
                  + auswahl("standort", STANDORTE, c.get("standort") or "innen", "standortGewaehlt(this.value)")
                  + f'<div class="klein" id="standort_hilfe">{T("form.standort_hilfe")}</div>'
                  + f'</div><div><label>{T("form.licht_art")}</label>'
                  + auswahl("licht_art", LICHTARTEN, art, "lichtartGewaehlt()")
                  + '</div></div><div id="lampe_feld">'
                  + feld("lampe", T("form.lampe"), c.get("lampe", ""), extra=f'maxlength="80" placeholder="{T("form.lampe_bsp")}"')
                  + f'</div><div id="licht_tag"><div class="klein" style="margin-top:10px">{T("form.lichtplan_tageslicht")}</div>'
                  + f'<label>{T("form.ort")}</label><div style="display:flex;gap:8px">'
                  + f'<input type="text" name="ort" value="{e(c.get("ort", ""))}" maxlength="100" '
                    f'placeholder="{e(T("form.ort_bsp"))}" oninput="ortGeaendert()" '
                    'onkeydown="if(event.key==\'Enter\'){event.preventDefault();ortSuchen()}">'
                  + f'<button type="button" onclick="ortSuchen()">{T("form.ort_suchen")}</button></div>'
                  + '<div class="klein" id="ort_treffer"></div>'
                  + feld("koordinaten", T("form.koordinaten"), c.get("koordinaten", ""),
                         extra='maxlength="40" placeholder="52.5, 13.4"', hilfe=T("form.koordinaten_hilfe")) + '</div>'
                  + f'<div id="lichtplan"><div class="klein" id="licht_frei" style="margin-top:10px">{T("form.lichtplan_beides")}</div>'
                  + '<div class="zwei"><div>'
                  + feld("licht_an", T("form.licht_an"), an, "time", 'oninput="lichtInfo()"')
                  + '</div><div>'
                  + feld("licht_stunden", T("form.licht_stunden", min=LICHT_MIN_STUNDEN),
                         "" if st is None else f"{st:g}", "number",
                         f'min="{LICHT_MIN_STUNDEN}" max="24" step="0.25" oninput="lichtInfo()"')
                  + f'</div></div><p>{presets}</p><div class="klein" id="licht_info"></div>'
                  + f'<div class="klein">{T("form.licht_hilfe", min=LICHT_KONTROLLE)}</div></div>'
                  + "<script>const lichtTexte=" + js_texte + """;
function lichtartGewaehlt(){const a=document.querySelector('[name=licht_art]').value;
document.getElementById('lichtplan').style.display=a=='tageslicht'?'none':'';
document.getElementById('lampe_feld').style.display=a=='tageslicht'?'none':'';
document.getElementById('licht_tag').style.display=a=='tageslicht'?'':'none';
document.getElementById('licht_frei').style.display=a=='beides'?'':'none'}
function standortGewaehlt(s){const l=document.querySelector('[name=licht_art]');
if(s!='innen'&&l.value=='kunstlicht')l.value='tageslicht';if(s=='innen'&&l.value=='tageslicht')l.value='kunstlicht';lichtartGewaehlt()}
lichtartGewaehlt();
const ortTexte=""" + json.dumps({"suche": T("form.ort_js_suche"), "keiner": T("form.ort_js_keiner"),
                                  "fehler": T("form.ort_js_fehler")}).replace("</", "<\\/") + """;
function ortGeaendert(){document.querySelector('[name=koordinaten]').value='';document.getElementById('ort_treffer').textContent=''}
function ortSuchen(){const q=document.querySelector('[name=ort]').value.trim(),o=document.getElementById('ort_treffer');
if(!q)return;o.textContent=ortTexte.suche;
fetch('/ort',{method:'POST',headers:{'Content-Type':'application/x-www-form-urlencoded'},body:'q='+encodeURIComponent(q)})
.then(r=>r.json()).then(d=>{if(d.fehler){o.textContent=d.fehler;return}
if(!d.treffer.length){o.textContent=ortTexte.keiner;return}
o.textContent='';d.treffer.forEach(x=>{const b=document.createElement('button');b.type='button';b.textContent=x.name;
b.onclick=()=>{document.querySelector('[name=ort]').value=x.name;document.querySelector('[name=koordinaten]').value=x.koord;
o.textContent='✓ '+x.name+' ('+x.koord+')'};o.appendChild(b);o.append(' ')})}).catch(()=>{o.textContent=ortTexte.fehler})}
function lichtSetzen(h){document.querySelector('[name=licht_stunden]').value=h;lichtInfo()}
function lichtInfo(){const a=document.querySelector('[name=licht_an]').value,
h=parseFloat(document.querySelector('[name=licht_stunden]').value),o=document.getElementById('licht_info');
if(isNaN(h)){o.textContent='';return}
if(h>=24){o.textContent=lichtTexte.dauer;return}
if(!a){o.textContent='';return}
const[s,m]=a.split(':').map(Number),x=(s*60+m+Math.round(h*60))%1440,z=v=>String(v).padStart(2,'0');
o.textContent=lichtTexte.aus.replace('{zeit}',z(Math.floor(x/60))+':'+z(x%60)).replace('{plan}',h+'/'+(24-h))}
lichtInfo()</script>""")
        teile.append((T("form.licht"), inhalt))
    if "fotos" in abschnitte:
        fmt = "".join(f'<option value="{k}"{" selected" if c["datumsformat"] == k else ""}>{v}</option>'
                      for k, v in DATUMSFORMATE.items())
        teile.append((T("form.fotos"),
                      feld("intervall_minuten", T("form.intervall"), c["intervall_minuten"], "number",
                           'required min="5" max="1440"')
                      + feld("archiv_uhrzeit", T("form.archiv_uhrzeit"), c["archiv_uhrzeit"], "time", "required")
                      + feld("archiv_ordner", T("form.archiv_ordner"), c["archiv_ordner"],
                             extra=f'placeholder="{e(T("form.archiv_ordner_leer"))}"')
                      + f'<label>{T("form.datumsformat")}</label><select name="datumsformat">{fmt}</select>'))
    if "belichtung" in abschnitte:
        teile.append((T("form.belichtung"), bild_formular(c, testfoto=loeschen)))
    if "aufbewahrung" in abschnitte:
        teile.append((T("form.aufbewahrung"),
                      feld("arbeitsfotos_tage", T("form.arbeitsfotos_tage"), c["arbeitsfotos_tage"], "number",
                           'required min="0" max="90"')
                      + feld("tagesfotos_tage", T("form.tagesfotos_tage"), c["tagesfotos_tage"], "number",
                             'required min="0" max="90"')
                      + f'<div class="klein">{T("form.aufbewahrung_hilfe")}</div>'
                      + (messbilder_knoepfe() if loeschen else "")))
    if "warnungen" in abschnitte:
        teile.append((T("form.warnungen"),
                      feld("kamera_warnung_minuten", T("form.kamera_warnung"), c["kamera_warnung_minuten"], "number",
                           'required min="10" max="1440"')
                      + haken("licht_ueberwachen", T("form.licht_ueberwachen"), c["licht_ueberwachen"])
                      + feld("gelb_warnung_prozent", T("form.gelb_warnung"), c["gelb_warnung_prozent"], "number",
                             'required min="0" max="100"')
                      + feld("sprung_warnung_prozent", T("form.sprung_warnung"), c["sprung_warnung_prozent"], "number",
                             'required min="0" max="500"')
                      + haken("benachrichtigen", T("form.desktop"), c["benachrichtigen"])))
    if "erkennung" in abschnitte:
        roi = ",".join(f"{v:g}" for v in c["roi"])
        teile.append((T("form.erkennung"),
                      feld("gruen_schwelle", T("form.gruen_schwelle"), c["gruen_schwelle"], "number",
                           'required step="0.01" min="0" max="1"')
                      + feld("min_helligkeit", T("form.min_helligkeit"), c["min_helligkeit"], "number",
                             'required min="0" max="255"')
                      + feld("roi", T("form.roi"), roi, extra="required")
                      + haken("nur_groesste_pflanze", T("form.nur_groesste"), c["nur_groesste_pflanze"])
                      + haken("gelb_ausblenden", T("form.gelb_ausblenden"), c["gelb_ausblenden"])
                      + haken("bewegung_pruefen", T("form.bewegung_pruefen"), c.get("bewegung_pruefen", True))
                      + f'<div class="klein">{T("form.bewegung_hilfe")}</div>'))
    themen = {T("form.kamera"): "kamera", T("form.pflanzen"): "pflanzen", T("form.licht"): "licht",
              T("form.fotos"): "fotos", T("form.belichtung"): "bild", T("form.aufbewahrung"): "aufbewahrung",
              T("form.warnungen"): "warnungen", T("form.erkennung"): "erkennung"}
    knopf = {"kamera": hilfe_knopf("kamera"), "pflanzen": hilfe_knopf("pflanzen"), "licht": hilfe_knopf("licht"),
             "fotos": hilfe_knopf("fotos"), "bild": hilfe_knopf("bild"), "aufbewahrung": hilfe_knopf("aufbewahrung"),
             "warnungen": hilfe_knopf("warnungen"), "erkennung": hilfe_knopf("erkennung")}
    return "".join(f'<fieldset data-bereich="{themen.get(titel, "")}"><legend>{T("form.schritt", i=i, n=len(teile)) + " " if schritte else ""}{titel}'
                   f'{knopf.get(themen.get(titel), "")}</legend>'
                   f'{inhalt}</fieldset>' for i, (titel, inhalt) in enumerate(teile, 1))


def messbilder_knoepfe():
    """Löschknöpfe für die Messbilder. Sie stecken im Einstellungsformular und schicken es per formaction
    woandershin (formnovalidate: Pflichtfelder egal). formaction="/…" bekommt wie action="/…" in seite()
    die Adresse der Kamera vorangestellt."""
    n, groesse = messbilder_info()
    if not n:
        return f'<p class="klein">{T("messbilder.keine")}</p>'
    e = html.escape
    knoepfe = "".join(
        f'<button type="submit" class="gefahr" formaction="/messbilder_loeschen" formnovalidate name="behalten" '
        f'value="{wert}" onclick="return confirm({e(json.dumps(frage))})">{text}</button> '
        for wert, text, frage in (("1", T("messbilder.ausser_24h"), T("messbilder.frage_24h")),
                                  ("7", T("messbilder.ausser_7t"), T("messbilder.frage_7t")),
                                  ("0", T("messbilder.alle"), T("messbilder.frage_alle"))))
    return (f'<p style="margin-bottom:4px"><b>{T("messbilder.stand", n=n, groesse=platz_text(groesse))}</b><br>'
            f'<span class="klein">{T("messbilder.jetzt")}</span></p>'
            f'<p style="display:flex;gap:8px;flex-wrap:wrap;margin-top:4px">{knoepfe}</p>')


def formular_lesen(form, c, abschnitte, anzahl_waehlbar=False, kamera_id=None):
    """Prüft die Eingaben aus formular() und gibt die geänderten Einstellungen zurück.
    Fehler → ValueError mit verständlicher Meldung."""
    wert = lambda k: form.get(k, [""])[0].strip()

    def zahl(k, typ, lo, hi, titel):
        try:
            v = typ(wert(k).replace(",", "."))
        except ValueError:
            raise ValueError(T("fehler.zahl", feld=titel)) from None
        if not lo <= v <= hi:
            raise ValueError(T("fehler.bereich", feld=titel, von=f"{lo:g}", bis=f"{hi:g}"))
        return v

    def uhrzeit(k, titel):
        try:
            h, m = (int(v) for v in wert(k).split(":")[:2])
            if 0 <= h < 24 and 0 <= m < 60:
                return f"{h:02d}:{m:02d}"
        except ValueError:
            pass
        raise ValueError(T("fehler.uhrzeit", feld=titel))

    neu = {}
    if "kamera" in abschnitte:
        neu["name"] = wert("name")[:60]
        if not neu["name"]:
            raise ValueError(T("fehler.kamera_name"))
        if not darf("kameras"):             # ohne Recht „Kameras“ bleiben Adresse und Passwort, wie sie sind
            form = {k: v for k, v in form.items() if k not in ("kamera_url", "kamera_passwort", "ohne_kamera")}
            form["kamera_url"] = [c.get("kamera_url") or ""]
        url = "" if "ohne_kamera" in form else wert("kamera_url").rstrip("/")
        # leer nur, wenn der Eintrag schon keine Kamera hat (sie wurde einem anderen Grow zugeordnet)
        # oder ein Grow ausdrücklich ohne Kamera eingerichtet wird
        if (url or (c.get("kamera_url") and "ohne_kamera" not in form)) and not url.startswith(("http://", "https://")):
            raise ValueError(T("fehler.kamera_url"))
        neu["kamera_url"] = url
        pw = form.get("kamera_passwort", [""])[0]
        if pw:
            if not re.fullmatch(r"[!-~]{1,100}", pw):
                raise ValueError(T("fehler.kamera_passwort"))
            neu["kamera_passwort"] = pw
        if url != c.get("kamera_url"):
            neu["kamera_zertifikat"] = ""      # neue Adresse: Zertifikat beim nächsten Kontakt neu merken
    if "belichtung" in abschnitte:
        neu.update(bild_werte_lesen(lambda k: form[k][0].strip() if k in form else None,
                                    sensor=kamera_info().get("sensor") if _aktuell.get() else None))
    if "pflanzen" in abschnitte:
        n = zahl("anzahl", int, 1, MAX_PFLANZEN, T("feld.anzahl")) if anzahl_waehlbar else len(c["pflanzen"])
        neu["pflanzen"] = []
        for i in range(1, n + 1):
            herkunft = wert(f"herkunft{i}") if wert(f"herkunft{i}") in HERKUNFT else ""
            art = wert(f"art{i}")[:40] or ART_STANDARD
            keimung = ""
            if herkunft == "samen" and wert(f"keimung{i}"):
                try:
                    d = date.fromisoformat(wert(f"keimung{i}"))
                except ValueError:
                    raise ValueError(T("fehler.keimung", nr=i)) from None
                if not (date.today() - timedelta(days=KEIMUNG_MAX_TAGE) <= d <= date.today()):
                    raise ValueError(T("fehler.keimung_bereich", nr=i, tage=KEIMUNG_MAX_TAGE))
                keimung = d.isoformat()
            typ = wert(f"typ{i}") if ist_cannabis(art) and wert(f"typ{i}") in CANNABIS_TYPEN else ""
            neu["pflanzen"].append({"name": wert(f"pflanze{i}")[:40] or T("pflanze.standardname", nr=i),
                                    "herkunft": herkunft, "keimung": keimung, "art": art, "typ": typ,
                                    "sorte": wert(f"sorte{i}")[:80]})
        neu["grow_name"] = ordnername(wert("grow_name"))
        if "profil_feld" in form:                   # Pflanzenprofil und Startphase (wie unter Klima; leer = automatisch)
            profile = lade_profile()
            pid = wert("profil") if wert("profil") in profile else ""
            prof = grow_profil({**c, **neu, "profil": pid}, profile)
            phase = wert("phase") if prof and any(ph["id"] == wert("phase") for ph in prof["phasen"]) else ""
            neu.update(profil=pid, phase=phase)
    if "licht" in abschnitte:
        art = wert("licht_art") if wert("licht_art") in LICHTARTEN else "kunstlicht"
        standort = wert("standort") if wert("standort") in STANDORTE else "innen"
        if standort != (c.get("standort") or "innen"):
            # draußen lässt sich das Klima nicht regeln: Richtwert-Vergleich aus (Kälte-/Hitzewarnung bleibt), sonst an
            neu["klima_vergleich"] = standort != "aussen"
        neu.update(standort=standort, licht_art=art, lampe=wert("lampe")[:80])
        ort, koord = wert("ort")[:100], wert("koordinaten")
        if not koord and ort:
            try:
                koordinaten_lesen(ort)              # Koordinaten ins Ortsfeld getippt
                koord, ort = ort, ""
            except ValueError:
                pass
        if koord:
            try:
                breite, laenge = koordinaten_lesen(koord)
            except ValueError:
                raise ValueError(T("fehler.koordinaten")) from None
            koord = f"{breite:.2f}, {laenge:.2f}"     # auf ~1 km genug, mehr braucht es nicht
        elif ort and art == "tageslicht":
            treffer = ort_suchen(ort)               # „Suchen“ nicht geklickt: ersten Treffer nehmen
            if not treffer:
                raise ValueError(T("fehler.ort_unbekannt", ort=ort))
            ort, koord = treffer[0]["name"], treffer[0]["koord"]
        neu.update(ort=ort, koordinaten=koord)
        if art == "tageslicht" or (art == "beides" and not wert("licht_stunden")):
            neu.update(licht_an="", licht_stunden=None, licht_aus="")      # kein Lichtplan
        else:
            st = zahl("licht_stunden", float, LICHT_MIN_STUNDEN, 24, T("feld.licht_stunden"))
            an = uhrzeit("licht_an", T("feld.licht_an")) if (wert("licht_an") or st < 24) else "00:00"
            aus = (int(an[:2]) * 60 + int(an[3:]) + round(st * 60)) % 1440
            neu.update(licht_an=an, licht_stunden=st, licht_aus=f"{aus // 60:02d}:{aus % 60:02d}")
    if "fotos" in abschnitte:
        neu["intervall_minuten"] = zahl("intervall_minuten", int, 5, 1440, T("feld.intervall"))
        neu["archiv_uhrzeit"] = uhrzeit("archiv_uhrzeit", T("feld.archiv_uhrzeit"))
        neu["archiv_ordner"] = archiv_ordner_lesen(wert("archiv_ordner"), neu.get("name", c["name"]), kamera_id)
        neu["datumsformat"] = wert("datumsformat") if wert("datumsformat") in DATUMSFORMATE else "iso"
    if "aufbewahrung" in abschnitte:
        neu["arbeitsfotos_tage"] = zahl("arbeitsfotos_tage", int, 0, 90, T("feld.arbeitsfotos"))
        neu["tagesfotos_tage"] = zahl("tagesfotos_tage", int, 0, 90, T("feld.tagesfotos"))
    if "warnungen" in abschnitte:
        neu["kamera_warnung_minuten"] = zahl("kamera_warnung_minuten", int, 10, 1440, T("feld.kamera_warnung"))
        neu["licht_ueberwachen"] = "licht_ueberwachen" in form
        neu["gelb_warnung_prozent"] = zahl("gelb_warnung_prozent", float, 0, 100, T("feld.gelb_warnung"))
        neu["sprung_warnung_prozent"] = zahl("sprung_warnung_prozent", float, 0, 500, T("feld.sprung_warnung"))
        neu["benachrichtigen"] = "benachrichtigen" in form
    if "erkennung" in abschnitte:
        neu["gruen_schwelle"] = zahl("gruen_schwelle", float, 0, 1, T("feld.gruen_schwelle"))
        neu["min_helligkeit"] = zahl("min_helligkeit", float, 0, 255, T("feld.min_helligkeit"))
        try:
            roi = [float(v) for v in wert("roi").split(",")]
        except ValueError:
            roi = []
        if len(roi) != 4 or not (0 <= roi[0] < roi[2] <= 1 and 0 <= roi[1] < roi[3] <= 1):
            raise ValueError(T("fehler.roi"))
        neu["roi"] = roi
        neu["nur_groesste_pflanze"] = "nur_groesste_pflanze" in form
        neu["gelb_ausblenden"] = "gelb_ausblenden" in form
        neu["bewegung_pruefen"] = "bewegung_pruefen" in form
    return neu


def archiv_ordner_lesen(text, name, kamera_id):
    """Ordner für Tages- bzw. Freecam-Fotos prüfen und anlegen (leer = Standardordner)."""
    ordner = Path(os.path.expanduser(text)) if text else standard_archiv(name)
    if not ordner.is_absolute():
        raise ValueError(T("fehler.ordner_absolut"))
    for e in lade_gesamt()["kameras"]:
        anderer = e.get("archiv_ordner") or str(standard_archiv(e.get("name", "")))
        if e["id"] != kamera_id and Path(anderer).resolve() == ordner.resolve():
            raise ValueError(T("fehler.ordner_belegt", kamera=e.get("name")))
    ordner.mkdir(parents=True, exist_ok=True)
    return str(ordner)


def form_werte(c, form):
    """Nach einem Eingabefehler das Formular mit dem Eingegebenen wieder füllen."""
    c = copy.deepcopy(c)
    for k, v in form.items():
        if k in c and k != "roi" and not isinstance(c[k], (list, dict, bool)):
            c[k] = v[0]
    try:
        n = int(form.get("anzahl", [len(c["pflanzen"])])[0])
    except ValueError:
        n = len(c["pflanzen"])
    c["pflanzen"] = [{"name": form.get(f"pflanze{i}", [T("pflanze.standardname", nr=i)])[0],
                      "herkunft": form.get(f"herkunft{i}", [""])[0], "art": form.get(f"art{i}", [""])[0],
                      "sorte": form.get(f"sorte{i}", [""])[0], "keimung": form.get(f"keimung{i}", [""])[0],
                      "typ": form.get(f"typ{i}", [""])[0]} for i in range(1, n + 1)]
    if "min_helligkeit" in form:
        c["nur_groesste_pflanze"] = "nur_groesste_pflanze" in form
        c["gelb_ausblenden"] = "gelb_ausblenden" in form
        c["bewegung_pruefen"] = "bewegung_pruefen" in form
    if "belichtung" in form:
        for k, _, art, _, _ in BILD:
            if art == "schalter":
                c[k] = 1 if k in form else 0
    if "gelb_warnung_prozent" in form:
        c["licht_ueberwachen"] = "licht_ueberwachen" in form
        c["benachrichtigen"] = "benachrichtigen" in form
    return c


def update_karte():
    return (f'<div class="karte"><h3 style="margin-top:0">⬆ {T("upd.titel")}{hilfe_knopf("update")}</h3>'
            f'<p>{T("upd.karte_text")}</p><p><a href="/update"><button type="button">⬆ {T("upd.zur_seite")}</button>'
            f'</a></p></div>')


# Einstellungen je Kamera: zwei Reiter (Grow = die Pflanzen, Kamera = das Gerät); was für ganz FloraSpec gilt, steht unter /system.
# (Thema, Symbol) – das Thema ist zugleich der Anker in der Adresse (#licht) und die Suche springt dorthin.
REITER_GROW = (("pflanzen", "🌱"), ("licht", "💡"), ("erkennung", "🔬"), ("tracker", "🔎"), ("abschluss", "📦"))
REITER_KAMERA = (("kamera", "📡"), ("tauschen", "🔁"), ("fotos", "📸"), ("aufbewahrung", "🗂"), ("bild", "🎨"),
                 ("puffer", "💾"), ("firmware", "🔄"))
REITER_FREI = (("frei", "📹"), ("tracker", "🔎"), ("kamera", "📡"), ("bild", "🎨"), ("puffer", "💾"), ("firmware", "🔄"), ("modus", "🌱"))
SYSTEM_BEREICHE = ("kameras", "warnungen", "zugang", "aussehen", "wartung")
SYSTEM_POSTS = ("/telegram", "/netzwerk", "/hintergrund", "/logo", "/speicher")   # gehen auch ohne /k/<id>/
SYSTEM_THEMEN = {"kameras": (("kameraliste", "📷"), ("usb", "🔌"), ("kamera_wlan", "📡"), ("verbund", "🔗"), ("display", "🖥")),
                 "warnungen": (("warnungen", "⚠"), ("telegram", "📨"), ("brand", "🔥"), ("speicher", "💾")),
                 "zugang": (("konten", "👥"), ("netz", "📶")),
                 "aussehen": (("hintergrund", "🖼"),),
                 "wartung": (("update", "⬆"), ("protokoll", "📜"), ("dienst", "⏹"), ("werksreset", "🧨"))}
# alte Anker der Einstellungsseite, die jetzt unter /system liegen
NACH_SYSTEM = {t: b for b, themen in SYSTEM_THEMEN.items() for t, _ in themen if t != "warnungen"} | {
    "netzwerk": "zugang", "warnungen": "warnungen"}
KACHEL_IDS = tuple(dict.fromkeys([t for t, _ in REITER_GROW + REITER_KAMERA + REITER_FREI]
                                 + [t for th in SYSTEM_THEMEN.values() for t, _ in th]))
FORM_BEREICHE = ("kamera", "pflanzen", "licht", "fotos", "bild", "aufbewahrung", "erkennung", "frei")


def reiter_rahmen(reiter, inhalt, titel, hilfe, meldung="", formular_ziel="", umleiten=None):
    """Seite mit Reitern (z. B. Grow | Kamera). reiter: [(id, Titel, ((Thema, Symbol), …))].
    Jedes Stück des Inhalts trägt data-bereich="<Thema>". Die Adresse merkt sich Reiter bzw. Thema (#bild → Reiter
    Kamera, scrollt zu „Bild“), die Zurück-Taste funktioniert, und die Suche springt mit #<feldname> direkt zu einem Feld.
    formular_ziel: Alle Felder der Formular-Themen gehören zu EINEM Formular (form="einst"), gespeichert wird mit der
    Leiste unten. umleiten: {alter Anker: neue Adresse}."""
    e = html.escape
    knoepfe = "".join(f'<a class="reiter-knopf" href="#{r}" data-reiter="{r}">{t}</a>' for r, t, _ in reiter)
    chips = "".join(f'<div class="themen" data-themen="{r}">'
                    + "".join(f'<a href="#{th}">{sym} {T("kachel." + th)}</a>' for th, sym in themen) + '</div>'
                    for r, _, themen in reiter)
    leiste = ""
    if formular_ziel:
        leiste = (f'<div class="speichern-leiste" id="speichern-leiste"><form id="einst" method="post" action="{e(formular_ziel)}"></form>'
                  f'<span class="klein" id="geaendert" hidden>● {T("einst.geaendert")}</span>'
                  f'<button form="einst" type="submit">💾 {T("knopf.speichern")}</button></div>')
    meldung = f'<div class="karte meldung-karte"><b>{e(meldung)}</b></div>' if meldung else ""
    daten = {r: [th for th, _ in themen] for r, _, themen in reiter}
    return f"""<div class="karte reiter-kopf"><h2 style="margin:0 0 10px">{titel}{hilfe_knopf(hilfe)}</h2>
<div class="reiter-leiste">{knoepfe}</div>{chips}</div>{meldung}
{inhalt}{leiste}
<script>(function(){{
var reiter={json.dumps(daten)},formular={json.dumps(list(FORM_BEREICHE))},umleiten={json.dumps(umleiten or {})},erst={json.dumps(reiter[0][0])};
function reiterVon(h){{
  if(!h)return erst;if(reiter[h])return h;
  for(var r in reiter)if(reiter[r].indexOf(h)>=0)return r;
  var el=document.getElementById(h)||document.querySelector('[name="'+CSS.escape(h)+'"]'),b=el&&el.closest("[data-bereich]");
  return b?reiterVon(b.dataset.bereich):erst;
}}
function zeigen(){{
  var h=decodeURIComponent(location.hash.slice(1));
  if(umleiten[h]){{location.replace(umleiten[h]);return}}
  var r=reiterVon(h),themen=reiter[r];
  document.querySelectorAll("[data-reiter]").forEach(function(x){{x.classList.toggle("aktiv",x.dataset.reiter===r)}});
  ["grow","kamera"].forEach(function(m){{var s=document.querySelector('details[data-dd="'+m+'"]>summary');
    if(s&&reiter[m])s.classList.toggle("aktiv",m===r)}});
  document.querySelectorAll("[data-themen]").forEach(function(x){{x.hidden=x.dataset.themen!==r}});
  document.querySelectorAll("[data-bereich]").forEach(function(x){{x.hidden=themen.indexOf(x.dataset.bereich)<0}});
  var l=document.getElementById("speichern-leiste");
  if(l)l.hidden=!themen.some(function(t){{return formular.indexOf(t)>=0}});
  var ziel=null;
  if(h&&h!==r)ziel=document.querySelector('[data-bereich="'+CSS.escape(h)+'"]')||document.getElementById(h)
    ||document.querySelector('[name="'+CSS.escape(h)+'"]');
  if(ziel){{
    var feld=ziel.matches("input,select,textarea")?ziel:null,mark=feld?(feld.closest("label,div")||feld):ziel;
    mark.scrollIntoView({{block:feld?"center":"start"}});mark.classList.remove("gefunden");void mark.offsetWidth;mark.classList.add("gefunden");
    if(feld&&feld.type!=="hidden")feld.focus({{preventScroll:true}});
  }}else window.scrollTo(0,0);
}}
window.addEventListener("hashchange",zeigen);zeigen();
document.querySelectorAll("form").forEach(function(f){{f.addEventListener("submit",function(){{
  var t=location.hash.slice(1);if(t&&f.getAttribute("action")&&f.action.indexOf("#")<0)f.action+="#"+t;}})}});
document.addEventListener("invalid",function(ev){{var b=ev.target.closest("[data-bereich]");
  if(b&&b.hidden)location.hash=b.dataset.bereich}},true);
var g=document.getElementById("geaendert");
if(g)document.addEventListener("input",function(ev){{if(ev.target.form&&ev.target.form.id==="einst")g.hidden=false}});
}})()</script>"""


def zum_formular(teil, form_id="einst"):
    """Alle Eingabefelder dieses Stücks gehören zum Formular form_id, wo auch immer sie auf der Seite stehen."""
    return re.sub(r'<(input|select|textarea|button)\b(?![^>]*\sform=)', rf'<\1 form="{form_id}"', teil)


def thema(name, *karten):
    return f'<div data-bereich="{name}">' + "".join(karten) + '</div>'


def formular_karte(c, abschnitt, extra=""):
    """Ein Abschnitt aus formular() als eigene Karte, Felder gehören zum Formular „einst“."""
    return f'<div class="karte formular-karte">{zum_formular(formular(c, (abschnitt,), loeschen=True))}{extra}</div>'


def tauschen_karte(c):
    """Kamera kaputt oder durch eine bessere ersetzt: Tausch starten (Aufnahme pausiert, dann neue Kamera einbinden)."""
    e = html.escape
    if c.get("modus") == "frei" or not c["grow_laeuft"]:
        knopf = f'<p class="klein">{T("tauschen.ohne_grow")}</p>'
    else:
        knopf = (f'<form method="post" action="/tauschen" style="margin:0" onsubmit="return confirm({e(json.dumps(T("start.tauschen_frage")))})">'
                 f'<button>{T("start.tauschen")}</button></form>')
    return (f'<div class="karte"><h3 style="margin-top:0">🔁 {T("tauschen.titel")}{hilfe_knopf("umhaengen")}</h3>'
            f'<p>{T("start.tauschen_hilfe")}</p><div style="display:flex;gap:10px;flex-wrap:wrap;align-items:center">{knopf}'
            + (f'<a href="/umhaengen"><button type="button">{T("start.umhaengen")}</button></a>' if c["grow_laeuft"] and c.get("modus") != "frei" else "")
            + f'<a href="/kamera_verwalten?kamera={urllib.parse.quote(P().id)}"><button type="button">🔀 {T("zuordnen.knopf_lang")}</button></a>'
            + '</div></div>')


def usb_karte():
    kam = _aktuell.get()
    ziel = f"/usb?kamera={urllib.parse.quote(kam.id)}" if kam else "/usb"
    return (f'<div class="karte"><h3 style="margin-top:0">🔌 {T("usb.neu_titel")}{hilfe_knopf("flashen")}</h3>'
            f'<p>{T("usb.neu_text")}</p><p><a href="{ziel}"><button type="button">🔌 {T("usb.knopf")}</button></a></p></div>')


def seite_einstellungen(meldung="", form=None, puffer=("", False), kfw=("", False)):
    """Einstellungen dieser Kamera in zwei Reitern: 🌱 Grow (Pflanzen, Licht, Messung, Abschluss) und 📷 Kamera
    (Verbindung, Tauschen, Fotos, Aufbewahrung, Bild, Speicherkarte, Firmware)."""
    c = lade_config()
    if form:
        c = form_werte(c, form)
    e = html.escape
    firmware = thema("firmware", kamera_update_karte(*kfw), usb_karte())
    kamera = thema("kamera", formular_karte(c, "kamera"))
    bild = thema("bild", formular_karte(c, "belichtung"))
    if c.get("modus") == "frei":
        inhalt = (thema("frei", f'<div class="karte formular-karte">{zum_formular(frei_felder(c))}</div>')
                  + thema("tracker", tracker_einrichten_karte(c)) + kamera + bild
                  + thema("puffer", puffer_karte(*puffer)) + firmware
                  + thema("modus", f"""<div class="karte"><h3 style="margin-top:0">🌱 {T("frei.zurueck_titel")}</h3><p>{T("frei.zurueck_text")}</p>
<form method="post" action="/modus" onsubmit="return confirm({e(json.dumps(T("frei.zurueck_frage")))})">
<input type="hidden" name="modus" value="pflanzen"><button>🌱 {T("frei.zurueck_knopf")}</button></form></div>"""))
        reiter = [("kamera", T("tracker.trackercam") if tracker_an(c) else T("reiter.freecam"), REITER_FREI)]
    else:
        abschluss = ""
        if c["grow_laeuft"] or c["einrichtung"]:
            abschluss = f"""<p>{T("abschluss.text", pfad=f"daten/kameras/{P().id}/grows/&lt;Name&gt;")}</p>
<form method="post" action="/abschliessen" onsubmit="return confirm({e(json.dumps(T("abschluss.frage")))})">
<label>{T("abschluss.name")}</label>
<input type="text" name="name" value="{e(c["grow_name"])}" placeholder="{e(T("form.grow_name_bsp"))}">
<p><button class="gefahr">{T("abschluss.knopf")}</button></p></form>"""
        markieren = ""
        if c["grow_laeuft"]:
            markieren = (f'<p><a href="/ausrichten"><button type="button">{T("einstellungen.markieren")}</button></a> '
                         f'<span class="klein">{T("einstellungen.markieren_hilfe")}</span></p>')
        kein_grow = f"<p>{T('abschluss.kein_grow')} <a href='/einrichten'>{T('hinweis.kein_grow.knopf')}</a></p>"
        alte = fruehere_grows()
        tabelle = (f'<p><a href="/grows"><button type="button">📦 {T("grows.zur_seite", n=len(alte))}</button></a></p>'
                   if alte else "")
        neu_messen = (f'<div style="border-top:1px solid var(--linie);margin-top:14px;padding-top:12px">'
                      f'<form method="post" action="/neuberechnen"><button>{T("einstellungen.neu_messen")}</button>{hilfe_knopf("neu_messen")}</form>'
                      f'<p class="klein">{T("einstellungen.neu_messen_hilfe")}</p></div>')
        inhalt = (thema("pflanzen", formular_karte(c, "pflanzen", markieren))
                  + thema("licht", formular_karte(c, "licht"))
                  + thema("erkennung", formular_karte(c, "erkennung", neu_messen))
                  + thema("tracker", tracker_einrichten_karte(c))
                  + thema("abschluss", f'<div class="karte"><h3 style="margin-top:0">{T("abschluss.titel")}{hilfe_knopf("abschliessen")}</h3>'
                                       f'{abschluss or kein_grow}{tabelle}</div>')
                  + kamera + thema("tauschen", tauschen_karte(c))
                  + thema("fotos", formular_karte(c, "fotos")) + thema("aufbewahrung", formular_karte(c, "aufbewahrung"))
                  + bild + thema("puffer", puffer_karte(*puffer)) + firmware)
        reiter = [("grow", T("reiter.grow"), REITER_GROW), ("kamera", T("reiter.kamera"), REITER_KAMERA)]
    verweis = (f'<p class="klein system-verweis">⚙ {T("einst.system_verweis")} '
               f'<a href="/system">{T("nav.system")}</a></p>')
    return seite(T("seite.einstellungen"),
                 reiter_rahmen(reiter, inhalt + verweis, f'⚙ {T("seite.einstellungen")}', "einstellungen", meldung,
                               formular_ziel="/einstellungen",
                               umleiten={a: f"/system#{b}" for a, b in NACH_SYSTEM.items()}),
                 aktiv="einstellungen")


def kameras_liste_karte():
    e = html.escape
    zeilen = []
    for k in KAMERAS.values():
        token = _aktuell.set(k)
        try:
            c = lade_config()
            info = kamera_info()
        finally:
            _aktuell.reset(token)
        frei = c.get("modus") == "frei"
        # nur Links, die dieses Konto benutzen darf (sonst bleiben nach dem Ausblenden „· ·“ stehen)
        links = [f'<a href="{h}">{t}</a>' for h, t in (
            (f"{k.basis}/", T("nav.uebersicht")), (f"{k.basis}/einstellungen#kamera", T("nav.kamera_einstellungen")),
            (f"/kamera_verwalten?kamera={urllib.parse.quote(k.id)}", "🔀 " + T("zuordnen.kurz"))) if darf_recht(link_recht(h))]
        stand = (e(T("zusatz.an", grow=kamera_name(zusatz_haupt(c)))) if zusatz_haupt(c) else T("tracker.trackercam") if tracker_an(c)
                 else T("kameras.freecam") if frei else
                 (e(c["grow_name"]) or T("kameras.grow_laeuft")) if c["grow_laeuft"] else T("kameras.kein_grow"))
        zeilen.append(f'<tr><td><b>{"🪰" if tracker_an(c) else "📹" if frei else "📷"} {e(c["name"])}</b><div class="klein">{e(c["kamera_url"] or T("zuordnen.keine_kamera_kurz"))}</div></td>'
                      f'<td>{stand}</td><td class="klein">{e(info.get("firmware") or "–")}</td>'
                      f'<td style="white-space:nowrap">{" · ".join(links)}</td></tr>')
    tabelle = (f'<div style="overflow-x:auto"><table class="links"><tr><th>{T("kameras.name")}</th><th>{T("kameras.stand")}</th>'
               f'<th>{T("kameras.firmware")}</th><th></th></tr>{"".join(zeilen)}</table></div>' if zeilen
               else f'<p>{T("kameras.keine")}</p>')
    return (f'<div class="karte"><h3 style="margin-top:0">📷 {T("kameras.titel")}{hilfe_knopf("alle")}</h3>{tabelle}'
            f'<p style="display:flex;gap:8px;flex-wrap:wrap"><a href="/usb"><button type="button">{T("nav.neue_kamera")}</button></a>'
            f'<a href="/usb?verwendung=tracker"><button type="button" class="zweit">🪰 {T("tracker.neue_trackercam")}</button></a></p></div>')


def warnungen_karten(meldungen):
    """Warnungen und ihre Grenzen je Kamera (eigenes Formular je Kamera), dazu der Brandverdacht je Kamera."""
    e = html.escape
    warn, brand = [], []
    for k in KAMERAS.values():
        token = _aktuell.set(k)
        try:
            c = lade_config()
            m, fehler = meldungen.get(("warnungen", k.id), ("", False))
            mtext = f'<p class="{"minus" if fehler else "plus"}"><b>{e(m)}</b></p>' if m else ""
            fid = f"warn-{k.id}"
            if c.get("modus") != "frei":
                felder = re.sub(r"<legend>.*?</legend>", f'<legend>{"📹" if c.get("modus") == "frei" else "📷"} {e(c["name"])}</legend>',
                                zum_formular(formular(c, ("warnungen",)), fid + "-f"), count=1, flags=re.S)
                warn.append(f'<div class="karte formular-karte" id="{e(fid)}">{mtext}'
                            f'<form id="{e(fid)}-f" method="post" action="{k.basis}/warnungen"></form>' + felder
                            + f'<p><button form="{e(fid)}-f">💾 {T("knopf.speichern")}</button></p></div>')
            if c.get("modus") != "frei":        # Brandverdacht gibt es nur im Grow-Modus
                b = brand_karte(*meldungen.get(("brand", k.id), ("", False)))
                b = re.sub(r'(?<=\s)(action|href|formaction)="/(?!/)', lambda x: f'{x.group(1)}="{k.basis}/', b)
                brand.append(b.replace("</h3>", f' <span class="klein">– {e(c["name"])}</span></h3>', 1))
        finally:
            _aktuell.reset(token)
    hinweis = f'<p class="klein">{T("system.warnungen_text")}</p>'
    return (thema("warnungen", f'<div class="karte"><h3 style="margin-top:0">⚠ {T("form.warnungen")}{hilfe_knopf("warnungen")}</h3>{hinweis}</div>', *warn),
            thema("brand", *brand))


def system_bereiche_sichtbar():
    return [b for b in SYSTEM_BEREICHE if any(darf_recht(SYSTEM_RECHT[th]) for th, _ in SYSTEM_THEMEN[b])]


def seite_system(meldung="", telegram=("", False), speicher=("", False), netz="", wlan=("", False), reset="", dienst="",
                 hintergrund=("", False), logo=("", False), meldungen=None, verbund=("", False)):
    """Alles, was für ganz FloraSpec gilt (nicht für eine Kamera): Kameras, Warnungen, Zugang, Aussehen, Wartung."""
    def th(name, *karten):          # nur Kacheln, für die das Konto das Recht hat (Tabelle in bausteine/rechte.py)
        return thema(name, *(k() for k in karten)) if darf_recht(SYSTEM_RECHT[name]) else ""
    warn, brand = warnungen_karten(meldungen or {}) if darf("einstellungen") else ("", "")
    inhalt = (th("kameraliste", kameras_liste_karte) + th("usb", usb_karte)
              + th("kamera_wlan", lambda: wlan_karte(*wlan, zurueck="/system")) + th("verbund", lambda: verbund_karte(*verbund))
              + th("display", display_karte)
              + warn + th("telegram", lambda: telegram_karte(*telegram)) + brand + th("speicher", lambda: speicher_karte(*speicher))
              + th("konten", konto_verweis) + th("netz", lambda: netz_karte(netz), zertifikat_karte)
              + th("hintergrund", lambda: logo_karte(*logo), lambda: hintergrund_karte(*hintergrund))
              + th("update", update_karte) + th("protokoll", aenderungen_karte) + th("dienst", lambda: dienst_karte(dienst))
              + th("werksreset", lambda: werksreset_karte(_client_ip.get(), reset)))
    reiter = [(b, T("nav.system_" + b), tuple(x for x in SYSTEM_THEMEN[b] if darf_recht(SYSTEM_RECHT[x[0]])))
              for b in system_bereiche_sichtbar()]
    return seite(T("nav.system"), reiter_rahmen(reiter, inhalt, T("nav.system"), "einstellungen", meldung), aktiv="system")


def aenderungen_karte():
    return (f'<div class="karte"><h3 style="margin-top:0">📜 {T("aend.titel")}</h3><p>{T("aend.karte_text")}</p>'
            f'<p><a href="/aenderungen"><button type="button">📜 {T("aend.zur_seite")}</button></a></p></div>')


def seite_aenderungen(seite_nr=1):
    e = html.escape
    pro_seite = 100
    alle = aenderungen_lesen()
    seiten = max(1, -(-len(alle) // pro_seite))
    seite_nr = min(max(1, seite_nr), seiten)
    konten = {k["id"]: k for k in lade_konten()}
    namen = {k.id: kamera_name(k) for k in KAMERAS.values()}
    zeilen = ""
    for x in alle[(seite_nr - 1) * pro_seite:seite_nr * pro_seite]:
        if x.get("konto"):
            k = konten.get(x["konto"])
            wer = e(konto_name(k)) if k else e(entschluesseln(x.get("wer")) or "") + f' <span class="klein">({T("aend.geloescht")})</span>'
        else:
            wer = f'<i>{T("aend.automatisch")}</i>'
        was = ""
        for pfad, alt, neu in x["aenderungen"]:
            m = re.match(r"kameras\[([^\]]+)\]\.?(.*)", pfad)
            if m:
                pfad = f'📷 {namen.get(m.group(1), m.group(1))} · {m.group(2)}'
            if neu == AENDERUNG_NEU:
                was += f'<div><code>{e(pfad)}</code>: <span class="plus">{T("aend.angelegt")}</span></div>'
            elif alt == AENDERUNG_WEG:
                was += f'<div><code>{e(pfad)}</code>: <span class="minus">{T("aend.entfernt")}</span></div>'
            else:
                was += (f'<div><code>{e(pfad)}</code>: <span class="minus">{e(str(alt)) or "–"}</span> → '
                        f'<span class="plus">{e(str(neu)) or "–"}</span></div>')
        zeilen += (f'<tr><td style="white-space:nowrap;vertical-align:top">{e(datum_zeit_kurz(x.get("zeit", "")))}</td>'
                   f'<td style="vertical-align:top">{wer}<div class="klein">{e(x.get("ip") or "")}</div></td>'
                   f'<td style="text-align:left;word-break:break-word">{was}</td></tr>')
    blaettern = " ".join(f'<a href="/aenderungen?seite={i}"{" style=font-weight:700" if i == seite_nr else ""}>{i}</a>'
                         for i in range(1, seiten + 1)) if seiten > 1 else ""
    inhalt = f"""<div class="karte"><h3 style="margin-top:0">📜 {T("aend.titel")}</h3><p>{T("aend.text")}</p>
{f'<p>{blaettern}</p>' if blaettern else ""}
{f'<div style="overflow-x:auto"><table><tr><th>{T("aend.wann")}</th><th>{T("aend.wer")}</th><th style="text-align:left">{T("aend.was")}</th></tr>{zeilen}</table></div>' if zeilen else f'<p class="klein">{T("aend.leer")}</p>'}
</div>"""
    return seite(T("aend.titel"), inhalt, hinweise=False)
