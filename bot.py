import asyncio
import sqlite3
import random
import time
from aiogram import Bot, Dispatcher, types, F
from aiogram.filters import CommandStart, Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import (
    ReplyKeyboardMarkup, KeyboardButton,
    InlineKeyboardMarkup, InlineKeyboardButton
)

# --- НАСТРОЙКИ ---
TOKEN = "8686843478:AAGYiNbXzqUympZv8Gyjp2tHcNpowe9rBn4"
ADMIN_ID = 8296114079

bot = Bot(token=TOKEN)
dp = Dispatcher()

# --- БАЗА ДАННЫХ ---
conn = sqlite3.connect("cards_game.db")
cursor = conn.cursor()

# 1. Карточки
cursor.execute("""
CREATE TABLE IF NOT EXISTS cards (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    photo_id TEXT,
    rarity TEXT,
    points INTEGER,
    coins INTEGER,
    name TEXT
)
""")

# 2. Игроки
cursor.execute("""
CREATE TABLE IF NOT EXISTS users (
    user_id INTEGER PRIMARY KEY,
    username TEXT,
    full_name TEXT,
    coins INTEGER DEFAULT 0,
    points INTEGER DEFAULT 0,
    cards_count INTEGER DEFAULT 0,
    last_card_time INTEGER DEFAULT 0,
    cooldown_reduction INTEGER DEFAULT 0,
    luck_active INTEGER DEFAULT 0
)
""")

# 3. Задания дня
cursor.execute("""
CREATE TABLE IF NOT EXISTS tasks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    task_type TEXT,
    target_value TEXT,
    description TEXT,
    reward INTEGER
)
""")

# 4. Выполненные задания
cursor.execute("""
CREATE TABLE IF NOT EXISTS user_tasks (
    user_id INTEGER,
    task_id INTEGER,
    PRIMARY KEY (user_id, task_id)
)
""")
conn.commit()

# --- СОСТОЯНИЯ (FSM) ---
class CreateCard(StatesGroup):
    waiting_photo = State()
    waiting_rarity = State()
    waiting_points = State()
    waiting_coins = State()
    waiting_name = State()

class GiveCoinsUser(StatesGroup):
    waiting_username = State()
    waiting_amount = State()

class GiveCoinsAll(StatesGroup):
    waiting_amount = State()

class CreateTask(StatesGroup):
    waiting_type = State()
    waiting_target = State()
    waiting_desc = State()
    waiting_reward = State()

# --- КЛАВИАТУРЫ ---
admin_kb = ReplyKeyboardMarkup(
    keyboard=[
        [KeyboardButton(text="Создать карточку 🃏"), KeyboardButton(text="Задания дня 📋")],
        [KeyboardButton(text="Дать монеты 💰"), KeyboardButton(text="Дать монеты всем 💸")],
        [KeyboardButton(text="Магазин 🛒"), KeyboardButton(text="Профиль 👤")]
    ],
    resize_keyboard=True
)

player_kb = ReplyKeyboardMarkup(
    keyboard=[
        [KeyboardButton(text="Магазин 🛒"), KeyboardButton(text="Профиль 👤")]
    ],
    resize_keyboard=True
)

rarity_kb = ReplyKeyboardMarkup(
    keyboard=[
        [KeyboardButton(text="Обычная"), KeyboardButton(text="Редкая")],
        [KeyboardButton(text="Легендарная"), KeyboardButton(text="Ультра Легендарная")],
        [KeyboardButton(text="Невозможная")]
    ],
    resize_keyboard=True,
    one_time_keyboard=True
)

task_type_kb = ReplyKeyboardMarkup(
    keyboard=[
        [KeyboardButton(text="Подписка на канал")],
        [KeyboardButton(text="Написать фразу в группу")]
    ],
    resize_keyboard=True,
    one_time_keyboard=True
)

# --- ВСПОМОГАТЕЛЬНЫЕ ФУНКЦИИ ---
def register_user(user: types.User):
    username = user.username.lower() if user.username else ""
    full_name = user.full_name or "Игрок"
    cursor.execute("SELECT user_id FROM users WHERE user_id = ?", (user.id,))
    if cursor.fetchone() is None:
        cursor.execute(
            "INSERT INTO users (user_id, username, full_name) VALUES (?, ?, ?)",
            (user.id, username, full_name)
        )
    else:
        cursor.execute(
            "UPDATE users SET username = ?, full_name = ? WHERE user_id = ?",
            (username, full_name, user.id)
        )
    conn.commit()

def format_time(seconds: int) -> str:
    hours = seconds // 3600
    minutes = (seconds % 3600) // 60
    secs = seconds % 60
    return f"{hours} часа {minutes} минуты {secs} секунд"

def roll_card(mode: str = "normal", luck: bool = False):
    """
    mode: 'normal' (обычный бросок), 'case_common' (50), 'case_rare' (100), 'case_legend' (300)
    """
    rarities = ["Обычная", "Редкая", "Легендарная", "Ультра Легендарная", "Невозможная"]
    
    if mode == "normal":
        if luck:
            # Удача поднимает на 5% все редкие кроме обычных
            weights = [60, 35, 20, 10, 6]
        else:
            weights = [60, 30, 15, 5, 1]
    elif mode == "case_common":
        weights = [75, 20, 4, 1, 0]
    elif mode == "case_rare":
        # 50/50 обычная или редкая+, может выпасть Ультра Легендарная
        weights = [50, 30, 13, 6, 1]
    elif mode == "case_legend":
        # Только редкие и невозможные (включая легендарные)
        weights = [0, 45, 35, 15, 5]
    else:
        weights = [60, 30, 15, 5, 1]

    # Пробуем подобрать редкость, для которой в базе есть хотя бы 1 карточка
    for _ in range(15):
        chosen_rarity = random.choices(rarities, weights=weights, k=1)[0]
        cursor.execute("SELECT id, photo_id, rarity, points, coins, name FROM cards WHERE rarity = ?", (chosen_rarity,))
        cards_list = cursor.fetchall()
        if cards_list:
            return random.choice(cards_list)

    # Если нужной редкости нет в базе, берем любую существующую карточку
    cursor.execute("SELECT id, photo_id, rarity, points, coins, name FROM cards")
    all_cards = cursor.fetchall()
    return random.choice(all_cards) if all_cards else None

# ==========================================
# КОМАНДА /start И ПРОФИЛЬ (В ЛИЧКЕ)
# ==========================================
@dp.message(CommandStart())
async def cmd_start(message: types.Message, state: FSMContext):
    await state.clear()
    register_user(message.from_user)
    
    if message.chat.type != "private":
        await message.answer("Напиши мне в личные сообщения, чтобы открыть магазин и профиль!")
        return

    if message.from_user.id == ADMIN_ID:
        await message.answer("Привет, владелец! Панель управления открыта.", reply_markup=admin_kb)
    else:
        await message.answer("Привет! Добро пожаловать в карточную игру. Открывай магазин ниже:", reply_markup=player_kb)

@dp.message(F.text == "Профиль 👤")
async def show_profile(message: types.Message):
    register_user(message.from_user)
    cursor.execute("SELECT coins, points, cards_count, cooldown_reduction, luck_active FROM users WHERE user_id = ?", (message.from_user.id,))
    row = cursor.fetchone()
    coins, points, cards_count, cd_red, luck = row
    
    luck_text = "Активна (+5% на следующий бросок)" if luck else "Нет"
    cd_hours = cd_red // 3600
    
    text = (
        f"👤 **Твой профиль:**\n"
        f"💰 Монеты: {coins}\n"
        f"🏆 Очки: {points}\n"
        f"🃏 Собрано карточек: {cards_count}\n"
        f"⚡ Скидка времени (Бустер): -{cd_hours} ч.\n"
        f"🍀 Удача: {luck_text}"
    )
    await message.answer(text, parse_mode="Markdown")

# ==========================================
# АДМИН-ПАНЕЛЬ: СОЗДАНИЕ КАРТОЧКИ
# ==========================================
@dp.message(F.text == "Создать карточку 🃏")
async def start_create_card(message: types.Message, state: FSMContext):
    if message.from_user.id != ADMIN_ID:
        return
    await state.set_state(CreateCard.waiting_photo)
    await message.answer("Отправьте фото", reply_markup=types.ReplyKeyboardRemove())

@dp.message(CreateCard.waiting_photo, F.photo)
async def process_photo(message: types.Message, state: FSMContext):
    await state.update_data(photo_id=message.photo[-1].file_id)
    await state.set_state(CreateCard.waiting_rarity)
    await message.answer("Редкость карточки", reply_markup=rarity_kb)

@dp.message(CreateCard.waiting_photo)
async def wrong_photo(message: types.Message):
    await message.answer("Пожалуйста, отправьте именно картинку (фото)!")

@dp.message(CreateCard.waiting_rarity)
async def process_rarity(message: types.Message, state: FSMContext):
    allowed = ["Обычная", "Редкая", "Легендарная", "Ультра Легендарная", "Невозможная"]
    if message.text not in allowed:
        await message.answer("Выберите редкость кнопкой ниже!", reply_markup=rarity_kb)
        return
    await state.update_data(rarity=message.text)
    await state.set_state(CreateCard.waiting_points)
    await message.answer("Отправьте количество очков", reply_markup=types.ReplyKeyboardRemove())

@dp.message(CreateCard.waiting_points)
async def process_points(message: types.Message, state: FSMContext):
    if not message.text.isdigit():
        await message.answer("Введите число! Например: 100")
        return
    await state.update_data(points=int(message.text))
    await state.set_state(CreateCard.waiting_coins)
    await message.answer("Отправьте количество монет")

@dp.message(CreateCard.waiting_coins)
async def process_coins(message: types.Message, state: FSMContext):
    if not message.text.isdigit():
        await message.answer("Введите число! Например: 50")
        return
    await state.update_data(coins=int(message.text))
    await state.set_state(CreateCard.waiting_name)
    await message.answer("Название карточки")

@dp.message(CreateCard.waiting_name)
async def process_name(message: types.Message, state: FSMContext):
    card_name = message.text
    data = await state.get_data()
    cursor.execute(
        "INSERT INTO cards (photo_id, rarity, points, coins, name) VALUES (?, ?, ?, ?, ?)",
        (data["photo_id"], data["rarity"], data["points"], data["coins"], card_name)
    )
    conn.commit()
    await state.clear()
    await message.answer("Карточка готова", reply_markup=admin_kb)
    
    preview_text = (
        f'Вам выпала карточка-"{card_name}"\n'
        f'Редкость: {data["rarity"]}\n'
        f'Очки: +{data["points"]} | Монеты: +{data["coins"]}\n'
        f'Следующая карточка будет доступна через 4 часа'
    )
    await message.answer_photo(photo=data["photo_id"], caption=preview_text)

# ==========================================
# АДМИН-ПАНЕЛЬ: ВЫДАЧА МОНЕТ
# ==========================================
@dp.message(F.text == "Дать монеты 💰")
async def start_give_coins_user(message: types.Message, state: FSMContext):
    if message.from_user.id != ADMIN_ID:
        return
    await state.set_state(GiveCoinsUser.waiting_username)
    await message.answer("Напишите юзернейм игрока (например: @durov)", reply_markup=types.ReplyKeyboardRemove())

@dp.message(GiveCoinsUser.waiting_username)
async def process_give_username(message: types.Message, state: FSMContext):
    target_username = message.text.replace("@", "").strip().lower()
    cursor.execute("SELECT user_id FROM users WHERE username = ?", (target_username,))
    row = cursor.fetchone()
    if row is None:
        await state.clear()
        await message.answer(f"Игрок @{target_username} не найден! Он должен написать боту /start.", reply_markup=admin_kb)
        return
    await state.update_data(target_id=row[0], target_username=target_username)
    await state.set_state(GiveCoinsUser.waiting_amount)
    await message.answer(f"Сколько монет выдать игроку @{target_username}?")

@dp.message(GiveCoinsUser.waiting_amount)
async def process_give_amount_user(message: types.Message, state: FSMContext):
    if not message.text.isdigit():
        await message.answer("Введите целое число!")
        return
    amount = int(message.text)
    data = await state.get_data()
    cursor.execute("UPDATE users SET coins = coins + ? WHERE user_id = ?", (amount, data["target_id"]))
    conn.commit()
    await state.clear()
    await message.answer(f"✅ Игроку @{data['target_username']} начислено {amount} монет!", reply_markup=admin_kb)
    try:
        await bot.send_message(data["target_id"], f"💰 Администратор начислил вам {amount} монет!")
    except Exception:
        pass

@dp.message(F.text == "Дать монеты всем 💸")
async def start_give_coins_all(message: types.Message, state: FSMContext):
    if message.from_user.id != ADMIN_ID:
        return
    await state.set_state(GiveCoinsAll.waiting_amount)
    await message.answer("Напишите сумму монет для всех игроков:", reply_markup=types.ReplyKeyboardRemove())

@dp.message(GiveCoinsAll.waiting_amount)
async def process_give_amount_all(message: types.Message, state: FSMContext):
    if not message.text.isdigit():
        await message.answer("Введите целое число!")
        return
    amount = int(message.text)
    cursor.execute("UPDATE users SET coins = coins + ?", (amount,))
    conn.commit()
    cursor.execute("SELECT user_id FROM users")
    all_users = cursor.fetchall()
    await state.clear()
    await message.answer(f"✅ Всем игрокам ({len(all_users)} чел.) начислено по {amount} монет!", reply_markup=admin_kb)
    for (uid,) in all_users:
        try:
            await bot.send_message(uid, f"🎉 Всем игрокам начислено по {amount} монет от администратора!")
        except Exception:
            pass

# ==========================================
# АДМИН-ПАНЕЛЬ: ЗАДАНИЯ ДНЯ
# ==========================================
@dp.message(F.text == "Задания дня 📋")
async def start_create_task(message: types.Message, state: FSMContext):
    if message.from_user.id != ADMIN_ID:
        return
    await state.set_state(CreateTask.waiting_type)
    await message.answer("Выберите тип задания (или напишите /clear_tasks чтобы удалить старые задания):", reply_markup=task_type_kb)

@dp.message(Command("clear_tasks"))
async def clear_tasks(message: types.Message):
    if message.from_user.id != ADMIN_ID:
        return
    cursor.execute("DELETE FROM tasks")
    cursor.execute("DELETE FROM user_tasks")
    conn.commit()
    await message.answer("🗑 Все старые задания удалены!")

@dp.message(CreateTask.waiting_type)
async def process_task_type(message: types.Message, state: FSMContext):
    if message.text == "Подписка на канал":
        await state.update_data(task_type="sub")
        await state.set_state(CreateTask.waiting_target)
        await message.answer("Отправьте юзернейм канала (например: @mychannel). Бот должен быть админом в этом канале!", reply_markup=types.ReplyKeyboardRemove())
    elif message.text == "Написать фразу в группу":
        await state.update_data(task_type="phrase")
        await state.set_state(CreateTask.waiting_target)
        await message.answer("Напишите фразу, которую игрок должен отправить в группу (например: я тебя люблю):", reply_markup=types.ReplyKeyboardRemove())
    else:
        await message.answer("Выберите вариант кнопкой!", reply_markup=task_type_kb)

@dp.message(CreateTask.waiting_target)
async def process_task_target(message: types.Message, state: FSMContext):
    await state.update_data(target_value=message.text.strip())
    await state.set_state(CreateTask.waiting_desc)
    await message.answer("Напишите текст задания, который увидят игроки (например: Подпишись на @mychannel и получи приз!):")

@dp.message(CreateTask.waiting_desc)
async def process_task_desc(message: types.Message, state: FSMContext):
    await state.update_data(description=message.text)
    await state.set_state(CreateTask.waiting_reward)
    await message.answer("Сколько монет дать за выполнение?")

@dp.message(CreateTask.waiting_reward)
async def process_task_reward(message: types.Message, state: FSMContext):
    if not message.text.isdigit():
        await message.answer("Введите число!")
        return
    reward = int(message.text)
    data = await state.get_data()
    cursor.execute(
        "INSERT INTO tasks (task_type, target_value, description, reward) VALUES (?, ?, ?, ?)",
        (data["task_type"], data["target_value"], data["description"], reward)
    )
    conn.commit()
    await state.clear()
    await message.answer(f"✅ Задание добавлено! Награда: {reward} монет.", reply_markup=admin_kb)

# ==========================================
# МАГАЗИН В ЛИЧКЕ У БОТА
# ==========================================
@dp.message(F.text == "Магазин 🛒")
async def open_shop(message: types.Message):
    if message.chat.type != "private":
        await message.answer("Магазин доступен только в личных сообщениях бота!")
        return
    register_user(message.from_user)

    shop_kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="⚡ Бустер (-1 час отката) — 15 монет", callback_data="buy_booster")],
        [InlineKeyboardButton(text="🍀 Удача (+5% на редкие) — 25 монет", callback_data="buy_luck")],
        [InlineKeyboardButton(text="📦 Кейс Обычный — 50 монет", callback_data="buy_case_common")],
        [InlineKeyboardButton(text="🎁 Кейс Редкий — 100 монет", callback_data="buy_case_rare")],
        [InlineKeyboardButton(text="👑 Кейс Легендарный — 300 монет", callback_data="buy_case_legend")]
    ])

    cursor.execute("SELECT coins FROM users WHERE user_id = ?", (message.from_user.id,))
    coins = cursor.fetchone()[0]

    await message.answer(
        f"🛒 **Магазин улучшений и кейсов**\nТвой баланс: **{coins} монет**\n\n"
        f"• **Бустер (15 монет):** уменьшает время ожидания следующей карточки на 1 час.\n"
        f"• **Удача (25 монет):** повышает шанс всех редких карт на +5% на следующую попытку.\n"
        f"• **Кейс Обычный (50 монет):** чаще выпадают обычные карты.\n"
        f"• **Кейс Редкий (100 монет):** 50/50, может выпасть Ультра Легендарная!\n"
        f"• **Кейс Легендарный (300 монет):** только редкие, легендарные и невозможные!",
        reply_markup=shop_kb,
        parse_mode="Markdown"
    )

@dp.callback_query(F.data.startswith("buy_"))
async def process_shop_buy(callback: types.CallbackQuery):
    user_id = callback.from_user.id
    item = callback.data

    prices = {
        "buy_booster": 15,
        "buy_luck": 25,
        "buy_case_common": 50,
        "buy_case_rare": 100,
        "buy_case_legend": 300
    }
    cost = prices[item]

    cursor.execute("SELECT coins, cooldown_reduction FROM users WHERE user_id = ?", (user_id,))
    coins, cd_red = cursor.fetchone()

    if coins < cost:
        await callback.answer(f"Недостаточно монет! Нужно {cost}, у тебя {coins}.", show_alert=True)
        return

    cursor.execute("UPDATE users SET coins = coins - ? WHERE user_id = ?", (cost, user_id))

    if item == "buy_booster":
        if cd_red >= 3 * 3600:
            cursor.execute("UPDATE users SET coins = coins + ? WHERE user_id = ?", (cost, user_id))
            conn.commit()
            await callback.answer("Максимум можно уменьшить время до 1 часа (3 бустера)!", show_alert=True)
            return
        cursor.execute("UPDATE users SET cooldown_reduction = cooldown_reduction + 3600 WHERE user_id = ?", (user_id,))
        conn.commit()
        await callback.answer("⚡ Бустер куплен! Время ожидания уменьшено на 1 час.", show_alert=True)

    elif item == "buy_luck":
        cursor.execute("UPDATE users SET luck_active = 1 WHERE user_id = ?", (user_id,))
        conn.commit()
        await callback.answer("🍀 Удача активирована на следующий бросок!", show_alert=True)

    elif item.startswith("buy_case_"):
        mode = item.replace("buy_", "")
        card = roll_card(mode=mode, luck=False)
        if not card:
            cursor.execute("UPDATE users SET coins = coins + ? WHERE user_id = ?", (cost, user_id))
            conn.commit()
            await callback.answer("Админ еще не добавил карточки в игру!", show_alert=True)
            return

        _, photo_id, rarity, points, c_coins, name = card
        cursor.execute(
            "UPDATE users SET points = points + ?, coins = coins + ?, cards_count = cards_count + 1 WHERE user_id = ?",
            (points, c_coins, user_id)
        )
        conn.commit()
        await callback.answer("Кейс открыт!")

        caption = (
            f'🎁 Из кейса вам выпала карточка-"{name}"\n'
            f'Редкость: {rarity}\n'
            f'Награда: +{points} очков | +{c_coins} монет'
        )
        await callback.message.answer_photo(photo=photo_id, caption=caption)

# ==========================================
# ==========================================
# КОМАНДЫ В ГРУППЕ: СТАТИСТИКА, ПОМОЩЬ, ПОДАРОК, ЗАДАНИЯ
# ==========================================
@dp.message(Command("help"))
async def cmd_help(message: types.Message):
    help_text = (
        "📖 **Команды и правила игры:**\n\n"
        "🃏 **Получить карточку (раз в 4 часа):**\n"
        "Напиши в чат: `Приз`, `/Приз`, `Приво`, `Карточка` или `/Prio`\n\n"
        "📊 `/ctatistica` — таблица лидеров (по очкам, картам и монетам)\n"
        "🎁 `/podarok [сумма]` — ответь этой командой на сообщение игрока, чтобы подарить ему монеты\n"
        "📋 `/Tasks` — посмотреть и выполнить задания дня\n"
        "🛒 **Магазин и профиль** — напиши мне в личные сообщения `/start`"
    )
    await message.answer(help_text, parse_mode="Markdown")

@dp.message(Command("ctatistica"))
async def cmd_stat(message: types.Message):
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🏆 Топ по очкам", callback_data="top_points")],
        [InlineKeyboardButton(text="🃏 Топ по картам", callback_data="top_cards_count")],
        [InlineKeyboardButton(text="💰 Топ по монетам", callback_data="top_coins")]
    ])
    await message.answer("📊 Выберите категорию статистики:", reply_markup=kb)

@dp.callback_query(F.data.startswith("top_"))
async def process_top(callback: types.CallbackQuery):
    field = callback.data.replace("top_", "")
    labels = {
        "points": ("🏆 Топ по очкам:", "очков"),
        "cards_count": ("🃏 Топ по картам:", "карт"),
        "coins": ("💰 Топ по монетам:", "монет")
    }
    title, unit = labels[field]

    cursor.execute(f"SELECT username, full_name, {field} FROM users ORDER BY {field} DESC LIMIT 10")
    rows = cursor.fetchall()

    if not rows:
        await callback.answer("Пока нет игроков в статистике!", show_alert=True)
        return

    lines = [f"**{title}**\n"]
    for idx, (uname, fname, val) in enumerate(rows, start=1):
        name_display = f"@{uname}" if uname else fname
        lines.append(f"{idx}. {name_display} — {val:,} {unit}")

    await callback.message.edit_text("\n".join(lines), parse_mode="Markdown")

@dp.message(Command("podarok"))
async def cmd_podarok(message: types.Message):
    register_user(message.from_user)
    if not message.reply_to_message:
        await message.reply("Ответьте этой командой на сообщение игрока, которому хотите подарить монеты! Пример: `/podarok 50`", parse_mode="Markdown")
        return

    parts = message.text.split()
    if len(parts) < 2 or not parts[1].isdigit():
        await message.reply("Укажите сумму! Пример: `/podarok 50`", parse_mode="Markdown")
        return

    amount = int(parts[1])
    if amount <= 0:
        await message.reply("Сумма должна быть больше нуля!")
        return

    sender = message.from_user
    receiver = message.reply_to_message.from_user

    if sender.id == receiver.id or receiver.is_bot:
        await message.reply("Нельзя переводить монеты самому себе или боту!")
        return

    register_user(receiver)

    cursor.execute("SELECT coins FROM users WHERE user_id = ?", (sender.id,))
    sender_coins = cursor.fetchone()[0]

    if sender_coins < amount:
        await message.reply(f"У вас недостаточно монет! Ваш баланс: {sender_coins}")
        return

    cursor.execute("UPDATE users SET coins = coins - ? WHERE user_id = ?", (amount, sender.id))
    cursor.execute("UPDATE users SET coins = coins + ? WHERE user_id = ?", (amount, receiver.id))
    conn.commit()

    await message.reply(f"🎁 {sender.full_name} подарил(а) {amount} монет игроку {receiver.full_name}!")

@dp.message(Command("Tasks"))
async def cmd_tasks(message: types.Message):
    register_user(message.from_user)
    cursor.execute("SELECT id, task_type, target_value, description, reward FROM tasks")
    tasks = cursor.fetchall()

    if not tasks:
        await message.answer("📋 На сегодня активных заданий пока нет!")
        return

    text_lines = ["📋 **Задания дня:**\n"]
    buttons = []

    for t_id, t_type, target, desc, reward in tasks:
        text_lines.append(f"• {desc} — **Награда: {reward} монет**")
        if t_type == "sub":
            buttons.append([InlineKeyboardButton(text=f"✅ Проверить подписку ({reward} монет)", callback_data=f"check_sub_{t_id}")])

    kb = InlineKeyboardMarkup(inline_keyboard=buttons) if buttons else None
    await message.answer("\n".join(text_lines), reply_markup=kb, parse_mode="Markdown")

@dp.callback_query(F.data.startswith("check_sub_"))
async def check_sub_task(callback: types.CallbackQuery):
    user_id = callback.from_user.id
    register_user(callback.from_user)
    task_id = int(callback.data.replace("check_sub_", ""))

    cursor.execute("SELECT 1 FROM user_tasks WHERE user_id = ? AND task_id = ?", (user_id, task_id))
    if cursor.fetchone():
        await callback.answer("Ты уже выполнил это задание!", show_alert=True)
        return

    cursor.execute("SELECT target_value, reward FROM tasks WHERE id = ?", (task_id,))
    row = cursor.fetchone()
    if not row:
        await callback.answer("Задание устарело.", show_alert=True)
        return

    channel_username, reward = row
    if not channel_username.startswith("@"):
        channel_username = "@" + channel_username

    try:
        member = await bot.get_chat_member(chat_id=channel_username, user_id=user_id)
        if member.status in ["member", "administrator", "creator"]:
            cursor.execute("INSERT INTO user_tasks (user_id, task_id) VALUES (?, ?)", (user_id, task_id))
            cursor.execute("UPDATE users SET coins = coins + ? WHERE user_id = ?", (reward, user_id))
            conn.commit()
            await callback.answer(f"🎉 Задание выполнено! Начислено {reward} монет.", show_alert=True)
        else:
            await callback.answer(f"Ты еще не подписался на {channel_username}!", show_alert=True)
    except Exception:
        await callback.answer("Ошибка проверки: убедитесь, что бот является администратором канала!", show_alert=True)

# ==========================================
# ВЫБИВАНИЕ КАРТОЧКИ В ГРУППЕ И ПРОВЕРКА ФРАЗ ЗАДАНИЙ
# ==========================================
async def give_card_to_user(message: types.Message):
    user_id = message.from_user.id
    register_user(message.from_user)

    cursor.execute("SELECT last_card_time, cooldown_reduction, luck_active FROM users WHERE user_id = ?", (user_id,))
    last_time, cd_red, luck = cursor.fetchone()

    now = int(time.time())
    cooldown = max(3600, (4 * 3600) - cd_red)
    passed = now - last_time

    if passed < cooldown:
        remaining = cooldown - passed
        time_str = format_time(remaining)
        await message.reply(
            f"⏳ Осталось {time_str}\n"
            f"Чтобы ускорить время, купите в личке у бота бустеры в магазине!"
        )
        return

    card = roll_card(mode="normal", luck=bool(luck))
    if not card:
        await message.reply("Администратор еще не создал ни одной карточки!")
        return

    _, photo_id, rarity, points, coins, name = card

    cursor.execute(
        """UPDATE users
        SET last_card_time = ?, points = points + ?, coins = coins + ?,
            cards_count = cards_count + 1, luck_active = 0
        WHERE user_id = ?""",
        (now, points, coins, user_id)
    )
    conn.commit()

    hours_next = cooldown // 3600
    caption = (
        f'Вам выпала карточка-"{name}"\n'
        f'Редкость: {rarity}\n'
        f'Очки: +{points} | Монеты: +{coins}\n'
        f'Следующая карточка будет доступна через {hours_next} часа'
    )
    await message.reply_photo(photo=photo_id, caption=caption)

@dp.message(F.text)
async def handle_group_messages(message: types.Message):
    if not message.text:
        return

    text_clean = message.text.strip().lower()

    # 1. Проверяем триггеры получения карточки
    triggers = ["приз", "/приз", "приво", "карточка", "/prio"]
    if text_clean in triggers:
        await give_card_to_user(message)
        return

    # 2. Проверяем выполнение текстовых заданий дня
    if message.chat.type in ["group", "supergroup"]:
        cursor.execute("SELECT id, target_value, reward FROM tasks WHERE task_type = 'phrase'")
        phrase_tasks = cursor.fetchall()
        for t_id, target_phrase, reward in phrase_tasks:
            if target_phrase.lower() in text_clean:
                user_id = message.from_user.id
                register_user(message.from_user)
                cursor.execute("SELECT 1 FROM user_tasks WHERE user_id = ? AND task_id = ?", (user_id, t_id))
                if cursor.fetchone() is None:
                    cursor.execute("INSERT INTO user_tasks (user_id, task_id) VALUES (?, ?)", (user_id, t_id))
                    cursor.execute("UPDATE users SET coins = coins + ? WHERE user_id = ?", (reward, user_id))
                    conn.commit()
                    await message.reply(f"🎉 Задание дня выполнено! Тебе начислено {reward} монет!")

# ==========================================
# ЗАПУСК БОТА
# ==========================================
async def main():
    await bot.delete_webhook(drop_pending_updates=True)
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
