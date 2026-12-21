// The quick settings of the Freenove board: down from the top edge, over whatever page is up. Two toggles (the Wi-Fi,
// to see; the mic, to mute), the volume and the brightness, a handle. Up anywhere on it, a tap under it or on the
// handle, home or back close it; while it is down every touch is its own. It is the only place for the volume and
// the brightness. Included by pages.h (Freenove only), after the helpers it draws with.
#pragma once

static const int SHADE_H = 190, SHADE_R = 20;                       // what shows; the top corners stay above the glass
static const int QS_Y = 26, QS_H = 46, QS_X = 12, QS_W = 144, QS_GAP = 8;  // the row of toggles
static const int BAR_X = 12, BAR_W = 296, BAR_H = 32, VOL_Y = 82, BRI_Y = 124;
static const int SHADE_CLOSE_Y = 162;  // a tap from here down (the handle, the dim screen) closes it
static const uint32_t LAV = 0xB0C4FF, LAV_DARK = 0x14245A, LAV_MID = 0x3C4A88;

struct ShadeToggle { lv_obj_t *box, *name, *state, *icon; int on; };
struct ShadeBar { lv_obj_t *track, *fill, *light, *dark; int width; };
static lv_obj_t *shadeDim, *shadeBox, *wifiIcon[4];
static ShadeToggle qsWifi = {}, qsMic = {};
static ShadeBar barVol = {}, barBri = {};
static int shadeDragBar = -1;  // the bar a finger is dragging along: 0 volume, 1 brightness

static ShadeToggle shadeToggle(lv_obj_t *in, int x) {
  ShadeToggle q = {};
  q.box = panel(in, x, QS_Y, QS_W, QS_H, 0x2D3442, QS_H / 2);
  q.icon = panel(q.box, 8, 8, 30, 30, 0x2D3442, 0);
  lv_obj_set_style_bg_opa(q.icon, LV_OPA_TRANSP, 0);
  q.name = words(q.box, &font14, 0xEBEEF5, 42, 5, QS_W - 52, "");
  q.state = words(q.box, &font14, 0x8C94A5, 42, 24, QS_W - 52, "");
  q.on = -1;
  return q;
}

// "Volume" twice: light over the empty track, dark over the lavender fill, which cuts it off where it ends
static ShadeBar shadeBar(lv_obj_t *in, int y) {
  ShadeBar b = {};
  int ty = (BAR_H - lv_font_get_line_height(&font14)) / 2;
  b.track = panel(in, BAR_X, y, BAR_W, BAR_H, 0x2D3442, BAR_H / 2);
  b.light = words(b.track, &font14, 0xEBEEF5, 14, ty, 200, "");
  b.fill = panel(b.track, 0, 0, BAR_H, BAR_H, LAV, BAR_H / 2);
  b.dark = words(b.fill, &font14, LAV_DARK, 14, ty, 200, "");
  b.width = -1;
  return b;
}

static void shadeBegin() {
  shadeDim = panel(lv_scr_act(), 0, 0, SCREEN_W, SCREEN_H, 0x000000, 0);
  lv_obj_set_style_bg_opa(shadeDim, LV_OPA_50, 0);
  shadeBox = panel(lv_scr_act(), 0, -SHADE_H - SHADE_R, SCREEN_W, SHADE_H + SHADE_R, 0x181C24, SHADE_R);
  lv_obj_t *in = panel(shadeBox, 0, SHADE_R, SCREEN_W, SHADE_H, 0x181C24, 0);  // what is drawn, in screen rows
  lv_obj_set_style_bg_opa(in, LV_OPA_TRANSP, 0);
  qsWifi = shadeToggle(in, QS_X);
  for (int i = 0; i < 4; i++) wifiIcon[i] = panel(qsWifi.icon, 6 + i * 5, 22 - (5 + i * 3), 3, 5 + i * 3, 0x464C5A, 1);
  qsMic = shadeToggle(in, QS_X + QS_W + QS_GAP);
  micGlyph(qsMic.icon, 15, 13, false, 0xEBEEF5);
  barVol = shadeBar(in, VOL_Y);
  barBri = shadeBar(in, BRI_Y);
  lv_obj_t *handle = panel(in, SCREEN_W / 2 - 26, SHADE_H - 9, 52, 3, 0xC8CCD8, 2);
  lv_obj_set_style_bg_opa(handle, LV_OPA_80, 0);
  show(shadeDim, false);
  show(shadeBox, false);
}

static void tint(lv_obj_t *icon, uint32_t color) {  // every shape of a glyph, in one colour
  for (uint32_t i = 0; i < lv_obj_get_child_cnt(icon); i++) {
    lv_obj_t *c = lv_obj_get_child(icon, i);
    lv_obj_set_style_bg_color(c, lv_color_hex(color), 0);
    lv_obj_set_style_arc_color(c, lv_color_hex(color), LV_PART_MAIN);
  }
}

// lavender when on; the colours are set only when that changes: setting them again redraws
static bool shadeLit(ShadeToggle &q, bool on, const char *name, const char *state) {
  say(q.name, name);
  say(q.state, state);
  if (q.on == (int)on) return false;
  q.on = on;
  lv_obj_set_style_bg_color(q.box, lv_color_hex(on ? LAV : 0x2D3442), 0);
  lv_obj_set_style_text_color(q.name, lv_color_hex(on ? LAV_DARK : 0xEBEEF5), 0);
  lv_obj_set_style_text_color(q.state, lv_color_hex(on ? LAV_MID : 0x8C94A5), 0);
  return true;
}

static void shadeLevel(ShadeBar &b, int percent, const char *name = nullptr) {
  if (name) say(b.light, name), say(b.dark, name);
  int w = max(BAR_W * constrain(percent, 0, 100) / 100, BAR_H);
  if (w != b.width) b.width = w, lv_obj_set_width(b.fill, w);
}

static void shadeDraw() {
  static int wasBars = -1;
  bool radio;
  int bars = wifiBars(&radio);
  const char *net = bars ? (uiFrench ? "Connecté" : "Connected") : radio ? (uiFrench ? "Connexion" : "Joining")
                                                                         : (uiFrench ? "Coupé" : "Off");
  bool lit = shadeLit(qsWifi, bars > 0, "Wi-Fi", net);
  if (lit || bars != wasBars) {  // the bars as the corner shows them, dark on the lavender
    wasBars = bars;
    for (int i = 0; i < 4; i++)
      lv_obj_set_style_bg_color(wifiIcon[i], lv_color_hex(i < bars ? LAV_DARK : bars ? 0x7F8EC4 : 0x464C5A), 0);
  }
  if (shadeLit(qsMic, !uiMuted, uiFrench ? "Micro" : "Mic", uiMuted ? (uiFrench ? "Muet" : "Muted") : (uiFrench ? "Actif" : "On")))
    tint(qsMic.icon, uiMuted ? 0xEBEEF5 : LAV_DARK);
  if (shadeDragBar != 0) shadeLevel(barVol, uiVolume, "Volume");
  if (shadeDragBar != 1) shadeLevel(barBri, uiBright, uiFrench ? "Luminosité" : "Brightness");
}

static void shadeGone(lv_anim_t *) {
  if (shadeOpen) return;  // pulled down again on its way up
  show(shadeDim, false);
  show(shadeBox, false);
}

static void shadeMove(bool down) {
  lv_anim_del(shadeBox, fallCb);
  lv_anim_t a;
  lv_anim_init(&a);
  lv_anim_set_var(&a, shadeBox);
  lv_anim_set_exec_cb(&a, fallCb);  // it sets y
  lv_anim_set_values(&a, lv_obj_get_y(shadeBox), down ? -SHADE_R : -SHADE_H - SHADE_R);
  lv_anim_set_time(&a, down ? 220 : 180);
  lv_anim_set_path_cb(&a, down ? lv_anim_path_ease_out : lv_anim_path_ease_in);
  if (!down) lv_anim_set_ready_cb(&a, shadeGone);
  lv_anim_start(&a);
}

static void shadeShow() {
  if (shadeOpen) return;
  shadeOpen = true;
  shadeDragBar = -1;
  shadeDraw();
  show(shadeDim, true);
  show(shadeBox, true);
  shadeMove(true);
}

static void shadeClose() {
  if (!shadeOpen) return;
  shadeOpen = false;
  shadeDragBar = -1;
  shadeMove(false);
}

// which bar is under (x, y): 0 volume, 1 brightness, -1 neither; a little above and below counts
static int shadeBarAt(int x, int y) {
  if (x < BAR_X - 6 || x >= BAR_X + BAR_W + 6) return -1;
  if (y >= VOL_Y - 5 && y < VOL_Y + BAR_H + 5) return 0;
  if (y >= BRI_Y - 5 && y < BRI_Y + BAR_H + 5) return 1;
  return -1;
}

static int shadePercent(int x) { return (x - BAR_X) * 100 / BAR_W; }

// a touch while the shade is down: nothing under it hears it
static void shadeTouched(const Touched &t) {
  if (t.kind != G_DRAG) shadeDragBar = -1;
  switch (t.kind) {
    case G_HOME: case G_BACK: case G_UP:
      return shadeClose();
    case G_DRAG: {  // the fill follows the finger; the value is set when it lifts
      int bar = shadeBarAt(t.x0, t.y0);
      if (bar < 0) return;
      shadeDragBar = bar;
      shadeLevel(bar ? barBri : barVol, constrain(shadePercent(t.x), 10, 100));
      return;
    }
    case G_LEFT: case G_RIGHT: {  // a drag along a bar ends where the finger lifted
      int bar = shadeBarAt(t.x0, t.y0);
      if (bar >= 0) setLevel(bar == 0, shadePercent(t.x));
      break;
    }
    case G_TAP: case G_LONG: {
      if (t.x < 0) break;  // the touch that only woke the screen
      if (t.y >= SHADE_CLOSE_Y) return shadeClose();
      int bar = shadeBarAt(t.x, t.y);
      if (bar >= 0) setLevel(bar == 0, shadePercent(t.x));
      else if (t.y >= QS_Y - 4 && t.y < QS_Y + QS_H + 4 && t.x >= QS_X + QS_W + QS_GAP / 2) {  // the mic; the Wi-Fi only shows
        uiMuted = !uiMuted;  // until the hub says
        uiSend(uiMuted ? "mute" : "unmute");
      }
      break;
    }
    default: break;  // down again, or down from the top edge: it is already down
  }
  shadeDraw();
}
