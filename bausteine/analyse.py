# Baustein von FloraSpec: Auswertung: bindet floraspec_kern ein (reine Bildauswertung, auch für die App).
# Kein eigenständiges Modul: floraspec.py lädt alle Bausteine der Reihe nach in einen gemeinsamen
# Namensraum (wie früher die eine große Datei). Reihenfolge und Übersicht: bausteine/README.md

# Blattfläche (messen, gelb_anteil, overlay, MESS_VERSION …) bringt das Modul „blatt“ – nur mit modul_an("blatt") benutzen
from floraspec_kern.bild import (FARBEN, FARBEN_CSS, pflanzen_farbe, GROB, SUCHRADIUS, ANALYSE_GROESSE, pixel, komponenten, naechste_komponente, suchradien, komponenten_maske)
from floraspec_kern.wachstum import (tageswerte, durchschnitt)
from floraspec_kern.schaerfe import (schaerfe_bereich, schaerfe_messen)
from floraspec_kern.bewegung import (BEWEGUNG_GROESSE, BEWEGUNG_SUCHE, BEWEGUNG_MIN_PX, BEWEGUNG_BESSER, BEWEGUNG_ANDERS, BEWEGUNG_MIN_FLAECHE, bewegung_bild, bewegung_vergleich)
from floraspec_kern.marke import (MARKE_ARM, MARKE_PUNKT, MARKE_RAND, marke_finden, marke_svg)
from floraspec_kern.sonne import (sonne)
from floraspec_kern.klima import (saettigungsdruck, vpd_berechnen, klima_stufe)
from floraspec_kern.tracker import (TRACKER_BREITE, TRACKER_KLASSEN, gelbtafel_maske, flaechen, gelbtafel_zaehlen)
from floraspec_kern.anzeige import (SEGMENTE, SEGMENT_ZONEN, ANZEIGE_GRENZEN, _otsu, segmente_binaer, _spalten, _laeufe, _ziffer, ziffern_lesen, anzeige_ausschnitt, anzeige_lesen)
from floraspec_kern.substrat import (SUBSTRAT_STUFEN, substrat_merkmal, substrat_einordnen)
from floraspec_kern.brand import (BRAND_GROESSE, brand_merkmale, brand_vergleich)
from floraspec_kern.qr import (qr_matrix, qr_svg)
from floraspec_kern.beschnitt import (unterschied as beschnitt_unterschied, urteil as beschnitt_urteil)
from floraspec_kern import ampel as ampel_kern      # Ampeln der einfachen Ansicht (Funktionen über ampel_kern.…)



