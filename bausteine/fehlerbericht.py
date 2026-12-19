# Baustein von FloraSpec: Fehlerbericht.
# Kein eigenständiges Modul: floraspec.py lädt alle Bausteine der Reihe nach in einen gemeinsamen
# Namensraum (wie früher die eine große Datei). Reihenfolge und Übersicht: bausteine/README.md

# FloraSpec stellt einen Bericht zusammen (System, Version, geschwärztes Protokoll) – verschickt aber nichts selbst:
# Der Browser öffnet das Ziel bzw. kopiert den Text. Weiteres Ziel (z. B. neues soziales Netzwerk): Eintrag ergänzen.
#   art "github":    öffnet das Issue-Formular .github/ISSUE_TEMPLATE/bug.yml vorausgefüllt
#   art "kopieren":  kopiert den Bericht als Text (max Zeichen) und öffnet url; Protokoll als Datei anhängen
MELDEWEGE = [
    {"id": "github", "name": "GitHub", "symbol": "🐙", "art": "github", "url": REPO_URL + "/issues/new"},
    {"id": "discord", "name": "Discord", "symbol": "💬", "art": "kopieren", "max": 2000,
     "url": "https://discord.com/channels/1578478940560031849/1578489763307196557"},
]
# gleiche Texte wie die Auswahl im GitHub-Formular (bug.yml), damit das Vorausfüllen passt
FB_SYSTEME = ("Windows (Installer)", "Linux", "Raspberry Pi", "Anderes / Other")
FB_BEREICHE = ("Installation / Start", "Weboberfläche / Web interface", "Kamera / Camera (USB, WLAN, Firmware)",
               "Messung / Measurement", "Warnungen, Telegram / Warnings, Telegram", "Konten, Login / Accounts, login",
               "Durchgänge, Tagebuch / Cycles, diary", "Anderes / Other")
FB_ZEILEN = 150                  # je Protokolldatei
_FB_MUSTER = [
    (re.compile(r"\b\d{5,}:[A-Za-z0-9_-]{30,}"), "<token>"),                              # Telegram-Bot-Token
    (re.compile(r"(//)[^/\s:@]+:[^/\s@]+@"), r"\1<zugang>@"),                              # http://name:pw@…
    (re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+"), "<e-mail>"),
    (re.compile(r"\b(?:[0-9A-Fa-f]{2}:){7,}[0-9A-Fa-f]{2}…?"), "<fingerabdruck>"),
    (re.compile(r"\b(?:[0-9A-Fa-f]{2}[:-]){5}[0-9A-Fa-f]{2}\b"), "<mac>"),
    (re.compile(r"(?<![\d.])(?!127\.0\.0\.1(?![\d.])|0\.0\.0\.0(?![\d.]))(?:\d{1,3}\.){3}\d{1,3}(?![\d.])"), "<ip>"),
    (re.compile(r"(?<![\w:])[0-9A-Fa-f]{0,4}(?::[0-9A-Fa-f]{0,4}){2,7}(?![\w:])"),
     lambda m: "<ip>" if ("::" in m.group(0) and len(m.group(0)) > 2) or m.group(0).count(":") >= 4 else m.group(0)),
    (re.compile(r"\b[A-Za-z0-9-]+\.(?:local|lan|home|internal|localdomain|fritz\.box)\b", re.I), "<host>"),
    (re.compile(r"(/home/|/Users/|\\Users\\)[^/\\\s]+"), r"\1<benutzer>"),
    (re.compile(r"(Chat gefunden \()[^)]*\)"), r"\1<name>)"),
]


def schwaerzen(text):
    """Ersetzt Persönliches im Protokoll durch Platzhalter (IP, MAC, Rechnername, Benutzerordner, Token …)."""
    try:
        heim = str(Path.home())
        if len(heim) > 3:
            text = text.replace(heim, "~")
    except RuntimeError:
        pass
    for muster, ersatz in _FB_MUSTER:
        text = muster.sub(ersatz, text)
    text = text.replace("<ip><ip>", "<ip>")              # ::ffff:1.2.3.4
    rechner = socket.gethostname().split(".")[0]
    if len(rechner) >= 4 and rechner.casefold() not in ("floraspec", "planty", "localhost", "healthcare"):
        text = re.sub(rf"(?<![\w-]){re.escape(rechner)}(?![\w-])", "<rechner>", text, flags=re.I)
    return text


@functools.lru_cache(maxsize=1)
def floraspec_version():
    """Version aus dem Installer, sonst git describe (Git-Klon), sonst leer."""
    if isinstance(INSTALLIERT, dict) and INSTALLIERT.get("version"):
        return str(INSTALLIERT["version"])
    if (BASIS / ".git").exists():
        try:
            def git(*a):
                return subprocess.run(["git", "-C", str(BASIS), *a], capture_output=True, text=True, timeout=5,
                                      creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout.strip()
            v = git("describe", "--tags", "--always", "--dirty")
            if v:
                return f"{v} ({git('log', '-1', '--format=%cs')})"
        except (OSError, subprocess.SubprocessError):
            pass
    return ""


def system_angaben():
    """(Auswahl fürs GitHub-Formular, Klartext) – z. B. ("Raspberry Pi", "Raspberry Pi 4 Model B · Debian 12 · aarch64")."""
    import platform
    maschine = platform.machine()
    if os.name == "nt":
        rel, ver = platform.win32_ver()[:2]
        try:
            if rel == "10" and int(ver.split(".")[2]) >= 22000:
                rel = "11"
        except (IndexError, ValueError):
            pass
        return FB_SYSTEME[0], f"Windows {rel} (Build {ver}) · {maschine}"
    if sys.platform == "darwin":
        return FB_SYSTEME[3], f"macOS {platform.mac_ver()[0]} · {maschine}"
    name = platform.platform(terse=True)
    try:
        for zeile in Path("/etc/os-release").read_text(encoding="utf-8", errors="replace").splitlines():
            if zeile.startswith("PRETTY_NAME="):
                name = zeile.split("=", 1)[1].strip().strip('"')
    except OSError:
        pass
    try:
        modell = Path("/proc/device-tree/model").read_bytes().rstrip(b"\0").decode(errors="replace").strip()
    except OSError:
        modell = ""
    if modell.startswith("Raspberry Pi"):
        return FB_SYSTEME[2], f"{modell} · {name} · {maschine}"
    return FB_SYSTEME[1], f"{name} · {maschine}"


def kameras_angaben():
    """Eine Zeile je Kamera: Sensor, Chip, Firmware, Modus – ohne Namen und Adressen."""
    teile = []
    for kam in KAMERAS.values():
        token = _aktuell.set(kam)
        try:
            info = kamera_info()
            modus = lade_config().get("modus", "pflanzen")
        except Exception:
            info, modus = {}, "?"
        finally:
            _aktuell.reset(token)
        werte = [str(info[k]) for k in ("sensor", "chip", "firmware") if info.get(k)]
        teile.append(f"{kam.id}: " + " · ".join(werte + [modus]))
    return "; ".join(teile) or T("fb.keine_kamera")


def protokoll_auszug():
    """Letzte Zeilen aller Protokolle (allgemein + je Kamera), geschwärzt."""
    teile = []
    quellen = [("floraspec.log", GLOBAL_LOGDATEI)] + [(f"kameras/{k.id}/floraspec.log", k.logdatei) for k in KAMERAS.values()]
    for titel, datei in quellen:
        try:
            with datei.open(encoding="utf-8", errors="replace") as f:
                zeilen = "".join(deque(f, maxlen=FB_ZEILEN)).rstrip("\n")
        except OSError:
            continue
        if zeilen:
            teile.append(f"===== {titel} =====\n{zeilen}")
    return schwaerzen("\n\n".join(teile))


def meldeweg_hinweis(w):
    if w["id"] == "github":
        return T("fb.ziel_github")
    if w["id"] == "discord":
        return T("fb.ziel_discord")
    return T("fb.ziel_kopieren", name=html.escape(w["name"]))


def seite_fehlerbericht():
    import platform
    e = html.escape
    art, detail = system_angaben()
    version = floraspec_version()
    try:
        import PIL
        pillow = PIL.__version__
    except Exception:
        pillow = "?"
    installation = (T("fb.inst_installer") if isinstance(INSTALLIERT, dict) else
                    T("fb.inst_git") if (BASIS / ".git").exists() else T("fb.inst_ordner"))
    floraspec = f"{version or T('fb.version_unbekannt')} · {installation} · Python {platform.python_version()} · Pillow {pillow}"
    kameras = kameras_angaben()
    daten = {"art": art, "detail": detail, "version": version, "floraspec": floraspec, "kameras": kameras,
             "wege": MELDEWEGE, "t": {
                 "fehlt": T("fb.fehlt"), "gekuerzt": T("fb.gekuerzt"), "log_datei": T("fb.log_datei"),
                 "md_system": T("fb.md_system"), "md_floraspec": T("fb.md_floraspec"), "md_kameras": T("fb.md_kameras"),
                 "md_bereich": T("fb.md_bereich"), "f_was": T("fb.f_was"), "f_erwartet": T("fb.f_erwartet"),
                 "f_schritte": T("fb.f_schritte"), "nicht_kopiert": T("fb.nicht_kopiert")},
             "kopiert": T("fb.kopiert"), "zu_lang": T("fb.zu_lang")}
    js_daten = json.dumps(daten, ensure_ascii=False).replace("<", "\\u003c")
    bereiche = "".join(f"<option>{e(b)}</option>" for b in FB_BEREICHE)
    ziele = "".join(
        f'<div style="margin:10px 0"><button type="button" {bei_ereignis("click", "fbSenden", i)}>{e(w["symbol"])} '
        f'{T("fb.knopf_ziel", name=e(w["name"]))}</button><div class="klein">'
        f'{meldeweg_hinweis(w)}'
        f'</div></div>' for i, w in enumerate(MELDEWEGE))
    feld = 'style="width:100%;box-sizing:border-box"'
    inhalt = f"""<div class="karte"><h3 style="margin-top:0">{T("fb.titel")}</h3>
<p>{T("fb.intro")}</p>
<table class="klein"><tr><th style="text-align:left">{T("fb.md_system")}</th><td>{e(detail)}</td></tr>
<tr><th style="text-align:left">{T("fb.md_floraspec")}</th><td>{e(floraspec)}</td></tr>
<tr><th style="text-align:left">{T("fb.md_kameras")}</th><td>{e(kameras)}</td></tr></table></div>
<div class="karte">
<p><label>{T("fb.f_titel")}<br><input id="fb-titel" {feld} maxlength="120" placeholder="{e(T("fb.f_titel_ph"))}"></label></p>
<p><label>{T("fb.f_bereich")}<br><select id="fb-bereich" multiple size="{len(FB_BEREICHE)}" {feld}>{bereiche}</select></label></p>
<p><label>{T("fb.f_was")}<br><textarea id="fb-was" rows="5" {feld}></textarea></label></p>
<p><label>{T("fb.f_erwartet")}<br><textarea id="fb-erwartet" rows="3" {feld}></textarea></label></p>
<p><label>{T("fb.f_schritte")}<br><textarea id="fb-schritte" rows="4" {feld} placeholder="1. …&#10;2. …"></textarea></label></p></div>
<div class="karte"><h3 style="margin-top:0">{T("fb.log_titel")}</h3>
<p><label><input type="checkbox" id="fb-log-an" checked> {T("fb.log_an")}</label></p>
<p class="klein">{T("fb.log_hinweis")}</p>
<textarea id="fb-log" rows="14" spellcheck="false" style="width:100%;box-sizing:border-box;font-family:monospace;font-size:12px">{e(protokoll_auszug())}</textarea>
<p><button type="button" {bei_ereignis("click", "fbLogSpeichern")}>{T("fb.log_laden")}</button></p></div>
<div class="karte"><h3 style="margin-top:0">{T("fb.ziel_titel")}</h3>{ziele}
<p id="fb-meldung" style="font-weight:600"></p>
<textarea id="fb-text" rows="12" readonly hidden style="width:100%;box-sizing:border-box;font-family:monospace;font-size:12px"></textarea></div>
{SKRIPT}
const FB={js_daten};
function fbW(id){{return document.getElementById(id).value.trim()}}
function fbBereiche(){{return Array.from(document.getElementById("fb-bereich").selectedOptions).map(o=>o.text)}}
function fbLog(){{return document.getElementById("fb-log-an").checked?fbW("fb-log"):""}}
function fbLogSpeichern(){{
  const a=document.createElement("a");
  a.href=URL.createObjectURL(new Blob([fbW("fb-log")+"\\n"],{{type:"text/plain;charset=utf-8"}}));
  a.download="floraspec-protokoll.txt";document.body.appendChild(a);a.click();a.remove();
}}
function fbMeldung(t){{document.getElementById("fb-meldung").textContent=t}}
function fbText(){{
  const t=FB.t,b=fbBereiche(),z=[];
  z.push("**🐞 "+fbW("fb-titel")+"**");
  z.push("**"+t.md_system+":** "+FB.detail);
  z.push("**"+t.md_floraspec+":** "+FB.floraspec);
  z.push("**"+t.md_kameras+":** "+FB.kameras);
  if(b.length)z.push("**"+t.md_bereich+":** "+b.join(", "));
  z.push("","**"+t.f_was+"**",fbW("fb-was"));
  if(fbW("fb-erwartet"))z.push("","**"+t.f_erwartet+"**",fbW("fb-erwartet"));
  if(fbW("fb-schritte"))z.push("","**"+t.f_schritte+"**",fbW("fb-schritte"));
  if(fbLog())z.push("","📎 "+t.log_datei);
  return z.join("\\n");
}}
function fbGithub(w){{
  const p=new URLSearchParams({{template:"bug.yml",title:"[Bug] "+fbW("fb-titel"),system:FB.art,
    system_detail:FB.detail,version:FB.floraspec,kamera:FB.kameras,was:fbW("fb-was"),
    erwartet:fbW("fb-erwartet"),schritte:fbW("fb-schritte")}});
  const b=fbBereiche();if(b.length)p.set("bereich",b.join(","));
  let log=fbLog();
  if(log){{
    const platz=7000-(w.url+"?"+p.toString()).length;let gek=false;
    const fass=s=>(gek?FB.t.gekuerzt+"\\n":"")+"```\\n"+s+"\\n```";
    while(log&&encodeURIComponent(fass(log)).length>platz){{gek=true;const n=log.indexOf("\\n",Math.ceil(log.length/8));log=n<0?"":log.slice(n+1)}}
    if(log)p.set("protokoll",fass(log));
  }}
  window.open(w.url+"?"+p.toString(),"_blank","noopener");
}}
function fbKopieren(w){{
  const text=fbText(),f=document.getElementById("fb-text");
  f.hidden=false;f.value=text;
  const msg=(text.length>w.max?FB.zu_lang.replace("{{n}}",text.length).replace("{{max}}",w.max).replace("{{name}}",w.name)+" ":"")
    +FB.kopiert.replace("{{name}}",w.name);
  const zurueck=()=>{{f.select();try{{document.execCommand("copy");fbMeldung(msg)}}catch(e){{fbMeldung(FB.t.nicht_kopiert)}}}};
  if(navigator.clipboard)navigator.clipboard.writeText(text).then(()=>fbMeldung(msg),zurueck);else zurueck();
  if(fbLog())fbLogSpeichern();
  window.open(w.url,"_blank","noopener");
}}
function fbSenden(i){{
  if(!fbW("fb-titel")||!fbW("fb-was")){{fbMeldung(FB.t.fehlt);return}}
  const w=FB.wege[i];
  if(w.art==="github")fbGithub(w);else fbKopieren(w);
}}
aktion({{fbSenden:function(el,i){{fbSenden(i)}},fbLogSpeichern:function(){{fbLogSpeichern()}}}});
</script>"""
    return seite(T("fb.titel"), inhalt, hinweise=False)


# Adressen (bausteine/einhaengen.py)
route("GET", "/fehlerbericht", lambda a: seite_fehlerbericht(), "system")
