import random
from datetime import datetime, timezone
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload
from fastapi import APIRouter, Depends, Header, HTTPException

from app.database.connection import SessionLocal, get_db
from app.database.models import CarCatalog, CollectionItem, DailyCaseClaim
from app.core.security import verify
from app.services.accounts import get_or_create_user

router = APIRouter(prefix="/api/garage", tags=["garage"])

STARTER_CARS = [
    ("bugatti-chiron", "Bugatti", "Chiron", 2016, "Hypercar", "legendary"),
    ("mercedes-amg-one", "Mercedes-AMG", "ONE", 2022, "Hypercar", "mythic"),
    ("porsche-911-gt3-rs-992", "Porsche", "911 GT3 RS (992)", 2022, "Sports car", "epic"),
    ("nissan-skyline-r34", "Nissan", "Skyline GT-R (R34)", 1999, "JDM legend", "rare"),
    ("toyota-supra-a80", "Toyota", "Supra (A80)", 1993, "JDM legend", "rare"),
    ("ferrari-f40", "Ferrari", "F40", 1987, "Classic supercar", "legendary"),
    ("lamborghini-revuelto", "Lamborghini", "Revuelto", 2023, "Supercar", "epic"),
    ("mclaren-p1", "McLaren", "P1", 2013, "Hypercar", "legendary"),
]

RARITY_WEIGHTS = [
    ("common", 52),
    ("uncommon", 25),
    ("rare", 14),
    ("epic", 6),
    ("legendary", 2),
    ("mythic", 1),
]

def init_garage_catalog():
    with SessionLocal() as db:
        for slug, make, model, year, category, rarity in STARTER_CARS:
            exists = db.query(CarCatalog).filter(CarCatalog.slug == slug).first()
            if exists:
                continue
            db.add(CarCatalog(
                slug=slug, make=make, model=model, debut_year=year,
                category=category, rarity=rarity,
                image_url=None, model_url=None, is_active=True,
            ))
        db.commit()

def _user(raw: str, db: Session):
    try:
        return get_or_create_user(db, verify(raw))
    except ValueError as exc:
        db.rollback()
        raise HTTPException(status_code=403, detail=str(exc))

def _car_json(car: CarCatalog):
    return {
        "id": car.id,
        "slug": car.slug,
        "make": car.make,
        "model": car.model,
        "debut_year": car.debut_year,
        "category": car.category,
        "rarity": car.rarity,
        "image_url": car.image_url,
        "model_url": car.model_url,
        "has_licensed_3d_asset": bool(car.model_url),
        "has_photo_asset": bool(car.image_url),
    }

@router.get("/catalog")
def catalog(raw: str = Header(alias="X-Telegram-Init-Data"), db: Session = Depends(get_db)):
    _user(raw, db)
    cars = db.query(CarCatalog).filter(CarCatalog.is_active.is_(True)).order_by(CarCatalog.make, CarCatalog.model).all()
    return {"cars": [_car_json(car) for car in cars]}

@router.get("/collection")
def collection(raw: str = Header(alias="X-Telegram-Init-Data"), db: Session = Depends(get_db)):
    user = _user(raw, db)
    rows = (
        db.query(CollectionItem)
        .options(joinedload(CollectionItem.car))
        .filter(CollectionItem.owner_id == user.telegram_id)
        .order_by(CollectionItem.acquired_at.desc())
        .all()
    )
    counts = {}
    items = []
    for row in rows:
        counts[row.car_id] = counts.get(row.car_id, 0) + 1
        items.append({
            "item_id": row.id,
            "source": row.source,
            "acquired_at": row.acquired_at,
            "duplicate_number": counts[row.car_id],
            "car": _car_json(row.car),
        })
    return {"items": items, "total": len(items), "unique_cars": len({row.car_id for row in rows})}

@router.get("/overview")
def overview(raw: str = Header(alias="X-Telegram-Init-Data"), db: Session = Depends(get_db)):
    user = _user(raw, db)
    total = db.query(func.count(CollectionItem.id)).filter(CollectionItem.owner_id == user.telegram_id).scalar() or 0
    unique = db.query(func.count(func.distinct(CollectionItem.car_id))).filter(CollectionItem.owner_id == user.telegram_id).scalar() or 0
    today = datetime.now(timezone.utc).date().isoformat()
    claimed = db.query(DailyCaseClaim.id).filter(
        DailyCaseClaim.owner_id == user.telegram_id,
        DailyCaseClaim.claim_day == today,
    ).first() is not None
    return {"total_cards": total, "unique_cars": unique, "daily_case_available": not claimed}

@router.post("/cases/daily/open")
def open_daily_case(raw: str = Header(alias="X-Telegram-Init-Data"), db: Session = Depends(get_db)):
    user = _user(raw, db)
    today = datetime.now(timezone.utc).date().isoformat()
    already = db.query(DailyCaseClaim).filter(
        DailyCaseClaim.owner_id == user.telegram_id,
        DailyCaseClaim.claim_day == today,
    ).first()
    if already:
        raise HTTPException(status_code=409, detail="Бесплатный кейс на сегодня уже открыт. Возвращайся завтра.")
    cars = db.query(CarCatalog).filter(CarCatalog.is_active.is_(True)).all()
    if not cars:
        raise HTTPException(status_code=503, detail="Каталог автомобилей пока не готов.")
    by_rarity = {}
    for car in cars:
        by_rarity.setdefault(car.rarity, []).append(car)
    available = [(rarity, weight) for rarity, weight in RARITY_WEIGHTS if by_rarity.get(rarity)]
    rarity = random.SystemRandom().choices(
        [entry[0] for entry in available],
        weights=[entry[1] for entry in available],
        k=1,
    )[0]
    car = random.SystemRandom().choice(by_rarity[rarity])
    db.add(DailyCaseClaim(owner_id=user.telegram_id, claim_day=today, car_id=car.id))
    db.add(CollectionItem(owner_id=user.telegram_id, car_id=car.id, source="daily_case"))
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Бесплатный кейс на сегодня уже открыт.")
    return {"status": "opened", "case": "daily_free", "car": _car_json(car), "duplicate_allowed": True}
