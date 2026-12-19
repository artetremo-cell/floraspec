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
