# Baustein von FloraSpec: Suche (Strg+K) und Teil-Nachladen.
# Kein eigenständiges Modul: floraspec.py lädt alle Bausteine der Reihe nach in einen gemeinsamen
# Namensraum (wie früher die eine große Datei). Reihenfolge und Übersicht: bausteine/README.md

class _FelderFinden(html.parser.HTMLParser):
    """Liest aus einer fertigen Seite alle Eingabefelder mit ihrer Beschriftung, dazu die Überschriften – je Thema
    (data-bereich). So landet jede neue Einstellung von selbst in der Suche, ohne Liste, die man pflegen muss."""
    LEER = {"input", "br", "img", "hr", "meta", "link", "source"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.stapel = []            # (tag, Thema, id)
        self.text = None            # Text der gerade offenen Beschriftung/Überschrift
        self.label_feld = None      # Feld innerhalb der offenen <label>
        self.letzte = ""            # Beschriftung vor dem nächsten Feld (<label>Titel</label><input …>)
        self.treffer = []           # ((Thema, Karten-id), Titel, Feldname oder "")

    def thema(self):
        """(Thema, id der nächsten umgebenden Karte mit id)"""
        return (next((t for _, t, _ in reversed(self.stapel) if t), ""),
                next((i for _, _, i in reversed(self.stapel) if i), ""))

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag not in self.LEER:
            self.stapel.append((tag, a.get("data-bereich") or "", a.get("id") or ""))
        if tag in ("label", "h3", "legend", "summary"):
            self.text, self.label_feld = [], None
        elif tag in ("input", "select", "textarea") and a.get("name") and a.get("type") not in ("hidden", "submit", "button", "file"):
            if self.text is not None and self.stapel and any(t == "label" for t, _, _ in self.stapel):
                self.label_feld = a["name"]
            elif self.letzte:
                self.treffer.append((self.thema(), self.letzte, a["name"]))
                self.letzte = ""

    def handle_endtag(self, tag):
        if tag in ("label", "h3", "legend", "summary") and self.text is not None:
            titel = re.sub(r"\s+", " ", "".join(self.text)).strip(" ?:")
            self.text = None
            if titel and tag == "label":
                if self.label_feld:
                    self.treffer.append((self.thema(), titel, self.label_feld))
                else:
                    self.letzte = titel
            elif titel:
                self.treffer.append((self.thema(), titel, ""))
        if tag not in self.LEER:
            while self.stapel:
                if self.stapel.pop()[0] == tag:
                    break

    def handle_data(self, data):
        if self.text is not None:
            self.text.append(data)


def felder_finden(seite_html):
    p = _FelderFinden()
    p.feed(seite_html.split("<main>", 1)[-1].split("</main>", 1)[0])
    return p.treffer


def suchindex():
    """Alles, was die Suche findet: Seiten, Einstellungen (jedes Feld), Kameras, Pflanzen, Grows, Tagebuch, Hilfe, FAQ.
    Je Eintrag: g = Gruppe, t = Titel, u = Adresse, s = wo (Unterzeile), w = weitere Suchwörter.
    Einfache Ansicht: dazu alles, was es nur in der erweiterten gibt, mit x = 1 – ein Klick fragt „umschalten?“."""
    liste = _suchindex_bauen()
    if ansicht_einfach() and not ist_gast():
        token = _ansicht_zwang.set("erweitert")
        try:
            voll = _suchindex_bauen()
        finally:
            _ansicht_zwang.reset(token)
        da = {(x["t"], x["u"]) for x in liste}
        gruppe = T("ansicht.suche_gruppe")
        liste += [dict(x, g=gruppe, x=1) for x in voll if (x["t"], x["u"]) not in da]
    return liste


def _suchindex_bauen():
    einst, kameras_recht = darf("einstellungen"), darf("kameras")
    liste, gesehen = [], set()

    def neu(gruppe, titel, url, wo="", worte=""):
        titel = re.sub(r"<[^>]+>", "", str(titel)).strip()
        if titel and (titel, url) not in gesehen:
            gesehen.add((titel, url))
            liste.append({"g": gruppe, "t": titel, "u": url, "s": wo, "w": re.sub(r"<[^>]+>", " ", str(worte))[:300]})

    def themen_eintraege(seite_html, basis, wo, themen):
        """Erst die Themen (Sprungmarken), dann jedes Feld und jede Überschrift der Seite. Gibt es einen Feldnamen
        mehrmals (z. B. je Kamera), springt der Treffer zur Karte bzw. zum Thema statt zu irgendeinem gleichnamigen Feld."""
        for th, sym in themen:
            if f'data-bereich="{th}"' in seite_html:
                neu(T("suche.g_einstellungen"), f"{sym} {T('kachel.' + th)}", f"{basis}#{th}", wo, T("kachel." + th + "_text"))
        treffer = felder_finden(seite_html)
        anzahl = {}
        for _, _, feld in treffer:
            anzahl[feld] = anzahl.get(feld, 0) + 1
        kamera_von = {f"warn-{k.id}": k for k in KAMERAS.values()}
        for (thema_name, karte), titel, feld in treffer:
            bereich = T("kachel." + thema_name) if thema_name in KACHEL_IDS or einst_zusatz_recht(thema_name) is not None else ""
            unter = [wo, bereich]
            if karte in kamera_von:                 # Warnungen einer bestimmten Kamera
                unter.append(kamera_name(kamera_von[karte]))
                ziel = feld if feld and anzahl[feld] == 1 else karte
            else:
                ziel = feld if feld and anzahl[feld] == 1 else (karte or thema_name)
            url = f"{basis}#{ziel}"
            if not feld and any(x["u"] == url for x in liste):
                continue                            # Überschrift eines Themas, das schon als Sprungmarke drin ist
            neu(T("suche.g_einstellungen"), titel, url, " › ".join(x for x in unter if x))

    alt = _aktuell.get()
    try:
        for k in KAMERAS.values():
            _aktuell.set(k)
            c = lade_config()
            name = c["name"]
            frei = c.get("modus") == "frei"
            neu(T("suche.g_kameras"), f'{"🪰" if tracker_an(c) else "📹" if frei else "📷"} {name}', k.basis + "/", c["kamera_url"] if kameras_recht else "",
                " ".join(p["name"] for p in c["pflanzen"]))
            seiten = [("nav.uebersicht", "/")]
            if not frei:
                seiten += ([("nav.tagebuch", "/tagebuch")] + ([("nav.klima", "/klima")] if modul_an("sensoren") else [])
                           + [("nav.grows", "/grows")])
            seiten += [("nav.profile", "/profile")]
            if einst:
                seiten += ([("nav.livebild", "/schaerfe")] if modul_an("kamera") else []) + ([("te.titel", "/tracker_einrichten")] if modul_an("tracker") else [])
            for schluessel, pfad in seiten:
                if seite_sichtbar(pfad):
                    neu(T("suche.g_seiten"), T(schluessel), k.basis + pfad, name)
            if not frei:
                for i, pf in enumerate(c["pflanzen"], 1):
                    neu(T("suche.g_pflanzen"), f'🌱 {pf["name"]}', k.basis + "/", f'{name} · {sorte_text(pf)}',
                        " ".join(str(pf.get(x, "")) for x in ("art", "sorte")))
                if c.get("grow_name"):
                    neu(T("suche.g_grows"), f'📦 {c["grow_name"]}', k.basis + "/", f'{name} · {T("grows.laeuft")}')
                for g in fruehere_grows():
                    neu(T("suche.g_grows"), f'📦 {g["name"]}', k.basis + "/grows", name)
                for e in lade_tagebuch():
                    text = e.get("text", "")
                    if text:
                        neu(T("suche.g_tagebuch"), f'📓 {text[:70]}{"…" if len(text) > 70 else ""}',
                            f'{k.basis}/tagebuch#e-{e["id"]}', f'{name} · {str(e.get("zeit", ""))[:10]}', text)
            if einst:
                themen_eintraege(seite_einstellungen(), k.basis + "/einstellungen", f"⚙ {name}", einst_themen("k"))
        if darf_pfad("GET", "/system") and KAMERAS:
            _aktuell.set(None)
            themen_eintraege(seite_system(), "/system", "⚙ " + T("einst.titel"), einst_themen("s"))
        for schluessel, pfad in (("nav.update", "/update"), ("nav.protokoll", "/aenderungen"), ("nav.neue_kamera", neue_kamera_ziel()), ("nav.geraete", "/geraete")):
            if darf_pfad("GET", pfad) and seite_sichtbar(pfad):
                neu(T("suche.g_seiten"), T(schluessel), pfad)
    finally:
        _aktuell.set(alt)
    neu(T("suche.g_seiten"), T("nav.alle"), "/")
    neu(T("suche.g_seiten"), T("nav.konto"), "/konto")
    neu(T("suche.g_seiten"), "⛺ " + T("ws.titel"), "/workspaces")
    for w in lade_workspaces():
        neu(T("suche.g_seiten"), f'{workspace_symbol(w)} {w["name"]}', f'/w/{w["id"]}/', T("ws.titel"),
            " ".join(str(p.get("name", "")) for p in w.get("pflanzen") or []))
    for k in FAQ_THEMEN:
        neu(T("suche.g_hilfe"), "❓ " + T(f"faq.{k}.frage"), f"/faq#{k}", T("nav.faq"), T(f"faq.{k}.antwort"))
    for k, frage, antwort in modul_faq_liste():          # FAQ der laufenden Module
        neu(T("suche.g_hilfe"), "❓ " + frage, f"/faq#{k}", T("nav.faq"), antwort)
    for k, titel, text in modul_anleitungen_liste():
        neu(T("suche.g_hilfe"), "📘 " + titel, f"/anleitungen#{k}", T("nav.anleitungen"), text)
    for href, text in modul_menue_eintraege():
        neu(T("suche.g_seiten"), html.unescape(text), href)
    for k in HILFE_THEMEN:
        neu(T("suche.g_hilfe"), "📖 " + T(f"hilfe.{k}.titel"), f"#hilfe:{k}", T("nav.hilfe"), T(f"hilfe.{k}.text"))
    return liste


SUCHE_JS = SKRIPT + """(function(){
var feld=document.getElementById("suche"),box=document.getElementById("suche-liste");if(!feld)return;
if(matchMedia("(pointer:coarse)").matches)feld.placeholder=feld.placeholder.replace(/\\s*\\([^)]*\\)\\s*$/,"");
var hier=(location.pathname.match(/^\\/k\\/[^\\/]+/)||[""])[0],index=null,laden=null,auswahl=0,treffer=[],T=""" + "__SUCHE_TEXTE__" + """;
function norm(s){return (s||"").toLowerCase().normalize("NFD").replace(/[\\u0300-\\u036f]/g,"").replace(/ß/g,"ss")}
function holen(){if(!laden)laden=fetch("/suche.json").then(function(r){return r.json()}).then(function(d){
  index=d.map(function(x){x.nt=norm(x.t);x.na=norm(x.s+" "+x.g+" "+x.w);return x});suchen()});return laden}
function wert(x,woerter){var p=0;for(var i=0;i<woerter.length;i++){var w=woerter[i],j=x.nt.indexOf(w);
  if(j===0)p+=10;else if(j>0)p+=(x.nt.charAt(j-1)===" "?7:5);else if(x.na.indexOf(w)>=0)p+=1;else return 0}
  return p+(x.g===T.g_einstellungen?0.5:0)+(hier&&x.u.indexOf(hier+"/")===0?0.3:0)}
function suchen(){var q=norm(feld.value).trim();if(!q){box.hidden=true;return}
  if(!index){box.replaceChildren(neu("div","leer",T.laedt));box.hidden=false;holen();return}
  var woerter=q.split(/\\s+/);treffer=index.map(function(x){return [wert(x,woerter),x]}).filter(function(a){return a[0]>0})
    .sort(function(a,b){return b[0]-a[0]}).slice(0,40).map(function(a){return a[1]});
  auswahl=0;zeichnen()}
function neu(tag,klasse,text){var e=document.createElement(tag);if(klasse)e.className=klasse;if(text)e.textContent=text;return e}
function zeichnen(){box.replaceChildren();box.hidden=false;
  if(!treffer.length){box.append(neu("div","leer",T.nichts));return}
  var gruppen=[],nach={};treffer.forEach(function(x){if(!nach[x.g]){nach[x.g]=[];gruppen.push(x.g)}nach[x.g].push(x)});
  var reihe=[];gruppen.forEach(function(g){box.append(neu("div","gruppe",g));nach[g].forEach(function(x){
    var a=neu("a",reihe.length===auswahl?"an":"",x.t);a.setAttribute("href",x.u);a.dataset.n=reihe.length;
    if(x.s)a.append(neu("small","",x.s));if(x.x)a.append(neu("small","erweitert",T.versteckt));box.append(a);reihe.push(x)})});
  treffer=reihe}
function oeffnen(x){box.hidden=true;feld.blur();
  if(x.x){if(!confirm(T.frage))return;var f=document.createElement("form");f.method="post";f.action="/konto/ansicht";
    [["ansicht","erweitert"],["weiter",x.u.indexOf("#hilfe:")===0?location.pathname:x.u]].forEach(function(p){
      var i=document.createElement("input");i.type="hidden";i.name=p[0];i.value=p[1];f.append(i)});
    document.body.append(f);f.submit();return}
  if(x.u.indexOf("#hilfe:")===0){hilfe(x.u.slice(7));return}
  var u=new URL(x.u,location.href);
  if(u.pathname===location.pathname&&u.hash){if(location.hash===u.hash)location.hash="";location.hash=u.hash}else location.href=x.u}
feld.addEventListener("focus",function(){holen();if(feld.value)suchen()});
feld.addEventListener("input",suchen);
feld.addEventListener("keydown",function(ev){
  if(ev.key==="ArrowDown"||ev.key==="ArrowUp"){ev.preventDefault();if(!treffer.length)return;
    auswahl=(auswahl+(ev.key==="ArrowDown"?1:-1)+treffer.length)%treffer.length;zeichnen();
    var a=box.querySelector("a.an");if(a)a.scrollIntoView({block:"nearest"})}
  else if(ev.key==="Enter"){ev.preventDefault();if(treffer[auswahl])oeffnen(treffer[auswahl])}
  else if(ev.key==="Escape"){feld.value="";box.hidden=true;feld.blur()}});
box.addEventListener("mousedown",function(ev){var a=ev.target.closest("a[data-n]");if(a){ev.preventDefault();oeffnen(treffer[+a.dataset.n])}});
feld.addEventListener("blur",function(){setTimeout(function(){box.hidden=true},150)});
document.addEventListener("keydown",function(ev){var t=ev.target.tagName;
  if(((ev.ctrlKey||ev.metaKey)&&ev.key.toLowerCase()==="k")||(ev.key==="/"&&!/INPUT|TEXTAREA|SELECT/.test(t)&&!ev.target.isContentEditable)){
    ev.preventDefault();feld.focus();feld.select()}});
})()</script>"""


def suche_js():
    texte = {"laedt": T("suche.laedt"), "nichts": T("suche.nichts"), "g_einstellungen": T("suche.g_einstellungen"),
             "versteckt": T("ansicht.versteckt"), "frage": T("ansicht.suche_frage")}
    return SUCHE_JS.replace("__SUCHE_TEXTE__", json.dumps(texte, ensure_ascii=False).replace("</", "<\\/"))


# Fortschritt (Einbinden per USB, Kamera-Firmware …) ohne die ganze Seite neu zu laden: FloraSpec fragt die Seite im
# Hintergrund ab und tauscht nur den Kasten mit dieser id aus. Solange er data-laeuft="1" hat, geht es weiter.
TEIL_JS = SKRIPT + """function floraspecTeil(id,url,ms){setTimeout(function(){fetch(url,{cache:"no-store",credentials:"same-origin"})
.then(function(r){if(!r.ok)throw r.status;return r.text()}).then(function(t){var alt=document.getElementById(id);if(!alt)return;
var neu=new DOMParser().parseFromString(t,"text/html").getElementById(id);if(!neu)return;alt.replaceWith(neu);
if(neu.dataset.laeuft==="1")floraspecTeil(id,url,ms)}).catch(function(){floraspecTeil(id,url,Math.min(ms*2,15000))})},ms)}
aktion({teilHolen:function(el,id,url){floraspecTeil(id,url,0)}})</script>"""


def teil_nachladen(element_id, url, ms):
    return f'{SKRIPT}floraspecTeil({json.dumps(element_id)},{json.dumps(url)},{int(ms)})</script>'


# Adressen (bausteine/einhaengen.py)
route("GET", "/suche.json", lambda a: suchindex(), ALLE)
