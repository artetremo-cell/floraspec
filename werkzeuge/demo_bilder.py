#!/usr/bin/env python3
"""Demo-Bilder für die Anmeldeseite („Demo ansehen“) neu aufnehmen: marke/demo/*.jpg

Startet eine Test-Instanz von FloraSpec mit Beispieldaten (Fake-Kamera aus dem Systemtest, ein gezeichnetes
Pflanzenfoto, ein Durchgang über 5 Wochen, Klima, Tagebuch, Kalender, Konten mit Profilbild) und fotografiert die Seiten
mit Firefox im Headless-Modus. Die echten Daten werden nicht angefasst (eigener, temporärer Datenordner).

Nach jeder spürbaren Änderung am Aussehen neu ausführen:
    python3 werkzeuge/demo_bilder.py            (deutsch)
    python3 werkzeuge/demo_bilder.py --sprache en   (englische Oberfläche; Bilder sind für beide gleich)
    python3 werkzeuge/demo_bilder.py --extra <Ordner>   zusätzlich Menü, Einstellungen, Sensoren, Gerätestatus als PNG
                                                     in <Ordner> (z. B. für Discord/README – nicht ins Repo)
Braucht: firefox, Pillow.
"""
import io, json, math, os, random, re, shutil, ssl, subprocess, sys, tempfile, threading, time, urllib.request, http.server
from datetime import datetime, timedelta
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "tests"))
sys.path.insert(0, str(REPO))
import systemtest as st                                   # noqa: E402  (Fake-Kamera, Browser, Formulare)
import modulquelle                                         # noqa: E402  (Module aus dem Katalog-Repo)
MESS_VERSION = int(re.search(r"^MESS_VERSION = (\d+)", (modulquelle.ordner("blatt") / "blatt_bild.py").read_text(
    encoding="utf-8"), re.M).group(1))                     # Stand der Messung: Modul Blatterkennung
from PIL import Image, ImageDraw, ImageFilter             # noqa: E402

ZIEL = REPO / "marke" / "demo"
SPRACHE = sys.argv[sys.argv.index("--sprache") + 1] if "--sprache" in sys.argv else "de"
EXTRA = Path(sys.argv[sys.argv.index("--extra") + 1]) if "--extra" in sys.argv else None
TAGE = 36                                                 # so lange läuft der Beispiel-Durchgang schon
rnd = random.Random(7)


# ---------- ein gezeichnetes Pflanzenfoto von oben ----------
def blatt(d, cx, cy, winkel, laenge, farbe):
    """Ein breites, glattrandiges Blatt (von oben) mit Mittelrippe und Seitenadern – neutral, keine bestimmte Pflanze."""
    breite = laenge * 0.36
    nx, ny = -math.sin(winkel), math.cos(winkel)
    rechts, links = [], []
    for k in range(25):
        t = k / 24
        r = breite * math.sin(math.pi * t) ** 0.75 * (1 - 0.35 * t)
        x, y = cx + math.cos(winkel) * laenge * t, cy + math.sin(winkel) * laenge * t
        rechts.append((x + nx * r, y + ny * r))
        links.append((x - nx * r, y - ny * r))
    f = tuple(max(0, min(255, c + rnd.randint(-12, 12))) for c in farbe)
    d.polygon(rechts + links[::-1], fill=f)
    ader = tuple(min(255, c + 40) for c in f)
    d.line([(cx, cy), (cx + math.cos(winkel) * laenge * 0.9, cy + math.sin(winkel) * laenge * 0.9)], fill=ader, width=3)
    for t in (0.3, 0.5, 0.7):                                # Seitenadern
        x, y = cx + math.cos(winkel) * laenge * t, cy + math.sin(winkel) * laenge * t
        r = breite * math.sin(math.pi * t) ** 0.75 * (1 - 0.35 * t) * 0.75
        for sgn in (1, -1):
            d.line([(x, y), (x + math.cos(winkel) * r * 0.7 + sgn * nx * r, y + math.sin(winkel) * r * 0.7 + sgn * ny * r)],
                   fill=ader, width=1)


def pflanze(d, cx, cy, groesse):
    gruene = [(46, 125, 50), (56, 142, 60), (67, 160, 71), (40, 110, 45), (76, 175, 80)]
    for ring, (anzahl, abstand, laenge) in enumerate(((8, 0.30, 0.70), (7, 0.18, 0.55), (5, 0.08, 0.40), (3, 0.0, 0.25))):
        for i in range(anzahl):
            w = i * 2 * math.pi / anzahl + ring * 0.5 + rnd.uniform(-0.15, 0.15)
            x, y = cx + math.cos(w) * groesse * abstand, cy + math.sin(w) * groesse * abstand
            blatt(d, x, y, w, groesse * laenge, gruene[(i + ring) % len(gruene)])


def demo_foto():
    b = Image.new("RGB", (1600, 1200), (58, 40, 30))
    d = ImageDraw.Draw(b)
    for _ in range(9000):                                    # Erde
        x, y = rnd.randrange(1600), rnd.randrange(1200)
        c = rnd.randint(35, 80)
        d.ellipse([x, y, x + rnd.randint(2, 6), y + rnd.randint(2, 6)], fill=(c, int(c * 0.72), int(c * 0.5)))
    for x0 in (60, 820):                                     # zwei Töpfe
        d.rounded_rectangle([x0, 140, x0 + 720, 1060], radius=60, outline=(28, 28, 30), width=34)
    pflanze(d, 420, 600, 255)
    pflanze(d, 1180, 590, 235)
    b = b.filter(ImageFilter.GaussianBlur(1.2))
    lcd, _, _ = st.lcd_anzeige()                             # Thermo-/Hygrometer im Bild
    b.paste(lcd, (1600 - lcd.width - 30, 1200 - lcd.height - 30))
    puffer = io.BytesIO()
    b.save(puffer, "JPEG", quality=88)
    return puffer.getvalue()


def avatar(farbe, zeichen):
    b = Image.new("RGB", (256, 256), farbe)
    d = ImageDraw.Draw(b)
    d.ellipse([60, 40, 196, 176], fill=tuple(min(255, c + 70) for c in farbe))
    d.ellipse([20, 170, 236, 380], fill=tuple(min(255, c + 70) for c in farbe))
    d.text((112, 92), zeichen, fill=(30, 30, 30))
    puffer = io.BytesIO()
    b.save(puffer, "JPEG", quality=90)
    return puffer.getvalue()


# ---------- Beispieldaten ----------
def wachstum(tag, tage, ende):
    """S-Kurve von 6 % bis ende (genau am Tag tage) – so endet die Kurve beim echten letzten Messwert."""
    L = lambda x: 1 / (1 + math.exp(-0.22 * (x - 0.65 * tage)))
    return ende * (0.06 + 0.94 * (L(tag) - L(0)) / (L(tage) - L(0)))


def messungen_schreiben(ordner, start, licht_an, stunden=18):
    """Messwerte von start bis kurz vor dem ersten echten Foto; das echte Foto (letzte Zeile) bleibt am Ende."""
    import csv
    with (ordner / "messungen.csv").open(newline="", encoding="utf-8") as f:
        echt = list(csv.DictReader(f))
    letzte = echt[-1]
    pflanzen = [float(letzte[f"pflanze{i}_prozent"]) for i in range(1, 17) if letzte.get(f"pflanze{i}_prozent")]
    tage = (datetime.fromisoformat(letzte["zeit"]) - start).total_seconds() / 86400
    zeilen = []
    t = start.replace(minute=0, second=0, microsecond=0)
    jetzt = datetime.fromisoformat(echt[0]["zeit"]) - timedelta(minutes=25)
    while t < jetzt:
        stunde = (t.hour - licht_an) % 24
        if stunde < stunden:
            tag = (t - start).total_seconds() / 86400
            werte = [wachstum(tag, tage, a) * (1 + rnd.uniform(-0.012, 0.012)) for a in pflanzen]
            z = {"zeit": t.isoformat(), "datei": f"{t:%Y-%m-%d_%H-%M}.jpg", "flaeche_prozent": f"{sum(werte):.2f}",
                 "helligkeit": f"{rnd.uniform(118, 126):.1f}", "gemessen": "1", "gelb_prozent": f"{rnd.uniform(0.1, 0.6):.2f}",
                 "verbunden": ""}
            for i, w in enumerate(werte, 1):
                z[f"pflanze{i}_prozent"] = f"{w:.2f}"
            zeilen.append(z)
        t += timedelta(minutes=30)
    felder = (["zeit", "datei", "flaeche_prozent", "helligkeit", "gemessen", "gelb_prozent"]
              + [f"pflanze{i}_prozent" for i in range(1, 17)] + ["verbunden"])
    with (ordner / "messungen.csv").open("w", newline="", encoding="utf-8") as f:
        wr = csv.DictWriter(f, felder, restval="", extrasaction="ignore")
        wr.writeheader()
        wr.writerows(zeilen + echt)
    (ordner / "messversion.json").write_text(json.dumps({"version": MESS_VERSION}))


def klima_schreiben(ordner, start, licht_an, stunden=18):
    liste, t = [], start
    while t < datetime.now() - timedelta(minutes=30):
        an = (t.hour - licht_an) % 24 < stunden
        temp = (25.2 if an else 20.5) + rnd.uniform(-0.8, 0.8)
        rlf = (58 if an else 64) - (t - start).days * 0.2 + rnd.uniform(-2.5, 2.5)
        liste.append({"id": os.urandom(4).hex(), "zeit": t.replace(second=0, microsecond=0).isoformat(), "temp": round(temp, 1),
                      "rlf": round(rlf, 1), "pflanze": 0, "quelle": "anzeige"})
        t += timedelta(minutes=30)
    (ordner / "klima.json").write_text(json.dumps({"eintraege": liste}))


def tagebuch_schreiben(ordner, start, foto):
    de = SPRACHE == "de"
    eintraege = [
        (0, 10, "notiz", "Start im Gewächshaus: zwei Tomaten in 25-l-Töpfen, Zusatzlicht 18 h." if de else
         "Started in the greenhouse: two tomatoes in 25 l pots, extra light 18 h.", [], True),
        (9, 18, "pflege", "Erstes Mal leicht gedüngt (Tomatendünger, halbe Dosis)." if de else "First light feeding (tomato fertiliser, half dose).", [1, 2], False),
        (16, 9, "beobachtung", "Lucy legt richtig los – erste Blütenstände sichtbar." if de else
         "Lucy is taking off – first flower trusses visible.", [1], False),
        (22, 19, "pflege", "Ausgegeizt und Haupttrieb am Stab hochgebunden." if de else "Removed side shoots and tied the main stem to the stake.", [2], False),
        (29, 8, "problem", "Leicht gelbe Spitzen an den unteren Blättern – Düngung etwas reduziert." if de else
         "Slightly yellow tips on the lower leaves – reduced feeding a bit.", [1], False),
        (TAGE - 1, 12, "beobachtung", "Beide kräftig und gleichmäßig. Nächste Woche ins Freiland umziehen?" if de else
         "Both strong and even. Move them outdoors next week?", [1, 2], False),
    ]
    (ordner / "tagebuch").mkdir(exist_ok=True)
    liste = []
    for tag, stunde, art, text, pfl, merken in eintraege:
        zeit = (start + timedelta(days=tag)).replace(hour=stunde, minute=15)
        fotos = []
        if tag == 16:
            name = f"{zeit:%Y-%m-%d_%H%M%S}.jpg"
            Image.open(io.BytesIO(foto)).resize((800, 600)).save(ordner / "tagebuch" / name, "JPEG", quality=85)
            fotos.append(name)
        liste.append({"id": os.urandom(4).hex(), "erstellt": zeit.isoformat(), "zeit": zeit.isoformat(), "art": art, "text": text,
                      "pflanzen": pfl, "fotos": fotos, "merken": merken})
    (ordner / "tagebuch.json").write_text(json.dumps({"eintraege": liste}, ensure_ascii=False))


# ---------- Ablauf ----------
def main():
    if not shutil.which("firefox"):
        sys.exit("firefox fehlt")
    port, kamport, proxyport = st.freier_port(), st.freier_port(), st.freier_port()
    threading.Thread(target=st.fake_kamera, args=(kamport,), daemon=True).start()
    st.warten(lambda: "bild" in st.FAKE, 10)
    foto = demo_foto()
    st.FAKE["bild"] = foto
    fw = json.loads((REPO / "firmware" / "bin" / "esp32s3-cam" / "firmware.json").read_text()).get("version", "")
    st.FAKE["firmware"] = st.FAKE["ota_neu"] = fw                   # kein „neue Firmware verfügbar“ im Bild
    licht_an = (datetime.now().hour - 9) % 24                         # Aufnahme mitten in der Lichtphase
    daten = Path(tempfile.mkdtemp(prefix="floraspec-demo-"))
    modulquelle.bereitstellen(daten)                      # seit 1.13: Module wie aus dem Katalog installiert
    (daten / "config.json").write_text(json.dumps({"web_port": port, "kameras": [], "sprache": SPRACHE}))
    env = dict(os.environ, FLORASPEC_DATEN=str(daten), FLORASPEC_BILDER=str(daten / "bilder"), LANG="de_DE.UTF-8" if SPRACHE == "de" else "en_US.UTF-8")

    def floraspec_start():
        p = subprocess.Popen([sys.executable, str(REPO / "floraspec.py")], env=env, stdout=open(daten / "log.txt", "a"), stderr=subprocess.STDOUT)
        if not st.warten(lambda: st.erreichbar(port), 60):
            sys.exit("FloraSpec startet nicht – siehe " + str(daten / "log.txt"))
        return p

    proc = floraspec_start()
    try:
        b = st.Browser(f"https://127.0.0.1:{port}")
        b.post("/login", {"benutzer": "admin", "passwort": "admin"})
        pw = "Grüne Wiese #13"
        b.post("/zugang-einrichten", {"benutzer": "Sam", "passwort": pw, "passwort2": pw})
        de = SPRACHE == "de"
        st.abschicken(b, "/einrichten", "/einrichten", {"kamera_url": f"http://127.0.0.1:{kamport}", "name": "Gewächshaus" if de else "Greenhouse",
                      "licht_an": f"{licht_an:02d}:00", "licht_stunden": "18", "anzahl": "2", "pflanze1": "Lucy", "pflanze2": "Mo",
                      "art1": "Tomate" if de else "Tomato", "art2": "Tomate" if de else "Tomato", "sorte1": "San Marzano", "sorte2": "Harzfeuer"})
        b.post("/k/kamera-1/ausrichten", {"punkte": "0.26,0.5;0.74,0.49"})
        st.abschicken(b, "/einrichten", "/einrichten", {"kamera_url": f"http://127.0.0.1:{kamport}", "name": "Fensterbank Wohnzimmer" if de else "Living room windowsill",
                      "licht_an": f"{licht_an:02d}:00", "licht_stunden": "12", "anzahl": "2", "pflanze1": "Rosalie", "pflanze2": "Fritz",
                      "art1": "Orchidee" if de else "Orchid", "art2": "Orchidee" if de else "Orchid"})
        b.post("/k/kamera-2/ausrichten", {"punkte": "0.26,0.5;0.74,0.49"})
        st.abschicken(b, "/einrichten", "/einrichten", {"name": "Kräuterbeet" if de else "Herb bed", "ohne_kamera": "on",
                                                       "licht_an": "06:00", "licht_stunden": "12", "anzahl": "1",
                                                       "pflanze1": "Basilikum" if de else "Basil", "art1": "Basilikum" if de else "Basil"})
        # eine Rolle „Gärtner“, darin drei Leute mit Profilbild und Aufgabe
        b.post("/konto/rolle", {"aktion": "neu", "name": "Gärtner" if de else "Gardener", "aktuell": pw,
                                "recht": ["tagebuch", "klima", "warnungen", "fotos", "kalender"]})
        rolle = json.loads((daten / "config.json").read_text(encoding="utf-8"))["rollen"][0]["id"]
        leute = (("Jörg", "Gießdienst" if de else "Watering", (90, 140, 200)), ("Martin", "Pflanzenschutz" if de else "Plant protection", (200, 140, 80)),
                 ("Ana", "Ernte & Aussaat" if de else "Harvest & sowing", (170, 110, 190)))
        wb = {}
        for name, job, farbe in leute:
            t = b.post("/konto/neu", {"rolle": rolle, "bezeichnung": name, "aktuell": pw})[2].decode("utf-8", "replace")
            code = re.search(r'user-select:all">([^<]{12,60})</p>', t).group(1)
            w = st.Browser(f"https://127.0.0.1:{port}")
            import html as _h
            w.post("/einloesen", {"code": _h.unescape(code)})
            wpw = f"Gieß Kanne #{len(wb) + 70}"
            w.post("/zugang-einrichten", {"benutzer": name, "passwort": wpw, "passwort2": wpw})
            w.post("/login", {"benutzer": name, "passwort": wpw})
            w.post_datei("/konto/steckbrief", {"aktion": "speichern", "job": job}, "bild", "ich.jpg", avatar(farbe, name[0]))
            wb[name] = (w, wpw)
        b.post_datei("/konto/steckbrief", {"aktion": "speichern", "job": "Chef · Technik" if de else "Boss · tech"}, "bild", "ich.jpg",
                     avatar((80, 160, 90), "S"))
        # erst ein echtes Foto je Kamera (die Kurve endet genau bei seinem Messwert) …
        kord = daten / "daten" / "kameras"
        for kid in ("kamera-1", "kamera-2"):
            b.post(f"/k/{kid}/jetzt", {})
        if not st.warten(lambda: all((kord / k / "messungen.csv").is_file() and len((kord / k / "messungen.csv").read_text().splitlines()) > 1
                                     for k in ("kamera-1", "kamera-2")), 90):
            sys.exit("keine Messung – siehe " + str(daten / "log.txt"))
        # … dann FloraSpec kurz anhalten, Beispieldaten schreiben, wieder starten
        proc.terminate()
        proc.wait(30)
        cfg = json.loads((daten / "config.json").read_text())
        start = (datetime.now() - timedelta(days=TAGE)).replace(hour=10, minute=0, second=0, microsecond=0)
        start2 = (datetime.now() - timedelta(days=21)).replace(hour=10, minute=0, second=0, microsecond=0)
        for k in cfg["kameras"]:
            if k["id"] in ("kamera-1", "kamera-2"):
                k["grow_start"] = (start if k["id"] == "kamera-1" else start2).isoformat()
        (daten / "config.json").write_text(json.dumps(cfg, ensure_ascii=False))
        messungen_schreiben(kord / "kamera-1", start, licht_an)
        messungen_schreiben(kord / "kamera-2", start2, licht_an)
        klima_schreiben(kord / "kamera-1", start, licht_an)
        tagebuch_schreiben(kord / "kamera-1", start, foto)
        proc = floraspec_start()
        b.post("/login", {"benutzer": "Sam", "passwort": pw})          # Sitzungen überleben den Neustart nicht unbedingt
        for name, (w, wpw) in wb.items():
            w.post("/login", {"benutzer": name, "passwort": wpw})
        wb = {n: w for n, (w, _) in wb.items()}
        b.post("/k/kamera-1/klima/einstellung", {"phase": "wachstum", "klima_vergleich": "on", "blatt_abweichung": "2"})
        # Kalender
        ids = {}
        for i, innen in re.findall(r'name="an" value="([0-9a-f]+)">(.*?)</label>', b.get("/kalender")[2].decode("utf-8", "replace"), flags=re.S):
            ids[re.sub(r"<[^>]+>", "", innen.split('<span class="klein">')[0]).strip().lower()] = i
        tag = lambda n: (datetime.now() + timedelta(days=n)).strftime("%Y-%m-%d")
        an = lambda *namen: [("an", ids[n.lower()]) for n in namen if n.lower() in ids]
        neu = lambda felder: b.post("/kalender/neu", felder)
        neu([("titel", "gießen" if de else "watering"), ("datum", tag(0)), ("uhrzeit", "18:00"), ("art", "auftrag"),
             ("wiederholung", "woechentlich"), ("kamera", "kamera-1")] + an("Jörg"))
        neu([("titel", "Gelbtafeln wechseln" if de else "Change sticky traps"), ("datum", tag(1)), ("uhrzeit", "18:00"), ("art", "auftrag"), ("kamera", "kamera-1")] + an("Martin"))
        neu([("titel", "Düngen" if de else "Feeding"), ("datum", tag(2)), ("uhrzeit", "16:00"), ("art", "auftrag"), ("kamera", "kamera-2")] + an("Ana"))
        neu([("titel", "Ernte Kräuterbeet" if de else "Harvest herb bed"), ("datum", tag(5)), ("uhrzeit", "10:00"), ("art", "offen"),
             ("plaetze", "3"), ("kamera", "kamera-2"), ("text", "Scheren und Handschuhe mitbringen" if de else "Bring scissors and gloves")])
        neu([("titel", "Gewächshaus putzen" if de else "Clean greenhouse"), ("datum", tag(9)), ("uhrzeit", "11:00"), ("art", "offen")])
        kal = json.loads((daten / "daten" / "kalender.json").read_text())["eintraege"]
        for e in kal:
            for name, w in wb.items():
                if ids.get(name.lower()) in e.get("an", {}):
                    w.post("/kalender/antwort", {"id": e["id"], "aktion": "bestaetigen"})
                    w.post("/kalender/erinnerung", {"id": e["id"], "minuten": "30"})
            if e["art"] == "offen" and e["titel"].startswith(("Ernte", "Harvest")):
                for name in ("Jörg", "Ana"):
                    wb[name].post("/kalender/antwort", {"id": e["id"], "aktion": "eintragen"})
        time.sleep(2)
        aufnehmen(b, port, proxyport)
    finally:
        proc.terminate()
        shutil.rmtree(daten, ignore_errors=True)


def aufnehmen(b, port, proxyport):
    cookie = "; ".join(f"{c.name}={c.value}" for h in b.op.handlers if hasattr(h, "cookiejar") for c in h.cookiejar)
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE

    class Proxy(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            pfad, _, ziel = self.path.partition("?_ziel=")          # ?_ziel=<id>: alles davor ausblenden (Screenshots zeigen immer den Seitenanfang)
            pfad, _, offen = pfad.partition("?_offen=")             # ?_offen=<Menü>: dieses Menü samt erster Kaskade aufgeklappt
            r = urllib.request.Request(f"https://127.0.0.1:{port}{pfad}", headers={"Cookie": cookie, "Host": "127.0.0.1"})
            try:
                a = urllib.request.urlopen(r, context=ctx)
                inhalt, typ, code = a.read(), a.headers.get("Content-Type", ""), a.status
            except urllib.error.HTTPError as e:
                inhalt, typ, code = e.read(), e.headers.get("Content-Type", ""), e.code
            if "html" in typ:                   # Bilder sofort laden – „lazy“ bleibt im Screenshot sonst leer
                inhalt = inhalt.replace(b' loading="lazy"', b"")
            if offen and "html" in typ:
                inhalt = inhalt.replace(b"</body>", ("<style>*{transition:none!important}</style><script>addEventListener('DOMContentLoaded',function(){"
                                                     "var m=document.querySelector('[data-dd=%s]');if(!m)return;m.classList.add('offen');"
                                                     "var a=m.querySelector('.mi');if(a){a.classList.add('offen');"
                                                     "var b=a.querySelector('.ml .mi');if(b)b.classList.add('offen')}})</script></body>"
                                                     % offen).encode())
            if ziel and "html" in typ:
                inhalt = inhalt.replace(b"</body>", ("<script>addEventListener('DOMContentLoaded',function(){var e=document.getElementById(%s);"
                                                     "for(var k=e&&(e.closest('.karte')||e);k&&k!=document.body;k=k.parentElement)"
                                                     "for(var v=k.previousElementSibling;v;v=v.previousElementSibling)"
                                                     "if(v.matches('.karte')||v.querySelector('.karte'))v.style.display='none'})</script></body>"
                                                     % json.dumps(ziel)).encode())
            self.send_response(code)
            self.send_header("Content-Type", typ)
            self.send_header("Content-Length", str(len(inhalt)))
            self.end_headers()
            self.wfile.write(inhalt)

        def log_message(self, *a):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", proxyport), Proxy)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    seiten = {"alle": ("/", 1400, 1000), "uebersicht": ("/k/kamera-1/", 1400, 1500), "klima": ("/k/kamera-1/klima", 1400, 1300),
              "tagebuch": ("/k/kamera-1/tagebuch?_ziel=tb-suche", 1400, 1200), "kalender": ("/kalender", 1400, 1300),
              "einstellungen": ("/k/kamera-1/einstellungen", 1400, 1100), "telegram": ("/konto?_ziel=konten", 1400, 1100),
              "handy": ("/k/kamera-1/", 420, 900)}
    ziel_ordner = ZIEL
    if EXTRA:
        seiten = {"menue-uebersicht": ("/k/kamera-1/?_offen=uebersicht", 1400, 900),
                  "menue-einstellungen": ("/k/kamera-1/?_offen=einstellungen", 1400, 900),
                  "einstellungen-start": ("/k/kamera-1/einstellungen", 1400, 1100),
                  "sensoren": ("/sensoren", 1400, 1100), "geraete": ("/geraete", 1400, 1100),
                  "uebersicht": ("/k/kamera-1/", 1400, 1500), "alle": ("/", 1400, 1000), "handy": ("/k/kamera-1/", 420, 900)}
        ziel_ordner = EXTRA
    ZIEL.mkdir(parents=True, exist_ok=True)
    ziel_ordner.mkdir(parents=True, exist_ok=True)
    profil = Path(tempfile.mkdtemp(prefix="floraspec-demo-ff-"))
    try:
        for name, (pfad, breite, hoehe) in seiten.items():
            png = profil / f"{name}.png"
            subprocess.run(["timeout", "60", "firefox", "--headless", "--no-remote", "--profile", str(profil),
                            "--window-size", f"{breite},{hoehe}", "--screenshot", str(png), f"http://127.0.0.1:{proxyport}{pfad}"],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            if not png.is_file():
                print(f"✗ {name}: kein Screenshot")
                continue
            bild = Image.open(png).convert("RGB")
            if EXTRA:
                bild.save(ziel_ordner / f"{name}.png", optimize=True)
                print(f"✓ {name}: {bild.width}×{bild.height}")
                continue
            if bild.width > 1200:
                bild = bild.resize((1200, round(bild.height * 1200 / bild.width)), Image.LANCZOS)
            bild.save(ZIEL / f"{name}.jpg", "JPEG", quality=82, optimize=True)
            print(f"✓ {name}: {bild.width}×{bild.height}")
    finally:
        server.shutdown()
        shutil.rmtree(profil, ignore_errors=True)


if __name__ == "__main__":
    main()
