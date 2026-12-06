#pragma once
#include <ArduinoJson.h>
#include <Preferences.h>
#include <mbedtls/x509_crt.h>

inline bool plainText(JsonVariantConst value, size_t lo, size_t hi) {
  if (!value.is<const char*>()) return false;
  JsonString s=value.as<JsonString>();
  if (s.size()<lo || s.size()>hi || strlen(s.c_str())!=s.size()) return false;
  for (const unsigned char* p=(const unsigned char*)s.c_str();*p;p++) if (*p<32 || *p==127) return false;
  return true;
}
inline bool validPSK(JsonVariantConst value) {
  if (!plainText(value,8,64)) return false;
  const char* p=value.as<const char*>();
  if (strlen(p)!=64) return true;
  for (;*p;p++) if (!isxdigit((unsigned char)*p)) return false;
  return true;
}
inline bool validServer(JsonVariantConst s) {
  if (!plainText(s,9,256)) return false;
  String url=s.as<String>();
  if (!url.startsWith("https://") || url.endsWith("/") || url.indexOf(' ')>=0 ||
      url.indexOf('@')>=0 || url.indexOf('?')>=0 || url.indexOf('#')>=0 || url.indexOf('\\')>=0) return false;
  int end=url.indexOf('/',8);
  String host=url.substring(8,end<0?url.length():end);
  return host.length()>0 && !host.startsWith(":");
}
inline int profileIndex(JsonArrayConst profiles,const String& ssid) {
  int index=0;
  for (JsonObjectConst profile:profiles) {
    if (profile["ssid"].as<String>()==ssid) return index;
    ++index;
  }
  return -1;
}
inline const char* validateConfig(const JsonDocument& c) {
  if (!validServer(c["url"])) return "Invalid HTTPS base URL";
  if (!plainText(c["token"],20,512)) return "Token must contain 20-512 bytes";
  JsonString ca=c["ca"].as<JsonString>();
  if (!ca || ca.size()>7000 || strlen(ca.c_str())!=ca.size() || strncmp(ca.c_str(),"-----BEGIN CERTIFICATE-----",27)) return "Invalid CA PEM";
  mbedtls_x509_crt chain;
  mbedtls_x509_crt_init(&chain);
  int rc=mbedtls_x509_crt_parse(&chain,(const unsigned char*)ca.c_str(),ca.size()+1);
  mbedtls_x509_crt_free(&chain);
  if (rc!=0) return "Cannot parse CA certificate";
  JsonArrayConst profiles=c["networks"].as<JsonArrayConst>();
  if (profiles.isNull() || profiles.size()>10) return "Maximum ten profiles";
  int index=0;
  for (JsonObjectConst p:profiles) {
    if (!plainText(p["ssid"],1,32) || !validPSK(p["password"])) return "Invalid SSID or PSK";
    if (profileIndex(profiles,p["ssid"].as<String>())!=index++) return "Duplicate SSID";
  }
  return nullptr;
}
