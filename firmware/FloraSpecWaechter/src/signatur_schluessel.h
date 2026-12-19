// Öffentlicher Schlüssel, mit dem Firmware-Updates über WLAN geprüft werden (ab floraspec-16 / display-4).
// Die FloraSpec-Releases sind mit dem zugehörigen privaten Schlüssel signiert (firmware/kamera.py bzw. display.py
// bauen + signieren; die Signatur steht in firmware.json). Ein Update ohne gültige Signatur nimmt das Gerät nicht
// an – auch nicht von jemandem, der das Kamera-Passwort bzw. den Display-Schlüssel kennt.
// Eigene Firmware bauen: eigenes Schlüsselpaar erzeugen (openssl ecparam -name prime256v1 -genkey -noout -out
// mein.pem), den öffentlichen Teil hier eintragen (openssl ec -in mein.pem -pubout), einmal per USB aufspielen und
// danach mit FLORASPEC_SIGNATUR=mein.pem bauen.
#pragma once
#include <Arduino.h>
#include "mbedtls/pk.h"

static const char FIRMWARE_SIGNATUR_SCHLUESSEL[] =
    "-----BEGIN PUBLIC KEY-----\n"
    "MFkwEwYHKoZIzj0CAQYIKoZIzj0DAQcDQgAEfGIc7XMfHwQFV20IE2w5pzgj457r\n"
    "YCyFbbVW7srLRDv2PeITo8ISeroahxI0W0jEGpcMRhJE2TRQ+wS78fqsPQ==\n"
    "-----END PUBLIC KEY-----\n";

// sha: SHA-256 der Firmware als 64 Hex-Zeichen, sigHex: ECDSA-P256-Signatur (DER) als Hex-Text
static bool firmwareSignaturOk(const char *sha, const char *sigHex) {
  uint8_t hash[32], sig[80];
  size_t sl = strlen(sigHex);
  if (strlen(sha) != 64 || sl < 16 || sl % 2 || sl / 2 > sizeof(sig)) return false;
  auto wert = [](char c) -> int {
    if (c >= '0' && c <= '9') return c - '0';
    c |= 0x20;
    return c >= 'a' && c <= 'f' ? c - 'a' + 10 : -1;
  };
  for (size_t i = 0; i < 64; i += 2) {
    int a = wert(sha[i]), b = wert(sha[i + 1]);
    if (a < 0 || b < 0) return false;
    hash[i / 2] = (uint8_t)(a * 16 + b);
  }
  for (size_t i = 0; i < sl; i += 2) {
    int a = wert(sigHex[i]), b = wert(sigHex[i + 1]);
    if (a < 0 || b < 0) return false;
    sig[i / 2] = (uint8_t)(a * 16 + b);
  }
  mbedtls_pk_context pk;
  mbedtls_pk_init(&pk);
  bool ok = mbedtls_pk_parse_public_key(&pk, (const unsigned char *)FIRMWARE_SIGNATUR_SCHLUESSEL,
                                        sizeof(FIRMWARE_SIGNATUR_SCHLUESSEL)) == 0
            && mbedtls_pk_verify(&pk, MBEDTLS_MD_SHA256, hash, 32, sig, sl / 2) == 0;
  mbedtls_pk_free(&pk);
  return ok;
}
