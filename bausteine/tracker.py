# Baustein von FloraSpec: Tracker (App-Seite): Gelbtafel-Kamera, Befall melden, Karten.
# Kein eigenständiges Modul: floraspec.py lädt alle Bausteine der Reihe nach in einen gemeinsamen
# Namensraum (wie früher die eine große Datei). Reihenfolge und Übersicht: bausteine/README.md

# Gelbtafeln fangen Trauermücken, Weiße Fliegen, Thripse, Blattläuse … FloraSpec sucht die Tafel (große, kräftig gelbe,
# rechteckige Fläche), zählt darauf dunkle und helle Punkte und ordnet sie grob nach Größe ein. Gedruckte Gitterlinien
# und der Tafelrand fallen raus (zu lang/dünn bzw. am Rand). Eine echte Bestimmung kann später ein KI-Modell liefern:
# Ist FLORASPEC_KI_URL gesetzt, schickt FloraSpec das Foto dorthin (POST image/jpeg) und nimmt dessen Antwort
# {"tiere": [{"x": 0–1, "y": 0–1, "art": "…", "mm": Zahl, "sicher": 0–1}, …]} statt der eigenen Zählung.
TRACKER_ALARM_MIN = 30                  # bei Befall alle 30 Min. ein Foto – bis „gesehen“ oder „ignorieren“
TRACKER_MAX = 3000                      # so viele Zählungen merken
TRACKER_ARTEN = ("winzig", "klein", "mittel", "gross", "hell")


def tracker_an(cfg):
    """Trackercam: Freecam, die nach Tracker-Plan fotografiert (Gelbtafel, Hygrometer, Erde – was markiert ist)."""
    return cfg.get("modus") == "frei" and bool(cfg.get("tracker"))


def gelbtafel_aktiv(cfg):
    """Gelbtafel zählen? Nur, wenn sie eingerichtet (markiert) und eingeschaltet ist. Trackercams von vor der
    Einrichtungsseite (ohne gelbtafel_an) zählen weiter wie bisher auf dem ganzen Bild."""
    if cfg.get("gelbtafel_an") is not None:
        return bool(cfg["gelbtafel_an"])
    return tracker_an(cfg)


def gelbtafel_im_bild(cfg, bild):
    """gelbtafel_zaehlen() mit den Einstellungen dieser Kamera (Bereich, Tafelgröße)."""
    return gelbtafel_zaehlen(bild, cfg.get("gelbtafel_bereich") or None, int(cfg.get("tracker_laenge_mm") or 250),
                             int(cfg.get("tracker_breite_mm") or 100))


def tracker_stand():
    return json_lesen(P().ordner / "tracker.json", {"liste": [], "basis": None, "alarm": None, "ruhe_bis": ""})


def tracker_intervall(cfg):
    """Minuten zwischen zwei Fotos: Tracker ca. N am Tag (bei Befall alle 30 Min.), sonst wie eingestellt."""
    if not tracker_an(cfg):
        return int(cfg.get("frei_intervall") or 0)
    if tracker_stand().get("alarm"):
        return TRACKER_ALARM_MIN
    return max(30, 1440 // max(1, int(cfg.get("tracker_fotos_tag") or 10)))


def schaedlinge_ki(daten):
    """Schnittstelle für ein späteres KI-Modell (siehe oben). None = nicht eingerichtet oder Fehler (dann grob zählen)."""
    url = os.environ.get("FLORASPEC_KI_URL", "").strip()
    if not url or not daten:
        return None
    try:
        anfrage = urllib.request.Request(url, data=daten, headers={"Content-Type": "image/jpeg"}, method="POST")
        with urllib.request.urlopen(anfrage, timeout=60) as r:
            antwort = json.loads(r.read(2_000_000))
        tiere = []
        for t in antwort.get("tiere", [])[:2000]:
            x, y = float(t["x"]), float(t["y"])
            if 0 <= x <= 1 and 0 <= y <= 1:
                tiere.append({"x": round(x, 4), "y": round(y, 4), "mm": round(float(t.get("mm") or 0), 1),
                              "art": str(t.get("art") or "?")[:40], "sicher": round(float(t.get("sicher") or 0), 2)})
        return tiere
    except Exception as e:
        melde(f"KI-Erkennung ({url}) nicht erreichbar oder falsche Antwort – zähle grob selbst: {e!r}"[:300])
        return None


def tracker_zaehlen(cfg, bild, daten=None):
    """(Tiere, Tafelbereich, Quelle "ki"/"grob") – Tiere None: keine Gelbtafel zu sehen."""
    erg = gelbtafel_im_bild(cfg, bild)
    box = erg["tafel"] if erg else None
    ki = schaedlinge_ki(daten)
    if ki is not None:
        return ki, box, "ki"
    if not erg:
        return None, None, ""
    return erg["tiere"], box, "grob"


def tiere_anzahl(n):
    """„1 Tier“ / „5 Tiere“."""
    return T("tracker.tiere_eins") if n == 1 else T("tracker.tiere", n=n)


def tiere_text(tiere):
    """„3 × klein (Trauermücke?), 1 × hell (Weiße Fliege?)“"""
    zahl = {}
    for t in tiere:
        zahl[t["art"]] = zahl.get(t["art"], 0) + 1
    return ", ".join(f"{n} × " + (T(f"tracker.art_{a}") if a in TRACKER_ARTEN else a)
                     for a, n in sorted(zahl.items(), key=lambda x: -x[1])) or "–"


def tracker_auswerten(cfg, zeit, pfad):
    """Gelbtafel auf einem neuen Foto zählen. Unauffällige Fotos (keine neuen Tiere) werden gelöscht, sobald das
    nächste kommt – das neueste und das erste des Tages bleiben. Viele neue Tiere seit „gesehen“: Warnung (nur App)
    und alle 30 Min. ein Foto, bis man „gesehen, kümmere mich“ oder „ignorieren“ drückt."""
    daten = pfad.read_bytes()
    with Image.open(io.BytesIO(daten)) as b:
        bild = b.convert("RGB")
    tiere, box, quelle = tracker_zaehlen(cfg, bild, daten)
    warnung = None
    with P().sperre:
        s = tracker_stand()
        liste = s.get("liste") or []
        e = {"zeit": zeit.replace(microsecond=0).isoformat(), "datei": f"{pfad.parent.name}/{pfad.name}"}
        liste.append(e)
        liste.sort(key=lambda x: x["zeit"])
        neuestes = liste[-1] is e
        vorher = next((x for x in reversed(liste[:liste.index(e)]) if x.get("n") is not None), None)
        if tiere is None:
            e.update(n=None, auffaellig=True)
            if not vorher or liste[liste.index(e) - 1].get("n") is not None:
                melde("Tracker: keine Gelbtafel im Bild gefunden (verdeckt, zu dunkel oder verrutscht?)")
        else:
            n = len(tiere)
            e.update(n=n, tiere=tiere[:500], box=box, quelle=quelle)
            basis = s.get("basis")
            if neuestes and (basis is None or n < basis - 2):
                if basis is not None:
                    melde(f"Tracker: {n} statt {basis} Tiere – neue oder gereinigte Gelbtafel? Zähle ab jetzt neu.")
                basis = s["basis"] = n
            if neuestes and s.get("alarm"):
                s["alarm"]["n"] = n
            elif neuestes and basis is not None and n - basis >= int(cfg.get("tracker_schwelle") or 3) \
                    and (s.get("ruhe_bis") or "") < e["zeit"]:
                s["alarm"] = {"seit": e["zeit"], "basis": basis, "n": n}
                warnung = {"neu": n - basis, "n": n, "arten": tiere_text(tiere)}
            e["auffaellig"] = bool(s.get("alarm")) or vorher is None or n > vorher["n"] or vorher["zeit"][:10] != e["zeit"][:10]
            if neuestes and vorher and not vorher.get("auffaellig") and vorher.get("datei"):
                alt = frei_ordner(cfg) / vorher["datei"]
                if FREI_DATEI.fullmatch(alt.name) and TAG_ORDNER.fullmatch(alt.parent.name):
                    alt.unlink(missing_ok=True)
                vorher["datei"] = ""
                vorher.pop("tiere", None)
        s["liste"] = liste[-TRACKER_MAX:]
        json_schreiben(P().ordner / "tracker.json", s)
    if warnung:
        warnen("schaedlinge", "warn.schaedlinge", warnung, foto_pfad=pfad)
        P().jetzt_foto.set()                # neu planen: ab jetzt alle 30 Min.
    return tiere


def tracker_post(form):
    aktion = (form.get("aktion") or [""])[0]
    if aktion not in ("gesehen", "ignorieren"):
        raise ValueError(T("http.nicht_gefunden"))
    with P().sperre:
        s = tracker_stand()
        n = next((x["n"] for x in reversed(s.get("liste") or []) if x.get("n") is not None), s.get("basis"))
        s.update(basis=n, alarm=None)
        if aktion == "ignorieren":
            s["ruhe_bis"] = (datetime.now() + timedelta(hours=24)).replace(microsecond=0).isoformat()
        json_schreiben(P().ordner / "tracker.json", s)
    warnungen_erledigen(lambda w: w["art"] == "schaedlinge",
                        "Tracker: gesehen" if aktion == "gesehen" else "Tracker: ignoriert")
    melde("Tracker: Befall gesehen – zähle ab jetzt neue Tiere" if aktion == "gesehen"
          else "Tracker: Befall ignoriert – 24 Std. keine neue Warnung")
    P().jetzt_foto.set()                    # wieder normaler Plan
    return T("tracker.gesehen_ok") if aktion == "gesehen" else T("tracker.ignoriert_ok")


def tracker_karte(cfg):
    e = html.escape
    s = tracker_stand()
    liste = s.get("liste") or []
    letzte = next((x for x in reversed(liste) if x.get("n") is not None), None)
    plan = (T("tracker.plan_alarm", n=TRACKER_ALARM_MIN) if s.get("alarm")
            else T("tracker.plan", n=int(cfg.get("tracker_fotos_tag") or 10)))
    if liste and liste[-1].get("n") is None:
        stand = f'<p class="minus"><b>{T("tracker.keine_tafel")}</b></p>'
    elif not letzte:
        stand = f'<p>{T("tracker.noch_nichts")}</p>'
    else:
        stand = (f'<p><b>{T("tracker.stand", anzahl=tiere_anzahl(letzte["n"]), neu=max(0, letzte["n"] - (s.get("basis") or 0)))}</b></p>'
                 f'<p class="klein">{e(tiere_text(letzte.get("tiere") or []))} · {e(datum_zeit_kurz(letzte["zeit"]))}'
                 f'{" · KI" if letzte.get("quelle") == "ki" else ""}</p>')
    alarm = ""
    if s.get("alarm"):
        a = s["alarm"]
        alarm = (f'<div style="border:2px solid var(--gefahr);border-radius:10px;padding:10px 12px;margin:8px 0">'
                 f'<p style="margin:0 0 8px"><b>🚨 {T("tracker.alarm", neu=a["n"] - a["basis"], seit=e(datum_zeit_kurz(a["seit"])))}</b></p>'
                 f'<form method="post" action="/tracker" style="display:flex;gap:8px;flex-wrap:wrap;margin:0">'
                 f'<button name="aktion" value="gesehen">👀 {T("tracker.gesehen")}</button>'
                 f'<button name="aktion" value="ignorieren" class="zweit">🙈 {T("tracker.ignorieren")}</button></form></div>')
    elif (s.get("ruhe_bis") or "") > datetime.now().isoformat():
        alarm = f'<p class="klein">🙈 {T("tracker.ruhe", bis=e(datum_zeit_kurz(s["ruhe_bis"])))}</p>'
    bild = ""
    mit_foto = next((x for x in reversed(liste) if x.get("datei") and (frei_ordner(cfg) / x["datei"]).is_file()), None)
    if mit_foto:
        marken = "".join(
            f'<rect x="{t["x"] * 1000 - 9:.0f}" y="{t["y"] * 1000 - 12:.0f}" width="18" height="24" fill="none" '
            f'stroke="{"#1e88e5" if t["art"] == "hell" else "#e53935"}" stroke-width="2" vector-effect="non-scaling-stroke"/>'
            for t in mit_foto.get("tiere") or [])
        url = f'/freifoto?f={urllib.parse.quote(mit_foto["datei"])}'
        bild = (f'<div style="position:relative;max-width:100%"><a href="{url}" target="_blank">'
                f'<img class="foto" src="{url}" alt="" style="display:block"></a>'
                f'<svg viewBox="0 0 1000 1000" preserveAspectRatio="none" style="position:absolute;inset:0;width:100%;height:100%;pointer-events:none">'
                f'{marken}</svg></div><p class="klein">{T("tracker.markiert")}</p>')
    grenze = (datetime.now() - timedelta(days=7)).isoformat()
    punkte = [x for x in liste if x.get("n") is not None and x["zeit"] >= grenze]
    verlauf = ""
    if len(punkte) >= 2:
        t0 = datetime.fromisoformat(punkte[0]["zeit"]).timestamp()
        t1 = max(t0 + 1, datetime.fromisoformat(punkte[-1]["zeit"]).timestamp())
        hoch = max(1, max(x["n"] for x in punkte))
        pts = " ".join(f'{(datetime.fromisoformat(x["zeit"]).timestamp() - t0) / (t1 - t0) * 600:.1f},'
                       f'{150 - x["n"] / hoch * 140:.1f}' for x in punkte)
        verlauf = (f'<svg viewBox="0 0 600 160" style="width:100%;height:auto;background:var(--bg);border-radius:8px">'
                   f'<polyline fill="none" stroke="var(--akzent)" stroke-width="2" points="{pts}"/>'
                   f'<text x="4" y="14" font-size="11" fill="currentColor">{hoch}</text>'
                   f'<text x="4" y="156" font-size="11" fill="currentColor">0 · {T("tracker.verlauf")}</text></svg>')
    return (f'<div class="karte"><h3 style="margin-top:0">🪰 {T("tracker.titel")}</h3><p class="klein">{e(plan)}</p>'
            f'{alarm}{stand}{bild}{verlauf}<form method="post" action="/jetzt" style="margin-top:10px">'
            f'<button class="zweit">📸 {T("tracker.jetzt")}</button></form></div>')


# Auf Pflanzenkameras: Ist eine Gelbtafel markiert und eingeschaltet, wird sie bei jedem Foto mitgezählt. Die Kamera macht dabei nichts anders
# (kein 30-Min.-Takt) – es gibt nur einen Hinweis in der App, wenn deutlich mehr Tiere drauf sind.
def schaedlinge_nebenbei(cfg, zeit, bild):
    if not gelbtafel_aktiv(cfg):
        return
    erg = gelbtafel_im_bild(cfg, bild)
    if not erg:
        return
    tiere = erg["tiere"]
    n = len(tiere)
    warnung = None
    with P().sperre:
        s = json_lesen(P().ordner / "schaedlinge.json", {})
        basis = s.get("basis")
        if basis is None or n < basis - 2:
            basis = n
        if n - basis >= int(cfg.get("tracker_schwelle") or 3):
            warnung = {"neu": n - basis, "n": n, "arten": tiere_text(tiere)}
            basis = n                       # nächster Hinweis erst bei weiteren neuen Tieren
        json_schreiben(P().ordner / "schaedlinge.json", {"basis": basis, "n": n, "zeit": zeit.replace(microsecond=0).isoformat(),
                                                         "arten": tiere_text(tiere), "tiere": tiere[:500]})
    if warnung:
        warnen("schaedlinge", "warn.schaedlinge_pflanze", warnung)


def gelbtafel_kachel(cfg):
    """Kachel in der Übersicht einer Growcam: Tiere auf der Gelbtafel (nur, wenn eingerichtet)."""
    if not gelbtafel_aktiv(cfg):
        return ""
    s = json_lesen(P().ordner / "schaedlinge.json", {})
    if s.get("n") is None:
        zahl, unter = "–", T("tracker.noch_nichts")
    else:
        neu = max(0, s["n"] - (s.get("basis") or 0))
        zahl = f'{s["n"]}'
        unter = (T("te.kachel_neu", neu=neu) + " · " if neu else "") + html.escape(s.get("arten") or "–") \
            + f' · {html.escape(datum_zeit_kurz(s["zeit"]))}'
    ziel = "/tracker_einrichten" if darf("einstellungen") else "/"
    return (f'<a class="kachel" href="{ziel}" style="text-decoration:none;color:inherit"><div class="titel">🪰 {T("te.gelbtafel")}</div>'
            f'<div class="zahl">{zahl}</div><div class="klein">{unter}</div></a>')
