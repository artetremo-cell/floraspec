# Baustein von FloraSpec: Zugang: Passwörter, Sitzungen, Login-Sperre.
# Kein eigenständiges Modul: floraspec.py lädt alle Bausteine der Reihe nach in einen gemeinsamen
# Namensraum (wie früher die eine große Datei). Reihenfolge und Übersicht: bausteine/README.md

# Ein Profil (Benutzername + Passwort, frei wählbar) schützt die ganze Weboberfläche. Gespeichert wird nur ein
# scrypt-Hash des Passworts. Nach dem Anmelden hält ein zufälliges Sitzungs-Token im Cookie die Anmeldung:
# ohne „Angemeldet bleiben“ bis der Browser geschlossen wird (und höchstens 12 Std. ohne Benutzung),
# mit „Angemeldet bleiben“ höchstens 7 Tage – danach muss man sich in jedem Fall neu anmelden.
# Die Weboberfläche läuft über HTTPS mit einem selbst ausgestellten Zertifikat (daten/tls/).
SITZUNGEN = DATEN / "sitzungen.json"
SITZUNG_COOKIE = "floraspec_sitzung"
SITZUNG_MAX_TAGE = 7
SITZUNG_LEERLAUF_STD = 12
SITZUNG_LEERLAUF_WAECHTER_MIN = 30      # Wächter: kein „angemeldet bleiben“, nach 30 Min. Pause neu anmelden
sitzungs_sperre = threading.Lock()
TLS_ORDNER = DATEN / "tls"
TLS = {"an": False, "fingerabdruck": ""}
EINFACHE_PASSWOERTER = {"0000", "1111", "1234", "12345", "123456", "1234567", "12345678", "123456789", "password",
                        "passwort", "admin", "qwertz", "qwerty", "hallo", "geheim", "floraspec", "planty", "letmein", "abc123",
                        "cannabis", "weed", "test", "ganja", "iloveyou", "sommer", "schatz", "fussball"}
LOGIN_FREI_VERSUCHE = 5                  # danach wachsende Wartezeit (30 s, 60 s, … höchstens 15 Min.)
fehlversuche = {}                        # IP → (Anzahl, gesperrt bis, letzter Fehlversuch) – alles time.time()
FEHLVERSUCHE_VERGESSEN_STD = 24          # so lange ohne neuen Fehlversuch → Zähler wieder bei 0
fehl_sperre = threading.Lock()
pruef_sperre = threading.Lock()          # Passwörter nur nacheinander prüfen (Sperre greift auch bei Parallelversuchen)


def passwort_hash(pw):
    salz = secrets.token_bytes(16)
    try:
        h = hashlib.scrypt(pw.encode(), salt=salz, n=2 ** 14, r=8, p=1, dklen=32)
        return f"scrypt$16384$8$1${salz.hex()}${h.hex()}"
    except (AttributeError, ValueError):          # Python ohne scrypt (selten): PBKDF2
        h = hashlib.pbkdf2_hmac("sha256", pw.encode(), salz, 600_000)
        return f"pbkdf2$600000${salz.hex()}${h.hex()}"


def passwort_pruefen(pw, gespeichert):
    try:
        t = gespeichert.split("$")
        if t[0] == "scrypt":
            neu = hashlib.scrypt(pw.encode(), salt=bytes.fromhex(t[4]), n=int(t[1]), r=int(t[2]), p=int(t[3]),
                                 dklen=len(t[5]) // 2)
            soll = t[5]
        elif t[0] == "pbkdf2":
            neu = hashlib.pbkdf2_hmac("sha256", pw.encode(), bytes.fromhex(t[2]), int(t[1]))
            soll = t[3]
        else:
            return False
        return hmac.compare_digest(neu.hex(), soll)
    except (ValueError, IndexError, AttributeError):
        return False


def token_schluessel(token):
    return hashlib.sha256(token.encode()).hexdigest()   # gespeichert wird nur der Hash des Tokens


def sitzung_gueltig(e, jetzt):
    try:
        start = datetime.fromisoformat(e["start"])
        if jetzt - start > timedelta(days=SITZUNG_MAX_TAGE):
            return False
        if e.get("nur_zugang") and jetzt - start > timedelta(minutes=PFLICHT_MIN):
            return False
        if not e.get("merken") and jetzt - datetime.fromisoformat(e["zuletzt"]) > timedelta(hours=SITZUNG_LEERLAUF_STD):
            return False
        return True
    except (KeyError, TypeError, ValueError):
        return False


def sitzung_neu(k, merken, ip, nur_zugang=False):
    """Neue Anmeldung für Konto k. nur_zugang: taugt nur zum Festlegen der eigenen Zugangsdaten."""
    token = secrets.token_urlsafe(32)
    jetzt = datetime.now().replace(microsecond=0)
    with sitzungs_sperre:
        d = {s: v for s, v in json_lesen(SITZUNGEN, {}).items() if isinstance(v, dict) and sitzung_gueltig(v, jetzt)}
        d[token_schluessel(token)] = {"konto": k["id"], "version": k.get("version"),
                                      "start": jetzt.isoformat(), "zuletzt": jetzt.isoformat(),
                                      "merken": bool(merken) and not nur_zugang, "ip": ip,
                                      "nur_zugang": bool(nur_zugang)}
        json_schreiben(SITZUNGEN, d)
    return token


def sitzung_pruefen(token):
    """(Konto, Sitzung), wenn die Anmeldung gültig ist, sonst None. Endet, sobald das Konto gelöscht ist oder
    neue Zugangsdaten hat. Die letzte Benutzung wird höchstens alle 5 Min. gespeichert."""
    if not token:
        return None
    konten = {k["id"]: k for k in lade_konten()}
    schl = token_schluessel(token)
    jetzt = datetime.now().replace(microsecond=0)
    with sitzungs_sperre:
        d = json_lesen(SITZUNGEN, {})
        e = d.get(schl)
        if not isinstance(e, dict):
            return None
        k = konten.get(e.get("konto"))
        waechter_abgelaufen = k and not darf("angemeldet_bleiben", k) and (
            e.get("merken") or jetzt - datetime.fromisoformat(e["zuletzt"]) > timedelta(minutes=SITZUNG_LEERLAUF_WAECHTER_MIN))
        if not k or not sitzung_gueltig(e, jetzt) or e.get("version") != k.get("version") or waechter_abgelaufen:
            d.pop(schl, None)
            json_schreiben(SITZUNGEN, d)
            return None
        if jetzt - datetime.fromisoformat(e["zuletzt"]) > timedelta(minutes=5):
            e["zuletzt"] = jetzt.isoformat()
            json_schreiben(SITZUNGEN, d)
    return k, e


def sitzungen_beenden(kid=None, ausser=None, version=None):
    """Meldet die Geräte eines Kontos ab (kid=None: aller Konten) – außer der Sitzung ausser (die bekommt
    ggf. die neue Version des Kontos). Gibt die Anzahl der abgemeldeten Geräte zurück."""
    schl = token_schluessel(ausser) if ausser else None
    with sitzungs_sperre:
        d = json_lesen(SITZUNGEN, {})
        bleibt = {}
        for t, e in d.items():
            if not isinstance(e, dict):
                continue
            if t == schl:
                if version:
                    e["version"] = version
                bleibt[t] = e
            elif kid is not None and e.get("konto") != kid:
                bleibt[t] = e
        json_schreiben(SITZUNGEN, bleibt)
        return len(d) - len(bleibt)


def cookie_text(token, merken=False):
    teile = [f"{SITZUNG_COOKIE}={token}", "Path=/", "HttpOnly", "SameSite=Strict"]
    if TLS["an"]:
        teile.append("Secure")
    if merken:
        teile.append(f"Max-Age={SITZUNG_MAX_TAGE * 86400}")
    elif not token:
        teile.append("Max-Age=0")
    return "; ".join(teile)


def sperr_schluessel(ip):
    """Fehlversuche zählen je Gerät – bei IPv6 je /64-Netz: ein Gerät hat dort beliebig viele Adressen und
    könnte die Sperre sonst durch Adresswechsel umgehen."""
    try:
        a = ipaddress.ip_address(ip)
    except ValueError:
        return ip
    if a.version == 6 and not a.ipv4_mapped and not a.is_loopback:
        return str(ipaddress.ip_network(f"{a}/64", strict=False))
    return str(getattr(a, "ipv4_mapped", None) or a)


def login_wartezeit(ip):
    ip = sperr_schluessel(ip)
    with fehl_sperre:
        bis = fehlversuche.get(ip, (0, 0, 0))[1]
    return max(0, int(bis - time.time() + 0.999))


def login_fehlschlag(ip):
    roh_ip, ip = ip, sperr_schluessel(ip)
    jetzt = time.time()
    with fehl_sperre:
        for k in [k for k, v in fehlversuche.items() if jetzt - v[2] > FEHLVERSUCHE_VERGESSEN_STD * 3600]:
            del fehlversuche[k]              # Alte Einträge weg – die Liste wächst nicht endlos
        n = fehlversuche.get(ip, (0, 0, 0))[0] + 1
        bis = jetzt + min(900, 30 * 2 ** (n - LOGIN_FREI_VERSUCHE)) if n >= LOGIN_FREI_VERSUCHE else 0
        fehlversuche[ip] = (n, bis, jetzt)
    melde(f"Anmeldung fehlgeschlagen von {roh_ip} ({n}. Fehlversuch)")   # eingegebene Daten nie ins Protokoll
    if n == 10:
        benachrichtigen_allgemein(T("zugang.angriff.titel"), T("zugang.angriff.text", ip=roh_ip, n=n), "anmeldung")


def login_erfolg(ip, k=None):
    """Richtig angemeldet: Fehlversuche dieses Geräts vergessen – aber nur bei einem Admin-Konto (oder der
    Erstanmeldung). Sonst könnte ein Wächter zwischen je 4 geratenen Admin-Passwörtern kurz sich selbst
    anmelden und so die Sperre endlos umgehen. Fehlversuche verfallen ohnehin nach 24 Std. Ruhe."""
    if k is not None and not ist_chef(k):
        return
    ip = sperr_schluessel(ip)
    with fehl_sperre:
        fehlversuche.pop(ip, None)


def login_bestaetigen(ip, passwort):
    """Heikle Änderungen (WLAN, Kamera löschen und einbinden) nur mit dem aktuellen FloraSpec-Passwort –
    auch wer an einem offen gelassenen, angemeldeten Gerät sitzt, kann sie so nicht machen.
    Falsche Eingaben zählen als Fehlversuch (gleiche Sperre wie bei der Anmeldung)."""
    with pruef_sperre:
        if login_wartezeit(ip):
            raise ValueError(T("zugang.gesperrt", s=login_wartezeit(ip)))
        k = _konto.get()
        if not k or not passwort or not passwort_pruefen(passwort, k["hash"]):
            login_fehlschlag(ip)
            raise ValueError(T("zugang.aktuell_falsch"))
