import os
from datetime import datetime
from pymongo import MongoClient

MONGODB_URI = os.environ.get("MONGODB_URI", "mongodb://localhost:27017")
DB_NAME = "etc_db"
PHI_TRAM = 5000  # VND

vehicles_col = None
transactions_col = None
detections_col = None
gate_status_col = None


def init_db():
    global vehicles_col, transactions_col, detections_col, gate_status_col
    try:
        client = MongoClient(MONGODB_URI, serverSelectionTimeoutMS=3000)
        client.server_info()
        db = client[DB_NAME]
        vehicles_col = db["vehicles"]
        transactions_col = db["transactions"]
        detections_col = db["detections"]
        gate_status_col = db["gate_status"]
        _seed_vehicles()
        _init_gate_status()
        print(f"[DB] Connected to MongoDB at {MONGODB_URI}")
    except Exception as e:
        print(f"[DB] MongoDB unavailable ({e}) — ETC features disabled")


def is_available() -> bool:
    return vehicles_col is not None


def _seed_vehicles():
    if vehicles_col.count_documents({}) == 0:
        vehicles_col.insert_many([
            {"bienso": "59A12345", "chuxe": "Nguyen Van A", "trangthai": "active",  "sodu": 50000},
            {"bienso": "51B67890", "chuxe": "Tran Thi B",   "trangthai": "active",  "sodu": 15000},
            {"bienso": "30H11111", "chuxe": "Le Van C",      "trangthai": "inactive","sodu": 100000},
        ])


def _init_gate_status():
    if gate_status_col.count_documents({}) == 0:
        gate_status_col.insert_one({
            "action": "close", "bienso": "", "timestamp": datetime.now().isoformat()
        })
