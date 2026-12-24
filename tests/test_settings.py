"""Settings, start-up checks and the wiring done by ``main.create_bot``."""

from __future__ import annotations

import logging
import os
import unittest
from unittest.mock import patch

import requests
from vkbottle import APIAuthError

import main
from bot import ConfigurationError, Settings, StartupError, VKWeatherBot
from handlers import LABELERS
from OpenWeatherAPI import GEOCODING_URL, OpenWeatherAPI
from tests.fixtures import FakeResponse, FakeSession, http_error
from tests.support import SETTINGS

VALID_ENV = {"VK_BOT_TOKEN": "vk-token", "OPENWEATHER_API_KEY": "owm-key", "LOG_FILE": ""}


class SettingsTests(unittest.TestCase):
    def test_values_are_read_from_the_environment(self):
        env = {**VALID_ENV, "OPENWEATHER_LANG": " EN ", "LOG_LEVEL": "debug", "HTTP_TIMEOUT": " 4.5 "}
        with patch.dict(os.environ, env, clear=False):
            settings = Settings.load()
        self.assertEqual(
            settings, Settings("vk-token", "owm-key", lang="en", http_timeout=4.5, log_level="DEBUG", log_file="")
        )

    def test_defaults(self):
        secrets_only = {key: value for key, value in VALID_ENV.items() if key != "LOG_FILE"}
        with patch.dict(os.environ, secrets_only, clear=False):
            settings = Settings.load()
        self.assertEqual((settings.lang, settings.http_timeout, settings.log_level), ("ru", 10.0, "INFO"))
        self.assertEqual(settings.log_file, "logs/bot.log")

    def test_missing_or_placeholder_secrets_are_rejected(self):
        cases = [
            {"VK_BOT_TOKEN": ""},
            {"VK_BOT_TOKEN": "your_vk_group_token"},
            {"OPENWEATHER_API_KEY": "your_openweather_api_key"},
            {"OPENWEATHER_API_KEY": "  "},
        ]
        for override in cases:
            with self.subTest(override=override), patch.dict(os.environ, {**VALID_ENV, **override}, clear=False):
                with self.assertRaises(ConfigurationError) as caught:
                    Settings.load()
                self.assertIn(next(iter(override)), str(caught.exception), "names the variable to fix")

    def test_invalid_numbers_and_levels(self):
        for override in (
            {"LOG_LEVEL": "LOUD"},
            {"HTTP_TIMEOUT": "soon"},
            {"HTTP_TIMEOUT": "0"},
            {"HTTP_TIMEOUT": "-1"},
        ):
            with (
                self.subTest(override=override),
                patch.dict(os.environ, {**VALID_ENV, **override}, clear=False),
                self.assertRaises(ConfigurationError),
            ):
                Settings.load()


class WiringTests(unittest.TestCase):
    def test_create_bot_registers_middleware_handlers_and_error_handlers(self):
        with patch.dict(os.environ, VALID_ENV, clear=False):
            app = main.create_bot()
        logging.getLogger().handlers.clear()  # create_bot configures root logging; undo it for the other tests

        expected = sum(len(labeler.message_view.handlers) for labeler in LABELERS)
        self.assertEqual(len(app.bot.labeler.message_view.handlers), expected)
        self.assertEqual(len(app.bot.labeler.message_view.middlewares), 1)
        self.assertEqual(sum(len(handlers) for handlers in app.bot.labeler.raw_event_view.handlers.values()), 3)
        self.assertTrue(app.bot.error_handler.error_handlers, "typed error handlers are registered")
        self.assertIsNotNone(app.bot.error_handler.undefined_error_handler)


class _VKBehaviour:
    """What the VK API does: during the start-up checks and when polling starts."""

    def __init__(
        self,
        error: Exception | None = None,
        *,
        long_poll_enabled: bool = True,
        event_enabled: bool = True,
        polling_error: Exception | None = None,
    ) -> None:
        self.error = error
        self.long_poll_enabled = long_poll_enabled
        self.event_enabled = event_enabled
        self.polling_error = polling_error


class _FakeHTTP:
    def __init__(self) -> None:
        self.closed = False

    async def close(self) -> None:
        self.closed = True


class _FakeVKAPI:
    def __init__(self, behaviour: _VKBehaviour) -> None:
        self.behaviour = behaviour
        self.http_client = _FakeHTTP()
        self.methods: list[str] = []

    async def request(self, method: str, data: dict | None = None) -> dict:
        self.methods.append(method)
        if self.behaviour.error is not None:
            raise self.behaviour.error
        if method == "groups.getById":
            return {"response": {"groups": [{"id": 1, "name": "Test community"}]}}
        if method == "groups.getLongPollSettings":
            return {
                "response": {
                    "is_enabled": int(self.behaviour.long_poll_enabled),
                    "events": {"message_new": 1, "message_event": int(self.behaviour.event_enabled)},
                }
            }
        if method == "groups.getLongPollServer" and self.behaviour.polling_error is not None:
            raise self.behaviour.polling_error
        raise AssertionError(f"unexpected method {method}")


def startup_bot(behaviour: _VKBehaviour | None = None, **flags: bool) -> VKWeatherBot:
    return VKWeatherBot(SETTINGS, vk_api=_FakeVKAPI(behaviour or _VKBehaviour(**flags)))


def with_openweather(app: VKWeatherBot, route) -> VKWeatherBot:
    app.openweather = OpenWeatherAPI("key", session=FakeSession({GEOCODING_URL: route}))
    return app


class StartupChecksTests(unittest.IsolatedAsyncioTestCase):
    async def test_authorized_community_is_logged(self):
        app = startup_bot()
        with self.assertLogs("vk_weather_bot", level="INFO") as logs:
            await app._check_vk()
        self.assertIn("Authorized as «Test community» (id=1)", "".join(logs.output))

    async def test_bad_token_stops_the_bot(self):
        app = startup_bot(_VKBehaviour(APIAuthError(error_msg="User authorization failed")))
        with self.assertRaises(StartupError) as caught:
            await app._check_vk()
        self.assertIn("VK_BOT_TOKEN", str(caught.exception))

    async def test_unreachable_api_stops_the_bot(self):
        app = startup_bot(_VKBehaviour(ConnectionResetError()))
        with self.assertRaises(StartupError):
            await app._check_vk()

    async def test_disabled_long_poll_is_reported(self):
        app = startup_bot(long_poll_enabled=False)
        with self.assertLogs("vk_weather_bot", level="WARNING") as logs:
            await app._check_vk()
        self.assertIn("Long Poll API is disabled", "".join(logs.output))

    async def test_disabled_message_event_is_reported(self):
        app = startup_bot(event_enabled=False)
        with self.assertLogs("vk_weather_bot", level="WARNING") as logs:
            await app._check_vk()
        self.assertIn("message_event", "".join(logs.output))

    async def test_bad_openweather_key_is_reported_but_not_fatal(self):
        app = with_openweather(startup_bot(), http_error(401, "Invalid API key."))
        with self.assertLogs("vk_weather_bot", level="ERROR") as logs:
            await app._check_openweather()
        self.assertIn("OPENWEATHER_API_KEY", "".join(logs.output))

    async def test_unreachable_openweather_is_a_warning(self):
        app = with_openweather(startup_bot(), requests.ConnectionError("down"))
        with self.assertLogs("vk_weather_bot", level="WARNING") as logs:
            await app._check_openweather()
        self.assertIn("unavailable at start", "".join(logs.output))


class RunTests(unittest.TestCase):
    """The real ``VKWeatherBot.run()``: its event loop, start-up checks and polling."""

    def test_bad_token_stops_the_bot_before_polling_with_exit_code_1(self):
        app = startup_bot(_VKBehaviour(APIAuthError(error_msg="User authorization failed")))
        with self.assertLogs("vk_weather_bot", level="ERROR") as logs, self.assertRaises(SystemExit) as caught:
            app.run()
        self.assertEqual(caught.exception.code, 1)
        self.assertIn("VK rejected VK_BOT_TOKEN", "".join(logs.output))
        self.assertEqual(app.bot.api.methods, ["groups.getById"], "nothing else is requested after the rejection")
        self.assertTrue(app.bot.api.http_client.closed, "the HTTP session is closed on the way out")

    def test_polling_failure_after_successful_checks_is_reported(self):
        app = with_openweather(
            startup_bot(_VKBehaviour(polling_error=ConnectionResetError("long poll server is down"))),
            FakeResponse(200, []),
        )
        with self.assertLogs("vk_weather_bot", level="INFO") as logs, self.assertRaises(SystemExit) as caught:
            app.run()
        self.assertEqual(caught.exception.code, 1)
        output = "".join(logs.output)
        self.assertIn("Authorized as «Test community»", output)
        self.assertIn("stopped because of an unexpected error", output)
        self.assertEqual(app.bot.api.methods[-1], "groups.getLongPollServer", "polling was started")
        self.assertTrue(app.bot.api.http_client.closed)


__all__ = ["RunTests", "SettingsTests", "StartupChecksTests", "WiringTests"]
