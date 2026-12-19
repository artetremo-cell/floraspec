# Kern-Modul „telegram“ von FloraSpec: Telegram-Bot, Verbinden-Links, Versand, Kalender-Knöpfe.
# Läuft im gemeinsamen Namensraum (modul.json → "bausteine"); Regeln: bausteine/README.md, Abschnitt „Kern-Module“.

# FloraSpec schickt nur Nachrichten an Telegram (ausgehend, HTTPS). Von außen ist nichts erreichbar,
# es muss kein Port geöffnet werden. Token und Chat-ID stehen in config.json (nicht im Repository).
TELEGRAM_API = os.environ.get("FLORASPEC_TELEGRAM_API") or "https://api.telegram.org/bot{token}/{methode}"   # anders nur im Test
TELEGRAM_TOKEN_MUSTER = re.compile(r"^\d{5,}:[A-Za-z0-9_-]{30,}$")


TELEGRAM_LINK_TAGE = 7                  # so lange gilt ein Verbinden-Link
TELEGRAM_WECKEN = threading.Event()     # sofort nach „/start <Code>“ sehen (neuer Link, „Prüfen“)
_tg_abholen = {"offset": None, "fehler": "", "sperre": threading.Lock()}


def lade_telegram():
    """Der Bot (gilt für alle): Token, Name, Versand an/aus. Die Chats stehen bei den Konten."""
    t = lade_gesamt().get("telegram") or {}
    return {"token": t.get("token", ""), "an": bool(t.get("an")), "bot_name": t.get("bot_name", "")}


def telegram_link_neu(kid):
    """Neuer Verbinden-Link für ein Konto (der Code steht verschlüsselt beim Konto, damit Admin und Person ihn
    wieder ansehen können). Gibt den Code zurück."""
    code = secrets.token_urlsafe(18)                 # Zeichen, die Telegram im Start-Parameter erlaubt
    konto_nachrichten_aendern(kid, link=code, link_bis=time.time() + TELEGRAM_LINK_TAGE * 86400)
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
            konto_nachrichten_aendern(k["id"], chat=str(chat["id"]), chat_name=name, link=None, link_bis=None)
            offen = {c: x for c, x in offen.items() if x["id"] != k["id"]}
            melde(f"Telegram mit Konto {k['id']} verbunden")
            neu.append(k)
            try:
                telegram_senden(tg, str(chat["id"]), nachricht_html(socket.gethostname(), T("telegram.verbunden_titel"),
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


def konto_telegram(k):
    """Telegram-Einstellungen eines Kontos (lesbar): chat, chat_name, link, link_bis – dazu arten und kameras
    (konto_nachrichten() im Kern)."""
    t = k.get("telegram") if isinstance(k.get("telegram"), dict) else {}
    return dict(konto_nachrichten(k), chat=entschluesseln(t.get("chat")) or "", chat_name=entschluesseln(t.get("chat_name")) or "",
                link=entschluesseln(t.get("link")) or "", link_bis=float(t.get("link_bis") or 0))


def telegram_verschicken(konten, nachricht, foto=None):
    """Meldeweg Telegram: im Hintergrund an jeden verbundenen Chat dieser Konten (jeder Chat nur einmal)."""
    tg = lade_telegram()
    if not (tg["an"] and tg["token"]):
        return
    for chat in dict.fromkeys(c for c in (konto_telegram(k)["chat"] for k in konten) if c):
        threading.Thread(target=contextvars.copy_context().run, args=(telegram_mit_wiederholung, tg, chat, nachricht, foto),
                         daemon=True).start()


def telegram_erreichbar(k):
    tg = lade_telegram()
    return bool(tg["an"] and tg["token"] and konto_telegram(k)["chat"])


# ------------------------------------------------------------------ Kalender-Termine mit Knöpfen
def kalender_sig(eid, akt, chat):
    return hmac.new(kalender_schluessel(), f"{eid}|{akt}|{chat}".encode(), hashlib.sha256).hexdigest()[:16]


def kalender_knoepfe(e, kid, chat):
    """Inline-Knöpfe passend zum Stand dieser Person."""
    def knopf(text, akt):
        return {"text": text, "callback_data": f"pk|{e['id']}|{akt}|{kalender_sig(e['id'], akt, chat)}"}
    reihen = []
    if e.get("art") == "auftrag" and (e.get("an") or {}).get(kid) == "offen":
        reihen.append([knopf("✅ " + T("kal.knopf_bestaetigen"), "b"), knopf("❌ " + T("kal.knopf_ablehnen"), "a")])
    elif e.get("art") == "offen" and kid not in e.get("dabei", []):
        reihen.append([knopf("🙋 " + T("kal.knopf_eintragen"), "t")])
    if kid in teilnehmer(e):
        an = (e.get("erinnerung") or {}).get(kid, [])
        reihen.append([knopf(("🔔 " if m in an else "🔕 ") + T("kal.knopf_min", n=m), str(m)) for m in KALENDER_ERINNERUNGEN])
        if e.get("art") == "offen":
            reihen.append([knopf("↩️ " + T("kal.knopf_austragen"), "x")])
    return {"inline_keyboard": reihen}


def kalender_telegram(kid, text, e=None, termin=None):
    """Nachricht (mit Knöpfen, wenn e angegeben) an das Telegram eines Kontos, im Hintergrund."""
    tg = lade_telegram()
    k = next((x for x in lade_konten() if x["id"] == kid), None)
    if k and (termin or e) and not termin_fuer(termin or e, k):
        return False
    chat = konto_telegram(k)["chat"] if k else ""
    if not (tg["an"] and tg["token"] and chat):
        return False
    felder = {"chat_id": chat, "parse_mode": "HTML", "text": text[:4096]}
    if e:
        felder["reply_markup"] = json.dumps(kalender_knoepfe(e, kid, chat))

    def senden():
        fehler = ""
        for warten in (0, 30, 120):
            time.sleep(warten)
            try:
                telegram_api(tg["token"], "sendMessage", felder)
                return
            except ValueError as f:
                fehler = f
                if not getattr(f, "netz", False):
                    break
        melde(f"Kalender: Telegram-Nachricht nicht verschickt ({fehler})")
    threading.Thread(target=contextvars.copy_context().run, args=(senden,), daemon=True).start()
    TELEGRAM_WECKEN.set()                       # ab jetzt auf Knöpfe achten
    return True


def kalender_wartet():
    """Gibt es Termine, auf deren Telegram-Knöpfe noch jemand tippen könnte?"""
    tg = lade_telegram()
    return bool(tg["an"] and tg["token"]) and any(not termin_vorbei(e) for e in lade_kalender()["eintraege"])


def kalender_knopf(cq, tg):
    """Tipp auf einen Knopf in Telegram (callback_query, abgeholt per getUpdates)."""
    nachricht = cq.get("message") or {}
    chat = str((nachricht.get("chat") or {}).get("id", ""))
    absender = str((cq.get("from") or {}).get("id", ""))
    teile = str(cq.get("data") or "").split("|")

    def antwort(text):
        try:
            telegram_api(tg["token"], "answerCallbackQuery", {"callback_query_id": cq.get("id", ""), "text": text[:190]})
        except ValueError:
            pass
    if len(teile) != 4 or teile[0] != "pk" or teile[2] not in KALENDER_AKTIONEN or not chat:
        return
    if absender != chat:                                   # nur private Chats: in Gruppen könnte jeder drücken
        return antwort(T("kal.tg_nur_privat"))
    k = next((x for x in lade_konten() if konto_telegram(x)["chat"] == chat), None)
    if not k or not hmac.compare_digest(kalender_sig(teile[1], teile[2], chat).encode(), teile[3].encode()):
        melde("Kalender: ungültiger Telegram-Knopf abgelehnt")
        return antwort(T("kal.tg_ungueltig"))
    if not termin_fuer(kalender_eintrag(teile[1]) or {}, k):
        return antwort(T("kal.unbekannt"))
    token = _konto.set(k)
    try:
        text, fehler = kalender_antwort(k["id"], teile[1], KALENDER_AKTIONEN[teile[2]])
        antwort(("⚠️ " if fehler else "✅ ") + text)
        e = kalender_eintrag(teile[1])
        if e and nachricht.get("message_id"):
            try:
                telegram_api(tg["token"], "editMessageText",
                             {"chat_id": chat, "message_id": nachricht["message_id"], "parse_mode": "HTML",
                              "text": kalender_nachricht(e, T("kal.tg_stand", stand=text))[:4096],
                              "reply_markup": json.dumps(kalender_knoepfe(e, k["id"], chat))})
            except ValueError:
                pass
    finally:
        _konto.reset(token)


aufgabe_anmelden("telegram", telegram_waechter)
meldeweg_anmelden("telegram", telegram_verschicken, telegram_erreichbar)
haken_anmelden("kalender_nachricht", kalender_telegram)
haken_anmelden("umstellen", telegram_umstellen)
