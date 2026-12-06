# Baustein von Planty healthcare: Aussehen: Hintergrund, eigenes Logo, Abzeichen.
# Kein eigenständiges Modul: planty.py lädt alle Bausteine der Reihe nach in einen gemeinsamen
# Namensraum (wie früher die eine große Datei). Reihenfolge und Übersicht: bausteine/README.md

# Standard: feines Muster aus Blättern und Blüten (muster.svg, als Maske – passt sich Hell/Dunkel an).
# Wahlweise ein eigenes Bild (Vereinslogo, Katzenfoto …) oder gar keiner. Gilt für alle Kameras.
HINTERGRUND_ORDNER = DATEN / "hintergrund"
HINTERGRUND_ARTEN = ("planty", "bild", "aus")
HINTERGRUND_ANORDNUNG = ("fuellen", "kacheln", "mitte")
HINTERGRUND_MAX_MB = 15                   # größer wird nicht angenommen
HINTERGRUND_MAX_PIXEL = 2560              # längste Seite des gespeicherten Bildes
MUSTER_GROESSE = 900                      # Kachelgröße von muster.svg


def lade_darstellung():
    d = lade_gesamt().get("darstellung")
    d = d if isinstance(d, dict) else {}
    erg = {"art": d.get("art") if d.get("art") in HINTERGRUND_ARTEN else "planty",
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
        erg["art"] = "planty"
    return erg


def hintergrund_css(oeffentlich=False):
    """CSS für die Hintergrund-Ebene. Ohne Anmeldung (Login-Seite) nie das eigene Bild – das bleibt privat."""
    try:
        d = lade_darstellung()
    except Exception:
        d = {"art": "planty", "staerke": 20, "anordnung": "fuellen", "bild": "", "logo_an": True, "logo_bild": ""}
    art = "planty" if oeffentlich and d["art"] == "bild" else d["art"]
    if art == "aus":
        return ""
    ebene = f"body::before{{content:'';position:fixed;inset:0;z-index:-1;pointer-events:none;opacity:{d['staerke'] / 100:g};"
    if art == "planty":
        maske = f"url(/muster.svg) 0 0/{MUSTER_GROESSE}px {MUSTER_GROESSE}px repeat"
        return ebene + f"background:var(--muster);-webkit-mask:{maske};mask:{maske}}}"
    lage = {"fuellen": "center/cover no-repeat", "kacheln": "0 0/auto repeat",
            "mitte": "center/min(60vw,60vh) auto no-repeat"}[d["anordnung"]]
    return ebene + f"background:url(/hintergrund/{d['bild']}) {lage}}}"


def hintergrund_karte(meldung="", fehler=False):
    d = lade_darstellung()
    e = html.escape
    if meldung:
        farbe = "var(--gefahr)" if fehler else "var(--plus)"
        meldung = f'<p style="border-left:4px solid {farbe};padding:6px 10px;background:var(--bg)"><b>{e(meldung)}</b></p>'
    arten = {"planty": T("hg.art_planty"), "bild": T("hg.art_bild"), "aus": T("hg.art_aus")}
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
 oninput="document.getElementById('hg-wert').textContent=this.value+' %'">
<p><button name="aktion" value="speichern">{T("knopf.speichern")}</button> {jetzt}</p></form></div>"""


def bild_hochladen(daten, art, max_pixel):
    """Hochgeladenes Bild prüfen, verkleinern und ohne Metadaten (Ort, Kamera …) neu speichern →
    Dateiname „<art>-xxxxxxxx.png/jpg“ in HINTERGRUND_ORDNER. Ältere Bilder dieser Art werden ersetzt."""
    if len(daten) > HINTERGRUND_MAX_MB * 1024 * 1024:
        raise ValueError(T("hg.zu_gross", mb=HINTERGRUND_MAX_MB))
    try:
        bild = Image.open(io.BytesIO(daten))
        if bild.width * bild.height > 60_000_000:
            raise ValueError
        bild = ImageOps.exif_transpose(bild)
        bild.thumbnail((max_pixel, max_pixel), Image.LANCZOS)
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
        d.update(bild="", art="planty" if d["art"] == "bild" else d["art"])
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


# Standard: das Planty-Zeichen. Wahlweise ein eigenes Bild (Pflanzenfoto, Vereinslogo …) oder ganz aus.
# Das eigene Bild erscheint nur nach der Anmeldung – auf der Anmeldeseite immer das Planty-Zeichen.
LOGO_MAX_PIXEL = 512


def logo_rahmen_html(oeffentlich=False):
    d = lade_darstellung()
    if not d["logo_an"]:
        return ""
    if d["logo_bild"] and not oeffentlich:
        return (f'<a class="eigenlogo eigen" href="/" title="{html.escape(T("logo.start"))}">'
                f'<img src="/logo/{html.escape(d["logo_bild"])}" alt=""></a>')
    return (f'<a class="eigenlogo" href="/" title="Planty healthcare">'
            f'<img src="/marke/planty-icon.svg" alt="Planty healthcare"></a>')


def logo_karte(meldung="", fehler=False):
    d = lade_darstellung()
    e = html.escape
    if meldung:
        farbe = "var(--gefahr)" if fehler else "var(--plus)"
        meldung = f'<p style="border-left:4px solid {farbe};padding:6px 10px;background:var(--bg)"><b>{e(meldung)}</b></p>'
    vorschau = (f'/logo/{e(d["logo_bild"])}' if d["logo_bild"] else "/marke/planty-icon.svg")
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
    melde(f"Logo-Rahmen: {'aus' if not d['logo_an'] else ('eigenes Bild' if d['logo_bild'] else 'Planty')}")
    return meldung


# Fest im Code (keine Einstellung): unten rechts wir beide – yingasamo und Claude – mit „vibecoding is cool“
# (Handschrift: Schrift „Caveat“, SIL Open Font License, als Bild), unten links der Link zum Quellcode.
MARKE_ORDNER = BASIS / "marke"
MARKE_DATEIEN = {"du.png": "image/png", "claude.svg": "image/svg+xml", "vibecoding.png": "image/png",
                 # Planty-Logo: Zeichen (durchsichtig), App-Symbol (Browser-Tab), Schriftzug für helle/dunkle Flächen
                 "planty-icon.svg": "image/svg+xml", "planty-app-icon.svg": "image/svg+xml",
                 "planty-app-icon-180.png": "image/png", "planty-logo-quer.svg": "image/svg+xml",
                 "planty-logo-quer-hell.svg": "image/svg+xml"}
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
