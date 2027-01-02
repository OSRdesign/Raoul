# Raoul on a Raspberry Pi Zero 2 W with the PiSugar Whisplay HAT

The Pi is a thin board: it only serves its microphone, speaker, screen, LED and button. The hub (speech) and the brain
(a Claude session) run on a server that dials the Pi over Wi-Fi, like the ESP32 boards.

- `hub/softboard.py`: the HAT as a board. `hub/piboard.py`: serves it over Wi-Fi.
- `hub/brain.py`: `RAOUL_CAMERA=0` tells the brain this device has no camera.
- `pi/raoul-pi-board.service`: the user service for the Pi.

The fully local version (sherpa speech to text, API brain, low-memory mode) is in the branch history before the
thin-board cleanup, at commit 0ad9f17.

## Set up the Pi
1. Raspberry Pi OS (trixie), then clone <https://github.com/PiSugar/Whisplay> to `~/Whisplay` and run its installer
   (`sudo bash install_driver.sh`, reboot; if it stops silently run `audio/whisplay-soundcard/scripts/install.sh`, then
   `sudo raspi-config nonint do_spi 0` and `sudo raspi-config nonint do_i2c 0`, where 0 means on).
   Cloned elsewhere, set `WHISPLAY_RUNTIME` to its `runtime` folder: without it the board runs with no screen or button.
2. `sudo apt install python3-pil python3-spidev python3-libgpiod python3-numpy fonts-dejavu-core alsa-utils`
   (the last two normally come with Raspberry Pi OS).
3. `python3 -m venv --system-site-packages ~/raoul-pi/.venv`, then `~/raoul-pi/.venv/bin/pip install cryptography`.
4. Copy `hub/piboard.py`, `hub/wifilink.py`, `hub/softboard.py` and `firmware/assets/mascot.bin` to `~/raoul-pi/hub`.
5. A pairing token: `(umask 077; python3 -c "import os;print(os.urandom(32).hex())" > ~/raoul-pi/board.token)`.
6. Lighter microphone: `echo 'defaults.pcm.rate_converter "speexrate_medium"' > ~/.asoundrc` (the Whisplay default, `speexrate_best`, keeps `arecord` at about 27% of a core; this one about 6%, with recognition as good; remove the file to undo).
7. `mkdir -p ~/.config/systemd/user`, copy `pi/raoul-pi-board.service` there, then `systemctl --user enable --now raoul-pi-board`
   and `sudo loginctl enable-linger $USER` (it then starts at boot, without a login).

## The server and daily use
- Server: a `wifi-pi.json` (`{"token": "<the same token>", "ip": "<the Pi's address>"}`, mode 600) and a hub started with
  `RAOUL_LINK=wifi RAOUL_WIFI_FILE=wifi-pi.json RAOUL_PORT=<a free port>`; the brain runs beside it with the same port
  and `RAOUL_CAMERA=0` (the Pi has no camera). `RAOUL_WIFI_FILE` is looked up in the server's `hub/` folder, not the current one.
- Set `RAOUL_PAUSE=0.8` on this hub (seconds of silence that end a sentence; the default 1.2 feels slow here).
- Give this hub its own copy of the `hub/` folder: `settings.json` and `timers.json` depend on `RAOUL_BOARD` only, not on
  the port, so two hubs in one folder would share them.
- Hold the button for 4 seconds to open the menu: Volume, Screen, Rotate, Turn off Pi (hold again to confirm), Close.
  Tap = next, hold = change.
- "Turn off Pi" needs one narrow sudo rule: `<user> ALL=(root) NOPASSWD: /usr/bin/systemctl poweroff` in a file under
  `/etc/sudoers.d/` (owner root:root, mode 0440; check it with `sudo visudo -cf <file>`).
- The board process uses about 47 MB resident (measured idle).
