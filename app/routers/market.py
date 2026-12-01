from datetime import datetime, timezone
from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session, joinedload
from sqlalchemy import and_

from app.database.connection import get_db
from app.database.models import CarCatalog, CollectionItem, MarketListing, MarketOffer
from app.core.security import verify
from app.services.accounts import get_or_create_user

router = APIRouter(prefix="/api/market", tags=["AUTORIA market"])

def _user(raw: str, db: Session):
    try:
        user = get_or_create_user(db, verify(raw))
        db.commit()
        return user
    except ValueError as exc:
        db.rollback()
        raise HTTPException(status_code=403, detail=str(exc))

def _car(car):
    return {
        "id": car.id, "slug": car.slug, "make": car.make, "model": car.model,
        "debut_year": car.debut_year, "category": car.category, "rarity": car.rarity,
        "image_url": car.image_url, "model_url": car.model_url,
    }

def _listing_json(row):
    return {
        "id": row.id, "seller_id": row.seller_id, "item_id": row.item_id,
        "note": row.note, "created_at": row.created_at,
        "car": _car(row.item.car),
    }

def _offer_json(row):
    return {
        "id": row.id, "listing_id": row.listing_id,
        "proposer_id": row.proposer_id, "offered_item_id": row.offered_item_id,
        "message": row.message, "status": row.status, "created_at": row.created_at,
        "offered_car": _car(row.offered_item.car),
        "requested_car": _car(row.listing.item.car),
    }

class CreateListing(BaseModel):
    item_id: int = Field(gt=0)
    note: str = Field(default="", max_length=240)

class CreateOffer(BaseModel):
    offered_item_id: int = Field(gt=0)
    message: str = Field(default="", max_length=240)

@router.get("/listings")
def listings(raw: str = Header(alias="X-Telegram-Init-Data"), db: Session = Depends(get_db)):
    _user(raw, db)
    rows = (db.query(MarketListing)
        .options(joinedload(MarketListing.item).joinedload(CollectionItem.car))
        .filter(MarketListing.status == "active")
        .order_by(MarketListing.created_at.desc()).limit(100).all())
    return {"listings": [_listing_json(row) for row in rows]}

@router.get("/my-listings")
def my_listings(raw: str = Header(alias="X-Telegram-Init-Data"), db: Session = Depends(get_db)):
    user = _user(raw, db)
    rows = (db.query(MarketListing)
        .options(joinedload(MarketListing.item).joinedload(CollectionItem.car))
        .filter(MarketListing.seller_id == user.telegram_id, MarketListing.status == "active")
        .order_by(MarketListing.created_at.desc()).all())
    return {"listings": [_listing_json(row) for row in rows]}

@router.post("/listings")
def create_listing(body: CreateListing, raw: str = Header(alias="X-Telegram-Init-Data"), db: Session = Depends(get_db)):
    user = _user(raw, db)
    item = db.query(CollectionItem).filter(
        CollectionItem.id == body.item_id, CollectionItem.owner_id == user.telegram_id
    ).with_for_update().first()
    if not item:
        raise HTTPException(404, "Эта машина не найдена в твоём гараже.")
    existing = db.query(MarketListing).filter(
        MarketListing.item_id == item.id, MarketListing.status == "active"
    ).first()
    if existing:
        raise HTTPException(409, "Эта машина уже выставлена на рынок.")
    row = MarketListing(seller_id=user.telegram_id, item_id=item.id, note=body.note.strip(), status="active")
    db.add(row)
    db.commit()
    return {"status": "listed", "listing_id": row.id}

@router.delete("/listings/{listing_id}")
def cancel_listing(listing_id: int, raw: str = Header(alias="X-Telegram-Init-Data"), db: Session = Depends(get_db)):
    user = _user(raw, db)
    row = db.query(MarketListing).filter(MarketListing.id == listing_id).with_for_update().first()
    if not row or row.seller_id != user.telegram_id:
        raise HTTPException(404, "Объявление не найдено.")
    if row.status != "active":
        raise HTTPException(409, "Объявление уже закрыто.")
    row.status = "cancelled"
    db.query(MarketOffer).filter(
        MarketOffer.listing_id == row.id, MarketOffer.status == "pending"
    ).update({MarketOffer.status: "declined"}, synchronize_session=False)
    db.commit()
    return {"status": "cancelled"}

@router.post("/listings/{listing_id}/offers")
def create_offer(listing_id: int, body: CreateOffer, raw: str = Header(alias="X-Telegram-Init-Data"), db: Session = Depends(get_db)):
    user = _user(raw, db)
    listing = db.query(MarketListing).filter(
        MarketListing.id == listing_id, MarketListing.status == "active"
    ).with_for_update().first()
    if not listing:
        raise HTTPException(404, "Объявление уже недоступно.")
    if listing.seller_id == user.telegram_id:
        raise HTTPException(400, "Нельзя предложить обмен самому себе.")
    offered = db.query(CollectionItem).filter(
        CollectionItem.id == body.offered_item_id, CollectionItem.owner_id == user.telegram_id
    ).with_for_update().first()
    if not offered:
        raise HTTPException(404, "Предлагаемая машина не найдена в твоём гараже.")
    if offered.id == listing.item_id:
        raise HTTPException(400, "Нельзя обменять машину на саму себя.")
    active_offer = db.query(MarketOffer).filter(
        MarketOffer.listing_id == listing.id,
        MarketOffer.proposer_id == user.telegram_id,
        MarketOffer.status == "pending"
    ).first()
    if active_offer:
        raise HTTPException(409, "У тебя уже есть активное предложение по этому объявлению.")
    offered_is_listed = db.query(MarketListing.id).filter(
        MarketListing.item_id == offered.id, MarketListing.status == "active"
    ).first()
    if offered_is_listed:
        raise HTTPException(409, "Сначала сними предлагаемую машину со своего объявления.")
    row = MarketOffer(listing_id=listing.id, proposer_id=user.telegram_id,
                      offered_item_id=offered.id, message=body.message.strip(), status="pending")
    db.add(row)
    db.commit()
    return {"status": "sent", "offer_id": row.id}

@router.get("/offers")
def my_offers(raw: str = Header(alias="X-Telegram-Init-Data"), db: Session = Depends(get_db)):
    user = _user(raw, db)
    rows = (db.query(MarketOffer)
        .join(MarketListing, MarketOffer.listing_id == MarketListing.id)
        .options(joinedload(MarketOffer.offered_item).joinedload(CollectionItem.car),
                 joinedload(MarketOffer.listing).joinedload(MarketListing.item).joinedload(CollectionItem.car))
        .filter((MarketOffer.proposer_id == user.telegram_id) | (MarketListing.seller_id == user.telegram_id))
        .order_by(MarketOffer.created_at.desc()).limit(100).all())
    return {"offers": [_offer_json(row) for row in rows]}

@router.post("/offers/{offer_id}/accept")
def accept_offer(offer_id: int, raw: str = Header(alias="X-Telegram-Init-Data"), db: Session = Depends(get_db)):
    user = _user(raw, db)
    offer = (db.query(MarketOffer).options(joinedload(MarketOffer.listing))
        .filter(MarketOffer.id == offer_id).with_for_update().first())
    if not offer or offer.listing.seller_id != user.telegram_id:
        raise HTTPException(404, "Предложение не найдено.")
    listing = db.query(MarketListing).filter(MarketListing.id == offer.listing_id).with_for_update().first()
    if offer.status != "pending" or listing.status != "active":
        raise HTTPException(409, "Предложение уже недоступно.")
    seller_item = db.query(CollectionItem).filter(
        CollectionItem.id == listing.item_id, CollectionItem.owner_id == user.telegram_id
    ).with_for_update().first()
    buyer_item = db.query(CollectionItem).filter(
        CollectionItem.id == offer.offered_item_id, CollectionItem.owner_id == offer.proposer_id
    ).with_for_update().first()
    if not seller_item or not buyer_item:
        raise HTTPException(409, "Владение одной из машин изменилось. Обмен отменён.")
    seller_item.owner_id, buyer_item.owner_id = offer.proposer_id, user.telegram_id
    listing.status = "completed"
    offer.status = "accepted"
    db.query(MarketOffer).filter(
        MarketOffer.listing_id == listing.id, MarketOffer.id != offer.id, MarketOffer.status == "pending"
    ).update({MarketOffer.status: "declined"}, synchronize_session=False)
    db.commit()
    return {"status": "accepted", "message": "Обмен завершён. Машины перемещены между гаражами."}

@router.post("/offers/{offer_id}/decline")
def decline_offer(offer_id: int, raw: str = Header(alias="X-Telegram-Init-Data"), db: Session = Depends(get_db)):
    user = _user(raw, db)
    row = (db.query(MarketOffer).join(MarketListing)
        .filter(MarketOffer.id == offer_id, MarketListing.seller_id == user.telegram_id)
        .with_for_update().first())
    if not row or row.status != "pending":
        raise HTTPException(404, "Активное предложение не найдено.")
    row.status = "declined"
    db.commit()
    return {"status": "declined"}

@router.post("/offers/{offer_id}/cancel")
def cancel_offer(offer_id: int, raw: str = Header(alias="X-Telegram-Init-Data"), db: Session = Depends(get_db)):
    user = _user(raw, db)
    row = db.query(MarketOffer).filter(
        MarketOffer.id == offer_id, MarketOffer.proposer_id == user.telegram_id
    ).with_for_update().first()
    if not row or row.status != "pending":
        raise HTTPException(404, "Активное предложение не найдено.")
    row.status = "cancelled"
    db.commit()
    return {"status": "cancelled"}
