import asyncio
import logging
from math import ceil
from datetime import date
from aiogram import Bot, Dispatcher
from aiogram.filters import Command
from aiogram.types import Message, ReplyKeyboardMarkup, KeyboardButton, BufferedInputFile
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram import BaseMiddleware
from typing import Callable, Dict, Any, Awaitable

from config import TOKEN

from weather import get_temperature
from food import get_food_info

# Ставим matplotlib в режиме "Agg", чтобы графики рисовались на сервере без дисплея
import io
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

bot = Bot(token=TOKEN, timeout=60)

dp = Dispatcher()

users = {}

# Помогает обновлять дневную историю поведения пользователя
def _update_history(profile: dict, key: str, value: float):
    today = date.today().isoformat()
    profile.setdefault("history", {})
    profile["history"].setdefault(today, {"water": 0, "calories": 0, "burned": 0})
    profile["history"][today][key] += value

# Функция строит два графика по объему выпитой воды и употребленных калорий
def _build_graphs(history: dict, water_goal: int, calorie_goal: int) -> io.BytesIO:
    dates = [date.today().toordinal() - i for i in range(6, -1, -1)]
    dates_str = [date.fromordinal(d).isoformat() for d in dates]

    water = [history.get(d, {}).get("water", 0) for d in dates_str]
    water_left = [max(0, water_goal - w) for w in water]
    calories = [history.get(d, {}).get("calories", 0) for d in dates_str]
    burned = [history.get(d, {}).get("burned", 0) for d in dates_str]

    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(8, 7))

    ax1.plot(dates_str, water, marker="o", color="tab:blue", label="Выпито")
    ax1.plot(dates_str, water_left, marker="o", color="tab:green", label="Осталось")
    ax1.set_title("Вода (мл)")
    ax1.set_ylabel("мл")
    ax1.grid(True, alpha=0.3)
    ax1.tick_params(axis="x", rotation=45)
    ax1.legend()

    ax2.plot(dates_str, calories, marker="o", color="tab:orange", label="Потреблено")
    ax2.plot(dates_str, burned, marker="o", color="tab:red", label="Сожжено")
    ax2.axhline(calorie_goal, color="green", linestyle="--", label="Цель")
    ax2.set_ylabel("ккал")
    ax2.grid(True, alpha=0.3)
    ax2.tick_params(axis="x", rotation=45)
    ax2.legend()

    today = dates_str[-1]
    today_calories = history.get(today, {}).get("calories", 0)
    if today_calories > calorie_goal:
        over = today_calories - calorie_goal
        ax2.set_title(f"Калории (ккал) - перевыполнено на {round(over, 1)}")
    else:
        ax2.set_title("Калории (ккал)")

    fig.tight_layout()

    buf = io.BytesIO()
    fig.savefig(buf, format="png")
    buf.seek(0)
    plt.close(fig)
    return buf

# Нужно для логирования каждого входящего сообщения
class LoggingMiddleware(BaseMiddleware):
    async def __call__(
        self,
        handler: Callable[[Message, Dict[str, Any]], Awaitable[Any]],
        event: Message,
        data: Dict[str, Any],
    ) -> Any:
        text = event.text if event.text else "<без текста>"
        logging.info(f"Получено сообщение: {text}")
        return await handler(event, data)

dp.message.middleware(LoggingMiddleware())

# Коэффициент сожженных калорий в минуту для разных типов тренировок (лишь примерные значения)
WORKOUT_RATES = {
    "бег": 10,
    "ходьба": 5,
    "плавание": 8,
    "велосипед": 7,
    "силовая": 6,
}

# Реализация выбора типа тренировки через клавиатуру (фиксируем 5 вариантов для удобства)
workout_keyboard = ReplyKeyboardMarkup(
    keyboard=[
        [KeyboardButton(text="Бег"), KeyboardButton(text="Ходьба")],
        [KeyboardButton(text="Плавание"), KeyboardButton(text="Велосипед")],
        [KeyboardButton(text="Силовая")],
    ],
    resize_keyboard=True,
)

# Переводим минуты физ. активности в коэффициент
# Взято не из головы, а из официальных таблиц PAL 
def minutes_to_pal(minutes: int) -> float:
    """Поиск коэффициент физ. активности (PAL)"""
    if minutes <= 15:
        return 1.2
    if minutes <= 45:
        return 1.375
    if minutes <= 90:
        return 1.55
    if minutes <= 150:
        return 1.725
    return 1.9

# Идея такая: 30 мл + 500 мл за каждые 30 мин активности
def calculate_norms(weight, height, age, sex, activity):
    """Формула Миффлина-Сан Жеора"""
    weight = float(weight)
    height = float(height)
    age = int(age)
    activity = int(activity)

    water_goal = weight * 30 + (activity // 30) * 500

    if str(sex).strip().lower() == "м":
        bmr = 10 * weight + 6.25 * height - 5 * age + 5
    else:
        bmr = 10 * weight + 6.25 * height - 5 * age - 161

    calorie_goal = bmr * minutes_to_pal(activity)

    return round(water_goal), round(calorie_goal)

class ProfileForm(StatesGroup):
    """Оформление профиля"""
    weight = State()
    height = State()
    age = State()
    sex = State()
    activity = State()
    city = State()
    food_grams = State()
    workout_type = State()
    workout_minutes = State()

# Реализация команды /start с приветствием, мини-инструкцией по работе с ботом и дисклеймером
@dp.message(Command("start"))
async def cmd_start(message: Message):
    await message.answer(
        "Привет! Я бот для расчёта нормы воды и калорий.\n\n"
        "Рекомендуем ознакомиться со списком команд через /help и заполнить по порядку все пункты.\n"
        "Не забудьте обязательно заполнить свой профиль - без него расчёт невозможен: /set_profile\n\n"
        "<i>Предупреждение: прежде чем принимать решения о своём здоровье, пожалуйста, проконсультируйтесь со специалистом.</i>",
        parse_mode="HTML"
    )

# Реализация команды /help с набором команд
@dp.message(Command("help"))
async def cmd_help(message: Message):
    await message.answer(
        "Я помогу рассчитать норму воды и калорий.\n\n"
        "Для этого выполните следующие команды:\n"
        "/set_profile - настроить профиль\n"
        "/profile - посмотреть профиль\n"
        "/log_water - объем выпитой воды\n"
        "/log_food - объем употреблённой пищи\n"
        "/log_workout - записать тренировку\n"
        "/check_progress - прогресс по воде и калориям\n"
        "/graphs - графики прогресса\n"
        "/recommend - рекомендации по нагрузке\n"
        "/help - справочная информация"
    )

# Реализация команды /set_profile для заполнения профиля пользователя
# Отметим также команду await state.clear(), она нужна сбрасывать предыдущее состояние вопроса 
@dp.message(Command("set_profile"))
async def start_profile(message: Message, state: FSMContext):
    await state.clear()
    await message.answer("Введите ваш вес в кг")
    await state.set_state(ProfileForm.weight)

@dp.message(ProfileForm.weight)
async def process_weight(message: Message, state: FSMContext):
    await state.update_data(weight=message.text)
    await message.answer("Введите ваш рост в см")
    await state.set_state(ProfileForm.height)

@dp.message(ProfileForm.height)
async def process_height(message: Message, state: FSMContext):
    await state.update_data(height=message.text)
    await message.answer("Число полных лет")
    await state.set_state(ProfileForm.age)

@dp.message(ProfileForm.age)
async def process_age(message: Message, state: FSMContext):
    await state.update_data(age=message.text)
    await message.answer("Укажите ваш пол (Ж/М)")
    await state.set_state(ProfileForm.sex)

@dp.message(ProfileForm.sex)
async def process_sex(message: Message, state: FSMContext):
    await state.update_data(sex=message.text)
    await message.answer("Сколько минут в день вы проводите за физическими активностями?")
    await state.set_state(ProfileForm.activity)

@dp.message(ProfileForm.activity)
async def process_activity(message: Message, state: FSMContext):
    await state.update_data(activity=message.text)
    await message.answer("В каком городе вы живете?")
    await state.set_state(ProfileForm.city)

# Сохраняем профиль пользователя и счетчики, а также вводим history для создания графика по дням
@dp.message(ProfileForm.city)
async def process_city(message: Message, state: FSMContext):
    await state.update_data(city=message.text)
    data = await state.get_data()
    await state.clear()

    user_id = message.from_user.id

    # Считаем нормы и сразу заводим счётчики для будущего трекинга
    water_goal, calorie_goal = calculate_norms(
        data.get("weight"),
        data.get("height"),
        data.get("age"),
        data.get("sex"),
        data.get("activity"),
    )

    temperature = await get_temperature(data.get("city"))
    if temperature is not None and temperature > 25:
        water_goal += 700

    users[user_id] = {
        "weight": data.get("weight"),
        "height": data.get("height"),
        "age": data.get("age"),
        "sex": data.get("sex"),
        "activity": data.get("activity"),
        "city": data.get("city"),
        "water_goal": water_goal,
        "calorie_goal": calorie_goal,
        "logged_water": 0,
        "logged_calories": 0,
        "burned_calories": 0,
        "history": {},
    }

    await message.answer(
        f"Профиль сохранён!\n"
        f"Норма воды: {water_goal} мл/день\n"
        f"Норма калорий: {calorie_goal} ккал/день"
    )

@dp.message(Command("profile"))
async def cmd_profile(message: Message, state: FSMContext):
    await state.clear()
    user_id = message.from_user.id
    profile = users.get(user_id)
    if not profile:
        await message.answer("Профиль не найден. Введите /set_profile.")
        return

    await message.answer(
        f"Ваш профиль:\n"
        f"Вес: {profile['weight']} кг\n"
        f"Рост: {profile['height']} см\n"
        f"Возраст: {profile['age']}\n"
        f"Пол: {profile['sex']}\n"
        f"Активность: {profile['activity']} мин/день\n"
        f"Город: {profile['city']}\n"
        f"Норма воды: {profile['water_goal']} мл\n"
        f"Норма калорий: {profile['calorie_goal']} ккал"
    )

# Реализация команды /log_water для записи объема выпитой воды с обновляющейся историей 
@dp.message(Command("log_water"))
async def cmd_log_water(message: Message, state: FSMContext):
    await state.clear()
    user_id = message.from_user.id
    profile = users.get(user_id)
    if not profile:
        await message.answer("Профиль не найден. Введите /set_profile.")
        return

    parts = message.text.split(maxsplit=1)
    if len(parts) < 2:
        await message.answer("Укажите количество выпитой в день воды в мл\n"
                            "Пример: /log_water 250")
        return

    try:
        amount = int(parts[1])
    except ValueError:
        await message.answer("Количество должно быть числом. Например: /log_water 250")
        return

    profile["logged_water"] += amount
    _update_history(profile, "water", amount)
    remaining = profile["water_goal"] - profile["logged_water"]

    await message.answer(
        f"Записано: {amount} мл.\n"
        f"Выпито всего: {profile['logged_water']} мл из {profile['water_goal']} мл.\n"
        f"Осталось: {remaining} мл."
    )

# Реализация команды /log_food с поиском продукта и граммовки
@dp.message(Command("log_food"))
async def cmd_log_food(message: Message, state: FSMContext):
    await state.clear()
    user_id = message.from_user.id
    profile = users.get(user_id)
    if not profile:
        await message.answer("Профиль не найден. Введите /set_profile.")
        return

    parts = message.text.split(maxsplit=1)
    if len(parts) < 2:
        await message.answer(
            "Укажите название продукта\n"
            "Пример: /log_food банан"
        )
        return

    product_name = parts[1]
    food = await get_food_info(product_name)
    if food is None:
        await message.answer("Не удалось найти продукт. Попробуйте другое название.")
        return

    name, calories_per_100g = food
    await state.update_data(food_name=name, food_calories=calories_per_100g)
    await message.answer(
        f"{name} - {calories_per_100g} ккал на 100 г.\n"
        "Сколько грамм вы съели?"
    )
    await state.set_state(ProfileForm.food_grams)

# Реализация команды /log_workout с выбором тренировки и записью потраченных минут за тренировкой 
@dp.message(Command("log_workout"))
async def cmd_log_workout(message: Message, state: FSMContext):
    await state.clear()
    user_id = message.from_user.id
    profile = users.get(user_id)
    if not profile:
        await message.answer("Профиль не найден. Введите /set_profile.")
        return

    parts = message.text.split(maxsplit=2)
    if len(parts) >= 3:
        workout_type = parts[1]
        try:
            minutes = int(parts[2])
        except ValueError:
            await message.answer("Время должно быть числом. Пример: /log_workout бег 30")
            return
        await _save_workout(message, profile, workout_type, minutes)
        return

    await message.answer(
        "Выберите тип тренировки:",
        reply_markup=workout_keyboard,
    )
    await state.set_state(ProfileForm.workout_type)

# Ввод граммов, расчет калорий, запись данных в профиль пользователя и историю
@dp.message(ProfileForm.food_grams)
async def process_food_grams(message: Message, state: FSMContext):
    try:
        grams = float(message.text)
    except ValueError:
        await message.answer("Пожалуйста, введите число (например, 150).")
        return

    data = await state.get_data()
    name = data.get("food_name")
    calories_per_100g = data.get("food_calories", 0)

    await state.clear()
    profile = users.get(message.from_user.id)
    if not profile:
        await message.answer("Профиль не найден. Введите /set_profile.")
        return

    calories = calories_per_100g * grams / 100
    profile["logged_calories"] += calories
    _update_history(profile, "calories", calories)

    await message.answer(
        f"Записано: {round(calories, 1)} ккал.\n"
        f"Всего потреблено: {round(profile['logged_calories'], 1)} ккал."
    )

# Предоставление возможности выбора тренировки через панель/клавиатуру
@dp.message(ProfileForm.workout_type)
async def process_workout_type(message: Message, state: FSMContext):
    workout_type = message.text.strip().lower()
    if workout_type not in WORKOUT_RATES:
        await message.answer(
            "Такой тренировки нет в списке. Выберите из кнопок ниже.",
            reply_markup=workout_keyboard,
        )
        return

    await state.update_data(workout_type=workout_type)
    await message.answer("Сколько минут длилась тренировка?")
    await state.set_state(ProfileForm.workout_minutes)

# Ввод минут, потраченных за тренировкой, и демонастрация соженных калорий 
@dp.message(ProfileForm.workout_minutes)
async def process_workout_minutes(message: Message, state: FSMContext):
    try:
        minutes = int(message.text)
    except ValueError:
        await message.answer("Введите число минут (например, 30).")
        return

    data = await state.get_data()
    workout_type = data.get("workout_type")
    await state.clear()

    profile = users.get(message.from_user.id)
    if not profile:
        await message.answer("Профиль не найден. Введите /set_profile.")
        return

    await _save_workout(message, profile, workout_type, minutes)

# Запись сожженных калорий и рекомендация по объему выпитой дополнительно воды (200 мл за каждые 30 мин)
async def _save_workout(message: Message, profile: dict, workout_type: str, minutes: int):
    rate = WORKOUT_RATES.get(workout_type.lower(), 7)
    burned = minutes * rate
    profile["burned_calories"] += burned
    _update_history(profile, "burned", burned)

    extra_water = (minutes // 30) * 200
    profile["logged_water"] += extra_water
    _update_history(profile, "water", extra_water)

    await message.answer(
        f"{workout_type.capitalize()} {minutes} мин - {burned} ккал.\n"
        f"Дополнительно: выпейте {extra_water} мл воды."
    )

# Реализация команды /check_progress с результатами по сожженных калорий и выпитой воды
@dp.message(Command("check_progress"))
async def cmd_check_progress(message: Message, state: FSMContext):
    await state.clear()
    user_id = message.from_user.id
    profile = users.get(user_id)
    if not profile:
        await message.answer("Профиль не найден. Введите /set_profile.")
        return

    water_logged = profile["logged_water"]
    water_goal = profile["water_goal"]
    water_left = water_goal - water_logged

    calories_logged = round(profile["logged_calories"], 1)
    calories_goal = profile["calorie_goal"]
    burned = profile["burned_calories"]
    balance = round(calories_goal - calories_logged + burned, 1)

    await message.answer(
        f"Прогресс:\n"
        f"Вода:\n"
        f"- Выпито: {water_logged} мл из {water_goal} мл.\n"
        f"- Осталось: {water_left} мл.\n\n"
        f"Калории:\n"
        f"- Потреблено: {calories_logged} ккал из {calories_goal} ккал.\n"
        f"- Сожжено: {burned} ккал.\n"
        f"- Баланс: {balance} ккал."
    )

# Реализация команды /graphs для построения графиков
@dp.message(Command("graphs"))
async def cmd_graphs(message: Message, state: FSMContext):
    await state.clear()
    user_id = message.from_user.id
    profile = users.get(user_id)
    if not profile:
        await message.answer("Профиль не найден. Введите /set_profile.")
        return

    history = profile.get("history", {})
    buf = _build_graphs(history, profile.get("water_goal", 0), profile.get("calorie_goal", 0))
    await message.answer_photo(
        BufferedInputFile(buf.getvalue(), filename="graphs.png")
    )

# Реализация команды /recommend с рекомендациями по тренировкам в случае перебора калорий
@dp.message(Command("recommend"))
async def cmd_recommend(message: Message, state: FSMContext):
    await state.clear()
    user_id = message.from_user.id
    profile = users.get(user_id)
    if not profile:
        await message.answer("Профиль не найден. Введите /set_profile.")
        return

    today = date.today().isoformat()
    today_calories = profile.get("history", {}).get(today, {}).get("calories", 0)
    calorie_goal = profile.get("calorie_goal", 0)
    over = today_calories - calorie_goal

    if over <= 0:
        await message.answer(
            f"Вы в пределах цели: потреблено {round(today_calories, 1)} ккал из {calorie_goal} ккал.\n"
            "Сжигать ничего не нужно."
        )
        return

    lines = [f"Чтобы сжечь {round(over, 1)} лишних ккал, можно:"]
    for name, rate in WORKOUT_RATES.items():
        minutes = ceil(over / rate)
        if minutes > 120:
            lines.append(f"- {name.capitalize()} - {minutes} мин (лучше комбинировать)")
        else:
            lines.append(f"- {name.capitalize()} - {minutes} мин")

    await message.answer("\n".join(lines))

async def main():
    print("Бот запущен!")

if __name__ == "__main__":
    asyncio.run(main())