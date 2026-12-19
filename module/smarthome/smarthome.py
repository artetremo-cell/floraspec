# Kern-Modul „smarthome“ von FloraSpec: Smarthome – eine gemeinsame Geräteliste für Home Assistant (MQTT), Apple Home (HomeKit)
# und Siri-Kurzbefehle; später auch für Matter (Alexa, Google).
# Läuft wie ein Baustein im gemeinsamen Namensraum (module/README.md, „Kern-Module“). Steckdosen schalten geht nur, wenn
# das Modul „steckdosen“ läuft (modul.json: "kann").
#
# smarthome_geraete() ist die einzige Stelle, die weiß, was nach außen geht: je Klima-Ziel (Pflanze oder ganzer
# Durchgang) ein Gerät „klima“ (temp, rlf, vpd), je Bodensensor ein Gerät „boden“, je Kamera mit Grow ein Gerät
# „grow“ (Tag im Durchgang) und je Steckdose ein Gerät „steckdose“ (an, watt, kwh_heute). Die IDs bleiben gleich,
# solange sich an Kamera/Sensor/Steckdose nichts ändert (Home Assistant und HomeKit hängen Räume, Automationen und
# Namen daran). Namen lassen sich auf der Seite /smarthome überschreiben, Geräte ausblenden.
# Geschaltet wird nur über smarthome_schalten(): im Modus „von Hand“ der neue Zustand, sonst Übersteuern für
# „uebersteuern_min“ Minuten (wie der Knopf auf der Steckdosen-Seite) – danach gilt wieder der Plan.
# Siri: Kurzbefehl schickt die gesprochene Frage an GET /api/smarthome/frage?text=… (Kopf „Authorization: Bearer
# <Schlüssel>“) und liest die Antwort vor. Schlüssel liegen nur als SHA-256 in smarthome.json.
SMARTHOME_DATEI = DATEN / "smarthome.json"
SH_STANDARD = {
    "namen": {}, "aus": [], "uebersteuern_min": 60,
    "mqtt": {"an": False, "host": "", "port": 1883, "tls": False, "tls_pruefen": True, "benutzer": "", "passwort": "",
             "praefix": "floraspec", "discovery": "homeassistant"},
    "homekit": {"an": False, "port": 51828, "boden": True},
    "schluessel": [],                      # [{id, name, hash, schalten, erstellt, zuletzt}]
}
SH_WERT_ALT_S = 2 * 86400                  # ältere Werte gelten nicht mehr (Sensor abgezogen, Grow vorbei)
SH_CACHE_S = 10
SH_SCHLUESSEL_MAX = 10
SH_ID = re.compile(r"[a-z0-9][a-z0-9-]{0,80}")
SH_ZAEHLER = {"n": 0}                      # zählt bei jeder Änderung von Geräten/Werten (MQTT, HomeKit senden sofort)
SH_STAND = {"nr": 0}                       # zählt bei jeder Änderung der Einstellungen hoch (Verbindungen neu)
_sh_sperre = threading.Lock()
_sh_cache = {"zeit": 0.0, "geraete": None}
_sh_fehlversuche = {}                      # ip → [Zeitpunkte falscher Schlüssel]
# Wörter für Siri-Fragen (Deutsch und Englisch zugleich – Siri diktiert in der Sprache des iPhones)
SH_WORTE = {
    "temp": ("temperatur", "warm", "waerme", "grad", "heiss", "kalt", "temperature", "degrees", "hot", "cold"),
    "rlf": ("luftfeuchte", "luftfeuchtigkeit", "feuchtigkeit", "humidity", "humid"),
    "vpd": ("vpd", "dampfdruck", "dampfdruckdefizit", "vapor", "vapour"),
    "boden": ("boden", "erde", "giessen", "gegossen", "wasser", "bodenfeuchte", "soil", "water", "watering", "moisture"),
    "tag": ("tag", "tage", "woche", "wochen", "alt", "day", "days", "week", "weeks", "old"),
    "an": ("an", "ein", "einschalten", "anschalten", "anmachen", "on"),
    "aus": ("aus", "ausschalten", "abschalten", "ausmachen", "off"),
    "frage": ("ist", "sind", "laeuft", "brennt", "is", "are"),
}


# ------------------------------------------------------------------ Einstellungen
def lade_smarthome():
    roh = json_lesen(SMARTHOME_DATEI, {})
    d = copy.deepcopy(SH_STANDARD)
    for k, v in roh.items():
        if k in ("mqtt", "homekit") and isinstance(v, dict):
            d[k].update({kk: vv for kk, vv in v.items() if kk in d[k]})
        elif k in d and isinstance(v, type(d[k])):
            d[k] = v
    d["mqtt"]["passwort"] = entschluesseln(d["mqtt"]["passwort"])
    return d


def smarthome_speichern(aendern):
    """aendern(d) unter der Sperre; Passwort verschlüsselt, Datei nur für den Benutzer lesbar."""
    with _sh_sperre:
        d = lade_smarthome()
        aendern(d)
        roh = copy.deepcopy(d)
        roh["mqtt"]["passwort"] = verschluesseln(roh["mqtt"]["passwort"]) if roh["mqtt"]["passwort"] else ""
        json_schreiben(SMARTHOME_DATEI, roh, geheim=True)
    SH_STAND["nr"] += 1
    smarthome_wecken()
    return d


def smarthome_wecken():
    """Geräte oder Werte haben sich geändert: Home Assistant und HomeKit gleich informieren."""
    _sh_cache["zeit"] = 0.0
    SH_ZAEHLER["n"] += 1


# ------------------------------------------------------------------ Geräte
def _sh_alter_s(iso):
    try:
        return max(0.0, (datetime.now() - datetime.fromisoformat(iso)).total_seconds())
    except (TypeError, ValueError):
        return None


def _sh_ziel_name(c, nr):
    """Name eines Klima-/Boden-Ziels: die Pflanze; „ganzer Durchgang“ mit nur einer Pflanze heißt wie sie
    („Hey Siri, wie warm ist es bei Lucy?“), sonst wie die Kamera."""
    pflanzen = c.get("pflanzen") or []
    if nr and nr <= len(pflanzen):
        return pflanzen[nr - 1].get("name") or T("pflanze.standardname", nr=nr)
    if len(pflanzen) == 1 and pflanzen[0].get("name"):
        return pflanzen[0]["name"]
    return c.get("name") or P().id


def _sh_kamera_geraete(kam):
    c = lade_config()
    if not c.get("grow_laeuft") or c.get("modus") == "frei":
        return []
    aus = []
    haupt = sensor_haupt(c)
    neueste = {}                                          # (pflanze, sensor) → neuester Eintrag der Kamera
    for x in lade_klima():
        if x.get("quelle") != "kamera" or not _zahl_ok(x.get("temp")) or not _zahl_ok(x.get("rlf")):
            continue
        sid = x.get("sensor") or haupt.get("klima") or ""
        neueste[(int(x.get("pflanze") or 0), sid)] = x
    je_ziel = {}
    for nr, _ in neueste:
        je_ziel[nr] = je_ziel.get(nr, 0) + 1
    for (nr, sid), x in sorted(neueste.items()):
        alter = _sh_alter_s(x.get("zeit"))
        if alter is None or alter > SH_WERT_ALT_S:
            continue
        name = _sh_ziel_name(c, nr)
        if je_ziel[nr] > 1:                                # zwei Sensoren für dieselbe Pflanze: „Lucy oben“
            name += " " + klima_eintrag_name(c, x)
        gid = f"{kam.id}-klima{nr}" + (f"-{sid}" if sid and sid != haupt.get("klima") else "")
        vpd = vpd_berechnen(x["temp"], x["rlf"], c.get("blatt_abweichung", 2.0))
        aus.append({"id": gid, "art": "klima", "name": name, "kamera": kam.id, "zeit": x["zeit"],
                    "alt": alter > VPD_ALT_STD * 3600,
                    "werte": {"temp": round(float(x["temp"]), 1), "rlf": round(float(x["rlf"]), 1), "vpd": round(vpd, 2)}})
    # Boden: Hauptsensor aus boden.json, weitere aus sensorwerte.json
    boden = lade_boden()
    if boden:
        x = boden[-1]
        alter = _sh_alter_s(x.get("zeit"))
        pr = boden_prozent(c, x["mv"])
        if pr is not None and alter is not None and alter <= SH_WERT_ALT_S:
            aus.append({"id": f"{kam.id}-boden", "art": "boden",
                        "name": f'{_sh_ziel_name(c, sensor_pflanze(c, "boden"))} {T("sh.wert.boden")}',
                        "kamera": kam.id, "zeit": x["zeit"], "alt": alter > BODEN_ALT_STD * 3600,
                        "werte": {"boden": round(pr)}})
    letzte = lade_sensorwerte()[-1:]
    if letzte:
        zeit, werte = letzte[0]["zeit"], letzte[0]["werte"]
        alter = _sh_alter_s(zeit)
        for sid, w in sorted(werte.items()):
            if (sid == haupt.get("boden") or not isinstance(w, dict) or not isinstance(w.get("mv"), int)
                    or alter is None or alter > SH_WERT_ALT_S or not SH_ID.fullmatch(sid)):
                continue
            pr = boden_prozent_fuer(c, sid, w["mv"])
            if pr is None:
                continue
            nr = sensor_extra(c, sid).get("pflanze")
            name = sensor_einstellung(c, sid, "boden", "name") or sid
            if isinstance(nr, int) and nr:
                name = f"{_sh_ziel_name(c, nr)} {name}"
            aus.append({"id": f"{kam.id}-boden-{sid}", "art": "boden", "name": name, "kamera": kam.id, "zeit": zeit,
                        "alt": alter > BODEN_ALT_STD * 3600, "werte": {"boden": round(pr)}})
    # Tag im Durchgang
    try:
        tag = grow_tag(c, [])[0] if c.get("grow_start") else None      # gleiche Zählung wie die Übersicht
        if tag and tag >= 1:
            aus.append({"id": f"{kam.id}-grow", "art": "grow", "name": c.get("grow_name") or c.get("name") or kam.id,
                        "kamera": kam.id, "zeit": "", "alt": False, "werte": {"tag": tag}})
    except ValueError:
        pass
    return aus


def _sh_steckdosen_geraete():
    aus = []
    for d in lade_steckdosen():
        if not SH_ID.fullmatch(str(d["id"])):
            continue
        z = STECKDOSEN_ZUSTAND.get(d["id"], {})
        werte = {"an": z.get("an") if isinstance(z.get("an"), bool) else None,
                 "kwh_heute": round(steckdose_verbrauch(d["id"], 1) / 1000, 3)}
        if _zahl_ok(z.get("watt")):
            werte["watt"] = round(float(z["watt"]), 1)
        aus.append({"id": "st-" + d["id"], "art": "steckdose", "name": d["name"], "aufgabe": d.get("aufgabe") or "sonstiges",
                    "modus": d.get("modus"), "erreichbar": bool(z.get("ok")), "zeit": "", "alt": False, "werte": werte})
    return aus


def smarthome_geraete(alle=False, frisch=False):
    """Alle Geräte für Smarthome-Systeme (Namen überschrieben, ausgeblendete fehlen – außer mit alle=True;
    dann trägt jedes "aus": True/False und "standardname")."""
    if frisch or _sh_cache["geraete"] is None or time.time() - _sh_cache["zeit"] > SH_CACHE_S:
        liste = []
        for kam in list(KAMERAS.values()):
            try:
                liste += mit_kamera(kam, _sh_kamera_geraete, kam)
            except KameraEntfernt:
                continue
            except Exception as e:                       # eine kaputte Kamera darf die anderen nicht verstecken
                melde(f"Smarthome: Kamera {kam.id}: {e}")
        if modul_an("steckdosen"):
            liste += _sh_steckdosen_geraete()
        _sh_cache.update(zeit=time.time(), geraete=liste)
    st = lade_smarthome()
    aus = []
    for g in _sh_cache["geraete"]:
        g = dict(g, standardname=g["name"], aus=g["id"] in st["aus"])
        eigener = st["namen"].get(g["id"])
        if isinstance(eigener, str) and eigener.strip():
            g["name"] = eigener.strip()
        if alle or not g["aus"]:
            aus.append(g)
    return aus


def smarthome_schalten(gid, an, wer="Smarthome"):
    """Steckdose schalten (Modus „von Hand“: neuer Zustand, sonst Übersteuern für uebersteuern_min Minuten)."""
    if not isinstance(gid, str) or not gid.startswith("st-") or not modul_an("steckdosen"):
        raise ValueError(T("sh.kein_schalter"))
    g = next((x for x in smarthome_geraete() if x["id"] == gid), None)
    if not g:
        raise ValueError(T("sh.unbekannt"))
    minuten = max(1, min(24 * 60, int(lade_smarthome().get("uebersteuern_min") or 60)))
    steckdose_schalten({"id": [gid[3:]], "an": ["1" if an else "0"], "minuten": [str(minuten)]})
    melde(f"{wer}: Steckdose {g['name']} {'ein' if an else 'aus'}geschaltet")
    smarthome_wecken()


# ------------------------------------------------------------------ Siri / Sprachfragen
def _sh_norm(text):
    t = unicodedata.normalize("NFKC", str(text)).lower()
    for a, b in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("ß", "ss"), ("’", "'")):
        t = t.replace(a, b)
    return " " + re.sub(r"[^a-z0-9]+", " ", t).strip() + " "


def _sh_hat(text, art):
    return any(f" {w} " in text for w in SH_WORTE[art])


def _sh_zahl(v, n=1):
    text = f"{v:.{n}f}"
    return text.replace(".", ",") if SPRACHE["code"] == "de" else text


def _sh_antwort_geraet(g, was=None):
    w, name = g["werte"], g["name"]
    if g["art"] == "steckdose":
        if w.get("an") is None:
            return T("sh.antwort.st_unbekannt", name=name)
        text = T("sh.antwort.st_an" if w["an"] else "sh.antwort.st_aus", name=name)
        if w.get("an") and _zahl_ok(w.get("watt")) and w["watt"] > 0:
            text += " " + T("sh.antwort.watt", watt=_sh_zahl(w["watt"], 0))
        return text
    if g["art"] == "grow":
        return T("sh.antwort.tag", name=name, tag=w["tag"])
    if g["art"] == "boden":
        return T("sh.antwort.boden", name=name, wert=w["boden"])
    teile = {"temp": T("sh.antwort.temp", name=name, wert=_sh_zahl(w["temp"])),
             "rlf": T("sh.antwort.rlf", name=name, wert=_sh_zahl(w["rlf"], 0)),
             "vpd": T("sh.antwort.vpd", name=name, wert=_sh_zahl(w["vpd"], 2))}
    if was in teile:
        return teile[was]
    return T("sh.antwort.klima", name=name, temp=_sh_zahl(w["temp"]), rlf=_sh_zahl(w["rlf"], 0), vpd=_sh_zahl(w["vpd"], 2))


def smarthome_frage(text, schalten_erlaubt=True, wer="Siri"):
    """Gesprochene Frage → Antwortsatz. Findet das Gerät am Namen (längster Treffer zuerst) und die Art an
    Schlüsselwörtern; Steckdosen werden geschaltet, wenn „an/ein“ oder „aus“ vorkommt (aber nicht bei „Ist …?“)."""
    t = _sh_norm(text)[:600]
    geraete = smarthome_geraete()
    if not geraete:
        return T("sh.antwort.nichts")
    # Namen: das ganze Gerät, dazu Teile („Lucy“ trifft „Lucy oben“, wenn sonst nichts passt)
    treffer = sorted((g for g in geraete if _sh_norm(g["name"]).strip() and _sh_norm(g["name"]) in t),
                     key=lambda g: -len(g["name"]))
    if treffer:                                           # „Lucy“ genannt: dazu „Lucy Boden“, „Lucy oben“ …
        name = _sh_norm(treffer[0]["name"])
        treffer = [g for g in geraete if _sh_norm(g["name"]) == name or _sh_norm(g["name"]).startswith(name.rstrip() + " ")]
    else:                                                 # „Lucy“ fragt alle Geräte, die mit Lucy beginnen
        treffer = [g for g in geraete if any(f" {wort} " in t for wort in _sh_norm(g["name"]).split()[:1] if len(wort) > 2)]
    was = next((a for a in ("vpd", "boden", "rlf", "temp", "tag") if _sh_hat(t, a)), None)
    stecker = [g for g in treffer if g["art"] == "steckdose"]
    if stecker:
        g = stecker[0]
        frage = t.split()[0] in SH_WORTE["frage"] if t.strip() else False
        an = _sh_hat(t, "an") and not _sh_hat(t, "aus")
        aus = _sh_hat(t, "aus")
        if not frage and (an or aus):
            if not schalten_erlaubt:
                return T("sh.antwort.schalten_verboten")
            try:
                smarthome_schalten(g["id"], an, wer)
            except ValueError as e:
                return T("sh.antwort.fehler", fehler=str(e))
            return T("sh.antwort.geschaltet_an" if an else "sh.antwort.geschaltet_aus", name=g["name"])
        return _sh_antwort_geraet(g)
    if not treffer:                                       # kein Name genannt: alle passenden Geräte
        treffer = geraete
    arten = {"temp": ("klima",), "rlf": ("klima",), "vpd": ("klima",), "boden": ("boden",), "tag": ("grow",)}
    if was:
        gefunden = [g for g in treffer if g["art"] in arten[was]]
    else:
        gefunden = [g for g in treffer if g["art"] != "steckdose"] or treffer
    if not gefunden:
        return T("sh.antwort.kein_wert")
    saetze = []
    for g in gefunden[:8]:
        satz = _sh_antwort_geraet(g, was)
        if g.get("alt"):
            satz += " " + T("sh.antwort.alt", zeit=datum_zeit_kurz(g["zeit"]))
        saetze.append(satz)
    return " ".join(saetze)


# ------------------------------------------------------------------ Schlüssel für Kurzbefehle
def smarthome_schluessel_neu(name, schalten):
    """Neuer Schlüssel → (Klartext, Eintrag). Der Klartext wird nur dieses eine Mal gezeigt."""
    tok = secrets.token_hex(24)
    e = {"id": secrets.token_hex(4), "name": (str(name).strip() or "Siri")[:40], "schalten": bool(schalten),
         "hash": hashlib.sha256(tok.encode()).hexdigest(), "erstellt": datetime.now().isoformat(timespec="seconds"),
         "zuletzt": ""}

    def aendern(d):
        if len(d["schluessel"]) >= SH_SCHLUESSEL_MAX:
            raise ValueError(T("sh.zu_viele_schluessel", n=SH_SCHLUESSEL_MAX))
        d["schluessel"].append(e)
    smarthome_speichern(aendern)
    melde(f"Smarthome: Schlüssel „{e['name']}“ angelegt")
    return tok, e


def smarthome_schluessel_pruefen(kopf, ip):
    """Eintrag zum Schlüssel aus „Authorization: Bearer …“ – oder None (falsch/gesperrt, mit Verzögerung)."""
    jetzt = time.time()
    fehl = [t for t in _sh_fehlversuche.get(ip, []) if jetzt - t < 600]
    _sh_fehlversuche[ip] = fehl
    if len(fehl) >= 20:                                   # zehn Minuten Ruhe nach 20 falschen Versuchen
        time.sleep(0.7)
        return None
    tok = (kopf or "").strip()
    if tok.lower().startswith("bearer "):
        tok = tok[7:].strip()
    h = hashlib.sha256(tok.encode()).hexdigest() if 20 <= len(tok) <= 200 else ""
    treffer = None
    for e in lade_smarthome()["schluessel"]:
        if h and hmac.compare_digest(h, str(e.get("hash") or "")):
            treffer = e
    if not treffer:
        fehl.append(jetzt)
        if len(_sh_fehlversuche) > 1000:
            _sh_fehlversuche.clear()
        time.sleep(0.7)
        return None
    if not (treffer.get("zuletzt") or "").startswith(datetime.now().strftime("%Y-%m-%dT%H")):
        def merken(d):
            for x in d["schluessel"]:
                if x["id"] == treffer["id"]:
                    x["zuletzt"] = datetime.now().isoformat(timespec="seconds")
        smarthome_speichern(merken)
    return treffer


def smarthome_api(handler, methode, u, form=None):
    """/api/smarthome/… mit Schlüssel statt Anmeldung (für Kurzbefehle und andere Programme)."""
    def text(inhalt, code=200):
        return handler.senden(inhalt, "text/plain; charset=utf-8", code)
    e = smarthome_schluessel_pruefen(handler.headers.get("Authorization"), handler.client_address[0])
    if not e:
        return text(T("sh.api_schluessel_falsch"), 401)
    q = urllib.parse.parse_qs(u.query)
    wert = lambda k: ((form or {}).get(k) or q.get(k) or [""])[0].strip()
    wer = f"Kurzbefehl „{e['name']}“"
    try:
        if u.path == "/api/smarthome/frage":
            return text(smarthome_frage(wert("text"), e.get("schalten"), wer))
        if u.path == "/api/smarthome/geraete" and methode == "GET":
            liste = [{k: g[k] for k in ("id", "art", "name", "zeit", "alt", "werte") if k in g} for g in smarthome_geraete()]
            return handler.senden(json.dumps({"geraete": liste}, ensure_ascii=False), "application/json; charset=utf-8")
        if u.path == "/api/smarthome/schalten" and methode == "POST":
            if not e.get("schalten"):
                return text(T("sh.antwort.schalten_verboten"), 403)
            smarthome_schalten(wert("id"), wert("an") in ("1", "an", "on", "true"), wer)
            return text(T("sh.antwort.geschaltet_an" if wert("an") in ("1", "an", "on", "true") else "sh.antwort.geschaltet_aus",
                          name=next((g["name"] for g in smarthome_geraete() if g["id"] == wert("id")), wert("id"))))
    except ValueError as err:
        return text(str(err), 400)
    return text(T("http.nicht_gefunden"), 404)


# ------------------------------------------------------------------ Seite /smarthome
_SH_NEUER_SCHLUESSEL = {}                  # Konto-id → (Klartext, Zeit): einmal anzeigen, dann vergessen


def _sh_meldung(text, fehler=False):
    if not text:
        return ""
    farbe = "var(--gefahr)" if fehler else "var(--plus)"
    return f'<p style="border-left:4px solid {farbe};padding:6px 10px;background:var(--bg)"><b>{html.escape(text)}</b></p>'


def _sh_status(an, ok, text_ok, fehler):
    if not an:
        return f'<p class="klein">○ {T("sh.status_aus")}</p>'
    if ok:
        return f'<p class="plus"><b>● {text_ok}</b></p>'
    return f'<p class="minus">⚠ {html.escape(fehler or T("sh.status_startet"))}</p>'


def _sh_werte_text(g):
    w = g["werte"]
    teile = []
    if g["art"] == "klima":
        teile = [f'{_sh_zahl(w["temp"])} °C', f'{_sh_zahl(w["rlf"], 0)} %', f'VPD {_sh_zahl(w["vpd"], 2)}']
    elif g["art"] == "boden":
        teile = [f'{w["boden"]} % {T("sh.wert.boden")}']
    elif g["art"] == "grow":
        teile = [T("sh.tag_n", n=w["tag"])]
    elif g["art"] == "steckdose":
        teile = [T("st.an") if w.get("an") else T("st.aus") if w.get("an") is False else "?"]
        if _zahl_ok(w.get("watt")):
            teile.append(f'{_sh_zahl(w["watt"], 0)} W')
    return " · ".join(teile)


def _sh_geraete_karte(st):
    e = html.escape
    symbol = {"klima": "🌡", "boden": "🟫", "grow": "🌱", "steckdose": "🔌"}
    zeilen = ""
    for g in smarthome_geraete(alle=True, frisch=True):
        zeilen += (f'<tr><td>{symbol.get(g["art"], "")} {T("sh.art." + g["art"])}</td>'
                   f'<td><input type="text" name="name_{e(g["id"])}" value="{e(g["name"] if g["name"] != g["standardname"] else "")}" '
                   f'placeholder="{e(g["standardname"])}" maxlength="40" style="min-width:10em"></td>'
                   f'<td class="klein">{e(_sh_werte_text(g))}</td>'
                   f'<td><label><input type="checkbox" name="zeigen_{e(g["id"])}"{"" if g["aus"] else " checked"}> {T("sh.zeigen")}</label>'
                   f'<input type="hidden" name="gid" value="{e(g["id"])}"></td></tr>')
    tabelle = (f'<div style="overflow-x:auto"><table><tr><th>{T("sh.spalte_art")}</th><th>{T("sh.spalte_name")}</th>'
               f'<th>{T("sh.spalte_werte")}</th><th></th></tr>{zeilen}</table></div>') if zeilen else f'<p class="klein">{T("sh.keine_geraete")}</p>'
    minuten = "".join(f'<option value="{m}"{" selected" if m == st["uebersteuern_min"] else ""}>'
                      f'{T("sh.fuer_min", n=m) if m < 60 else T("sh.fuer_std", n=m // 60)}</option>'
                      for m in (15, 30, 60, 120, 240, 480, 720))
    return f"""<div class="karte" id="geraete"><h3 style="margin-top:0">📋 {T("sh.geraete_titel")}</h3>
<p>{T("sh.geraete_text")}</p><form method="post" action="/smarthome/geraete">{tabelle}
<label>{T("sh.uebersteuern")}</label><select name="uebersteuern_min" style="width:auto">{minuten}</select>
<div class="klein">{T("sh.uebersteuern_hilfe")}</div>
<p><button>{T("knopf.speichern")}</button></p></form></div>"""


def _sh_mqtt_karte(st):
    e = html.escape
    m = st["mqtt"]
    status = _sh_status(m["an"], MQTT_STATUS["verbunden"], T("sh.mqtt_verbunden", host=e(m["host"])), MQTT_STATUS["fehler"])
    return f"""<div class="karte" id="homeassistant"><h3 style="margin-top:0">🏠 {T("sh.ha_titel")}</h3>
<p>{T("sh.ha_text")}</p>{status}
<form method="post" action="/smarthome/mqtt">
<label><input type="checkbox" name="an"{" checked" if m["an"] else ""}> <b>{T("sh.ha_an")}</b></label>
<label>{T("sh.mqtt_host")}</label><input type="text" name="host" value="{e(m["host"])}" maxlength="120" placeholder="homeassistant.local">
<label>{T("sh.mqtt_port")}</label><input type="number" name="port" value="{int(m["port"])}" min="1" max="65535" style="width:8em">
<label>{T("sh.mqtt_benutzer")}</label><input type="text" name="benutzer" value="{e(m["benutzer"])}" maxlength="120" autocomplete="off">
<label>{T("sh.mqtt_passwort")}</label><input type="password" name="passwort" maxlength="200" autocomplete="new-password"
 placeholder="{T("sh.mqtt_passwort_gesetzt") if m["passwort"] else ""}">
<label><input type="checkbox" name="tls"{" checked" if m["tls"] else ""}> {T("sh.mqtt_tls")}</label>
<label><input type="checkbox" name="tls_pruefen"{" checked" if m["tls_pruefen"] else ""}> {T("sh.mqtt_tls_pruefen")}</label>
<details><summary>{T("sh.erweitert")}</summary>
<label>{T("sh.mqtt_praefix")}</label><input type="text" name="praefix" value="{e(m["praefix"])}" maxlength="60">
<label>{T("sh.mqtt_discovery")}</label><input type="text" name="discovery" value="{e(m["discovery"])}" maxlength="60"></details>
<p><button>{T("knopf.speichern")}</button></p></form>
<details><summary>📘 {T("sh.anleitung")}</summary><div class="faq-text">{T("sh.ha_anleitung")}</div></details></div>"""


def _sh_homekit_karte(st):
    e = html.escape
    h = st["homekit"]
    status = _sh_status(h["an"], HK_STATUS["laeuft"], T("sh.hk_laeuft", port=HK_STATUS["port"]), HK_STATUS["fehler"])
    koppeln = ""
    if h["an"]:
        d = hk_daten()
        if d["paare"]:
            koppeln = (f'<p>✅ {T("sh.hk_gekoppelt", n=len(d["paare"]))}</p>'
                       f'<form method="post" action="/smarthome/homekit/zuruecksetzen" onsubmit="return confirm({e(json.dumps(T("sh.hk_zuruecksetzen_frage")))})">'
                       f'<button class="zweit">♻ {T("sh.hk_zuruecksetzen")}</button></form>')
        else:
            koppeln = (f'<div style="display:flex;gap:16px;flex-wrap:wrap;align-items:center">'
                       f'<div style="background:#fff;padding:6px;border-radius:8px">{qr_svg(hk_setup_uri(d), modul=4)}</div>'
                       f'<div><p>{T("sh.hk_code")}</p><p style="font-size:1.8em;font-family:monospace;letter-spacing:2px">'
                       f'<b>{e(d["setup_code"])}</b></p><p class="klein">{T("sh.hk_code_hilfe")}</p></div></div>')
    return f"""<div class="karte" id="applehome"><h3 style="margin-top:0">🍏 {T("sh.hk_titel")}</h3>
<p>{T("sh.hk_text")}</p>{status}
<form method="post" action="/smarthome/homekit">
<label><input type="checkbox" name="an"{" checked" if h["an"] else ""}> <b>{T("sh.hk_an")}</b></label>
<label><input type="checkbox" name="boden"{" checked" if h["boden"] else ""}> {T("sh.hk_boden")}</label>
<details><summary>{T("sh.erweitert")}</summary>
<label>{T("sh.hk_port")}</label><input type="number" name="port" value="{int(h["port"])}" min="1024" max="65535" style="width:8em">
<div class="klein">{T("sh.hk_port_hilfe")}</div></details>
<p><button>{T("knopf.speichern")}</button></p></form>{koppeln}
<details><summary>📘 {T("sh.anleitung")}</summary><div class="faq-text">{T("sh.hk_anleitung")}</div></details></div>"""


def _sh_siri_karte(st):
    e = html.escape
    neu = ""
    ich = (_konto.get() or {}).get("id", "")
    tok = _SH_NEUER_SCHLUESSEL.pop(ich, None)
    adressen = netz_adressen() if im_wlan() else []
    basis = next((a for a in adressen if re.match(r"https?://\d", a)), adressen[0] if adressen else "https://<IP>:<Port>")
    if tok and time.time() - tok[1] < 600:
        neu = (f'<div style="border-left:4px solid var(--plus);padding:8px 12px;background:var(--bg)">'
               f'<p><b>🔑 {T("sh.siri_neu_einmal")}</b></p><p><code style="word-break:break-all;user-select:all">{e(tok[0])}</code></p>'
               f'<p class="klein">{T("sh.siri_neu_hilfe")}</p></div>')
    zeilen = "".join(
        f'<tr><td>{e(x["name"])}</td><td>{"✅" if x.get("schalten") else "—"}</td>'
        f'<td class="klein">{e(datum_zeit_kurz(x.get("erstellt") or ""))}</td>'
        f'<td class="klein">{e(datum_zeit_kurz(x["zuletzt"])) if x.get("zuletzt") else "—"}</td>'
        f'<td><form method="post" action="/smarthome/schluessel/loeschen" style="margin:0">'
        f'<input type="hidden" name="id" value="{e(x["id"])}"><button class="zweit">🗑</button></form></td></tr>'
        for x in st["schluessel"])
    tabelle = (f'<table><tr><th>{T("sh.siri_name")}</th><th>{T("sh.siri_darf_schalten")}</th><th>{T("sh.siri_erstellt")}</th>'
               f'<th>{T("sh.siri_zuletzt")}</th><th></th></tr>{zeilen}</table>') if zeilen else f'<p class="klein">○ {T("sh.siri_keine")}</p>'
    wlan = "" if im_wlan() else f'<p class="minus">⚠ {T("sh.siri_wlan_aus")} <a href="/system#netz">{T("netz.status_aendern")}</a></p>'
    return f"""<div class="karte" id="siri"><h3 style="margin-top:0">🗣 {T("sh.siri_titel")}</h3>
<p>{T("sh.siri_text")}</p>{wlan}{neu}{tabelle}
<form method="post" action="/smarthome/schluessel/neu" style="display:flex;gap:8px;flex-wrap:wrap;align-items:end">
<div><label>{T("sh.siri_name")}</label><input type="text" name="name" maxlength="40" placeholder="iPhone" style="width:12em"></div>
<label><input type="checkbox" name="schalten"> {T("sh.siri_schalten")}</label>
<button>🔑 {T("sh.siri_neu")}</button></form>
<details><summary>📘 {T("sh.anleitung")}</summary><div class="faq-text">{T("sh.siri_anleitung", adresse=e(basis))}</div></details></div>"""


def seite_smarthome(meldung="", fehler=False):
    st = lade_smarthome()
    kopf = (f'<div class="karte"><h2 style="margin-top:0">🏠 {T("sh.titel")}</h2>{_sh_meldung(meldung, fehler)}'
            f'<p>{T("sh.intro")}</p><p class="klein">ℹ️ {T("sh.braucht_floraspec")}</p>'
            f'<p class="klein">🔒 {T("sh.standard_aus")} <a href="/faq#smarthome">{T("sh.mehr_faq")}</a></p></div>')
    matter = (f'<div class="karte" id="matter"><h3 style="margin-top:0">🔷 {T("sh.matter_titel")}</h3>'
              f'<p>{T("sh.matter_text")}</p></div>')
    return seite(T("sh.titel"), kopf + _sh_geraete_karte(st) + _sh_mqtt_karte(st) + _sh_homekit_karte(st)
                 + _sh_siri_karte(st) + matter + FAQ_STIL, aktiv="smarthome")


def _sh_port(text, standard, unten=1):
    try:
        p = int(text)
    except (TypeError, ValueError):
        return standard
    if not unten <= p <= 65535:
        raise ValueError(T("sh.port_falsch"))
    return p


def smarthome_post(handler, pfad, form):
    wert = lambda k: form.get(k, [""])[0].strip()
    an = lambda k: k in form
    try:
        if pfad == "/smarthome/geraete":
            # nur Geräte, die es gibt: sonst wüchsen Namen/Ausblendungen mit erfundenen IDs ohne Grenze
            bekannt = {g["id"] for g in smarthome_geraete(alle=True)}
            ids = [i for i in dict.fromkeys(form.get("gid", [])) if SH_ID.fullmatch(i) and i in bekannt]

            def aendern(d):
                for i in ids:
                    name = re.sub(r"[\x00-\x1f\x7f]", "", wert("name_" + i))[:40].strip()
                    if name:
                        d["namen"][i] = name
                    else:
                        d["namen"].pop(i, None)
                    if an("zeigen_" + i):
                        d["aus"] = [x for x in d["aus"] if x != i]
                    elif i not in d["aus"]:
                        d["aus"].append(i)
                d["aus"] = d["aus"][-500:]
                try:
                    d["uebersteuern_min"] = max(1, min(24 * 60, int(wert("uebersteuern_min") or 60)))
                except ValueError:
                    pass
            smarthome_speichern(aendern)
        elif pfad == "/smarthome/mqtt":
            host = wert("host")
            if host and not re.fullmatch(r"[A-Za-z0-9._:\[\]-]{1,120}", host):
                raise ValueError(T("sh.mqtt_host_falsch"))
            if an("an") and not host:
                raise ValueError(T("sh.mqtt_host_fehlt"))
            themen = [wert("praefix") or "floraspec", wert("discovery") or "homeassistant"]
            if any(not re.fullmatch(r"[A-Za-z0-9_-]+(/[A-Za-z0-9_-]+)*", t) or len(t) > 60 for t in themen):
                raise ValueError(T("sh.mqtt_thema_falsch"))

            def aendern(d):
                m = d["mqtt"]
                m.update(an=an("an"), host=host, port=_sh_port(wert("port"), 1883), tls=an("tls"),
                         tls_pruefen=an("tls_pruefen"), benutzer=wert("benutzer")[:120], praefix=themen[0], discovery=themen[1])
                if wert("passwort"):
                    m["passwort"] = form.get("passwort", [""])[0][:200]
                if not m["benutzer"]:
                    m["passwort"] = ""
            smarthome_speichern(aendern)
            melde(f"Smarthome: Home Assistant {'an' if an('an') else 'aus'}")
        elif pfad == "/smarthome/homekit":
            def aendern(d):
                d["homekit"].update(an=an("an"), boden=an("boden"), port=_sh_port(wert("port"), 51828, 1024))
            smarthome_speichern(aendern)
            melde(f"Smarthome: Apple Home {'an' if an('an') else 'aus'}")
        elif pfad == "/smarthome/homekit/zuruecksetzen":
            hk_zuruecksetzen()
            return handler.senden(seite_smarthome(T("sh.hk_zurueckgesetzt")))
        elif pfad == "/smarthome/schluessel/neu":
            tok, _ = smarthome_schluessel_neu(re.sub(r"[\x00-\x1f\x7f]", "", wert("name")), an("schalten"))
            _SH_NEUER_SCHLUESSEL[(_konto.get() or {}).get("id", "")] = (tok, time.time())
            return handler.senden(seite_smarthome(T("sh.siri_angelegt")))
        elif pfad == "/smarthome/schluessel/loeschen":
            smarthome_speichern(lambda d: d.__setitem__("schluessel", [x for x in d["schluessel"] if x["id"] != wert("id")]))
            melde("Smarthome: Schlüssel gelöscht")
        else:
            return handler.senden(T("http.nicht_gefunden"), "text/plain; charset=utf-8", 404)
    except ValueError as e:
        return handler.senden(seite_smarthome(str(e), True))
    return handler.senden(seite_smarthome(T("meldung.gespeichert")))


# Adressen (bausteine/einhaengen.py)
route("GET", "/smarthome", lambda a: seite_smarthome(), "system")
for _p in ("geraete", "mqtt", "homekit", "homekit/zuruecksetzen", "schluessel/neu", "schluessel/loeschen"):
    route("POST", f"/smarthome/{_p}", lambda a: smarthome_post(a.handler, a.pfad, a.formular_alle), "system")
haken_anmelden("oeffentlich_get", lambda handler, u: u.path.startswith("/api/smarthome/") and (smarthome_api(handler, "GET", u) or True))
oeffentlich_post_anmelden("/api/smarthome/", lambda handler, u, form: smarthome_api(handler, "POST", u, form))
einst_thema_anmelden(("geraete", "zugang"), "smarthome", "🏠", None, "system", ort="/smarthome", nach="steckdosen")
NUR_ERWEITERT.add("smarthome")
FAQ_THEMEN.extend(["smarthome", "smarthome_sicher", "smarthome_alexa"])
sprachschluessel_anmelden(lambda: {f"sh.art.{a}" for a in ("klima", "boden", "grow", "steckdose")}
                          | {f"sh.wert.{w}" for w in ("temp", "rlf", "vpd", "boden", "tag", "watt", "kwh_heute")})
