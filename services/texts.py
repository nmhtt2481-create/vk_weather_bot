"""Every user-facing string of the bot, grouped by language.

To add a language, copy the ``"ru"`` dictionary under a new key and translate it —
nothing else has to change. ``OPENWEATHER_LANG`` in ``.env`` selects the language.
"""

from __future__ import annotations

from typing import Any

DEFAULT_LANG = "ru"

LOCALES: dict[str, dict[str, str]] = {
    "ru": {
        # ── screens ──
        "main_menu": (
            "👋 Привет! Я погодный бот.\n"
            "──────────────────────\n"
            "🌤 Погода сейчас — в любом городе мира\n"
            "📅 Прогноз 5 дней — с шагом 3 часа\n"
            "📍 Геолокация — погода там, где вы находитесь\n"
            "🌫 Расширенный режим — рассвет, закат и качество воздуха\n"
            "ℹ️ Помощь — как со мной работать\n"
            "──────────────────────\n"
            "Выберите действие 👇"
        ),
        "enter_city_now": (
            "🌤 Погода сейчас\n\n🏙 Напишите название города:\n\nНапример: Москва, Санкт-Петербург, London"
        ),
        "enter_city_forecast": (
            "📅 Прогноз на 5 дней\n\n🏙 Напишите название города:\n\nНапример: Москва, Казань, Berlin"
        ),
        "enter_city_extended": (
            "🌫 Расширенный режим\n"
            "\n"
            "🏙 Напишите название города:\n"
            "\n"
            "Покажу не только погоду, но и рассвет с закатом, качество воздуха (AQI)\n"
            "и анализ загрязнителей.\n"
            "\n"
            "Например: Москва"
        ),
        "enter_geo": (
            "📍 Геолокация\n"
            "\n"
            "Отправьте геопозицию — покажу погоду в этой точке.\n"
            "──────────────────────\n"
            "📱 Телефон: нажмите кнопку с геометкой 📍 под сообщением\n"
            "или прикрепите геопозицию через скрепку 📎\n"
            "💻 Компьютер: скрепка 📎 → «Местоположение»\n"
            "⌨️ Или напишите координаты текстом:\n"
            "\n"
            "55.7558, 37.6173"
        ),
        "help": (
            "ℹ️ Помощь\n"
            "──────────────────────\n"
            "Я показываю погоду по данным OpenWeatherMap.\n"
            "\n"
            "🌤 Погода сейчас\n"
            "Температура, ощущается как, влажность, ветер, облачность и давление.\n"
            "\n"
            "📅 Прогноз 5 дней\n"
            "По 3 часа: температура, осадки, ветер и влажность на каждый день.\n"
            "\n"
            "📍 Геолокация\n"
            "Погода там, где вы находитесь: пришлите геопозицию или координаты.\n"
            "\n"
            "🌫 Расширенный режим\n"
            "Всё из «Погоды сейчас» плюс рассвет и закат, качество воздуха (AQI),\n"
            "загрязнители и совет по прогулкам.\n"
            "──────────────────────\n"
            "⌨️ Можно писать текстом:\n"
            "«погода», «прогноз», «геолокация», «расширенный режим»,\n"
            "«помощь», «назад», «меню»\n"
            "──────────────────────\n"
            "🌍 Города принимаю по-русски и по-английски: Москва, Moscow, Paris.\n"
            "📍 Координаты — в формате: 55.7558, 37.6173"
        ),
        # ── input problems ──
        "not_understood": (
            "🤔 Не понял вас. Выберите действие в меню 👇\n\nℹ️ Напишите «помощь», чтобы узнать, что я умею."
        ),
        "city_text_only": "⚠️ Название города нужно написать текстом 🙂\n\nНапример: Москва",
        "geo_needed": (
            "⚠️ Мне нужна геопозиция 📍 или координаты текстом.\n"
            "\n"
            "📱 Прикрепите геопозицию через скрепку 📎 → «Местоположение»\n"
            "⌨️ Или напишите: 55.7558, 37.6173"
        ),
        "city_not_found": (
            "🔍 Город «{city}» не найден.\n"
            "\n"
            "Проверьте написание или попробуйте английский вариант —\n"
            "например, Moscow вместо Москвы.\n"
            "\n"
            "🗺 Или напишите координаты: 55.7558, 37.6173"
        ),
        "invalid_coordinates": (
            "⚠️ Не понял координаты.\n"
            "\n"
            "⌨️ Напишите их в одном из форматов:\n"
            "55.7558, 37.6173\n"
            "55.7558 37.6173\n"
            "\n"
            "Сначала широта (от −90 до 90), затем долгота (от −180 до 180)."
        ),
        "geo_unreadable": (
            "📍 Не удалось прочитать геопозицию.\n"
            "\n"
            "Отправьте её ещё раз или напишите координаты текстом: 55.7558, 37.6173"
        ),
        # ── backend problems ──
        "api_unavailable": ("⛔ Сервис погоды сейчас недоступен.\n\nПопробуйте через пару минут 🙏"),
        "unexpected_error": "😱 Что-то пошло не так.\n\nПопробуйте ещё раз или вернитесь в меню: 🏠",
        # ── report titles and blocks ──
        "weather_now_title": "🌤 Погода сейчас",
        "extended_title": "🌫 Расширенный режим",
        "forecast_title": "📅 Прогноз на 5 дней",
        "place_line": "🌍 Город: {place}",
        "point_line": "📍 Локация: {place}",
        "coordinates_line": "🧭 Координаты: {lat}, {lon}",
        "your_location": "Ваша геопозиция",
        "condition_line": "{emoji} {description}",
        "temperature_line": "🌡 Температура: {temp} (ощущается {feels})",
        "humidity_line": "💧 Влажность: {value}%",
        "wind_line": "💨 Ветер: {speed} м/с ({word})",
        "gust_suffix": ", порывы до {gust} м/с",
        "cloudiness_line": "☁️ Облачность: {value}%",
        "pressure_line": "⚖️ Давление: {value} мм рт. ст.",
        "visibility_line": "👁 Видимость: {value} км",
        "observed_line": "🕐 Данные на {time} (местное время)",
        "sunrise_line": "🌅 Рассвет: {time}",
        "sunset_line": "🌇 Закат: {time}",
        "air_line": "🌫 Воздух: {level} — AQI {aqi} ({verdict})",
        "air_unavailable": "🌫 Воздух: данные недоступны",
        "excess_line": "📊 {details}",
        "excess_item": "{name} {degree} ({value} при норме {limit})",
        "excess_slight": "слегка повышен",
        "excess_high": "повышен",
        "excess_extreme": "сильно превышен",
        "advice_1": "💬 Качество воздуха хорошее — гуляйте, занимайтесь спортом и проветривайте без ограничений.",
        "advice_2": (
            "💬 Качество воздуха хорошее, но чувствительным группам стоит сократить длительные прогулки у дорог."
        ),
        "advice_3": (
            "💬 Воздух умеренно загрязнён. Людям с астмой, аллергией и заболеваниями сердца\n"
            "стоит сократить время на улице, особенно рядом с дорогами."
        ),
        "advice_4": "💬 Воздух загрязнён. Сократите прогулки, закрывайте окна и включайте очиститель воздуха.",
        "advice_5": "💬 Воздух очень загрязнён. По возможности оставайтесь дома и избегайте нагрузок на улице.",
        "advice_6": "💬 Экстремальное загрязнение воздуха. Оставайтесь в помещении, при выходе надевайте маску.",
        "pollutants_line": "🧮 Загрязнители (мкг/м³): {values}",
        "pollutant_pm2_5": "PM2.5",
        "pollutant_pm10": "PM10",
        "pollutant_no2": "NO₂",
        "pollutant_o3": "O₃",
        "pollutant_so2": "SO₂",
        "pollutant_co": "CO",
        "pollutant_nh3": "NH₃",
        "aqi_1": "хорошее",
        "aqi_2": "приемлемое",
        "aqi_3": "умеренное",
        "aqi_4": "плохое",
        "aqi_5": "очень плохое",
        "aqi_6": "крайне плохое",
        "aqi_unknown": "неизвестное",
        # ── hints under a report ──
        "current_hint": "💬 Введите другой город или нажмите 🏠 Главное меню",
        "extended_hint": "💬 Введите другой город — сделаю такой же подробный отчёт",
        "geo_hint": "💬 Введите город текстом или отправьте новую геопозицию",
        "forecast_hint": "💬 Введите другой город — покажу прогноз и в нём",
        # ── forecast ──
        "day_line": "🗓 {day}",
        "day_condition_line": "{emoji} {description} · осадки {chance}%",
        "day_range_line": "🌡 {low}…{high} · 💨 {wind} м/с · 💧 {humidity}%",
        "next_hours_title": "🕒 Ближайшие 12 часов",
        "hour_item": "{time} {emoji} {temp}{chance}",
        "hour_chance": " ☔{chance}%",
        "today": "Сегодня",
        "tomorrow": "Завтра",
        "weekday_0": "Понедельник",
        "weekday_1": "Вторник",
        "weekday_2": "Среда",
        "weekday_3": "Четверг",
        "weekday_4": "Пятница",
        "weekday_5": "Суббота",
        "weekday_6": "Воскресенье",
        "month_1": "января",
        "month_2": "февраля",
        "month_3": "марта",
        "month_4": "апреля",
        "month_5": "мая",
        "month_6": "июня",
        "month_7": "июля",
        "month_8": "августа",
        "month_9": "сентября",
        "month_10": "октября",
        "month_11": "ноября",
        "month_12": "декабря",
        # ── wind ──
        "wind_calm": "штиль",
        "wind_light": "лёгкий",
        "wind_moderate": "умеренный",
        "wind_strong": "сильный",
        "wind_very_strong": "очень сильный",
        "wind_storm": "штормовой",
        "dir_0": "С",
        "dir_1": "СВ",
        "dir_2": "В",
        "dir_3": "ЮВ",
        "dir_4": "Ю",
        "dir_5": "ЮЗ",
        "dir_6": "З",
        "dir_7": "СЗ",
    },
}


class Texts:
    """Locale dictionary lookup: ``Texts().get("city_not_found", city="Москва")``."""

    def __init__(self, lang: str = DEFAULT_LANG) -> None:
        self.lang = lang if lang in LOCALES else DEFAULT_LANG

    def get(self, key: str, **kwargs: Any) -> str:
        text = LOCALES[self.lang][key]
        return text.format(**kwargs) if kwargs else text


_default = Texts()


def configure_texts(lang: str) -> None:
    """Selects the language used by the module-level :func:`t`."""
    global _default
    _default = Texts(lang)


def t(key: str, **kwargs: Any) -> str:
    return _default.get(key, **kwargs)


__all__ = ("DEFAULT_LANG", "LOCALES", "Texts", "configure_texts", "t")
