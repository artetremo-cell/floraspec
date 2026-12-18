"""Ed25519-Signaturen prüfen (RFC 8032) – für signierte Module.

Rein in Python, ohne Zusatzpakete. Ist das Paket `cryptography` installiert, wird das genommen (schneller, geprüft);
die reine Fassung ist die Rückfalllösung (~5 ms je Prüfung). Hier wird nur GEPRÜFT – signiert wird mit
`werkzeuge/modul_packen.py` (braucht `cryptography`).
"""
import hashlib

_P = 2 ** 255 - 19
_L = 2 ** 252 + 27742317777372353535851937790883648493
_D = -121665 * pow(121666, _P - 2, _P) % _P
_I = pow(2, (_P - 1) // 4, _P)          # Wurzel aus -1


def _xwurzel(y, vorzeichen):
    xx = (y * y - 1) * pow(_D * y * y + 1, _P - 2, _P)
    if xx == 0:
        return None if vorzeichen else 0
    x = pow(xx, (_P + 3) // 8, _P)
    if (x * x - xx) % _P:
        x = x * _I % _P
    if (x * x - xx) % _P:
        return None
    if x & 1 != vorzeichen:
        x = _P - x
    return x


def _addieren(a, b):
    # erweiterte Koordinaten (X, Y, Z, T), RFC 8032 Abschnitt 5.1.4
    A = (a[1] - a[0]) * (b[1] - b[0]) % _P
    B = (a[1] + a[0]) * (b[1] + b[0]) % _P
    C = 2 * a[3] * b[3] * _D % _P
    D = 2 * a[2] * b[2] % _P
    E, F, G, H = B - A, D - C, D + C, B + A
    return (E * F % _P, G * H % _P, F * G % _P, E * H % _P)


def _mal(s, p):
    q = (0, 1, 1, 0)
    while s:
        if s & 1:
            q = _addieren(q, p)
        p = _addieren(p, p)
        s >>= 1
    return q


def _gleich(a, b):
    return (a[0] * b[2] - b[0] * a[2]) % _P == 0 and (a[1] * b[2] - b[1] * a[2]) % _P == 0


def _punkt(b):
    if len(b) != 32:
        return None
    y = int.from_bytes(b, "little")
    vorzeichen = y >> 255
    y &= (1 << 255) - 1
    if y >= _P:
        return None
    x = _xwurzel(y, vorzeichen)
    if x is None:
        return None
    return (x, y, 1, x * y % _P)


_G = _punkt(bytes.fromhex("5866666666666666666666666666666666666666666666666666666666666666"))


def pruefen_rein(oeffentlich, nachricht, signatur):
    """True, wenn signatur (64 Bytes) mit dem öffentlichen Schlüssel (32 Bytes) über nachricht gültig ist."""
    if len(oeffentlich) != 32 or len(signatur) != 64:
        return False
    A = _punkt(oeffentlich)
    R = _punkt(signatur[:32])
    s = int.from_bytes(signatur[32:], "little")
    if A is None or R is None or s >= _L:
        return False
    h = int.from_bytes(hashlib.sha512(signatur[:32] + oeffentlich + nachricht).digest(), "little") % _L
    return _gleich(_mal(s, _G), _addieren(R, _mal(h, A)))


def pruefen(oeffentlich, nachricht, signatur):
    """Wie pruefen_rein, nimmt aber `cryptography`, wenn vorhanden."""
    try:
        from cryptography.exceptions import InvalidSignature
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    except ImportError:
        return pruefen_rein(oeffentlich, nachricht, signatur)
    if len(oeffentlich) != 32 or len(signatur) != 64:
        return False
    try:
        Ed25519PublicKey.from_public_bytes(oeffentlich).verify(signatur, nachricht)
        return True
    except (InvalidSignature, ValueError):
        return False
