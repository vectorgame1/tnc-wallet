"""AUTORIA Gems: earn-only currency, fixed-content cases and skill trivia."""
import time
import uuid

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.security import verify
from app.database.connection import engine, get_db
from app.database.models import CarCatalog
from app.services.accounts import get_or_create_user

router = APIRouter(prefix="/api/economy", tags=["autoria-economy"])

CASES = {
    "street": {
        "title": "STREET LEGENDS",
        "subtitle": "JDM-классика · фиксированная награда",
        "cost": 10,
        "car_slug": "nissan-skyline-r34",
    },
    "classic": {
        "title": "CLASSIC ICON",
        "subtitle": "Ferrari F40 · фиксированная награда",
        "cost": 20,
        "car_slug": "ferrari-f40",
    },
    "hyper": {
        "title": "HYPERCAR VAULT",
        "subtitle": "Bugatti Chiron · фиксированная награда",
        "cost": 30,
        "car_slug": "bugatti-chiron",
    },
}

QUESTIONS = {
    "garage_01": {
        "track": "garage",
        "prompt": "Какая модель Nissan получила прозвище «Godzilla»?",
        "options": ["Silvia S15", "350Z", "Skyline GT-R R34", "Micra"],
        "answer": 2,
    },
    "garage_02": {
        "track": "garage",
        "prompt": "Какая марка выпустила модель 2000GT?",
        "options": ["Mazda", "Toyota", "Honda", "Subaru"],
        "answer": 1,
    },
    "blitz_01": {
        "track": "blitz",
        "prompt": "Кто основал компанию Ferrari?",
        "options": ["Ферруччо Ламборгини", "Энцо Феррари", "Соитиро Хонда", "Киичиро Тойода"],
        "answer": 1,
    },
    "blitz_02": {
        "track": "blitz",
        "prompt": "Где расположено водительское место в McLaren F1?",
        "options": ["Слева", "Справа", "По центру", "Сзади"],
        "answer": 2,
    },
}
GEM_REWARD = 5


def init_economy_tables():
    statements = [
        """
        CREATE TABLE IF NOT EXISTS autoria_gem_wallets (
            user_id BIGINT PRIMARY KEY,
            balance BIGINT NOT NULL DEFAULT 0 CHECK (balance >= 0)
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS autoria_gem_transactions (
            operation_id VARCHAR(36) PRIMARY KEY,
            user_id BIGINT NOT NULL,
            amount BIGINT NOT NULL,
            kind VARCHAR(32) NOT NULL,
            description VARCHAR(255) NOT NULL DEFAULT '',
            reference VARCHAR(128) UNIQUE,
            created_at BIGINT NOT NULL
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS autoria_quiz_claims (
            user_id BIGINT NOT NULL,
            claim_day VARCHAR(10) NOT NULL,
            question_id VARCHAR(32) NOT NULL,
            answer_index INTEGER NOT NULL,
            is_correct BOOLEAN NOT NULL,
            gems_awarded INTEGER NOT NULL DEFAULT 0,
            created_at BIGINT NOT NULL,
            PRIMARY KEY (user_id, claim_day, question_id)
        )
        """,
        "CREATE INDEX IF NOT EXISTS idx_autoria_gem_tx_user_created ON autoria_gem_transactions (user_id, created_at DESC)",
    ]
    with engine.begin() as conn:
        for statement in statements:
            conn.execute(text(statement))


def player(
    x_telegram_init_data: str = Header(..., alias="X-Telegram-Init-Data"),
    db: Session = Depends(get_db),
):
    try:
        user = get_or_create_user(db, verify(x_telegram_init_data))
        db.commit()
        return int(user.telegram_id)
    except Exception:
        db.rollback()
        raise HTTPException(status_code=401, detail="Telegram authorization failed")


def _day():
    return time.strftime("%Y-%m-%d", time.gmtime())


def _wallet(uid: int):
    init_economy_tables()
    with engine.begin() as conn:
        conn.execute(
            text("INSERT INTO autoria_gem_wallets (user_id, balance) VALUES (:uid, 0) ON CONFLICT (user_id) DO NOTHING"),
            {"uid": uid},
        )
        row = conn.execute(
            text("SELECT balance FROM autoria_gem_wallets WHERE user_id=:uid"),
            {"uid": uid},
        ).first()
    return int(row[0]) if row else 0


class QuizAnswer(BaseModel):
    answer_index: int = Field(ge=0, le=3)


@router.get("/state")
def economy_state(uid: int = Depends(player), db: Session = Depends(get_db)):
    init_economy_tables()
    day = _day()
    balance = _wallet(uid)
    claimed = {}
    with engine.connect() as conn:
        rows = conn.execute(
            text("""
                SELECT question_id, is_correct, gems_awarded
                FROM autoria_quiz_claims
                WHERE user_id=:uid AND claim_day=:day
            """),
            {"uid": uid, "day": day},
        ).mappings().all()
    claimed = {row["question_id"]: row for row in rows}

    cases = []
    for case_id, case in CASES.items():
        car = db.query(CarCatalog).filter(
            CarCatalog.slug == case["car_slug"],
            CarCatalog.is_active.is_(True),
        ).first()
        if not car:
            continue
        cases.append({
            "id": case_id,
            "title": case["title"],
            "subtitle": case["subtitle"],
            "cost": case["cost"],
            "car": {
                "id": car.id,
                "slug": car.slug,
                "make": car.make,
                "model": car.model,
                "debut_year": car.debut_year,
                "category": car.category,
                "rarity": car.rarity,
            },
        })

    tracks = [
        {"id": "garage", "title": "ГАРАЖНЫЙ КВИЗ", "subtitle": "Проверь знания о JDM и легендах"},
        {"id": "blitz", "title": "МАРОЧНЫЙ БЛИЦ", "subtitle": "Короткая викторина об автопроизводителях"},
    ]
    quizzes = []
    for track in tracks:
        questions = []
        for question_id, question in QUESTIONS.items():
            if question["track"] != track["id"]:
                continue
            claim = claimed.get(question_id)
            questions.append({
                "id": question_id,
                "prompt": question["prompt"],
                "options": question["options"],
                "answered": bool(claim),
                "correct": bool(claim["is_correct"]) if claim else None,
                "gems_awarded": int(claim["gems_awarded"]) if claim else 0,
                "reward": GEM_REWARD,
            })
        quizzes.append({**track, "questions": questions})

    return {
        "balance": balance,
        "currency": "GEMS",
        "currency_note": "Игровые очки AUTORIA: нельзя купить за деньги или вывести.",
        "daily_quiz_limit": len(QUESTIONS),
        "daily_max_reward": len(QUESTIONS) * GEM_REWARD,
        "cases": cases,
        "quizzes": quizzes,
    }


@router.post("/quiz/{question_id}/answer")
def answer_quiz(
    question_id: str,
    data: QuizAnswer,
    uid: int = Depends(player),
):
    init_economy_tables()
    question = QUESTIONS.get(question_id)
    if not question:
        raise HTTPException(status_code=404, detail="Вопрос не найден")
    if data.answer_index >= len(question["options"]):
        raise HTTPException(status_code=400, detail="Такого варианта ответа нет")

    day = _day()
    correct = data.answer_index == question["answer"]
    reward = GEM_REWARD if correct else 0
    now = int(time.time())
    try:
        with engine.begin() as conn:
            inserted = conn.execute(
                text("""
                    INSERT INTO autoria_quiz_claims
                    (user_id, claim_day, question_id, answer_index, is_correct, gems_awarded, created_at)
                    VALUES (:uid, :day, :qid, :answer, :correct, :reward, :created)
                    ON CONFLICT (user_id, claim_day, question_id) DO NOTHING
                """),
                {
                    "uid": uid, "day": day, "qid": question_id,
                    "answer": data.answer_index, "correct": correct,
                    "reward": reward, "created": now,
                },
            )
            if inserted.rowcount != 1:
                raise HTTPException(status_code=409, detail="На сегодня этот вопрос уже пройден")

            if reward:
                conn.execute(
                    text("INSERT INTO autoria_gem_wallets (user_id, balance) VALUES (:uid, 0) ON CONFLICT (user_id) DO NOTHING"),
                    {"uid": uid},
                )
                conn.execute(
                    text("UPDATE autoria_gem_wallets SET balance=balance+:reward WHERE user_id=:uid"),
                    {"uid": uid, "reward": reward},
                )
                conn.execute(
                    text("""
                        INSERT INTO autoria_gem_transactions
                        (operation_id,user_id,amount,kind,description,reference,created_at)
                        VALUES (:op,:uid,:amount,'quiz_reward','Награда за викторину',:ref,:created)
                    """),
                    {
                        "op": str(uuid.uuid4()), "uid": uid, "amount": reward,
                        "ref": f"quiz:{uid}:{day}:{question_id}", "created": now,
                    },
                )
            row = conn.execute(
                text("SELECT balance FROM autoria_gem_wallets WHERE user_id=:uid"),
                {"uid": uid},
            ).first()
        return {
            "correct": correct,
            "gems_awarded": reward,
            "balance": int(row[0]) if row else 0,
            "message": "Верно! +5 GEMS" if correct else "Не угадал. Попробуй следующий вопрос завтра.",
            "correct_option": question["options"][question["answer"]],
        }
    except HTTPException:
        raise


@router.post("/cases/{case_id}/open")
def open_gem_case(
    case_id: str,
    uid: int = Depends(player),
    db: Session = Depends(get_db),
):
    init_economy_tables()
    case = CASES.get(case_id)
    if not case:
        raise HTTPException(status_code=404, detail="Кейс не найден")
    car = db.query(CarCatalog).filter(
        CarCatalog.slug == case["car_slug"],
        CarCatalog.is_active.is_(True),
    ).first()
    if not car:
        raise HTTPException(status_code=503, detail="Автомобиль пока отсутствует в каталоге")

    now = int(time.time())
    item_id = None
    try:
        with engine.begin() as conn:
            conn.execute(
                text("INSERT INTO autoria_gem_wallets (user_id, balance) VALUES (:uid, 0) ON CONFLICT (user_id) DO NOTHING"),
                {"uid": uid},
            )
            debit = conn.execute(
                text("""
                    UPDATE autoria_gem_wallets SET balance=balance-:cost
                    WHERE user_id=:uid AND balance>=:cost
                """),
                {"uid": uid, "cost": case["cost"]},
            )
            if debit.rowcount != 1:
                raise HTTPException(status_code=409, detail="Недостаточно GEMS. Заработай кристаллы в ежедневных играх.")
            conn.execute(
                text("""
                    INSERT INTO autoria_gem_transactions
                    (operation_id,user_id,amount,kind,description,reference,created_at)
                    VALUES (:op,:uid,:amount,'case_open','Открытие кейса AUTORIA',:ref,:created)
                """),
                {
                    "op": str(uuid.uuid4()), "uid": uid, "amount": -case["cost"],
                    "ref": "case:" + uuid.uuid4().hex, "created": now,
                },
            )
            result = conn.execute(
                text("""
                    INSERT INTO tokens_collection_items (owner_id,car_id,source,acquired_at)
                    VALUES (:uid,:car,'gem_case',:created)
                """),
                {"uid": uid, "car": car.id, "created": now},
            )
            item_id = result.lastrowid
            balance_row = conn.execute(
                text("SELECT balance FROM autoria_gem_wallets WHERE user_id=:uid"),
                {"uid": uid},
            ).first()
        db.commit()
    except HTTPException:
        raise
    return {
        "status": "opened",
        "case": case_id,
        "cost": case["cost"],
        "balance": int(balance_row[0]) if balance_row else 0,
        "item_id": item_id,
        "car": {
            "id": car.id, "slug": car.slug, "make": car.make, "model": car.model,
            "debut_year": car.debut_year, "category": car.category, "rarity": car.rarity,
            "image_url": car.image_url, "model_url": car.model_url,
            "has_3d_asset": bool(car.model_url),
        },
    }
