import getpass
import json
import time
import math
import os
from pathlib import Path
import joblib
import pandas as pd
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
# CẤU HÌNH HỆ THỐNG (ĐỌC TỪ BIẾN MÔI TRƯỜNG / .env)
# ==========================================
BROKER_IP = os.getenv("CARCLOUD_MQTT_HOST", "127.0.0.1")
PORT = int(os.getenv("CARCLOUD_MQTT_PORT", "1883"))
USERNAME = os.getenv("CARCLOUD_MQTT_USER", "carcloud")
PASSWORD = os.getenv("CARCLOUD_MQTT_PASSWORD")

TOPIC_TELEMETRY = "carcloud/CAR01-MOTION/telemetry"
TOPIC_AI_RESULT = "carcloud/CAR01-MOTION/ai"
MODEL_FILE = BASE_DIR / "motion_ai_model.pkl"

ml_bundle = None
model = None
feature_names = ['ax', 'ay', 'az', 'gx', 'gy', 'gz', 'a_mag', 'g_mag']

def load_ml_model():
    global ml_bundle, model, feature_names
    if MODEL_FILE.is_file():
        try:
            ml_bundle = joblib.load(MODEL_FILE)
            model = ml_bundle["model"]
            feature_names = ml_bundle.get("feature_names", feature_names)
            print(f"[OK] Đã tải mô hình Machine Learning từ '{MODEL_FILE}'")
            print(f"     Các nhãn hỗ trợ: {ml_bundle.get('classes')}")
            return True
        except Exception as e:
            print(f"[ERR] Không thể đọc file model: {e}")
            return False
    else:
        print(f"[CẢNH BÁO] Chưa tìm thấy file '{MODEL_FILE}'.")
        print("          Hãy chạy: 'python ai/train_model.py' để huấn luyện và xuất file .pkl!")
        return False

def predict_ml(data):
    """
    Trích xuất đặc trưng và đưa vào mô hình Random Forest (.pkl)
    """
    ax = float(data.get('ax', 0.0))
    ay = float(data.get('ay', 0.0))
    az = float(data.get('az', 9.81))
    gx = float(data.get('gx', 0.0))
    gy = float(data.get('gy', 0.0))
    gz = float(data.get('gz', 0.0))

    a_mag = math.sqrt(ax**2 + ay**2 + az**2)
    g_mag = math.sqrt(gx**2 + gy**2 + gz**2)

    features = pd.DataFrame([{
        'ax': ax, 'ay': ay, 'az': az,
        'gx': gx, 'gy': gy, 'gz': gz,
        'a_mag': a_mag, 'g_mag': g_mag
    }])[feature_names]

    if model is not None:
        # Dự đoán bằng mô hình Random Forest thực thụ
        pred_label = model.predict(features)[0]
        probs = model.predict_proba(features)[0]
        confidence = float(max(probs))
    else:
        # Fallback logic nếu chưa có file .pkl
        if a_mag > 16.0:
            pred_label = "ACCIDENT_IMPACT"
            confidence = 0.95
        elif a_mag > 12.0 or a_mag < 7.5 or g_mag > 1.8:
            pred_label = "WARNING_SHAKE"
            confidence = 0.88
        else:
            pred_label = "NORMAL"
            confidence = 0.92

    # Tính Anomaly Score (0.0: Bình thường -> 1.0: Nguy hiểm cao)
    gravity_diff = abs(a_mag - 9.81)
    anomaly_score = min(1.0, (gravity_diff / 10.0) * 0.7 + (g_mag / 3.0) * 0.3)
    anomaly_score = round(anomaly_score, 2)
    confidence = round(confidence, 2)

    return pred_label, confidence, anomaly_score, round(a_mag, 2)

def on_connect(client, userdata, flags, rc, properties=None):
    if rc == 0:
        print(f"[OK] AI Local Engine đã kết nối Mosquitto ({BROKER_IP}:{PORT})")
        client.subscribe(TOPIC_TELEMETRY)
        print(f"[SUB] Đang lắng nghe: {TOPIC_TELEMETRY}")
        print(f"[PUB] Đang publish kết quả lên: {TOPIC_AI_RESULT}")
        print("[-] Đang chờ dữ liệu cảm biến để suy luận (Inference)...")
    else:
        print(f"[ERR] Kết nối thất bại rc={rc}")

def on_message(client, userdata, msg):
    try:
        data = json.loads(msg.payload.decode('utf-8'))
        label, confidence, anomaly_score, a_mag = predict_ml(data)
        current_time = time.strftime("%Y-%m-%d %H:%M:%S")

        ai_payload = {
            "device_id": data.get("device_id", "CAR01-MOTION"),
            "label": label,
            "confidence": confidence,
            "anomaly_score": anomaly_score,
            "a_mag": a_mag,
            "model_type": "RandomForest_v1.0",
            "timestamp": int(time.time() * 1000),
            "time_str": current_time
        }

        print(f"[RAW] {msg.topic} -> {data}")

        # Publish nhãn AI lên broker
        client.publish(TOPIC_AI_RESULT, json.dumps(ai_payload))

        # Hiển thị icon trực quan
        icon = "🟢" if label == "NORMAL" else ("🟡" if label == "WARNING_SHAKE" else "🔴")
        print(f"[{current_time}] {icon} NHÃN AI (Random Forest): {label:<16} | Tin cậy: {confidence*100:>3.0f}% | Điểm dị thường: {anomaly_score} | |A|: {a_mag} m/s²")

    except Exception as e:
        print(f"[ERR] Lỗi suy luận AI: {e}")

if __name__ == "__main__":
    print("=" * 65)
    print("🚗 KHỞI ĐỘNG MODULE AI LOCAL MACHINE LEARNING (T09 - RANDOM FOREST)")
    print("=" * 65)

    load_ml_model()

    try:
        client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="carcloud_ai_rf_detector")
    except AttributeError:
        client = mqtt.Client(client_id="carcloud_ai_rf_detector")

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
        print("\nDừng AI Engine.")
        client.disconnect()
    except Exception as e:
        print(f"\n[ERR] Lỗi kết nối: {e}")
