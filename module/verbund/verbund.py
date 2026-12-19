# Kern-Modul „verbund“ von FloraSpec: Kamera-Verbund (ab floraspec-8).
# Läuft im gemeinsamen Namensraum (modul.json → "bausteine"); Regeln: bausteine/README.md, Abschnitt „Kern-Module“.

# Eine Kamera mit SD-Karte wird „Server-Kamera“: Meldet sich FloraSpec nicht (PC aus, FloraSpec beendet …), schicken die
# anderen Kameras ihre Notfall-Fotos über WLAN dorthin (HTTPS, Zertifikat per Fingerabdruck geprüft, eigener
# Verbund-Schlüssel) und holen sich dort die Uhrzeit. Ist die Server-Kamera nicht erreichbar, speichert jede Kamera
# selbst (wie ohne Verbund). Läuft FloraSpec wieder, holt es alles bei der Server-Kamera ab und ordnet jedes Foto der
# Kamera zu, die es gemacht hat. Tiefschlaf gibt es nicht: die Kameras hängen am Netzteil und müssen erreichbar sein.
#
# Selbstständiger Verbund (ab floraspec-11): Die Kameras brauchen FloraSpec nicht mehr. Alle fotografieren selbst nach Plan
# (Uhrzeit per NTP) und schicken jedes Foto an die Server-Kamera; ist sie weg, puffern sie und liefern nach. Die
# Server-Kamera hält die Pläne aller Mitglieder auf ihrer SD-Karte (FloraSpec schreibt sie dorthin, die App später auch),
# nimmt Messwerte von Sensor-ESPs an und schickt einfache Warnungen selbst (Telegram/ntfy). FloraSpec und die App holen
# nur ab – ohne zu löschen (die SD-Karte ist ein rollendes Archiv, die Server-Kamera löscht selbst die ältesten Fotos,
# wenn sie voll wird). Handys koppeln sich mit eigenen Geräte-Schlüsseln an die Server-Kamera (Konten wie in FloraSpec).
VERBUND_FIRMWARE = 8
VERBUND_SELBST_FIRMWARE = 11            # selbstständiger Verbund, Messwerte, Warnungen, Konten auf der Server-Kamera
VERBUND_NAME = re.compile(r"V\d{8}-[A-Za-z0-9-]{1,32}\.jpg")
VERBUND_PLAN_FELDER = ("tz", "an", "iv", "warten", "fs", "dvon", "dbis", "beh", "immer", "vsel")
VERBUND_PLAN_NEU_S = 3600               # Pläne spätestens so oft neu auf die Server-Kamera schreiben (SD getauscht …)
VERBUND_NACH_FLORASPEC_S = 3600            # selbstständig: so lange darf ein Mitglied den Server nicht erreichen, dann
#                                         holt FloraSpec dessen Fotos direkt bei ihm ab (sie bleiben dort für den Server)


def verbund_einstellung():
    v = lade_gesamt().get("verbund") or {}
    w = v.get("warnung") if isinstance(v.get("warnung"), dict) else {}
    return {"server": str(v.get("server") or ""), "schluessel": str(v.get("schluessel") or ""),
            "selbst": bool(v.get("selbst")),
            "warnung": {"an": bool(w.get("an")), "telegram": bool(w.get("telegram")), "ntfy": str(w.get("ntfy") or ""),
                        "still": int(w.get("still") or 60), "sd": int(w.get("sd") or 90)}}


def verbund_rolle(kid=None):
    """0 = kein Verbund, 1 = Server-Kamera, 2 = schickt Notfall-Fotos an die Server-Kamera."""
    kid = kid or P().id
    server = verbund_einstellung()["server"]
    if not server or server not in KAMERAS:
        return 0
    return 1 if kid == server else 2


def verbund_selbst(kid=None):
    """Selbstständiger Verbund für diese Kamera wirksam? Eingeschaltet, Kamera im Verbund und sie wie auch die
    Server-Kamera haben Firmware ≥ floraspec-11 (ältere arbeiten weiter wie bisher: Notfall-Fotos)."""
    kid = kid or P().id
    v = verbund_einstellung()
    if not v["selbst"] or not verbund_rolle(kid) or kid not in KAMERAS:
        return False
    fw = lambda k: firmware_nr(mit_kamera(KAMERAS[k], kamera_info).get("firmware"))
    return fw(kid) >= VERBUND_SELBST_FIRMWARE and fw(v["server"]) >= VERBUND_SELBST_FIRMWARE


def verbund_server_bereit(kam):
    """(bereit, Grund) – kann diese Kamera Server sein? Braucht Firmware ≥ floraspec-8 und eine SD-Karte.
    (Damit die anderen ihr Fotos schicken, braucht sie außerdem HTTPS – siehe verbund_client_ziel.)"""
    if firmware_nr(mit_kamera(kam, kamera_info).get("firmware")) < VERBUND_FIRMWARE:
        return False, T("verbund.grund_firmware")
    if mit_kamera(kam, puffer_zustand).get("speicher") != "sd":
        return False, T("verbund.grund_sd")
    return True, ""


def verbund_plan_werte():
    """Zusätze für /puffer/plan. Nur an Firmware ≥ floraspec-8 – ältere verwerfen eine so lange Adresse ganz."""
    fw = firmware_nr(kamera_info().get("firmware"))
    if fw < VERBUND_FIRMWARE:
        return {}
    v = verbund_einstellung()
    rolle = verbund_rolle()
    sel = {"vsel": int(verbund_selbst())} if fw >= VERBUND_SELBST_FIRMWARE else {}
    if rolle == 1:
        return {"vrol": 1, "vkey": v["schluessel"], **sel}
    if rolle == 2:
        server = KAMERAS[v["server"]]
        sc = mit_kamera(server, lade_config)
        if (verbund_server_bereit(server)[0] and str(sc.get("kamera_url") or "").startswith("https://")
                and sc.get("kamera_zertifikat")):
            return {"vrol": 2, "vhost": urllib.parse.urlsplit(sc["kamera_url"]).hostname or "",
                    "vfp": sc["kamera_zertifikat"], "vkey": v["schluessel"], **sel}
    return {"vrol": 0, **({"vsel": 0} if sel else {})}


def verbund_plan_werte_fuer(kam):
    return mit_kamera(kam, verbund_plan_werte)


def verbund_name(kam=None):
    """Name, mit dem sich die Kamera im Verbund meldet (ihr Netzwerkname, wie in /status)."""
    def name():
        n = str(kamera_info().get("name") or "")
        if not n:
            n = (urllib.parse.urlsplit(str(lade_config().get("kamera_url") or "")).hostname or "").split(".")[0]
        return n if re.fullmatch(r"[A-Za-z0-9-]{1,32}", n) else ""
    return mit_kamera(kam, name) if kam else name()


def verbund_kamera(name):
    """Die Kamera, deren Netzwerkname (bzw. Name in /status) name ist."""
    name = name.lower()
    for k in KAMERAS.values():
        host = (urllib.parse.urlsplit(str(mit_kamera(k, lade_config).get("kamera_url") or "")).hostname or "").lower()
        if host.split(".")[0] == name or str(mit_kamera(k, kamera_info).get("name") or "").lower() == name:
            return k
    return None


def verbund_foto_verarbeiten(daten, t, q, name, frisch=False):
    """Im Zusammenhang der Kamera, die das Foto gemacht hat: auswerten (Grow) bzw. ablegen (Freecam/Tracker).
    frisch (selbstständiger Verbund, gerade aufgenommen): wie ein eigenes Foto, mit Prüfungen und Warnungen."""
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
            if not modul_an("freecam"):         # verbund_abholen holt solche Fotos gar nicht erst
                raise KameraFehler("Modul „freecam“ ist aus")
            if any(abs(v - t) < PUFFER_DOPPELT_S for v in frei_zeiten(cfg)):
                return False
            frei_ablegen(cfg, zeit, puffer_exif_zeit(daten, t, q))
        else:
            start = cfg.get("grow_start") or ""
            grund = ("es gibt schon ein Foto von da" if any(abs(datetime.fromisoformat(m["zeit"]).timestamp() - t) < PUFFER_DOPPELT_S
                                                            for m in lese_messungen())
                     else "vor dem Grow-Start" if start and zeit.isoformat() < start
                     else "kein laufender Grow (oder Pause)" if not puffer_auswertbar(cfg) else "")
            if grund:
                if not frisch or "Grow" in grund:
                    melde(f"Foto {name} ({zeit:%d.%m. %H:%M}) vom Verbund-Server nicht gewertet – {grund}")
                return False
            auswerten(cfg, zeit, daten, nachtrag=not frisch)
            with P().sperre:
                zeilen = lese_messungen()
                if any(a["zeit"] > b["zeit"] for a, b in zip(zeilen, zeilen[1:])):
                    schreibe_messungen(sorted(zeilen, key=lambda m: m["zeit"]))
    if not frisch:
        melde(f"Foto vom {zeit:%d.%m. %H:%M} über die Server-Kamera nachgeholt" + ("" if q == "p" else " (Zeit geschätzt)"))
    return True


def verbund_frisch(kam, t):
    """Selbstständig: Foto gerade erst entstanden (jünger als zwei Intervalle) → wie ein eigenes auswerten."""
    def f():
        cfg = lade_config()
        iv = frei_intervall(cfg) if cfg.get("modus") == "frei" else int(cfg["intervall_minuten"])
        return verbund_selbst() and time.time() - t < 2 * 60 * max(1, int(iv or 30))
    return mit_kamera(kam, f)


def verbund_abholen(cfg):
    """Auf der Server-Kamera: gesammelte Fotos der anderen abholen und zuordnen. Gibt die Anzahl zurück.
    Bisher (Notfall-Verbund): danach dort löschen. Selbstständig: nur ab der gemerkten Nummer holen und liegen lassen
    (die App holt sie auch; die Server-Kamera räumt selbst auf, wenn die Karte voll wird)."""
    if verbund_rolle() != 1 or firmware_nr(kamera_info().get("firmware")) < VERBUND_FIRMWARE:
        return 0
    selbst = verbund_selbst()
    n = 0
    offen = puffer_zustand().get("verbund_offen")
    if offen and modul_an("freecam"):       # solange das Modul aus war, blieben Freecam-Fotos dort liegen: jetzt holen
        puffer_zustand_merken(verbund_bis=min(int(offen) - 1, int(puffer_zustand().get("verbund_bis") or 0)), verbund_offen=0)
    unbekannt, frei_aus = set(), set()
    geprueft = set()
    for _ in range(500):
        z = puffer_zustand()
        bis = int(z.get("verbund_bis") or 0)
        liste = json.loads(kamera_anfrage(cfg, "/verbund/liste" + (f"?ab={bis + 1}" if selbst else ""), 20))
        if selbst and liste.get("id") and liste.get("id") != z.get("verbund_id"):
            if z.get("verbund_id"):
                melde("Server-Kamera: andere SD-Karte – gesammelte Fotos werden neu abgeholt")
            puffer_zustand_merken(verbund_id=liste.get("id"), verbund_bis=0, verbund_offen=0)
            continue
        puffer_zustand_merken(verbund_wartet=int(liste.get("anzahl") or 0), verbund_empfangen=int(liste.get("empfangen") or 0))
        erledigt = 0
        fotos = liste.get("fotos", [])
        for f in fotos:
            datei = str(f.get("n", ""))
            if not VERBUND_NAME.fullmatch(datei):
                continue
            nr = int(datei[1:9])
            ziel = verbund_kamera(str(f.get("k", "")))
            if ziel is None:
                unbekannt.add(str(f.get("k", "")))
                if selbst:
                    puffer_zustand_merken(verbund_bis=max(bis, nr))
                continue
            if not modul_an("freecam") and mit_kamera(ziel, lade_config).get("modus") == "frei":
                frei_aus.add(ziel.id)           # ohne das Modul gibt es keinen Platz dafür: auf der Server-Kamera lassen
                if selbst:
                    puffer_zustand_merken(verbund_offen=int(puffer_zustand().get("verbund_offen") or 0) or nr)
                continue
            daten = kamera_anfrage(cfg, "/verbund/foto?n=" + urllib.parse.quote(datei), 60)
            if len(daten) != int(f.get("g") or -1):
                raise OSError(f"{datei}: {len(daten)} statt {f.get('g')} Bytes übertragen")
            t = int(f.get("t") or 0)
            frisch = selbst and bool(t) and verbund_frisch(ziel, t)
            try:
                if mit_kamera(ziel, verbund_foto_verarbeiten, daten, t, str(f.get("q") or "u"), datei, frisch) and frisch:
                    geprueft.add(ziel.id)
            except Exception as e:
                melde(f"Verbund: {datei} nicht verarbeitet: {e!r}")
                if selbst:
                    break                   # nächstes Mal noch einmal ab hier
                continue                    # bleibt auf der Server-Kamera
            if selbst:
                bis = max(bis, nr)
                puffer_zustand_merken(verbund_bis=bis)
            else:
                kamera_anfrage(cfg, "/verbund/loeschen?n=" + urllib.parse.quote(datei), 15)
            erledigt += 1
        n += erledigt
        if not erledigt or (selbst and len(fotos) < 50):
            break
    if unbekannt:
        melde(f"Verbund: Fotos von unbekannten Kameras bleiben auf der Server-Kamera: {', '.join(sorted(unbekannt))[:200]}")
    if frei_aus:
        melde(f"Verbund: Fotos von {', '.join(sorted(frei_aus))} bleiben auf der Server-Kamera – das Modul „freecam“ ist aus")
    if n:
        if not selbst:
            melde(f"Verbund: {n} Fotos anderer Kameras von der Server-Kamera abgeholt")
            puffer_zustand_merken(verbund_wartet=max(0, int(puffer_zustand().get("verbund_wartet") or 0) - n))
    for kid in geprueft:                    # frische Fotos: wie nach einem eigenen Foto aufräumen und prüfen
        def nachher():
            c = lade_config()
            if c.get("modus") == "frei":
                return
            aufraeumen(c)
            pruefen(lade_config())
        try:
            mit_kamera(KAMERAS[kid], nachher)
        except Exception as e:
            melde(f"Fehler bei den Prüfungen ({kid}): {e}")
    return n


def verbund_mitglied_plan(kam):
    """Plan eines Mitglieds, wie ihn die Server-Kamera verteilt (ohne Uhrzeit und Schlüssel)."""
    def plan():
        p = puffer_plan(lade_config())
        return "&".join(f"{k}={int(p[k])}" for k in VERBUND_PLAN_FELDER if k in p)
    return mit_kamera(kam, plan)


def verbund_server_abgleich(cfg):
    """Auf der Server-Kamera (floraspec-11): Pläne der Mitglieder hinterlegen, Rollen für die App angleichen,
    Mitglieder/Konten/Warnungen für die Anzeige merken, gesammelte Fotos abholen."""
    if firmware_nr(kamera_info().get("firmware")) >= VERBUND_SELBST_FIRMWARE:
        z = puffer_zustand()
        alt = z.get("verbund_plaene") if isinstance(z.get("verbund_plaene"), dict) else {}
        neu_zeit = time.time() - float(z.get("verbund_plaene_zeit") or 0) > VERBUND_PLAN_NEU_S
        plaene = {}
        for k in list(KAMERAS.values()):
            if not verbund_rolle(k.id):
                continue
            name = verbund_name(k)
            if not name:
                continue
            plaene[name] = verbund_mitglied_plan(k)
            if neu_zeit or alt.get(name) != plaene[name]:
                kamera_anfrage(cfg, "/verbund/mitglied?k=" + name, 15, methode="POST", daten=plaene[name].encode(),
                               kopf={"Content-Type": "text/plain"})
        info = json.loads(kamera_anfrage(cfg, "/verbund/mitglieder", 15))
        for m in info.get("mitglieder", []):    # Kameras, die nicht mehr im Verbund sind, dort vergessen
            if int(m.get("typ") or 0) == 1 and str(m.get("k")) not in plaene and str(m.get("k")) != verbund_name():
                kamera_anfrage(cfg, "/verbund/mitglied?k=" + urllib.parse.quote(str(m["k"])) + "&weg=1", 15,
                               methode="POST", daten=b"")
        rollen_soll = verbund_rollen_text()
        if z.get("verbund_rollen") != rollen_soll:
            verbund_rollen_angleichen(cfg)
        konten = json.loads(kamera_anfrage(cfg, "/konto/liste", 15))
        warnung = json.loads(kamera_anfrage(cfg, "/verbund/warnung", 15))
        puffer_zustand_merken(verbund_plaene=plaene, verbund_plaene_zeit=time.time() if neu_zeit else z.get("verbund_plaene_zeit", 0),
                              verbund_mitglieder=info.get("mitglieder", []), verbund_konten=konten,
                              verbund_warnung=warnung, verbund_rollen=rollen_soll, verbund_server_zeit=time.time())
    return verbund_abholen(cfg)


def verbund_rollen_text():
    return json.dumps([[r["name"], r["rechte"]] for r in lade_rollen()[:4]], ensure_ascii=False)


def verbund_rollen_angleichen(cfg):
    """Die Rollen aus FloraSpec (Name + Rechte) auch auf der Server-Kamera – dieselben Rollen für Handys (App)."""
    rollen = lade_rollen()[:4]
    for i in range(4):
        if i < len(rollen):
            name = re.sub(r'[\x00-\x1f"\\]', "", rollen[i]["name"])[:24].strip() or f"Rolle {i + 1}"
            daten = urllib.parse.urlencode({"id": i + 1, "name": name, "rechte": ",".join(rollen[i]["rechte"])})
        else:
            daten = urllib.parse.urlencode({"id": i + 1, "weg": 1})
        kamera_anfrage(cfg, "/konto/rolle", 15, methode="POST", daten=daten.encode(),
                       kopf={"Content-Type": "application/x-www-form-urlencoded"})
    puffer_zustand_merken(verbund_rollen=verbund_rollen_text())


def verbund_warnung_senden(test=False):
    """Warnungen der Server-Kamera einstellen (aus den Verbund-Einstellungen in FloraSpec)."""
    v = verbund_einstellung()
    w = v["warnung"]
    server = KAMERAS.get(v["server"])
    if not server:
        raise ValueError(T("verbund.erst_server"))
    felder = {"an": int(w["an"]), "still": w["still"], "sd": w["sd"], "ntfy": w["ntfy"],
              "en": int(SPRACHE["code"] != "de")}
    chef = next((k for k in lade_konten() if ist_chef(k)), None)
    token = lade_telegram()["token"] if modul_an("telegram") else ""
    chat = konto_telegram(chef)["chat"] if chef and token else ""
    if w["telegram"] and chat:
        felder.update(tg_token=token, tg_chat=chat)
    else:
        felder.update(tg_token="", tg_chat="")
    if test:
        felder["test"] = 1
    antwort = json.loads(mit_kamera(server, lambda: kamera_anfrage(
        lade_config(), "/verbund/warnung", 40, methode="POST", daten=urllib.parse.urlencode(felder).encode(),
        kopf={"Content-Type": "application/x-www-form-urlencoded"})))
    mit_kamera(server, puffer_zustand_merken, verbund_warnung=antwort)
    return antwort


def verbund_konto_aktion(form):
    """Handys an der Server-Kamera: Anfrage freigeben/ablehnen, Konto-Rolle ändern, Konto oder Gerät entfernen."""
    if not darf("konten"):
        raise ValueError(T("http.verboten"))
    v = verbund_einstellung()
    server = KAMERAS.get(v["server"])
    if not server:
        raise ValueError(T("verbund.erst_server"))
    wert = lambda n: (form.get(n) or [""])[0].strip()
    aktion = wert("aktion")
    pfad, felder = {
        "geraet_freigeben": ("/konto/freigeben", {"code": wert("code"), "rolle": wert("rolle")}),
        "geraet_ablehnen": ("/konto/ablehnen", {"code": wert("code")}),
        "konto_rolle": ("/konto/konto", {"name": wert("name"), "rolle": wert("rolle")}),
        "konto_weg": ("/konto/konto", {"name": wert("name"), "weg": 1}),
        "geraet_weg": ("/konto/geraet_weg", {"id": wert("id")}),
    }.get(aktion, (None, None))
    if not pfad:
        raise ValueError(T("http.nicht_gefunden"))
    if aktion == "konto_rolle" and wert("rolle") == "chef" and not ist_chef():
        raise ValueError(T("http.verboten"))

    def erlaubt_auf_kamera(cfg):
        """FloraSpec spricht hier mit dem Kamera-Passwort – auf der Kamera darf das alles. Wer nicht Chef ist,
        bekommt deshalb dieselbe Grenze wie bei den Konten in FloraSpec (rolle_erreichbar): nur Konten und Rollen,
        die nicht mehr dürfen als die eigene Rolle. Den Kontonamen einer Kopplungsanfrage wählt der Anfragende
        selbst (z. B. den Namen des Chefs) – geprüft wird gegen den frischen Stand der Kamera."""
        if ist_chef():
            return
        rollen = lade_rollen()[:4]          # Rolle 1–4 auf der Kamera = die ersten vier Rollen in FloraSpec

        def erreichbar(r):
            r = str(r if r is not None else "0")
            if r == "0":
                return True
            return r.isdigit() and 1 <= int(r) <= len(rollen) and rolle_erreichbar(rollen[int(r) - 1]["id"])
        stand = json.loads(kamera_anfrage(cfg, "/konto/liste", 15))
        konten = {str(x.get("name")): x for x in stand.get("konten", []) if isinstance(x, dict)}
        ziele = []
        if aktion in ("konto_rolle", "konto_weg"):
            ziele.append(konten.get(wert("name")))
        elif aktion == "geraet_weg":
            ziele += [x for x in konten.values() if any(str(g.get("id")) == wert("id") for g in x.get("geraete", []))]
        elif aktion == "geraet_freigeben":
            a = stand.get("anfrage") or {}
            ziele.append(konten.get(str(a.get("konto") or a.get("geraet") or "")))
        neue_rolle_ok = aktion not in ("konto_rolle", "geraet_freigeben") or erreichbar(wert("rolle") or "0")
        if not neue_rolle_ok or any(z is not None and not erreichbar(z.get("rolle")) for z in ziele):
            raise ValueError(T("http.keine_rechte"))

    def los():
        cfg = lade_config()
        erlaubt_auf_kamera(cfg)
        try:
            kamera_anfrage(cfg, pfad, 15, methode="POST", daten=urllib.parse.urlencode(felder).encode(),
                           kopf={"Content-Type": "application/x-www-form-urlencoded"})
        except KameraHttpFehler as e:
            raise ValueError(T("verbund.konto_fehler", fehler=str(e))) from None
        puffer_zustand_merken(verbund_konten=json.loads(kamera_anfrage(cfg, "/konto/liste", 15)))
    mit_kamera(server, los)
    melde(f"Handys an der Server-Kamera: {aktion}")
    return T("verbund.konto_ok")


def verbund_speichern(form):
    wert = lambda n: (form.get(n) or [""])[0].strip()
    aktion = wert("aktion") or "server"
    if aktion.startswith(("geraet_", "konto_")):
        return verbund_konto_aktion(form)
    if aktion == "mitglied_weg":            # z. B. ein Sensor, den es nicht mehr gibt (seine Messwerte bleiben)
        name = wert("k")
        server = KAMERAS.get(verbund_einstellung()["server"])
        if not server or not re.fullmatch(r"[A-Za-z0-9-]{1,32}", name):
            raise ValueError(T("http.nicht_gefunden"))

        def weg():
            cfg = lade_config()
            kamera_anfrage(cfg, f"/verbund/mitglied?k={name}&weg=1", 15, methode="POST", daten=b"")
            puffer_zustand_merken(verbund_mitglieder=json.loads(kamera_anfrage(cfg, "/verbund/mitglieder", 15)).get("mitglieder", []))
        mit_kamera(server, weg)
        melde(f"Verbund: Mitglied {name} auf der Server-Kamera entfernt")
        return T("verbund.konto_ok")
    if aktion in ("warnung", "warnung_test"):
        ntfy = wert("ntfy")
        if ntfy and not re.fullmatch(r"https://[A-Za-z0-9.-]+(:\d+)?/[A-Za-z0-9_-]{1,64}", ntfy):
            raise ValueError(T("verbund.ntfy_falsch"))
        try:
            still, sd = max(10, min(1440, int(wert("still") or 60))), max(50, min(99, int(wert("sd") or 90)))
        except ValueError:
            raise ValueError(T("verbund.zahl_falsch")) from None
        with config_sperre:                 # sonst kann ein gleichzeitiges Speichern diese Änderung überschreiben
            roh = lade_gesamt()
            v = roh.get("verbund") or {}
            v["warnung"] = {"an": bool(wert("an")), "telegram": bool(wert("telegram")), "ntfy": ntfy, "still": still, "sd": sd}
            roh["verbund"] = v
            speichere_gesamt(roh)
        try:
            antwort = verbund_warnung_senden(test=aktion == "warnung_test")
        except (OSError, http.client.HTTPException, KameraFehler, KameraHttpFehler) as e:
            raise ValueError(T("verbund.warnung_nicht_gesendet", fehler=str(e))) from None
        if aktion == "warnung_test":
            if not antwort.get("test"):
                raise ValueError(T("verbund.test_fehler", fehler=antwort.get("letzter_versand") or "?"))
            return T("verbund.test_ok")
        return T("verbund.warnung_gespeichert")
    server = wert("server")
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
    with config_sperre:
        roh = lade_gesamt()
        v = roh.get("verbund") or {}
        v["server"] = server
        v["selbst"] = bool(server and wert("selbst"))
        if not v.get("schluessel"):
            v["schluessel"] = secrets.token_hex(16)
        roh["verbund"] = v
        speichere_gesamt(roh)
    melde((f"Kamera-Verbund: Server-Kamera „{kamera_name(KAMERAS[server])}“" + (", selbstständig" if v["selbst"] else ""))
          if server else "Kamera-Verbund aus")
    for k in KAMERAS.values():             # gleich den neuen Plan an alle Kameras
        k.puffer_wecken.set()
    return T("verbund.gespeichert")


def verbund_zuletzt(s):
    if s is None or int(s) < 0:
        return T("verbund.nie")
    s = int(s)
    return T("verbund.vor_s", n=s) if s < 120 else T("verbund.vor_min", n=s // 60) if s < 7200 else T("verbund.vor_h", n=s // 3600)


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
        selbst = verbund_selbst(k.id)
        if rolle == 1:
            stand = (T("verbund.stand_server_selbst", empfangen=int(z.get("verbund_empfangen") or 0)) if selbst
                     else T("verbund.stand_server", wartet=int(z.get("verbund_wartet") or 0), empfangen=int(z.get("verbund_empfangen") or 0)))
        elif rolle == 2 and firmware_nr(fw) >= VERBUND_FIRMWARE and verbund_plan_werte_fuer(k).get("vrol") != 2:
            stand = T("verbund.grund_https")        # Server-Kamera ohne HTTPS/Zertifikat: Fotos können nicht hin
        elif rolle == 2 and firmware_nr(fw) >= VERBUND_FIRMWARE:
            stand = T("verbund.stand_client", gesendet=int(z.get("v_gesendet") or 0), fehler=int(z.get("v_fehler") or 0))
            if selbst and int(z.get("v_offen") or 0):
                stand += " · " + T("verbund.offen", n=int(z["v_offen"]))
            if z.get("v_letzter_fehler"):
                stand += f' <span class="klein">({e(str(z["v_letzter_fehler"]))})</span>'
        elif rolle == 2:
            stand = T("verbund.grund_firmware")
        else:
            stand = "–"
        if rolle and v["selbst"] and not selbst:
            stand += f' <span class="klein">({T("verbund.selbst_braucht")})</span>'
        zeilen.append(f'<tr><td><b>{e(name)}</b></td><td class="klein">{e(fw)} · {e(str(z.get("speicher") or "?"))}</td><td>{stand}</td></tr>')
    tabelle = (f'<div style="overflow-x:auto"><table class="links"><tr><th>{T("kameras.name")}</th><th>{T("verbund.technik")}</th>'
               f'<th>{T("verbund.zustand")}</th></tr>{"".join(zeilen)}</table></div>' if zeilen else "")
    haken = " checked" if v["selbst"] else ""
    teile = [f"""<div class="karte"><h3 style="margin-top:0">🔗 {T("verbund.titel")}</h3>{meldung}<p>{T("verbund.text")}</p>
<form method="post" action="/verbund"><input type="hidden" name="aktion" value="server"><label>{T("verbund.server")}</label><select name="server">{wahl}</select>
<label><input type="checkbox" name="selbst"{haken}> {T("verbund.selbst")}</label><br>
<p class="klein">{T("verbund.selbst_text")}</p>
<p><button>{T("knopf.speichern")}</button></p></form>{tabelle}"""]
    server = KAMERAS.get(v["server"])
    if server and firmware_nr(mit_kamera(server, kamera_info).get("firmware")) >= VERBUND_SELBST_FIRMWARE:
        teile.append(verbund_mitglieder_html(server))
        teile.append(verbund_warnung_html(server, v))
        if darf("konten"):
            teile.append(verbund_konten_html(server))
    teile.append(f'<p class="klein">{T("verbund.hinweis")}</p></div>')
    return "".join(teile)


def verbund_mitglieder_html(server):
    e = html.escape
    z = mit_kamera(server, puffer_zustand)
    alter = time.time() - float(z.get("verbund_server_zeit") or 0)
    zeilen = []
    for m in z.get("verbund_mitglieder") or []:
        typ = T("verbund.typ_sensor") if int(m.get("typ") or 0) == 2 else T("verbund.typ_kamera")
        s = m.get("zuletzt_s")
        s = None if s is None or int(s) < 0 else int(s) + int(alter)
        werte = e(str(m.get("werte") or "").replace("&", " · ").replace("=", " "))
        weg = ""
        if int(m.get("typ") or 0) == 2:     # Kameras verwaltet FloraSpec selbst; Sensoren kann man hier vergessen
            weg = (f'<form method="post" action="/verbund" style="display:inline"><input type="hidden" name="aktion" value="mitglied_weg">'
                   f'<input type="hidden" name="k" value="{e(str(m.get("k") or ""))}"><button class="klein-knopf gefahr" '
                   f'title="{T("verbund.mitglied_weg")}">✕</button></form>')
        zeilen.append(f'<tr><td><b>{e(str(m.get("k") or ""))}</b> <span class="klein">{typ} {e(str(m.get("fw") or ""))}</span>{weg}</td>'
                      f'<td>{verbund_zuletzt(s)}</td><td class="klein">{werte or "–"}</td></tr>')
    if not zeilen:
        return f'<h4>{T("verbund.mitglieder")}</h4><p class="klein">{T("verbund.keine_mitglieder")}</p>'
    return (f'<h4>{T("verbund.mitglieder")}</h4><div style="overflow-x:auto"><table class="links"><tr><th>{T("kameras.name")}</th>'
            f'<th>{T("verbund.zuletzt")}</th><th>{T("verbund.werte")}</th></tr>{"".join(zeilen)}</table></div>')


def verbund_warnung_html(server, v):
    e = html.escape
    w = v["warnung"]
    z = mit_kamera(server, puffer_zustand).get("verbund_warnung") or {}
    tg_token = modul_an("telegram") and lade_telegram()["token"]
    stand = ""
    if z:
        stand = T("verbund.warnung_stand", an=T("verbund.ist_an") if z.get("an") else T("verbund.ist_aus"),
                  wege=" + ".join(x for x, an in (("Telegram", z.get("telegram")), ("ntfy", z.get("ntfy"))) if an) or "–",
                  versand=e(str(z.get("letzter_versand") or "–")))
    return f"""<h4>{T("verbund.warnung_titel")}</h4><p class="klein">{T("verbund.warnung_text")}</p>
<form method="post" action="/verbund"><input type="hidden" name="aktion" value="warnung">
<label><input type="checkbox" name="an"{" checked" if w["an"] else ""}> {T("verbund.warnung_an")}</label><br>
<label><input type="checkbox" name="telegram"{" checked" if w["telegram"] else ""}{"" if tg_token else " disabled"}> {T("verbund.warnung_telegram")}</label><br>
<label>{T("verbund.warnung_ntfy")}</label><input name="ntfy" value="{e(w["ntfy"])}" placeholder="https://ntfy.sh/…" autocomplete="off">
<label>{T("verbund.warnung_still")}</label><input name="still" type="number" min="10" max="1440" value="{w["still"]}">
<label>{T("verbund.warnung_sd")}</label><input name="sd" type="number" min="50" max="99" value="{w["sd"]}">
<p><button>{T("knopf.speichern")}</button> <button name="aktion" value="warnung_test">{T("verbund.warnung_testen")}</button></p></form>
<p class="klein">{stand}</p>"""


def verbund_konten_html(server):
    e = html.escape
    k = mit_kamera(server, puffer_zustand).get("verbund_konten") or {}
    rollen = {str(r.get("id")): str(r.get("name")) for r in k.get("rollen", [])}

    def rollen_wahl(aktuell, mit_chef):
        o = f'<option value="0">{T("verbund.keine_rolle")}</option>'
        o += "".join(f'<option value="{e(i)}"{" selected" if str(aktuell) == i else ""}>{e(n)}</option>' for i, n in rollen.items())
        if mit_chef:
            o += f'<option value="chef"{" selected" if aktuell == "chef" else ""}>{T("rolle.chef")}</option>'
        return f'<select name="rolle">{o}</select>'
    teile = [f'<h4>{T("verbund.konten_titel")}</h4><p class="klein">{T("verbund.konten_text")}</p>']
    a = k.get("anfrage")
    if a:
        teile.append(f"""<div class="karte" style="border-color:#7cb342"><p>📱 {T("verbund.anfrage", geraet=e(str(a.get("geraet") or "")),
konto=e(str(a.get("konto") or a.get("geraet") or "")), code=e(str(a.get("code") or "")))}</p>
<form method="post" action="/verbund"><input type="hidden" name="code" value="{e(str(a.get("code") or ""))}">
{rollen_wahl(0, False)} <button name="aktion" value="geraet_freigeben">{T("verbund.freigeben")}</button>
<button name="aktion" value="geraet_ablehnen">{T("verbund.ablehnen")}</button></form></div>""")
    zeilen = []
    for konto in k.get("konten", []):
        name = str(konto.get("name") or "")
        geraete = ", ".join(e(str(g.get("name") or "")) + f' <button form="gw-{e(str(g.get("id")))}" class="klein-knopf gefahr" title="{T("verbund.geraet_entfernen")}">✕</button>'
                            for g in konto.get("geraete", []))
        formulare = "".join(f'<form id="gw-{e(str(g.get("id")))}" method="post" action="/verbund"><input type="hidden" name="aktion" '
                            f'value="geraet_weg"><input type="hidden" name="id" value="{e(str(g.get("id")))}"></form>'
                            for g in konto.get("geraete", []))
        zeilen.append(f"""<tr><td><b>{e(name)}</b>{formulare}</td><td><form method="post" action="/verbund">
<input type="hidden" name="name" value="{e(name)}">{rollen_wahl(konto.get("rolle"), ist_chef())}
<button name="aktion" value="konto_rolle">{T("knopf.speichern")}</button>
<button name="aktion" value="konto_weg" class="gefahr">{T("verbund.loeschen")}</button></form></td><td class="klein">{geraete or "–"}</td></tr>""")
    if zeilen:
        teile.append(f'<div style="overflow-x:auto"><table class="links"><tr><th>{T("verbund.konto")}</th><th>{T("verbund.rolle")}</th>'
                     f'<th>{T("verbund.geraete")}</th></tr>{"".join(zeilen)}</table></div>')
    elif not a:
        teile.append(f'<p class="klein">{T("verbund.keine_konten")}</p>')
    return "".join(teile)


def _verbund_post(a):
    try:
        antwort = (verbund_speichern(a.formular_alle), False)
    except (ValueError, OSError, http.client.HTTPException, KameraFehler, KameraHttpFehler) as e:
        antwort = (str(e), True)
    _aktuell.set(None)
    return seite_system(meldungen={"verbund": antwort})


route("POST", "/verbund", _verbund_post, "kameras")
einst_thema_anmelden("geraete", "verbund", "🔗", lambda: verbund_karte(*einst_meldung("verbund")), "kameras", nach="kamera_wlan")
NUR_ERWEITERT.add("verbund")
