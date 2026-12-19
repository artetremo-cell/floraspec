# FloraSpec – Manual

**[← Back to the start page](../README.md)** · **[🇩🇪 Deutsches Handbuch](HANDBUCH.md)**

Everything in detail: every feature, hardware, installation, usage and how the measurement works. Inside FloraSpec, the **?** buttons explain every setting right where it is, and the menu at the top right leads to **❓ FAQ** and **📘 Tutorials**.

## Features

- **Setup wizard** on first start and for every new cycle: step by step through camera, plants, light schedule, photos, retention, warnings and detection. Finally click the plants in the picture and measuring starts. Everything is written to the log as a **start record**
- **Up to 16 plants per camera**: each plant is marked with a click in the picture and measured on its own while it stands apart. Once plants grow together, FloraSpec measures only their **combined leaf area (total mass)** and tells you once. If they separate again, individual values come back automatically
- **Location and origin**: per camera indoor, greenhouse or outdoor, artificial light, daylight or both (e.g. greenhouse) and the lamp used, per plant species (e.g. orchid, tomato, rose – if it matches a plant profile, its guide values apply; for cannabis only, also photoperiod or autoflower), variety (e.g. “San Marzano”) and seed or cutting – shown on the overview. For seeds you can enter the planting date: the cycle then counts from that day, and the days until the first camera photo show up as germination. With daylight there is no light schedule and no light warnings (it is simply dark outside at night), dark photos are just not measured. With a place (e.g. “Manchester”, looked up once at OpenStreetMap, or latitude, longitude directly) FloraSpec calculates sunrise and sunset itself – no internet needed – and takes no photos at night at all
- **🌡 Climate & VPD**: enter temperature and humidity by hand – for the whole cycle or single plants. FloraSpec calculates the **VPD** (leaf vapour pressure deficit, leaf 2 °C cooler than the air by default) and shows the last 14 days. For cannabis you can choose the **phase** (vegetative, early flower, flower, late flower); FloraSpec then compares every value with common guide values (✓ / ↓ / ↑, can be switched off). With a **sensor directly on the camera** (e.g. a DHT22), temperature/humidity come in by themselves (see [Sensors on the camera](#sensors-on-the-camera)) – or FloraSpec reads a hygrometer in the camera picture itself (see [Reading a hygrometer in the picture](#reading-a-hygrometer-in-the-picture))
- **💧 VPD at a glance**: the overview shows the current VPD as a large tile – coloured with “within/below/above the guide value”, plus temperature, humidity and time (note if the value is older than 6 h)
- **📚 Plant profiles**: a plant's phases with guide values for VPD, temperature and humidity – 57 profiles built in – from basil, tomato (variety “Harzfeuer”) and orchid (Phalaenopsis) to vegetables, berries, fruit trees, balcony and houseplants and collective profiles for windowsill, balcony and garden – plus cannabis – editable, “Reset” restores the shipped values; create your own in the editor or import/export them as `.json` (e.g. tomato, basil, orchid). Per phase optional **🌙 night values** (used while the lamp is off according to the light schedule, with daylight and a location after sunset) and recommended **💡 light hours** (hint when the light schedule or day length doesn't fit), per profile a **❄ cold and 🔥 heat limit** with a warning (desktop, Telegram). FloraSpec picks the profile automatically from the plant species: when setting up a cycle, the “species” field suggests your profiles, shows under each plant which profile matches (otherwise “Create profile”), and profile and starting phase can be chosen right there. **Outdoors** the guide value comparison starts switched off (nothing can be controlled there), the cold/heat warning applies everywhere; indoors and in a **greenhouse** values are compared
- **🔍 Sharpness & focus**: live sharpness measurement for focusing the lens by hand and **autofocus** for cameras with a focus motor (OV5640 AF, firmware floraspec-6 or newer) – see [Sharpness & focus](#sharpness--focus)
- **❓ FAQ** in the menu: what is an ESP32, which camera for what, focusing guide, autofocus
- **Diary** per cycle: thoughts, observations, care and problems with date, affected plants and photos (upload from your phone or attach the camera's current photo). Searchable, filterable by type, sorted by cycle day. Notes pinned with 📌 show up again for the next cycle; when the cycle is finished, the diary moves into the archive
- **Several cameras**: an overview of all cameras, and for each its own settings, measurements, cycles, log and daily photo folder
- Automatic photos at a fixed interval (default every 30 min, at :00 and :30)
- Leaf area detection (green pixels) with a live preview of what is measured
- Growth per day in %, average growth per day, total growth since the start
- Charts: leaf area over time and growth per day
- One daily photo (closest to a time you choose, default 12:00) in full resolution, saved to your own folder as `YYYY-MM-DD.jpg`
- Photos taken with the light off are detected and skipped
- Warning at the top of the page if the camera does not answer for a while (default 60 min); FloraSpec retries every 5 minutes and continues by itself
- **Warnings** at the top of the page, in the log, as a desktop notification and **on your phone via Telegram** with the current photo (each can be switched off):
  - Leaf area jumps by more than 25 % from one photo to the next (hand, label or sticky trap in the picture, camera moved)
  - Calibration after moving the camera looks wrong (photos don't match or unusual scale)
  - More than 10 % of the plant is yellow (hint of deficiency or stress; marked orange in the overlay)
  - Light is off although the schedule says it should be on (two dark photos in a row)
  - Plants have grown together (once, for information)
  - Storage is running low (adjustable limit) or is full
  - **🔥 Smoke or flame suspicion** (can be switched off, off by default) – see [Smoke and flames](#smoke-and-flames)
- **Light schedule** from 24/0 (always on) to 6/18: no photos while the light is off, and a light check 10 minutes after it switches on: is the light on, and is it as bright and evenly spread as the day before (e.g. one of several lamps failed)?
- Ignores neighbouring plants and stray spots (only what belongs to a marked plant is measured), optional measuring area
- **Photo retention**: delete working photos and daily photos separately after 1–90 days, 0 = never (default). Plus buttons to delete measurement photos right away: all, all except the last 24 h, or all except the last 7 days. Measurements are always kept
- **Storage warning**: when storage is running low (adjustable limit) and when it is full, both can be switched off
- **Robust for 24/7 use**: files are written so that a power cut doesn't damage them, and after unexpected errors FloraSpec carries on by itself
- Re-measure all stored photos after changing settings
- **Dieses Foto nicht werten** (don't count this photo): e.g. if a hand is in the picture or the camera is not pointing at the plant. The photo and its raw value are kept, it is just left out of the curve and growth figures (and can be counted again)
- Measurements as CSV (download link on the page) and a permanent log file
- **⬆ Update & backup** (settings): new version straight from GitHub – only at the push of a button, never automatically. FloraSpec checks it is the real repository (fixed GitHub number, HTTPS to GitHub only, checksum or commit as listed by GitHub). Download a backup ZIP first or let FloraSpec make one automatically
- **🐞 Report a bug** button (next to the log): FloraSpec fills in system, version and cameras and adds the log with personal details (IP/MAC addresses, computer and user names …) replaced by placeholders. You choose where it goes: the prefilled GitHub bug form or the #bug-reports forum on the FloraSpec Discord. FloraSpec itself sends nothing
- **Kamera umhängen** (move camera) button: when you hang the camera higher as the plant grows, FloraSpec re-calibrates and the growth curve continues without a jump. Every move is noted in the log and marked 📷 in the chart
- **Download and delete cycles**: list of all cycles (sortable), each cycle or everything at once as ZIP – also to your phone or laptop over Wi-Fi if you like – and delete old cycles permanently
- **Finish cycle** button: saves the current cycle completely in its own folders (nothing is deleted), then you set up the next cycle
- **Replace a camera**: if a camera breaks, a new one takes its place via USB – the cycle continues without a jump
- **Freecam**: a camera without a cycle – just live view and scheduled photos (every minute up to once a day), e.g. as a surveillance camera
- Light, dark or automatic theme (follows the system setting), chosen in the page header; background with finely drawn leaves and flowers or your own picture (club logo, cat photo …)
- **Choice of language** (German, English) in the page header – also used for warnings and Telegram. All texts live in language files, so adding your own language is easy (see [Your own language](#your-own-language))
- **Boss and roles**: whoever sets up FloraSpec is the **boss** and can do everything. Growing alone? Then everything stays simple. If others should join, the boss creates up to **4 roles** with freely chosen names and rights, up to **20 members** per role. The boss can hand over the position (see [Team: boss and roles](#team-boss-and-roles))
- **Tidy menu like in big programs**: **🏠 Overview** (All cameras ▸ camera ▸ view/settings/live view/…, All sensors ▸ sensor ▸ view/settings, displays, calendar, device status, customise overview), **🌱 Cycle** (everything about the plants of the chosen camera, incl. its settings), **⚙ Settings** (section ▸ topic), search, **❔ Help** and your account. Pointing with the mouse opens the submenus, a click goes to the page; on phones the small arrow expands them. **All settings in one place** with a side bar: 📷 Camera, 🌱 Cycle & plants, 🌡 Sensors & display, ⚠ Alerts & messages, 🔌 Devices & network, 👥 Accounts & access, 🖌 Appearance, 🛠 Maintenance – one topic at a time; topics that belong to two sections appear in both. New page **🌡 All sensors** with the latest values, plant and links
- **🔍 Search** at the top of every page (**Ctrl+K** or **/**): finds every setting, cameras, plants, cycles, diary entries, help and FAQ and jumps straight to the field
- **📜 Change log**: every change to the settings with who, when, from where and what (old → new) – with the “System” right
- **Several accounts**: new accounts get a one-time code (24 h, valid once) and set their own login (see [Team](#team-boss-and-roles))
- **Protected**: login with username and a secure password (8–256 characters with letters, numbers and special characters), web interface over HTTPS, lockout after failed attempts. The connection to the camera is encrypted too and secured with a camera password (see [Security](#security))
- **Connect cameras via USB**: FloraSpec flashes the firmware itself (from a Raspberry Pi too) and gives every camera its own keys and its own password that nobody ever sees;
- **All image sliders** per camera (exposure, night mode, brightness, contrast, colour, white balance …), matching the sensor, with a test photo; shows which camera is connected; **live view** for aligning the camera right inside FloraSpec
- No cloud, no account with anyone, everything stays on your computer

## Hardware requirements

| Part | Notes |
|---|---|
| **ESP32 camera module** with Wi-Fi | Tested with an **ESP32-S3 CAM (N16R8, 16 MB flash, 8 MB PSRAM) with OV3660 sensor**. Other ESP32-CAM boards (e.g. AI-Thinker ESP32-CAM with OV2640) should work too. PSRAM is needed for high resolutions. |
| **Firmware** | The FloraSpec firmware from this repository (encrypted, with camera password). Espressif's *CameraWebServer* example works in a pinch, but unencrypted. See below. |
| **USB power supply** for the camera | 5 V, at least 1 A recommended. Use a short, thick cable: thin or long cables can let the voltage drop during photos and Wi-Fi peaks, and the ESP32 then hangs. |
| **Holder** | The camera must be mounted **fixed, straight above the plant**. If it moves, the measurement jumps. |
| **Computer** in the same Wi-Fi/LAN | Runs FloraSpec. Linux (tested on Linux Mint 22) or Windows 10/11 (installer, see [Windows](#windows)). A Raspberry Pi works too, see [Raspberry Pi](#raspberry-pi). |
| *Recommended:* constant light | A grow light gives far steadier measurements than changing daylight. |

### Software

- Python 3.8 or newer
- openssl (almost always already there on Linux; for HTTPS and the camera certificates)
- esptool, to connect cameras via USB: `sudo apt install esptool` (Windows: included in the installer)
- Pillow: `sudo apt install python3-pil` (Windows: included in the installer)
- Nothing else: no OpenCV, no numpy, no web framework.

### Setting up the camera

**The camera is connected in FloraSpec – via USB, with one click.** FloraSpec ships the ready-made firmware ([`firmware/FloraSpecCam`](../firmware/FloraSpecCam)) and flashes it itself. No Arduino, programming or command line needed, and it works on a Raspberry Pi too.

0. Once, at the bottom of the page under **📶 Cameras' Wi-Fi**, enter Wi-Fi name and password. **📡 Find networks** lists the networks the computer sees. A tap fills in the name; 5 GHz-only networks are greyed out because the camera only supports 2.4 GHz. **👁 Show key while typing** helps with long keys. The password is only stored encrypted and never shown again; changing and deleting requires your FloraSpec password.
1. Plug the camera into the computer running FloraSpec with a **data cable** (pure charging cables don't work).
2. In FloraSpec, **🏠 All cameras → 🔌 Connect camera via USB**. The page lists plugged-in devices that can be an ESP32 camera.
3. **🔍 Check**: FloraSpec reads chip, memory and MAC address – nothing is written.
4. Choose whether it is a **new camera** or **replaces/renews** an existing one, enter the network name (`floraspec-cam1`, `floraspec-cam2` …), confirm erasing, enter your FloraSpec password and **⚡ Erase and connect**.
5. After 1–2 minutes it says “Done” and which sensor answered. Unplug the camera, connect it to its power supply and align it with **📹 Live view**.

**Security when connecting:**

- **New secrets for every camera:** FloraSpec creates its own key, a certificate and a random camera password. Afterwards the key exists **only in the camera**, the camera only knows the password's **hash**, FloraSpec stores the password encrypted and knows the camera's fingerprint from the start. No human sees or types the password, and the firmware file itself contains nothing secret.
- **Nothing happens on its own:** plugged-in USB devices are only listed. Only the device that was checked and explicitly confirmed is erased and flashed – and only if the same MAC address is still on the port. This requires being logged in **and** entering the FloraSpec password again – a device left logged in is not enough. Wrong entries count as failed attempts (same lockout as the login).
- **Lost or stolen?** Just connect a camera again: the old camera and its password are worthless afterwards.

Needed once on Linux and the Raspberry Pi: `sudo apt install esptool` and add the user to the `dialout` group (`sudo usermod -aG dialout $USER`, log in again). On Windows, esptool is included in the installer.

**BOOT button on the camera (firmware floraspec-10 or newer):**

- **Short press** (under 1.5 s) = **confirm**, e.g. “yes, connect this camera to FloraSpec”. The LED flashes briefly.
- **Press and hold**: from 2 s the LED blinks yellow, from **7 s it lights red** → release now = **factory settings**. Name, Wi-Fi, certificate, key, password hash, photo schedule and camera network are erased. **Firmware, stored photos (SD card or internal) and the error list stay.** Releasing before 7 s cancels.

**Without USB: connect a camera over Wi-Fi (firmware floraspec-10 or newer).** A camera without setup (new or after factory settings) enters **setup mode** – the LED blinks blue:

1. **Get it onto Wi-Fi** – two ways, both run at the same time:
   - **WPS:** press the WPS button on your router within 2 minutes (FRITZ!Box: Wi-Fi → Security → WPS quick connection, or the WPS/Connect button on the box).
   - **Bluetooth:** for 15 minutes from your phone, e.g. with Espressif's **“ESP BLE Provisioning”** app (Android/iOS): pick device **PROV_FloraSpec_…**, user `wifiprov`, password = the camera's **Bluetooth code** (from floraspec-16 every camera has its own; it is shown under **🩺 Device status** in the camera's tab and stays the same after a factory reset; for a camera that was never connected it only appears in the USB output as `FLORASPEC-BLE-CODE:…`. Older firmware: password `floraspeccam`, up to `planty-11` **PROV_Planty_…** with `plantycam`), then enter Wi-Fi name and password. The FloraSpec app will do this itself later.
   - Window expired (short blue blink every 3 s)? Press BOOT briefly – it starts over.
2. Once on Wi-Fi the **LED stays blue**. The camera has created its own key and certificate – the key never leaves it.
3. In FloraSpec **🔌 Connect camera** → card **📶 New camera on Wi-Fi**: the camera shows up as `floraspec-neu-xxxx`. **Select** it, enter spot and network name, your FloraSpec password, **Connect**.
4. **The LED blinks green: now briefly press BOOT.** Only then does the camera take the name and password and restart as a normal FloraSpec camera (3 minutes, otherwise nothing happens).

Security: when you select the camera, FloraSpec remembers the fingerprint of its certificate and only sends the name, the LED choice and the hash of a new random password. Without the button press on the camera nothing is applied – so nobody on your Wi-Fi can sneak in a foreign camera or “snatch” a new one unnoticed. While one request is waiting, the camera rejects any other. The Bluetooth password is fixed and public on purpose: it encrypts the connection but does not replace the button press.

The firmware offers:

- **encryption**: the camera only speaks HTTPS with its own certificate. FloraSpec refuses any other device at that address
- **camera password**: without the password the camera delivers neither photos nor settings. There is **no web page and no live stream on the camera** – live view and all image sliders are in FloraSpec
- fixed network name, e.g. `https://floraspec-cam1.local`
- **self-healing**: a watchdog restarts the camera if it hangs, and it restarts after 60 s without Wi-Fi (instead of hanging until you unplug it)
- **restart diagnosis**: `/status` also reports uptime and the reason of the last restart. FloraSpec writes every restart to its log, e.g. "Grund: Spannungseinbruch" (brownout = power supply or cable too weak)
- the LEDs can be switched off

Suitable cameras: ESP32-S3 with 16 MB flash and 8 MB PSRAM (e.g. “ESP32-S3 CAM” N16R8, pinout like ESP32-S3-EYE, sensor OV3660/OV2640/OV5640). **For developers:** the ready-made firmware in `firmware/bin/` is created with `python3 firmware/kamera.py bauen` (needs `arduino-cli` with the esp32 board package 4.0.0). Name, Wi-Fi, certificate, key and password hash are not in the firmware but in a separate flash partition (“floraspec”) that FloraSpec writes when connecting (layout in `konfig.cpp`).

The firmware is based on Espressif's example and is licensed under the **Apache License 2.0** ([`firmware/LICENSE-APACHE-2.0.txt`](../firmware/LICENSE-APACHE-2.0.txt)), not under the license of the rest of FloraSpec. The changes are listed at the top of `FloraSpecCam.ino` and `app_httpd.cpp`.

**Old firmware or Espressif's example:** cameras with an `http://…` address keep working, but unencrypted and without a password – the settings then show a warning. To switch, connect the camera again via USB (as “replaces” for its spot).

## Installation

```bash
git clone https://github.com/artetremo-cell/floraspec.git
cd floraspec
./install.sh               # desktop shortcut + menu entry
./install.sh --autostart   # optional: also run in the background after every login
```

Double-click **FloraSpec** on the desktop. FloraSpec starts (if not already running) and opens **https://localhost:8090** in your browser.

Without the installer: `python3 floraspec.py`, then open https://localhost:8090.

On the first visit the browser warns that the connection is not secure. That's because FloraSpec issues its own certificate – no public authority (e.g. Let's Encrypt) issues certificates for home-network addresses like `localhost`, `….local` or `192.168.…`. The connection is encrypted all the same. **To make the warning go away for good:** install FloraSpec's certificate once per device – see [Install certificate](#install-certificate-no-browser-warning). Until then: **Advanced → Accept the risk and continue** (Firefox) or **Advanced → Proceed to localhost** (Chrome). Then you choose a **username and password** (see [Security](#security)).

> FloraSpec only measures while it is running. Without `--autostart` it runs from the double-click until you log out or restart.

### Windows

**Easiest: the installer.** Download `FloraSpec-Setup-<version>.exe` from [Releases](https://github.com/artetremo-cell/floraspec/releases) (currently a **beta**) and run it (Windows 10/11, 64-bit). Python, Pillow, esptool and everything else are included – nothing else to install.

- Windows may show **"Windows protected your PC"**: the installer is not (yet) signed with a code-signing certificate. Click **More info → Run anyway**.
- The installer offers to **install FloraSpec's certificate** (leave it ticked, Windows asks once – confirm with “Yes”). Then Edge and Chrome stop warning. Later you can also do it via Start menu → **FloraSpec – install certificate**.
- The installer asks for the **language** (German/English) and the **folder**. Without admin rights it installs for you only (`%LOCALAPPDATA%\Programs\FloraSpec`); with admin rights you can choose "for all users" (`Program Files`).
- Options: **desktop shortcut** and **start automatically at sign-in** (recommended – FloraSpec only takes photos while it is running). The Start menu gets *FloraSpec*, *Stop FloraSpec*, *FloraSpec data folder*, *reset login* and *uninstall*.
- Your **data** (settings, login, measurements, photos, cycles) lives in `%LOCALAPPDATA%\FloraSpec`, separate from the program: updates keep it. On uninstall you are asked whether to delete it (default: keep). Daily photos go to your *Pictures* folder (also if it is in OneDrive).
- **Update:** in FloraSpec under *⚙ Settings › 🛠 Maintenance* (checks only when you click, verifies the file, restarts afterwards) – or run the newer installer yourself. A running FloraSpec is stopped and started again.
- **Wi-Fi access** (⚙ Settings › 👥 Accounts & access › 📶 Wi-Fi access): when you switch it on, Windows asks once whether *Python* may communicate on networks – allow *private networks*.
- Desktop notifications appear in the Windows notification area. The camera address `https://floraspec-cam1.local` works on Windows 10/11; if not, enter the camera's IP address (see your router).
- Forgot your password: Start menu → *FloraSpec – reset login*.

**Without installer (from source):** install Python 3.11+ from [python.org](https://www.python.org/downloads/) (tick **"Add python.exe to PATH"**), then `py -m pip install pillow cryptography esptool` and in the FloraSpec folder `py floraspec.py --oeffnen`. Data then lives next to `floraspec.py`. Build the installer yourself: `powershell -ExecutionPolicy Bypass -File windows\bauen.ps1 -Version 1.0.0` (needs Inno Setup 6, installed automatically if missing).

### Raspberry Pi

FloraSpec only needs Python and Pillow and runs well on a Raspberry Pi – e.g. as a quiet always-on box on a shelf, in the greenhouse or in the club house.

**Which Pi?** A Pi 4 or Pi 5 is ideal, a Pi 3B+ or Zero 2 W is enough too. 512 MB of RAM is enough (FloraSpec uses about 60–70 MB). Analysing one photo takes about 0.2 s on a fast PC, so roughly 1–1.5 s on a Pi 4 and 2–4 s on a Pi 3B+ / Zero 2 W (estimated) – no problem with one photo every 30 minutes. "Re-measure all photos" takes correspondingly longer: for a 3-month cycle (about 4,300 photos) about 1–2 hours on a Pi 4 – it runs in the background, photos and the web interface keep working. We don't recommend the very first Pi or the first Pi Zero, they are too slow.

**Operating system:** Raspberry Pi OS (with or without desktop), "Bookworm" (Python 3.11) or "Trixie" (Python 3.13) – Python is already included. HTTPS needs `openssl`, which is preinstalled.

**1. Install** (in a terminal or via SSH):

```bash
sudo apt update
sudo apt install -y git python3-pil esptool
sudo usermod -aG dialout $USER     # connect cameras via USB; log in again afterwards
git clone https://github.com/artetremo-cell/floraspec.git
cd floraspec
```

**2. Make it reachable from your PC or phone.** By default the web page can only be opened on the computer FloraSpec runs on. For a **fresh install**, before the first start:

```bash
echo '{"web_adresse": "0.0.0.0", "kameras": []}' > config.json
```

If FloraSpec is already running, it's easier in the web page under **⚙ Settings › 👥 Accounts & access › 📶 Wi-Fi access** (or set `"web_adresse"` to `"0.0.0.0"` in `config.json` and restart FloraSpec). The page is then at **https://raspberrypi.local:8090** (or `https://<name-of-the-pi>.local:8090` or `https://<ip-address>:8090`), with login. Still, only use it in your home network and do **not** forward a port in your router. Telegram still works, it only sends outwards.

**3. Start automatically.**

```bash
./install.sh --autostart
sudo loginctl enable-linger $USER
```

The first command sets FloraSpec up as a background service. The second one makes it start **right at boot**, even if nobody logs in (important when the Pi runs without a screen). Useful commands:

```bash
systemctl --user status floraspec      # is it running?
journalctl --user -u floraspec -f      # watch the log live (Ctrl+C to stop)
systemctl --user restart floraspec     # restart
```

**4. Update:** in the browser under *⚙ Settings › 🛠 Maintenance* (only at the push of a button, fetches the verified version from GitHub and restarts) – or by hand:

```bash
cd ~/floraspec && git pull && systemctl --user restart floraspec
```

**Tips for running it 24/7**

- **Power supply:** Use the official power supply (or an equally strong one). Weak power supplies are the most common cause of crashes and broken SD cards.
- **SD card:** Use a brand-name card (A1/A2), or better a USB SSD. FloraSpec writes its files in a way that a power cut doesn't damage them. Should a state file ever be broken anyway, FloraSpec puts it aside as `….kaputt` and carries on.
- **Storage:** One measurement photo is about 100 KB, that's roughly 4–5 MB per day and camera (with a photo every 30 min), so about 400 MB for a 3-month cycle, plus one daily photo per day. The [storage warning](#storage-space) tells you in time. Under **⚙ Settings › 📷 Camera › Retention** you can delete old measurement photos automatically or with a button.
- **Without a desktop** there are no desktop notifications: set up [Telegram](#warnings-on-your-phone-telegram) for warnings on your phone.
- Without a desktop the daily photos go to `~/Pictures/FloraSpec/<camera name>` (can be changed in the settings).
- The camera address `https://floraspec-cam1.local` works out of the box on Raspberry Pi OS.
- **Clock:** a Pi has no battery-backed clock. After switching on, FloraSpec waits for the time to be set from the internet before the first photo (at most 10 minutes) so photos don't get a wrong time. The web interface is available right away.

## Usage

### First start

**First your own login:** log in with user `admin` and password `admin` – this works only once, only for 60 minutes after the start and only until you immediately create your own account with username and password. That makes you the **boss**, and you can do everything. You only need other accounts and roles if someone else should join ([Team](#team-boss-and-roles)). Nothing else works before that, no Wi-Fi and no camera. So do it right after the start, so nobody on the network beats you to it.

Then the **setup wizard** opens and goes through all settings once:

1. **Camera**: name (e.g. "Kitchen windowsill") and address
2. **Cycle and plants**: how many plants the camera sees (1–16) and their names
3. **Light**: when the light switches on and for how many hours (24/0 to 6/18)
4. **Photos**: interval, time and folder of the daily photos
5. **Retention**: after how many days working photos and daily photos are deleted (0 = never)
6. **Warnings**: what should be reported
7. **Detection**: the defaults usually fit

Then you get a fresh photo: **align the camera**, press **Neues Foto** (new photo) and **click the centre of each plant** (optional with one plant). **Fertig – Messung starten** takes the first photo; from then on FloraSpec measures by itself.

Check the right picture on the overview: every plant should be coloured in its colour, nothing else.
- Too little detected → lower the *Grün-Schwelle* (green threshold) in the settings, e.g. 0.04
- Soil or pot detected → raise it, e.g. 0.08
- A plant "nicht gefunden" (not found) → **🌱 Cycle › Re-mark plants**

The growth figure becomes meaningful from the second day on.

### Several plants per camera

If a camera sees several plants, each plant owns the green area under its mark (or the nearest one). The overview shows all plants together at the top and each plant below, with its own colour, curve and status.

Once two plants have grown so far that their leaves touch in the picture, FloraSpec can no longer tell which leaf belongs to which plant. From then on only their **combined leaf area (total mass)** counts. The total curve at the top continues normally; only the individual curves end. FloraSpec reports this once. If the plants separate again (e.g. because you move them apart), individual values come back automatically.

### Several cameras

The start page shows all cameras. New cameras are added via **🔌 Connect camera via USB** (see [Setting up the camera](#setting-up-the-camera)), each with its own name (`floraspec-cam2`, `floraspec-cam3` …). Every camera has its own settings, cycles, log and daily photo folder. Data of `kamera-2` lives in `daten/kameras/kamera-2/`.

### Moving the camera

As the plant grows, the camera has to go higher at some point. After that the plant looks smaller in the picture, and the curve would drop. To avoid this:

1. **Before touching the camera**, press **📷 Kamera umhängen** on the overview page and then **Umhängen starten**. FloraSpec takes 3 photos from the old position and pauses the automatic photos.
2. Move and align the camera (check it with **📹 Live view** on the page). While the camera is being moved, a notice is shown at the top of every page.
3. Press **Fertig** in that notice, mark the plants again on the fresh photo and press **Fertig – Kamera umgehängt**. You can add a note, e.g. "20 cm higher", and reset the measuring area. FloraSpec takes 3 photos from the new position and compares them with the 3 photos from before (median each). The ratio is the scale factor. All later values are multiplied by it, so they stay comparable with camera position 1. Automatic photos continue.

Changed your mind? **Abbrechen – nicht umgehängt** simply resumes. If you forget to press "Fertig", FloraSpec finishes the move automatically after 2 hours (if the camera was not moved, the scale factor is simply about ×1.0).

The cycle keeps running. The raw values in `messungen.csv` are never changed. The CSV download contains two extra columns, `kamera_position` and `flaeche_umgerechnet`. If the light is off when you move the camera, FloraSpec calibrates with the next photos taken with the light on. You can move the camera as often as you like. The page lists all positions with their scale factor.

### Replacing a camera

If a camera breaks (or you want a better one), press **🔁 Kamera tauschen** on the overview page. FloraSpec pauses the automatic photos and opens **Connect camera via USB** with this camera as the target. The new camera takes the place of the old one. Then continue as when moving the camera: mount, align, **Fertig**, mark the plants. FloraSpec calibrates the scale of the new camera and the curve continues without a jump. Until the new camera is connected, FloraSpec waits without a time limit. If the old camera only delivered unusable photos at the end (0 % leaf area), the previous scale is kept.

### Assigning and deleting cameras

Any camera can be given to another place at any time: **🏠 Overview › All cameras › (camera) › 🔀 Assign/delete** (or under ⚙ Settings › 📷 Camera › **Replace & move**). A *place* is a cycle or Freecam with all its data; the *camera* is the device. Possible targets:

- **another place**: both swap their cameras, nothing is lost. If a cycle is running there, recording pauses as with a camera swap until the new camera is aligned (it continues automatically after 2 hours at the latest).
- **a new cycle** or **a new Freecam**: FloraSpec creates a new place. The old place keeps its data but has no camera anymore. **Bring a camera here** gives it one again.

Typical case: a new camera was connected via USB and isn't part of any cycle. On its overview choose **Assign camera to an existing cycle**, pick the cycle and tick "delete the place afterwards". The cycle then takes over the new camera and the old one disappears from FloraSpec.

**Several cameras for one plant**: when a plant grows out of the frame, add another camera. The target **additionally at <cycle>** makes it an *extra camera*: a Freecam whose photos also appear on the cycle's overview. It takes photos at the cycle's interval and not while the cycle's light is off. Measuring and warnings stay with the main camera. **Make main camera** swaps the two cameras, which are then re-aligned like after a camera swap. The assignment can be changed at any time in the Freecam settings.

**Delete place** removes a place and its camera. It needs the FloraSpec password, and for a running cycle an extra confirmation. All data (cycles, measurements, diary) is first moved to `sicherungen/geloeschte-kamera-<name>-<time>`. Daily photos in the archive folder stay where they are.

### Freecam

A camera without a cycle: just the **live view** and, if you like, **scheduled photos** (every minute up to once a day), e.g. as a surveillance camera. Choose it when connecting a camera via USB ("What is the new camera used for?") or on the "New cycle" page of a camera without a running cycle. The photos (full resolution) are stored in the chosen folder, one subfolder per day (`YYYY-MM-DD/HH-MM-SS.jpg`). They are only deleted if you set "Delete photos after … days". If the camera stops responding, FloraSpec warns you like for any camera. Switching back to a plant camera is in the settings.

### Logo and background

**Own logo:** at the top left of every page there is a round frame – with the FloraSpec logo by default. Under **⚙ Settings › 🖌 Appearance › 🖼 Logo & background** you can put your own picture in it (a photo of your plant, a club logo …; cropped round, shrunk to 512 pixels and stored without metadata), go back to the FloraSpec logo or switch the frame off completely. Your own picture is only visible after logging in.

**Background:** Under **⚙ Settings › 🖌 Appearance › 🖼 Logo & background**: the FloraSpec pattern (default), your own picture (fill, tiled or once in the middle, e.g. a logo) or no background, plus the strength. Uploaded pictures may be at most 15 MB. FloraSpec shrinks them to at most 2560 pixels and stores them without location data or other metadata. Your own picture is only visible after logging in.

### Finishing a cycle and starting a new one

Under **⚙ Settings › 🌱 Cycle & plants › Finish cycle** you can give the finished cycle a name (pre-filled with the name from the setup). The date range is added automatically, e.g. `Seedling 1 – 2026-12-03 bis 2027-02-15`. This

- moves the measurements, working photos and settings of the cycle to `daten/kameras/<id>/grows/<name>/`,
- moves the daily photos in your daily photo folder into a subfolder `<name>/`,
- stops the camera until you have **set up the new cycle**. The wizard then only asks for plants and light schedule; the other camera settings stay.

Nothing is deleted. Earlier cycles are listed under **📦 Cycles** (see [Downloading and deleting cycles](#downloading-and-deleting-cycles)).

### Finished a cycle by accident?

Under **📦 Cycles**, press **Fortsetzen** (resume) next to the cycle. FloraSpec moves its measurements, working photos, daily photos, warnings, plants and light schedule back and keeps measuring. Measurements taken since the cycle was finished are appended. If there are two daily photos for one day, the one closer to the daily photo time stays; the other is renamed `YYYY-MM-DD (ersetzt).jpg`.

### Downloading and deleting cycles

**📦 Cycles** (in each camera's menu) lists all cycles of this camera: the running one and the finished ones, with name, time span, number of days and measurements, and the space they take up. The list can be sorted newest or oldest first, by name or by size (your browser remembers the choice).

- **⬇ ZIP** downloads a cycle completely: measurements (raw as `messungen.csv` and with the camera conversion as `messwerte_umgerechnet.csv`), measurement photos (`fotos/`), daily photos (`tagesfotos/`), diary with photos, warnings and settings (`grow.json`). The ZIP is packed while it downloads, so it needs no extra disk space (no problem on a Raspberry Pi either). With many photos it takes a while.
- **Download everything** packs all cycles of the camera into one ZIP, each in its own folder.
- **CSV** downloads the measurements only.
- **Fortsetzen** (resume) brings a finished cycle back (see above).
- **🗑 Delete** removes a finished cycle **permanently**: measurements, measurement photos, diary and its daily photos. You get a warning first, because gone is gone. Best download it as ZIP before. The running cycle can't be deleted here.

**Downloading to your phone or laptop over Wi-Fi:** tick the box under **⚙ Settings › 👥 Accounts & access › 📶 Wi-Fi access** and save. FloraSpec restarts briefly and is then reachable in your whole home network, e.g. at `https://<computer-name>.local:8090` or `https://<ip-address>:8090` (both are shown on the page). Only someone who knows the username and password gets in. Still, only use it in your home network and don't forward a port in your router. On the phone you get the same certificate warning as above on the first visit – [install the certificate](#install-certificate-no-browser-warning) once and it's gone. If you don't want this permanently, switch it off again after downloading. If the computer runs a firewall (e.g. `ufw`), port 8090 must be allowed in the home network.

### Warnings on your phone (Telegram)

FloraSpec can send every warning to your phone through your own Telegram bot, together with the photo it is about (e.g. "12 % of the plants are yellow – please take a look"). It also reports when the camera stops responding and when it is back. This works **outbound only**: FloraSpec sends the message to Telegram, Telegram delivers it. FloraSpec stays unreachable from outside, nothing needs to be opened in your router.

**The boss (or whoever has the “System” right) sets up the bot once:**

1. In Telegram, open **@BotFather**, send `/newbot`, choose a name and a username (ending in "bot"). BotFather replies with a **token**.
2. In FloraSpec, enter the token under **⚙ Settings › ⚠ Alerts & messages › 📨 Telegram** and save.

**Who gets what** is decided by the boss (or whoever may manage members) under **👤 Account → Team & roles**: expand 📱 at each account.

- **🌱 Plants:** leaves turning yellow, leaf area jumps, plants grown together, light off, morning light check – for everyone caring for the plants.
- **🔧 Technical:** camera unreachable/back, unknown camera certificate, scale uncertain after moving the camera, storage, many failed logins, access set up – for everyone looking after the tech.
- Each message can also be chosen individually, plus the **cameras** messages come from (storage and logins don't concern a camera).
- Without a selection, the boss and roles with the “Cameras” or “System” right get everything, everyone else the plant messages.

**Each person connects their own Telegram:** on their own account page (click the name, top right) **Connect Telegram** – or the boss creates a **connect link** in the account list and sends it to the person. Open the link on the phone, tap **Start** in the bot, done (FloraSpec notices within a few seconds). The link is valid for 7 days and connects exactly this account.

**Send test message** (settings) goes to your own connected Telegram, with the camera's latest photo.

Token and chats are stored only encrypted in `config.json`. If the internet is briefly down, FloraSpec retries three more times (over about 12 minutes). If you set up a chat before December 2026: it now belongs to the boss account and still gets everything.

### Storage space

Under **⚙ Settings › ⚠ Alerts & messages › 💽 Storage space** you can see how much space is free on the drives FloraSpec writes to (data folder and daily photo folders). FloraSpec checks this every 5 minutes and warns at the top of every page, as a desktop notification and – if set up and the internet is available – via Telegram:

- **Storage low**: less free than set (default 2 GB), can be switched off.
- **Storage full**: less than 200 MB free – soon no more photos can be saved. A separate warning, can also be switched off.

Each level warns once. The warning goes away by itself as soon as there is enough space again. The setting applies to all cameras.

To make room, go to **⚙ Settings › 📷 Camera › Retention**: it shows the number and size of the measurement photos of the running cycle, with three buttons: delete **all except the last 24 h**, **all except the last 7 days**, or **all**. The measurements are kept. Daily photos, diary and finished cycles are not touched. Deleted measurement photos can no longer be viewed or re-measured, though.

### Your own language

All texts of the web page, the warnings and the Telegram messages are in `sprachen/<code>.json` (`de.json`, `en.json`). To add a language:

1. Copy `sprachen/en.json`, e.g. to `sprachen/fr.json`.
2. Set `_name` to the name of the language (e.g. `"Français"`) and translate the texts. Placeholders like `{n}` or `{bot}` stay exactly as they are. Some texts contain HTML (`<b>`, `<a …>`), keep that too.
3. Check: `python3 floraspec.py --sprachen-pruefen` shows for each language which texts are missing and where placeholders do not match.
4. Reload the web page: the language appears in the selector in the header (changes to the files apply immediately, no restart needed).

If a text is missing in a pack, FloraSpec uses the English one, then the German one. The log (`floraspec.log`) stays German, it is meant for troubleshooting. New language packs are welcome as pull requests. Language files contain HTML, so only use packs from a trusted source.

### Image and exposure

Under **⚙ Settings › 📷 Camera › Image & exposure** you find all the sliders of the camera's former web page – **separate for each camera**, saved permanently and sent to the camera before every photo (even after the camera restarts):

- **Exposure:** automatic with correction (darker/brighter), night mode and maximum gain, or manual with fixed exposure time and gain – fixed values make measurements under a grow light especially consistent
- **Image:** brightness, contrast, saturation, sharpness, noise reduction, JPEG quality, photo resolution
- **Colour:** automatic white balance, white balance mode (helps under purple LED light), effects (display only: FloraSpec lays them as a filter over photos and the live image; the photo itself and the measurement stay unchanged)
- **Advanced:** mirror, flip, lens and gamma correction, pixel defect correction, DCW

At the top it shows which camera is connected (name, sensor, chip, Wi-Fi strength, firmware). Sliders and ranges adapt to the sensor (OV2640, OV3660, OV5640). **📷 Test photo with these values** shows the result before saving, **↺ All to default** restores the camera's start values. On an **OV5640** saturation starts at **+2** (with the general −2 its picture is so pale that bright leaf spots aren't recognised as green); this applies to newly detected cameras, values you saved yourself stay.

### Sharpness & focus

*⚙ Settings › 📷 Camera › 🔍 Live view & focus* (“Settings” right):

- **Live measurement:** FloraSpec keeps fetching pictures and measures the edge sharpness inside the yellow frame (around the marked plants, otherwise the centre). Big value, a bar up to the best value measured so far and a trend (↑ sharper / ↓ blurrier) – so you can adjust a **fixed lens by hand** precisely. Step-by-step guide in the **❓ FAQ**.
- **Autofocus** (only cameras with a focus motor, e.g. **OV5640 AF**; the OV5640 is also sold without one, then press **Has no focus motor**; camera firmware **floraspec-6** or newer – connect older cameras again via USB): FloraSpec moves the lens step by step, measures the sharpness each time and takes the best position (contrast autofocus, about 30 s). Modes: **Automatic** (refocus once a day while the light is on), **Fixed** (position via slider, moves the lens right away) or **Off**. The position is set before every photo. The firmware drives the lens motor directly via the sensor's registers (without the manufacturer's autofocus firmware). *New and so far only tested with a simulated camera.*

### Updating the camera firmware

FloraSpec ships the matching camera firmware, including with every FloraSpec update. If a camera runs an older version, its overview shows a notice. Under **⚙ Settings › 📷 Camera › 🔄 Firmware** you install the new version **over Wi-Fi** (camera firmware floraspec-7 or newer, FloraSpec password required). The camera verifies the checksum and the **signature** (from floraspec-16 it only accepts firmware signed with the key of the FloraSpec releases – even someone who knows the camera password cannot push foreign firmware to it), restarts and reports back with the new version. Name, Wi-Fi, keys and photos in the camera storage are kept. Connect older cameras via USB once. If a FloraSpec update brings new camera firmware (for cameras and sensors attached to them), the update page says so and lists the affected cameras. *Tested on two real cameras (floraspec-7 → floraspec-8).*

### Device status

**🏠 Overview › 🩺 Device status** (or **⚙ Settings › 📷 Camera › 🩺 Device status**) has one tab per device. **Cameras** (firmware floraspec-9 or newer) report chip temperature with the peak of the last 24 hours, Wi-Fi signal, Wi-Fi drop-outs with the last reason, uptime and the reason of the last restart, free RAM, the photo storage (SD card or internal), their job (growcam/freecam/tracker, network, “taking photos on its own”) and the **latest 20 errors**. The error list survives restarts on the camera, so you can see afterwards e.g. a brownout during the night or requests with a wrong password (with the sender's IP). FloraSpec **estimates the power draw** from what is switched on (≈ 1 W). An **INA219** module in the 5 V line, connected to two free pins (GPIO 1, 14, 21, 41, 42 or 47), measures it exactly. The **FloraSpec** tab shows version, uptime, RAM, load, temperature and disk space of the computer and the latest errors from the log. 🟢 fine · 🟡 keep an eye on it · 🔴 take care. *Tested on two real cameras; INA219 only without a module (reported cleanly as “not found”).*

### Camera photo storage

Camera firmware **floraspec-7** or newer (re-flash older cameras via USB). If FloraSpec can't be reached (PC off, Wi-Fi down …), the camera keeps taking photos by itself and skips the dark hours. It starts once FloraSpec has been silent for one photo interval plus 15 minutes. Every 5 minutes FloraSpec sends it the current plan (time, interval, resolution, light times), which doubles as a heartbeat.
- **With a microSD card:** same rate as FloraSpec. Optionally **"keep on the SD card"**: photos stay on the card, and FloraSpec still fetches each one only once.
- **Without a card (emergency mode):** internal storage (8 MB), at most 1 photo per hour. From 80 % usage each new photo replaces the oldest, so the storage never overflows.
- When FloraSpec is back, it fetches the photos, analyses them like its own (without belated warnings), inserts them at the right spot in the measurement series and then deletes them on the camera.
- **Time:** Each photo carries the camera's restart number and uptime in its EXIF header. After a restart, FloraSpec works out the real capture time from these and corrects it in the photo (with "keep", on the card too). Estimated times are noted in the log.
- **Camera always takes the photos itself** (SD card only): FloraSpec then takes no photos of its own; the camera shoots to the card at the set rate and FloraSpec fetches them every few minutes or right after it starts. So FloraSpec doesn't need to run all the time – everything is caught up at the next start. FloraSpec passes exposure and image settings to the camera at every sync; autofocus doesn't run in this mode. Without a card FloraSpec automatically takes the photos itself again.
- Controls under **⚙ Settings › 📷 Camera › 💾 Memory card**: on/off, keep, "Fetch now", "Delete all photos on the camera".
- SD slot: diymore/Freenove ESP32-S3 CAM (1-bit mode, GPIO 39/38/40). *Detected on two real cameras (microSD 4 GB).*

### Update & backup

*⚙ Settings › 🛠 Maintenance* (“System” right):

- **Check for updates** asks GitHub for the newest version – only when you click. FloraSpec never checks or installs anything by itself.
- **Authenticity:** FloraSpec asks via the fixed number of the original repository (a copy or a redirected name would have a different one), only via HTTPS with a verified certificate and only at GitHub addresses. The Windows installer must have exactly the SHA-256 checksum GitHub lists for it and must have been uploaded by the project. With a `git clone` (Linux, Raspberry Pi) the fetched version must be exactly the commit GitHub lists for the release; it only fast-forwards – own changes are never overwritten.
- **Installing** needs your FloraSpec password. Windows: the installer runs with a small progress window and restarts FloraSpec afterwards. Linux/Pi: FloraSpec restarts after the update.
- **Backup:** a good idea before updating. Download it as a ZIP (with or without working photos) or tick the box to have one made automatically before the update (`<data folder>/sicherungen/`, never deleted automatically). It contains settings, accounts, cameras, Wi-Fi, measurements, diary, cycles – including encrypted passwords with their key, so keep it safe. Restore: stop FloraSpec, copy `config.json` and `daten/` from the ZIP into the data folder, start it.
- **Switching from Planty healthcare** (the old name until December 2026): the update button of a Planty version can't find FloraSpec (it still expects the old repository name) – update once by hand. Windows: download `FloraSpec-Setup-….exe` from the [releases](https://github.com/artetremo-cell/floraspec/releases) and run it. Linux/Pi: run `git pull` in the program folder, then `./install.sh` (replaces the old `planty-healthcare` service with `floraspec`). Data, login, cameras and daily photos stay where they are; afterwards the update button works again. Cameras with `planty-…` firmware keep working, the number simply counts on (`floraspec-12` follows `planty-11`).

### Modules: switch on what you need

FloraSpec consists of a basic program (plants, workspaces, light, diary, calendar, accounts) and modules. Under **⚙ Settings → 🧩 Modules** you can switch each one off and on again; FloraSpec then restarts briefly. Your data is kept.

- **Setup assistant “What do you have?”:** asks about camera, sensors, power sockets etc. on first start and switches on the matching modules. You can open it again on the modules page at any time.
- **Dependencies:** free cam, tracker, pruning, smoke/flames and camera network need the camera module. When switching off, FloraSpec tells you what stops working too; when switching on, whatever is needed is switched on as well.
- **Without the camera module** every place is a cycle without a camera: diary, climate and calendar keep working, old photos and measurements stay.
- **Module catalog:** **Load catalog** fetches the list of official add-on modules from GitHub – only when you press it. FloraSpec checks signature and checksum, installing needs your password. One example is the **Watering plan** (remembers per workspace when it was last watered); bundled modules can be updated individually this way too.
- **Third-party modules** only run after the boss has confirmed them with the password. Only install what you trust: a module can do everything FloraSpec can.
- If a module is damaged, a red notice appears at the top of every page.

### Help

At almost every section there is a small **?** (help for the current page is in the ❔ Help menu). It opens a window with help on the topic – what it does, when you need it, what to watch out for. **📖 All help topics** at the bottom of the window leads to the index. The texts live in the language files (`hilfe.*`).

### Team: boss and roles

Click your name (👤) at the top right → **Account** page. There you change your own login; below it is **👥 Team & roles**.

- **Boss:** whoever sets up FloraSpec is the boss and can do everything. Growing alone? Then you only see an **➕ Add role** button here – nothing else.
- **Roles** (up to 4, only the boss creates them): any name (e.g. *Gardener*, *Tech*, *Family*, *Watering*) and tick the rights. **Everyone may view:** overview, photos, live view, climate, diary, earlier cycles and calendar, plus their own things (profile picture, role description, password, Telegram, overview layout, confirming calendar tasks). The rights:

  | Right | allows |
  |---|---|
  | Write diary | add, edit, delete, pin entries |
  | Enter climate | enter and delete temperature/humidity by hand |
  | Handle warnings | acknowledge warnings, exclude photos, mark pests as “seen” |
  | Photo now | take a photo right away |
  | Download | cycles as ZIP, measurements as CSV, plant profiles |
  | Calendar tasks | create/delete appointments and tasks for others |
  | Run cycles | set up, finish, resume, delete cycles, mark plants, move the camera |
  | Settings | cycle and camera settings (light, image, focus, warnings, display reading, substrate, plant profiles) |
  | Cameras | add (USB), Wi-Fi, network, firmware, assign, swap, delete |
  | System | Telegram bot, Wi-Fi access, appearance, storage, language, update, backup, logs, stop |
  | Manage members | invite, move, delete people – only in roles that may not do more than one's own |
  | Stay logged in | stay logged in up to 7 days; without: log in every time, logged out after 30 min without use |

  Whatever an account may not do, FloraSpec hides, and FloraSpec also refuses such requests directly. Changes to a role apply immediately. A role can be deleted once nobody is in it. Only the boss may do a factory reset. A role can also be limited to **certain workspaces**: it then only sees and operates those with their cameras, and technical settings and accounts are locked for it. The fire alarm still goes to everyone.
- **Members** (up to 20 per role): at the role **➕ Invite person**, enter who it is for, confirm with your password. FloraSpec shows a **one-time code** (`XXXX-XXXX-XXXX-XXXX`), valid for 24 hours and only once. The person enters it on the login page under **Got a one-time code?** and sets username and password right away. Under **Change …** at the account: **New one-time code** (forgotten password), move **into role**, set the role description, **Delete** (logs out everywhere at once).
- **Hand over the boss position:** e.g. someone from IT sets everything up and then hands over to the person who runs it. The current boss chooses which role they move into; it only goes back if the new boss hands over again.
- **📜 Change log** (⚙ Settings › 🛠 Maintenance): every change to the settings with time, account, IP address and old → new. Passwords, tokens and account names only appear as “•••”. Visible with the “System” right.
- **Upgrading from older versions:** the oldest admin account becomes boss, other admins go into the role **Admin** (all rights), watchers into the role **Watcher** (view only). The old profiles (single/watcher/mega) no longer exist.

### Install certificate (no browser warning)

FloraSpec encrypts every connection. But no public authority such as Let's Encrypt issues certificates for home-network addresses (`localhost`, `<computer>.local`, `192.168.…`) – so FloraSpec has its **own small certificate authority**. Install it once on a device and the browser there stops warning, even when FloraSpec renews its server certificate by itself later.

- **Where:** page **🔏 Install certificate** (link on the login page, under 👤 Account → My login and under ⚙ Settings › Accounts & access › Wi-Fi access), address `/zertifikat`. It offers the file `floraspec-ca.crt`, its fingerprint and step-by-step instructions for Windows, Mac, Firefox, Chrome on Linux, Android and iPhone/iPad.
- **On the FloraSpec computer itself** it's one click (**Install on this computer**): Windows installs it for your user (asks once), on Linux FloraSpec installs it for Chrome/Chromium and Firefox (needs `sudo apt install libnss3-tools`). On Windows also via the installer or Start menu → **FloraSpec – install certificate**; by hand: `floraspec.py --zertifikat-eintragen`.
- **Safely restricted:** the certificate authority may only sign for this computer and private addresses (X.509 *name constraints*). It is not valid for banks, shops or other sites – even if someone stole its key (`daten/tls/ca-schluessel.pem`, readable only by your user).
- **Compare the fingerprint:** on other devices, compare it with the fingerprint the page shows directly on the FloraSpec computer before installing.
- **Install again** only after a factory reset or when the computer was renamed (FloraSpec then creates a new certificate authority).

### Security

- **First login `admin`/`admin`:** only works as long as no own login is set up (new installation or after a reset), only for 60 minutes after the start or reset, and allows nothing but setting your own login. While someone is setting up, FloraSpec does not accept `admin`/`admin` from any other device; afterwards it is gone. `admin` as the new password is refused. If someone beats you to it (admin/admin no longer works although you set nothing up): reset on the computer – that only works there, not over the network.
- **Login:** every account logs in with its own username and password. Passwords must be 8 to 256 characters long and contain letters, numbers and special characters, but not the username. Change them under **👤 Account → 🔐 My login** (enter the current password; your other devices are logged out).
- **Stay logged in** (boss and roles with this right; everyone else always logs in again and is logged out after 30 min idle): without the box the login ends when the browser is closed (at the latest after 12 hours of no use). With the box you stay logged in, but **at most 7 days**, then you have to log in again in any case. **Log out** at the top right, **Log out my other devices** under 👤 Account.
- **Failed attempts:** after 5 wrong logins FloraSpec waits 30 s, then longer and longer (up to 15 min). After 10 failed attempts you get a notification (desktop and Telegram). Every failed attempt is logged with its IP address. Only a correct login of the boss resets the counter (another account's does not – otherwise it could be used to get around the lockout); otherwise failed attempts expire after 24 h without a new one.
- **Forgot the password:** the boss (or whoever may manage members) gives you a new one-time code. On the computer running FloraSpec: `python3 floraspec.py --zugang-zuruecksetzen` – with a username that account gets a new password, Enter removes the boss account and enables the first login `admin`/`admin` (whoever logs in that way is the new boss). Roles and members stay, all devices are logged out.
- **HTTPS:** the web interface is encrypted (TLS 1.2/1.3, only ECDHE with AES-GCM or ChaCha20). The server certificate is issued by FloraSpec's own certificate authority, restricted to this computer (`daten/tls/`, created on first start, renews itself) – [install it](#install-certificate-no-browser-warning) once per device and no browser warns any more. Anyone opening `http://` is redirected.
- **Camera:** with the FloraSpec firmware the connection to the camera is encrypted too and protected by the camera password. If a device with a different certificate answers at the camera address, FloraSpec stops taking photos and warns. When connecting via USB, FloraSpec records the new fingerprint itself. Only if the camera was flashed outside FloraSpec: press **Trust new certificate** at the camera in the settings.
- **Connection to the camera:** TLS 1.2 with ECDHE (forward secrecy) and AES-256-GCM, certificate pinned by fingerprint, camera password with 256 bits of randomness. Anyone listening on the Wi-Fi only sees encrypted data; a device posing as the camera is refused. FloraSpec does not accept answers over 16 MB or pictures over 60 megapixels (no memory overflow from a foreign device).
- **Limits, honestly:** anyone who gets **hold of a camera** can read its memory via USB – it contains the Wi-Fi password and the key of that one camera (not the camera password, only its hash). So: put the cameras into their **own guest or IoT Wi-Fi** and replace a lost camera by connecting a new one (the old one becomes worthless). And: anyone with access to the user account of the computer running FloraSpec can also get `daten/geheim.key` – so protect that computer well.
- **Stop / restart FloraSpec:** **⚙ Settings › 🛠 Maintenance → ⏹ Stop & restart** stops or restarts FloraSpec, only with your FloraSpec password. Photos in progress are finished first. As an autostart service (Linux/Pi) FloraSpec then stays off until you run `systemctl --user start floraspec` or restart the computer. On Windows, start it again from the Start menu.
- **Factory reset:** **⚙ Settings › 🛠 Maintenance → 🧨 Factory reset** deletes all data (settings, login, Wi-Fi, measurements, photos, cycles, logs, keys, certificates; optionally the daily photos – there only FloraSpec's own files) and restarts with the first login. Only the language and Wi-Fi reachability are kept. Works **only on the device itself** (browser on the computer running FloraSpec), only as the boss and only with your username and password. Raspberry Pi without a screen: stop FloraSpec, `python3 floraspec.py --werksreset`.
- **Browser protection:** FloraSpec cannot be embedded in other sites (clickjacking), runs only its own scripts, marked with a one-time code, and sends forms only to itself (strict Content-Security-Policy: injected code does not run in the browser), rejects requests from other websites (Origin/Sec-Fetch-Site) and foreign names (DNS rebinding) and reveals no version numbers. One device may keep at most 48 connections open at once, all together 300; the login lockout counts per IPv6 network (/64), so changing addresses cannot bypass it.
- **Nothing in plain text:** passwords are stored only as hashes (scrypt), usernames encrypted, one-time codes only as hashes. Camera passwords, the remembered Wi-Fi password and the Telegram token and chats are encrypted in `config.json`, the key is kept separately in `daten/geheim.key` (both readable only by your user). The log contains no usernames, and cycle downloads (ZIP) contain no camera passwords.

### Setting up trackers (sticky trap, hygrometer, soil)

Every camera can watch three things on the side: a **🪰 sticky trap**, a **📟 hygrometer** and the **🟫 soil**. None of these trackers is on by default. Under **⚙ Settings › 🌱 Cycle & plants › 🔎 Tracker → 🔎 Set up trackers** FloraSpec takes a fresh photo. At the top you pick what you are marking and drag a frame around it in the photo (mouse or finger). Marking switches the tracker on; the tick box in the form below switches it off again without losing the frame. **Test** shows what FloraSpec detects in the photo (trap dashed, counted insects red/blue, readings, soil value), **Save** applies everything.

**Tracker camera:** a camera that should only watch is added directly as a tracker camera: when connecting it via USB (use “🪰 Tracker camera”, also via **🏠 Overview › All cameras › 🪰 New tracker camera**), when assigning a camera (“as a new tracker camera”) or on the “New cycle” page of a camera without a cycle (**Use as tracker camera**). Afterwards you land on “Set up trackers” right away. A tracker camera takes about 10 photos a day (every 30 minutes on infestation) and shows the cards of its active trackers on its overview. If it belongs to a cycle as an additional camera, the hygrometer readings go to that cycle’s climate.

### Sensors on the camera

From camera firmware **floraspec-17** on, the camera finds connected sensors by itself (ESP32-S3 CAM, ESP32-S3-EYE pinout), on any free pin: **GPIO 21, 47, 14, 41, 42**, analog only **GPIO 1 and 3**. Built in are DHT22/DHT11, DS18B20, SHT3x/SHT4x, AHT20, BME280 and capacitive soil moisture sensors; tested on real hardware so far are DHT22 and soil moisture. Several sensors per camera work too, each with its own name. This is how to connect the two tested ones:

| Sensor | Connection |
|---|---|
| **DHT22** (temperature + humidity) | DATA → **GPIO 21**, + → 3V3, − → GND (10 kΩ pull-up, already on 3-pin modules) |
| **Capacitive soil moisture sensor** | AOUT → **GPIO 1**, VCC → 3V3, GND → GND |

- Without sensors nothing changes. The camera measures every 30 s (DHT22) or 10 s (soil), never in the middle of a capture.
- While a cycle is running, temperature and humidity end up under **🌡 Climate** as usual (source “sensor (camera)”, at most every 25 minutes).
- **Calibration** (DHT22s are inaccurate): card **🎚 Calibrate temperature/humidity** on the climate page. Put a good hygrometer next to the sensor, wait a few minutes, enter its values → **Save reference point**. One point gives a fixed offset, several points at different conditions (e.g. lamp on/off, at least 3 °C or 10 % apart) a fitted line. Raw values are kept; earlier sensor values of the cycle are recalculated on every change.
- **Soil moisture** has its own card with history on the climate page. Calibrate: hold the sensor in the air → **Is dry now**, then into a glass of water (only up to the line) or freshly watered soil → **Is wet now**. FloraSpec then shows percent instead of mV and, if you like, warns when the soil gets dry. An unplugged sensor (noisy or missing value) is detected and not recorded.
- **With the photo buffer** (⚙ Settings › 📷 Camera › 💾 Memory card) the camera also writes the values to its SD card (or internal storage) every 10 minutes. FloraSpec fetches them together with the photos – gaps while the PC was off fill themselves. The file stays on the camera (about two years on SD, then it rolls over).

- **Names and plant**: card **🏷 Name the sensors** on the climate page. Name (e.g. “Tent top”) and plant of each sensor appear on the display; the climate sensor's values then count for the chosen plant (otherwise for the whole cycle).

### Display (touch display with climate and preview)

Two displays fit: the **ESP32-2432S028R** (“Cheap Yellow Display”, 2.8″ touch, about €10) and the **7″ display ESP32-S3-Touch-LCD-7B** (1024×600, can only be switched on and off, not dimmed). The small one shows one page per camera: preview picture (about 40 % of the screen), **temperature**, **humidity** and **VPD** – coloured like in FloraSpec (green = within the phase's target, yellow = up to 0.2 kPa off, red = further off, grey = no target) – and below that the camera's other sensors (soil moisture, values per plant). **Tap** = next camera; after the last camera comes **All sensors**, then the first camera again.

- **Setup:** ⚙ Settings › 🌡 Sensors & display › 🖥 Display → plug the display into the FloraSpec computer with a USB data cable → **Check** → name, confirmation, your password → **Set up display**. FloraSpec flashes the bundled firmware and gives the display the cameras' WiFi and a new key.
- **How it works:** every minute FloraSpec sends the values, and on new photos the preview, to the display (only from FloraSpec to the display, signed; “Access over WiFi” does not need to be on). If nothing arrives for 5 minutes, the top bar shows “offline” in red.
- **Screen off:** after the set time without touch (default 5 min, 0 = stays on). Press the **BOOT button** briefly = off/on, a tap wakes it.
- Per display: brightness, off time, which cameras, address (usually `<name>.local`, otherwise the IP the display shows while waiting).
- Build the firmware yourself (developers only): `python3 firmware/display.py bauen`.

### Wi-Fi Guard (tent open? movement in the room?)

A module that is off by default (⚙ Settings → 🧩 Modules). Small ESP32 sensors use Wi-Fi radio waves to notice an open tent or movement in a room – no camera, pictures or sound, and everything stays on your home network.

- **Tent:** grow tents are lined with foil that dampens Wi-Fi. With the sensor inside the tent, more signal arrives when the door is open. It learns the difference once. If you like, FloraSpec reminds you when the tent has been open too long.
- **Room:** arm it, one minute to leave, then FloraSpec reports movement.
- **Set up a sensor:** plug a classic ESP32 or an ESP32-S3 (at least 4 MB of flash, no other parts) into the FloraSpec computer → 🏠 Overview › 📡 Wi-Fi Guard › **Set up a new sensor over USB**. Firmware, your saved Wi-Fi and its own password are installed automatically; after that a USB charger is enough. C3, C6 and S2 do not work.
- **Teach a tent** (**Set up** on the sensor): close the tent → “Tent is CLOSED now”, wait 10 s; open it → “Tent is OPEN now”, wait 10 s. From 3 dB difference it is reliable, otherwise try another spot.
- **Calibrate a room:** “Start calibration”, leave within 20 s, then it measures the empty room for 20 s. When you walk through, the curve must rise above the dashed line. Too many messages: lower the sensitivity.
- **Teach again** whenever the sensor or router was moved, not after a power cut or update.
- **Limits:** a practical helper, not an alarm system. Radio waves pass through walls; people next door, pets or a fan can cause false alarms.
- **Firmware updates** come with the module and run over Wi-Fi (Set up › Technical). The sensor only accepts signed Guard firmware for its chip and nothing older; if the new one cannot join your Wi-Fi, the old one starts again after 5 minutes. On very weak Wi-Fi (around −80 dBm) the transfer can break off; the old firmware then keeps running. Try again or move the sensor closer to the router for the update.
- **Without USB on FloraSpec:** a sensor without Wi-Fi opens the network `FloraSpec-Waechter-XXXX` (page `192.168.4.1`, in German). Hold BOOT for 5 s = factory reset. MQTT/Home Assistant is set up on the sensor's own page, off by default.
- Build the firmware yourself (developers only, PlatformIO): `python3 firmware/waechter.py`, source in [`firmware/FloraSpecWaechter`](../firmware/FloraSpecWaechter).

### Smart plugs (switch light, fans & co.)

FloraSpec switches Wi-Fi plugs directly on your home network – no cloud in between: **Tuya / Smart Life** (tested with ANTELA, protocol 3.5), plus **Shelly** and **Tasmota** (built in, but not tested yet). Menu: ⚙ Settings › 🔌 Devices & network › 🔌 Smart plugs or 🏠 Overview › 🔌 Smart plugs.

- **Add Tuya (no developer account):** in the Smart Life app “Me” → gear → “Account and Security” → **User Code**. Enter the code in FloraSpec → **Show QR code** → in the app “Me” → scan icon at the top right → scan and confirm. FloraSpec fetches the device list and local keys once (stored encrypted), looks for the plugs on the Wi-Fi and lists them to add. Plug paired again = new key → repeat this step.
- **Task and camera:** light, exhaust fan, circulation fan, heater, cooling, humidifier, dehumidifier, watering or other; the camera provides the light schedule and readings, warnings show up there.
- **Modes:** *Manual* (buttons), *camera light schedule* (also 24/0), *timetable* (up to 6 windows, also across midnight), *interval* (e.g. 15 min on / 45 min off, optionally only while the lights are on), *climate rule* (temperature, humidity, VPD or soil moisture above/below a threshold, with a gap against constant clicking, minimum pause, time of day and behaviour on sensor failure). Newly added plugs stay as they are until you press a button or choose a mode.
- **Override:** in the automatic modes the buttons switch for the chosen time (15 min to 8 h), then the mode applies again; “Back to automatic” ends it right away. If the plug is switched in the app or with its button, FloraSpec stays out of it for one hour.
- **Safety & warnings:** maximum time on in a row (e.g. pump), “hardly any power” warning (lamp on but below X watts → broken?), warning when a plug is unreachable (desktop, Telegram message “Smart plug”).
- **Power:** plugs with metering show watts, volts, mA and today's consumption (summed up, 62 days in `daten/steckdosen.json`).
- **Cut the cloud:** Tuya plugs keep reporting to Tuya. If you don't want that, block their internet access in your router – FloraSpec keeps switching them, the app then only works at home, schedules stored in the plug itself may run wrong.
- IP address changed? FloraSpec finds Tuya plugs again by itself (broadcast on UDP 6666/6667/7000) or via **Search Wi-Fi**.

### Reading a hygrometer in the picture

If a thermo-/hygrometer with a digital display (LCD, 7-segment) is in the camera picture, FloraSpec reads it with every photo. Under **🔎 Set up trackers** drag one rectangle around just the digits of the temperature and one around the humidity (without % and °C), **Test** – FloraSpec shows what it recognises and finds the rotation (0/90/180/270°) itself; if several rotations give valid numbers (e.g. 52 and upside down 25), FloraSpec asks. Then save (“Read the hygrometer” is already ticked by marking).

- Reading happens only with light on, at most every 25 minutes, source “display (camera)”. Impossible values are dropped, big jumps (more than 8 °C or 25 %) are only taken once the next photo confirms them. If the display is no longer readable (covered, moved, camera rehung), the Climate page says so.
- Readable: display facing the camera, no reflections, digits at least about 30 pixels high. Very small decimal digits of some devices are usually not readable in the camera picture – then whole numbers are read.
- Everything with Pillow, no extra programs – works on Windows and on the Raspberry Pi too.

### Outliers: re-check first, then believe

If the leaf area suddenly jumps (from the configured jump limit, otherwise from 25 %) or an automatic climate value (sensor on the camera, read display) is out of line (more than 5 °C or 15 % RH), FloraSpec doesn't believe it right away. 10 minutes later it takes a check photo or measurement and compares before, suspicious and after:

- **The check looks like before**: the value was an outlier, for example a hand in the picture, a leaf in front of the lens or a misreading. FloraSpec notes it with a timestamp in the **🧐 Outliers** card on the overview and in the log. It doesn't go into daily values, charts or warnings. A photo can still be counted again at any time.
- **The check confirms the jump**: the value is real. Only then do jump, cold or heat warnings go out, so that not every outlier triggers a Telegram alarm.

### Camera network (emergency without FloraSpec)

Under **⚙ Settings › 🔌 Devices & network › 🔗 Camera network** you choose a camera with an SD card as the **server camera**. If FloraSpec does not respond for a while (PC off, FloraSpec stopped …), the cameras keep taking photos themselves as before. In the network, however, they send their photos over Wi-Fi to the server camera and also get the time from it if they restarted without FloraSpec. The connection is encrypted (HTTPS), and both sides identify themselves with a separate network key generated by FloraSpec (HMAC with a one-time number per photo; the key itself never goes over the wire). A fake “server” therefore cannot be slipped any photos, cannot set the time and cannot fake a receipt. When in doubt, the camera keeps the photo. *Tested on two real cameras.* If the server camera cannot be reached, each camera stores the photos itself (emergency mode as without the network). When FloraSpec runs again, it fetches everything from the server camera and assigns each photo to the camera that took it. Requires camera firmware **floraspec-8** (update over Wi-Fi under Camera → Firmware).

Why Wi-Fi and not Bluetooth: photos are 200 KB to 1 MB, which is too slow for Bluetooth. There is no deep sleep because the cameras are powered by a power supply and must be reachable at all times.

### Self-sufficient network (from firmware floraspec-11)

With the **Self-sufficient network** box ticked, the cameras no longer need FloraSpec – the basis for the FloraSpec app, where the phone only checks in now and then:

- **Time from the network:** every camera sets its clock via NTP (first the router, e.g. `fritz.box`, otherwise `pool.ntp.org`).
- **Every camera takes photos by itself** on its schedule and sends **each photo straight to the server camera**. If the server camera is gone, it keeps the photo in its own storage and **delivers it later** once the server is back (also after a restart). Cameras without an SD card buffer in internal memory (8 MB, about 25–50 photos).
- **Schedules on the server camera:** FloraSpec stores each camera's schedule (interval, resolution, dark period …) on the server camera's SD card. The cameras fetch it there every 10 minutes – which is also their sign of life. That way the app can later change settings without the PC running.
- **FloraSpec only fetches and does not delete:** the server camera's SD card is a rolling archive (for FloraSpec and the app). When it is almost full, the server camera deletes the oldest photos itself. FloraSpec analyses fresh photos like its own (with alerts), delivered-later ones as back-fill. If a camera cannot reach the server for more than an hour, FloraSpec fetches its photos directly from it (they stay there and still go to the server later).
- **Sensors as members:** sensor ESPs (without a camera) send their readings to the server camera with the network key (`POST /verbund/messwert`, e.g. `temp=21.5&rlf=55`). They appear in the member list with “last report” and their latest readings. *So far only tested with a simulated sensor – the firmware for sensor ESPs comes with the sensors.*
- **Alerts straight from the server camera** (default off): if a camera or sensor stops reporting, the SD card is almost full or a reading is out of range, the server camera sends a message itself – via Telegram (FloraSpec's bot to the chief's chat) and/or **ntfy**. Bot token and ntfy address are stored in the camera's internal memory, not on the removable SD card. **Save and send a test message** checks the way.
- **Phones (app) at the server camera:** every phone pairs with its own device key (only a hash is stored on the SD card). Approve: here in FloraSpec, in the app by the chief, or with a **short press on the BOOT button** of the server camera while its LED blinks green (3 minutes). Both sides show the same 4-digit code. The first phone approved by button becomes chief. FloraSpec transfers the roles (name + rights) to the server camera automatically; a phone may only do what its role allows there (e.g. only view photos). FloraSpec itself keeps using the camera password.

Cameras with older firmware keep working in the network as above (emergency photos). *Tested on two real cameras (photos, delivering later, schedules, accounts and rights, simulated sensor).*

### Sticky trap tracker (counting pests)

Under **🔎 Set up trackers** draw a frame generously around the whole sticky trap and enter the trap’s dimensions. On every photo FloraSpec finds the trap inside this frame again – so it may swing in the airflow of the ventilation – and compares each dot with its surroundings, so light spots and a slightly blurry camera hardly matter. If the trap sticks out of the picture at the top or bottom, the short side serves as scale. FloraSpec counts the insects on it and roughly sorts them by size: tiny (thrips?), small (fungus gnats, aphids?), medium, large and light (whitefly?). Printed grid lines and the trap edge are ignored. This is a rough count without AI; the types are only hints.

- About **10 photos per day** (adjustable). Photos without new insects are deleted again as soon as the next one comes. The first photo of the day and the newest one always stay.
- **Infestation** (3 or more new insects since the last “seen”, adjustable): a notice in the app, **not via Telegram**. From then on FloraSpec takes a photo every 30 minutes until you press **Seen, I'll take care of it** (from then on only new insects count) or **Ignore** (no new warning for 24 h).
- New or cleaned trap (clearly fewer insects): FloraSpec starts counting from there.
- Applies to **tracker cameras** (own photo schedule, see above). **Cycle cameras** count a marked sticky trap with every photo, show the number as a tile on the overview and give a notice in the app when there are clearly more insects; their photo schedule doesn’t change.
- **Storage:** freecams and trackers now also have the 💾 camera storage tab. In an **emergency** (FloraSpec not reachable) the camera keeps taking photos itself, and FloraSpec fetches them later. With **always on SD** the camera always takes the photos itself.
- **AI later:** if the environment variable `FLORASPEC_KI_URL` is set, FloraSpec sends every tracker photo there (`POST`, `image/jpeg`) and uses the answer `{"tiere": [{"x": 0–1, "y": 0–1, "art": "…", "mm": 2.5, "sicher": 0.9}]}` instead of its own count. If the address cannot be reached, FloraSpec counts by itself again.

### Substrate moist or dry

Under **🔎 Set up trackers** you mark a patch of bare soil in the photo (tool 🟫 Soil). Calibration then happens on the page **🌱 Cycle → 🟫 Substrate**, which only appears once soil moisture is switched on. From then on FloraSpec measures how dark the surface is in every bright photo. Wet soil is darker, and the brightest spots in the picture (perlite, pot rim, labels) serve as reference, so lamp and exposure don't interfere. To classify, you calibrate: right after watering press **is moist now**, shortly before the next watering press **is dry now**. Pressing several times makes it more accurate. After that the overview shows a **moist / medium / dry** tile with a percentage, and the substrate page shows the last 3 days. Optionally you get a notice in the app (not via Telegram) when the surface gets dry. This only covers the top layer; deeper down the soil may still be moist.

### Camera moved by accident?

If the camera gets bumped, the scale no longer fits. Without a countermeasure the leaf area jumps and false alarms follow. FloraSpec therefore compares every bright photo with the photo before. Only edges in the background count, such as the pot rim, tent wall, hygrometer or a marker on the soil. Everything green is masked out, because the plant is growing. Slow changes over the day don't stand out this way, sudden jumps do.

If a photo suddenly looks different, FloraSpec takes a check photo 10 minutes later. Until then there is no jump alarm.

- **The check photo fits again**: something was only briefly in the picture, and FloraSpec does nothing.
- **The check photo stays changed**: the camera was shifted, hung closer or further away, or something in the tent was rearranged. FloraSpec then automatically starts a new camera position as when moving the camera, and recalibrates the scale. It shifts the plant markers along, and the curve continues without a jump. You also get a **Camera moved?** notice in the app, but not via Telegram.

It works most reliably when something fixed is in the picture next to the plant. If in doubt, a small coloured marker (a piece of plastic) lying on the soil helps. The check can be switched off under **Settings → Cycle → Measurement**.

### Smoke and flames

> [!CAUTION]
> **Not a replacement for a smoke alarm.** A real smoke alarm (ideally connected) in the room – right next to lamps and equipment – is a must – the camera is only an extra.

Switch on **⚙ Settings › ⚠ Alerts & messages › 🔥 Smoke & flames**. FloraSpec then takes a small picture every 2 minutes at live-view resolution (without switching resolution) and compares it with the last unremarkable pictures:

- **Flames:** new, very bright, red-orange-yellow spots that weren't there before – also with the light off. Very small flames (below about 15×25 pixels in the live view) are missed.
- **Smoke:** the picture suddenly gets hazy – edges and colours vanish at similar brightness. Not detectable in the dark.
- **Against false alarms:** every suspicion is checked with a second picture after 4 seconds, smoke also at the next check. Light on/off, brighter light, a hand in the picture or a blurred picture don't raise an alarm. With a lasting suspicion at most one new message every 30 minutes.
- **Message:** at the top of the page, as a desktop notification (even if those are otherwise off) and via Telegram with photo to **all** linked accounts – no matter which messages they get otherwise. The photo stays in `daten/kameras/<id>/brand/`.
- **Off means off:** while the check is switched off (or the camera is being rehung), FloraSpec takes no pictures for it.

### Your own camera firmware with climate values

You enter values by hand under **🌡 Climate**; sensors on the FloraSpec camera are detected by themselves ([Sensors on the camera](#sensors-on-the-camera)). If you use your own firmware, it only has to include temperature and humidity in `/status`:

```json
{"temperatur": 24.5, "luftfeuchte": 58.0}
```

(`temperature`/`humidity` are recognised too). FloraSpec checks the values for plausibility (−20…60 °C, 1…100 %) and records them with source “sensor (camera)”.

### Calendar and tasks

**📅 Calendar** in the 🏠 menu (for all accounts). Whoever has the “Calendar tasks” right assigns **tasks** to specific people (“Jörg, 16:00 watering”); the person **confirms or declines** – on the page or with a button right in Telegram. If someone declines, the admin is told. **Open entries** (“Harvest Saturday 10:00”, optionally with limited places) are for anyone who has time: just sign up. Dates can repeat daily or weekly (optionally until a date) and be linked to a camera or cycle.

**Reminders:** whoever confirmed or signed up picks a Telegram reminder 15, 30 and/or 60 minutes before. Upcoming dates are also shown on the overview.

**Confirm safely from anywhere:** FloraSpec fetches the answers from Telegram itself – no open port needed, it stays unreachable from the internet. Every button is bound to the date, the action and the chat and signed with a secret key (HMAC); FloraSpec only accepts it from the private chat of the linked account.

### Profile picture and role

Under **👤 Account → Profile** everyone can upload a **profile picture** (cropped square, scaled down and stored without metadata, only visible to logged-in accounts) and enter a **role**, e.g. “watering room 2”. The boss (or whoever may manage members) can also set it for others. Picture and role show up in the account list and in the calendar.

### Customizing the overview

Press **✏️ Customize** on a camera's overview: blocks (photos, charts, diary, climate, dates …), tiles and info chips can be **moved** (drag or ↑/↓) and **hidden with 👁**. **Save** keeps the layout for your account (for all cameras), **Default** resets it.

### Workspaces: several places at once – even without a camera

A **workspace** is a place where something grows: a tent, a bed, a balcony. Light, location, plants, readings and the running cycle belong to the workspace; cameras and sensors are assigned to it. This way several rooms, tents or beds run side by side (e.g. in a club, or for tomatoes, herbs and chili).

- **Several cameras in the same tent:** bring them into one workspace – they then share light, location and cycle but keep their own plants and photos.
- **No camera at all:** create a workspace, enter the plants, start a cycle. Diary, climate and calendar work right away, a camera can join later.
- **Several sensors measuring the same thing?** Choose which value is the main one shown on the overview.
- **After updating to 1.12**, FloraSpec asks once which cameras belong together. Nothing is lost, and you can change it later.

### Demo before the first login

As long as no account is set up, the login page shows **✨ View demo**: a gallery of FloraSpec with sample data. The images live in `marke/demo/` and are made with `python3 werkzeuge/demo_bilder.py` – re-take them after noticeable design changes. If no camera is set up yet, the overview shows a **demo cam** (“Your own camera could hang here”); a click leads to connecting the first camera.

### FAQ and tutorials

In the **❔ Help** menu: **❓ FAQ** (settings and what they mean, ESP32 and modules, cameras, focusing, pins, connection types, Dupont cables, mounting sensors) and **📘 Tutorials** (finding the pinout, temperature/humidity via I²C, DS18B20, soil moisture, DHT22 – step by step).

### Re-measuring after an update

If an update changes the measurement or detection, FloraSpec **re-measures the photos of the running cycle by itself** afterwards (in the background, with progress on the overview). You can do it by hand any time under **Settings → 🌱 Cycle → Detection → Re-measure all photos**.

### Settings

All settings are in the web page and are stored in `config.json` (created on first start, not part of the repository). They apply per camera, except `web_adresse`, `web_port`, `sprache`, `telegram`, `speicher`, `zugang` and `profil`.

| Setting | Default | Meaning |
|---|---|---|
| `name` | `Kamera 1` | Name of the camera or place |
| `phase` | empty | current phase in the plant profile, e.g. tomato: `keimung`, `jungpflanze`, `wachstum`, `bluete`, `reife` (guide values for climate) |
| `klima_vergleich` | `true` | Compare climate values with the phase's guide values (night values at night) |
| `klima_warnen` | `true` | Cold/heat warning from the plant profile's limits |
| `blatt_abweichung` | `2.0` | VPD: leaf this many °C cooler than the air |
| `anzeige_an`, `anzeige_temp`, `anzeige_rlf`, `anzeige_drehung`, `anzeige_fuer` | off | Read hygrometer display in the picture: on/off, rectangles (share of the picture), rotation, for whom |
| `gelbtafel_an`, `gelbtafel_bereich` | off | Count the sticky trap: on/off, frame (share of the picture). Without `gelbtafel_an`, old tracker cameras count on the whole picture |
| `tracker_laenge_mm`, `tracker_breite_mm`, `tracker_schwelle` | `250`, `100`, `3` | Sticky trap dimensions, infestation from this many new insects |
| `substrat_an`, `substrat_rechteck` | off | Soil moisture: on/off, soil area |
| `tracker`, `tracker_fotos_tag` | `false`, `10` | Freecam as tracker camera, photos per day |
| `brand_an` | `false` | Check for smoke and flames every 2 minutes |
| `fokus_modus` | `"aus"` | Cameras with a focus motor: `"aus"` (off), `"auto"` (focus daily) or `"manuell"` (fixed) |
| `fokus_wert` | `400` | Lens position 0–1023 (set by FloraSpec in `auto`) |
| `kamera_url` | `https://floraspec-cam1.local` | Address of the camera (`http://` only for old firmware, unencrypted) |
| `kamera_passwort` | empty | Camera password (filled in by FloraSpec when connecting via USB, encrypted) |
| `kamera_zertifikat` | empty | Fingerprint of the camera certificate, remembered on first contact |
| `belichtung` | `auto` | `auto` or `manuell` (manual) |
| `helligkeit_korrektur` | `0` | Automatic: darker (−) to brighter (+), range depends on the sensor |
| `belichtungszeit`, `verstaerkung` | `300`, `0` | Manual exposure (range depends on the sensor) |
| `bild_…` | camera start values | Image sliders: `bild_helligkeit`, `bild_kontrast`, `bild_saettigung`, `bild_schaerfe`, `bild_entrauschen`, `bild_qualitaet`, `bild_nachtmodus`, `bild_verstaerkung_max`, `bild_weissabgleich`, `bild_wb_verstaerkung`, `bild_wb_modus`, `bild_effekt`, `bild_spiegeln`, `bild_kopfueber`, `bild_linse`, `bild_gamma`, `bild_bpc`, `bild_wpc`, `bild_dcw` |
| `pflanzen` | one | Names of the 1–16 plants of this cycle, per plant `art` (species, free text; empty = not specified – entries from versions up to 1.6 without `art` count as `Cannabis`), `typ` (`photo`, `auto` or empty – cannabis only), `sorte` (variety, free text), `keimung` (seed planting date `YYYY-MM-DD`, seeds only) and `herkunft`: `samen` (seed), `steckling` (cutting) or empty (the number can only change with a new cycle) |
| `grow_name` | empty | Name of the current cycle (becomes the folder name when finished) |
| `intervall_minuten` | `30` | Minutes between photos |
| `archiv_ordner` | `<Pictures>/FloraSpec/<name>` | Folder for the daily photos (one per camera) |
| `archiv_uhrzeit` | `12:00` | The photo closest to this time is kept |
| `standort` | `innen` | `innen` (indoor), `gewaechshaus` (greenhouse) or `aussen` (outdoor – switching to it turns the climate comparison off) |
| `licht_art` | `kunstlicht` | `kunstlicht` (artificial), `tageslicht` (daylight: no light schedule, no light warnings) or `beides` (both: light schedule optional) |
| `lampe` | empty | Lamp used, free text (for information only) |
| `ort` | empty | Name of the place for the coordinates (display only; the place search asks OpenStreetMap once) |
| `koordinaten` | empty | Daylight only: `latitude, longitude` (e.g. `51.5, -0.1`) – photos only between sunrise and sunset, calculated locally |
| `licht_an`, `licht_stunden` | – | Light schedule: light on at HH:MM for this many hours (6–24, 24 = always on). `licht_aus` is calculated |
| `licht_ueberwachen` | `true` | Light check 10 min after switching on, warning if the light is off during the light phase |
| `gelb_warnung_prozent` | `10` | Warn if this % of the leaf area is yellow (median of the last 3 photos; 0 = never) |
| `sprung_warnung_prozent` | `25` | Warn if the leaf area jumps this much against the photos of the last 3 h (0 = never) |
| `kamera_warnung_minuten` | `60` | Show a warning when the camera has not answered for this many minutes |
| `benachrichtigen` | `true` | Warnings also as desktop notifications (Linux) |
| `arbeitsfotos_tage` | `0` | Delete working photos after this many days (1–90, 0 = never) |
| `tagesfotos_tage` | `0` | Delete daily photos after this many days (1–90, 0 = never) |
| `gruen_schwelle` | `0.06` | Green threshold (Excess Green index) |
| `min_helligkeit` | `40` | Darker photos (0–255) count as "light off" and are not measured |
| `roi` | `[0, 0, 1, 1]` | Measuring area x1, y1, x2, y2 as fractions of the image |
| `nur_groesste_pflanze` | `true` | One plant without a mark: only measure the largest connected green area |
| `gelb_ausblenden` | `true` | Don't count yellow things (sticky traps, labels): green must exceed red by 10 %. Very yellowed leaves then count less, too |
| `datumsformat` | `iso` | Date format in the folder name of a finished cycle: `iso` = 2026-12-03, `de` = 03.12.2026 |
| `foto_aufloesung` | `15` | Camera *framesize* used for photos. 15 = UXGA 1600×1200 with the current esp32-camera driver; older drivers number differently. Only in `config.json` |
| `web_adresse` | `127.0.0.1` | `0.0.0.0` makes the page reachable from other devices in your network (with login). Switch under ⚙ Settings › Accounts & access › Wi-Fi access |
| `web_port` | `8090` | Port of the web page. Only in `config.json` |
| `sprache` | system language | `de`, `en` or your own language pack (selector in the page header) |
| `telegram` | off | Bot token, bot name and on/off for warnings on your phone (all cameras); chats and who gets what are stored with the accounts |
| `konten` | – | Accounts (role, encrypted username, password hash). Manage on the 👤 Account page or with `--zugang-zuruecksetzen` |
| `speicher` | on, 2 GB, on | Storage warning for all cameras: `warnen` (low), `grenze_gb`, `voll_warnen` (below 200 MB) |

### Files

Paths are relative to the FloraSpec folder. With the Windows installer, `config.json` and `daten/` live in `%LOCALAPPDATA%\FloraSpec` instead (Start menu → *FloraSpec data folder*).

| Path | Content |
|---|---|
| `daten/kameras/<id>/messungen.csv` | One line per photo: time, file, leaf area of all plants in %, brightness, measured yes/no, yellow share in %, leaf area per plant (`pflanze1_prozent` …, empty = grown together) and which plants have grown together (`verbunden`, e.g. `1+2`) |
| `daten/kameras/<id>/fotos/` | Working photos (800×600) used for measuring and re-measuring |
| `daten/kameras/<id>/erreichbar.json`, `kamera_laufzeit.json` | Camera availability and last seen uptime (for the warning and restart detection) |
| `daten/kameras/<id>/ausgeschlossen.json` | Photos that are not counted |
| `daten/kameras/<id>/kamera.json` | Plant marks and times the camera was moved (with notes and new marks) |
| `daten/kameras/<id>/grows/<name>/` | Finished cycles: their `messungen.csv`, `fotos/`, `kamera.json`, `warnungen.json`, diary and settings (`grow.json`) |
| `daten/kameras/<id>/tagebuch.json`, `tagebuch/` | Diary of the running cycle and its photos (finished cycles: in their folder) |
| `daten/kameras/<id>/warnungen.json` | All warnings, open and dismissed |
| `daten/kameras/<id>/floraspec.log` | Permanent log: every photo with leaf area, skipped dark photos, errors, settings changes |
| `daten/kameras/<id>/klima.json` | Temperature and humidity (by hand or sensor) of the running cycle; moves into the archive when the cycle is finished |
| `daten/aenderungen.jsonl` | Change log of the settings (from 3 MB on rotated to `aenderungen.1.jsonl`) |
| `daten/kameras/<id>/anzeige.json` | Last reading of the hygrometer display (for the status line) |
| `daten/kameras/<id>/brand/` | Photos of smoke/flame suspicions (never deleted automatically) |
| `daten/sitzungen.json` | Logged-in devices (only hashes of the login tokens) |
| `daten/tls/` | FloraSpec's certificate authority (`ca.pem`, `ca-schluessel.pem`) plus certificate and key for HTTPS |
| `firmware/bin/` | Ready-made camera firmware (without secrets) that FloraSpec flashes when connecting a camera |
| `daten/geheim.key` | Key used to encrypt camera passwords and the Telegram token in `config.json` |
| `sicherungen/` | backups made before updates (ZIP, only if ticked when updating; never deleted automatically) |
| `update/` | Windows installer downloaded by the update button (removed at the next start) |
| `daten/kameras/<id>/kamera_info.json` | Which camera answered last (name, sensor, chip, Wi-Fi, firmware) |
| `daten/kameras/<id>/fokus.json` | Last autofocus (time, lens position, sharpness) |
| `daten/speicher.json` | Last level of the storage warning (ok, low, full) |
| `daten/kameras/<id>/status.json` | Which daily photo was archived for which day |
| `daten/kameras/<id>/pause.json` | Exists only while the camera is being moved, swapped or set up (recording paused) |
| `daten/hintergrund/` | Your own background image (if chosen in the settings) |
| `….kaputt` | A broken state file FloraSpec put aside (e.g. after a power cut). Can be deleted |
| `sprachen/<code>.json` | Language packs (all texts of the web page, warnings and Telegram) |
| your daily photo folder | `YYYY-MM-DD.jpg`, one full-resolution photo per day |

## How the measurement works

1. Every pixel is checked with the **Excess Green index** `(2G − R − B) / (R + G + B)`. Above the threshold it counts as plant. This colour index is a standard method in plant phenotyping and is fairly robust against changes in brightness.
2. Neighbouring green pixels are joined into areas. Each marked plant owns the area under its mark (or the nearest one); other areas (neighbouring plants, stray pixels) don't count. One plant without a mark: the largest area. If two marks lie on the same area, those plants have grown together.
3. The leaf area is the share of plant pixels in the image (or in the measuring area).
4. Per day the **median** of all photos taken with the light on is used, so single bad photos and leaf movement during the day do not matter much.
5. **Growth per day** = median today ÷ median of the previous day − 1. If days are missing, the average daily rate over the gap is shown. For the current day, today so far is compared with the previous day up to the same time of day.

The top-view leaf area correlates well with plant biomass, especially for young plants. Keep in mind:

- When the plant grows towards the camera, it looks a bit larger than it is. The figures show the trend, not exact biomass.
- Once the plant is wider than the picture, the value stops rising. Move the camera up and press **📷 Kamera umhängen**.
- Leaves that cover each other are only counted once.
- Slight movement from a fan hardly matters: in a test with 15 photos 1.5 s apart, the leaf edges visibly moved, but the measured area varied by only 0.1 % (standard deviation). Leaves rising and drooping over the day have a bigger effect. That is why the median of all photos of a day is used, and the current day is compared with the previous day up to the same time.
- After changing the measuring area or threshold, press **Alle Fotos neu messen** (re-measure all photos), otherwise old and new values do not match.

## Program structure

`floraspec.py` is only the start file. The program lives in three folders (overview, in German: [`bausteine/README.md`](../bausteine/README.md)):

- **`floraspec_kern/`**: standalone Python package with the pure image analysis (leaf area, yellow share, tracker, movement, sharpness, hygrometer reading, substrate, smoke/flames, VPD, sun times). No web server, files or settings, only Pillow. It is meant to run in an Android app later too. Test: `python3 tests/kern_test.py`
- **`bausteine/`** ("building blocks"): the rest of the program, one file per topic (camera, measurements, Telegram, accounts, climate, web server …). `floraspec.py` loads them into one shared namespace, as if everything were still one file.
- **`module/`**: everything you can switch off, one folder per module: camera, sensors, free cam, tracker, pruning, smoke/flames, power sockets, display, smart home, Telegram/ntfy, Wi-Fi Guard, camera network, connecting cameras, demo. Official modules are signed; when one is off, its pages do not exist. Overview (German): [`module/README.md`](../module/README.md)
