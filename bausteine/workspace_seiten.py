# Baustein von FloraSpec: Workspace-Seiten – Übersicht /w/<id>/, Verwaltung /workspaces, Frage nach dem Datenumzug.
# Kein eigenständiges Modul: floraspec.py lädt alle Bausteine der Reihe nach in einen gemeinsamen
# Namensraum (wie früher die eine große Datei). Reihenfolge und Übersicht: bausteine/README.md

WS_SYMBOL = {"zelt": "⛺", "raum": "🏠", "gewaechshaus": "🏡", "beet": "🌿", "balkon": "🪴", "sonstiges": "📦"}


def workspace_symbol(w):
    return WS_SYMBOL.get(w.get("art"), "🌱")


def _ws_auswahl(name, werte, aktiv, praefix):
    return (f'<select name="{name}">' + "".join(f'<option value="{v}"{" selected" if v == aktiv else ""}>{T(praefix + (v or "keine"))}</option>'
                                                for v in werte) + "</select>")


def _ws_felder(w=None):
    w = w or {}
    return (f'<label>{T("ws.name")}</label><input type="text" name="name" maxlength="{WS_NAME_MAX}" required '
            f'value="{html.escape(w.get("name", ""))}" placeholder="{html.escape(T("ws.name_beispiel"))}">'
            f'<label>{T("ws.art")}</label>{_ws_auswahl("art", ("",) + WS_ARTEN, w.get("art", ""), "ws.art_")}'
            f'<label>{T("ws.standort")}</label>{_ws_auswahl("standort", STANDORTE, w.get("standort", "innen"), "ws.standort_")}')


def _alter_text(zeit):
    minuten = max(0, int((time.time() - zeit) / 60))
    if minuten < 60:
        return T("ws.vor_min", n=minuten)
    if minuten < 48 * 60:
        return T("ws.vor_std", n=minuten // 60)
    return T("ws.vor_tagen", n=minuten // 1440)


def verlauf_svg(punkte, breite=260, hoehe=46):
    """Kleine Kurve [(zeit, wert)] – ohne Achsen, die Spanne steht im Titel daneben."""
    if len(punkte) < 2:
        return ""
    t0, t1 = punkte[0][0], punkte[-1][0]
    lo, hi = min(w for _, w in punkte), max(w for _, w in punkte)
    xy = " ".join(f"{(t - t0) / max(1, t1 - t0) * breite:.1f},{hoehe - 3 - (w - lo) / ((hi - lo) or 1) * (hoehe - 6):.1f}" for t, w in punkte)
    return (f'<svg viewBox="0 0 {breite} {hoehe}" style="width:100%;height:{hoehe}px" preserveAspectRatio="none" aria-hidden="true">'
            f'<polyline points="{xy}" fill="none" stroke="var(--akzent)" stroke-width="2" vector-effect="non-scaling-stroke"/></svg>')


def _messwert_kacheln(w):
    reihen, teile = messreihen(w["id"]), []
    for g in dict.fromkeys(r["groesse"] for r in reversed(reihen)):
        r = hauptreihe(w["id"], g, reihen)
        punkte = messwert_verlauf(r["id"], time.time() - 86400, None, 1800)
        spanne = (f' · 24 h: {groesse_text(g, min(x for _, x in punkte))} – {groesse_text(g, max(x for _, x in punkte))}' if len(punkte) > 1 else "")
        teile.append(f'<div class="kachel"><div class="klein">{html.escape(groesse_name(g))}</div>'
                     f'<div class="zahl" style="font-size:26px">{html.escape(groesse_text(g, r["wert"]))}</div>{verlauf_svg(punkte)}'
                     f'<div class="klein">{_alter_text(r["zeit"])}{html.escape(spanne)}</div></div>')
    return teile, reihen


def _reihen_tabelle(w, reihen):
    """Alle Messreihen mit Auswahl der Hauptreihe je Größe."""
    pflanzen = {p["id"]: p.get("name", "") for p in w.get("pflanzen") or []}
    zeilen, gruppen = "", {}
    for r in reihen:
        gruppen.setdefault(r["groesse"], []).append(r)
    for g, liste in sorted(gruppen.items()):
        haupt = hauptreihe(w["id"], g, reihen)
        for r in sorted(liste, key=lambda x: x["id"]):
            wahl = (f'<input type="radio" name="haupt_{g}" value="{r["id"]}"{" checked" if r is haupt else ""} '
                    f'aria-label="{html.escape(T("ws.hauptreihe"))}">' if len(liste) > 1 else "")
            zeilen += (f'<tr><td>{wahl}</td><td style="text-align:left">{html.escape(groesse_name(g))}</td>'
                       f'<td style="text-align:left">{html.escape(r["name"] or r["quelle"])}</td>'
                       f'<td style="text-align:left">{html.escape(pflanzen.get(r["pflanze"], "–") if r["pflanze"] else "–")}</td>'
                       f'<td>{html.escape(groesse_text(g, r["wert"]))}</td><td>{_alter_text(r["zeit"])}</td></tr>')
    tabelle_html = (f'<div style="overflow-x:auto"><table><tr><th></th><th>{T("ws.groesse")}</th><th>{T("ws.quelle")}</th><th>{T("ws.pflanze")}</th>'
                    f'<th>{T("ws.wert")}</th><th>{T("ws.alter")}</th></tr>{zeilen}</table></div>')
    if not darf("einstellungen") or not any(len(x) > 1 for x in gruppen.values()):
        return tabelle_html
    return (f'<form method="post" action="/w/{w["id"]}/haupt"><p class="klein">{T("ws.hauptreihe_text")}</p>{tabelle_html}'
            f'<p><button>{T("knopf.speichern")}</button></p></form>')


def _durchgang_karte(w):
    e, d = html.escape, w.get("durchgang")
    pflanzen = "".join(f'<li><b>{e(p.get("name") or "–")}</b> <span class="klein">{e(p.get("art") or "")}</span></li>' for p in durchgang_pflanzen(w))
    if d:
        tage = (date.today() - datetime.fromisoformat(w.get("grow_beginn") or d["start"]).date()).days + 1
        inhalt = (f'<p><b>{e(w.get("grow_name") or T("start.grow"))}</b> · {T("alle.tag", n=max(1, tage))}</p><ul>{pflanzen}</ul>')
        if darf("grow"):
            hinweis = T("ws.ende_kameras", n=len(durchgang_kameras(w["id"]))) if durchgang_kameras(w["id"]) else T("ws.ende_ohne")
            inhalt += (f'<details><summary>{T("ws.ende")}</summary><form method="post" action="/w/{w["id"]}/durchgang/ende" '
                       f'onsubmit="return confirm({e(json.dumps(T("ws.ende_frage")))})"><p class="klein">{hinweis}</p>'
                       f'<label>{T("ws.durchgang_name")}</label><input type="text" name="name" maxlength="80" value="{e(w.get("grow_name") or "")}">'
                       f'<p><button class="gefahr">📦 {T("ws.ende")}</button></p></form></details>')
    else:
        inhalt = f'<p>{T("ws.kein_durchgang")}</p>'
        if darf("grow"):
            if w["kameras"]:
                inhalt += f'<p class="klein">{T("ws.start_kamera")}</p>'
            inhalt += (f'<details{"" if w["kameras"] else " open"}><summary>{T("ws.start")}</summary>'
                       f'<form method="post" action="/w/{w["id"]}/durchgang/start"><label>{T("ws.durchgang_name")}</label>'
                       f'<input type="text" name="name" maxlength="80"><label>{T("ws.pflanzen")}</label>'
                       f'<textarea name="pflanzen" rows="4" maxlength="2000" required placeholder="{e(T("ws.pflanzen_beispiel"))}"></textarea>'
                       f'<div class="klein">{T("ws.pflanzen_hilfe", n=MAX_PFLANZEN)}</div><p><button>🌱 {T("ws.start")}</button></p></form></details>')
    archiv = "".join(f'<li>{e(a.get("name") or T("start.grow"))} <span class="klein">{e(a["start"][:10])} – {e(a["ende"][:10])}</span></li>'
                     for a in reversed((w.get("archiv") or [])[-10:]))
    return (f'<div class="karte"><h3 style="margin-top:0">🌱 {T("ws.durchgang")}</h3>{inhalt}'
            + (f'<details><summary>{T("ws.archiv")}</summary><ul>{archiv}</ul></details>' if archiv else "") + '</div>')


def _geraete_karte(w):
    e, zeilen = html.escape, ""
    verwalten = darf("kameras")
    for kid in w["kameras"]:
        kam = KAMERAS.get(kid)
        if kam:
            trennen = (f' <form method="post" action="/w/{w["id"]}/kamera" style="display:inline;margin:0"><input type="hidden" name="kamera" value="{e(kid)}">'
                       f'<input type="hidden" name="ziel" value="neu"><button class="zweit">{T("ws.trennen")}</button></form>'
                       if verwalten and len(w["kameras"]) > 1 else "")
            zeilen += f'<li><a href="{kam.basis}/">{kamera_symbol(kam)} {e(kamera_name(kam))}</a>{trennen}</li>'
    for g in workspace_geraete(w["id"]):
        name = f'{e(g.get("symbol") or "🔧")} {e(g.get("name") or g["id"])}'
        ziel = f'/m/{g.get("modul")}/'
        zeilen += (f'<li><a href="{e(ziel)}">{name}</a></li>' if darf_pfad("GET", ziel) else f'<li>{name}</li>')
    dazu = ""
    andere = [(k, kamera_name(k)) for k in KAMERAS.values() if k.id not in w["kameras"]] if verwalten else []
    if andere:
        dazu = (f'<details><summary>{T("ws.kamera_dazu")}</summary><form method="post" action="/w/{w["id"]}/kamera">'
                f'<input type="hidden" name="ziel" value="{w["id"]}"><label>{T("ws.kamera")}</label><select name="kamera">'
                + "".join(f'<option value="{e(k.id)}">{e(n)}</option>' for k, n in andere)
                + f'</select><p class="klein">{T("ws.kamera_dazu_text")}</p><p><button>{T("ws.kamera_dazu")}</button></p></form></details>')
    return (f'<div class="karte"><h3 style="margin-top:0">🔧 {T("ws.geraete")}</h3>'
            + (f'<ul>{zeilen}</ul>' if zeilen else f'<p class="klein">{T("ws.keine_geraete")}</p>') + dazu + '</div>')


def _zeitleiste_karte(w):
    symbole = {"warnung": "⚠", "tagebuch": "📓", "durchgang": "🌱"}
    zeilen = "".join(f'<tr><td class="klein" style="white-space:nowrap">{datetime.fromtimestamp(x["zeit"]):%d.%m. %H:%M}</td>'
                     f'<td style="text-align:left">{symbole.get(x["art"], "•")} {html.escape(x["text"])}</td></tr>' for x in zeitleiste(w["id"], 30))
    return (f'<div class="karte"><h3 style="margin-top:0">🕒 {T("ws.zeitleiste")}</h3>'
            + (f'<div style="overflow-x:auto;max-height:420px"><table>{zeilen}</table></div>' if zeilen else f'<p class="klein">{T("ws.zeitleiste_leer")}</p>')
            + '</div>')


def seite_workspace(wid, meldung="", fehler=False):
    w = lade_workspace(wid)
    e = html.escape
    kacheln, reihen = _messwert_kacheln(w)
    werte = (f'<div class="karte"><h3 style="margin-top:0">🌡 {T("ws.messwerte")}</h3>'
             + (f'<div style="display:grid;grid-template-columns:repeat(auto-fill,minmax(180px,1fr));gap:12px">{"".join(kacheln)}</div>'
                f'<details style="margin-top:10px"><summary>{T("ws.alle_reihen", n=len(reihen))}</summary>{_reihen_tabelle(w, reihen)}</details>'
                if reihen else f'<p class="klein">{T("ws.keine_werte")}</p>') + '</div>')
    kameras = ""
    for kid in w["kameras"]:
        kam = KAMERAS.get(kid)
        if kam and kamera_modus(kam) != "frei":
            k = kamera_kurz(kam)
            bild = (f'<img class="foto" loading="lazy" src="{kam.basis}/foto?f={urllib.parse.quote(k["letzte"]["datei"])}">' if k["letzte"] else "")
            kameras += (f'<a href="{kam.basis}/" style="text-decoration:none;color:inherit"><div class="karte kamkarte"><div class="oben">📷 {e(kamera_name(kam))}</div>'
                        f'{bild}<div style="margin-top:10px">{k["chips"]}</div></div></a>')
        elif kam:
            kameras += frei_karte_html(kam)
    kopf_text = " · ".join(x for x in (T("ws.art_" + w["art"]) if w.get("art") else "", T("ws.standort_" + w.get("standort", "innen")),
                                       T("alle.licht", plan=licht_text(workspace_einstellungen(w)))) if x)
    verwalten = ""
    if darf("kameras"):
        leer = not w["kameras"] and not workspace_geraete(wid) and not w.get("durchgang")
        verwalten = (f'<div class="karte"><details><summary>✏ {T("ws.bearbeiten")}</summary><form method="post" action="/w/{wid}/speichern">{_ws_felder(w)}'
                     f'<p><button>{T("knopf.speichern")}</button></p></form>'
                     + (f'<form method="post" action="/w/{wid}/loeschen" onsubmit="return confirm({e(json.dumps(T("ws.loeschen_frage")))})">'
                        f'<button class="gefahr">🗑 {T("ws.loeschen")}</button></form>' if leer else f'<p class="klein">{T("ws.nicht_leer")}</p>')
                     + '</details></div>')
    return seite(w["name"], f'<h2>{workspace_symbol(w)} {e(w["name"])}</h2><p class="klein">{e(kopf_text)}</p>{meldung_html(meldung, fehler)}'
                 + "".join(uebersicht_teile("workspace", wid).values()) + werte
                 + (f'<div style="display:grid;grid-template-columns:repeat(auto-fill,minmax(min(100%,340px),1fr));gap:20px">{kameras}</div>' if kameras else "")
                 + _durchgang_karte(w) + _geraete_karte(w) + _zeitleiste_karte(w) + verwalten, nachladen=True, aktiv=f"w:{wid}")


def workspace_karte(w):
    """Karte eines Workspace für die Startseite und /workspaces."""
    werte = []
    reihen = messreihen(w["id"])
    for g in dict.fromkeys(r["groesse"] for r in reversed(reihen)):
        if g != "boden_roh":
            werte.append(f'<b>{html.escape(groesse_text(g, hauptreihe(w["id"], g, reihen)["wert"]))}</b> <span class="klein">{html.escape(groesse_name(g))}</span>')
    d = w.get("durchgang")
    unter = html.escape(w.get("grow_name") or T("alle.grow_laeuft")) if d else T("alle.kein_grow_kurz")
    n = len([k for k in w["kameras"] if k in KAMERAS]) + len(workspace_geraete(w["id"]))
    return (f'<a href="/w/{w["id"]}/" style="text-decoration:none;color:inherit"><div class="karte kamkarte"><div class="oben">{workspace_symbol(w)} '
            f'{html.escape(w["name"])}</div><p>{unter} <span class="klein">· {T("ws.geraete_anzahl", n=n)}</span></p><p>{" · ".join(werte[:4])}</p></div></a>')


def workspaces_frage_karte():
    """Nach dem Datenumzug: einmal fragen, welche Kameras im selben Zelt/Beet hängen."""
    if not darf("kameras") or not lade_gesamt().get("workspaces_frage"):
        return ""
    kams = [k for k in KAMERAS.values() if not mit_kamera(k, lade_config).get("zusatz_zu")]
    if len(kams) < 2:
        return ""
    gruppen = lambda i: "".join(f'<option value="{n}"{" selected" if n == i else ""}>{n + 1}</option>' for n in range(len(kams)))
    zeilen = "".join(f'<tr><td style="text-align:left">📷 {html.escape(kamera_name(k))}</td>'
                     f'<td><select name="g_{html.escape(k.id)}" aria-label="{html.escape(T("ws.frage_gruppe"))}">{gruppen(i)}</select></td></tr>' for i, k in enumerate(kams))
    return (f'<div class="karte" style="border:2px solid var(--akzent)" id="ws-frage"><h3 style="margin-top:0">⛺ {T("ws.frage_titel")}</h3>'
            f'<p>{T("ws.frage_text")}</p><form method="post" action="/workspaces/gruppieren"><table><tr><th style="text-align:left">{T("ws.kamera")}</th>'
            f'<th>{T("ws.frage_gruppe")}</th></tr>{zeilen}</table><p class="klein">{T("ws.frage_hinweis")}</p>'
            f'<p><button>{T("ws.frage_knopf")}</button></p></form></div>')


def seite_workspaces(meldung="", fehler=False):
    neu = ""
    if darf("kameras"):
        neu = (f'<div class="karte" id="neu"><h3 style="margin-top:0">➕ {T("ws.neu")}</h3><p class="klein">{T("ws.neu_text")}</p>'
               f'<form method="post" action="/workspaces/neu">{_ws_felder()}<p><button>➕ {T("ws.neu")}</button></p></form></div>')
    karten = "".join(workspace_karte(w) for w in lade_workspaces())
    return seite(T("ws.titel"), f'<div class="karte"><h2 style="margin-top:0">⛺ {T("ws.titel")}</h2>{meldung_html(meldung, fehler)}<p>{T("ws.intro")}</p></div>'
                 + workspaces_frage_karte() + f'<div style="display:grid;grid-template-columns:repeat(auto-fill,minmax(min(100%,300px),1fr));gap:20px">{karten}</div>'
                 + neu, aktiv="workspaces")


# ------------------------------------------------------------------ Formulare
def _ws_neu(a):
    try:
        return Umleitung(f'/w/{workspace_anlegen(a.wert("name"), a.wert("art"), a.wert("standort"))}/')
    except ValueError as ex:
        return seite_workspaces(str(ex), True)


def _ws_gruppieren(a):
    gruppen = {k.id: a.wert("g_" + k.id) for k in KAMERAS.values() if a.wert("g_" + k.id)}
    workspaces_gruppieren(gruppen)
    return Umleitung("/workspaces")


def _ws_post(fn):
    """Formular auf einer Workspace-Seite: Fehler → Seite mit Meldung, sonst zurück zur Übersicht (oder fn-Ziel)."""
    def lauf(a):
        try:
            ziel = fn(a)
        except ValueError as ex:
            return seite_workspace(a.workspace, str(ex), True)
        return Umleitung(ziel or f"/w/{a.workspace}/")
    return lauf


def _ws_kamera(a):
    if a.wert("kamera") not in KAMERAS or a.wert("ziel") not in ("neu", a.workspace):
        raise ValueError(T("usb.ziel_fehlt"))
    if a.wert("ziel") == "neu" and workspace_von_kamera(a.wert("kamera")) != a.workspace:
        raise ValueError(T("usb.ziel_fehlt"))
    return f'/w/{kamera_in_workspace(a.wert("kamera"), a.wert("ziel"))}/'


def _ws_start(a):
    pflanzen = []
    for zeile_text in a.wert("pflanzen").splitlines():
        name, _, art = zeile_text.partition(",")
        if name.strip():
            pflanzen.append({"name": name.strip(), "art": art.strip()})
    durchgang_starten(a.workspace, a.wert("name"), pflanzen)


def _ws_haupt(a):
    reihen = {str(r["id"]): r for r in messreihen(a.workspace)}
    wahl = {k[6:]: reihen[v]["id"] for k, v in a.form.items()
            if k.startswith("haupt_") and v in reihen and reihen[v]["groesse"] == k[6:]}
    workspace_aendern(a.workspace, lambda w, roh: w.update(haupt={**(w.get("haupt") or {}), **wahl}))


def _ws_loeschen(a):
    workspace_loeschen(a.workspace)
    return "/workspaces"


def _nav_workspaces(m):
    liste = lade_workspaces()
    if not liste:
        return ""
    eintraege = _a("/workspaces", "📋 " + T("ws.alle"), m["aktiv"] == "workspaces") + "".join(
        _a(f'/w/{w["id"]}/', f'{workspace_symbol(w)} {html.escape(w["name"])}', m["aktiv"] == f'w:{w["id"]}') for w in liste)
    return _unter(_a("/workspaces", "⛺ " + T("ws.titel"), m["aktiv"] == "workspaces"), eintraege)


menue_anmelden("uebersicht", _nav_workspaces, 90)
route("GET", "/workspaces", lambda a: seite_workspaces(), ALLE)
route("POST", "/workspaces/neu", _ws_neu, "kameras")
route("POST", "/workspaces/gruppieren", _ws_gruppieren, "kameras")
route("GET", "/", lambda a: seite_workspace(a.workspace), ALLE, ebene="workspace")
route("POST", "/speichern", _ws_post(lambda a: workspace_speichern(a.workspace, a.wert("name"), a.wert("art"), a.wert("standort"))), "kameras", ebene="workspace")
route("POST", "/loeschen", _ws_post(_ws_loeschen), "kameras", ebene="workspace")
route("POST", "/kamera", _ws_post(_ws_kamera), "kameras", ebene="workspace")
route("POST", "/durchgang/start", _ws_post(_ws_start), "grow", ebene="workspace")
route("POST", "/durchgang/ende", _ws_post(lambda a: durchgang_abschliessen(a.workspace, a.wert("name")) and None), "grow", ebene="workspace")
route("POST", "/haupt", _ws_post(_ws_haupt), "einstellungen", ebene="workspace")
