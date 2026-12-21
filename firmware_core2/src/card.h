// The SD card (Freenove FNK0104B). The hub keeps Raoul's short sounds and the weather icons on it ('D'), and the board
// plays or draws them itself ('J', and the scenes): nothing to stream, so they start at once and cost no Wi-Fi.
// Only /raoul is ever written.
#pragma once

#ifdef RAOUL_FNK
#include <SD_MMC.h>

static bool sdOk = false;
static uint32_t sdMB = 0;
static int sdLines = 0;  // data lines that work: 4, or 1 on a card that will not do four
static const char *FOLDERS[] = {"sounds", "icons", "notes", "notes"};
static const char *ENDINGS[] = {".raw", ".bin", ".raw", ".txt"};
static volatile bool noteDirty = false;  // a note's words arrived: the Notes page must read the folder again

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
  for (const char *f : FOLDERS) {
    char dir[24];
    snprintf(dir, sizeof(dir), "/raoul/%s", f);
    SD_MMC.mkdir(dir);
  }
}

// "boot" (a sound), "sounds/boot" or "icons/rain" -> /raoul/sounds/boot.raw, /raoul/icons/rain.bin;
// "notes/n1abcde" is a voice note's sound, "notet/n1abcde" its words
static bool cardPath(const char *name, char *path) {
  int kind = 0;
  if (!strncmp(name, "icons/", 6)) kind = 1, name += 6;
  else if (!strncmp(name, "notes/", 6)) kind = 2, name += 6;
  else if (!strncmp(name, "notet/", 6)) kind = 3, name += 6;
  else if (!strncmp(name, "sounds/", 7)) name += 7;
  size_t n = strlen(name);
  if (!n || n > 12) return false;
  for (size_t i = 0; i < n; i++)
    if (!(name[i] >= 'a' && name[i] <= 'z') && !(name[i] >= '0' && name[i] <= '9')) return false;
  snprintf(path, 48, "/raoul/%s/%s%s", FOLDERS[kind], name, ENDINGS[kind]);
  return true;
}

// 'D': [0 = new file, 1 = more] name \0 bytes
static void sdStore(const uint8_t *buf, uint32_t len) {
  if (!sdOk || len < 3) return;
  const char *name = (const char *)buf + 1;
  size_t n = strnlen(name, len - 1);
  char path[48];
  if (n + 2 > len || !cardPath(name, path)) return;
  File f = SD_MMC.open(path, buf[0] ? FILE_APPEND : FILE_WRITE);
  if (!f) return;
  f.write(buf + 1 + n + 1, len - 1 - n - 1);
  f.close();
  if (!strncmp(name, "notet/", 6)) noteDirty = true;  // the words come last
}

// the folder, mounted again once if it cannot be read (a card pulled out and pushed back)
static File sdFolder(const char *folder) {
  char dir[24];
  snprintf(dir, sizeof(dir), "/raoul/%s", folder);
  File d = sdOk ? SD_MMC.open(dir) : File();
  if (d && d.isDirectory()) return d;
  sdBegin();
  return sdOk ? SD_MMC.open(dir) : File();
}

// "name:size,name:size" of a folder, so the hub knows what is missing
static int sdList(char *out, size_t room, const char *folder = "sounds") {
  int n = 0;
  File dir = sdFolder(folder);
  if (!dir) return 0;
  for (File f = dir.openNextFile(); f && n < (int)room - 40; f = dir.openNextFile()) {
    String name = f.name();
    int dot = name.lastIndexOf('.');
    if (dot > 0) n += snprintf(out + n, room - n, "%s%s:%u", n ? "," : "", name.substring(0, dot).c_str(), (unsigned)f.size());
  }
  return n;
}

// a whole file into memory (an icon); the caller keeps it
static uint8_t *sdLoad(const char *name, size_t *size) {
  char path[48];
  if (!sdOk || !cardPath(name, path)) return nullptr;
  File f = SD_MMC.open(path);
  if (!f) return nullptr;
  *size = f.size();
  uint8_t *data = (uint8_t *)ps_malloc(*size);
  if (data && f.read(data, *size) != *size) free(data), data = nullptr;
  f.close();
  return data;
}

// 'J': play a sound from the card through the same queue the hub's voice uses, at the volume set on the screens
static void sdPlay(const char *name, int volume, void (*queue)(const uint8_t *, size_t)) {
  char path[48];
  if (!sdOk || !cardPath(name, path)) return;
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
static int sdLines = 0;
static void sdBegin() {}
static void sdStore(const uint8_t *, uint32_t) {}
static int sdList(char *, size_t, const char * = "sounds") { return 0; }
static uint8_t *sdLoad(const char *, size_t *) { return nullptr; }
static void sdPlay(const char *, int, void (*)(const uint8_t *, size_t)) {}
#endif
