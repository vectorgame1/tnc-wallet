"""Free, no-stake social games for TOKENS Mini App."""
import secrets
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Header, HTTPException
from sqlalchemy.orm import Session

from app.core.security import verify
from app.database.connection import get_db
from app.services.accounts import get_or_create_user
from app.services.experience import grant_xp

router = APIRouter(prefix="/api/social-games", tags=["social-games"])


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


@router.post("/{game}")
def play_social_game(game: str, user_id: int = Depends(current_user)):
    if game == "roulette":
        number = secrets.randbelow(37)
        color = "green" if number == 0 else (
            "red" if number in {1,3,5,7,9,12,14,16,18,19,21,23,25,27,30,32,34,36}
            else "black"
        )
        result = {"number": number, "color": color}
    elif game == "dice":
        result = {"value": secrets.randbelow(6) + 1}
    elif game == "coin":
        result = {"side": "heads" if secrets.randbelow(2) == 0 else "tails"}
    else:
        raise HTTPException(status_code=404, detail="Unknown social game")

    day = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    xp = grant_xp(user_id, 5, "social_game", f"social-game:{user_id}:{day}")
    return {
        "game": game,
        "result": result,
        "xp_awarded": 5 if xp["awarded"] else 0,
        "xp": xp["xp"],
        "level": xp["level"],
        "notice": "Free social play. No stakes, paid entry, or cash-equivalent prizes.",
    }
