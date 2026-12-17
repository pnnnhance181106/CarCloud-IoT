import csv
import math
import random
from pathlib import Path

CSV_FILE = Path(__file__).resolve().with_name("motion_dataset.csv")

def generate_samples():
    random.seed(42)
    rows = []

    # 1. NORMAL: Xe đứng yên hoặc chạy êm ái
    # Gia tốc az ~ 9.81 m/s2 (1g), ax/ay quanh 0, gyro quanh 0
    for _ in range(120):
        ax = random.gauss(0.1, 0.25)
        ay = random.gauss(-0.05, 0.25)
        az = random.gauss(9.81, 0.35)
        gx = random.gauss(0.01, 0.05)
        gy = random.gauss(0.01, 0.05)
        gz = random.gauss(0.0, 0.05)
        a_mag = math.sqrt(ax**2 + ay**2 + az**2)
        g_mag = math.sqrt(gx**2 + gy**2 + gz**2)
        rows.append([round(ax, 2), round(ay, 2), round(az, 2), round(gx, 2), round(gy, 2), round(gz, 2), round(a_mag, 3), round(g_mag, 3), "NORMAL"])

    # 2. WARNING_SHAKE: Xe đi vào đường gồ ghề / rung lắc liên tục / sóc nảy
    # ax, ay, az dao động mạnh, gyro quay nhanh
    for _ in range(120):
        ax = random.gauss(0.0, 2.5)
        ay = random.gauss(0.0, 2.5)
        az = random.gauss(9.81, 3.2)
        gx = random.gauss(0.0, 1.2)
        gy = random.gauss(0.0, 1.2)
        gz = random.gauss(0.0, 0.8)
        a_mag = math.sqrt(ax**2 + ay**2 + az**2)
        g_mag = math.sqrt(gx**2 + gy**2 + gz**2)
        rows.append([round(ax, 2), round(ay, 2), round(az, 2), round(gx, 2), round(gy, 2), round(gz, 2), round(a_mag, 3), round(g_mag, 3), "WARNING_SHAKE"])

    # 3. ACCIDENT_IMPACT: Va chạm mạnh / phanh gấp khẩn cấp / lật xe
    # Xung lực gia tốc cực lớn (> 18 m/s2 hoặc đổi hướng đột ngột)
    for _ in range(120):
        ax = random.choice([random.uniform(12.0, 25.0), random.uniform(-25.0, -12.0)])
        ay = random.choice([random.uniform(8.0, 20.0), random.uniform(-20.0, -8.0)])
        az = random.uniform(3.0, 25.0)
        gx = random.uniform(-3.5, 3.5)
        gy = random.uniform(-3.5, 3.5)
        gz = random.uniform(-3.5, 3.5)
        a_mag = math.sqrt(ax**2 + ay**2 + az**2)
        g_mag = math.sqrt(gx**2 + gy**2 + gz**2)
        rows.append([round(ax, 2), round(ay, 2), round(az, 2), round(gx, 2), round(gy, 2), round(gz, 2), round(a_mag, 3), round(g_mag, 3), "ACCIDENT_IMPACT"])

    with open(CSV_FILE, mode="w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["ax", "ay", "az", "gx", "gy", "gz", "a_mag", "g_mag", "label"])
        writer.writerows(rows)

    print(f"[OK] Đã tạo thành công {len(rows)} mẫu cảm biến chuẩn vào '{CSV_FILE}'!")

if __name__ == "__main__":
    generate_samples()
