# Baustein von Planty healthcare: Kamera-Verbund (ab planty-8).
# Kein eigenständiges Modul: planty.py lädt alle Bausteine der Reihe nach in einen gemeinsamen
# Namensraum (wie früher die eine große Datei). Reihenfolge und Übersicht: bausteine/README.md

# Eine Kamera mit SD-Karte wird „Server-Kamera“: Meldet sich Planty nicht (PC aus, Planty beendet …), schicken die
# anderen Kameras ihre Notfall-Fotos über WLAN dorthin (HTTPS, Zertifikat per Fingerabdruck geprüft, eigener
# Verbund-Schlüssel) und holen sich dort die Uhrzeit. Ist die Server-Kamera nicht erreichbar, speichert jede Kamera
# selbst (wie ohne Verbund). Läuft Planty wieder, holt es alles bei der Server-Kamera ab und ordnet jedes Foto der
# Kamera zu, die es gemacht hat. Tiefschlaf gibt es nicht: die Kameras hängen am Netzteil und müssen erreichbar sein.
VERBUND_FIRMWARE = 8
VERBUND_NAME = re.compile(r"V\d{8}-[A-Za-z0-9-]{1,32}\.jpg")


def verbund_einstellung():
    v = lade_gesamt().get("verbund") or {}
    return {"server": str(v.get("server") or ""), "schluessel": str(v.get("schluessel") or "")}


def verbund_rolle(kid=None):
    """0 = kein Verbund, 1 = Server-Kamera, 2 = schickt Notfall-Fotos an die Server-Kamera."""
    kid = kid or P().id
    server = verbund_einstellung()["server"]
    if not server or server not in KAMERAS:
        return 0
    return 1 if kid == server else 2


def verbund_server_bereit(kam):
    """(bereit, Grund) – kann diese Kamera Server sein? Braucht Firmware ≥ planty-8 und eine SD-Karte.
    (Damit die anderen ihr Fotos schicken, braucht sie außerdem HTTPS – siehe verbund_client_ziel.)"""
    if firmware_nr(mit_kamera(kam, kamera_info).get("firmware")) < VERBUND_FIRMWARE:
        return False, T("verbund.grund_firmware")
    if mit_kamera(kam, puffer_zustand).get("speicher") != "sd":
        return False, T("verbund.grund_sd")
    return True, ""


def verbund_plan_werte():
    """Zusätze für /puffer/plan. Nur an Firmware ≥ planty-8 – ältere verwerfen eine so lange Adresse ganz."""
    if firmware_nr(kamera_info().get("firmware")) < VERBUND_FIRMWARE:
        return {}
    v = verbund_einstellung()
    rolle = verbund_rolle()
    if rolle == 1:
        return {"vrol": 1, "vkey": v["schluessel"]}
    if rolle == 2:
        server = KAMERAS[v["server"]]
        sc = mit_kamera(server, lade_config)
        if (verbund_server_bereit(server)[0] and str(sc.get("kamera_url") or "").startswith("https://")
                and sc.get("kamera_zertifikat")):
            return {"vrol": 2, "vhost": urllib.parse.urlsplit(sc["kamera_url"]).hostname or "",
                    "vfp": sc["kamera_zertifikat"], "vkey": v["schluessel"]}
    return {"vrol": 0}


def verbund_plan_werte_fuer(kam):
    return mit_kamera(kam, verbund_plan_werte)


def verbund_kamera(name):
    """Die Kamera, deren Netzwerkname (bzw. Name in /status) name ist."""
    name = name.lower()
    for k in KAMERAS.values():
        host = (urllib.parse.urlsplit(str(mit_kamera(k, lade_config).get("kamera_url") or "")).hostname or "").lower()
        if host.split(".")[0] == name or str(mit_kamera(k, kamera_info).get("name") or "").lower() == name:
            return k
    return None


def verbund_foto_verarbeiten(daten, t, q, name):
    """Im Zusammenhang der Kamera, die das Foto gemacht hat: auswerten (Grow) bzw. ablegen (Freecam/Tracker)."""
    try:
        Image.open(io.BytesIO(daten)).verify()
    except Exception:
        melde(f"Foto {name} vom Verbund-Server ist beschädigt – übersprungen")
        return False
    if not t:
        t = int(time.time())
        melde(f"Foto {name} vom Verbund-Server ohne Aufnahmezeit – Abholzeit genommen")
    zeit = datetime.fromtimestamp(t)
    with P().foto_sperre:
        cfg = lade_config()
        if cfg.get("modus") == "frei":
            if any(abs(v - t) < PUFFER_DOPPELT_S for v in frei_zeiten(cfg)):
                return False
            frei_ablegen(cfg, zeit, daten)
        else:
            start = cfg.get("grow_start") or ""
            grund = ("es gibt schon ein Foto von da" if any(abs(datetime.fromisoformat(m["zeit"]).timestamp() - t) < PUFFER_DOPPELT_S
                                                            for m in lese_messungen())
                     else "vor dem Grow-Start" if start and zeit.isoformat() < start
                     else "kein laufender Grow (oder Pause)" if not puffer_auswertbar(cfg) else "")
            if grund:
                melde(f"Foto {name} ({zeit:%d.%m. %H:%M}) vom Verbund-Server nicht gewertet – {grund}")
                return False
            auswerten(cfg, zeit, daten, nachtrag=True)
            with P().sperre:
                zeilen = lese_messungen()
                if any(a["zeit"] > b["zeit"] for a, b in zip(zeilen, zeilen[1:])):
                    schreibe_messungen(sorted(zeilen, key=lambda m: m["zeit"]))
    melde(f"Foto vom {zeit:%d.%m. %H:%M} über die Server-Kamera nachgeholt" + ("" if q == "p" else " (Zeit geschätzt)"))
    return True


def verbund_abholen(cfg):
    """Auf der Server-Kamera: gesammelte Fotos der anderen abholen, zuordnen, dort löschen. Gibt die Anzahl zurück."""
    if verbund_rolle() != 1 or firmware_nr(kamera_info().get("firmware")) < VERBUND_FIRMWARE:
        return 0
    n = 0
    unbekannt = set()
    for _ in range(500):
        liste = json.loads(kamera_anfrage(cfg, "/verbund/liste", 20))
        puffer_zustand_merken(verbund_wartet=int(liste.get("anzahl") or 0), verbund_empfangen=int(liste.get("empfangen") or 0))
        erledigt = 0
        for f in liste.get("fotos", []):
            datei = str(f.get("n", ""))
            if not VERBUND_NAME.fullmatch(datei):
                continue
            ziel = verbund_kamera(str(f.get("k", "")))
            if ziel is None:
                unbekannt.add(str(f.get("k", "")))
                continue
            daten = kamera_anfrage(cfg, "/verbund/foto?n=" + urllib.parse.quote(datei), 60)
            if len(daten) != int(f.get("g") or -1):
                raise OSError(f"{datei}: {len(daten)} statt {f.get('g')} Bytes übertragen")
            try:
                mit_kamera(ziel, verbund_foto_verarbeiten, daten, int(f.get("t") or 0), str(f.get("q") or "u"), datei)
            except Exception as e:
                melde(f"Verbund: {datei} nicht verarbeitet: {e!r}")
                continue                    # bleibt auf der Server-Kamera
            kamera_anfrage(cfg, "/verbund/loeschen?n=" + urllib.parse.quote(datei), 15)
            erledigt += 1
        n += erledigt
        if not erledigt:
            break
    if unbekannt:
        melde(f"Verbund: Fotos von unbekannten Kameras bleiben auf der Server-Kamera: {', '.join(sorted(unbekannt))[:200]}")
    if n:
        melde(f"Verbund: {n} Fotos anderer Kameras von der Server-Kamera abgeholt")
        puffer_zustand_merken(verbund_wartet=max(0, int(puffer_zustand().get("verbund_wartet") or 0) - n))
    return n


def verbund_speichern(form):
    server = (form.get("server") or [""])[0].strip()
    if server and server not in KAMERAS:
        raise ValueError(T("http.nicht_gefunden"))
    if server:
        def auffrischen():                  # Firmware/Speicher frisch abfragen (vielleicht gerade aktualisiert)
            try:
                kamera_info_merken(json.loads(kamera_anfrage(lade_config(), "/status", 5)))
                puffer_zustand_merken(speicher=json.loads(kamera_anfrage(lade_config(), "/puffer/liste?max=0", 10)).get("speicher"))
            except Exception:
                pass
        mit_kamera(KAMERAS[server], auffrischen)
        bereit, grund = verbund_server_bereit(KAMERAS[server])
        if not bereit:
            raise ValueError(T("verbund.nicht_bereit", grund=grund))
    roh = lade_gesamt()
    v = roh.get("verbund") or {}
    v["server"] = server
    if not v.get("schluessel"):
        v["schluessel"] = secrets.token_hex(16)
    roh["verbund"] = v
    speichere_gesamt(roh)
    melde(f"Kamera-Verbund: Server-Kamera „{kamera_name(KAMERAS[server])}“" if server else "Kamera-Verbund aus")
    for k in KAMERAS.values():             # gleich den neuen Plan an alle Kameras
        k.puffer_wecken.set()
    return T("verbund.gespeichert")


def verbund_karte(meldung="", fehler=False):
    e = html.escape
    v = verbund_einstellung()
    meldung = f'<p class="{"minus" if fehler else "plus"}"><b>{e(meldung)}</b></p>' if meldung else ""
    wahl = f'<option value="">{T("verbund.aus")}</option>'
    zeilen = []
    for k in KAMERAS.values():
        bereit, grund = verbund_server_bereit(k)
        name = kamera_name(k)
        wahl += (f'<option value="{e(k.id)}"{" selected" if v["server"] == k.id else ""}{"" if bereit else " disabled"}>'
                 f'{e(name)}{"" if bereit else " – " + e(grund)}</option>')
        z = mit_kamera(k, puffer_zustand)
        fw = mit_kamera(k, kamera_info).get("firmware") or "–"
        rolle = verbund_rolle(k.id)
        if rolle == 1:
            stand = T("verbund.stand_server", wartet=int(z.get("verbund_wartet") or 0), empfangen=int(z.get("verbund_empfangen") or 0))
        elif rolle == 2 and firmware_nr(fw) >= VERBUND_FIRMWARE and verbund_plan_werte_fuer(k).get("vrol") != 2:
            stand = T("verbund.grund_https")        # Server-Kamera ohne HTTPS/Zertifikat: Fotos können nicht hin
        elif rolle == 2 and firmware_nr(fw) >= VERBUND_FIRMWARE:
            stand = T("verbund.stand_client", gesendet=int(z.get("v_gesendet") or 0), fehler=int(z.get("v_fehler") or 0))
            if z.get("v_letzter_fehler"):
                stand += f' <span class="klein">({e(str(z["v_letzter_fehler"]))})</span>'
        elif rolle == 2:
            stand = T("verbund.grund_firmware")
        else:
            stand = "–"
        zeilen.append(f'<tr><td><b>{e(name)}</b></td><td class="klein">{e(fw)} · {e(str(z.get("speicher") or "?"))}</td><td>{stand}</td></tr>')
    tabelle = (f'<div style="overflow-x:auto"><table class="links"><tr><th>{T("kameras.name")}</th><th>{T("verbund.technik")}</th>'
               f'<th>{T("verbund.zustand")}</th></tr>{"".join(zeilen)}</table></div>' if zeilen else "")
    return f"""<div class="karte"><h3 style="margin-top:0">🔗 {T("verbund.titel")}</h3>{meldung}<p>{T("verbund.text")}</p>
<form method="post" action="/verbund"><label>{T("verbund.server")}</label><select name="server">{wahl}</select>
<p><button>{T("knopf.speichern")}</button></p></form>{tabelle}<p class="klein">{T("verbund.hinweis")}</p></div>"""
