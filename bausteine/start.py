# Baustein von FloraSpec: Start: alte Daten umziehen, main().
# Kein eigenständiges Modul: floraspec.py lädt alle Bausteine der Reihe nach in einen gemeinsamen
# Namensraum (wie früher die eine große Datei). Reihenfolge und Übersicht: bausteine/README.md

def alte_daten_umziehen():
    """Bis Dezember 2026 gab es nur eine Pflanze: Daten lagen direkt in daten/, die
    Einstellungen flach in config.json. Das wird einmalig zu „Pflanze 1“ – nur verschoben."""
    roh = lade_gesamt() if CONFIG.exists() else None
    if roh is None:
        speichere_gesamt({"kameras": []})       # Neuinstallation: Einrichtung im Browser
        return
    if "pflanzen" in roh or "kameras" in roh:
        return
    eintrag = {"id": "pflanze-1", "name": "Pflanze 1"}
    neu = {"pflanzen": [eintrag]}
    for k, v in roh.items():
        (neu if k in STANDARD_GLOBAL else eintrag)[k] = v
    ziel = DATEN / "pflanzen" / "pflanze-1"
    ziel.mkdir(parents=True, exist_ok=True)
    verschoben = []
    for name in ("messungen.csv", "fotos", "status.json", "ausgeschlossen.json", "kamera.json",
                 "kamera_laufzeit.json", "erreichbar.json", "pause.json", "grows", "floraspec.log"):
        quelle = DATEN / name
        if quelle.exists() and not (ziel / name).exists():
            verschieben(str(quelle), str(ziel / name))
            verschoben.append(name)
    speichere_gesamt(neu)
    if verschoben:
        melde(f"Daten auf mehrere Pflanzen umgestellt: {', '.join(verschoben)} → daten/pflanzen/pflanze-1/")


def auf_kameras_umstellen():
    """Bis 4. Dezember 2026 war jede Kamera eine „Pflanze“ (daten/pflanzen/pflanze-N). Seitdem kann
    eine Kamera 1–4 Pflanzen erfassen: Aus jeder alten „Pflanze“ wird einmalig eine Kamera mit
    einer Pflanze. Es wird nur umbenannt und verschoben, nichts gelöscht."""
    roh = lade_gesamt()
    if "kameras" in roh:
        return
    kameras = []
    for e in roh.pop("pflanzen", []):
        alt_id = e.pop("id")
        nr = alt_id.rsplit("-", 1)[-1]
        kid = f"kamera-{nr}"
        quelle, ziel = DATEN / "pflanzen" / alt_id, KAMERA_ORDNER / kid
        if quelle.is_dir() and not ziel.exists():
            ziel.parent.mkdir(parents=True, exist_ok=True)
            verschieben(str(quelle), str(ziel))
        pflanze = e.get("name") or f"Pflanze {nr}"
        e["name"] = f"Kamera {nr}"
        e["pflanzen"] = [{"name": pflanze}]
        e.setdefault("belichtung_regeln", 0)       # bestehende Kamera: Belichtung bleibt wie bisher
        einrichten = False
        pause = ziel / "pause.json"
        if pause.exists() and json.loads(pause.read_text(encoding="utf-8")).get("einrichten"):
            pause.unlink()
            einrichten = True
        mess = ziel / "messungen.csv"
        e["grow_laeuft"] = mess.exists() and not einrichten
        e["einrichtung"] = "ausrichten" if einrichten else ""
        if mess.exists():
            with mess.open(newline="", encoding="utf-8") as f:
                erste = next(csv.DictReader(f), None)
            e["grow_start"] = erste["zeit"] if erste else ""
        kameras.append({"id": kid, **e})
    roh["kameras"] = kameras
    speichere_gesamt(roh)
    try:
        (DATEN / "pflanzen").rmdir()
    except OSError:
        pass
    if kameras:
        melde(f"Umgestellt auf Kameras mit mehreren Pflanzen: {', '.join(k['id'] for k in kameras)} "
              f"(Daten jetzt in daten/kameras/)")


def belichtung_regeln_umstellen():
    """Einmalig beim Update: Kameras, die es schon gab, behalten ihre Belichtung (Schalter aus) – neue Kameras
    regeln ab Werk nach (STANDARD)."""
    with config_sperre:
        roh = lade_gesamt()
        if roh.get("belichtung_regeln_eingefuehrt") or not CONFIG.exists():
            return
        for e in roh.get("kameras", []):
            e.setdefault("belichtung_regeln", 0)
        roh["belichtung_regeln_eingefuehrt"] = 1
        speichere_gesamt(roh)


def main():
    for strom in (sys.stdout, sys.stderr):      # Windows-Konsole: Sonderzeichen nicht zum Absturz werden lassen
        try:
            strom.reconfigure(errors="replace")
        except (AttributeError, ValueError):
            pass
    DATEN.mkdir(exist_ok=True)
    if os.name != "nt":
        try:                     # Fotos, Protokolle, Sitzungen: andere Benutzer des Rechners (z. B. Pi) haben dort nichts zu suchen
            os.chmod(DATEN, 0o700)
        except OSError:
            pass
    if "--sprachen-pruefen" in sys.argv:
        sys.exit(0 if sprachen_pruefen() else 1)
    sprachen_laden()
    try:
        if CONFIG.exists() and not isinstance(json.loads(text_lesen(CONFIG)), dict):
            raise ValueError("kein JSON-Objekt")
    except (ValueError, OSError) as e:
        print(T("start.config_kaputt", datei=CONFIG, fehler=str(e)[:200], ordner=SICHERUNG_ORDNER), flush=True)
        sys.exit(2)
    cfg = web_config()
    SPRACHE["code"] = cfg["sprache"] if cfg["sprache"] in _pakete else ("de" if "de" in _pakete else "en")
    if "--oeffnen" in sys.argv:
        oeffnen(cfg)
        return
    if "--werksreset" not in sys.argv and "--beenden" not in sys.argv:
        workspaces_sicherung()              # vor dem ersten Speichern mit dieser Version (nur einmal)
    if "--zugang-zuruecksetzen" in sys.argv:
        belichtung_regeln_umstellen()       # vor dem ersten Speichern: speichere_gesamt setzt die Marke
        zugang_cli()
        return
    if "--zertifikat-eintragen" in sys.argv:
        belichtung_regeln_umstellen()
        zertifikat_cli()
        return
    if "--werksreset" in sys.argv:
        werksreset_cli()
        return
    if "--beenden" in sys.argv:
        sys.exit(0 if beenden(cfg) else 1)
    if "--neustart" in sys.argv:            # Neustart: der alte Prozess gibt den Port gleich frei
        for _ in range(100):
            if not laeuft_schon(cfg):
                break
            time.sleep(0.2)
    if laeuft_schon(cfg):
        print(f"FloraSpec läuft schon auf Port {cfg['web_port']}.")
        return
    protokoll_namen_entfernen()
    log_laden(global_log, GLOBAL_LOGDATEI)
    alte_daten_umziehen()
    auf_kameras_umstellen()
    belichtung_regeln_umstellen()           # nach den Umzügen, vor allem anderen, das speichert
    geheimnisse_aufraeumen()
    update_aufraeumen()
    workspaces_umziehen()                   # config.json → Workspaces (einmalig, mit Sicherung)
    if "--einmal" in sys.argv:
        for e in lade_gesamt()["kameras"]:
            _aktuell.set(Kamera(e["id"]))
            if lade_config()["grow_laeuft"] and modul_an("kamera"):
                eine_runde()
        return
    module_laden()                          # Module (bausteine/module.py): Fehler schalten nur das Modul ab
    kams = [kamera_starten(e["id"], starten=False) for e in lade_gesamt()["kameras"]]
    messwerte_uebernehmen()                 # Klima/Boden → Messwert-Speicher, bevor neue Werte kommen
    for kam in kams:
        kam.starten()
    aufgaben_starten()                      # Hintergrundaufgaben aller Bausteine und Module (einhaengen.py)
    module_ausfall_melden()
    srv = FloraSpecServer((cfg["web_adresse"], cfg["web_port"]), Handler)
    PID_DATEI.write_text(str(os.getpid()), encoding="utf-8")
    PID_DATEI.with_name("planty.pid").unlink(missing_ok=True)   # ALT_PLANTY: Nummer der alten Version ist überholt
    tls_starten(srv)
    melde(f"Weboberfläche: {'https' if TLS['an'] else 'http'}://{cfg['web_adresse']}:{cfg['web_port']} – "
          f"{len(KAMERAS)} Kamera(s): {', '.join(KAMERAS) or 'noch keine – Einrichtung im Browser'}")
    srv.serve_forever()
