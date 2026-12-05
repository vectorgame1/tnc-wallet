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
    ("ferrari-296-gtb", "Ferrari", "296 GTB", 2021, "Supercar", "epic"),
    ("ferrari-sf90-stradale", "Ferrari", "SF90 Stradale", 2019, "Supercar", "legendary"),
    ("ferrari-812-competizione", "Ferrari", "812 Competizione", 2021, "Supercar", "legendary"),
    ("lamborghini-huracan-evo", "Lamborghini", "Huracán EVO", 2019, "Supercar", "epic"),
    ("lamborghini-aventador-svj", "Lamborghini", "Aventador SVJ", 2018, "Supercar", "legendary"),
    ("lamborghini-countach-lpi", "Lamborghini", "Countach LPI 800-4", 2021, "Classic supercar", "mythic"),
    ("porsche-918-spyder", "Porsche", "918 Spyder", 2013, "Hypercar", "legendary"),
    ("porsche-911-turbo-s", "Porsche", "911 Turbo S", 2020, "Sports car", "epic"),
    ("porsche-carrera-gt", "Porsche", "Carrera GT", 2003, "Classic supercar", "legendary"),
    ("mercedes-amg-gt-black", "Mercedes-AMG", "GT Black Series", 2020, "Sports car", "epic"),
    ("mercedes-300sl-gullwing", "Mercedes-Benz", "300 SL Gullwing", 1954, "Classic supercar", "legendary"),
    ("bmw-m3-gtr", "BMW", "M3 GTR", 2001, "Sports car", "rare"),
    ("bmw-m4-csl", "BMW", "M4 CSL", 2022, "Sports car", "epic"),
    ("bmw-i8", "BMW", "i8", 2014, "Sports car", "rare"),
    ("nissan-gt-r-r35", "Nissan", "GT-R (R35)", 2007, "JDM legend", "rare"),
    ("nissan-silvia-s15", "Nissan", "Silvia Spec-R (S15)", 1999, "JDM legend", "uncommon"),
    ("mazda-rx7-fd", "Mazda", "RX-7 (FD)", 1992, "JDM legend", "rare"),
    ("mazda-mx5-na", "Mazda", "MX-5 Miata (NA)", 1989, "JDM legend", "uncommon"),
    ("toyota-gr-supra", "Toyota", "GR Supra", 2019, "JDM legend", "rare"),
    ("toyota-2000gt", "Toyota", "2000GT", 1967, "Classic supercar", "legendary"),
    ("honda-nsx-na1", "Honda", "NSX (NA1)", 1990, "JDM legend", "rare"),
    ("honda-civic-type-r-fl5", "Honda", "Civic Type R (FL5)", 2022, "Sports car", "uncommon"),
    ("lexus-lfa", "Lexus", "LFA", 2010, "Supercar", "legendary"),
    ("ford-gt-2017", "Ford", "GT", 2017, "Hypercar", "legendary"),
    ("ford-mustang-shelby-gt500", "Ford", "Mustang Shelby GT500", 2020, "Muscle car", "epic"),
    ("chevrolet-corvette-c8", "Chevrolet", "Corvette Stingray C8", 2019, "Sports car", "rare"),
    ("chevrolet-camaro-zl1", "Chevrolet", "Camaro ZL1", 2017, "Muscle car", "uncommon"),
    ("dodge-challenger-demon", "Dodge", "Challenger SRT Demon", 2017, "Muscle car", "epic"),
    ("aston-martin-valkyrie", "Aston Martin", "Valkyrie", 2021, "Hypercar", "mythic"),
    ("aston-martin-db5", "Aston Martin", "DB5", 1963, "Classic supercar", "legendary"),
    ("koenigsegg-jesko", "Koenigsegg", "Jesko", 2020, "Hypercar", "mythic"),
    ("koenigsegg-agera-rs", "Koenigsegg", "Agera RS", 2015, "Hypercar", "legendary"),
    ("pagani-huayra", "Pagani", "Huayra", 2011, "Hypercar", "legendary"),
    ("bugatti-veyron", "Bugatti", "Veyron 16.4", 2005, "Hypercar", "legendary"),
    ("rimac-nevera", "Rimac", "Nevera", 2021, "Hypercar", "mythic"),
    ("mclaren-f1", "McLaren", "F1", 1992, "Classic supercar", "mythic"),
    ("alpine-a110", "Alpine", "A110", 2017, "Sports car", "uncommon"),
    ("subaru-impreza-22b", "Subaru", "Impreza 22B STI", 1998, "JDM legend", "epic"),
    ("mitsubishi-lancer-evo-vi", "Mitsubishi", "Lancer Evolution VI", 1999, "JDM legend", "rare"),
]

# Sketchfab embeds are used where the model page explicitly lists CC BY.
# Keep attribution beside the asset; never substitute a generic car for an exact model.
MODEL_ASSETS = {
    "bugatti-chiron": {
        "uid": "374890e62c5a44e9a739ca638b6e0a18",
        "author": "ALIEEEN",
        "license": "CC BY 4.0",
        "source": "https://sketchfab.com/3d-models/free-bugatti-chiron-374890e62c5a44e9a739ca638b6e0a18",
    },
    "nissan-skyline-r34": {
        "uid": "39ba74338ae34f2b872d45402ae75d8b",
        "author": "r34maxpro",
        "license": "CC BY 4.0",
        "source": "https://sketchfab.com/3d-models/nissan-skyline-gt-r-r34-39ba74338ae34f2b872d45402ae75d8b",
    },
    "porsche-911-gt3-rs-992": {
        "uid": "bbb0f6181a52416bb776713cfd4987dd",
        "author": "DisneyCars",
        "license": "CC BY 4.0",
        "source": "https://sketchfab.com/3d-models/2023-porsche-911-gt3-rs-992-bbb0f6181a52416bb776713cfd4987dd",
    },
    "ferrari-f40": {
        "uid": "52a66c41cfcd4f999fb1b1c49bf24d70",
        "author": "Black Snow",
        "license": "CC BY 4.0",
        "source": "https://sketchfab.com/3d-models/ferrari-f40-52a66c41cfcd4f999fb1b1c49bf24d70",
    },
    "lamborghini-revuelto": {
        "uid": "cf52245eb68f48daa909c7ad2a8deaa3",
        "author": "ALIEEEN",
        "license": "CC BY 4.0",
        "source": "https://sketchfab.com/3d-models/free-lamborghini-revuelto-cf52245eb68f48daa909c7ad2a8deaa3",
    },
    "mercedes-amg-one": {
        "uid": "8f76cd6087b54380b54075a30e662a02",
        "author": "dannzjs",
        "license": "CC BY 4.0",
        "source": "https://sketchfab.com/3d-models/mercedes-amg-project-one-8f76cd6087b54380b54075a30e662a02",
    },
    "mclaren-p1": {
        "uid": "bdf89a13ec0b48beb698f7b658073d2a",
        "author": "Ddiaz Design",
        "license": "CC BY 4.0",
        "source": "https://sketchfab.com/3d-models/2014-mclaren-p1-bdf89a13ec0b48beb698f7b658073d2a",
    },
    "toyota-supra-a80": {
        "uid": "8bebdee25b774067929bb33e648533ac",
        "author": "Black Snow",
        "license": "CC BY 4.0",
        "source": "https://sketchfab.com/3d-models/toyota-supra-mk4-8bebdee25b774067929bb33e648533ac",
    },
    "ferrari-sf90-stradale": {
        "uid": "cbc8440a180a4017be775ad1891bb52d",
        "author": "Es-star kings",
        "license": "CC BY 4.0",
        "source": "https://sketchfab.com/3d-models/ferrari-sf90-stradale-cbc8440a180a4017be775ad1891bb52d",
    },
    "ferrari-812-competizione": {
        "uid": "cebbf16094464063a9b6e5e882bb4600",
        "author": "Jumping Jax",
        "license": "CC BY 4.0",
        "source": "https://sketchfab.com/3d-models/custom-2023-ferrari-812-competizione-cebbf16094464063a9b6e5e882bb4600",
    },
    "lamborghini-aventador-svj": {
        "uid": "6d30b5df8de14d90a3266fb5680679a7",
        "author": "Nieve5677",
        "license": "CC BY 4.0",
        "source": "https://sketchfab.com/3d-models/lamborghini-aventador-svj-6d30b5df8de14d90a3266fb5680679a7",
    },
    "porsche-918-spyder": {
        "uid": "a052ffe9832c4197b861c1a947618e46",
        "author": "srush651",
        "license": "CC BY 4.0",
        "source": "https://sketchfab.com/3d-models/porsche-918-spyder-a052ffe9832c4197b861c1a947618e46",
    },
    "porsche-carrera-gt": {
        "uid": "a43be10ac0174dc0a35984c2d41d4058",
        "author": "Ddiaz Design",
        "license": "CC BY 4.0",
        "source": "https://sketchfab.com/3d-models/2004-porsche-carrera-gt-a43be10ac0174dc0a35984c2d41d4058",
    },
}

def init_garage_catalog():
    with SessionLocal() as db:
        for slug, make, model, year, category, rarity in STARTER_CARS:
            exists = db.query(CarCatalog).filter(CarCatalog.slug == slug).first()
            asset = MODEL_ASSETS.get(slug)
            if exists:
                if asset:
                    exists.model_url = f"https://sketchfab.com/models/{asset['uid']}/embed"
                continue
            db.add(CarCatalog(
                slug=slug, make=make, model=model, debut_year=year,
                category=category, rarity=rarity,
                image_url=None,
                model_url=(f"https://sketchfab.com/models/{asset['uid']}/embed" if asset else None),
                is_active=True,
            ))
        db.commit()

def _user(raw: str, db: Session):
    try:
        return get_or_create_user(db, verify(raw))
    except ValueError as exc:
        db.rollback()
        raise HTTPException(status_code=403, detail=str(exc))

def _car_json(car: CarCatalog):
    asset = MODEL_ASSETS.get(car.slug)
    is_sketchfab_embed = bool(asset and car.model_url and "/models/" + asset["uid"] + "/embed" in car.model_url)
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
        "has_3d_asset": bool(car.model_url),
        "has_exact_3d_asset": is_sketchfab_embed,
        "model_asset_kind": ("sketchfab_embed" if is_sketchfab_embed else ("unverified" if car.model_url else None)),
        "model_author": asset["author"] if is_sketchfab_embed else None,
        "model_license": asset["license"] if is_sketchfab_embed else None,
        "model_source": asset["source"] if is_sketchfab_embed else None,
        "has_photo_asset": bool(car.image_url),
    }

@router.get("/public-catalog")
def public_catalog(
    q: str = "",
    category: str = "",
    db: Session = Depends(get_db),
):
    """Public read-only vehicle catalogue for the AUTORIA website."""
    query = db.query(CarCatalog).filter(CarCatalog.is_active.is_(True))
    if q.strip():
        term = q.strip()[:80]
        query = query.filter(
            (CarCatalog.make.ilike(f"%{term}%")) |
            (CarCatalog.model.ilike(f"%{term}%")) |
            (CarCatalog.slug.ilike(f"%{term}%"))
        )
    if category.strip():
        query = query.filter(CarCatalog.category.ilike(f"%{category.strip()[:48]}%"))
    cars = query.order_by(CarCatalog.make.asc(), CarCatalog.model.asc()).limit(250).all()
    return {"total": len(cars), "cars": [_car_json(car) for car in cars]}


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
    cars = db.query(CarCatalog).filter(CarCatalog.is_active.is_(True)).order_by(CarCatalog.slug.asc()).all()
    daily_reward = cars[datetime.now(timezone.utc).date().toordinal() % len(cars)] if cars else None
    return {
        "total_cards": total,
        "unique_cars": unique,
        "daily_case_available": not claimed,
        "daily_case_preview": _car_json(daily_reward) if daily_reward else None,
    }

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
    cars = db.query(CarCatalog).filter(CarCatalog.is_active.is_(True)).order_by(CarCatalog.slug.asc()).all()
    if not cars:
        raise HTTPException(status_code=503, detail="Каталог автомобилей пока не готов.")
    # Transparent daily gift: today's exact car is fixed and previewed before opening.
    car = cars[datetime.now(timezone.utc).date().toordinal() % len(cars)]
    db.add(DailyCaseClaim(owner_id=user.telegram_id, claim_day=today, car_id=car.id))
    db.add(CollectionItem(owner_id=user.telegram_id, car_id=car.id, source="daily_case"))
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Бесплатный кейс на сегодня уже открыт.")
    return {"status": "opened", "case": "daily_fixed_gift", "car": _car_json(car), "duplicate_allowed": True}
