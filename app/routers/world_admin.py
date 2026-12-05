from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.security import verify
from app.core.config import settings
from app.database.connection import get_db
from app.database.models import User, CarCatalog, CollectionItem
from app.services.accounts import get_or_create_user

router = APIRouter(prefix="/api/world/admin", tags=["AUTORIA World admin"])


def _admin(raw: str, db: Session) -> User:
    if not settings.ADMIN_IDS:
        raise HTTPException(503, "Администраторы не настроены: добавьте ADMIN_IDS в переменные окружения Render.")
    try:
        user = get_or_create_user(db, verify(raw))
        if int(user.telegram_id) not in settings.ADMIN_IDS:
            db.rollback()
            raise HTTPException(403, "Доступ только для администратора AUTORIA.")
        db.commit()
        return user
    except HTTPException:
        raise
    except ValueError:
        db.rollback()
        raise HTTPException(401, "Не удалось подтвердить Telegram-аккаунт.")


class VehicleGrant(BaseModel):
    user_id: int = Field(gt=0, le=9223372036854775807)
    car_id: int = Field(gt=0)
    reason: str = Field(default="Подарок администратора AUTORIA", min_length=1, max_length=180)


@router.get("/overview")
def overview(raw: str = Header(alias="X-Telegram-Init-Data"), db: Session = Depends(get_db)):
    admin = _admin(raw, db)
    players = db.query(User).count()
    cars = db.query(CarCatalog).filter(CarCatalog.is_active.is_(True)).count()
    grants = db.query(CollectionItem).filter(CollectionItem.source == "admin_grant").count()
    return {"admin_id": int(admin.telegram_id), "players": players, "catalog_cars": cars, "granted_cars": grants}


@router.get("/players")
def players(q: str = "", raw: str = Header(alias="X-Telegram-Init-Data"), db: Session = Depends(get_db)):
    _admin(raw, db)
    query = db.query(User)
    if q.strip():
        term = q.strip()[:64]
        if term.isdigit():
            query = query.filter(User.telegram_id == int(term))
        else:
            query = query.filter(User.username.ilike(f"%{term}%"))
    rows = query.order_by(User.created_at.desc()).limit(100).all()
    return {"players": [{"id": int(u.telegram_id), "username": u.username, "first_name": u.first_name, "blocked": bool(u.blocked)} for u in rows]}


@router.get("/catalog")
def catalog(raw: str = Header(alias="X-Telegram-Init-Data"), db: Session = Depends(get_db)):
    _admin(raw, db)
    rows = db.query(CarCatalog).filter(CarCatalog.is_active.is_(True)).order_by(CarCatalog.make, CarCatalog.model).all()
    return {"cars": [{"id": c.id, "slug": c.slug, "name": f"{c.make} {c.model}", "year": c.debut_year, "image_url": c.image_url} for c in rows]}


@router.get("/grants")
def recent_grants(raw: str = Header(alias="X-Telegram-Init-Data"), db: Session = Depends(get_db)):
    _admin(raw, db)
    rows = (db.query(CollectionItem).filter(CollectionItem.source == "admin_grant")
            .order_by(CollectionItem.acquired_at.desc()).limit(100).all())
    grants = []
    for row in rows:
        owner = db.get(User, row.owner_id)
        car = db.get(CarCatalog, row.car_id)
        grants.append({"item_id": row.id, "user_id": int(row.owner_id),
                       "username": owner.username if owner else None,
                       "car": f"{car.make} {car.model}" if car else "Удалённая модель",
                       "source": row.source, "acquired_at": row.acquired_at})
    return {"grants": grants}


@router.post("/grant")
def grant_vehicle(body: VehicleGrant, raw: str = Header(alias="X-Telegram-Init-Data"), db: Session = Depends(get_db)):
    admin = _admin(raw, db)
    player = db.get(User, body.user_id)
    if player is None:
        raise HTTPException(404, "Игрок не найден. Он должен сначала войти в AUTORIA.")
    if player.blocked:
        raise HTTPException(403, "Нельзя выдавать автомобили заблокированному аккаунту.")
    car = db.query(CarCatalog).filter(CarCatalog.id == body.car_id, CarCatalog.is_active.is_(True)).first()
    if car is None:
        raise HTTPException(404, "Автомобиль не найден или снят с публикации.")
    item = CollectionItem(owner_id=player.telegram_id, car_id=car.id, source="admin_grant")
    db.add(item)
    db.commit()
    db.refresh(item)
    return {"status": "granted", "item_id": item.id, "user_id": int(player.telegram_id),
            "car": f"{car.make} {car.model}", "reason": body.reason,
            "admin_id": int(admin.telegram_id), "acquired_at": item.acquired_at}


@router.delete("/grants/{item_id}")
def revoke_vehicle(item_id: int, raw: str = Header(alias="X-Telegram-Init-Data"), db: Session = Depends(get_db)):
    admin = _admin(raw, db)
    item = db.query(CollectionItem).filter(CollectionItem.id == item_id, CollectionItem.source == "admin_grant").first()
    if item is None:
        raise HTTPException(404, "Выданный администратором автомобиль не найден.")
    owner_id, car_id = int(item.owner_id), int(item.car_id)
    db.delete(item)
    db.commit()
    return {"status": "revoked", "item_id": item_id, "user_id": owner_id, "car_id": car_id, "admin_id": int(admin.telegram_id)}
