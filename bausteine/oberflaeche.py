# Baustein von FloraSpec: Weboberfläche: CSS, Menüleiste, Seitenrahmen seite().
# Kein eigenständiges Modul: floraspec.py lädt alle Bausteine der Reihe nach in einen gemeinsamen
# Namensraum (wie früher die eine große Datei). Reihenfolge und Übersicht: bausteine/README.md

def js_wert(wert):
    """Wert als JavaScript-Literal für <script>…</script>: „<“ wird zu \\u003c – ein Name wie „</script><script>…“
    (Pflanzenprofil, Kamera, Formularwert) kann so das Skript nicht beenden und kein eigenes einschleusen."""
    return json.dumps(wert).replace("<", "\\u003c")


def multipart_lesen(typ, daten):
    """multipart/form-data → ({name: [werte]}, [(dateiname, bytes)]) – für Fotos im Tagebuch."""
    from email import policy
    from email.parser import BytesParser
    nachricht = BytesParser(policy=policy.HTTP).parsebytes(
        b"Content-Type: " + typ.encode("latin-1") + b"\r\nMIME-Version: 1.0\r\n\r\n" + daten)
    felder, dateien = {}, []
    for teil in nachricht.iter_parts():
        name = teil.get_param("name", header="content-disposition")
        if not name:
            continue
        inhalt = teil.get_payload(decode=True) or b""
        if teil.get_filename() is not None:
            if inhalt:
                dateien.append((teil.get_filename(), inhalt))
        else:
            felder.setdefault(name, []).append(inhalt.decode("utf-8", "replace"))
    return felder, dateien


HELL = ("--bg:#e4eedd;--karte:#f2f7ec;--text:#1d2a1d;--leise:#667;--linie:#d3dfca;--kopf:#2f5d34;"
        "--kopf2:#4f8a3c;--kopf-link:#d9efd9;--held1:#d6e8cb;--held2:#edf5e6;--chip:#e3edda;--akzent:#2f5d34;--punkt:#9cc79f;--plus:#23802f;--minus:#b3261e;"
        "--balken:#3f8f47;--balken-neg:#c0504d;--achse:#999;--feld:#f9fcf5;--schatten:#0002;--gefahr:#b3261e;--muster:#2f5d34")
DUNKEL = ("--bg:#111611;--karte:#1b221b;--text:#e2ece2;--leise:#9aa89a;--linie:#2c372c;--kopf:#1d3a21;"
          "--kopf2:#2c5a2a;--kopf-link:#b9e2bc;--held1:#1f3320;--held2:#1a231a;--chip:#243024;--akzent:#4f9a57;--punkt:#62a069;--plus:#72d27d;--minus:#ff8a80;"
          "--balken:#58b062;--balken-neg:#e07470;--achse:#5c6b5c;--feld:#232c23;--schatten:#0008;--gefahr:#d9534f;--muster:#8fbf93")
CSS = f"""
:root{{{HELL};color-scheme:light}}
html[data-thema=dunkel]{{{DUNKEL};color-scheme:dark}}
@media(prefers-color-scheme:dark){{html[data-thema=auto]{{{DUNKEL};color-scheme:dark}}}}
body{{font-family:system-ui,sans-serif;margin:0;background:var(--bg);color:var(--text)}}
header{{background:linear-gradient(120deg,var(--kopf),var(--kopf2));color:#fff;padding:12px 24px;display:flex;align-items:center;gap:8px 14px;flex-wrap:wrap;box-shadow:0 2px 8px var(--schatten)}}
header h1{{margin:0 10px 0 0;font-size:22px;letter-spacing:.2px}}
nav{{display:flex;gap:6px;flex-wrap:wrap;align-items:center;flex:1}}
nav>a,.dd>summary{{color:var(--kopf-link);text-decoration:none;padding:6px 12px;border-radius:999px;font-size:15px;white-space:nowrap;cursor:pointer;list-style:none;user-select:none}}
.dd>summary::-webkit-details-marker{{display:none}} .dd>summary::after{{content:" ▾";font-size:11px;opacity:.8}}
nav>a:hover,.dd>summary:hover,.dd[open]>summary{{background:#ffffff1f;color:#fff}} nav>a.aktiv,.dd>summary.aktiv{{background:#ffffff2e;color:#fff;font-weight:600}}
.dd{{position:relative}} .dd[data-dd=kamera_wahl]>summary{{color:#fff;font-weight:600;border:1px solid #ffffff40}}
.dd.rechts{{margin-left:auto}} .dd.rechts .dd-menue{{left:auto;right:0}}
.dd-menue{{position:absolute;top:calc(100% + 6px);left:0;z-index:60;min-width:230px;max-height:75vh;overflow:auto;background:var(--karte);color:var(--text);
border-radius:12px;padding:6px;box-shadow:0 8px 28px var(--schatten),0 0 0 1px var(--linie)}}
.dd-menue a,.dd-zeile{{display:flex;align-items:center;gap:8px;padding:8px 12px;border-radius:8px;color:var(--text);text-decoration:none;font-size:15px;white-space:nowrap;margin:0}}
.dd-menue a:hover{{background:var(--chip)}} .dd-menue a.aktiv{{background:var(--chip);font-weight:600}}
.dd-menue hr{{border:0;border-top:1px solid var(--linie);margin:5px 4px}}
.dd-menue select{{margin:0;flex:1;background:var(--feld);color:var(--text);border:1px solid var(--linie);border-radius:6px;padding:4px 6px}}
.dd-menue .hilfe-knopf{{margin:0}} .dd-abmelden{{width:100%;text-align:left;background:transparent;color:var(--text);border:0;padding:0;font:inherit;cursor:pointer}}
.dd-zeile:has(.dd-abmelden):hover{{background:var(--chip)}}
.suche{{position:relative;flex:0 1 260px;min-width:150px}}
.suche input{{width:100%;box-sizing:border-box;margin:0;padding:7px 12px;border-radius:999px;border:1px solid #ffffff40;background:#ffffff1f;color:#fff;font-size:15px}}
.suche input::placeholder{{color:var(--kopf-link);opacity:.85}} .suche input:focus{{outline:none;background:var(--karte);color:var(--text)}}
#suche-liste{{position:absolute;top:calc(100% + 6px);left:0;z-index:70;width:min(460px,92vw);max-height:70vh;overflow:auto;background:var(--karte);color:var(--text);
border-radius:12px;padding:6px;box-shadow:0 8px 28px var(--schatten),0 0 0 1px var(--linie)}}
#suche-liste a{{display:block;padding:8px 10px;border-radius:8px;color:var(--text);text-decoration:none}}
#suche-liste a.an,#suche-liste a:hover{{background:var(--chip)}} #suche-liste small{{display:block;color:var(--leise);font-size:12px}}
#suche-liste .gruppe{{font-size:12px;color:var(--leise);font-weight:600;padding:8px 10px 2px;text-transform:uppercase;letter-spacing:.4px}}
#suche-liste .leer{{padding:10px;color:var(--leise)}}
.kopf-rechts{{margin-left:auto}} .kopf-rechts select{{background:transparent;color:#fff;border:1px solid var(--kopf-link);border-radius:6px;padding:4px 6px}}
.gefunden{{animation:gefunden 2.4s ease-out}} @keyframes gefunden{{0%,40%{{box-shadow:0 0 0 4px var(--akzent)}}100%{{box-shadow:0 0 0 0 transparent}}}}
@media(max-width:760px){{header{{padding:10px 12px}} .suche{{flex:1 1 100%;order:9}} .dd-menue{{position:fixed;left:10px;right:10px;top:auto;min-width:0}}
.dd.rechts .dd-menue{{left:10px;right:10px}} #suche-liste{{width:auto;left:0;right:0}}}}
.kopf-rechts select option{{color:#000}}
main{{max-width:1150px;margin:auto;padding:20px;display:grid;grid-template-columns:minmax(0,1fr);gap:20px}}
.karte{{background:var(--karte);border-radius:14px;padding:20px;box-shadow:0 1px 3px var(--schatten),0 4px 14px #0000000a}}
.karte h3{{font-size:18px}}
.held{{background:linear-gradient(135deg,var(--held1),var(--held2));border-radius:18px;padding:22px 24px;box-shadow:0 1px 3px var(--schatten);
display:flex;gap:22px;align-items:center;flex-wrap:wrap}}
.held .text{{flex:1 1 320px;min-width:0}}
.held h2{{margin:2px 0 6px;font-size:30px;line-height:1.15}}
.held img{{width:190px;height:142px;object-fit:cover;border-radius:14px;box-shadow:0 2px 10px var(--schatten)}}
@media(max-width:600px){{.held img{{width:100%;height:auto}}}}
.oben{{font-size:13px;text-transform:uppercase;letter-spacing:1px;color:var(--leise);font-weight:600}}
.infos{{display:flex;gap:8px;flex-wrap:wrap;margin:8px 0 12px}}
.info{{background:var(--karte);border-radius:999px;padding:4px 12px;font-size:14px;box-shadow:0 1px 2px var(--schatten)}}
.chips{{display:flex;gap:10px;flex-wrap:wrap}}
.chip{{background:var(--karte);border-radius:12px;padding:8px 14px 8px 10px;border-left:5px solid var(--f);box-shadow:0 1px 2px var(--schatten)}}
.chip b{{display:block;font-size:16px}} .chip .klein{{font-size:12px}}
.mini .chip{{padding:5px 10px 5px 8px;border-left-width:4px;background:var(--chip);box-shadow:none}} .mini .chip b{{font-size:14px}}
.kacheln{{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:14px}}
.kachel{{background:var(--karte);border-radius:14px;padding:16px 18px;box-shadow:0 1px 3px var(--schatten);border-top:4px solid var(--akzent)}}
.kachel .titel{{font-size:14px;color:var(--leise);font-weight:600}}
.kamkarte{{transition:transform .15s,box-shadow .15s}} .kamkarte:hover{{transform:translateY(-2px);box-shadow:0 6px 20px var(--schatten)}}
.reihe{{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:14px}}
.zahl{{font-size:34px;font-weight:700}} .klein{{color:var(--leise);font-size:13px}}
.hilfe-knopf{{display:inline-flex;align-items:center;justify-content:center;width:19px;height:19px;padding:0;margin-left:6px;border-radius:50%;background:transparent;border:1.5px solid var(--leise);color:var(--leise);font-size:12px;font-weight:700;line-height:1;cursor:pointer;vertical-align:middle;flex:none}}
.hilfe-knopf:hover{{background:var(--akzent);border-color:var(--akzent);color:#fff}}
#hilfe-dlg{{max-width:640px;width:calc(100% - 40px);max-height:80vh;border:0;border-radius:12px;padding:18px 20px;background:var(--karte);color:var(--text);box-shadow:0 10px 40px var(--schatten)}}
#hilfe-dlg::backdrop{{background:#0006}} #hilfe-text{{max-height:60vh;overflow:auto;line-height:1.5}}
.hilfe-kopf{{display:flex;justify-content:space-between;align-items:center;font-size:18px;margin-bottom:8px}}
.hilfe-kopf button{{background:transparent;color:var(--text);border:0;font-size:18px;cursor:pointer;padding:2px 6px}}
.plus{{color:var(--plus)}} .minus{{color:var(--minus)}}
a{{color:var(--plus)}}
table{{border-collapse:collapse;width:100%}} td,th{{padding:6px 10px;border-bottom:1px solid var(--linie);text-align:right}} table.links td,table.links th{{text-align:left}}
td:first-child,th:first-child{{text-align:left}}
img.foto{{width:100%;border-radius:8px}}
.zwei{{display:grid;grid-template-columns:1fr 1fr;gap:20px}} @media(max-width:800px){{.zwei{{grid-template-columns:1fr}}}}
button,input[type=submit]{{background:var(--akzent);color:#fff;border:0;border-radius:6px;padding:8px 14px;cursor:pointer}}
button.gefahr{{background:var(--gefahr)}}
summary.knopf-summary{{list-style:none;cursor:pointer;display:inline-block}} summary.knopf-summary::-webkit-details-marker{{display:none}}
.knopf-wie{{display:inline-block;background:var(--akzent);color:#fff;border-radius:6px;padding:8px 14px}}
label{{display:block;margin:8px 0 2px;font-size:14px}}
input[type=text],input[type=number],input[type=password]{{width:100%;padding:6px;box-sizing:border-box;background:var(--feld);color:var(--text);border:1px solid var(--linie);border-radius:4px}}
fieldset{{border:1px solid var(--linie);border-radius:8px;margin:0 0 16px;padding:8px 16px 14px}}
legend{{font-weight:700;padding:0 6px}}
select{{padding:6px;background:var(--feld);color:var(--text);border:1px solid var(--linie);border-radius:4px}}
textarea,input[type=datetime-local],input[type=date]{{width:100%;padding:6px;box-sizing:border-box;background:var(--feld);color:var(--text);border:1px solid var(--linie);border-radius:4px;font:inherit}}
textarea{{min-height:110px;resize:vertical}}
.eintrag{{border-left:4px solid var(--linie);padding:8px 0 8px 12px;margin:10px 0}}
.eintrag.problem{{border-left-color:var(--gefahr)}} .eintrag.pflege{{border-left-color:#3b82c4}} .eintrag.beobachtung{{border-left-color:var(--kopf2)}}
.eintrag .text{{white-space:pre-wrap;overflow-wrap:anywhere;margin:4px 0}}
.tb-fotos{{display:flex;gap:8px;flex-wrap:wrap;margin-top:6px}} .tb-fotos img{{height:110px;border-radius:6px;display:block}}
.tb-tag{{margin:22px 0 4px;font-size:1.05em}}
.tb-knopf{{background:none;border:0;color:var(--leise);cursor:pointer;padding:0 6px;font-size:.9em;text-decoration:underline}}
.tb-filter button{{background:var(--chip);color:var(--text);border:1px solid var(--linie);margin:2px}} .tb-filter button.an{{background:var(--akzent);color:#fff}}
input[type=time]{{padding:6px;background:var(--feld);color:var(--text);border:1px solid var(--linie);border-radius:4px}}
pre{{font-size:12px;max-height:220px;overflow:auto;background:var(--bg);padding:8px}}
main{{padding-bottom:84px}}
.repo,.marke{{position:fixed;bottom:8px;z-index:5;background:var(--karte);box-shadow:0 1px 4px var(--schatten);opacity:.92}}
.repo{{left:10px;display:flex;gap:6px;align-items:center;font-size:12px;padding:5px 10px;border-radius:999px;color:var(--text);text-decoration:none}}
.repo:hover{{opacity:1;color:var(--akzent)}}
.marke{{right:10px;display:flex;flex-direction:column;align-items:center;gap:2px;padding:5px 8px 3px;border-radius:12px;pointer-events:none}}
.marke .koepfe{{display:flex}} .marke img{{width:24px;height:24px;border-radius:50%;border:2px solid var(--karte)}} .marke img+img{{margin-left:-7px}}
.marke .vibe{{display:block;width:90px;height:16px;background:var(--text);-webkit-mask:url(/marke/vibecoding.png) center/contain no-repeat;mask:url(/marke/vibecoding.png) center/contain no-repeat}}
svg .leise{{fill:var(--leise)}} svg .text{{fill:var(--text)}}
"""


SPRACH_JS = """<script>function spracheWechseln(c){fetch('/sprache',{method:'POST',
headers:{'Content-Type':'application/x-www-form-urlencoded'},body:'sprache='+encodeURIComponent(c)}).then(function(){
var p=location.pathname,e=p.split('/').pop(),z={telegram:'einstellungen',neuberechnen:'einstellungen',
speicher:'einstellungen',messbilder_loeschen:'einstellungen',netzwerk:'einstellungen',kamera_vertrauen:'einstellungen',hintergrund:'einstellungen',fortsetzen:'grows',grow_loeschen:'grows'}[e];
if(z)p=p.slice(0,-e.length)+z;if(p.indexOf('/konto')==0)p='/konto';location.href=p})}</script>"""


LOGO_CSS = """
.eigenlogo,.eigenlogo-vorschau{width:64px;height:64px;border-radius:50%;background:#fff;border:3px solid var(--karte);
 box-shadow:0 1px 6px var(--schatten);overflow:hidden;display:flex;align-items:center;justify-content:center;flex:none}
.eigenlogo{position:absolute;top:10px;left:12px;z-index:6}
.eigenlogo img,.eigenlogo-vorschau img{width:80%;height:80%;object-fit:contain}
.eigenlogo.eigen img,.eigenlogo-vorschau.eigen img{width:100%;height:100%;object-fit:cover}
.eigenlogo-vorschau{width:96px;height:96px;position:static}
body.mit-logo header{padding-left:96px}
h1 .titel-zeichen{height:1.35em;vertical-align:-.32em;margin-right:8px;border-radius:24%}
.login-logo{display:block;width:min(300px,80%);margin:4px auto 14px}
.login-logo.dunkel{display:none}
html[data-thema=dunkel] .login-logo.hell{display:none} html[data-thema=dunkel] .login-logo.dunkel{display:block}
@media(prefers-color-scheme:dark){html[data-thema=auto] .login-logo.hell{display:none} html[data-thema=auto] .login-logo.dunkel{display:block}}
@media(max-width:600px){.eigenlogo{width:46px;height:46px;top:7px;left:7px} body.mit-logo header{padding-left:64px}}
"""
KACHEL_CSS = (".kacheln{display:grid;grid-template-columns:repeat(auto-fill,minmax(180px,1fr));gap:12px;margin-bottom:16px}"
              ".kachel{display:flex;flex-direction:column;gap:4px;padding:14px;border-radius:12px;background:var(--karte);"
              "border:1px solid var(--linie);text-decoration:none;color:inherit;box-shadow:0 1px 4px var(--schatten)}"
              ".kachel:hover{border-color:var(--akzent);transform:translateY(-1px)}"
              ".kachel-symbol{font-size:28px;line-height:1}"
              # Reiter (Einstellungen, System): Reiter oben, darunter die Themen des Reiters als Sprungmarken
              ".reiter-kopf{padding-bottom:14px}.reiter-leiste{display:flex;gap:6px;flex-wrap:wrap;border-bottom:2px solid var(--linie);margin-bottom:12px}"
              ".reiter-knopf{padding:9px 16px;border-radius:10px 10px 0 0;color:var(--leise);text-decoration:none;font-weight:600;"
              "margin-bottom:-2px;border-bottom:3px solid transparent}"
              ".reiter-knopf:hover{color:var(--text);background:var(--chip)}"
              ".reiter-knopf.aktiv{color:var(--akzent);border-bottom-color:var(--akzent)}"
              # Gerätestatus
              ".geraet-tabelle th{width:34%;padding-right:12px}.geraet-tabelle td,.geraet-tabelle th{padding:6px 8px}"
              "button.klein-knopf{padding:4px 10px;font-size:13px;margin-left:8px;vertical-align:middle}"
              ".geraet-zeile{display:flex;gap:14px;flex-wrap:wrap;align-items:center}"
              ".themen{display:flex;gap:6px;flex-wrap:wrap}.themen[hidden]{display:none}"
              ".themen a{padding:5px 12px;border-radius:999px;background:var(--chip);color:var(--text);text-decoration:none;font-size:14px}"
              ".themen a:hover{background:var(--akzent);color:#fff}"
              ".formular-karte fieldset{border:0;padding:0;margin:0}.formular-karte legend{font-size:18px;font-weight:700;padding:0;margin-bottom:6px}"
              ".speichern-leiste{position:sticky;bottom:0;z-index:20;display:flex;justify-content:flex-end;align-items:center;gap:12px;"
              "padding:12px 20px;margin:0 -4px;background:var(--karte);border-radius:14px 14px 0 0;box-shadow:0 -4px 16px var(--schatten)}"
              ".speichern-leiste button{font-size:16px;padding:9px 22px}"
              ".meldung-karte{border-left:5px solid var(--akzent)}.system-verweis{text-align:center}"
              "[data-bereich]{scroll-margin-top:12px}[data-bereich]>.karte+.karte{margin-top:20px}")


def thema_wahl():
    return (f'<select id="thema" title="{T("kopf.darstellung")}" onchange="localStorage.setItem(\'floraspec-thema\',this.value);'
            f'document.documentElement.dataset.thema=this.value"><option value="auto">{T("kopf.thema_auto")}</option>'
            f'<option value="hell">{T("kopf.thema_hell")}</option><option value="dunkel">{T("kopf.thema_dunkel")}</option></select>')


# Hilfe zur gerade offenen Seite (im Menü „Hilfe“), je hervorgehobenem Menüpunkt
SEITEN_HILFE = {"start": "uebersicht", "tagebuch": "tagebuch", "klima": "klima", "grows": "grows", "alle": "alle",
                "einstellungen": "einstellungen", "system": "einstellungen", "konto": "konten", "kalender": "kalender", "geraete": "geraete"}


def menue_html(kam, aktiv):
    """Obere Leiste: Kamera-Wahl, Grow, Kamera, System und Konto als Klapp-Menüs, dazu die Suche.
    Ohne gewählte Kamera (Alle Kameras, System, Konto …) führen Grow/Kamera zur zuletzt besuchten Kamera."""
    e = html.escape
    kams = list(KAMERAS.values())
    knopf = {"uebersicht": hilfe_knopf("uebersicht"), "tagebuch": hilfe_knopf("tagebuch"), "klima": hilfe_knopf("klima"),
             "grows": hilfe_knopf("grows"), "alle": hilfe_knopf("alle"), "einstellungen": hilfe_knopf("einstellungen"),
             "konten": hilfe_knopf("konten"), "kalender": hilfe_knopf("kalender"), "geraete": hilfe_knopf("geraete")}
    basis = kam.basis if kam else (kams[0].basis if kams else "")

    def link(href, text, an=False, kamera=False):
        """kamera=True: Adresse unter der Kamera – ohne gewählte Kamera ersetzt das Skript sie durch die zuletzt besuchte."""
        extra = f' data-kam="{e(href)}"' if kamera and not kam else ""
        ziel = basis + href if kamera else href
        return f'<a href="{e(ziel)}"{extra}{" class=aktiv" if an else ""}>{text}</a>'

    def klapp(name, titel, eintraege, an=False, rechts=False):
        return (f'<details class="dd{" rechts" if rechts else ""}" data-dd="{name}"><summary{" class=aktiv" if an else ""}>'
                f'{titel}</summary><div class="dd-menue">{eintraege}</div></details>')

    teile = []
    frei = kam is not None and lade_config().get("modus") == "frei"
    # 1) Welche Kamera? – immer sichtbar, damit klar ist, wo man gerade ist
    liste = "".join(f'<a href="{k.basis}/"{" class=aktiv" if k is kam else ""}>'
                    f'{kamera_symbol(k)} {e(kamera_name(k))}</a>' for k in kams)
    liste += ("<hr>" if kams else "") + link("/", T("nav.alle"), aktiv == "alle") + link("/kalender", T("nav.kalender"), aktiv == "kalender")
    if darf("kameras"):
        liste += link("/usb", T("nav.neue_kamera")) if kams else link("/einrichten", T("nav.einrichten"))
    titel = (f'{kamera_symbol(kam)} {e(lade_config()["name"])}' if kam else T("nav.alle"))
    teile.append(klapp("kamera_wahl", titel, liste, an=not kam and aktiv in ("alle", "kalender")))
    if kams:
        # 2) Grow: alles rund um die Pflanzen dieser Kamera
        erde = kam is not None and substrat_aktiv(lade_config())   # Bodenfeuchte nur, wenn eingerichtet (Tracker einrichten)
        if frei:
            teile.append(link("/", T("nav.uebersicht"), aktiv == "start", kamera=True)
                         + (link("/substrat", T("nav.substrat"), aktiv == "substrat", kamera=True) if erde else ""))
        else:
            eintraege = (link("/", T("nav.uebersicht"), aktiv == "start", kamera=True)
                         + link("/tagebuch", T("nav.tagebuch"), aktiv == "tagebuch", kamera=True)
                         + link("/klima", T("nav.klima"), aktiv == "klima", kamera=True)
                         + (link("/substrat", T("nav.substrat"), aktiv == "substrat", kamera=True) if erde else "")
                         + link("/grows", T("nav.grows"), aktiv == "grows", kamera=True))
            if darf("einstellungen"):
                eintraege += "<hr>" + link("/einstellungen#grow", T("nav.grow_einstellungen"), kamera=True)
            teile.append(klapp("grow", T("nav.grow"), eintraege, an=aktiv in ("start", "tagebuch", "klima", "substrat", "grows")))
        # 3) Kamera: das Gerät selbst
        if darf("einstellungen"):
            eintraege = (link("/schaerfe", T("nav.livebild"), aktiv == "schaerfe", kamera=True)
                         + link("/einstellungen#kamera", T("nav.kamera_einstellungen"), kamera=True)
                         + link("/tracker_einrichten", "🔎 " + T("te.titel"), aktiv == "tracker", kamera=True)
                         + link("/einstellungen#bild", T("nav.bild"), kamera=True)
                         + link("/einstellungen#puffer", T("nav.speicherkarte"), kamera=True)
                         + link("/einstellungen#firmware", T("nav.firmware"), kamera=True)
                         + link("/einstellungen#tauschen", T("nav.tauschen"), kamera=True))
            if darf_pfad("GET", "/geraete") and darf("kameras"):
                eintraege += link(f"/geraete#{kam.id}" if kam else "/geraete", T("nav.geraete"), aktiv == "geraete")
            teile.append(klapp("kamera", T("nav.kamera"), eintraege, an=aktiv in ("einstellungen", "schaerfe", "tracker")))
    # 4) System: gilt für ganz FloraSpec
    if darf_pfad("GET", "/system"):
        eintraege = "".join(link(f"/system#{b}", T(f"nav.system_{b}"))
                            for b in system_bereiche_sichtbar())
        if kams:
            eintraege += link("/profile", T("nav.profile"), kamera=True)
        if darf("system"):
            eintraege += "<hr>" + link("/update", T("nav.update"), aktiv == "update") + link("/aenderungen", T("nav.protokoll"), aktiv == "aenderungen")
        if darf_pfad("GET", "/geraete"):
            eintraege += link("/geraete", T("nav.geraete"), aktiv == "geraete")
        teile.append(klapp("system", T("nav.system"), eintraege, an=aktiv in ("system", "update", "aenderungen", "geraete")))
    # 5) Suche
    teile.append(f'<div class="suche"><input type="search" id="suche" autocomplete="off" placeholder="{e(T("suche.platzhalter"))}" '
                 f'aria-label="{e(T("suche.titel"))}"><div id="suche-liste" hidden></div></div>')
    # 6) Konto & Hilfe (rechts): Konto, Hilfe, Sprache, Hell/Dunkel, Abmelden
    k = _konto.get() or {}
    hilfe = SEITEN_HILFE.get(aktiv)
    eintraege = (link("/konto", T("nav.konto"), aktiv == "konto") + link("/faq", T("nav.faq"), aktiv == "faq")
                 + link("/anleitungen", T("nav.anleitungen"), aktiv == "anleitungen")
                 + (f'<span class="dd-zeile">{knopf[hilfe]} {T("nav.hilfe_seite")}</span>' if hilfe else "")
                 + f'<a href="#" onclick="hilfe(\'index\');return false">{T("nav.hilfe")}</a><hr>')
    if len(sprachen()) > 1 and darf("system"):     # Sprache gilt für alle – Einstellung
        optionen = "".join(f'<option value="{e(c)}"{" selected" if c == SPRACHE["code"] else ""}>{e(n)}</option>'
                           for c, n in sprachen())
        eintraege += (f'<label class="dd-zeile">🌐 <select id="sprache" title="{T("kopf.sprache")}" '
                      f'onchange="spracheWechseln(this.value)">{optionen}</select></label>' + SPRACH_JS)
    eintraege += (f'<label class="dd-zeile">🌓 {thema_wahl()}</label>'
                  f'<form method="post" action="/abmelden" class="dd-zeile"><button class="dd-abmelden">'
                  f'🚪 {T("zugang.abmelden")}</button></form>')
    teile.append(klapp("konto", f'{avatar_html(k, 22)} {e(konto_name(k))}', eintraege,
                       an=aktiv in ("konto", "faq"), rechts=True))
    skript = (f'<script>(function(){{var b=localStorage.getItem("floraspec-kamera"),basen={json.dumps([x.basis for x in kams])};'
              + (f'localStorage.setItem("floraspec-kamera","{kam.basis}");' if kam else
                 'if(basen.indexOf(b)>=0)document.querySelectorAll("a[data-kam]").forEach(function(a){a.href=b+a.dataset.kam});')
              + MENUE_JS + '})()</script>' + suche_js())
    return '<nav>' + "".join(teile) + '</nav>' + skript


# Klapp-Menüs: immer nur eines offen, Klick daneben oder Esc schließt; Strg+K bzw. „/“ springt in die Suche
MENUE_JS = """var dds=document.querySelectorAll("details.dd");
dds.forEach(function(d){d.addEventListener("toggle",function(){if(d.open)dds.forEach(function(x){if(x!==d)x.open=false})})});
document.addEventListener("click",function(ev){dds.forEach(function(d){if(!d.contains(ev.target))d.open=false})});
document.addEventListener("keydown",function(ev){if(ev.key==="Escape")dds.forEach(function(d){d.open=false})});
document.querySelectorAll(".dd-menue a[href*='#']").forEach(function(a){a.addEventListener("click",function(){dds.forEach(function(d){d.open=false})})});"""


# Bild-Effekte wirken nur in der Anzeige: FloraSpec legt sie als CSS-Filter über Fotos und Livebild. Die Kamera
# fotografiert immer ohne Effekt – Messung, Tagesfotos und Archiv bleiben unverfälscht.
EFFEKT_FILTER = {1: "invert(1)", 2: "grayscale(1)", 3: "sepia(1) saturate(4) hue-rotate(-40deg)",
                 4: "sepia(1) saturate(3) hue-rotate(55deg)", 5: "sepia(1) saturate(4) hue-rotate(170deg)", 6: "sepia(1)"}
EFFEKT_ZIELE = "img.foto,#live,#testbild"


def effekt_css(cfg):
    try:
        f = EFFEKT_FILTER.get(int(cfg.get("bild_effekt") or 0))
    except (TypeError, ValueError):
        f = None
    return f"<style>{EFFEKT_ZIELE}{{filter:{f}}}</style>" if f else ""


def seite(titel, inhalt, nachladen=False, hinweise=True, aktiv="", oeffentlich=False):
    """Gemeinsamer Rahmen aller Seiten inkl. Hell/Dunkel- und Sprachauswahl.
    Auf Kameraseiten bekommen alle Links/Formulare die Adresse der Kamera vorangestellt.
    aktiv: hervorgehobener Menüpunkt ("start", "einstellungen", "alle")."""
    sprachen_laden()
    # Alle 5 Min. neu laden – aber nicht, während jemand tippt, ein Klappmenü offen ist oder der Tab im Hintergrund liegt
    neu = ("<script>setInterval(function(){var a=document.activeElement;if(document.hidden||(a&&/^(INPUT|TEXTAREA|SELECT)$/"
           ".test(a.tagName))||document.querySelector('details[open]')||document.body.classList.contains('ub-an'))return;"
           "location.reload()},300000)</script>"
           if nachladen else "") + TEIL_JS
    kam = _aktuell.get()
    if not TLS["an"]:
        inhalt = f'<div class="karte" style="border:3px solid var(--gefahr)"><p>⚠ {T("zugang.tls_aus")}</p></div>' + inhalt
    if kam and not oeffentlich:
        kc = lade_config()
        frei = kc.get("modus") == "frei"
        if hinweise:
            inhalt = (speicher_hinweis() + ausfall_hinweis() + (leer_hinweis() if frei else grow_hinweis() + neu_messen_hinweis() + pause_hinweis())
                      + warn_hinweis() + firmware_hinweis() + inhalt)
        # /usb, /wlan, /werksreset, /system und /konto gibt es nur einmal (nicht je Kamera): nicht mit dem Kamera-Präfix versehen
        # nur echte HTML-Attribute (mit Leerraum davor) – nicht location.href="/…" oder bild.src="/…" im JavaScript
        inhalt = re.sub(r'(?<=\s)(href|formaction|action|src)="/(?!/|usb\b|wlan\b|werksreset\b|hintergrund/|konto\b|fehlerbericht\b|update\b|sicherung\.zip|aenderungen\b|profil\b|logo/|marke/|faq\b|anleitungen\b|system\b|suche\b|kamera_verwalten\b|profilbild/|kalender\b|kamera_zuordnen\b|kamera_loeschen\b|floraspec_dienst\b|zertifikat\b|floraspec-ca\.crt|verbund\b|geraete\b|display\b|k/)', lambda m: f'{m.group(1)}="{kam.basis}/', inhalt)
        titel = f"{html.escape(kc['name'])} – {titel}"
        inhalt = effekt_css(kc) + inhalt
    elif hinweise and not oeffentlich:
        inhalt = speicher_hinweis() + inhalt
    menue = f'<div class="kopf-rechts">{thema_wahl()}</div>' if oeffentlich else menue_html(kam, aktiv)
    if not oeffentlich:
        inhalt = rechte_filter(inhalt)          # was das Konto nicht darf, sieht es auch nicht (bausteine/rechte.py)
    rahmen = logo_rahmen_html(oeffentlich)
    # FloraSpec-Zeichen im Titel, wenn der Rahmen es nicht schon zeigt (aus oder eigenes Bild)
    titel_zeichen = ("" if rahmen and 'eigen"' not in rahmen.split(">")[0]
                     else '<img class="titel-zeichen" src="/marke/floraspec-app-icon.svg" alt="">')
    return f"""<!DOCTYPE html><html lang="{html.escape(SPRACHE["code"])}" data-thema="auto"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<script>document.documentElement.dataset.thema=localStorage.getItem("floraspec-thema")||"auto"</script>
<title>{titel}</title><link rel="icon" href="/marke/floraspec-app-icon.svg" type="image/svg+xml">
<link rel="apple-touch-icon" href="/marke/floraspec-app-icon-180.png">
<style>{CSS}{KACHEL_CSS}{LOGO_CSS}{AVATAR_CSS}{hintergrund_css(oeffentlich)}</style></head><body{' class="mit-logo"' if rahmen else ''}>
{rahmen}<header><h1><a href="/" style="color:inherit;text-decoration:none">{titel_zeichen}FloraSpec</a></h1>{menue}</header>
<script>var th=document.getElementById("thema");if(th)th.value=document.documentElement.dataset.thema</script>
<main>{inhalt}</main>{marke_html()}{hilfe_rahmen()}{neu}{muster_js(oeffentlich)}</body></html>"""
