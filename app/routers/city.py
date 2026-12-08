"""Persistent AUTORIA CITY builder: server-authoritative city state and mayor advisor."""
import json
import time
from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.security import verify
from app.database.connection import engine, get_db
from app.services.accounts import get_or_create_user

router = APIRouter(prefix="/api/city", tags=["autoria-city"])

BUILDINGS = {
    "home": {"name": "Жилой дом", "cost": 80, "income": 2, "residents": 8, "happiness": 1, "xp": 10},
    "shop": {"name": "Магазин", "cost": 140, "income": 6, "residents": 2, "happiness": 2, "xp": 15},
    "office": {"name": "Бизнес-центр", "cost": 260, "income": 12, "residents": 4, "happiness": 1, "xp": 22},
    "park": {"name": "Городской парк", "cost": 100, "income": 0, "residents": 0, "happiness": 8, "xp": 12},
    "cafe": {"name": "Кафе", "cost": 180, "income": 8, "residents": 2, "happiness": 4, "xp": 18},
    "clinic": {"name": "Поликлиника", "cost": 320, "income": 3, "residents": 0, "happiness": 10, "xp": 28},
}
START_COINS = 700
GRID_W = 9
GRID_H = 9
BLOCKED = {0, 1, 7, 8, 9, 17, 63, 71, 72, 73, 79, 80}
ROADS = {22, 23, 24, 25, 26, 27, 28, 31, 40, 49, 58, 67, 76}

def init_city_tables():
    with engine.begin() as conn:
        conn.execute(text("""
            CREATE TABLE IF NOT EXISTS autoria_city_states (
                user_id BIGINT PRIMARY KEY,
                state_json TEXT NOT NULL,
                updated_at BIGINT NOT NULL
            )
        """))

def player(raw: str = Header(..., alias="X-Telegram-Init-Data"), db: Session = Depends(get_db)):
    try:
        user = get_or_create_user(db, verify(raw))
        db.commit()
        return int(user.telegram_id)
    except Exception:
        db.rollback()
        raise HTTPException(status_code=401, detail="Telegram authorization failed")

class BuildRequest(BaseModel):
    building: str = Field(min_length=2, max_length=20)
    tile: int = Field(ge=0, le=80)

def fresh_state(uid: int):
    now = int(time.time())
    return {"user_id": uid, "name": "Новый город", "coins": START_COINS, "bank": 0.0,
            "buildings": {}, "expanded": False, "xp": 0, "level": 1,
            "created_at": now, "last_tick": now}

def load_state(conn, uid: int):
    row = conn.execute(text("SELECT state_json FROM autoria_city_states WHERE user_id=:uid"), {"uid": uid}).first()
    if not row:
        state = fresh_state(uid)
        conn.execute(text("INSERT INTO autoria_city_states (user_id,state_json,updated_at) VALUES (:uid,:data,:now)"),
                     {"uid": uid, "data": json.dumps(state), "now": int(time.time())})
        return state
    try:
        state = json.loads(row[0])
    except (TypeError, ValueError):
        state = fresh_state(uid)
    state.setdefault("buildings", {})
    state.setdefault("coins", START_COINS)
    state.setdefault("bank", 0)
    state.setdefault("last_tick", int(time.time()))
    state.setdefault("xp", 0)
    state.setdefault("level", 1)
    return state

def accrue(state):
    now = int(time.time())
    elapsed = max(0, min(86400 * 3, now - int(state.get("last_tick", now))))
    hourly = sum(BUILDINGS.get(item.get("type"), {}).get("income", 0) for item in state["buildings"].values())
    state["bank"] = round(float(state.get("bank", 0)) + hourly * elapsed / 3600, 3)
    state["last_tick"] = now

def totals(state):
    items = list(state["buildings"].values())
    return {
        "buildings": len(items),
        "income_per_hour": sum(BUILDINGS.get(x.get("type"), {}).get("income", 0) for x in items),
        "residents": sum(BUILDINGS.get(x.get("type"), {}).get("residents", 0) for x in items),
        "happiness": min(100, 50 + sum(BUILDINGS.get(x.get("type"), {}).get("happiness", 0) for x in items)),
    }

def progress(state):
    xp = int(state.get("xp", 0))
    level, remaining = 1, xp
    while remaining >= level * 100:
        remaining -= level * 100
        level += 1
    state["level"] = level
    return {"xp": xp, "level": level, "xp_in_level": remaining, "xp_for_next_level": level * 100}

def advisor(state):
    t = totals(state)
    count = t["buildings"]
    if count == 0:
        return {"mood": "welcome", "title": "Начни с жилого квартала", "text": "Поставь два жилых дома рядом с центральной дорогой. Жители создадут основу спроса, а затем можно открыть магазин.", "recommendation": {"building": "home", "reason": "Жители — основа развития города."}}
    homes = sum(1 for x in state["buildings"].values() if x.get("type") == "home")
    shops = sum(1 for x in state["buildings"].values() if x.get("type") in ("shop", "cafe"))
    parks = sum(1 for x in state["buildings"].values() if x.get("type") == "park")
    if homes >= 2 and shops == 0:
        return {"mood": "growth", "title": "Пора оживить улицу", "text": f"У тебя уже {t['residents']} жителей, но рядом нет мест для покупок. Магазин даст доход и повысит удобство района.", "recommendation": {"building": "shop", "reason": "Сбалансируй жильё и сервисы."}}
    if homes >= 3 and parks == 0:
        return {"mood": "care", "title": "Городу нужен зелёный уголок", "text": "Добавь парк: он повышает настроение жителей и делает район комфортнее.", "recommendation": {"building": "park", "reason": "Подними комфорт района."}}
    if t["income_per_hour"] < 15:
        return {"mood": "economy", "title": "Усиль городскую экономику", "text": f"Сейчас город приносит {t['income_per_hour']} монет в час. Магазины и офисы помогут быстрее накопить на новые районы.", "recommendation": {"building": "office", "reason": "Офис повышает городской доход."}}
    return {"mood": "good", "title": "Город развивается уверенно", "text": f"У тебя {count} построек и {t['residents']} жителей. Следи за балансом жилья, рабочих мест и зелёных зон — так мегаполис будет расти устойчиво.", "recommendation": {"building": "clinic", "reason": "Развивай общественную инфраструктуру."}}

def public_state(state):
    return {"name": state.get("name", "Мой город"), "coins": int(state["coins"]),
            "bank": round(float(state.get("bank", 0)), 2), "buildings": state["buildings"],
            "expanded": bool(state.get("expanded")), "stats": totals(state),
            "progress": progress(state), "advisor": advisor(state),
            "catalog": BUILDINGS, "grid": {"width": GRID_W, "height": GRID_H,
            "blocked": sorted(BLOCKED), "roads": sorted(ROADS), "locked": [] if state.get("expanded") else list(range(49, 81))}}

def save(conn, uid, state):
    conn.execute(text("""
        INSERT INTO autoria_city_states (user_id,state_json,updated_at)
        VALUES (:uid,:data,:now)
        ON CONFLICT (user_id) DO UPDATE SET state_json=excluded.state_json, updated_at=excluded.updated_at
    """), {"uid": uid, "data": json.dumps(state, ensure_ascii=False), "now": int(time.time())})

@router.get("/state")
def city_state(uid: int = Depends(player)):
    init_city_tables()
    with engine.begin() as conn:
        state = load_state(conn, uid)
        accrue(state)
        save(conn, uid, state)
        return public_state(state)

@router.post("/build")
def city_build(body: BuildRequest, uid: int = Depends(player)):
    init_city_tables()
    if body.building not in BUILDINGS:
        raise HTTPException(400, "Неизвестный тип постройки.")
    tile = str(body.tile)
    if body.tile in BLOCKED or body.tile in ROADS:
        raise HTTPException(400, "На этом участке нельзя строить.")
    with engine.begin() as conn:
        state = load_state(conn, uid)
        accrue(state)
        if tile in state["buildings"]:
            raise HTTPException(409, "Участок уже занят.")
        if body.tile >= 49 and not state.get("expanded"):
            raise HTTPException(403, "Сначала открой второй район.")
        definition = BUILDINGS[body.building]
        if int(state["coins"]) < definition["cost"]:
            raise HTTPException(409, f"Нужно {definition['cost']} монет.")
        state["coins"] -= definition["cost"]
        state["buildings"][tile] = {"type": body.building, "built_at": int(time.time())}
        state["xp"] = int(state.get("xp", 0)) + definition["xp"]
        save(conn, uid, state)
        return {"status": "built", "building": body.building, "tile": body.tile, **public_state(state)}

@router.post("/collect")
def city_collect(uid: int = Depends(player)):
    init_city_tables()
    with engine.begin() as conn:
        state = load_state(conn, uid)
        accrue(state)
        amount = int(state["bank"])
        if amount < 1:
            raise HTTPException(409, "Доход пока не накопился.")
        state["coins"] += amount
        state["bank"] = round(state["bank"] - amount, 3)
        save(conn, uid, state)
        return {"collected": amount, **public_state(state)}

@router.post("/expand")
def city_expand(uid: int = Depends(player)):
    init_city_tables()
    with engine.begin() as conn:
        state = load_state(conn, uid)
        accrue(state)
        if state.get("expanded"):
            raise HTTPException(409, "Второй район уже открыт.")
        if state["coins"] < 500:
            raise HTTPException(409, "Для открытия района нужно 500 монет.")
        state["coins"] -= 500
        state["expanded"] = True
        state["xp"] = int(state.get("xp", 0)) + 40
        save(conn, uid, state)
        return {"status": "expanded", **public_state(state)}
