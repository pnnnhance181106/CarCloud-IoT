"""Ghi log TC04 của CarCloud mà không phát lệnh MQTT."""

import argparse
import csv
import getpass
import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path

REQUEST = "carcloud/CAR01-MOTION/rpc/request/"
RESPONSE = "carcloud/CAR01-MOTION/rpc/response/"
FIELDS = (
    "luot", "request_id", "lenh", "gio_request_mqtt", "gio_response_mqtt",
    "do_tre_mqtt_ms", "led_on_phan_hoi", "ket_qua_phan_hoi", "led_thuc_te", "ghi_chu",
)


def local_time():
    return datetime.now().astimezone().isoformat(timespec="milliseconds")


def requested_state(payload):
    params = payload.get("params")
    if isinstance(params, dict):
        params = params.get("state")
    if type(params) is bool:
        return params
    state = payload.get("state")
    return state if type(state) is bool else None


class Capture:
    def __init__(self, raw_file, timeout_ms):
        self.raw_file = raw_file
        self.timeout_ms = timeout_ms
        self.requests = {}

    def on_message(self, client, userdata, message):
        if message.retain:
            return
        seen_ns = time.monotonic_ns()
        timestamp = local_time()
        body = message.payload.decode("utf-8", errors="replace")
        self.raw_file.write(json.dumps({
            "timestamp": timestamp, "topic": message.topic, "payload": body,
        }, ensure_ascii=False) + "\n")
        self.raw_file.flush()

        try:
            payload = json.loads(body)
        except ValueError:
            payload = None

        if message.topic.startswith(REQUEST):
            request_id = message.topic[len(REQUEST):]
            if not isinstance(payload, dict) or payload.get("method") != "setIndicator":
                return
            if request_id in self.requests:
                print(f"Request lặp ID {request_id}. Xem log gốc nếu cần.")
                return
            state = requested_state(payload)
            row = {
                "luot": len(self.requests) + 1,
                "request_id": request_id,
                "lenh": {True: "ON", False: "OFF", None: "Tham số lỗi"}[state],
                "gio_request_mqtt": timestamp,
                "ket_qua_phan_hoi": "Chưa nhận response",
            }
            self.requests[request_id] = (seen_ns, state, row)
            print(f"[{row['luot']:02}] {row['lenh']} | requestId={request_id}")
            return

        request_id = message.topic[len(RESPONSE):]
        if request_id not in self.requests:
            return
        sent_ns, state, row = self.requests[request_id]
        if "gio_response_mqtt" in row:
            return
        elapsed_ms = (seen_ns - sent_ns) / 1_000_000
        reported = payload.get("led_on") if isinstance(payload, dict) else None
        if elapsed_ms > self.timeout_ms:
            result = "Phản hồi quá thời gian chờ"
        elif state is None or type(reported) is not bool:
            result = "Payload không hợp lệ"
        elif reported != state:
            result = "led_on không khớp"
        else:
            result = "Phản hồi đúng"
        row.update(
            gio_response_mqtt=timestamp,
            do_tre_mqtt_ms=f"{elapsed_ms:.1f}",
            led_on_phan_hoi={True: "ON", False: "OFF"}.get(reported, "")
                if type(reported) is bool else "",
            ket_qua_phan_hoi=result,
        )
        print(f"     {result} | {elapsed_ms:.1f} ms | requestId={request_id}")

    def export(self, csv_path):
        with csv_path.open("w", newline="", encoding="utf-8-sig") as output:
            writer = csv.DictWriter(output, fieldnames=FIELDS)
            writer.writeheader()
            for _, _, row in self.requests.values():
                writer.writerow(row)


def _load_env_file(env_path: Path):
    if not env_path.is_file():
        return
    for raw in env_path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        os.environ.setdefault(key.strip(), val.strip().strip('"').strip("'"))


def main():
    _load_env_file(Path(__file__).resolve().parents[1] / ".env")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default=os.getenv("CARCLOUD_MQTT_HOST", "127.0.0.1"))
    parser.add_argument("--port", default=int(os.getenv("CARCLOUD_MQTT_PORT", "1883")), type=int)
    parser.add_argument("--user", default=os.getenv("CARCLOUD_MQTT_USER", "carcloud"))
    parser.add_argument("--timeout-ms", default=5000, type=int)
    args = parser.parse_args()
    if args.timeout_ms <= 0:
        parser.error("--timeout-ms phải lớn hơn 0")
    try:
        import paho.mqtt.client as mqtt
    except ImportError:
        parser.exit(1, 'Cài thư viện bằng py -3.12 -m pip install "paho-mqtt>=2,<3".\n')

    folder = Path.cwd() / ("TC04_" + datetime.now().strftime("%Y%m%d_%H%M%S_%f"))
    folder.mkdir()
    mqtt_password = os.environ.get("CARCLOUD_MQTT_PASSWORD")
    if mqtt_password is None:
        mqtt_password = getpass.getpass(f"Mật khẩu MQTT cho {args.user}: ")
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
    client.username_pw_set(args.user, mqtt_password)
    error = None
    stopping = False

    def on_connect(client, userdata, flags, reason_code, properties):
        nonlocal error
        if reason_code.is_failure:
            error = f"Broker từ chối kết nối: {reason_code}"
            return
        code, _ = client.subscribe([(REQUEST + "+", 0), (RESPONSE + "+", 0)])
        if code != mqtt.MQTT_ERR_SUCCESS:
            error = f"Không đăng ký được topic MQTT: {code}"

    def on_subscribe(client, userdata, mid, reason_codes, properties):
        nonlocal error
        if len(reason_codes) != 2 or any(code.is_failure for code in reason_codes):
            error = f"Broker từ chối một hoặc cả hai topic: {reason_codes}"
            return
        print("ĐANG GHI. Bắt đầu 20 lượt ON/OFF trên CoreIOT.")
        print("Chờ phản hồi hoặc hết timeout ở lượt cuối rồi nhấn Ctrl+C.")

    def on_disconnect(client, userdata, flags, reason_code, properties):
        nonlocal error
        if not stopping and error is None:
            error = f"Mất kết nối MQTT: {reason_code}. Kết quả chỉ gồm phần đã ghi."

    raw_path = folder / "TC04_mqtt.jsonl"
    csv_path = folder / "TC04_ket_qua.csv"
    with raw_path.open("w", encoding="utf-8") as raw_file:
        capture = Capture(raw_file, args.timeout_ms)
        client.on_connect = on_connect
        client.on_subscribe = on_subscribe
        client.on_disconnect = on_disconnect
        client.on_message = capture.on_message
        try:
            client.connect(args.host, args.port, keepalive=60)
            while error is None:
                code = client.loop(timeout=1.0)
                if code != mqtt.MQTT_ERR_SUCCESS and error is None:
                    error = f"MQTT: {mqtt.error_string(code)}"
        except KeyboardInterrupt:
            pass
        except OSError as exc:
            error = f"Không kết nối được {args.host}:{args.port}: {exc}"
        finally:
            stopping = True
            client.disconnect()
            capture.export(csv_path)
    if error:
        print(error, file=sys.stderr)
    valid = sum(row["ket_qua_phan_hoi"] == "Phản hồi đúng" for _, _, row in capture.requests.values())
    total = len(capture.requests)
    print(f"Đã ghi {total}/20 request dự kiến. Response đúng trong log: {valid}/{total}.")
    print(f"Đã xuất {raw_path}\nĐã xuất {csv_path}")
    return 1 if error else 0


if __name__ == "__main__":
    sys.exit(main())
