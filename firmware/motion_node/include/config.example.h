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

// 4. Cấu hình chân phần cứng YoloUNO (đối chiếu lại silkscreen trên board thực tế)
#define I2C_SDA_PIN     8
#define I2C_SCL_PIN     7
#define LED_PIN         4   // Chân nối LED ngoài (hoặc chân LED tích hợp trên board)

// 5. Ngưỡng phát hiện chuyển động demo (độ lệch gia tốc tổng hợp so với 1g ~ 9.81 m/s^2)
#define MOTION_THRESHOLD_MS2  2.0f
#define TELEMETRY_INTERVAL_MS 5000UL

#endif