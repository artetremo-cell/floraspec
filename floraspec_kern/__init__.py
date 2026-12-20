# FloraSpec – https://github.com/artetremo-cell/floraspec (PolyForm Noncommercial 1.0.0)
"""floraspec_kern – die reine Auswertung von FloraSpec.

Bilder und Zahlen rein, Ergebnisse raus: kein Webserver, keine Dateien, keine Einstellungen, keine Texte.
Läuft in FloraSpec (PC/Raspberry Pi) und später in der Android-App. Braucht nur Pillow.

Module: bild, wachstum, schaerfe, bewegung, marke, sonne, klima, tracker, anzeige, substrat, brand, beschnitt, ampel, ed25519, modulpaket
"""

# Stand der Messung (Blattfläche, Gelb). Um 1 erhöhen, wenn ein Update an Erkennung oder Messen etwas ändert,
# das alte Werte anders aussehen ließe: FloraSpec misst dann nach dem Start alle Fotos des laufenden Grows neu.
MESS_VERSION = 9
