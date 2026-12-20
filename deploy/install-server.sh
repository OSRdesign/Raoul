#!/usr/bin/env bash
# Install the always-on Raoul on a Linux machine (systemd user services). Run it there, from the cloned repository:
#   deploy/install-server.sh [--core2] [--parakeet] [--no-services]
#   --board=core2  the M5Stack Core2 is the main board (the only one); --board=lafvin goes back
#   --core2        a second board, an M5Stack Core2, beside a main LAFVIN one
#   --lang=en      start in English (default French)
#   --parakeet     better speech recognition (NVIDIA Parakeet, needs about 3 GB of memory); default: Whisper base
#   --no-services  only put the files, packages and models in place
# Safe to run again, also to update after "git pull". Home Assistant comes after: ha_setup.py.
set -euo pipefail
src=$(cd "$(dirname "$0")/.." && pwd)
dir=$HOME/raoul-hub
core2= parakeet= services=1 lang= board=
for a in "$@"; do
  case $a in
    --core2) core2=1 ;;
    --board=core2|--board=lafvin) board=${a#--board=} ;;
    --lang=*) lang=${a#--lang=} ;;
    --parakeet) parakeet=1 ;;
    --no-services) services= ;;
    *) echo "unknown option: $a"; exit 2 ;;
  esac
done
if [ -n "$core2" ] && { [ "$board" = core2 ] || { [ -z "$board" ] && grep -q "^RAOUL_BOARD=core2" "$dir/raoul.env" 2>/dev/null; }; }; then
  echo "--core2 adds a second board: the Core2 is already the main one"; exit 2
fi
export PATH="$HOME/.local/bin:$PATH"
command -v claude >/dev/null || echo "NOTE: install Claude Code on this machine and sign in, or Raoul will hear you but not answer."

mkdir -p "$dir/voices"
cp "$src"/hub/*.py "$src"/hub/requirements.txt "$src"/hub/alerts.example.json "$dir/"
mkdir -p "$dir/characters" && cp "$src"/hub/characters/*.bin.z "$dir/characters/"
cd "$dir"
echo "[1/4] Python packages"
if command -v uv >/dev/null; then
  [ -x .venv/bin/python ] || uv venv --quiet --python 3.12 .venv
  uv pip install --quiet --python .venv/bin/python -r requirements.txt
else
  [ -x .venv/bin/python ] || python3.12 -m venv .venv || { echo "need uv (https://docs.astral.sh/uv) or python3.12 with venv"; exit 1; }
  .venv/bin/python -m pip install --quiet -r requirements.txt
fi
echo "[2/4] voices"
for v in en_US-ryan-medium fr_FR-upmc-medium en_US-hfc_male-medium en_GB-cori-medium fr_FR-siwis-medium en_GB-alan-medium en_US-joe-medium fr_FR-tom-medium en_US-lessac-medium; do
  [ -f "voices/$v.onnx" ] || .venv/bin/python -m piper.download_voices --download-dir voices "$v"
done
# settings, yours to edit then restart the services: raoul.env, and raoul2.env for the Core2. An update changes only
# the lines for the options given now.
put() {  # FILE NAME VALUE
  local rest
  rest=$(grep -v "^$2=" "$1" 2>/dev/null) || true
  { [ -z "$rest" ] || printf '%s\n' "$rest"; echo "$2=$3"; } > "$1"
}
grep -q "^RAOUL_LINK=" raoul.env 2>/dev/null || put raoul.env RAOUL_LINK wifi
[ -z "$lang" ] || put raoul.env RAOUL_LANG "$lang"
[ -z "$parakeet" ] || put raoul.env RAOUL_STT parakeet
[ -z "$core2" ] || put raoul.env RAOUL_MIRROR http://127.0.0.1:8767
drop() {  # FILE NAME
  local rest
  rest=$(grep -v "^$2=" "$1" 2>/dev/null) || true
  { [ -z "$rest" ] || printf '%s\n' "$rest"; } > "$1"
}
if [ "$board" = core2 ]; then
  put raoul.env RAOUL_BOARD core2
  drop raoul.env RAOUL_MIRROR  # no second hub to show things on
elif [ "$board" = lafvin ]; then
  drop raoul.env RAOUL_BOARD
fi
[ -z "$core2" ] || [ -z "$lang" ] || put raoul2.env RAOUL_LANG "$lang"
echo "[3/4] speech model (the services then run offline)"
if grep -qE '^RAOUL_STT="?parakeet"?[[:space:]]*$' raoul.env; then
  .venv/bin/python -c "import onnx_asr; onnx_asr.load_model('nemo-parakeet-tdt-0.6b-v3')"
else
  .venv/bin/python -c "from faster_whisper import WhisperModel; WhisperModel('base', device='cpu', compute_type='int8')"
fi
[ -f token ] || { (umask 077; .venv/bin/python -c "import secrets; print(secrets.token_hex(24), end='')" > token); }

[ -n "$services" ] || { echo "[4/4] services skipped"; exit 0; }
echo "[4/4] services"
units="raoul-hub raoul-brain"
[ -z "$core2" ] || units="$units raoul2-hub raoul2-brain"
mkdir -p "$HOME/.config/systemd/user"
for u in $units; do cp "$src/deploy/$u.service" "$HOME/.config/systemd/user/"; done
systemctl --user daemon-reload
if [ "$board" = core2 ]; then systemctl --user disable --now raoul2-hub raoul2-brain 2>/dev/null || true; fi
systemctl --user enable $units
systemctl --user restart $units
loginctl enable-linger "$USER" || echo "NOTE: run 'sudo loginctl enable-linger $USER' so Raoul starts without a login."
echo "Done. On your PC:  hub\\.venv\\Scripts\\python hub\\hubctl.py server <this machine's ssh name>"
