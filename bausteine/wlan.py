# Baustein von Planty healthcare: WLAN der Kameras: Netze suchen, speichern.
# Kein eigenständiges Modul: planty.py lädt alle Bausteine der Reihe nach in einen gemeinsamen
# Namensraum (wie früher die eine große Datei). Reihenfolge und Übersicht: bausteine/README.md

WLAN_SUCHE_S = 20


def _nmcli_felder(zeile):
    """nmcli -t trennt mit „:“ und schreibt „\\:“ für Doppelpunkte im Namen."""
    teile, akt, i = [], "", 0
    while i < len(zeile):
        z = zeile[i]
        if z == "\\" and i + 1 < len(zeile):
            akt += zeile[i + 1]
            i += 2
            continue
        if z == ":":
            teile.append(akt)
            akt = ""
        else:
            akt += z
        i += 1
    return teile + [akt]


def wlan_netze_lesen(art, text):
    """Ausgabe von nmcli bzw. netsh → [{"ssid", "signal", "sicher", "ghz24"}], stärkstes zuerst, je Name einmal."""
    netze = {}

    def dazu(ssid, signal, sicher, ghz24):
        if not ssid or len(ssid.encode()) > 32:
            return
        n = netze.setdefault(ssid, {"ssid": ssid, "signal": 0, "sicher": sicher, "ghz24": False})
        n["signal"] = max(n["signal"], signal)
        n["ghz24"] = n["ghz24"] or ghz24
        n["sicher"] = n["sicher"] or sicher
    if art == "nmcli":
        for zeile in text.splitlines():
            f = _nmcli_felder(zeile)
            if len(f) < 4:
                continue
            ssid, signal, sicher, freq = f[0], f[1], f[2], f[3]
            m = re.match(r"(\d+)", freq.strip())
            dazu(ssid, int(signal) if signal.isdigit() else 0, sicher not in ("", "--"),
                 bool(m) and int(m.group(1)) < 3000)
    else:                                   # netsh wlan show networks mode=bssid (Beschriftungen je nach Sprache)
        ssid, sicher = None, False
        for zeile in text.splitlines():
            m = re.match(r"^SSID \d+\s*:\s?(.*)$", zeile.strip())
            if m:
                ssid, sicher = m.group(1).strip(), False
                continue
            if ssid is None:
                continue
            m = re.match(r"^(?:Authentifizierung|Authentication|Authentification|Autenticación)\s*:\s*(.*)$", zeile.strip())
            if m:
                sicher = m.group(1).strip().lower() not in ("offen", "open", "ouvrir", "abierta")
                continue
            m = re.match(r"^Signal\s*:\s*(\d+)\s*%", zeile.strip())
            if m:
                signal = int(m.group(1))
                dazu(ssid, signal, sicher, False)
                continue
            m = re.match(r"^(?:Kanal|Channel|Canal|Canale)\s*:\s*(\d+)", zeile.strip())
            if m and ssid in netze:
                netze[ssid]["ghz24"] = netze[ssid]["ghz24"] or int(m.group(1)) <= 14
    return sorted(netze.values(), key=lambda n: (-n["ghz24"], -n["signal"], n["ssid"].lower()))


def wlan_netze():
    """Sichtbare WLANs dieses Rechners (Linux/Pi: NetworkManager, Windows: netsh). Fehler → {"fehler": …}."""
    if os.name == "nt":
        befehl, art = ["netsh", "wlan", "show", "networks", "mode=bssid"], "netsh"
    elif shutil.which("nmcli"):
        befehl, art = ["nmcli", "-t", "-f", "SSID,SIGNAL,SECURITY,FREQ", "dev", "wifi", "list", "--rescan", "auto"], "nmcli"
    else:
        return {"fehler": T("wlan.suche_nicht_moeglich"), "netze": []}
    try:
        r = subprocess.run(befehl, capture_output=True, timeout=WLAN_SUCHE_S, **OHNE_FENSTER)
    except (OSError, subprocess.TimeoutExpired):
        return {"fehler": T("wlan.suche_fehler"), "netze": []}
    text = r.stdout.decode("utf-8", "replace") if art == "nmcli" else r.stdout.decode(
        "utf-8" if r.stdout.startswith(b"\xef\xbb\xbf") else "oem" if os.name == "nt" else "utf-8", "replace")
    netze = wlan_netze_lesen(art, text)
    if r.returncode and not netze:
        return {"fehler": T("wlan.suche_fehler"), "netze": []}
    return {"netze": netze[:40]}


WLAN_JS = """<script>(function(){var k=document.currentScript.closest(".karte");
var pw=k.querySelector("input[name=wlan_passwort]"),zeigen=k.querySelector(".wlan-zeigen"),warn=k.querySelector(".wlan-warn");
zeigen.addEventListener("change",function(){pw.type=zeigen.checked?"text":"password";warn.hidden=!zeigen.checked});
var knopf=k.querySelector(".wlan-suchen"),liste=k.querySelector(".wlan-liste"),ssid=k.querySelector("input[name=ssid]");
knopf.addEventListener("click",function(){knopf.disabled=true;liste.textContent=knopf.dataset.laeuft;
fetch("/wlan/netze.json",{cache:"no-store",credentials:"same-origin"}).then(function(r){return r.json()}).then(function(d){
liste.textContent="";if(d.fehler){liste.textContent=d.fehler}else if(!d.netze.length){liste.textContent=knopf.dataset.keine}
d.netze.forEach(function(n){var b=document.createElement("button");b.type="button";b.className="tb-knopf";
b.textContent=(n.sicher?"🔒 ":"")+n.ssid+" · "+n.signal+" %"+(n.ghz24?"":" · "+knopf.dataset.nur5);b.disabled=!n.ghz24;
b.addEventListener("click",function(){ssid.value=n.ssid;pw.focus()});liste.appendChild(b)})})
.catch(function(){liste.textContent=knopf.dataset.fehler}).finally(function(){knopf.disabled=false})})})()</script>"""


def wlan_karte(meldung="", fehler=False, zurueck="/usb"):
    """Einrichtungsmaske fürs WLAN der Kameras. Das Passwort wird nie angezeigt und nur verschlüsselt gespeichert;
    ändern oder löschen nur mit dem aktuellen Planty-Passwort."""
    e = html.escape
    w = lade_wlan()
    if meldung:
        farbe = "var(--gefahr)" if fehler else "var(--plus)"
        meldung = f'<p style="border-left:4px solid {farbe};padding:6px 10px;background:var(--bg)"><b>{e(meldung)}</b></p>'
    stand = (T("wlan.stand", ssid=e(w["ssid"]), datum=e(datum_zeit_kurz(w["geaendert"])) if w.get("geaendert") else "–")
             if w.get("ssid") else T("wlan.stand_leer"))
    loeschen = (f'<button class="gefahr" name="aktion" value="loeschen" formnovalidate '
                f'onclick="return confirm({e(json.dumps(T("wlan.loeschen_frage")))})">{T("wlan.loeschen")}</button>'
                if w.get("ssid") else "")
    return f"""<div class="karte" id="wlan"><h3 style="margin-top:0">📶 {T("wlan.titel")}{hilfe_knopf("wlan")}</h3>{meldung}
<p>{stand}</p>
<form method="post" action="/wlan" autocomplete="off"><input type="hidden" name="zurueck" value="{e(zurueck)}">
<label>{T("usb.ssid")}</label><input type="text" name="ssid" value="{e(w.get("ssid", ""))}" maxlength="32" required>
<p style="margin:6px 0"><button type="button" class="wlan-suchen" data-laeuft="{e(T("wlan.suche_laeuft"))}" data-keine="{e(T("wlan.suche_keine"))}"
 data-fehler="{e(T("wlan.suche_fehler"))}" data-nur5="{e(T("wlan.nur_5ghz"))}">📡 {T("wlan.suchen")}</button>
<span class="klein">{T("wlan.suchen_hilfe")}</span></p><div class="wlan-liste klein" style="display:flex;flex-wrap:wrap;gap:6px"></div>
<label>{T("usb.wlan_passwort")}</label><input type="password" name="wlan_passwort" maxlength="63" autocomplete="new-password"
 spellcheck="false" autocapitalize="off" placeholder="{e(T("usb.wlan_gespeichert") if w.get("passwort") else "")}">
<label style="font-weight:normal"><input type="checkbox" class="wlan-zeigen"> 👁 {T("wlan.zeigen")}</label>
<div class="klein minus wlan-warn" hidden>⚠ {T("wlan.zeigen_warnung")}</div>
<label>{T("usb.login_passwort")}</label><input type="password" name="login_passwort" autocomplete="current-password" required>
<p class="klein">{T("wlan.hilfe")}</p>
<p><button name="aktion" value="speichern">{T("knopf.speichern")}</button> {loeschen}</p></form>{WLAN_JS}</div>"""


def wlan_speichern(form, ip):
    wert = lambda k: form.get(k, [""])[0]
    login_bestaetigen(ip, wert("login_passwort"))
    if wert("aktion") == "loeschen":
        with config_sperre:
            roh = lade_gesamt()
            roh.pop("wlan", None)
            speichere_gesamt(roh)
        melde("WLAN der Kameras gelöscht")
        return T("wlan.geloescht")
    ssid, pw = wert("ssid").strip(), wert("wlan_passwort")
    alt = lade_wlan()
    if not 1 <= len(ssid.encode()) <= 32:
        raise ValueError(T("usb.ssid_fehlt"))
    if not pw and ssid == alt.get("ssid"):
        pw = alt.get("passwort", "")          # leer = gespeichertes Passwort behalten
    if pw and not 8 <= len(pw) <= 63:
        raise ValueError(T("usb.wlan_passwort_laenge"))
    with config_sperre:
        roh = lade_gesamt()
        roh["wlan"] = {"ssid": ssid, "passwort": pw, "geaendert": datetime.now().replace(microsecond=0).isoformat()}
        speichere_gesamt(roh)
    melde("WLAN der Kameras geändert")                # Name und Passwort nie ins Protokoll
    return T("wlan.gespeichert")
