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

@app.route('/health')
def health():
    return "OK"

bot = Bot(TOKEN)
dp = Dispatcher()

@dp.message(Command("start"))
async def start(m: Message):
    await m.answer("Ура! Я работаю!")

def run_flask():
    # Запускаем Flask в фоне, чтобы он открыл порт для Render
    port = int(os.environ.get("PORT", 10000))
    app.run(host='0.0.0.0', port=port, use_reloader=False)

if __name__ == "__main__":
    # 1. Запускаем Flask в фоновом потоке (он откроет порт)
    threading.Thread(target=run_flask, daemon=True).start()
    
    # 2. Запускаем бота в ГЛАВНОМ потоке (где ему и положено быть)
    print("=== БОТ ЗАПУСКАЕТСЯ В ГЛАВНОМ ПОТОКЕ ===")
    try:
        asyncio.run(dp.start_polling(bot))
    except Exception as e:
        print(f"=== ОШИБКА БОТА: {e} ===")
