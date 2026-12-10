# Baustein von FloraSpec: Steckbrief: Profilbild und Aufgabe (Jobbeschreibung) je Konto.
# Kein eigenständiges Modul: floraspec.py lädt alle Bausteine der Reihe nach in einen gemeinsamen
# Namensraum (wie früher die eine große Datei). Reihenfolge und Übersicht: bausteine/README.md

# Bild: quadratisch auf 256 px zugeschnitten und ohne Metadaten neu gespeichert (DATEN/profilbilder/p-xxxxxxxx.jpg),
# nur nach Anmeldung abrufbar. Aufgabe: kurzer Text, verschlüsselt gespeichert wie Name und Bezeichnung.
PROFILBILD_ORDNER = DATEN / "profilbilder"
PROFILBILD_PIXEL = 256
JOB_MAX = 120


def profilbild_name(k):
    n = (k or {}).get("bild") or ""
    return n if re.fullmatch(r"p-[0-9a-f]{12}\.jpg", n) and (PROFILBILD_ORDNER / n).is_file() else ""


def job_text(k):
    return entschluesseln((k or {}).get("job")) or ""


def avatar_html(k, groesse=32):
    """Rundes Profilbild, sonst Anfangsbuchstabe auf farbigem Kreis (Farbe fest je Konto)."""
    e = html.escape
    bild = profilbild_name(k)
    stil = f"width:{groesse}px;height:{groesse}px"
    if bild:
        return f'<img class="avatar" src="/profilbild/{bild}" alt="" style="{stil}">'
    name = konto_name(k or {})
    farbe = pflanzen_farbe(int(hashlib.sha256((k or {}).get("id", "").encode()).hexdigest(), 16) % 12)
    return (f'<span class="avatar" style="{stil};background:{farbe};font-size:{groesse * 0.5:.0f}px">'
            f'{e(name[:1].upper() or "?")}</span>')


AVATAR_CSS = (".avatar{display:inline-flex;align-items:center;justify-content:center;border-radius:50%;object-fit:cover;"
              "color:#fff;font-weight:700;vertical-align:middle;flex:none;box-shadow:0 0 0 2px var(--karte)}"
              ".steckbrief{display:flex;gap:16px;align-items:center;flex-wrap:wrap}")


def profilbild_speichern(kid, daten):
    if len(daten) > HINTERGRUND_MAX_MB * 1024 * 1024:
        raise ValueError(T("hg.zu_gross", mb=HINTERGRUND_MAX_MB))
    try:
        bild = Image.open(io.BytesIO(daten))
        if bild.width * bild.height > 60_000_000:
            raise ValueError
        # erst verkleinern (kürzere Seite auf 2 × 256 px, JPEG schon beim Dekodieren), dann drehen und zuschneiden:
        # in voller Größe kosteten Drehen und Umwandeln je eine weitere Kopie (60 MP: fast 700 MB für ein Profilbild)
        f = min(bild.size) / (PROFILBILD_PIXEL * 2)
        if f > 1:
            klein = (max(1, int(bild.width / f)), max(1, int(bild.height / f)))
            bild.draft("RGB", klein)
            bild.thumbnail(klein, Image.LANCZOS)
        bild = ImageOps.exif_transpose(bild).convert("RGB")
        bild = ImageOps.fit(bild, (PROFILBILD_PIXEL, PROFILBILD_PIXEL), Image.LANCZOS)
    except Exception:
        raise ValueError(T("hg.kein_bild")) from None
    PROFILBILD_ORDNER.mkdir(parents=True, exist_ok=True)
    name = f"p-{secrets.token_hex(6)}.jpg"
    tmp = PROFILBILD_ORDNER / f".{name}.tmp"
    bild.save(tmp, "JPEG", quality=85, optimize=True)
    ersetzen(tmp, PROFILBILD_ORDNER / name)
    alt = []
    konto_aendern(kid, lambda e: (alt.append(e.get("bild")), e.update(bild=name)))
    profilbild_weg(alt[0] if alt else "")


def profilbild_weg(name):
    if name and re.fullmatch(r"p-[0-9a-f]{12}\.jpg", name):
        (PROFILBILD_ORDNER / name).unlink(missing_ok=True)


def job_setzen(kid, text):
    text = " ".join((text or "").split())[:JOB_MAX]
    konto_aendern(kid, lambda e: e.update(job=verschluesseln(text)) if text else e.pop("job", None))


def steckbrief_karte(meldung="", fehler=False):
    """Eigenes Konto: Profilbild und Aufgabe (z. B. „Gießdienst Raum 2“, „Vorstand“)."""
    k = _konto.get() or {}
    e = html.escape
    if meldung:
        farbe = "var(--gefahr)" if fehler else "var(--plus)"
        meldung = f'<p style="border-left:4px solid {farbe};padding:6px 10px;background:var(--bg)"><b>{e(meldung)}</b></p>'
    weg = (f' <button name="aktion" value="bild_weg" class="gefahr" formnovalidate>{T("steckbrief.bild_weg")}</button>'
           if profilbild_name(k) else "")
    return f"""<div class="karte" id="steckbrief"><h3 style="margin-top:0">🪪 {T("steckbrief.titel")}</h3>{meldung}
<div class="steckbrief">{avatar_html(k, 72)}<div><b>{e(konto_name(k))}</b> · {e(rolle_text(k.get("rolle")))}<br>
<span class="klein">{e(job_text(k)) or T("steckbrief.kein_job")}</span></div></div>
<form method="post" action="/konto/steckbrief#steckbrief" enctype="multipart/form-data">
<label>{T("steckbrief.bild")}</label><input type="file" name="bild" accept="image/jpeg,image/png,image/webp,image/gif">
<div class="klein">{T("steckbrief.bild_hilfe")}</div>
<label>{T("steckbrief.job")}</label><input type="text" name="job" maxlength="{JOB_MAX}" value="{e(job_text(k))}"
 placeholder="{e(T("steckbrief.job_beispiel"))}">
<p><button name="aktion" value="speichern">{T("knopf.speichern")}</button>{weg}</p></form></div>"""


def steckbrief_post(form, dateien):
    """→ (Meldung, Fehler?)"""
    ich = _konto.get()
    wert = lambda k: (form.get(k) or [""])[0]
    if wert("aktion") == "bild_weg":
        alt = []
        konto_aendern(ich["id"], lambda e: (alt.append(e.pop("bild", "")),))
        profilbild_weg(alt[0] if alt else "")
        return T("steckbrief.bild_geloescht"), False
    if dateien and dateien[0][1]:
        profilbild_speichern(ich["id"], dateien[0][1])
    job_setzen(ich["id"], wert("job"))
    return T("steckbrief.gespeichert"), False
