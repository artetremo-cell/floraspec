# Baustein von FloraSpec: Telegram: Bot, Verbinden-Links, Versand, Karten auf Einstellungen/Konto.
# Kein eigenständiges Modul: floraspec.py lädt alle Bausteine der Reihe nach in einen gemeinsamen
# Namensraum (wie früher die eine große Datei). Reihenfolge und Übersicht: bausteine/README.md

# FloraSpec schickt nur Nachrichten an Telegram (ausgehend, HTTPS). Von außen ist nichts erreichbar,
# es muss kein Port geöffnet werden. Token und Chat-ID stehen in config.json (nicht im Repository).
TELEGRAM_API = os.environ.get("FLORASPEC_TELEGRAM_API") or "https://api.telegram.org/bot{token}/{methode}"   # anders nur im Test
TELEGRAM_TOKEN_MUSTER = re.compile(r"^\d{5,}:[A-Za-z0-9_-]{30,}$")


# Wer welche Nachrichten bekommt, legt ein Admin je Konto fest (Seite 👤 Konto → Konten): Gruppen „Pflanzen“
# (wer sich um die Pflanzen kümmert) und „Technik“ (wer sich um Kameras, Rechner und Zugang kümmert), darunter jede
# Nachricht einzeln, dazu die Kameras. Jede Person verbindet ihr eigenes Telegram über einen Link mit Code.
NACHRICHTEN = {
    "pflanzen": ("gelb", "gelb_zunahme", "stillstand", "sprung", "verbunden", "licht_aus", "licht_morgen", "kaelte", "hitze",
                 "boden_trocken"),
    "technik": ("kamera_weg", "sensor_still", "kamera_bewegt", "zertifikat", "einmessen", "speicher", "anmeldung", "zugang", "steckdose",
                "modul"),
}
ALLE_NACHRICHTEN = [a for gruppe in NACHRICHTEN.values() for a in gruppe]
# Später dazugekommene Nachrichten: wer die Pflanzen-Nachrichten schon bekommt, bekommt sie auch (einmalig ergänzt)
NACHRICHTEN_NEU = {2: ("kaelte", "hitze"), 3: ("steckdose",), 4: ("gelb_zunahme", "stillstand"),
                   5: ("boden_trocken", "sensor_still"), 6: ("modul",)}
NACHRICHTEN_STAND = max(NACHRICHTEN_NEU)
EINFACH_SOFORT = ("kaelte", "hitze")    # gehen auch an Konten in der einfachen Ansicht sofort und einzeln
TELEGRAM_LINK_TAGE = 7                  # so lange gilt ein Verbinden-Link
TELEGRAM_WECKEN = threading.Event()     # sofort nach „/start <Code>“ sehen (neuer Link, „Prüfen“)
_tg_abholen = {"offset": None, "fehler": "", "sperre": threading.Lock()}


def lade_telegram():
    """Der Bot (gilt für alle): Token, Name, Versand an/aus. Die Chats stehen bei den Konten."""
    t = lade_gesamt().get("telegram") or {}
    return {"token": t.get("token", ""), "an": bool(t.get("an")), "bot_name": t.get("bot_name", "")}


def konto_telegram(k):
    """Telegram-Einstellungen eines Kontos (lesbar): chat, chat_name, arten, kameras (None = alle), link, link_bis.
    Ohne Festlegung: Admins bekommen alles, Wächter die Pflanzen-Nachrichten."""
    t = k.get("telegram") if isinstance(k.get("telegram"), dict) else {}
    arten = t.get("arten")
    if not isinstance(arten, list):
        arten = list(ALLE_NACHRICHTEN) if darf_irgendwas(TECHNIK_RECHTE, k) else list(NACHRICHTEN["pflanzen"])
    else:
        stand = t.get("arten_stand", 1)
        for s, dazu in NACHRICHTEN_NEU.items():
            if stand < s and any(a in arten for a in NACHRICHTEN["pflanzen"]):
                arten = arten + [a for a in dazu if a not in arten]
    kameras = t.get("kameras")
    return {"chat": entschluesseln(t.get("chat")) or "", "chat_name": entschluesseln(t.get("chat_name")) or "",
            "arten": [a for a in arten if a in ALLE_NACHRICHTEN],
            "kameras": kameras if isinstance(kameras, list) else None,
            "link": entschluesseln(t.get("link")) or "", "link_bis": float(t.get("link_bis") or 0)}


def telegram_konto_aendern(kid, **neu):
    """Telegram-Teil eines Kontos ändern. chat/chat_name/link werden verschlüsselt, None löscht einen Eintrag."""
    def aendern(e):
        t = e.get("telegram") if isinstance(e.get("telegram"), dict) else {}
        for k, v in neu.items():
            if v is None:
                t.pop(k, None)
            elif k in ("chat", "chat_name", "link"):
                t[k] = verschluesseln(str(v))
            else:
                t[k] = v
        e["telegram"] = t
    konto_aendern(kid, aendern)


def nachricht_fuer(k, art, kamera_id=None, workspace=None):
    """Soll Konto k diese Nachricht bekommen (Telegram oder ntfy)? Konten in der einfachen Ansicht bekommen
    Pflanzen-Nachrichten nicht einzeln, sondern höchstens alle 6 Stunden zusammengefasst (einfach_melden) – außer Kälte und Hitze, die eilen."""
    t = konto_telegram(k)
    if art in NOTFALL_NACHRICHTEN:                       # Brandverdacht: an alle, egal was ausgewählt ist
        return True
    workspace = workspace or (workspace_von_kamera(kamera_id) if kamera_id is not None else None)
    if workspace and not workspace_erlaubt(workspace, k):
        return False                                     # Rolle sieht diesen Workspace nicht – auch keine Fotos davon
    if not workspace and kamera_id is None and art in NACHRICHTEN["technik"] and rolle_grenze(k) is not None:
        return False                                     # betrifft den ganzen Server oder ein Gerät, das die Rolle nicht sieht
    if art in NACHRICHTEN["pflanzen"] and art not in EINFACH_SOFORT and konto_ansicht(k) == "einfach":
        return False
    return art in t["arten"] and (kamera_id is None or t["kameras"] is None or kamera_id in t["kameras"])


def telegram_empfaenger(art, kamera_id=None, workspace=None):
    """Chats, die diese Nachricht bekommen sollen. kamera_id=None: betrifft keine bestimmte Kamera."""
    chats = []
    for k in lade_konten():
        chat = konto_telegram(k)["chat"]
        if chat and chat not in chats and nachricht_fuer(k, art, kamera_id, workspace):
            chats.append(chat)
    return chats


def telegram_verteilen(art, kamera_id, nachricht, foto=None, workspace=None):
    """Schickt die Nachricht im Hintergrund an jeden passenden Chat (und an jedes passende ntfy-Thema)."""
    ntfy_verteilen([k for k in lade_konten() if nachricht_fuer(k, art, kamera_id, workspace)], nachricht)
    tg = lade_telegram()
    if not (tg["an"] and tg["token"]):
        return
    for chat in telegram_empfaenger(art, kamera_id, workspace):
        threading.Thread(target=contextvars.copy_context().run, args=(telegram_mit_wiederholung, tg, chat, nachricht, foto),
                         daemon=True).start()


# ntfy (ntfy.sh oder eigener Server): je Konto abschaltbar, Standard aus. Nur HTTPS, die Adresse (= Thema, wer sie
# kennt, liest mit) steht verschlüsselt beim Konto. Es gehen dieselben Nachrichten hin wie zu Telegram.
NTFY_MUSTER = re.compile(r"https://[A-Za-z0-9.-]+(:\d+)?/[A-Za-z0-9_-]{1,64}")


def konto_ntfy(k):
    """ntfy-Adresse des Kontos oder "" (= aus)."""
    url = entschluesseln((k or {}).get("ntfy")) or ""
    return url if NTFY_MUSTER.fullmatch(url) else ""


def ntfy_setzen(kid, url):
    """ntfy für ein Konto einschalten (Adresse) oder ausschalten ("")."""
    url = (url or "").strip()
    if url and not NTFY_MUSTER.fullmatch(url):
        raise ValueError(T("ntfy.falsch"))
    konto_aendern(kid, lambda e: e.update(ntfy=verschluesseln(url)) if url else e.pop("ntfy", None))


def ntfy_text(nachricht):
    """Telegram-HTML → (Titel, Text) für ntfy."""
    zeilen = html.unescape(re.sub(r"<[^>]+>", "", nachricht)).split("\n")
    titel = zeilen[0].replace("🌱", "").strip() or "FloraSpec"
    return titel, "\n".join(zeilen[1:]).strip() or titel


def ntfy_senden(url, titel, text):
    """Eine Nachricht an ein ntfy-Thema (JSON an die Server-Adresse, so gehen Umlaute auch im Titel)."""
    teile = urllib.parse.urlsplit(url)
    daten = json.dumps({"topic": teile.path.strip("/"), "title": titel[:200], "message": text[:3500],
                        "tags": ["seedling"]}).encode()
    anfrage = urllib.request.Request(f"{teile.scheme}://{teile.netloc}/", data=daten, method="POST",
                                     headers={"Content-Type": "application/json", "User-Agent": "FloraSpec"})
    with url_ohne_umleitung(anfrage, 20, context=ssl.create_default_context()) as r:
        r.read(1000)


def ntfy_mit_wiederholung(url, titel, text):
    for warten in (0, 30, 120, 600):
        time.sleep(warten)
        try:
            ntfy_senden(url, titel, text)
            return
        except urllib.error.HTTPError as e:
            fehler = f"HTTP {e.code}"
            if e.code < 500 and e.code != 429:
                break
        except (OSError, ValueError) as e:
            fehler = str(e)
    melde(f"ntfy-Nachricht nicht verschickt: {fehler}")


_ntfy_tests = set()                     # Konten, deren Testnachricht gerade unterwegs ist
_ntfy_test_sperre = threading.Lock()


def ntfy_testen(kid, url):
    """Testnachricht nach dem Eintragen: ein Versuch, je Konto nur eine gleichzeitig. Ohne Rechnernamen – die Adresse
    hat gerade erst jemand eingetippt."""
    with _ntfy_test_sperre:
        if kid in _ntfy_tests:
            return
        _ntfy_tests.add(kid)
    titel, text = ntfy_text(telegram_text("FloraSpec", T("ntfy.test_titel"), T("ntfy.test_text"), False))

    def senden():
        try:
            ntfy_senden(url, titel, text)
        except (OSError, ValueError, http.client.HTTPException) as e:
            melde(f"ntfy-Testnachricht nicht verschickt: {e}")
        finally:
            with _ntfy_test_sperre:
                _ntfy_tests.discard(kid)
    threading.Thread(target=contextvars.copy_context().run, args=(senden,), daemon=True).start()


def ntfy_verteilen(konten, nachricht):
    adressen = []
    for k in konten:
        url = konto_ntfy(k)
        if url and url not in adressen:
            adressen.append(url)
    titel, text = ntfy_text(nachricht)
    for url in adressen:
        threading.Thread(target=contextvars.copy_context().run, args=(ntfy_mit_wiederholung, url, titel, text),
                         daemon=True).start()


def telegram_link_neu(kid):
    """Neuer Verbinden-Link für ein Konto (der Code steht verschlüsselt beim Konto, damit Admin und Person ihn
    wieder ansehen können). Gibt den Code zurück."""
    code = secrets.token_urlsafe(18)                 # Zeichen, die Telegram im Start-Parameter erlaubt
    telegram_konto_aendern(kid, link=code, link_bis=time.time() + TELEGRAM_LINK_TAGE * 86400)
    TELEGRAM_WECKEN.set()
    return code


def telegram_link_url(bot, code):
    return f"https://t.me/{urllib.parse.quote(bot)}?start={code}"


def telegram_abholen():
    """Sieht nach, ob jemand seinen Verbinden-Link geöffnet und im Bot auf „Start“ getippt hat (Telegram schickt
    dann „/start <Code>“). Nur ausgehend (getUpdates), FloraSpec bleibt von außen unerreichbar.
    Gibt die Liste der neu verbundenen Konten zurück."""
    tg = lade_telegram()
    offen = {}
    for k in lade_konten():
        t = konto_telegram(k)
        if t["link"] and t["link_bis"] > time.time():
            offen[t["link"]] = k
    kalender = kalender_wartet()
    if not tg["token"] or not (offen or kalender):
        return []
    with _tg_abholen["sperre"]:
        felder = {"timeout": 0, "allowed_updates": json.dumps(["message", "callback_query"])}
        if _tg_abholen["offset"] is not None:
            felder["offset"] = _tg_abholen["offset"]
        updates = telegram_api(tg["token"], "getUpdates", felder) or []
        neu = []
        for u in updates:
            _tg_abholen["offset"] = max(_tg_abholen["offset"] or 0, int(u.get("update_id", 0)) + 1)
            if isinstance(u.get("callback_query"), dict):        # Knopf im Kalender (Bestätigen, Eintragen …)
                try:
                    kalender_knopf(u["callback_query"], tg)
                except Exception as e:
                    melde(f"Telegram: Kalender-Knopf nicht verarbeitet ({e!r})")
                continue
            m = u.get("message") or {}
            teile = (m.get("text") or "").strip().split(maxsplit=1)
            chat = m.get("chat") or {}
            if len(teile) != 2 or teile[0] not in ("/start", f"/start@{tg['bot_name']}") or "id" not in chat:
                continue
            # als Bytes vergleichen: compare_digest wirft bei Text mit Umlauten (jeder kann dem Bot so etwas schicken)
            eingabe = teile[1].strip().encode()
            k = next((k for c, k in offen.items() if hmac.compare_digest(c.encode(), eingabe)), None)
            if not k:
                continue
            name = chat.get("first_name") or chat.get("title") or chat.get("username") or str(chat["id"])
            telegram_konto_aendern(k["id"], chat=str(chat["id"]), chat_name=name, link=None, link_bis=None)
            offen = {c: x for c, x in offen.items() if x["id"] != k["id"]}
            melde(f"Telegram mit Konto {k['id']} verbunden")
            neu.append(k)
            try:
                telegram_senden(tg, str(chat["id"]), telegram_text(socket.gethostname(), T("telegram.verbunden_titel"),
                                T("telegram.verbunden_text", name=konto_name(k)), nachsehen=False))
            except ValueError as e:
                melde(f"Telegram: Begrüßung nicht verschickt ({e})")
        return neu


def telegram_waechter():
    """Läuft im Hintergrund: Solange ein Verbinden-Link offen ist oder Kalender-Knöpfe gedrückt werden könnten,
    alle 15 Sekunden nachsehen."""
    while True:
        warten = 300
        try:
            if any(konto_telegram(k)["link_bis"] > time.time() for k in lade_konten()) or kalender_wartet():
                warten = 15
                telegram_abholen()
            _tg_abholen["fehler"] = ""
        except Exception as e:
            if str(e) != _tg_abholen["fehler"]:          # nicht alle 15 s dieselbe Zeile ins Protokoll
                _tg_abholen["fehler"] = str(e)
                melde(f"Telegram: Verbinden-Links nicht abrufbar ({e})")
        TELEGRAM_WECKEN.wait(warten)
        TELEGRAM_WECKEN.clear()


def telegram_umstellen():
    """Bis Dezember 2026 gab es einen Chat für alles. Er gehört jetzt zum ersten Admin-Konto (bekommt alles)."""
    with config_sperre:
        roh = lade_gesamt()
        t = roh.get("telegram")
        if not (isinstance(t, dict) and t.get("chat_id")):
            return
        admin = next((k for k in konten_roh(roh) if k.get("rolle") in (CHEF, "admin") and k.get("hash")), None)
        if not admin:
            return                                   # erst, wenn es ein Admin-Konto gibt
        admin["telegram"] = {"chat": verschluesseln(str(t["chat_id"])),
                             "chat_name": verschluesseln(t.get("chat_name") or str(t["chat_id"])),
                             "arten": list(ALLE_NACHRICHTEN)}
        for k in ("chat_id", "chat_name"):
            t.pop(k, None)
        speichere_gesamt(roh)
    melde(f"Telegram: bisheriger Chat gehört jetzt zum Konto {admin['id']} (bekommt alle Nachrichten)")


class TelegramFehler(ValueError):
    def __init__(self, text, netz=False):
        super().__init__(text)
        self.netz = netz                # Internet weg → Wiederholen lohnt sich


def telegram_api(token, methode, felder, foto=None, timeout=20):
    """Ruft die Bot-API auf. foto = (Dateiname, JPEG-Daten) → multipart. Fehler → ValueError mit Text."""
    url = TELEGRAM_API.format(token=token, methode=methode)
    if foto:
        grenze = f"----floraspec{int(time.time() * 1000)}"
        teile = []
        for k, v in felder.items():
            teile.append(f'--{grenze}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode())
        teile.append(f'--{grenze}\r\nContent-Disposition: form-data; name="photo"; filename="{foto[0]}"\r\n'
                     f'Content-Type: image/jpeg\r\n\r\n'.encode() + foto[1] + b"\r\n")
        teile.append(f"--{grenze}--\r\n".encode())
        daten, typ = b"".join(teile), f"multipart/form-data; boundary={grenze}"
    else:
        daten, typ = urllib.parse.urlencode(felder).encode(), "application/x-www-form-urlencoded"
    anfrage = urllib.request.Request(url, daten, {"Content-Type": typ})
    try:
        with urllib.request.urlopen(anfrage, timeout=timeout) as r:
            antwort = json.loads(r.read())
    except urllib.error.HTTPError as e:
        try:
            antwort = json.loads(e.read())
        except ValueError:
            raise TelegramFehler(T("telegram.fehler_code", code=e.code)) from None
    except (urllib.error.URLError, OSError) as e:
        raise TelegramFehler(T("telegram.fehler_netz", grund=getattr(e, "reason", e)), netz=True) from None
    if not antwort.get("ok"):
        if antwort.get("error_code") in (401, 404):
            raise TelegramFehler(T("telegram.fehler_token"))
        raise TelegramFehler(T("telegram.fehler_meldung", text=antwort.get("description", "?")))
    return antwort.get("result")


def telegram_text(kamera, titel, text, nachsehen=True):
    e = html.escape
    symbol = "⚠️" if nachsehen else "ℹ️"
    return (f"🌱 <b>FloraSpec · {e(kamera)}</b>\n{symbol} <b>{e(titel)}</b>\n\n{e(text)}"
            + ("\n\n" + T("telegram.nachsehen") if nachsehen else ""))


def telegram_senden(tg, chat, nachricht, foto=None):
    """Schickt die Nachricht an einen Chat – mit Foto (Pfad), falls vorhanden. Foto-Beschriftung max. 1024 Zeichen."""
    felder = {"chat_id": chat, "parse_mode": "HTML"}
    if foto and Path(foto).is_file() and len(nachricht) <= 1024:
        telegram_api(tg["token"], "sendPhoto", dict(felder, caption=nachricht),
                     (Path(foto).name, Path(foto).read_bytes()))
    else:
        telegram_api(tg["token"], "sendMessage", dict(felder, text=nachricht[:4096]))
        if foto and Path(foto).is_file():
            telegram_api(tg["token"], "sendPhoto", felder, (Path(foto).name, Path(foto).read_bytes()))


def telegram_mit_wiederholung(tg, chat, nachricht, foto=None):
    """Im Hintergrund: bis zu 4 Versuche (Internet kurz weg), Fehler ins Protokoll."""
    for warten in (0, 30, 120, 600):
        time.sleep(warten)
        try:
            telegram_senden(tg, chat, nachricht, foto)
            return
        except ValueError as e:
            fehler = str(e)
            if not getattr(e, "netz", False):
                break                   # z. B. falscher Token – Wiederholen hilft nicht
    melde(f"Telegram-Nachricht nicht verschickt: {fehler}")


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
    telegram_senden(tg, ich["chat"], telegram_text(cfg["name"], T("telegram.test_titel"), T("telegram.test_text"),
                                                  nachsehen=False), foto)
    melde("Telegram: Testnachricht verschickt")
    return T("telegram.ok_test", chat=ich["chat_name"] or ich["chat"])


def nachrichten_text(t):
    """Kurz, was ein Konto bekommt: „Pflanzen (alle), Technik: Kamera weg … · Kameras: Zelt links“."""
    teile = []
    for g, arten in NACHRICHTEN.items():
        an = [a for a in arten if a in t["arten"]]
        if len(an) == len(arten):
            teile.append(T("telegram.gruppe_alle", gruppe=T(f"nachricht.gruppe.{g}")))
        elif an:
            teile.append(T(f"nachricht.gruppe.{g}") + ": " + ", ".join(T(f"nachricht.{a}") for a in an))
    if not teile:
        return T("telegram.nichts_gewaehlt")
    if t["kameras"] is not None:
        namen = [kamera_name(KAMERAS[i]) for i in t["kameras"] if i in KAMERAS]
        teile.append(T("telegram.nur_kameras", kameras=", ".join(namen) or "–"))
    return " · ".join(teile)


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
 onsubmit="return confirm({e(json.dumps(T("telegram.trennen_frage")))})"><button class="gefahr">{T("telegram.trennen")}</button></form></div>"""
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
                          f'{" checked" if a in t["arten"] else ""} onchange="tgGruppe(this.form,\'{g}\')"> {T(f"nachricht.{a}")}</label>'
                          for a in arten)
        gruppen += (f'<label><input type="checkbox" data-gruppe="{g}"{" checked" if alle else ""} '
                    f'onchange="tgAlle(this)"> <b>{T(f"nachricht.gruppe.{g}")}</b></label>'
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
                     f'onclick="return confirm({e(json.dumps(T("telegram.trennen_frage_admin")))})">{T("telegram.trennen")}</button>')
    return (f'<details><summary style="cursor:pointer">📱 {status}</summary>'
            f'<form method="post" action="/konto/telegram/einstellen#konten" style="text-align:left">'
            f'<input type="hidden" name="id" value="{kid}">{link}'
            f'<p class="klein" style="margin:6px 0">{T("telegram.welche")}</p>{gruppen}'
            f'<p class="klein" style="margin:6px 0 2px">{T("telegram.welche_kameras")}</p><div>{kams}</div>'
            f'<p style="display:flex;gap:6px;flex-wrap:wrap"><button name="aktion" value="speichern">{T("knopf.speichern")}</button>'
            f'{knopf_link}{knopf_trennen}</p></form></details>')


TELEGRAM_JS = ("<script>function tgAlle(c){c.form.querySelectorAll('[data-g='+c.dataset.gruppe+']').forEach("
               "function(x){x.checked=c.checked})}function tgGruppe(f,g){var l=f.querySelectorAll('[data-g='+g+']'),"
               "a=true;l.forEach(function(x){if(!x.checked)a=false});f.querySelector('[data-gruppe='+g+']').checked=a}</script>")


aufgabe_anmelden("telegram", telegram_waechter)       # startet start.py (bausteine/einhaengen.py)
