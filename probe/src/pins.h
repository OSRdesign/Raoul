// LAFVIN ESP32-S3 1.69" - read from the factory firmware's live GPIO matrix.
#pragma once

#define LCD_CLK 38
#define LCD_MOSI 39
#define LCD_CS 14
#define LCD_DC 10
#define LCD_RST 3
#define LCD_BL 13

#define MIC_WS 40
#define MIC_SCK 41
#define MIC_SD 42

#define SPK_DOUT 45
#define SPK_BCLK 46
#define SPK_LRCK 47

#define CAM_SDA 1
#define CAM_SCL 2
#define CAM_XCLK 17
#define CAM_PCLK 16
#define CAM_VSYNC 21
#define CAM_HREF 18
#define CAM_D0 7
#define CAM_D1 5
#define CAM_D2 4
#define CAM_D3 6
#define CAM_D4 8
#define CAM_D5 9
#define CAM_D6 11
#define CAM_D7 15

#define RGB_LED 48
#define BOOT_BTN 0
#define SPARE_ADC 12  // unused by factory firmware; battery sense candidate
