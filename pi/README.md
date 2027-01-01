# Raoul on a Raspberry Pi Zero 2 W with the PiSugar Whisplay HAT

The Pi hears, speaks and shows the face by itself: speech to text (sherpa-onnx) and text to speech (Piper) both run on it.
Only the brain (a Claude session) runs on a server, because it needs the Claude CLI.

- `hub/softboard.py`: the HAT as a board (microphone, speaker, screen, LED, button), selected with `RAOUL_LINK=local`.
- `hub/hub.py`: `RAOUL_STT=sherpa` uses the streaming zipformer models in `hub/models/`, one language in memory at a time.
- `hub/brain.py`: `RAOUL_CAMERA=0` tells the brain this device has no camera.
- `pi/raoul-pi.service`: the user service for the Pi.

## Thin-board mode (recommended on the Zero 2 W)

The fully local setup below needs more than the Zero 2 W has (415 MB, 1 GHz). In thin-board mode the Pi only serves its
microphone, speaker, screen, LED and button, and the hub (speech, brain) runs on a server that dials the Pi over Wi-Fi,
like the ESP32 boards:

- Pi: `pip install cryptography`, a pairing token (`python3 -c "import os;print(os.urandom(32).hex())" > ~/raoul-pi/board.token`, mode 600),
  copy `hub/piboard.py wifilink.py softboard.py` and `firmware/assets/mascot.bin` to `~/raoul-pi/hub`, install `raoul-pi-board.service`.
- Server: a `wifi-pi.json` (`{"token": "<the same token>", "ip": "<the Pi's address>"}`, mode 600) and a hub started with
  `RAOUL_LINK=wifi RAOUL_WIFI_FILE=wifi-pi.json RAOUL_PORT=<a free port>`; the brain runs beside it with the same port.
- The Pi then uses about 150 MB and is idle most of the time.

## Set up the Pi (fully local)
1. Raspberry Pi OS (trixie), then the HAT's own installer: <https://github.com/PiSugar/Whisplay> (`sudo bash install_driver.sh`, reboot; if it stops silently run `audio/whisplay-soundcard/scripts/install.sh`, then enable SPI and I2C with `raspi-config nonint`).
2. `sudo apt install python3-pil python3-spidev python3-libgpiod python3-numpy`
3. `python3 -m venv --system-site-packages ~/raoul-pi/.venv`, then `pip install faster-whisper piper-tts sherpa-onnx pyserial requests pyyaml`.
4. Copy `hub/` to `~/raoul-pi/hub`, the Piper voices to `~/raoul-pi/voices` and the sherpa models to `~/raoul-pi/models`
   (`sherpa-onnx-streaming-zipformer-en-kroko-2025-08-06` and `sherpa-onnx-streaming-zipformer-fr-kroko-2025-08-06`, from the sherpa-onnx `asr-models` releases). Link `hub/voices` and `hub/models` to them.
5. `cp pi/raoul-pi.service ~/.config/systemd/user/ && systemctl --user enable --now raoul-pi`, and `sudo loginctl enable-linger $USER`.

## The brain
The brain runs on the Pi too, through the Claude API (the Claude CLI does not fit in 415 MB): `RAOUL_API=1` makes `hub/brain.py` call
the API (Haiku 5.5, low effort, with web search and web fetch). It has no camera, home control or sessions tool.
Put the key in `~/raoul-pi/anthropic.env` (mode 600) as `ANTHROPIC_API_KEY=...`, type it on the Pi yourself, never in a chat, then
`cp pi/raoul-pi-brain.service ~/.config/systemd/user/ && systemctl --user enable --now raoul-pi-brain`.
Setting `RAOUL_API_MODEL` picks another model. With a server instead, run `brain.py` there against a tunnel to the Pi hub's port,
with `RAOUL_CAMERA=0` and a copy of the hub's `token` file.

## Measured on the Zero 2 W (1 GHz, 415 MB)
- Piper medium voice: about real time. Whisper tiny: 2x slower than real time. sherpa English: about real time; French: about 1.7x.
- The hub, one Piper voice and one sherpa model need about 335 MB, mostly in compressed swap (`RAOUL_LEAN=1` turns off the ONNX memory arena and uses two threads). The brain adds about 60 MB.
