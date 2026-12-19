# Baustein von FloraSpec: Tagebuch je Grow.
# Kein eigenständiges Modul: floraspec.py lädt alle Bausteine der Reihe nach in einen gemeinsamen
# Namensraum (wie früher die eine große Datei). Reihenfolge und Übersicht: bausteine/README.md

TAGEBUCH_ARTEN = ("notiz", "beobachtung", "pflege", "problem")
TAGEBUCH_SYMBOL = {"notiz": "📝", "beobachtung": "👀", "pflege": "💧", "problem": "⚠️"}
TAGEBUCH_MAX_FOTOS = 6              # je Eintrag
TAGEBUCH_FOTO_PIXEL = 1600          # längste Seite hochgeladener Fotos


def tagebuch_ordner(grow=""):
    """Ordner mit tagebuch.json: der laufende Grow ("") oder ein abgeschlossener."""
    if not grow:
        return P().ordner
    d = (P().grows / grow).resolve()
    if d.parent != P().grows.resolve() or not d.is_dir():
        raise ValueError(T("fehler.grow_unbekannt"))
    return d


def lade_tagebuch(ordner=None):
    try:
        d = json.loads(text_lesen((ordner or P().ordner) / "tagebuch.json"))
    except (OSError, ValueError):
        return []
    return [e for e in d.get("eintraege", []) if isinstance(e, dict) and e.get("id")] if isinstance(d, dict) else []


def speichere_tagebuch(eintraege, ordner=None):
    datei = (ordner or P().ordner) / "tagebuch.json"
    eintraege.sort(key=lambda e: e["zeit"])
    json_schreiben(datei, {"eintraege": eintraege}, einrueckung=1)


def tagebuch_bild_lesen(daten):
    """Bytes → Bild, gedreht nach EXIF (Handyfotos). ValueError, wenn es kein Bild ist."""
    try:
        bild = Image.open(io.BytesIO(daten))
        if bild.width * bild.height > 60_000_000:     # > 60 Megapixel: kein Handyfoto, würde den Pi lahmlegen
            raise ValueError
        # Gleich hier verkleinern (JPEG schon beim Dekodieren): Bis zu 6 Fotos je Eintrag werden erst alle geprüft –
        # in voller Größe lagen sonst bis zu 6 × 180 MB gleichzeitig im Speicher (im Test 2 GB für 1 MB PNGs).
        bild.draft("RGB", (TAGEBUCH_FOTO_PIXEL, TAGEBUCH_FOTO_PIXEL))
        bild.thumbnail((TAGEBUCH_FOTO_PIXEL, TAGEBUCH_FOTO_PIXEL), Image.LANCZOS)
        return ImageOps.exif_transpose(bild).convert("RGB")
    except Exception:
        raise ValueError(T("fehler.tagebuch_bild")) from None


def tagebuch_foto_speichern(bild, ordner, zeit):
    """Bild verkleinert als JPEG in ordner/tagebuch – gibt den Dateinamen zurück."""
    bild.thumbnail((TAGEBUCH_FOTO_PIXEL, TAGEBUCH_FOTO_PIXEL), Image.LANCZOS)
    (ordner / "tagebuch").mkdir(exist_ok=True)
    ziel = freier_name(ordner / "tagebuch" / f"{zeit[:19].replace(':', '').replace('T', '_')}.jpg")
    bild.save(ziel, "JPEG", quality=85)
    return ziel.name


def tagebuch_kamerafoto():
    """Aktuelles Foto der Kamera (volle Auflösung); antwortet sie nicht, das letzte Arbeitsfoto."""
    if not modul_an("kamera"):
        return None
    try:
        with P().foto_sperre:
            return foto_machen(lade_config(), 1)[0][1]
    except Exception as e:
        melde(f"Tagebuch: Kamera antwortet nicht ({e}) – nehme das letzte Foto")
    for m in reversed(lese_messungen()):
        f = P().fotos / m["datei"]
        if f.is_file():
            return f.read_bytes()
    return None


def tagebuch_speichern(felder, dateien):
    """Neuer oder geänderter Eintrag aus dem Formular. Gibt (grow, id) zurück."""
    wert = lambda k: (felder.get(k) or [""])[0].strip()
    grow = wert("grow")
    ordner = tagebuch_ordner(grow)
    text = wert("text")[:5000]
    if not text:
        raise ValueError(T("fehler.tagebuch_text"))
    try:
        zeit = datetime.fromisoformat(wert("zeit")).replace(second=0, microsecond=0).isoformat()
    except ValueError:
        zeit = datetime.now().replace(second=0, microsecond=0).isoformat()
    art = wert("art") if wert("art") in TAGEBUCH_ARTEN else "notiz"
    pflanzen = sorted({int(x) for x in felder.get("pflanze", []) if x.isdigit() and 1 <= int(x) <= MAX_PFLANZEN})
    with P().tagebuch_sperre:
        eintraege = lade_tagebuch(ordner)
        alt = next((e for e in eintraege if e["id"] == wert("id")), None) if wert("id") else None
        if wert("id") and not alt:
            raise ValueError(T("fehler.tagebuch_weg"))
        fotos = [f for f in (alt or {}).get("fotos", []) if f not in felder.get("foto_weg", [])]
        weg = [f for f in (alt or {}).get("fotos", []) if f not in fotos]
        neue = [d for _, d in dateien]
        if wert("kamerafoto") == "on" and not grow:
            k = tagebuch_kamerafoto()
            if k:
                neue.insert(0, k)
        if len(fotos) + len(neue) > TAGEBUCH_MAX_FOTOS:
            raise ValueError(T("fehler.tagebuch_fotos", n=TAGEBUCH_MAX_FOTOS))
        bilder = [tagebuch_bild_lesen(d) for d in neue]      # erst alle prüfen, dann speichern
        for b in bilder:
            fotos.append(tagebuch_foto_speichern(b, ordner, zeit))
        e = alt or {"id": os.urandom(4).hex(), "erstellt": datetime.now().replace(microsecond=0).isoformat()}
        e.update(zeit=zeit, art=art, text=text, pflanzen=pflanzen, fotos=fotos, merken=wert("merken") == "on")
        if alt:
            e["geaendert"] = datetime.now().replace(microsecond=0).isoformat()
        else:
            eintraege.append(e)
        speichere_tagebuch(eintraege, ordner)
        for f in weg:
            (ordner / "tagebuch" / f).unlink(missing_ok=True)
    melde(("Tagebuch: Eintrag geändert" if alt else "Tagebuch: neuer Eintrag")
          + (f" ({len(fotos)} Foto(s))" if fotos else "") + (f" – Grow „{grow}“" if grow else ""))
    return grow, e["id"]


def tagebuch_loeschen(grow, eid):
    ordner = tagebuch_ordner(grow)
    with P().tagebuch_sperre:
        eintraege = lade_tagebuch(ordner)
        e = next((x for x in eintraege if x["id"] == eid), None)
        if not e:
            return
        eintraege.remove(e)
        speichere_tagebuch(eintraege, ordner)
        for f in e.get("fotos", []):
            (ordner / "tagebuch" / f).unlink(missing_ok=True)
    melde("Tagebuch: Eintrag gelöscht")


def tagebuch_merken(grow, eid, merken):
    ordner = tagebuch_ordner(grow)
    with P().tagebuch_sperre:
        eintraege = lade_tagebuch(ordner)
        for e in eintraege:
            if e["id"] == eid:
                e["merken"] = merken
        speichere_tagebuch(eintraege, ordner)


def tagebuch_gemerkt():
    """Alle gemerkten Einträge dieser Kamera (laufender und frühere Grows): [(grow, eintrag)], neueste zuerst."""
    erg = [("", e) for e in lade_tagebuch() if e.get("merken")]
    if P().grows.is_dir():
        for d in P().grows.iterdir():
            if d.is_dir():
                erg += [(d.name, e) for e in lade_tagebuch(d) if e.get("merken")]
    return sorted(erg, key=lambda x: x[1]["zeit"], reverse=True)


def tagebuch_zurueckholen(quelle):
    """Beim Fortsetzen: Einträge und Fotos des alten Grows zu den aktuellen holen."""
    alt = lade_tagebuch(quelle)
    with P().tagebuch_sperre:
        jetzt = lade_tagebuch()
        ids = {e["id"] for e in jetzt}
        for e in alt:
            neu_namen = []
            for f in e.get("fotos", []):
                q = quelle / "tagebuch" / f
                if q.is_file():
                    P().tagebuch_fotos.mkdir(exist_ok=True)
                    ziel = freier_name(P().tagebuch_fotos / f)
                    verschieben(str(q), str(ziel))
                    neu_namen.append(ziel.name)
            e["fotos"] = neu_namen
            if e["id"] in ids:
                e["id"] = os.urandom(4).hex()
            jetzt.append(e)
        if alt:
            speichere_tagebuch(jetzt)
    (quelle / "tagebuch.json").unlink(missing_ok=True)


def fruehere_grows():
    if not P().grows.is_dir():
        return []
    erg = []
    for d in sorted(P().grows.iterdir()):
        csvd = d / "messungen.csv"
        if d.is_dir() and csvd.exists():
            with csvd.open(newline="", encoding="utf-8") as f:
                zeilen = list(csv.DictReader(f))
            erg.append({"name": d.name, "messungen": len(zeilen),
                        "tage": len({z["zeit"][:10] for z in zeilen})})
    return erg


def tagebuch_karte():
    """Kleine Karte in der Übersicht: die letzten drei Einträge und ein Link zum Tagebuch."""
    eintraege = sorted(lade_tagebuch(), key=lambda x: x["zeit"], reverse=True)
    pflanzen, start = tagebuch_kontext("")
    fmt = lade_config()["datumsformat"]
    inhalt = "".join(f'<div class="klein" style="margin-top:8px">{datum_text(x["zeit"][:10], fmt)}</div>'
                     + tagebuch_eintrag_html(x, "", pflanzen, start, knoepfe=False) for x in eintraege[:3])
    return (f'<div class="karte"><div style="display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap">'
            f'<h3 style="margin:0">{T("tagebuch.titel")}{hilfe_knopf("tagebuch")}</h3><a href="/tagebuch#formular"><button type="button">'
            f'{T("tagebuch.neu_knopf")}</button></a></div>'
            + (inhalt + f'<p class="klein"><a href="/tagebuch">{T("tagebuch.alle_eintraege", n=len(eintraege))}</a></p>'
               if eintraege else f'<p class="klein">{T("tagebuch.leer_kurz")}</p>') + '</div>')


def tagebuch_kontext(grow):
    """(pflanzen, startdatum) des laufenden oder eines abgeschlossenen Grows – für Namen und „Tag X“."""
    if not grow:
        cfg = lade_config()
        start = cfg.get("grow_start") or ""
        pflanzen, g = cfg["pflanzen"], cfg
        if not start:
            m = lese_messungen()
            start = m[0]["zeit"] if m else ""
    else:
        try:
            g = json.loads((tagebuch_ordner(grow) / "grow.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            g = {}
        pflanzen, start = g.get("pflanzen") or [], g.get("grow_start") or ""
    return pflanzen, grow_startdatum({**g, "pflanzen": pflanzen}, start)


def tagebuch_eintrag_html(e, grow, pflanzen, start, knoepfe=True):
    art = e.get("art") if e.get("art") in TAGEBUCH_ARTEN else "notiz"
    arten = {"notiz": T("tagebuch.art.notiz"), "beobachtung": T("tagebuch.art.beobachtung"),
             "pflege": T("tagebuch.art.pflege").split(" (")[0], "problem": T("tagebuch.art.problem")}
    g = urllib.parse.quote(grow)
    pfl = "".join(f' <span style="color:{pflanzen_farbe(n)}">●</span> {html.escape(pflanzen[n - 1]["name"])}'
                  for n in e.get("pflanzen", []) if 1 <= n <= len(pflanzen))
    fotos = "".join(f'<a href="/tagebuch.jpg?grow={g}&f={urllib.parse.quote(f)}" target="_blank">'
                    f'<img src="/tagebuch.jpg?grow={g}&f={urllib.parse.quote(f)}" alt="" loading="lazy"></a>'
                    for f in e.get("fotos", []))
    k = ""
    if knoepfe:
        k = (f'<a class="tb-knopf" href="/tagebuch?grow={g}&bearbeiten={e["id"]}#formular">{T("tagebuch.bearbeiten")}</a>'
             f'<form method="post" action="/tagebuch/loeschen" style="display:inline;margin:0" '
             f'onsubmit="return confirm(tbTexte.loeschen)"><input type="hidden" name="grow" value="{html.escape(grow)}">'
             f'<input type="hidden" name="id" value="{e["id"]}"><button class="tb-knopf">{T("tagebuch.loeschen")}</button></form>')
    return (f'<div class="eintrag {art}" id="e-{e["id"]}" data-art="{art}">'
            f'<div class="klein">{e["zeit"][11:16]} · {TAGEBUCH_SYMBOL[art]} {arten[art]}'
            f'{" · 📌 " + T("tagebuch.gemerkt_kurz") if e.get("merken") else ""}{pfl} {k}</div>'
            f'<div class="text">{html.escape(e.get("text", ""))}</div>'
            + (f'<div class="tb-fotos">{fotos}</div>' if fotos else "") + '</div>')


def tagebuch_gemerkt_html(mit_knopf=True):
    gemerkt = tagebuch_gemerkt()
    if not gemerkt:
        return ""
    fmt = lade_config()["datumsformat"]
    zeilen = ""
    for grow, e in gemerkt:
        knopf = ""
        if mit_knopf:
            knopf = (f'<form method="post" action="/tagebuch/merken" style="display:inline;margin:0">'
                     f'<input type="hidden" name="grow" value="{html.escape(grow)}"><input type="hidden" name="id" value="{e["id"]}">'
                     f'<input type="hidden" name="merken" value="0"><button class="tb-knopf">{T("tagebuch.erledigt")}</button></form>')
        herkunft = html.escape(grow) if grow else T("tagebuch.dieser_grow")
        zeilen += (f'<div class="eintrag"><div class="klein">{datum_text(e["zeit"][:10], fmt)} · {herkunft} {knopf}</div>'
                   f'<div class="text">{html.escape(e.get("text", ""))}</div></div>')
    return (f'<div class="karte"><h3 style="margin-top:0">{T("tagebuch.gemerkt_titel")}</h3>'
            f'<p class="klein">{T("tagebuch.gemerkt_hilfe")}</p>{zeilen}</div>')


def seite_tagebuch(grow="", bearbeiten="", meldung="", form=None):
    cfg = lade_config()
    try:
        ordner = tagebuch_ordner(grow)
    except ValueError:
        grow, ordner = "", P().ordner
    pflanzen, start = tagebuch_kontext(grow)
    eintraege = lade_tagebuch(ordner)
    fmt = cfg["datumsformat"]
    e = html.escape
    # Auswahl: laufender Grow / frühere Grows
    grows = [g["name"] for g in fruehere_grows()]
    wahl = ""
    if grows:
        opts = f'<option value=""{"" if grow else " selected"}>{T("tagebuch.aktuell")}</option>' + "".join(
            f'<option value="{e(g)}"{" selected" if g == grow else ""}>{e(g)}</option>' for g in reversed(grows))
        wahl = (f'<select onchange="location.href=\'tagebuch?grow=\'+encodeURIComponent(this.value)" '
                f'style="max-width:100%">{opts}</select>')
    # Formular (neu oder bearbeiten)
    alt = next((x for x in eintraege if x["id"] == bearbeiten), None) if bearbeiten else None
    f = form or {}
    fw = lambda k, std="": (f.get(k) or [std])[0] if form else std
    text = fw("text", (alt or {}).get("text", ""))
    zeit = fw("zeit", ((alt or {}).get("zeit") or datetime.now().replace(second=0, microsecond=0).isoformat())[:16])
    art = fw("art", (alt or {}).get("art", "beobachtung"))
    gewaehlt = set(f.get("pflanze", [])) if form else {str(n) for n in (alt or {}).get("pflanzen", [])}
    merken = (fw("merken") == "on") if form else bool((alt or {}).get("merken"))
    arten = "".join(f'<option value="{a}"{" selected" if a == art else ""}>{TAGEBUCH_SYMBOL[a]} '
                    + {"notiz": T("tagebuch.art.notiz"), "beobachtung": T("tagebuch.art.beobachtung"),
                       "pflege": T("tagebuch.art.pflege"), "problem": T("tagebuch.art.problem")}[a] + '</option>'
                    for a in TAGEBUCH_ARTEN)
    pfl = ""
    if len(pflanzen) > 1:
        pfl = (f'<label>{T("tagebuch.pflanzen")}</label><div>' + "".join(
            f'<label style="display:inline;margin-right:14px"><input type="checkbox" name="pflanze" value="{i}"'
            f'{" checked" if str(i) in gewaehlt else ""}> <span style="color:{pflanzen_farbe(i)}">●</span> {e(x["name"])}</label>'
            for i, x in enumerate(pflanzen, 1)) + '</div>')
    vorhanden = ""
    if alt and alt.get("fotos"):
        g = urllib.parse.quote(grow)
        vorhanden = (f'<label>{T("tagebuch.fotos_vorhanden")}</label><div class="tb-fotos">' + "".join(
            f'<label style="text-align:center"><img src="/tagebuch.jpg?grow={g}&f={urllib.parse.quote(x)}" alt="">'
            f'<input type="checkbox" name="foto_weg" value="{e(x)}"> {T("tagebuch.foto_entfernen")}</label>'
            for x in alt["fotos"]) + '</div>')
    kamerafoto = ""
    if not grow and cfg["grow_laeuft"] and not alt and modul_an("kamera"):
        kamerafoto = (f'<label><input type="checkbox" name="kamerafoto"{" checked" if fw("kamerafoto") == "on" else ""}> '
                      f'{T("tagebuch.kamerafoto")}</label>')
    formular_html = f"""<div class="karte" id="formular"><h3 style="margin-top:0">{T("tagebuch.bearbeiten_titel") if alt else T("tagebuch.neu_titel")}</h3>
{f'<p class="minus"><b>{e(meldung)}</b></p>' if meldung else ""}
<form method="post" action="/tagebuch" enctype="multipart/form-data">
<input type="hidden" name="grow" value="{e(grow)}"><input type="hidden" name="id" value="{e(alt["id"]) if alt else ""}">
<textarea name="text" maxlength="5000" required placeholder="{e(T("tagebuch.text_bsp"))}">{e(text)}</textarea>
<div class="zwei"><div><label>{T("tagebuch.art")}</label><select name="art">{arten}</select></div>
<div><label>{T("tagebuch.zeit")}</label><input type="datetime-local" name="zeit" value="{e(zeit)}"></div></div>
{pfl}{vorhanden}
<label>{T("tagebuch.fotos", n=TAGEBUCH_MAX_FOTOS)}</label><input type="file" name="dateien" accept="image/*" multiple>
{kamerafoto}
<label><input type="checkbox" name="merken"{" checked" if merken else ""}> {T("tagebuch.merken")}</label>
<p><button>{T("tagebuch.speichern")}</button>
{f'<a href="/tagebuch?grow={urllib.parse.quote(grow)}" style="margin-left:12px">{T("tagebuch.abbrechen")}</a>' if alt else ""}</p>
</form></div>"""
    if not darf("tagebuch"):
        formular_html = ""              # ohne Recht „Tagebuch“: nur lesen (die Karte bliebe sonst leer stehen)
    # Liste: neueste zuerst, nach Tagen gruppiert
    liste, tag_vorher = "", None
    for x in sorted(eintraege, key=lambda x: x["zeit"], reverse=True):
        tag = x["zeit"][:10]
        if tag != tag_vorher:
            nr = ""
            if start:
                try:
                    d = (date.fromisoformat(tag) - start).days + 1
                    nr = T("tagebuch.tag_nr", nr=d) + " · " if d >= 1 else ""
                except ValueError:
                    pass
            liste += f'<h3 class="tb-tag" data-tag="{tag}">{nr}{datum_text(tag, fmt)}</h3>'
            tag_vorher = tag
        liste += tagebuch_eintrag_html(x, grow, pflanzen, start)
    filter_knoepfe = (f'<button type="button" class="an" data-f="">{T("tagebuch.alle")}</button>' + "".join(
        f'<button type="button" data-f="{a}">{TAGEBUCH_SYMBOL[a]}</button>' for a in TAGEBUCH_ARTEN))
    js_texte = json.dumps({"loeschen": T("tagebuch.loeschen_frage")}).replace("</", "<\\/")
    kopf = T("tagebuch.titel_grow", name=e(grow)) if grow else T("tagebuch.titel")
    return seite(T("seite.tagebuch"), f"""
{tagebuch_gemerkt_html() if not grow else ""}
<div class="karte"><div style="display:flex;gap:12px;align-items:center;flex-wrap:wrap;justify-content:space-between">
<h2 style="margin:0">{kopf}</h2>{wahl}</div>
<p class="klein">{T("tagebuch.hilfe")}</p></div>
{formular_html}
<div class="karte"><div class="tb-filter" style="display:flex;gap:8px;flex-wrap:wrap;align-items:center">
<input type="text" id="tb-suche" placeholder="{e(T("tagebuch.suche"))}" style="flex:1;min-width:160px">{filter_knoepfe}</div>
{liste or f'<p class="klein">{T("tagebuch.leer")}</p>'}
<p class="klein" id="tb-nichts" style="display:none">{T("tagebuch.nichts_gefunden")}</p></div>
<script>const tbTexte={js_texte};
(function(){{let art="";const s=document.getElementById("tb-suche");
function filtern(){{const q=s.value.toLowerCase();let n=0;
document.querySelectorAll(".eintrag[data-art]").forEach(d=>{{const ok=(!art||d.dataset.art==art)&&(!q||d.textContent.toLowerCase().includes(q));
d.style.display=ok?"":"none";if(ok)n++}});
document.querySelectorAll(".tb-tag").forEach(h=>{{let x=h.nextElementSibling,sicht=false;
while(x&&!x.classList.contains("tb-tag")){{if(x.style.display!="none")sicht=true;x=x.nextElementSibling}}h.style.display=sicht?"":"none"}});
document.getElementById("tb-nichts").style.display=n||!document.querySelector(".eintrag[data-art]")?"none":""}}
s.addEventListener("input",filtern);
document.querySelectorAll(".tb-filter button").forEach(b=>b.addEventListener("click",()=>{{art=b.dataset.f;
document.querySelectorAll(".tb-filter button").forEach(c=>c.classList.toggle("an",c==b));filtern()}}))}})()</script>
""", aktiv="tagebuch")
