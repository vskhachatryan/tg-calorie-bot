import logging
import aiohttp

# Продвинутый расчет калорийности через оценку продукта по 4-м критериям: 1) наличие калорий, 2) точное совпадение по названию, 3) вхождение запроса в название, 4) популярность 
def _score_product(product: dict, query: str) -> tuple:
    name = (product.get("product_name") or product.get("product_name_ru") or "").lower()
    query_lower = query.lower()

    exact = 1 if name == query_lower else 0
    contains = 1 if query_lower in name else 0
    calories = product.get("nutriments", {}).get("energy-kcal_100g", 0) or 0
    has_calories = 1 if calories > 0 else 0
    popularity = product.get("unique_scans_n", 0) or 0

    return (has_calories, exact, contains, popularity)

# Ищем продукт в OpenFoodFacts и выбираем лучший из нескольких вариантов 
async def get_food_info(product_name: str):
    url = "https://search.openfoodfacts.org/search"
    params = {
        "q": product_name,
        "page_size": 5,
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

                best = max(hits, key=lambda p: _score_product(p, product_name))

                name = best.get("product_name") or best.get("product_name_ru") or "Неизвестно"
                nutriments = best.get("nutriments", {})
                calories = nutriments.get("energy-kcal_100g", 0)

                return name, calories

        except Exception as e:
            logging.error(f"Ошибка запроса OpenFoodFacts: {e}")
            return None