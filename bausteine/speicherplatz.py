# Baustein von FloraSpec: Speicherplatz: Wächter, Messbilder löschen.
# Kein eigenständiges Modul: floraspec.py lädt alle Bausteine der Reihe nach in einen gemeinsamen
# Namensraum (wie früher die eine große Datei). Reihenfolge und Übersicht: bausteine/README.md

# Gilt für alle Kameras: FloraSpec prüft regelmäßig den freien Platz dort, wo es schreibt (daten/ und die
# Archivordner), und warnt einmal bei „knapp“ und – falls gewünscht – noch einmal bei „voll“.
SPEICHER_STANDARD = {"warnen": True, "grenze_gb": 2.0, "voll_warnen": True}
SPEICHER_VOLL_MB = 200              # darunter gilt der Speicher als voll (neue Fotos schlagen bald fehl)
SPEICHER_PRUEFEN_MIN = 5
SPEICHER_ZUSTAND = DATEN / "speicher.json"
SPEICHER_WECKEN = threading.Event()  # sofort neu prüfen (nach Einstellungen oder Löschen)
STUFEN = ("ok", "knapp", "voll")


def lade_speicher():
    s = dict(SPEICHER_STANDARD)
    gespeichert = lade_gesamt().get("speicher")
    if isinstance(gespeichert, dict):
        s.update(gespeichert)
    return s


def speicher_orte():
    """[(Ordner, frei in Bytes)] – je Laufwerk einmal, auf das FloraSpec schreibt (daten/ und Archivordner)."""
    ordner = [DATEN]
    for e in lade_gesamt().get("kameras", []):
        a = e.get("archiv_ordner") or str(standard_archiv(e.get("name") or "Kamera"))
        ordner.append(Path(os.path.expanduser(a)))
    erg, geraete = [], set()
    for o in ordner:
        vorhanden = o
        while not vorhanden.exists() and vorhanden != vorhanden.parent:
            vorhanden = vorhanden.parent        # Archivordner noch nicht angelegt → Laufwerk darüber
        try:
            geraet = vorhanden.stat().st_dev
            if geraet in geraete:
                continue
            geraete.add(geraet)
            erg.append((o, shutil.disk_usage(vorhanden).free))
        except OSError:
            continue
    return erg


def platz_text(b):
    if b >= 1e9:
        return f"{b / 1e9:.1f} GB"
    return f"{b / 1e6:.0f} MB" if b >= 1e6 else f"{b / 1e3:.0f} KB"


def speicher_stufe(frei, s, alt="ok"):
    """ok/knapp/voll. Zurück zu einer niedrigeren Stufe erst mit 10 % Luft, damit es nicht hin- und herspringt."""
    def grenze(bytes_, stufe):
        return bytes_ * (1.1 if STUFEN.index(alt) >= STUFEN.index(stufe) else 1)
    if s["voll_warnen"] and frei < grenze(SPEICHER_VOLL_MB * 1e6, "voll"):
        return "voll"
    if s["warnen"] and frei < grenze(float(s["grenze_gb"]) * 1e9, "knapp"):
        return "knapp"
    return "ok"


def speicher_pruefen():
    orte = speicher_orte()
    if not orte:
        return
    ordner, frei = min(orte, key=lambda x: x[1])
    z = json_lesen(SPEICHER_ZUSTAND, {})
    alt = z.get("stufe") if z.get("stufe") in STUFEN else "ok"
    neu = speicher_stufe(frei, lade_speicher(), alt)
    if neu == alt:
        return
    json_schreiben(SPEICHER_ZUSTAND, {"stufe": neu, "seit": datetime.now().replace(microsecond=0).isoformat(),
                                      "frei": frei, "ordner": str(ordner)})
    if STUFEN.index(neu) > STUFEN.index(alt):
        werte = {"frei": platz_text(frei), "ordner": str(ordner)}
        if neu == "voll":
            titel, text = T("speicher.voll.titel", **werte), T("speicher.voll.text", **werte)
        else:
            titel, text = T("speicher.knapp.titel", **werte), T("speicher.knapp.text", **werte)
        melde(f"WARNUNG: Speicherplatz {neu} – noch {platz_text(frei)} frei ({ordner})")
        benachrichtigen_allgemein(titel, text, "speicher")
    else:
        melde(f"Speicherplatz {'wieder ausreichend' if neu == 'ok' else 'nur noch knapp statt voll'}: "
              f"{platz_text(frei)} frei ({ordner})")


def speicher_waechter():
    while True:
        try:
            speicher_pruefen()
        except Exception as e:
            melde(f"Fehler bei der Speicherprüfung: {e!r}")
        SPEICHER_WECKEN.wait(SPEICHER_PRUEFEN_MIN * 60)
        SPEICHER_WECKEN.clear()


def speicher_formular(form):
    """POST /speicher: Einstellungen der Speicherwarnung (gilt für alle Kameras)."""
    try:
        grenze = float(form.get("grenze_gb", [""])[0].strip().replace(",", "."))
        if not 0.5 <= grenze <= 10000:
            raise ValueError
    except ValueError:
        raise ValueError(T("speicher.fehler_grenze")) from None
    s = {"warnen": "warnen" in form, "grenze_gb": grenze, "voll_warnen": "voll_warnen" in form}
    with config_sperre:
        roh = lade_gesamt()
        roh["speicher"] = s
        speichere_gesamt(roh)
    SPEICHER_WECKEN.set()
    melde(f"Speicherwarnung: {'an' if s['warnen'] else 'aus'} (unter {grenze:g} GB), "
          f"bei vollem Speicher: {'an' if s['voll_warnen'] else 'aus'}")
    return T("speicher.ok")


def messbilder():
    """[(Datei, Aufnahmezeit)] der Arbeitsfotos (Messbilder) des laufenden Grows; fremde Dateien zählen nicht."""
    erg = []
    for f in sorted(P().fotos.rglob("*.jpg")):
        try:
            erg.append((f, datetime.fromisoformat(datei_zeit(f.relative_to(P().fotos).as_posix()))))
        except (ValueError, IndexError):
            pass
    return erg


def messbilder_info():
    """(Anzahl, Bytes) der Messbilder dieser Kamera."""
    n = groesse = 0
    for f, _ in messbilder():
        try:
            groesse += f.stat().st_size
            n += 1
        except OSError:
            pass
    return n, groesse


def messbilder_loeschen(behalten_tage):
    """Löscht Messbilder des laufenden Grows: behalten_tage=0 alle, sonst bleiben die der letzten Tage.
    Messwerte, Tagesfotos, Tagebuch und abgeschlossene Grows bleiben unberührt. Gibt (Anzahl, Bytes) zurück."""
    grenze = datetime.now() - timedelta(days=behalten_tage)
    n = groesse = 0
    for f, zeit in messbilder():                # nur FloraSpec-Fotos, fremde Dateien bleiben
        if behalten_tage and zeit >= grenze:
            continue
        try:
            groesse += f.stat().st_size
            f.unlink()
            n += 1
        except OSError:
            pass
    for d in P().fotos.iterdir():
        if d.is_dir() and not any(d.iterdir()):
            d.rmdir()
    wie = {0: "alle", 1: "alle außer den letzten 24 Std."}.get(behalten_tage,
                                                             f"alle außer den letzten {behalten_tage} Tage")
    melde(f"Messbilder gelöscht ({wie}): {n} Fotos, {platz_text(groesse)} – Messwerte bleiben erhalten")
    SPEICHER_WECKEN.set()
    return n, groesse


def speicher_hinweis():
    """Hinweis oben auf jeder Seite, solange der Speicher knapp oder voll ist."""
    z = json_lesen(SPEICHER_ZUSTAND, {})
    if z.get("stufe") not in ("knapp", "voll"):
        return ""
    orte = speicher_orte()
    ordner, frei = min(orte, key=lambda x: x[1]) if orte else (z.get("ordner", ""), z.get("frei", 0))
    werte = {"frei": platz_text(frei), "ordner": html.escape(str(ordner)) if kamera_grenze() is None else "…"}
    if z["stufe"] == "voll":
        titel, text, farbe = T("speicher.voll.titel", **werte), T("speicher.voll.text", **werte), "var(--gefahr)"
    else:
        titel, text, farbe = T("speicher.knapp.titel", **werte), T("speicher.knapp.text", **werte), "#e69500"
    return f"""<div class="karte" style="border:3px solid {farbe}">
<h3 style="margin-top:0">💾 {titel}</h3><p>{text}</p></div>"""


def speicher_karte(meldung="", fehler=False):
    """Einstellungen der Speicherwarnung (gilt für alle Kameras) mit dem aktuellen freien Platz."""
    s = lade_speicher()
    e = html.escape
    zeilen = "".join(f"<tr><td>{e(str(o))}</td><td>{platz_text(f)}</td></tr>" for o, f in speicher_orte())
    if meldung:
        farbe = "var(--gefahr)" if fehler else "var(--plus)"
        meldung = (f'<p style="border-left:4px solid {farbe};padding:6px 10px;background:var(--bg)">'
                   f'<b>{e(meldung)}</b></p>')
    return f"""<div class="karte" id="speicher"><h3 style="margin-top:0">{T("speicher.titel")}{hilfe_knopf("speicher")}</h3>
{meldung}<p class="klein">{T("speicher.erklaerung", minuten=SPEICHER_PRUEFEN_MIN)}</p>
<table><tr><th>{T("speicher.ordner")}</th><th>{T("speicher.frei")}</th></tr>{zeilen}</table>
<form method="post" action="/speicher#speicher">
<label><input type="checkbox" name="warnen" {"checked" if s["warnen"] else ""}> {T("speicher.warnen")}</label>
<label>{T("speicher.grenze")}</label>
<input type="number" name="grenze_gb" value="{s["grenze_gb"]:g}" step="0.1" min="0.5" max="10000" required>
<label><input type="checkbox" name="voll_warnen" {"checked" if s["voll_warnen"] else ""}> {T("speicher.voll_warnen", mb=SPEICHER_VOLL_MB)}</label>
<p><button>{T("knopf.speichern")}</button></p></form></div>"""


aufgabe_anmelden("speicher", speicher_waechter)       # startet start.py (bausteine/einhaengen.py)
