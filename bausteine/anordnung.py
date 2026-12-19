# Baustein von FloraSpec: Übersicht frei anordnen: Blöcke, Kacheln und Infos je Konto verschieben und ausblenden.
# Kein eigenständiges Modul: floraspec.py lädt alle Bausteine der Reihe nach in einen gemeinsamen
# Namensraum (wie früher die eine große Datei). Reihenfolge und Übersicht: bausteine/README.md

# Jede Person richtet sich die Übersicht selbst ein (gespeichert im Konto, gilt für alle Kameras).
# Neue Teile, die ein Update bringt, erscheinen hinten an ihrer Liste, bis man sie verschiebt.
UB_LISTEN = {
    "bloecke": ("kopf", "netz", "kacheln", "diagramme", "pflanzen", "foto", "zusatz", "ausreisser", "tagebuch", "klima",
                "kalender", "tage", "protokoll"),
    "kacheln": ("wachstum", "schnitt", "gesamt", "flaeche", "vpd"),      # + Kacheln der Module (substrat, gelbtafel …)
    "infos": ("tag", "keimphase", "standort", "lampe", "licht", "intervall", "letztes_foto"),
}
UB_PFLICHT = {"bloecke": ("kopf",)}     # ohne Kopf fände man den Knopf „Anpassen“ nicht mehr


def ub_einstellung():
    u = (_konto.get() or {}).get("uebersicht")
    return u if isinstance(u, dict) else {}


def ub_reihe(liste):
    """(Reihenfolge, ausgeblendet) einer Liste für das angemeldete Konto."""
    e = ub_einstellung().get(liste)
    e = e if isinstance(e, dict) else {}
    erlaubt = ub_erlaubt(liste)
    reihe = [i for i in e.get("reihe", []) if i in erlaubt] if isinstance(e.get("reihe"), list) else []
    reihe = list(dict.fromkeys(reihe)) + [i for i in erlaubt if i not in reihe]
    aus = {i for i in e.get("aus", []) if i in erlaubt and i not in UB_PFLICHT.get(liste, ())} \
        if isinstance(e.get("aus"), list) else set()
    return reihe, aus


def ub_anordnen(liste, teile, klasse="", tag="div"):
    """teile: {id: html}. Leere Teile (gibt es gerade nicht) fallen weg. Ausgeblendete bleiben im HTML (versteckt),
    damit man sie beim Anpassen wieder einschalten kann."""
    reihe, aus = ub_reihe(liste)
    namen = ub_namen(liste)
    stuecke = []
    for i in reihe:
        h = teile.get(i) or ""
        if not h.strip():
            continue
        stuecke.append(f'<{tag} class="ub-teil{" ub-aus" if i in aus else ""}" data-ub="{i}" '
                       f'data-ub-name="{html.escape(namen.get(i, i))}"{" hidden" if i in aus else ""}>{h}</{tag}>')
    return f'<div class="ub-liste {klasse}" data-liste="{liste}">{"".join(stuecke)}</div>'


def ub_erlaubt(liste):
    """Feste Teile der Liste + angemeldete (Module, bausteine/einhaengen.py)."""
    return tuple(dict.fromkeys(UB_LISTEN[liste] + uebersicht_ids(liste)))       # „klima“/„vpd“: Platz hier, Inhalt vom Modul sensoren


def ub_namen(liste):
    return {i: T(f"ub.{liste}.{i}") for i in ub_erlaubt(liste)}


def ub_speichern(roh):
    """Formularwert (JSON) prüfen und im Konto ablegen. Leer = Standard."""
    try:
        d = json.loads(roh) if roh else {}
    except ValueError:
        raise ValueError(T("ub.ungueltig"))
    if not isinstance(d, dict):
        raise ValueError(T("ub.ungueltig"))
    neu = {}
    for liste in UB_LISTEN:
        erlaubt = ub_erlaubt(liste)
        e = d.get(liste)
        if not isinstance(e, dict):
            continue
        reihe = [i for i in e.get("reihe", []) if isinstance(i, str) and i in erlaubt] if isinstance(e.get("reihe"), list) else []
        aus = [i for i in e.get("aus", []) if isinstance(i, str) and i in erlaubt and i not in UB_PFLICHT.get(liste, ())] \
            if isinstance(e.get("aus"), list) else []
        neu[liste] = {"reihe": list(dict.fromkeys(reihe)), "aus": sorted(set(aus))}
    ich = _konto.get()

    def setzen(k):
        if neu:
            k["uebersicht"] = neu
        else:
            k.pop("uebersicht", None)
    konto_aendern(ich["id"], setzen)


def ub_knopf():
    return (f'<button type="button" class="ub-knopf" {bei_ereignis("click", "ubStart")} title="{html.escape(T("ub.knopf_hilfe"))}">'
            f'✏️ {T("ub.knopf")}</button>')


def ub_js():
    """Bearbeiten-Modus: Ziehen (Maus) oder ↑/↓, Auge = ein/aus. Speichern schickt ein Formular an /konto/uebersicht
    (erst im Browser gebaut: nur_ansehen() entfernt POST-Formulare aus Wächter-Seiten, die Anordnung dürfen aber alle)."""
    t = {"hoch": T("ub.hoch"), "runter": T("ub.runter"), "zeigen": T("ub.zeigen"), "verbergen": T("ub.verbergen")}
    return f"""<div id="ub-leiste" hidden><b>✏️ {T("ub.leiste")}</b><span class="klein">{T("ub.leiste_hilfe")}</span>
<button type="button" {bei_ereignis("click", "ubSpeichern", False)}>💾 {T("knopf.speichern")}</button>
<button type="button" data-frage="{html.escape(T("ub.standard_frage"))}" {bei_ereignis("click", "ubSpeichern", True)}>↺ {T("ub.standard")}</button>
<button type="button" {bei_ereignis("click", "neuLaden")}>{T("ub.abbrechen")}</button></div>
{STIL}
.ub-knopf{{background:var(--feld);color:var(--text);border:1px solid var(--linie);font-size:13px;padding:5px 10px}}
.ub-liste.kacheln>.ub-teil>.kachel{{height:100%;box-sizing:border-box}}
body.ub-an .ub-teil{{position:relative;outline:2px dashed var(--akzent);outline-offset:3px;border-radius:12px;margin-bottom:12px;cursor:grab}}
body.ub-an .ub-teil[hidden]{{display:block}}
body.ub-an .ub-liste.kacheln>.ub-teil,body.ub-an .ub-liste.infos-liste>.ub-teil{{margin-bottom:0}}
body.ub-an span.ub-teil[hidden]{{display:inline-flex}}
body.ub-an .ub-aus{{opacity:.35}}body.ub-an .ub-teil.ub-zieht{{opacity:.6;outline-style:solid}}
body.ub-an .ub-teil a,body.ub-an .ub-teil button:not(.ub-w),body.ub-an .ub-teil input,body.ub-an .ub-teil form{{pointer-events:none}}
.ub-werkzeug{{position:absolute;top:-12px;right:6px;z-index:5;display:flex;gap:4px;align-items:center}}
.ub-werkzeug .ub-name{{background:var(--akzent);color:#fff;border-radius:8px;padding:2px 8px;font-size:12px;font-weight:600;white-space:nowrap}}
.ub-w{{padding:2px 8px;font-size:13px;line-height:1.3;background:var(--karte);color:var(--text);border:1px solid var(--akzent)}}
#ub-leiste{{position:fixed;left:50%;bottom:16px;transform:translateX(-50%);z-index:40;gap:10px;align-items:center;flex-wrap:wrap;
background:var(--karte);border:2px solid var(--akzent);border-radius:14px;padding:10px 14px;box-shadow:0 6px 24px var(--schatten);max-width:94vw}}
#ub-leiste[hidden]{{display:none}}#ub-leiste:not([hidden]){{display:flex}}
.ub-liste .ub-liste .ub-werkzeug{{right:auto;left:6px}}
body.ub-an .infos-liste{{gap:26px 14px;padding-top:16px}}body.ub-an .infos-liste .ub-name{{display:none}}
</style>
{SKRIPT}
var ubT={json.dumps(t, ensure_ascii=False)},ubZieh=null;
if(/[?&]anpassen=/.test(location.search))addEventListener("load",function(){{ubStart();
history.replaceState(null,"",location.pathname+location.search.replace(/[?&]anpassen=[^&]*/,"").replace(/^&/,"?")+location.hash)}});
function ubStart(){{if(document.body.classList.contains("ub-an"))return;document.body.classList.add("ub-an");
document.getElementById("ub-leiste").hidden=false;
document.querySelectorAll(".ub-teil").forEach(function(t){{var w=document.createElement("span");w.className="ub-werkzeug";
w.innerHTML='<span class="ub-name"></span><button type="button" class="ub-w" data-a="hoch" title="'+ubT.hoch+'">↑</button>'
+'<button type="button" class="ub-w" data-a="runter" title="'+ubT.runter+'">↓</button>'
+(t.dataset.ub=="kopf"?"":'<button type="button" class="ub-w" data-a="auge" title="'+ubT.verbergen+'">👁</button>');
w.querySelector(".ub-name").textContent=t.dataset.ubName;t.appendChild(w);t.draggable=true;
w.addEventListener("click",function(e){{var b=e.target.closest("button");if(!b)return;e.preventDefault();e.stopPropagation();
if(b.dataset.a=="hoch"&&t.previousElementSibling)t.parentNode.insertBefore(t,t.previousElementSibling);
if(b.dataset.a=="runter"&&t.nextElementSibling)t.parentNode.insertBefore(t.nextElementSibling,t);
if(b.dataset.a=="auge"){{t.classList.toggle("ub-aus");b.title=t.classList.contains("ub-aus")?ubT.zeigen:ubT.verbergen}}}});
t.addEventListener("dragstart",function(e){{e.stopPropagation();ubZieh=t;t.classList.add("ub-zieht");e.dataTransfer.effectAllowed="move";
try{{e.dataTransfer.setData("text/plain",t.dataset.ub)}}catch(x){{}}}});
t.addEventListener("dragend",function(){{t.classList.remove("ub-zieht");ubZieh=null}});
t.addEventListener("dragover",function(e){{if(!ubZieh||ubZieh===t||ubZieh.parentNode!==t.parentNode)return;e.preventDefault();e.stopPropagation();
var r=t.getBoundingClientRect(),quer=getComputedStyle(t.parentNode).display.indexOf("grid")>=0||getComputedStyle(t).display.indexOf("inline")>=0,
vor=quer?(e.clientX<r.left+r.width/2):(e.clientY<r.top+r.height/2);t.parentNode.insertBefore(ubZieh,vor?t:t.nextSibling)}})}});
document.querySelectorAll(".ub-teil[hidden]").forEach(function(t){{t.hidden=false}})}}
function ubSpeichern(standard){{var d={{}};if(!standard)document.querySelectorAll(".ub-liste").forEach(function(l){{
var e={{reihe:[],aus:[]}};l.querySelectorAll(":scope>.ub-teil").forEach(function(t){{e.reihe.push(t.dataset.ub);if(t.classList.contains("ub-aus"))e.aus.push(t.dataset.ub)}});
d[l.dataset.liste]=e}});var f=document.createElement("form");f.method="post";f.action="/konto/uebersicht";f.hidden=true;
[["anordnung",standard?"":JSON.stringify(d)],["weiter",location.pathname+location.search]].forEach(function(x){{
var i=document.createElement("input");i.type="hidden";i.name=x[0];i.value=x[1];f.appendChild(i)}});document.body.appendChild(f);f.submit()}}
aktion({{ubStart:function(){{ubStart()}},ubSpeichern:function(el,standard){{ubSpeichern(standard)}}}});
</script>"""
