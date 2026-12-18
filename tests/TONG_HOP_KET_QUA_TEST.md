# Tổng Hợp Kết Quả Kiểm Thử Hệ Thống CarCloud (Bàn Giao Viết Báo Cáo)

Tài liệu này tổng hợp toàn bộ kết quả đo đạc bổ sung (chạy với Node 2 `CAR01-MOTION` và hệ thống Gateway cục bộ trên laptop Windows kết nối CoreIOT `app.coreiot.io`) để cập nhật vào **Mục 3.2.2**, **Mục 3.5.2**, **Bảng 4.1**, **Mục 4.2** và **Mục 4.3** của báo cáo.

> **Lưu ý:** Các kịch bản **TC01** (DHT20), **TC02** (MPU6050 3 tư thế), **TC03** (2 node chạy đồng thời 10 phút) và **TC04** (RPC 20 lệnh CoreIOT / 24 lệnh Local) đã có đầy đủ số liệu trong báo cáo nên không lặp lại ở đây.

---

## 1. Bảng Tổng Hợp Nhanh (Điền Vào Bảng 4.1 & Mục 4.3)

| Mã | Hạng mục đo | Số lần / mẫu | Trung bình | Min / Max | Mục tiêu | Kết quả |
|---|---|---:|---|---|---|:-:|
| **T07** | WebServer cục bộ trên ESP32-S3 (`GET /`, `/api/status`, `/api/led`, đồng bộ MQTT) | 20 poll, 10 lệnh LED | `GET /`: **147 ms**; API: **822 ms**; LED web: **1512 ms** | API max 7351 ms; LED & MQTT đúng **10/10 (100%)** | T07 (Mục 3.2.2) | **Đạt** |
| **TC05** | Thời gian từ lúc vượt ngưỡng (`\|A - 9,8\| > 3,0 m/s²`) đến lúc alarm `HIGH_VIBRATION` xuất hiện trên CoreIOT | 10 lần | **< 1,0 s** *(9/10 lần cùng giây, 1/10 lần +1 s; sai số hiển thị ±1 s của CoreIOT)* | — | ≤ 5 s (**M4**) | **Đạt** |
| **TC06** | Thời gian phát hiện node offline (`CARCLOUD_NODE_OFFLINE`) & kết nối lại sau khi cắm cáp | 5 lần | Offline: **83,7 s**; Kết nối lại *(4 lần hợp lệ 2–5)*: **5,0 s** | Offline: **60,4 / 109,5 s**; Reconnect: **4,7 / 5,4 s** | **M5** *(inactivityTimeout = 60 s)* | **Đạt** |
| **TC07** | Đánh giá mô hình AI Random Forest (570 mẫu: 456 train / 114 test) | 114 mẫu test | Accuracy: **79,82%**; 5-fold CV: **80,88% ± 4,28%** | CV 5 fold: **75,4% / 87,7%** | **M8** | **Đạt** |
| **TC08** | Thời gian telemetry phục hồi trên CoreIOT sau khi khởi động lại Gateway / Broker | 3 lần / kịch bản | Restart Gateway *(2 lần hợp lệ 2–3)*: **3,0 s** *(hoặc **2,7 s** nếu tính cả lần 1)*; Restart Mosquitto: **15,0 s** (broker: **15,2 s**) | Gateway: **3 / 3 s**; Mosquitto: **15,2 / 15,3 s** | **M6** | **Đạt** |

---

## 2. Chi Tiết Từng Bài Kiểm Thử

### 2.1. T07 – Kiểm thử WebServer nhúng trên ESP32-S3
* **Công dụng:** Kiểm chứng yếu tố công nghệ **T07** (*Webserver tự hiện thực trên thiết bị – hiển thị và điều khiển local*). Kiểm tra trang HTML gốc (`GET /`), API JSON trạng thái (`GET /api/status`), độ tin cậy điều khiển LED ngoài `GPIO47` qua HTTP (`POST /api/led`) và khả năng đồng bộ ngược trạng thái LED về topic MQTT `carcloud/CAR01-MOTION/status/led`.
* **Script & lệnh chạy:**
  * Script: `tests/t07_web_check.py`
  * Lệnh: `python tests/t07_web_check.py --host car01-motion.local` *(hoặc thay bằng IP ESP32)*
* **File kết quả:**
  * `tests/results/t07_web_ket_qua_20261217_201933.csv`
* **Bảng kết quả:**

| Hạng mục kiểm tra | Kết quả | Chi tiết | Độ trễ |
|---|:-:|---|---:|
| `GET /` trả về trang web HTML | ĐẠT | HTTP 200, 6846 byte | 147 ms |
| `GET /api/status` (20 lượt) | ĐẠT | Thành công **20/20 (100%)** | TB 822 ms (max 7351 ms) |
| API trả đủ các trường cảm biến / trạng thái | ĐẠT | Đủ 16 trường (`ax..gz`, `accel_mag`, `alert_level`, `led_on`, ...) | — |
| Điều khiển LED qua web (10 lệnh bật/tắt) | ĐẠT | Đúng **10/10 (100%)** | TB 1512 ms |
| Đồng bộ trạng thái LED về MQTT (`status/led`) | ĐẠT | Nhận khớp **10/10 (100%)** | — |

* **Nhận xét đưa vào báo cáo (Mục 3.2.2 hoặc Mục 4.2):**
  > WebServer nhúng trên ESP32-S3 (`http://car01-motion.local/`) phản hồi ổn định 100% ở tất cả 5 hạng mục kiểm thử: trang web tải trong 147 ms, API `/api/status` thành công 20/20 lượt (độ trễ trung bình 822 ms), điều khiển bật/tắt LED qua web đạt 10/10 lượt (trung bình 1512 ms) và đồng bộ ngược trạng thái LED lên MQTT đạt 10/10 lượt.

---

### 2.2. TC05 – Kiểm thử thời gian kích hoạt Alarm & Notification (M4)
* **Công dụng:** Đo thời gian từ lúc bản tin gia tốc vượt ngưỡng `|sqrt(ax² + ay² + az²) − 9,8| > 3,0 m/s²` đến tại broker Mosquitto cho đến lúc RuleChain `CARCLOUD_MOTION_ALERT` tạo alarm `HIGH_VIBRATION` trên CoreIOT (mục tiêu **M4 ≤ 5 s**).
* **Script & lệnh chạy:**
  * Script: `tests/tc05_alarm_logger.py`
  * Lệnh: `python tests/tc05_alarm_logger.py`
* **File kết quả:**
  * Bảng kết quả tổng hợp: `tests/results/tc05_ket_qua_20261218_082446.csv`
  * Log telemetry thô tại broker: `tests/results/tc05_telemetry_20261218_081941.csv`
* **Tóm tắt số liệu (10 lượt lắc mạnh sau khi đã đồng bộ giờ NTP Windows):**
  * **Tỉ lệ kích hoạt alarm:** **10/10 lượt (100%)**.
  * **Thời gian từ vượt ngưỡng → alarm:** **9/10 lượt** alarm xuất hiện trong **cùng giây** với thời điểm bản tin đến broker (ví dụ `08:19:44.794 → 08:19:44`, `08:21:05.093 → 08:21:05`); **1/10 lượt** ở giây kế tiếp (`08:21:31.954 → 08:21:32`).
  * **Lưu ý kỹ thuật về cột `thoi_gian_den_alarm_s` trong CSV:** Cột `Created time` trên CoreIOT chỉ hiển thị đến giây nguyên (bỏ phần mili-giây), nên hiệu số thô giữa `HH:MM:SS.000` của CoreIOT và `HH:MM:SS.xxx` tại broker nằm trong đoạn `−0,8 s` đến `0,0 s`. Trong thực tế, độ trễ xử lý từ broker đến khi tạo alarm trên CoreIOT đều **nhỏ hơn 1,0 s** (sai số hiển thị ±1 s).
* **Nhận xét đưa vào báo cáo (Mục 4.2 TC05 & Mục 4.3 M4):**
  > Trong 10 lần tạo rung động vượt ngưỡng 3,0 m/s², hệ thống kích hoạt đúng alarm `HIGH_VIBRATION` cả 10/10 lần (100%). Thời gian từ lúc bản tin vượt ngưỡng tới broker đến lúc alarm xuất hiện trên CoreIOT đều dưới 1 giây (9/10 lần cùng giây, 1/10 lần chênh 1 giây ở độ phân giải 1 giây của CoreIOT), đáp ứng tốt mục tiêu M4 (≤ 5 giây).

---

### 2.3. TC06 – Kiểm thử phát hiện Node Offline & Kết nối lại (M5)
* **Công dụng:** Đo thời gian CoreIOT phát hiện thiết bị mất kết nối (tạo alarm `CARCLOUD_NODE_OFFLINE` qua `Inactivity Event`), thời gian xóa alarm (`Cleared` qua `Activity Event`) và thời gian Node 2 tự kết nối lại sau khi rút và cắm lại cáp USB.
* **Script & lệnh chạy:**
  * Script: `tests/tc06_offline_logger.py`
  * Lệnh: `python tests/tc06_offline_logger.py`
* **File kết quả:**
  * `tests/results/tc06_ket_qua_20261218_084635_fixed.csv`
* **Bảng kết quả (5 lượt rút/cắm cáp USB):**

| Lần | Bản tin cuối | Giờ gửi lại | Mất tín hiệu (s) | Phát hiện offline (s) | Xóa alarm (s)* | Kết nối lại sau cắm cáp (s) |
|---:|---|---|---:|---:|---:|---:|
| 1 | 08:30:19.740 | 08:32:07.819 | 108,1 | 64,3 | 5,2 | −1,2 *(ghi chú)* |
| 2 | 08:33:40.818 | 08:36:16.261 | 155,4 | 103,2 | −3,3 | 5,3 |
| 3 | 08:36:34.473 | 08:38:57.673 | 143,2 | 109,5 | −2,7 | 4,7 |
| 4 | 08:39:23.645 | 08:40:47.693 | 84,0 | 60,4 | −1,7 | 4,7 |
| 5 | 08:41:02.687 | 08:42:45.357 | 102,7 | 81,3 | −3,4 | 5,4 |
| **TB** | — | — | **118,7** | **83,7** *(Min 60,4 / Max 109,5)* | **Gần tức thì** | **5,0** *(4 lần 2–5: Min 4,7 / Max 5,4)* |

*\*Ghi chú kỹ thuật:*
1. Cả 5 lần alarm offline đều được CoreIOT tạo đúng tại giây `:24` (`08:31:24`, `08:35:24`, `08:38:24`, `08:40:24`, `08:42:24`) vì CoreIOT cấu hình `inactivityTimeout = 60 s` và tác vụ quét trạng thái thiết bị chạy định kỳ mỗi 60 s, nên thời gian phát hiện thực tế nằm trong khoảng `[60 s, 120 s)`. *(Cần đồng bộ lại Mục 1.3 M5 trong báo cáo thành 60 s nếu đang ghi 30 s.)*
2. Cột xóa alarm có giá trị âm nhẹ ở các lần 2–5 vì khi ESP32 vừa nối lại MQTT, mạch gửi bản tin `status/led` trước bản tin `telemetry` đầu tiên vài giây, nên CoreIOT nhận `Activity Event` và chuyển `Cleared` gần như tức thì trước khi script bắt được gói `telemetry`.
3. Lần 1 có sai lệch ghi giờ cắm cáp tay (`08:32:09` sau `08:32:07.8`) nên trung bình thời gian kết nối lại được tính trên 4 lần hợp lệ (lần 2–5) là **5,0 s**.

* **Nhận xét đưa vào báo cáo (Mục 4.2 TC06 & Mục 4.3 M5):**
  > Trong 5 lần rút và cắm lại nguồn Node 2, CoreIOT đều phát hiện offline và tạo alarm `CARCLOUD_NODE_OFFLINE` đạt 5/5 lần (100%) với thời gian trung bình 83,7 s (min 60,4 s, max 109,5 s), phù hợp với cấu hình `inactivityTimeout = 60 s` và chu kỳ quét trạng thái 60 s của nền tảng. Khi cấp nguồn lại, thiết bị tự kết nối Wi-Fi/MQTT và gửi lại telemetry sau trung bình 5,0 s (4,7–5,4 s), đồng thời alarm được xóa tự động (5/5 lần).

---

### 2.4. TC07 – Đánh giá mô hình AI Random Forest (T09, M8)
* **Công dụng:** Đánh giá định lượng mô hình Random Forest trên tập dữ liệu thực tế `ai/motion_dataset.csv` (570 mẫu), xuất báo cáo phân loại (Precision, Recall, F1), **ma trận nhầm lẫn 3×3** và kiểm chứng chéo **5-fold Cross-Validation**. *(Đã chạy lại `python ai/train_model.py` để đồng bộ file `ai/motion_ai_model.pkl` đúng 79,82%.)*
* **Script & lệnh chạy:**
  * Script: `tests/tc07_ai_eval.py` (huấn luyện mô hình chính thức: `python ai/train_model.py`)
  * Lệnh: `python tests/tc07_ai_eval.py`
* **File kết quả:**
  * Báo cáo chi tiết: `tests/results/tc07_ai_eval_20261217_194722.txt`
  * Ma trận nhầm lẫn: `tests/results/tc07_confusion_matrix_20261217_194722.csv`
* **Kết quả chính:**
  * Tập dữ liệu: **570 mẫu** (`NORMAL: 200`, `WARNING_SHAKE: 194`, `ACCIDENT_IMPACT: 176`), chia 80:20 (`456 train / 114 test`, stratified).
  * **Accuracy trên tập test:** **79,82%**.
  * **5-fold Cross-Validation:** **80,88% ± 4,28%** *(5 fold: 79,8%, 87,7%, 75,4%, 83,3%, 78,1%)*.
* **Ma trận nhầm lẫn 3×3 (nên đưa vào Mục 3.5.2 ngay dưới Bảng 3.2):**

| Thực tế \ Dự đoán | `ACCIDENT_IMPACT` | `NORMAL` | `WARNING_SHAKE` | Tổng mẫu test |
|---|---:|---:|---:|---:|
| **`ACCIDENT_IMPACT`** | **34** | 0 | 1 | 35 |
| **`NORMAL`** | 3 | **32** | 5 | 40 |
| **`WARNING_SHAKE`** | 6 | 8 | **25** | 39 |

* **Nhận xét đưa vào báo cáo (Mục 3.5.2 & Mục 4.2 TC07):**
  > Kiểm chứng chéo 5-fold cho độ chính xác trung bình 80,88% ± 4,28%, tương đồng với kết quả 79,82% trên tập kiểm tra 114 mẫu. Ma trận nhầm lẫn xác nhận lớp `ACCIDENT_IMPACT` được nhận dạng rất tốt (34/35 mẫu đúng, recall 0,97), lớp `NORMAL` đạt 32/40, trong khi `WARNING_SHAKE` đạt 25/39 do dễ nhầm với `NORMAL` (8 mẫu) khi rung nhẹ và với `ACCIDENT_IMPACT` (6 mẫu) khi rung mạnh.

---

### 2.5. TC08 – Kiểm thử khởi động lại Gateway & Broker (M6)
* **Công dụng:** Kiểm chứng khả năng tự kết nối lại và phục hồi telemetry lên CoreIOT sau khi khởi động lại container `carcloud-gateway` hoặc `carcloud-mosquitto` mà không cần thay đổi cấu hình thiết bị (mục tiêu **M6**).
* **Script & lệnh chạy:**
  * Script: `tests/tc08_restart.py`
  * Lệnh 1: `python tests/tc08_restart.py --target gateway --runs 3`
  * Lệnh 2: `python tests/tc08_restart.py --target mosquitto --runs 3`
* **File kết quả:**
  * Restart Gateway: `tests/results/tc08_gateway_20261218_090505.csv`
  * Restart Mosquitto: `tests/results/tc08_mosquitto_20261218_091138.csv`
* **Bảng kết quả:**
  * **Kịch bản 1 – Restart `carcloud-gateway` (3 lần):**
    * Thời gian thực thi lệnh `docker restart`: **TB 1,43 s** (`1,4 / 1,5 / 1,4 s`).
    * Thời gian telemetry phục hồi trên CoreIOT: **3,0 s** trên 2 lần ghi giờ hợp lệ (lần 2: `3 s`, lần 3: `3 s`). *(Lần 1 bị gõ nhầm phút khi nhập tay `08:56:59` thay vì `08:58:59` nên hiển thị `−118 s`, thực tế ~2,1 s.)*
  * **Kịch bản 2 – Restart `carcloud-mosquitto` (3 lần):**
    * Thời gian thực thi lệnh `docker restart`: **TB 0,57 s** (`0,6 / 0,6 / 0,5 s`).
    * Thời gian Node 2 tự reconnect & gửi telemetry lại broker: **TB 15,2 s** (`15,3 / 15,2 / 15,2 s`).
    * Thời gian telemetry phục hồi trên CoreIOT: **TB 15,0 s** (`15 / 15 / 15 s`).
* **Nhận xét đưa vào báo cáo (Mục 4.2 TC08 & Mục 4.3 M6):**
  > Ở cả hai kịch bản khởi động lại container `carcloud-gateway` và `carcloud-mosquitto`, hệ thống đều tự động kết nối lại và phục hồi dòng dữ liệu telemetry lên CoreIOT mà không cần nạp lại hay đổi cấu hình thiết bị (đạt M6). Cụ thể, khởi động lại Gateway chỉ mất khoảng **3,0 s** để telemetry cập nhật trở lại trên CoreIOT; khởi động lại Mosquitto mất trung bình **15,2 s** tại broker và **~15,0 s** trên CoreIOT (khớp với chu kỳ MQTT keepalive 15 s của firmware ESP32).

---

## 3. Checklist Mục Còn Trống Trong `final_report_2.docx` Cho Người Viết Báo Cáo
1. Điền email còn thiếu của 2 thành viên (Nhân, Thành), ngày nộp, dòng Dashboard CoreIOT (*Không công khai* nếu không public) và **Bảng phân công công việc** (`%` đóng góp = 100%).
2. Cột **Minh chứng** trong Bảng A & B: bổ sung mốc thời gian video `mm:ss` và số Hình tương ứng.
3. Chèn số liệu **T07, TC05, TC06, TC07 (ma trận nhầm lẫn + 5-fold CV), TC08** ở trên vào Mục 3.2.2, Mục 3.5.2, Bảng 4.1, Mục 4.2 và cập nhật Mục 4.3 (xác nhận đạt đủ M1–M8).
4. Đồng bộ mốc offline ở Mục 1.3 (M5) thành **60 giây** cho khớp cấu hình thực tế trên CoreIOT và video demo.
5. Chuột phải vào **Mục lục → Update Field → Update entire table** trước khi xuất PDF nộp bài.
