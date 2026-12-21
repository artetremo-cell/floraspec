# Baustein von FloraSpec: Sprachpakete und T() für alle Texte.
# Kein eigenständiges Modul: floraspec.py lädt alle Bausteine der Reihe nach in einen gemeinsamen
# Namensraum (wie früher die eine große Datei). Reihenfolge und Übersicht: bausteine/README.md

# Alle Texte der Oberfläche, Warnungen und Telegram-Nachrichten stehen in sprachen/<code>.json.
# Eigene Sprache: en.json kopieren (z. B. nach fr.json), "_name" und die Texte übersetzen, FloraSpec neu
# starten. Fehlt ein Text, nimmt FloraSpec Englisch, dann Deutsch. Prüfen: floraspec.py --sprachen-pruefen
# Das Protokoll (floraspec.log) bleibt deutsch – es dient der Fehlersuche.
SPRACH_ORDNER = BASIS / "sprachen"
SPRACHE = {"code": "de"}                 # gewählte Sprache (config.json „sprache“)
_pakete = {}                             # code → (Änderungszeit, Texte)


def sprachen_laden():
    """Liest die Sprachpakete (neu) ein, wenn sie sich geändert haben – Übersetzer sehen Änderungen sofort."""
    vorhanden = set()
    for f in SPRACH_ORDNER.glob("*.json"):
        vorhanden.add(f.stem)
        try:
            zeit = f.stat().st_mtime
            if f.stem in _pakete and _pakete[f.stem][0] == zeit:
                continue
            daten = json.loads(f.read_text(encoding="utf-8"))
            if not isinstance(daten, dict):
                raise ValueError("kein JSON-Objekt")
            _pakete[f.stem] = (zeit, daten)
        except (OSError, ValueError) as e:
            print(f"Sprachpaket {f.name} wird ignoriert: {e}", flush=True)
    for code in list(_pakete):
        if code not in vorhanden:
            del _pakete[code]


def sprachen():
    """[(code, Name)] aller Sprachpakete, z. B. [("de", "Deutsch"), ("en", "English")]."""
    return sorted((c, str(d[1].get("_name", c))) for c, d in _pakete.items())


def T(schluessel, **werte):
    """Text in der gewählten Sprache; {platzhalter} werden mit werte gefüllt."""
    for code in (SPRACHE["code"], "en", "de"):
        text = _pakete.get(code, (0, {}))[1].get(schluessel)
        if isinstance(text, str):
            break
    else:
        for code in (SPRACHE["code"], "en", "de"):      # Texte von Modulen (einhaengen.zusatz_texte)
            text = ZUSATZ_TEXTE.get(code, {}).get(schluessel)
            if isinstance(text, str):
                break
        else:
            return schluessel
    if werte:
        try:
            return text.format(**werte)
        except (KeyError, ValueError, IndexError):
            return text
    return text


class TS:
    """Text, der erst beim Anzeigen übersetzt wird (str(ts)) – für Meldungen, die entstehen, bevor die Sprachpakete geladen
    sind (Kern-Module), oder die einen Sprachwechsel überleben sollen."""

    def __init__(self, schluessel, **werte):
        self.schluessel, self.werte = schluessel, werte

    def __str__(self):
        return T(self.schluessel, **self.werte)

    __repr__ = __str__


def standard_sprache():
    """Die im Installer gewählte Sprache; sonst Deutsch, wenn das System deutsch eingestellt ist, sonst Englisch."""
    if isinstance(INSTALLIERT, dict) and INSTALLIERT.get("sprache") in ("de", "en"):
        return INSTALLIERT["sprache"]
    lang = os.environ.get("LC_ALL") or os.environ.get("LC_MESSAGES") or os.environ.get("LANG") or ""
    if not lang:
        try:
            import locale
            lang = locale.getlocale()[0] or ""
        except (ValueError, ImportError):
            pass
    return "de" if lang.lower().startswith(("de", "german")) else "en"


def sprache_setzen(code):
    if code not in _pakete:
        raise ValueError(code)
    with config_sperre:
        roh = lade_gesamt()
        roh["sprache"] = code
        speichere_gesamt(roh)
    SPRACHE["code"] = code


def sprachen_pruefen():
    """floraspec.py --sprachen-pruefen: Welche Texte fehlen in welchem Sprachpaket, wo passen Platzhalter nicht?"""
    sprachen_laden()
    quelle = "\n".join(p.read_text(encoding="utf-8") for ordner in ("bausteine", "floraspec_kern")
                        for p in sorted((BASIS / ordner).glob("*.py")))
    # Kern-Module (Code im gemeinsamen Namensraum): mitgelieferte und installierte – seit 1.13 kommen fast alle aus dem
    # Katalog, für eine vollständige Prüfung also vorher alle installieren (python3 tests/modulquelle.py <Datenort>)
    for e in sorted(module_finden().values(), key=lambda e: e["id"]):
        for datei in (e["steckbrief"] or {}).get("bausteine", []):
            quelle += "\n" + (e["ordner"] / datei).read_text(encoding="utf-8")
    benutzt = set(re.findall(r"""\bTS?\(\s*["']([^"']+)["']""", quelle))
    for k in re.findall(r"""\bwarnen\(\s*["'][^"']+["']\s*,\s*["']([^"']+)["']""", quelle):
        benutzt |= {k + ".titel", k + ".text"}
    benutzt |= {f"nachricht.{a}" for a in ALLE_NACHRICHTEN} | {f"nachricht.gruppe.{g}" for g in NACHRICHTEN}
    for k in HILFE_THEMEN:                      # Hilfethemen (Fenster hinter den ?-Knöpfen)
        benutzt |= {f"hilfe.{k}.titel", f"hilfe.{k}.text"}
    # zusammengesetzte Schlüssel (T("kachel." + b) usw.)
    benutzt |= {f"kachel.{k}{x}" for k in KACHEL_IDS + tuple(z["thema"] for z in EINST_ZUSATZ) for x in ("", "_text")}
    benutzt |= {f"einst.kat.{k}" for k, _, _ in EINST_KATEGORIEN}
    benutzt |= {f"sensoren.art_{a}" for a in ("klima", "boden", "anzeige")} | {f"sensor.keiner_{a}" for a in ("sensornamen", "boden", "abgleich")}
    benutzt |= {f"pp.wert_{k}" for k in PROFIL_GRENZEN}
    benutzt |= {f"klima.phase_{p}" for p in PHASEN} | {f"klima.quelle_{q}" for q in KLIMA_QUELLEN}
    benutzt |= {f"klima.stufe_{x}" for x in ("ok", "niedrig", "hoch")}
    benutzt |= {f"zert.g.{g}{x}" for g in ZERT_GERAETE for x in ("", "_text")}
    benutzt |= {f"recht.{r}{x}" for r in RECHTE for x in ("", "_text")} | {f"rechte.gruppe_{g}" for g, _ in RECHTE_GRUPPEN}
    benutzt |= {f"faq.{k}.{x}" for k in FAQ_THEMEN for x in ("frage", "antwort")}
    benutzt |= {f"anl.{k}.{x}" for k in ANLEITUNGEN for x in ("titel", "text")}
    benutzt |= {f"ub.{liste}.{k}" for liste, ids in UB_LISTEN.items() for k in ids + uebersicht_ids(liste)}
    benutzt |= {f"kal.wdh_{w or 'keine'}" for w in KALENDER_WIEDERHOLUNG} | {"kal.tg_abgelehnt", "kal.tg_ausgetragen"}
    benutzt |= ({f"groesse.{g}" for g in GROESSEN_FEST} | {f"ws.art_{a}" for a in ("keine",) + WS_ARTEN}
                | {f"ws.standort_{s}" for s in STANDORTE})
    benutzt |= {f"usb.verwendung_{v}" for v in USB_VERWENDUNGEN}
    benutzt |= ({f"geraet.reset.{g}" for g in NEUSTART_TEXTE} | {f"geraet.f.{c}" for c in FEHLER_CODES}
                | {f"geraet.wlan_grund.{g}" for g in WLAN_GRUENDE} | {f"geraet.aufgabe_{a}" for a in GERAET_AUFGABEN}
                | {f"geraet.teil_{t}" for t in ("cpu", "wlan", "kamera", "psram", "sd")})
    benutzt |= {f"paket.{p}.{x}" for p, _ in PAKETE for x in ("titel", "frage", "text")}
    benutzt |= ({f"mod.stufe_{s}" for s in MODUL_STUFE_SYMBOL} | {f"mod.quelle_{q}" for q in ("mitgeliefert", "installiert")}
                | {f"mod.status_{s}" for s in ("an", "aus", "abhaengig", "fehler", "bestaetigen")})
    benutzt |= {k for a in ("ampel.label.", "ampel.stufe.", "ampel.wort.", "ampel.tun.") for k in _pakete.get("de", (0, {}))[1]
                if k.startswith(a)}         # Stufen und Wörter liefert floraspec_kern/ampel.py
    benutzt |= {f"ew.ort_{o}{x}" for o in ("zelt", "drinnen", "draussen") for x in ("", "_text")} | {"ew.warnung_app"}
    benutzt |= {f"ansicht.{a}" for a in ("einfach", "erweitert")}
    benutzt |= {"warn.massstab.titel", "warn.massstab.text", "rechte.gruppe_module"}     # alte gespeicherte Warnungen; Rechte von Modulen
    # Schlüssel, die mit if/else ausgewählt werden oder zuerst in einer Variablen stehen
    alle = set(_pakete.get("de", (0, {}))[1]) | set(ZUSATZ_TEXTE.get("de", {}))
    benutzt |= {k for k in re.findall(r"""["']([a-z_]+(?:\.[a-z0-9_]+)+)["']""", quelle) if k in alle}
    benutzt |= {k + x for k in re.findall(r"""["'](warn\.[a-z0-9_.]+)["']""", quelle) for x in (".titel", ".text") if k + x in alle}
    benutzt |= {f"kat.z_{z}" for z in ("verfuegbar", "installiert", "update", "aelter", "api", "alt")}
    for fn in SPRACH_SCHLUESSEL:
        benutzt |= set(fn())
    benutzt = {k for k in benutzt if not k.endswith((".", "_"))}
    fehlende_knoepfe = [k for k in HILFE_THEMEN if f'hilfe_knopf("{k}")' not in quelle]
    if fehlende_knoepfe:
        print("Hilfethemen ohne ?-Knopf:", ", ".join(fehlende_knoepfe))
    platz = lambda s: set(re.findall(r"\{(\w+)\}", s))
    de = _pakete.get("de", (0, {}))[1]
    ok = True
    for code, name in sprachen():
        texte = dict(ZUSATZ_TEXTE.get(code, {}), **_pakete[code][1])       # Kern + Sprachdateien der Kern-Module
        fehlt = sorted(k for k in benutzt if k not in texte)
        unbenutzt = sorted(k for k in texte if not k.startswith("_") and k not in benutzt)
        falsch = sorted(k for k in texte if k in de and not k.startswith("_") and isinstance(texte[k], str)
                        and platz(texte[k]) != platz(de[k]))
        print(f"{code} ({name}): {len(texte)} Texte – {len(fehlt)} fehlen, {len(falsch)} mit anderen Platzhaltern, "
              f"{len(unbenutzt)} unbenutzt")
        for titel, liste in (("fehlt", fehlt), ("Platzhalter", falsch), ("unbenutzt", unbenutzt)):
            for k in liste:
                print(f"   {titel}: {k}")
        ok = ok and not fehlt and not falsch and not (code == "de" and unbenutzt)     # verwaiste Texte fallen so gleich auf
    return ok
