# Kern-Modul „kamera“ von FloraSpec: Ausreißer erkennen und nachmessen.
# Läuft im gemeinsamen Namensraum (modul.json → "bausteine"); Regeln: bausteine/README.md, Abschnitt „Kern-Module“.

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


def gleicher_sprung(w, vorher):
    """Gehört ein bestätigter Sprung (vorher = Blattfläche davor) zur offenen Sprung-Warnung w? Kurz nach einem Sprung
    liegt „vorher“ noch auf dem alten Stand und derselbe Sprung würde noch einmal gemeldet. Ging es dagegen vom neuen
    Stand aus weiter, ist es ein neuer Sprung – auch wenn die alte Warnung noch niemand gesehen hat (sonst fehlt die
    Warnung zum echten Schnitt, und „Nachtragen“ schlägt den falschen Zeitraum vor)."""
    try:
        return abs(vorher - float(w["werte"]["vorher"])) <= abs(vorher - float(w["werte"]["jetzt"]))
    except (KeyError, TypeError, ValueError):
        return True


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
                    and not any(w["art"] == "sprung" and gleicher_sprung(w, vorher) for w in offene_warnungen()):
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
