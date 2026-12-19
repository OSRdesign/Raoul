// Another character than the built-in one: sent by the hub ('C' frames), kept in the unused "spiffs" partition.
#pragma once
#include <esp_partition.h>
#include <esp_rom_crc.h>

struct CharHead { char magic[4]; uint32_t len, crc; uint16_t pace, flags; };  // then the frames, as in mascot.bin
static const uint16_t CHAR_NO_CONFETTI = 1;

static const uint8_t *mascotData = mascotStart;
static uint8_t *charMem = nullptr;
static uint32_t charId = 0;  // the crc of the one worn, 0 for the built-in
static uint16_t charPace = 100, charFlags = 0;

static const esp_partition_t *charPart() {
  return esp_partition_find_first(ESP_PARTITION_TYPE_DATA, ESP_PARTITION_SUBTYPE_DATA_SPIFFS, nullptr);
}

static void charBuiltin() {
  mascotData = mascotStart;
  free(charMem);
  charMem = nullptr;
  charId = 0;
  charPace = 100;
  charFlags = 0;
}

// 16 animations of 8 frames, none larger than the frame buffer, every offset inside the data
static bool charSound(const uint8_t *d, uint32_t len) {
  uint16_t size;
  if (len < 4 + 4 * 129 || d[0] != 16 || d[1] != 8) return false;
  memcpy(&size, d + 2, 2);
  if (!size || size > 150) return false;
  uint32_t last = 4 + 4 * 129;
  for (int i = 0; i <= 128; i++) {
    uint32_t at;
    memcpy(&at, d + 4 + 4 * i, 4);
    if (at < last || at > len || (at - last) % 4) return false;
    last = at;
  }
  return true;
}

static void charLoad() {
  charBuiltin();
  const esp_partition_t *part = charPart();
  CharHead head;
  if (!part || esp_partition_read(part, 0, &head, sizeof(head)) != ESP_OK) return;
  if (memcmp(head.magic, "RCH1", 4) || head.len > part->size - sizeof(head)) return;
  uint8_t *mem = (uint8_t *)ps_malloc(head.len);
  if (!mem) return;
  if (esp_partition_read(part, sizeof(head), mem, head.len) != ESP_OK ||
      esp_rom_crc32_le(0, mem, head.len) != head.crc || !charSound(mem, head.len)) {
    free(mem);
    return;
  }
  charMem = mem;
  mascotData = mem;
  charId = head.crc;
  charPace = constrain((int)head.pace, 40, 300);
  charFlags = head.flags;
}

// "offset, total, up to 4096 bytes", in order; total 0 takes the built-in one back.
// True when the look has changed. The header is written last, so a transfer cut short leaves nothing half worn.
static bool charFrame(const uint8_t *buf, uint32_t len) {
  static uint32_t next = 0;
  static CharHead head;
  const esp_partition_t *part = charPart();
  if (!part || len < 8) return false;
  uint32_t off, total, n = len - 8;
  memcpy(&off, buf, 4);
  memcpy(&total, buf + 4, 4);
  if (!total) {
    esp_partition_erase_range(part, 0, 4096);
    charBuiltin();
    return true;
  }
  if (total <= sizeof(head) || total > part->size || off % 4096 || n > 4096 || !n) return false;
  if (!off) {
    if (n < sizeof(head)) return false;
    memcpy(&head, buf + 8, sizeof(head));
    next = 0;
  }
  if (off != next || esp_partition_erase_range(part, off, 4096) != ESP_OK) return false;
  uint32_t skip = off ? 0 : sizeof(head);
  if (esp_partition_write(part, off + skip, buf + 8 + skip, n - skip) != ESP_OK) return false;
  next += n;
  if (next < total) return false;
  next = 0;
  esp_partition_write(part, 0, &head, sizeof(head));
  charLoad();
  return true;
}
