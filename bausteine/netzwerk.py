# Baustein von FloraSpec: Netzwerk: Zugriff im WLAN.
# Kein eigenständiges Modul: floraspec.py lädt alle Bausteine der Reihe nach in einen gemeinsamen
# Namensraum (wie früher die eine große Datei). Reihenfolge und Übersicht: bausteine/README.md

def netz_adressen():
    """Adressen, unter denen Handy oder Laptop im WLAN FloraSpec erreichen (wenn freigegeben)."""
    port = web_config()["web_port"]
    art = "https" if TLS["an"] else "http"
    erg = [f"{art}://{socket.gethostname()}.local:{port}"]
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("10.254.254.254", 1))          # UDP: es wird nichts gesendet, nur die eigene IP ermittelt
            ip = s.getsockname()[0]
        if not ip.startswith("127."):
            erg.append(f"{art}://{ip}:{port}")
    except OSError:
        pass
    return erg


def im_wlan():
    return web_config()["web_adresse"] not in ("127.0.0.1", "localhost", "::1")


def netz_status(einstellungen="/einstellungen"):
    """Zeile für die Übersicht: Zugriff im WLAN an (mit den Adressen für Handy/Laptop) oder aus."""
    if im_wlan():
        adressen = " · ".join(f'<a href="{a}"><code>{a}</code></a>' for a in netz_adressen())
        text = T("netz.status_an", adressen=adressen)
        farbe = "var(--plus)"
    else:
        text = T("netz.status_aus")
        farbe = "var(--linie)"
    aendern = f' <a href="{einstellungen}#netzwerk" class="klein">{T("netz.status_aendern")}</a>' if einstellungen else ""
    return (f'<div class="karte" data-wlan="{"an" if im_wlan() else "aus"}" '
            f'style="border-left:4px solid {farbe};padding-top:10px;padding-bottom:10px">'
            f'{text}{aendern}</div>')


def netz_karte(meldung=""):
    """Schalter: FloraSpec auch von anderen Geräten im WLAN erreichbar (gilt für alle Kameras)."""
    an = im_wlan()
    adressen = " · ".join(f'<a href="{a}">{a}</a>' for a in netz_adressen())
    stand = T("netz.stand_an", adressen=adressen) if an else T("netz.stand_aus")
    if meldung:
        meldung = (f'<p style="border-left:4px solid var(--plus);padding:6px 10px;background:var(--bg)">'
                   f'<b>{html.escape(meldung)}</b></p>')
    return f"""<div class="karte" id="netzwerk"><h3 style="margin-top:0">{T("netz.titel")}{hilfe_knopf("netz")}</h3>
{meldung}<p>{stand}</p>
<form method="post" action="/netzwerk#netzwerk"
 onsubmit="return confirm({html.escape(json.dumps(T("netz.frage")))})">
<label><input type="checkbox" name="wlan" {"checked" if an else ""}> {T("netz.schalter")}</label>
<p class="klein">{T("netz.hilfe")}</p>
<p><button>{T("knopf.speichern")}</button></p></form>
<p><a href="/zertifikat"><button type="button">🔏 {T("zert.zur_seite")}</button></a></p></div>"""
