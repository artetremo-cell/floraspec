# 🌱 Planty healthcare

**[🇩🇪 Deutsche Version](README.de.md)**

Measures how fast your plant grows, using a cheap **ESP32 camera module**.
Planty takes a top-down photo every 30 minutes, measures the visible leaf area and shows the **growth per day in %** in a small web page. One photo per day is kept in a folder of your choice, which gives you a time-lapse of your plant over weeks.

> The user interface is in German.

## Features

- **Several plants**, one camera each: an overview of all plants, and for each plant its own settings, measurements, grows, log and daily photo folder
- Automatic photos at a fixed interval (default every 30 min, at :00 and :30)
- Leaf area detection (green pixels) with a live preview of what is measured
- Growth per day in %, average growth per day, total growth since the start
- Charts: leaf area over time and growth per day
- One daily photo (closest to a time you choose, default 12:00) in full resolution, saved to your own folder as `YYYY-MM-DD.jpg`
- Photos taken with the light off are detected and skipped
- Warning at the top of the page if the camera does not answer for a while (default 60 min); Planty retries every 5 minutes and continues by itself
- **Warnings** at the top of the page, in the log and as a desktop notification (each can be switched off):
  - Leaf area jumps by more than 25 % from one photo to the next (hand, label or sticky trap in the picture, camera moved)
  - Calibration after moving the camera looks wrong (photos don't match or unusual scale)
  - More than 10 % of the plant is yellow (hint of deficiency or stress; marked orange in the overlay)
  - Light off for more than 12 hours
- **Light schedule** (optional): no photos while the light is off, and a light check 10 minutes after it switches on: is the light on, and is it as bright and evenly spread as the day before (e.g. one of several lamps failed)?
- Ignores neighbouring plants (only the largest green area is measured), optional measuring area
- Re-measure all stored photos after changing settings
- **Dieses Foto nicht werten** (don't count this photo): e.g. if a hand is in the picture or the camera is not pointing at the plant. The photo and its raw value are kept, it is just left out of the curve and growth figures (and can be counted again)
- Measurements as CSV (download link on the page) and a permanent log file
- **Kamera umhängen** (move camera) button: when you hang the camera higher as the plant grows, Planty re-calibrates and the growth curve continues without a jump. Every move is noted in the log and marked 📷 in the chart
- **New grow** button: finishes the current grow and starts a new measurement series. Nothing is deleted, the old grow is kept in its own folders
- Light, dark or automatic theme (follows the system setting), chosen in the page header
- No cloud, no account, everything stays on your computer

## Hardware requirements

| Part | Notes |
|---|---|
| **ESP32 camera module** with Wi-Fi | Tested with an **ESP32-S3 CAM (N16R8, 16 MB flash, 8 MB PSRAM) with OV3660 sensor**. Other ESP32-CAM boards (e.g. AI-Thinker ESP32-CAM with OV2640) should work too. PSRAM is needed for high resolutions. |
| **Firmware** | The Planty firmware from this repository (recommended) or Espressif's *CameraWebServer* example. Planty uses the HTTP endpoints `/capture`, `/status` and `/control`. See below. |
| **USB power supply** for the camera | 5 V, at least 1 A recommended. Use a short, thick cable: thin or long cables can let the voltage drop during photos and Wi-Fi peaks, and the ESP32 then hangs. |
| **Holder** | The camera must be mounted **fixed, straight above the plant**. If it moves, the measurement jumps. |
| **Computer** in the same Wi-Fi/LAN | Runs Planty. Linux (tested on Linux Mint 22); the Python program itself also runs on other systems, only `install.sh` is Linux-specific. A Raspberry Pi works too. |
| *Recommended:* constant light | A grow light gives far steadier measurements than changing daylight. |

### Software

- Python 3.8 or newer
- Pillow: `sudo apt install python3-pil`
- Nothing else: no OpenCV, no numpy, no web framework.

### Setting up the camera

**Recommended: the Planty firmware** in [`firmware/PlantyCam`](firmware/PlantyCam). It is Espressif's *CameraWebServer* example with a few additions:

- fixed network name, so the camera is reachable as `http://esp32cam.local`
- **self-healing**: a watchdog restarts the camera if it hangs, and it restarts after 60 s without Wi-Fi (instead of hanging until you unplug it)
- **restart diagnosis**: `/status` also reports uptime and the reason of the last restart. Planty writes every restart to its log, e.g. "Grund: Spannungseinbruch" (brownout = power supply or cable too weak)
- the LEDs can be switched off (`-DLEDS_AUS=1`)

1. Install `arduino-cli` (or the Arduino IDE) with the **esp32** board package from Espressif (tested with 4.0.0).
2. Copy `firmware/PlantyCam/wlan_daten.beispiel.h` to `wlan_daten.h` in the same folder and enter your Wi-Fi name and password. This file is ignored by git.
3. In `board_config.h` select your camera model (for the ESP32-S3 CAM: `CAMERA_MODEL_ESP32S3_EYE`, already set).
4. Connect the camera with a **data cable** (pure charging cables don't work) and upload:
   ```bash
   cd firmware/PlantyCam
   arduino-cli compile --fqbn esp32:esp32:esp32s3:PSRAM=opi,FlashSize=16M,CDCOnBoot=cdc,PartitionScheme=huge_app --build-path build .
   arduino-cli upload  --fqbn esp32:esp32:esp32s3:PSRAM=opi,FlashSize=16M,CDCOnBoot=cdc,PartitionScheme=huge_app --build-path build -p /dev/ttyACM0 .
   ```
   If the upload doesn't start, hold **BOOT**, press **RST**, release BOOT and try again. Other name than `esp32cam`: add `--build-property 'compiler.cpp.extra_flags=-DCAM_NAME="mycam"'` to `compile`.
5. Open `http://esp32cam.local` in a browser and check that the picture shows your plant.

The firmware is based on Espressif's example and is licensed under the **Apache License 2.0** ([`firmware/LICENSE-APACHE-2.0.txt`](firmware/LICENSE-APACHE-2.0.txt)), not under the license of the rest of Planty. The changes are listed at the top of `PlantyCam.ino` and `app_httpd.cpp`.

**Alternative:** Espressif's unchanged *CameraWebServer* example (*File → Examples → ESP32 → Camera → CameraWebServer*) works too. Then you use the camera's IP address, and there is no self-healing or restart diagnosis.

## Installation

```bash
git clone https://github.com/artetremo-cell/planty-healthcare.git
cd planty-healthcare
./install.sh               # desktop shortcut + menu entry
./install.sh --autostart   # optional: also run in the background after every login
```

Double-click **Planty healthcare** on the desktop. Planty starts (if not already running) and opens **http://localhost:8090** in your browser.

Without the installer: `python3 planty.py`, then open http://localhost:8090.

> Planty only measures while it is running. Without `--autostart` it runs from the double-click until you log out or restart.

## Usage

1. Open **Einstellungen** (settings) and set at least the **camera address** and the **folder for the daily photos**.
2. Click **Jetzt ein Foto machen** (take a photo now) and check the right picture: the plant should be coloured magenta, nothing else.
   - Too little detected → lower the *Grün-Schwelle* (green threshold), e.g. 0.04
   - Soil or pot detected → raise it, e.g. 0.08
   - Another plant in the picture → set a *Messbereich* (measuring area), shown as a yellow frame
3. Let it run. The growth figure becomes meaningful from the second day on.

### Several plants

The start page shows all plants. Under **Pflanze hinzufügen** (add plant) enter a name and the address of its camera, e.g. `http://esp32cam2.local` (with the Planty firmware, give each camera its own name with `-DCAM_NAME="esp32cam2"`, see above). A new plant starts paused: align the camera, check the live image and press **Fertig – Kamera ausgerichtet**. Only then does it start measuring, so it doesn't measure your desk in the meantime.

Each plant has its own settings page (name, camera, daily photo folder, …), its own grows and its own log. Data of plant `pflanze-2` lives in `daten/pflanzen/pflanze-2/`.

### Moving the camera

As the plant grows, the camera has to go higher at some point. After that the plant looks smaller in the picture, and the curve would drop. To avoid this:

1. **Before touching the camera**, press **📷 Kamera umhängen** on the overview page and then **Umhängen starten**. Planty takes 3 photos from the old position and pauses the automatic photos.
2. Move and align the camera (check the live image on the camera's web page). While the camera is being moved, a notice is shown at the top of every page.
3. Press **Fertig – Kamera umgehängt** in that notice. You can add a note, e.g. "20 cm higher", and reset the measuring area. Planty takes 3 photos from the new position and compares them with the 3 photos from before (median each). The ratio is the scale factor. All later values are multiplied by it, so they stay comparable with camera position 1. Automatic photos continue.

Changed your mind? **Abbrechen – nicht umgehängt** simply resumes. If you forget to press "Fertig", Planty finishes the move automatically after 2 hours (if the camera was not moved, the scale factor is simply about ×1.0).

The grow keeps running. The raw values in `messungen.csv` are never changed. The CSV download contains two extra columns, `kamera_position` and `flaeche_umgerechnet`. If the light is off when you move the camera, Planty calibrates with the next photos taken with the light on. You can move the camera as often as you like. The page lists all positions with their scale factor.

### Starting a new grow

Under **Einstellungen → Neuer Grow** you can give the finished grow a name and press **Grow abschließen und neu starten**. The date range is added to the name automatically, e.g. `Seedling 1 – 2026-12-03 bis 2027-02-15` (without a name: `Grow – …`). You can choose the date format there: `2026-12-03` (sorts correctly in file managers) or `03.12.2026`. Planty then

- moves the measurements and working photos to `daten/pflanzen/<id>/grows/<name>/`,
- moves the daily photos in your daily photo folder into a subfolder `<name>/`,
- starts a new measurement series right away with a fresh photo.

Nothing is deleted. Earlier grows are listed on the settings page with a CSV download.

### Finished a grow by accident?

Press **Fortsetzen** (resume) next to the grow in the list. Planty moves its measurements, working photos and daily photos back and keeps measuring. Measurements taken since the grow was finished are added. If two daily photos exist for the same day, the one closer to the daily photo time stays `YYYY-MM-DD.jpg`, the other one is kept next to it as `YYYY-MM-DD (ersetzt).jpg`. The grow's folders, whose names now show an outdated date range, are removed once they are empty. If something else is still in them (e.g. a file you put there yourself), the folder is kept and renamed to `… (fortgesetzt am <date>)`.

If a different plant is being measured right now, finish that grow first, then resume the old one.

### Settings

All settings are in the web page and are stored in `config.json` (created on first start, not part of the repository). They apply per plant, except `web_adresse` and `web_port`. `name` is the plant's name.

| Setting | Default | Meaning |
|---|---|---|
| `kamera_url` | `http://esp32cam.local` | Address of the camera |
| `intervall_minuten` | `30` | Minutes between photos |
| `archiv_ordner` | `<Pictures>/Planty healthcare` | Folder for the daily photos |
| `archiv_uhrzeit` | `12:00` | The photo closest to this time is kept |
| `gruen_schwelle` | `0.06` | Green threshold (Excess Green index) |
| `min_helligkeit` | `40` | Darker photos (0–255) count as "light off" and are not measured |
| `roi` | `[0, 0, 1, 1]` | Measuring area x1, y1, x2, y2 as fractions of the image |
| `nur_groesste_pflanze` | `true` | Only measure the largest connected green area |
| `licht_an`, `licht_aus` | empty | Light switching times (HH:MM). No photos in between, light check 10 min after "on" |
| `licht_warnung_stunden` | `12` | Warn if the light is off for longer (0 = never) |
| `gelb_warnung_prozent` | `10` | Warn if this % of the plant is yellow (median of the last 3 photos; 0 = never) |
| `sprung_warnung_prozent` | `25` | Warn if the leaf area jumps this much against the photos of the last 3 h (0 = never) |
| `gelb_ausblenden` | `true` | Don't count yellow things (sticky traps, labels): green must exceed red by 10 %. Very yellowed leaves then count less, too |
| `foto_aufloesung` | `15` | Camera *framesize* used for photos. 15 = UXGA 1600×1200 with the current esp32-camera driver; older drivers number differently (check the camera's web page). |
| `arbeitsfotos_tage` | `0` | Delete working photos after this many days (0 = keep) |
| `web_adresse` | `127.0.0.1` | `0.0.0.0` makes the page reachable from other devices in your network (there is **no password**) |
| `web_port` | `8090` | Port of the web page |
| `kamera_warnung_minuten` | `60` | Show a warning when the camera has not answered for this many minutes |
| `datumsformat` | `iso` | Date format in the folder name of a finished grow: `iso` = 2026-12-03, `de` = 03.12.2026 |

### Files

| Path | Content |
|---|---|
| `daten/pflanzen/<id>/messungen.csv` | One line per photo: time, file, leaf area in %, brightness, measured yes/no, yellow share of the plant in % |
| `daten/pflanzen/<id>/fotos/` | Working photos (800×600) used for measuring and re-measuring |
| `daten/pflanzen/<id>/erreichbar.json`, `kamera_laufzeit.json` | Camera availability and last seen uptime (for the warning and restart detection) |
| `daten/pflanzen/<id>/ausgeschlossen.json` | Photos that are not counted |
| `daten/pflanzen/<id>/kamera.json` | Times the camera was moved (with notes) |
| `daten/pflanzen/<id>/grows/<name>/` | Finished grows: their `messungen.csv`, `fotos/` and `kamera.json` |
| `daten/pflanzen/<id>/warnungen.json` | All warnings, open and dismissed |
| `daten/pflanzen/<id>/planty.log` | Permanent log: every photo with leaf area, skipped dark photos, errors, settings changes |
| your daily photo folder | `YYYY-MM-DD.jpg`, one full-resolution photo per day |

## How the measurement works

1. Every pixel is checked with the **Excess Green index** `(2G − R − B) / (R + G + B)`. Above the threshold it counts as plant. This colour index is a standard method in plant phenotyping and is fairly robust against changes in brightness.
2. Optionally only the largest connected green area is kept (removes neighbouring plants and stray pixels).
3. The leaf area is the share of plant pixels in the image (or in the measuring area).
4. Per day the **median** of all photos taken with the light on is used, so single bad photos and leaf movement during the day do not matter much.
5. **Growth per day** = median today ÷ median of the previous day − 1. If days are missing, the average daily rate over the gap is shown. For the current day, today so far is compared with the previous day up to the same time of day.

The top-view leaf area correlates well with plant biomass, especially for young plants. Keep in mind:

- When the plant grows towards the camera, it looks a bit larger than it is. The figures show the trend, not exact biomass.
- Once the plant is wider than the picture, the value stops rising. Move the camera up and press **📷 Kamera umhängen**.
- Leaves that cover each other are only counted once.
- After changing the measuring area or threshold, press **Alle Fotos neu messen** (re-measure all photos), otherwise old and new values do not match.

## About

Planty healthcare was built together with **Claude** (Anthropic's AI assistant) in [Claude Code](https://claude.com/claude-code). I described what I needed, Claude researched existing approaches, wrote the program and tested it with my camera, and I tried it out and gave feedback.

## License

**[PolyForm Noncommercial 1.0.0](LICENSE.md)** (except the firmware in `firmware/`, see above): free to use, modify and share for any **non-commercial** purpose. When you pass it on, include the license text (or its URL) and the `Required Notice` line.

**Commercial use** needs a separate license. Contact: **artetremo@gmail.com**

© 2026 yingasamo
