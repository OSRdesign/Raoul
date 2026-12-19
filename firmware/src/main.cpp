// Raoul firmware: ears, mouth, eye and face. All thinking happens in the hub on the PC.
// Frame, both directions: A5 5A <type> <len u32 LE> <payload>
//   to host:   H hello, A mic audio (16 kHz s16 mono), B button (1 down, 0 up), I jpeg, X screenshot
//   from host: P speaker audio, Q stop speaking, F face ("state\ttitle\ttext\ttop\tseconds\tdots"),
//              G photo preview (u32 offset + RGB565), L led rgb, S snap (0 normal, 1 full), ? hello, X screenshot
#include <Arduino.h>
#include <LovyanGFX.hpp>
#include <driver/i2s.h>
#include <esp_camera.h>
#include <Update.h>
#include <lvgl.h>
#include "pins.h"
#include "ui.h"
#include "link.h"

static const int RATE = 16000;
static const int MIC_SAMPLES = 320;  // 20 ms
static const size_t MAX_IN = 8192;
static const size_t RING = 256 * 1024;

static bool camOk = false;
static uint32_t played = 0, junk = 0;
static uint8_t *ring;
static volatile size_t ringIn = 0, ringOut = 0;
static volatile bool ringFlush = false;

// A plugged cable does not mean anyone reads it: stream to USB only while the hub talks there.
static volatile uint32_t usbHeard = 0;
static bool usbListening() { return Serial && usbHeard && millis() - usbHeard < 12000; }

// Live sound is dropped rather than waited for: a jammed link must never hold everybody else up.
// If the PC keeps talking to us over USB while nothing leaves, the USB output is wedged: restart.
static bool usbRoom(size_t need) {
  static uint32_t fullSince = 0;
  if (Serial.availableForWrite() >= (int)need) {
    fullSince = 0;
    return true;
  }
  if (!fullSince) fullSince = millis() | 1;
  else if (millis() - fullSince > 6000 && (int32_t)(usbHeard - fullSince) > 2000) esp_restart();
  return false;
}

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

static int loudness(const int16_t *pcm, int n) {  // 0..7, roughly logarithmic
  uint32_t sum = 0;
  for (int i = 0; i < n; i++) sum += abs(pcm[i]);
  int avg = n ? sum / n : 0, level = 0;
  for (int t = 250; level < 7 && avg > t; t = t * 17 / 10) level++;
  return level;
}

static void micTask(void *) {
  static int32_t raw[MIC_SAMPLES];
  static int16_t pcm[MIC_SAMPLES];
  int down = 0, stable = 0;
  for (;;) {
    size_t got = 0;
    i2s_read(I2S_NUM_1, raw, sizeof(raw), &got, portMAX_DELAY);
    for (size_t i = 0; i < got / 4; i++) pcm[i] = constrain(raw[i] >> 14, -32768, 32767);
    uiMicLevel = loudness(pcm, got / 4);
    sendFrame('A', (uint8_t *)pcm, got / 2);
    vTaskDelay(1);  // let others have the link

    int now = digitalRead(BOOT_BTN) == LOW;
    stable = now != down ? stable + 1 : 0;
    if (stable >= 2) {  // 40 ms debounce
      down = now;
      stable = 0;
      uint8_t b = down;
      sendFrame('B', &b, 1);
    }
  }
}

// Plays from the ring buffer so the screen never stops while Raoul talks.
static void speakerTask(void *) {
  static int16_t pcm[320];
  static int32_t out[320];
  for (;;) {
    if (ringFlush) {
      ringOut = ringIn;
      ringFlush = false;
      i2s_zero_dma_buffer(I2S_NUM_0);
    }
    size_t have = (ringIn + RING - ringOut) % RING;
    if (have < 2) {
      uiVoiceLevel = 0;
      vTaskDelay(5);
      continue;
    }
    size_t n = min(have / 2, (size_t)320);
    for (size_t i = 0; i < n * 2; i++) ((uint8_t *)pcm)[i] = ring[(ringOut + i) % RING];
    ringOut = (ringOut + n * 2) % RING;
    for (size_t i = 0; i < n; i++) out[i] = (int32_t)pcm[i] << 14;  // quarter scale, easy on the small speaker
    uiVoiceLevel = loudness(pcm, n);
    size_t done;
    i2s_write(I2S_NUM_0, out, n * 4, &done, portMAX_DELAY);
    played += n * 2;
  }
}

static void queueAudio(const uint8_t *data, size_t len) {
  for (size_t i = 0; i < len; i++) {
    size_t next = (ringIn + 1) % RING;
    for (int wait = 0; next == ringOut && wait < 400; wait++) delay(5);
    if (next == ringOut) return;
    ring[ringIn] = data[i];
    ringIn = next;
  }
}

static void initAudio() {
  i2s_config_t tx = {};
  tx.mode = (i2s_mode_t)(I2S_MODE_MASTER | I2S_MODE_TX);
  tx.sample_rate = RATE;
  tx.bits_per_sample = I2S_BITS_PER_SAMPLE_32BIT;
  tx.channel_format = I2S_CHANNEL_FMT_ONLY_LEFT;
  tx.communication_format = I2S_COMM_FORMAT_STAND_I2S;
  tx.dma_buf_count = 6;
  tx.dma_buf_len = 320;
  tx.tx_desc_auto_clear = true;
  i2s_pin_config_t txPins = {I2S_PIN_NO_CHANGE, SPK_BCLK, SPK_LRCK, SPK_DOUT, I2S_PIN_NO_CHANGE};
  i2s_driver_install(I2S_NUM_0, &tx, 0, nullptr);
  i2s_set_pin(I2S_NUM_0, &txPins);

  i2s_config_t rx = tx;
  rx.mode = (i2s_mode_t)(I2S_MODE_MASTER | I2S_MODE_RX);
  i2s_pin_config_t rxPins = {I2S_PIN_NO_CHANGE, MIC_SCK, MIC_WS, I2S_PIN_NO_CHANGE, MIC_SD};
  i2s_driver_install(I2S_NUM_1, &rx, 0, nullptr);
  i2s_set_pin(I2S_NUM_1, &rxPins);
}

// The largest picture: 5 MP on an OV5640, 2 MP on the smaller sensors (OV2640), which refuse the former.
static framesize_t fullSize = FRAMESIZE_QSXGA;

static void initCamera() {
  camera_config_t c = {};
  c.pin_pwdn = c.pin_reset = -1;
  c.pin_xclk = CAM_XCLK;
  c.pin_sccb_sda = CAM_SDA;
  c.pin_sccb_scl = CAM_SCL;
  c.pin_d0 = CAM_D0; c.pin_d1 = CAM_D1; c.pin_d2 = CAM_D2; c.pin_d3 = CAM_D3;
  c.pin_d4 = CAM_D4; c.pin_d5 = CAM_D5; c.pin_d6 = CAM_D6; c.pin_d7 = CAM_D7;
  c.pin_vsync = CAM_VSYNC;
  c.pin_href = CAM_HREF;
  c.pin_pclk = CAM_PCLK;
  c.xclk_freq_hz = 20000000;
  c.ledc_timer = LEDC_TIMER_1;
  c.ledc_channel = LEDC_CHANNEL_2;
  c.pixel_format = PIXFORMAT_JPEG;
  c.frame_size = fullSize;
  c.jpeg_quality = 12;
  c.fb_count = 1;
  c.fb_location = CAMERA_FB_IN_PSRAM;
  c.grab_mode = CAMERA_GRAB_WHEN_EMPTY;
  camOk = esp_camera_init(&c) == ESP_OK;
  if (!camOk && fullSize != FRAMESIZE_UXGA) {
    esp_camera_deinit();
    c.frame_size = fullSize = FRAMESIZE_UXGA;
    camOk = esp_camera_init(&c) == ESP_OK;
  }
  if (camOk) {
    sensor_t *s = esp_camera_sensor_get();
    s->set_vflip(s, 1);
  }
}

// The OV5640 runs hot when streaming: keep it in standby with no clock except while taking a picture.
static void restCamera() {
  sensor_t *s = esp_camera_sensor_get();
  if (s) s->set_reg(s, 0x3008, 0xFF, 0x42);  // software power-down
  esp_camera_deinit();
}

static void snap(bool full) {
  initCamera();
  if (!camOk) return sendFrame('I', nullptr, 0);
  sensor_t *s = esp_camera_sensor_get();
  s->set_framesize(s, full ? fullSize : FRAMESIZE_SVGA);
  for (int i = 0; i < 12; i++) {  // just woken: let exposure settle
    camera_fb_t *f = esp_camera_fb_get();
    if (f) esp_camera_fb_return(f);
    for (int k = 0; k < 8; k++) {
      lv_timer_handler();
      delay(10);
    }
  }
  camera_fb_t *f = esp_camera_fb_get();
  sendFrame('I', f ? f->buf : nullptr, f ? f->len : 0);
  if (f) esp_camera_fb_return(f);
  restCamera();
}

void setup() {
  Serial.setRxBufferSize(32768);
  Serial.setTxBufferSize(4096);
  Serial.setTxTimeoutMs(200);
  Serial.begin(115200);
  linkBegin();
  ring = (uint8_t *)ps_malloc(RING);
  pinMode(BOOT_BTN, INPUT_PULLUP);
  uiBegin();
  initCamera();
  if (camOk) restCamera();
  initAudio();
  xTaskCreatePinnedToCore(micTask, "mic", 4096, nullptr, 5, nullptr, 0);
  xTaskCreatePinnedToCore(speakerTask, "spk", 4096, nullptr, 6, nullptr, 0);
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

// Unused pins, looking for a charger signal: "11" held high, "00" held low, "10" connected to nothing.
static void probePins(char *out, size_t n) {
  int used = 0;
  for (int pin : {12, 43, 44}) {
    pinMode(pin, INPUT_PULLUP);
    delayMicroseconds(200);
    int up = digitalRead(pin);
    pinMode(pin, INPUT_PULLDOWN);
    delayMicroseconds(200);
    int down = digitalRead(pin);
    pinMode(pin, INPUT);
    used += snprintf(out + used, n - used, " p%d=%d%d", pin, up, down);
  }
  snprintf(out + used, n - used, " mv12=%u", analogReadMilliVolts(12));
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
    case 'Q': ringFlush = true; break;
    case 'V': uiSettings(buf, len); break;
    case 'F': uiFace((char *)buf); break;
    case 'G': uiPhoto(buf, len); break;
    case 'L': if (len == 3) neopixelWrite(RGB_LED, buf[0], buf[1], buf[2]); break;
    case 'S': snap(len && buf[0]); break;
    case 'X': sendFrame('X', (const uint8_t *)uiShadow(), 240 * 280 * 2); break;
    case 'W': if (from == 1) linkProvision((char *)buf); break;
    case 'K': if (from == 1) cryptoCheck(buf, len); break;
    case '?': {
      char s[192], pins[64];
      probePins(pins, sizeof(pins));
      bool up = WiFi.status() == WL_CONNECTED;
      int n = snprintf(s, sizeof(s), "raoul 3 played=%u junk=%u wifi=%s rssi=%d up=%lu reset=%d char=%x%s", played, junk,
                       up ? WiFi.localIP().toString().c_str() : wifiSsid.length() ? "joining" : "off",
                       up ? (int)WiFi.RSSI() : 0, millis() / 1000, (int)esp_reset_reason(), (unsigned)charId, pins);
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
  neopixelWrite(RGB_LED, 0, 0, 0);
}

void loop() {
  if (linkService()) heardHub = millis();
  for (int n = 0; n < 8; n++) {  // frames first, then a slice of screen time
    if (Serial.available()) readFrame(1);
    else if (wifiHasData()) readFrame(2);
    else break;
  }
  offlineFace();
  uiTick();
  delay(2);
}
