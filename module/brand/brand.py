# Kern-Modul „brand“ von FloraSpec: Rauch- und Flammenverdacht (Schleife je Kamera, Melden, Einstellung).
# Läuft wie ein Baustein im gemeinsamen Namensraum (module/README.md, „Kern-Module“); die Bildauswertung steckt in
# floraspec_kern/brand.py.

# Zusätzlich zum Rauchmelder, nie statt ihm: Alle BRAND_MINUTEN holt FloraSpec ein kleines Bild in der aktuellen
# (Livebild-)Auflösung – ohne die Auflösung umzuschalten – und vergleicht es mit den letzten unauffälligen Bildern.
#   Flammen: neue, sehr helle, warm gefärbte Flecken (rot/orange/gelb), die vorher nicht da waren.
#   Rauch:   das Bild wird plötzlich dunstig – viel weniger Kanten und Farbe bei ähnlicher Helligkeit.
# Jeder Verdacht wird mit einem zweiten Bild ein paar Sekunden später geprüft; Rauch muss zusätzlich bei der nächsten
# Prüfung noch da sein. Ist die Prüfung aus, holt FloraSpec dafür auch keine Bilder.
BRAND_MINUTEN = 2
BRAND_ABSTAND_S = float(os.environ.get("FLORASPEC_BRAND_SEKUNDEN") or BRAND_MINUTEN * 60)   # Tests: kürzer
BRAND_BESTAETIGEN_S = 4
BRAND_WIEDERHOLEN_MIN = 30          # bei anhaltendem Verdacht höchstens so oft erneut melden
NOTFALL_NACHRICHTEN.add("brand")    # geht an jeden verbundenen Telegram-Chat, egal was dort ausgewählt ist
STANDARD["brand_an"] = False        # je Kamera: alle 2 Min. prüfen (aus = keine Prüfbilder)


def brand_bild_holen(cfg):
    """Ein Bild in der aktuellen Auflösung – wartet nicht, wenn gerade ein Foto läuft (dann eben beim nächsten Mal)."""
    if not lade_config().get("brand_an"):
        return None
    if not P().foto_sperre.acquire(timeout=5):
        return None
    try:
        return kamera_anfrage(cfg, "/capture", 10)
    finally:
        P().foto_sperre.release()


def brand_melden(art, daten, kennzahlen):
    ordner = P().ordner / "brand"
    ordner.mkdir(parents=True, exist_ok=True)
    datei = ordner / datetime.now().strftime("%Y-%m-%d_%H-%M-%S.jpg")
    datei.write_bytes(daten)
    melde(f"BRANDVERDACHT ({art}): {kennzahlen}")
    warnen("brand", f"warnung.brand_{art}", foto_pfad=datei)


def brand_pruefen(kam, zustand):
    """Eine Prüfung. zustand (im Speicher je Kamera): referenz, rauch_vorher, gemeldet."""
    cfg = lade_config()
    daten = brand_bild_holen(cfg)
    if not daten:
        return
    m = brand_merkmale(daten)
    art, k = brand_vergleich(m, zustand["referenz"])
    if art:                                         # zweites Bild: hält der Verdacht?
        kam.wecker("brand").wait(BRAND_BESTAETIGEN_S)
        if not lade_config().get("brand_an"):       # inzwischen ausgeschaltet: kein weiteres Bild
            return
        daten2 = brand_bild_holen(cfg)
        if daten2:
            m2 = brand_merkmale(daten2)
            art2, k = brand_vergleich(m2, zustand["referenz"])
            if art2 == art:
                daten, m = daten2, m2
            else:
                art = None
        else:
            art = None
    if art == "rauch" and not zustand["rauch_vorher"]:
        zustand["rauch_vorher"] = True              # Rauch erst glauben, wenn er bei der nächsten Prüfung noch da ist
        melde(f"Rauchverdacht – wird in {BRAND_MINUTEN} Min. noch einmal geprüft ({k})")
        return
    if art:
        if time.time() - zustand["gemeldet"] >= BRAND_WIEDERHOLEN_MIN * 60:
            zustand["gemeldet"] = time.time()
            brand_melden(art, daten, k)
        return                                      # verdächtige Bilder nicht in die Referenz
    zustand["rauch_vorher"] = False
    if zustand["referenz"] and abs(m["hell"] / max(zustand["referenz"][-1]["hell"], 0.1) - 1) > 0.45:
        zustand["referenz"] = []                    # Licht an/aus: neu anfangen
    zustand["referenz"] = (zustand["referenz"] + [m])[-6:]


def brand_schleife(kam):
    """Eigener Faden je Kamera. Aus = keine Kamera-Anfragen, nur alle 30 s nachsehen, ob es eingeschaltet wurde."""
    _aktuell.set(kam)
    zustand = {"referenz": [], "rauch_vorher": False, "gemeldet": 0.0}
    while True:
        try:
            cfg = lade_config()
            if not cfg.get("brand_an") or pause_info() or not cfg.get("kamera_url"):
                zustand.update(referenz=[], rauch_vorher=False)
                kam.wecker("brand").wait(30)
                kam.wecker("brand").clear()
                continue
            beginn = time.time()
            try:
                brand_pruefen(kam, zustand)
            except KameraFehler:
                pass
            except (OSError, http.client.HTTPException, KameraHttpFehler):
                pass                                # Kamera gerade weg – dafür gibt es die eigene Warnung
            kam.wecker("brand").wait(max(1, BRAND_ABSTAND_S - (time.time() - beginn)))
            kam.wecker("brand").clear()
        except KameraEntfernt:
            return
        except Exception as e:
            melde(f"Rauch-/Flammenprüfung: {e!r}")
            time.sleep(60)


def brand_karte():
    meldung, fehler = einst_meldung(("brand", P().id))
    c = lade_config()
    meldung = f'<p class="{"minus" if fehler else "plus"}"><b>{html.escape(meldung)}</b></p>' if meldung else ""
    return f"""<div class="karte"><h3 style="margin-top:0">🔥 {T("brand.titel")}{hilfe_knopf("brand")}</h3>{meldung}
<p class="minus"><b>{T("brand.kein_ersatz")}</b></p><p>{T("brand.text", minuten=BRAND_MINUTEN)}</p>
<form method="post" action="/brand"><label><input type="checkbox" name="brand_an"{" checked" if c.get("brand_an") else ""}> {T("brand.an")}</label>
<p><button>{T("knopf.speichern")}</button></p></form></div>"""


def brand_post(a):
    cfg = lade_config()
    cfg["brand_an"] = "brand_an" in a.form
    speichere_config(cfg)
    P().wecker("brand").set()
    melde(f"Rauch-/Flammenprüfung {'an' if cfg['brand_an'] else 'aus'}")
    kid = P().id
    _aktuell.set(None)
    return seite_system(meldungen={("brand", kid): (T("brand.an_ok") if cfg["brand_an"] else T("brand.aus_ok"), False)})


kamera_faden_anmelden("brand", brand_schleife)
route("POST", "/brand", brand_post, "einstellungen", ebene="kamera")
einst_thema_anmelden("warnungen", "brand", "🔥", lambda: je_kamera_karten(brand_karte), "einstellungen", nach=("telegram", "warnungen"))
NUR_ERWEITERT.add("brand")
HILFE_THEMEN.append("brand")
sprachschluessel_anmelden(lambda: {f"warnung.brand_{a}.{x}" for a in ("flamme", "rauch") for x in ("titel", "text")})
