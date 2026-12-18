"""TC07 – Đánh giá mô hình AI Random Forest (T09, M8).

  python tests/tc07_ai_eval.py

Huấn luyện lại trong bộ nhớ với đúng tham số của ai/train_model.py (không ghi đè file .pkl),
chia 80/20 (random_state=42, stratify), in classification report + ma trận nhầm lẫn,
thêm cross-validation 5 fold, và chấm cả file ai/motion_ai_model.pkl đang dùng.
"""

import csv
import sys

import joblib
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import accuracy_score, classification_report, confusion_matrix
from sklearn.model_selection import StratifiedKFold, cross_val_score, train_test_split

from _common import ROOT, result_path

FEATURES = ["ax", "ay", "az", "gx", "gy", "gz", "a_mag", "g_mag"]


def make_model():
    return RandomForestClassifier(n_estimators=100, max_depth=8, min_samples_split=3, random_state=42)


def main():
    csv_path = ROOT / "ai" / "motion_dataset.csv"
    df = pd.read_csv(csv_path)
    X, y = df[FEATURES], df["label"]
    labels = sorted(y.unique())
    X_train, X_test, y_train, y_test = train_test_split(X, y, test_size=0.2, random_state=42, stratify=y)

    lines = [f"Tập dữ liệu: {len(df)} mẫu | huấn luyện {len(X_train)} | kiểm tra {len(X_test)}",
             "Phân bố nhãn: " + ", ".join(f"{k}={v}" for k, v in y.value_counts().sort_index().items()), ""]

    clf = make_model().fit(X_train, y_train)
    pred = clf.predict(X_test)
    lines += [f"[Huấn luyện lại trong bộ nhớ] Accuracy = {accuracy_score(y_test, pred) * 100:.2f}%", "",
              classification_report(y_test, pred, digits=2)]
    matrix = confusion_matrix(y_test, pred, labels=labels)
    lines += ["Ma trận nhầm lẫn (hàng = thực tế, cột = dự đoán):", "          " + "  ".join(f"{l[:12]:>12}" for l in labels)]
    lines += [f"{label[:9]:<9} " + "  ".join(f"{v:>12}" for v in row) for label, row in zip(labels, matrix)]

    cv = cross_val_score(make_model(), X, y, cv=StratifiedKFold(5, shuffle=True, random_state=42))
    lines += ["", f"Cross-validation 5 fold: {cv.mean() * 100:.2f}% ± {cv.std() * 100:.2f}% ({', '.join(f'{v * 100:.1f}' for v in cv)})"]

    model_path = ROOT / "ai" / "motion_ai_model.pkl"
    if model_path.is_file():
        saved = joblib.load(model_path)["model"]
        saved_acc = accuracy_score(y_test, saved.predict(X_test[FEATURES]))
        lines += [f"File motion_ai_model.pkl hiện dùng, chấm trên cùng tập kiểm tra: {saved_acc * 100:.2f}%",
                  "(Nếu dataset đã thu thêm sau khi huấn luyện .pkl, hãy chạy lại ai/train_model.py để đồng bộ.)"]

    text = "\n".join(lines)
    print(text)
    txt_path = result_path("tc07_ai_eval", "txt")
    txt_path.write_text(text, encoding="utf-8")
    cm_path = result_path("tc07_confusion_matrix")
    with cm_path.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f)
        writer.writerow(["thuc_te \\ du_doan", *labels])
        for label, row in zip(labels, matrix):
            writer.writerow([label, *row])
    print(f"\nĐã xuất:\n  {txt_path}\n  {cm_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
