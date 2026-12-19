// The link to the hub: USB, or Wi-Fi once set up. On Wi-Fi the board is the server (the PC only dials out),
// both sides prove they hold the pairing token, and everything is AES-128-CTR encrypted.
#pragma once
#include <Arduino.h>
#include <ESPmDNS.h>
#include <Preferences.h>
#include <WiFi.h>
#include <lwip/sockets.h>
#include <mbedtls/aes.h>
#include <mbedtls/md.h>

#ifndef RAOUL_MDNS  // the name on the network: platformio.ini gives the second board its own
#define RAOUL_MDNS "raoul"
#endif

static const uint16_t LINK_PORT = 8766;

struct Cipher {
  mbedtls_aes_context aes;
  uint8_t counter[16], block[16];
  size_t used;
  void begin(const uint8_t *key) {
    mbedtls_aes_init(&aes);
    mbedtls_aes_setkey_enc(&aes, key, 128);
    memset(counter, 0, 16);
    used = 0;
  }
  void run(const uint8_t *in, uint8_t *out, size_t n) { mbedtls_aes_crypt_ctr(&aes, n, &used, counter, block, in, out); }
};

static uint8_t linkToken[32];
static bool linkPaired = false;
static volatile int client = -1;
static volatile bool clientBroken = false;
static int pending = -1;
static Cipher rxCipher, txCipher, pendingRx, pendingTx;
static SemaphoreHandle_t txLock;
static String wifiSsid, wifiPass;

static void proof(const uint8_t *token, const char *label, const uint8_t *a, const uint8_t *b, uint8_t *out) {
  uint8_t msg[48];
  size_t n = strlen(label);
  memcpy(msg, label, n);
  memcpy(msg + n, a, 16);
  memcpy(msg + n + 16, b, 16);
  mbedtls_md_hmac(mbedtls_md_info_from_type(MBEDTLS_MD_SHA256), token, 32, msg, n + 32, out);
}

static bool recvAll(int fd, uint8_t *to, size_t n) {
  while (n) {
    int got = recv(fd, to, n, 0);
    if (got <= 0) return false;
    to += got;
    n -= got;
  }
  return true;
}

static void wifiApply() {
  WiFi.disconnect();
  if (!wifiSsid.length()) return (void)WiFi.mode(WIFI_OFF);
  WiFi.mode(WIFI_STA);
  WiFi.setSleep(false);
  WiFi.setAutoReconnect(true);
  WiFi.begin(wifiSsid.c_str(), wifiPass.c_str());
}

// Accepts and authenticates in its own task, so a stranger knocking never stalls the face.
static void acceptTask(void *) {
  int server = -1;
  bool named = false;
  for (;;) {
    if (!linkPaired || WiFi.status() != WL_CONNECTED) {
      vTaskDelay(500);
      continue;
    }
    if (!named) named = MDNS.begin(RAOUL_MDNS);
    if (server < 0) {
      server = socket(AF_INET, SOCK_STREAM, 0);
      int yes = 1;
      setsockopt(server, SOL_SOCKET, SO_REUSEADDR, &yes, sizeof(yes));
      sockaddr_in addr = {};
      addr.sin_family = AF_INET;
      addr.sin_port = htons(LINK_PORT);
      if (bind(server, (sockaddr *)&addr, sizeof(addr)) || listen(server, 1)) {
        close(server);
        server = -1;
        vTaskDelay(1000);
        continue;
      }
    }
    int fd = accept(server, nullptr, nullptr);
    if (fd < 0) {
      vTaskDelay(100);
      continue;
    }
    timeval tv = {3, 0};
    setsockopt(fd, SOL_SOCKET, SO_RCVTIMEO, &tv, sizeof(tv));
    setsockopt(fd, SOL_SOCKET, SO_SNDTIMEO, &tv, sizeof(tv));
    int yes = 1;
    setsockopt(fd, IPPROTO_TCP, TCP_NODELAY, &yes, sizeof(yes));
    uint8_t hello[22] = "RAOUL1", reply[48], want[32], key[32];
    uint8_t *mine = hello + 6, *theirs = reply;
    esp_fill_random(mine, 16);
    bool ok = send(fd, hello, 22, 0) == 22 && recvAll(fd, reply, 48);
    if (ok) {
      proof(linkToken, "hub", mine, theirs, want);
      uint8_t diff = 0;
      for (int i = 0; i < 32; i++) diff |= want[i] ^ reply[16 + i];
      ok = !diff;
    }
    if (ok) {
      proof(linkToken, "board", theirs, mine, want);
      ok = send(fd, want, 32, 0) == 32;
    }
    if (!ok || pending >= 0) {
      close(fd);
      continue;
    }
    proof(linkToken, "h2b", mine, theirs, key);
    pendingRx.begin(key);
    proof(linkToken, "b2h", mine, theirs, key);
    pendingTx.begin(key);
    pending = fd;
  }
}

static void linkBegin() {
  txLock = xSemaphoreCreateMutex();
  Preferences p;
  p.begin("raoul", true);
  wifiSsid = p.getString("ssid", "");
  wifiPass = p.getString("pass", "");
  linkPaired = p.getBytes("token", linkToken, 32) == 32;
  p.end();
  if (wifiSsid.length()) wifiApply();
  xTaskCreatePinnedToCore(acceptTask, "accept", 6144, nullptr, 3, nullptr, 0);
}

// Set up over USB only: "ssid \t password \t 64 hex digits of token"; an empty name forgets Wi-Fi.
static void linkProvision(char *msg) {
  char *pass = strchr(msg, '\t');
  char *hex = pass ? strchr(pass + 1, '\t') : nullptr;
  if (!hex) return;
  *pass++ = 0;
  *hex++ = 0;
  bool good = strlen(hex) == 64;
  for (int i = 0; good && i < 32; i++) {
    char two[3] = {hex[2 * i], hex[2 * i + 1], 0};
    linkToken[i] = strtoul(two, nullptr, 16);
  }
  linkPaired = good && msg[0];
  wifiSsid = linkPaired ? msg : "";
  wifiPass = linkPaired ? pass : "";
  Preferences p;
  p.begin("raoul", false);
  p.clear();
  if (linkPaired) {
    p.putString("ssid", wifiSsid);
    p.putString("pass", wifiPass);
    p.putBytes("token", linkToken, 32);
  }
  p.end();
  wifiApply();
}

// Called by the reading loop: swaps in a freshly authenticated hub, drops a broken one.
static bool linkService() {
  if (clientBroken || pending >= 0) {
    xSemaphoreTake(txLock, portMAX_DELAY);
    if (client >= 0) close(client);
    client = pending;
    pending = -1;
    clientBroken = false;
    if (client >= 0) {
      rxCipher = pendingRx;
      txCipher = pendingTx;
    }
    xSemaphoreGive(txLock);
    return client >= 0;
  }
  return false;
}

static bool wifiHasData() {
  if (client < 0) return false;
  fd_set set;
  FD_ZERO(&set);
  FD_SET(client, &set);
  timeval tv = {0, 0};
  return select(client + 1, &set, nullptr, nullptr, &tv) > 0;
}

static bool wifiRead(uint8_t *to, size_t n) {
  if (client < 0 || !recvAll(client, to, n)) {
    clientBroken = client >= 0;
    return false;
  }
  rxCipher.run(to, to, n);
  return true;
}

// Callers hold txLock.
static bool wifiWrite(const uint8_t *data, size_t n) {
  static uint8_t out[1024];
  while (n && client >= 0 && !clientBroken) {
    size_t part = min(n, sizeof(out));
    txCipher.run(data, out, part);
    for (size_t sent = 0; sent < part;) {
      int k = send(client, out + sent, part - sent, 0);
      if (k <= 0) {
        clientBroken = true;
        return false;
      }
      sent += k;
    }
    data += part;
    n -= part;
  }
  return !n;
}
