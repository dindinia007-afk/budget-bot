import os
import io
import asyncio
import threading
from datetime import datetime, date

from flask import Flask
from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command
from aiogram.types import (Message, CallbackQuery, InlineKeyboardMarkup,
                           InlineKeyboardButton, BufferedInputFile)
import aiosqlite
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment

# ===== ЗАМЕНИТЕ ТОЛЬКО ЭТУ СТРОКУ =====
TOKEN = "9050984823:AAFPKhqo86-vOF4H3duGUUfHZF7gMp53jrM"
# =====================================

DB = "budget.db"
CATEGORIES = [
    "еда", "авто", "жилье и интернет", "связь", "еда вне дома",
    "развлечения", "налог", "бьюти", "здоровье", "разное"
]

# Категории, которые входят в общий лимит (все, кроме "разное")
LIMIT_CATEGORIES = [c for c in CATEGORIES if c != "разное"]

# Лимиты по категориям при первом запуске (0 = без лимита)
DEFAULT_LIMITS = {
    "еда": 1200,
    "авто": 360,
    "жилье и интернет": 160,
    "связь": 45,
    "еда вне дома": 280,
    "развлечения": 150,
    "налог": 270,
    "бьюти": 150,
    "здоровье": 55,
    "разное": 0,   # без лимита
}

DEFAULT_MONTH_LIMIT = 2700  # общий лимит (без "разное")

bot = Bot(TOKEN)
dp = Dispatcher()
waiting = {}
warned_today = {}

# ---------- БД ----------
async def init_db():
    async with aiosqlite.connect(DB) as db:
        await db.execute("""CREATE TABLE IF NOT EXISTS expenses(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER, username TEXT,
            amount REAL, category TEXT,
            month TEXT, created_at TEXT)""")
        await db.execute("CREATE TABLE IF NOT EXISTS limits(category TEXT PRIMARY KEY, amount REAL)")
        await db.execute("CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT)")
        await db.commit()
        for c in CATEGORIES:
            await db.execute("INSERT OR IGNORE INTO limits VALUES(?,?)",
                             (c, DEFAULT_LIMITS.get(c, 0)))
        await db.execute("INSERT OR IGNORE INTO settings VALUES('month_limit', ?)",
                         (str(DEFAULT_MONTH_LIMIT),))
        await db.commit()

def cur_month():
    return datetime.now().strftime("%Y-%m")

# ---------- Клавиатуры ----------
def main_kb():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="➕ Добавить расход", callback_data="add")],
        [InlineKeyboardButton(text="📊 Статистика", callback_data="stats")],
        [InlineKeyboardButton(text="🎯 Лимиты", callback_data="limits")],
        [InlineKeyboardButton(text="📥 Экспорт в Excel", callback_data="export")],
    ])

def cats_kb(prefix="cat"):
    rows = []
    for i in range(0, len(CATEGORIES), 2):
        rows.append([InlineKeyboardButton(text=c.capitalize(), callback_data=f"{prefix}:{c}")
                     for c in CATEGORIES[i:i+2]])
    rows.append([InlineKeyboardButton(text="❌ Отмена", callback_data="cancel")])
    return InlineKeyboardMarkup(inline_keyboard=rows)

# ---------- Сохранение и проверка лимитов ----------
async def save_expense(user, amount, cat):
    async with aiosqlite.connect(DB) as db:
        await db.execute(
            "INSERT INTO expenses(user_id,username,amount,category,month,created_at) VALUES(?,?,?,?,?,?)",
            (user.id, user.full_name, amount, cat, cur_month(), datetime.now().isoformat()))
        await db.commit()
    return await check_limits(user.id, cat)

async def check_limits(user_id, cat):
    month = cur_month()
    async with aiosqlite.connect(DB) as db:
        db.row_factory = aiosqlite.Row
        # сумма по категориям, входящим в общий лимит (без "разное")
        placeholders = ",".join("?" for _ in LIMIT_CATEGORIES)
        async with db.execute(
            f"SELECT SUM(amount) s FROM expenses WHERE month=? AND category IN ({placeholders})",
            (month, *LIMIT_CATEGORIES)) as cur:
            total = (await cur.fetchone())["s"] or 0
        async with db.execute(
            "SELECT SUM(amount) s FROM expenses WHERE month=? AND category=?",
            (month, cat)) as cur:
            cat_spent = (await cur.fetchone())["s"] or 0
        async with db.execute("SELECT value FROM settings WHERE key='month_limit'") as cur:
            month_limit = float((await cur.fetchone())["value"])
        async with db.execute("SELECT amount FROM limits WHERE category=?", (cat,)) as cur:
            row = await cur.fetchone()
            cat_limit = row["amount"] if row else 0

    msgs = []
    today = date.today()

    # общий лимит — только если категория входит в лимит
    if cat in LIMIT_CATEGORIES and month_limit > 0:
        p = total / month_limit
        if p >= 1.0:
            key = (user_id, "total_100")
            if warned_today.get(key) != today:
                warned_today[key] = today
                msgs.append(f"🚨 <b>Общий лимит исчерпан!</b>\n"
                            f"Потрачено {total:.0f} ₽ из {month_limit:.0f} ₽.")
        elif p >= 0.8:
            key = (user_id, "total_80")
            if warned_today.get(key) != today:
                warned_today[key] = today
                msgs.append(f"⚠️ Потрачено <b>{p*100:.0f}%</b> общего лимита: "
                            f"{total:.0f} ₽ из {month_limit:.0f} ₽.")

    # лимит категории (у "разное" лимит 0 = не проверяется)
    if cat_limit > 0:
        p = cat_spent / cat_limit
        if p >= 1.0:
            key = (user_id, f"{cat}_100")
            if warned_today.get(key) != today:
                warned_today[key] = today
                msgs.append(f"🚨 Лимит «{cat}» исчерпан: {cat_spent:.0f} ₽ из {cat_limit:.0f} ₽.")
        elif p >= 0.8:
            key = (user_id, f"{cat}_80")
            if warned_today.get(key) != today:
                warned_today[key] = today
                msgs.append(f"⚠️ Категория «{cat}»: {p*100:.0f}% лимита "
                            f"({cat_spent:.0f} ₽ из {cat_limit:.0f} ₽).")
    return "\n".join(msgs)

# ---------- Excel ----------
async def build_excel():
    month = cur_month()
    async with aiosqlite.connect(DB) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute("SELECT username, amount, category, created_at FROM expenses WHERE month=? ORDER BY created_at", (month,)) as cur:
            rows = await cur.fetchall()
        async with db.execute("SELECT value FROM settings WHERE key='month_limit'") as cur:
            month_limit = float((await cur.fetchone())["value"])
        async with db.execute("SELECT category, amount FROM limits") as cur:
            lims = {r["category"]: r["amount"] for r in await cur.fetchall()}

    wb = Workbook()
    ws = wb.active
    ws.title = "Расходы"
    ws.append(["Дата", "Кто", "Категория", "Сумма, ₽"])
    for c in ws[1]:
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor="4F81BD")
        c.alignment = Alignment(horizontal="center")
    for r in rows:
        dt = datetime.fromisoformat(r["created_at"]).strftime("%d.%m.%Y %H:%M")
        ws.append([dt, r["username"], r["category"].capitalize(), r["amount"]])
    ws.column_dimensions["A"].width = 18
    ws.column_dimensions["B"].width = 22
    ws.column_dimensions["C"].width = 20
    ws.column_dimensions["D"].width = 12
    if rows:
        ws.append([])
        ws.append(["", "", "ИТОГО", f"=SUM(D2:D{len(rows)+1})"])

    ws2 = wb.create_sheet("Сводка")
    ws2.append(["Категория", "Потрачено, ₽", "Лимит, ₽", "Остаток, ₽", "% лимита"])
    for c in ws2[1]:
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor="8064A2")
        c.alignment = Alignment(horizontal="center")

    total_limit_cats = 0
    total_other = 0
    for cat in CATEGORIES:
        s = sum(r["amount"] for r in rows if r["category"] == cat)
        l = lims.get(cat, 0)
        if cat in LIMIT_CATEGORIES:
            total_limit_cats += s
        else:
            total_other += s
        if l > 0:
            ws2.append([cat.capitalize(), s, l, l - s, f"{s/l*100:.0f}%"])
        else:
            ws2.append([cat.capitalize(), s, "без лимита", "—", "—"])

    ws2.append([])
    ws2.append(["В счёт общего лимита", total_limit_cats, month_limit,
                month_limit - total_limit_cats,
                f"{total_limit_cats/month_limit*100:.0f}%" if month_limit > 0 else "—"])
    ws2.append(["Разное (вне лимита)", total_other, "—", "—", "—"])
    ws2.append(["ВСЕГО ПОТРАЧЕНО", total_limit_cats + total_other, "—", "—", "—"])
    for col in "ABCDE":
        ws2.column_dimensions[col].width = 22

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()

# ---------- Тексты ----------
def bar(spent, limit):
    if limit <= 0:
        return ""
    p = min(spent / limit, 1.0)
    filled = int(p * 10)
    return "█" * filled + "░" * (10 - filled) + f" {int(p*100)}%"

async def stats_text():
    month = cur_month()
    async with aiosqlite.connect(DB) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute("SELECT category, SUM(amount) s FROM expenses WHERE month=? GROUP BY category", (month,)) as cur:
            by_cat = {r["category"]: r["s"] for r in await cur.fetchall()}
        async with db.execute("SELECT value FROM settings WHERE key='month_limit'") as cur:
            month_limit = float((await cur.fetchone())["value"])
        async with db.execute("SELECT category, amount FROM limits") as cur:
            lims = {r["category"]: r["amount"] for r in await cur.fetchall()}

    total_limit = sum(by_cat.get(c, 0) for c in LIMIT_CATEGORIES)
    total_other = by_cat.get("разное", 0)

    text = f"📊 <b>Расходы за {month}</b>\n\n"
    text += f"В счёт лимита: <b>{total_limit:.0f} ₽</b> из {month_limit:.0f} ₽\n"
    text += f"{bar(total_limit, month_limit)}\n"
    if total_other > 0:
        text += f"Разное (вне лимита): {total_other:.0f} ₽\n"
    text += "\n"

    for cat in CATEGORIES:
        s = by_cat.get(cat, 0)
        l = lims.get(cat, 0)
        if s == 0 and l == 0:
            continue
        if l > 0:
            text += f"• {cat}: {s:.0f} ₽ / {l:.0f} ₽ {bar(s, l)}\n"
        else:
            text += f"• {cat}: {s:.0f} ₽ (без лимита)\n"

    if total_limit > month_limit:
        text += "\n🚨 <b>Общий лимит превышен!</b>"
    return text

async def limits_text():
    async with aiosqlite.connect(DB) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute("SELECT value FROM settings WHERE key='month_limit'") as cur:
            month_limit = float((await cur.fetchone())["value"])
        async with db.execute("SELECT category, amount FROM limits") as cur:
            lims = {r["category"]: r["amount"] for r in await cur.fetchall()}
    text = f"🎯 <b>Лимиты</b>\n\nОбщий (без «разное»): {month_limit:.0f} ₽\n\n"
    for cat in CATEGORIES:
        l = lims.get(cat, 0)
        text += f"• {cat}: {l:.0f} ₽\n" if l > 0 else f"• {cat}: без лимита\n"
    text += "\nИзменить: /setlimit общий 2700 или /setlimit еда 1200"
    return text

# ---------- Хендлеры ----------
@dp.message(Command("start"))
async def start(m: Message):
    await m.answer(
        "Привет! Это семейный бюджет-бот 👨‍👩‍💻\n\n"
        "/add 1500 еда — быстрый расход\n/stats — статистика\n/limits — лимиты\n"
        "/setlimit общий 2700 — общий лимит\n/setlimit еда 1200 — лимит категории\n"
        "/export — Excel-файл\n/reset — сбросить расходы месяца\n\n"
        "«Разное» не входит в общий лимит — просто считается отдельно.",
        reply_markup=main_kb())

@dp.message(Command("add"))
async def add_cmd(m: Message):
    parts = m.text.split(maxsplit=2)
    if len(parts) < 3:
        await m.answer("Формат: /add 1500 еда")
        return
    try:
        amount = float(parts[1].replace(",", "."))
    except ValueError:
        await m.answer("Сумма должна быть числом")
        return
    cat = parts[2].strip().lower()
    if cat not in CATEGORIES:
        await m.answer(f"Категории: {', '.join(CATEGORIES)}")
        return
    warn = await save_expense(m.from_user, amount, cat)
    txt = await stats_text()
    if warn:
        txt = warn + "\n\n" + txt
    await m.answer(txt, reply_markup=main_kb())

@dp.callback_query(F.data == "add")
async def cb_add(c: CallbackQuery):
    waiting[c.from_user.id] = ("amount", None)
    await c.message.edit_text("Введите сумму расхода:", reply_markup=None)
    await c.answer()

@dp.callback_query(F.data.startswith("cat:"))
async def cb_cat(c: CallbackQuery):
    st = waiting.get(c.from_user.id)
    if not st or st[1] is None:
        await c.answer("Начните заново: /start")
        return
    cat = c.data.split(":", 1)[1]
    amount = st[1]
    waiting.pop(c.from_user.id, None)
    warn = await save_expense(c.from_user, amount, cat)
    txt = await stats_text()
    if warn:
        txt = warn + "\n\n" + txt
    await c.message.edit_text(txt, reply_markup=main_kb())
    await c.answer("Записано")

@dp.callback_query(F.data == "stats")
async def cb_stats(c: CallbackQuery):
    await c.message.edit_text(await stats_text(), reply_markup=main_kb())
    await c.answer()

@dp.callback_query(F.data == "limits")
async def cb_limits(c: CallbackQuery):
    await c.message.edit_text(await limits_text(), reply_markup=main_kb())
    await c.answer()

@dp.callback_query(F.data == "export")
async def cb_export(c: CallbackQuery):
    await c.answer("Готовлю файл...")
    data = await build_excel()
    await c.message.answer_document(BufferedInputFile(data, filename=f"budget_{cur_month()}.xlsx"),
                                    caption="📥 Ваши расходы за месяц")
    await c.message.edit_reply_markup(reply_markup=main_kb())

@dp.callback_query(F.data == "cancel")
async def cb_cancel(c: CallbackQuery):
    waiting.pop(c.from_user.id, None)
    await c.message.edit_text("Отменено.", reply_markup=main_kb())
    await c.answer()

@dp.message()
async def text_input(m: Message):
    st = waiting.get(m.from_user.id)
    if not st:
        return
    if st[0] == "amount":
        try:
            amount = float(m.text.replace(",", "."))
        except ValueError:
            await m.answer("Нужно число. Попробуйте ещё раз:")
            return
        waiting[m.from_user.id] = ("amount", amount)
        await m.answer("Выберите категорию:", reply_markup=cats_kb())

@dp.message(Command("stats"))
async def stats_cmd(m: Message):
    await m.answer(await stats_text(), reply_markup=main_kb())

@dp.message(Command("limits"))
async def limits_cmd(m: Message):
    await m.answer(await limits_text(), reply_markup=main_kb())

@dp.message(Command("export"))
async def export_cmd(m: Message):
    data = await build_excel()
    await m.answer_document(BufferedInputFile(data, filename=f"budget_{cur_month()}.xlsx"),
                            caption="📥 Ваши расходы за месяц")

@dp.message(Command("setlimit"))
async def setlimit(m: Message):
    parts = m.text.split(maxsplit=2)
    if len(parts) < 3:
        await m.answer("Формат: /setlimit общий 2700 или /setlimit еда 1200")
        return
    target = parts[1].lower().strip()
    try:
        amount = float(parts[2].replace(",", "."))
    except ValueError:
        await m.answer("Сумма должна быть числом")
        return
    async with aiosqlite.connect(DB) as db:
        if target in ("общий", "общ", "total"):
            await db.execute("UPDATE settings SET value=? WHERE key='month_limit'", (str(amount),))
        elif target in CATEGORIES:
            await db.execute("INSERT OR REPLACE INTO limits VALUES(?,?)", (target, amount))
        else:
            await m.answer(f"Неизвестно: {target}. Категории: {', '.join(CATEGORIES)} или 'общий'")
            return
        await db.commit()
    await m.answer("Лимит обновлён ✅\n\n" + await limits_text())

@dp.message(Command("reset"))
async def reset(m: Message):
    async with aiosqlite.connect(DB) as db:
        await db.execute("DELETE FROM expenses WHERE month=?", (cur_month(),))
        await db.commit()
    await m.answer("Расходы текущего месяца сброшены.", reply_markup=main_kb())

# ---------- Запуск ----------
async def start_bot():
    await init_db()
    await dp.start_polling(bot)

def run_bot():
    try:
        asyncio.run(start_bot())
    except Exception as e:
        print(f"ОШИБКА БОТА: {e}")

flask_app = Flask(__name__)

@flask_app.route('/')
def index():
    return "Bot is running"

@flask_app.route('/health')
def health():
    return "OK"

if __name__ == "__main__":
    threading.Thread(target=run_bot, daemon=True).start()
    port = int(os.environ.get("PORT", 10000))
    flask_app.run(host='0.0.0.0', port=port)
