# Baustein von FloraSpec: Kamera per USB einbinden (flashen mit esptool).
# Kein eigenständiges Modul: floraspec.py lädt alle Bausteine der Reihe nach in einen gemeinsamen
# Namensraum (wie früher die eine große Datei). Reihenfolge und Übersicht: bausteine/README.md

# FloraSpec spielt die fertige FloraSpecCam-Firmware (firmware/bin/) über USB auf und erzeugt dabei für jede Kamera
# neue Geheimnisse: Schlüssel + Zertifikat (der Schlüssel existiert danach nur in der Kamera), ein zufälliges
# Kamera-Passwort (die Kamera bekommt nur seinen Hash) und schreibt sie zusammen mit Name und WLAN in die
# Partition „floraspec“. Nichts passiert automatisch: Geräte werden nur angezeigt; gelöscht und bespielt wird
# erst nach „Prüfen“, Bestätigung und Klick – und nur das geprüfte Gerät (gleiche MAC).
FIRMWARE_ORDNER = Path(os.environ.get("FLORASPEC_FIRMWARE_ORDNER")       # Umgebungsvariable nur für Tests
                       or Path(__file__).resolve().parent / "firmware" / "bin" / "esp32s3-cam")
USB_HERSTELLER = {"303a": "Espressif", "10c4": "Silicon Labs CP210x", "1a86": "WCH CH340/CH9102", "0403": "FTDI"}
FLASH = {"laeuft": False, "schritt": "", "prozent": 0, "log": [], "ergebnis": None, "fehler": "", "geprueft": None,
         "verwendung": "pflanzen", "art": "usb", "wlan_gewaehlt": None}   # art: „usb“ oder „wlan“ (kamera_wlan.py)     # Vorwahl „Verwendung“ (/usb?verwendung=tracker: „Neue Trackercam“)
USB_VERWENDUNGEN = ["pflanzen"]       # + "frei" (Modul freecam), "tracker" (Modul tracker)
flash_sperre = threading.Lock()
ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")


def firmware_info():
    return json_lesen(FIRMWARE_ORDNER / "firmware.json", {})


def esptool_befehl():
    """esptool: als Python-Modul, als Programm (apt install esptool) oder aus der Arduino-Installation."""
    try:
        import esptool  # noqa: F401
        return [sys.executable, "-m", "esptool"]
    except ImportError:
        pass
    for name in ("esptool", "esptool.py"):
        if shutil.which(name):
            return [shutil.which(name)]
    arduino = sorted(Path.home().glob(".arduino15/packages/esp32/tools/esptool_py/*/esptool"))
    return [str(arduino[-1])] if arduino else None


def usb_geraete():
    """Angesteckte serielle USB-Geräte (nur anzeigen – es wird nichts darauf geschrieben)."""
    erg = []
    sysfs = Path("/sys/class/tty")
    if sysfs.is_dir():
        for tty in sorted(list(sysfs.glob("ttyACM*")) + list(sysfs.glob("ttyUSB*"))):
            try:
                d = (tty / "device").resolve()
            except OSError:
                continue
            while d != d.parent and not (d / "idVendor").exists():
                d = d.parent
            lies = lambda n: (d / n).read_text(errors="replace").strip() if (d / n).exists() else ""
            port = f"/dev/{tty.name}"
            erg.append({"port": port, "vid": lies("idVendor"), "pid": lies("idProduct"), "produkt": lies("product"),
                        "hersteller": lies("manufacturer"), "seriennr": lies("serial"),
                        "zugriff": os.access(port, os.R_OK | os.W_OK)})
    else:
        try:
            from serial.tools import list_ports
            for x in list_ports.comports():
                erg.append({"port": x.device, "vid": f"{x.vid:04x}" if x.vid else "", "pid": f"{x.pid:04x}" if x.pid else "",
                            "produkt": x.product or x.description or "", "hersteller": x.manufacturer or "",
                            "seriennr": x.serial_number or "", "zugriff": True})
        except ImportError:
            pass
    for g in erg:
        g["art"] = USB_HERSTELLER.get(g["vid"], "")
    return [g for g in erg if g["art"]]          # nur Geräte, die eine ESP32-Kamera sein können


def esptool_lauf(argumente, timeout=600, fortschritt=None):
    """Startet esptool, sammelt die Ausgabe (ohne Farbcodes) und meldet Prozentangaben."""
    befehl = esptool_befehl()
    if not befehl:
        raise RuntimeError(T("usb.kein_esptool"))
    proc = subprocess.Popen(befehl + argumente, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, **OHNE_FENSTER)
    ausgabe, zeile = [], b""
    ende = time.time() + timeout
    while True:
        b = proc.stdout.read1(256) if hasattr(proc.stdout, "read1") else proc.stdout.read(1)
        if not b:
            break
        zeile += b
        while re.search(rb"[\r\n]", zeile):
            teil, zeile = re.split(rb"[\r\n]", zeile, maxsplit=1)
            text = ANSI.sub("", teil.decode(errors="replace")).strip()
            if text:
                ausgabe.append(text)
                m = re.search(r"(\d+(?:\.\d+)?) ?%", text)
                if fortschritt:
                    fortschritt(text, float(m.group(1)) if m else None)
        if time.time() > ende:
            proc.kill()
            raise RuntimeError(T("usb.zeitueberschreitung"))
    rest = ANSI.sub("", zeile.decode(errors="replace")).strip()
    if rest:
        ausgabe.append(rest)
    if proc.wait() != 0:
        letzte = [z for z in ausgabe if "rror" in z or "ailed" in z] or ausgabe[-3:]
        raise RuntimeError(T("usb.esptool_fehler", text=" / ".join(letzte[-3:])))
    return ausgabe


def usb_pruefen(port):
    """Liest Chip, Speicher und MAC aus (schreibt nichts). Startet die Kamera danach neu."""
    if port not in {g["port"] for g in usb_geraete()}:
        raise ValueError(T("usb.unbekannt"))
    text = "\n".join(esptool_lauf(["--port", port, "--chip", "auto", "--before", "default_reset",
                                   "--after", "hard_reset", "flash_id"], timeout=90))
    chip = re.search(r"(?:Chip is|Chip type:)\s*(ESP32[-\w]*)", text)
    flash = re.search(r"Detected flash size:\s*(\w+)", text)
    mac = re.search(r"MAC:\s*([0-9a-fA-F:]{17})", text)
    psram = re.search(r"PSRAM (\d+MB)", text)
    info = {"port": port, "chip": chip.group(1) if chip else "?", "flash": flash.group(1) if flash else "?",
            "mac": mac.group(1).lower() if mac else "", "psram": psram.group(1) if psram else "",
            "zeit": time.time()}
    fw = firmware_info()
    info["passt"] = (info["chip"].upper() == "ESP32-S3" and info["flash"] == fw.get("flash_groesse", "16MB")
                     and bool(info["mac"]))
    with flash_sperre:
        FLASH["geprueft"] = info
    melde(f"USB-Gerät geprüft: {info['chip']}, {info['flash']} Flash, MAC {info['mac']} an {port}")
    return info


def zertifikat_neu(name):
    """Neuer EC-Schlüssel (P-256) und selbst ausgestelltes Zertifikat für name.local – nur im Speicher."""
    openssl = shutil.which("openssl")
    if openssl:
        with tempfile.TemporaryDirectory(prefix="floraspec-") as d:
            schl, zert = Path(d) / "s.pem", Path(d) / "z.pem"
            subprocess.run([openssl, "req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:prime256v1",
                            "-nodes", "-keyout", str(schl), "-out", str(zert), "-days", "9125",
                            "-subj", f"/CN={name}.local/O=FloraSpec",
                            "-addext", f"subjectAltName=DNS:{name}.local,DNS:{name}"],
                           check=True, capture_output=True, timeout=60, **OHNE_FENSTER)
            return schl.read_bytes(), zert.read_bytes()
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID
    k = ec.generate_private_key(ec.SECP256R1())
    n = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, f"{name}.local")])
    jetzt = datetime.now(timezone.utc)
    z = (x509.CertificateBuilder().subject_name(n).issuer_name(n).public_key(k.public_key())
         .serial_number(x509.random_serial_number()).not_valid_before(jetzt - timedelta(days=1))
         .not_valid_after(jetzt + timedelta(days=9125))
         .add_extension(x509.SubjectAlternativeName([x509.DNSName(f"{name}.local"), x509.DNSName(name)]), False)
         .sign(k, hashes.SHA256()))
    return (k.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                            serialization.NoEncryption()), z.public_bytes(serialization.Encoding.PEM))


def konfig_blob(name, ssid, wlan_pw, zert, schl, pw_hash, leds_aus):
    """Inhalt der Partition „floraspec“ (Aufbau siehe firmware/FloraSpecCam/konfig.cpp)."""
    eintraege = [(1, name.encode()), (2, ssid.encode()), (3, wlan_pw.encode()), (4, zert), (5, schl),
                 (6, pw_hash), (7, bytes([1 if leds_aus else 0]))]
    nutz = b"".join(struct.pack("<BH", t, len(d)) + d for t, d in eintraege)
    kopf = b"PLNT" + struct.pack("<HI", 1, len(nutz))
    return kopf + nutz + struct.pack("<I", zlib.crc32(kopf + nutz) & 0xFFFFFFFF)


def kamera_status_direkt(url, passwort, fingerabdruck, timeout=8):
    """/status einer frisch eingebundenen Kamera – mit Passwort und dem bekannten Fingerabdruck."""
    u = urllib.parse.urlsplit(url)
    v = http.client.HTTPSConnection(u.hostname, u.port or 443, timeout=timeout, context=kamera_tls())
    try:
        v.connect()
        if not hmac.compare_digest(hashlib.sha256(v.sock.getpeercert(binary_form=True)).hexdigest(), fingerabdruck):
            raise KameraFehler(T("kamera.zertifikat_fremd"))
        v.request("GET", "/status", headers={"Authorization": "Bearer " + passwort})
        a = v.getresponse()
        daten = a.read()
        if a.status != 200:
            raise KameraHttpFehler(f"HTTP {a.status}")
        return json.loads(daten)
    finally:
        v.close()


def freier_kameraname(ausser_id=None):
    belegt = set()
    for e in lade_gesamt()["kameras"]:
        if e["id"] != ausser_id:
            belegt.add(urllib.parse.urlsplit(e.get("kamera_url", "")).hostname or "")
    n = 1
    while f"floraspec-cam{n}.local" in belegt or f"planty-cam{n}.local" in belegt:  # ALT_PLANTY
        n += 1
    return f"floraspec-cam{n}"


def kamera_eintragen_und_warten(schritt, ziel, name, platz, modus, passwort, fp, url, meldung):
    """Gemeinsamer Schluss von „per USB“ und „im WLAN“ einbinden: in FloraSpec eintragen (neue Kamera oder ziel
    erneuern), auf die Kamera warten, Ergebnis in FLASH."""
    schritt(T("usb.schritt_floraspec"), 90)
    if ziel == "neu":
        with config_sperre:
            roh = lade_gesamt()
            vorhanden = {e["id"] for e in roh["kameras"]}
            n = 1
            while f"kamera-{n}" in vorhanden or (KAMERA_ORDNER / f"kamera-{n}").exists():
                n += 1
            kid = f"kamera-{n}"
            roh["kameras"].append({"id": kid, "name": platz or name, "kamera_url": url, "kamera_passwort": passwort,
                                   "kamera_zertifikat": fp, "grow_laeuft": False,
                                   "modus": "frei" if modus == "tracker" else modus, "tracker": modus == "tracker"})
            speichere_gesamt(roh)
        kamera_starten(kid)
    else:
        kid = ziel
        with config_sperre:
            roh = lade_gesamt()
            for e in roh["kameras"]:
                if e["id"] == kid:
                    e.update(kamera_url=url, kamera_passwort=passwort, kamera_zertifikat=fp)
            speichere_gesamt(roh)
    token = _aktuell.set(KAMERAS[kid])
    tausch = False
    try:
        melde(meldung)
        zustand("zertifikat_fremd", "")
        pause = pause_info()
        if pause and pause.get("tausch"):     # Kamera-Tausch: ab jetzt läuft die Frist fürs Ausrichten
            pause["eingebunden"] = datetime.now().replace(microsecond=0).isoformat()
            json_schreiben(P().pause, pause)
            tausch = True
        P().jetzt_foto.set()                  # Aufnahme neu planen (Freecam: gleich mit der neuen Kamera)
    finally:
        _aktuell.reset(token)
    schritt(T("usb.schritt_warten"), 93)
    status, ende = None, time.time() + 120
    while time.time() < ende:
        try:
            status = kamera_status_direkt(url, passwort, fp)
            break
        except Exception:
            time.sleep(3)
    passwort = None
    if status:
        token = _aktuell.set(KAMERAS[kid])
        try:
            kamera_info_merken(status)
        finally:
            _aktuell.reset(token)
    with flash_sperre:
        FLASH["log"] = (FLASH["log"] + [time.strftime("%H:%M:%S ") + (T("kwlan.log_online", sensor=(status or {}).get("sensor", "?"))
                                         if status else T("kwlan.log_offline"))])[-60:]
        FLASH.update(ergebnis={"kamera": kid, "name": name, "online": bool(status), "sensor": (status or {}).get("sensor", ""),
                               "rssi": (status or {}).get("rssi"), "neu": ziel == "neu",
                               "tausch": tausch, "frei": kamera_modus(KAMERAS[kid]) == "frei",
                               "tracker": modus == "tracker" and ziel == "neu"},
                     schritt=T("usb.fertig") if status else T("usb.fertig_offline"), prozent=100)


def flash_job(port, mac, ziel, name, platz, ssid, wlan_pw, leds_aus, modus="pflanzen"):
    """Läuft im Hintergrund: prüfen, Geheimnisse erzeugen, löschen, bespielen, in FloraSpec eintragen, warten."""
    def schritt(text, prozent=None):
        with flash_sperre:
            FLASH["schritt"] = text
            if prozent is not None:
                FLASH["prozent"] = prozent

    def log(text, prozent=None):
        with flash_sperre:
            if not re.search(r"\d+(\.\d+)? ?%", text) or not FLASH["log"] or not re.search(r"\d ?%", FLASH["log"][-1]):
                FLASH["log"].append(text)
            else:
                FLASH["log"][-1] = text
            FLASH["log"] = FLASH["log"][-60:]
            if prozent is not None:
                FLASH["prozent"] = FLASH.get("basis", 0) + prozent * FLASH.get("anteil", 0) / 100
    try:
        fw = firmware_info()
        schritt(T("usb.schritt_pruefen"), 2)
        info = usb_pruefen(port)
        if info["mac"] != mac:
            raise RuntimeError(T("usb.anderes_geraet"))
        if not info["passt"]:
            raise RuntimeError(T("usb.passt_nicht", chip=info["chip"], flash=info["flash"]))
        schritt(T("usb.schritt_geheimnisse"), 5)
        schl, zert = zertifikat_neu(name)
        fp = hashlib.sha256(ssl.PEM_cert_to_DER_cert(zert.decode())).hexdigest()
        passwort = secrets.token_urlsafe(32)
        blob = konfig_blob(name, ssid, wlan_pw, zert, schl, hashlib.sha256(passwort.encode()).digest(), leds_aus)
        schl = None
        with tempfile.TemporaryDirectory(prefix="floraspec-flash-") as d:
            konfig = Path(d) / "konfig.bin"
            fd = os.open(konfig, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "wb") as f:
                f.write(blob)
            try:
                schritt(T("usb.schritt_loeschen"), 8)
                FLASH.update(basis=8, anteil=25)
                esptool_lauf(["--port", port, "--chip", "esp32s3", "--before", "default_reset",
                              "--after", "no_reset", "erase_flash"], timeout=300, fortschritt=log)
                schritt(T("usb.schritt_schreiben", version=fw.get("version", "?")), 33)
                FLASH.update(basis=33, anteil=55)
                teile = []
                for t in fw["teile"]:
                    teile += [t["adresse"], str(FIRMWARE_ORDNER / t["datei"])]
                esptool_lauf(["--port", port, "--chip", "esp32s3", "--before", "default_reset", "--after", "hard_reset",
                              "write_flash", "--flash_mode", fw["flash_modus"], "--flash_freq", fw["flash_takt"],
                              "--flash_size", fw["flash_groesse"]] + teile + [fw["konfig_adresse"], str(konfig)],
                             timeout=600, fortschritt=log)
            finally:
                with open(konfig, "r+b") as f:         # Geheimnisse überschreiben, bevor die Datei verschwindet
                    f.write(b"\0" * len(blob))
                    f.flush()
                    os.fsync(f.fileno())
        blob = None
        kamera_eintragen_und_warten(schritt, ziel, name, platz, modus, passwort, fp, f"https://{name}.local",
                                    f"Kamera per USB eingebunden: {name} (MAC {mac}, Firmware {fw.get('version')}, "
                                    f"Fingerabdruck {fingerabdruck_kurz(fp)})")
        passwort = None
    except Exception as e:
        melde(f"Kamera einbinden fehlgeschlagen: {e}")
        with flash_sperre:
            FLASH.update(fehler=str(e), schritt=T("usb.fehlgeschlagen"))
    finally:
        with flash_sperre:
            FLASH["laeuft"] = False
            FLASH["geprueft"] = None


def lade_wlan():
    w = lade_gesamt().get("wlan")
    return w if isinstance(w, dict) else {}


def einbinden_eingaben(form):
    """Gemeinsame Eingaben von „per USB“ und „im WLAN“ einbinden prüfen → (ziel, name, platz, modus)."""
    wert = lambda k: form.get(k, [""])[0]
    ziel = wert("ziel")
    ids = {e["id"] for e in lade_gesamt()["kameras"]}
    if ziel != "neu" and ziel not in ids:
        raise ValueError(T("usb.ziel_fehlt"))
    name = wert("name").strip().lower()
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,30}", name):
        raise ValueError(T("usb.name_ungueltig"))
    for e in lade_gesamt()["kameras"]:
        if e["id"] != ziel and urllib.parse.urlsplit(e.get("kamera_url", "")).hostname == f"{name}.local":
            raise ValueError(T("usb.name_belegt", name=name))
    platz = wert("platz").strip()[:60]
    modus = wert("verwendung") if wert("verwendung") in USB_VERWENDUNGEN else "pflanzen"
    return ziel, name, platz, modus


def usb_einbinden(form, ip):
    """Prüft die Eingaben und startet das Einbinden im Hintergrund."""
    wert = lambda k: form.get(k, [""])[0]
    with flash_sperre:
        if FLASH["laeuft"]:
            raise ValueError(T("usb.laeuft_schon"))
        g = FLASH["geprueft"]
    if not g or g["port"] != wert("port") or g["mac"] != wert("mac") or time.time() - g["zeit"] > 600:
        raise ValueError(T("usb.erst_pruefen"))
    if not g["passt"]:
        raise ValueError(T("usb.passt_nicht", chip=g["chip"], flash=g["flash"]))
    if "bestaetigt" not in form:
        raise ValueError(T("usb.bestaetigen_fehlt"))
    login_bestaetigen(ip, wert("login_passwort"))
    if not firmware_info().get("teile"):
        raise ValueError(T("usb.keine_firmware"))
    ziel, name, platz, modus = einbinden_eingaben(form)
    gespeichert = lade_wlan()
    ssid, wlan_pw = gespeichert.get("ssid", ""), gespeichert.get("passwort", "")
    if not ssid:
        raise ValueError(T("wlan.fehlt"))
    with flash_sperre:
        FLASH.update(laeuft=True, art="usb", schritt=T("usb.schritt_start"), prozent=0, log=[], ergebnis=None, fehler="")
    threading.Thread(target=flash_job, args=(g["port"], g["mac"], ziel, name, platz, ssid, wlan_pw,
                                             "leds_aus" in form, modus), daemon=True, name="flashen").start()


def usb_geraete_html():
    e = html.escape
    geraete = usb_geraete()
    if not geraete:
        return f'<p class="klein">{T("usb.keine_geraete")}</p>'
    zeilen = ""
    for g in geraete:
        rechte = "" if g["zugriff"] else f'<br><span class="minus klein">{T("usb.keine_rechte")}</span>'
        zeilen += (f'<tr><td><code>{e(g["port"])}</code></td><td>{e(g["art"])}<br><span class="klein">{e(g["produkt"])}</span></td>'
                   f'<td><code>{e(g["seriennr"])}</code></td><td><form method="post" action="/usb/pruefen" style="margin:0">'
                   f'<input type="hidden" name="port" value="{e(g["port"])}"><button{" disabled" if not g["zugriff"] else ""}>'
                   f'🔍 {T("usb.pruefen")}</button></form>{rechte}</td></tr>')
    return (f'<table><tr><th>{T("usb.port")}</th><th>{T("usb.geraet")}</th><th>{T("usb.seriennr")}</th><th></th></tr>'
            f'{zeilen}</table>')


def einbinden_formular(aktion, titel, kopfzeile, versteckt, kamera_id, verwendung, usb=True):
    """Formular „Wofür ist die Kamera?“ – gemeinsam für „per USB“ und „im WLAN“ einbinden."""
    e = html.escape
    kams = lade_gesamt()["kameras"]
    vorwahl = kamera_id if kamera_id in {k["id"] for k in kams} else "neu"
    optionen = "".join(f'<option value="{e(k["id"])}"{" selected" if k["id"] == vorwahl else ""}>'
                       f'{T("usb.ziel_ersetzt", name=e(k.get("name", k["id"])))}</option>' for k in kams)
    optionen += f'<option value="neu"{" selected" if vorwahl == "neu" else ""}>{T("usb.ziel_neu")}</option>'
    name = freier_kameraname(vorwahl if vorwahl != "neu" else None)
    for k in kams:
        h = urllib.parse.urlsplit(k.get("kamera_url", "")).hostname or ""
        if k["id"] == vorwahl and re.fullmatch(r"(?:floraspec|planty)-cam\d+\.local", h):  # ALT_PLANTY: alter Name bleibt
            name = h[:-6]
    if usb:
        wlan = (f'<p>📶 {T("usb.wlan_nutzt", ssid=e(lade_wlan().get("ssid", "")))} <a href="#wlan">{T("usb.wlan_aendern")}</a></p>')
        loeschen = f'<label style="margin-top:12px"><input type="checkbox" name="bestaetigt" required> <b>{T("usb.bestaetigen")}</b></label>'
        knopf, sicherheit = f'<button class="gefahr">⚡ {T("usb.einbinden")}</button>', T("usb.sicherheit")
    else:
        wlan, loeschen = "", ""
        knopf, sicherheit = f'<button>📶 {T("kwlan.einbinden")}</button>', T("kwlan.sicherheit")
    return f"""<div class="karte"><h3 style="margin-top:0">{titel}</h3>
{kopfzeile}
<form method="post" action="{aktion}">{versteckt}
<label>{T("usb.ziel")}</label><select name="ziel" onchange="document.getElementById('verwendung').style.display=this.value=='neu'?'':'none'">{optionen}</select>
<div id="verwendung"{"" if vorwahl == "neu" else ' style="display:none"'}><label>{T("usb.verwendung")}</label>
{"".join(f'<label><input type="radio" name="verwendung" value="{v}"{" checked" if v == verwendung else ""}> '
         f'{T("usb.verwendung_" + v)}</label>' for v in USB_VERWENDUNGEN)}</div>
<label>{T("usb.platz")}</label><input type="text" name="platz" maxlength="60" placeholder="{e(T("form.kamera_name_bsp"))}">
<div class="klein">{T("usb.platz_hilfe")}</div>
<label>{T("usb.name")}</label><input type="text" name="name" value="{e(name)}" required pattern="[a-z0-9][a-z0-9\\-]{{0,30}}">
<div class="klein">{T("usb.name_hilfe")}</div>
{wlan}
<label><input type="checkbox" name="leds_aus" checked> {T("usb.leds_aus")}</label>
{loeschen}
<label>{T("usb.login_passwort")}</label><input type="password" name="login_passwort" autocomplete="current-password" required>
<p>{knopf}</p></form>
<p class="klein">{sicherheit}</p></div>"""


SCOUT_URL = "https://github.com/artetremo-cell/floraspec-scout"


def seite_usb(meldung="", fehler=False, kamera_id=None, wlan=("", False), verwendung=None):
    e = html.escape
    if verwendung in USB_VERWENDUNGEN:
        with flash_sperre:
            FLASH["verwendung"] = verwendung
    fw = firmware_info()
    werkzeug = esptool_befehl()
    with flash_sperre:
        zustand_ = {k: (copy.deepcopy(v) if isinstance(v, (dict, list)) else v) for k, v in FLASH.items()}
    if meldung:
        farbe = "var(--gefahr)" if fehler else "var(--plus)"
        meldung = f'<p style="border-left:4px solid {farbe};padding:6px 10px;background:var(--bg)"><b>{e(meldung)}</b></p>'
    hinweise = ""
    if not werkzeug:
        hinweise += f'<p class="minus">⚠ {T("usb.kein_esptool")}</p>'
    if not fw.get("teile"):
        hinweise += f'<p class="minus">⚠ {T("usb.keine_firmware")}</p>'
    kopf = (f'<div class="karte"><h2 style="margin-top:0">🔌 {T("usb.titel")}{hilfe_knopf("flashen")}</h2>{meldung}'
            f'<p>{T("usb.intro")}</p><p class="klein">{T("usb.firmware", version=e(fw.get("version", "?")), board=e(fw.get("board", "")))}</p>'
            f'{hinweise}</div>')
    # läuft gerade / Ergebnis
    if zustand_["laeuft"] or zustand_["ergebnis"] or zustand_["fehler"]:
        if zustand_["ergebnis"]:
            r = zustand_["ergebnis"]
            if r.get("tracker"):
                ziel_, knopf = "/tracker_einrichten", T("usb.weiter_tracker")
            elif r.get("frei"):
                ziel_, knopf = "/", T("usb.weiter_frei")
            elif r.get("tausch"):
                ziel_, knopf = "/", T("usb.weiter_tausch")
            elif r["neu"]:
                ziel_, knopf = "/einrichten", T("usb.weiter_grow")
            else:
                ziel_, knopf = "/einstellungen", T("usb.weiter_einstellungen")
            weiter = f'<a href="/k/{e(r["kamera"])}{ziel_}"><button type="button">{knopf}</button></a>'
            vorsilbe = "usb" if zustand_["art"] == "usb" else "kwlan"
            text = (T(vorsilbe + ".ergebnis_online", name=e(r["name"]), sensor=e(r["sensor"] or "?")) if r["online"]
                    else T(vorsilbe + ".ergebnis_offline", name=e(r["name"])))
            ende = f'<p>✅ {text}</p><form method="post" action="/usb/fertig" style="margin:0"><p>{weiter} <button type="submit">{T("usb.weitere")}</button></p></form>'
        elif zustand_["fehler"]:
            ende = (f'<p class="minus">❌ {e(zustand_["fehler"])}</p><form method="post" action="/usb/fertig">'
                    f'<button>{T("usb.nochmal")}</button></form>')
        else:
            ende = f'<p class="klein">{T("usb.nicht_abziehen") if zustand_["art"] == "usb" else T("kwlan.hinweis_lauf")}</p>'
        log = e("\n".join(zustand_["log"][-12:]))
        pre = (f'<div class="klein" style="margin-top:10px">📋 {T("usb.protokoll")}</div>'
               f'<pre class="klein" style="white-space:pre-wrap;min-height:7em;max-height:16em;overflow:auto;margin-top:4px;'
               f'padding:8px;border:1px solid var(--linie);border-radius:6px;background:var(--feld)">{log or "…"}</pre>')
        lauf = (f'<div class="karte" id="lauf" data-laeuft="{1 if zustand_["laeuft"] else 0}"><h3 style="margin-top:0">{e(zustand_["schritt"])}</h3>'
                f'<div style="background:var(--bg);border-radius:6px;height:14px;overflow:hidden"><div style="background:var(--akzent);'
                f'height:100%;width:{int(zustand_["prozent"])}%"></div></div>{pre}{ende}</div>')
        nachladen = teil_nachladen("lauf", "/usb", 1500) if zustand_["laeuft"] else ""
        return seite(T("seite.usb"), kopf + lauf + nachladen, hinweise=False)
    g = zustand_["geprueft"]
    form = ""
    if g and time.time() - g["zeit"] < 600:
        if not g["passt"]:
            form = f'<div class="karte"><p class="minus">⚠ {T("usb.passt_nicht", chip=e(g["chip"]), flash=e(g["flash"]))}</p></div>'
        else:
            w = lade_wlan()
            kopfzeile = (f'<p>✅ <b>{e(g["chip"])}</b> · {e(g["flash"])} Flash{" · PSRAM " + e(g["psram"]) if g["psram"] else ""}'
                         f' · MAC <code>{e(g["mac"])}</code> · <code>{e(g["port"])}</code></p>')
            if not w.get("ssid"):
                form = (f'<div class="karte"><h3 style="margin-top:0">{T("usb.geprueft_titel")}</h3>'
                        f'<p>✅ <b>{e(g["chip"])}</b> · MAC <code>{e(g["mac"])}</code></p>'
                        f'<p class="minus">⚠ {T("wlan.fehlt")}</p></div>')
            else:
                form = einbinden_formular(
                    "/usb/einbinden", T("usb.geprueft_titel"), kopfzeile,
                    f'<input type="hidden" name="port" value="{e(g["port"])}"><input type="hidden" name="mac" value="{e(g["mac"])}">',
                    kamera_id, zustand_["verwendung"], usb=True)
    liste = (f'<div class="karte"><h3 style="margin-top:0">{T("usb.geraete_titel")}</h3><div id="usb-liste">{usb_geraete_html()}</div>'
             f'<p class="klein">{T("usb.geraete_hilfe")}</p></div>'
             '<script>setInterval(function(){fetch("/usb/geraete").then(function(r){return r.text()}).then(function(t){'
             'var l=document.getElementById("usb-liste");if(l.innerHTML!==t)l.innerHTML=t})},3000)</script>')
    scout = (f'<div class="karte"><h3 style="margin-top:0">🔍 {T("usb.scout_titel")}</h3><p>{T("usb.scout_text")}</p>'
             f'<p><a href="{SCOUT_URL}" target="_blank" rel="noopener noreferrer">{T("usb.scout_link")}</a></p></div>')
    return seite(T("seite.usb"), kopf + form + kwlan_formular_html(kamera_id) + liste + kwlan_karte()
                 + wlan_karte(*wlan, zurueck="/usb") + scout, hinweise=False)
