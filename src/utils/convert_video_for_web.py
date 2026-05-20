from pathlib import Path
import subprocess
import sys


INPUT_VIDEO = Path(r"D:\thuctap\outputs\pipeline_video\result_video.mp4")
OUT_VIDEO = Path(r"D:\thuctap\outputs\pipeline_video\result_video_web.mp4")


def main():
    print("=== Convert video sang định dạng web H.264 ===")

    # ----------------------------
    # 1. Kiểm tra file input
    # ----------------------------
    if not INPUT_VIDEO.exists() or INPUT_VIDEO.stat().st_size == 0:
        print(f"[ERROR] Không tìm thấy video input hoặc file rỗng: {INPUT_VIDEO}")
        return

    try:
        import imageio_ffmpeg
        ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        print("[ERROR] Thiếu thư viện imageio-ffmpeg, hãy chạy:")
        print("pip install imageio-ffmpeg")
        return

    # ----------------------------
    # 2. Command ffmpeg
    # ----------------------------
    cmd = [
        ffmpeg_exe,
        "-y",
        "-i", str(INPUT_VIDEO),
        "-vcodec", "libx264",
        "-preset", "veryfast",
        "-crf", "23",
        "-pix_fmt", "yuv420p",
        "-movflags", "+faststart",
        "-an",
        str(OUT_VIDEO),
    ]

    print("Chạy ffmpeg...")
    result = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )

    # ----------------------------
    # 3. In log
    # ----------------------------
    print("----- STDOUT -----")
    print(result.stdout)

    print("----- STDERR -----")
    print(result.stderr)

    if result.returncode != 0:
        print("[ERROR] FFmpeg lỗi.")
        return

    # ----------------------------
    # 4. Kiểm tra file output
    # ----------------------------
    if not OUT_VIDEO.exists() or OUT_VIDEO.stat().st_size == 0:
        print("[ERROR] Convert xong nhưng output bị rỗng hoặc không tồn tại!")
        return

    print(f"[OK] DONE — Video web đã tạo: {OUT_VIDEO}")


if __name__ == "__main__":
    main()