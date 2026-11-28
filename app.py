import asyncio
from aiogram import Bot, Dispatcher
from aiogram.filters import Command
from aiogram.types import Message

# Вставьте сюда ваш токен от BotFather
TOKEN = "9050984823:AAFPKhqo86-vOF4H3duGUUfHZF7gMp53jrM" 

bot = Bot(TOKEN)
dp = Dispatcher()

@dp.message(Command("start"))
async def start(m: Message):
    await m.answer("Ура! Я работаю!")

async def main():
    print("БОТ ЗАПУСТИЛСЯ И ЖДЕТ СООБЩЕНИЙ...")
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
