# Baustein von FloraSpec: Aussehen: Hintergrund, eigenes Logo, Abzeichen.
# Kein eigenständiges Modul: floraspec.py lädt alle Bausteine der Reihe nach in einen gemeinsamen
# Namensraum (wie früher die eine große Datei). Reihenfolge und Übersicht: bausteine/README.md

# Standard: feines Muster aus Blättern und Blüten (muster.svg, als Maske – passt sich Hell/Dunkel an).
# Wahlweise ein eigenes Bild (Vereinslogo, Katzenfoto …) oder gar keiner. Gilt für alle Kameras.
HINTERGRUND_ORDNER = DATEN / "hintergrund"
HINTERGRUND_ARTEN = ("floraspec", "bild", "aus")
HINTERGRUND_ANORDNUNG = ("fuellen", "kacheln", "mitte")
HINTERGRUND_MAX_MB = 15                   # größer wird nicht angenommen
HINTERGRUND_MAX_PIXEL = 2560              # längste Seite des gespeicherten Bildes
MUSTER_GROESSE = 900                      # Kachelgröße von muster.svg


def lade_darstellung():
    d = lade_gesamt().get("darstellung")
    d = d if isinstance(d, dict) else {}
    erg = {"art": d.get("art") if d.get("art") in HINTERGRUND_ARTEN else "floraspec",
           "anordnung": d.get("anordnung") if d.get("anordnung") in HINTERGRUND_ANORDNUNG else "fuellen",
           "staerke": d.get("staerke") if isinstance(d.get("staerke"), int) and 5 <= d.get("staerke") <= 100 else 20,
           "bild": d.get("bild") or "",
           "logo_an": d.get("logo_an", True) is not False, "logo_bild": d.get("logo_bild") or ""}
    if erg["logo_bild"] and not (re.fullmatch(r"logo-[0-9a-f]{8}\.(jpg|png)", erg["logo_bild"])
                                 and (HINTERGRUND_ORDNER / erg["logo_bild"]).is_file()):
        erg["logo_bild"] = ""
    if erg["bild"] and not (re.fullmatch(r"hintergrund-[0-9a-f]{8}\.(jpg|png)", erg["bild"])
                            and (HINTERGRUND_ORDNER / erg["bild"]).is_file()):
        erg["bild"] = ""
    if erg["art"] == "bild" and not erg["bild"]:
        erg["art"] = "floraspec"
    return erg


def hintergrund_css(oeffentlich=False):
    """CSS für die Hintergrund-Ebene. Ohne Anmeldung (Login-Seite) nie das eigene Bild – das bleibt privat."""
    try:
        d = lade_darstellung()
    except Exception:
        d = {"art": "floraspec", "staerke": 20, "anordnung": "fuellen", "bild": "", "logo_an": True, "logo_bild": ""}
    art = "floraspec" if oeffentlich and d["art"] == "bild" else d["art"]
    if art == "aus":
        return ""
    ebene = f"body::before{{content:'';position:fixed;inset:0;z-index:-1;pointer-events:none;opacity:{d['staerke'] / 100:g};"
    if art == "floraspec":
        maske = f"url(/muster.svg) 0 0/{MUSTER_GROESSE}px {MUSTER_GROESSE}px repeat"
        return ebene + f"background:var(--muster);-webkit-mask:{maske};mask:{maske}}}"
    lage = {"fuellen": "center/cover no-repeat", "kacheln": "0 0/auto repeat",
            "mitte": "center/min(60vw,60vh) auto no-repeat"}[d["anordnung"]]
    return ebene + f"background:url(/hintergrund/{d['bild']}) {lage}}}"


# Zwei Blätter im Standard-Muster (muster.svg) reagieren auf einen Klick. Lage der Blätter in der 900-px-Kachel:
# [x, y, Drehung °, Maßstab] je Vorkommen und der Umriss in eigenen Koordinaten [x0, x1, y0, y1].
_BLATT_A = "[[-143.8,637,22.6,1.75],[756.2,637,22.6,1.75]]", "[-40,40,-78,8]"
_BLATT_B = ("[[-199.3,242.8,63.9,1.65],[700.7,242.8,63.9,1.65],[624.1,37.7,22.4,1.73],[624.1,937.7,22.4,1.73]]",
            "[-36,36,-36,21]")
_BLATT_B_FORM = ("M0,20.4 L0,0 L-31.5,-16.8 A35.7,35.7 0 0 1 -2.7,-35.7 L0,-25.7 L2.7,-35.7 A35.7,35.7 0 0 1 31.5,-16.8 Z "
                 "M0,0 L-23.2,-23.2 M0,0 L-15.4,-29 M0,0 L-6.8,-32.1 M0,0 L6.8,-32.1 M0,0 L15.4,-29 M0,0 L23.2,-23.2")


def muster_js(oeffentlich=False):
    """Nur beim Standard-Hintergrund (hell wie dunkel)."""
    try:
        art = lade_darstellung()["art"]
    except Exception:
        art = "floraspec"
    if art == "aus" or (art == "bild" and not oeffentlich):
        return ""
    return (SKRIPT + """(function(){var G=%d,A=%s,AU=%s,B=%s,BU=%s,F="%s";
function lok(x,y,t){var dx=x-t[0],dy=y-t[1],w=t[2]*Math.PI/180,c=Math.cos(w),s=Math.sin(w);return[(dx*c+dy*s)/t[3],(dy*c-dx*s)/t[3]]}
function trifft(x,y,L,u){x=((x%%G)+G)%%G;y=((y%%G)+G)%%G;for(var i=-1;i<2;i++)for(var j=-1;j<2;j++)for(var k=0;k<L.length;k++){
var p=lok(x+i*G,y+j*G,L[k]);if(p[0]>=u[0]&&p[0]<=u[1]&&p[1]>=u[2]&&p[1]<=u[3])return true}return false}
function bild(){if(document.getElementById("pl-sonne"))return;var d=document.createElement("div");d.id="pl-sonne";
d.style.cssText="position:fixed;inset:0;z-index:60;background:#000a;display:flex;align-items:center;justify-content:center;cursor:pointer;opacity:0;transition:opacity .4s";
var i=document.createElement("img");i.src="/marke/sonne.jpg";i.alt="";i.style.cssText="max-width:90vw;max-height:85vh;border-radius:14px;box-shadow:0 10px 40px #000;transform:scale(.6);transition:transform .4s";
d.appendChild(i);document.body.appendChild(d);requestAnimationFrame(function(){d.style.opacity=1;i.style.transform="scale(1)"});
function zu(){d.style.opacity=0;setTimeout(function(){d.remove()},400);document.removeEventListener("keydown",zu)}d.onclick=zu;document.addEventListener("keydown",zu)}
function regen(){if(document.getElementById("pl-regen"))return;var r=document.createElement("div");r.id="pl-regen";
r.style.cssText="position:fixed;inset:0;z-index:60;pointer-events:none;overflow:hidden";document.body.appendChild(r);
var h=innerHeight,n=0,t=setInterval(function(){for(var m=0;m<3;m++){var g=24+Math.random()*34,s=document.createElementNS("http://www.w3.org/2000/svg","svg");
s.setAttribute("viewBox","-40 -40 80 64");s.setAttribute("width",g);s.setAttribute("height",g);
s.innerHTML='<path d="'+F+'" fill="var(--muster)" fill-opacity=".35" stroke="var(--muster)" stroke-width="2.5"/>';
s.style.cssText="position:absolute;top:-70px;left:"+(Math.random()*100)+"vw";r.appendChild(s);
var dx=(Math.random()-.5)*240,dr=(Math.random()-.5)*720,dauer=2200+Math.random()*900;
s.animate([{transform:"translate(0,0) rotate(0deg)"},{transform:"translate("+dx/2+"px,"+(h/2+40)+"px) rotate("+dr/2+"deg)"},
{transform:"translate("+dx+"px,"+(h+140)+"px) rotate("+dr+"deg)"}],{duration:dauer,easing:"ease-in",fill:"forwards"})}
if(++n>=22)clearInterval(t)},100);setTimeout(function(){r.remove()},5000)}
document.addEventListener("click",function(e){var z=e.target;if(!(z instanceof Element)||z.closest(".karte,a,button,input,select,textarea,label,form,img,svg,canvas,table,details,dialog,h1,h2,h3,p,li,span,b,output,[data-click]"))return;
var st=getComputedStyle(z);if(st.backgroundColor!="rgba(0, 0, 0, 0)"&&z!=document.body&&z!=document.documentElement)return;
if(trifft(e.clientX,e.clientY,A,AU))bild();else if(trifft(e.clientX,e.clientY,B,BU))regen()})})()</script>"""
            % (MUSTER_GROESSE, _BLATT_A[0], _BLATT_A[1], _BLATT_B[0], _BLATT_B[1], _BLATT_B_FORM))


def hintergrund_karte(meldung="", fehler=False):
    d = lade_darstellung()
    e = html.escape
    if meldung:
        farbe = "var(--gefahr)" if fehler else "var(--plus)"
        meldung = f'<p style="border-left:4px solid {farbe};padding:6px 10px;background:var(--bg)"><b>{e(meldung)}</b></p>'
    arten = {"floraspec": T("hg.art_floraspec"), "bild": T("hg.art_bild"), "aus": T("hg.art_aus")}
    wahl = "".join(f'<label><input type="radio" name="art" value="{k}"{" checked" if d["art"] == k else ""}> {v}</label>'
                   for k, v in arten.items())
    anordnung = {"fuellen": T("hg.fuellen"), "kacheln": T("hg.kacheln"), "mitte": T("hg.mitte")}
    anordnung = "".join(f'<option value="{k}"{" selected" if d["anordnung"] == k else ""}>{v}</option>'
                        for k, v in anordnung.items())
    jetzt = ""
    if d["bild"]:
        jetzt = (f'<p class="klein">{T("hg.aktuell")}<br><img src="/hintergrund/{e(d["bild"])}" alt="" '
                 f'style="max-width:220px;max-height:140px;border-radius:8px;margin-top:4px"></p>'
                 f'<button type="submit" name="aktion" value="loeschen" class="gefahr" formnovalidate>{T("hg.loeschen")}</button>')
    return f"""<div class="karte" id="hintergrund"><h3 style="margin-top:0">🎨 {T("hg.titel")}{hilfe_knopf("hintergrund")}</h3>{meldung}
<p>{T("hg.text")}</p>
<form method="post" action="/hintergrund#hintergrund" enctype="multipart/form-data">{wahl}
<label>{T("hg.datei")}</label><input type="file" name="bild" accept="image/jpeg,image/png,image/webp,image/gif">
<div class="klein">{T("hg.datei_hilfe", mb=HINTERGRUND_MAX_MB, px=HINTERGRUND_MAX_PIXEL)}</div>
<label>{T("hg.anordnung")}</label><select name="anordnung">{anordnung}</select>
<label>{T("hg.staerke")} <output id="hg-wert">{d["staerke"]} %</output></label>
<input type="range" name="staerke" min="5" max="100" step="5" value="{d["staerke"]}"
 {bei_ereignis("input", "hgStaerke")}>
<p><button name="aktion" value="speichern">{T("knopf.speichern")}</button> {jetzt}</p></form>
{SKRIPT}aktion({{hgStaerke:function(el){{document.getElementById("hg-wert").textContent=el.value+" %"}}}})</script></div>"""


def bild_hochladen(daten, art, max_pixel):
    """Hochgeladenes Bild prüfen, verkleinern und ohne Metadaten (Ort, Kamera …) neu speichern →
    Dateiname „<art>-xxxxxxxx.png/jpg“ in HINTERGRUND_ORDNER. Ältere Bilder dieser Art werden ersetzt."""
    if len(daten) > HINTERGRUND_MAX_MB * 1024 * 1024:
        raise ValueError(T("hg.zu_gross", mb=HINTERGRUND_MAX_MB))
    try:
        bild = Image.open(io.BytesIO(daten))
        if bild.width * bild.height > 60_000_000:
            raise ValueError
        bild.draft("RGB", (max_pixel, max_pixel))           # erst verkleinern, dann drehen: spart große Kopien
        bild.thumbnail((max_pixel, max_pixel), Image.LANCZOS)
        bild = ImageOps.exif_transpose(bild)
    except Exception:
        raise ValueError(T("hg.kein_bild")) from None
    durchsichtig = bild.mode in ("RGBA", "LA") or (bild.mode == "P" and "transparency" in bild.info)
    HINTERGRUND_ORDNER.mkdir(parents=True, exist_ok=True)
    name = f"{art}-{secrets.token_hex(4)}.{'png' if durchsichtig else 'jpg'}"
    tmp = HINTERGRUND_ORDNER / f".{name}.tmp"
    if durchsichtig:                            # Logo mit durchsichtigem Rand: als PNG behalten
        bild.convert("RGBA").save(tmp, "PNG", optimize=True)
    else:
        bild.convert("RGB").save(tmp, "JPEG", quality=85, optimize=True)
    ersetzen(tmp, HINTERGRUND_ORDNER / name)
    for f in HINTERGRUND_ORDNER.glob(f"{art}-*"):
        if f.name != name:
            f.unlink(missing_ok=True)
    return name


def hintergrund_speichern(form, dateien):
    """Speichert die Auswahl; ein hochgeladenes Bild wird geprüft, verkleinert und ohne Metadaten
    (Ort, Kamera …) neu gespeichert. Gibt die Meldung zurück, Fehler → ValueError."""
    wert = lambda k: (form.get(k) or [""])[0].strip()
    d = lade_darstellung()
    if wert("aktion") == "loeschen":
        for f in HINTERGRUND_ORDNER.glob("hintergrund-*"):
            f.unlink(missing_ok=True)
        d.update(bild="", art="floraspec" if d["art"] == "bild" else d["art"])
        meldung = T("hg.geloescht")
    else:
        d["art"] = wert("art") if wert("art") in HINTERGRUND_ARTEN else d["art"]
        d["anordnung"] = wert("anordnung") if wert("anordnung") in HINTERGRUND_ANORDNUNG else d["anordnung"]
        try:
            d["staerke"] = min(100, max(5, int(wert("staerke"))))
        except ValueError:
            pass
        if dateien:
            d["bild"] = bild_hochladen(dateien[0][1], "hintergrund", HINTERGRUND_MAX_PIXEL)
            if wert("art") != "aus":
                d["art"] = "bild"           # neues Bild hochgeladen → auch anzeigen
        if d["art"] == "bild" and not d["bild"]:
            raise ValueError(T("hg.bild_fehlt"))
        meldung = T("hg.gespeichert")
    with config_sperre:
        roh = lade_gesamt()
        roh["darstellung"] = d
        speichere_gesamt(roh)
    melde(f"Hintergrund: {d['art']}" + (f" ({d['anordnung']}, {d['staerke']} %)" if d["art"] == "bild" else ""))
    return meldung


# Standard: das FloraSpec-Zeichen. Wahlweise ein eigenes Bild (Pflanzenfoto, Vereinslogo …) oder ganz aus.
# Das eigene Bild erscheint nur nach der Anmeldung – auf der Anmeldeseite immer das FloraSpec-Zeichen.
LOGO_MAX_PIXEL = 512


def logo_rahmen_html(oeffentlich=False):
    d = lade_darstellung()
    if not d["logo_an"]:
        return ""
    if d["logo_bild"] and not oeffentlich:
        return (f'<a class="eigenlogo eigen" href="/" title="{html.escape(T("logo.start"))}">'
                f'<img src="/logo/{html.escape(d["logo_bild"])}" alt=""></a>')
    return (f'<a class="eigenlogo" href="/" title="FloraSpec">'
            f'<img src="/marke/floraspec-icon.svg" alt="FloraSpec"></a>')


def logo_karte(meldung="", fehler=False):
    d = lade_darstellung()
    e = html.escape
    if meldung:
        farbe = "var(--gefahr)" if fehler else "var(--plus)"
        meldung = f'<p style="border-left:4px solid {farbe};padding:6px 10px;background:var(--bg)"><b>{e(meldung)}</b></p>'
    vorschau = (f'/logo/{e(d["logo_bild"])}' if d["logo_bild"] else "/marke/floraspec-icon.svg")
    loeschen = (f' <button type="submit" name="aktion" value="loeschen" class="gefahr" formnovalidate>{T("logo.zuruecksetzen")}</button>'
                if d["logo_bild"] else "")
    return f"""<div class="karte" id="logo"><h3 style="margin-top:0">⭕ {T("logo.titel")}{hilfe_knopf("hintergrund")}</h3>{meldung}
<div style="display:flex;gap:16px;align-items:center;flex-wrap:wrap">
<span class="eigenlogo-vorschau{" eigen" if d["logo_bild"] else ""}"><img src="{vorschau}" alt=""></span>
<p style="flex:1;min-width:220px;margin:0">{T("logo.text")}</p></div>
<form method="post" action="/logo#hintergrund" enctype="multipart/form-data">
<label><input type="checkbox" name="logo_an"{" checked" if d["logo_an"] else ""}> {T("logo.an")}</label>
<label>{T("logo.datei")}</label><input type="file" name="logo" accept="image/jpeg,image/png,image/webp,image/gif">
<div class="klein">{T("logo.datei_hilfe", mb=HINTERGRUND_MAX_MB)}</div>
<p><button name="aktion" value="speichern">{T("knopf.speichern")}</button>{loeschen}</p></form></div>"""


def logo_speichern(form, dateien):
    wert = lambda k: (form.get(k) or [""])[0].strip()
    d = lade_darstellung()
    if wert("aktion") == "loeschen":
        for f in HINTERGRUND_ORDNER.glob("logo-*"):
            f.unlink(missing_ok=True)
        d["logo_bild"] = ""
        meldung = T("logo.zurueckgesetzt")
    else:
        d["logo_an"] = "logo_an" in form
        if dateien:
            d["logo_bild"] = bild_hochladen(dateien[0][1], "logo", LOGO_MAX_PIXEL)
            d["logo_an"] = True                 # neues Bild hochgeladen → auch anzeigen
        meldung = T("logo.gespeichert") if d["logo_an"] else T("logo.aus")
    with config_sperre:
        roh = lade_gesamt()
        roh["darstellung"] = d
        speichere_gesamt(roh)
    melde(f"Logo-Rahmen: {'aus' if not d['logo_an'] else ('eigenes Bild' if d['logo_bild'] else 'FloraSpec')}")
    return meldung


# Fest im Code (keine Einstellung): unten rechts wir beide – yingasamo und Claude – mit „vibecoding is cool“
# (Handschrift: Schrift „Caveat“, SIL Open Font License, als Bild), unten links der Link zum Quellcode.
MARKE_ORDNER = BASIS / "marke"
MARKE_DATEIEN = {"du.png": "image/png", "claude.svg": "image/svg+xml", "vibecoding.png": "image/png",
                 # FloraSpec-Logo: Zeichen (durchsichtig), App-Symbol (Browser-Tab), Schriftzug für helle/dunkle Flächen
                 "floraspec-icon.svg": "image/svg+xml", "floraspec-app-icon.svg": "image/svg+xml",
                 "floraspec-app-icon-180.png": "image/png", "floraspec-logo-quer.svg": "image/svg+xml",
                 "floraspec-logo-quer-hell.svg": "image/svg+xml", "sonne.jpg": "image/jpeg"}
GITHUB_ZEICHEN = ('<svg viewBox="0 0 16 16" width="14" height="14" aria-hidden="true"><path fill="currentColor" d="M8 0C3.58 0 0 '
                  '3.58 0 8c0 3.54 2.29 6.53 5.47 7.59.4.07.55-.17.55-.38 0-.19-.01-.82-.01-1.49-2.01.37-2.53-.49-2.69-.94-.09-.23-.48'
                  '-.94-.82-1.13-.28-.15-.68-.52-.01-.53.63-.01 1.08.58 1.23.82.72 1.21 1.87.87 2.33.66.07-.52.28-.87.51-1.07-1.78-.2-3.64'
                  '-.89-3.64-3.95 0-.87.31-1.59.82-2.15-.08-.2-.36-1.02.08-2.12 0 0 .67-.21 2.2.82.64-.18 1.32-.27 2-.27.68 0 1.36.09 2 .27'
                  ' 1.53-1.04 2.2-.82 2.2-.82.44 1.1.16 1.92.08 2.12.51.56.82 1.27.82 2.15 0 3.07-1.87 3.75-3.65 3.95.29.25.54.73.54 1.48 0'
                  ' 1.07-.01 1.93-.01 2.2 0 .21.15.46.55.38A8.013 8.013 0 0016 8c0-4.42-3.58-8-8-8z"/></svg>')


def marke_html():
    return (f'<a class="repo" href="{REPO_URL}" target="_blank" rel="noopener noreferrer" title="{html.escape(T("marke.repo_titel"))}">'
            f'{GITHUB_ZEICHEN}<span>{T("marke.repo")}</span></a>'
            '<div class="marke" title="yingasamo &amp; Claude"><div class="koepfe">'
            '<img src="/marke/du.png" alt="yingasamo"><img src="/marke/claude.svg" alt="Claude"></div>'
            '<span class="vibe" role="img" aria-label="vibecoding is cool"></span></div>')
