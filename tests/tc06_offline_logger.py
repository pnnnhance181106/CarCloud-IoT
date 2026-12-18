"""TC06 – Đo thời gian phát hiện node offline và thời gian node gửi lại dữ liệu (M5).

Cách dùng (1 node Motion):
  1. Chạy:  python tests/tc06_offline_logger.py
  2. Rút cáp USB Node 2, đợi alarm CARCLOUD_NODE_OFFLINE xuất hiện trên CoreIOT, ghi lại giờ.
  3. Cắm lại cáp (ghi lại giờ cắm), đợi node gửi dữ liệu và alarm chuyển Cleared. Lặp lại 3 lần.
  4. Nhấn Ctrl+C. Script hỏi các mốc giờ trên CoreIOT rồi tính kết quả.
"""

import argparse
import csv
import queue
import sys
import time

from _common import Feed, ask_hms, fmt_time, result_path, summarize


class OutageDetector:
    def __init__(self, gap_s):
        self.gap_s = gap_s
        self.last = None
        self.open = None

    def on_message(self, ts):
        """Trả về dict sự kiện (last_seen, resumed) khi node gửi lại sau một lần mất tín hiệu."""
        event = None
        if self.open is not None:
            event = {"last_seen": self.open["last_seen"], "resumed": ts}
            self.open = None
        self.last = ts
        return event

    def tick(self, now):
        """Trả về True ngay lúc phát hiện mất tín hiệu."""
        if self.last is not None and self.open is None and now - self.last > self.gap_s:
            self.open = {"last_seen": self.last}
            return True
        return False


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--gap", type=float, default=5.0, help="Khoảng im lặng (giây) coi là mất tín hiệu")
    args = parser.parse_args()

    feed = Feed("carcloud-tc06")
    feed.start()
    detector = OutageDetector(args.gap)
    outages = []

    print(f"ĐANG GIÁM SÁT. Mất tín hiệu quá {args.gap:g}s sẽ được ghi nhận. Xong nhấn Ctrl+C.")
    try:
        while True:
            try:
                item = feed.q.get(timeout=0.5)
            except queue.Empty:
                item = None
            now = time.time()
            if item is not None:
                if item[0] == "conn":
                    print("[MQTT] " + ("Đã kết nối broker." if item[2] else "Mất kết nối broker (bỏ qua giám sát)."))
                    if item[2]:
                        detector.last = item[1] if detector.last is not None else None
                    continue
                event = detector.on_message(item[1])
                if event:
                    outages.append(event)
                    gap = event["resumed"] - event["last_seen"]
                    print(f"[#{len(outages):02}] NODE GỬI LẠI lúc {fmt_time(event['resumed'])} "
                          f"(im lặng {gap:.1f}s kể từ bản tin cuối {fmt_time(event['last_seen'])})")
            if feed.connected and detector.tick(now):
                print(f"[!] MẤT TÍN HIỆU: bản tin cuối lúc {fmt_time(detector.open['last_seen'])}")
    except KeyboardInterrupt:
        print()
    feed.stop()

    if not outages:
        print("Chưa ghi được lần mất/khôi phục tín hiệu hoàn chỉnh nào.")
        return 1

    print("\nNhập giờ trên CoreIOT/thực tế (HH:MM:SS). Enter = bỏ qua.")
    rows, detect, clear, reconnect = [], [], [], []
    for index, ev in enumerate(outages, 1):
        print(f"\nLần #{index}: bản tin cuối {fmt_time(ev['last_seen'])}, gửi lại {fmt_time(ev['resumed'])}")
        created = ask_hms("  Giờ alarm CARCLOUD_NODE_OFFLINE được tạo: ", ev["last_seen"])
        cleared = ask_hms("  Giờ alarm chuyển Cleared: ", ev["last_seen"])
        plug = ask_hms("  Giờ cắm lại cáp USB: ", ev["last_seen"])
        d = created - ev["last_seen"] if created else None
        c = cleared - ev["resumed"] if cleared else None
        r = ev["resumed"] - plug if plug else None
        for lst, val in ((detect, d), (clear, c), (reconnect, r)):
            if val is not None:
                lst.append(val)
        rows.append({
            "lan": index, "ban_tin_cuoi": fmt_time(ev["last_seen"]), "gui_lai": fmt_time(ev["resumed"]),
            "mat_tin_hieu_s": f"{ev['resumed'] - ev['last_seen']:.1f}",
            "thoi_gian_phat_hien_offline_s": f"{d:.1f}" if d is not None else "",
            "thoi_gian_xoa_alarm_s": f"{c:.1f}" if c is not None else "",
            "thoi_gian_ket_noi_lai_s": f"{r:.1f}" if r is not None else "",
        })

    out = result_path("tc06_ket_qua")
    with out.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)

    print("\n===== TỔNG KẾT TC06 =====")
    for label, values in (("Thời gian phát hiện offline (Bảng 4.1 dòng 12)", detect),
                          ("Thời gian xóa alarm sau khi node hoạt động lại", clear),
                          ("Thời gian node kết nối lại sau khi cắm cáp", reconnect)):
        stats = summarize(values)
        if stats:
            print(f"{label}: {stats['n']} lần | TB {stats['avg']:.1f} s | Min {stats['min']:.1f} / Max {stats['max']:.1f} s")
    print("Lưu ý: CoreIOT hiển thị theo giây nên sai số ±1 s. Mốc phát hiện offline phụ thuộc Inactivity timeout đã cấu hình.")
    print(f"Đã xuất: {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
