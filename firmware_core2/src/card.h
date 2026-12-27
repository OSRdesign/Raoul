// The SD card (Freenove FNK0104B). The hub keeps Raoul's short sounds and the weather icons on it ('D'), and the board
// plays or draws them itself ('J', and the scenes): nothing to stream, so they start at once and cost no Wi-Fi.
// Only /raoul is ever written.
//
// A card that misbehaves must not take the board down with it:
// - every use of the card holds sdLock (one recursive mutex) and checks sdOk first;
// - a read or a write that fails sets sdOk false at once, so every later use stops; the card is unmounted afterwards,
//   from sdTick() in the loop, where no File is open any more but the note being played, which is closed first;
// - a card that cannot be mounted is tried again after 5 s, then after 30 s, then not until the Notes are touched
//   (sdWake) or the board starts again. Each failed mount runs the SD driver through its error paths (time-outs, data
//   that arrives after the driver gave up on it), and a card re-initialised over and over that way corrupted the heap.
#pragma once

#ifdef RAOUL_FNK
#include <SD_MMC.h>
#include <esp_log.h>

static bool sdOk = false;  // mounted, and answering: whoever uses the card checks it, under sdLock
static uint32_t sdMB = 0;
static int sdLines = 0;  // data lines that work: 4, or 1 on a card that will not do four
static const char *FOLDERS[] = {"sounds", "icons", "notes", "notes"};
static const char *ENDINGS[] = {".raw", ".bin", ".raw", ".txt"};
static volatile bool noteDirty = false;  // a note's words arrived: the Notes page must read the folder again

static SemaphoreHandle_t sdMutex;
static bool sdBroken = false;   // a read or a write failed: unmounted at the next sdTick()
static int sdTries = 0;         // mounts in a row that failed or went bad
static uint32_t sdRetryAt = 0;  // millis() of the next mount, or 0: none planned
static uint32_t sdMountedAt = 0;

static void notesCardGone();  // notes.h: the note being played is closed before the card goes

// a line in the log, at the level the libraries are built to show (the frames' port carries it, as it does theirs)
#define SD_LOG(format, ...) \
  esp_log_write(ESP_LOG_ERROR, "raoul_sd", "E (%lu) raoul_sd: " format "\n", (unsigned long)esp_log_timestamp(), ##__VA_ARGS__)

#ifdef RAOUL_SD_DEBUG  // debugging only, never in a build that is handed out: the heap checked around every use of the card
static int sdDepth = 0;
static void sdProbe(const char *where) {
  if (!heap_caps_check_integrity_all(true)) SD_LOG("heap corrupt (%s)", where);
  UBaseType_t left = uxTaskGetStackHighWaterMark(nullptr);
  if (left < 1024) SD_LOG("%s: %u bytes of stack left in %s", where, (unsigned)left, pcTaskGetName(nullptr));
}
#endif

struct SdLock {
  SdLock() {
    if (!sdMutex) sdMutex = xSemaphoreCreateRecursiveMutex();  // first used in setup(), before the other tasks start
    xSemaphoreTakeRecursive(sdMutex, portMAX_DELAY);
#ifdef RAOUL_SD_DEBUG
    if (!sdDepth++) sdProbe("before");
#endif
  }
  ~SdLock() {
#ifdef RAOUL_SD_DEBUG
    if (!--sdDepth) sdProbe("after");
#endif
    xSemaphoreGiveRecursive(sdMutex);
  }
};

// a read or a write went wrong: nobody uses the card from now on, and sdTick() unmounts it
static void sdFail(const char *what) {
  SdLock lock;
  if (!sdOk) return;
  sdOk = false;
  sdBroken = true;
  SD_LOG("%s failed: the card is dropped", what);
}

// a file that may well be missing (one the hub named, a note's sound) could not be opened: is it the file, or the card?
// What must be there, as the folders made at the mount or a note just listed, fails at once instead: this check can
// be answered from what FatFs keeps in memory.
static bool sdAnswers(const char *what) {
  SdLock lock;
  if (!sdOk) return false;
  File d = SD_MMC.open("/raoul");
  if (d && d.isDirectory()) return true;
  sdFail(what);
  return false;
}

// after a failure: the next try in 5 s, then in 30 s, then none
static void sdPlan() {
  sdTries++;
  uint32_t wait = sdTries == 1 ? 5000 : sdTries == 2 ? 30000 : 0;
  sdRetryAt = wait ? (millis() + wait) | 1 : 0;
  if (wait) SD_LOG("no card, or it does not answer: next try in %u s", (unsigned)(wait / 1000));
  else SD_LOG("no card, or it does not answer: no more tries until the Notes are touched");
}

static bool sdFolder(const char *path) {  // there, or made
  File d = SD_MMC.open(path);
  if (d && d.isDirectory()) return true;
  d.close();
  if (!SD_MMC.mkdir(path)) return false;
  d = SD_MMC.open(path);
  return d && d.isDirectory();
}

static bool sdMountWith(int lines) {
  if (lines == 4) SD_MMC.setPins(38, 40, 39, 41, 48, 47);  // clock, command, data 0..3
  else SD_MMC.setPins(38, 40, 39);
  if (!SD_MMC.begin("/sdcard", lines == 1, false, 20000)) return false;  // never formats
  bool ok = sdFolder("/raoul");
  for (const char *f : FOLDERS) {
    char dir[24];
    snprintf(dir, sizeof(dir), "/raoul/%s", f);
    ok = ok && sdFolder(dir);
  }
  if (!ok) SD_MMC.end();  // mounted, but it does not read: as good as none
  return ok;
}

// only ever called with nothing mounted and nothing open on the card
static bool sdMount() {
  SdLock lock;
  SD_MMC.end();  // clears whatever an attempt left half done
  sdLines = sdMountWith(4) ? 4 : sdMountWith(1) ? 1 : 0;
  sdOk = sdLines > 0;
  sdMB = sdOk ? SD_MMC.totalBytes() / (1024 * 1024) : 0;
  if (!sdOk) return false;
  sdMountedAt = millis();
  noteDirty = true;  // the Notes page reads the folder
  SD_LOG("mounted: %u MB, %d data lines", (unsigned)sdMB, sdLines);
  return true;
}

static void sdBegin() {  // setup()
  SdLock lock;
  if (!sdMount()) sdPlan();
}

// once per loop, outside every use of the card: unmounts a card that went bad, and tries again when it is time
static void sdTick() {
  SdLock lock;
  if (sdBroken) {
    sdBroken = false;
    notesCardGone();
    SD_MMC.end();
    sdMB = 0;
    sdLines = 0;
    noteDirty = true;  // the Notes page empties
    sdPlan();
  }
  if (sdOk && sdTries && millis() - sdMountedAt > 600000) sdTries = 0;  // ten good minutes: the back-off starts afresh
  if (sdOk || !sdRetryAt || (int32_t)(millis() - sdRetryAt) < 0) return;
  sdRetryAt = 0;
  if (!sdMount()) sdPlan();
}

// a touch on the Notes: a card given up on is tried once more, at the next sdTick()
static void sdWake() {
  SdLock lock;
  if (sdOk || sdBroken || sdRetryAt) return;  // mounted, or a try is already on its way
  sdTries = 0;
  sdRetryAt = millis() | 1;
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
  SdLock lock;
  if (!sdOk || len < 3) return;
  const char *name = (const char *)buf + 1;
  size_t n = strnlen(name, len - 1);
  char path[48];
  if (n + 2 > len || !cardPath(name, path)) return;
  File f = SD_MMC.open(path, buf[0] ? FILE_APPEND : FILE_WRITE);  // its folder is there: this cannot fail on a good card
  if (!f) return sdFail("open to write");
  size_t want = len - n - 2;
  bool whole = f.write(buf + n + 2, want) == want;
  f.close();
  if (!whole) return sdFail("write");
  if (!strncmp(name, "notet/", 6)) noteDirty = true;  // the words come last
}

// "name:size,name:size" of a folder, so the hub knows what is missing; only whole entries
static int sdList(char *out, size_t room, const char *folder = "sounds") {
  SdLock lock;
  int n = 0;
  if (room) *out = 0;
  if (!sdOk || room < 48) return 0;
  char path[24];
  snprintf(path, sizeof(path), "/raoul/%s", folder);
  File dir = SD_MMC.open(path);
  if (!dir || !dir.isDirectory()) return sdFail("list"), 0;  // made at the mount
  for (File f = dir.openNextFile(); f && n < (int)room - 40; f = dir.openNextFile()) {
    String name = f.name();
    int dot = name.lastIndexOf('.');
    if (dot <= 0) continue;
    int k = snprintf(out + n, room - n, "%s%s:%u", n ? "," : "", name.substring(0, dot).c_str(), (unsigned)f.size());
    if (k < 0 || k >= (int)room - n) {  // it would not fit whole: the list stops before it
      out[n] = 0;
      break;
    }
    n += k;
  }
  return n;
}

// a whole file into memory (an icon); the caller keeps it
static uint8_t *sdLoad(const char *name, size_t *size) {
  static const size_t MOST = 320 * 240 * 3 + 4;  // an icon as big as the screen
  SdLock lock;
  char path[48];
  *size = 0;
  if (!sdOk || !cardPath(name, path)) return nullptr;
  File f = SD_MMC.open(path);
  if (!f) return sdAnswers("open"), nullptr;
  size_t n = f.size();
  if (!n || n > MOST) return nullptr;
  uint8_t *data = (uint8_t *)ps_malloc(n);
  if (!data) return nullptr;
  if (f.read(data, n) != n) {
    free(data);
    sdFail("read");
    return nullptr;
  }
  *size = n;
  return data;
}

// 'J': play a sound from the card through the same queue the hub's voice uses, at the volume set on the screens
static void sdPlay(const char *name, int volume, void (*queue)(const uint8_t *, size_t)) {
  SdLock lock;
  char path[48];
  if (!sdOk || !cardPath(name, path)) return;
  File f = SD_MMC.open(path);
  if (!f) return void(sdAnswers("open"));
  static int16_t chunk[1024];
  int gain = constrain(volume, 5, 100);
  size_t size = f.size(), done = 0;
  for (size_t got; (got = f.read((uint8_t *)chunk, sizeof(chunk))) > 1 && got <= sizeof(chunk);) {
    done += got;
    for (size_t i = 0; i < got / 2; i++) chunk[i] = chunk[i] * gain / 100;
    queue((const uint8_t *)chunk, got & ~(size_t)1);
  }
  if (done + 1 < size) sdFail("read");  // it stopped before the end (an odd last byte is never played)
}
#else
// No card on the Core2 (its slot is not used): sdOk stays false, so the Notes app (notes.h, whose every use of the card
// waits for sdOk) finds none, as the Freenove board does without one.
#include <SD_MMC.h>
static bool sdOk = false;
static uint32_t sdMB = 0;
static int sdLines = 0;
static volatile bool noteDirty = false;
struct SdLock {
  SdLock() {}
};
static void sdFail(const char *) {}
static bool sdAnswers(const char *) { return false; }
static void sdWake() {}
static void sdBegin() {}
static void sdStore(const uint8_t *, uint32_t) {}
static int sdList(char *, size_t, const char * = "sounds") { return 0; }
static uint8_t *sdLoad(const char *, size_t *) { return nullptr; }
static void sdPlay(const char *, int, void (*)(const uint8_t *, size_t)) {}
#endif
