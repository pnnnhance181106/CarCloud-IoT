#include <Arduino.h>
#include <Wire.h>
#include <WiFi.h>
#include <PubSubClient.h>
#include <Adafruit_MPU6050.h>
#include <Adafruit_Sensor.h>
#include <Adafruit_NeoPixel.h>
#include <ArduinoJson.h>
#include "config.h"

enum VehicleAlertLevel {
    ALERT_NORMAL = 0, // Xanh la
    ALERT_SHAKE  = 1, // Vang
    ALERT_DANGER = 2  // Do
};

WiFiClient espClient;
PubSubClient mqttClient(espClient);
Adafruit_MPU6050 mpu;
Adafruit_NeoPixel strip(NEOPIXEL_COUNT, LED_PIN, NEO_GRB + NEO_KHZ800);

bool ledState = false;
bool lastMotionState = false;
unsigned long lastPublishTime = 0;
unsigned long lastReconnectAttempt = 0;

VehicleAlertLevel aiAlertLevel = ALERT_NORMAL;
VehicleAlertLevel currentAlertLevel = ALERT_NORMAL;
unsigned long lastAiMessageTime = 0;
unsigned long alertHoldUntil = 0;
unsigned long statusLedDipUntil = 0;

VehicleAlertLevel lastRenderedLevel = ALERT_NORMAL;
bool hasRenderedOnce = false;
char lastRpcRequestId[32] = "";

void updateStatusLed(unsigned long now) {
    bool connected = (WiFi.status() == WL_CONNECTED) && mqttClient.connected();
    if (!connected) {
        digitalWrite(STATUS_LED_PIN, LOW);
        return;
    }
    digitalWrite(STATUS_LED_PIN, (now < statusLedDipUntil) ? LOW : HIGH);
}

const char* alertLevelName(VehicleAlertLevel level) {
    switch (level) {
        case ALERT_DANGER: return "RED_ALERT";
        case ALERT_SHAKE:  return "YELLOW_SHAKE";
        case ALERT_NORMAL:
        default:           return "GREEN_NORMAL";
    }
}

VehicleAlertLevel alertLevelFromLabel(const char* label) {
    if (!label) return ALERT_NORMAL;
    if (strcmp(label, "NORMAL") == 0) return ALERT_NORMAL;
    if (strcmp(label, "WARNING_SHAKE") == 0) return ALERT_SHAKE;
    return ALERT_DANGER; // ACCIDENT_IMPACT hoac cac canh bao khac
}

void renderNeoPixel(bool force = false) {
    if (!force && hasRenderedOnce && lastRenderedLevel == currentAlertLevel) {
        return;
    }

    uint32_t color = strip.Color(0, 255, 0); // Xanh la: binh thuong
    if (currentAlertLevel == ALERT_SHAKE) {
        color = strip.Color(255, 180, 0);    // Vang: rung lac
    } else if (currentAlertLevel == ALERT_DANGER) {
        color = strip.Color(255, 0, 0);      // Do: canh bao / va cham
    }
    strip.fill(color, 0, NEOPIXEL_COUNT);
    strip.show();

    lastRenderedLevel = currentAlertLevel;
    hasRenderedOnce = true;

    Serial.printf("[NEO] Mau=%s\n", alertLevelName(currentAlertLevel));
}

void updateAlertState(VehicleAlertLevel nextLevel, unsigned long now) {
    if (nextLevel >= currentAlertLevel) {
        currentAlertLevel = nextLevel;
        if (nextLevel == ALERT_DANGER) {
            alertHoldUntil = now + 2500UL;
        } else if (nextLevel == ALERT_SHAKE) {
            unsigned long shakeHold = now + 1500UL;
            if (shakeHold > alertHoldUntil) {
                alertHoldUntil = shakeHold;
            }
        }
    } else if (now >= alertHoldUntil) {
        currentAlertLevel = nextLevel;
    }

    renderNeoPixel();
}

void setupWiFi() {
    WiFi.mode(WIFI_STA);
    WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
    Serial.print("[WiFi] Dang ket noi");
    while (WiFi.status() != WL_CONNECTED) {
        delay(500);
        Serial.print(".");
    }
    Serial.printf("\n[WiFi] Da ket noi! IP: %s\n", WiFi.localIP().toString().c_str());
}

void publishLedStatus() {
    JsonDocument res;
    res["device_id"] = DEVICE_ID;
    res["led_on"] = ledState;
    res["alert_level"] = alertLevelName(currentAlertLevel);
    char out[160];
    serializeJson(res, out, sizeof(out));
    mqttClient.publish(TOPIC_LED_STATUS, out);
    Serial.printf("[PUB] %s -> %s\n", TOPIC_LED_STATUS, out);
}

void mqttCallback(char* topic, byte* payload, unsigned int length) {
    char msg[length + 1];
    memcpy(msg, payload, length);
    msg[length] = '\0';
    Serial.printf("[CMD] Nhan tu %s: %s\n", topic, msg);

    if (strcmp(topic, TOPIC_LED_CONTROL) == 0) {
        JsonDocument doc;
        DeserializationError err = deserializeJson(doc, msg);
        if (!err && !doc["state"].isNull()) {
            ledState = doc["state"].as<bool>();
            digitalWrite(REMOTE_LED_PIN, ledState ? HIGH : LOW);
            Serial.printf("[LED] Trang thai moi (GPIO %d): %s\n", REMOTE_LED_PIN, ledState ? "BAT" : "TAT");
            publishLedStatus();
        }
    } else if (strcmp(topic, TOPIC_AI_RESULT) == 0) {
        JsonDocument doc;
        DeserializationError err = deserializeJson(doc, msg);
        if (!err && doc["label"].is<const char*>()) {
            const char* label = doc["label"].as<const char*>();
            aiAlertLevel = alertLevelFromLabel(label);
            lastAiMessageTime = millis();
            updateAlertState(aiAlertLevel, lastAiMessageTime);
        }
    } else {
        const char* rpcPrefix = "carcloud/" DEVICE_ID "/rpc/request/";
        size_t prefixLen = strlen(rpcPrefix);
        if (strncmp(topic, rpcPrefix, prefixLen) == 0) {
            // Copy requestId truoc khi goi mqttClient.publish(), vi PubSubClient dung chung 1 buffer
            char requestId[32];
            strncpy(requestId, topic + prefixLen, sizeof(requestId) - 1);
            requestId[sizeof(requestId) - 1] = '\0';
            if (requestId[0] == '\0') {
                return;
            }

            JsonDocument doc;
            DeserializationError err = deserializeJson(doc, msg);
            if (!err) {
                const char* method = doc["method"] | "";
                bool isGet = (strncmp(method, "get", 3) == 0);
                bool isDuplicate = (!isGet && strcmp(requestId, lastRpcRequestId) == 0);

                if (!isGet && !isDuplicate) {
                    bool updated = false;
                    if (doc["params"].is<bool>()) {
                        ledState = doc["params"].as<bool>();
                        updated = true;
                    } else if (doc["params"].is<JsonObject>() && doc["params"]["state"].is<bool>()) {
                        ledState = doc["params"]["state"].as<bool>();
                        updated = true;
                    } else if (doc["params"].is<JsonObject>() && doc["params"]["on"].is<bool>()) {
                        ledState = doc["params"]["on"].as<bool>();
                        updated = true;
                    } else if (doc["state"].is<bool>()) {
                        ledState = doc["state"].as<bool>();
                        updated = true;
                    }

                    strncpy(lastRpcRequestId, requestId, sizeof(lastRpcRequestId) - 1);
                    lastRpcRequestId[sizeof(lastRpcRequestId) - 1] = '\0';

                    if (updated) {
                        digitalWrite(REMOTE_LED_PIN, ledState ? HIGH : LOW);
                        Serial.printf("[RPC] CoreIoT -> LED (GPIO %d): %s\n",
                                      REMOTE_LED_PIN, ledState ? "BAT" : "TAT");
                        publishLedStatus();
                    }
                } else if (isDuplicate) {
                    Serial.printf("[RPC] Bo qua request trung lap ID=%s\n", requestId);
                }

                char respTopic[128];
                snprintf(respTopic, sizeof(respTopic), "%s/%s", TOPIC_RPC_RESP, requestId);
                if (isGet) {
                    const char* respVal = ledState ? "true" : "false";
                    mqttClient.publish(respTopic, respVal);
                    Serial.printf("[PUB] %s -> %s\n", respTopic, respVal);
                } else {
                    JsonDocument respDoc;
                    respDoc["led_on"] = ledState;
                    char respPayload[64];
                    serializeJson(respDoc, respPayload, sizeof(respPayload));
                    mqttClient.publish(respTopic, respPayload);
                    Serial.printf("[PUB] %s -> %s\n", respTopic, respPayload);
                }
            }
        }
    }
}

bool reconnectMQTT() {
    Serial.print("[MQTT] Dang ket noi toi Mosquitto... ");
    // Dung DEVICE_ID lam Client ID
    if (mqttClient.connect(DEVICE_ID, MQTT_USER, MQTT_PASSWORD)) {
        Serial.println("Thanh cong!");
        mqttClient.subscribe(TOPIC_LED_CONTROL);
        Serial.printf("[SUB] Da dang ky topic: %s\n", TOPIC_LED_CONTROL);
        mqttClient.subscribe(TOPIC_AI_RESULT);
        Serial.printf("[SUB] Da dang ky topic: %s\n", TOPIC_AI_RESULT);
        mqttClient.subscribe(TOPIC_RPC_REQ, 1);
        Serial.printf("[SUB] Da dang ky topic (QoS 1): %s\n", TOPIC_RPC_REQ);
        publishLedStatus();
        return true;
    }
    Serial.printf("That bai (rc=%d)\n", mqttClient.state());
    return false;
}

void publishMotionTelemetry(const sensors_event_t &a, const sensors_event_t &g, bool motionEvent) {
    JsonDocument doc;
    doc["device_id"]    = DEVICE_ID;
    doc["ax"]           = round(a.acceleration.x * 100.0) / 100.0;
    doc["ay"]           = round(a.acceleration.y * 100.0) / 100.0;
    doc["az"]           = round(a.acceleration.z * 100.0) / 100.0;
    doc["gx"]           = round(g.gyro.x * 100.0) / 100.0;
    doc["gy"]           = round(g.gyro.y * 100.0) / 100.0;
    doc["gz"]           = round(g.gyro.z * 100.0) / 100.0;
    doc["motion_event"] = motionEvent;
    doc["led_on"]       = ledState;
    doc["alert_level"]  = alertLevelName(currentAlertLevel);
    doc["fw_version"]   = FW_VERSION;

    char payload[384];
    size_t len = serializeJson(doc, payload, sizeof(payload));

    if (mqttClient.publish(TOPIC_TELEMETRY, payload, len)) {
        Serial.printf("[PUB] %s -> %s\n", TOPIC_TELEMETRY, payload);
        statusLedDipUntil = millis() + 80UL;
        updateStatusLed(millis());
    } else {
        Serial.println("[ERR] Gui ban tin MQTT that bai!");
    }
}

void setup() {
    Serial.begin(115200);
    delay(1000);

    pinMode(STATUS_LED_PIN, OUTPUT);
    digitalWrite(STATUS_LED_PIN, LOW);

    pinMode(REMOTE_LED_PIN, OUTPUT);
    digitalWrite(REMOTE_LED_PIN, ledState ? HIGH : LOW);

    strip.begin();
    strip.setBrightness(NEOPIXEL_BRIGHTNESS);
    renderNeoPixel(true);

    // Khoi tao bus I2C
    Wire.begin(I2C_SDA_PIN, I2C_SCL_PIN);

    if (!mpu.begin(0x68, &Wire)) {
        Serial.println("[ERR] Khong tim thay MPU6050! Kiem tra day SDA/SCL va dia chi 0x68/0x69.");
        currentAlertLevel = ALERT_DANGER;
        renderNeoPixel(true);
        while (true) {
            delay(1000);
        }
    }
    Serial.println("[MPU6050] Khoi tao thanh cong.");

    // Cau hinh dai do
    mpu.setAccelerometerRange(MPU6050_RANGE_4_G);
    mpu.setGyroRange(MPU6050_RANGE_500_DEG);
    mpu.setFilterBandwidth(MPU6050_BAND_21_HZ);

    setupWiFi();

    mqttClient.setServer(MQTT_SERVER, MQTT_PORT);
    mqttClient.setCallback(mqttCallback);
    mqttClient.setBufferSize(512);
}

void loop() {
    if (WiFi.status() != WL_CONNECTED) {
        setupWiFi();
    }

    if (!mqttClient.connected()) {
        unsigned long now = millis();
        if (now - lastReconnectAttempt > 5000) {
            lastReconnectAttempt = now;
            if (reconnectMQTT()) {
                lastReconnectAttempt = 0;
            }
        }
    } else {
        mqttClient.loop();
    }

    sensors_event_t a, g, temp;
    mpu.getEvent(&a, &g, &temp);

    // Tinh do lon vector gia toc va van toc goc tong hop
    float accelMag = sqrt(
        a.acceleration.x * a.acceleration.x +
        a.acceleration.y * a.acceleration.y +
        a.acceleration.z * a.acceleration.z
    );
    float gyroMag = sqrt(
        g.gyro.x * g.gyro.x +
        g.gyro.y * g.gyro.y +
        g.gyro.z * g.gyro.z
    );
    bool isMoving = fabs(accelMag - 9.81f) > MOTION_THRESHOLD_MS2;

    VehicleAlertLevel localLevel = ALERT_NORMAL;
    if (accelMag > 16.0f) {
        localLevel = ALERT_DANGER;
    } else if (accelMag > 12.0f || accelMag < 7.5f || gyroMag > 1.8f || isMoving) {
        localLevel = ALERT_SHAKE;
    }

    unsigned long now = millis();
    updateStatusLed(now);
    bool aiFresh = (lastAiMessageTime != 0) && (now - lastAiMessageTime < 5000UL);
    VehicleAlertLevel targetLevel = aiFresh
        ? (localLevel > aiAlertLevel ? localLevel : aiAlertLevel)
        : localLevel;
    updateAlertState(targetLevel, now);

    // Gui dinh ky moi 1 giay HOAC gui ngay khi co rung lac
    bool triggerImmediate = (isMoving && !lastMotionState);
    if (mqttClient.connected() && (triggerImmediate || (now - lastPublishTime >= TELEMETRY_INTERVAL_MS))) {
        lastPublishTime = now;
        publishMotionTelemetry(a, g, isMoving);
    }

    lastMotionState = isMoving;
    delay(50);
}
