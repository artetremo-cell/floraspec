#!/usr/bin/env python3
"""Test der strengen Content-Security-Policy: Skripte laufen nur mit dem Einmal-Code der jeweiligen Antwort.

    python3 tests/csp_test.py

Durchsucht den Quelltext nach Stellen, die der Browser blockieren würde (onclick="…", <script> ohne Code), prüft, dass jede
Klick-Funktion angemeldet ist, und ruft Handler.senden() direkt auf. Dazu: Foto, das beim Auswerten gelöscht wird.
"""
import io
import json
import os
import re
import sys
import tempfile
from pathlib import Path

WURZEL = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(WURZEL))
os.environ["FLORASPEC_DATEN"] = tempfile.mkdtemp(prefix="floraspec-csp-")
os.environ["FLORASPEC_BILDER"] = os.environ["FLORASPEC_DATEN"] + "/bilder"

import modulquelle  # noqa: E402
modulquelle.bereitstellen(os.environ["FLORASPEC_DATEN"])
import floraspec as fs  # noqa: E402

fehler = 0


def ok(bedingung, text):
    global fehler
    fehler += not bedingung
    print(("✅ " if bedingung else "❌ ") + text)


# Quelltext des Kerns + aller Module (die meisten liegen seit 1.13 im Katalog-Repo, siehe modulquelle.py)
ORTE = [(WURZEL / o, o) for o in ("bausteine", "module", "beispiele", "sprachen")] + [(modulquelle.QUELLE, "katalog")]
quellen = {f: f.read_text(encoding="utf-8") for wurzel, _ in ORTE
           for f in wurzel.rglob("*") if f.suffix in (".py", ".json") and f.name != "signatur.json"}
code = {}
for f, text in quellen.items():      # Kommentarzeilen und die Erklärungen in Docstrings dürfen <script> erwähnen
    code[f] = "\n".join(z for z in text.split("\n") if not z.lstrip().startswith("#"))

ERLAUBT = {("bausteine/oberflaeche.py", "<script>"), ("bausteine/grundlagen.py", "onclick="), ("bausteine/module.py", "<script>"),
           ("bausteine/module.py", "onclick="), ("bausteine/module.py", "<style>")}       # nur in Docstrings
funde = []
for f, text in code.items():
    rel = next(f"{name}/{f.relative_to(w).as_posix()}" for w, name in ORTE if f.is_relative_to(w))
    for m in re.finditer(r"""<(?:script|style)>|\bon[a-z]{3,}=(?=\\?["'{])|javascript:""", text):
        wort = m.group(0).lstrip(" \n\"'\\")
        if (rel, wort) not in ERLAUBT:
            funde.append(f"{rel}:{text[:m.start()].count(chr(10)) + 1} {wort}")
ok(not funde, f"keine Skripte ohne Einmal-Code und kein onclick & Co. im Quelltext {funde[:8]}")

benutzt, gemeldet = set(), set()
for f, text in code.items():
    benutzt |= set(re.findall(r"""bei_ereignis\("(?:click|change|input|submit)", "(\w+)\"""", text))
    benutzt |= set(re.findall(r"""data-(?:click|change|input|submit)=\\?"(\w+)\\?\"""", text))
    for m in re.finditer(r"aktion\(\{", text):
        tiefe, i = 0, m.end() - 1           # bis zur passenden Klammer
        while i < len(text):
            tiefe += {"{": 1, "}": -1}.get(text[i], 0)
            i += 1
            if not tiefe:
                break
        gemeldet |= set(re.findall(r"[{,\s](\w+):", text[m.end() - 1:i]))
benutzt |= {"standortGewaehlt", "lichtartGewaehlt"}      # über eine Variable (einstellungen.py)
ok(len(benutzt) > 40 and not benutzt - gemeldet, f"alle {len(benutzt)} Klick-Funktionen sind angemeldet {sorted(benutzt - gemeldet)}")


class Attrappe(fs.Handler):
    def __init__(self):
        self.wfile, self.kopf = io.BytesIO(), []

    def send_response(self, code, message=None):
        self.kopf = []

    def send_header(self, k, v):
        self.kopf.append((k, v))

    def flush_headers(self):
        pass


def antwort(h, *a):
    h.wfile = io.BytesIO()
    basis, fs.BaseHTTPRequestHandler.end_headers = fs.BaseHTTPRequestHandler.end_headers, lambda self: None
    try:
        h.senden(*a)
    finally:
        fs.BaseHTTPRequestHandler.end_headers = basis
    return h.wfile.getvalue().decode("utf-8", "replace"), dict(h.kopf)


h = Attrappe()
seite = fs.seite("Test", f"{fs.SKRIPT}var gut=1</script><script>var boese=1</script>", oeffentlich=True)
t1, k1 = antwort(h, seite)
t2, k2 = antwort(h, seite)
c1, c2 = k1["Content-Security-Policy"], k2["Content-Security-Policy"]
n1, n2 = (re.search(r"script-src 'nonce-([^']+)'", c)[1] for c in (c1, c2))
ok(n1 != n2 and len(n1) >= 20, "jede Antwort hat einen neuen Einmal-Code")
ok("unsafe-inline" not in re.search(r"script-src [^;]*", c1)[0] and "'self'" not in re.search(r"script-src [^;]*", c1)[0],
   "script-src erlaubt nur den Einmal-Code")
ok("<script>var boese" in t1 and f'<script nonce="{n1}">var gut' in t1, "nur eigene Skripte bekommen den Code, eingeschleuste nicht")
ohne = [x for x in re.findall(r"<(?:script|style)[^>]*>", t1) if n1 not in x]
ok(ohne == ["<script>"], f"auf der Seite trägt sonst jedes Skript und jeder Stil den Code {ohne}")
ok(t1.index("function floraspecTeil") < t1.index("<main>"), "Nachlade-Funktion steht vor dem Inhalt, der sie aufruft")
ok(fs.NONCE_MARKE not in t1 + json.dumps(k1), "die geheime Marke steht nicht in der Seite")
t3, k3 = antwort(h, json.dumps({"x": fs.SKRIPT}), "application/json; charset=utf-8")
ok(fs.NONCE_MARKE not in t3 and "script-src 'none'" in k3["Content-Security-Policy"], "auch nicht in JSON; dort laufen gar keine Skripte")
ok(fs.html.unescape(re.search('data-a="([^"]*)"', fs.bei_ereignis("click", "x", "\"><b>'", 3))[1]) == json.dumps(["\"><b>'", 3]),
   "Werte für Klick-Funktionen werden maskiert")

# Foto wird gelöscht, während es ausgewertet wird
if "arbeitsfoto_schreiben" in vars(fs):
    ordner = Path(os.environ["FLORASPEC_DATEN"]) / "fotos" / "2026-01-01"
    echt, mal = Path.write_bytes, []

    def weg(self, daten):
        mal.append(1)
        if len(mal) == 1:
            self.parent.rmdir()          # „Messbilder löschen“ räumt genau jetzt den leeren Tagesordner weg
        return echt(self, daten)
    Path.write_bytes = weg
    try:
        fs.arbeitsfoto_schreiben(ordner / "120000.jpg", b"foto")
    finally:
        Path.write_bytes = echt
    ok((ordner / "120000.jpg").read_bytes() == b"foto", "Foto wird trotz gleichzeitigem Aufräumen abgelegt")
else:
    ok(False, "arbeitsfoto_schreiben fehlt (Kamera-Modul nicht geladen?)")

print("\nAlles ok" if not fehler else f"\n{fehler} Fehler")
sys.exit(bool(fehler))
