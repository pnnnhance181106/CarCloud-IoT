"""TC08 – Khởi động lại Gateway / Broker và đo thời gian hệ thống phục hồi (M6).

Cần: Docker Desktop đang chạy các container carcloud-mosquitto và carcloud-gateway, Node 2 đang gửi dữ liệu.

  python tests/tc08_restart.py --target gateway   --runs 3
  python tests/tc08_restart.py --target mosquitto --runs 3

Script tự chạy `docker restart`, rồi đo:
  - gateway_reconnect_s : từ lúc restart đến khi ThingsBoard gateway kết nối lại broker (đọc log Mosquitto)
  - node_resume_s       : (chỉ với --target mosquitto) từ lúc restart đến khi telemetry Node 2 về lại broker
  - coreiot_recovery_s  : (nhập tay, tùy chọn) đến khi telemetry mới xuất hiện lại trên CoreIOT
"""

import argparse
import csv
import re
import subprocess
import sys
import time

from _common import Feed, ask_hms, fmt_time, result_path, summarize

GATEWAY_LINE = re.compile(r"^(\d+): New client connected from \S+ as ThingsBoard gateway")


def docker(*cmd, timeout=120):
    return subprocess.run(["docker", *cmd], capture_output=True, text=True, encoding="utf-8",
                          errors="replace", timeout=timeout)


def gateway_reconnect_epoch(mosquitto_container, since_epoch):
    """Epoch (giây) sớm nhất mà ThingsBoard gateway kết nối lại broker kể từ since_epoch."""
    result = docker("logs", "--since", str(int(since_epoch)), mosquitto_container, timeout=30)
    epochs = []
    for line in (result.stdout + result.stderr).splitlines():
        match = GATEWAY_LINE.match(line.strip())
        if match and int(match.group(1)) >= int(since_epoch):
            epochs.append(int(match.group(1)))
    return min(epochs) if epochs else None


def wait_for_telemetry(feed, seconds=10):
    deadline = time.time() + seconds
    while time.time() < deadline:
        try:
            item = feed.q.get(timeout=1)
        except Exception:
            continue
        if item[0] == "msg":
            return True
    return False


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--target", choices=("gateway", "mosquitto"), required=True)
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument("--settle", type=float, default=25, help="Giây chờ hệ thống ổn định giữa các lần")
    parser.add_argument("--timeout", type=float, default=90, help="Giây chờ tối đa mỗi lần")
    parser.add_argument("--gateway-container", default="carcloud-gateway")
    parser.add_argument("--mosquitto-container", default="carcloud-mosquitto")
    args = parser.parse_args()

    container = args.gateway_container if args.target == "gateway" else args.mosquitto_container
    try:
        probe = docker("inspect", "-f", "{{.State.Running}}", container, timeout=20)
    except (OSError, subprocess.TimeoutExpired) as exc:
        print(f"Không chạy được docker: {exc}")
        return 2
    if probe.returncode != 0 or "true" not in probe.stdout.lower():
        print(f"Container '{container}' không chạy. Kiểm tra bằng: docker ps")
        return 2

    feed = Feed("carcloud-tc08")
    feed.start()
    rows, gw_times, node_times, cloud_times = [], [], [], []
    try:
        for run in range(1, args.runs + 1):
            print(f"\n=== Lần {run}/{args.runs}: restart {container} ===")
            feed.drain()
            if not wait_for_telemetry(feed, 15):
                print("Chưa thấy telemetry của Node 2 trên broker. Bật Node 2 rồi chạy lại.")
                return 3
            t_start = time.time()
            restart = docker("restart", container)
            t_done = time.time()
            if restart.returncode != 0:
                print(f"docker restart lỗi: {restart.stderr.strip()}")
                return 4
            print(f"Đã restart lúc {fmt_time(t_start)} (lệnh mất {t_done - t_start:.1f}s). Đang đo...")

            gateway_epoch, node_ts = None, None
            deadline = time.time() + args.timeout
            need_node = args.target == "mosquitto"
            while time.time() < deadline and (gateway_epoch is None or (need_node and node_ts is None)):
                while not feed.q.empty():
                    item = feed.q.get()
                    if item[0] == "msg" and item[1] > t_start and node_ts is None:
                        node_ts = item[1]
                if gateway_epoch is None:
                    gateway_epoch = gateway_reconnect_epoch(args.mosquitto_container, t_start)
                time.sleep(1)

            gw_s = gateway_epoch - int(t_start) if gateway_epoch is not None else None
            node_s = node_ts - t_start if (need_node and node_ts is not None) else None
            print(f"  Gateway kết nối lại broker: {'%.0f s' % gw_s if gw_s is not None else 'KHÔNG THẤY trong thời gian chờ'}")
            if need_node:
                print(f"  Telemetry Node 2 về lại broker: {'%.1f s' % node_s if node_s is not None else 'KHÔNG THẤY'}")

            cloud_ts = ask_hms("  Giờ telemetry mới đầu tiên hiện lại trên CoreIOT (HH:MM:SS, Enter bỏ qua): ", t_start)
            cloud_s = cloud_ts - t_start if cloud_ts else None
            for lst, val in ((gw_times, gw_s), (node_times, node_s), (cloud_times, cloud_s)):
                if val is not None:
                    lst.append(val)
            rows.append({
                "lan": run, "muc_tieu": args.target, "gio_restart": fmt_time(t_start),
                "lenh_restart_s": f"{t_done - t_start:.1f}",
                "gateway_ket_noi_lai_s": f"{gw_s:.0f}" if gw_s is not None else "",
                "node_gui_lai_s": f"{node_s:.1f}" if node_s is not None else "",
                "coreiot_phuc_hoi_s": f"{cloud_s:.0f}" if cloud_s is not None else "",
            })
            if run < args.runs:
                print(f"Chờ {args.settle:g}s cho hệ thống ổn định...")
                time.sleep(args.settle)
    except KeyboardInterrupt:
        print("\nĐã dừng sớm, xuất kết quả đã có.")
    finally:
        feed.stop()

    if not rows:
        return 1
    out = result_path(f"tc08_{args.target}")
    with out.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)

    print("\n===== TỔNG KẾT TC08 =====")
    for label, values in (("Gateway kết nối lại broker (s)", gw_times),
                          ("Telemetry Node 2 về lại broker (s)", node_times),
                          ("Telemetry hiện lại trên CoreIOT (s) – Bảng 4.1 dòng 13", cloud_times)):
        stats = summarize(values)
        if stats:
            print(f"{label}: {stats['n']} lần | TB {stats['avg']:.1f} | Min {stats['min']:.1f} / Max {stats['max']:.1f}")
    print(f"Đã xuất: {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
