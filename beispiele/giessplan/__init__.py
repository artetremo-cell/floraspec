# Beispielmodul „giessplan“ für FloraSpec – Vorlage für eigene Module (Anleitung: docs/MODULE-ENTWICKELN.md).
#
# Was es zeigt:
#   - Einstellungen mit Standardwerten + Einstellungs-Thema          (fs.einstellungen, fs.einstellungs_thema)
#   - eigene Daten im Datenordner des Moduls                          (fs.daten)
#   - Seite je Workspace mit Formular                                 (fs.seite/post(..., ebene="workspace"))
#   - Karte für die Einfache Ansicht (Daten statt HTML)               (fs.karten)
#   - Eintrag in die Zeitleiste, Meldung (ab Werk AUS)               (fs.zeitleiste, fs.benachrichtigen)
#   - tägliches Ereignis, eigenes Recht, Hilfe, Assistent-Schritt     (fs.ereignis, fs.recht, fs.faq, fs.assistent_schritt)
#
# Regeln für Module: nur `fs` benutzen (nicht in FloraSpec hineingreifen), Texte immer über fs.T() aus sprachen/,
# fremden Text in HTML immer mit fs.e() maskieren, Meldungen und Netzwerkzugriffe ab Werk aus.
import json
import threading
from datetime import date

_sperre = threading.Lock()


def einrichten(fs):
    fs.einstellungen({"tage": 3, "erinnern": False})          # Standardwerte; Meldungen ab Werk aus
    giessen = fs.recht("giessen", "recht.titel", "recht.text")  # Rolle „Gärtner“ kann es bekommen, ohne Einstellungen
    fs.menue("name", "/", symbol="💧", reihenfolge=650)
    fs.seite("/", lambda a: uebersicht(fs))                              # /m/giessplan/
    fs.seite("/", lambda a: seite(fs, a.workspace), ebene="workspace")  # /w/<workspace>/m/giessplan/
    fs.post("/gegossen", lambda a: gegossen(fs, a.workspace), recht=giessen, ebene="workspace")
    fs.post("/einstellungen", lambda a: einstellungen_speichern(fs, a), recht="system")
    fs.einstellungs_thema("plan", "thema.titel", lambda: einstellungs_karte(fs), symbol="💧", text="thema.text")
    fs.karten(lambda: karten(fs))
    fs.uebersicht("stand", "name", lambda wid: workspace_karte(fs, wid), ort="workspace")
    fs.ereignis("tag", lambda daten: erinnern(fs))
    fs.faq("was", "faq.was.frage", "faq.was.antwort")
    fs.assistent_schritt("plan", "schritt.titel", "schritt.text", "/", recht="system")


# --- Daten: {"<workspace-id>": "2026-12-19"} in <daten>/gegossen.json
def _lesen(fs):
    try:
        return json.loads((fs.daten / "gegossen.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _schreiben(fs, werte):
    fs.daten.mkdir(parents=True, exist_ok=True)
    tmp = fs.daten / "gegossen.json.tmp"
    tmp.write_text(json.dumps(werte), encoding="utf-8")
    tmp.replace(fs.daten / "gegossen.json")                    # erst ganz schreiben, dann tauschen


def tage_her(fs, wid):
    zuletzt = _lesen(fs).get(wid)
    try:
        return (date.today() - date.fromisoformat(zuletzt)).days
    except (TypeError, ValueError):
        return None


def stufe(fs, wid):
    """grün: im Plan, gelb: heute fällig, rot: überfällig, grau: noch nie eingetragen"""
    t, soll = tage_her(fs, wid), int(fs.einstellung("tage"))
    if t is None:
        return "grau", fs.T("nie")
    return ("gruen" if t < soll else "gelb" if t == soll else "rot"), fs.T("vor_tagen", tage=t)


# --- Oberfläche
def seite(fs, wid):
    s, text = stufe(fs, wid)
    inhalt = (f'<div class="karte"><h2 style="margin-top:0">💧 {fs.T("name")}</h2>'
              f'<p>{fs.T("zuletzt")}: <b>{fs.e(text)}</b> · {fs.T("plan", tage=fs.einstellung("tage"))}</p>'
              f'<form method="post" action="{fs.workspace_adresse(wid, "/gegossen")}">'
              f'<button type="submit">💧 {fs.T("gegossen")}</button></form></div>')
    return fs.rahmen(fs.T("name"), inhalt)


def uebersicht(fs):
    zeilen = []
    for ws in fs.workspaces():
        s, text = stufe(fs, ws["id"])
        zeilen.append(f'<li><a href="{fs.workspace_adresse(ws["id"], "/")}">{fs.e(ws["symbol"])} {fs.e(ws["name"])}</a>'
                      f' – {fs.e(text)}</li>')
    inhalt = (f'<div class="karte"><h2 style="margin-top:0">💧 {fs.T("name")}</h2>'
              f'<p>{fs.T("plan", tage=fs.einstellung("tage"))} · <a href="/system#m-giessplan-plan">{fs.T("thema.titel")}</a></p>'
              + (f'<ul>{"".join(zeilen)}</ul>' if zeilen else f'<p>{fs.T("keine_workspaces")}</p>') + '</div>')
    return fs.rahmen(fs.T("name"), inhalt)


def workspace_karte(fs, wid):
    s, text = stufe(fs, wid)
    zeichen = {"gruen": "✅", "gelb": "⚠️", "rot": "‼️", "grau": "–"}[s]
    return (f'<div class="karte"><h3 style="margin-top:0">💧 {fs.T("name")}</h3><p>{zeichen} {fs.e(text)}</p>'
            f'<p><a href="{fs.workspace_adresse(wid, "/")}">{fs.T("oeffnen")}</a></p></div>')


def karten(fs):
    """Einfache Ansicht: eine Karte mit einer Ampel je Workspace (der Kern zeichnet sie, auch in der App)."""
    ampeln = []
    for ws in fs.workspaces():
        s, text = stufe(fs, ws["id"])
        ampeln.append({"name": ws["name"], "stufe": s, "wort": text,
                       "tun": fs.T("tun") if s in ("gelb", "rot") else ""})
    if not ampeln:
        return []
    return [{"titel": fs.T("name"), "symbol": "💧", "ampeln": ampeln,
             "knopf": {"text": fs.T("oeffnen"), "ziel": fs.workspace_adresse(fs.workspaces()[0]["id"], "/")}}]


def einstellungs_karte(fs):
    an = " checked" if fs.einstellung("erinnern") else ""
    return (f'<div class="karte"><form method="post" action="{fs.adresse("/einstellungen")}">'
            f'<label>{fs.T("tage")}</label><input type="number" name="tage" min="1" max="30" value="{int(fs.einstellung("tage"))}">'
            f'<label><input type="checkbox" name="erinnern" value="1"{an}> {fs.T("erinnern")}</label>'
            f'<button type="submit">{fs.T("speichern")}</button></form></div>')


# --- Formulare
def gegossen(fs, wid):
    with _sperre:
        werte = _lesen(fs)
        werte[wid] = date.today().isoformat()
        _schreiben(fs, werte)
    fs.zeitleiste(wid, fs.T("zeitleiste"))
    return fs.umleiten(fs.workspace_adresse(wid, "/"), ausserhalb=True)


def einstellungen_speichern(fs, anfrage):
    try:
        tage = min(30, max(1, int(anfrage.form.get("tage", "3"))))
    except ValueError:
        tage = 3
    fs.einstellungen_setzen({"tage": tage, "erinnern": anfrage.form.get("erinnern") == "1"})
    return fs.umleiten("/system#m-giessplan-plan", ausserhalb=True)


# --- Hintergrund: einmal am Tag (Ereignis „tag“), nur wenn eingeschaltet
def erinnern(fs):
    if not fs.einstellung("erinnern"):
        return
    for ws in fs.workspaces():
        if stufe(fs, ws["id"])[0] == "rot":
            fs.benachrichtigen(fs.T("meldung_titel"), fs.T("meldung_text", workspace=ws["name"]), workspace=ws["id"])
