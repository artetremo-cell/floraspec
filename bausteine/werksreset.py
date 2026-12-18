# Baustein von FloraSpec: Werksreset.
# Kein eigenständiges Modul: floraspec.py lädt alle Bausteine der Reihe nach in einen gemeinsamen
# Namensraum (wie früher die eine große Datei). Reihenfolge und Übersicht: bausteine/README.md

def am_geraet(ip):
    """Kommt die Anfrage vom Rechner, auf dem FloraSpec läuft? (localhost oder eine eigene Adresse dieses Rechners)"""
    try:
        a = ipaddress.ip_address(ip)
    except ValueError:
        return False
    if getattr(a, "ipv4_mapped", None):
        a = a.ipv4_mapped
    if a.is_loopback:
        return True
    try:                                    # nur eigene Adressen lassen sich binden
        with socket.socket(socket.AF_INET6 if a.version == 6 else socket.AF_INET, socket.SOCK_DGRAM) as so:
            so.bind((str(a), 0))
        return True
    except OSError:
        return False


def tagesfoto_ordner_alle():
    ordner = []
    for e in lade_gesamt().get("kameras", []):
        o = Path(os.path.expanduser(e.get("archiv_ordner") or str(standard_archiv(e.get("name", e["id"])))))
        if o not in ordner:
            ordner.append(o)
    return ordner


def werksreset_ausfuehren(tagesfotos):
    """Löscht alle Daten von FloraSpec: Einstellungen, Zugang, Sitzungen, Schlüssel, Messungen, Fotos, Grows,
    Protokolle, Zertifikate – auf Wunsch auch die Tagesfotos (nur FloraSpec-eigene Dateien). Gibt eine Zusammenfassung."""
    geloescht_tage = 0
    ordner = tagesfoto_ordner_alle() if tagesfotos else []
    alt = web_config()
    # bleibt: Erreichbarkeit im Netz und Sprache – sonst wäre z. B. ein Raspberry Pi ohne Bildschirm danach
    # nicht mehr erreichbar. Keine persönlichen Daten.
    bleibt = {k: alt[k] for k in ("web_adresse", "web_port", "sprache") if k in alt}
    with config_sperre:
        for datei in (GEHEIM_SCHLUESSEL, CONFIG):        # Schlüssel und Konfiguration erst überschreiben
            try:
                n = datei.stat().st_size
                with open(datei, "r+b") as f:
                    f.write(secrets.token_bytes(max(n, 64)))
                    f.flush()
                    os.fsync(f.fileno())
            except OSError:
                pass
        if DATEN.exists():
            shutil.rmtree(DATEN, ignore_errors=True)
        _db_bereit.clear()                              # Messwert-Speicher beim nächsten Zugriff neu anlegen
        CONFIG.unlink(missing_ok=True)
        json_schreiben(CONFIG, dict(bleibt, kameras=[]), geheim=True)
        for o in ordner:
            if o.is_dir():
                for f in ([f for f in o.glob(TAGESFOTO_MUSTER) if TAGESFOTO_NAME.fullmatch(f.name)]   # nur eigene Namen
                          + list(o.glob(".????-??-??.tmp"))):
                    f.unlink(missing_ok=True)
                    geloescht_tage += 1
                for leer in (o, o.parent):
                    try:
                        leer.rmdir()                    # nur, wenn nichts anderes drin ist
                    except OSError:
                        break
    return geloescht_tage


def werksreset_karte(ip, meldung=""):
    e = html.escape
    meldung = f'<p class="minus"><b>{e(meldung)}</b></p>' if meldung else ""
    kopf = (f'<div class="karte" id="werksreset" style="border:2px solid var(--gefahr)">'
            f'<h3 style="margin-top:0">🧨 {T("reset.titel")}{hilfe_knopf("werksreset")}</h3>{meldung}<p>{T("reset.text")}</p>')
    if not am_geraet(ip):
        return kopf + f'<p class="klein">🔒 {T("reset.nur_am_geraet", port=web_config()["web_port"])}</p></div>'
    ordner = "".join(f"<li><code>{e(str(o))}</code></li>" for o in tagesfoto_ordner_alle())
    return kopf + f"""<form method="post" action="/werksreset" autocomplete="off"
 onsubmit="return confirm({e(json.dumps(T("reset.frage")))})">
<label><input type="checkbox" name="tagesfotos"> {T("reset.tagesfotos")}</label><ul class="klein">{ordner}</ul>
<label>{T("zugang.benutzer")}</label><input type="text" name="benutzer" autocomplete="off" required>
<label>{T("zugang.passwort")}</label><input type="password" name="passwort" autocomplete="current-password" required>
<label style="margin-top:10px"><input type="checkbox" name="verstanden" required> <b>{T("reset.verstanden")}</b></label>
<p><button class="gefahr">🧨 {T("reset.knopf")}</button></p></form></div>"""


def werksreset_cli():
    """floraspec.py --werksreset: am Rechner selbst (z. B. Raspberry Pi ohne Bildschirm, per SSH)."""
    if laeuft_schon(web_config()):
        sys.exit("FloraSpec läuft gerade. Erst beenden (Linux: systemctl --user stop floraspec, "
                 "Windows: Startmenü → FloraSpec beenden), dann noch einmal.")
    print("WERKSRESET: Alle Daten von FloraSpec werden gelöscht – Einstellungen, Zugang, Messungen, Fotos, Grows,")
    print("Protokolle, Schlüssel. Kameras müssen danach neu per USB eingebunden werden. Das lässt sich nicht rückgängig machen.")
    ordner = tagesfoto_ordner_alle()
    if ordner:
        print("Tagesfotos liegen in: " + ", ".join(str(o) for o in ordner))
    mit = input("Tagesfotos auch löschen? (j/N): ").strip().lower() in ("j", "ja", "y", "yes")
    if input("Zum Bestätigen ALLES LÖSCHEN eintippen: ").strip() != "ALLES LÖSCHEN":
        sys.exit("Abgebrochen – nichts gelöscht.")
    n = werksreset_ausfuehren(mit)
    print(f"Erledigt{f' ({n} Tagesfotos gelöscht)' if mit else ''}. Beim nächsten Start: Erstanmeldung mit admin / admin.")
