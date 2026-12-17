#ifndef CONFIG_H
#define CONFIG_H

// 1. Cấu hình Wi-Fi (bắt buộc băng tần 2.4 GHz cho ESP32-S3)
#define WIFI_SSID       "TEN_WIFI_CUA_BAN"
#define WIFI_PASSWORD   "MAT_KHAU_WIFI"

// 2. Cấu hình MQTT Broker (IP LAN của laptop đang chạy Docker Mosquitto)
#define MQTT_SERVER     "192.168.1.100"
#define MQTT_PORT       1883
#define MQTT_USER       "carcloud"
#define MQTT_PASSWORD   "MAT_KHAU_MOI_CUA_MOSQUITTO"

// 3. Định danh thiết bị & Topic theo hợp đồng dữ liệu CarCloud
#define DEVICE_ID       "CAR01-MOTION"
#define FW_VERSION      "0.1.0"
#define TOPIC_TELEMETRY "carcloud/CAR01-MOTION/telemetry"
#define TOPIC_RPC_REQ   "carcloud/CAR01-MOTION/rpc/request/+"
#define TOPIC_RPC_RESP  "carcloud/CAR01-MOTION/rpc/response"

// 4. Cấu hình chân phần cứng YoloUNO (GPIO 45: NeoPixel trạng thái, GPIO 48: LED đơn trên mạch, GPIO 47: LED ngoài điều khiển từ Dashboard)
#define I2C_SDA_PIN         11
#define I2C_SCL_PIN         12
#define LED_PIN             45  // Chân LED NeoPixel tích hợp trên YoloUNO
#define STATUS_LED_PIN      48  // Chân LED đơn trên mạch (báo kết nối & nhịp gửi dữ liệu)
#define REMOTE_LED_PIN      47  // Chân LED ngoài (bật/tắt từ Dashboard)
#define NEOPIXEL_COUNT      1
#define NEOPIXEL_BRIGHTNESS 50

// 5. Ngưỡng phát hiện chuyển động demo (độ lệch gia tốc tổng hợp so với 1g ~ 9.81 m/s^2)
#define MOTION_THRESHOLD_MS2  2.0f
#define TELEMETRY_INTERVAL_MS 1000UL

#define TOPIC_LED_CONTROL "carcloud/CAR01-MOTION/control/led"
#define TOPIC_LED_STATUS  "carcloud/CAR01-MOTION/status/led"
#define TOPIC_AI_RESULT   "carcloud/CAR01-MOTION/ai"

// 6. Cấu hình WebServer cục bộ trên ESP32-S3 (T07)
#define WEB_SERVER_PORT   80
#define MDNS_HOSTNAME     "car01-motion"

#endif