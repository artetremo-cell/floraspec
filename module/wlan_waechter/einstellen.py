# WLAN-Wächter: Seite „Einrichten“ je Sensor (anlernen, kalibrieren, Live-Anzeige, Firmware) und Sensor per USB einrichten.
import json
import secrets
import time

from .waechter import ARTEN, SENSOREN_MAX, firmware_nr, zahl

LERNEN_S, MESSEN_S, RAUSGEHEN_S = 10, 20, 20
GUT_DB, KNAPP_DB = 3.0, 1.5         # so viel Unterschied zwischen „zu“ und „offen“ ist zuverlässig / gerade noch brauchbar
USB_WARTEN_S = 90

SKRIPT = """(function(){
var T=%(texte)s,z=function(n){return document.getElementById("ww-"+n)},von={},warte=0;
function text(n,t){var x=z(n);if(x&&x.textContent!==t)x.textContent=t}
function kurve(d){var s=z("kurve");if(!s)return;var v=d.verlauf,m=Math.max(d.schwelle*2,1);v.forEach(function(x){m=Math.max(m,x)});
var y=function(x){return 118-x/m*112};
z("linie").setAttribute("points",v.map(function(x,i){return (i*600/479).toFixed(1)+","+y(x).toFixed(1)}).join(" "));
z("schwelle").setAttribute("y1",y(d.schwelle));z("schwelle").setAttribute("y2",y(d.schwelle));z("schwelle").style.display=d.schwelle>0?"":"none"}
function skala(d){var p=z("pegel");if(!p)return;var da=d.pegel&&d.zu&&d.auf;p.style.display=da?"":"none";
if(da)p.style.left=Math.max(0,Math.min(100,(d.pegel-d.zu)/(d.auf-d.zu)*70+15))+"%%"}
function runde(){if(document.hidden||warte)return;warte=1;fetch("%(adresse)s").then(function(r){if(!r.ok)throw 0;return r.json()}).then(function(d){
text("stand",d.text);text("wert",d.wert.toFixed(1));text("grenze",d.schwelle>0?d.schwelle.toFixed(1):"–");
text("dbm",d.pegel?d.pegel.toFixed(1)+" dBm":"–");text("zu",d.zu?d.zu.toFixed(1)+" dBm":T.fehlt);text("auf",d.auf?d.auf.toFixed(1)+" dBm":T.fehlt);
text("guete",d.guete);var lauf=d.warten?T.raus.replace("{s}",d.warten):d.misst?T.misst.replace("{p}",d.prozent):"";
text("lauf",lauf);z("lauf").style.display=lauf?"":"none";kurve(d);skala(d)}).catch(function(){text("stand",T.weg)}).then(function(){warte=0})}
runde();setInterval(runde,1000)})()"""


class Einstellen:
    def __init__(self, fs, w, formular, kasten):
        self.fs, self.w, self.kasten = fs, w, kasten
        fs.seite("/sensor", lambda a: self.seite(a.query.get("id", "")), recht="kameras")
        fs.seite("/live.json", lambda a: self.live(a.query.get("id", "")), recht="kameras")
        for pfad, fn in (("/lernen", self.lernen), ("/kalibrieren", self.kalibrieren), ("/einstellen", self.einstellen),
                         ("/firmware", self.firmware)):
            fs.post(pfad, self._am_sensor(fn), recht="kameras")
        fs.seite("/usb", lambda a: self.usb_seite(), recht="system")
        for pfad, fn in (("/usb/pruefen", lambda a: fs.usb.pruefen(a.wert("port"))), ("/usb/starten", self.usb_starten),
                         ("/usb/fertig", lambda a: fs.usb.fertig())):
            fs.post(pfad, self._am_usb(fn), recht="system")

    # --- Formulare
    def _am_sensor(self, fn):
        def lauf(a):
            gid = a.wert("id")
            try:
                g = self.w.finden(gid)
                fn(g, a.wert)
            except ValueError as ex:
                return self.seite(gid, str(ex))
            return self.fs.umleiten(f"{self.fs.adresse('/sensor')}?id={g['id']}", ausserhalb=True)
        return lauf

    def lernen(self, g, wert):
        if wert("was") not in ("zu", "auf"):
            raise ValueError(self.fs.T("f.zahl"))
        self.w.senden(g, "/api/zelt/anlernen", {"art": wert("was"), "sekunden": LERNEN_S})

    def kalibrieren(self, g, wert):
        if not firmware_nr(self.w.zustand(g["id"]).version):        # ältere Firmware kennt die Wartezeit nicht
            raise ValueError(self.fs.T("f.alt"))
        self.w.senden(g, "/api/kalibrieren", {"sekunden": MESSEN_S, "warten": RAUSGEHEN_S})

    def einstellen(self, g, wert):
        felder = {"led": "1" if wert("led") == "1" else "0"}
        for name, lo, hi in (("empf", 1, 10), ("nachlauf", 1, 3600)) if g["einstellungen"].get("art") != "zelt" else (("zeltMin", 1, 600),):
            felder[name] = self.w.ganzzahl(wert(name), lo, hi)
        if "empf" in felder:
            felder["schwelleFest"] = 0      # sonst hätte der Regler keine Wirkung
        self.w.senden(g, "/api/einstellungen", felder)

    def firmware(self, g, wert):
        self.w.firmware_starten(g)

    # --- Seite eines Sensors
    def live(self, gid):
        T = self.fs.T
        try:
            g = self.w.finden(gid)
            d = self.fs.lan_json(g["einstellungen"].get("adresse", ""), "/api/live?seit=0", 3)
        except (OSError, ValueError):
            return {"fehler": True, "text": T("s.weg"), "wert": 0, "schwelle": 0, "pegel": 0, "zu": 0, "auf": 0, "guete": "",
                    "warten": 0, "misst": False, "prozent": 0, "verlauf": []}
        zelt = d.get("zelt") if isinstance(d.get("zelt"), dict) else {}
        art, zustand = g["einstellungen"].get("art"), str(zelt.get("zustand"))
        lernt = zustand == "lernt"
        misst = d.get("zustand") == "kalibrierung" or zahl(d.get("kalib")) > 0      # > 0 auch bei kurzem Funkaussetzer
        if art == "zelt":
            text = T({"zu": "s.zu", "offen": "s.offen", "lernt": "s.lernt", "station": "s.station"}.get(
                zustand, "s.anlernen" if zustand in ("anlernen", "aus") else "s.unklar"))
        else:
            text = T("s.misst" if misst else "s.bewegung" if d.get("bewegung") is True else "s.ruhig")
        zu, auf = zahl(zelt.get("zu")), zahl(zelt.get("auf"))
        verlauf = d.get("verlauf") if isinstance(d.get("verlauf"), list) else []
        return {"text": text, "wert": zahl(d.get("wert")), "schwelle": zahl(d.get("schwelle")), "pegel": zahl(zelt.get("pegel")),
                "zu": zu, "auf": auf, "guete": self.guete(zu, auf), "warten": int(zahl(d.get("kalibWarten"))),
                "misst": lernt or misst,
                "prozent": int(zahl(zelt.get("lern") if lernt else d.get("kalib"))), "verlauf": [zahl(x) for x in verlauf[-480:]]}

    def guete(self, zu, auf):
        if not zu or not auf:
            return ""
        db = abs(auf - zu)
        return self.fs.T("e.gut" if db >= GUT_DB else "e.knapp" if db >= KNAPP_DB else "e.schlecht", db=f"{db:.1f}")

    def _knopf(self, g, pfad, text, klasse="", frage="", **felder):
        e = self.fs.e
        versteckt = "".join(f'<input type="hidden" name="{e(k)}" value="{e(str(v))}">' for k, v in {"id": g["id"], **felder}.items())
        return (f'<form method="post" action="{self.fs.adresse(pfad)}"{f""" data-frage="{e(frage)}" """ if frage else ""} style="margin:8px 0">'
                f'{versteckt}<button{f""" class="{klasse}" """ if klasse else ""}>{text}</button></form>')

    def _firmware_teil(self, g, s):
        T, e, z = self.fs.T, self.fs.e, self.w.updates.get(g["id"], {})
        if z.get("laeuft"):
            return f'<p><b>⏳ {T("fw.laeuft")}</b></p>' + self.fs.skript("setTimeout(function(){location.reload()},3000)")
        teil = self.kasten(z["fehler"], True) if z.get("fehler") else self.kasten(z["ergebnis"]) if z.get("ergebnis") else ""
        neu = self.w.firmware_info(s.chip)
        teil += f'<p class="klein">{T("fw.stand", ist=e(s.version or "?"), neu=e(neu.get("version", "?")))}</p>'
        if s.version and not s.chip:
            return teil + f'<p>{T("fw.alt")}</p>'
        if s.online and neu.get("nr", 0) > firmware_nr(s.version):
            teil += self._knopf(g, "/firmware", "🔄 " + T("fw.knopf", neu=e(neu["version"])), frage=T("fw.frage"))
        return teil

    def seite(self, gid, meldung=""):
        fs, T, e = self.fs, self.fs.T, self.fs.e
        try:
            g = self.w.finden(gid)
        except ValueError as ex:
            return fs.rahmen(T("name"), f'<div class="karte">{self.kasten(str(ex), True)}<p><a href="{fs.adresse("/")}">← {T("name")}</a></p></div>')
        k, s = g["einstellungen"], self.w.zustand(g["id"])
        zelt, werte, hinweis = k.get("art") == "zelt", {}, ""
        try:
            werte = self.w.lesen(g, "/api/einstellungen")
        except ValueError as ex:
            hinweis = self.kasten(str(ex), True)
        ganz = lambda name, sonst: int(zahl(werte.get(name), sonst))
        lauf = '<p id="ww-lauf" style="display:none;font-weight:bold"></p>'
        kopf = (f'<div class="karte"><p class="klein" style="margin-top:0"><a href="{fs.adresse("/")}">← {T("name")}</a></p>'
                f'<h2 style="margin-top:0">📡 {e(g["name"])}</h2>{self.kasten(meldung, True) if meldung else ""}{hinweis}'
                f'<p style="font-size:22px"><b id="ww-stand">…</b></p>{lauf}<p class="klein">{T("e.art_" + k.get("art", "raum"))} '
                f'<a href="{fs.adresse("/")}#{e(g["id"])}">{T("e.art_aendern")}</a></p></div>')
        schritt = lambda n, titel, inhalt: f'<div class="karte"><h3 style="margin-top:0">{n}. {T(titel)}</h3>{inhalt}</div>'
        if zelt:
            teile = (schritt(1, "zelt.ort", f'<p>{T("zelt.ort_text")}</p>')
                     + schritt(2, "zelt.zu", f'<p>{T("zelt.zu_text", s=LERNEN_S)}</p>'
                               + self._knopf(g, "/lernen", T("zelt.zu_knopf"), was="zu") + f'<p class="klein">{T("e.gelernt")}: <b id="ww-zu">–</b></p>')
                     + schritt(3, "zelt.auf", f'<p>{T("zelt.auf_text", s=LERNEN_S)}</p>'
                               + self._knopf(g, "/lernen", T("zelt.auf_knopf"), was="auf")
                               + f'<p class="klein">{T("e.gelernt")}: <b id="ww-auf">–</b></p><p id="ww-guete"></p>')
                     + schritt(4, "e.probe", f'<p>{T("zelt.probe_text")}</p><div style="position:relative;height:26px;border-radius:13px;'
                               'background:linear-gradient(90deg,var(--plus) 40%,var(--warnung,#c98a00) 60%);opacity:.9">'
                               '<span id="ww-pegel" style="display:none;position:absolute;top:-4px;width:6px;height:34px;margin-left:-3px;'
                               'border-radius:3px;background:var(--text,#888);transition:left .5s"></span></div>'
                               f'<p class="klein" style="display:flex;justify-content:space-between"><span>{T("zelt.skala_zu")}</span>'
                               f'<span id="ww-dbm">–</span><span>{T("zelt.skala_auf")}</span></p>'))
            felder = (f'<label>{T("e.zelt_min")}</label><input type="number" name="zeltMin" min="1" max="600" required value="{ganz("zeltMin", 3)}">'
                      f'<p class="klein">{T("e.zelt_min_text")}</p>')
        else:
            teile = (schritt(1, "raum.ort", f'<p>{T("raum.ort_text")}</p>')
                     + schritt(2, "raum.ruhe", f'<p>{T("raum.ruhe_text", raus=RAUSGEHEN_S, s=MESSEN_S)}</p>'
                               + self._knopf(g, "/kalibrieren", T("raum.ruhe_knopf")))
                     + schritt(3, "e.probe", f'<p>{T("raum.probe_text")}</p><svg id="ww-kurve" viewBox="0 0 600 120" preserveAspectRatio="none" '
                               'style="width:100%;height:140px;background:var(--bg);border-radius:8px"><polyline id="ww-linie" fill="none" '
                               'stroke="var(--plus)" stroke-width="2" vector-effect="non-scaling-stroke"/><line id="ww-schwelle" x1="0" x2="600" '
                               'stroke="var(--gefahr)" stroke-dasharray="6 4" vector-effect="non-scaling-stroke"/></svg>'
                               f'<p class="klein">{T("raum.kurve")} <b id="ww-wert">–</b> / <b id="ww-grenze">–</b></p>'))
            felder = (f'<label>{T("e.empf")}</label><input type="range" name="empf" min="1" max="10" value="{ganz("empf", 5)}">'
                      f'<p class="klein">{T("e.empf_text")}</p><label>{T("e.nachlauf")}</label>'
                      f'<input type="number" name="nachlauf" min="1" max="3600" required value="{ganz("nachlauf", 10)}"><p class="klein">{T("e.nachlauf_text")}</p>')
        fein = (f'<div class="karte"><h3 style="margin-top:0">🎚 {T("e.fein")}</h3><form method="post" action="{fs.adresse("/einstellen")}">'
                f'<input type="hidden" name="id" value="{e(g["id"])}">{felder}<label style="display:block;margin:8px 0"><input type="checkbox" name="led" value="1"'
                f'{" checked" if werte.get("led") else ""}> {T("e.led")}</label><p><button>{T("speichern")}</button></p></form></div>') if werte else ""
        pw = fs.geheim_lesen(k.get("passwort", "")) if k.get("passwort") else ""
        technik = (f'<div class="karte"><h3 style="margin-top:0">🔧 {T("e.technik")}</h3>{self._firmware_teil(g, s)}<p class="klein">{T("e.eigene")} '
                   f'<a href="http://{e(k.get("adresse", ""))}/" target="_blank" rel="noopener noreferrer">{e(k.get("adresse", ""))}</a></p>'
                   + (f'<details><summary>{T("e.passwort_zeigen")}</summary><p><code>{e(pw)}</code></p></details>' if pw else "") + '</div>')
        texte = {"fehlt": T("e.fehlt"), "raus": T("e.raus"), "misst": T("e.misst"), "weg": T("s.weg")}
        skript = SKRIPT % {"texte": json.dumps(texte).replace("<", "\\u003c"),
                           "adresse": f'{fs.adresse("/live.json")}?id={e(g["id"])}'}
        return fs.rahmen(f'{g["name"]} · {T("name")}', kopf + teile + fein + technik + fs.skript(skript))

    # --- Einrichten per USB
    def _am_usb(self, fn):
        def lauf(a):
            try:
                fn(a)
            except (ValueError, RuntimeError) as ex:
                return self.usb_seite(str(ex))
            return self.fs.umleiten("/usb")
        return lauf

    def usb_starten(self, a):
        g = self.fs.usb.stand()["geprueft"] or {}
        mac = str(g.get("mac", ""))
        hostname = "floraspec-waechter-" + mac.replace(":", "")[-4:]
        name, art = a.wert("name")[:40] or hostname, a.wert("art") if a.wert("art") in ARTEN else "zelt"
        wid = a.wert("workspace")
        if wid and wid not in [w["id"] for w in self.fs.workspaces()]:
            raise ValueError(self.fs.T("f.workspace"))
        if len(self.fs.geraete()) >= SENSOREN_MAX and not any(x["einstellungen"].get("mac") == mac for x in self.fs.geraete()):
            raise ValueError(self.fs.T("f.zu_viele", n=SENSOREN_MAX))
        passwort = secrets.token_urlsafe(9)

        def danach(mac):
            alt = next((x for x in self.fs.geraete() if x["einstellungen"].get("mac") == mac), None)
            neu = self.fs.geraet_speichern("sensor", alt["id"] if alt else None, name=name, symbol="📡", workspace=wid, einstellungen={
                "adresse": hostname + ".local", "mac": mac, "art": art, "scharf": False, "passwort": self.fs.geheim(passwort)})
            self.w.neu_lesen.set()
            ende, da = time.monotonic() + USB_WARTEN_S, False
            while not da and time.monotonic() < ende:
                time.sleep(2)
                try:
                    da = str(self.fs.lan_json(hostname + ".local", "/api/status", 3).get("mac", "")).lower() == mac
                except (OSError, ValueError):
                    pass
            if da:
                try:
                    self.w.senden(neu, "/api/einstellungen", {"zeltAn": 1 if art == "zelt" else 0})
                except ValueError as ex:
                    self.fs.melde(f"{name}: {ex}")
            return {"id": neu["id"], "name": name, "erreicht": da}
        self.fs.usb.starten(a, lambda chip: self.fs.ordner / "firmware" / chip, hostname, passwort, danach)

    def usb_seite(self, meldung=""):
        fs, T, e = self.fs, self.fs.T, self.fs.e
        z, bereit = fs.usb.stand(), fs.usb.bereit()
        kopf = (f'<div class="karte"><p class="klein" style="margin-top:0"><a href="{fs.adresse("/")}">← {T("name")}</a></p>'
                f'<h2 style="margin-top:0">🔌 {T("usb.titel")}</h2>{self.kasten(meldung, True) if meldung else ""}<p>{T("usb.text")}</p></div>')
        if z["laeuft"] or z["fehler"] or z["ergebnis"]:
            r = z["ergebnis"]
            ende = (fs.skript("setTimeout(function(){location.reload()},2000)") if z["laeuft"] else
                    self.kasten(z["fehler"], True) if z["fehler"] else
                    self.kasten(T("usb.fertig" if r["erreicht"] else "usb.fertig_still", name=r["name"]))
                    + f'<p><a href="{fs.adresse("/sensor")}?id={e(r["id"])}"><button type="button">{T("einrichten")} →</button></a></p>')
            return fs.rahmen(T("usb.titel"), kopf + f'<div class="karte"><p><b>{e(z["schritt"])}</b></p><progress max="100" value="{int(z["prozent"])}" '
                             f'style="width:100%"></progress>{ende}<pre class="klein" style="white-space:pre-wrap;max-height:200px;overflow:auto">'
                             f'{e(chr(10).join(z["log"][-10:]))}</pre>' + ("" if z["laeuft"] else
                             f'<form method="post" action="{fs.adresse("/usb/fertig")}"><button class="zweit">{T("usb.weiter")}</button></form>') + "</div>")
        fehlt = "" if bereit["esptool"] else self.kasten(T("usb.esptool"), True)
        fehlt += "" if bereit["ssid"] else self.kasten(T("usb.wlan_fehlt"), True)
        zeilen = "".join(
            f'<tr><td><code>{e(x["port"])}</code></td><td>{e(x["art"])}<br><span class="klein">{e(x["produkt"])}</span></td><td>'
            f'<form method="post" action="{fs.adresse("/usb/pruefen")}" style="margin:0"><input type="hidden" name="port" value="{e(x["port"])}">'
            f'<button{"" if x["zugriff"] else " disabled"}>🔍 {T("usb.pruefen")}</button></form>'
            + ("" if x["zugriff"] else f'<span class="minus klein">{T("usb.rechte")}</span>') + "</td></tr>" for x in fs.usb.geraete())
        liste = f"<table>{zeilen}</table>" if zeilen else f'<p>{T("usb.nichts")}</p>'
        g, formular = z["geprueft"], ""
        if g and not g["typ"]:
            formular = self.kasten(T("usb.passt_nicht", chip=g["chip"]), True)
        elif g:
            ws = "".join(f'<option value="{e(w["id"])}">{e(w["symbol"])} {e(w["name"])}</option>' for w in fs.workspaces())
            formular = f"""<form method="post" action="{fs.adresse("/usb/starten")}"><input type="hidden" name="port" value="{e(g["port"])}">
<input type="hidden" name="mac" value="{e(g["mac"])}"><p>✅ {T("usb.passt", chip=e(g["chip"]), mac=e(g["mac"]))}</p>
<label>{T("sensor_name")}</label><input type="text" name="name" maxlength="40" required placeholder="{e(T("name_beispiel"))}">
<label>{T("art")}</label><select name="art">{"".join(f'<option value="{a}">{T("art." + a)}</option>' for a in ARTEN)}</select>
<label>{T("workspace")}</label><select name="workspace"><option value="">{T("ohne_workspace")}</option>{ws}</select>
<p class="klein">{T("usb.wlan", ssid=e(bereit["ssid"]))}</p>
<label style="display:block;margin:8px 0"><input type="checkbox" name="bestaetigt" value="1" required> <b>{T("usb.bestaetigen")}</b></label>
<label>{T("usb.passwort")}</label><input type="password" name="login_passwort" autocomplete="current-password" required>
<p><button class="gefahr">⚡ {T("usb.knopf")}</button></p></form>"""
        return fs.rahmen(T("usb.titel"), kopf + f'<div class="karte">{fehlt}{liste}{formular}</div>')
