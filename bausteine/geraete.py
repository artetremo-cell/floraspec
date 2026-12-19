# Baustein von FloraSpec: Gerätestatus – Diagnose der Kameras (ab floraspec-9), des FloraSpec-Rechners,
# der Steckdosen und der Displays.
# Kein eigenständiges Modul: floraspec.py lädt alle Bausteine der Reihe nach in einen gemeinsamen
# Namensraum (wie früher die eine große Datei). Reihenfolge und Übersicht: bausteine/README.md

# Seite /geraete: je Gerät ein Reiter. Die Kamera meldet über GET /diagnose Chiptemperatur (mit Spitze der letzten
# 24 h), WLAN (Stärke, Abbrüche, letzter Trenngrund), Laufzeit, Neustartgrund, freien Speicher, Fotospeicher, ihre
# Aufgabe und die letzten 20 Fehler (bleiben auf der Kamera über Neustarts erhalten). Den Strom schätzt FloraSpec aus
# dem, was an ist – oder ein INA219 an zwei freien Pins misst ihn. Ältere Firmware: nur, was /status hergibt.
# Die Seite zeigt sofort den zuletzt gemerkten Stand (diagnose.json je Kamera) und fragt die Kameras im
# Hintergrund neu ab (teil_nachladen) – eine Kamera, die nicht antwortet, hält die Seite nicht auf.
DIAGNOSE_FIRMWARE = 9
INA_PINS = (1, 14, 21, 41, 42, 47)          # frei und unkritisch auf der ESP32-S3-CAM (siehe diagnose.cpp)
FLORASPEC_START = time.time()
# geschätzte Stromaufnahme in mA bei 5 V (ESP32-S3 mit WLAN ohne Stromsparen, Kamera dauernd an)
STROM_TEILE = {"cpu": 45, "wlan": 95, "wlan_aus": 20, "psram": 15, "sd": 5}
STROM_SENSOR = {"OV2640": 50, "OV3660": 70, "OV5640": 110}
STROM_FOTO = 120                            # beim Foto kurz zusätzlich
NEUSTART_UNGEWOLLT = (4, 5, 6, 7, 9, 14, 15)
NEUSTART_TEXTE = (1, 2, 3, 4, 5, 6, 7, 8, 9, 11, 12, 14, 15)   # esp_reset_reason_t mit eigenem Text
GERAET_AUFGABEN = ("grow", "frei", "tracker")
FEHLER_CODES = ("neustart", "passwort_falsch", "foto_fehler", "speicher_fehlt", "speicher_voll", "speichern_fehler",
                "verbund", "ota", "kamera_start", "wlan_start", "wlan_neustart", "server_start",
                "werkreset", "werkreset_wlan", "einrichtung", "schluessel")
WLAN_GRUENDE = (2, 3, 4, 8, 15, 200, 201, 202, 203, 204, 205)


def diagnose_gemerkt(kam):
    return json_lesen(KAMERA_ORDNER / kam.id / "diagnose.json", {})


def diagnose_holen(kam):
    """Fragt die Kamera ab (floraspec-9: /diagnose, älter: /status) und merkt sich das Ergebnis. → (Daten, Fehlertext)"""
    cfg = mit_kamera(kam, lade_config)
    try:
        try:
            d = json.loads(kamera_anfrage(cfg, "/diagnose", 8))
            d["quelle"] = "diagnose"
        except KameraHttpFehler:                   # ältere Firmware kennt /diagnose nicht
            d = json.loads(kamera_anfrage(cfg, "/status", 8))
            d["quelle"] = "status"
        if not isinstance(d, dict):
            raise ValueError("keine Diagnose")
    except Exception as e:
        return diagnose_gemerkt(kam), str(e)[:200] or type(e).__name__
    d["zeit"] = datetime.now().isoformat(timespec="seconds")
    json_schreiben(KAMERA_ORDNER / kam.id / "diagnose.json", d)
    return d, ""


def strom_schaetzen(d):
    """(mA bei 5 V, Teile) aus dem, was auf der Kamera an ist – grob, ±30 %."""
    teile = [("cpu", STROM_TEILE["cpu"]), ("wlan", STROM_TEILE["wlan"] if d.get("wlan", 1) else STROM_TEILE["wlan_aus"]),
             ("kamera", STROM_SENSOR.get(str(d.get("sensor") or ""), 70))]
    if d.get("psram_gesamt") or d.get("psram_mb"):
        teile.append(("psram", STROM_TEILE["psram"]))
    if (d.get("speicher") or d.get("puffer")) == "sd":
        teile.append(("sd", STROM_TEILE["sd"]))
    return sum(m for _, m in teile), teile


def dauer_kurz(s):
    s = int(s or 0)
    t, s = divmod(s, 86400)
    h, s = divmod(s, 3600)
    m = s // 60
    return (f"{t} {T('geraet.tage')} {h} h" if t else f"{h} h {m} min" if h else f"{m} min")


def ampel(stufe):
    return {0: "🟢", 1: "🟡", 2: "🔴"}.get(stufe, "⚪")


def temp_stufe(t):
    return None if t is None else 0 if t < 60 else 1 if t < 75 else 2


def rssi_text(r):
    guete = (T("kamerainfo.wlan_sehr_gut") if r >= -55 else T("kamerainfo.wlan_gut") if r >= -67
             else T("kamerainfo.wlan_maessig") if r >= -75 else T("kamerainfo.wlan_schwach"))
    return guete, (0 if r >= -67 else 1 if r >= -75 else 2)


def neustart_text(grund):
    if grund is None:
        return "?"
    return T(f"geraet.reset.{grund}") if grund in NEUSTART_TEXTE else T("geraet.code", code=grund)


def fehler_text(f):
    code, detail = str(f.get("code") or ""), str(f.get("detail") or "")
    if code == "neustart" and detail.lstrip("-").isdigit():
        detail = neustart_text(int(detail))
    if code in FEHLER_CODES:
        return T(f"geraet.f.{code}", detail=html.escape(detail))
    return html.escape(code + (f" ({detail})" if detail else ""))


def zeile(titel, wert, stufe=None, hinweis=""):
    a = ampel(stufe) + " " if stufe is not None else ""
    h = f'<div class="klein">{hinweis}</div>' if hinweis else ""
    return f'<tr><th style="text-align:left;font-weight:600;vertical-align:top">{titel}</th><td style="text-align:left">{a}{wert}{h}</td></tr>'


def tabelle(zeilen):
    return f'<div style="overflow-x:auto"><table class="geraet-tabelle">{"".join(zeilen)}</table></div>'


def kamera_diagnose_html(kam, d, fehler="", laeuft=False):
    """Inhalt des Reiters einer Kamera. Schickt sie Unsinn (Text statt Zahl), steht das in ihrer Karte – die Seite
    mit den anderen Geräten geht trotzdem."""
    try:
        return _kamera_diagnose_html(kam, d, fehler, laeuft)
    except (TypeError, ValueError, KeyError, AttributeError, OverflowError) as e:
        return _kamera_diagnose_html(kam, {}, fehler or f"{type(e).__name__}: {e}"[:200], laeuft)


def _kamera_diagnose_html(kam, d, fehler="", laeuft=False):
    e = html.escape
    cfg = mit_kamera(kam, lade_config)
    kopf = (f'<h3 style="margin-top:0">{kamera_symbol(kam)} {e(cfg["name"])}'
            f' <button type="button" class="klein-knopf" onclick="floraspecTeil(\'geraet-{e(kam.id)}\',\'/geraete?holen={e(kam.id)}\',0)">'
            f'🔄 {T("geraet.aktualisieren")}</button></h3>')
    teile = [kopf]
    if laeuft:
        teile.append(f'<p class="klein">⏳ {T("geraet.fragt_ab")}</p>')
    if fehler:
        teile.append(f'<p class="minus"><b>⚠ {T("geraet.nicht_erreichbar", fehler=e(fehler))}</b></p>')
    if not d:
        teile.append(f'<p>{T("geraet.noch_nichts")}</p>')
        return "".join(teile)
    teile.append(f'<p class="klein">{T("geraet.stand", zeit=e(datum_zeit_kurz(d.get("zeit"))))}</p>')
    alt = d.get("quelle") != "diagnose"
    if alt:
        teile.append(f'<p>ℹ️ {T("geraet.alte_firmware", firmware=e(str(d.get("firmware") or "?")))} '
                     f'<a href="{kam.basis}/einstellungen#firmware">{T("kfw.hinweis_link")}</a></p>')
    # Allgemein
    z = []
    aufgabe = T("geraet.aufgabe_" + ("tracker" if tracker_an(cfg) else "frei" if cfg.get("modus") == "frei" else "grow"))
    rolle = {1: T("geraet.rolle_server"), 2: T("geraet.rolle_client")}.get(int(d.get("verbund") or 0))
    eigen = []
    if rolle:
        eigen.append(rolle)
    if d.get("immer"):
        eigen.append(T("geraet.immer"))
    elif d.get("plan_an"):
        eigen.append(T("geraet.plan_an", min=int(d.get("intervall") or 0)))
    if d.get("selbst"):
        eigen.append("<b>" + T("geraet.selbst") + "</b>")
    z.append(zeile(T("geraet.aufgabe"), e(aufgabe) + (" · " + " · ".join(eigen) if eigen else "")))
    z.append(zeile(T("geraet.firmware"), e(str(d.get("firmware") or "?"))
                   + (f' <span class="klein">({T("kfw.hinweis", alt=e(str(d.get("firmware"))), neu=e(firmware_mitgeliefert()))})</span>'
                      if firmware_veraltet(d.get("firmware")) else ""),
                   1 if firmware_veraltet(d.get("firmware")) else 0))
    ble = str(mit_kamera(kam, kamera_info).get("ble_code") or "")
    if re.fullmatch(r"[a-z0-9]{10}", ble):     # ab floraspec-16: Code für die Bluetooth-Einrichtung nach dem Werksreset
        z.append(zeile(T("geraet.ble_code"), f'<details style="display:inline"><summary>{T("geraet.ble_zeigen")}</summary>'
                                             f'<code style="font-size:1.1em">{e(ble)}</code></details>',
                       hinweis=T("geraet.ble_hinweis")))
    chip = " · ".join(str(x) for x in (d.get("chip"), f'{d["mhz"]} MHz' if d.get("mhz") else "",
                                       f'{d["kerne"]} {T("geraet.kerne")}' if d.get("kerne") else "",
                                       d.get("sensor")) if x)
    z.append(zeile(T("geraet.chip"), e(chip)))
    if "uptime_s" in d:
        grund = d.get("reset_grund")
        z.append(zeile(T("geraet.laufzeit"), dauer_kurz(d["uptime_s"])
                       + (f' · {T("geraet.start_nr", nr=int(d["boot"]))}' if d.get("boot") else ""),
                       hinweis=T("geraet.letzter_neustart", grund=e(neustart_text(grund)))))
        if grund in NEUSTART_UNGEWOLLT:
            z[-1] = zeile(T("geraet.laufzeit"), dauer_kurz(d["uptime_s"]), 2,
                          T("geraet.letzter_neustart", grund=e(neustart_text(grund))))
    if not alt:
        t, t24, ts = d.get("temp"), d.get("temp_max_24h"), d.get("temp_max_start")
        if t is not None:
            z.append(zeile(T("geraet.temp"), f"{t:.1f} °C", temp_stufe(t),
                           T("geraet.temp_spitze", h24="–" if t24 is None else f"{t24:.1f} °C",
                             start="–" if ts is None else f"{ts:.1f} °C") + " · " + T("geraet.temp_hinweis")))
    teile.append(f'<h4>{T("geraet.allgemein")}</h4>' + tabelle(z))
    # WLAN
    z = []
    if "rssi" in d:
        guete, stufe = rssi_text(int(d["rssi"]))
        z.append(zeile(T("geraet.wlan_staerke"), f'{e(guete)} ({int(d["rssi"])} dBm)'
                       + (f' · {T("geraet.kanal", kanal=int(d["kanal"]))}' if d.get("kanal") else ""), stufe))
    if not alt:
        ab, ab_ges = int(d.get("wlan_abbrueche") or 0), int(d.get("wlan_abbrueche_gesamt") or 0)
        grund = d.get("wlan_letzter_grund")
        gtext = (T(f"geraet.wlan_grund.{grund}") if grund in WLAN_GRUENDE else T("geraet.code", code=grund)) if grund else ""
        z.append(zeile(T("geraet.wlan_abbrueche"), T("geraet.abbrueche", start=ab, gesamt=ab_ges),
                       0 if ab == 0 else 1 if ab < 5 else 2,
                       (T("geraet.wlan_letzter", grund=e(gtext)) + " · " if gtext else "")
                       + T("geraet.wlan_verbunden", dauer=dauer_kurz(d.get("wlan_verbunden_s")))))
    if z:
        teile.append(f'<h4>{T("geraet.wlan")}</h4>' + tabelle(z))
    # Speicher
    z = []
    if not alt:
        hf, hm = int(d.get("heap_frei") or 0), int(d.get("heap_min") or 0)
        z.append(zeile(T("geraet.ram"), T("geraet.ram_wert", frei=platz_text(hf), min=platz_text(hm),
                                           block=platz_text(int(d.get("heap_block") or 0))),
                       0 if hm >= 40000 else 1 if hm >= 15000 else 2))
        if d.get("psram_gesamt"):
            z.append(zeile("PSRAM", T("geraet.psram_wert", frei=platz_text(int(d["psram_frei"])),
                                       gesamt=platz_text(int(d["psram_gesamt"])))))
        art = d.get("speicher") or "keiner"
        ges, frei = int(d.get("speicher_gesamt") or 0), int(d.get("speicher_frei") or 0)
        if art == "keiner":
            z.append(zeile(T("geraet.fotospeicher"), T("geraet.speicher_keiner"), 1))
        else:
            name = T("geraet.speicher_sd", typ=e(str(d.get("sd_typ") or ""))) if art == "sd" else T("geraet.speicher_intern")
            anteil = frei / ges if ges else 0
            z.append(zeile(T("geraet.fotospeicher"), f'{name} · {T("geraet.frei_von", frei=platz_text(frei), gesamt=platz_text(ges))}'
                           + (f' · <b>{T("geraet.voll")}</b>' if d.get("voll") else ""),
                           2 if d.get("voll") else 1 if anteil < 0.1 else 0,
                           T("geraet.fotos_seit_start", n=int(d.get("fotos_seit_start") or 0))
                           + (" · " + T("geraet.verbund_zahlen", gesendet=int(d.get("v_gesendet") or 0),
                                        fehler=int(d.get("v_fehler") or 0), empfangen=int(d.get("v_empfangen") or 0))
                              if d.get("verbund") else "")))
    elif d.get("puffer"):
        z.append(zeile(T("geraet.fotospeicher"), e(str(d["puffer"]))))
    if z:
        teile.append(f'<h4>{T("geraet.speicher")}</h4>' + tabelle(z))
    # Strom
    ina = d.get("ina") or {}
    if ina.get("ok"):
        wert = T("geraet.strom_gemessen", ma=f'{ina["strom_ma"]:.0f}', v=f'{ina["spannung_mv"] / 1000:.2f}',
                 w=f'{ina["leistung_mw"] / 1000:.2f}')
        z = [zeile(T("geraet.stromaufnahme"), wert, hinweis=T("geraet.ina_quelle", sda=int(ina["sda"]), scl=int(ina["scl"]),
                                                      adr=f'0x{int(ina["adr"]):02X}')
                                                  + (" · " + T("geraet.ina_ueberlauf") if ina.get("ueberlauf") else ""))]
    else:
        ma, st = strom_schaetzen(d)
        w = ma * 5 / 1000
        z = [zeile(T("geraet.stromaufnahme"), T("geraet.strom_geschaetzt", ma=ma, w=f"{w:.1f}", wh=f"{w * 24:.0f}"),
                   hinweis=T("geraet.strom_teile", teile=", ".join(f'{T("geraet.teil_" + n)} {m}' for n, m in st),
                             foto=STROM_FOTO)
                   + (" " + T("geraet.strom_ina_hinweis") if not alt and darf_pfad("POST", "/geraete/ina") else "")
                   + (" · " + T("geraet.ina_fehlt", sda=int(ina["sda"]), scl=int(ina["scl"])) if ina else ""))]
    teile.append(f'<h4>{T("geraet.strom")}</h4>' + tabelle(z))
    # Fehler
    if not alt:
        liste = d.get("fehler") or []
        if liste:
            zeilen = ""
            for f in liste:
                wann = (datetime.fromtimestamp(f["zeit"]).strftime("%Y-%m-%d %H:%M") if f.get("zeit")
                        else T("geraet.ohne_uhr", dauer=dauer_kurz(f.get("up"))))
                zeilen += (f'<tr><td style="white-space:nowrap">{e(wann)}</td><td>{int(f.get("boot") or 0)}</td>'
                           f'<td style="text-align:left">{fehler_text(f)}</td><td>{int(f.get("anzahl") or 1)}×</td></tr>')
            leeren = ""
            if darf_pfad("POST", "/geraete/leeren"):
                frage = json.dumps(T("geraet.leeren_frage"))
                leeren = (f'<form method="post" action="/geraete/leeren" onsubmit="return confirm({e(frage)})">'
                          f'<input type="hidden" name="kamera" value="{e(kam.id)}">'
                          f'<button class="klein-knopf">🧹 {T("geraet.leeren")}</button></form>')
            teile.append(f'<h4>{T("geraet.fehler_titel", n=len(liste))}</h4>'
                         f'<div style="overflow-x:auto"><table><tr><th>{T("geraet.wann")}</th><th>{T("geraet.start")}</th>'
                         f'<th style="text-align:left">{T("geraet.was")}</th><th></th></tr>{zeilen}</table></div>{leeren}')
        else:
            teile.append(f'<h4>{T("geraet.fehler_titel", n=0)}</h4><p>✅ {T("geraet.keine_fehler")}</p>')
        teile.append(ina_formular(kam, ina))
    return "".join(teile)


def ina_formular(kam, ina):
    if not darf_pfad("POST", "/geraete/ina"):
        return ""
    e = html.escape
    an = int(ina.get("sda", -1)) if ina else -1

    def auswahl(name, wert):
        return (f'<select name="{name}"><option value="-1">–</option>'
                + "".join(f'<option value="{p}"{" selected" if p == wert else ""}>GPIO {p}</option>' for p in INA_PINS)
                + "</select>")
    return f"""<details style="margin-top:14px"{" open" if ina else ""}><summary><b>🔌 {T("geraet.ina_titel")}</b></summary>
<p class="klein">{T("geraet.ina_text", pins=", ".join(str(p) for p in INA_PINS))}</p>
<form method="post" action="/geraete/ina" autocomplete="off"><input type="hidden" name="kamera" value="{e(kam.id)}">
<div class="geraet-zeile"><label>SDA {auswahl("sda", an)}</label> <label>SCL {auswahl("scl", int(ina.get("scl", -1)) if ina else -1)}</label>
<label>{T("geraet.ina_shunt")} <input type="number" name="mohm" min="1" max="10000" value="{int(ina.get("shunt_mohm", 100)) if ina else 100}" style="width:90px"> mΩ</label></div>
<p><button>💾 {T("knopf.speichern")}</button> <span class="klein">{T("geraet.ina_aus")}</span></p></form></details>"""


def ina_speichern(form):
    def zahl(k, std):
        try:
            return int((form.get(k) or [str(std)])[0])
        except ValueError:
            raise ValueError(T("geraet.ina_ungueltig")) from None
    kam = KAMERAS.get((form.get("kamera") or [""])[0])
    if not kam:
        raise ValueError(T("http.kamera_unbekannt"))
    sda, scl, mohm = zahl("sda", -1), zahl("scl", -1), zahl("mohm", 100)
    if sda == -1 or scl == -1:
        sda = scl = -1
    elif sda not in INA_PINS or scl not in INA_PINS or sda == scl or not 1 <= mohm <= 10000:
        raise ValueError(T("geraet.ina_ungueltig"))
    cfg = mit_kamera(kam, lade_config)
    if firmware_nr(mit_kamera(kam, kamera_info).get("firmware")) < DIAGNOSE_FIRMWARE:
        raise ValueError(T("geraet.alte_firmware", firmware=mit_kamera(kam, kamera_info).get("firmware") or "?"))
    try:
        antwort = json.loads(kamera_anfrage(cfg, f"/diagnose/ina?sda={sda}&scl={scl}&mohm={mohm}", 10))
    except Exception as e:
        raise ValueError(T("geraet.nicht_erreichbar", fehler=str(e)[:200])) from None
    melde(f"INA219 an {kam.id}: SDA {sda}, SCL {scl}, Adresse {antwort.get('adr')}")
    if sda == -1:
        return kam, T("geraet.ina_ist_aus")
    if not antwort.get("adr"):
        return kam, T("geraet.ina_nicht_gefunden", sda=sda, scl=scl)
    return kam, T("geraet.ina_gefunden", adr=f'0x{int(antwort["adr"]):02X}')


def fehler_leeren(form):
    kam = KAMERAS.get((form.get("kamera") or [""])[0])
    if not kam:
        raise ValueError(T("http.kamera_unbekannt"))
    try:
        kamera_anfrage(mit_kamera(kam, lade_config), "/diagnose/leeren", 10)
    except Exception as e:
        raise ValueError(T("geraet.nicht_erreichbar", fehler=str(e)[:200])) from None
    melde(f"Fehlerliste der Kamera {kam.id} geleert")
    return kam, T("geraet.geleert")


# ------------------------------------------------------------------ FloraSpec-Rechner

def floraspec_diagnose():
    """Kennzahlen des Rechners, auf dem FloraSpec läuft (Linux, Windows, Raspberry Pi)."""
    d = {"version": floraspec_version() or "?", "python": platform.python_version(), "system": platform.platform(terse=True),
         "laufzeit": time.time() - FLORASPEC_START, "faeden": threading.active_count(), "kameras": len(KAMERAS)}
    try:
        statm = Path("/proc/self/statm").read_text().split()
        d["ram"] = int(statm[1]) * os.sysconf("SC_PAGE_SIZE")
    except (OSError, ValueError, AttributeError, IndexError):
        pass
    try:
        d["last"] = os.getloadavg()
        d["kerne"] = os.cpu_count()
    except (OSError, AttributeError):
        pass
    try:
        u = shutil.disk_usage(DATEN)
        d["platte_frei"], d["platte_gesamt"] = u.free, u.total
    except OSError:
        pass
    temps = []
    for zone in sorted(Path("/sys/class/thermal").glob("thermal_zone*")) if os.name != "nt" else []:
        try:
            temps.append(int((zone / "temp").read_text()) / 1000)
        except (OSError, ValueError):
            pass
    if temps:
        d["temp"] = max(temps)
    # letzte Fehler aus dem FloraSpec-Protokoll
    fehler = []
    try:
        with open(GLOBAL_LOGDATEI, "rb") as f:
            f.seek(0, 2)
            f.seek(max(0, f.tell() - 200_000))
            zeilen = f.read().decode("utf-8", "replace").splitlines()[1:]
        muster = re.compile(r"fehlgeschlagen|fehler|kaputt|traceback|nicht erreichbar|exception", re.I)
        fehler = [z for z in zeilen if muster.search(z)][-20:][::-1]
    except OSError:
        pass
    d["fehler"] = fehler
    return d


def floraspec_diagnose_html():
    e = html.escape
    d = floraspec_diagnose()
    z = [zeile(T("geraet.version"), e(d["version"])), zeile("Python", e(d["python"])), zeile(T("geraet.system"), e(d["system"])),
         zeile(T("geraet.laufzeit"), dauer_kurz(d["laufzeit"])),
         zeile(T("geraet.kameras"), str(d["kameras"]) + f' · {T("geraet.faeden", n=d["faeden"])}')]
    if "ram" in d:
        z.append(zeile(T("geraet.ram_floraspec"), platz_text(d["ram"])))
    if "last" in d:
        last = d["last"][0] / max(1, d.get("kerne") or 1)
        z.append(zeile(T("geraet.last"), " / ".join(f"{x:.2f}" for x in d["last"]) + f' ({d.get("kerne")} {T("geraet.kerne")})',
                       0 if last < 0.7 else 1 if last < 1.5 else 2))
    if "temp" in d:
        z.append(zeile(T("geraet.temp_rechner"), f'{d["temp"]:.1f} °C', 0 if d["temp"] < 70 else 1 if d["temp"] < 80 else 2))
    if "platte_frei" in d:
        anteil = d["platte_frei"] / d["platte_gesamt"] if d["platte_gesamt"] else 1
        z.append(zeile(T("geraet.platte"), T("geraet.frei_von", frei=platz_text(d["platte_frei"]), gesamt=platz_text(d["platte_gesamt"])),
                       0 if anteil >= 0.1 else 1 if anteil >= 0.03 else 2))
    if d["fehler"]:
        fehler = "".join(f"<li><code>{e(x[:240])}</code></li>" for x in d["fehler"])
        ende = f'<h4>{T("geraet.floraspec_fehler", n=len(d["fehler"]))}</h4><ul class="klein" style="padding-left:18px">{fehler}</ul>'
    else:
        ende = f'<h4>{T("geraet.floraspec_fehler", n=0)}</h4><p>✅ {T("geraet.keine_fehler")}</p>'
    return f'<h3 style="margin-top:0">💻 {T("geraet.floraspec")}</h3>{tabelle(z)}{ende}'


# ------------------------------------------------------------------ Steckdosen und Displays
# Keine eigene Abfrage: die Steckdosen-Schleife (alle STECKDOSEN_TAKT s) und die Display-Schleife (DISPLAY_TAKT)
# halten ihren Zustand ohnehin im Speicher – der Reiter zeigt ihn nur an.

def _vor_text(ts):
    return T("geraet.vor", dauer=dauer_kurz(max(0, time.time() - ts))) if ts else "–"


def seite_geraete(holen="", meldung="", fehler=False, zeige=""):
    """holen: diese Kamera jetzt live abfragen (Hintergrund-Abruf der Seite), sonst gemerkter Stand + Nachladen."""
    e = html.escape
    reiter, inhalt, skripte = [], "", ""
    if darf("system"):
        reiter.append(("floraspec", "💻 " + T("geraet.floraspec")))
        inhalt += f'<div class="karte" data-geraet="floraspec">{floraspec_diagnose_html()}</div>'
    if darf("kameras"):
        for kam in KAMERAS.values():
            reiter.append((kam.id, f"{kamera_symbol(kam)} {e(kamera_name(kam))}"))
            if holen == kam.id:
                d, f = diagnose_holen(kam)
                inneres, laeuft = kamera_diagnose_html(kam, d, f), False
            else:
                inneres, laeuft = kamera_diagnose_html(kam, diagnose_gemerkt(kam), laeuft=not holen), not holen
                if laeuft:
                    skripte += teil_nachladen(f"geraet-{kam.id}", f"/geraete?holen={kam.id}", 50)
            inhalt += (f'<div data-geraet="{e(kam.id)}"><div class="karte" id="geraet-{e(kam.id)}" '
                       f'data-laeuft="{1 if laeuft else 0}">{inneres}</div></div>')
    for rid, titel, html_ in geraete_liste():       # angemeldete Gerätetypen (Steckdosen, Displays, Module)
        reiter.append((rid, titel))
        inhalt += f'<div class="karte" data-geraet="{e(rid)}">{html_}</div>'
    if not reiter:
        inhalt = f'<div class="karte"><p>{T("geraet.keine")}</p></div>'
    knoepfe = "".join(f'<a class="reiter-knopf" href="#{e(r)}" data-reiter="{e(r)}">{t}</a>' for r, t in reiter)
    meldung = f'<div class="karte meldung-karte"><b class="{"minus" if fehler else "plus"}">{e(meldung)}</b></div>' if meldung else ""
    kopf = (f'<div class="karte reiter-kopf"><h2 style="margin:0 0 10px">🩺 {T("geraet.titel")}{hilfe_knopf("geraete")}</h2>'
            f'<p class="klein" style="margin-top:0">{T("geraet.text")}</p><div class="reiter-leiste">{knoepfe}</div></div>')
    skript = f"""<script>(function(){{
var ids={js_wert([r for r, _ in reiter])},start={js_wert(zeige)};
function zeigen(){{var h=decodeURIComponent(location.hash.slice(1))||start;if(ids.indexOf(h)<0)h=ids[0];
document.querySelectorAll("[data-reiter]").forEach(function(x){{x.classList.toggle("aktiv",x.dataset.reiter===h)}});
document.querySelectorAll("[data-geraet]").forEach(function(x){{x.hidden=x.dataset.geraet!==h}})}}
addEventListener("hashchange",zeigen);zeigen()}})()</script>"""
    return seite(T("geraet.titel"), kopf + meldung + inhalt + skript + skripte, hinweise=False, aktiv="geraete")


# Adressen (bausteine/einhaengen.py)
route("GET", "/geraete", lambda a: seite_geraete(a.query.get("holen", "")), ("kameras", "system"))


# Gerätetypen (bausteine/einhaengen.py) – Reiter-ids „st-…“ wie bisher (Displays: Modul display, „dsp-…“) (Links von anderen Seiten)
