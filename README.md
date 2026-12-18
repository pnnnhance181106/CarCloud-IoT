# CarCloud – Hệ Thống Giám Sát và Cảnh Báo Trạng Thái Xe (IoT)

CarCloud là hệ thống IoT giám sát môi trường khoang xe và phát hiện rung lắc/va chạm mô phỏng, tích hợp từ hai nút cảm biến **YoloUNO (ESP32-S3)** qua **IoT Gateway cục bộ** (Eclipse Mosquitto + ThingsBoard IoT Gateway + AI Random Forest + Streamlit Dashboard) lên nền tảng **CoreIOT**.

---

## 1. Cấu trúc thư mục

```text
CarCloud/
├── firmware/
│   └── motion_node/                   # Firmware Node 2 (CAR01-MOTION, PlatformIO / Arduino)
│       ├── include/
│       │   ├── config.example.h       # File cấu hình mẫu (copy thành config.h)
│       │   └── config.h               # (Ignored bởi Git) Wi-Fi, MQTT, GPIO, WebServer
│       ├── src/
│       │   └── main.cpp               # MPU6050, MQTT, RPC, NeoPixel, WebServer cục bộ (T07)
│       └── platformio.ini
├── mosquitto/
│   └── config/
│       └── mosquitto.conf             # Cấu hình Eclipse Mosquitto (xác thực mật khẩu)
├── coreiot/                           # File JSON export cấu hình nền tảng CoreIOT (T11, T12)
│   ├── carcloud_overview.json         # Dashboard CarCloud overview
│   ├── root_rule_chain.json           # Root Rule Chain (chuyển tiếp & cảnh báo offline)
│   ├── carcloud_alerts.json           # RuleChain cảnh báo nhiệt độ / độ ẩm Cabin
│   └── carcloud_motion_alert.json     # RuleChain cảnh báo rung lắc Motion
├── ai/                                # Module AI cục bộ – Random Forest (T09)
│   ├── ai_local.py                    # Dịch vụ suy luận AI thời gian thực qua MQTT
│   ├── collect_data.py                # Thu thập dữ liệu gắn nhãn từ MPU6050
│   ├── train_model.py                 # Huấn luyện mô hình RandomForestClassifier
│   ├── generate_sample_data.py        # Tạo dữ liệu mẫu mô phỏng (tùy chọn)
│   ├── motion_dataset.csv             # Tập dữ liệu chuyển động đã gán nhãn
│   └── motion_ai_model.pkl            # Mô hình Random Forest đã xuất
├── dashboard/                         # Giao diện giám sát cục bộ & Ghi nhận sự kiện (T10, N06)
│   ├── app_t10_B.py                   # Giao diện Streamlit chính thức (Motion + Cabin + N06)
│   ├── app_t10.py                     # Giao diện Streamlit bản đơn giản (chỉ Motion)
│   ├── event_logger.py                # Ghi nhận vòng đời sự kiện (OPEN/PEAK/CLOSE) vào SQLite
│   └── events.db                      # Cơ sở dữ liệu SQLite lưu lịch sử sự kiện
├── tests/                             # Script & log kiểm thử hệ thống (TC03–TC05)
│   ├── tc04_rpc_logger.py             # Đo độ trễ và tỉ lệ phản hồi RPC (TC04)
│   ├── test_sub.py                    # Kiểm tra nhận telemetry MQTT
│   └── test-payload.json              # Payload JSON mẫu để test
├── docker-compose.yml                 # Triển khai ThingsBoard IoT Gateway (T08, T15)
├── .env.example                       # Biến môi trường mẫu (copy thành .env)
├── .gitignore                         # Chặn .env, config.h, *.log, .pio/
├── requirements.txt                   # Thư viện Python cho AI, Dashboard và Event Logger
└── README.md                          # Tài liệu hướng dẫn cài đặt & vận hành
```

---

## 2. Yêu cầu môi trường

* **Phần cứng:**
  * 2 board **YoloUNO (ESP32-S3)** + cáp USB dữ liệu.
  * 1 cảm biến **DHT20** (I²C, nguồn 3.3V) cho Node 1 (`CAR01-CABIN`, firmware Tasmota).
  * 1 cảm biến **MPU6050 / GY-521** (I²C, nguồn 3.3V) + 1 LED ngoài (`GPIO 47`) cho Node 2 (`CAR01-MOTION`).
  * Đấu nối I²C cho cả hai node: `SDA → GPIO 11`, `SCL → GPIO 12`, `VCC → 3V3`, `GND → GND`.
* **Phần mềm trên máy Gateway (Windows/Linux):**
  * **Docker Desktop** (chạy Mosquitto và ThingsBoard IoT Gateway).
  * **Python 3.10+** (khuyến nghị Python 3.12).
  * **VS Code + PlatformIO** (để biên dịch và nạp firmware Node 2).

---

## 3. Cài đặt và cấu hình (khi clone về máy mới)

### Bước 1: Cài đặt thư viện Python
```powershell
pip install -r requirements.txt
```

### Bước 2: Cấu hình biến môi trường (`.env`)
Sao chép file mẫu `.env.example` thành `.env` và điền `COREIOT_GATEWAY_TOKEN` cùng `CARCLOUD_MQTT_PASSWORD`:
```powershell
Copy-Item .env.example .env
```
*(Tất cả script trong `ai/`, `dashboard/`, `tests/` đều tự động đọc file `.env` ở thư mục gốc; không cần nhập mật khẩu thủ công mỗi lần chạy. File `.env` đã bị chặn bởi `.gitignore`.)*

### Bước 3: Cấu hình firmware Node 2 (`CAR01-MOTION`)
Sao chép `firmware/motion_node/include/config.example.h` thành `firmware/motion_node/include/config.h` và cập nhật:
* `WIFI_SSID`, `WIFI_PASSWORD` (mạng Wi-Fi 2.4 GHz cùng LAN với laptop Gateway).
* `MQTT_SERVER` (IP LAN của laptop chạy Mosquitto), `MQTT_USER`, `MQTT_PASSWORD`.

### Bước 4: Import cấu hình lên CoreIOT (nếu triển khai tài khoản mới)
1. Vào **CoreIOT → Rule chains** → **Import rule chain** lần lượt: `coreiot/carcloud_alerts.json`, `coreiot/carcloud_motion_alert.json`, `coreiot/root_rule_chain.json`.
2. Vào **CoreIOT → Dashboards** → **Import dashboard**: `coreiot/carcloud_overview.json`.

---

## 4. Biên dịch, nạp và vận hành

### Bước 1: Khởi chạy MQTT Broker & ThingsBoard IoT Gateway
Đảm bảo mạng Docker `carcloud-net` và container Mosquitto đang chạy (cổng `1883`), sau đó chạy từ thư mục gốc `CarCloud/`:
```powershell
docker compose up -d
```

### Bước 2: Biên dịch và nạp firmware cho Node 2 (`CAR01-MOTION`)
```powershell
pio run -d firmware/motion_node -t upload
```
Mở Serial Monitor (`115200 baud`) để xem địa chỉ IP cục bộ và xác nhận kết nối MQTT + WebServer T07 (`http://car01-motion.local/`).

### Bước 3: Khởi chạy các dịch vụ cục bộ trên Gateway
Mở các cửa sổ terminal tại thư mục gốc `CarCloud/` và chạy:
1. **Dịch vụ AI Random Forest (T09):**
   ```powershell
   python ai/ai_local.py
   ```
2. **Dịch vụ ghi nhận lịch sử sự kiện SQLite (N06):**
   ```powershell
   python dashboard/event_logger.py
   ```
3. **Giao diện giám sát & điều khiển cục bộ Streamlit (T10 & N06):**
   ```powershell
   streamlit run dashboard/app_t10_B.py
   ```
   Truy cập `http://localhost:8501`.

### Bước 4: Kiểm tra WebServer trực tiếp trên ESP32-S3 (T07)
Mở trình duyệt trên laptop hoặc điện thoại cùng Wi-Fi và truy cập:
* `http://car01-motion.local/` hoặc `http://<IP-ESP32>/`

---

## 5. Huấn luyện lại mô hình AI & chạy kiểm thử (Tùy chọn)
```powershell
python ai/collect_data.py        # Thu thập thêm mẫu gắn nhãn vào ai/motion_dataset.csv
python ai/train_model.py         # Huấn luyện lại RandomForestClassifier và xuất ai/motion_ai_model.pkl
python tests/test_sub.py         # Kiểm tra nhận telemetry MQTT
python tests/tc04_rpc_logger.py  # Ghi log đo độ trễ & tỉ lệ phản hồi RPC (TC04)
python tests/tc05_alarm_logger.py   # Thời gian vượt ngưỡng → alarm (TC05)
python tests/tc06_offline_logger.py # Phát hiện node offline (TC06)
python tests/tc07_ai_eval.py        # Đánh giá mô hình AI (TC07)
python tests/tc08_restart.py --target gateway --runs 3  # Restart Gateway/Broker (TC08)
python tests/t07_web_check.py --host <IP-ESP32>         # Kiểm thử WebServer T07
```
Chi tiết từng bài đo xem [tests/README.md](tests/README.md); kết quả xuất vào `tests/results/`.
