import json
import math
import os
import sqlite3
from contextlib import closing
from datetime import datetime
from getpass import getpass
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

BROKER_IP = os.getenv("CARCLOUD_MQTT_HOST", "127.0.0.1")
BROKER_PORT = int(os.getenv("CARCLOUD_MQTT_PORT", "1883"))

MOTION_TOPIC = "carcloud/CAR01-MOTION/ai"
CABIN_TOPIC = "tele/CAR01-CABIN/SENSOR"

# Để None nếu mỗi bản tin Cabin chỉ có một trường Temperature.
# Nếu có nhiều cảm biến, điền tên nhóm cảm biến theo JSON thực tế.
CABIN_SENSOR_KEY = None

CABIN_OPEN_C = 30
CABIN_CLOSE_C = 29
NORMAL_MESSAGES_TO_CLOSE = 2

DB_PATH = Path(__file__).resolve().with_name("events.db")
MOTION_SEVERITY = {"WARNING_SHAKE": 1, "ACCIDENT_IMPACT": 2}

SCHEMA = """
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY,
    node TEXT NOT NULL,
    event_type TEXT NOT NULL,
    started_at TEXT NOT NULL,
    ended_at TEXT,
    peak_value REAL,
    peak_label TEXT
);

CREATE UNIQUE INDEX IF NOT EXISTS one_open_event
ON events(node, event_type)
WHERE ended_at IS NULL;
"""


def record_event(db, node, event_type, active, *, value=None, label=None):
    now = datetime.now().astimezone().isoformat(timespec="seconds")

    with db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute(
            """
            SELECT id, peak_value, peak_label
            FROM events
            WHERE node = ? AND event_type = ? AND ended_at IS NULL
            """,
            (node, event_type),
        ).fetchone()

        if row is None:
            if active:
                cursor = db.execute(
                    """
                    INSERT INTO events
                        (node, event_type, started_at, peak_value, peak_label)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (node, event_type, now, value, label),
                )
                print(f"[OPEN] #{cursor.lastrowid} {node} {event_type} {label or value}")
            return

        event_id, peak_value, peak_label = row

        if not active:
            db.execute(
                "UPDATE events SET ended_at = ? WHERE id = ?",
                (now, event_id),
            )
            print(f"[CLOSE] #{event_id} {node} {event_type}")
        elif value is not None and (peak_value is None or value > peak_value):
            db.execute(
                "UPDATE events SET peak_value = ? WHERE id = ?",
                (value, event_id),
            )
            print(f"[PEAK] #{event_id} Cabin: {value:.1f} °C")
        elif label is not None and MOTION_SEVERITY[label] > MOTION_SEVERITY.get(peak_label, 0):
            db.execute(
                "UPDATE events SET peak_label = ? WHERE id = ?",
                (label, event_id),
            )
            print(f"[PEAK] #{event_id} Motion: {label}")


def read_cabin_temperature(data):
    # Ngưỡng trong file này được tính theo °C.
    if data.get("TempUnit", "C") != "C":
        raise ValueError("Cabin phải gửi nhiệt độ theo °C")

    if CABIN_SENSOR_KEY is not None:
        sensor = data.get(CABIN_SENSOR_KEY)
        if not isinstance(sensor, dict):
            raise ValueError(f"Không tìm thấy nhóm cảm biến {CABIN_SENSOR_KEY}")
        candidates = [sensor.get("Temperature")]
    else:
        candidates = []
        if "Temperature" in data:
            candidates.append(data["Temperature"])

        for sensor in data.values():
            if isinstance(sensor, dict) and "Temperature" in sensor:
                candidates.append(sensor["Temperature"])

    if len(candidates) != 1:
        raise ValueError("Cần đúng một trường Temperature. Kiểm tra JSON Cabin")

    value = candidates[0]
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError("Temperature phải là một số")
    if not math.isfinite(value):
        raise ValueError("Temperature không hợp lệ")

    return float(value)


def on_connect(client, state, flags, reason_code, properties):
    state["normal_count"] = 0

    if reason_code != 0:
        print(f"[MQTT] Kết nối thất bại: {reason_code}")
        return

    client.subscribe([(MOTION_TOPIC, 0), (CABIN_TOPIC, 0)])
    print(f"[MQTT] Đang nghe {MOTION_TOPIC}")
    print(f"[MQTT] Đang nghe {CABIN_TOPIC}")


def on_message(client, state, msg):
    # Bỏ bản tin cũ mà broker gửi lại ngay lúc subscribe.
    if msg.retain:
        return

    db = state["db"]

    try:
        data = json.loads(msg.payload)
        if not isinstance(data, dict):
            raise ValueError("Payload phải là một JSON object")

        if msg.topic == MOTION_TOPIC:
            label = data.get("label")

            if label == "NORMAL":
                state["normal_count"] += 1
                if state["normal_count"] == NORMAL_MESSAGES_TO_CLOSE:
                    record_event(db, "CAR01-MOTION", "MOTION_ALERT", False)
            else:
                state["normal_count"] = 0
                if isinstance(label, str) and label in MOTION_SEVERITY:
                    record_event(
                        db, "CAR01-MOTION", "MOTION_ALERT", True, label=label
                    )

        elif msg.topic == CABIN_TOPIC:
            temperature = read_cabin_temperature(data)

            if temperature > CABIN_OPEN_C:
                record_event(
                    db, "CAR01-CABIN", "CABIN_OVERHEAT", True, value=temperature
                )
            elif temperature <= CABIN_CLOSE_C:
                record_event(db, "CAR01-CABIN", "CABIN_OVERHEAT", False)

    except (ValueError, sqlite3.Error) as error:
        print(f"[ERROR] {msg.topic}: {error}")


def main():
    env_password = os.getenv("CARCLOUD_MQTT_PASSWORD")
    if env_password is not None:
        username = os.getenv("CARCLOUD_MQTT_USER", "carcloud").strip()
        password = env_password if username else None
    else:
        username = input("MQTT username (Enter nếu broker không yêu cầu): ").strip()
        password = getpass("MQTT password: ") if username else None

    with closing(sqlite3.connect(DB_PATH, timeout=5)) as db:
        db.executescript(SCHEMA)
        print(f"[DB] {DB_PATH}")

        client = mqtt.Client(
            mqtt.CallbackAPIVersion.VERSION2,
            client_id="carcloud-n06-event-logger",
            userdata={"db": db, "normal_count": 0},
        )

        if username:
            client.username_pw_set(username, password)

        client.on_connect = on_connect
        client.on_message = on_message

        try:
            client.connect(BROKER_IP, BROKER_PORT, keepalive=60)
            client.loop_forever()
        except KeyboardInterrupt:
            print("\n[N06] Đã dừng ghi sự kiện.")
        except OSError as error:
            print(f"[MQTT] Không kết nối được {BROKER_IP}:{BROKER_PORT}: {error}")
        finally:
            client.disconnect()


if __name__ == "__main__":
    main()