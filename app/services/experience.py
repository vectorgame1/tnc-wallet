"""TOKENS experience system; additive tables only, preserving legacy wallet data."""
import time
import uuid

from sqlalchemy import text
from app.database.connection import engine

DAILY_XP = 25


def init_experience_tables():
    with engine.begin() as conn:
        conn.execute(text("""
            CREATE TABLE IF NOT EXISTS tokens_xp_profiles (
                user_id BIGINT PRIMARY KEY,
                xp BIGINT NOT NULL DEFAULT 0 CHECK (xp >= 0),
                level INTEGER NOT NULL DEFAULT 1 CHECK (level >= 1),
                updated_at BIGINT NOT NULL
            )
        """))
        conn.execute(text("""
            CREATE TABLE IF NOT EXISTS tokens_xp_events (
                id VARCHAR(36) PRIMARY KEY,
                user_id BIGINT NOT NULL,
                amount BIGINT NOT NULL CHECK (amount > 0),
                reason VARCHAR(80) NOT NULL,
                reference VARCHAR(128) NOT NULL UNIQUE,
                created_at BIGINT NOT NULL
            )
        """))
        conn.execute(text("""
            CREATE INDEX IF NOT EXISTS idx_tokens_xp_events_user_created
            ON tokens_xp_events (user_id, created_at DESC)
        """))


def level_for_xp(xp: int) -> int:
    """Each next level requires 100 * current_level XP."""
    remaining = max(0, int(xp))
    level = 1
    while remaining >= level * 100:
        remaining -= level * 100
        level += 1
    return level


def get_progress(user_id: int) -> dict:
    init_experience_tables()
    with engine.begin() as conn:
        conn.execute(text("""
            INSERT INTO tokens_xp_profiles (user_id, xp, level, updated_at)
            VALUES (:uid, 0, 1, :now)
            ON CONFLICT (user_id) DO NOTHING
        """), {"uid": int(user_id), "now": int(time.time())})
        row = conn.execute(text("""
            SELECT xp, level, updated_at FROM tokens_xp_profiles
            WHERE user_id=:uid
        """), {"uid": int(user_id)}).mappings().one()
    xp = int(row["xp"])
    level = level_for_xp(xp)
    with engine.begin() as conn:
        conn.execute(text("UPDATE tokens_xp_profiles SET level=:level WHERE user_id=:uid"), {"level": level, "uid": int(user_id)})
    return {"xp": xp, "level": level, "xp_in_level": xp - sum(i * 100 for i in range(1, level)),
            "xp_for_next_level": level * 100, "updated_at": int(row["updated_at"])}


def grant_xp(user_id: int, amount: int, reason: str, reference: str) -> dict:
    init_experience_tables()
    user_id, amount = int(user_id), int(amount)
    reason, reference = str(reason)[:80], str(reference)[:128]
    if amount < 1 or amount > 10000:
        raise ValueError("XP amount must be between 1 and 10,000.")
    if not reference:
        raise ValueError("XP reference is required.")
    now = int(time.time())
    with engine.begin() as conn:
        conn.execute(text("""
            INSERT INTO tokens_xp_profiles (user_id, xp, level, updated_at)
            VALUES (:uid, 0, 1, :now)
            ON CONFLICT (user_id) DO NOTHING
        """), {"uid": user_id, "now": now})
        inserted = conn.execute(text("""
            INSERT INTO tokens_xp_events (id, user_id, amount, reason, reference, created_at)
            VALUES (:id, :uid, :amount, :reason, :reference, :now)
            ON CONFLICT (reference) DO NOTHING
        """), {"id": str(uuid.uuid4()), "uid": user_id, "amount": amount,
               "reason": reason, "reference": reference, "now": now})
        if inserted.rowcount == 1:
            conn.execute(text("""
                UPDATE tokens_xp_profiles SET xp=xp+:amount, updated_at=:now
                WHERE user_id=:uid
            """), {"amount": amount, "now": now, "uid": user_id})
        row = conn.execute(text("""
            SELECT xp, updated_at FROM tokens_xp_profiles WHERE user_id=:uid
        """), {"uid": user_id}).mappings().one()
    xp = int(row["xp"])
    level = level_for_xp(xp)
    conn_update = None
    with engine.begin() as conn_update:
        conn_update.execute(text("UPDATE tokens_xp_profiles SET level=:level WHERE user_id=:uid"), {"level": level, "uid": user_id})
    return {"awarded": inserted.rowcount == 1, "amount": amount if inserted.rowcount == 1 else 0,
            "xp": xp, "level": level, "xp_in_level": xp - sum(i * 100 for i in range(1, level)),
            "xp_for_next_level": level * 100}
