# Baustein von FloraSpec: Verbindung zu den Geräten (HTTPS, Zertifikat, /status) – Fotos und Auswertung macht das Modul „kamera“.
# Kein eigenständiges Modul: floraspec.py lädt alle Bausteine der Reihe nach in einen gemeinsamen
# Namensraum (wie früher die eine große Datei). Reihenfolge und Übersicht: bausteine/README.md
#
# Ohne das Modul „kamera“ ist jeder Platz ein Grow ohne Kamera: Die Verbindung bleibt, weil
# am selben Gerät auch Sensoren hängen können. Alte Fotos und Messwerte bleiben sichtbar (messungen.py liest sie).

class KameraFehler(Exception):
    """Kamera antwortet, aber FloraSpec darf/soll nicht weitermachen (Passwort falsch, fremdes Zertifikat)."""


def fingerabdruck_kurz(fp):
    return ":".join(fp[i:i + 2] for i in range(0, 16, 2)) + "…"


class KameraHttpFehler(Exception):
    """Kamera antwortet mit einem Fehler (z. B. eine Einstellung, die dieser Sensor nicht kennt)."""


def kamera_info():
    return json_lesen(P().ordner / "kamera_info.json", {})


def hat_kamera(c):
    """Hängt an diesem Platz eine Kamera, die FloraSpec gerade benutzen kann?"""
    return bool(c.get("kamera_url")) and modul_an("kamera")


def firmware_nr(text):
    m = re.fullmatch(r"(?:floraspec|planty)-(\d+)", str(text or ""))  # ALT_PLANTY: Firmware vor der Umbenennung
    return int(m.group(1)) if m else 0


def kamera_starten(pid, starten=True):
    kam = KAMERAS[pid] = Kamera(pid)
    if starten:
        kam.starten()
    return kam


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
            with url_ohne_umleitung(anfrage, timeout) as r:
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


def firmware_mitgeliefert():
    return str(firmware_info().get("version") or "")


def firmware_veraltet(fw):
    """True, wenn die mitgelieferte Firmware neuer ist als fw (nur FloraSpec-Firmware, sonst False)."""
    return bool(firmware_nr(fw)) and firmware_nr(firmware_mitgeliefert()) > firmware_nr(fw)


def kameras_firmware():
    """[(ID, Name, Firmware)] aller Kameras – aus dem zuletzt gemerkten /status."""
    erg = []
    for e in lade_gesamt().get("kameras", []):
        info = json_lesen(KAMERA_ORDNER / e["id"] / "kamera_info.json", {})
        erg.append((e["id"], e.get("name") or e["id"], str(info.get("firmware") or "")))
    return erg
