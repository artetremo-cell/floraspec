# Baustein von FloraSpec: Pflanzenprofile.
# Kein eigenständiges Modul: floraspec.py lädt alle Bausteine der Reihe nach in einen gemeinsamen
# Namensraum (wie früher die eine große Datei). Reihenfolge und Übersicht: bausteine/README.md

# Ein Profil = Name, weitere Namen (für die automatische Zuordnung über die Pflanzenart), Phasen mit Richtwerten
# (VPD, Temperatur, rLF), je Phase wahlweise eigene Nachtwerte ("nacht") und empfohlene Lichtstunden ("licht"),
# fürs ganze Profil wahlweise eine Kälte- und Hitzegrenze (Warnung, drinnen wie draußen). Eingebaut: Cannabis (PHASEN_ZIEL) + PROFIL_EINGEBAUT_ORDNER. Eigene und geänderte Profile liegen als JSON in
# PROFIL_ORDNER (gilt für alle Kameras); eine Datei mit der id eines eingebauten Profils ersetzt dieses.
PROFIL_ORDNER = DATENORT / "pflanzenprofile"
# Mit FloraSpec ausgelieferte Profile (wie Cannabis eingebaut): eine JSON-Datei je Profil, Texte je Sprache unter
# "uebersetzungen" (fehlt die Sprache, gilt Englisch, sonst Deutsch)
PROFIL_EINGEBAUT_ORDNER = BASIS / "pflanzenprofile_eingebaut"
PROFIL_KERN = ("id", "name", "namen", "beschreibung", "kaelte", "hitze", "phasen")
PROFIL_FORMAT = 2                      # 2: Nachtwerte, Lichtstunden, Kälte-/Hitzegrenze (Format 1 wird weiter gelesen)
PROFIL_ID = re.compile(r"[a-z0-9][a-z0-9_-]{0,39}")
PROFIL_GRENZEN = {"vpd": (0.0, 5.0), "temp": (-10.0, 50.0), "rlf": (1.0, 100.0)}
PROFIL_LICHT = (0.0, 24.0)
PROFIL_KAELTE = (-10.0, 30.0)
PROFIL_HITZE = (15.0, 50.0)
PROFIL_MAX_PHASEN = 20
PROFIL_MAX_DATEI = 100_000


def profil_slug(text, vergeben=()):
    """„Frühe Blüte“ → „fruehe-bluete“, eindeutig gegenüber vergeben."""
    t = text.strip().lower()
    for a, b in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("ß", "ss")):
        t = t.replace(a, b)
    t = re.sub(r"[^a-z0-9]+", "-", t).strip("-")[:36] or "profil"
    neu, n = t, 2
    while neu in vergeben:
        neu, n = f"{t}-{n}", n + 1
    return neu


def profil_eingebaut():
    return {"id": "cannabis", "name": "Cannabis", "namen": list(CANNABIS_NAMEN),
            "beschreibung": T("pp.cannabis_text"), "eingebaut": True, **CANNABIS_GRENZEN,
            "phasen": [{"id": p, "name": T("klima.phase_" + p), **{k: list(v) for k, v in PHASEN_ZIEL[p].items()},
                        "nacht": {k: list(v) for k, v in PHASEN_NACHT[p].items()},
                        **({"stillstand": True} if p in PHASEN_STILLSTAND else {})}
                       for p in PHASEN]}


def profil_zahl(x):
    v = float(str(x).replace(",", "."))
    if not math.isfinite(v):
        raise ValueError
    return v


def profil_bereiche(quelle, pname):
    """{"vpd": [von, bis], "temp": …, "rlf": …} aus einer Phase (oder ihren Nachtwerten), geprüft."""
    if not isinstance(quelle, dict):
        raise ValueError(T("pp.fehler_format"))
    neu = {}
    for k, (unten, oben) in PROFIL_GRENZEN.items():
        try:
            von, bis = (profil_zahl(x) for x in quelle.get(k))
        except (TypeError, ValueError):
            raise ValueError(T("pp.fehler_zahl", phase=pname)) from None
        if not unten <= von <= bis <= oben:
            raise ValueError(T("pp.fehler_bereich", phase=pname, wert=T("pp.wert_" + k),
                               von=f"{unten:g}", bis=f"{oben:g}"))
        neu[k] = [round(von, 2), round(bis, 2)]
    return neu


def profil_pruefen(d):
    """Eingelesenes Profil (Datei, Import, Editor) prüfen und bereinigen – ValueError mit verständlichem Text."""
    if not isinstance(d, dict):
        raise ValueError(T("pp.fehler_format"))
    name = str(d.get("name", "")).strip()[:60]
    if not name:
        raise ValueError(T("pp.fehler_name"))
    pid = str(d.get("id", "")).strip().lower()
    if not PROFIL_ID.fullmatch(pid):
        pid = profil_slug(name)
    namen = d.get("namen", [])
    if isinstance(namen, str):
        namen = namen.split(",")
    if not isinstance(namen, list):
        raise ValueError(T("pp.fehler_format"))
    namen = list(dict.fromkeys(n for n in (str(x).strip().lower()[:40] for x in [name] + namen[:30]) if n))
    phasen_roh = d.get("phasen", [])
    if not isinstance(phasen_roh, list) or not 1 <= len(phasen_roh) <= PROFIL_MAX_PHASEN:
        raise ValueError(T("pp.fehler_phasen", n=PROFIL_MAX_PHASEN))
    phasen, ids = [], set()
    for ph in phasen_roh:
        if not isinstance(ph, dict):
            raise ValueError(T("pp.fehler_format"))
        pname = str(ph.get("name", "")).strip()[:40]
        if not pname:
            raise ValueError(T("pp.fehler_phase_name"))
        phid = str(ph.get("id", "")).strip().lower()
        if not PROFIL_ID.fullmatch(phid) or phid in ids:
            phid = profil_slug(pname, ids)
        ids.add(phid)
        neu = {"id": phid, "name": pname, **profil_bereiche(ph, pname)}
        if ph.get("nacht"):
            neu["nacht"] = profil_bereiche(ph["nacht"], f'{pname} ({T("pp.nacht")})')
        licht = ph.get("licht")
        if licht not in (None, "", []):
            try:
                von, bis = (profil_zahl(x) for x in licht)
            except (TypeError, ValueError):
                raise ValueError(T("pp.fehler_licht", phase=pname)) from None
            if not PROFIL_LICHT[0] <= von <= bis <= PROFIL_LICHT[1]:
                raise ValueError(T("pp.fehler_licht", phase=pname))
            neu["licht"] = [round(von, 2), round(bis, 2)]
        if ph.get("stillstand") is True:
            neu["stillstand"] = True            # Wachstums-Stillstand ist in dieser Phase normal (keine Warnung)
        phasen.append(neu)
    erg = {"id": pid, "name": name, "namen": namen, "beschreibung": str(d.get("beschreibung", "")).strip()[:500]}
    for k, (unten, oben) in (("kaelte", PROFIL_KAELTE), ("hitze", PROFIL_HITZE)):
        v = d.get(k)
        if v in (None, ""):
            continue
        try:
            v = profil_zahl(v)
        except (TypeError, ValueError):
            v = None
        if v is None or not unten <= v <= oben:
            raise ValueError(T("pp.fehler_grenze", kv=f"{PROFIL_KAELTE[0]:g}", kb=f"{PROFIL_KAELTE[1]:g}",
                               hv=f"{PROFIL_HITZE[0]:g}", hb=f"{PROFIL_HITZE[1]:g}"))
        erg[k] = round(v, 1)
    if "kaelte" in erg and "hitze" in erg and erg["kaelte"] >= erg["hitze"]:
        raise ValueError(T("pp.fehler_grenze", kv=f"{PROFIL_KAELTE[0]:g}", kb=f"{PROFIL_KAELTE[1]:g}",
                           hv=f"{PROFIL_HITZE[0]:g}", hb=f"{PROFIL_HITZE[1]:g}"))
    erg["phasen"] = phasen
    return erg


_profile_merker = {}


def profile_mitgeliefert():
    """Profile aus PROFIL_EINGEBAUT_ORDNER, in der eingestellten Sprache. "_vergleich": dieselben Werte in allen
    Sprachen – eine unveränderte Kopie (z. B. früher importiert) gilt so nicht als „geändert“."""
    erg = []
    if not PROFIL_EINGEBAUT_ORDNER.is_dir():
        return erg
    code = SPRACHE["code"]
    dateien = sorted(PROFIL_EINGEBAUT_ORDNER.glob("*.json"))
    stand = (code, tuple((str(d), s.st_mtime_ns, s.st_size) for d in dateien for s in [d.stat()]))
    if _profile_merker.get("stand") == stand:       # unverändert: nicht alle Dateien neu lesen (wird oft gebraucht)
        return [dict(p) for p in _profile_merker["profile"]]
    for datei in dateien:
        try:
            roh = json.loads(datei.read_text(encoding="utf-8"))
            uebers = roh.get("uebersetzungen") if isinstance(roh.get("uebersetzungen"), dict) else {}
            fassungen = {"de": roh}
            for c, u in uebers.items():
                if isinstance(u, dict):
                    namen_ph = u.get("phasen") if isinstance(u.get("phasen"), dict) else {}
                    fassungen[c] = {**roh, "name": u.get("name", roh.get("name")),
                                    "beschreibung": u.get("beschreibung", roh.get("beschreibung", "")),
                                    "phasen": [{**ph, "name": namen_ph.get(ph.get("id"), ph.get("name"))}
                                               for ph in roh.get("phasen", [])]}
            geprueft = {c: profil_pruefen(f) for c, f in fassungen.items()}
        except (OSError, ValueError, AttributeError, TypeError) as e:
            melde(f"Eingebautes Pflanzenprofil {datei.name} übersprungen: {e}")
            continue
        p = dict(geprueft.get(code) or geprueft.get("en") or geprueft["de"])
        if p["id"] != datei.stem:
            continue
        p.update(eingebaut=True, _vergleich=[profil_kern(x) for x in geprueft.values()])
        erg.append(p)
    _profile_merker.update(profile=erg, stand=stand)
    return [dict(p) for p in erg]


def profil_kern(p):
    return {k: p[k] for k in PROFIL_KERN if k in p}


def profil_ohne_stillstand(kern):
    return {**kern, "phasen": [{k: v for k, v in ph.items() if k != "stillstand"} for ph in kern.get("phasen", [])]}


def lade_profile():
    """{id: Profil} – eingebaute (Cannabis + PROFIL_EINGEBAUT_ORDNER) und eigene (gleiche id = eingebautes
    geändert, "geaendert": True; eine unveränderte Kopie wird übergangen), alphabetisch nach Name – keine Pflanze vorn."""
    alle = {p["id"]: p for p in [profil_eingebaut()] + profile_mitgeliefert()}
    if PROFIL_ORDNER.is_dir():
        for datei in sorted(PROFIL_ORDNER.glob("*.json")):
            try:
                p = profil_pruefen(json.loads(datei.read_text(encoding="utf-8")))
            except (OSError, ValueError) as e:
                melde(f"Pflanzenprofil {datei.name} übersprungen: {e}")
                continue
            if p["id"] != datei.stem:
                continue
            if p["id"] in alle and alle[p["id"]].get("eingebaut"):
                vergleich = alle[p["id"]].get("_vergleich", [])
                if profil_kern(p) in vergleich:
                    continue
                # Kopie von vor der Stillstand-Angabe (Dezember 2026): gilt weiter als unverändert
                if not any(ph.get("stillstand") for ph in p["phasen"]) and \
                        profil_kern(p) in [profil_ohne_stillstand(x) for x in vergleich]:
                    continue
                p["geaendert"] = True
            alle[p["id"]] = p
    return dict(sorted(alle.items(), key=lambda kv: kv[1]["name"].casefold()))


def profil_speichern(p):
    p = profil_pruefen(p)
    PROFIL_ORDNER.mkdir(parents=True, exist_ok=True)
    json_schreiben(PROFIL_ORDNER / f"{p['id']}.json", {"floraspec_profil": PROFIL_FORMAT, **p})
    return p


def profil_loeschen(pid):
    if PROFIL_ID.fullmatch(pid or ""):
        (PROFIL_ORDNER / f"{pid}.json").unlink(missing_ok=True)


def profil_export(p):
    return json.dumps({"floraspec_profil": PROFIL_FORMAT, **profil_kern(p)},
                      ensure_ascii=False, indent=2)


def grow_profil(c, profile=None):
    """Profil dieses Grows: fest gewählt (c["profil"]) oder automatisch über die Pflanzenart."""
    profile = profile if profile is not None else lade_profile()
    if c.get("profil") in profile:
        return profile[c["profil"]]
    if c.get("profil"):
        return None
    for pflanze in c["pflanzen"]:
        art = (pflanze.get("art") or ART_STANDARD).strip().lower()
        for p in profile.values():
            if art in p["namen"]:
                return p
    return None


def grow_phase(c, profil=None):
    """Eingestellte Phase im Profil des Grows (oder None)."""
    profil = profil or grow_profil(c)
    if profil:
        return next((ph for ph in profil["phasen"] if ph["id"] == c.get("phase")), None)
    return None


def seite_profile(meldung="", fehler=False, bearbeiten=None, name=""):
    e = html.escape
    profile = lade_profile()
    meldung = f'<p class="{"minus" if fehler else "plus"}"><b>{e(meldung)}</b></p>' if meldung else ""
    zeilen = []
    for p in profile.values():
        art = T("pp.eingebaut_geaendert") if p.get("geaendert") else T("pp.eingebaut") if p.get("eingebaut") else T("pp.eigenes")
        weg = ""
        if not p.get("eingebaut") or p.get("geaendert"):
            frage = T("pp.zuruecksetzen_frage") if p.get("geaendert") else T("pp.loeschen_frage", name=p["name"])
            weg = (f'<form method="post" action="/profile/loeschen" style="display:inline;margin:0" '
                   f'data-frage="{e(frage)}"><input type="hidden" name="id" value="{e(p["id"])}">'
                   f'<button class="gefahr">{"↺ " + T("pp.zuruecksetzen") if p.get("geaendert") else "🗑 " + T("pp.loeschen")}</button></form>')
        zeilen.append(
            f'<tr><td style="text-align:left"><b>{e(p["name"])}</b><div class="klein">{e(", ".join(p["namen"]))}</div>'
            f'<div style="display:flex;flex-wrap:wrap;gap:6px;margin-top:6px">'
            f'<a href="/profile?bearbeiten={urllib.parse.quote(p["id"])}#editor"><button type="button">✏ {T("pp.bearbeiten")}</button></a>'
            f'<a href="/profile/export?id={urllib.parse.quote(p["id"])}"><button type="button">⬇ {T("pp.export")}</button></a>{weg}</div></td>'
            f'<td>{len(p["phasen"])}</td><td class="klein">{art}</td></tr>')
    liste = f"""<div class="karte"><h3 style="margin-top:0">📚 {T("pp.titel")}{hilfe_knopf("profile")}</h3>{meldung}
<p class="klein">{T("pp.einleitung")}</p>
<table><tr><th style="text-align:left">{T("pp.name")}</th><th>{T("pp.phasen")}</th><th>{T("pp.art")}</th></tr>
{"".join(zeilen)}</table>
<p><a href="/profile?bearbeiten=#editor"><button type="button">➕ {T("pp.neu")}</button></a></p></div>
<div class="karte"><h3 style="margin-top:0">⬆ {T("pp.import")}</h3><p class="klein">{T("pp.import_text")}</p>
<form method="post" action="/profile/import" enctype="multipart/form-data">
<input type="file" name="datei" accept=".json,application/json" required> <button>{T("pp.import_knopf")}</button></form></div>"""
    editor = ""
    if bearbeiten is not None:
        p = bearbeiten if isinstance(bearbeiten, dict) else profile.get(bearbeiten) or {
            "id": "", "name": name.strip()[:60], "namen": [], "beschreibung": "",
            "phasen": [{"id": "", "name": "", "vpd": ["", ""], "temp": ["", ""], "rlf": ["", ""]}]}
        z = lambda v: "" if v is None else v if isinstance(v, str) else f"{v:g}"

        def feld(n, v, s, unten, oben, pflicht=True, breite="5.5em"):
            return (f'<input type="number" name="{n}" value="{e(z(v))}" step="{s}" min="{unten:g}" max="{oben:g}"'
                    f'{" required" if pflicht else ""} inputmode="decimal" style="width:{breite}">')

        def reihe(ph):
            nacht = ph.get("nacht") if isinstance(ph.get("nacht"), dict) else None
            n = nacht or {k: ["", ""] for k in PROFIL_GRENZEN}
            licht = ph.get("licht") if isinstance(ph.get("licht"), list) and len(ph["licht"]) == 2 else ["", ""]
            titel = {"vpd": "VPD (kPa)", "temp": f'{T("klima.temp_kurz")} (°C)', "rlf": f'{T("klima.rlf_kurz")} (%)'}
            werte = "".join(
                f'<div><div class="klein"><b>{titel[k]}</b></div><div style="white-space:nowrap">☀ '
                f'{feld(k + "_von", ph[k][0], s, *PROFIL_GRENZEN[k])} – {feld(k + "_bis", ph[k][1], s, *PROFIL_GRENZEN[k])}</div>'
                f'<div class="nachtwerte"{"" if nacht else " hidden"} style="margin-top:4px;white-space:nowrap">🌙 '
                f'{feld("n_" + k + "_von", n[k][0], s, *PROFIL_GRENZEN[k], pflicht=bool(nacht))} – '
                f'{feld("n_" + k + "_bis", n[k][1], s, *PROFIL_GRENZEN[k], pflicht=bool(nacht))}</div></div>'
                for k, s in (("vpd", "0.05"), ("temp", "0.5"), ("rlf", "1")))
            werte += (f'<div><div class="klein"><b>💡 {T("pp.licht")}</b></div><div style="white-space:nowrap">'
                      f'{feld("licht_von", licht[0], "0.5", *PROFIL_LICHT, pflicht=False, breite="4.5em")} – '
                      f'{feld("licht_bis", licht[1], "0.5", *PROFIL_LICHT, pflicht=False, breite="4.5em")}</div></div>')
            return (f'<div class="phase" style="border:1px solid var(--linie);border-radius:10px;padding:10px 12px;margin:8px 0">'
                    f'<div style="display:flex;flex-wrap:wrap;gap:8px;align-items:center">'
                    f'<input type="hidden" name="ph_id" value="{e(ph["id"])}">'
                    f'<input name="ph_name" value="{e(ph["name"])}" maxlength="40" required placeholder="{e(T("pp.phase"))}" '
                    f'style="flex:1 1 12em;min-width:0;font-weight:600">'
                    '<span style="white-space:nowrap;display:flex;gap:4px">'
                    f'<button type="button" {bei_ereignis("click", "phSchieben", -1)} title="↑">↑</button>'
                    f'<button type="button" {bei_ereignis("click", "phSchieben", 1)} title="↓">↓</button>'
                    f'<button type="button" class="gefahr" {bei_ereignis("click", "phWeg")} title="{T("pp.phase_weg")}">✕</button></span></div>'
                    f'<div style="display:flex;flex-wrap:wrap;gap:10px 22px;margin-top:8px">{werte}</div>'
                    f'<label class="klein" style="display:block;margin:8px 0 0;font-weight:normal">'
                    f'<input type="checkbox" name="nacht"{" checked" if nacht else ""} {bei_ereignis("change", "phNacht")}> '
                    f'🌙 {T("pp.nachtwerte")}</label>'
                    f'<label class="klein" style="display:block;margin:4px 0 0;font-weight:normal">'
                    f'<input type="checkbox" name="stillstand"{" checked" if ph.get("stillstand") else ""}> '
                    f'💤 {T("pp.stillstand")}</label></div>')
        leer = reihe({"id": "", "name": "", "vpd": ["", ""], "temp": ["", ""], "rlf": ["", ""]})
        namen = p["namen"] if isinstance(p["namen"], list) else p["namen"].split(",")
        weitere = ", ".join(n.strip() for n in namen if n.strip() and n.strip().lower() != p["name"].strip().lower())
        editor = f"""<div class="karte" id="editor"><h3 style="margin-top:0">✏ {T("pp.editor_neu") if not p["id"] else T("pp.editor", name=e(p["name"]))}</h3>
{f'<p class="klein">{T("pp.eingebaut_hinweis")}</p>' if p.get("eingebaut") and not p.get("geaendert") else ""}
<form method="post" action="/profile/speichern" {bei_ereignis("submit", "phNummern")}>
<input type="hidden" name="id" value="{e(p["id"])}">
<label>{T("pp.name")}</label><input name="name" value="{e(p["name"])}" maxlength="60" required style="width:100%;max-width:28em;box-sizing:border-box">
<label>{T("pp.namen")}</label><input name="namen" value="{e(weitere)}" maxlength="600" style="width:100%;max-width:40em;box-sizing:border-box">
<div class="klein">{T("pp.namen_hilfe")}</div>
<label>{T("pp.beschreibung")}</label><textarea name="beschreibung" maxlength="500" rows="2">{e(p.get("beschreibung", ""))}</textarea>
<div style="display:flex;flex-wrap:wrap;gap:0 24px"><div><label>❄ {T("pp.kaelte")}</label>{feld("kaelte", p.get("kaelte"), "0.5", *PROFIL_KAELTE, pflicht=False, breite="7em")}</div>
<div><label>🔥 {T("pp.hitze")}</label>{feld("hitze", p.get("hitze"), "0.5", *PROFIL_HITZE, pflicht=False, breite="7em")}</div></div>
<div class="klein">{T("pp.grenzen_hilfe")}</div>
<label>{T("pp.phasen")}</label>
<div id="phasen">{"".join(reihe(ph) for ph in p["phasen"])}</div>
<div class="klein">{T("pp.nacht_hilfe")}</div>
<p><button type="button" {bei_ereignis("click", "phNeu")}>➕ {T("pp.phase_neu")}</button></p>
<p style="display:flex;flex-wrap:wrap;gap:8px"><button>{T("knopf.speichern")}</button><a href="/profile"><button type="button">{T("pp.abbrechen")}</button></a></p></form></div>
<template id="phase-leer">{leer}</template>
{SKRIPT}
function phNeu(){{const t=document.getElementById('phasen');if(t.querySelectorAll('.phase').length>={PROFIL_MAX_PHASEN})return;
t.appendChild(document.getElementById('phase-leer').content.firstElementChild.cloneNode(true))}}
function phNacht(c){{const z=c.closest('.phase');z.querySelectorAll('.nachtwerte').forEach(d=>{{d.hidden=!c.checked;
d.querySelectorAll('input').forEach(x=>{{x.required=c.checked;if(c.checked&&!x.value){{
const t=z.querySelector('[name^="'+x.name.slice(2).replace(/_\\d+$/,'')+'"]');if(t)x.value=t.value}}}})}})}}
function phWeg(b){{const t=document.getElementById('phasen');if(t.querySelectorAll('.phase').length>1)b.closest('.phase').remove()}}
function phSchieben(b,r){{const z=b.closest('.phase'),n=r<0?z.previousElementSibling:z.nextElementSibling;
if(n&&n.classList.contains('phase'))r<0?n.before(z):n.after(z)}}
function phNummern(f){{f.querySelectorAll('.phase').forEach((z,i)=>z.querySelectorAll('[name]').forEach(x=>{{
x.name=x.name.replace(/(_\\d+)?$/,'_'+i)}}));return true}}
aktion({{phNeu:phNeu,phNacht:phNacht,phWeg:phWeg,phSchieben:phSchieben,phNummern:phNummern}});
</script>"""
    return seite(T("pp.titel"), liste + editor, aktiv="klima")


def profil_aus_formular(form):
    wert = lambda k: form.get(k, [""])[0].strip()
    nummern = sorted({int(m.group(1)) for k in form for m in [re.fullmatch(r"ph_name_(\d+)", k)] if m})
    phasen = []
    for i in nummern:
        ph = {"id": wert(f"ph_id_{i}"), "name": wert(f"ph_name_{i}"),
              **{k: [wert(f"{k}_von_{i}"), wert(f"{k}_bis_{i}")] for k in PROFIL_GRENZEN}}
        if f"nacht_{i}" in form:
            ph["nacht"] = {k: [wert(f"n_{k}_von_{i}"), wert(f"n_{k}_bis_{i}")] for k in PROFIL_GRENZEN}
        if wert(f"licht_von_{i}") or wert(f"licht_bis_{i}"):
            ph["licht"] = [wert(f"licht_von_{i}"), wert(f"licht_bis_{i}")]
        if f"stillstand_{i}" in form:
            ph["stillstand"] = True
        phasen.append(ph)
    alt = wert("id")
    roh = {"id": alt, "name": wert("name"), "namen": wert("namen"), "beschreibung": wert("beschreibung"),
           "kaelte": wert("kaelte"), "hitze": wert("hitze"), "phasen": phasen}
    if not alt:                                  # neues Profil: id aus dem Namen, nichts Vorhandenes überschreiben
        roh["id"] = profil_slug(wert("name"), lade_profile())
    elif not PROFIL_ID.fullmatch(alt):
        raise ValueError(T("pp.fehler_format"))
    return roh


def profil_importieren(dateien):
    if not dateien:
        raise ValueError(T("pp.fehler_datei"))
    name, daten = dateien[0]
    if len(daten) > PROFIL_MAX_DATEI:
        raise ValueError(T("pp.fehler_datei"))
    try:
        roh = json.loads(daten.decode("utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise ValueError(T("pp.fehler_datei")) from None
    if not isinstance(roh, dict) or not ("floraspec_profil" in roh or "planty_profil" in roh):  # ALT_PLANTY: Dateien von vor der Umbenennung
        raise ValueError(T("pp.fehler_datei"))
    p = profil_pruefen(roh)
    vorhanden = lade_profile()
    if p["id"] in vorhanden:                     # nichts still überschreiben: als Kopie mit neuer id
        p["id"] = profil_slug(p["id"], vorhanden)
        p["name"] = f'{p["name"]} ({T("pp.import_kopie")})'[:60]
    return profil_speichern(p)
