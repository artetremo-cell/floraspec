# Kern-Modul „kamera“ von FloraSpec: Bildeinstellungen, Foto machen, Livebild.
# Läuft im gemeinsamen Namensraum (modul.json → "bausteine"); Regeln: bausteine/README.md, Abschnitt „Kern-Module“.


_regler_gemeldet = set()


def belichtung_soll(cfg):
    """Alle Bildeinstellungen, wie die Kamera sie haben soll: Belichtung (Automatik mit Korrektur oder fest)
    und die Bildwerte (Helligkeit, Kontrast, Weißabgleich, Nachtmodus …)."""
    sensor = kamera_info().get("sensor") if _aktuell.get() else None
    soll = {}

    def setzen(k, var, standard):
        b = bereich(k, sensor)
        if var in sensor_bereiche(sensor) and b is None:
            return                                   # gibt es bei diesem Sensor nicht
        v = int(cfg.get(k, standard))
        soll[var] = min(b[1], max(b[0], v)) if b else v
    for k, var, _, _, std in BILD:
        setzen(k, var, std)
    if "special_effect" in soll:
        soll["special_effect"] = 0                   # Effekte nur in der Anzeige (CSS-Filter), nie im Foto
    if fokus_moeglich() and cfg.get("fokus_modus") in ("auto", "manuell"):
        soll["fokus"] = min(FOKUS_MAX, max(0, int(cfg.get("fokus_wert", STANDARD["fokus_wert"]))))
    if cfg.get("belichtung") == "manuell":
        soll.update(aec=0, agc=0)
        setzen("belichtungszeit", "aec_value", 300)
        setzen("verstaerkung", "agc_gain", 0)
    else:
        soll.update(aec=1, agc=1)
        setzen("helligkeit_korrektur", "ae_level", 0)
    return soll


def bild_werte_lesen(holen, streng=True, sensor=None):
    """Bild- und Belichtungswerte aus einem Formular bzw. den Testfoto-Parametern. holen(name) → Text oder None.
    streng: Fehler melden (Einstellungen speichern); sonst passend machen (Testfoto)."""
    neu = {"belichtung": "manuell" if holen("belichtung") == "manuell" else "auto",
           "belichtung_regeln": 1 if holen("belichtung_regeln") else 0}

    def zahl(k, lo, hi, titel):
        try:
            v = int(float((holen(k) or "").replace(",", ".")))
        except (ValueError, OverflowError):            # auch „inf“ und Zahlen jenseits von float
            if streng:
                raise ValueError(T("fehler.zahl", feld=titel)) from None
            return STANDARD.get(k, 0)
        if not lo <= v <= hi:
            if streng:
                raise ValueError(T("fehler.bereich", feld=titel, von=lo, bis=hi))
            v = min(hi, max(lo, v))
        return v
    titel = {"helligkeit_korrektur": T("form.helligkeit_korrektur"), "belichtungszeit": T("form.belichtungszeit"),
             "verstaerkung": T("form.verstaerkung")}
    for k in BELICHTUNG_BEREICH:
        lo, hi = bereich(k, sensor)
        neu[k] = zahl(k, lo, hi, titel[k])
    for k, _, art, auswahl, _ in BILD:
        if art == "schalter":
            neu[k] = 1 if holen(k) else 0
        elif art == "auswahl":
            v = holen(k)
            neu[k] = int(v) if v and v.lstrip("-").isdigit() and int(v) in auswahl else STANDARD[k]
        elif bereich(k, sensor) is not None and holen(k) is not None:
            neu[k] = zahl(k, *bereich(k, sensor), bild_titel(k))
    a = holen("foto_aufloesung")
    if a and a.isdigit() and int(a) in FOTO_AUFLOESUNGEN:
        neu["foto_aufloesung"] = int(a)
    return neu


def livebild(cfg):
    """Schnelles Bild in der aktuellen (kleinen) Auflösung der Kamera – zum Ausrichten, ohne umzuschalten."""
    if not P().foto_sperre.acquire(timeout=20):
        raise KameraFehler(T("kamera.beschaeftigt"))
    try:
        return kamera_anfrage(cfg, "/capture", 8)
    finally:
        P().foto_sperre.release()


# esp_reset_reason_t der ESP32-Firmware
NEUSTART_GRUENDE = {
    1: "Strom eingeschaltet / angesteckt", 2: "Reset-Taste", 3: "Neustart durch die Software (z. B. Selbstheilung)",
    4: "Absturz", 5: "Wachhund (Interrupt)", 6: "Wachhund (System hing)", 7: "Wachhund",
    9: "Spannungseinbruch (Netzteil/Kabel zu schwach)", 11: "über USB", 12: "über JTAG",
    14: "Stromstörung", 15: "Prozessor hing",
}


def neustart_pruefen(status):
    """Erkennt Neustarts der Kamera (Laufzeit wird kleiner) und protokolliert den Grund.
    Funktioniert nur mit der FloraSpec-Kamera-Firmware, die uptime_s/reset_grund meldet."""
    if "uptime_s" not in status:
        return
    jetzt = int(status["uptime_s"])
    vorher = json_lesen(P().laufzeit, {}).get("uptime_s")
    json_schreiben(P().laufzeit, {"uptime_s": jetzt, "reset_grund": status.get("reset_grund")})
    if vorher is not None and jetzt < vorher:
        grund = status.get("reset_grund")
        text = NEUSTART_GRUENDE.get(grund, f"Code {grund}" if grund is not None else "unbekannt")
        melde(f"Kamera wurde neu gestartet (vor {jetzt // 60} Min.) – Grund: {text}")


def bild_einstellungen_anwenden(cfg, status):
    """Belichtung und Bildregler, die von den Einstellungen abweichen, an die Kamera schicken. True = etwas geändert."""
    umgestellt = False
    for var, wert in belichtung_soll(cfg).items():
        if status.get(var) != wert:
            try:
                kamera_anfrage(cfg, f"/control?var={var}&val={wert}", 5)
                umgestellt = True
            except KameraHttpFehler as e:       # Sensor kennt die Einstellung nicht – Foto trotzdem machen
                if var not in _regler_gemeldet:
                    _regler_gemeldet.add(var)
                    melde(f"Kamera übernimmt die Einstellung {var}={wert} nicht ({e})")
    return umgestellt


def foto_machen(cfg, anzahl=1):
    """Holt Fotos in hoher Auflösung und stellt danach die alte Auflösung (fürs Livebild) wieder her.
    Die Auflösung wird nur einmal umgeschaltet, auch bei mehreren Fotos – häufiges Umschalten kann die
    ESP32-CAM aufhängen. Vorher wird die Belichtung (Automatik oder fest) eingestellt, falls nötig.
    Gibt eine Liste von (Zeitpunkt, JPEG-Daten) zurück."""
    status = {}
    try:
        status = json.loads(kamera_anfrage(cfg, "/status", 5))
        neustart_pruefen(status)
        kamera_info_merken(status)
        haken("kamera_status", status)       # Sensorwerte (Modul „sensoren“)
    except KameraFehler:
        raise                       # Passwort falsch / fremdes Zertifikat: gar nicht erst weiterprobieren
    except Exception:
        pass
    alt = status.get("framesize")
    ziel = cfg["foto_aufloesung"]
    try:
        umgestellt = bild_einstellungen_anwenden(cfg, status)
        if alt != ziel:
            kamera_anfrage(cfg, f"/control?var=framesize&val={ziel}", 5)
            umgestellt = True
        if umgestellt:
            time.sleep(1.5)
        # erste Bilder nach dem Umschalten verwerfen (Belichtung regelt nach)
        for _ in range(2):
            kamera_anfrage(cfg, "/capture")
        fotos = []
        for i in range(anzahl):
            if i:
                time.sleep(1.5)     # Kamera Luft lassen, eindeutige Dateinamen (Sekunden)
            zeit = datetime.now().replace(microsecond=0)
            daten = kamera_anfrage(cfg, "/capture")
            Image.open(io.BytesIO(daten)).verify()
            fotos.append((zeit, daten))
    finally:
        if alt is not None and alt != ziel:
            try:
                kamera_anfrage(cfg, f"/control?var=framesize&val={alt}", 5)
            except Exception:
                pass
    return fotos


def live_html():
    """Knopf „Livebild“: zeigt laufend frische Bilder der Kamera (zum Ausrichten), nur solange eingeschaltet."""
    return (f'<p><button type="button" id="live-knopf" {bei_ereignis("click", "liveUmschalten")}>📹 {T("live.an")}</button>{hilfe_knopf("livebild")}</p>'
            '<img id="live" alt="" style="max-width:100%;border-radius:8px;display:none">'
            + SKRIPT + 'var liveLauf=false;function liveUmschalten(){liveLauf=!liveLauf;var b=document.getElementById("live"),'
            'k=document.getElementById("live-knopf");k.textContent=liveLauf?' + json.dumps("⏹ " + T("live.aus")) + ':'
            + json.dumps("📹 " + T("live.an")) + ';b.style.display=liveLauf?"block":"none";if(liveLauf)liveNeu()}'
            'function liveNeu(){if(!liveLauf)return;var n=new Image();n.onload=function(){document.getElementById("live").src=n.src;'
            'setTimeout(liveNeu,300)};n.onerror=function(){setTimeout(liveNeu,3000)};n.src="live.jpg?t="+Date.now()}aktion({liveUmschalten:liveUmschalten})</script>')


def bild_titel(k):
    return {"bild_helligkeit": T("bild.helligkeit"), "bild_kontrast": T("bild.kontrast"),
            "bild_saettigung": T("bild.saettigung"), "bild_schaerfe": T("bild.schaerfe"),
            "bild_entrauschen": T("bild.entrauschen"), "bild_qualitaet": T("bild.qualitaet"),
            "bild_nachtmodus": T("bild.nachtmodus"), "bild_verstaerkung_max": T("bild.verstaerkung_max"),
            "bild_weissabgleich": T("bild.weissabgleich"), "bild_wb_verstaerkung": T("bild.wb_verstaerkung"),
            "bild_wb_modus": T("bild.wb_modus"), "bild_effekt": T("bild.effekt"), "bild_bpc": T("bild.bpc"),
            "bild_wpc": T("bild.wpc"), "bild_gamma": T("bild.gamma"), "bild_linse": T("bild.linse"),
            "bild_dcw": T("bild.dcw"), "bild_spiegeln": T("bild.spiegeln"),
            "bild_kopfueber": T("bild.kopfueber")}[k]


def bild_formular(c, testfoto=False):
    """Bild und Belichtung: alle Regler der früheren Kamera-Webseite, dauerhaft gespeichert und vor jedem
    Foto an die Kamera geschickt (auch nach einem Neustart der Kamera)."""
    e = html.escape
    art = {k: (a, b) for k, _, a, b, _ in BILD}
    info = kamera_info() if _aktuell.get() else {}
    sensor = info.get("sensor")

    def ganz(k, standard=None):
        # Nach einem Eingabefehler stehen hier die Texte aus dem Formular (form_werte): nie an int() scheitern
        try:
            return int(float(str(c.get(k, STANDARD[k] if standard is None else standard)).replace(",", ".")))
        except (TypeError, ValueError, OverflowError):
            return int(STANDARD[k] if standard is None else standard)

    def regler(k, lo, hi, titel=None):
        v = ganz(k)
        return (f'<label>{titel or bild_titel(k)}</label><div style="display:flex;gap:10px;align-items:center">'
                f'<input type="range" name="{k}" min="{lo}" max="{hi}" value="{v}" style="flex:1" '
                f'{bei_ereignis("input", "wertDaneben")}><output style="min-width:3em">{v}</output></div>')

    def schalter(k):
        return (f'<label><input type="checkbox" name="{k}" value="1"{" checked" if ganz(k) else ""}>'
                f' {bild_titel(k)}</label>')

    def auswahl(k, namen):
        v = ganz(k)
        return (f'<label>{bild_titel(k)}</label><select name="{k}">'
                + "".join(f'<option value="{w}"{" selected" if w == v else ""}>{e(n)}</option>'
                          for w, n in zip(art[k][1], namen)) + "</select>")

    def regler_k(k):
        b = bereich(k, sensor)
        return regler(k, *b) if b else ""
    manuell = c.get("belichtung") == "manuell"
    aufl = ganz("foto_aufloesung", 15)
    aufl_html = (f'<label>{T("bild.aufloesung")}</label><select name="foto_aufloesung">'
                 + "".join(f'<option value="{w}"{" selected" if w == aufl else ""}>{n}</option>'
                           for w, n in FOTO_AUFLOESUNGEN.items()) + "</select>")
    lo, hi = bereich("bild_verstaerkung_max", sensor)
    kopf = (kamera_info_html(info) + f'<p><a href="/schaerfe"><button type="button">🔍 {T("schaerfe.titel")}</button></a> '
            f'<span class="klein">{T("schaerfe.link_hilfe")}</span></p><p class="klein">{T("bild.nur_diese_kamera")}'
            + (f' {T("bild.sensor_bereiche", sensor=e(sensor))}' if sensor else "") + "</p>") if _aktuell.get() else ""
    teil = (kopf + f'<h4 style="margin:4px 0">{T("bild.teil_belichtung")} {hilfe_knopf("belichtung")}</h4>'
            f'<label>{T("form.belichtung_modus")}</label><select name="belichtung" {bei_ereignis("change", "belichtungZeigen")}>'
            f'<option value="auto"{"" if manuell else " selected"}>{T("form.belichtung_auto")}</option>'
            f'<option value="manuell"{" selected" if manuell else ""}>{T("form.belichtung_manuell")}</option></select>'
            f'<div id="bel-auto"{" style=display:none" if manuell else ""}>'
            + f'<label><input type="checkbox" name="belichtung_regeln" value="1"'
              f'{" checked" if ganz("belichtung_regeln") else ""}>'
              f' {T("form.belichtung_regeln")}</label><div class="klein">{T("form.belichtung_regeln_hilfe")}</div>'
            + regler("helligkeit_korrektur", *bereich("helligkeit_korrektur", sensor), T("form.helligkeit_korrektur"))
            + schalter("bild_nachtmodus")
            + f'<label>{bild_titel("bild_verstaerkung_max")}</label><input type="number" name="bild_verstaerkung_max" '
              f'min="{lo}" max="{hi}" value="{ganz("bild_verstaerkung_max")}">'
            + f'</div><div id="bel-manuell"{"" if manuell else " style=display:none"}>'
            + regler("belichtungszeit", *bereich("belichtungszeit", sensor), T("form.belichtungszeit"))
            + regler("verstaerkung", *bereich("verstaerkung", sensor), T("form.verstaerkung"))
            + '</div>'
            + f'<h4 style="margin:14px 0 4px">{T("bild.teil_bild")} {hilfe_knopf("bildwerte")}</h4>'
            + "".join(regler_k(k) for k in ("bild_helligkeit", "bild_kontrast", "bild_saettigung", "bild_schaerfe",
                                            "bild_entrauschen", "bild_qualitaet"))
            + aufl_html
            + f'<h4 style="margin:14px 0 4px">{T("bild.teil_farbe")} {hilfe_knopf("farbe")}</h4>'
            + schalter("bild_weissabgleich") + schalter("bild_wb_verstaerkung")
            + auswahl("bild_wb_modus", [T("bild.wb_auto"), T("bild.wb_sonnig"), T("bild.wb_bewoelkt"),
                                        T("bild.wb_buero"), T("bild.wb_zuhause")])
            + auswahl("bild_effekt", [T("bild.effekt_keiner"), T("bild.effekt_negativ"), T("bild.effekt_grau"),
                                      T("bild.effekt_rot"), T("bild.effekt_gruen"), T("bild.effekt_blau"),
                                      T("bild.effekt_sepia")])
            + f'<div class="klein">{T("bild.effekt_hinweis")}</div>'
            + f'<details style="margin-top:10px"><summary>{T("bild.teil_experte")} {hilfe_knopf("experte")}</summary>'
            + "".join(schalter(k) for k in ("bild_spiegeln", "bild_kopfueber", "bild_linse", "bild_gamma",
                                             "bild_bpc", "bild_wpc", "bild_dcw"))
            + "</details>")
    standard = {k: STANDARD[k] for k in list(BELICHTUNG_BEREICH) + ["foto_aufloesung"]}
    standard.update({b[0]: bild_standard(b[0], sensor) for b in BILD})
    standard["belichtung"] = "auto"
    standard["belichtung_regeln"] = STANDARD["belichtung_regeln"]
    namen = json.dumps(["belichtung", "foto_aufloesung"] + list(BELICHTUNG_BEREICH) + [b[0] for b in BILD])
    js = (SKRIPT + 'function belichtungZeigen(m){document.getElementById("bel-auto").style.display=m=="auto"?"":"none";'
          'document.getElementById("bel-manuell").style.display=m=="manuell"?"":"none"}'
          'function bildStandard(k){var f=k.form,s=' + json.dumps(standard) + ';for(var n in s){var x=f.elements[n];if(!x)continue;'
          'if(x.type=="checkbox")x.checked=!!s[n];else{x.value=s[n];if(x.nextElementSibling&&x.nextElementSibling.tagName=="OUTPUT")'
          'x.nextElementSibling.value=s[n]}}belichtungZeigen("auto")}aktion({bildStandard:bildStandard,belichtungZeigen:function(el){belichtungZeigen(el.value)}})</script>')
    knoepfe = f'<p><button type="button" {bei_ereignis("click", "bildStandard")}>↺ {T("bild.standard")}</button>'
    if testfoto:
        knoepfe += (f' <button type="button" {bei_ereignis("click", "testfoto")}>📷 {T("form.testfoto")}</button> '
                    f'<span class="klein" id="testinfo"></span></p><img id="testbild" alt="" '
                    f'style="max-width:100%;border-radius:8px;display:none">'
                    + SKRIPT + 'function testfoto(){var f=document.querySelector("[name=belichtung]").form,q=new URLSearchParams();'
                    + namen + '.forEach(function(n){var x=f.elements[n];if(!x)return;if(x.type=="checkbox"){if(x.checked)q.set(n,"1")}else q.set(n,x.value)});'
                    'q.set("test","1");var b=document.getElementById("testbild"),i=document.getElementById("testinfo");i.textContent='
                    + json.dumps(T("form.testfoto_laeuft")) + ';b.onload=function(){i.textContent="";b.style.display="block"};'
                    'b.onerror=function(){i.textContent=' + json.dumps(T("form.testfoto_fehler")) + '};'
                    'var ef=f.elements.bild_effekt;b.style.filter=ef?(' + json.dumps(EFFEKT_FILTER) + ')[ef.value]||"none":"none";'
                    'b.src="vorschau.jpg?"+q+"&t="+Date.now()}aktion({testfoto:testfoto})</script>')
    else:
        knoepfe += "</p>"
    return teil + js + f'<div class="klein">{T("form.belichtung_hilfe")}</div>' + knoepfe
