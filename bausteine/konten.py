# Baustein von FloraSpec: Konten (Admin/Wächter), Profile, Erstanmeldung, Konto-Seiten.
# Kein eigenständiges Modul: floraspec.py lädt alle Bausteine der Reihe nach in einen gemeinsamen
# Namensraum (wie früher die eine große Datei). Reihenfolge und Übersicht: bausteine/README.md

# ---- Konten: Der Chef (genau einer) darf alles. Er kann bis zu ROLLEN_MAX Rollen anlegen, frei benennen und
# ihnen Rechte geben; in jeder Rolle bis zu MITGLIEDER_MAX Mitglieder. Ansehen (Übersicht, Fotos, Klima, Grows,
# Tagebuch, Kalender) dürfen alle Konten, alles andere nur mit dem passenden Recht. Den Chef-Platz kann nur der
# Chef selbst weitergeben (z. B. richtet jemand aus der IT alles ein und übergibt dann).
# Neue Konten bekommen einen Einmal-Code (24 Std., nur einmal gültig) und legen damit selbst Benutzernamen und
# Passwort fest. Benutzernamen liegen verschlüsselt, Passwörter nur als Hash.
ROLLEN_MAX = 4
MITGLIEDER_MAX = 20
ROLLE_NAME_MAX = 40
RECHTE_GRUPPEN = (("alltag", ("tagebuch", "klima", "warnungen", "fotos", "herunterladen", "kalender")),
                  ("grow", ("grow", "einstellungen")),
                  ("technik", ("kameras", "system", "konten")),
                  ("anmeldung", ("angemeldet_bleiben",)))
RECHTE = tuple(r for _, g in RECHTE_GRUPPEN for r in g)
TECHNIK_RECHTE = ("kameras", "system")          # wer eines davon hat, bekommt auch Technik-Meldungen per Telegram


def rollen_roh(roh):
    liste = roh.get("rollen")
    erg = []
    for r in liste if isinstance(liste, list) else []:
        if isinstance(r, dict) and r.get("id") and r.get("id") != CHEF:
            erg.append({"id": str(r["id"]), "name": str(r.get("name") or "")[:ROLLE_NAME_MAX],
                        "rechte": [x for x in RECHTE if x in (r.get("rechte") or [])]})
            if isinstance(r.get("workspaces"), list):       # beschränkt auf diese Workspaces (fehlt = alle)
                erg[-1]["workspaces"] = [str(x) for x in r["workspaces"]]
    return erg[:ROLLEN_MAX]


def lade_rollen():
    return rollen_roh(lade_gesamt())


def rolle_von(k, rollen=None):
    rid = (k or {}).get("rolle")
    return next((r for r in (lade_rollen() if rollen is None else rollen) if r["id"] == rid), None)


def rolle_grenze(k, rollen=None):
    """Workspace-ids, auf die die Rolle des Kontos beschränkt ist – None = keine Grenze. Rolle weg → sieht nichts."""
    if not k or ist_chef(k):
        return None
    r = rolle_von(k, rollen)
    return r.get("workspaces") if r else []


def ist_chef(k=None):
    k = _konto.get() if k is None else k
    return bool(k) and k.get("rolle") == CHEF


def rechte_von(k):
    if ist_chef(k):
        return set(RECHTE)
    r = rolle_von(k) if k else None
    if not r:
        return set()
    # Technik und Konten gelten für den ganzen Server – nichts für Rollen, die nur einzelne Workspaces sehen
    return set(r["rechte"]) - (set() if r.get("workspaces") is None else {"kameras", "system", "konten"})


def kamera_grenze():
    """Kamera-ids, die das Konto der laufenden Anfrage sehen darf – None = alle."""
    k = _konto.get()
    if not k or ist_chef(k):
        return None
    roh = lade_gesamt()
    erlaubt = rolle_grenze(k, rollen_roh(roh))
    if erlaubt is None:
        return None
    return {e["id"] for e in roh.get("kameras", []) if e.get("workspace") in erlaubt}


def _rolle_workspaces(werte):
    """Auswahl aus dem Rollen-Formular → Liste oder None (alle). Leere Auswahl = sieht nichts."""
    return None if werte is None else [w["id"] for w in lade_workspaces() if w["id"] in werte]


def darf(recht, k=None):
    """Darf das (angemeldete) Konto das? Der Chef darf alles."""
    k = _konto.get() if k is None else k
    if not k:
        return False
    return ist_chef(k) or recht in rechte_von(k)


def darf_irgendwas(rechte, k=None):
    return any(darf(r, k) for r in rechte)


def rolle_text(rolle):
    if rolle == CHEF:
        return T("rolle.chef")
    r = next((x for x in lade_rollen() if x["id"] == rolle), None)
    return (r["name"] or T("rollen.ohne_name")) if r else T("rolle.keine")


def rolle_name_pruefen(name):
    name = (name or "").strip()
    if not name or len(name) > ROLLE_NAME_MAX or any(ord(c) < 32 for c in name):
        raise ValueError(T("rollen.name_fehlt", n=ROLLE_NAME_MAX))
    if name.casefold() == T("rolle.chef").casefold():
        raise ValueError(T("rollen.name_chef"))
    return name


def rollen_speichern(aendern):
    """aendern(rollen, konten) bearbeitet beide Listen (unter config_sperre)."""
    with config_sperre:
        roh = lade_gesamt()
        rollen, konten = rollen_roh(roh), konten_roh(roh)
        erg = aendern(rollen, konten)
        roh["rollen"], roh["konten"] = rollen, konten
        roh.pop("profil", None)
        speichere_gesamt(roh)
    return erg


def rolle_anlegen(name, rechte, workspaces=None):
    name = rolle_name_pruefen(name)
    grenze = _rolle_workspaces(workspaces)

    def aendern(rollen, konten):
        if len(rollen) >= ROLLEN_MAX:
            raise ValueError(T("rollen.zu_viele", n=ROLLEN_MAX))
        if any(r["name"].casefold() == name.casefold() for r in rollen):
            raise ValueError(T("rollen.name_vergeben"))
        r = {"id": "r" + secrets.token_hex(3), "name": name, "rechte": [x for x in RECHTE if x in rechte]}
        if grenze is not None:
            r["workspaces"] = grenze
        rollen.append(r)
        return r
    return rollen_speichern(aendern)


def rolle_aendern(rid, name, rechte, workspaces=None):
    name = rolle_name_pruefen(name)
    grenze = _rolle_workspaces(workspaces)

    def aendern(rollen, konten):
        r = next((x for x in rollen if x["id"] == rid), None)
        if not r:
            raise ValueError(T("rollen.unbekannt"))
        if any(x["id"] != rid and x["name"].casefold() == name.casefold() for x in rollen):
            raise ValueError(T("rollen.name_vergeben"))
        r.update(name=name, rechte=[x for x in RECHTE if x in rechte])
        r.pop("workspaces", None)
        if grenze is not None:
            r["workspaces"] = grenze
    rollen_speichern(aendern)


def rolle_loeschen(rid):
    def aendern(rollen, konten):
        if any(k.get("rolle") == rid for k in konten):
            raise ValueError(T("rollen.nicht_leer"))
        if not any(x["id"] == rid for x in rollen):
            raise ValueError(T("rollen.unbekannt"))
        rollen[:] = [x for x in rollen if x["id"] != rid]
    rollen_speichern(aendern)


def rolle_platz_fehler(rid, konten, ohne=None):
    """Fehlertext, wenn die Rolle rid kein weiteres Mitglied mehr aufnehmen kann (ohne = Konto, das schon zählt)."""
    if rid == CHEF:
        return T("rollen.chef_nur_uebergeben")
    if not any(r["id"] == rid for r in lade_rollen()):
        return T("rollen.unbekannt")
    if sum(1 for k in konten if k.get("rolle") == rid and k.get("id") != ohne) >= MITGLIEDER_MAX:
        return T("rollen.voll", n=MITGLIEDER_MAX)
    return ""


def rolle_erreichbar(rid, ich=None):
    """Darf ich Konten in diese Rolle setzen bzw. aus ihr verwalten? Der Chef immer; wer das Recht „Konten“ hat,
    nur bei Rollen, die nicht mehr dürfen als er selbst (sonst könnte er sich über ein neues Konto mehr Rechte geben)."""
    ich = _konto.get() if ich is None else ich
    if ist_chef(ich):
        return rid != CHEF
    if not darf("konten", ich) or rid == CHEF:
        return False
    r = next((x for x in lade_rollen() if x["id"] == rid), None)
    return bool(r) and set(r["rechte"]) <= rechte_von(ich)


def chef_uebergeben(ziel_id, meine_rolle):
    """Der Chef gibt den Chef-Platz an ein eingerichtetes Konto weiter und wechselt selbst in meine_rolle."""
    ich = _konto.get()
    if not ist_chef(ich):
        raise ValueError(T("http.keine_rechte"))

    def aendern(rollen, konten):
        ziel = next((k for k in konten if k["id"] == ziel_id), None)
        if not ziel or ziel["id"] == ich["id"] or not ziel.get("hash") or ziel.get("pw_neu"):
            raise ValueError(T("chef.ziel_fehlt"))
        alte_rolle = ziel.get("rolle")
        if meine_rolle != alte_rolle:
            fehler = rolle_platz_fehler(meine_rolle, konten, ohne=ich["id"])
            if fehler:
                raise ValueError(fehler)
        for k in konten:
            if k["id"] == ziel["id"]:
                k["rolle"] = CHEF
            elif k["id"] == ich["id"]:
                k["rolle"] = meine_rolle
    rollen_speichern(aendern)


def rollen_umstellen():
    """Bis Dezember 2026 gab es Admins und Wächter (mit Profilen „einzel/waechter/mega“). Ältester eingerichteter
    Admin → Chef, weitere Admins → Rolle „Admin“ mit allen Rechten, Wächter → Rolle „Wächter“ (nur ansehen)."""
    with config_sperre:
        roh = lade_gesamt()
        konten = konten_roh(roh)
        if not any(k.get("rolle") in ("admin", "waechter") for k in konten) and "profil" not in roh:
            return
        rollen = rollen_roh(roh)
        if not any(k.get("rolle") == CHEF for k in konten):
            admins = sorted((k for k in konten if k.get("rolle") == "admin"),
                            key=lambda k: (not k.get("hash"), bool(k.get("pw_neu")), k.get("erstellt", "")))
            if admins:
                admins[0]["rolle"] = CHEF

        def rolle_fuer(alt, name, rechte):
            if not any(k.get("rolle") == alt for k in konten):
                return
            r = next((x for x in rollen if x["name"] == name), None)
            if not r:
                r = {"id": "r" + secrets.token_hex(3), "name": name, "rechte": list(rechte)}
                rollen.append(r)
            for k in konten:
                if k.get("rolle") == alt:
                    k["rolle"] = r["id"]
        rolle_fuer("admin", T("rolle.admin"), RECHTE)
        rolle_fuer("waechter", T("rolle.waechter"), ())
        roh["rollen"], roh["konten"] = rollen[:ROLLEN_MAX], konten
        roh.pop("profil", None)
        speichere_gesamt(roh)
    melde(f"Konten auf Chef und Rollen umgestellt ({len(rollen)} Rolle(n))")


KONTEN_MAX = 1 + ROLLEN_MAX * MITGLIEDER_MAX
CODE_ZEICHEN = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"       # ohne 0/O und 1/I – gut abzuschreiben
CODE_GUELTIG_STD = 24
PFLICHT_MIN = 30            # so lange gilt eine Anmeldung, mit der man nur Zugangsdaten festlegen kann
PW_MIN, PW_MAX = 8, 256
_konto = contextvars.ContextVar("konto", default=None)     # angemeldetes Konto der laufenden Anfrage
_attrappe = []


def konten_roh(roh):
    liste = roh.get("konten")
    return [k for k in liste if isinstance(k, dict) and k.get("id")] if isinstance(liste, list) else []


def konto_lesbar(k):
    k = dict(k)
    k["name"] = entschluesseln(k.get("name")) or ""
    k["bezeichnung"] = entschluesseln(k.get("bezeichnung")) or ""
    return k


def lade_konten():
    return [konto_lesbar(k) for k in konten_roh(lade_gesamt())]


def eingerichtet(k):
    return bool(k.get("hash"))


def admin_da():
    """Gibt es schon einen eingerichteten Chef? (Sonst gilt die Erstanmeldung admin/admin.)"""
    return any(k.get("rolle") == CHEF and eingerichtet(k) for k in lade_konten())


def konto_name(k):
    return k.get("name") or k.get("bezeichnung") or T("konten.ohne_name")


def konto_aendern(kid, aendern):
    """aendern(eintrag) bearbeitet den gespeicherten Eintrag; aendern=None löscht das Konto."""
    with config_sperre:
        roh = lade_gesamt()
        liste = konten_roh(roh)
        treffer = [i for i, k in enumerate(liste) if k["id"] == kid]
        if not treffer:
            raise ValueError(T("konten.unbekannt"))
        if aendern is None:
            liste.pop(treffer[0])
        else:
            aendern(liste[treffer[0]])
        roh["konten"] = liste
        speichere_gesamt(roh)


def passwort_fehler(pw, name=""):
    """Regeln für alle Konten: 8–256 Zeichen mit Buchstaben, Zahlen und Sonderzeichen. Liste der Verstöße."""
    f = []
    if not PW_MIN <= len(pw) <= PW_MAX:
        f.append(T("pw.laenge", min=PW_MIN, max=PW_MAX))
    if not any(c.isalpha() for c in pw):
        f.append(T("pw.buchstabe"))
    if not any(c.isdigit() for c in pw):
        f.append(T("pw.zahl"))
    if not any(not c.isalnum() and not c.isspace() for c in pw):
        f.append(T("pw.sonderzeichen"))
    if len(name) >= 3 and name.casefold() in pw.casefold():
        f.append(T("pw.name"))
    if len(set(pw)) < 5 or pw.casefold() in EINFACHE_PASSWOERTER:
        f.append(T("pw.einfach"))
    return f


def name_pruefen(name, kid=None):
    name = name.strip()
    # keine Steuer- und unsichtbaren Formatzeichen (Bidi-Umkehr, Nullbreite) – damit sähe ein Name aus wie ein anderer
    if not name or len(name) > 60 or any(ord(c) < 32 or unicodedata.category(c) in ("Cc", "Cf") for c in name):
        raise ValueError(T("zugang.fehler_name"))
    gleich = lambda a: unicodedata.normalize("NFKC", a).casefold()      # „ａdmin“ (Vollbreite) = „admin“
    if any(k["id"] != kid and gleich(k["name"]) == gleich(name) for k in lade_konten()):
        raise ValueError(T("konten.name_vergeben"))
    return name


def zugangsdaten_pruefen(name, pw, pw2, kid=None):
    """Neue Zugangsdaten prüfen. Gibt den bereinigten Benutzernamen zurück, Fehler → ValueError."""
    name = name_pruefen(name, kid)
    if pw != pw2:
        raise ValueError(T("zugang.fehler_gleich"))
    fehler = passwort_fehler(pw, name)
    if fehler:
        raise ValueError(T("pw.unsicher") + " " + " · ".join(fehler))
    return name


def konto_zugang_setzen(kid, name=None, pw=None):
    """Neuer Benutzername und/oder neues Passwort. Neue Version → alle Sitzungen des Kontos enden."""
    version = secrets.token_hex(8)

    def aendern(e):
        if name is not None:
            e["name"] = verschluesseln(name)
            e.pop("benutzer_hash", None)
        if pw is not None:
            e["hash"] = passwort_hash(pw)
            e.pop("pw_neu", None)
        e.pop("einladung", None)
        e.pop("eingeloest", None)
        e.update(version=version, geaendert=datetime.now().replace(microsecond=0).isoformat())
    konto_aendern(kid, aendern)
    return version


def code_schluessel(code):
    return token_schluessel(re.sub(r"[^A-Z0-9]", "", code.upper()))


def code_vergeben(e):
    """Neuer Einmal-Code für den Eintrag e (gespeichert wird nur sein Hash). Gibt den Code zurück."""
    roh = "".join(secrets.choice(CODE_ZEICHEN) for _ in range(16))        # 80 Bit
    e["einladung"] = {"code": code_schluessel(roh), "bis": time.time() + CODE_GUELTIG_STD * 3600}
    e.pop("eingeloest", None)
    return "-".join(roh[i:i + 4] for i in range(0, 16, 4))


def konto_anlegen(rolle, bezeichnung):
    """Neues Konto (noch ohne Zugangsdaten) mit Einmal-Code. Gibt (Konto-ID, Code) zurück.
    rolle = Rollen-ID, oder CHEF nur, solange es keinen Chef gibt (Ersteinrichtung, Zugang zurückgesetzt)."""
    if rolle == CHEF:
        if any(k.get("rolle") == CHEF for k in konten_roh(lade_gesamt())):
            raise ValueError(T("rollen.chef_nur_uebergeben"))
    else:
        fehler = rolle_platz_fehler(rolle, konten_roh(lade_gesamt()))
        if fehler:
            raise ValueError(fehler)
    bezeichnung = bezeichnung.strip()
    if not bezeichnung or len(bezeichnung) > 60 or any(ord(c) < 32 for c in bezeichnung):
        raise ValueError(T("konten.bezeichnung_fehlt"))
    jetzt = datetime.now().replace(microsecond=0).isoformat()
    e = {"id": secrets.token_hex(4), "rolle": rolle, "bezeichnung": verschluesseln(bezeichnung),
         "version": secrets.token_hex(8), "erstellt": jetzt, "geaendert": jetzt,
         "ansicht": ANSICHT_NEU}             # neue Konten starten einfach (ältere ohne Angabe: erweitert)
    code = code_vergeben(e)
    with config_sperre:
        roh = lade_gesamt()
        liste = konten_roh(roh)
        if len(liste) >= KONTEN_MAX:
            raise ValueError(T("konten.zu_viele", n=KONTEN_MAX))
        roh["konten"] = liste + [e]
        speichere_gesamt(roh)
    return e["id"], code


def konto_code_neu(kid):
    code = []
    konto_aendern(kid, lambda e: code.append(code_vergeben(e)))
    return code[0]


def code_einloesen(code):
    """Einmal-Code prüfen und sofort entwerten. Gibt das Konto zurück, sonst None."""
    schl = code_schluessel(code)
    with config_sperre:
        roh = lade_gesamt()
        liste = konten_roh(roh)
        for e in liste:
            ein = e.get("einladung")
            if isinstance(ein, dict) and hmac.compare_digest(str(ein.get("code", "")), schl):
                if ein.get("bis", 0) < time.time():
                    return None
                e.pop("einladung")
                e["eingeloest"] = datetime.now().replace(microsecond=0).isoformat()
                roh["konten"] = liste
                speichere_gesamt(roh)
                return konto_lesbar(e)
    return None


def anmelden_pruefen(name, pw):
    """Konto zu Benutzername und Passwort, sonst None. Es wird immer ein Passwort-Hash geprüft –
    die Antwortzeit verrät nicht, ob es den Benutzernamen gibt."""
    name = name.strip()
    kandidat = None
    for k in lade_konten():
        if not eingerichtet(k):
            continue
        if k["name"]:
            gleich = hmac.compare_digest(k["name"].casefold().encode(), name.casefold().encode())
        else:                                   # Zugang von vor Dezember 2026: Name nur als Hash bekannt
            gleich = bool(k.get("benutzer_hash")) and passwort_pruefen(name, k["benutzer_hash"])
        if gleich:
            kandidat = k
            break
    if not _attrappe:
        _attrappe.append(passwort_hash(secrets.token_hex(16)))
    ok = passwort_pruefen(pw, kandidat["hash"] if kandidat else _attrappe[0])
    return kandidat if kandidat and ok else None


def datum_zeit_kurz(iso):
    return (iso or "")[:16].replace("T", " ")


def geheimnisse_aufraeumen():
    """Beim Start: Geheimnisse in config.json verschlüsseln (falls noch Klartext von älteren Versionen) und
    Kamera-Passwörter aus alten Grow-Schnappschüssen entfernen."""
    with config_sperre:
        if CONFIG.exists():
            speichere_gesamt(lade_gesamt())
    for g in DATEN.glob("kameras/*/grows/*/grow.json"):
        d = json_lesen(g, {})
        if any(k in d for k in GEHEIME_FELDER):
            for k in GEHEIME_FELDER:
                d.pop(k, None)
            json_schreiben(g, d)
    zugang_umstellen()
    konten_umstellen()
    rollen_umstellen()
    telegram_umstellen()


def protokoll_namen_entfernen():
    """Ältere Versionen haben Benutzernamen ins Protokoll geschrieben – einmalig herausnehmen."""
    if not GLOBAL_LOGDATEI.exists():
        return
    text = GLOBAL_LOGDATEI.read_text(encoding="utf-8", errors="replace")
    neu = re.sub(r"Angemeldet: .*? von ", "Angemeldet von ", text)
    neu = re.sub(r" \(Benutzername „[^\n]*?“, (\d+)\. Fehlversuch\)", r" (\1. Fehlversuch)", neu)
    neu = re.sub(r"Zugang eingerichtet \(Benutzer „[^\n]*?“, von ", "Zugang eingerichtet (von ", neu)
    neu = re.sub(r"Zugang geändert \(Benutzer „[^\n]*?“\)", "Zugang geändert", neu)
    if neu != text:
        tmp = GLOBAL_LOGDATEI.with_name(".floraspec.log.tmp")
        tmp.write_text(neu, encoding="utf-8")
        ersetzen(tmp, GLOBAL_LOGDATEI)


def zugang_umstellen():
    """Ältere Version hat den Benutzernamen im Klartext gespeichert: in einen Hash umwandeln."""
    with config_sperre:
        roh = lade_gesamt()
        z = roh.get("zugang")
        if not (isinstance(z, dict) and z.get("benutzer") and z.get("hash")):
            return
        roh["zugang"] = {"benutzer_hash": passwort_hash(z["benutzer"]), "hash": z["hash"],
                         "geaendert": z.get("geaendert", "")}
        speichere_gesamt(roh)
    melde("Zugang umgestellt: Benutzername wird jetzt nur noch als Hash gespeichert")


def konten_umstellen():
    """Bis Dezember 2026 gab es nur einen Zugang. Er wird zum ersten Admin-Konto – mit der Pflicht, ein
    Passwort nach den strengeren Regeln festzulegen. Dabei werden alle Geräte abgemeldet."""
    with config_sperre:
        roh = lade_gesamt()
        z = roh.get("zugang")
        if not isinstance(z, dict):
            return
        liste = konten_roh(roh)
        if z.get("benutzer_hash") and z.get("hash"):
            liste.append({"id": secrets.token_hex(4), "rolle": "admin", "benutzer_hash": z["benutzer_hash"],
                          "hash": z["hash"], "version": secrets.token_hex(8), "pw_neu": True,
                          "erstellt": z.get("geaendert", ""), "geaendert": z.get("geaendert", "")})
        if z.get("zurueckgesetzt"):
            roh["zugang_zurueckgesetzt"] = z["zurueckgesetzt"]
        roh["konten"] = liste
        roh.pop("zugang")
        speichere_gesamt(roh)
    json_schreiben(SITZUNGEN, {})
    melde("Zugang auf Konten umgestellt (Admin/Wächter) – alle Geräte abgemeldet, neues Passwort nötig")


# ---- Erstanmeldung: admin / admin, nur solange noch kein eigener Zugang eingerichtet ist
# Sicherungen, damit niemand zuvorkommt: gilt nur ERST_FENSTER_MIN nach dem Start bzw. Zurücksetzen; nach dem
# Anmelden ist nur das Festlegen eigener Zugangsdaten möglich (kein WLAN, keine Kameras); solange diese
# Einrichtungs-Sitzung läuft, nimmt FloraSpec admin/admin von keinem anderen Gerät an; danach ist admin/admin weg.
ERST_BENUTZER = ERST_PASSWORT = "admin"
ERST_FENSTER_MIN = 60
EINRICHTUNG_MIN = 30
EINRICHTUNG = {"token": "", "bis": 0.0, "ip": ""}
PROZESS_START = time.time()


def erst_fenster_bis():
    """Bis wann admin/admin gilt (0 = gar nicht, weil es schon ein Admin-Konto gibt)."""
    if admin_da():
        return 0
    beginn = PROZESS_START
    zurueck = lade_gesamt().get("zugang_zurueckgesetzt")
    if zurueck:
        try:
            beginn = max(beginn, datetime.fromisoformat(zurueck).timestamp())
        except (ValueError, TypeError):
            pass
    return beginn + ERST_FENSTER_MIN * 60


def einrichtung_aktiv(token=None):
    """Läuft eine Einrichtungs-Sitzung (optional: genau diese)?"""
    with sitzungs_sperre:
        if EINRICHTUNG["bis"] < time.time():
            EINRICHTUNG.update(token="", bis=0.0, ip="")
            return False
        if token is None:
            return True
        return bool(token) and hmac.compare_digest(EINRICHTUNG["token"], token_schluessel(token))


def zugang_zuruecksetzen():
    """Das Chef-Konto ist weg, alle abgemeldet – danach gilt wieder die Erstanmeldung admin/admin (wer sich so
    anmeldet, wird der neue Chef). Rollen und ihre Mitglieder bleiben."""
    with config_sperre:
        roh = lade_gesamt()
        roh["konten"] = [k for k in konten_roh(roh) if k.get("rolle") not in (CHEF, "admin")]
        roh["zugang_zurueckgesetzt"] = datetime.now().replace(microsecond=0).isoformat()
        speichere_gesamt(roh)
    json_schreiben(SITZUNGEN, {})


def seite_login(meldung="", weiter="/", benutzer="", code_meldung=""):
    e = html.escape
    meldung = f'<p class="minus"><b>{e(meldung)}</b></p>' if meldung else ""
    if not admin_da():
        bis = erst_fenster_bis()
        if bis > time.time():
            meldung = (f'<div style="border-left:4px solid #e69500;padding:6px 10px;background:var(--bg)">'
                       f'{T("zugang.erst_hinweis", min=max(1, int((bis - time.time()) // 60)))}</div>' + meldung)
        else:
            meldung = f'<p class="minus"><b>{T("zugang.erst_abgelaufen", min=ERST_FENSTER_MIN)}</b></p>' + meldung
    code_meldung = f'<p class="minus"><b>{e(code_meldung)}</b></p>' if code_meldung else ""
    # Vor dem ersten eigenen Login: Wer FloraSpec gerade installiert hat, kann sich vorher ansehen, was es kann
    demo = (f'<p style="border-top:1px solid var(--linie);padding-top:12px"><a href="/demo"><button type="button">'
            f'✨ {T("demo.knopf")}</button></a><br><span class="klein">{T("demo.knopf_hilfe")}</span></p>' if not admin_da() else "")
    return seite(T("seite.login"), f"""<div class="karte" style="max-width:420px;margin:30px auto">
<img class="login-logo hell" src="/marke/floraspec-logo-quer.svg" alt="FloraSpec"><img class="login-logo dunkel" src="/marke/floraspec-logo-quer-hell.svg" alt="FloraSpec">
<h2 style="margin-top:0">🔐 {T("zugang.login_titel")}{hilfe_knopf("login")}</h2>{meldung}
<form method="post" action="/login"><input type="hidden" name="weiter" value="{e(weiter)}">
<label>{T("zugang.benutzer")}</label><input type="text" name="benutzer" value="{e(benutzer)}" autocomplete="username" required autofocus>
<label>{T("zugang.passwort")}</label><input type="password" name="passwort" autocomplete="current-password" required>
<label><input type="checkbox" name="merken"> {T("zugang.merken", tage=SITZUNG_MAX_TAGE)}</label>
<p><button>{T("zugang.anmelden")}</button></p></form>
<details{" open" if code_meldung else ""} style="margin:14px 0 8px"><summary style="cursor:pointer">🔑 {T("konten.code_einloesen")}</summary>
{code_meldung}<form method="post" action="/einloesen"><label>{T("konten.code")}</label>
<input type="text" name="code" autocomplete="off" autocapitalize="characters" spellcheck="false" maxlength="40"
 placeholder="XXXX-XXXX-XXXX-XXXX" style="font-family:ui-monospace,monospace;letter-spacing:1px" required>
<p><button>{T("konten.code_knopf")}</button></p></form></details>
<p class="klein">{T("zugang.vergessen")}</p>
<p class="klein">🔏 <a href="/zertifikat">{T("zert.login_link")}</a></p>{demo}</div>""", oeffentlich=True)


def passwort_felder(neu=True):
    hinweis = T("zugang.passwort_neu_leer") if not neu else ""
    r = {"laenge": T("pw.laenge", min=PW_MIN, max=PW_MAX), "buchstabe": T("pw.buchstabe"), "zahl": T("pw.zahl"),
         "sonder": T("pw.sonderzeichen"), "name": T("pw.name")}
    # Vorab-Anzeige im Browser; verbindlich prüft FloraSpec beim Speichern
    js = ("<script>function staerke(f){var p=f.passwort.value,n=(f.benutzer&&f.benutzer.value||'').trim().toLowerCase(),"
          f"w=[],r={json.dumps(r, ensure_ascii=False)};if(p){{if(p.length<{PW_MIN}||p.length>{PW_MAX})w.push(r.laenge);"
          "if(!/\\p{L}/u.test(p))w.push(r.buchstabe);if(!/\\p{Nd}/u.test(p))w.push(r.zahl);"
          "if(!/[^\\p{L}\\p{N}\\s]/u.test(p))w.push(r.sonder);if(n.length>=3&&p.toLowerCase().indexOf(n)>=0)w.push(r.name)}"
          "var s=document.getElementById('staerke');s.className='klein '+(w.length?'minus':'plus');"
          f"s.textContent=w.length?{json.dumps(T('pw.fehlt_noch'))}+' '+w.join(' · '):(p?{json.dumps(T('pw.ok'))}:'')}}</script>")
    return (f'<label>{T("zugang.passwort_neu")}</label><input type="password" name="passwort" autocomplete="new-password" '
            f'maxlength="{PW_MAX}" {"required " if neu else ""}oninput="staerke(this.form)" placeholder="{html.escape(hinweis)}">'
            f'<label>{T("zugang.passwort_wiederholen")}</label><input type="password" name="passwort2" '
            f'autocomplete="new-password" maxlength="{PW_MAX}" {"required " if neu else ""}>'
            f'<p class="klein" id="staerke"></p><p class="klein">{T("pw.regeln", min=PW_MIN, max=PW_MAX)}</p>' + js)


def seite_zugang_einrichten(meldung="", benutzer="", k=None):
    """Zugangsdaten festlegen: erstes Admin-Konto (nach admin/admin, k=None), nach einem Einmal-Code oder
    wenn das Konto ein neues Passwort braucht (k = das Konto)."""
    e = html.escape
    meldung = f'<p class="minus"><b>{e(meldung)}</b></p>' if meldung else ""
    if k is None:
        titel, text = T("zugang.einrichten_titel"), T("zugang.einrichten_text")
        frist, knopf = T("zugang.einrichten_frist", min=EINRICHTUNG_MIN), T("zugang.einrichten_knopf")
    else:
        if k.get("pw_neu"):
            titel, text = T("konten.pflicht_titel"), T("konten.pflicht_text")
        else:
            titel, text = T("konten.willkommen_titel"), T("konten.willkommen_text", rolle=e(rolle_text(k.get("rolle"))))
        frist, knopf = T("konten.pflicht_frist", min=PFLICHT_MIN), T("konten.knopf_speichern")
        benutzer = benutzer or k.get("name", "")
    return seite(T("seite.zugang"), f"""<div class="karte" style="max-width:520px;margin:30px auto">
<img class="login-logo hell" src="/marke/floraspec-logo-quer.svg" alt="FloraSpec"><img class="login-logo dunkel" src="/marke/floraspec-logo-quer-hell.svg" alt="FloraSpec">
<h2 style="margin-top:0">🔐 {titel}{hilfe_knopf("zugang")}</h2>
<p>{text}</p><p class="klein">{frist}</p>{meldung}
<form method="post" action="/zugang-einrichten">
<label>{T("zugang.benutzer")}</label><input type="text" name="benutzer" value="{e(benutzer)}" autocomplete="username" maxlength="60" required autofocus>
{passwort_felder()}
<p><button>{knopf}</button></p></form></div>""", oeffentlich=True)


def zugang_karte(meldung="", fehler=False):
    """Eigenes Konto: Benutzername/Passwort ändern, eigene andere Geräte abmelden, Stand der Verschlüsselung."""
    k = _konto.get() or {}
    e = html.escape
    if meldung:
        farbe = "var(--gefahr)" if fehler else "var(--plus)"
        meldung = (f'<p style="border-left:4px solid {farbe};padding:6px 10px;background:var(--bg)">'
                   f'<b>{e(meldung)}</b></p>')
    if TLS["an"]:
        tls = T("zugang.tls_an", fp=fingerabdruck_kurz(TLS["fingerabdruck"]))
    else:
        tls = f'<span class="minus">{T("zugang.tls_aus")}</span>'
    return f"""<div class="karte" id="zugang"><h3 style="margin-top:0">{T("zugang.titel")}{hilfe_knopf("zugang")}</h3>
{meldung}<p>{T("konten.ich", name=e(konto_name(k)), rolle=e(rolle_text(k.get("rolle"))))}<br>
<span class="klein">{T("zugang.eingerichtet", datum=e(datum_zeit_kurz(k.get("geaendert", ""))))}</span></p>
<p class="klein">🔒 {tls}{f' · <a href="/zertifikat">🔏 {T("zert.zur_seite")}</a>' if TLS["an"] else ""}</p>
<form method="post" action="/konto/zugang#zugang">
<label>{T("zugang.passwort_aktuell")}</label><input type="password" name="aktuell" autocomplete="current-password" required>
<label>{T("zugang.benutzer_neu")}</label><input type="text" name="benutzer" autocomplete="off" maxlength="60" placeholder="{e(T("zugang.benutzer_neu_leer"))}">
{passwort_felder(neu=False)}
<p><button>{T("knopf.speichern")}</button></p></form>
<form method="post" action="/konto/abmelden_alle" style="margin:0"
 onsubmit="return confirm({e(json.dumps(T("zugang.alle_abmelden_frage")))})"><button class="gefahr">{T("zugang.alle_abmelden")}</button></form>
<p class="klein">{T("zugang.hilfe", tage=SITZUNG_MAX_TAGE)}</p></div>"""


def meldung_html(meldung, fehler=False):
    if not meldung:
        return ""
    farbe = "var(--gefahr)" if fehler else "var(--plus)"
    return f'<p style="border-left:4px solid {farbe};padding:6px 10px;background:var(--bg)"><b>{html.escape(meldung)}</b></p>'


def pw_feld():
    return (f'<label>{T("zugang.passwort_aktuell")}</label>'
            f'<input type="password" name="aktuell" autocomplete="current-password" required>')


def rechte_felder(aktiv=()):
    """Häkchen für alle Rechte, nach Gruppen, mit kurzer Erklärung."""
    teile = ""
    for gruppe, rechte in RECHTE_GRUPPEN:
        teile += f'<fieldset style="border:1px solid var(--linie);border-radius:10px;margin:8px 0;padding:4px 12px 8px">' \
                 f'<legend class="klein"><b>{T("rechte.gruppe_" + gruppe)}</b></legend>'
        for r in rechte:
            teile += (f'<label style="display:block;margin:6px 0"><input type="checkbox" name="recht" value="{r}"'
                      f'{" checked" if r in aktiv else ""}> <b>{T("recht." + r)}</b><br>'
                      f'<span class="klein">{T("recht." + r + "_text")}</span></label>')
        teile += '</fieldset>'
    return f'<p class="klein">{T("rechte.immer")}</p>' + teile


def _rolle_ws_text(r):
    if r.get("workspaces") is None:
        return ""
    namen = [w["name"] for w in lade_workspaces() if w["id"] in r["workspaces"]]
    return " · ⛺ " + T("rollen.ws_nur", namen=html.escape(", ".join(namen) or "–"))


def rechte_kurz(r):
    if not r["rechte"]:
        return T("rechte.nur_ansehen")
    return " · ".join(T("recht." + x) for x in r["rechte"])


def _rolle_ws_felder(r=None):
    """Rolle auf einzelne Workspaces beschränken (erst ab zwei Workspaces oder wenn sie es schon ist)."""
    alle, grenze = lade_workspaces(), (r or {}).get("workspaces")
    if len(alle) < 2 and grenze is None:
        return ""
    haken = "".join(f'<label style="display:block;margin:6px 0"><input type="checkbox" name="ws" value="{w["id"]}"'
                    f'{" checked" if grenze is None or w["id"] in grenze else ""}> {html.escape(w["name"])}</label>' for w in alle)
    return (f'<fieldset style="border:1px solid var(--linie);border-radius:10px;margin:8px 0;padding:4px 12px 8px"><legend class="klein"><b>{T("ws.titel")}</b></legend>'
            f'<label style="display:block;margin:6px 0"><input type="checkbox" name="ws_grenze" value="1"{"" if grenze is None else " checked"}> '
            f'<b>{T("rollen.ws_grenze")}</b><br><span class="klein">{T("rollen.ws_grenze_text")}</span></label>{haken}</fieldset>')


def rolle_formular(r=None):
    """Rolle anlegen (r=None) oder bearbeiten – nur für den Chef."""
    e = html.escape
    rid = f'<input type="hidden" name="id" value="{e(r["id"])}">' if r else ""
    loeschen = ""
    if r:
        loeschen = (f'<button name="aktion" value="loeschen" class="gefahr" formnovalidate '
                    f'onclick="return confirm({e(json.dumps(T("rollen.loeschen_frage")))})">🗑 {T("rollen.loeschen")}</button>')
    return (f'<form method="post" action="/konto/rolle#konten" style="text-align:left">{rid}'
            f'<label>{T("rollen.name")}</label><input type="text" name="name" maxlength="{ROLLE_NAME_MAX}" required '
            f'value="{e(r["name"]) if r else ""}" placeholder="{e(T("rollen.name_beispiel"))}">'
            f'{rechte_felder(r["rechte"] if r else ())}{_rolle_ws_felder(r)}{pw_feld()}'
            f'<p style="display:flex;gap:6px;flex-wrap:wrap"><button name="aktion" value="{"speichern" if r else "neu"}">'
            f'{"💾 " + T("knopf.speichern") if r else "➕ " + T("rollen.anlegen")}</button>{loeschen}</p></form>')


def mitglied_zeile(k, rollen, bot, ich):
    e = html.escape
    status = []
    ein = k.get("einladung") if isinstance(k.get("einladung"), dict) else None
    if eingerichtet(k):
        status.append(T("konten.status_pw_neu") if k.get("pw_neu")
                      else T("konten.status_aktiv", datum=e(datum_zeit_kurz(k.get("geaendert", "")))))
    elif k.get("eingeloest") and not ein:
        status.append(T("konten.status_eingeloest"))
    if ein:
        status.append(T("konten.status_code", bis=datetime.fromtimestamp(ein.get("bis", 0)).strftime("%d.%m. %H:%M"))
                      if ein.get("bis", 0) > time.time() else T("konten.status_abgelaufen"))
    name = e(konto_name(k)) + (f' <span class="klein">({e(k["bezeichnung"])})</span>'
                                if k["name"] and k["bezeichnung"] and k["bezeichnung"] != k["name"] else "")
    if job_text(k):
        name += f'<br><span class="klein">{e(job_text(k))}</span>'
    if k["id"] == ich["id"]:
        aktion = f'<span class="klein">{T("konten.du")}</span>'
    elif ist_chef(k) or not rolle_erreichbar(k.get("rolle"), ich):
        aktion = ""
    else:
        ziele = "".join(f'<option value="{e(r["id"])}"{" selected" if r["id"] == k.get("rolle") else ""}>{e(r["name"])}</option>'
                        for r in rollen if rolle_erreichbar(r["id"], ich))
        aktion = (f'<details><summary style="cursor:pointer">{T("konten.aendern")}</summary>'
                  f'<form method="post" action="/konto/aendern#konten" style="text-align:left">'
                  f'<input type="hidden" name="id" value="{e(k["id"])}">{pw_feld()}'
                  f'<p><button name="aktion" value="code">🔑 {T("konten.neuer_code")}</button></p>'
                  f'<label>{T("rollen.verschieben")}</label><span style="display:flex;gap:6px">'
                  f'<select name="ziel_rolle">{ziele}</select><button name="aktion" value="rolle">{T("knopf.speichern")}</button></span>'
                  f'<label>{T("steckbrief.job")}</label><span style="display:flex;gap:6px">'
                  f'<input type="text" name="job" maxlength="{JOB_MAX}" value="{e(job_text(k))}">'
                  f'<button name="aktion" value="job">{T("knopf.speichern")}</button></span><p>'
                  f'<button name="aktion" value="loeschen" class="gefahr" '
                  f'onclick="return confirm({e(json.dumps(T("konten.loeschen_frage")))})">🗑 {T("konten.loeschen")}</button></p>'
                  f'</form></details>')
    return (f'<tr><td><span class="steckbrief" style="gap:8px;flex-wrap:nowrap">{avatar_html(k, 34)}<span>'
            f'{"👑 " if ist_chef(k) else ""}{name}</span></span></td><td style="text-align:left">{" · ".join(status)}</td>'
            f'<td style="text-align:left">{telegram_konto_html(k, bot) if bot else "–"}</td>'
            f'<td style="text-align:left">{aktion}</td></tr>')


def konten_karte(meldung="", fehler=False, neu=None):
    """Team: Chef, Rollen und ihre Mitglieder. Solange es keine Rolle gibt, sieht der Chef nur einen Knopf
    „Rolle hinzufügen“ – wer allein gärtnert, hat so kein Rauschen. neu = (Name, Code) direkt nach dem Erzeugen."""
    e = html.escape
    ich = _konto.get() or {}
    chef = ist_chef(ich)
    meldung = meldung_html(meldung, fehler)
    code_box = ""
    if neu:
        bis = datetime.fromtimestamp(time.time() + CODE_GUELTIG_STD * 3600).strftime("%d.%m. %H:%M")
        code_box = (f'<div style="border:2px solid var(--plus);border-radius:10px;padding:10px 14px;margin:10px 0;'
                    f'background:var(--bg)"><b>{T("konten.code_fuer", name=e(neu[0]))}</b>'
                    f'<p style="font:700 26px/1.3 ui-monospace,monospace;letter-spacing:2px;margin:6px 0;user-select:all">'
                    f'{e(neu[1])}</p><p class="klein" style="margin:0">{T("konten.code_hinweis", bis=bis, std=CODE_GUELTIG_STD)}</p></div>')
    rollen = lade_rollen()
    konten = lade_konten()
    neue_rolle = ""
    if chef and len(rollen) < ROLLEN_MAX:
        neue_rolle = (f'<details class="rolle-neu"{" open" if not rollen and fehler else ""} style="margin-top:12px">'
                      f'<summary class="knopf-summary"><span class="knopf-wie">➕ {T("rollen.hinzufuegen")}</span></summary>'
                      f'<div style="margin-top:8px">{rolle_formular()}</div></details>')
    if not rollen:
        if not chef:
            return ""
        text = T("rollen.allein_text") if len(konten) <= 1 else T("rollen.keine_rollen_text")
        return (f'<div class="karte" id="konten"><h3 style="margin-top:0">👥 {T("rollen.team")}{hilfe_knopf("konten")}</h3>'
                f'{meldung}<p>{text}</p>{neue_rolle}</div>')
    tg = lade_telegram()
    bot = tg["bot_name"] if tg["token"] else ""
    kopf = (f'<tr><th>{T("konten.name")}</th><th style="text-align:left">{T("konten.status")}</th>'
            f'<th style="text-align:left">{T("telegram.spalte")}</th><th></th></tr>')
    chef_konto = next((k for k in konten if ist_chef(k)), None)
    teile = ""
    if chef_konto:
        teile += (f'<h4 style="margin-bottom:4px">👑 {T("rolle.chef")}</h4><p class="klein" style="margin:0 0 6px">'
                  f'{T("rollen.chef_text")}</p><div style="overflow-x:auto"><table>{kopf}'
                  f'{mitglied_zeile(chef_konto, rollen, bot, ich)}</table></div>')
    for r in rollen:
        mitglieder = [k for k in konten if k.get("rolle") == r["id"]]
        bearbeiten = (f'<details style="margin:4px 0"><summary style="cursor:pointer">✏ {T("rollen.bearbeiten")}</summary>'
                      f'{rolle_formular(r)}</details>' if chef else "")
        einladen = ""
        if rolle_erreichbar(r["id"], ich) and len(mitglieder) < MITGLIEDER_MAX:
            einladen = (f'<details style="margin:6px 0"><summary style="cursor:pointer">➕ {T("konten.neu_knopf")}</summary>'
                        f'<form method="post" action="/konto/neu#konten" style="text-align:left">'
                        f'<input type="hidden" name="rolle" value="{e(r["id"])}">'
                        f'<label>{T("konten.bezeichnung")}</label><input type="text" name="bezeichnung" maxlength="60" required>'
                        f'{pw_feld()}<p><button>➕ {T("konten.neu_knopf")}</button></p></form></details>')
        zeilen = "".join(mitglied_zeile(k, rollen, bot, ich) for k in mitglieder)
        tabelle = (f'<div style="overflow-x:auto"><table>{kopf}{zeilen}</table></div>' if mitglieder
                   else f'<p class="klein">{T("rollen.leer")}</p>')
        teile += (f'<div style="border-top:1px solid var(--linie);margin-top:12px;padding-top:4px">'
                  f'<h4 style="margin-bottom:2px">{e(r["name"])} <span class="klein">'
                  f'({T("rollen.mitglieder", n=len(mitglieder), max=MITGLIEDER_MAX)})</span></h4>'
                  f'<p class="klein" style="margin:0 0 6px">{T("rollen.darf")} {rechte_kurz(r)}{_rolle_ws_text(r)}</p>{bearbeiten}{tabelle}{einladen}</div>')
    uebergeben = ""
    kandidaten = [k for k in konten if not ist_chef(k) and eingerichtet(k) and not k.get("pw_neu")]
    if chef and kandidaten:
        ziele = "".join(f'<option value="{e(k["id"])}">{e(konto_name(k))} ({e(rolle_text(k.get("rolle")))})</option>'
                        for k in kandidaten)
        meine = "".join(f'<option value="{e(r["id"])}">{e(r["name"])}</option>' for r in rollen)
        uebergeben = (f'<details style="margin-top:14px;border-top:1px solid var(--linie);padding-top:8px">'
                      f'<summary style="cursor:pointer">👑 {T("chef.uebergeben")}</summary>'
                      f'<p class="klein">{T("chef.uebergeben_text")}</p>'
                      f'<form method="post" action="/konto/chef#konten" style="text-align:left">'
                      f'<label>{T("chef.ziel")}</label><select name="ziel" required>{ziele}</select>'
                      f'<label>{T("chef.meine_rolle")}</label><select name="meine_rolle" required>{meine}</select>{pw_feld()}'
                      f'<p><button class="gefahr" onclick="return confirm({e(json.dumps(T("chef.frage")))})">👑 '
                      f'{T("chef.uebergeben")}</button></p></form></details>')
    return (f'<div class="karte" id="konten"><h3 style="margin-top:0">👥 {T("rollen.team")}{hilfe_knopf("konten")}</h3>'
            f'<p>{T("konten.text")}</p>{meldung}{code_box}{"" if bot else "<p class=klein>" + T("telegram.spalte_kein_bot") + "</p>"}{TELEGRAM_JS}'
            f'{teile}{neue_rolle}{uebergeben}</div>')


def seite_konto(zugang=("", False), konten=("", False), neu=None, telegram=("", False), steckbrief=("", False)):
    verwaltung = konten_karte(*konten, neu=neu) if (ist_chef() or darf("konten")) else ""
    inhalt = steckbrief_karte(*steckbrief) + zugang_karte(*zugang) + telegram_eigen_karte(*telegram) + verwaltung
    return seite(T("seite.konto"), inhalt, aktiv="konto")


def konto_verweis():
    """Karte in den Einstellungen: Zugang und Konten stehen auf der eigenen Seite /konto."""
    return (f'<div class="karte" id="zugang"><h3 style="margin-top:0">{T("zugang.titel")}{hilfe_knopf("konten")}</h3>'
            f'<p>{T("konten.verweis_text")}</p><p><a href="/konto"><button type="button">👤 {T("konten.zur_seite")}'
            f'</button></a></p></div>')


def zugang_cli():
    """floraspec.py --zugang-zuruecksetzen: am Rechner, wenn ein Admin sein Passwort vergessen hat."""
    import getpass
    konten_umstellen()
    rollen_umstellen()
    print("Zugang von FloraSpec zurücksetzen (alle Geräte werden abgemeldet).")
    print("Benutzernamen eingeben = neues Passwort für dieses Konto (gibt es ihn nicht und keinen Chef: neues Chef-Konto).")
    print(f"Enter = Chef-Konto entfernen, danach Erstanmeldung admin/admin im Browser (innerhalb von")
    print(f"        {ERST_FENSTER_MIN} Minuten eigene Daten festlegen – wer das tut, ist der neue Chef). Rollen bleiben.")
    benutzer = input("Benutzername (leer = admin/admin): ").strip()
    if not benutzer:
        zugang_zuruecksetzen()
        print(f"Zurückgesetzt. Im Browser mit admin / admin anmelden – innerhalb von {ERST_FENSTER_MIN} Minuten.")
        return
    print(T("pw.regeln", min=PW_MIN, max=PW_MAX))
    pw = getpass.getpass("Passwort: ")
    pw2 = getpass.getpass("Passwort wiederholen: ")
    vorhanden = next((k for k in lade_konten() if k["name"].casefold() == benutzer.casefold()), None)
    try:
        benutzer = zugangsdaten_pruefen(benutzer, pw, pw2, kid=vorhanden["id"] if vorhanden else None)
    except ValueError as e:
        sys.exit(str(e))
    if vorhanden:
        konto_zugang_setzen(vorhanden["id"], benutzer, pw)
        print(f"Neues Passwort gespeichert ({rolle_text(vorhanden.get('rolle'))}).")
    else:
        try:
            kid, _ = konto_anlegen(CHEF, benutzer)
        except ValueError as e:
            sys.exit(f"{e} – vorhandenen Benutzernamen eingeben oder Enter (admin/admin).")
        konto_zugang_setzen(kid, benutzer, pw)
        print("Neues Chef-Konto angelegt.")
    json_schreiben(SITZUNGEN, {})
    print("Anmelden im Browser mit den neuen Daten.")


# Adressen (bausteine/einhaengen.py)
route("GET", "/konto", lambda a: seite_konto(), ALLE)
