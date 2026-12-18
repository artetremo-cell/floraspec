# Baustein von FloraSpec: Rechte – welche Seite und welcher Knopf welches Recht braucht.
# Kein eigenständiges Modul: floraspec.py lädt alle Bausteine der Reihe nach in einen gemeinsamen
# Namensraum (wie früher die eine große Datei). Reihenfolge und Übersicht: bausteine/README.md

# Eine Tabelle für beides: Der Webserver lehnt Anfragen ohne Recht ab, und rechte_filter() blendet dieselben
# Formulare und Links auf den Seiten aus. Was hier nicht steht, darf nur der Chef (sicher voreingestellt).
# None = jedes angemeldete Konto; Tupel = eines der Rechte genügt.
GET_GLOBAL = {      # (Seiten, die sich mit route() anmelden, bringen ihr Recht selbst mit – siehe einhaengen.py)
    "/": ALLE, "/zertifikat": ALLE, "/floraspec-ca.crt": ALLE, "/planty-ca.crt": ALLE, "/login": ALLE, "/demo": ALLE, "/hilfe": ALLE,
    "/system": ("system", "kameras", "einstellungen"),
    "/einrichten": "kameras", "/usb": "kameras", "/usb/geraete": "kameras", "/usb/wlan_geraete": "kameras", "/wlan/netze.json": "kameras",
    "/kamera_verwalten": "kameras", "/display": "kameras",
}
GET_GLOBAL_PRAEFIX = ("/profilbild/", "/logo/", "/hintergrund/", "/p/")
GET_KAMERA = {
    "/": ALLE, "/foto": ALLE, "/overlay": ALLE, "/live.jpg": ALLE, "/freifoto": ALLE, "/tagebuch": ALLE,
    "/tagebuch.jpg": ALLE, "/grows": ALLE, "/klima": ALLE, "/substrat": ALLE, "/profile": ALLE,
    "/einstellungen": "einstellungen", "/schaerfe": "einstellungen", "/schaerfe.jpg": "einstellungen",
    "/fokus/status": "einstellungen", "/anzeige": "einstellungen", "/tracker_einrichten": "einstellungen",
    "/tracker.jpg": "einstellungen",
    "/vorschau.jpg": "einstellungen",
    "/umhaengen": "grow", "/ausrichten": "grow", "/einrichten": "grow", "/beschneiden": "grow",
    "/grow.csv": "herunterladen", "/grow.zip": "herunterladen", "/alle_grows.zip": "herunterladen",
    "/daten.csv": "herunterladen", "/profile/export": "herunterladen",
}
# gehen mit und ohne /k/<id>/ davor (SYSTEM_POSTS)
POST_SYSTEM = {"/telegram": "system", "/netzwerk": "system", "/hintergrund": "system", "/logo": "system",
               "/speicher": "system"}
POST_GLOBAL = dict(POST_SYSTEM, **{
    "/abmelden": ALLE, "/sprache": "system", "/ort": "einstellungen", "/einrichten": "kameras",
    "/usb/pruefen": "kameras", "/usb/einbinden": "kameras", "/usb/wlan_waehlen": "kameras", "/usb/wlan_einbinden": "kameras", "/usb/fertig": "kameras", "/wlan": "kameras",
    "/verbund": "kameras", "/kamera_zuordnen": "kameras", "/geraete/ina": "kameras", "/geraete/leeren": "kameras", "/kamera_loeschen": "kameras",
    "/update/suchen": "system", "/update/installieren": "system", "/sicherung.zip": "system",
    "/floraspec_dienst": "system", "/zertifikat/eintragen": "system", "/werksreset": CHEF,
    "/display/pruefen": "kameras", "/display/einbinden": "kameras", "/display/fertig": "kameras",
    "/display/speichern": "kameras", "/display/senden": "kameras", "/display/loeschen": "kameras",
    "/display/update": "kameras",
    "/steckdosen/neu": "kameras", "/steckdosen/speichern": "kameras", "/steckdosen/loeschen": "kameras",
    "/steckdosen/suchen": "kameras", "/steckdosen/smartlife/start": "kameras", "/steckdosen/smartlife/abbrechen": "kameras",
    "/steckdosen/smartlife/uebernehmen": "kameras",
    "/steckdosen/schalten": ("kameras", "einstellungen"), "/steckdosen/automatik": ("kameras", "einstellungen"),
    "/smarthome/geraete": "system", "/smarthome/mqtt": "system", "/smarthome/homekit": "system",
    "/smarthome/homekit/zuruecksetzen": "system", "/smarthome/schluessel/neu": "system", "/smarthome/schluessel/loeschen": "system",
})
POST_PRAEFIX_ALLE = ("/konto/", "/kalender/")       # prüfen selbst genauer (eigenes Konto, Kalender-Aufträge)
POST_KAMERA = dict(POST_SYSTEM, **{
    "/abmelden": ALLE,
    "/tracker": "warnungen", "/werten": "warnungen", "/warnung/ok": "warnungen",
    "/jetzt": "fotos",
    "/tagebuch": "tagebuch", "/tagebuch/loeschen": "tagebuch", "/tagebuch/merken": "tagebuch",
    "/klima": "klima", "/klima/loeschen": "klima",
    "/einstellungen": "einstellungen", "/modus": "einstellungen", "/fokus": "einstellungen", "/standard": "einstellungen",
    "/puffer": "einstellungen", "/brand": "einstellungen", "/warnungen": "einstellungen",
    "/substrat": "einstellungen", "/tracker_einrichten": "einstellungen", "/klima/einstellung": "einstellungen",
    "/klima/boden": "einstellungen", "/klima/sensor": "einstellungen", "/klima/sensornamen": "einstellungen",
    "/profile/speichern": "einstellungen", "/profile/import": "einstellungen", "/profile/loeschen": "einstellungen",
    "/messbilder_loeschen": "einstellungen", "/neuberechnen": "einstellungen",
    "/umhaengen/start": "grow", "/umhaengen/abbrechen": "grow", "/einrichten": "grow", "/ausrichten": "grow",
    "/beschneiden/start": "grow", "/beschneiden/fertig": "grow", "/beschneiden/abbrechen": "grow",
    "/beschneiden/nachtragen": "grow", "/beschneiden/pruefen": "grow", "/beschneiden/loeschen": "grow",
    "/fortsetzen": "grow", "/grow_loeschen": "grow", "/abschliessen": "grow",
    "/tauschen": "kameras", "/kamera_update": "kameras", "/kamera_vertrauen": "kameras",
})
# Kacheln der System-Seite
SYSTEM_RECHT = {"kameraliste": "kameras", "usb": "kameras", "kamera_wlan": "kameras", "verbund": "kameras", "display": "kameras",
                "warnungen": "einstellungen", "brand": "einstellungen", "telegram": "system", "speicher": "system",
                "konten": ALLE, "netz": "system", "hintergrund": "system",
                "darstellung": ("system", "kameras", "einstellungen"), "update": "system", "protokoll": "system",
                "dienst": "system", "werksreset": CHEF}


# wirkt auf alle Workspaces: nichts für Rollen, die nur einzelne sehen (system/kameras/konten verlieren sie ohnehin)
POST_FUER_ALLE = ("/profile/speichern", "/profile/import", "/profile/loeschen")


def pfad_teilen(pfad):
    """/k/<id>/rest → ("/rest", True); sonst (pfad, False)."""
    teile = pfad.split("/", 3)
    if len(teile) >= 3 and teile[1] == "k":
        return "/" + (teile[3] if len(teile) > 3 else ""), True
    return pfad, False


def recht_fuer(methode, pfad):
    """Welches Recht braucht diese Anfrage? (ALLE, ein Recht, ein Tupel oder CHEF)"""
    if pfad.startswith("/w/"):                       # Workspace-Adressen gibt es nur angemeldet (einhaengen.py)
        e = route_finden(methode, pfad)
        return e["recht"] if e else CHEF
    rest, kamera = pfad_teilen(pfad)
    angemeldet = ROUTEN.get((methode, "kamera" if kamera else "global", rest))
    if angemeldet:                                   # angemeldete Adressen (einhaengen.py) bringen ihr Recht mit
        return angemeldet["recht"]
    if methode == "GET":
        if kamera:
            return GET_KAMERA.get(rest, CHEF)
        if rest.startswith(GET_GLOBAL_PRAEFIX):
            return ALLE
        return GET_GLOBAL.get(rest, CHEF)
    if not kamera and rest.startswith(POST_PRAEFIX_ALLE):
        return ALLE
    return (POST_KAMERA if kamera else POST_GLOBAL).get(rest, CHEF)


def darf_recht(recht, k=None):
    k = _konto.get() if k is None else k
    if not k:
        return False
    if ist_chef(k) or recht is ALLE:
        return True
    if recht == CHEF:
        return False
    return darf_irgendwas(recht if isinstance(recht, tuple) else (recht,), k)


def darf_pfad(methode, pfad, k=None):
    """Darf das Konto diese Adresse? (Ob es den Workspace bzw. die Kamera sehen darf, prüft der Webserver.)"""
    if methode == "POST" and pfad_teilen(pfad)[0] in POST_FUER_ALLE and rolle_grenze(_konto.get() if k is None else k) is not None:
        return False
    return darf_recht(recht_fuer(methode, pfad), k)


def link_recht(href):
    """Recht für einen Link auf einer Seite (Bearbeiten-Links und Sprungmarken zum Eintragen brauchen mehr)."""
    teile = urllib.parse.urlsplit(html.unescape(href))
    rest, _ = pfad_teilen(teile.path)
    if teile.path == "/system" and teile.fragment in SYSTEM_RECHT:     # Sprung zu einer Kachel der System-Seite
        return SYSTEM_RECHT[teile.fragment]
    if teile.path == "/system" and einst_zusatz_recht(teile.fragment) is not None:     # angemeldetes Thema
        return einst_zusatz_recht(teile.fragment)
    if "bearbeiten=" in teile.query or teile.fragment == "formular":
        return {"/tagebuch": "tagebuch", "/klima": "klima", "/profile": "einstellungen"}.get(rest, CHEF)
    return recht_fuer("GET", teile.path)


_FORM = re.compile(r'<form\b([^>]*)>.*?</form>', re.S | re.I)
_ATTR = lambda name: re.compile(r'\b' + name + r'="([^"]*)"', re.I)
_ACTION, _METHOD, _FORMACTION, _HREF = _ATTR("action"), _ATTR("method"), _ATTR("formaction"), _ATTR("href")
_KNOPF_FORMACTION = re.compile(r'<button\b[^>]*\bformaction="([^"]*)"[^>]*>.*?</button>', re.S | re.I)
_LINK = re.compile(r'<a\b([^>]*)>.*?</a>', re.S | re.I)


def rechte_filter(inhalt):
    """Blendet Formulare, Knöpfe und Links aus, für die das angemeldete Konto kein Recht hat (FloraSpec lehnt sie
    ohnehin ab). Der Chef sieht alles."""
    if ist_chef():
        return inhalt

    def form(m):
        kopf = m.group(1)
        methode = _METHOD.search(kopf)
        if not methode or methode.group(1).lower() != "post":
            return m.group(0)
        ziel = _ACTION.search(kopf)
        if not ziel:
            return m.group(0)
        pfad = urllib.parse.urlsplit(html.unescape(ziel.group(1))).path
        return m.group(0) if darf_pfad("POST", pfad) else ""

    def knopf(m):
        pfad = urllib.parse.urlsplit(html.unescape(m.group(1))).path
        return m.group(0) if darf_pfad("POST", pfad) else ""

    def link(m):
        href = _HREF.search(m.group(1))
        if not href or not href.group(1).startswith("/") or href.group(1).startswith("//"):
            return m.group(0)
        return m.group(0) if darf_recht(link_recht(href.group(1))) else ""
    inhalt = _KNOPF_FORMACTION.sub(knopf, inhalt)
    inhalt = _FORM.sub(form, inhalt)
    return _LINK.sub(link, inhalt)
