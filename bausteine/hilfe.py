# Baustein von FloraSpec: Hilfe (?-Knöpfe) und FAQ.
# Kein eigenständiges Modul: floraspec.py lädt alle Bausteine der Reihe nach in einen gemeinsamen
# Namensraum (wie früher die eine große Datei). Reihenfolge und Übersicht: bausteine/README.md

# Kleine ?-Knöpfe überall auf den Seiten öffnen ein Fenster mit der Hilfe zum Thema. Die Texte stehen in
# den Sprachpaketen (hilfe.<thema>.titel / .text). [[thema]] im Text wird zum Link auf ein anderes Thema.
HILFE_THEMEN = ["uebersicht", "werte", "protokoll", "warnung", "tagebuch", "grows", "alle", "einstellungen", "kamera", "pflanzen",
                "licht", "warnungen", "speicher", "zugang", "netz", "konten", "abschliessen", "einrichten", "login", "wlan", "werksreset", "update", "hintergrund", "profile", "kalender", "geraete", "ansicht"]


def hilfe_knopf(thema):
    return (f'<button type="button" class="hilfe-knopf" {bei_ereignis("click", "hilfe", thema)} '
            f'title="{T("hilfe.knopf")}" aria-label="{T("hilfe.knopf")}">?</button>')


def hilfe_json(thema):
    def links(text):
        return re.sub(r"\[\[(\w+)(?:\|([^\]]+))?\]\]",
                      lambda m: (f'<a href="#" {bei_ereignis("click", "hilfe", m.group(1))}>'
                                 + (m.group(2) or T(f"hilfe.{m.group(1)}.titel")) + "</a>")
                      if m.group(1) in HILFE_THEMEN else html.escape(m.group(2) or m.group(1).capitalize()), text)     # Thema eines ausgeschalteten Moduls: nur das Wort
    if thema in HILFE_THEMEN:
        return {"titel": T(f"hilfe.{thema}.titel"), "text": links(T(f"hilfe.{thema}.text"))}
    liste = "".join(f'<li><a href="#" {bei_ereignis("click", "hilfe", t)}>{T(f"hilfe.{t}.titel")}</a></li>'
                    for t in HILFE_THEMEN)
    return {"titel": T("hilfe.verzeichnis"), "text": f"<ul>{liste}</ul>"}


def hilfe_rahmen():
    """Das Hilfefenster (einmal pro Seite) und das Skript dazu."""
    return (f'<dialog id="hilfe-dlg"><div class="hilfe-kopf">'
            f'<b id="hilfe-titel"></b><button type="button" {bei_ereignis("click", "dialogZu")} '
            f'title="{T("hilfe.schliessen")}">✕</button></div><div id="hilfe-text"></div>'
            f'<p class="klein" style="margin:10px 0 0"><a href="#" {bei_ereignis("click", "hilfe", "index")}>📖 '
            f'{T("hilfe.verzeichnis")}</a></p></dialog>'
            + SKRIPT + 'function hilfe(t){var d=document.getElementById("hilfe-dlg");fetch("/hilfe?t="+encodeURIComponent(t))'
            '.then(function(r){return r.json()}).then(function(j){document.getElementById("hilfe-titel").textContent=j.titel;'
            'var x=document.getElementById("hilfe-text");x.innerHTML=j.text;x.scrollTop=0;if(!d.open)d.showModal()})}'
            'aktion({hilfe:function(el,t){hilfe(t);return false}});'
            'document.getElementById("hilfe-dlg").addEventListener("click",function(ev){if(ev.target===this)this.close()})</script>')


FAQ_THEMEN = ["ansicht", "workspace", "einstellen", "esp32", "module", "kameras", "pins", "verbindungen", "dupont", "anbringen", "gruen"]     # + Einträge der Kern-Module (FAQ_THEMEN.extend)
# Anleitungen (Seite /anleitungen): Sensoren an einen ESP32 anschließen. Reihenfolge = Reihenfolge auf der Seite.
ANLEITUNGEN = ["pinbelegung", "i2c_klima", "ds18b20", "bodenfeuchte", "dht22"]      # Reihenfolge = Reihenfolge auf der Seite


def faq_kameras_html():
    """Für die Anleitung: welche Kameras hier hängen und ob sie einen Fokusmotor haben."""
    zeilen = []
    for k in KAMERAS.values():
        info = json_lesen(k.ordner / "kamera_info.json", {})
        if not info.get("sensor"):
            fokus = T("faq.unbekannt")
        elif info.get("af") and mit_kamera(k, lade_config).get("fokus_motor") != "nein":
            fokus = T("faq.fokus_motor")
        else:
            fokus = T("faq.fokus_fest")
        zeilen.append(f'<li>{T("faq.kamera_zeile", name=html.escape(kamera_name(k)), sensor=html.escape(str(info.get("sensor") or "?")), fokus=fokus)}'
                      + (f' – <a href="{k.basis}/schaerfe">🔍 {T("schaerfe.titel")}</a>' if darf("einstellungen") and modul_an("kamera") else "") + '</li>')
    if not zeilen:
        return ""
    return f'<div style="background:var(--bg);border-radius:8px;padding:8px 12px;margin:8px 0"><b>{T("faq.deine_kameras")}</b><ul style="margin:4px 0">{"".join(zeilen)}</ul></div>'


FAQ_STIL = (STIL + 'details.faq summary{cursor:pointer;font-size:17px}details.faq[open] summary{margin-bottom:10px}'
            '.faq-text{overflow-x:auto}.faq-text table{border-collapse:collapse;width:100%}.faq-text td,.faq-text th{border-bottom:1px solid var(--linie);'
            'padding:6px;text-align:left;vertical-align:top}.faq-text li{margin:4px 0}</style>')
FAQ_JS = (SKRIPT + 'function faqAuf(k){const d=document.getElementById(k);if(d)d.open=true}aktion({faqAuf:function(el,k){faqAuf(k)}});'
          'if(location.hash)faqAuf(location.hash.slice(1));'
          'addEventListener("hashchange",function(){faqAuf(location.hash.slice(1))})</script>')


def seite_faq():
    # feste Einträge des Grundprogramms + Einträge der laufenden Module (fs.faq): wer ein Modul nicht hat, sieht
    # auch seine Fragen nicht
    eintraege = [(k, T(f"faq.{k}.frage"), (faq_kameras_html() if k == "linse" else "") + T(f"faq.{k}.antwort"))
                 for k in FAQ_THEMEN] + modul_faq_liste()
    da = {k for k, _, _ in eintraege}       # Verweise auf Fragen eines ausgeschalteten Moduls: nur der Text
    eintraege = [(k, frage, re.sub(r'<a href="#(\w+)"[^>]*>(.*?)</a>', lambda m: m.group(0) if m.group(1) in da else m.group(2),
                                   antwort, flags=re.S)) for k, frage, antwort in eintraege]
    teile = [f'<details class="karte faq" id="{html.escape(k)}"><summary><b>{frage}</b></summary>'
             f'<div class="faq-text">{antwort}</div></details>' for k, frage, antwort in eintraege]
    inhalt = (f'<div class="karte"><h2 style="margin-top:0">❓ {T("faq.titel")}</h2><p>{T("faq.intro")}</p>'
              f'<p>' + " · ".join(f'<a href="#{html.escape(k)}" {bei_ereignis("click", "faqAuf", k)}>{frage}</a>'
                                   for k, frage, _ in eintraege) + '</p></div>'
              + "".join(teile)
              + FAQ_STIL + FAQ_JS)
    return seite(T("faq.titel"), inhalt, aktiv="faq")


def seite_anleitungen():
    """Schritt-für-Schritt-Anleitungen (für alle Konten). Texte: anl.<thema>.titel/text im Sprachpaket."""
    eintraege = [(k, T(f"anl.{k}.titel"), T(f"anl.{k}.text")) for k in ANLEITUNGEN] + modul_anleitungen_liste()
    teile = [f'<details class="karte faq" id="{html.escape(k)}"><summary><b>{titel}</b></summary>'
             f'<div class="faq-text">{text}</div></details>' for k, titel, text in eintraege]
    inhalt = (f'<div class="karte"><h2 style="margin-top:0">📘 {T("anl.titel")}</h2><p>{T("anl.intro")}</p>'
              f'<p class="klein">⚠️ {T("anl.hinweis")}</p><p>'
              + " · ".join(f'<a href="#{html.escape(k)}" {bei_ereignis("click", "faqAuf", k)}>{titel}</a>'
                           for k, titel, _ in eintraege)
              + f'</p><p class="klein"><a href="/faq">❓ {T("faq.titel")}</a></p></div>' + "".join(teile)
              + FAQ_STIL + FAQ_JS)
    return seite(T("anl.titel"), inhalt, aktiv="anleitungen")


# Adressen (bausteine/einhaengen.py)
route("GET", "/faq", lambda a: seite_faq(), ALLE)
route("GET", "/anleitungen", lambda a: seite_anleitungen(), ALLE)
