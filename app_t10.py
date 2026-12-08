import streamlit as st
import json
import time
import sqlite3

from contextlib import closing
from pathlib import Path
from collections import deque
import pandas as pd
import paho.mqtt.client as mqtt

from mqtt_config import load_mqtt_config

# ==========================================
# CẤU HÌNH HỆ THỐNG (bản cũ 1 node; bản chính là app_t10_B.py)
# ==========================================
BROKER_IP, PORT, USERNAME, PASSWORD = load_mqtt_config(interactive=False)

TOPIC_TELEMETRY   = "carcloud/CAR01-MOTION/telemetry"
TOPIC_LED_CONTROL = "carcloud/CAR01-MOTION/control/led"
TOPIC_LED_STATUS  = "carcloud/CAR01-MOTION/status/led"
TOPIC_AI_RESULT   = "carcloud/CAR01-MOTION/ai"

st.set_page_config(page_title="CarCloud - Local Dashboard (T09 & T10)", layout="wide", page_icon="🚗")

# ==========================================
# QUẢN LÝ DỮ LIỆU & MQTT CLIENT (CACHE)
# ==========================================
class MQTTManager:
    def __init__(self):
        self.connected = False
        self.last_update = None
        self.latest_data = {
            "ax": 0.0, "ay": 0.0, "az": 9.81,
            "gx": 0.0, "gy": 0.0, "gz": 0.0,
            "motion_event": False,
            "led_on": False,
            "device_id": "CAR01-MOTION"
        }
        self.ai_data = {
            "label": "NORMAL",
            "confidence": 0.95,
            "anomaly_score": 0.05,
            "model_type": "RandomForest_v1.0",
            "time_str": "Chờ dữ liệu..."
        }
        self.history = deque(maxlen=40)
        self.led_feedback = False

        try:
            self.client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="streamlit_carcloud_full")
        except AttributeError:
            self.client = mqtt.Client(client_id="streamlit_carcloud_full")

        self.connection_error = ""
        if USERNAME:
            self.client.username_pw_set(USERNAME, PASSWORD)
        self.client.on_connect = self.on_connect
        self.client.on_message = self.on_message
        self.client.on_disconnect = self.on_disconnect

    def on_connect(self, client, userdata, flags, rc, properties=None):
        if rc == 0:
            self.connected = True
            client.subscribe(TOPIC_TELEMETRY)
            client.subscribe(TOPIC_LED_STATUS)
            client.subscribe(TOPIC_AI_RESULT)
            print("[MQTT] Streamlit đã kết nối và subscribe các topic thành công!")
        else:
            self.connected = False

    def on_disconnect(self, client, userdata, rc, properties=None):
        self.connected = False

    def on_message(self, client, userdata, msg):
        try:
            payload = json.loads(msg.payload.decode('utf-8'))
            if msg.topic == TOPIC_TELEMETRY:
                self.latest_data = payload
                self.last_update = time.strftime("%H:%M:%S")
                if "led_on" in payload:
                    self.led_feedback = payload["led_on"]

                self.history.append({
                    "time": self.last_update,
                    "ax": payload.get("ax", 0.0),
                    "ay": payload.get("ay", 0.0),
                    "az": payload.get("az", 0.0),
                    "gx": payload.get("gx", 0.0),
                    "gy": payload.get("gy", 0.0),
                    "gz": payload.get("gz", 0.0),
                })

            elif msg.topic == TOPIC_LED_STATUS:
                if "led_on" in payload:
                    self.led_feedback = payload["led_on"]
                    self.latest_data["led_on"] = payload["led_on"]

            elif msg.topic == TOPIC_AI_RESULT:
                self.ai_data = payload

        except Exception as e:
            print(f"[ERR] Lỗi phân tích bản tin: {e}")

    def send_led_command(self, state: bool):
        payload = json.dumps({"state": state})
        self.client.publish(TOPIC_LED_CONTROL, payload)

    def start(self):
        if USERNAME and not PASSWORD:
            self.connection_error = "Chưa đặt CARCLOUD_MQTT_PASSWORD trong .env hoặc biến môi trường."
            return
        try:
            self.client.connect(BROKER_IP, PORT, 60)
            self.client.loop_start()
        except Exception as e:
            self.connection_error = str(e)
            print(f"[ERR] Không thể kết nối Mosquitto: {e}")

@st.cache_resource
def get_mqtt_manager():
    mgr = MQTTManager()
    mgr.start()
    return mgr

mqtt_mgr = get_mqtt_manager()

# ==========================================
# GIAO DIỆN STREAMLIT
# ==========================================
st.title("🚗 CarCloud - Giám Sát Local & AI Detect (T09 & T10)")
st.caption(f"Broker: **{BROKER_IP}:{PORT}** | Thiết bị: **CAR01-MOTION** | AI Model: **Random Forest (.pkl)**")

# 1. Trạng thái kết nối
status_col1, status_col2 = st.columns([2, 1])
with status_col1:
    if mqtt_mgr.connected:
        st.success(f"🟢 **Trạng thái Broker**: Đã kết nối Mosquitto LAN | Cập nhật lúc: **{mqtt_mgr.last_update or 'Đang chờ...'}**")
    else:
        detail = f" ({mqtt_mgr.connection_error})" if mqtt_mgr.connection_error else ""
        st.error(f"🔴 **Trạng thái Broker**: Mất kết nối tới {BROKER_IP}:{PORT}{detail}")

with status_col2:
    if st.button("🔄 Làm mới dữ liệu", use_container_width=True):
        st.rerun()

st.divider()

# 2. KHỐI HIỂN THỊ KẾT QUẢ AI LOCAL (T09)
st.subheader("🤖 Kết Quả Nhận Diện AI Local (Random Forest Model)")
ai_col1, ai_col2, ai_col3, ai_col4 = st.columns(4)

label = mqtt_mgr.ai_data.get("label", "NORMAL")
conf = mqtt_mgr.ai_data.get("confidence", 0.95) * 100
anom = mqtt_mgr.ai_data.get("anomaly_score", 0.05)

if label == "NORMAL":
    ai_col1.metric("Trạng thái xe (AI)", "🟢 BÌNH THƯỜNG", delta="Ổn định")
elif label == "WARNING_SHAKE":
    ai_col1.metric("Trạng thái xe (AI)", "🟡 ĐƯỜNG RUNG LẮC", delta="Cảnh báo", delta_color="inverse")
else:
    ai_col1.metric("Trạng thái xe (AI)", "🔴 VA CHẠM / SỰ CỐ", delta="Nguy hiểm", delta_color="inverse")

ai_col2.metric("Độ tin cậy mô hình", f"{conf:.1f}%")
ai_col3.metric("Điểm dị thường (Anomaly)", f"{anom:.2f}")
ai_col4.metric("Thời điểm AI suy luận", mqtt_mgr.ai_data.get("time_str", "N/A"))

st.divider()

# 3. ĐIỀU KHIỂN LED & PHẢN HỒI THỰC TẾ (T10)
st.subheader("💡 Điều Khiển LED Cảnh Báo (Kiểm Soát Local)")
ctrl_col1, ctrl_col2, ctrl_col3 = st.columns([1, 1, 2])

with ctrl_col1:
    if st.button("🟢 BẬT LED", use_container_width=True, type="primary"):
        mqtt_mgr.send_led_command(True)
        st.toast("Đã gửi lệnh BẬT LED tới YoloUNO...", icon="📤")
        time.sleep(0.3)
        st.rerun()

with ctrl_col2:
    if st.button("🔴 TẮT LED", use_container_width=True):
        mqtt_mgr.send_led_command(False)
        st.toast("Đã gửi lệnh TẮT LED tới YoloUNO...", icon="📤")
        time.sleep(0.3)
        st.rerun()

with ctrl_col3:
    if mqtt_mgr.led_feedback:
        st.markdown("""
        <div style="background-color:#d4edda; border-left:6px solid #28a745; padding:12px; border-radius:4px;">
            <b style="color:#155724; font-size:18px;">💡 Trạng thái LED phần cứng: ĐANG BẬT (ON)</b>
            <br><small style="color:#155724;">(Xác nhận phản hồi từ topic carcloud/CAR01-MOTION/status/led)</small>
        </div>
        """, unsafe_allow_html=True)
    else:
        st.markdown("""
        <div style="background-color:#f8d7da; border-left:6px solid #dc3545; padding:12px; border-radius:4px;">
            <b style="color:#721c24; font-size:18px;">⚫ Trạng thái LED phần cứng: ĐANG TẮT (OFF)</b>
            <br><small style="color:#721c24;">(Xác nhận phản hồi từ topic carcloud/CAR01-MOTION/status/led)</small>
        </div>
        """, unsafe_allow_html=True)

st.divider()

# 4. CHỈ SỐ TELEMETRY THỜI GIAN THỰC
st.subheader("📊 Số Đo Cảm Biến MPU6050")
m1, m2, m3, m4 = st.columns(4)
m1.metric("Gia tốc X (ax)", f"{mqtt_mgr.latest_data.get('ax', 0.0):.2f} m/s²")
m2.metric("Gia tốc Y (ay)", f"{mqtt_mgr.latest_data.get('ay', 0.0):.2f} m/s²")
m3.metric("Gia tốc Z (az)", f"{mqtt_mgr.latest_data.get('az', 9.81):.2f} m/s²")
m4.metric("Motion Flag", "🚨 Đang rung lắc" if mqtt_mgr.latest_data.get("motion_event") else "🟢 Yên tĩnh")

g1, g2, g3, g4 = st.columns(4)
g1.metric("Con quay X (gx)", f"{mqtt_mgr.latest_data.get('gx', 0.0):.2f} rad/s")
g2.metric("Con quay Y (gy)", f"{mqtt_mgr.latest_data.get('gy', 0.0):.2f} rad/s")
g3.metric("Con quay Z (gz)", f"{mqtt_mgr.latest_data.get('gz', 0.0):.2f} rad/s")
g4.metric("Firmware", f"v{mqtt_mgr.latest_data.get('fw_version', '0.1.0')}")

st.divider()

# 5. BIỂU ĐỒ THỜI GIAN THỰC
st.subheader("📈 Đồ Thị Dao Động Thời Gian Thực")
if len(mqtt_mgr.history) > 0:
    df = pd.DataFrame(list(mqtt_mgr.history))
    chart_tab1, chart_tab2 = st.tabs(["Gia tốc (ax, ay, az)", "Con quay (gx, gy, gz)"])
    with chart_tab1:
        st.line_chart(df.set_index("time")[["ax", "ay", "az"]])
    with chart_tab2:
        st.line_chart(df.set_index("time")[["gx", "gy", "gz"]])
else:
    st.info("Đang chờ các gói tin telemetry đầu tiên từ YoloUNO...")

#bảng lịch sử và nút tải csv 
st.divider()
st.subheader("📋 Lịch sử sự kiện (N06)")

events_db = Path(__file__).resolve().with_name("events.db")

if not events_db.is_file():
    st.info("Chưa có events.db. Hãy chạy event_logger.py trước.")
else:
    try:
        # T10 chỉ đọc. event_logger.py tiếp tục ghi sự kiện.
        with closing(
            sqlite3.connect(events_db.as_uri() + "?mode=ro", uri=True, timeout=5)
        ) as conn:
            events = pd.read_sql_query(
                """
                SELECT id, node, event_type, started_at, ended_at,
                       peak_value, peak_label
                FROM events
                ORDER BY id DESC
                """,
                conn,
            )
    except (sqlite3.Error, pd.errors.DatabaseError) as error:
        st.warning(f"Chưa đọc được lịch sử sự kiện: {error}")
    else:
        if events.empty:
            st.info("Chưa ghi nhận sự kiện nào.")
        else:
            events["status"] = events["ended_at"].isna().map(
                {True: "Đang diễn ra", False: "Đã kết thúc"}
            )
            events["event_type"] = events["event_type"].replace({
                "MOTION_ALERT": "Rung bất thường",
                "CABIN_OVERHEAT": "Cabin quá nhiệt",
            })

            history = events.rename(columns={
                "id": "ID",
                "node": "Node",
                "event_type": "Sự kiện",
                "started_at": "Bắt đầu",
                "ended_at": "Kết thúc",
                "peak_value": "Nhiệt độ đỉnh (°C)",
                "peak_label": "Nhãn Motion cao nhất",
                "status": "Trạng thái",
            })

            st.dataframe(history, hide_index=True, use_container_width=True)
            st.download_button(
                label="Tải lịch sử CSV",
                data=history.to_csv(index=False).encode("utf-8-sig"),
                file_name="carcloud_events.csv",
                mime="text/csv",
            )

time.sleep(2)
st.rerun()
