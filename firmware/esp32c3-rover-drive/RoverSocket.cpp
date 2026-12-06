#include "RoverSocket.h"
#include "DifferentialDrive.h"
#include "RoverIntent.h"
#include "StepPlacement.h"
#include <nvs.h>

#include <Arduino.h>
#include <HTTPClient.h>
#include <Preferences.h>
#include <WebSocketsClient.h>
#include <WiFi.h>
#include <WiFiClientSecure.h>
#include <atomic>
#include <memory>
#include <new>
#include <sys/time.h>

#include "cJSON.h"
#include "esp_sntp.h"
#include "esp_timer.h"
#include "mbedtls/base64.h"
#include "mbedtls/ctr_drbg.h"
#include "mbedtls/entropy.h"
#include "mbedtls/pk.h"
#include "mbedtls/sha256.h"

extern const uint8_t caBundle[] asm("_binary_x509_crt_bundle_start");

namespace RoverSocket {
namespace {
constexpr char Controller[] = "https://biomerte-controller.cantikash.chatgpt.site";
constexpr char Contract[] = "device.outputs.stream:1";
constexpr size_t FrameLimit = 2048;
constexpr size_t ResponseLimit = 12288;
constexpr uint32_t PollMs = 1000;
constexpr uint32_t RetryMs = 5000;

using Json = std::unique_ptr<cJSON, decltype(&cJSON_Delete)>;
Json object() { return Json(cJSON_CreateObject(), cJSON_Delete); }
const cJSON *field(const cJSON *value, const char *name) {
  return cJSON_GetObjectItemCaseSensitive(value, name);
}
const char *str(const cJSON *value, const char *name) {
  const char *s = cJSON_GetStringValue(field(value, name));
  return s ? s : "";
}
double num(const cJSON *value, const char *name) {
  return cJSON_GetNumberValue(field(value, name));
}
bool integer(const cJSON *value, const char *name, uint64_t &out, uint64_t max) {
  const double n = num(value, name);
  if (!isfinite(n) || n < 0 || n > static_cast<double>(max) || floor(n) != n) return false;
  out = static_cast<uint64_t>(n);
  return true;
}
bool equals(const cJSON *value, const char *name, const char *expected) {
  return !strcmp(str(value, name), expected);
}
void set(cJSON *obj, const char *name, const char *value) {
  cJSON_AddStringToObject(obj, name, value);
}
void setNumber(cJSON *obj, const char *name, uint64_t value) {
  char decimal[24];
  snprintf(decimal, sizeof(decimal), "%llu", static_cast<unsigned long long>(value));
  cJSON_AddRawToObject(obj, name, decimal);
}
String print(const cJSON *value) {
  char *raw = cJSON_PrintUnformatted(value);
  String result(raw ? raw : "");
  cJSON_free(raw);
  return result;
}
template <size_t Size>
bool copy(char (&out)[Size], const char *s) {
  const size_t n = strlen(s);
  if (!n || n >= Size) return false;
  memcpy(out, s, n + 1);
  return true;
}
bool asciiToken(const char *s) {
  if (!*s) return false;
  for (; *s; ++s) {
    if (!isalnum(static_cast<unsigned char>(*s)) && *s != '.' && *s != '-' &&
        *s != '_' && *s != ':') return false;
  }
  return true;
}
double utcNow() {
  timeval tv{};
  gettimeofday(&tv, nullptr);
  return static_cast<double>(tv.tv_sec) + tv.tv_usec / 1000000.0;
}
bool timing(uint32_t now, uint32_t since, uint32_t interval) { return now - since >= interval; }

struct Fence {
  uint64_t generation = 0;
  char lease[129] = {};
  char guard[513] = {};
};
bool sameFence(const Fence &a, const Fence &b) {
  return a.generation == b.generation && !strcmp(a.lease, b.lease) && !strcmp(a.guard, b.guard);
}

struct Grant {
  Binding binding;
  double expires = 0;
  char id[129] = {};
  char host[256] = {};
  char path[956] = {};
  uint16_t port = 443;
  char authorization[3960] = {};
};

Outputs outputs;
char resource[48] = {};
char actor[65] = {};
portMUX_TYPE statusMux = portMUX_INITIALIZER_UNLOCKED;
char publicActor[65] = {};
const char *phase = "disabled";
std::atomic<bool> paused{false}, clockReady{false}, socketConnected{false};
std::atomic<uint32_t> fenceVersion{0};
std::atomic<bool> attachmentFailed{false};
SemaphoreHandle_t mailboxLock = nullptr;
SemaphoreHandle_t tlsSetupLock = nullptr;
Grant *mailbox = nullptr;
uint32_t mailboxVersion = 0;

void setPhase(const char *next) {
  portENTER_CRITICAL(&statusMux);
  phase = next;
  portEXIT_CRITICAL(&statusMux);
}
bool publish(const Grant *next) {
  Grant *replacement = next ? new (std::nothrow) Grant(*next) : nullptr;
  if (next && !replacement) return false;
  xSemaphoreTake(mailboxLock, portMAX_DELAY);
  delete mailbox;
  mailbox = replacement;
  mailboxVersion = fenceVersion.load();
  xSemaphoreGive(mailboxLock);
  return true;
}
Grant *receive(uint32_t &version) {
  xSemaphoreTake(mailboxLock, portMAX_DELAY);
  Grant *next = mailbox;
  version = mailboxVersion;
  mailbox = nullptr;
  xSemaphoreGive(mailboxLock);
  return next;
}
void invalidate() {
  ++fenceVersion;
  outputs.neutral();
  publish(nullptr);
}

// This identity is board-local. The service approves its public-key fingerprint.
class Identity {
 public:
  Identity() {
    mbedtls_entropy_init(&entropy_);
    mbedtls_ctr_drbg_init(&random_);
    mbedtls_pk_init(&key_);
  }
  ~Identity() {
    mbedtls_pk_free(&key_);
    mbedtls_ctr_drbg_free(&random_);
    mbedtls_entropy_free(&entropy_);
  }
  bool begin(Preferences &storage) {
    constexpr unsigned char label[] = "rover-step-provider";
    if (mbedtls_ctr_drbg_seed(&random_, mbedtls_entropy_func, &entropy_, label, sizeof(label))) {
      return false;
    }
    unsigned char buffer[1536];
    const size_t stored = storage.getBytesLength("identity");
    if (stored) {
      if (stored > sizeof(buffer) || storage.getBytes("identity", buffer, stored) != stored ||
          mbedtls_pk_parse_key(&key_, buffer, stored, nullptr, 0)) return false;
    } else {
      if (mbedtls_pk_setup(&key_, mbedtls_pk_info_from_type(MBEDTLS_PK_RSA)) ||
          mbedtls_rsa_gen_key(mbedtls_pk_rsa(key_), mbedtls_ctr_drbg_random, &random_, 2048, 65537)) {
        return false;
      }
      const int length = mbedtls_pk_write_key_der(&key_, buffer, sizeof(buffer));
      if (length <= 0 || storage.putBytes("identity", buffer + sizeof(buffer) - length, length) !=
                         static_cast<size_t>(length)) return false;
    }
    const int length = mbedtls_pk_write_pubkey_der(&key_, buffer, sizeof(buffer));
    unsigned char digest[32];
    if (length <= 0 ||
        mbedtls_sha256_ret(buffer + sizeof(buffer) - length, length, digest, 0)) return false;
    for (size_t i = 0; i < sizeof(digest); ++i) snprintf(actor + i * 2, 3, "%02x", digest[i]);
    portENTER_CRITICAL(&statusMux);
    memcpy(publicActor, actor, sizeof(actor));
    portEXIT_CRITICAL(&statusMux);
    return true;
  }
  String publicKey() {
    unsigned char key[512];
    if (mbedtls_pk_write_pubkey_pem(&key_, key, sizeof(key))) return String();
    return String(reinterpret_cast<char *>(key));
  }
  String sign(const String &message) {
    unsigned char digest[32], signature[256], encoded[345];
    size_t length = 0, encodedLength = 0;
    if (!message.length() ||
        mbedtls_sha256_ret(reinterpret_cast<const unsigned char *>(message.c_str()),
                           message.length(), digest, 0) ||
        mbedtls_pk_sign(&key_, MBEDTLS_MD_SHA256, digest, sizeof(digest), signature,
                        &length, mbedtls_ctr_drbg_random, &random_) ||
        mbedtls_base64_encode(encoded, sizeof(encoded), &encodedLength, signature, length)) {
      return String();
    }
    return String(reinterpret_cast<char *>(encoded));
  }

 private:
  mbedtls_entropy_context entropy_;
  mbedtls_ctr_drbg_context random_;
  mbedtls_pk_context key_;
};

class BoundedBody : public Stream {
 public:
  size_t write(uint8_t byte) override { return write(&byte, 1); }
  size_t write(const uint8_t *data, size_t size) override {
    if (size > ResponseLimit - body.length() ||
        !body.concat(reinterpret_cast<const char *>(data), size)) return 0;
    return size;
  }
  int available() override { return 0; }
  int read() override { return -1; }
  int peek() override { return -1; }
  void flush() override {}
  String body;
};

class SetupLock {
 public:
  explicit SetupLock(TickType_t timeout)
      : taken_(xSemaphoreTake(tlsSetupLock, timeout) == pdTRUE) {}
  ~SetupLock() { if (taken_) xSemaphoreGive(tlsSetupLock); }
  explicit operator bool() const { return taken_; }

 private:
  bool taken_;
};

Json post(WiFiClientSecure &tls, const char *endpoint, cJSON *body, int &code) {
  // Arduino 2's CA bundle uses a shared index, which the WebSocket library
  // rebuilds on connect. Serialize TLS setup so an active handshake can use it.
  SetupLock lock(pdMS_TO_TICKS(5000));
  HTTPClient http;
  if (!lock || !http.begin(tls, String(Controller) + endpoint)) {
    code = -1;
    return Json(nullptr, cJSON_Delete);
  }
  http.setConnectTimeout(3500);
  http.setTimeout(4000);
  http.setReuse(false);
  http.addHeader("Content-Type", "application/json");
  http.addHeader("Accept", "application/json");
  code = http.POST(print(body));
  BoundedBody buffer;
  if (code < 200 || code >= 300 || http.getSize() > static_cast<int>(ResponseLimit) ||
      http.writeToStream(&buffer) < 0) return Json(nullptr, cJSON_Delete);
  return Json(cJSON_ParseWithLengthOpts(buffer.body.c_str(), buffer.body.length() + 1,
                                       nullptr, true), cJSON_Delete);
}

bool readBinding(const cJSON *doc, Binding &out) {
  return copy(out.authority, str(doc, "authority")) && copy(out.epoch, str(doc, "epoch")) &&
         integer(doc, "generation", out.generation, MaxJsonInteger) && validBinding(out);
}

bool decodeIntent(const uint8_t *payload, size_t size, bool binary, Intent &intent, PlacementIntent &placement) {
  if (!size || size > FrameLimit) return false;
  if (binary) {
    if (size < 5) return false;
    const uint32_t meta = (uint32_t(payload[0]) << 24) | (uint32_t(payload[1]) << 16) |
                          (uint32_t(payload[2]) << 8) | payload[3];
    if (!meta || meta > size - 4) return false;
    payload += 4;
    size = meta;
  }
  if (memchr(payload, 0, size)) return false;
  char json[FrameLimit + 1];
  memcpy(json, payload, size);
  json[size] = '\0';
  Json msg(cJSON_ParseWithLengthOpts(json, size + 1, nullptr, true), cJSON_Delete);
  const cJSON *outputs = field(msg.get(), "outputs");
  placement.managed = field(outputs, "fenced_mask") != nullptr;
  if (placement.managed == (field(outputs, "mask") != nullptr)) return false;
  uint64_t mask;
  if (!equals(msg.get(), "type", "desired") || !readBinding(msg.get(), intent.binding) ||
      !integer(msg.get(), "sequence", intent.sequence, MaxIntentSequence) ||
      !integer(outputs, placement.managed ? "fenced_mask" : "mask", mask, ChannelMask)) return false;
  const cJSON *stamp = field(msg.get(), "controller_fence");
  if (stamp) {
    uint64_t generation;
    if (!integer(stamp, "grant_generation", generation, MaxJsonInteger) ||
        !placement.claim.assign(str(stamp, "service_id"), str(stamp, "boot_epoch"), generation)) {
      if (mask) return false;
    }
  }
  if (mask && placement.managed != (stamp != nullptr)) return false;
  const char *challenge = str(msg.get(), "fence_challenge");
  if (!mask && isHex(challenge, 24)) copy(placement.challenge, challenge);
  intent.mask = static_cast<uint8_t>(mask);
  intent.issued = num(msg.get(), "issued_at");
  intent.expires = num(msg.get(), "expires_at");
  return true;
}

String encodeAck(const Binding &binding, bool applied, uint64_t sequence, uint8_t mask,
                 uint64_t monotonicMs, const PlacementIntent *confirmed) {
  Json msg = object();
  set(msg.get(), "type", "ack");
  set(msg.get(), "stage", applied ? "applied" : "received");
  setNumber(msg.get(), "sequence", sequence * 2 + (applied ? 2 : 1));
  setNumber(msg.get(), "intent_sequence", sequence);
  set(msg.get(), "epoch", binding.epoch);
  set(msg.get(), "authority", binding.authority);
  setNumber(msg.get(), "generation", binding.generation);
  setNumber(msg.get(), "commanded_mask", mask);
  cJSON_AddFalseToObject(msg.get(), "contact_feedback");
  setNumber(msg.get(), "provider_monotonic_ms", monotonicMs);
  if (confirmed) {
    cJSON_AddTrueToObject(msg.get(), "placement_fence_v1");
    set(msg.get(), "fence_challenge", confirmed->challenge);
    cJSON *stamp = cJSON_AddObjectToObject(msg.get(), "controller_fence");
    set(stamp, "service_id", confirmed->claim.service);
    set(stamp, "boot_epoch", confirmed->claim.epoch);
    setNumber(stamp, "grant_generation", confirmed->claim.generation);
  }
  return print(msg.get());
}

bool parseEndpoint(const char *url, Grant &grant) {
  if (strncmp(url, "wss://", 6)) return false;
  const char *host = url + 6;
  const char *path = strchr(host, '/');
  if (!path || !path[1] || strpbrk(url, "\r\n\t ?#@")) return false;
  const char *colon = static_cast<const char *>(memchr(host, ':', path - host));
  size_t hostLength = (colon ? colon : path) - host;
  if (!hostLength || hostLength >= sizeof(grant.host)) return false;
  memcpy(grant.host, host, hostLength);
  grant.host[hostLength] = '\0';
  if (!asciiToken(grant.host)) return false;
  if (colon) {
    char *end = nullptr;
    const unsigned long port = strtoul(colon + 1, &end, 10);
    if (end != path || port == 0 || port > 65535) return false;
    grant.port = static_cast<uint16_t>(port);
  }
  const int bytes = snprintf(grant.path, sizeof(grant.path), "%s/control", path);
  return bytes > 0 && static_cast<size_t>(bytes) < sizeof(grant.path);
}

Json offerArguments(const char *provider, const char *target) {
  Json args = object();
  setNumber(args.get(), "capacity", 1);
  cJSON *config = cJSON_AddObjectToObject(args.get(), "configuration");
  set(config, "lease_class", "persistent");
  cJSON *stream = cJSON_AddObjectToObject(config, "stream");
  setNumber(stream, "buffer_depth", 1);
  set(stream, "delivery", "supersedable");
  set(stream, "direction", "bidirectional");
  cJSON_AddTrueToObject(stream, "enabled");
  cJSON_AddItemToArray(cJSON_AddArrayToObject(stream, "lanes"), cJSON_CreateString("control"));
  setNumber(stream, "max_message_bytes", FrameLimit);
  setNumber(stream, "messages_per_second", 100);
  // Both capability discovery and stream.open carry this resource's schema.
  cJSON *schema = cJSON_AddObjectToObject(stream, "schema");
  cJSON *control = cJSON_AddObjectToObject(schema, "control");
  cJSON *channels = cJSON_AddArrayToObject(control, "channels");
  for (size_t bit = 0; bit < sizeof(StepPins) / sizeof(StepPins[0]); ++bit) {
    cJSON *channel = cJSON_CreateObject();
    setNumber(channel, "bit", bit);
    setNumber(channel, "gpio", StepPins[bit]);
    cJSON_AddItemToArray(channels, channel);
  }
  set(control, "desired", "Managed outputs.fenced_mask uses forward=1, reverse=2, left=4, right=8. Before managed adoption outputs.mask drives the listed GPIO channels.");
  setNumber(control, "duty_percent", 95);
  setNumber(control, "frequency_hz", 250);
  set(control, "mapping", "differential_drive");
  setNumber(control, "max_intent_seconds", 1);
  setNumber(control, "max_mask", ChannelMask);
  setNumber(control, "neutral_mask", 0);
  cJSON_AddTrueToObject(config, "stream_only");
  set(args.get(), "contract", Contract);
  set(args.get(), "provider", provider);
  set(args.get(), "resource", target);
  set(args.get(), "state", "ready");
  return args;
}

class Provider {
 public:
  void run() {
    if (!storage_.begin("step-biome") || !identity_.begin(storage_)) {
      setPhase("identity-storage-error");
      return;
    }
    tls_.setCACertBundle(caBundle);
    tls_.setHandshakeTimeout(5);
    site_ = storage_.getString("site");
    challenge_ = storage_.getString("challenge");
    enrolled_ = storage_.getBool("enrolled");
    const size_t fenceSize = storage_.getBytesLength("fence");
    if (fenceSize && (fenceSize != sizeof(fence_) ||
                      storage_.getBytes("fence", &fence_, sizeof(fence_)) != sizeof(fence_) ||
                      !memchr(fence_.lease, 0, sizeof(fence_.lease)) ||
                      !memchr(fence_.guard, 0, sizeof(fence_.guard)))) {
      setPhase("fence-storage-error");
      return;
    }
    if (!asciiToken(site_.c_str()) || !isHex(challenge_.c_str(), 64)) {
      site_.clear();
      challenge_.clear();
      enrolled_ = false;
    }
    for (;;) {
      uint32_t wait = RetryMs;
      if (paused.load() || WiFi.status() != WL_CONNECTED || !outputs.ready()) {
        if (!session_.isEmpty()) { invalidate(); session_.clear(); }
        offered_ = false;
        setPhase("waiting-for-lan");
      } else if (!clockReady.load()) {
        setPhase("synchronizing-clock");
      } else if (!enrolled_) {
        enroll();
      } else if (!offered_) {
        offered_ = offer();
        if (offered_) wait = PollMs;
      } else {
        wait = poll() ? PollMs : RetryMs;
      }
      vTaskDelay(pdMS_TO_TICKS(wait));
    }
  }

 private:
  Json call(const char *operation, Json args) {
    // Arguments are inserted in alphabetical order at each call site. The canonical
    // signed body excludes auth and uses ASCII tokens and safe integers.
    Json body = object();
    cJSON_AddItemToObject(body.get(), "arguments", args.release());
    char id[33];
    snprintf(id, sizeof(id), "%08lx%08lx%08lx%08lx", (unsigned long)esp_random(),
             (unsigned long)esp_random(), (unsigned long)esp_random(), (unsigned long)esp_random());
    set(body.get(), "id", id);
    set(body.get(), "operation", operation);
    set(body.get(), "realm", "site");
    set(body.get(), "site", site_.c_str());
    const String signature = identity_.sign(print(body.get()));
    if (signature.isEmpty()) return Json(nullptr, cJSON_Delete);
    cJSON *auth = cJSON_AddObjectToObject(body.get(), "auth");
    set(auth, "actor", actor);
    set(auth, "signature", signature.c_str());
    int code;
    auto response = post(tls_, "/api/provider/call", body.get(), code);
    if (!response && (code < 0 || code >= 500)) {
      vTaskDelay(pdMS_TO_TICKS(300));
      response = post(tls_, "/api/provider/call", body.get(), code);
    }
    return response;
  }

  void enroll() {
    Json body = object();
    int code = 0;
    if (challenge_.isEmpty()) {
      setPhase("requesting-enrollment");
      set(body.get(), "label", resource);
      const String pub = identity_.publicKey();
      if (pub.isEmpty()) return;
      set(body.get(), "public_key", pub.c_str());
      Json response = post(tls_, "/api/provider/pair/begin", body.get(), code);
      const cJSON *result = field(response.get(), "result");
      const char *site = str(result, "site"), *challenge = str(result, "challenge");
      if (!equals(result, "key", actor) || !isHex(challenge, 64) ||
          !asciiToken(site) || strlen(site) > 128) return;
      if (storage_.putString("site", site) != strlen(site) ||
          storage_.putString("challenge", challenge) != 64) {
        setPhase("identity-storage-error");
        return;
      }
      site_ = site;
      challenge_ = challenge;
    }
    setPhase("awaiting-enrollment-approval");
    body = object();
    set(body.get(), "challenge", challenge_.c_str());
    set(body.get(), "key", actor);
    set(body.get(), "site", site_.c_str());
    const String signature = identity_.sign(print(body.get()));
    if (signature.isEmpty()) return;
    set(body.get(), "signature", signature.c_str());
    Json response = post(tls_, "/api/provider/pair/finish", body.get(), code);
    const cJSON *result = field(response.get(), "result");
    if (equals(result, "credential", actor) && equals(result, "site", site_.c_str())) {
      enrolled_ = storage_.putBool("enrolled", true) > 0;
    } else if (code == 404 || code == 410) {
      // An unapproved challenge can expire before the operator sees it.
      storage_.remove("challenge");
      challenge_.clear();
    }
  }

  bool ours(const cJSON *record) {
    return equals(record, "provider", actor) && equals(record, "resource", resource);
  }

  bool offer() {
    setPhase("registering-output-stream");
    Json response = call("cap.offer", offerArguments(actor, resource));
    const cJSON *result = field(response.get(), "result");
    return ours(result) && equals(result, "contract", Contract);
  }

  bool readFence(const cJSON *record, Fence &next) {
    return ours(record) && copy(next.lease, str(record, "id")) && asciiToken(next.lease) &&
           copy(next.guard, str(record, "guard")) &&
           integer(record, "generation", next.generation, MaxJsonInteger) && next.generation;
  }

  bool bindFence(const cJSON *record) {
    Fence next{};
    if (!readFence(record, next) || next.generation < fence_.generation ||
        (next.generation == fence_.generation && !sameFence(next, fence_))) return false;
    invalidate();
    session_.clear();
    const bool neutral = outputs.fence();
    if (!neutral) {
      outputs.finishFence();
      return false;
    }
    if (next.generation != fence_.generation) {
      if (storage_.putBytes("fence", &next, sizeof(next)) != sizeof(next)) {
        outputs.finishFence();
        return false;
      }
      fence_ = next;
    }
    outputs.finishFence();
    Json args = object();
    setNumber(args.get(), "generation", next.generation);
    set(args.get(), "lease", next.lease);
    set(args.get(), "provider", actor);
    Json response = call("cap.fenced", std::move(args));
    const cJSON *result = field(response.get(), "result");
    Fence confirmed{};
    return equals(result, "state", "bound") && readFence(result, confirmed) &&
           sameFence(next, confirmed);
  }

  bool matching(const cJSON *record) {
    uint64_t generation;
    return ours(record) && equals(record, "contract", Contract) &&
           equals(record, "lease", fence_.lease) && fence_.generation &&
           integer(record, "generation", generation, MaxJsonInteger) &&
           generation == fence_.generation;
  }

  bool attach(const cJSON *hint) {
    const char *id = str(hint, "id");
    if (!asciiToken(id) || strlen(id) > 128) return false;
    Json args = object();
    set(args.get(), "role", "provider");
    set(args.get(), "session", id);
    Json response = call("stream.attach", std::move(args));
    const cJSON *result = field(response.get(), "result");
    std::unique_ptr<Grant> grant(new (std::nothrow) Grant{});
    if (!grant || !matching(result) || !equals(result, "role", "provider") ||
        !equals(result, "id", id) || !equals(result, "epoch", str(hint, "epoch")) ||
        !readBinding(result, grant->binding) || !copy(grant->id, id) ||
        !parseEndpoint(str(result, "url"), *grant)) return false;
    grant->expires = num(result, "expires_at");
    if (!isfinite(grant->expires) || grant->expires <= utcNow()) return false;
    const char *credential = str(result, "attachment_credential");
    if (!*credential || strpbrk(credential, "\r\n\t ")) return false;
    const int length = snprintf(grant->authorization, sizeof(grant->authorization),
                                "Stream %s", credential);
    if (length < 0 || static_cast<size_t>(length) >= sizeof(grant->authorization)) return false;
    attachmentFailed.store(false);
    if (!publish(grant.get())) return false;
    session_ = id;
    epoch_ = grant->binding.epoch;
    return true;
  }

  bool poll() {
    setPhase(socketConnected.load() ? "socket-connected" : "awaiting-control-session");
    Json args = object();
    setNumber(args.get(), "limit", 1);
    set(args.get(), "provider", actor);
    Json response = call("provider.poll", std::move(args));
    const cJSON *result = field(response.get(), "result");
    const cJSON *fences = field(result, "fences"), *streams = field(result, "streams");
    if (!cJSON_IsArray(fences) || !cJSON_IsArray(streams)) return false;
    for (const cJSON *record = fences->child; record; record = record->next) {
      if (ours(record)) return bindFence(record);
    }
    for (const cJSON *record = streams->child; record; record = record->next) {
      if (!matching(record)) continue;
      if (session_ == str(record, "id") && epoch_ == str(record, "epoch") &&
          !attachmentFailed.load()) return true;
      invalidate();
      session_.clear();
      return attach(record);
    }
    if (!session_.isEmpty()) {
      invalidate();
      session_.clear();
    }
    return true;
  }

  Identity identity_;
  Preferences storage_;
  WiFiClientSecure tls_;
  Fence fence_;
  String site_, challenge_, session_, epoch_;
  bool enrolled_ = false, offered_ = false;
};

class Socket {
 public:
  void run() {
    PlacementFence floor;
    size_t size = sizeof(floor);
    if (nvs_open("step-biome", NVS_READWRITE, &store_) == ESP_OK) {
      const esp_err_t result = nvs_get_blob(store_, "placement", &floor, &size);
      placement_.load(floor, result == ESP_ERR_NVS_NOT_FOUND ||
                             (result == ESP_OK && size == sizeof(floor) && floor.valid()));
    }
    websocket_.setExtraHeaders("");
    websocket_.onEvent([this](WStype_t type, uint8_t *data, size_t size) {
      event(type, data, size);
    });
    for (;;) {
      if (paused.load() || WiFi.status() != WL_CONNECTED || !clockReady.load()) {
        if (grant_) close();
      } else {
        uint32_t nextVersion;
        if (Grant *next = receive(nextVersion)) {
          close();
          if (nextVersion == fenceVersion.load()) {
            grant_.reset(next);
            version_ = nextVersion;
            started_ = millis();
            websocket_.beginSslWithBundle(grant_->host, grant_->port, grant_->path, caBundle, "");
            websocket_.setAuthorization(grant_->authorization);
            websocket_.setReconnectInterval(1500);
            websocket_.enableHeartbeat(10000, 2500, 2);
          } else {
            delete next;
          }
        }
        if (grant_) {
          if (version_ != fenceVersion.load() || utcNow() >= grant_->expires ||
              (!socketConnected.load() && timing(millis(), started_, 9000))) {
            fail();
          } else {
            if (websocket_.isConnected()) {
              websocket_.loop();
            } else {
              SetupLock lock(0);
              if (lock) websocket_.loop();
            }
            if (pending_ && socketConnected.load() && outputs.applied(sequence_, gpioMask_)) {
              pending_ = false;
              const bool confirmed = !mask_ && candidate_.prepare() &&
                  version_ == fenceVersion.load() && !paused.load() && utcNow() < grant_->expires &&
                  esp_timer_get_time() < deadline_ && placement_.confirmNeutral(candidate_,
                    [this](const PlacementFence &floor) {
                      return nvs_set_blob(store_, "placement", &floor, sizeof(floor)) == ESP_OK &&
                             nvs_commit(store_) == ESP_OK;
                    });
              ack(true, confirmed ? &candidate_ : nullptr);
            }
          }
        }
      }
      vTaskDelay(pdMS_TO_TICKS(1));
    }
  }

 private:
  void close() {
    outputs.neutral();
    socketConnected.store(false);
    receiver_.detach();
    placement_.detach();
    pending_ = false;
    fragmented_ = false;
    websocket_.disconnect();
    grant_.reset();
  }
  void fail() {
    if (version_ == fenceVersion.load()) attachmentFailed.store(true);
    close();
  }
  void ack(bool applied, const PlacementIntent *confirmed = nullptr) {
    String wire = encodeAck(grant_->binding, applied, sequence_,
                            applied ? mask_ : (candidate_.managed ? DifferentialDrive::logicalMask(outputs.commandedMask())
                                                                 : outputs.commandedMask()),
                            esp_timer_get_time() / 1000, confirmed);
    websocket_.sendTXT(wire);
  }
  void data(const uint8_t *payload, size_t size, bool binary) {
    if (!grant_ || !socketConnected.load() ||
        version_ != fenceVersion.load() || paused.load() || !clockReady.load()) return;
    Intent intent;
    PlacementIntent frame;
    if (!decodeIntent(payload, size, binary, intent, frame) || intent.expires > grant_->expires ||
        !placement_.allows(frame, intent.mask)) return;
    const int64_t mono = esp_timer_get_time();
    uint64_t remainingUs;
    if (!receiver_.accept(intent, utcNow(), remainingUs) ||
        version_ != fenceVersion.load() || paused.load()) return;
    uint8_t pins = intent.mask;
    const bool valid = frame.managed ? DifferentialDrive::mix(intent.mask, pins)
                                     : DifferentialDrive::safeOutputs(pins);
    if (!valid) {
      outputs.neutral();
      pending_ = false;
      return;
    }
    if (!outputs.apply(pins, mono + remainingUs, intent.sequence)) return;
    gpioMask_ = pins;
    // A concurrent fence/suspend may have landed after the first version check.
    if (version_ != fenceVersion.load() || paused.load()) {
      outputs.neutral();
      return;
    }
    if (!intent.mask && frame.prepare()) placement_.detach();
    candidate_ = frame;
    deadline_ = mono + remainingUs;
    sequence_ = intent.sequence;
    mask_ = intent.mask;
    pending_ = true;
    ack(false);
  }
  void event(WStype_t type, uint8_t *payload, size_t length) {
    switch (type) {
      case WStype_CONNECTED:
        if (!grant_ || version_ != fenceVersion.load() || paused.load()) return;
        outputs.neutral();
        placement_.detach();
        socketConnected.store(receiver_.attach(grant_->binding));
        break;
      case WStype_DISCONNECTED:
      case WStype_ERROR:
        if (socketConnected.exchange(false)) started_ = millis();
        receiver_.detach();
        placement_.detach();
        outputs.neutral();
        pending_ = false;
        fragmented_ = false;
        break;
      case WStype_TEXT:
      case WStype_BIN:
        data(payload, length, type == WStype_BIN);
        break;
      case WStype_FRAGMENT_TEXT_START:
      case WStype_FRAGMENT_BIN_START:
        fragmented_ = true;
        binary_ = type == WStype_FRAGMENT_BIN_START;
        used_ = 0;
        append(payload, length);
        break;
      case WStype_FRAGMENT:
      case WStype_FRAGMENT_FIN:
        append(payload, length);
        if (type == WStype_FRAGMENT_FIN && fragmented_) {
          fragmented_ = false;
          data(buffer_, used_, binary_);
        }
        break;
      default:
        break;
    }
  }
  void append(const uint8_t *payload, size_t length) {
    if (!fragmented_ || length > FrameLimit - used_) { fragmented_ = false; return; }
    memcpy(buffer_ + used_, payload, length);
    used_ += length;
  }

  WebSocketsClient websocket_;
  Receiver receiver_;
  StepPlacement placement_;
  PlacementIntent candidate_;
  nvs_handle_t store_ = 0;
  int64_t deadline_ = 0;
  std::unique_ptr<Grant> grant_;
  uint32_t started_ = 0, version_ = 0;
  bool pending_ = false, fragmented_ = false, binary_ = false;
  uint64_t sequence_ = 0;
  uint8_t mask_ = 0, gpioMask_ = 0, buffer_[FrameLimit] = {};
  size_t used_ = 0;
};

void realtimeAvailable(timeval *) { clockReady.store(true); }

void providerTask(void *) {
  std::unique_ptr<Provider> provider(new (std::nothrow) Provider);
  if (provider) provider->run();
  vTaskDelete(nullptr);
}

void socketTask(void *) {
  std::unique_ptr<Socket> socket(new (std::nothrow) Socket);
  if (socket) socket->run();
  vTaskDelete(nullptr);
}
}  // namespace

void begin(const Outputs &callbacks, uint64_t mac) {
  outputs = callbacks;
  snprintf(resource, sizeof(resource), "stepper.c3.%02x%02x%02x%02x%02x%02x",
           unsigned(mac & 0xff), unsigned(mac >> 8 & 0xff), unsigned(mac >> 16 & 0xff),
           unsigned(mac >> 24 & 0xff), unsigned(mac >> 32 & 0xff), unsigned(mac >> 40 & 0xff));
  mailboxLock = xSemaphoreCreateMutex();
  tlsSetupLock = xSemaphoreCreateMutex();
  if (!mailboxLock || !tlsSetupLock) { setPhase("socket-start-failed"); return; }
  sntp_set_time_sync_notification_cb(realtimeAvailable);
  configTime(0, 0, "pool.ntp.org", "time.cloudflare.com");
  if (xTaskCreate(socketTask, "rover-socket", 8192, nullptr, 2, nullptr) != pdPASS ||
      xTaskCreate(providerTask, "rover-provider", 12288, nullptr, 1, nullptr) != pdPASS) {
    setPhase("socket-start-failed");
    return;
  }
  setPhase("waiting-for-lan");
}

void suspend() {
  paused.store(true);
  ++fenceVersion;
  if (outputs.neutral) outputs.neutral();
}

void resume() { paused.store(false); }

void status(char *destination, unsigned size) {
  portENTER_CRITICAL(&statusMux);
  const char *current = phase;
  char fingerprint[sizeof(publicActor)];
  memcpy(fingerprint, publicActor, sizeof(fingerprint));
  portEXIT_CRITICAL(&statusMux);
  snprintf(destination, size, "phase=%s resource=%s actor=%s connected=%u clock=%u",
           current, resource, fingerprint, socketConnected.load() ? 1U : 0U,
           clockReady.load() ? 1U : 0U);
}
}  // namespace RoverSocket
