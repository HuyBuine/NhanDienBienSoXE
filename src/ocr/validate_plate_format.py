from pathlib import Path
import re
import pandas as pd

# ===========================
# ĐƯỜNG DẪN THEO PROJECT
# ===========================
ROOT = Path(__file__).resolve().parents[2]

INPUT_CSV = ROOT / "data" / "ocr" / "ocr_paddleocr_results.csv"
OUT_CSV = ROOT / "data" / "ocr" / "ocr_paddleocr_validated.csv"


# ===========================
# NORMALIZE TEXT
# ===========================
def normalize_plate(text):
    """
    Chuẩn hoá biển số:
    - Viết hoa
    - Xoá dấu cách, dấu chấm, dấu gạch ngang
    - Chỉ giữ chữ và số
    """
    if pd.isna(text):
        return ""

    text = str(text).upper().strip()
    text = text.replace(" ", "")
    text = text.replace("-", "")
    text = text.replace(".", "")
    text = text.replace("·", "")

    text = re.sub(r"[^A-Z0-9]", "", text)

    return text


# ===========================
# PHÂN LOẠI BIỂN SỐ VN
# ===========================
def classify_vietnam_plate(plate):
    """
    Phân loại format biển số Việt Nam ở mức thực tế.
    """

    plate = normalize_plate(plate)

    if plate == "":
        return False, "empty"

    # 2 số tỉnh + 1 chữ + 4-6 số (51G78143)
    pattern_1 = r"^\d{2}[A-Z]\d{4,6}$"

    # Có 2 ký tự seri (59P141019, 60AM27972)
    pattern_2 = r"^\d{2}[A-Z][A-Z0-9]\d{4,6}$"

    # Dạng tổng quát: 2 số + 2 ký tự seri + 4–6 số
    pattern_3 = r"^\d{2}[A-Z0-9]{2}\d{4,6}$"

    if re.fullmatch(pattern_1, plate):
        return True, "VN_plate_1_series"

    if re.fullmatch(pattern_2, plate):
        return True, "VN_plate_2_series"

    if re.fullmatch(pattern_3, plate):
        return True, "VN_plate_general"

    return False, "invalid_format"


# ===========================
# FORMAT HIỂN THỊ
# ===========================
def format_plate_display(plate):
    """
    Format lại để hiển thị:
    51G78143 -> 51G-781.43
    49N106548 -> 49N1-065.48
    """
    plate = normalize_plate(plate)

    if len(plate) == 8:
        return f"{plate[:3]}-{plate[3:6]}.{plate[6:]}"

    if len(plate) == 9:
        return f"{plate[:4]}-{plate[4:7]}.{plate[7:]}"

    if len(plate) == 10:
        return f"{plate[:4]}-{plate[4:7]}.{plate[7:]}"

    return plate


# ===========================
# MAIN
# ===========================
def main():
    df = pd.read_csv(INPUT_CSV)

    if "pred_text" not in df.columns:
        print("Không tìm thấy cột pred_text trong file OCR.")
        return

    df["plate_norm"] = df["pred_text"].apply(normalize_plate)

    results = df["plate_norm"].apply(classify_vietnam_plate)

    df["is_valid_vn_plate"] = results.apply(lambda x: x[0])
    df["plate_format_type"] = results.apply(lambda x: x[1])
    df["plate_display"] = df["plate_norm"].apply(format_plate_display)

    OUT_CSV.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(OUT_CSV, index=False, encoding="utf-8-sig")

    total = len(df)
    valid = df["is_valid_vn_plate"].sum()
    invalid = total - valid

    print("========== VALIDATE VIETNAM PLATE FORMAT ==========")
    print(f"Tổng số kết quả OCR : {total}")
    print(f"Số biển hợp lệ      : {valid}")
    print(f"Số biển không hợp lệ: {invalid}")
    print(f"Đã lưu file         : {OUT_CSV}")

    print("\nKết quả:")
    print(
        df[
            [
                "filename",
                "pred_text",
                "plate_norm",
                "plate_display",
                "is_valid_vn_plate",
                "plate_format_type",
            ]
        ].to_string(index=False)
    )


if __name__ == "__main__":
    main()