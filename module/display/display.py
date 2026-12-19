# Kern-Modul „display“ von FloraSpec: Display – Touch-Display zeigt Klima, VPD und ein Vorschaubild je Kamera.
# Zwei Typen: „cyd“ (ESP32-2432S028R, 320x240) und „7b“ (ESP32-S3-Touch-LCD-7B, 1024x600). Beim Prüfen per USB
# erkennt FloraSpec den Typ am Chip und am Flash; gleiche Sendungen, nur das Vorschaubild ist je Typ verschieden groß.
# Läuft wie ein Baustein im gemeinsamen Namensraum (module/README.md, „Kern-Module“). Firmware: firmware/ im Programm.

# Einrichten wie bei den Kameras über USB: FloraSpec spielt die fertige Firmware (firmware/bin/<typ-ordner>) auf und
# schreibt Name, WLAN der Kameras und einen neuen, zufälligen Schlüssel in die Partition „floraspec“ des Displays.
# Danach schickt FloraSpec jede Minute die Werte an das Display (POST /daten) und, wenn sich ein Foto geändert hat,
# das Vorschaubild (POST /bild?id=…) – nur ausgehend, „Zugriff im WLAN“ muss dafür nicht an sein. Jede Sendung trägt
# eine Signatur: HMAC-SHA256(Schlüssel, "POST <pfad>\n<zeit>\n<sha256 des Inhalts>"); das Display nimmt nur
# Sendungen an, deren Zeit neuer ist als die der letzten (keine Wiederholung alter Sendungen).
# Seiten auf dem Display: je Kamera eine (Bild, Temperatur, Luftfeuchte, VPD in der Farbe der Einordnung, weitere
# Sensoren), am Ende „Alle Sensoren“. Namen der Sensoren und ihre Pflanze: Klima-Seite der Kamera (boden.py).
DISPLAY_FIRMWARE_ORDNER = Path(os.environ.get("FLORASPEC_DISPLAY_FIRMWARE_ORDNER")    # Umgebungsvariable nur für Tests
                               or BASIS / "firmware" / "bin" / "cyd-display")
DISPLAY_TAKT = int(os.environ.get("FLORASPEC_DISPLAY_TAKT") or 60)    # Sekunden zwischen zwei Sendungen
DISPLAY_BILD = (192, 144)                     # Vorschaubild CYD (etwa 40 % der Anzeige)
# Display-Typen: Firmware-Ordner, Vorschaubild, woran man die Hardware erkennt, Präfix der Firmware-Version
DISPLAY_TYPEN = {
    "cyd": {"ordner": DISPLAY_FIRMWARE_ORDNER, "bild": DISPLAY_BILD, "chip": "ESP32-D", "flash": "4MB",
            "praefix": "display-", "name": "CYD 320x240"},
    "7b": {"ordner": DISPLAY_FIRMWARE_ORDNER.parent / "s3-7b-display", "bild": (576, 432), "chip": "ESP32-S3",
           "flash": "16MB", "praefix": "display7b-", "name": "7\" 1024x600"},
}
DISPLAY_MAX = 8
DISPLAY_TEXTE = ("alle", "temp", "rlf", "vpd", "kein_foto", "keine_werte", "offline", "mehr")   # Texte für das Display
DISPLAY_FLASH = {"laeuft": False, "schritt": "", "prozent": 0, "log": [], "ergebnis": None, "fehler": "", "geprueft": None}
DISPLAY_STATUS = {}                           # id → {ok, zeit, fehler, version, rssi, letzte_zeit, status_zeit}
DISPLAY_WECKEN = threading.Event()
DISPLAY_UPDATE = {}                           # id → {laeuft, schritt, fehler, ergebnis} (Firmware über WLAN)
DISPLAY_OTA_WARTEN_S = 90                     # so lange auf das neu gestartete Display warten
_display_bilder = {}                          # Bild-id → JPEG (zuletzt benutzte)
_display_sperre = threading.Lock()
_display_zeit_sperre = threading.Lock()


def display_typ(d):
    """Typ eines eingetragenen Displays (ältere Einträge ohne Typ sind CYDs)."""
    t = (d or {}).get("typ")
    return t if t in DISPLAY_TYPEN else "cyd"


def display_firmware_info(typ="cyd"):
    return json_lesen(DISPLAY_TYPEN[typ]["ordner"] / "firmware.json", {})


def lade_displays():
    return [d for d in lade_gesamt().get("displays") or [] if isinstance(d, dict) and d.get("id")]


def displays_speichern(aendern):
    """aendern(liste) bekommt die Liste der Displays und ändert sie an Ort und Stelle."""
    with config_sperre:
        roh = lade_gesamt()
        liste = [d for d in roh.get("displays") or [] if isinstance(d, dict) and d.get("id")]
        aendern(liste)
        roh["displays"] = liste
        speichere_gesamt(roh)


# ------------------------------------------------------------------ Inhalt für das Display
def _display_zahl(v, n):
    return f"{v:.{n}f}".replace(".", "," if SPRACHE["code"] == "de" else ".")


def _display_zeit(iso_oder_dt):
    """„14:30“ (heute) oder „09.12. 14:30“."""
    try:
        t = iso_oder_dt if isinstance(iso_oder_dt, datetime) else datetime.fromisoformat(iso_oder_dt)
    except (TypeError, ValueError):
        return ""
    return f"{t:%H:%M}" if t.date() == date.today() else f"{t:%d.%m. %H:%M}"


def _display_alt(iso, stunden):
    try:
        return datetime.now() - datetime.fromisoformat(iso) > timedelta(hours=stunden)
    except (TypeError, ValueError):
        return False


def vpd_stufe_display(vpd, ziel):
    """"ok" (im Richtwert), "nah" (bis DISPLAY_NAH_KPA daneben), "weit" – oder "" ohne Richtwert."""
    if not ziel or not ziel.get("vpd"):
        return ""
    lo, hi = ziel["vpd"]
    if lo <= vpd <= hi:
        return "ok"
    return "nah" if min(abs(vpd - lo), abs(vpd - hi)) <= DISPLAY_NAH_KPA else "weit"


def neuestes_foto(c):
    """Neuestes Foto der Kamera (Arbeitsfoto oder Freecam-Foto) – Pfad oder None."""
    kandidaten = []
    for ordner, muster in ((P().fotos, "*.jpg"), (Path(c["archiv_ordner"]), "*.jpg") if c.get("modus") == "frei" else (None, None)):
        if not ordner or not ordner.is_dir():
            continue
        try:
            tage = sorted((t for t in ordner.iterdir() if t.is_dir() and TAG_ORDNER.fullmatch(t.name)), reverse=True)
        except OSError:
            continue
        for tag in tage[:3]:
            fotos = sorted(tag.glob(muster))
            if fotos:
                kandidaten.append(fotos[-1])
                break
    kandidaten = [k for k in kandidaten if k.is_file()]
    return max(kandidaten, key=lambda p: p.stat().st_mtime) if kandidaten else None


def display_vorschau(pfad, groesse=DISPLAY_BILD):
    """(id, JPEG in groesse) des Fotos – zugeschnitten, ohne Progressive (der Decoder im Display kann das nicht)."""
    st = pfad.stat()
    bid = hashlib.sha256(f"{pfad}|{st.st_mtime_ns}|{st.st_size}|{groesse}".encode()).hexdigest()[:12]
    with _display_sperre:
        if bid in _display_bilder:
            return bid, _display_bilder[bid]
    with Image.open(pfad) as roh:
        bild = ImageOps.fit(roh.convert("RGB"), tuple(groesse), Image.LANCZOS)
    puffer = io.BytesIO()
    bild.save(puffer, "JPEG", quality=80, progressive=False, optimize=False)
    daten = puffer.getvalue()
    with _display_sperre:
        _display_bilder[bid] = daten
        while len(_display_bilder) > 4 * DISPLAY_MAX:
            _display_bilder.pop(next(iter(_display_bilder)))
    return bid, daten


def _display_sensorwerte_neu():
    """Neueste Rohwerte aller Sensoren (sensorwerte.json) und ihre Zeit – None, wenn es keine gibt."""
    letzte = lade_sensorwerte()[-1:]
    return (letzte[0]["zeit"], letzte[0]["werte"]) if letzte else (None, {})


def _display_sensor_name(c, sid, art):
    s = next((x for x in sensor_liste() if x["id"] == sid), {"id": sid, "typ": sid.split("-")[0], "pin": sid.split("-")[-1]})
    return sensor_einstellung(c, sid, art, "name") or sensor_typ_text(s)


def _display_weitere_klima(c, gezeigt):
    """Klima-Sensoren ohne eigene Einträge in klima.json (nur mitmessen, Kontrolle) – damit „Alle Sensoren“ alle zeigt."""
    zeit, werte = _display_sensorwerte_neu()
    aus = []
    for sid, w in werte.items():
        if sid in gezeigt or not isinstance(w, dict) or "mv" in w or not _zahl_ok(w.get("t")):
            continue
        t, h = sensor_abgleich_fuer(c, sid, w["t"], w.get("h"))
        z = {"n": _display_sensor_name(c, sid, "klima"), "p": "", "t": _display_zahl(t, 1) + "°",
             "h": _display_zahl(h, 0) + " %" if h is not None else "–", "v": "–", "s": "",
             "z": _display_zeit(zeit), "a": _display_alt(zeit, VPD_ALT_STD)}
        if h is not None:
            vpd = vpd_berechnen(t, h, c.get("blatt_abweichung", 2.0))
            z["v"], z["s"] = _display_zahl(vpd, 2), vpd_stufe_display(vpd, klima_ziel(c, zeit))
        aus.append((0, zeit, z))
    return aus


def _display_weitere_boden(c, haupt):
    """Weitere Bodensensoren (der Hauptsensor steht schon aus boden.json da)."""
    zeit, werte = _display_sensorwerte_neu()
    aus = []
    for sid, w in werte.items():
        if sid == haupt or not isinstance(w, dict) or not isinstance(w.get("mv"), int):
            continue
        pr = boden_prozent_fuer(c, sid, w["mv"])
        nr = sensor_extra(c, sid).get("pflanze")
        aus.append({"n": _display_sensor_name(c, sid, "boden"), "p": klima_fuer_text(c, nr) if nr else "",
                    "w": f"{pr:.0f} %" if pr is not None else f'{w["mv"]} mV', "pr": round(pr) if pr is not None else -1,
                    "x": False, "z": _display_zeit(zeit), "a": _display_alt(zeit, BODEN_ALT_STD)})
    return aus


def display_kamera_seite(kam, groesse=DISPLAY_BILD):
    """Seite einer Kamera für das Display (Werte als fertiger Text in der Sprache von FloraSpec)."""
    token = _aktuell.set(kam)
    try:
        c = lade_config()
        seite_ = {"id": kam.id, "name": c["name"], "w": [], "b": []}
        if c["grow_laeuft"] and c.get("grow_name"):
            seite_["titel"] = c["grow_name"]                               # Überschrift am Display (ab display7b-2)
        if c["grow_laeuft"] and c.get("modus") != "frei":
            liste = lade_klima()
            werte = []
            haupt = sensor_haupt(c)
            neueste = {}                                                   # je Ziel UND Sensor der neueste Wert
            for x in liste:
                sid = (x.get("sensor") or haupt.get("klima") or "") if x.get("quelle") == "kamera" else ""
                neueste[(x.get("pflanze", 0), x.get("quelle") == "kamera", sid)] = x
            gezeigt = {k[2] for k in neueste if k[1]}
            for (nr, _, _), x in sorted(neueste.items(), key=lambda k: k[0][0]):
                sensor = x.get("quelle") == "kamera"
                vpd = vpd_berechnen(x["temp"], x["rlf"], c.get("blatt_abweichung", 2.0))
                name = klima_eintrag_name(c, x) if sensor else T("display.quelle_" + x.get("quelle", "manuell"))
                werte.append((0 if sensor else 1, x["zeit"], {
                    "n": name, "p": klima_fuer_text(c, nr) if nr else "", "t": _display_zahl(x["temp"], 1) + "°",
                    "h": _display_zahl(x["rlf"], 0) + " %", "v": _display_zahl(vpd, 2),
                    "s": vpd_stufe_display(vpd, klima_ziel(c, x["zeit"])), "z": _display_zeit(x["zeit"]),
                    "a": _display_alt(x["zeit"], VPD_ALT_STD)}))
            werte += _display_weitere_klima(c, gezeigt)                    # „nur mitmessen“/Kontrolle: aus sensorwerte
            werte.sort(key=lambda w: w[1], reverse=True)                   # neueste zuerst …
            werte.sort(key=lambda w: w[0])                                 # … und der Sensor der Kamera ganz vorn
            seite_["w"] = [w[2] for w in werte]
            boden = lade_boden()
            info = kamera_info()
            if boden or (info.get("boden_da") and isinstance(info.get("boden_mv"), int)):
                x = boden[-1] if boden else {"mv": info["boden_mv"], "zeit": info.get("zeit") or ""}
                pr = boden_prozent(c, x["mv"])
                nr = sensor_pflanze(c, "boden")
                seite_["b"].append({
                    "n": c.get("boden_sensor_name") or T("display.sensor_boden"), "p": klima_fuer_text(c, nr) if nr else "",
                    "w": f"{pr:.0f} %" if pr is not None else f'{x["mv"]} mV', "pr": round(pr) if pr is not None else -1,
                    "x": bool(c.get("boden_warnen") and pr is not None and pr < int(c.get("boden_warn_prozent") or 25)),
                    "z": _display_zeit(x["zeit"]), "a": _display_alt(x["zeit"], BODEN_ALT_STD)})
            seite_["b"] += _display_weitere_boden(c, haupt.get("boden"))
        foto = neuestes_foto(c)
        if foto:
            try:
                seite_["bild"], _ = display_vorschau(foto, groesse)
                t = datetime.fromtimestamp(foto.stat().st_mtime)
                seite_["foto"] = _display_zeit(t)
                seite_["foto_alt"] = datetime.now() - t > timedelta(minutes=max(120, 3 * int(c.get("intervall_minuten") or 30)))
            except (OSError, ValueError, Image.DecompressionBombWarning) as e:
                melde(f"Display: Vorschaubild aus {foto.name} ging nicht: {e}")
        return seite_
    finally:
        _aktuell.reset(token)


def display_inhalt(d):
    """Alles, was ein Display bekommt (JSON). d: Eintrag aus „displays“."""
    auswahl = [k for k in d.get("kameras") or [] if k in KAMERAS]
    kams = [KAMERAS[k] for k in auswahl] if auswahl else list(KAMERAS.values())
    seiten, groesse = [], DISPLAY_TYPEN[display_typ(d)]["bild"]
    for kam in kams:
        try:
            seiten.append(display_kamera_seite(kam, groesse))
        except KameraEntfernt:
            continue
    jetzt = datetime.now().astimezone()
    return {"v": 1, "offset": int(jetzt.utcoffset().total_seconds()), "hell": int(d.get("hell") or 200),
            "aus_min": int(d.get("aus_min", 5)), "seiten": seiten,
            "t": {k: T("display.t_" + k) for k in DISPLAY_TEXTE}}


# ------------------------------------------------------------------ Senden
def _display_post(d, pfad, inhalt, typ, timeout=10, kopf=None):
    """Signiert senden. Gibt (Status, Antwort-JSON) zurück."""
    with _display_zeit_sperre:             # Display-Faden und „Jetzt senden“ gleichzeitig: nie zweimal dieselbe Zeit
        st = DISPLAY_STATUS.setdefault(d["id"], {})
        zeit = max(int(time.time()), st.get("letzte_zeit", 0) + 1)   # streng steigend (das Display lehnt Älteres ab)
        st["letzte_zeit"] = zeit
    pruef = hashlib.sha256(inhalt).hexdigest()
    sig = hmac.new(bytes.fromhex(d["schluessel"]), f"POST {pfad}\n{zeit}\n{pruef}".encode(), hashlib.sha256).hexdigest()
    v = http.client.HTTPConnection(d["adresse"], timeout=timeout)     # „name.local“ oder „ip:port“ (Port 80 sonst)
    try:
        v.request("POST", pfad, body=inhalt, headers={"Content-Type": typ, "X-Zeit": str(zeit), "X-Signatur": sig,
                                                      "X-Sha256": pruef, **(kopf or {})})
        a = v.getresponse()
        roh = a.read(65536)
    finally:
        v.close()
    try:
        antwort = json.loads(roh or b"{}")
    except ValueError:
        antwort = {}
    return a.status, antwort if isinstance(antwort, dict) else {}


def display_status_holen(d):
    v = http.client.HTTPConnection(d["adresse"], timeout=6)
    try:
        v.request("GET", "/status")
        a = v.getresponse()
        roh = a.read(4096)
    finally:
        v.close()
    s = json.loads(roh) if a.status == 200 else {}
    return s if isinstance(s, dict) else {}


def display_senden(d):
    """Werte (und fehlende Vorschaubilder) an ein Display. Wirft bei Fehlern."""
    inhalt = display_inhalt(d)
    status, antwort = _display_post(d, "/daten", json.dumps(inhalt, ensure_ascii=False, separators=(",", ":")).encode(),
                                    "application/json")
    if status == 401:
        raise RuntimeError(T("display.fehler_schluessel"))
    if status != 200:
        raise RuntimeError(f"HTTP {status}")
    bilder = 0
    for bid in antwort.get("fehlt") or []:
        with _display_sperre:
            daten = _display_bilder.get(bid)
        if not daten:
            continue
        status, _ = _display_post(d, f"/bild?id={bid}", daten, "image/jpeg")
        if status != 200:
            raise RuntimeError(f"HTTP {status} ({T('display.bild')})")
        bilder += 1
    return len(inhalt["seiten"]), bilder


def display_runde(nur_id=None):
    for d in lade_displays():
        if nur_id and d["id"] != nur_id:
            continue
        if not d.get("an", True) or not d.get("schluessel") or not d.get("adresse"):
            continue
        if DISPLAY_UPDATE.get(d["id"], {}).get("laeuft"):            # bekommt gerade neue Firmware
            continue
        st = DISPLAY_STATUS.setdefault(d["id"], {})
        war_ok = st.get("ok")
        try:
            seiten, bilder = display_senden(d)
            st.update(ok=True, zeit=time.time(), fehler="")
            if war_ok is not True:
                melde(f"Display {d['name']} erreichbar ({seiten} Kamera(s), {bilder} Bild(er) geschickt)")
            if time.time() - st.get("status_zeit", 0) > 600:
                st["status_zeit"] = time.time()
                try:
                    s = display_status_holen(d)
                    st.update(version=str(s.get("version", ""))[:20], rssi=s.get("rssi"))
                except (OSError, ValueError, http.client.HTTPException):
                    pass
        except (OSError, ValueError, RuntimeError, http.client.HTTPException) as e:
            st.update(ok=False, fehler=str(e)[:200])
            if war_ok is not False:
                melde(f"Display {d['name']} nicht erreichbar: {e}")


def display_schleife():
    while True:
        try:
            display_runde()
        except Exception as e:                   # die Schleife darf nie sterben
            melde(f"Display: {e}")
        DISPLAY_WECKEN.wait(DISPLAY_TAKT)
        DISPLAY_WECKEN.clear()


# ------------------------------------------------------------------ Einrichten per USB
def display_pruefen(port):
    """Liest Chip, Speicher und MAC aus (schreibt nichts)."""
    if port not in {g["port"] for g in usb_geraete()}:
        raise ValueError(T("usb.unbekannt"))
    text = "\n".join(esptool_lauf(["--port", port, "--chip", "auto", "--before", "default_reset",
                                   "--after", "hard_reset", "flash_id"], timeout=90))
    chip = re.search(r"(?:Chip is|Chip type:)\s*(ESP32[-\w]*)", text)
    flash = re.search(r"Detected flash size:\s*(\w+)", text)
    mac = re.search(r"MAC:\s*([0-9a-fA-F:]{17})", text)
    info = {"port": port, "chip": chip.group(1) if chip else "?", "flash": flash.group(1) if flash else "?",
            "mac": mac.group(1).lower() if mac else "", "zeit": time.time()}
    info["typ"] = next((t for t, x in DISPLAY_TYPEN.items()
                        if info["chip"].upper().startswith(x["chip"]) and info["flash"] == x["flash"]), "")
    info["passt"] = bool(info["typ"] and info["mac"])
    with flash_sperre:
        DISPLAY_FLASH["geprueft"] = info
    melde(f"USB-Gerät für ein Display geprüft: {info['chip']}, {info['flash']} Flash, MAC {info['mac']} an {port}")
    return info


def display_blob(name, ssid, wlan_pw, schluessel):
    """Inhalt der Partition „floraspec“ des Displays (gleicher Aufbau wie bei den Kameras, Typ 8 = Schlüssel)."""
    eintraege = [(1, name.encode()), (2, ssid.encode()), (3, wlan_pw.encode()), (8, schluessel)]
    nutz = b"".join(struct.pack("<BH", t, len(x)) + x for t, x in eintraege)
    kopf = b"PLNT" + struct.pack("<HI", 1, len(nutz))
    return kopf + nutz + struct.pack("<I", zlib.crc32(kopf + nutz) & 0xFFFFFFFF)


def freier_displayname():
    belegt = {d.get("name") for d in lade_displays()}
    n = 1
    while f"floraspec-display{n}" in belegt:
        n += 1
    return f"floraspec-display{n}"


def display_flash_job(port, mac, name, ssid, wlan_pw):
    def schritt(text, prozent=None):
        with flash_sperre:
            DISPLAY_FLASH["schritt"] = text
            if prozent is not None:
                DISPLAY_FLASH["prozent"] = prozent

    def log(text, prozent=None):
        with flash_sperre:
            if not re.search(r"\d+(\.\d+)? ?%", text) or not DISPLAY_FLASH["log"] or not re.search(r"\d ?%", DISPLAY_FLASH["log"][-1]):
                DISPLAY_FLASH["log"].append(text)
            else:
                DISPLAY_FLASH["log"][-1] = text
            DISPLAY_FLASH["log"] = DISPLAY_FLASH["log"][-60:]
            if prozent is not None:
                DISPLAY_FLASH["prozent"] = DISPLAY_FLASH.get("basis", 0) + prozent * DISPLAY_FLASH.get("anteil", 0) / 100
    try:
        schritt(T("usb.schritt_pruefen"), 2)
        info = display_pruefen(port)
        if info["mac"] != mac:
            raise RuntimeError(T("usb.anderes_geraet"))
        if not info["passt"]:
            raise RuntimeError(T("display.passt_nicht", chip=info["chip"], flash=info["flash"]))
        typ = info["typ"]
        fw, ordner_fw = display_firmware_info(typ), DISPLAY_TYPEN[typ]["ordner"]
        chip = fw.get("chip") or "esp32"
        schluessel = secrets.token_bytes(32)
        blob = display_blob(name, ssid, wlan_pw, schluessel)
        with tempfile.TemporaryDirectory(prefix="floraspec-display-") as ordner:
            konfig = Path(ordner) / "konfig.bin"
            fd = os.open(konfig, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "wb") as f:
                f.write(blob)
            try:
                schritt(T("usb.schritt_loeschen"), 8)
                DISPLAY_FLASH.update(basis=8, anteil=25)
                esptool_lauf(["--port", port, "--chip", chip, "--before", "default_reset", "--after", "no_reset",
                              "erase_flash"], timeout=300, fortschritt=log)
                schritt(T("usb.schritt_schreiben", version=fw.get("version", "?")), 33)
                DISPLAY_FLASH.update(basis=33, anteil=55)
                teile = []
                for t in fw["teile"]:
                    teile += [t["adresse"], str(ordner_fw / t["datei"])]
                esptool_lauf(["--port", port, "--chip", chip, "--before", "default_reset", "--after", "hard_reset",
                              "write_flash", "--flash_mode", fw["flash_modus"], "--flash_freq", fw["flash_takt"],
                              "--flash_size", fw["flash_groesse"]] + teile + [fw["konfig_adresse"], str(konfig)],
                             timeout=600, fortschritt=log)
            finally:
                with open(konfig, "r+b") as f:
                    f.write(b"\0" * len(blob))
                    f.flush()
                    os.fsync(f.fileno())
        blob = None
        schritt(T("display.schritt_eintragen"), 90)
        neu_id = [None]

        def eintragen(liste):
            alt = next((d for d in liste if d.get("mac") == mac or d.get("name") == name), None)
            if alt:
                alt.update(name=name, adresse=f"{name}.local", schluessel=schluessel.hex(), mac=mac, typ=typ)
                neu_id[0] = alt["id"]
                return
            vorhanden = {d["id"] for d in liste}
            n = 1
            while f"display-{n}" in vorhanden:
                n += 1
            neu_id[0] = f"display-{n}"
            liste.append({"id": neu_id[0], "name": name, "adresse": f"{name}.local", "schluessel": schluessel.hex(),
                          "mac": mac, "typ": typ, "hell": 200, "aus_min": 5, "kameras": [], "an": True})
        displays_speichern(eintragen)
        DISPLAY_STATUS.pop(neu_id[0], None)
        melde(f"Display per USB eingerichtet: {name} ({DISPLAY_TYPEN[typ]['name']}, MAC {mac}, Firmware {fw.get('version')})")
        schritt(T("display.schritt_warten"), 94)
        ende = time.time() + 120
        while time.time() < ende:
            time.sleep(5)
            display_runde(neu_id[0])
            if DISPLAY_STATUS.get(neu_id[0], {}).get("ok"):
                break
        ok = bool(DISPLAY_STATUS.get(neu_id[0], {}).get("ok"))
        with flash_sperre:
            DISPLAY_FLASH.update(ergebnis={"name": name, "erreicht": ok}, schritt=T("display.fertig"), prozent=100)
    except Exception as e:
        melde(f"Display einrichten fehlgeschlagen: {e}")
        with flash_sperre:
            DISPLAY_FLASH.update(fehler=str(e), schritt=T("usb.fehlgeschlagen"))
    finally:
        with flash_sperre:
            DISPLAY_FLASH["laeuft"] = False
            DISPLAY_FLASH["geprueft"] = None


def display_einrichten(form, ip):
    wert = lambda k: form.get(k, [""])[0]
    with flash_sperre:
        if DISPLAY_FLASH["laeuft"] or FLASH["laeuft"]:
            raise ValueError(T("usb.laeuft_schon"))
        g = DISPLAY_FLASH["geprueft"]
    if not g or g["port"] != wert("port") or g["mac"] != wert("mac") or time.time() - g["zeit"] > 600:
        raise ValueError(T("usb.erst_pruefen"))
    if not g["passt"]:
        raise ValueError(T("display.passt_nicht", chip=g["chip"], flash=g["flash"]))
    if "bestaetigt" not in form:
        raise ValueError(T("usb.bestaetigen_fehlt"))
    login_bestaetigen(ip, wert("login_passwort"))
    if not display_firmware_info(g["typ"]).get("teile"):
        raise ValueError(T("usb.keine_firmware"))
    name = wert("name").strip().lower()
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,30}", name):
        raise ValueError(T("usb.name_ungueltig"))
    if any(d.get("name") == name and d.get("mac") != g["mac"] for d in lade_displays()):
        raise ValueError(T("usb.name_belegt", name=name))
    w = lade_wlan()
    if not w.get("ssid"):
        raise ValueError(T("wlan.fehlt"))
    if len(lade_displays()) >= DISPLAY_MAX and not any(d.get("mac") == g["mac"] for d in lade_displays()):
        raise ValueError(T("display.zu_viele", n=DISPLAY_MAX))
    with flash_sperre:
        DISPLAY_FLASH.update(laeuft=True, schritt=T("usb.schritt_start"), prozent=0, log=[], ergebnis=None, fehler="")
    threading.Thread(target=display_flash_job, args=(g["port"], g["mac"], name, w["ssid"], w.get("passwort", "")),
                     daemon=True, name="display-flashen").start()


def display_einstellungen(form):
    wert = lambda k: form.get(k, [""])[0].strip()
    did = wert("id")
    if did not in {d["id"] for d in lade_displays()}:
        raise ValueError(T("display.unbekannt"))
    try:
        hell = int(wert("hell"))
        aus = int(wert("aus_min"))
    except ValueError:
        raise ValueError(T("klima.fehler_zahl")) from None
    if not 10 <= hell <= 255 or not 0 <= aus <= 240:
        raise ValueError(T("klima.fehler_zahl"))
    adresse = wert("adresse").lower()
    if not re.fullmatch(r"[a-z0-9][a-z0-9.\-:]{0,62}", adresse):
        raise ValueError(T("display.adresse_ungueltig"))
    kameras = [k for k in form.get("kameras", []) if k in KAMERAS]

    def aendern(liste):
        for d in liste:
            if d["id"] == did:
                d.update(hell=hell, aus_min=aus, adresse=adresse, kameras=kameras, an="an" in form)
    displays_speichern(aendern)
    DISPLAY_WECKEN.set()


def display_entfernen(did):
    displays_speichern(lambda liste: liste.__setitem__(slice(None), [d for d in liste if d["id"] != did]))
    DISPLAY_STATUS.pop(did, None)
    melde(f"Display {did} entfernt")


# ------------------------------------------------------------------ Firmware über WLAN (ab display-2)
def display_fw_nr(text, typ="cyd"):
    m = re.fullmatch(re.escape(DISPLAY_TYPEN[typ]["praefix"]) + r"(\d+)", str(text or ""))
    return int(m.group(1)) if m else 0


def display_update_lauf(d):
    z = DISPLAY_UPDATE[d["id"]]
    st = DISPLAY_STATUS.setdefault(d["id"], {})
    try:
        typ = display_typ(d)
        fw = display_firmware_info(typ)
        neu = str(fw.get("version") or "")
        daten = (DISPLAY_TYPEN[typ]["ordner"] / "firmware.bin").read_bytes()
        z["schritt"] = T("dfw.senden", groesse=platz_text(len(daten)))
        melde(f"Display {d['name']}: Firmware wird aktualisiert {st.get('version') or '?'} → {neu}")
        # ab display-4 Pflicht: Signatur des Releases (aus firmware.json)
        status, antwort = _display_post(d, "/ota", daten, "application/octet-stream", timeout=60,
                                        kopf={"X-FloraSpec-Signatur": str(fw.get("signatur") or "")})
        if status == 401:
            raise RuntimeError(T("display.fehler_schluessel"))
        if status != 200:
            raise RuntimeError(f"HTTP {status} {antwort.get('fehler') or ''}".strip())
        z["schritt"] = T("dfw.neustart")
        time.sleep(5)
        ende, s = time.time() + DISPLAY_OTA_WARTEN_S, None
        while time.time() < ende:
            try:
                s = display_status_holen(d)
                if s:
                    break
            except (OSError, ValueError, http.client.HTTPException):
                pass
            time.sleep(3)
        if not s:
            raise RuntimeError(T("dfw.nicht_zurueck", s=DISPLAY_OTA_WARTEN_S))
        st.update(version=str(s.get("version", ""))[:20], rssi=s.get("rssi"), status_zeit=time.time())
        if s.get("version") != neu:
            raise RuntimeError(T("kfw.version_falsch", ist=s.get("version") or "?", soll=neu))
        melde(f"Display {d['name']}: Firmware aktualisiert, jetzt {neu}")
        z["ergebnis"] = T("dfw.fertig", version=neu)
    except (OSError, ValueError, RuntimeError, http.client.HTTPException) as e:
        melde(f"Display {d['name']}: Firmware-Update fehlgeschlagen: {e}")
        z["fehler"] = str(e)[:300]
    finally:
        z["laeuft"] = False
        DISPLAY_WECKEN.set()                                          # gleich wieder Werte schicken


def display_update_starten(form, ip):
    login_bestaetigen(ip, (form.get("login_passwort") or [""])[0])
    did = form.get("id", [""])[0].strip()
    d = next((x for x in lade_displays() if x["id"] == did), None)
    if not d:
        raise ValueError(T("display.unbekannt"))
    if DISPLAY_UPDATE.get(did, {}).get("laeuft"):
        raise ValueError(T("dfw.laeuft_schon"))
    try:
        s = display_status_holen(d)                                   # aktuellen Stand fragen, nicht den gemerkten
    except (OSError, ValueError, http.client.HTTPException) as e:
        raise ValueError(T("display.nicht_erreicht", fehler=e)) from None
    DISPLAY_STATUS.setdefault(did, {}).update(version=str(s.get("version", ""))[:20], rssi=s.get("rssi"))
    typ = display_typ(d)
    if (s.get("typ") or "cyd") != typ:                               # nie Firmware eines anderen Typs schicken
        raise ValueError(T("display.typ_falsch", ist=s.get("typ") or "cyd", soll=typ))
    if not s.get("ota"):
        raise ValueError(T("dfw.nur_usb", firmware=s.get("version") or "?"))
    if display_fw_nr(display_firmware_info(typ).get("version"), typ) <= display_fw_nr(s.get("version"), typ):
        raise ValueError(T("dfw.aktuell", version=s.get("version") or "?"))
    DISPLAY_UPDATE[did] = {"laeuft": True, "schritt": T("kfw.start"), "fehler": "", "ergebnis": ""}
    threading.Thread(target=display_update_lauf, args=(d,), daemon=True, name=f"display-update-{did}").start()


def _display_firmware_teil(d, st):
    """Firmware-Stand und Update-Knopf für ein Display."""
    e = html.escape
    typ = display_typ(d)
    did, ist, neu = d["id"], st.get("version") or "", str(display_firmware_info(typ).get("version") or "")
    z = DISPLAY_UPDATE.get(did, {})
    if z.get("laeuft"):
        return (f'<p><b>⏳ {e(z.get("schritt", ""))}</b></p><p class="klein">{T("dfw.nicht_ausstecken")}</p>'
                '<script>setTimeout(function(){location.reload()},3000)</script>')
    teil = ""
    if z.get("fehler"):
        teil += f'<p class="minus"><b>{T("kfw.fehler", fehler=e(z["fehler"]))}</b></p>'
    elif z.get("ergebnis"):
        teil += f'<p class="plus"><b>✅ {e(z["ergebnis"])}</b></p>'
    teil += f'<p class="klein">{T("dfw.stand", display=e(ist or "?"), neu=e(neu or "?"))}</p>'
    if ist and display_fw_nr(neu, typ) > display_fw_nr(ist, typ):
        if typ == "cyd" and display_fw_nr(ist, typ) < 2:
            teil += f'<p class="klein">{T("dfw.nur_usb", firmware=e(ist))}</p>'
        else:
            frage = json.dumps(T("dfw.frage", alt=ist, neu=neu))
            teil += f"""<form method="post" action="/display/update" autocomplete="off" onsubmit="return confirm({e(frage)})">
<input type="hidden" name="id" value="{e(did)}">
<label>{T("usb.login_passwort")}</label><input type="password" name="login_passwort" autocomplete="current-password" required>
<p><button>🔄 {T("dfw.knopf", alt=e(ist), neu=e(neu))}</button></p></form>"""
    return teil


# ------------------------------------------------------------------ Seite
def display_karte():
    """Kachel auf der System-Seite."""
    n = len(lade_displays())
    return (f'<div class="karte"><h3 style="margin-top:0">🖥 {T("display.titel")}</h3><p>{T("display.karte_text")}</p>'
            f'<p class="klein">{T("display.anzahl", n=n)}</p>'
            f'<p><a href="/display"><button type="button">🖥 {T("display.zur_seite")}</button></a></p></div>')


def _display_zeile(d):
    e = html.escape
    st = DISPLAY_STATUS.get(d["id"], {})
    if not d.get("an", True):
        zustand_ = f'<span class="klein">{T("display.aus")}</span>'
    elif st.get("ok"):
        zustand_ = f'<span class="plus">✅ {T("display.ok", zeit=e(_display_zeit(datetime.fromtimestamp(st["zeit"]))))}</span>'
    elif st.get("ok") is False:
        zustand_ = f'<span class="minus">⚠ {e(st.get("fehler") or "?")}</span>'
    else:
        zustand_ = f'<span class="klein">{T("display.noch_nicht")}</span>'
    extra = " · ".join(x for x in (e(DISPLAY_TYPEN[display_typ(d)]["name"]), e(st.get("version") or ""),
                                   f'{st["rssi"]} dBm' if isinstance(st.get("rssi"), int) else "") if x)
    kam_wahl = "".join(
        f'<label style="display:inline-block;margin-right:12px"><input type="checkbox" name="kameras" value="{e(k.id)}"'
        f'{" checked" if k.id in (d.get("kameras") or []) else ""}> {e(kamera_name(k))}</label>' for k in KAMERAS.values())
    return f"""<div class="karte" id="display-{e(d["id"])}"><h3 style="margin-top:0">🖥 {e(d["name"])}</h3>
<p>{zustand_}{f' <span class="klein">· {extra}</span>' if extra else ""}</p>
{_display_firmware_teil(d, st)}
<form method="post" action="/display/speichern"><input type="hidden" name="id" value="{e(d["id"])}">
<label><input type="checkbox" name="an"{" checked" if d.get("an", True) else ""}> {T("display.senden_an")}</label>
<div class="zwei" style="gap:0 12px"><div><label>{T("display.hell")}</label>
<input type="range" name="hell" min="10" max="255" value="{int(d.get("hell") or 200)}">
{f'<div class="klein">{T("display.hell_nur_cyd")}</div>' if display_typ(d) != "cyd" else ""}</div>
<div><label>{T("display.aus_min")}</label><input type="number" name="aus_min" min="0" max="240" value="{int(d.get("aus_min", 5))}">
<div class="klein">{T("display.aus_min_hilfe")}</div></div></div>
<label>{T("display.kameras")}</label><div>{kam_wahl}</div><div class="klein">{T("display.kameras_hilfe")}</div>
<label>{T("display.adresse")}</label><input type="text" name="adresse" value="{e(d.get("adresse", ""))}" maxlength="63">
<div class="klein">{T("display.adresse_hilfe")}</div>
<p style="display:flex;gap:8px;flex-wrap:wrap"><button>💾 {T("knopf.speichern")}</button>
<button formaction="/display/senden" class="zweit">📤 {T("display.jetzt_senden")}</button>
<button formaction="/display/loeschen" class="gefahr" onclick="return confirm('{e(T("display.loeschen_frage"))}')">🗑 {T("display.loeschen")}</button></p>
</form></div>"""


def seite_display(meldung="", fehler=False):
    e = html.escape
    with flash_sperre:
        z = {k: (copy.deepcopy(v) if isinstance(v, (dict, list)) else v) for k, v in DISPLAY_FLASH.items()}
    if meldung:
        farbe = "var(--gefahr)" if fehler else "var(--plus)"
        meldung = f'<p style="border-left:4px solid {farbe};padding:6px 10px;background:var(--bg)"><b>{e(meldung)}</b></p>'
    kopf = (f'<div class="karte"><h2 style="margin-top:0">🖥 {T("display.titel")}</h2>{meldung}<p>{T("display.intro")}</p>'
            f'<p class="klein">{T("display.bedienung")}</p></div>')
    liste = "".join(_display_zeile(d) for d in lade_displays())
    # Einrichten
    if z["laeuft"] or z["ergebnis"] or z["fehler"]:
        if z["ergebnis"]:
            r = z["ergebnis"]
            ende = f'<p class="plus"><b>✅ {T("display.eingerichtet", name=e(r["name"])) if r["erreicht"] else T("display.eingerichtet_still", name=e(r["name"]))}</b></p>'
        elif z["fehler"]:
            ende = f'<p class="minus"><b>⚠ {e(z["fehler"])}</b></p>'
        else:
            ende = '<script>setTimeout(function(){location.reload()},2000)</script>'
        protokoll = e("\n".join(z["log"][-12:]))
        einrichten = (f'<div class="karte"><h3 style="margin-top:0">🔌 {T("display.einrichten")}</h3>'
                      f'<p><b>{e(z["schritt"])}</b> ({int(z["prozent"])} %)</p>'
                      f'<progress max="100" value="{int(z["prozent"])}" style="width:100%"></progress>{ende}'
                      f'<pre class="klein" style="white-space:pre-wrap;max-height:200px;overflow:auto">{protokoll}</pre>'
                      + ('' if z["laeuft"] else f'<form method="post" action="/display/fertig"><button>{T("display.weiter")}</button></form>')
                      + '</div>')
    else:
        hinweise = ""
        if not esptool_befehl():
            hinweise += f'<p class="minus">⚠ {T("usb.kein_esptool")}</p>'
        if not any(display_firmware_info(t).get("teile") for t in DISPLAY_TYPEN):
            hinweise += f'<p class="minus">⚠ {T("usb.keine_firmware")}</p>'
        w = lade_wlan()
        wlan = (f'<p>📶 {T("usb.wlan_nutzt", ssid=e(w.get("ssid", "")))} <a href="{"/usb#wlan" if modul_an("einbinden") else "/system#kamera_wlan"}">{T("usb.wlan_aendern")}</a></p>'
                if w.get("ssid") else f'<p class="minus">⚠ {T("wlan.fehlt")} <a href="{"/usb#wlan" if modul_an("einbinden") else "/system#kamera_wlan"}">{T("usb.wlan_aendern")}</a></p>')
        geraete = usb_geraete()
        zeilen = "".join(
            f'<tr><td><code>{e(g["port"])}</code></td><td>{e(g["art"])}<br><span class="klein">{e(g["produkt"])}</span></td>'
            f'<td><form method="post" action="/display/pruefen" style="margin:0"><input type="hidden" name="port" value="{e(g["port"])}">'
            f'<button{" disabled" if not g["zugriff"] else ""}>🔍 {T("usb.pruefen")}</button></form>'
            + ("" if g["zugriff"] else f'<br><span class="minus klein">{T("usb.keine_rechte")}</span>') + '</td></tr>'
            for g in geraete)
        tabelle = (f'<table><tr><th>{T("usb.port")}</th><th>{T("usb.geraet")}</th><th></th></tr>{zeilen}</table>'
                   if geraete else f'<p class="klein">{T("usb.keine_geraete")}</p>')
        formular = ""
        g = z["geprueft"]
        if g:
            if g["passt"]:
                formular = f"""<form method="post" action="/display/einbinden" style="margin-top:12px">
<input type="hidden" name="port" value="{e(g["port"])}"><input type="hidden" name="mac" value="{e(g["mac"])}">
<p>✅ {T("display.geprueft", chip=e(g["chip"]), flash=e(g["flash"]), mac=e(g["mac"]), port=e(g["port"]))}
<b>{e(DISPLAY_TYPEN[g["typ"]]["name"])}</b> · {T("display.firmware_typ", version=e(display_firmware_info(g["typ"]).get("version", "?")))}</p>
<label>{T("usb.name")}</label><input type="text" name="name" value="{e(freier_displayname())}" required pattern="[a-z0-9][a-z0-9\\-]{{0,30}}">
<div class="klein">{T("display.name_hilfe")}</div>{wlan}
<label style="margin-top:12px"><input type="checkbox" name="bestaetigt" required> <b>{T("display.bestaetigen")}</b></label>
<label>{T("usb.login_passwort")}</label><input type="password" name="login_passwort" autocomplete="current-password" required>
<p><button class="gefahr">⚡ {T("display.einrichten_knopf")}</button></p></form>"""
            else:
                formular = f'<p class="minus">⚠ {T("display.passt_nicht", chip=e(g["chip"]), flash=e(g["flash"]))}</p>'
        einrichten = (f'<div class="karte"><h3 style="margin-top:0">🔌 {T("display.einrichten")}</h3><p>{T("display.einrichten_text")}</p>'
                      + "".join(f'<p class="klein">{T("usb.firmware", version=e(display_firmware_info(t).get("version", "?")), board=e(display_firmware_info(t).get("board", "")))}</p>'
                                for t in DISPLAY_TYPEN) +
                      f'{hinweise}{tabelle}{formular}<p class="klein">{T("display.sicherheit")}</p></div>')
    return seite(T("display.titel"), kopf + liste + einrichten, aktiv="system")


def display_post(handler, pfad, form):
    """POST /display/… – gibt die Antwort des Handlers zurück."""
    wert = lambda k: form.get(k, [""])[0].strip()
    try:
        if pfad == "/display/pruefen":
            with flash_sperre:
                if DISPLAY_FLASH["laeuft"] or FLASH["laeuft"]:
                    raise ValueError(T("usb.laeuft_schon"))
                DISPLAY_FLASH.update(ergebnis=None, fehler="", log=[], schritt="", prozent=0)
            display_pruefen(wert("port"))
        elif pfad == "/display/einbinden":
            display_einrichten(form, handler.client_address[0])
        elif pfad == "/display/fertig":
            with flash_sperre:
                if not DISPLAY_FLASH["laeuft"]:
                    DISPLAY_FLASH.update(ergebnis=None, fehler="", log=[], schritt="", prozent=0)
        elif pfad == "/display/speichern":
            display_einstellungen(form)
            return handler.senden(seite_display(T("meldung.gespeichert")))
        elif pfad == "/display/senden":
            display_einstellungen(form)
            display_runde(wert("id"))
            st = DISPLAY_STATUS.get(wert("id"), {})
            if not st.get("ok"):
                raise ValueError(T("display.nicht_erreicht", fehler=st.get("fehler") or "?"))
            return handler.senden(seite_display(T("display.gesendet")))
        elif pfad == "/display/update":
            display_update_starten(form, handler.client_address[0])
        elif pfad == "/display/loeschen":
            display_entfernen(wert("id"))
        else:
            return handler.senden(T("http.nicht_gefunden"), "text/plain; charset=utf-8", 404)
    except (ValueError, RuntimeError) as e:
        return handler.senden(seite_display(str(e), True))
    return handler.weiter("/display")


aufgabe_anmelden("display", display_schleife)       # startet start.py (bausteine/einhaengen.py)


def display_diagnose_html(d):
    e = html.escape
    st = DISPLAY_STATUS.get(d["id"], {})
    typ = display_typ(d)
    link = (f' <a class="klein-knopf" href="/display#display-{e(d["id"])}">⚙ {T("geraet.st_oeffnen")}</a>'
            if darf_pfad("GET", "/display") else "")
    zl = []
    if not d.get("an", True):
        zl.append(zeile(T("geraet.st_zustand"), T("display.aus"), 1))
    elif st.get("ok"):
        zl.append(zeile(T("geraet.st_zustand"), T("geraet.dsp_ok"), 0, T("geraet.dsp_zuletzt", zeit=_vor_text(st.get("zeit")))))
    elif st.get("ok") is False:
        zl.append(zeile(T("geraet.st_zustand"), f'<b class="minus">{T("geraet.st_nicht_erreichbar")}</b>', 2, e(st.get("fehler") or "?")))
    else:
        zl.append(zeile(T("geraet.st_zustand"), T("display.noch_nicht")))
    zl.append(zeile(T("geraet.chip"), e(DISPLAY_TYPEN[typ]["name"])))
    ist, neu = st.get("version") or "", str(display_firmware_info(typ).get("version") or "")
    alt = bool(ist) and display_fw_nr(neu, typ) > display_fw_nr(ist, typ)
    zl.append(zeile(T("geraet.firmware"), e(ist or "?") + (f' <span class="klein">({T("geraet.dsp_neu", neu=e(neu))})</span>' if alt else ""),
                    1 if alt else 0 if ist else None))
    if isinstance(st.get("rssi"), int):
        guete, stufe = rssi_text(st["rssi"])
        zl.append(zeile(T("geraet.wlan_staerke"), f'{e(guete)} ({st["rssi"]} dBm)', stufe))
    zl.append(zeile(T("display.adresse"), e(d.get("adresse") or "–")))
    kams = [kamera_name(KAMERAS[k]) for k in d.get("kameras") or [] if k in KAMERAS]
    zl.append(zeile(T("display.kameras"), e(", ".join(kams)) if kams else T("geraet.dsp_alle")))
    return f'<h3 style="margin-top:0">🖥 {e(d["name"])}{link}</h3>' + tabelle(zl)


# ------------------------------------------------------------------ Seite


def _nav_displays(m):
    if not _darf("/display"):
        return ""
    d_eintraege = _a("/display", "🖥 " + T("nav.alle_displays"), m["aktiv"] == "display") + "".join(
        _a(f"/display#display-{html.escape(d['id'])}", "🖥 " + html.escape(d["name"])) for d in lade_displays())
    return _unter(_a("/display", "🖥 " + T("nav.displays"), m["aktiv"] == "display"), d_eintraege)


def displays_sensoren_karte():
    """Karte auf der Seite „Alle Sensoren“."""
    e = html.escape
    displays = lade_displays()
    if not displays or not darf_pfad("GET", "/display"):
        return ""
    zeilen = ""
    for d in displays:
        st = DISPLAY_STATUS.get(d["id"], {})
        zustand_ = (T("display.aus") if not d.get("an", True)
                    else "✅ " + T("display.ok", zeit=e(_display_zeit(datetime.fromtimestamp(st["zeit"])))) if st.get("ok")
                    else "⚠ " + e(st.get("fehler") or "?") if st.get("ok") is False else T("display.noch_nicht"))
        namen = ", ".join(e(kamera_name(KAMERAS[i])) for i in d.get("kameras") or [] if i in KAMERAS) or "–"
        zeilen += (f'<tr><td><b>🖥 {e(d["name"])}</b></td><td>{zustand_}</td><td>{namen}</td>'
                   f'<td><a href="/display#display-{e(d["id"])}">⚙ {T("nav.einstellungen_kurz")}</a></td></tr>')
    return (f'<div class="karte"><h3 style="margin-top:0">🖥 {T("nav.displays")}</h3><div style="overflow-x:auto">'
            f'<table class="links"><tr><th>{T("sensoren.display")}</th><th>{T("sensoren.zustand")}</th>'
            f'<th>{T("display.kameras")}</th><th></th></tr>{zeilen}</table></div></div>')


route("GET", "/display", lambda a: seite_display(), "kameras")
for _p in ("pruefen", "einbinden", "fertig", "speichern", "senden", "loeschen", "update"):
    route("POST", f"/display/{_p}", lambda a: display_post(a.handler, a.pfad, a.formular_alle), "kameras")
menue_anmelden("uebersicht", _nav_displays, 300)
geraetetyp_anmelden("dsp", lambda: [{"id": d["id"], "name": d.get("name") or d["id"], "symbol": "🖥",
                                     "html": display_diagnose_html(d)} for d in lade_displays()], "kameras")
einst_thema_anmelden(("sensoren", "geraete"), "display", "🖥", display_karte, "kameras", nach=("anzeige", "abgleich", "verbund"))
ereignis_anmelden("sensor.geaendert", lambda daten: DISPLAY_WECKEN.set())
haken_anmelden("alle_sensoren", displays_sensoren_karte)
NUR_ERWEITERT.add("display")
sprachschluessel_anmelden(lambda: {f"display.t_{k}" for k in DISPLAY_TEXTE} | {f"display.quelle_{q}" for q in KLIMA_QUELLEN})
