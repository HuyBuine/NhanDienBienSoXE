FROM python:3.10-slim

# System dependencies for OpenCV, ffmpeg
RUN apt-get update && apt-get install -y \
    libgl1 \
    libglib2.0-0 \
    libsm6 \
    libxext6 \
    libxrender-dev \
    libgomp1 \
    ffmpeg \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /workspace

# Install Python deps (cached layer when requirements.txt unchanged)
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Pre-download PaddleOCR models to avoid slow cold start
RUN python -c "\
from paddleocr import PaddleOCR; \
PaddleOCR(use_angle_cls=True, lang='en', use_gpu=False, show_log=False, \
text_detection_model_name='PP-OCRv5_mobile_det', \
text_recognition_model_name='en_PP-OCRv5_mobile_rec')" || true

# Copy source code (dist/ is pre-built, no Node.js needed)
COPY . .

# Create runtime directories for video processing
RUN mkdir -p data/videos outputs/pipeline_video

EXPOSE 8000

# Run from app/ directory (matches local dev: cd app && python main.py)
WORKDIR /workspace/app
CMD ["python", "main.py"]
