# Baustein von FloraSpec: Workspaces – Datenmodell (Zelt, Beet, Gewächshaus …) und Brücke zu den Kamera-Einträgen.
# Kein eigenständiges Modul: floraspec.py lädt alle Bausteine der Reihe nach in einen gemeinsamen
# Namensraum (wie früher die eine große Datei). Reihenfolge und Übersicht: bausteine/README.md
#
# Modularer Umbau, Schritt 6. In config.json stehen Ort, Licht, Profil/Phase, Durchgang und Pflanzen beim Workspace;
# ein Kamera-Eintrag verweist nur noch darauf ("workspace", "pflanzen_ids") und behält, was zum Gerät gehört.
#
# Brücke für die alten Bausteine: lade_gesamt() blendet die Workspace-Werte in jeden Kamera-Eintrag ein
# (workspaces_einblenden), speichere_gesamt() legt sie zurück (workspaces_zuruecklegen). Übernommen wird nur, was sich
# gegenüber der Datei geändert hat – so überschreibt eine Kamera nie, was eine andere oder die Workspace-Seite geändert
# hat. Alte config.json ohne Workspaces: Beim ersten Speichern bekommt jede Kamera ihren eigenen (= der Datenumzug).

WS_FELDER = ("standort", "licht_art", "lampe", "koordinaten", "ort", "licht_an", "licht_stunden", "licht_aus",
             "profil", "phase", "grow_name", "grow_beginn")
WS_PFLANZE_FELDER = ("profil", "phase")     # dürfen je Pflanze vom Workspace abweichen (Mischkultur)
WS_ARTEN = ("zelt", "raum", "gewaechshaus", "beet", "balkon", "sonstiges")
WS_MAX = 64
WS_NAME_MAX = 60
WS_ID = re.compile(r"ws-[1-9]\d{0,5}")
DATENVERSION = 2                            # 2 = Workspaces


def _ws_neue_id(roh):
    """Nie vergebene Nummer – Messwerte und Ereignisse eines gelöschten Workspace dürfen nie beim nächsten auftauchen."""
    n = max([int(roh.get("workspace_nr") or 0)] + [int(w["id"][3:]) for w in roh.get("workspaces") or []]) + 1
    roh["workspace_nr"] = n
    return f"ws-{n}"


def _neue_pflanzen_id():
    return "p-" + secrets.token_hex(4)


def _ws_index(roh):
    return {w["id"]: w for w in roh.get("workspaces") or [] if isinstance(w, dict) and WS_ID.fullmatch(str(w.get("id", "")))}


def workspaces_einblenden(roh):
    """Nach dem Lesen: Workspace-Werte in die Kamera-Einträge schreiben (verändert roh)."""
    ws_alle = _ws_index(roh)
    for e in roh.get("kameras", []):
        w = ws_alle.get(e.get("workspace"))
        if not w:
            continue
        for f in WS_FELDER:
            if f in w:
                e[f] = copy.deepcopy(w[f])
        ids = e.get("pflanzen_ids")
        if ids:
            je_id = {p.get("id"): p for p in w.get("pflanzen") or []}
            e["pflanzen"] = [copy.deepcopy(je_id[i]) for i in ids if i in je_id]
            for f in WS_PFLANZE_FELDER:     # alle Pflanzen dieser Kamera weichen gleich ab → gilt für die Kamera
                werte = {p.get(f) for p in e["pflanzen"]}
                if len(werte) == 1 and None not in werte:
                    e[f] = next(iter(werte))
    return roh


def _durchgang_neu(e, alt):
    """Beginnt an dieser Kamera gerade ein neuer Durchgang (dann neue Pflanzen, auch bei gleichen Namen)?"""
    return bool(not (alt.get("grow_laeuft") or alt.get("einrichtung")) and (e.get("grow_laeuft") or e.get("einrichtung")))


def workspaces_zuruecklegen(roh, alt):
    """Vor dem Schreiben: Werte aus den Kamera-Einträgen in die Workspaces legen (verändert roh).
    alt = Stand der Datei (eingeblendet), zum Erkennen von Änderungen."""
    kameras = roh.get("kameras", [])
    if not kameras and "workspaces" not in roh:
        return roh
    roh["workspaces"] = [w for w in roh.get("workspaces") or [] if isinstance(w, dict)]
    ws_alle = _ws_index(roh)
    alt_kam = {e["id"]: e for e in (alt or {}).get("kameras", [])}
    alt_ws = _ws_index(alt or {})
    # 1. Jede Kamera gehört zu einem Workspace (Zusatzkamera: zu dem ihres Durchgangs). Hauptkameras zuerst.
    je_id = {e["id"]: e for e in kameras}
    neu_dabei = set()
    for e in sorted(kameras, key=lambda x: bool(x.get("zusatz_zu"))):
        a = alt_kam.get(e["id"], {})
        haupt = je_id.get(e.get("zusatz_zu") or "")
        if haupt and haupt is not e and haupt.get("workspace") in ws_alle and (
                e.get("workspace") not in ws_alle or e.get("zusatz_zu") != a.get("zusatz_zu")):
            if e.get("workspace") != haupt["workspace"]:
                e["workspace"] = haupt["workspace"]
                e["pflanzen_ids"] = []
                neu_dabei.add(e["id"])
        if e.get("workspace") in ws_alle:
            continue
        w = {"id": _ws_neue_id(roh), "name": str(e.get("name") or "")[:WS_NAME_MAX], "art": "", "auto": True, "pflanzen": []}
        w.update({f: copy.deepcopy(e[f]) for f in WS_FELDER if f in e})
        roh["workspaces"].append(w)
        ws_alle[w["id"]] = w
        e["workspace"] = w["id"]
        e.pop("pflanzen_ids", None)
    # 2. Geänderte Werte übernehmen
    for e in kameras:
        w, a = ws_alle[e["workspace"]], alt_kam.get(e["id"], {})
        umgezogen = e["id"] in neu_dabei or (a.get("workspace") and a["workspace"] != e["workspace"])
        if w.get("auto") and a and e.get("name") != a.get("name"):
            w["name"] = str(e.get("name") or "")[:WS_NAME_MAX]
        bekannt = {p["id"] for p in w.setdefault("pflanzen", [])}
        _pflanzen_zuruecklegen(e, a, w, umgezogen)
        frische = set(e.get("pflanzen_ids") or []) - bekannt if a else set()
        for f in WS_FELDER:
            if f in e and a and not umgezogen and (f not in a or a[f] != e[f]):
                eigene = set(e.get("pflanzen_ids") or [])
                fremde = [p for p in w["pflanzen"] if p["id"] not in eigene]
                if f in WS_PFLANZE_FELDER and fremde and eigene:
                    for p in w["pflanzen"]:             # andere Pflanzen im Workspace behalten ihr Profil/ihre Phase
                        if p["id"] in eigene:
                            p[f] = e[f]
                else:
                    w[f] = copy.deepcopy(e[f])
                    for p in w["pflanzen"]:
                        if f in WS_PFLANZE_FELDER and p["id"] in eigene:
                            p.pop(f, None)
            neue = [p for p in w["pflanzen"] if p["id"] in frische] if f in WS_PFLANZE_FELDER and f in e else []
            for p in neue:                              # neue Pflanzen bekommen, was für ihre Kamera gilt
                if f not in p and e[f] != w.get(f):
                    p[f] = e[f]
        for f in WS_FELDER + (("pflanzen",) if e.get("pflanzen_ids") or e.get("modus") != "frei" else ()):
            e.pop(f, None)                              # Freecam: merkt sich ihre Pflanzenliste selbst (fürs Zurückschalten)
    # 3. Durchgänge: höchstens einer je Workspace; er läuft, solange eine Kamera misst oder er von Hand gestartet ist
    laeuft = {}
    for e in kameras:
        if e.get("grow_laeuft") and e.get("modus", "pflanzen") != "frei":
            laeuft.setdefault(e["workspace"], []).append(e)
    for w in list(roh["workspaces"]):
        if w["id"] not in ws_alle:
            continue
        kams, d = laeuft.get(w["id"], []), w.get("durchgang")
        if kams and not d:
            start = min((e.get("grow_start") for e in kams if e.get("grow_start")), default=_jetzt_text())
            alter = next((x for x in w.get("archiv") or [] if x.get("start") == start), None)
            if alter:                                   # „Fortsetzen“: denselben Durchgang wieder öffnen
                w["archiv"].remove(alter)
            w["durchgang"] = {"id": alter["id"] if alter else "d-" + secrets.token_hex(4), "start": start}
        elif kams and d:
            start = min([e["grow_start"] for e in kams if e.get("grow_start")] + [d["start"]])
            d["start"] = start
        elif d and not d.get("eigen") and any(e.get("grow_laeuft") and e["workspace"] != w["id"] and alt_kam.get(
                e["id"], {}).get("workspace") == w["id"] for e in kameras):
            w.pop("durchgang")                          # läuft im neuen Workspace der Kamera weiter
        elif d and not d.get("eigen"):
            vorher = alt_ws.get(w["id"], w)
            _durchgang_ins_archiv(w, vorher.get("grow_name") or w.get("grow_name") or "", vorher.get("pflanzen") or [])
        ids = [i for e in kams for i in e.get("pflanzen_ids") or []]
        d = w.get("durchgang")
        if d:                                           # wer an diesem Durchgang beteiligt ist (auch nach dem Umhängen)
            d["pflanzen_ids"] = list(dict.fromkeys((d.get("pflanzen_ids") or []) + ids))
        behalten = set((d or {}).get("pflanzen_ids") or []) | {i for e in kameras if e["workspace"] == w["id"] for i in e.get("pflanzen_ids") or []}
        w["pflanzen"] = [p for p in w.get("pflanzen") or [] if p["id"] in behalten]
    # 4. Automatisch angelegte Workspaces ohne Geräte verschwinden mit ihrer letzten Kamera
    belegt = {e["workspace"] for e in kameras} | {g.get("workspace") for g in roh.get("geraete") or []}
    for w in roh["workspaces"]:
        if w.get("id") not in belegt and w.get("auto") and w.get("archiv"):     # sein Archiv zieht mit der Kamera um
            ziel = _ws_nachfolger(w["id"], alt_kam.values(), kameras)
            if ziel:
                z = ws_alle[ziel]
                z["archiv"] = sorted((z.get("archiv") or []) + w["archiv"], key=lambda x: x.get("ende") or "")[-200:]
    roh["workspaces"] = [w for w in roh["workspaces"] if w.get("id") in belegt or not w.get("auto")]
    if not (alt or {}).get("kameras") and "pflanzen" not in (alt or {}):
        roh["datenversion"] = DATENVERSION              # neu eingerichtet: nichts umzuziehen (sonst: workspaces_umziehen)
    return roh


def _ws_nachfolger(wid, vorher, nachher):
    """Workspace, in den die letzte Kamera aus wid gezogen ist (None = keine, z. B. Kamera gelöscht)."""
    war = {e["id"] for e in vorher if e.get("workspace") == wid}
    return next((e["workspace"] for e in nachher if e["id"] in war and e.get("workspace") not in (None, wid)), None)


def workspaces_nach_speichern(alt, roh):
    """Nach dem Schreiben der config.json: Messwerte und Zeitleiste folgen den Kameras. Nie ein Fehler nach außen."""
    vorher = {e["id"]: e for e in alt.get("kameras", [])}
    je_ziel = {}
    for e in roh.get("kameras", []):
        if vorher.get(e["id"], {}).get("workspace") not in (None, e.get("workspace")):
            je_ziel.setdefault(e["workspace"], []).append(e["id"])
    for ziel, kids in je_ziel.items():
        messwerte_umhaengen(kids, ziel)
    for wid in set(_ws_index(alt)) - set(_ws_index(roh)):
        ziel = _ws_nachfolger(wid, vorher.values(), roh.get("kameras", []))
        if ziel:
            ereignisse_umhaengen(wid, ziel)
        else:
            messwerte_workspace_loeschen(wid)


def durchgang_pflanzen(w):
    """Pflanzen des laufenden Durchgangs – ohne die von Kameras, die nur noch im Workspace hängen."""
    ids = (w.get("durchgang") or {}).get("pflanzen_ids")
    return [p for p in w.get("pflanzen") or [] if ids is None or p["id"] in ids]


def _pflanzen_zuruecklegen(e, a, w, umgezogen):
    """Pflanzenliste der Kamera (ohne feste ids aus Formularen) in den Workspace übernehmen; setzt e["pflanzen_ids"]."""
    w.setdefault("pflanzen", [])
    if "pflanzen" not in e or e.get("modus") == "frei" and not e.get("pflanzen_ids"):
        e.setdefault("pflanzen_ids", [])
        return
    neu, alte_ids = [p for p in e["pflanzen"] if isinstance(p, dict)], list(e.get("pflanzen_ids") or [])
    frisch = _durchgang_neu(e, a)
    if a and not frisch and not umgezogen and alte_ids and neu == a.get("pflanzen"):
        return
    vorhanden = {p["id"]: p for p in w["pflanzen"]}
    ids = []
    for i, p in enumerate(neu):
        p = copy.deepcopy(p)
        pid = p.pop("id", None) or (alte_ids[i] if i < len(alte_ids) and not frisch else None)
        if not pid or pid in ids:
            pid = _neue_pflanzen_id()
        bisher = vorhanden.get(pid, {})
        for f in WS_PFLANZE_FELDER:         # Formulare kennen die Abweichung je Pflanze nicht: behalten
            if f in bisher and f not in p:
                p[f] = bisher[f]
        vorhanden[pid] = {"id": pid, **p}
        ids.append(pid)
    reihe = [p["id"] for p in w["pflanzen"] if p["id"] not in alte_ids or p["id"] in ids]
    reihe += [i for i in ids if i not in reihe]
    w["pflanzen"] = [vorhanden[i] for i in reihe]
    e["pflanzen_ids"] = ids


def _jetzt_text():
    return datetime.now().replace(microsecond=0).isoformat()


def _durchgang_ins_archiv(w, name, pflanzen):
    d = w.pop("durchgang", None)
    if d:
        w.setdefault("archiv", []).append({"id": d["id"], "name": name, "start": d["start"], "ende": _jetzt_text(),
                                           "pflanzen": [dict(p) for p in pflanzen
                                                        if "pflanzen_ids" not in d or p["id"] in d["pflanzen_ids"]]})
        w["grow_name"] = w["grow_beginn"] = w["phase"] = ""
        for p in w.get("pflanzen") or []:
            p.pop("phase", None)
        w["archiv"] = w["archiv"][-200:]


# ------------------------------------------------------------------ Zugriff
def workspace_erlaubt(wid, k=None):
    """Darf das Konto (der laufenden Anfrage) diesen Workspace sehen? Ohne Anfrage (Hintergrund): ja."""
    k = _konto.get() if k is None else k
    grenze = rolle_grenze(k)
    return grenze is None or wid in grenze


def lade_workspaces():
    """Alle Workspaces, die das Konto sehen darf – Einträge aus config.json plus "kameras" (ids)."""
    roh = lade_gesamt()
    return _workspaces_aus(roh)


def _workspaces_aus(roh):
    erg = []
    k = _konto.get()
    grenze = rolle_grenze(k, rollen_roh(roh))
    for w in _ws_index(roh).values():
        if grenze is not None and w["id"] not in grenze:
            continue
        w = copy.deepcopy(w)
        w["kameras"] = [e["id"] for e in roh.get("kameras", []) if e.get("workspace") == w["id"]]
        erg.append(w)
    return erg


def lade_workspace(wid):
    return next((w for w in lade_workspaces() if w["id"] == wid), None)


def workspace_von_kamera(kid):
    return next((e.get("workspace") for e in lade_gesamt().get("kameras", []) if e["id"] == kid), None)


def workspace_einstellungen(w):
    """Workspace-Werte mit Standardwerten (wie lade_config, nur ohne Kamera) – z. B. für licht_plan(), im_dunkeln()."""
    cfg = {k: copy.deepcopy(STANDARD[k]) for k in WS_FELDER}
    cfg.update({k: w[k] for k in WS_FELDER if k in w})
    cfg["pflanzen"] = copy.deepcopy(w.get("pflanzen") or [])
    return cfg


def workspace_aendern(wid, aendern):
    """aendern(workspace, roh) bearbeitet den Eintrag in config.json (unter config_sperre)."""
    with config_sperre:
        roh = lade_gesamt()
        w = _ws_index(roh).get(wid)
        if not w:
            raise ValueError(T("ws.unbekannt"))
        erg = aendern(w, roh)
        speichere_gesamt(roh)
    return erg


def _ws_name_pruefen(name, roh, ausser=None):
    name = " ".join(str(name or "").split())
    if not name or len(name) > WS_NAME_MAX or any(unicodedata.category(c) in ("Cc", "Cf") for c in name):
        raise ValueError(T("ws.name_fehlt", n=WS_NAME_MAX))
    if any(w["id"] != ausser and str(w.get("name", "")).casefold() == name.casefold() for w in _ws_index(roh).values()):
        raise ValueError(T("ws.name_vergeben"))
    return name


def workspace_anlegen(name, art="", standort="innen"):
    with config_sperre:
        roh = lade_gesamt()
        if len(roh.get("workspaces") or []) >= WS_MAX:
            raise ValueError(T("ws.zu_viele", n=WS_MAX))
        w = {"id": _ws_neue_id(roh), "name": _ws_name_pruefen(name, roh), "art": art if art in WS_ARTEN else "",
             "standort": standort if standort in STANDORTE else "innen", "pflanzen": []}
        roh.setdefault("workspaces", []).append(w)
        speichere_gesamt(roh)
    melde(f"Workspace „{w['name']}“ angelegt ({w['id']})")
    return w["id"]


def workspace_speichern(wid, name, art, standort):
    def aendern(w, roh):
        w.update(name=_ws_name_pruefen(name, roh, wid), art=art if art in WS_ARTEN else "",
                 standort=standort if standort in STANDORTE else w.get("standort", "innen"))
        w.pop("auto", None)                 # von Hand benannt: folgt nicht mehr dem Kameranamen
    workspace_aendern(wid, aendern)


def workspace_loeschen(wid):
    """Nur leere Workspaces (ohne Kamera, Gerät und laufenden Durchgang). Messwerte und Ereignisse gehen mit."""
    def aendern(w, roh):
        if any(e.get("workspace") == wid for e in roh["kameras"]) or any(g.get("workspace") == wid for g in roh.get("geraete") or []):
            raise ValueError(T("ws.nicht_leer"))
        if w.get("durchgang"):
            raise ValueError(T("ws.durchgang_laeuft"))
        roh["workspaces"] = [x for x in roh["workspaces"] if x.get("id") != wid]
        for r in roh.get("rollen") or []:
            if isinstance(r, dict) and isinstance(r.get("workspaces"), list):
                r["workspaces"] = [x for x in r["workspaces"] if x != wid]
        return w["name"]
    name = workspace_aendern(wid, aendern)
    melde(f"Workspace „{name}“ gelöscht ({wid})")


def kamera_in_workspace(kid, ziel):
    """Kamera samt ihren Pflanzen in einen anderen Workspace legen; ziel="neu": eigener Workspace mit denselben Werten.
    Ort, Licht und Name des Durchgangs gelten danach wie im Ziel; abweichende Profile/Phasen bleiben bei den Pflanzen."""
    with config_sperre:
        roh = lade_gesamt()
        ws_alle = _ws_index(roh)
        e = next((x for x in roh["kameras"] if x["id"] == kid), None)
        if not e:
            raise ValueError(T("usb.ziel_fehlt"))
        quelle = ws_alle.get(e.get("workspace"))
        if ziel == "neu":
            if len(roh.get("workspaces") or []) >= WS_MAX:
                raise ValueError(T("ws.zu_viele", n=WS_MAX))
            neu = {"id": _ws_neue_id(roh), "name": str(e.get("name") or "")[:WS_NAME_MAX], "art": (quelle or {}).get("art", ""),
                   "auto": True, "pflanzen": []}
            neu.update({f: copy.deepcopy(e[f]) for f in WS_FELDER if f in e})
            roh.setdefault("workspaces", []).append(neu)
            ws_alle[neu["id"]] = neu
            ziel = neu["id"]
        z = ws_alle.get(ziel)
        if not z:
            raise ValueError(T("ws.unbekannt"))
        if quelle is z:
            return ziel
        gruppe = [e] + [x for x in roh["kameras"] if x.get("zusatz_zu") == kid and x is not e]     # Zusatzkameras kommen mit
        eigene = set(e.get("pflanzen_ids") or [])
        umzug = [p for p in (quelle or {}).get("pflanzen", []) if p["id"] in eigene]
        if quelle:
            quelle["pflanzen"] = [p for p in quelle["pflanzen"] if p["id"] not in eigene]
        for p in umzug:
            for f in WS_PFLANZE_FELDER:
                wert = p.get(f, e.get(f, ""))
                if wert != z.get(f, ""):
                    p[f] = wert
                else:
                    p.pop(f, None)
        z.setdefault("pflanzen", []).extend(umzug)
        if not z.get("durchgang") and e.get("grow_laeuft"):      # Ziel ohne laufenden Durchgang: Name kommt mit
            for f in ("grow_name", "grow_beginn"):
                z[f] = e.get(f, "")
        for x in gruppe:
            x["workspace"] = ziel
        speichere_gesamt(roh)
    melde(f"Kamera {kid} gehört jetzt zu Workspace „{z['name']}“ ({ziel})")
    return ziel


def workspaces_gruppieren(gruppen):
    """Antwort auf „Welche Kameras gehören zusammen?“: {kamera-id: gruppe}. Gleiche Gruppe → ein Workspace."""
    je = {}
    for kid, g in gruppen.items():
        je.setdefault(g, []).append(kid)
    for kids in je.values():
        ziel = workspace_von_kamera(kids[0])
        for kid in kids[1:]:
            if workspace_von_kamera(kid) != ziel:
                kamera_in_workspace(kid, ziel)
    workspaces_frage_erledigt()


def workspaces_frage_erledigt():
    with config_sperre:
        roh = lade_gesamt()
        if roh.pop("workspaces_frage", None):
            speichere_gesamt(roh)


# ------------------------------------------------------------------ Geräte von Modulen (Kameras stehen in "kameras")
GERAETE_MAX = 200


def lade_geraete(modul=None):
    """Geräte, die Module eingetragen haben: {id, typ, modul, name, symbol, workspace, einstellungen}"""
    return [copy.deepcopy(g) for g in lade_gesamt().get("geraete") or [] if isinstance(g, dict) and (modul is None or g.get("modul") == modul)
            and (workspace_erlaubt(g["workspace"]) if g.get("workspace") else kamera_grenze() is None)]


def workspace_geraete(wid):
    """Geräte an diesem Workspace – nur von Modulen, die gerade laufen."""
    return [g for g in lade_geraete() if g.get("workspace") == wid and MODULE.get(g.get("modul"), {}).get("status") == "an"]


def geraet_speichern(modul, typ, gid=None, **werte):
    """Gerät eines Moduls anlegen (gid=None) oder ändern. werte: name, symbol, workspace (id oder ""), einstellungen (dict)."""
    erlaubt = {"name", "symbol", "workspace", "einstellungen"}
    if set(werte) - erlaubt:
        raise ValueError(f"unbekannte Felder: {', '.join(sorted(set(werte) - erlaubt))}")
    with config_sperre:
        roh = lade_gesamt()
        liste = roh.setdefault("geraete", [])
        if werte.get("workspace") and werte["workspace"] not in _ws_index(roh):
            raise ValueError(T("ws.unbekannt"))
        g = next((x for x in liste if x.get("id") == gid and x.get("modul") == modul), None)
        if gid and not g:
            raise ValueError(T("usb.ziel_fehlt"))
        if not g:
            if len(liste) >= GERAETE_MAX:
                raise ValueError(T("ws.zu_viele_geraete", n=GERAETE_MAX))
            g = {"id": "g-" + secrets.token_hex(4), "typ": typ, "modul": modul, "name": "", "workspace": "", "einstellungen": {}}
            liste.append(g)
        for k, v in werte.items():
            g[k] = copy.deepcopy(v) if k == "einstellungen" else str(v or "").encode("utf-8", "ignore").decode()[:WS_NAME_MAX]
        speichere_gesamt(roh)
    return copy.deepcopy(g)


def geraet_loeschen(modul, gid):
    with config_sperre:
        roh = lade_gesamt()
        roh["geraete"] = [g for g in roh.get("geraete") or [] if not (g.get("id") == gid and g.get("modul") == modul)]
        speichere_gesamt(roh)


# ------------------------------------------------------------------ Durchgang eines Workspace
def durchgang_kameras(wid, ausser=None):
    """Kameras dieses Workspace mit laufendem Durchgang."""
    return [e["id"] for e in lade_gesamt().get("kameras", []) if e.get("workspace") == wid and e["id"] != ausser
            and e.get("grow_laeuft") and e.get("modus", "pflanzen") != "frei"]


def durchgang_starten(wid, name, pflanzen):
    """Durchgang ohne Kamera (z. B. nur Sensoren). pflanzen: [{name, art}]"""
    def aendern(w, roh):
        if w.get("durchgang"):
            raise ValueError(T("fehler.grow_laeuft"))
        if not 1 <= len(pflanzen) <= MAX_PFLANZEN:
            raise ValueError(T("ws.pflanzen_fehlen", n=MAX_PFLANZEN))
        belegt = {i for e in roh["kameras"] if e.get("workspace") == wid for i in e.get("pflanzen_ids") or []}
        w["pflanzen"] = [p for p in w.get("pflanzen") or [] if p["id"] in belegt]
        neue = [{"id": _neue_pflanzen_id(), "name": str(p.get("name") or "")[:40], "art": str(p.get("art") or "")[:60]} for p in pflanzen]
        w["pflanzen"] += neue
        w["durchgang"] = {"id": "d-" + secrets.token_hex(4), "start": _jetzt_text(), "eigen": True, "pflanzen_ids": [p["id"] for p in neue]}
        w["grow_name"], w["grow_beginn"] = str(name or "")[:80], ""
        for e in roh["kameras"]:            # eingeblendete Werte angleichen, sonst gälten sie als Änderung der Kamera
            if e.get("workspace") == wid:
                e.update(grow_name=w["grow_name"], grow_beginn="")
        return w["name"]
    ws_name = workspace_aendern(wid, aendern)
    melde(f"Durchgang in Workspace „{ws_name}“ gestartet ({len(pflanzen)} Pflanze(n))")
    ereignis_eintragen(wid, "durchgang", T("ws.ereignis_start", name=name or T("start.grow")))
    ausloesen("durchgang.gestartet", workspace=wid, kamera=None)


def durchgang_abschliessen(wid, name="", datumsformat=None):
    """Durchgang des Workspace beenden: alle Kameras sichern ihren Teil (grow_abschliessen), danach ist er im Archiv."""
    w = lade_workspace(wid)
    if not w:
        raise ValueError(T("ws.unbekannt"))
    if not w.get("durchgang"):
        raise ValueError(T("fehler.kein_grow"))
    name, did = (name or "").strip()[:80] or w.get("grow_name") or "", w["durchgang"]["id"]
    fertig = []
    for kid in durchgang_kameras(wid):
        kam = KAMERAS.get(kid)
        if kam:
            fertig.append(mit_kamera(kam, grow_abschliessen, name, datumsformat))

    def aendern(w, roh):
        if w.get("durchgang") and not any(e.get("workspace") == wid and e.get("grow_laeuft") for e in roh["kameras"]):
            _durchgang_ins_archiv(w, name, w.get("pflanzen") or [])
            for e in roh["kameras"]:
                if e.get("workspace") == wid:
                    e.update(grow_name="", grow_beginn="", phase="")
        archiv = next((a for a in w.get("archiv") or [] if a["id"] == did), None)
        if archiv:
            archiv["name"] = name
        return bool(archiv)
    if workspace_aendern(wid, aendern):
        if not fertig:                          # mit Kamera meldet grow_abschliessen das Ereignis
            ausloesen("durchgang.abgeschlossen", workspace=wid, kamera=None, name=name)
        ereignis_eintragen(wid, "durchgang", T("ws.ereignis_ende", name=name or T("start.grow")))
    return fertig


# ------------------------------------------------------------------ Datenumzug (einmalig, beim Start)
def workspaces_sicherung():
    """Vor JEDEM Speichern beim ersten Start mit dieser Version (schon das erste Speichern legt Workspaces an): Kopie der
    config.json und volle Sicherung. Reicht der Platz dafür nicht, läuft FloraSpec trotzdem – es misst ja weiter."""
    kopie = DATEN / "config.vor-workspaces.json"
    roh = json_lesen(CONFIG, {}) if CONFIG.exists() else {}
    if roh.get("datenversion", 1) >= DATENVERSION or not (roh.get("kameras") or roh.get("pflanzen")) or kopie.exists():
        return
    try:
        json_schreiben(kopie, roh, geheim=True)
        melde(f"Datenumzug auf Workspaces: Sicherung angelegt ({sicherung_anlegen().name})")
    except OSError as e:
        melde(f"WARNUNG: Datenumzug: Die volle Sicherung ging nicht ({e}) – Kopie der Einstellungen: "
              f"{kopie.name if kopie.exists() else 'auch nicht möglich'}")


def workspaces_umziehen():
    """Alte config.json → Workspaces. Vorher (workspaces_sicherung) Sicherung (Einstellungen, Messwerte, Tagebuch …; Fotos werden nicht
    angefasst – es wird keine Datei verschoben). Danach Gegenprobe: Jede Kamera muss dieselben Einstellungen haben."""
    if not CONFIG.exists():
        return
    vorher = lade_gesamt()
    if vorher.get("datenversion", 1) >= DATENVERSION:
        return
    workspaces_sicherung()
    with config_sperre:
        roh = lade_gesamt()
        if len([e for e in roh.get("kameras", []) if not e.get("zusatz_zu")]) > 1:
            roh["workspaces_frage"] = True
        roh.setdefault("workspaces", [])
        roh["datenversion"] = DATENVERSION
        try:
            speichere_gesamt(roh)
        except OSError as e:                    # Platte voll: mit der alten Datei weiter, nächster Versuch beim Neustart
            return melde(f"WARNUNG: Datenumzug auf Workspaces verschoben: {e}")
    nachher = {e["id"]: e for e in lade_gesamt().get("kameras", [])}
    ohne_id = lambda liste: [{k: v for k, v in p.items() if k != "id"} for p in liste or []]
    abweichung = []
    for e in vorher.get("kameras", []):
        n = nachher.get(e["id"], {})
        for k, v in e.items():
            if k in WS_FELDER and e.get("zusatz_zu"):
                continue                    # Zusatzkamera übernimmt Ort und Licht ihres Durchgangs
            if (ohne_id(n.get(k)) != ohne_id(v)) if k == "pflanzen" and e.get("modus") != "frei" else (
                    k != "pflanzen" and n.get(k) != v):
                abweichung.append(f"{e['id']}.{k}")
    if abweichung:
        melde(f"WARNUNG: Datenumzug: Werte weichen ab: {', '.join(abweichung)} – Sicherung liegt in {SICHERUNG_ORDNER}")
    else:
        melde(f"Datenumzug auf Workspaces fertig: {len(nachher)} Kamera(s) geprüft, alle Einstellungen unverändert")
