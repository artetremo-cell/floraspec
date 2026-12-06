#!/bin/sh
# FloraSpec – Installation
#   ./install.sh              Desktop-Verknüpfung + Menüeintrag anlegen
#   ./install.sh --autostart  zusätzlich als Hintergrunddienst bei jeder Anmeldung starten
set -e
DIR="$(cd "$(dirname "$0")" && pwd)"
DESKTOP="$(xdg-user-dir DESKTOP 2>/dev/null || echo "$HOME/Desktop")"

python3 -c "import PIL" 2>/dev/null || {
    echo "Pillow fehlt:  sudo apt install python3-pil"; exit 1; }
chmod +x "$DIR/floraspec.py"

# Übergang vom alten Namen (Planty healthcare): alte Verknüpfungen und den alten Dienst entfernen
alt_aktiv=0
if [ -f "$HOME/.config/systemd/user/planty-healthcare.service" ]; then
    systemctl --user is-enabled --quiet planty-healthcare.service 2>/dev/null && alt_aktiv=1
    systemctl --user disable --now planty-healthcare.service 2>/dev/null || true
    rm -f "$HOME/.config/systemd/user/planty-healthcare.service"
    systemctl --user daemon-reload 2>/dev/null || true
    echo "→ Alter Dienst planty-healthcare entfernt."
fi
rm -f "$DESKTOP/Planty healthcare.desktop" "$HOME/.local/share/applications/planty-healthcare.desktop"

eintrag() {   # Zieldatei
    cat > "$1" <<DESK
[Desktop Entry]
Type=Application
Name=FloraSpec
Comment=Pflanzenwachstum mit der ESP32-Kamera messen
Exec=/usr/bin/python3 "$DIR/floraspec.py" --oeffnen
Icon=$DIR/icon.svg
Terminal=false
Categories=Utility;Science;
DESK
    chmod +x "$1"
    gio set "$1" metadata::trusted true 2>/dev/null || true
}
if [ -d "$DESKTOP" ]; then      # ohne Desktop (z. B. Raspberry Pi OS Lite) gibt es keinen Schreibtisch
    eintrag "$DESKTOP/FloraSpec.desktop"
    echo "→ Desktop-Verknüpfung angelegt."
fi
mkdir -p "$HOME/.local/share/applications"
eintrag "$HOME/.local/share/applications/floraspec.desktop"
echo "→ Menüeintrag angelegt."

if [ "$1" = "--autostart" ] || [ "$alt_aktiv" = 1 ]; then
    mkdir -p "$HOME/.config/systemd/user"
    cat > "$HOME/.config/systemd/user/floraspec.service" <<UNIT
[Unit]
Description=FloraSpec (Fotos + Wachstumsmessung)
After=network-online.target

[Service]
ExecStart=/usr/bin/python3 "$DIR/floraspec.py"
Restart=on-failure
RestartSec=30

[Install]
WantedBy=default.target
UNIT
    systemctl --user daemon-reload
    systemctl --user enable --now floraspec.service
    echo "→ Autostart eingerichtet (systemctl --user status floraspec)."
fi
echo "Fertig. Weboberfläche: https://localhost:8090"
