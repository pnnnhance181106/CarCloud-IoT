#include <Arduino.h>
#include <Wire.h>
#include <WiFi.h>
#include <PubSubClient.h>
#include <Adafruit_MPU6050.h>
#include <Adafruit_Sensor.h>
#include <ArduinoJson.h>
#include "config.h"

WiFiClient espClient;
PubSubClient mqttClient(espClient);
Adafruit_MPU6050 mpu;

bool ledState = false;
bool lastMotionState = false;
unsigned long lastPublishTime = 0;
unsigned long lastReconnectAttempt = 0;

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

bool reconnectMQTT() {
    Serial.print("[MQTT] Dang ket noi toi Mosquitto... ");
    // Dùng DEVICE_ID làm Client ID để tránh đụng độ trên broker
    if (mqttClient.connect(DEVICE_ID, MQTT_USER, MQTT_PASSWORD)) {
        Serial.println("Thanh cong!");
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
    doc["fw_version"]   = FW_VERSION;

    char payload[384];
    size_t len = serializeJson(doc, payload, sizeof(payload));

    if (mqttClient.publish(TOPIC_TELEMETRY, payload, len)) {
        Serial.printf("[PUB] %s -> %s\n", TOPIC_TELEMETRY, payload);
    } else {
        Serial.println("[ERR] Gui ban tin MQTT that bai!");
    }
}

void setup() {
    Serial.begin(115200);
    delay(1000);

    pinMode(LED_PIN, OUTPUT);
    digitalWrite(LED_PIN, LOW);

    // Khởi tạo bus I2C theo chân đã cấu hình
    Wire.begin(I2C_SDA_PIN, I2C_SCL_PIN);

    if (!mpu.begin(0x68, &Wire)) {
        Serial.println("[ERR] Khong tim thay MPU6050! Kiem tra day SDA/SCL va dia chi 0x68/0x69.");
        while (true) {
            delay(1000);
        }
    }
    Serial.println("[MPU6050] Khoi tao thanh cong.");

    // Cấu hình dải đo phù hợp cho mô hình giám sát rung động trên bàn
    mpu.setAccelerometerRange(MPU6050_RANGE_4_G);
    mpu.setGyroRange(MPU6050_RANGE_500_DEG);
    mpu.setFilterBandwidth(MPU6050_BAND_21_HZ);

    setupWiFi();

    mqttClient.setServer(MQTT_SERVER, MQTT_PORT);
    // Tăng kích thước buffer (mặc định 256 byte dễ bị tràn với gói JSON dài)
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

    // Tính độ lớn vector gia tốc tổng hợp; khi đứng yên giá trị xấp xỉ 9.81 m/s^2
    float accelMag = sqrt(
        a.acceleration.x * a.acceleration.x +
        a.acceleration.y * a.acceleration.y +
        a.acceleration.z * a.acceleration.z
    );
    bool isMoving = fabs(accelMag - 9.81f) > MOTION_THRESHOLD_MS2;

    unsigned long now = millis();
    // Gửi định kỳ mỗi 5 giây HOẶC gửi ngay lập tức khi mới phát hiện rung/nghiêng
    bool triggerImmediate = (isMoving && !lastMotionState);
    if (mqttClient.connected() && (triggerImmediate || (now - lastPublishTime >= TELEMETRY_INTERVAL_MS))) {
        lastPublishTime = now;
        publishMotionTelemetry(a, g, isMoving);
    }

    lastMotionState = isMoving;
    delay(50);
}