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

# 1. Сначала Flask отвечает на запросы Render (порт открывается мгновенно)

# 2. Функция для запуска бота
def run_bot():
    print("ПОПЫТКА ЗАПУСТИТЬ БОТА...")
    try:
        asyncio.run(dp.start_polling(bot))
        print("БОТ УСПЕШНО ЗАПУСТИЛСЯ И РАБОТАЕТ!")
    except Exception as e:
        print(f"!!! ОШИБКА БОТА: {e}")

def start_bot_delayed():
    # Небольшая задержка в 2 секунды, чтобы Flask точно успел стартовать
    threading.Timer(2.0, run_bot).start()

if __name__ == "__main__":
    # Запускаем бота с задержкой в фоне
    start_bot_delayed()
    # Запускаем Flask
    port = int(os.environ.get("PORT", 10000))
    app.run(host='0.0.0.0', port=port)
