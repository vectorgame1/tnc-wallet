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
