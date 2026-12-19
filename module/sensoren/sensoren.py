# Kern-Modul „sensoren“ von FloraSpec: mehrere Sensoren an einer Kamera – Karten, Zuordnung, Einmessen.
# Läuft im gemeinsamen Namensraum (modul.json → "bausteine"); Regeln: bausteine/README.md, Abschnitt „Kern-Module“.
# Daten lesen, Abgleich rechnen und Richtwerte stehen im Kern (bausteine/klima.py, boden.py, sensoren.py), weil auch Displays,
# Steckdosen und Smart Home sie brauchen.

SENSORWERTE_MAX = 30000


SENSOR_FARBEN = ("#2e7d32", "#1565c0", "#c62828", "#6a1b9a", "#ef6c00", "#00838f", "#8a5a2b", "#5d4037")


SENSOR_DIAGRAMM_TAGE = 3


def sensor_gruppe(s):
    """„boden“ oder „klima“ (Klima und nur Temperatur) – wer wen kontrollieren kann."""
    return "boden" if sensor_art(s) == "boden" else "klima"


def sensor_rolle(c, sid, art):
    """Zuordnung eines Sensors: ("ziel", Nr.) – 0 = ganzer Durchgang / keine Angabe, sonst Pflanze Nr. –,
    ("kontrolle", Ziel-ID) oder ("mit", None) = nur mitmessen. Der Hauptsensor ist immer einem Ziel zugeordnet."""
    if sensor_haupt(c).get(art) == sid:
        return "ziel", sensor_pflanze(c, art)
    e = sensor_extra(c, sid)
    if art != "boden" and isinstance(e.get("kontrolle"), str):
        return "kontrolle", e["kontrolle"]
    nr = e.get("pflanze")
    if isinstance(nr, int) and not isinstance(nr, bool) and 0 <= nr <= len(c.get("pflanzen") or []):
        return "ziel", nr
    return "mit", None


def sensor_rolle_text(c, s, liste=None):
    """„Ganzer Durchgang“, „Lucy“, „nur mitmessen“, „Kontrolle für Wand“ – für Übersichten."""
    art = sensor_gruppe(s)
    rolle, wert = sensor_rolle(c, s["id"], art)
    if rolle == "kontrolle":
        ziel = next((x for x in (liste if liste is not None else sensor_liste()) if x["id"] == wert), None)
        return T("sensoren.rolle_kontrolle", name=sensor_name(c, ziel) if ziel else wert)
    if rolle == "mit":
        return T("sensoren.rolle_mit")
    if not wert:
        return T("sensor.keine_pflanze") if art == "boden" else T("klima.ganzer_grow")
    return klima_fuer_text(c, wert)


def kontrolle_hinweis_html(c, sid, liste=None):
    """Hinweis unter dem Abgleich: gleicht sich an Kontrolle X an / wartet auf Messungen / ist selbst Kontrolle."""
    e = html.escape
    liste = liste if liste is not None else sensor_liste()
    name = lambda i: next((sensor_name(c, x) for x in liste if x["id"] == i), i)
    auto = sensor_kontrolle_formeln(c, sid)
    if auto and "temp" in auto:
        text = T("sensoren.kontrolle_aktiv", name=name(auto["kontrolle"]), n=auto["paare"], tage=KONTROLLE_TAGE)
    elif auto:
        text = T("sensoren.kontrolle_wartet", name=name(auto["kontrolle"]), n=auto["paare"], min=KONTROLLE_MIN_PAARE)
    elif sensor_rolle(c, sid, "klima")[0] == "kontrolle":
        text = T("sensoren.ist_kontrolle", name=name(sensor_rolle(c, sid, "klima")[1]))
    else:
        return ""
    return f'<p class="klein">⚖ {e(text)}</p>'


def sensorwerte_eintragen(zeit, werte):
    e = {"zeit": zeit.isoformat(timespec="seconds"), "werte": werte}
    with P().klima_sperre:
        liste = lade_sensorwerte()
        if any(x["zeit"] == e["zeit"] for x in liste):
            return
        liste.append(e)
        liste.sort(key=lambda x: x["zeit"])
        json_schreiben(P().ordner / "sensorwerte.json", liste[-SENSORWERTE_MAX:])
    weitere_klima_eintragen(zeit, werte)


def weitere_klima_eintragen(zeit, werte):
    """Weitere Klima-Sensoren mit Zuordnung (Durchgang/Pflanze) tragen eigene Werte in klima.json ein; mit Kontrolle
    werden danach alle Sensorwerte nach dem neuen Abgleich berechnet."""
    c = lade_config()
    if not c["grow_laeuft"] or c.get("modus") == "frei":
        return
    haupt = sensor_haupt(c).get("klima")
    abstand = timedelta(minutes=KLIMA_SENSOR_MIN - 5)
    vorhanden = None
    for sid, w in werte.items():
        if sid == haupt or not isinstance(w, dict) or not _zahl_ok(w.get("t")) or not _zahl_ok(w.get("h")):
            continue
        rolle, nr = sensor_rolle(c, sid, "klima")
        if rolle != "ziel":
            continue
        if vorhanden is None:
            vorhanden = [(x.get("sensor"), datetime.fromisoformat(x["zeit"])) for x in lade_klima() if x.get("quelle") == "kamera"]
        if any(s == sid and abs(t - zeit) < abstand for s, t in vorhanden):
            continue
        t, h = sensor_abgleich_fuer(c, sid, w["t"], w["h"])
        try:
            klima_eintragen(t, h, nr, zeit=zeit.isoformat(), quelle="kamera", roh=[w["t"], w["h"]], sensor=sid)
        except ValueError as e:
            melde(f"Sensorwert von {sid} verworfen ({t} °C, {h} %): {e}")
    if any(isinstance(v, dict) and v.get("kontrolle") for v in (c.get("sensoren_extra") or {}).values()):
        sensor_neu_berechnen(c)


def sensorwerte_aus_status(status):
    """Rohwerte aller Sensoren merken – wie Klima/Boden höchstens alle KLIMA_SENSOR_MIN Minuten, nur im Grow."""
    liste = sensor_liste(status) if isinstance(status, dict) else []
    if not liste:
        return
    c = lade_config()
    if not c["grow_laeuft"] or c.get("modus") == "frei":
        return
    werte = {s["id"]: w for s in liste if (w := sensor_rohwerte(s))}
    if not werte:
        return
    jetzt = datetime.now().replace(microsecond=0)
    alt = lade_sensorwerte()[-1:]
    if alt and jetzt - datetime.fromisoformat(alt[0]["zeit"]) < timedelta(minutes=KLIMA_SENSOR_MIN - 5):
        return
    sensorwerte_eintragen(jetzt, werte)


def sensor_csv_lesen(text):
    """9. Spalte aus messwerte.csv: „dht22-21=t21.5h50.1;analog-1=m2180d1“ → {id: {"t","h"} / {"mv","da"}}."""
    aus = {}
    for teil in text.split(";"):
        sid, _, w = teil.partition("=")
        if not re.fullmatch(r"[a-z0-9-]{3,40}", sid) or sid.split("-")[0] not in SENSOR_TYPEN:
            continue
        felder = dict((k, float(v)) for k, v in re.findall(r"([thpmd])(-?\d+(?:\.\d+)?)", w))
        if "m" in felder:
            if 0 < felder["m"] < 4000:
                aus[sid] = {"mv": int(felder["m"]), "da": felder.get("d") == 1}
        elif "t" in felder and -40 < felder["t"] < 85:
            aus[sid] = {"t": felder["t"]}
            if "h" in felder and 0 <= felder["h"] <= 100:
                aus[sid]["h"] = felder["h"]
    return aus


# ------------------------------------------------------------------ Hauptsensor wechseln
def sensor_haupt_wechseln(c, art, sid):
    """Einstellungen des bisherigen Hauptsensors nach sensoren_extra, die des neuen in die alten Schlüssel."""
    haupt = sensor_haupt(c)
    alt = haupt.get(art)
    if alt == sid:
        return False
    extra = {k: dict(v) for k, v in (c.get("sensoren_extra") or {}).items() if isinstance(v, dict)}
    if alt:
        extra[alt] = {**extra.get(alt, {}), **{feld: c.get(schl) for schl, feld in HAUPT_SCHLUESSEL[art].items()}}
    neu = extra.pop(sid, {})
    for schl, feld in HAUPT_SCHLUESSEL[art].items():
        c[schl] = neu.get(feld, copy.deepcopy(STANDARD[schl]))
    haupt[art] = sid
    c["sensor_haupt"], c["sensoren_extra"] = haupt, extra
    if art == "klima":
        ausreisser_offen("klima_kamera", loeschen=True)      # ein Verdacht des alten Sensors gilt nicht für den neuen
    melde(f"Hauptsensor {art} gewechselt: {alt or '–'} → {sid}")
    return True


# ------------------------------------------------------------------ Karte „Sensoren an der Kamera“
def sensor_werte_text(c, s, w=None):
    """Aktueller Wert eines Sensors, abgeglichen (bzw. in % eingemessen)."""
    w = w if w is not None else sensor_rohwerte(s)
    if not w:
        return f'<span style="color:var(--warnung)">{T("sensoren.keine_antwort")}</span>'
    zahl = lambda v, k=1: f"{v:.{k}f}".replace(".", "," if SPRACHE["code"] == "de" else ".")
    if "mv" in w:
        p = boden_prozent_fuer(c, s["id"], w["mv"])
        text = (f"{p:.0f} % · " if p is not None else "") + f'{w["mv"]} mV'
        return text if w.get("da") else f'{text} <span style="color:var(--warnung)">({T("sensoren.kein_signal")})</span>'
    t, h = sensor_abgleich_fuer(c, s["id"], w["t"], w.get("h"))
    text = f"{zahl(t)} °C" + (f" / {zahl(h)} %" if h is not None else "")
    if isinstance(s.get("druck"), (int, float)) and not isinstance(s.get("druck"), bool):
        text += f' / {zahl(s["druck"], 0)} hPa'
    return text


def sensoren_diagramm(c, liste):
    """Temperatur und Luftfeuchte aller Klima-Sensoren der letzten Tage übereinander (abgeglichen)."""
    grenze = (datetime.now() - timedelta(days=SENSOR_DIAGRAMM_TAGE)).isoformat()
    werte = [x for x in lade_sensorwerte() if x["zeit"] >= grenze]
    klima = [s for s in liste if sensor_art(s) in ("klima", "temp")]
    if len(klima) < 2 or len(werte) < 2:
        return ""
    e = html.escape
    reihen = {}
    for x in werte:
        t = datetime.fromisoformat(x["zeit"])
        for s in klima:
            w = x["werte"].get(s["id"])
            if isinstance(w, dict) and _zahl_ok(w.get("t")):
                tt, hh = sensor_abgleich_fuer(c, s["id"], w["t"], w.get("h") if _zahl_ok(w.get("h")) else None)
                reihen.setdefault(s["id"], []).append((t, tt, hh))
    if not reihen:
        return ""
    t0 = min(r[0][0] for r in reihen.values())
    t1 = max(r[-1][0] for r in reihen.values())
    spanne = max((t1 - t0).total_seconds(), 1)
    farbe = {s["id"]: SENSOR_FARBEN[i % len(SENSOR_FARBEN)] for i, s in enumerate(klima)}

    def bild(index, einheit, titel):
        alle = [p[index] for r in reihen.values() for p in r if p[index] is not None]
        if not alle:
            return ""
        lo, hi = min(alle), max(alle)
        rand_w = max(1.0, (hi - lo) * 0.15)
        lo, hi = lo - rand_w, hi + rand_w
        b, h, rand = 640, 170, 40
        x = lambda t: rand + (t - t0).total_seconds() / spanne * (b - rand - 10)
        y = lambda v: h - 22 - (v - lo) / (hi - lo) * (h - 32)
        svg = [f'<svg viewBox="0 0 {b} {h}" style="width:100%;max-width:{b}px;height:auto" role="img" aria-label="{e(titel)}">']
        for i in range(5):
            v = lo + (hi - lo) * i / 4
            svg.append(f'<line x1="{rand}" x2="{b - 10}" y1="{y(v):.1f}" y2="{y(v):.1f}" stroke="var(--linie)" stroke-width="0.5"/>'
                       f'<text x="{rand - 4}" y="{y(v) + 4:.1f}" font-size="11" text-anchor="end" fill="var(--achse)">{v:.0f}</text>')
        for sid, r in reihen.items():
            pkt = [(q[0], q[index]) for q in r if q[index] is not None]
            if len(pkt) > 1:
                svg.append(f'<polyline fill="none" stroke="{farbe[sid]}" stroke-width="2" points="'
                           + " ".join(f"{x(t):.1f},{y(v):.1f}" for t, v in pkt) + '"/>')
        svg.append(f'<text x="{rand}" y="{h - 5}" font-size="11" fill="var(--achse)">{t0:%d.%m. %H:%M}</text>'
                   f'<text x="{b - 10}" y="{h - 5}" font-size="11" text-anchor="end" fill="var(--achse)">{t1:%d.%m. %H:%M}</text>'
                   f'<text x="4" y="12" font-size="11" fill="var(--achse)">{einheit}</text></svg>')
        return "".join(svg)

    legende = " ".join(f'<span style="white-space:nowrap"><span style="display:inline-block;width:12px;height:3px;'
                       f'background:{farbe[s["id"]]};vertical-align:middle"></span> {e(sensor_name(c, s))}</span>'
                       for s in klima if s["id"] in reihen)
    return (f'<h4 style="margin:14px 0 4px">{T("sensoren.vergleich", tage=SENSOR_DIAGRAMM_TAGE)}</h4>'
            f'<p class="klein">{legende}</p>{bild(1, "°C", T("klima.temp_kurz"))}{bild(2, "%", T("klima.rlf_kurz"))}')


def sensoren_karte(c):
    """Alle Sensoren der Kamera: Wert, Hauptsensor, Name; Neu suchen. Leer bei Kameras ohne Liste (alte Firmware)."""
    info = kamera_info()
    liste = sensor_liste(info)
    suchen_moeglich = kamera_firmware_nr(info) >= SENSOREN_FIRMWARE
    if not liste and not suchen_moeglich:
        return ""
    e = html.escape
    haupt = sensor_haupt(c)
    darf_aendern = darf("einstellungen")
    zeilen = []
    pflanzen = list(enumerate(c.get("pflanzen") or [], 1))
    for s in liste:
        art = sensor_art(s)
        haupt_art = sensor_gruppe(s)
        ist_haupt = haupt.get(haupt_art) == s["id"]
        if art in ("klima", "boden"):
            rolle = (f'<label style="margin:0;white-space:nowrap"><input type="radio" name="haupt_{haupt_art}" value="{e(s["id"])}"'
                     f'{" checked" if ist_haupt else ""}{"" if darf_aendern else " disabled"}> '
                     f'{T("sensoren.haupt_boden") if haupt_art == "boden" else T("sensoren.haupt_klima")}</label>')
        else:
            rolle = ""
        # Zuordnung: Durchgang / Pflanze (nicht bei nur Temperatur), nur mitmessen, Kontrolle für einen anderen Sensor
        r, wert = sensor_rolle(c, s["id"], haupt_art)
        aktuell = f"k:{wert}" if r == "kontrolle" else ("m" if r == "mit" else str(wert))
        opt = []
        if not ist_haupt:
            opt.append(("m", T("sensoren.rolle_mit")))
        if art != "temp":
            opt.append(("0", T("sensor.keine_pflanze") if art == "boden" else T("klima.ganzer_grow")))
            opt += [(str(i), p.get("name") or T("pflanze.standardname", nr=i)) for i, p in pflanzen]
        if haupt_art == "klima" and not ist_haupt:
            opt += [(f'k:{x["id"]}', T("sensoren.rolle_kontrolle", name=sensor_name(c, x))) for x in liste
                    if x["id"] != s["id"] and sensor_gruppe(x) == "klima"]
        if darf_aendern:
            zuordnung = (f'<select name="rolle_{e(s["id"])}" aria-label="{e(T("sensoren.zuordnung"))}">' + "".join(
                f'<option value="{e(v)}"{" selected" if v == aktuell else ""}>{e(t)}</option>' for v, t in opt) + '</select>')
        else:
            zuordnung = f'<span class="klein">{e(sensor_rolle_text(c, s, liste))}</span>'
        rolle = f'<div style="display:flex;flex-direction:column;gap:4px">{rolle}{zuordnung}</div>'
        name = e(sensor_einstellung(c, s["id"], haupt_art, "name") or "")
        feld = (f'<input type="text" name="name_{e(s["id"])}" maxlength="{SENSOR_NAME_MAX}" value="{name}" '
                f'placeholder="{e(sensor_typ_text(s))}" style="width:100%;box-sizing:border-box">' if darf_aendern else (name or "–"))
        # Eine Zeile je Sensor, die auf schmalen Bildschirmen umbricht (statt einer Tabelle, die überläuft)
        zeilen.append(f'<div style="display:flex;flex-wrap:wrap;align-items:center;gap:6px 16px;padding:8px 0;'
                      f'border-bottom:1px solid var(--linie)"><div style="flex:1 1 200px;min-width:0">{feld}'
                      f'<div class="klein">{e(sensor_typ_text(s))}</div></div>'
                      f'<div style="flex:0 0 auto;white-space:nowrap;font-weight:600">{sensor_werte_text(c, s)}</div>'
                      f'<div style="flex:0 0 auto">{rolle}</div></div>')
    tabelle = "".join(zeilen) if zeilen else f'<p>{T("sensoren.kamera_keine")}</p>'
    knoepfe = ""
    if darf_aendern:
        knoepfe = ('<p style="display:flex;gap:8px;flex-wrap:wrap">'
                   + (f'<button name="aktion" value="speichern">{T("knopf.speichern")}</button>' if liste else "")
                   + (f'<button name="aktion" value="suchen" class="zweit" title="{e(T("sensoren.suchen_hilfe"))}">'
                      f'🔍 {T("sensoren.suchen")}</button>' if suchen_moeglich else "") + '</p>')
    suche = (f'<p class="klein" style="color:var(--warnung)">⏳ {T("sensoren.suche_laeuft")}</p>'
             if info.get("sensor_suche") else "")
    return (f'<div class="karte" id="sensor-namen"><h3 style="margin-top:0">🔌 {T("sensoren.titel")}</h3>'
            f'<p class="klein">{T("sensoren.hilfe")}</p>{suche}<form method="post" action="/klima/sensornamen">'
            f'<input type="hidden" name="sensorliste" value="1">{tabelle}{knoepfe}</form>'
            f'{sensoren_diagramm(c, liste)}</div>')


def sensoren_post(form):
    """Speichern der Karte „Sensoren an der Kamera“ oder Neu suchen. Gibt die Meldung zurück."""
    wert = lambda k: form.get(k, [""])[0].strip()
    cfg = lade_config()
    if wert("aktion") == "suchen":
        try:
            kamera_anfrage(cfg, "/sensoren/suchen?neu=1", 10)
        except Exception as e:
            raise ValueError(T("http.kamera_weg", fehler=e)) from None
        melde("Sensorsuche an der Kamera angestoßen (alle vergessen, neu suchen)")
        return T("sensoren.suche_gestartet")
    liste = sensor_liste()
    ids = {s["id"]: s for s in liste}
    for art in ("klima", "boden"):
        sid = wert(f"haupt_{art}")
        if sid:
            if sid not in ids or ("boden" if sensor_art(ids[sid]) == "boden" else "klima") != art \
                    or sensor_art(ids[sid]) == "temp":
                raise ValueError(T("sensoren.fehler_sensor"))
            sensor_haupt_wechseln(cfg, art, sid)
    haupt = sensor_haupt(cfg)
    extra = {k: dict(v) for k, v in (cfg.get("sensoren_extra") or {}).items() if isinstance(v, dict)}
    for sid, s in ids.items():
        if f"name_{sid}" not in form:
            continue
        name = re.sub(r"[\x00-\x1f\x7f]", "", wert(f"name_{sid}"))[:SENSOR_NAME_MAX].strip()
        art = "boden" if sensor_art(s) == "boden" else "klima"
        if haupt.get(art) == sid:
            cfg[f"{art}_sensor_name"] = name
        else:
            extra.setdefault(sid, {})["name"] = name
    # Zuordnung je Sensor (nach dem Hauptsensor-Wechsel: der neue Hauptsensor ist immer einem Ziel zugeordnet)
    for sid, s in ids.items():
        roh = wert(f"rolle_{sid}")
        if not roh:
            continue
        art = sensor_gruppe(s)
        e = extra.setdefault(sid, {}) if haupt.get(art) != sid else None
        if roh.startswith("k:") and art == "klima" and e is not None:
            e.pop("pflanze", None)
            e["kontrolle"] = roh[2:]
            continue
        if roh == "m" or roh.startswith("k:"):
            nr = None if e is not None else 0
        else:
            try:
                nr = int(roh)
            except ValueError:
                raise ValueError(T("klima.fehler_pflanze")) from None
            if not 0 <= nr <= len(cfg["pflanzen"]) or (sensor_art(s) == "temp" and e is not None):
                raise ValueError(T("klima.fehler_pflanze"))
        if e is None:
            cfg[f"{art}_sensor_pflanze"] = nr
        else:
            e.pop("kontrolle", None)
            if nr is None:
                e.pop("pflanze", None)
            else:
                e["pflanze"] = nr
    for k, e in extra.items():                      # Kontrolle: anderer, vorhandener Sensor, der selbst keine ist
        ziel = e.get("kontrolle")
        if ziel is None:
            continue
        if (k in haupt.values() or ziel == k or ziel not in ids or sensor_gruppe(ids[ziel]) != "klima"
                or (k in ids and sensor_gruppe(ids[k]) != "klima") or (extra.get(ziel) or {}).get("kontrolle")):
            raise ValueError(T("sensoren.fehler_kontrolle"))
    vorher = {k: (v or {}).get("kontrolle") for k, v in (cfg.get("sensoren_extra") or {}).items() if isinstance(v, dict)}
    cfg["sensoren_extra"] = extra
    for art in ("klima", "boden"):
        if f"{art}_sensor_pflanze" in form:
            try:
                nr = int(wert(f"{art}_sensor_pflanze") or 0)
            except ValueError:
                raise ValueError(T("klima.fehler_pflanze")) from None
            if not 0 <= nr <= len(cfg["pflanzen"]):
                raise ValueError(T("klima.fehler_pflanze"))
            cfg[f"{art}_sensor_pflanze"] = nr
    speichere_config(cfg)
    if vorher != {k: v.get("kontrolle") for k, v in extra.items()}:
        n = sensor_neu_berechnen(cfg)               # Kontrolle neu oder weg: Abgleich und Sensorwerte ändern sich
        melde(f"Kontrollsensoren geändert, {n} Sensorwert(e) neu berechnet")
    ausloesen("sensor.geaendert", kamera=P().id)        # z. B. Displays sofort neu beschicken
    return T("meldung.gespeichert")


# ------------------------------------------------------------------ weitere Sensoren: Abgleich und Einmessen
def sensoren_extra_abgleich_html(c):
    """Abgleich der weiteren Temperatur-Sensoren (unter der Karte des Hauptsensors), je Sensor aufklappbar."""
    haupt = sensor_haupt(c).get("klima")
    andere = [s for s in sensor_liste() if sensor_art(s) in ("klima", "temp") and s["id"] != haupt]
    if not andere:
        return ""
    e = html.escape
    zahl = lambda v: f"{v:.1f}".replace(".", "," if SPRACHE["code"] == "de" else ".")
    teile = []
    for s in andere:
        pkt = [p for p in sensor_extra(c, s["id"]).get("ref") or [] if isinstance(p, dict)]
        mit_h = sensor_art(s) == "klima"
        f = sensor_formeln_fuer(c, s["id"])
        formeln = f'🌡 {e(formel_text("temp", f["temp"], "°C"))}' + (f'<br>💧 {e(formel_text("rlf", f["rlf"], "%"))}' if mit_h else "")
        zeilen = "".join(
            f'<tr><td class="klein">{e(datum_zeit_kurz(p["zeit"]))}</td><td>{zahl(p["roh"][0])} → {zahl(p["ref"][0])} °C</td>'
            + (f'<td>{zahl(p["roh"][1])} → {zahl(p["ref"][1])} %</td>' if mit_h and len(p["roh"]) > 1 else "<td></td>")
            + '<td>' + (f'<form method="post" action="/klima/sensor" style="margin:0"><input type="hidden" name="sensor" '
                        f'value="{e(s["id"])}"><input type="hidden" name="nr" value="{i}"><button class="gefahr" name="aktion" '
                        f'value="loeschen" title="{T("sensor.punkt_loeschen")}">🗑</button></form>' if darf("einstellungen") else "")
            + '</td></tr>' for i, p in enumerate(pkt))
        tabelle = f'<div style="overflow-x:auto"><table>{zeilen}</table></div>' if pkt else ""
        formular = ""
        if darf("einstellungen"):
            formular = (f'<form method="post" action="/klima/sensor"><input type="hidden" name="sensor" value="{e(s["id"])}">'
                        f'<div class="zwei" style="gap:0 12px"><div><label>{T("sensor.ref_temp")}</label>'
                        f'<input type="number" name="ref_temp" step="0.1" min="-20" max="60" inputmode="decimal" required></div>'
                        + (f'<div><label>{T("sensor.ref_rlf")}</label><input type="number" name="ref_rlf" step="0.1" min="1" '
                           f'max="100" inputmode="decimal" required></div>' if mit_h else "")
                        + f'</div><p><button name="aktion" value="punkt"{"" if sensor_rohwerte(s) else " disabled"}>'
                        f'➕ {T("sensor.punkt")}</button></p></form>')
        teile.append(f'<details style="margin-top:10px"><summary><b>{e(sensor_name(c, s))}</b> · {sensor_werte_text(c, s)}'
                     f'</summary>{kontrolle_hinweis_html(c, s["id"])}<p class="klein">{formeln}</p>{tabelle}{formular}</details>')
    return f'<h4 style="margin:14px 0 4px">{T("sensoren.weitere_abgleich")}</h4>' + "".join(teile)


def sensor_extra_post(form, sid):
    """Referenzpunkt eines weiteren Sensors aufnehmen oder löschen."""
    wert = lambda k: form.get(k, [""])[0].strip().replace(",", ".")
    cfg = lade_config()
    extra = {k: dict(v) for k, v in (cfg.get("sensoren_extra") or {}).items() if isinstance(v, dict)}
    pkt = [p for p in extra.get(sid, {}).get("ref") or [] if isinstance(p, dict)]
    if wert("aktion") == "loeschen":
        try:
            del pkt[int(wert("nr"))]
        except (ValueError, IndexError):
            raise ValueError(T("klima.fehler_zahl")) from None
        meldung = T("sensor.geloescht")
    elif wert("aktion") == "punkt":
        try:
            status = json.loads(kamera_anfrage(cfg, "/status", 10))
        except Exception as e:
            raise ValueError(T("http.kamera_weg", fehler=e)) from None
        kamera_info_merken(status)
        s = next((x for x in sensor_liste(status) if x["id"] == sid), None)
        w = sensor_rohwerte(s) if s else None
        if not w or "t" not in w:
            raise ValueError(T("sensoren.fehler_kein_wert"))
        try:
            ref = [round(float(wert("ref_temp")), 1)]
            if "h" in w:
                ref.append(round(float(wert("ref_rlf")), 1))
        except ValueError:
            raise ValueError(T("klima.fehler_zahl")) from None
        if not -20 <= ref[0] <= 60:
            raise ValueError(T("klima.fehler_temp"))
        if len(ref) > 1 and not 1 <= ref[1] <= 100:
            raise ValueError(T("klima.fehler_rlf"))
        roh = [w["t"]] + ([w["h"]] if "h" in w else [])
        pkt = (pkt + [{"zeit": datetime.now().replace(microsecond=0).isoformat(), "roh": roh, "ref": ref}])[-SENSOR_REF_MAX:]
        zahl = lambda v: f"{v:.1f}".replace(".", "," if SPRACHE["code"] == "de" else ".")
        meldung = T("sensoren.punkt_gespeichert", werte=" / ".join(zahl(v) for v in roh))
    else:
        return ""
    extra.setdefault(sid, {})["ref"] = pkt
    cfg["sensoren_extra"] = extra
    speichere_config(cfg)
    melde(f"Sensor-Abgleich {sid} geändert ({len(pkt)} Referenzpunkt(e))")
    return meldung


def sensoren_extra_boden_html(c):
    """Weitere Bodensensoren: Wert und Einmessen (trocken/nass), je Sensor aufklappbar."""
    haupt = sensor_haupt(c).get("boden")
    andere = [s for s in sensor_liste() if sensor_art(s) == "boden" and s["id"] != haupt]
    if not andere:
        return ""
    e = html.escape
    teile = []
    for s in andere:
        ex = sensor_extra(c, s["id"])
        w = sensor_rohwerte(s)
        knoepfe = ""
        if darf("einstellungen"):
            an = "" if w and w.get("da") else " disabled"
            knoepfe = (f'<form method="post" action="/klima/boden"><input type="hidden" name="sensor" value="{e(s["id"])}">'
                       f'<p class="klein">{T("sensoren.eingemessen", trocken=ex.get("trocken") or "–", nass=ex.get("nass") or "–")}</p>'
                       f'<p style="display:flex;gap:8px;flex-wrap:wrap"><button name="aktion" value="trocken"{an}>🏜 '
                       f'{T("boden.jetzt_trocken")}</button><button name="aktion" value="nass"{an}>💧 {T("boden.jetzt_nass")}'
                       f'</button></p></form>')
        teile.append(f'<details style="margin-top:10px"><summary><b>{e(sensor_name(c, s))}</b> · {sensor_werte_text(c, s, w)}'
                     f'</summary>{knoepfe}</details>')
    return f'<h4 style="margin:14px 0 4px">{T("sensoren.weitere_boden")}</h4>' + "".join(teile)


def boden_extra_post(form, sid):
    aktion = form.get("aktion", [""])[0]
    if aktion not in ("trocken", "nass"):
        return ""
    cfg = lade_config()
    try:
        status = json.loads(kamera_anfrage(cfg, "/status", 10))
    except Exception as e:
        raise ValueError(T("http.kamera_weg", fehler=e)) from None
    kamera_info_merken(status)
    s = next((x for x in sensor_liste(status) if x["id"] == sid), None)
    w = sensor_rohwerte(s) if s else None
    if not w or "mv" not in w or not w["da"]:
        raise ValueError(T("boden.fehlt"))
    extra = {k: dict(v) for k, v in (cfg.get("sensoren_extra") or {}).items() if isinstance(v, dict)}
    extra.setdefault(sid, {})[aktion] = w["mv"]
    cfg["sensoren_extra"] = extra
    speichere_config(cfg)
    melde(f"Bodensensor {sid} eingemessen: {aktion} = {w['mv']} mV")
    return T("boden.eingemessen_trocken", mv=w["mv"]) if aktion == "trocken" else T("boden.eingemessen_nass", mv=w["mv"])
