# Kern-Modul „kamera“ von FloraSpec: Schärfe und Autofokus.
# Läuft im gemeinsamen Namensraum (modul.json → "bausteine"); Regeln: bausteine/README.md, Abschnitt „Kern-Module“.

# Die meisten ESP32-Kameras haben eine fest eingeschraubte Linse (von Hand drehbar) – dafür misst der
# Schärfe-Assistent live, wie scharf das Bild ist. Kameras mit Fokusmotor (OV5640 „AF“) stellt FloraSpec selbst
# scharf: Linse in Schritten verfahren, jeweils die Schärfe messen, die beste Stelle nehmen (Kontrast-Autofokus,
# ohne die Autofokus-Firmware des Sensorherstellers). Ab Kamera-Firmware floraspec-6.
FOKUS_MAX = 1023
FOKUS_MODI = ("aus", "auto", "manuell")
FOKUS_TAGE = 1                          # Automatik: so oft neu scharfstellen (dazu beim Umschalten und auf Knopfdruck)
FOKUS_MIN_HELL = 35                     # dunklere Bilder taugen nicht zum Scharfstellen (Licht aus)
FOKUS_MIN_UNTERSCHIED = 1.12            # beste/schlechteste Schärfe – darunter bewegt sich keine Linse
AUTOFOKUS = {}                          # Kamera-ID → {"laeuft", "prozent", "meldung", "fehler", "ergebnis"}
autofokus_sperre = threading.Lock()


def fokus_moeglich(info=None):
    """Könnte diese Kamera einen Fokusmotor haben, den die Firmware steuern kann? /status meldet „af“: 1 bei jedem OV5640 –
    ob das Modul wirklich einen Motor hat, lässt sich nicht auslesen. Darum kann man es abwählen (fokus_motor „nein“);
    auch ein Suchlauf, bei dem sich die Schärfe nicht ändert, trägt das ein."""
    info = (kamera_info() if _aktuell.get() else {}) if info is None else info
    return bool(info.get("af")) and not (_aktuell.get() and lade_config().get("fokus_motor") == "nein")


def fokus_motor_merken(da):
    """Einstellung „hat einen Fokusmotor“ für diese Kamera; ohne Motor wird auch die Linse nicht mehr angesteuert."""
    with config_sperre:                     # nur diese Felder ändern (speichere_config nimmt die Sperre selbst)
        roh = lade_gesamt()
        for e in roh["kameras"]:
            if e["id"] == P().id:
                e.update(fokus_motor="" if da else "nein", **({} if da else {"fokus_modus": "aus"}))
        speichere_gesamt(roh)
    if not da:
        (P().ordner / "fokus.json").unlink(missing_ok=True)
    melde("Fokusmotor: " + ("vorhanden" if da else "keiner – Linse wird von Hand eingestellt"))


class KeinFokusmotor(ValueError):
    """Suchlauf ohne jeden Unterschied: Da bewegt sich keine Linse."""


def fokus_setzen(cfg, wert):
    kamera_anfrage(cfg, f"/control?var=fokus&val={min(FOKUS_MAX, max(0, int(wert)))}", 5)


def autofokus_lauf(cfg, fortschritt=None):
    """Kontrast-Autofokus (Aufrufer hält P().foto_sperre): grob in 64er-Schritten, dann fein um das Beste herum.
    Gibt (Position, Schärfe) zurück; ValueError mit lesbarem Text, wenn es nicht geht (zu dunkel, kein Motor)."""
    bereich = schaerfe_bereich(punkte_fuer())
    werte = {}
    alt = int(cfg.get("fokus_wert", STANDARD["fokus_wert"]))

    def messen(pos):
        fokus_setzen(cfg, pos)
        time.sleep(0.25)                     # Linse einschwingen lassen
        kamera_anfrage(cfg, "/capture", 8)   # Bild aus dem Puffer der Kamera ist noch von vorher
        werte[pos], hell = schaerfe_messen(kamera_anfrage(cfg, "/capture", 8), bereich)
        return hell
    grob = list(range(0, FOKUS_MAX, 64)) + [FOKUS_MAX]
    for i, pos in enumerate(grob):
        hell = messen(pos)
        if i == 0 and hell < FOKUS_MIN_HELL:
            fokus_setzen(cfg, alt)
            raise ValueError(T("fokus.zu_dunkel"))
        if fortschritt:
            fortschritt(int(70 * (i + 1) / len(grob)))
    beste = max(werte, key=werte.get)
    fein = [p for p in range(max(0, beste - 48), min(FOKUS_MAX, beste + 48) + 1, 16) if p not in werte]
    for i, pos in enumerate(fein):
        messen(pos)
        if fortschritt:
            fortschritt(70 + int(30 * (i + 1) / max(1, len(fein))))
    beste = max(werte, key=werte.get)
    if werte[beste] < FOKUS_MIN_UNTERSCHIED * max(1, min(werte.values())):
        fokus_setzen(cfg, alt)
        raise KeinFokusmotor(T("fokus.kein_motor"))
    fokus_setzen(cfg, beste)
    return beste, werte[beste]


def autofokus_speichern(pos, schaerfe):
    with config_sperre:
        roh = lade_gesamt()
        for e in roh["kameras"]:
            if e["id"] == P().id:
                e["fokus_wert"] = pos
        speichere_gesamt(roh)
    json_schreiben(P().ordner / "fokus.json", {"zeit": datetime.now().replace(microsecond=0).isoformat(),
                                               "wert": pos, "schaerfe": schaerfe})
    melde(f"Autofokus: Linse auf {pos} von {FOKUS_MAX} (Schärfe {schaerfe})")


def autofokus_starten():
    """Knopf „Jetzt scharfstellen“: Suchlauf im Hintergrund, Fortschritt über AUTOFOKUS[Kamera-ID]."""
    kid = P().id
    with autofokus_sperre:
        if AUTOFOKUS.get(kid, {}).get("laeuft"):
            return
        AUTOFOKUS[kid] = {"laeuft": True, "prozent": 0, "meldung": "", "fehler": False}

    def lauf():
        zustand = AUTOFOKUS[kid]
        try:
            if not P().foto_sperre.acquire(timeout=180):
                raise ValueError(T("kamera.beschaeftigt"))
            try:
                pos, schaerfe = autofokus_lauf(lade_config(), lambda n: zustand.update(prozent=n))
            finally:
                P().foto_sperre.release()
            autofokus_speichern(pos, schaerfe)
            zustand.update(meldung=T("fokus.fertig", wert=pos, max=FOKUS_MAX), fehler=False)
        except Exception as e:
            if isinstance(e, KeinFokusmotor):
                fokus_motor_merken(False)
            zustand.update(meldung=str(e), fehler=True)
            melde(f"Autofokus nicht möglich: {e}")
        finally:
            zustand.update(laeuft=False, prozent=100)
    threading.Thread(target=contextvars.copy_context().run, args=(lauf,), daemon=True, name=f"autofokus-{kid}").start()


def fokus_automatisch(cfg):
    """Vor einem Foto (Aufrufer hält P().foto_sperre): bei Fokus „auto“ einmal am Tag neu scharfstellen."""
    if cfg.get("fokus_modus") != "auto" or not fokus_moeglich():
        return
    zuletzt = json_lesen(P().ordner / "fokus.json", {}).get("zeit", "")
    try:
        if zuletzt and datetime.now() - datetime.fromisoformat(zuletzt) < timedelta(days=FOKUS_TAGE):
            return
    except ValueError:
        pass
    try:
        autofokus_speichern(*autofokus_lauf(cfg))
        cfg["fokus_wert"] = lade_config()["fokus_wert"]
    except KeinFokusmotor as e:             # nicht vor jedem Foto wieder probieren
        fokus_motor_merken(False)
        cfg.update(fokus_motor="nein", fokus_modus="aus")
        melde(f"Autofokus: {e}")
    except ValueError:                      # zu dunkel: nächstes Foto
        pass
    except Exception as e:
        melde(f"Autofokus übersprungen: {e}")


def seite_schaerfe(meldung="", fehler=False):
    """Schärfe-Assistent (Linse von Hand drehen, FloraSpec misst live) und – bei Kameras mit Fokusmotor – Autofokus."""
    c = lade_config()
    e = html.escape
    info = kamera_info()
    af = fokus_moeglich(info)
    sensor = str(info.get("sensor") or "")
    x1, y1, x2, y2 = schaerfe_bereich(punkte_fuer())
    motor_form = lambda da, text: (f'<form method="post" action="/fokus" style="display:inline"><input type="hidden" name="aktion" value="motor">'
                                   f'<button name="motor" value="{"ja" if da else "nein"}" class="zweit">{text}</button></form>')
    if af:
        art = T("schaerfe.mit_motor") + "</p><p>" + motor_form(False, T("fokus.motor_nein"))
    elif info.get("af"):
        art = T("schaerfe.motor_abgewaehlt", sensor=e(sensor)) + "</p><p>" + motor_form(True, T("fokus.motor_ja"))
    elif sensor.upper() == "OV5640":
        art = T("schaerfe.ov5640_ohne", fw=e(str(info.get("firmware") or "?")))
    else:
        art = T("schaerfe.ohne_motor", sensor=e(sensor or "?"))
    meldung_html = (f'<p class="{"minus" if fehler else "plus"}"><b>{e(meldung)}</b></p>' if meldung else "")
    assistent = f"""<div class="karte"><h3 style="margin-top:0">🔍 {T("schaerfe.titel")}{hilfe_knopf("schaerfe")}</h3>
{meldung_html}{kamera_info_html(info)}<p>{art}</p>
<p><button type="button" id="sch-knopf" {bei_ereignis("click", "schUmschalten")}>▶ {T("schaerfe.start")}</button>
<button type="button" {bei_ereignis("click", "schVergessen")}>{T("schaerfe.best_vergessen")}</button>
<a href="/faq#linse">{T("schaerfe.anleitung_link")}</a></p>
<div style="display:flex;gap:18px;flex-wrap:wrap;align-items:flex-start">
<div style="position:relative;max-width:640px;flex:1 1 320px"><img id="sch-bild" alt="" style="width:100%;border-radius:8px;background:var(--bg);min-height:120px;display:block">
<div title="{e(T("schaerfe.bereich"))}" style="position:absolute;left:{x1 * 100:.1f}%;top:{y1 * 100:.1f}%;width:{(x2 - x1) * 100:.1f}%;height:{(y2 - y1) * 100:.1f}%;border:2px dashed #ffd400;border-radius:6px;pointer-events:none"></div></div>
<div style="flex:1 1 220px;min-width:220px"><div class="klein">{T("schaerfe.wert")}</div>
<div id="sch-zahl" style="font-size:52px;font-weight:700;line-height:1.1">–</div>
<div id="sch-trend" style="font-size:20px;min-height:28px"></div>
<div style="background:var(--bg);border-radius:8px;height:22px;overflow:hidden;margin:8px 0"><div id="sch-balken" style="height:100%;width:0;background:var(--plus);transition:width .3s"></div></div>
<div class="klein" id="sch-best">{T("schaerfe.best_leer")}</div>
<div class="klein" id="sch-hinweis" style="margin-top:8px"></div></div></div>
<p class="klein">{T("schaerfe.erklaerung")}</p></div>"""
    fokus = ""
    if af:
        modus = c.get("fokus_modus", "aus")
        wert = int(c.get("fokus_wert", STANDARD["fokus_wert"]))
        letzt = json_lesen(P().ordner / "fokus.json", {})
        stand = ""
        if letzt.get("zeit"):
            stand = (T("fokus.stand_fehler", zeit=e(datum_zeit_kurz(letzt["zeit"])), fehler=e(letzt["fehler"])) if letzt.get("fehler")
                     else T("fokus.stand", zeit=e(datum_zeit_kurz(letzt["zeit"])), wert=int(letzt.get("wert", 0)), max=FOKUS_MAX))
        optionen = "".join(f'<option value="{m}"{" selected" if m == modus else ""}>{T("fokus.modus_" + m)}</option>' for m in FOKUS_MODI)
        fokus = f"""<div class="karte"><h3 style="margin-top:0">🎯 {T("fokus.titel")}</h3>
<form method="post" action="/fokus"><input type="hidden" name="aktion" value="speichern">
<label>{T("fokus.modus")}</label><select name="fokus_modus">{optionen}</select>
<label>{T("fokus.position", max=FOKUS_MAX)}</label>
<div style="display:flex;gap:10px;align-items:center"><input type="range" name="fokus_wert" id="fokus-wert" min="0" max="{FOKUS_MAX}" value="{wert}" style="flex:1"
{bei_ereignis("input", "wertDaneben")} {bei_ereignis("change", "fokusBewegen")}><output style="min-width:3em">{wert}</output></div>
<p class="klein">{T("fokus.position_hilfe")}</p>
<p><button>{T("fokus.speichern")}</button> <button type="button" id="af-knopf" {bei_ereignis("click", "autofokus")}>⚡ {T("fokus.jetzt")}</button>
<span id="af-stand" class="klein">{stand}</span></p></form><p class="klein">{T("fokus.erklaerung")}</p></div>"""
    texte = json.dumps({"start": "▶ " + T("schaerfe.start"), "stop": "⏸ " + T("schaerfe.stop"), "besser": "↑ " + T("schaerfe.besser"),
                        "schlechter": "↓ " + T("schaerfe.schlechter"), "gleich": "→ " + T("schaerfe.gleich"),
                        "best": T("schaerfe.best"), "dunkel": T("schaerfe.dunkel"), "fehler": T("schaerfe.fehler"),
                        "af_laeuft": T("fokus.laeuft")}).replace("<", "\\u003c")
    skript = SKRIPT + """
const schT=%s;let schAn=false,schBest=0,schLetzt=[],schUrl=null,schVor=null;
function schZeigen(w){const z=document.getElementById("sch-zahl"),b=document.getElementById("sch-balken");
if(w!==undefined){z.textContent=w;schBest=Math.max(schBest,w)}
const jetzt=schLetzt.length?schLetzt.reduce((a,x)=>a+x,0)/schLetzt.length:0;
b.style.width=(schBest?Math.min(100,jetzt/schBest*100):0)+"%%";
document.getElementById("sch-best").textContent=schBest?schT.best.replace("{wert}",schBest):"";}
function schHolen(){if(!schAn)return;fetch("schaerfe.jpg?t="+Date.now()).then(r=>{if(!r.ok)throw new Error(r.status);
const w=+r.headers.get("X-FloraSpec-Schaerfe"),h=+r.headers.get("X-FloraSpec-Helligkeit");return r.blob().then(b=>({b,w,h}))})
.then(({b,w,h})=>{if(schUrl)URL.revokeObjectURL(schUrl);schUrl=URL.createObjectURL(b);document.getElementById("sch-bild").src=schUrl;
schLetzt.push(w);if(schLetzt.length>3)schLetzt.shift();const t=document.getElementById("sch-trend");
if(schVor!==null)t.textContent=w>schVor*1.03?schT.besser:w<schVor*0.97?schT.schlechter:schT.gleich;schVor=w;
document.getElementById("sch-hinweis").textContent=h<%d?schT.dunkel:"";schZeigen(w);setTimeout(schHolen,250)})
.catch(()=>{document.getElementById("sch-hinweis").textContent=schT.fehler;setTimeout(schHolen,3000)})}
function schUmschalten(){schAn=!schAn;document.getElementById("sch-knopf").textContent=schAn?schT.stop:schT.start;if(schAn){schVor=null;schHolen()}}
function fokusBewegen(v){fetch("fokus",{method:"POST",body:new URLSearchParams({aktion:"bewegen",fokus_wert:v})});schVor=null}
function autofokus(){const k=document.getElementById("af-knopf");k.disabled=true;
fetch("fokus",{method:"POST",body:new URLSearchParams({aktion:"auto"})}).then(()=>afStand())}
function afStand(){fetch("fokus/status").then(r=>r.json()).then(d=>{const s=document.getElementById("af-stand");
if(d.laeuft){s.textContent=schT.af_laeuft.replace("{prozent}",d.prozent);setTimeout(afStand,1000)}
else{s.textContent=d.meldung||"";document.getElementById("af-knopf").disabled=false;
if(!d.fehler&&d.wert!==undefined){const r=document.getElementById("fokus-wert");if(r){r.value=d.wert;r.nextElementSibling.value=d.wert}}}})}
aktion({schUmschalten:schUmschalten,schVergessen:()=>{schBest=0;schZeigen()},fokusBewegen:el=>fokusBewegen(el.value),autofokus:()=>autofokus()});
</script>""" % (texte, FOKUS_MIN_HELL)
    return seite(T("schaerfe.titel"), assistent + fokus + skript, aktiv="einstellungen")


def fokus_post(form):
    """POST /k/<id>/fokus: aktion speichern (Formular), bewegen / auto (aus dem Skript, Antwort JSON).
    Gibt (Meldung, Fehler, als_json) zurück."""
    aktion = form.get("aktion", [""])[0]
    als_json = aktion in ("bewegen", "auto")
    if aktion == "motor" and form.get("motor", [""])[0] in ("ja", "nein"):
        if AUTOFOKUS.get(P().id, {}).get("laeuft"):
            return T("kamera.beschaeftigt"), True, False
        fokus_motor_merken(form["motor"][0] == "ja")
        return T("meldung.gespeichert"), False, False
    if not fokus_moeglich():
        return T("fokus.nicht_moeglich"), True, als_json
    if aktion == "auto":
        autofokus_starten()
        return T("fokus.gestartet"), False, True
    try:
        wert = int(form.get("fokus_wert", [""])[0])
    except ValueError:
        return T("fehler.zahl", feld=T("fokus.position", max=FOKUS_MAX)), True, als_json
    if not 0 <= wert <= FOKUS_MAX:
        return T("fehler.bereich", feld=T("fokus.position", max=FOKUS_MAX), von=0, bis=FOKUS_MAX), True, als_json
    cfg = lade_config()
    if aktion == "bewegen":
        if AUTOFOKUS.get(P().id, {}).get("laeuft") or not P().foto_sperre.acquire(timeout=20):
            return T("kamera.beschaeftigt"), True, True
        try:
            fokus_setzen(cfg, wert)
        finally:
            P().foto_sperre.release()
        return "", False, True
    if aktion != "speichern":
        return T("http.nicht_gefunden"), True, False
    modus = form.get("fokus_modus", [""])[0]
    if modus not in FOKUS_MODI:
        return T("http.ungueltig"), True, False
    cfg.update(fokus_modus=modus, fokus_wert=wert)
    speichere_config(cfg)
    melde(f"Fokus: {modus}" + (f", Linse {wert}" if modus == "manuell" else ""))
    if modus == "auto":
        autofokus_starten()
        return T("fokus.gespeichert_auto"), False, False
    return T("meldung.gespeichert"), False, False
