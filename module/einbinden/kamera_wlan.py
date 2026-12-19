# Kern-Modul „einbinden“ von FloraSpec: Kamera im WLAN einbinden (ab Firmware floraspec-10).
# Läuft im gemeinsamen Namensraum (modul.json → "bausteine"); Regeln: bausteine/README.md, Abschnitt „Kern-Module“.

# Eine FloraSpecCam ohne Konfiguration (neu oder nach 7 s BOOT-Taster) holt sich das WLAN per WPS oder Bluetooth,
# erzeugt selbst Schlüssel + Zertifikat und meldet sich per mDNS als _floraspec-einr._tcp. FloraSpec findet sie hier,
# merkt sich beim Auswählen den Fingerabdruck ihres Zertifikats (Vertrauen beim ersten Kontakt) und schickt
# Name, Passwort-Hash und LED-Wunsch. Übernommen wird das erst, wenn jemand an der Kamera kurz BOOT drückt –
# so kann niemand im WLAN unbemerkt eine fremde Kamera unterschieben oder eine neue Kamera „wegschnappen“.
EINR_DIENST = "_floraspec-einr._tcp.local"
EINR_DIENST_ALT = "_planty-einr._tcp.local"   # ALT_PLANTY: Firmware bis planty-11
EINR_TASTER_S = 175                    # Kamera wartet 180 s auf den Tastendruck
KWLAN = {"gefunden": [], "zeit": 0}    # letzte mDNS-Suche
KWLAN_TEST_URL = os.environ.get("FLORASPEC_TEST_KWLAN_URL", "")   # nur für Tests: Kamera-Adresse nach dem Einbinden
kwlan_sperre = threading.Lock()


def _dns_name(daten, i):
    """DNS-Namen ab i lesen (mit Komprimierung). Gibt (name, Position danach) zurück."""
    teile, sprung, ende, schritte = [], False, i, 0
    while True:
        if i >= len(daten) or schritte > 64:
            raise ValueError("kaputter Name")
        schritte += 1
        n = daten[i]
        if n == 0:
            i += 1
            break
        if n & 0xC0 == 0xC0:
            if not sprung:
                ende = i + 2
            i, sprung = ((n & 0x3F) << 8) | daten[i + 1], True
            continue
        teile.append(daten[i + 1:i + 1 + n].decode("utf-8", "replace"))
        i += 1 + n
    return ".".join(teile), (ende if sprung else i)


def mdns_suchen(dienst=EINR_DIENST, dauer=2.5):
    """Einmalige mDNS-Anfrage (RFC 6762, „legacy unicast“ – Antwort kommt direkt an unseren Port).
    Ergebnis: Liste von {"instanz", "host", "ip", "port", "txt"}."""
    frage = struct.pack(">HHHHHH", 0, 0, 1, 0, 0, 0)
    frage += b"".join(bytes([len(t)]) + t.encode() for t in dienst.split(".")) + b"\0" + struct.pack(">HH", 12, 1)
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    ptr, srv, txt, a = set(), {}, {}, {}
    try:
        s.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 255)
        s.bind(("", 0))
        s.settimeout(0.3)
        ende, gesendet = time.time() + dauer, 0
        while time.time() < ende:
            if gesendet < 3 and time.time() > ende - dauer + gesendet * 0.8:
                s.sendto(frage, ("224.0.0.251", 5353))
                gesendet += 1
            try:
                daten, absender = s.recvfrom(4096)
            except socket.timeout:
                continue
            try:
                _, _, qd, an, ns, ar = struct.unpack(">HHHHHH", daten[:12])
                i = 12
                for _ in range(qd):
                    _, i = _dns_name(daten, i)
                    i += 4
                for _ in range(an + ns + ar):
                    name, i = _dns_name(daten, i)
                    typ, _, _, laenge = struct.unpack(">HHIH", daten[i:i + 10])
                    i += 10
                    roh = daten[i:i + laenge]
                    if typ == 12 and name.lower() == dienst.lower():
                        ptr.add(_dns_name(daten, i)[0])
                    elif typ == 33:
                        _, _, port = struct.unpack(">HHH", roh[:6])
                        srv[name] = (_dns_name(daten, i + 6)[0], port)
                    elif typ == 16:
                        werte, j = {}, 0
                        while j < len(roh):
                            n = roh[j]
                            k, _, v = roh[j + 1:j + 1 + n].decode("utf-8", "replace").partition("=")
                            werte[k] = v
                            j += 1 + n
                        txt[name] = werte
                    elif typ == 1 and laenge == 4:
                        a[name.lower()] = socket.inet_ntoa(roh)
                    i += laenge
                for inst in list(ptr):
                    if inst in srv and srv[inst][0].lower() not in a:
                        a.setdefault(srv[inst][0].lower(), absender[0])
            except (ValueError, struct.error, IndexError):
                continue
    except OSError:
        pass
    finally:
        s.close()
    ergebnis = []
    for inst in sorted(ptr):
        host, port = srv.get(inst, ("", 443))
        ip = a.get(host.lower(), "")
        if ip:
            ergebnis.append({"instanz": inst.split(".")[0], "host": host, "ip": ip, "port": port, "txt": txt.get(inst, {})})
    return ergebnis


def _einr_verbindung(adresse, timeout=8):
    host, _, port = adresse.rpartition(":")
    if not (host and port.isdigit() and ":" not in host):      # „IP:Port“ (Tests), sonst Port 443
        host, port = adresse, "443"
    v = http.client.HTTPSConnection(host, int(port), timeout=timeout, context=kamera_tls())
    v.connect()
    return v, hashlib.sha256(v.sock.getpeercert(binary_form=True)).hexdigest()


def einr_anfrage(ip, fp, methode="GET", daten=None, timeout=8):
    """Anfrage an eine Kamera im Einrichtungsmodus. fp=None: Fingerabdruck erst lernen (Rückgabe enthält ihn)."""
    v, ist = _einr_verbindung(ip, timeout)
    try:
        if fp and not hmac.compare_digest(ist, fp):
            raise KameraFehler(T("kwlan.fremd"))
        v.request(methode, "/einrichtung", body=daten,
                  headers={"Content-Type": "application/octet-stream"} if daten is not None else {})
        a = v.getresponse()
        roh = a.read()
        try:
            inhalt = json.loads(roh)
        except ValueError:
            inhalt = {}
        return a.status, inhalt, ist
    finally:
        v.close()


def kwlan_suchen():
    """Kameras im Einrichtungsmodus suchen (höchstens alle 4 s wirklich, sonst zwischengespeichert)."""
    with kwlan_sperre:
        if time.time() - KWLAN["zeit"] < 4:
            return list(KWLAN["gefunden"])
    gefunden = mdns_suchen() + mdns_suchen(EINR_DIENST_ALT, 1.5)
    with kwlan_sperre:
        KWLAN.update(gefunden=gefunden, zeit=time.time())
    return gefunden


def kwlan_html():
    e = html.escape
    gefunden = kwlan_suchen()
    if not gefunden:
        return f'<p class="klein">{T("kwlan.keine")}</p>'
    zeilen = ""
    for g in gefunden:
        zeilen += (f'<tr><td><b>{e(g["instanz"])}</b><br><span class="klein">{e(g["ip"])}</span></td>'
                   f'<td><code>{e(g["txt"].get("mac", "?"))}</code></td><td>{e(g["txt"].get("fw", "?"))}</td>'
                   f'<td><form method="post" action="/usb/wlan_waehlen" style="margin:0">'
                   f'<input type="hidden" name="ip" value="{e(g["ip"])}"><button>📶 {T("kwlan.waehlen")}</button></form></td></tr>')
    return (f'<table><tr><th>{T("kwlan.kamera")}</th><th>MAC</th><th>Firmware</th><th></th></tr>{zeilen}</table>')


def kwlan_karte():
    return (f'<div class="karte"><h3 style="margin-top:0">📶 {T("kwlan.titel")}{hilfe_knopf("flashen")}</h3>'
            f'<p class="klein">{T("kwlan.intro")}</p><div id="kwlan-liste"><p class="klein">⏳ {T("kwlan.sucht")}</p></div>'
            f'<form method="post" action="/usb/wlan_waehlen" style="display:flex;gap:8px;align-items:end;flex-wrap:wrap">'
            f'<div><label>{T("kwlan.adresse")}</label><input type="text" name="ip" maxlength="64" '
            f'placeholder="192.168.178.50" style="max-width:220px"></div><button class="zweit">{T("kwlan.waehlen")}</button></form>'
            + SKRIPT + '(function(){function f(){fetch("/usb/wlan_geraete").then(function(r){return r.text()}).then(function(t){'
            'var l=document.getElementById("kwlan-liste");if(l.innerHTML!==t)l.innerHTML=t})}f();setInterval(f,6000)})()</script></div>')


def kwlan_waehlen(ip):
    """Kamera auswählen: Fingerabdruck lernen, MAC/Firmware lesen. Ergebnis landet in FLASH["wlan_gewaehlt"]."""
    ip = ip.strip()
    if not re.fullmatch(r"[A-Za-z0-9.:\-]{1,64}", ip):
        raise ValueError(T("kwlan.adresse_ungueltig"))
    try:
        status, info, fp = einr_anfrage(ip, None, timeout=10)
    except (OSError, ssl.SSLError, http.client.HTTPException) as e:
        raise ValueError(T("kwlan.nicht_erreichbar", ip=ip, fehler=str(e)))
    if status != 200 or info.get("modus") != "einrichtung":
        raise ValueError(T("kwlan.kein_einrichtungsmodus", ip=ip))
    with flash_sperre:
        if FLASH["laeuft"]:
            raise ValueError(T("usb.laeuft_schon"))
        # altes Ergebnis/Fehler verwerfen – sonst zeigt /usb das statt des Formulars
        FLASH.update(ergebnis=None, fehler="", log=[], schritt="", prozent=0)
        FLASH["wlan_gewaehlt"] = {"ip": ip, "fp": fp, "mac": info.get("mac", "?"), "firmware": info.get("firmware", "?"),
                                  "rssi": info.get("rssi"), "zeit": time.time()}
    melde(f"Kamera im Einrichtungsmodus ausgewählt: {ip} (MAC {info.get('mac')}, Fingerabdruck {fingerabdruck_kurz(fp)})")


def kwlan_formular_html(kamera_id=None):
    e = html.escape
    with flash_sperre:
        g = copy.deepcopy(FLASH.get("wlan_gewaehlt"))
        verwendung = FLASH["verwendung"]
    if not g or time.time() - g["zeit"] > 600:
        return ""
    rssi = f' · WLAN {g["rssi"]} dBm' if isinstance(g.get("rssi"), int) else ""
    kopfzeile = (f'<p>✅ <code>{e(g["ip"])}</code> · MAC <code>{e(g["mac"])}</code> · {e(g["firmware"])}{rssi}<br>'
                 f'<span class="klein">{T("kwlan.fingerabdruck")}: <code>{e(fingerabdruck_kurz(g["fp"]))}</code></span></p>')
    return einbinden_formular("/usb/wlan_einbinden", T("kwlan.gewaehlt_titel"), kopfzeile, "", kamera_id, verwendung, usb=False)


def kwlan_einbinden(form, ip_nutzer):
    """Eingaben prüfen und das Einbinden im WLAN im Hintergrund starten."""
    wert = lambda k: form.get(k, [""])[0]
    with flash_sperre:
        if FLASH["laeuft"]:
            raise ValueError(T("usb.laeuft_schon"))
        g = copy.deepcopy(FLASH.get("wlan_gewaehlt"))
    if not g or time.time() - g["zeit"] > 600:
        raise ValueError(T("kwlan.erst_waehlen"))
    login_bestaetigen(ip_nutzer, wert("login_passwort"))
    ziel, name, platz, modus = einbinden_eingaben(form)
    with flash_sperre:
        FLASH.update(laeuft=True, art="wlan", schritt=T("usb.schritt_start"), prozent=0, log=[], ergebnis=None, fehler="")
    threading.Thread(target=kwlan_job, args=(g, ziel, name, platz, "leds_aus" in form, modus),
                     daemon=True, name="kamera-wlan").start()


def kwlan_job(g, ziel, name, platz, leds_aus, modus):
    def schritt(text, prozent=None, protokoll=True):
        with flash_sperre:
            FLASH["schritt"] = text
            if prozent is not None:
                FLASH["prozent"] = prozent
            if protokoll:
                FLASH["log"] = (FLASH["log"] + [time.strftime("%H:%M:%S ") + text])[-60:]

    def protokoll(text):
        with flash_sperre:
            FLASH["log"] = (FLASH["log"] + [time.strftime("%H:%M:%S ") + text])[-60:]
    try:
        protokoll(T("kwlan.log_kamera", ip=g["ip"], mac=g["mac"], fp=fingerabdruck_kurz(g["fp"])))
        schritt(T("usb.schritt_geheimnisse"), 5)
        passwort = secrets.token_urlsafe(32)
        eintraege = [(1, name.encode()), (6, hashlib.sha256(passwort.encode()).digest()), (7, bytes([1 if leds_aus else 0]))]
        daten = b"".join(struct.pack("<BH", t, len(d)) + d for t, d in eintraege)
        schritt(T("kwlan.schritt_senden"), 10)
        status, antwort, _ = einr_anfrage(g["ip"], g["fp"], "POST", daten)
        if status == 409:
            raise RuntimeError(T("kwlan.besetzt"))
        if status != 202:
            raise RuntimeError(T("kwlan.abgelehnt", status=status, text=antwort.get("fehler", "")))
        protokoll(T("kwlan.log_wartet"))
        ende, bestaetigt, fehler_seit = time.time() + EINR_TASTER_S, False, None
        while time.time() < ende:
            rest = int(ende - time.time())
            schritt(T("kwlan.schritt_taster", s=rest), 15 + int(60 * (1 - rest / EINR_TASTER_S)), protokoll=False)
            try:
                status, info, _ = einr_anfrage(g["ip"], g["fp"], timeout=5)
                fehler_seit = None
                if info.get("bestaetigt"):
                    bestaetigt = True
                    break
                if not info.get("anfrage"):
                    raise RuntimeError(T("kwlan.anfrage_weg"))
            except KameraFehler:
                raise
            except (OSError, ssl.SSLError, http.client.HTTPException):
                # Kamera startet vielleicht schon neu (Bestätigung knapp verpasst) – kurz weiter versuchen
                fehler_seit = fehler_seit or time.time()
                if time.time() - fehler_seit > 20:
                    break
            time.sleep(1.5)
        url = KWLAN_TEST_URL or f"https://{name}.local"
        if not bestaetigt:
            # Vielleicht doch bestätigt und schon neu gestartet: läuft sie mit dem neuen Passwort?
            try:
                kamera_status_direkt(url, passwort, g["fp"], timeout=6)
                bestaetigt = True
            except Exception:
                pass
        if not bestaetigt:
            raise RuntimeError(T("kwlan.zeit_um"))
        protokoll(T("kwlan.log_bestaetigt"))
        schritt(T("kwlan.schritt_neustart"), 80)
        time.sleep(6)
        kamera_eintragen_und_warten(schritt, ziel, name, platz, modus, passwort, g["fp"], url,
                                    f"Kamera im WLAN eingebunden: {name} (MAC {g['mac']}, Firmware {g['firmware']}, "
                                    f"Fingerabdruck {fingerabdruck_kurz(g['fp'])})")
        passwort = None
    except Exception as e:
        protokoll("❌ " + str(e))
        melde(f"Kamera im WLAN einbinden fehlgeschlagen: {e}")
        with flash_sperre:
            FLASH.update(fehler=str(e), schritt=T("usb.fehlgeschlagen"))
    finally:
        with flash_sperre:
            FLASH["laeuft"] = False
            FLASH["wlan_gewaehlt"] = None


route("GET", "/usb/wlan_geraete", lambda a: kwlan_html(), "kameras")
route("POST", "/usb/wlan_waehlen", _usb_post(lambda a: kwlan_waehlen(a.wert("ip"))), "kameras")
route("POST", "/usb/wlan_einbinden", _usb_post(lambda a: kwlan_einbinden(a.formular_alle, a.ip)), "kameras")
