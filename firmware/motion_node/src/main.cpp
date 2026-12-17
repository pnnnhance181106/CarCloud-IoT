#include <Arduino.h>
#include <Wire.h>
#include <WiFi.h>
#include <WebServer.h>
#include <ESPmDNS.h>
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
WebServer webServer(WEB_SERVER_PORT);
Adafruit_MPU6050 mpu;
Adafruit_NeoPixel strip(NEOPIXEL_COUNT, LED_PIN, NEO_GRB + NEO_KHZ800);

bool ledState = false;
bool lastMotionState = false;
unsigned long lastPublishTime = 0;
unsigned long lastReconnectAttempt = 0;
unsigned long lastSensorSampleTime = 0;
const unsigned long SENSOR_SAMPLE_INTERVAL_MS = 50UL;

float latestAx = 0.0f;
float latestAy = 0.0f;
float latestAz = 9.81f;
float latestGx = 0.0f;
float latestGy = 0.0f;
float latestGz = 0.0f;
float latestAccelMag = 9.81f;
float latestGyroMag = 0.0f;
bool latestMotionEvent = false;
String latestAiLabel = "NONE";

VehicleAlertLevel aiAlertLevel = ALERT_NORMAL;
VehicleAlertLevel currentAlertLevel = ALERT_NORMAL;
unsigned long lastAiMessageTime = 0;
unsigned long alertHoldUntil = 0;
unsigned long statusLedDipUntil = 0;

VehicleAlertLevel lastRenderedLevel = ALERT_NORMAL;
bool hasRenderedOnce = false;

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

void setRemoteLedState(bool newState, const char* source) {
    ledState = newState;
    digitalWrite(REMOTE_LED_PIN, ledState ? HIGH : LOW);
    Serial.printf("[%s] LED (GPIO %d): %s\n", source, REMOTE_LED_PIN, ledState ? "BAT" : "TAT");
    publishLedStatus();
}

static const char INDEX_HTML[] PROGMEM = R"rawliteral(
<!DOCTYPE html>
<html lang="vi">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>CarCloud · CAR01-MOTION (T07)</title>
<style>
  :root{--bg:#0f172a;--card:#1e293b;--line:#334155;--text:#f8fafc;--muted:#94a3b8;--ok:#22c55e;--warn:#f59e0b;--danger:#ef4444;--accent:#38bdf8}
  *{box-sizing:border-box}
  body{margin:0;font-family:system-ui,-apple-system,Segoe UI,Roboto,sans-serif;background:var(--bg);color:var(--text);padding:16px}
  .wrap{max-width:780px;margin:0 auto;display:grid;gap:14px}
  .hdr{background:linear-gradient(135deg,#1e3a8a,#0f172a);border:1px solid var(--line);border-radius:14px;padding:18px 20px}
  .hdr h1{margin:0;font-size:1.35rem}
  .hdr p{margin:4px 0 0;color:#cbd5e1;font-size:.9rem}
  .badges{display:flex;flex-wrap:wrap;gap:8px;margin-top:12px}
  .badge{padding:4px 10px;border-radius:999px;font-size:.8rem;font-weight:600;background:#0f172a;border:1px solid var(--line)}
  .ok{color:#86efac;border-color:#166534;background:#052e16}
  .warn{color:#fde68a;border-color:#92400e;background:#451a03}
  .danger{color:#fecaca;border-color:#991b1b;background:#450a0a}
  .card{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:16px 18px}
  .card h2{margin:0 0 12px;font-size:1.02rem;color:#e2e8f0}
  .grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(130px,1fr));gap:10px}
  .metric{background:#0f172a;border:1px solid var(--line);border-radius:10px;padding:10px 12px}
  .metric .k{font-size:.78rem;color:var(--muted)}
  .metric .v{font-size:1.25rem;font-weight:700;margin-top:4px}
  .row{display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:12px}
  .btns{display:flex;gap:10px}
  button{border:0;border-radius:10px;padding:10px 18px;font-size:.95rem;font-weight:700;cursor:pointer;color:#fff}
  .btn-on{background:#16a34a}.btn-on:hover{background:#15803d}
  .btn-off{background:#dc2626}.btn-off:hover{background:#b91c1c}
  button:disabled{opacity:.5;cursor:not-allowed}
  .foot{font-size:.8rem;color:var(--muted);text-align:center}
</style>
</head>
<body>
<div class="wrap">
  <div class="hdr">
    <h1>CarCloud · WebServer ESP32-S3 (T07)</h1>
    <p id="sub">CAR01-MOTION · MPU6050 · Đang tải dữ liệu...</p>
    <div class="badges">
      <span id="bWifi" class="badge">Wi-Fi: --</span>
      <span id="bMqtt" class="badge">MQTT: --</span>
      <span id="bAlert" class="badge">Cảnh báo: --</span>
      <span id="bMotion" class="badge">Chuyển động: --</span>
    </div>
  </div>

  <div class="card">
    <h2>Điều khiển LED cục bộ (GPIO 47)</h2>
    <div class="row">
      <div>
        <div style="font-size:.85rem;color:var(--muted)">Trạng thái phần cứng hiện tại</div>
        <div id="ledTxt" style="font-size:1.25rem;font-weight:700;margin-top:4px">--</div>
      </div>
      <div class="btns">
        <button id="btnOn" class="btn-on" onclick="setLed(true)">Bật LED</button>
        <button id="btnOff" class="btn-off" onclick="setLed(false)">Tắt LED</button>
      </div>
    </div>
    <div id="ledMsg" style="margin-top:8px;font-size:.82rem;color:var(--muted)">Tự đồng bộ trạng thái về MQTT/CoreIOT khi broker trực tuyến.</div>
  </div>

  <div class="card">
    <h2>Gia tốc kế MPU6050 (m/s²)</h2>
    <div class="grid">
      <div class="metric"><div class="k">AX</div><div class="v" id="ax">--</div></div>
      <div class="metric"><div class="k">AY</div><div class="v" id="ay">--</div></div>
      <div class="metric"><div class="k">AZ</div><div class="v" id="az">--</div></div>
      <div class="metric"><div class="k">Tổng |A|</div><div class="v" id="amag">--</div></div>
    </div>
  </div>

  <div class="card">
    <h2>Con quay hồi chuyển MPU6050 (rad/s)</h2>
    <div class="grid">
      <div class="metric"><div class="k">GX</div><div class="v" id="gx">--</div></div>
      <div class="metric"><div class="k">GY</div><div class="v" id="gy">--</div></div>
      <div class="metric"><div class="k">GZ</div><div class="v" id="gz">--</div></div>
      <div class="metric"><div class="k">Tổng |G|</div><div class="v" id="gmag">--</div></div>
    </div>
  </div>

  <div class="foot" id="foot">Tự động làm mới mỗi 1 giây · Hoạt động độc lập trong mạng LAN</div>
</div>
<script>
function setBadge(id, text, cls){
  const el=document.getElementById(id);
  el.textContent=text;
  el.className='badge'+(cls?' '+cls:'');
}
async function refresh(){
  try{
    const r=await fetch('/api/status',{cache:'no-store'});
    const d=await r.json();
    document.getElementById('sub').textContent=`${d.device_id} · FW v${d.fw_version} · IP ${d.ip} · Uptime ${d.uptime_s}s`;
    setBadge('bWifi',`Wi-Fi: ${d.rssi} dBm`,'ok');
    setBadge('bMqtt',d.mqtt_connected?'MQTT: Đã kết nối':'MQTT: Offline (Chế độ cục bộ)',d.mqtt_connected?'ok':'warn');
    const aCls=d.alert_level==='RED_ALERT'?'danger':(d.alert_level==='YELLOW_SHAKE'?'warn':'ok');
    setBadge('bAlert',`Cảnh báo: ${d.alert_level}`,aCls);
    setBadge('bMotion',d.motion_event?'Đang rung lắc':'Yên tĩnh',d.motion_event?'warn':'ok');
    document.getElementById('ledTxt').textContent=d.led_on?'🟢 ĐANG BẬT (ON)':'⚫ ĐANG TẮT (OFF)';
    document.getElementById('ax').textContent=d.ax.toFixed(2);
    document.getElementById('ay').textContent=d.ay.toFixed(2);
    document.getElementById('az').textContent=d.az.toFixed(2);
    document.getElementById('amag').textContent=d.accel_mag.toFixed(2);
    document.getElementById('gx').textContent=d.gx.toFixed(2);
    document.getElementById('gy').textContent=d.gy.toFixed(2);
    document.getElementById('gz').textContent=d.gz.toFixed(2);
    document.getElementById('gmag').textContent=d.gyro_mag.toFixed(2);
    document.getElementById('foot').textContent=`Cập nhật lúc ${new Date().toLocaleTimeString()} · AI gần nhất: ${d.ai_label}`;
  }catch(e){
    setBadge('bWifi','Mất kết nối ESP32','danger');
  }
}
async function setLed(state){
  document.getElementById('btnOn').disabled=true;
  document.getElementById('btnOff').disabled=true;
  try{
    const r=await fetch('/api/led',{
      method:'POST',
      headers:{'Content-Type':'application/json'},
      body:JSON.stringify({state})
    });
    const d=await r.json();
    document.getElementById('ledMsg').textContent=d.ok
      ? `Đã chuyển LED sang ${d.led_on?'BẬT':'TẮT'} lúc ${new Date().toLocaleTimeString()}.`
      : 'Lệnh không hợp lệ.';
    await refresh();
  }catch(e){
    document.getElementById('ledMsg').textContent='Không gửi được lệnh tới ESP32.';
  }finally{
    document.getElementById('btnOn').disabled=false;
    document.getElementById('btnOff').disabled=false;
  }
}
refresh();
setInterval(refresh,1000);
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
    doc["mqtt_connected"] = mqttClient.connected();
    doc["ax"]             = round(latestAx * 100.0f) / 100.0f;
    doc["ay"]             = round(latestAy * 100.0f) / 100.0f;
    doc["az"]             = round(latestAz * 100.0f) / 100.0f;
    doc["gx"]             = round(latestGx * 100.0f) / 100.0f;
    doc["gy"]             = round(latestGy * 100.0f) / 100.0f;
    doc["gz"]             = round(latestGz * 100.0f) / 100.0f;
    doc["accel_mag"]      = round(latestAccelMag * 100.0f) / 100.0f;
    doc["gyro_mag"]       = round(latestGyroMag * 100.0f) / 100.0f;
    doc["motion_event"]   = latestMotionEvent;
    doc["alert_level"]    = alertLevelName(currentAlertLevel);
    doc["ai_label"]       = latestAiLabel;
    doc["led_on"]         = ledState;
    doc["uptime_s"]       = millis() / 1000UL;

    String out;
    serializeJson(doc, out);
    webServer.send(200, "application/json", out);
}

void handleApiLed() {
    bool parsed = false;
    bool nextState = ledState;

    if (webServer.hasArg("plain") && webServer.arg("plain").length() > 0) {
        JsonDocument doc;
        DeserializationError err = deserializeJson(doc, webServer.arg("plain"));
        if (!err && doc["state"].is<bool>()) {
            nextState = doc["state"].as<bool>();
            parsed = true;
        }
    }
    if (!parsed && webServer.hasArg("state")) {
        String s = webServer.arg("state");
        s.toLowerCase();
        if (s == "1" || s == "true" || s == "on") {
            nextState = true;
            parsed = true;
        } else if (s == "0" || s == "false" || s == "off") {
            nextState = false;
            parsed = true;
        }
    }

    if (!parsed) {
        webServer.send(400, "application/json", "{\"ok\":false,\"error\":\"Missing boolean state\"}");
        return;
    }

    setRemoteLedState(nextState, "WEB");

    JsonDocument resp;
    resp["ok"] = true;
    resp["led_on"] = ledState;
    String out;
    serializeJson(resp, out);
    webServer.send(200, "application/json", out);
}

void setupMDNS() {
    MDNS.end();
    if (MDNS.begin(MDNS_HOSTNAME)) {
        MDNS.addService("http", "tcp", WEB_SERVER_PORT);
        Serial.printf("[mDNS] Khoi tao thanh cong: http://%s.local/\n", MDNS_HOSTNAME);
    } else {
        Serial.println("[mDNS] Khong the khoi tao mDNS!");
    }
}

void setupWebServer() {
    webServer.on("/", HTTP_GET, handleWebRoot);
    webServer.on("/api/status", HTTP_GET, handleApiStatus);
    webServer.on("/api/led", HTTP_POST, handleApiLed);
    webServer.on("/led", HTTP_GET, handleApiLed);
    webServer.onNotFound([]() {
        webServer.send(404, "application/json", "{\"error\":\"Not found\"}");
    });
    webServer.begin();
    Serial.printf("[WEB] Da khoi dong WebServer tai http://%s/\n", WiFi.localIP().toString().c_str());
    setupMDNS();
}

void mqttCallback(char* topic, byte* payload, unsigned int length) {
    char msg[length + 1];
    memcpy(msg, payload, length);
    msg[length] = '\0';
    Serial.printf("[CMD] Nhan tu %s: %s\n", topic, msg);

    if (strcmp(topic, TOPIC_LED_CONTROL) == 0) {
        JsonDocument doc;
        DeserializationError err = deserializeJson(doc, msg);
        if (!err && doc["state"].is<bool>()) {
            setRemoteLedState(doc["state"].as<bool>(), "LED");
        }
    } else if (strcmp(topic, TOPIC_AI_RESULT) == 0) {
        JsonDocument doc;
        DeserializationError err = deserializeJson(doc, msg);
        if (!err && doc["label"].is<const char*>()) {
            const char* label = doc["label"].as<const char*>();
            latestAiLabel = label;
            aiAlertLevel = alertLevelFromLabel(label);
            lastAiMessageTime = millis();
            updateAlertState(aiAlertLevel, lastAiMessageTime);
        }
    } else {
        const char* rpcPrefix = "carcloud/" DEVICE_ID "/rpc/request/";
        size_t prefixLen = strlen(rpcPrefix);
        if (strncmp(topic, rpcPrefix, prefixLen) == 0) {
            char respTopic[128];
            const int topicLength = snprintf(
                respTopic, sizeof(respTopic), "%s/%s",
                TOPIC_RPC_RESP, topic + prefixLen
            );
            if (topicLength < 0 || static_cast<size_t>(topicLength) >= sizeof(respTopic)) {
                Serial.println("[RPC] Khong the tao topic phan hoi");
                return;
            }
            JsonDocument doc;
            DeserializationError err = deserializeJson(doc, msg);
            if (!err) {
                const char* method = doc["method"] | "";
                bool isGet = (strncmp(method, "get", 3) == 0);

                if (!isGet) {
                    bool updated = false;
                    if (doc["params"].is<bool>()) {
                        ledState = doc["params"].as<bool>();
                        updated = true;
                    } else if (doc["params"].is<JsonObject>() && doc["params"]["state"].is<bool>()) {
                        ledState = doc["params"]["state"].as<bool>();
                        updated = true;
                    } else if (doc["state"].is<bool>()) {
                        ledState = doc["state"].as<bool>();
                        updated = true;
                    }

                    if (updated) {
                        setRemoteLedState(ledState, "RPC");
                    }
                }

                if (isGet) {
                    mqttClient.publish(respTopic, ledState ? "true" : "false");
                } else {
                    JsonDocument respDoc;
                    respDoc["led_on"] = ledState;
                    char respPayload[64];
                    serializeJson(respDoc, respPayload, sizeof(respPayload));
                    mqttClient.publish(respTopic, respPayload);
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
        mqttClient.subscribe(TOPIC_RPC_REQ);
        Serial.printf("[SUB] Da dang ky topic: %s\n", TOPIC_RPC_REQ);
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
        setupMDNS();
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

    if (now - lastSensorSampleTime < SENSOR_SAMPLE_INTERVAL_MS) {
        return;
    }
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

    latestAx = a.acceleration.x;
    latestAy = a.acceleration.y;
    latestAz = a.acceleration.z;
    latestGx = g.gyro.x;
    latestGy = g.gyro.y;
    latestGz = g.gyro.z;
    latestAccelMag = accelMag;
    latestGyroMag = gyroMag;
    latestMotionEvent = isMoving;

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
