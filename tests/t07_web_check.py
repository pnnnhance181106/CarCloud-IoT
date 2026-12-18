"""T07 – Kiểm thử WebServer chạy trên ESP32-S3 (Node 2).

  python tests/t07_web_check.py --host 192.168.x.x
  python tests/t07_web_check.py --host car01-motion.local --cycles 10

Kiểm tra: trang chủ, API trạng thái (độ trễ + đủ trường), điều khiển LED bật/tắt qua web,
và (nếu MQTT đang kết nối) trạng thái LED được đồng bộ về topic status/led.
Thêm --no-mqtt để bỏ qua bước MQTT (ví dụ khi demo offline).
"""

import argparse
import csv
import json
import sys
import time
import urllib.error
import urllib.request

from _common import TOPIC_LED_STATUS, Feed, fmt_time, result_path, summarize

REQUIRED_KEYS = ("device_id", "fw_version", "ip", "rssi", "mqtt_connected", "ax", "ay", "az",
                 "gx", "gy", "gz", "accel_mag", "gyro_mag", "motion_event", "alert_level", "led_on")


def request(method, url, payload=None, timeout=5):
    data = json.dumps(payload).encode() if payload is not None else None
    headers = {"Content-Type": "application/json"} if data else {}
    req = urllib.request.Request(url, data=data, method=method, headers=headers)
    start = time.perf_counter()
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        body = resp.read()
        status = resp.status
    return status, body, (time.perf_counter() - start) * 1000


def wait_led_status(feed, expected, seconds=3):
    deadline = time.time() + seconds
    while time.time() < deadline:
        try:
            item = feed.q.get(timeout=0.5)
        except Exception:
            continue
        if item[0] == "msg" and item[2] == TOPIC_LED_STATUS and item[3].get("led_on") is expected:
            return True
    return False


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--host", required=True, help="IP hoặc car01-motion.local")
    parser.add_argument("--cycles", type=int, default=5, help="Số chu kỳ bật/tắt LED")
    parser.add_argument("--polls", type=int, default=20, help="Số lần đọc /api/status")
    parser.add_argument("--no-mqtt", action="store_true")
    args = parser.parse_args()
    base = f"http://{args.host}"
    results = []

    def record(name, ok, detail="", ms=None):
        results.append({"kiem_tra": name, "ket_qua": "ĐẠT" if ok else ("BỎ QUA" if ok is None else "KHÔNG ĐẠT"),
                        "chi_tiet": detail, "ms": f"{ms:.0f}" if ms is not None else ""})
        print(f"[{results[-1]['ket_qua']:<9}] {name} {detail}")

    try:
        status, body, ms = request("GET", base + "/")
        html = body.decode("utf-8", errors="replace")
        record("GET / trả về trang web", status == 200 and "<html" in html.lower() and "T07" in html,
               f"HTTP {status}, {len(body)} byte", ms)
    except (urllib.error.URLError, OSError) as exc:
        record("GET / trả về trang web", False, f"Không kết nối được {base}: {exc}")
        print("Kiểm tra: laptop cùng Wi-Fi với board, dùng http:// và đúng IP trong Serial Monitor.")
        return 2

    latencies, last_status = [], None
    for _ in range(args.polls):
        try:
            code, body, ms = request("GET", base + "/api/status")
            last_status = json.loads(body)
            latencies.append(ms)
        except (urllib.error.URLError, OSError, ValueError):
            pass
        time.sleep(0.3)
    stats = summarize(latencies)
    record(f"GET /api/status x{args.polls}", stats is not None and stats["n"] == args.polls,
           f"thành công {len(latencies)}/{args.polls}" + (f", TB {stats['avg']:.0f} ms, max {stats['max']:.0f} ms" if stats else ""))
    missing = [k for k in REQUIRED_KEYS if last_status is None or k not in last_status]
    record("API trả đủ các trường cảm biến/trạng thái", not missing, f"thiếu: {missing}" if missing else "")
    mqtt_online = bool(last_status and last_status.get("mqtt_connected"))
    print(f"        (MQTT trên ESP32: {'đã kết nối' if mqtt_online else 'offline – chế độ cục bộ'})")

    feed = None
    use_mqtt = mqtt_online and not args.no_mqtt
    if use_mqtt:
        feed = Feed("carcloud-t07-check", topics=(TOPIC_LED_STATUS,))
        feed.start()
        time.sleep(1.5)
        feed.drain()

    led_ok = sync_ok = 0
    led_ms, sync_total = [], 0
    for cycle in range(1, args.cycles + 1):
        for state in (True, False):
            try:
                feed and feed.drain()
                _, body, ms = request("POST", base + "/api/led", {"state": state})
                resp = json.loads(body)
                _, body2, _ = request("GET", base + "/api/status")
                actual = json.loads(body2).get("led_on")
                if resp.get("ok") and resp.get("led_on") is state and actual is state:
                    led_ok += 1
                    led_ms.append(ms)
                if use_mqtt:
                    sync_total += 1
                    sync_ok += 1 if wait_led_status(feed, state) else 0
            except (urllib.error.URLError, OSError, ValueError):
                pass
            time.sleep(0.3)
    total = args.cycles * 2
    stats = summarize(led_ms)
    record(f"Điều khiển LED qua web ({total} lệnh bật/tắt)", led_ok == total,
           f"đúng {led_ok}/{total}" + (f", độ trễ TB {stats['avg']:.0f} ms" if stats else ""))
    if use_mqtt:
        record("Đồng bộ trạng thái LED về MQTT (status/led)", sync_ok == sync_total, f"nhận {sync_ok}/{sync_total}")
    else:
        record("Đồng bộ trạng thái LED về MQTT (status/led)", None, "ESP32 offline MQTT hoặc dùng --no-mqtt")
    if feed:
        feed.stop()

    out = result_path("t07_web_ket_qua")
    with out.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=["kiem_tra", "ket_qua", "chi_tiet", "ms"])
        writer.writeheader()
        writer.writerows(results)
    failed = [r for r in results if r["ket_qua"] == "KHÔNG ĐẠT"]
    print(f"\nKết quả: {len(results) - len(failed)}/{len(results)} mục đạt hoặc bỏ qua. Đã xuất {out} ({fmt_time(time.time())})")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

