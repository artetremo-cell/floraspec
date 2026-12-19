# Baustein von FloraSpec: Einhängepunkte – die Sammelstellen, an denen sich Bausteine und Module anmelden.
# Kein eigenständiges Modul: floraspec.py lädt alle Bausteine der Reihe nach in einen gemeinsamen
# Namensraum (wie früher die eine große Datei). Reihenfolge und Übersicht: bausteine/README.md
#
# Modularer Umbau, Schritt 5: Statt dass webserver, start, navigation, einstellungen, uebersicht, einfach und geraete
# jeden Baustein kennen, melden sich die Bausteine hier an – die alten Bausteine genauso wie echte Module (über fs,
# bausteine/module.py). Die Sammelstellen lesen nur noch diese Listen. Wer sich anmeldet, steht in „herkunft“
# ("" = Grundprogramm/alter Baustein, sonst die Modul-id) – so verschwindet alles eines Moduls, wenn es aus ist.

# Rechte-Kürzel (früher in konten.py/rechte.py; hier, weil sich Bausteine schon beim Laden mit Recht anmelden)
CHEF = "chef"           # nur der Chef
ALLE = None             # jedes angemeldete Konto

# ------------------------------------------------------------------ Kern-Module (Schritt 8)
# Offizielle Module mit "bausteine" in modul.json laufen wie Bausteine im gemeinsamen Namensraum (bausteine/module.py,
# bausteinmodule_laden). Während ihre Dateien geladen werden, steht ihre id hier – alles, was sie dabei anmelden, bekommt
# sie als Herkunft und verschwindet mit dem Modul.
_LADE_HERKUNFT = [""]
BAUSTEIN_GELADEN = {}   # id → Version der Kern-Module, die gerade laufen


def _herkunft(herkunft):
    return _LADE_HERKUNFT[0] if herkunft is None else herkunft


def modul_an(mid):
    """Läuft dieses Modul? (Kern-Modul geladen oder normales Modul eingerichtet) – für Stellen im Kern, die etwas eines
    Moduls nur zeigen, wenn es da ist."""
    if mid in BAUSTEIN_GELADEN:
        return True
    e = globals().get("MODULE", {}).get(mid)
    return bool(e) and e.get("status") == "an"


# ------------------------------------------------------------------ Haken (synchrone Rückfragen des Kerns an Module)
# Anders als Ereignisse laufen Haken sofort und liefern Ergebnisse zurück – z. B. „nach jedem Foto auswerten“ oder
# „Faktor für die Wachstumsrechnung“. haken(name, …) → Liste der Ergebnisse aller Angemeldeten (Fehler eines Moduls:
# Protokoll, sein Ergebnis fehlt). Namen und Bedeutung: bausteine/README.md, Abschnitt „Haken“.
HAKEN = {}              # name → [(fn, herkunft)]


def haken_anmelden(name, fn, herkunft=None):
    HAKEN.setdefault(str(name), []).append((fn, _herkunft(herkunft)))


def haken(name, *args, **kwargs):
    erg = []
    for fn, herkunft in list(HAKEN.get(name, [])):
        try:
            erg.append(fn(*args, **kwargs))
        except Exception as ex:             # noqa: BLE001 – ein Modul darf Foto, Messung oder Seite nicht aufhalten
            if not herkunft:
                raise
            melde(f"Modul {herkunft}: Fehler im Haken {name}: {type(ex).__name__}: {str(ex)[:200]}")
    return erg


def haken_html(name, *args, **kwargs):
    """Haken, deren Ergebnisse HTML-Stücke sind → zusammengesetzt."""
    return "".join(x for x in haken(name, *args, **kwargs) if isinstance(x, str))


# Öffentliche POST-Adressen mit eigener Prüfung (z. B. /api/smarthome/… mit Schlüssel statt Anmeldung). Der Kern liest den
# Inhalt (höchstens 10 KB, 50 Felder) und ruft fn(handler, url, form) – fn prüft selbst, wer fragen darf.
OEFFENTLICH_POST = {}   # Präfix → (fn, herkunft)


def oeffentlich_post_anmelden(praefix, fn, herkunft=None):
    if not praefix.startswith("/api/"):
        raise ValueError("öffentliche POST-Adressen beginnen mit /api/")
    OEFFENTLICH_POST[praefix] = (fn, _herkunft(herkunft))


def oeffentlich_post_finden(pfad):
    return next((fn for p, (fn, _) in OEFFENTLICH_POST.items() if pfad.startswith(p)), None)


def anmeldungen_entfernen(mid):
    """Alles, was ein Modul angemeldet hat, wieder austragen (Modul scheitert beim Laden)."""
    for liste in (HINTERGRUND, MENUE, EINST_ZUSATZ, UEBERSICHT, KARTEN, GERAETETYPEN, KAMERA_FAEDEN, NACHRICHTEN_WEGE):
        liste[:] = [x for x in liste if x.get("herkunft") != mid]
    for k in [k for k, v in ROUTEN.items() if v["herkunft"] == mid]:
        del ROUTEN[k]
    for k in [k for k, v in OEFFENTLICH_POST.items() if v[1] == mid]:
        del OEFFENTLICH_POST[k]
    for tabelle in (EREIGNISSE, HAKEN):
        for k in list(tabelle):
            tabelle[k] = [x for x in tabelle[k] if x[1] != mid]
    ASSISTENT_SCHRITTE[:] = [s for s in ASSISTENT_SCHRITTE if s["herkunft"] != mid]

# ------------------------------------------------------------------ Hintergrundaufgaben
HINTERGRUND = []        # dicts: name, fn, herkunft


def aufgabe_anmelden(name, fn, herkunft=None):
    """Hintergrund-Faden, den der Kern beim Start startet (start.py). Stürzt er ab, startet er mit Pause neu."""
    HINTERGRUND.append({"name": str(name), "fn": fn, "herkunft": _herkunft(herkunft)})


def aufgaben_starten():
    for a in HINTERGRUND:
        name = f"modul-{a['herkunft']}-{a['name']}" if a["herkunft"] else a["name"]
        threading.Thread(target=_aufgabe_schleife, args=(a,), daemon=True, name=name[:40]).start()


def _aufgabe_schleife(a):
    pause = 5
    wer = f"Modul {a['herkunft']}: " if a["herkunft"] else ""
    while True:
        try:
            a["fn"]()
            return                          # Aufgabe ist von selbst fertig (z. B. abgeschaltet)
        except Exception as ex:             # noqa: BLE001 – ein Fehler darf den Faden nicht für immer beenden
            melde(f"{wer}Hintergrundaufgabe {a['name']} abgestürzt ({type(ex).__name__}: {str(ex)[:200]}) – "
                  f"Neustart in {pause} s")
        time.sleep(pause)
        pause = min(pause * 2, 600)


# ------------------------------------------------------------------ Adressen (Seiten, Formulare, JSON)
# Eine Anmeldung = Adresse + Recht. Der Webserver fragt hier zuerst; was (noch) nicht angemeldet ist, läuft über die
# alten if-Ketten in webserver.py und die Tabellen in rechte.py. Die Ketten werden kürzer, je mehr Bausteine zu
# Modulen werden (Schritt 8).
ROUTEN = {}             # (methode, ebene, pfad) → {"fn", "recht", "herkunft"};  ebene: "global", "kamera" (/k/<id>/…)
                        # oder "workspace" (/w/<id>/…)


class Umleitung:
    def __init__(self, ziel):
        self.ziel = ziel


class Anfrage:
    """Was eine angemeldete Seite über die Anfrage erfährt."""
    def __init__(self, handler, pfad, query, form=None, dateien=()):
        self.handler = handler
        self.pfad = pfad
        self.query_alle = query
        self.query = {k: v[0] for k, v in query.items()}
        self.formular_alle = form or {}
        self.form = {k: v[0].strip() for k, v in (form or {}).items()}
        self.dateien = list(dateien)
        k = _konto.get() or {}
        self.konto = k.get("name", "")
        self.ip = handler.client_address[0] if handler else ""
        self.workspace = _workspace_id.get()        # id bei Adressen /w/<id>/…, sonst None

    def wert(self, k):
        return self.form.get(k, "")


def route(methode, pfad, fn, recht, ebene="global", herkunft=None):
    """Adresse anmelden. fn(anfrage) → HTML (str), dict/list (JSON), (bytes, typ[, kopf]), Umleitung(ziel) oder None
    (fn hat selbst über anfrage.handler geantwortet). recht: ein Recht aus konten.RECHTE, ein Tupel davon, ALLE (jedes
    angemeldete Konto) oder CHEF."""
    if methode not in ("GET", "POST") or ebene not in ("global", "kamera", "workspace"):
        raise ValueError(f"route: unbekannte Methode/Ebene {methode}/{ebene}")
    ROUTEN[(methode, ebene, pfad)] = {"fn": fn, "recht": recht, "herkunft": _herkunft(herkunft)}


def route_finden(methode, pfad):
    """Angemeldete Adresse zu einem vollen Pfad (/…, /k/<id>/… oder /w/<id>/…) → Eintrag oder None."""
    if pfad.startswith("/w/"):
        return ROUTEN.get((methode, "workspace", workspace_pfad(pfad)[1]))
    rest, kamera = pfad_teilen(pfad)
    return ROUTEN.get((methode, "kamera" if kamera else "global", rest))


_workspace_id = contextvars.ContextVar("workspace", default=None)      # Workspace der laufenden Anfrage (/w/<id>/…)


def workspace_pfad(pfad):
    """/w/<id>/rest → (id, "/rest")"""
    teile = pfad.split("/", 3)
    return teile[2], "/" + (teile[3] if len(teile) > 3 else "")


def route_ausfuehren(handler, eintrag, methode, pfad, query, form=None, dateien=()):
    """Angemeldete Seite ausführen und die Antwort senden. Fehler → Fehlerseite + Protokoll (mit Herkunft)."""
    _workspace_id.set(None)
    voll = urllib.parse.urlparse(handler.path).path
    if voll.startswith("/w/"):
        wid = workspace_pfad(voll)[0]
        if not lade_workspace(wid):                 # unbekannt oder für dieses Konto gesperrt: gleiche Antwort
            return handler.senden(T("ws.unbekannt"), "text/plain; charset=utf-8", 404)
        _aktuell.set(None)
        _workspace_id.set(wid)
    try:
        erg = eintrag["fn"](Anfrage(handler, pfad, query, form, dateien))
    except Exception as ex:                 # noqa: BLE001
        wer = f"Modul {eintrag['herkunft']}" if eintrag["herkunft"] else "FloraSpec"
        melde(f"{wer}: Fehler auf {methode} {pfad}: {type(ex).__name__}: {str(ex)[:200]}")
        if not eintrag["herkunft"]:
            raise                           # alte Bausteine: wie bisher (Fehlerseite des Webservers)
        return handler.senden(seite(T("mod.fehler_titel"), f'<div class="karte"><h2>⚠ {T("mod.fehler_titel")}</h2>'
                                    f'<p>{T("mod.fehler_text", modul=html.escape(eintrag["herkunft"]))}</p></div>'), code=500)
    if erg is None:
        return None
    if isinstance(erg, Umleitung):
        return handler.weiter(erg.ziel)
    if isinstance(erg, (dict, list)):
        return handler.senden(json.dumps(erg, ensure_ascii=False), "application/json; charset=utf-8")
    if isinstance(erg, tuple):
        return handler.senden(erg[0], erg[1], kopf=erg[2] if len(erg) > 2 else ())
    return handler.senden(str(erg))


# ------------------------------------------------------------------ Menü
# Ein Menü-Block ist eine Funktion fn(m) → HTML-Stück (oder ""), m = Menü-Kontext (dict: kam, aktiv, kams, cfgs, k0).
# Reihenfolge: kleine Zahl = weiter oben. Bereiche: uebersicht, hilfe, konto.
MENUE = []              # dicts: bereich, reihenfolge, fn, herkunft
MENUE_BEREICHE = ("uebersicht", "hilfe", "konto")


def menue_anmelden(bereich, fn, reihenfolge=500, herkunft=None):
    if bereich not in MENUE_BEREICHE:
        raise ValueError(f"unbekannter Menübereich {bereich!r} (erlaubt: {', '.join(MENUE_BEREICHE)})")
    MENUE.append({"bereich": bereich, "reihenfolge": reihenfolge, "fn": fn, "herkunft": _herkunft(herkunft)})
    MENUE.sort(key=lambda x: x["reihenfolge"])


def menue_teile(bereich, m):
    teile = []
    for eintrag in MENUE:
        if eintrag["bereich"] != bereich:
            continue
        try:
            teile.append(eintrag["fn"](m) or "")
        except Exception as ex:             # noqa: BLE001 – ein kaputter Menüpunkt darf das Menü nicht zerstören
            if not eintrag["herkunft"]:
                raise
            melde(f"Modul {eintrag['herkunft']}: Fehler im Menü: {type(ex).__name__}: {str(ex)[:200]}")
    return "".join(teile)


# ------------------------------------------------------------------ Texte von Modulen für gemeinsame Stellen
# Titel von Einstellungs-Themen, Kategorien usw. holt der Kern über T() mit „kachel.“ + Thema. Module tragen solche Texte hier
# ein (je Sprache); T() schaut hier nach, wenn das Sprachpaket den Schlüssel nicht kennt.
ZUSATZ_TEXTE = {}       # code → {schlüssel: text}


def zusatz_texte(texte_je_sprache):
    for code, texte in texte_je_sprache.items():
        ZUSATZ_TEXTE.setdefault(code, {}).update(texte)


# Für floraspec.py --sprachen-pruefen: Kern-Module melden zusammengesetzte Textschlüssel (T("x." + name)) hier an.
SPRACH_SCHLUESSEL = []  # Funktionen → Menge von Schlüsseln


def sprachschluessel_anmelden(fn):
    SPRACH_SCHLUESSEL.append(fn)


# ------------------------------------------------------------------ Einstellungs-Themen
# Feste Themen stehen in EINST_KATEGORIEN (navigation.py). Angemeldete Themen kommen dazu: Sie stehen auf der Seite
# /system (für ganz FloraSpec), in der Seitenleiste, im Menü „Einstellungen“ und in der Suche.
EINST_ZUSATZ = []       # dicts: kat, thema, symbol, fn (→ HTML der Karten), recht, herkunft


def einst_thema_anmelden(kat, thema, symbol, fn, recht, herkunft=None, ort="s", nach=None):
    """ort "s": Thema auf /system (fn() → HTML); "k": auf der Einstellungsseite jeder Kamera (fn() → HTML, P() = die
    Kamera); "/pfad" bzw. "k:/pfad": nur ein Link auf eine eigene Seite (fn None). nach (Name oder Tupel, erster vorhandener gilt): in der Seitenleiste hinter
    diesem Thema (sonst am Ende der Kategorie)."""
    if not re.fullmatch(r"[a-z][a-z0-9_-]{1,60}", thema):
        raise ValueError(f"ungültiger Themenname {thema!r}")
    if recht is ALLE:
        raise ValueError("Einstellungs-Themen brauchen ein Recht (z. B. \"einstellungen\" oder \"system\")")
    if ort not in ("s", "k") and not ort.startswith(("/", "k:/")):
        raise ValueError(f"unbekannter Ort {ort!r}")
    EINST_ZUSATZ.append({"kat": kat, "thema": thema, "symbol": symbol, "fn": fn, "recht": recht, "herkunft": _herkunft(herkunft),
                         "ort": ort, "nach": nach})


_einst_meldungen = contextvars.ContextVar("einst_meldungen", default=None)


def einst_meldung(schluessel):
    """Meldung nach einem Formular auf der Einstellungs-/System-Seite (seite_system(meldungen={schluessel: (text, fehler)}))."""
    return (_einst_meldungen.get() or {}).get(schluessel, ("", False))


# ------------------------------------------------------------------ Fäden je Kamera
KAMERA_FAEDEN = []      # dicts: name, fn(kamera), herkunft – startet Kamera.starten() für jede Kamera


def kamera_faden_anmelden(name, fn, herkunft=None):
    KAMERA_FAEDEN.append({"name": name, "fn": fn, "herkunft": _herkunft(herkunft)})


def einst_zusatz_recht(thema):
    """Recht für ein angemeldetes Thema, sonst None."""
    return next((t["recht"] for t in EINST_ZUSATZ if t["thema"] == thema), None)


def einst_zusatz_html(ort="s"):
    """Karten aller angemeldeten Themen, die das Konto sehen darf (ort "s": für /system, "k": Einstellungen der Kamera)."""
    teile = []
    for t in EINST_ZUSATZ:
        if t["ort"] != ort or not darf_recht(t["recht"]) or not thema_sichtbar(t["thema"]):
            continue
        try:
            teile.append(thema(t["thema"], t["fn"]()))
        except Exception as ex:         # noqa: BLE001
            if not t["herkunft"]:
                raise
            melde(f"Modul {t['herkunft']}: Fehler im Einstellungs-Thema {t['thema']}: {type(ex).__name__}: {str(ex)[:200]}")
    return "".join(teile)


# ------------------------------------------------------------------ Übersicht
# ort "bloecke"/"kacheln": in der Übersicht jeder Kamera (frei anordenbar wie die festen Teile, anordnung.py), fn(kamera_id);
# ort "workspace": Karte auf der Seite eines Workspace, fn(workspace_id);
# ort "alle": Karte in der Übersicht aller Kameras (Startseite), fn(). fn → HTML oder "" (= gerade nichts zu zeigen).
UEBERSICHT = []         # dicts: ort, id, fn, herkunft
UEBERSICHT_ORTE = ("bloecke", "kacheln", "alle", "workspace")


def uebersicht_anmelden(ort, uid, fn, herkunft=None):
    if ort not in UEBERSICHT_ORTE:
        raise ValueError(f"unbekannter Ort {ort!r} (erlaubt: {', '.join(UEBERSICHT_ORTE)})")
    UEBERSICHT.append({"ort": ort, "id": uid, "fn": fn, "herkunft": _herkunft(herkunft)})


def uebersicht_ids(ort):
    return tuple(u["id"] for u in UEBERSICHT if u["ort"] == ort)


def uebersicht_teile(ort, *args):
    """{id: HTML} der angemeldeten Teile für diesen Ort. Fehler eines Moduls → Teil fehlt, Eintrag im Protokoll."""
    teile = {}
    for u in UEBERSICHT:
        if u["ort"] != ort:
            continue
        try:
            teile[u["id"]] = u["fn"](*args) or ""
        except Exception as ex:             # noqa: BLE001
            if not u["herkunft"]:
                raise
            melde(f"Modul {u['herkunft']}: Fehler in der Übersicht ({u['id']}): {type(ex).__name__}: {str(ex)[:200]}")
    return teile


# ------------------------------------------------------------------ Einfache Ansicht (deklarative Karten)
# Module liefern Daten, keine HTML: fn() → Liste von Karten (dicts), der Kern zeichnet sie (einfach.py, einfach_karte_html)
# – und später zeichnet die Android-App dieselben Karten aus /einfach/karten.json, ohne Modul-Code. Aufbau einer Karte:
#   {"titel": "WLAN-Wächter", "symbol": "📡", "untertitel": "Zelt 1",
#    "ampeln": [{"name": "Zelt", "stufe": "gruen|gelb|rot|grau", "wert": "zu", "wort": "passt",
#                "zeichen": "✓", "richtwert": "…", "tun": "Zelt schließen"}],
#    "text": "…", "knopf": {"text": "Öffnen", "ziel": "/m/wlan/"}}
# Alles ist Klartext (wird maskiert). Fehlt "zeichen", nimmt der Kern eins passend zur Stufe (Farbe nie allein).
KARTEN = []             # dicts: fn, herkunft


def karten_anmelden(fn, herkunft=None):
    KARTEN.append({"fn": fn, "herkunft": _herkunft(herkunft)})


def karten_daten():
    """Alle Karten der angemeldeten Quellen (geprüft und bereinigt). Fehler einer Quelle → ihre Karten fehlen."""
    erg = []
    for q in KARTEN:
        try:
            liste = q["fn"]() or []
            if isinstance(liste, dict):
                liste = [liste]
            erg.extend(karte_bereinigen(k, q["herkunft"]) for k in liste if isinstance(k, dict))
        except Exception as ex:             # noqa: BLE001
            if not q["herkunft"]:
                raise
            melde(f"Modul {q['herkunft']}: Fehler in einer Karte der einfachen Ansicht: {type(ex).__name__}: {str(ex)[:200]}")
    return erg


def karte_bereinigen(k, herkunft=""):
    """Nur bekannte Felder, alles als Text, Stufen aus der festen Liste."""
    text = lambda v, n=200: str(v)[:n] if v is not None else ""
    ampeln = []
    for a in k.get("ampeln") or []:
        if isinstance(a, dict):
            stufe = a.get("stufe") if a.get("stufe") in ("gruen", "gelb", "rot", "grau") else "grau"
            ampeln.append({"name": text(a.get("name"), 60), "stufe": stufe, "wert": text(a.get("wert"), 40),
                           "wort": text(a.get("wort"), 40), "zeichen": text(a.get("zeichen"), 3) or KARTEN_ZEICHEN[stufe],
                           "richtwert": text(a.get("richtwert")), "tun": text(a.get("tun"), 300)})
    knopf = k.get("knopf") if isinstance(k.get("knopf"), dict) else None
    if knopf:
        knopf = {"text": text(knopf.get("text"), 60), "ziel": sicheres_ziel(text(knopf.get("ziel"), 300))}
    return {"titel": text(k.get("titel"), 80), "symbol": text(k.get("symbol"), 4), "untertitel": text(k.get("untertitel"), 120),
            "ampeln": ampeln, "text": text(k.get("text"), 600), "knopf": knopf, "herkunft": herkunft}


KARTEN_ZEICHEN = {"gruen": "✓", "gelb": "!", "rot": "‼", "grau": "–"}


# ------------------------------------------------------------------ Gerätetypen (Seite Gerätestatus)
# fn() → Liste von Geräten: {"id", "name", "symbol", "zeilen": [{"titel", "wert", "stufe": 0|1|2|None, "hinweis"}]}
# (Klartext, wird maskiert; Stufe 0 gut / 1 Achtung / 2 Problem). Alte Bausteine dürfen statt "zeilen" fertiges "html"
# liefern (nur herkunft ""). Jedes Gerät wird ein Reiter auf /geraete.
GERAETETYPEN = []       # dicts: typ, fn, recht, herkunft


def geraetetyp_anmelden(typ, fn, recht, herkunft=None):
    GERAETETYPEN.append({"typ": typ, "fn": fn, "recht": recht, "herkunft": _herkunft(herkunft)})


def geraete_liste():
    """[(reiter-id, Reitertitel, HTML)] aller angemeldeten Geräte, die das Konto sehen darf."""
    erg = []
    for g in GERAETETYPEN:
        if not darf_recht(g["recht"]):
            continue
        try:
            for d in g["fn"]() or []:
                rid = f'{g["typ"]}-{d["id"]}'
                titel = f'{html.escape(str(d.get("symbol") or "🔧"))} {html.escape(str(d.get("name") or d["id"]))}'
                if "html" in d and (not g["herkunft"] or g["herkunft"] in BAUSTEIN_GELADEN):   # Kern + Kern-Module
                    inhalt = d["html"]
                else:
                    inhalt = (f'<h3 style="margin-top:0">{titel}</h3>' + tabelle([
                        zeile(html.escape(str(z.get("titel", ""))), html.escape(str(z.get("wert", ""))),
                              z.get("stufe") if z.get("stufe") in (0, 1, 2) else None, html.escape(str(z.get("hinweis") or "")))
                        for z in d.get("zeilen") or [] if isinstance(z, dict)]))
                erg.append((rid, titel, inhalt))
        except Exception as ex:             # noqa: BLE001
            if not g["herkunft"]:
                raise
            melde(f"Modul {g['herkunft']}: Fehler beim Gerätestatus ({g['typ']}): {type(ex).__name__}: {str(ex)[:200]}")
    return erg


# ------------------------------------------------------------------ Ereignisse
# ausloesen("foto.neu", kamera="kamera-1", …) legt das Ereignis in eine Warteschlange; ein eigener Faden reicht es an alle
# weiter, die es abonniert haben – so hält ein langsames Modul nie Foto, Messung oder Webseite auf.
# Kern-Ereignisse (API 1): foto.neu (kamera, zeit, anzahl), durchgang.gestartet (kamera), durchgang.abgeschlossen
# (kamera, name), stunde, tag (datum), module.geladen (module). Module dürfen eigene auslösen („<modul>.<was>“).
EREIGNISSE = {}         # art → [(fn, herkunft)]
_ereignis_schlange = None


def ereignis_anmelden(art, fn, herkunft=None):
    EREIGNISSE.setdefault(str(art), []).append((fn, _herkunft(herkunft)))


def ausloesen(art, **daten):
    global _ereignis_schlange
    if not EREIGNISSE.get(art):
        return
    if _ereignis_schlange is None:
        import queue
        _ereignis_schlange = queue.Queue(maxsize=1000)
        threading.Thread(target=_ereignisse_verteilen, daemon=True, name="ereignisse").start()
    try:
        _ereignis_schlange.put_nowait((art, daten))
    except Exception:                       # noqa: BLE001 – voll (hängt jemand?): Ereignis fällt weg statt zu blockieren
        melde(f"Ereignis {art} verworfen – Warteschlange voll")


def _ereignisse_verteilen():
    while True:
        art, daten = _ereignis_schlange.get()
        for fn, herkunft in list(EREIGNISSE.get(art, [])):
            try:
                fn(dict(daten, art=art))
            except Exception as ex:         # noqa: BLE001
                wer = f"Modul {herkunft}" if herkunft else "FloraSpec"
                melde(f"{wer}: Fehler bei Ereignis {art}: {type(ex).__name__}: {str(ex)[:200]}")


def _taktgeber():
    """Ereignisse „stunde“ und „tag“ (zur vollen Stunde bzw. nach Mitternacht)."""
    zuletzt = datetime.now()
    while True:
        time.sleep(20)
        jetzt = datetime.now()
        if jetzt.hour != zuletzt.hour:
            ausloesen("stunde", stunde=jetzt.hour)
        if jetzt.date() != zuletzt.date():
            ausloesen("tag", datum=jetzt.date().isoformat())
        zuletzt = jetzt


aufgabe_anmelden("taktgeber", _taktgeber)
