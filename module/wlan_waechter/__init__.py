# WLAN-Wächter – Modul für FloraSpec: ESP32-Sensoren merken über WLAN-Funkwellen, ob ein Zelt offen steht oder sich im
# Raum etwas bewegt. Auswertung: waechter.py. Einrichten, Anlernen, USB: einstellen.py.
# Firmware: Quelltext in firmware/FloraSpecWaechter, fertig gebaut in firmware/ dieses Moduls.
from .einstellen import Einstellen
from .waechter import ARTEN, SENSOREN_MAX, STANDARD, Waechter, minuten


def einrichten(fs):
    fs.einstellungen(STANDARD)
    w = Waechter(fs, fs.groesse("bewegung", "g.bewegung", "", 1), fs.groesse("offen", "g.offen", "", 0))
    schalten = fs.recht("schalten", "recht.titel", "recht.text")
    o = Oberflaeche(fs, w, schalten)
    Einstellen(fs, w, o.formular, o.kasten)
    fs.menue("name", "/", symbol="📡", reihenfolge=420)
    fs.seite("/", lambda a: o.seite())
    fs.seite("/stand.json", lambda a: {"sensoren": {g["id"]: o.stand(g)[1] for g in fs.geraete()}})
    fs.post("/scharf", o.formular(o.scharf), recht=schalten)
    fs.post("/neu", o.formular(o.neu), recht="kameras")
    fs.post("/aendern", o.formular(o.aendern), recht="kameras")
    fs.post("/loeschen", o.formular(o.loeschen), recht="kameras")
    fs.post("/regeln", o.formular(o.regeln), recht="system")     # gelten für alle Sensoren
    fs.uebersicht("stand", "name", o.karte_workspace, ort="workspace")
    fs.uebersicht("stand", "name", o.karte_start)
    fs.karten(o.karten_einfach)
    fs.assistent_schritt("anlernen", "schritt.titel", "schritt.text", "/", recht="kameras")
    fs.geraetetyp("sensor", o.geraetestatus)
    fs.oeffentlich({"zelt_offen": w.zelt_offen})
    for key in ("wie", "welcher", "neu_lernen", "unterschied", "kamera", "falsch", "weg"):
        fs.faq(key, f"faq.{key}.f", f"faq.{key}.a")
    for key in ("start", "zelt", "raum"):
        fs.anleitung(key, f"anl.{key}.titel", f"anl.{key}.text")
    fs.aufgabe(w.schleife, "abfrage")


class Oberflaeche:
    def __init__(self, fs, w, schalten):
        self.fs, self.w, self.recht_schalten = fs, w, schalten

    # --- Anzeige
    def stand(self, g):
        """(Stufe, Text) – Stufe: gruen, gelb, rot, grau"""
        T, s = self.fs.T, self.w.zustand(g["id"])
        if s.fremd:
            return "rot", T("s.fremd")
        if s.online is None:
            return "grau", T("s.warte")
        if s.online is False:
            return "rot", T("s.weg")
        if g["einstellungen"].get("art") == "zelt":
            if s.zelt in ("zu", "offen"):
                return ("gelb", T("s.offen")) if s.zelt == "offen" else ("gruen", T("s.zu"))
            return "grau", T({"lernt": "s.lernt", "station": "s.station"}.get(s.zelt, "s.anlernen" if s.zelt in ("anlernen", "aus") else "s.unklar"))
        return ("gelb", T("s.bewegung")) if s.bewegung else ("gruen", T("s.ruhig"))

    def zeile(self, g):
        e, (stufe, text) = self.fs.e, self.stand(g)
        punkt = {"gruen": "🟢", "gelb": "🟡", "rot": "🔴", "grau": "⚪"}[stufe]
        scharf = f' · 🔔 {self.fs.T("scharf")}' if g["einstellungen"].get("scharf") else ""
        return f'<p>{punkt} <b>{e(g["name"])}</b>: {e(text)}<span class="klein">{scharf}</span></p>'

    def karte_workspace(self, wid):
        liste = [g for g in self.fs.geraete() if g.get("workspace") == wid]
        return (f'<div class="karte"><h3 style="margin-top:0"><a href="{self.fs.adresse("/")}">📡 {self.fs.T("name")}</a></h3>'
                + "".join(map(self.zeile, liste)) + "</div>") if liste else ""

    def karte_start(self):
        liste = self.fs.geraete()
        return (f'<div class="karte"><h3 style="margin-top:0"><a href="{self.fs.adresse("/")}">📡 {self.fs.T("name")}</a></h3>'
                + "".join(map(self.zeile, liste)) + "</div>") if liste else ""

    def karten_einfach(self):
        ampeln = []
        for g in self.fs.geraete():
            stufe, text = self.stand(g)
            ampeln.append({"name": g["name"], "stufe": stufe, "wort": text, "wert": "",
                           "tun": self.fs.T("tun." + stufe) if stufe in ("gelb", "rot") else ""})
        return [{"titel": self.fs.T("name"), "symbol": "📡", "ampeln": ampeln,
                 "knopf": {"text": self.fs.T("oeffnen"), "ziel": self.fs.adresse("/")}}] if ampeln else []

    def geraetestatus(self):
        erg = []
        for g in self.fs.geraete():
            (stufe, text), s = self.stand(g), self.w.zustand(g["id"])
            zeilen = [{"titel": self.fs.T("zustand"), "wert": text, "stufe": {"gruen": 0, "gelb": 1, "rot": 2}.get(stufe)},
                      {"titel": self.fs.T("adresse"), "wert": g["einstellungen"].get("adresse", "")}]
            if s.online and s.rssi is not None:
                zeilen.append({"titel": self.fs.T("empfang"), "wert": f"{s.rssi:.0f} dBm",
                               "stufe": 0 if s.rssi > -70 else 1 if s.rssi > -80 else 2,
                               "hinweis": "" if s.rssi > -70 else self.fs.T("empfang_tipp")})
            erg.append({"id": g["id"], "name": g["name"], "symbol": "📡", "zeilen": zeilen})
        return erg

    # --- Seite
    def kasten(self, text, fehler=False):
        return (f'<p style="border-left:4px solid var(--{"gefahr" if fehler else "plus"});padding:6px 10px"><b>{self.fs.e(text)}</b></p>' if text else "")

    def _wahl(self, name, werte, aktiv):
        e = self.fs.e
        return (f'<select name="{name}">' + "".join(f'<option value="{e(v)}"{" selected" if v == aktiv else ""}>{e(t)}</option>' for v, t in werte)
                + "</select>")

    def _haken(self, name, an, text):
        return f'<label style="display:block;margin:8px 0"><input type="checkbox" name="{name}" value="1"{" checked" if an else ""}> {text}</label>'

    def _workspace_wahl(self, aktiv=""):
        werte = [("", self.fs.T("ohne_workspace"))] + [(w["id"], f'{w["symbol"]} {w["name"]}') for w in self.fs.workspaces()]
        return f'<label>{self.fs.T("workspace")}</label>{self._wahl("workspace", werte, aktiv)}'

    def _sensor(self, g):
        fs, T, e, (stufe, text) = self.fs, self.fs.T, self.fs.e, self.stand(g)
        k, gid = g["einstellungen"], e(g["id"])
        ws = next((f'{w["symbol"]} {w["name"]}' for w in fs.workspaces() if w["id"] == g.get("workspace")), T("ohne_workspace"))
        scharf = bool(k.get("scharf"))
        return f"""<div class="karte" id="{gid}"><h3 style="margin-top:0">📡 {e(g["name"])}</h3>
<p style="font-size:20px"><b data-stand="{gid}">{e(text)}</b></p><p class="klein">{e(ws)} · {T("art." + k.get("art", "raum"))}</p>
<form method="post" action="{fs.adresse("/scharf")}"><input type="hidden" name="id" value="{gid}"><input type="hidden" name="an" value="{0 if scharf else 1}">
<button{' class="zweit"' if scharf else ""}>{"🔕 " + T("unscharf_machen") if scharf else "🔔 " + T("scharf_machen")}</button>
<span class="klein">{T("ist_scharf") if scharf else T("ist_unscharf")}</span></form>
<p><a href="{fs.adresse("/sensor")}?id={gid}"><button type="button" class="zweit">🎯 {T("einrichten")}</button></a>
<span class="klein">{T("einrichten_text." + k.get("art", "raum"))}</span></p>
<details><summary>✏ {T("bearbeiten")}</summary><form method="post" action="{fs.adresse("/aendern")}"><input type="hidden" name="id" value="{gid}">
<label>{T("sensor_name")}</label><input type="text" name="name" maxlength="40" required value="{e(g["name"])}">
<label>{T("adresse")}</label><input type="text" name="adresse" maxlength="63" required value="{e(k.get("adresse", ""))}">
<label>{T("art")}</label>{self._wahl("art", [(a, T("art." + a)) for a in ARTEN], k.get("art"))}{self._workspace_wahl(g.get("workspace", ""))}
<label>{T("passwort")}</label><input type="password" name="passwort" maxlength="64" autocomplete="new-password" placeholder="{e(T("passwort_da") if k.get("passwort") else "")}">
<p class="klein">{T("passwort_text")}</p>
<p><button>{T("speichern")}</button></p></form>
<form method="post" action="{fs.adresse("/loeschen")}"><input type="hidden" name="id" value="{gid}"><button class="gefahr">🗑 {T("entfernen")}</button></form></details></div>"""

    def seite(self, meldung="", fehler=False):
        fs, T, e, f = self.fs, self.fs.T, self.fs.e, self.fs.einstellung
        geraete = fs.geraete()
        kasten = self.kasten(meldung, fehler)
        neu = f"""<div class="karte" id="neu"><h3 style="margin-top:0">➕ {T("neu")}</h3><p><a href="{fs.adresse("/usb")}"><button type="button">🔌 {T("usb.titel")}</button></a></p><p class="klein">{T("usb.kurz")}</p>
<h4>{T("neu_vorhanden")}</h4><p class="klein">{T("neu_text")}</p>
<form method="post" action="{fs.adresse("/neu")}"><label>{T("adresse")}</label>
<input type="text" name="adresse" maxlength="63" required placeholder="192.168.178.50"><label>{T("sensor_name")}</label>
<input type="text" name="name" maxlength="40" placeholder="{e(T("name_beispiel"))}">{self._workspace_wahl()}<p><button>➕ {T("neu")}</button></p></form></div>"""
        zahlfeld = lambda n, lo, hi: f'<label>{T("r." + n)}</label><input type="number" name="{n}" min="{lo}" max="{hi}" required value="{int(f(n))}">'
        regeln = f"""<div class="karte" id="regeln"><h3 style="margin-top:0">🔔 {T("regeln")}</h3>
<form method="post" action="{fs.adresse("/regeln")}">{self._haken("zeitplan", f("zeitplan"), T("r.zeitplan"))}
<div style="display:flex;gap:12px;flex-wrap:wrap"><div><label>{T("r.von")}</label><input type="time" name="von" required value="{e(f("von"))}"></div>
<div><label>{T("r.bis")}</label><input type="time" name="bis" required value="{e(f("bis"))}"></div></div>
{zahlfeld("pause_min", 0, 1440)}{zahlfeld("offen_min", 0, 1440)}{self._haken("weg_melden", f("weg_melden"), T("r.weg_melden"))}{zahlfeld("weg_min", 1, 1440)}
<p><button>{T("speichern")}</button></p></form></div>"""
        skript = fs.skript("""(function(){setInterval(function(){if(document.hidden)return;fetch("%s").then(function(r){return r.json()}).then(function(d){
document.querySelectorAll("[data-stand]").forEach(function(x){var t=d.sensoren[x.dataset.stand];if(t)x.textContent=t})}).catch(function(){})},3000)})()""" % fs.adresse("/stand.json"))
        return fs.rahmen(T("name"), f'<div class="karte"><h2 style="margin-top:0">📡 {T("name")}</h2>{kasten}<p>{T("intro")}</p>'
                         f'<p class="klein">{T("grenzen")}</p></div>' + "".join(map(self._sensor, geraete)) + neu + regeln + (skript if geraete else ""))

    # --- Formulare
    def formular(self, fn):
        def lauf(a):
            wert = lambda k: str(a.form.get(k, "")).strip()
            try:
                fn(wert)
            except ValueError as ex:
                return self.seite(str(ex), True)
            return self.fs.umleiten("/")
        return lauf

    def scharf(self, wert):
        self.w.speichern(wert("id"), lambda k: k.update(scharf=wert("an") == "1"))

    def _doppelt(self, mac, ausser=""):
        if any(g["einstellungen"].get("mac") == mac and g["id"] != ausser for g in self.fs.geraete()):
            raise ValueError(self.fs.T("f.doppelt"))

    def _workspace(self, wert):
        wid = wert("workspace")
        if wid and wid not in [w["id"] for w in self.fs.workspaces()]:
            raise ValueError(self.fs.T("f.workspace"))
        return wid

    def neu(self, wert):
        if len(self.fs.geraete()) >= SENSOREN_MAX:
            raise ValueError(self.fs.T("f.zu_viele", n=SENSOREN_MAX))
        wid = self._workspace(wert)
        adresse, name, mac, art = self.w.pruefen(wert("adresse"))
        self._doppelt(mac)
        self.fs.geraet_speichern("sensor", name=wert("name")[:40] or name or adresse, symbol="📡", workspace=wid,
                                 einstellungen={"adresse": adresse, "mac": mac, "art": art, "scharf": False})
        self.w.neu_lesen.set()

    def aendern(self, wert):
        g, wid = self.w.finden(wert("id")), self._workspace(wert)
        neu = {"art": wert("art") if wert("art") in ARTEN else g["einstellungen"].get("art", "raum")}
        if wert("adresse") != g["einstellungen"].get("adresse"):
            neu["adresse"], _, neu["mac"], _ = self.w.pruefen(wert("adresse"))
            self._doppelt(neu["mac"], g["id"])
        if wert("passwort"):
            neu["passwort"] = self.fs.geheim(wert("passwort")[:64])
        self.w.speichern(g["id"], lambda k: k.update(neu), name=wert("name")[:40] or g["name"], workspace=wid)
        if neu["art"] != g["einstellungen"].get("art"):         # LED und MQTT des Sensors sollen dasselbe zeigen
            self.w.senden(self.w.finden(g["id"]), "/api/einstellungen", {"zeltAn": 1 if neu["art"] == "zelt" else 0})

    def loeschen(self, wert):
        self.fs.geraet_loeschen(self.w.finden(wert("id"))["id"])
        self.w.neu_lesen.set()

    def regeln(self, wert):
        neu = {"zeitplan": wert("zeitplan") == "1", "weg_melden": wert("weg_melden") == "1"}
        for k in ("von", "bis"):
            if minuten(wert(k)) is None:
                raise ValueError(self.fs.T("f.uhrzeit"))
            neu[k] = wert(k)
        for k, lo in (("pause_min", 0), ("offen_min", 0), ("weg_min", 1)):
            neu[k] = self.w.ganzzahl(wert(k), lo, 1440)
        self.fs.einstellungen_setzen(neu)
