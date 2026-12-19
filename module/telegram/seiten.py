# Kern-Modul „telegram“ von FloraSpec: Karten auf den Seiten Einstellungen und Konto, Formulare, Assistent.

def telegram_karte(meldung="", fehler=False):
    """Einstellungen: der Bot für Warnungen aufs Handy (gilt für alle Kameras). Wer was bekommt: Seite Konto."""
    tg = lade_telegram()
    e = html.escape
    bot = tg["bot_name"]
    bot_link = (f'<a href="https://t.me/{e(bot)}" target="_blank"><b>@{e(bot)}</b></a>' if bot
                else T("telegram.dein_bot"))
    if tg["token"]:
        verbunden = sum(1 for k in lade_konten() if konto_telegram(k)["chat"])
        stand = T("telegram.stand_bot", bot=bot_link, n=verbunden)
        if not tg["an"]:
            stand += " " + T("telegram.stand_aus")
    else:
        stand = T("telegram.stand_nichts")
    if meldung:
        farbe = "var(--gefahr)" if fehler else "var(--plus)"
        meldung = (f'<p style="border-left:4px solid {farbe};padding:6px 10px;background:var(--bg)">'
                   f'<b>{e(meldung)}</b></p>')
    platzhalter = T("telegram.token_gespeichert") if tg["token"] else T("telegram.token_bsp")
    return f"""<div class="karte" id="telegram"><h3 style="margin-top:0">{T("telegram.titel")}{hilfe_knopf("telegram")}</h3>
{meldung}<p>{stand}</p>
<p class="klein">{T("telegram.erklaerung")}</p>
<ol class="klein">{T("telegram.schritte")}</ol>
<form method="post" action="/telegram#telegram">
<label>{T("telegram.token")}</label><input type="password" name="token" autocomplete="off" placeholder="{e(platzhalter)}">
<label><input type="checkbox" name="an" {"checked" if tg["an"] or not tg["token"] else ""}> {T("telegram.an")}</label>
<p style="display:flex;gap:8px;flex-wrap:wrap"><button name="aktion" value="speichern">{T("knopf.speichern")}</button>
<button name="aktion" value="test">{T("telegram.test")}</button></p></form>
<p><a href="/konto#konten"><button type="button">👥 {T("telegram.zu_konten")}</button></a></p>
<p class="klein">{T("telegram.geheim")}</p></div>"""


def telegram_formular(form):
    """POST /telegram: Bot speichern oder Testnachricht an den eigenen Chat. Prüft den Token bei Telegram
    (Bot-Name). Gibt die Meldung zurück, Fehler → ValueError."""
    wert = lambda k: form.get(k, [""])[0].strip()
    tg = lade_telegram()
    neuer_token = wert("token")
    if neuer_token:
        if not TELEGRAM_TOKEN_MUSTER.match(neuer_token):
            raise ValueError(T("telegram.fehler_token_form"))
        if neuer_token != tg["token"]:
            tg.update(token=neuer_token, bot_name="")
    if not tg["token"]:
        raise ValueError(T("telegram.fehler_kein_token"))
    tg["an"] = "an" in form
    if not tg["bot_name"]:
        ich = telegram_api(tg["token"], "getMe", {})
        tg["bot_name"] = ich.get("username", "")
    with config_sperre:
        roh = lade_gesamt()
        alt = roh.get("telegram") if isinstance(roh.get("telegram"), dict) else {}
        roh["telegram"] = dict(alt, **tg)
        speichere_gesamt(roh)
    bot = f"@{tg['bot_name']}"
    if wert("aktion") != "test":
        melde(f"Telegram: Bot gespeichert ({bot})" + ("" if tg["an"] else " – Versand ausgeschaltet"))
        return T("telegram.ok_gespeichert_bot", bot=bot) + ("" if tg["an"] else " " + T("telegram.ok_aus"))
    ich = konto_telegram(_konto.get() or {})
    if not ich["chat"]:
        raise ValueError(T("telegram.fehler_nicht_verbunden", bot=bot))
    cfg = lade_config()
    letzte = next((m for m in reversed(lese_messungen()) if m.get("datei")), None)
    foto = P().fotos / letzte["datei"] if letzte else None
    telegram_senden(tg, ich["chat"], nachricht_html(cfg["name"], T("telegram.test_titel"), T("telegram.test_text"),
                                                  nachsehen=False), foto)
    melde("Telegram: Testnachricht verschickt")
    return T("telegram.ok_test", chat=ich["chat_name"] or ich["chat"])


def telegram_link_html(t, bot):
    """Der offene Verbinden-Link eines Kontos – zum Antippen auf dem Handy oder zum Weiterschicken."""
    if not (t["link"] and t["link_bis"] > time.time() and bot):
        return ""
    url = html.escape(telegram_link_url(bot, t["link"]))
    bis = datetime.fromtimestamp(t["link_bis"]).strftime("%d.%m. %H:%M")
    return (f'<div style="border:2px solid var(--plus);border-radius:10px;padding:10px 14px;margin:8px 0;background:var(--bg)">'
            f'<p style="margin:0 0 6px"><a href="{url}" target="_blank" rel="noopener"><button type="button">📱 {T("telegram.link_oeffnen")}</button></a></p>'
            f'<p style="margin:0;font-family:ui-monospace,monospace;font-size:13px;overflow-wrap:anywhere;user-select:all">{url}</p>'
            f'<p class="klein" style="margin:6px 0 0">{T("telegram.link_hinweis", bis=bis)}</p></div>')


def telegram_eigen_karte(meldung="", fehler=False):
    """Seite Konto: das eigene Telegram verbinden oder trennen; anzeigen, welche Nachrichten man bekommt."""
    e = html.escape
    k = _konto.get() or {}
    k = next((x for x in lade_konten() if x["id"] == k.get("id")), k)
    t = konto_telegram(k)
    tg = lade_telegram()
    if meldung:
        farbe = "var(--gefahr)" if fehler else "var(--plus)"
        meldung = f'<p style="border-left:4px solid {farbe};padding:6px 10px;background:var(--bg)"><b>{e(meldung)}</b></p>'
    kopf = f'<div class="karte" id="telegram"><h3 style="margin-top:0">📱 {T("telegram.konto_titel")}{hilfe_knopf("telegram")}</h3>{meldung}'
    return telegram_eigen_teil(k, t, tg, kopf).removesuffix("</div>") + ntfy_teil(k) + "</div>"


def ntfy_teil(k):
    """Seite Konto: ntfy ein-/ausschalten (Standard aus)."""
    e = html.escape
    url = konto_ntfy(k)
    stand = T("ntfy.an", url=e(url)) if url else T("ntfy.aus")
    aus = (f'<button name="ntfy" value="" class="zweit" formnovalidate>{T("ntfy.ausschalten")}</button>' if url else "")
    return (f'<details style="margin-top:14px"{" open" if url else ""}><summary><b>🔔 {T("ntfy.titel")}</b> · '
            f'<span class="klein">{stand}</span></summary><p class="klein">{T("ntfy.text")}</p>'
            f'<form method="post" action="/konto/ntfy#telegram" style="display:flex;gap:8px;flex-wrap:wrap;margin:0">'
            f'<input name="ntfy" type="url" value="{e(url)}" placeholder="https://ntfy.sh/…" autocomplete="off" '
            f'style="flex:1;min-width:14em" required pattern="https://.+"><button>{T("ntfy.speichern")}</button>{aus}</form>'
            f'</details>')


def telegram_eigen_teil(k, t, tg, kopf):
    e = html.escape
    if not tg["token"] or not tg["bot_name"]:
        return kopf + f'<p>{T("telegram.konto_kein_bot")}</p></div>'
    was = f'<p class="klein">{T("telegram.du_bekommst", was=e(nachrichten_text(t)))}'
    was += (" " + T("telegram.aendern_admin") if ist_chef() or darf("konten") else " " + T("telegram.aendern_waechter")) + "</p>"
    if not tg["an"]:
        was += f'<p class="klein minus">{T("telegram.versand_aus")}</p>'
    if t["chat"]:
        return kopf + f"""<p>✅ {T("telegram.verbunden_mit", chat=e(t["chat_name"] or t["chat"]), bot=e("@" + tg["bot_name"]))}</p>{was}
<form method="post" action="/konto/telegram/trennen#telegram" style="margin:0"
 data-frage="{e(T("telegram.trennen_frage"))}"><button class="gefahr">{T("telegram.trennen")}</button></form></div>"""
    link = telegram_link_html(t, tg["bot_name"])
    if link:
        knoepfe = (f'<form method="post" action="/konto/telegram/pruefen#telegram" style="margin:0;display:inline">'
                   f'<button>🔄 {T("telegram.pruefen")}</button></form> '
                   f'<form method="post" action="/konto/telegram/link#telegram" style="margin:0;display:inline">'
                   f'<button type="submit" class="tb-knopf">{T("telegram.link_neu")}</button></form>')
        return kopf + f'<p>{T("telegram.verbinden_schritte")}</p>{link}<p>{knoepfe}</p>{was}</div>'
    return kopf + (f'<p>{T("telegram.nicht_verbunden")}</p><form method="post" action="/konto/telegram/link#telegram">'
                   f'<button>📱 {T("telegram.verbinden")}</button></form>{was}</div>')


def telegram_konto_html(k, bot):
    """Kontenverwaltung (Admins): je Konto Telegram-Status, Link und welche Nachrichten von welchen Kameras."""
    e = html.escape
    t = konto_telegram(k)
    kid = e(k["id"])
    gruppen = ""
    for g, arten in NACHRICHTEN.items():
        alle = all(a in t["arten"] for a in arten)
        einzeln = "".join(f'<label style="margin:2px 0 2px 22px"><input type="checkbox" name="art" value="{a}" data-g="{g}"'
                          f'{" checked" if a in t["arten"] else ""} {bei_ereignis("change", "tgGruppe", g)}> {T(f"nachricht.{a}")}</label>'
                          for a in arten)
        gruppen += (f'<label><input type="checkbox" data-gruppe="{g}"{" checked" if alle else ""} '
                    f'{bei_ereignis("change", "tgAlle")}> <b>{T(f"nachricht.gruppe.{g}")}</b></label>'
                    f'<details style="margin:0 0 6px 22px"><summary class="klein" style="cursor:pointer">{T("telegram.einzeln")}</summary>{einzeln}</details>')
    kams = "".join(f'<label style="display:inline;margin-right:14px"><input type="checkbox" name="kamera" value="{e(kam.id)}"'
                   f'{" checked" if t["kameras"] is None or kam.id in t["kameras"] else ""}> {e(kamera_name(kam))}</label>'
                   for kam in KAMERAS.values())
    if t["chat"]:
        status = f'✅ {T("telegram.verbunden_kurz", chat=e(t["chat_name"] or t["chat"]))}'
    elif t["link"] and t["link_bis"] > time.time():
        status = f'⏳ {T("telegram.link_offen")}'
    else:
        status = f'– {T("telegram.nicht_verbunden_kurz")}'
    link = telegram_link_html(t, bot) if not t["chat"] else ""
    knopf_link = ("" if t["chat"] or not bot else
                  f'<button name="aktion" value="link" formnovalidate>📱 {T("telegram.link_erzeugen")}</button>')
    knopf_trennen = ("" if not t["chat"] else
                     f'<button name="aktion" value="trennen" class="gefahr" formnovalidate '
                     f'data-frage="{e(T("telegram.trennen_frage_admin"))}">{T("telegram.trennen")}</button>')
    return (f'<details><summary style="cursor:pointer">📱 {status}</summary>'
            f'<form method="post" action="/konto/telegram/einstellen#konten" style="text-align:left">'
            f'<input type="hidden" name="id" value="{kid}">{link}'
            f'<p class="klein" style="margin:6px 0">{T("telegram.welche")}</p>{gruppen}'
            f'<p class="klein" style="margin:6px 0 2px">{T("telegram.welche_kameras")}</p><div>{kams}</div>'
            f'<p style="display:flex;gap:6px;flex-wrap:wrap"><button name="aktion" value="speichern">{T("knopf.speichern")}</button>'
            f'{knopf_link}{knopf_trennen}</p></form></details>')


TELEGRAM_JS = (SKRIPT + "function tgAlle(c){c.form.querySelectorAll('[data-g='+c.dataset.gruppe+']').forEach("
               "function(x){x.checked=c.checked})}function tgGruppe(f,g){var l=f.querySelectorAll('[data-g='+g+']'),"
               "a=true;l.forEach(function(x){if(!x.checked)a=false});f.querySelector('[data-gruppe='+g+']').checked=a}aktion({tgAlle:tgAlle,tgGruppe:function(el,g){tgGruppe(el.form,g)}})</script>")


def _tg_fehler(text):
    return seite_konto(meldungen={"telegram": (text, True)})


def _tg_ok(text):
    return seite_konto(meldungen={"telegram": (text, False)})


def telegram_post_eigen(a):
    """POST /konto/telegram/link|pruefen|trennen – das eigene Telegram (alle Konten)."""
    ich, aktion = _konto.get(), a.pfad.rsplit("/", 1)[1]
    try:
        if aktion == "link":
            if not lade_telegram()["bot_name"]:
                raise ValueError(T("telegram.konto_kein_bot"))
            telegram_link_neu(ich["id"])
            return _tg_ok(T("telegram.link_erzeugt"))
        if aktion == "pruefen":
            telegram_abholen()
            # nach dem Stand fragen, nicht nach der Rückgabe: der Hintergrund-Thread kann schneller gewesen sein
            jetzt = next((x for x in lade_konten() if x["id"] == ich["id"]), ich)
            return _tg_ok(T("telegram.jetzt_verbunden")) if konto_telegram(jetzt)["chat"] else _tg_fehler(T("telegram.noch_nicht"))
        konto_nachrichten_aendern(ich["id"], chat=None, chat_name=None)
        melde(f"Telegram von Konto {ich['id']} getrennt")
        return _tg_ok(T("telegram.getrennt"))
    except ValueError as e:
        return _tg_fehler(str(e))


def telegram_post_konto(a):
    """POST /konto/telegram/einstellen: Link/Trennen/Nachrichten-Auswahl eines anderen Kontos (Chef, Recht „konten“)."""
    ich = _konto.get()
    k = next((x for x in lade_konten() if x["id"] == a.wert("id")), None)
    if not k or not (ist_chef() or (darf("konten") and not ist_chef(k) and rolle_erreichbar(k.get("rolle")))):
        return a.handler.senden(T("http.keine_rechte"), "text/plain; charset=utf-8", 403)
    if a.wert("aktion") == "link":
        if not lade_telegram()["bot_name"]:
            return seite_konto(konten=(T("telegram.konto_kein_bot"), True))
        telegram_link_neu(k["id"])
        melde(f"Telegram-Verbinden-Link für Konto {k['id']} erzeugt ({TELEGRAM_LINK_TAGE} Tage gültig)")
        return seite_konto(konten=(T("telegram.link_erzeugt_fuer", name=konto_name(k)), False))
    if a.wert("aktion") == "trennen":
        konto_nachrichten_aendern(k["id"], chat=None, chat_name=None)
        melde(f"Telegram von Konto {k['id']} getrennt (durch Konto {ich['id']})")
        return seite_konto(konten=(T("telegram.getrennt_fuer", name=konto_name(k)), False))
    arten = [x for x in ALLE_NACHRICHTEN if x in a.formular_alle.get("art", [])]
    kameras = [i for i in KAMERAS if i in a.formular_alle.get("kamera", [])]
    alle = len(kameras) == len(KAMERAS)
    konto_nachrichten_aendern(k["id"], arten=arten, arten_stand=NACHRICHTEN_STAND, kameras=None if alle else kameras)
    melde(f"Telegram-Nachrichten für Konto {k['id']} geändert ({len(arten)} Arten, "
          f"{'alle Kameras' if alle else f'{len(kameras)} Kamera(s)'})")
    return seite_konto(konten=(T("telegram.gespeichert_fuer", name=konto_name(k)), False))


def ntfy_post(a):
    ich, url = _konto.get(), a.wert("ntfy")
    try:
        ntfy_setzen(ich["id"], url)
    except ValueError as e:
        return _tg_fehler(str(e))
    melde(f"Konto {ich['id']}: ntfy {'an' if url else 'aus'}")
    if url:
        ntfy_testen(ich["id"], url)
    return _tg_ok(T("ntfy.gespeichert" if url else "ntfy.aus_gespeichert"))


def telegram_post(a):
    """POST /telegram (auch /k/<id>/telegram): Bot speichern oder testen."""
    try:
        antwort = (telegram_formular(a.formular_alle), False)
    except ValueError as e:
        antwort = (str(e), True)
    _aktuell.set(None)
    return seite_system(meldungen={"telegram": antwort})


def telegram_spalte_html(k=None):
    """Kontenverwaltung: Spalte „Telegram“ – ohne Konto die Überschrift."""
    if k is None:
        return T("telegram.spalte")
    tg = lade_telegram()
    return telegram_konto_html(k, tg["bot_name"]) if tg["token"] and tg["bot_name"] else "–"


def telegram_konten_hinweis():
    tg = lade_telegram()
    return ("" if tg["token"] and tg["bot_name"] else f'<p class="klein">{T("telegram.spalte_kein_bot")}</p>') + TELEGRAM_JS


def kalender_tg_hinweis(ort, k):
    """Hinweise im Kalender: "seite" = eigenes Telegram noch nicht verbunden, "formular" = wer wird benachrichtigt."""
    if ort == "formular":
        tg = lade_telegram()
        return f'<p class="klein">{T("kal.tg_hinweis") if tg["an"] and tg["token"] else T("kal.tg_aus")}</p>'
    if konto_telegram(k)["chat"]:
        return ""
    return f'<p class="klein">💡 {T("kal.tg_verbinden")} <a href="/konto#telegram">{T("kal.tg_verbinden_link")}</a></p>'


# ------------------------------------------------------------------ Assistent der einfachen Ansicht (Frage 4: Warnungen)
def ew_wege(wert):
    """Wahlmöglichkeiten „Wohin sollen Warnungen gehen?“ → (Liste von (id, Text, gesperrt, gewählt?), Zusatz-HTML)."""
    ich = _konto.get() or {}
    verbunden = bool(konto_telegram(ich)["chat"]) if ich else False
    alt = konto_ntfy(ich) if ich else ""
    tg = lade_telegram()
    da = bool(tg["an"] and tg["token"])
    wege = [("telegram", T("ew.telegram_verbunden") if verbunden else T("ew.warnung_telegram_text") if da else T("ew.telegram_fehlt"),
             not da, verbunden and not alt),
            ("ntfy", T("ew.warnung_ntfy_text"), False, bool(alt))]
    feld = (f'<div class="ew-ntfy"><label>{T("ew.ntfy_adresse")}</label><input name="ntfy" type="url" '
            f'value="{html.escape(wert("ntfy", alt))}" placeholder="https://ntfy.sh/…" autocomplete="off">'
            f'<div class="klein">{T("ew.ntfy_hilfe")}</div></div>')
    return wege, feld


def ew_weg_pruefen(weg, wert):
    if weg == "ntfy" and not NTFY_MUSTER.fullmatch(wert("ntfy")):
        return T("ew.fehler_ntfy")
    return ""


def ew_weg_setzen(weg, wert):
    """Nach dem Assistenten → Adresse, auf der es weitergeht (oder "")."""
    ich = _konto.get()
    if weg == "ntfy":
        ntfy_setzen(ich["id"], wert("ntfy"))
    elif weg == "telegram" and not konto_telegram(ich)["chat"]:
        telegram_link_neu(ich["id"])
        return "/konto#telegram"
    return ""


for _aktion in ("link", "pruefen", "trennen"):
    route("POST", f"/konto/telegram/{_aktion}", telegram_post_eigen, ALLE)
route("POST", "/konto/telegram/einstellen", telegram_post_konto, ALLE)         # prüft selbst genauer (Chef oder „konten“)
route("POST", "/konto/ntfy", ntfy_post, ALLE)
for _ebene in ("global", "kamera"):
    route("POST", "/telegram", telegram_post, "system", ebene=_ebene)
einst_thema_anmelden(("warnungen", "zugang"), "telegram", "📨", lambda: telegram_karte(*einst_meldung("telegram")), "system",
                     nach=("warnungen", "netz"))
menue_anmelden("konto", lambda m: _a("/konto#telegram", "📨 " + T("nav.mein_telegram")), 150)
haken_anmelden("konto_karten", lambda: telegram_eigen_karte(*einst_meldung("telegram")))
haken_anmelden("konten_spalte", telegram_spalte_html)
haken_anmelden("konten_hinweis", telegram_konten_hinweis)
haken_anmelden("kalender_hinweis", kalender_tg_hinweis)
haken_anmelden("ew_wege", ew_wege)
haken_anmelden("ew_pruefen", ew_weg_pruefen)
haken_anmelden("ew_setzen", ew_weg_setzen)
HILFE_THEMEN.append("telegram")
sprachschluessel_anmelden(lambda: {"kal.tg_abgelehnt", "kal.tg_ausgetragen", "ew.warnung_telegram", "ew.warnung_ntfy"})
