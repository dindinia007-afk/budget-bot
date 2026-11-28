import os
import asyncio
import threading
from flask import Flask
from aiogram import Bot, Dispatcher
from aiogram.filters import Command
from aiogram.types import Message

# Вставьте сюда ваш токен
TOKEN = "9050984823:AAFPKhqo86-vOF4H3duGUUfHZF7gMp53jrM"

app = Flask(__name__)

# 1. Сначала Flask отвечает на запросы Render (порт открывается мгновенно)
@app.route('/')
def index():
    return "Bot is running"

@app.route('/health')
def health():
    return "OK"

bot = Bot(TOKEN)
dp = Dispatcher()

@dp.message(Command("start"))
async def start(m: Message):
    await m.answer("Ура! Я работаю!")

# 2. Функция для запуска бота
def run_bot():
    try:
        print("БОТ ЗАПУСТИЛСЯ И ЖДЕТ СООБЩЕНИЙ...")
        asyncio.run(dp.start_polling(bot))
    except Exception as e:
        print(f"ОШИБКА БОТА: {e}")

# 3. Flask запускает бота в фоне, как только сам запустился
if __name__ == "__main__":
    # Запускаем бота в фоновом потоке
    threading.Thread(target=run_bot, daemon=True).start()
    # Запускаем Flask
    port = int(os.environ.get("PORT", 10000))
    app.run(host='0.0.0.0', port=port)
