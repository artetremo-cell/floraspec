# Baustein von Planty healthcare: Konten (Admin/Wächter), Profile, Erstanmeldung, Konto-Seiten.
# Kein eigenständiges Modul: planty.py lädt alle Bausteine der Reihe nach in einen gemeinsamen
# Namensraum (wie früher die eine große Datei). Reihenfolge und Übersicht: bausteine/README.md

# ---- Konten: Admins dürfen alles, Wächter nur ansehen (Bilder und Infos zu Kameras, Pflanzen, Grows).
# Neue Konten legt ein Admin an; die Person bekommt einen Einmal-Code (24 Std., nur einmal gültig) und legt
# damit selbst Benutzernamen und Passwort fest. Benutzernamen liegen verschlüsselt, Passwörter nur als Hash.
ROLLEN = ("admin", "waechter")
# Profil (bei der Ersteinrichtung gewählt, in den Einstellungen änderbar): wie viele Konten es geben darf.
# None = unbegrenzt
PROFILE = {"einzel": {"admin": 1, "waechter": 0},
           "waechter": {"admin": 1, "waechter": 3},
           "mega": {"admin": 10, "waechter": None}}


def profil_passend(konten):
    """Kleinstes Profil, in das die vorhandenen Konten passen (für Installationen von vor den Profilen)."""
    for name, grenzen in PROFILE.items():
        if all(grenzen[r] is None or sum(1 for k in konten if k.get("rolle") == r) <= grenzen[r] for r in ROLLEN):
            return name
    return "mega"


def lade_profil():
    roh = lade_gesamt()
    p = roh.get("profil")
    return p if p in PROFILE else profil_passend(konten_roh(roh))


def profil_text(p):
    return T(f"profil.{p}") if p in PROFILE else p


def profil_fehler(profil, konten, dazu=None):
    """Fehlertext, wenn die Konten (plus ein weiteres mit Rolle dazu) nicht ins Profil passen, sonst ""."""
    grenzen = PROFILE[profil]
    for r in ROLLEN:
        n = sum(1 for k in konten if k.get("rolle") == r) + (1 if dazu == r else 0)
        if grenzen[r] is not None and n > grenzen[r]:
            if grenzen[r] == 0:
                return T("profil.keine_waechter", profil=profil_text(profil))
            return T("profil.zu_viele", profil=profil_text(profil), rolle=rolle_text(r), n=grenzen[r])
    return ""


def profil_setzen(profil):
    if profil not in PROFILE:
        raise ValueError(T("profil.fehlt"))
    with config_sperre:
        roh = lade_gesamt()
        fehler = profil_fehler(profil, konten_roh(roh))
        if fehler:
            raise ValueError(fehler + " " + T("profil.erst_loeschen"))
        roh["profil"] = profil
        speichere_gesamt(roh)


def profil_auswahl(aktuell=""):
    """Radioknöpfe mit kurzer Beschreibung (Ersteinrichtung und Einstellungen)."""
    return "".join(
        f'<label style="display:block;border:1px solid var(--linie);border-radius:10px;padding:8px 12px;margin:6px 0;'
        f'cursor:pointer"><input type="radio" name="profil" value="{p}" required{" checked" if p == aktuell else ""}> '
        f'<b>{T(f"profil.{p}")}</b><br><span class="klein">{T(f"profil.{p}_text")}</span></label>' for p in PROFILE)
KONTEN_MAX = 50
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
    return any(k.get("rolle") == "admin" and eingerichtet(k) for k in lade_konten())


def ist_admin():
    k = _konto.get()
    return bool(k) and k.get("rolle") == "admin"


def darf(recht):
    return ist_admin()


def rolle_text(rolle):
    return {"admin": T("rolle.admin"), "waechter": T("rolle.waechter")}.get(rolle, rolle or "")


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
    if not name or len(name) > 60 or any(ord(c) < 32 for c in name):
        raise ValueError(T("zugang.fehler_name"))
    if any(k["id"] != kid and k["name"].casefold() == name.casefold() for k in lade_konten()):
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
    """Neues Konto (noch ohne Zugangsdaten) mit Einmal-Code. Gibt (Konto-ID, Code) zurück."""
    if rolle not in ROLLEN:
        raise ValueError(T("konten.rolle_fehlt"))
    fehler = profil_fehler(lade_profil(), konten_roh(lade_gesamt()), dazu=rolle)
    if fehler:
        raise ValueError(fehler)
    bezeichnung = bezeichnung.strip()
    if not bezeichnung or len(bezeichnung) > 60 or any(ord(c) < 32 for c in bezeichnung):
        raise ValueError(T("konten.bezeichnung_fehlt"))
    jetzt = datetime.now().replace(microsecond=0).isoformat()
    e = {"id": secrets.token_hex(4), "rolle": rolle, "bezeichnung": verschluesseln(bezeichnung),
         "version": secrets.token_hex(8), "erstellt": jetzt, "geaendert": jetzt}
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
        tmp = GLOBAL_LOGDATEI.with_name(".planty.log.tmp")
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
# Einrichtungs-Sitzung läuft, nimmt Planty admin/admin von keinem anderen Gerät an; danach ist admin/admin weg.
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
    """Alle Admin-Konten weg, alle abgemeldet – danach gilt wieder die Erstanmeldung admin/admin.
    Wächter-Konten bleiben (sie können ohnehin nichts verändern)."""
    with config_sperre:
        roh = lade_gesamt()
        roh["konten"] = [k for k in konten_roh(roh) if k.get("rolle") != "admin"]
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
    # Vor dem ersten eigenen Login: Wer Planty gerade installiert hat, kann sich vorher ansehen, was es kann
    demo = (f'<p style="border-top:1px solid var(--linie);padding-top:12px"><a href="/demo"><button type="button">'
            f'✨ {T("demo.knopf")}</button></a><br><span class="klein">{T("demo.knopf_hilfe")}</span></p>' if not admin_da() else "")
    return seite(T("seite.login"), f"""<div class="karte" style="max-width:420px;margin:30px auto">
<img class="login-logo hell" src="/marke/planty-logo-quer.svg" alt="Planty healthcare"><img class="login-logo dunkel" src="/marke/planty-logo-quer-hell.svg" alt="Planty healthcare">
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
    # Vorab-Anzeige im Browser; verbindlich prüft Planty beim Speichern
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


def seite_zugang_einrichten(meldung="", benutzer="", k=None, profil=""):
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
<img class="login-logo hell" src="/marke/planty-logo-quer.svg" alt="Planty healthcare"><img class="login-logo dunkel" src="/marke/planty-logo-quer-hell.svg" alt="Planty healthcare">
<h2 style="margin-top:0">🔐 {titel}{hilfe_knopf("zugang")}</h2>
<p>{text}</p><p class="klein">{frist}</p>{meldung}
<form method="post" action="/zugang-einrichten">
{f'<h3>{T("profil.waehlen")}</h3><p class="klein">{T("profil.waehlen_text")}</p>{profil_auswahl(profil)}' if k is None else ""}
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


def konten_karte(meldung="", fehler=False, neu=None):
    """Nur Admins: Konten anlegen, Einmal-Codes, Rollen, löschen. neu = (Name, Code) direkt nach dem Erzeugen."""
    e = html.escape
    ich = (_konto.get() or {}).get("id")
    if meldung:
        farbe = "var(--gefahr)" if fehler else "var(--plus)"
        meldung = (f'<p style="border-left:4px solid {farbe};padding:6px 10px;background:var(--bg)">'
                   f'<b>{e(meldung)}</b></p>')
    code_box = ""
    if neu:
        bis = datetime.fromtimestamp(time.time() + CODE_GUELTIG_STD * 3600).strftime("%d.%m. %H:%M")
        code_box = (f'<div style="border:2px solid var(--plus);border-radius:10px;padding:10px 14px;margin:10px 0;'
                    f'background:var(--bg)"><b>{T("konten.code_fuer", name=e(neu[0]))}</b>'
                    f'<p style="font:700 26px/1.3 ui-monospace,monospace;letter-spacing:2px;margin:6px 0;user-select:all">'
                    f'{e(neu[1])}</p><p class="klein" style="margin:0">{T("konten.code_hinweis", bis=bis, std=CODE_GUELTIG_STD)}</p></div>')
    zeilen = ""
    tg = lade_telegram()
    bot = tg["bot_name"] if tg["token"] else ""
    for k in lade_konten():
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
        if k["id"] == ich:
            aktion = f'<span class="klein">{T("konten.du")}</span>'
        else:
            wechsel = T("konten.zu_admin") if k.get("rolle") == "waechter" else T("konten.zu_waechter")
            aktion = (f'<details><summary style="cursor:pointer">{T("konten.aendern")}</summary>'
                      f'<form method="post" action="/konto/aendern#konten" style="text-align:left">'
                      f'<input type="hidden" name="id" value="{e(k["id"])}">'
                      f'<label>{T("zugang.passwort_aktuell")}</label>'
                      f'<input type="password" name="aktuell" autocomplete="current-password" required>'
                      f'<p style="display:flex;gap:6px;flex-wrap:wrap"><button name="aktion" value="code">🔑 {T("konten.neuer_code")}</button>'
                      f'<button name="aktion" value="rolle">{wechsel}</button>'
                      f'</p><label>{T("steckbrief.job")}</label><span style="display:flex;gap:6px">'
                      f'<input type="text" name="job" maxlength="{JOB_MAX}" value="{e(job_text(k))}">'
                      f'<button name="aktion" value="job">{T("knopf.speichern")}</button></span><p>'
                      f'<button name="aktion" value="loeschen" class="gefahr" '
                      f'onclick="return confirm({e(json.dumps(T("konten.loeschen_frage")))})">🗑 {T("konten.loeschen")}</button></p>'
                      f'</form></details>')
        zeilen += (f'<tr><td><span class="steckbrief" style="gap:8px;flex-wrap:nowrap">{avatar_html(k, 34)}<span>'
                   f'{"🛡" if k.get("rolle") == "admin" else "👁"} {name}</span></span></td><td style="text-align:left">'
                   f'{e(rolle_text(k.get("rolle")))}</td><td style="text-align:left">{" · ".join(status)}</td>'
                   f'<td style="text-align:left">{telegram_konto_html(k, bot) if bot else "–"}</td>'
                   f'<td style="text-align:left">{aktion}</td></tr>')
    return f"""<div class="karte" id="konten"><h3 style="margin-top:0">{T("konten.titel")}{hilfe_knopf("konten")}</h3>
<p>{T("konten.text")}</p>{meldung}{code_box}
<div style="overflow-x:auto"><table><tr><th>{T("konten.name")}</th><th style="text-align:left">{T("konten.rolle")}</th>
<th style="text-align:left">{T("konten.status")}</th><th style="text-align:left">{T("telegram.spalte")}</th><th></th></tr>{zeilen}</table></div>
{"" if bot else f'<p class="klein">{T("telegram.spalte_kein_bot")}</p>'}{TELEGRAM_JS}
<h4>{T("konten.neu_titel")}</h4>
<p class="klein">{T("profil.grenzen_" + lade_profil(), profil=profil_text(lade_profil()))}</p>
<form method="post" action="/konto/neu#konten">
<label>{T("konten.bezeichnung")}</label><input type="text" name="bezeichnung" maxlength="60" required>
<label>{T("konten.rolle")}</label><select name="rolle"><option value="waechter">{T("konten.rolle_waechter")}</option>
{"" if PROFILE[lade_profil()]["admin"] <= 1 else f'<option value="admin">{T("konten.rolle_admin")}</option>'}</select>
<label>{T("zugang.passwort_aktuell")}</label><input type="password" name="aktuell" autocomplete="current-password" required>
<p><button>➕ {T("konten.neu_knopf")}</button></p></form></div>"""


def seite_konto(zugang=("", False), konten=("", False), neu=None, telegram=("", False), steckbrief=("", False)):
    einzeln = lade_profil() == "einzel" and len(lade_konten()) <= 1
    verwaltung = ("" if not ist_admin() else
                  f'<div class="karte"><p>{T("profil.einzel_konten", profil=profil_text("einzel"))}</p>'
                  f'{f"<p><b>{html.escape(konten[0])}</b></p>" if konten[0] else ""}</div>' if einzeln
                  else konten_karte(*konten, neu=neu))
    inhalt = steckbrief_karte(*steckbrief) + zugang_karte(*zugang) + telegram_eigen_karte(*telegram) + verwaltung
    return seite(T("seite.konto"), inhalt, aktiv="konto")


def konto_verweis():
    """Karte in den Einstellungen: Zugang und Konten stehen auf der eigenen Seite /konto."""
    return (f'<div class="karte" id="zugang"><h3 style="margin-top:0">{T("zugang.titel")}{hilfe_knopf("konten")}</h3>'
            f'<p>{T("konten.verweis_text")}</p><p><a href="/konto"><button type="button">👤 {T("konten.zur_seite")}'
            f'</button></a></p></div>')


WAECHTER_SEITEN = {"/", "/foto", "/substrat", "/overlay", "/live.jpg", "/freifoto", "/tagebuch", "/tagebuch.jpg", "/grows", "/klima"}


def waechter_darf(pfad, roh_pfad):
    """Was ein Wächter abrufen darf: Bilder und Infos – keine Einstellungen, Einrichtung, Downloads."""
    if pfad is None:
        return roh_pfad in ("/", "/kalender") or roh_pfad.startswith(("/hintergrund/", "/logo/", "/profilbild/"))
    return pfad in WAECHTER_SEITEN


def nur_ansehen(inhalt):
    """Für Wächter: Formulare zum Ändern und Links zu Verwaltungsseiten ausblenden (Planty lehnt sie ohnehin ab)."""
    inhalt = re.sub(r'<form\b[^>]*method="post".*?</form>', "", inhalt, flags=re.S | re.I)
    return re.sub(r'<a\b[^>]*href="[^"]*(?:/einstellungen|/einrichten|/umhaengen|/ausrichten|/usb|/fehlerbericht|/update|/aenderungen|\.zip|\.csv|'
                  r'bearbeiten=|#formular)[^"]*"[^>]*>.*?</a>', "", inhalt, flags=re.S)


def zugang_cli():
    """planty.py --zugang-zuruecksetzen: am Rechner, wenn ein Admin sein Passwort vergessen hat."""
    import getpass
    konten_umstellen()
    print("Zugang von Planty healthcare zurücksetzen (alle Geräte werden abgemeldet).")
    print("Benutzernamen eingeben = neues Passwort für dieses Konto (gibt es ihn nicht: neues Admin-Konto).")
    print(f"Enter = alle Admin-Konten entfernen, danach Erstanmeldung admin/admin im Browser (innerhalb von")
    print(f"        {ERST_FENSTER_MIN} Minuten eigene Daten festlegen). Wächter-Konten bleiben.")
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
            kid, _ = konto_anlegen("admin", benutzer)
        except ValueError as e:
            sys.exit(f"{e} – vorhandenen Benutzernamen eingeben oder Enter (admin/admin).")
        konto_zugang_setzen(kid, benutzer, pw)
        print("Neues Admin-Konto angelegt.")
    json_schreiben(SITZUNGEN, {})
    print("Anmelden im Browser mit den neuen Daten.")
