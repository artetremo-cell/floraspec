# Kern-Modul „kamera“ von FloraSpec: Uhr abwarten, Foto-Schleife je Kamera.
# Läuft im gemeinsamen Namensraum (modul.json → "bausteine"); Regeln: bausteine/README.md, Abschnitt „Kern-Module“.

_uhr = {"geprueft": False, "sperre": threading.Lock()}
UHR_WARTEN_MIN = 10


def uhr_synchron():
    """True/False laut systemd (timedatectl), None = unbekannt (kein systemd, Windows) oder keine Zeit-Synchronisierung
    eingeschaltet – dann wird nicht gewartet."""
    try:
        aus = subprocess.run(["timedatectl", "show", "-p", "NTP", "-p", "NTPSynchronized"],
                             capture_output=True, text=True, timeout=5).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    werte = dict(z.split("=", 1) for z in aus.splitlines() if "=" in z)
    if werte.get("NTP") != "yes":
        return None
    return werte.get("NTPSynchronized") == "yes"


def uhr_abwarten():
    """Ein Raspberry Pi hat (ohne Uhr-Batterie) keine laufende Uhr: Nach dem Einschalten steht sie auf dem letzten
    Herunterfahren, bis sie übers Netz gestellt ist. Ein Foto in dieser Zeit bekäme eine falsche Uhrzeit (falscher
    Tag, Lichtplan passt nicht → falsche Warnung „Licht aus“). Darum vor dem ersten Foto kurz warten –
    höchstens UHR_WARTEN_MIN Minuten, danach geht es trotzdem los. Gilt einmal für alle Kameras."""
    with _uhr["sperre"]:
        if _uhr["geprueft"]:
            return
        if uhr_synchron() is False:
            melde(f"Uhrzeit noch nicht aus dem Netz gestellt – erstes Foto erst danach (höchstens {UHR_WARTEN_MIN} Min.)")
            ende = time.monotonic() + UHR_WARTEN_MIN * 60
            while time.monotonic() < ende and uhr_synchron() is False:
                time.sleep(5)
            melde("Uhrzeit gestellt – Aufnahme startet" if uhr_synchron() is not False else
                  f"Uhrzeit nach {UHR_WARTEN_MIN} Min. immer noch nicht gestellt – Aufnahme startet trotzdem")
        _uhr["geprueft"] = True


def aufnahme_schleife(kam):
    """Läuft für immer: Ein unerwarteter Fehler (volle Festplatte, kaputte Datei …) darf die Fotos
    nicht still und dauerhaft beenden – die Weboberfläche liefe sonst weiter, als wäre alles gut."""
    _aktuell.set(kam)
    try:
        messversion_pruefen()
    except Exception as e:
        melde(f"Messversion prüfen fehlgeschlagen: {e!r}")
    uhr_abwarten()
    while True:
        try:
            _aufnahme(kam)
        except KameraEntfernt:
            return
        except Exception as e:
            melde(f"Fehler in der Aufnahme: {e!r} – neuer Versuch in 1 Minute")
            import traceback
            traceback.print_exc()
            time.sleep(60)


def _aufnahme(kam):
    kontrolle = nur_planen = nach_pause = False
    while True:
        if not lade_config().get("kamera_url"):
            # Keine Kamera zugeordnet (wurde einem anderen Grow gegeben): warten, bis wieder eine da ist
            nach_pause = True
            P().nur_planen = False
            P().jetzt_foto.wait(30)
            P().jetzt_foto.clear()
            continue
        if lade_config().get("modus") == "frei":
            if modul_an("freecam"):
                frei_warten_und_fotografieren()
            else:
                P().jetzt_foto.wait(30)
                P().jetzt_foto.clear()
            nach_pause = True           # zurück im Pflanzenmodus: kein Foto außer der Reihe
            continue
        if not lade_config()["grow_laeuft"]:
            # Kein Grow (noch nicht eingerichtet oder abgeschlossen): keine Fotos
            nach_pause = True
            P().nur_planen = False
            P().jetzt_foto.wait(30)
            P().jetzt_foto.clear()
            continue
        pause = pause_info()
        if pause:
            nach_pause = True
            P().nur_planen = False
            # Kamera wird gerade umgehängt: nicht fotografieren. Wer das Abschließen
            # vergisst, bekommt es nach PAUSE_MAX_MIN automatisch erledigt.
            # Beim Kamera-Tausch läuft die Frist erst, wenn die neue Kamera eingebunden ist
            beginn = pause.get("eingebunden") or pause["seit"]
            alter = (datetime.now() - datetime.fromisoformat(beginn)).total_seconds()
            if alter >= PAUSE_MAX_MIN * 60 and not (pause.get("tausch") and not pause.get("eingebunden")):
                try:
                    if not any(haken("pause_abgelaufen", pause)):     # z. B. Beschneiden (Modul beschnitt)
                        if pause.get("beschnitt"):
                            P().pause.unlink(missing_ok=True)       # Modul aus: Pause einfach beenden
                        else:
                            umhaengen_fertig(automatisch=True)
                except Exception as e:
                    melde(f"Fehler beim automatischen Abschließen: {e}")
                # Die Fotos nach dem Umhängen sind gemacht; das nächste planmäßige Foto
                # soll aber stattfinden (sonst fiele es wegen nach_pause aus)
                nach_pause = False
            else:
                P().jetzt_foto.wait(30)
                P().jetzt_foto.clear()
                continue
        else:
            cfg = lade_config()
            # Nach einer Pause hat „Fertig“ die Fotos schon gemacht (bzw. „Abbrechen“ braucht
            # keins) – also kein Extra-Foto außer der Reihe, nur den Plan neu berechnen.
            if kamera_immer(cfg):
                # Die Kamera fotografiert selbst (zur gleichen Rasterzeit) – kurz danach abholen lassen
                threading.Timer(90, P().puffer_wecken.set).start()
            elif kontrolle or not (nur_planen or nach_pause or im_dunkeln(cfg, datetime.now())):
                try:
                    eine_runde()
                    if kontrolle:
                        licht_kontrolle(cfg)
                except Exception as e:
                    melde(f"Fehler beim Foto: {e}")
            nach_pause = False
        cfg = lade_config()
        # auf festes Raster legen (z. B. :00 und :30), damit die Zeiten jeden Tag gleich sind.
        # Antwortet die Kamera nicht, alle 5 Minuten neu versuchen, damit die Lücke klein bleibt.
        # Mit Schaltzeiten: im Dunkeln kein Foto, dafür ein Kontrollfoto kurz nach dem Einschalten.
        iv = max(1, int(cfg["intervall_minuten"])) * 60
        if erreichbarkeit().get("fehler_seit"):
            iv = min(iv, 300)
        # Raster ab Mitternacht Ortszeit (nicht UTC), z. B. alle 2 Std. → 00:00, 02:00 … auch nach der Zeitumstellung
        jetzt = datetime.now()
        mitternacht = jetzt.replace(hour=0, minute=0, second=0, microsecond=0)
        s = (jetzt - mitternacht).total_seconds()
        ziel = (mitternacht + timedelta(seconds=s + iv - s % iv)).timestamp()
        for _ in range(2000):
            if not im_dunkeln(cfg, datetime.fromtimestamp(ziel)):
                break
            ziel += iv
        k = naechste_kontrolle(cfg, datetime.now())
        kontrolle = bool(k) and k.timestamp() <= ziel
        if kontrolle:
            ziel = k.timestamp()
        P().jetzt_foto.wait(max(0, ziel - time.time()))
        nur_planen = P().nur_planen
        P().nur_planen = False
        if P().jetzt_foto.is_set():      # vorzeitig geweckt (z. B. Einstellungen) → normales Foto
            kontrolle = False
        P().jetzt_foto.clear()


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
