// The SD card (Freenove FNK0104B). The hub keeps Raoul's short sounds on it ('D'), and the board plays them itself ('J'):
// no sound to stream, so they start at once and cost no Wi-Fi. Nothing else on the card is touched.
#pragma once

#ifdef RAOUL_FNK
#include <SD_MMC.h>

static bool sdOk = false;
static uint32_t sdMB = 0;
static int sdLines = 0;  // data lines that work: 4, or 1 on a card that will not do four
static const char *SOUNDS = "/raoul/sounds";

static void sdBegin() {
  SD_MMC.end();  // again, after a card was taken out and put back
  SD_MMC.setPins(38, 40, 39, 41, 48, 47);  // clock, command, data 0..3
  sdOk = SD_MMC.begin("/sdcard", false, false, 20000);  // four data lines; never formats
  sdLines = 4;
  if (!sdOk) {
    SD_MMC.end();
    SD_MMC.setPins(38, 40, 39);
    sdOk = SD_MMC.begin("/sdcard", true, false, 20000);
    sdLines = 1;
  }
  if (!sdOk) return;
  sdMB = SD_MMC.totalBytes() / (1024 * 1024);
  SD_MMC.mkdir("/raoul");
  SD_MMC.mkdir(SOUNDS);
}

// the sounds' folder, mounted again once if it cannot be read (a card pulled out and pushed back)
static File sdFolder() {
  File dir = sdOk ? SD_MMC.open(SOUNDS) : File();
  if (dir && dir.isDirectory()) return dir;
  sdBegin();
  return sdOk ? SD_MMC.open(SOUNDS) : File();
}

static bool soundPath(const char *name, char *path) {
  size_t n = strlen(name);
  if (!n || n > 12) return false;
  for (size_t i = 0; i < n; i++)
    if (!(name[i] >= 'a' && name[i] <= 'z') && !(name[i] >= '0' && name[i] <= '9')) return false;
  snprintf(path, 48, "%s/%s.raw", SOUNDS, name);
  return true;
}

// 'D': [0 = new file, 1 = more] name \0 raw 16 kHz mono sound
static void sdStore(const uint8_t *buf, uint32_t len) {
  if (!sdOk || len < 3) return;
  const char *name = (const char *)buf + 1;
  size_t n = strnlen(name, len - 1);
  char path[48];
  if (n + 2 > len || !soundPath(name, path)) return;
  File f = SD_MMC.open(path, buf[0] ? FILE_APPEND : FILE_WRITE);
  if (!f) return;
  f.write(buf + 1 + n + 1, len - 1 - n - 1);
  f.close();
}

// "snd=name:size,name:size" for the status, so the hub knows what is missing
static int sdList(char *out, size_t room) {
  int n = 0;
  File dir = sdFolder();
  if (!dir) return 0;
  for (File f = dir.openNextFile(); f && n < (int)room - 40; f = dir.openNextFile()) {
    String name = f.name();
    if (name.endsWith(".raw")) n += snprintf(out + n, room - n, "%s%s:%u", n ? "," : "", name.substring(0, name.length() - 4).c_str(), (unsigned)f.size());
  }
  return n;
}

// 'J': play a sound from the card through the same queue the hub's voice uses, at the volume set on the screens
static void sdPlay(const char *name, int volume, void (*queue)(const uint8_t *, size_t)) {
  char path[48];
  if (!sdOk || !soundPath(name, path)) return;
  File f = SD_MMC.open(path);
  if (!f) return;
  static int16_t chunk[1024];
  int gain = constrain(volume, 5, 100);
  for (size_t got; (got = f.read((uint8_t *)chunk, sizeof(chunk))) > 1;) {
    for (size_t i = 0; i < got / 2; i++) chunk[i] = chunk[i] * gain / 100;
    queue((const uint8_t *)chunk, got & ~(size_t)1);
  }
  f.close();
}
#else
static bool sdOk = false;
static uint32_t sdMB = 0;
static void sdBegin() {}
static void sdStore(const uint8_t *, uint32_t) {}
static int sdList(char *, size_t) { return 0; }
static void sdPlay(const char *, int, void (*)(const uint8_t *, size_t)) {}
#endif
