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


# ------------------------------------------------------------------ Geräte im Heimnetz (Steckdosen, Module über fs.lan_json)
class TuyaFehler(Exception):
    pass


def steckdose_ip_im_lan(adresse):
    """Shelly/Tasmota: Adresse → IPv4 im eigenen Netz (privat oder Link-Local, nicht dieser Rechner, nicht Internet).
    Sonst ValueError – so lässt sich FloraSpec nicht als Sprungbrett zu fremden Diensten benutzen."""
    try:
        ip = ipaddress.ip_address(socket.getaddrinfo(adresse, 80, socket.AF_INET, socket.SOCK_STREAM)[0][4][0])
    except (OSError, IndexError, ValueError):
        raise OSError(T("st.fehler_keine_antwort")) from None
    if not (ip.is_private or ip.is_link_local) or ip.is_loopback or ip.is_unspecified or ip.is_multicast:
        raise ValueError(T("st.fehler_nur_lan"))
    return str(ip)


LAN_PORT = 80


def _st_http(adresse, pfad, timeout=5):
    """JSON-Objekt von der Steckdose. Alles andere (kaputte HTTP-Antwort, Liste, Text) → OSError/ValueError, damit die
    Schleife es als „nicht erreichbar“ zählt statt den alten Zustand stehen zu lassen.
    Ohne Weiterleitungen (eine Antwort „302 → http://127.0.0.1:…“ schickte FloraSpec sonst an beliebige Adressen und
    Ports) und mit Gesamtfrist (ein Gerät, das Kopfzeilen tröpfelt, hielte sonst die Steckdosen-Schleife fest)."""
    ip = steckdose_ip_im_lan(adresse)
    verb = http.client.HTTPConnection(ip, LAN_PORT, timeout=timeout)
    abgelaufen = threading.Event()

    def abbrechen():
        abgelaufen.set()
        s = verb.sock
        if s:
            try:
                s.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
    wecker = threading.Timer(2 * timeout, abbrechen)
    wecker.daemon = True
    wecker.start()
    try:
        verb.request("GET", pfad, headers={"User-Agent": "floraspec", "Host": adresse})
        r = verb.getresponse()
        if r.status != 200:
            raise OSError(f"HTTP {r.status} {r.reason}"[:100])
        roh = r.read(65536)
    except (http.client.HTTPException, OSError):
        raise OSError(T("st.fehler_keine_antwort")) from None   # ohne Einzelheiten (kein Port-Scanner über FloraSpec)
    finally:
        wecker.cancel()
        verb.close()
    if abgelaufen.is_set():                     # abgeschnittene Antwort zählt nicht
        raise OSError(T("st.fehler_keine_antwort"))
    try:
        j = json.loads(roh or b"{}")
    except RecursionError:                      # „[[[[…“ – zählt wie jede andere unbrauchbare Antwort
        j = None
    if not isinstance(j, dict):
        raise ValueError(T("st.fehler_antwort"))
    return j
