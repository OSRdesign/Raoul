# For development: build the first board's firmware on the server, flash it from this PC.  bash hub/flash.sh [COMx]
# A new board needs a full upload once instead:  cd firmware && pio run -t upload --upload-port COMx
set -e
cd "$(dirname "$0")/../firmware"
host=$(cat ../hub/remote.txt)
mkdir -p bin
tar --exclude=.pio --exclude=bin -cf - . | ssh "$host" 'mkdir -p ~/raoul-fw && tar -xf - -C ~/raoul-fw'
ssh "$host" 'bash -lc "cd ~/raoul-fw && timeout 500 pio run > run.log 2>&1 || { grep error: run.log; exit 1; }"'
ssh "$host" 'tar -cf - -C ~/raoul-fw/.pio/build/raoul firmware.bin' | tar -xf - -C bin
[ -f bin/boot_app0.bin ] || cp "$USERPROFILE/.platformio/packages/framework-arduinoespressif32/tools/partitions/boot_app0.bin" bin/
PYTHONUTF8=1 timeout 110 "$USERPROFILE/.platformio/penv/Scripts/esptool.exe" --port "${1:-COM37}" write-flash 0xe000 bin/boot_app0.bin 0x10000 bin/firmware.bin > flash.log 2>&1 && echo flashed
