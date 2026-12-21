// A screen the hub describes and the board draws: JSON of boxes, texts and icons, shown over everything for a while.
//   {"t":20, "bg":"07090D", "i":[{"k":"r","x":8,"y":40,"w":36,"h":82,"c":"181C24","r":6},
//                                {"k":"t","x":8,"y":45,"w":36,"f":14,"c":"8C94A5","a":"c","s":"15h"},
//                                {"k":"i","x":8,"y":60,"n":"rain"}]}
// k: r box, t text (f font 14, 16 or 24; a l, c or r), i icon from the SD card (/raoul/icons/NAME.bin: 16-bit colour
// with an alpha byte). Included by pages.h, which draws the rest of the screens.
#pragma once
#include <ArduinoJson.h>

static lv_obj_t *sceneBox = nullptr;
static uint32_t sceneUntil = 0;
struct SceneIcon { char name[14]; lv_img_dsc_t dsc; };
static SceneIcon sceneIcons[16];
static int sceneIconCount = 0;

static bool sceneUp() { return sceneBox && !lv_obj_has_flag(sceneBox, LV_OBJ_FLAG_HIDDEN); }

static void sceneHide() {
  if (sceneBox) lv_obj_add_flag(sceneBox, LV_OBJ_FLAG_HIDDEN);
}

static const lv_img_dsc_t *sceneIcon(const char *name) {
  for (int i = 0; i < sceneIconCount; i++)
    if (!strcmp(sceneIcons[i].name, name)) return sceneIcons[i].dsc.data ? &sceneIcons[i].dsc : nullptr;
  if (sceneIconCount >= 16) return nullptr;
  SceneIcon &c = sceneIcons[sceneIconCount++];
  strlcpy(c.name, name, sizeof(c.name));
  char path[24];
  snprintf(path, sizeof(path), "icons/%s", name);
  size_t size = 0;
  uint8_t *data = sdLoad(path, &size);
  memset(&c.dsc, 0, sizeof(c.dsc));
  if (!data || size < 4) return free(data), nullptr;
  int w = data[0] | data[1] << 8, h = data[2] | data[3] << 8;  // two numbers, then the pixels
  if ((size_t)w * h * 3 + 4 != size) return free(data), nullptr;
  c.dsc.header.cf = LV_IMG_CF_TRUE_COLOR_ALPHA;
  c.dsc.header.w = w;
  c.dsc.header.h = h;
  c.dsc.data_size = w * h * 3;
  c.dsc.data = data + 4;
  return &c.dsc;
}

static uint32_t sceneColor(const char *hex) { return strtoul(hex, nullptr, 16); }

static void sceneShow(const uint8_t *json, uint32_t len) {
  JsonDocument doc;
  if (deserializeJson(doc, json, len)) return;
  if (!sceneBox) {
    sceneBox = panel(lv_layer_top(), 0, 0, SCREEN_W, SCREEN_H, 0x07090D, 0);
  }
  lv_obj_clean(sceneBox);
  lv_obj_set_style_bg_color(sceneBox, lv_color_hex(sceneColor(doc["bg"] | "07090D")), 0);
  for (JsonObject it : doc["i"].as<JsonArray>()) {
    const char *k = it["k"] | "";
    int x = it["x"] | 0, y = it["y"] | 0, w = it["w"] | 0, h = it["h"] | 0;
    if (*k == 'r') {
      panel(sceneBox, x, y, w, h, sceneColor(it["c"] | "181C24"), it["r"] | 0);
    } else if (*k == 't') {
      int f = it["f"] | 14;
      const char *a = it["a"] | "l";
      words(sceneBox, f >= 20 ? &font24 : f >= 15 ? &font16 : &font14, sceneColor(it["c"] | "EBEEF5"), x, y, w ? w : SCREEN_W - x,
            it["s"] | "", *a == 'c' ? LV_TEXT_ALIGN_CENTER : *a == 'r' ? LV_TEXT_ALIGN_RIGHT : LV_TEXT_ALIGN_LEFT);
    } else if (*k == 'i') {
      const lv_img_dsc_t *d = sceneIcon(it["n"] | "");
      if (!d) continue;
      lv_obj_t *img = lv_img_create(sceneBox);
      lv_img_set_src(img, d);
      lv_obj_set_pos(img, x, y);
    }
  }
  lv_obj_clear_flag(sceneBox, LV_OBJ_FLAG_HIDDEN);
  sceneUntil = millis() + (doc["t"] | 20) * 1000u;
}
