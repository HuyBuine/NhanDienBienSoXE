import sys
import subprocess
import asyncio
import shutil
from pathlib import Path
from datetime import datetime

import pandas as pd
from fastapi import APIRouter, BackgroundTasks, UploadFile, File
from fastapi.responses import FileResponse, JSONResponse

APP_DIR = Path(__file__).resolve().parent.parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

VIDEO_PATH   = ROOT / "data/videos/input.mp4"
OUTPUT_DIR   = ROOT / "outputs/pipeline_video"
RESULT_VIDEO = OUTPUT_DIR / "result_video.mp4"
RESULT_WEB   = OUTPUT_DIR / "result_video_web.mp4"
RAW_CSV      = OUTPUT_DIR / "history.csv"
CLEAN_CSV    = OUTPUT_DIR / "history_clean.csv"
SCRIPT_09    = ROOT / "src/pipeline/pipeline_video.py"
SCRIPT_10    = ROOT / "src/pipeline/clean_history.py"

router = APIRouter()

# Shared status — simple in-memory state (single-user demo)
status = {"state": "idle", "step": 0, "message": "Chưa có video nào được xử lý."}


@router.post("/upload-video")
async def upload_video(background_tasks: BackgroundTasks, file: UploadFile = File(...)):
    VIDEO_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    with open(VIDEO_PATH, "wb") as f:
        shutil.copyfileobj(file.file, f)

    status["state"] = "processing"
    status["step"] = 0
    status["message"] = "Đã nhận video, đang khởi động pipeline..."

    background_tasks.add_task(_run_pipeline)
    return {"ok": True, "message": "Video đã nhận, đang xử lý..."}


@router.get("/status")
def get_status():
    return status


@router.get("/results")
def get_results():
    for path in [CLEAN_CSV, RAW_CSV]:
        if path.exists():
            try:
                df = pd.read_csv(path)
                # clean CSV dùng plate_norm thay vì pred_text
                if "pred_text" not in df.columns and "plate_norm" in df.columns:
                    df["pred_text"] = df["plate_norm"]
                # tất cả row trong clean CSV đã qua lọc hợp lệ
                if "is_valid_vn_plate" not in df.columns:
                    df["is_valid_vn_plate"] = True
                cols = ["frame_id", "time_sec", "plate_display", "pred_text",
                        "ocr_confidence", "detect_confidence", "is_valid_vn_plate"]
                existing = [c for c in cols if c in df.columns]
                return df[existing].fillna("").to_dict(orient="records")
            except Exception:
                pass
    return []


@router.get("/result-video")
def get_result_video():
    for path in [RESULT_WEB, RESULT_VIDEO]:
        if path.exists():
            return FileResponse(str(path), media_type="video/mp4",
                                headers={"Accept-Ranges": "bytes"})
    return JSONResponse({"error": "Chưa có video kết quả"}, status_code=404)


# ─── background task ──────────────────────────────────────────────────────────

async def _run_pipeline():
    status["step"] = 1
    status["message"] = "Bước 1/3 — Đang chạy YOLO + PaddleOCR..."

    result = await asyncio.to_thread(
        subprocess.run,
        [sys.executable, str(SCRIPT_09)],
        capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=str(ROOT)
    )
    if result.returncode != 0:
        status["state"] = "error"
        status["message"] = f"Lỗi pipeline: {result.stderr[-400:]}"
        return

    status["step"] = 2
    status["message"] = "Bước 2/3 — Đang convert video cho web..."
    await asyncio.to_thread(_convert_video)

    status["step"] = 3
    status["message"] = "Bước 3/3 — Đang làm sạch dữ liệu..."
    await asyncio.to_thread(
        subprocess.run,
        [sys.executable, str(SCRIPT_10)],
        capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=str(ROOT)
    )

    status["state"] = "done"
    status["step"] = 3
    status["message"] = "Hoàn tất! Video và kết quả đã sẵn sàng."
    await asyncio.to_thread(_save_detections_to_db, VIDEO_PATH.name)


def _save_detections_to_db(filename: str):
    import database as db
    if not db.is_available():
        return
    for path in [CLEAN_CSV, RAW_CSV]:
        if path.exists():
            try:
                df = pd.read_csv(path)
                if "pred_text" not in df.columns and "plate_norm" in df.columns:
                    df["pred_text"] = df["plate_norm"]
                if "is_valid_vn_plate" not in df.columns:
                    df["is_valid_vn_plate"] = True
                records = []
                for _, row in df.iterrows():
                    records.append({
                        "source": "video",
                        "filename": filename,
                        "frame_id": row.get("frame_id", ""),
                        "plate_display": row.get("plate_display", ""),
                        "pred_text": row.get("pred_text", ""),
                        "ocr_confidence": float(row.get("ocr_confidence", 0)),
                        "detect_confidence": float(row.get("detect_confidence", 0)),
                        "is_valid_vn_plate": bool(row.get("is_valid_vn_plate", True)),
                        "timestamp": datetime.now().isoformat(),
                    })
                if records:
                    db.detections_col.insert_many(records)
            except Exception as e:
                print(f"[DB] Failed to save video detections: {e}")
            break


def _convert_video():
    if not RESULT_VIDEO.exists():
        return
    try:
        import imageio_ffmpeg
        ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return
    subprocess.run([
        ffmpeg, "-y",
        "-i", str(RESULT_VIDEO),
        "-vcodec", "libx264", "-preset", "veryfast",
        "-crf", "23", "-pix_fmt", "yuv420p",
        "-movflags", "+faststart", "-an",
        str(RESULT_WEB),
    ], capture_output=True)
