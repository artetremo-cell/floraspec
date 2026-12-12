"""QR-Code ohne Zusatzpaket: Byte-Modus, Fehlerkorrektur M, Version 1–10 (bis 213 Bytes).

Gebraucht für den Smart-Life-Login (Tuya-Steckdosen): FloraSpec zeigt den QR-Code im Browser, die App scannt ihn.
Getestet gegen die Bibliothek „qrcode“ (gleiche Matrix bei gleicher Version und Maske, tests/systemtest.py).
"""

# Version → (EC-Bytes je Block, [(Blöcke, Datenbytes je Block), …]) für Fehlerkorrektur M
_BLOECKE = {
    1: (10, [(1, 16)]), 2: (16, [(1, 28)]), 3: (26, [(1, 44)]), 4: (18, [(2, 32)]), 5: (24, [(2, 43)]),
    6: (16, [(4, 27)]), 7: (18, [(4, 31)]), 8: (22, [(2, 38), (2, 39)]), 9: (22, [(3, 36), (2, 37)]),
    10: (26, [(4, 43), (1, 44)]),
}
_AUSRICHTUNG = {1: [], 2: [6, 18], 3: [6, 22], 4: [6, 26], 5: [6, 30], 6: [6, 34], 7: [6, 22, 38],
                8: [6, 24, 42], 9: [6, 26, 46], 10: [6, 28, 50]}
_MASKEN = (
    lambda r, c: (r + c) % 2 == 0,
    lambda r, c: r % 2 == 0,
    lambda r, c: c % 3 == 0,
    lambda r, c: (r + c) % 3 == 0,
    lambda r, c: (r // 2 + c // 3) % 2 == 0,
    lambda r, c: (r * c) % 2 + (r * c) % 3 == 0,
    lambda r, c: ((r * c) % 2 + (r * c) % 3) % 2 == 0,
    lambda r, c: ((r + c) % 2 + (r * c) % 3) % 2 == 0,
)

_EXP = [0] * 512
_LOG = [0] * 256
_x = 1
for _i in range(255):
    _EXP[_i] = _x
    _LOG[_x] = _i
    _x <<= 1
    if _x & 0x100:
        _x ^= 0x11D
for _i in range(255, 512):
    _EXP[_i] = _EXP[_i - 255]


def _rs_rest(daten, n):
    """Reed-Solomon: n Korrekturbytes zu daten."""
    gen = [1]
    for i in range(n):
        neu = [0] * (len(gen) + 1)
        for j, g in enumerate(gen):
            neu[j] ^= g
            if g:
                neu[j + 1] ^= _EXP[_LOG[g] + i]
        gen = neu
    rest = list(daten) + [0] * n
    for i in range(len(daten)):
        f = rest[i]
        if f:
            for j in range(1, len(gen)):
                if gen[j]:
                    rest[i + j] ^= _EXP[_LOG[gen[j]] + _LOG[f]]
    return rest[len(daten):]


def _bch(wert, poly, bits):
    """Rest der Polynomdivision (Format- und Versionsinformation)."""
    v = wert << bits
    lp = poly.bit_length()
    while v.bit_length() >= lp:
        v ^= poly << (v.bit_length() - lp)
    return (wert << bits) | v


def _version_fuer(n):
    for v in range(1, 11):
        kap = sum(a * b for a, b in _BLOECKE[v][1])
        laenge_bits = 8 if v < 10 else 16
        if 4 + laenge_bits + 8 * n <= kap * 8:
            return v
    raise ValueError("zu lang für einen QR-Code bis Version 10")


def _codewoerter(daten, v):
    ec, gruppen = _BLOECKE[v]
    kap = sum(a * b for a, b in gruppen)
    bits = [0, 1, 0, 0] + [int(b) for b in format(len(daten), "016b" if v >= 10 else "08b")]
    for byte in daten:
        bits += [int(b) for b in format(byte, "08b")]
    bits += [0] * min(4, kap * 8 - len(bits))
    bits += [0] * (-len(bits) % 8)
    worte = [int("".join(map(str, bits[i:i + 8])), 2) for i in range(0, len(bits), 8)]
    fuell = (0xEC, 0x11)
    while len(worte) < kap:
        worte.append(fuell[(len(worte) - len(bits) // 8) % 2])
    bloecke, pos = [], 0
    for anzahl, groesse in gruppen:
        for _ in range(anzahl):
            bloecke.append(worte[pos:pos + groesse])
            pos += groesse
    ergebnis = []
    for i in range(max(len(b) for b in bloecke)):
        ergebnis += [b[i] for b in bloecke if i < len(b)]
    korrektur = [_rs_rest(b, ec) for b in bloecke]
    for i in range(ec):
        ergebnis += [k[i] for k in korrektur]
    return ergebnis


def _grundmuster(v):
    n = 17 + 4 * v
    m = [[None] * n for _ in range(n)]

    def finder(r0, c0):
        for r in range(-1, 8):
            for c in range(-1, 8):
                rr, cc = r0 + r, c0 + c
                if 0 <= rr < n and 0 <= cc < n:
                    innen = 0 <= r <= 6 and 0 <= c <= 6
                    m[rr][cc] = innen and (r in (0, 6) or c in (0, 6) or (2 <= r <= 4 and 2 <= c <= 4))
    finder(0, 0)
    finder(0, n - 7)
    finder(n - 7, 0)
    for i in range(8, n - 8):
        m[6][i] = m[i][6] = i % 2 == 0
    pos = _AUSRICHTUNG[v]
    for r in pos:
        for c in pos:
            if (r, c) in ((pos[0], pos[0]), (pos[0], pos[-1]), (pos[-1], pos[0])):   # dort sitzen die Finder
                continue
            for dr in range(-2, 3):
                for dc in range(-2, 3):
                    m[r + dr][c + dc] = max(abs(dr), abs(dc)) != 1
    m[n - 8][8] = True                                   # dunkles Modul
    for i in range(9):                                   # Formatbereiche reservieren
        if m[8][i] is None:
            m[8][i] = False
        if m[i][8] is None:
            m[i][8] = False
    for i in range(8):
        if m[8][n - 1 - i] is None:
            m[8][n - 1 - i] = False
        if m[n - 1 - i][8] is None:
            m[n - 1 - i][8] = False
    if v >= 7:
        info = _bch(v, 0x1F25, 12)
        for i in range(18):
            bit = bool((info >> i) & 1)
            m[i // 3][n - 11 + i % 3] = bit
            m[n - 11 + i % 3][i // 3] = bit
    return m


def _format_setzen(m, maske):
    n = len(m)
    info = _bch((0 << 3) | maske, 0x537, 10) ^ 0x5412    # 00 = Fehlerkorrektur M
    bit = lambda i: bool((info >> i) & 1)
    for i in range(6):                                   # erste Kopie um den Finder oben links
        m[i][8] = bit(i)
    m[7][8], m[8][8], m[8][7] = bit(6), bit(7), bit(8)
    for i in range(9, 15):
        m[8][14 - i] = bit(i)
    for i in range(8):                                   # zweite Kopie oben rechts / unten links
        m[8][n - 1 - i] = bit(i)
    for i in range(8, 15):
        m[n - 15 + i][8] = bit(i)
    m[n - 8][8] = True


def _strafe(m):
    n = len(m)
    p = 0
    for zeilen in (m, [list(s) for s in zip(*m)]):
        for z in zeilen:
            lauf = 1
            for i in range(1, n):
                if z[i] == z[i - 1]:
                    lauf += 1
                else:
                    if lauf >= 5:
                        p += lauf - 2
                    lauf = 1
            if lauf >= 5:
                p += lauf - 2
            s = "".join("1" if x else "0" for x in z)
            for muster in ("10111010000", "00001011101"):
                start = s.find(muster)
                while start != -1:
                    p += 40
                    start = s.find(muster, start + 1)
    for r in range(n - 1):
        for c in range(n - 1):
            if m[r][c] == m[r][c + 1] == m[r + 1][c] == m[r + 1][c + 1]:
                p += 3
    dunkel = sum(sum(1 for x in z if x) for z in m)
    p += abs(dunkel * 20 - n * n * 10) // (n * n) * 10
    return p


def qr_matrix(text, maske=None, version=None):
    """text (str/bytes) → Matrix aus True (dunkel) / False, ohne Ruhezone."""
    daten = text.encode("utf-8") if isinstance(text, str) else bytes(text)
    v = version or _version_fuer(len(daten))
    worte = _codewoerter(daten, v)
    bits = [int(b) for w in worte for b in format(w, "08b")]
    basis = _grundmuster(v)
    n = len(basis)
    frei = [[basis[r][c] is None for c in range(n)] for r in range(n)]
    m = [row[:] for row in basis]
    i = 0
    c = n - 1
    hoch = True
    while c > 0:
        if c == 6:
            c -= 1
        for k in range(n):
            r = n - 1 - k if hoch else k
            for cc in (c, c - 1):
                if frei[r][cc]:
                    m[r][cc] = bool(bits[i]) if i < len(bits) else False
                    i += 1
        hoch = not hoch
        c -= 2
    beste = None
    for nr in ([maske] if maske is not None else range(8)):
        t = [row[:] for row in m]
        f = _MASKEN[nr]
        for r in range(n):
            for cc in range(n):
                if frei[r][cc] and f(r, cc):
                    t[r][cc] = not t[r][cc]
        _format_setzen(t, nr)
        p = _strafe(t) if maske is None else 0
        if beste is None or p < beste[0]:
            beste = (p, t)
    return beste[1]


def qr_svg(text, modul=6, rand=4):
    """QR-Code als SVG-Text (schwarz auf weiß, mit Ruhezone)."""
    m = qr_matrix(text)
    n = len(m) + 2 * rand
    pfade = "".join(f"M{c + rand},{r + rand}h1v1h-1z" for r, z in enumerate(m) for c, x in enumerate(z) if x)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {n} {n}" width="{n * modul}" height="{n * modul}" '
            f'shape-rendering="crispEdges"><rect width="{n}" height="{n}" fill="#fff"/>'
            f'<path d="{pfade}" fill="#000"/></svg>')
