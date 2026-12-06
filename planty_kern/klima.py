# Planty healthcare – https://github.com/artetremo-cell/planty-healthcare (PolyForm Noncommercial 1.0.0)
"""Klima: Sättigungsdampfdruck, VPD, Einordnung gegenüber Richtwerten.

Teil von planty_kern: reine Auswertung ohne Webserver, Dateien oder Planty-Zustand –
läuft genauso in Planty (PC/Pi) und später in der Android-App."""
import math


def saettigungsdruck(t):
    """Sättigungsdampfdruck in kPa bei t °C (Tetens-Formel)."""
    return 0.61078 * math.exp(17.27 * t / (t + 237.3))


def vpd_berechnen(temp, rlf, abweichung=0.0):
    """Dampfdruckdefizit am Blatt in kPa: Blatt = Luft − abweichung (°C)."""
    return max(0.0, saettigungsdruck(temp - abweichung) - saettigungsdruck(temp) * rlf / 100)


def klima_stufe(wert, bereich):
    """"ok", "niedrig" oder "hoch" gegenüber dem Richtwert-Bereich."""
    if wert < bereich[0]:
        return "niedrig"
    if wert > bereich[1]:
        return "hoch"
    return "ok"
