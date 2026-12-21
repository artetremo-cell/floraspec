# Baustein von FloraSpec: Ansicht – „einfach“ (Ampeln, wenige Einstellungen) oder „erweitert“ (alles), je Konto.
# Kein eigenständiges Modul: floraspec.py lädt alle Bausteine der Reihe nach in einen gemeinsamen
# Namensraum (wie früher die eine große Datei). Reihenfolge und Übersicht: bausteine/README.md
#
# Die einfache Ansicht ist nur eine andere DARSTELLUNG, keine andere Logik: Messung, Auswertung und Warnungen laufen
# in beiden Ansichten gleich. Umschalten geht jederzeit ohne Verlust – was in der erweiterten Ansicht eingestellt
# wurde, bleibt gespeichert und wirkt weiter, es ist in der einfachen nur unsichtbar. Formulare der einfachen Ansicht
# lesen nur ihre sichtbaren Abschnitte (abschnitte_sichtbar), versteckte Werte werden nie überschrieben.
# Im Code und in den Texten heißt es „Ansicht“, nicht „Modus“ (modus = frei/pflanzen einer Kamera).
#
# Wer was sieht:
#   - Gespeichert im Konto ("ansicht": "einfach" | "erweitert").
#   - Konten von vor der Einführung (ohne Angabe) behalten die erweiterte Ansicht; neue Konten (auch der erste Chef
#     einer neuen Installation) starten mit der einfachen.
#   - Gäste (Rolle ohne Recht außer „angemeldet bleiben“ – nur ansehen) sehen immer die einfache und können nicht
#     umschalten.
# Welche Themen nur in der erweiterten Ansicht erscheinen, steht in NUR_ERWEITERT – eine Tabelle für Einstellungs-
# Zentrale, Menü, Suche und das Lesen der Formulare (Zuordnung aller Einstellungen: Inventur, Dezember 2026).
ANSICHTEN = ("einfach", "erweitert")
ANSICHT_NEU = "einfach"             # neue Konten
ANSICHT_ALT = "erweitert"           # Konten ohne Angabe (von vor der Einführung)
_ansicht_zwang = contextvars.ContextVar("ansicht_zwang", default=None)   # z. B. Suche: Index der erweiterten Ansicht
_seite_pfad = contextvars.ContextVar("seite_pfad", default="")          # Adresse der laufenden GET-Anfrage

NUR_ERWEITERT = set({      # Kern-Module tragen ihre Themen selbst ein
    # 📷 Kamera
    "frei", "fotos", "bild", "livebild", "puffer", "aufbewahrung", "firmware", "tauschen", "modus", "geraetestatus",
    # 🌱 Grow
    "erkennung", "profile",
    # 🌡 Sensoren
    "sensornamen", "boden", "abgleich",
    # ⚠ Warnungen (Grenzwerte je Kamera), Zusatzfunktionen
    "warnungen", "speicher",
    # 🔌 Geräte
    # 🖌 Aussehen, 🛠 Wartung
    "hintergrund", "protokoll", "dienst", "werksreset",
})
# Abschnitte aus formular() → Thema der Einstellungs-Zentrale (sonst gleich)
ABSCHNITT_THEMA = {"belichtung": "bild"}
# Seiten, die nur zu erweiterten Themen gehören: In der einfachen Ansicht fehlen sie in Menü und Suche (per Adresse
# bleiben sie erreichbar – die Ansicht ist keine Rechte-Frage)
SEITEN_ERWEITERT = ("/schaerfe", "/substrat", "/profile", "/tracker_einrichten", "/geraete", "/display", "/steckdosen",
                    "/smarthome", "/kamera_verwalten", "/aenderungen")


def ist_gast(k=None):
    """Gast = Konto, dessen Rolle nichts darf außer ansehen (kein Recht außer „angemeldet bleiben“)."""
    k = _konto.get() if k is None else k
    if not k or ist_chef(k):
        return False
    return not (rechte_von(k) - {"angemeldet_bleiben"})


def konto_ansicht(k=None):
    """"einfach" oder "erweitert" für das (angemeldete) Konto."""
    zwang = _ansicht_zwang.get()
    if zwang:
        return zwang
    k = _konto.get() if k is None else k
    if not k:
        return ANSICHT_ALT
    if ist_gast(k):
        return "einfach"
    a = k.get("ansicht")
    return a if a in ANSICHTEN else ANSICHT_ALT


def ansicht_einfach(k=None):
    return konto_ansicht(k) == "einfach"


# Themen und Formular-Abschnitte, die es nur mit dem Modul „kamera“ gibt („erkennung“: dazu die Blatterkennung)
KAMERA_THEMEN = {"fotos", "bild", "livebild", "puffer", "aufbewahrung", "firmware", "tauschen", "erkennung"}
THEMA_MODUL = {"erkennung": "blatt"}        # sonst: kamera


def _thema_da(th):
    return th not in KAMERA_THEMEN or (modul_an("kamera") and modul_an(THEMA_MODUL.get(th, "kamera")))


def abschnitte_da(abschnitte):
    """Formular-Abschnitte ohne die der Module „kamera“/„blatt“, wenn sie aus sind (gespeicherte Werte bleiben)."""
    return tuple(a for a in abschnitte if _thema_da(ABSCHNITT_THEMA.get(a, a)))


def thema_sichtbar(th, k=None):
    if not _thema_da(th):
        return False
    return th not in NUR_ERWEITERT or not ansicht_einfach(k)


def abschnitte_sichtbar(abschnitte):
    """Nur die Formular-Abschnitte, die das Konto gerade sieht – die anderen liest FloraSpec beim Speichern nicht
    (fehlende Felder würden sonst als „aus“ oder leer gelten)."""
    return tuple(a for a in abschnitte if thema_sichtbar(ABSCHNITT_THEMA.get(a, a)))


def seite_sichtbar(pfad):
    """Für Menü/Suche: gehört die Seite (ohne /k/<id>) nur zur erweiterten Ansicht?"""
    return not ansicht_einfach() or not any(pfad == s or pfad.startswith(s + "?") for s in SEITEN_ERWEITERT)


def ansicht_setzen(kid, ansicht):
    if ansicht not in ANSICHTEN:
        raise ValueError(T("ansicht.unbekannt"))

    def setzen(e):
        if ist_gast(e):
            raise ValueError(T("ansicht.gast"))
        e["ansicht"] = ansicht
    konto_aendern(kid, setzen)


def ansicht_schalter(weiter="/", gross=False):
    """Umschalter einfach/erweitert (Konto-Menü, Einstellungen). Beim Wechsel nach „einfach“ der Hinweis, dass nichts
    verloren geht. Gäste: nur ein Satz, warum es keinen Schalter gibt."""
    e = html.escape
    if ist_gast():
        return f'<span class="klein">{T("ansicht.gast")}</span>'
    jetzt = konto_ansicht()
    knoepfe = ""
    for a in ANSICHTEN:
        an = a == jetzt
        frage = (f' data-frage="{e(T("ansicht.hinweis_einfach"))}"'
                 if a == "einfach" and not an else "")
        knoepfe += (f'<button name="ansicht" value="{a}"{" disabled" if an else ""} aria-pressed="{"true" if an else "false"}"'
                    f'{" class=an" if an else ""}{frage}>{T("ansicht." + a)}</button>')
    return (f'<form method="post" action="/konto/ansicht" class="ansicht-schalter{" gross" if gross else ""}">'
            f'<input type="hidden" name="weiter" value="{e(weiter)}">{knoepfe}</form>')


def ansicht_karte():
    """Gut sichtbar in den Einstellungen (Startseite und Thema Darstellung)."""
    return (f'<div class="karte" id="ansicht"><h3 style="margin-top:0">👁 {T("ansicht.titel")}{hilfe_knopf("ansicht")}</h3>'
            f'<p class="klein" style="margin-top:0">{T("ansicht.text")}</p>{ansicht_schalter("/system", gross=True)}'
            f'<p class="klein">{T("ansicht.bleibt")}</p></div>')


def ansicht_versteckt_hinweis(weiter):
    """„Gibt's in der erweiterten Ansicht → umschalten?“ – für Suche und alte Sprungmarken."""
    e = html.escape
    return (f'<form method="post" action="/konto/ansicht" class="karte ansicht-versteckt" id="ansicht-versteckt" hidden>'
            f'<input type="hidden" name="weiter" value="{e(weiter)}"><input type="hidden" name="ansicht" value="erweitert">'
            f'<b>🔧 {T("ansicht.versteckt")}</b> <button>{T("ansicht.umschalten")}</button></form>')


ANSICHT_CSS = """
.ansicht-schalter{display:inline-flex;gap:0;margin:0;border:1px solid var(--linie);border-radius:999px;overflow:hidden;flex:none}
.ansicht-schalter button{border-radius:0;margin:0;background:transparent;color:var(--text);padding:5px 12px;font-size:14px;border:0}
.ansicht-schalter button.an{background:var(--akzent);color:#fff;opacity:1;cursor:default;font-weight:600}
.ansicht-schalter.gross button{padding:9px 18px;font-size:16px}
.ansicht-versteckt{display:flex;gap:12px;align-items:center;flex-wrap:wrap;border:2px dashed var(--akzent)}
.ansicht-versteckt[hidden]{display:none} #suche-liste small.erweitert{color:var(--akzent);font-weight:600}
"""
