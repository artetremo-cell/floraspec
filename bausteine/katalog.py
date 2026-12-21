# Baustein von FloraSpec: Modul-Katalog (modularer Umbau, Schritt 10).
# Kein eigenständiges Modul: floraspec.py lädt alle Bausteine der Reihe nach in einen gemeinsamen
# Namensraum (wie früher die eine große Datei). Reihenfolge und Übersicht: bausteine/README.md
#
# Der Katalog ist eine signierte Liste (katalog.json) auf GitHub: Module mit Version, Download-Adresse, SHA-256.
# FloraSpec holt ihn nur, wenn jemand auf „Katalog laden“ drückt (nie von selbst), prüft die Signatur mit dem
# offiziellen Schlüssel und merkt sich die geprüfte Liste. Installieren: Paket laden, Größe + SHA-256 mit dem
# Katalog vergleichen, dann der normale Weg (modul_installieren: Signatur des Moduls, Neustart).
#
# katalog.json = {"format": 1, "katalog": "<JSON-Text>", "signatur": "<hex>"}; der JSON-Text enthält
# {"erstellt": "...", "module": [{"id", "version", "api", "url", "sha256", "groesse", "name", "beschreibung", "autor",
# "pakete"}]}. Bauen und signieren: werkzeuge/katalog_bauen.py. Eigene Kataloge (fremde Schlüssel) kommen später.

MODUL_KATALOG_URL = os.environ.get("FLORASPEC_MODUL_KATALOG") or \
    "https://github.com/floraspec-app/module/releases/latest/download/katalog.json"
MODUL_KATALOG_DATEI = DATEN / "modul_katalog.json"
KATALOG_MAX = 1_000_000
_katalog_sperre = threading.Lock()


def _katalog_holen(url, max_bytes):
    """https bei GitHub (wie Updates); file:// nur, wenn der Katalog selbst per FLORASPEC_MODUL_KATALOG lokal liegt
    (eigene Tests, Offline-Installationen)."""
    teile = urllib.parse.urlparse(url)
    if teile.scheme == "file" and MODUL_KATALOG_URL.startswith("file://"):
        pfad = Path(urllib.request.url2pathname(teile.path))
        if pfad.stat().st_size > max_bytes:
            raise ModulFehler(T("upd.zu_gross"))
        return pfad.read_bytes()
    return github_holen(url, accept="application/octet-stream", max_bytes=max_bytes)


def katalog_pruefen(roh, schluessel=None):
    """Bytes von katalog.json → Liste geprüfter Einträge. Falsche Signatur, Format oder Einträge → ModulFehler."""
    try:
        aussen = json.loads(roh)
        text, sig = aussen["katalog"], aussen["signatur"]
        if aussen.get("format") != _modulpaket.KATALOG_FORMAT or not isinstance(text, str) or not isinstance(sig, str):
            raise ValueError
    except (ValueError, KeyError, TypeError):
        raise ModulFehler(T("kat.f_kaputt")) from None
    try:
        gut = _ed25519.pruefen(bytes.fromhex(schluessel or MODUL_SCHLUESSEL_OFFIZIELL),
                               _modulpaket.katalog_nachricht(text), bytes.fromhex(sig))
    except ValueError:
        gut = False
    if not gut:
        raise ModulFehler(T("kat.f_signatur"))
    try:
        inhalt = json.loads(text)
        liste = inhalt["module"]
    except (ValueError, KeyError, TypeError):
        raise ModulFehler(T("kat.f_kaputt")) from None
    erg = []
    for m in liste if isinstance(liste, list) else []:
        if not isinstance(m, dict):
            continue
        mid, version, url, sha = m.get("id"), m.get("version"), m.get("url"), m.get("sha256")
        if not (isinstance(mid, str) and MODUL_ID.fullmatch(mid) and isinstance(version, str)
                and _modulpaket.version_tupel(version) and isinstance(url, str) and isinstance(sha, str)
                and re.fullmatch(r"[0-9a-f]{64}", sha) and isinstance(m.get("groesse"), int)
                and 0 < m["groesse"] <= MODUL_UPLOAD_MAX):
            continue
        erg.append({"id": mid, "version": version, "api": str(m.get("api", "1.0")), "url": url, "sha256": sha,
                    "groesse": m["groesse"], "name": m.get("name") or mid, "beschreibung": m.get("beschreibung") or "",
                    "autor": str(m.get("autor") or "")[:80],
                    "pakete": [p for p in m.get("pakete") or [] if isinstance(p, str)][:10],
                    "braucht": [d for d in (m.get("braucht") or {}) if isinstance(d, str) and MODUL_ID.fullmatch(d)][:20]})
    return {"erstellt": str(inhalt.get("erstellt") or "")[:40], "module": erg}


def katalog_laden():
    """Katalog holen, prüfen, merken. → geprüfter Katalog"""
    with _katalog_sperre:
        k = katalog_pruefen(_katalog_holen(MODUL_KATALOG_URL, KATALOG_MAX))
        k["geladen"] = datetime.now().replace(microsecond=0).isoformat()
        k["quelle"] = MODUL_KATALOG_URL
        json_schreiben(MODUL_KATALOG_DATEI, k)
    melde(f"Modul-Katalog geladen: {len(k['module'])} Module (Stand {k['erstellt'] or '?'})")
    return k


def katalog_gemerkt():
    k = json_lesen(MODUL_KATALOG_DATEI, {})
    return k if isinstance(k.get("module"), list) and k.get("quelle") == MODUL_KATALOG_URL else None


def katalog_zustand(m):
    """verfuegbar | installiert | update | aelter | api (braucht neueres FloraSpec) | alt (zu alt für dieses FloraSpec)"""
    if not _api_passt(m["api"]):
        return "api"
    if modul_zu_alt(m["id"], m["version"]):
        return "alt"
    e = MODULE.get(m["id"])
    if not e or not e["steckbrief"]:
        return "verfuegbar"
    da = _modulpaket.version_tupel(str(e["steckbrief"].get("version", "")))
    neu = _modulpaket.version_tupel(m["version"])
    return "update" if neu > da else "installiert" if neu == da else "aelter"


def _katalog_paket(k, m):
    """Ein Paket aus dem Katalog laden, Größe + SHA-256 prüfen, installieren (ohne Neustart). → info"""
    url = urllib.parse.urljoin(k["quelle"], m["url"])
    daten = _katalog_holen(url, m["groesse"] + 1)      # ein Byte mehr: falsche Größe meldet die Prüfsumme
    if len(daten) != m["groesse"] or not hmac.compare_digest(hashlib.sha256(daten).hexdigest(), m["sha256"]):
        raise ModulFehler(T("kat.f_pruefsumme"))
    info, _ = modul_installieren(daten)
    if info["steckbrief"]["id"] != m["id"] or info["steckbrief"]["version"] != m["version"]:
        raise ModulFehler(T("kat.f_anderes"))       # kann nach passender Prüfsumme nur ein falsch gebauter Katalog sein
    melde(f"Modul {m['id']} {m['version']} aus dem Katalog installiert")
    return info


def katalog_installieren(mids, k=None):
    """Module aus dem Katalog installieren – samt allem, was sie brauchen (z. B. Tracker → Kamera). Was schon da ist,
    bleibt (ein ausgeschaltetes, das gebraucht wird, geht an). Ein Neustart danach reicht für alle.
    → Liste „id version“ der installierten Pakete; Fehler → ModulFehler (bis dahin Installiertes bleibt)."""
    if isinstance(mids, str):
        mids = [mids]
    k = k or katalog_gemerkt()
    eintraege = {m["id"]: m for m in (k or {}).get("module", [])}
    offen, gesehen, fertig = list(mids), set(), []
    while offen:
        mid = offen.pop(0)
        if mid in gesehen:
            continue
        gesehen.add(mid)
        m, e = eintraege.get(mid), MODULE.get(mid)
        if m and katalog_zustand(m) in ("verfuegbar", "update"):
            braucht = _katalog_paket(k, m)["steckbrief"].get("braucht") or {}
            fertig.append(f"{mid} {m['version']}")
        elif e and e["steckbrief"]:
            braucht = e["steckbrief"].get("braucht") or {}
            if mid not in mids and e.get("status") == "aus":
                modul_zustand_aendern(mid, an=True)
        elif m:                                     # braucht ein neueres FloraSpec
            raise ModulFehler(T("kat.f_api_id", modul=mid))
        else:
            raise ModulFehler(T("kat.f_unbekannt_id", modul=mid))
        offen += [d for d in braucht if d not in gesehen]
    if mids and not fertig:
        raise ModulFehler(T("kat.f_nicht_noetig"))
    return fertig


def katalog_karte():
    e = html.escape
    k = katalog_gemerkt()
    kopf = (f'<h3 style="margin-top:0">📚 {T("kat.titel")}</h3><p class="klein">{T("kat.text")}</p>'
            f'<form method="post" action="/module/katalog" style="display:inline"><button type="submit" class="zweit">'
            f'🔄 {T("kat.laden") if not k else T("kat.neu_laden")}</button></form>')
    if not k:
        return f'<div class="karte" id="katalog">{kopf}</div>'
    zeilen = []
    for m in sorted(k["module"], key=lambda x: x["id"]):
        z = katalog_zustand(m)
        knopf = ""
        if z in ("verfuegbar", "update"):
            knopf = (f'<details><summary>{"⬆ " + T("kat.update") if z == "update" else "⬇ " + T("mod.installieren")}</summary>'
                     f'<form method="post" action="/module/katalog/installieren"><input type="hidden" name="modul" value="{e(m["id"])}">'
                     f'<label>{T("usb.login_passwort")}</label><input type="password" name="login_passwort" '
                     f'autocomplete="current-password" required><button type="submit">{T("mod.installieren")}</button></form></details>')
        zeilen.append(f'<div style="border-top:1px solid var(--rand);padding:8px 0"><b>{e(_mehrsprachig(m["name"], m["id"]))}</b> '
                      f'<span class="klein">{e(m["version"])} · <code>{e(m["id"])}</code>'
                      + (f' · {T("mod.autor")}: {e(m["autor"])}' if m["autor"] else "") + f'</span>'
                      f'<br>{e(_mehrsprachig(m["beschreibung"]))}'
                      + (f'<br><span class="klein">{T("kat.braucht", module=e(", ".join(m.get("braucht") or [])))}</span>'
                         if m.get("braucht") else "") + f'<br><span class="klein">{T("kat.z_" + z)}</span>{knopf}</div>')
    stand = T("kat.stand", erstellt=e(k.get("erstellt") or "?"), geladen=e(k.get("geladen", "")[:16].replace("T", " ")))
    return (f'<div class="karte" id="katalog">{kopf}<p class="klein">{stand}</p>'
            f'{"".join(zeilen) or "<p>" + T("kat.leer") + "</p>"}</div>')


def _katalog_post(a):
    try:
        if a.pfad == "/module/katalog":
            k = katalog_laden()
            return seite_module(T("kat.geladen", anzahl=len(k["module"])))
        login_bestaetigen(a.handler.client_address[0], a.wert("login_passwort"))
        fertig = katalog_installieren(a.wert("modul"))
    except (ModulFehler, ValueError, OSError) as ex:
        return seite_module(str(ex), True)
    a.handler.senden(seite_modul_neustart(T("kat.installiert", module=", ".join(fertig))))
    threading.Thread(target=dienst_ausfuehren, args=("neustart",), daemon=True, name="dienst").start()


route("POST", "/module/katalog", _katalog_post, "system")
route("POST", "/module/katalog/installieren", _katalog_post, CHEF)
