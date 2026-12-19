# Baustein von FloraSpec: Nachrichten: wer bekommt welche Nachricht, und die Meldewege (Telegram, ntfy …), die sie zustellen.
# Kein eigenständiges Modul: floraspec.py lädt alle Bausteine der Reihe nach in einen gemeinsamen
# Namensraum (wie früher die eine große Datei). Reihenfolge und Übersicht: bausteine/README.md

# Der Kern entscheidet nur, WER eine Nachricht bekommt. WIE sie ankommt, machen Module: Sie melden sich mit
# meldeweg_anmelden() an (Telegram und ntfy: Modul „telegram“). Ohne Meldeweg bleiben Warnungen in der App und auf dem Desktop.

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


def konto_nachrichten(k):
    """Was ein Konto bekommen soll: {"arten": […], "kameras": […] oder None (= alle)}.
    Ohne Festlegung: Wer Technik-Rechte hat, bekommt alles, sonst die Pflanzen-Nachrichten."""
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
    return {"arten": [a for a in arten if a in ALLE_NACHRICHTEN], "kameras": kameras if isinstance(kameras, list) else None}


def konto_nachrichten_aendern(kid, **neu):
    """Nachrichten-Auswahl (arten, arten_stand, kameras) bzw. Telegram-Verbindung eines Kontos ändern – beides steht wie
    immer unter „telegram“ beim Konto. chat/chat_name/link werden verschlüsselt, None löscht einen Eintrag."""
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
    """Soll Konto k diese Nachricht bekommen (egal auf welchem Meldeweg)? Konten in der einfachen Ansicht bekommen
    Pflanzen-Nachrichten nicht einzeln, sondern höchstens alle 6 Stunden zusammengefasst (einfach_melden) – außer Kälte und Hitze, die eilen."""
    t = konto_nachrichten(k)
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


def nachricht_html(kamera, titel, text, nachsehen=True):
    """Fertige Nachricht (kleines HTML: nur <b>) – jeder Meldeweg macht daraus, was er braucht (siehe nachricht_klartext)."""
    e = html.escape
    symbol = "⚠️" if nachsehen else "ℹ️"
    return (f"🌱 <b>FloraSpec · {e(kamera)}</b>\n{symbol} <b>{e(titel)}</b>\n\n{e(text)}"
            + ("\n\n" + T("nachricht.nachsehen") if nachsehen else ""))


def nachricht_klartext(nachricht):
    """Nachrichten-HTML → (Titel, Text) ohne HTML."""
    zeilen = html.unescape(re.sub(r"<[^>]+>", "", nachricht)).split("\n")
    titel = zeilen[0].replace("🌱", "").strip() or "FloraSpec"
    return titel, "\n".join(zeilen[1:]).strip() or titel


# ------------------------------------------------------------------ Meldewege
NACHRICHTEN_WEGE = []          # dicts: name, senden(konten, nachricht, foto), hat(konto) → bool, herkunft


def meldeweg_anmelden(name, senden, hat, herkunft=None):
    """senden(konten, nachricht, foto) stellt die Nachricht (nachricht_html) diesen Konten zu und kehrt sofort zurück (eigener
    Faden, eigene Wiederholungen). hat(konto): Hat das Konto diesen Weg eingerichtet?"""
    NACHRICHTEN_WEGE.append({"name": str(name), "senden": senden, "hat": hat, "herkunft": _herkunft(herkunft)})


def _meldeweg(weg, was, *args):
    try:
        return weg[was](*args)
    except Exception as ex:             # noqa: BLE001 – ein kaputter Meldeweg darf die anderen nicht aufhalten
        melde(f"Modul {weg['herkunft'] or '–'}: Fehler im Meldeweg {weg['name']}: {type(ex).__name__}: {str(ex)[:200]}")
        return None


def konto_erreichbar(k):
    """Hat das Konto mindestens einen Meldeweg eingerichtet?"""
    return any(_meldeweg(w, "hat", k) for w in NACHRICHTEN_WEGE)


def nachricht_zustellen(konten, nachricht, foto=None):
    if konten:
        for w in NACHRICHTEN_WEGE:
            _meldeweg(w, "senden", list(konten), nachricht, foto)


def nachricht_verteilen(art, kamera_id, nachricht, foto=None, workspace=None):
    """Schickt die Nachricht über alle Meldewege an jedes Konto, das sie bekommen soll. kamera_id=None: betrifft keine
    bestimmte Kamera."""
    nachricht_zustellen([k for k in lade_konten() if nachricht_fuer(k, art, kamera_id, workspace)], nachricht, foto)


def nachrichten_text(t):
    """Kurz, was ein Konto bekommt: „Pflanzen (alle), Technik: Kamera weg … · Kameras: Zelt links“."""
    teile = []
    for g, arten in NACHRICHTEN.items():
        an = [a for a in arten if a in t["arten"]]
        if len(an) == len(arten):
            teile.append(T("nachricht.gruppe_alle", gruppe=T(f"nachricht.gruppe.{g}")))
        elif an:
            teile.append(T(f"nachricht.gruppe.{g}") + ": " + ", ".join(T(f"nachricht.{a}") for a in an))
    if not teile:
        return T("nachricht.nichts_gewaehlt")
    if t["kameras"] is not None:
        namen = [kamera_name(KAMERAS[i]) for i in t["kameras"] if i in KAMERAS]
        teile.append(T("nachricht.nur_kameras", kameras=", ".join(namen) or "–"))
    return " · ".join(teile)
