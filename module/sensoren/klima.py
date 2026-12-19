# Kern-Modul „sensoren“ von FloraSpec: Klimawerte erfassen und zeigen (Klima-Seite, VPD-Kachel, Warnungen).
# Läuft im gemeinsamen Namensraum (modul.json → "bausteine"); Regeln: bausteine/README.md, Abschnitt „Kern-Module“.
# Daten lesen, Abgleich rechnen und Richtwerte stehen im Kern (bausteine/klima.py, boden.py, sensoren.py), weil auch Displays,
# Steckdosen und Smart Home sie brauchen.

KLIMA_WARN_STUNDEN = 6               # Kälte-/Hitzewarnung je Art höchstens so oft, solange es nicht wieder passt


KLIMA_WARN_FRISCH = 2                # nur für Werte, die höchstens so viele Stunden alt sind (kein Alarm beim Nachtragen)


def klima_eintragen(temp, rlf, pflanze=0, zeit=None, quelle="manuell", roh=None, sensor=None):
    """Neuer Messwert. ValueError mit lesbarem Text bei unsinnigen Werten.
    roh: [Temperatur, Luftfeuchte] vom Sensor vor dem Abgleich (siehe sensor_abgleich in boden.py)."""
    try:
        temp = round(float(str(temp).replace(",", ".")), 1)
        rlf = round(float(str(rlf).replace(",", ".")), 1)
        pflanze = int(pflanze or 0)
    except ValueError:
        raise ValueError(T("klima.fehler_zahl")) from None
    if not -20 <= temp <= 60:
        raise ValueError(T("klima.fehler_temp"))
    if not 1 <= rlf <= 100:
        raise ValueError(T("klima.fehler_rlf"))
    if not 0 <= pflanze <= len(lade_config()["pflanzen"]):
        raise ValueError(T("klima.fehler_pflanze"))
    if zeit:
        try:
            zeit = datetime.fromisoformat(zeit).replace(second=0, microsecond=0)
        except ValueError:
            raise ValueError(T("klima.fehler_zeit")) from None
        if zeit > datetime.now() + timedelta(minutes=5):
            raise ValueError(T("klima.fehler_zukunft"))
    zeit = (zeit or datetime.now().replace(microsecond=0)).isoformat()
    e = {"id": secrets.token_hex(4), "zeit": zeit, "temp": temp, "rlf": rlf, "pflanze": pflanze, "quelle": quelle}
    if roh:
        e["roh"] = [round(float(roh[0]), 1), round(float(roh[1]), 1)]
    if sensor:
        e["sensor"] = sensor                    # welcher Sensor an der Kamera (für den Abgleich, siehe sensoren.py)
    k = _konto.get()
    if k and quelle == "manuell":                   # Sensor/Anzeige: kein Konto, auch wenn jemand das Foto auslöste
        e["konto"] = k["id"]
    with P().klima_sperre:
        liste = lade_klima()
        liste.append(e)
        liste.sort(key=lambda x: x["zeit"])
        speichere_klima(liste)
    klima_grenzen_pruefen(e)
    return e


def klima_grenzen_pruefen(e):
    """Kälte-/Hitzewarnung nach den Grenzen des Pflanzenprofils – drinnen wie draußen, auch ohne Richtwert-Vergleich.
    Nur für frische Werte; je Art höchstens alle KLIMA_WARN_STUNDEN Stunden. Erst wenn die Temperatur wieder
    mindestens 1 °C im Rahmen liegt, warnt die nächste Über-/Unterschreitung sofort."""
    c = lade_config()
    if not c.get("klima_warnen", True) or not c.get("grow_laeuft"):
        return
    p = grow_profil(c)
    if not p:
        return
    try:
        if datetime.now() - datetime.fromisoformat(e["zeit"]) > timedelta(hours=KLIMA_WARN_FRISCH):
            return
    except (KeyError, ValueError):
        return
    temp = e["temp"]
    for art, grenze, drueber, wieder_gut in (
            ("kaelte", p.get("kaelte"), lambda g: temp < g, lambda g: temp >= g + 1),
            ("hitze", p.get("hitze"), lambda g: temp > g, lambda g: temp <= g - 1)):
        if grenze is None:
            continue
        merker = f"{art}_gewarnt"
        if drueber(grenze):
            letzte = zustand(merker)
            try:
                if letzte and datetime.now() - datetime.fromisoformat(letzte) < timedelta(hours=KLIMA_WARN_STUNDEN):
                    continue
            except ValueError:
                pass
            zustand(merker, datetime.now().isoformat(timespec="seconds"))
            werte = {"temp": zahl_text(temp, 1), "grenze": zahl_text(grenze, 1), "profil": p["name"],
                     "fuer": klima_fuer_text(c, e.get("pflanze", 0))}
            if art == "kaelte":
                warnen("kaelte", "warn.kaelte", werte)
            else:
                warnen("hitze", "warn.hitze", werte)
        elif wieder_gut(grenze) and zustand(merker):
            zustand(merker, "")


def klima_loeschen(eid):
    with P().klima_sperre:
        liste = lade_klima()
        neu = [x for x in liste if x.get("id") != eid]
        if len(neu) != len(liste):
            speichere_klima(neu)


SENSOR_STILL_STD = 2                 # Klimasensor der Kamera liefert so lange nichts, obwohl die Kamera antwortet …


SENSOR_STILL_MIN = 20                # … und auch bei einem zweiten Abruf so viele Minuten später nicht: Warnung


def sensor_still_pruefen():
    """Nach jedem gelesenen /status: Hat der Klimasensor, der schon Werte geliefert hat, aufgehört? Nur wenn die
    Kamera antwortet – nachts ohne Abruf fehlen Werte, ohne dass etwas kaputt ist (daher die zweite Prüfung)."""
    c = lade_config()
    haupt = sensor_haupt(c).get("klima")
    if not haupt or not c.get("grow_laeuft") or c.get("modus") == "frei":
        return
    letzte = next((x for x in reversed(lade_klima()) if ist_haupt_eintrag(x, haupt)), None)
    if not letzte:
        return
    jetzt = datetime.now()
    if jetzt - datetime.fromisoformat(letzte["zeit"]) <= timedelta(hours=SENSOR_STILL_STD):
        if zustand("sensor_still_seit"):
            zustand("sensor_still_seit", "")
        if zustand("sensor_still_gewarnt"):
            zustand("sensor_still_gewarnt", False)
            warnungen_erledigen(lambda w: w["art"] == "sensor_still", "Sensor meldet wieder")
        return
    if zustand("sensor_still_gewarnt"):
        return
    seit = zustand("sensor_still_seit")
    if not seit:
        zustand("sensor_still_seit", jetzt.isoformat(timespec="seconds"))
    elif jetzt - datetime.fromisoformat(seit) >= timedelta(minutes=SENSOR_STILL_MIN):
        zustand("sensor_still_gewarnt", True)
        warnen("sensor_still", "warn.sensor_still", {"zeit": datum_zeit_kurz(letzte["zeit"])})


def klima_aus_status(status, nachpruefen=False):
    """Vorbereitet für einen Sensor an der Kamera (z. B. SHT31/BME280 am ESP32): Werte aus /status übernehmen.
    nachpruefen=True: Kontrollmessung nach einem Ausreißer-Verdacht (ohne Mindestabstand)."""
    if not isinstance(status, dict) or not lade_config()["grow_laeuft"]:
        return
    temp, rlf = sensor_wert(status, "temp"), sensor_wert(status, "rlf")
    if temp is None or rlf is None:
        return
    haupt = sensor_haupt(lade_config()).get("klima")
    letzte = next((x for x in reversed(lade_klima()) if ist_haupt_eintrag(x, haupt)), None)
    if (not nachpruefen and not ausreisser_offen("klima_kamera") and letzte
            and datetime.now() - datetime.fromisoformat(letzte["zeit"]) < timedelta(minutes=KLIMA_SENSOR_MIN - 5)):
        return
    try:
        roh = [round(float(temp), 1), round(float(rlf), 1)]
    except (TypeError, ValueError):
        return
    werte = dict(zip(("temp", "rlf"), sensor_abgleich(lade_config(), *roh)), roh=roh)
    for w in klima_plausibel(werte, "kamera", datetime.now().replace(microsecond=0)):
        try:
            klima_eintragen(w["temp"], w["rlf"], sensor_pflanze(lade_config(), "klima"), zeit=w["zeit"], quelle="kamera",
                            roh=w.get("roh"), sensor=status.get("sensor_klima"))
        except ValueError as e:
            melde(f"Sensorwert verworfen ({w['temp']} °C, {w['rlf']} %): {e}")


def licht_hinweis(c, ph):
    """Passt der Lichtplan (bei Tageslicht: die heutige Tageslänge) zu den Lichtstunden der Phase? Text oder ""."""
    if not ph or not ph.get("licht"):
        return ""
    von, bis = (zahl_text(v) for v in ph["licht"])
    st = licht_stunden(c)
    if st is not None:
        if ph["licht"][0] <= st <= ph["licht"][1]:
            return ""
        return T("klima.licht_passt_nicht", stunden=zahl_text(st), von=von, bis=bis)
    s = sonnenzeiten(c)
    if isinstance(s, tuple) and (s[1] - s[0]) / 60 < ph["licht"][0]:
        return T("klima.licht_tag_kurz", stunden=zahl_text((s[1] - s[0]) / 60), von=von, bis=bis)
    return ""


def klima_wert_html(wert, einheit, ziel=None, nachkomma=1):
    text = f"{wert:.{nachkomma}f} {einheit}".replace(".", "," if SPRACHE["code"] == "de" else ".")
    if not ziel:
        return text
    stufe = klima_stufe(wert, ziel)
    farbe = klima_farbe(wert, ziel, DISPLAY_NAH_KPA if einheit == "kPa" else None)
    zeichen = {"ok": "✓", "niedrig": "↓", "hoch": "↑"}[stufe]
    return f'<span style="color:{farbe};font-weight:600" title="{T("klima.stufe_" + stufe)}">{text} {zeichen}</span>'


def klima_farbe(wert, ziel, nah=None):
    """Grün im Richtwert, Orange knapp daneben (bis nah, sonst halbe Breite des Bereichs), Rot weiter daneben –
    wie auf dem Display. Zu niedrig ist genauso falsch wie zu hoch."""
    lo, hi = ziel
    if lo <= wert <= hi:
        return "var(--plus)"
    nah = nah if nah is not None else (hi - lo) / 2
    return "var(--warnung)" if min(abs(wert - lo), abs(wert - hi)) <= nah else "var(--gefahr)"


def klima_aktuell(c, liste):
    """Je Ziel (Grow, Pflanze) der neueste Wert: [(nr, eintrag)]."""
    neueste = {}
    for x in liste:
        neueste[x.get("pflanze", 0)] = x
    return sorted(neueste.items())


def klima_diagramm(c, liste, ziel):
    """VPD der letzten 14 Tage als kleines SVG, mit dem Richtwert-Band der Phase."""
    grenze = (datetime.now() - timedelta(days=14)).isoformat()
    punkte = [(datetime.fromisoformat(x["zeit"]), vpd_berechnen(x["temp"], x["rlf"], c.get("blatt_abweichung", 2.0)),
               x.get("pflanze", 0)) for x in liste if x["zeit"] >= grenze]
    if len(punkte) < 2:
        return f'<p class="klein">{T("klima.diagramm_wenig")}</p>'
    b, h, rand = 640, 220, 36
    t0, t1 = punkte[0][0], punkte[-1][0]
    spanne = max((t1 - t0).total_seconds(), 1)
    nacht = ziel.get("nacht") if ziel else None
    hoechst = max(2.0, max(v for _, v, _ in punkte) * 1.1, (ziel["vpd"][1] * 1.2) if ziel else 0,
                  (nacht["vpd"][1] * 1.2) if nacht else 0)
    x = lambda t: rand + (t - t0).total_seconds() / spanne * (b - rand - 10)
    y = lambda v: h - 24 - v / hoechst * (h - 34)
    svg = [f'<svg viewBox="0 0 {b} {h}" style="width:100%;max-width:{b}px;height:auto" role="img" '
           f'aria-label="{html.escape(T("klima.diagramm_titel"))}">']
    if ziel:
        svg.append(f'<rect x="{rand}" y="{y(ziel["vpd"][1]):.1f}" width="{b - rand - 10}" '
                   f'height="{y(ziel["vpd"][0]) - y(ziel["vpd"][1]):.1f}" fill="var(--plus)" opacity="0.15"/>')
    if nacht and nacht["vpd"] != ziel["vpd"]:
        svg.append(f'<rect x="{rand}" y="{y(nacht["vpd"][1]):.1f}" width="{b - rand - 10}" '
                   f'height="{y(nacht["vpd"][0]) - y(nacht["vpd"][1]):.1f}" fill="none" stroke="var(--akzent)" '
                   f'stroke-dasharray="5 4" opacity="0.8"/>'
                   f'<text x="{b - 12}" y="12" font-size="11" text-anchor="end" fill="var(--achse)">'
                   f'{html.escape(T("klima.diagramm_legende"))}</text>')
    for v in (0, 0.5, 1.0, 1.5, 2.0, 2.5, 3.0):
        if v <= hoechst:
            svg.append(f'<line x1="{rand}" x2="{b - 10}" y1="{y(v):.1f}" y2="{y(v):.1f}" stroke="var(--linie)" stroke-width="0.5"/>'
                       f'<text x="{rand - 4}" y="{y(v) + 4:.1f}" font-size="11" text-anchor="end" fill="var(--achse)">{v:g}</text>')
    for nr in sorted({p for _, _, p in punkte}):
        reihe = [(t, v) for t, v, p in punkte if p == nr]
        farbe = "var(--text)" if nr == 0 else pflanzen_farbe(nr)
        if len(reihe) > 1:
            svg.append(f'<polyline fill="none" stroke="{farbe}" stroke-width="2" points="'
                       + " ".join(f"{x(t):.1f},{y(v):.1f}" for t, v in reihe) + '"/>')
        svg += [f'<circle cx="{x(t):.1f}" cy="{y(v):.1f}" r="3" fill="{farbe}"/>' for t, v in reihe]
    svg.append(f'<text x="{rand}" y="{h - 6}" font-size="11" fill="var(--achse)">{t0:%d.%m. %H:%M}</text>'
               f'<text x="{b - 10}" y="{h - 6}" font-size="11" text-anchor="end" fill="var(--achse)">{t1:%d.%m. %H:%M}</text>'
               f'<text x="4" y="12" font-size="11" fill="var(--achse)">kPa</text></svg>')
    return "".join(svg)


def vpd_kachel(c):
    """Große Kachel in der Übersicht: aktueller VPD (neuester Wert für den ganzen Grow, sonst der neueste überhaupt)."""
    liste = lade_klima()
    if not liste:
        return (f'<a class="kachel" href="/klima#formular" style="text-decoration:none;color:inherit">'
                f'<div class="titel">💧 {T("vpd.titel")}</div><div class="zahl">–</div>'
                f'<div class="klein">{T("vpd.eintragen")}</div></a>')
    gesamt = [x for x in liste if not x.get("pflanze")]
    x = (gesamt or liste)[-1]
    ziel = klima_ziel(c, x["zeit"])
    vpd = vpd_berechnen(x["temp"], x["rlf"], c.get("blatt_abweichung", 2.0))
    zahl_t = lambda v, n: f"{v:.{n}f}".replace(".", "," if SPRACHE["code"] == "de" else ".")
    zahl = f'{zahl_t(vpd, 2)} <span style="font-size:.55em">kPa</span>'
    if ziel:
        stufe = klima_stufe(vpd, ziel["vpd"])
        farbe = klima_farbe(vpd, ziel["vpd"], DISPLAY_NAH_KPA)
        zeichen = {"ok": "✓", "niedrig": "↓", "hoch": "↑"}[stufe]
        zahl = (f'<span style="color:{farbe};white-space:nowrap">{zahl}</span>'
                f'<div style="font-size:15px;font-weight:600;color:{farbe}">{zeichen} {T("klima.stufe_" + stufe)}</div>')
    unter = T("vpd.werte", temp=zahl_t(x["temp"], 1), rlf=zahl_t(x["rlf"], 0), zeit=html.escape(datum_zeit_kurz(x["zeit"])))
    if x.get("pflanze"):
        unter += " · " + html.escape(klima_fuer_text(c, x["pflanze"]))
    if ziel:
        unter += "<br>" + ("🌙 " if ziel.get("ist_nacht") else "") + T("vpd.ziel", von=zahl_t(ziel["vpd"][0], 1), bis=zahl_t(ziel["vpd"][1], 1))
    try:
        if datetime.now() - datetime.fromisoformat(x["zeit"]) > timedelta(hours=VPD_ALT_STD):
            unter += f'<br><span style="color:var(--warnung)">⏱ {T("vpd.alt", n=VPD_ALT_STD)}</span>'
    except ValueError:
        pass
    return (f'<a class="kachel" href="/klima" style="text-decoration:none;color:inherit" title="{html.escape(T("vpd.erklaerung"))}">'
            f'<div class="titel">💧 {T("vpd.titel")}</div><div class="zahl">{zahl}</div><div class="klein">{unter}</div></a>')


def klima_karte():
    """Kleine Karte in der Übersicht: neueste Werte mit VPD (und Vergleich mit der Phase)."""
    c = lade_config()
    liste = lade_klima()
    zeilen = "".join(
        f'<div style="margin-top:6px"><b>{html.escape(klima_fuer_text(c, nr))}</b>: '
        f'{klima_wert_html(x["temp"], "°C", ziel and ziel["temp"])} · {klima_wert_html(x["rlf"], "%", ziel and ziel["rlf"], 0)} · '
        f'VPD {klima_wert_html(vpd_berechnen(x["temp"], x["rlf"], c.get("blatt_abweichung", 2.0)), "kPa", ziel and ziel["vpd"], 2)}'
        f' <span class="klein">({"🌙 " if ziel and ziel.get("ist_nacht") else ""}{html.escape(datum_zeit_kurz(x["zeit"]))})</span></div>'
        for nr, x in klima_aktuell(c, liste) for ziel in [klima_ziel(c, x["zeit"])])
    ph = grow_phase(c)
    phase = f' <span class="klein">· {html.escape(ph["name"])}</span>' if ph else ""
    hinweis = licht_hinweis(c, ph)
    hinweis = f'<div class="klein" style="margin-top:6px;color:var(--warnung)">💡 {html.escape(hinweis)}</div>' if hinweis else ""
    return (f'<div class="karte"><div style="display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap">'
            f'<h3 style="margin:0">🌡 {T("klima.titel")}{phase}{hilfe_knopf("klima")}</h3>'
            f'<a href="/klima#formular"><button type="button">{T("klima.eintragen_kurz")}</button></a></div>'
            + (zeilen or f'<p class="klein">{T("klima.leer_kurz")}</p>') + hinweis + '</div>')


def seite_klima(meldung="", fehler=False):
    c = lade_config()
    e = html.escape
    liste = lade_klima()
    ziel = klima_ziel(c)
    phase_ziel = grow_phase(c) if ziel else None     # mit Tag- und Nachtwerten (Diagramm, Richtwerte)
    profile = lade_profile()
    profil = grow_profil(c, profile)
    abw = c.get("blatt_abweichung", 2.0)
    meldung = f'<p class="{"minus" if fehler else "plus"}"><b>{e(meldung)}</b></p>' if meldung else ""
    fuer = "".join(f'<option value="{i}">{e(klima_fuer_text(c, i))}</option>' for i in range(0, len(c["pflanzen"]) + 1))
    jetzt = datetime.now().strftime("%Y-%m-%dT%H:%M")
    eintragen = f"""<div class="karte" id="formular"><h3 style="margin-top:0">🌡 {T("klima.eintragen")}{hilfe_knopf("klima")}</h3>{meldung}
<form method="post" action="/klima"><div class="zwei" style="gap:0 12px">
<div><label>{T("klima.temp")}</label><input type="number" name="temp" step="0.1" min="-20" max="60" required inputmode="decimal"></div>
<div><label>{T("klima.rlf")}</label><input type="number" name="rlf" step="0.1" min="1" max="100" required inputmode="decimal"></div></div>
<div class="zwei" style="gap:0 12px"><div><label>{T("klima.fuer")}</label><select name="pflanze">{fuer}</select></div>
<div><label>{T("klima.zeit")}</label><input type="datetime-local" name="zeit" value="{jetzt}" max="{jetzt}"></div></div>
<p><button>➕ {T("klima.eintragen_knopf")}</button></p></form></div>"""
    aktuell = "".join(
        f'<tr><td style="text-align:left">{e(klima_fuer_text(c, nr))}</td><td>{klima_wert_html(x["temp"], "°C", ziel and ziel["temp"])}</td>'
        f'<td>{klima_wert_html(x["rlf"], "%", ziel and ziel["rlf"], 0)}</td>'
        f'<td>{klima_wert_html(vpd_berechnen(x["temp"], x["rlf"], abw), "kPa", ziel and ziel["vpd"], 2)}</td>'
        f'<td class="klein">{"🌙 " if ziel and ziel.get("ist_nacht") else ""}{e(datum_zeit_kurz(x["zeit"]))}</td></tr>'
        for nr, x in klima_aktuell(c, liste) for ziel in [klima_ziel(c, x["zeit"])])
    kopf = (f'<tr><th style="text-align:left">{T("klima.fuer")}</th><th>{T("klima.temp_kurz")}</th><th>{T("klima.rlf_kurz")}</th>'
            f'<th>VPD</th><th>{T("klima.zeit")}</th></tr>')
    soll = ""
    if phase_ziel:
        z = lambda b, n=1: f"{zahl_text(b[0], n)}–{zahl_text(b[1], n)}"
        nacht = phase_ziel.get("nacht")
        jetzt_nacht = bool(ziel.get("ist_nacht"))
        jetzt = f' <b>({T("klima.jetzt")})</b>'
        text = T("klima.soll", phase=e(phase_ziel["name"]), temp=z(phase_ziel["temp"]), rlf=z(phase_ziel["rlf"]),
                 vpd=z(phase_ziel["vpd"], 2))
        soll = f'<p class="klein">🎯 {("☀ " if nacht else "") + text}{jetzt if nacht and not jetzt_nacht else ""}'
        if nacht:
            soll += (f'<br>🌙 {T("klima.soll_nacht", temp=z(nacht["temp"]), rlf=z(nacht["rlf"]), vpd=z(nacht["vpd"], 2))}'
                     f'{jetzt if jetzt_nacht else ""}')
            if tageszeit(c, datetime.now()) is None:
                unbekannt = "klima.nacht_unbekannt" if klima_tageszeit(c, datetime.now()) is None else "klima.nacht_angenommen"
                soll += f'<br><span style="color:var(--warnung)">{T(unbekannt)}</span>'
        if phase_ziel.get("licht"):
            soll += "<br>💡 " + T("klima.soll_licht", von=zahl_text(phase_ziel["licht"][0]), bis=zahl_text(phase_ziel["licht"][1]))
        hinweis = licht_hinweis(c, phase_ziel)
        if hinweis:
            soll += f' <span style="color:var(--warnung)">– {e(hinweis)}</span>'
        soll += "</p>"
    uebersicht = f"""<div class="karte"><h3 style="margin-top:0">📊 {T("klima.aktuell")}</h3>{soll}
{f'<div style="overflow-x:auto"><table>{kopf}{aktuell}</table></div>' if aktuell else f'<p class="klein">{T("klima.leer")}</p>'}
{klima_diagramm(c, liste, phase_ziel) if liste else ""}</div>"""
    namen = {k["id"]: konto_name(k) for k in lade_konten()}
    zeilen = "".join(
        f'<tr><td class="klein">{e(datum_zeit_kurz(x["zeit"]))}</td><td style="text-align:left">{e(klima_fuer_text(c, x.get("pflanze", 0)))}</td>'
        f'<td>{klima_wert_html(x["temp"], "°C", ziel and ziel["temp"])}</td><td>{klima_wert_html(x["rlf"], "%", ziel and ziel["rlf"], 0)}</td>'
        f'<td>{klima_wert_html(vpd_berechnen(x["temp"], x["rlf"], abw), "kPa", ziel and ziel["vpd"], 2)}</td>'
        f'<td class="klein" style="text-align:left">{T("klima.quelle_" + x.get("quelle", "manuell")) if x.get("quelle") in KLIMA_QUELLEN else e(str(x.get("quelle")))}'
        f'{" · " + e(namen.get(x.get("konto"), "")) if x.get("konto") in namen else ""}</td>'
        f'<td><form method="post" action="/klima/loeschen" style="margin:0" onsubmit="return confirm({e(json.dumps(T("klima.loeschen_frage")))})">'
        f'<input type="hidden" name="id" value="{e(x.get("id", ""))}"><button class="gefahr" title="{T("klima.loeschen")}">🗑</button></form></td></tr>'
        for x in reversed(liste[-300:]) for ziel in [klima_ziel(c, x["zeit"])])
    verlauf = (f'<div class="karte"><h3 style="margin-top:0">📋 {T("klima.verlauf", n=len(liste))}</h3>'
               f'<div style="overflow-x:auto"><table><tr><th>{T("klima.zeit")}</th><th style="text-align:left">{T("klima.fuer")}</th>'
               f'<th>{T("klima.temp_kurz")}</th><th>{T("klima.rlf_kurz")}</th><th>VPD</th><th style="text-align:left">{T("klima.quelle")}</th><th></th></tr>'
               f'{zeilen}</table></div></div>') if liste else ""
    return seite(T("klima.titel"), eintragen + uebersicht + boden_karte(c) + sensor_namen_karte(c) + (sensor_abgleich_karte(c) if darf("einstellungen") or c.get("sensor_ref") else "") + (anzeige_karte() if darf("einstellungen") and modul_an("tracker") else "") + klima_einstellung_karte(c) + verlauf,
                 aktiv="klima")


def klima_plausibel(werte, quelle, zeit, kam=None):
    """Automatische Klimawerte (Sensor, Anzeige): Fällt ein Wert aus dem Rahmen, wird er erst nach einer
    Kontrollmessung NACHMESSEN_MIN Minuten später geglaubt. Liefert die Liste der Werte zum Eintragen:
    [] (Verdacht offen), [werte] oder [verdacht, werte] (Sprung bestätigt)."""
    art = "klima_" + quelle
    offen = ausreisser_offen(art)
    nah = lambda a, b, teiler=1: all(abs(a[k] - b[k]) <= KLIMA_SPRUNG[k] / teiler for k in ("temp", "rlf"))
    haupt = sensor_haupt(lade_config()).get("klima") if quelle == "kamera" else None
    vorher = next((x for x in reversed(lade_klima()) if x.get("quelle") == quelle
                   and (quelle != "kamera" or ist_haupt_eintrag(x, haupt))), None)
    if vorher and zeit - datetime.fromisoformat(vorher["zeit"]) > timedelta(hours=3):
        vorher = None
    if offen:
        ausreisser_offen(art, loeschen=True)
        try:
            frisch = zeit - datetime.fromisoformat(offen["zeit"]) <= timedelta(hours=AUSREISSER_MAX_STD)
        except (KeyError, ValueError):
            frisch = False
        if frisch:
            if nah(werte, offen, 2):
                melde(f"Klimawert bestätigt ({werte['temp']:g} °C / {werte['rlf']:g} %)")
                return [offen, {**werte, "zeit": zeit.isoformat(timespec="seconds")}]
            if vorher and nah(werte, vorher):
                ausreisser_merken(art, offen["zeit"], {"temp": offen["temp"], "rlf": offen["rlf"],
                                                       "vorher": f'{vorher["temp"]:g} °C / {vorher["rlf"]:g} %',
                                                       "nachher": f'{werte["temp"]:g} °C / {werte["rlf"]:g} %'})
                melde(f"Ausreißer: {offen['temp']:g} °C / {offen['rlf']:g} % um {offen['zeit'][11:16]} – "
                      f"Kontrolle zeigt {werte['temp']:g} °C / {werte['rlf']:g} %, wird nicht eingetragen")
                return [{**werte, "zeit": zeit.isoformat(timespec="seconds")}]
    if vorher and not nah(werte, vorher):
        ausreisser_offen(art, {**werte, "zeit": zeit.isoformat(timespec="seconds")})
        melde(f"Klimawert {werte['temp']:g} °C / {werte['rlf']:g} % weicht stark ab – Kontrollmessung in {nachmessen_text()}")
        if modul_an("kamera"):
            nachmessen_planen(kam or P(), quelle)
        else:
            threading.Timer(NACHMESSEN_MIN * 60, (kam or P()).wecker("status").set).start()
        return []
    return [{**werte, "zeit": zeit.isoformat(timespec="seconds")}]
