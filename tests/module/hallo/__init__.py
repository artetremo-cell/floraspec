# Testmodul „hallo“ – zeigt jeden Einhängepunkt von API 1 einmal. Vorlage für eigene Module.
import time

from . import zaehler           # relative Importe innerhalb des Moduls gehen


def einrichten(fs):
    fs.einstellungen({"gruss": "Hallo"})
    fs.menue("menue", "/", symbol="👋")
    fs.seite("/", lambda a: seite(fs, a))
    fs.seite("/stand.json", lambda a: {"takte": zaehler.TAKTE["n"], "gruss": fs.einstellung("gruss")})
    aendern = fs.recht("gruss_aendern", "recht.titel", "recht.text")
    fs.post("/gruss", lambda a: gruss_speichern(fs, a), recht=aendern)
    fs.oeffentlich({"gruss": lambda: fs.einstellung("gruss")})
    fs.einstellungs_thema("gruss", "thema.titel", lambda: karte(fs), symbol="👋", text="thema.text")
    fs.uebersicht("karte", "menue", lambda: f'<div class="karte" id="hallo-karte">👋 {fs.e(fs.einstellung("gruss"))}</div>')
    fs.uebersicht("kachel", "thema.titel", lambda kid: f'<div class="kachel" id="hallo-kachel-{kid}">👋 {zaehler.TAKTE["n"]}</div>',
                  ort="kacheln")
    fs.karten(lambda: [{"titel": fs.T("menue"), "symbol": "👋", "untertitel": fs.einstellung("gruss"),
                        "ampeln": [{"name": fs.T("takt"), "stufe": "gruen" if zaehler.TAKTE["n"] else "gelb",
                                    "wert": str(zaehler.TAKTE["n"]), "wort": fs.T("laeuft"), "tun": fs.T("tun")}],
                        "knopf": {"text": fs.T("oeffnen"), "ziel": fs.adresse("/")}}])
    fs.geraetetyp("test", lambda: [{"id": "1", "name": "Hallo-Gerät", "symbol": "👋", "zeilen": [
        {"titel": fs.T("takt"), "wert": str(zaehler.TAKTE["n"]), "stufe": 0},
        {"titel": fs.T("gruss"), "wert": fs.einstellung("gruss"), "hinweis": fs.T("tun")}]}])
    fs.faq("was", "faq.was.frage", "faq.was.antwort")
    fs.anleitung("schritte", "anl.titel", "anl.text")
    fs.aufgabe(lambda: takt(fs), "takt")


def takt(fs):
    while True:
        zaehler.TAKTE["n"] += 1
        time.sleep(1)


def karte(fs):
    return (f'<div class="karte"><h3 style="margin-top:0">👋 {fs.T("thema.titel")}</h3>'
            f'<form method="post" action="{fs.adresse("/gruss")}"><label>{fs.T("gruss")}</label>'
            f'<input name="gruss" value="{fs.e(fs.einstellung("gruss"))}" maxlength="40">'
            f'<button type="submit">{fs.T("speichern")}</button></form></div>')


def seite(fs, anfrage):
    inhalt = (f'<div class="karte"><h2>👋 {fs.e(fs.einstellung("gruss"))}</h2>'
              f'<p>{fs.T("text", takte=zaehler.TAKTE["n"])}</p>'
              f'<form method="post" action="{fs.adresse("/gruss")}"><label>{fs.T("gruss")}</label>'
              f'<input name="gruss" value="{fs.e(fs.einstellung("gruss"))}" maxlength="40">'
              f'<button type="submit">{fs.T("speichern")}</button></form></div>')
    return fs.rahmen(fs.T("menue"), inhalt)


def gruss_speichern(fs, anfrage):
    fs.einstellungen_setzen({"gruss": anfrage.form.get("gruss", "")[:40] or "Hallo"})
    fs.ausloesen("gespeichert", gruss=fs.einstellung("gruss"))
    return fs.umleiten("/")
