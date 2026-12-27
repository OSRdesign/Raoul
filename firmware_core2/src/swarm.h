// The big character's screen in the touch UI (PAGE_FACE): a mini Raoul for each Claude session round him, in
// the session's own colour (the hub's number for it), with its agents as smaller ones in a row towards him.
// Working sessions hop, idle ones sit dim, ended ones fade and leave. The counts take his top line.
// A session that finishes sends him an envelope: he takes it, opens it, reads it and jumps for joy, with his own
// frames (speak, done) moved and zoomed, and the paper, the tick, the confetti and the stars drawn here.
// Whoever he is, the minis are Raoul: shrunk once at start from the built-in frames, one copy per colour (16 KB of
// PSRAM). Every object is made once (swarmBegin, swarmFront) and only shown, hidden and moved from uiTick.
// Included by ui.h, touch UI only.
#pragma once

static const int SWARM_SLOTS = 5, SWARM_AGENTS = 9, AGENTS_EACH = 3, FLYERS = 3, HUES = 6, MAIL_MAX = 6;
static const int MINI_W = 34, AGENT_W = 18;  // px wide; the height follows Raoul's outline
// the left column first, then the right one
static const int16_t SLOT_X[SWARM_SLOTS] = {34, 34, 34, 286, 286}, SLOT_Y[SWARM_SLOTS] = {54, 102, 150, 62, 122};
static const uint16_t HUE_DEG[HUES] = {209, 137, 299, 43, 252, 349};  // blue, green, magenta, amber, violet, rose
// Where he takes the envelope: low on his middle. All six characters are drawn in 150 px frames with the body
// between x 8 and 141 and y 10 and 130, so it is the same point for each. The envelope lands beside him first.
static const int HOLD_X = 160, HOLD_Y = 116, LAND_DX = 32, LAND_Y = 94, MORE_CX = 284, MORE_CY = 176;
static const uint32_t FLY_MS = 700, TINY_MS = 550, LAUNCH_GAP = 250, TAKE_MS = 400, OPEN_MS = 600, READ_MS = 600,
                      TICK_AT = 250, PARTY_MS = 800, JUMP_MS = 560, CONFETTI_MS = 1500, GONE_MS = 3000, HOP_MS = 700;
static const uint32_t FACE_BG = 0x07090D, PAPER = 0xF5F0E4, SWARM_GOLD = 0xFFE278;

// ---- the minis: Raoul's idle frame, cut to his outline, shrunk, turned to each colour
static lv_img_dsc_t miniDsc[HUES], agentDsc[HUES];
static int miniH = 0, agentH = 0;  // 0: the sprites could not be made, and no mini shows

// the colour of a hue (degrees) whose largest and smallest channels are mx and mn
static void hsv(int deg, int mx, int mn, uint8_t &r, uint8_t &g, uint8_t &b) {
  int d = mx - mn, f = deg % 60, q = mx - d * f / 60, t = mn + d * f / 60;
  switch (deg / 60 % 6) {
    case 0: r = mx, g = t, b = mn; break;
    case 1: r = q, g = mx, b = mn; break;
    case 2: r = mn, g = mx, b = t; break;
    case 3: r = mn, g = q, b = mx; break;
    case 4: r = t, g = mn, b = mx; break;
    default: r = mx, g = mn, b = q;
  }
}

static uint32_t hueColor(int hue) {  // a session's colour, light: its glow, its trail, the edge of its envelope
  uint8_t r, g, b;
  hsv(HUE_DEG[hue], 255, 115, r, g, b);
  return r << 16 | g << 8 | b;
}

// Raoul's orange (his cheeks and the brown of his eyes too) turned to another hue; greys and whites stay
static void hueTurn(uint8_t &r, uint8_t &g, uint8_t &b, int deg) {
  int R = r, G = g, B = b, mx = max(R, max(G, B)), mn = min(R, min(G, B)), d = mx - mn;
  if (d * 255 <= 60 * mx) return;
  int h = mx == R ? (60 * (G - B) / d + 360) % 360 : mx == G ? 60 * (B - R) / d + 120 : 60 * (R - G) / d + 240;
  if (h >= 42 && h <= 332) return;
  hsv(deg, mx, mn, r, g, b);
}

// the box (x0, y0, bw, bh) of an RGBA picture shrunk to w x h by averaging, once per colour
static bool swarmSprite(const uint8_t *rgba, int size, int x0, int y0, int bw, int bh, int w, int h, lv_img_dsc_t *dsc) {
  uint8_t *px = (uint8_t *)ps_malloc(HUES * w * h * 3);
  if (!px) return false;
  for (int oy = 0; oy < h; oy++)
    for (int ox = 0; ox < w; ox++) {
      int sy0 = y0 + oy * bh / h, sy1 = max(y0 + (oy + 1) * bh / h, sy0 + 1);
      int sx0 = x0 + ox * bw / w, sx1 = max(x0 + (ox + 1) * bw / w, sx0 + 1);
      uint32_t r = 0, g = 0, b = 0, a = 0, n = 0;
      for (int y = sy0; y < sy1; y++)
        for (int x = sx0; x < sx1; x++, n++) {
          const uint8_t *s = rgba + (y * size + x) * 4;
          r += s[0] * s[3], g += s[1] * s[3], b += s[2] * s[3], a += s[3];
        }
      for (int k = 0; k < HUES; k++) {
        uint8_t cr = a ? r / a : 0, cg = a ? g / a : 0, cb = a ? b / a : 0;
        hueTurn(cr, cg, cb, HUE_DEG[k]);
        uint16_t v = (cr >> 3) << 11 | (cg >> 2) << 5 | cb >> 3;
        uint8_t *o = px + ((k * h + oy) * w + ox) * 3;  // as the mascot's frames: RGB565 high byte first, then alpha
        o[0] = v >> 8, o[1] = v & 0xFF, o[2] = a / n;
      }
    }
  for (int k = 0; k < HUES; k++) {
    dsc[k].header.always_zero = 0;
    dsc[k].header.cf = LV_IMG_CF_TRUE_COLOR_ALPHA;
    dsc[k].header.w = w;
    dsc[k].header.h = h;
    dsc[k].data_size = w * h * 3;
    dsc[k].data = px + k * w * h * 3;
  }
  return true;
}

// From the built-in mascot, which is Raoul whoever is worn: his first idle frame, unpacked for a moment
static void swarmSprites() {
  uint16_t size;
  memcpy(&size, mascotStart + 2, 2);
  uint8_t *rgba = (uint8_t *)ps_malloc(size * size * 4);
  if (!rgba) return;
  uint32_t from, to;
  memcpy(&from, mascotStart + 4 + 4 * (ANIM_IDLE * 8), 4);
  memcpy(&to, mascotStart + 4 + 4 * (ANIM_IDLE * 8 + 1), 4);
  uint8_t *out = rgba, *end = rgba + size * size * 4;
  for (const uint8_t *r = mascotStart + from; r < mascotStart + to; r += 4) {
    uint16_t v = r[1] << 8 | r[2];
    for (int i = 0; i < r[0] && out < end; i++, out += 4)
      out[0] = (v >> 11) * 255 / 31, out[1] = (v >> 5 & 63) * 255 / 63, out[2] = (v & 31) * 255 / 31, out[3] = r[3];
  }
  memset(out, 0, end - out);
  int x0 = size, y0 = size, x1 = -1, y1 = -1;  // his outline
  for (int y = 0; y < size; y++)
    for (int x = 0; x < size; x++)
      if (rgba[(y * size + x) * 4 + 3] > 24) x0 = min(x0, x), x1 = max(x1, x), y0 = min(y0, y), y1 = max(y1, y);
  if (x1 >= x0) {
    int bw = x1 - x0 + 1, bh = y1 - y0 + 1;
    int mh = max(1, (MINI_W * bh + bw / 2) / bw), ah = max(1, (AGENT_W * bh + bw / 2) / bw);
    if (swarmSprite(rgba, size, x0, y0, bw, bh, MINI_W, mh, miniDsc) && swarmSprite(rgba, size, x0, y0, bw, bh, AGENT_W, ah, agentDsc))
      miniH = mh, agentH = ah;
  }
  free(rgba);
}

// ---- the sessions as the hub lists them, and the places round him
struct Seen { int8_t id; bool done, busy; uint8_t agents; };
static Seen seen[MAX_ROWS], was[MAX_ROWS];
static int seenCount = 0, wasCount = 0, agentTotal = 0, moreCount = 0;
static bool seenIds = false, swarmPrimed = false, swarmOn = false, swarmDirty = true;

struct Mini { lv_obj_t *glow, *img; int8_t id, hue, shownHue, look; bool busy; uint8_t agents; uint32_t gone; int16_t y; };
static Mini mini[SWARM_SLOTS];
struct Agent { lv_obj_t *img; int8_t slot, k, hue; int16_t y; };
static Agent agent[SWARM_AGENTS];
static lv_obj_t *warmGlow, *moreChip, *moreText;
static char faceTop[48] = "";  // the hub's top line, shown while there is no session

// a soft glow: a disc, its rim darkened half way to the screen's colour
static lv_obj_t *glowDisc(lv_obj_t *parent, int cx, int cy, int r, int rim) {
  lv_obj_t *o = panel(parent, cx - r, cy - r, 2 * r, 2 * r, FACE_BG, r);
  lv_obj_set_style_bg_opa(o, LV_OPA_TRANSP, 0);
  lv_obj_set_style_border_width(o, rim, 0);
  lv_obj_set_style_border_color(o, lv_color_hex(FACE_BG), 0);
  lv_obj_set_style_border_opa(o, LV_OPA_50, 0);
  show(o, false);
  return o;
}

static lv_obj_t *chip(lv_obj_t *parent, uint32_t color, lv_obj_t **text) {  // a small dark pill, as wide as its words
  lv_obj_t *o = panel(parent, 0, 0, 10, 20, 0x1E222C, 10);
  lv_obj_set_size(o, LV_SIZE_CONTENT, 20);
  lv_obj_set_style_pad_hor(o, 8, 0);
  *text = lv_label_create(o);
  lv_label_set_text(*text, "");
  lv_obj_set_style_text_font(*text, &font14, 0);
  lv_obj_set_style_text_color(*text, lv_color_hex(color), 0);
  lv_obj_set_y(*text, (20 - lv_font_get_line_height(&font14)) / 2);
  show(o, false);
  return o;
}

// behind him: his warm glow, the minis' glows, the minis, their agents, the "+N more" chip
static void swarmBegin(lv_obj_t *scr) {
  swarmSprites();
  warmGlow = glowDisc(scr, HOLD_X, 105, 80, 28);
  lv_obj_set_style_bg_color(warmGlow, lv_color_hex(0xFFC850), 0);
  for (int s = 0; s < SWARM_SLOTS; s++) mini[s].glow = glowDisc(scr, SLOT_X[s], SLOT_Y[s], 22, 7);
  for (int s = 0; s < SWARM_SLOTS; s++) {
    Mini &m = mini[s];
    m.img = lv_img_create(scr);
    lv_obj_set_x(m.img, SLOT_X[s] - MINI_W / 2);
    show(m.img, false);
    m.id = m.hue = m.shownHue = -1, m.look = 0;
  }
  for (auto &a : agent) {
    a.img = lv_img_create(scr);
    show(a.img, false);
    a.slot = a.k = a.hue = -1;
  }
  moreChip = chip(scr, 0x8C94A5, &moreText);
  lv_obj_align(moreChip, LV_ALIGN_TOP_RIGHT, -10, MORE_CY - 10);
}

// ---- the mail: envelopes in flight, the letter, the tick, the stars; the confetti are ui.h's sparks
enum { FLY_TINY, FLY_SOLO, FLY_BATCH };  // an agent's (small, gone on landing); a session's while he is busy; for the sequence
enum { SEQ_NONE, SEQ_FLY, SEQ_TAKE, SEQ_OPEN, SEQ_READ, SEQ_PARTY };
struct Flyer {
  lv_obj_t *env, *flap, *trail[3];
  lv_point_t pts[3];  // the flap: LVGL keeps the pointer
  bool busy, held, open;
  int8_t kind;
  int16_t x0, y0, x1, y1, cx, cy, w, h, fx, fy;
  uint32_t start, ms;
};
static Flyer flyer[FLYERS];
struct Mail { int16_t x, y; int8_t hue, kind; };
static Mail mail[MAIL_MAX];
static int mailCount = 0, seq = SEQ_NONE, batch = 0, lead = -1, holdAnim = ANIM_IDLE, holdMs = 220;
static bool batchOpen = false, wordsHeld = false;
static uint32_t seqAt = 0, lastLaunch = 0, partyAt = 0, heldColor = 0xFFFFFF;
static char heldTitle[64], heldBody[128];
static lv_obj_t *letter, *tickLine, *star[4], *batchChip, *batchText;
static int16_t bitVx[18], bitVy[18], bitX[18], bitY[18];
static const lv_point_t TICK_PTS[3] = {{0, 10}, {6, 16}, {20, 0}};
static const lv_point_t STAR_PTS[5] = {{7, 0}, {7, 14}, {7, 7}, {0, 7}, {14, 7}};  // a plus, drawn as one line
static const int16_t STAR_X[4] = {100, 222, 236, 86}, STAR_Y[4] = {50, 46, 120, 128};
static const int LETTER_W = 28, LETTER_H = 26;

static lv_obj_t *lineObj(lv_obj_t *parent, const lv_point_t *pts, int n, int width, uint32_t color) {
  lv_obj_t *l = lv_line_create(parent);
  if (pts) lv_line_set_points(l, pts, n);
  lv_obj_set_style_line_width(l, width, 0);
  lv_obj_set_style_line_color(l, lv_color_hex(color), 0);
  lv_obj_set_style_line_rounded(l, true, 0);
  show(l, false);
  return l;
}

// in front of him: the letter (behind its envelope), the envelopes and their trails, the tick, the stars, the "x3"
static void swarmFront(lv_obj_t *scr) {
  letter = panel(scr, HOLD_X - LETTER_W / 2, 100, LETTER_W, LETTER_H, 0xFAF8F0, 2);
  lv_obj_set_style_border_width(letter, 1, 0);
  lv_obj_set_style_border_color(letter, lv_color_hex(0xC8C4B9), 0);
  for (int i = 0; i < 3; i++) panel(letter, 3, 5 + 6 * i, LETTER_W - 8, 1, 0xBEBEC8, 0);  // its lines of writing
  show(letter, false);
  for (auto &f : flyer) {
    f.env = panel(scr, 0, 0, 14, 10, PAPER, 2);
    show(f.env, false);
    f.flap = lineObj(scr, nullptr, 0, 1, 0xFFFFFF);
    for (auto &d : f.trail) {
      d = panel(scr, 0, 0, 4, 4, 0xFFFFFF, 2);
      lv_obj_set_style_bg_opa(d, LV_OPA_50, 0);
      show(d, false);
    }
    f.busy = false;
  }
  tickLine = lineObj(scr, TICK_PTS, 3, 3, 0x78E696);
  lv_obj_set_pos(tickLine, HOLD_X - 8, HOLD_Y);
  for (int i = 0; i < 4; i++) {
    star[i] = lineObj(scr, STAR_PTS, 5, 3, SWARM_GOLD);
    lv_obj_set_pos(star[i], STAR_X[i] - 7, STAR_Y[i] - 7);
  }
  batchChip = chip(scr, 0xEBEEF5, &batchText);
  lv_obj_set_pos(batchChip, HOLD_X + 10, HOLD_Y - 18);  // a badge on the corner of the envelope he holds
}

static bool faceBusy() {  // he listens, speaks, asks or shows something: no envelope sequence over that
  int a = look->anim;
  return a == ANIM_LISTEN || a == ANIM_SPEAK || a == ANIM_ASK || a == ANIM_LOOK || a == ANIM_WAVE || !strcmp(look->state, "approve");
}

static void swarmCounts() {  // "3 sessions · 5 agents" on his top line, or the hub's line while there is none
  char b[64];
  bool counts = swarmOn && seenCount;
  auto many = [](int n) { return uiFrench ? n > 1 : n != 1; };
  if (counts) snprintf(b, sizeof(b), "%d session%s \xC2\xB7 %d agent%s", seenCount, many(seenCount) ? "s" : "", agentTotal, many(agentTotal) ? "s" : "");
  if (counts && lv_txt_get_width(b, strlen(b), &font14, 0, LV_TEXT_FLAG_NONE) > 138) {  // keep clear of the status icons
    snprintf(b, sizeof(b), "%d sess. \xC2\xB7 %d ag.", seenCount, agentTotal);
  }
  say(topText, counts ? b : faceTop);
}

static void swarmTop(const char *top) {  // from uiFace
  strlcpy(faceTop, top, sizeof(faceTop));
  swarmCounts();
}

// what each mini, agent and the chip show; called when that changes
static void swarmDress() {
  swarmDirty = false;
  static const lv_opa_t IMG_OPA[4] = {0, LV_OPA_COVER, LV_OPA_50, LV_OPA_20}, GLOW_OPA[4] = {0, 56, 22, 10};
  for (int s = 0; s < SWARM_SLOTS; s++) {
    Mini &m = mini[s];
    int kind = !swarmOn || m.id < 0 || !miniH ? 0 : m.gone ? 3 : m.busy ? 1 : 2;  // hidden, working, idle, gone
    if (kind != m.look) {
      m.look = kind;
      show(m.glow, kind);
      show(m.img, kind);
      if (kind) {
        lv_obj_set_style_img_opa(m.img, IMG_OPA[kind], 0);
        lv_obj_set_style_bg_opa(m.glow, GLOW_OPA[kind], 0);
        m.y = SLOT_Y[s] - miniH / 2;
        lv_obj_set_y(m.img, m.y);
      }
    }
    if (kind && m.hue != m.shownHue) {
      m.shownHue = m.hue;
      lv_img_set_src(m.img, &miniDsc[m.hue]);
      lv_obj_set_style_bg_color(m.glow, lv_color_hex(hueColor(m.hue)), 0);
    }
  }
  int k = 0;  // the agents: up to three beside each mini, in a row towards him
  for (int s = 0; s < SWARM_SLOTS; s++) {
    const Mini &m = mini[s];
    int n = m.look == 1 || m.look == 2 ? m.agents : 0;
    for (int j = 0; j < n && k < SWARM_AGENTS; j++, k++) {
      Agent &a = agent[k];
      if (a.slot != s || a.k != j) {
        a.slot = s, a.k = j, a.y = SLOT_Y[s] + 10 - agentH / 2;
        lv_obj_set_pos(a.img, SLOT_X[s] + (SLOT_X[s] < HOLD_X ? 1 : -1) * (26 + 15 * j) - AGENT_W / 2, a.y);
      }
      if (a.hue != m.hue) a.hue = m.hue, lv_img_set_src(a.img, &agentDsc[m.hue]);
      reveal(a.img, true);
    }
  }
  for (; k < SWARM_AGENTS; k++)
    if (agent[k].slot >= 0) agent[k].slot = -1, reveal(agent[k].img, false);
  reveal(moreChip, swarmOn && moreCount > 0);
  if (moreCount > 0) {
    char b[24];
    snprintf(b, sizeof(b), uiFrench ? "+%d autre%s" : "+%d more", moreCount, moreCount > 1 ? "s" : "");
    say(moreText, b);
  }
  swarmCounts();
}

static int slotOf(int id) {
  for (int s = 0; s < SWARM_SLOTS; s++)
    if (mini[s].id == id) return s;
  return -1;
}

// each session keeps its place while it lasts; a new one takes the first free place, left column first
static void swarmPlace() {
  uint32_t now = millis();
  for (auto &m : mini) {
    if (m.id < 0) continue;
    bool here = false;
    for (int i = 0; i < seenCount; i++) here |= seen[i].id == m.id;
    if (here) m.gone = 0;
    else if (!m.gone) m.gone = now | 1;  // it fades, then leaves its place (swarmTick)
  }
  moreCount = 0;
  for (int i = 0; i < seenCount; i++) {
    int s = slotOf(seen[i].id);
    if (s < 0)
      for (s = 0; s < SWARM_SLOTS && mini[s].id >= 0; s++) {}
    if (s >= SWARM_SLOTS) {
      moreCount++;
      continue;
    }
    Mini &m = mini[s];
    m.id = seen[i].id;
    m.hue = m.id % HUES;
    m.busy = seen[i].busy;
    m.agents = min((int)seen[i].agents, AGENTS_EACH);
  }
  swarmDirty = true;
}

static void swarmArm() {  // a sequence begins: his frames and his words stay as they are until it ends
  seq = SEQ_FLY;
  seqAt = millis();
  batch = 0, lead = -1, batchOpen = true;
  holdAnim = loadedAnim < 0 ? look->anim : loadedAnim;
  holdMs = look->ms ? look->ms : 150;
  if (holdAnim == ANIM_DONE) holdAnim = ANIM_IDLE, holdMs = LOOKS[1].ms;  // the "done" face came first: calm until it is read
  strlcpy(heldTitle, lv_label_get_text(titleText), sizeof(heldTitle));
  strlcpy(heldBody, lv_label_get_text(bodyText), sizeof(heldBody));
  heldColor = look->color;
  wordsHeld = true;
}

// a finished session's envelope, from (x, y): it flies as soon as an envelope is free
static void mailSend(int x, int y, int hue) {
  if (mailCount >= MAIL_MAX) return;
  bool solo = seq == SEQ_NONE && faceBusy();
  mail[mailCount++] = {(int16_t)x, (int16_t)y, (int8_t)hue, (int8_t)(solo ? FLY_SOLO : FLY_BATCH)};
  if (!solo && seq == SEQ_NONE) swarmArm();
}

static void flyerHide(Flyer &f) {
  f.busy = f.held = false;
  show(f.env, false);
  show(f.flap, false);
  for (auto d : f.trail) show(d, false);
}

static void flyerLaunch(Flyer &f, int x0, int y0, int hue, int kind) {
  f.busy = true, f.held = false, f.kind = kind;
  f.x0 = x0, f.y0 = y0, f.x1 = HOLD_X + (x0 < HOLD_X ? -LAND_DX : LAND_DX), f.y1 = LAND_Y;
  f.start = millis(), f.ms = kind == FLY_TINY ? TINY_MS : FLY_MS;
  f.w = f.h = f.cx = f.cy = -1;
  uint32_t c = hueColor(hue);
  lv_obj_set_style_border_color(f.env, lv_color_hex(c), 0);
  lv_obj_set_style_line_color(f.flap, lv_color_hex(c), 0);
  for (auto d : f.trail) lv_obj_set_style_bg_color(d, lv_color_hex(c), 0);
}

// the envelope at (cx, cy), w x h, its flap shut (a V) or open (up over its top edge)
static void flyerDraw(Flyer &f, int cx, int cy, int w, int h, bool open) {
  bool sized = w != f.w || h != f.h;
  if (sized) {
    f.w = w, f.h = h;
    lv_obj_set_size(f.env, w, h);
    lv_obj_set_style_border_width(f.env, w >= 24 ? 2 : 1, 0);
    lv_obj_set_style_line_width(f.flap, w >= 24 ? 2 : 1, 0);
  }
  if (cx != f.cx || cy != f.cy || sized) f.cx = cx, f.cy = cy, lv_obj_set_pos(f.env, cx - w / 2, cy - h / 2);
  reveal(f.env, true);
  if (f.kind == FLY_TINY) return;
  int fh = h * 55 / 100;
  if (sized || open != f.open) {
    f.open = open;
    f.pts[0] = {0, (lv_coord_t)fh};
    f.pts[1] = {(lv_coord_t)(w / 2), (lv_coord_t)(open ? 0 : fh + h / 2)};
    f.pts[2] = {(lv_coord_t)(w - 1), (lv_coord_t)fh};
    lv_line_set_points(f.flap, f.pts, 3);
  }
  int fx = cx - w / 2, fy = cy - h / 2 - fh;
  if (fx != f.fx || fy != f.fy || sized) f.fx = fx, f.fy = fy, lv_obj_set_pos(f.flap, fx, fy);
  reveal(f.flap, true);
}

static void flyPath(const Flyer &f, float u, int &x, int &y) {  // an arc, 20 px high
  x = f.x0 + (int)((f.x1 - f.x0) * u);
  y = f.y0 + (int)((f.y1 - f.y0) * u - 20 * sinf((float)M_PI * u));
}

static void sparksOff() {
  for (auto s : spark) lv_anim_del(s, fallCb), show(s, false);
  for (auto s : star) show(s, false);
  partyAt = 0;
}

static int mascotDy = 0, mascotZoom = 256;
static void mascotAt(int dy, int zoom) {
  if (dy != mascotDy) mascotDy = dy, lv_obj_set_y(mascot, 25 + dy);
  if (zoom != mascotZoom) mascotZoom = zoom, lv_img_set_zoom(mascot, zoom);
}

// the sequence is over (or cut short): his own look and words again
static void swarmRelease() {
  seq = SEQ_NONE;
  if (lead >= 0) flyerHide(flyer[lead]);
  lead = -1;
  show(letter, false);
  show(tickLine, false);
  show(warmGlow, false);
  show(batchChip, false);
  mascotAt(0, 256);
  if (wordsHeld) {
    wordsHeld = false;
    lv_label_set_text(titleText, heldTitle);
    lv_obj_set_style_text_color(titleText, lv_color_hex(heldColor), 0);
    lv_label_set_text(bodyText, heldBody);
  }
  loadAnim(look->anim);
}

static void swarmAbort() {  // the face is left, or he is called: no mail, no sequence, no confetti
  mailCount = 0;
  for (auto &f : flyer) flyerHide(f);
  if (seq != SEQ_NONE) swarmRelease();
  if (partyAt) sparksOff();
}

// From uiFace: true while a sequence keeps his frames and words; anything that calls him (speak, listen, ask, a
// card, a photo...) ends it first.
static bool swarmHolds(bool calls) {
  if (calls) swarmAbort();
  return seq != SEQ_NONE;
}

static void swarmWords(const char *title, const char *body, uint32_t color) {  // kept for the end of the sequence
  strlcpy(heldTitle, title, sizeof(heldTitle));
  strlcpy(heldBody, body, sizeof(heldBody));
  heldColor = color;
}

// From uiOverview: the places, and the news (a session done, agents gone) as envelopes
static void swarmRows() {
  memcpy(was, seen, sizeof(seen));
  wasCount = seenCount;
  bool news = swarmPrimed && swarmOn;  // the first list after a start tells nothing new; off the face, nothing flies
  seenCount = agentTotal = 0;
  seenIds = true;
  for (int i = 0; i < rowCount; i++) {
    const Row &r = rows[i];
    if (r.depth) {
      if (seenCount) seen[seenCount - 1].agents++;
      agentTotal++;
      continue;
    }
    Seen &s = seen[seenCount];
    s.id = r.hue >= 0 ? r.hue : seenCount;
    seenIds &= r.hue >= 0;
    s.done = !strcmp(r.state, "done");
    s.busy = !s.done && strcmp(r.state, "idle") && strcmp(r.state, "sleep");
    s.agents = 0;
    seenCount++;
  }
  swarmPrimed = true;
  bool ids = seenIds;  // an older hub numbers no session: the places follow its order, and nothing flies
  if (!news || !ids) return swarmPlace();
  for (int i = 0; i < seenCount; i++) {  // from where they are now, before anyone moves
    const Seen &s = seen[i];
    const Seen *before = nullptr;
    for (int j = 0; j < wasCount; j++)
      if (was[j].id == s.id) before = &was[j];
    if (!before) continue;
    int slot = slotOf(s.id), hue = s.id % HUES;
    if (s.done && !before->done) slot >= 0 ? mailSend(SLOT_X[slot], SLOT_Y[slot], hue) : mailSend(MORE_CX, MORE_CY, hue);
    for (int k = s.agents; slot >= 0 && k < min((int)before->agents, AGENTS_EACH); k++) {  // agents done: small ones
      for (auto &f : flyer)
        if (!f.busy) {
          flyerLaunch(f, SLOT_X[slot] + (SLOT_X[slot] < HOLD_X ? 1 : -1) * (26 + 15 * k), SLOT_Y[slot] + 10, hue, FLY_TINY);
          break;
        }
    }
  }
  swarmPlace();
}

// From uiTick: while a sequence runs, his frame, and where and how big he is drawn
static void swarmPose(uint32_t now, int *frame) {
  if (seq == SEQ_NONE) return;
  uint32_t t = now - seqAt;
  int anim = ANIM_SPEAK, f = 0, dy = 0, zoom = 256;  // speak 0: his calm face; 2: a small "oh"; 6: happy
  if (seq == SEQ_FLY) {
    anim = holdAnim;
    f = t / max(1, holdMs * charPace / 100) % 8;
  } else if (seq == SEQ_TAKE) {  // a small dip as he catches it
    float s = sinf((float)M_PI * min(t, TAKE_MS) / TAKE_MS);
    dy = lroundf(3 * s), zoom = 256 + lroundf(12 * s);
  } else if (seq == SEQ_OPEN) {
    f = 2;
  } else if (seq == SEQ_READ) {
    f = t >= TICK_AT ? 6 : 0;
  } else {  // his own "done" frames, and a jump
    anim = ANIM_DONE;
    f = t / max(1, 90 * charPace / 100) % 8;
    if (t < JUMP_MS) dy = -lroundf(14 * sinf((float)M_PI * t / JUMP_MS));
  }
  loadAnim(anim);
  *frame = f;
  mascotAt(dy, zoom);
}

static void seqNext(int phase, uint32_t now) {
  seq = phase;
  seqAt = now;
  if (phase == SEQ_TAKE && batch > 1) {
    char b[8];
    snprintf(b, sizeof(b), "x%d", batch);
    say(batchText, b);
    show(batchChip, true);
  } else if (phase == SEQ_OPEN) {
    lv_obj_set_style_bg_opa(warmGlow, LV_OPA_TRANSP, 0);
    show(warmGlow, true);
  } else if (phase == SEQ_READ) {
    if (lead >= 0) flyerHide(flyer[lead]);  // the envelope goes, the letter is in front
    lead = -1;
    lv_obj_set_y(letter, 100);
  } else if (phase == SEQ_PARTY) {
    show(letter, false);
    show(tickLine, false);
    show(warmGlow, false);
    show(batchChip, false);
    lv_label_set_text(titleText, uiFrench ? "Termin\xC3\xA9 !" : "Done!");
    lv_obj_set_style_text_color(titleText, lv_color_hex(SWARM_GOLD), 0);
    lv_label_set_text(bodyText, heldBody);
    if (!(charFlags & CHAR_NO_CONFETTI)) {  // confetti from his middle, and four stars round him
      static const uint32_t colors[] = {0xFFD640, 0x5ADC78, 0x5AA9FF, 0xFF8CC8, 0xFF5050, 0xDE7C5A};
      for (int i = 0; i < 18; i++) {
        lv_anim_del(spark[i], fallCb);
        lv_obj_set_style_bg_color(spark[i], lv_color_hex(colors[i % 6]), 0);
        bitVx[i] = random(141) - 70, bitVy[i] = -50 - random(130), bitX[i] = bitY[i] = -999;
      }
      partyAt = now | 1;
    }
  }
}

static void seqTick(uint32_t now) {
  // the envelopes waiting: one at a time, a little apart; a session's joins the batch while it is open
  for (int i = 0; i < mailCount && now - lastLaunch >= LAUNCH_GAP; i++) {
    Mail &m = mail[i];
    if (m.kind == FLY_BATCH && !(seq == SEQ_FLY && batchOpen)) continue;
    int fi = 0;
    while (fi < FLYERS && flyer[fi].busy) fi++;
    if (fi == FLYERS) break;
    flyerLaunch(flyer[fi], m.x, m.y, m.hue, m.kind);
    if (m.kind == FLY_BATCH) batch++, lead = lead < 0 ? fi : lead;
    lastLaunch = now;
    memmove(mail + i, mail + i + 1, (--mailCount - i) * sizeof(Mail));
    break;
  }
  for (int i = 0; i < FLYERS; i++) {  // in flight
    Flyer &f = flyer[i];
    if (!f.busy || f.held) continue;
    float u = (now - f.start) / (float)f.ms;
    if (u >= 1) {
      for (auto d : f.trail) show(d, false);
      if (i == lead) f.held = true, batchOpen = false;  // the first of the batch stays; the others join it
      else flyerHide(f);
      continue;
    }
    int x, y;
    flyPath(f, u, x, y);
    bool tiny = f.kind == FLY_TINY;
    flyerDraw(f, x, y, tiny ? 8 : 14, tiny ? 6 : 10, false);
    for (int k = 0; k < 3; k++) {  // three dots behind it
      float uk = u - 0.11f * (k + 1);
      bool on = !tiny && uk > 0;
      if (on) flyPath(f, uk, x, y), lv_obj_set_pos(f.trail[k], x - 2, y - 2);
      reveal(f.trail[k], on);
    }
  }
  if (seq == SEQ_NONE) {
    for (int i = 0; i < mailCount; i++)  // envelopes kept for after the last sequence: another one
      if (mail[i].kind == FLY_BATCH) {
        if (faceBusy()) mail[i].kind = FLY_SOLO;
        else return swarmArm();
      }
    return;
  }
  uint32_t t = now - seqAt;
  Flyer *held = lead >= 0 ? &flyer[lead] : nullptr;
  switch (seq) {
    case SEQ_FLY: {
      bool flying = false;
      for (auto &f : flyer) flying |= f.busy && !f.held && f.kind == FLY_BATCH;
      if (held && held->held && !flying) seqNext(SEQ_TAKE, now);
      else if (!held && t > 3000) swarmRelease();  // no envelope ever left: give up
      break;
    }
    case SEQ_TAKE: {  // from beside him to his hands, growing
      float u = min(t, TAKE_MS) / (float)TAKE_MS;
      if (held) flyerDraw(*held, held->x1 + (HOLD_X - held->x1) * u, held->y1 + (HOLD_Y - held->y1) * u, 14 + 20 * u, 10 + 12 * u, false);
      if (t >= TAKE_MS) seqNext(SEQ_OPEN, now);
      break;
    }
    case SEQ_OPEN: {  // the flap goes up, the letter rises out of it, a warm light
      int sink = min(t, (uint32_t)300) * 5 / 300;
      if (held) flyerDraw(*held, HOLD_X, HOLD_Y + sink, 34, 22, t >= 200);
      if (t >= 200) {
        int y = HOLD_Y + 5 - 11 - (int)(min(t - 200, (uint32_t)400) * 14 / 400);
        if (y != lv_obj_get_y(letter)) lv_obj_set_y(letter, y);
        reveal(letter, true);
      }
      lv_opa_t opa = min(t, OPEN_MS) * 40 / OPEN_MS & ~7;  // up to 16 %, in a few steps
      if (opa != lv_obj_get_style_bg_opa(warmGlow, 0)) lv_obj_set_style_bg_opa(warmGlow, opa, 0);
      if (t >= OPEN_MS) seqNext(SEQ_READ, now);
      break;
    }
    case SEQ_READ:  // the letter in front, then a tick: all good
      reveal(letter, true);
      reveal(tickLine, t >= TICK_AT);
      if (t >= READ_MS) seqNext(SEQ_PARTY, now);
      break;
    case SEQ_PARTY:
      if (t >= PARTY_MS) swarmRelease();
      break;
  }
}

static void confettiTick(uint32_t now) {
  if (!partyAt) return;
  uint32_t t = now - partyAt;
  if (t >= CONFETTI_MS) return sparksOff();
  float s = t / 1000.0f;
  for (int i = 0; i < 18; i++) {
    int x = HOLD_X - 3 + (int)(bitVx[i] * s), y = 100 + (int)(bitVy[i] * s + 130 * s * s);
    if (x != bitX[i] || y != bitY[i]) bitX[i] = x, bitY[i] = y, lv_obj_set_pos(spark[i], x, y);
    reveal(spark[i], true);
  }
  for (int i = 0; i < 4; i++) {  // one after the other, twinkling
    bool on = t >= 90u * i;
    reveal(star[i], on);
    lv_opa_t opa = (t / 160 + i) % 2 ? LV_OPA_COVER : LV_OPA_50;
    if (on && opa != lv_obj_get_style_line_opa(star[i], 0)) lv_obj_set_style_line_opa(star[i], opa, 0);
  }
}

static int hop(uint32_t now, int amp, float phase) {  // a small hop, HOP_MS long
  return (int)(amp * fabsf(sinf(((now % HOP_MS) / (float)HOP_MS + phase) * (float)M_PI)) + 0.5f);
}

// From uiTick, every pass: shown only on the face, as it is; moved 50 times a second at most
static void swarmTick(uint32_t now) {
  bool on = uiPage == PAGE_FACE && !uiAsking && !sceneUp() && !lv_obj_has_flag(mascot, LV_OBJ_FLAG_HIDDEN);
  if (on != swarmOn) {
    swarmOn = on, swarmDirty = true;
    if (!on) swarmAbort();
  }
  for (auto &m : mini)
    if (m.id >= 0 && m.gone && now - m.gone > GONE_MS) m.id = -1, m.gone = 0, swarmPlace();  // its place is free
  if (swarmDirty) swarmDress();
  static uint32_t last = 0;
  if (!on || uiDark || uiShadeUp() || uiRingUp() || now - last < 20) return;
  last = now;
  for (int s = 0; s < SWARM_SLOTS; s++) {
    Mini &m = mini[s];
    if (!m.look) continue;
    int y = SLOT_Y[s] - miniH / 2 - (m.look == 1 ? hop(now, 4, s * 0.37f) : 0);
    if (y != m.y) m.y = y, lv_obj_set_y(m.img, y);
  }
  for (auto &a : agent) {
    if (a.slot < 0) continue;
    int y = SLOT_Y[a.slot] + 10 - agentH / 2 - (mini[a.slot].look == 1 ? hop(now, 3, a.slot * 0.37f + 0.5f * (a.k + 1)) : 0);
    if (y != a.y) a.y = y, lv_obj_set_y(a.img, y);
  }
  seqTick(now);
  confettiTick(now);
}
