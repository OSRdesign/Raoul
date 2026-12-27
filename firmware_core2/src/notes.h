// Voice notes (touch UI; the Freenove board only has the SD card, card.h). The hub hears a note, and sends its sound
// and its words to the SD card ('D'); from then on the board lists, plays and deletes them by itself. A note is two small files in /raoul/notes:
//   <id>.raw  16 kHz s16 mono sound            <id>.txt  one byte, "1" not heard yet or "0" heard, then the words
// The id is "n" and the time (seconds, local) in base 36, so a sort by name is a sort by time.
#pragma once

#ifdef RAOUL_TOUCHUI
struct Note { char id[8]; bool fresh; uint16_t secs; char text[164]; };
static const int MAX_NOTES = 40;
static Note notes[MAX_NOTES];
static int noteCount = 0, noteNew = 0;
static int noteOpened = -1;      // the note on screen, or none
static int noteAt = 0;           // the first row of the list
static File noteFile;            // the sound being played
static size_t noteSize = 0;      // its length
static bool notePlaying = false, noteChain = false;  // chain: go on to the next note not heard yet
static bool noteRecording = false;  // the Rec button was tapped: the hub is listening until Stop
static uint32_t noteRecStart = 0;

static size_t soundQueued();  // main.cpp: what waits to be played
static void soundStop();      // main.cpp: drop it
static void queueAudio(const uint8_t *data, size_t len);
static void uiWake();
static void uiTurnTo(int page);
static void uiLight();

static void notePath(const Note &n, const char *ending, char *path) { snprintf(path, 40, "/raoul/notes/%s%s", n.id, ending); }

static void noteHalt() {  // stop the sound; what is on the screen stays
  SdLock lock;
  notePlaying = noteChain = false;
  if (noteFile) noteFile.close();
}

static void notesNone() {  // no card, or it went bad: nothing listed, nothing open, nothing playing
  noteHalt();
  noteCount = noteNew = 0;
  noteOpened = -1;
  noteAt = 0;
}

// card.h, just before the card is unmounted
static void notesCardGone() {
  if (notePlaying) soundStop();
  notesNone();
}

static void notesScan() {
  SdLock lock;
  char keep[8] = "";  // the note on screen stays the same one when another arrives
  if (noteOpened >= 0 && noteOpened < noteCount) strlcpy(keep, notes[noteOpened].id, sizeof(keep));
  noteCount = noteNew = 0;
  noteDirty = false;
  File dir = sdOk ? SD_MMC.open("/raoul/notes") : File();
  if (!dir || !dir.isDirectory()) {
    sdFail("notes");  // made at the mount
    return notesNone();
  }
  for (File f = dir.openNextFile(); f; f = dir.openNextFile()) {  // the newest MAX_NOTES, newest first
    String name = f.name();
    if (!name.endsWith(".txt") || name.length() != 11) continue;
    String id = name.substring(0, 7);
    int at = noteCount;
    while (at > 0 && strcmp(notes[at - 1].id, id.c_str()) < 0) at--;
    if (at >= MAX_NOTES) continue;
    if (noteCount < MAX_NOTES) noteCount++;
    for (int i = noteCount - 1; i > at; i--) notes[i] = notes[i - 1];
    memset(&notes[at], 0, sizeof(Note));
    strlcpy(notes[at].id, id.c_str(), sizeof(notes[at].id));
  }
  dir.close();
  for (int i = 0; i < noteCount && sdOk; i++) {
    Note &n = notes[i];
    char path[40];
    notePath(n, ".txt", path);
    File t = SD_MMC.open(path);
    if (!t) {
      sdFail("open");  // it was listed a moment ago
      break;
    }
    size_t size = t.size();
    int first = t.read();
    n.fresh = first == '1';
    size_t want = size > 1 ? min(size - 1, sizeof(n.text) - 1) : 0;
    size_t got = want ? t.read((uint8_t *)n.text, want) : 0;
    if (got > want) got = 0;
    n.text[got] = 0;
    t.close();
    if ((size && first < 0) || got < want) sdFail("read");
    notePath(n, ".raw", path);
    File s = SD_MMC.open(path);
    if (s) n.secs = min((size_t)s.size() / 32000, (size_t)3600), s.close();
    noteNew += n.fresh;
  }
  if (!sdOk) return notesNone();  // the card went bad half-way: what was read is not trusted
  if (noteAt >= noteCount) noteAt = 0;
  noteOpened = -1;
  for (int i = 0; i < noteCount && *keep; i++)
    if (!strcmp(notes[i].id, keep)) noteOpened = i;
}

static void noteClose() {
  noteHalt();
  soundStop();
  noteOpened = -1;
}

static void noteMarkHeard(Note &n) {
  if (!n.fresh) return;
  n.fresh = false;  // here at once, whatever the card says: a chain of new notes must go on
  noteNew--;
  SdLock lock;
  if (!sdOk) return;
  char path[40];
  notePath(n, ".txt", path);
  File t = SD_MMC.open(path, "r+");
  if (!t) return sdFail("open to write");  // it was listed
  bool done = t.write((const uint8_t *)"0", 1) == 1;
  t.close();
  if (!done) sdFail("write");
}

static void notePlay(int i) {  // opens the note and starts it
  SdLock lock;
  if (i < 0 || i >= noteCount) return;
  bool chain = noteChain;
  if (noteFile) soundStop();  // another note was playing; Raoul's own voice is let finish
  noteHalt();
  noteChain = chain;
  char path[40];
  notePath(notes[i], ".raw", path);
  noteFile = sdOk ? SD_MMC.open(path) : File();
  if (!noteFile && sdOk) sdAnswers("open");
  noteSize = noteFile ? noteFile.size() : 0;
  noteOpened = i;
  notePlaying = (bool)noteFile;
  noteMarkHeard(notes[i]);
}

static void noteDelete(int i) {
  SdLock lock;
  if (i < 0 || i >= noteCount) return;
  noteClose();
  if (sdOk) {
    char path[40];
    notePath(notes[i], ".raw", path);
    SD_MMC.remove(path);
    notePath(notes[i], ".txt", path);
    SD_MMC.remove(path);
  }
  notesScan();
}

static void notePause() {
  SdLock lock;
  if (!noteFile) return;
  if (notePlaying) {
    size_t back = soundQueued() & ~(size_t)1, at = noteFile.position();
    soundStop();
    if (at == (size_t)-1 || !noteFile.seek(at > back ? at - back : 0)) sdFail("seek");
    notePlaying = false;
  } else {
    notePlaying = sdOk;
  }
}

// seconds of this note played so far
static int noteHeard() {
  SdLock lock;
  if (!noteFile) return noteOpened >= 0 && noteOpened < noteCount ? notes[noteOpened].secs : 0;
  size_t at = noteFile.position(), queued = notePlaying ? soundQueued() : 0;
  if (at == (size_t)-1) at = 0;  // a file gone bad
  return (at > queued ? at - queued : 0) / 32000;
}

// the hub's words: "play last", "play new", "play 2", "delete last", "delete 2", "delete all", "stop"
static void notesCommand(const char *cmd) {
  SdLock lock;
  if (noteDirty) notesScan();
  int n = noteCount;
  if (!strcmp(cmd, "rec done")) return void(noteRecording = false);  // the hub has what it needed
  if (!strcmp(cmd, "stop")) return noteClose();
  if (!strcmp(cmd, "delete all")) {
    noteClose();
    for (int i = 0; i < n && sdOk; i++) {
      char path[40];
      notePath(notes[i], ".raw", path);
      SD_MMC.remove(path);
      notePath(notes[i], ".txt", path);
      SD_MMC.remove(path);
    }
    return notesScan();
  }
  bool play = !strncmp(cmd, "play ", 5), del = !strncmp(cmd, "delete ", 7);
  if (!play && !del) return;
  const char *which = cmd + (play ? 5 : 7);
  int at = !strcmp(which, "last") ? 0 : !strcmp(which, "open") ? noteOpened : atoi(which) - 1;  // 1 is the newest
  if (play && !strcmp(which, "new")) {  // the oldest one not heard yet first
    for (at = n - 1; at >= 0 && !notes[at].fresh; at--) {}
    noteChain = true;
  }
  if (at < 0 || at >= n) return;
  if (del) return noteDelete(at);
  uiWake();
  uiTurnTo(PAGE_NOTES);
  uiLight();
  notePlay(at);
}

// once per loop: the sound goes to the speaker half a second ahead, so a pause or a Back is heard at once
static void notesTick() {
  if (noteDirty) notesScan();
  if (noteRecording) {
    uiActive = millis();
    if (millis() - noteRecStart > 70000) noteRecording = false;  // the hub stops at a minute; this is for a hub that went away
  }
  if (!notePlaying || !noteFile) return;
  uiActive = millis();  // a note being heard keeps the screen on
  if (soundQueued() > 12000) return;
  SdLock lock;
  static int16_t chunk[1024];
  size_t got = sdOk ? noteFile.read((uint8_t *)chunk, sizeof(chunk)) : 0;
  if (got > sizeof(chunk)) got = 0;
  if (got > 1) {
    int gain = constrain(uiVolume, 5, 100);
    for (size_t i = 0; i < got / 2; i++) chunk[i] = chunk[i] * gain / 100;
    queueAudio((const uint8_t *)chunk, got & ~(size_t)1);
    return;
  }
  size_t pos = sdOk ? noteFile.position() : 0;
  if (sdOk && (pos < noteSize || pos == (size_t)-1)) sdFail("read");  // nothing more before the end: the card failed
  if (!sdOk) return noteHalt();  // what was queued plays out; the note stays on the screen until the card goes
  if (soundQueued() > 1) return;  // the end is still being played
  noteFile.close();
  notePlaying = false;
  if (noteChain) {  // the next one not heard yet, oldest first
    int at = noteCount - 1;
    while (at >= 0 && !notes[at].fresh) at--;
    if (at >= 0) notePlay(at);
    else noteChain = false;
  }
}
#endif
