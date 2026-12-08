#include <Arduino.h>
#include <Wire.h>
#include <WiFi.h>
#include <WebServer.h>
#include <PubSubClient.h>
#include <Adafruit_MPU6050.h>
#include <Adafruit_Sensor.h>
#include <Adafruit_NeoPixel.h>
#include <ArduinoJson.h>
#include "config.h"

#ifndef WEB_SERVER_PORT
#define WEB_SERVER_PORT 80
#endif

enum VehicleAlertLevel {
    ALERT_NORMAL = 0, // Xanh la
    ALERT_SHAKE  = 1, // Vang
    ALERT_DANGER = 2  // Do
};

WiFiClient espClient;
PubSubClient mqttClient(espClient);
WebServer webServer(WEB_SERVER_PORT);
Adafruit_MPU6050 mpu;
Adafruit_NeoPixel strip(NEOPIXEL_COUNT, LED_PIN, NEO_GRB + NEO_KHZ800);

bool ledState = false;
bool lastMotionState = false;
unsigned long lastPublishTime = 0;
unsigned long lastReconnectAttempt = 0;
unsigned long lastSensorSampleTime = 0;

float lastAx = 0.0f, lastAy = 0.0f, lastAz = 9.81f;
float lastGx = 0.0f, lastGy = 0.0f, lastGz = 0.0f;
float lastAccelMag = 9.81f, lastGyroMag = 0.0f;
bool lastIsMoving = false;
char lastAiLabel[24] = "N/A";
float lastAiConfidence = 0.0f;
float lastAiScore = 0.0f;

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
    if (!mqttClient.connected()) {
        return;
    }
    JsonDocument res;
    res["device_id"] = DEVICE_ID;
    res["led_on"] = ledState;
    res["alert_level"] = alertLevelName(currentAlertLevel);
    char out[160];
    serializeJson(res, out, sizeof(out));
    mqttClient.publish(TOPIC_LED_STATUS, out);
    Serial.printf("[PUB] %s -> %s\n", TOPIC_LED_STATUS, out);
}

void setRemoteLed(bool state, const char* source) {
    ledState = state;
    digitalWrite(REMOTE_LED_PIN, ledState ? HIGH : LOW);
    Serial.printf("[%s] Trang thai LED moi (GPIO %d): %s\n",
                  source, REMOTE_LED_PIN, ledState ? "BAT" : "TAT");
    publishLedStatus();
}

const char INDEX_HTML[] PROGMEM = R"rawliteral(
<!DOCTYPE html>
<html lang="vi">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width,initial-scale=1">
  <title>CarCloud · CAR01-MOTION WebServer (T07)</title>
  <style>
    :root{color-scheme:dark;--bg:#0d1522;--card:#152236;--border:#243652;--text:#e8f0ff;--muted:#9ab0d1;--ok:#1f8f4e;--warn:#b7791f;--bad:#c53030;--btn:#2563eb}
    *{box-sizing:border-box;font-family:system-ui,-apple-system,Segoe UI,Roboto,sans-serif}
    body{margin:0;padding:18px;background:var(--bg);color:var(--text)}
    .wrap{max-width:880px;margin:0 auto}
    .hdr{background:#142a45;border:1px solid var(--border);border-radius:12px;padding:16px 20px;margin-bottom:14px}
    .hdr h1{margin:0;font-size:1.4rem}
    .hdr p{margin:6px 0 0;color:var(--muted);font-size:.9rem}
    .grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:12px}
    .card{background:var(--card);border:1px solid var(--border);border-radius:12px;padding:16px}
    .card h2{margin:0 0 10px;font-size:1.05rem;color:#cfe0ff}
    .badge{display:inline-block;padding:4px 10px;border-radius:999px;font-weight:600;font-size:.85rem;background:var(--ok)}
    .badge.warn{background:var(--warn)}.badge.bad{background:var(--bad)}
    .kv{display:grid;grid-template-columns:1fr auto;gap:6px 12px;font-size:.94rem}
    .kv span:nth-child(odd){color:var(--muted)}
    .btns{display:flex;gap:8px;flex-wrap:wrap;margin-top:12px}
    button{flex:1;min-width:92px;padding:10px 12px;border:0;border-radius:8px;font-weight:600;cursor:pointer;color:#fff;background:var(--btn)}
    button.off{background:#475569}button.tog{background:#0f766e}
    .foot{margin-top:10px;color:var(--muted);font-size:.82rem}
  </style>
</head>
<body>
<div class="wrap">
  <div class="hdr">
    <h1>CAR01-MOTION · Device WebServer (T07)</h1>
    <p id="meta">Đang tải thông tin thiết bị ESP32-S3...</p>
  </div>
  <div class="grid">
    <div class="card">
      <h2>Trạng thái & Cảnh báo</h2>
      <div style="margin-bottom:10px"><span id="alertBadge" class="badge">GREEN_NORMAL</span></div>
      <div class="kv">
        <span>Chuyển động</span><b id="moving">—</b>
        <span>Nhãn AI (T09)</span><b id="aiLabel">—</b>
        <span>Độ tin cậy / Dị thường</span><b id="aiMeta">—</b>
        <span>Broker MQTT</span><b id="mqttState">—</b>
      </div>
    </div>
    <div class="card">
      <h2>Điều khiển LED ngoài (GPIO 47)</h2>
      <div class="kv">
        <span>Trạng thái LED</span><b id="ledState">—</b>
        <span>Nguồn điều khiển</span><span>ESP32-S3 HTTP Local</span>
      </div>
      <div class="btns">
        <button onclick="setLed('on')">Bật LED</button>
        <button class="off" onclick="setLed('off')">Tắt LED</button>
        <button class="tog" onclick="setLed('toggle')">Đảo trạng thái</button>
      </div>
      <div class="foot" id="ledMsg">Sẵn sàng nhận lệnh trực tiếp từ trình duyệt (không cần Internet/Broker).</div>
    </div>
    <div class="card">
      <h2>Gia tốc kế MPU6050 (m/s²)</h2>
      <div class="kv">
        <span>ax</span><b id="ax">0.00</b>
        <span>ay</span><b id="ay">0.00</b>
        <span>az</span><b id="az">9.81</b>
        <span>|A| tổng hợp</span><b id="amag">9.81</b>
      </div>
    </div>
    <div class="card">
      <h2>Con quay hồi chuyển (rad/s)</h2>
      <div class="kv">
        <span>gx</span><b id="gx">0.00</b>
        <span>gy</span><b id="gy">0.00</b>
        <span>gz</span><b id="gz">0.00</b>
        <span>|G| tổng hợp</span><b id="gmag">0.00</b>
      </div>
    </div>
  </div>
</div>
<script>
async function refresh(){
  try{
    const r = await fetch('/api/status');
    const d = await r.json();
    document.getElementById('meta').textContent =
      `IP: ${d.ip} | WiFi RSSI: ${d.rssi} dBm | FW: v${d.fw_version} | Uptime: ${d.uptime_s}s`;
    const b = document.getElementById('alertBadge');
    b.textContent = d.alert_level;
    b.className = 'badge' + (d.alert_level==='RED_ALERT'?' bad':(d.alert_level==='YELLOW_SHAKE'?' warn':''));
    document.getElementById('moving').textContent = d.motion_event ? 'Đang rung lắc' : 'Yên tĩnh';
    document.getElementById('aiLabel').textContent = d.ai_label;
    document.getElementById('aiMeta').textContent = `${(d.ai_confidence*100).toFixed(1)}% / ${d.ai_score.toFixed(2)}`;
    document.getElementById('mqttState').textContent = d.mqtt_connected ? 'Đã kết nối' : 'Độc lập (Offline MQTT)';
    document.getElementById('ledState').textContent = d.led_on ? 'ĐANG BẬT (ON)' : 'ĐANG TẮT (OFF)';
    document.getElementById('ax').textContent = d.ax.toFixed(2);
    document.getElementById('ay').textContent = d.ay.toFixed(2);
    document.getElementById('az').textContent = d.az.toFixed(2);
    document.getElementById('amag').textContent = d.a_mag.toFixed(2);
    document.getElementById('gx').textContent = d.gx.toFixed(2);
    document.getElementById('gy').textContent = d.gy.toFixed(2);
    document.getElementById('gz').textContent = d.gz.toFixed(2);
    document.getElementById('gmag').textContent = d.g_mag.toFixed(2);
  }catch(e){}
}
async function setLed(state){
  try{
    const r = await fetch('/api/led?state='+encodeURIComponent(state), {method:'POST'});
    const d = await r.json();
    document.getElementById('ledMsg').textContent =
      'Đã thực thi trực tiếp trên ESP32-S3: LED ' + (d.led_on ? 'BẬT' : 'TẮT');
    refresh();
  }catch(e){
    document.getElementById('ledMsg').textContent = 'Lỗi gửi lệnh tới ESP32-S3.';
  }
}
refresh();
setInterval(refresh, 1500);
</script>
</body>
</html>
)rawliteral";

void handleWebRoot() {
    webServer.send_P(200, "text/html; charset=utf-8", INDEX_HTML);
}

void handleApiStatus() {
    JsonDocument doc;
    doc["device_id"]      = DEVICE_ID;
    doc["fw_version"]     = FW_VERSION;
    doc["ip"]             = WiFi.localIP().toString();
    doc["rssi"]           = WiFi.RSSI();
    doc["uptime_s"]       = millis() / 1000UL;
    doc["mqtt_connected"] = mqttClient.connected();
    doc["ax"]             = round(lastAx * 100.0f) / 100.0f;
    doc["ay"]             = round(lastAy * 100.0f) / 100.0f;
    doc["az"]             = round(lastAz * 100.0f) / 100.0f;
    doc["gx"]             = round(lastGx * 100.0f) / 100.0f;
    doc["gy"]             = round(lastGy * 100.0f) / 100.0f;
    doc["gz"]             = round(lastGz * 100.0f) / 100.0f;
    doc["a_mag"]          = round(lastAccelMag * 100.0f) / 100.0f;
    doc["g_mag"]          = round(lastGyroMag * 100.0f) / 100.0f;
    doc["motion_event"]   = lastIsMoving;
    doc["led_on"]         = ledState;
    doc["alert_level"]    = alertLevelName(currentAlertLevel);
    doc["ai_label"]       = lastAiLabel;
    doc["ai_confidence"]  = lastAiConfidence;
    doc["ai_score"]       = lastAiScore;

    String out;
    serializeJson(doc, out);
    webServer.send(200, "application/json", out);
}

void handleApiLed() {
    String arg = webServer.hasArg("state") ? webServer.arg("state") : "";
    arg.toLowerCase();

    bool nextState = ledState;
    if (arg == "on" || arg == "true" || arg == "1") {
        nextState = true;
    } else if (arg == "off" || arg == "false" || arg == "0") {
        nextState = false;
    } else if (arg == "toggle" || arg.length() == 0) {
        nextState = !ledState;
    } else {
        webServer.send(400, "application/json", "{\"error\":\"Invalid state\"}");
        return;
    }

    setRemoteLed(nextState, "WEB");

    JsonDocument doc;
    doc["device_id"] = DEVICE_ID;
    doc["led_on"]    = ledState;
    doc["source"]    = "local_webserver";
    String out;
    serializeJson(doc, out);
    webServer.send(200, "application/json", out);
}

void setupWebServer() {
    webServer.on("/", HTTP_GET, handleWebRoot);
    webServer.on("/api/status", HTTP_GET, handleApiStatus);
    webServer.on("/api/led", HTTP_POST, handleApiLed);
    webServer.on("/api/led", HTTP_GET, handleApiLed);
    webServer.onNotFound([]() {
        webServer.send(404, "application/json", "{\"error\":\"Not found\"}");
    });
    webServer.begin();
    Serial.printf("[WEB] Device WebServer (T07) san sang tai http://%s/\n",
                  WiFi.localIP().toString().c_str());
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
            setRemoteLed(doc["state"].as<bool>(), "LED");
        }
    } else if (strcmp(topic, TOPIC_AI_RESULT) == 0) {
        JsonDocument doc;
        DeserializationError err = deserializeJson(doc, msg);
        if (!err && doc["label"].is<const char*>()) {
            const char* label = doc["label"].as<const char*>();
            strncpy(lastAiLabel, label, sizeof(lastAiLabel) - 1);
            lastAiLabel[sizeof(lastAiLabel) - 1] = '\0';
            lastAiConfidence = doc["confidence"] | 0.0f;
            lastAiScore = doc["anomaly_score"] | 0.0f;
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
                    bool nextLedState = ledState;
                    if (doc["params"].is<bool>()) {
                        nextLedState = doc["params"].as<bool>();
                        updated = true;
                    } else if (doc["params"].is<JsonObject>() && doc["params"]["state"].is<bool>()) {
                        nextLedState = doc["params"]["state"].as<bool>();
                        updated = true;
                    } else if (doc["params"].is<JsonObject>() && doc["params"]["on"].is<bool>()) {
                        nextLedState = doc["params"]["on"].as<bool>();
                        updated = true;
                    } else if (doc["state"].is<bool>()) {
                        nextLedState = doc["state"].as<bool>();
                        updated = true;
                    }

                    strncpy(lastRpcRequestId, requestId, sizeof(lastRpcRequestId) - 1);
                    lastRpcRequestId[sizeof(lastRpcRequestId) - 1] = '\0';

                    if (updated) {
                        setRemoteLed(nextLedState, "RPC");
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
    setupWebServer();

    mqttClient.setServer(MQTT_SERVER, MQTT_PORT);
    mqttClient.setCallback(mqttCallback);
    mqttClient.setBufferSize(512);
}

void loop() {
    if (WiFi.status() != WL_CONNECTED) {
        setupWiFi();
    }

    webServer.handleClient();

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

    unsigned long now = millis();
    updateStatusLed(now);

    if (now - lastSensorSampleTime >= 50UL) {
        lastSensorSampleTime = now;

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

        lastAx = a.acceleration.x;
        lastAy = a.acceleration.y;
        lastAz = a.acceleration.z;
        lastGx = g.gyro.x;
        lastGy = g.gyro.y;
        lastGz = g.gyro.z;
        lastAccelMag = accelMag;
        lastGyroMag = gyroMag;
        lastIsMoving = isMoving;

        VehicleAlertLevel localLevel = ALERT_NORMAL;
        if (accelMag > 16.0f) {
            localLevel = ALERT_DANGER;
        } else if (accelMag > 12.0f || accelMag < 7.5f || gyroMag > 1.8f || isMoving) {
            localLevel = ALERT_SHAKE;
        }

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
    }

    delay(2);
}
