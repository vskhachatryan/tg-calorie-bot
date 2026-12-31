import logging

import aiohttp
from config import WEATHER_API_KEY

# Используем геокодер OpenWeatherMap  
async def get_coordinates(city: str):
    url = "https://api.openweathermap.org/geo/1.0/direct"
    params = {
        "q": city,
        "limit": 1,
        "appid": WEATHER_API_KEY,
    }

    async with aiohttp.ClientSession() as session:
        try:
            async with session.get(url, params=params, timeout=10, ssl=False) as response:
                if response.status == 200:
                    data = await response.json()
                    if data:
                        return data[0]["lat"], data[0]["lon"]
                logging.error(f"Ошибка геокодера: {response.status}")
                return None
        except Exception as e:
            logging.error(f"Ошибка запроса геокодера: {e}")
            return None

# Ищем текущую температуру в городе в цельсиях 
async def get_temperature(city: str):
    coords = await get_coordinates(city)
    if coords is None:
        return None

    # Также переводим названия городов на русский
    lat, lon = coords
    url = "https://api.openweathermap.org/data/2.5/weather"
    params = {
        "lat": lat,
        "lon": lon,
        "appid": WEATHER_API_KEY,
        "units": "metric",
        "lang": "ru",
    }

    async with aiohttp.ClientSession() as session:
        try:
            async with session.get(url, params=params, timeout=10, ssl=False) as response:
                if response.status == 200:
                    data = await response.json()
                    return data["main"]["temp"]
                logging.error(f"Ошибка погоды: {response.status}")
                return None
        except Exception as e:
            logging.error(f"Ошибка запроса погоды: {e}")
            return None