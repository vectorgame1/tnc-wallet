import time, uuid
from sqlalchemy import BigInteger, Integer, String, ForeignKey, CheckConstraint, UniqueConstraint, Boolean
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.database.connection import Base

def ts(): return int(time.time())

class User(Base):
    __tablename__="users"
    telegram_id: Mapped[int]=mapped_column(BigInteger,primary_key=True)
    username: Mapped[str|None]=mapped_column(String(64),nullable=True)
    first_name: Mapped[str]=mapped_column(String(128),default="")
    created_at: Mapped[int]=mapped_column(Integer,default=ts)
    blocked: Mapped[bool]=mapped_column(default=False)
    wallet: Mapped["Wallet|None"]=relationship(back_populates="user",uselist=False)

class Wallet(Base):
    __tablename__="tnc_wallets"
    __table_args__=(CheckConstraint("balance_units >= 0"),)
    user_id: Mapped[int]=mapped_column(ForeignKey("users.telegram_id"),primary_key=True)
    balance_units: Mapped[int]=mapped_column(BigInteger,default=0)
    user: Mapped[User]=relationship(back_populates="wallet")

class Transaction(Base):
    __tablename__="tnc_transactions"
    id: Mapped[int]=mapped_column(Integer,primary_key=True)
    operation_id: Mapped[str]=mapped_column(String(36),default=lambda:str(uuid.uuid4()),unique=True)
    sender_id: Mapped[int|None]=mapped_column(BigInteger,nullable=True)
    receiver_id: Mapped[int|None]=mapped_column(BigInteger,nullable=True)
    amount_units: Mapped[int]=mapped_column(BigInteger)
    kind: Mapped[str]=mapped_column(String(24),default="transfer")
    description: Mapped[str]=mapped_column(String(255),default="")
    created_at: Mapped[int]=mapped_column(Integer,default=ts)

class CarCatalog(Base):
    __tablename__ = "tokens_car_catalog"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    slug: Mapped[str] = mapped_column(String(96), unique=True, index=True)
    make: Mapped[str] = mapped_column(String(64), index=True)
    model: Mapped[str] = mapped_column(String(128))
    debut_year: Mapped[int] = mapped_column(Integer)
    category: Mapped[str] = mapped_column(String(48), default="Sports car")
    rarity: Mapped[str] = mapped_column(String(24), default="common", index=True)
    image_url: Mapped[str | None] = mapped_column(String(512), nullable=True)
    model_url: Mapped[str | None] = mapped_column(String(512), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[int] = mapped_column(Integer, default=ts)

class CollectionItem(Base):
    __tablename__ = "tokens_collection_items"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.telegram_id"), index=True)
    car_id: Mapped[int] = mapped_column(ForeignKey("tokens_car_catalog.id"), index=True)
    source: Mapped[str] = mapped_column(String(32), default="daily_case")
    acquired_at: Mapped[int] = mapped_column(Integer, default=ts)
    car: Mapped[CarCatalog] = relationship()

class DailyCaseClaim(Base):
    __tablename__ = "tokens_daily_case_claims"
    __table_args__ = (UniqueConstraint("owner_id", "claim_day", name="uq_tokens_daily_case_owner_day"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.telegram_id"), index=True)
    claim_day: Mapped[str] = mapped_column(String(10), index=True)
    car_id: Mapped[int] = mapped_column(ForeignKey("tokens_car_catalog.id"))
    created_at: Mapped[int] = mapped_column(Integer, default=ts)


class MarketListing(Base):
    __tablename__ = "tokens_market_listings"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    seller_id: Mapped[int] = mapped_column(ForeignKey("users.telegram_id"), index=True)
    item_id: Mapped[int] = mapped_column(ForeignKey("tokens_collection_items.id"), unique=True, index=True)
    note: Mapped[str] = mapped_column(String(240), default="")
    status: Mapped[str] = mapped_column(String(16), default="active", index=True)
    created_at: Mapped[int] = mapped_column(Integer, default=ts)
    item: Mapped["CollectionItem"] = relationship()

class MarketOffer(Base):
    __tablename__ = "tokens_market_offers"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    listing_id: Mapped[int] = mapped_column(ForeignKey("tokens_market_listings.id"), index=True)
    proposer_id: Mapped[int] = mapped_column(ForeignKey("users.telegram_id"), index=True)
    offered_item_id: Mapped[int] = mapped_column(ForeignKey("tokens_collection_items.id"), index=True)
    message: Mapped[str] = mapped_column(String(240), default="")
    status: Mapped[str] = mapped_column(String(16), default="pending", index=True)
    created_at: Mapped[int] = mapped_column(Integer, default=ts)
    listing: Mapped["MarketListing"] = relationship()
    offered_item: Mapped["CollectionItem"] = relationship()
