# Baustein von FloraSpec: Webserver: Sicherheits-Kopfzeilen und Handler (alle Routen).
# Kein eigenständiges Modul: floraspec.py lädt alle Bausteine der Reihe nach in einen gemeinsamen
# Namensraum (wie früher die eine große Datei). Reihenfolge und Übersicht: bausteine/README.md

# Für jede Antwort: FloraSpec darf nicht in fremde Seiten eingebettet werden (Clickjacking), Formulare und Skripte nur
# von FloraSpec selbst, keine Adressen an fremde Seiten weitergeben (Referer), Dateitypen nicht erraten.
SICHERHEITS_KOPF = (
    ("Content-Security-Policy", "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' "
     "'unsafe-inline'; img-src 'self' data: blob:; connect-src 'self'; object-src 'none'; base-uri 'none'; "
     "form-action 'self'; frame-ancestors 'none'"),
    ("X-Frame-Options", "DENY"),
    ("X-Content-Type-Options", "nosniff"),
    ("Referrer-Policy", "same-origin"),      # nicht no-referrer: dann schickt Firefox „Origin: null“ (CSRF-Schutz lehnt ab)
    ("Cross-Origin-Opener-Policy", "same-origin"),
    ("Cross-Origin-Resource-Policy", "same-origin"),
    ("Permissions-Policy", "camera=(), microphone=(), geolocation=(), payment=(), usb=()"),
)


POST_MAX_BYTES = 1_000_000              # normales Formular
# Seiten mit Datei-Upload (ohne /k/<id>): so viel nehmen sie an. Alle anderen nur POST_MAX_BYTES.
UPLOAD_GRENZEN = {"/tagebuch": 60_000_000, "/konto/steckbrief": 17_000_000, "/hintergrund": 17_000_000, "/logo": 17_000_000,
                  "/module/hochladen": 20_000_000}
_upload_plaetze = threading.BoundedSemaphore(2)


def upload_grenze(pfad):
    return UPLOAD_GRENZEN.get(re.sub(r"^/k/[^/]+(?=/)", "", pfad), POST_MAX_BYTES)


class Handler(BaseHTTPRequestHandler):
    server_version = "FloraSpec"                      # verrät weder Python- noch FloraSpec-Version
    sys_version = ""

    def log_message(self, *a):
        pass

    def end_headers(self):
        for k, v in SICHERHEITS_KOPF:
            self.send_header(k, v)
        super().end_headers()

    timeout = 60                                   # hängende Verbindungen nicht ewig offen halten

    def setup(self):
        super().setup()
        ip = self.client_address[0]
        if ip.startswith("::ffff:") and "." in ip:        # IPv4 über den IPv6-Anschluss → wie gewohnt 192.168.…
            self.client_address = (ip[7:],) + tuple(self.client_address[1:])

    def system_antwort(self, **kw):
        """Antwort auf ein Formular der System-Seite: ohne Kamera-Präfix (die Seite gilt für alle Kameras)."""
        _aktuell.set(None)
        return self.senden(seite_system(**kw))

    def senden(self, inhalt, typ="text/html; charset=utf-8", code=200, kopf=()):
        if isinstance(inhalt, str):
            inhalt = inhalt.encode()
        self.send_response(code)
        for k, v in kopf:
            self.send_header(k, v)
        self.send_header("Content-Type", typ)
        self.send_header("Content-Length", str(len(inhalt)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(inhalt)

    def zip_senden(self, dateiname, gruppen):
        """Schickt ein ZIP direkt beim Packen (ohne Zwischendatei): braucht kaum Arbeitsspeicher und keinen
        Platz auf der Platte – wichtig auf dem Raspberry Pi. gruppen: [(Ordner im ZIP, [(Pfad, Datei|bytes)])]."""
        ersatz = "".join(c if c.isascii() and c.isprintable() and c not in '"\\' else "_" for c in dateiname)
        self.send_response(200)
        self.send_header("Content-Type", "application/zip")
        self.send_header("Content-Disposition",
                         f"attachment; filename=\"{ersatz}\"; filename*=UTF-8''{urllib.parse.quote(dateiname)}")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.close_connection = True              # Ende der Datei = Verbindung zu (Größe steht vorher nicht fest)
        try:
            with zipfile.ZipFile(self.wfile, "w", allowZip64=True) as z:
                for ordner, teile in gruppen:
                    for pfad, quelle in teile:
                        ziel = f"{ordner}/{pfad}" if ordner else pfad
                        art = zipfile.ZIP_STORED if ziel.lower().endswith(".jpg") else zipfile.ZIP_DEFLATED
                        if isinstance(quelle, bytes):
                            z.writestr(ziel, quelle, compress_type=art)
                        else:
                            try:
                                z.write(quelle, ziel, compress_type=art)
                            except FileNotFoundError:
                                pass                    # inzwischen gelöscht
        except (BrokenPipeError, ConnectionResetError):
            melde(f"Download „{dateiname}“ abgebrochen")

    def umleiten(self, ziel, cookie=None):
        """303 ohne Kamera-Präfix (für Login/Abmelden)."""
        self.send_response(303)
        if cookie is not None:
            self.send_header("Set-Cookie", cookie)
        self.send_header("Location", ziel)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def token(self):
        from http.cookies import CookieError, SimpleCookie
        c = SimpleCookie()
        try:
            c.load(self.headers.get("Cookie") or "")
        except CookieError:
            return ""
        m = c.get(SITZUNG_COOKIE)
        return m.value if m else ""

    def tor(self):
        """Nur mit Anmeldung weiter. True = angemeldet (Konto steht dann in _konto); sonst ist die Antwort schon
        verschickt. Wer nur Zugangsdaten festlegen darf (Einmal-Code, neues Passwort nötig), landet immer dort."""
        _konto.set(None)
        erg = sitzung_pruefen(self.token())
        if erg and not erg[1].get("nur_zugang"):
            _konto.set(erg[0])
            return True
        if self.command == "GET":
            if erg or (not admin_da() and einrichtung_aktiv(self.token())):
                self.umleiten("/zugang-einrichten")
            else:
                self.umleiten("/login?weiter=" + urllib.parse.quote(self.path))
        else:
            self.senden(T("zugang.abgelaufen"), "text/plain; charset=utf-8", 401)
        return False

    def oeffentlich_get(self, u):
        """Login und Ersteinrichtung des Zugangs (ohne Anmeldung erreichbar). True = beantwortet."""
        q = urllib.parse.parse_qs(u.query)
        if u.path.startswith("/api/smarthome/"):       # Kurzbefehle: Schlüssel statt Anmeldung
            smarthome_api(self, "GET", u)
            return True
        if u.path.startswith("/marke/") and u.path[7:] in MARKE_DATEIEN:
            daten = (MARKE_ORDNER / u.path[7:]).read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", MARKE_DATEIEN[u.path[7:]])
            self.send_header("Content-Length", str(len(daten)))
            self.send_header("Cache-Control", "public, max-age=86400")
            self.end_headers()
            self.wfile.write(daten)
            return True
        if u.path == "/muster.svg":
            self.send_response(200)
            daten = (BASIS / "muster.svg").read_bytes()
            self.send_header("Content-Type", "image/svg+xml")
            self.send_header("Content-Length", str(len(daten)))
            self.send_header("Cache-Control", "public, max-age=86400")
            self.end_headers()
            self.wfile.write(daten)
            return True
        if u.path == "/demo":
            self.senden(seite_demo())
            return True
        if u.path.startswith("/demo/") and u.path.endswith(".jpg"):
            demo_bild_senden(self, u.path[6:-4])
            return True
        if u.path in ("/floraspec-ca.crt", "/planty-ca.crt"):  # ALT_PLANTY: alte Links
            ca = TLS_ORDNER / "ca.pem"
            if not ca.exists():
                self.senden(T("http.nicht_gefunden"), "text/plain; charset=utf-8", 404)
                return True
            self.senden(ca.read_bytes(), "application/x-x509-ca-cert",
                        kopf=(("Content-Disposition", 'attachment; filename="floraspec-ca.crt"'),))
            return True
        if u.path == "/zertifikat":
            erg = sitzung_pruefen(self.token())
            angemeldet = bool(erg and not erg[1].get("nur_zugang"))
            _konto.set(erg[0] if angemeldet else None)
            self.senden(seite_zertifikat(angemeldet=angemeldet, lokal=am_geraet(self.client_address[0]) and darf("system")))
            return True
        if u.path == "/hilfe":
            self.senden(json.dumps(hilfe_json(q.get("t", [""])[0]), ensure_ascii=False), "application/json; charset=utf-8")
            return True
        if u.path == "/login":
            erg = sitzung_pruefen(self.token())
            if erg and not erg[1].get("nur_zugang"):
                self.umleiten(sicheres_ziel(q.get("weiter", ["/"])[0]))
            elif erg or (not admin_da() and einrichtung_aktiv(self.token())):
                self.umleiten("/zugang-einrichten")
            else:
                self.senden(seite_login(weiter=sicheres_ziel(q.get("weiter", ["/"])[0])))
            return True
        if u.path == "/zugang-einrichten":
            erg = sitzung_pruefen(self.token())
            if erg and erg[1].get("nur_zugang"):
                self.senden(seite_zugang_einrichten(k=erg[0]))
            elif erg:
                self.umleiten("/")
            elif not admin_da() and einrichtung_aktiv(self.token()):
                self.senden(seite_zugang_einrichten())
            else:
                self.umleiten("/login")
            return True
        return False

    def oeffentlich_post(self, pfad, form):
        wert = lambda k: form.get(k, [""])[0]
        ip = self.client_address[0]
        if pfad == "/login":
            weiter = sicheres_ziel(wert("weiter"))
            with pruef_sperre:
                warte = login_wartezeit(ip)
                if warte:
                    return self.senden(seite_login(T("zugang.gesperrt", s=warte), weiter, wert("benutzer")))
                k = anmelden_pruefen(wert("benutzer"), wert("passwort"))
                if not k and not admin_da() and wert("benutzer").strip().lower() == ERST_BENUTZER:
                    return self.erstanmeldung(ip, wert("benutzer").strip(), wert("passwort"))
                if not k:
                    login_fehlschlag(ip)
                    return self.senden(seite_login(T("zugang.falsch"), weiter, wert("benutzer")))
            login_erfolg(ip, k)
            if not k["name"]:           # Zugang von vor Dezember 2026: Namen ab jetzt verschlüsselt merken
                name = wert("benutzer").strip()
                konto_aendern(k["id"], lambda e: (e.update(name=verschluesseln(name)), e.pop("benutzer_hash", None)))
            if k.get("pw_neu"):
                melde(f"Angemeldet von {ip} – Konto {k['id']} muss ein neues Passwort festlegen")
                return self.umleiten("/zugang-einrichten", cookie_text(sitzung_neu(k, False, ip, nur_zugang=True)))
            merken = "merken" in form and darf("angemeldet_bleiben", k)   # sonst jedes Mal neu anmelden
            melde(f"Angemeldet von {ip} ({rolle_text(k.get('rolle'))})" + (" (angemeldet bleiben)" if merken else ""))
            return self.umleiten(weiter, cookie_text(sitzung_neu(k, merken, ip), merken))
        if pfad == "/einloesen":
            with pruef_sperre:
                warte = login_wartezeit(ip)
                if warte:
                    return self.senden(seite_login(code_meldung=T("zugang.gesperrt", s=warte)))
                code = wert("code").strip()
                k = code_einloesen(code) if 12 <= len(code) <= 40 else None
                if not k:
                    login_fehlschlag(ip)
                    return self.senden(seite_login(code_meldung=T("konten.code_falsch")))
            login_erfolg(ip, k)
            melde(f"Einmal-Code eingelöst von {ip} (Konto {k['id']}, {rolle_text(k.get('rolle'))})")
            return self.umleiten("/zugang-einrichten", cookie_text(sitzung_neu(k, False, ip, nur_zugang=True)))
        if pfad == "/zugang-einrichten":
            erg = sitzung_pruefen(self.token())
            if erg and erg[1].get("nur_zugang"):
                k = erg[0]
                try:
                    name = zugangsdaten_pruefen(wert("benutzer"), wert("passwort"), wert("passwort2"), kid=k["id"])
                    if eingerichtet(k) and passwort_pruefen(wert("passwort"), k["hash"]):
                        raise ValueError(T("konten.pw_gleich_alt"))
                except ValueError as e:
                    return self.senden(seite_zugang_einrichten(str(e), wert("benutzer"), k=k))
                konto_zugang_setzen(k["id"], name, wert("passwort"))
                sitzungen_beenden(k["id"])
                k = next(x for x in lade_konten() if x["id"] == k["id"])
                melde(f"Zugangsdaten festgelegt (Konto {k['id']}, {rolle_text(k.get('rolle'))}, von {ip})")
                return self.umleiten("/", cookie_text(sitzung_neu(k, False, ip)))
            if erg:
                return self.umleiten("/")
            if admin_da() or not einrichtung_aktiv(self.token()):
                return self.umleiten("/login")
            try:
                name = zugangsdaten_pruefen(wert("benutzer"), wert("passwort"), wert("passwort2"))
            except ValueError as e:
                return self.senden(seite_zugang_einrichten(str(e), wert("benutzer")))
            kid, _ = konto_anlegen(CHEF, name)
            konto_zugang_setzen(kid, name, wert("passwort"))
            with sitzungs_sperre:
                EINRICHTUNG.update(token="", bis=0.0, ip="")     # admin/admin ist ab jetzt weg
            melde(f"Zugang eingerichtet (von {ip}) – Erstanmeldung admin/admin abgeschaltet")
            benachrichtigen_allgemein(T("zugang.eingerichtet_titel"), T("zugang.eingerichtet_meldung", ip=ip), "zugang")
            k = next(x for x in lade_konten() if x["id"] == kid)
            return self.umleiten("/", cookie_text(sitzung_neu(k, False, ip)))
        return None

    def erstanmeldung(self, ip, benutzer, pw):
        """Anmeldung mit admin/admin, solange kein eigener Zugang existiert."""
        if time.time() > erst_fenster_bis():
            return self.senden(seite_login(T("zugang.erst_abgelaufen", min=ERST_FENSTER_MIN)))
        if not (hmac.compare_digest(benutzer.lower().encode(), ERST_BENUTZER.encode())    # Bytes: Umlaute erlaubt
                and hmac.compare_digest(pw.encode(), ERST_PASSWORT.encode())):
            login_fehlschlag(ip)
            return self.senden(seite_login(T("zugang.falsch"), "/", benutzer))
        if einrichtung_aktiv():
            melde(f"Erstanmeldung von {ip} abgelehnt – Einrichtung läuft schon auf einem anderen Gerät")
            return self.senden(seite_login(T("zugang.erst_belegt", min=EINRICHTUNG_MIN)))
        login_erfolg(ip)
        token = secrets.token_urlsafe(32)
        with sitzungs_sperre:
            EINRICHTUNG.update(token=token_schluessel(token), bis=time.time() + EINRICHTUNG_MIN * 60, ip=ip)
        melde(f"Erstanmeldung mit admin/admin von {ip} – jetzt eigene Zugangsdaten festlegen")
        return self.umleiten("/zugang-einrichten", cookie_text(token))

    def konto_post(self, pfad, form, dateien=()):
        """Eigenes Konto (alle) und Kontenverwaltung (nur Admins) – Seite /konto."""
        ich = _konto.get()
        ip = self.client_address[0]
        wert = lambda k: form.get(k, [""])[0]
        if pfad == "/konto/abmelden_alle":
            weg = sitzungen_beenden(ich["id"], ausser=self.token())
            melde(f"Andere Geräte von Konto {ich['id']} abgemeldet ({weg})")
            return self.senden(seite_konto(zugang=(T("zugang.alle_abgemeldet", n=weg), False)))
        if pfad.startswith("/konto/telegram/"):
            return self.telegram_post(pfad[len("/konto/telegram/"):], form, ich)
        if pfad == "/konto/steckbrief":
            try:
                antwort = steckbrief_post(form, dateien)
                _konto.set(next(x for x in lade_konten() if x["id"] == ich["id"]))
                return self.senden(seite_konto(steckbrief=antwort))
            except ValueError as e:
                return self.senden(seite_konto(steckbrief=(str(e), True)))
        if pfad == "/konto/ansicht":
            try:
                ansicht_setzen(ich["id"], wert("ansicht"))
            except ValueError as e:
                return self.senden(str(e), "text/plain; charset=utf-8", 400)
            melde(f"Konto {ich['id']}: Ansicht {wert('ansicht')}")
            return self.umleiten(sicheres_ziel(wert("weiter")))
        if pfad == "/konto/ntfy":
            try:
                ntfy_setzen(ich["id"], wert("ntfy"))
            except ValueError as e:
                return self.senden(seite_konto(telegram=(str(e), True)))
            melde(f"Konto {ich['id']}: ntfy {'an' if wert('ntfy').strip() else 'aus'}")
            if wert("ntfy").strip():
                ntfy_testen(ich["id"], wert("ntfy").strip())
            return self.senden(seite_konto(telegram=(T("ntfy.gespeichert" if wert("ntfy").strip() else "ntfy.aus_gespeichert"), False)))
        if pfad == "/konto/uebersicht":
            try:
                ub_speichern(wert("anordnung"))
            except ValueError as e:
                return self.senden(str(e), "text/plain; charset=utf-8", 400)
            return self.umleiten(sicheres_ziel(wert("weiter")))
        if pfad not in ("/konto/zugang", "/konto/neu", "/konto/aendern", "/konto/rolle", "/konto/chef"):
            return self.senden(T("http.nicht_gefunden"), "text/plain; charset=utf-8", 404)
        bereich = "zugang" if pfad == "/konto/zugang" else "konten"
        if pfad in ("/konto/rolle", "/konto/chef") and not ist_chef():
            return self.senden(T("http.keine_rechte"), "text/plain; charset=utf-8", 403)
        if pfad in ("/konto/neu", "/konto/aendern") and not (ist_chef() or darf("konten")):
            return self.senden(T("http.keine_rechte"), "text/plain; charset=utf-8", 403)
        try:
            login_bestaetigen(ip, wert("aktuell"))
        except ValueError as e:
            return self.senden(seite_konto(**{bereich: (str(e), True)}))
        if pfad == "/konto/zugang":
            neuer_name, neues_pw, pw2 = wert("benutzer").strip(), wert("passwort"), wert("passwort2")
            try:
                if not (neuer_name or neues_pw or pw2):
                    raise ValueError(T("zugang.nichts_geaendert"))
                if neuer_name:
                    neuer_name = name_pruefen(neuer_name, ich["id"])
                if neues_pw or pw2:
                    if neues_pw != pw2:
                        raise ValueError(T("zugang.fehler_gleich"))
                    fehler = passwort_fehler(neues_pw, neuer_name or ich["name"])
                    if fehler:
                        raise ValueError(T("pw.unsicher") + " " + " · ".join(fehler))
                    if passwort_pruefen(neues_pw, ich["hash"]):
                        raise ValueError(T("konten.pw_gleich_alt"))
            except ValueError as e:
                return self.senden(seite_konto(zugang=(str(e), True)))
            version = konto_zugang_setzen(ich["id"], neuer_name or None, neues_pw or None)
            weg = sitzungen_beenden(ich["id"], ausser=self.token(), version=version)
            _konto.set(next(x for x in lade_konten() if x["id"] == ich["id"]))
            melde(f"Zugang geändert (Konto {ich['id']}: {'Benutzername' if neuer_name else ''}"
                  f"{' und ' if neuer_name and neues_pw else ''}{'Passwort' if neues_pw else ''}) – "
                  f"{weg} andere Sitzung(en) abgemeldet")
            return self.senden(seite_konto(zugang=(T("zugang.geaendert", n=weg), False)))
        if pfad == "/konto/rolle":
            aktion, rechte = wert("aktion"), form.get("recht", [])
            try:
                if aktion == "neu":
                    r = rolle_anlegen(wert("name"), rechte)
                    melde(f"Rolle {r['id']} angelegt ({len(r['rechte'])} Rechte)")
                    text = T("rollen.angelegt", name=r["name"])
                elif aktion == "speichern":
                    rolle_aendern(wert("id"), wert("name"), rechte)
                    melde(f"Rolle {wert('id')} geändert")
                    text = T("rollen.gespeichert", name=wert("name").strip())
                elif aktion == "loeschen":
                    rolle_loeschen(wert("id"))
                    melde(f"Rolle {wert('id')} gelöscht")
                    text = T("rollen.geloescht")
                else:
                    raise ValueError(T("http.ungueltig"))
            except ValueError as e:
                return self.senden(seite_konto(konten=(str(e), True)))
            return self.senden(seite_konto(konten=(text, False)))
        if pfad == "/konto/chef":
            ziel = next((x for x in lade_konten() if x["id"] == wert("ziel")), None)
            try:
                chef_uebergeben(wert("ziel"), wert("meine_rolle"))
            except ValueError as e:
                return self.senden(seite_konto(konten=(str(e), True)))
            melde(f"Chef-Platz von Konto {ich['id']} an Konto {wert('ziel')} übergeben")
            _konto.set(next(x for x in lade_konten() if x["id"] == ich["id"]))
            benachrichtigen_allgemein(T("chef.uebergeben"), T("chef.gemeldet", name=konto_name(ziel)), "zugang")
            return self.senden(seite_konto(konten=(T("chef.erledigt", name=konto_name(ziel)), False)))
        if pfad == "/konto/neu":
            if not rolle_erreichbar(wert("rolle")):
                return self.senden(seite_konto(konten=(T("http.keine_rechte"), True)))
            try:
                kid, code = konto_anlegen(wert("rolle"), wert("bezeichnung"))
            except ValueError as e:
                return self.senden(seite_konto(konten=(str(e), True)))
            melde(f"Konto angelegt ({rolle_text(wert('rolle'))}, {kid}) – Einmal-Code {CODE_GUELTIG_STD} Std. gültig")
            return self.senden(seite_konto(neu=(wert("bezeichnung").strip(), code)))
        k = next((x for x in lade_konten() if x["id"] == wert("id")), None)
        if not k or k["id"] == ich["id"] or ist_chef(k) or not rolle_erreichbar(k.get("rolle")):
            return self.senden(seite_konto(konten=(T("konten.unbekannt"), True)))
        aktion = wert("aktion")
        if aktion == "code":
            code = konto_code_neu(k["id"])
            melde(f"Neuer Einmal-Code für Konto {k['id']} ({CODE_GUELTIG_STD} Std. gültig)")
            return self.senden(seite_konto(neu=(konto_name(k), code)))
        if aktion == "rolle":
            rolle = wert("ziel_rolle")
            if rolle == k.get("rolle"):
                return self.senden(seite_konto(konten=(T("zugang.nichts_geaendert"), False)))
            fehler = (T("http.keine_rechte") if not rolle_erreichbar(rolle)
                      else rolle_platz_fehler(rolle, lade_konten(), ohne=k["id"]))
            if fehler:
                return self.senden(seite_konto(konten=(fehler, True)))
            konto_aendern(k["id"], lambda e: e.update(rolle=rolle))
            sitzungen_beenden(k["id"])              # neue Rechte gelten ab der nächsten Anmeldung
            melde(f"Konto {k['id']} ist jetzt {rolle_text(rolle)}")
            return self.senden(seite_konto(konten=(T("konten.rolle_geaendert", name=konto_name(k),
                                                     rolle=rolle_text(rolle)), False)))
        if aktion == "job":
            job_setzen(k["id"], wert("job"))
            return self.senden(seite_konto(konten=(T("steckbrief.job_gespeichert", name=konto_name(k)), False)))
        if aktion == "loeschen":
            konto_aendern(k["id"], None)
            profilbild_weg(k.get("bild") or "")
            weg = sitzungen_beenden(k["id"])
            melde(f"Konto {k['id']} gelöscht ({weg} Gerät(e) abgemeldet)")
            return self.senden(seite_konto(konten=(T("konten.geloescht", name=konto_name(k)), False)))
        return self.senden(T("http.nicht_gefunden"), "text/plain; charset=utf-8", 404)

    def telegram_post(self, aktion, form, ich):
        """Eigenes Telegram verbinden/prüfen/trennen (alle Konten); für andere Konten und die Auswahl der
        Nachrichten (aktion „einstellen“) nur Admins."""
        wert = lambda k: form.get(k, [""])[0]
        if aktion != "einstellen":
            try:
                if aktion == "link":
                    if not lade_telegram()["bot_name"]:
                        raise ValueError(T("telegram.konto_kein_bot"))
                    telegram_link_neu(ich["id"])
                    return self.senden(seite_konto(telegram=(T("telegram.link_erzeugt"), False)))
                if aktion == "pruefen":
                    telegram_abholen()
                    # nach dem Stand fragen, nicht nach der Rückgabe: der Hintergrund-Thread kann schneller gewesen sein
                    jetzt = next((x for x in lade_konten() if x["id"] == ich["id"]), ich)
                    if konto_telegram(jetzt)["chat"]:
                        return self.senden(seite_konto(telegram=(T("telegram.jetzt_verbunden"), False)))
                    return self.senden(seite_konto(telegram=(T("telegram.noch_nicht"), True)))
                if aktion == "trennen":
                    telegram_konto_aendern(ich["id"], chat=None, chat_name=None)
                    melde(f"Telegram von Konto {ich['id']} getrennt")
                    return self.senden(seite_konto(telegram=(T("telegram.getrennt"), False)))
            except ValueError as e:
                return self.senden(seite_konto(telegram=(str(e), True)))
            return self.senden(T("http.nicht_gefunden"), "text/plain; charset=utf-8", 404)
        k = next((x for x in lade_konten() if x["id"] == wert("id")), None)
        if not k or not (ist_chef() or (darf("konten") and not ist_chef(k) and rolle_erreichbar(k.get("rolle")))):
            return self.senden(T("http.keine_rechte"), "text/plain; charset=utf-8", 403)
        unter = wert("aktion")
        if unter == "link":
            if not lade_telegram()["bot_name"]:
                return self.senden(seite_konto(konten=(T("telegram.konto_kein_bot"), True)))
            telegram_link_neu(k["id"])
            melde(f"Telegram-Verbinden-Link für Konto {k['id']} erzeugt ({TELEGRAM_LINK_TAGE} Tage gültig)")
            return self.senden(seite_konto(konten=(T("telegram.link_erzeugt_fuer", name=konto_name(k)), False)))
        if unter == "trennen":
            telegram_konto_aendern(k["id"], chat=None, chat_name=None)
            melde(f"Telegram von Konto {k['id']} getrennt (durch Konto {ich['id']})")
            return self.senden(seite_konto(konten=(T("telegram.getrennt_fuer", name=konto_name(k)), False)))
        arten = [a for a in ALLE_NACHRICHTEN if a in form.get("art", [])]
        kameras = [i for i in KAMERAS if i in form.get("kamera", [])]
        telegram_konto_aendern(k["id"], arten=arten, arten_stand=NACHRICHTEN_STAND, kameras=None if len(kameras) == len(KAMERAS) else kameras)
        melde(f"Telegram-Nachrichten für Konto {k['id']} geändert ({len(arten)} Arten, "
              f"{'alle Kameras' if len(kameras) == len(KAMERAS) else f'{len(kameras)} Kamera(s)'})")
        return self.senden(seite_konto(konten=(T("telegram.gespeichert_fuer", name=konto_name(k)), False)))

    def klima_antwort(self, form, meldung, fehler=False):
        """Sensor-/Klima-Karten stehen auf der Klima-Seite und in den Einstellungen: dorthin zurück, woher das Formular kam."""
        if form.get("zurueck", [""])[0] == "einstellungen" and darf("einstellungen"):
            return self.senden(seite_einstellungen(("⚠ " if fehler else "") + meldung))
        return self.senden(seite_klima(meldung, fehler))

    def weiter(self, ziel="/"):
        kam = _aktuell.get()
        if kam and ziel.startswith("/") and not ziel.startswith("/k/"):
            ziel = kam.basis + ziel
        self.send_response(303)
        self.send_header("Location", ziel)
        self.end_headers()

    def foto_pfad(self, q):
        f = urllib.parse.parse_qs(q).get("f", [""])[0]
        pfad = (P().fotos / f).resolve()
        if P().fotos.resolve() not in pfad.parents or not pfad.is_file():
            return None
        return pfad

    def kamera_waehlen(self):
        """/k/<id>/rest → Kamera setzen, Pfad ohne Präfix zurückgeben. Sonst None (False = unbekannt)."""
        u = urllib.parse.urlparse(self.path)
        teile = u.path.split("/", 3)
        if len(teile) >= 3 and teile[1] == "k":
            kam = KAMERAS.get(teile[2])
            if not kam:
                return False
            _aktuell.set(kam)
            return "/" + (teile[3] if len(teile) > 3 else "")
        return None

    def erlaubt(self):
        """Schutz vor fremden Webseiten: Eine Seite im Internet darf FloraSpec nicht über den
        Browser fernsteuern (Formular an 127.0.0.1 schicken) und nicht über einen auf
        127.0.0.1 umgebogenen Namen (DNS-Rebinding) lesen."""
        host = (self.headers.get("Host") or "").rsplit(":", 1)[0].strip("[]").lower()
        rechner = socket.gethostname().lower()
        eigene = {"localhost", rechner} | {rechner + e for e in (".local", ".lan", ".home", ".fritz.box",
                                                                ".speedport.ip", ".localdomain", ".home.arpa")}
        try:
            ipaddress.ip_address(host)
        except ValueError:
            if host not in eigene:
                return False
        if self.command == "POST":
            herkunft = self.headers.get("Origin")
            if herkunft and herkunft != f"{'https' if TLS['an'] else 'http'}://{self.headers.get('Host')}":
                return False                       # auch Schema muss passen (kein http://… an die https-Seite)
            herkunft_alt = self.headers.get("Referer")
            if not herkunft and herkunft_alt:       # ältere Browser ohne Origin: dann muss der Referer passen
                r = urllib.parse.urlsplit(herkunft_alt)
                if f"{r.scheme}://{r.netloc}" != f"{'https' if TLS['an'] else 'http'}://{self.headers.get('Host')}":
                    return False
            if (self.headers.get("Sec-Fetch-Site") or "").lower() in ("cross-site", "same-site"):
                return False                       # Formular von einer anderen Seite (auch ohne Origin-Kopf)
        return True

    def do_GET(self):
        _client_ip.set(self.client_address[0])
        _seite_pfad.set(sicheres_ziel(self.path.split("#")[0]))
        if not self.erlaubt():
            return self.senden(T("http.verboten"), "text/plain; charset=utf-8", 403)
        if "%00" in self.path or "\0" in self.path:
            return self.senden(T("http.ungueltig"), "text/plain; charset=utf-8", 400)
        u = urllib.parse.urlparse(self.path)
        try:
            if self.oeffentlich_get(u) or not self.tor():
                return
            if not darf_pfad("GET", u.path):          # Rechte: Tabelle in bausteine/rechte.py
                rest, kamera = pfad_teilen(u.path)
                ziel = u.path[:len(u.path) - len(rest)] + "/" if kamera else "/"
                return self.umleiten(ziel if darf_pfad("GET", ziel) else "/")
            if u.path == "/konto":
                return self.senden(seite_konto())
            if u.path == "/module":
                return self.senden(seite_module())
            if u.path.startswith("/m/"):
                return modul_anfrage(self, "GET", u.path, urllib.parse.parse_qs(u.query))
            if u.path == "/faq":
                return self.senden(seite_faq())
            if u.path == "/bezugsmarke":
                return self.senden(seite_bezugsmarke())
            if u.path == "/anleitungen":
                return self.senden(seite_anleitungen())
            if u.path == "/fehlerbericht":
                return self.senden(seite_fehlerbericht())
            if u.path == "/aenderungen":
                try:
                    nr = int(urllib.parse.parse_qs(u.query).get("seite", ["1"])[0])
                except ValueError:
                    nr = 1
                return self.senden(seite_aenderungen(nr))
            if u.path == "/kalender":
                return self.senden(seite_kalender(urllib.parse.parse_qs(u.query).get("monat", [""])[0]))
            if u.path == "/suche.json":
                return self.senden(json.dumps(suchindex(), ensure_ascii=False), "application/json; charset=utf-8")
            if u.path == "/system":
                return self.senden(seite_system()) if KAMERAS else self.weiter("/einrichten")
            if u.path == "/sensoren":
                return self.senden(seite_sensoren())
            if u.path == "/steckdosen":
                return self.senden(seite_steckdosen())
            if u.path == "/smarthome":
                return self.senden(seite_smarthome())
            if u.path == "/steckdosen/smartlife.json":
                return self.senden(smartlife_status_json(), "application/json; charset=utf-8")
            if u.path == "/geraete":
                return self.senden(seite_geraete(urllib.parse.parse_qs(u.query).get("holen", [""])[0]))
            if u.path in ("/update", "/update/status"):
                if u.path == "/update/status":
                    return self.senden(update_status(), "application/json; charset=utf-8")
                return self.senden(seite_update())
            pfad = self.kamera_waehlen()
            if pfad is False:
                return self.senden(T("http.kamera_unbekannt"), "text/plain; charset=utf-8", 404)
            if pfad is not None and u.path == P().basis:
                # /k/<id> ohne „/“: relative Adressen (Livebild, Testfoto) zeigten sonst ins Leere
                return self.umleiten(P().basis + "/" + (f"?{u.query}" if u.query else ""))
            if pfad is None:
                if u.path == "/":
                    return self.senden(seite_alle())
                if u.path == "/einrichten":
                    return self.senden(seite_einrichten())
                if u.path == "/usb":
                    q = urllib.parse.parse_qs(u.query)
                    return self.senden(seite_usb(kamera_id=q.get("kamera", [""])[0], verwendung=q.get("verwendung", [None])[0]))
                if u.path == "/usb/geraete":
                    return self.senden(usb_geraete_html())
                if u.path == "/display":
                    return self.senden(seite_display())
                if u.path == "/usb/wlan_geraete":
                    return self.senden(kwlan_html())
                if u.path == "/wlan/netze.json":
                    return self.senden(json.dumps(wlan_netze(), ensure_ascii=False), "application/json; charset=utf-8")
                if u.path == "/kamera_verwalten":
                    inhalt = seite_kamera_verwalten(urllib.parse.parse_qs(u.query).get("kamera", [""])[0])
                    if inhalt is None:
                        return self.senden(T("http.kamera_unbekannt"), "text/plain; charset=utf-8", 404)
                    return self.senden(inhalt)
                if u.path.startswith("/profilbild/"):
                    name = u.path[len("/profilbild/"):]
                    if not any(profilbild_name(k) == name for k in lade_konten()) or not name:
                        return self.senden(T("http.nicht_gefunden"), "text/plain; charset=utf-8", 404)
                    daten = (PROFILBILD_ORDNER / name).read_bytes()
                    self.send_response(200)
                    self.send_header("Content-Type", "image/jpeg")
                    self.send_header("Content-Length", str(len(daten)))
                    self.send_header("Cache-Control", "private, max-age=31536000, immutable")
                    self.end_headers()
                    self.wfile.write(daten)
                    return
                if u.path.startswith("/logo/"):
                    d = lade_darstellung()
                    if not d["logo_bild"] or u.path != f"/logo/{d['logo_bild']}":
                        return self.senden(T("http.nicht_gefunden"), "text/plain; charset=utf-8", 404)
                    daten = (HINTERGRUND_ORDNER / d["logo_bild"]).read_bytes()
                    self.send_response(200)
                    self.send_header("Content-Type", "image/png" if d["logo_bild"].endswith(".png") else "image/jpeg")
                    self.send_header("Content-Length", str(len(daten)))
                    self.send_header("Cache-Control", "private, max-age=31536000, immutable")
                    self.end_headers()
                    self.wfile.write(daten)
                    return
                if u.path.startswith("/hintergrund/"):
                    d = lade_darstellung()
                    if not d["bild"] or u.path != f"/hintergrund/{d['bild']}":
                        return self.senden(T("http.nicht_gefunden"), "text/plain; charset=utf-8", 404)
                    daten = (HINTERGRUND_ORDNER / d["bild"]).read_bytes()
                    self.send_response(200)       # Name ändert sich mit jedem neuen Bild → darf zwischengespeichert werden
                    self.send_header("Content-Type", "image/png" if d["bild"].endswith(".png") else "image/jpeg")
                    self.send_header("Content-Length", str(len(daten)))
                    self.send_header("Cache-Control", "private, max-age=31536000, immutable")
                    self.end_headers()
                    self.wfile.write(daten)
                    return
                if u.path.startswith("/p/"):        # Adressen von vor Dezember 2026
                    return self.weiter("/")
                return self.senden(T("http.nicht_gefunden"), "text/plain; charset=utf-8", 404)
            frei = lade_config().get("modus") == "frei"
            if frei and pfad in ("/umhaengen", "/beschneiden", "/einrichten", "/ausrichten", "/tagebuch", "/klima", "/grows", "/foto",
                                 "/overlay", "/grow.zip", "/alle_grows.zip", "/grow.csv", "/daten.csv"):
                return self.weiter("/")
            if pfad == "/":
                return self.senden(seite_start(urllib.parse.parse_qs(u.query).get("tag", [""])[0]))
            if pfad == "/freifoto":
                q = urllib.parse.parse_qs(u.query)
                basis = frei_ordner(lade_config()).resolve()
                datei = (basis / q.get("f", [""])[0]).resolve()
                if (datei.parent.parent != basis or not TAG_ORDNER.fullmatch(datei.parent.name)
                        or not FREI_DATEI.fullmatch(datei.name) or not datei.is_file()):
                    return self.senden(T("http.nicht_gefunden"), "text/plain; charset=utf-8", 404)
                if "klein" in q:
                    puffer = io.BytesIO()
                    with Image.open(datei) as b:
                        b.draft("RGB", (480, 360))
                        b = b.convert("RGB")
                        b.thumbnail((480, 360))
                        b.save(puffer, "JPEG", quality=80)
                    return self.senden(puffer.getvalue(), "image/jpeg")
                return self.senden(datei.read_bytes(), "image/jpeg")
            seiten = {"/einstellungen": seite_einstellungen, "/umhaengen": seite_umhaengen, "/beschneiden": seite_beschneiden,
                      "/einrichten": seite_einrichten, "/ausrichten": seite_ausrichten}
            if pfad in seiten:
                return self.senden(seiten[pfad]())
            if pfad == "/klima":
                return self.senden(seite_klima())
            if pfad == "/profile":
                q = urllib.parse.parse_qs(u.query, keep_blank_values=True)
                b = q.get("bearbeiten")
                return self.senden(seite_profile(bearbeiten=b[0] if b else None, name=q.get("name", [""])[0]))
            if pfad == "/profile/export":
                p = lade_profile().get(urllib.parse.parse_qs(u.query).get("id", [""])[0])
                if not p:
                    return self.senden(T("http.nicht_gefunden"), "text/plain; charset=utf-8", 404)
                return self.senden(profil_export(p), "application/json; charset=utf-8",
                                   kopf=(("Content-Disposition", f'attachment; filename="floraspec-profil-{p["id"]}.json"'),))
            if pfad == "/schaerfe":
                return self.senden(seite_schaerfe())
            if pfad == "/schaerfe.jpg":
                try:
                    daten = livebild(lade_config())
                    wert, hell = schaerfe_messen(daten, schaerfe_bereich(punkte_fuer()))
                except Exception as e:
                    return self.senden(T("http.kamera_weg", fehler=e), "text/plain; charset=utf-8", 502)
                return self.senden(daten, "image/jpeg", kopf=[("X-FloraSpec-Schaerfe", str(wert)),
                                                               ("X-FloraSpec-Helligkeit", str(hell))])
            if pfad == "/fokus/status":
                zustand = dict(AUTOFOKUS.get(P().id, {"laeuft": False, "prozent": 0, "meldung": "", "fehler": False}))
                if not zustand["laeuft"] and not zustand["fehler"]:
                    zustand["wert"] = lade_config().get("fokus_wert")
                return self.senden(json.dumps(zustand), "application/json; charset=utf-8")
            if pfad == "/substrat":
                return self.senden(seite_substrat())
            if pfad == "/anzeige":                  # alte Adresse: Anzeige wird jetzt unter „Tracker einrichten“ markiert
                return self.weiter("/tracker_einrichten")
            if pfad == "/tracker_einrichten":
                if "neu" in urllib.parse.parse_qs(u.query):
                    P().anzeige_bild = None
                return self.senden(seite_tracker_einrichten())
            if pfad == "/tracker.jpg":
                try:
                    daten = tracker_bild_jpeg("neu" in urllib.parse.parse_qs(u.query))
                except Exception as e:
                    return self.senden(T("http.kamera_weg", fehler=e), "text/plain; charset=utf-8", 502)
                return self.senden(daten, "image/jpeg")
            if pfad == "/tagebuch":
                q = urllib.parse.parse_qs(u.query)
                return self.senden(seite_tagebuch(q.get("grow", [""])[0],
                                                  q.get("bearbeiten", [""])[0] if darf("tagebuch") else ""))
            if pfad == "/tagebuch.jpg":
                q = urllib.parse.parse_qs(u.query)
                try:
                    ordner = (tagebuch_ordner(q.get("grow", [""])[0]) / "tagebuch").resolve()
                except ValueError:
                    ordner = None
                datei = (ordner / q.get("f", [""])[0]).resolve() if ordner else None
                if not datei or datei.parent != ordner or not datei.is_file():
                    return self.senden(T("http.nicht_gefunden"), "text/plain; charset=utf-8", 404)
                return self.senden(datei.read_bytes(), "image/jpeg")
            if pfad in ("/foto", "/overlay"):
                datei = self.foto_pfad(u.query)
                if not datei:
                    return self.senden(T("http.nicht_gefunden"), "text/plain; charset=utf-8", 404)
                if pfad == "/foto":
                    return self.senden(datei.read_bytes(), "image/jpeg")
                try:
                    rel = datei.relative_to(P().fotos.resolve()).as_posix()
                    punkte = punkte_fuer(datei_zeit(rel))
                    zeile = next((m for m in lese_messungen() if m["datei"] == rel), None)
                    punkte = punkte_verschieben(punkte, versatz_lesen(zeile.get("versatz")) if zeile else None)
                except ValueError:
                    punkte = punkte_fuer()
                cfg = lade_config()
                bild = overlay(datei, cfg, punkte)
                try:                                # erkannte Bezugsmarke einzeichnen (zeigt, dass sie richtig sitzt)
                    bild = marke_zeichnen_overlay(bild, Image.open(datei).convert("RGB").resize(ANALYSE_GROESSE))
                except Exception as e:
                    melde(f"Bezugsmarke im Overlay fehlgeschlagen: {e!r}")
                return self.senden(bild, "image/jpeg")
            if pfad == "/live.jpg":
                try:
                    bild = livebild(lade_config())
                    if not bild.startswith(b"\xff\xd8"):    # nur JPEG weitergeben – nie beliebige Antworten aus dem Netz
                        raise ValueError("kein JPEG")
                    return self.senden(bild, "image/jpeg")
                except Exception as e:
                    return self.senden(T("http.kamera_weg", fehler=e), "text/plain; charset=utf-8", 502)
            if pfad == "/vorschau.jpg":
                cfg = lade_config()
                q = urllib.parse.parse_qs(u.query)
                if "test" in q:            # Testfoto mit den Werten aus dem Formular (noch nicht gespeichert)
                    cfg.update(bild_werte_lesen(lambda k: q[k][0] if k in q else None, streng=False,
                                                sensor=kamera_info().get("sensor")))
                try:
                    with P().foto_sperre:
                        daten = foto_machen(cfg, 1)[0][1]
                except Exception as e:
                    return self.senden(T("http.kamera_weg", fehler=e), "text/plain; charset=utf-8", 502)
                puffer = io.BytesIO()
                Image.open(io.BytesIO(daten)).convert("RGB").resize(ANALYSE_GROESSE, Image.LANCZOS).save(
                    puffer, "JPEG", quality=85)
                return self.senden(puffer.getvalue(), "image/jpeg")
            if pfad == "/grow.csv":
                name = urllib.parse.parse_qs(u.query).get("name", [""])[0]
                datei = (P().grows / name / "messungen.csv").resolve()
                if P().grows.resolve() not in datei.parents or not datei.is_file():
                    return self.senden(T("http.nicht_gefunden"), "text/plain; charset=utf-8", 404)
                return self.senden(csv_export(datei.parent), "text/csv; charset=utf-8")
            if pfad == "/grows":
                return self.senden(seite_grows())
            if pfad == "/grow.zip":
                name = urllib.parse.parse_qs(u.query).get("name", [""])[0]
                try:
                    teile = zip_teile(name)
                except ValueError:
                    return self.senden(T("http.nicht_gefunden"), "text/plain; charset=utf-8", 404)
                titel = name or lade_config()["grow_name"] or T("grows.laufend_name")
                return self.zip_senden(f"FloraSpec – {lade_config()['name']} – {titel}.zip", [(ordnername(titel), teile)])
            if pfad == "/alle_grows.zip":
                gruppen = [(ordnername(g["name"]), zip_teile("" if g["laufend"] else g["name"])) for g in grows_liste()]
                return self.zip_senden(f"FloraSpec – {lade_config()['name']} – {T('grows.alle_name')}.zip", gruppen)
            if pfad == "/daten.csv":
                return self.senden(csv_export(P().ordner), "text/csv; charset=utf-8")
            self.senden(T("http.nicht_gefunden"), "text/plain; charset=utf-8", 404)
        except Exception as e:
            self.senden(T("http.fehler", fehler=html.escape(str(e))), code=500)

    def do_POST(self):
        _client_ip.set(self.client_address[0])
        _seite_pfad.set("")
        if not self.erlaubt():
            return self.senden(T("http.verboten"), "text/plain; charset=utf-8", 403)
        try:
            self.post()
        except (ConnectionError, ssl.SSLError, TimeoutError):
            self.close_connection = True            # Browser hat die Verbindung abgebrochen – kein Fehler von FloraSpec
        except Exception as e:
            try:
                melde(f"Fehler bei {self.path}: {e}")
                self.senden(T("http.fehler", fehler=e), "text/plain; charset=utf-8", 500)
            except Exception:
                pass

    def post(self):
        roh_pfad = urllib.parse.urlparse(self.path).path
        oeffentlich = roh_pfad in ("/login", "/zugang-einrichten", "/einloesen")
        laenge_text = (self.headers.get("Content-Length") or "0").strip()
        if not re.fullmatch(r"[0-9]{1,12}", laenge_text) or "chunked" in (self.headers.get("Transfer-Encoding") or "").lower():
            # negativ/unsinnig hieße „lesen bis die Verbindung zugeht“ – unbegrenzt Speicher, auch ohne Login
            self.close_connection = True
            return self.senden(T("http.ungueltig"), "text/plain; charset=utf-8", 400)
        laenge = int(laenge_text)
        if roh_pfad.startswith("/api/smarthome/"):           # Kurzbefehle: Schlüssel statt Anmeldung
            if laenge > 10_000:
                self.close_connection = True
                return self.senden(T("http.zu_gross"), "text/plain; charset=utf-8", 413)
            try:
                form = urllib.parse.parse_qs(self.rfile.read(laenge).decode(), max_num_fields=50)
            except (ValueError, UnicodeDecodeError):
                return self.senden(T("http.ungueltig"), "text/plain; charset=utf-8", 400)
            return smarthome_api(self, "POST", urllib.parse.urlparse(self.path), form)
        # erst anmelden und Recht prüfen (Tabelle in bausteine/rechte.py), dann Daten annehmen
        if not oeffentlich and (not self.tor() or not darf_pfad("POST", roh_pfad)):
            if 0 < laenge <= 10_000:
                self.rfile.read(laenge)             # kleine Formulare lesen, damit die Ablehnung sauber ankommt
            self.close_connection = True
            if _konto.get():                        # angemeldet, aber ohne das Recht dafür
                self.senden(T("http.keine_rechte"), "text/plain; charset=utf-8", 403)
            return
        if oeffentlich and laenge > 10_000:
            return self.senden(T("http.zu_gross"), "text/plain; charset=utf-8", 413)
        typ = self.headers.get("Content-Type", "")
        grenze = upload_grenze(roh_pfad) if typ.startswith("multipart/form-data") else POST_MAX_BYTES
        if laenge > max(grenze, 60_000_000):
            self.close_connection = True
            return self.senden(T("http.zu_gross"), "text/plain; charset=utf-8", 413)
        if laenge > grenze:                     # große Mengen nur als Datei-Upload auf den Seiten dafür
            rest = laenge                       # in Stücken lesen und verwerfen, damit die Ablehnung sauber ankommt
            while rest > 0:
                stueck = self.rfile.read(min(rest, 65536))
                if not stueck:
                    break
                rest -= len(stueck)
            self.close_connection = True
            return self.senden(T("http.zu_gross"), "text/plain; charset=utf-8", 413)
        gross = laenge > POST_MAX_BYTES
        if gross and not _upload_plaetze.acquire(timeout=30):       # sonst füllen gleichzeitige Uploads den Speicher
            self.close_connection = True
            return self.senden(T("http.zu_gross"), "text/plain; charset=utf-8", 503)
        try:
            self.post_lesen(roh_pfad, typ, laenge, oeffentlich)
        finally:
            if gross:
                _upload_plaetze.release()

    def post_lesen(self, roh_pfad, typ, laenge, oeffentlich):
        """Daten eines geprüften POST lesen und an die Seite weitergeben."""
        roh = self.rfile.read(laenge)
        dateien = []
        if typ.startswith("multipart/form-data"):
            try:
                form, dateien = multipart_lesen(typ, roh)
            except ValueError:
                return self.senden(T("http.ungueltig"), "text/plain; charset=utf-8", 400)
            del roh
        else:
            try:
                form = urllib.parse.parse_qs(roh.decode(), max_num_fields=5000)
            except (ValueError, UnicodeDecodeError):
                return self.senden(T("http.zu_gross"), "text/plain; charset=utf-8", 413)
        wert = lambda k: form.get(k, [""])[0].strip()
        if oeffentlich:
            return self.oeffentlich_post(roh_pfad, form)
        if roh_pfad == "/abmelden" or re.fullmatch(r"/k/[^/]+/abmelden", roh_pfad):
            with sitzungs_sperre:
                d = json_lesen(SITZUNGEN, {})
                d.pop(token_schluessel(self.token()), None)
                json_schreiben(SITZUNGEN, d)
            melde("Abgemeldet")
            return self.umleiten("/login", cookie_text(""))
        if roh_pfad.startswith("/konto/"):
            return self.konto_post(roh_pfad, form, dateien)
        if roh_pfad == "/zertifikat/eintragen":
            if not am_geraet(self.client_address[0]):
                return self.senden(seite_zertifikat(T("zert.nur_hier"), True, True, False))
            ok, text = zertifikat_eintragen_lokal()
            return self.senden(seite_zertifikat(text, not ok, True, True))
        if roh_pfad.startswith("/kalender/"):
            return kalender_post(self, roh_pfad, form)
        if roh_pfad.startswith("/module/"):
            return module_post(self, roh_pfad, form, dateien)
        if roh_pfad.startswith("/m/"):
            return modul_anfrage(self, "POST", roh_pfad, urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query),
                                 form, dateien)
        pfad = self.kamera_waehlen()
        if pfad is False:
            return self.senden(T("http.kamera_unbekannt"), "text/plain; charset=utf-8", 404)
        if pfad is None and roh_pfad in SYSTEM_POSTS and KAMERAS:
            _aktuell.set(next(iter(KAMERAS.values())))      # Einstellungen für alle: irgendeine Kamera als Rahmen
            pfad = roh_pfad
        if pfad is None:
            if self.path == "/sprache":
                try:
                    sprache_setzen(wert("sprache"))
                    melde(f"Sprache: {wert('sprache')}")
                except ValueError:
                    return self.senden(T("http.nicht_gefunden"), "text/plain; charset=utf-8", 404)
                return self.senden("ok", "text/plain")
            if self.path == "/ort":
                try:
                    antwort = {"treffer": ort_suchen(wert("q")[:100]) if wert("q") else []}
                except ValueError as e:
                    antwort = {"fehler": str(e)}
                return self.senden(json.dumps(antwort), "application/json; charset=utf-8")
            if roh_pfad.startswith("/display/"):
                return display_post(self, roh_pfad, form)
            if roh_pfad.startswith("/steckdosen/"):
                return steckdosen_post(self, roh_pfad, form)
            if roh_pfad.startswith("/smarthome/"):
                return smarthome_post(self, roh_pfad, form)
            if roh_pfad == "/usb/pruefen":
                try:
                    with flash_sperre:
                        if FLASH["laeuft"]:
                            raise ValueError(T("usb.laeuft_schon"))
                        FLASH.update(ergebnis=None, fehler="", log=[], schritt="", prozent=0)
                    usb_pruefen(wert("port"))
                    return self.weiter("/usb")
                except (ValueError, RuntimeError) as e:
                    return self.senden(seite_usb(str(e), fehler=True))
            if roh_pfad == "/usb/einbinden":
                try:
                    usb_einbinden(form, self.client_address[0])
                    return self.weiter("/usb")
                except ValueError as e:
                    return self.senden(seite_usb(str(e), fehler=True))
            if roh_pfad == "/usb/wlan_waehlen":
                try:
                    kwlan_waehlen(wert("ip"))
                    return self.weiter("/usb")
                except ValueError as e:
                    return self.senden(seite_usb(str(e), fehler=True))
            if roh_pfad == "/usb/wlan_einbinden":
                try:
                    kwlan_einbinden(form, self.client_address[0])
                    return self.weiter("/usb")
                except ValueError as e:
                    return self.senden(seite_usb(str(e), fehler=True))
            if roh_pfad == "/update/suchen":
                with update_sperre:
                    laeuft = UPDATE["laeuft"]
                if laeuft:
                    return self.senden(seite_update())
                try:
                    update_suchen()
                except ValueError as e:
                    with update_sperre:
                        UPDATE["info"] = None
                    return self.senden(seite_update(str(e), fehler=True))
                return self.senden(seite_update())
            if roh_pfad == "/sicherung.zip":
                # enthält Schlüssel und verschlüsselte Passwörter (WLAN, Kameras) – nur mit dem FloraSpec-Passwort
                try:
                    login_bestaetigen(self.client_address[0], wert("login_passwort"))
                except ValueError as e:
                    return self.senden(seite_update(str(e), fehler=True))
                komplett = wert("komplett") == "1"
                melde(f"Sicherung heruntergeladen{' (komplett)' if komplett else ''}")
                return self.zip_senden(sicherung_name(komplett), [("", sicherung_teile(komplett))])
            if roh_pfad == "/update/installieren":
                try:
                    update_starten(form, self.client_address[0])
                except ValueError as e:
                    return self.senden(seite_update(str(e), fehler=True))
                return self.senden(seite_update())
            if roh_pfad == "/werksreset":
                ip = self.client_address[0]
                zurueck = urllib.parse.urlparse(self.headers.get("Referer") or "").path
                m = re.fullmatch(r"/k/([^/]+)/einstellungen", zurueck)
                if m and m.group(1) in KAMERAS:
                    _aktuell.set(KAMERAS[m.group(1)])
                elif KAMERAS:
                    _aktuell.set(next(iter(KAMERAS.values())))
                try:
                    if not am_geraet(ip):
                        raise ValueError(T("reset.nur_am_geraet", port=web_config()["web_port"]))
                    if "verstanden" not in form:
                        raise ValueError(T("reset.verstanden_fehlt"))
                    if login_wartezeit(ip):
                        raise ValueError(T("zugang.gesperrt", s=login_wartezeit(ip)))
                    k = anmelden_pruefen(form.get("benutzer", [""])[0], form.get("passwort", [""])[0])
                    if not k or k["id"] != _konto.get()["id"]:
                        login_fehlschlag(ip)
                        raise ValueError(T("zugang.falsch"))
                except ValueError as e:
                    if not KAMERAS:
                        return self.senden(T("http.verboten") + " " + str(e), "text/plain; charset=utf-8", 403)
                    return self.system_antwort(reset=str(e))
                mit = "tagesfotos" in form
                melde(f"WERKSRESET von {ip} gestartet{' (mit Tagesfotos)' if mit else ''}")

                def ausfuehren():
                    time.sleep(1.5)                 # Antwort erst noch ausliefern
                    for k in KAMERAS.values():      # laufende Fotos abwarten, danach schreibt keine Kamera mehr
                        k.foto_sperre.acquire(timeout=60)
                    werksreset_ausfuehren(mit)
                    # direkt neu starten – ohne melde(), das würde daten/ sofort wieder anlegen
                    neu_ausfuehren()
                threading.Thread(target=ausfuehren, daemon=True, name="werksreset").start()
                self.senden(seite(T("reset.titel"), f'<div class="karte" style="max-width:520px;margin:30px auto">'
                                  f'<h2 style="margin-top:0">🧨 {T("reset.laeuft")}</h2><p>{T("reset.laeuft_text")}</p></div>'
                                  '<script>setTimeout(function(){location.href="/login"},8000)</script>',
                                  hinweise=False, oeffentlich=True), kopf=[("Set-Cookie", cookie_text(""))])
                return
            if roh_pfad == "/wlan":
                zurueck = form.get("zurueck", [""])[0]
                try:
                    ergebnis = (wlan_speichern(form, self.client_address[0]), False)
                except ValueError as e:
                    ergebnis = (str(e), True)
                if zurueck == "/system" or re.fullmatch(r"/k/([^/]+)/einstellungen", zurueck):
                    return self.system_antwort(wlan=ergebnis)
                return self.senden(seite_usb(wlan=ergebnis))
            if roh_pfad == "/verbund":
                try:
                    return self.system_antwort(verbund=(verbund_speichern(form), False))
                except ValueError as e:
                    return self.system_antwort(verbund=(str(e), True))
            if roh_pfad == "/floraspec_dienst":
                aktion = wert("aktion")
                try:
                    if aktion not in ("beenden", "neustart"):
                        raise ValueError(T("http.nicht_gefunden"))
                    login_bestaetigen(self.client_address[0], wert("login_passwort"))
                except ValueError as e:
                    return self.system_antwort(dienst=str(e))
                if aktion == "beenden":
                    melde(f"FloraSpec wird von {self.client_address[0]} über die Weboberfläche beendet")
                    inhalt = (f'<h2 style="margin-top:0">⏹ {T("dienst.beendet")}</h2><p>{T("dienst.beendet_text")}</p>'
                              f'<p><b>{html.escape(wieder_starten_text())}</b></p>')
                else:
                    melde(f"FloraSpec wird von {self.client_address[0]} über die Weboberfläche neu gestartet")
                    inhalt = (f'<h2 style="margin-top:0">🔁 {T("dienst.startet_neu")}</h2><p>{T("dienst.startet_neu_text")}</p>'
                              '<script>setTimeout(function(){setInterval(function(){fetch("/login",{cache:"no-store"})'
                              '.then(function(r){if(r.ok)location.href="/system#dienst"}).catch(function(){})},2000)},4000)</script>')
                self.senden(seite(T("dienst.titel"), f'<div class="karte" style="max-width:560px;margin:30px auto">{inhalt}</div>',
                                  hinweise=False, oeffentlich=True))
                threading.Thread(target=dienst_ausfuehren, args=(aktion,), daemon=True, name="dienst").start()
                return
            if roh_pfad == "/kamera_zuordnen":
                quelle = wert("quelle")
                try:
                    ziel = kamera_zuordnen(quelle, wert("ziel"), name=wert("name"), ip=self.client_address[0],
                                           passwort=wert("login_passwort"), entfernen=wert("entfernen") == "1")
                except ValueError as e:
                    seite_ = seite_kamera_verwalten(quelle if quelle in KAMERAS else wert("ziel"), str(e), True)
                    return self.senden(seite_ or str(e), code=200 if seite_ else 404)
                kam = KAMERAS[ziel]
                c = mit_kamera(kam, lade_config)
                if c.get("modus", "pflanzen") == "pflanzen" and not c["grow_laeuft"]:
                    return self.weiter(kam.basis + "/einrichten")
                if pause_info_von(kam):
                    return self.weiter(kam.basis + "/umhaengen")
                return self.weiter(kam.basis + "/")
            if roh_pfad in ("/geraete/ina", "/geraete/leeren"):
                try:
                    kam, text = (ina_speichern if roh_pfad == "/geraete/ina" else fehler_leeren)(form)
                    return self.senden(seite_geraete(holen=kam.id, meldung=text, zeige=kam.id))
                except ValueError as e:
                    return self.senden(seite_geraete(meldung=str(e), fehler=True, zeige=wert("kamera")))
            if roh_pfad == "/kamera_loeschen":
                kid = wert("kamera")
                try:
                    kamera_loeschen(kid, ip=self.client_address[0], passwort=wert("login_passwort"),
                                    grow_verwerfen=wert("grow_verwerfen") == "1")
                except ValueError as e:
                    seite_ = seite_kamera_verwalten(kid, str(e), True)
                    return self.senden(seite_ or str(e), code=200 if seite_ else 404)
                return self.weiter("/system#kameraliste" if KAMERAS else "/einrichten")
            if roh_pfad == "/usb/fertig":
                with flash_sperre:
                    if not FLASH["laeuft"]:
                        FLASH.update(ergebnis=None, fehler="", log=[], schritt="", prozent=0)
                return self.weiter("/usb")
            if self.path == "/einrichten":
                try:
                    kam = kamera_anlegen(form)
                    return self.weiter(kam.basis + ("/ausrichten" if "ohne_kamera" not in form else "/"))
                except ValueError as e:
                    return self.senden(seite_einrichten(T("meldung.korrigieren", fehler=e), form))
            return self.senden(T("http.nicht_gefunden"), "text/plain; charset=utf-8", 404)
        cfg = lade_config()
        if cfg.get("modus") == "frei" and pfad not in (
                "/einstellungen", "/modus", "/telegram", "/speicher", "/kamera_vertrauen", "/puffer", "/tracker", "/jetzt",
                "/tracker_einrichten", "/substrat",
                "/klima/sensornamen", "/klima/boden", "/klima/sensor",    # Sensor-Karten stehen auch in den Freecam-Einstellungen
                "/netzwerk", "/hintergrund", "/logo", "/fokus"):
            return self.senden(T("http.nicht_gefunden"), "text/plain; charset=utf-8", 404)
        if pfad == "/tracker":
            try:
                return self.senden(seite_frei("", tracker_post(form)))
            except ValueError as e:
                return self.senden(seite_frei("", str(e), True))
        if pfad == "/modus":
            try:
                modus_setzen(wert("modus"))
            except ValueError as e:
                return self.senden(seite_einstellungen(str(e)))
            return self.weiter({"frei": "/", "tracker": "/tracker_einrichten"}.get(wert("modus"), "/einrichten"))
        if pfad == "/tauschen":
            umhaengen_starten(tausch=True)
            return self.umleiten(f"/usb?kamera={urllib.parse.quote(P().id)}")
        if pfad == "/jetzt":
            if cfg.get("modus") == "frei":          # Freecam/Tracker: ein Foto außer der Reihe (Tracker zählt gleich)
                try:
                    frei_foto()
                except Exception as e:
                    melde(f"Fehler beim Foto: {e}")
                return self.weiter("/")
            if cfg["grow_laeuft"] and not pause_info():
                try:
                    eine_runde()
                except Exception as e:
                    melde(f"Fehler beim Foto: {e}")
            return self.weiter("/")
        if pfad == "/werten":
            if wert("zeit"):
                foto_werten(wert("zeit"), wert("werten") == "1")
            return self.weiter("/")
        if pfad == "/tagebuch":
            try:
                grow, eid = tagebuch_speichern(form, dateien)
                return self.weiter(f"/tagebuch?grow={urllib.parse.quote(grow)}#e-{eid}")
            except ValueError as e:
                return self.senden(seite_tagebuch(wert("grow"), wert("id"), T("meldung.korrigieren", fehler=e), form))
        if pfad == "/klima":
            try:
                klima_eintragen(wert("temp"), wert("rlf"), wert("pflanze") or 0, wert("zeit") or None)
            except ValueError as e:
                return self.senden(seite_klima(str(e), True))
            return self.weiter("/klima")
        if pfad == "/fokus":
            meldung, fehler, als_json = fokus_post(form)
            if als_json:
                return self.senden(json.dumps({"ok": not fehler, "meldung": meldung}), "application/json; charset=utf-8",
                                   400 if fehler else 200)
            return self.senden(seite_schaerfe(meldung, fehler))
        if pfad == "/kamera_update":
            try:
                kamera_update_starten(form, _client_ip.get())
            except ValueError as e:
                return self.senden(seite_einstellungen(kfw=(str(e), True)))
            return self.weiter("/einstellungen#firmware")
        if pfad == "/puffer":
            return self.senden(seite_einstellungen(puffer=puffer_post(form)))
        if pfad == "/brand":
            cfg = lade_config()
            cfg["brand_an"] = "brand_an" in form
            speichere_config(cfg)
            P().brand_wecken.set()
            melde(f"Rauch-/Flammenprüfung {'an' if cfg['brand_an'] else 'aus'}")
            return self.system_antwort(meldungen={("brand", P().id): (T("brand.an_ok") if cfg["brand_an"] else T("brand.aus_ok"), False)})
        if pfad == "/warnungen":
            try:
                cfg.update(formular_lesen(form, cfg, ("warnungen",), kamera_id=P().id))
            except ValueError as e:
                return self.system_antwort(meldungen={("warnungen", P().id): (T("meldung.nicht_gespeichert", fehler=e), True)})
            speichere_config(cfg)
            melde("Warnungen gespeichert")
            return self.system_antwort(meldungen={("warnungen", P().id): (T("meldung.gespeichert"), False)})
        if pfad == "/substrat":
            try:
                return self.senden(seite_substrat(substrat_post(form)))
            except ValueError as e:
                return self.senden(seite_substrat(str(e), True))
        if pfad == "/tracker_einrichten":
            try:
                meldung, neu, erg = tracker_einrichten_post(form)
            except (KameraFehler, ValueError) as e:
                return self.senden(seite_tracker_einrichten(str(e), True))   # Formular kann kaputt sein: gespeicherte Werte
            except Exception as e:
                return self.senden(seite_tracker_einrichten(T("http.kamera_weg", fehler=e), True))
            return self.senden(seite_tracker_einrichten(meldung, False, neu, erg))
        if pfad == "/klima/loeschen":
            klima_loeschen(wert("id"))
            return self.weiter("/klima")
        if pfad == "/profile/speichern":
            entwurf = None
            try:
                entwurf = profil_aus_formular(form)
                p = profil_speichern(entwurf)
            except ValueError as e:
                return self.senden(seite_profile(str(e), True, entwurf))
            return self.senden(seite_profile(T("pp.gespeichert", name=p["name"])))
        if pfad == "/profile/import":
            try:
                p = profil_importieren(dateien)
            except ValueError as e:
                return self.senden(seite_profile(str(e), True))
            return self.senden(seite_profile(T("pp.importiert", name=p["name"])))
        if pfad == "/profile/loeschen":
            profil_loeschen(wert("id"))
            return self.weiter("/profile")
        if pfad == "/klima/boden":
            try:
                meldung = boden_post(form)
            except ValueError as e:
                return self.klima_antwort(form, str(e), True)
            return self.klima_antwort(form, meldung)
        if pfad == "/klima/sensornamen":
            try:
                meldung = sensor_namen_post(form)
            except ValueError as e:
                return self.klima_antwort(form, str(e), True)
            return self.klima_antwort(form, meldung)
        if pfad == "/klima/sensor":
            try:
                meldung = sensor_post(form)
            except ValueError as e:
                return self.klima_antwort(form, str(e), True)
            return self.klima_antwort(form, meldung)
        if pfad == "/klima/einstellung":
            try:
                klima_einstellung_speichern(form)
            except ValueError as e:
                return self.klima_antwort(form, str(e), True)
            if wert("zurueck") == "einstellungen":
                return self.klima_antwort(form, T("meldung.gespeichert"))
            return self.weiter("/klima")
        if pfad == "/tagebuch/loeschen":
            try:
                tagebuch_loeschen(wert("grow"), wert("id"))
            except ValueError:
                pass
            return self.weiter(f"/tagebuch?grow={urllib.parse.quote(wert('grow'))}")
        if pfad == "/tagebuch/merken":
            try:
                tagebuch_merken(wert("grow"), wert("id"), wert("merken") == "1")
            except ValueError:
                pass
            return self.weiter("/tagebuch")
        if pfad == "/warnung/ok":
            if wert("id").isdigit():
                warnungen_erledigen(None, "gesehen", int(wert("id")))
            return self.weiter("/")
        if pfad == "/umhaengen/start":
            umhaengen_starten()
            return self.weiter("/umhaengen")
        if pfad == "/umhaengen/abbrechen":
            umhaengen_abbrechen()
            return self.weiter("/")
        if pfad == "/beschneiden/start":
            beschnitt_starten()
            return self.weiter("/beschneiden")
        if pfad == "/beschneiden/fertig":
            beschnitt_fertig(wert("notiz"))
            return self.weiter("/beschneiden")
        if pfad == "/beschneiden/abbrechen":
            beschnitt_abbrechen()
            return self.weiter("/")
        if pfad == "/beschneiden/pruefen":
            if not beschnitt_pruefen(wert("id")):
                return self.senden(seite_beschneiden(T("beschnitt.noch_keine_fotos")))
            return self.weiter("/beschneiden")
        if pfad == "/beschneiden/loeschen":
            beschnitt_loeschen(wert("id"))
            return self.weiter("/beschneiden")
        if pfad == "/beschneiden/nachtragen":
            try:
                beschnitt_nachtragen(wert("start"), wert("ende"), wert("notiz"))
            except ValueError as e:
                return self.senden(seite_beschneiden(str(e)))
            return self.weiter("/beschneiden")
        if pfad == "/einrichten" and ansicht_einfach():
            try:
                ziel = einfach_einrichten(form)
            except ValueError as e:
                return self.senden(seite_einrichten_einfach(T("meldung.korrigieren", fehler=e), form))
            return self.umleiten(ziel) if ziel.startswith("/konto") else self.weiter(ziel)
        if pfad == "/einrichten":
            try:
                grow_einrichten(form)
                return self.weiter("/ausrichten")
            except ValueError as e:
                return self.senden(seite_einrichten(T("meldung.korrigieren", fehler=e), form))
        if pfad == "/ausrichten":
            try:
                ausrichten_speichern(form)
                return self.weiter("/")
            except ValueError as e:
                return self.senden(seite_ausrichten(str(e)))
        if pfad == "/fortsetzen":
            try:
                grow_fortsetzen(wert("name"))
                P().jetzt_foto.set()
                return self.senden(seite_grows(T("meldung.fortgesetzt", name=wert("name"))))
            except Exception as e:
                return self.senden(seite_grows(T("meldung.nicht_ausgefuehrt", fehler=e), fehler=True))
        if pfad == "/grow_loeschen":
            try:
                groesse = grow_loeschen(wert("name"))
                return self.senden(seite_grows(T("grows.geloescht", name=wert("name"), groesse=platz_text(groesse))))
            except Exception as e:
                return self.senden(seite_grows(T("meldung.nicht_ausgefuehrt", fehler=e), fehler=True))
        if pfad == "/netzwerk":
            neu = "0.0.0.0" if "wlan" in form else "127.0.0.1"
            if neu == web_config()["web_adresse"]:
                return self.system_antwort(netz=T("netz.unveraendert"))
            with config_sperre:
                roh = lade_gesamt()
                roh["web_adresse"] = neu
                speichere_gesamt(roh)
            melde(f"Zugriff im WLAN {'eingeschaltet' if neu == '0.0.0.0' else 'ausgeschaltet'} (web_adresse {neu})")
            self.senden(seite(T("netz.titel"), f'<div class="karte"><p><b>{T("netz.neustart")}</b></p></div>'
                              f'<script>setTimeout(function(){{location.href="/system#netz"}},5000)</script>'))
            threading.Timer(1.0, neu_starten).start()
            return
        if pfad == "/abschliessen":
            grow_abschliessen(wert("name"))
            return self.weiter("/einrichten")
        if pfad == "/telegram":
            try:
                antwort = (telegram_formular(form), False)
            except ValueError as e:
                antwort = (str(e), True)
            return self.system_antwort(telegram=antwort)
        if pfad == "/kamera_vertrauen":
            # Mit gespeichertem Passwort nur gegen erneute Eingabe: sonst könnte man eine fremde Adresse eintragen,
            # deren Zertifikat „vertrauen“ und so das gespeicherte Kamera-Passwort an fremde Geräte schicken
            pw = wert("kamera_passwort")
            if cfg.get("kamera_passwort") and not pw:
                return self.senden(seite_einstellungen("⚠ " + T("kamera.vertrauen_passwort")))
            if pw:
                if not re.fullmatch(r"[!-~]{1,100}", pw):
                    return self.senden(seite_einstellungen("⚠ " + T("fehler.kamera_passwort")))
                cfg["kamera_passwort"] = pw
            cfg["kamera_zertifikat"] = ""
            speichere_config(cfg)
            zustand("zertifikat_fremd", "")
            warnungen_erledigen(lambda w: w["art"] == "zertifikat", "neuem Zertifikat vertraut")
            melde("Kamera-Zertifikat zurückgesetzt – das nächste wird gemerkt")
            P().jetzt_foto.set()
            return self.senden(seite_einstellungen(T("kamera.vertrauen_ok")))
        if pfad == "/hintergrund":
            try:
                antwort = (hintergrund_speichern(form, dateien), False)
            except ValueError as e:
                antwort = (str(e), True)
            return self.system_antwort(hintergrund=antwort)
        if pfad == "/logo":
            try:
                antwort = (logo_speichern(form, dateien), False)
            except ValueError as e:
                antwort = (str(e), True)
            return self.system_antwort(logo=antwort)
        if pfad == "/speicher":
            try:
                antwort = (speicher_formular(form), False)
            except ValueError as e:
                antwort = (str(e), True)
            return self.system_antwort(speicher=antwort)
        if pfad == "/messbilder_loeschen":
            tage = {"0": 0, "1": 1, "7": 7}.get(wert("behalten"))
            if tage is None:
                return self.senden(T("http.nicht_gefunden"), "text/plain; charset=utf-8", 404)
            n, groesse = messbilder_loeschen(tage)
            return self.senden(seite_einstellungen(T("messbilder.geloescht", n=n, groesse=platz_text(groesse))))
        if pfad == "/neuberechnen":
            if not neu_messen_starten():
                return self.senden(seite_einstellungen(T("meldung.neu_messen_laeuft")))
            return self.senden(seite_einstellungen(T("meldung.neu_messen_gestartet")))
        if pfad == "/standard":
            n, sicherung = alles_auf_standard()
            if not n:
                return self.umleiten(P().basis + "/einstellungen#standard")
            P().nur_planen = True
            P().jetzt_foto.set()
            return self.senden(seite_einstellungen(standard=T("standard.erledigt", n=n, datei=sicherung.name)))
        if pfad == "/einstellungen":
            try:
                # nur sichtbare Abschnitte lesen: in der einfachen Ansicht fehlen die erweiterten Felder im Formular
                if cfg.get("modus") == "frei":
                    cfg.update(formular_lesen(form, cfg, abschnitte_sichtbar(("kamera", "belichtung")), kamera_id=P().id))
                    if thema_sichtbar("frei"):
                        cfg.update(frei_lesen(form, cfg, P().id))
                else:
                    cfg.update(formular_lesen(form, cfg, abschnitte_sichtbar(EINSTELLUNGEN), kamera_id=P().id))
            except ValueError as e:
                return self.senden(seite_einstellungen(T("meldung.nicht_gespeichert", fehler=e), form))
            speichere_config(cfg)
            P().nur_planen = True   # Aufnahmeplan sofort neu berechnen, ohne Foto
            P().jetzt_foto.set()
            melde("Einstellungen gespeichert")
            return self.senden(seite_einstellungen(T("meldung.gespeichert")))
        self.senden(T("http.nicht_gefunden"), "text/plain; charset=utf-8", 404)
