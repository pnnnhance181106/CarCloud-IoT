import pandas as pd
import numpy as np
import joblib
from sklearn.ensemble import RandomForestClassifier
from sklearn.model_selection import train_test_split
from sklearn.metrics import classification_report, accuracy_score, confusion_matrix

CSV_FILE = "motion_dataset.csv"
MODEL_FILE = "motion_ai_model.pkl"

print("=" * 60)
print("🤖 HUẤN LUYỆN MÔ HÌNH RANDOM FOREST - CARCLOUD (T09)")
print("=" * 60)

try:
    df = pd.read_csv(CSV_FILE)
    print(f"[OK] Đã nạp tập dữ liệu: {len(df)} mẫu từ '{CSV_FILE}'")
except FileNotFoundError:
    print(f"[ERR] Không tìm thấy file '{CSV_FILE}'! Hãy chạy collect_data.py hoặc generate_sample_data.py trước.")
    exit(1)

# Kiểm tra phân bố các nhãn
print("\nPhân bố các nhãn trong dataset:")
print(df['label'].value_counts())

# Chuẩn bị tập đặc trưng (Features) và nhãn (Target)
feature_cols = ['ax', 'ay', 'az', 'gx', 'gy', 'gz', 'a_mag', 'g_mag']
X = df[feature_cols]
y = df['label']

# Chia dữ liệu Train (80%) và Test (20%)
X_train, X_test, y_train, y_test = train_test_split(X, y, test_size=0.2, random_state=42, stratify=y)
print(f"\nSố lượng mẫu huấn luyện: {len(X_train)} | Số lượng mẫu kiểm tra: {len(X_test)}")

# Khởi tạo và huấn luyện Random Forest
print("\nĐang huấn luyện RandomForestClassifier...")
clf = RandomForestClassifier(
    n_estimators=100,
    max_depth=8,
    min_samples_split=3,
    random_state=42
)
clf.fit(X_train, y_train)

# Đánh giá mô hình trên tập kiểm tra
y_pred = clf.predict(X_test)
acc = accuracy_score(y_test, y_pred)

print("=" * 60)
print(f"🎯 ĐỘ CHÍNH XÁC (ACCURACY): {acc * 100:.2f}%")
print("=" * 60)
print("\nBáo cáo chi tiết (Classification Report):")
print(classification_report(y_test, y_pred))

cm = confusion_matrix(y_test, y_pred, labels=clf.classes_)
cm_df = pd.DataFrame(
    cm,
    index=[f"True:{c}" for c in clf.classes_],
    columns=[f"Pred:{c}" for c in clf.classes_],
)
print("Ma trận nhầm lẫn (Confusion Matrix):")
print(cm_df)

# Lưu file mô hình .pkl
model_bundle = {
    "model": clf,
    "feature_names": feature_cols,
    "classes": list(clf.classes_)
}
joblib.dump(model_bundle, MODEL_FILE)
print("=" * 60)
print(f"[THÀNH CÔNG] Đã lưu file mô hình: '{MODEL_FILE}'")
print(f"Các nhãn được hỗ trợ: {clf.classes_}")
print("=" * 60)
