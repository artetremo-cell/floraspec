# Planty healthcare – https://github.com/artetremo-cell/planty-healthcare (PolyForm Noncommercial 1.0.0)
"""Sonnenauf- und -untergang (NOAA-Formel, offline).

Teil von planty_kern: reine Auswertung ohne Webserver, Dateien oder Planty-Zustand –
läuft genauso in Planty (PC/Pi) und später in der Android-App."""
import math
from datetime import date, datetime, timedelta, timezone


def sonne(breite, laenge, tag):
    """Sonnenauf- und -untergang (Ortszeit, Minuten seit Mitternacht) nach der NOAA-Näherung, auf 1–2 Min. genau.
    "tag" = Sonne geht nicht unter (Polartag), "nacht" = geht nicht auf. Ganz ohne Internet."""
    g = 2 * math.pi / 365 * (tag.timetuple().tm_yday - 1)
    zeitgl = 229.18 * (0.000075 + 0.001868 * math.cos(g) - 0.032077 * math.sin(g)
                       - 0.014615 * math.cos(2 * g) - 0.040849 * math.sin(2 * g))
    dekl = (0.006918 - 0.399912 * math.cos(g) + 0.070257 * math.sin(g) - 0.006758 * math.cos(2 * g)
            + 0.000907 * math.sin(2 * g) - 0.002697 * math.cos(3 * g) + 0.00148 * math.sin(3 * g))
    b = math.radians(breite)
    x = math.cos(math.radians(90.833)) / (math.cos(b) * math.cos(dekl)) - math.tan(b) * math.tan(dekl)
    if x < -1:
        return "tag"
    if x > 1:
        return "nacht"
    w = math.degrees(math.acos(x))
    mitternacht = datetime(tag.year, tag.month, tag.day, tzinfo=timezone.utc)
    def ortszeit(utc_min):
        lokal = (mitternacht + timedelta(minutes=utc_min)).astimezone()
        return (lokal.date() - tag).days * 1440 + lokal.hour * 60 + lokal.minute + lokal.second / 60
    return ortszeit(720 - 4 * (laenge + w) - zeitgl), ortszeit(720 - 4 * (laenge - w) - zeitgl)
