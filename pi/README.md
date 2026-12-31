# Raoul on a Raspberry Pi Zero 2 W with the PiSugar Whisplay HAT

The Pi hears, speaks and shows the face by itself: speech to text (sherpa-onnx) and text to speech (Piper) both run on it.
Only the brain (a Claude session) runs on a server, because it needs the Claude CLI.

- `hub/softboard.py`: the HAT as a board (microphone, speaker, screen, LED, button), selected with `RAOUL_LINK=local`.
- `hub/hub.py`: `RAOUL_STT=sherpa` uses the streaming zipformer models in `hub/models/`, one language in memory at a time.
- `hub/brain.py`: `RAOUL_CAMERA=0` tells the brain this device has no camera.
- `pi/raoul-pi.service`: the user service for the Pi.

## Set up the Pi
1. Raspberry Pi OS (trixie), then the HAT's own installer: <https://github.com/PiSugar/Whisplay> (`sudo bash install_driver.sh`, reboot; if it stops silently run `audio/whisplay-soundcard/scripts/install.sh`, then enable SPI and I2C with `raspi-config nonint`).
2. `sudo apt install python3-pil python3-spidev python3-libgpiod python3-numpy`
3. `python3 -m venv --system-site-packages ~/raoul-pi/.venv`, then `pip install faster-whisper piper-tts sherpa-onnx pyserial requests pyyaml`.
4. Copy `hub/` to `~/raoul-pi/hub`, the Piper voices to `~/raoul-pi/voices` and the sherpa models to `~/raoul-pi/models`
   (`sherpa-onnx-streaming-zipformer-en-20M-2023-02-17` and `sherpa-onnx-streaming-zipformer-fr-2023-04-14`, from the sherpa-onnx `asr-models` releases). Link `hub/voices` and `hub/models` to them.
5. `cp pi/raoul-pi.service ~/.config/systemd/user/ && systemctl --user enable --now raoul-pi`, and `sudo loginctl enable-linger $USER`.

## The brain
On the server, run `brain.py` with `RAOUL_PORT` set to a local port that an `ssh -L` tunnel forwards to the Pi hub's port,
`RAOUL_CAMERA=0`, and a copy of the Pi hub's `token` file in the brain's folder.

## Measured on the Zero 2 W (1 GHz, 415 MB)
- Piper medium voice: about real time. Whisper tiny: 2x slower than real time. sherpa English: about real time; French: about 1.7x.
- The hub, one Piper voice and one sherpa model fit in about 300 MB.
