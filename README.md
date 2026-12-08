# CarCloud – Hệ thống Giám sát và Cảnh báo Trạng thái Xe (IoT)

Bài tập lớn môn **Internet of Things (IoT)** – Trường ĐH Bách khoa, ĐHQG TP.HCM (HK261).  
**Lớp:** L02 · **Nhóm:** `433-175-835` · **GVHD:** TS. Lê Trọng Nhân

| STT | Họ và tên | MSSV |
|---:|---|---|
| 1 | Phan Nguyễn Ngọc Nhân | 2412433 |
| 2 | Nguyễn Việt Thành | 2413175 |
| 3 | Nguyễn Thị Thanh Tuyền | 2413835 |

---

## 1. Tổng quan kiến trúc

```text
[Node 1: CAR01-CABIN]   (YoloUNO ESP32-S3 + DHT20, Tasmota)  ──┐
                                                               ├── MQTT (LAN :1883) ──► [Eclipse Mosquitto]
[Node 2: CAR01-MOTION]  (YoloUNO ESP32-S3 + MPU6050 + LED)   ──┘                               │
                                                                      ┌────────────────────────┼────────────────────────┐
                                                                      ▼                        ▼                        ▼
                                                           [ThingsBoard Gateway]         [ai_local.py]         [event_logger.py]
                                                                      │                 (Random Forest)         (SQLite events.db)
                                                                      ▼                                                 │
                                                            [CoreIOT Cloud]                                             ▼
                                                      (Dashboard, RuleChain, RPC)                               [app_t10_B.py]
                                                                                                           (Streamlit :8501, T10 & N06)
```

- **Các yếu tố công nghệ chính:** `T01` (DHT20 I²C trên Tasmota), `T07` (WebServer cục bộ chạy trực tiếp trên ESP32-S3 Node 2), `T08` (IoT Gateway cục bộ), `T09` (AI Random Forest trên Gateway), `T10` (Dashboard cục bộ Streamlit), `T11` (CoreIOT template/dashboard), `T12` (RuleChain), `T13` (Notification), `T15` (Đồng bộ Gateway CoreIOT), `N06` (Phát hiện & ghi nhận lịch sử sự kiện).

---

## 2. Cấu trúc thư mục

```text
CarCloud-IoT/
├── firmware/
│   └── motion_node/                  # Firmware Node 2 (CAR01-MOTION, PlatformIO/Arduino)
│       ├── include/config.example.h  # File cấu hình mẫu (copy thành config.h, không commit)
│       ├── src/main.cpp              # Đọc MPU6050, NeoPixel, MQTT telemetry/AI/RPC LED
│       └── platformio.ini            # Cấu hình ESP32-S3 & thư viện
├── mosquitto/
│   └── config/mosquitto.conf         # Cấu hình Eclipse Mosquitto (cần tự tạo file passwd)
├── TC04_20261204_163356_542494/      # Log thử nghiệm TC04 (trước khi sửa bug requestId)
├── docker-compose.yml                # Khởi chạy Mosquitto + ThingsBoard IoT Gateway
├── .env.example                      # Mẫu biến môi trường (copy thành .env, không commit)
├── requirements.txt                  # Thư viện Python cho Gateway/AI/Streamlit
├── mqtt_config.py                    # Module dùng chung nạp cấu hình MQTT từ .env / env
├── collect_data.py                   # Thu thập dữ liệu MPU6050 có gán nhãn (T09)
├── generate_sample_data.py           # Tạo dữ liệu giả lập (chỉ dùng thử nghiệm nhanh)
├── motion_dataset.csv                # Tập dữ liệu huấn luyện thật (570 mẫu, 3 nhãn)
├── train_model.py                    # Huấn luyện Random Forest & xuất .pkl + confusion matrix
├── motion_ai_model.pkl               # Mô hình Random Forest đã huấn luyện
├── ai_local.py                       # Dịch vụ suy luận AI thời gian thực (T09)
├── event_logger.py                   # Ghi vòng đời sự kiện OPEN/PEAK/CLOSE vào events.db (N06)
├── events.db                         # Cơ sở dữ liệu SQLite lưu lịch sử sự kiện mẫu (N06)
├── app_t10_B.py                      # Giao diện Streamlit chính: 2 node + N06 (khuyên dùng)
├── app_t10.py                        # Giao diện Streamlit bản cũ (1 node Motion)
├── tc04_rpc_logger.py                # Công cụ đo độ trễ & tỉ lệ phản hồi RPC (TC04)
└── test_sub.py                       # Script kiểm tra nhận telemetry qua MQTT
```

> **Lưu ý bổ sung:** File Berry của Node 1 Tasmota (`autoexec.be`, `dht20_2.be`) và file JSON export từ CoreIOT (Dashboard, RuleChains, MQTT Connector) có thể lưu thêm lần lượt vào `firmware/cabin_node/` và `coreiot/` khi hoàn thiện gói nộp bài.

---

## 3. Đấu nối phần cứng

| Node | Linh kiện | Chân thiết bị | Chân YoloUNO (ESP32-S3) | Ghi chú |
|---|---|---|---|---|
| **Node 1** (`CAR01-CABIN`) | DHT20 | VCC / GND | `3V3` / `GND` | Nguồn 3,3 V |
| **Node 1** (`CAR01-CABIN`) | DHT20 | SDA / SCL | `GPIO11` / `GPIO12` | Cấu hình I²C trong Tasmota |
| **Node 1** (`CAR01-CABIN`) | LED tích hợp | WS2812 / LedLink | `GPIO47` / `GPIO48` | Cấu hình trong Tasmota |
| **Node 2** (`CAR01-MOTION`) | MPU6050 (GY-521) | VCC / GND | `3V3` / `GND` | Địa chỉ I²C `0x68` |
| **Node 2** (`CAR01-MOTION`) | MPU6050 (GY-521) | SDA / SCL | `GPIO11` / `GPIO12` | Bus I²C |
| **Node 2** (`CAR01-MOTION`) | NeoPixel tích hợp | DIN | `GPIO45` | Báo màu `GREEN`/`YELLOW`/`RED` |
| **Node 2** (`CAR01-MOTION`) | LED trạng thái trên mạch | Anode | `GPIO48` | Báo kết nối Wi-Fi/MQTT & nhịp gửi |
| **Node 2** (`CAR01-MOTION`) | LED ngoài (qua trở 220–330 Ω) | Anode | `GPIO47` | Remote Indicator (RPC & T10) |

---

## 4. Hợp đồng MQTT Topic

| Hướng | Topic | Mô tả |
|---|---|---|
| Node 1 → Broker | `tele/CAR01-CABIN/SENSOR` | Telemetry DHT20 (Tasmota, mỗi 10 giây) |
| Node 2 → Broker | `carcloud/CAR01-MOTION/telemetry` | Telemetry MPU6050 + `motion_event`, `led_on`, `alert_level` (mỗi 1 giây hoặc ngay khi rung) |
| AI → Broker / Node 2 | `carcloud/CAR01-MOTION/ai` | Kết quả phân loại `label`, `confidence`, `anomaly_score`, `a_mag`, `timestamp` (ms) |
| Streamlit → Node 2 | `carcloud/CAR01-MOTION/control/led` | Điều khiển LED cục bộ (`{"state": true/false}`) |
| Node 2 → Broker | `carcloud/CAR01-MOTION/status/led` | Xác nhận trạng thái LED (`{"device_id":..., "led_on":..., "alert_level":...}`) |
| CoreIOT GW → Node 2 | `carcloud/CAR01-MOTION/rpc/request/<id>` | Lệnh RPC `setIndicator` (`{"method":"setIndicator","params":true}` hoặc `params.state`/`params.on`) |
| Node 2 → CoreIOT GW | `carcloud/CAR01-MOTION/rpc/response/<id>` | Phản hồi RPC (`{"led_on": true/false}` hoặc `true`/`false` với lệnh `get*`) |

---

## 5. Yêu cầu môi trường

- **Phần cứng:** 2 board YoloUNO ESP32-S3, cảm biến DHT20 (I²C), cảm biến MPU6050 (I²C), 1 LED + điện trở 220–330 Ω, cáp USB dữ liệu, mạng Wi-Fi 2,4 GHz.
- **Phần mềm trên PC Gateway:**
  - Windows / Linux / macOS có **Docker Desktop** (chạy Mosquitto & ThingsBoard IoT Gateway).
  - **Python 3.10 – 3.12** (khuyến nghị Python 3.12).
  - **VS Code + PlatformIO** để biên dịch và nạp firmware Node 2.
  - Tài khoản **CoreIOT** (`app.coreiot.io`) đã tạo Gateway và lấy Access Token.

---

## 6. Cài đặt và cấu hình

### 6.1. Clone mã nguồn & cài thư viện Python
```powershell
git clone https://github.com/pnnnhance181106/CarCloud-IoT.git
cd CarCloud-IoT
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

### 6.2. Tạo file biến môi trường `.env`
```powershell
Copy-Item .env.example .env
```
Mở `.env` và điền:
- `COREIOT_GATEWAY_TOKEN`: Access token của Gateway trên `app.coreiot.io`.
- `CARCLOUD_MQTT_USER` / `CARCLOUD_MQTT_PASSWORD`: tài khoản MQTT cục bộ.
- `CARCLOUD_MQTT_HOST`: `127.0.0.1` nếu chạy script Python trên cùng máy với Mosquitto (hoặc IP LAN của máy Gateway).

### 6.3. Tạo file mật khẩu cho Mosquitto (`mosquitto/config/passwd`)
File `mosquitto/config/passwd` **không được lưu trên GitHub**. Tạo mới bằng Docker:
```powershell
docker run --rm -it -v "${PWD}/mosquitto/config:/mosquitto/config" eclipse-mosquitto:2 `
  mosquitto_passwd -c /mosquitto/config/passwd carcloud
```
*(Nhập mật khẩu khớp với `CARCLOUD_MQTT_PASSWORD` trong `.env` và `MQTT_PASSWORD` trong `config.h`.)*

### 6.4. Cấu hình firmware Node 2 (`config.h`)
```powershell
Copy-Item firmware/motion_node/include/config.example.h firmware/motion_node/include/config.h
```
Điền `WIFI_SSID`, `WIFI_PASSWORD` (bắt buộc 2,4 GHz), `MQTT_SERVER` (IP LAN của laptop chạy Mosquitto), `MQTT_USER`, `MQTT_PASSWORD`.

---

## 7. Biên dịch, nạp và vận hành

### Bước 1: Khởi chạy Mosquitto & ThingsBoard IoT Gateway
```powershell
docker compose up -d
docker compose logs -f
```
> *Lưu ý:* Nếu máy đã có sẵn container Mosquitto riêng chiếm cổng `1883`, hãy dừng container đó trước khi chạy `docker compose up -d` (hoặc chạy riêng `docker compose up -d gateway`). Trong cấu hình MQTT Connector trên CoreIOT, đặt broker host là `mosquitto` (nếu dùng chung `docker-compose.yml`) hoặc `host.docker.internal` (nếu broker chạy ngoài Compose). Đảm bảo Windows Firewall cho phép inbound TCP cổng `1883` trong mạng Private/LAN.

### Bước 2: Biên dịch và nạp firmware Node 2 (`CAR01-MOTION`)
```powershell
cd firmware/motion_node
pio run -e yolo_uno -t upload
pio device monitor -b 115200
```
Mở Serial Monitor kiểm tra log `[MPU6050] Khoi tao thanh cong`, `[WiFi] Da ket noi! IP: <IP_ESP32>`, `[WEB] Device WebServer (T07) san sang tai http://<IP_ESP32>/`, `[MQTT] ... Thanh cong!` và `[PUB] carcloud/CAR01-MOTION/telemetry`.
- Truy cập `http://<IP_ESP32>/` từ trình duyệt trong cùng mạng Wi-Fi để xem thông số MPU6050 trực tiếp trên mạch và điều khiển LED ngoài (`GPIO47`) độc lập (minh chứng **T07**, tách biệt hoàn toàn với Streamlit `localhost:8501` của **T10**).

### Bước 3: Cấp nguồn Node 1 (`CAR01-CABIN` – Tasmota)
Đảm bảo Tasmota trỏ về IP LAN của Mosquitto (cổng `1883`, tài khoản `carcloud`), topic `CAR01-CABIN`, `TelePeriod 10` (gửi `tele/CAR01-CABIN/SENSOR` mỗi 10 giây).

### Bước 4: Huấn luyện lại mô hình AI (nếu cập nhật `motion_dataset.csv`)
```powershell
# (Tùy chọn) Thu thập thêm dữ liệu thật:
python collect_data.py

# Huấn luyện Random Forest, in Classification Report & Confusion Matrix, xuất motion_ai_model.pkl:
python train_model.py
```

### Bước 5: Chạy các dịch vụ cục bộ (mỗi lệnh 1 cửa sổ terminal)
```powershell
# 1. Dịch vụ AI suy luận thời gian thực (T09)
python ai_local.py

# 2. Dịch vụ ghi nhận lịch sử sự kiện N06 -> events.db
python event_logger.py

# 3. Giao diện giám sát & điều khiển cục bộ Streamlit (T10 & N06) -> http://localhost:8501
streamlit run app_t10_B.py
```

### Bước 6: Kiểm tra & đo đạc nhanh
- **Kiểm tra nhận telemetry thô:** `python test_sub.py`
- **Đo TC04 (20 lệnh RPC `setIndicator` từ CoreIOT):**
  ```powershell
  python tc04_rpc_logger.py --host 127.0.0.1 --port 1883 --user carcloud
  ```
  Sau đó bấm 20 lượt ON/OFF trên widget **Remote Indicator** của CoreIOT rồi nhấn `Ctrl+C` để xuất `TC04_ket_qua.csv` và `TC04_mqtt.jsonl`.

---

## 8. Bảo mật & lưu ý khi nộp bài
- Không commit `.env`, `firmware/motion_node/include/config.h`, hoặc `mosquitto/config/passwd`.
- Trước khi chuyển kho mã nguồn sang **Public** để nộp bài, hãy đổi mật khẩu broker MQTT và cân nhắc làm sạch lịch sử commit cũ nếu từng chứa mật khẩu mẫu.
