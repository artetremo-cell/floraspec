# Kern-Modul „telegram“ von FloraSpec: ntfy – zweiter Meldeweg ohne Konto bei einem Dienst.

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
    titel, text = nachricht_klartext(nachricht_html("FloraSpec", T("ntfy.test_titel"), T("ntfy.test_text"), False))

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
    titel, text = nachricht_klartext(nachricht)
    for url in adressen:
        threading.Thread(target=contextvars.copy_context().run, args=(ntfy_mit_wiederholung, url, titel, text),
                         daemon=True).start()


meldeweg_anmelden("ntfy", lambda konten, nachricht, foto=None: ntfy_verteilen(konten, nachricht), lambda k: bool(konto_ntfy(k)))
