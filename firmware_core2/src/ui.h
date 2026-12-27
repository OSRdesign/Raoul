// Everything on the Core2's 320x240 screen, drawn with LVGL.
#pragma once
#include <Arduino.h>
#ifdef RAOUL_FNK
#include "fnk0104.h"
#else
#include <M5Unified.h>
#endif
#include <lvgl.h>
#include "accents.h"
#include "mono.h"

static const int SCREEN_W = 320, SCREEN_H = 240;

// The power chip, the touch panel, the backlight and the amplifier switch all sit on one I2C bus,
// used from both cores: every access goes through this lock.
static SemaphoreHandle_t i2cLock;
struct I2cGuard {
  I2cGuard() { xSemaphoreTake(i2cLock, portMAX_DELAY); }
  ~I2cGuard() { xSemaphoreGive(i2cLock); }
};

extern const uint8_t mascotStart[] asm("_binary_assets_mascot_bin_start");

static volatile int uiMicLevel = 0, uiVoiceLevel = 0;

enum { ANIM_SLEEP, ANIM_IDLE, ANIM_THINK, ANIM_TYPE, ANIM_READ, ANIM_SEARCH, ANIM_RUN, ANIM_WEB, ANIM_AGENTS,
       ANIM_ASK, ANIM_DONE, ANIM_OOPS, ANIM_LISTEN, ANIM_SPEAK, ANIM_LOOK, ANIM_WAVE };
enum Ring { RING_OFF, RING_LEVEL, RING_SPIN, RING_COUNT, RING_SOFT };

struct Look { const char *state; int anim, ms; uint32_t color; Ring ring; };
static const Look LOOKS[] = {
    {"sleep", ANIM_SLEEP, 300, 0x5AA9FF, RING_OFF},    {"idle", ANIM_IDLE, 220, 0x5ADC78, RING_OFF},
    {"think", ANIM_THINK, 180, 0xFFD640, RING_SPIN},   {"type", ANIM_TYPE, 110, 0x5AA9FF, RING_OFF},
    {"read", ANIM_READ, 200, 0x5AA9FF, RING_OFF},      {"search", ANIM_SEARCH, 150, 0x5AA9FF, RING_OFF},
    {"run", ANIM_RUN, 90, 0x5ADC78, RING_OFF},         {"web", ANIM_WEB, 150, 0x5AA9FF, RING_OFF},
    {"agents", ANIM_AGENTS, 150, 0xDE7C5A, RING_OFF},  {"ask", ANIM_ASK, 130, 0xFFD640, RING_COUNT},
    {"approve", ANIM_THINK, 180, 0xFFD640, RING_COUNT},  // a permission: calm, whoever is worn
   
    {"done", ANIM_DONE, 100, 0x5ADC78, RING_SOFT},     {"oops", ANIM_OOPS, 140, 0xFF5050, RING_OFF},
    {"listen", ANIM_LISTEN, 140, 0xFF5050, RING_LEVEL}, {"turn", ANIM_LISTEN, 180, 0xFFA040, RING_LEVEL},
    {"speak", ANIM_SPEAK, 0, 0x5AA9FF, RING_SOFT},     {"look", ANIM_LOOK, 180, 0xFF5050, RING_SPIN},
    {"wave", ANIM_WAVE, 110, 0xDE7C5A, RING_SOFT},     {"party", ANIM_DONE, 90, 0xFF8CC8, RING_SPIN},
    {"muted", ANIM_SLEEP, 350, 0x969EAC, RING_OFF},    {"photo", ANIM_LOOK, 200, 0xFFFFFF, RING_OFF},
};

static lv_obj_t *ringObj, *mascot, *topText, *titleText, *bodyText, *dotRow, *frameBox, *photoImg, *photoCap;
static lv_obj_t *spark[18];
static lv_img_dsc_t frames[8], photoDsc;
static lv_obj_t *cardBox, *cardIcon, *cardValue, *cardLabel;
static lv_obj_t *batteryText, *faceMute;
static uint8_t *frameMem, *photoMem;
static uint16_t *shadow;
static const Look *look = &LOOKS[1];
static int loadedAnim = -1, shownFrame = -1, mouthNow = 0;
static uint32_t stateSince = 0, countMs = 0;

static const uint16_t *uiShadow() { return shadow; }

static void flushCb(lv_disp_drv_t *drv, const lv_area_t *a, lv_color_t *px) {
  int w = a->x2 - a->x1 + 1, h = a->y2 - a->y1 + 1;
  M5.Display.startWrite();
  M5.Display.pushImage(a->x1, a->y1, w, h, (const lgfx::swap565_t *)px);
  M5.Display.endWrite();
  for (int y = 0; y < h; y++) memcpy(shadow + (a->y1 + y) * SCREEN_W + a->x1, px + y * w, w * 2);
  lv_disp_flush_ready(drv);
}

#include "chars.h"

// Unpack one animation's 8 frames from flash into PSRAM.
static void loadAnim(int anim) {
  if (anim == loadedAnim) return;
  loadedAnim = anim;
  shownFrame = -1;
  uint16_t size;
  memcpy(&size, mascotData + 2, 2);
  const size_t bytes = size * size * 3;
  for (int f = 0; f < 8; f++) {
    uint32_t from, to;
    memcpy(&from, mascotData + 4 + 4 * (anim * 8 + f), 4);
    memcpy(&to, mascotData + 4 + 4 * (anim * 8 + f + 1), 4);
    uint8_t *out = frameMem + f * bytes, *end = out + bytes;
    for (const uint8_t *r = mascotData + from; r < mascotData + to; r += 4)
      for (int i = 0; i < r[0] && out < end; i++, out += 3) memcpy(out, r + 1, 3);
    frames[f].header.always_zero = 0;
    frames[f].header.cf = LV_IMG_CF_TRUE_COLOR_ALPHA;
    frames[f].header.w = frames[f].header.h = size;
    frames[f].data_size = bytes;
    frames[f].data = frameMem + f * bytes;
    lv_img_cache_invalidate_src(&frames[f]);
  }
}

static lv_obj_t *label(lv_obj_t *parent, const lv_font_t *font, uint32_t color, int y, int w) {
  lv_obj_t *l = lv_label_create(parent);
  lv_obj_set_style_text_font(l, font, 0);
  lv_obj_set_style_text_color(l, lv_color_hex(color), 0);
  lv_obj_set_style_text_align(l, LV_TEXT_ALIGN_CENTER, 0);
  lv_label_set_long_mode(l, LV_LABEL_LONG_WRAP);
  lv_obj_set_width(l, w);
  lv_obj_align(l, LV_ALIGN_TOP_MID, 0, y);
  lv_label_set_text(l, "");
  return l;
}

static void fallCb(void *obj, int32_t v) { lv_obj_set_y((lv_obj_t *)obj, v); }

static void confetti() {
  static const uint32_t colors[] = {0xFFD640, 0x5ADC78, 0x5AA9FF, 0xFF8CC8, 0xFF5050, 0xDE7C5A};
  for (int i = 0; i < 18; i++) {
    lv_obj_t *s = spark[i];
    lv_obj_clear_flag(s, LV_OBJ_FLAG_HIDDEN);
    lv_obj_set_style_bg_color(s, lv_color_hex(colors[i % 6]), 0);
    lv_obj_set_x(s, 8 + random(300));
    lv_anim_t a;
    lv_anim_init(&a);
    lv_anim_set_var(&a, s);
    lv_anim_set_exec_cb(&a, fallCb);
    lv_anim_set_values(&a, -10 - random(120), 250);
    lv_anim_set_time(&a, 1100 + random(900));
    lv_anim_start(&a);
  }
}

// ---- a value card: an icon and a big figure, for questions about the home
static lv_obj_t *shape(int x, int y, int w, int h, int radius, uint32_t color, int border = 0) {
  lv_obj_t *o = lv_obj_create(cardIcon);
  lv_obj_remove_style_all(o);
  lv_obj_set_pos(o, x, y);
  lv_obj_set_size(o, w, h);
  lv_obj_set_style_radius(o, radius, 0);
  if (border) {
    lv_obj_set_style_border_width(o, border, 0);
    lv_obj_set_style_border_color(o, lv_color_hex(color), 0);
  } else {
    lv_obj_set_style_bg_color(o, lv_color_hex(color), 0);
    lv_obj_set_style_bg_opa(o, LV_OPA_COVER, 0);
  }
  return o;
}

static void stroke(const lv_point_t *points, int n, int width, uint32_t color) {
  lv_obj_t *l = lv_line_create(cardIcon);
  lv_line_set_points(l, points, n);  // LVGL keeps the pointer: the arrays are static
  lv_obj_set_style_line_width(l, width, 0);
  lv_obj_set_style_line_color(l, lv_color_hex(color), 0);
  lv_obj_set_style_line_rounded(l, true, 0);
}

static uint32_t drawIcon(const char *icon, const char *value) {
  lv_obj_clean(cardIcon);
  if (!strcmp(icon, "on") || !strcmp(icon, "off")) {
    bool on = icon[1] == 'n';
    uint32_t color = on ? 0xFFD640 : 0x6B7280;
    if (on) {
      static const lv_point_t rays[5][2] = {{{60, 2}, {60, 12}}, {{16, 18}, {26, 27}}, {{104, 18}, {94, 27}},
                                            {{4, 56}, {18, 56}}, {{116, 56}, {102, 56}}};
      for (auto &r : rays) stroke(r, 2, 5, color);
    }
    shape(30, 22, 60, 60, 30, color, on ? 0 : 5);
    shape(46, 84, 28, 8, 3, 0x9AA0AA);
    shape(49, 95, 22, 7, 3, 0x9AA0AA);
    return color;
  }
  if (!strcmp(icon, "temp")) {
    uint32_t color = value[0] == '-' ? 0x5AA9FF : 0xFF8A50;
    shape(48, 2, 24, 80, 12, 0xECEEF4, 4);
    shape(55, 40, 10, 44, 5, color);
    shape(40, 66, 40, 40, 20, color);
    return color;
  }
  if (!strcmp(icon, "power")) {
    static const lv_point_t bolt[] = {{70, 4}, {36, 58}, {58, 58}, {48, 102}, {88, 42}, {64, 42}, {78, 4}, {70, 4}};
    stroke(bolt, 8, 8, 0xFFD640);
    return 0xFFD640;
  }
  if (!strcmp(icon, "humidity")) {
    for (int y = 4; y < 60; y += 3) shape(60 - (y - 2) / 2, y, y - 2, 4, 2, 0x5AA9FF);  // the point
    shape(29, 42, 62, 62, 31, 0x5AA9FF);
    return 0x5AA9FF;
  }
  shape(24, 18, 72, 72, 36, 0x5ADC78, 6);
  shape(55, 34, 10, 10, 5, 0x5ADC78);
  shape(55, 50, 10, 26, 4, 0x5ADC78);
  return 0x5ADC78;
}

// Battery level, top right. Both Core2 power chips report it.
static void uiBattery() {
  static uint32_t last = 0;
  if (last && millis() - last < 5000) return;
  last = millis() | 1;
  int level;
  bool charging;
  {
    I2cGuard g;
    level = M5.Power.getBatteryLevel();
    charging = M5.Power.isCharging() == m5::Power_Class::is_charging;
  }
  if (level < 0) return lv_label_set_text(batteryText, "");
  const char *icon = level > 85 ? LV_SYMBOL_BATTERY_FULL : level > 60 ? LV_SYMBOL_BATTERY_3
                     : level > 35 ? LV_SYMBOL_BATTERY_2 : level > 12 ? LV_SYMBOL_BATTERY_1 : LV_SYMBOL_BATTERY_EMPTY;
  lv_label_set_text_fmt(batteryText, "%s%d%% %s", charging ? LV_SYMBOL_CHARGE " " : "", level, icon);
  lv_obj_set_style_text_color(batteryText, lv_color_hex(level <= 15 && !charging ? 0xFF5050 : 0x969EAC), 0);
}

static int uiBright = 80;    // percent, set by the hub
static bool uiFrench = true;  // for the few words the board says by itself

static void uiLight();  // below the pages: it depends on which one is up
#include "card.h"
#include "pages.h"

static void uiLight() {
  int level = 40 + uiBright * 215 / 100;
  bool rest = !strcmp(look->state, "sleep");  // muted he stays awake: the mic is marked off, his work still shows
  if (rest && !uiShadeUp()) level = max(40, level / 4);  // the quick settings stay readable
  if (uiNightClock()) level = 20;
  if (uiDark) level = 0;
  if (uiRingUp()) level = 40 + uiBright * 215 / 100;  // an alarm ringing is seen, at night and on a screen put out too
  I2cGuard g;  // not recursive: call uiLight() without the lock held
  M5.Display.setBrightness(level);
}

static void uiSettings(const uint8_t *buf, uint32_t len) {
  if (len != 2) return;
  uiBright = constrain((int)buf[0], 10, 100);
  uiFrench = buf[1];
  uiLight();
}

// ---- a permission request: the whole command, and two buttons
static const int ASK_Y = 172, ASK_DENY_X1 = 154, ASK_ALLOW_X0 = 166;
static const uint32_t ASK_MS = 20000;
static lv_obj_t *askBox, *askTitle, *askFolder, *askText, *askBar, *askDeny, *askAllow;
static volatile bool uiAsking = false, askMayAllow = false;
static volatile uint32_t askId = 0, askSince = 0;

static lv_obj_t *askButton(int x, uint32_t color) {
  lv_obj_t *b = lv_obj_create(askBox);
  lv_obj_remove_style_all(b);
  lv_obj_set_pos(b, x, ASK_Y);
  lv_obj_set_size(b, 148, 64);
  lv_obj_set_style_radius(b, 10, 0);
  lv_obj_set_style_bg_color(b, lv_color_hex(color), 0);
  lv_obj_set_style_bg_opa(b, LV_OPA_COVER, 0);
  lv_obj_t *l = lv_label_create(b);
  lv_obj_set_style_text_font(l, &font24, 0);
  lv_obj_set_style_text_color(l, lv_color_hex(0xFFFFFF), 0);
  lv_obj_center(l);
  return l;
}

static void askBegin() {
  askBox = lv_obj_create(lv_scr_act());
  lv_obj_remove_style_all(askBox);
  lv_obj_set_size(askBox, SCREEN_W, SCREEN_H);
  lv_obj_set_style_bg_color(askBox, lv_color_hex(0x07090D), 0);
  lv_obj_set_style_bg_opa(askBox, LV_OPA_COVER, 0);
  lv_obj_clear_flag(askBox, LV_OBJ_FLAG_SCROLLABLE);
  askTitle = label(askBox, &font24, 0xFFD640, 6, 304);
  askFolder = label(askBox, &font14, 0x969EAC, 36, 304);
  askText = lv_label_create(askBox);  // fixed width: the hub's rows fit exactly, nothing is wrapped or cut
  lv_obj_set_style_text_font(askText, &fontMono, 0);
  lv_obj_set_style_text_color(askText, lv_color_hex(0xFFFFFF), 0);
  lv_obj_set_style_text_line_space(askText, 1, 0);
  lv_obj_set_pos(askText, 8, 56);
  askBar = lv_obj_create(askBox);
  lv_obj_remove_style_all(askBar);
  lv_obj_set_pos(askBar, 8, 166);
  lv_obj_set_style_bg_color(askBar, lv_color_hex(0xFFD640), 0);
  lv_obj_set_style_bg_opa(askBar, LV_OPA_COVER, 0);
  askDeny = askButton(6, 0xC0392B);
  askAllow = askButton(ASK_ALLOW_X0, 0x1E8E4E);
  lv_obj_add_flag(askBox, LV_OBJ_FLAG_HIDDEN);
}

static void uiAskDone() {
  uiAsking = false;
  lv_obj_add_flag(askBox, LV_OBJ_FLAG_HIDDEN);
}

// id, then "title\tfolder\tdeny\tallow\trows"
static void uiAsk(char *msg, uint32_t len) {
  if (len < 5) return;
  sceneHide();  // a question comes before the forecast
  uint32_t id;
  memcpy(&id, msg, 4);
  char *part[5] = {msg + 4};
  for (int i = 1; i < 5; i++) {
    char *tab = strchr(part[i - 1], '\t');
    if (!tab) return;
    *tab = 0;
    part[i] = tab + 1;
  }
  lv_label_set_text(askTitle, part[0]);
  lv_label_set_text(askFolder, part[1]);
  lv_label_set_text(askDeny, part[2]);
  lv_label_set_text(askAllow, part[3]);
  lv_label_set_text(askText, part[4]);
  lv_obj_clear_flag(askBox, LV_OBJ_FLAG_HIDDEN);
  lv_obj_move_foreground(askBox);
  lv_obj_t *allow = lv_obj_get_parent(askAllow);
  lv_obj_update_layout(askText);
  // never offer Allow for a command that does not fit whole in its box
  askMayAllow = lv_obj_get_width(askText) <= SCREEN_W - 8 && lv_obj_get_height(askText) <= 108;
  askMayAllow ? lv_obj_clear_flag(allow, LV_OBJ_FLAG_HIDDEN) : lv_obj_add_flag(allow, LV_OBJ_FLAG_HIDDEN);
  askId = id;
  askSince = millis();
  uiAsking = true;
  uiAttention();
  I2cGuard g;
  M5.Display.setBrightness(40 + uiBright * 215 / 100);  // awake, to be read
}

#ifdef RAOUL_TOUCHUI
#include "swarm.h"
#endif

static void uiBegin() {
  accentsBegin();
  monoBegin();
  M5.Display.setRotation(1);
  M5.Display.setBrightness(200);
  M5.Display.fillScreen(0);
  lv_init();
  shadow = (uint16_t *)ps_calloc(SCREEN_W * SCREEN_H, 2);
  frameMem = (uint8_t *)ps_malloc(8 * 150 * 150 * 3);
  photoMem = (uint8_t *)ps_calloc(200 * 150, 2);
  static lv_disp_draw_buf_t draw;
  static lv_color_t *px = (lv_color_t *)heap_caps_malloc(SCREEN_W * 40 * 2, MALLOC_CAP_DMA);
  lv_disp_draw_buf_init(&draw, px, nullptr, SCREEN_W * 40);
  static lv_disp_drv_t drv;
  lv_disp_drv_init(&drv);
  drv.hor_res = SCREEN_W;
  drv.ver_res = SCREEN_H;
  drv.flush_cb = flushCb;
  drv.draw_buf = &draw;
  lv_disp_drv_register(&drv);

  lv_obj_t *scr = lv_scr_act();
  lv_obj_set_style_bg_color(scr, lv_color_hex(0x07090D), 0);
  lv_obj_clear_flag(scr, LV_OBJ_FLAG_SCROLLABLE);
#ifdef RAOUL_TOUCHUI
  swarmBegin(scr);  // the sessions' minis, behind him
#endif

  ringObj = lv_arc_create(scr);
  lv_obj_set_size(ringObj, 150, 150);
  lv_obj_align(ringObj, LV_ALIGN_TOP_MID, 0, 25);  // clear of the top text
  lv_obj_remove_style(ringObj, nullptr, LV_PART_KNOB);
  lv_arc_set_bg_angles(ringObj, 0, 360);
  lv_obj_set_style_arc_width(ringObj, 0, LV_PART_MAIN);
  lv_obj_set_style_arc_rounded(ringObj, true, LV_PART_INDICATOR);

  mascot = lv_img_create(scr);
  lv_obj_align(mascot, LV_ALIGN_TOP_MID, 0, 25);
#ifdef RAOUL_TOUCHUI
  swarmFront(scr);  // their envelopes, in front of him
#endif

  topText = label(scr, &font14, 0x969EAC, 4, 140);
  lv_label_set_long_mode(topText, LV_LABEL_LONG_DOT);
  lv_obj_set_height(topText, 18);
  titleText = label(scr, &font24, 0xFFFFFF, 176, 304);
  lv_label_set_long_mode(titleText, LV_LABEL_LONG_DOT);
  lv_obj_set_height(titleText, 28);
  bodyText = label(scr, &font16, 0xECEEF4, 203, 304);
  lv_label_set_long_mode(bodyText, LV_LABEL_LONG_DOT);
  lv_obj_set_height(bodyText, 37);

  dotRow = lv_obj_create(scr);
  lv_obj_remove_style_all(dotRow);
  lv_obj_set_size(dotRow, 84, 8);
  lv_obj_align(dotRow, LV_ALIGN_TOP_LEFT, 6, 9);
  lv_obj_set_flex_flow(dotRow, LV_FLEX_FLOW_ROW);
  lv_obj_set_flex_align(dotRow, LV_FLEX_ALIGN_START, LV_FLEX_ALIGN_CENTER, LV_FLEX_ALIGN_CENTER);
  lv_obj_set_style_pad_column(dotRow, 5, 0);
  faceMute = muteMark(scr, 6, 20, 0x07090D);  // under the session dots, clear of the ring: only while the mic is off

  frameBox = lv_obj_create(scr);  // the polaroid
  lv_obj_set_size(frameBox, 216, 200);
  lv_obj_align(frameBox, LV_ALIGN_TOP_MID, 0, 24);
  lv_obj_set_style_bg_color(frameBox, lv_color_hex(0xF4F1E8), 0);
  lv_obj_set_style_border_width(frameBox, 0, 0);
  lv_obj_set_style_radius(frameBox, 6, 0);
  lv_obj_set_style_pad_all(frameBox, 0, 0);
  lv_obj_clear_flag(frameBox, LV_OBJ_FLAG_SCROLLABLE);
  photoDsc.header.cf = LV_IMG_CF_TRUE_COLOR;
  photoDsc.header.w = 200;
  photoDsc.header.h = 150;
  photoDsc.data_size = 200 * 150 * 2;
  photoDsc.data = photoMem;
  photoImg = lv_img_create(frameBox);
  lv_img_set_src(photoImg, &photoDsc);
  lv_obj_align(photoImg, LV_ALIGN_TOP_MID, 0, 8);
  photoCap = label(frameBox, &font16, 0x2A241C, 168, 200);
  lv_obj_add_flag(frameBox, LV_OBJ_FLAG_HIDDEN);

  cardBox = lv_obj_create(scr);
  lv_obj_remove_style_all(cardBox);
  lv_obj_set_size(cardBox, 304, 214);
  lv_obj_align(cardBox, LV_ALIGN_TOP_MID, 0, 24);
  cardIcon = lv_obj_create(cardBox);
  lv_obj_remove_style_all(cardIcon);
  lv_obj_set_size(cardIcon, 120, 108);
  lv_obj_align(cardIcon, LV_ALIGN_TOP_MID, 0, 0);
  cardValue = label(cardBox, &font48, 0xFFFFFF, 114, 300);
  lv_label_set_long_mode(cardValue, LV_LABEL_LONG_DOT);
  lv_obj_set_height(cardValue, 54);
  cardLabel = label(cardBox, &font16, 0xECEEF4, 172, 300);
  lv_label_set_long_mode(cardLabel, LV_LABEL_LONG_DOT);
  lv_obj_set_height(cardLabel, 40);
  lv_obj_add_flag(cardBox, LV_OBJ_FLAG_HIDDEN);

  digitsBegin();
  pagesBegin();
  askBegin();
  batteryText = lv_label_create(lv_layer_top());
  lv_obj_set_style_text_font(batteryText, &font14, 0);
  lv_obj_align(batteryText, LV_ALIGN_TOP_RIGHT, -6, 4);
  lv_label_set_text(batteryText, "");

  for (auto &s : spark) {
    s = lv_obj_create(scr);
    lv_obj_remove_style_all(s);
    lv_obj_set_size(s, 7, 4);
    lv_obj_set_style_bg_opa(s, LV_OPA_COVER, 0);
    lv_obj_set_y(s, -20);
  }
  charLoad();
  loadAnim(ANIM_WAVE);
  look = &LOOKS[17];
  lv_label_set_text(titleText, "Raoul");
  lv_label_set_text(bodyText, "en attente du hub");
}

// "state\ttitle\ttext\ttop\tseconds\tdots" ; dots is one letter per session, capital = the voice goes there
static void uiFace(char *msg) {
  char *part[6] = {msg, (char *)"", (char *)"", (char *)"", (char *)"", (char *)""};
  for (int i = 1; i < 6; i++) {
    char *tab = strchr(part[i - 1], '\t');
    if (!tab) break;
    *tab = 0;
    part[i] = tab + 1;
  }
  uiAskDone();  // any other face takes the question away
  const Look *next = &LOOKS[1];
  for (auto &l : LOOKS)
    if (!strcmp(l.state, part[0])) next = &l;
  bool changed = next != look;
  look = next;
  // he listens, speaks or has something to tell: back to the face. Sessions merely working do not pull the page away
  static const char *const CALLS[] = {"listen", "turn", "speak", "ask", "approve", "photo", "look", "wave"};
  bool calls = !strncmp(part[0], "card_", 5);
  for (auto c : CALLS) calls |= !strcmp(part[0], c);
#ifdef RAOUL_TOUCHUI
  bool held = swarmHolds(calls);  // a session's envelope keeps his frames and words to its end; a call ends it (swarm.h)
#else
  const bool held = false;
#endif
  if (calls) uiAttention();
  uiLight();
  if (changed) {
    stateSince = millis();
    if (!held) loadAnim(look->anim);
    if (!held && (!strcmp(look->state, "party") || (!strcmp(look->state, "done") && !(charFlags & CHAR_NO_CONFETTI)))) confetti();
  }
  bool photo = !strcmp(look->state, "photo");
  lv_obj_t *hide[] = {mascot, ringObj, titleText, bodyText};
  for (auto o : hide) photo ? lv_obj_add_flag(o, LV_OBJ_FLAG_HIDDEN) : lv_obj_clear_flag(o, LV_OBJ_FLAG_HIDDEN);
  photo ? lv_obj_clear_flag(frameBox, LV_OBJ_FLAG_HIDDEN) : lv_obj_add_flag(frameBox, LV_OBJ_FLAG_HIDDEN);
  if (photo) lv_label_set_text(photoCap, part[1]);
#ifdef RAOUL_TOUCHUI
  if (held) swarmWords(part[1], part[2], look->color);
  else
#endif
  {
    lv_label_set_text(titleText, part[1]);
    lv_obj_set_style_text_color(titleText, lv_color_hex(look->color), 0);
    lv_label_set_text(bodyText, part[2]);
  }
#ifdef RAOUL_TOUCHUI
  swarmTop(part[3]);  // the counts of sessions and agents have his top line while there are any
#else
  lv_label_set_text(topText, part[3]);
#endif
  if (!strncmp(part[0], "card_", 5)) {
    lv_obj_add_flag(mascot, LV_OBJ_FLAG_HIDDEN);
    lv_obj_add_flag(ringObj, LV_OBJ_FLAG_HIDDEN);
    lv_obj_add_flag(titleText, LV_OBJ_FLAG_HIDDEN);
    lv_obj_add_flag(bodyText, LV_OBJ_FLAG_HIDDEN);
    lv_obj_clear_flag(cardBox, LV_OBJ_FLAG_HIDDEN);
    lv_obj_set_style_text_color(cardValue, lv_color_hex(drawIcon(part[0] + 5, part[1])), 0);
    lv_label_set_text(cardValue, part[1]);
    lv_label_set_text(cardLabel, part[2]);
  } else {
    lv_obj_add_flag(cardBox, LV_OBJ_FLAG_HIDDEN);
  }
  countMs = atoi(part[4]) * 1000;
  if (countMs) stateSince = millis();
  lv_obj_clean(dotRow);
  for (const char *d = part[5]; *d; d++) {
    lv_obj_t *o = lv_obj_create(dotRow);
    lv_obj_remove_style_all(o);
    bool here = isupper(*d);
    lv_obj_set_size(o, here ? 16 : 6, 6);
    lv_obj_set_style_radius(o, 3, 0);
    lv_obj_set_style_bg_opa(o, LV_OPA_COVER, 0);
    char k = tolower(*d);
    lv_obj_set_style_bg_color(o, lv_color_hex(k == 'b' ? 0x5AA9FF : k == 'a' ? 0xFFD640 : 0x5ADC78), 0);
  }
  lv_obj_set_style_arc_color(ringObj, lv_color_hex(look->color), LV_PART_INDICATOR);
}

static void uiPhoto(const uint8_t *buf, uint32_t len) {
  if (len < 4) return;
  uint32_t off;
  memcpy(&off, buf, 4);
  if (off > 200 * 150 * 2 || len - 4 > 200 * 150 * 2 - off) return;  // no sum: off could wrap it
  memcpy(photoMem + off, buf + 4, len - 4);
  if (off + len - 4 == 200 * 150 * 2) {
    lv_img_cache_invalidate_src(&photoDsc);
    lv_obj_invalidate(photoImg);
  }
}

// the look changed: unpack the current animation again
static void uiRedress() {
  loadedAnim = -1;
  loadAnim(look->anim);
}

static void uiTick() {
  static uint32_t lastRing = 0;
  uint32_t now = millis(), t = now - stateSince;

  int frame;
  if (look->anim == ANIM_SPEAK) {  // the mouth follows the sound being played
    static uint32_t lastMouth = 0;
    if (now - lastMouth > 60) {
      lastMouth = now;
      mouthNow = (mouthNow + uiVoiceLevel + 1) / 2;
    }
    frame = constrain(mouthNow, 0, 7);
  } else {
    frame = (t / (look->ms * charPace / 100)) % 8;
  }
#ifdef RAOUL_TOUCHUI
  swarmTick(now);  // the sessions round him, their envelopes
  swarmPose(now, &frame);  // while he opens one, his frames are the sequence's
#endif
  if (frame != shownFrame) {
    shownFrame = frame;
    lv_img_set_src(mascot, &frames[frame]);
  }

  if (now - lastRing > 40) {
    lastRing = now;
    int width = 0, start = 270, span = 360;
    switch (look->ring) {
      case RING_LEVEL: width = 3 + uiMicLevel * 2; break;
      case RING_SPIN: width = 5; start = (t / 3) % 360; span = 90; break;
      case RING_SOFT: width = 3 + (uiVoiceLevel ? uiVoiceLevel : (int)(1.5f + 1.5f * sinf(t / 300.0f))); break;
      case RING_COUNT: width = 6; span = countMs && t < countMs ? 360 - (int)(360.0f * t / countMs) : 0; break;
      default: break;
    }
    static int lw = -1, ls = -1, lp = -1;
    if (width != lw || start != ls || span != lp) {
      lw = width; ls = start; lp = span;
      lv_obj_set_style_arc_width(ringObj, width, LV_PART_INDICATOR);
      lv_obj_set_style_arc_opa(ringObj, width && span ? LV_OPA_COVER : LV_OPA_TRANSP, LV_PART_INDICATOR);
      if (span >= 360) lv_arc_set_angles(ringObj, 0, 360);
      else lv_arc_set_angles(ringObj, start, (start + span) % 360);
    }
  }
  if (uiAsking) {
    uint32_t age = millis() - askSince;
    if (age >= ASK_MS) uiAskDone();
    else lv_obj_set_size(askBar, 304 - 304 * age / ASK_MS, 3);
  }
  uiBattery();
  bool photo = !strcmp(look->state, "photo");
  show(batteryText, !uiAsking && !photo && !uiNightClock() && !uiBoardUp());  // a card's header has its place
  reveal(faceMute, uiMuted);
  pagesTick(uiAsking || photo);
  if (uiPage == PAGE_CLOCK) {  // the mascot keeps him company, small
    static int small = -1;
    lv_img_set_zoom(miniMascot, 120);
    lv_obj_set_pos(miniMascot, 46 - frames[0].header.w / 2, 196 - frames[0].header.h / 2);
    if (small != shownFrame) small = shownFrame, lv_img_set_src(miniMascot, &frames[shownFrame < 0 ? 0 : shownFrame]);
  }
#ifdef RAOUL_TOUCHUI
  if (uiPage == PAGE_LAUNCH) launchMascot();
#endif
  lv_timer_handler();
}
