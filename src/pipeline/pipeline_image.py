import os

# Fix PaddleOCR CPU / oneDNN
os.environ["FLAGS_enable_pir_api"] = "0"
os.environ["FLAGS_use_mkldnn"] = "0"
os.environ["FLAGS_use_onednn"] = "0"
os.environ["MKLDNN_DISABLE_WORKSPACE"] = "1"

from pathlib import Path
import re
import json
import tempfile

import cv2
import pandas as pd
from ultralytics import YOLO
from paddleocr import PaddleOCR

from plate_utils import clean_plate_text, plate_score, is_possible_vietnam_plate


import warnings
warnings.filterwarnings("ignore")

import os
os.environ["KMP_WARNINGS"] = "0"
os.environ["TF_CPP_MIN_LOG_LEVEL"] = "3"
# ===========================
# ĐƯỜNG DẪN CHUẨN PROJECT
# ===========================
ROOT = Path(__file__).resolve().parents[2]

MODEL_PATH = ROOT / "models" / "plate_detector" / "best.pt"

# file ảnh test — chỉ đổi tên file
IMAGE_PATH = ROOT / "data" / "yolo_plate_bbox_oneclass" / "images" / "test" / "dataroboflow10.jpg"

OUT_DIR = ROOT / "outputs" / "pipeline_image"
OUT_IMAGE = OUT_DIR / "result.jpg"
OUT_CSV = OUT_DIR / "result.csv"

IMG_SIZE = 416
CONF = 0.25
PAD_RATIO = 0.08


# ===========================
# UTILS
# ===========================
def normalize_plate(text):
    if pd.isna(text):
        return ""

    text = str(text).upper().strip()
    text = text.replace(" ", "")
    text = text.replace("-", "")
    text = text.replace(".", "")
    text = text.replace("·", "")

    text = re.sub(r"[^A-Z0-9]", "", text)
    return text


def classify_vietnam_plate(plate):
    plate = normalize_plate(plate)

    if plate == "":
        return False, "empty"

    pattern_1 = r"^\d{2}[A-Z]\d{4,6}$"
    pattern_2 = r"^\d{2}[A-Z][A-Z0-9]\d{4,6}$"
    pattern_3 = r"^\d{2}[A-Z0-9]{2}\d{4,6}$"

    if re.fullmatch(pattern_1, plate):
        return True, "VN_plate_1_series"

    if re.fullmatch(pattern_2, plate):
        return True, "VN_plate_2_series"

    if re.fullmatch(pattern_3, plate):
        return True, "VN_plate_general"

    return False, "invalid_format"


def format_plate_display(plate):
    plate = normalize_plate(plate)

    if len(plate) == 8:
        return f"{plate[:3]}-{plate[3:6]}.{plate[6:]}"
    if len(plate) == 9:
        return f"{plate[:4]}-{plate[4:7]}.{plate[7:]}"
    if len(plate) == 10:
        return f"{plate[:4]}-{plate[4:7]}.{plate[7:]}"
    return plate


def crop_with_padding(img, xyxy, pad_ratio=0.08):
    h, w = img.shape[:2]
    x1, y1, x2, y2 = map(int, xyxy)

    bw = x2 - x1
    bh = y2 - y1

    pad_x = int(bw * pad_ratio)
    pad_y = int(bh * pad_ratio)

    x1 = max(0, x1 - pad_x)
    y1 = max(0, y1 - pad_y)
    x2 = min(w, x2 + pad_x)
    y2 = min(h, y2 + pad_y)

    return img[y1:y2, x1:x2], (x1, y1, x2, y2)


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


def extract_from_json_file(json_path):
    with open(json_path, "r", encoding="utf-8") as f:
        data = json.load(f)

    # Some Paddle versions wrap in {"res": {...}}
    if isinstance(data, dict) and "res" in data:
        data = data["res"]

    texts = []
    confs = []

    def recursive_find(obj):
        if isinstance(obj, dict):
            if "rec_texts" in obj:
                texts.extend(str(t) for t in obj.get("rec_texts", []) if t)
                confs.extend(
                    float(s) for s in obj.get("rec_scores", []) if isinstance(s, (float, int))
                )

            for v in obj.values():
                recursive_find(v)

        elif isinstance(obj, list):
            for item in obj:
                recursive_find(item)

    recursive_find(data)

    raw_text = "".join(texts)
    avg_conf = sum(confs) / len(confs) if confs else 0.0

    return raw_text, avg_conf


def run_paddleocr_on_crop(ocr, crop):
    raw_text = ""
    conf = 0.0

    with tempfile.TemporaryDirectory() as tmpdir:
        tmpdir = Path(tmpdir)
        crop_path = tmpdir / "crop.jpg"
        cv2.imwrite(str(crop_path), crop)

        try:
            result = ocr.predict(str(crop_path))

            json_dir = tmpdir / "json"
            json_dir.mkdir(parents=True, exist_ok=True)

            for res in result:
                res.save_to_json(str(json_dir))

            texts = []
            confs = []

            for jf in json_dir.glob("*.json"):
                text, score = extract_from_json_file(jf)
                if text:
                    texts.append(text)
                if score > 0:
                    confs.append(score)

            raw_text = "".join(texts)
            conf = sum(confs) / len(confs) if confs else 0.0

        except Exception as e:
            print("Lỗi PaddleOCR:", e)

    pred_text = normalize_plate(clean_plate_text(raw_text))

    valid, format_type = classify_vietnam_plate(pred_text)
    plate_display = format_plate_display(pred_text)

    return raw_text, pred_text, plate_display, conf, valid, format_type


# ===========================
# MAIN PIPELINE
# ===========================
def main():
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    img = cv2.imread(str(IMAGE_PATH))
    if img is None:
        print(f"Không đọc được ảnh: {IMAGE_PATH}")
        return

    model = YOLO(MODEL_PATH)
    ocr = init_paddleocr()

    results = model.predict(
        source=img,
        imgsz=IMG_SIZE,
        conf=CONF,
        verbose=False
    )

    boxes = results[0].boxes
    rows = []

    if boxes is None or len(boxes) == 0:
        print("Không phát hiện được biển số.")
        cv2.imwrite(str(OUT_IMAGE), img)
        return

    xyxys = boxes.xyxy.cpu().numpy()
    confs = boxes.conf.cpu().numpy()

    for idx, xyxy in enumerate(xyxys):
        crop, padded_box = crop_with_padding(img, xyxy, PAD_RATIO)
        x1, y1, x2, y2 = padded_box

        raw_text, pred_text, plate_display, ocr_conf, valid, format_type = run_paddleocr_on_crop(
            ocr, crop
        )

        det_conf = float(confs[idx])
        status = "VALID" if valid else "INVALID"
        color = (0, 255, 0) if valid else (0, 0, 255)

        label = f"{plate_display} | {status}"

        cv2.rectangle(img, (x1, y1), (x2, y2), color, 2)
        cv2.putText(img, label, (x1, max(30, y1 - 10)), cv2.FONT_HERSHEY_SIMPLEX, 0.7, color, 2)

        rows.append({
            "image": IMAGE_PATH.name,
            "plate_index": idx,
            "x1": x1, "y1": y1, "x2": x2, "y2": y2,
            "detect_confidence": round(det_conf, 4),
            "raw_ocr_text": raw_text,
            "pred_text": pred_text,
            "plate_display": plate_display,
            "ocr_confidence": round(ocr_conf, 4),
            "is_valid_vn_plate": valid,
            "plate_format_type": format_type,
            "plate_score": plate_score(pred_text),
            "is_possible_vn_plate": is_possible_vietnam_plate(pred_text),
        })

    df = pd.DataFrame(rows)
    df.to_csv(OUT_CSV, index=False, encoding="utf-8-sig")
    cv2.imwrite(str(OUT_IMAGE), img)

    print("========== PIPELINE IMAGE RESULT ==========")
    print(f"Ảnh đầu vào : {IMAGE_PATH}")
    print(f"Ảnh kết quả : {OUT_IMAGE}")
    print(f"CSV kết quả : {OUT_CSV}")
    print(df.to_string(index=False))


if __name__ == "__main__":
    main()