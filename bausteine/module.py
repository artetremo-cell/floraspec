# Baustein von FloraSpec: Module – Modulverwaltung und Lader (modularer Umbau, Schritt 4).
# Kein eigenständiges Modul: floraspec.py lädt alle Bausteine der Reihe nach in einen gemeinsamen
# Namensraum (wie früher die eine große Datei). Reihenfolge und Übersicht: bausteine/README.md
#
# Ein Modul ist ein Ordner mit modul.json (Steckbrief), __init__.py (einrichten(fs)) und optional sprachen/, web/ …
# Es liegt mitgeliefert in <Programm>/module/<id>/ (seit 1.13 nur noch das Demo-Modul) oder installiert (.fsmod = ZIP,
# hochgeladen oder aus dem Katalog) in <Daten>/module_installiert/<id>/.
# Beim Start: Signatur/Vertrauen prüfen, API-Version und Abhängigkeiten prüfen, nach Abhängigkeiten sortiert laden und
# einrichten(fs) aufrufen. Ein Fehler schaltet nur das eine Modul (und was davon abhängt) ab, FloraSpec läuft weiter.
# Installieren, Entfernen, Ein/Aus → Neustart (heißes Nachladen von Python-Code ist fehleranfällig).
# Entwurf: Unterlagen/modular-umbau/ENTWURF-2-API.md. Signatur-Inhalt: floraspec_kern/modulpaket.py.

from floraspec_kern import ed25519 as _ed25519, modulpaket as _modulpaket

MODUL_API = "1.5"           # 1.1: Workspaces, Messwerte, Geräte, Zeitleiste, Meldungen; 1.2: Assistent-Schritte; 1.3: Meldewege; 1.4: Skripte (fs.skript); 1.5: fs.lan_post, fs.usb
# öffentlicher Teil des offiziellen Modul-Schlüssels (privater Teil nur beim Entwickler, nie im Repo)
MODUL_SCHLUESSEL_OFFIZIELL = "30ce1b2acebebef756b8b0a6bdab7e1616e203a14e1dad97945041c28dd76c5e"
MODUL_ORDNER = BASIS / "module"
MODULE_MITGELIEFERT = ("demo",)         # was das Programm selbst mitbringt – alles andere kommt aus dem Katalog
# Bis 1.12 mitgeliefert, seit 1.13 nur im Katalog: beim ersten Start nach dem Update übernimmt module_umzug() die,
# die an waren (aus dem alten Programmordner oder der Git-Geschichte – ohne Internet), sonst Karte „aus dem Katalog holen“
MODULE_FRUEHER_MITGELIEFERT = ("kamera", "blatt", "beschnitt", "brand", "display", "einbinden", "freecam", "sensoren",
                               "smarthome", "steckdosen", "telegram", "tracker", "verbund", "wlan_waechter")
MODULE_FRUEHER_AUS = ("wlan_waechter",)  # war ab Werk aus
# vorerst zurückgezogen (nicht im Katalog): beim Umzug nur übernehmen, wenn es wirklich an war
MODULE_ZURUECKGEZOGEN = ("wlan_waechter",)
MODULE_FRUEHER_TEIL_VON = {"blatt": "kamera"}    # war bis 1.12 Teil der Kamera: an, wenn die Kamera an war
# Kern-Module, die ältere Fassungen dieses Kerns nicht mehr kennen (Kamera 1.0 rief die Blattmessung noch im Kern auf)
MODUL_MINDESTENS = {"kamera": "1.1.0", "beschnitt": "1.1.0"}


def modul_zu_alt(mid, version):
    """Läuft diese Fassung eines offiziellen Moduls mit diesem Kern nicht mehr? (Update aus dem Katalog nötig)"""
    mindestens = MODUL_MINDESTENS.get(mid)
    return bool(mindestens) and _modulpaket.version_tupel(str(version)) < _modulpaket.version_tupel(mindestens)
MODUL_INSTALLIERT = DATEN / "module_installiert"
MODUL_DATEN = DATEN / "module_daten"
MODUL_ZUSTAND = DATEN / "module.json"
MODUL_UPLOAD_MAX = 20_000_000           # .fsmod-Datei
MODUL_ENTPACKT_MAX = 60_000_000         # Summe aller Dateien im Modul
MODUL_DATEIEN_MAX = 3000
MODUL_ID = re.compile(r"[a-z][a-z0-9_]{1,31}")
MODUL_RECHTE_ERLAUBT = set()            # wird in module_laden() gesetzt (RECHTE + ALLE + CHEF + Rechte der Module)
MODUL_RECHTE_NEU = []                   # Rechte, die geladene Module angemeldet haben (Gruppe „Module“)
MODUL_EINRICHTEN_SEKUNDEN = float(os.environ.get("FLORASPEC_MODUL_EINRICHTEN_S") or 20)
_RECHTE_FEST = None

MODULE = {}             # id → Eintrag (dict), alle gefundenen Module mit Zustand
MODUL_MENUE = []        # dicts: id, titel, pfad, symbol, recht
MODUL_FAQ = []          # dicts: id, key, frage, antwort
MODUL_ANLEITUNGEN = []  # dicts: id, key, titel, text
_modul_zustand_sperre = threading.Lock()


class ModulFehler(Exception):
    pass


# ------------------------------------------------------------------ Zustand (an/aus, Bestätigungen)
def modul_zustand():
    """module.json: {"module": {id: {"an", "bestaetigt"}}, "assistent": {…}} – unbrauchbare Einträge zählen als „nicht da“."""
    z = json_lesen(MODUL_ZUSTAND, {})
    if not isinstance(z, dict) or not isinstance(z.get("module"), dict):
        return {"module": {}}
    z["module"] = {mid: e for mid, e in z["module"].items() if isinstance(e, dict)}
    return z


def modul_zustand_aendern(mid, **werte):
    with _modul_zustand_sperre:
        z = modul_zustand()
        eintrag = z["module"].setdefault(mid, {})
        for k, v in werte.items():
            if v is None:
                eintrag.pop(k, None)
            else:
                eintrag[k] = v
        json_schreiben(MODUL_ZUSTAND, z)


# ------------------------------------------------------------------ Dateien, Steckbrief, Vertrauen
# Legen Windows und macOS beim Ansehen eines Ordners von selbst an – deswegen soll kein Modul ausfallen
SYSTEM_DATEIEN = ("Thumbs.db", "desktop.ini", ".DS_Store")


def modul_dateien(ordner):
    """{relativer Pfad: Bytes} aller Dateien im Modulordner. Verknüpfungen sind nicht erlaubt."""
    dateien, summe = {}, 0
    for f in sorted(ordner.rglob("*")):
        if f.name in SYSTEM_DATEIEN and not f.is_symlink():
            continue
        rel = f.relative_to(ordner).as_posix()
        if f.is_symlink():
            raise ModulFehler(TS("mod.f_verknuepfung", datei=rel))
        if f.is_file():
            if not _modulpaket.pfad_ok(rel):
                raise ModulFehler(TS("mod.f_dateiname", datei=rel))
            dateien[rel] = f.read_bytes()
            summe += len(dateien[rel])
            if summe > MODUL_ENTPACKT_MAX or len(dateien) > MODUL_DATEIEN_MAX:
                raise ModulFehler(TS("mod.f_zu_gross"))
    return dateien


def _mehrsprachig(wert, standard=""):
    if isinstance(wert, dict):
        for code in (SPRACHE["code"], "en", "de"):
            if isinstance(wert.get(code), str):
                return wert[code]
        return next((v for v in wert.values() if isinstance(v, str)), standard)
    return wert if isinstance(wert, str) else standard


def modul_steckbrief(dateien):
    """modul.json lesen und prüfen → dict. Fehler → ModulFehler."""
    if "modul.json" not in dateien or "__init__.py" not in dateien:
        raise ModulFehler(TS("mod.f_aufbau"))
    try:
        m = json.loads(dateien["modul.json"].decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as e:
        raise ModulFehler(TS("mod.f_steckbrief", fehler=str(e)[:200]))
    if not isinstance(m, dict) or not MODUL_ID.fullmatch(str(m.get("id", ""))):
        raise ModulFehler(TS("mod.f_id"))
    if not m.get("name") or not m.get("version") or not m.get("api"):
        raise ModulFehler(TS("mod.f_felder"))
    for feld in ("braucht", "kann"):
        if not isinstance(m.get(feld, {}), dict) or not all(MODUL_ID.fullmatch(str(k)) for k in m.get(feld, {})):
            raise ModulFehler(TS("mod.f_abhaengigkeit"))
    if not isinstance(m.get("berechtigungen", []), list):
        raise ModulFehler(TS("mod.f_felder"))
    if not isinstance(m.get("pakete", []), list) or not all(isinstance(x, str) for x in m.get("pakete", [])):
        raise ModulFehler(TS("mod.f_felder"))
    b = m.get("bausteine", [])
    if not isinstance(b, list) or not all(isinstance(x, str) and x.endswith(".py") and x in dateien for x in b):
        raise ModulFehler(TS("mod.f_bausteine"))
    return m


def modul_vertrauen(dateien):
    """Signaturen prüfen → {"stufe": offiziell|geprueft|entwickler|fremd, "schluessel", "kennung", "kaputt"}.
    kaputt = es gab eine Signatur, aber keine passt zum Inhalt (verändert oder gefälscht)."""
    inhalt = _modulpaket.inhalt(dateien)
    erg = {"stufe": "fremd", "schluessel": "", "kennung": _modulpaket.kennung(inhalt), "kaputt": False}
    try:
        roh = json.loads(dateien.get(_modulpaket.SIGNATUR_DATEI, b"{}").decode("utf-8"))
        signaturen = roh.get("signaturen", []) if isinstance(roh, dict) else []
    except (ValueError, UnicodeDecodeError):
        signaturen = [None]
    gueltig = []
    for s in signaturen if isinstance(signaturen, list) else [None]:
        try:
            art, pk, sig = s["art"], bytes.fromhex(s["schluessel"]), bytes.fromhex(s["signatur"])
            if art in _modulpaket.ARTEN and _ed25519.pruefen(pk, _modulpaket.nachricht(inhalt, art), sig):
                gueltig.append((art, pk.hex()))
                continue
        except (TypeError, KeyError, ValueError):
            pass
        erg["kaputt"] = True
    if ("autor", MODUL_SCHLUESSEL_OFFIZIELL) in gueltig:
        erg.update(stufe="offiziell", schluessel=MODUL_SCHLUESSEL_OFFIZIELL, kaputt=False)
    elif ("geprueft", MODUL_SCHLUESSEL_OFFIZIELL) in gueltig:
        erg.update(stufe="geprueft", schluessel=MODUL_SCHLUESSEL_OFFIZIELL, kaputt=False)
    elif any(a == "autor" for a, _ in gueltig):
        erg.update(stufe="entwickler", schluessel=next(pk for a, pk in gueltig if a == "autor"))
    return erg


def modul_bestaetigt(eintrag, zustand):
    """Braucht dieses Modul (noch) eine Bestätigung des Chefs? True = darf laufen."""
    v = eintrag["vertrauen"]
    if v["stufe"] in ("offiziell", "geprueft"):
        return True
    b = zustand.get("bestaetigt") or {}
    if v["stufe"] == "entwickler":
        return b.get("schluessel") == v["schluessel"]
    return b.get("kennung") == v["kennung"]


def _verdraengt(neu, alt):
    """Darf das installierte Modul neu das mitgelieferte alt mit derselben id ersetzen? Nur mit höherer Version – und ein
    offizielles nur durch ein brauchbares offizielles: Beschädigte oder fremde Dateien schalten nie ein mitgeliefertes ab."""
    if not alt["steckbrief"]:
        return True
    if not neu["steckbrief"] or neu["fehler"]:
        return False
    if alt["vertrauen"]["stufe"] == "offiziell" and not alt["fehler"] and (
            neu["vertrauen"]["stufe"] != "offiziell" or not _api_passt(neu["steckbrief"].get("api"))):
        return False
    return (_modulpaket.version_tupel(neu["steckbrief"]["version"])
            > _modulpaket.version_tupel(alt["steckbrief"]["version"]))


def module_finden():
    """Alle Modulordner einlesen (mitgeliefert + installiert; gleiche id → siehe _verdraengt)."""
    gefunden = {}
    for quelle, wurzel in (("mitgeliefert", MODUL_ORDNER), ("installiert", MODUL_INSTALLIERT)):
        if not wurzel.is_dir():
            continue
        for ordner in sorted(p for p in wurzel.iterdir() if p.is_dir() and not p.name.startswith((".", "_"))):
            if quelle == "mitgeliefert" and ordner.name not in MODULE_MITGELIEFERT:
                continue                    # Reste früher mitgelieferter Module (z. B. nur __pycache__): module_umzug()
            eintrag = {"id": ordner.name, "ordner": ordner, "quelle": quelle, "steckbrief": {}, "status": "fehler",
                       "fehler": "", "vertrauen": {"stufe": "fremd", "schluessel": "", "kennung": "", "kaputt": False}}
            try:
                dateien = modul_dateien(ordner)
                eintrag["steckbrief"] = m = modul_steckbrief(dateien)
                if m["id"] != ordner.name:
                    raise ModulFehler(TS("mod.f_ordnername", id=m["id"]))
                eintrag["vertrauen"] = modul_vertrauen(dateien)
            except (ModulFehler, OSError, ValueError) as e:
                eintrag["fehler"] = e.args[0] if isinstance(e, ModulFehler) else str(e)
            alt = gefunden.get(ordner.name)
            if alt and not _verdraengt(eintrag, alt):
                alt["ungenutzt"] = eintrag["fehler"] or str(eintrag["steckbrief"].get("version", "?"))
                continue
            gefunden[ordner.name] = eintrag
    return gefunden


# ------------------------------------------------------------------ Kern-Module (Schritt 8)
# Ein offizielles Modul darf in modul.json "bausteine": ["datei.py", …] nennen. Diese Dateien laufen dann wie Bausteine
# im gemeinsamen Namensraum (voller Zugriff auf alles im Kern) und werden VOR main() geladen – so wurden die alten
# Bausteine zu Modulen, ohne sie neu zu schreiben. Fremde Module dürfen das nie (nur die Schnittstelle fs).
# Ist ein Kern-Modul aus, existieren seine Namen nicht: Der Kern fragt modul_an(id) oder benutzt Haken (einhaengen.py).
BAUSTEIN_STATUS = {}    # id → (status, fehler) für module_laden()
_GEFUNDEN_BEIM_START = {}


# Kern-Listen, in die Kern-Module beim Laden direkt eintragen – scheitert ein Modul, wird alles zurückgenommen
_KERN_SAMMLUNGEN = ("STANDARD", "HILFE_THEMEN", "FAQ_THEMEN", "NUR_ERWEITERT", "USB_VERWENDUNGEN", "NOTFALL_NACHRICHTEN",
                    "SPRACH_SCHLUESSEL")


def _namensraum_merken(ns):
    return dict(ns), {n: copy.copy(ns[n]) for n in _KERN_SAMMLUNGEN if n in ns}


def _namensraum_zuruecksetzen(ns, vorher):
    """Namen, die ein gescheitertes Kern-Modul angelegt oder überschrieben hat, und seine Einträge in den Kern-Listen
    zurücknehmen (Listen bleiben dieselben Objekte – andere Bausteine halten Verweise darauf)."""
    namen, sammlungen = vorher
    for n in [n for n in ns if n not in namen]:
        del ns[n]
    for n, wert in namen.items():
        if ns.get(n) is not wert:
            ns[n] = wert
    for n, alt in sammlungen.items():
        ziel = ns[n]
        if isinstance(ziel, list):
            ziel[:] = alt
        else:
            ziel.clear()
            ziel.update(alt)


def _ordner_als_paket(ordner):
    """Modulordner → .fsmod-Bytes (für modul_installieren, das alles noch einmal prüft)."""
    puffer = io.BytesIO()
    with zipfile.ZipFile(puffer, "w", zipfile.ZIP_DEFLATED) as z:
        for name, daten in modul_dateien(ordner).items():
            z.writestr(name, daten)
    return puffer.getvalue()


def _paket_aus_git(mid):
    """Git-Installation: das Modul so, wie es vor dem Umzug in den Katalog im Programm lag (lokale Geschichte, offline).
    → .fsmod-Bytes oder None."""
    if not (BASIS / ".git").exists() or not shutil.which("git"):
        return None

    def git_roh(*args):
        r = subprocess.run(["git", "-C", str(BASIS), *args], capture_output=True, timeout=60,
                           env=dict(os.environ, GIT_TERMINAL_PROMPT="0", LC_ALL="C"), **OHNE_FENSTER)
        if r.returncode:
            raise OSError(r.stderr.decode("utf-8", "replace")[-200:])
        return r.stdout

    try:
        weg = git_roh("log", "-1", "--format=%H", "--diff-filter=D", "--", f"module/{mid}/modul.json").decode().strip()
        if not weg:
            return None
        namen = [n for n in git_roh("ls-tree", "-r", "-z", "--name-only", f"{weg}^", "--", f"module/{mid}/").decode(
            "utf-8").split("\0") if n]
        puffer = io.BytesIO()
        with zipfile.ZipFile(puffer, "w", zipfile.ZIP_DEFLATED) as z:
            for n in namen:
                z.writestr(n[len(f"module/{mid}/"):], git_roh("cat-file", "blob", f"{weg}^:{n}"))
        return puffer.getvalue() if namen else None
    except (OSError, subprocess.SubprocessError, UnicodeDecodeError):
        return None


def _alte_installation():
    """Lief hier schon ein FloraSpec (Konten, Modul-Zustand oder Kameradaten)? Eine neue Installation hat noch nichts davon."""
    if MODUL_ZUSTAND.exists() or KAMERA_ORDNER.is_dir():
        return True
    try:
        return bool(json.loads(text_lesen(CONFIG)).get("konten")) if CONFIG.exists() else False
    except (ValueError, AttributeError, OSError):
        return True                         # kaputte config.json: lieber übernehmen als etwas verlieren


def module_umzug():
    """Einmal nach dem Update auf 1.13: Früher mitgelieferte Module werden installierte Module, an/aus bleibt, wie es
    war – damit sich nichts ändert, obwohl das Programm sie nicht mehr mitbringt. Was sich nicht übernehmen lässt
    (Windows: der Installer räumt den Programmordner), steht auf der Karte „aus dem Katalog nachholen“, wenn es an war.
    Neue Installationen bekommen nur das Grundprogramm."""
    z = modul_zustand()
    if z.get("umzug"):
        return
    erledigt = {"zeit": datetime.now().replace(microsecond=0).isoformat(), "fehlend": []}
    if _alte_installation():                # sonst: neue Installation, nichts umzuziehen
        for mid in MODULE_FRUEHER_MITGELIEFERT:
            vorher = MODULE_FRUEHER_TEIL_VON.get(mid, mid)
            war_an = bool(z["module"].get(vorher, {}).get("an", vorher not in MODULE_FRUEHER_AUS))
            if (MODUL_INSTALLIERT / mid).is_dir() or (mid in MODULE_ZURUECKGEZOGEN and not war_an):
                continue
            rest = MODUL_ORDNER / mid
            for quelle, holen in (("Programmordner", lambda: _ordner_als_paket(rest) if (rest / "modul.json").is_file() else None),
                                  ("Git-Geschichte", lambda: _paket_aus_git(mid))):
                try:
                    paket = holen()
                    if paket and modul_vertrauen_paket(paket) == "offiziell":
                        modul_installieren(paket)
                        modul_zustand_aendern(mid, an=war_an)       # an/aus wie vorher (Installieren schaltet sonst an)
                        melde(f"Modul {mid} übernommen ({'an' if war_an else 'aus'}; seit 1.13 nicht mehr mitgeliefert, "
                              f"Quelle: {quelle})")
                        break
                except (ModulFehler, OSError, ValueError) as ex:
                    melde(f"Modul {mid}: Übernahme aus {quelle} fehlgeschlagen – {ex}")
            else:
                if war_an:
                    erledigt["fehlend"].append(mid)
    for mid in MODULE_FRUEHER_MITGELIEFERT:  # Reste im Programmordner (Git lässt __pycache__ stehen)
        if mid not in MODULE_MITGELIEFERT and (MODUL_ORDNER / mid).is_dir():
            shutil.rmtree(MODUL_ORDNER / mid, ignore_errors=True)
    MODUL_ZUSTAND.parent.mkdir(parents=True, exist_ok=True)     # neue Installation: daten/ gibt es noch nicht
    with _modul_zustand_sperre:
        z = modul_zustand()
        z["umzug"] = erledigt
        json_schreiben(MODUL_ZUSTAND, z)
    if erledigt["fehlend"]:
        melde(f"Module nicht mehr mitgeliefert, bitte aus dem Katalog holen: {', '.join(erledigt['fehlend'])}")


def module_umzug_fehlend():
    """Früher mitgelieferte Module, die nach dem Update noch fehlen (Windows: Installer räumt den Ordner leer)."""
    return [m for m in (modul_zustand().get("umzug") or {}).get("fehlend", []) if not (MODUL_INSTALLIERT / m).is_dir()]


def module_umzug_vergessen():
    with _modul_zustand_sperre:
        z = modul_zustand()
        if isinstance(z.get("umzug"), dict):
            z["umzug"]["fehlend"] = []
            json_schreiben(MODUL_ZUSTAND, z)


def modul_vertrauen_paket(zip_bytes):
    """Vertrauensstufe eines .fsmod (ohne zu installieren) – "" bei unlesbarem Paket."""
    try:
        with zipfile.ZipFile(io.BytesIO(zip_bytes)) as z:
            return modul_vertrauen({i.filename: z.read(i) for i in z.infolist() if not i.is_dir()})["stufe"]
    except (zipfile.BadZipFile, ValueError, OSError):
        return ""


def bausteinmodule_laden(namensraum, alle=False):
    """floraspec.py, nach den Bausteinen: Kern-Module, die an sind, in den Namensraum laden (alle=True: auch die
    ausgeschalteten, z. B. für --sprachen-pruefen). Fehler schalten nur das Modul ab."""
    if not alle:
        try:
            module_umzug()
        except Exception as ex:             # noqa: BLE001 – der Umzug darf den Start nie verhindern
            melde(f"Modul-Umzug fehlgeschlagen: {type(ex).__name__}: {ex}")
    gefunden = module_finden()
    _GEFUNDEN_BEIM_START.clear()
    _GEFUNDEN_BEIM_START.update(gefunden)
    zustand = modul_zustand()["module"]
    BAUSTEIN_STATUS.clear()
    kandidaten = set()
    for mid, e in gefunden.items():
        m = e["steckbrief"]
        if e["fehler"] or not m.get("bausteine"):
            continue
        if e["vertrauen"]["stufe"] != "offiziell":
            BAUSTEIN_STATUS[mid] = ("fehler", TS("mod.f_kern_fremd"))
        elif not _api_passt(m.get("api")):
            BAUSTEIN_STATUS[mid] = ("fehler", TS("mod.f_api", api=m.get("api"), kern=MODUL_API))
        elif alle or zustand.get(mid, {}).get("an", m.get("standard_an", True)):
            if modul_zu_alt(mid, m["version"]):
                BAUSTEIN_STATUS[mid] = ("fehler", TS("mod.f_zu_alt", version=m["version"], mindestens=MODUL_MINDESTENS[mid]))
            else:
                kandidaten.add(mid)
        else:
            BAUSTEIN_STATUS[mid] = ("aus", "")
    while True:                             # Abhängigkeiten: nur andere Kern-Module (normale laden erst in main())
        weg = set()
        for mid in kandidaten:
            for dep, bed in gefunden[mid]["steckbrief"].get("braucht", {}).items():
                if dep not in kandidaten or not _modulpaket.version_passt(gefunden[dep]["steckbrief"]["version"], bed):
                    BAUSTEIN_STATUS[mid] = ("abhaengig", TS("mod.f_braucht", modul=dep, bedingung=bed or ""))
                    weg.add(mid)
                    break
        if not weg:
            break
        kandidaten -= weg
    reihe, kreis = modul_reihenfolge({mid: gefunden[mid]["steckbrief"] for mid in kandidaten})
    for mid in kreis:
        BAUSTEIN_STATUS[mid] = ("fehler", TS("mod.f_kreis"))
    for mid in reihe:
        e = gefunden[mid]
        if any(BAUSTEIN_STATUS.get(d, ("an",))[0] != "an" for d in e["steckbrief"].get("braucht", {})):
            BAUSTEIN_STATUS[mid] = ("abhaengig", TS("mod.f_braucht_fehler"))
            continue
        _LADE_HERKUNFT[0] = mid
        vorher = _namensraum_merken(namensraum)
        try:
            for datei in e["steckbrief"]["bausteine"]:
                pfad = e["ordner"] / datei
                exec(compile(pfad.read_text(encoding="utf-8"), str(pfad), "exec"), namensraum)
            zusatz_texte(_modul_sprachdateien(e["ordner"]))
        except Exception as ex:             # noqa: BLE001 – ein kaputtes Modul darf FloraSpec nicht mitreißen
            anmeldungen_entfernen(mid)
            _namensraum_zuruecksetzen(namensraum, vorher)
            BAUSTEIN_STATUS[mid] = ("fehler", f"{type(ex).__name__}: {str(ex)[:300]}")
            melde(f"Modul {mid} abgeschaltet – Fehler beim Laden: {BAUSTEIN_STATUS[mid][1]}")
            continue
        finally:
            _LADE_HERKUNFT[0] = ""
        BAUSTEIN_STATUS[mid] = ("an", "")
        BAUSTEIN_GELADEN[mid] = e["steckbrief"]["version"]


def _modul_sprachdateien(ordner):
    texte = {}
    for f in sorted((ordner / "sprachen").glob("*.json")) if (ordner / "sprachen").is_dir() else ():
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
            if isinstance(d, dict):
                texte[f.stem] = {k: v for k, v in d.items() if isinstance(v, str) and not k.startswith("_")}
        except (OSError, ValueError):
            melde(f"Sprachdatei {f} wird ignoriert")
    return texte


# ------------------------------------------------------------------ Laden
def _api_passt(text):
    try:
        haupt, neben = (int(x) for x in (str(text).split(".") + ["0"])[:2])
        k_haupt, k_neben = (int(x) for x in MODUL_API.split("."))
    except ValueError:
        return False
    return haupt == k_haupt and neben <= k_neben


def modul_reihenfolge(steckbriefe):
    """{id: modul.json} → (Ladereihenfolge, Module in einem Kreis). „braucht“ gilt streng: Brauchen sich Module gegenseitig,
    stehen sie in kreis. „kann“ ist nur ein Wunsch (zuerst laden, wenn es geht) – zwei Module dürfen sich gegenseitig
    kennen, z. B. kamera und freecam."""
    vor = {mid: {d for d in m.get("braucht", {}) if d in steckbriefe} for mid, m in steckbriefe.items()}

    def erreichbar_von(start):
        gesehen, offen = set(), [start]
        while offen:
            for d in vor[offen.pop()] - gesehen:
                gesehen.add(d)
                offen.append(d)
        return gesehen
    kreis = {mid for mid in vor if mid in erreichbar_von(mid)}
    for mid in sorted(steckbriefe):
        for d in steckbriefe[mid].get("kann", {}):
            if d in vor and d != mid and mid not in erreichbar_von(d):
                vor[mid].add(d)
    reihe, offen = [], sorted(set(vor) - kreis)
    while offen:
        mid = next((x for x in offen if not (vor[x] - kreis) & set(offen)), None)
        if mid is None:             # kann nicht vorkommen (Kreise sind oben aussortiert) – lieber laden als hängen
            return reihe + offen, kreis
        offen.remove(mid)
        reihe.append(mid)
    return reihe, kreis


def module_laden():
    """Beim Start: alle Module finden, prüfen und einrichten. Meldet Fehler ins Protokoll, bricht nie ab."""
    global MODUL_RECHTE_ERLAUBT, RECHTE, RECHTE_GRUPPEN, _RECHTE_FEST
    if _RECHTE_FEST is None:
        _RECHTE_FEST = RECHTE_GRUPPEN
    MODUL_RECHTE_ERLAUBT = set(RECHTE) | {ALLE, CHEF}
    MODUL_RECHTE_NEU.clear()
    MODULE.clear()
    MODUL_MENUE.clear()
    MODUL_FAQ.clear()
    MODUL_ANLEITUNGEN.clear()
    MODULE.update(_GEFUNDEN_BEIM_START or module_finden())     # beim Start schon von bausteinmodule_laden gelesen
    _GEFUNDEN_BEIM_START.clear()
    zustand = modul_zustand()["module"]
    bereit = set()
    for mid, e in MODULE.items():
        z = zustand.get(mid, {})
        m = e["steckbrief"]
        if e["fehler"]:
            continue
        if m.get("bausteine"):              # Kern-Modul: schon vor main() geladen (oder eben nicht)
            status, fehler = BAUSTEIN_STATUS.get(mid, ("aus", ""))
            if mid in BAUSTEIN_GELADEN and BAUSTEIN_GELADEN[mid] == m["version"]:
                bereit.add(mid)
            else:
                e.update(status=status if status != "an" else "fehler",
                         fehler=fehler or (TS("mod.f_neustart") if status == "an" else ""))
            continue
        if not _api_passt(m.get("api")):
            e.update(status="fehler", fehler=TS("mod.f_api", api=m.get("api"), kern=MODUL_API))
        elif not modul_bestaetigt(e, z):
            e.update(status="bestaetigen")
        elif not z.get("an", m.get("standard_an", True) if e["vertrauen"]["stufe"] in ("offiziell", "geprueft") else True):
            e.update(status="aus")
        else:
            bereit.add(mid)
    # Abhängigkeiten: fehlt eine (oder passt die Version nicht), bleibt das Modul aus – wiederholen, bis nichts mehr wegfällt
    while True:
        weg = set()
        for mid in bereit:
            for dep, bed in MODULE[mid]["steckbrief"].get("braucht", {}).items():
                if dep not in bereit or not _modulpaket.version_passt(MODULE[dep]["steckbrief"]["version"], bed):
                    MODULE[mid].update(status="abhaengig", fehler=TS("mod.f_braucht", modul=dep, bedingung=bed or ""))
                    weg.add(mid)
                    break
        if not weg:
            break
        bereit -= weg
    reihe, kreis = modul_reihenfolge({mid: MODULE[mid]["steckbrief"] for mid in bereit})
    for mid in kreis:
        MODULE[mid].update(status="fehler", fehler=TS("mod.f_kreis"))
    for mid in reihe:
        e = MODULE[mid]
        if any(MODULE[d]["status"] != "an" for d in e["steckbrief"].get("braucht", {})):
            e.update(status="abhaengig", fehler=TS("mod.f_braucht_fehler"))
            continue
        fs = ModulKontext(e)
        try:
            _modul_einrichten_mit_zeitgrenze(e, fs)
            fs._uebernehmen()
        except Exception as ex:          # noqa: BLE001 – ein kaputtes Modul darf FloraSpec nicht mitreißen
            e.update(status="fehler", fehler=f"{type(ex).__name__}: {str(ex)[:300]}")
            sys.modules.pop(f"floraspec_modul_{mid}", None)
            melde(f"Modul {mid} abgeschaltet – Fehler beim Laden: {e['fehler']}")
            continue
        e.update(status="an", fehler="", kontext=fs)
    if MODUL_RECHTE_NEU:                    # Rechte der Module in die Rollenverwaltung (Gruppe „Module“)
        RECHTE_GRUPPEN = _RECHTE_FEST + (("module", tuple(MODUL_RECHTE_NEU)),)
        RECHTE = tuple(r for _, g in RECHTE_GRUPPEN for r in g)
    an = [mid for mid, e in MODULE.items() if e["status"] == "an"]
    andere = [f"{mid} ({e['status']})" for mid, e in MODULE.items() if e["status"] != "an"]
    if MODULE:
        melde(f"Module: {', '.join(an) or 'keins'} geladen" + (f"; nicht geladen: {', '.join(andere)}" if andere else ""))
    ausloesen("module.geladen", module=an)


def _modul_einrichten_mit_zeitgrenze(e, fs):
    """Import + einrichten(fs) in eigenem Faden; hängt ein Modul länger als MODUL_EINRICHTEN_SEKUNDEN, wird es
    abgeschaltet (der Faden läuft im Hintergrund aus, seine Anmeldungen werden nicht übernommen)."""
    erg = {}

    def lauf():
        try:
            paket = _modul_importieren(e)
            einrichten = getattr(paket, "einrichten", None)
            if not callable(einrichten):
                raise ModulFehler(TS("mod.f_einrichten"))
            einrichten(fs)
        except BaseException as ex:         # noqa: BLE001
            erg["fehler"] = ex
    t = threading.Thread(target=lauf, daemon=True, name=f"modul-{e['id']}-einrichten")
    t.start()
    t.join(MODUL_EINRICHTEN_SEKUNDEN)
    if t.is_alive():
        raise ModulFehler(TS("mod.f_haengt", s=int(MODUL_EINRICHTEN_SEKUNDEN)))
    if "fehler" in erg:
        raise erg["fehler"]


def _modul_importieren(e):
    import importlib.util
    name = f"floraspec_modul_{e['id']}"
    spec = importlib.util.spec_from_file_location(name, e["ordner"] / "__init__.py",
                                                  submodule_search_locations=[str(e["ordner"])])
    paket = importlib.util.module_from_spec(spec)
    sys.modules[name] = paket
    spec.loader.exec_module(paket)
    return paket


# ------------------------------------------------------------------ Schnittstelle für Module (fs)
class ModulKontext:
    """Das „fs“, das einrichten(fs) bekommt – die einzige Tür eines Moduls zu FloraSpec (API 1).
    Anmeldungen werden erst übernommen, wenn einrichten() ohne Fehler durchläuft."""
    api = MODUL_API

    def __init__(self, eintrag):
        self._e = eintrag
        self.id = eintrag["id"]
        self.version = eintrag["steckbrief"].get("version", "")
        self.ordner = eintrag["ordner"]
        self._einst_standard = {}
        self._texte = {}
        self._neu = {"seiten": {}, "menue": [], "faq": [], "anleitungen": [], "aufgaben": [], "themen": [], "uebersicht": [], "karten": [], "geraete": [], "ereignisse": [],
                    "rechte": [], "oeffentlich": {}, "groessen": [], "schritte": [], "meldewege": []}
        self._oeffentlich = {}
        for f in (self.ordner / "sprachen").glob("*.json") if (self.ordner / "sprachen").is_dir() else ():
            try:
                d = json.loads(f.read_text(encoding="utf-8"))
                if isinstance(d, dict):
                    self._texte[f.stem] = d
            except (OSError, ValueError):
                melde(f"Modul {self.id}: Sprachdatei {f.name} wird ignoriert")

    # --- Texte
    def T(self, schluessel, **werte):
        """Text aus den Sprachdateien des Moduls (sprachen/<code>.json); sonst aus FloraSpec."""
        for code in (SPRACHE["code"], "en", "de"):
            text = self._texte.get(code, {}).get(schluessel)
            if isinstance(text, str):
                if werte:
                    try:
                        return text.format(**werte)
                    except (KeyError, ValueError, IndexError):
                        return text
                return text
        return T(schluessel, **werte)

    def _text_in(self, code, schluessel):
        """Text in einer bestimmten Sprache (für Stellen, die der Kern später selbst übersetzt)."""
        for c in (code, "en", "de"):
            t = self._texte.get(c, {}).get(schluessel)
            if isinstance(t, str):
                return t
        return schluessel

    def name(self):
        return _mehrsprachig(self._e["steckbrief"].get("name"), self.id)

    # --- Daten
    @property
    def daten(self):
        """Eigener Datenordner des Moduls (bleibt beim Entfernen standardmäßig erhalten)."""
        p = MODUL_DATEN / self.id
        p.mkdir(parents=True, exist_ok=True)
        return p

    def einstellungen(self, standard):
        """Standardwerte der Moduleinstellungen (global für den Server)."""
        if not isinstance(standard, dict):
            raise TypeError("einstellungen() erwartet ein dict")
        self._einst_standard.update(standard)

    def einstellung(self, name):
        d = json_lesen(MODUL_DATEN / self.id / "einstellungen.json", {})
        return d.get(name, self._einst_standard.get(name))

    def einstellungen_setzen(self, werte):
        datei = self.daten / "einstellungen.json"
        d = json_lesen(datei, {})
        d.update(werte)
        json_schreiben(datei, d)

    # --- Workspaces, Geräte, Messwerte (API 1.1)
    def workspaces(self):
        """[{"id", "name", "art", "symbol", "durchgang"}] – auf Seiten nur, was das Konto sehen darf."""
        return [{"id": w["id"], "name": w["name"], "art": w.get("art", ""), "symbol": workspace_symbol(w),
                 "durchgang": bool(w.get("durchgang"))} for w in lade_workspaces()]

    def geraete(self):
        """Eigene Geräte: [{"id", "typ", "name", "symbol", "workspace", "einstellungen"}] – auf Seiten nur die sichtbaren."""
        return lade_geraete(self.id)

    def geraet_speichern(self, typ, gid=None, **werte):
        """Gerät anlegen (gid=None) oder ändern → Gerät. werte: name, symbol, workspace (id oder ""), einstellungen (dict).
        Es steht dann beim Workspace unter „Geräte“. Passwörter vorher mit fs.geheim() verschlüsseln."""
        return geraet_speichern(self.id, typ, gid, **werte)

    def geraet_loeschen(self, gid):
        geraet_loeschen(self.id, gid)

    def groesse(self, key, titel, einheit, nachkomma=1):
        """Eigene Messgröße → id für messwert(). Eingebaut sind temp, rlf, vpd, boden, co2, licht."""
        gid = f"m_{self.id}_{key}"
        if not re.fullmatch(r"[a-z][a-z0-9_]{0,40}", gid):
            raise ValueError(f"ungültige Größe {key!r}")
        self._neu["groessen"].append((gid, einheit, nachkomma, titel))
        return gid

    def messwert(self, workspace, groesse, wert, geraet="", name="", pflanze="", zeit=None):
        """Messwert in den gemeinsamen Speicher. geraet = id des Geräts (je Gerät eine eigene Reihe), name = Anzeigename."""
        messwert_eintragen(workspace, groesse, wert, f"{self.id}:{geraet}", pflanze, name, zeit)

    def messwert_aktuell(self, workspace, groesse, hoechstens_min=None):
        """Letzter Wert der Hauptreihe {"wert", "zeit", "name", …} oder None – egal, welches Modul ihn liefert."""
        return messwert_aktuell(workspace, groesse, hoechstens_min)

    def zeitleiste(self, workspace, text, art="modul"):
        """Eintrag (Klartext) in der Zeitleiste des Workspace."""
        ereignis_eintragen(workspace, art, text, modul=self.id)

    def benachrichtigen(self, titel, text, workspace=None):
        """Meldung auf Desktop, Telegram und ntfy an alle, die „Meldungen von Modulen“ bekommen (und den Workspace sehen)."""
        melde(f"[{self.id}] MELDUNG: {titel} – {text}")
        benachrichtigen_allgemein(str(titel)[:120], str(text)[:600], "modul", workspace=workspace)

    @staticmethod
    def lan_json(adresse, pfad, timeout=3, kopf=None):
        """GET http://<adresse><pfad> im eigenen Heimnetz → dict. Nur private IPv4-Adressen, keine Weiterleitungen, höchstens
        64 KB, feste Gesamtfrist. Nicht erreichbar → OSError, unbrauchbare Antwort oder fremdes Netz → ValueError.
        kopf = zusätzliche Kopfzeilen (dict, API 1.5)."""
        return _st_http(str(adresse), str(pfad), timeout, kopf)

    @staticmethod
    def lan_post(adresse, pfad, felder=None, kopf=None, timeout=5, datei=None):
        """POST an ein Gerät im eigenen Heimnetz → (Status, dict). Grenzen und Fehler wie bei lan_json(), aber auch andere
        Status als 200 kommen zurück. felder = Formularfelder, datei = (Feldname, bytes) für einen Upload (API 1.5)."""
        return lan_post(str(adresse), str(pfad), felder, kopf, timeout, datei)

    @property
    def usb(self):
        """ESP32 per USB einrichten (API 1.5) – nur für offiziell signierte Module: pruefen(), starten(), stand(), fertig(),
        geraete(), bereit(). Siehe EspUsb in flashen.py."""
        if self._e["vertrauen"]["stufe"] != "offiziell":
            raise PermissionError("fs.usb gibt es nur für offizielle Module")
        return ESP_USB

    @staticmethod
    def geheim(text):
        """Verschlüsselt speichern (z. B. Gerätepasswörter); lesen mit fs.geheim_lesen()."""
        return verschluesseln(text)

    @staticmethod
    def geheim_lesen(text):
        return entschluesseln(text) or ""

    # --- Oberfläche
    def _recht(self, recht):
        if recht not in MODUL_RECHTE_ERLAUBT:
            raise ValueError(f"unbekanntes Recht {recht!r} (erlaubt: {', '.join(sorted(RECHTE))}, None, 'chef')")
        return recht

    def _pfad(self, pfad):
        pfad = "/" + str(pfad).strip("/")
        if pfad != "/" and not re.fullmatch(r"(/[a-z0-9_.-]+)+", pfad):
            raise ValueError(f"ungültiger Pfad {pfad!r}")
        return pfad

    def adresse(self, pfad="/"):
        """Adresse einer Seite des Moduls, z. B. fs.adresse('/einstellen') → /m/hallo/einstellen"""
        return f"/m/{self.id}" + self._pfad(pfad)

    def workspace_adresse(self, wid, pfad="/"):
        """Adresse einer Workspace-Seite des Moduls: /w/<workspace>/m/<id>/<pfad>"""
        return f"/w/{wid}" + self.adresse(pfad)

    def _route(self, methode, pfad, fn, recht, ebene):
        if ebene not in ("global", "workspace"):
            raise ValueError(f"unbekannte Ebene {ebene!r} (erlaubt: global, workspace)")
        self._neu["seiten"][(methode, ebene, self.adresse(pfad))] = (fn, self._recht(recht))

    def seite(self, pfad, fn, recht=ALLE, ebene="global"):
        """GET-Seite unter /m/<id>/<pfad> – oder mit ebene="workspace" unter /w/<workspace>/m/<id>/<pfad>
        (dann steht die id in anfrage.workspace; ob das Konto ihn sehen darf, ist schon geprüft). fn(anfrage) → HTML (str), dict (JSON), (bytes, typ) oder fs.umleiten().
        anfrage (einhaengen.Anfrage): .query, .form, .dateien, .konto, .pfad"""
        self._route("GET", pfad, fn, recht, ebene)

    def post(self, pfad, fn, recht="system", ebene="global"):
        """Formular unter /m/<id>/<pfad>. fn(anfrage) wie bei seite(); anfrage.form = Felder. Ohne recht= nur Konten mit
        „system“ (Einstellungen für ganz FloraSpec) – für alles andere ein passendes oder eigenes Recht angeben."""
        self._route("POST", pfad, fn, recht, ebene)

    def menue(self, titel, pfad="/", symbol="🧩", recht=ALLE, bereich="uebersicht", reihenfolge=700):
        """Menüpunkt; titel = Textschlüssel des Moduls oder fertiger Text. bereich: uebersicht, hilfe oder konto.
        reihenfolge: Kameras 100, Sensoren 200, Displays 300, Steckdosen 400, Kalender 500, Geräte 800."""
        if bereich not in MENUE_BEREICHE:
            raise ValueError(f"unbekannter Menübereich {bereich!r}")
        self._neu["menue"].append({"id": self.id, "titel": titel, "pfad": self.adresse(pfad), "symbol": symbol,
                                   "recht": self._recht(recht), "bereich": bereich, "reihenfolge": reihenfolge})

    def einstellungs_thema(self, key, titel, fn, symbol="🧩", text="", kategorie="module", recht="system"):
        """Thema in den Einstellungen (für ganz FloraSpec): steht in Seitenleiste, Menü, Suche und auf /system.
        titel/text = Textschlüssel des Moduls (text = kurze Erklärung unter dem Titel). fn() → HTML der Karte(n).
        kategorie: "module" (Standard) oder eine vorhandene, z. B. "warnungen", "geraete", "zugang"."""
        name = f"m-{self.id}-{key}"
        self._neu["themen"].append((kategorie, name, symbol, fn, self._recht(recht), titel, text))

    def uebersicht(self, key, titel, fn, ort="alle"):
        """Teil der Übersicht. ort "alle": Karte auf der Startseite (Übersicht aller Kameras), fn() → HTML;
        "workspace": Karte auf der Seite eines Workspace, fn(workspace_id) → HTML;
        "bloecke" / "kacheln": Block bzw. Kachel in der Übersicht jeder Kamera, fn(kamera_id) → HTML – frei anordenbar
        und ausblendbar wie die festen Teile. titel = Textschlüssel (Name beim Anordnen). "" = gerade nichts zeigen."""
        if ort not in UEBERSICHT_ORTE:
            raise ValueError(f"unbekannter Ort {ort!r} (erlaubt: {', '.join(UEBERSICHT_ORTE)})")
        uid = f"m-{self.id}-{key}"
        self._neu["uebersicht"].append((ort, uid, fn, titel))

    def karten(self, fn):
        """Karten für die Einfache Ansicht – deklarativ (Daten statt HTML, siehe einhaengen.py, Abschnitt
        „Einfache Ansicht“). fn() → Liste von Karten-dicts. Der Kern zeichnet sie; später auch die Android-App."""
        self._neu["karten"].append(fn)

    def geraetetyp(self, typ, fn, recht="kameras"):
        """Geräte des Moduls auf der Seite Gerätestatus (je Gerät ein Reiter). fn() → Liste von Geräten, Aufbau siehe
        einhaengen.py, Abschnitt „Gerätetypen“ (Zustandszeilen als Daten)."""
        if not re.fullmatch(r"[a-z][a-z0-9_]{0,20}", typ):
            raise ValueError(f"ungültiger Gerätetyp {typ!r}")
        self._neu["geraete"].append((f"m-{self.id}-{typ}", fn, self._recht(recht)))

    def ereignis(self, art, fn):
        """Ereignis abonnieren, z. B. "foto.neu", "durchgang.abgeschlossen", "stunde", "tag" oder "<anderes_modul>.<was>".
        fn(daten) läuft in einem eigenen Faden (nie im Foto- oder Webseiten-Ablauf)."""
        self._neu["ereignisse"].append((str(art), fn))

    def ausloesen(self, was, **daten):
        """Eigenes Ereignis auslösen – heißt für andere "<modul-id>.<was>"."""
        ausloesen(f"{self.id}.{was}", modul=self.id, **daten)

    def recht(self, key, titel, text=""):
        """Eigenes Recht für die Rollenverwaltung (Gruppe „Module“). → id zum Verwenden in seite/post/menue (recht=…).
        titel/text = Textschlüssel des Moduls. Der Chef hat es immer; Rollen bekommen es, wenn man das Häkchen setzt."""
        if not re.fullmatch(r"[a-z][a-z0-9_]{0,20}", key):
            raise ValueError(f"ungültiger Rechte-Name {key!r}")
        rid = f"m_{self.id}_{key}"
        MODUL_RECHTE_ERLAUBT.add(rid)
        self._neu["rechte"].append((rid, titel, text))
        return rid

    def oeffentlich(self, funktionen):
        """Funktionen, die andere Module mit fs.modul("<diese id>") aufrufen dürfen: {"name": funktion}."""
        if not isinstance(funktionen, dict) or not all(callable(f) for f in funktionen.values()):
            raise TypeError("oeffentlich() erwartet {name: funktion}")
        self._neu["oeffentlich"].update(funktionen)

    def modul(self, mid):
        """Freigegebene Funktionen eines anderen Moduls (nur wenn es in modul.json unter „braucht“ oder „kann“ steht).
        None, wenn es nicht läuft (bei „kann“ normal). Aufruf: fs.modul("kamera").bild_holen(...)"""
        m = self._e["steckbrief"]
        if mid not in m.get("braucht", {}) and mid not in m.get("kann", {}):
            raise ValueError(f"Modul {mid!r} steht nicht in braucht/kann von {self.id}")
        e = MODULE.get(mid)
        if not e or e["status"] != "an":
            return None
        return ModulSchnittstelle(mid, e["kontext"]._oeffentlich)

    def faq(self, key, frage, antwort):
        """FAQ-Eintrag des Moduls (frage/antwort = Textschlüssel). Erscheint auf /faq und in der Suche, solange das
        Modul läuft – wer das Modul nicht hat, sieht auch seine Fragen nicht."""
        self._neu["faq"].append({"id": self.id, "key": f"m-{self.id}-{key}", "frage": frage, "antwort": antwort})

    def anleitung(self, key, titel, text):
        """Anleitung des Moduls (titel/text = Textschlüssel) auf /anleitungen."""
        self._neu["anleitungen"].append({"id": self.id, "key": f"m-{self.id}-{key}", "titel": titel, "text": text})

    def assistent_schritt(self, key, titel, text, pfad="/", recht="kameras"):
        """API 1.2: nächster Schritt nach dem Einrichtungs-Assistenten (z. B. „Sensor anlernen“) – titel/text sind
        Textschlüssel des Moduls, pfad eine Adresse des Moduls."""
        self._neu["schritte"].append((str(key), titel, text, self.adresse(pfad), self._recht(recht)))

    def meldeweg(self, key, senden, hat):
        """API 1.3: eigener Weg, auf dem Warnungen ankommen (z. B. ein anderer Nachrichtendienst). Wer was bekommt, entscheidet
        der Kern. senden(konten, titel, text, foto) – konten: Liste von {"id", "name"}, foto: JPEG-Bytes oder None – läuft in
        einem eigenen Faden. hat(konto) → True, wenn dieses Konto den Weg eingerichtet hat (muss schnell sein)."""
        self._neu["meldewege"].append((str(key)[:30], senden, hat))

    def aufgabe(self, fn, name="aufgabe"):
        """Hintergrund-Faden; läuft, solange FloraSpec läuft. Stürzt er ab, startet der Kern ihn neu."""
        self._neu["aufgaben"].append((str(name)[:30], fn))

    def rahmen(self, titel, inhalt):
        """Fertige FloraSpec-Seite (Menü, Hell/Dunkel, Rechte-Filter) um den Inhalt des Moduls."""
        return seite(titel, inhalt, aktiv=f"m:{self.id}")

    def umleiten(self, pfad="/", ausserhalb=False):
        """Weiter zu einer Seite des Moduls (fs.umleiten("/") = Startseite des Moduls). ausserhalb=True: pfad ist eine
        Adresse von FloraSpec selbst, z. B. "/faq"."""
        return Umleitung(sicheres_ziel(str(pfad)) if ausserhalb else self.adresse(pfad))

    @staticmethod
    def e(text):
        """HTML-Maskierung für eigene Texte in Seiten."""
        return html.escape(str(text))

    @staticmethod
    def skript(js):
        """JavaScript für eine Seite: fs.skript("…") statt <script>…</script> – ohne den Einmal-Code darin führt der Browser
        es nicht aus. onclick="…" geht nicht, dafür fs.bei() (API 1.4)."""
        return f"{SKRIPT}{js}</script>"

    @staticmethod
    def stil(css):
        """CSS für eine Seite: fs.stil("…") statt <style>…</style> (API 1.4). style="…" an Elementen geht weiter."""
        return f"{STIL}{css}</style>"

    @staticmethod
    def bei(art, name, *werte):
        """Attribute statt onclick="…": f'<button {fs.bei("click", "giessen", 3)}>' ruft die Funktion auf, die dein Skript mit
        aktion({giessen:function(element,menge){…}}) angemeldet hat. art: click, change, input, submit (API 1.4)."""
        return bei_ereignis(art, name, *werte)

    def melde(self, text):
        melde(f"[{self.id}] {text}")

    def _meldeweg_anmelden(self, key, senden, hat):
        oeffentlich = lambda k: {"id": k.get("id", ""), "name": konto_name(k)}         # nie Passwort-Hash, Token oder Chat

        def verschicken(konten, nachricht, foto=None):
            ziel = [oeffentlich(k) for k in konten if hat(oeffentlich(k))]
            if not ziel:
                return
            titel, text = nachricht_klartext(nachricht)

            def lauf():
                try:
                    senden(ziel, titel, text, Path(foto).read_bytes() if foto and Path(foto).is_file() else None)
                except Exception as ex:     # noqa: BLE001
                    melde(f"Modul {self.id}: Nachricht über {key} nicht verschickt ({type(ex).__name__}: {str(ex)[:200]})")
            threading.Thread(target=contextvars.copy_context().run, args=(lauf,), daemon=True).start()
        meldeweg_anmelden(f"m-{self.id}-{key}", verschicken, lambda k: bool(hat(oeffentlich(k))), herkunft=self.id)

    def _uebernehmen(self):
        for (methode, ebene, pfad), (fn, recht) in self._neu["seiten"].items():
            route(methode, pfad, fn, recht, ebene=ebene, herkunft=self.id)
        for gid, einheit, stellen, titel in self._neu["groessen"]:
            groesse_anmelden(gid, einheit, stellen)
            zusatz_texte({code: {f"groesse.{gid}": self._text_in(code, titel)} for code in set(self._texte) | {"de", "en"}})
        for liste, ziel in (("menue", MODUL_MENUE), ("faq", MODUL_FAQ), ("anleitungen", MODUL_ANLEITUNGEN)):
            ziel.extend(self._neu[liste])
        for p in self._neu["menue"]:
            menue_anmelden(p["bereich"], lambda m, p=p: _modul_menuepunkt(p, m), p["reihenfolge"], herkunft=self.id)
        for name, fn in self._neu["aufgaben"]:
            aufgabe_anmelden(name, fn, herkunft=self.id)
        for art, fn in self._neu["ereignisse"]:
            ereignis_anmelden(art, fn, herkunft=self.id)
        for rid, titel, text in self._neu["rechte"]:
            MODUL_RECHTE_NEU.append(rid)
            zusatz_texte({code: {f"recht.{rid}": self._text_in(code, titel), f"recht.{rid}_text": self._text_in(code, text)}
                          for code in set(self._texte) | {"de", "en"}})
        self._oeffentlich = dict(self._neu["oeffentlich"])
        for key, titel, text, ziel, recht in self._neu["schritte"]:
            assistent_schritt_anmelden(key, titel, text, ziel, recht, herkunft=self.id)
        for key, senden, hat in self._neu["meldewege"]:
            self._meldeweg_anmelden(key, senden, hat)
        for typ, fn, recht in self._neu["geraete"]:
            geraetetyp_anmelden(typ, fn, recht, herkunft=self.id)
        for fn in self._neu["karten"]:
            karten_anmelden(fn, herkunft=self.id)
        for ort, uid, fn, titel in self._neu["uebersicht"]:
            uebersicht_anmelden(ort, uid, fn, herkunft=self.id)
            if ort not in ("alle", "workspace"):
                zusatz_texte({code: {f"ub.{ort}.{uid}": self._text_in(code, titel)} for code in set(self._texte) | {"de", "en"}})
        for kategorie, name, symbol, fn, recht, titel, text in self._neu["themen"]:
            einst_thema_anmelden(kategorie, name, symbol, fn, recht, herkunft=self.id)
            zusatz_texte({code: {f"kachel.{name}": self._text_in(code, titel), f"kachel.{name}_text": self._text_in(code, text)}
                          for code in set(self._texte) | {"de", "en"}})


class ModulSchnittstelle:
    """Was ein Modul von einem anderen sieht: nur dessen freigegebene Funktionen (fs.oeffentlich)."""
    def __init__(self, mid, funktionen):
        self._mid, self._f = mid, funktionen

    def __getattr__(self, name):
        if name.startswith("_") or name not in self._f:
            raise AttributeError(f"Modul {self._mid} gibt {name!r} nicht frei")
        return self._f[name]


def modul_text(mid, schluessel):
    """Text eines Moduls (für Menü/FAQ, auch außerhalb seiner eigenen Seiten)."""
    fs = MODULE.get(mid, {}).get("kontext")
    return fs.T(schluessel) if fs else schluessel


# ------------------------------------------------------------------ Installieren / Entfernen
def modul_installieren(zip_bytes):
    """.fsmod prüfen und nach module_installiert/<id> entpacken. → (Eintrag-Vorschau, ersetzt?) ; Fehler → ModulFehler.
    Läuft noch nichts aus dem Paket – geladen wird erst nach dem Neustart."""
    if len(zip_bytes) > MODUL_UPLOAD_MAX:
        raise ModulFehler(TS("mod.f_zu_gross"))
    try:
        z = zipfile.ZipFile(io.BytesIO(zip_bytes))
        infos = [i for i in z.infolist() if not i.is_dir()]
    except (zipfile.BadZipFile, ValueError):
        raise ModulFehler(TS("mod.f_kein_zip"))
    if len(infos) > MODUL_DATEIEN_MAX or sum(i.file_size for i in infos) > MODUL_ENTPACKT_MAX:
        raise ModulFehler(TS("mod.f_zu_gross"))
    dateien = {}
    for i in infos:
        name = unicodedata.normalize("NFC", i.filename)
        if not _modulpaket.pfad_ok(name) or name in dateien or (i.external_attr >> 16) & 0o170000 == 0o120000:
            raise ModulFehler(TS("mod.f_dateiname", datei=i.filename[:80]))
        try:
            with z.open(i) as f:
                daten = f.read(MODUL_ENTPACKT_MAX + 1)
        except (zipfile.BadZipFile, RuntimeError, NotImplementedError, EOFError, OSError, ValueError):
            raise ModulFehler(TS("mod.f_kein_zip")) from None      # beschädigt, verschlüsselt oder unbekannt gepackt
        if len(daten) != i.file_size:
            raise ModulFehler(TS("mod.f_zu_gross"))
        dateien[name] = daten
    m = modul_steckbrief(dateien)
    vertrauen = modul_vertrauen(dateien)
    mid = m["id"]
    mitgeliefert = MODUL_ORDNER / mid
    if mitgeliefert.is_dir() and vertrauen["stufe"] != "offiziell":
        raise ModulFehler(TS("mod.f_mitgeliefert", id=mid))       # eingebautes Modul nie durch fremdes ersetzen (auch nach Update)
    vorher = MODULE.get(mid) or {}
    MODUL_INSTALLIERT.mkdir(parents=True, exist_ok=True)
    neu = MODUL_INSTALLIERT / f".neu-{mid}-{secrets.token_hex(4)}"
    try:
        for name, daten in dateien.items():
            ziel = neu / name
            ziel.parent.mkdir(parents=True, exist_ok=True)
            ziel.write_bytes(daten)
        alt = MODUL_INSTALLIERT / mid
        ersetzt = alt.exists()
        if ersetzt:
            papierkorb = MODUL_INSTALLIERT / f".alt-{mid}-{secrets.token_hex(4)}"
            alt.rename(papierkorb)
            shutil.rmtree(papierkorb, ignore_errors=True)
        neu.rename(alt)
    finally:
        if neu.exists():
            shutil.rmtree(neu, ignore_errors=True)
    if vertrauen["stufe"] in ("offiziell", "geprueft") and vorher.get("status") != "aus":
        modul_zustand_aendern(mid, an=True)         # neu oder lief schon; ein ausgeschaltetes bleibt beim Update aus
    melde(f"Modul {mid} {m['version']} installiert ({vertrauen['stufe']}{', ersetzt' if ersetzt else ''})")
    return {"steckbrief": m, "vertrauen": vertrauen}, ersetzt


def modul_entfernen(mid, daten_loeschen=False):
    e = MODULE.get(mid)
    if not e or not (MODUL_INSTALLIERT / mid).is_dir():
        raise ModulFehler(TS("mod.f_nicht_entfernbar"))
    shutil.rmtree(MODUL_INSTALLIERT / mid)
    if daten_loeschen and (MODUL_DATEN / mid).is_dir():
        shutil.rmtree(MODUL_DATEN / mid)
    modul_zustand_aendern(mid, an=None, bestaetigt=None)
    melde(f"Modul {mid} entfernt" + (" (mit Daten)" if daten_loeschen else " (Daten behalten)"))


def modul_bestaetigen(mid):
    e = MODULE.get(mid)
    if not e or e["status"] != "bestaetigen":
        raise ModulFehler(TS("http.nicht_gefunden"))
    v = e["vertrauen"]
    bestaetigt = {"schluessel": v["schluessel"]} if v["stufe"] == "entwickler" else {"kennung": v["kennung"]}
    modul_zustand_aendern(mid, an=True, bestaetigt=bestaetigt)
    melde(f"Modul {mid} als fremdes Modul bestätigt ({v['stufe']})")


def modul_schalten(mid, an):
    """Ein/Aus (gilt ab dem Neustart). Fremde Module, die noch nicht bestätigt sind, lassen sich so nicht einschalten."""
    e = MODULE.get(mid)
    if not e or not e["steckbrief"] or e["status"] == "bestaetigen":
        raise ModulFehler(TS("http.nicht_gefunden"))
    mit = []
    if an:                                  # was es braucht, geht mit an – sonst bliebe es trotzdem stehen
        mit = [d for d in modul_braucht(mid) if MODULE.get(d, {}).get("status") == "aus"]
        for d in mit:
            modul_zustand_aendern(d, an=True)
    else:
        mit = modul_gebraucht_von(mid)
    modul_zustand_aendern(mid, an=bool(an))
    melde(f"Modul {mid} {'eingeschaltet' if an else 'ausgeschaltet'}"
          + (f" – {'mit eingeschaltet' if an else 'damit laufen auch nicht'}: {', '.join(mit)}" if mit else ""))
    return mit


def modul_name(mid):
    m = MODULE.get(mid, {}).get("steckbrief") or {}
    return _mehrsprachig(m.get("name"), mid) if m else mid


def modul_braucht(mid):
    """ids aller Module, ohne die dieses nicht läuft (auch über Umwege)."""
    erg, offen = [], [mid]
    while offen:
        for d in (MODULE.get(offen.pop(), {}).get("steckbrief") or {}).get("braucht", {}):
            if d not in erg and d != mid:
                erg.append(d)
                offen.append(d)
    return sorted(erg)


def modul_gebraucht_von(mid):
    """ids der laufenden Module, die ohne dieses stehen bleiben."""
    return sorted(m for m, e in MODULE.items() if e["status"] == "an" and mid in modul_braucht(m))


def module_ausgefallen():
    """Offizielle Module, die laufen sollten, aber nicht können (beschädigt, Dateien fehlen) – nicht die, die jemand
    ausgeschaltet hat, und nicht die, die nur deshalb stehen. → sortierte ids."""
    return sorted(mid for mid, e in MODULE.items() if e["status"] == "fehler" and (
        e["quelle"] == "mitgeliefert" or (e["steckbrief"] or {}).get("bausteine")))     # Kern-Module, auch aus dem Katalog


def module_umzug_karte():
    """Nach dem Update auf 1.13 ohne alte Module (Windows-Installer räumt den Programmordner): mit einem Klick aus dem
    Katalog nachholen. Nur für den Chef (installiert Code)."""
    fehlt = module_umzug_fehlend()
    if not fehlt or not ist_chef():
        return ""
    namen = ", ".join(html.escape(m) for m in fehlt)
    return (f'<div class="karte" style="border:3px solid var(--akzent)"><h3 style="margin-top:0">🧩 {T("mod.umzug_titel")}</h3>'
            f'<p>{T("mod.umzug_text", module=namen)}</p>'
            f'<form method="post" action="/module/umzug"><label>{T("usb.login_passwort")}</label>'
            f'<input type="password" name="login_passwort" autocomplete="current-password" required style="max-width:320px">'
            f'<button type="submit">⬇ {T("mod.umzug_knopf")}</button></form>'
            f'<form method="post" action="/module/umzug/vergessen" style="margin-top:6px"><button type="submit" class="zweit">'
            f'{T("mod.umzug_vergessen")}</button></form></div>')


def module_hinweis():
    """Rote Karte oben auf jeder Seite, solange ein mitgeliefertes Modul ausgefallen ist (nur wer es beheben darf);
    nach dem Update auf 1.13 außerdem die Karte „Module aus dem Katalog nachholen“."""
    weg = module_ausgefallen()
    if not weg or not darf("system"):
        return module_umzug_karte()
    auch = sorted({m for mid in weg for m, e in MODULE.items() if e["status"] == "abhaengig" and mid in modul_braucht(m)})
    namen = lambda ids: ", ".join(html.escape(modul_name(m)) for m in ids)
    return (f'<div class="karte" style="border:3px solid var(--gefahr)"><h3 style="margin-top:0">🧩 {T("mod.ausfall_titel", module=namen(weg))}</h3>'
            f'<p>{T("mod.ausfall_text")}{" " + T("mod.ausfall_auch", module=namen(auch)) if auch else ""} '
            f'<a href="/module">{T("mod.ausfall_link")}</a></p></div>') + module_umzug_karte()


def module_ausfall_melden():
    """Beim Start, sobald die Meldewege laufen: einmal je Ausfall Bescheid geben."""
    weg = module_ausgefallen()
    with _modul_zustand_sperre:
        z = modul_zustand()
        if z.get("ausfall_gemeldet", []) == weg:
            return
        z["ausfall_gemeldet"] = weg
        json_schreiben(MODUL_ZUSTAND, z)
    if weg:
        benachrichtigen_allgemein(T("mod.ausfall_titel", module=", ".join(modul_name(m) for m in weg)), T("mod.ausfall_text"), "modul")


# ------------------------------------------------------------------ Seite „Module“
MODUL_STUFE_SYMBOL = {"offiziell": "✅", "geprueft": "☑️", "entwickler": "🔑", "fremd": "⚠️"}


def _modul_karte(mid, e):
    m = e["steckbrief"]
    v = e["vertrauen"]
    name = _mehrsprachig(m.get("name"), mid) if m else mid
    status = e["status"]
    stufe = v["stufe"]
    abzeichen = f'{MODUL_STUFE_SYMBOL[stufe]} {T("mod.stufe_" + stufe)}'
    if v.get("kaputt"):
        abzeichen += f' · ❗ {T("mod.signatur_kaputt")}'
    zeilen = [f'<h3 style="margin:0">{html.escape(name)} <span class="klein">{html.escape(str(m.get("version", "")))}</span></h3>',
              f'<p class="klein">{abzeichen} · {T("mod.quelle_" + e["quelle"])} · <code>{html.escape(mid)}</code>'
              + (f' · {T("mod.autor")}: {html.escape(str(m.get("autor", "")))}' if m.get("autor") else "") + "</p>"]
    if m.get("beschreibung"):
        zeilen.append(f'<p>{html.escape(_mehrsprachig(m["beschreibung"]))}</p>')
    zeilen.append(f'<p><b>{T("mod.status_" + status)}</b>'
                  + (f' – {html.escape(str(e["fehler"]))}' if e["fehler"] else "") + "</p>")
    knoepfe = []
    if status == "bestaetigen":
        rechte = ", ".join(html.escape(str(r)) for r in m.get("berechtigungen", [])) or T("mod.keine_angabe")
        zeilen.append(f'<div class="karte" style="border:3px solid var(--gefahr)"><p>⚠️ <b>{T("mod.warnung_titel")}</b></p>'
                      f'<p>{T("mod.warnung_text")}</p><p>{T("mod.berechtigungen")}: {rechte}</p>'
                      f'<p class="klein">{T("mod.warnung_ehrlich")}</p>'
                      f'<form method="post" action="/module/bestaetigen"><input type="hidden" name="modul" value="{html.escape(mid)}">'
                      f'<label><input type="checkbox" name="verstanden" value="1" required> {T("mod.verstanden")}</label>'
                      f'<label>{T("usb.login_passwort")}</label><input type="password" name="login_passwort" autocomplete="current-password" required>'
                      f'<button type="submit" class="gefahr">{T("mod.bestaetigen")}</button></form></div>')
    elif status in ("an", "abhaengig") or (status == "fehler" and m):
        davon = modul_gebraucht_von(mid)
        frage = (f' data-frage="{html.escape(T("mod.aus_frage", module=", ".join(modul_name(m) for m in davon)))}"'
                 if davon else "")
        knoepfe.append(f'<button type="submit" name="an" value="0"{frage}>⏸ {T("mod.ausschalten")}</button>')
    elif status == "aus":
        knoepfe.append(f'<button type="submit" name="an" value="1">▶ {T("mod.einschalten")}</button>')
    form = (f'<form method="post" action="/module/schalten" style="display:inline"><input type="hidden" name="modul" '
            f'value="{html.escape(mid)}">{"".join(knoepfe)}</form>' if knoepfe else "")
    if e.get("ungenutzt"):
        zeilen.append(f'<p class="klein">⚠️ {T("mod.ungenutzt", version=html.escape(str(e["ungenutzt"])))}</p>')
    if e["quelle"] == "installiert" or e.get("ungenutzt"):
        form += (f'<details style="margin-top:8px"><summary>🗑 {T("mod.entfernen")}</summary>'
                 f'<form method="post" action="/module/entfernen"><input type="hidden" name="modul" value="{html.escape(mid)}">'
                 f'<label><input type="checkbox" name="daten_loeschen" value="1"> {T("mod.daten_loeschen")}</label>'
                 f'<label>{T("usb.login_passwort")}</label><input type="password" name="login_passwort" autocomplete="current-password" required>'
                 f'<button type="submit" class="gefahr">{T("mod.entfernen")}</button></form></details>')
    return f'<div class="karte" id="modul-{html.escape(mid)}">{"".join(zeilen)}{form}</div>'


def seite_module(meldung="", fehler=False):
    karten = "".join(_modul_karte(mid, e) for mid, e in sorted(MODULE.items()))
    hochladen = (f'<div class="karte" id="hochladen"><h3 style="margin-top:0">⬆ {T("mod.hochladen")}</h3>'
                 f'<p class="klein">{T("mod.hochladen_text")}</p>'
                 f'<form method="post" action="/module/hochladen" enctype="multipart/form-data">'
                 f'<input type="file" name="paket" accept=".fsmod,.zip" required>'
                 f'<label>{T("usb.login_passwort")}</label><input type="password" name="login_passwort" autocomplete="current-password" required>'
                 f'<button type="submit">{T("mod.installieren")}</button></form></div>')
    inhalt = (f'<div class="karte"><h2 style="margin-top:0">🧩 {T("mod.titel")}</h2><p>{T("mod.intro")}</p>'
              f'<p><a href="/assistent"><button type="button" class="zweit">👋 {T("assistent.pakete_knopf")}</button></a></p>'
              f'<p class="klein">API {MODUL_API}</p></div>'
              + (meldung_html(meldung, fehler) if meldung else "")
              + (karten or f'<div class="karte"><p>{T("mod.keine")}</p></div>') + katalog_karte() + hochladen)
    return seite(T("mod.titel"), inhalt, aktiv="module")


def seite_modul_neustart(text, ziel="/module"):
    inhalt = (f'<h2 style="margin-top:0">🔁 {T("dienst.startet_neu")}</h2><p>{html.escape(text)}</p><p>{T("mod.neustart_text")}</p>'
              + SKRIPT + 'setTimeout(function(){setInterval(function(){fetch("/login",{cache:"no-store"})'
              '.then(function(r){if(r.ok)location.href=' + json.dumps(sicheres_ziel(ziel)).replace("</", "<\\/") + '}).catch(function(){})},2000)},4000)</script>')
    return seite(T("mod.titel"), f'<div class="karte" style="max-width:560px;margin:30px auto">{inhalt}</div>',
                 hinweise=False, oeffentlich=True)


route("GET", "/module", lambda a: seite_module(), "system")
# Ein/Aus mit „system“; hochladen, bestätigen, entfernen (fremder Code) nur der Chef – jeweils mit Passwort
for _p, _r in (("/module/schalten", "system"), ("/module/bestaetigen", CHEF), ("/module/entfernen", CHEF),
               ("/module/hochladen", CHEF), ("/module/umzug", CHEF), ("/module/umzug/vergessen", CHEF)):
    route("POST", _p, lambda a: module_post(a.handler, a.pfad, a.formular_alle, a.dateien), _r)


def module_post(handler, pfad, form, dateien):
    """POST /module/… (Rechte: rechte.py – schalten braucht „system“, alles mit fremdem Code nur der Chef)."""
    wert = lambda k: form.get(k, [""])[0].strip()
    mid = wert("modul")
    try:
        if pfad == "/module/schalten":
            an = wert("an") == "1"
            mit = ", ".join(modul_name(m) for m in modul_schalten(mid, an))
            text = T("mod.geschaltet", modul=mid) + (" " + T("mod.mit_an" if an else "mod.mit_aus", module=mit) if mit else "")
        elif pfad == "/module/bestaetigen":
            if wert("verstanden") != "1":
                raise ModulFehler(TS("mod.f_verstanden"))
            login_bestaetigen(handler.client_address[0], wert("login_passwort"))
            modul_bestaetigen(mid)
            text = T("mod.bestaetigt", modul=mid)
        elif pfad == "/module/entfernen":
            login_bestaetigen(handler.client_address[0], wert("login_passwort"))
            modul_entfernen(mid, wert("daten_loeschen") == "1")
            text = T("mod.entfernt", modul=mid)
        elif pfad == "/module/umzug/vergessen":
            module_umzug_vergessen()
            return handler.senden(seite_module(T("mod.umzug_vergessen_ok")))
        elif pfad == "/module/umzug":
            login_bestaetigen(handler.client_address[0], wert("login_passwort"))
            k = katalog_laden()
            da = {m["id"] for m in k["module"]}     # was (noch) nicht im Katalog steht, bleibt auf der Karte
            text = T("kat.installiert", module=", ".join(katalog_installieren([m for m in module_umzug_fehlend() if m in da], k)))
        elif pfad == "/module/hochladen":
            login_bestaetigen(handler.client_address[0], wert("login_passwort"))
            if not dateien:
                raise ModulFehler(TS("mod.f_kein_zip"))
            info, ersetzt = modul_installieren(dateien[0][1])
            mid = info["steckbrief"]["id"]
            text = T("mod.installiert", modul=mid, version=info["steckbrief"]["version"])
            if info["vertrauen"]["stufe"] not in ("offiziell", "geprueft"):
                text += " " + T("mod.installiert_fremd")
        else:
            return handler.senden(T("http.nicht_gefunden"), "text/plain; charset=utf-8", 404)
    except (ModulFehler, ValueError, OSError) as ex:
        return handler.senden(seite_module(str(ex), True))
    handler.senden(seite_modul_neustart(text))
    threading.Thread(target=dienst_ausfuehren, args=("neustart",), daemon=True, name="dienst").start()


# ------------------------------------------------------------------ Hilfe: FAQ und Anleitungen der Module
def modul_faq_liste():
    """[(key, frage, antwort)] der FAQ-Einträge laufender Module."""
    return [(f["key"], modul_text(f["id"], f["frage"]), modul_text(f["id"], f["antwort"])) for f in MODUL_FAQ]


def modul_anleitungen_liste():
    return [(a["key"], modul_text(a["id"], a["titel"]), modul_text(a["id"], a["text"])) for a in MODUL_ANLEITUNGEN]


def _modul_menuepunkt(p, m):
    if not darf_recht(p["recht"]) or not darf_pfad("GET", p["pfad"]):
        return ""
    text = f'{p["symbol"]} {html.escape(modul_text(p["id"], p["titel"]))}'
    return f'<a href="{html.escape(p["pfad"])}"{" class=aktiv" if m["aktiv"] == "m:" + p["id"] else ""}>{text}</a>'


def modul_menue_eintraege():
    """[(href, Text)] der Menüpunkte laufender Module, die das Konto sehen darf."""
    return [(m["pfad"], f'{m["symbol"]} {html.escape(modul_text(m["id"], m["titel"]))}')
            for m in MODUL_MENUE if darf_recht(m["recht"]) and darf_pfad("GET", m["pfad"])]
