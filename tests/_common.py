"""Tiện ích dùng chung cho các script kiểm thử TC05–TC08 của CarCloud."""

import getpass
import json
import math
import os
import queue
import time
from datetime import datetime
from pathlib import Path

TESTS_DIR = Path(__file__).resolve().parent
ROOT = TESTS_DIR.parent
RESULTS_DIR = TESTS_DIR / "results"

TOPIC_TELEMETRY = "carcloud/CAR01-MOTION/telemetry"
TOPIC_LED_STATUS = "carcloud/CAR01-MOTION/status/led"
GRAVITY = 9.8  # trùng với RuleChain CARCLOUD_MOTION_ALERT


def load_env():
    env_path = ROOT / ".env"
    if not env_path.is_file():
        return
    for raw in env_path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        os.environ.setdefault(key.strip(), val.strip().strip('"').strip("'"))


load_env()


def stamp():
    return datetime.now().strftime("%Y%m%d_%H%M%S")


def result_path(name, ext="csv"):
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    return RESULTS_DIR / f"{name}_{stamp()}.{ext}"


def fmt_time(ts):
    return datetime.fromtimestamp(ts).strftime("%H:%M:%S.%f")[:-3]


def parse_hms(text, ref_ts):
    """Đổi 'HH:MM:SS' thành epoch, lấy ngày theo ref_ts."""
    try:
        t = datetime.strptime(text.strip(), "%H:%M:%S").time()
    except ValueError:
        return None
    ref = datetime.fromtimestamp(ref_ts)
    return ref.replace(hour=t.hour, minute=t.minute, second=t.second, microsecond=0).timestamp()


def ask_hms(prompt, ref_ts):
    """Hỏi một mốc giờ HH:MM:SS; Enter để bỏ qua (trả về None)."""
    while True:
        raw = input(prompt).strip()
        if not raw:
            return None
        ts = parse_hms(raw, ref_ts)
        if ts is not None:
            return ts
        print("  Sai định dạng. Nhập HH:MM:SS hoặc Enter để bỏ qua.")


def accel_mag(data):
    try:
        ax, ay, az = float(data["ax"]), float(data["ay"]), float(data["az"])
    except (KeyError, TypeError, ValueError):
        return None
    return math.sqrt(ax * ax + ay * ay + az * az)


def summarize(values):
    if not values:
        return None
    return {"n": len(values), "avg": sum(values) / len(values), "min": min(values), "max": max(values)}


def mqtt_settings():
    host = os.getenv("CARCLOUD_MQTT_HOST", "127.0.0.1")
    port = int(os.getenv("CARCLOUD_MQTT_PORT", "1883"))
    user = os.getenv("CARCLOUD_MQTT_USER", "carcloud")
    password = os.getenv("CARCLOUD_MQTT_PASSWORD")
    if user and password is None:
        password = getpass.getpass(f"Mật khẩu MQTT cho {user}: ")
    return host, port, user, password


class Feed:
    """Client MQTT chạy nền, đẩy sự kiện vào hàng đợi `q`.

    Phần tử trong q: ("msg", ts, topic, payload_dict) hoặc ("conn", ts, True/False).
    """

    def __init__(self, client_id, topics=(TOPIC_TELEMETRY,)):
        import paho.mqtt.client as mqtt

        self.mqtt = mqtt
        self.topics = list(topics)
        self.q = queue.Queue()
        self.connected = False
        self.error = None
        host, port, user, password = mqtt_settings()
        self.host, self.port = host, port
        self.client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=client_id)
        if user:
            self.client.username_pw_set(user, password)
        self.client.reconnect_delay_set(min_delay=1, max_delay=5)
        self.client.on_connect = self._on_connect
        self.client.on_disconnect = self._on_disconnect
        self.client.on_message = self._on_message

    def _on_connect(self, client, userdata, flags, reason_code, properties):
        if reason_code.is_failure:
            self.error = f"Broker từ chối kết nối: {reason_code}"
            print(f"[MQTT] {self.error}")
            return
        self.connected = True
        client.subscribe([(topic, 0) for topic in self.topics])
        self.q.put(("conn", time.time(), True))

    def _on_disconnect(self, client, userdata, flags, reason_code, properties):
        self.connected = False
        self.q.put(("conn", time.time(), False))

    def _on_message(self, client, userdata, msg):
        ts = time.time()
        if msg.retain:
            return
        try:
            payload = json.loads(msg.payload)
        except (ValueError, UnicodeError):
            return
        if isinstance(payload, dict):
            self.q.put(("msg", ts, msg.topic, payload))

    def start(self):
        self.client.connect_async(self.host, self.port, keepalive=30)
        self.client.loop_start()

    def stop(self):
        self.client.loop_stop()
        try:
            self.client.disconnect()
        except Exception:
            pass

    def drain(self):
        while True:
            try:
                self.q.get_nowait()
            except queue.Empty:
                return
