"""Persistent AUTORIA CITY builder: server-authoritative city state and mayor advisor."""
import json
import time
import uuid
from fastapi import APIRouter, Depends, Header, HTTPException
from aiogram import Bot
from aiogram.types import LabeledPrice
from app.core.config import settings
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.security import verify
from app.database.connection import engine, get_db
from app.services.accounts import get_or_create_user

router = APIRouter(prefix="/api/city", tags=["autoria-city"])

BUILDINGS = {
    "home": {"name": "Жилой дом", "cost": 80, "income": 2, "residents": 8, "happiness": 1, "xp": 10},
    "shop": {"name": "Магазин", "cost": 140, "income": 6, "residents": 2, "happiness": 2, "xp": 15},
    "office": {"name": "Бизнес-центр", "cost": 260, "income": 12, "residents": 4, "happiness": 1, "xp": 22},
    "park": {"name": "Городской парк", "cost": 100, "income": 0, "residents": 0, "happiness": 8, "xp": 12},
    "cafe": {"name": "Кафе", "cost": 180, "income": 8, "residents": 2, "happiness": 4, "xp": 18},
    "clinic": {"name": "Поликлиника", "cost": 320, "income": 3, "residents": 0, "happiness": 10, "xp": 28},
}
START_COINS = 700
GRID_W = 9
GRID_H = 9
BLOCKED = {0, 1, 7, 8, 9, 17, 63, 71, 72, 73, 79, 80}
ROADS = {22, 23, 24, 25, 26, 27, 28, 31, 40, 49, 58, 67, 76}

def init_city_tables():
    with engine.begin() as conn:
        conn.execute(text("""
            CREATE TABLE IF NOT EXISTS autoria_city_states (
                user_id BIGINT PRIMARY KEY,
                state_json TEXT NOT NULL,
                updated_at BIGINT NOT NULL
            )
        """))

def player(raw: str = Header(..., alias="X-Telegram-Init-Data"), db: Session = Depends(get_db)):
    try:
        user = get_or_create_user(db, verify(raw))
        db.commit()
        return int(user.telegram_id)
    except Exception:
        db.rollback()
        raise HTTPException(status_code=401, detail="Telegram authorization failed")

class BuildRequest(BaseModel):
    building: str = Field(min_length=2, max_length=20)
    tile: int = Field(ge=0, le=80)

def fresh_state(uid: int):
    now = int(time.time())
    return {"user_id": uid, "name": "Новый город", "coins": START_COINS, "bank": 0.0,
            "buildings": {}, "expanded": False, "xp": 0, "level": 1,
            "created_at": now, "last_tick": now, "daily_claim_day": "", "game_claim_day": "", "offer_claim_day": "", "task_claims": [], "minigame_claims": {}, "inventory": []}

def load_state(conn, uid: int):
    row = conn.execute(text("SELECT state_json FROM autoria_city_states WHERE user_id=:uid"), {"uid": uid}).first()
    if not row:
        state = fresh_state(uid)
        conn.execute(text("INSERT INTO autoria_city_states (user_id,state_json,updated_at) VALUES (:uid,:data,:now)"),
                     {"uid": uid, "data": json.dumps(state), "now": int(time.time())})
        return state
    try:
        state = json.loads(row[0])
    except (TypeError, ValueError):
        state = fresh_state(uid)
    state.setdefault("buildings", {})
    state.setdefault("coins", START_COINS)
    state.setdefault("bank", 0)
    state.setdefault("last_tick", int(time.time()))
    state.setdefault("xp", 0)
    state.setdefault("level", 1)
    state.setdefault("daily_claim_day", "")
    state.setdefault("game_claim_day", "")
    state.setdefault("offer_claim_day", "")
    state.setdefault("task_claims", [])
    state.setdefault("minigame_claims", {})
    state.setdefault("inventory", [])
    return state

def accrue(state):
    now = int(time.time())
    elapsed = max(0, min(86400 * 3, now - int(state.get("last_tick", now))))
    hourly = sum(BUILDINGS.get(item.get("type"), {}).get("income", 0) * max(1, min(5, int(item.get("level", 1))) ) for item in state["buildings"].values())
    state["bank"] = round(float(state.get("bank", 0)) + hourly * elapsed / 3600, 3)
    state["last_tick"] = now

def totals(state):
    items = list(state["buildings"].values())
    return {
        "buildings": len(items),
        "income_per_hour": sum(BUILDINGS.get(x.get("type"), {}).get("income", 0) * max(1, min(5, int(x.get("level", 1)))) for x in items),
        "residents": sum(BUILDINGS.get(x.get("type"), {}).get("residents", 0) * max(1, min(5, int(x.get("level", 1)))) for x in items),
        "happiness": min(100, 50 + sum(BUILDINGS.get(x.get("type"), {}).get("happiness", 0) * max(1, min(5, int(x.get("level", 1)))) for x in items)),
    }

def progress(state):
    xp = int(state.get("xp", 0))
    level, remaining = 1, xp
    while remaining >= level * 100:
        remaining -= level * 100
        level += 1
    state["level"] = level
    return {"xp": xp, "level": level, "xp_in_level": remaining, "xp_for_next_level": level * 100}

def advisor(state):
    t = totals(state)
    count = t["buildings"]
    if count == 0:
        return {"mood": "welcome", "title": "Начни с жилого квартала", "text": "Поставь два жилых дома рядом с центральной дорогой. Жители создадут основу спроса, а затем можно открыть магазин.", "recommendation": {"building": "home", "reason": "Жители — основа развития города."}}
    homes = sum(1 for x in state["buildings"].values() if x.get("type") == "home")
    shops = sum(1 for x in state["buildings"].values() if x.get("type") in ("shop", "cafe"))
    parks = sum(1 for x in state["buildings"].values() if x.get("type") == "park")
    if homes >= 2 and shops == 0:
        return {"mood": "growth", "title": "Пора оживить улицу", "text": f"У тебя уже {t['residents']} жителей, но рядом нет мест для покупок. Магазин даст доход и повысит удобство района.", "recommendation": {"building": "shop", "reason": "Сбалансируй жильё и сервисы."}}
    if homes >= 3 and parks == 0:
        return {"mood": "care", "title": "Городу нужен зелёный уголок", "text": "Добавь парк: он повышает настроение жителей и делает район комфортнее.", "recommendation": {"building": "park", "reason": "Подними комфорт района."}}
    if t["income_per_hour"] < 15:
        return {"mood": "economy", "title": "Усиль городскую экономику", "text": f"Сейчас город приносит {t['income_per_hour']} монет в час. Магазины и офисы помогут быстрее накопить на новые районы.", "recommendation": {"building": "office", "reason": "Офис повышает городской доход."}}
    return {"mood": "good", "title": "Город развивается уверенно", "text": f"У тебя {count} построек и {t['residents']} жителей. Следи за балансом жилья, рабочих мест и зелёных зон — так мегаполис будет расти устойчиво.", "recommendation": {"building": "clinic", "reason": "Развивай общественную инфраструктуру."}}

def public_state(state):
    return {"name": state.get("name", "Мой город"), "coins": int(state["coins"]),
            "bank": round(float(state.get("bank", 0)), 2), "buildings": state["buildings"],
            "expanded": bool(state.get("expanded")), "stats": totals(state),
            "progress": progress(state), "advisor": advisor(state),
            "catalog": BUILDINGS, "shop": {"items": [{"id":"landmark","name":"Монумент AUTORIA","description":"Декоративная достопримечательность в центре города.","stars":25,"icon":"🏛️","owned":"landmark" in state.get("inventory",[])},{"id":"gold_theme","name":"Золотой стиль","description":"Премиальная золотая тема интерфейса города.","stars":50,"icon":"✨","owned":"gold_theme" in state.get("inventory",[])},{"id":"traffic_pack","name":"Городской трафик+","description":"Дополнительный визуальный набор городских машин.","stars":75,"icon":"🚘","owned":"traffic_pack" in state.get("inventory",[])},{"id":"skyline","name":"Панорама мегаполиса","description":"Эксклюзивное оформление городского горизонта.","stars":100,"icon":"🌆","owned":"skyline" in state.get("inventory",[])}]}, "inventory": state.get("inventory", []), "daily": {"claimed": state.get("daily_claim_day") == time.strftime("%Y-%m-%d", time.gmtime()), "reward": 100}, "game": {"played": state.get("game_claim_day") == time.strftime("%Y-%m-%d", time.gmtime()), "reward": 35, "question": "Какое здание приносит городу больше всего дохода в час?", "options": [{"id":"home","label":"Жилой дом"},{"id":"office","label":"Бизнес-центр"},{"id":"park","label":"Парк"}]}, "minigames": [{"id":"architect","title":"Архитектор города","icon":"🏙️","description":"Какое здание приносит больше всего дохода в час?","options":[{"id":"home","label":"Жилой дом"},{"id":"office","label":"Бизнес-центр"},{"id":"park","label":"Парк"}],"reward":35,"xp":10,"claimed":state.get("minigame_claims",{}).get("architect")==time.strftime("%Y-%m-%d",time.gmtime())},{"id":"budget","title":"Городской бюджет","icon":"🪙","description":"Сколько стоит построить два жилых дома без акции?","options":[{"id":"120","label":"120 монет"},{"id":"160","label":"160 монет"},{"id":"200","label":"200 монет"}],"reward":25,"xp":8,"claimed":state.get("minigame_claims",{}).get("budget")==time.strftime("%Y-%m-%d",time.gmtime())},{"id":"eco","title":"Эко-миссия","icon":"🌳","description":"Что сильнее всего повышает комфорт города?","options":[{"id":"shop","label":"Магазин"},{"id":"clinic","label":"Поликлиника"},{"id":"home","label":"Жилой дом"}],"reward":30,"xp":10,"claimed":state.get("minigame_claims",{}).get("eco")==time.strftime("%Y-%m-%d",time.gmtime())}], "tasks": [{"id":"build3","title":"Первый квартал","description":"Построй 3 здания в своём городе","reward":80,"done":totals(state)["buildings"]>=3},{"id":"earn20","title":"Городская экономика","description":"Достигни дохода 20 монет в час","reward":120,"done":totals(state)["income_per_hour"]>=20},{"id":"residents24","title":"Новый район жителей","description":"Засели город 24 жителями","reward":100,"done":totals(state)["residents"]>=24}, {"id":"upgrade1","title":"Реконструкция","description":"Улучши любое здание хотя бы до 2 уровня","reward":90,"done":any(int(x.get("level",1))>=2 for x in state["buildings"].values())}], "task_claims": state.get("task_claims", []), "offers": {"buy2": {"title":"2 по цене 1","description":"Построй два жилых дома, заплатив только за один. Акция действует один раз в день.","building":"home","price":BUILDINGS["home"]["cost"],"claimed":state.get("offer_claim_day")==time.strftime("%Y-%m-%d",time.gmtime())}}, "grid": {"width": GRID_W, "height": GRID_H,
            "blocked": sorted(BLOCKED), "roads": sorted(ROADS), "locked": [] if state.get("expanded") else list(range(49, 81))}}

def save(conn, uid, state):
    conn.execute(text("""
        INSERT INTO autoria_city_states (user_id,state_json,updated_at)
        VALUES (:uid,:data,:now)
        ON CONFLICT (user_id) DO UPDATE SET state_json=excluded.state_json, updated_at=excluded.updated_at
    """), {"uid": uid, "data": json.dumps(state, ensure_ascii=False), "now": int(time.time())})

@router.get("/state")
def city_state(uid: int = Depends(player)):
    init_city_tables()
    with engine.begin() as conn:
        state = load_state(conn, uid)
        accrue(state)
        save(conn, uid, state)
        return public_state(state)

@router.post("/build")
def city_build(body: BuildRequest, uid: int = Depends(player)):
    init_city_tables()
    if body.building not in BUILDINGS:
        raise HTTPException(400, "Неизвестный тип постройки.")
    tile = str(body.tile)
    if body.tile in BLOCKED or body.tile in ROADS:
        raise HTTPException(400, "На этом участке нельзя строить.")
    with engine.begin() as conn:
        state = load_state(conn, uid)
        accrue(state)
        if tile in state["buildings"]:
            raise HTTPException(409, "Участок уже занят.")
        if body.tile >= 49 and not state.get("expanded"):
            raise HTTPException(403, "Сначала открой второй район.")
        definition = BUILDINGS[body.building]
        if int(state["coins"]) < definition["cost"]:
            raise HTTPException(409, f"Нужно {definition['cost']} монет.")
        state["coins"] -= definition["cost"]
        state["buildings"][tile] = {"type": body.building, "level": 1, "built_at": int(time.time())}
        state["xp"] = int(state.get("xp", 0)) + definition["xp"]
        save(conn, uid, state)
        return {"status": "built", "building": body.building, "tile": body.tile, **public_state(state)}

class UpgradeRequest(BaseModel):
    tile: int = Field(ge=0, le=80)

@router.post("/upgrade")
def city_upgrade(body: UpgradeRequest, uid: int = Depends(player)):
    init_city_tables()
    tile = str(body.tile)
    with engine.begin() as conn:
        state = load_state(conn, uid)
        accrue(state)
        building = state["buildings"].get(tile)
        if not building:
            raise HTTPException(404, "На этом участке нет здания.")
        level = max(1, min(5, int(building.get("level", 1))))
        if level >= 5:
            raise HTTPException(409, "Это здание уже достигло максимального уровня.")
        cost = BUILDINGS[building["type"]]["cost"] * level
        if int(state["coins"]) < cost:
            raise HTTPException(409, f"Для улучшения нужно {cost} монет.")
        state["coins"] -= cost
        building["level"] = level + 1
        state["xp"] = int(state.get("xp", 0)) + 15 * level
        save(conn, uid, state)
        return {"status": "upgraded", "tile": body.tile, "new_level": level + 1, "cost": cost, **public_state(state)}

@router.post("/collect")
def city_collect(uid: int = Depends(player)):
    init_city_tables()
    with engine.begin() as conn:
        state = load_state(conn, uid)
        accrue(state)
        amount = int(state["bank"])
        if amount < 1:
            raise HTTPException(409, "Доход пока не накопился.")
        state["coins"] += amount
        state["bank"] = round(state["bank"] - amount, 3)
        save(conn, uid, state)
        return {"collected": amount, **public_state(state)}

@router.post("/expand")
def city_expand(uid: int = Depends(player)):
    init_city_tables()
    with engine.begin() as conn:
        state = load_state(conn, uid)
        accrue(state)
        if state.get("expanded"):
            raise HTTPException(409, "Второй район уже открыт.")
        if state["coins"] < 500:
            raise HTTPException(409, "Для открытия района нужно 500 монет.")
        state["coins"] -= 500
        state["expanded"] = True
        state["xp"] = int(state.get("xp", 0)) + 40
        save(conn, uid, state)
        return {"status": "expanded", **public_state(state)}

@router.post("/daily/claim")
def city_daily_claim(uid: int = Depends(player)):
    init_city_tables()
    today = time.strftime("%Y-%m-%d", time.gmtime())
    with engine.begin() as conn:
        state = load_state(conn, uid); accrue(state)
        if state.get("daily_claim_day") == today: raise HTTPException(409, "Ежедневная награда уже получена.")
        state["daily_claim_day"] = today; state["coins"] += 100; state["xp"] += 15
        save(conn, uid, state)
        return {"claimed": True, **public_state(state)}

class TaskClaimRequest(BaseModel):
    task_id: str = Field(min_length=2, max_length=30)

@router.post("/tasks/claim")
def city_task_claim(body: TaskClaimRequest, uid: int = Depends(player)):
    init_city_tables()
    with engine.begin() as conn:
        state = load_state(conn, uid); accrue(state)
        task_map = {"build3": (totals(state)["buildings"] >= 3, 80), "earn20": (totals(state)["income_per_hour"] >= 20, 120), "residents24": (totals(state)["residents"] >= 24, 100), "upgrade1": (any(int(x.get("level",1)) >= 2 for x in state["buildings"].values()), 90)}
        if body.task_id not in task_map: raise HTTPException(404, "Задание не найдено.")
        done, reward = task_map[body.task_id]
        if not done: raise HTTPException(409, "Сначала выполни задание.")
        if body.task_id in state["task_claims"]: raise HTTPException(409, "Награда уже получена.")
        state["task_claims"].append(body.task_id); state["coins"] += reward; state["xp"] += 20
        save(conn, uid, state)
        return {"claimed": True, **public_state(state)}

class MiniGameRequest(BaseModel):
    answer: str = Field(min_length=1, max_length=20)

@router.post("/minigame/answer")
def city_minigame(body: MiniGameRequest, uid: int = Depends(player)):
    init_city_tables()
    today = time.strftime("%Y-%m-%d", time.gmtime())
    with engine.begin() as conn:
        state = load_state(conn, uid); accrue(state)
        if state.get("game_claim_day") == today: raise HTTPException(409, "Сегодня ты уже играл в викторину.")
        if body.answer != "office": raise HTTPException(400, "Не совсем! Попробуй ещё раз — награда пока не потрачена.")
        state["game_claim_day"] = today; state["coins"] += 35; state["xp"] += 10
        save(conn, uid, state)
        return {"won": True, **public_state(state)}

class OfferRequest(BaseModel):
    tiles: list[int] = Field(min_length=2, max_length=2)

@router.post("/offers/buy2")
def city_offer_buy2(body: OfferRequest, uid: int = Depends(player)):
    init_city_tables()
    today = time.strftime("%Y-%m-%d", time.gmtime())
    if body.tiles[0] == body.tiles[1]: raise HTTPException(400, "Выбери два разных участка.")
    with engine.begin() as conn:
        state = load_state(conn, uid); accrue(state)
        if state.get("offer_claim_day") == today: raise HTTPException(409, "Сегодняшняя акция уже использована.")
        for tile_num in body.tiles:
            tile = str(tile_num)
            if tile_num < 0 or tile_num > 80 or tile_num in BLOCKED or tile_num in ROADS or tile in state["buildings"] or (tile_num >= 49 and not state.get("expanded")):
                raise HTTPException(400, "Один из выбранных участков недоступен.")
        cost = BUILDINGS["home"]["cost"]
        if state["coins"] < cost: raise HTTPException(409, f"Для акции нужно {cost} монет.")
        state["coins"] -= cost
        for tile_num in body.tiles: state["buildings"][str(tile_num)] = {"type":"home","built_at":int(time.time()),"promo":"buy2"}
        state["xp"] += 25; state["offer_claim_day"] = today
        save(conn, uid, state)
        return {"claimed": True, **public_state(state)}


class MiniGamePlayRequest(BaseModel):
    game_id: str = Field(min_length=2, max_length=20)
    answer: str = Field(min_length=1, max_length=20)

@router.post("/minigame/play")
def city_minigame_play(body: MiniGamePlayRequest, uid: int = Depends(player)):
    init_city_tables()
    today = time.strftime("%Y-%m-%d", time.gmtime())
    games = {
        "architect": ("office", 35, 10),
        "budget": ("160", 25, 8),
        "eco": ("clinic", 30, 10),
    }
    if body.game_id not in games:
        raise HTTPException(404, "Игра не найдена.")
    answer, reward, xp = games[body.game_id]
    with engine.begin() as conn:
        state = load_state(conn, uid); accrue(state)
        claims = state.setdefault("minigame_claims", {})
        if claims.get(body.game_id) == today:
            raise HTTPException(409, "Сегодня эта игра уже пройдена.")
        if body.answer != answer:
            raise HTTPException(400, "Пока неверно. Попробуй ещё раз — попытки не ограничены.")
        claims[body.game_id] = today
        state["coins"] += reward
        state["xp"] += xp
        save(conn, uid, state)
        return {"won": True, "game_id": body.game_id, "reward": reward, "xp_reward": xp, **public_state(state)}


CITY_STAR_ITEMS = {
    "landmark": {"name": "Монумент AUTORIA", "stars": 25},
    "gold_theme": {"name": "Золотой стиль", "stars": 50},
    "traffic_pack": {"name": "Городской трафик+", "stars": 75},
    "skyline": {"name": "Панорама мегаполиса", "stars": 100},
}

def init_city_stars_table():
    with engine.begin() as conn:
        conn.execute(text("""
            CREATE TABLE IF NOT EXISTS autoria_city_stars_orders (
                payload VARCHAR(80) PRIMARY KEY,
                user_id BIGINT NOT NULL,
                item_id VARCHAR(40) NOT NULL,
                stars INTEGER NOT NULL,
                status VARCHAR(16) NOT NULL DEFAULT 'pending',
                charge_id VARCHAR(255) UNIQUE,
                created_at BIGINT NOT NULL
            )
        """))

class CityShopOrderRequest(BaseModel):
    item_id: str = Field(min_length=2, max_length=40)

@router.post("/shop/invoice")
async def city_shop_invoice(body: CityShopOrderRequest, uid: int = Depends(player)):
    init_city_stars_table()
    item = CITY_STAR_ITEMS.get(body.item_id)
    if not item:
        raise HTTPException(404, "Предмет не найден.")
    if not settings.BOT_TOKEN:
        raise HTTPException(503, "Оплата Telegram Stars сейчас недоступна.")
    with engine.begin() as conn:
        state = load_state(conn, uid)
        if body.item_id in state.get("inventory", []):
            raise HTTPException(409, "Этот предмет уже есть в твоём городе.")
        payload = "city_" + uuid.uuid4().hex
        conn.execute(text("""
            INSERT INTO autoria_city_stars_orders
            (payload,user_id,item_id,stars,status,created_at)
            VALUES (:payload,:uid,:item,:stars,'pending',:created)
        """), {"payload":payload,"uid":uid,"item":body.item_id,"stars":item["stars"],"created":int(time.time())})
    bot = Bot(token=settings.BOT_TOKEN)
    try:
        invoice_url = await bot.create_invoice_link(
            title=item["name"][:32],
            description=(item["name"] + " — цифровой предмет AUTORIA CITY.")[:255],
            payload=payload,
            currency="XTR",
            prices=[LabeledPrice(label=item["name"][:32], amount=item["stars"])],
        )
    except Exception:
        with engine.begin() as conn:
            conn.execute(text("UPDATE autoria_city_stars_orders SET status='failed' WHERE payload=:payload AND status='pending'"), {"payload":payload})
        raise HTTPException(502, "Не удалось создать счёт Telegram Stars.")
    finally:
        await bot.session.close()
    return {"invoice_url":invoice_url,"item_id":body.item_id,"stars":item["stars"],"currency":"XTR"}

def check_city_stars_order(payload, user_id, stars):
    init_city_stars_table()
    with engine.connect() as conn:
        row=conn.execute(text("""
            SELECT user_id,stars,status,created_at FROM autoria_city_stars_orders
            WHERE payload=:payload
        """), {"payload":payload}).mappings().first()
    now=int(time.time())
    return bool(row and int(row["user_id"])==int(user_id) and int(row["stars"])==int(stars)
                and row["status"]=="pending" and now-3600<=int(row["created_at"])<=now+60)

def complete_city_stars_payment(payload, user_id, stars, charge_id):
    init_city_stars_table()
    if not charge_id or len(str(charge_id))>255:
        raise ValueError("Некорректный идентификатор платежа.")
    now=int(time.time())
    with engine.begin() as conn:
        row=conn.execute(text("""
            SELECT user_id,item_id,stars,status,charge_id,created_at
            FROM autoria_city_stars_orders WHERE payload=:payload
        """), {"payload":payload}).mappings().first()
        if not row:
            raise ValueError("Заказ AUTORIA не найден.")
        if int(row["user_id"])!=int(user_id) or int(row["stars"])!=int(stars):
            raise ValueError("Платёж не совпадает с заказом.")
        if row["status"]=="paid":
            if row["charge_id"]==str(charge_id):
                return {"already_processed":True,"item_id":row["item_id"]}
            raise ValueError("Заказ уже оплачен.")
        if row["status"]!="pending" or int(row["created_at"])<now-3600 or int(row["created_at"])>now+60:
            raise ValueError("Заказ просрочен или недоступен.")
        result=conn.execute(text("""
            UPDATE autoria_city_stars_orders SET status='paid',charge_id=:charge
            WHERE payload=:payload AND status='pending'
        """), {"charge":str(charge_id),"payload":payload})
        if result.rowcount!=1:
            raise ValueError("Заказ уже обработан.")
        state=load_state(conn,int(user_id))
        inventory=state.setdefault("inventory",[])
        if row["item_id"] not in inventory:
            inventory.append(row["item_id"])
        save(conn,int(user_id),state)
        return {"already_processed":False,"item_id":row["item_id"],"name":CITY_STAR_ITEMS[row["item_id"]]["name"]}
