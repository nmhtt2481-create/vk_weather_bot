"""WeatherService: input validation, air analysis and the async bridge over the blocking client."""

from __future__ import annotations

import asyncio
import json
import time
import unittest
from typing import Any

from keyboards.inline_keyboard import actions_keyboard
from OpenWeatherAPI import (
    AIR_POLLUTION_URL,
    FORECAST_URL,
    WEATHER_URL,
    AirQuality,
    ApiUnavailableError,
    CityNotFoundError,
    InvalidCoordinatesError,
    OpenWeatherAPI,
)
from services.weather_service import WHO_GUIDELINES, PlaceRef, PollutantExcess, WeatherService
from tests.fixtures import AIR_JSON, CURRENT_JSON, FakeResponse, FakeSession, forecast_json


def make_service(**routes: FakeResponse) -> WeatherService:
    base: dict[str, FakeResponse] = {
        WEATHER_URL: FakeResponse(200, CURRENT_JSON),
        FORECAST_URL: FakeResponse(200, forecast_json(8)),
        AIR_POLLUTION_URL: FakeResponse(200, AIR_JSON),
    }
    base.update(routes)
    return WeatherService(OpenWeatherAPI("key", session=FakeSession(base)))


def actions(keyboard: str | None) -> list[dict[str, Any]]:
    """Every button of a keyboard as a dict: ``{"type": "callback", "payload": {...}}`` or the link."""
    result = []
    for row in json.loads(keyboard or '{"buttons": []}')["buttons"]:
        for button in row:
            action = dict(button["action"])
            if "payload" in action:
                action["payload"] = json.loads(action["payload"])
            result.append(action)
    return result


def commands(keyboard: str | None) -> list[str]:
    """``cmd`` values of the callback buttons in a keyboard."""
    return [action["payload"]["cmd"] for action in actions(keyboard) if action["type"] == "callback"]


class NormalizeCityTests(unittest.TestCase):
    def test_trims_and_strips_punctuation(self):
        for raw, expected in (
            ("  Москва  ", "Москва"),
            ("Санкт-Петербург?", "Санкт-Петербург"),
            ("«Казань»", "Казань"),
            ("New   York", "New York"),
            ("Paris.", "Paris"),
            ("London!", "London"),
        ):
            with self.subTest(raw=raw):
                self.assertEqual(WeatherService.normalize_city(raw), expected)

    def test_rejects_empty_and_oversized_names(self):
        for raw in ("", "   ", "?!,.", "x" * 81):
            with self.subTest(raw=raw), self.assertRaises(CityNotFoundError):
                WeatherService.normalize_city(raw)

    def test_accepts_the_longest_reasonable_name(self):
        self.assertEqual(len(WeatherService.normalize_city("x" * 80)), 80)


class ParseCoordinatesTests(unittest.TestCase):
    def test_supported_formats(self):
        for raw in (
            "55.7558,37.6173",
            "55.7558, 37.6173",
            "55.7558 37.6173",
            "55,7558 37,6173",
            "  -33.8688;151.2093 ",
            "0 0",
        ):
            with self.subTest(raw=raw):
                lat, lon = WeatherService.parse_coordinates(raw)
                self.assertIsInstance(lat, float)
                self.assertIsInstance(lon, float)

        self.assertEqual(WeatherService.parse_coordinates("55.7558,37.6173"), (55.7558, 37.6173))
        self.assertEqual(WeatherService.parse_coordinates("55.7558 37.6173"), (55.7558, 37.6173))
        self.assertEqual(WeatherService.parse_coordinates("55,7558 37,6173"), (55.7558, 37.6173))
        self.assertEqual(WeatherService.parse_coordinates("-33.8688, 151.2093"), (-33.8688, 151.2093))

    def test_rejects_everything_else(self):
        for raw in (
            "",
            "Москва",
            "55",
            "55.7558, 37.6173, 10",
            "91 10",
            "10 -181",
            "nan inf",
            "55°45′N 37°37′E",
            "55.75.8 37.61.73",
        ):
            with self.subTest(raw=raw), self.assertRaises(InvalidCoordinatesError):
                WeatherService.parse_coordinates(raw)


class AnalyzeAirTests(unittest.TestCase):
    def test_no_data(self):
        self.assertIsNone(WeatherService.analyze_air(None))

    def test_excesses_are_sorted_worst_first(self):
        air = AirQuality(aqi=3, co=9000, no=1, no2=60, o3=40, so2=3, pm2_5=50, pm10=60, nh3=1)
        analysis = WeatherService.analyze_air(air)
        self.assertEqual(analysis.aqi, 3)
        self.assertEqual(analysis.level, "Moderate")
        self.assertEqual(
            analysis.excesses,
            (
                PollutantExcess("pm2_5", 50, WHO_GUIDELINES["pm2_5"]),
                PollutantExcess("no2", 60, WHO_GUIDELINES["no2"]),
                PollutantExcess("co", 9000, WHO_GUIDELINES["co"]),
                PollutantExcess("pm10", 60, WHO_GUIDELINES["pm10"]),
            ),
        )

    def test_clean_air_has_no_excesses(self):
        air = AirQuality(aqi=1, co=100, no=0, no2=5, o3=20, so2=1, pm2_5=3, pm10=5, nh3=0)
        self.assertEqual(WeatherService.analyze_air(air).excesses, ())


class PlaceRefTests(unittest.TestCase):
    def test_from_payload(self):
        self.assertEqual(PlaceRef.from_payload({"cmd": "x", "city": "Москва"}), PlaceRef(city="Москва"))
        self.assertEqual(PlaceRef.from_payload({"lat": 55.7558, "lon": 37.6173}), PlaceRef(lat=55.7558, lon=37.6173))
        self.assertIsNone(PlaceRef.from_payload({"cmd": "x"}))
        self.assertIsNone(PlaceRef.from_payload({"city": "   "}))
        self.assertIsNone(PlaceRef.from_payload({"lat": "55", "lon": "37"}), "strings are not accepted as numbers")
        self.assertIsNone(PlaceRef.from_payload(None))


class WeatherServiceTests(unittest.IsolatedAsyncioTestCase):
    async def test_current_by_city_returns_ready_answer(self):
        service = make_service()
        answer = await service.current_by_city("  москва? ")
        self.assertTrue(answer.text.startswith("🌤 Погода сейчас"))
        self.assertIn("🌍 Город: Москва 🇷🇺", answer.text, "the city is shown the way the user spelled it")
        self.assertEqual(commands(answer.keyboard), ["cb_forecast", "cb_extended"])
        self.assertIn(
            {"type": "callback", "label": "📅 Прогноз 5 дней", "payload": {"cmd": "cb_forecast", "city": "Москва"}},
            actions(answer.keyboard),
        )

    async def test_extended_answer(self):
        answer = await make_service().current_by_city("Москва", extended=True)
        self.assertIn("🌫 Воздух: Fair", answer.text)
        self.assertEqual(commands(answer.keyboard), ["cb_forecast"], "extended already includes the current weather")

    async def test_forecast_by_city(self):
        answer = await make_service().forecast_by_city("Москва")
        self.assertTrue(answer.text.startswith("📅 Прогноз на 5 дней"))
        self.assertEqual(commands(answer.keyboard), ["cb_extended", "cb_now"])

    async def test_answers_by_coordinates_offer_the_map(self):
        service = make_service()
        current = await service.current_by_coordinates(59.9389, 30.3154, label="СПб")
        self.assertIn("📍 Локация: СПб", current.text)
        self.assertEqual(commands(current.keyboard), ["cb_forecast", "cb_extended"])
        self.assertEqual(
            {
                (action["payload"]["lat"], action["payload"]["lon"])
                for action in actions(current.keyboard)
                if "payload" in action
            },
            {(59.9389, 30.3154)},
        )
        self.assertEqual(
            [action["link"] for action in actions(current.keyboard) if action["type"] == "open_link"],
            ["https://www.openstreetmap.org/?mlat=59.9389&mlon=30.3154#map=10/59.9389/30.3154"],
        )
        forecast = await service.forecast_by_coordinates(59.9389, 30.3154)
        self.assertTrue(forecast.text.startswith("📅 Прогноз"))

    async def test_reference_dispatch(self):
        service = make_service()
        by_city = await service.current(PlaceRef(city="Москва"))
        by_point = await service.current(PlaceRef(lat=1.5, lon=2.5), extended=True)
        self.assertIn("🌍 Город", by_city.text)
        self.assertIn("📍 Локация", by_point.text)
        with self.assertRaises(CityNotFoundError):
            await service.current(PlaceRef())

    async def test_invalid_input_never_reaches_the_api(self):
        service = make_service()
        with self.assertRaises(CityNotFoundError):
            await service.current_by_city("   ")
        with self.assertRaises(InvalidCoordinatesError):
            await service.current_by_coordinates(91, 0)

    async def test_api_errors_pass_through(self):
        service = make_service(**{WEATHER_URL: FakeResponse(503, {"message": "down"})})
        with self.assertRaises(ApiUnavailableError):
            await service.current_by_city("Москва")

    async def test_blocking_client_does_not_block_the_event_loop(self):
        class SlowAPI(OpenWeatherAPI):
            def get_weather_by_city(self, city: str, *, extended: bool = False) -> Any:
                time.sleep(0.3)
                return super().get_weather_by_city(city, extended=extended)

        service = WeatherService(SlowAPI("key", session=FakeSession({WEATHER_URL: FakeResponse(200, CURRENT_JSON)})))
        ticks = 0

        async def ticker() -> None:
            nonlocal ticks
            for _ in range(20):
                await asyncio.sleep(0.01)
                ticks += 1

        ticker_task = asyncio.create_task(ticker())
        await service.current_by_city("Москва")
        await ticker_task
        self.assertGreaterEqual(ticks, 20, "the loop kept running while the HTTP client was busy")


class KeyboardTests(unittest.TestCase):
    def test_too_long_city_leaves_no_buttons(self):
        self.assertIsNone(actions_keyboard(city="я" * 130))

    def test_place_is_required(self):
        self.assertIsNone(actions_keyboard())
        self.assertIsNone(actions_keyboard(lat=1.0))

    def test_skip_hides_buttons(self):
        keyboard = actions_keyboard(city="Москва", skip={"cb_forecast", "cb_extended"})
        self.assertEqual(commands(keyboard), ["cb_now"])


__all__ = [
    "AnalyzeAirTests",
    "KeyboardTests",
    "NormalizeCityTests",
    "ParseCoordinatesTests",
    "PlaceRefTests",
    "WeatherServiceTests",
]
