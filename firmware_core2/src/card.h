// The SD card, on both boards. The hub keeps Raoul's short sounds and the weather icons on it ('D'), and the board
// plays or draws them itself ('J', and the scenes): nothing to stream, so they start at once and cost no Wi-Fi. The
// voice notes live there too (notes.h). Only /raoul is ever written.
//
// A card that misbehaves must not take the board down with it:
// - every use of the card holds sdLock (one recursive mutex) and checks sdOk first;
// - a read or a write that fails sets sdOk false at once, so every later use stops; the card is unmounted afterwards,
//   from sdTick() in the loop, where no File is open any more but the note being played, which is closed first;
// - a card that cannot be mounted is tried again after 5 s, then after 30 s, then not until the Notes are touched
//   (sdWake) or the board starts again. Each failed mount runs the SD driver through its error paths (time-outs, data
//   that arrives after the driver gave up on it), and a card re-initialised over and over that way corrupted the heap.
//
// Two drivers, one for each board; all the rest of this file, and notes.h, is the same for both. sdFs is the driver's
// fs::FS (open, remove, mkdir, exists; its File reads, writes, seeks and lists alike), sdDriverBegin() mounts the card
// with so many data lines, sdFs.end() unmounts it, sdFs.totalBytes() is its size.
// - Freenove FNK0104B: SD_MMC, the S3's own SD host, four data lines (one, on a card that will not do four).
// - M5Stack Core2: the Arduino SD library over SPI (CS GPIO 4, SCK 18, MISO 38, MOSI 23), on the screen's bus.
//   How the two share it:
//   * M5GFX (0.2.36, lgfx/v1/platforms/esp32/common.inl, spi::init) drives the screen on VSPI (SPI3_HOST) through
//     the Arduino SPI object itself: it calls SPI.begin(18, 38, 23) and keeps SPI.bus(). The SD library is handed
//     that same SPI, so the screen and the card take one and the same lock, the bus mutex of esp32-hal-spi: the
//     screen's startWrite() through spiSimpleTransaction(), each of the card's commands and sectors through
//     SPI.beginTransaction(). Whoever holds it sets the clock and the mode it needs; M5GFX gives the bus back in full
//     duplex, for the card (Bus_SPI::endTransaction).
//   * Each has its own chip select: the screen's (GPIO 5) is up whenever M5GFX lets go of the bus; the card's (4) is
//     driven up from the first mount on (sdThere), and down only inside a card transaction.
//   * One never waits for the other in the middle of a transfer. LVGL flushes from lv_timer_handler() in loop() (ui.h,
//     flushCb: startWrite, pushImage, endWrite, which waits for the last byte to go before it lets go), and every use
//     of the card is in loop() too (the frames, notesTick, sdTick, the scenes' icons, the pages' taps), between two
//     flushes. No use of the card may ever come between a startWrite() and its endWrite(): the bus mutex is not
//     recursive, the card would wait for it forever.
//   * An empty slot is found so in a millisecond (sdThere: one GO_IDLE_STATE), not by the library's time-outs (a
//     second or so at each try): it costs nothing at boot nor at the later tries, and is not logged.
#pragma once
#include <esp_log.h>

// The driver's header goes through a macro, and each env's lib_deps names its library (platformio.ini): the library
// finder reads every #include whatever #ifdef is around it, and would build and link both drivers into both images.
#ifdef RAOUL_FNK
#define RAOUL_SD_DRIVER <SD_MMC.h>
#else
#define RAOUL_SD_DRIVER <SD.h>
#endif
#include RAOUL_SD_DRIVER

#ifdef RAOUL_FNK
static fs::SDMMCFS &sdFs = SD_MMC;
static const int SD_LINES[] = {4, 1};  // data lines tried, best first
static const bool sdSlotEmpty = false;  // its host cannot tell an empty slot from a card that does not answer

static bool sdDriverBegin(int lines) {
  if (lines == 4) SD_MMC.setPins(38, 40, 39, 41, 48, 47);  // clock, command, data 0..3
  else SD_MMC.setPins(38, 40, 39);
  return SD_MMC.begin("/sdcard", lines == 1, false, 20000);  // never formats
}
#else
#include <SPI.h>
static fs::SDFS &sdFs = SD;
static const int SD_LINES[] = {1};  // SPI: one each way
static const int SD_CS = 4;
static bool sdSlotEmpty = false;  // the last try found nobody in the slot: not a card gone wrong, nothing to log

// Is there a card? One answers GO_IDLE_STATE (CMD0) with "idle" (0x01) within 8 bytes; an empty slot never does.
static bool sdThere() {
  static const uint8_t CMD0[] = {0x40, 0, 0, 0, 0, 0x95};
  pinMode(SD_CS, OUTPUT);
  digitalWrite(SD_CS, HIGH);
  uint8_t r = 0xFF;
  SPI.beginTransaction(SPISettings(400000, MSBFIRST, SPI_MODE0));  // the bus mutex, as the SD library takes it
  for (int tries = 0; tries < 2 && r != 0x01; tries++) {
    for (int i = 0; i < 10; i++) SPI.transfer(0xFF);  // 80 clocks unselected: a card just put in wakes up
    digitalWrite(SD_CS, LOW);
    SPI.transfer(0xFF);
    for (uint8_t b : CMD0) SPI.transfer(b);
    r = 0xFF;
    for (int i = 0; i < 9 && (r & 0x80); i++) r = SPI.transfer(0xFF);
    digitalWrite(SD_CS, HIGH);
    SPI.transfer(0xFF);  // the card lets go of MISO
  }
  SPI.endTransaction();
  return r == 0x01;
}

static bool sdDriverBegin(int) {
  SPI.begin(18, 38, 23);  // M5GFX began it on these pins already, and then this does nothing: never the defaults
  sdSlotEmpty = !sdThere();
  return !sdSlotEmpty && SD.begin(SD_CS, SPI, 25000000, "/sdcard");  // never formats (the library's default)
}
#endif

static bool sdOk = false;  // mounted, and answering: whoever uses the card checks it, under sdLock
static uint32_t sdMB = 0;
static int sdLines = 0;  // data lines that work: 4, or 1 on a card that will not do four (and always 1 over SPI)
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
  File d = sdFs.open("/raoul");
  if (d && d.isDirectory()) return true;
  sdFail(what);
  return false;
}

// after a failure: the next try in 5 s, then in 30 s, then none
static void sdPlan() {
  sdTries++;
  uint32_t wait = sdTries == 1 ? 5000 : sdTries == 2 ? 30000 : 0;
  sdRetryAt = wait ? (millis() + wait) | 1 : 0;
  if (sdSlotEmpty) return;  // the Core2 saw nobody in the slot
  if (wait) SD_LOG("no card, or it does not answer: next try in %u s", (unsigned)(wait / 1000));
  else SD_LOG("no card, or it does not answer: no more tries until the Notes are touched");
}

static bool sdFolder(const char *path) {  // there, or made
  File d = sdFs.open(path);
  if (d && d.isDirectory()) return true;
  d.close();
  if (!sdFs.mkdir(path)) return false;
  d = sdFs.open(path);
  return d && d.isDirectory();
}

static bool sdMountWith(int lines) {
  if (!sdDriverBegin(lines)) return false;
  bool ok = sdFolder("/raoul");
  for (const char *f : FOLDERS) {
    char dir[24];
    snprintf(dir, sizeof(dir), "/raoul/%s", f);
    ok = ok && sdFolder(dir);
  }
  if (!ok) sdFs.end();  // mounted, but it does not read: as good as none
  return ok;
}

// only ever called with nothing mounted and nothing open on the card
static bool sdMount() {
  SdLock lock;
  sdFs.end();  // clears whatever an attempt left half done
  sdLines = 0;
  for (int lines : SD_LINES)
    if (!sdLines && sdMountWith(lines)) sdLines = lines;
  sdOk = sdLines > 0;
  sdMB = sdOk ? sdFs.totalBytes() / (1024 * 1024) : 0;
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
    sdFs.end();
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
  File f = sdFs.open(path, buf[0] ? FILE_APPEND : FILE_WRITE);  // its folder is there: this cannot fail on a good card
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
  File dir = sdFs.open(path);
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
  File f = sdFs.open(path);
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
  File f = sdFs.open(path);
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
