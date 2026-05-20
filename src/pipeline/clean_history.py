import re
import sys
import pandas as pd
from pathlib import Path
import sys
sys.stdout.reconfigure(encoding='utf-8') # tieng viet
import warnings
warnings.filterwarnings("ignore")

import os
os.environ["KMP_WARNINGS"] = "0"
os.environ["TF_CPP_MIN_LOG_LEVEL"] = "3"
# ===============================
#   FIX PYTHON PATH CHO ĐÚNG
# ===============================
ROOT = Path(__file__).resolve().parents[2]        # D:/thuctap
SRC_DIR = ROOT / "src"
sys.path.append(str(SRC_DIR))

# ===============================
#   IMPORT UTILS ĐÚNG CHUẨN
# ===============================
from utils.plate_utils import (
    clean_plate_text,
    plate_score,
    is_possible_vietnam_plate
)

# ===============================
#   ĐƯỜNG DẪN CHUẨN HOÁ
# ===============================

BASE_DIR = ROOT
INPUT_CSV = BASE_DIR / "outputs/pipeline_video/history.csv"
OUT_CSV = BASE_DIR / "outputs/pipeline_video/history_clean.csv"

# ===============================
#   CẤU HÌNH LỌC
# ===============================

MIN_DETECT_CONF = 0.50
MIN_OCR_CONF = 0.75
MIN_PLATE_LEN = 8
MAX_PLATE_LEN = 9
GROUP_TIME_GAP_SEC = 2.0
CENTER_DISTANCE_THRESHOLD = 120


# ===============================
#   HÀM CHUẨN HOÁ
# ===============================

def normalize_plate(text):
    if pd.isna(text):
        return ""

    text = str(text).upper().strip()
    text = text.replace(" ", "").replace("-", "").replace(".", "").replace("·", "")
    text = re.sub(r"[^A-Z0-9]", "", text)
    return text


def format_plate_display(plate):
    plate = normalize_plate(plate)
    if len(plate) == 8:
        return f"{plate[:3]}-{plate[3:6]}.{plate[6:]}"
    if len(plate) == 9:
        return f"{plate[:4]}-{plate[4:7]}.{plate[7:]}"
    return plate


# ===============================
#   BỘ LỌC BIỂN SỐ
# ===============================

def is_good_plate_candidate(row):
    plate = normalize_plate(row.get("pred_text", ""))

    if plate == "":
        return False

    if not (MIN_PLATE_LEN <= len(plate) <= MAX_PLATE_LEN):
        return False

    if float(row.get("detect_confidence", 0)) < MIN_DETECT_CONF:
        return False

    if float(row.get("ocr_confidence", 0)) < MIN_OCR_CONF:
        return False

    if str(row.get("is_valid_vn_plate", "")).lower() != "true":
        return False

    return True


# ===============================
#   CHẤT LƯỢNG
# ===============================

def compute_quality_score(row):
    plate = normalize_plate(row["pred_text"])
    det_conf = float(row.get("detect_confidence", 0))
    ocr_conf = float(row.get("ocr_confidence", 0))
    len_score = 1.0 if 8 <= len(plate) <= 9 else 0.0

    return ocr_conf * 0.5 + det_conf * 0.4 + len_score * 0.1


# ===============================
#   GỘP THEO THỜI GIAN + VỊ TRÍ
# ===============================

def assign_groups_by_time_and_position(filtered_df):

    filtered_df["center_x"] = (filtered_df["x1"] + filtered_df["x2"]) / 2
    filtered_df["center_y"] = (filtered_df["y1"] + filtered_df["y2"]) / 2

    groups = []
    group_ids = []

    for _, row in filtered_df.iterrows():
        current_time = float(row["time_sec"])
        cx = float(row["center_x"])
        cy = float(row["center_y"])

        assigned_group = None

        for group in groups:
            dt = abs(current_time - group["last_time"])
            dx = abs(cx - group["center_x"])
            dy = abs(cy - group["center_y"])

            if (
                dt <= GROUP_TIME_GAP_SEC
                and dx <= CENTER_DISTANCE_THRESHOLD
                and dy <= CENTER_DISTANCE_THRESHOLD
            ):
                assigned_group = group["group_id"]
                group["last_time"] = current_time
                group["center_x"] = (group["center_x"] + cx) / 2
                group["center_y"] = (group["center_y"] + cy) / 2
                break

        if assigned_group is None:
            assigned_group = len(groups)
            groups.append({
                "group_id": assigned_group,
                "last_time": current_time,
                "center_x": cx,
                "center_y": cy
            })

        group_ids.append(assigned_group)

    filtered_df["group_id"] = group_ids
    return filtered_df


# ===============================
#             MAIN
# ===============================

def main():
    if not INPUT_CSV.exists():
        print(f"Không tìm thấy file: {INPUT_CSV}")
        return

    df = pd.read_csv(INPUT_CSV)

    if len(df) == 0:
        print("history.csv đang rỗng.")
        return

    df["plate_norm"] = df["pred_text"].apply(normalize_plate)
    filtered_df = df[df.apply(is_good_plate_candidate, axis=1)].copy()

    if len(filtered_df) == 0:
        print("Không có biển hợp lệ.")
        return

    filtered_df = filtered_df.sort_values("time_sec").reset_index(drop=True)
    filtered_df = assign_groups_by_time_and_position(filtered_df)
    filtered_df["quality_score"] = filtered_df.apply(compute_quality_score, axis=1)

    clean_rows = []

    for group_id, group in filtered_df.groupby("group_id"):
        group = group.sort_values("quality_score", ascending=False)
        best = group.iloc[0]

        clean_rows.append({
            "group_id": group_id,
            "video": best.get("video", ""),
            "first_time_sec": round(float(group["time_sec"].min()), 2),
            "last_time_sec": round(float(group["time_sec"].max()), 2),
            "best_frame_id": int(best["frame_id"]),
            "plate_norm": best["plate_norm"],
            "pred_text": best["plate_norm"],
            "plate_display": format_plate_display(best["plate_norm"]),
            "is_valid_vn_plate": True,
            "detect_confidence": round(float(best["detect_confidence"]), 4),
            "ocr_confidence": round(float(best["ocr_confidence"]), 4),
            "quality_score": round(float(best["quality_score"]), 4),
            "num_candidates_in_group": len(group),
            "all_candidates": ", ".join(group["plate_norm"].astype(str)),
            "center_x": round(float(best["center_x"]), 2),
            "center_y": round(float(best["center_y"]), 2),
        })

    clean_df = pd.DataFrame(clean_rows)
    clean_df = clean_df.sort_values(["first_time_sec", "center_x"]).reset_index(drop=True)
    clean_df["group_id"] = range(len(clean_df))

    OUT_CSV.parent.mkdir(parents=True, exist_ok=True)
    clean_df.to_csv(OUT_CSV, index=False, encoding="utf-8-sig")

    print("========== CLEAN HISTORY ==========")
    print(f"Số dòng gốc     : {len(df)}")
    print(f"Số sau lọc      : {len(filtered_df)}")
    print(f"Số nhóm (xe)    : {len(clean_df)}")
    print(f"Đã lưu file     : {OUT_CSV}")

    print(clean_df.to_string(index=False))


if __name__ == "__main__":
    main()