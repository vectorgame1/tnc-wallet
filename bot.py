from aiogram.types import (
    LabeledPrice, PreCheckoutQuery, BotCommand,
    BotCommandScopeAllPrivateChats, BotCommandScopeAllGroupChats,
)

import asyncio
import html
from functools import lru_cache
import logging
import json
from urllib.parse import urlencode
from urllib.request import Request, urlopen
import secrets
import time

from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import (
    Message,
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    ReplyKeyboardMarkup,
    BufferedInputFile,
    WebAppInfo,
    MenuButtonWebApp,
    InputMediaPhoto,
)

from app.core.config import settings
from app.database.connection import init_database, SessionLocal
from app.database.models import User, CarCatalog
from app.services.accounts import get_or_create_user
from app.services.wallet import (
    balance,
    fmt,
    history,
    send,
    deposit,
    withdraw,
)
from app.services.transaction_image import (
    create_section_image,
    create_autoria_section_image,
    create_transaction_image,
)


logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)
logger = logging.getLogger("tokens.bot")

dp = Dispatcher(storage=MemoryStorage())
_AUTORIA_MENU_READY = False


# --------------------------------------------------
# TOKENS MENU
# --------------------------------------------------

WALLET = "💼 Кошелёк TKS"
TRANSFER = "↗️ Перевести TKS"
HISTORY = "📜 История операций"
ACCOUNT = "👤 Мой аккаунт"
GT_BALANCE = "🎮 Баланс Game Tokens"
SHOP = "Магазин TOKENS"
COMMUNITY = "🔗 Реферальная ссылка"
MINI_APP = "🏙 AUTORIA CITY · Мой город"
GAMES = "🎲 Мини-игры"
SUPPORT = "🆘 Поддержка"
SUPPORT_WRITE = "✉️ Написать в поддержку"
CANCEL = "Отмена"
BACK = "Главное меню"
SHOP_1 = "Пакет 1 TKS — 50 Stars"
SHOP_10 = "Пакет 10 TKS — 500 Stars"
SHOP_100 = "Пакет 100 TKS — 5 000 Stars"
SHOP_1000 = "Пакет 1 000 TKS — 50 000 Stars"
TRANSFER_CONFIRM = "Подтвердить перевод"


class TransferFlow(StatesGroup):
    receiver = State()
    amount = State()
    confirm = State()


class SupportFlow(StatesGroup):
    message = State()


MORE = "Все разделы"


def autoria_url(view="home"):
    """Build a validated HTTPS destination for each AUTORIA screen."""
    base_url = (getattr(settings, "WEBAPP_URL", "") or "").strip().rstrip("/")
    if not base_url.startswith("https://"):
        return ""
    for suffix in ("/app/garage", "/app/city", "/app"):
        if base_url.endswith(suffix):
            base_url = base_url[:-len(suffix)]
            break
    routes = {
        "market": "/app/market/",
        "race": "/app/race/",
        "home": "/app/city/",
        "city": "/app/city/",
        "games": "/app/city/?tab=games",
        "store": "/app/city/?tab=shop",
        "offers": "/app/city/?tab=offers",
        "missions": "/app/city/?tab=tasks",
        "garage": "/app/garage/?view=garage",
        "catalog": "/app/garage/?view=catalog",
        "profile": "/app/garage/?view=profile",
        "quests": "/app/garage/?view=home",
        "daily": "/app/garage/?view=home",
    }
    return base_url + routes.get(view, routes["home"])


def main_keyboard():
    """AUTORIA-only navigation. Each section button invokes its own bot handler."""
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text=MINI_APP, web_app=WebAppInfo(url=autoria_url("city")))],
            [KeyboardButton(text="🎮 Мини-игры", web_app=WebAppInfo(url=autoria_url("games"))), KeyboardButton(text="⭐ Магазин", web_app=WebAppInfo(url=autoria_url("store")))],
            [KeyboardButton(text="🔥 Акции", web_app=WebAppInfo(url=autoria_url("offers"))), KeyboardButton(text="📋 Миссии", web_app=WebAppInfo(url=autoria_url("missions")))],
            [KeyboardButton(text=SUPPORT)],
        ],
        resize_keyboard=True,
        is_persistent=True,
        input_field_placeholder="AUTORIA CITY · построй свой мегаполис",
    )


def more_keyboard():
    """AUTORIA-only secondary navigation; legacy wallet actions are not exposed here."""
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="📰 Новости AUTORIA"), KeyboardButton(text="📖 Как играть")],
            [KeyboardButton(text=SUPPORT)],
            [KeyboardButton(text="← Главное меню")],
        ],
        resize_keyboard=True,
        is_persistent=True,
        input_field_placeholder="AUTORIA · события и помощь",
    )

def cancel_keyboard():
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text=CANCEL)],
            [KeyboardButton(text=BACK)],
        ],
        resize_keyboard=True,
        is_persistent=True,
    )


def shop_keyboard():
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text=SHOP_1), KeyboardButton(text=SHOP_10)],
            [KeyboardButton(text=SHOP_100)],
            [KeyboardButton(text=SHOP_1000)],
            [KeyboardButton(text=BACK)],
        ],
        resize_keyboard=True,
        is_persistent=True,
        input_field_placeholder="Выбери пакет пополнения TOKENS",
    )


def transfer_confirm_keyboard():
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text=TRANSFER_CONFIRM)],
            [KeyboardButton(text=CANCEL)],
            [KeyboardButton(text=BACK)],
        ],
        resize_keyboard=True,
        is_persistent=True,
        input_field_placeholder="Подтверди или отмени перевод",
    )


def ensure_user(tg_user):
    with SessionLocal() as db:
        user = get_or_create_user(
            db,
            {
                "id": tg_user.id,
                "username": tg_user.username,
                "first_name": tg_user.first_name or "TOKENS User",
            },
        )
        db.commit()
        return user.telegram_id



def _wallet_balance_for_user(user_id: int) -> str:
    with SessionLocal() as db:
        return fmt(balance(db, user_id))


def _history_for_user(user_id: int, limit: int = 15):
    with SessionLocal() as db:
        return [
            {"sender_id": tx.sender_id, "kind": tx.kind,
             "amount_units": tx.amount_units, "operation_id": tx.operation_id}
            for tx in history(db, user_id, limit)
        ]


def _account_for_user(user_id: int):
    with SessionLocal() as db:
        user = db.get(User, user_id)
        if user is None:
            raise ValueError("Аккаунт не найден.")
        return {"first_name": user.first_name, "username": user.username,
                "telegram_id": user.telegram_id, "balance": fmt(balance(db, user_id))}


def _gt_balance_for_user(user_id: int):
    from app.services.game_tokens import get_balance
    return get_balance(user_id)


def _execute_transfer(sender_id: int, receiver_id: int, amount_text: str):
    with SessionLocal() as db:
        tx = send(db, sender_id, receiver_id, amount_text)
        return tx.amount_units, tx.operation_id


def _recipient_name(user_id: int):
    with SessionLocal() as db:
        recipient = db.get(User, user_id)
        return recipient.first_name if recipient else "TOKENS USER"


@lru_cache(maxsize=32)
def _section_image_bytes(section: str, title: str, subtitle: str, detail: str = ""):
    return create_section_image(section, title, subtitle, detail).getvalue()


@lru_cache(maxsize=32)
def _autoria_image_bytes(section: str, title: str, subtitle: str, detail: str = ""):
    return create_autoria_section_image(section, title, subtitle, detail).getvalue()


async def send_autoria_section(message: Message, view: str, title: str,
                               subtitle: str, detail: str = "", caption: str = ""):
    """Send AUTORIA artwork with a working Telegram Mini App deep link."""
    url = autoria_url(view)
    if not url:
        await message.answer("AUTORIA Mini App пока недоступен: проверь настройку WEBAPP_URL.",
                             reply_markup=main_keyboard())
        return
    text = caption or (f"<b>{html.escape(title)}</b>\n\n"
                       f"{html.escape(subtitle)}\n<i>{html.escape(detail)}</i>")
    if view in ("home", "city"):
        keyboard = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="🏙 ОТКРЫТЬ МОЙ ГОРОД", web_app=WebAppInfo(url=autoria_url("city")))],
            [InlineKeyboardButton(text="🎮 МИНИ-ИГРЫ", web_app=WebAppInfo(url=autoria_url("games"))), InlineKeyboardButton(text="⭐ МАГАЗИН STARS", web_app=WebAppInfo(url=autoria_url("store")))],
            [InlineKeyboardButton(text="🔥 АКЦИИ", web_app=WebAppInfo(url=autoria_url("offers"))), InlineKeyboardButton(text="📋 МИССИИ", web_app=WebAppInfo(url=autoria_url("missions")))],
            [InlineKeyboardButton(text="🎁 ПОДАРОК ДНЯ", callback_data="menu:daily"), InlineKeyboardButton(text="🧠 СОВЕТНИК", web_app=WebAppInfo(url=autoria_url("city")))],
        ])
    else:
        keyboard = InlineKeyboardMarkup(inline_keyboard=[[
            InlineKeyboardButton(text="ОТКРЫТЬ AUTORIA ↗", web_app=WebAppInfo(url=url))
        ]])
    try:
        image = await asyncio.to_thread(_autoria_image_bytes, view, title, subtitle, detail)
        await message.answer_photo(
            BufferedInputFile(image, filename="autoria-section.png"),
            caption=text,
            reply_markup=keyboard,
            parse_mode="HTML",
        )
        await message.answer("Навигация AUTORIA:", reply_markup=main_keyboard())
    except Exception:
        logger.exception("AUTORIA section artwork failed; sending working link fallback")
        await message.answer(text, reply_markup=keyboard, parse_mode="HTML")
        await message.answer("Меню:", reply_markup=main_keyboard())


# --------------------------------------------------
# IMAGE HELPERS
# --------------------------------------------------

async def send_section(
    message: Message,
    section: str,
    title: str,
    subtitle: str,
    detail: str = "",
    caption: str = "",
):
    """Send a locally rendered TOKENS section card without external image requests."""
    text = caption or f"<b>{html.escape(title)}</b>\n\n{html.escape(subtitle)}"
    try:
        image = await asyncio.to_thread(
            _section_image_bytes, section, title, subtitle, detail
        )
        await message.answer_photo(
            BufferedInputFile(image, filename="tokens-section.png"),
            caption=text,
            reply_markup=main_keyboard(),
            parse_mode="HTML",
        )
    except Exception:
        logger.exception("Local section artwork failed; sending text fallback")
        await message.answer(text, reply_markup=main_keyboard(), parse_mode="HTML")


async def send_operation_image(
    bot: Bot,
    chat_id: int,
    amount: int,
    operation: str,
    username: str,
    operation_id: str = "",
    caption: str = "",
):
    """Deliver a branded local receipt image, with a text fallback."""
    text = caption or (
        f"<b>{html.escape(operation.title())}</b>\n"
        f"Сумма: <b>{amount:g} TKS</b>\n"
        f"Операция: <code>{html.escape(operation_id)}</code>"
    )
    try:
        image = await asyncio.to_thread(
            create_transaction_image, amount, operation, username, operation_id
        )
        await bot.send_photo(
            chat_id=chat_id,
            photo=BufferedInputFile(image.getvalue(), filename="tokens-receipt.png"),
            caption=text,
            parse_mode="HTML",
        )
    except Exception:
        logger.exception("Local receipt artwork failed; sending text fallback")
        await bot.send_message(chat_id=chat_id, text=text, parse_mode="HTML")


async def configure_autoria_menu(bot: Bot):
    """Configure Telegram's persistent Mini App button and AUTORIA commands once per process."""
    global _AUTORIA_MENU_READY
    if _AUTORIA_MENU_READY:
        return
    try:
        app_url = autoria_url("city")
        await bot.set_my_name("AUTORIA CITY")
        await bot.set_my_description("Строй собственный мегаполис в Telegram: открывай районы, развивай здания и наблюдай за движением машин.")
        await bot.set_my_short_description("Твой город в Telegram: строй, развивай, запускай движение.")
        if app_url:
            await bot.set_chat_menu_button(
                menu_button=MenuButtonWebApp(
                    text="AUTORIA",
                    web_app=WebAppInfo(url=app_url),
                )
            )
        commands = [
            BotCommand(command="start", description="Главное меню AUTORIA"),
            BotCommand(command="menu", description="Открыть AUTORIA CITY"),
            BotCommand(command="city", description="Открыть свой город"),
            BotCommand(command="garage", description="Мой гараж"),
            BotCommand(command="catalog", description="Автосалон"),
            BotCommand(command="market", description="Рынок"),
            BotCommand(command="race", description="Гонки AUTORIA"),
            BotCommand(command="quests", description="Квесты коллекционера"),
            BotCommand(command="daily", description="Кейс дня"),
            BotCommand(command="profile", description="Профиль коллекционера"),
            BotCommand(command="help", description="Помощь"),
        ]
        await bot.set_my_commands(commands, scope=BotCommandScopeAllPrivateChats())
        _AUTORIA_MENU_READY = True
    except Exception:
        logger.exception("Could not configure Telegram AUTORIA menu; reply keyboard remains available")


async def show_home(message: Message, greeting=True):
    await configure_autoria_menu(message.bot)
    name = html.escape(message.from_user.first_name or "мэр")
    greeting_line = f"ДОБРО ПОЖАЛОВАТЬ, {name.upper()}!" if greeting else "ТВОЙ МЕГАПОЛИС ЖДЁТ"
    caption = (
        f"<b>🏙 {greeting_line}</b>\\n\\n"
        "<b>AUTORIA CITY</b> <i>· BUILD YOUR MEGAPOLIS</i>\\n"
        "Строй жилые кварталы, магазины и парки, расширяй улицы и наблюдай, "
        "как машинки ездят по твоему городу.\\n\\n"
        "<b>🚦 ГОРОД НАЧИНАЕТСЯ С ТЕБЯ</b>\\n"
        "Размещай здания, собирай игровой доход и открывай новые районы. "
        "Каждая постройка меняет твой мегаполис.\\n\\n"
        "<i>Нажми «Открыть город», чтобы начать строительство.</i>"
    )
    await send_autoria_section(
        message, "city", "AUTORIA CITY", "BUILD YOUR MEGAPOLIS",
        "BUILD · EXPAND · WATCH THE TRAFFIC", caption,
    )

@dp.callback_query(F.data.startswith("menu:"))
async def menu_callback(callback: CallbackQuery, state: FSMContext):
    """Route inline command-center actions through the same validated handlers."""
    await callback.answer()
    message = callback.message
    if message is None:
        return

    action = (callback.data or "").split(":", 1)[1]
    if action == "miniapp":
        await miniapp_handler(message)
    elif action == "more":
        await message.answer("Дополнительные разделы AUTORIA:", reply_markup=more_keyboard())
    elif action == "back":
        await message.answer("Главное меню:", reply_markup=main_keyboard())
    elif action == "transfer":
        await state.clear()
        await transfer_start(message, state)
    elif action == "wallet":
        await state.clear()
        await wallet_handler(message)
    elif action == "history":
        await state.clear()
        await history_handler(message)
    elif action == "account":
        await state.clear()
        await account_handler(message)
    elif action == "shop":
        await state.clear()
        await tnc_shop_handler(message)
    elif action == "community":
        await state.clear()
        await community_handler(message)
    elif action == "games":
        await state.clear()
        await show_games(message)
    elif action == "help":
        await state.clear()
        await help_handler(message)
    elif action == "garage":
        await garage_entry_handler(message)
    elif action == "catalog":
        await catalog_entry_handler(message)
    elif action == "market":
        await market_entry_handler(message)
    elif action == "race":
        await race_entry_handler(message)
    elif action == "quests":
        await quests_entry_handler(message)
    elif action == "profile":
        await profile_entry_handler(message)
    elif action == "daily":
        await daily_entry_handler(message)
    elif action == "home":
        await show_home(message, greeting=False)


@dp.message(F.text == MORE)
async def more_menu_handler(message: Message, state: FSMContext):
    await state.clear()
    await message.answer("Дополнительные разделы AUTORIA:", reply_markup=more_keyboard())


@dp.message(F.text == "← Главное меню")
async def back_to_main_menu_handler(message: Message, state: FSMContext):
    await state.clear()
    await show_home(message, greeting=False)


@dp.message(Command("news"))
@dp.message(F.text == "📰 Новости AUTORIA")
async def autoria_news_handler(message: Message):
    await message.answer(
        "<b>📰 AUTORIA · НОВОСТИ</b>\n\n"
        "Здесь публикуются обновления города, новые здания, районы и события AUTORIA CITY.\n"
        "<i>Новых подтверждённых объявлений сейчас нет. Следи за витриной AUTORIA.</i>",
        parse_mode="HTML",
        reply_markup=main_keyboard(),
    )


@dp.message(Command("howto"))
@dp.message(F.text == "📖 Как играть")
async def autoria_howto_handler(message: Message):
    await message.answer(
        "<b>📖 AUTORIA · КАК ИГРАТЬ</b>\n\n"
        "🚗 Собирай автомобили и развивай гараж.\n"
        "🏎 Изучай каталог и открывай карточки моделей.\n"
        "🏁 Проходи гоночные заезды и улучшай рекорды.\n"
        "🎯 Выполняй задания и получай фиксированные игровые награды.\n"
        "🎁 Забирай ежедневный подарок.\n\n"
        "Игровые автомобили и очки не имеют денежной стоимости.",
        parse_mode="HTML",
        reply_markup=main_keyboard(),
    )


@dp.message(F.text == "Помощь")
async def menu_help_handler(message: Message):
    await autoria_howto_handler(message)


@dp.message(F.text == GAMES)
async def games_menu_handler(message: Message):
    await show_games(message)


@dp.message(F.text == SUPPORT)
async def support_menu_handler(message: Message, state: FSMContext):
    await state.clear()
    await show_support(message)


@dp.message(F.text == SUPPORT_WRITE)
async def support_write_handler(message: Message, state: FSMContext):
    await state.set_state(SupportFlow.message)
    await message.answer(
        "Опиши вопрос одним сообщением. Не отправляй пароли, коды Telegram или платёжные данные. "
        "Текст будет передан администраторам TOKENS.",
        reply_markup=cancel_keyboard(),
    )


@dp.message(CommandStart())
async def start_handler(message: Message, state: FSMContext):
    await state.clear()

    try:
        await asyncio.to_thread(ensure_user, message.from_user)
    except ValueError as error:
        await message.answer(str(error))
        return

    await show_home(message)


@dp.message(Command("menu"))
async def menu_handler(message: Message, state: FSMContext):
    await state.clear()
    await show_home(message, greeting=False)

@dp.message(Command("city"))
async def city_command_handler(message: Message, state: FSMContext):
    await state.clear()
    await show_home(message, greeting=False)


@dp.message(F.text == "🏗 Строительство")
@dp.message(F.text == "🚘 Автопарк")
async def city_sections_handler(message: Message):
    url = autoria_url("city")
    await message.answer(
        "🏙 AUTORIA CITY — твой мегаполис. Открой город, чтобы строить здания и следить за движением.",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[[
            InlineKeyboardButton(text="ОТКРЫТЬ ГОРОД", web_app=WebAppInfo(url=url))
        ]]),
    )


@dp.message(F.text == "📋 Задания")
async def city_tasks_handler(message: Message):
    await message.answer(
        "📋 ЗАДАНИЕ ГОРОДА\\n\\nПострой три здания и развивай свой район. "
        "Открой AUTORIA CITY, чтобы продолжить.",
        reply_markup=main_keyboard(),
    )


@dp.message(Command("help"))
async def help_handler(message: Message):
    await autoria_howto_handler(message)



async def show_support(message: Message):
    await message.answer(
        "<b>AUTORIA · ЦЕНТР ПОДДЕРЖКИ</b>\\n\\n"
        "<b>Не открывается приложение</b> — обнови Telegram и снова нажми «AUTORIA CITY».\\n"
        "<b>Не отображается автомобиль или награда</b> — укажи название раздела и что именно произошло.\\n"
        "<b>Нашёл ошибку</b> — опиши шаги, после которых она появилась; скриншот поможет разобраться.\\n\\n"
        "Не отправляй коды Telegram, пароли и платёжные данные.\\n\\n"
        "Если нужна помощь команды, нажми «Написать в поддержку».",
        reply_markup=ReplyKeyboardMarkup(
            keyboard=[
                [KeyboardButton(text=SUPPORT_WRITE)],
                [KeyboardButton(text=BACK)],
            ],
            resize_keyboard=True,
            is_persistent=True,
        ),
        parse_mode="HTML",
    )


@dp.message(SupportFlow.message)
async def support_ticket_handler(message: Message, state: FSMContext):
    if message.text in (CANCEL, BACK):
        await state.clear()
        await show_home(message, greeting=False)
        return
    if not message.text or not message.text.strip():
        await message.answer("Пожалуйста, опиши вопрос текстом — так команда сможет быстрее разобраться.")
        return
    text = message.text.strip()
    if len(text) > 2000:
        await message.answer("Сообщение слишком длинное. Сократи его до 2 000 символов.")
        return
    admin_ids = sorted(getattr(settings, "ADMIN_IDS", set()))
    if not admin_ids:
        await state.clear()
        await message.answer(
            "Автоматическая справка доступна, но адресаты поддержки ещё не настроены. "
            "Попробуй позже или используй /help.",
            reply_markup=main_keyboard(),
        )
        logger.warning("Support ticket received but ADMIN_IDS is empty")
        return
    sender = message.from_user
    ticket = (
        "<b>НОВОЕ ОБРАЩЕНИЕ AUTORIA</b>\n"
        f"Пользователь: <a href=\"tg://user?id={sender.id}\">{html.escape(sender.full_name)}</a>\n"
        f"Telegram ID: <code>{sender.id}</code>\n"
        f"Username: @{html.escape(sender.username or 'не указан')}\n\n"
        f"{html.escape(text)}\n\n"
        f"Ответ пользователю: <code>/reply {sender.id} текст ответа</code>"
    )
    delivered = 0
    for admin_id in admin_ids:
        try:
            await message.bot.send_message(admin_id, ticket, parse_mode="HTML")
            delivered += 1
        except Exception:
            logger.exception("Could not deliver support ticket to admin %s", admin_id)
    await state.clear()
    if delivered:
        await message.answer(
            "Обращение отправлено команде TOKENS. Ответ придёт сюда в этот чат. "
            "Не создавай дубликат — дождись ответа.",
            reply_markup=main_keyboard(),
        )
    else:
        await message.answer(
            "Сейчас не удалось доставить обращение. Автоответы и /help остаются доступны; попробуй позже.",
            reply_markup=main_keyboard(),
        )


@dp.message(Command("support"))
async def support_command(message: Message, state: FSMContext):
    await state.clear()
    await show_support(message)


@dp.message(Command("reply"))
async def support_admin_reply(message: Message):
    if message.from_user.id not in getattr(settings, "ADMIN_IDS", set()):
        await message.answer("Эта команда доступна только команде поддержки.")
        return
    parts = (message.text or "").split(maxsplit=2)
    if len(parts) < 3 or not parts[1].isdigit():
        await message.answer("Формат: /reply TELEGRAM_ID текст ответа")
        return
    target_id = int(parts[1])
    response = parts[2].strip()
    if not response:
        await message.answer("Добавь текст ответа.")
        return
    try:
        await message.bot.send_message(
            target_id,
            "<b>Ответ поддержки TOKENS</b>\n\n" + html.escape(response),
            parse_mode="HTML",
        )
        await message.answer("Ответ доставлен пользователю.")
    except Exception:
        logger.exception("Support reply delivery failed")
        await message.answer("Не удалось отправить ответ. Проверь Telegram ID и доступность чата.")


@dp.message(Command("cancel"))
async def cancel_handler(message: Message, state: FSMContext):
    await state.clear()
    await show_home(message, greeting=False)


# --------------------------------------------------
# WALLET
# --------------------------------------------------

@dp.message(F.text == WALLET)
async def wallet_handler(message: Message):
    try:
        await asyncio.to_thread(ensure_user, message.from_user)

        current_balance = await asyncio.to_thread(_wallet_balance_for_user, message.from_user.id)

        await send_section(
            message,
            "TOKENS WALLET",
            "YOUR BALANCE",
            f"{current_balance} TKS",
            "SECURE INTERNAL ACCOUNT",
            (
                " <b>TOKENS WALLET</b>\n\n"
                f"Доступный баланс: <b>{current_balance} TKS</b>\n\n"
                "TKS — внутренние единицы учёта TOKENS. Это не банковский счёт и не криптовалюта. Баланс меняется только после подтверждённой операции. Для проверки движений открой «Историю операций»."
            ),
        )
    except Exception:
        logger.exception("Wallet screen failed")
        await message.answer(
            "Не удалось открыть кошелёк. Попробуй ещё раз.",
            reply_markup=main_keyboard(),
        )


# --------------------------------------------------
# GAME TOKEN BALANCE
# --------------------------------------------------

@dp.message(F.text == GT_BALANCE)
async def gt_balance_handler(message: Message):
    try:
        await asyncio.to_thread(ensure_user, message.from_user)
        amount = await asyncio.to_thread(_gt_balance_for_user, message.from_user.id)
        await send_section(
            message,
            "TOKENS GAMES",
            "GAME TOKEN BALANCE",
            f"{amount:,} GT",
            "CLOSED-LOOP GAME POINTS",
            (
                "<b>Баланс игровых токенов</b>\n\n"
                f"Доступно: <b>{amount:,} GT</b>\n\n"
                "GT используются внутри игрового раздела. "
                "Они не являются TOKENS (TKS) и не выводятся как деньги."
            ),
        )
    except Exception:
        logger.exception("User GT balance screen failed")
        await message.answer(
            "Не удалось загрузить баланс GT. Попробуй позже.",
            reply_markup=main_keyboard(),
        )


# --------------------------------------------------
# TRANSFERS
# --------------------------------------------------

@dp.message(F.text == TRANSFER)
async def transfer_start(message: Message, state: FSMContext):
    try:
        await asyncio.to_thread(ensure_user, message.from_user)
    except ValueError as error:
        await message.answer(str(error))
        return

    await state.set_state(TransferFlow.receiver)

    await send_section(
        message,
        "TOKENS TRANSFER",
        "SEND TOKENS",
        "Быстрый внутренний перевод",
        "RECIPIENT  →  AMOUNT  →  CONFIRMATION",
        (
            " <b>Новый перевод</b>\n\n"
            "Введи Telegram ID получателя.\n"
            "Получатель должен предварительно запустить TOKENS Wallet."
        ),
    )

    await message.answer(
        "Отправь Telegram ID получателя или нажми «Отмена».",
        reply_markup=cancel_keyboard(),
    )


@dp.message(TransferFlow.receiver)
async def transfer_receiver(message: Message, state: FSMContext):
    if message.text in (CANCEL, BACK):
        await state.clear()
        await show_home(message, greeting=False)
        return

    try:
        receiver_id = int((message.text or "").strip())
        if receiver_id <= 0:
            raise ValueError
    except (ValueError, AttributeError):
        await message.answer("Введи корректный числовой Telegram ID.")
        return

    if receiver_id == message.from_user.id:
        await message.answer("Нельзя отправить перевод самому себе.")
        return

    await state.update_data(receiver_id=receiver_id)
    await state.set_state(TransferFlow.amount)

    await send_section(
        message,
        "TOKENS TRANSFER",
        "TRANSFER AMOUNT",
        "Укажи сумму в TOKENS",
        "MAXIMUM: 1 000 000 TOKENS",
        f"Получатель: <code>{receiver_id}</code>\n\nТеперь введи сумму перевода.",
    )

    await message.answer(
        "Например: 25 или 125.50",
        reply_markup=cancel_keyboard(),
    )


@dp.message(TransferFlow.amount)
async def transfer_amount(message: Message, state: FSMContext):
    if message.text in (CANCEL, BACK):
        await state.clear()
        await show_home(message, greeting=False)
        return

    amount_text = (message.text or "").strip().replace(",", ".")
    data = await state.get_data()
    receiver_id = data.get("receiver_id")

    try:
        from decimal import Decimal, InvalidOperation
        amount_value = Decimal(amount_text)
        if not amount_value.is_finite() or amount_value <= 0:
            raise InvalidOperation
        if amount_value > Decimal("1000000"):
            await message.answer("Максимальная сумма одного перевода — 1 000 000 TOKENS.")
            return
        if amount_value.as_tuple().exponent < -6:
            await message.answer("Максимальная точность суммы — 6 знаков после запятой.")
            return
    except (InvalidOperation, ValueError):
        await message.answer("Введи корректную сумму, например 25 или 125.50.")
        return

    try:
        current_balance = Decimal(str(await asyncio.to_thread(_wallet_balance_for_user, message.from_user.id)))
        if amount_value * Decimal("1000000") > current_balance:
            await message.answer("Недостаточно средств. Проверь баланс кошелька.")
            return
    except Exception:
        logger.exception("Could not validate transfer balance")
        await message.answer("Не удалось проверить баланс. Попробуй позже.")
        return

    await state.update_data(amount=amount_text)
    await state.set_state(TransferFlow.confirm)
    await send_section(
        message,
        "TOKENS TRANSFER",
        "CONFIRM TRANSFER",
        f"{amount_text} TOKENS",
        f"RECIPIENT ID: {receiver_id}",
        (
            "<b>Проверь перевод перед списанием</b>\n\n"
            f"Получатель: <code>{receiver_id}</code>\n"
            f"Сумма: <b>{html.escape(amount_text)} TOKENS</b>\n\n"
            "Средства будут списаны только после подтверждения."
        ),
    )
    await message.answer(
        "Подтверди перевод или отмени операцию.",
        reply_markup=transfer_confirm_keyboard(),
    )


@dp.message(TransferFlow.confirm)
async def transfer_confirm(message: Message, state: FSMContext):
    if message.text in (CANCEL, BACK):
        await state.clear()
        await show_home(message, greeting=False)
        return
    if message.text != TRANSFER_CONFIRM:
        await message.answer("Нажми «Подтвердить перевод» или «Отмена».", reply_markup=transfer_confirm_keyboard())
        return

    data = await state.get_data()
    receiver_id = data.get("receiver_id")
    amount_text = data.get("amount")
    if not receiver_id or not amount_text:
        await state.clear()
        await message.answer("Данные перевода устарели. Начни заново.", reply_markup=main_keyboard())
        return

    # Prevent a second submission while the operation is executing.
    await state.clear()
    try:
        amount_units, operation_id = await asyncio.to_thread(
            _execute_transfer, message.from_user.id, receiver_id, amount_text
        )
        amount = amount_units / 1_000_000
        await send_operation_image(
            message.bot, message.from_user.id, amount, "sent",
            message.from_user.first_name or "TOKENS USER", operation_id,
            ("<b>Перевод выполнен</b>\n\n"
             f"Получатель: <code>{receiver_id}</code>\n"
             f"Сумма: <b>{fmt(amount_units)} TKS</b>\n"
             f"Операция: <code>{html.escape(str(operation_id))}</code>"),
        )
        try:
            recipient_name = await asyncio.to_thread(_recipient_name, receiver_id)
            await send_operation_image(
                message.bot, receiver_id, amount, "received", recipient_name,
                operation_id,
                ("<b>Получен перевод TOKENS</b>\n\n"
                 f"Отправитель: <code>{message.from_user.id}</code>\n"
                 f"Сумма: <b>{fmt(amount_units)} TKS</b>\n"
                 f"Операция: <code>{html.escape(str(operation_id))}</code>"),
            )
        except Exception:
            logger.exception("Could not notify transfer recipient")
        await message.answer("Операция завершена. Главное меню ниже.", reply_markup=main_keyboard())
    except ValueError as error:
        await send_section(message, "TOKENS TRANSFER", "TRANSFER FAILED", "Операция не выполнена", "Проверь данные", html.escape(str(error)))
    except Exception:
        logger.exception("Transfer failed")
        await send_section(message, "TOKENS TRANSFER", "TRANSFER ERROR", "Не удалось выполнить перевод", "Проверь историю перед повтором", "Не удалось подтвердить результат. Не отправляй перевод повторно, пока не проверишь историю операций.")


# --------------------------------------------------
# HISTORY
# --------------------------------------------------

@dp.message(F.text == HISTORY)
async def history_handler(message: Message):
    try:
        await asyncio.to_thread(ensure_user, message.from_user)

        transactions = await asyncio.to_thread(_history_for_user, message.from_user.id, 15)

        await send_section(
            message,
            "TOKENS ACTIVITY",
            "TRANSACTION HISTORY",
            "Все операции твоего аккаунта",
            f"{len(transactions)} последних записей",
            " <b>История TOKENS Wallet</b>",
        )

        if not transactions:
            await message.answer(
                "Пока нет операций.",
                reply_markup=main_keyboard(),
            )
            return

        lines = ["<b>Последние операции:</b>\n"]

        for tx in transactions:
            outgoing = tx["sender_id"] == message.from_user.id

            if tx["kind"] == "deposit":
                icon = ""
                label = "Пополнение"
                sign = "+"
            elif tx["kind"] == "withdraw":
                icon = ""
                label = "Списание"
                sign = "−"
            elif outgoing:
                icon = "↗"
                label = "Отправлено"
                sign = "−"
            else:
                icon = "↙"
                label = "Получено"
                sign = "+"

            lines.append(
                f"{icon} <b>{label}</b>\n"
                f"{sign}{fmt(tx['amount_units'])} TKS\n"
                f"<code>{tx["operation_id"]}</code>"
            )

        await message.answer(
            "\n\n".join(lines),
            reply_markup=main_keyboard(),
            parse_mode="HTML",
        )

    except Exception:
        logger.exception("History failed")
        await message.answer("Не удалось загрузить историю.")


# --------------------------------------------------
# ACCOUNT
# --------------------------------------------------

@dp.message(F.text == ACCOUNT)
async def account_handler(message: Message):
    try:
        await asyncio.to_thread(ensure_user, message.from_user)

        user = await asyncio.to_thread(_account_for_user, message.from_user.id)

        username = (
            f"@{html.escape(user['username'])}"
            if user["username"]
            else "Не указан"
        )

        await send_section(
            message,
            "TOKENS ACCOUNT",
            "YOUR PROFILE",
            html.escape(user['first_name']),
            f"ID: {user['telegram_id']}",
            (
                " <b>Твой TOKENS Account</b>\n\n"
                f"Имя: {html.escape(user['first_name'])}\n"
                f"Username: {username}\n"
                f"Telegram ID: <code>{user['telegram_id']}</code>\n"
                f"Баланс: <b>{user['balance']} TKS</b>"
            ),
        )

    except Exception:
        logger.exception("Account screen failed")
        await message.answer("Не удалось открыть аккаунт.")


# --------------------------------------------------
# COMMUNITY
# --------------------------------------------------

@dp.message(F.text == COMMUNITY)
async def community_handler(message: Message):
    me = await message.bot.get_me()

    await send_section(
        message,
        "TOKENS COMMUNITY",
        "JOIN THE COMMUNITY",
        "Развивай экосистему вместе с нами",
        "INVITE  •  CONNECT  •  GROW",
        (
            " <b>TOKENS COMMUNITY</b>\n\n"
            f"Твоя ссылка:\n"
            f"https://t.me/{me.username}?start=ref_{message.from_user.id}"
        ),
    )


@dp.message(F.text == MINI_APP)
async def miniapp_handler(message: Message):
    url = (getattr(settings, "WEBAPP_URL", "") or "").strip()
    if url.startswith("https://"):
        await message.answer(
            "Открой приложение через кнопку в главном меню.",
            reply_markup=main_keyboard(),
        )
    else:
        await message.answer(
            "Веб-приложение пока не опубликовано. "
            "Пока можно пользоваться командами бота. Скоро AUTORIA откроется здесь.",
            reply_markup=main_keyboard(),
        )


# --------------------------------------------------
# FREE SOCIAL GAMES — PRIVATE CHATS AND GROUPS
# --------------------------------------------------

def award_social_xp(user_id: int) -> int:
    """Award at most 5 XP per user per UTC day for free social play."""
    day = time.strftime("%Y-%m-%d", time.gmtime())
    try:
        from app.services.experience import grant_xp
        result = grant_xp(
            user_id, 5, "social_game",
            f"social-game:{int(user_id)}:{day}",
        )
        return 5 if result["awarded"] else 0
    except Exception:
        logger.exception("Could not award social-game XP")
        return 0


@dp.message(Command("games"))
async def social_games_help(message: Message):
    await message.answer(
        "<b>TOKENS · SOCIAL GAMES</b>\n\n"
        "/dice — кубик 🎲\n"
        "/dart — дартс 🎯\n"
        "/basketball — баскетбол 🏀\n"
        "/football — футбол ⚽\n"
        "/bowling — боулинг 🎳\n\n"
        "Это анимации Telegram без ставок и списаний TKS/GT. "
        "Доступны в личных чатах и группах.",
        parse_mode="HTML",
    )


@dp.message(Command("roulette"))
async def social_roulette(message: Message):
    number = secrets.randbelow(37)
    color = "зелёное" if number == 0 else ("красное" if number in {
        1,3,5,7,9,12,14,16,18,19,21,23,25,27,30,32,34,36
    } else "чёрное")
    xp = award_social_xp(message.from_user.id)
    await message.answer(
        "<b>TOKENS · РУЛЕТКА</b>\n\n"
        f"Результат: <b>{number}</b> · {color}\n"
        "Бесплатный социальный раунд — без ставок и денежных призов."
        + (f"\n\n+{xp} XP за активность" if xp else ""),
        parse_mode="HTML",
    )


@dp.message(Command("dice"))
async def social_dice(message: Message):
    result = await message.answer_dice(emoji="🎲")
    xp = award_social_xp(message.from_user.id)
    if xp:
        await message.answer(f"Результат кубика: {result.dice.value}. +{xp} XP за активность.")
    else:
        await message.answer(f"Результат кубика: {result.dice.value}.")


@dp.message(Command("coin"))
async def social_coin(message: Message):
    side = "ОРЁЛ" if secrets.randbelow(2) == 0 else "РЕШКА"
    xp = award_social_xp(message.from_user.id)
    await message.answer(
        f"<b>TOKENS · МОНЕТКА</b>\n\nРезультат: <b>{side}</b>"
        + (f"\n+{xp} XP за активность" if xp else ""),
        parse_mode="HTML",
    )



# --------------------------------------------------
# TELEGRAM ANIMATION GAMES — NO STAKES OR PRIZES
# --------------------------------------------------

async def show_games(message: Message):
    await message.answer(
        "<b>TOKENS · МИНИ-ИГРЫ</b>\n\n"
        "Это короткие развлекательные анимации Telegram. Никаких ставок, платежей, "
        "списаний TKS/GT или денежных призов нет. Анимации не влияют на баланс.\n\n"
        "Выбери анимацию:",
        reply_markup=ReplyKeyboardMarkup(
            keyboard=[
                [KeyboardButton(text="🎲 Кубик"), KeyboardButton(text="🎯 Дартс")],
                [KeyboardButton(text="🏀 Баскетбол"), KeyboardButton(text="⚽ Футбол")],
                [KeyboardButton(text="🎳 Боулинг")],
                [KeyboardButton(text=BACK)],
            ],
            resize_keyboard=True,
            is_persistent=True,
        ),
        parse_mode="HTML",
    )


async def send_fun_animation(message: Message, emoji: str, label: str):
    try:
        result = await message.answer_dice(emoji=emoji)
        await message.answer(f"{label}: анимация завершена.")
    except Exception:
        logger.exception("Telegram animation %s failed", emoji)
        await message.answer("Telegram сейчас не смог показать анимацию. Попробуй ещё раз.")


@dp.message(F.text == "🎲 Кубик")
async def fun_dice_handler(message: Message):
    await send_fun_animation(message, "🎲", "Кубик")


@dp.message(F.text == "🎯 Дартс")
@dp.message(Command("dart"))
async def fun_darts_handler(message: Message):
    await send_fun_animation(message, "🎯", "Дартс")


@dp.message(F.text == "🏀 Баскетбол")
@dp.message(Command("basketball"))
async def fun_basketball_handler(message: Message):
    await send_fun_animation(message, "🏀", "Баскетбол")


@dp.message(F.text == "⚽ Футбол")
@dp.message(Command("football"))
async def fun_football_handler(message: Message):
    await send_fun_animation(message, "⚽", "Футбол")


@dp.message(F.text == "🎳 Боулинг")
@dp.message(Command("bowling"))
async def fun_bowling_handler(message: Message):
    await send_fun_animation(message, "🎳", "Боулинг")


@dp.message(Command("games"))
async def games_command_handler(message: Message):
    await show_games(message)


# --------------------------------------------------
# ADMIN OPERATIONS
# --------------------------------------------------

def is_admin(user_id):
    return int(user_id) in settings.ADMIN_IDS


@dp.message(Command("admin"))
async def admin_panel_handler(message: Message):
    if not is_admin(message.from_user.id):
        await message.answer("Доступ запрещён.")
        return

    await send_section(
        message,
        "TOKENS ADMIN",
        "ADMIN CONTROL CENTER",
        "Управление аккаунтами и игровыми ограничениями",
        "TOKENS  •  GT  •  AUDIT",
        (
            "<b>Административная панель</b>\n\n"
            "<code>/credit USER_ID AMOUNT</code> — начислить TOKENS\n"
            "<code>/debit USER_ID AMOUNT</code> — списать TOKENS\n"
            "<code>/gt_add USER_ID AMOUNT [reason]</code> — начислить GT\n"
            "<code>/gt_take USER_ID AMOUNT [reason]</code> — списать GT\n"
            "<code>/gt_balance USER_ID</code> — проверить GT\n"
            "<code>/gameban USER_ID [reason]</code> — запретить игры\n"
            "<code>/gameunban USER_ID [reason]</code> — снять запрет\n"
            "<code>/gt_admin_log</code> — журнал действий"
        ),
    )


@dp.message(Command("credit"))
async def admin_credit(message: Message):
    if not is_admin(message.from_user.id):
        await message.answer(" Нет доступа.")
        return

    parts = (message.text or "").split()

    if len(parts)!= 3:
        await message.answer(
            "Формат: <code>/credit TELEGRAM_ID СУММА</code>",
            parse_mode="HTML",
        )
        return

    try:
        target_id = int(parts[1])

        with SessionLocal() as db:
            tx = deposit(
                db,
                target_id,
                parts[2],
                description=f"Admin credit by {message.from_user.id}",
            )

        await send_operation_image(
            message.bot,
            target_id,
            tx.amount_units / 1_000_000,
            "deposit",
            "TOKENS WALLET",
            tx.operation_id,
            " <b>На твой баланс зачислены TOKENS.</b>",
        )

        await message.answer(
            " Пополнение выполнено.\n"
            f"Получатель: <code>{target_id}</code>\n"
            f"Сумма: <b>{fmt(tx.amount_units)} TKS</b>",
            parse_mode="HTML",
            reply_markup=main_keyboard(),
        )

    except ValueError as error:
        await message.answer(f" {html.escape(str(error))}")
    except Exception:
        logger.exception("Admin credit failed")
        await message.answer(
            "Операция не выполнена. Проверь ID пользователя и его кошелёк."
        )


@dp.message(Command("debit"))
async def admin_debit(message: Message):
    if not is_admin(message.from_user.id):
        await message.answer(" Нет доступа.")
        return

    parts = (message.text or "").split()

    if len(parts)!= 3:
        await message.answer(
            "Формат: <code>/debit TELEGRAM_ID СУММА</code>",
            parse_mode="HTML",
        )
        return

    try:
        target_id = int(parts[1])

        with SessionLocal() as db:
            tx = withdraw(
                db,
                target_id,
                parts[2],
                description=f"Admin debit by {message.from_user.id}",
            )

        await send_operation_image(
            message.bot,
            target_id,
            tx.amount_units / 1_000_000,
            "withdraw",
            "TOKENS WALLET",
            tx.operation_id,
            " <b>С баланса списаны TOKENS.</b>",
        )

        await message.answer(
            " Списание выполнено.\n"
            f"Пользователь: <code>{target_id}</code>\n"
            f"Сумма: <b>{fmt(tx.amount_units)} TKS</b>",
            parse_mode="HTML",
            reply_markup=main_keyboard(),
        )

    except ValueError as error:
        await message.answer(f" {html.escape(str(error))}")
    except Exception:
        logger.exception("Admin debit failed")
        await message.answer("Операция не выполнена.")


# --------------------------------------------------
# --------------------------------------------------
# TOKENS SHOP — TELEGRAM STARS
# --------------------------------------------------

@dp.message(F.text == SHOP)
async def tnc_shop_button_handler(message: Message):
    await tnc_shop_handler(message)


@dp.message(Command("shop"))
async def tnc_shop_handler(message: Message):
    await send_section(
        message,
        "TOKENS SHOP",
        "CHOOSE YOUR PACKAGE",
        "Пополнение внутреннего баланса TOKENS",
        "1 TKS = 50 Telegram Stars",
        (
            "<b>Магазин TOKENS</b>\n\n"
            "Выбери пакет кнопкой внизу.\n\n"
            "1 TKS — 50 Stars\n"
            "10 TKS — 500 Stars\n"
            "100 TKS — 5 000 Stars\n"
            "1 000 TKS — 50 000 Stars\n\n"
            "Баланс зачисляется после подтверждения успешного платежа Telegram."
        ),
    )
    await message.answer("Выбери пакет пополнения:", reply_markup=shop_keyboard())


async def create_tnc_invoice(message: Message, package: int):
    from app.services.stars import create_order
    try:
        payload, stars = create_order(message.from_user.id, package)
        expected = package * 50
        if int(stars) != expected:
            raise ValueError("Стоимость заказа не совпадает с тарифом магазина.")
        await message.answer_invoice(
            title=f"{package:,} TKS",
            description=f"Пополнение внутреннего баланса TOKENS на {package:,} монет.",
            payload=payload,
            currency="XTR",
            prices=[LabeledPrice(label=f"{package:,} TKS", amount=int(stars))],
        )
    except Exception:
        logger.exception("Could not create TOKENS Stars invoice")
        await message.answer("Не удалось создать счёт. Попробуй позже.", reply_markup=shop_keyboard())


@dp.message(F.text.in_({SHOP_1, SHOP_10, SHOP_100, SHOP_1000}))
async def tnc_shop_package_handler(message: Message):
    packages = {SHOP_1: 1, SHOP_10: 10, SHOP_100: 100, SHOP_1000: 1000}
    await create_tnc_invoice(message, packages[message.text])


@dp.pre_checkout_query()
async def tnc_pre_checkout_handler(query: PreCheckoutQuery):
    payload = query.invoice_payload or ""

    if query.currency!= "XTR":
        await query.answer(
            ok=False,
            error_message="Неверная валюта платежа."
        )
        return

    try:
        if payload.startswith("city_"):
            from app.routers.city import check_city_stars_order
            valid = check_city_stars_order(payload, query.from_user.id, query.total_amount)
        elif payload.startswith("gt_"):
            from app.services.game_tokens import check_stars_order

            valid = check_stars_order(
                payload,
                query.from_user.id,
                query.total_amount,
            )
        else:
            from app.services.stars import check_order

            valid = check_order(
                payload,
                query.from_user.id,
                query.total_amount,
            )

        if valid:
            await query.answer(ok=True)
        else:
            await query.answer(
                ok=False,
                error_message="Заказ недействителен. Создай новый счёт."
            )
    except Exception:
        logger.exception("Stars pre-checkout validation failed")
        await query.answer(
            ok=False,
            error_message="Не удалось проверить заказ. Попробуй ещё раз."
        )


@dp.message(F.successful_payment)
async def tnc_successful_payment_handler(message: Message):
    payment = message.successful_payment
    payload = payment.invoice_payload or ""

    if payment.currency!= "XTR":
        await message.answer(
            "Не удалось подтвердить валюту платежа. Обратись в поддержку."
        )
        return

    try:
        if payload.startswith("city_"):
            from app.routers.city import complete_city_stars_payment
            result = complete_city_stars_payment(
                payload=payload,
                user_id=message.from_user.id,
                stars=payment.total_amount,
                charge_id=payment.telegram_payment_charge_id,
            )
            if result["already_processed"]:
                await message.answer("Этот платёж уже обработан — предмет повторно не начислялся.")
            else:
                await message.answer(
                    f"<b>Покупка AUTORIA CITY успешна!</b>\\n\\n"
                    f"Получен предмет: <b>{html.escape(result['name'])}</b>\\n"
                    f"Оплачено: <b>{payment.total_amount} Stars</b>\\n\\n"
                    "Предмет добавлен в инвентарь города. Открой мини-приложение и обнови экран.",
                    parse_mode="HTML",
                )
            return

        if payload.startswith("gt_"):
            from app.services.game_tokens import complete_stars_payment

            result = complete_stars_payment(
                payload=payload,
                user_id=message.from_user.id,
                stars=payment.total_amount,
                charge_id=payment.telegram_payment_charge_id,
            )

            if result["already_processed"]:
                await message.answer(
                    "Этот платёж уже был обработан. Повторного начисления нет."
                )
                return

            await message.answer(
                " <b>Покупка Game Tokens успешна!</b>\n\n"
                f"Начислено: <b>{result['tokens']:,} GT</b>\n"
                f"Оплачено: <b>{payment.total_amount} Stars</b>\n\n"
                "Игровой баланс обновлён.",
                parse_mode="HTML",
            )
            return

        from app.services.stars import complete_payment

        credited = complete_payment(
            payload=payload,
            user_id=message.from_user.id,
            stars_amount=payment.total_amount,
            charge_id=payment.telegram_payment_charge_id,
        )

        if credited:
            await message.answer(
                " <b>Оплата прошла успешно!</b>\n\n"
                "TKS зачислены на твой баланс.\n"
                "Проверить баланс можно в разделе «Кошелёк».",
                parse_mode="HTML",
            )
        else:
            await message.answer(
                "Этот платёж уже обработан или заказ недействителен. "
                "Если баланс не обновился, обратись в поддержку."
            )

    except Exception:
        logger.exception("Telegram Stars payment processing failed")
        await message.answer(
            "Telegram подтвердил оплату, но зачисление требует проверки. "
            "Не оплачивай повторно — обратись в поддержку."
        )

# --------------------------------------------------
# TOKENS GAMES ADMIN COMMANDS
# --------------------------------------------------

@dp.message(Command("gt_add"))
async def gt_admin_add(message: Message):
    if not is_admin(message.from_user.id):
        await message.answer(" Нет доступа.")
        return

    parts = (message.text or "").split(maxsplit=3)
    if len(parts) < 3:
        await message.answer(
            "Использование:\n/gt_add USER_ID AMOUNT [причина]"
        )
        return

    try:
        from app.services.game_tokens import admin_adjust_tokens

        user_id = int(parts[1])
        amount = int(parts[2])
        reason = parts[3] if len(parts) > 3 else "Выдано администратором"

        new_balance = admin_adjust_tokens(
            message.from_user.id,
            user_id,
            amount,
            "admin_add",
            reason,
        )
        await message.answer(
            " <b>GT начислены</b>\n"
            f"Игрок: <code>{user_id}</code>\n"
            f"Начислено: <b>{amount:,} GT</b>\n"
            f"Новый баланс: <b>{new_balance:,} GT</b>",
            parse_mode="HTML",
        )
    except (ValueError, TypeError) as error:
        await message.answer(f"Ошибка: {error}")
    except Exception:
        logger.exception("Admin GT credit failed")
        await message.answer("Не удалось начислить GT. Проверь журнал сервера.")


@dp.message(Command("gt_take"))
async def gt_admin_take(message: Message):
    if not is_admin(message.from_user.id):
        await message.answer(" Нет доступа.")
        return

    parts = (message.text or "").split(maxsplit=3)
    if len(parts) < 3:
        await message.answer(
            "Использование:\n/gt_take USER_ID AMOUNT [причина]"
        )
        return

    try:
        from app.services.game_tokens import admin_adjust_tokens

        user_id = int(parts[1])
        amount = int(parts[2])
        reason = parts[3] if len(parts) > 3 else "Списано администратором"

        new_balance = admin_adjust_tokens(
            message.from_user.id,
            user_id,
            amount,
            "admin_take",
            reason,
        )
        await message.answer(
            " <b>GT списаны</b>\n"
            f"Игрок: <code>{user_id}</code>\n"
            f"Списано: <b>{amount:,} GT</b>\n"
            f"Новый баланс: <b>{new_balance:,} GT</b>",
            parse_mode="HTML",
        )
    except (ValueError, TypeError) as error:
        await message.answer(f"Ошибка: {error}")
    except Exception:
        logger.exception("Admin GT debit failed")
        await message.answer("Не удалось списать GT. Проверь журнал сервера.")


@dp.message(Command("gt_balance"))
async def gt_admin_balance(message: Message):
    if not is_admin(message.from_user.id):
        await message.answer(" Нет доступа.")
        return

    parts = (message.text or "").split()
    if len(parts)!= 2:
        await message.answer("Использование:\n/gt_balance USER_ID")
        return

    try:
        from app.services.game_tokens import get_balance

        user_id = int(parts[1])
        amount = get_balance(user_id)
        await message.answer(
            f"Игрок: <code>{user_id}</code>\n"
            f"Баланс: <b>{amount:,} GT</b>",
            parse_mode="HTML",
        )
    except ValueError:
        await message.answer("Некорректный Telegram ID.")
    except Exception:
        logger.exception("Admin GT balance lookup failed")
        await message.answer("Не удалось получить баланс.")


@dp.message(Command("gameban"))
async def gt_admin_ban(message: Message):
    if not is_admin(message.from_user.id):
        await message.answer(" Нет доступа.")
        return

    parts = (message.text or "").split(maxsplit=2)
    if len(parts) < 2:
        await message.answer(
            "Использование:\n/gameban USER_ID [причина]"
        )
        return

    try:
        from app.services.game_tokens import set_game_ban

        user_id = int(parts[1])
        reason = parts[2] if len(parts) > 2 else "Блокировка администратором"
        set_game_ban(message.from_user.id, user_id, True, reason)

        await message.answer(
            f" Игрок <code>{user_id}</code> заблокирован в TOKENS Games.",
            parse_mode="HTML",
        )
    except ValueError:
        await message.answer("Некорректный Telegram ID.")
    except Exception:
        logger.exception("Game ban failed")
        await message.answer("Не удалось заблокировать игрока.")


@dp.message(Command("gameunban"))
async def gt_admin_unban(message: Message):
    if not is_admin(message.from_user.id):
        await message.answer(" Нет доступа.")
        return

    parts = (message.text or "").split(maxsplit=2)
    if len(parts) < 2:
        await message.answer(
            "Использование:\n/gameunban USER_ID [причина]"
        )
        return

    try:
        from app.services.game_tokens import set_game_ban

        user_id = int(parts[1])
        reason = parts[2] if len(parts) > 2 else "Разблокировка администратором"
        set_game_ban(message.from_user.id, user_id, False, reason)

        await message.answer(
            f" Игрок <code>{user_id}</code> разблокирован в TOKENS Games.",
            parse_mode="HTML",
        )
    except ValueError:
        await message.answer("Некорректный Telegram ID.")
    except Exception:
        logger.exception("Game unban failed")
        await message.answer("Не удалось разблокировать игрока.")


@dp.message(Command("gt_admin_log"))
async def gt_admin_log_handler(message: Message):
    if not is_admin(message.from_user.id):
        await message.answer(" Нет доступа.")
        return

    try:
        from app.services.game_tokens import get_admin_log

        rows = get_admin_log(20)
        await send_section(
            message,
            "TOKENS ADMIN AUDIT",
            "ADMIN ACTIVITY LOG",
            "Последние административные операции",
            f"{len(rows)} записей",
            "Журнал действий администраторов TOKENS Games.",
        )
        if not rows:
            await message.answer("Журнал административных действий пока пуст.")
            return

        lines = ["<b>Журнал TOKENS Games — последние 20 действий</b>"]
        for row in rows:
            lines.append(
                f"\n<code>{row['action']}</code>"
                f"\nАдмин: <code>{row['admin_id']}</code>"
                f" → Игрок: <code>{row['user_id']}</code>"
                f"\nКоличество: <b>{row['amount']:,} GT</b>"
                f"\nПричина: {row['reason'] or '—'}"
            )

        await message.answer("\n".join(lines), parse_mode="HTML")
    except Exception:
        logger.exception("Game admin log failed")
        await message.answer("Не удалось загрузить журнал.")


@dp.message(Command("garage"))
@dp.message(F.text == "🚗 Мой гараж")
async def garage_entry_handler(message: Message):
    await send_autoria_section(message, "garage", "МОЙ ГАРАЖ",
        "Твоя личная коллекция автомобилей",
        "Все собранные модели и дубликаты в одном месте")


@dp.message(Command("album"))
@dp.message(F.text == "📚 Мой альбом")
async def album_entry_handler(message: Message):
    await send_autoria_section(message, "garage", "КОЛЛЕКЦИОННЫЙ АЛЬБОМ",
        "Собирай автомобильные легенды",
        "Открой гараж и следи за своей коллекцией")


@dp.message(Command("daily"))
@dp.message(F.text == "🎁 Бесплатный кейс")
async def daily_entry_handler(message: Message):
    await send_autoria_section(message, "home", "ЕЖЕДНЕВНЫЙ КЕЙС",
        "Каждый день — новое бесплатное открытие",
        "Нажми «Открыть» в панели ежедневного кейса внутри AUTORIA")


@dp.message(Command("profile"))
@dp.message(F.text == "👤 Профиль")
async def profile_entry_handler(message: Message):
    await send_autoria_section(message, "profile", "ПРОФИЛЬ КОЛЛЕКЦИОНЕРА",
        "Твой уровень, XP и достижения", "Личный прогресс в AUTORIA")


@dp.message(Command("race"))
@dp.message(F.text == "🏁 Гонки")
async def race_entry_handler(message: Message):
    url = autoria_url("race")
    if not url:
        await message.answer("Гоночный режим временно недоступен. Открой AUTORIA позже.")
        return
    await message.answer(
        "<b>AUTORIA SPRINT</b>\n\n"
        "Полноэкранный аркадный заезд. Управление с клавиатуры или сенсорных кнопок.",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[[
            InlineKeyboardButton(text="НАЧАТЬ ГОНКУ ↗", web_app=WebAppInfo(url=url))
        ]]),
        parse_mode="HTML",
    )
    await message.answer("Навигация AUTORIA:", reply_markup=main_keyboard())


@dp.message(Command("quests"))
@dp.message(F.text == "🎯 Квесты")
async def quests_entry_handler(message: Message):
    url = autoria_url("quests")
    if not url:
        await message.answer("Квесты временно недоступны. Открой AUTORIA позже.")
        return
    await message.answer(
        "<b>КВЕСТЫ КОЛЛЕКЦИОНЕРА</b>\n\n"
        "Ежедневные и коллекционные задания с заранее указанными наградами XP.",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[[
            InlineKeyboardButton(text="ОТКРЫТЬ КВЕСТЫ ↗", web_app=WebAppInfo(url=url))
        ]]),
        parse_mode="HTML",
    )
    await message.answer("Навигация AUTORIA:", reply_markup=main_keyboard())


@lru_cache(maxsize=256)
def _autoria_wikimedia_photo(make: str, model: str):
    """Find a vehicle photo on Wikipedia and retain source/license attribution."""
    params = urlencode({
        "action": "query", "generator": "search",
        "gsrsearch": f'"{make} {model}" car',
        "gsrlimit": 8, "prop": "pageimages|imageinfo",
        "piprop": "thumbnail", "pithumbsize": 900,
        "iiprop": "url|extmetadata", "iiurlwidth": 900,
        "format": "json",
    })
    request = Request(
        "https://en.wikipedia.org/w/api.php?" + params,
        headers={"User-Agent": "AUTORIA-CollectionBot/1.0 (vehicle catalog artwork)"},
    )
    with urlopen(request, timeout=9) as response:
        payload = json.loads(response.read().decode("utf-8"))
    pages = list((payload.get("query", {}).get("pages") or {}).values())
    tokens = [x.lower() for x in (make + " " + model).split() if len(x) > 2]
    page = next((p for p in pages if p.get("thumbnail") and
                 sum(t in p.get("title", "").lower() for t in tokens) >= min(2, len(tokens))),
                next((p for p in pages if p.get("thumbnail")), None))
    if not page:
        return None
    meta = (page.get("imageinfo") or [{}])[0].get("extmetadata") or {}
    def clean(key):
        import re
        return re.sub(r"\\s+", " ", re.sub(r"<[^>]*>", " ", str((meta.get(key) or {}).get("value", "")))).strip()
    return {
        "url": page["thumbnail"]["source"],
        "source": page.get("fullurl") or "https://en.wikipedia.org/",
        "credit": clean("Attribution") or clean("Artist") or page.get("title", "Wikipedia"),
        "license": clean("LicenseShortName") or "Лицензия указана на странице источника",
    }


async def send_autoria_catalog_preview(message: Message):
    """Send a compact, photo-led Telegram showroom preview with source credits."""
    with SessionLocal() as db:
        cars = (db.query(CarCatalog)
                .filter(CarCatalog.is_active.is_(True))
                .order_by(CarCatalog.make, CarCatalog.model)
                .limit(6).all())
        cars = [{"make": c.make, "model": c.model, "year": c.debut_year,
                 "rarity": c.rarity} for c in cars]
    if not cars:
        await send_autoria_section(message, "catalog", "АВТОСАЛОН",
            "Каталог автомобилей", "Открой AUTORIA, чтобы посмотреть модели")
        return
    results = await asyncio.gather(*[
        asyncio.to_thread(_autoria_wikimedia_photo, car["make"], car["model"])
        for car in cars
    ], return_exceptions=True)
    media = []
    for car, result in zip(cars, results):
        if not isinstance(result, dict) or not result.get("url"):
            continue
        caption = (f"<b>{html.escape(car['make'])} {html.escape(car['model'])}</b>\n"
                   f"{car['year']} · {html.escape(str(car['rarity']).upper())}\n"
                   f"<a href=\"{html.escape(result['source'], quote=True)}\">"
                   f"Фото: {html.escape(result['credit'][:90])} · "
                   f"{html.escape(result['license'][:45])}</a>")
        media.append(InputMediaPhoto(media=result["url"], caption=caption,
                                     parse_mode="HTML"))
    url = autoria_url("catalog")
    keyboard = InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="ОТКРЫТЬ ПОЛНЫЙ АВТОСАЛОН ↗",
                             web_app=WebAppInfo(url=url))
    ]]) if url else None
    if media:
        await message.answer_media_group(media=media)
        await message.answer(
            "<b>AUTORIA · SHOWROOM</b>\nПервые автомобили каталога. "
            "Полная коллекция — в приложении.",
            reply_markup=keyboard, parse_mode="HTML")
    else:
        await send_autoria_section(message, "catalog", "АВТОСАЛОН",
            "Изучай автомобильный каталог", "Фото временно недоступны; открой полный каталог")


@dp.message(Command("catalog"))
@dp.message(F.text == "🏎 Автосалон")
async def catalog_entry_handler(message: Message):
    await send_autoria_catalog_preview(message)


@dp.message(Command("market"))
@dp.message(F.text == "🔄 Маркет")
async def market_entry_handler(message: Message):
    await send_autoria_section(message, "market", "МАРКЕТ КОЛЛЕКЦИОНЕРОВ",
        "Обменивайся автомобилями с игроками", "Предложения и обмены внутри AUTORIA")


# UNKNOWN MESSAGE
# --------------------------------------------------

@dp.message()
async def unknown_handler(message: Message):
    await message.answer(
        "Не понял команду. Используй кнопки меню ниже или /help.",
        reply_markup=main_keyboard(),
    )


# --------------------------------------------------
# STARTUP
# --------------------------------------------------

async def main():
    if not settings.BOT_TOKEN:
        raise RuntimeError("BOT_TOKEN не настроен.")

    if not settings.ADMIN_IDS:
        logger.warning(
            "ADMIN_IDS пуст. Команды /credit и /debit недоступны."
        )

    init_database()

    bot = Bot(token=settings.BOT_TOKEN)
    commands = [
        BotCommand(command="start", description="Главное меню AUTORIA"),
        BotCommand(command="menu", description="Открыть AUTORIA"),
        BotCommand(command="garage", description="Мой гараж"),
        BotCommand(command="catalog", description="Автосалон"),
        BotCommand(command="market", description="Маркет AUTORIA"),
        BotCommand(command="race", description="Гонки AUTORIA"),
        BotCommand(command="quests", description="Квесты коллекционера"),
        BotCommand(command="daily", description="Бесплатный подарок"),
        BotCommand(command="album", description="Коллекционный альбом"),
        BotCommand(command="profile", description="Профиль коллекционера"),
        BotCommand(command="news", description="Новости AUTORIA"),
        BotCommand(command="howto", description="Как играть"),
        BotCommand(command="support", description="Поддержка AUTORIA"),
        BotCommand(command="help", description="Помощь по AUTORIA"),
    ]
    try:
        await bot.set_my_commands(commands, scope=BotCommandScopeAllPrivateChats())
        await bot.set_my_commands(commands, scope=BotCommandScopeAllGroupChats())
        app_url = autoria_url("home")
        if app_url:
            await bot.set_chat_menu_button(
                menu_button=MenuButtonWebApp(
                    text="AUTORIA",
                    web_app=WebAppInfo(url=app_url),
                )
            )
    except Exception:
        logger.exception("Could not publish Telegram app menu; continuing startup")

    logger.info("AUTORIA Bot is starting...")

    try:
        await dp.start_polling(bot)
    finally:
        await bot.session.close()


if __name__ == "__main__":
    asyncio.run(main())

    