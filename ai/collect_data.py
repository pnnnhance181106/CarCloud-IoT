import getpass
import json
import os
import time
import csv
import math
from pathlib import Path
import paho.mqtt.client as mqtt

BASE_DIR = Path(__file__).resolve().parent


def _load_env_file(env_path: Path):
    if not env_path.is_file():
        return
    for raw in env_path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        os.environ.setdefault(key.strip(), val.strip().strip('"').strip("'"))


_load_env_file(BASE_DIR.parent / ".env")

# ==========================================
# CẤU HÌNH THU THẬP DỮ LIỆU
# ==========================================
BROKER_IP = os.getenv("CARCLOUD_MQTT_HOST", "127.0.0.1")
PORT = int(os.getenv("CARCLOUD_MQTT_PORT", "1883"))
USERNAME = os.getenv("CARCLOUD_MQTT_USER", "carcloud")
PASSWORD = os.getenv("CARCLOUD_MQTT_PASSWORD")
TOPIC_TELEMETRY = "carcloud/CAR01-MOTION/telemetry"
CSV_FILE = BASE_DIR / "motion_dataset.csv"
SAMPLES_PER_RECORD = 50

print("=" * 60)
print("🚗 CHƯƠNG TRÌNH THU THẬP DỮ LIỆU HUẤN LUYỆN (T09)")
print("=" * 60)
print("Chọn nhãn bạn muốn ghi:")
print(" [0] NORMAL       (Xe đứng yên / chạy êm ái)")
print(" [1] WARNING_SHAKE (Đường gồ ghề / rung lắc / ổ gà)")
print(" [2] ACCIDENT_IMPACT (Va chạm / đập mạnh / phanh gấp)")
choice = input("Nhập số nhãn (0, 1, hoặc 2): ").strip()

label_map = {"0": "NORMAL", "1": "WARNING_SHAKE", "2": "ACCIDENT_IMPACT"}
if choice not in label_map:
    print("[ERR] Lựa chọn không hợp lệ. Mặc định là 0 (NORMAL)")
    choice = "0"

target_label = label_map[choice]
print(f"\n--> BẮT ĐẦU THU THẬP CHO NHÃN: [{target_label}]")
print(f"--> Hãy thao tác board mạch YoloUNO theo trạng thái này...")

collected_samples = []

def on_connect(client, userdata, flags, rc, properties=None):
    if rc == 0:
        print(f"[OK] Đã kết nối Mosquitto ({BROKER_IP}:{PORT})")
        client.subscribe(TOPIC_TELEMETRY)
        print(f"[SUB] Đang lắng nghe {TOPIC_TELEMETRY}...")
    else:
        print(f"[ERR] Không thể kết nối broker rc={rc}")

def on_message(client, userdata, msg):
    global collected_samples
    try:
        data = json.loads(msg.payload.decode('utf-8'))
        ax = float(data.get('ax', 0.0))
        ay = float(data.get('ay', 0.0))
        az = float(data.get('az', 9.81))
        gx = float(data.get('gx', 0.0))
        gy = float(data.get('gy', 0.0))
        gz = float(data.get('gz', 0.0))

        # Tính độ lớn tổng hợp
        a_mag = math.sqrt(ax**2 + ay**2 + az**2)
        g_mag = math.sqrt(gx**2 + gy**2 + gz**2)

        collected_samples.append([ax, ay, az, gx, gy, gz, round(a_mag, 3), round(g_mag, 3), target_label])
        print(f"[{len(collected_samples)}/{SAMPLES_PER_RECORD}] ax={ax:.2f}, ay={ay:.2f}, az={az:.2f} | |A|={a_mag:.2f} m/s² -> {target_label}")

        if len(collected_samples) >= SAMPLES_PER_RECORD:
            print("\n[OK] Đã thu thập đủ số mẫu yêu cầu!")
            client.disconnect()
    except Exception as e:
        print(f"[ERR] Lỗi phân tích gói tin: {e}")

if __name__ == "__main__":
    try:
        client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="data_collector")
    except AttributeError:
        client = mqtt.Client(client_id="data_collector")

    password = PASSWORD
    if USERNAME and password is None:
        password = getpass.getpass(f"Mật khẩu MQTT cho {USERNAME}: ")

    if USERNAME:
        client.username_pw_set(USERNAME, password)
    client.on_connect = on_connect
    client.on_message = on_message

    try:
        client.connect(BROKER_IP, PORT, 60)
        client.loop_forever()
    except KeyboardInterrupt:
        print("\nDừng thu thập.")

    if len(collected_samples) > 0:
        file_exists = False
        try:
            with open(CSV_FILE, "r") as f:
                file_exists = True
        except FileNotFoundError:
            pass

        with open(CSV_FILE, mode="a", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            if not file_exists:
                writer.writerow(["ax", "ay", "az", "gx", "gy", "gz", "a_mag", "g_mag", "label"])
            writer.writerows(collected_samples)

        print(f"[XONG] Đã ghi thêm {len(collected_samples)} mẫu vào file '{CSV_FILE}'!")
    else:
        print("[!] Chưa thu thập được mẫu nào.")
