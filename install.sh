#!/bin/sh
# Planty healthcare – Installation
#   ./install.sh              Desktop-Verknüpfung + Menüeintrag anlegen
#   ./install.sh --autostart  zusätzlich als Hintergrunddienst bei jeder Anmeldung starten
set -e
DIR="$(cd "$(dirname "$0")" && pwd)"
DESKTOP="$(xdg-user-dir DESKTOP 2>/dev/null || echo "$HOME/Desktop")"

python3 -c "import PIL" 2>/dev/null || {
    echo "Pillow fehlt:  sudo apt install python3-pil"; exit 1; }
chmod +x "$DIR/planty.py"

eintrag() {   # Zieldatei
    cat > "$1" <<DESK
[Desktop Entry]
Type=Application
Name=Planty healthcare
Comment=Pflanzenwachstum mit der ESP32-Kamera messen
Exec=/usr/bin/python3 "$DIR/planty.py" --oeffnen
Icon=$DIR/icon.svg
Terminal=false
Categories=Utility;Science;
DESK
    chmod +x "$1"
    gio set "$1" metadata::trusted true 2>/dev/null || true
}
if [ -d "$DESKTOP" ]; then      # ohne Desktop (z. B. Raspberry Pi OS Lite) gibt es keinen Schreibtisch
    eintrag "$DESKTOP/Planty healthcare.desktop"
    echo "→ Desktop-Verknüpfung angelegt."
fi
mkdir -p "$HOME/.local/share/applications"
eintrag "$HOME/.local/share/applications/planty-healthcare.desktop"
echo "→ Menüeintrag angelegt."

if [ "$1" = "--autostart" ]; then
    mkdir -p "$HOME/.config/systemd/user"
    cat > "$HOME/.config/systemd/user/planty-healthcare.service" <<UNIT
[Unit]
Description=Planty healthcare (Fotos + Wachstumsmessung)
After=network-online.target

[Service]
ExecStart=/usr/bin/python3 "$DIR/planty.py"
Restart=on-failure
RestartSec=30

[Install]
WantedBy=default.target
UNIT
    systemctl --user daemon-reload
    systemctl --user enable --now planty-healthcare.service
    echo "→ Autostart eingerichtet (systemctl --user status planty-healthcare)."
fi
echo "Fertig. Weboberfläche: https://localhost:8090"
