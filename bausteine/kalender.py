# Baustein von FloraSpec: Kalender: Termine, Aufträge, Bestätigen, Erinnerungen per Telegram.
# Kein eigenständiges Modul: floraspec.py lädt alle Bausteine der Reihe nach in einen gemeinsamen
# Namensraum (wie früher die eine große Datei). Reihenfolge und Übersicht: bausteine/README.md

# Zwei Arten von Einträgen, beide legen nur Admins an:
#   „auftrag“: an bestimmte Konten (Admins und/oder Wächter) vergeben – jede Person bestätigt oder lehnt ab.
#   „offen“:   z. B. „Ernte Samstag 10:00“ – wer Zeit hat, trägt sich ein (auf Wunsch mit begrenzten Plätzen).
# Wer bestätigt hat oder eingetragen ist, kann sich 15, 30 oder 60 Minuten vorher per Telegram erinnern lassen.
#
# Bestätigen von unterwegs: FloraSpec schickt die Anfrage mit Knöpfen an das Telegram der Person. Ein Tipp auf einen
# Knopf landet bei Telegram; FloraSpec holt ihn dort ab (getUpdates, nur ausgehend – wie die Verbinden-Links).
# Von außen ist FloraSpec also weiterhin nicht erreichbar. Ein Knopf gilt nur, wenn
#   - er aus einem privaten Chat kommt (Absender = Chat, keine Gruppe, in der andere mitdrücken könnten),
#   - der Chat zu einem Konto gehört und
#   - seine Prüfsumme (HMAC mit einem geheimen Schlüssel dieses FloraSpecs über Termin, Aktion und Chat) stimmt –
#     selbst gebaute Knöpfe oder Knöpfe aus der Nachricht an jemand anderen werden abgelehnt.
KALENDER_DATEI = DATEN / "kalender.json"
KALENDER_SPERRE = threading.RLock()
KALENDER_ERINNERUNGEN = (15, 30, 60)          # Minuten vorher
KALENDER_WIEDERHOLUNG = ("", "taeglich", "woechentlich")
KALENDER_MAX = 2000                           # Einträge insgesamt (alte, vergangene fallen zuerst weg)
KALENDER_TITEL_MAX = 80
KALENDER_TEXT_MAX = 1000
KALENDER_AKTIONEN = {"b": "bestaetigen", "a": "ablehnen", "t": "eintragen", "x": "austragen",
                     "15": "r15", "30": "r30", "60": "r60"}


def lade_kalender():
    d = json_lesen(KALENDER_DATEI, {})
    d = d if isinstance(d, dict) else {}
    if not isinstance(d.get("eintraege"), list):
        d["eintraege"] = []
    d["eintraege"] = [e for e in d["eintraege"] if isinstance(e, dict) and e.get("id") and e.get("start")]
    if not isinstance(d.get("gesendet"), dict):
        d["gesendet"] = {}
    return d


def kalender_aendern(aendern):
    """aendern(daten) bearbeitet den Kalender unter der Sperre und gibt etwas zurück."""
    with KALENDER_SPERRE:
        d = lade_kalender()
        erg = aendern(d)
        json_schreiben(KALENDER_DATEI, d)
        return erg


def kalender_schluessel():
    """Geheimer Schlüssel für die Telegram-Knöpfe (einmal erzeugt, liegt bei den Kalenderdaten)."""
    with KALENDER_SPERRE:
        d = lade_kalender()
        if not re.fullmatch(r"[0-9a-f]{64}", d.get("schluessel") or ""):
            d["schluessel"] = secrets.token_hex(32)
            json_schreiben(KALENDER_DATEI, d)
        return bytes.fromhex(d["schluessel"])


def kalender_sichtbar():
    """Einträge, die das Konto der Anfrage sehen darf (Rolle auf Workspaces beschränkt: ohne fremde Kameras)."""
    offen = kamera_grenze() is None
    return [e for e in lade_kalender()["eintraege"] if offen or not e.get("kamera") or e["kamera"] in KAMERAS]


def termin_fuer(e, k):
    """Darf Konto k diesen Termin sehen (Rolle auf Workspaces beschränkt, Termin an einer Kamera)?"""
    return not e.get("kamera") or rolle_grenze(k) is None or workspace_erlaubt(workspace_von_kamera(e["kamera"]), k)


def konten_im_kalender(konten):
    """Konten, die das Konto der Anfrage einplanen darf – mit Grenze: nur Leute, mit denen es einen Workspace teilt."""
    meine = rolle_grenze(_konto.get())
    return [k for k in konten if meine is None or rolle_grenze(k) is None or set(rolle_grenze(k)) & set(meine)]


def kalender_eintrag(eid, d=None):
    d = d or lade_kalender()
    return next((e for e in d["eintraege"] if e.get("id") == eid), None)


def termin_zeiten(e, von, bis):
    """Alle Zeitpunkte (datetime) eines Eintrags zwischen von und bis – bei Wiederholung mehrere."""
    try:
        start = datetime.fromisoformat(e["start"])
    except (KeyError, ValueError, TypeError):
        return []
    schritt = {"taeglich": timedelta(days=1), "woechentlich": timedelta(days=7)}.get(e.get("wiederholung") or "")
    if not schritt:
        return [start] if von <= start <= bis else []
    ende = bis
    if e.get("bis"):
        try:
            ende = min(bis, datetime.fromisoformat(e["bis"] + "T23:59:59"))
        except ValueError:
            pass
    if start < von:
        start += schritt * math.ceil((von - start) / schritt)
    zeiten = []
    while start <= ende and len(zeiten) < 400:
        zeiten.append(start)
        start += schritt
    return zeiten


def naechster_termin(e, ab=None):
    ab = ab or datetime.now()
    z = termin_zeiten(e, ab, ab + timedelta(days=400))
    return z[0] if z else None


def termin_vorbei(e):
    """Ganz vorbei: letzter Termin liegt mehr als 2 Stunden zurück."""
    return naechster_termin(e, datetime.now() - timedelta(hours=2)) is None


def teilnehmer(e):
    """Konten, die den Termin wahrnehmen (bestätigt bzw. eingetragen)."""
    if e.get("art") == "offen":
        return [k for k in e.get("dabei", []) if isinstance(k, str)]
    return [k for k, s in (e.get("an") or {}).items() if s == "bestaetigt"]


def kalender_antwort(kid, eid, aktion):
    """Antwort einer Person (Web oder Telegram). Gibt (Meldung, Fehler?) zurück."""
    def aendern(d):
        e = kalender_eintrag(eid, d)
        if not e or termin_vorbei(e):
            return T("kal.unbekannt"), True
        an = e.setdefault("an", {})
        dabei = e.setdefault("dabei", [])
        if aktion in ("bestaetigen", "ablehnen"):
            if e.get("art") != "auftrag" or kid not in an:
                return T("kal.nicht_fuer_dich"), True
            an[kid] = "bestaetigt" if aktion == "bestaetigen" else "abgelehnt"
            if aktion == "ablehnen":
                e.setdefault("erinnerung", {}).pop(kid, None)
            return (T("kal.bestaetigt") if aktion == "bestaetigen" else T("kal.abgelehnt")), False
        if aktion in ("eintragen", "austragen"):
            if e.get("art") != "offen":
                return T("kal.nicht_fuer_dich"), True
            if aktion == "eintragen":
                if kid in dabei:
                    return T("kal.schon_dabei"), False
                if e.get("plaetze") and len(dabei) >= e["plaetze"]:
                    return T("kal.voll"), True
                dabei.append(kid)
                return T("kal.eingetragen"), False
            if kid in dabei:
                dabei.remove(kid)
            e.setdefault("erinnerung", {}).pop(kid, None)
            return T("kal.ausgetragen"), False
        if aktion.startswith("r") and aktion[1:].isdigit() and int(aktion[1:]) in KALENDER_ERINNERUNGEN:
            if kid not in teilnehmer(e):
                return T("kal.erst_zusagen"), True
            liste = e.setdefault("erinnerung", {}).setdefault(kid, [])
            m = int(aktion[1:])
            if m in liste:
                liste.remove(m)
            else:
                liste.append(m)
            liste.sort()
            return (T("kal.erinnerung_an", liste=", ".join(map(str, liste))) if liste else T("kal.erinnerung_aus")), False
        return T("kal.unbekannt"), True
    erg = kalender_aendern(aendern)
    if not erg[1]:
        melde(f"Kalender: Konto {kid} – {aktion} ({eid})")
        if aktion in ("ablehnen", "austragen"):
            kalender_admin_melden(eid, kid, aktion)
    return erg


def kalender_erinnerung_setzen(kid, eid, minuten):
    def aendern(d):
        e = kalender_eintrag(eid, d)
        if not e or kid not in teilnehmer(e):
            return T("kal.erst_zusagen"), True
        liste = sorted({m for m in minuten if m in KALENDER_ERINNERUNGEN})
        if liste:
            e.setdefault("erinnerung", {})[kid] = liste
        else:
            e.setdefault("erinnerung", {}).pop(kid, None)
        return (T("kal.erinnerung_an", liste=", ".join(map(str, liste))) if liste else T("kal.erinnerung_aus")), False
    return kalender_aendern(aendern)


def kalender_lesen(form, konten):
    """Formular „Neuer Termin“ (nur Admins) → Eintrag. Fehler → ValueError."""
    wert = lambda k: (form.get(k) or [""])[0].strip()
    titel = " ".join(wert("titel").split())[:KALENDER_TITEL_MAX]
    if not titel:
        raise ValueError(T("kal.fehler_titel"))
    try:
        start = datetime.fromisoformat(f"{wert('datum')}T{wert('uhrzeit') or '00:00'}")
    except ValueError:
        raise ValueError(T("kal.fehler_zeit")) from None
    wdh = wert("wiederholung") if wert("wiederholung") in KALENDER_WIEDERHOLUNG else ""
    if start < datetime.now() - timedelta(minutes=5) and not wdh:
        raise ValueError(T("kal.fehler_vergangen"))
    art = "offen" if wert("art") == "offen" else "auftrag"
    kamera = wert("kamera") if wert("kamera") in KAMERAS else ""
    ids = {k["id"] for k in konten_im_kalender(konten) if eingerichtet(k) and termin_fuer({"kamera": kamera}, k)}
    an = {kid: "offen" for kid in form.get("an", []) if kid in ids}
    if art == "auftrag" and not an:
        raise ValueError(T("kal.fehler_niemand"))
    bis = wert("bis") if wdh else ""
    if bis:
        try:
            if date.fromisoformat(bis) < start.date():
                raise ValueError
        except ValueError:
            raise ValueError(T("kal.fehler_bis")) from None
    plaetze = wert("plaetze")
    plaetze = int(plaetze) if plaetze.isdigit() and 0 < int(plaetze) <= 999 else 0
    return {"id": secrets.token_hex(4), "titel": titel, "text": wert("text")[:KALENDER_TEXT_MAX],
            "start": start.isoformat(timespec="minutes"), "wiederholung": wdh, "bis": bis,
            "art": art, "an": an if art == "auftrag" else {}, "dabei": [], "plaetze": plaetze if art == "offen" else 0,
            "kamera": kamera, "von": (_konto.get() or {}).get("id", ""),
            "erstellt": datetime.now().isoformat(timespec="seconds"), "erinnerung": {}}


def kalender_neu(form):
    e = kalender_lesen(form, lade_konten())

    def aendern(d):
        if len(d["eintraege"]) >= KALENDER_MAX:          # vergangene zuerst wegwerfen
            vorbei = [x for x in d["eintraege"] if termin_vorbei(x)]
            for x in vorbei[:len(d["eintraege"]) - KALENDER_MAX + 1]:
                d["eintraege"].remove(x)
            if len(d["eintraege"]) >= KALENDER_MAX:
                raise ValueError(T("kal.fehler_voll"))
        d["eintraege"].append(e)
    kalender_aendern(aendern)
    melde(f"Kalender: neuer Eintrag {e['id']} ({e['art']}, {e['start']})")
    kalender_ankuendigen(e)
    return e


def kalender_loeschen(eid):
    weg = []

    def aendern(d):
        e = kalender_eintrag(eid, d)
        if e:
            d["eintraege"].remove(e)
            weg.append(e)
    kalender_aendern(aendern)
    if weg:
        melde(f"Kalender: Eintrag {eid} gelöscht")
        e = weg[0]
        if not termin_vorbei(e):
            for kid in set(e.get("an") or {}) | set(e.get("dabei", [])):
                kalender_telegram(kid, kalender_nachricht(e, T("kal.tg_abgesagt")), termin=e)
    return bool(weg)


# ----------------------------------------------------------------------------------------------- Telegram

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


def kalender_nachricht(e, kopf):
    z = naechster_termin(e) or datetime.fromisoformat(e["start"])
    zeilen = [f"🌱 <b>FloraSpec</b> · 📅 {html.escape(kopf)}", "",
              f"<b>{html.escape(e['titel'])}</b>", f"🕒 {html.escape(termin_text(e, z))}"]
    if e.get("kamera") in KAMERAS:
        zeilen.append(f"📷 {html.escape(kamera_name(KAMERAS[e['kamera']]))}")
    if e.get("text"):
        zeilen += ["", html.escape(e["text"])]
    leute = teilnehmer(e)
    if leute:
        namen = {k["id"]: konto_name(k) for k in lade_konten()}
        zeilen += ["", "👥 " + html.escape(", ".join(namen.get(k, "?") for k in leute))]
    return "\n".join(zeilen)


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


def kalender_ankuendigen(e):
    if e["art"] == "auftrag":
        for kid in e["an"]:
            kalender_telegram(kid, kalender_nachricht(e, T("kal.tg_auftrag")), e)
    else:
        for k in lade_konten():
            if eingerichtet(k):
                kalender_telegram(k["id"], kalender_nachricht(e, T("kal.tg_offen")), e)


def kalender_admin_melden(eid, kid, aktion):
    """Absage oder Austragen: der Admin, der den Termin angelegt hat, erfährt es."""
    e = kalender_eintrag(eid)
    if not e or not e.get("von") or e["von"] == kid:
        return
    namen = {k["id"]: konto_name(k) for k in lade_konten()}
    kopf = T("kal.tg_abgelehnt" if aktion == "ablehnen" else "kal.tg_ausgetragen", name=namen.get(kid, "?"))
    kalender_telegram(e["von"], kalender_nachricht(e, kopf), termin=e)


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


def kalender_waechter():
    """Läuft im Hintergrund: verschickt fällige Erinnerungen (alle 30 Sekunden nachsehen)."""
    while True:
        try:
            kalender_erinnern()
        except Exception as e:
            melde(f"Kalender: Erinnerungen fehlgeschlagen ({e!r})")
        time.sleep(30)


def kalender_erinnern(jetzt=None):
    """Fällige Erinnerungen verschicken. Ist FloraSpec zur Zeit der Erinnerung aus, kommt sie noch bis zum Termin."""
    jetzt = jetzt or datetime.now()
    max_min = max(KALENDER_ERINNERUNGEN)
    faellig = []

    def aendern(d):
        for e in d["eintraege"]:
            for z in termin_zeiten(e, jetzt, jetzt + timedelta(minutes=max_min + 1)):
                for kid in teilnehmer(e):
                    for m in (e.get("erinnerung") or {}).get(kid, []):
                        schluessel = f"{e['id']}|{z.isoformat(timespec='minutes')}|{kid}|{m}"
                        if z - timedelta(minutes=m) <= jetzt < z and schluessel not in d["gesendet"]:
                            d["gesendet"][schluessel] = jetzt.isoformat(timespec="seconds")
                            faellig.append((e, kid, m))
        grenze = (jetzt - timedelta(days=2)).isoformat()
        d["gesendet"] = {s: t for s, t in d["gesendet"].items() if t >= grenze}
    if any((e.get("erinnerung") or {}) for e in lade_kalender()["eintraege"]):
        kalender_aendern(aendern)
    for e, kid, m in faellig:
        kalender_telegram(kid, kalender_nachricht(e, T("kal.tg_erinnerung", n=m)), termin=e)
    return faellig


# ----------------------------------------------------------------------------------------------- Weboberfläche

def termin_text(e, z):
    tage = T("kal.wochentage").split(",")
    text = f"{tage[z.weekday()]} {z:%d.%m.%Y %H:%M}"
    if e.get("wiederholung") in ("taeglich", "woechentlich"):
        text += " · " + T("kal.wdh_" + e["wiederholung"]) + (f" {T('kal.bis')} {datum_kurz(e['bis'])}" if e.get("bis") else "")
    return text


def datum_kurz(iso):
    try:
        return f"{date.fromisoformat(iso):%d.%m.%Y}"
    except ValueError:
        return iso


def eintrag_html(e, ich, namen, admin, z=None):
    """Ein Termin mit Personen, Stand und den passenden Knöpfen."""
    esc = html.escape
    z = z or naechster_termin(e) or datetime.fromisoformat(e["start"])
    person = lambda k, extra="": (f'<span class="kal-person">{avatar_html(namen.get(k, {"id": k}), 20)} '
                                  f'{esc(konto_name(namen.get(k, {})))}{extra}</span>')
    if e.get("art") == "auftrag":
        leute = " ".join(person(k, " " + {"bestaetigt": "✅", "abgelehnt": "❌"}.get(s, "❓"))
                         for k, s in (e.get("an") or {}).items())
    else:
        dabei = e.get("dabei", [])
        frei = f' · {T("kal.plaetze_frei", n=max(0, e["plaetze"] - len(dabei)), von=e["plaetze"])}' if e.get("plaetze") else ""
        leute = (" ".join(person(k) for k in dabei) or f'<span class="klein">{T("kal.noch_niemand")}</span>') \
            + f'<span class="klein">{frei}</span>'
    form = lambda inhalt, ziel="/kalender/antwort": (f'<form method="post" action="{ziel}" style="display:inline-flex;gap:8px;'
                                                     f'flex-wrap:wrap;align-items:center;margin:0">'
                                                     f'<input type="hidden" name="id" value="{esc(e["id"])}">{inhalt}</form>')
    knoepfe = []
    vorbei = termin_vorbei(e)
    if not vorbei:
        if e.get("art") == "auftrag" and ich in (e.get("an") or {}):
            if e["an"][ich] != "bestaetigt":
                knoepfe.append(form(f'<button name="aktion" value="bestaetigen">✅ {T("kal.knopf_bestaetigen")}</button>'))
            if e["an"][ich] != "abgelehnt":
                knoepfe.append(form(f'<button name="aktion" value="ablehnen" class="gefahr">❌ {T("kal.knopf_ablehnen")}</button>'))
        if e.get("art") == "offen":
            if ich in e.get("dabei", []):
                knoepfe.append(form(f'<button name="aktion" value="austragen">↩️ {T("kal.knopf_austragen")}</button>'))
            elif not (e.get("plaetze") and len(e.get("dabei", [])) >= e["plaetze"]):
                knoepfe.append(form(f'<button name="aktion" value="eintragen">🙋 {T("kal.knopf_eintragen")}</button>'))
        if ich in teilnehmer(e):
            an = (e.get("erinnerung") or {}).get(ich, [])
            haken = "".join(f'<label class="kal-haken"><input type="checkbox" name="min" value="{m}"'
                            f'{" checked" if m in an else ""}> {T("kal.knopf_min", n=m)}</label>' for m in KALENDER_ERINNERUNGEN)
            knoepfe.append(form(f'<span class="klein">🔔 {T("kal.erinnern")}</span>{haken}<button>{T("knopf.speichern")}</button>',
                                "/kalender/erinnerung"))
    if admin:
        knoepfe.append(form(f'<button class="gefahr" onclick="return confirm({esc(json.dumps(T("kal.loeschen_frage")))})">'
                            f'🗑 {T("kal.loeschen")}</button>', "/kalender/loeschen"))
    kamera = f' · 📷 {esc(kamera_name(KAMERAS[e["kamera"]]))}' if e.get("kamera") in KAMERAS else ""
    art = T("kal.art_auftrag") if e.get("art") == "auftrag" else T("kal.art_offen")
    von = f' · {T("kal.von", name=esc(konto_name(namen[e["von"]])))}' if e.get("von") in namen else ""
    return (f'<div class="kal-eintrag{" vorbei" if vorbei else ""}" id="t-{esc(e["id"])}"><div><b>{esc(e["titel"])}</b> '
            f'<span class="kal-art kal-{"offen" if e.get("art") == "offen" else "auftrag"}">{art}</span><br>'
            f'<span class="klein">🕒 {esc(termin_text(e, z))}{kamera}{von}</span></div>'
            + (f'<p style="margin:6px 0;white-space:pre-wrap">{esc(e["text"])}</p>' if e.get("text") else "")
            + f'<div style="margin:6px 0">{leute}</div><div class="kal-knoepfe">{"".join(knoepfe)}</div></div>')


def monat_html(monat, eintraege):
    """Monatsraster Mo–So mit kurzen Einträgen je Tag."""
    erster = monat.replace(day=1)
    naechster = (erster + timedelta(days=32)).replace(day=1)
    beginn = erster - timedelta(days=erster.weekday())
    tage = T("kal.wochentage").split(",")
    je_tag = {}
    von = datetime.combine(beginn, datetime.min.time())
    for e in eintraege:
        for z in termin_zeiten(e, von, von + timedelta(days=42)):
            je_tag.setdefault(z.date(), []).append((z, e))
    zellen = "".join(f'<div class="kal-kopf">{t}</div>' for t in tage)
    heute = date.today()
    for i in range(42):
        t = beginn + timedelta(days=i)
        if i % 7 == 0 and t >= naechster:
            break
        chips = "".join(f'<a class="kal-chip kal-{"offen" if e.get("art") == "offen" else "auftrag"}" href="#t-{html.escape(e["id"])}" '
                        f'title="{html.escape(e["titel"])}">{z:%H:%M} {html.escape(e["titel"])}</a>'
                        for z, e in sorted(je_tag.get(t, []), key=lambda x: x[0]))
        klasse = "kal-tag" + (" anders" if t.month != erster.month else "") + (" heute" if t == heute else "")
        zellen += f'<div class="{klasse}"><div class="kal-nr">{t.day}</div>{chips}</div>'
    vor = (erster - timedelta(days=1)).strftime("%Y-%m")
    nach = naechster.strftime("%Y-%m")
    monate = T("kal.monate").split(",")
    pfeil = lambda ziel, z: (f'<a href="/kalender?monat={ziel}"><button type="button">{z}</button></a>' if kalender_monat_ok(ziel)
                             else f'<button type="button" disabled>{z}</button>')
    return (f'<div class="kal-nav">{pfeil(vor, "‹")}'
            f'<h3 style="margin:0">{monate[erster.month - 1]} {erster.year}</h3>{pfeil(nach, "›")}'
            f'<a href="/kalender" class="klein">{T("kal.heute")}</a></div><div class="kal-raster">{zellen}</div>')


KALENDER_MONATE = 24                          # so weit vor und zurück lässt sich blättern


def kalender_monat_ok(monat):
    """„JJJJ-MM“ höchstens KALENDER_MONATE vom heutigen Monat entfernt."""
    if not re.fullmatch(r"\d{4}-\d{2}", monat or ""):
        return False
    try:
        m = date.fromisoformat(monat + "-01")
    except ValueError:
        return False
    heute = date.today()
    return abs((m.year - heute.year) * 12 + m.month - heute.month) <= KALENDER_MONATE


KALENDER_CSS = """<style>
.kal-nav{display:flex;gap:10px;align-items:center;margin-bottom:10px}.kal-nav h3{min-width:170px;text-align:center}
.kal-raster{display:grid;grid-template-columns:repeat(7,minmax(0,1fr));gap:4px}
.kal-kopf{font-weight:700;font-size:13px;text-align:center;color:var(--leise)}
.kal-tag{min-height:78px;border:1px solid var(--linie);border-radius:8px;padding:4px;background:var(--feld);overflow:hidden}
.kal-tag.anders{opacity:.45}.kal-tag.heute{border:2px solid var(--akzent)}.kal-nr{font-size:12px;font-weight:700}
.kal-chip{display:block;font-size:11px;border-radius:5px;padding:1px 4px;margin-top:2px;white-space:nowrap;overflow:hidden;
text-overflow:ellipsis;text-decoration:none;color:#fff;background:var(--akzent)}.kal-chip.kal-offen{background:#b87510}
.kal-eintrag{border:1px solid var(--linie);border-left:5px solid var(--akzent);border-radius:10px;padding:10px 12px;margin:10px 0;background:var(--feld)}
.kal-eintrag.vorbei{opacity:.55}.kal-eintrag:target{box-shadow:0 0 0 3px var(--akzent)}
.kal-art{font-size:11px;border-radius:6px;padding:1px 6px;background:var(--akzent);color:#fff;vertical-align:middle}
.kal-art.kal-offen{background:#b87510}.kal-person{display:inline-flex;gap:4px;align-items:center;margin:2px 10px 2px 0}
.kal-knoepfe{display:flex;gap:8px;flex-wrap:wrap;align-items:center}.kal-haken{display:inline-flex;gap:4px;align-items:center;font-weight:400;margin:0}
.kal-leute label{display:inline-flex;gap:6px;align-items:center;margin:4px 14px 4px 0;font-weight:400}
@media(max-width:700px){.kal-tag{min-height:52px}.kal-chip{font-size:0;height:6px;padding:0}}
</style>"""


def kalender_formular(konten):
    """Nur Admins: neuen Termin anlegen."""
    esc = html.escape
    leute = "".join(f'<label><input type="checkbox" name="an" value="{esc(k["id"])}"> {avatar_html(k, 22)} '
                    f'{esc(konto_name(k))} <span class="klein">{esc(rolle_text(k.get("rolle")))}'
                    f'{" · " + esc(job_text(k)) if job_text(k) else ""}</span></label>' for k in konten_im_kalender(konten) if eingerichtet(k))
    kameras = "".join(f'<option value="{esc(kid)}">{esc(kamera_name(kam))}</option>' for kid, kam in KAMERAS.items())
    wdh = "".join(f'<option value="{w}">{T("kal.wdh_" + (w or "keine"))}</option>' for w in KALENDER_WIEDERHOLUNG)
    morgen = date.today() + timedelta(days=1)
    tg = lade_telegram()
    return f"""<details class="karte" id="neu"><summary style="cursor:pointer"><b>➕ {T("kal.neu_titel")}</b></summary>
<form method="post" action="/kalender/neu">
<label>{T("kal.titel")}</label><input type="text" name="titel" maxlength="{KALENDER_TITEL_MAX}" required placeholder="{esc(T("kal.titel_beispiel"))}">
<div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:0 14px">
<div><label>{T("kal.datum")}</label><input type="date" name="datum" value="{morgen.isoformat()}" required></div>
<div><label>{T("kal.uhrzeit")}</label><input type="time" name="uhrzeit" value="16:00" required></div>
<div><label>{T("kal.wiederholung")}</label><select name="wiederholung">{wdh}</select></div>
<div><label>{T("kal.bis_datum")}</label><input type="date" name="bis"></div></div>
<label>{T("kal.kamera")}</label><select name="kamera"><option value="">{T("kal.kamera_keine")}</option>{kameras}</select>
<label>{T("kal.text")}</label><textarea name="text" rows="2" maxlength="{KALENDER_TEXT_MAX}"></textarea>
<label>{T("kal.art")}</label>
<label style="font-weight:400"><input type="radio" name="art" value="auftrag" checked onchange="kalArt(this)"> {T("kal.art_auftrag_lang")}</label>
<label style="font-weight:400"><input type="radio" name="art" value="offen" onchange="kalArt(this)"> {T("kal.art_offen_lang")}</label>
<div id="kal-an" class="kal-leute"><label style="font-weight:700;display:block">{T("kal.an")}</label>{leute}</div>
<div id="kal-plaetze" hidden><label>{T("kal.plaetze")}</label><input type="number" name="plaetze" min="0" max="999" value="0"></div>
<p class="klein">{T("kal.tg_hinweis") if tg["an"] and tg["token"] else T("kal.tg_aus")}</p>
<p><button>📅 {T("kal.anlegen")}</button></p></form>
<script>function kalArt(r){{var o=r.value=="offen";document.getElementById("kal-an").hidden=o;document.getElementById("kal-plaetze").hidden=!o}}</script>
</details>"""


def seite_kalender(monat="", meldung="", fehler=False):
    ich = (_konto.get() or {}).get("id", "")
    admin = darf("kalender")
    m = date.fromisoformat(monat + "-01") if kalender_monat_ok(monat) else date.today()
    konten = lade_konten()
    namen = {k["id"]: k for k in konten}
    eintraege = kalender_sichtbar()
    if meldung:
        farbe = "var(--gefahr)" if fehler else "var(--plus)"
        meldung = f'<div class="karte" style="border-left:5px solid {farbe}"><b>{html.escape(meldung)}</b></div>'
    # Für mich: offene Anfragen zuerst, dann meine kommenden Termine, dann offene Einträge zum Eintragen
    jetzt = datetime.now()
    kommend = sorted(((naechster_termin(e, jetzt - timedelta(hours=2)), e) for e in eintraege if not termin_vorbei(e)),
                     key=lambda x: x[0])
    anfragen = [(z, e) for z, e in kommend if e.get("art") == "auftrag" and (e.get("an") or {}).get(ich) == "offen"]
    meine = [(z, e) for z, e in kommend if ich in teilnehmer(e)]
    offen = [(z, e) for z, e in kommend if e.get("art") == "offen" and ich not in e.get("dabei", [])]
    gezeigt = {e["id"] for _, e in anfragen + meine + offen}
    rest = [(z, e) for z, e in kommend if e["id"] not in gezeigt]
    vergangen = sorted((e for e in eintraege if termin_vorbei(e)), key=lambda e: e["start"], reverse=True)[:10]

    def block(titel, liste, leer=""):
        if not liste and not leer:
            return ""
        inhalt = "".join(eintrag_html(e, ich, namen, admin, z) for z, e in liste) or f'<p class="klein">{leer}</p>'
        return f'<div class="karte"><h3 style="margin-top:0">{titel}</h3>{inhalt}</div>'
    tg = konto_telegram(namen.get(ich, {}))
    tg_hinweis = ("" if tg["chat"] else
                  f'<p class="klein">💡 {T("kal.tg_verbinden")} <a href="/konto#telegram">{T("kal.tg_verbinden_link")}</a></p>')
    inhalt = (meldung
              + f'<div class="karte"><h2 style="margin-top:0">📅 {T("kal.seite")}{hilfe_knopf("kalender")}</h2>'
                f'<p>{T("kal.intro")}</p>{tg_hinweis}{monat_html(m, eintraege)}</div>'
              + (kalender_formular(konten) if admin else "")
              + block("🔔 " + T("kal.anfragen"), anfragen)
              + block("🗓 " + T("kal.meine"), meine, T("kal.meine_leer"))
              + block("🙋 " + T("kal.offen"), offen)
              + block("👥 " + T("kal.andere"), rest)
              + (f'<details class="karte"><summary style="cursor:pointer"><b>{T("kal.vergangen")}</b></summary>'
                 + "".join(eintrag_html(e, ich, namen, admin) for e in vergangen) + '</details>' if vergangen else "")
              + KALENDER_CSS)
    return seite(T("kal.seite"), inhalt, aktiv="kalender")


def kalender_karte():
    """Übersicht einer Kamera: die nächsten Termine (dieser Kamera oder ohne Kamera)."""
    try:
        eintraege = kalender_sichtbar()
    except Exception:
        return ""
    kam = _aktuell.get()
    jetzt = datetime.now()
    liste = sorted(((naechster_termin(e, jetzt), e) for e in eintraege
                    if (not e.get("kamera") or (kam and e.get("kamera") == kam.id)) and naechster_termin(e, jetzt)),
                   key=lambda x: x[0])[:4]
    if not liste:
        return ""
    ich = (_konto.get() or {}).get("id", "")
    zeilen = ""
    for z, e in liste:
        mark = ""
        if (e.get("an") or {}).get(ich) == "offen":
            mark = f' <span class="kal-art">{T("kal.bitte_bestaetigen")}</span>'
        elif ich in teilnehmer(e):
            mark = " ✅"
        zeilen += (f'<li><a href="/kalender#t-{html.escape(e["id"])}">{html.escape(termin_text(e, z))} – '
                   f'<b>{html.escape(e["titel"])}</b></a>{mark}</li>')
    return (f'<div class="karte"><h3 style="margin-top:0">📅 {T("kal.naechste")}</h3><ul style="margin:0;padding-left:20px">{zeilen}</ul>'
            f'<p class="klein" style="margin-bottom:0"><a href="/kalender">{T("kal.zum_kalender")}</a></p></div>'
            '<style>.kal-art{font-size:11px;border-radius:6px;padding:1px 6px;background:var(--akzent);color:#fff}</style>')


def kalender_post(handler, pfad, form):
    """POST /kalender/… – Antworten dürfen alle Konten, Anlegen und Löschen nur Admins."""
    ich = _konto.get()
    wert = lambda k: (form.get(k) or [""])[0].strip()
    if form.get("id", [""])[0] and not any(e["id"] == form["id"][0] for e in kalender_sichtbar()):
        return handler.senden(seite_kalender(meldung=T("kal.unbekannt"), fehler=True))
    if pfad == "/kalender/antwort":
        if wert("aktion") not in ("bestaetigen", "ablehnen", "eintragen", "austragen"):
            return handler.senden(T("http.ungueltig"), "text/plain; charset=utf-8", 400)
        text, fehler = kalender_antwort(ich["id"], wert("id"), wert("aktion"))
        return handler.senden(seite_kalender(meldung=text, fehler=fehler))
    if pfad == "/kalender/erinnerung":
        minuten = [int(x) for x in form.get("min", []) if x.isdigit()]
        text, fehler = kalender_erinnerung_setzen(ich["id"], wert("id"), minuten)
        return handler.senden(seite_kalender(meldung=text, fehler=fehler))
    if not darf("kalender"):
        return handler.senden(T("http.keine_rechte"), "text/plain; charset=utf-8", 403)
    if pfad == "/kalender/neu":
        try:
            e = kalender_neu(form)
        except ValueError as f:
            return handler.senden(seite_kalender(meldung=str(f), fehler=True))
        return handler.senden(seite_kalender(monat=e["start"][:7], meldung=T("kal.angelegt", titel=e["titel"])))
    if pfad == "/kalender/loeschen":
        ok = kalender_loeschen(wert("id"))
        return handler.senden(seite_kalender(meldung=T("kal.geloescht") if ok else T("kal.unbekannt"), fehler=not ok))
    return handler.senden(T("http.nicht_gefunden"), "text/plain; charset=utf-8", 404)


aufgabe_anmelden("kalender", kalender_waechter)       # startet start.py (bausteine/einhaengen.py)


# Adressen (bausteine/einhaengen.py)
route("GET", "/kalender", lambda a: seite_kalender(a.query.get("monat", "")), ALLE)
