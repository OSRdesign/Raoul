// The Clock app of the Freenove board (PAGE_ALARMS): alarms, timers and a stopwatch that live on the board, and the
// ring that comes up over everything when one of them is due. A rail on the left picks Alarms, Timer, Stopwatch or
// Pomodoro.
//   Alarms: 8 at most, kept in the store as one blob, "alarms": a format byte, a count, then 16 bytes each (hour,
//     minute, days, on, a label of 12). days: bit 0 Monday .. bit 6 Sunday; none is once, and it turns off once rung.
//     They need the time, which only the hub tells (uiNow): before it has, nothing rings.
//   Timers: up to 3 started here, plus the snoozes, counted on millis(): they live as long as the power does. The hub's
//     own timer (the voice one, timerDue in the overview) is in the same list, to see only: the hub says it when due.
//   The ring: on lv_layer_top, over the question and the scenes. A beep made here (no card, no hub, no Wi-Fi needed),
//     at the volume set, for 5 minutes at most, then the home says it was missed. Snooze 9 min, or the knob slid to
//     the end of its track, ends it; a tap anywhere else does nothing.
//   Pomodoro: focus, a break, focus... four rounds, then a long break. Only the three lengths are kept, as one blob,
//     "pomo": a format byte, then the focus, break and long break minutes. The rest lives on millis(), as the timers
//     do. When a phase ends the ring comes up with its own buttons (no snooze, no knob): the next phase starts only
//     from a finger, never by itself; after 5 minutes the ring goes quiet and the pomodoro goes on waiting.
// The page is built when it shows and emptied when it is left; the ring is built once, at the start, and kept hidden.
// Every touch comes as a gesture (pages.h); where each one counts is noted while drawing (clockHit). The wheels alone,
// the timer's minutes (and, on the same circles, a pomodoro length) and the alarm's hour and minutes, follow a moving
// finger (G_DRAG, G_DROP: clockSlide) and move on their own a while after (wheelsTick).
// Included by pages.h (Freenove only), after the helpers it draws with.
#pragma once

static const uint32_t CK_TEXT = 0xEBEEF5, CK_DIM = 0x8C94A5, CK_CARD = 0x181C24, CK_BTN = 0x2D3442, CK_RAIL = 0x10121A;
static const uint32_t CK_RED = 0xFF5A5A, CK_DEL = 0x50242A, CK_DEL_TEXT = 0xFFAAAA, CK_ACCENT = 0xDE7C5A;
static const uint32_t PO_GREEN = 0x5ADC78, PO_CREAM = 0xECE2D2, PO_INK = 0x1E1C24, PO_DOT = 0x464C5A;
static const int RAIL_W = 62, RAIL_Y = 16, RAIL_STEP = 50, RAIL_H = 44, RAIL_TABS = 4;  // the rail and its entries
static const int BODY_X = 68, BODY_W = 246, BODY_CX = 191, LIST_Y = 30;  // the rows right of it; BODY_CX its middle
static const int ALARM_H = 52, ALARM_ROWS = 3, TIMER_H = 48, TIMER_ROWS = 3;
static const int NEW_X = 228, NEW_Y = 198, NEW_W = 84, NEW_H = 36;       // "+ New", bottom right

// ---- what is kept
struct Alarm { uint8_t hour, minute, days; bool on, missed; char label[12]; uint32_t fired; };  // fired: the minute it rang
static const int MAX_ALARMS = 8, ALARM_BYTES = 16;
static const uint8_t ALARM_FORMAT = 1;
static Alarm alarms[MAX_ALARMS];
static int alarmCount = 0;

struct BoardTimer { bool used, paused, snooze; uint32_t total, end, left; char label[12]; };  // ms; end: millis() when due
static const int MAX_TIMERS = 4, USER_TIMERS = 3;  // three started here: a snooze can always have the fourth
static BoardTimer boardTimers[MAX_TIMERS];
static const int TIMER_MIN = 1, TIMER_MAX = 120;  // minutes, every one of them: tap a neighbour for one, or slide the row
static const int HUB_ENTRY = 9;  // in the Timer list, the hub's timer, beside the board's slots 0..3
static uint32_t hubDueSeen = 0, hubTotal = 0;  // the hub tells only when its timer ends: its length counts from then

static struct { bool run; uint32_t t0, acc, laps[3]; int lapCount; } watch;  // the stopwatch; laps newest first

#ifndef POMO_SECONDS_PER_MIN
#define POMO_SECONDS_PER_MIN 60  // seconds in a pomodoro "minute": fewer, only to try it out
#endif
enum : uint8_t { PO_IDLE, PO_RUN, PO_PAUSED, PO_WAIT };  // WAIT: a phase ended, the next waits for a finger
enum : uint8_t { PH_FOCUS, PH_BREAK, PH_LONG };
enum : uint8_t { PA_START_FOCUS, PA_START_BREAK, PA_PAUSE, PA_RESUME, PA_SKIP, PA_STOP, PA_NONE = 255 };
static const int POMO_ROUNDS = 4;
static const uint8_t POMO_FORMAT = 1, POMO_HI[3] = {90, 30, 60};  // minutes, from 1
static uint8_t pomoLen[3] = {25, 5, 15};                           // focus, break, long break
// round: the focus of now, or the last one (1..4); done: the focus rounds finished in this cycle; ended: the phase
// whose end rings; total, end, left as a timer's
static struct { uint8_t state, phase, ended, round, done; uint32_t total, end, left; } pomo = {PO_IDLE, PH_FOCUS, PH_FOCUS, 1, 0, 0, 0, 0};
static bool pomoRingDue = false;  // a phase ended: its ring comes up once nothing else rings

// ---- what is on screen
static int clockTab = 0, alarmAt = 0, timerAt = 0, editing = -1, timerPick = 5;  // editing: the alarm in the editor
static bool timerPicking = false, clockBuilt = false;
static uint32_t clockShaped = 0;
static char missedText[16] = "";  // a ring nobody stopped, on the home's chip until the Clock app is opened
static lv_obj_t *watchText;
struct TimerRowView { lv_obj_t *arc, *mins, *left; int entry; };
static TimerRowView timerView[TIMER_ROWS];
static int pomoEditing = -1;              // the pomodoro length on the wheel: 0 focus, 1 break, 2 long break
static lv_obj_t *pomoArc, *pomoTime;      // the running pomodoro's ring and time

enum : uint8_t { CA_TAB, CA_ALARM, CA_SWITCH, CA_ADD_ALARM, CA_HOUR, CA_MINUTE, CA_REPEAT, CA_DELETE, CA_DONE,
                 CA_PICK, CA_START, CA_ADD_TIMER, CA_PAUSE, CA_CANCEL, CA_WATCH_GO, CA_WATCH_LAP,
                 CA_POMO_FIELD, CA_POMO_DONE, CA_POMO };  // CA_POMO: arg is a PA_ action
struct ClockHit { int16_t x, y, w, h; uint8_t act; int8_t arg; };
static ClockHit clockHits[24];
static int clockHitCount = 0;

// ---- the ring
static lv_obj_t *alertBox, *alertBig, *alertLine, *alertKnob, *alertHalo[2], *alertSnoozeText, *alertSlideText;
static const int ALERT_SNOOZE_X = 90, ALERT_SNOOZE_Y = 128, ALERT_SNOOZE_W = 140, ALERT_SNOOZE_H = 42;
static const int ALERT_TRACK_X = 40, ALERT_TRACK_Y = 184, ALERT_TRACK_W = 240, ALERT_TRACK_H = 44, ALERT_KNOB = 38;
static const int ALERT_RUN = ALERT_TRACK_W - ALERT_KNOB - 6;  // how far the knob goes, from its place to the end
static const uint32_t ALERT_MS = 5 * 60000u, SNOOZE_MS = 9 * 60000u;
static uint32_t alertSince = 0, alertSample = 0, alertEating = 0;
static char alertName[16] = "", alertMissed[16] = "";
static int alertAlarm = -1;  // the alarm ringing, for its "missed" mark; -1 a timer
static lv_obj_t *alertSnoozeBox, *alertTrack;
// a pomodoro's end rings with these in place of Snooze and the knob: one or two buttons, each a PA_ action
static const int ALERT_POMO_Y = 140, ALERT_POMO_H = 44, ALERT_MID_Y = 61;  // ALERT_MID_Y: the middle of the rings
static struct { lv_obj_t *box, *text; int16_t x, w; uint8_t act; } alertPomoBtn[2];
static bool alertPomo = false;  // what rings is a pomodoro's end

static void clockHit(int x, int y, int w, int h, uint8_t act, int arg = 0) {
  if (clockHitCount < (int)(sizeof(clockHits) / sizeof(clockHits[0])))
    clockHits[clockHitCount++] = {(int16_t)x, (int16_t)y, (int16_t)w, (int16_t)h, act, (int8_t)arg};
}

// a box with words in the middle; a finger counts a few pixels around it. `in` sits at the top left of the screen.
static lv_obj_t *clockButton(lv_obj_t *in, int x, int y, int w, int h, uint32_t bg, uint32_t fg, const lv_font_t *font,
                             const char *text, uint8_t act, int arg = 0, int pad = 4) {
  lv_obj_t *b = panel(in, x, y, w, h, bg, min(h / 2, 14));
  words(b, font, fg, 0, (h - lv_font_get_line_height(font)) / 2, w, text, LV_TEXT_ALIGN_CENTER);
  clockHit(x - pad, y - pad, w + 2 * pad, h + 2 * pad, act, arg);
  return b;
}

static lv_obj_t *outline(lv_obj_t *in, int x, int y, int d, uint32_t color, int width = 2) {
  lv_obj_t *o = panel(in, x, y, d, d, color, d / 2);
  lv_obj_set_style_bg_opa(o, LV_OPA_TRANSP, 0);
  lv_obj_set_style_border_width(o, width, 0);
  lv_obj_set_style_border_color(o, lv_color_hex(color), 0);
  return o;
}

// ---- words
static const char *alarmName(const Alarm &a) { return *a.label ? a.label : uiFrench ? "Alarme" : "Alarm"; }

static const char *repeatText(uint8_t days, char *out, size_t n) {
  switch (days) {
    case 0: return uiFrench ? "Une fois" : "Once";
    case 0x1F: return uiFrench ? "En semaine" : "Weekdays";
    case 0x7F: return uiFrench ? "Tous les jours" : "Every day";
    case 0x60: return uiFrench ? "Week-end" : "Weekend";
  }
  static const char *const DAYS[2][7] = {{"Mo", "Tu", "We", "Th", "Fr", "Sa", "Su"}, {"lu", "ma", "me", "je", "ve", "sa", "di"}};
  size_t at = 0;
  *out = 0;
  for (int d = 0; d < 7; d++)
    if (days >> d & 1) at += snprintf(out + at, at < n ? n - at : 0, "%s%s", at ? " " : "", DAYS[uiFrench][d]);
  return out;
}

static void leftText(uint32_t ms, char *out, size_t n) {  // what is left of a timer: "6:12", "1:02:03"
  uint32_t s = (ms + 999) / 1000;
  if (s >= 3600) snprintf(out, n, "%u:%02u:%02u", (unsigned)(s / 3600), (unsigned)(s / 60 % 60), (unsigned)(s % 60));
  else snprintf(out, n, "%u:%02u", (unsigned)(s / 60), (unsigned)(s % 60));
}

static void watchFormat(uint32_t ms, char *out, size_t n) {  // "02:13", then "1:02:13" past an hour
  if (ms < 3600000) snprintf(out, n, "%02u:%02u", (unsigned)(ms / 60000), (unsigned)(ms / 1000 % 60));
  else snprintf(out, n, "%u:%02u:%02u", (unsigned)(ms / 3600000), (unsigned)(ms / 60000 % 60), (unsigned)(ms / 1000 % 60));
}

static uint32_t watchNow() { return watch.acc + (watch.run ? millis() - watch.t0 : 0); }

// ---- the alarms in the store
static void alarmsSave() {
  uint8_t buf[2 + MAX_ALARMS * ALARM_BYTES] = {ALARM_FORMAT, (uint8_t)alarmCount};
  for (int i = 0; i < alarmCount; i++) {
    uint8_t *r = buf + 2 + i * ALARM_BYTES;
    const Alarm &a = alarms[i];
    r[0] = a.hour, r[1] = a.minute, r[2] = a.days, r[3] = a.on;
    memcpy(r + 4, a.label, sizeof(a.label));
  }
  uiStore.putBytes("alarms", buf, 2 + alarmCount * ALARM_BYTES);
}

static void alarmsLoad() {
  uint8_t buf[2 + MAX_ALARMS * ALARM_BYTES];
  size_t n = uiStore.isKey("alarms") ? uiStore.getBytesLength("alarms") : 0;
  if (n < 2 || n > sizeof(buf) || uiStore.getBytes("alarms", buf, n) != n || buf[0] != ALARM_FORMAT) return;
  int count = min((int)buf[1], MAX_ALARMS);
  if (n < (size_t)(2 + count * ALARM_BYTES)) return;
  alarmCount = 0;
  for (int i = 0; i < count; i++) {
    const uint8_t *r = buf + 2 + i * ALARM_BYTES;
    if (r[0] > 23 || r[1] > 59) continue;
    Alarm &a = alarms[alarmCount++];
    a = Alarm();
    a.hour = r[0], a.minute = r[1], a.days = r[2] & 0x7F, a.on = r[3];
    memcpy(a.label, r + 4, sizeof(a.label));
    a.label[sizeof(a.label) - 1] = 0;
  }
}

static void alarmsSort() {  // by the time of day, as the list shows them
  for (int i = 1; i < alarmCount; i++)
    for (int j = i; j > 0 && alarms[j - 1].hour * 60 + alarms[j - 1].minute > alarms[j].hour * 60 + alarms[j].minute; j--) {
      Alarm a = alarms[j];
      alarms[j] = alarms[j - 1];
      alarms[j - 1] = a;
    }
}

// minutes from now to the alarm's next ring, or -1 when it is off; now is local time
static int alarmWait(const Alarm &a, uint32_t now) {
  if (!a.on) return -1;
  int nowMin = now / 60 % 1440, day = (now / 86400 + 3) % 7, at = a.hour * 60 + a.minute;  // 1 January 1970: a Thursday
  for (int d = 0; d < 8; d++) {
    if (d == 0 && (at < nowMin || (at == nowMin && a.fired == now / 60))) continue;
    if (!a.days || ((a.days >> ((day + d) % 7)) & 1)) return d * 1440 + at - nowMin;
  }
  return -1;
}

// ---- the board's timers
static uint32_t timerLeft(const BoardTimer &t) {
  if (t.paused) return t.left;
  int32_t left = (int32_t)(t.end - millis());
  return left > 0 ? left : 0;
}

static int userTimers() {
  int n = 0;
  for (auto &t : boardTimers) n += t.used && !t.snooze;
  return n;
}

static void timerStart(uint32_t ms, const char *label, bool snooze) {
  int at = -1;
  for (int i = 0; i < MAX_TIMERS && at < 0; i++)
    if (!boardTimers[i].used) at = i;
  for (int i = 0; i < MAX_TIMERS && at < 0; i++)  // all four taken: then one is a snooze, which gives way
    if (boardTimers[i].snooze) at = i;
  if (at < 0) return;
  BoardTimer &t = boardTimers[at];
  t = BoardTimer();
  t.used = true, t.snooze = snooze, t.total = ms, t.end = millis() + ms;
  strlcpy(t.label, label, sizeof(t.label));
}

// "10 min", "Snooze · Alarm", or its label; for the home's chip, a word only: "Timer", "Snooze"
static void timerName(const BoardTimer &t, char *out, size_t n, bool chip) {
  const char *snooze = uiFrench ? "Rappel" : "Snooze";
  if (t.snooze && chip) snprintf(out, n, "%s", snooze);
  else if (t.snooze) snprintf(out, n, "%s · %s", snooze, t.label);
  else if (*t.label) snprintf(out, n, "%s", t.label);
  else if (chip) snprintf(out, n, "%s", uiFrench ? "Minuteur" : "Timer");
  else snprintf(out, n, "%u min", (unsigned)(t.total / 60000));
}

// what the Timer tab lists: the hub's timer first, then the board's; returns how many
static int timerList(int *out) {
  int n = 0;
  uint32_t now = uiNow();
  if (now && timerDue > now) out[n++] = HUB_ENTRY;
  for (int i = 0; i < MAX_TIMERS; i++)
    if (boardTimers[i].used) out[n++] = i;
  return n;
}

static bool entryTimes(int e, uint32_t *left, uint32_t *total, bool *paused) {  // ms
  if (e == HUB_ENTRY) {
    uint32_t now = uiNow();
    if (!now || timerDue <= now) return false;
    *left = (timerDue - now) * 1000;
    *total = max(hubTotal, timerDue - now) * 1000;
    *paused = false;
    return true;
  }
  if (e < 0 || e >= MAX_TIMERS || !boardTimers[e].used) return false;
  *left = timerLeft(boardTimers[e]);
  *total = boardTimers[e].total;
  *paused = boardTimers[e].paused;
  return true;
}

static int textWidth(const char *text, const lv_font_t *font) {
  lv_point_t size;
  lv_txt_get_size(&size, text, font, 0, 0, LV_COORD_MAX, LV_TEXT_FLAG_NONE);
  return size.x;
}

static const lv_font_t *fitFont(const char *text, int width) { return textWidth(text, &font16) <= width ? &font16 : &font14; }

static uint32_t mixHex(uint32_t a, uint32_t b, int t) {  // t/255 of a, the rest of b
  uint32_t r = 0;
  for (int s = 0; s < 24; s += 8) r |= (((a >> s & 255) * t + (b >> s & 255) * (255 - t)) / 255) << s;
  return r;
}

// ---- the pomodoro: its words and its steps
static const char *pomoPhaseName(uint8_t ph) {
  if (ph == PH_FOCUS) return uiFrench ? "Concentration" : "Focus";
  if (ph == PH_BREAK) return uiFrench ? "Pause" : "Break";
  return uiFrench ? "Longue pause" : "Long break";
}

static const char *pomoEndTitle(uint8_t ph) {
  if (ph == PH_FOCUS) return uiFrench ? "Concentration finie" : "Focus done";
  if (ph == PH_BREAK) return uiFrench ? "Pause finie" : "Break over";
  return uiFrench ? "Longue pause finie" : "Long break over";
}

static uint32_t pomoColor(uint8_t ph) { return ph == PH_FOCUS ? CK_RED : PO_GREEN; }

static uint32_t pomoLeft() {  // ms
  if (pomo.state == PO_PAUSED) return pomo.left;
  if (pomo.state != PO_RUN) return 0;
  int32_t left = (int32_t)(pomo.end - millis());
  return left > 0 ? left : 0;
}

static void pomoSave() {
  uint8_t b[4] = {POMO_FORMAT, pomoLen[0], pomoLen[1], pomoLen[2]};
  uiStore.putBytes("pomo", b, sizeof(b));
}

static void pomoLoad() {
  uint8_t b[4];
  if (!uiStore.isKey("pomo") || uiStore.getBytesLength("pomo") != sizeof(b) || uiStore.getBytes("pomo", b, sizeof(b)) != sizeof(b) ||
      b[0] != POMO_FORMAT)
    return;
  for (int f = 0; f < 3; f++)
    if (b[1 + f] >= 1 && b[1 + f] <= POMO_HI[f]) pomoLen[f] = b[1 + f];
}

static void pomoBegin(uint8_t ph) {
  pomo.phase = ph;
  pomo.total = pomo.left = (uint32_t)pomoLen[ph] * POMO_SECONDS_PER_MIN * 1000u;
  pomo.end = millis() + pomo.total;
  pomo.state = PO_RUN;
}

// a phase at its end, or skipped: the next waits; after the long break the cycle is over, back to round 1
static void pomoFinish() {
  pomo.ended = pomo.phase;
  if (pomo.phase == PH_FOCUS) pomo.done = pomo.round, pomo.state = PO_WAIT;
  else if (pomo.phase == PH_BREAK) pomo.state = PO_WAIT;
  else pomo.state = PO_IDLE, pomo.round = 1, pomo.done = 0;
  pomoRingDue = true;
  clockBuilt = false;
}

// every pomodoro button, on the page and on the ring, comes here. Skip break is Start focus.
static void pomoDo(uint8_t act) {
  pomoRingDue = false;
  switch (act) {
    case PA_START_FOCUS:
      if (pomo.state != PO_IDLE && pomo.state != PO_WAIT) break;
      if (pomo.done >= POMO_ROUNDS) pomo.done = 0;  // a new cycle
      pomo.round = pomo.done + 1;
      pomoBegin(PH_FOCUS);
      break;
    case PA_START_BREAK:
      if (pomo.state == PO_WAIT && pomo.phase == PH_FOCUS) pomoBegin(pomo.done >= POMO_ROUNDS ? PH_LONG : PH_BREAK);
      break;
    case PA_PAUSE:
      if (pomo.state == PO_RUN) pomo.left = pomoLeft(), pomo.state = PO_PAUSED;
      break;
    case PA_RESUME:
      if (pomo.state == PO_PAUSED) pomo.end = millis() + pomo.left, pomo.state = PO_RUN;
      break;
    case PA_SKIP:
      if (pomo.state == PO_RUN) pomoFinish();
      break;
    case PA_STOP:
      if (pomo.state == PO_PAUSED) pomo.state = PO_IDLE, pomo.round = 1, pomo.done = 0;
      break;
  }
  clockBuilt = false;
}

// ---- the home's chip: the next alarm and the soonest running timer ("07:00 · Pasta 6:12"), or "No alarm";
// "Missed 07:00" until the Clock app is opened. The timer's name is cut short rather than its time, to fit width
// pixels of font14. A pomodoro running or waiting is one of the timers ("Focus 15:32 · 2/4", waiting: "Focus done
// · 2/4", which comes first); shown, it loses its round before its name is cut, and *dot is its colour (else 0).
// Returns the colour of the words.
static uint32_t clockChip(char *out, size_t n, int width, uint32_t *dot) {
  *dot = 0;
  if (*missedText) {
    snprintf(out, n, "%s %s", uiFrench ? "Manquée" : "Missed", missedText);
    return CK_RED;
  }
  uint32_t now = uiNow();
  char alarm[12] = "", timer[48] = "", name[32] = "";
  int best = -1;
  for (int i = 0; i < alarmCount; i++) {
    if (!alarms[i].on) continue;
    if (!now) {  // the hub has not told the time: which comes next is not known, and none would ring
      strlcpy(alarm, "--:--", sizeof(alarm));
      break;
    }
    int wait = alarmWait(alarms[i], now);
    if (wait >= 0 && (best < 0 || wait < best)) best = wait, snprintf(alarm, sizeof(alarm), "%02d:%02d", alarms[i].hour, alarms[i].minute);
  }
  uint32_t soonest = UINT32_MAX;
  for (auto &t : boardTimers)
    if (t.used && !t.paused && timerLeft(t) < soonest) soonest = timerLeft(t), timerName(t, name, sizeof(name), true);
  if (now && timerDue > now && (timerDue - now) * 1000 < soonest) {
    soonest = (timerDue - now) * 1000;
    strlcpy(name, *timerLabel ? timerLabel : uiFrench ? "Minuteur" : "Timer", sizeof(name));
  }
  char left[16] = "", tail[12] = "";
  bool any = soonest != UINT32_MAX;
  if ((pomo.state == PO_RUN || pomo.state == PO_WAIT) && pomoLeft() <= soonest) {
    any = true;
    *dot = pomoColor(pomo.state == PO_WAIT ? pomo.ended : pomo.phase);
    strlcpy(name, pomo.state == PO_WAIT ? pomoEndTitle(pomo.ended) : pomoPhaseName(pomo.phase), sizeof(name));
    if (pomo.state == PO_RUN) leftText(pomoLeft(), left, sizeof(left));
    snprintf(tail, sizeof(tail), " · %d/%d", pomo.round, POMO_ROUNDS);
  } else if (any) {
    leftText(soonest, left, sizeof(left));
  }
  int whole = strlen(name), keep = whole;
  for (;;) {
    if (any) snprintf(timer, sizeof(timer), "%.*s%s%s%s%s", keep, name, keep < whole ? "." : "", *left ? " " : "", left, tail);
    if (*alarm && *timer) snprintf(out, n, "%s · %s", alarm, timer);
    else if (*alarm || *timer) snprintf(out, n, "%s", *alarm ? alarm : timer);
    else snprintf(out, n, "%s", uiFrench ? "Pas d'alarme" : "No alarm");
    if (!any || textWidth(out, &font14) <= width) break;
    if (*tail) {  // shorter first, then cut
      *tail = 0;
      continue;
    }
    if (keep <= 1) break;
    do keep--;
    while (keep > 1 && (name[keep] & 0xC0) == 0x80);  // whole letters only
  }
  return CK_TEXT;
}

// ---- the ring
static void alertBegin() {
  alertBox = panel(lv_layer_top(), 0, 0, SCREEN_W, SCREEN_H, 0x100A18, 0);
  for (int i = 0; i < 2; i++) {  // two rings round the time, brighter and dimmer with the beeps
    int d = i ? 190 : 120;
    alertHalo[i] = outline(alertBox, SCREEN_W / 2 - d / 2, 61 - d / 2, d, 0x4A2C6E);
  }
  words(alertBox, &font24, LAV, 0, 4, SCREEN_W, LV_SYMBOL_BELL, LV_TEXT_ALIGN_CENTER);
  alertBig = words(alertBox, &fontDigits, CK_TEXT, 0, 30, SCREEN_W, "", LV_TEXT_ALIGN_CENTER);
  alertLine = words(alertBox, &font16, CK_DIM, 8, 98, SCREEN_W - 16, "", LV_TEXT_ALIGN_CENTER);
  alertSnoozeBox = panel(alertBox, ALERT_SNOOZE_X, ALERT_SNOOZE_Y, ALERT_SNOOZE_W, ALERT_SNOOZE_H, CK_BTN, 14);
  alertSnoozeText = words(alertSnoozeBox, &font16, CK_TEXT, 0, (ALERT_SNOOZE_H - lv_font_get_line_height(&font16)) / 2,
                          ALERT_SNOOZE_W, "", LV_TEXT_ALIGN_CENTER);
  alertTrack = panel(alertBox, ALERT_TRACK_X, ALERT_TRACK_Y, ALERT_TRACK_W, ALERT_TRACK_H, 0x2A2230, ALERT_TRACK_H / 2);
  alertSlideText = words(alertTrack, &font14, CK_DIM, ALERT_KNOB + 6, (ALERT_TRACK_H - lv_font_get_line_height(&font14)) / 2,
                         ALERT_TRACK_W - ALERT_KNOB - 12, "", LV_TEXT_ALIGN_CENTER);
  alertKnob = panel(alertTrack, 3, 3, ALERT_KNOB, ALERT_KNOB, 0xECE2D2, ALERT_KNOB / 2);
  words(alertKnob, &font16, 0x1E1C24, 0, (ALERT_KNOB - lv_font_get_line_height(&font16)) / 2, ALERT_KNOB, LV_SYMBOL_BELL,
        LV_TEXT_ALIGN_CENTER);
  for (int i = 0; i < 2; i++) {  // a pomodoro's: the first cream, the second plain
    auto &b = alertPomoBtn[i];
    b.box = panel(alertBox, 0, ALERT_POMO_Y, 100, ALERT_POMO_H, i ? CK_BTN : PO_CREAM, 14);
    b.text = words(b.box, &font16, i ? CK_TEXT : PO_INK, 0, 0, 100, "", LV_TEXT_ALIGN_CENTER);
    b.act = PA_NONE;
    show(b.box, false);
  }
  show(alertBox, false);
}

static void alertShow() {  // what every ring does as it comes up
  show(alertBox, true);
  lv_obj_move_foreground(alertBox);  // over the battery, the signal and any scene
  alertSince = millis();
  alertSample = 0;
  clockRinging = true;
  if (notePlaying) noteHalt(), soundStop();  // a note would be heard in pieces between the beeps
  shadeClose();
  clockBuilt = false;
  uiWake();
  uiLight();  // full brightness, even on a dark or dimmed screen
}

// big: "07:00" (digits and a colon only, or "--:--"); line: what rings; name: what a snooze will be called;
// missed: for the home's chip if nobody stops it; alarm: its index, or -1
static void alertStart(const char *big, const char *line, const char *name, const char *missed, int alarm) {
  if (clockRinging && alertPomo) pomoRingDue = true;  // a pomodoro's end gives way, and rings again after
  alertPomo = false;
  lv_obj_set_style_text_font(alertBig, *big == '-' ? &font48 : &fontDigits, 0);  // the big digits have no dash
  lv_obj_set_y(alertBig, 30);
  lv_obj_set_height(alertBig, lv_font_get_line_height(&fontDigits));
  say(alertBig, big);
  say(alertLine, line);
  say(alertSnoozeText, uiFrench ? "Rappel 9 min" : "Snooze 9 min");
  say(alertSlideText, uiFrench ? "glisser pour arrêter " LV_SYMBOL_RIGHT : "slide to stop " LV_SYMBOL_RIGHT);
  strlcpy(alertName, name, sizeof(alertName));
  strlcpy(alertMissed, missed, sizeof(alertMissed));
  alertAlarm = alarm;
  lv_obj_set_x(alertKnob, 3);
  show(alertSnoozeBox, true);
  show(alertTrack, true);
  for (auto &b : alertPomoBtn) show(b.box, false), b.act = PA_NONE;
  alertShow();
}

// a pomodoro's end: its title (big, smaller if it would not fit), a line, and one or two buttons (text1 null: one)
static void alertPomoStart(const char *title, const char *line, uint8_t act0, const char *text0, uint8_t act1, const char *text1) {
  const lv_font_t *font = textWidth(title, &font48) <= SCREEN_W - 16 ? &font48 : &font24;
  int lh = lv_font_get_line_height(font), n = text1 ? 2 : 1;
  lv_obj_set_style_text_font(alertBig, font, 0);
  lv_obj_set_height(alertBig, lh);
  lv_obj_set_y(alertBig, ALERT_MID_Y - lh / 2);
  say(alertBig, title);
  say(alertLine, line);
  show(alertSnoozeBox, false);
  show(alertTrack, false);
  static const int16_t X[2][2] = {{90, 0}, {20, 164}}, W[2] = {140, 136};
  for (int i = 0; i < 2; i++) {
    auto &b = alertPomoBtn[i];
    b.act = i < n ? (i ? act1 : act0) : PA_NONE;
    show(b.box, i < n);
    if (i >= n) continue;
    const char *text = i ? text1 : text0;
    const lv_font_t *f = fitFont(text, W[n - 1] - 12);
    b.x = X[n - 1][i], b.w = W[n - 1];
    lv_obj_set_pos(b.box, b.x, ALERT_POMO_Y);
    lv_obj_set_width(b.box, b.w);
    lv_obj_set_style_text_font(b.text, f, 0);
    lv_obj_set_size(b.text, b.w, lv_font_get_line_height(f));
    lv_obj_set_y(b.text, (ALERT_POMO_H - lv_font_get_line_height(f)) / 2);
    say(b.text, text);
  }
  *alertName = 0, *alertMissed = 0;
  alertAlarm = -1;
  alertPomo = true;
  alertShow();
}

static void alertStop(bool missed) {
  if (!clockRinging) return;
  clockRinging = false;
  show(alertBox, false);
  lv_obj_set_x(alertKnob, 3);
  soundStop();
  if (missed && !alertPomo) {  // a pomodoro nobody answered goes quiet and goes on waiting: nothing is missed
    strlcpy(missedText, alertMissed, sizeof(missedText));
    if (alertAlarm >= 0 && alertAlarm < alarmCount) alarms[alertAlarm].missed = true;
  }
  clockBuilt = false;
  uiActive = millis();
  uiLight();
}

static void alertSnooze() {
  timerStart(SNOOZE_MS, alertName, true);
  alertStop(false);
}

// The beep, made here: two short 2 kHz tones every second, at the volume set; n counts samples at 16 kHz.
static int16_t alertBeep(uint32_t n) {
  static const int8_t SINE[8] = {0, 71, 100, 71, 0, -71, -100, -71};
  const uint32_t TONE = 1760, GAP = 1440;  // 110 ms each, 90 ms between
  n %= 16000;
  if (n >= TONE + GAP) n -= TONE + GAP;  // the second one
  if (n >= TONE) return 0;
  uint32_t edge = min(n, TONE - 1 - n);  // 5 ms up and down: no click
  if (edge > 80) edge = 80;
  int amp = 16000 * constrain(uiVolume, 5, 100) / 100;
  return SINE[n % 8] * amp / 100 * (int)edge / 80;
}

static void alertFeed() {  // half a second ahead, through the queue the hub's voice and the notes use
  static int16_t chunk[320];
  while (soundQueued() < 16000) {
    for (auto &s : chunk) s = alertBeep(alertSample++);
    queueAudio((const uint8_t *)chunk, sizeof(chunk));
  }
}

static void alertTick() {
  alertFeed();
  uiActive = millis();
  if (lv_obj_get_index(alertBox) + 1 != lv_obj_get_child_cnt(lv_layer_top())) lv_obj_move_foreground(alertBox);  // a scene came
  static int lit = -1;
  int on = (millis() - alertSince) / 500 % 2;
  if (on != lit) {
    lit = on;
    for (auto w : alertHalo) lv_obj_set_style_border_opa(w, on ? LV_OPA_40 : LV_OPA_COVER, 0);
  }
  if (millis() - alertSince > ALERT_MS) alertStop(true);
}

// Every touch while it rings. The knob follows a finger that came down on it (G_DRAG, a few times a second) and stops
// the ring at the end of the track; short of it, it goes back. A finger already down when it rang does nothing.
// A pomodoro's ring has only its buttons, for a tap.
static void alertTouched(const Touched &t) {
  bool settling = millis() - alertSince < 800;
  if (alertPomo) {
    if (t.kind != G_TAP || settling) return;
    for (auto &b : alertPomoBtn)
      if (b.act != PA_NONE && t.x >= b.x - 6 && t.x < b.x + b.w + 6 && t.y >= ALERT_POMO_Y - 6 && t.y < ALERT_POMO_Y + ALERT_POMO_H + 6) {
        uint8_t act = b.act;
        alertStop(false);
        return pomoDo(act);
      }
    return;
  }
  bool fromKnob = t.x0 >= ALERT_TRACK_X - 8 && t.x0 < ALERT_TRACK_X + 3 + ALERT_KNOB + 10 && t.y0 >= ALERT_TRACK_Y - 8 &&
                  t.y0 < ALERT_TRACK_Y + ALERT_TRACK_H + 8;
  int run = t.x - t.x0;
  if (t.kind == G_DRAG) {
    if (!fromKnob || settling) return;
    lv_obj_set_x(alertKnob, 3 + constrain(run, 0, ALERT_RUN));
    if (run >= ALERT_RUN - 10) alertStop(false), alertEating = millis() | 1;  // the rest of that touch is eaten
  } else if (t.kind == G_TAP) {
    if (!settling && t.x >= ALERT_SNOOZE_X - 6 && t.x < ALERT_SNOOZE_X + ALERT_SNOOZE_W + 6 && t.y >= ALERT_SNOOZE_Y - 6 &&
        t.y < ALERT_SNOOZE_Y + ALERT_SNOOZE_H + 6)
      alertSnooze();
  } else if (t.kind != G_LONG) {  // a finger that moved has lifted
    if (fromKnob && !settling && run >= ALERT_RUN - 10) return alertStop(false);
    lv_obj_set_x(alertKnob, 3);
  }
}

// the ring of the pomodoro phase that ended: what comes next, and the buttons that start it
static void pomoRing() {
  char line[64];
  const char *title = pomoEndTitle(pomo.ended), *start = uiFrench ? "Démarrer" : "Start focus";
  if (pomo.ended == PH_FOCUS) {
    bool last = pomo.done >= POMO_ROUNDS;
    if (last)
      snprintf(line, sizeof(line), uiFrench ? "Tour %d sur %d - place à la longue pause" : "Round %d of %d - time for a long break",
               pomo.done, POMO_ROUNDS);
    else
      snprintf(line, sizeof(line), uiFrench ? "Tour %d sur %d - place à la pause" : "Round %d of %d - time for a break", pomo.done,
               POMO_ROUNDS);
    alertPomoStart(title, line, PA_START_BREAK, uiFrench ? "Faire la pause" : "Start break", PA_START_FOCUS,
                   uiFrench ? "Sauter la pause" : "Skip break");
  } else if (pomo.ended == PH_BREAK) {
    snprintf(line, sizeof(line), uiFrench ? "Tour %d sur %d - au travail" : "Round %d of %d - time to focus", pomo.done + 1, POMO_ROUNDS);
    alertPomoStart(title, line, PA_START_FOCUS, start, PA_NONE, nullptr);
  } else {
    snprintf(line, sizeof(line), uiFrench ? "%d tours finis - nouveau cycle" : "%d rounds done - a new cycle", POMO_ROUNDS);
    alertPomoStart(title, line, PA_START_FOCUS, start, PA_NONE, nullptr);
  }
}

static void wheelsTick();

// ---- once per loop: the alarms (once a second), the timers, the pomodoro, the ring, the stopwatch on screen, the
// wheels moving
static void clockTick() {
  wheelsTick();
  uint32_t now = uiNow();
  if (timerDue != hubDueSeen) hubDueSeen = timerDue, hubTotal = now && timerDue > now ? timerDue - now : 0;
  static uint32_t checked = 0;
  if (now && now != checked && now % 60 <= 4) {  // seconds 0 to 4 of the minute; each alarm once
    checked = now;
    int nowMin = now / 60 % 1440, day = (now / 86400 + 3) % 7;
    for (int i = 0; i < alarmCount; i++) {
      Alarm &a = alarms[i];
      if (!a.on || a.hour * 60 + a.minute != nowMin || a.fired == now / 60) continue;
      if (a.days && !((a.days >> day) & 1)) continue;
      a.fired = now / 60;
      char big[12], line[48], rep[32];
      snprintf(big, sizeof(big), "%02d:%02d", a.hour, a.minute);
      snprintf(line, sizeof(line), "%s · %s", alarmName(a), repeatText(a.days, rep, sizeof(rep)));
      if (!a.days) a.on = false, alarmsSave();  // once: done
      alertStart(big, line, alarmName(a), big, i);
    }
  }
  for (auto &t : boardTimers) {
    if (!t.used || t.paused || (int32_t)(millis() - t.end) < 0) continue;
    t.used = false;
    char big[12] = "0:00", line[48], name[32];
    if (t.snooze) {  // an alarm again: the time now, as far as it is known
      if (now) snprintf(big, sizeof(big), "%02u:%02u", (unsigned)(now / 3600 % 24), (unsigned)(now / 60 % 60));
      else strlcpy(big, "--:--", sizeof(big));
      snprintf(line, sizeof(line), "%s · %s", t.label, uiFrench ? "rappel" : "snoozed");
      alertStart(big, line, t.label, t.label, -1);
    } else {
      timerName(t, name, sizeof(name), false);
      snprintf(line, sizeof(line), "%s · %u min", *t.label ? t.label : uiFrench ? "Minuteur" : "Timer", (unsigned)(t.total / 60000));
      alertStart(big, line, name, name, -1);
    }
  }
  if (pomo.state == PO_RUN && (int32_t)(millis() - pomo.end) >= 0) pomoFinish();
  if (pomoRingDue && !clockRinging) pomoRingDue = false, pomoRing();  // after whatever rings now
  if (clockRinging) alertTick();
  static uint32_t watchDrawn = UINT32_MAX;  // the whole second last shown: redrawn only when it changes
  if (watch.run && watchText && uiPage == PAGE_ALARMS && watchNow() / 1000 != watchDrawn) {
    watchDrawn = watchNow() / 1000;
    uiActive = millis();  // a stopwatch being watched keeps the page, as a note being heard does
    char b[16];
    watchFormat(watchNow(), b, sizeof(b));
    say(watchText, b);
  }
}

// ---- the page
static void ckTitle(lv_obj_t *p, const char *en, const char *fr) { words(p, &font16, CK_TEXT, 74, 6, 150, uiFrench ? fr : en); }

static void scrollBar(lv_obj_t *p, int count, int rows, int at, int step) {  // where the rows shown are among all
  if (count <= rows) return;
  int h = rows * step - 4, th = max(h * rows / count, 14);
  panel(p, 316, LIST_Y, 3, h, CK_BTN, 1);
  panel(p, 316, LIST_Y + (h - th) * at / (count - rows), 3, th, CK_DIM, 1);
}

// in a 46x30 pill: a bell, a clock, a stopwatch, a tomato (its red and green, tinted as the others are)
static void railGlyph(lv_obj_t *pill, int tab, uint32_t c) {
  const int cx = 23, cy = 15;
  if (tab == 0) {
    words(pill, &font16, c, 0, (30 - lv_font_get_line_height(&font16)) / 2, 46, LV_SYMBOL_BELL, LV_TEXT_ALIGN_CENTER);
  } else if (tab == 1) {
    outline(pill, cx - 9, cy - 9, 18, c);
    panel(pill, cx - 1, cy - 6, 2, 7, c, 1);
    panel(pill, cx - 1, cy - 1, 6, 2, c, 1);
  } else if (tab == 2) {
    outline(pill, cx - 8, cy - 6, 16, c);
    panel(pill, cx - 2, cy - 10, 4, 3, c, 1);
    panel(pill, cx - 1, cy - 2, 2, 5, c, 1);
  } else {
    panel(pill, cx - 8, cy - 6, 16, 16, mixHex(CK_RED, c, 150), 8);
    panel(pill, cx - 6, cy - 10, 12, 5, mixHex(PO_GREEN, c, 150), 2);
  }
}

// The rail: four entries, the one open lavender. Its words would not fit 62 px at a readable size: the open tab's
// name is the title on the right.
static void railBuild(lv_obj_t *p) {
  panel(p, 0, 0, RAIL_W, SCREEN_H, CK_RAIL, 0);
  for (int i = 0; i < RAIL_TABS; i++) {
    bool on = i == clockTab;
    int y = RAIL_Y + i * RAIL_STEP;
    lv_obj_t *pill = panel(p, (RAIL_W - 46) / 2, y + (RAIL_H - 30) / 2, 46, 30, on ? LAV : CK_RAIL, 15);
    railGlyph(pill, i, on ? LAV_DARK : CK_DIM);
    clockHit(0, y - (RAIL_STEP - RAIL_H) / 2, RAIL_W, RAIL_STEP, CA_TAB, i);
  }
}

static void alarmsBuild(lv_obj_t *p) {
  ckTitle(p, "Alarms", "Alarmes");
  if (alarmCount && !uiNow())  // the hub has not told the time yet: none can ring
    words(p, &font14, CK_ACCENT, 150, 8, 82, uiFrench ? "sans heure" : "no time yet", LV_TEXT_ALIGN_RIGHT);
  if (!alarmCount) words(p, &font16, CK_DIM, RAIL_W, 100, SCREEN_W - RAIL_W, uiFrench ? "Aucune alarme" : "No alarms", LV_TEXT_ALIGN_CENTER);
  alarmAt = constrain(alarmAt, 0, max(alarmCount - ALARM_ROWS, 0));
  char b[32];
  for (int r = 0; r < ALARM_ROWS && alarmAt + r < alarmCount; r++) {
    int i = alarmAt + r, y = LIST_Y + r * (ALARM_H + 4);
    const Alarm &a = alarms[i];
    uint32_t ink = a.on ? CK_TEXT : CK_DIM;
    panel(p, BODY_X, y, BODY_W, ALARM_H, CK_CARD, 14);
    snprintf(b, sizeof(b), "%02d:%02d", a.hour, a.minute);
    words(p, &font24, ink, BODY_X + 12, y + (ALARM_H - lv_font_get_line_height(&font24)) / 2, 72, b);
    words(p, &font16, ink, BODY_X + 86, y + 6, 92, alarmName(a));
    words(p, &font14, a.missed ? CK_RED : CK_DIM, BODY_X + 86, y + 28, 92,
          a.missed ? (uiFrench ? "Manquée" : "Missed") : repeatText(a.days, b, sizeof(b)));
    clockHit(BODY_X, y - 2, BODY_W, ALARM_H + 4, CA_ALARM, i);  // the row: its editor
    int sx = BODY_X + BODY_W - 64, sy = y + (ALARM_H - 34) / 2;  // the switch, 56x34
    lv_obj_t *sw = panel(p, sx, sy, 56, 34, a.on ? LAV : CK_BTN, 17);
    if (a.on) {
      panel(sw, 29, 6, 22, 22, LAV_DARK, 11);
    } else {
      lv_obj_set_style_border_width(sw, 1, 0);
      lv_obj_set_style_border_color(sw, lv_color_hex(0x6E7284), 0);
      panel(sw, 6, 8, 16, 16, 0x969AB0, 8);
    }
    clockHit(sx - 10, y - 2, 56 + 18, ALARM_H + 4, CA_SWITCH, i);
  }
  scrollBar(p, alarmCount, ALARM_ROWS, alarmAt, ALARM_H + 4);
  if (alarmCount < MAX_ALARMS)
    clockButton(p, NEW_X, NEW_Y, NEW_W, NEW_H, LAV, LAV_DARK, &font14, uiFrench ? LV_SYMBOL_PLUS " Nouvelle" : LV_SYMBOL_PLUS " New",
                CA_ADD_ALARM);
}

// ---- a wheel of whole numbers that a finger slides: the timer's minutes (on its side), the alarm's hour and minutes
// (upright). pos is where it stands, between whole numbers while it moves. A finger sliding along it (G_DRAG, every
// 20 ms) moves it, one number per px of finger; let go (G_DROP), it glides on as fast as the finger went and eases out
// onto a whole number (to). A wheel that wraps goes from hi round to lo; its pos is brought back between them once
// it stops. Only the motion is here: each wheel draws itself from pos.
static const float PICK_FOLLOW_MS = 30;   // under the finger: how closely it catches up with each 20 ms sample
static const float PICK_GLIDE_S = 0.2f;   // let go: it goes on for as far as the finger would in this time
static const float PICK_VMAX = 80;        // numbers per second, at most
static const uint32_t PICK_SNAP_MS = 180, PICK_STEP_MS = 150, PICK_SWIPE_MS = 260, PICK_GLIDE_MIN = 250, PICK_GLIDE_MAX = 700;
enum : uint8_t { PK_STILL, PK_HELD, PK_EASE };
struct Wheel {
  int lo, hi;
  bool wrap;
  float px;  // px of finger per number
  uint8_t mode;
  float pos, aim, from, grabPos, drawn;  // aim: where the finger has it; drawn: the pos last laid out
  int to, grab, grabX0, grabY0;          // grab: the finger's x or y when it caught the wheel, which came down at x0, y0
  uint32_t t0, ms, held;
};

static int wheelValue(const Wheel &w, int i) {  // the number shown at whole position i
  int n = w.hi - w.lo + 1;
  return w.wrap ? w.lo + ((i - w.lo) % n + n) % n : constrain(i, w.lo, w.hi);
}

static int wheelNear(const Wheel &w, float pos) {  // the whole position nearest pos; on a wheel that wraps, not brought round
  int i = (int)floorf(pos + 0.5f);
  return w.wrap ? i : constrain(i, w.lo, w.hi);
}

static int wheelShown(const Wheel &w) { return wheelValue(w, wheelNear(w, w.pos)); }

// past either end a wheel that does not wrap gives a little, and no more than half a number
static float wheelSoft(const Wheel &w, float raw) {
  if (w.wrap) return raw;
  if (raw < w.lo) return w.lo - 0.5f * (w.lo - raw) / (w.lo - raw + 1);
  if (raw > w.hi) return w.hi + 0.5f * (raw - w.hi) / (raw - w.hi + 1);
  return raw;
}

static void wheelEase(Wheel &w, int to, uint32_t ms) {
  w.from = w.pos;
  w.to = w.wrap ? to : constrain(to, w.lo, w.hi);
  w.t0 = millis(), w.ms = max(ms, (uint32_t)1);
  w.mode = PK_EASE;
}

// let go at v numbers a second: where it lands is decided now, and an ease-out that starts as fast as the finger went
// (a cubic's start is 3x its mean speed) takes it there
static void wheelRelease(Wheel &w, float v) {
  v = constrain(v, -PICK_VMAX, PICK_VMAX);
  int to = wheelNear(w, w.aim + v * PICK_GLIDE_S);
  float d = fabsf(to - w.pos);
  if (fabsf(v) < 3 || d < 0.01f) return wheelEase(w, to, PICK_SNAP_MS);
  wheelEase(w, to, constrain((uint32_t)(3000 * d / fabsf(v)), PICK_GLIDE_MIN, PICK_GLIDE_MAX));
}

static void wheelStep(Wheel &w, int by, uint32_t ms) {  // a tap on a neighbour, or a swipe from outside the wheel
  wheelEase(w, (w.mode == PK_EASE ? w.to : wheelNear(w, w.pos)) + by, ms);
}

static void wheelStop(Wheel &w, int v) {  // still, on v
  w.pos = w.aim = v, w.to = v;
  w.mode = PK_STILL;
}

static int wheelSettle(Wheel &w) {  // where it will stop, at once
  int v = wheelValue(w, w.mode == PK_EASE ? w.to : wheelNear(w, w.pos));
  wheelStop(w, v);
  return v;
}

// a G_DRAG or G_DROP: the finger came down at x0, y0 and is now at `along` (its x, or its y on an upright wheel)
static void wheelDrag(Wheel &w, const Touched &t, int along) {
  if (t.kind == G_DRAG && (w.mode != PK_HELD || t.x0 != w.grabX0 || t.y0 != w.grabY0)) {  // caught: from where it is
    w.mode = PK_HELD;
    w.grabPos = w.pos, w.grab = along, w.grabX0 = t.x0, w.grabY0 = t.y0;
  }
  if (w.mode != PK_HELD) return;
  w.aim = wheelSoft(w, w.grabPos - (along - w.grab) / w.px);
  w.held = millis();
  if (t.kind == G_DROP) wheelRelease(w, -t.v / w.px);
}

// every loop while it shows: it follows the finger, or eases out to where it stops; dt: ms since the last loop
static void wheelTick(Wheel &w, uint32_t now, uint32_t dt) {
  if (w.mode == PK_HELD) {
    if (!uiFinger && now - w.held > 200) wheelRelease(w, 0);  // its G_DROP never came (a scene, the ring took it)
    else w.pos += (w.aim - w.pos) * min(1.0f, dt / (dt + PICK_FOLLOW_MS));
  }
  if (w.mode == PK_EASE) {
    float u = min(1.0f, (now - w.t0) / (float)w.ms), e = 1 - (1 - u) * (1 - u) * (1 - u);
    w.pos = w.from + (w.to - w.from) * e;
    if (u >= 1) wheelStop(w, wheelValue(w, w.to));
  }
}

// ---- the alarm's editor, over the whole page: the hour and the minutes on two upright wheels side by side, how it
// repeats (a tap goes round Once, Weekdays, Every day, Weekend), Delete, Done. Each wheel shows its number in the
// middle, big and bright on a band, and two either side, smaller and dimmer towards the ends; they go round (23 then
// 00, 59 then 00). A finger sliding up or down over a wheel (the hour left of the middle, the minutes right of it)
// turns it, one number per ED_PX; a tap on a number above or below brings it to the middle. Seven labels a wheel are
// made with the page and moved, never made again while it turns. The alarm takes the number in the middle as it goes.
static const int ED_CY = 98;                                 // the middle row, on the screen
static const int ED_BOX_Y = EDGE_TOP + 2, ED_BOX_H = 188 - ED_BOX_Y;  // the wheels, clear of the edges and the buttons
static const int ED_SPLIT = SCREEN_W / 2, ED_SLOTS = 7;      // the hour left of it, the minutes right
static const int ED_BOX_X[2] = {EDGE_LEFT + 4, ED_SPLIT}, ED_BOX_W[2] = {ED_SPLIT - EDGE_LEFT - 4, SCREEN_W - ED_SPLIT};
static const int ED_CX[2] = {96, 224};                       // each wheel's middle, on the screen
static const int ED_NEAR = 46, ED_ROW = 32;                  // the next numbers 46 px from the middle, then 32 px apart
static const float ED_PX = 36, ED_FAR = 2.6f;                // px of finger per number; past ED_FAR rows, out of sight
struct EdSlot { lv_obj_t *num; int value; uint8_t font, mix, opa; };
static EdSlot edSlot[2][ED_SLOTS];
static Wheel edWheel[2] = {{0, 23, true, ED_PX, PK_STILL, 7, 7, 7, 7, -1000}, {0, 59, true, ED_PX, PK_STILL, 0, 0, 0, 0, -1000}};
static volatile bool edLive = false;  // the wheels are on screen: the touch task may start a slide over them

// lays a wheel's labels out for its pos: the font, the colour and the opacity grow towards the middle
static void editorDraw(int c) {
  Wheel &w = edWheel[c];
  if (fabsf(w.pos - w.drawn) < 0.002f) return;
  w.drawn = w.pos;
  static const lv_font_t *const FONTS[4] = {&font16, &font24, &font48, &fontDigits};
  bool used[ED_SLOTS] = {};
  int first = (int)floorf(w.pos) - 2;
  char b[8];
  for (int i = first; i <= first + 5; i++) {
    float d = i - w.pos, a = fabsf(d);
    if (a >= ED_FAR) continue;
    int s = ((i % ED_SLOTS) + ED_SLOTS) % ED_SLOTS, v = wheelValue(w, i);  // a row keeps its label while it is on screen
    used[s] = true;
    EdSlot &r = edSlot[c][s];
    float off = a <= 1 ? ED_NEAR * a : ED_NEAR + ED_ROW * (a - 1);
    uint8_t font = a < 0.35f ? 3 : a < 0.7f ? 2 : a < 1.5f ? 1 : 0, mix = a < 1 ? (uint8_t)((1 - a) * 255 + 0.5f) : 0;
    lv_opa_t opa = a <= 1 ? LV_OPA_COVER : a <= 2 ? (lv_opa_t)(255 - 135 * (a - 1)) : (lv_opa_t)(120 * (ED_FAR - a) / (ED_FAR - 2));
    if (r.value != v) {
      r.value = v;
      snprintf(b, sizeof(b), "%02d", v);
      lv_label_set_text(r.num, b);
    }
    int lh = lv_font_get_line_height(FONTS[font]);
    if (r.font != font) {
      r.font = font;
      lv_obj_set_style_text_font(r.num, FONTS[font], 0);
      lv_obj_set_height(r.num, lh);
    }
    if (r.mix != mix) r.mix = mix, lv_obj_set_style_text_color(r.num, lv_color_mix(lv_color_hex(0xFFFFFF), lv_color_hex(CK_DIM), mix), 0);
    if (r.opa != opa) r.opa = opa, lv_obj_set_style_text_opa(r.num, opa, 0);
    lv_obj_set_pos(r.num, ED_CX[c] - ED_BOX_X[c] - 60, ED_CY - ED_BOX_Y + (int)lroundf(d < 0 ? -off : off) - lh / 2);
    show(r.num, true);
  }
  for (int s = 0; s < ED_SLOTS; s++)
    if (!used[s]) show(edSlot[c][s].num, false);
}

// where the wheels will stop, taken by the alarm (and, with no alarm open, only stopped)
static void editorSettle() {
  for (int c = 0; c < 2; c++) {
    int v = wheelSettle(edWheel[c]);
    if (editing < 0 || editing >= alarmCount) continue;
    uint8_t &field = c ? alarms[editing].minute : alarms[editing].hour;
    if (field != v) field = v, alarms[editing].fired = 0;
  }
}

static void editorBuild(lv_obj_t *p) {
  Alarm &a = alarms[editing];
  lv_obj_t *e = panel(p, 0, 0, SCREEN_W, SCREEN_H, 0x080A10, 0);
  words(e, &font16, CK_TEXT, 12, 6, 150, uiFrench ? "Alarme" : "Alarm");
  panel(e, 30, ED_CY - 32, SCREEN_W - 60, 64, CK_CARD, 14);  // the band behind the middle row
  words(e, &fontDigits, CK_TEXT, ED_SPLIT - 20, ED_CY - lv_font_get_line_height(&fontDigits) / 2, 40, ":", LV_TEXT_ALIGN_CENTER);
  for (int c = 0; c < 2; c++) {
    Wheel &w = edWheel[c];
    if (w.mode == PK_STILL) wheelStop(w, c ? a.minute : a.hour);  // else it goes on turning where it was
    w.drawn = -1000;
    lv_obj_t *box = panel(e, ED_BOX_X[c], ED_BOX_Y, ED_BOX_W[c], ED_BOX_H, 0, 0);  // the numbers end at its edges
    lv_obj_set_style_bg_opa(box, LV_OPA_TRANSP, 0);
    for (auto &r : edSlot[c]) {
      r.num = words(box, &font16, CK_DIM, 0, 0, 120, "", LV_TEXT_ALIGN_CENTER);
      lv_label_set_long_mode(r.num, LV_LABEL_LONG_CLIP);
      r.value = -1, r.font = 0, r.mix = 0, r.opa = LV_OPA_COVER;
      show(r.num, false);
    }
    static const int8_t STEP[4] = {-2, -1, 1, 2};  // a tap above or below the middle: that far
    static const int16_t FROM[4] = {ED_BOX_Y, ED_CY - 62, ED_CY + 24, ED_CY + 62}, TO[4] = {ED_CY - 62, ED_CY - 24, ED_CY + 62, ED_BOX_Y + ED_BOX_H};
    for (int k = 0; k < 4; k++) clockHit(ED_BOX_X[c], FROM[k], ED_BOX_W[c], TO[k] - FROM[k], c ? CA_MINUTE : CA_HOUR, STEP[k]);
    editorDraw(c);
  }
  edLive = true;
  char b[40], rep[32];
  snprintf(b, sizeof(b), LV_SYMBOL_REFRESH " %s", repeatText(a.days, rep, sizeof(rep)));
  clockButton(e, 8, 192, 140, 40, CK_BTN, CK_TEXT, &font14, b, CA_REPEAT);
  clockButton(e, 156, 192, 76, 40, CK_DEL, CK_DEL_TEXT, &font14, uiFrench ? "Effacer" : "Delete", CA_DELETE);
  clockButton(e, 240, 192, 72, 40, LAV, LAV_DARK, &font14, uiFrench ? "OK" : "Done", CA_DONE);
}

// ---- the minutes of a new timer, a wheel lying on its side: the minute at its pos is in the big circle in the
// middle, the next ones 64 and 106 px either side; one minute per PICK_PX of finger, left for more. A tap on a
// neighbour slides it by one. Seven circles are made with the page and moved, never made again while it moves.
static const int PICK_CY = 92, PICK_SLOTS = 7;
static const int PICK_BOX_X = RAIL_W, PICK_BOX_Y = PICK_CY - 46, PICK_BOX_W = SCREEN_W - RAIL_W, PICK_BOX_H = 92;
static const float PICK_PX = 34;  // px of finger per minute
static struct { lv_obj_t *dot, *num; int value, size; uint8_t font, mix, opa; } pickSlot[PICK_SLOTS];
static Wheel pickWheel = {TIMER_MIN, TIMER_MAX, false, PICK_PX, PK_STILL, 5, 5, 5, 5, -1000};
static Wheel pomoWheel = {1, 90, false, PICK_PX, PK_STILL, 25, 25, 25, 25, -1000};  // the same circles, a pomodoro length
static volatile bool pickLive = false;  // the circles are on screen: the touch task may start a slide over them

static Wheel &pickActive() { return clockTab == 3 ? pomoWheel : pickWheel; }  // the wheel the circles show

// asked by the touch task (main.cpp) once a finger has set off from x, y by dx, dy: does it turn a wheel? 1 the
// timer's minutes (sideways over the row of circles, not the rail), 2 the alarm's (up or down over either wheel), 0 not
static uint8_t clockSlideAt(int x, int y, int dx, int dy) {
  if (uiPage != PAGE_ALARMS) return 0;
  if (edLive) return abs(dy) > abs(dx) && x >= ED_BOX_X[0] && y >= ED_BOX_Y && y < ED_BOX_Y + ED_BOX_H ? 2 : 0;
  return pickLive && abs(dx) > abs(dy) && x >= PICK_BOX_X + 4 && y >= PICK_BOX_Y && y < PICK_BOX_Y + PICK_BOX_H ? 1 : 0;
}

// where the timer's wheel will stop: what Start starts, and what the page keeps when it is left
static void pickSettle() { timerPick = wheelSettle(pickWheel); }

// a G_DRAG or G_DROP from the touch task: the wheel the finger came down on, at x0, y0, follows it
static void clockSlide(const Touched &t) {
  if (edLive && editing >= 0) return wheelDrag(edWheel[t.x0 >= ED_SPLIT], t, t.y);
  if (!pickLive || editing >= 0 || (clockTab != 1 && !(clockTab == 3 && pomoEditing >= 0))) return;
  wheelDrag(pickActive(), t, t.x);
}

// lays the seven circles out for the wheel's pos: the size, the colour and the font grow towards the middle
static void pickerDraw(Wheel &w) {
  float pickPos = w.pos;
  if (fabsf(pickPos - w.drawn) < 0.002f) return;
  w.drawn = pickPos;
  bool used[PICK_SLOTS] = {};
  int first = (int)floorf(pickPos) - 2;
  static const lv_font_t *const FONTS[3] = {&font14, &font24, &font48};
  char b[8];
  for (int i = first; i <= first + 5; i++) {
    float d = i - pickPos, a = fabsf(d);
    if (i < w.lo || i > w.hi || a >= 3) continue;
    int s = ((i % PICK_SLOTS) + PICK_SLOTS) % PICK_SLOTS;  // a minute keeps its circle while it is on screen
    used[s] = true;
    auto &c = pickSlot[s];
    float off = a <= 1 ? 64 * a : a <= 2 ? 64 + 42 * (a - 1) : 106 + 34 * (a - 2);
    float mid = a < 1 ? 1 - a : 0;  // 1 in the middle, 0 from a neighbour out
    int size = a < 1 ? (int)(80 - 44 * a + 0.5f) : a < 2 ? 36 : (int)(36 - 8 * (a - 2) + 0.5f);
    int x = BODY_CX - PICK_BOX_X + (int)lroundf(d < 0 ? -off : off) - size / 2, y = PICK_CY - PICK_BOX_Y - size / 2;
    uint8_t font = mid > 0.65f ? 2 : mid > 0.3f ? 1 : 0, mix = (uint8_t)(mid * 255 + 0.5f);
    lv_opa_t opa = a <= 2 ? LV_OPA_COVER : (lv_opa_t)(255 * (3 - a));
    if (c.value != i) {
      c.value = i;
      snprintf(b, sizeof(b), "%d", i);
      lv_label_set_text(c.num, b);
    }
    if (c.font != font) c.font = font, lv_obj_set_style_text_font(c.num, FONTS[font], 0);
    if (c.mix != mix) {
      c.mix = mix;
      lv_obj_set_style_bg_color(c.dot, lv_color_mix(lv_color_hex(0x44464F), lv_color_hex(0x34363F), mix), 0);
      lv_obj_set_style_text_color(c.num, lv_color_mix(lv_color_hex(0xFFFFFF), lv_color_hex(CK_DIM), mix), 0);
    }
    if (c.opa != opa) {
      c.opa = opa;
      lv_obj_set_style_bg_opa(c.dot, opa, 0);
      lv_obj_set_style_text_opa(c.num, opa, 0);
    }
    if (c.size != size) {
      c.size = size;
      lv_obj_set_size(c.dot, size, size);
      lv_obj_set_style_radius(c.dot, size / 2, 0);
    }
    lv_obj_set_pos(c.dot, x, y);  // unchanged, LVGL does nothing
    int lh = lv_font_get_line_height(FONTS[font]);  // the number centred, and raised over "min" in the middle
    lv_obj_set_pos(c.num, 0, (int)lroundf((1 - mid) * (size - lh) / 2 + mid * 2));
    lv_obj_set_size(c.num, size, lh);
    show(c.dot, true);
  }
  for (int s = 0; s < PICK_SLOTS; s++)
    if (!used[s]) show(pickSlot[s].dot, false);
}

// every loop: the wheels on screen follow the finger, or ease out to where they stop; the alarm open takes its time
static void wheelsTick() {
  static uint32_t ticked = 0;
  uint32_t now = millis(), dt = now - ticked;
  ticked = now;
  if (uiPage != PAGE_ALARMS) return;
  if (pickLive) {
    Wheel &w = pickActive();
    wheelTick(w, now, dt);
    if (&w == &pickWheel) timerPick = wheelShown(w);
    pickerDraw(w);
  }
  if (edLive && editing >= 0 && editing < alarmCount) {
    Alarm &a = alarms[editing];
    for (int c = 0; c < 2; c++) {
      wheelTick(edWheel[c], now, dt);
      uint8_t v = wheelShown(edWheel[c]), &field = c ? a.minute : a.hour;
      if (field != v) field = v, a.fired = 0;
      editorDraw(c);
    }
  }
}

// the row of circles for a wheel, "min" under the middle one
static void pickerCircles(lv_obj_t *p, Wheel &w) {
  lv_obj_t *box = panel(p, PICK_BOX_X, PICK_BOX_Y, PICK_BOX_W, PICK_BOX_H, 0, 0);  // the circles go under the rail
  lv_obj_set_style_bg_opa(box, LV_OPA_TRANSP, 0);
  for (auto &c : pickSlot) {
    c.dot = panel(box, 0, 0, 36, 36, 0x34363F, 18);
    c.num = words(c.dot, &font14, CK_DIM, 0, 0, 36, "", LV_TEXT_ALIGN_CENTER);
    lv_label_set_long_mode(c.num, LV_LABEL_LONG_CLIP);
    c.value = -1, c.size = 36, c.font = 0, c.mix = 0, c.opa = LV_OPA_COVER;
    show(c.dot, false);
  }
  static const int8_t STEP[4] = {-2, -1, 1, 2};
  static const int16_t DX[4] = {-106, -64, 64, 106};
  for (int k = 0; k < 4; k++) clockHit(BODY_CX + DX[k] - 21, PICK_CY - 30, 42, 60, CA_PICK, STEP[k]);
  words(p, &font14, CK_DIM, BODY_CX - 40, PICK_CY - 40 + 54, 80, "min", LV_TEXT_ALIGN_CENTER);
  pickLive = true;
  w.drawn = -1000;
  pickerDraw(w);
}

// how many minutes: the wheel, and Start under it
static void pickerBuild(lv_obj_t *p) {
  ckTitle(p, "Timer", "Minuteur");
  if (pickWheel.mode == PK_STILL) wheelStop(pickWheel, timerPick);
  pickerCircles(p, pickWheel);
  if (userTimers() < USER_TIMERS)
    clockButton(p, BODY_CX - 60, 150, 120, 40, 0xECE2D2, 0x1E1C24, &font16, uiFrench ? "Démarrer" : "Start", CA_START);
  else
    words(p, &font14, CK_DIM, RAIL_W, 162, SCREEN_W - RAIL_W, uiFrench ? "3 minuteurs au plus" : "3 timers at most", LV_TEXT_ALIGN_CENTER);
}

static lv_obj_t *progressArc(lv_obj_t *in, int x, int y, int d, uint32_t color) {  // full when it starts, empty at the end
  lv_obj_t *a = lv_arc_create(in);
  lv_obj_remove_style_all(a);
  lv_obj_set_pos(a, x, y);
  lv_obj_set_size(a, d, d);
  lv_arc_set_rotation(a, 270);
  lv_arc_set_bg_angles(a, 0, 360);
  lv_arc_set_range(a, 0, 1000);
  lv_arc_set_value(a, 1000);
  lv_obj_set_style_arc_width(a, 4, LV_PART_MAIN);
  lv_obj_set_style_arc_color(a, lv_color_hex(0x2E313C), LV_PART_MAIN);
  lv_obj_set_style_arc_width(a, 4, LV_PART_INDICATOR);
  lv_obj_set_style_arc_color(a, lv_color_hex(color), LV_PART_INDICATOR);
  lv_obj_set_style_arc_rounded(a, true, LV_PART_INDICATOR);
  return a;
}

static void timersRefresh() {
  char b[16];
  for (auto &v : timerView) {
    uint32_t left, total;
    bool paused;
    if (!v.arc || !entryTimes(v.entry, &left, &total, &paused)) continue;
    lv_arc_set_value(v.arc, total ? (int16_t)((uint64_t)min(left, total) * 1000 / total) : 0);
    leftText(left, b, sizeof(b));
    say(v.left, b);
    uint32_t m = (left + 59999) / 60000;
    if (m >= 60) snprintf(b, sizeof(b), "%uh", (unsigned)(m / 60));
    else snprintf(b, sizeof(b), "%um", (unsigned)m);
    say(v.mins, b);
  }
}

// the running timers: a ring of what is left, the time, pause and cancel; the hub's, set by voice, only to see
static void timersBuild(lv_obj_t *p) {
  ckTitle(p, "Timer", "Minuteur");
  int e[MAX_TIMERS + 1], n = timerList(e);
  timerAt = constrain(timerAt, 0, max(n - TIMER_ROWS, 0));
  char name[40];
  for (int r = 0; r < TIMER_ROWS && timerAt + r < n; r++) {
    int entry = e[timerAt + r], y = LIST_Y + r * (TIMER_H + 4);
    bool hub = entry == HUB_ENTRY, paused = !hub && boardTimers[entry].paused;
    panel(p, BODY_X, y, BODY_W, TIMER_H, CK_CARD, 14);
    TimerRowView &v = timerView[r];
    v.entry = entry;
    v.arc = progressArc(p, BODY_X + 4, y + 4, 40, paused ? 0x6E7284 : LAV);
    v.mins = words(p, &font14, CK_TEXT, BODY_X + 4, y + 4 + (40 - lv_font_get_line_height(&font14)) / 2, 40, "", LV_TEXT_ALIGN_CENTER);
    if (hub) strlcpy(name, *timerLabel ? timerLabel : uiFrench ? "Minuteur" : "Timer", sizeof(name));
    else timerName(boardTimers[entry], name, sizeof(name), false);
    words(p, &font14, CK_DIM, BODY_X + 52, y + 5, 106, name);
    v.left = words(p, &font24, paused ? CK_DIM : CK_TEXT, BODY_X + 52, y + 19, 106, "");
    if (hub) {
      words(p, &font14, CK_DIM, BODY_X + 160, y + 16, 80, uiFrench ? "par la voix" : "by voice", LV_TEXT_ALIGN_RIGHT);
    } else {
      clockButton(p, BODY_X + 160, y + 6, 36, 36, CK_BTN, CK_TEXT, &font16, paused ? LV_SYMBOL_PLAY : LV_SYMBOL_PAUSE, CA_PAUSE, entry, 3);
      clockButton(p, BODY_X + 202, y + 6, 36, 36, CK_DEL, CK_DEL_TEXT, &font16, LV_SYMBOL_CLOSE, CA_CANCEL, entry, 3);
    }
  }
  scrollBar(p, n, TIMER_ROWS, timerAt, TIMER_H + 4);
  if (userTimers() < USER_TIMERS)
    clockButton(p, NEW_X, NEW_Y, NEW_W, NEW_H, LAV, LAV_DARK, &font14, uiFrench ? LV_SYMBOL_PLUS " Nouveau" : LV_SYMBOL_PLUS " New",
                CA_ADD_TIMER);
  timersRefresh();
}

static void watchBuild(lv_obj_t *p) {
  ckTitle(p, "Stopwatch", "Chrono");
  char b[24];
  watchFormat(watchNow(), b, sizeof(b));
  watchText = words(p, &font48, CK_TEXT, RAIL_W, 40, SCREEN_W - RAIL_W, b, LV_TEXT_ALIGN_CENTER);
  bool run = watch.run;
  clockButton(p, BODY_CX - 106, 108, 100, 40, run ? CK_BTN : LAV, run ? CK_TEXT : LAV_DARK, &font16,
              run ? "Pause" : uiFrench ? "Démarrer" : "Start", CA_WATCH_GO);
  clockButton(p, BODY_CX + 6, 108, 100, 40, CK_BTN, CK_TEXT, &font16, run ? (uiFrench ? "Tour" : "Lap") : (uiFrench ? "Effacer" : "Reset"),
              CA_WATCH_LAP);
  for (int i = 0; i < min(watch.lapCount, 3); i++) {
    int y = 160 + i * 24;
    snprintf(b, sizeof(b), "%s %d", uiFrench ? "Tour" : "Lap", watch.lapCount - i);
    words(p, &font14, CK_DIM, 84, y, 100, b);
    watchFormat(watch.laps[i], b, sizeof(b));
    words(p, &font14, CK_TEXT, 200, y, 106, b, LV_TEXT_ALIGN_RIGHT);
  }
}

// ---- the pomodoro's tab. Idle: the three lengths on a card (a tap puts one on the wheel), the rounds, Start focus.
// Running, paused or waiting: a ring of what is left round the time, the phase, the rounds, two buttons at the bottom.
static const int PO_CARD_Y = 32, PO_CARD_H = 74, PO_RING_D = 164, PO_RING_CY = 101, PO_BTN_Y = 192, PO_BTN_W = 112, PO_BTN_H = 40;

static void pomoEditClose() {  // where the wheel will stop is the length, kept
  if (pomoEditing < 0) return;
  int v = constrain(wheelSettle(pomoWheel), 1, (int)POMO_HI[pomoEditing]);
  if (v != pomoLen[pomoEditing]) pomoLen[pomoEditing] = v, pomoSave();
  pomoEditing = -1;
}

// the rounds: done red, the focus going on orange, the rest dim
static void pomoDots(lv_obj_t *p, int cx, int y, int d, int pitch) {
  bool focusing = (pomo.state == PO_RUN || pomo.state == PO_PAUSED) && pomo.phase == PH_FOCUS;
  int x = cx - ((POMO_ROUNDS - 1) * pitch + d) / 2;
  for (int i = 0; i < POMO_ROUNDS; i++)
    panel(p, x + i * pitch, y, d, d, i < pomo.done ? CK_RED : focusing && i == pomo.round - 1 ? CK_ACCENT : PO_DOT, d / 2);
}

static void pomoButton(lv_obj_t *p, int x, int w, uint32_t bg, uint32_t fg, const char *text, uint8_t act) {
  clockButton(p, x, PO_BTN_Y, w, PO_BTN_H, bg, fg, fitFont(text, w - 12), text, CA_POMO, act);
}

static void pomoRefresh() {
  if (!pomoTime) return;
  uint32_t left = pomoLeft(), s = (left + 999) / 1000;
  if (pomoArc) lv_arc_set_value(pomoArc, pomo.total ? (int16_t)((uint64_t)min(left, pomo.total) * 1000 / pomo.total) : 0);
  char b[12];
  snprintf(b, sizeof(b), "%02u:%02u", (unsigned)(s / 60), (unsigned)(s % 60));
  say(pomoTime, b);
}

static void pomoIdleBuild(lv_obj_t *p) {
  ckTitle(p, "Pomodoro", "Pomodoro");
  static const int COL_W[3] = {98, 74, 74};  // the focus's French word is the longest
  static const char *const LABEL[2][3] = {{"Focus", "Break", "Long"}, {"Concentration", "Pause", "Longue"}};
  panel(p, BODY_X, PO_CARD_Y, BODY_W, PO_CARD_H, CK_CARD, 14);
  char b[8];
  for (int f = 0, x = BODY_X; f < 3; x += COL_W[f++]) {
    snprintf(b, sizeof(b), "%d", pomoLen[f]);
    words(p, &font24, f ? PO_GREEN : CK_RED, x, PO_CARD_Y + 12, COL_W[f], b, LV_TEXT_ALIGN_CENTER);
    words(p, &font14, CK_DIM, x, PO_CARD_Y + 46, COL_W[f], LABEL[uiFrench][f], LV_TEXT_ALIGN_CENTER);
    clockHit(x, PO_CARD_Y, COL_W[f], PO_CARD_H, CA_POMO_FIELD, f);
  }
  words(p, &font14, CK_DIM, RAIL_W, 116, SCREEN_W - RAIL_W, uiFrench ? "4 tours, puis une longue pause" : "4 rounds, then a long break",
        LV_TEXT_ALIGN_CENTER);
  pomoDots(p, BODY_CX, 141, 10, 18);
  clockButton(p, BODY_CX - 80, 164, 160, 44, PO_CREAM, PO_INK, &font16, uiFrench ? "Démarrer" : "Start focus", CA_POMO, PA_START_FOCUS);
}

// one length on the wheel, Done under it
static void pomoEditBuild(lv_obj_t *p) {
  static const char *const NAME[2][3] = {{"Focus", "Break", "Long break"}, {"Concentration", "Pause", "Longue pause"}};
  int f = pomoEditing;
  ckTitle(p, NAME[0][f], NAME[1][f]);
  pomoWheel.lo = 1, pomoWheel.hi = POMO_HI[f];
  if (pomoWheel.mode == PK_STILL) wheelStop(pomoWheel, pomoLen[f]);
  pickerCircles(p, pomoWheel);
  clockButton(p, BODY_CX - 60, 150, 120, 40, LAV, LAV_DARK, &font16, uiFrench ? "OK" : "Done", CA_POMO_DONE);
}

static void pomoRunBuild(lv_obj_t *p) {
  ckTitle(p, "Pomodoro", "Pomodoro");
  char b[16];
  snprintf(b, sizeof(b), "%d / %d", pomo.round, POMO_ROUNDS);
  words(p, &font16, CK_DIM, 252, 28, 60, b, LV_TEXT_ALIGN_RIGHT);  // under the signal and the battery, clear of the ring
  bool paused = pomo.state == PO_PAUSED, waiting = pomo.state == PO_WAIT;
  pomoArc = progressArc(p, BODY_CX - PO_RING_D / 2, PO_RING_CY - PO_RING_D / 2, PO_RING_D, paused ? 0x6E7284 : pomoColor(pomo.phase));
  lv_obj_set_style_arc_width(pomoArc, 8, LV_PART_MAIN);
  lv_obj_set_style_arc_width(pomoArc, 8, LV_PART_INDICATOR);
  int baseline = PO_RING_CY + 11;  // the digits' foot, so that they sit in the middle of the ring
  pomoTime = words(p, &font48, paused ? CK_DIM : CK_TEXT, BODY_CX - 80, baseline - (font48.line_height - font48.base_line), 160, "",
                   LV_TEXT_ALIGN_CENTER);
  const char *name = waiting ? pomoEndTitle(pomo.phase) : pomoPhaseName(pomo.phase);
  words(p, fitFont(name, 128), pomoColor(pomo.phase), BODY_CX - 64, PO_RING_CY + 17, 128, name, LV_TEXT_ALIGN_CENTER);
  pomoDots(p, BODY_CX, PO_RING_CY + 43, 8, 16);
  int left = BODY_CX - 4 - PO_BTN_W, right = BODY_CX + 4;
  if (pomo.state == PO_RUN) {
    pomoButton(p, left, PO_BTN_W, CK_BTN, CK_TEXT, "Pause", PA_PAUSE);
    pomoButton(p, right, PO_BTN_W, CK_BTN, CK_TEXT, uiFrench ? "Passer" : "Skip", PA_SKIP);
  } else if (paused) {
    pomoButton(p, left, PO_BTN_W, PO_CREAM, PO_INK, uiFrench ? "Reprendre" : "Resume", PA_RESUME);
    pomoButton(p, right, PO_BTN_W, CK_DEL, CK_DEL_TEXT, uiFrench ? "Arrêter" : "Stop", PA_STOP);
  } else if (pomo.phase == PH_FOCUS) {  // waiting, after a focus
    pomoButton(p, left, PO_BTN_W, PO_CREAM, PO_INK, uiFrench ? "Faire la pause" : "Start break", PA_START_BREAK);
    pomoButton(p, right, PO_BTN_W, CK_BTN, CK_TEXT, uiFrench ? "Sauter la pause" : "Skip break", PA_START_FOCUS);
  } else {  // waiting, after a break
    pomoButton(p, BODY_CX - PO_BTN_W / 2, PO_BTN_W, PO_CREAM, PO_INK, uiFrench ? "Démarrer" : "Start focus", PA_START_FOCUS);
  }
  pomoRefresh();
}

static void pomoBuild(lv_obj_t *p) {
  if (pomoEditing >= 0) pomoEditBuild(p);
  else if (pomo.state == PO_IDLE) pomoIdleBuild(p);
  else pomoRunBuild(p);
}

static bool pickerShown() {
  int e[MAX_TIMERS + 1];
  return timerPicking || !timerList(e);
}

// what the page is made of: when it changes, the page is built again
static uint32_t clockShape() {
  uint32_t k = clockTab | (uint32_t)(editing + 1) << 2 | (uint32_t)uiFrench << 6 | (uint32_t)(uiNow() == 0) << 7;
  if (clockTab == 1) {
    uint32_t now = uiNow();
    k |= (uint32_t)pickerShown() << 8 | (uint32_t)(now && timerDue > now) << 9;
    for (int i = 0; i < MAX_TIMERS; i++) {
      const BoardTimer &t = boardTimers[i];
      k |= (uint32_t)(t.used | t.paused << 1 | t.snooze << 2) << (10 + 3 * i);
    }
  } else if (clockTab == 3) {
    k |= (uint32_t)(pomo.state | pomo.phase << 2 | (pomoEditing + 1) << 4 | pomo.done << 6 | pomo.round << 9) << 8;
  }
  return k;
}

static void clockBuild() {
  lv_obj_t *p = pageBox[PAGE_ALARMS];
  pickLive = false;
  edLive = false;
  lv_obj_clean(p);
  clockHitCount = 0;
  watchText = nullptr;
  pomoArc = pomoTime = nullptr;
  for (auto &v : timerView) v = TimerRowView();
  if (editing >= alarmCount) editing = -1;
  if (editing >= 0 || clockTab != 1 || !pickerShown()) pickSettle();  // the minutes keep moving only if they are drawn again
  if (editing < 0) editorSettle();  // the same for the alarm's wheels
  clockBuilt = true;
  clockShaped = clockShape();
  if (editing >= 0) return editorBuild(p);
  railBuild(p);
  if (clockTab == 0) alarmsBuild(p);
  else if (clockTab == 1) pickerShown() ? pickerBuild(p) : timersBuild(p);
  else if (clockTab == 2) watchBuild(p);
  else pomoBuild(p);
}

static void drawClockApp() {
  if (!clockBuilt || clockShape() != clockShaped) clockBuild();
  if (clockTab == 1 && editing < 0) timersRefresh();
  if (clockTab == 3 && editing < 0) pomoRefresh();
}

static void editorClose() {
  if (editing < 0) return;
  editorSettle();  // still turning: where the wheels will stop
  editing = -1;
  alarmsSort();
  alarmsSave();
}

static void clockAct(uint8_t act, int arg) {
  Alarm *a = editing >= 0 && editing < alarmCount ? &alarms[editing] : nullptr;
  BoardTimer *t = arg >= 0 && arg < MAX_TIMERS && boardTimers[arg].used ? &boardTimers[arg] : nullptr;
  switch (act) {
    case CA_TAB:  // a tab opens on its list (the Timer entry again: back to it from the picker)
      timerPicking = false;
      pomoEditClose();
      clockTab = arg;
      break;
    case CA_POMO_FIELD:
      if (arg >= 0 && arg < 3 && pomo.state == PO_IDLE) pomoEditing = arg;
      break;
    case CA_POMO_DONE:
      pomoEditClose();
      break;
    case CA_POMO:
      pomoDo(arg);
      break;
    case CA_ALARM:
      if (arg < alarmCount) editing = arg;
      break;
    case CA_SWITCH:
      if (arg < alarmCount) alarms[arg].on = !alarms[arg].on, alarms[arg].missed = false, alarmsSave();
      break;
    case CA_ADD_ALARM:  // 07:00, once, on; the editor opens on it
      if (alarmCount < MAX_ALARMS) {
        alarms[alarmCount] = Alarm();
        alarms[alarmCount].hour = 7;
        alarms[alarmCount].on = true;
        editing = alarmCount++;
      }
      break;
    case CA_REPEAT:
      if (a) a->days = a->days == 0 ? 0x1F : a->days == 0x1F ? 0x7F : a->days == 0x7F ? 0x60 : 0;
      break;
    case CA_DELETE:
      if (!a) break;
      for (int i = editing; i < alarmCount - 1; i++) alarms[i] = alarms[i + 1];
      alarmCount--;
      editing = -1;
      editorSettle();  // the wheels stop, on nothing
      alarmsSave();
      break;
    case CA_DONE:
      if (a) a->on = true;
      editorClose();
      break;
    case CA_PICK:
      timerPick = constrain(timerPick + arg, TIMER_MIN, TIMER_MAX);
      break;
    case CA_START:
      pickSettle();  // still gliding: where it will stop
      if (userTimers() < USER_TIMERS) timerStart((uint32_t)timerPick * 60000u, "", false), timerPicking = false, timerAt = 0;
      break;
    case CA_ADD_TIMER:
      timerPicking = true;
      break;
    case CA_PAUSE:
      if (t && t->paused) t->end = millis() + t->left, t->paused = false;
      else if (t) t->left = timerLeft(*t), t->paused = true;
      break;
    case CA_CANCEL:
      if (t) t->used = false;
      break;
    case CA_WATCH_GO:
      if (watch.run) watch.acc += millis() - watch.t0, watch.run = false;
      else watch.t0 = millis(), watch.run = true;
      break;
    case CA_WATCH_LAP:
      if (watch.run) {
        memmove(watch.laps + 1, watch.laps, 2 * sizeof(watch.laps[0]));
        watch.laps[0] = watchNow();
        watch.lapCount++;
      } else {
        watch.acc = 0, watch.lapCount = 0;
      }
      break;
  }
}

static void clockTapped(const Touched &t) {
  if (t.x < 0) return;  // the touch that only woke the screen
  drawClockApp();        // what the finger saw, should a timer have ended meanwhile
  for (int i = clockHitCount - 1; i >= 0; i--) {  // the last drawn is on top
    const ClockHit &h = clockHits[i];
    if (t.x < h.x || t.x >= h.x + h.w || t.y < h.y || t.y >= h.y + h.h) continue;
    if (h.act == CA_PICK) return wheelStep(pickActive(), h.arg, PICK_STEP_MS);  // the wheel slides there: nothing is built again
    if (h.act == CA_HOUR || h.act == CA_MINUTE) return wheelStep(edWheel[h.act == CA_MINUTE], h.arg, PICK_STEP_MS);
    clockAct(h.act, h.arg);
    clockBuilt = false;
    drawClockApp();
    return;
  }
}

// sideways on the picker but not over the row (the row itself slides, clockSlide): five at a time, left for more
static void clockSwipe(int dir) {
  if (editing >= 0 || (clockTab != 1 && clockTab != 3) || !pickLive) return;
  wheelStep(pickActive(), dir * 5, PICK_SWIPE_MS);
}

static void clockScroll(int by) {  // up and down over a list longer than the screen
  int e[MAX_TIMERS + 1];
  if (editing >= 0) return;
  if (clockTab == 0) alarmAt = constrain(alarmAt + by, 0, max(alarmCount - ALARM_ROWS, 0));
  else if (clockTab == 1 && !pickerShown()) timerAt = constrain(timerAt + by, 0, max(timerList(e) - TIMER_ROWS, 0));
  else return;
  clockBuilt = false;
  drawClockApp();
}

// what Back closes inside the app before it leaves: the editor, the picker over running timers, a pomodoro length's
// wheel
static bool clockInner() {
  int e[MAX_TIMERS + 1];
  return editing >= 0 || (clockTab == 1 && timerPicking && timerList(e)) || (clockTab == 3 && pomoEditing >= 0);
}

static void clockBackInner() {
  if (editing >= 0) editorClose();
  else if (pomoEditing >= 0) pomoEditClose();
  else timerPicking = false;
  clockBuilt = false;
}

static void clockEnter() {
  *missedText = 0;  // seen
  editing = -1;
  pomoEditClose();
  timerPicking = false;
  pickSettle();
  editorSettle();
  clockBuilt = false;
}

static void clockLeave() {
  editorClose();
  pomoEditClose();  // the pomodoro itself goes on counting
  timerPicking = false;
  pickLive = false;
  edLive = false;
  pickSettle();
  for (int i = 0; i < alarmCount; i++) alarms[i].missed = false;
  lv_obj_clean(pageBox[PAGE_ALARMS]);  // nothing kept while away
  clockHitCount = 0;
  watchText = nullptr;
  pomoArc = pomoTime = nullptr;
  for (auto &v : timerView) v = TimerRowView();
  clockBuilt = false;
}

static void clockBegin() {
  alarmsLoad();
  pomoLoad();
  alertBegin();
}

// ---- asked for by the hub (frame 'k', for a whiteboard chip: board.h): a timer of `arg` minutes, an alarm once at
// `arg` (HH:MM; one already there at that time, once, is only switched on), a pomodoro's focus. `label` names the timer
// or a new alarm. Done as the app's own buttons do it, within the same limits: false when it cannot be (three timers
// running, eight alarms, a pomodoro on a break or paused, an argument out of range).
static bool clockCommand(const char *what, const char *arg, const char *label) {
  if (!strcmp(what, "timer")) {
    int n = strlen(arg), m = atoi(arg);
    if (n < 1 || n > 3 || strspn(arg, "0123456789") != (size_t)n || m < TIMER_MIN || m > TIMER_MAX || userTimers() >= USER_TIMERS)
      return false;
    timerStart((uint32_t)m * 60000u, label, false);
    clockBuilt = false;
    return true;
  }
  if (!strcmp(what, "alarm")) {
    if (strlen(arg) != 5 || arg[2] != ':' || strspn(arg, "0123456789") != 2 || strspn(arg + 3, "0123456789") != 2) return false;
    int h = atoi(arg), m = atoi(arg + 3);
    if (h > 23 || m > 59) return false;
    editorClose();  // an alarm open in the editor is kept as it stands: the list is sorted again
    Alarm *a = nullptr;
    for (int i = 0; i < alarmCount && !a; i++)
      if (alarms[i].hour == h && alarms[i].minute == m && !alarms[i].days) a = &alarms[i];
    if (!a) {
      if (alarmCount >= MAX_ALARMS) return false;
      a = &alarms[alarmCount++];
      *a = Alarm();
      a->hour = h, a->minute = m;
      strlcpy(a->label, label, sizeof(a->label));
    }
    a->on = true, a->missed = false;
    alarmsSort();
    alarmsSave();
    clockBuilt = false;
    return true;
  }
  if (!strcmp(what, "pomodoro")) {
    pomoEditClose();
    pomoDo(PA_START_FOCUS);  // from idle, or after a break; going on already: it stays as it is
    return pomo.state == PO_RUN && pomo.phase == PH_FOCUS;
  }
  return false;
}
