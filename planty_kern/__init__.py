# Planty healthcare – https://github.com/artetremo-cell/planty-healthcare (PolyForm Noncommercial 1.0.0)
"""planty_kern – die reine Auswertung von Planty healthcare.

Bilder und Zahlen rein, Ergebnisse raus: kein Webserver, keine Dateien, keine Einstellungen, keine Texte.
Läuft in Planty (PC/Raspberry Pi) und später in der Android-App. Braucht nur Pillow.

Module: bild, wachstum, schaerfe, bewegung, sonne, klima, tracker, anzeige, substrat, brand
"""

# Stand der Messung (Blattfläche, Gelb). Um 1 erhöhen, wenn ein Update an Erkennung oder Messen etwas ändert,
# das alte Werte anders aussehen ließe: Planty misst dann nach dem Start alle Fotos des laufenden Grows neu.
MESS_VERSION = 2
