from pathlib import Path
import json
import tempfile
import pandas as pd
from tqdm import tqdm

from paddleocr import PaddleOCR
from plate_utils import clean_plate_text, plate_score, is_possible_vietnam_plate


# ===========================
# ĐƯỜNG DẪN THEO PROJECT
# ===========================
ROOT = Path(__file__).resolve().parents[2]

CROP_DIR = ROOT / "data" / "ocr" / "test"
OUT_CSV = ROOT / "data" / "ocr" / "ocr_paddleocr_results.csv"


# ===========================
# KHỞI TẠO PADDLEOCR
# ===========================
def init_paddleocr():
    return PaddleOCR(
        lang="en",
        use_doc_orientation_classify=False,
        use_doc_unwarping=False,
        use_textline_orientation=False,

        enable_mkldnn=False,
        cpu_threads=1,

        text_detection_model_name="PP-OCRv5_mobile_det",
        text_recognition_model_name="en_PP-OCRv5_mobile_rec",
    )


# ===========================
# LẤY DANH SÁCH ẢNH
# ===========================
def get_unique_image_paths(crop_dir: Path):
    image_paths = []

    for ext in ["*.jpg", "*.jpeg", "*.png", "*.bmp", "*.webp"]:
        image_paths.extend(crop_dir.glob(ext))

    unique = {}
    for p in image_paths:
        unique[str(p.resolve()).lower()] = p

    return sorted(unique.values(), key=lambda x: x.name)


# ===========================
# ĐỌC JSON CỦA PADDLEOCR
# ===========================
def extract_from_json_file(json_path):
    with open(json_path, "r", encoding="utf-8") as f:
        data = json.load(f)

    if isinstance(data, dict) and "res" in data:
        data = data["res"]

    texts = []
    confs = []

    def recursive_find(obj):
        nonlocal texts, confs

        if isinstance(obj, dict):
            if "rec_texts" in obj:
                for t in obj.get("rec_texts", []):
                    if t:
                        texts.append(str(t))

                for s in obj.get("rec_scores", []):
                    try:
                        confs.append(float(s))
                    except:
                        pass

            for v in obj.values():
                recursive_find(v)

        elif isinstance(obj, list):
            for item in obj:
                recursive_find(item)

    recursive_find(data)

    raw_text = "".join(texts)
    avg_conf = sum(confs) / len(confs) if confs else 0.0

    return raw_text, avg_conf


# ===========================
# RUN PADDLEOCR
# ===========================
def run_paddleocr_on_image(ocr, img_path):
    raw_text = ""
    conf = 0.0

    try:
        result = ocr.predict(str(img_path))

        with tempfile.TemporaryDirectory() as tmpdir:
            tmpdir = Path(tmpdir)

            for res in result:
                res.save_to_json(str(tmpdir))

            json_files = list(tmpdir.glob("*.json"))

            texts = []
            scores = []

            for json_file in json_files:
                t, sc = extract_from_json_file(json_file)
                if t:
                    texts.append(t)
                if sc > 0:
                    scores.append(sc)

            raw_text = "".join(texts)
            conf = sum(scores) / len(scores) if scores else 0.0

    except Exception as e:
        print(f"[LỖI] OCR {img_path.name}: {e}")

    pred_text = clean_plate_text(raw_text)
    score = plate_score(pred_text)

    return raw_text, pred_text, conf, score


# ===========================
# MAIN
# ===========================
def main():
    crop_dir = CROP_DIR
    image_paths = get_unique_image_paths(crop_dir)

    print(f"Số ảnh crop: {len(image_paths)}")
    print(f"CROP_DIR: {crop_dir}")

    if len(image_paths) == 0:
        print("❌ Không tìm thấy ảnh crop.")
        return

    ocr = init_paddleocr()

    rows = []

    for img_path in tqdm(image_paths):
        raw_text, pred_text, conf, score = run_paddleocr_on_image(ocr, img_path)

        rows.append({
            "filename": img_path.name,
            "raw_text": raw_text,
            "pred_text": pred_text,
            "confidence": round(conf, 4),
            "score": score,
            "is_possible_vn_plate": is_possible_vietnam_plate(pred_text)
        })

    OUT_CSV.parent.mkdir(parents=True, exist_ok=True)
    df = pd.DataFrame(rows)
    df.to_csv(OUT_CSV, index=False, encoding="utf-8-sig")

    print("DONE")
    print(f"Đã lưu kết quả tại: {OUT_CSV}")
    print(df.head(25).to_string(index=False))


if __name__ == "__main__":
    main()