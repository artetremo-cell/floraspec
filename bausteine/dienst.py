# Baustein von Planty healthcare: Dienst: Neustart, Beenden, Öffnen.
# Kein eigenständiges Modul: planty.py lädt alle Bausteine der Reihe nach in einen gemeinsamen
# Namensraum (wie früher die eine große Datei). Reihenfolge und Übersicht: bausteine/README.md

def neu_starten():
    """Startet Planty neu (nach Änderung der Netzwerk-Einstellung). Wartet laufende Fotos ab."""
    melde("Neustart, damit die Netzwerk-Einstellung gilt")
    for k in KAMERAS.values():
        k.foto_sperre.acquire(timeout=60)
    neu_ausfuehren()


def neu_ausfuehren():
    """Startet Planty im selben Prozess neu (Linux). Unter Windows ist os.execv ein neuer Prozess – der wartet
    dank --neustart, bis dieser hier den Port freigegeben hat."""
    befehl = ([sys.executable, str(Path(__file__).resolve())]
              + [a for a in sys.argv[1:] if a not in ("--oeffnen", "--neustart")] + ["--neustart"])
    if os.name == "nt":
        # Windows kennt kein echtes execv (es wird nur nachgeahmt, mit pythonw.exe unzuverlässig): neuen,
        # abgekoppelten Prozess starten und diesen hier beenden – der neue wartet, bis der Port frei ist
        subprocess.Popen(befehl, creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP,
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True)
        os._exit(0)
    os.execv(sys.executable, befehl)


def als_dienst():
    """Läuft Planty als systemd-Dienst (Autostart unter Linux/Pi)?"""
    return bool(os.environ.get("INVOCATION_ID")) and os.name != "nt"


def wieder_starten_text():
    if os.name == "nt":
        return T("dienst.start_windows")
    if als_dienst():
        return T("dienst.start_dienst", befehl="systemctl --user start planty-healthcare")
    return T("dienst.start_hand", befehl=f'python3 "{Path(__file__).resolve()}"')


def dienst_karte(meldung=""):
    """Planty beenden (Dienst stoppen) oder neu starten – mit Planty-Passwort."""
    e = html.escape
    meldung = f'<p class="minus"><b>{e(meldung)}</b></p>' if meldung else ""
    return f"""<div class="karte"><h3 style="margin-top:0">⏹ {T("dienst.titel")}</h3>{meldung}
<p>{T("dienst.text")}</p><p class="klein">{T("dienst.wieder_starten")} {e(wieder_starten_text())}</p>
<form method="post" action="/planty_dienst" autocomplete="off">
<label>{T("usb.login_passwort")}</label><input type="password" name="login_passwort" autocomplete="current-password" required>
<p><button name="aktion" value="neustart">🔁 {T("dienst.neustart")}</button>
<button class="gefahr" name="aktion" value="beenden" onclick="return confirm({e(json.dumps(T("dienst.beenden_frage")))})">⏹ {T("dienst.beenden")}</button></p>
</form></div>"""


def dienst_ausfuehren(aktion):
    """Im Hintergrund: Antwort ausliefern, laufende Fotos abwarten, dann beenden (Exit 0 – systemd startet bei
    Restart=on-failure nicht neu) bzw. neu starten."""
    time.sleep(1.5)
    for k in list(KAMERAS.values()):
        k.foto_sperre.acquire(timeout=60)
    if aktion == "neustart":
        neu_ausfuehren()
    PID_DATEI.unlink(missing_ok=True)
    os._exit(0)


PID_DATEI = DATEN / "planty.pid"


def beenden(cfg):
    """planty.py --beenden: hält ein laufendes Planty an (Windows: Startmenü „Planty beenden“, Deinstallation).
    True, wenn danach keins mehr läuft."""
    if not laeuft_schon(cfg):
        print("Planty läuft nicht.")
        return True
    try:
        pid = int(PID_DATEI.read_text(encoding="utf-8").strip())
    except (OSError, ValueError):
        print("Planty läuft, aber die Prozessnummer ist unbekannt (daten/planty.pid fehlt).")
        return False
    import signal
    try:
        os.kill(pid, signal.SIGTERM)
    except OSError as e:
        print(f"Konnte Planty (PID {pid}) nicht beenden: {e}")
        return False
    for _ in range(50):
        if not laeuft_schon(cfg):
            print("Planty beendet.")
            PID_DATEI.unlink(missing_ok=True)
            return True
        time.sleep(0.2)
    print("Planty antwortet noch – bitte gleich noch einmal versuchen.")
    return False


def laeuft_schon(cfg):
    adr = "127.0.0.1" if cfg["web_adresse"] == "0.0.0.0" else cfg["web_adresse"]
    try:
        socket.create_connection((adr, cfg["web_port"]), timeout=1).close()
        return True
    except OSError:
        return False


def oeffnen(cfg):
    """Für die Desktop-Verknüpfung: startet den Dienst, falls er noch nicht läuft,
    und öffnet die Weboberfläche im Browser."""
    import webbrowser
    if not laeuft_schon(cfg):
        extra = ({"creationflags": subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP}
                 if os.name == "nt" else {"start_new_session": True})
        subprocess.Popen([sys.executable, str(Path(__file__).resolve())],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         stdin=subprocess.DEVNULL, **extra)
        for _ in range(50):
            time.sleep(0.2)
            if laeuft_schon(cfg):
                break
    adr = "localhost" if cfg["web_adresse"] in ("0.0.0.0", "127.0.0.1") else cfg["web_adresse"]
    art = "https" if (TLS_ORDNER / "zertifikat.pem").exists() else "http"
    webbrowser.open(f"{art}://{adr}:{cfg['web_port']}/")
