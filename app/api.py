from app.routers.games import router as games_router
from app.routers.games_extra import router as extra_games_router
from app.routers.progress import router as progress_router
from app.routers.social_games import router as social_games_router
from app.routers.garage import router as garage_router, init_garage_catalog
from app.routers.market import router as market_router
from app.routers.economy import router as economy_router, init_economy_tables
from app.routers.world_admin import router as world_admin_router
from app.routers.city import router as city_router
import asyncio
import logging
from contextlib import asynccontextmanager
from pathlib import Path

from aiogram import Bot
from aiogram.types import LabeledPrice
from fastapi import FastAPI, Depends, Header, HTTPException
from fastapi.responses import RedirectResponse, FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import settings
from app.database.connection import init_database, get_db, engine
from app.core.security import verify
from app.services.accounts import get_or_create_user
from app.services.wallet import balance, fmt, history, send, deposit, withdraw
from app.services.experience import init_experience_tables, get_progress
from app.services.game_tokens import (
    init_game_tables,
    get_balance as get_gt_balance,
    get_history as get_gt_history,
    create_stars_order as create_gt_order,
    GT_PER_STAR,
    admin_adjust_tokens,
    set_game_ban,
    get_admin_log,
)


async def _poll_bot_with_single_instance_lock(bot, dispatcher):
    """Run long polling only while this process owns the shared PostgreSQL lock.

    Render may briefly overlap old and new web-service instances during deploys.
    A session-level advisory lock prevents both instances from calling getUpdates.
    """
    logger = logging.getLogger("tokens.api")
    lock_connection = None
    lock_acquired = False
    lock_id = 0x4155544F524941  # Stable AUTORIA bot-poller lock key.

    try:
        while True:
            try:
                if engine.dialect.name == "postgresql":
                    candidate = engine.connect()
                    acquired = candidate.execute(
                        text("SELECT pg_try_advisory_lock(:lock_id)"),
                        {"lock_id": lock_id},
                    ).scalar()
                    candidate.commit()
                    if acquired:
                        lock_connection = candidate
                        lock_acquired = True
                        logger.info("Telegram polling lock acquired")
                        break
                    candidate.close()
                    logger.info("Another AUTORIA instance owns Telegram polling; retrying shortly")
                else:
                    logger.warning(
                        "PostgreSQL advisory lock unavailable; starting Telegram polling "
                        "without cross-instance protection"
                    )
                    break
            except Exception:
                logger.exception("Could not acquire Telegram polling lock; retrying")
                if "candidate" in locals():
                    try:
                        candidate.close()
                    except Exception:
                        pass
            await asyncio.sleep(5)

        await dispatcher.start_polling(
            bot,
            handle_signals=False,
            close_bot_session=False,
        )
    finally:
        if lock_connection is not None and lock_acquired:
            try:
                lock_connection.execute(
                    text("SELECT pg_advisory_unlock(:lock_id)"),
                    {"lock_id": lock_id},
                )
                lock_connection.commit()
                logger.info("Telegram polling lock released")
            except Exception:
                logger.exception("Could not explicitly release Telegram polling lock")
            finally:
                lock_connection.close()


@asynccontextmanager
async def lifespan(app):
    init_database()
    init_game_tables()
    init_experience_tables()
    init_economy_tables()
    init_garage_catalog()

    bot = None
    polling_task = None
    dispatcher = None

    if settings.BOT_TOKEN:
        from bot import dp as dispatcher

        bot = Bot(token=settings.BOT_TOKEN)
        polling_task = asyncio.create_task(
            _poll_bot_with_single_instance_lock(bot, dispatcher)
        )
        logging.getLogger("tokens.api").info("Telegram bot polling supervisor started")
    else:
        logging.getLogger("tokens.api").warning("BOT_TOKEN is empty")

    try:
        yield
    finally:
        if dispatcher is not None and polling_task is not None:
            try:
                await dispatcher.stop_polling()
                await polling_task
            except Exception:
                polling_task.cancel()
                try:
                    await polling_task
                except asyncio.CancelledError:
                    pass

        if bot is not None:
            await bot.session.close()

app = FastAPI(
    title="TOKENS Platform",
    version="1.1.0",
    lifespan=lifespan,
)

app.include_router(games_router)
app.include_router(extra_games_router)
app.include_router(progress_router)
app.include_router(social_games_router)
app.include_router(garage_router)
app.include_router(market_router)
app.include_router(economy_router)
app.include_router(world_admin_router)
app.include_router(city_router)

def auth(raw, db):
    try:
        user = get_or_create_user(db, verify(raw))
        db.commit()
        return user
    except ValueError as error:
        db.rollback()
        raise HTTPException(403, str(error))


class Transfer(BaseModel):
    receiver_id: int = Field(gt=0, le=9223372036854775807)
    amount: str = Field(min_length=1, max_length=40)


class ShopInvoice(BaseModel):
    amount: str = Field(min_length=1, max_length=30)


class GameStarsInvoice(BaseModel):
    stars: int = Field(ge=1, le=10000)


class GameAdminAdjustment(BaseModel):
    user_id: int = Field(gt=0, le=9223372036854775807)
    amount: int = Field(gt=0, le=1000000000)
    action: str
    reason: str = Field(default="", max_length=255)


class GameAdminBan(BaseModel):
    user_id: int = Field(gt=0, le=9223372036854775807)
    banned: bool
    reason: str = Field(default="", max_length=255)


class TNCAdminAdjustment(BaseModel):
    user_id: int = Field(gt=0, le=9223372036854775807)
    amount: str = Field(min_length=1, max_length=40)
    action: str
    reason: str = Field(min_length=1, max_length=255)


@app.get("/")
def root():
    # Public AUTORIA website. Telegram Mini App remains available under /app/.
    return FileResponse(str(web / "index.html"), headers={"Cache-Control": "no-store, no-cache, must-revalidate, max-age=0", "Pragma": "no-cache", "Expires": "0"})


@app.get("/health")
def health():
    # Liveness only: the process is running.
    return {"status": "ok"}


@app.get("/ready")
def readiness():
    # Readiness: verify that the configured database can serve requests.
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
    except Exception:
        logging.getLogger("tokens.api").exception("Database readiness check failed")
        raise HTTPException(status_code=503, detail="Database unavailable")
    return {"status": "ready", "database": "ok"}


@app.get("/api/profile")
def profile(
    raw: str = Header(alias="X-Telegram-Init-Data"),
    db: Session = Depends(get_db),
):
    user = auth(raw, db)
    return {
        "telegram_id": user.telegram_id,
        "username": user.username,
        "first_name": user.first_name,
        "balance": fmt(balance(db, user.telegram_id)),
        "currency": "TKS",
        "game_tokens": get_gt_balance(user.telegram_id),
        "game_currency": "GT",
        "progress": get_progress(user.telegram_id),
    }


@app.get("/api/wallet/history")
def tx_history(
    raw: str = Header(alias="X-Telegram-Init-Data"),
    db: Session = Depends(get_db),
):
    user = auth(raw, db)
    return {
        "transactions": [
            {
                "id": tx.operation_id,
                "sender_id": tx.sender_id,
                "receiver_id": tx.receiver_id,
                "amount": fmt(tx.amount_units),
                "kind": tx.kind,
                "created_at": tx.created_at,
            }
            for tx in history(db, user.telegram_id)
        ]
    }


@app.post("/api/wallet/transfer")
def transfer(
    body: Transfer,
    raw: str = Header(alias="X-Telegram-Init-Data"),
    db: Session = Depends(get_db),
):
    user = auth(raw, db)
    try:
        tx = send(db, user.telegram_id, body.receiver_id, body.amount)
        return {
            "status": "success",
            "operation_id": tx.operation_id,
            "amount": fmt(tx.amount_units),
            "currency": "TKS",
        }
    except ValueError as error:
        raise HTTPException(400, str(error))


@app.post("/api/shop/invoice")
async def shop_invoice(
    body: ShopInvoice,
    raw: str = Header(alias="X-Telegram-Init-Data"),
    db: Session = Depends(get_db),
):
    user = auth(raw, db)

    if not settings.BOT_TOKEN:
        raise HTTPException(503, "Оплата временно недоступна.")

    from app.services.stars import create_custom_order

    try:
        payload, stars = create_custom_order(
            user.telegram_id,
            body.amount,
        )
    except ValueError as error:
        raise HTTPException(400, str(error))

    bot = Bot(token=settings.BOT_TOKEN)
    try:
        invoice_url = await bot.create_invoice_link(
            title="TOKENS",
            description=f"Пополнение баланса на {body.amount} TKS.",
            payload=payload,
            currency="XTR",
            prices=[
                LabeledPrice(
                    label=f"{body.amount} TKS",
                    amount=stars,
                )
            ],
        )
    except Exception:
        logging.getLogger("tokens.api").exception(
            "TOKENS Stars invoice creation failed"
        )
        raise HTTPException(
            502,
            "Не удалось создать счёт Telegram Stars.",
        )
    finally:
        await bot.session.close()

    return {
        "invoice_url": invoice_url,
        "amount": body.amount,
        "stars": stars,
        "currency": "XTR",
    }


@app.get("/api/games/wallet")
def games_wallet(
    raw: str = Header(alias="X-Telegram-Init-Data"),
    db: Session = Depends(get_db),
):
    user = auth(raw, db)
    return {
        "balance": get_gt_balance(user.telegram_id),
        "currency": "GT",
        "stars_rate": GT_PER_STAR,
    }


@app.get("/api/games/history")
def games_history(
    raw: str = Header(alias="X-Telegram-Init-Data"),
    db: Session = Depends(get_db),
):
    user = auth(raw, db)
    return {
        "transactions": get_gt_history(user.telegram_id),
    }


@app.post("/api/games/stars/invoice")
async def games_stars_invoice(
    body: GameStarsInvoice,
    raw: str = Header(alias="X-Telegram-Init-Data"),
    db: Session = Depends(get_db),
):
    user = auth(raw, db)

    if not settings.BOT_TOKEN:
        raise HTTPException(503, "Оплата временно недоступна.")

    try:
        payload, tokens = create_gt_order(
            user.telegram_id,
            body.stars,
        )
    except ValueError as error:
        raise HTTPException(400, str(error))

    bot = Bot(token=settings.BOT_TOKEN)
    try:
        invoice_url = await bot.create_invoice_link(
            title="TOKENS Game Tokens",
            description=f"Покупка {tokens:,} GT за {body.stars} Stars.",
            payload=payload,
            currency="XTR",
            prices=[
                LabeledPrice(
                    label=f"{tokens:,} Game Tokens",
                    amount=body.stars,
                )
            ],
        )
    except Exception:
        logging.getLogger("tokens.api").exception(
            "GT Stars invoice creation failed"
        )
        raise HTTPException(
            502,
            "Не удалось создать счёт Telegram Stars.",
        )
    finally:
        await bot.session.close()

    return {
        "invoice_url": invoice_url,
        "stars": body.stars,
        "tokens": tokens,
        "currency": "XTR",
        "rate": GT_PER_STAR,
    }


def admin_auth(raw, db):
    user = auth(raw, db)
    if int(user.telegram_id) not in settings.ADMIN_IDS:
        raise HTTPException(403, "Недостаточно прав администратора.")
    return user


@app.get("/api/admin/games")
def admin_games_overview(
    raw: str = Header(alias="X-Telegram-Init-Data"),
    db: Session = Depends(get_db),
):
    admin = admin_auth(raw, db)
    return {
        "admin_id": int(admin.telegram_id),
        "logs": get_admin_log(50),
    }


@app.post("/api/admin/games/adjust")
def admin_games_adjust(
    body: GameAdminAdjustment,
    raw: str = Header(alias="X-Telegram-Init-Data"),
    db: Session = Depends(get_db),
):
    admin = admin_auth(raw, db)
    if body.action not in ("admin_add", "admin_take"):
        raise HTTPException(400, "Допустимые действия: admin_add, admin_take.")
    try:
        balance = admin_adjust_tokens(
            admin.telegram_id, body.user_id, body.amount, body.action, body.reason
        )
    except ValueError as error:
        raise HTTPException(400, str(error))
    return {"user_id": body.user_id, "balance": balance, "action": body.action}


@app.post("/api/admin/games/ban")
def admin_games_ban(
    body: GameAdminBan,
    raw: str = Header(alias="X-Telegram-Init-Data"),
    db: Session = Depends(get_db),
):
    admin = admin_auth(raw, db)
    banned = set_game_ban(
        admin.telegram_id, body.user_id, body.banned, body.reason
    )
    return {"user_id": body.user_id, "banned": banned}


@app.post("/api/admin/wallet/adjust")
def admin_wallet_adjust(
    body: TNCAdminAdjustment,
    raw: str = Header(alias="X-Telegram-Init-Data"),
    db: Session = Depends(get_db),
):
    admin = admin_auth(raw, db)
    if body.action not in ("credit", "debit"):
        raise HTTPException(400, "Допустимые действия: credit, debit.")
    description = f"Admin {body.action} by {admin.telegram_id}: {body.reason}"[:255]
    try:
        if body.action == "credit":
            tx = deposit(db, body.user_id, body.amount, description=description)
        else:
            tx = withdraw(db, body.user_id, body.amount, description=description)
        current_balance = balance(db, body.user_id)
    except ValueError as error:
        raise HTTPException(400, str(error))
    return {
        "user_id": body.user_id,
        "balance": fmt(current_balance),
        "action": body.action,
        "amount": fmt(tx.amount_units),
        "transaction_id": tx.operation_id,
    }


web = Path(__file__).resolve().parents[1] / "webapp"


@app.get("/cars")
def public_cars_redirect():
    return RedirectResponse(url="/cars/", status_code=307)


@app.get("/cars/")
def public_cars():
    return FileResponse(str(web / "cars" / "index.html"), headers={"Cache-Control": "no-store"})


@app.get("/manifest.webmanifest")
def public_manifest():
    return FileResponse(str(web / "manifest.webmanifest"), media_type="application/manifest+json")


@app.get("/sw.js")
def public_service_worker():
    return FileResponse(str(web / "sw.js"), media_type="application/javascript", headers={"Cache-Control": "no-cache"})


@app.get("/icon.svg")
def public_icon():
    return FileResponse(str(web / "icon.svg"), media_type="image/svg+xml")


app.mount(
    "/app",
    StaticFiles(directory=str(web), html=True),
    name="webapp",
)
