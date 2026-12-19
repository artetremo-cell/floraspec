# Baustein von FloraSpec: Ausreißer: nachmessen, dann glauben (Blattfläche und Klima).
# Kein eigenständiges Modul: floraspec.py lädt alle Bausteine der Reihe nach in einen gemeinsamen
# Namensraum (wie früher die eine große Datei). Reihenfolge und Übersicht: bausteine/README.md

NACHMESSEN_MIN = int(os.environ.get("FLORASPEC_NACHMESSEN_S") or 600) / 60   # Kontrollfoto/-messung nach einem Ausreißer
AUSREISSER_GRENZE = 0.25                # ohne Sprung-Warnung: ab so viel Abweichung nachmessen
AUSREISSER_MAX_STD = 2                  # so lange wartet ein Verdacht höchstens auf seine Kontrolle
KLIMA_SPRUNG = {"temp": 5.0, "rlf": 15.0}   # größere Sprünge von Messung zu Messung: erst nachmessen


def nachmessen_text():
    return f"{NACHMESSEN_MIN:g} Min." if NACHMESSEN_MIN >= 1 else f"{NACHMESSEN_MIN * 60:.0f} s"


def lade_ausreisser():
    return json_lesen(P().ordner / "ausreisser.json", {"liste": [], "offen": {}})


AUSREISSER_SPERRE = threading.Lock()    # Aufnahme-Faden und Nachmess-Timer schreiben dieselbe Datei


def ausreisser_merken(art, zeit, text_werte):
    """Atypischen Wert mit Zeitstempel vermerken (er fließt nicht in Tageswerte und Diagramme ein)."""
    with AUSREISSER_SPERRE:
        d = lade_ausreisser()
        d["liste"] = (d["liste"] + [{"art": art, "zeit": zeit, **text_werte}])[-200:]
        json_schreiben(P().ordner / "ausreisser.json", d)


def ausreisser_offen(art, wert=None, loeschen=False):
    with AUSREISSER_SPERRE:
        d = lade_ausreisser()
        if loeschen:
            d["offen"].pop(art, None)
        elif wert is not None:
            d["offen"][art] = wert
        else:
            return d["offen"].get(art)
        json_schreiben(P().ordner / "ausreisser.json", d)


def nachmessen_planen(kam, art):
    """In NACHMESSEN_MIN Minuten noch einmal messen: Foto (Blattfläche, Anzeige) bzw. Sensor abfragen."""
    def los():
        if kam.entfernt:
            return
        if art == "kamera" and not modul_an("sensoren"):
            return
        if art == "kamera":
            token = _aktuell.set(kam)
            try:
                cfg = lade_config()
                klima_aus_status(sensoren_anwenden(json.loads(kamera_anfrage(cfg, "/status", 10))), nachpruefen=True)
            except Exception as e:
                melde(f"Nachmessen (Sensor) nicht möglich: {e}")
            finally:
                _aktuell.reset(token)
        elif mit_kamera(kam, lade_config).get("modus") == "frei":
            # Freecam/Trackercam (liest die Anzeige): Geweckt plant ihr Aufnahme-Faden nur neu, ohne Foto –
            # das Kontrollfoto darum hier selbst machen (wie „Foto jetzt“)
            if not modul_an("freecam"):
                return
            token = _aktuell.set(kam)
            try:
                frei_foto()
            except Exception as e:
                melde(f"Nachmessen (Foto) nicht möglich: {e}")
            finally:
                _aktuell.reset(token)
        elif mit_kamera(kam, lambda: kamera_immer(lade_config())):
            # Kamera fotografiert selbst auf die SD-Karte: Geweckt holt der Aufnahme-Faden nur ab, ein Foto
            # außer der Reihe gäbe es nicht (Kontrollfoto fiel aus, erst das nächste Rasterfoto entschied).
            # Darum hier direkt fotografieren – wie „Foto jetzt“.
            token = _aktuell.set(kam)
            try:
                cfg = lade_config()
                if cfg["grow_laeuft"] and not pause_info():
                    eine_runde()
            except Exception as e:
                melde(f"Nachmessen (Foto) nicht möglich: {e}")
            finally:
                _aktuell.reset(token)
        else:
            kam.jetzt_foto.set()            # Aufnahme-Faden macht sofort ein Foto (auch für die Anzeige)
    t = threading.Timer(NACHMESSEN_MIN * 60, los)
    t.daemon = True
    t.start()


def flaeche_ausreisser_pruefen(cfg, messungen, neu, jetzt):
    """True = Prüfungen für dieses Foto abbrechen (Verdacht offen oder Foto als Ausreißer ausgeschlossen)."""
    grenze = cfg["sprung_warnung_prozent"] / 100
    pruef_grenze = grenze if grenze > 0 else AUSREISSER_GRENZE
    jetzt_wert = float(neu["flaeche_prozent"])
    offen = ausreisser_offen("flaeche")
    if offen:
        try:
            alt = jetzt - datetime.fromisoformat(offen["zeit"]) > timedelta(hours=AUSREISSER_MAX_STD)
        except (KeyError, ValueError):
            alt = True
        ausreisser_offen("flaeche", loeschen=True)
        if not alt and offen["zeit"] != neu["zeit"]:
            vorher, verdacht = offen["vorher"], offen["wert"]
            if vorher > 0 and abs(jetzt_wert / vorher - 1) <= pruef_grenze / 2 and \
                    abs(jetzt_wert - vorher) < abs(jetzt_wert - verdacht):
                # Kontrollfoto sieht aus wie vorher → das verdächtige Foto war ein Ausreißer
                foto_werten(offen["zeit"], False)
                ausreisser_merken("flaeche", offen["zeit"], {"wert": round(verdacht, 2), "vorher": round(vorher, 2),
                                                             "nachher": round(jetzt_wert, 2)})
                melde(f"Ausreißer: Foto {offen['zeit'][11:16]} ({verdacht:.2f} % statt ~{vorher:.2f} %) – "
                      f"Kontrollfoto zeigt {jetzt_wert:.2f} %, wird nicht gewertet")
                return False
            # bestätigt: der Sprung ist echt
            melde(f"Sprung bestätigt: Kontrollfoto zeigt {jetzt_wert:.2f} % (vorher ~{vorher:.2f} %)")
            if grenze > 0 and abs(jetzt_wert / vorher - 1) > grenze \
                    and not any(w["art"] == "sprung" for w in offene_warnungen()):
                warnen("sprung", "warn.sprung", {"prozent": f"{(jetzt_wert / vorher - 1) * 100:+.0f}",
                                                  "jetzt": f"{jetzt_wert:.2f}", "vorher": f"{vorher:.2f}"}, neu)
            return False
    # Hat FloraSpec die Belichtung nachgeregelt, verschiebt sich die Blattfläche etwas (Gelb, Ränder):
    # nur mit Fotos seit der Änderung vergleichen, sonst gälte das als Sprung.
    # Ebenso nach einem Beschnitt: weniger Blätter sind kein Sprung.
    seit = max(belichtung_geaendert_seit(), beschnitt_ende_letzter())
    vorige = [m for m in messungen[:-1] if m["zaehlt"] and m["position"] == neu["position"] and m["zeit"] >= seit
              and jetzt - datetime.fromisoformat(m["zeit"]) <= timedelta(hours=3)][-3:]
    if not vorige:
        return False
    vorher = statistics.median(float(m["flaeche_prozent"]) for m in vorige)
    if vorher > 0 and abs(jetzt_wert / vorher - 1) > pruef_grenze:
        ausreisser_offen("flaeche", {"zeit": neu["zeit"], "wert": jetzt_wert, "vorher": vorher})
        melde(f"Blattfläche springt von ~{vorher:.2f} % auf {jetzt_wert:.2f} % – Kontrollfoto in {nachmessen_text()}")
        nachmessen_planen(P(), "flaeche")
        return True
    return False


def klima_plausibel(werte, quelle, zeit, kam=None):
    """Automatische Klimawerte (Sensor, Anzeige): Fällt ein Wert aus dem Rahmen, wird er erst nach einer
    Kontrollmessung NACHMESSEN_MIN Minuten später geglaubt. Liefert die Liste der Werte zum Eintragen:
    [] (Verdacht offen), [werte] oder [verdacht, werte] (Sprung bestätigt)."""
    art = "klima_" + quelle
    offen = ausreisser_offen(art)
    nah = lambda a, b, teiler=1: all(abs(a[k] - b[k]) <= KLIMA_SPRUNG[k] / teiler for k in ("temp", "rlf"))
    haupt = sensor_haupt(lade_config()).get("klima") if quelle == "kamera" else None
    vorher = next((x for x in reversed(lade_klima()) if x.get("quelle") == quelle
                   and (quelle != "kamera" or ist_haupt_eintrag(x, haupt))), None)
    if vorher and zeit - datetime.fromisoformat(vorher["zeit"]) > timedelta(hours=3):
        vorher = None
    if offen:
        ausreisser_offen(art, loeschen=True)
        try:
            frisch = zeit - datetime.fromisoformat(offen["zeit"]) <= timedelta(hours=AUSREISSER_MAX_STD)
        except (KeyError, ValueError):
            frisch = False
        if frisch:
            if nah(werte, offen, 2):
                melde(f"Klimawert bestätigt ({werte['temp']:g} °C / {werte['rlf']:g} %)")
                return [offen, {**werte, "zeit": zeit.isoformat(timespec="seconds")}]
            if vorher and nah(werte, vorher):
                ausreisser_merken(art, offen["zeit"], {"temp": offen["temp"], "rlf": offen["rlf"],
                                                       "vorher": f'{vorher["temp"]:g} °C / {vorher["rlf"]:g} %',
                                                       "nachher": f'{werte["temp"]:g} °C / {werte["rlf"]:g} %'})
                melde(f"Ausreißer: {offen['temp']:g} °C / {offen['rlf']:g} % um {offen['zeit'][11:16]} – "
                      f"Kontrolle zeigt {werte['temp']:g} °C / {werte['rlf']:g} %, wird nicht eingetragen")
                return [{**werte, "zeit": zeit.isoformat(timespec="seconds")}]
    if vorher and not nah(werte, vorher):
        ausreisser_offen(art, {**werte, "zeit": zeit.isoformat(timespec="seconds")})
        melde(f"Klimawert {werte['temp']:g} °C / {werte['rlf']:g} % weicht stark ab – Kontrollmessung in {nachmessen_text()}")
        nachmessen_planen(kam or P(), quelle)
        return []
    return [{**werte, "zeit": zeit.isoformat(timespec="seconds")}]


def ausreisser_karte():
    """Übersicht: zuletzt verworfene Ausreißer (7 Tage) mit Zeitstempel."""
    grenze = (datetime.now() - timedelta(days=7)).isoformat()
    liste = [a for a in lade_ausreisser()["liste"] if a.get("zeit", "") >= grenze][-8:]
    if not liste:
        return ""
    zeilen = ""
    for a in reversed(liste):
        if a["art"] == "flaeche":
            was = T("ausreisser.flaeche", wert=zahl_text(a["wert"], 2), vorher=zahl_text(a["vorher"], 2),
                    nachher=zahl_text(a["nachher"], 2))
        else:
            was = T("ausreisser.klima", wert=f'{a["temp"]:g} °C / {a["rlf"]:g} %', vorher=a["vorher"], nachher=a["nachher"])
        zeilen += f'<tr><td style="white-space:nowrap">{html.escape(a["zeit"][:16].replace("T", " "))}</td><td>{html.escape(was)}</td></tr>'
    return (f'<div class="karte"><h3 style="margin-top:0">🧐 {T("ausreisser.titel")}</h3>'
            f'<p class="klein">{T("ausreisser.text", min=f"{max(1, round(NACHMESSEN_MIN))}")}</p><table>{zeilen}</table></div>')
