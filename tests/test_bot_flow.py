"""End-to-end scenarios: raw Long Poll events go through the real vkbottle dispatcher,
rules, FSM and middleware; only the VK and OpenWeather sides are faked."""

from __future__ import annotations

import unittest
from typing import ClassVar

from handlers import LABELERS
from keyboards.main_keyboard import Btn, Cmd
from OpenWeatherAPI import AIR_POLLUTION_URL, FORECAST_URL, GEOCODING_URL, WEATHER_URL, ApiUnavailableError
from services.state_manager import BotState
from tests.fixtures import GEO_ATTACHMENT, GROUP_ID, PEER_ID, FakeResponse, callback_event, http_error, message_event
from tests.support import build_bot, buttons, default_routes, feed, keyboard_of

_COMMAND = {
    Btn.NOW: Cmd.NOW,
    Btn.FORECAST: Cmd.FORECAST,
    Btn.GEO: Cmd.GEO,
    Btn.EXTENDED: Cmd.EXTENDED,
    Btn.BACK: Cmd.BACK,
    Btn.HOME: Cmd.HOME,
}

PHOTO_ATTACHMENT = {
    "type": "photo",
    "photo": {
        "id": 456,
        "album_id": -27,
        "owner_id": PEER_ID,
        "user_id": PEER_ID,
        "photo_75": "https://x/75",
        "photo_130": "https://x/130",
        "photo_604": "https://x/604",
        "photo_807": "https://x/807",
        "photo_1280": "https://x/1280",
        "width": 600,
        "height": 400,
        "text": "",
        "date": 1_700_000_000,
        "post_id": 1,
        "access_key": "key",
    },
}


class BotFlowBase(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.app, self.vk, self.session = build_bot()

    async def send(self, text: str = "", **kwargs: object) -> None:
        await feed(self.app, message_event(text, **kwargs))

    async def press(self, button: Btn) -> None:
        await self.send(button, payload={"cmd": _COMMAND[button]})

    def last(self) -> dict:
        return self.vk.sent_messages()[-1]

    def last_buttons(self) -> list[tuple[str, object]]:
        return buttons(keyboard_of(self.last()))

    async def state(self) -> BotState | None:
        return await self.app.states.current(PEER_ID)

    def weather_requests(self) -> list[dict]:
        return [params for url, params in self.session.calls if url == WEATHER_URL]


class MainMenuTests(BotFlowBase):
    async def test_vk_start_button_shows_the_main_menu(self):
        await self.send("Start", payload={"command": "start"})

        self.assertEqual(await self.state(), BotState.MAIN_MENU)
        self.assertIn("Выберите действие 👇", self.last()["message"])
        self.assertEqual(
            [label for label, _ in self.last_buttons()], [Btn.NOW, Btn.FORECAST, Btn.GEO, Btn.EXTENDED, Btn.HELP]
        )

    async def test_typed_menu_words(self):
        await self.send("/start")
        self.assertEqual(await self.state(), BotState.MAIN_MENU)

        await self.send("ПОМОЩЬ")
        self.assertTrue(self.last()["message"].startswith("ℹ️ Помощь"))
        self.assertIn(("🌐 OpenWeatherMap", "https://openweathermap.org/"), self.last_buttons())

        await self.send("назад")
        self.assertIn("Выберите действие 👇", self.last()["message"])

    async def test_unknown_text_in_the_main_menu(self):
        await self.send("Привет, как дела?")
        self.assertIn("Не понял вас", self.last()["message"])
        self.assertEqual(self.last_buttons()[0][0], Btn.NOW, "the main keyboard is offered again")
        self.assertEqual(self.session.calls, [])

    async def test_messages_from_communities_are_ignored(self):
        await self.send("Москва", from_id=-GROUP_ID)
        self.assertEqual(self.vk.sent_messages(), [])


class WeatherNowTests(BotFlowBase):
    async def test_weather_now(self):
        await self.press(Btn.NOW)
        self.assertEqual(await self.state(), BotState.WAITING_CITY)
        self.assertIn("Напишите название города", self.last()["message"])
        self.assertEqual([label for label, _ in self.last_buttons()], [Btn.BACK, Btn.HOME])

        await self.send("  москва?! ")
        report = self.last()["message"]
        self.assertIn("🌍 Город: Москва 🇷🇺", report, "shown the way the user typed it, cleanly")
        self.assertIn("🌡 Температура: +21°C (ощущается +20°C)", report)
        self.assertIn("💧 Влажность: 64%", report)
        self.assertIn("💨 Ветер: 3 м/с", report)
        self.assertEqual(
            self.last_buttons()[:2],
            [
                (Btn.FORECAST, {"cmd": "cb_forecast", "city": "Москва"}),
                (Btn.EXTENDED, {"cmd": "cb_extended", "city": "Москва"}),
            ],
        )
        self.assertEqual(
            await self.state(), BotState.WAITING_CITY, "the state stays, so another city can simply be typed"
        )
        self.assertEqual(self.weather_requests()[0]["q"], "москва")

    async def test_menu_buttons_are_never_mistaken_for_a_city(self):
        await self.press(Btn.NOW)
        await self.press(Btn.FORECAST)

        self.assertEqual(await self.state(), BotState.WAITING_FORECAST_CITY)
        self.assertIn("Прогноз на 5 дней", self.last()["message"])
        self.assertEqual(self.session.calls, [], "the button text did not reach the weather API")

    async def test_menu_word_in_a_state_is_not_a_city(self):
        await self.press(Btn.NOW)
        await self.send("меню")
        self.assertEqual(await self.state(), BotState.MAIN_MENU)
        self.assertEqual(self.session.calls, [])

    async def test_non_text_message_while_a_city_is_expected(self):
        await self.press(Btn.NOW)
        await self.send("", attachments=[PHOTO_ATTACHMENT])
        self.assertIn("Название города нужно написать текстом", self.last()["message"])
        self.assertEqual(await self.state(), BotState.WAITING_CITY)


class ForecastTests(BotFlowBase):
    async def test_forecast(self):
        await self.press(Btn.FORECAST)
        await self.send("Москва")

        report = self.last()["message"]
        self.assertTrue(report.startswith("📅 Прогноз на 5 дней"))
        self.assertIn("🌍 Город: Москва 🇷🇺", report)
        self.assertIn("🕒 Ближайшие 12 часов", report)
        self.assertNotIn("cb_forecast", self.last()["keyboard"], "a forecast does not offer itself")
        self.assertEqual(await self.state(), BotState.WAITING_FORECAST_CITY)

        await self.press(Btn.BACK)
        self.assertEqual(await self.state(), BotState.MAIN_MENU)


class ExtendedModeTests(BotFlowBase):
    async def test_extended_mode(self):
        await self.press(Btn.EXTENDED)
        self.assertEqual(await self.state(), BotState.WAITING_EXTENDED)

        await self.send("Москва")
        report = self.last()["message"]
        for line in (
            "🌫 Расширенный режим",
            "🌅 Рассвет: 08:00",
            "🌇 Закат: 15:30",
            "🌫 Воздух: Fair — AQI 2 (приемлемое)",
            "📊 PM2.5 слегка повышен (18.4 при норме 15)",
            "💬 Качество воздуха хорошее, но чувствительным группам стоит сократить длительные прогулки у дорог.",
        ):
            self.assertIn(line, report)
        self.assertIn(AIR_POLLUTION_URL, [url for url, _ in self.session.calls])

    async def test_extended_mode_stays_extended_on_a_location(self):
        await self.press(Btn.EXTENDED)
        await self.send("", geo=GEO_ATTACHMENT)
        self.assertIn("🌫 Воздух: Fair", self.last()["message"])
        self.assertEqual(await self.state(), BotState.WAITING_EXTENDED)


class GeoTests(BotFlowBase):
    async def test_geo_flow_with_a_location_attachment(self):
        await self.press(Btn.GEO)
        self.assertEqual(await self.state(), BotState.WAITING_GEO)
        self.assertIn("55.7558, 37.6173", self.last()["message"], "the typed-coordinates fallback is explained")
        self.assertEqual([label for label, _ in self.last_buttons()], ["location", Btn.BACK, Btn.HOME])

        await self.send("", geo=GEO_ATTACHMENT)
        report = self.last()["message"]
        self.assertIn("📍 Локация: Санкт-Петербург", report)
        self.assertIn("🧭 Координаты: 59.9389, 30.3154", report)
        self.assertIn("🌤 Погода сейчас", report)
        self.assertEqual((self.weather_requests()[0]["lat"], self.weather_requests()[0]["lon"]), (59.9389, 30.3154))
        self.assertEqual(await self.state(), BotState.WAITING_CITY, "a city typed next continues the scenario")

    async def test_location_sent_from_the_main_menu(self):
        await self.send("", geo=GEO_ATTACHMENT)
        self.assertIn("📍 Локация: Санкт-Петербург", self.last()["message"])
        self.assertEqual(await self.state(), BotState.WAITING_CITY)

    async def test_unreadable_location_is_reported(self):
        await self.send("", geo={"type": "point"})
        self.assertIn("Не удалось прочитать геопозицию", self.last()["message"])

    async def test_typed_coordinates_in_every_supported_format(self):
        await self.press(Btn.GEO)
        for typed in ("55.7558,37.6173", "55.7558 37.6173", "55,7558 37,6173"):
            await self.send(typed)
            self.assertIn("🧭 Координаты: 55.7558, 37.6173", self.last()["message"], typed)
            await self.press(Btn.GEO)  # back to the geo prompt for the next format

    async def test_invalid_typed_coordinates(self):
        await self.press(Btn.GEO)
        await self.send("привет")
        self.assertIn("⚠️ Не понял координаты", self.last()["message"])
        self.assertEqual(await self.state(), BotState.WAITING_GEO)
        self.assertEqual(self.session.calls, [])

    async def test_back_from_the_geo_screen(self):
        await self.press(Btn.GEO)
        await self.press(Btn.BACK)
        self.assertEqual(await self.state(), BotState.MAIN_MENU)


class InlineButtonTests(BotFlowBase):
    async def test_inline_forecast_button(self):
        await feed(self.app, callback_event({"cmd": "cb_forecast", "city": "Москва"}))

        self.assertEqual(self.vk.outbox[0][0], "event_answer", "the pressed button is answered first")
        self.assertTrue(self.vk.sent_messages()[-1]["message"].startswith("📅 Прогноз на 5 дней"))
        self.assertEqual(await self.state(), BotState.WAITING_FORECAST_CITY)

    async def test_inline_extended_button_for_a_point(self):
        await feed(self.app, callback_event({"cmd": "cb_extended", "lat": 59.9389, "lon": 30.3154}))
        report = self.vk.sent_messages()[-1]["message"]
        self.assertIn("🌫 Расширенный режим", report)
        self.assertIn("🧭 Координаты: 59.9389, 30.3154", report)

    async def test_inline_button_without_a_place_asks_for_the_city(self):
        await feed(self.app, callback_event({"cmd": "cb_forecast"}))
        self.assertIn("Напишите название города", self.vk.sent_messages()[-1]["message"])
        self.assertEqual(await self.state(), BotState.WAITING_FORECAST_CITY)


class MiddlewareTests(BotFlowBase):
    async def test_typing_status_is_requested(self):
        await self.press(Btn.NOW)
        activities = [params for kind, params in self.vk.outbox if kind == "activity"]
        self.assertEqual([(params["type"], params["peer_id"]) for params in activities], [("typing", PEER_ID)])

    async def test_request_log_names_the_handler_and_hides_coordinates(self):
        with self.assertLogs("vk_weather_bot.activity", level="INFO") as logs:
            await self.press(Btn.NOW)
        output = "".join(logs.output)
        self.assertIn(f"← peer={PEER_ID} user={PEER_ID} state=- '🌤 Погода сейчас'", output)
        self.assertIn("current_button", output, "the handler that answered is logged")

        with self.assertLogs("vk_weather_bot.activity", level="INFO") as logs:
            await self.send("", geo=GEO_ATTACHMENT)
        output = "".join(logs.output)
        self.assertIn("[geo]", output)
        self.assertNotIn("59.9389", output, "coordinates never reach the log")


class ErrorHandlingTests(BotFlowBase):
    UNKNOWN_CITY_ROUTES: ClassVar[dict[str, FakeResponse]] = {
        WEATHER_URL: http_error(404, "city not found"),
        FORECAST_URL: http_error(404, "city not found"),
        GEOCODING_URL: FakeResponse(200, []),
    }

    async def test_city_not_found(self):
        self.app, self.vk, self.session = build_bot(routes=default_routes(**self.UNKNOWN_CITY_ROUTES))
        await self.press(Btn.NOW)
        await self.send("Бла-бла-сити")
        self.assertIn("🔍 Город «Бла-бла-сити» не найден", self.last()["message"])
        self.assertEqual(await self.state(), BotState.WAITING_CITY)

    async def test_api_unavailable(self):
        self.app, self.vk, self.session = build_bot(
            routes=default_routes(**{WEATHER_URL: http_error(503, "Service unavailable")})
        )
        await self.press(Btn.NOW)
        with self.assertLogs("vk_weather_bot", level="ERROR"):
            await self.send("Москва")
        self.assertIn("⛔ Сервис погоды сейчас недоступен", self.last()["message"])

    async def test_unexpected_error_is_reported_to_the_user(self):
        await self.press(Btn.NOW)

        def explode(city: str, **_: object) -> None:
            raise RuntimeError("boom")

        self.app.openweather.get_weather_by_city = explode  # type: ignore[method-assign]
        with self.assertLogs("vk_weather_bot", level="ERROR") as logs:
            await self.send("Москва")
        self.assertIn("Что-то пошло не так", self.last()["message"])
        self.assertIn("boom", "".join(logs.output))

    async def test_a_failing_request_is_answered_exactly_once(self):
        # The dispatcher keeps checking the following handlers after one of them raised;
        # a state must therefore own a single handler, or the user would get two replies.
        self.app, self.vk, self.session = build_bot(routes=default_routes(**self.UNKNOWN_CITY_ROUTES))
        for button, state in (
            (Btn.NOW, BotState.WAITING_CITY),
            (Btn.FORECAST, BotState.WAITING_FORECAST_CITY),
            (Btn.EXTENDED, BotState.WAITING_EXTENDED),
        ):
            with self.subTest(button=button):
                await self.press(button)
                sent_before = len(self.vk.sent_messages())
                await self.send("Бла-бла-сити")
                self.assertEqual(await self.state(), state)
                self.assertEqual(len(self.vk.sent_messages()) - sent_before, 1)
                self.assertIn("не найден", self.last()["message"])

    async def test_bad_coordinates_are_answered_exactly_once(self):
        await self.press(Btn.GEO)
        await self.send("привет")
        self.assertEqual(len(self.vk.sent_messages()), 2, "the geo prompt and one error message")
        self.assertIn("⚠️ Не понял координаты", self.last()["message"])


class ErrorHandlersWithoutEventTests(BotFlowBase):
    """vkbottle also calls the error handlers without an event: from the polling loop and for
    events it could not parse. Such a call must be answered by a log line, never by another error."""

    async def asyncSetUp(self) -> None:
        await super().asyncSetUp()
        self.errors = self.app.bot.error_handler

    async def test_unexpected_error_without_an_event(self):
        with self.assertLogs("vk_weather_bot", level="ERROR") as logs:
            await self.errors.handle(RuntimeError("long poll failed"))
        self.assertIn("Unhandled error", "".join(logs.output))
        self.assertEqual(self.vk.sent_messages(), [])

    async def test_weather_error_without_an_event(self):
        with self.assertLogs("vk_weather_bot", level="ERROR"):
            await self.errors.handle(ApiUnavailableError("down"))
        self.assertEqual(self.vk.sent_messages(), [])

    async def test_unparsable_event_does_not_break_the_bot(self):
        # e.g. VK changes a field type: the event fails to become a Message before any handler runs.
        broken = {"type": "message_new", "group_id": GROUP_ID, "event_id": "x", "object": {"message": {"id": 1}}}
        with self.assertLogs("vk_weather_bot", level="ERROR") as logs:
            await self.app.bot.process_event(broken)
        self.assertIn("Unhandled error", "".join(logs.output))
        self.assertEqual(self.vk.sent_messages(), [])

        # the bot keeps working
        await self.send("Start", payload={"command": "start"})
        self.assertIn("Выберите действие 👇", self.last()["message"])


class WiringTests(unittest.IsolatedAsyncioTestCase):
    async def test_module_labelers_can_be_wired_into_a_second_bot(self):
        expected = [len(labeler.message_view.handlers) for labeler in LABELERS]
        first, _, _ = build_bot()
        second, _, _ = build_bot()

        self.assertEqual(
            [len(labeler.message_view.handlers) for labeler in LABELERS], expected, "labelers stay pristine"
        )
        self.assertEqual(len(first.bot.labeler.message_view.handlers), sum(expected))
        self.assertEqual(len(second.bot.labeler.message_view.handlers), sum(expected))

    async def test_every_scenario_module_contributes_handlers(self):
        app, _, _ = build_bot()
        message_handlers = len(app.bot.labeler.message_view.handlers)
        raw_handlers = sum(len(handlers) for handlers in app.bot.labeler.raw_event_view.handlers.values())
        self.assertEqual(message_handlers, sum(len(labeler.message_view.handlers) for labeler in LABELERS))
        self.assertEqual(raw_handlers, 3, "three inline buttons: now, forecast, extended")
        self.assertEqual(len(app.bot.labeler.message_view.middlewares), 1)


__all__ = [
    "ErrorHandlersWithoutEventTests",
    "ErrorHandlingTests",
    "ExtendedModeTests",
    "ForecastTests",
    "GeoTests",
    "InlineButtonTests",
    "MainMenuTests",
    "MiddlewareTests",
    "WeatherNowTests",
    "WiringTests",
]
