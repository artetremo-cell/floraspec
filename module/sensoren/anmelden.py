# Kern-Modul „sensoren“ von FloraSpec: Seite „Alle Sensoren“, Menü, Einstellungen und Adressen.
# Läuft im gemeinsamen Namensraum (modul.json → "bausteine"); Regeln: bausteine/README.md, Abschnitt „Kern-Module“.
# Daten lesen, Abgleich rechnen und Richtwerte stehen im Kern (bausteine/klima.py, boden.py, sensoren.py), weil auch Displays,
# Steckdosen und Smart Home sie brauchen.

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
    if c.get("anzeige_an") and modul_an("tracker") and modul_an("freecam"):
        liste.append({"art": "anzeige", "sym": "📟", "name": T("anzeige.titel"), "anker": "anzeige", "kam": k})
    return liste


def alle_sensoren():
    return [s for k in KAMERAS.values() for s in sensoren_von(k)]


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


def sensor_leer_karte(art):
    return (f'<div class="karte"><h3 style="margin-top:0">{T("kachel." + art)}</h3><p>{T("sensor.keiner_" + art)}</p>'
            f'<p class="klein">{T("sensor.keiner_hilfe")}</p></div>')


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
    karten.append(haken_html("alle_sensoren"))     # z. B. Displays (Modul display)
    kopf = (f'<div class="karte"><h2 style="margin:0 0 6px">🌡 {T("nav.alle_sensoren")}{hilfe_knopf("klima")}</h2>'
            f'<p class="klein" style="margin:0">{T("sensoren.text")}</p></div>')
    return seite(T("nav.alle_sensoren"), kopf + "".join(karten), nachladen=True, aktiv="sensoren")


# ------------------------------------------------------------------ Messen: der Kern hat /status einer Kamera gelesen
def _sensoren_status(status):
    klima_aus_status(status)
    boden_aus_status(status)
    sensorwerte_aus_status(status)
    sensor_still_pruefen()


haken_anmelden("kamera_status", _sensoren_status)


def _status_schleife(kam):
    """Ohne Modul „kamera“ fragt niemand mehr das Gerät ab: dann holen sich die Sensoren ihre Werte hier selbst."""
    if modul_an("kamera"):
        return
    _aktuell.set(kam)
    fehler_gemeldet = False
    while True:
        minuten = 15
        try:
            c = lade_config()
            minuten = max(5, int(c.get("intervall_minuten") or 15))
            if c.get("kamera_url") and c["grow_laeuft"] and not pause_info():
                status = json.loads(kamera_anfrage(c, "/status", 8))
                kamera_info_merken(status)
                haken("kamera_status", status)
                fehler_gemeldet = False
        except KameraEntfernt:
            return
        except Exception as e:              # noqa: BLE001 – Gerät weg: nächster Versuch beim nächsten Mal
            if not fehler_gemeldet:
                melde(f"Sensoren: Gerät antwortet nicht ({str(e)[:200]})")
                fehler_gemeldet = True
            try:
                sensor_still_pruefen()
            except Exception as e2:         # noqa: BLE001
                melde(f"Sensoren: {e2!r}")
        kam.wecker("status").wait(minuten * 60)
        kam.wecker("status").clear()


kamera_faden_anmelden("sensoren", _status_schleife)


# ------------------------------------------------------------------ Adressen
def _klima_antwort(a, meldung, fehler=False):
    """Sensor-Karten stehen auf der Klima-Seite und in den Einstellungen: dorthin zurück, woher das Formular kam."""
    if a.wert("zurueck") == "einstellungen" and darf("einstellungen"):
        return seite_einstellungen(("⚠ " if fehler else "") + meldung)
    return seite_klima(meldung, fehler)


def _sensor_formular(fn):
    def post(a):
        try:
            meldung = fn(a.formular_alle)
        except ValueError as e:
            return _klima_antwort(a, str(e), True)
        return _klima_antwort(a, meldung)
    return post


def _klima_post(a):
    try:
        klima_eintragen(a.wert("temp"), a.wert("rlf"), a.wert("pflanze") or 0, a.wert("zeit") or None)
    except ValueError as e:
        return seite_klima(str(e), True)
    return Umleitung("/klima")


route("GET", "/sensoren", lambda a: seite_sensoren(), ALLE)
route("GET", "/klima", lambda a: seite_klima(), ALLE, ebene="kamera")
route("POST", "/klima", _klima_post, "klima", ebene="kamera")
route("POST", "/klima/loeschen", lambda a: klima_loeschen(a.wert("id")) or Umleitung("/klima"), "klima", ebene="kamera")
route("POST", "/klima/boden", _sensor_formular(boden_post), "einstellungen", ebene="kamera")
route("POST", "/klima/sensor", _sensor_formular(sensor_post), "einstellungen", ebene="kamera")
route("POST", "/klima/sensornamen", _sensor_formular(sensor_namen_post), "einstellungen", ebene="kamera")

menue_anmelden("uebersicht", _nav_sensoren, 200)
uebersicht_anmelden("kacheln", "vpd", lambda kid: vpd_kachel(lade_config()))
uebersicht_anmelden("bloecke", "klima", lambda kid: klima_karte())


def _sensor_thema(thema_name, karte):
    """Dieselbe Karte wie auf der Klima-Seite, nach dem Speichern zurück zu den Einstellungen."""
    return lambda: zurueck_einstellungen(karte(lade_config())) or sensor_leer_karte(thema_name)


einst_thema_anmelden("sensoren", "sensornamen", "🏷", _sensor_thema("sensornamen", sensor_namen_karte), "einstellungen", ort="k")
einst_thema_anmelden("sensoren", "boden", "🟫", _sensor_thema("boden", boden_karte), "einstellungen", ort="k", nach="sensornamen")
einst_thema_anmelden("sensoren", "abgleich", "🎚", _sensor_thema("abgleich", sensor_abgleich_karte), "einstellungen", ort="k", nach="boden")
einst_thema_anmelden("sensoren", "alle_sensoren", "📋", None, "einstellungen", ort="/sensoren")
HILFE_THEMEN.append("klima")
sprachschluessel_anmelden(lambda: {"sensoren.art_temp"})
