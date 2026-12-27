// Raoul firmware for the M5Stack Core2: ears, mouth and face (no camera). All thinking happens in the hub.
// Frame, both directions: A5 5A <type> <len u32 LE> <payload>
//   to host:   H hello, A mic audio (16 kHz s16 mono), B button (1 down, 0 up), I jpeg (always empty), X screenshot
//   from host: P speaker audio, Q stop speaking, F face ("state\ttitle\ttext\ttop\tseconds\tdots"),
//              G photo preview (u32 offset + RGB565), L led rgb, S snap, ? hello, X screenshot,
//              m the mic is off (1) or on (0), for the quick settings,
//              W a whiteboard card ("RB" then its version; anything else is the Wi-Fi set up over USB),
//              w a piece of one of its pictures (the cards: board.h),
//              k a timer, an alarm or a pomodoro for the Clock app, from a card's chip ("what\targ\tname\tcard\tchip"),
//              g (screenshot builds only, -DRAOUL_SHOTS) a screen to go to, by name ("home1", "clock-timer": pages.h)
// The "button" is a finger on Raoul's face, the side button (BOOT on the Freenove board), and on the Core2 the third
// circle under the screen too (the first two are back and home).
// Mic and speaker share a pin: Raoul cannot hear while it speaks, and sends silence meanwhile.
#include <Arduino.h>
#ifdef RAOUL_FNK
#include "fnk0104.h"
#else
#include <M5Unified.h>
#endif
#include <Update.h>
#include <lvgl.h>
#include "ui.h"
#include "link.h"

#if defined(RAOUL_TOUCHUI) && !defined(RAOUL_FNK)
#define RAOUL_CIRCLES  // the Core2's glass goes on over the three circles under its screen: they are buttons
#endif

static const uint32_t BAUD = 921600;  // the mic alone is 32 kB/s
static const int RATE = 16000;
static const int MIC_SAMPLES = 320;  // 20 ms
static const uint8_t VOLUME = 160;   // of 255
static const uint32_t HANGOVER = 400;  // ms of quiet before the mic comes back
static const size_t MAX_IN = 16384 + 16;  // a whiteboard card is 16 KB at most
static const size_t RING = 256 * 1024;

static uint32_t played = 0, junk = 0;
static uint8_t *ring;
static volatile size_t ringIn = 0, ringOut = 0;
static volatile bool ringFlush = false;

// A plugged cable does not mean anyone reads it: stream to USB only while the hub talks there.
static volatile uint32_t usbHeard = 0;
static bool usbListening() { return Serial && usbHeard && millis() - usbHeard < 12000; }

// Live sound is dropped rather than waited for: a jammed link must never hold everybody else up.
static bool usbRoom(size_t need) { return Serial.availableForWrite() >= (int)need; }

// to: 0 = whichever link the hub is on, 1 = USB, 2 = Wi-Fi
static void sendFrame(char type, const uint8_t *data, uint32_t len, int to = 0) {
  uint8_t head[7] = {0xA5, 0x5A, (uint8_t)type};
  memcpy(head + 3, &len, 4);
  bool live = type == 'A';
  if (xSemaphoreTake(txLock, live ? pdMS_TO_TICKS(20) : pdMS_TO_TICKS(3000)) != pdTRUE) return;
  if (to == 2 || (to == 0 && client >= 0)) {
    wifiWrite(head, sizeof(head)) && wifiWrite(data, len);
  } else if (to == 1 ? (bool)Serial : usbListening()) {
    if (!live || usbRoom(sizeof(head) + len)) {
      Serial.write(head, sizeof(head));
      int stalls = 0;
      for (uint32_t off = 0; off < len && stalls < 5;) {
        size_t n = Serial.write(data + off, min((uint32_t)1024, len - off));
        off += n;
        stalls = n ? 0 : stalls + 1;  // give up only if the host stopped reading
      }
    }
  }
  xSemaphoreGive(txLock);
}

// what the user asks for on the screens: "volume 60", "bright 80", "hear 2", "talk" (the mic on the home),
// "mute" and "unmute" (the quick settings), "chip 7 0" (a whiteboard card's chip tapped: board.h)
static void uiSend(const char *text) { sendFrame('E', (const uint8_t *)text, strlen(text)); }

static int loudness(const int16_t *pcm, int n) {  // 0..7, roughly logarithmic
  uint32_t sum = 0;
  for (int i = 0; i < n; i++) sum += abs(pcm[i]);
  int avg = n ? sum / n : 0, level = 0;
  for (int t = 250; level < 7 && avg > t; t = t * 17 / 10) level++;
  return level;
}

// The button: any finger on the glass, the screen or the circles below it.
static void pollButton() {
  static uint32_t last = 0;
  static int down = 0, stable = 0;
  static bool swallow = false;
  if (millis() - last < 20) return;
  last = millis();
  static int x = 0, y = 0;  // where the finger is, or last was
  static int fx = -1, fy = -1;  // where it first came down, before the debounce: a swipe from an edge is told by it
  static bool touching = false;
  int now;
  bool side;
  {
    I2cGuard g;
    M5.update();
    side = M5.BtnPWR.wasClicked();  // the real button on the side counts as a press too
    now = M5.Touch.getCount() > 0;
    if (now) {
      auto t = M5.Touch.getDetail(0);
      x = t.x;
      y = t.y;
    }
  }
  if (now && !touching && !down) fx = x, fy = y;
#ifdef RAOUL_CIRCLES
  // Past the screen's edge the glass has the three circles (under it, or over it when the screen is flipped): a finger
  // that comes down on one and lifts there is that button, the left one back, the middle one home, the right one the
  // face's button (held: talk); one that moves off is a swipe from the edge beside them. Never a touch on the screen.
  static int circle = -1;  // as the screen is seen: 0 left (A, or C flipped), 1 middle, 2 right; -1 the screen
  if (now && !touching && !down) {
    circle = fy < 0 || fy >= SCREEN_H ? constrain(fx * 3 / SCREEN_W, 0, 2) : -1;
    fy = constrain(fy, 0, SCREEN_H - 1);  // the circles count as the edge row beside them
  }
#endif
  touching = now;
  uiFinger = now;
  if (uiAsking) {  // the glass answers the question instead of being the button
    static uint32_t id = 0;
    static int began = -1;  // which button the finger came down on: 1 allow, 0 deny, -1 neither
    static bool was = true;
    bool ringing = uiRingUp();  // an alarm rings over the question: the glass is the ring's, and no finger on it then answers
    int over = !now || y < ASK_Y || y >= SCREEN_H ? -1 : x >= ASK_ALLOW_X0 ? (askMayAllow ? 1 : -1) : x < ASK_DENY_X1 ? 0 : -1;
    if (id != askId) id = askId, began = -1, was = true;
    if (ringing || millis() - askSince < 800) was = true, began = -1;  // a finger already there does not count
    else {
      static int last = -1;
      if (now && !was) began = over;
      if (now) last = over;
      if (!now && was && began >= 0 && last == began) {
        uint8_t out[5];
        memcpy(out, &id, 4);
        out[4] = began;
        sendFrame('Y', out, 5);
        began = -1;
      }
      was = now;
    }
    if (!ringing) {
      if (down) {  // a press that was under way is over, as far as the hub knows
        down = 0;
        uint8_t b = 0;
        sendFrame('B', &b, 1);
      }
      swallow = now;
      return;
    }
  }
  if (swallow) {  // the finger that answered must lift before the glass is the button again
    swallow = now;
    return;
  }
  if (side && !down) {
    uint8_t b = 1;
    sendFrame('B', &b, 1);
    b = 0;
    sendFrame('B', &b, 1);
  }
  stable = now != down ? stable + 1 : 0;
  // On the face and the clock a finger held still is the button; a finger that moves is a swipe.
  static int x0 = 0, y0 = 0;
  static uint32_t since = 0;
  static bool talking = false, moved = false, held = false;
#ifdef RAOUL_TOUCHUI
  // A finger that sets off along one of the Clock app's wheels (sideways over the timer's minutes, up or down over the
  // alarm's hour and minutes) turns it: followed at every poll (20 ms), never a tap; on lifting, how fast it went
  // (from the last 80 ms it was on the glass) lets it glide on.
  static const int SLIDE_SLOP = 10, SLIDE_SAMPLES = 8;
  static bool slideKnown = false, sliding = false, slideUpright = false;  // upright: the wheel goes up and down
  static int slideX = -1, slideN = 0;
  static int16_t slideAt[SLIDE_SAMPLES];
  static uint32_t slideWhen[SLIDE_SAMPLES];
#endif
  if (stable >= 2) {  // 40 ms debounce
    down = now;
    stable = 0;
    if (down) {
      x0 = x, y0 = y, since = millis();
      talking = moved = held = false;
#ifdef RAOUL_TOUCHUI
      slideKnown = sliding = false, slideX = -1, slideN = 0;
#endif
      uiActive = since;
      if (uiDark) {  // the first touch only wakes the screen
        uiGesture(G_TAP, -1, -1);
        swallow = true;
        down = 0;
      }
    } else if (talking) {
      uint8_t b = 0;
      sendFrame('B', &b, 1);
#ifdef RAOUL_TOUCHUI
    } else if (sliding) {
      int v = 0, last = (slideN - 1) % SLIDE_SAMPLES;
      for (int k = slideN - 1; k >= 0 && k > slideN - 1 - SLIDE_SAMPLES; k--) {  // the oldest sample at most 80 ms old
        int i = k % SLIDE_SAMPLES;
        uint32_t dt = slideWhen[last] - slideWhen[i];
        if (dt > 80) break;
        if (dt >= 20) v = (slideAt[last] - slideAt[i]) * 1000 / (int)dt;
      }
      uiGesture(G_DROP, x, y, x0, y0, v);
#endif
    } else if (moved) {
      int dx = x - x0, dy = y - y0;
      uiGesture(abs(dx) > abs(dy) ? (dx < 0 ? G_LEFT : G_RIGHT) : (dy < 0 ? G_UP : G_DOWN), x, y, fx, fy);
#ifdef RAOUL_CIRCLES
    } else if (circle == 2) {  // the right circle let go before it talked: the face's click
      uint8_t b = 1;
      sendFrame('B', &b, 1);
      b = 0;
      sendFrame('B', &b, 1);
    } else if (circle >= 0) {  // the left or the middle one: back or home, as the swipes from the edges
      uiGesture(circle ? G_HOME : G_BACK, -1, -1);
#endif
    } else if (!held) {
      if (uiPage == PAGE_FACE && !uiShadeUp() && !uiRingUp() && !uiBoardUp()) {  // a click: cancel, or half of the double-click that mutes
        uint8_t b = 1;
        sendFrame('B', &b, 1);
        b = 0;
        sendFrame('B', &b, 1);
      } else
        uiGesture(G_TAP, x0, y0);
    }
  }
  if (down && !talking) {
    moved |= abs(x - x0) > 30 || abs(y - y0) > 30;
#ifdef RAOUL_TOUCHUI
    if (!slideKnown && (abs(x - x0) > SLIDE_SLOP || abs(y - y0) > SLIDE_SLOP)) {  // which way it set off decides, once
      slideKnown = true;
      uint8_t wheel = uiEdge(fx, fy) || uiShadeUp() || uiRingUp() ? 0
                      : uiBoardUp() ? boardSlideAt(x - x0, y - y0)  // a card up drags up and down, as an upright wheel
                                    : clockSlideAt(x0, y0, x - x0, y - y0);
      sliding = wheel != 0, slideUpright = wheel == 2;
    }
    if (sliding) {
      int along = slideUpright ? y : x;
      moved = true;  // never a tap, nor held
      if (now) {
        slideAt[slideN % SLIDE_SAMPLES] = along, slideWhen[slideN % SLIDE_SAMPLES] = millis();
        slideN++;
      }
      if (along != slideX && uxQueueMessagesWaiting(touchQueue) < 4) slideX = along, uiGesture(G_DRAG, x, y, x0, y0);
    }
    static uint32_t dragged = 0;  // on the quick settings and the ring's knob a moving finger is followed, a few times a second
    static int dragX = -1;
    if (!sliding && moved && (uiShadeUp() || uiRingUp()) && x != dragX && millis() - dragged >= 50 &&
        uxQueueMessagesWaiting(touchQueue) < 3)
      dragged = millis(), dragX = x, uiGesture(G_DRAG, x, y, fx, fy);
#endif
    bool talk = uiTalkPage();
#ifdef RAOUL_TOUCHUI
    talk = talk && !uiEdge(fx, fy);  // a finger that comes down at an edge is a swipe on its way, not the button
#endif
#ifdef RAOUL_CIRCLES
    if (circle >= 0) talk = circle == 2, held = true;  // the right one talks on every page; none is a long press
#endif
    if (!moved && talk && millis() - since > 220) {
      talking = true;
      uint8_t b = 1;
      sendFrame('B', &b, 1);
    } else if (!moved && !held && !uiTalkPage() && millis() - since > 1200) {
      held = true;
      uiGesture(G_LONG, x0, y0);
    }
  }
}

static void useSpeaker() {
  I2cGuard g;  // switching the amplifier goes through the power chip
  M5.Mic.end();
  M5.Speaker.begin();
  M5.Speaker.setVolume(VOLUME);
}

static void useMic() {
  I2cGuard g;
  M5.Speaker.end();
  M5.Mic.begin();
}

// One task owns the sound: listening, until there is something to say, then speaking, then listening again.
// The hub drops a link that goes quiet, so silence is sent in place of the mic while speaking.
static void audioTask(void *) {
  static int16_t mic[3][MIC_SAMPLES], out[3][MIC_SAMPLES];
  static const int16_t silence[MIC_SAMPLES] = {};
  int n = 0, m = 0, fresh = 0;
  bool speaking = false;
  uint32_t lastSound = 0;
  useMic();
  for (;;) {
    pollButton();
    if (ringFlush) {
      ringOut = ringIn;
      ringFlush = false;
      if (speaking) {
        M5.Speaker.stop();
        lastSound = millis() - HANGOVER;
      }
    }
    size_t have = (ringIn + RING - ringOut) % RING;
    if (have >= 2) {
      if (!speaking) {
        useSpeaker();
        speaking = true;
      }
      size_t count = min(have / 2, (size_t)MIC_SAMPLES);
      for (size_t i = 0; i < count * 2; i++) ((uint8_t *)out[m])[i] = ring[(ringOut + i) % RING];
      ringOut = (ringOut + count * 2) % RING;
      uiVoiceLevel = loudness(out[m], count);
      M5.Speaker.playRaw(out[m], count, RATE, false, 1, 0);  // waits when two are already queued
      m = (m + 1) % 3;
      played += count * 2;
      lastSound = millis();
      static uint32_t owed = 0;  // one silent mic frame per 20 ms of sound
      for (owed += count; owed >= MIC_SAMPLES; owed -= MIC_SAMPLES)
        sendFrame('A', (const uint8_t *)silence, sizeof(silence));
      continue;
    }
    if (speaking) {
      // the hub streams in pieces: a short gap is not the end of the sentence
      if (M5.Speaker.isPlaying() || millis() - lastSound < HANGOVER) {
        if (!M5.Speaker.isPlaying()) uiVoiceLevel = 0;
        sendFrame('A', (const uint8_t *)silence, sizeof(silence));
        vTaskDelay(pdMS_TO_TICKS(20));
        continue;
      }
      uiVoiceLevel = 0;
      useMic();
      speaking = false;
      fresh = 0;
    }
    if (!M5.Mic.record(mic[n], MIC_SAMPLES, RATE)) {
      vTaskDelay(5);
      continue;
    }
    n = (n + 1) % 3;
    if (fresh < 2) {  // two buffers are still being filled
      fresh++;
      continue;
    }
    const int16_t *done = mic[n];  // the oldest of the three
    uiMicLevel = loudness(done, MIC_SAMPLES);
    sendFrame('A', (const uint8_t *)done, MIC_SAMPLES * 2);
    vTaskDelay(1);  // let others have the link
  }
}

static size_t soundQueued() { return (ringIn + RING - ringOut) % RING; }
static void soundStop() { ringFlush = true; }

static void queueAudio(const uint8_t *data, size_t len) {
  for (size_t i = 0; i < len; i++) {
    size_t next = (ringIn + 1) % RING;
    for (int wait = 0; next == ringOut && wait < 400; wait++) delay(5);
    if (next == ringOut) return;
    ring[ringIn] = data[i];
    ringIn = next;
  }
}

void setup() {
  Serial.setRxBufferSize(32768);
  Serial.setTxBufferSize(4096);
  Serial.begin(BAUD);
#ifdef RAOUL_FNK
  Serial.setTxTimeoutMs(200);  // native USB: nobody reading must not stall us
#endif
  i2cLock = xSemaphoreCreateMutex();
  auto cfg = M5.config();
  cfg.serial_baudrate = 0;  // the frames own this UART
  M5.begin(cfg);
  M5.Speaker.end();
  linkBegin();
  ring = (uint8_t *)ps_malloc(RING);
  sdBegin();
  uiBegin();
  xTaskCreatePinnedToCore(audioTask, "audio", 6144, nullptr, 5, nullptr, 0);
}

static uint32_t heardHub = 0;
static bool offline = false;

// Lets the PC check that both ends derive the same keys and cipher stream (public test token only).
static void cryptoCheck(const uint8_t *buf, uint32_t len) {
  if (len != 32 + 64) return;
  uint8_t token[32], out[32 + 64];
  memset(token, 0x11, 32);
  proof(token, "hub", buf, buf + 16, out);
  uint8_t key[32];
  proof(token, "h2b", buf, buf + 16, key);
  static Cipher c;
  c.begin(key);
  c.run(buf + 32, out + 32, 30);  // split, as frames are
  c.run(buf + 62, out + 62, 34);
  sendFrame('K', out, sizeof(out), 1);
}

// New firmware over the paired link (no cable): each piece is offset, total, bytes.
static void update(const uint8_t *buf, uint32_t len, int from) {
  static uint32_t next = 0;
  if (len <= 8) return;
  uint32_t off, total;
  memcpy(&off, buf, 4);
  memcpy(&total, buf + 4, 4);
  if (off == 0) {
    Update.abort();
    next = 0;
    if (!Update.begin(total)) return sendFrame('H', (const uint8_t *)"update refused", 14, from);
    static char face[] = "think\tUpdate\tne pas d\u00e9brancher\ndo not unplug\t\t0\t";  // uiFace cuts it up in place
    uiFace(face);
  }
  if (off != next || Update.write((uint8_t *)buf + 8, len - 8) != len - 8) return;
  next += len - 8;
  if (next < total) return;
  bool ok = Update.end();
  const char *msg = ok ? "update done" : "update failed";
  sendFrame('H', (const uint8_t *)msg, strlen(msg), from);
  if (ok) {
    delay(400);
    esp_restart();
  }
}

static void handle(char type, uint8_t *buf, uint32_t len, int from) {
  heardHub = millis();
  if (from == 1) usbHeard = heardHub;
  offline = false;
  switch (type) {
    case 'P': queueAudio(buf, len); break;
    case 'U': update(buf, len, from); break;
    case 'C': if (charFrame(buf, len)) uiRedress(); break;
    case 'Q':
      ringFlush = true;
#ifdef RAOUL_TOUCHUI
      noteHalt();
#endif
      break;
    case 'V': uiSettings(buf, len); break;
    case 'F': uiFace((char *)buf); break;
    case 'R': uiAsk((char *)buf, len); break;
    case 'N': uiClockSet(buf, len); break;
    case 'O': uiOverview((char *)buf); break;
    case 'T': uiHome((char *)buf); break;
    case 'M': uiCatalog((char *)buf); break;
    case 'Z': sceneShow(buf, len); break;
    case 'G': uiPhoto(buf, len); break;
    case 'D': sdStore(buf, len); break;
    case 'J': sdPlay((char *)buf, uiVolume, queueAudio); break;
#ifdef RAOUL_TOUCHUI
    case 'n': notesCommand((char *)buf); break;  // "play last", "delete all": the voice notes on the card
#endif
    case 'm': if (len) uiMuted = buf[0]; break;  // the hub's mic: marked on the face (and the quick settings)
    case 'L': break;  // the hub's LED colour: no LED on this board
    case 'S': sendFrame('I', nullptr, 0); break;  // no camera
    case 'X': sendFrame('X', (const uint8_t *)uiShadow(), SCREEN_W * SCREEN_H * 2); break;
    case 'W':  // a whiteboard card begins "RB" and its version, a byte no Wi-Fi name begins with after them
      if (len >= 3 && buf[0] == 'R' && buf[1] == 'B' && buf[2] < ' ') {
#ifdef RAOUL_TOUCHUI
        boardCard(buf, len);
#endif
      } else if (from == 1) {
        linkProvision((char *)buf);
      }
      break;
#ifdef RAOUL_TOUCHUI
    case 'w': boardPicture(buf, len); break;
    case 'k': boardClock((char *)buf); break;
#ifdef RAOUL_SHOTS
    case 'g': shotsGo((char *)buf); break;  // never in a shipped image
#endif
#endif
    case 'K': if (from == 1) cryptoCheck(buf, len); break;
    case '?': {
      char s[600];
      int level, charging, mv;
      {
        I2cGuard g;
        level = M5.Power.getBatteryLevel();
        mv = M5.Power.getBatteryVoltage();
        charging = M5.Power.isCharging() == m5::Power_Class::is_charging;
      }
      bool up = WiFi.status() == WL_CONNECTED;
      int n = snprintf(s, sizeof(s), "raoul 3 played=%u junk=%u wifi=%s rssi=%d up=%lu reset=%d board=" RAOUL_BOARD_NAME " bat=%d mv=%d chg=%d char=%x",
                       played, junk, up ? WiFi.localIP().toString().c_str() : wifiSsid.length() ? "joining" : "off",
                       up ? (int)WiFi.RSSI() : 0, millis() / 1000, (int)esp_reset_reason(), level, mv, charging, (unsigned)charId);
      n = constrain(n, 0, (int)sizeof(s) - 1);  // snprintf says what it would have written: never more than s holds
#ifdef RAOUL_TOUCHUI
      char sounds[260], icons[160];
      sounds[0] = icons[0] = 0;
      // a card that fails here is dropped and tried again later (card.h, sdTick); this never mounts it
      if (sdOk) sdList(sounds, sizeof(sounds)), sdList(icons, sizeof(icons), "icons");
      if (noteDirty) notesScan();
      n += sdOk ? snprintf(s + n, sizeof(s) - n, " sd=%u sdl=%d snd=%s ico=%s notes=%d/%d", (unsigned)sdMB, sdLines, sounds, icons, noteCount, noteNew)
                : snprintf(s + n, sizeof(s) - n, " sd=none");
      n = constrain(n, 0, (int)sizeof(s) - 1);
      n += boardStatus(s + n, sizeof(s) - n);  // the whiteboard's cards, and the LVGL pool
      n = constrain(n, 0, (int)sizeof(s) - 1);
#endif
      sendFrame('H', (const uint8_t *)s, n, from);
      break;
    }
  }
}

static bool readFrom(int from, uint8_t *to, size_t n) {
  return from == 1 ? Serial.readBytes(to, n) == n : wifiRead(to, n);
}

static void readFrame(int from) {
  static uint8_t buf[MAX_IN + 1];
  uint8_t b;
  if (!readFrom(from, &b, 1) || b != 0xA5 || !readFrom(from, &b, 1) || b != 0x5A) {
    junk++;
    return;
  }
  uint8_t head[5];
  if (!readFrom(from, head, 5)) return;
  uint32_t len;
  memcpy(&len, head + 1, 4);
  if (len > MAX_IN || (len && !readFrom(from, buf, len))) return;
  buf[len] = 0;
  handle(head[0], buf, len, from);
}

// With no hub for a while, say so, and show where to find me.
static void offlineFace() {
  if (offline || millis() - heardHub < 15000) return;
  offline = true;
  char msg[120];
  bool up = WiFi.status() == WL_CONNECTED;
  snprintf(msg, sizeof(msg), "sleep\tZzz\t%s\t%s\t0\t",
           uiFrench ? "en attente du hub" : "waiting for the hub",
           up ? WiFi.localIP().toString().c_str() : wifiSsid.length() ? "joining Wi-Fi" : "USB");
  uiFace(msg);
}

void loop() {
#ifdef RAOUL_FNK
  sdTick();  // a card that went bad is unmounted here, where nothing has a file open; a planned retry is made here too
#endif
  if (linkService()) heardHub = millis();
  for (int n = 0; n < 8; n++) {  // frames first, then a slice of screen time
    if (Serial.available()) readFrame(1);
    else if (wifiHasData()) readFrame(2);
    else break;
  }
  offlineFace();
  uiTick();
#ifdef RAOUL_TOUCHUI
  notesTick();
#endif
  delay(2);
}
