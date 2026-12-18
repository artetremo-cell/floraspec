# Baustein von FloraSpec: Navigation – Menüleiste mit Untermenüs, Einstellungs-Zentrale (Seitenleiste, Startseite)
# und die Seite „Alle Sensoren“.
# Kein eigenständiges Modul: floraspec.py lädt alle Bausteine der Reihe nach in einen gemeinsamen
# Namensraum (wie früher die eine große Datei). Reihenfolge und Übersicht: bausteine/README.md
#
# Aufbau der Menüleiste (Dezember 2026, Wunsch: „wie bei großen Programmen mit vielen Einstellungen“):
#   🏠 Übersicht  – Alle Kameras ▸ Kamera ▸ Ansicht/Einstellungen/…, Alle Sensoren ▸ Sensor ▸ Ansicht/Einstellungen,
#                   Displays, Kalender, Gerätestatus, Übersicht anpassen
#   🌱 Durchgang  – alles zu den Pflanzen der gewählten Kamera, dazu die Durchgang-Einstellungen
#   ⚙ Einstellungen – Kategorien ▸ Themen (dieselbe Liste wie die Seitenleiste der Einstellungen)
#   Suche · ? Hilfe · Konto
# Maus: Darüberfahren öffnet Untermenüs, Klick führt zur Seite. Touch/Tastatur: der kleine Pfeil klappt auf.

# Einstellungen: (Kategorie, Symbol, Themen). Thema = (id, Symbol, Ort). Ort:
#   "k"        Thema auf der Einstellungsseite der Kamera  (/k/<id>/einstellungen#<thema>)
#   "s"        Thema auf der Seite für ganz FloraSpec       (/system#<thema>)
#   "k:/pfad"  eigene Seite unter der Kamera                (/k/<id>/pfad)
#   "/pfad"    eigene Seite für ganz FloraSpec
# Ein Thema darf in mehreren Kategorien stehen (z. B. Telegram unter Warnungen und Zugang) – es ist dieselbe Stelle.
EINST_KATEGORIEN = (
    ("kamera", "📷", (("frei", "📹", "k"), ("kamera", "📡", "k"), ("fotos", "📸", "k"), ("bild", "🎨", "k"),
                     ("livebild", "🔍", "k:/schaerfe"), ("puffer", "💾", "k"), ("aufbewahrung", "🗂", "k"),
                     ("firmware", "🔄", "k"), ("tauschen", "🔁", "k"), ("modus", "🌱", "k"), ("geraetestatus", "🩺", "/geraete"))),
    ("grow", "🌱", (("pflanzen", "🌱", "k"), ("licht", "💡", "k"), ("erkennung", "🔬", "k"), ("richtwerte", "🎯", "k"),
                   ("tracker", "🔎", "k"), ("abschluss", "📦", "k"), ("profile", "📚", "k:/profile"))),
    ("sensoren", "🌡", (("sensornamen", "🏷", "k"), ("boden", "🟫", "k"), ("abgleich", "🎚", "k"), ("anzeige", "📟", "k"),
                       ("display", "🖥", "s"), ("alle_sensoren", "📋", "/sensoren"))),
    ("warnungen", "⚠", (("warnungen", "⚠", "s"), ("telegram", "📨", "s"), ("brand", "🔥", "s"), ("speicher", "💽", "s"))),
    ("geraete", "🔌", (("kameraliste", "📷", "s"), ("usb", "🔌", "s"), ("kamera_wlan", "📡", "s"), ("verbund", "🔗", "s"),
                      ("display", "🖥", "s"), ("steckdosen", "🔌", "/steckdosen"), ("smarthome", "🏠", "/smarthome"), ("geraetestatus", "🩺", "/geraete"))),
    ("zugang", "👥", (("konten", "👥", "s"), ("netz", "📶", "s"), ("telegram", "📨", "s"), ("smarthome", "🏠", "/smarthome"))),
    ("aussehen", "🖌", (("darstellung", "🌓", "s"), ("hintergrund", "🖼", "s"))),
    ("wartung", "🛠", (("update", "⬆", "s"), ("protokoll", "📜", "s"), ("fehlerbericht", "🐞", "/fehlerbericht"),
                      ("dienst", "⏹", "s"), ("werksreset", "🧨", "s"))),
    ("module", "🧩", (("module", "🧩", "/module"),)),       # + Themen der Module (einhaengen.einst_thema_anmelden)
)
KACHEL_IDS = tuple(dict.fromkeys(th for _, _, themen in EINST_KATEGORIEN for th, _, _ in themen))
NUR_FREI = {"frei", "modus"}                                   # nur bei Freecam/Trackercam
NUR_GROW = {"fotos", "aufbewahrung", "tauschen", "pflanzen", "licht", "erkennung", "abschluss", "richtwerte"}
# alte Sprungmarken (Reiter der früheren Einstellungs- und System-Seite) → Thema
ALTE_ANKER = {"grow": "pflanzen", "kameras": "kameraliste", "zugang": "konten", "aussehen": "darstellung",
              "wartung": "update", "netzwerk": "netz", "sensor-namen": "sensornamen", "sensor-abgleich": "abgleich"}


def _kam_cfg(k):
    return mit_kamera(k, lade_config)


def nav_kamera(kam=None):
    """Kamera, auf die sich Kamera-Themen beziehen: die gewählte, sonst die erste (das Skript ersetzt sie im Browser
    durch die zuletzt besuchte)."""
    kams = list(KAMERAS.values())
    return kam or (kams[0] if kams else None)


def thema_ort_link(ort, th, basis):
    """(href, data-kam) – data-kam ist der Teil hinter /k/<id>, damit das Skript die zuletzt besuchte Kamera einsetzt."""
    if ort == "k":
        rel = f"/einstellungen#{th}"
    elif ort.startswith("k:"):
        rel = ort[2:]
    elif ort == "s":
        return f"/system#{th}", None
    else:
        return ort, None
    return basis + rel, rel


def thema_passt(th, modi):
    """modi: Menge der Modi der betroffenen Kamera(s) – {"frei"}, {"grow"} oder beide."""
    if th in NUR_FREI:
        return "frei" in modi
    if th in NUR_GROW:
        return "grow" in modi
    return True


def einst_kategorien(kam=None):
    """Sichtbare Kategorien mit Themen für das angemeldete Konto: [(kat, sym, [(th, sym, href, data_kam)])]."""
    k = nav_kamera(kam)
    if kam:
        modi = {"frei" if lade_config().get("modus") == "frei" else "grow"}
    else:
        modi = {"frei" if _kam_cfg(x).get("modus") == "frei" else "grow" for x in KAMERAS.values()} or {"grow"}
    system_seite = darf_pfad("GET", "/system") and bool(KAMERAS or lade_workspaces())
    ergebnis = []
    for kat, sym, themen in einst_kategorien_alle():
        liste = []
        for th, tsym, ort in themen:
            if ort.startswith("k") and not k:
                continue
            if not thema_passt(th, modi) or not thema_sichtbar(th):
                continue
            tk = k
            if not kam and (th in NUR_FREI or th in NUR_GROW):
                # ohne gewählte Kamera: die erste Kamera, zu deren Modus das Thema passt (Pflanzen nie bei einer Freecam)
                tk = next((x for x in [k] + list(KAMERAS.values()) if x and thema_passt(
                    th, {"frei" if _kam_cfg(x).get("modus") == "frei" else "grow"})), k)
            href, rel = thema_ort_link(ort, th, tk.basis if tk else "")
            if not darf_recht(link_recht(href)) or (ort == "s" and not system_seite):
                continue
            liste.append((th, tsym, href, None if kam else rel))
        if liste:
            ergebnis.append((kat, sym, liste))
    return ergebnis


def einst_themen(ort):
    """[(thema, symbol)] aller Themen mit diesem Ort ("k" oder "s"), ohne doppelte – für die Suche."""
    return list(dict.fromkeys((th, sym) for _, _, themen in einst_kategorien_alle() for th, sym, o in themen if o == ort))


def einst_kategorien_alle():
    """EINST_KATEGORIEN + angemeldete Themen (einhaengen.py); neue Kategorien kommen vor „Wartung“."""
    kats = [(k, s, list(t)) for k, s, t in EINST_KATEGORIEN]
    for z in EINST_ZUSATZ:
        kat = next((x for x in kats if x[0] == z["kat"]), None)
        if not kat:
            kat = (z["kat"], "🧩", [])
            kats.insert(next((i for i, x in enumerate(kats) if x[0] == "wartung"), len(kats)), kat)
        kat[2].append((z["thema"], z["symbol"], "s"))
    return kats


def _kam_attr(rel):
    return f' data-kam="{html.escape(rel)}"' if rel else ""


# ------------------------------------------------------------------ Sensoren (für Menü und Seite)
def sensoren_von(k, c=None, info=None):
    """Sensoren an einer Kamera: [{"art", "sym", "name", "anker", "kam"}] – ohne Messwerte (schnell, fürs Menü)."""
    c = c or _kam_cfg(k)
    info = info if info is not None else mit_kamera(k, kamera_info)
    liste = []
    if "temperatur" in info or "luftfeuchte" in info or c.get("klima_sensor_name") or c.get("sensor_ref"):
        liste.append({"art": "klima", "sym": "🌡", "name": c.get("klima_sensor_name") or T("display.sensor_klima"),
                      "anker": "sensornamen", "kam": k})
    if "boden_mv" in info or c.get("boden_sensor_name") or c.get("boden_trocken_mv"):
        liste.append({"art": "boden", "sym": "🟫", "name": c.get("boden_sensor_name") or T("display.sensor_boden"),
                      "anker": "boden", "kam": k})
    haupt = set(sensor_haupt(c).values())
    for s in sensor_liste(info):                  # weitere Sensoren (ab floraspec-17)
        if s["id"] not in haupt:
            art = sensor_art(s)
            liste.append({"art": art, "sym": "🟫" if art == "boden" else "🌡", "name": sensor_name(c, s),
                          "anker": "boden" if art == "boden" else "sensornamen", "kam": k, "sensor": s})
    if c.get("anzeige_an"):
        liste.append({"art": "anzeige", "sym": "📟", "name": T("anzeige.titel"), "anker": "anzeige", "kam": k})
    return liste


def alle_sensoren():
    return [s for k in KAMERAS.values() for s in sensoren_von(k)]


# ------------------------------------------------------------------ Menüleiste
def _a(href, text, an=False, rel=None, extra=""):
    return f'<a href="{html.escape(href)}"{_kam_attr(rel)}{" class=aktiv" if an else ""}{extra}>{text}</a>'


def _unter(kopf, eintraege):
    """Eintrag mit Untermenü: Darüberfahren öffnet es, der Pfeil klappt es per Klick/Touch auf."""
    if not eintraege:
        return kopf
    return (f'<div class="mi">{kopf}<button type="button" class="mi-auf" aria-label="{html.escape(T("nav.aufklappen"))}" '
            f'aria-expanded="false">›</button><div class="ml">{eintraege}</div></div>')


def _menue(name, kopf, eintraege, an=False, rechts=False):
    klasse = "mm-kopf aktiv" if an else "mm-kopf"
    if kopf.startswith("<a "):
        kopf = f'<a class="{klasse}" ' + kopf[3:]
    elif an:
        kopf = kopf.replace('class="mm-kopf"', f'class="{klasse}"', 1)
    return (f'<div class="mm{" rechts" if rechts else ""}" data-dd="{name}">{kopf}'
            f'<button type="button" class="mm-auf" aria-label="{html.escape(T("nav.aufklappen"))}" aria-expanded="false">▾</button>'
            f'<div class="ml">{eintraege}</div></div>')


def _darf(href):
    """Darf das Konto die Seite öffnen – und gehört sie zur gewählten Ansicht (einfach/erweitert)?"""
    pfad, _ = pfad_teilen(urllib.parse.urlsplit(href).path)
    return darf_recht(link_recht(href)) and seite_sichtbar(pfad)


# Hilfe zur gerade offenen Seite (im Menü „Hilfe“), je hervorgehobenem Menüpunkt
SEITEN_HILFE = {"start": "uebersicht", "tagebuch": "tagebuch", "klima": "klima", "grows": "grows", "alle": "alle",
                "einstellungen": "einstellungen", "system": "einstellungen", "konto": "konten", "kalender": "kalender",
                "geraete": "geraete", "sensoren": "klima"}


def menue_html(kam, aktiv):
    """Obere Leiste: Übersicht, Durchgang, Einstellungen (je mit Untermenüs), Suche, Hilfe, Konto."""
    e = html.escape
    kams = list(KAMERAS.values())
    k0 = nav_kamera(kam)
    basis = k0.basis if k0 else ""
    cfgs = {k.id: (lade_config() if k is kam else _kam_cfg(k)) for k in kams}
    ist_frei = lambda k: cfgs[k.id].get("modus") == "frei"
    teile = []

    # 1) Übersicht – Blöcke sind angemeldet (unten: menue_anmelden; Module über fs.menue)
    m = {"kam": kam, "aktiv": aktiv, "kams": kams, "cfgs": cfgs, "k0": k0}
    teile.append(_menue("uebersicht", _a("/", "🏠 " + T("nav.uebersicht_haupt")), menue_teile("uebersicht", m),
                        an=aktiv in ("alle", "workspaces", "sensoren", "display", "steckdosen", "kalender", "geraete") or aktiv.startswith(("m:", "w:"))))

    # 2) Durchgang – alles rund um die Pflanzen der gewählten Kamera
    if k0:
        frei = ist_frei(k0)
        rel = None if kam else ""
        r = lambda pfad: None if kam else pfad
        wechsel = "".join(_a(f"{k.basis}/", f'{kamera_symbol(k)} {e(cfgs[k.id]["name"])}', k is k0) for k in kams)
        eintraege = (_unter(f'<span class="mi-titel">{kamera_symbol(k0)} <b data-kam-name>{e(cfgs[k0.id]["name"])}</b></span>', wechsel)
                     if len(kams) > 1 else f'<div class="mi-titel">{kamera_symbol(k0)} <b>{e(cfgs[k0.id]["name"])}</b></div>')
        eintraege += _a(f"{basis}/", T("nav.uebersicht"), aktiv == "start", r("/"))
        c0 = cfgs[k0.id]
        if not frei:
            eintraege += (_a(f"{basis}/tagebuch", T("nav.tagebuch"), aktiv == "tagebuch", r("/tagebuch"))
                          + _a(f"{basis}/klima", T("nav.klima"), aktiv == "klima", r("/klima")))
        if substrat_aktiv(c0) and seite_sichtbar("/substrat"):
            eintraege += _a(f"{basis}/substrat", T("nav.substrat"), aktiv == "substrat", r("/substrat"))
        if not frei:
            eintraege += _a(f"{basis}/grows", T("nav.grows"), aktiv == "grows", r("/grows"))
        if seite_sichtbar("/profile"):
            eintraege += _a(f"{basis}/profile", T("nav.profile"), aktiv == "profile", r("/profile"))
        if not frei and darf("grow"):
            eintraege += "<hr>"
            if c0["grow_laeuft"]:
                eintraege += (_a(f"{basis}/umhaengen", "🔁 " + T("nav.umhaengen"), aktiv == "umhaengen", r("/umhaengen"))
                              + _a(f"{basis}/beschneiden", "✂️ " + T("nav.beschneiden"), aktiv == "beschneiden", r("/beschneiden"))
                              + _a(f"{basis}/ausrichten", "🎯 " + T("nav.markieren"), aktiv == "ausrichten", r("/ausrichten")))
            else:
                eintraege += _a(f"{basis}/einrichten", "🌱 " + T("nav.neuer_grow"), rel=r("/einrichten"))
        grow_kat = next((t for kk, _, t in einst_kategorien(kam) if kk == "grow"), [])
        if grow_kat:
            unter = "".join(_a(h, f'{s} {T("kachel." + th)}', rel=dk) for th, s, h, dk in grow_kat)
            eintraege += "<hr>" + _unter(_a(grow_kat[0][2], T("nav.grow_einstellungen"), rel=grow_kat[0][3]), unter)
        titel = T("nav.fotos") if frei else T("nav.grow")
        teile.append(_menue("grow", _a(f"{basis}/", titel, rel=r("/")), eintraege,
                            an=kam is not None and aktiv in ("start", "tagebuch", "klima", "substrat", "grows", "profile",
                                                            "umhaengen", "beschneiden", "ausrichten")))

    # 3) Einstellungen – Kategorien ▸ Themen
    system_da = darf_pfad("GET", "/system") and bool(KAMERAS or lade_workspaces())
    kats = einst_kategorien(kam) if darf_pfad("GET", "/system") or kam else []
    if kats:
        eintraege = _a("/system", "🧭 " + T("einst.start")) if system_da else ""
        for kat, sym, themen in kats:
            unter = "".join(_a(h, f'{s} {T("kachel." + th)}', rel=dk) for th, s, h, dk in themen)
            erstes = themen[0]
            eintraege += _unter(_a(erstes[2], f'{sym} {T("einst.kat." + kat)}', rel=erstes[3]), unter)
        start = "/system" if system_da else kats[0][2][0][2]
        teile.append(_menue("einstellungen", _a(start, "⚙ " + T("nav.einstellungen_haupt")), eintraege,
                            an=aktiv in ("einstellungen", "system", "update", "aenderungen", "schaerfe", "tracker")))

    # 4) Suche
    teile.append(f'<div class="suche"><input type="search" id="suche" autocomplete="off" placeholder="{e(T("suche.platzhalter"))}" '
                 f'aria-label="{e(T("suche.titel"))}"><div id="suche-liste" hidden></div></div>')

    # 5) Hilfe
    eintraege = menue_teile("hilfe", m)
    teile.append(_menue("hilfe", f'<span class="mm-kopf" tabindex="0">❔ {T("nav.hilfe_kurz")}</span>', eintraege,
                        an=aktiv in ("faq", "anleitungen"), rechts=True))

    # 6) Konto (rechts): Konto, Übersicht anpassen, Sprache, Hell/Dunkel, Abmelden
    ko = _konto.get() or {}
    eintraege = menue_teile("konto", m)
    eintraege += "<hr>"
    if len(sprachen()) > 1 and darf("system"):     # Sprache gilt für alle – Einstellung
        optionen = "".join(f'<option value="{e(c)}"{" selected" if c == SPRACHE["code"] else ""}>{e(n)}</option>'
                           for c, n in sprachen())
        eintraege += (f'<label class="dd-zeile">🌐 <select id="sprache" title="{T("kopf.sprache")}" '
                      f'onchange="spracheWechseln(this.value)">{optionen}</select></label>' + SPRACH_JS)
    eintraege += (f'<div class="dd-zeile">👁 {ansicht_schalter(_weiter_hier())}</div>'
                  f'<label class="dd-zeile">🌓 {thema_wahl()}</label>'
                  f'<form method="post" action="/abmelden" class="dd-zeile"><button class="dd-abmelden">'
                  f'🚪 {T("zugang.abmelden")}</button></form>')
    teile.append(_menue("konto", f'<a href="/konto">{avatar_html(ko, 22)} <span class="mm-name">{e(konto_name(ko))}</span></a>',
                        eintraege, an=aktiv == "konto", rechts=True))
    skript = (f'<script>(function(){{var b=localStorage.getItem("floraspec-kamera"),basen={json.dumps([x.basis for x in kams])};'
              + (f'localStorage.setItem("floraspec-kamera","{kam.basis}");' if kam else
                 'if(basen.indexOf(b)>=0)document.querySelectorAll("a[data-kam]").forEach(function(a){a.href=b+a.dataset.kam});')
              + MENUE_JS + '})()</script>' + suche_js())
    return '<nav>' + "".join(teile) + '</nav>' + skript



# ------------------------------------------------------------------ Menü-Blöcke (angemeldet, bausteine/einhaengen.py)
def _anpassen_kamera(m):
    """Kamera, deren Übersicht sich anordnen lässt (nicht in der einfachen Ansicht, nicht bei Freecams)."""
    if ansicht_einfach():
        return None             # die einfache Übersicht hat feste Karten (nichts anzuordnen)
    kam, kams, cfgs = m["kam"], m["kams"], m["cfgs"]
    return next((k for k in ([kam] if kam else []) + kams if k and cfgs[k.id].get("modus") != "frei"), None)


def _nav_kameras(m):
    e = html.escape
    kam, aktiv, kams, cfgs = m["kam"], m["aktiv"], m["kams"], m["cfgs"]
    kam_eintraege = _a("/", "🏠 " + T("nav.alle_kameras_alle"), aktiv == "alle")
    for k in kams:
        c = cfgs[k.id]
        unter = (_a(f"{k.basis}/", "👁 " + T("nav.ansicht"), k is kam and aktiv == "start")
                 + (_a(f"{k.basis}/einstellungen", "⚙ " + T("nav.einstellungen_kurz"), k is kam and aktiv == "einstellungen")
                    if _darf(f"{k.basis}/einstellungen") else "")
                 + (_a(f"{k.basis}/schaerfe", "🔍 " + T("nav.livebild_kurz"), k is kam and aktiv == "schaerfe")
                    if _darf(f"{k.basis}/schaerfe") else "")
                 + (_a(f"{k.basis}/klima", "🌡 " + T("nav.klima_kurz"), k is kam and aktiv == "klima")
                    if c.get("modus") != "frei" else "")
                 + (_a(f"/geraete#{k.id}", "🩺 " + T("nav.geraete_kurz")) if _darf("/geraete") and darf("kameras") else "")
                 + (_a(f"/kamera_verwalten?kamera={urllib.parse.quote(k.id)}", "🔀 " + T("zuordnen.kurz"))
                    if _darf("/kamera_verwalten") else ""))
        kam_eintraege += _unter(_a(f"{k.basis}/", f'{kamera_symbol(k)} {e(c["name"])}', k is kam), unter)
    if darf("kameras"):
        kam_eintraege += ("<hr>" + _a("/usb", T("nav.neue_kamera"))
                          + (_a("/usb?verwendung=tracker", "🪰 " + T("tracker.neue_trackercam"))
                             if kams and not ansicht_einfach() else ""))
    return _unter(_a("/", "📷 " + T("nav.alle_kameras"), aktiv == "alle"), kam_eintraege)


def _nav_sensoren(m):
    e = html.escape
    kams, cfgs = m["kams"], m["cfgs"]
    if not kams:
        return ""
    s_eintraege = _a("/sensoren", "📋 " + T("nav.alle_sensoren_alle"), m["aktiv"] == "sensoren")
    for s in alle_sensoren():
        k = s["kam"]
        ansicht = f"{k.basis}/" if cfgs[k.id].get("modus") == "frei" else f"{k.basis}/klima"   # Freecam: keine Klimaseite
        unter = (_a(ansicht, "👁 " + T("nav.ansicht"))
                 + (_a(f"{k.basis}/einstellungen#{s['anker']}", "⚙ " + T("nav.einstellungen_kurz"))
                    if _darf(f"{k.basis}/einstellungen") else ""))
        name = e(s["name"]) + (f' <span class="mi-neben">{e(cfgs[k.id]["name"])}</span>' if len(kams) > 1 else "")
        s_eintraege += _unter(_a(f"/sensoren#{e(k.id)}-{s['art']}", f'{s["sym"]} {name}'), unter)
    return _unter(_a("/sensoren", "🌡 " + T("nav.alle_sensoren"), m["aktiv"] == "sensoren"), s_eintraege)


def _nav_displays(m):
    if not _darf("/display"):
        return ""
    d_eintraege = _a("/display", "🖥 " + T("nav.alle_displays"), m["aktiv"] == "display") + "".join(
        _a(f"/display#display-{html.escape(d['id'])}", "🖥 " + html.escape(d["name"])) for d in lade_displays())
    return _unter(_a("/display", "🖥 " + T("nav.displays"), m["aktiv"] == "display"), d_eintraege)


def _nav_steckdosen(m):
    if not _darf("/steckdosen"):
        return ""
    e = html.escape
    st_eintraege = _a("/steckdosen", "🔌 " + T("nav.alle_steckdosen"), m["aktiv"] == "steckdosen") + "".join(
        _a(f"/steckdosen#steckdose-{e(d['id'])}", STECKDOSE_SYMBOL.get(d["aufgabe"], "🔌") + " " + e(d["name"]))
        for d in lade_steckdosen())
    return _unter(_a("/steckdosen", "🔌 " + T("nav.steckdosen"), m["aktiv"] == "steckdosen"), st_eintraege)


def _nav_anpassen(m):
    grow_kam = _anpassen_kamera(m)
    if grow_kam:
        return "<hr>" + _a(f"{grow_kam.basis}/?anpassen=1", "✏️ " + T("ub.menue"), rel=None if m["kam"] else "/?anpassen=1")
    if not m["kams"] and darf("kameras"):
        return "<hr>" + _a("/einrichten", T("nav.einrichten"))
    return ""


def _nav_hilfe(m):
    hilfe = SEITEN_HILFE.get(m["aktiv"])
    e = html.escape
    return ((f'<a href="#" onclick="hilfe({e(json.dumps(hilfe))});return false">📖 {T("nav.hilfe_seite")}</a>' if hilfe else "")
            + f'<a href="#" onclick="hilfe(\'index\');return false">{T("nav.hilfe")}</a>'
            + _a("/faq", T("nav.faq"), m["aktiv"] == "faq") + _a("/anleitungen", T("nav.anleitungen"), m["aktiv"] == "anleitungen"))


def _nav_hilfe_ende(m):
    return ("<hr>" + (_a("/fehlerbericht", T("fb.knopf")) if _darf("/fehlerbericht") else "")
            + _a("/zertifikat", "🔐 " + T("nav.zertifikat")))


def _nav_konto(m):
    eintraege = (_a("/konto", T("nav.konto"), m["aktiv"] == "konto")
                 + _a("/konto#telegram", "📨 " + T("nav.mein_telegram")))
    grow_kam = _anpassen_kamera(m)
    if grow_kam:
        eintraege += _a(f"{grow_kam.basis}/?anpassen=1", "✏️ " + T("ub.menue"), rel=None if m["kam"] else "/?anpassen=1")
    return eintraege


menue_anmelden("uebersicht", _nav_kameras, 100)
menue_anmelden("uebersicht", _nav_sensoren, 200)
menue_anmelden("uebersicht", _nav_displays, 300)
menue_anmelden("uebersicht", _nav_steckdosen, 400)
menue_anmelden("uebersicht", lambda m: _a("/kalender", T("nav.kalender"), m["aktiv"] == "kalender"), 500)
menue_anmelden("uebersicht", lambda m: _a("/geraete", T("nav.geraete"), m["aktiv"] == "geraete") if _darf("/geraete") else "", 800)
menue_anmelden("uebersicht", _nav_anpassen, 990)
menue_anmelden("hilfe", _nav_hilfe, 100)
menue_anmelden("hilfe", _nav_hilfe_ende, 990)
menue_anmelden("konto", _nav_konto, 100)


def _weiter_hier():
    """Adresse der gerade offenen Seite (für „zurück hierher“ nach dem Umschalten der Ansicht)."""
    return _seite_pfad.get() or "/"


# Menüs: Maus = Darüberfahren (CSS), Klick auf den Pfeil = auf-/zuklappen (Touch, Tastatur). Immer nur ein Hauptmenü offen,
# Klick daneben oder Esc schließt. Untermenüs, die rechts aus dem Fenster ragen würden, klappen nach links.
MENUE_JS = """var mms=document.querySelectorAll("nav .mm");
function zu(ausser){document.querySelectorAll("nav .offen").forEach(function(x){if(!ausser||!x.contains(ausser)){x.classList.remove("offen");
  var b=x.querySelector(":scope>button");if(b)b.setAttribute("aria-expanded","false")}})}
document.querySelectorAll("nav .mm-auf,nav .mi-auf").forEach(function(b){b.addEventListener("click",function(ev){ev.preventDefault();ev.stopPropagation();
  var p=b.parentNode,auf=!p.classList.contains("offen");zu(p);p.classList.toggle("offen",auf);b.setAttribute("aria-expanded",auf?"true":"false");
  if(auf)richten(p)})});
document.querySelectorAll("nav .mm>span.mm-kopf").forEach(function(s){s.addEventListener("click",function(){s.nextElementSibling.click()});
  s.addEventListener("keydown",function(ev){if(ev.key==="Enter"||ev.key===" "){ev.preventDefault();s.nextElementSibling.click()}})});
function richten(p){var l=p.querySelector(":scope>.ml");if(!l)return;
  if(p.classList.contains("mm")){if(innerWidth<=760){var o=Math.max(8,p.getBoundingClientRect().bottom+6);
    l.style.top=o+"px";l.style.maxHeight=(innerHeight-o-10)+"px"}else{l.style.top="";l.style.maxHeight=""}return}
  p.classList.remove("links");
  if(p.getBoundingClientRect().right+l.offsetWidth+8>innerWidth)p.classList.add("links")}
document.querySelectorAll("nav .mi").forEach(function(m){m.addEventListener("mouseenter",function(){richten(m)})});
mms.forEach(function(m){m.addEventListener("mouseenter",function(){if(!m.classList.contains("offen"))zu(m)})});
document.addEventListener("click",function(ev){if(!ev.target.closest("nav .mm"))zu()});
document.addEventListener("keydown",function(ev){if(ev.key==="Escape"){zu();var a=document.activeElement;if(a&&a.closest("nav"))a.blur()}});"""

NAV_CSS = """
nav{display:flex;gap:4px;flex-wrap:wrap;align-items:center;flex:1}
.mm,.mi{position:relative}
.mm{display:flex;align-items:center;border-radius:999px}
.mm-kopf{color:var(--kopf-link);text-decoration:none;padding:6px 4px 6px 12px;font-size:15px;white-space:nowrap;cursor:pointer;user-select:none;
 display:inline-flex;align-items:center;gap:6px}
.mm-auf{background:transparent;color:var(--kopf-link);border:0;padding:6px 10px 6px 3px;font-size:11px;cursor:pointer;border-radius:0 999px 999px 0}
.mm:hover,.mm.offen,.mm:focus-within{background:#ffffff1f} .mm:hover .mm-kopf,.mm.offen .mm-kopf,.mm:hover .mm-auf{color:#fff}
.mm-kopf.aktiv{color:#fff;font-weight:600} .mm:has(.mm-kopf.aktiv){background:#ffffff2e}
.mm.rechts{margin-left:auto} .mm.rechts~.mm.rechts{margin-left:0}
.ml{position:absolute;z-index:60;min-width:230px;background:var(--karte);color:var(--text);border-radius:12px;padding:6px;
 box-shadow:0 8px 28px var(--schatten),0 0 0 1px var(--linie);visibility:hidden;opacity:0;transition:opacity .12s,visibility 0s linear .28s}
.mm>.ml{top:100%;left:0;margin-top:6px} .mm.rechts>.ml{left:auto;right:0}
.mm>.ml::before{content:"";position:absolute;left:0;right:0;top:-10px;height:10px}
.mi>.ml{top:-7px;left:100%;margin-left:4px} .mi>.ml::before{content:"";position:absolute;top:0;bottom:0;left:-8px;width:8px}
.mi.links>.ml,.mm.rechts .mi>.ml{left:auto;right:100%;margin:0 4px 0 0} .mi.links>.ml::before,.mm.rechts .mi>.ml::before{left:auto;right:-8px}
@media(hover:hover){.mm:hover>.ml,.mi:hover>.ml{visibility:visible;opacity:1;transition-delay:0s}}
.mm.offen>.ml,.mi.offen>.ml,.mm:focus-within>.ml,.mi:focus-within>.ml{visibility:visible;opacity:1;transition-delay:0s}
.ml a,.dd-zeile,.mi-titel{display:flex;align-items:center;gap:8px;padding:8px 12px;border-radius:8px;color:var(--text);text-decoration:none;
 font-size:15px;white-space:nowrap;margin:0}
.mi-titel{color:var(--leise);font-size:13px;cursor:default} .mi-titel b{color:var(--text)}
.mi{display:flex;align-items:center;border-radius:8px} .mi>a,.mi>.mi-titel{flex:1}
.mi-auf{background:transparent;color:var(--leise);border:0;padding:4px 10px;font-size:16px;line-height:1;cursor:pointer;border-radius:8px}
.mi:hover,.mi.offen{background:var(--chip)} .mi-auf:hover{color:var(--text)}
.ml a:hover{background:var(--chip)} .ml a.aktiv{background:var(--chip);font-weight:600}
.mi-neben{color:var(--leise);font-size:12px}
.ml hr{border:0;border-top:1px solid var(--linie);margin:5px 4px}
.ml select{margin:0;flex:1;background:var(--feld);color:var(--text);border:1px solid var(--linie);border-radius:6px;padding:4px 6px}
.dd-abmelden{width:100%;text-align:left;background:transparent;color:var(--text);border:0;padding:0;font:inherit;cursor:pointer}
.dd-zeile:has(.dd-abmelden):hover{background:var(--chip)}
.mm-name{max-width:140px;overflow:hidden;text-overflow:ellipsis}
@media(max-width:760px){nav{flex-basis:100%;gap:2px} .mm>.ml{position:fixed;left:10px;right:10px;min-width:0;max-height:72vh;overflow:auto}
 .mm.rechts>.ml{left:10px;right:10px}
 .mi{flex-wrap:wrap} .mi>.ml{position:static;flex-basis:100%;margin:2px 0 4px 14px;box-shadow:none;border-left:2px solid var(--linie);
  border-radius:0 8px 8px 0;display:none;min-width:0} .mi.offen>.ml{display:block}
 .mi>.ml::before,.mm>.ml::before{display:none} .mm-name{display:none} .mm-kopf{padding-left:10px}}
"""


# ------------------------------------------------------------------ Einstellungs-Zentrale
def einst_rahmen(inhalt, meldung="", formular_ziel="", umleiten=None, standard_meldung=""):
    """Einstellungen mit Seitenleiste (Kategorien › Themen) wie in großen Programmen. Ohne Sprungmarke zeigt die Seite
    die Startseite mit allen Kategorien; mit #thema genau dieses Thema. Jedes Stück des Inhalts trägt
    data-bereich="<thema>". Themen, die auf einer anderen Seite liegen (Kamera ↔ ganz FloraSpec), sind normale Links.
    formular_ziel: Alle Felder der Formular-Themen gehören zu EINEM Formular (form="einst"), gespeichert wird mit der
    Leiste unten. umleiten: {alter Anker: neue Adresse}."""
    e = html.escape
    kam = _aktuell.get()
    kats = einst_kategorien(kam)
    kams = list(KAMERAS.values())
    # Seitenleiste
    leiste = ""
    if kams and kam:
        optionen = "".join(f'<option value="{e(k.basis)}"{" selected" if k is kam else ""}>{kamera_symbol(k)} {e(kamera_name(k))}</option>'
                           for k in kams)
        leiste += (f'<label class="el-kamera">{T("einst.kamera_wahl")}<select onchange="einstKamera(this.value)"'
                   f'{" disabled" if len(kams) < 2 else ""}>{optionen}</select></label>')
    leiste += f'<a class="el-start" href="#" data-thema="">🧭 {T("einst.start")}</a>'
    for kat, sym, themen in kats:
        leiste += (f'<div class="el-gruppe"><div class="el-titel">{sym} {T("einst.kat." + kat)}</div>'
                   + "".join(f'<a href="{e(h)}"{_kam_attr(dk)} data-thema="{th}" data-kat="{kat}">{s} {T("kachel." + th)}</a>'
                             for th, s, h, dk in themen) + '</div>')
    # Startseite: alle Kategorien als Kacheln
    kacheln = "".join(
        f'<div class="einst-kachel"><h3>{sym} {T("einst.kat." + kat)}</h3>'
        + "".join(f'<a href="{e(h)}"{_kam_attr(dk)}><b>{s} {T("kachel." + th)}</b><span class="klein">{T("kachel." + th + "_text")}</span></a>'
                  for th, s, h, dk in themen) + '</div>'
        for kat, sym, themen in kats)
    kam_text = f'{kamera_symbol(kam)} <b>{e(lade_config()["name"])}</b>' if kam else ""
    fuer = (f'<p class="klein" style="margin:0 0 12px">{T("einst.start_text", kamera=kam_text)}</p>'
            if kam else f'<p class="klein" style="margin:0 0 12px">{T("einst.start_text_global")}</p>')
    start = (f'<div data-bereich="_start"><div class="karte"><h2 style="margin:0 0 6px">⚙ {T("einst.titel")}{hilfe_knopf("einstellungen")}</h2>'
             f'{fuer}<p class="klein" style="margin:0">🔎 {T("einst.suche_tipp")}</p></div>'
             f'{ansicht_karte()}{standard_karte(standard_meldung) if kam and kamera_modus(kam) != "frei" else ""}'
             f'<div class="einst-kacheln">{kacheln}</div></div>')
    # Sprungmarke zu einem Thema, das es nur in der erweiterten Ansicht gibt: Hinweis „→ umschalten?“
    versteckt = sorted(NUR_ERWEITERT) if ansicht_einfach() else []
    versteckt_hinweis = ansicht_versteckt_hinweis(_seite_pfad.get() or "/system") if versteckt else ""
    speichern = ""
    if formular_ziel:
        speichern = (f'<div class="speichern-leiste" id="speichern-leiste"><form id="einst" method="post" action="{e(formular_ziel)}"></form>'
                     f'<span class="klein" id="geaendert" hidden>● {T("einst.geaendert")}</span>'
                     f'<button form="einst" type="submit">💾 {T("knopf.speichern")}</button></div>')
    meldung = (f'<div class="karte meldung-karte"><b>{e(meldung)}</b></div>' if meldung else "") + versteckt_hinweis
    kopf = (f'<div class="karte einst-kopf" id="einst-kopf" hidden><div class="klein" id="einst-pfad"></div>'
            f'<h2 style="margin:2px 0 0" id="einst-titel"></h2></div>')
    return f"""<div class="einst"><aside class="einst-leiste" id="einst-leiste">
<button type="button" class="el-auf" onclick="this.parentNode.classList.toggle('offen')">☰ <span id="el-aktuell">{T("einst.bereiche")}</span></button>
<div class="el-liste">{leiste}</div></aside>
<div class="einst-inhalt">{kopf}{meldung}{start}{inhalt}{speichern}</div></div>
<script>(function(){{
var versteckt={json.dumps(versteckt)},formular={json.dumps(list(FORM_BEREICHE))},umleiten={json.dumps(umleiten or {})},alt={json.dumps(ALTE_ANKER)},
kamName={js_wert(lade_config()["name"] if kam else "")};
var lokal={{}};document.querySelectorAll("[data-bereich]").forEach(function(x){{lokal[x.dataset.bereich]=1}});
function link(t){{return document.querySelector('#einst-leiste a[data-thema="'+CSS.escape(t)+'"]')}}
function themaVon(h){{
  if(!h)return "";if(alt[h])h=alt[h];if(lokal[h])return h;
  var el=document.getElementById(h)||document.querySelector('[name="'+CSS.escape(h)+'"]'),b=el&&el.closest("[data-bereich]");
  if(b)return b.dataset.bereich==="_start"?"":b.dataset.bereich;
  var l=link(h);if(l&&l.pathname!==location.pathname){{location.replace(l.href);return null}}
  return "";
}}
window.einstKamera=function(basis){{var h=location.hash.slice(1),l=link(alt[h]||h);
  location.href=basis+"/einstellungen"+(l&&l.getAttribute("href").indexOf("/k/")===0&&l.getAttribute("href").indexOf("/einstellungen#")>0?location.hash:"")}};
function zeigen(){{
  var h=decodeURIComponent(location.hash.slice(1));
  if(umleiten[h]){{location.replace(umleiten[h]);return}}
  var t=themaVon(h);if(t===null)return;
  var vh=document.getElementById("ansicht-versteckt");if(vh){{var nur=versteckt.indexOf(alt[h]||h)>=0;vh.hidden=!nur;
    if(nur)vh.querySelector("[name=weiter]").value=location.pathname+location.hash}}
  document.querySelectorAll("[data-bereich]").forEach(function(x){{x.hidden=x.dataset.bereich!==(t||"_start")}});
  document.querySelectorAll("#einst-leiste a[data-thema]").forEach(function(a){{a.classList.toggle("aktiv",a.dataset.thema===t)}});
  var l=t&&link(t),kopf=document.getElementById("einst-kopf");kopf.hidden=!t;
  if(l){{var g=l.closest(".el-gruppe"),kat=g?g.querySelector(".el-titel").textContent:"";
    document.getElementById("einst-pfad").textContent={json.dumps(T("einst.titel"))}+" › "+kat
      +(kamName&&l.pathname===location.pathname?" · "+kamName:"");
    document.getElementById("einst-titel").textContent=l.textContent;document.getElementById("el-aktuell").textContent=l.textContent}}
  else document.getElementById("el-aktuell").textContent={json.dumps(T("einst.bereiche"))};
  document.getElementById("einst-leiste").classList.remove("offen");
  var la=document.querySelector("#einst-leiste a.aktiv"),lc=document.getElementById("einst-leiste");
  if(la&&lc.scrollHeight>lc.clientHeight){{var r=la.getBoundingClientRect(),q=lc.getBoundingClientRect();
    if(r.top<q.top||r.bottom>q.bottom)lc.scrollTop+=r.top-q.top-q.height/3}}
  var s=document.getElementById("speichern-leiste");if(s)s.hidden=formular.indexOf(t)<0;
  var ziel=null;
  if(h&&h!==t&&!alt[h])ziel=document.getElementById(h)||document.querySelector('[name="'+CSS.escape(h)+'"]');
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


EINST_CSS = """
.einst{display:grid;grid-template-columns:250px minmax(0,1fr);gap:20px;align-items:start}
.einst-inhalt{display:grid;grid-template-columns:minmax(0,1fr);gap:20px} .einst-inhalt>[data-bereich]{display:grid;gap:20px}
.einst-inhalt>[hidden]{display:none!important}
.einst-leiste{position:sticky;top:12px;background:var(--karte);border-radius:14px;padding:10px;box-shadow:0 1px 3px var(--schatten);
 max-height:calc(100vh - 24px);overflow:auto;box-sizing:border-box}
.el-auf{display:none;width:100%;text-align:left;background:var(--chip);color:var(--text);font-weight:600}
.el-liste a{display:block;padding:6px 10px;border-radius:8px;color:var(--text);text-decoration:none;font-size:14px}
.el-liste a:hover{background:var(--chip)} .el-liste a.aktiv{background:var(--akzent);color:#fff;font-weight:600}
.el-titel{font-size:12px;font-weight:700;color:var(--leise);text-transform:uppercase;letter-spacing:.4px;padding:12px 10px 3px}
.el-start{font-weight:600}
.el-kamera{display:block;font-size:12px;color:var(--leise);margin:0 4px 8px} .el-kamera select{width:100%;margin-top:3px}
.einst-kacheln{display:grid;grid-template-columns:repeat(auto-fill,minmax(250px,1fr));gap:14px}
.einst-kachel{background:var(--karte);border-radius:14px;padding:14px 16px;box-shadow:0 1px 3px var(--schatten)}
.einst-kachel h3{margin:0 0 8px;font-size:17px}
.einst-kachel a{display:block;padding:6px 8px;margin:0 -8px;border-radius:8px;color:var(--text);text-decoration:none}
.einst-kachel a:hover{background:var(--chip)} .einst-kachel a b{display:block;font-weight:600;font-size:14px}
.einst-kopf{padding:12px 20px}
@media(max-width:860px){.einst{grid-template-columns:minmax(0,1fr)} .einst-leiste{position:static;max-height:none}
 .el-auf{display:block} .einst-leiste:not(.offen) .el-liste{display:none} .el-liste{margin-top:8px}}
"""


def zurueck_einstellungen(teil):
    """Formulare einer Karte, die eigentlich auf einer anderen Seite steht (Klima): nach dem Speichern zurück zu den
    Einstellungen statt zur Klima-Seite."""
    return re.sub(r'(<form\b[^>]*method="post"[^>]*>)', r'\1<input type="hidden" name="zurueck" value="einstellungen">', teil)


def sensor_leer_karte(art):
    return (f'<div class="karte"><h3 style="margin-top:0">{T("kachel." + art)}</h3><p>{T("sensor.keiner_" + art)}</p>'
            f'<p class="klein">{T("sensor.keiner_hilfe")}</p></div>')


def sensoren_themen(c):
    """Sensor-Themen auf der Einstellungsseite der Kamera – dieselben Karten wie auf der Klima-Seite."""
    z = zurueck_einstellungen
    return (thema("sensornamen", z(sensor_namen_karte(c)) or sensor_leer_karte("sensornamen"))
            + thema("boden", z(boden_karte(c)) or sensor_leer_karte("boden"))
            + thema("abgleich", z(sensor_abgleich_karte(c)) or sensor_leer_karte("abgleich"))
            + thema("anzeige", anzeige_karte()))


# ------------------------------------------------------------------ Darstellung (Hell/Dunkel, Sprache, Übersicht anpassen)
def darstellung_karte():
    e = html.escape
    sprache = ""
    if len(sprachen()) > 1 and darf("system"):
        optionen = "".join(f'<option value="{e(c)}"{" selected" if c == SPRACHE["code"] else ""}>{e(n)}</option>'
                           for c, n in sprachen())
        sprache = (f'<label>🌐 {T("kopf.sprache")}</label><select onchange="spracheWechseln(this.value)">{optionen}</select>'
                   f'<div class="klein">{T("darstellung.sprache_hilfe")}</div>' + SPRACH_JS)
    thema_ = (f'<label>🌓 {T("kopf.darstellung")}</label>'
              + thema_wahl().replace('id="thema"', 'id="thema-einst"')
              + f'<div class="klein">{T("darstellung.thema_hilfe")}</div>'
              '<script>var te=document.getElementById("thema-einst");if(te)te.value=document.documentElement.dataset.thema</script>')
    anpassen = "".join(
        f'<a href="{k.basis}/?anpassen=1"><button type="button">✏️ {e(kamera_name(k))}</button></a> '
        for k in KAMERAS.values() if _kam_cfg(k).get("modus") != "frei") if not ansicht_einfach() else ""
    ub = (f'<h4 style="margin:18px 0 4px">✏️ {T("ub.menue")}</h4><p class="klein">{T("darstellung.ub_hilfe")}</p>'
          f'<p style="display:flex;gap:8px;flex-wrap:wrap">{anpassen}</p>') if anpassen else ""
    ansicht = (f'<label>👁 {T("ansicht.titel")}</label>{ansicht_schalter("/system#darstellung")}'
               f'<div class="klein">{T("ansicht.text")} {T("ansicht.bleibt")}</div>')
    return (f'<div class="karte"><h3 style="margin-top:0">🌓 {T("kachel.darstellung")}</h3>{ansicht}{thema_}{sprache}{ub}</div>')


# ------------------------------------------------------------------ Seite „Alle Sensoren“
def seite_sensoren():
    """Alle Sensoren aller Kameras mit aktuellem Wert, Name, Pflanze und Links zu Ansicht und Einstellungen; dazu die Displays."""
    e = html.escape
    zahl = lambda v, k=1: f"{v:.{k}f}".replace(".", "," if SPRACHE["code"] == "de" else ".")
    karten = []
    for k in KAMERAS.values():
        token = _aktuell.set(k)
        try:
            c = lade_config()
            info = kamera_info()
            sens = sensoren_von(k, c, info)
            if not sens:
                continue
            einst = darf("einstellungen")
            zeilen = ""
            for s in sens:
                pflanze = ""
                if s.get("sensor"):                     # weiterer Sensor: Wert wie auf der Klima-Seite
                    wert = sensor_werte_text(c, s["sensor"])
                    zeit = info.get("zeit", "")
                    pflanze = sensor_rolle_text(c, s["sensor"], sensor_liste(info))
                elif s["art"] == "klima":
                    t, h = info.get("temperatur"), info.get("luftfeuchte")
                    if t is not None and h is not None:
                        t, h = sensor_abgleich(c, t, h)
                        wert = f'<b>{zahl(t)} °C</b> · <b>{zahl(h, 0)} %</b>'
                    else:
                        wert = "–"
                    zeit = info.get("zeit") if t is not None else ""
                    nr = sensor_pflanze(c, "klima")
                    pflanze = klima_fuer_text(c, nr)
                elif s["art"] == "boden":
                    liste = lade_boden()
                    mv = info.get("boden_mv") if info.get("boden_da") else (liste[-1]["mv"] if liste else None)
                    zeit = info.get("zeit") if info.get("boden_da") else (liste[-1]["zeit"] if liste else "")
                    p = boden_prozent(c, mv)
                    wert = ("–" if mv is None else f'<b>{p:.0f} %</b> <span class="klein">({mv} mV)</span>' if p is not None
                            else f'<b>{mv} mV</b> <span class="klein">{T("sensoren.nicht_eingemessen")}</span>')
                    nr = sensor_pflanze(c, "boden")
                    pflanze = (c["pflanzen"][nr - 1].get("name") or T("pflanze.standardname", nr=nr)) if nr else "–"
                else:
                    z = anzeige_zustand().get("zuletzt") or {}
                    wert = (f'<b>{zahl(z["temp"])} °C</b> · <b>{zahl(z["rlf"], 0)} %</b>' if "temp" in z and "rlf" in z else "–")
                    zeit = z.get("zeit", "")
                    pflanze = "–"
                ansicht = f"{k.basis}/" if c.get("modus") == "frei" else f"{k.basis}/klima"
                links = f'<a href="{ansicht}">👁 {T("nav.ansicht")}</a>'
                if einst:
                    links += f' · <a href="{k.basis}/einstellungen#{s["anker"]}">⚙ {T("nav.einstellungen_kurz")}</a>'
                zeilen += (f'<tr id="{e(k.id)}-{e(s["sensor"]["id"]) if s.get("sensor") else s["art"]}"><td><b>{s["sym"]} {e(s["name"])}</b>'
                           f'<div class="klein">{T("sensoren.art_" + s["art"])}</div></td>'
                           f'<td>{wert}<div class="klein">{e(datum_zeit_kurz(zeit)) if zeit else ""}</div></td>'
                           f'<td>{e(pflanze)}</td><td style="white-space:nowrap">{links}</td></tr>')
            karten.append(f'<div class="karte"><h3 style="margin-top:0">{kamera_symbol(k)} {e(c["name"])}</h3>'
                          f'<div style="overflow-x:auto"><table class="links"><tr><th>{T("sensoren.sensor")}</th>'
                          f'<th>{T("sensoren.wert")}</th><th>{T("sensor.pflanze")}</th><th></th></tr>{zeilen}</table></div></div>')
        finally:
            _aktuell.reset(token)
    if not karten:
        karten.append(f'<div class="karte"><p>{T("sensoren.keine")}</p><p class="klein">{T("sensor.keiner_hilfe")}</p></div>')
    displays = lade_displays()
    if displays and darf_pfad("GET", "/display"):
        zeilen = ""
        for d in displays:
            st = DISPLAY_STATUS.get(d["id"], {})
            zustand_ = (T("display.aus") if not d.get("an", True)
                        else "✅ " + T("display.ok", zeit=e(_display_zeit(datetime.fromtimestamp(st["zeit"])))) if st.get("ok")
                        else "⚠ " + e(st.get("fehler") or "?") if st.get("ok") is False else T("display.noch_nicht"))
            namen = ", ".join(e(kamera_name(KAMERAS[i])) for i in d.get("kameras") or [] if i in KAMERAS) or "–"
            zeilen += (f'<tr><td><b>🖥 {e(d["name"])}</b></td><td>{zustand_}</td><td>{namen}</td>'
                       f'<td><a href="/display#display-{e(d["id"])}">⚙ {T("nav.einstellungen_kurz")}</a></td></tr>')
        karten.append(f'<div class="karte"><h3 style="margin-top:0">🖥 {T("nav.displays")}</h3><div style="overflow-x:auto">'
                      f'<table class="links"><tr><th>{T("sensoren.display")}</th><th>{T("sensoren.zustand")}</th>'
                      f'<th>{T("display.kameras")}</th><th></th></tr>{zeilen}</table></div></div>')
    kopf = (f'<div class="karte"><h2 style="margin:0 0 6px">🌡 {T("nav.alle_sensoren")}{hilfe_knopf("klima")}</h2>'
            f'<p class="klein" style="margin:0">{T("sensoren.text")}</p></div>')
    return seite(T("nav.alle_sensoren"), kopf + "".join(karten), nachladen=True, aktiv="sensoren")


# Adressen (bausteine/einhaengen.py)
route("GET", "/sensoren", lambda a: seite_sensoren(), ALLE)
