"""
WebSocket endpoint for real-time phone camera stream.
Phone sends JPEG frames as base64 JSON -> backend runs YOLO + OCR
-> returns annotated frame + detected plates.
Desktop polls /api/recent-plates to see live detections.
"""
import sys
import re
import json
import asyncio
import base64
import time
import tempfile
from pathlib import Path
from collections import deque
from datetime import datetime

import cv2
import numpy as np
from fastapi import APIRouter, WebSocket, WebSocketDisconnect

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

APP_DIR = Path(__file__).resolve().parent.parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from utils.plate_utils import clean_plate_text, plate_score, is_possible_vietnam_plate

MODEL_PATH = ROOT / "models/best.pt"

router = APIRouter()

# ─── shared state ─────────────────────────────────────────────────────────────
recent_plates: deque = deque(maxlen=50)
_yolo = None
_ocr  = None
_lock = asyncio.Lock()
_processing = False

# IOU cache — avoid re-running OCR when plate hasn't moved
_ocr_cache: list = []
_OCR_CACHE_IOU = 0.45   # overlap threshold to consider "same plate"
_OCR_CACHE_TTL = 1.5    # seconds before a cache entry expires


@router.get("/recent-plates")
def get_recent_plates():
    return list(recent_plates)


# ─── model loading ────────────────────────────────────────────────────────────

def _load_models():
    global _yolo, _ocr
    from ultralytics import YOLO
    from paddleocr import PaddleOCR

    _yolo = YOLO(str(MODEL_PATH))
    _ocr = PaddleOCR(
        lang="en",
        use_doc_orientation_classify=False,
        use_doc_unwarping=False,
        use_textline_orientation=False,
        enable_mkldnn=False,
        cpu_threads=2,
        text_detection_model_name="PP-OCRv5_mobile_det",
        text_recognition_model_name="en_PP-OCRv5_mobile_rec",
    )


async def preload_models_async():
    await asyncio.to_thread(_load_models)


def _ensure_models():
    global _yolo, _ocr
    if _yolo is None or _ocr is None:
        _load_models()


# ─── plate processing helpers ─────────────────────────────────────────────────

def _normalize(text: str) -> str:
    text = str(text).upper().strip()
    return re.sub(r"[^A-Z0-9]", "", text)


def _classify(plate: str):
    plate = _normalize(plate)
    if not plate:
        return False, "empty"
    for pat in [r"^\d{2}[A-Z]\d{4,6}$",
                r"^\d{2}[A-Z][A-Z0-9]\d{4,6}$",
                r"^\d{2}[A-Z0-9]{2}\d{4,6}$"]:
        if re.fullmatch(pat, plate):
            return True, "valid"
    return False, "invalid"


def _format_display(plate: str) -> str:
    plate = _normalize(plate)
    if len(plate) == 8:
        return f"{plate[:3]}-{plate[3:6]}.{plate[6:]}"
    if len(plate) in (9, 10):
        return f"{plate[:4]}-{plate[4:7]}.{plate[7:]}"
    return plate


def _preprocess_crop(crop):
    """Upscale + CLAHE + sharpen for small/distant plate crops."""
    if crop is None or crop.size == 0:
        return crop
    h, w = crop.shape[:2]
    if w < 200:
        scale = 200 / w
        crop = cv2.resize(crop, (int(w * scale), int(h * scale)),
                          interpolation=cv2.INTER_LANCZOS4)
    lab = cv2.cvtColor(crop, cv2.COLOR_BGR2LAB)
    l, a, b = cv2.split(lab)
    clahe = cv2.createCLAHE(clipLimit=3.0, tileGridSize=(4, 4))
    l = clahe.apply(l)
    crop = cv2.cvtColor(cv2.merge([l, a, b]), cv2.COLOR_LAB2BGR)
    kernel = np.array([[0, -1, 0], [-1, 5, -1], [0, -1, 0]], dtype=np.float32)
    return cv2.filter2D(crop, -1, kernel)


def _crop_padded(img, xyxy, pad=0.08):
    h, w = img.shape[:2]
    x1, y1, x2, y2 = map(int, xyxy)
    bw, bh = x2 - x1, y2 - y1
    px, py = int(bw * pad), int(bh * pad)
    return img[max(0, y1 - py):min(h, y2 + py),
               max(0, x1 - px):min(w, x2 + px)], \
           (max(0, x1 - px), max(0, y1 - py),
            min(w, x2 + px), min(h, y2 + py))


def _iou(b1, b2) -> float:
    ix1, iy1 = max(b1[0], b2[0]), max(b1[1], b2[1])
    ix2, iy2 = min(b1[2], b2[2]), min(b1[3], b2[3])
    inter = max(0, ix2 - ix1) * max(0, iy2 - iy1)
    if inter == 0:
        return 0.0
    a1 = (b1[2] - b1[0]) * (b1[3] - b1[1])
    a2 = (b2[2] - b2[0]) * (b2[3] - b2[1])
    return inter / (a1 + a2 - inter)


def _cache_lookup(box):
    now = time.time()
    _ocr_cache[:] = [c for c in _ocr_cache if now - c["ts"] < _OCR_CACHE_TTL]
    for c in _ocr_cache:
        if _iou(box, c["box"]) >= _OCR_CACHE_IOU:
            return c
    return None


def _cache_put(box, raw, pred, disp, conf, valid):
    _ocr_cache.append({"box": box, "raw": raw, "pred": pred, "disp": disp,
                        "conf": conf, "valid": valid, "ts": time.time()})


def _parse_ocr_json(json_path: Path):
    """Đọc JSON output của PaddleOCR, trả về (text, score) đã sort top→bottom."""
    regions = []
    with open(json_path, "r", encoding="utf-8") as f:
        data = json.load(f)
    if isinstance(data, dict) and "res" in data:
        data = data["res"]

    def _dig(obj):
        if isinstance(obj, dict):
            if "rec_texts" in obj:
                texts  = obj["rec_texts"]
                scores = obj.get("rec_scores", [])
                boxes  = obj.get("dt_polys") or obj.get("dt_boxes") or []
                for i, t in enumerate(texts):
                    if not t:
                        continue
                    score = float(scores[i]) if i < len(scores) else 0.0
                    box = boxes[i] if i < len(boxes) else None
                    try:
                        y_top = float(min(pt[1] for pt in box)) if box else float(i)
                    except Exception:
                        y_top = float(i)
                    regions.append((y_top, str(t), score))
            for v in obj.values():
                _dig(v)
        elif isinstance(obj, list):
            for item in obj:
                _dig(item)

    _dig(data)
    regions.sort(key=lambda r: r[0])   # top → bottom
    return [(r[1], r[2]) for r in regions]


def _ocr_crop(crop):
    if crop is None or crop.size == 0:
        return "", "", "", 0.0, False
    crop = _preprocess_crop(crop)
    with tempfile.TemporaryDirectory() as tmp:
        p = Path(tmp) / "crop.jpg"
        cv2.imwrite(str(p), crop)
        try:
            result = _ocr.predict(str(p))
            jdir = Path(tmp) / "j"
            jdir.mkdir()
            for r in result:
                r.save_to_json(str(jdir))

            texts, confs = [], []
            for jf in jdir.glob("*.json"):
                for text, score in _parse_ocr_json(jf):
                    texts.append(text)
                    if score > 0:
                        confs.append(score)

            raw = "".join(texts)
            conf = sum(confs) / len(confs) if confs else 0.0
        except Exception:
            return "", "", "", 0.0, False

    pred = _normalize(clean_plate_text(raw))
    valid, _ = _classify(pred)
    return raw, pred, _format_display(pred), conf, valid


def _save_detection(entry: dict):
    try:
        import database as db
        if db.is_available():
            db.detections_col.insert_one({
                "source": "stream",
                "pred_text": entry.get("text", ""),
                "plate_display": entry.get("display", ""),
                "ocr_confidence": entry.get("confidence", 0),
                "is_valid_vn_plate": entry.get("valid", False),
                "timestamp": entry.get("time", datetime.now().strftime("%H:%M:%S")),
            })
    except Exception:
        pass


def _process_frame(frame: np.ndarray):
    """Run YOLO + OCR on a single frame. Returns (annotated_frame, plates_list)."""
    _ensure_models()
    results = _yolo.predict(frame, imgsz=640, conf=0.25, verbose=False)
    boxes = results[0].boxes
    plates = []

    if boxes is not None and len(boxes) > 0:
        for i, xyxy in enumerate(boxes.xyxy.cpu().numpy()):
            crop, (x1, y1, x2, y2) = _crop_padded(frame, xyxy)

            # Skip boxes that are too small to read reliably
            if (x2 - x1) < 20 or (y2 - y1) < 8:
                continue

            # Reuse cached OCR result if plate is in same location
            cached = _cache_lookup([x1, y1, x2, y2])
            if cached:
                raw, pred, disp, conf, valid = (cached["raw"], cached["pred"],
                                                cached["disp"], cached["conf"],
                                                cached["valid"])
            else:
                raw, pred, disp, conf, valid = _ocr_crop(crop)
                _cache_put([x1, y1, x2, y2], raw, pred, disp, conf, valid)

            if valid:
                color = (0, 220, 50)     # xanh lá
            elif is_possible_vietnam_plate(pred):
                color = (0, 180, 255)    # vàng cam
            else:
                color = (120, 120, 120)  # xám
            label = disp or pred or "???"
            cv2.rectangle(frame, (x1, y1), (x2, y2), color, 2)
            cv2.putText(frame, label, (x1, max(28, y1 - 8)),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.65, color, 2)

            entry = {
                "text": pred,
                "display": disp,
                "confidence": round(conf, 3),
                "valid": valid,
                "box": [x1, y1, x2, y2],
                "time": datetime.now().strftime("%H:%M:%S"),
            }
            plates.append(entry)

            if pred and valid:
                recent_plates.appendleft({**entry, "detect_conf": round(float(boxes.conf[i]), 3)})
                _save_detection(entry)

    return frame, plates


# ─── WebSocket endpoint ───────────────────────────────────────────────────────

@router.websocket("/ws/stream")
async def ws_stream(websocket: WebSocket):
    global _processing
    await websocket.accept()
    try:
        while True:
            raw = await websocket.receive_text()
            msg = json.loads(raw)

            if msg.get("type") != "frame":
                continue

            # Drop frame if still processing previous one
            if _processing:
                await websocket.send_text(json.dumps({"type": "busy"}))
                continue

            _processing = True
            try:
                img_bytes = base64.b64decode(msg["data"])
                arr = np.frombuffer(img_bytes, np.uint8)
                frame = cv2.imdecode(arr, cv2.IMREAD_COLOR)

                if frame is None:
                    _processing = False
                    continue

                annotated, plates = await asyncio.to_thread(_process_frame, frame)

                _, buf = cv2.imencode(".jpg", annotated, [cv2.IMWRITE_JPEG_QUALITY, 72])
                encoded = base64.b64encode(buf).decode()

                await websocket.send_text(json.dumps({
                    "type": "result",
                    "frame": encoded,
                    "plates": plates,
                }))
            finally:
                _processing = False

    except WebSocketDisconnect:
        pass
    except Exception as e:
        try:
            await websocket.send_text(json.dumps({"type": "error", "message": str(e)}))
        except Exception:
            pass
