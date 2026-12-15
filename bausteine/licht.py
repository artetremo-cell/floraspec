# Baustein von FloraSpec: Licht: Lichtplan, Sonnenzeiten, Ort suchen, Lichtkontrolle.
# Kein eigenständiges Modul: floraspec.py lädt alle Bausteine der Reihe nach in einen gemeinsamen
# Namensraum (wie früher die eine große Datei). Reihenfolge und Übersicht: bausteine/README.md

def licht_plan(cfg):
    """(an, aus) in Minuten seit Mitternacht; an == aus heißt Dauerlicht (24 Stunden).
    None, wenn kein Lichtplan eingetragen ist (bei Tageslicht gibt es nie einen)."""
    if cfg.get("licht_art") == "tageslicht":
        return None
    try:
        h, m = (int(v) for v in cfg["licht_an"].split(":"))
        an = h * 60 + m
        if cfg.get("licht_stunden") not in (None, ""):
            return an, int(round(an + float(cfg["licht_stunden"]) * 60)) % 1440
        h, m = (int(v) for v in cfg["licht_aus"].split(":"))
        return an, h * 60 + m
    except (ValueError, AttributeError, KeyError, TypeError, OverflowError):
        return None


def licht_stunden(cfg):
    plan = licht_plan(cfg)
    if not plan:
        return None
    return ((plan[1] - plan[0]) % 1440) / 60 or 24


def licht_text(cfg):
    plan = licht_plan(cfg)
    if not plan:
        art = cfg.get("licht_art", "kunstlicht")
        s = sonnenzeiten(cfg)
        if s is not None:
            return T("licht.text_tageslicht") + ", " + sonne_text(s)
        return {"tageslicht": T("licht.text_tageslicht"), "beides": T("licht.text_beides")}.get(art, T("licht.unbekannt"))
    st = licht_stunden(cfg)
    if st == 24:
        return T("licht.text_dauer")
    z = lambda m: f"{m // 60:02d}:{m % 60:02d}"
    return T("licht.text", plan=f"{st:g}/{24 - st:g}", an=z(plan[0]), aus=z(plan[1]))


def koordinaten_lesen(text):
    """„52.52, 13.40“, „52,5 13,4“ (Google Maps, deutsches Komma) → (breite, laenge); ValueError sonst."""
    zahlen = re.findall(r"-?\d+(?:[.,]\d+)?", text or "")
    if len(zahlen) != 2:
        raise ValueError
    breite, laenge = (float(z.replace(",", ".")) for z in zahlen)
    if not (-90 <= breite <= 90 and -180 <= laenge <= 180):
        raise ValueError
    return breite, laenge
ORT_SUCHE = "https://nominatim.openstreetmap.org/search"


def ort_suchen(name):
    """Ortsname → bis zu 5 Treffer [{"name", "koord"}] über OpenStreetMap (Nominatim).
    Nur beim Eintragen; danach rechnet FloraSpec mit den gespeicherten Koordinaten offline.
    ValueError mit lesbarem Text, wenn das Netz fehlt."""
    url = ORT_SUCHE + "?" + urllib.parse.urlencode({"q": name, "format": "jsonv2", "limit": 5,
                                                    "addressdetails": 1, "featureType": "settlement"})
    anfrage = urllib.request.Request(url, headers={
        "User-Agent": f"floraspec ({REPO_URL})",
        "Accept-Language": f"{SPRACHE['code']},en"})
    try:
        with urllib.request.urlopen(anfrage, timeout=10) as r:
            daten = json.loads(r.read())
    except (urllib.error.URLError, OSError, ValueError) as e:
        raise ValueError(T("fehler.ort_netz", grund=getattr(e, "reason", e))) from None
    treffer = []
    for d in daten if isinstance(daten, list) else []:
        try:
            breite, laenge = float(d["lat"]), float(d["lon"])
        except (KeyError, TypeError, ValueError):
            continue
        a = d.get("address") or {}
        teile = [d.get("name") or d.get("display_name", "").split(",")[0], a.get("state"), a.get("country")]
        name_neu = ", ".join(dict.fromkeys(x for x in teile if x))
        koord = f"{breite:.2f}, {laenge:.2f}"
        if all(x["koord"] != koord for x in treffer):
            treffer.append({"name": name_neu[:100], "koord": koord})
    return treffer


def sonnenzeiten(cfg, tag=None):
    """Sonne für diese Kamera (nur bei Tageslicht mit Koordinaten), sonst None."""
    if cfg.get("licht_art") != "tageslicht" or not cfg.get("koordinaten"):
        return None
    try:
        return sonne(*koordinaten_lesen(cfg["koordinaten"]), tag or date.today())
    except ValueError:
        return None


def sonne_text(s):
    if s == "tag":
        return T("sonne.polartag")
    if s == "nacht":
        return T("sonne.polarnacht")
    z = lambda m: f"{int(m) % 1440 // 60:02d}:{int(m) % 60:02d}"
    return T("sonne.zeiten", auf=z(s[0]), unter=z(s[1]))


def im_dunkeln(cfg, t):
    """True, wenn t zwischen „aus“ und „an“ + LICHT_KONTROLLE liegt (dann kein Foto).
    Bei Tageslicht mit Koordinaten: zwischen Sonnenuntergang und -aufgang."""
    s = sonnenzeiten(cfg, t.date())
    if s is not None:
        if s in ("tag", "nacht"):
            return s == "nacht"
        m = t.hour * 60 + t.minute + t.second / 60
        return not (s[0] <= m < s[1])
    plan = licht_plan(cfg)
    if not plan or plan[0] == plan[1]:
        return False
    an, aus = plan
    bis = (an + LICHT_KONTROLLE) % 1440
    m = t.hour * 60 + t.minute + t.second / 60
    return aus <= m < bis if aus < bis else (m >= aus or m < bis)


def naechste_kontrolle(cfg, nach):
    """Zeitpunkt der nächsten Lichtkontrolle (LICHT_KONTROLLE Min. nach dem Einschalten)."""
    plan = licht_plan(cfg)
    if not plan or plan[0] == plan[1]:
        return None
    t = nach.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(minutes=plan[0] + LICHT_KONTROLLE)
    while t <= nach:
        t += timedelta(days=1)
    return t


def licht_kontrolle(cfg):
    """Erstes Foto nach dem Einschalten: ist das Licht an, und zwar überall?"""
    messungen = lese_messungen()
    if not messungen or not cfg["licht_ueberwachen"]:
        return
    korrigiere(messungen)
    neu = messungen[-1]
    plan = licht_plan(cfg)
    if not plan:
        return
    an = f"{plan[0] // 60:02d}:{plan[0] % 60:02d}"
    if neu["gemessen"] != "1":
        warnen("licht_morgen", "warn.licht_morgen",
               {"an": an, "minuten": LICHT_KONTROLLE, "hell": f"{float(neu['helligkeit']):.0f}"}, neu)
        return
    # Vergleich mit den hellen Fotos vom Vortag an derselben Kamera-Position: Gesamthelligkeit und
    # Helligkeitsverteilung im Bild (3×3 Felder). Fällt eine von mehreren Lampen aus, wird ein Teil
    # des Bildes dunkler – das fällt auch auf, wenn die Kamera die Belichtung nachregelt.
    jetzt = datetime.fromisoformat(neu["zeit"])
    ref = [m for m in messungen[:-1] if m["gemessen"] == "1" and m["position"] == neu["position"]
           and not m["ausgeschlossen"] and timedelta(hours=2) < jetzt - datetime.fromisoformat(m["zeit"]) < timedelta(hours=36)][-6:]
    hell = float(neu["helligkeit"])
    if len(ref) < 2:
        melde(f"Lichtkontrolle {an}: Licht ist an (Helligkeit {hell:.0f}) – noch keine Vergleichsfotos")
        return
    ref_hell = statistics.median(float(m["helligkeit"]) for m in ref)

    def felder(datei):
        g = Image.open(P().fotos / datei).convert("L")
        w, h = g.size
        v = [ImageStat.Stat(g.crop((x * w // 3, y * h // 3, (x + 1) * w // 3, (y + 1) * h // 3))).mean[0]
             for y in range(3) for x in range(3)]
        mittel = sum(v) / 9 or 1
        return [a / mittel for a in v]
    try:
        jetzt_f = felder(neu["datei"])
        ref_f = [statistics.median(sp) for sp in zip(*(felder(m["datei"]) for m in ref))]
        abweichung = max((abs(a / b - 1) for a, b in zip(jetzt_f, ref_f) if b > 0.01), default=0)
    except OSError:
        abweichung = 0
    # Hat FloraSpec seit den Vergleichsfotos die Belichtung nachgeregelt, sagt die Gesamthelligkeit nichts über die
    # Lampe – dann zählt nur die Verteilung im Bild (die bleibt beim Nachregeln gleich).
    nachgeregelt = any(m["zeit"] < belichtung_geaendert_seit() for m in ref)
    if (hell < ref_hell * 0.7 and not nachgeregelt) or abweichung > 0.25:
        warnen("licht_morgen", "warn.licht_anders",
               {"hell": f"{hell:.0f}", "sonst": f"{ref_hell:.0f}", "abweichung": f"{abweichung * 100:.0f}"}, neu)
    else:
        melde(f"Lichtkontrolle {an}: Licht ist an (Helligkeit {hell:.0f}, sonst {ref_hell:.0f})")
