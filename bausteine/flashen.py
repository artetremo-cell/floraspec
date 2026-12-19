# Baustein von FloraSpec: Werkzeug zum Bespielen per USB (esptool) – gemeinsam für die Module „einbinden“ und „display“.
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


def esp_auslesen(port):
    """Liest Chip, Speicher und MAC aus (schreibt nichts) → {"port", "chip", "flash", "mac"}"""
    if port not in {g["port"] for g in usb_geraete()}:
        raise ValueError(T("usb.unbekannt"))
    text = "\n".join(esptool_lauf(["--port", port, "--chip", "auto", "--before", "default_reset", "--after", "hard_reset",
                                   "flash_id"], timeout=90))
    chip = re.search(r"(?:Chip is|Chip type:)\s*(ESP32[-\w]*)", text)
    flash = re.search(r"Detected flash size:\s*(\w+)", text)
    mac = re.search(r"MAC:\s*([0-9a-fA-F:]{17})", text)
    return {"port": port, "chip": chip.group(1) if chip else "?", "flash": flash.group(1) if flash else "?",
            "mac": mac.group(1).lower() if mac else ""}


def geraete_blob(eintraege):
    """Inhalt der Partition „floraspec“: [(Typ, bytes)] mit Kopf und Prüfsumme (1 Name, 2 WLAN, 3 WLAN-Passwort, 9 Web-Passwort)."""
    nutz = b"".join(struct.pack("<BH", t, len(x)) + x for t, x in eintraege)
    kopf = b"PLNT" + struct.pack("<HI", 1, len(nutz))
    return kopf + nutz + struct.pack("<I", zlib.crc32(kopf + nutz) & 0xFFFFFFFF)


class EspUsb:
    """Sensoren von Modulen per USB einrichten (fs.usb): auslesen, bestätigen lassen, bespielen. Das WLAN setzt FloraSpec
    selbst ein – das Modul bekommt dessen Passwort nie zu sehen. Es läuft immer nur ein Vorgang."""
    CHIPS = {"ESP32": "esp32", "ESP32-S3": "esp32s3"}

    def __init__(self):
        self.sperre = threading.Lock()
        self._leer()

    def _leer(self):
        self.s = {"laeuft": False, "schritt": "", "prozent": 0, "log": [], "fehler": "", "ergebnis": None, "geprueft": None}

    def bereit(self):
        """{"esptool": bool, "ssid": Name des hinterlegten WLANs oder ""}"""
        return {"esptool": bool(esptool_befehl()), "ssid": str(lade_wlan().get("ssid") or "")}

    def geraete(self):
        return usb_geraete()

    def stand(self):
        with self.sperre:
            return copy.deepcopy(self.s)

    def fertig(self):
        with self.sperre:
            if not self.s["laeuft"]:
                self._leer()

    def _besetzt(self):
        andere = globals().get("DISPLAY_FLASH") or {}
        if self.s["laeuft"] or FLASH["laeuft"] or andere.get("laeuft"):
            raise ValueError(T("esp.laeuft"))

    def _auslesen(self, port):
        info = esp_auslesen(port)
        name = info["chip"].upper()
        # „ESP32-D0WD-V3“, „ESP32-PICO-D4“ … sind klassische ESP32; S2, C3, C6, H2 … haben eine andere Bauart
        art = "ESP32-S3" if name.startswith("ESP32-S3") else "ESP32" if re.match(r"ESP32($|-(D|U|PICO))", name) else ""
        return {**info, "typ": self.CHIPS.get(art, ""), "zeit": time.time()}

    def pruefen(self, port):
        """Gerät auslesen (schreibt nichts) → {"port", "chip", "flash", "mac", "typ": "esp32"/"esp32s3"/""}"""
        with self.sperre:
            self._besetzt()
            self._leer()
            self.s.update(laeuft=True, schritt=T("usb.schritt_pruefen"))
        try:
            info = self._auslesen(port)
            with self.sperre:
                self.s["geprueft"] = info
            return info
        finally:
            with self.sperre:
                self.s["laeuft"] = False

    def starten(self, anfrage, ordner, name, passwort, danach):
        """Geprüftes Gerät löschen und bespielen. anfrage.form: port, mac, bestaetigt, login_passwort (FloraSpec-Passwort des
        angemeldeten Kontos). ordner(typ) → Ordner mit firmware.json; danach(mac) läuft nach dem Bespielen, sein Rückgabewert
        steht in stand()["ergebnis"]."""
        w = lade_wlan()
        with self.sperre:
            self._besetzt()
            g = self.s["geprueft"]
        if not g or g["port"] != anfrage.wert("port") or g["mac"] != anfrage.wert("mac") or time.time() - g["zeit"] > 600:
            raise ValueError(T("usb.erst_pruefen"))
        if not g["typ"] or not g["mac"]:
            raise ValueError(T("usb.anderes_geraet"))
        if not anfrage.wert("bestaetigt"):
            raise ValueError(T("usb.bestaetigen_fehlt"))
        if not w.get("ssid"):
            raise ValueError(T("esp.wlan_fehlt"))
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,30}", name):
            raise ValueError(T("usb.name_ungueltig"))
        login_bestaetigen(anfrage.ip, anfrage.wert("login_passwort"))
        ordner = Path(ordner(g["typ"]))
        fw = json_lesen(ordner / "firmware.json", {})
        if not fw.get("teile"):
            raise ValueError(T("esp.keine_firmware"))
        blob = geraete_blob([(1, name.encode()), (2, w["ssid"].encode()), (3, w.get("passwort", "").encode()), (9, passwort.encode())])
        with self.sperre:
            self._besetzt()
            self.s.update(laeuft=True, schritt=T("usb.schritt_start"), prozent=0, log=[], ergebnis=None, fehler="")
        threading.Thread(target=self._lauf, args=(g, fw, ordner, blob, danach), daemon=True, name="esp-flashen").start()

    def _lauf(self, g, fw, ordner, blob, danach):
        def schritt(text, prozent):
            with self.sperre:
                self.s.update(schritt=text, prozent=prozent)

        def mitschrift(basis, anteil):
            def log(text, prozent=None):
                with self.sperre:
                    zeilen = self.s["log"]
                    if prozent is not None and zeilen and "%" in zeilen[-1]:
                        zeilen.pop()
                    self.s["log"] = (zeilen + [text])[-60:]
                    if prozent is not None:
                        self.s["prozent"] = basis + prozent * anteil / 100
            return log
        try:
            schritt(T("usb.schritt_pruefen"), 2)
            if self._auslesen(g["port"])["mac"] != g["mac"]:        # inzwischen umgesteckt?
                raise RuntimeError(T("usb.anderes_geraet"))
            port = ["--port", g["port"], "--chip", fw["chip"], "--before", "default_reset"]
            with tempfile.TemporaryDirectory(prefix="floraspec-esp-") as tmp:
                konfig = Path(tmp) / "konfig.bin"
                with os.fdopen(os.open(konfig, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as f:
                    f.write(blob)
                try:
                    schritt(T("esp.loeschen"), 8)
                    esptool_lauf(port + ["--after", "no_reset", "erase_flash"], timeout=300, fortschritt=mitschrift(8, 25))
                    schritt(T("usb.schritt_schreiben", version=fw["version"]), 33)
                    teile = [x for t in fw["teile"] for x in (t["adresse"], str(ordner / t["datei"]))]
                    esptool_lauf(port + ["--after", "hard_reset", "write_flash", "--flash_mode", fw["flash_modus"], "--flash_freq",
                                         fw["flash_takt"], "--flash_size", fw["flash_groesse"], *teile, fw["konfig_adresse"], str(konfig)],
                                 timeout=600, fortschritt=mitschrift(33, 55))
                finally:
                    konfig.write_bytes(b"\0" * len(blob))
            schritt(T("esp.warten"), 92)
            ergebnis = danach(g["mac"])
            with self.sperre:
                self.s.update(ergebnis=ergebnis, prozent=100, schritt="")
        except Exception as e:                  # noqa: BLE001 – steht auf der Seite
            melde(f"Einrichten per USB fehlgeschlagen: {e}")
            with self.sperre:
                self.s.update(fehler=str(e)[:400], schritt=T("esp.fehler"))
        finally:
            with self.sperre:
                self.s.update(laeuft=False, geprueft=None)


ESP_USB = EspUsb()


def lade_wlan():
    w = lade_gesamt().get("wlan")
    return w if isinstance(w, dict) else {}


def neue_kamera_ziel(kamera_id="", verwendung=""):
    """Wohin „Neue Kamera“ führt: zum Einbinden per USB/WLAN (Modul „einbinden“) – ohne das Modul zum Formular mit der
    Kamera-Adresse bzw. zum Tauschen der Kamera (kamera_id)."""
    if modul_an("einbinden"):
        q = urllib.parse.urlencode({k: v for k, v in (("kamera", kamera_id), ("verwendung", verwendung)) if v})
        return "/usb" + (f"?{q}" if q else "")
    return f"/kamera_verwalten?kamera={urllib.parse.quote(kamera_id)}" if kamera_id else "/einrichten"
