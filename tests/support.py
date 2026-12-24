"""Shared helpers: a fully wired bot running on fakes instead of the VK and OpenWeather APIs."""

from __future__ import annotations

import asyncio
import json
from typing import Any

from bot import Settings, VKWeatherBot
from handlers import LABELERS
from middleware import MessageActivityMiddleware
from OpenWeatherAPI import AIR_POLLUTION_URL, FORECAST_URL, GEOCODING_URL, WEATHER_URL, OpenWeatherAPI
from tests.fixtures import (
    AIR_JSON,
    CURRENT_JSON,
    GEOCODING_JSON,
    FakeResponse,
    FakeSession,
    FakeVK,
    Route,
    forecast_json,
)

SETTINGS = Settings(vk_token="vk-test-token", openweather_api_key="owm-test-key", log_file="")


def default_routes(**overrides: Route) -> dict[str, Route]:
    routes: dict[str, Route] = {
        WEATHER_URL: FakeResponse(200, CURRENT_JSON),
        FORECAST_URL: FakeResponse(200, forecast_json()),
        AIR_POLLUTION_URL: FakeResponse(200, AIR_JSON),
        GEOCODING_URL: FakeResponse(200, GEOCODING_JSON),
    }
    routes.update(overrides)
    return routes


def build_bot(
    *, vk: FakeVK | None = None, routes: dict[str, Route] | None = None
) -> tuple[VKWeatherBot, FakeVK, FakeSession]:
    """The same wiring ``main.create_bot`` does, minus logging and the real APIs."""
    vk = vk or FakeVK()
    session = FakeSession(routes if routes is not None else default_routes())
    app = VKWeatherBot(SETTINGS, vk_api=vk, openweather=OpenWeatherAPI("owm-test-key", session=session))
    app.register_middleware(MessageActivityMiddleware)
    app.register_handlers(*LABELERS)
    app.register_error_handlers()
    return app, vk, session


async def feed(app: VKWeatherBot, *events: dict[str, Any]) -> None:
    """Processes events one by one, letting the middleware's typing task run in between."""
    for event in events:
        await app.bot.process_event(event)
        await asyncio.sleep(0)


def keyboard_of(params: dict[str, Any]) -> dict[str, Any] | None:
    raw = params.get("keyboard")
    return json.loads(raw) if raw else None


def buttons(keyboard: dict[str, Any] | None) -> list[tuple[str, Any]]:
    """Flattens a keyboard JSON into ``(label, payload dict or link)`` rows."""
    result = []
    for row in (keyboard or {}).get("buttons", []):
        for button in row:
            action = button["action"]
            label = action.get("label", action["type"])
            payload = action.get("payload")
            result.append((label, json.loads(payload) if payload else action.get("link")))
    return result


__all__ = ["SETTINGS", "build_bot", "buttons", "default_routes", "feed", "keyboard_of"]
