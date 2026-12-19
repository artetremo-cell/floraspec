"""Packt web/index.html gzip-komprimiert in src/webseite.h (WEBSEITE_GZ / WEBSEITE_GZ_LEN).

Laeuft automatisch vor jedem PlatformIO-Build (extra_scripts = pre:werkzeug/webseite.py),
geht aber auch von Hand:  python3 werkzeug/webseite.py
Schreibt die Datei nur, wenn sich der Inhalt geaendert hat (sonst kein unnoetiger Neubau).
"""
import gzip
import os
import sys


def erzeuge(projekt):
    quelle = os.path.join(projekt, "web", "index.html")
    ziel = os.path.join(projekt, "src", "webseite.h")
    with open(quelle, "rb") as f:
        roh = f.read()
    if not roh.strip():
        raise SystemExit("webseite.py: web/index.html ist leer")
    # mtime=0 -> gleiche Eingabe ergibt byte-gleiche Ausgabe
    gz = gzip.compress(roh, compresslevel=9, mtime=0)

    zeilen = []
    for i in range(0, len(gz), 20):
        zeilen.append("  " + ",".join("0x%02x" % b for b in gz[i:i + 20]) + ",")
    text = (
        "// AUTOMATISCH ERZEUGT aus web/index.html durch werkzeug/webseite.py - nicht von Hand aendern\n"
        "#pragma once\n"
        "#include <Arduino.h>\n\n"
        "#define WEBSEITE_GZ_LEN %d   // %d Bytes unkomprimiert\n"
        "static const uint8_t WEBSEITE_GZ[] PROGMEM = {\n%s\n};\n"
    ) % (len(gz), len(roh), "\n".join(zeilen))

    alt = None
    if os.path.exists(ziel):
        with open(ziel, "r", encoding="utf-8") as f:
            alt = f.read()
    if alt != text:
        tmp = ziel + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, ziel)
        print("webseite.py: src/webseite.h neu erzeugt (%d -> %d Bytes gzip)" % (len(roh), len(gz)))


try:
    Import("env")  # noqa: F821 - von PlatformIO bereitgestellt
    erzeuge(env["PROJECT_DIR"])  # noqa: F821
except NameError:
    erzeuge(sys.argv[1] if len(sys.argv) > 1 else os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
