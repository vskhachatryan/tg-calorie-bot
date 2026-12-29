import logging

import aiohttp

async def get_food_info(product_name: str):
    url = "https://search.openfoodfacts.org/search"
    params = {
        "q": product_name,
        "page_size": 1,
    }
    headers = {
        "User-Agent": "WaterCalorieBot/1.0 (your@email.com)"
    }

    async with aiohttp.ClientSession(headers=headers) as session:
        try:
            async with session.get(url, params=params, timeout=15, ssl=False) as response:
                if response.status != 200:
                    logging.error(f"Ошибка OpenFoodFacts: {response.status}")
                    return None

                data = await response.json()
                hits = data.get("hits", [])
                if not hits:
                    return None

                first = hits[0]
                name = first.get("product_name") or first.get("product_name_ru") or "Неизвестно"
                nutriments = first.get("nutriments", {})
                calories = nutriments.get("energy-kcal_100g", 0)

                return name, calories

        except Exception as e:
            logging.error(f"Ошибка запроса OpenFoodFacts: {e}")
            return None