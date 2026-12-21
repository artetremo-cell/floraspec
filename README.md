<p align="center"><picture><source media="(prefers-color-scheme: dark)" srcset="marke/floraspec-logo-quer-hell.svg"><img src="marke/floraspec-logo-quer.svg" alt="FloraSpec" width="420"></picture></p>

<p align="center"><b>Measure instead of guessing: FloraSpec keeps an eye on your plants – from the windowsill to the greenhouse.<br>With cameras, sensors and your team. Local, no cloud, no subscription.</b></p>

<p align="center"><a href="README.de.md">🇩🇪 Deutsch</a> · <a href="docs/MANUAL.md">📖 Manual</a> · <a href="https://github.com/artetremo-cell/floraspec/releases">⬇ Download</a> · <a href="https://github.com/artetremo-cell/floraspec/issues">🐞 Report a problem</a> · <a href="https://discord.gg/wp8vjTJ9bn">💬 Discord</a></p>

> [!WARNING]
> **Beta – work in progress.** FloraSpec is a hobby project under active development. It works for me every day, but it is **not finished software**: expect bugs and changes from one version to the next. Please don't rely on it for anything important, keep backups of photos you care about, and [report problems](https://github.com/artetremo-cell/floraspec/issues) – that helps a lot.

<p align="center"><img src="marke/demo/uebersicht.jpg" alt="Overview of a plant spot: growth, leaf area, climate and charts" width="860"></p>

> The screenshots show the German interface; FloraSpec is fully available in English too (switch at the top of every page).

## What is FloraSpec?

FloraSpec is a monitoring tool for **plants of every kind**. It measures everything that can be measured on and around a plant – growth, leaf colour, light, temperature, humidity, soil moisture – and tells you in time when something is wrong. You don't need to be a pro: FloraSpec is just as much for people whose thumb isn't quite that green.

**Who is it for?**
- 🪴 **At home** – the orchid on the windowsill, monstera, cacti, kitchen herbs
- 🍅 **Balcony, garden and greenhouse** – hobby gardeners, self-sufficiency, permaculture
- 🌹 **Breeders and collectors** – roses, orchids, chillies, bonsai, rarities
- 🏡 **Clubs and community gardens** – allotment, breeder and growing associations of any kind, with roles, calendar and tasks
- 🔬 **Professionals and indoor growing** – artificial light, climate control, many spots at once, whatever the plant

**How?**

- **📷 Cameras** measure the leaf area from above and show the **growth per day in %**. They warn about yellow leaves, failed lights or smoke, and make a time-lapse on the side.
- **🌡 Sensors and readings**: temperature, humidity, VPD with target values per phase, soil moisture. Plug sensors straight into the camera and FloraSpec detects them by itself; or it reads a hygrometer in the camera picture, or you enter values by hand. Works **entirely without a camera** too: diary, climate and calendar keep going. Standalone sensor ESP32s are planned.
- **🔌 Switching**: light, fan, heater or pump via Wi-Fi smart plugs, by schedule or by reading.
- **👥 For teams**: you're the boss and create up to 4 roles with their own rights, everyone with profile picture and role description, plus a **calendar** with tasks, confirmations and reminders via **Telegram**.

Everything runs on your own computer or Raspberry Pi. No cloud, no account with anyone, no data leaving the house.

## A look inside

| | |
|:---:|:---:|
| <img src="marke/demo/alle.jpg" alt="All cameras" width="420"><br>**All plant spots at a glance** | <img src="marke/demo/klima.jpg" alt="Climate and VPD" width="420"><br>**Climate & VPD with target values** |
| <img src="marke/demo/kalender.jpg" alt="Calendar" width="420"><br>**Calendar with tasks and reminders** | <img src="marke/demo/tagebuch.jpg" alt="Diary" width="420"><br>**Diary with photos** |
| <img src="marke/demo/telegram.jpg" alt="Accounts" width="420"><br>**Team: boss and roles** | <img src="marke/demo/handy.jpg" alt="On the phone" width="200"><br>**On your phone too** |

*Pictures with sample data. Before the first login, FloraSpec shows them itself under “View demo”.*

## What FloraSpec can do

**📈 Measuring growth**
- A photo every 30 minutes, leaf area per plant (up to 16 per camera), growth per day, average and total
- Charts, an overlay to check the detection, one full-resolution daily photo for the time-lapse
- Hang the camera higher without a jump in the curve; after detection updates FloraSpec re-measures by itself

**🌡 Climate, sensors and plant profiles**
- Temperature, humidity and **VPD** with target values per phase and for day and night, cold and heat warnings
- Plant profiles with guide values per phase – 57 built in (herbs, vegetables, berries, fruit trees, flowers, houseplants, cacti, collective profiles for windowsill, balcony and garden) plus cannabis, create your own for any plant, import, export
- Read a hygrometer in the camera picture automatically, substrate moist or dry, sticky trap tracker for pests

**🔔 Warnings – on the desktop, via Telegram or ntfy**
- Camera gone, light off or lamp failed, yellow leaves (also when they slowly increase), growth stalled, jumps, storage running low
- 🔥 Smoke and flame suspicion as an extra (no replacement for a smoke detector!)
- Everyone only gets what concerns them

**👥 Team and organisation**
- **Boss and roles**: alone without any account management; in a team up to 4 freely named roles with freely chosen rights, up to 20 members each, limited to certain workspaces if you like; boss position can be handed over
- **📅 Calendar**: assign tasks and have them confirmed, open entries to sign up for, reminders 15, 30 or 60 minutes before – confirming works right inside Telegram too
- Profile picture and role for everyone, change log

**🌱 Cycles and diary**
- **🏠 Workspaces**: your tent, bed, balcony or room is at the centre, not the camera. Every workspace has its light, location, plants and readings, plus any cameras and sensors – or no camera at all
- Diary with photos, search and notes for the next cycle (e.g. next season)
- Download finished cycles as ZIP, continue or delete them

**🔌 Smart plugs, smart home and displays**
- **Wi-Fi smart plugs** directly on your home network: Tuya/Smart Life, plus Shelly and Tasmota (not tested yet) – light schedule, timer, interval or climate rule, with power use and a maximum on-time
- **Home Assistant** (MQTT) and **Apple Home / Siri** – off by default, with a guide
- **Touch displays** with climate and preview picture: 2.8″ (“Cheap Yellow Display”) or 7″
- **📡 Wi-Fi Guard** (off by default): uses ESP32 sensors and radio waves to notice an open tent or movement in a room – no camera. A practical helper, not an alarm system. Firmware included: plug in an ESP32 or ESP32-S3 and FloraSpec installs it.

**🧩 Easy to use**
- **Modules**: the download is just the base program – camera, sensors, smart plugs, smart home, displays, Telegram … come from the module catalog; the “What do you have?” assistant installs what fits
- **📚 Module catalog**: add more modules such as the **Watering plan** at the push of a button ([catalog](https://github.com/floraspec-app/module)). You can build your own modules too ([guide, German](docs/MODULE-ENTWICKELN.md))
- **🚦 Simple and advanced view** per account: simple = one card per plant with traffic lights (🟢 🟡 🔴 plus symbol and word) and one clear “What to do?” sentence, setup in 4 questions, bundled messages; advanced = all numbers, charts and settings. Switch at any time, nothing is lost
- Setup wizard, search across all settings (Ctrl+K), a **?** at every setting, FAQ and step-by-step tutorials in the app
- Arrange the overview freely, light and dark design, your own background, English and German
- Runs in the browser – on the PC, on a tablet and on your phone in the Wi-Fi

**🔒 Secure and private**
- HTTPS, passwords only as hashes, lockout after failed attempts, unreachable from the internet
- Cameras are connected via USB: own key, own certificate and a password nobody ever sees
- The browser only runs scripts that FloraSpec itself has marked; modules and device firmware are signed
- Updates only at the push of a button and only once verified that they really come from this repository

👉 Every feature in detail: **[Manual](docs/MANUAL.md)**

## Quick start

**Windows 10/11:** download `FloraSpec-Setup-<version>.exe` from [Releases](https://github.com/artetremo-cell/floraspec/releases) and run it – everything needed is included. If Windows says “Windows protected your PC”: *More info → Run anyway* (the installer isn't signed with a paid certificate).

**Linux:**

```bash
sudo apt install git python3-pil esptool
git clone https://github.com/artetremo-cell/floraspec.git
cd floraspec
./install.sh --autostart      # desktop shortcut, starts after every login
```

**Raspberry Pi:** the same, plus a few tips for running it around the clock – see [Manual → Raspberry Pi](docs/MANUAL.md#raspberry-pi).

Then open **https://localhost:8090**. If the browser warns about the certificate: install FloraSpec's own certificate once per device (link on the login page; on Windows the installer does it) – then it's quiet. The connection is encrypted either way. The wizard takes you through the rest.

## What you need

| | |
|---|---|
| **A computer that stays on** | Linux, Windows 10/11 or a Raspberry Pi (Pi 3B+ or Zero 2 W and up). Python 3.8+ and Pillow – nothing else. |
| **Optional: camera** | ESP32-S3 camera module with PSRAM (e.g. “ESP32-S3 CAM N16R8” with OV3660 or OV5640), a USB power supply and a fixed mount above the plants. FloraSpec flashes the firmware itself – no Arduino, no programming. |
| **Optional: sensors** | Straight on the camera: DHT22 and capacitive soil moisture sensors (tested), plus DHT11, DS18B20, SHT3x/SHT4x, AHT20 and BME280 (built in, not tested yet). The **📘 Tutorials** in the app explain how to connect them. |
| **Optional: smart plugs, display** | Wi-Fi smart plugs (Tuya/Smart Life, Shelly, Tasmota) and a touch display (ESP32-2432S028R or ESP32-S3-Touch-LCD-7B). |
| **Optional: Telegram** | For warnings and reminders on your phone via your own bot. |
| **Optional: ntfy** | Warnings as push notifications via the “ntfy” app – can be switched on per account, off by default. |

## The FloraSpec family

| | |
|---|---|
| **[FloraSpec for Android](https://github.com/floraspec-app/floraspec-android)** | Just your phone: take a photo, get a check-up, follow the growth |
| **[FloraSpec Scout](https://github.com/floraspec-app/floraspec-scout)** | Finds out which pins on your ESP32 are free, with a wiring guide |
| **[FloraSpec Guard](https://github.com/floraspec-app/floraspec-guard)** | Self-contained guard for one plant spot with display, sensor and camera, no PC needed |
| **[Module catalog](https://github.com/floraspec-app/module)** | Add-on modules for FloraSpec |

## Help

- In FloraSpec: the **?** at every setting, plus **❓ FAQ** and **📘 Tutorials** in the **❔ Help** menu
- The **[Manual](docs/MANUAL.md)** with all the details
- Questions, ideas, chat: our **[Discord server](https://discord.gg/wp8vjTJ9bn)** (English and German)
- Found a bug? **🐞 Report a bug** at the log pre-fills a report (without personal data) – or open an [issue](https://github.com/artetremo-cell/floraspec/issues) directly

## About

> **New name:** FloraSpec was called **Planty healthcare** until December 2026. Planty hasn't gone anywhere – Planty is now our mascot 🌱. Existing installations and cameras simply keep working after the update – but install this first update by hand ([how](docs/MANUAL.md#update--backup)), the update button of Planty versions doesn't find the renamed project.

FloraSpec was built together with **Claude** (Anthropic's AI assistant) in [Claude Code](https://claude.com/claude-code). I described what I needed, Claude researched existing approaches, wrote the program and tested it with my camera, and I tried it out and gave feedback.

At the bottom right of every page you can see the two of us – *vibecoding is cool*. The lettering is set in the [Caveat](https://github.com/googlefonts/caveat) font (SIL Open Font License); Claude drew the pattern in the background.

For developers: program structure in [Manual → Program structure](docs/MANUAL.md#program-structure), tests with `python3 tests/systemtest.py`, demo pictures with `python3 werkzeuge/demo_bilder.py`.

## License

**[PolyForm Noncommercial 1.0.0](LICENSE.md)** (except the camera firmware in `firmware/`, which is under the [Apache License 2.0](firmware/LICENSE-APACHE-2.0.txt)): use, modification and distribution are free for **non-commercial** purposes. When passing it on, include the license text (or its URL) and the `Required Notice` line.

**Commercial use** requires a separate license. Contact: **artetremo@gmail.com**

© 2026 yingasamo
