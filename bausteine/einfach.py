# Baustein von FloraSpec: Einfache Übersicht – je Pflanze eine Karte mit Foto, Ampeln und „Was ist zu tun?“.
# Kein eigenständiges Modul: floraspec.py lädt alle Bausteine der Reihe nach in einen gemeinsamen
# Namensraum (wie früher die eine große Datei). Reihenfolge und Übersicht: bausteine/README.md
#
# Nur Darstellung: Die Ampeln rechnet floraspec_kern/ampel.py (auch für Display und App), dieser Baustein sammelt
# die Messwerte einer Kamera ein, ruft den Kern auf und zeichnet die Karten. Antippen (Handy) bzw. Klick öffnet je
# Ampel den Verlauf der letzten Tage als farbiges Band; der VPD-Wert steht im Tooltip (PC) und im geöffneten Teil.
EINFACH_KLIMA_STUNDEN = 6           # Klima-/Bodenwert älter: Ampel grau („alter Wert“)
BODEN_SCHAETZUNG = (2200, 900)      # trocken/nass in mV für nicht eingemessene kapazitive Sensoren (typisch an der Kamera)
BODEN_ZIEL = (30.0, 80.0)           # Bodenfeuchte in %, die als „passt“ gilt (Profile haben dafür keinen Richtwert)
BAND_TAGE = 7                       # Verlauf: so viele Tage
BAND_STUNDEN = 3                    # … in Abschnitten zu so vielen Stunden (Klima, Boden)
AMPEL_FARBE = {"gruen": "var(--plus)", "gelb": "var(--warnung)", "rot": "var(--gefahr)", "grau": "var(--leise)"}
AMPEL_REIHE = ("zuwachs", "gelb", "temp", "rlf", "vpd", "boden", "licht", "technik")


def boden_schaetzung(c, mv):
    """(Prozent, geschätzt?) – eingemessen genau, sonst mit typischen Werten eines kapazitiven Sensors."""
    p = boden_prozent(c, mv)
    if p is not None or mv is None:
        return p, False
    tr, na = BODEN_SCHAETZUNG
    return max(0.0, min(100.0, (tr - mv) / (tr - na) * 100)), True


def _frisch(zeit, stunden=EINFACH_KLIMA_STUNDEN):
    try:
        return datetime.now() - datetime.fromisoformat(zeit) <= timedelta(hours=stunden)
    except (TypeError, ValueError):
        return False


def _klima_fuer(liste, nr):
    """Klimawerte, die für Pflanze nr gelten: eigene, sonst die für den ganzen Grow (pflanze 0), sonst alle. Ein
    alter eigener Wert (z. B. einmal von Hand eingetragen) verdeckt keine frischen Werte des ganzen Grows."""
    eigene = [x for x in liste if x.get("pflanze") == nr]
    grow = [x for x in liste if not x.get("pflanze")]
    if eigene and (_frisch(eigene[-1]["zeit"]) or not (grow and _frisch(grow[-1]["zeit"]))):
        return eigene
    return grow or eigene or liste


def _klima_ziele(c, zeit, profil, phase):
    """Richtwerte zum Zeitpunkt (Tag/Nacht) – ohne Vergleich (z. B. draußen) für die Temperatur wenigstens die
    Kälte-/Hitzegrenze des Profils. Wie klima_ziel(), aber mit schon ermittelter Phase: das Farbband fragt das für
    jeden Messpunkt (Tausende), klima_ziel() würde jedes Mal alle Profile von der Platte laden."""
    ziel = phase if c.get("klima_vergleich", True) else None
    if ziel and ziel.get("nacht"):
        try:
            zp = datetime.fromisoformat(zeit) if isinstance(zeit, str) else (zeit or datetime.now())
        except ValueError:
            zp = datetime.now()
        if klima_tageszeit(c, zp) == "nacht":
            ziel = {**ziel, **ziel["nacht"]}
    if ziel:
        return {"temp": ziel["temp"], "rlf": ziel["rlf"], "vpd": ziel["vpd"]}
    if profil and profil.get("kaelte") is not None and profil.get("hitze") is not None:
        return {"temp": (profil["kaelte"], profil["hitze"]), "rlf": None, "vpd": None}
    return {"temp": None, "rlf": None, "vpd": None}


def _band(punkte, stufe_von, tage=BAND_TAGE, stunden=BAND_STUNDEN):
    """punkte: [(zeit-Text, …)]. Je Abschnitt die schlechteste Stufe – [(Beginn, Stufe)], fehlende Abschnitte grau."""
    ende = datetime.now()
    beginn = (ende - timedelta(days=tage)).replace(minute=0, second=0, microsecond=0)
    beginn -= timedelta(hours=beginn.hour % stunden)
    n = int((ende - beginn).total_seconds() // (stunden * 3600)) + 1
    stufen = ["grau"] * n
    for p in punkte:
        try:
            i = int((datetime.fromisoformat(p[0]) - beginn).total_seconds() // (stunden * 3600))
        except ValueError:
            continue
        if 0 <= i < n:
            s = stufe_von(p)
            if ampel_kern.SCHWERE[s] > ampel_kern.SCHWERE[stufen[i]]:
                stufen[i] = s
    return [(beginn + timedelta(hours=i * stunden), s) for i, s in enumerate(stufen)]


def _band_tage(werte, tage=BAND_TAGE):
    """werte: {Tag (ISO): Stufe} → [(Beginn, Stufe)] je Tag, fehlende grau."""
    heute = date.today()
    return [(datetime.combine(heute - timedelta(days=i), datetime.min.time()),
             werte.get((heute - timedelta(days=i)).isoformat(), "grau")) for i in range(tage - 1, -1, -1)]


def _boden_band_punkte(c, boden_liste, ziel):
    """[(zeit, Prozent, Stufe)] fürs Farbband – nass wird wie in der Ampel erst nach BODEN_NASS_STD am Stück
    gelb/rot, damit nicht jedes Gießen als roter Streifen erscheint."""
    jetzt = datetime.now()
    seit = (jetzt - timedelta(days=BAND_TAGE, hours=ampel_kern.BODEN_NASS_STD)).isoformat()
    band_ab = (jetzt - timedelta(days=BAND_TAGE)).isoformat()
    erg, nass_seit = [], None
    for x in boden_liste:
        if x["zeit"] < seit:
            continue
        pz = boden_schaetzung(c, x["mv"])[0]
        stufe, zeichen = ampel_kern.bereich_stufe(pz, ziel)
        zp = datetime.fromisoformat(x["zeit"])
        if zeichen == ampel_kern.HOCH:
            nass_seit = nass_seit or zp
            if zp - nass_seit < timedelta(hours=ampel_kern.BODEN_NASS_STD):
                stufe = "gruen"
        else:
            nass_seit = None
        if x["zeit"] >= band_ab:
            erg.append((x["zeit"], pz, stufe))
    return erg


def kamera_ampeln(c, messungen=None, kam=None):
    """Ampeln aller Pflanzen der aktuellen Kamera: [{"nr", "name", "ampeln": [ampel, …], "tun": [Schlüssel],
    "stufe"}]. Jede Ampel bekommt zusätzlich "zahl" (sichtbarer Wert oder None), "titel" (Tooltip), "band"
    (Verlauf) und "richtwert" (Text)."""
    messungen = messungen if messungen is not None else lese_messungen()
    korrigiere(messungen)
    gezaehlt = [m for m in messungen if m["zaehlt"]]
    seit = gezaehlt[0]["zeit"] if gezaehlt else None
    profil = grow_profil(c)
    phase = grow_phase(c, profil)
    ruht = ampel_kern.phase_ruht(phase)
    still = float(c.get("stillstand_prozent", STANDARD["stillstand_prozent"])) or ampel_kern.STILLSTAND_PROZENT
    z1 = lambda v: zahl_text(v, 1)

    # gemeinsam für alle Pflanzen: gelbe Blätter, Licht, Technik
    gelb_werte = [(m["zeit"], float(m["gelb_prozent"])) for m in gezaehlt if m.get("gelb_prozent")]
    gelb = ampel_kern.blatt_ampel("gelb", letzte_tage(gelb_werte))
    tage_gelb = {}
    for z, w in gelb_werte:
        tage_gelb.setdefault(z[:10], []).append(w)
    med = {t: statistics.median(v) for t, v in tage_gelb.items()}
    band_gelb, vor = {}, None
    for t in sorted(med):
        band_gelb[t] = ("rot" if vor is not None and med[t] - vor > ampel_kern.BLATT_SCHLEICHEND_PP
                        else "gelb" if med[t] >= 1.0 and (vor is None or abs(med[t] - vor) <= ampel_kern.BLATT_SCHLEICHEND_PP)
                        else "gruen")
        vor = med[t]
    gelb.update(band=_band_tage(band_gelb), zahl=None,
                titel=T("einfach.gelb_titel", prozent=z1(gelb["wert"])) if gelb.get("wert") is not None else "")

    offen = offene_warnungen()
    licht_warn = [w for w in offen if w["art"] in ("licht_aus", "licht_morgen")]
    if licht_warn:
        licht = ampel_kern.status_ampel("licht", "fehler", "licht_aus", "licht_aus")
    else:
        st = licht_stunden(c)               # nur mit Lichtplan: Tageslicht lässt sich nicht verlängern
        if phase and phase.get("licht") and st is not None:
            licht = ampel_kern.bereich_ampel("licht", [(datetime.now() - timedelta(hours=1), st), (datetime.now(), st)],
                                             tuple(phase["licht"]))
            licht["richtwert"] = T("einfach.richtwert", von=z1(phase["licht"][0]), bis=z1(phase["licht"][1]), einheit="h")
        else:
            licht = ampel_kern.status_ampel("licht", "ok", "nach_plan" if st is not None else "tageslicht")
        licht["titel"] = licht_text(c)
    licht_tage = {}
    for w in lade_warnungen()["liste"]:
        if w["art"] in ("licht_aus", "licht_morgen"):
            licht_tage[w["zeit"][:10]] = "rot"
    licht["band"] = _band_tage({t: licht_tage.get(t, "gruen") for t in {m["zeit"][:10] for m in messungen}} | licht_tage)
    licht["zahl"] = None

    ausfall = kamera_ausfall()
    if ausfall:
        technik = ampel_kern.status_ampel("technik", "fehler", "kamera_weg", "kamera_weg")
    else:
        technik = ampel_kern.status_ampel("technik", "ok")
        if zustand("sensor_still_gewarnt"):         # siehe sensor_still_pruefen()
            technik = ampel_kern.status_ampel("technik", "warnung", "sensor_still", "sensor_still")
    technik.update(band=None, zahl=None, titel="")

    # Klima: je Pflanze die passenden Werte (eigener Sensor oder ganzer Grow)
    klima_alle = lade_klima()
    boden_liste = lade_boden()
    boden_nr = sensor_pflanze(c, "boden")
    erg = []
    for i, p in enumerate(c["pflanzen"]):
        nr = i + 1
        amp = []
        # Wachstum (Zuwachs, mit Beschnitt-Ausgleich)
        tage = tageswerte(messungen, pflanzen_wert(i), pflanzen_faktor(i)) if len(c["pflanzen"]) > 1 else tageswerte(messungen)
        zw = ampel_kern.zuwachs_ampel(tage, seit, ruhephase=ruht, stillstand=still)
        band = {}
        for t in tage:
            w = t["wachstum"]
            if w is None:
                continue
            s = "gruen" if w >= still else "gelb" if w > -ampel_kern.VERLUST_PROZENT else "rot"
            if ruht and s != "gruen":
                s = "gruen" if s == "gelb" else "gelb"
            band[t["tag"]] = s
        zw.update(band=_band_tage(band), zahl=None,
                  titel=T("einfach.zuwachs_titel", prozent=z1(zw["wert"])) if zw.get("wert") is not None else "")
        if ruht and phase:
            zw["richtwert"] = T("einfach.ruhephase", phase=phase["name"])
        amp.append(zw)
        amp.append(gelb)
        # Klima
        kl = _klima_fuer(klima_alle, nr)
        letzt = kl[-1] if kl else None
        ziele = _klima_ziele(c, letzt["zeit"] if letzt else None, profil, phase)
        frisch = letzt and _frisch(letzt["zeit"])
        grenze = (datetime.now() - timedelta(hours=EINFACH_KLIMA_STUNDEN)).isoformat()
        jung = [x for x in kl if x["zeit"] >= grenze]
        abw = c.get("blatt_abweichung", 2.0)
        for art in ("temp", "rlf", "vpd"):
            wert = (lambda x: vpd_berechnen(x["temp"], x["rlf"], abw)) if art == "vpd" else (lambda x, a=art: x[a])
            if not letzt:
                a = ampel_kern.ampel("bereich", art, "grau", "–", "kein_wert")
            elif not frisch:
                a = ampel_kern.ampel("bereich", art, "grau", "–", "alt", wert=wert(letzt))
            else:
                a = ampel_kern.bereich_ampel(art, [(x["zeit"], wert(x)) for x in jung], ziele[art])
            einheit = {"temp": "°C", "rlf": "%", "vpd": "kPa"}[art]
            nk = {"temp": 1, "rlf": 0, "vpd": 2}[art]
            v = a.get("wert")
            a["zahl"] = None if v is None or art == "vpd" else f"{zahl_text(v, nk)} {einheit}"
            a["titel"] = f"{T('ampel.label.' + art)}: {zahl_text(v, nk)} {einheit}" if v is not None else ""
            if ziele[art]:
                a["richtwert"] = T("einfach.richtwert", von=zahl_text(ziele[art][0], nk), bis=zahl_text(ziele[art][1], nk),
                                   einheit=einheit)
            punkte = [(x["zeit"], wert(x)) for x in kl if x["zeit"] >= (datetime.now() - timedelta(days=BAND_TAGE)).isoformat()]
            a["band"] = _band(punkte, lambda pkt, art=art: ampel_kern.bereich_stufe(
                pkt[1], _klima_ziele(c, pkt[0], profil, phase)[art])[0]) if punkte else None
            amp.append(a)
        # Boden (nur mit Sensor, der für diese Pflanze oder den ganzen Grow gilt)
        if boden_liste and boden_nr in (0, nr):
            b = boden_liste[-1]
            pz, geschaetzt = boden_schaetzung(c, b["mv"])
            ziel_b = (float(c.get("boden_warn_prozent") or 25) if c.get("boden_warnen") else BODEN_ZIEL[0], BODEN_ZIEL[1])
            if not _frisch(b["zeit"]):
                a = ampel_kern.ampel("bereich", "boden", "grau", "–", "alt", wert=pz)
            else:
                # genug Verlauf für die 48-Std.-Regel (zu nass zählt erst nach BODEN_NASS_STD am Stück)
                boden_seit = (datetime.now() - timedelta(hours=ampel_kern.BODEN_NASS_STD + 24)).isoformat()
                reihe = [(x["zeit"], boden_schaetzung(c, x["mv"])[0]) for x in boden_liste if x["zeit"] >= boden_seit]
                a = ampel_kern.bereich_ampel("boden", reihe, ziel_b)
            a["zahl"] = None if pz is None else ("≈ " if geschaetzt else "") + f"{pz:.0f} %"
            a["titel"] = a["zahl"] or ""
            a["richtwert"] = T("einfach.richtwert", von=f"{ziel_b[0]:.0f}", bis=f"{ziel_b[1]:.0f}", einheit="%")
            if geschaetzt:
                a["richtwert"] += " · " + T("einfach.boden_schaetzung")
            punkte = _boden_band_punkte(c, boden_liste, ziel_b)
            a["band"] = _band(punkte, lambda pkt: pkt[2]) if punkte else None
            amp.append(a)
        amp.append(licht)
        amp.append(technik)
        erg.append({"nr": nr, "name": p.get("name") or T("pflanze.standardname", nr=nr), "art": sorte_text(p),
                    "ampeln": amp, "tun": ampel_kern.was_tun(amp), "stufe": ampel_kern.gesamt_stufe(amp)})
    return erg


def ampel_zeile(a, ident=""):
    """Eine Ampel als aufklappbare Zeile: Punkt in der Farbe + Zeichen + Name + Zahl + Wort (Farbe nie allein).
    Aufgeklappt: Wert, Richtwert, Tipp („Was tun?“) und Verlauf als Farbband."""
    e = html.escape
    farbe = AMPEL_FARBE[a["stufe"]]
    zahl = f' <span class="ea-zahl">{e(a["zahl"])}</span>' if a.get("zahl") else ""
    titel = f' title="{e(a["titel"])}"' if a.get("titel") else ""
    kopf = (f'<summary{titel}><span class="ea-punkt" style="background:{farbe}" aria-hidden="true"></span>'
            f'<span class="ea-zeichen" style="color:{farbe}">{e(a["zeichen"])}</span>'
            f'<span class="ea-name">{T("ampel.label." + a["groesse"])}</span>{zahl}'
            f'<span class="ea-wort" style="color:{farbe}">{T("ampel.wort." + a["wort"])}</span></summary>')
    innen = ""
    if a.get("titel") and not a.get("zahl"):
        innen += f'<div><b>{e(a["titel"])}</b></div>'
    if a.get("richtwert"):
        innen += f'<div class="klein">{e(a["richtwert"])}</div>'
    if a.get("tun"):
        innen += f'<div>👉 {T("ampel.tun." + a["tun"])}</div>'
    if a.get("band"):
        teile = "".join(f'<span class="eb-{s}" title="{e(_band_zeit(t))}: {T("ampel.stufe." + s)}"></span>'
                        for t, s in a["band"])
        innen += (f'<div class="klein" style="margin-top:6px">{T("einfach.verlauf", n=BAND_TAGE)}</div>'
                  f'<div class="eband" role="img" aria-label="{e(T("einfach.verlauf", n=BAND_TAGE))}">{teile}</div>'
                  f'<div class="eband-achse klein"><span>{e(_band_zeit(a["band"][0][0], nur_tag=True))}</span>'
                  f'<span>{T("einfach.jetzt")}</span></div>')
    if not innen:
        innen = f'<div class="klein">{T("einfach.nichts_mehr")}</div>'
    id_ = f' id="{ident}"' if ident else ""
    return f'<details class="ea ea-{a["stufe"]}"{id_}>{kopf}<div class="ea-innen">{innen}</div></details>'


def _band_zeit(t, nur_tag=False):
    return f"{t:%d.%m.}" if nur_tag else f"{t:%d.%m. %H:%M}"


def tun_satz(tun):
    """„Was ist zu tun?“ als Text – Sätze aus den Schlüsseln, sonst „Alles gut 🌱“."""
    if not tun:
        return T("einfach.alles_gut")
    return " ".join(T("ampel.tun." + t) for t in tun)


def pflanze_karte(kam, c, p, letzte=None):
    """Karte einer Pflanze in der einfachen Übersicht."""
    e = html.escape
    farbe = AMPEL_FARBE[p["stufe"] if p["tun"] else "gruen"]
    foto = ""
    if letzte:
        q = urllib.parse.quote(letzte["datei"])
        foto = f'<a href="{kam.basis}/"><img class="foto ek-foto" src="{kam.basis}/foto?f={q}" alt=""></a>'
    ident = lambda a: f'ea-{kam.id}-{p["nr"]}-{a["groesse"]}'
    probleme = [a for a in p["ampeln"] if a["stufe"] in ("gelb", "rot") and a.get("tun")]
    if probleme:
        # nur kurze Knöpfe – der Tipp steht im aufgeklappten Wert (Antippen öffnet ihn)
        knoepfe = "".join(
            f'<button type="button" class="ek-chip" onclick="eaAuf(\'{ident(a)}\')">{AMPEL_PUNKT[a["stufe"]]} '
            f'{T("ampel.label." + a["groesse"])} {T("ampel.wort." + a["wort"])}</button>' for a in probleme)
        tun = (f'<div class="ek-tun" style="border-color:{farbe}"><div class="klein">{T("einfach.was_tun")} '
               f'{T("einfach.antippen")}</div><div class="ek-chips">{knoepfe}</div></div>')
    else:
        tun = f'<div class="ek-tun" style="border-color:{farbe}"><b>{T("einfach.alles_gut")}</b></div>'
    angepasst = angepasst_hinweis(kam)
    reihen = "".join(ampel_zeile(a, ident(a)) for a in p["ampeln"])
    unter = " · ".join(x for x in (e(p["art"]), e(c["name"])) if x)
    return (f'<div class="karte ek">{foto}<h3 style="margin:0">🌱 {e(p["name"])}{angepasst}</h3>'
            f'<div class="klein">{unter}</div>{tun}<div class="ek-ampeln">{reihen}</div></div>')


def einfach_karten(kam):
    """Alle Pflanzen-Karten einer Grow-Kamera (für /, /k/<id>/)."""
    token = _aktuell.set(kam)
    try:
        c = lade_config()
        messungen = lese_messungen()
        if not c["grow_laeuft"] and not messungen:
            return ""
        letzte = next((m for m in reversed(messungen) if m["gemessen"] == "1"), messungen[-1] if messungen else None)
        return "".join(pflanze_karte(kam, c, p, letzte) for p in kamera_ampeln(c, messungen, kam)) + EINFACH_JS
    finally:
        _aktuell.reset(token)


def einfach_karte_html(k, nr=0):
    """Eine deklarative Karte (einhaengen.karten_daten) zeichnen – gleiches Aussehen wie die Pflanzen-Karten."""
    e = html.escape
    probleme = [a for a in k["ampeln"] if a["stufe"] in ("gelb", "rot")]
    farbe = AMPEL_FARBE["rot" if any(a["stufe"] == "rot" for a in probleme) else "gelb" if probleme else "gruen"]
    reihen = ""
    for i, a in enumerate(k["ampeln"]):
        f = AMPEL_FARBE[a["stufe"]]
        innen = "".join(x for x in (
            f'<div class="klein">{e(a["richtwert"])}</div>' if a["richtwert"] else "",
            f'<div>👉 {e(a["tun"])}</div>' if a["tun"] else "")) or f'<div class="klein">{T("einfach.nichts_mehr")}</div>'
        reihen += (f'<details class="ea ea-{a["stufe"]}" id="ek-{nr}-{i}"><summary>'
                   f'<span class="ea-punkt" style="background:{f}" aria-hidden="true"></span>'
                   f'<span class="ea-zeichen" style="color:{f}">{e(a["zeichen"])}</span><span class="ea-name">{e(a["name"])}</span>'
                   + (f' <span class="ea-zahl">{e(a["wert"])}</span>' if a["wert"] else "")
                   + (f'<span class="ea-wort" style="color:{f}">{e(a["wort"])}</span>' if a["wort"] else "")
                   + f'</summary><div class="ea-innen">{innen}</div></details>')
    tun = ""
    if k["ampeln"]:
        tun = (f'<div class="ek-tun" style="border-color:{farbe}">'
               + ("".join(f'<div>{AMPEL_PUNKT[a["stufe"]]} {e(a["name"])}: {e(a["tun"] or a["wort"])}</div>' for a in probleme)
                  or f'<b>{T("einfach.alles_gut")}</b>') + '</div>')
    knopf = (f'<p><a href="{e(k["knopf"]["ziel"])}"><button type="button">{e(k["knopf"]["text"])}</button></a></p>'
             if k["knopf"] else "")
    return (f'<div class="karte ek" data-herkunft="{e(k["herkunft"])}"><h3 style="margin:0">{e(k["symbol"])} {e(k["titel"])}</h3>'
            + (f'<div class="klein">{e(k["untertitel"])}</div>' if k["untertitel"] else "")
            + tun + (f'<p>{e(k["text"])}</p>' if k["text"] else "")
            + (f'<div class="ek-ampeln">{reihen}</div>' if reihen else "") + knopf + '</div>')


def einfach_zusatz_karten():
    return "".join(einfach_karte_html(k, i) for i, k in enumerate(karten_daten()))


route("GET", "/einfach/karten.json", lambda a: karten_daten(), ALLE)      # für die App (Schritt 12)


def seite_start_einfach():
    """Übersicht einer Grow-Kamera in der einfachen Ansicht."""
    cfg = lade_config()
    kam = P()
    e = html.escape
    tag, seit = grow_tag(cfg, lese_messungen())
    grow = e(cfg["grow_name"]) or T("start.mein_grow")
    kopf = (f'<div class="karte"><div style="display:flex;justify-content:space-between;gap:10px;flex-wrap:wrap;align-items:center">'
            f'<div><div class="klein">📷 {e(cfg["name"])}</div><h2 style="margin:2px 0">{grow}{hilfe_knopf("ansicht")}</h2>'
            + (f'<div class="klein">{T("start.tag", tag=tag, seit=f"{seit:%d.%m.%Y}")}</div>' if tag else "")
            + f'</div><div style="display:flex;gap:8px;flex-wrap:wrap">'
            + (f'<form method="post" action="/jetzt" style="margin:0"><button>{T("start.jetzt_foto")}</button></form>'
               if cfg["grow_laeuft"] else "")
            + f'<a href="/tagebuch"><button type="button">{T("nav.tagebuch")}</button></a>'
            + f'<a href="/klima"><button type="button">{T("nav.klima")}</button></a></div></div></div>')
    karten = einfach_karten(kam) or f'<div class="karte"><p>{T("start.leer")}</p></div>'
    return seite(T("seite.uebersicht"), kopf + f'<div class="ek-liste">{karten}</div>' + netz_status(),
                 nachladen=True, aktiv="start")


EINFACH_CSS = """
.ek-liste{display:grid;grid-template-columns:repeat(auto-fill,minmax(min(100%,360px),1fr));gap:20px;margin-bottom:20px}
.ek{padding:14px 16px}
.ek-foto{display:block;width:100%;aspect-ratio:4/3;object-fit:cover;border-radius:10px;margin-bottom:10px;background:var(--chip)}
.ek-tun{margin-top:8px;border-left:5px solid;padding:6px 10px;border-radius:6px;background:var(--chip)}
.ek-chips{display:flex;flex-wrap:wrap;gap:6px;margin-top:4px}
.ek-chip{background:var(--karte);color:var(--text);border:1px solid var(--linie);border-radius:999px;padding:5px 11px;
 font-size:14px;font-weight:600;margin:0;cursor:pointer} .ek-chip:hover{border-color:var(--akzent)}
.ea.blinkt{animation:ea-blink 1.2s}
@keyframes ea-blink{0%,40%{box-shadow:0 0 0 3px var(--akzent)}100%{box-shadow:0 0 0 0 transparent}}
.ek-ampeln{margin-top:12px;display:grid;gap:2px}
.ea{border-radius:10px} .ea[open]{background:var(--chip)}
.ea summary{display:flex;align-items:center;gap:8px;padding:9px 8px;cursor:pointer;list-style:none;min-height:28px;border-radius:10px}
.ea summary::-webkit-details-marker{display:none} .ea summary:hover{background:var(--chip)}
.ea-punkt{width:14px;height:14px;border-radius:50%;flex:none;box-shadow:0 0 0 2px var(--karte),0 0 0 3px var(--linie)}
.ea-zeichen{width:1.3em;text-align:center;font-weight:700;flex:none}
.ea-name{flex:1} .ea-zahl{font-weight:600;white-space:nowrap} .ea-wort{font-weight:600;white-space:nowrap;font-size:14px}
.ea-innen{padding:2px 10px 10px 38px;display:grid;gap:4px}
.eband{display:flex;height:16px;border-radius:5px;overflow:hidden;gap:1px;background:var(--linie)}
.eband span{flex:1} .eb-gruen{background:var(--plus)} .eb-gelb{background:var(--warnung)} .eb-rot{background:var(--gefahr)}
.eb-grau{background:var(--linie)} .eband-achse{display:flex;justify-content:space-between}
@media(max-width:500px){.ea summary{padding:11px 6px} .ea-innen{padding-left:12px}}
"""
# Knopf „🔴 Bodenfeuchte zu hoch“ → genau diese Ampel aufklappen und hinscrollen
EINFACH_JS = ('<script>function eaAuf(i){var d=document.getElementById(i);if(!d)return;d.open=true;'
              'd.scrollIntoView({block:"nearest",behavior:"smooth"});d.classList.remove("blinkt");void d.offsetWidth;'
              'd.classList.add("blinkt")}</script>')


# ------------------------------------------------------------------ Einrichtungs-Assistent (einfache Ansicht)
# Höchstens 4 Fragen, alles andere setzt FloraSpec selbst (Zuordnung: Inventur, Gruppen A/B/C):
#   1) Welche Pflanze? (freie Eingabe, Suche über „namen“ der Profile)  2) Drinnen, Zelt oder draußen?
#   3) Startdatum? (optional, sonst heute)  4) Wohin sollen Warnungen gehen? (App, Telegram, ntfy)
ORTE_EINFACH = ("zelt", "drinnen", "draussen")
WARNWEGE = ("app", "telegram", "ntfy")
KEIMUNG_TAGE = 10                   # Startdatum so weit zurück: nicht mehr in der Keimphase anfangen


def profil_suchen(text, profile=None):
    """Profil zur eingetippten Pflanze: genauer Name aus „namen“, sonst eindeutiger Wortanfang. None = keins."""
    profile = profile if profile is not None else lade_profile()
    t = (text or "").strip().lower()
    if not t:
        return None
    for p in profile.values():
        if t in p["namen"] or t == p["name"].lower():
            return p
    treffer = [p for p in profile.values() if any(n.startswith(t) or t.startswith(n) for n in p["namen"])]
    return treffer[0] if len(treffer) == 1 else None


def start_phase(profil, beginn):
    """Erste Phase des Profils – liegt der Start schon über KEIMUNG_TAGE zurück, nicht mehr die Keimung."""
    if not profil or not profil["phasen"]:
        return ""
    phasen = profil["phasen"]
    if (len(phasen) > 1 and phasen[0]["id"] in ("keimung", "vorziehen", "vorkeimen")
            and (date.today() - beginn).days >= KEIMUNG_TAGE):
        return phasen[1]["id"]
    return phasen[0]["id"]


def seite_einrichten_einfach(meldung="", form=None):
    """Neuer Grow an einer Kamera – einfache Ansicht."""
    e = html.escape
    c = lade_config()
    if c["grow_laeuft"]:
        return seite(T("seite.neuer_grow"), f'<div class="karte"><p>{T("einrichten.laeuft_schon")}</p></div>')
    wert = lambda k, std="": (form.get(k, [std])[0] if form else std)
    namen = sorted({n for p in lade_profile().values() for n in [p["name"]] + p["namen"]}, key=str.casefold)
    liste = "".join(f'<option value="{e(n)}">' for n in namen)
    ort = wert("ort", "zelt")
    orte = "".join(f'<label class="ew-wahl"><input type="radio" name="ort" value="{o}"{" checked" if o == ort else ""}> '
                   f'<b>{T("ew.ort_" + o)}</b><span class="klein">{T("ew.ort_" + o + "_text")}</span></label>'
                   for o in ORTE_EINFACH)
    tg = lade_telegram()
    tg_da = tg["an"] and tg["token"]
    ich = _konto.get() or {}
    tg_verbunden = bool(konto_telegram(ich)["chat"]) if ich else False
    ntfy_alt = konto_ntfy(ich) if ich else ""
    weg = wert("warnung", "ntfy" if ntfy_alt else "telegram" if tg_verbunden else "app")
    wege = ""
    for w in WARNWEGE:
        aus = w == "telegram" and not tg_da
        zusatz = (T("ew.telegram_verbunden") if w == "telegram" and tg_verbunden
                  else T("ew.telegram_fehlt") if aus else T("ew.warnung_" + w + "_text"))
        wege += (f'<label class="ew-wahl"><input type="radio" name="warnung" value="{w}"{" checked" if w == weg else ""}'
                 f'{" disabled" if aus else ""}> <b>{T("ew.warnung_" + w)}</b><span class="klein">{zusatz}</span></label>')
    wege += (f'<div class="ew-ntfy"><label>{T("ew.ntfy_adresse")}</label><input name="ntfy" type="url" '
             f'value="{e(wert("ntfy", ntfy_alt))}" placeholder="https://ntfy.sh/…" autocomplete="off">'
             f'<div class="klein">{T("ew.ntfy_hilfe")}</div></div>')
    heute = date.today()
    inhalt = f"""<div class="karte ew"><h2 style="margin-top:0">🌱 {T("ew.titel")}{hilfe_knopf("ansicht")}</h2>
<p>{T("ew.intro")}</p>{f'<p class="minus"><b>{e(meldung)}</b></p>' if meldung else ""}
<form method="post" action="/einrichten">
<h3>1. {T("ew.frage_pflanze")}</h3>
<input name="pflanze" list="ew-pflanzen" required maxlength="40" value="{e(wert("pflanze"))}" placeholder="{e(T("ew.pflanze_bsp"))}"
 autocomplete="off" style="width:100%;max-width:26em;box-sizing:border-box"><datalist id="ew-pflanzen">{liste}</datalist>
<div class="klein">{T("ew.pflanze_hilfe")}</div>
<h3>2. {T("ew.frage_ort")}</h3><div class="ew-wahlen">{orte}</div>
<h3>3. {T("ew.frage_start")} <span class="klein" style="font-weight:400">({T("ew.optional")})</span></h3>
<input type="date" name="start" value="{e(wert("start"))}" max="{heute.isoformat()}" min="{(heute - timedelta(days=KEIMUNG_MAX_TAGE)).isoformat()}">
<div class="klein">{T("ew.start_hilfe")}</div>
<h3>4. {T("ew.frage_warnung")} <span class="klein" style="font-weight:400">({T("ew.optional")})</span></h3>
<div class="ew-wahlen">{wege}</div>
<p style="margin-top:18px"><button>🌱 {T("ew.los")}</button></p>
<p class="klein">{T("ew.rest")}</p></form></div>"""
    return seite(T("seite.neuer_grow"), tagebuch_gemerkt_html(mit_knopf=False) + inhalt, hinweise=False)


def einfach_einrichten(form):
    """Assistent auswerten, Grow sofort starten (eine Pflanze, ganzes Bild). Gibt die Adresse für danach zurück."""
    wert = lambda k: form.get(k, [""])[0].strip()
    c = lade_config()
    if c["grow_laeuft"]:
        raise ValueError(T("fehler.grow_laeuft"))
    text = wert("pflanze")[:40]
    if not text or any(ord(z) < 32 for z in text):
        raise ValueError(T("ew.fehler_pflanze"))
    ort = wert("ort") if wert("ort") in ORTE_EINFACH else "zelt"
    beginn = date.today()
    if wert("start"):
        try:
            beginn = date.fromisoformat(wert("start"))
        except ValueError:
            raise ValueError(T("ew.fehler_start")) from None
        if not date.today() - timedelta(days=KEIMUNG_MAX_TAGE) <= beginn <= date.today():
            raise ValueError(T("ew.fehler_start"))
    weg = wert("warnung") if wert("warnung") in WARNWEGE else "app"
    ntfy = wert("ntfy")
    if weg == "ntfy" and not NTFY_MUSTER.fullmatch(ntfy):
        raise ValueError(T("ew.fehler_ntfy"))
    profil = profil_suchen(text)
    art = text
    phase = start_phase(profil, beginn)
    neu = {"pflanzen": [{"name": text[:1].upper() + text[1:], "art": art, "herkunft": "", "keimung": "", "typ": "",
                         "sorte": ""}],
           "grow_name": "", "profil": profil["id"] if profil and art.strip().lower() not in profil["namen"] else "",
           "phase": phase, "grow_beginn": beginn.isoformat() if beginn < date.today() else "",
           "standort": "aussen" if ort == "draussen" else "innen",
           "licht_art": {"zelt": "kunstlicht", "drinnen": "beides", "draussen": "tageslicht"}[ort],
           "klima_vergleich": ort != "draussen", "licht_an": "", "licht_stunden": None, "licht_aus": ""}
    if ort == "zelt":
        ph = next((x for x in (profil or {}).get("phasen", []) if x["id"] == phase), None)
        st = round(sum(ph["licht"]) / 2) if ph and ph.get("licht") else 18
        st = min(24, max(LICHT_MIN_STUNDEN, st))
        aus = (6 * 60 + st * 60) % 1440
        neu.update(licht_an="06:00", licht_stunden=float(st), licht_aus=f"{aus // 60:02d}:{aus % 60:02d}")
    c.update(neu)
    c["einrichtung"] = "ausrichten"
    speichere_config(c)
    ich = _konto.get()
    ziel = "/"
    if weg == "ntfy":
        ntfy_setzen(ich["id"], ntfy)
    elif weg == "telegram" and not konto_telegram(ich)["chat"]:
        telegram_link_neu(ich["id"])
        ziel = "/konto#telegram"
    melde(f"Einrichtungs-Assistent: {text} ({ort}), Profil {profil['id'] if profil else '–'}, Phase {phase or '–'}, "
          f"Warnungen {weg}")
    melde(startprotokoll(lade_config()))
    grow_starten(None)
    return ziel


EW_CSS = """
.ew h3{margin:20px 0 6px} .ew-wahlen{display:grid;gap:8px;max-width:34em}
.ew-wahl{display:flex;gap:10px;align-items:flex-start;flex-wrap:wrap;padding:10px 12px;border:1px solid var(--linie);border-radius:10px;
 cursor:pointer;font-weight:normal;margin:0} .ew-wahl:has(input:checked){border-color:var(--akzent);background:var(--chip)}
.ew-wahl input{margin-top:3px} .ew-wahl .klein{flex-basis:100%;padding-left:26px;margin-top:-4px}
.ew-wahl:has(input:disabled){opacity:.6;cursor:default}
.ew-ntfy{display:none;padding:4px 0 0 26px} .ew-wahlen:has(input[value=ntfy]:checked) .ew-ntfy{display:block}
"""


# ------------------------------------------------------------------ Zusammengefasste Warnungen (einfache Ansicht)
# Konten in der einfachen Ansicht bekommen Pflanzen-Nachrichten nicht einzeln (nachricht_fuer), sondern je Pflanze
# höchstens alle EINFACH_MELDEN_STUNDEN eine Nachricht, die alle Probleme in Ampel-Sprache in einem Satz zusammenfasst.
# Neu gemeldet wird nur, wenn ein Problem dazugekommen ist. Kälte/Hitze (Grenzen im Profil, EINFACH_SOFORT) sowie
# Kamera- und Sensorausfall (Technik) gehen sofort: Nachts gibt es mit Lichtplan kein Foto und damit keine Zusammenfassung.
EINFACH_MELDEN_STUNDEN = 6
AMPEL_PUNKT = {"gelb": "🟡", "rot": "🔴"}


def einfach_empfaenger(kamera_id):
    """Konten in der einfachen Ansicht, die Pflanzen-Nachrichten dieser Kamera bekommen und Telegram oder ntfy haben."""
    tg = lade_telegram()
    tg_an = tg["an"] and tg["token"]
    erg = []
    for k in lade_konten():
        t = konto_telegram(k)
        if (konto_ansicht(k) == "einfach" and workspace_erlaubt(workspace_von_kamera(kamera_id), k) and any(a in t["arten"] for a in NACHRICHTEN["pflanzen"])
                and (t["kameras"] is None or kamera_id in t["kameras"]) and ((t["chat"] and tg_an) or konto_ntfy(k))):
            erg.append(k)
    return erg


def einfach_satz(name, probleme):
    """„Tomate: 🔴 Temperatur zu hoch, 🟡 Luftfeuchte zu niedrig und 🔴 Wachstum wird weniger.“"""
    teile = [f'{AMPEL_PUNKT[a["stufe"]]} {T("ampel.label." + a["groesse"])} {T("ampel.wort." + a["wort"])}'
             for a in probleme]
    liste = teile[0] if len(teile) == 1 else ", ".join(teile[:-1]) + " " + T("einfach.und") + " " + teile[-1]
    return T("einfach.nachricht_satz", name=name, probleme=liste)


def einfach_melden(cfg, messungen):
    """Nach jeder Messung: gebündelte Nachricht je Pflanze an Konten in der einfachen Ansicht (falls nötig)."""
    konten = einfach_empfaenger(P().id)
    if not konten or not cfg["grow_laeuft"]:
        return
    jetzt = datetime.now()
    with P().warn_sperre:
        w = lade_warnungen()
        gemeldet = dict(w["zustand"].get("einfach_gemeldet") or {})
    senden = []
    for p in kamera_ampeln(cfg, messungen):
        probleme = [a for a in p["ampeln"] if a["stufe"] in ("gelb", "rot") and a.get("tun") and a["groesse"] != "technik"]
        nr = str(p["nr"])
        alt = gemeldet.get(nr) or {}
        tun = sorted({a["tun"] for a in probleme})
        if alt.get("tun"):              # Erledigtes vergessen: kommt es wieder, ist es neu – auch wenn anderes noch besteht
            alt = gemeldet[nr] = {"zeit": alt.get("zeit", ""), "tun": [t for t in alt["tun"] if t in tun]}
        if not tun:
            continue
        try:
            frei = jetzt - datetime.fromisoformat(alt.get("zeit") or "") >= timedelta(hours=EINFACH_MELDEN_STUNDEN)
        except ValueError:
            frei = True
        if not frei or not set(tun) - set(alt.get("tun") or []):
            continue
        gemeldet[nr] = {"zeit": jetzt.replace(microsecond=0).isoformat(), "tun": tun}
        text = einfach_satz(p["name"], probleme) + "\n\n" + T("einfach.was_tun") + " " + tun_satz(p["tun"])
        senden.append(telegram_text(cfg["name"], T("einfach.nachricht_titel", name=p["name"]), text))
    with P().warn_sperre:
        w = lade_warnungen()
        w["zustand"]["einfach_gemeldet"] = gemeldet
        speichere_warnungen(w)
    if not senden:
        return
    tg = lade_telegram()
    for nachricht in senden:
        melde("Einfache Ansicht: " + ntfy_text(nachricht)[1].split("\n")[0])
        ntfy_verteilen(konten, nachricht)
        if tg["an"] and tg["token"]:
            for chat in {konto_telegram(k)["chat"] for k in konten if konto_telegram(k)["chat"]}:
                threading.Thread(target=contextvars.copy_context().run,
                                 args=(telegram_mit_wiederholung, tg, chat, nachricht, None), daemon=True).start()


# ------------------------------------------------------------------ „⚙ angepasst“ und „Alles auf Standard“
# Feineinstellungen (Inventur Gruppe C, nur erweitert), die eine Kamera von der Voreinstellung abweichen lassen.
# Nicht dabei, weil kein Geschmack, sondern gemessen bzw. bewusst eingerichtet: Foto-Ordner, Bildausschnitt (roi),
# Fokuswert der Linse, Sensoren und ihre Kalibrierung, Anzeige ablesen, Substrat, Tracker, Rauch/Flammen.
STANDARD_ZURUECK = (
    "intervall_minuten", "foto_aufloesung", "archiv_uhrzeit", "datumsformat", "arbeitsfotos_tage", "tagesfotos_tage",
    "puffer_an", "puffer_behalten", "kamera_immer", "fokus_modus",
    "belichtung", "helligkeit_korrektur", "belichtung_regeln", "belichtungszeit", "verstaerkung",
    "gruen_schwelle", "min_helligkeit", "nur_groesste_pflanze", "gelb_ausblenden", "bewegung_pruefen",
    "halterung_wackelt", "bezugsmarke",
    "kamera_warnung_minuten", "licht_ueberwachen", "licht_warnung_stunden", "gelb_warnung_prozent",
    "sprung_warnung_prozent", "stillstand_prozent", "benachrichtigen",
) + tuple(b[0] for b in BILD)


def voreinstellung(k):
    """Voreinstellung für Schlüssel k bei der aktuellen Kamera (Bildwerte haben je nach Sensor andere Startwerte)."""
    return bild_standard(k, kamera_info().get("sensor")) if k in {b[0] for b in BILD} else STANDARD[k]


def ist_standard(k, v):
    """Gilt v für Schlüssel k als Voreinstellung? Sensor noch unbekannt: der Startwert jedes Sensors gilt."""
    if v == voreinstellung(k):
        return True
    return not kamera_info().get("sensor") and any(s.get(k) == v for s in SENSOR_STANDARD.values())


def angepasste_einstellungen(c):
    """Schlüssel, die von der Voreinstellung abweichen."""
    return [k for k in STANDARD_ZURUECK if k in STANDARD and not ist_standard(k, c.get(k, STANDARD[k]))]


def angepasst_hinweis(kam):
    """Abzeichen „⚙ angepasst“ (Link zur Karte „Alles auf Standard“) – leer, wenn nichts abweicht."""
    token = _aktuell.set(kam)
    try:
        n = len(angepasste_einstellungen(lade_config()))
    finally:
        _aktuell.reset(token)
    if not n:
        return ""
    ziel = f"{kam.basis}/einstellungen#standard" if darf("einstellungen") else None
    inhalt = f'⚙ {T("standard.angepasst")}'
    titel = html.escape(T("standard.angepasst_titel", n=n))
    if ziel:
        return f' <a class="ek-angepasst" href="{ziel}" title="{titel}">{inhalt}</a>'
    return f' <span class="ek-angepasst" title="{titel}">{inhalt}</span>'


def standard_karte(meldung=""):
    """Einstellungen (Startseite, beide Ansichten): was abweicht und der Knopf „Alles auf Standard“."""
    c = lade_config()
    liste = angepasste_einstellungen(c)
    e = html.escape
    kopf = f'<div class="karte" id="standard"><h3 style="margin-top:0">⚙ {T("standard.titel")}</h3>'
    if meldung:
        kopf += f'<p class="plus"><b>{e(meldung)}</b></p>'
    if not liste:
        return kopf + f'<p class="klein" style="margin:0">{T("standard.alles_standard")}</p></div>'
    namen = feld_beschriftungen(c)
    zeilen = "".join(f'<li>{e(namen.get(k) or k.replace("_", " "))}: <b>{e(str(c.get(k)))}</b> '
                     f'<span class="klein">({T("standard.statt")} {e(str(voreinstellung(k)))})</span></li>' for k in liste)
    frage = json.dumps(T("standard.frage", n=len(liste)))
    return kopf + (f'<p>{T("standard.text", n=len(liste))}</p><details><summary>{T("standard.zeigen")}</summary>'
                   f'<ul class="klein">{zeilen}</ul></details>'
                   f'<form method="post" action="/standard" style="margin:10px 0 0" onsubmit="return confirm({e(frage)})">'
                   f'<button class="zweit">↺ {T("standard.knopf")}</button></form>'
                   f'<p class="klein" style="margin:6px 0 0">{T("standard.sicherung")}</p></div>')


def feld_beschriftungen(c):
    """{Schlüssel: Beschriftung} aus dem Einstellungsformular (so heißen die Felder auch auf der Seite)."""
    token = _ansicht_zwang.set("erweitert")
    try:
        roh = formular(c, ABSCHNITTE)
    finally:
        _ansicht_zwang.reset(token)
    namen = {}
    for _, titel, name in felder_finden(f"<main>{roh}</main>"):
        if name and name not in namen:
            namen[name] = titel
    return namen


def alles_auf_standard():
    """Sicherung anlegen, dann die abweichenden Feineinstellungen der aktuellen Kamera zurücksetzen. → (n, Sicherung)"""
    c = lade_config()
    liste = angepasste_einstellungen(c)
    if not liste:                       # nichts zurückzusetzen (z. B. Doppelklick): keine weitere Sicherung
        return 0, None
    sicherung = sicherung_anlegen()
    for k in liste:
        c[k] = copy.deepcopy(voreinstellung(k))
    speichere_config(c)
    melde(f"Alles auf Standard: {len(liste)} Einstellung(en) zurückgesetzt ({', '.join(liste)}), "
          f"Sicherung vorher: {sicherung.name}")
    return len(liste), sicherung


EK_CSS = """
.ek-angepasst{font-size:13px;font-weight:600;padding:1px 8px;border-radius:999px;background:var(--chip);
 border:1px solid var(--linie);color:var(--text);text-decoration:none;white-space:nowrap;vertical-align:middle}
"""
