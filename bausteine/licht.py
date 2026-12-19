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
