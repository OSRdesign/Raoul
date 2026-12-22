// The whiteboard of the Freenove board: cards the hub composes (hub/whiteboard.py, docs/WHITEBOARD.md), drawn over
// whatever page is up, scrolled with a finger, and kept a while in a history that the Board app lists.
//   Frames: 'W' a card, RWB1: 'R' 'B' version (1) flags id:u16 nblocks:u8 title:str8, then each block as type:u8
//     len:u16 payload (strings are u8 or u16 lengths, then UTF-8). 'w' a piece of one of its pictures: id:u16 slot:u8
//     total:u32 offset:u32, then RGB565 big endian (as this LVGL draws it), the pieces in order. A card cut short,
//     malformed, not UTF-8 or with bytes after its last block is dropped whole, as the hub's own decoder would; a
//     block of a type not known here is skipped by its length; bytes left at the end of a known block are ignored.
//   History: the last WB_CARDS cards in PSRAM, their pictures with them, WB_CAP bytes at most in all; the oldest goes
//     first, never the one on screen. A card is kept as the bytes that came and read again whenever it is needed:
//     nothing decoded is kept. A card with the id of one kept takes its place; the one on screen is redrawn where it
//     was scrolled to. RAM only: a restart forgets them.
//   Drawing: every block is laid out as the hub's preview lays it out (Card._paint: the same offsets, row heights and
//     colours), so the preview is a fair judge of a card. Text is wrapped by LVGL at the preview's widths; the lines
//     counted for the layout are the ones LVGL draws (the same function, font, width and line pitch). The objects of
//     a block exist only while it is within a screen of the one shown (built as it comes near, deleted once two
//     screens away): the LVGL pool is shared with every page.
//   Touch: a finger going up or down drags the card, and on lifting it glides on as the Clock app's wheels do (their
//     constants); the ends stop it. Back (right from the left edge), the chevron in the header, or a pull down when
//     the card is already at its top closes it. The pull starts below the top edge: down from the top edge is still
//     the quick settings, which come over the card. Home closes it and goes home.
//   A card that comes opens at once, sliding up over the page, unless an alarm rings or a finger is on the quick
//     settings: then it waits in the history, unseen (a dot on the Board icon and on its row).
//   Chips: after a chips block's labels, a byte a chip may say what a tap does (an older hub sends none: they only
//     show). Its own acts, from a closed list, the board does: close the card, or open the Home, Notes, Clock or
//     Settings app (Weather: as its icon does, the hub's forecast). "The hub's" (a timer, an alarm, a pomodoro, words
//     for the brain: the hub alone knows which) sends E "chip <card> <n>", n counting the card's chips from 0; for the
//     Clock's, the hub answers with a 'k' frame (clockCommand), and the chip shows a tick, or a cross if the Clock could
//     not. A chip that does something is lit; under a tap it is pressed a moment. A tap counts while the card stands
//     still (one that stops it gliding does only that), not in its first half second, and not within 400 ms of the
//     last chip tapped; a finger that moves drags the card and taps nothing.
// Included by pages.h (Freenove only), after the Clock app, whose wheel constants and clockCommand it uses.
#pragma once

static uint32_t hueColor(int hue);  // swarm.h: a session's colour
static void uiBack(bool home);
static void uiWake();
static void boardClose();

// ---- the preview's geometry and colours (hub/whiteboard.py: HDR, TOP, LINE, the WRAP_ widths, COLOURS)
static const int WB_HDR = 26, WB_TOP = WB_HDR + 4, WB_LINE = 18, WB_BOTTOM = 8;
static const uint32_t WB_BG = 0x07090D, WB_CARD = 0x181C24, WB_RULE = 0x1E222C, WB_DISC = 0x262A38, WB_HI_ROW = 0x2C3450,
                      WB_BAR = 0x464C5C, WB_BULLET = 0xDE7C5A, WB_HI_TEXT = 0xFFD65A;
static const uint32_t WB_TONE[6] = {0xEBEEF5, 0x8C94A5, 0xB0C4FF, 0x5ADC78, 0xFFD65A, 0xFF8A8A};  // normal dim accent ok warn bad
static const uint32_t WB_TAP = 0x2C3450, WB_PRESSED = 0x3C4A88;  // a chip that does something; under the finger
enum : uint8_t { WB_NORMAL, WB_DIM, WB_ACCENT, WB_OK, WB_WARN, WB_BAD };
enum : uint8_t { WB_BODY, WB_STRONG, WB_BIG };  // the preview's font roles: 14, 16 and 24 px
enum : uint8_t { WB_TITLE = 1, WB_TEXT, WB_HEADING, WB_KV, WB_LIST, WB_STEPS, WB_TABLE, WB_IMAGE, WB_CHIPS, WB_DIVIDER, WB_SPACE };
static const int WB_CARDS = 5, WB_PICS = 3, WB_PIC_W = 300, WB_PIC_H = 160, WB_MAX_TEXT = 1600, WB_MAX_Y = 30000;
static const uint32_t WB_MAX_DOC = 16384, WB_CAP = 1024 * 1024;
// the scroll: the alarm wheel's speeds, in px of finger; a pull of WB_PULL px (or a flick down) closes the card
static const float WB_VMAX = PICK_VMAX * ED_PX, WB_VMIN = 3 * ED_PX;
static const int WB_PULL = 56, WB_FLICK = 600;
// what a chip does (hub/whiteboard.py ACT_CODES): nothing, ask the hub, or one of the board's own; any other byte: nothing
enum : uint8_t { WB_ACT_NONE, WB_ACT_HUB, WB_ACT_CLOSE, WB_ACT_HOME, WB_ACT_NOTES, WB_ACT_WEATHER, WB_ACT_CLOCK, WB_ACT_SETTINGS,
                 WB_ACTS };
static const int WB_CHIP_SLOP = 4;  // px around a chip that still count for it (half the gap between two)
static const uint32_t WB_CHIP_GAP = 400, WB_CHIP_SETTLE = 500, WB_PRESS_MS = 200, WB_SHOWN_MS = 1500;  // ms

// ---- reading a card: never past its end
struct WbStr { const uint8_t *p; uint16_t n; };
struct WbRd {  // a read that does not fit marks it bad, and gives zeros
  const uint8_t *p, *end;
  bool ok;
  WbRd(const uint8_t *from, size_t n) : p(from), end(from + n), ok(true) {}
  const uint8_t *take(size_t n) {
    if ((size_t)(end - p) < n) return ok = false, p = end, nullptr;
    p += n;
    return p - n;
  }
  uint8_t u8() { const uint8_t *b = take(1); return b ? b[0] : 0; }
  uint16_t u16() { const uint8_t *b = take(2); return b ? b[0] | b[1] << 8 : 0; }
  uint32_t u32() { const uint8_t *b = take(4); return b ? b[0] | b[1] << 8 | b[2] << 16 | (uint32_t)b[3] << 24 : 0; }
  WbStr str(size_t n) { const uint8_t *b = take(n); return {b, (uint16_t)(b ? n : 0)}; }
  WbStr s8() { return str(u8()); }
  WbStr s16() { return str(u16()); }
};

// well-formed UTF-8, as Python's decoder wants it (no overlong forms, no surrogates)
static bool wbUtf8(WbStr s) {
  for (size_t i = 0; i < s.n;) {
    uint8_t c = s.p[i++];
    if (c < 0x80) continue;
    int more = c >= 0xC2 && c <= 0xDF ? 1 : (c & 0xF0) == 0xE0 ? 2 : c >= 0xF0 && c <= 0xF4 ? 3 : 0;
    if (!more || s.n - i < (size_t)more) return false;
    uint32_t cp = c & (0x3F >> more);
    for (int k = 0; k < more; k++, i++) {
      if ((s.p[i] & 0xC0) != 0x80) return false;
      cp = cp << 6 | (s.p[i] & 0x3F);
    }
    if (more == 2 && (cp < 0x800 || (cp >= 0xD800 && cp <= 0xDFFF))) return false;
    if (more == 3 && (cp < 0x10000 || cp > 0x10FFFF)) return false;
  }
  return true;
}

static bool wbStrOk(WbRd &r, bool wide) {
  WbStr s = wide ? r.s16() : r.s8();
  return r.ok && wbUtf8(s);
}

static bool wbStrsOk(WbRd &r, int n, bool wide) {
  for (int i = 0; i < n; i++)
    if (!wbStrOk(r, wide)) return false;
  return r.ok;
}

// a known block's fields all there; what follows them is a newer field, ignored
static bool wbCheck(uint8_t type, WbRd r) {
  switch (type) {
    case WB_TITLE: return wbStrOk(r, true) && wbStrOk(r, false);
    case WB_TEXT: r.u8(); return wbStrOk(r, true);
    case WB_HEADING: return wbStrOk(r, false);
    case WB_KV: return wbStrsOk(r, 2 * r.u8(), false);
    case WB_LIST: r.u8(); return wbStrsOk(r, r.u8(), true);
    case WB_STEPS: return wbStrsOk(r, r.u8(), true);
    case WB_TABLE: {
      int cols = r.u8(), rows = r.u8();
      r.u8();
      r.take(cols);
      return wbStrsOk(r, cols * (rows + 1), false);
    }
    case WB_IMAGE: r.take(5); return wbStrOk(r, false);
    case WB_CHIPS: return wbStrsOk(r, r.u8(), false);
    case WB_SPACE: r.u8(); return r.ok;
    default: return true;  // a divider, or a type not known here
  }
}

struct WbHead { uint16_t id; uint8_t flags, n; WbStr title; const uint8_t *blocks; size_t left; };
static bool wbHeadOf(const uint8_t *doc, size_t len, WbHead &h) {
  WbRd r(doc, len);
  const uint8_t *m = r.take(3);
  if (!m || m[0] != 'R' || m[1] != 'B' || m[2] != 1) return false;
  h.flags = r.u8();
  h.id = r.u16();
  h.n = r.u8();
  h.title = r.s8();
  h.blocks = r.p;
  h.left = r.end - r.p;
  return r.ok;
}

struct WbBlock { uint8_t type; uint16_t len; const uint8_t *p; };
static bool wbNext(WbRd &r, WbBlock &b) {
  b.type = r.u8();
  b.len = r.u16();
  b.p = r.take(b.len);
  return r.ok;
}

static bool wbValid(const uint8_t *doc, size_t len) {
  WbHead h;
  if (len > WB_MAX_DOC || !wbHeadOf(doc, len, h) || !wbUtf8(h.title)) return false;
  WbRd r(h.blocks, h.left);
  WbBlock b;
  for (int i = 0; i < h.n; i++)
    if (!wbNext(r, b) || !wbCheck(b.type, WbRd(b.p, b.len))) return false;
  return r.p == r.end;
}

// ---- the history
struct WbPic { uint8_t *px; uint32_t total, got; lv_img_dsc_t dsc; };  // whole once got == total
struct WbKept { uint8_t *doc; uint16_t len, id; uint32_t seq, at; bool unseen; WbPic pic[WB_PICS]; };
static WbKept wbRing[WB_CARDS];
static uint32_t wbSeq = 0;
static int wbShown = -1, wbLeaving = -1;  // the card on screen; the one sliding away, its objects still up

static uint32_t wbUsed() {
  uint32_t n = 0;
  for (auto &k : wbRing) {
    if (k.doc) n += k.len;
    for (auto &p : k.pic) n += p.px ? p.total : 0;
  }
  return n;
}

static void wbFreePics(WbKept &k) {
  for (auto &p : k.pic) {
    if (p.px) lv_img_cache_invalidate_src(&p.dsc), free(p.px);
    p = WbPic();
  }
}

static void wbForget(WbKept &k) {
  wbFreePics(k);
  free(k.doc);
  k = WbKept();
}

// the oldest card that may go: not `keep`, not on screen, not sliding away
static bool wbEvict(int keep) {
  int old = -1;
  for (int i = 0; i < WB_CARDS; i++)
    if (wbRing[i].doc && i != keep && i != wbShown && i != wbLeaving && (old < 0 || wbRing[i].seq < wbRing[old].seq)) old = i;
  if (old >= 0) wbForget(wbRing[old]);
  return old >= 0;
}

static bool wbRoom(uint32_t need, int keep) {
  while (wbUsed() + need > WB_CAP)
    if (!wbEvict(keep)) return false;
  return true;
}

static int wbFind(uint16_t id) {
  for (int i = 0; i < WB_CARDS; i++)
    if (wbRing[i].doc && wbRing[i].id == id) return i;
  return -1;
}

static bool boardUnseen() {  // the Board icon's dot (launch.h)
  for (auto &k : wbRing)
    if (k.doc && k.unseen) return true;
  return false;
}

// ---- the card on screen: where its blocks are, and the objects of those near
// chips: a chips block's, chip0: the card's chips before it (a tap names a chip by its number in the card)
struct WbPlace { uint16_t off, len; uint8_t type; int16_t y, h; lv_obj_t *box; uint8_t chip0, chips; };
static WbPlace wbPlaces[255];
static int wbPlaceCount = 0, wbHeight = 0, wbDrawnTop = -1;
// the chip a tap lit: pressed, then ticked or crossed by the hub's answer, until `until`
enum : uint8_t { WB_LIT_NONE, WB_LIT_PRESSED, WB_LIT_DONE, WB_LIT_FAILED };
static struct { uint16_t card; uint8_t chip, look; uint32_t until; } wbLit;
static uint32_t wbChipTaken = 0, wbOpenedAt = 0;  // the last chip tap taken; when the card last slid up
static lv_obj_t *wbBox, *wbSheet, *wbBar, *wbHeader, *wbTitle, *wbSub;
static lv_style_t wbFont[3];
static char wbBuf[WB_MAX_TEXT + 1];

static const lv_font_t *wbFontOf(int role) { return role == WB_BIG ? &font24 : role == WB_STRONG ? &font16 : &font14; }

static const char *wbText(WbStr s) {  // a string of the card ended for LVGL; one too long is cut, on a character
  size_t n = min((size_t)s.n, (size_t)WB_MAX_TEXT);
  if (n < s.n)
    while (n && (s.p[n] & 0xC0) == 0x80) n--;
  if (n) memcpy(wbBuf, s.p, n);
  wbBuf[n] = 0;
  return wbBuf;
}

static int wbWidth(const char *s, const lv_font_t *f) { return lv_txt_get_width(s, strlen(s), f, 0, LV_TEXT_FLAG_NONE); }

// the lines LVGL wraps a body text into at width w: what its label draws, at the preview's line pitch
static int wbLines(const char *s, int w) {
  lv_point_t size;
  int lh = lv_font_get_line_height(&font14);
  lv_txt_get_size(&size, s, &font14, 0, WB_LINE - lh, w, LV_TEXT_FLAG_NONE);
  return max(1, (size.y + WB_LINE - lh) / WB_LINE);
}

static uint32_t wbTone(uint8_t code) {  // 0..5 the tones, 0x11..0x16 a session's colour (the swarm's), else normal
  if (code < 6) return WB_TONE[code];
  return code > 0x10 && code <= 0x16 ? hueColor(code - 0x11) : WB_TONE[WB_NORMAL];
}

// a label at the preview's (x, y), w wide: wrapped into `lines` lines, or with 0 one line, cut with dots. LVGL puts
// the baseline higher in the line than the preview's font does (Segoe UI): DY brings it down to the same place.
static lv_obj_t *wbLabel(lv_obj_t *in, int x, int y, int w, int role, uint32_t color, const char *s, int lines = 0,
                         lv_text_align_t align = LV_TEXT_ALIGN_LEFT) {
  static const int DY[3] = {2, 2, 4};
  lv_obj_t *l = lv_label_create(in);
  lv_obj_remove_style_all(l);
  lv_obj_add_style(l, &wbFont[role], 0);
  if (color != WB_TONE[WB_NORMAL]) lv_obj_set_style_text_color(l, lv_color_hex(color), 0);
  if (align != LV_TEXT_ALIGN_LEFT) lv_obj_set_style_text_align(l, align, 0);
  lv_label_set_long_mode(l, lines ? LV_LABEL_LONG_WRAP : LV_LABEL_LONG_DOT);
  lv_obj_set_pos(l, x, y + DY[role]);
  lv_obj_set_size(l, max(w, 1), lines ? lines * WB_LINE : lv_font_get_line_height(wbFontOf(role)));
  lv_label_set_text(l, s);
  return l;
}

static void wbNumber(lv_obj_t *in, int x, int y, int n) {  // a numbered disc, 18 px; a pill when the number is wider
  char s[8];
  snprintf(s, sizeof(s), "%d", n);
  int w = max(18, wbWidth(s, &font14) + 6);
  panel(in, x, y, w, 18, WB_DISC, 9);
  wbLabel(in, x, y, w, WB_BODY, WB_TONE[WB_ACCENT], s, 0, LV_TEXT_ALIGN_CENTER);
}

// A chips block: pills in rows, as the preview's _paint has them; the act of each after all the labels (none: they only
// show). With a box (in) they are made, the one a tap lit as it is lit (chip0: the card's chips before this block).
// With hit, which chip that does something is under (hx, hy), a few px around it counting: its number in the block
// and its act, else *hit stays -1. Returns the block's height.
static int wbChips(WbRd r, const WbKept *k, int chip0, lv_obj_t *in, int hx = 0, int hy = 0, int *hit = nullptr,
                   uint8_t *hitAct = nullptr) {
  const int W = SCREEN_W;
  int count = r.u8(), n = min(count, 4), x = 12, y = 0;
  WbStr label[4];
  for (int i = 0; i < count; i++) {
    WbStr s = r.s8();
    if (i < n) label[i] = s;
  }
  const uint8_t *acts = r.take(count);  // a byte a chip, if there
  for (int i = 0; i < n; i++) {
    const char *s = wbText(label[i]);
    uint8_t act = acts && acts[i] < WB_ACTS ? acts[i] : WB_ACT_NONE;
    int tw = min(wbWidth(s, &font14), W - 24 - 22), w = tw + 22;
    if (x > 12 && x + w > W - 12) x = 12, y += 36;
    if (in) {
      uint8_t look = k && wbLit.look && wbLit.card == k->id && wbLit.chip == chip0 + i ? wbLit.look : WB_LIT_NONE;
      panel(in, x, y, w, 28, !act ? WB_DISC : look == WB_LIT_PRESSED ? WB_PRESSED : WB_TAP, 14);
      if (look == WB_LIT_DONE || look == WB_LIT_FAILED)  // the Clock did it, or could not
        wbLabel(in, x, y + 4, w, WB_BODY, WB_TONE[look == WB_LIT_DONE ? WB_OK : WB_BAD],
                look == WB_LIT_DONE ? LV_SYMBOL_OK : LV_SYMBOL_CLOSE, 0, LV_TEXT_ALIGN_CENTER);
      else
        wbLabel(in, x + 11, y + 4, tw, WB_BODY, WB_TONE[WB_ACCENT], s, 0, LV_TEXT_ALIGN_CENTER);
    }
    if (hit && act && hx >= x - WB_CHIP_SLOP && hx < x + w + WB_CHIP_SLOP && hy >= y - WB_CHIP_SLOP &&
        hy < y + 28 + WB_CHIP_SLOP)
      *hit = i, *hitAct = act;
    x += w + 8;
  }
  return y + 38;
}

// One block, laid out from the top of its own box as the preview's _paint lays it out; with a box (in) its objects
// are made too. Returns its height. Rows, items and chips stop at the hub's limits, which a card from it never passes.
static int wbBlock(uint8_t type, WbRd r, const WbKept *k, lv_obj_t *in, int chip0 = 0) {
  const int W = SCREEN_W, VAL_W = (W - 40) * 6 / 10;
  switch (type) {
    case WB_TITLE:
      if (in) wbLabel(in, 12, 0, W - 24, WB_BIG, WB_TONE[WB_NORMAL], wbText(r.s16()));
      return 34;
    case WB_TEXT: {
      uint32_t color = wbTone(r.u8());
      const char *s = wbText(r.s16());
      int n = wbLines(s, W - 24);
      if (in) wbLabel(in, 12, 0, W - 24, WB_BODY, color, s, n);
      return n * WB_LINE + 4;
    }
    case WB_HEADING:
      if (in) wbLabel(in, 12, 2, W - 24, WB_STRONG, WB_TONE[WB_ACCENT], wbText(r.s8()));
      return 26;
    case WB_KV: {  // keys dim on the left, values right-aligned
      int n = min((int)r.u8(), 8);
      if (in) panel(in, 10, 0, W - 20, n * 26 + 8, WB_CARD, 10);
      for (int i = 0; i < n && in; i++) {
        WbStr key = r.s8();
        const char *v = wbText(r.s8());
        int vw = min(wbWidth(v, &font16), VAL_W);
        wbLabel(in, W - 20 - VAL_W, 6 + i * 26, VAL_W, WB_STRONG, WB_TONE[WB_NORMAL], v, 0, LV_TEXT_ALIGN_RIGHT);
        wbLabel(in, 20, 8 + i * 26, W - 52 - vw, WB_BODY, WB_TONE[WB_DIM], wbText(key));
      }
      return n * 26 + 16;
    }
    case WB_LIST:
    case WB_STEPS: {  // bullets or numbers; steps each in a card of its own, with its number
      bool steps = type == WB_STEPS, numbered = steps || (r.u8() & 1);
      int n = min((int)r.u8(), steps ? 12 : 20), y = 0;
      for (int i = 0; i < n; i++) {
        const char *s = wbText(r.s16());
        int lines = wbLines(s, steps ? W - 64 : W - 50);
        if (in && steps) {
          panel(in, 10, y, W - 20, WB_LINE * lines + 14, WB_CARD, 10);
          wbNumber(in, 18, y + 8, i + 1);
          wbLabel(in, 44, y + 7, W - 64, WB_BODY, WB_TONE[WB_NORMAL], s, lines);
        } else if (in) {
          if (numbered) wbNumber(in, 12, y, i + 1);
          else panel(in, 16, y + 8, 6, 6, WB_BULLET, 3);
          wbLabel(in, 38, y, W - 50, WB_BODY, WB_TONE[WB_NORMAL], s, lines);
        }
        y += lines * WB_LINE + (steps ? 20 : 8);
      }
      return steps ? y : y + 6;
    }
    case WB_TABLE: {  // columns in percent of 288 px (0: an equal share of what is left), a row lit, its first cell gold
      int cols = r.u8(), rows = min((int)r.u8(), 12), hi = r.u8();
      const uint8_t *ws = r.take(cols);
      if (in && ws) {
        int sum = 0, open = 0, shown = min(cols, 4);
        for (int i = 0; i < cols; i++) sum += ws[i], open += !ws[i];
        float share = open ? (100 - sum) / (float)open : 0, px[4], xs[4], x = 16;
        for (int i = 0; i < shown; i++) px[i] = (W - 32) * (ws[i] ? ws[i] : share) / 100, xs[i] = x, x += px[i];
        panel(in, 10, 0, W - 20, 24 + rows * 26 + 6, WB_CARD, 10);
        for (int i = 0; i < cols; i++) {
          WbStr s = r.s8();
          if (i < shown) wbLabel(in, (int)xs[i], 4, (int)(px[i] - 6), WB_BODY, WB_TONE[WB_DIM], wbText(s));
        }
        for (int row = 0, yy = 26; row < rows; row++, yy += 26) {
          bool lit = row == hi;
          if (lit) panel(in, 14, yy - 2, W - 28, 24, WB_HI_ROW, 8);
          for (int i = 0; i < cols; i++) {
            WbStr s = r.s8();
            if (i < shown)
              wbLabel(in, (int)xs[i], lit ? yy - 1 : yy, (int)(px[i] - 6), lit ? WB_STRONG : WB_BODY,
                      lit && !i ? WB_HI_TEXT : WB_TONE[WB_NORMAL], wbText(s));
          }
        }
      }
      return 24 + rows * 26 + 14;
    }
    case WB_IMAGE: {  // the picture once whole, a placeholder until then; centred, its caption under it
      int slot = r.u8(), w = r.u16(), h = r.u16();
      WbStr caption = r.s8();
      if (w < 1 || h < 1 || w > WB_PIC_W || h > WB_PIC_H) return 0;
      if (in) {
        int x = (W - w) / 2;
        const WbPic *p = k && slot < WB_PICS ? &k->pic[slot] : nullptr;
        if (p && p->px && p->got == p->total && p->total == (uint32_t)w * h * 2) {
          lv_obj_t *img = lv_img_create(in);
          lv_img_set_src(img, &p->dsc);
          lv_obj_set_pos(img, x, 0);
        } else {
          panel(in, x, 0, w, h, WB_CARD, 10);
          char s[24];
          snprintf(s, sizeof(s), "image %dx%d", w, h);
          wbLabel(in, 0, h / 2 - 9, W, WB_BODY, WB_TONE[WB_DIM], s, 0, LV_TEXT_ALIGN_CENTER);
        }
        if (caption.n) wbLabel(in, 12, h + 4, W - 24, WB_BODY, WB_TONE[WB_DIM], wbText(caption));
      }
      return h + 8 + (caption.n ? WB_LINE + 2 : 0);
    }
    case WB_CHIPS: return wbChips(r, k, chip0, in);
    case WB_DIVIDER:
      if (in) panel(in, 12, 6, W - 24, 1, WB_RULE, 0);
      return 13;
    case WB_SPACE: return r.u8();
    default: return 0;
  }
}

// where each block of the card on screen goes, from WB_TOP down; nothing is built here
static void wbLayout() {
  const WbKept &k = wbRing[wbShown];
  WbHead h;
  int y = WB_TOP, chips = 0;
  wbPlaceCount = 0;
  if (wbHeadOf(k.doc, k.len, h)) {
    WbRd r(h.blocks, h.left);
    WbBlock b;
    for (int i = 0; i < h.n && wbNext(r, b); i++) {
      int bh = wbBlock(b.type, WbRd(b.p, b.len), &k, nullptr);
      if (y + bh > WB_MAX_Y) break;  // past what LVGL's coordinates hold: never with the hub's 16 KB
      int n = b.type == WB_CHIPS && b.len ? min((int)b.p[0], 4) : 0;
      wbPlaces[wbPlaceCount++] = {(uint16_t)(b.p - k.doc), b.len, b.type, (int16_t)y, (int16_t)bh, nullptr,
                                  (uint8_t)min(chips, 255), (uint8_t)n};
      y += bh;
      chips += n;
    }
  }
  wbHeight = y + WB_BOTTOM;
}

static void wbBuild(WbPlace &p) {
  const WbKept &k = wbRing[wbShown];
  p.box = lv_obj_create(wbSheet);
  lv_obj_remove_style_all(p.box);
  lv_obj_clear_flag(p.box, LV_OBJ_FLAG_SCROLLABLE);
  lv_obj_set_pos(p.box, 0, p.y);
  lv_obj_set_size(p.box, SCREEN_W, p.h);
  wbBlock(p.type, WbRd(k.doc + p.off, p.len), &k, p.box, p.chip0);
}

static void wbClean() {  // every block's objects gone
  lv_obj_clean(wbSheet);
  for (int i = 0; i < wbPlaceCount; i++) wbPlaces[i].box = nullptr;
}

// the objects of the blocks within a screen of the one shown are made; those two screens away, deleted
static void wbWindow(int top) {
  for (int i = 0; i < wbPlaceCount; i++) {
    WbPlace &p = wbPlaces[i];
    int y0 = p.y, y1 = p.y + p.h;
    if (!p.box && p.h > 0 && y1 > top - SCREEN_H && y0 < top + 2 * SCREEN_H) wbBuild(p);
    else if (p.box && (y1 < top - 2 * SCREEN_H || y0 > top + 3 * SCREEN_H)) lv_obj_del(p.box), p.box = nullptr;
  }
}

static int wbPyRound(float q) {  // Python's round(): halves to the even number
  int r = (int)floorf(q + 0.5f);
  return r - q == 0.5f && (r & 1) ? r - 1 : r;
}

// the header's "n / pages" and the scroll bar, as the preview has them
static void wbChrome(int top) {
  const int H = SCREEN_H, page = H - WB_HDR;
  char sub[24] = "";
  bool more = wbHeight > H;
  if (more) {
    int pages = (wbHeight - WB_HDR + page - 1) / page;
    snprintf(sub, sizeof(sub), "%d / %d", top >= wbHeight - H ? pages : min(pages, 1 + wbPyRound((float)top / page)), pages);
    float bar = max(20.0f, (float)page * page / (wbHeight - WB_HDR));
    lv_obj_set_height(wbBar, (int)lroundf(bar));
    lv_obj_set_y(wbBar, WB_HDR + 4 + (int)lroundf((page - 8 - bar) * top / (wbHeight - H)));
  }
  reveal(wbBar, more);
  say(wbSub, sub);
  static int titleW = -1;
  int w = SCREEN_W - 56 - (*sub ? wbWidth(sub, &font14) : 0);  // the preview's 20 px between them, and the chevron
  if (w != titleW) titleW = w, lv_obj_set_width(wbTitle, w);
}

// ---- the scroll: pos follows the finger (wbAim), then eases out where it glides to (the Clock app's wheels)
enum : uint8_t { WB_STILL, WB_HELD, WB_EASE };
static uint8_t wbMode = WB_STILL;
static float wbPos = 0, wbAim = 0, wbFrom = 0, wbTo = 0, wbGrabPos = 0;
static int wbGrab = 0, wbGrabX0 = -1, wbGrabY0 = -1, wbPull = 0;  // wbPull: px the card is pulled down off the screen
static bool wbPullable = false;
static uint32_t wbT0 = 0, wbMs = 1, wbHeld = 0, wbTicked = 0;

static float wbMost() { return (float)max(0, wbHeight - SCREEN_H); }

static void wbEase(float to, uint32_t ms) {
  wbFrom = wbPos, wbTo = constrain(to, 0.0f, wbMost());
  wbT0 = millis(), wbMs = max(ms, (uint32_t)1);
  wbMode = WB_EASE;
}

// let go at v px/s (the card's way): it goes on as far as the finger would in PICK_GLIDE_S, starting as fast
static void wbRelease(float v) {
  v = constrain(v, -WB_VMAX, WB_VMAX);
  float to = constrain(wbAim + v * PICK_GLIDE_S, 0.0f, wbMost()), d = fabsf(to - wbPos);
  if (fabsf(v) < WB_VMIN || d < 1) return wbEase(wbAim, PICK_SNAP_MS);
  wbEase(to, constrain((uint32_t)(3000 * d / fabsf(v)), PICK_GLIDE_MIN, PICK_GLIDE_MAX));
}

static void wbGone(lv_anim_t *) {
  if (boardOpen) return;  // opened again on its way down
  show(wbBox, false);
  wbClean();
  wbLeaving = -1;
}

static void wbSlide(int to, uint32_t ms) {  // the whole card, up over the page or down off it
  lv_anim_del(wbBox, fallCb);
  int from = lv_obj_get_style_y(wbBox, 0);  // as last set: the coordinates follow at the next refresh
  if (from == to) return to >= SCREEN_H ? wbGone(nullptr) : (void)0;
  lv_anim_t a;
  lv_anim_init(&a);
  lv_anim_set_var(&a, wbBox);
  lv_anim_set_exec_cb(&a, fallCb);  // it sets y
  lv_anim_set_values(&a, from, to);
  lv_anim_set_time(&a, ms);
  lv_anim_set_path_cb(&a, to ? lv_anim_path_ease_in : lv_anim_path_ease_out);
  if (to >= SCREEN_H) lv_anim_set_ready_cb(&a, wbGone);
  lv_anim_start(&a);
}

static void wbMove() {  // the sheet where pos says, and what it needs around it
  int top = (int)lroundf(wbPos);
  if (top != wbDrawnTop) {
    wbDrawnTop = top;
    lv_obj_set_y(wbSheet, -top);
    wbChrome(top);
  }
  wbWindow(top);
}

static void boardClose() {
  if (!boardOpen) return;
  boardOpen = false;
  wbLeaving = wbShown, wbShown = -1;
  wbMode = WB_STILL, wbPull = 0;
  wbSlide(SCREEN_H, 180);
  uiLight();
}

// the card in that slot on screen; keep: it was on screen already, and stays where it was scrolled
static void wbOpen(int slot, bool keep) {
  wbClean();  // whatever card had objects up
  wbLeaving = -1;
  wbShown = slot;
  WbKept &k = wbRing[slot];
  k.unseen = false;
  wbLayout();
  lv_obj_set_height(wbSheet, wbHeight);
  if (!keep) wbMode = WB_STILL, wbPos = wbAim = 0;
  wbPos = constrain(wbPos, 0.0f, wbMost());
  WbHead h;
  wbHeadOf(k.doc, k.len, h);
  say(wbTitle, wbText(h.title));
  wbDrawnTop = -1;
  wbMove();
  if (!boardOpen || !keep) wbPull = 0, wbSlide(0, 220), wbOpenedAt = millis();
  boardOpen = true;
  wbTicked = millis();
  show(wbBox, true);
  show(statusBox, false);  // the signal and the battery would sit on the header
  uiWake();
  uiLight();
}

// ---- frames from the hub
static void boardCard(const uint8_t *buf, uint32_t len) {
  if (!wbValid(buf, len)) return;
  WbHead h;
  wbHeadOf(buf, len, h);
  int slot = wbFind(h.id);
  bool live = slot >= 0 && slot == wbShown;  // the card on screen, new data: redrawn where it is
  if (slot >= 0) {  // its place is taken; its objects go first, they may show its pictures
    if (slot == wbShown || slot == wbLeaving) wbClean();
    wbForget(wbRing[slot]);
  } else {
    for (int i = 0; i < WB_CARDS && slot < 0; i++)
      if (!wbRing[i].doc) slot = i;
    if (slot < 0 && wbEvict(-1))
      for (int i = 0; i < WB_CARDS && slot < 0; i++)
        if (!wbRing[i].doc) slot = i;
  }
  uint8_t *doc = slot >= 0 && wbRoom(len, slot) ? (uint8_t *)ps_malloc(len) : nullptr;
  if (!doc) {  // no room: the card on screen, if it was this one, has nothing left to show
    if (live) boardOpen = false, wbShown = -1, wbPlaceCount = 0, lv_obj_set_y(wbBox, SCREEN_H), show(wbBox, false);
    return;
  }
  memcpy(doc, buf, len);
  WbKept &k = wbRing[slot];
  k.doc = doc, k.len = len, k.id = h.id, k.seq = ++wbSeq, k.at = millis(), k.unseen = true;
  if (live) return wbOpen(slot, true);
  if (clockRinging || (shadeOpen && uiFinger)) return;  // it waits in the history, unseen
  shadeClose();
  wbOpen(slot, false);
}

// the size of the picture in that slot, from its image block
static bool wbPicSize(const WbKept &k, int slot, int *w, int *h) {
  WbHead hd;
  if (!wbHeadOf(k.doc, k.len, hd)) return false;
  WbRd r(hd.blocks, hd.left);
  WbBlock b;
  for (int i = 0; i < hd.n && wbNext(r, b); i++) {
    if (b.type != WB_IMAGE) continue;
    WbRd f(b.p, b.len);
    int s = f.u8();
    *w = f.u16(), *h = f.u16();
    if (f.ok && s == slot) return *w >= 1 && *h >= 1 && *w <= WB_PIC_W && *h <= WB_PIC_H;
  }
  return false;
}

static void wbRedo(int slot) {  // the card on screen: its picture in that slot drawn again (whole, or a placeholder)
  const WbKept &k = wbRing[wbShown];
  for (int i = 0; i < wbPlaceCount; i++) {
    WbPlace &p = wbPlaces[i];
    if (p.type == WB_IMAGE && p.box && p.len && k.doc[p.off] == slot) lv_obj_del(p.box), p.box = nullptr;
  }
  if (boardOpen) wbWindow(wbDrawnTop);
}

static void boardPicture(const uint8_t *buf, uint32_t len) {
  if (len <= 11) return;
  WbRd r(buf, len);
  int id = r.u16(), slot = r.u8(), i = wbFind(id), w, h;
  uint32_t total = r.u32(), off = r.u32(), n = len - 11;
  if (i < 0 || slot >= WB_PICS) return;  // a card no longer kept
  WbKept &k = wbRing[i];
  if ((k.doc[3] & 1) || !wbPicSize(k, slot, &w, &h) || total != (uint32_t)w * h * 2) return;  // deflated: not yet
  WbPic &p = k.pic[slot];
  if (off == 0) {  // a picture begins (again)
    if (!p.px && (!wbRoom(total, i) || !(p.px = (uint8_t *)ps_malloc(total)))) return;
    p.total = total, p.got = 0;
    lv_img_cache_invalidate_src(&p.dsc);
    if (i == wbShown) wbRedo(slot);  // its placeholder until it is whole again
  }
  if (!p.px || off != p.got || n > p.total - off) return;  // out of order, or too long: dropped
  memcpy(p.px + off, buf + 11, n);
  p.got += n;
  if (p.got < p.total) return;
  p.dsc = lv_img_dsc_t();
  p.dsc.header.cf = LV_IMG_CF_TRUE_COLOR;
  p.dsc.header.w = w, p.dsc.header.h = h;
  p.dsc.data_size = p.total;
  p.dsc.data = p.px;
  if (i == wbShown) wbRedo(slot);
}

// ---- touch, while the card is up (pages.h hands every gesture over)
static uint8_t boardSlideAt(int dx, int dy) { return abs(dy) >= abs(dx) ? 2 : 0; }  // main.cpp: up and down drags it

static void wbDrag(const Touched &t) {
  if (wbMode != WB_HELD || t.x0 != wbGrabX0 || t.y0 != wbGrabY0) {  // caught where it is, gliding or not
    wbMode = WB_HELD;
    wbGrabPos = wbPos, wbGrab = t.y, wbGrabX0 = t.x0, wbGrabY0 = t.y0;
    wbPullable = wbPos < 0.5f;
  }
  float aim = wbGrabPos - (t.y - wbGrab);
  int pull = wbPullable && aim < 0 ? (int)-aim : 0;  // already at its top: the card comes down with the finger
  if (pull != wbPull) wbPull = pull, lv_anim_del(wbBox, fallCb), lv_obj_set_y(wbBox, pull);
  wbAim = constrain(aim, 0.0f, wbMost());
  wbHeld = millis();
  if (t.kind != G_DROP) return;
  if (wbPull > WB_PULL || (wbPull > 16 && t.v > WB_FLICK)) return boardClose();
  if (wbPull) wbPull = 0, wbSlide(0, PICK_SNAP_MS);
  wbRelease(-t.v);
}

// ---- chips that do something (the card on screen)
// the chip under (x, y) on the screen that does something, a few px around it counting: its number in the card, its act
static bool wbChipAt(int x, int y, int *chip, uint8_t *act) {
  if (wbShown < 0 || y < WB_HDR) return false;  // the header is over the sheet
  const WbKept &k = wbRing[wbShown];
  int sy = y + wbDrawnTop;
  for (int i = 0; i < wbPlaceCount; i++) {
    const WbPlace &p = wbPlaces[i];
    if (!p.chips || sy < p.y - WB_CHIP_SLOP || sy >= p.y + p.h + WB_CHIP_SLOP) continue;
    int hit = -1;
    wbChips(WbRd(k.doc + p.off, p.len), &k, p.chip0, nullptr, x, sy - p.y, &hit, act);
    if (hit >= 0) return *chip = p.chip0 + hit, true;
  }
  return false;
}

// the chips blocks of the card on screen drawn again: a chip's look changed
static void wbChipsRedo() {
  if (!boardOpen || wbShown < 0) return;
  for (int i = 0; i < wbPlaceCount; i++)
    if (wbPlaces[i].chips && wbPlaces[i].box) lv_obj_del(wbPlaces[i].box), wbPlaces[i].box = nullptr;
  wbWindow(wbDrawnTop);
}

// that chip of that card looks pressed, ticked or crossed for ms (then as it was); WB_LIT_NONE: as it was at once
static void wbLight(uint16_t card, int chip, uint8_t look, uint32_t ms) {
  bool shown = boardOpen && wbShown >= 0 && wbRing[wbShown].id == card;
  bool was = wbLit.look && boardOpen && wbShown >= 0 && wbRing[wbShown].id == wbLit.card;
  wbLit.card = card, wbLit.chip = (uint8_t)chip, wbLit.look = look, wbLit.until = millis() + ms;
  if (shown || was) wbChipsRedo();
}

// a tap on a chip that does something: pressed at once; the hub's act asked of the hub, the board's own done here.
// Not while the card slides or is pulled, not in its first half second up, not within 400 ms of the last chip.
static void wbChipTapped(const Touched &t) {
  int chip;
  uint8_t act;
  uint32_t now = millis();
  if (wbPull || lv_anim_get(wbBox, fallCb) || now - wbOpenedAt < WB_CHIP_SETTLE || !wbChipAt(t.x, t.y, &chip, &act)) return;
  if (wbChipTaken && now - wbChipTaken < WB_CHIP_GAP) return;
  wbChipTaken = now;
  uint16_t id = wbRing[wbShown].id;
  wbLight(id, chip, WB_LIT_PRESSED, WB_PRESS_MS);
  if (act == WB_ACT_HUB) {
    char msg[24];
    snprintf(msg, sizeof(msg), "chip %u %d", (unsigned)id, chip);
    return uiSend(msg);  // the hub alone knows what: a 'k' frame (boardClock) may come back
  }
  boardClose();  // the board's own: the card goes, and maybe an app comes
  if (act == WB_ACT_WEATHER) uiSend("forecast 1");  // as the launcher's Weather icon: the hub's forecast
  else if (act != WB_ACT_CLOSE)
    uiTurnTo(act == WB_ACT_HOME ? PAGE_HOME : act == WB_ACT_NOTES ? PAGE_NOTES : act == WB_ACT_CLOCK ? PAGE_ALARMS
                                                                                                    : PAGE_SETTINGS);
}

// frame 'k', the hub's answer to a chip: "what\targ\tname\tcard\tchip" for the Clock app; the chip (if the card is
// still kept) ticks if it was done, or shows a cross if the Clock could not (full, or a break going on)
static void boardClock(char *msg) {
  char *p = msg, *what = field(p, '\t'), *arg = field(p, '\t'), *name = field(p, '\t'), *card = field(p, '\t');
  char *chip = field(p, '\t');
  bool done = clockCommand(what, arg, name);
  if (*card && *chip && wbFind(atoi(card)) >= 0) wbLight(atoi(card), atoi(chip), done ? WB_LIT_DONE : WB_LIT_FAILED, WB_SHOWN_MS);
}

static void boardTouched(const Touched &t) {
  switch (t.kind) {
    case G_DRAG: case G_DROP: return wbDrag(t);
    case G_BACK: return boardClose();
    case G_HOME: boardClose(); return uiBack(true);
    case G_SHADE: return shadeShow();  // over the card
    case G_UP: case G_DOWN:  // a swipe that set off from the left edge: a screen at a time
      return wbEase((wbMode == WB_EASE ? wbTo : wbPos) + (t.kind == G_UP ? 1 : -1) * (SCREEN_H - WB_HDR), PICK_SWIPE_MS);
    case G_TAP:
      if (t.x >= SCREEN_W - 48 && t.y >= 0 && t.y < WB_HDR + 8) return boardClose();  // the chevron
      if (wbMode == WB_EASE) wbMode = WB_STILL;  // a tap stops it gliding, and does nothing else
      else if (t.x >= 0) wbChipTapped(t);
      return;
    default: return;
  }
}

// every loop: the scroll moves, the objects follow it; a card being read keeps the page, as a note being heard does
static void boardTick() {
  if (wbLit.look && (int32_t)(millis() - wbLit.until) >= 0) wbLight(wbLit.card, wbLit.chip, WB_LIT_NONE, 0);  // as it was
  if (!boardOpen) return;
  uint32_t now = millis(), dt = now - wbTicked;
  wbTicked = now;
  uiActive = now;
  if (wbMode == WB_HELD) {
    if (!uiFinger && now - wbHeld > 200) {  // its G_DROP never came (a scene, the ring took it)
      if (wbPull) wbPull = 0, wbSlide(0, PICK_SNAP_MS);
      wbRelease(0);
    } else {
      wbPos += (wbAim - wbPos) * min(1.0f, dt / (dt + PICK_FOLLOW_MS));
    }
  }
  if (wbMode == WB_EASE) {
    float u = min(1.0f, (now - wbT0) / (float)wbMs), e = 1 - (1 - u) * (1 - u) * (1 - u);
    wbPos = wbFrom + (wbTo - wbFrom) * e;
    if (u >= 1) wbPos = wbTo, wbMode = WB_STILL;
  }
  wbPos = constrain(wbPos, 0.0f, wbMost());
  wbMove();
}

// the hub's status line: cards kept and their bytes; the LVGL pool used, and its largest free block
static int boardStatus(char *out, size_t n) {
  lv_mem_monitor_t m;
  lv_mem_monitor(&m);
  int kept = 0;
  for (auto &k : wbRing) kept += k.doc != nullptr;
  return snprintf(out, n, " wb=%d,%u lv=%u,%u", kept, (unsigned)wbUsed(), (unsigned)(m.total_size - m.free_size),
                  (unsigned)m.free_biggest_size);
}

// ---- the Board app (PAGE_BOARD): the cards kept, newest first; a tap opens one
static const int WB_ROW_Y = 28, WB_ROW_H = 36, WB_ROW_STEP = 39;  // five rows, clear of the bottom edge
struct WbRowView { lv_obj_t *box, *dot, *name, *age; };
static WbRowView wbRowView[WB_CARDS];
static lv_obj_t *wbListTitle, *wbEmpty;

static int wbOrder(int *slots) {  // the slots kept, newest first
  int n = 0;
  for (int i = 0; i < WB_CARDS; i++) {
    if (!wbRing[i].doc) continue;
    int j = n++;
    for (; j > 0 && wbRing[slots[j - 1]].seq < wbRing[i].seq; j--) slots[j] = slots[j - 1];
    slots[j] = i;
  }
  return n;
}

static void drawBoardList() {
  say(wbListTitle, uiFrench ? "Tableau" : "Board");
  int order[WB_CARDS], n = wbOrder(order);
  for (int i = 0; i < WB_CARDS; i++) {
    WbRowView &v = wbRowView[i];
    reveal(v.box, i < n);
    if (i >= n) continue;
    const WbKept &k = wbRing[order[i]];
    WbHead h;
    wbHeadOf(k.doc, k.len, h);
    say(v.name, h.title.n ? wbText(h.title) : "-");
    reveal(v.dot, k.unseen);
    uint32_t s = (millis() - k.at) / 1000;
    char b[24];
    if (s < 60) strlcpy(b, uiFrench ? "à l'instant" : "now", sizeof(b));
    else if (s < 3600) snprintf(b, sizeof(b), "%u min", (unsigned)(s / 60));
    else snprintf(b, sizeof(b), "%u h", (unsigned)(s / 3600));
    say(v.age, b);
  }
  say(wbEmpty, n ? "" : uiFrench ? "Rien pour l'instant" : "Nothing yet");
}

static void boardListTapped(const Touched &t) {
  int order[WB_CARDS], n = wbOrder(order), i = (t.y - WB_ROW_Y) / WB_ROW_STEP;
  if (t.x < 0 || t.y < WB_ROW_Y || i >= n) return;
  wbOpen(order[i], false);
  drawBoardList();  // its dot goes
}

static void boardBegin() {
  for (int i = 0; i < 3; i++) {  // the three fonts, shared by every label of a card
    lv_style_init(&wbFont[i]);
    lv_style_set_text_font(&wbFont[i], wbFontOf(i));
    lv_style_set_text_color(&wbFont[i], lv_color_hex(WB_TONE[WB_NORMAL]));
  }
  lv_style_set_text_line_space(&wbFont[WB_BODY], WB_LINE - lv_font_get_line_height(&font14));
  wbBox = panel(lv_scr_act(), 0, SCREEN_H, SCREEN_W, SCREEN_H, WB_BG, 0);  // over the pages, under the quick settings
  wbSheet = lv_obj_create(wbBox);  // the whole card, moved up and down
  lv_obj_remove_style_all(wbSheet);
  lv_obj_clear_flag(wbSheet, LV_OBJ_FLAG_SCROLLABLE);
  lv_obj_set_size(wbSheet, SCREEN_W, SCREEN_H);
  wbBar = panel(wbBox, SCREEN_W - 5, WB_HDR + 4, 3, 20, WB_BAR, 2);
  wbHeader = panel(wbBox, 0, 0, SCREEN_W, WB_HDR, WB_BG, 0);
  panel(wbBox, 0, WB_HDR, SCREEN_W, 1, WB_RULE, 0);
  wbTitle = wbLabel(wbHeader, 12, 3, SCREEN_W - 56, WB_STRONG, WB_TONE[WB_NORMAL], "");
  wbSub = wbLabel(wbHeader, SCREEN_W - 36 - 80, 5, 80, WB_BODY, WB_TONE[WB_DIM], "", 0, LV_TEXT_ALIGN_RIGHT);
  wbLabel(wbHeader, SCREEN_W - 34, 5, 24, WB_BODY, WB_TONE[WB_DIM], LV_SYMBOL_DOWN, 0, LV_TEXT_ALIGN_CENTER);  // closes it
  show(wbBox, false);

  lv_obj_t *p = pageBox[PAGE_BOARD];
  wbListTitle = words(p, &font16, 0xEBEEF5, 10, 6, 200, "");
  for (auto &v : wbRowView) {
    v.box = panel(p, 8, WB_ROW_Y + (int)(&v - wbRowView) * WB_ROW_STEP, 304, WB_ROW_H, 0x181C24, 7);
    v.dot = panel(v.box, 8, 14, 8, 8, 0xDE7C5A, 4);  // not seen yet
    v.name = words(v.box, &font16, 0xEBEEF5, 24, 9, 196, "");
    v.age = words(v.box, &font14, 0x8C94A5, 224, 10, 70, "", LV_TEXT_ALIGN_RIGHT);
    show(v.box, false);
  }
  wbEmpty = words(p, &font14, 0x8C94A5, 0, 100, SCREEN_W, "", LV_TEXT_ALIGN_CENTER);
}
