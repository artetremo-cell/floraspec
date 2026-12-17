# Baustein von FloraSpec: Beschneiden: Pause zum Schneiden, Vorher/Nachher-Prüfung, Ausgleich im Wachstum.
# Kein eigenständiges Modul: floraspec.py lädt alle Bausteine der Reihe nach in einen gemeinsamen
# Namensraum (wie früher die eine große Datei). Reihenfolge und Übersicht: bausteine/README.md
#
# Ablauf wie beim Kamera-Umhängen: „Beschneiden starten“ macht Fotos von vorher und pausiert die Aufnahme (keine
# Hände im Bild, kein Alarm). „Fertig“ trägt den Beschnitt in kamera.json ("beschnitte") ein und macht Fotos von
# nachher. Danach vergleicht FloraSpec vorher/nachher: fehlen wirklich Blätter (rot im Vergleichsbild), sind welche
# gelb/braun geworden (orange) oder ist die Kamera verrutscht? Das Ergebnis kommt mit Bild ins Tagebuch.
# Im Wachstum zählt der Beschnitt nicht als Schrumpfen (Faktor vorher/nachher, siehe beschnitt_faktoren()).
# Wer ohne Knopf geschnitten hat, kann den Beschnitt nachtragen (Zeitraum) – auch aus der Sprung-Warnung heraus.

BESCHNITT_MAX_FAKTOR = 3.0              # mehr als 2/3 der Blattfläche auf einmal: eher ein Messfehler, nicht ausgleichen


def lade_beschnitte(pfad=None):
    return [b for b in lade_kamera_json(pfad).get("beschnitte", [])
            if isinstance(b, dict) and b.get("id") and b.get("start") and b.get("ende")]


def speichere_beschnitte(liste, pfad=None):
    pfad = pfad or P().kamera
    d = lade_kamera_json(pfad)
    d["beschnitte"] = sorted(liste, key=lambda b: b["ende"])
    json_schreiben(pfad, d)


def beschnitt_ende_letzter():
    """Ende des letzten Beschnitts (ISO) oder "" – die Sprungprüfung vergleicht nur Fotos danach."""
    return max((b["ende"] for b in lade_beschnitte()), default="")


def beschnitt_fenster(messungen, beschnitte):
    """Fotos während des Schneidens (nur beim Nachtragen möglich: Hände im Bild) zählen nicht."""
    for b in beschnitte:
        for m in messungen:
            if b["start"] <= m["zeit"] < b["ende"]:
                m["zaehlt"] = False
                m["beim_schneiden"] = True


def beschnitt_vorher_nachher(messungen, b, beschnitte=()):
    """Die hellen, gewerteten Fotos direkt vor und direkt nach einem Beschnitt (je bis zu EINMESS_FOTOS).
    beschnitte: alle Beschnitte – Fotos jenseits des nächsten Beschnitts gehören nicht mehr dazu, sonst würde bei
    zwei kurz aufeinander folgenden derselbe Rückgang doppelt ausgeglichen."""
    hell = [m for m in messungen if m["zaehlt"] and m.get("wert") is not None]
    alte = [m for m in hell if m["zeit"] < b["start"]]
    neue = [m for m in hell if m["zeit"] >= b["ende"]]
    andere = [x for x in beschnitte if x["id"] != b["id"]]
    if alte:
        ab = max((x["ende"] for x in andere if x["ende"] <= alte[-1]["zeit"]), default="")
        alte = [m for m in alte if m["zeit"] >= ab]
    naechster = min((x["start"] for x in andere if x["start"] >= b["ende"]), default=None)
    if naechster:
        neue = [m for m in neue if m["zeit"] < naechster]
    return alte[-EINMESS_FOTOS:], neue[:EINMESS_FOTOS]


def beschnitt_faktoren(messungen, beschnitte):
    """Setzt m["bf"] (alle Pflanzen) und m["bfw"] (je Pflanze): Mit diesem Faktor rechnet das Wachstum, als wäre
    nichts abgeschnitten worden – der Beschnitt zählt nicht als Schrumpfen, das Wachstum danach zählt normal.
    Faktor = Fläche vorher / nachher (Median der Fotos direkt davor/danach), nie unter 1. Die angezeigte
    Blattfläche bleibt der echte Wert. Liefert je Beschnitt {"id", "vorher", "nachher", "faktor"}."""
    for m in messungen:
        m["bf"] = 1.0
        m["bfw"] = [1.0] * len(m.get("werte") or [])
    infos = []
    for b in sorted(beschnitte, key=lambda b: b["ende"]):
        alte, neue = beschnitt_vorher_nachher(messungen, b, beschnitte)
        info = {"id": b["id"], "vorher": None, "nachher": None, "faktor": 1.0, "faktoren": []}
        if alte and neue:
            v, n = statistics.median(m["wert"] for m in alte), statistics.median(m["wert"] for m in neue)
            info.update(vorher=v, nachher=n)
            if v > 0 and n > 0:
                info["faktor"] = min(BESCHNITT_MAX_FAKTOR, max(1.0, v / n))
            for i in range(max(len(m["werte"]) for m in alte + neue)):
                va = [m["werte"][i] for m in alte if i < len(m["werte"]) and m["werte"][i]]
                na = [m["werte"][i] for m in neue if i < len(m["werte"]) and m["werte"][i]]
                f = info["faktor"]
                if va and na:
                    f = min(BESCHNITT_MAX_FAKTOR, max(1.0, statistics.median(va) / statistics.median(na)))
                info["faktoren"].append(f)
        for m in messungen:
            if m["zeit"] >= b["ende"]:
                m["bf"] *= info["faktor"]
                m["bfw"] = [x * (info["faktoren"][i] if i < len(info["faktoren"]) else info["faktor"])
                            for i, x in enumerate(m["bfw"])]
        infos.append(info)
    return infos


def pflanzen_faktor(i):
    """Faktor-Funktion für tageswerte(): Beschnitt-Ausgleich der Pflanze Nr. i+1."""
    return lambda m: m["bfw"][i] if i < len(m.get("bfw") or []) else m.get("bf", 1.0)


def beschnitt_pause():
    p = pause_info()
    return p if p and p.get("beschnitt") else None


def beschnitt_starten():
    """Schritt 1: Fotos von vorher, dann Aufnahme pausieren (keine Hände im Bild, keine Warnungen)."""
    if pause_info() or not lade_config()["grow_laeuft"]:
        return
    ok = serie("vorher")
    seit = datetime.now().replace(microsecond=0)
    alle = lese_messungen()
    if alle:
        seit = max(seit, datetime.fromisoformat(alle[-1]["zeit"]) + timedelta(seconds=1))
    json_schreiben(P().pause, {"seit": seit.isoformat(), "beschnitt": True})
    P().puffer_wecken.set()             # Kamera soll in der Pause nicht selbst fotografieren
    melde(f"Beschneiden gestartet: {ok} Fotos von vorher gemacht, automatische Aufnahme pausiert"
          if ok else "Beschneiden gestartet, aber die Kamera war nicht erreichbar – verglichen wird mit den "
                     "letzten Fotos davor. Automatische Aufnahme pausiert")


def beschnitt_fertig(notiz="", automatisch=False):
    """Schritt 2: Beschnitt eintragen, Fotos von nachher, vergleichen. Gibt die Id des Beschnitts zurück."""
    pause = beschnitt_pause()
    if not pause:
        return None
    with P().sperre:
        if not beschnitt_pause():       # Doppelklick: der erste Klick hat den Beschnitt schon eingetragen
            return None
        ende = datetime.now().replace(microsecond=0)
        alle = lese_messungen()
        if alle:
            ende = max(ende, datetime.fromisoformat(alle[-1]["zeit"]) + timedelta(seconds=1))
        b = {"id": os.urandom(4).hex(), "start": pause["seit"], "ende": ende.isoformat(), "notiz": notiz[:200]}
        if automatisch:
            b["automatisch"] = True
        speichere_beschnitte(lade_beschnitte() + [b])
        P().pause.unlink(missing_ok=True)
    # „Kamera bewegt?“ beginnt mit dem ersten Foto von nachher neu: Fehlende Blätter legen Hintergrund frei, das
    # sähe sonst wie eine verdrehte Kamera aus. Ob sie beim Schneiden verrutscht ist, prüft beschnitt_pruefen().
    z = bewegung_zustand()
    bewegung_zuruecksetzen()
    if z.get("basis"):
        json_schreiben(P().ordner / "bewegung.json", {"basis": z["basis"], "position": z.get("position")})
    ausreisser_offen("flaeche", loeschen=True)
    minuten = (ende - datetime.fromisoformat(pause["seit"])).total_seconds() / 60
    wie = f"automatisch abgeschlossen (nach {PAUSE_MAX_MIN} Min.)" if automatisch else "fertig"
    melde(f"Beschneiden {wie} nach {minuten:.0f} Min. Pause" + (f" ({notiz})" if notiz else ""))
    if not serie("nachher"):
        melde("Kamera nach dem Beschneiden nicht erreichbar – verglichen wird, sobald helle Fotos da sind")
    beschnitt_pruefen(b["id"])
    return b["id"]


def beschnitt_abbrechen():
    if beschnitt_pause():
        P().pause.unlink(missing_ok=True)
        melde("Beschneiden abgebrochen – nichts eingetragen, Aufnahme läuft weiter")


def _zeit_lesen(text):
    try:
        t = datetime.fromisoformat(text.strip()).replace(microsecond=0)
        if t.tzinfo:                    # gerechnet wird in Ortszeit ohne Zeitzone
            t = t.astimezone().replace(tzinfo=None)
        return t
    except (ValueError, OverflowError):
        raise ValueError(T("beschnitt.fehler_zeit")) from None


def beschnitt_nachtragen(start, ende, notiz=""):
    """Ohne Knopf geschnitten: Zeitraum eintragen (Fotos darin zählen nicht), dann vergleichen."""
    s, e = _zeit_lesen(start), _zeit_lesen(ende)
    if e < s:
        s, e = e, s
    if e > datetime.now() + timedelta(minutes=5):
        raise ValueError(T("beschnitt.fehler_zukunft"))
    alle = lese_messungen()
    if not alle or s.isoformat() <= alle[0]["zeit"]:
        raise ValueError(T("beschnitt.fehler_vor_grow"))
    with P().sperre:
        liste = lade_beschnitte()
        if any(b["start"] < e.isoformat() and s.isoformat() < b["ende"] for b in liste):
            raise ValueError(T("beschnitt.fehler_ueberschneidung"))
        b = {"id": os.urandom(4).hex(), "start": s.isoformat(), "ende": e.isoformat(), "notiz": notiz[:200],
             "nachgetragen": True}
        speichere_beschnitte(liste + [b])
    melde(f"Beschnitt nachgetragen: {s:%d.%m. %H:%M} bis {e:%d.%m. %H:%M}" + (f" ({notiz})" if notiz else ""))
    beschnitt_pruefen(b["id"])
    return b["id"]


def beschnitt_loeschen(bid):
    with P().sperre:
        liste = lade_beschnitte()
        neu = [b for b in liste if b["id"] != bid]
        if len(neu) == len(liste):
            return
        speichere_beschnitte(neu)
    melde("Beschnitt gelöscht – das Wachstum zählt den Rückgang wieder mit (Tagebuch-Eintrag bleibt)")


def _gelb_flaeche(m):
    """Gelbe Fläche in % des Messbereichs (gelb_prozent ist der Anteil an der Pflanze)."""
    try:
        f, g = float(m["flaeche_prozent"]), float(m.get("gelb_prozent") or 0)
    except ValueError:
        return 0.0
    return f * g / (100 - g) if g < 100 else f


def beschnitt_pruefen(bid):
    """Vergleicht die Fotos direkt vor und nach einem Beschnitt, speichert das Ergebnis ("pruefung") und
    schreibt es mit Vergleichsbild ins Tagebuch. Ohne helle Fotos auf beiden Seiten: später (beschnitt_offen())."""
    messungen = lese_messungen()
    korrigiere(messungen)
    b = next((x for x in lade_beschnitte() if x["id"] == bid), None)
    if not b:
        return None
    alte, neue = beschnitt_vorher_nachher(messungen, b, lade_beschnitte())
    if not neue:                        # gleich danach noch einmal geschnitten: mit den ersten Fotos danach vergleichen
        alte, neue = beschnitt_vorher_nachher(messungen, b)
    if not alte or not neue:
        return None
    cfg = lade_config()
    roh = lambda ms, k: statistics.median(float(m[k]) for m in ms)
    fv, fn = roh(alte, "flaeche_prozent"), roh(neue, "flaeche_prozent")
    gv, gn = statistics.median(map(_gelb_flaeche, alte)), statistics.median(map(_gelb_flaeche, neue))
    erg = {"zeit": datetime.now().replace(microsecond=0).isoformat(), "vorher": round(fv, 3), "nachher": round(fn, 3),
           "gelb_vorher": round(gv, 3), "gelb_nachher": round(gn, 3),
           "foto_vorher": alte[-1]["datei"], "foto_nachher": neue[0]["datei"]}
    bewegt = False
    bild = None
    try:
        mv, mn = alte[-1], neue[0]
        bv = Image.open(P().fotos / mv["datei"]).convert("RGB").resize(ANALYSE_GROESSE)
        bn = Image.open(P().fotos / mn["datei"]).convert("RGB").resize(ANALYSE_GROESSE)
        ev = messen(bv, cfg, punkte_verschieben(punkte_fuer(mv["zeit"]), versatz_lesen(mv.get("versatz"))))
        en = messen(bn, cfg, punkte_verschieben(punkte_fuer(mn["zeit"]), versatz_lesen(mn.get("versatz"))))
        _, gelb_n = gelb_anteil(bn, en["maske"])
        kv, kmv = bewegung_bild(bv)
        kn, kmn = bewegung_bild(bn)
        dx, dy, best, null, anteil = bewegung_vergleich(kv, kmv, kn, kmn)
        if anteil >= BEWEGUNG_MIN_FLAECHE and null < 1e9:
            # Nur die Verschiebung zählt: Fehlende Blätter verändern das Kantenbild auch ohne Bewegung
            grenze = WACKEL_GRENZE if cfg.get("halterung_wackelt") else BEWEGUNG_MIN_PX
            bewegt = max(abs(dx), abs(dy)) >= grenze and best < null * BEWEGUNG_BESSER
            erg["verschoben"] = [round(dx * 100 / BEWEGUNG_GROESSE[0], 1), round(dy * 100 / BEWEGUNG_GROESSE[1], 1)]
        u = beschnitt_unterschied(bv, bn, ev["maske"], en["maske"], gelb_n)
        erg.update(entfernt=round(u["entfernt"], 3), verfaerbt=round(u["verfaerbt"], 3), neu=round(u["neu"], 3))
        bild = u["bild"]
    except (OSError, ValueError) as e:
        melde(f"Beschnitt: Vergleichsbild nicht möglich ({e}) – geurteilt wird nur nach den Messwerten")
    stufe, rueckgang = beschnitt_urteil(fv, fn, gv, gn, bewegt, erg.get("entfernt"), erg.get("verfaerbt"))
    erg.update(stufe=stufe, rueckgang=round(rueckgang, 2), bewegt=bewegt)
    eintrag = beschnitt_tagebuch(b, erg, bild)
    with P().sperre:
        liste = lade_beschnitte()
        for x in liste:
            if x["id"] == bid:
                x["pruefung"] = erg
                if eintrag:
                    x["tagebuch"] = eintrag
        speichere_beschnitte(liste)
    warnungen_erledigen(lambda w: w["art"] == "sprung" and b["start"] <= w.get("foto_zeit", "") <= erg["zeit"],
                        "Beschnitt eingetragen")
    melde(f"Beschnitt geprüft: Blattfläche {fv:.2f} → {fn:.2f} % ({-rueckgang:+.1f} %), "
          f"entfernt {erg.get('entfernt', 0):.2f} % / verfärbt {erg.get('verfaerbt', 0):.2f} % des Bildes"
          f"{', Kamera verschoben' if bewegt else ''} → {stufe}")
    return erg


def beschnitt_offen():
    """Nach jedem hellen Foto: Beschnitte ohne Prüfung (Licht war aus, Kamera weg) nachholen."""
    for b in lade_beschnitte():
        if "pruefung" not in b:
            try:
                beschnitt_pruefen(b["id"])
            except Exception as e:
                melde(f"Beschnitt prüfen fehlgeschlagen: {e!r}")


def beschnitt_text(erg):
    """Ergebnis in einem Satz (für Seite und Tagebuch)."""
    return T("beschnitt.stufe." + erg["stufe"], rueckgang=zahl_text(erg["rueckgang"], 1),
             vorher=zahl_text(erg["vorher"], 2), nachher=zahl_text(erg["nachher"], 2))


def beschnitt_tagebuch(b, erg, bild):
    """Tagebuch-Eintrag (Pflege) mit Vergleichsbild – beim erneuten Prüfen wird derselbe Eintrag ersetzt."""
    try:
        text = "✂️ " + beschnitt_text(erg) + (f" – {b['notiz']}" if b.get("notiz") else "")
        zeit = b["ende"][:16] + ":00"
        with P().tagebuch_sperre:
            eintraege = lade_tagebuch()
            e = next((x for x in eintraege if x.get("beschnitt") == b["id"]), None)
            alte_fotos = (e or {}).get("fotos", [])
            fotos = [tagebuch_foto_speichern(bild, P().ordner, zeit)] if bild is not None else []
            if e is None:
                e = {"id": os.urandom(4).hex(), "erstellt": datetime.now().replace(microsecond=0).isoformat(),
                     "beschnitt": b["id"], "merken": False}
                eintraege.append(e)
            else:
                e["geaendert"] = datetime.now().replace(microsecond=0).isoformat()
            e.update(zeit=zeit, art="pflege", text=text, pflanzen=list(range(1, len(lade_config()["pflanzen"]) + 1)),
                     fotos=fotos or alte_fotos)
            speichere_tagebuch(eintraege)
            if fotos:
                for f in alte_fotos:
                    (P().ordner / "tagebuch" / f).unlink(missing_ok=True)
        return {"id": e["id"], "foto": (fotos or alte_fotos or [""])[0]}
    except Exception as e:
        melde(f"Beschnitt: Tagebuch-Eintrag nicht möglich ({e!r})")
        return None


def beschnitt_vorschlag():
    """Zeitraum für „Nachtragen“ aus der letzten offenen Sprung-Warnung: Die Warnung kommt erst mit dem
    Kontrollfoto – vom ersten kleineren Foto (Ende) zurück bis zum letzten großen (Start = 1 s danach).
    Ohne Warnung: die letzte Stunde."""
    w = next((x for x in reversed(offene_warnungen()) if x["art"] == "sprung" and x.get("foto_zeit")), None)
    if w:
        try:
            jetzt_w, vorher_w = float(w["werte"]["jetzt"]), float(w["werte"]["vorher"])
        except (KeyError, ValueError):
            jetzt_w = vorher_w = None
        ms = [m for m in lese_messungen() if m["gemessen"] == "1" and m["zeit"] <= w["foto_zeit"]]
        if ms and jetzt_w is not None:
            f = lambda m: float(m["flaeche_prozent"])
            i = len(ms) - 1
            while i > 0 and abs(f(ms[i - 1]) - jetzt_w) < abs(f(ms[i - 1]) - vorher_w):
                i -= 1
            ende = ms[i]["zeit"]
            start = (datetime.fromisoformat(ms[i - 1]["zeit"]) + timedelta(seconds=1)).isoformat() if i else ende
            return start, ende
    jetzt = datetime.now().replace(microsecond=0)
    return (jetzt - timedelta(hours=1)).isoformat(), jetzt.isoformat()


def beschnitt_liste_html():
    liste = list(reversed(lade_beschnitte()))
    if not liste:
        return f'<p class="klein">{T("beschnitt.keine")}</p>'
    messungen = lese_messungen()
    korrigiere(messungen)
    faktoren = {i["id"]: i for i in beschnitt_faktoren(messungen, lade_beschnitte())}
    farbe = {"ok": "var(--plus)", "nichts": "var(--warnung)", "verfaerbt": "var(--warnung)", "kamera": "var(--gefahr)"}
    teile = []
    for b in liste:
        p = b.get("pruefung")
        kopf = (f'<b>✂️ {html.escape(b["start"][:16].replace("T", " "))} – {html.escape(b["ende"][11:16])}</b>'
                + (f' · {html.escape(b["notiz"])}' if b.get("notiz") else "")
                + (f' <span class="klein">({T("beschnitt.nachgetragen")})</span>' if b.get("nachgetragen") else "")
                + (f' <span class="klein">({T("beschnitt.automatisch")})</span>' if b.get("automatisch") else ""))
        if p:
            f = faktoren.get(b["id"], {}).get("faktor", 1.0)
            text = (f'<p style="color:{farbe.get(p["stufe"], "inherit")}"><b>{html.escape(beschnitt_text(p))}</b></p>'
                    f'<p class="klein">{T("beschnitt.details", entfernt=zahl_text(p.get("entfernt", 0), 2), verfaerbt=zahl_text(p.get("verfaerbt", 0), 2), neu=zahl_text(p.get("neu", 0), 2), gelb_vorher=zahl_text(p["gelb_vorher"], 2), gelb_nachher=zahl_text(p["gelb_nachher"], 2), faktor=f"{f:.3f}")}'
                    + (f' {T("beschnitt.verschoben", dx=zahl_text(p["verschoben"][0], 1), dy=zahl_text(p["verschoben"][1], 1))}'
                       if p.get("verschoben") else "") + '</p>')
            foto = (b.get("tagebuch") or {}).get("foto")
            if foto and (P().ordner / "tagebuch" / foto).is_file():
                q = urllib.parse.quote(foto)
                text += (f'<div class="zwei"><div><div class="klein">{T("beschnitt.bild_legende")}</div>'
                         f'<a href="/tagebuch.jpg?grow=&f={q}" target="_blank"><img class="foto" src="/tagebuch.jpg?grow=&f={q}" alt=""></a></div>'
                         f'<div><div class="klein">{T("beschnitt.bild_nachher")}</div>'
                         f'<img class="foto" src="/foto?f={urllib.parse.quote(p["foto_nachher"])}" alt=""></div></div>')
        else:
            text = f'<p class="klein">{T("beschnitt.wartet")}</p>'
        knoepfe = (f'<form method="post" action="/beschneiden/pruefen" style="display:inline;margin:0">'
                   f'<input type="hidden" name="id" value="{html.escape(b["id"])}"><button type="submit">{T("beschnitt.neu_pruefen")}</button></form> '
                   f'<form method="post" action="/beschneiden/loeschen" style="display:inline;margin:0" '
                   f'onsubmit="return confirm({html.escape(json.dumps(T("beschnitt.loeschen_frage")))})">'
                   f'<input type="hidden" name="id" value="{html.escape(b["id"])}"><button class="gefahr">{T("beschnitt.loeschen")}</button></form>')
        teile.append(f'<div style="border-top:1px solid var(--linie);padding-top:10px;margin-top:10px">{kopf}{text}{knoepfe}</div>')
    return "".join(teile)


def seite_beschneiden(meldung=""):
    c = lade_config()
    start = ""
    if c["grow_laeuft"] and not pause_info():
        start = f"""<form method="post" action="/beschneiden/start" style="margin:0">
<p><button>✂️ {T("beschnitt.starten")}</button> <a href="/">{T("knopf.abbrechen")}</a></p></form>"""
    von, bis = beschnitt_vorschlag()
    nachtragen = ""
    if c["grow_laeuft"]:
        nachtragen = f"""<div class="karte"><h3 style="margin-top:0">{T("beschnitt.nachtragen_titel")}</h3>
<p>{T("beschnitt.nachtragen_text")}</p>
<form method="post" action="/beschneiden/nachtragen">
<label>{T("beschnitt.von")}</label><input type="datetime-local" step="1" name="start" value="{html.escape(von)}" required>
<label>{T("beschnitt.bis")}</label><input type="datetime-local" step="1" name="ende" value="{html.escape(bis)}" required>
<label>{T("beschnitt.notiz")}</label><input type="text" name="notiz" maxlength="200">
<p><button>{T("beschnitt.nachtragen_knopf")}</button></p></form></div>"""
    return seite(T("seite.beschneiden"), f"""<div class="karte">
<h3 style="margin-top:0">✂️ {T("beschnitt.titel")}{hilfe_knopf("beschneiden")}</h3>
{f'<p class="minus"><b>{html.escape(meldung)}</b></p>' if meldung else ""}
{T("beschnitt.anleitung", n=SERIE, stunden=PAUSE_MAX_MIN // 60)}
{start}</div>{nachtragen}
<div class="karte"><h3 style="margin-top:0">{T("beschnitt.liste")}</h3>{beschnitt_liste_html()}</div>""", aktiv="beschneiden")


def beschnitt_pause_karte(pause):
    """Hinweis oben auf jeder Seite, solange geschnitten wird."""
    seit = datetime.fromisoformat(pause["seit"])
    ende = seit + timedelta(minutes=PAUSE_MAX_MIN)
    return f"""<div class="karte" style="border:3px solid var(--gefahr)">
<h3 style="margin-top:0">{T("pause.beschnitt_titel", seit=f"{seit:%H:%M}")}{hilfe_knopf("beschneiden")}</h3>
<p>{T("pause.beschnitt_text", n=SERIE)}</p>
<form method="post" action="/beschneiden/fertig" style="margin:0">
<label>{T("beschnitt.notiz")}</label><input type="text" name="notiz" maxlength="200" placeholder="{html.escape(T("beschnitt.notiz_beispiel"))}">
<p><button>✂️ {T("pause.beschnitt_fertig")}</button></p></form>
<form method="post" action="/beschneiden/abbrechen" style="margin:0"
 onsubmit="return confirm({html.escape(json.dumps(T("pause.beschnitt_abbrechen_frage")))})">
<button class="gefahr">{T("pause.beschnitt_abbrechen")}</button>
<span class="klein">{T("pause.beschnitt_automatisch", ende=f"{ende:%H:%M}")}</span></form>
</div>"""
