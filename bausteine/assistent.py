# Baustein von FloraSpec: Einrichtungs-Assistent „Was hast du?“ und Pakete (modularer Umbau, Schritt 9).
# Kein eigenständiges Modul: floraspec.py lädt alle Bausteine der Reihe nach in einen gemeinsamen
# Namensraum (wie früher die eine große Datei). Reihenfolge und Übersicht: bausteine/README.md
#
# Ein Paket ist nur ein Name für mehrere Module: Jedes Modul sagt in modul.json ("pakete"), zu welchen Paketen es gehört.
# Der Assistent erscheint einmal nach dem Anlegen des Chef-Kontos (neue Installation) und jederzeit über Einstellungen →
# Module. Er zwingt nichts: „Später“ lässt alles, wie es ist. Seit 1.13 bringt FloraSpec außer dem Demo-Modul keine
# Module mehr mit: Ein gewähltes Paket, von dem noch nichts installiert ist, holt der Assistent aus dem Katalog (GitHub,
# nur auf Knopfdruck, mit Passwort des Chefs). Wer Pakete abwählt, schaltet deren Module aus – das Grundprogramm
# (Pflanzen, Workspaces, Licht, Tagebuch, Kalender, Konten) bleibt immer.
# Braucht ein gewähltes Modul ein anderes (Brand → Kamera), bleibt bzw. geht das andere mit an.
# Danach zeigt er die nächsten Schritte: feste aus dem Kern und die, die Module mit fs.assistent_schritt() anmelden.

PAKETE = (                  # (id, Symbol) – Texte: paket.<id>.titel / .frage / .text
    ("kamera", "📷"),
    ("sicherheit", "🛡"),
    ("steuerung", "🔌"),
    ("anzeige", "🖥"),
    ("sensoren", "🌡"),
    ("nachrichten", "📨"),
)
ASSISTENT_SCHRITTE = []     # dicts: key, titel, text, ziel, recht, herkunft (Module: fs.assistent_schritt)


def assistent_schritt_anmelden(key, titel, text, ziel, recht="kameras", herkunft=None):
    """Nächster Schritt nach dem Assistenten (z. B. „Sensor anlernen“). titel/text: Textschlüssel des Moduls."""
    ASSISTENT_SCHRITTE.append({"key": str(key), "titel": titel, "text": text, "ziel": ziel, "recht": recht,
                               "herkunft": _herkunft(herkunft)})


def paket_module(pid):
    """ids aller gefundenen Module (an oder aus), die zu diesem Paket gehören – ohne fremde, unbestätigte."""
    return sorted(mid for mid, e in MODULE.items() if e["steckbrief"] and pid in (e["steckbrief"].get("pakete") or [])
                  and e["status"] != "bestaetigen")


def paket_katalog(pid, k=None):
    """ids der Module dieses Pakets, die nur im Katalog stehen (noch nicht installiert, passen zu diesem FloraSpec)."""
    k = k or katalog_gemerkt() or {}
    return sorted(m["id"] for m in k.get("module", []) if pid in m["pakete"] and m["id"] not in MODULE
                  and katalog_zustand(m) == "verfuegbar")


def _gewaehlt(mid):
    """Eingeschaltet und nicht nur wartend: „abhaengig“ läuft nicht, weil das Modul, das es braucht, aus ist."""
    return MODULE[mid]["status"] in ("an", "fehler")


def paket_an(pid):
    """Ein Paket gilt als gewählt, sobald eines seiner Module an ist (z. B. Brand an, WLAN-Wächter ab Werk aus)."""
    return any(_gewaehlt(m) for m in paket_module(pid))


def paket_braucht(pid):
    """Module außerhalb des Pakets, ohne die seine Module nicht laufen."""
    mids = paket_module(pid)
    return sorted({d for m in mids for d in modul_braucht(m) if d in MODULE} - set(mids))


def assistent_fertig():
    return bool(modul_zustand().get("assistent", {}).get("fertig"))


def assistent_merken():
    with _modul_zustand_sperre:
        z = modul_zustand()
        z["assistent"] = {"fertig": True, "zeit": datetime.now().replace(microsecond=0).isoformat()}
        json_schreiben(MODUL_ZUSTAND, z)


def assistent_offen():
    """Neue Installation, Assistent noch nicht durch: noch keine Kamera und kein Workspace."""
    return not assistent_fertig() and not KAMERAS and not lade_workspaces()


def assistent_ziel():
    """Wohin nach dem Anlegen des Chef-Kontos?"""
    return "/assistent" if assistent_offen() else "/"


def pakete_waehlen(gewaehlt):
    """Abgewählte Pakete: ihre Module aus. Neu gewählte (vorher war keines ihrer Module an): alle ihre Module an.
    Schon gewählte bleiben, wie sie sind (einzelne Module dort ändert man unter Module). Ein Modul in mehreren
    Paketen bleibt an, solange eines davon gewählt ist. → Liste der geänderten Modul-ids (leer = kein Neustart)."""
    soll = {}
    for pid, _ in PAKETE:
        mids = paket_module(pid)
        if pid in gewaehlt:
            neu = not paket_an(pid)
            for mid in mids:
                soll[mid] = neu or soll.get(mid, False) or _gewaehlt(mid)
        else:
            for mid in mids:
                soll.setdefault(mid, False)
    for mid in [m for m, an in soll.items() if an]:         # was ein gewähltes Modul braucht, muss auch laufen
        soll.update({d: True for d in modul_braucht(mid) if d in MODULE})
    geaendert = []
    for mid, an in sorted(soll.items()):
        if MODULE[mid]["status"] == "abhaengig":            # ist eingeschaltet und läuft von selbst mit, sobald es kann
            continue
        if an != _gewaehlt(mid):
            modul_zustand_aendern(mid, an=an)
            geaendert.append(mid)
    if geaendert:
        melde(f"Einrichtungs-Assistent: Pakete {', '.join(sorted(gewaehlt)) or 'keine'} – geändert: {', '.join(geaendert)}")
    return geaendert


def _paket_karte(pid, symbol):
    e = html.escape
    mids = paket_module(pid)
    k = katalog_gemerkt() or {}
    neu = {m["id"]: m for m in k.get("module", []) if m["id"] in paket_katalog(pid, k)}
    namen = ", ".join([e(_mehrsprachig(MODULE[m]["steckbrief"].get("name"), m)) for m in mids]
                      + [e(_mehrsprachig(m["name"], mid)) + " ⬇" for mid, m in sorted(neu.items())])
    if not mids:
        namen = namen or T("assistent.aus_katalog")
    braucht = ", ".join(e(modul_name(m)) for m in paket_braucht(pid))
    braucht = f' · {T("assistent.braucht", module=braucht)}' if braucht else ""
    return (f'<label class="karte" style="display:block;cursor:pointer;margin:10px 0">'
            f'<input type="checkbox" name="paket" value="{e(pid)}"{" checked" if paket_an(pid) else ""} '
            f'style="width:auto;transform:scale(1.4);margin-right:10px">'
            f'<b style="font-size:18px">{symbol} {T(f"paket.{pid}.frage")}</b>'
            f'<p style="margin:6px 0 4px">{T(f"paket.{pid}.text")}</p>'
            f'<p class="klein" style="margin:0">🧩 {namen}{braucht}</p></label>')


def seite_assistent(meldung="", fehler=False):
    karten = "".join(_paket_karte(pid, sym) for pid, sym in PAKETE)
    inhalt = (f'<div class="karte"><h2 style="margin-top:0">👋 {T("assistent.titel")}</h2><p>{T("assistent.intro")}</p>'
              f'<p class="klein">{T("assistent.grundprogramm")}</p></div>'
              + (meldung_html(meldung, fehler) if meldung else "")
              + f'<form method="post" action="/assistent">{karten}'
              f'<div class="karte"><p class="klein" style="margin-top:0">⬇ {T("assistent.katalog_hinweis")}</p>'
              f'<label>{T("usb.login_passwort")}</label><input type="password" name="login_passwort" '
              f'autocomplete="current-password" style="max-width:320px"></div>'
              f'<p style="display:flex;gap:10px;flex-wrap:wrap;align-items:center"><button name="aktion" value="fertig">✅ {T("assistent.weiter")}</button>'
              f'<button name="aktion" value="spaeter" class="zweit" formnovalidate>{T("assistent.spaeter")}</button>'
              f'<a href="/module">🧩 {T("assistent.einzeln")}</a></p></form>')
    return seite(T("assistent.titel"), inhalt, aktiv="module")


def assistent_schritte():
    """Nächste Schritte: feste aus dem Kern + angemeldete der laufenden Module (nur, was das Konto darf)."""
    fest = [{"key": "kamera", "titel": T("assistent.s_kamera"), "text": T("assistent.s_kamera_text"), "ziel": neue_kamera_ziel(), "recht": "kameras"},
            {"key": "workspace", "titel": T("assistent.s_workspace"), "text": T("assistent.s_workspace_text"), "ziel": "/workspaces",
             "recht": ALLE},
            {"key": "konto", "titel": T("assistent.s_konto"), "text": T("assistent.s_konto_text"), "ziel": "/konto", "recht": ALLE}]
    modul = [dict(s, titel=modul_text(s["herkunft"], s["titel"]), text=modul_text(s["herkunft"], s["text"]))
             for s in ASSISTENT_SCHRITTE if s["herkunft"] and modul_an(s["herkunft"])]
    return [s for s in fest + modul if darf_recht(s["recht"])]


def seite_assistent_fertig():
    e = html.escape
    zeilen = "".join(f'<li style="margin:8px 0"><a href="{e(sicheres_ziel(s["ziel"]))}"><b>{e(s["titel"])}</b></a>'
                     f'<br><span class="klein">{e(s["text"])}</span></li>' for s in assistent_schritte())
    an = [f'{sym} {T(f"paket.{pid}.titel")}' for pid, sym in PAKETE if any(modul_an(m) for m in paket_module(pid))]
    inhalt = (f'<div class="karte"><h2 style="margin-top:0">🌱 {T("assistent.fertig_titel")}</h2>'
              f'<p>{T("assistent.fertig_text")}</p>'
              f'<p class="klein">{T("assistent.pakete_an")}: {e(", ".join(an)) or "–"}</p>'
              f'<h3>{T("assistent.naechste")}</h3><ul style="padding-left:20px">{zeilen}</ul>'
              f'<p><a href="/"><button type="button">{T("assistent.zur_uebersicht")}</button></a> '
              f'<a href="/assistent">{T("assistent.nochmal")}</a></p></div>')
    return seite(T("assistent.titel"), inhalt, aktiv="module")


def _assistent_post(a):
    if a.wert("aktion") == "spaeter":
        assistent_merken()
        return Umleitung("/")
    gewaehlt = {p for p in a.formular_alle.get("paket", []) if p in dict(PAKETE)}
    installiert = []
    fehlt = [pid for pid in sorted(gewaehlt) if not paket_module(pid)]   # davon ist noch nichts installiert
    if fehlt:
        try:
            if not ist_chef():
                raise ModulFehler(T("assistent.nur_chef"))
            login_bestaetigen(a.handler.client_address[0], a.wert("login_passwort"))
            k = katalog_laden()
            mids = sorted({m for pid in fehlt for m in paket_katalog(pid, k)})
            if mids:
                installiert = katalog_installieren(mids, k)
        except (ModulFehler, ValueError, OSError) as ex:
            return seite_assistent(T("assistent.f_katalog", fehler=str(ex)), True)
    geaendert = pakete_waehlen(gewaehlt) + installiert
    assistent_merken()
    if not geaendert:
        return Umleitung("/assistent/fertig")
    a.handler.senden(seite_modul_neustart(T("assistent.neustart", module=", ".join(geaendert)), ziel="/assistent/fertig"))
    threading.Thread(target=dienst_ausfuehren, args=("neustart",), daemon=True, name="dienst").start()


def assistent_karte():
    """Karte auf der Startseite, solange eine neue Installation den Assistenten nicht durchlaufen hat."""
    if not assistent_offen() or not darf("system"):
        return ""
    return (f'<div class="karte" style="border:3px solid var(--akzent)"><h3 style="margin-top:0">👋 {T("assistent.titel")}</h3>'
            f'<p>{T("assistent.karte_text")}</p><p><a href="/assistent"><button type="button">{T("assistent.starten")}</button></a></p></div>')


route("GET", "/assistent", lambda a: seite_assistent(), "system")
route("GET", "/assistent/fertig", lambda a: seite_assistent_fertig(), "system")
route("POST", "/assistent", _assistent_post, "system")
