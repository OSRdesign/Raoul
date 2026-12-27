// The screens beside the face, on a touch board: clock, sessions and agents, settings. Swipe sideways to change.
// The touch UI (RAOUL_TOUCHUI, both boards) has a home instead (launch.h), its apps are these pages, and swipes from
// the edges lead around.
// Included by ui.h. The touch task only reports gestures (uiGesture); everything is drawn from the loop task.
#pragma once
#include <Preferences.h>
#include <WiFi.h>
#include <time.h>
#include "digits.h"

static void uiSend(const char *text);  // to the hub (main.cpp)

enum Page { PAGE_FACE, PAGE_CLOCK, PAGE_SESSIONS, PAGE_HOME,
#ifdef RAOUL_TOUCHUI
            PAGE_NOTES,   // voice notes kept on the SD card
            PAGE_LAUNCH,  // the home: Raoul, the time and the apps (launch.h)
            PAGE_ALARMS,  // the Clock app: alarms, timers, a stopwatch (clock.h)
            PAGE_BOARD,   // the Board app: the whiteboard cards kept (board.h)
#endif
            PAGE_SETTINGS, PAGES };
// G_HOME, G_BACK and G_SHADE are swipes that start at an edge of the screen; G_DRAG, a finger still moving over the
// quick settings, the ring's knob, one of the Clock app's wheels or a whiteboard card; G_DROP, the finger on a wheel
// or a card lifted, with how fast it went along it (touch UI only)
enum Gesture : uint8_t { G_TAP, G_LONG, G_LEFT, G_RIGHT, G_UP, G_DOWN, G_HOME, G_BACK, G_SHADE, G_DRAG, G_DROP };
struct Touched { uint8_t kind; int16_t x, y, x0, y0, v; };  // x0, y0: where a swipe started; v: px/s along the wheel (G_DROP)

static volatile uint8_t uiPage = PAGE_FACE;
static volatile bool uiDark = false, uiFinger = false;
static volatile uint32_t uiActive = 0;  // the last touch, or the last time Raoul had something to say
static QueueHandle_t touchQueue;

#ifdef RAOUL_TOUCHUI
// A swipe that starts this close to an edge belongs to the system, whatever page is up:
// up from the bottom goes home, right from the left goes back, down from the top pulls the quick settings.
static const int EDGE_TOP = 16, EDGE_BOTTOM = 224, EDGE_LEFT = 14;
static bool uiEdge(int x, int y) { return x >= 0 && y >= 0 && (y < EDGE_TOP || y >= EDGE_BOTTOM || x < EDGE_LEFT); }
#endif

#ifdef RAOUL_TOUCHUI
// On Raoul's face and the home nothing scrolls up and down, so there a vertical swipe may set off well clear of the
// edge (the bottom and top 56 px) and still go home or pull the quick settings. Everywhere else, and over a card, the
// quick settings or the ring, only the 16 px edge does, as a list or a wheel there turns with the same swipe.
static bool uiBoardUp();
static bool uiShadeUp();
static bool uiRingUp();
static const int EDGE_WIDE = 56;
static bool uiWideEdge() { return (uiPage == PAGE_FACE || uiPage == PAGE_LAUNCH) && !uiBoardUp() && !uiShadeUp() && !uiRingUp(); }
#endif

// called from the touch task; x0, y0 is where the finger came down, for a swipe
static void uiGesture(uint8_t kind, int x, int y, int x0 = -1, int y0 = -1, int v = 0) {
#ifdef RAOUL_TOUCHUI
  int wide = uiWideEdge() ? EDGE_WIDE : 0;
  if (kind == G_UP && y0 >= (wide ? SCREEN_H - wide : EDGE_BOTTOM)) kind = G_HOME;
  else if (kind == G_DOWN && y0 >= 0 && y0 < (wide ? wide : EDGE_TOP)) kind = G_SHADE;
  else if (kind == G_RIGHT && x0 >= 0 && x0 < EDGE_LEFT) kind = G_BACK;
#endif
  Touched t = {kind, (int16_t)x, (int16_t)y, (int16_t)x0, (int16_t)y0, (int16_t)constrain(v, -30000, 30000)};
  xQueueSend(touchQueue, &t, 0);
}

#ifdef RAOUL_TOUCHUI
static volatile bool shadeOpen = false;  // the quick settings are down (shade.h): every touch is theirs
static bool uiShadeUp() { return shadeOpen; }
static volatile bool clockRinging = false;  // an alarm or a timer rings (clock.h): over everything, every touch is its own
static bool uiRingUp() { return clockRinging; }
static volatile bool boardOpen = false;  // a whiteboard card is up (board.h): over the page, every touch is its own
static bool uiBoardUp() { return boardOpen; }
#else
static bool uiShadeUp() { return false; }
static bool uiRingUp() { return false; }
static bool uiBoardUp() { return false; }
#endif

static bool uiMuted = false;  // the hub's mic is off, as it last said (frame 'm'): marked on the face (and the home)

static bool sceneUp();
static bool uiTalkPage() {
  return !sceneUp() && !uiShadeUp() && !uiRingUp() && !uiBoardUp() && (uiPage == PAGE_FACE || uiPage == PAGE_CLOCK);
}

// ---- what the hub tells
struct Row { uint8_t depth; char state[10], name[28], act[52]; uint32_t since; int8_t hue; };  // hue: the session's colour number, -1 from an older hub
static const int MAX_ROWS = 16, SHOWN_ROWS = 7;
static Row rows[MAX_ROWS];
static int rowCount = 0, scrolled = 0, uiVolume = 100;
static uint32_t timerDue = 0, clockBase = 0;  // local time = clockBase + millis()/1000, once the hub has told it
static char timerLabel[32] = "";

#include "notes.h"

static uint32_t uiNow() { return clockBase ? clockBase + millis() / 1000 : 0; }

static void uiClockSet(const uint8_t *buf, uint32_t len) {
  if (len != 4) return;
  uint32_t t;
  memcpy(&t, buf, 4);
  clockBase = t - millis() / 1000;
}

static char *field(char *&p, char sep) {
  char *start = p, *end = strchr(p, sep);
  if (end) *end = 0, p = end + 1;
  else p += strlen(p);
  return start;
}

#ifdef RAOUL_TOUCHUI
static void swarmRows();  // the minis round the big character take the new rows (swarm.h)
#endif

// "volume\ttimer end\ttimer label", then one line per row: "depth\tstate\tname\tactivity\tsince\tcolour"
// (colour: the session's number, on its agents too; older hubs leave it out)
static void uiOverview(char *msg) {
  char *p = msg, *head = field(p, '\n');
  uiVolume = atoi(field(head, '\t'));
  timerDue = strtoul(field(head, '\t'), nullptr, 10);
  strlcpy(timerLabel, head, sizeof(timerLabel));
  for (rowCount = 0; *p && rowCount < MAX_ROWS; rowCount++) {
    char *line = field(p, '\n');
    Row &r = rows[rowCount];
    r.depth = atoi(field(line, '\t'));
    strlcpy(r.state, field(line, '\t'), sizeof(r.state));
    strlcpy(r.name, field(line, '\t'), sizeof(r.name));
    strlcpy(r.act, field(line, '\t'), sizeof(r.act));
    r.since = strtoul(field(line, '\t'), nullptr, 10);
    r.hue = *line ? constrain(atoi(line), 0, 99) : -1;
  }
  if (scrolled >= rowCount) scrolled = 0;
#ifdef RAOUL_TOUCHUI
  swarmRows();
#endif
}

// "weather", then one line per tile of the house: "kind\tname\tstate" (t: switch, b: button, s: sensor)
struct Tile { char kind, name[24], state[16]; };
static const int MAX_TILES = 6;
static Tile tiles[MAX_TILES];
static int tileCount = 0;
static char weather[40] = "";

static void uiHome(char *msg) {
  char *p = msg;
  strlcpy(weather, field(p, '\n'), sizeof(weather));
  for (tileCount = 0; *p && tileCount < MAX_TILES; tileCount++) {
    char *line = field(p, '\n');
    Tile &t = tiles[tileCount];
    t.kind = *field(line, '\t');
    strlcpy(t.name, field(line, '\t'), sizeof(t.name));
    strlcpy(t.state, line, sizeof(t.state));
  }
}

// every entity the house offers, with a tick on those that are tiles: "on\tkind\tname" (the Choose screen)
struct Pick { bool on; char kind, name[26]; };
static const int MAX_PICKS = 60, PICK_ROWS = 6;
static Pick picks[MAX_PICKS];
static int pickCount = 0, pickAt = 0;
static bool picking = false;

static void uiCatalog(char *msg) {
  char *p = msg;
  for (pickCount = 0; *p && pickCount < MAX_PICKS; pickCount++) {
    char *line = field(p, '\n');
    Pick &k = picks[pickCount];
    k.on = *field(line, '\t') == '1';
    k.kind = *field(line, '\t');
    strlcpy(k.name, line, sizeof(k.name));
  }
  if (pickAt >= pickCount) pickAt = 0;
}

// ---- what is kept on the board
static Preferences uiStore;
static bool uiFlip = false;
static int clockMin = 1;  // minutes of quiet before the clock; 0: never
static bool uiNightMode = true;  // off: no dim, red home at night (the touch UI's Settings has the switch)

// ---- widgets
static lv_obj_t *pageBox[PAGES], *clockText, *dateText, *miniMascot, *cardRow, *workDot, *workText, *timerText;
static lv_obj_t *weatherText, *homeTitle, *chooseBtn, *doneBtn, *homeEmpty, *emptyText, *countText, *volFill, *volKnob, *briFill, *briKnob, *idleText, *wifiBar[4], *wifiUsb, *statusBox;
struct RowView { lv_obj_t *box, *dot, *name, *act, *time; int index; };
static RowView rowView[SHOWN_ROWS];
struct TileView { lv_obj_t *box, *dot, *name, *state; };
static TileView tileView[MAX_TILES];
struct PickView { lv_obj_t *box, *tick, *name; };
static PickView pickView[PICK_ROWS];
#ifdef RAOUL_TOUCHUI
static const int NOTE_ROWS = 3;  // the Rec button has the bottom
struct NoteRowView { lv_obj_t *box, *dot, *text, *when, *secs, *play; };
static NoteRowView noteRow[NOTE_ROWS];
static lv_obj_t *noteTrack, *noteThumb, *recBtn, *recLabel, *recBox, *recTime, *recStop, *notesCount, *notesEmpty, *noteBox, *noteWords, *noteWhenText, *noteFill, *noteNow, *noteLen, *noteBtn[3], *noteBtnText[3];
#endif

static lv_obj_t *panel(lv_obj_t *parent, int x, int y, int w, int h, uint32_t color, int radius = 8) {
  lv_obj_t *o = lv_obj_create(parent);
  lv_obj_remove_style_all(o);
  lv_obj_set_pos(o, x, y);
  lv_obj_set_size(o, w, h);
  lv_obj_set_style_radius(o, radius, 0);
  lv_obj_set_style_bg_color(o, lv_color_hex(color), 0);
  lv_obj_set_style_bg_opa(o, LV_OPA_COVER, 0);
  lv_obj_clear_flag(o, LV_OBJ_FLAG_SCROLLABLE);
  return o;
}

static lv_obj_t *words(lv_obj_t *parent, const lv_font_t *font, uint32_t color, int x, int y, int w, const char *text,
                       lv_text_align_t align = LV_TEXT_ALIGN_LEFT) {
  lv_obj_t *l = lv_label_create(parent);
  lv_obj_set_style_text_font(l, font, 0);
  lv_obj_set_style_text_color(l, lv_color_hex(color), 0);
  lv_obj_set_style_text_align(l, align, 0);
  lv_label_set_long_mode(l, LV_LABEL_LONG_DOT);
  lv_obj_set_pos(l, x, y);
  lv_obj_set_size(l, w, lv_font_get_line_height(font));
  lv_label_set_text(l, text);
  return l;
}

static void say(lv_obj_t *l, const char *text) {
  if (strcmp(lv_label_get_text(l), text)) lv_label_set_text(l, text);
}

static void show(lv_obj_t *o, bool yes) { yes ? lv_obj_clear_flag(o, LV_OBJ_FLAG_HIDDEN) : lv_obj_add_flag(o, LV_OBJ_FLAG_HIDDEN); }

static void reveal(lv_obj_t *o, bool yes) {  // show(), only when it changes: showing again redraws
  if (lv_obj_has_flag(o, LV_OBJ_FLAG_HIDDEN) == yes) show(o, yes);
}

// a microphone: its head, the half ring that holds it, the stand; (cx, cy) a little above its middle
static void micGlyph(lv_obj_t *parent, int cx, int cy, bool big, uint32_t color) {
  int w = big ? 10 : 6, h = big ? 16 : 10, d = big ? 20 : 12;
  panel(parent, cx - w / 2, cy + 3 - h, w, h, color, w / 2);
  lv_obj_t *a = lv_arc_create(parent);
  lv_obj_remove_style_all(a);
  lv_obj_set_pos(a, cx - d / 2, cy + 1 - d / 2);
  lv_obj_set_size(a, d, d);
  lv_arc_set_bg_angles(a, 0, 180);  // the lower half
  lv_obj_set_style_arc_width(a, 2, LV_PART_MAIN);
  lv_obj_set_style_arc_color(a, lv_color_hex(color), LV_PART_MAIN);
  lv_obj_set_style_arc_rounded(a, true, LV_PART_MAIN);
  panel(parent, cx - 1, cy + 1 + d / 2, 2, big ? 4 : 3, color, 1);
}

// the small mic in a clear 24 px box at (x, y), to show and hide as one
static const int MIC_BOX = 24;
static lv_obj_t *micBox(lv_obj_t *parent, int x, int y, uint32_t color) {
  lv_obj_t *box = panel(parent, x, y, MIC_BOX, MIC_BOX, 0, 0);
  lv_obj_set_style_bg_opa(box, LV_OPA_TRANSP, 0);
  micGlyph(box, MIC_BOX / 2, MIC_BOX / 2 - 1, false, color);
  return box;
}

// the hub's mic is off: the mic in light red, struck through by a bar edged in the colour under it (bg)
static const uint32_t MUTE_RED = 0xFF8A8A;
static const lv_point_t MUTE_BAR[2] = {{4, 4}, {MIC_BOX - 4, MIC_BOX - 4}};  // LVGL keeps the pointer
static lv_obj_t *muteMark(lv_obj_t *parent, int x, int y, uint32_t bg) {
  lv_obj_t *box = micBox(parent, x, y, MUTE_RED);
  const int widths[2] = {4, 2};  // a 1 px gap each side of a 2 px bar
  const uint32_t colors[2] = {bg, MUTE_RED};
  for (int i = 0; i < 2; i++) {
    lv_obj_t *l = lv_line_create(box);
    lv_line_set_points(l, MUTE_BAR, 2);
    lv_obj_set_style_line_width(l, widths[i], 0);
    lv_obj_set_style_line_color(l, lv_color_hex(colors[i]), 0);
    lv_obj_set_style_line_rounded(l, true, 0);
  }
  show(box, false);
  return box;
}

#include "scene.h"

// the words of the settings screen, set again when the language changes
static struct { lv_obj_t *label; const char *en, *fr; } said[14];
static int saidCount = 0;

static void both(lv_obj_t *label, const char *en, const char *fr) { said[saidCount++] = {label, en, fr}; }

#ifndef RAOUL_TOUCHUI  // the touch UI has its volume and brightness in the quick settings (shade.h)
static void slider(lv_obj_t *page, int y, const char *en, const char *fr, lv_obj_t *&fill, lv_obj_t *&knob) {
  lv_obj_t *card = panel(page, 8, y, 304, 46, 0x181C24);
  both(words(card, &font16, 0xEBEEF5, 10, 13, 90, ""), en, fr);
  const char *sign[] = {"-", "+"};
  for (int i = 0; i < 2; i++) {
    lv_obj_t *b = panel(card, i ? 268 : 104, 8, 30, 30, 0x2D3442, 6);
    words(b, &font24, 0xEBEEF5, 0, 1, 30, sign[i], LV_TEXT_ALIGN_CENTER);
  }
  panel(card, 146, 20, 110, 6, 0x2D3442, 3);
  fill = panel(card, 146, 20, 10, 6, 0xDE7C5A, 3);
  knob = panel(card, 146, 16, 14, 14, 0xEBEEF5, 7);
}

static void levels(lv_obj_t *fill, lv_obj_t *knob, int percent) {
  int w = 110 * constrain(percent, 0, 100) / 100;
  lv_obj_set_width(fill, max(w, 1));
  lv_obj_set_x(knob, 146 + w - 7);
}
#endif

// the three tiles of the settings: flip, screen off, power off
#ifdef RAOUL_TOUCHUI
// clear of the edge gestures (top and bottom 16 px): tiles 28-116, the idle minutes 124-168, night mode 176-220
static const int SET_TILE_Y = 28, SET_TILE_H = 88, SET_IDLE_Y = 124, SET_IDLE_H = 44, SET_NIGHT_Y = 176, SET_NIGHT_H = 44;
static lv_obj_t *nightSwitch, *nightKnob;
#else
static const int SET_TILE_Y = 132, SET_TILE_H = 62;
#endif

static void tile(lv_obj_t *page, int x, const char *en, const char *fr, const char *hintEn, const char *hintFr,
                 uint32_t color) {
  lv_obj_t *t = panel(page, x, SET_TILE_Y, 96, SET_TILE_H, 0x181C24);
  int y = (SET_TILE_H - 62) / 2;  // the words in the middle of a taller tile
  both(words(t, &font16, color, 0, 10 + y, 96, "", LV_TEXT_ALIGN_CENTER), en, fr);
  both(words(t, &font14, 0x8C94A5, 0, 36 + y, 96, "", LV_TEXT_ALIGN_CENTER), hintEn, hintFr);
}

static void clockEvery() {
#ifdef RAOUL_TOUCHUI  // after the quiet minutes the board goes back to its home
  if (!clockMin) return lv_label_set_text(idleText, uiFrench ? "accueil : jamais  ·  toucher" : "home: never  ·  tap to change");
  lv_label_set_text_fmt(idleText, uiFrench ? "accueil après %d min  ·  toucher" : "home after %d min  ·  tap to change", clockMin);
#else
  if (!clockMin) return lv_label_set_text(idleText, uiFrench ? "horloge : jamais  ·  toucher" : "clock: never  ·  tap to change");
  lv_label_set_text_fmt(idleText, uiFrench ? "horloge après %d min  ·  toucher" : "clock after %d min  ·  tap to change", clockMin);
#endif
}

#ifdef RAOUL_TOUCHUI
// the night mode switch, 56x34: lavender with a dark knob on the right when on, grey with its knob on the left when off
static void nightDraw() {
  lv_obj_set_style_bg_color(nightSwitch, lv_color_hex(uiNightMode ? 0xB0C4FF : 0x2D3442), 0);
  lv_obj_set_style_border_width(nightSwitch, uiNightMode ? 0 : 1, 0);
  lv_obj_set_style_border_color(nightSwitch, lv_color_hex(0x6E7284), 0);
  lv_obj_set_pos(nightKnob, uiNightMode ? 29 : 6, uiNightMode ? 6 : 8);
  lv_obj_set_size(nightKnob, uiNightMode ? 22 : 16, uiNightMode ? 22 : 16);
  lv_obj_set_style_radius(nightKnob, uiNightMode ? 11 : 8, 0);
  lv_obj_set_style_bg_color(nightKnob, lv_color_hex(uiNightMode ? 0x14245A : 0x969AB0), 0);
}
#endif

// the volume or the brightness, in percent, 10 to 100: kept here and told to the hub
static void setLevel(bool volume, int to) {
  to = constrain(to, volume ? 10 : 10, 100);
  (volume ? uiVolume : uiBright) = to;
  char out[16];
  snprintf(out, sizeof(out), "%s %d", volume ? "volume" : "bright", to);
  uiSend(out);
  uiLight();
}

// the Wi-Fi as bars, 0 to 4 (0: not joined); radio: the Wi-Fi is on at all, else the link is USB
static int wifiBars(bool *radio) {
  bool joined = WiFi.status() == WL_CONNECTED;
  int rssi = joined ? WiFi.RSSI() : -127, bars = !joined ? 0 : rssi > -55 ? 4 : rssi > -65 ? 3 : rssi > -75 ? 2 : 1;
  *radio = joined || WiFi.getMode() != WIFI_MODE_NULL;
  return bars;
}

// "14:32" and "Monday 21 December" in the hub's local time; both are left as they are until the hub has told it
static void timeText(char *hm, char *date, size_t n) {
  static const char *const DAYS[2][7] = {{"Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"},
                                         {"dimanche", "lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi"}};
  static const char *const MONTHS[2][12] = {
      {"January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"},
      {"janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre", "novembre", "décembre"}};
  time_t now = uiNow();
  if (!now) return;
  struct tm tm;
  gmtime_r(&now, &tm);  // the hub sends local time
  snprintf(hm, n, "%02d:%02d", tm.tm_hour, tm.tm_min);
  snprintf(date, n, "%s %d %s", DAYS[uiFrench][tm.tm_wday], tm.tm_mday, MONTHS[uiFrench][tm.tm_mon]);
}

#ifdef RAOUL_TOUCHUI
#include "launch.h"
#include "shade.h"
#include "clock.h"
#include "board.h"
#endif

static void pagesBegin() {
  touchQueue = xQueueCreate(6, sizeof(Touched));
  uiStore.begin("raoul-ui");
  uiFlip = uiStore.getBool("flip", false);
  clockMin = uiStore.getInt("clock", 1);
#ifdef RAOUL_TOUCHUI
  uiNightMode = uiStore.getBool("night", true);
#endif
  if (uiFlip) M5.Display.setRotation(3);

  for (int i = 1; i < PAGES; i++) {
    pageBox[i] = panel(lv_scr_act(), 0, 0, SCREEN_W, SCREEN_H, 0x07090D, 0);
#ifndef RAOUL_TOUCHUI  // the touch UI goes through its home instead of round the pages
    for (int d = 0; d < PAGES; d++)
      panel(pageBox[i], 137 + d * 13, 230, d == i ? 6 : 4, d == i ? 6 : 4, d == i ? 0xEBEEF5 : 0x464C5A, 3);
#endif
    show(pageBox[i], false);
  }
  lv_obj_t *p = pageBox[PAGE_CLOCK];
  clockText = words(p, &fontDigits, 0xEBEEF5, 0, 42, SCREEN_W, "--:--", LV_TEXT_ALIGN_CENTER);
  dateText = words(p, &font16, 0x8C94A5, 0, 128, SCREEN_W, "", LV_TEXT_ALIGN_CENTER);
  weatherText = words(p, &font16, 0x8C94A5, 0, 148, SCREEN_W, "", LV_TEXT_ALIGN_CENTER);
  miniMascot = lv_img_create(p);
  cardRow = panel(p, 92, 174, 216, 46, 0x181C24);
  workDot = panel(cardRow, 12, 12, 10, 10, 0xDE7C5A, 5);
  workText = words(cardRow, &font14, 0xEBEEF5, 30, 6, 180, "");
  timerText = words(cardRow, &font14, 0x8C94A5, 30, 25, 180, "");

  p = pageBox[PAGE_SESSIONS];
  words(p, &font16, 0xEBEEF5, 10, 6, 100, "Sessions");
  countText = words(p, &font14, 0x8C94A5, 112, 7, 80, "");
  emptyText = words(p, &font16, 0x8C94A5, 0, 108, SCREEN_W, "", LV_TEXT_ALIGN_CENTER);
  for (auto &v : rowView) {
    v.box = panel(p, 8, 0, 304, 38, 0x181C24, 7);
    v.dot = panel(v.box, 8, 8, 8, 8, 0xDE7C5A, 4);
    v.name = words(v.box, &font16, 0xEBEEF5, 24, 1, 200, "");
    v.act = words(v.box, &font14, 0x8C94A5, 24, 19, 270, "");
    v.time = words(v.box, &font14, 0x8C94A5, 232, 3, 64, "", LV_TEXT_ALIGN_RIGHT);
    show(v.box, false);
  }

  p = pageBox[PAGE_HOME];
  homeTitle = words(p, &font16, 0xEBEEF5, 10, 6, 130, "");
  chooseBtn = panel(p, 144, 3, 84, 22, 0x2D3442, 6);
  both(words(chooseBtn, &font14, 0xEBEEF5, 0, 2, 84, "", LV_TEXT_ALIGN_CENTER), "Choose", "Choisir");
  doneBtn = panel(p, 144, 3, 84, 22, 0xDE7C5A, 6);
  both(words(doneBtn, &font14, 0x07090D, 0, 2, 84, "", LV_TEXT_ALIGN_CENTER), "Done", "Terminé");
  show(doneBtn, false);
  for (auto &v : pickView) {
    v.box = panel(p, 8, 0, 304, 29, 0x181C24, 6);
    v.tick = panel(v.box, 9, 6, 16, 16, 0x2D3442, 4);
    v.name = words(v.box, &font16, 0xEBEEF5, 36, 4, 260, "");
    show(v.box, false);
  }
  homeEmpty = words(p, &font14, 0x8C94A5, 20, 100, SCREEN_W - 40, "", LV_TEXT_ALIGN_CENTER);
  lv_label_set_long_mode(homeEmpty, LV_LABEL_LONG_WRAP);
  lv_obj_set_height(homeEmpty, 60);
  for (int i = 0; i < MAX_TILES; i++) {
    TileView &v = tileView[i];
    v.box = panel(p, 8 + i % 2 * 156, 28 + i / 2 * 62, 148, 56, 0x181C24);
    v.dot = panel(v.box, 10, 12, 8, 8, 0x464C5A, 4);
    v.name = words(v.box, &font16, 0xEBEEF5, 26, 6, 114, "");
    v.state = words(v.box, &font14, 0x8C94A5, 10, 32, 130, "");
    show(v.box, false);
  }

#ifdef RAOUL_TOUCHUI
  p = pageBox[PAGE_NOTES];
  words(p, &font16, 0xEBEEF5, 10, 6, 100, "Notes");
  notesCount = words(p, &font14, 0x8C94A5, 72, 8, 150, "");
  noteTrack = panel(p, 315, 28, 3, 135, 0x2D3442, 1);  // the scroll bar, when there are more notes than rows
  noteThumb = panel(p, 315, 28, 3, 40, 0x8C94A5, 1);
  show(noteTrack, false);
  show(noteThumb, false);
  recBtn = panel(p, 84, 176, 152, 36, 0x2D3442, 10);
  panel(recBtn, 14, 13, 10, 10, 0xFF5A5A, 5);
  recLabel = words(recBtn, &font16, 0xEBEEF5, 34, 8, 110, "Rec");
  recBox = panel(p, 8, 28, 304, 100, 0x181C24, 8);
  panel(recBox, 20, 20, 16, 16, 0xFF5A5A, 8);
  words(recBox, &font16, 0xEBEEF5, 46, 16, 200, "Recording");
  recTime = words(recBox, &font24, 0xEBEEF5, 0, 50, 304, "0:00", LV_TEXT_ALIGN_CENTER);
  recStop = panel(p, 100, 144, 120, 40, 0xFF5A5A, 10);
  words(recStop, &font16, 0x07090D, 0, 10, 120, "Stop", LV_TEXT_ALIGN_CENTER);
  show(recBox, false);
  show(recStop, false);
  notesEmpty = words(p, &font14, 0x8C94A5, 20, 90, SCREEN_W - 40, "", LV_TEXT_ALIGN_CENTER);
  lv_label_set_long_mode(notesEmpty, LV_LABEL_LONG_WRAP);
  lv_obj_set_height(notesEmpty, 60);
  for (int i = 0; i < NOTE_ROWS; i++) {
    NoteRowView &v = noteRow[i];
    v.box = panel(p, 8, 28 + i * 45, 304, 41, 0x181C24, 7);
    v.dot = panel(v.box, 8, 16, 8, 8, 0xDE7C5A, 4);
    v.text = words(v.box, &font16, 0xEBEEF5, 24, 3, 240, "");
    v.when = words(v.box, &font14, 0x8C94A5, 24, 22, 170, "");
    v.secs = words(v.box, &font14, 0x8C94A5, 212, 22, 52, "", LV_TEXT_ALIGN_RIGHT);
    v.play = words(v.box, &font16, 0x5ADC78, 270, 10, 26, LV_SYMBOL_PLAY, LV_TEXT_ALIGN_CENTER);
    show(v.box, false);
  }
  noteBox = panel(p, 8, 28, 304, 114, 0x181C24, 8);
  noteWords = words(noteBox, &font16, 0xEBEEF5, 10, 6, 284, "");
  lv_label_set_long_mode(noteWords, LV_LABEL_LONG_WRAP);
  lv_obj_set_height(noteWords, 72);
  noteWhenText = words(p, &font14, 0x8C94A5, 76, 8, 150, "", LV_TEXT_ALIGN_RIGHT);
  panel(noteBox, 10, 84, 284, 6, 0x2D3442, 3);
  noteFill = panel(noteBox, 10, 84, 1, 6, 0xDE7C5A, 3);
  noteNow = words(noteBox, &font14, 0x8C94A5, 10, 92, 60, "");
  noteLen = words(noteBox, &font14, 0x8C94A5, 234, 92, 60, "", LV_TEXT_ALIGN_RIGHT);
  const uint32_t btnColor[3] = {0x5AA9FF, 0xFF8A8A, 0x8C94A5};
  for (int i = 0; i < 3; i++) {
    noteBtn[i] = panel(p, 50 + i * 80, 150, 70, 34, 0x181C24, 8);
    noteBtnText[i] = words(noteBtn[i], &font16, btnColor[i], 0, 7, 70, "", LV_TEXT_ALIGN_CENTER);
  }
  show(noteBox, false);
  for (int i = 0; i < 3; i++) show(noteBtn[i], false);
#endif

  p = pageBox[PAGE_SETTINGS];
  both(words(p, &font16, 0xEBEEF5, 10, 6, 120, ""), "Settings", "Réglages");
  if (sdOk) lv_label_set_text_fmt(words(p, &font14, 0x8C94A5, 120, 8, 112, "", LV_TEXT_ALIGN_RIGHT), "SD %u.%u GB", (unsigned)(sdMB / 1024), (unsigned)(sdMB % 1024 * 10 / 1024));
#ifndef RAOUL_TOUCHUI
  slider(p, 28, "Volume", "Volume", volFill, volKnob);
  slider(p, 80, "Light", "Lumière", briFill, briKnob);
#endif
  tile(p, 8, "Flip", "Tourner", "180°", "180°", 0xEBEEF5);
  tile(p, 112, "Screen", "Écran", "off", "éteindre", 0xEBEEF5);
  tile(p, 216, "Power", "Arrêt", "hold: off", "maintenir", 0xFF8A8A);
#ifdef RAOUL_TOUCHUI
  lv_obj_t *idleCard = panel(p, 8, SET_IDLE_Y, 304, SET_IDLE_H, 0x181C24);
  idleText = words(idleCard, &font16, 0xEBEEF5, 0, (SET_IDLE_H - lv_font_get_line_height(&font16)) / 2, 304, "", LV_TEXT_ALIGN_CENTER);
  lv_obj_t *nightCard = panel(p, 8, SET_NIGHT_Y, 304, SET_NIGHT_H, 0x181C24);
  int nightLine = lv_font_get_line_height(&font16), hintLine = lv_font_get_line_height(&font14);
  int nightTop = (SET_NIGHT_H - nightLine - hintLine) / 2;
  both(words(nightCard, &font16, 0xEBEEF5, 12, nightTop, 210, ""), "Night mode", "Mode nuit");
  both(words(nightCard, &font14, 0x8C94A5, 12, nightTop + nightLine, 210, ""), "dim home 22:00-07:00", "accueil sombre 22h-7h");
  nightSwitch = panel(nightCard, 304 - 12 - 56, (SET_NIGHT_H - 34) / 2, 56, 34, 0xB0C4FF, 17);
  nightKnob = panel(nightSwitch, 29, 6, 22, 22, 0x14245A, 11);
  nightDraw();
#else
  idleText = words(p, &font14, 0x8C94A5, 0, 204, SCREEN_W, "", LV_TEXT_ALIGN_CENTER);
#endif
  clockEvery();

  // the signal and the battery stay on top of every screen
  statusBox = panel(lv_layer_top(), 236, 2, 24, 20, 0x07090D, 0);
  lv_obj_set_style_bg_opa(statusBox, LV_OPA_TRANSP, 0);
  for (int i = 0; i < 4; i++) wifiBar[i] = panel(statusBox, i * 5, 13 - i * 3, 3, 5 + i * 3, 0x464C5A, 1);
  wifiUsb = words(statusBox, &font14, 0x8C94A5, 0, 2, 24, "");
#ifdef RAOUL_TOUCHUI
  launchBegin();
  boardBegin();  // its card over every page, under the quick settings
  shadeBegin();  // over every page, under the question and the scenes
  clockBegin();  // the alarms from the store; the ring, over everything
  notesScan();
#endif
}

static void uiTurnTo(int page) {
#ifdef RAOUL_TOUCHUI
  if (uiPage == PAGE_ALARMS && page != PAGE_ALARMS) clockLeave();  // the editor saved, the page emptied
  else if (uiPage != PAGE_ALARMS && page == PAGE_ALARMS) clockEnter();
#endif
  uiPage = page;
  picking = false;
#ifdef RAOUL_TOUCHUI
  shadeClose();  // whatever turns the page takes the quick settings away
  if (page != PAGE_NOTES && noteOpened >= 0) noteClose();  // leaving the Notes: the sound stops
  if (page != PAGE_NOTES && noteRecording) noteRecording = false, uiSend("record stop");
  if (page == PAGE_NOTES) sdWake();  // a card given up on is tried once more
#endif
  for (int i = 1; i < PAGES; i++) show(pageBox[i], i == page);
}

#ifdef RAOUL_TOUCHUI
// Home (up from the bottom edge) leaves whatever is open. Back (right from the left edge) first closes what is open
// inside the page: a note, the recording, the Choose list, the alarm editor, the timer picker. On the home itself
// both go to its first page.
static void uiBack(bool home) {
  if (uiPage == PAGE_LAUNCH) launchAt = 0;
  else if (!home && uiPage == PAGE_NOTES && noteRecording) noteRecording = false, uiSend("record stop");
  else if (!home && uiPage == PAGE_NOTES && noteOpened >= 0) noteClose();
  else if (!home && uiPage == PAGE_ALARMS && clockInner()) clockBackInner();
  else if (!home && picking) picking = false;
  else uiTurnTo(PAGE_LAUNCH);
}
#endif

static void uiWake() {
  uiActive = millis();
  if (uiDark) {
    uiDark = false;
    uiLight();
  }
}

// Raoul has something to show on his face: whatever page is up gives way.
static void uiAttention() {
  uiWake();
#ifdef RAOUL_TOUCHUI
  if (shadeOpen) shadeClose(), uiLight();
#endif
  if (uiPage != PAGE_FACE) uiTurnTo(PAGE_FACE), uiLight();
}

#if defined(RAOUL_TOUCHUI) && defined(RAOUL_SHOTS)
// Screenshot builds only (-DRAOUL_SHOTS, never in a shipped image): frame 'g' from the hub (POST /nav, hubctl.py shots
// goto) names a screen, and the board goes there as a finger would, through the same calls, so that what it shows is
// what a user sees. Unknown names do nothing.
static void shotsApp(int page) {  // Home (a card up goes, as Home closes it), then the app's icon on its home page
  boardClose();
  uiTurnTo(PAGE_LAUNCH);
  for (int i = 0; i < APP_COUNT; i++)
    if (LAUNCH_APPS[i].page == page) launchAt = i / LAUNCH_ICONS;
  if (page != PAGE_LAUNCH) uiTurnTo(page);
}

static void shotsTap(uint8_t act, int arg = 0) {  // a button of the Clock app, as clockTapped does it
  clockAct(act, arg);
  clockBuilt = false;
  drawClockApp();
}

static void shotsClock(int tab) {  // the Clock app, then a tab of its rail
  shotsApp(PAGE_ALARMS);
  shotsTap(CA_TAB, tab);
}

static void shotsGo(const char *name) {
  uiWake();
  if (!strcmp(name, "home1")) shotsApp(PAGE_LAUNCH), launchAt = 0;
  else if (!strcmp(name, "home2")) shotsApp(PAGE_LAUNCH), launchAt = 1;  // a swipe left
  else if (!strcmp(name, "face")) shotsApp(PAGE_LAUNCH), launchAt = 0, uiTurnTo(PAGE_FACE);  // right, on the home's first page
  else if (!strcmp(name, "shade")) shadeShow();  // down from the top edge, over what is up
  else if (!strcmp(name, "clock-alarms")) shotsClock(0);
  else if (!strcmp(name, "alarm-edit")) {  // the first alarm's row
    shotsClock(0);
    if (alarmCount) shotsTap(CA_ALARM, 0);
  } else if (!strcmp(name, "clock-timer")) shotsClock(1);
  else if (!strcmp(name, "clock-stopwatch")) shotsClock(2);
  else if (!strcmp(name, "stopwatch-run")) {  // its Start button
    shotsClock(2);
    if (!watch.run) shotsTap(CA_WATCH_GO);
  } else if (!strcmp(name, "clock-pomodoro")) shotsClock(3);
  else if (!strcmp(name, "settings")) shotsApp(PAGE_SETTINGS);
  else if (!strcmp(name, "board-list")) shotsApp(PAGE_BOARD);
  else if (!strcmp(name, "notes")) shotsApp(PAGE_NOTES);
  else if (!strcmp(name, "home-tiles")) shotsApp(PAGE_HOME);
  else if (!strcmp(name, "weather")) shotsApp(PAGE_LAUNCH), launchAt = 0, uiSend("forecast 1");  // as its icon: the hub's scene
  else if (!strcmp(name, "close")) {  // whatever is over the page: the ring (as its knob), a scene, the quick settings, a card
    if (clockRinging) alertStop(false);
    if (sceneUp()) sceneHide();
    shadeClose();
    boardClose();
  } else return;
  uiLight();
}
#endif

static bool uiNight() {
  uint32_t now = uiNow();
  int hour = now / 3600 % 24;
  return uiNightMode && now && (hour >= 22 || hour < 7);
}

// the page shown when nothing happens, at night: dim, red, without the signal and the battery
static bool uiNightClock() {
#ifdef RAOUL_TOUCHUI
  return uiPage == PAGE_LAUNCH && !shadeOpen && !boardOpen && uiNight();  // a card stays readable, as the quick settings
#else
  return uiPage == PAGE_CLOCK && uiNight();
#endif
}

static void tapped(const Touched &t) {
#ifdef RAOUL_TOUCHUI
  if (uiPage == PAGE_LAUNCH) return launchTapped(t);
  if (uiPage == PAGE_ALARMS) return clockTapped(t);
  if (uiPage == PAGE_BOARD) return boardListTapped(t);
  if (uiPage == PAGE_FACE) return;  // nothing to touch there (the face has the glass as its button)
#endif
  if (uiPage == PAGE_CLOCK && *weather && t.y >= 140 && t.y < 172) return uiSend("forecast 1");  // the weather line
  if (uiPage == PAGE_CLOCK) return uiTurnTo(PAGE_FACE);
  if (uiPage == PAGE_HOME && t.y < 28) {  // the button in the title row: Choose, then Done
    if (t.x >= 140 && t.x < 232) picking = !picking, pickAt = 0;
    return;
  }
  if (uiPage == PAGE_HOME && picking) {
    int i = pickAt + (t.y - 30) / 32;
    if (t.y < 30 || i >= pickCount || i >= pickAt + PICK_ROWS) return;
    picks[i].on = !picks[i].on;  // until the house says
    char out[16];
    snprintf(out, sizeof(out), "pick %d", i);
    return uiSend(out);
  }
  if (uiPage == PAGE_HOME) {
    for (int i = 0; i < tileCount; i++) {
      TileView &v = tileView[i];
      if (t.x < lv_obj_get_x(v.box) || t.x >= lv_obj_get_x(v.box) + 148 || t.y < lv_obj_get_y(v.box) || t.y >= lv_obj_get_y(v.box) + 56) continue;
      if (tiles[i].kind == 's') return;
      if (tiles[i].kind == 't') strcpy(tiles[i].state, strcmp(tiles[i].state, "on") ? "on" : "off");  // until the house says
      char out[16];
      snprintf(out, sizeof(out), "tile %d", i);
      return uiSend(out);
    }
    return;
  }
#ifdef RAOUL_TOUCHUI
  if (uiPage == PAGE_NOTES) {
    sdWake();  // a card given up on is tried once more
    if (noteRecording) {  // any touch stops it
      noteRecording = false;
      uiSend("record stop");
    } else if (noteOpened < 0 && t.y >= 170) {  // the Rec button, at the bottom
      if (t.x >= 76 && t.x < 244 && t.y < 218 && sdOk) noteRecording = true, noteRecStart = millis(), uiSend("record");
    } else if (noteOpened < 0) {
      int i = noteAt + (t.y - 28) / 45;
      if (t.y >= 28 && i < noteCount && i < noteAt + NOTE_ROWS) noteChain = false, notePlay(i);
    } else if (t.y >= 146 && t.y < 188) {
      if (t.x >= 40 && t.x < 125) noteFile ? notePause() : notePlay(noteOpened);
      else if (t.x >= 125 && t.x < 205) noteDelete(noteOpened);
      else if (t.x >= 205 && t.x < 290) noteClose();
    }
    return;
  }
#endif
  if (uiPage == PAGE_SESSIONS) {
    for (auto &v : rowView)
      if (!lv_obj_has_flag(v.box, LV_OBJ_FLAG_HIDDEN) && t.y >= lv_obj_get_y(v.box) &&
          t.y < lv_obj_get_y(v.box) + lv_obj_get_height(v.box)) {
        char out[16];
        snprintf(out, sizeof(out), "hear %d", v.index);
        uiSend(out);
      }
    return;
  }
#ifndef RAOUL_TOUCHUI
  if (t.y < 128 && t.y >= 26) {  // the two sliders: - , the bar itself, +
    bool volume = t.y < 77;
    int now = volume ? uiVolume : uiBright, to;
    if (t.x >= 270) to = now + 10;
    else if (t.x >= 144) to = (t.x - 154) * 100 / 110;
    else if (t.x >= 100) to = now - 10;
    else return;
    setLevel(volume, to);
  } else
#endif
  if (t.y >= SET_TILE_Y && t.y < SET_TILE_Y + SET_TILE_H + 2) {
    if (t.x < 108) {
      uiFlip = !uiFlip;
      uiStore.putBool("flip", uiFlip);
      {
        I2cGuard g;
        M5.Display.setRotation(uiFlip ? 3 : 1);
      }
      lv_obj_invalidate(lv_scr_act());
    } else if (t.x < 212) {
      uiDark = true;
      uiLight();
    }
#ifdef RAOUL_TOUCHUI
  } else if (t.y >= SET_NIGHT_Y - 4 && t.y < SET_NIGHT_Y + SET_NIGHT_H + 4) {  // the night mode card, anywhere on it
    uiNightMode = !uiNightMode;
    uiStore.putBool("night", uiNightMode);
    nightDraw();
    uiLight();
  } else if (t.y >= SET_IDLE_Y - 4 && t.y < SET_IDLE_Y + SET_IDLE_H + 4) {
#else
  } else if (t.y >= 198) {
#endif
    clockMin = clockMin == 1 ? 5 : clockMin == 5 ? 15 : clockMin == 15 ? 0 : 1;
    uiStore.putInt("clock", clockMin);
    clockEvery();
  }
}

static void powerOff() {
  lv_obj_t *bye = panel(lv_layer_top(), 0, 0, SCREEN_W, SCREEN_H, 0x000000, 0);
  words(bye, &font24, 0xEBEEF5, 0, 92, SCREEN_W, uiFrench ? "Au revoir" : "Goodbye", LV_TEXT_ALIGN_CENTER);
  words(bye, &font14, 0x8C94A5, 0, 132, SCREEN_W, uiFrench ? "BOOT ou toucher pour réveiller" : "BOOT or touch to wake",
        LV_TEXT_ALIGN_CENTER);
  lv_timer_handler();
  for (uint32_t since = millis(); uiFinger || millis() - since < 1500;) delay(20);  // the finger must lift first
  I2cGuard g;
  M5.Power.powerOff();
}

static void gestures() {
  Touched t;
  while (xQueueReceive(touchQueue, &t, 0)) {
    uiWake();
#ifdef RAOUL_TOUCHUI
    if (alertEating && millis() - alertEating < 3000) {  // the finger that slid the ring away: until it lifts
      if (t.kind != G_DRAG) alertEating = 0;
      continue;
    }
    alertEating = 0;
    if (clockRinging) {  // the ring is over everything: nothing under it hears the touch
      alertTouched(t);
      continue;
    }
#endif
    if (sceneUp()) {  // a touch closes what Raoul put up, and does nothing else
      sceneHide();
      continue;
    }
#ifdef RAOUL_TOUCHUI
    if (shadeOpen) {  // the quick settings are down: the touch is theirs
      shadeTouched(t);
      if (t.kind != G_DRAG) uiLight();
      continue;
    }
    if (boardOpen) {  // a card is up: the touch is its own
      boardTouched(t);
      if (t.kind != G_DRAG) uiLight();
      continue;
    }
    if (t.kind == G_DRAG || t.kind == G_DROP) {  // one of the Clock app's wheels under a finger
      if (uiPage == PAGE_ALARMS) clockSlide(t);  // else the shade went up under a moving finger, or the page changed
      if (t.kind == G_DROP) uiLight();
      continue;
    }
#endif
    if (picking && t.kind == G_UP) pickAt = min(pickAt + 4, max(pickCount - PICK_ROWS, 0));
    else if (picking && t.kind == G_DOWN) pickAt = max(pickAt - 4, 0);
#ifdef RAOUL_TOUCHUI
    else if (t.kind == G_HOME || t.kind == G_BACK) uiBack(t.kind == G_HOME);
    else if (t.kind == G_SHADE) shadeShow();
    else if (uiPage == PAGE_LAUNCH && t.kind == G_LEFT) launchAt = min(launchAt + 1, LAUNCH_PAGES - 1);
    else if (uiPage == PAGE_LAUNCH && t.kind == G_RIGHT && !launchAt) uiTurnTo(PAGE_FACE);  // Raoul, big
    else if (uiPage == PAGE_LAUNCH && t.kind == G_RIGHT) launchAt = max(launchAt - 1, 0);
    else if (uiPage == PAGE_ALARMS && (t.kind == G_LEFT || t.kind == G_RIGHT)) clockSwipe(t.kind == G_LEFT ? 1 : -1);
    else if (t.kind == G_LEFT || t.kind == G_RIGHT) {}  // sideways in an app is nothing: the edges lead out
#else
    else if (picking && (t.kind == G_LEFT || t.kind == G_RIGHT)) {}  // Done leaves, not a swipe
    else if (t.kind == G_LEFT) uiTurnTo((uiPage + 1) % PAGES);
    else if (t.kind == G_RIGHT) uiTurnTo((uiPage + PAGES - 1) % PAGES);
#endif
    else if (t.kind == G_UP && uiPage == PAGE_SESSIONS && scrolled < rowCount - 1) scrolled++;
    else if (t.kind == G_DOWN && uiPage == PAGE_SESSIONS && scrolled > 0) scrolled--;
#ifdef RAOUL_TOUCHUI
    else if (t.kind == G_UP && uiPage == PAGE_NOTES && noteOpened < 0) noteAt = min(noteAt + 1, max(noteCount - NOTE_ROWS, 0));
    else if (t.kind == G_DOWN && uiPage == PAGE_NOTES && noteOpened < 0) noteAt = max(noteAt - 1, 0);
    else if ((t.kind == G_UP || t.kind == G_DOWN) && uiPage == PAGE_ALARMS) clockScroll(t.kind == G_UP ? 1 : -1);
#endif
    else if (t.kind == G_TAP) tapped(t);
    else if (t.kind == G_LONG && uiPage == PAGE_SETTINGS && t.x >= 216 && t.y >= SET_TILE_Y && t.y < SET_TILE_Y + SET_TILE_H + 2) powerOff();
    else if (t.kind == G_LONG && uiPage != PAGE_SETTINGS) tapped(t);
    uiLight();
  }
}

static uint32_t stateColor(const char *state) {
  return !strcmp(state, "ask") ? 0xFFD640 : !strcmp(state, "done") ? 0x5ADC78 : !strcmp(state, "oops") ? 0xFF8A8A
         : !strcmp(state, "idle") ? 0x5AA9FF : 0xDE7C5A;
}

static void elapsed(char *out, size_t n, uint32_t since) {
  uint32_t now = uiNow(), s = now > since && since ? now - since : 0;
  if (!now || !since) *out = 0;
  else if (s < 600) snprintf(out, n, "%u:%02u", (unsigned)(s / 60), (unsigned)(s % 60));
  else snprintf(out, n, "%u min", (unsigned)(s / 60));
}

static void drawClock() {
  char text[64] = "--:--", date[64] = "";
  time_t now = uiNow();
  timeText(text, date, sizeof(text));
  say(clockText, text);
  say(dateText, date);
  say(weatherText, weather);
  bool night = uiNight();
  lv_obj_set_style_text_color(clockText, lv_color_hex(night ? 0x96463C : 0xEBEEF5), 0);
  int working = 0, open = 0;
  for (int i = 0; i < rowCount; i++)
    if (!rows[i].depth) open++, working += strcmp(rows[i].state, "idle") && strcmp(rows[i].state, "done");
  bool timer = timerDue > (uint32_t)now && now;
  show(miniMascot, !night);
  show(cardRow, !night && (open || timer));
  snprintf(text, sizeof(text), uiFrench ? "%d session%s au travail" : "%d session%s working", working, working > 1 ? "s" : "");
  say(workText, text);
  lv_obj_set_style_bg_color(workDot, lv_color_hex(working ? 0xDE7C5A : 0x5ADC78), 0);
  uint32_t left = timer ? timerDue - now : 0;
  snprintf(text, sizeof(text), "%s %u:%02u · %s", uiFrench ? "Minuteur" : "Timer", (unsigned)(left / 60), (unsigned)(left % 60), timerLabel);
  say(timerText, timer ? text : "");
}

static void drawSessions() {
  int y = 27, i = scrolled, open = 0;
  for (int k = 0; k < rowCount; k++) open += !rows[k].depth;
  for (auto &v : rowView) {
    bool sub = i < rowCount && rows[i].depth;
    int h = sub ? 24 : 38;
    bool fits = i < rowCount && y + h <= 226;
    show(v.box, fits);
    if (!fits) continue;
    const Row &r = rows[i];
    char ago[16];
    elapsed(ago, sizeof(ago), r.since);
    lv_obj_set_pos(v.box, sub ? 30 : 8, y);
    lv_obj_set_size(v.box, sub ? 282 : 304, h);
    lv_obj_set_style_bg_color(v.box, lv_color_hex(sub ? 0x11141B : 0x181C24), 0);
    lv_obj_set_y(v.dot, sub ? 8 : 15);
    lv_obj_set_style_bg_color(v.dot, lv_color_hex(stateColor(r.state)), 0);
    lv_obj_set_style_text_font(v.name, sub ? &font14 : &font16, 0);
    lv_obj_set_pos(v.name, 24, sub ? 4 : 1);
    lv_obj_set_width(v.name, sub ? 86 : 200);
    lv_obj_set_pos(v.act, sub ? 112 : 24, sub ? 4 : 19);
    lv_obj_set_width(v.act, sub ? 124 : 270);
    lv_obj_set_pos(v.time, sub ? 212 : 232, sub ? 4 : 3);
    say(v.name, r.name);
    say(v.act, r.act);
    say(v.time, ago);
    v.index = i++;
    y += h + 3;
  }
  char count[24];
  snprintf(count, sizeof(count), uiFrench ? "%d ouverte%s" : "%d open%s", open, uiFrench && open > 1 ? "s" : "");
  say(countText, open ? count : "");
  say(emptyText, rowCount ? "" : uiFrench ? "Aucune session au travail" : "No session at work");
}

#ifdef RAOUL_TOUCHUI
// "Today 14:32", "Yesterday 09:10", "Mon 18 Dec": the id of a note is the time it was taken
static void noteWhen(const Note &n, char *out, size_t size) {
  static const char *const DAYS[2][7] = {{"Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"}, {"dim", "lun", "mar", "mer", "jeu", "ven", "sam"}};
  static const char *const MONTHS[2][12] = {{"Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"},
                                            {"janv", "févr", "mars", "avr", "mai", "juin", "juil", "août", "sept", "oct", "nov", "déc"}};
  time_t t = strtoul(n.id + 1, nullptr, 36);
  struct tm tm;
  gmtime_r(&t, &tm);
  uint32_t now = uiNow();
  long ago = now ? (long)(now / 86400) - (long)(t / 86400) : 99;
  if (ago == 0) snprintf(out, size, "%s %02d:%02d", uiFrench ? "Aujourd'hui" : "Today", tm.tm_hour, tm.tm_min);
  else if (ago == 1) snprintf(out, size, "%s %02d:%02d", uiFrench ? "Hier" : "Yesterday", tm.tm_hour, tm.tm_min);
  else snprintf(out, size, "%s %d %s", DAYS[uiFrench][tm.tm_wday], tm.tm_mday, MONTHS[uiFrench][tm.tm_mon]);
}

static void drawNotes() {
  bool one = noteOpened >= 0 && noteOpened < noteCount;
  char b[64];
  show(recBtn, !one && !noteRecording && sdOk);
  say(recLabel, uiFrench ? "Enregistrer" : "Rec");
  show(recBox, noteRecording);
  show(recStop, noteRecording);
  if (noteRecording) {
    uint32_t s = (millis() - noteRecStart) / 1000;
    snprintf(b, sizeof(b), "%u:%02u", (unsigned)(s / 60), (unsigned)(s % 60));
    say(recTime, b);
    one = false;
  }
  bool more = !one && !noteRecording && noteCount > NOTE_ROWS;
  show(noteTrack, more);
  show(noteThumb, more);
  if (more) {  // where the three rows are among all the notes
    int h = max(135 * NOTE_ROWS / noteCount, 14), room = 135 - h;
    lv_obj_set_height(noteThumb, h);
    lv_obj_set_y(noteThumb, 28 + room * noteAt / (noteCount - NOTE_ROWS));
  }
  show(noteBox, one);
  show(noteWhenText, one);
  show(notesCount, !one && !noteRecording);
  for (int i = 0; i < 3; i++) show(noteBtn[i], one);
  if (one) {
    const Note &n = notes[noteOpened];
    noteWhen(n, b, sizeof(b));
    say(noteWhenText, b);
    say(noteWords, n.text);
    int heard = noteHeard();
    snprintf(b, sizeof(b), "%d:%02d", heard / 60, heard % 60);
    say(noteNow, b);
    snprintf(b, sizeof(b), "%d:%02d", n.secs / 60, n.secs % 60);
    say(noteLen, b);
    lv_obj_set_width(noteFill, max(284 * min(heard, (int)n.secs) / max((int)n.secs, 1), 1));
    say(noteBtnText[0], notePlaying ? "Pause" : uiFrench ? "Lire" : "Play");
    say(noteBtnText[1], uiFrench ? "Effacer" : "Delete");
    say(noteBtnText[2], uiFrench ? "Retour" : "Back");
  } else {
    if (noteNew) snprintf(b, sizeof(b), uiFrench ? "%d nouv." : "%d new", noteNew);
    else snprintf(b, sizeof(b), "%d note%s", noteCount, noteCount == 1 ? "" : "s");
    say(notesCount, noteCount ? b : "");
    say(notesEmpty, noteCount || noteRecording ? "" : !sdOk ? (uiFrench ? "Pas de carte SD." : "No SD card.")
                                         : uiFrench ? "Aucune note. Dis : « prends une note »." : "No notes. Say: \"take a note\".");
  }
  for (int i = 0; i < NOTE_ROWS; i++) {
    NoteRowView &v = noteRow[i];
    int at = noteAt + i;
    show(v.box, !one && !noteRecording && at < noteCount);
    if (one || at >= noteCount) continue;
    const Note &n = notes[at];
    show(v.dot, n.fresh);
    say(v.text, n.text);
    noteWhen(n, b, sizeof(b));
    say(v.when, b);
    snprintf(b, sizeof(b), "%d:%02d", n.secs / 60, n.secs % 60);
    say(v.secs, b);
  }
}
#endif

static void drawHome() {
  char title[24];
  snprintf(title, sizeof(title), picking ? (uiFrench ? "Tuiles %d/%d" : "Tiles %d/%d") : (uiFrench ? "Maison" : "Home"), tileCount, MAX_TILES);
  say(homeTitle, title);
  show(chooseBtn, !picking);
  show(doneBtn, picking);
  for (int i = 0; i < PICK_ROWS; i++) {
    PickView &v = pickView[i];
    int at = pickAt + i;
    show(v.box, picking && at < pickCount);
    if (!picking || at >= pickCount) continue;
    lv_obj_set_y(v.box, 30 + i * 32);
    lv_obj_set_style_bg_color(v.tick, lv_color_hex(picks[at].on ? 0xDE7C5A : 0x2D3442), 0);
    say(v.name, picks[at].name);
  }
  if (picking) {
    for (auto &v : tileView) show(v.box, false);
    return say(homeEmpty, pickCount ? "" : uiFrench ? "Rien à choisir." : "Nothing to choose from.");
  }
  for (int i = 0; i < MAX_TILES; i++) {
    TileView &v = tileView[i];
    show(v.box, i < tileCount);
    if (i >= tileCount) continue;
    const Tile &t = tiles[i];
    bool on = t.kind == 't' && !strcmp(t.state, "on");
    lv_obj_set_style_bg_color(v.box, lv_color_hex(on ? 0x3A2A1E : 0x181C24), 0);
    lv_obj_set_style_bg_color(v.dot, lv_color_hex(on ? 0xDE7C5A : t.kind == 's' ? 0x5AA9FF : 0x464C5A), 0);
    say(v.name, t.name);
    say(v.state, t.kind == 'b' ? (uiFrench ? "toucher" : "tap") : t.kind == 't' ? (on ? (uiFrench ? "allumé" : "on") : (uiFrench ? "éteint" : "off")) : t.state);
  }
  say(homeEmpty, tileCount ? "" : uiFrench ? "Rien à montrer : Home Assistant n'est pas relié à ce Raoul." : "Nothing to show: Home Assistant is not linked to this Raoul.");
}

static void drawStatus(bool hidden) {
  show(statusBox, !hidden && !uiBoardUp());  // a card's header has their place
#ifdef RAOUL_TOUCHUI
  show(gestureBar, !hidden);
#endif
  bool radio;
  int bars = wifiBars(&radio);
  say(wifiUsb, radio ? "" : LV_SYMBOL_USB);
  for (int i = 0; i < 4; i++) {
    show(wifiBar[i], radio);
    lv_obj_set_style_bg_color(wifiBar[i], lv_color_hex(i < bars ? 0xEBEEF5 : 0x464C5A), 0);
  }
}

// Once per loop: gestures at once, what changes with time twice a second.
static void pagesTick(bool hidden) {
  static uint32_t last = 0;
  static uint8_t drawn = PAGE_FACE;
  gestures();
#ifdef RAOUL_TOUCHUI
  clockTick();  // the alarms, the timers and the ring do not wait for the page
  boardTick();  // a card's scroll
#endif
  if (sceneUp() && millis() > sceneUntil) sceneHide();
#ifdef RAOUL_TOUCHUI
  // after a while of quiet the home comes back, on its first page
  bool away = uiPage != PAGE_LAUNCH || launchAt || shadeOpen;
  const uint8_t idle = PAGE_LAUNCH;
#else
  bool away = uiPage != PAGE_CLOCK;
  const uint8_t idle = PAGE_CLOCK;
#endif
  if (clockMin && !uiDark && away && !uiFinger && millis() - uiActive > clockMin * 60000u) {
    uiTurnTo(idle);
#ifdef RAOUL_TOUCHUI
    launchAt = 0;
#endif
    uiLight();
  }
  bool same = drawn == uiPage;
#ifdef RAOUL_TOUCHUI
  static int drawnAt = 0;  // the page of the home: a swipe there shows at once
  same = same && drawnAt == launchAt;
  drawnAt = launchAt;
#endif
  if (millis() - last < 500 && same) return;
  last = millis();
  drawn = uiPage;
  drawStatus(hidden || uiNightClock());
#ifdef RAOUL_TOUCHUI
  if (shadeOpen) shadeDraw();
#endif
  if (uiPage == PAGE_CLOCK) drawClock();
  else if (uiPage == PAGE_SESSIONS) drawSessions();
#ifdef RAOUL_TOUCHUI
  else if (uiPage == PAGE_NOTES) drawNotes();
  else if (uiPage == PAGE_LAUNCH) drawLaunch();
  else if (uiPage == PAGE_ALARMS) drawClockApp();
  else if (uiPage == PAGE_BOARD) drawBoardList();
#endif
  else if (uiPage == PAGE_HOME) {
    for (int i = 0; i < saidCount; i++) say(said[i].label, uiFrench ? said[i].fr : said[i].en);
    drawHome();
  } else if (uiPage == PAGE_SETTINGS) {
    for (int i = 0; i < saidCount; i++) say(said[i].label, uiFrench ? said[i].fr : said[i].en);
    clockEvery();
#ifndef RAOUL_TOUCHUI
    levels(volFill, volKnob, uiVolume);
    levels(briFill, briKnob, uiBright);
#endif
  }
}
