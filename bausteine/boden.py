# Baustein von FloraSpec: Sensoren an der Kamera (ab Firmware floraspec-14) – Bodenfeuchte, Abgleich von
# Temperatur/Luftfeuchte über Referenzpunkte – und Messwerte aus dem Kameraspeicher.
# Kein eigenständiges Modul: floraspec.py lädt alle Bausteine der Reihe nach in einen gemeinsamen
# Namensraum (wie früher die eine große Datei). Reihenfolge und Übersicht: bausteine/README.md

# Ein kapazitiver Sensor an der Kamera liefert in /status "boden_mv" (kleiner = feuchter) und "boden_da" (Sensor
# steckt). FloraSpec merkt den Wert bei jedem Foto (höchstens alle KLIMA_SENSOR_MIN Minuten) in boden.json des
# Grows. Prozent gibt es erst nach dem Einmessen: einmal „trocken“ (Sensor in der Luft oder trockene Erde) und
# einmal „nass“ (Wasserglas oder frisch gegossen) – dazwischen liegt 0–100 %.
# Mit Fotospeicher schreibt die Kamera Temperatur, Luftfeuchte und Bodenwert alle 10 Min. auch auf ihren Speicher;
# messwerte_abholen() holt sie mit den Fotos nach (Lücken, in denen FloraSpec nicht erreichbar war).
BODEN_MAX = 20000
BODEN_ALT_STD = 6                     # älterer Wert: Hinweis
BODEN_MIN_ABSTAND_MV = 200            # trocken und nass müssen sich so weit unterscheiden
MESSWERTE_FIRMWARE = 14               # ab dieser Kamera-Firmware gibt es /puffer/messwerte


def lade_boden(ordner=None):
    return [x for x in json_lesen((ordner or P().ordner) / "boden.json", []) if isinstance(x, dict) and "mv" in x]


def boden_eintragen(mv, zeit=None, quelle="kamera"):
    e = {"zeit": (zeit or datetime.now().replace(microsecond=0)).isoformat(timespec="seconds"), "mv": int(mv),
         "quelle": quelle}
    with P().klima_sperre:
        liste = lade_boden()
        liste.append(e)
        liste.sort(key=lambda x: x["zeit"])
        json_schreiben(P().ordner / "boden.json", liste[-BODEN_MAX:])
        spiegel_aktualisieren("boden", liste[-BODEN_MAX:])
    return e


def boden_prozent(c, mv):
    """0–100 nach dem Einmessen, sonst None."""
    tr, na = c.get("boden_trocken_mv") or 0, c.get("boden_nass_mv") or 0
    if not tr or not na or tr - na < BODEN_MIN_ABSTAND_MV or mv is None:
        return None
    return max(0.0, min(100.0, (tr - mv) / (tr - na) * 100))


def boden_aus_status(status):
    """Bodenwert aus /status übernehmen (nur mit laufendem Grow und gestecktem Sensor)."""
    if not isinstance(status, dict) or status.get("boden_da") is not True:
        return
    mv = status.get("boden_mv")
    if not isinstance(mv, int) or isinstance(mv, bool) or not 0 < mv < 4000:
        return
    c = lade_config()
    if not c["grow_laeuft"] or c.get("modus") == "frei":
        return
    liste = lade_boden()
    if liste and datetime.now() - datetime.fromisoformat(liste[-1]["zeit"]) < timedelta(minutes=KLIMA_SENSOR_MIN - 5):
        return
    boden_eintragen(mv)
    boden_pruefen(c)


def boden_pruefen(c):
    """Warnung „Erde trocken“: zwei Werte hintereinander unter der Grenze; zurück, sobald es wieder 10 % darüber ist."""
    if not c.get("boden_warnen"):
        return
    liste = lade_boden()[-2:]
    werte = [boden_prozent(c, x["mv"]) for x in liste]
    if len(werte) < 2 or None in werte:
        return
    grenze = int(c.get("boden_warn_prozent") or 25)
    if all(p < grenze for p in werte) and not zustand("boden_trocken"):
        zustand("boden_trocken", True)
        warnen("boden_trocken", "warn.boden_trocken", {"prozent": f"{werte[-1]:.0f}", "grenze": grenze})
    elif werte[-1] >= grenze + 10 and zustand("boden_trocken"):
        zustand("boden_trocken", False)
        warnungen_erledigen(lambda w: w["art"] == "boden_trocken", "Erde wieder feucht")


def kamera_firmware_nr(info=None):
    m = re.search(r"(\d+)$", str((info if info is not None else kamera_info()).get("firmware") or ""))
    return int(m.group(1)) if m else 0


def messwerte_abholen(cfg, nur_alle_min=0):
    """Messwerte aus dem Kameraspeicher (Firmware ab floraspec-14) nachtragen. Gibt die Anzahl neuer Einträge zurück.
    Klimawerte nur, wo FloraSpec selbst keinen Sensorwert hat (mind. KLIMA_SENSOR_MIN - 5 Min. Abstand), und nicht
    dichter als das; Bodenwerte ebenso. Bereits geholte Zeilen merkt sich puffer.json („mess_bis“)."""
    if kamera_firmware_nr() < MESSWERTE_FIRMWARE or not cfg["grow_laeuft"] or cfg.get("modus") == "frei":
        return 0
    z = puffer_zustand()
    if nur_alle_min and not z.get("an"):
        return 0                                    # Fotospeicher aus: die Kamera schreibt keine Messwerte
    if nur_alle_min and time.time() - float(z.get("mess_geholt") or 0) < nur_alle_min * 60:
        return 0
    puffer_zustand_merken(mess_geholt=int(time.time()))
    start = cfg.get("grow_start") or ""
    abstand = timedelta(minutes=KLIMA_SENSOR_MIN - 5)
    klima_zeiten = [datetime.fromisoformat(x["zeit"]) for x in lade_klima()
                    if ist_haupt_eintrag(x, sensor_haupt(cfg).get("klima"))]
    boden_zeiten = [datetime.fromisoformat(x["zeit"]) for x in lade_boden()]
    sw_zeiten = [datetime.fromisoformat(x["zeit"]) for x in lade_sensorwerte()]
    haupt = sensor_haupt(cfg)
    frei = lambda zeiten, t: all(abs(t - v) >= abstand for v in zeiten)
    bis = int(z.get("mess_bis") or 0)
    neu = 0
    for _ in range(1000):
        roh = kamera_anfrage(cfg, f"/puffer/messwerte?ab={bis}", 30)
        zeilen = roh.decode("utf-8", "replace").splitlines()
        if not zeilen:
            break
        for z in zeilen:
            teile = z.split(",")
            if len(teile) not in (8, 9):            # 9. Spalte ab floraspec-17: alle Sensoren (sensor_csv_lesen)
                continue
            try:
                t = int(teile[0])
            except ValueError:
                continue
            bis = max(bis, t)
            zeit = datetime.fromtimestamp(t).replace(microsecond=0)
            if zeit.isoformat() < start or zeit > datetime.now() + timedelta(minutes=5):
                continue
            klima_sensor = None
            if len(teile) == 9:                     # Klima/Boden nach den Hauptsensoren, die die Kamera nicht kennt
                alle = sensor_csv_lesen(teile[8])
                k, b = alle.get(haupt.get("klima"), {}), alle.get(haupt.get("boden"), {})
                teile[4:6] = [str(k["t"]), str(k["h"])] if "h" in k else ["", ""]
                teile[6:8] = [str(b["mv"]), "1" if b["da"] else "0"] if "mv" in b else ["", ""]
                klima_sensor = haupt.get("klima") if "h" in k else None
                if alle and frei(sw_zeiten, zeit):
                    sensorwerte_eintragen(zeit, alle)
                    sw_zeiten.append(zeit)
            try:
                if teile[4] and teile[5] and frei(klima_zeiten, zeit):
                    roh = [float(teile[4]), float(teile[5])]
                    temp, rlf = sensor_abgleich(cfg, *roh)
                    klima_eintragen(temp, rlf, sensor_pflanze(cfg, "klima"), zeit=zeit.isoformat(), quelle="kamera", roh=roh,
                                    sensor=klima_sensor)
                    klima_zeiten.append(zeit)
                    neu += 1
            except ValueError as e:
                melde(f"Messwert aus dem Kameraspeicher verworfen ({teile[4]} °C, {teile[5]} %): {e}")
            if teile[6] and teile[7] == "1" and frei(boden_zeiten, zeit):
                try:
                    mv = int(teile[6])
                except ValueError:
                    continue
                if 0 < mv < 4000:
                    boden_eintragen(mv, zeit)
                    boden_zeiten.append(zeit)
                    neu += 1
        puffer_zustand_merken(mess_bis=bis)
        if len(zeilen) < 1500:
            break
    if neu:
        melde(f"{neu} Messwert(e) aus dem Kameraspeicher nachgetragen")
    return neu


def boden_diagramm(c, liste):
    """Bodenfeuchte der letzten 14 Tage (in % nach dem Einmessen, sonst in mV, Achse umgedreht: oben = feucht)."""
    grenze = (datetime.now() - timedelta(days=14)).isoformat()
    punkte = [(datetime.fromisoformat(x["zeit"]), x["mv"]) for x in liste if x["zeit"] >= grenze]
    if len(punkte) < 2:
        return f'<p class="klein">{T("klima.diagramm_wenig")}</p>'
    prozent = boden_prozent(c, punkte[0][1]) is not None
    werte = [(t, boden_prozent(c, mv) if prozent else mv) for t, mv in punkte]
    b, h, rand = 640, 200, 44
    t0, t1 = werte[0][0], werte[-1][0]
    spanne = max((t1 - t0).total_seconds(), 1)
    if prozent:
        lo, hi, schritte, einheit = 0, 100, (0, 25, 50, 75, 100), "%"
    else:                                   # mV: feucht (klein) oben
        lo, hi = min(v for _, v in werte) - 100, max(v for _, v in werte) + 100
        schritte, einheit = [round(lo + (hi - lo) * i / 4, -1) for i in range(5)], "mV"
    x = lambda t: rand + (t - t0).total_seconds() / spanne * (b - rand - 10)
    y = (lambda v: h - 24 - (v - lo) / (hi - lo) * (h - 34)) if prozent else (lambda v: 10 + (v - lo) / (hi - lo) * (h - 34))
    svg = [f'<svg viewBox="0 0 {b} {h}" style="width:100%;max-width:{b}px;height:auto" role="img" '
           f'aria-label="{html.escape(T("boden.titel"))}">']
    if prozent and c.get("boden_warnen"):
        g = int(c.get("boden_warn_prozent") or 25)
        svg.append(f'<rect x="{rand}" y="{y(g):.1f}" width="{b - rand - 10}" height="{y(0) - y(g):.1f}" '
                   f'fill="var(--gefahr)" opacity="0.10"/>')
    for v in schritte:
        svg.append(f'<line x1="{rand}" x2="{b - 10}" y1="{y(v):.1f}" y2="{y(v):.1f}" stroke="var(--linie)" stroke-width="0.5"/>'
                   f'<text x="{rand - 4}" y="{y(v) + 4:.1f}" font-size="11" text-anchor="end" fill="var(--achse)">{v:g}</text>')
    svg.append('<polyline fill="none" stroke="#8a5a2b" stroke-width="2" points="'
               + " ".join(f"{x(t):.1f},{y(v):.1f}" for t, v in werte) + '"/>')
    svg.append(f'<text x="{rand}" y="{h - 6}" font-size="11" fill="var(--achse)">{t0:%d.%m. %H:%M}</text>'
               f'<text x="{b - 10}" y="{h - 6}" font-size="11" text-anchor="end" fill="var(--achse)">{t1:%d.%m. %H:%M}</text>'
               f'<text x="4" y="12" font-size="11" fill="var(--achse)">{einheit}</text></svg>')
    return "".join(svg)


def boden_karte(c):
    """Karte auf der Klima-Seite – nur wenn die Kamera einen Bodensensor meldet oder schon Werte da sind."""
    info = kamera_info()
    liste = lade_boden()
    if not liste and "boden_mv" not in info:
        return ""
    e = html.escape
    jetzt_mv = info.get("boden_mv") if info.get("boden_da") else None
    letzter = liste[-1] if liste else None
    mv = jetzt_mv if jetzt_mv is not None else (letzter["mv"] if letzter else None)
    p = boden_prozent(c, mv)
    if mv is None:
        gross = f'<div class="zahl">–</div><p class="klein" style="color:var(--warnung)">{T("boden.fehlt")}</p>'
    else:
        gross = (f'<div style="font-size:28px;font-weight:700">{f"{p:.0f} %" if p is not None else f"{mv} mV"}</div>'
                 f'<div class="klein">{T("boden.roh", mv=mv)}'
                 + (f' · {e(datum_zeit_kurz(info["zeit"]))}' if jetzt_mv is not None and info.get("zeit")
                    else f' · {e(datum_zeit_kurz(letzter["zeit"]))}' if letzter else "") + '</div>')
        if p is None:
            gross += f'<p class="klein" style="color:var(--warnung)">{T("boden.nicht_eingemessen")}</p>'
        if info.get("boden_mv") is not None and not info.get("boden_da"):
            gross += f'<p class="klein" style="color:var(--warnung)">{T("boden.fehlt")}</p>'
        if letzter and jetzt_mv is None and datetime.now() - datetime.fromisoformat(letzter["zeit"]) > timedelta(hours=BODEN_ALT_STD):
            gross += f'<p class="klein" style="color:var(--warnung)">⏱ {T("vpd.alt", n=BODEN_ALT_STD)}</p>'
    einmessen = ""
    if darf("einstellungen"):
        tr, na = c.get("boden_trocken_mv") or "", c.get("boden_nass_mv") or ""
        knopf = lambda art, text: (f'<button name="aktion" value="{art}"{"" if jetzt_mv is not None else " disabled"}>{text}</button>')
        einmessen = (f'<form method="post" action="/klima/boden"><h4 style="margin:14px 0 4px">{T("boden.einmessen")}</h4>'
                     f'<p class="klein">{T("boden.einmessen_hilfe")}</p>'
                     f'<p style="display:flex;gap:8px;flex-wrap:wrap">{knopf("trocken", "🏜 " + T("boden.jetzt_trocken"))}'
                     f'{knopf("nass", "💧 " + T("boden.jetzt_nass"))}</p>'
                     f'<div class="zwei" style="gap:0 12px"><div><label>{T("boden.trocken_mv")}</label>'
                     f'<input type="number" name="boden_trocken_mv" min="0" max="4000" value="{tr}"></div>'
                     f'<div><label>{T("boden.nass_mv")}</label><input type="number" name="boden_nass_mv" min="0" max="4000" value="{na}"></div></div>'
                     f'<label><input type="checkbox" name="boden_warnen"{" checked" if c.get("boden_warnen") else ""}> {T("boden.warnen")}</label>'
                     f'<label>{T("boden.warn_prozent")}</label><input type="number" name="boden_warn_prozent" min="5" max="80" '
                     f'value="{int(c.get("boden_warn_prozent") or 25)}">'
                     f'<p><button name="aktion" value="speichern">{T("knopf.speichern")}</button></p></form>')
    return (f'<div class="karte" id="boden"><h3 style="margin-top:0">🟫 {T("boden.titel")}</h3>{gross}'
            f'{boden_diagramm(c, liste) if liste else ""}{einmessen}{sensoren_extra_boden_html(c)}</div>')


def boden_post(form):
    """Einmessen (aktueller Wert der Kamera) oder Werte/Warnung speichern. Gibt die Meldung zurück."""
    wert = lambda k: form.get(k, [""])[0].strip()
    cfg = lade_config()
    if wert("sensor") and wert("sensor") != sensor_haupt(cfg).get("boden"):
        return boden_extra_post(form, wert("sensor"))
    aktion = wert("aktion")
    if aktion in ("trocken", "nass"):
        try:
            status = json.loads(kamera_anfrage(cfg, "/status", 10))
        except Exception as e:
            raise ValueError(T("http.kamera_weg", fehler=e)) from None
        kamera_info_merken(status)
        if status.get("boden_da") is not True or not isinstance(status.get("boden_mv"), int):
            raise ValueError(T("boden.fehlt"))
        cfg[f"boden_{aktion}_mv"] = status["boden_mv"]
        speichere_config(cfg)
        melde(f"Bodensensor eingemessen: {aktion} = {status['boden_mv']} mV")
        return (T("boden.eingemessen_trocken", mv=status["boden_mv"]) if aktion == "trocken"
                else T("boden.eingemessen_nass", mv=status["boden_mv"]))
    def zahl(k, lo, hi):
        if not wert(k):
            return 0
        if not wert(k).isdigit() or not lo <= int(wert(k)) <= hi:
            raise ValueError(T("klima.fehler_zahl"))
        return int(wert(k))
    tr, na = zahl("boden_trocken_mv", 0, 4000), zahl("boden_nass_mv", 0, 4000)
    if tr and na and tr - na < BODEN_MIN_ABSTAND_MV:
        raise ValueError(T("boden.fehler_abstand", n=BODEN_MIN_ABSTAND_MV))
    cfg.update(boden_trocken_mv=tr, boden_nass_mv=na, boden_warnen="boden_warnen" in form,
               boden_warn_prozent=zahl("boden_warn_prozent", 5, 80) or 25)
    speichere_config(cfg)
    return T("meldung.gespeichert")


# ------------------------------------------------------------------ Abgleich Temperatur/Luftfeuchte (DHT22 & Co.)
# DHT22 sind ungenau. Abgleich über Referenzpunkte: Man liest ein gutes Hygrometer ab und trägt dessen Werte ein,
# FloraSpec nimmt dazu den aktuellen Rohwert der Kamera. Ein Punkt (oder Punkte zu dicht beieinander) = fester
# Ausgleich (Mittel der Abweichungen), sonst Ausgleichsgerade (kleinste Quadrate, Steigung 0,7–1,3, sonst wieder
# fester Ausgleich). Gespeichert wird je Wert der Rohwert ("roh"), damit sich alte Werte neu berechnen lassen.
SENSOR_REF_MAX = 10
SENSOR_SPANNE = {"temp": 3.0, "rlf": 10.0}      # so weit müssen Rohwerte auseinander liegen für eine Gerade


def _abgleich_formel(punkte, art):
    """[(roh, ref)] → (steigung, versatz)."""
    if not punkte:
        return 1.0, 0.0
    versatz = sum(ref - roh for roh, ref in punkte) / len(punkte)
    rohe = [roh for roh, _ in punkte]
    if len(punkte) < 2 or max(rohe) - min(rohe) < SENSOR_SPANNE[art]:
        return 1.0, versatz
    mx, my = sum(rohe) / len(punkte), sum(ref for _, ref in punkte) / len(punkte)
    sxx = sum((r - mx) ** 2 for r in rohe)
    m = sum((roh - mx) * (ref - my) for roh, ref in punkte) / sxx
    if not 0.7 <= m <= 1.3:
        return 1.0, versatz
    return m, my - m * mx


def haupt_formeln_manuell(c):
    """Abgleich des Hauptsensors aus seinen Referenzpunkten (sensor_ref)."""
    pkt = [p for p in c.get("sensor_ref") or [] if isinstance(p, dict)]
    return {art: _abgleich_formel([(p["roh"][i], p["ref"][i]) for p in pkt], art) for i, art in enumerate(("temp", "rlf"))}


def sensor_formeln(c):
    """Abgleich des Hauptsensors – mit Kontrollsensor (sensoren.py) aus den gemeinsamen Messungen."""
    haupt = sensor_haupt(c).get("klima")
    return sensor_formeln_fuer(c, haupt) if haupt else haupt_formeln_manuell(c)


def sensor_abgleich(c, temp, rlf):
    """Rohwerte des Sensors an der Kamera → abgeglichene Werte (gerundet, Luftfeuchte 1–100)."""
    f = sensor_formeln(c)
    t = f["temp"][0] * float(temp) + f["temp"][1]
    h = f["rlf"][0] * float(rlf) + f["rlf"][1]
    return round(t, 1), round(max(1.0, min(100.0, h)), 1)


def sensor_neu_berechnen(c):
    """Nach einer Änderung am Abgleich: alle Sensorwerte des Durchgangs mit Rohwert neu berechnen – je Sensor mit
    seinem eigenen Abgleich (Hauptsensor, weitere Sensoren, Kontrolle). Gibt die Anzahl geänderter Werte zurück."""
    n = 0
    haupt = sensor_haupt(c).get("klima")
    bekannt = set(c.get("sensoren_extra") or {}) | {haupt}
    formeln = {}
    with P().klima_sperre:
        liste = lade_klima()
        for x in liste:
            sid = x.get("sensor", haupt)
            if sid not in bekannt and sid is not None:  # Sensor ohne gespeicherte Einstellungen: Werte bleiben
                continue
            if x.get("quelle") == "kamera" and isinstance(x.get("roh"), list) and len(x["roh"]) == 2:
                if sid not in formeln:
                    formeln[sid] = sensor_formeln_fuer(c, sid) if sid else haupt_formeln_manuell(c)
                f = formeln[sid]
                t = round(f["temp"][0] * float(x["roh"][0]) + f["temp"][1], 1)
                h = round(max(1.0, min(100.0, f["rlf"][0] * float(x["roh"][1]) + f["rlf"][1])), 1)
                if (t, h) != (x["temp"], x["rlf"]):
                    x["temp"], x["rlf"] = t, h
                    n += 1
        if n:
            speichere_klima(liste)
    return n


def formel_text(art, f, einheit):
    m, b = f
    zahl = lambda v, k=1: f"{v:+.{k}f}".replace(".", "," if SPRACHE["code"] == "de" else ".")
    if abs(m - 1) < 1e-9:
        return T("sensor.formel_versatz", wert=zahl(b), einheit=einheit) if b else T("sensor.formel_keine")
    return T("sensor.formel_gerade", m=f"{m:.3f}", b=zahl(b, 2), einheit=einheit)


def sensor_abgleich_karte(c):
    """Karte auf der Klima-Seite – nur wenn die Kamera Temperatur/Luftfeuchte meldet oder schon abgeglichen ist."""
    info = kamera_info()
    pkt = c.get("sensor_ref") or []
    weitere = sensoren_extra_abgleich_html(c)
    if "temperatur" not in info and not pkt and not weitere:
        return ""
    e = html.escape
    zahl = lambda v, k=1: f"{v:.{k}f}".replace(".", "," if SPRACHE["code"] == "de" else ".")
    roh = (info.get("temperatur"), info.get("luftfeuchte"))
    jetzt = ""
    if roh[0] is not None and roh[1] is not None:
        t, h = sensor_abgleich(c, *roh)
        jetzt = (f'<p>{T("sensor.jetzt", roh_t=zahl(roh[0]), roh_h=zahl(roh[1]), t=zahl(t), h=zahl(h))}'
                 f' <span class="klein">({e(datum_zeit_kurz(info["zeit"])) if info.get("zeit") else ""})</span></p>')
    f = sensor_formeln(c)
    haupt = sensor_haupt(c).get("klima")
    formeln = (kontrolle_hinweis_html(c, haupt) if haupt else "") + (f'<p class="klein">🌡 {e(formel_text("temp", f["temp"], "°C"))}<br>💧 {e(formel_text("rlf", f["rlf"], "%"))}</p>')
    zeilen = "".join(
        f'<tr><td class="klein">{e(datum_zeit_kurz(p["zeit"]))}</td><td>{zahl(p["roh"][0])} → {zahl(p["ref"][0])} °C</td>'
        f'<td>{zahl(p["roh"][1])} → {zahl(p["ref"][1])} %</td><td>'
        + (f'<form method="post" action="/klima/sensor" style="margin:0"><input type="hidden" name="nr" value="{i}">'
           f'<button class="gefahr" name="aktion" value="loeschen" title="{T("sensor.punkt_loeschen")}">🗑</button></form>'
           if darf("einstellungen") else "") + '</td></tr>'
        for i, p in enumerate(pkt))
    tabelle = (f'<div style="overflow-x:auto"><table><tr><th>{T("klima.zeit")}</th><th>{T("klima.temp_kurz")}</th>'
               f'<th>{T("klima.rlf_kurz")}</th><th></th></tr>{zeilen}</table></div>') if pkt else ""
    formular = ""
    if darf("einstellungen"):
        formular = (f'<form method="post" action="/klima/sensor"><p class="klein">{T("sensor.hilfe")}</p>'
                    f'<div class="zwei" style="gap:0 12px"><div><label>{T("sensor.ref_temp")}</label>'
                    f'<input type="number" name="ref_temp" step="0.1" min="-20" max="60" inputmode="decimal" required></div>'
                    f'<div><label>{T("sensor.ref_rlf")}</label><input type="number" name="ref_rlf" step="0.1" min="1" max="100" '
                    f'inputmode="decimal" required></div></div>'
                    f'<p><button name="aktion" value="punkt"{"" if jetzt else " disabled"}>➕ {T("sensor.punkt")}</button></p></form>')
    return (f'<div class="karte" id="sensor-abgleich"><h3 style="margin-top:0">🎚 {T("sensor.titel")}</h3>'
            f'{jetzt}{formeln}{tabelle}{formular}{weitere}</div>')


def sensor_post(form):
    """Referenzpunkt aufnehmen (aktueller Rohwert der Kamera + eingetragene Referenz) oder löschen. Gibt die Meldung zurück."""
    wert = lambda k: form.get(k, [""])[0].strip().replace(",", ".")
    cfg = lade_config()
    if wert("sensor") and wert("sensor") != sensor_haupt(cfg).get("klima"):
        return sensor_extra_post(form, form.get("sensor", [""])[0].strip())
    pkt = [p for p in cfg.get("sensor_ref") or [] if isinstance(p, dict)]
    aktion = wert("aktion")
    if aktion == "loeschen":
        try:
            del pkt[int(wert("nr"))]
        except (ValueError, IndexError):
            raise ValueError(T("klima.fehler_zahl")) from None
        meldung = T("sensor.geloescht")
    elif aktion == "punkt":
        try:
            ref = [round(float(wert("ref_temp")), 1), round(float(wert("ref_rlf")), 1)]
        except ValueError:
            raise ValueError(T("klima.fehler_zahl")) from None
        if not -20 <= ref[0] <= 60:
            raise ValueError(T("klima.fehler_temp"))
        if not 1 <= ref[1] <= 100:
            raise ValueError(T("klima.fehler_rlf"))
        try:
            status = json.loads(kamera_anfrage(cfg, "/status", 10))
        except Exception as e:
            raise ValueError(T("http.kamera_weg", fehler=e)) from None
        kamera_info_merken(status)
        roh = [sensor_wert(status, "temp"), sensor_wert(status, "rlf")]
        if None in roh:
            raise ValueError(T("sensor.kein_wert"))
        pkt = (pkt + [{"zeit": datetime.now().replace(microsecond=0).isoformat(), "roh": roh, "ref": ref}])[-SENSOR_REF_MAX:]
        zahl = lambda v: f"{v:.1f}".replace(".", "," if SPRACHE["code"] == "de" else ".")
        meldung = T("sensor.gespeichert", t=zahl(roh[0]), h=zahl(roh[1]))
    else:
        return ""
    cfg["sensor_ref"] = pkt
    speichere_config(cfg)
    n = sensor_neu_berechnen(cfg)
    melde(f"Sensor-Abgleich geändert ({len(pkt)} Referenzpunkt(e)), {n} Sensorwert(e) neu berechnet")
    return meldung + (" " + T("sensor.neu_berechnet", n=n) if n else "")


# ------------------------------------------------------------------ Namen der Sensoren und ihre Pflanze
# Jeder Sensor an der Kamera bekommt einen Namen (z. B. „Zelt oben“) und eine Pflanze. Die Werte des Klima-Sensors
# gelten dann für diese Pflanze (sonst für den ganzen Grow); Name und Pflanze erscheinen auch auf dem Display.
SENSOR_NAME_MAX = 24


def sensor_pflanze(c, art):
    """Pflanze Nr. (1…), der der Sensor „klima“ oder „boden“ zugeordnet ist – 0 = ganzer Grow / keine Angabe."""
    try:
        nr = int(c.get(f"{art}_sensor_pflanze") or 0)
    except (TypeError, ValueError):
        return 0
    return nr if 0 <= nr <= len(c.get("pflanzen") or []) else 0


def sensor_namen_karte(c):
    """Karte auf der Klima-Seite – nur wenn die Kamera Sensoren meldet (oder schon benannt sind). Ab floraspec-17
    (Liste aller Sensoren) stattdessen die Karte „Sensoren an der Kamera“ (sensoren.py)."""
    info = kamera_info()
    if sensor_liste(info) or kamera_firmware_nr(info) >= SENSOREN_FIRMWARE:
        return sensoren_karte(c)
    klima_da = "temperatur" in info or bool(c.get("klima_sensor_name"))
    boden_da = "boden_mv" in info or bool(c.get("boden_sensor_name"))
    if not klima_da and not boden_da:
        return ""
    e = html.escape

    def zeile(art, titel, keine):
        nr = sensor_pflanze(c, art)
        optionen = f'<option value="0">{e(keine)}</option>' + "".join(
            f'<option value="{i}"{" selected" if i == nr else ""}>{e(p.get("name") or T("pflanze.standardname", nr=i))}</option>'
            for i, p in enumerate(c.get("pflanzen") or [], 1))
        return (f'<h4 style="margin:12px 0 4px">{titel}</h4><div class="zwei" style="gap:0 12px"><div><label>{T("sensor.name")}</label>'
                f'<input type="text" name="{art}_sensor_name" maxlength="{SENSOR_NAME_MAX}" value="{e(c.get(art + "_sensor_name") or "")}" '
                f'placeholder="{e(T("display.sensor_klima") if art == "klima" else T("display.sensor_boden"))}"></div>'
                f'<div><label>{T("sensor.pflanze")}</label><select name="{art}_sensor_pflanze">{optionen}</select></div></div>')
    felder = ((zeile("klima", "🌡 " + T("sensor.klima_sensor"), T("klima.ganzer_grow")) if klima_da else "")
              + (zeile("boden", "🟫 " + T("boden.titel"), T("sensor.keine_pflanze")) if boden_da else ""))
    knopf = f'<p><button>{T("knopf.speichern")}</button></p>' if darf("einstellungen") else ""
    return (f'<div class="karte" id="sensor-namen"><h3 style="margin-top:0">🏷 {T("sensor.namen_titel")}</h3>'
            f'<p class="klein">{T("sensor.namen_hilfe")}</p><form method="post" action="/klima/sensornamen">{felder}{knopf}</form></div>')


def sensor_namen_post(form):
    if "sensorliste" in form:
        return sensoren_post(form)
    wert = lambda k: form.get(k, [""])[0].strip()
    cfg = lade_config()
    for art in ("klima", "boden"):
        if f"{art}_sensor_name" in form or f"{art}_sensor_pflanze" in form:
            name = re.sub(r"[\x00-\x1f\x7f]", "", wert(f"{art}_sensor_name"))[:SENSOR_NAME_MAX].strip()
            try:
                nr = int(wert(f"{art}_sensor_pflanze") or 0)
            except ValueError:
                raise ValueError(T("klima.fehler_pflanze")) from None
            if not 0 <= nr <= len(cfg["pflanzen"]):
                raise ValueError(T("klima.fehler_pflanze"))
            cfg[f"{art}_sensor_name"], cfg[f"{art}_sensor_pflanze"] = name, nr
    speichere_config(cfg)
    ausloesen("sensor.geaendert", kamera=P().id)        # z. B. Displays sofort neu beschicken
    return T("meldung.gespeichert")
