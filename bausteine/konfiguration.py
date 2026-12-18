# Baustein von FloraSpec: Konfiguration, verschlüsselte Felder, Änderungsprotokoll, JSON sicher schreiben/lesen.
# Kein eigenständiges Modul: floraspec.py lädt alle Bausteine der Reihe nach in einen gemeinsamen
# Namensraum (wie früher die eine große Datei). Reihenfolge und Übersicht: bausteine/README.md

@functools.lru_cache(maxsize=1)
def bilder_ordner():
    """Bilder-Ordner des Benutzers (einmal ermittelt – lade_config() ruft das sehr oft auf)."""
    if os.environ.get("FLORASPEC_BILDER"):         # z. B. für Tests: Tagesfotos nicht in den echten Bilder-Ordner
        return Path(os.environ["FLORASPEC_BILDER"])
    if os.name == "nt":                 # echter Ordner „Bilder“ – auch wenn er in OneDrive umgeleitet ist
        try:
            import ctypes
            import uuid
            guid = (ctypes.c_byte * 16).from_buffer_copy(uuid.UUID("{33E28130-4E1E-4676-835A-98395C3BC3BB}").bytes_le)
            puffer = ctypes.c_wchar_p()                                          # FOLDERID_Pictures
            if ctypes.windll.shell32.SHGetKnownFolderPath(ctypes.byref(guid), 0, None, ctypes.byref(puffer)) == 0:
                pfad = Path(puffer.value)
                ctypes.windll.ole32.CoTaskMemFree(puffer)
                return pfad
        except Exception:
            pass
        return Path.home() / "Pictures"
    try:
        p = subprocess.run(["xdg-user-dir", "PICTURES"], capture_output=True, text=True,
                           timeout=5).stdout.strip()
        if p and p != str(Path.home()):
            return Path(p)
    except (OSError, subprocess.SubprocessError):
        pass
    return Path.home() / "Pictures"


# Geheimnisse, die FloraSpec selbst wieder braucht (Kamera-Passwort, Telegram-Token), stehen verschlüsselt in
# config.json – der Schlüssel liegt getrennt in daten/geheim.key. So steht nichts davon im Klartext in
# Dateien, die man mal kopiert, herumschickt oder sichert. Das Login-Passwort und der Benutzername sind
# gar nicht gespeichert, nur ihre Hashes (siehe Zugang).
GEHEIM_SCHLUESSEL = DATEN / "geheim.key"
GEHEIM_PRAEFIX = "enc1:"
GEHEIME_FELDER = ("kamera_passwort", "kamera_zertifikat")    # nie in Grow-Schnappschüsse/ZIPs
_geheim_sperre = threading.Lock()


def geheim_schluessel():
    with _geheim_sperre:
        if not GEHEIM_SCHLUESSEL.exists():
            DATEN.mkdir(exist_ok=True)
            tmp = GEHEIM_SCHLUESSEL.with_name(".geheim.key.tmp")
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "wb") as f:
                f.write(secrets.token_bytes(32))
                f.flush()
                os.fsync(f.fileno())
            ersetzen(tmp, GEHEIM_SCHLUESSEL)
        return GEHEIM_SCHLUESSEL.read_bytes()


def _schluesselstrom(k, nonce, n):
    strom = b""
    zaehler = 0
    while len(strom) < n:
        strom += hmac.new(k, nonce + zaehler.to_bytes(4, "big"), hashlib.sha256).digest()
        zaehler += 1
    return strom[:n]


def verschluesseln(text):
    """HMAC-SHA256 im Zählermodus + HMAC-Prüfsumme (nur Standardbibliothek, kein Zusatzpaket nötig)."""
    if not text:
        return ""
    import base64
    s = geheim_schluessel()
    k_enc = hmac.new(s, b"planty-enc", hashlib.sha256).digest()
    k_mac = hmac.new(s, b"planty-mac", hashlib.sha256).digest()
    nonce = secrets.token_bytes(16)
    daten = text.encode()
    chiffre = bytes(a ^ b for a, b in zip(daten, _schluesselstrom(k_enc, nonce, len(daten))))
    pruef = hmac.new(k_mac, nonce + chiffre, hashlib.sha256).digest()[:16]
    return GEHEIM_PRAEFIX + base64.urlsafe_b64encode(nonce + chiffre + pruef).decode()


def entschluesseln(wert):
    if not isinstance(wert, str) or not wert.startswith(GEHEIM_PRAEFIX):
        return wert or ""                         # noch unverschlüsselt (alte config.json) – beim Speichern verschlüsselt
    import base64
    try:
        roh = base64.urlsafe_b64decode(wert[len(GEHEIM_PRAEFIX):])
        nonce, chiffre, pruef = roh[:16], roh[16:-16], roh[-16:]
        s = geheim_schluessel()
        k_enc = hmac.new(s, b"planty-enc", hashlib.sha256).digest()
        k_mac = hmac.new(s, b"planty-mac", hashlib.sha256).digest()
        if not hmac.compare_digest(hmac.new(k_mac, nonce + chiffre, hashlib.sha256).digest()[:16], pruef):
            raise ValueError
        return bytes(a ^ b for a, b in zip(chiffre, _schluesselstrom(k_enc, nonce, len(chiffre)))).decode()
    except (ValueError, TypeError):
        melde("WARNUNG: Ein gespeichertes Geheimnis lässt sich nicht entschlüsseln (daten/geheim.key fehlt oder "
              "gehört nicht zu dieser config.json) – bitte Kamera-Passwort bzw. Telegram-Token neu eintragen")
        return ""


def text_lesen(pfad):
    """Datei als Text lesen. Windows: Wird die Datei gerade ersetzt (ersetzen()), ist die alte kurz „zum Löschen
    vorgemerkt“ und open() meldet PermissionError – dann kurz warten und noch einmal lesen."""
    for versuch in range(40):
        try:
            return pfad.read_text(encoding="utf-8")
        except PermissionError:
            if os.name != "nt" or versuch == 39:
                raise
            time.sleep(0.05 * (1 + versuch // 10))


def lade_gesamt():
    if not CONFIG.exists():
        return {"kameras": []}
    roh = json.loads(text_lesen(CONFIG))
    for e in roh.get("kameras", []):
        for pflanze in e.get("pflanzen", []):   # bis 1.6: ohne Art galt die Pflanze als Cannabis – so bleibt es für alte Einträge
            if isinstance(pflanze, dict) and "art" not in pflanze:
                pflanze["art"] = "Cannabis"
        if "kamera_passwort" in e:
            e["kamera_passwort"] = entschluesseln(e["kamera_passwort"])
    if isinstance(roh.get("telegram"), dict) and "token" in roh["telegram"]:
        roh["telegram"]["token"] = entschluesseln(roh["telegram"]["token"])
    if isinstance(roh.get("wlan"), dict) and "passwort" in roh["wlan"]:
        roh["wlan"]["passwort"] = entschluesseln(roh["wlan"]["passwort"])
    if isinstance(roh.get("verbund"), dict) and roh["verbund"].get("schluessel"):
        roh["verbund"]["schluessel"] = entschluesseln(roh["verbund"]["schluessel"])
    for d in (roh.get("displays") or []) + (roh.get("steckdosen") or []):
        if isinstance(d, dict) and d.get("schluessel"):
            d["schluessel"] = entschluesseln(d["schluessel"])
    return workspaces_einblenden(roh)       # Ort, Licht, Durchgang, Pflanzen stehen beim Workspace (workspaces.py)


def speichere_gesamt(roh):
    alt = lade_gesamt()
    try:
        aenderungen_merken(alt, roh)
    except Exception as e:                  # das Protokoll darf das Speichern nie verhindern
        melde(f"Änderungsprotokoll: {e}")
    roh = workspaces_zuruecklegen(copy.deepcopy(roh), alt)
    roh.setdefault("belichtung_regeln_eingefuehrt", 1)    # siehe belichtung_regeln_umstellen()
    for e in roh.get("kameras", []):
        if e.get("kamera_passwort"):
            e["kamera_passwort"] = verschluesseln(e["kamera_passwort"])
    if isinstance(roh.get("telegram"), dict) and roh["telegram"].get("token"):
        roh["telegram"]["token"] = verschluesseln(roh["telegram"]["token"])
    if isinstance(roh.get("wlan"), dict) and roh["wlan"].get("passwort"):
        roh["wlan"]["passwort"] = verschluesseln(roh["wlan"]["passwort"])
    if isinstance(roh.get("verbund"), dict) and roh["verbund"].get("schluessel"):
        roh["verbund"]["schluessel"] = verschluesseln(roh["verbund"]["schluessel"])
    for d in (roh.get("displays") or []) + (roh.get("steckdosen") or []):
        if isinstance(d, dict) and d.get("schluessel"):
            d["schluessel"] = verschluesseln(d["schluessel"])
    json_schreiben(CONFIG, roh, geheim=True)
    workspaces_nach_speichern(alt, roh)


# Jede Änderung an config.json: wer (Konto), wann, von wo, was (alt → neu). Geheimes erscheint nur als „geändert“.
AENDERUNGEN = DATEN / "aenderungen.jsonl"
AENDERUNGEN_MAX_BYTES = 3_000_000            # danach → aenderungen.1.jsonl (die vorletzte Datei wird ersetzt)
aenderungs_sperre = threading.Lock()
AENDERUNG_GEHEIM = {"passwort", "kamera_passwort", "schluessel", "token", "hash", "benutzer_hash", "code", "link", "chat",
                    "chat_id", "chat_name", "einladung", "ntfy"}
AENDERUNG_KONTO_VERSCHLUESSELT = {"name", "bezeichnung"}
AENDERUNG_INTERN = {"version", "geaendert", "erstellt", "eingeloest", "zugang_zurueckgesetzt"}


def _flach(wert, pfad, aus):
    if isinstance(wert, dict):
        for k, v in wert.items():
            _flach(v, f"{pfad}.{k}" if pfad else str(k), aus)
    elif isinstance(wert, list) and wert and all(isinstance(x, dict) for x in wert):
        for i, x in enumerate(wert, 1):
            if "id" in x:
                _flach({k: v for k, v in x.items() if k != "id"}, f"{pfad}[{x['id']}]", aus)
            else:
                _flach(x, f"{pfad}[{i}]", aus)
    else:
        aus[pfad] = wert


AENDERUNG_NEU, AENDERUNG_WEG = "\x00neu", "\x00weg"      # Marker, beim Anzeigen übersetzt


def aenderungen_vergleich(alt, neu):
    """[(Pfad, alt, neu)] – Geheimes als „••• geändert“, interne Zeitstempel weggelassen."""
    a, n = {}, {}
    _flach(alt or {}, "", a)
    _flach(neu or {}, "", n)
    erg = []
    # neue oder gelöschte Kamera/Konto als eine Zeile statt Dutzender Einzelwerte
    gruppe = lambda pfad: (m.group(0) if (m := re.match(r"((?:kameras|konten|workspaces|geraete)\[[^\]]+\])", pfad)) else None)
    ga, gn = {gruppe(x) for x in a} - {None}, {gruppe(x) for x in n} - {None}
    for g in sorted(gn - ga):
        erg.append((g, "", AENDERUNG_NEU))
    for g in sorted(ga - gn):
        erg.append((g, AENDERUNG_WEG, ""))
    for pfad in sorted(set(a) | set(n)):
        va, vn = a.get(pfad), n.get(pfad)
        if va == vn or gruppe(pfad) in (gn ^ ga) or {repr(va), repr(vn)} <= {"None", "[]", "{}"}:
            continue
        letzter = re.split(r"[.\[]", pfad)[-1].rstrip("]")
        if letzter in AENDERUNG_INTERN:
            continue
        if letzter in AENDERUNG_GEHEIM or (pfad.startswith("konten") and letzter in AENDERUNG_KONTO_VERSCHLUESSELT):
            erg.append((pfad, "•••" if va not in (None, "") else "", "•••" if vn not in (None, "") else ""))
            continue
        text = lambda v: "" if v is None else (v if isinstance(v, str) else json.dumps(v, ensure_ascii=False))[:160]
        erg.append((pfad, text(va), text(vn)))
    return erg


def aenderungen_merken(alt, neu):
    liste = aenderungen_vergleich(alt, neu)
    if not liste:
        return
    k = _konto.get()
    eintrag = {"zeit": datetime.now().replace(microsecond=0).isoformat(), "konto": (k or {}).get("id"),
               "wer": verschluesseln(konto_name(k)) if k else "", "ip": _client_ip.get(),
               "aenderungen": liste[:200]}
    with aenderungs_sperre:
        DATEN.mkdir(parents=True, exist_ok=True)
        try:
            if AENDERUNGEN.stat().st_size > AENDERUNGEN_MAX_BYTES:
                ersetzen(AENDERUNGEN, AENDERUNGEN.with_name("aenderungen.1.jsonl"))
        except FileNotFoundError:
            pass
        with AENDERUNGEN.open("a", encoding="utf-8") as f:
            f.write(json.dumps(eintrag, ensure_ascii=False) + "\n")
            f.flush()
            os.fsync(f.fileno())


def aenderungen_lesen():
    """Alle Einträge, neueste zuerst."""
    erg = []
    for datei in (AENDERUNGEN.with_name("aenderungen.1.jsonl"), AENDERUNGEN):
        try:
            with datei.open(encoding="utf-8") as f:
                for zeile in f:
                    try:
                        e = json.loads(zeile)
                    except ValueError:
                        continue                # z. B. halbe Zeile nach Stromausfall
                    if isinstance(e, dict) and isinstance(e.get("aenderungen"), list):
                        erg.append(e)
        except FileNotFoundError:
            pass
    return erg[::-1]


def verschieben(quelle, ziel):
    """shutil.move – unter Windows mit Wiederholung, falls gerade ein Foto darin geöffnet ist."""
    for versuch in range(40):
        try:
            return shutil.move(str(quelle), str(ziel))
        except PermissionError:
            if os.name != "nt" or versuch == 39:
                raise
            time.sleep(0.05 * (1 + versuch // 10))


def ersetzen(tmp, ziel):
    """tmp → ziel (atomar). Windows lässt eine Datei nicht ersetzen, solange sie gerade jemand liest (Webseite,
    Virenscanner) – dann kurz warten und noch einmal versuchen."""
    for versuch in range(40):
        try:
            os.replace(tmp, ziel)
            return
        except PermissionError:
            if os.name != "nt" or versuch == 39:
                raise
            time.sleep(0.05 * (1 + versuch // 10))


def json_schreiben(pfad, daten, einrueckung=2, geheim=False):
    """Schreibt JSON sicher: erst in eine Hilfsdatei, dann umbenennen. Fällt mitten im Schreiben
    der Strom aus (z. B. beim Raspberry Pi), bleibt die alte Datei vollständig erhalten."""
    tmp = pfad.with_name(f".{pfad.name}.{threading.get_ident()}.tmp")
    if geheim:
        # Passwort-Hash, Kamera-Passwörter, Telegram-Token: nur für dich lesbar – und zwar von Anfang an. Erst
        # anlegen und danach chmod hieße: kurz mit der umask (oft für alle lesbar), und wer die Datei in diesem
        # Moment öffnet, liest über sein offenes Handle auch alles, was danach hineingeschrieben wird.
        tmp.unlink(missing_ok=True)         # übrig gebliebene Hilfsdatei nicht mit ihren alten Rechten weiterverwenden
        datei = os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0), 0o600),
                          "w", encoding="utf-8")
    else:
        datei = tmp.open("w", encoding="utf-8")
    try:
        with datei as f:
            f.write(json.dumps(daten, indent=einrueckung, ensure_ascii=False) + "\n")
            f.flush()
            os.fsync(f.fileno())
    except BaseException:
        tmp.unlink(missing_ok=True)         # Platte voll, unschreibbares Zeichen: keine halbe Datei liegen lassen
        raise
    ersetzen(tmp, pfad)


def json_lesen(pfad, standard):
    """Liest eine Zustandsdatei; fehlt sie → standard. Ist sie kaputt (z. B. leer nach einem
    Stromausfall), wird sie als „<name>.kaputt“ beiseitegelegt und standard genommen – sonst
    blieben Fotos und Weboberfläche stehen, bis jemand die Datei von Hand löscht."""
    try:
        daten = json.loads(text_lesen(pfad))
        if isinstance(standard, dict) and not isinstance(daten, dict):
            raise ValueError("kein JSON-Objekt")
        return daten
    except FileNotFoundError:
        return standard
    except ValueError as e:                     # auch UnicodeDecodeError
        kaputt = freier_name(pfad.with_name(pfad.name + ".kaputt"))
        try:
            pfad.replace(kaputt)
        except OSError:
            pass
        melde(f"WARNUNG: {pfad.name} war beschädigt ({e}) – beiseitegelegt als {kaputt.name}, "
              f"FloraSpec macht ohne weiter")
        return standard


def web_config():
    roh = lade_gesamt()
    cfg = {k: roh.get(k, v) for k, v in STANDARD_GLOBAL.items()}
    cfg["sprache"] = cfg["sprache"] or standard_sprache()
    return cfg


class KameraEntfernt(BaseException):
    """Die Kamera wurde gelöscht – ihre Fäden (Aufnahme, Brand, Speicher) beenden sich. BaseException, damit kein
    allgemeines „except Exception“ sie abfängt und weiterläuft."""


def lade_config():
    """Einstellungen der aktuellen Kamera (plus die allgemeinen)."""
    kam = P()
    if kam.entfernt:
        raise KameraEntfernt(kam.id)
    roh = lade_gesamt()
    cfg = copy.deepcopy(STANDARD)
    cfg.update(web_config())
    cfg.update(copy.deepcopy(next((e for e in roh["kameras"] if e["id"] == kam.id), {})))
    cfg = KameraConfig(cfg)
    # Stand beim Laden: speichere_config schreibt nur, was sich seitdem geändert hat (siehe dort)
    cfg.basis = {k: copy.deepcopy(v) for k, v in cfg.items() if k not in STANDARD_GLOBAL and k != "id"}
    if not cfg["archiv_ordner"]:
        cfg["archiv_ordner"] = str(standard_archiv(cfg["name"]))
    return cfg


def standard_archiv(name):
    # Übergang: wer schon Tagesfotos unter „Planty healthcare“ hat, behält diesen Ordner
    return alt_oder_neu(bilder_ordner() / "FloraSpec", bilder_ordner() / "Planty healthcare") / ordnername(name)  # ALT_PLANTY


class KameraConfig(dict):
    """Ergebnis von lade_config: ein normales dict, das sich zusätzlich den Stand beim Laden merkt (basis)."""
    basis = None


def speichere_config(cfg):
    """Schreibt die Kamera-Einstellungen zurück. Hat cfg einen Ladestand (aus lade_config), werden nur die Werte
    übernommen, die sich seitdem geändert haben (oder in der Datei noch fehlen) – so überschreibt ein Faden, der
    die Einstellungen länger offen hat, keine Änderung, die ein anderer inzwischen gespeichert hat."""
    kam = P()
    werte = {k: v for k, v in cfg.items() if k not in STANDARD_GLOBAL and k != "id"}
    basis = getattr(cfg, "basis", None)
    with config_sperre:
        roh = lade_gesamt()
        alt = next((e for e in roh["kameras"] if e["id"] == kam.id), None)
        if basis is None or alt is None:
            eintrag = {"id": kam.id, **werte}
        else:
            eintrag = dict(alt)
            for k, v in werte.items():
                if k not in alt or k not in basis or basis[k] != v:
                    eintrag[k] = v
            for k in basis:
                if k not in werte:
                    eintrag.pop(k, None)
        roh["kameras"] = [eintrag if e["id"] == kam.id else e for e in roh["kameras"]]
        speichere_gesamt(roh)
    if basis is not None:
        cfg.basis = {k: copy.deepcopy(v) for k, v in werte.items()}


def lade_status():
    st = json_lesen(P().status, {})
    st.setdefault("archiv", {})
    return st


def speichere_status(st):
    json_schreiben(P().status, st)
