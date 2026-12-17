import getpass
import json
import os
import time
from pathlib import Path
import paho.mqtt.client as mqtt


def _load_env_file(env_path: Path):
    if not env_path.is_file():
        return
    for raw in env_path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        os.environ.setdefault(key.strip(), val.strip().strip('"').strip("'"))


_load_env_file(Path(__file__).resolve().parents[1] / ".env")

# Thong tin broker (doc tu bien moi truong / .env)
BROKER_IP = os.getenv("CARCLOUD_MQTT_HOST", "127.0.0.1")
PORT = int(os.getenv("CARCLOUD_MQTT_PORT", "1883"))
USERNAME = os.getenv("CARCLOUD_MQTT_USER", "carcloud")
PASSWORD = os.getenv("CARCLOUD_MQTT_PASSWORD")
TOPIC_TELEMETRY = "carcloud/CAR01-MOTION/telemetry"

def on_connect(client, userdata, flags, rc, properties=None):
    if rc == 0:
        print(f"[OK] Da ket noi toi Mosquitto tai {BROKER_IP}:{PORT}")
        client.subscribe(TOPIC_TELEMETRY)
        print(f"[SUB] Da dang ky topic: {TOPIC_TELEMETRY}")
        print("[-] Dang doi ban tin telemetry tu YoloUNO...")
    else:
        print(f"[ERR] Ket noi that bai voi ma loi rc={rc}")

def on_message(client, userdata, msg):
    try:
        payload_str = msg.payload.decode('utf-8')
        data = json.loads(payload_str)
        print("\n" + "="*50)
        print(f"[NHAN TELEMETRY] Topic: {msg.topic}")
        print(f" - Device ID    : {data.get('device_id')}")
        print(f" - Gia toc (m/s2): ax={data.get('ax'):.2f}, ay={data.get('ay'):.2f}, az={data.get('az'):.2f}")
        print(f" - Con quay     : gx={data.get('gx'):.2f}, gy={data.get('gy'):.2f}, gz={data.get('gz'):.2f}")
        print(f" - Chuyen dong  : {'CO' if data.get('motion_event') else 'KHONG'}")
        print(f" - Trang thai LED: {'BAT' if data.get('led_on') else 'TAT'}")
        print(f" - FW Version   : {data.get('fw_version')}")
        print("="*50)
    except Exception as e:
        print(f"[ERR] Loi giai ma JSON: {e}")

if __name__ == "__main__":
    # Khoi tao client tuong thich ca paho-mqtt v1 va v2
    try:
        client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="test_sub_client")
    except AttributeError:
        client = mqtt.Client(client_id="test_sub_client")

    password = PASSWORD
    if USERNAME and password is None:
        password = getpass.getpass(f"Mat khau MQTT cho {USERNAME}: ")

    if USERNAME:
        client.username_pw_set(USERNAME, password)
    client.on_connect = on_connect
    client.on_message = on_message

    print(f"Dang ket noi toi broker {BROKER_IP}:{PORT}...")
    try:
        client.connect(BROKER_IP, PORT, 60)
        client.loop_forever()
    except KeyboardInterrupt:
        print("\nDung chuong trinh.")
        client.disconnect()
    except Exception as ex:
        print(f"\n[ERR] Khong the ket noi broker: {ex}")
        print("Luu y: Kiem tra Mosquitto da bat chua, va xem dia chi IP LAN hop le.")
