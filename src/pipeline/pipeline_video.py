import os
import sys
import time
import tempfile
from pathlib import Path
import re
import json
from datetime import datetime

import cv2
import numpy as np
import pandas as pd
from tqdm import tqdm
from ultralytics import YOLO
from paddleocr import PaddleOCR

# ============================
#   FIX MODULE PATH
# ============================
ROOT = Path(__file__).resolve().parents[2]   # D:\thuctap
sys.path.append(str(ROOT / "src"))
sys.path.append(str(ROOT / "scripts"))

# Import utils từ project
from utils.plate_utils import clean_plate_text, plate_score, is_possible_vietnam_plate



# ============================
#   CÁC ĐƯỜNG DẪN CHUẨN HOÁ
# ============================
BASE_DIR = ROOT

MODEL_PATH = BASE_DIR / "models/best.pt"
VIDEO_PATH = BASE_DIR / "data/videos/input.mp4"

OUT_DIR = BASE_DIR / "outputs/pipeline_video"
OUT_VIDEO = OUT_DIR / "result_video.mp4"
OUT_CSV = OUT_DIR / "history.csv"


# ============================
#   THAM SỐ
# ============================
IMG_SIZE = 640
DETECT_CONF = 0.25
PAD_RATIO = 0.08

PROCESS_EVERY_N_FRAMES = 15
SAVE_ONLY_VALID_PLATE = True
import warnings
warnings.filterwarnings("ignore")

import os
os.environ["KMP_WARNINGS"] = "0"
os.environ["TF_CPP_MIN_LOG_LEVEL"] = "3"

# ============================
#   HÀM XỬ LÝ PLATE / OCR
# ============================

def normalize_plate(text):
    if pd.isna(text):
        return ""

    text = str(text).upper().strip()
    text = text.replace(" ", "").replace("-", "").replace(".", "").replace("·", "")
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
        return True, "VN_plate_series_1"

    if re.fullmatch(pattern_2, plate):
        return True, "VN_plate_series_2"

    if re.fullmatch(pattern_3, plate):
        return True, "VN_plate_general"

    return False, "invalid_format"


def format_plate_display(plate):
    plate = normalize_plate(plate)
    if len(plate) == 8:
        return f"{plate[:3]}-{plate[3:6]}.{plate[6:]}"
    if len(plate) in [9, 10]:
        return f"{plate[:4]}-{plate[4:7]}.{plate[7:]}"
    return plate


def preprocess_crop_for_ocr(crop):
    """Upscale + enhance contrast + sharpen — helps with small/distant plates."""
    if crop is None or crop.size == 0:
        return crop

    h, w = crop.shape[:2]

    # Upscale crops narrower than 200px (distant plates appear tiny)
    if w < 200:
        scale = 200 / w
        crop = cv2.resize(crop, (int(w * scale), int(h * scale)),
                          interpolation=cv2.INTER_LANCZOS4)

    # CLAHE on L channel of LAB — boosts local contrast without shifting colours
    lab = cv2.cvtColor(crop, cv2.COLOR_BGR2LAB)
    l, a, b = cv2.split(lab)
    clahe = cv2.createCLAHE(clipLimit=3.0, tileGridSize=(4, 4))
    l = clahe.apply(l)
    crop = cv2.cvtColor(cv2.merge([l, a, b]), cv2.COLOR_LAB2BGR)

    # Mild sharpening to recover edge detail lost by blur/compression
    kernel = np.array([[0, -1, 0], [-1, 5, -1], [0, -1, 0]], dtype=np.float32)
    crop = cv2.filter2D(crop, -1, kernel)

    return crop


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
    """Đọc JSON PaddleOCR, sort các vùng text top→bottom trước khi ghép.
    Quan trọng cho biển 2 dòng (xe máy): dòng trên phải ghép trước dòng dưới."""
    with open(json_path, "r", encoding="utf-8") as f:
        data = json.load(f)

    if isinstance(data, dict) and "res" in data:
        data = data["res"]

    regions = []  # list of (y_top, text, score)

    def recursive_find(obj):
        if isinstance(obj, dict):
            if "rec_texts" in obj:
                texts  = obj["rec_texts"]
                scores = obj.get("rec_scores", [])
                boxes  = obj.get("dt_polys") or obj.get("dt_boxes") or []
                for i, t in enumerate(texts):
                    if not t:
                        continue
                    score = float(scores[i]) if i < len(scores) else 0.0
                    box   = boxes[i] if i < len(boxes) else None
                    try:
                        y_top = float(min(pt[1] for pt in box)) if box else float(i)
                    except Exception:
                        y_top = float(i)
                    regions.append((y_top, str(t), score))
            for v in obj.values():
                recursive_find(v)
        elif isinstance(obj, list):
            for item in obj:
                recursive_find(item)

    recursive_find(data)
    regions.sort(key=lambda r: r[0])   # top → bottom

    raw_text = "".join(r[1] for r in regions)
    scores   = [r[2] for r in regions if r[2] > 0]
    avg_conf = sum(scores) / len(scores) if scores else 0.0

    return raw_text, avg_conf


def run_paddleocr_on_crop(ocr, crop):
    if crop is None or crop.size == 0:
        return "", "", "", 0.0, False, "empty"

    crop = preprocess_crop_for_ocr(crop)

    with tempfile.TemporaryDirectory() as tmpdir:
        crop_path = Path(tmpdir) / "crop.jpg"
        cv2.imwrite(str(crop_path), crop)
        try:
            result = ocr.predict(str(crop_path))

            json_dir = Path(tmpdir) / "json"
            json_dir.mkdir(exist_ok=True)
            for r in result:
                r.save_to_json(str(json_dir))

            raw_texts, scores = [], []
            for jf in json_dir.glob("*.json"):
                t, s = extract_from_json_file(jf)
                if t:
                    raw_texts.append(t)
                if s > 0:
                    scores.append(s)

            raw_text = "".join(raw_texts)
            conf = sum(scores) / len(scores) if scores else 0.0

        except Exception as e:
            print("Lỗi PaddleOCR:", e)
            return "", "", "", 0.0, False, "ocr_error"

    pred_text = clean_plate_text(raw_text)
    pred_text = normalize_plate(pred_text)

    valid, fmt = classify_vietnam_plate(pred_text)
    plate_display = format_plate_display(pred_text)

    return raw_text, pred_text, plate_display, conf, valid, fmt


def draw_annotations(frame, anns):
    for ann in anns:
        x1, y1, x2, y2 = ann["x1"], ann["y1"], ann["x2"], ann["y2"]
        valid   = ann["is_valid_vn_plate"]
        possible = ann.get("is_possible_vn_plate", False)
        label   = ann["plate_display"] or ann.get("pred_text", "") or "???"

        if valid:
            color = (0, 220, 50)      # xanh lá — biển hợp lệ
        elif possible:
            color = (0, 180, 255)     # vàng cam — có thể đúng
        else:
            color = (120, 120, 120)   # xám — không xác định

        cv2.rectangle(frame, (x1, y1), (x2, y2), color, 2)
        cv2.putText(frame, label, (x1, max(30, y1 - 10)),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.7, color, 2)

    return frame


# ============================
#             MAIN
# ============================

def _detect_fps(video_path: Path, fallback: float) -> float:
    """Dùng ffprobe để đọc FPS thực (tránh lỗi VFR từ cap.get).
    Nếu không có ffprobe hoặc kết quả bất thường thì clamp fallback về [1, 60]."""
    try:
        import subprocess as _sp
        import imageio_ffmpeg as _iff
        ffmpeg_exe = _iff.get_ffmpeg_exe()
        ffprobe_exe = ffmpeg_exe.replace("ffmpeg", "ffprobe")

        out = _sp.run(
            [ffprobe_exe, "-v", "quiet", "-select_streams", "v:0",
             "-show_entries", "stream=r_frame_rate",
             "-of", "default=noprint_wrappers=1:nokey=1",
             str(video_path)],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=10
        )
        # r_frame_rate trả về dạng "30000/1001" hoặc "25/1"
        token = out.stdout.strip()
        if "/" in token:
            num, den = token.split("/")
            fps = float(num) / float(den)
        else:
            fps = float(token)

        if 1 <= fps <= 60:
            return fps
    except Exception:
        pass

    # Clamp fallback nếu ffprobe không dùng được
    clamped = max(1.0, min(float(fallback), 60.0))
    return clamped


def main():
    t_start = time.time()

    OUT_DIR.mkdir(parents=True, exist_ok=True)

    if not VIDEO_PATH.exists():
        print(f"KHÔNG TÌM THẤY VIDEO: {VIDEO_PATH}")
        return

    print("🚗 Loading YOLO model...")
    model = YOLO(str(MODEL_PATH))
    print("🔤 Loading PaddleOCR...")
    ocr = init_paddleocr()

    cap = cv2.VideoCapture(str(VIDEO_PATH))
    raw_fps = cap.get(cv2.CAP_PROP_FPS) or 25
    width, height = int(cap.get(3)), int(cap.get(4))
    total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))

    # Video điện thoại thường quay VFR — OpenCV báo FPS sai (vd 380fps).
    # Dùng ffprobe để lấy FPS thực; nếu không có thì clamp về [1, 60].
    fps = _detect_fps(VIDEO_PATH, raw_fps)

    writer = cv2.VideoWriter(
        str(OUT_VIDEO),
        cv2.VideoWriter_fourcc(*"mp4v"),
        fps,
        (width, height)
    )

    saved_plates = set()
    history = []

    print("\n========== VIDEO INFO ==========")
    print(f"Video       : {VIDEO_PATH.name}")
    print(f"FPS (raw)   : {raw_fps:.2f}  →  dùng: {fps:.2f}")
    print(f"Resolution  : {width}x{height}")
    print(f"Frames      : {total_frames}")
    est_sec = total_frames / fps if fps else 0
    print(f"Thời lượng  : ~{int(est_sec//60)}p{int(est_sec%60):02d}s")
    print(f"Output video: {OUT_VIDEO}")
    print(f"Output CSV  : {OUT_CSV}\n")

    t_pipeline_start = time.time()
    load_time = t_pipeline_start - t_start
    print(f"Thời gian load model: {load_time:.1f}s\n")

    pbar = tqdm(total=total_frames, unit="frame",
                bar_format="{l_bar}{bar}| {n_fmt}/{total_fmt} [{elapsed}<{remaining}, {rate_fmt}]")

    frame_id = 0
    last_anns = []

    while True:
        ok, frame = cap.read()
        if not ok:
            break

        if frame_id % PROCESS_EVERY_N_FRAMES == 0:
            last_anns = []
            results = model.predict(frame, imgsz=IMG_SIZE, conf=DETECT_CONF, verbose=False)
            boxes = results[0].boxes

            if boxes is not None and len(boxes) > 0:
                xyxys = boxes.xyxy.cpu().numpy()
                confs = boxes.conf.cpu().numpy()

                for i, xyxy in enumerate(xyxys):
                    crop, padded = crop_with_padding(frame, xyxy)
                    x1, y1, x2, y2 = padded
                    raw, pred, disp, ocr_conf, valid, fmt = run_paddleocr_on_crop(ocr, crop)

                    ann = {
                        "frame_id": frame_id,
                        "time_sec": round(frame_id / fps, 2),
                        "x1": x1, "y1": y1, "x2": x2, "y2": y2,
                        "pred_text": pred,
                        "raw_ocr_text": raw,
                        "plate_display": disp,
                        "ocr_confidence": round(ocr_conf, 4),
                        "is_valid_vn_plate": valid,
                        "plate_format_type": fmt,
                        "plate_score": plate_score(pred),
                        "is_possible_vn_plate": is_possible_vietnam_plate(pred),
                        "detect_confidence": float(confs[i])
                    }

                    last_anns.append(ann)

                    if SAVE_ONLY_VALID_PLATE and not valid:
                        continue

                    if pred not in saved_plates:
                        saved_plates.add(pred)
                        history.append({
                            "datetime": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                            "video": VIDEO_PATH.name,
                            **ann
                        })

        frame = draw_annotations(frame, last_anns)
        writer.write(frame)

        frame_id += 1
        pbar.update(1)

    pbar.close()
    cap.release()
    writer.release()

    pd.DataFrame(history).to_csv(OUT_CSV, index=False, encoding="utf-8-sig")

    t_end = time.time()
    total = t_end - t_start
    pipeline_only = t_end - t_pipeline_start
    mm, ss = divmod(int(total), 60)

    print("\n========== DONE ==========")
    print(f"🎬 Video đã xuất: {OUT_VIDEO}")
    print(f"📄 CSV lịch sử  : {OUT_CSV}")
    print(f"🔢 Tổng biển hợp lệ lưu: {len(history)}")
    print(f"⏱  Pipeline     : {pipeline_only:.1f}s")
    print(f"⏱  Tổng (kể load): {mm:02d}:{ss:02d}")


if __name__ == "__main__":
    main()