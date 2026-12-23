#include <WiFi.h>
#include <WiFiClientSecure.h>
#include <MQTT.h>
#include <ArduinoJson.h>
#include <DHT.h>
#include <time.h>
#include "mbedtls/md.h"
#include "secrets.h"

const char* CHAMBER_ID = "CH-04";
const int DHT_PIN = 15;
const int DOOR_PIN = 32;   
const int MAINS_PIN = 33;   
const int RELAY_PIN = 26;

const unsigned long PUBLISH_EVERY_MS = 3000;
const unsigned long UNLOCK_FOR_MS = 10000;

WiFiClientSecure net;
MQTTClient mqtt(768);
DHT dht(DHT_PIN, DHT22);

String base = String("frostpay/") + CHAMBER_ID;
uint32_t epoch;       
String prevHash = "0000000000000000000000000000000000000000000000000000000000000000";
String pending;       
String pendingHash;
String ackToSend;
uint32_t seq = 1;
unsigned long lastPublish = 0;
unsigned long unlockedAt = 0;

String toHex(const uint8_t* bytes, size_t len) {
  String out;
  char pair[3];
  for (size_t i = 0; i < len; i++) {
    snprintf(pair, sizeof(pair), "%02x", bytes[i]);
    out += pair;
  }
  return out;
}

String sha256(const String& input) {
  uint8_t digest[32];
  mbedtls_md(mbedtls_md_info_from_type(MBEDTLS_MD_SHA256),
             (const uint8_t*)input.c_str(), input.length(), digest);
  return toHex(digest, 32);
}

String sign(const String& input) {
  const mbedtls_md_info_t* info = mbedtls_md_info_from_type(MBEDTLS_MD_SHA256);
  uint8_t kBlock[64] = {0};
  size_t keyLen = strlen(DEVICE_KEY);
  if (keyLen > 64) {
    mbedtls_md(info, (const uint8_t*)DEVICE_KEY, keyLen, kBlock);
  } else {
    memcpy(kBlock, DEVICE_KEY, keyLen);
  }

  uint8_t ipad[64], opad[64];
  for (int i = 0; i < 64; i++) {
    ipad[i] = kBlock[i] ^ 0x36;
    opad[i] = kBlock[i] ^ 0x5c;
  }

  size_t msgLen = input.length();
  uint8_t* innerBuf = new uint8_t[64 + msgLen];
  memcpy(innerBuf, ipad, 64);
  memcpy(innerBuf + 64, input.c_str(), msgLen);

  uint8_t innerHash[32];
  mbedtls_md(info, innerBuf, 64 + msgLen, innerHash);
  delete[] innerBuf;

  uint8_t outerBuf[96];
  memcpy(outerBuf, opad, 64);
  memcpy(outerBuf + 64, innerHash, 32);

  uint8_t mac[32];
  mbedtls_md(info, outerBuf, 96, mac);
  return toHex(mac, 32);
}

void onMessage(String& topic, String& payload) {
  JsonDocument cmd;
  if (deserializeJson(cmd, payload) || cmd["action"] != "UNLOCK") return;

  uint32_t ts = cmd["ts"] | 0;
  String cmdId = String((const char*)(cmd["cmd_id"] | ""));
  String message = String("UNLOCK|") + CHAMBER_ID + "|" + cmdId + "|" + ts;  // must match send_unlock() in mqtt_worker.py
  bool sigOk = (sign(message) == String(cmd["sig"] | ""));
  long age = (long)time(nullptr) - (long)ts;
  if (!sigOk || labs(age) > 60) {
    Serial.printf("Rejected unlock (sigOk=%d, dev_ts=%lu, cmd_ts=%lu, age=%ld)\n",
                  sigOk, (unsigned long)time(nullptr), (unsigned long)ts, age);
    return;
  }

  digitalWrite(RELAY_PIN, HIGH);
  unlockedAt = millis();

  JsonDocument ack;
  ack["cmd_id"] = cmd["cmd_id"] | "";
  ack["status"] = "UNLOCKED";
  ackToSend = "";
  serializeJson(ack, ackToSend);
}

void connectMqtt() {
  String statusTopic = base + "/status";
  String clientId = String("fp-device-") + epoch;
  mqtt.setWill(statusTopic.c_str(), "offline", true, 1);

  while (!mqtt.connect(clientId.c_str(), MQTT_USER, MQTT_PASS)) {
    Serial.printf("MQTT failed, error %d\n", mqtt.lastError());
    delay(2000);
  }
  mqtt.publish(statusTopic, "online", true, 1);
  mqtt.subscribe(base + "/command", 1);
  Serial.println("MQTT connected");
}

bool buildReading() {
  float t = dht.readTemperature();
  float h = dht.readHumidity();
  if (isnan(t) || isnan(h)) return false;

  String temp = String(t, 1);
  String humidity = String(h, 1);
  int doorOpen = digitalRead(DOOR_PIN) == HIGH;
  int mainsOk = digitalRead(MAINS_PIN) == HIGH;
  uint32_t ts = time(nullptr);

  String preimage = String(CHAMBER_ID) + "|" + epoch + "|" + seq + "|" + ts + "|" +
                    temp + "|" + humidity + "|" + doorOpen + "|" + mainsOk + "|" + prevHash;
  pendingHash = sha256(preimage);

  JsonDocument doc;
  doc["epoch"] = epoch;
  doc["seq"] = seq;
  doc["ts"] = ts;
  doc["temp"] = temp;
  doc["humidity"] = humidity;
  doc["door_open"] = doorOpen;
  doc["mains_ok"] = mainsOk;
  doc["prev_hash"] = prevHash;
  doc["hash"] = pendingHash;
  doc["sig"] = sign(pendingHash);
  pending = "";
  serializeJson(doc, pending);
  return true;
}

void setup() {
  Serial.begin(115200);
  pinMode(DOOR_PIN, INPUT);
  pinMode(MAINS_PIN, INPUT);
  pinMode(RELAY_PIN, OUTPUT);
  dht.begin();

  WiFi.begin("Wokwi-GUEST", "", 6);
  while (WiFi.status() != WL_CONNECTED) delay(250);

  configTime(0, 0, "pool.ntp.org", "time.google.com");
  while (time(nullptr) < 1700000000) delay(250);

  epoch = time(nullptr);
  Serial.println(String("Epoch ") + epoch);

  net.setCACert(CA_CERT);
  mqtt.begin(MQTT_HOST, 8883, net);
  mqtt.onMessage(onMessage);
  connectMqtt();
}

void loop() {
  mqtt.loop();
  delay(10);
  if (!mqtt.connected()) connectMqtt();

  if (ackToSend.length() && mqtt.publish(base + "/ack", ackToSend, false, 1)) {
    ackToSend = "";
  }
  if (unlockedAt && millis() - unlockedAt > UNLOCK_FOR_MS) {
    digitalWrite(RELAY_PIN, LOW);
    unlockedAt = 0;
  }

  if (millis() - lastPublish < PUBLISH_EVERY_MS) return;
  lastPublish = millis();

  if (!pending.length() && !buildReading()) return;

  if (mqtt.publish(base + "/telemetry", pending, false, 1)) {
    Serial.println(pending);
    prevHash = pendingHash;
    seq++;
    pending = "";
  }
}
