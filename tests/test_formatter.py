"""WeatherFormatter: how reports look, and that every text key is usable."""

from __future__ import annotations

import string
import unittest
from dataclasses import replace
from unittest.mock import patch

from OpenWeatherAPI import AIR_POLLUTION_URL, FORECAST_URL, WEATHER_URL, OpenWeatherAPI, WeatherCondition
from services.formatter import WeatherFormatter, degrees, temperature
from services.texts import LOCALES, configure_texts, t
from services.weather_service import WeatherService
from tests.fixtures import AIR_JSON, CURRENT_JSON, FORECAST_START, FakeResponse, FakeSession, forecast_json

configure_texts("ru")
DIVIDER = "─" * 22


def api_with_forecast(current: dict | None = None, slots: int = 40) -> OpenWeatherAPI:
    return OpenWeatherAPI(
        "key",
        session=FakeSession(
            {
                WEATHER_URL: FakeResponse(200, current or CURRENT_JSON),
                AIR_POLLUTION_URL: FakeResponse(200, AIR_JSON),
                FORECAST_URL: FakeResponse(200, forecast_json(slots)),
            }
        ),
    )


class CurrentReportTests(unittest.TestCase):
    def setUp(self) -> None:
        self.api = api_with_forecast()
        self.formatter = WeatherFormatter()

    def test_layout(self):
        report = self.formatter.current(self.api.get_weather_by_city("Москва"))
        self.assertEqual(
            report.split("\n"),
            [
                "🌤 Погода сейчас",
                "🌍 Город: Moscow 🇷🇺",
                DIVIDER,
                "🌤 Переменная облачность",
                "🌡 Температура: +21°C (ощущается +20°C)",
                "💧 Влажность: 64%",
                "💨 Ветер: 3 м/с (лёгкий), СЗ, порывы до 5.6 м/с",
                "☁️ Облачность: 40%",
                "⚖️ Давление: 759 мм рт. ст.",
                "👁 Видимость: 10 км",
                "🕐 Данные на 01:13 (местное время)",
                DIVIDER,
                "💬 Введите другой город или нажмите 🏠 Главное меню",
            ],
        )

    def test_extended_layout_follows_the_specification_example(self):
        weather = self.api.get_weather_by_city("Москва", extended=True)
        report = self.formatter.current(weather, analysis=WeatherService.analyze_air(weather.air), extended=True)
        self.assertEqual(
            report.split("\n"),
            [
                "🌫 Расширенный режим",
                "🌍 Город: Moscow 🇷🇺",
                DIVIDER,
                "🌤 Переменная облачность",
                "🌡 Температура: +21°C (ощущается +20°C)",
                "💧 Влажность: 64%",
                "💨 Ветер: 3 м/с (лёгкий), СЗ, порывы до 5.6 м/с",
                "☁️ Облачность: 40%",
                "⚖️ Давление: 759 мм рт. ст.",
                "👁 Видимость: 10 км",
                "🕐 Данные на 01:13 (местное время)",
                DIVIDER,
                "🌅 Рассвет: 08:00",
                "🌇 Закат: 15:30",
                "🌫 Воздух: Fair — AQI 2 (приемлемое)",
                "📊 PM2.5 слегка повышен (18.4 при норме 15)",
                "💬 Качество воздуха хорошее, но чувствительным группам стоит сократить длительные прогулки у дорог.",
                "🧮 Загрязнители (мкг/м³): PM2.5 18.4 · PM10 31.9 · NO₂ 12.3 · O₃ 48.2 · SO₂ 4.1 · CO 210.1 · NH₃ 1.2",
                DIVIDER,
                "💬 Введите другой город — сделаю такой же подробный отчёт",
            ],
        )

    def test_extended_report_without_air_data_still_renders(self):
        weather = self.api.get_weather_by_city("Москва")
        report = self.formatter.current(weather, analysis=None, extended=True)
        self.assertIn("🌅 Рассвет: 08:00", report)
        self.assertIn("🌫 Воздух: данные недоступны", report)
        self.assertNotIn("💬 Качество воздуха", report)

    def test_point_report_shows_label_and_requested_coordinates(self):
        weather = self.api.get_weather_by_coordinates(59.9389, 30.3154, label="Санкт-Петербург")
        report = self.formatter.current(weather, by_point=True)
        self.assertIn("📍 Локация: Санкт-Петербург", report)
        self.assertIn("🧭 Координаты: 59.9389, 30.3154", report)
        self.assertIn("💬 Введите город текстом или отправьте новую геопозицию", report)
        self.assertNotIn("🌍 Город", report)

    def test_point_report_falls_back_to_the_nearest_name_then_to_a_generic_title(self):
        named = self.formatter.current(self.api.get_weather_by_coordinates(5, 5), by_point=True)
        self.assertIn("📍 Локация: Moscow", named)

        nameless = api_with_forecast(current={**CURRENT_JSON, "name": ""})
        report = WeatherFormatter().current(nameless.get_weather_by_coordinates(5, 5), by_point=True)
        self.assertIn("📍 Локация: Ваша геопозиция", report)

    def test_unknown_air_quality_index_does_not_crash(self):
        weather = self.api.get_weather_by_city("Москва", extended=True)
        broken = replace(weather, air=replace(weather.air, aqi=9))
        report = self.formatter.current(broken, analysis=WeatherService.analyze_air(broken.air), extended=True)
        self.assertIn("🌫 Воздух: — — AQI 9 (неизвестное)", report)
        self.assertIn(t("advice_3"), report)


class ForecastReportTests(unittest.TestCase):
    def setUp(self) -> None:
        self.formatter = WeatherFormatter()
        self.forecast = api_with_forecast().get_forecast_by_city("Москва")

    def test_five_days_with_today_and_tomorrow_labels(self):
        # 01:00 local time on the forecast's first day
        with patch("services.formatter.time.time", return_value=FORECAST_START - 2 * 3600):
            report = self.formatter.forecast(self.forecast)
        lines = report.split("\n")

        self.assertEqual(lines[:3], ["📅 Прогноз на 5 дней", "🌍 Город: Moscow 🇷🇺", DIVIDER])
        self.assertEqual(lines[3:6], ["🗓 Сегодня", "🌦 Небольшой дождь · осадки 80%", "🌡 +2°…+8° · 💨 6 м/с · 💧 73%"])
        self.assertEqual(lines[7:10], ["🗓 Завтра", "☀️ Ясно · осадки 10%", "🌡 +2°…+9° · 💨 6 м/с · 💧 80%"])
        self.assertEqual(lines[11], "🗓 Пятница, 17 ноября")
        self.assertEqual(sum(line.startswith("🗓") for line in lines), 5)
        self.assertEqual(lines[-4], "🕒 Ближайшие 12 часов")
        self.assertEqual(lines[-3], "03:00 🌦 +2° ☔80% · 06:00 🌦 +3° ☔80% · 09:00 🌦 +4° ☔80% · 12:00 🌦 +5° ☔80%")

    def test_weekday_titles_when_the_forecast_is_old(self):
        report = self.formatter.forecast(self.forecast)
        self.assertIn("🗓 Среда, 15 ноября", report)
        self.assertNotIn("Сегодня", report)

    def test_short_forecast_renders_what_it_has(self):
        report = self.formatter.forecast(api_with_forecast(slots=2).get_forecast_by_city("Москва"))
        self.assertEqual(sum(line.startswith("🗓") for line in report.split("\n")), 1)
        self.assertIn("03:00 🌦 +2° ☔80% · 06:00 🌦 +3° ☔80%", report)


class NumberFormattingTests(unittest.TestCase):
    def test_temperatures(self):
        self.assertEqual([temperature(value) for value in (21.4, -3.2, -0.2, 0.4)], ["+21°C", "-3°C", "0°C", "0°C"])
        self.assertEqual([degrees(value) for value in (21.4, -3.2, -0.5, -0.7, 0)], ["+21°", "-3°", "0°", "-1°", "0°"])


class EmojiTests(unittest.TestCase):
    def test_icon_codes_and_id_fallbacks(self):
        emoji = WeatherFormatter.emoji
        self.assertEqual(emoji(WeatherCondition(800, "", "01n")), "🌙")
        self.assertEqual(emoji(WeatherCondition(800, "", "01d")), "☀️")
        self.assertEqual(emoji(WeatherCondition(600, "", "")), "🌨", "no icon → by condition id")
        self.assertEqual(emoji(WeatherCondition(0, "", "")), "🌡", "nothing to go by")


class TextsTests(unittest.TestCase):
    def test_every_key_exists_in_every_language_and_formats(self):
        reference = set(LOCALES["ru"])
        for lang, table in LOCALES.items():
            self.assertEqual(set(table), reference, f"locale {lang} has a different key set")
            for key, template in table.items():
                fields = [field for _, field, _, _ in string.Formatter().parse(template) if field]
                with self.subTest(lang=lang, key=key):
                    template.format(**{field: "x" for field in fields})

    def test_placeholder_is_filled(self):
        self.assertEqual(t("place_line", place="Москва"), "🌍 Город: Москва")

    def test_unknown_language_falls_back_to_the_default(self):
        configure_texts("xx")
        self.assertEqual(t("today"), "Сегодня")
        configure_texts("ru")


__all__ = ["CurrentReportTests", "EmojiTests", "ForecastReportTests", "NumberFormattingTests", "TextsTests"]
