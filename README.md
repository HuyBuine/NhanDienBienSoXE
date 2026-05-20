---
title: Vietnamese License Plate Recognition
emoji: 🚗
colorFrom: blue
colorTo: green
sdk: docker
app_port: 7860
pinned: false
---

# Nhận Diện Biển Số Xe Việt Nam

Hệ thống nhận diện biển số xe Việt Nam sử dụng YOLOv8 + PaddleOCR, giao diện web với FastAPI + React.  
Tích hợp hệ thống thu phí tự động (ETC) kết nối ESP32 điều khiển cổng vật lý.

## Tính năng

| Tính năng | Mô tả |
|-----------|-------|
| **Upload video** | Tải lên video MP4 → pipeline YOLO+OCR → video kết quả có annotation + bảng biển số |
| **Camera điện thoại** | Điện thoại quét QR → kết nối WebSocket → phát hiện biển số real-time |
| **ETC Trạm thu phí** | Nhận diện biển số → trừ phí tự động → gửi lệnh mở/đóng cổng cho ESP32 |
| **Quản lý phương tiện** | CRUD xe đăng ký, theo dõi số dư, lịch sử giao dịch |

## Tech Stack

| Layer | Công nghệ |
|-------|-----------|
| ML / CV | YOLOv8n (ultralytics), PaddleOCR PP-OCRv5, OpenCV |
| Backend | FastAPI + uvicorn (Python 3.10) |
| Frontend | React 18 + Vite |
| Database | MongoDB (xe đăng ký, giao dịch, trạng thái cổng) |
| Hardware | ESP32 + Servo SG90 + LED + Buzzer |

## Yêu cầu hệ thống

- Python 3.10+
- MongoDB *(tùy chọn — chỉ cần cho tính năng ETC)*
- Node.js 18+ *(chỉ cần nếu muốn chỉnh sửa frontend)*
- RAM ≥ 4GB *(YOLOv8 + PaddleOCR cần ~1.5GB)*
- FFmpeg *(cài tự động qua imageio-ffmpeg)*

## Cài đặt & Chạy (Local)

### 1. Cài Python dependencies

```bash
pip install -r requirements.txt
```

### 2. (Tùy chọn) Khởi động MongoDB

```bash
# Docker
docker run -d -p 27017:27017 mongo

# Hoặc cài local: https://www.mongodb.com/try/download/community
```

### 3. Khởi động backend

```bash
cd app
python main.py
# API + UI tại http://localhost:8000
```

### 4. (Tùy chọn) Chạy frontend dev mode

```bash
cd app/frontend
npm install
npm run dev
# Dev server tại https://localhost:5173
```

## Chạy bằng Docker

```bash
docker build -t vn-plate .
docker run -p 7860:7860 -e MONGODB_URI=mongodb://host.docker.internal:27017 vn-plate
# Mở http://localhost:7860
```

## Cấu hình ESP32

Mở `esp32/ETC_Gate_Controller/ETC_Gate_Controller.ino` và sửa 3 biến ở đầu file:

```cpp
const char* WIFI_SSID     = "YOUR_WIFI_SSID";
const char* WIFI_PASSWORD = "YOUR_WIFI_PASSWORD";
const char* NGROK_HOST    = "https://YOUR_SERVER_HOST";  // IP nội bộ hoặc ngrok
```

**Sơ đồ đấu dây ESP32:**

| Linh kiện | Chân ESP32 |
|-----------|------------|
| Servo SG90 (tín hiệu) | GPIO 13 |
| LED xanh (+) | GPIO 26 → 220Ω → GND |
| LED đỏ (+) | GPIO 27 → 220Ω → GND |
| Buzzer (+) | GPIO 14 |

**Thư viện Arduino cần cài:**
- `ArduinoJson` (v6+)
- `ESP32Servo`

## Demo tính năng Camera điện thoại (Local)

1. Laptop và điện thoại **cùng WiFi**
2. Mở `http://localhost:8000` trên laptop — tab **Camera Trực Tiếp** hiển thị mã QR
3. Dùng điện thoại quét QR → mở app trên trình duyệt điện thoại
4. Nhấn **Bắt đầu camera** → cấp quyền camera → bắt đầu stream
5. Desktop hiển thị bảng biển số phát hiện real-time

## Cấu trúc dự án

```
├── app/
│   ├── main.py              # FastAPI entry point
│   ├── database.py          # MongoDB connection & seed data
│   ├── routers/
│   │   ├── video.py         # Upload video + pipeline endpoints
│   │   ├── stream.py        # WebSocket camera stream
│   │   └── etc.py           # ETC toll gate endpoints
│   └── frontend/
│       ├── src/             # React source code
│       └── dist/            # Production build (served by FastAPI)
├── src/
│   ├── pipeline/
│   │   ├── pipeline_video.py  # YOLO + OCR pipeline
│   │   └── clean_history.py   # Lọc & dedup kết quả
│   ├── utils/plate_utils.py   # Chuẩn hóa & validate biển số VN
│   └── ocr/                   # OCR utilities
├── configs/                   # Config YAML files
├── models/best.pt             # YOLOv8n model đã train (~6MB)
├── esp32/
│   └── ETC_Gate_Controller/
│       └── ETC_Gate_Controller.ino  # Firmware ESP32 điều khiển cổng
├── Dockerfile
└── requirements.txt
```

## API Endpoints

| Endpoint | Method | Mô tả |
|----------|--------|-------|
| `/api/upload-video` | POST | Upload video, chạy pipeline |
| `/api/status` | GET | Trạng thái xử lý |
| `/api/results` | GET | Kết quả phát hiện (JSON) |
| `/api/result-video` | GET | Video có annotation |
| `/api/recent-plates` | GET | Biển số từ camera stream gần đây |
| `/api/ws/stream` | WebSocket | Nhận frame từ điện thoại |
| `/api/etc/vehicles` | GET/POST | Danh sách / thêm xe đăng ký |
| `/api/etc/vehicles/{bienso}` | PUT/DELETE | Cập nhật / xóa xe |
| `/api/etc/check-plate` | POST | Kiểm tra biển số, trừ phí, ra lệnh cổng |
| `/api/etc/gate-status` | GET | Trạng thái cổng (ESP32 poll endpoint) |
| `/api/etc/transactions` | GET | Lịch sử giao dịch |

## Format biển số Việt Nam

Pattern: `\d{2}[A-Z][A-Z0-9]?\d{4,6}`  
Ví dụ: `51G78143`, `49N106548`, `30H1T06548`
