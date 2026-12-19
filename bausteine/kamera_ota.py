# Baustein von FloraSpec: Kamera-Firmware über WLAN aktualisieren.
# Kein eigenständiges Modul: floraspec.py lädt alle Bausteine der Reihe nach in einen gemeinsamen
# Namensraum (wie früher die eine große Datei). Reihenfolge und Übersicht: bausteine/README.md

# FloraSpec bringt die Kamera-Firmware mit (firmware/bin/esp32s3-cam, kommt mit jedem FloraSpec-Update). Ist sie neuer als
# die auf der Kamera, kann man sie per Knopf über WLAN aufspielen: POST /ota mit SHA-256, die Kamera prüft, startet
# neu und meldet sich mit der neuen Version. Name, WLAN, Schlüssel und gespeicherte Fotos bleiben erhalten.
OTA_FIRMWARE = 7                        # ab dieser Version kann die Kamera per WLAN aktualisiert werden
OTA_WARTEN_S = 150                      # so lange auf die neu gestartete Kamera warten
KAMERA_UPDATE = {}                      # Kamera-ID → {"laeuft", "schritt", "fehler", "ergebnis"}


def firmware_mitgeliefert():
    return str(firmware_info().get("version") or "")


def firmware_veraltet(fw):
    """True, wenn die mitgelieferte Firmware neuer ist als fw (nur FloraSpec-Firmware, sonst False)."""
    return bool(firmware_nr(fw)) and firmware_nr(firmware_mitgeliefert()) > firmware_nr(fw)


def kameras_firmware():
    """[(ID, Name, Firmware)] aller Kameras – aus dem zuletzt gemerkten /status."""
    erg = []
    for e in lade_gesamt().get("kameras", []):
        info = json_lesen(KAMERA_ORDNER / e["id"] / "kamera_info.json", {})
        erg.append((e["id"], e.get("name") or e["id"], str(info.get("firmware") or "")))
    return erg


def kamera_update_lauf(kid):
    z = KAMERA_UPDATE[kid]
    try:
        cfg = lade_config()
        neu = firmware_mitgeliefert()
        daten = (FIRMWARE_ORDNER / "firmware.bin").read_bytes()
        pruefsumme = hashlib.sha256(daten).hexdigest()
        alt = kamera_info().get("firmware") or "?"
        with P().foto_sperre:                   # keine Fotos, solange die Kamera neue Firmware bekommt
            z["schritt"] = T("kfw.senden", groesse=platz_text(len(daten)))
            melde(f"Kamera-Firmware wird aktualisiert: {alt} → {neu}")
            kamera_anfrage(cfg, "/ota", 300, methode="POST", daten=daten,
                           kopf={"X-FloraSpec-Sha256": pruefsumme, "X-Planty-Sha256": pruefsumme,  # ALT_PLANTY: alte Firmware
                                 # ab floraspec-16 Pflicht: Signatur des Releases (aus firmware.json)
                                 "X-FloraSpec-Signatur": str(firmware_info().get("signatur") or ""),
                                 "Content-Type": "application/octet-stream"})
            z["schritt"] = T("kfw.neustart")
            time.sleep(8)
            ende, status = time.time() + OTA_WARTEN_S, None
            while time.time() < ende:
                try:
                    status = json.loads(kamera_anfrage(cfg, "/status", 5))
                    break
                except KameraFehler:
                    raise
                except Exception:
                    time.sleep(3)
            if status is None:
                raise OSError(T("kfw.nicht_zurueck", s=OTA_WARTEN_S))
            neustart_pruefen(status)
            kamera_info_merken(status)
        if status.get("firmware") != neu:
            raise OSError(T("kfw.version_falsch", ist=status.get("firmware") or "?", soll=neu))
        melde(f"Kamera-Firmware aktualisiert: jetzt {neu}")
        z["ergebnis"] = T("kfw.fertig", version=neu)
        P().puffer_wecken.set()
    except Exception as e:
        melde(f"Kamera-Firmware-Update fehlgeschlagen: {e}")
        z["fehler"] = str(e)[:300]
    finally:
        z["laeuft"] = False


def kamera_update_starten(form, ip):
    login_bestaetigen(ip, (form.get("login_passwort") or [""])[0])
    kid = P().id
    if KAMERA_UPDATE.get(kid, {}).get("laeuft"):
        raise ValueError(T("kfw.laeuft_schon"))
    fw = kamera_info().get("firmware")
    if firmware_nr(fw) < OTA_FIRMWARE:
        raise ValueError(T("kfw.nur_usb", firmware=fw or "?"))
    if not firmware_veraltet(fw):
        raise ValueError(T("kfw.aktuell", version=fw))
    KAMERA_UPDATE[kid] = {"laeuft": True, "schritt": T("kfw.start"), "fehler": "", "ergebnis": ""}
    threading.Thread(target=contextvars.copy_context().run, args=(kamera_update_lauf, kid), daemon=True,
                     name=f"kamera-update-{kid}").start()


def kamera_update_karte(meldung="", fehler=False):
    e = html.escape
    fw = kamera_info().get("firmware") or ""
    neu = firmware_mitgeliefert()
    z = KAMERA_UPDATE.get(P().id, {})
    meldung = f'<p class="{"minus" if fehler else "plus"}"><b>{e(meldung)}</b></p>' if meldung else ""
    if z.get("fehler"):
        meldung += f'<p class="minus"><b>{T("kfw.fehler", fehler=e(z["fehler"]))}</b></p>'
    elif z.get("ergebnis"):
        meldung += f'<p class="plus"><b>✅ {e(z["ergebnis"])}</b></p>'
    stand = f'<p>{T("kfw.stand", kamera=e(fw or "?"), neu=e(neu or "?"))}</p>'
    if z.get("laeuft"):
        teil = (f'<p><b>⏳ {e(z.get("schritt", ""))}</b></p><p class="klein">{T("kfw.nicht_ausstecken")}</p>'
                + teil_nachladen("kamera-firmware", f"{P().basis}/einstellungen", 3000))
    elif not fw:
        teil = f'<p>{T("kfw.unbekannt")}</p>'
    elif firmware_nr(fw) < OTA_FIRMWARE:
        teil = (f'<p>{T("kfw.nur_usb", firmware=e(fw))}</p>'
                + (f'<p><a href="/usb?kamera={e(P().id)}"><button type="button">🔌 {T("usb.knopf")}</button></a></p>'
                   if modul_an("einbinden") else ""))
    elif firmware_veraltet(fw):
        frage = json.dumps(T("kfw.frage", alt=fw, neu=neu))
        teil = f"""<p>{T("kfw.text")}</p>
<form method="post" action="/kamera_update" autocomplete="off" onsubmit="return confirm({e(frage)})">
<label>{T("usb.login_passwort")}</label><input type="password" name="login_passwort" autocomplete="current-password" required>
<p><button>🔄 {T("kfw.knopf", alt=e(fw), neu=e(neu))}</button></p></form>"""
    else:
        teil = f'<p>✅ {T("kfw.aktuell", version=e(fw))}</p>'
    return (f'<div class="karte" id="kamera-firmware" data-laeuft="{1 if z.get("laeuft") else 0}">'
            f'<h3 style="margin-top:0">🔄 {T("kfw.titel")}</h3>{meldung}{stand}{teil}</div>')


def firmware_hinweis():
    """Kameraseiten (Recht „Kameras“): Hinweis, wenn FloraSpec neuere Kamera-Firmware mitbringt."""
    if not darf("kameras"):
        return ""
    fw = kamera_info().get("firmware") or ""
    if not firmware_veraltet(fw) or KAMERA_UPDATE.get(P().id, {}).get("laeuft"):
        return ""
    return (f'<div class="karte"><p>🔄 {T("kfw.hinweis", alt=html.escape(fw), neu=html.escape(firmware_mitgeliefert()))} '
            f'<a href="/einstellungen#firmware">{T("kfw.hinweis_link")}</a></p></div>')


def kamera_starten(pid, starten=True):
    kam = KAMERAS[pid] = Kamera(pid)
    if starten:
        kam.starten()
    return kam
