# Baustein von FloraSpec: Messwert-Speicher und Ereignisse je Workspace (SQLite, modularer Umbau Schritt 6).
# Kein eigenständiges Modul: floraspec.py lädt alle Bausteine der Reihe nach in einen gemeinsamen
# Namensraum (wie früher die eine große Datei). Reihenfolge und Übersicht: bausteine/README.md
#
# Ein Modul liefert Werte, alle anderen lesen sie, ohne das liefernde Modul zu kennen. Reihe = Größe + Quelle +
# Workspace (+ Pflanze); Werte = (Reihe, Zeit, Wert). Zu welchem Durchgang ein Wert gehört, ergibt sich aus der Zeit.
# Die alten Bausteine klima/boden führen ihre JSON-Dateien weiter (bis Schritt 8); jedes Schreiben dort spiegelt den
# Stand hierher (messwerte_spiegeln) – diese Reihen sind also jederzeit aus den Dateien wiederherstellbar.

import sqlite3
from contextlib import closing as _schliessend

MESSWERTE_DB = DATEN / "messwerte.db"
EREIGNISSE_DB = DATEN / "ereignisse.db"
GROESSEN = {                                # id → (Einheit, Nachkommastellen); Name: Text groesse.<id>
    "temp": ("°C", 1), "rlf": ("%", 0), "boden": ("%", 0), "boden_roh": ("mV", 0), "vpd": ("kPa", 2),
    "co2": ("ppm", 0), "licht": ("lx", 0),
}
GROESSEN_FEST = tuple(GROESSEN)
EREIGNISSE_MAX = 20000                      # je Workspace
_db_bereit = set()
_db_sperre = threading.Lock()
_DB_AUFBAU = {
    "messwerte.db": """
CREATE TABLE IF NOT EXISTS reihen(id INTEGER PRIMARY KEY, workspace TEXT NOT NULL, groesse TEXT NOT NULL,
  quelle TEXT NOT NULL, pflanze TEXT NOT NULL DEFAULT '', name TEXT NOT NULL DEFAULT '',
  UNIQUE(workspace, groesse, quelle, pflanze));
CREATE TABLE IF NOT EXISTS werte(reihe INTEGER NOT NULL REFERENCES reihen(id) ON DELETE CASCADE, zeit INTEGER NOT NULL,
  wert REAL NOT NULL, fest INTEGER NOT NULL DEFAULT 1, PRIMARY KEY(reihe, zeit)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS merker(name TEXT PRIMARY KEY);
""",
    "ereignisse.db": """
CREATE TABLE IF NOT EXISTS ereignisse(id INTEGER PRIMARY KEY, zeit INTEGER NOT NULL, workspace TEXT NOT NULL,
  modul TEXT NOT NULL DEFAULT '', art TEXT NOT NULL, text TEXT NOT NULL, konto TEXT NOT NULL DEFAULT '');
CREATE INDEX IF NOT EXISTS ereignisse_ws ON ereignisse(workspace, zeit);
"""}


def _db(pfad):
    """Verbindung je Aufruf (kurz offen: Sicherung, Werksreset und Windows kommen jederzeit an die Datei)."""
    DATEN.mkdir(parents=True, exist_ok=True)
    neu = not pfad.exists()
    if neu and os.name != "nt":
        os.close(os.open(pfad, os.O_CREAT | os.O_WRONLY, 0o600))
    v = sqlite3.connect(pfad, timeout=8)
    try:
        v.execute("PRAGMA foreign_keys=ON")
        with _db_sperre:
            if neu or str(pfad) not in _db_bereit:
                v.executescript(_DB_AUFBAU[pfad.name])
                _db_bereit.add(str(pfad))
    except BaseException:
        v.close()
        raise
    return v


def _db_kaputt(pfad, fehler):
    """Beschädigte Datei beiseitelegen (wie json_lesen) – FloraSpec misst mit einer neuen weiter."""
    ziel = freier_name(pfad.with_name(pfad.name + ".kaputt"))
    try:
        pfad.replace(ziel)
    except OSError:
        pass
    _db_bereit.discard(str(pfad))
    melde(f"WARNUNG: {pfad.name} war beschädigt ({fehler}) – beiseitegelegt als {ziel.name}, FloraSpec legt sie neu an")


def _mit_db(pfad, fn):
    """fn(verbindung) in einer Transaktion. Beschädigte Datei → beiseite, einmal neu versuchen."""
    for versuch in (1, 2):
        try:
            with _schliessend(_db(pfad)) as v, v:
                return fn(v)
        except sqlite3.OperationalError:
            raise                               # gesperrt, Platte voll …: Datei ist nicht kaputt
        except sqlite3.DatabaseError as e:
            if versuch == 2 or isinstance(e, (sqlite3.IntegrityError, sqlite3.ProgrammingError, sqlite3.DataError)):
                raise
            _db_kaputt(pfad, e)


def _db_nebenbei(was, pfad, fn):
    """Wie _mit_db, aber ein Fehler (Platte voll, gesperrt) hält Abschließen, Löschen und Umhängen nie auf: Er wird
    gemerkt, und der nächste Start baut den Speicher aus den Dateien neu auf (messwerte_uebernehmen)."""
    try:
        return _mit_db(pfad, fn)
    except (sqlite3.Error, OSError) as e:
        melde(f"Messwert-Speicher: {was} nicht gelungen ({type(e).__name__}: {str(e)[:150]}) – wird beim nächsten Start nachgeholt")
        try:
            (DATEN / "messwerte.nachholen").touch()
        except OSError:
            pass


def _sekunden(zeit):
    if zeit is None:
        return int(time.time())
    if isinstance(zeit, str):
        zeit = datetime.fromisoformat(zeit)
    return int(zeit.timestamp()) if isinstance(zeit, datetime) else int(zeit)


def groesse_anmelden(gid, einheit, nachkomma=1):
    if not re.fullmatch(r"[a-z][a-z0-9_]{0,40}", gid):
        raise ValueError(f"ungültige Größe {gid!r}")
    GROESSEN[gid] = (str(einheit)[:12], max(0, min(4, int(nachkomma))))


def groesse_text(gid, wert):
    einheit, stellen = GROESSEN.get(gid, ("", 1))
    return f"{zahl_text(wert, stellen)} {einheit}".strip()


def groesse_name(gid):
    return T("groesse." + gid) if gid in GROESSEN else re.sub(r"^m_[a-z0-9]+_", "", gid)    # Modul gerade aus


# ------------------------------------------------------------------ Werte schreiben
def _reihe(v, wid, groesse, quelle, pflanze, name):
    v.execute("INSERT INTO reihen(workspace, groesse, quelle, pflanze, name) VALUES(?,?,?,?,?) "
              "ON CONFLICT(workspace, groesse, quelle, pflanze) DO UPDATE SET name=excluded.name WHERE excluded.name<>''",
              (wid, groesse, quelle, pflanze, name))
    return v.execute("SELECT id FROM reihen WHERE workspace=? AND groesse=? AND quelle=? AND pflanze=?",
                     (wid, groesse, quelle, pflanze)).fetchone()[0]


def messwert_eintragen(wid, groesse, wert, quelle, pflanze="", name="", zeit=None):
    """Ein Wert eines Moduls/Geräts. Gleiche Reihe und Sekunde: der neue Wert gilt."""
    if groesse not in GROESSEN:
        raise ValueError(f"unbekannte Größe {groesse!r} – erst anmelden")
    wert = float(wert)
    if not math.isfinite(wert):
        raise ValueError("Messwert ist keine Zahl")
    if not lade_workspace(wid):
        raise ValueError(T("ws.unbekannt"))
    s = _sekunden(zeit)
    _mit_db(MESSWERTE_DB, lambda v: v.execute(
        "INSERT OR REPLACE INTO werte(reihe, zeit, wert) VALUES(?,?,?)",
        (_reihe(v, wid, groesse, str(quelle)[:80], str(pflanze or "")[:40], str(name)[:60]), s, wert)))
    ausloesen("messwert.neu", workspace=wid, groesse=groesse, wert=wert, quelle=quelle, pflanze=pflanze or "", zeit=s)


def messwerte_spiegeln(wid, quelle, zeilen):
    """Werte des laufenden Durchgangs einer Quelle (fest=0) durch zeilen = [(groesse, pflanze, name, zeit, wert)]
    ersetzen. Abgeschlossene Durchgänge (fest=1) bleiben stehen."""
    soll, namen = {}, {}
    for g, p, n, z, w in zeilen:
        try:
            z, w = _sekunden(z), float(w)
        except (TypeError, ValueError, OverflowError):
            continue                            # unbrauchbarer Eintrag (z. B. temp: null) hält die übrigen nicht auf
        if math.isfinite(w):
            soll[(g, p, z)] = w
            namen[(g, p)] = n or namen.get((g, p), "")

    def lauf(v):                                # nur den Unterschied schreiben (SD-Karte, lange Durchgänge)
        ids = {gp: _reihe(v, wid, *gp[:1], quelle, gp[1], n) for gp, n in namen.items()}
        ist = {(r, z): w for r, z, w in v.execute(
            "SELECT reihe, zeit, wert FROM werte WHERE fest=0 AND reihe IN (SELECT id FROM reihen WHERE quelle=?)", (quelle,))}
        neu = {(ids[(g, p)], z): w for (g, p, z), w in soll.items()}
        v.executemany("DELETE FROM werte WHERE reihe=? AND zeit=?", [k for k in ist if k not in neu])
        v.executemany("INSERT OR REPLACE INTO werte(reihe, zeit, wert, fest) VALUES(?,?,?,0)",
                      [(*k, w) for k, w in neu.items() if ist.get(k) != w])
    _mit_db(MESSWERTE_DB, lauf)


def _spiegel_zeilen(art, liste, cfg):
    """JSON-Einträge von klima/boden → Zeilen für messwerte_spiegeln."""
    pflanzen = cfg.get("pflanzen") or []
    pid = lambda nr: (pflanzen[nr - 1].get("id") or "") if isinstance(nr, int) and 1 <= nr <= len(pflanzen) else ""
    if art == "klima":
        je = {}
        for x in liste:
            q = x.get("quelle") or "manuell"
            s = x.get("sensor") or ""
            name = (klima_eintrag_name(cfg, x) if q == "kamera" else "") or ""
            je.setdefault(f"{q}:{s}" if s else q, []).extend(
                (g, pid(x.get("pflanze")), name, x.get("zeit") or "", x.get(g)) for g in ("temp", "rlf"))
        return je
    zeilen = []
    for x in liste:
        p, name = pid(cfg.get("boden_sensor_pflanze")), cfg.get("boden_sensor_name") or ""
        if not isinstance(x.get("mv"), (int, float)):
            continue
        zeilen.append(("boden_roh", p, name, x.get("zeit") or "", x["mv"]))
        prozent = boden_prozent(cfg, x["mv"])
        if prozent is not None:
            zeilen.append(("boden", p, name, x.get("zeit") or "", prozent))
    return {"": zeilen}


def spiegel_aktualisieren(art, liste):
    """Nach jedem Schreiben von klima.json/boden.json der aktuellen Kamera. Ein Fehler hier darf das Messen nie stören."""
    kam = P()
    try:
        cfg = lade_config()
        wid = cfg.get("workspace")
        if not wid:
            return
        teile = _spiegel_zeilen(art, liste, cfg)
        praefix = f"{kam.id}:{art}"
        bekannt = _mit_db(MESSWERTE_DB, lambda v: [q for (q,) in v.execute("SELECT DISTINCT quelle FROM reihen")])
        quellen = {q for q in bekannt if q == praefix or q.startswith(praefix + ":")} | {
            f"{praefix}:{t}" if t else praefix for t in teile}
        for q in quellen:
            messwerte_spiegeln(wid, q, teile.get(q[len(praefix) + 1:], []))
    except Exception as e:                      # noqa: BLE001 – Datei ist geschrieben, der Spiegel holt beim nächsten Mal auf
        melde(f"Messwert-Speicher: {art} von {kam.id} nicht übernommen ({type(e).__name__}: {str(e)[:150]})")


def spiegel_abschliessen(kid):
    """Durchgang beendet: gespiegelte Werte sind ab jetzt Geschichte und werden nicht mehr ersetzt."""
    _db_nebenbei("Abschließen", MESSWERTE_DB, lambda v: v.execute(
        "UPDATE werte SET fest=1 WHERE fest=0 AND reihe IN (SELECT id FROM reihen WHERE quelle LIKE ? OR quelle LIKE ?)",
        (f"{kid}:klima%", f"{kid}:boden%")))


def messwerte_stilllegen(kid):
    """Kamera gelöscht: Ihre Werte bleiben als Geschichte im Workspace, aber unter eigenem Namen – die nächste Kamera
    kann dieselbe Nummer bekommen."""
    spiegel_abschliessen(kid)
    _db_nebenbei("Stilllegen", MESSWERTE_DB, lambda v: v.execute(
        "UPDATE reihen SET quelle=? || quelle WHERE quelle LIKE ? OR quelle LIKE ?",
        (f"weg-{secrets.token_hex(3)}-", f"{kid}:klima%", f"{kid}:boden%")))


def messwerte_archiv_loeschen(kid, ordner):
    """Grow endgültig löschen: seine gespiegelten Werte (Zeitraum seiner Dateien) gehen mit."""
    zeiten = []
    for x in lade_klima(ordner) + lade_boden(ordner):
        try:
            zeiten.append(_sekunden(x["zeit"]))
        except (KeyError, TypeError, ValueError, OverflowError):
            pass
    if zeiten:
        _db_nebenbei("Löschen", MESSWERTE_DB, lambda v: v.execute(
            "DELETE FROM werte WHERE fest=1 AND zeit BETWEEN ? AND ? AND reihe IN (SELECT id FROM reihen WHERE quelle LIKE ? OR quelle LIKE ?)",
            (min(zeiten), max(zeiten), f"{kid}:klima%", f"{kid}:boden%")))


def messwerte_uebernehmen():
    """Beim Start: Werte, die noch nicht im Speicher sind (Datenumzug, Speicher neu angelegt) – laufende und
    abgeschlossene Durchgänge aller Kameras. Danach nur noch der laufende Stand."""
    try:
        erstes_mal = not _mit_db(MESSWERTE_DB, lambda v: v.execute("SELECT 1 FROM merker WHERE name='archiv'").fetchone())
        merkzettel = DATEN / "messwerte.nachholen"
        if merkzettel.exists():                 # beim letzten Mal ging etwas schief: Kamera-Werte neu aus den Dateien
            da = [w["id"] for w in lade_workspaces()]
            fehlt = f"workspace NOT IN ({','.join('?' * len(da))})"

            def leeren(v):
                for kid in KAMERAS:
                    v.execute("DELETE FROM reihen WHERE quelle LIKE ? OR quelle LIKE ?", (f"{kid}:klima%", f"{kid}:boden%"))
                v.execute(f"DELETE FROM reihen WHERE {fehlt}", da)
            _mit_db(MESSWERTE_DB, leeren)
            _mit_db(EREIGNISSE_DB, lambda v: v.execute(f"DELETE FROM ereignisse WHERE {fehlt}", da))
            erstes_mal = True
        for kam in list(KAMERAS.values()):
            def innen():
                cfg = lade_config()
                wid = cfg.get("workspace")
                if not wid:
                    return
                if erstes_mal and P().grows.is_dir():
                    for d in sorted(x for x in P().grows.iterdir() if x.is_dir()):
                        alt = dict(STANDARD, **json_lesen(d / "grow.json", {}))
                        marke = hashlib.sha256(d.name.encode()).hexdigest()[:8]     # alte Pflanzen hatten keine id
                        alt["pflanzen"] = [{"id": f"alt-{marke}-{i}", **p} for i, p in enumerate(alt.get("pflanzen") or [], 1)
                                           if isinstance(p, dict)]
                        for art, liste in (("klima", lade_klima(d)), ("boden", lade_boden(d))):
                            for t, zeilen in _spiegel_zeilen(art, liste, alt).items():
                                messwerte_spiegeln(wid, f"{P().id}:{art}" + (f":{t}" if t else ""), zeilen)
                        spiegel_abschliessen(P().id)
                for art, liste in (("klima", lade_klima()), ("boden", lade_boden())):
                    spiegel_aktualisieren(art, liste)
            mit_kamera(kam, innen)
        _mit_db(MESSWERTE_DB, lambda v: v.execute("INSERT OR REPLACE INTO merker VALUES('archiv')"))
        merkzettel.unlink(missing_ok=True)
    except Exception as e:                      # noqa: BLE001
        melde(f"Messwert-Speicher: Übernahme nicht fertig ({type(e).__name__}: {str(e)[:150]}) – nächster Versuch beim Neustart")


def messwerte_umhaengen(kids, wid):
    """Kamera gehört jetzt zu einem anderen Workspace: ihre Reihen ziehen mit um."""
    def lauf(v):
        for kid in kids:
            for rid, g, q, p in v.execute("SELECT id, groesse, quelle, pflanze FROM reihen WHERE (quelle LIKE ? OR quelle LIKE ?) "
                                          "AND workspace<>?", (f"{kid}:klima%", f"{kid}:boden%", wid)).fetchall():
                ziel = v.execute("SELECT id FROM reihen WHERE workspace=? AND groesse=? AND quelle=? AND pflanze=?",
                                 (wid, g, q, p)).fetchone()
                if ziel:
                    v.execute("UPDATE OR REPLACE werte SET reihe=? WHERE reihe=?", (ziel[0], rid))
                    v.execute("DELETE FROM reihen WHERE id=?", (rid,))
                else:
                    v.execute("UPDATE reihen SET workspace=? WHERE id=?", (wid, rid))
    _db_nebenbei("Umhängen", MESSWERTE_DB, lauf)


def ereignisse_umhaengen(alt, neu):
    _db_nebenbei("Umhängen", EREIGNISSE_DB, lambda v: v.execute("UPDATE ereignisse SET workspace=? WHERE workspace=?", (neu, alt)))


def messwerte_workspace_loeschen(wid):
    _db_nebenbei("Löschen", MESSWERTE_DB, lambda v: v.execute("DELETE FROM reihen WHERE workspace=?", (wid,)))
    _db_nebenbei("Löschen", EREIGNISSE_DB, lambda v: v.execute("DELETE FROM ereignisse WHERE workspace=?", (wid,)))


# ------------------------------------------------------------------ Werte lesen
def messreihen(wid):
    """Alle Reihen eines Workspace mit letztem Wert, neueste zuerst: [{id, groesse, quelle, pflanze, name, zeit, wert}]"""
    if not workspace_erlaubt(wid):
        return []
    zeilen = _mit_db(MESSWERTE_DB, lambda v: v.execute(
        "SELECT r.id, r.groesse, r.quelle, r.pflanze, r.name, w.zeit, w.wert FROM reihen r JOIN werte w ON w.reihe=r.id AND "
        "w.zeit=(SELECT MAX(zeit) FROM werte WHERE reihe=r.id) WHERE r.workspace=? ORDER BY w.zeit DESC, r.id", (wid,)).fetchall())
    return [dict(zip(("id", "groesse", "quelle", "pflanze", "name", "zeit", "wert"), z)) for z in zeilen]


def hauptreihe(wid, groesse, reihen=None):
    """„Die Temperatur von Zelt links“: vom Nutzer festgelegt, sonst die erste Reihe ohne Pflanze, sonst die erste."""
    reihen = [r for r in (messreihen(wid) if reihen is None else reihen) if r["groesse"] == groesse]
    if not reihen:
        return None
    wahl = ((lade_workspace(wid) or {}).get("haupt") or {}).get(groesse)
    return next((r for r in reihen if r["id"] == wahl), None) or min(reihen, key=lambda r: (bool(r["pflanze"]), r["id"]))


def messwert_aktuell(wid, groesse, hoechstens_min=None):
    """Letzter Wert der Hauptreihe: {"wert", "zeit", …} oder None (auch wenn er älter als hoechstens_min ist)."""
    r = hauptreihe(wid, groesse)
    if not r or hoechstens_min is not None and time.time() - r["zeit"] > hoechstens_min * 60:
        return None
    return r


def messwert_verlauf(reihe, von=None, bis=None, mittel_s=0):
    """[(zeit, wert)] einer Reihe; mittel_s=3600 → Mittel je Stunde."""
    von, bis = _sekunden(von) if von is not None else 0, _sekunden(bis)
    if mittel_s:
        s = int(mittel_s)
        return _mit_db(MESSWERTE_DB, lambda v: v.execute(
            "SELECT (zeit/?)*?, AVG(wert) FROM werte WHERE reihe=? AND zeit BETWEEN ? AND ? GROUP BY zeit/? ORDER BY 1",
            (s, s, reihe, von, bis, s)).fetchall())
    return _mit_db(MESSWERTE_DB, lambda v: v.execute(
        "SELECT zeit, wert FROM werte WHERE reihe=? AND zeit BETWEEN ? AND ? ORDER BY zeit", (reihe, von, bis)).fetchall())


# ------------------------------------------------------------------ Ereignisse (Zeitleiste)
def ereignis_eintragen(wid, art, text, modul="", zeit=None):
    """Eintrag in der Zeitleiste eines Workspace (Klartext)."""
    k = _konto.get()

    def lauf(v):
        v.execute("INSERT INTO ereignisse(zeit, workspace, modul, art, text, konto) VALUES(?,?,?,?,?,?)",
                  (_sekunden(zeit), wid, modul, str(art)[:40], str(text)[:500], (k or {}).get("id", "")))
        v.execute("DELETE FROM ereignisse WHERE workspace=? AND id<=(SELECT MAX(id) FROM ereignisse WHERE workspace=?)-? AND id NOT IN "
                  "(SELECT id FROM ereignisse WHERE workspace=? ORDER BY id DESC LIMIT ?)",
                  (wid, wid, EREIGNISSE_MAX, wid, EREIGNISSE_MAX))
    try:
        _mit_db(EREIGNISSE_DB, lauf)
    except sqlite3.Error as e:
        melde(f"Ereignis nicht gespeichert ({e}): {text}")


def zeitleiste(wid, anzahl=50, modul=None):
    """Neueste zuerst: gespeicherte Ereignisse + Warnungen und Tagebuch der Kameras dieses Workspace."""
    if not workspace_erlaubt(wid):
        return []
    sql, werte = "SELECT zeit, modul, art, text FROM ereignisse WHERE workspace=?", [wid]
    if modul is not None:
        sql, werte = sql + " AND modul=?", werte + [modul]
    erg = [dict(zip(("zeit", "modul", "art", "text"), z)) for z in _mit_db(
        EREIGNISSE_DB, lambda v: v.execute(sql + " ORDER BY zeit DESC, id DESC LIMIT ?", (*werte, anzahl)).fetchall())]
    if modul is None:
        for kid in (lade_workspace(wid) or {}).get("kameras", []):
            kam = KAMERAS.get(kid)
            if not kam:
                continue
            for w in mit_kamera(kam, lade_warnungen)["liste"][-anzahl:]:
                erg.append({"zeit": _sekunden(w["zeit"]), "modul": "", "art": "warnung", "text": warnung_texte(w)[0], "kamera": kid})
            for t in mit_kamera(kam, lade_tagebuch)[-anzahl:]:
                if t.get("zeit"):
                    erg.append({"zeit": _sekunden(t["zeit"]), "modul": "", "art": "tagebuch",
                                "text": str(t.get("text") or "")[:200], "kamera": kid})
    return sorted(erg, key=lambda x: -x["zeit"])[:anzahl]
