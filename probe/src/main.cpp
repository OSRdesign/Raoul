// Hardware probe: one command per line over USB serial, replies end with "OK".
#include <Arduino.h>
#include <Adafruit_ST7789.h>
#include <SPI.h>
#include <WiFi.h>
#include <Wire.h>
#include <driver/i2s.h>
#include <esp_camera.h>
#include <mbedtls/base64.h>
#include "pins.h"

static const int RATE = 16000;
static SPIClass lcdSpi(FSPI);
static Adafruit_ST7789 lcd(&lcdSpi, LCD_CS, LCD_DC, LCD_RST);
static bool camOk = false;

static void say(const String &text, uint16_t color = ST77XX_WHITE) {
  lcd.fillScreen(ST77XX_BLACK);
  lcd.setCursor(8, 40);
  lcd.setTextColor(color);
  lcd.setTextSize(3);
  lcd.setTextWrap(true);
  lcd.print(text);
}

static void initAudio() {
  i2s_config_t tx = {};
  tx.mode = (i2s_mode_t)(I2S_MODE_MASTER | I2S_MODE_TX);
  tx.sample_rate = RATE;
  tx.bits_per_sample = I2S_BITS_PER_SAMPLE_32BIT;
  tx.channel_format = I2S_CHANNEL_FMT_ONLY_LEFT;
  tx.communication_format = I2S_COMM_FORMAT_STAND_I2S;
  tx.dma_buf_count = 4;
  tx.dma_buf_len = 256;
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

// Play (hz > 0) while capturing; report mic RMS and the level of the probe tone.
static void listen(int hz, const char *label) {
  static int32_t out[256], in[256];
  double sum = 0, sq = 0, s1 = 0, s2 = 0;
  const double k = 2 * cos(2 * PI * 1000.0 / RATE);
  long n = 0, t = 0;
  for (int block = 0; block < 40; block++) {
    for (int i = 0; i < 256; i++, t++)
      out[i] = hz ? (int32_t)(sin(2 * PI * hz * t / RATE) * 0.2 * INT32_MAX) : 0;
    size_t done;
    i2s_write(I2S_NUM_0, out, sizeof(out), &done, portMAX_DELAY);
    i2s_read(I2S_NUM_1, in, sizeof(in), &done, portMAX_DELAY);
    if (block < 10) continue;  // let DMA and the mic settle
    for (int i = 0; i < (int)(done / 4); i++, n++) {
      double v = in[i] >> 14;
      sum += v;
      sq += v * v;
      double s0 = v + k * s1 - s2;
      s2 = s1;
      s1 = s0;
    }
  }
  i2s_zero_dma_buffer(I2S_NUM_0);
  double mean = sum / n;
  double rms = sqrt(max(0.0, sq / n - mean * mean));
  double tone = sqrt(max(0.0, s1 * s1 + s2 * s2 - k * s1 * s2)) * 2 / n;
  Serial.printf("MIC %s rms=%.0f tone1k=%.0f\n", label, rms, tone);
}

static void scanI2c() {
  Wire.begin(CAM_SDA, CAM_SCL, 100000);
  Serial.print("I2C");
  for (uint8_t a = 8; a < 120; a++) {
    Wire.beginTransmission(a);
    if (Wire.endTransmission() == 0) Serial.printf(" 0x%02x", a);
  }
  Serial.println();
  Wire.end();
}

static void initCamera() {
  camera_config_t c = {};
  c.pin_pwdn = -1;
  c.pin_reset = -1;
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
  c.frame_size = FRAMESIZE_QSXGA;  // allocate for the sensor's full 5 MP
  c.jpeg_quality = 12;
  c.fb_count = 1;
  c.fb_location = CAMERA_FB_IN_PSRAM;
  c.grab_mode = CAMERA_GRAB_WHEN_EMPTY;
  esp_err_t err = esp_camera_init(&c);
  camOk = err == ESP_OK;
  if (!camOk) {
    Serial.printf("CAM init failed 0x%x\n", err);
    return;
  }
  sensor_t *s = esp_camera_sensor_get();
  s->set_vflip(s, 1);
  Serial.printf("CAM pid=0x%04x\n", s->id.PID);
}

static void snap(framesize_t size) {
  if (!camOk) return;
  sensor_t *s = esp_camera_sensor_get();
  s->set_framesize(s, size);
  for (int i = 0; i < 6; i++) {  // drop stale frames while exposure settles
    camera_fb_t *f = esp_camera_fb_get();
    if (f) esp_camera_fb_return(f);
    delay(80);
  }
  uint32_t t0 = millis();
  camera_fb_t *f = esp_camera_fb_get();
  if (!f) {
    Serial.println("CAM capture failed");
    return;
  }
  Serial.printf("IMG %ux%u %u bytes %lums\n", f->width, f->height, (unsigned)f->len, millis() - t0);
  unsigned char line[104];
  for (size_t off = 0; off < f->len; off += 72) {
    size_t n = 0;
    mbedtls_base64_encode(line, sizeof(line), &n, f->buf + off, min((size_t)72, f->len - off));
    Serial.print("B ");
    Serial.write(line, n);
    Serial.println();
    if (off % 1152 == 0) Serial.flush();
  }
  esp_camera_fb_return(f);
}

static void info() {
  Serial.printf("CHIP %s rev%d cores=%d mhz=%d\n", ESP.getChipModel(), ESP.getChipRevision(),
                ESP.getChipCores(), getCpuFrequencyMhz());
  Serial.printf("MEM flash=%u psram=%u heap_free=%u psram_free=%u\n", ESP.getFlashChipSize(),
                ESP.getPsramSize(), ESP.getFreeHeap(), ESP.getFreePsram());
  Serial.printf("TEMP %.1fC\n", temperatureRead());
  Serial.printf("ADC gpio%d=%umV\n", SPARE_ADC, (unsigned)analogReadMilliVolts(SPARE_ADC));
  Serial.printf("BTN boot=%s\n", digitalRead(BOOT_BTN) ? "up" : "pressed");
  WiFi.mode(WIFI_STA);
  int n = WiFi.scanNetworks();
  int best = -999;
  for (int i = 0; i < n; i++) best = max(best, (int)WiFi.RSSI(i));
  Serial.printf("WIFI networks=%d best_rssi=%d\n", n, best);
  WiFi.scanDelete();
}

void setup() {
  Serial.setTxTimeoutMs(1000);
  Serial.begin(115200);
  pinMode(BOOT_BTN, INPUT_PULLUP);
  pinMode(LCD_BL, OUTPUT);
  digitalWrite(LCD_BL, HIGH);
  lcdSpi.begin(LCD_CLK, -1, LCD_MOSI, LCD_CS);
  lcd.init(240, 280);
  lcd.setSPISpeed(40000000);
  say("probe ready", ST77XX_GREEN);
  delay(1500);
  scanI2c();
  initCamera();
  initAudio();
}

void loop() {
  if (!Serial.available()) {
    delay(10);
    return;
  }
  String cmd = Serial.readStringUntil('\n');
  cmd.trim();
  if (cmd == "info") {
    info();
  } else if (cmd == "i2c") {
    Serial.printf("CAM ready=%d pid=0x%04x\n", camOk,
                  camOk ? esp_camera_sensor_get()->id.PID : 0);
  } else if (cmd == "audio") {
    listen(0, "quiet");
    listen(1000, "tone ");
    listen(0, "after");
  } else if (cmd == "snap") {
    snap(FRAMESIZE_SVGA);
  } else if (cmd == "snap5") {
    snap(FRAMESIZE_QSXGA);
  } else if (cmd == "screen") {
    const uint16_t bars[] = {ST77XX_RED, ST77XX_GREEN, ST77XX_BLUE, ST77XX_WHITE};
    for (int i = 0; i < 4; i++) lcd.fillRect(0, i * 70, 240, 70, bars[i]);
    Serial.println("SCREEN bars drawn");
  } else if (cmd == "led") {
    const uint8_t rgb[][3] = {{40, 0, 0}, {0, 40, 0}, {0, 0, 40}, {0, 0, 0}};
    for (auto &c : rgb) {
      neopixelWrite(RGB_LED, c[0], c[1], c[2]);
      delay(400);
    }
    Serial.println("LED cycled");
  } else if (cmd.startsWith("say ")) {
    say(cmd.substring(4));
  }
  Serial.println("OK");
}
