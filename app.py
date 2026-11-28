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

@app.route('/')
def index():
    return "Flask port is open"

bot = Bot(TOKEN)
dp = Dispatcher()

@dp.message(Command("start"))
async def start(m: Message):
    await m.answer("Ура! Я работаю!")

async def run_telegram():
    try:
        print("БОТ ЗАПУСТИЛСЯ И ЖДЕТ СООБЩЕНИЙ...")
        await dp.start_polling(bot)
    except Exception as e:
        print(f"ОШИБКА TELEGRAM: {e}")

def run_bot_thread():
    asyncio.run(run_telegram())

if __name__ == "__main__":
    # Запускаем бота в фоне
    threading.Thread(target=run_bot_thread, daemon=True).start()
    # Запускаем Flask, чтобы Render видел открытый порт
    port = int(os.environ.get("PORT", 10000))
    app.run(host='0.0.0.0', port=port)
