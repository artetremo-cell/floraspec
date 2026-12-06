# Planty healthcare – https://github.com/artetremo-cell/planty-healthcare (PolyForm Noncommercial 1.0.0)
"""Wachstum: Tageswerte (Median) und durchschnittliches Wachstum pro Tag.

Teil von planty_kern: reine Auswertung ohne Webserver, Dateien oder Planty-Zustand –
läuft genauso in Planty (PC/Pi) und später in der Android-App."""
import statistics
from datetime import date, datetime


def tageswerte(messungen, wert=lambda m: m["wert"]):
    """Median der Blattfläche pro Tag und Wachstum gegenüber dem Vortag.
    wert: welche Zahl einer Messung (Standard: alle Pflanzen zusammen)."""
    tage = {}
    for m in messungen:
        if m["zaehlt"] and wert(m) is not None:
            tage.setdefault(m["zeit"][:10], []).append(wert(m))
    erg, vorher = [], None
    heute = date.today().isoformat()
    for tag in sorted(tage):
        werte = tage[tag]
        med = statistics.median(werte)
        wachstum = None
        if vorher and vorher[1] > 0:
            ref = vorher[1]
            if tag == heute:
                # Tag läuft noch: mit dem Vortag bis zur gleichen Uhrzeit vergleichen,
                # sonst verfälschen die fehlenden Nachmittagswerte das Ergebnis
                uhr = datetime.now().strftime("%H:%M:%S")
                frueh = [wert(m) for m in messungen
                         if m["zaehlt"] and wert(m) is not None and m["zeit"][:10] == vorher[0]
                         and m["zeit"][11:19] <= uhr]
                if frueh:
                    ref = statistics.median(frueh)
            luecke = (date.fromisoformat(tag) - date.fromisoformat(vorher[0])).days
            if ref > 0:
                wachstum = ((med / ref) ** (1 / luecke) - 1) * 100
        erg.append({"tag": tag, "flaeche": med, "anzahl": len(werte),
                    "wachstum": wachstum, "laeuft": tag == heute})
        vorher = (tag, med)
    return erg


def durchschnitt(tage):
    """(Ø Wachstum pro Tag, Gesamtwachstum) in % seit dem ersten Tag, oder (None, None)."""
    if len(tage) < 2 or tage[0]["flaeche"] <= 0:
        return None, None
    n = (date.fromisoformat(tage[-1]["tag"]) - date.fromisoformat(tage[0]["tag"])).days
    q = tage[-1]["flaeche"] / tage[0]["flaeche"]
    return (q ** (1 / n) - 1) * 100, (q - 1) * 100
