# Baustein von FloraSpec: Grows: Liste, Download (ZIP), Löschen.
# Kein eigenständiges Modul: floraspec.py lädt alle Bausteine der Reihe nach in einen gemeinsamen
# Namensraum (wie früher die eine große Datei). Reihenfolge und Übersicht: bausteine/README.md

def datei_groesse(dateien):
    n = 0
    for f in dateien:
        try:
            if f.is_file():
                n += f.stat().st_size
        except OSError:
            pass
    return n


def ordner_groesse(*ordner):
    return sum(datei_groesse(o.rglob("*")) for o in ordner if o and o.is_dir())


def archiv_von(cfg):
    return Path(os.path.expanduser(cfg["archiv_ordner"]))


def grow_pfad(name):
    """Ordner eines abgeschlossenen Grows – nur echte Unterordner von grows/ (Schutz vor „../“)."""
    d = (P().grows / name).resolve() if name else None
    if not d or d.parent != P().grows.resolve() or not d.is_dir():
        raise ValueError(T("fehler.grow_unbekannt"))
    return d


def grows_liste():
    """Alle Grows dieser Kamera: der laufende (falls es Messungen gibt) und die abgeschlossenen,
    je mit Name, Zeitraum, Tagen, Messungen und Größe auf der Platte (inkl. Tagesfotos)."""
    cfg = lade_config()
    archiv = archiv_von(cfg)

    def eintrag(name, zeilen, groesse, laufend):
        zeiten = sorted(z["zeit"] for z in zeilen if z.get("zeit"))
        return {"name": name, "laufend": laufend, "von": zeiten[0][:10] if zeiten else "",
                "bis": zeiten[-1][:10] if zeiten else "", "tage": len({z[:10] for z in zeiten}),
                "messungen": len(zeilen), "groesse": groesse}

    def ohne_fotos(g, von, bis):            # Grow ohne Kamera: Zeitraum aus den Einstellungen statt aus den Messungen
        try:
            tage = (date.fromisoformat(bis[:10]) - date.fromisoformat(von[:10])).days + 1
        except (TypeError, ValueError):
            return g
        return {**g, "von": von[:10], "bis": bis[:10], "tage": max(1, tage)}
    erg = []
    jetzt = lese_messungen()
    if jetzt or cfg["grow_laeuft"]:
        tagesfotos = archiv.glob(TAGESFOTO_MUSTER) if archiv.is_dir() else []
        erg.append(eintrag(cfg["grow_name"] or T("grows.laufend_name"), jetzt,
                           ordner_groesse(P().fotos, P().tagebuch_fotos) + datei_groesse(tagesfotos), True))
        if not jetzt:
            erg[-1] = ohne_fotos(erg[-1], cfg.get("grow_start") or "", date.today().isoformat())
    if P().grows.is_dir():
        for d in sorted(P().grows.iterdir()):
            if not d.is_dir():
                continue
            zeilen = []
            if (d / "messungen.csv").is_file():
                with (d / "messungen.csv").open(newline="", encoding="utf-8") as f:
                    zeilen = list(csv.DictReader(f))
            erg.append(eintrag(d.name, zeilen, ordner_groesse(d, archiv / d.name), False))
            if not zeilen:
                g = json_lesen(d / "grow.json", {})
                erg[-1] = ohne_fotos(erg[-1], g.get("grow_start"), g.get("grow_ende"))
    return erg


def zip_teile(name=""):
    """[(Pfad im ZIP, Datei oder bytes)] eines Grows – name="" ist der laufende Grow.
    Enthält Messwerte (roh und umgerechnet), Messbilder, Tagesfotos, Tagebuch, Warnungen und Einstellungen."""
    cfg = lade_config()
    archiv = archiv_von(cfg)
    teile = []

    def ordner_dazu(ordner, ziel, muster="*"):
        if ordner.is_dir():
            for f in sorted(ordner.rglob(muster)):
                if f.is_file():
                    teile.append((f"{ziel}/{f.relative_to(ordner).as_posix()}".lstrip("/"), f))
    if not name:
        quelle = P().ordner
        for n in ("messungen.csv", "kamera.json", "ausgeschlossen.json", "warnungen.json", "tagebuch.json", "klima.json",
                  "status.json", *GROW_DATEIEN):     # wie im Archiv eines abgeschlossenen Grows
            if (quelle / n).is_file():
                teile.append((n, quelle / n))
        ordner_dazu(P().fotos, "fotos")
        ordner_dazu(P().tagebuch_fotos, "tagebuch")
        if archiv.is_dir():
            teile += [(f"tagesfotos/{f.name}", f) for f in sorted(archiv.glob(TAGESFOTO_MUSTER))]
        schnappschuss = {k: v for k, v in cfg.items() if k not in STANDARD_GLOBAL and k not in GEHEIME_FELDER}
        teile.append(("grow.json", (json.dumps(schnappschuss, indent=2, ensure_ascii=False) + "\n").encode()))
    else:
        quelle = grow_pfad(name)
        ordner_dazu(quelle, "")
        ordner_dazu(archiv / quelle.name, "tagesfotos")
    teile.append(("messwerte_umgerechnet.csv", csv_export(quelle)))
    return teile


def grow_loeschen(name):
    """Löscht einen abgeschlossenen Grow endgültig: seinen Ordner (Messwerte, Messbilder, Tagebuch …) und
    seine Tagesfotos im Unterordner des Tagesfoto-Ordners. Gibt die frei gewordenen Bytes zurück."""
    d = grow_pfad(name)
    archiv = archiv_von(lade_config())
    unter = archiv / d.name
    groesse = ordner_groesse(d, unter)
    messwerte_archiv_loeschen(P().id, d)
    with P().sperre, P().tagebuch_sperre:
        shutil.rmtree(d)
        if unter.is_dir() and unter.resolve().parent == archiv.resolve():
            for f in unter.glob(TAGESFOTO_MUSTER):    # nur FloraSpec-Tagesfotos, Eigenes bleibt liegen
                f.unlink()
            try:
                unter.rmdir()
            except OSError:
                melde(f"Ordner „{unter}“ enthält noch andere Dateien – bleibt erhalten")
    melde(f"Grow „{d.name}“ endgültig gelöscht ({platz_text(groesse)} frei geworden)")
    SPEICHER_WECKEN.set()
    return groesse


def seite_grows(meldung="", fehler=False):
    """Alle Grows der Kamera: sortierbar, als ZIP herunterladen, fortsetzen oder endgültig löschen."""
    cfg = lade_config()
    e = html.escape
    liste = grows_liste()
    datum = lambda iso: datum_text(iso, cfg["datumsformat"]) if iso else "–"
    anzahl_jetzt = len(lese_messungen())
    frage_f = T("grows.fortsetzen_frage") + (" " + T("grows.fortsetzen_anhaengen", n=anzahl_jetzt) if anzahl_jetzt else "")
    zeilen = []
    for g in liste:
        q = "" if g["laufend"] else urllib.parse.quote(g["name"])
        knoepfe = (f'<a href="/grow.zip?name={q}"><button type="button">⬇ {T("grows.zip")}</button></a> '
                   + (f'<a href="/daten.csv" download="{e(g["name"])}.csv">CSV</a>' if g["laufend"] else
                      f'<a href="/grow.csv?name={q}" download="{e(g["name"])}.csv">CSV</a>' if g["messungen"] else ""))
        if not g["laufend"]:
            knoepfe += (f' <form method="post" action="/fortsetzen" style="margin:0;display:inline" '
                        f'data-frage="{e(frage_f)}"><input type="hidden" name="name" '
                        f'value="{e(g["name"])}"><button>{T("grows.fortsetzen")}</button></form>'
                        f' <form method="post" action="/grow_loeschen" style="margin:0;display:inline" '
                        f'data-frage="{e(T("grows.loeschen_frage", name=g["name"], groesse=platz_text(g["groesse"])))}">'
                        f'<input type="hidden" name="name" value="{e(g["name"])}">'
                        f'<button class="gefahr">🗑 {T("grows.loeschen")}</button></form>')
        marke = f' <span class="info">{T("grows.laeuft")}</span>' if g["laufend"] else ""
        zeilen.append(f'<tr data-name="{e(g["name"].lower())}" data-start="{g["von"]}" data-groesse="{g["groesse"]}">'
                      f'<td><b>{e(g["name"])}</b>{marke}</td><td>{datum(g["von"])}</td><td>{datum(g["bis"])}</td>'
                      f'<td>{g["tage"]}</td><td>{g["messungen"]}</td><td>{platz_text(g["groesse"])}</td>'
                      f'<td style="white-space:nowrap;text-align:left">{knoepfe}</td></tr>')
    if meldung:
        farbe = "var(--gefahr)" if fehler else "var(--plus)"
        meldung = (f'<p style="border-left:4px solid {farbe};padding:6px 10px;background:var(--bg)">'
                   f'<b>{e(meldung)}</b></p>')
    if im_wlan():
        wlan = T("grows.wlan_an", adressen=" · ".join(f'<a href="{a}">{a}</a>' for a in netz_adressen()))
    else:
        wlan = (T("grows.wlan_aus", link='<a href="/system#netz">' + T("netz.titel") + "</a>") if darf("system")
                else T("grows.wlan_aus_fremd"))
    if not liste:
        inhalt = f"<p>{T('grows.keine')}</p>"
    else:
        gesamt = sum(g["groesse"] for g in liste)
        optionen = "".join(f'<option value="{k}">{t}</option>' for k, t in (
            ("neu", T("grows.sort_neu")), ("alt", T("grows.sort_alt")), ("name", T("grows.sort_name")),
            ("groesse", T("grows.sort_groesse"))))
        inhalt = f"""<p style="display:flex;gap:12px;flex-wrap:wrap;align-items:center">
<a href="/alle_grows.zip"><button type="button">⬇ {T("grows.alles", n=len(liste), groesse=platz_text(gesamt))}</button></a>
<label style="margin:0">{T("grows.sortieren")} <select id="sortierung" {bei_ereignis("change", "growsSortieren")}>{optionen}</select></label></p>
<div style="overflow-x:auto"><table id="grows"><tr><th>{T("grows.name")}</th><th>{T("grows.von")}</th><th>{T("grows.bis")}</th>
<th>{T("grows.tage")}</th><th>{T("grows.messungen")}</th><th>{T("grows.groesse")}</th><th></th></tr>{"".join(zeilen)}</table></div>
{SKRIPT}function growsSortieren(art){{var z=[].slice.call(document.querySelectorAll('#grows tr[data-name]'));if(!z.length)return;
var t=z[0].parentNode;z.sort(function(a,b){{var A=a.dataset,B=b.dataset;
if(art=='alt')return A.start<B.start?-1:A.start>B.start?1:0;
if(art=='name')return A.name.localeCompare(B.name);
if(art=='groesse')return B.groesse-A.groesse;
return A.start<B.start?1:A.start>B.start?-1:0}});
z.forEach(function(r){{t.appendChild(r)}});localStorage.setItem('floraspec-grows-sortierung',art)}}
(function(){{var a=localStorage.getItem('floraspec-grows-sortierung')||'neu';document.getElementById('sortierung').value=a;growsSortieren(a)}})();
aktion({{growsSortieren:function(el){{growsSortieren(el.value)}}}})</script>"""
    return seite(T("seite.grows"), f"""<div class="karte"><h3 style="margin-top:0">{T("grows.ueberschrift")}{hilfe_knopf("grows")}</h3>
{meldung}{inhalt}
<p class="klein">{T("grows.zip_hilfe")}</p>
<p class="klein">📶 {wlan}</p>
<p class="klein">{T("grows.hilfe")} {T("grows.loeschen_hilfe")}</p></div>""", aktiv="grows")
