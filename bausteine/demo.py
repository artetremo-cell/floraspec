# Baustein von Planty healthcare: Demo: Bildergalerie vor dem ersten Login, Democam ohne eigene Kamera.
# Kein eigenständiges Modul: planty.py lädt alle Bausteine der Reihe nach in einen gemeinsamen
# Namensraum (wie früher die eine große Datei). Reihenfolge und Übersicht: bausteine/README.md

# Die Bilder in marke/demo/ entstehen mit werkzeuge/demo_bilder.py aus einer Testinstanz (Fake-Kamera,
# keine echten Daten). Nach größeren Änderungen am Aussehen neu aufnehmen. Fehlt ein Bild, wird es übersprungen.
DEMO_ORDNER = MARKE_ORDNER / "demo"
DEMO_BILDER = ("alle", "uebersicht", "klima", "tagebuch", "kalender", "einstellungen", "telegram", "handy")


def demo_vorhanden():
    return [n for n in DEMO_BILDER if (DEMO_ORDNER / f"{n}.jpg").is_file()]


def seite_demo():
    """Ohne Anmeldung: was Planty kann, in Bildern (Diashow mit Pfeilen, Tasten und Wischen)."""
    bilder = demo_vorhanden()
    if not bilder:
        inhalt = f'<p>{T("demo.keine")}</p>'
    else:
        punkte = "".join(f'<button type="button" class="demo-punkt" aria-label="{i + 1}" onclick="demoZeig({i})"></button>'
                         for i in range(len(bilder)))
        folien = "".join(f'<figure class="demo-folie" data-i="{i}"{"" if i == 0 else " hidden"}>'
                         f'<img src="/demo/{n}.jpg" alt="{html.escape(T("demo.bild." + n))}" loading="lazy">'
                         f'<figcaption><b>{T("demo.bild." + n)}</b><br><span class="klein">{T("demo.text." + n)}</span></figcaption></figure>'
                         for i, n in enumerate(bilder))
        inhalt = (f'<div class="demo-buehne"><button type="button" class="demo-pfeil" onclick="demoZeig(demoI-1)" aria-label="←">‹</button>'
                  f'<div class="demo-folien">{folien}</div>'
                  f'<button type="button" class="demo-pfeil" onclick="demoZeig(demoI+1)" aria-label="→">›</button></div>'
                  f'<div class="demo-punkte">{punkte}</div>'
                  "<script>var demoI=0;function demoZeig(i){var f=document.querySelectorAll('.demo-folie'),p=document.querySelectorAll('.demo-punkt');"
                  "demoI=(i+f.length)%f.length;f.forEach(function(x,k){x.hidden=k!=demoI});p.forEach(function(x,k){x.classList.toggle('an',k==demoI)})}"
                  "demoZeig(0);document.addEventListener('keydown',function(e){if(e.key=='ArrowLeft')demoZeig(demoI-1);if(e.key=='ArrowRight')demoZeig(demoI+1)});"
                  "var demoX=null;document.addEventListener('touchstart',function(e){demoX=e.touches[0].clientX});"
                  "document.addEventListener('touchend',function(e){if(demoX===null)return;var d=e.changedTouches[0].clientX-demoX;"
                  "if(Math.abs(d)>50)demoZeig(demoI+(d<0?1:-1));demoX=null})</script>")
    zurueck = f'<p><a href="/login"><button type="button">← {T("demo.zurueck")}</button></a></p>'
    return seite(T("demo.titel"), f"""<div class="karte" style="max-width:1100px;margin:20px auto">
<h2 style="margin-top:0">✨ {T("demo.titel")}</h2><p>{T("demo.intro")}</p>{inhalt}{zurueck}</div>
<style>.demo-buehne{{display:flex;align-items:center;gap:8px}}.demo-folien{{flex:1;min-width:0}}
.demo-folie{{margin:0}}.demo-folie img{{width:100%;border-radius:10px;border:1px solid var(--linie);box-shadow:0 4px 18px var(--schatten)}}
.demo-folie figcaption{{margin-top:10px}}.demo-pfeil{{font-size:34px;line-height:1;padding:6px 12px;background:var(--feld);color:var(--text)}}
.demo-punkte{{display:flex;justify-content:center;gap:8px;margin:12px 0}}.demo-punkt{{width:12px;height:12px;padding:0;border-radius:50%;
background:var(--linie)}}.demo-punkt.an{{background:var(--akzent)}}@media(max-width:600px){{.demo-pfeil{{display:none}}}}</style>""",
                 oeffentlich=True)


def demo_bild_senden(handler, name):
    if name not in demo_vorhanden():
        return handler.senden(T("http.nicht_gefunden"), "text/plain; charset=utf-8", 404)
    daten = (DEMO_ORDNER / f"{name}.jpg").read_bytes()
    handler.send_response(200)
    handler.send_header("Content-Type", "image/jpeg")
    handler.send_header("Content-Length", str(len(daten)))
    handler.send_header("Cache-Control", "public, max-age=86400")
    handler.end_headers()
    handler.wfile.write(daten)


def democam_karte():
    """Noch keine Kamera: ein Platzhalter, der zur Einrichtung einer frischen Kamera führt (nur Admins)."""
    if KAMERAS or not darf("kameras"):
        return ""
    return f"""<a href="/usb" style="text-decoration:none;color:inherit"><div class="karte kamkarte democam">
<div class="oben">📷 {T("demo.cam_name")}</div><h3 style="margin:2px 0 10px">🌱 {T("demo.cam_titel")}</h3>
<div class="democam-bild"><img src="/marke/floraspec-icon.svg" alt=""></div>
<p>{T("demo.cam_text")}</p><p><span class="knopf-look">🔌 {T("demo.cam_knopf")}</span></p></div></a>
<style>.democam{{border:3px dashed var(--akzent);opacity:.92}}.democam:hover{{opacity:1}}.democam-bild{{display:flex;justify-content:center;
align-items:center;aspect-ratio:4/3;border-radius:10px;background:var(--bg)}}.democam-bild img{{width:38%;opacity:.55}}
.knopf-look{{display:inline-block;background:var(--akzent);color:#fff;border-radius:8px;padding:8px 14px;font-weight:600}}</style>"""
