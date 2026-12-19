# Baustein von FloraSpec: Klima: Temperatur, Luftfeuchte, VPD, Richtwerte, Klima-Seite.
# Kein eigenständiges Modul: floraspec.py lädt alle Bausteine der Reihe nach in einen gemeinsamen
# Namensraum (wie früher die eine große Datei). Reihenfolge und Übersicht: bausteine/README.md

# Werte je Grow (pflanze 0) oder je Pflanze (1…), von Hand eingetragen oder (vorbereitet) von einem Sensor an der
# Kamera: Liefert /status der Kamera "temperatur" (°C) und "luftfeuchte" (%), merkt FloraSpec sie bei jedem Foto
# (höchstens alle KLIMA_SENSOR_MIN Minuten) mit Quelle "kamera". Liegen in klima.json des Grows.
PHASEN = ("wachstum", "fruehe_bluete", "bluete", "endbluete")
# Richtwerte für Cannabis (übliche VPD-Tabellen, Blatt etwas kühler als die Luft) – Orientierung, keine Pflicht
PHASEN_ZIEL = {
    "wachstum": {"vpd": (0.8, 1.2), "temp": (22, 28), "rlf": (55, 70)},
    "fruehe_bluete": {"vpd": (1.0, 1.4), "temp": (22, 26), "rlf": (50, 60)},
    "bluete": {"vpd": (1.2, 1.5), "temp": (20, 26), "rlf": (45, 55)},
    "endbluete": {"vpd": (1.4, 1.6), "temp": (18, 24), "rlf": (35, 45)},
}
# nachts (Lampe aus bzw. nach Sonnenuntergang) etwa 4–6 °C kühler; VPD passend dazu, gleiche Blattabweichung
PHASEN_NACHT = {
    "wachstum": {"vpd": (0.45, 0.85), "temp": (18, 24), "rlf": (55, 70)},
    "fruehe_bluete": {"vpd": (0.65, 0.9), "temp": (18, 22), "rlf": (50, 60)},
    "bluete": {"vpd": (0.7, 0.95), "temp": (17, 21), "rlf": (45, 55)},
    "endbluete": {"vpd": (0.85, 1.1), "temp": (15, 20), "rlf": (35, 45)},
}
PHASEN_STILLSTAND = ("endbluete",)       # späte Blüte: Blätter wachsen kaum noch – Stillstand ist normal
CANNABIS_GRENZEN = {"kaelte": 12.0, "hitze": 32.0}
KLIMA_SENSOR_MIN = 30
DISPLAY_NAH_KPA = 0.2                         # VPD bis so weit neben dem Richtwert: gelb, darüber hinaus rot
KLIMA_QUELLEN = ("manuell", "kamera", "anzeige")
KLIMA_MAX_EINTRAEGE = 20000
SENSOR_FELDER = {"temp": ("temperatur", "temperature", "temp_c"), "rlf": ("luftfeuchte", "humidity", "rh")}


def lade_klima(ordner=None):
    d = json_lesen((ordner or P().ordner) / "klima.json", {})
    return [x for x in d.get("eintraege", []) if isinstance(x, dict) and "temp" in x and "rlf" in x]


def speichere_klima(liste, ordner=None):
    json_schreiben((ordner or P().ordner) / "klima.json", {"eintraege": liste[-KLIMA_MAX_EINTRAEGE:]}, einrueckung=1)
    if ordner is None:
        spiegel_aktualisieren("klima", liste[-KLIMA_MAX_EINTRAEGE:])    # Messwert-Speicher (messwerte.py)


def zahl_text(v, nachkomma=1):
    """Zahl in der Schreibweise der Sprache (deutsch mit Komma), ohne überflüssige Nullen."""
    s = f"{v:.{nachkomma}f}".rstrip("0").rstrip(".") if nachkomma else f"{v:.0f}"
    return s.replace(".", ",") if SPRACHE["code"] == "de" else s


def klima_zurueckholen(quelle):
    """Beim Fortsetzen: Klimawerte des alten Grows zu den aktuellen holen."""
    alt = lade_klima(quelle)
    if alt:
        with P().klima_sperre:
            liste = alt + lade_klima()
            liste.sort(key=lambda x: x["zeit"])
            speichere_klima(liste)
    (quelle / "klima.json").unlink(missing_ok=True)


def sensor_wert(status, art):
    for name in SENSOR_FELDER[art]:
        v = status.get(name)
        if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v):
            return float(v)
    return None


def tageszeit(cfg, t):
    """„tag“ oder „nacht“ zum Zeitpunkt t: nach dem Lichtplan (Lampe an/aus), ohne Plan nach der Sonne (bei Tages- oder
    Mischlicht mit Ort). None, wenn FloraSpec es nicht weiß – dann gelten die Tageswerte."""
    m = t.hour * 60 + t.minute
    plan = licht_plan(cfg)
    if plan:
        an, aus = plan
        if an == aus:
            return "tag"
        return "tag" if (an <= m < aus if an < aus else (m >= an or m < aus)) else "nacht"
    if cfg.get("licht_art") in ("tageslicht", "beides") and cfg.get("koordinaten"):
        try:
            s = sonne(*koordinaten_lesen(cfg["koordinaten"]), t.date())
        except ValueError:
            return None
        if s in ("tag", "nacht"):
            return s
        return "tag" if s[0] <= m < s[1] else "nacht"
    return None


KLIMA_NACHT = (22 * 60, 6 * 60)      # angenommene Nacht bei Tageslicht ohne Ort (Minuten seit Mitternacht)


def klima_tageszeit(cfg, t):
    """Wie tageszeit(), aber bei Tages- oder Mischlicht ohne Ort gilt 22 bis 6 Uhr als Nacht – sonst wäre jede kühlere
    Nacht am Fenster „zu kalt“. Nur für Richtwerte, geschaltet wird danach nichts."""
    z = tageszeit(cfg, t)
    if z is None and cfg.get("licht_art") in ("tageslicht", "beides"):
        m = t.hour * 60 + t.minute
        return "nacht" if m >= KLIMA_NACHT[0] or m < KLIMA_NACHT[1] else "tag"
    return z


def klima_ziel(c, zeit=None):
    """Richtwerte der eingestellten Phase im Pflanzenprofil des Grows – nur mit eingeschaltetem Vergleich.
    Zum Zeitpunkt zeit (ISO-Text oder datetime, sonst jetzt): nachts die Nachtwerte der Phase, wenn es welche gibt
    (dann "ist_nacht": True im Ergebnis)."""
    if not c.get("klima_vergleich", True):
        return None
    ph = grow_phase(c)
    if not ph or not ph.get("nacht"):
        return ph
    if isinstance(zeit, str):
        try:
            zeit = datetime.fromisoformat(zeit)
        except ValueError:
            zeit = None
    if klima_tageszeit(c, zeit or datetime.now()) == "nacht":
        return {**ph, **ph["nacht"], "ist_nacht": True}
    return ph


def klima_grenzen_text(profil):
    """„Warnt unter 10 °C und über 32 °C (Profil Tomate)“ – oder dass das Profil keine Grenzen hat."""
    if not profil:
        return T("klima.grenzen_kein_profil")
    teile = ([T("klima.grenze_kaelte", wert=zahl_text(profil["kaelte"]))] if profil.get("kaelte") is not None else []) \
        + ([T("klima.grenze_hitze", wert=zahl_text(profil["hitze"]))] if profil.get("hitze") is not None else [])
    if not teile:
        return T("klima.grenzen_keine", profil=profil["name"])
    return T("klima.grenzen", grenzen=T("wort.und").join(teile), profil=profil["name"])


def klima_fuer_text(c, nr):
    if not nr:
        return T("klima.ganzer_grow")
    return c["pflanzen"][nr - 1]["name"] if nr <= len(c["pflanzen"]) else T("pflanze.standardname", nr=nr)


VPD_ALT_STD = 6                      # älterer Wert: Hinweis in der Kachel


def klima_einstellung_karte(c):
    """Richtwerte: Pflanzenprofil, Phase, Vergleich/Warnung und Blatt-Abweichung (Klima-Seite und Einstellungen › Durchgang)."""
    e = html.escape
    profile = lade_profile()
    profil = grow_profil(c, profile)
    abw = c.get("blatt_abweichung", 2.0)
    auto = grow_profil({**c, "profil": ""}, profile)
    wahl = "".join(f'<option value="{e(p["id"])}"{" selected" if c.get("profil") == p["id"] else ""}>{e(p["name"])}</option>'
                   for p in profile.values())
    phasen = "".join(f'<option value="{e(ph["id"])}"{" selected" if c.get("phase") == ph["id"] else ""}>{e(ph["name"])}</option>'
                     for ph in (profil["phasen"] if profil else []))
    je_profil = {p["id"]: [[ph["id"], ph["name"]] for ph in p["phasen"]] for p in profile.values()}
    phase_felder = (
        f'<label>{T("pp.profil")}</label><select name="profil" id="profil-wahl" {bei_ereignis("change", "profilPhasen")}>'
        f'<option value=""{"" if c.get("profil") in profile else " selected"}>'
        f'{e(T("pp.automatisch", name=auto["name"]) if auto else T("pp.automatisch_keins"))}</option>{wahl}</select>'
        + (f'<div class="klein"><a href="/profile">📚 {T("pp.verwalten")}</a></div>' if darf("einstellungen") else "")
        + f'<div id="phase-feld"{"" if profil else " hidden"}><label>{T("klima.phase")}</label><select name="phase" id="phase-wahl">'
        f'<option value="">{T("klima.phase_keine")}</option>{phasen}</select></div>'
        f'<p class="klein" id="kein-profil"{" hidden" if profil else ""}>{T("klima.nur_cannabis")}</p>'
        f'<label><input type="checkbox" name="klima_vergleich"{" checked" if c.get("klima_vergleich", True) else ""}> {T("klima.vergleich")}</label>'
        + (f'<div class="klein">{T("klima.aussen_hinweis")}</div>' if c.get("standort") == "aussen" else "")
        + f'<label><input type="checkbox" name="klima_warnen"{" checked" if c.get("klima_warnen", True) else ""}> {T("klima.warnen")}</label>'
        f'<div class="klein">{e(klima_grenzen_text(profil))}</div>'
        f'{SKRIPT}const jeProfil={js_wert(je_profil)},autoProfil={js_wert(auto["id"] if auto else "")},'
        f'keinePhase={json.dumps(T("klima.phase_keine"))};function profilPhasen(){{'
        f'const id=document.getElementById("profil-wahl").value||autoProfil,s=document.getElementById("phase-wahl"),l=jeProfil[id];'
        f'document.getElementById("phase-feld").hidden=!l;document.getElementById("kein-profil").hidden=!!l;'
        f'const alt=s.value;s.replaceChildren(new Option(keinePhase,""),...(l||[]).map(p=>new Option(p[1],p[0],false,p[0]===alt)))}};aktion({{profilPhasen:profilPhasen}})</script>')
    return f"""<div class="karte" id="richtwerte"><h3 style="margin-top:0">⚙ {T("klima.einstellung")}</h3>
<form method="post" action="/klima/einstellung">
{phase_felder}
<label>{T("klima.blatt")}</label><input type="number" name="blatt_abweichung" step="0.5" min="0" max="5" value="{abw:g}">
<div class="klein">{T("klima.blatt_hilfe")}</div>
<p><button>{T("knopf.speichern")}</button></p></form></div>"""


def klima_einstellung_speichern(form):
    wert = lambda k: form.get(k, [""])[0].strip()
    cfg = lade_config()
    profile = lade_profile()
    if wert("profil") and wert("profil") not in profile:
        raise ValueError(T("klima.fehler_phase"))
    neu = {**cfg, "profil": wert("profil"), "phase": wert("phase")}
    if wert("phase") and not grow_phase(neu, grow_profil(neu, profile)):
        raise ValueError(T("klima.fehler_phase"))
    cfg.update(profil=neu["profil"], phase=neu["phase"], klima_vergleich="klima_vergleich" in form,
               klima_warnen="klima_warnen" in form)
    try:
        abw = float(wert("blatt_abweichung").replace(",", ".") or 2)
    except ValueError:
        raise ValueError(T("klima.fehler_zahl")) from None
    if not 0 <= abw <= 5:
        raise ValueError(T("klima.fehler_blatt"))
    cfg["blatt_abweichung"] = abw
    speichere_config(cfg)
