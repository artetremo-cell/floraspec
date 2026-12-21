# Kern-Modul „kamera“ von FloraSpec: Kamera umhängen/tauschen, Markierungen korrigieren, alle Fotos neu messen.
# Läuft im gemeinsamen Namensraum (modul.json → "bausteine"); Regeln: bausteine/README.md, Abschnitt „Kern-Module“.

def serie(grund):
    """Mehrere Fotos kurz hintereinander, damit der Vergleich vorher/nachher robust ist.
    Gibt zurück, wie viele geklappt haben."""
    try:
        return eine_runde(SERIE)
    except Exception as e:
        melde(f"Fehler bei den Fotos ({grund}): {e}")
        return 0


def umhaengen_starten(tausch=False):
    """Schritt 1: Fotos von der alten Position machen, dann Aufnahme pausieren.
    tausch=True: Die Kamera wird gegen eine neue getauscht (kaputt?) – ist sie schon weg, keine Fotos versuchen."""
    if pause_info() or not lade_config()["grow_laeuft"]:
        return
    ok = 0 if tausch and erreichbarkeit().get("fehler_seit") else serie("vorher")
    pause = {"seit": datetime.now().replace(microsecond=0).isoformat()}
    if tausch:
        pause["tausch"] = True
    json_schreiben(P().pause, pause)
    P().puffer_wecken.set()             # Kamera soll in der Pause nicht selbst fotografieren
    if tausch:
        melde(f"Kamera tauschen gestartet ({ok} Fotos von der alten Kamera) – automatische Aufnahme pausiert, "
              f"bis die neue Kamera eingebunden und ausgerichtet ist")
    elif ok:
        melde(f"Kamera umhängen gestartet: {ok} Fotos von der alten Position gemacht, "
              f"automatische Aufnahme pausiert")
    else:
        melde("Kamera umhängen gestartet, aber kein neues Foto hat geklappt (Grund: Zeile davor) – zum Einmessen "
              "werden die letzten Fotos vor dem Start verwendet. Automatische Aufnahme pausiert")


def umhaengen_abbrechen():
    if beschnitt_pause():
        return beschnitt_abbrechen()
    if pause_info():
        P().pause.unlink(missing_ok=True)
        melde("Kamera umhängen abgebrochen – Aufnahme läuft weiter")


def umhaengen_fertig(notiz="", roi_zuruecksetzen=False, punkte="alt", automatisch=False):
    """Schritt 2: neue Position (mit den neu gesetzten Markierungen) vermerken, Fotos machen,
    Aufnahme fortsetzen. punkte="alt": Markierungen der alten Position übernehmen."""
    pause = pause_info()
    with P().sperre:
        if punkte == "alt":
            punkte = punkte_fuer()
        pos = lade_positionen()
        # Die neue Position beginnt nach dem letzten Foto der alten (gleiche Sekunde → +1 s),
        # sonst zählt das letzte „vorher“-Foto schon zur neuen Position
        seit = datetime.now().replace(microsecond=0)
        alle = lese_messungen()
        if alle:
            seit = max(seit, datetime.fromisoformat(alle[-1]["zeit"]) + timedelta(seconds=1))
        pos.append({"seit": seit.isoformat(), "notiz": notiz[:200], "punkte": punkte})
        speichere_positionen(pos)
    nr = len(pos) + 1
    extra = ""
    if roi_zuruecksetzen:
        cfg = lade_config()
        if cfg["roi"] != [0.0, 0.0, 1.0, 1.0]:
            cfg["roi"] = [0.0, 0.0, 1.0, 1.0]
            speichere_config(cfg)
            extra = ", Messbereich auf ganzes Bild zurückgesetzt"
    dauer = ""
    if pause:
        minuten = (datetime.now() - datetime.fromisoformat(pause["seit"])).total_seconds() / 60
        dauer = f" nach {minuten:.0f} Min. Pause"
    wie = f"automatisch abgeschlossen (nach {PAUSE_MAX_MIN} Min.)" if automatisch else "umgehängt"
    melde(f"Kamera {wie} → Position {nr}" + (f" ({notiz})" if notiz else "") + extra + dauer)
    if automatisch and len(lade_config()["pflanzen"]) > 1:
        melde("Hinweis: Die Markierungen der Pflanzen wurden von der alten Position übernommen – "
              "bitte unter Einstellungen → „Pflanzen neu markieren“ prüfen")
    P().pause.unlink(missing_ok=True)
    if not serie("nachher"):
        melde("Kamera nach dem Umhängen nicht erreichbar – eingemessen wird mit den nächsten "
              "hellen Fotos, sobald sie wieder antwortet")


def punkte_korrigieren(punkte):
    """Markierungen der aktuellen Kamera-Position ersetzen (z. B. falsch geklickt)."""
    with P().sperre:
        kj = lade_kamera_json()
        pos = kj.get("positionen", [])
        if pos:
            pos[-1]["punkte"] = punkte
            speichere_positionen(pos)
        else:
            speichere_positionen(pos, start_punkte=punkte)
    melde("Markierungen der Pflanzen geändert – für ältere Fotos dieser Position "
          "„Alle Fotos neu messen“ in den Einstellungen")


def aufraeumen(cfg):
    """Löscht Fotos, die älter sind als eingestellt (0 = nie). Die Messwerte bleiben immer erhalten."""
    heute = date.today()
    arbeit = tages = 0
    tage = int(cfg["arbeitsfotos_tage"] or 0)
    if tage:
        grenze = (heute - timedelta(days=tage)).isoformat()
        for ordner in P().fotos.iterdir():
            if ordner.is_dir() and re.fullmatch(r"\d{4}-\d{2}-\d{2}", ordner.name) and ordner.name < grenze:
                arbeit += sum(1 for _ in ordner.glob("*.jpg"))
                shutil.rmtree(ordner)
    tage = int(cfg["tagesfotos_tage"] or 0)
    archiv = Path(os.path.expanduser(cfg["archiv_ordner"]))
    if tage and archiv.is_dir():
        grenze = (heute - timedelta(days=tage)).isoformat()
        for f in archiv.glob(TAGESFOTO_MUSTER):
            if f.name[:10] < grenze and TAGESFOTO_NAME.fullmatch(f.name):
                f.unlink()
                tages += 1
    if arbeit or tages:
        melde(f"Aufgeräumt: {arbeit} Arbeitsfotos und {tages} Tagesfotos gelöscht "
              f"(älter als {cfg['arbeitsfotos_tage']} bzw. {cfg['tagesfotos_tage']} Tage)")


def neu_berechnen():
    """Misst alle gespeicherten Arbeitsfotos mit den aktuellen Einstellungen neu.
    Rechnet ohne Sperre (dauert bei vielen Fotos lange, neue Fotos sollen nicht warten)
    und schreibt nur kurz am Ende – Messungen, die währenddessen dazukommen, bleiben erhalten."""
    if not modul_an("blatt") or not P().rechnet.acquire(blocking=False):
        return False
    try:
        cfg = lade_config()
        kj = lade_kamera_json()
        start = time.time()
        neu = {}
        alle = lese_messungen()
        grow = (cfg["grow_laeuft"], cfg["grow_start"])   # wird der Grow inzwischen abgeschlossen: Ergebnis verwerfen
        melde(f"Neu messen gestartet: {len(alle)} Fotos")
        P().rechnet_stand = (0, len(alle))
        defekt = 0
        for i, z in enumerate(alle, 1):
            P().rechnet_stand = (i, len(alle))
            if i % 50 == 0:
                c = lade_config()
                if (c["grow_laeuft"], c["grow_start"]) != grow:
                    break
            pfad = P().fotos / z["datei"]
            if pfad.exists():
                try:
                    bild = Image.open(pfad).convert("RGB")
                except OSError as e:               # ein kaputtes Foto: alter Wert bleibt, der Rest wird neu gemessen
                    defekt += 1
                    if defekt <= 3:
                        melde(f"Neu messen: Foto {z['datei']} nicht lesbar ({e}) – alter Wert bleibt")
                    continue
                marke = marke_im_bild(cfg, bild)     # Marke neu suchen; der Versatz (Wackeln) bleibt wie gemessen
                erg = messen(bild, cfg, punkte_verschieben(punkte_fuer(z["zeit"], kj), versatz_lesen(z.get("versatz"))))
                gemessen = erg["helligkeit"] >= cfg["min_helligkeit"]
                werte = {"flaeche_prozent": f"{erg['flaeche']:.4f}", "helligkeit": f"{erg['helligkeit']:.1f}",
                         "gemessen": str(int(gemessen)),
                         "gelb_prozent": f"{gelb_anteil(bild, erg['maske'])[0]:.2f}" if gemessen else "",
                         "verbunden": erg["verbunden"] if gemessen else "",
                         "marke": f"{marke['groesse']:.3f}" if marke and not marke["schief"] else ""}
                for k in range(1, MAX_PFLANZEN + 1):
                    v = erg["einzeln"][k - 1] if k <= len(erg["einzeln"]) else None
                    werte[f"pflanze{k}_prozent"] = "" if v is None or not gemessen else f"{v:.4f}"
                neu[z["zeit"]] = werte
            if i % 500 == 0:
                melde(f"Neu messen: {i} von {len(alle)} Fotos")
        with P().sperre:
            c = lade_config()
            if (c["grow_laeuft"], c["grow_start"]) != grow:
                melde("Neu messen abgebrochen – der Grow wurde inzwischen abgeschlossen oder gewechselt")
                return False
            zeilen = lese_messungen()
            for z in zeilen:
                z.update(neu.get(z["zeit"], {}))
            schreibe_messungen(zeilen)
        melde(f"Neu berechnet: {len(neu)} Messungen ({time.time() - start:.0f} s)")
        json_schreiben(P().ordner / "messversion.json", {"version": MESS_VERSION})
        return True
    finally:
        P().rechnet_stand = None
        P().rechnet.release()


def neu_messen_starten():
    """Startet „Alle Fotos neu messen“ im Hintergrund (für die Kamera der aktuellen Anfrage bzw. des Fadens)."""
    if P().rechnet.locked() or not modul_an("blatt"):
        return False
    kontext = contextvars.copy_context()
    threading.Thread(target=kontext.run, args=(neu_berechnen,), daemon=True, name=P().id + "-neu").start()
    return True


def messversion_pruefen():
    """Nach einem Update, das die Messung verändert (MESS_VERSION), alle Fotos des laufenden Grows neu messen,
    damit alte und neue Werte zusammenpassen. Ohne laufenden Grow oder ohne Fotos nur den Stand merken."""
    datei = P().ordner / "messversion.json"
    if not modul_an("blatt") or json_lesen(datei, {}).get("version") == MESS_VERSION:
        return
    if lade_config().get("grow_laeuft") and P().mess_csv.exists() and any(P().fotos.iterdir()):
        melde(f"Neue Messversion {MESS_VERSION}: alle Fotos des laufenden Grows werden neu gemessen")
        neu_messen_starten()
    else:
        json_schreiben(datei, {"version": MESS_VERSION})


def seite_umhaengen():
    c = lade_config()
    infos = korrigiere(lese_messungen())
    liste = "".join(
        f'<tr><td>📷 {i["nr"]}</td><td>{i["seit"].replace("T", " ") if i["seit"] else T("umhaengen.messbeginn")}</td>'
        f'<td>×{i["faktor"]:.3f}</td><td>{html.escape(i["notiz"])}</td></tr>' for i in infos)
    tabelle = f"""<h4>{T("umhaengen.positionen")}</h4>
<table><tr><th>{T("umhaengen.position")}</th><th>{T("umhaengen.seit")}</th><th>{T("umhaengen.massstab")}</th><th>{T("umhaengen.notiz")}</th></tr>{liste}</table>
<p class="klein">{T("umhaengen.massstab_hilfe")}</p>"""
    if pause_info() or not c["grow_laeuft"]:   # Schritt 2 steht im Hinweis oben auf der Seite
        return seite(T("seite.umhaengen"), f'<div class="karte">{tabelle}</div>')
    return seite(T("seite.umhaengen"), f"""<div class="karte">
<h3 style="margin-top:0">{T("umhaengen.titel")}{hilfe_knopf("umhaengen")}</h3>
{T("umhaengen.anleitung", n=SERIE, stunden=PAUSE_MAX_MIN // 60)}
<form method="post" action="/umhaengen/start" style="margin:0">
<p><button>{T("umhaengen.starten")}</button> <a href="/">{T("knopf.abbrechen")}</a></p></form>
{tabelle}
</div>""")
