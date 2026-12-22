// The home of the Freenove board (PAGE_LAUNCH): Raoul's card, the time, one chip, the apps on two pages.
// Up from the bottom edge comes back here from anywhere; a sideways swipe changes its page, and right on the first
// page (not from the left edge) opens his face, big (PAGE_FACE). The apps are the other pages. Nothing here is a
// widget: a tap on Raoul's card talks to him (the hub listens as for the wake word), the chip only shows, the icons open.
// Included by pages.h (Freenove only), after the helpers it draws with.
#pragma once

static void uiTurnTo(int page);
static bool uiNight();
static uint32_t clockChip(char *out, size_t n, int width, uint32_t *dot);  // clock.h: what the chip says, its colour, a dot's

static const int LAUNCH_PAGES = 2, LAUNCH_ICONS = 4;  // apps per page, in one row
static const int CARD_X = 12, CARD_Y = 22, CARD_W = 104, CARD_H = 110, MASCOT_PX = 64;
static const int INFO_X = 124, INFO_W = 184;                             // the time, the date and the chip
static const int ICON_Y = 152, ICON_PX = 44, CELL_X = 8, CELL_W = 76;    // the row of apps
static const int DOTS_Y = 141;                                           // the page dots, between the card and the apps
static const uint32_t CARD_BG = 0x181C24, CARD_PRESSED = 0x2C323E;

enum { APP_NOTES, APP_CLOCK, APP_WEATHER, APP_HOME, APP_CLAUDE, APP_SETTINGS, APP_COUNT };
struct LaunchApp { const char *en, *fr; uint32_t top, bottom; int page; };  // page -1: the hub shows it
static const LaunchApp LAUNCH_APPS[APP_COUNT] = {
    {"Notes", "Notes", 0xFF7878, 0xDC3246, PAGE_NOTES},
    {"Clock", "Horloge", 0x78829F, 0x32384E, PAGE_ALARMS},
    {"Weather", "Météo", 0x5AB4FF, 0x2864E6, -1},  // "forecast 1": the hub puts up its forecast scene
    {"Home", "Maison", 0xFFAF46, 0xF06E28, PAGE_HOME},
    {"Claude", "Claude", 0xEE9870, 0xC05C3E, PAGE_SESSIONS},
    {"Settings", "Réglages", 0xA0A5B4, 0x5A5E6C, PAGE_SETTINGS},
};

static int launchAt = 0;  // the page of the home on screen
static lv_obj_t *launchGroup[LAUNCH_PAGES], *launchDot[LAUNCH_PAGES], *faceDot, *appName[APP_COUNT];
static uint32_t cardLitUntil = 0;  // a tap on the card lights it a moment (launchMascot puts it back)
static lv_obj_t *homeCard, *homeMascot, *homeMood, *homeClock, *homeDate, *chipText, *chipBell, *chipDot, *notesBadge, *notesBadgeText, *gestureBar;

// LVGL keeps the pointers: the points are static. The icons are 44 px, their middle at 22.
static const lv_point_t SUN_RAYS[4][2] = {{{22, 9}, {22, 35}}, {{9, 22}, {35, 22}}, {{13, 13}, {31, 31}}, {{31, 13}, {13, 31}}};
static const lv_point_t CLAUDE_RAYS[3][2] = {{{22, 10}, {22, 34}}, {{12, 16}, {32, 28}}, {{12, 28}, {32, 16}}};

static void reveal(lv_obj_t *o, bool yes) {  // show(), only when it changes: showing again redraws
  if (lv_obj_has_flag(o, LV_OBJ_FLAG_HIDDEN) == yes) show(o, yes);
}

static void glyphLine(lv_obj_t *parent, const lv_point_t *points, uint32_t color) {
  lv_obj_t *l = lv_line_create(parent);
  lv_line_set_points(l, points, 2);
  lv_obj_set_style_line_width(l, 3, 0);
  lv_obj_set_style_line_color(l, lv_color_hex(color), 0);
  lv_obj_set_style_line_rounded(l, true, 0);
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

// an app: a rounded square in its colours, a glyph of shapes or of the font's symbols, its name under it
static void appIcon(lv_obj_t *parent, int i, int cx) {
  const LaunchApp &a = LAUNCH_APPS[i];
  lv_obj_t *sq = panel(parent, cx - ICON_PX / 2, ICON_Y, ICON_PX, ICON_PX, a.top, 13);
  lv_obj_set_style_bg_grad_color(sq, lv_color_hex(a.bottom), 0);
  lv_obj_set_style_bg_grad_dir(sq, LV_GRAD_DIR_VER, 0);
  const int c = ICON_PX / 2;
  const uint32_t white = 0xFFFFFF;
  if (i == APP_NOTES) {
    micGlyph(sq, c, c - 1, true, white);
  } else if (i == APP_CLOCK) {
    lv_obj_t *face = panel(sq, c - 11, c - 11, 22, 22, white, 11);
    lv_obj_set_style_bg_opa(face, LV_OPA_TRANSP, 0);
    lv_obj_set_style_border_width(face, 2, 0);
    lv_obj_set_style_border_color(face, lv_color_hex(white), 0);
    panel(sq, c - 1, c - 7, 2, 8, white, 1);
    panel(sq, c - 1, c - 1, 7, 2, white, 1);
  } else if (i == APP_WEATHER) {
    for (auto &r : SUN_RAYS) glyphLine(sq, r, white);
    panel(sq, c - 6, c - 6, 12, 12, white, 6);
  } else if (i == APP_CLAUDE) {
    for (auto &r : CLAUDE_RAYS) glyphLine(sq, r, white);
  } else {
    words(sq, &font24, white, 0, (ICON_PX - lv_font_get_line_height(&font24)) / 2, ICON_PX,
          i == APP_HOME ? LV_SYMBOL_HOME : LV_SYMBOL_SETTINGS, LV_TEXT_ALIGN_CENTER);
  }
  appName[i] = words(parent, &font14, 0xEBEEF5, cx - CELL_W / 2, ICON_Y + ICON_PX + 2, CELL_W, "", LV_TEXT_ALIGN_CENTER);
}

static void launchBegin() {
  lv_obj_t *p = pageBox[PAGE_LAUNCH];
  for (auto &g : launchGroup) {  // what each page of the home holds; the dots are on both
    g = panel(p, 0, 0, SCREEN_W, SCREEN_H, 0x07090D, 0);
    lv_obj_set_style_bg_opa(g, LV_OPA_TRANSP, 0);
  }
  lv_obj_t *g = launchGroup[0];
  lv_obj_t *card = homeCard = panel(g, CARD_X, CARD_Y, CARD_W, CARD_H, CARD_BG, 16);  // Raoul: how he is; tap: talk
  micGlyph(card, CARD_W - 14, 16, false, 0x5A6272);  // small and dim, in the corner: the card listens
  words(card, &font16, 0xEBEEF5, 0, 70, CARD_W, "Raoul", LV_TEXT_ALIGN_CENTER);
  homeMood = words(card, &font14, 0x8C94A5, 2, 90, CARD_W - 4, "", LV_TEXT_ALIGN_CENTER);
  homeMascot = lv_img_create(card);  // the face's own frames, small (launchMascot); the card bounds what a frame redraws
  homeClock = words(g, &font48, 0xEBEEF5, INFO_X, 18, INFO_W, "--:--");
  homeDate = words(g, &font14, 0x8C94A5, INFO_X + 2, 68, INFO_W, "");
  lv_obj_t *chip = panel(g, INFO_X, 90, INFO_W, 36, 0x181C24, 18);  // the next alarm or the running timer
  chipBell = words(chip, &font14, 0xFFCC40, 12, 10, 20, LV_SYMBOL_BELL);
  chipDot = panel(chip, 14, 13, 10, 10, 0xFF5A5A, 5);  // in the bell's place while a pomodoro shows: its phase's colour
  show(chipDot, false);
  chipText = words(chip, &font14, 0xEBEEF5, 36, 10, INFO_W - 48, "");
  for (int i = 0; i < APP_COUNT; i++)
    appIcon(launchGroup[i / LAUNCH_ICONS], i, CELL_X + i % LAUNCH_ICONS * CELL_W + CELL_W / 2);
  int bx = CELL_X + CELL_W / 2 + ICON_PX / 2 - 14;  // new notes, on the corner of their icon
  notesBadge = panel(g, bx, ICON_Y - 5, 22, 18, 0xFF5F5F, 9);
  notesBadgeText = words(notesBadge, &font14, 0xFFFFFF, 0, (18 - lv_font_get_line_height(&font14)) / 2, 22, "", LV_TEXT_ALIGN_CENTER);
  show(notesBadge, false);
  for (auto &d : launchDot) d = panel(p, 150, DOTS_Y, 5, 5, 0x464C5A, 3);
  faceDot = panel(p, 150, DOTS_Y, 5, 5, 0xDE7C5A, 3);  // the Face, one swipe to the right: never current
  lv_obj_set_style_bg_opa(faceDot, LV_OPA_70, 0);
  show(launchGroup[1], false);

  // the bar that says "swipe up from here", on top of every screen with the signal and the battery
  gestureBar = panel(lv_layer_top(), SCREEN_W / 2 - 28, SCREEN_H - 4, 56, 3, 0xC8CCD8, 2);
  lv_obj_set_style_bg_opa(gestureBar, LV_OPA_80, 0);
}

static const char *moodWords() {
  static const struct { const char *state, *en, *fr; } MOODS[] = {
      {"sleep", "asleep", "endormi"},    {"muted", "muted", "muet"},         {"idle", "ready", "prêt"},
      {"listen", "listening", "écoute"}, {"turn", "listening", "écoute"},    {"speak", "speaking", "parle"},
      {"ask", "needs you", "t'attend"},  {"approve", "needs you", "t'attend"}, {"done", "done", "fini"},
      {"party", "happy", "content"},     {"oops", "oops", "oups"},           {"look", "looking", "regarde"},
      {"photo", "looking", "regarde"},   {"wave", "hello", "salut"}};
  for (auto &m : MOODS)
    if (!strcmp(look->state, m.state)) return uiFrench ? m.fr : m.en;
  return uiFrench ? "au travail" : "working";  // think, type, read, search, run, web, agents
}

static void drawLaunch() {
  static int dotsAt = -1, wasNight = -1;
  if (dotsAt != launchAt) {
    dotsAt = launchAt;
    int x = SCREEN_W / 2 - (5 + 9 + 10 + (LAUNCH_PAGES - 1) * 10) / 2;  // Face dot, 9 px gap, then 5 px dots 5 px apart, the one on is 10 wide
    lv_obj_set_pos(faceDot, x, DOTS_Y);
    x += 5 + 9;
    for (int i = 0; i < LAUNCH_PAGES; i++) {
      bool on = i == launchAt;
      show(launchGroup[i], on);
      lv_obj_set_pos(launchDot[i], x, DOTS_Y);
      lv_obj_set_size(launchDot[i], on ? 10 : 5, 5);
      lv_obj_set_style_bg_color(launchDot[i], lv_color_hex(on ? 0xEBEEF5 : 0x464C5A), 0);
      x += (on ? 10 : 5) + 5;
    }
  }
  for (int i = 0; i < APP_COUNT; i++) say(appName[i], uiFrench ? LAUNCH_APPS[i].fr : LAUNCH_APPS[i].en);
  if (launchAt) return;

  char hm[48] = "--:--", date[48] = "";
  timeText(hm, date, sizeof(hm));
  say(homeClock, hm);
  say(homeDate, date);
  bool night = uiNight();
  if (night != wasNight) {  // dim and red at night, as the old clock was; Raoul sleeps out of sight
    wasNight = night;
    lv_obj_set_style_text_color(homeClock, lv_color_hex(night ? 0x96463C : 0xEBEEF5), 0);
  }
  reveal(homeMascot, !night);
  say(homeMood, moodWords());

  char b[64];
  static uint32_t chipColor = 0, dotColor = 0;
  uint32_t dot, color = clockChip(b, sizeof(b), INFO_W - 48, &dot);  // the next alarm, the soonest timer or pomodoro
  say(chipText, b);
  if (color != chipColor) chipColor = color, lv_obj_set_style_text_color(chipText, lv_color_hex(color), 0);
  if (dot && dot != dotColor) dotColor = dot, lv_obj_set_style_bg_color(chipDot, lv_color_hex(dot), 0);
  reveal(chipDot, dot != 0);
  reveal(chipBell, dot == 0);

  reveal(notesBadge, noteNew > 0);
  snprintf(b, sizeof(b), noteNew > 9 ? "9+" : "%d", noteNew);
  say(notesBadgeText, b);
}

// the face's current frame, small, in the card: from uiTick, as the old clock page did; and the card's press let go
static void launchMascot() {
  if (cardLitUntil && (int32_t)(millis() - cardLitUntil) >= 0)
    cardLitUntil = 0, lv_obj_set_style_bg_color(homeCard, lv_color_hex(CARD_BG), 0);
  static int small = -1;
  int size = frames[0].header.w;
  if (!size) return;
  lv_img_set_zoom(homeMascot, MASCOT_PX * 256 / size);
  lv_obj_set_pos(homeMascot, CARD_W / 2 - size / 2, 36 - size / 2);  // its middle 36 px down the card
  if (small != shownFrame) small = shownFrame, lv_img_set_src(homeMascot, &frames[shownFrame < 0 ? 0 : shownFrame]);
}

static void launchTapped(const Touched &t) {
  if (!launchAt && t.x >= CARD_X && t.x < CARD_X + CARD_W && t.y >= CARD_Y && t.y < CARD_Y + CARD_H) {  // Raoul's card
    lv_obj_set_style_bg_color(homeCard, lv_color_hex(CARD_PRESSED), 0);
    cardLitUntil = millis() + 200;
    return uiSend("talk");  // the hub listens, as for the wake word
  }
  if (t.y < ICON_Y - 6 || t.y >= ICON_Y + ICON_PX + 22 || t.x < CELL_X) return;  // the time, the chip: to see
  int cell = (t.x - CELL_X) / CELL_W, app = launchAt * LAUNCH_ICONS + cell;
  if (cell >= LAUNCH_ICONS || app >= APP_COUNT) return;
  if (LAUNCH_APPS[app].page < 0) return uiSend("forecast 1");
  uiTurnTo(LAUNCH_APPS[app].page);
}
