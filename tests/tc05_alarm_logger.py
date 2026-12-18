"""TC05 – Đo thời gian từ lúc dữ liệu vượt ngưỡng đến lúc alarm HIGH_VIBRATION (M4 ≤ 5 s).

Cách dùng (1 node Motion là đủ):
  1. Chạy:  python tests/tc05_alarm_logger.py
  2. Lắc mạnh Node 2 khoảng 5–10 lần, mỗi lần cách nhau >= 15 s (chờ alarm Cleared rồi lắc tiếp).
  3. Nhấn Ctrl+C. Script hỏi giờ alarm trên CoreIOT cho từng lần lắc rồi tính độ trễ.

Ngưỡng trùng RuleChain CARCLOUD_MOTION_ALERT: |sqrt(ax²+ay²+az²) − 9,8| > 3,0 m/s².
"""

import argparse
import csv
import queue
import sys

from _common import (
    GRAVITY, Feed, accel_mag, ask_hms, fmt_time, result_path, summarize,
)


class TriggerDetector:
    """Phát hiện sườn lên: mẫu đầu tiên vượt ngưỡng sau một chuỗi mẫu bình thường."""

    def __init__(self, threshold):
        self.threshold = threshold
        self.prev_over = False

    def update(self, magnitude):
        over = abs(magnitude - GRAVITY) > self.threshold
        edge = over and not self.prev_over
        self.prev_over = over
        return edge


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--threshold", type=float, default=3.0, help="Ngưỡng |a-9.8| (m/s²), mặc định 3.0")
    parser.add_argument("--target-s", type=float, default=5.0, help="Mục tiêu M4 (giây), mặc định 5")
    args = parser.parse_args()

    feed = Feed("carcloud-tc05")
    feed.start()
    detector = TriggerDetector(args.threshold)
    events = []
    telemetry_path = result_path("tc05_telemetry")

    print(f"ĐANG GHI (ngưỡng {args.threshold} m/s²). Lắc mạnh Node 2, xong nhấn Ctrl+C.")
    with telemetry_path.open("w", newline="", encoding="utf-8-sig") as raw:
        writer = csv.writer(raw)
        writer.writerow(["epoch_ms", "gio", "ax", "ay", "az", "a_mag", "lech_so_voi_9.8",
                         "motion_event", "alert_level", "vuot_nguong_dau_tien"])
        try:
            while True:
                try:
                    item = feed.q.get(timeout=1)
                except queue.Empty:
                    if feed.error:
                        break
                    continue
                if item[0] == "conn":
                    print("[MQTT] " + ("Đã kết nối broker." if item[2] else "Mất kết nối broker."))
                    continue
                _, ts, _topic, data = item
                magnitude = accel_mag(data)
                if magnitude is None:
                    continue
                edge = detector.update(magnitude)
                writer.writerow([int(ts * 1000), fmt_time(ts), data.get("ax"), data.get("ay"), data.get("az"),
                                 f"{magnitude:.2f}", f"{abs(magnitude - GRAVITY):.2f}",
                                 data.get("motion_event"), data.get("alert_level"), int(edge)])
                raw.flush()
                if edge:
                    events.append({"ts": ts, "a_mag": magnitude})
                    print(f"[#{len(events):02}] VƯỢT NGƯỠNG lúc {fmt_time(ts)} | |A|={magnitude:.2f} m/s²")
        except KeyboardInterrupt:
            print()
    feed.stop()

    if not events:
        print("Chưa ghi được lần vượt ngưỡng nào. Hãy lắc mạnh hơn rồi chạy lại.")
        return 1

    print("\nNhập giờ trên CoreIOT (HH:MM:SS, xem cột 'Created time' của alarm / thời điểm telemetry). Enter = bỏ qua.")
    rows, alarm_delays, tele_delays = [], [], []
    for index, event in enumerate(events, 1):
        print(f"\nLần #{index}: vượt ngưỡng lúc {fmt_time(event['ts'])}")
        alarm_ts = ask_hms("  Giờ tạo alarm HIGH_VIBRATION trên CoreIOT: ", event["ts"])
        tele_ts = ask_hms("  Giờ telemetry tương ứng hiện trên CoreIOT (tùy chọn): ", event["ts"])
        alarm_s = alarm_ts - event["ts"] if alarm_ts else None
        tele_ms = (tele_ts - event["ts"]) * 1000 if tele_ts else None
        if alarm_s is not None:
            alarm_delays.append(alarm_s)
        if tele_ms is not None:
            tele_delays.append(tele_ms)
        rows.append({
            "lan": index, "gio_vuot_nguong_tai_broker": fmt_time(event["ts"]), "a_mag": f"{event['a_mag']:.2f}",
            "gio_alarm_coreiot": alarm_ts and fmt_time(alarm_ts)[:8] or "",
            "thoi_gian_den_alarm_s": f"{alarm_s:.1f}" if alarm_s is not None else "",
            "gio_telemetry_coreiot": tele_ts and fmt_time(tele_ts)[:8] or "",
            "do_tre_telemetry_ms": f"{tele_ms:.0f}" if tele_ms is not None else "",
            "dat_M4": ("Đạt" if alarm_s <= args.target_s else "Không đạt") if alarm_s is not None else "",
        })

    out = result_path("tc05_ket_qua")
    with out.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)

    print("\n===== TỔNG KẾT TC05 =====")
    stats = summarize(alarm_delays)
    if stats:
        passed = sum(d <= args.target_s for d in alarm_delays)
        print(f"Thời gian đến alarm (Bảng 4.1 dòng 11): {stats['n']} lần | TB {stats['avg']:.1f} s | "
              f"Min {stats['min']:.1f} / Max {stats['max']:.1f} s | Đạt ≤ {args.target_s:g}s: {passed}/{stats['n']}")
        print("Lưu ý: CoreIOT chỉ hiển thị đến giây nên sai số ±1 s.")
    stats = summarize(tele_delays)
    if stats:
        print(f"Độ trễ telemetry node→CoreIOT (Bảng 4.1 dòng 8): {stats['n']} lần | TB {stats['avg']:.0f} ms | "
              f"Min {stats['min']:.0f} / Max {stats['max']:.0f} ms (sai số ±1000 ms do CoreIOT hiển thị theo giây)")
    print(f"Đã xuất:\n  {telemetry_path}\n  {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
