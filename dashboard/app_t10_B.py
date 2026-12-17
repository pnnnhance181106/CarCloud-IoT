import json
import math
import os
import sqlite3
import time
from collections import deque
from contextlib import closing
from pathlib import Path
from threading import Lock
from uuid import uuid4

import pandas as pd
import paho.mqtt.client as mqtt
import streamlit as st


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
PORT = int(os.getenv("CARCLOUD_MQTT_PORT", "1883"))
USERNAME = os.getenv("CARCLOUD_MQTT_USER", "carcloud")
PASSWORD = os.getenv("CARCLOUD_MQTT_PASSWORD")
TOPIC_MOTION = "carcloud/CAR01-MOTION/telemetry"
TOPIC_LED_CONTROL = "carcloud/CAR01-MOTION/control/led"
TOPIC_LED_STATUS = "carcloud/CAR01-MOTION/status/led"
TOPIC_AI = "carcloud/CAR01-MOTION/ai"
TOPIC_CABIN = os.getenv("CARCLOUD_CABIN_TOPIC", "tele/CAR01-CABIN/SENSOR")
CABIN_SENSOR = os.getenv("CARCLOUD_CABIN_SENSOR")
MOTION_MAX_AGE = float(os.getenv("CARCLOUD_MOTION_MAX_AGE", "15"))
CABIN_MAX_AGE = float(os.getenv("CARCLOUD_CABIN_MAX_AGE", "660"))
LED_TIMEOUT = 5
DB_PATH = Path(__file__).resolve().with_name("events.db")
AXES = ("ax", "ay", "az", "gx", "gy", "gz")
AI_LABELS = {
    "NORMAL": "Bình thường",
    "WARNING_SHAKE": "Rung bất thường",
    "ACCIDENT_IMPACT": "Rung mạnh",
}
EVENT_NAMES = {
    "MOTION_ALERT": "Rung bất thường",
    "CABIN_OVERHEAT": "Cabin quá nhiệt",
}


def number(value):
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value) if math.isfinite(value) else None
    return None


def cabin_reading(payload):
    if CABIN_SENSOR:
        candidates = [payload.get(CABIN_SENSOR)]
    else:
        candidates = [payload, *payload.values()]
    sensors = [
        item for item in candidates
        if isinstance(item, dict)
        and ("Temperature" in item or "Humidity" in item)
    ]
    if len(sensors) != 1:
        return None
    sensor = sensors[0]
    temperature = number(sensor.get("Temperature"))
    humidity = number(sensor.get("Humidity"))
    if str(payload.get("TempUnit", sensor.get("TempUnit", "C"))).upper() == "F":
        if temperature is not None:
            temperature = (temperature - 32) * 5 / 9
    if temperature is None and humidity is None:
        return None
    return {"temperature": temperature, "humidity": humidity}


class MQTTManager:
    def __init__(self):
        self.lock = Lock()
        self.online = False
        self.connection_error = ""
        self.motion = {}
        self.cabin = {}
        self.ai = {}
        self.received = {}
        self.history = deque(maxlen=40)
        self.led = None
        self.led_intent = None
        self.led_deadline = None
        self.led_message = ""

        self.client = mqtt.Client(
            mqtt.CallbackAPIVersion.VERSION2, client_id=f"carcloud-t10-{uuid4().hex[:10]}"
        )
        if USERNAME:
            self.client.username_pw_set(USERNAME, PASSWORD)
        self.client.on_connect = self.on_connect
        self.client.on_disconnect = self.on_disconnect
        self.client.on_message = self.on_message
        self.client.reconnect_delay_set(min_delay=1, max_delay=15)

    def start(self):
        if USERNAME and not PASSWORD:
            self.connection_error = "Chưa đặt CARCLOUD_MQTT_PASSWORD."
            return
        self.client.connect_async(BROKER_IP, PORT, keepalive=60)
        self.client.loop_start()

    def on_connect(self, client, userdata, flags, reason_code, properties):
        with self.lock:
            self.online = reason_code == 0
            self.connection_error = "" if self.online else str(reason_code)
        if reason_code == 0:
            client.subscribe([(topic, 0) for topic in (
                TOPIC_MOTION, TOPIC_CABIN, TOPIC_AI, TOPIC_LED_STATUS
            )])

    def on_disconnect(self, client, userdata, flags, reason_code, properties):
        with self.lock:
            self.online = False
            if self.led_deadline is not None:
                self.led_deadline = None
                self.led_message = "Mất kết nối khi đang chờ LED xác nhận."

    def on_message(self, client, userdata, msg):
        if msg.retain:
            return
        try:
            payload = json.loads(msg.payload)
        except (ValueError, UnicodeError):
            return
        if not isinstance(payload, dict):
            return

        now = time.time()
        with self.lock:
            if msg.topic == TOPIC_MOTION:
                axes = {axis: number(payload.get(axis)) for axis in AXES}
                if all(value is None for value in axes.values()):
                    return
                self.motion = {**payload, **axes}
                self.received["motion"] = now
                self.history.append({"time": pd.Timestamp(now, unit="s"), **axes})
                if isinstance(payload.get("led_on"), bool):
                    self.led = payload["led_on"]

            elif msg.topic == TOPIC_CABIN:
                reading = cabin_reading(payload)
                if reading is not None:
                    self.cabin = reading
                    self.received["cabin"] = now

            elif msg.topic == TOPIC_AI:
                if isinstance(payload.get("label"), str):
                    self.ai = payload
                    self.received["ai"] = now

            elif msg.topic == TOPIC_LED_STATUS and isinstance(payload.get("led_on"), bool):
                self.led = payload["led_on"]
                self.expire_led_command()
                if self.led_deadline is not None and self.led == self.led_intent:
                    self.led_deadline = None
                    self.led_message = "Motion đã xác nhận " + ("bật LED." if self.led else "tắt LED.")

    def expire_led_command(self):
        if self.led_deadline is not None and time.monotonic() >= self.led_deadline:
            self.led_deadline = None
            self.led_message = "Chưa nhận được xác nhận LED sau 5 giây."

    def send_led_command(self, state):
        with self.lock:
            self.expire_led_command()
            motion_time = self.received.get("motion")
            if (
                not self.online or motion_time is None
                or time.time() - motion_time > MOTION_MAX_AGE
                or self.led_deadline is not None
            ):
                return
            result = self.client.publish(TOPIC_LED_CONTROL, json.dumps({"state": state}))
            if result.rc != mqtt.MQTT_ERR_SUCCESS:
                self.led_message = "Không gửi được lệnh LED."
                return
            self.led_intent = state
            self.led_deadline = time.monotonic() + LED_TIMEOUT
            self.led_message = "Đang chờ Motion xác nhận lệnh " + ("bật." if state else "tắt.")

    def snapshot(self):
        with self.lock:
            self.expire_led_command()
            return {
                "online": self.online,
                "error": self.connection_error,
                "motion": self.motion.copy(),
                "cabin": self.cabin.copy(),
                "ai": self.ai.copy(),
                "received": self.received.copy(),
                "history": list(self.history),
                "led": self.led,
                "pending": self.led_deadline is not None,
                "led_message": self.led_message,
            }


@st.cache_resource
def get_mqtt_manager():
    manager = MQTTManager()
    manager.start()
    return manager


def reading_age(snapshot, device, maximum):
    last = snapshot["received"].get(device)
    fresh = snapshot["online"] and last is not None and time.time() - last <= maximum
    return fresh, time.strftime("%H:%M:%S", time.localtime(last)) if last else None


def show_data_status(fresh, last):
    if fresh:
        st.caption(f"🟢 Dữ liệu mới · {last}")
    elif last:
        st.caption(f"🟠 Dữ liệu cũ · Nhận lần cuối {last}")
    else:
        st.caption("⚪ Chưa nhận dữ liệu")


def metric_value(value, unit="", decimals=2):
    return f"{value:.{decimals}f} {unit}".strip() if value is not None else "—"


def render_motion(manager, snapshot):
    with st.container(key="motion_panel", border=True):
        st.subheader("Motion")
        st.caption("CAR01-MOTION · MPU6050")
        fresh, last = reading_age(snapshot, "motion", MOTION_MAX_AGE)
        show_data_status(fresh, last)

        motion = snapshot["motion"]
        ai = snapshot["ai"]
        ai_fresh, ai_last = reading_age(snapshot, "ai", MOTION_MAX_AGE)
        label = ai.get("label")
        st.markdown("**Nhận diện chuyển động · T09**")
        if not ai_fresh:
            st.caption(f"Nhãn AI đã cũ · {ai_last}" if ai_last else "Đang chờ nhãn AI")
        elif label == "ACCIDENT_IMPACT":
            st.error(AI_LABELS[label])
        elif label == "WARNING_SHAKE":
            st.warning(AI_LABELS[label])
        elif label == "NORMAL":
            st.success(AI_LABELS[label])
        else:
            st.info(f"Nhãn nhận được: {label}")
        if ai_last:
            confidence = number(ai.get("confidence"))
            score = number(ai.get("anomaly_score"))
            st.caption(
                f"Độ tin cậy {metric_value(confidence * 100 if confidence is not None else None, '%', 1)}"
                f" · Điểm dị thường {metric_value(score)} · Nhận lúc {ai_last}"
            )

        with st.container(border=True):
            st.markdown("**LED cảnh báo · T10**")
            led = snapshot["led"]
            if led is None:
                status = "Chưa nhận trạng thái"
            else:
                status = "Bật" if led else "Tắt"
                if not fresh:
                    status += " · Trạng thái gần nhất"
            st.write(f"LED: {status}")
            st.caption(snapshot["led_message"] or "Trạng thái được đọc từ node Motion.")
            disabled = not fresh or snapshot["pending"]
            on_col, off_col = st.columns(2)
            on_col.button(
                "Bật LED", key="led_on", type="primary", disabled=disabled,
                on_click=manager.send_led_command, args=(True,), use_container_width=True,
            )
            off_col.button(
                "Tắt LED", key="led_off", disabled=disabled,
                on_click=manager.send_led_command, args=(False,), use_container_width=True,
            )

        accel_tab, gyro_tab = st.tabs(["Gia tốc XYZ", "Tốc độ quay XYZ"])
        for tab, axes, unit in (
            (accel_tab, AXES[:3], "m/s²"),
            (gyro_tab, AXES[3:], "rad/s"),
        ):
            with tab:
                for column, axis in zip(st.columns(3), axes):
                    column.metric(axis.upper(), metric_value(motion.get(axis), unit))
                if snapshot["history"]:
                    readings = pd.DataFrame(snapshot["history"]).set_index("time")
                    st.line_chart(readings[list(axes)], height=180)
                else:
                    st.caption("Biểu đồ sẽ hiện khi Motion gửi mẫu đầu tiên.")

        if motion:
            flag = motion.get("motion_event")
            movement = {True: "Đang rung", False: "Yên tĩnh"}.get(
                flag if isinstance(flag, bool) else None, "—"
            )
            st.caption(f"Cờ Motion: {movement} · Firmware: {motion.get('fw_version', '—')}")


def render_cabin(snapshot):
    with st.container(key="cabin_panel", border=True):
        st.subheader("Cabin")
        st.caption("CAR01-CABIN · DHT20 qua Tasmota")
        fresh, last = reading_age(snapshot, "cabin", CABIN_MAX_AGE)
        show_data_status(fresh, last)

        cabin = snapshot["cabin"]
        temperature, humidity = st.columns(2)
        temperature.metric("Nhiệt độ", metric_value(cabin.get("temperature"), "°C", 1))
        humidity.metric("Độ ẩm", metric_value(cabin.get("humidity"), "%", 1))
        st.caption("Cảnh báo quá nhiệt được ghi trong Lịch sử sự kiện.")


@st.fragment(run_every="2s")
def render_live():
    manager = get_mqtt_manager()
    snapshot = manager.snapshot()
    with st.container(key="broker_panel", border=True):
        if snapshot["online"]:
            st.markdown("**🟢 Mosquitto đã kết nối**")
        else:
            st.markdown("**⚪ Chưa kết nối Mosquitto**")
        st.caption(snapshot["error"] or f"{BROKER_IP}:{PORT} · Mạng nội bộ")

    with st.container(key="devices"):
        motion, cabin = st.columns([3, 2], gap="medium")
        with motion:
            render_motion(manager, snapshot)
        with cabin:
            render_cabin(snapshot)


@st.fragment(run_every="5s")
def render_events():
    with st.container(key="events_panel", border=True):
        st.subheader("Lịch sử sự kiện · N06")
        if not DB_PATH.is_file():
            st.info("Chưa có events.db. Hãy chạy event_logger.py.")
            return

        try:
            with closing(sqlite3.connect(DB_PATH.as_uri() + "?mode=ro", uri=True, timeout=5)) as db:
                events = pd.read_sql_query(
                    """
                    SELECT id, node, event_type, started_at, ended_at,
                           peak_value, peak_label
                    FROM events ORDER BY id DESC
                    """,
                    db,
                )
        except (sqlite3.Error, pd.errors.DatabaseError) as error:
            st.warning(f"Chưa đọc được lịch sử sự kiện: {error}")
            return

        if events.empty:
            st.info("Chưa ghi nhận sự kiện nào.")
            return

        events["status"] = events["ended_at"].isna().map(
            {True: "Đang diễn ra", False: "Đã kết thúc"}
        )
        events["event_type"] = events["event_type"].replace(EVENT_NAMES)
        history = events.rename(columns={
            "id": "ID", "node": "Node", "event_type": "Sự kiện",
            "started_at": "Bắt đầu", "ended_at": "Kết thúc",
            "peak_value": "Nhiệt độ đỉnh (°C)", "peak_label": "Nhãn Motion cao nhất",
            "status": "Trạng thái",
        })
        st.dataframe(history, hide_index=True, use_container_width=True)
        st.download_button(
            "Tải lịch sử CSV",
            history.to_csv(index=False).encode("utf-8-sig"),
            file_name="carcloud_events.csv",
            mime="text/csv",
            on_click="ignore",
        )


def main():
    st.set_page_config(page_title="CarCloud · Giám sát hai node", layout="wide", page_icon="🚗")
    st.markdown("""
<style>
.cc-header{background:#142a45;color:#fff;border-radius:14px;padding:20px 24px}
.cc-header h1{color:#fff;font-size:clamp(1.8rem,4vw,2.5rem);margin:0;padding:0}
.cc-header p{color:#d8e8ff;margin:6px 0 0}
.st-key-motion_panel [data-testid="stMetricValue"],
.st-key-cabin_panel [data-testid="stMetricValue"]{font-size:clamp(1rem,2.3vw,1.75rem)}
@media (max-width:780px){
  .cc-header{padding:14px 16px}
  .st-key-devices [data-testid="stHorizontalBlock"]:has(> [data-testid="stColumn"] .st-key-motion_panel){
    flex-wrap:wrap
  }
  .st-key-devices [data-testid="stHorizontalBlock"]:has(> [data-testid="stColumn"] .st-key-motion_panel)
  > [data-testid="stColumn"]{width:100%;flex:1 1 100%;min-width:0}
}
</style>
<header class="cc-header"><h1>CarCloud</h1><p>Giám sát Motion và Cabin</p></header>
""", unsafe_allow_html=True)
    render_live()
    render_events()


if __name__ == "__main__":
    main()
