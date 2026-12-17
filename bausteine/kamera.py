# Baustein von FloraSpec: Kamera: Verbindung (HTTPS, Zertifikat), Bildeinstellungen, Foto machen, Livebild.
# Kein eigenständiges Modul: floraspec.py lädt alle Bausteine der Reihe nach in einen gemeinsamen
# Namensraum (wie früher die eine große Datei). Reihenfolge und Übersicht: bausteine/README.md

class KameraFehler(Exception):
    """Kamera antwortet, aber FloraSpec darf/soll nicht weitermachen (Passwort falsch, fremdes Zertifikat)."""


def fingerabdruck_kurz(fp):
    return ":".join(fp[i:i + 2] for i in range(0, 16, 2)) + "…"


def zertifikat_pruefen(cfg, fp):
    """Vertrauen beim ersten Kontakt: Der Fingerabdruck des Kamera-Zertifikats wird gemerkt. Meldet sich
    später ein anderes Gerät unter der Adresse (oder die Kamera wurde mit neuem Zertifikat geflasht),
    verweigert FloraSpec die Verbindung, bis man dem neuen Zertifikat in den Einstellungen vertraut."""
    gemerkt = cfg.get("kamera_zertifikat") or ""
    if not gemerkt:
        neu = lade_config()
        neu["kamera_zertifikat"] = fp
        speichere_config(neu)
        cfg["kamera_zertifikat"] = fp
        melde(f"Kamera-Zertifikat gemerkt (Fingerabdruck {fingerabdruck_kurz(fp)})")
        return
    if hmac.compare_digest(gemerkt, fp):
        return
    if zustand("zertifikat_fremd") != fp:
        zustand("zertifikat_fremd", fp)
        warnen("zertifikat", "warn.zertifikat", {"alt": fingerabdruck_kurz(gemerkt), "neu": fingerabdruck_kurz(fp)})
    raise KameraFehler(T("kamera.zertifikat_fremd"))


def kamera_tls():
    """TLS zur Kamera: nur TLS 1.2 oder neuer und nur Verfahren mit Forward Secrecy und AES-GCM/ChaCha20.
    Das Zertifikat ist selbst ausgestellt – geprüft wird stattdessen sein Fingerabdruck (zertifikat_pruefen)."""
    k = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    k.check_hostname = False
    k.verify_mode = ssl.CERT_NONE
    k.minimum_version = ssl.TLSVersion.TLSv1_2
    k.set_ciphers("ECDHE+AESGCM:ECDHE+CHACHA20")
    return k


KAMERA_MAX_BYTES = 16 * 1024 * 1024    # ein Foto (bis 5 MP) hat wenige MB – mehr schickt nur eine kaputte/fremde Kamera


def kamera_lesen(r):
    """Antwort der Kamera lesen, aber höchstens KAMERA_MAX_BYTES – sonst könnte ein fremdes Gerät unter der
    Kamera-Adresse FloraSpec mit endlosen Daten den Arbeitsspeicher füllen."""
    daten = r.read(KAMERA_MAX_BYTES + 1)
    if len(daten) > KAMERA_MAX_BYTES:
        raise KameraFehler(T("kamera.antwort_zu_gross", mb=KAMERA_MAX_BYTES // (1024 * 1024)))
    return daten


def kamera_anfrage(cfg, pfad, timeout=15, methode="GET", daten=None, kopf=None):
    """Holt pfad (z. B. "/capture") von der Kamera. https:// (FloraSpec-Firmware ab floraspec-2): verschlüsselt, mit
    Kamera-Passwort und geprüftem Zertifikat. http://: ältere Firmware ohne Schutz (geht weiter, bis neu geflasht).
    methode="POST" mit daten (bytes): z. B. Firmware-Update (/ota)."""
    if not cfg.get("kamera_url"):
        raise KameraFehler(T("zuordnen.keine_kamera"))
    url = urllib.parse.urlsplit(cfg["kamera_url"].rstrip("/") + pfad)
    if url.scheme != "https":
        anfrage = urllib.request.Request(url.geturl(), data=daten, headers=dict(kopf or {}), method=methode)
        try:
            with urllib.request.urlopen(anfrage, timeout=timeout) as r:
                return kamera_lesen(r)
        except urllib.error.HTTPError as e:
            raise KameraHttpFehler(f"HTTP {e.code}: {e.read(300).decode('utf-8', 'replace')}") from None
    kontext = kamera_tls()
    verbindung = http.client.HTTPSConnection(url.hostname, url.port or 443, timeout=timeout, context=kontext)
    try:
        verbindung.connect()
        zertifikat_pruefen(cfg, hashlib.sha256(verbindung.sock.getpeercert(binary_form=True)).hexdigest())
        verbindung.request(methode, url.path + (f"?{url.query}" if url.query else ""), body=daten,
                           headers=dict(kopf or {}, Authorization="Bearer " + (cfg.get("kamera_passwort") or "")))
        antwort = verbindung.getresponse()
        daten = kamera_lesen(antwort)
    finally:
        verbindung.close()
    if antwort.status == 401:
        raise KameraFehler(T("kamera.passwort_falsch"))
    if antwort.status != 200:
        raise KameraHttpFehler(f"HTTP {antwort.status}" + (f": {daten[:300].decode('utf-8', 'replace')}"
                                                          if methode == "POST" else ""))
    return daten


class KameraHttpFehler(Exception):
    """Kamera antwortet mit einem Fehler (z. B. eine Einstellung, die dieser Sensor nicht kennt)."""


_regler_gemeldet = set()


def kamera_info_merken(status):
    """Was für eine Kamera da hängt (Name, Sensor, Chip, WLAN …) – für die Anzeige in den Einstellungen.
    Mehrere Sensoren (ab floraspec-17): status wird dabei nach den Hauptsensoren umgeschrieben (sensoren_anwenden)."""
    sensoren_anwenden(status)
    info = {k: status[k] for k in ("name", "sensor", "chip", "psram_mb", "rssi", "firmware", "uptime_s", "af",
                                   "temperatur", "luftfeuchte", "boden_mv", "boden_da", "ble_code", "sensoren",
                                   "sensor_suche", "sensor_klima")
            if k in status}
    info["zeit"] = datetime.now().replace(microsecond=0).isoformat()
    alt = kamera_info().get("sensor")
    json_schreiben(P().ordner / "kamera_info.json", info)
    if info.get("sensor") and info["sensor"] != alt:
        sensor_standard_uebernehmen(info["sensor"])


def sensor_standard_uebernehmen(sensor):
    """Neu erkannter Sensor: seine abweichenden Startwerte (SENSOR_STANDARD) für Bildeinstellungen eintragen, die bei
    dieser Kamera noch nie gespeichert wurden – selbst gewählte Werte bleiben."""
    neu = {k: v for k, v in SENSOR_STANDARD.get(sensor.upper(), {}).items()}
    if not neu:
        return
    with config_sperre:
        roh = lade_gesamt()
        for e in roh["kameras"]:
            if e["id"] == P().id:
                fehlt = {k: v for k, v in neu.items() if k not in e}
                if not fehlt:
                    return
                e.update(fehlt)
        speichere_gesamt(roh)
    melde(f"Sensor {sensor} erkannt – Startwerte übernommen: " + ", ".join(f"{k}={v}" for k, v in fehlt.items()))


def kamera_info():
    return json_lesen(P().ordner / "kamera_info.json", {})


def kamera_info_html(info):
    """Eine Zeile: floraspec-cam1 · OV3660 · ESP32-S3 · 8 MB PSRAM · WLAN gut (−55 dBm) · Firmware floraspec-3."""
    if not info:
        return f'<p class="klein">{T("kamerainfo.unbekannt")}</p>'
    teile = []
    if info.get("name"):
        teile.append(f'<b>{html.escape(str(info["name"]))}</b>')
    if info.get("sensor"):
        teile.append(T("kamerainfo.sensor", sensor=html.escape(str(info["sensor"]))))
    if info.get("chip"):
        teile.append(html.escape(str(info["chip"])) + (f' · {int(info["psram_mb"])} MB PSRAM' if info.get("psram_mb") else ""))
    if "rssi" in info:
        r = int(info["rssi"])
        guete = (T("kamerainfo.wlan_sehr_gut") if r >= -55 else T("kamerainfo.wlan_gut") if r >= -67
                 else T("kamerainfo.wlan_maessig") if r >= -75 else T("kamerainfo.wlan_schwach"))
        teile.append(T("kamerainfo.wlan", guete=guete, rssi=r))
    teile.append(T("kamerainfo.firmware", fw=html.escape(str(info.get("firmware") or T("kamerainfo.fremd")))))
    return (f'<p style="background:var(--bg);border-radius:8px;padding:8px 10px">📷 {" · ".join(teile)}'
            f'<br><span class="klein">{T("kamerainfo.stand", zeit=datum_zeit_kurz(info.get("zeit")))}</span></p>')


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
        klima_aus_status(status)
        boden_aus_status(status)
        sensorwerte_aus_status(status)
        sensor_still_pruefen()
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


def kamera_sicherheit_html(c):
    """Zeile in den Einstellungen: Ist die Verbindung zur Kamera verschlüsselt, welches Zertifikat ist gemerkt?"""
    if not c["kamera_url"]:
        return f'<p class="klein">{T("zuordnen.keine_kamera")}</p>'
    if not c["kamera_url"].startswith("https://"):
        return f'<p class="klein minus">⚠ {T("kamera.unverschluesselt")}</p>'
    if not c.get("kamera_zertifikat"):
        return f'<p class="klein">🔒 {T("kamera.verschluesselt_neu")}</p>'
    return (f'<p class="klein">🔒 {T("kamera.verschluesselt", fp=fingerabdruck_kurz(c["kamera_zertifikat"]))} '
            f'<button type="submit" formaction="/kamera_vertrauen" formnovalidate class="tb-knopf" '
            f'onclick="return confirm({html.escape(json.dumps(T("kamera.vertrauen_frage")))})">'
            f'{T("kamera.vertrauen")}</button></p>')


def live_html():
    """Knopf „Livebild“: zeigt laufend frische Bilder der Kamera (zum Ausrichten), nur solange eingeschaltet."""
    return (f'<p><button type="button" id="live-knopf" onclick="liveUmschalten()">📹 {T("live.an")}</button>{hilfe_knopf("livebild")}</p>'
            '<img id="live" alt="" style="max-width:100%;border-radius:8px;display:none">'
            '<script>var liveLauf=false;function liveUmschalten(){liveLauf=!liveLauf;var b=document.getElementById("live"),'
            'k=document.getElementById("live-knopf");k.textContent=liveLauf?' + json.dumps("⏹ " + T("live.aus")) + ':'
            + json.dumps("📹 " + T("live.an")) + ';b.style.display=liveLauf?"block":"none";if(liveLauf)liveNeu()}'
            'function liveNeu(){if(!liveLauf)return;var n=new Image();n.onload=function(){document.getElementById("live").src=n.src;'
            'setTimeout(liveNeu,300)};n.onerror=function(){setTimeout(liveNeu,3000)};n.src="live.jpg?t="+Date.now()}</script>')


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
                f'oninput="this.nextElementSibling.value=this.value"><output style="min-width:3em">{v}</output></div>')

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
            f'<label>{T("form.belichtung_modus")}</label><select name="belichtung" onchange="belichtungZeigen(this.value)">'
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
    js = ('<script>function belichtungZeigen(m){document.getElementById("bel-auto").style.display=m=="auto"?"":"none";'
          'document.getElementById("bel-manuell").style.display=m=="manuell"?"":"none"}'
          'function bildStandard(k){var f=k.form,s=' + json.dumps(standard) + ';for(var n in s){var x=f.elements[n];if(!x)continue;'
          'if(x.type=="checkbox")x.checked=!!s[n];else{x.value=s[n];if(x.nextElementSibling&&x.nextElementSibling.tagName=="OUTPUT")'
          'x.nextElementSibling.value=s[n]}}belichtungZeigen("auto")}</script>')
    knoepfe = f'<p><button type="button" onclick="bildStandard(this)">↺ {T("bild.standard")}</button>'
    if testfoto:
        knoepfe += (f' <button type="button" onclick="testfoto()">📷 {T("form.testfoto")}</button> '
                    f'<span class="klein" id="testinfo"></span></p><img id="testbild" alt="" '
                    f'style="max-width:100%;border-radius:8px;display:none">'
                    '<script>function testfoto(){var f=document.querySelector("[name=belichtung]").form,q=new URLSearchParams();'
                    + namen + '.forEach(function(n){var x=f.elements[n];if(!x)return;if(x.type=="checkbox"){if(x.checked)q.set(n,"1")}else q.set(n,x.value)});'
                    'q.set("test","1");var b=document.getElementById("testbild"),i=document.getElementById("testinfo");i.textContent='
                    + json.dumps(T("form.testfoto_laeuft")) + ';b.onload=function(){i.textContent="";b.style.display="block"};'
                    'b.onerror=function(){i.textContent=' + json.dumps(T("form.testfoto_fehler")) + '};'
                    'var ef=f.elements.bild_effekt;b.style.filter=ef?(' + json.dumps(EFFEKT_FILTER) + ')[ef.value]||"none":"none";'
                    'b.src="vorschau.jpg?"+q+"&t="+Date.now()}</script>')
    else:
        knoepfe += "</p>"
    return teil + js + f'<div class="klein">{T("form.belichtung_hilfe")}</div>' + knoepfe
