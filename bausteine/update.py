# Baustein von FloraSpec: Update (nur auf Knopfdruck) und Sicherung.
# Kein eigenständiges Modul: floraspec.py lädt alle Bausteine der Reihe nach in einen gemeinsamen
# Namensraum (wie früher die eine große Datei). Reihenfolge und Übersicht: bausteine/README.md

# FloraSpec sucht nie von selbst nach Updates und installiert nie von selbst etwas. Auf Knopfdruck fragt es GitHub
# nach dem neuesten Release – und zwar über die feste Nummer des echten Repositorys (bleibt auch bei Umbenennung
# gleich, ein Nachbau hätte eine andere). Heruntergeladen wird nur per HTTPS mit geprüftem Zertifikat von GitHub
# selbst (auch Weiterleitungen nur zu GitHub-Adressen), der Installer muss die SHA-256-Prüfsumme haben, die
# GitHub für genau diese Datei nennt, ein Git-Stand muss denselben Commit ergeben, den GitHub für das Release-Tag
# meldet. Vorher kann (und sollte) man eine Sicherung machen.
REPO_ID = 1482433931                      # GitHub-Nummer von artetremo-cell/floraspec (unveränderlich)
REPO_NAME = "artetremo-cell/floraspec"
# Erlaubt sind nur diese Paare aus Name und GitHub-Nummer des Besitzers: Konto artetremo-cell und die Organisation
# floraspec-app (geplanter Umzug – so findet der Update-Knopf auch danach noch nach Hause).
REPO_ERLAUBT = {(REPO_NAME, 286244923), ("artetremo-cell/planty-healthcare", 286244923),   # ALT_PLANTY: alter Name
                ("floraspec-app/floraspec", 370893325)}
GITHUB_API = "https://api.github.com"
UPDATE_HOSTS = {"api.github.com", "github.com", "codeload.github.com", "objects.githubusercontent.com",
                "release-assets.githubusercontent.com"}
UPDATE_HOCHLADER = {"github-actions[bot]", "artetremo-cell"}   # wer Installer an Releases hängen darf
INSTALLER_NAME = re.compile(r"(?:FloraSpec|Planty-healthcare)-Setup-\d+\.\d+\.\d+(?:-[0-9A-Za-z.]+)?\.exe")
UPDATE_ORDNER = DATENORT / "update"
SICHERUNG_ORDNER = DATENORT / "sicherungen"
UPDATE = {"laeuft": False, "schritt": "", "prozent": 0, "fehler": "", "info": None, "fertig": False}
update_sperre = threading.Lock()


class _NurGithub(urllib.request.HTTPRedirectHandler):
    """Weiterleitungen nur per HTTPS und nur zu GitHub – sonst Abbruch."""
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        ziel = urllib.parse.urlparse(newurl)
        if ziel.scheme != "https" or ziel.hostname not in UPDATE_HOSTS:
            raise ValueError(T("upd.fremde_adresse", adresse=ziel.hostname or newurl[:80]))
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def github_holen(url, accept="application/vnd.github+json", ziel=None, max_bytes=5_000_000, fortschritt=None):
    """GET bei GitHub. Ohne ziel: Antwort als bytes; mit ziel (Datei): (Größe, SHA-256)."""
    teile = urllib.parse.urlparse(url)
    if teile.scheme != "https" or teile.hostname not in UPDATE_HOSTS:
        raise ValueError(T("upd.fremde_adresse", adresse=teile.hostname or url[:80]))
    oeffner = urllib.request.build_opener(_NurGithub(), urllib.request.HTTPSHandler(
        context=ssl.create_default_context()))
    anfrage = urllib.request.Request(url, headers={"User-Agent": f"floraspec ({REPO_URL})",
                                                   "Accept": accept, "X-GitHub-Api-Version": "2022-11-28"})
    try:
        with oeffner.open(anfrage, timeout=30) as r:
            if ziel is None:
                daten = r.read(max_bytes + 1)
                if len(daten) > max_bytes:
                    raise ValueError(T("upd.zu_gross"))
                return daten
            gesamt = int(r.headers.get("Content-Length") or 0)
            h, n = hashlib.sha256(), 0
            with open(ziel, "wb") as f:
                while True:
                    stueck = r.read(1 << 16)
                    if not stueck:
                        break
                    n += len(stueck)
                    if n > max_bytes:
                        raise ValueError(T("upd.zu_gross"))
                    h.update(stueck)
                    f.write(stueck)
                    if fortschritt and gesamt:
                        fortschritt(n * 100 // gesamt)
                f.flush()
                os.fsync(f.fileno())
            return n, h.hexdigest()
    except urllib.error.HTTPError as e:
        if e.code in (403, 429):
            raise ValueError(T("upd.zu_oft")) from None
        raise ValueError(T("upd.netz", grund=f"HTTP {e.code}")) from None
    except (urllib.error.URLError, OSError) as e:
        raise ValueError(T("upd.netz", grund=getattr(e, "reason", e))) from None


def github_json(pfad):
    try:
        return json.loads(github_holen(GITHUB_API + pfad))
    except json.JSONDecodeError:
        raise ValueError(T("upd.antwort_kaputt")) from None


def version_teile(text):
    """"v1.2.3-beta.4" → vergleichbares Tupel (Vorabversionen vor der fertigen), None wenn keine Version."""
    m = re.fullmatch(r"v?(\d+)\.(\d+)\.(\d+)(?:-([0-9A-Za-z.]+))?", (text or "").strip())
    if not m:
        return None
    vorab = m.group(4)
    if vorab is None:
        rest = (1,)
    else:
        rest = (0,) + tuple((0, int(x), "") if x.isdigit() else (1, 0, x) for x in vorab.split("."))
    return (int(m.group(1)), int(m.group(2)), int(m.group(3))) + rest


def installationsart():
    """"windows" (Installer), "git" (Git-Klon, z. B. Linux/Raspberry Pi) oder "ordner" (kein Update per Knopf)."""
    if os.name == "nt" and isinstance(INSTALLIERT, dict):
        return "windows"
    if (BASIS / ".git").exists() and shutil.which("git"):
        return "git"
    return "ordner"


def git(*args, timeout=60):
    umgebung = dict(os.environ, GIT_TERMINAL_PROMPT="0", LC_ALL="C")
    r = subprocess.run(["git", "-C", str(BASIS), *args], capture_output=True, text=True, timeout=timeout,
                       env=umgebung, **OHNE_FENSTER)
    return r.returncode, r.stdout.strip(), r.stderr.strip()


def repo_pruefen():
    """Fragt GitHub über die feste Repository-Nummer und prüft Name und Besitzer – sonst ValueError."""
    repo = github_json(f"/repositories/{REPO_ID}")
    if repo.get("id") != REPO_ID or (repo.get("full_name"), (repo.get("owner") or {}).get("id")) not in REPO_ERLAUBT:
        raise ValueError(T("upd.falsches_repo", name=str(repo.get("full_name"))[:80]))
    return repo


def update_suchen():
    """Sucht (nur auf Knopfdruck) das neueste Release. Ergebnis → UPDATE["info"], ValueError bei Problemen."""
    art = installationsart()
    if art == "ordner":
        raise ValueError(re.sub(r"<[^>]+>", "", T("upd.art_ordner")) + " " + REPO_URL + "/releases")
    repo_pruefen()
    releases = [r for r in github_json(f"/repositories/{REPO_ID}/releases?per_page=30")
                if isinstance(r, dict) and not r.get("draft") and version_teile(r.get("tag_name"))]
    if not releases:
        raise ValueError(T("upd.keine_releases"))
    neu = max(releases, key=lambda r: version_teile(r["tag_name"]))
    info = {"tag": neu["tag_name"], "name": str(neu.get("name") or neu["tag_name"])[:120],
            "notizen": str(neu.get("body") or "")[:4000], "vorab": bool(neu.get("prerelease")),
            "datum": str(neu.get("published_at") or "")[:10], "art": art, "neuer": False, "hinweis": "",
            "gesucht": datetime.now().strftime("%H:%M")}
    if art == "windows":
        jetzt = version_teile(INSTALLIERT.get("version"))
        info["neuer"] = jetzt is None or version_teile(neu["tag_name"]) > jetzt
        datei = next((a for a in neu.get("assets") or [] if INSTALLER_NAME.fullmatch(str(a.get("name")))), None)
        if info["neuer"]:
            if not datei:
                raise ValueError(T("upd.kein_installer", tag=neu["tag_name"]))
            digest = str(datei.get("digest") or "")
            if not re.fullmatch(r"sha256:[0-9a-f]{64}", digest):
                raise ValueError(T("upd.keine_pruefsumme"))
            if (datei.get("uploader") or {}).get("login") not in UPDATE_HOCHLADER:
                raise ValueError(T("upd.fremder_hochlader"))
            info.update(datei=datei["name"], groesse=int(datei.get("size") or 0), sha256=digest[7:],
                        url=f"{GITHUB_API}/repositories/{REPO_ID}/releases/assets/{int(datei['id'])}")
    else:
        code, kopf, _ = git("rev-parse", "HEAD")
        if code:
            raise ValueError(T("upd.git_fehler", text="rev-parse"))
        vergleich = None
        try:
            vergleich = github_json(f"/repositories/{REPO_ID}/compare/{kopf}...{urllib.parse.quote(neu['tag_name'])}")
        except ValueError:
            pass                                    # Commit gibt es auf GitHub nicht (eigene Änderungen)
        status = (vergleich or {}).get("status")
        info["neuer"] = status == "ahead"
        if status in ("behind", "identical"):
            info["hinweis"] = T("upd.git_aktuell")
        elif status != "ahead":
            info["hinweis"] = T("upd.git_eigene")
        if info["neuer"]:
            info["commit"] = github_json(f"/repositories/{REPO_ID}/commits/"
                                         f"{urllib.parse.quote(neu['tag_name'])}").get("sha", "")
            if not re.fullmatch(r"[0-9a-f]{40}", info["commit"]):
                raise ValueError(T("upd.antwort_kaputt"))
            unsauber = git("status", "--porcelain", "--untracked-files=no")[1]
            if unsauber:
                info["neuer"] = False
                info["hinweis"] = T("upd.git_geaendert")
    info["firmware"] = release_firmware(neu["tag_name"])
    with update_sperre:
        UPDATE.update(info=info, fehler="")
    return info


def release_firmware(tag):
    """Version der Kamera-Firmware, die ein Release mitbringt ("" = unbekannt) – für den Hinweis auf der Update-Seite."""
    try:
        roh = github_json(f"/repositories/{REPO_ID}/contents/firmware/bin/esp32s3-cam/firmware.json"
                          f"?ref={urllib.parse.quote(tag)}")
        fw = str(json.loads(base64.b64decode(str(roh.get("content") or ""))).get("version") or "")
    except (ValueError, TypeError, AttributeError, binascii.Error):
        return ""
    return fw if re.fullmatch(r"(?:floraspec|planty)-\d+", fw) else ""


def release_firmware_hinweis(info):
    """Hinweis, wenn das Update neue Firmware für Kameras (und daran angeschlossene Sensoren) mitbringt."""
    neu = info.get("firmware") or ""
    if not firmware_nr(neu) or firmware_nr(neu) <= firmware_nr(firmware_mitgeliefert()):
        return ""
    betroffen = [name for _, name, fw in kameras_firmware() if firmware_nr(fw) and firmware_nr(neu) > firmware_nr(fw)]
    liste = ", ".join(html.escape(n) for n in betroffen) or T("kfw.keine_betroffen")
    return f'<p>📷 <b>{T("kfw.release", version=html.escape(neu))}</b><br>{T("kfw.release_kameras", kameras=liste)}</p>'



def sicherung_teile(komplett=False):
    """[(Pfad im ZIP, Datei)] für eine Sicherung des Datenordners: Einstellungen, Zugang, Schlüssel, Messwerte,
    Tagebuch, Grows … – ohne Messbilder (fotos/), außer komplett. Sitzungen und Laufzeitdateien bleiben weg."""
    weg = {"floraspec.pid", "planty.pid", "sitzungen.json"}  # ALT_PLANTY
    teile = [("config.json", CONFIG)] if CONFIG.is_file() else []
    if DATEN.is_dir():
        for f in sorted(DATEN.rglob("*")):
            rel = f.relative_to(DATEN)
            if (not f.is_file() or f.name in weg or f.suffix == ".tmp" or f.name.endswith((".kaputt", ".db-journal"))
                    or (not komplett and "fotos" in rel.parts[:-1])):
                continue
            teile.append(((Path("daten") / rel).as_posix(), f))
    return teile


def sicherung_quelle(datei):
    """Datei fürs ZIP. Datenbanken (.db) als in sich stimmige Kopie (bytes): mitten in einem Schreibvorgang wäre die
    rohe Datei unbrauchbar. Geht das nicht, kommt die Datei, wie sie ist."""
    if not isinstance(datei, Path) or datei.suffix != ".db":
        return datei
    try:
        with tempfile.TemporaryDirectory() as tmp:
            kopie = Path(tmp) / datei.name
            with _schliessend(sqlite3.connect(datei, timeout=20)) as q, _schliessend(sqlite3.connect(kopie)) as z:
                q.backup(z)
            return kopie.read_bytes()
    except (sqlite3.Error, OSError):
        return datei


def sicherung_name(komplett=False):
    v = re.sub(r"[^0-9A-Za-z.-]+", "_", floraspec_version().split(" ")[0]) or "unbekannt"
    return f"floraspec-sicherung-{datetime.now():%Y-%m-%d_%H-%M}-{v}{'-komplett' if komplett else ''}.zip"


_sicherung_sperre = threading.Lock()


def sicherung_anlegen():
    """Sicherung (ohne Messbilder) in <Datenordner>/sicherungen/ – vor einem Update. Gibt den Pfad zurück."""
    with _sicherung_sperre:
        return _sicherung_schreiben()


def _sicherung_schreiben():
    SICHERUNG_ORDNER.mkdir(mode=0o700, parents=True, exist_ok=True)
    name = SICHERUNG_ORDNER / sicherung_name()
    ziel, n = name, 2
    while ziel.exists():                    # zwei in derselben Minute: die ältere nicht überschreiben
        ziel, n = name.with_name(f"{name.stem}-{n}.zip"), n + 1
    tmp = ziel.with_suffix(".tmp")
    tmp.touch(mode=0o600)                   # nur für den eigenen Benutzer lesbar (Schlüssel und Passwörter drin)
    os.chmod(tmp, 0o600)
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED, allowZip64=True) as z:
        for pfad, datei in sicherung_teile():
            try:
                quelle = sicherung_quelle(datei)
                z.writestr(pfad, quelle) if isinstance(quelle, bytes) else z.write(quelle, pfad)
            except FileNotFoundError:
                pass
    with open(tmp, "rb+") as f:
        os.fsync(f.fileno())
    os.replace(tmp, ziel)
    return ziel


def update_schritt(schritt, prozent=0):
    with update_sperre:
        UPDATE.update(schritt=schritt, prozent=prozent)


def update_starten(form, ip):
    """POST /update/installieren: Passwort prüfen und das Update im Hintergrund ausführen."""
    login_bestaetigen(ip, form.get("login_passwort", [""])[0])
    with update_sperre:
        info = UPDATE["info"]
        if UPDATE["laeuft"]:
            raise ValueError(T("upd.laeuft_schon"))
        if not info or not info.get("neuer") or info.get("tag") != form.get("tag", [""])[0]:
            raise ValueError(T("upd.erst_suchen"))
        UPDATE.update(laeuft=True, fehler="", schritt="", prozent=0, fertig=False)
    sichern = "sichern" in form
    melde(f"Update auf {info['tag']} gestartet von {ip}{' (mit Sicherung)' if sichern else ''}")
    threading.Thread(target=update_ausfuehren, args=(dict(info), sichern), daemon=True, name="update").start()


def update_ausfuehren(info, sichern):
    try:
        if sichern:
            update_schritt(T("upd.schritt_sichern"))
            melde(f"Sicherung vor dem Update: {sicherung_anlegen()}")
        # Noch einmal frisch prüfen – zwischen Suchen und Installieren könnte sich etwas geändert haben
        update_schritt(T("upd.schritt_pruefen"))
        repo_pruefen()
        if info["art"] == "windows":
            UPDATE_ORDNER.mkdir(parents=True, exist_ok=True)
            ziel = UPDATE_ORDNER / info["datei"]
            update_schritt(T("upd.schritt_laden"))
            n, sha = github_holen(info["url"], accept="application/octet-stream", ziel=ziel,
                                  max_bytes=300_000_000, fortschritt=lambda p: update_schritt(T("upd.schritt_laden"), p))
            if not hmac.compare_digest(sha, info["sha256"]) or (info["groesse"] and n != info["groesse"]):
                ziel.unlink(missing_ok=True)
                raise ValueError(T("upd.pruefsumme_falsch"))
            melde(f"Update {info['tag']}: Installer geladen, SHA-256 stimmt mit GitHub überein ({sha[:16]}…)")
            update_schritt(T("upd.schritt_installieren"), 100)
            with update_sperre:
                UPDATE["fertig"] = True
            time.sleep(2)                           # Antwortseite noch ausliefern
            for k in KAMERAS.values():
                k.foto_sperre.acquire(timeout=60)
            sprache = SPRACHE["code"] if SPRACHE["code"] in ("de", "en") else "en"
            # /SILENT: Fortschrittsfenster, keine Fragen; der Installer beendet FloraSpec und startet es danach neu
            subprocess.Popen([str(ziel), "/SILENT", "/SUPPRESSMSGBOXES", "/NORESTART", f"/LANG={sprache}",
                              "/FLORASPECNEUSTART=1"],
                             creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP,
                             stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             close_fds=True)
            os._exit(0)
        # Git: genau den Commit holen, den GitHub für das Tag meldet, nur vorspulen (nie etwas überschreiben)
        update_schritt(T("upd.schritt_laden"))
        if git("status", "--porcelain", "--untracked-files=no")[1]:
            raise ValueError(T("upd.git_geaendert"))
        code, _, fehler = git("fetch", "--no-tags", f"{REPO_URL}.git", f"refs/tags/{info['tag']}", timeout=300)
        if code:
            raise ValueError(T("upd.git_fehler", text=fehler[-300:]))
        geholt = git("rev-parse", "FETCH_HEAD^{commit}")[1]
        if not hmac.compare_digest(geholt, info["commit"]):
            raise ValueError(T("upd.pruefsumme_falsch"))
        if git("merge-base", "--is-ancestor", "HEAD", geholt)[0]:
            raise ValueError(T("upd.git_eigene"))
        update_schritt(T("upd.schritt_installieren"), 100)
        code, _, fehler = git("merge", "--ff-only", geholt)
        if code:
            raise ValueError(T("upd.git_fehler", text=fehler[-300:]))
        melde(f"Update auf {info['tag']} installiert (Commit {geholt[:12]}, von GitHub bestätigt) – Neustart")
        with update_sperre:
            UPDATE["fertig"] = True
        time.sleep(2)
        for k in KAMERAS.values():
            k.foto_sperre.acquire(timeout=60)
        neu_ausfuehren()
    except Exception as e:
        melde(f"Update fehlgeschlagen: {e}")
        with update_sperre:
            UPDATE.update(laeuft=False, fehler=str(e), schritt="", prozent=0, fertig=False)


def update_aufraeumen():
    """Beim Start: heruntergeladene Installer früherer Updates entfernen (nur FloraSpecs eigene Dateien)."""
    if UPDATE_ORDNER.is_dir():
        for f in UPDATE_ORDNER.iterdir():
            if f.is_file() and INSTALLER_NAME.fullmatch(f.name):
                f.unlink(missing_ok=True)


def update_status():
    with update_sperre:
        z = dict(UPDATE)
    text = T("upd.fertig_neustart") if z["fertig"] else z["schritt"] + (f" {z['prozent']} %" if z["prozent"] else "")
    return json.dumps({"laeuft": z["laeuft"], "text": text})


def seite_update(meldung="", fehler=False):
    e = html.escape
    art = installationsart()
    with update_sperre:
        zustand = dict(UPDATE)
    info = zustand["info"]
    version = floraspec_version() or T("fb.version_unbekannt")
    art_text = {"windows": T("upd.art_windows"), "git": T("upd.art_git")}.get(art, "–")
    meldung = (f'<p class="{"minus" if fehler else ""}"><b>{e(meldung)}</b></p>' if meldung else "")
    if zustand["fehler"]:
        meldung += f'<p class="minus"><b>{T("upd.fehlgeschlagen", fehler=e(zustand["fehler"]))}</b></p>'
    # Sicherung
    groesse_klein = groesse_alles = 0
    for pfad, f in sicherung_teile(True):
        try:
            n = f.stat().st_size
        except OSError:
            continue
        groesse_alles += n
        if "fotos" not in Path(pfad).parts[1:-1]:
            groesse_klein += n
    # ALT_PLANTY: auch Sicherungen von vor der Umbenennung (planty-sicherung-…), nach Datum im Namen sortiert
    vorhandene = (sorted([*SICHERUNG_ORDNER.glob("floraspec-sicherung-*.zip"), *SICHERUNG_ORDNER.glob("planty-sicherung-*.zip")],
                         key=lambda f: f.name.split("sicherung-", 1)[1]) if SICHERUNG_ORDNER.is_dir() else [])
    sicherung = f"""<div class="karte"><h3 style="margin-top:0">💾 {T("upd.sicherung_titel")}</h3>
<p>{T("upd.sicherung_text")}</p>
<form method="post" action="/sicherung.zip" autocomplete="off">
<label>{T("usb.login_passwort")}</label><input type="password" name="login_passwort" autocomplete="current-password" required>
<p><button name="komplett" value="0">⬇ {T("upd.sicherung_klein", groesse=platz_text(groesse_klein))}</button>
<button name="komplett" value="1">⬇ {T("upd.sicherung_komplett", groesse=platz_text(groesse_alles))}</button></p></form>
<p class="klein">{T("upd.sicherung_inhalt")}</p>
<p class="klein">🔒 {T("upd.sicherung_geheim")}</p>
<p class="klein">{T("upd.wiederherstellen", ordner=e(str(DATENORT)))}</p>
{f'<p class="klein">{T("upd.lokale_sicherungen", n=len(vorhandene), ordner=e(str(SICHERUNG_ORDNER)))}</p>' if vorhandene else ""}</div>"""
    # Update
    if zustand["laeuft"]:
        prozent = f" {zustand['prozent']} %" if zustand["prozent"] else ""
        text = T("upd.fertig_neustart") if zustand["fertig"] else e(zustand["schritt"]) + prozent
        # FloraSpec startet gleich neu: so lange nachfragen, bis das neue FloraSpec antwortet (kein Fehlerbild im Browser)
        teil = (f'<p><b id="upd-stand">⏳ {text}</b></p><p class="klein">{T("upd.nicht_schliessen")}</p>'
                + SKRIPT + 'setInterval(function(){fetch("/update/status",{cache:"no-store"}).then(function(r){'
                'return r.json()}).then(function(d){if(!d.laeuft)location.href="/update";'
                'else document.getElementById("upd-stand").textContent="⏳ "+d.text}).catch(function(){})},2000)</script>')
    elif art == "ordner":
        teil = f'<p>{T("upd.art_ordner")}</p><p><a href="{REPO_URL}/releases" target="_blank" rel="noopener">{REPO_URL}/releases</a></p>'
    else:
        teil = f"""<form method="post" action="/update/suchen"><button>🔍 {T("upd.suchen")}</button></form>
<p class="klein">{T("upd.nie_automatisch")}</p>"""
        if info:
            kopf = (f'<p><b>{T("upd.neueste", tag=e(info["tag"]), datum=e(info["datum"]))}</b>'
                    f'{" · " + T("upd.beta") if info["vorab"] else ""} <span class="klein">({T("upd.gesucht", zeit=e(info["gesucht"]))})</span></p>')
            notizen = (f'<details><summary>{T("upd.notizen")}</summary><pre style="white-space:pre-wrap">'
                       f'{e(info["notizen"])}</pre></details>' if info["notizen"] else "")
            if info["neuer"]:
                pruef = (T("upd.geprueft_windows", datei=e(info["datei"]), groesse=platz_text(info["groesse"]),
                           sha=e(info["sha256"])) if info["art"] == "windows"
                         else T("upd.geprueft_git", commit=e(info["commit"][:12])))
                teil += f"""{kopf}{notizen}
{release_firmware_hinweis(info)}
<p class="klein">✅ {T("upd.echt", repo=e(REPO_NAME), nummer=REPO_ID)}<br>{pruef}</p>
<form method="post" action="/update/installieren" autocomplete="off"
 data-frage="{e(T("upd.frage", tag=info["tag"]))}">
<input type="hidden" name="tag" value="{e(info["tag"])}">
<label><input type="checkbox" name="sichern" checked> {T("upd.vorher_sichern", ordner=e(str(SICHERUNG_ORDNER)))}</label>
<p class="klein">{T("upd.ablauf_windows") if info["art"] == "windows" else T("upd.ablauf_git")}</p>
<label>{T("usb.login_passwort")}</label><input type="password" name="login_passwort" autocomplete="current-password" required>
<p><button>⬆ {T("upd.installieren", tag=e(info["tag"]))}</button></p></form>"""
            else:
                teil += kopf + f'<p>✅ {info["hinweis"] or T("upd.aktuell")}</p>' + notizen
    inhalt = f"""<div class="karte"><h3 style="margin-top:0">⬆ {T("upd.titel")}{hilfe_knopf("update")}</h3>{meldung}
<p>{T("upd.installiert", version=e(version), art=art_text)}</p>
<p class="klein">💡 {T("upd.erst_sichern")}</p>{teil}</div>
{sicherung}"""
    return seite(T("upd.titel"), inhalt, hinweise=False)


# Adressen (bausteine/einhaengen.py)
route("GET", "/update", lambda a: seite_update(), "system")
route("GET", "/update/status", lambda a: (update_status(), "application/json; charset=utf-8"), "system")
