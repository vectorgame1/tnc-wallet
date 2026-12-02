"""AUTORIA collector progression endpoints."""
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Header, HTTPException
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.security import verify
from app.database.connection import get_db
from app.services.accounts import get_or_create_user
from app.services.experience import DAILY_XP, get_progress, grant_xp, init_experience_tables

router = APIRouter(prefix="/api/progress", tags=["progress"])


def current_user(
    x_telegram_init_data: str = Header(..., alias="X-Telegram-Init-Data"),
    db: Session = Depends(get_db),
) -> int:
    try:
        user = get_or_create_user(db, verify(x_telegram_init_data))
        db.commit()
        return int(user.telegram_id)
    except Exception:
        db.rollback()
        raise HTTPException(status_code=401, detail="Telegram authorization failed")


@router.get("")
def progress(user_id: int = Depends(current_user)):
    return get_progress(user_id)


@router.get("/daily/status")
def daily_status(user_id: int = Depends(current_user), db: Session = Depends(get_db)):
    init_experience_tables()
    day = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    reference = f"daily:{user_id}:{day}"
    claimed = db.execute(
        text("SELECT 1 FROM tokens_xp_events WHERE reference=:reference LIMIT 1"),
        {"reference": reference},
    ).first() is not None
    return {"claimed": claimed, "daily_xp": DAILY_XP}


@router.post("/daily")
def daily_reward(user_id: int = Depends(current_user)):
    day = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    result = grant_xp(user_id, DAILY_XP, "daily_checkin", f"daily:{user_id}:{day}")
    result["daily_reward"] = DAILY_XP if result["awarded"] else 0
    return result


QUESTS = {
    "first_car": {"title": "Первая машина", "description": "Добавь первый автомобиль в гараж", "target": 1, "reward": 50, "metric": "cards"},
    "three_unique": {"title": "Коллекционер", "description": "Собери 3 разные модели", "target": 3, "reward": 100, "metric": "unique"},
}


@router.get("/quests")
def list_quests(user_id: int = Depends(current_user), db: Session = Depends(get_db)):
    init_experience_tables()
    counts = db.execute(text("""
        SELECT COUNT(*) AS cards, COUNT(DISTINCT car_id) AS unique_cars
        FROM tokens_collection_items WHERE owner_id=:uid
    """), {"uid": user_id}).mappings().one()
    day = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    daily_ref = f"daily:{user_id}:{day}"
    claimed_refs = {
        row[0] for row in db.execute(text("""
            SELECT reference FROM tokens_xp_events
            WHERE user_id=:uid AND (reference=:daily OR reference LIKE :quest_prefix)
        """), {"uid": user_id, "daily": daily_ref, "quest_prefix": f"quest:{user_id}:%"}).all()
    }
    items = [{
        "id": "daily_visit", "title": "Ежедневный визит",
        "description": "Забери награду за вход сегодня", "progress": 1,
        "target": 1, "reward": DAILY_XP, "claimed": daily_ref in claimed_refs,
        "ready": True,
    }]
    for quest_id, quest in QUESTS.items():
        progress_value = int(counts["cards"] if quest["metric"] == "cards" else counts["unique_cars"])
        items.append({
            "id": quest_id, "title": quest["title"], "description": quest["description"],
            "progress": min(progress_value, quest["target"]), "target": quest["target"],
            "reward": quest["reward"], "claimed": f"quest:{user_id}:{quest_id}" in claimed_refs,
            "ready": progress_value >= quest["target"],
        })
    return {"quests": items}


@router.post("/quests/{quest_id}/claim")
def claim_quest(quest_id: str, user_id: int = Depends(current_user), db: Session = Depends(get_db)):
    init_experience_tables()
    if quest_id == "daily_visit":
        day = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        result = grant_xp(user_id, DAILY_XP, "daily_checkin", f"daily:{user_id}:{day}")
        result["daily_reward"] = DAILY_XP if result["awarded"] else 0
        return result
    quest = QUESTS.get(quest_id)
    if not quest:
        raise HTTPException(status_code=404, detail="Задание не найдено")
    counts = db.execute(text("""
        SELECT COUNT(*) AS cards, COUNT(DISTINCT car_id) AS unique_cars
        FROM tokens_collection_items WHERE owner_id=:uid
    """), {"uid": user_id}).mappings().one()
    current = int(counts["cards"] if quest["metric"] == "cards" else counts["unique_cars"])
    if current < quest["target"]:
        raise HTTPException(status_code=409, detail="Сначала выполни условие задания")
    return grant_xp(user_id, quest["reward"], f"quest_{quest_id}", f"quest:{user_id}:{quest_id}")
