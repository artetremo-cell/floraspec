# Baustein von FloraSpec: Zertifikat eintragen (keine Browser-Warnung mehr).
# Kein eigenständiges Modul: floraspec.py lädt alle Bausteine der Reihe nach in einen gemeinsamen
# Namensraum (wie früher die eine große Datei). Reihenfolge und Übersicht: bausteine/README.md

# FloraSpec hat eine eigene kleine Zertifizierungsstelle (bausteine/tls.py). Wer sie einmal auf einem Gerät als
# vertrauenswürdig einträgt, sieht dort keine Zertifikatswarnung mehr – auch nicht, wenn FloraSpec sein
# Server-Zertifikat erneuert. Öffentliche Stellen (Let's Encrypt usw.) stellen für Heimnetz-Namen wie
# <rechner>.local oder 192.168.… keine Zertifikate aus; das ist der übliche Weg für Geräte im Heimnetz.
# Die Zertifizierungsstelle darf nur für diesen Rechner und private Adressen unterschreiben (Name Constraints).

ZERT_GERAETE = ("windows", "mac", "firefox", "chrome_linux", "android", "iphone")


def ca_name():
    return f"FloraSpec ({socket.gethostname()})"


def fingerabdruck_lang(fp):
    return ":".join(fp[i:i + 2] for i in range(0, len(fp), 2)).upper()


def zertifikat_eintragen_lokal():
    """FloraSpecs Zertifizierungsstelle auf DIESEM Rechner eintragen. Gibt (ok, Text) zurück.
    Windows: Speicher des angemeldeten Benutzers (Windows fragt selbst noch einmal nach) – gilt für Edge und Chrome.
    Linux: NSS-Datenbanken von Chrome/Chromium und Firefox (braucht certutil aus libnss3-tools)."""
    ca = ca_dateien()
    if not ca:
        return False, T("zert.keine_ca")
    pfad = str(ca[0])
    if os.name == "nt":
        r = subprocess.run(["certutil", "-user", "-addstore", "Root", pfad], capture_output=True, timeout=600,
                           **OHNE_FENSTER)
        if r.returncode == 0:
            melde("FloraSpecs Zertifizierungsstelle in Windows eingetragen (Benutzer)")
            return True, T("zert.lokal_ok_windows")
        return False, T("zert.lokal_abgelehnt")
    if sys.platform == "darwin":
        return False, T("zert.lokal_mac")
    certutil = shutil.which("certutil")
    if not certutil:
        return False, T("zert.lokal_kein_certutil")
    home = Path.home()
    ziele = [home / ".pki" / "nssdb"]
    for basis in (home / ".mozilla" / "firefox", home / "snap" / "firefox" / "common" / ".mozilla" / "firefox"):
        if basis.is_dir():
            ziele += [p for p in basis.iterdir() if (p / "cert9.db").exists()]
    n = 0
    for d in ziele:
        try:
            if not (d / "cert9.db").exists():
                d.mkdir(parents=True, exist_ok=True)
                subprocess.run([certutil, "-d", f"sql:{d}", "-N", "--empty-password"], check=True,
                               capture_output=True, timeout=60)
            subprocess.run([certutil, "-d", f"sql:{d}", "-D", "-n", ca_name()], capture_output=True, timeout=60)
            subprocess.run([certutil, "-d", f"sql:{d}", "-A", "-t", "C,,", "-n", ca_name(), "-i", pfad],
                           check=True, capture_output=True, timeout=60)
            n += 1
        except (OSError, subprocess.SubprocessError):
            continue
    if not n:
        return False, T("zert.lokal_fehler")
    melde(f"FloraSpecs Zertifizierungsstelle in {n} Browser-Speicher(n) eingetragen")
    return True, T("zert.lokal_ok_linux", n=n)


def zertifikat_cli():
    """floraspec.py --zertifikat-eintragen (Startmenü / Installer unter Windows)."""
    ok, text = zertifikat_eintragen_lokal()
    text = html.unescape(re.sub(r"<[^>]+>", "", text))
    print(text)
    if os.name == "nt" and sys.stdout is None:      # pythonw (Startmenü): sonst sähe man gar nichts
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, text, "FloraSpec", 0x40 if ok else 0x30)
    sys.exit(0 if ok else 1)


def zertifikat_karte():
    """Kurzer Verweis (Konto-Seite, System → Zugriff im WLAN)."""
    return (f'<div class="karte" id="zertifikat"><h3 style="margin-top:0">🔏 {T("zert.titel")}</h3>'
            f'<p>{T("zert.karte_text")}</p><p><a href="/zertifikat"><button type="button">🔏 {T("zert.zur_seite")}'
            f'</button></a></p></div>')


def seite_zertifikat(meldung="", fehler=False, angemeldet=False, lokal=False):
    e = html.escape
    fp = ca_fingerabdruck()
    if meldung:
        farbe = "var(--gefahr)" if fehler else "var(--plus)"
        meldung = f'<p style="border-left:4px solid {farbe};padding:6px 10px;background:var(--bg)"><b>{meldung}</b></p>'
    if not fp:
        inhalt = f'<div class="karte"><h2 style="margin-top:0">🔏 {T("zert.titel")}</h2>{meldung}<p>{T("zert.keine_ca")}</p></div>'
        return seite(T("zert.titel"), inhalt, oeffentlich=not angemeldet, aktiv="konto")
    hier = ""
    if lokal and angemeldet:
        hier = (f'<h3>💻 {T("zert.hier_titel")}</h3><p>{T("zert.hier_text")}</p>'
                f'<form method="post" action="/zertifikat/eintragen"><button>💻 {T("zert.hier_knopf")}</button></form>')
    geraete = "".join(f'<details style="margin:8px 0"><summary style="cursor:pointer"><b>{T(f"zert.g.{g}")}</b></summary>'
                      f'<p>{T(f"zert.g.{g}_text", name=e(ca_name()))}</p></details>' for g in ZERT_GERAETE)
    inhalt = f"""<div class="karte" style="max-width:760px;margin:20px auto">
<h2 style="margin-top:0">🔏 {T("zert.titel")}</h2>{meldung}
<p>{T("zert.text")}</p>
<p class="klein">{T("zert.sicher")}</p>
<p><a href="/floraspec-ca.crt" download="floraspec-ca.crt"><button type="button">⬇ {T("zert.laden")}</button></a></p>
<p class="klein">{T("zert.fingerabdruck", name=e(ca_name()))}<br>
<code style="word-break:break-all;user-select:all">{fingerabdruck_lang(fp)}</code></p>
<p class="klein">{T("zert.vergleichen")}</p>
{hier}<h3>{T("zert.geraete_titel")}</h3>{geraete}
<p class="klein">{T("zert.entfernen")}</p>
<p><a href="/">← {T("zert.zurueck")}</a></p></div>"""
    return seite(T("zert.titel"), inhalt, oeffentlich=not angemeldet, aktiv="konto")
