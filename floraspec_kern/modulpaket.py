"""Inhalt eines FloraSpec-Moduls für die Signatur – dieselbe Rechnung im Programm und in werkzeuge/modul_packen.py.

Signiert wird nicht das ZIP, sondern der Inhalt: eine sortierte Liste aller Dateien des Modulordners mit SHA-256.
So ist egal, wie gepackt wurde, und dieselbe Prüfung gilt für mitgelieferte (entpackte) und hochgeladene Module.
Jede Datei zählt mit (auch __pycache__), außer signatur.json selbst: Eine untergeschobene Datei macht die Signatur
ungültig. Die Art der Signatur („autor“ oder „geprueft“) ist mit unterschrieben, damit sie sich nicht umetikettieren
lässt.
"""
import hashlib
import unicodedata

SIGNATUR_DATEI = "signatur.json"
FORMAT = 1
ARTEN = ("autor", "geprueft")


def pfad_ok(pfad):
    """Relativer Pfad mit „/“, ohne „..“, ohne Laufwerk, ohne Steuerzeichen – sonst False."""
    if not pfad or pfad.startswith(("/", "\\")) or "\\" in pfad or ":" in pfad or len(pfad) > 200:
        return False
    if any(ord(z) < 32 for z in pfad) or pfad != unicodedata.normalize("NFC", pfad):
        return False
    return all(teil not in ("", ".", "..") for teil in pfad.split("/"))


def inhalt(dateien):
    """dateien: {relativer Pfad: Bytes} → kanonische Bytes, über die signiert wird (ohne signatur.json)."""
    zeilen = []
    for pfad in sorted(dateien):
        if pfad == SIGNATUR_DATEI:
            continue
        if not pfad_ok(pfad):
            raise ValueError(f"unzulässiger Dateiname im Modul: {pfad!r}")
        zeilen.append(f"{hashlib.sha256(dateien[pfad]).hexdigest()}  {pfad}\n")
    return "".join(zeilen).encode("utf-8")


def nachricht(inhalt_bytes, art):
    """Was mit Ed25519 signiert wird: Kopfzeile mit Format und Art, dann der Inhalt."""
    if art not in ARTEN:
        raise ValueError(f"unbekannte Signatur-Art {art!r}")
    return f"FloraSpec-Modul {FORMAT} {art}\n".encode("utf-8") + inhalt_bytes


def kennung(inhalt_bytes):
    """Kurzer Fingerabdruck des Inhalts (für „fremdes Modul bestätigt“ – geänderter Inhalt = neue Bestätigung)."""
    return hashlib.sha256(inhalt_bytes).hexdigest()


def version_tupel(text):
    """'1.2.10' → (1, 2, 10); unlesbare Teile zählen als 0."""
    teile = []
    for t in str(text or "0").split("-")[0].split("."):
        ziffern = "".join(z for z in t if z.isdigit())
        teile.append(int(ziffern) if ziffern else 0)
    while len(teile) < 3:
        teile.append(0)
    return tuple(teile[:3])


def version_passt(vorhanden, bedingung):
    """Bedingung wie '>=1.0', '<2', '==1.2.0', '1.0' (= >=1.0) oder mehrere mit Komma: '>=1.0,<2'."""
    v = version_tupel(vorhanden)
    for teil in str(bedingung or "").split(","):
        teil = teil.strip()
        if not teil:
            continue
        for op in (">=", "<=", "==", "!=", ">", "<"):
            if teil.startswith(op):
                ziel = version_tupel(teil[len(op):].strip())
                break
        else:
            op, ziel = ">=", version_tupel(teil)
        if not {">=": v >= ziel, "<=": v <= ziel, "==": v == ziel, "!=": v != ziel, ">": v > ziel, "<": v < ziel}[op]:
            return False
    return True


KATALOG_FORMAT = 1


def katalog_nachricht(katalog_text):
    """Was für den Modul-Katalog signiert wird: Kopfzeile, dann der Katalog-Text (JSON als String, genau diese Bytes)."""
    return f"FloraSpec-Katalog {KATALOG_FORMAT}\n".encode("utf-8") + katalog_text.encode("utf-8")
