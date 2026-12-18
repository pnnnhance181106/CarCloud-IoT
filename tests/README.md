# Hướng dẫn kiểm thử CarCloud (1 node Motion)

Tất cả lệnh chạy từ thư mục gốc `CarCloud/`. Script tự đọc `.env` (mật khẩu MQTT). Kết quả được xuất vào `tests/results/` (file `.csv` / `.txt`).

| Mã | Mục tiêu | Lệnh | Cần làm tay |
|---|---|---|---|
| TC02 | MPU6050 + nhãn AI | `python ai/ai_local.py` + dashboard | Quay video 3 tư thế |
| TC03 (Motion) | Chạy liên tục ≥ 10 phút | `python tests/test_sub.py` hoặc log broker | Để chạy 10 phút |
| TC04 | RPC LED (M3) | `python tests/tc04_rpc_logger.py` | Bấm Remote Indicator 20 lần |
| TC05 | Thời gian vượt ngưỡng → alarm (M4) | `python tests/tc05_alarm_logger.py` | Lắc mạnh 5–10 lần, đọc giờ alarm trên CoreIOT |
| TC06 | Phát hiện offline (M5) | `python tests/tc06_offline_logger.py` | Rút/cắm cáp USB 3 lần, đọc giờ alarm |
| TC07 | Độ chính xác AI (M8) | `python tests/tc07_ai_eval.py` | Không |
| TC08 | Restart Gateway/Broker (M6) | `python tests/tc08_restart.py --target gateway --runs 3` rồi `--target mosquitto` | Đọc giờ telemetry hiện lại trên CoreIOT (tùy chọn) |
| T07 | WebServer trên ESP32 | `python tests/t07_web_check.py --host <IP-ESP32>` | Quay video mở web |

## Ghi chú đo
- CoreIOT hiển thị thời gian theo giây, nên mọi độ trễ tính từ giờ CoreIOT có sai số ±1 s.
- Script ghi mốc tại broker bằng đồng hồ laptop; hãy dùng đồng hồ cùng laptop khi đọc giờ trên CoreIOT.
- TC06: mốc phát hiện offline phụ thuộc Inactivity timeout đã cấu hình trên CoreIOT (video đang nói 60 s).
- TC08 cần Docker Desktop chạy container `carcloud-mosquitto` và `carcloud-gateway`.
- Thứ tự gợi ý: T07 → TC05 → TC06 → TC08 gateway → TC08 mosquitto → TC07 (AI).
