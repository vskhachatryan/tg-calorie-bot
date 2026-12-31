import os
from dotenv import load_dotenv

# Загружаем переменные из .env 
load_dotenv()

TOKEN = os.getenv("TOKEN")
WEATHER_API_KEY = os.getenv("WEATHER_API_KEY")

# Проверяем, заданы ли токены и ключи
if not TOKEN:
    raise ValueError("TOKEN не найден. Проверь файл .env")
if not WEATHER_API_KEY:
    raise ValueError("WEATHER_API_KEY не найден. Проверь файл .env")