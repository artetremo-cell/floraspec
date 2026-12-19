# Kern-Modul „demo“ von FloraSpec: Bildergalerie vor dem ersten Login (Seite /demo ohne Anmeldung, Knopf auf der Login-Seite).
# Läuft wie ein Baustein im gemeinsamen Namensraum (module/README.md, „Kern-Module“).

# Die Bilder in marke/demo/ entstehen mit werkzeuge/demo_bilder.py aus einer Testinstanz (Fake-Kamera,
# keine echten Daten). Nach größeren Änderungen am Aussehen neu aufnehmen. Fehlt ein Bild, wird es übersprungen.
DEMO_ORDNER = MARKE_ORDNER / "demo"
DEMO_BILDER = ("alle", "uebersicht", "klima", "tagebuch", "kalender", "einstellungen", "telegram", "handy")


def demo_vorhanden():
    return [n for n in DEMO_BILDER if (DEMO_ORDNER / f"{n}.jpg").is_file()]


def seite_demo():
    """Ohne Anmeldung: was FloraSpec kann, in Bildern (Diashow mit Pfeilen, Tasten und Wischen)."""
    bilder = demo_vorhanden()
    if not bilder:
        inhalt = f'<p>{T("demo.keine")}</p>'
    else:
        punkte = "".join(f'<button type="button" class="demo-punkt" aria-label="{i + 1}" {bei_ereignis("click", "demoZeig", i)}></button>'
                         for i in range(len(bilder)))
        folien = "".join(f'<figure class="demo-folie" data-i="{i}"{"" if i == 0 else " hidden"}>'
                         f'<img src="/demo/{n}.jpg" alt="{html.escape(T("demo.bild." + n))}" loading="lazy">'
                         f'<figcaption><b>{T("demo.bild." + n)}</b><br><span class="klein">{T("demo.text." + n)}</span></figcaption></figure>'
                         for i, n in enumerate(bilder))
        inhalt = (f'<div class="demo-buehne"><button type="button" class="demo-pfeil" {bei_ereignis("click", "demoWeiter", -1)} aria-label="←">‹</button>'
                  f'<div class="demo-folien">{folien}</div>'
                  f'<button type="button" class="demo-pfeil" {bei_ereignis("click", "demoWeiter", 1)} aria-label="→">›</button></div>'
                  f'<div class="demo-punkte">{punkte}</div>'
                  + SKRIPT + "var demoI=0;function demoZeig(i){var f=document.querySelectorAll('.demo-folie'),p=document.querySelectorAll('.demo-punkt');"
                  "demoI=(i+f.length)%f.length;f.forEach(function(x,k){x.hidden=k!=demoI});p.forEach(function(x,k){x.classList.toggle('an',k==demoI)})}"
                  "aktion({demoZeig:function(el,i){demoZeig(i)},demoWeiter:function(el,n){demoZeig(demoI+n)}});demoZeig(0);document.addEventListener('keydown',function(e){if(e.key=='ArrowLeft')demoZeig(demoI-1);if(e.key=='ArrowRight')demoZeig(demoI+1)});"
                  "var demoX=null;document.addEventListener('touchstart',function(e){demoX=e.touches[0].clientX});"
                  "document.addEventListener('touchend',function(e){if(demoX===null)return;var d=e.changedTouches[0].clientX-demoX;"
                  "if(Math.abs(d)>50)demoZeig(demoI+(d<0?1:-1));demoX=null})</script>")
    zurueck = f'<p><a href="/login"><button type="button">← {T("demo.zurueck")}</button></a></p>'
    return seite(T("demo.titel"), f"""<div class="karte" style="max-width:1100px;margin:20px auto">
<h2 style="margin-top:0">✨ {T("demo.titel")}</h2><p>{T("demo.intro")}</p>{inhalt}{zurueck}</div>
{STIL}.demo-buehne{{display:flex;align-items:center;gap:8px}}.demo-folien{{flex:1;min-width:0}}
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


def demo_oeffentlich(handler, u):
    """Haken oeffentlich_get: /demo und /demo/<bild>.jpg ohne Anmeldung."""
    if u.path == "/demo":
        handler.senden(seite_demo())
        return True
    if u.path.startswith("/demo/") and u.path.endswith(".jpg"):
        demo_bild_senden(handler, u.path[6:-4])
        return True
    return False


def demo_login_knopf():
    """Vor dem ersten eigenen Login: Wer FloraSpec gerade installiert hat, kann sich vorher ansehen, was es kann."""
    if admin_da():
        return ""
    return (f'<p style="border-top:1px solid var(--linie);padding-top:12px"><a href="/demo"><button type="button">'
            f'✨ {T("demo.knopf")}</button></a><br><span class="klein">{T("demo.knopf_hilfe")}</span></p>')


haken_anmelden("oeffentlich_get", demo_oeffentlich)
haken_anmelden("login_unten", demo_login_knopf)
sprachschluessel_anmelden(lambda: {f"demo.{x}.{k}" for k in DEMO_BILDER for x in ("bild", "text")})
