import sys
from pathlib import Path
from datetime import datetime, timedelta
from typing import Optional

from fastapi import APIRouter
from fastapi.responses import JSONResponse
from pydantic import BaseModel

COOLDOWN_MINUTES = 2

APP_DIR = Path(__file__).resolve().parent.parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

import database as db

router = APIRouter(prefix="/etc")


class VehicleIn(BaseModel):
    bienso: str
    chuxe: str
    trangthai: str = "active"
    sodu: int = 0


class UpdateVehicle(BaseModel):
    chuxe: Optional[str] = None
    trangthai: Optional[str] = None
    sodu: Optional[int] = None


class CheckPlateIn(BaseModel):
    bienso: str


def _no_db():
    return JSONResponse({"error": "MongoDB không khả dụng"}, status_code=503)


def _clean(doc: dict) -> dict:
    if doc and "_id" in doc:
        doc["_id"] = str(doc["_id"])
    return doc


@router.get("/vehicles")
def list_vehicles():
    if not db.is_available():
        return _no_db()
    return [_clean(v) for v in db.vehicles_col.find()]


@router.post("/vehicles")
def add_vehicle(v: VehicleIn):
    if not db.is_available():
        return _no_db()
    bienso = v.bienso.upper().strip()
    if db.vehicles_col.find_one({"bienso": bienso}):
        return JSONResponse({"error": "Biển số đã tồn tại"}, status_code=400)
    doc = {"bienso": bienso, "chuxe": v.chuxe, "trangthai": v.trangthai, "sodu": v.sodu}
    db.vehicles_col.insert_one(doc)
    return _clean(doc)


@router.put("/vehicles/{bienso}")
def update_vehicle(bienso: str, data: UpdateVehicle):
    if not db.is_available():
        return _no_db()
    update = {k: v for k, v in data.model_dump().items() if v is not None}
    if not update:
        return JSONResponse({"error": "Không có gì để cập nhật"}, status_code=400)
    result = db.vehicles_col.find_one_and_update(
        {"bienso": bienso.upper()},
        {"$set": update},
        return_document=True,
    )
    if not result:
        return JSONResponse({"error": "Không tìm thấy xe"}, status_code=404)
    return _clean(result)


@router.delete("/vehicles/{bienso}")
def delete_vehicle(bienso: str):
    if not db.is_available():
        return _no_db()
    r = db.vehicles_col.delete_one({"bienso": bienso.upper()})
    if r.deleted_count == 0:
        return JSONResponse({"error": "Không tìm thấy xe"}, status_code=404)
    return {"ok": True}


@router.post("/check-plate")
def check_plate(data: CheckPlateIn):
    if not db.is_available():
        return _no_db()

    import re
    bienso = re.sub(r"[^A-Z0-9]", "", data.bienso.upper())

    now = datetime.now()

    # Cooldown: kiểm tra giao dịch thành công gần nhất trong DB
    last_tx = db.transactions_col.find_one(
        {"bienso": bienso, "result": "success"},
        sort=[("timestamp", -1)]
    )
    if last_tx:
        try:
            last_time = datetime.fromisoformat(last_tx["timestamp"])
            if now - last_time < timedelta(minutes=COOLDOWN_MINUTES):
                remaining = COOLDOWN_MINUTES * 60 - int((now - last_time).total_seconds())
                return JSONResponse({"result": "cooldown", "bienso": bienso,
                                     "message": f"Biển số vừa qua trạm, chờ {remaining}s"},
                                    status_code=429)
        except Exception:
            pass

    vehicle = db.vehicles_col.find_one({"bienso": bienso})
    if not vehicle:
        _set_gate("close", bienso)
        return {"result": "fail_not_found", "bienso": bienso,
                "message": "Biển số không tồn tại trong hệ thống"}

    if vehicle["trangthai"] != "active":
        _set_gate("close", bienso)
        return {"result": "fail_inactive", "bienso": bienso, "chuxe": vehicle["chuxe"],
                "message": "Phương tiện đã bị khóa"}

    if vehicle["sodu"] < db.PHI_TRAM:
        _set_gate("close", bienso)
        return {"result": "fail_insufficient", "bienso": bienso, "chuxe": vehicle["chuxe"],
                "sodu": vehicle["sodu"], "phi_tram": db.PHI_TRAM,
                "message": f"Số dư không đủ (cần {db.PHI_TRAM:,}đ, còn {vehicle['sodu']:,}đ)"}

    sodu_truoc = vehicle["sodu"]
    sodu_sau = sodu_truoc - db.PHI_TRAM
    db.vehicles_col.update_one({"bienso": bienso}, {"$set": {"sodu": sodu_sau}})

    tx = {
        "bienso": bienso, "chuxe": vehicle["chuxe"],
        "phi_tram": db.PHI_TRAM, "sodu_truoc": sodu_truoc, "sodu_sau": sodu_sau,
        "result": "success", "timestamp": datetime.now().isoformat(),
    }
    db.transactions_col.insert_one(tx)
    _set_gate("open", bienso)

    return {"result": "success", "bienso": bienso, "chuxe": vehicle["chuxe"],
            "phi_tram": db.PHI_TRAM, "sodu_truoc": sodu_truoc, "sodu_sau": sodu_sau,
            "message": f"Thanh toán thành công. Số dư còn: {sodu_sau:,}đ"}


def _set_gate(action: str, bienso: str):
    db.gate_status_col.update_one(
        {},
        {"$set": {"action": action, "bienso": bienso, "timestamp": datetime.now().isoformat()}},
        upsert=True,
    )


@router.get("/gate-status")
def gate_status():
    if not db.is_available():
        return _no_db()
    doc = db.gate_status_col.find_one()
    return _clean(doc) if doc else {"action": "close", "bienso": "", "timestamp": ""}


@router.get("/transactions")
def list_transactions():
    if not db.is_available():
        return _no_db()
    txs = list(db.transactions_col.find().sort("timestamp", -1).limit(20))
    return [_clean(t) for t in txs]
