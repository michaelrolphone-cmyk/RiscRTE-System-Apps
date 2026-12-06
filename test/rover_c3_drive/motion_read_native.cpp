// Compile the production HTTP read and canonical HMAC messages with a mock
// WebServer and independent OpenSSL crypto implementation.
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <iostream>
#include <string>
#include <openssl/hmac.h>

class String : public std::string {
public:
  using std::string::string;
  String(const std::string &s) : std::string(s) {}
  bool startsWith(const char *s) const { return rfind(s, 0) == 0; }
};
struct {
  std::string challenge, auth;
  String arg(const char *) { return challenge; }
  String header(const char *) { return auth; }
  void sendHeader(const char *, const char *) {}
  void send(int code, const char *, const char *body) { std::cout << code << ' ' << body; }
} server;
const auto MBEDTLS_MD_SHA256 = EVP_sha256();
const EVP_MD *mbedtls_md_info_from_type(const EVP_MD *md) { return md; }
int mbedtls_md_hmac(const EVP_MD *md, const uint8_t *key, size_t size, const uint8_t *text,
                    size_t textSize, uint8_t *digest) {
  unsigned length;
  return HMAC(md, key, size, text, textSize, digest, &length) && length == 32 ? 0 : -1;
}
int outputLock;
void portENTER_CRITICAL(int *) {}
void portEXIT_CRITICAL(int *) {}
bool updating, outputFault, pinsChanging;
uint64_t motionEpoch = 17;
struct {uint8_t hardwareMask = 3;} socketOutput;
struct {const char *otaPassword = "0123456789abcdef0123456789abcdef";} network;
const char driveBootId[] = "22222222222222222222222222222222";
namespace RoverSocket { const char *resourceId() { return "stepper.c3.146393940f28"; } }
int64_t fixedTime(void *) { return 1800000080; }
#define time fixedTime
#include "motion_read.inc"
int main(int argc, char **argv) {
  if (argc != 4) return 1;
  server.challenge = argv[1]; server.auth = argv[2]; pinsChanging = !strcmp(argv[3], "1");
  showDriveState();
}
