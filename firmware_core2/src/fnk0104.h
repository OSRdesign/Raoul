// The part of M5Unified that Raoul uses, for the Freenove FNK0104B (ESP32-S3, 320x240 ILI9341, FT6336 touch,
// ES8311 codec), so main.cpp and ui.h serve it unchanged. Pins are those of Freenove's own sketches and
// TFT_eSPI setup; codec register values follow Espressif's ES8311 driver.
#pragma once
#include <Arduino.h>
#include <ESP_I2S.h>
#define LGFX_USE_V1
#include <LovyanGFX.hpp>
#include <driver/rtc_io.h>
#include <esp_sleep.h>

static const int PIN_AMP = 1;  // low: amplifier on
static const int PIN_BAT = 9;  // half the battery voltage
static const int PIN_BOOT = 0;

class Screen : public lgfx::LGFX_Device {
  lgfx::Panel_ILI9341 panel;
  lgfx::Bus_SPI bus;
  lgfx::Light_PWM light;
  lgfx::Touch_FT5x06 touch;

 public:
  Screen() {
    auto b = bus.config();
    b.spi_host = SPI2_HOST;
    b.freq_write = 40000000;
    b.pin_sclk = 12, b.pin_mosi = 11, b.pin_miso = 13, b.pin_dc = 46;
    b.dma_channel = SPI_DMA_CH_AUTO;
    bus.config(b);
    panel.setBus(&bus);
    auto p = panel.config();
    p.pin_cs = 10, p.pin_rst = -1;
    p.invert = true;
    p.offset_rotation = 2;
    panel.config(p);
    auto l = light.config();
    l.pin_bl = 45;
    light.config(l);
    panel.setLight(&light);
    auto t = touch.config();
    t.x_min = 239, t.x_max = 0, t.y_min = 319, t.y_max = 0;
    t.pin_sda = 16, t.pin_scl = 15, t.pin_int = 17, t.pin_rst = 18;
    t.i2c_port = 0, t.i2c_addr = 0x38, t.freq = 400000;
    t.bus_shared = false;  // not on the screen's SPI: a touch read must not end its transaction (other task)
    touch.config(t);
    panel.setTouch(&touch);
    setPanel(&panel);
  }
};

static I2SClass i2s;

static void codec(uint8_t reg, uint8_t value) { lgfx::i2c::writeRegister8(0, 0x18, reg, value, 0, 400000); }

// 16 kHz, 16 bit, the codec following the chip's clocks (MCLK = 256 x rate)
static void codecBegin() {
  static const uint8_t setup[][2] = {
      {0x00, 0x1F}, {0x00, 0x00}, {0x00, 0x80},  // reset, power on
      {0x01, 0x3F}, {0x02, 0x00}, {0x03, 0x10}, {0x04, 0x10}, {0x05, 0x00}, {0x06, 0x03}, {0x07, 0x00}, {0x08, 0xFF},
      {0x09, 0x0C}, {0x0A, 0x0C},  // 16-bit I2S, both ways
      {0x0D, 0x01}, {0x0E, 0x02}, {0x12, 0x00}, {0x13, 0x10}, {0x1C, 0x6A}, {0x37, 0x08},
      {0x14, 0x1A}, {0x17, 0xC8}, {0x16, 0x07},  // analog microphone, at full gain
      {0x31, 0x00}, {0x32, 0xBF}};               // not muted, 0 dB
  for (auto &r : setup) codec(r[0], r[1]);
}

namespace m5 {
struct Power_Class { enum Charge { is_discharging, is_charging }; };
}

struct FnkBoard {
  struct Config { uint32_t serial_baudrate = 0; };
  Config config() { return Config(); }

  Screen Display;

  struct {
    int n = 0;
    lgfx::touch_point_t point;
    int getCount() { return n; }
    lgfx::touch_point_t getDetail(int) { return point; }
  } Touch;

  struct {  // the BOOT button stands in for the Core2's side button
    bool down = false, clicked = false;
    bool wasClicked() { return clicked; }
  } BtnPWR;

  struct {
    void begin() {
      static int16_t stale[1600];  // what piled up while speaking is its own voice
      i2s.readBytes((char *)stale, sizeof(stale));
    }
    void end() {}
    bool record(int16_t *pcm, size_t n, int) { return i2s.readBytes((char *)pcm, n * 2) == n * 2; }
  } Mic;

  struct {
    uint32_t until = 0;
    void begin() { digitalWrite(PIN_AMP, LOW); }
    void end() { digitalWrite(PIN_AMP, HIGH); }
    void setVolume(int) {}  // the codec stays at 0 dB: the hub scales what it sends
    void stop() { until = millis(); }
    void playRaw(const int16_t *pcm, size_t n, int rate, bool, int, int) {  // waits when the DMA buffers are full
      if ((int32_t)(until - millis()) < 0) until = millis();
      until += n * 1000 / rate;
      i2s.write((const uint8_t *)pcm, n * 2);
    }
    bool isPlaying() { return (int32_t)(until - millis()) > 0; }
  } Speaker;

  struct {
    void powerOff() {  // deep sleep: a touch or BOOT starts it again
      extern void fnkSleep();
      fnkSleep();
    }
    int getBatteryVoltage() { return analogReadMilliVolts(PIN_BAT) * 2; }  // mV
    int getBatteryLevel() { return constrain((getBatteryVoltage() - 3300) / 9, 0, 100); }
    m5::Power_Class::Charge isCharging() { return m5::Power_Class::is_discharging; }  // no way to tell
  } Power;

  void begin(const Config &) {
    pinMode(PIN_AMP, OUTPUT);
    digitalWrite(PIN_AMP, HIGH);
    pinMode(PIN_BOOT, INPUT_PULLUP);
    Display.init();  // also starts the I2C bus the codec shares with the touch panel
    i2s.setPins(5, 7, 8, 6, 4);  // bit clock, word select, to the codec, from the codec, master clock
    i2s.begin(I2S_MODE_STD, 16000, I2S_DATA_BIT_WIDTH_16BIT, I2S_SLOT_MODE_MONO);
    codecBegin();
  }

  void update() {
    Touch.n = Display.getTouch(&Touch.point) ? 1 : 0;
    bool down = digitalRead(PIN_BOOT) == LOW;
    BtnPWR.clicked = BtnPWR.down && !down;
    BtnPWR.down = down;
  }
};

static FnkBoard M5;

void fnkSleep() {
  digitalWrite(PIN_AMP, HIGH);
  M5.Display.setBrightness(0);
  M5.Display.sleep();
  for (auto pin : {GPIO_NUM_0, GPIO_NUM_17}) {  // BOOT, and the touch panel's interrupt
    rtc_gpio_pullup_en(pin);
    rtc_gpio_pulldown_dis(pin);
  }
  esp_sleep_pd_config(ESP_PD_DOMAIN_RTC_PERIPH, ESP_PD_OPTION_ON);
  esp_sleep_enable_ext1_wakeup((1ULL << 0) | (1ULL << 17), ESP_EXT1_WAKEUP_ANY_LOW);
  esp_deep_sleep_start();
}
