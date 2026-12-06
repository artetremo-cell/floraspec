# Baustein von FloraSpec: Dienst: Neustart, Beenden, Öffnen.
# Kein eigenständiges Modul: floraspec.py lädt alle Bausteine der Reihe nach in einen gemeinsamen
# Namensraum (wie früher die eine große Datei). Reihenfolge und Übersicht: bausteine/README.md

def neu_starten():
    """Startet FloraSpec neu (nach Änderung der Netzwerk-Einstellung). Wartet laufende Fotos ab."""
    melde("Neustart, damit die Netzwerk-Einstellung gilt")
    for k in KAMERAS.values():
        k.foto_sperre.acquire(timeout=60)
    neu_ausfuehren()


def neu_ausfuehren():
    """Startet FloraSpec im selben Prozess neu (Linux). Unter Windows ist os.execv ein neuer Prozess – der wartet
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
    """Läuft FloraSpec als systemd-Dienst (Autostart unter Linux/Pi)?"""
    return bool(os.environ.get("INVOCATION_ID")) and os.name != "nt"


def wieder_starten_text():
    if os.name == "nt":
        return T("dienst.start_windows")
    if als_dienst():
        return T("dienst.start_dienst", befehl="systemctl --user start floraspec")
    return T("dienst.start_hand", befehl=f'python3 "{Path(__file__).resolve()}"')


def dienst_karte(meldung=""):
    """FloraSpec beenden (Dienst stoppen) oder neu starten – mit FloraSpec-Passwort."""
    e = html.escape
    meldung = f'<p class="minus"><b>{e(meldung)}</b></p>' if meldung else ""
    return f"""<div class="karte"><h3 style="margin-top:0">⏹ {T("dienst.titel")}</h3>{meldung}
<p>{T("dienst.text")}</p><p class="klein">{T("dienst.wieder_starten")} {e(wieder_starten_text())}</p>
<form method="post" action="/floraspec_dienst" autocomplete="off">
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


PID_DATEI = DATEN / "floraspec.pid"


def beenden(cfg):
    """floraspec.py --beenden: hält ein laufendes FloraSpec an (Windows: Startmenü „FloraSpec beenden“, Deinstallation).
    True, wenn danach keins mehr läuft."""
    if not laeuft_schon(cfg):
        print("FloraSpec läuft nicht.")
        return True
    pid = None
    # ALT_PLANTY: läuft noch eine Version von vor der Umbenennung, steht ihre Nummer in daten/planty.pid
    for datei in (PID_DATEI, PID_DATEI.with_name("planty.pid")):
        try:
            pid = int(datei.read_text(encoding="utf-8").strip())
            break
        except (OSError, ValueError):
            continue
    if pid is None:
        print("FloraSpec läuft, aber die Prozessnummer ist unbekannt (daten/floraspec.pid fehlt).")
        return False
    import signal
    try:
        os.kill(pid, signal.SIGTERM)
    except OSError as e:
        print(f"Konnte FloraSpec (PID {pid}) nicht beenden: {e}")
        return False
    for _ in range(50):
        if not laeuft_schon(cfg):
            print("FloraSpec beendet.")
            PID_DATEI.unlink(missing_ok=True)
            return True
        time.sleep(0.2)
    print("FloraSpec antwortet noch – bitte gleich noch einmal versuchen.")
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
