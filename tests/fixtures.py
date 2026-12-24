"""Canned OpenWeatherMap responses, raw VK events and in-memory fakes shared by the tests."""

from __future__ import annotations

import json
from typing import Any

PEER_ID = 123_456_789
GROUP_ID = 2_000_000_001

# ── OpenWeatherMap responses (shapes as documented; descriptions already localized) ──

CURRENT_JSON: dict[str, Any] = {
    "coord": {"lon": 37.6156, "lat": 55.7522},
    "weather": [{"id": 801, "main": "Clouds", "description": "переменная облачность", "icon": "02d"}],
    "base": "stations",
    "main": {
        "temp": 21.0,
        "feels_like": 20.2,
        "temp_min": 19.4,
        "temp_max": 22.1,
        "pressure": 1012,
        "humidity": 64,
        "sea_level": 1012,
        "grnd_level": 998,
    },
    "visibility": 10000,
    "wind": {"speed": 3.0, "deg": 300, "gust": 5.6},
    "clouds": {"all": 40},
    "dt": 1_700_000_000,  # 2023-11-14 22:13 UTC → 01:13 next day in Moscow
    "sys": {"type": 2, "id": 2000314, "country": "RU", "sunrise": 1_700_024_400, "sunset": 1_700_051_400},
    "timezone": 10_800,  # UTC+3
    "id": 524901,
    "name": "Moscow",
    "cod": 200,
}

AIR_JSON: dict[str, Any] = {
    "coord": {"lon": 37.6156, "lat": 55.7522},
    "list": [
        {
            "dt": 1_700_000_000,
            "main": {"aqi": 2},
            "components": {
                "co": 210.1,
                "no": 0.4,
                "no2": 12.3,
                "o3": 48.2,
                "so2": 4.1,
                "pm2_5": 18.4,
                "pm10": 31.9,
                "nh3": 1.2,
            },
        }
    ],
}

GEOCODING_JSON: list[dict[str, Any]] = [{"name": "Moscow", "lat": 55.7507, "lon": 37.6178, "country": "RU"}]

FORECAST_START = 1_700_006_400  # 2023-11-15 00:00 UTC; 3-hour steps follow
_FORECAST_WEATHER = [
    {"id": 500, "main": "Rain", "description": "небольшой дождь", "icon": "10d"},
    {"id": 800, "main": "Clear", "description": "ясно", "icon": "01d"},
    {"id": 600, "main": "Snow", "description": "снег", "icon": "13d"},
]


def forecast_json(slots: int = 16) -> dict[str, Any]:
    """``slots`` 3-hour items starting at FORECAST_START. The first local day holds 7 slots, so the
    condition changes every day after that (7, then 8 slots each): rain, clear, snow, rain, clear…"""
    items = []
    for index in range(slots):
        day = 0 if index < 7 else 1 + (index - 7) // 8
        items.append(
            {
                "dt": FORECAST_START + index * 3 * 3600,
                "dt_txt": "",
                "main": {"temp": 2.4 + index % 8, "feels_like": 0.1, "humidity": 70 + index % 20, "pressure": 1008},
                "weather": [_FORECAST_WEATHER[day % 3]],
                "wind": {"speed": 4.2 + index % 3, "deg": 250},
                "clouds": {"all": 75},
                "pop": 0.8 if day % 3 == 0 else 0.1,
            }
        )
    return {
        "cnt": slots,
        "city": {
            "id": 524901,
            "name": "Moscow",
            "coord": {"lon": 37.6156, "lat": 55.7522},
            "country": "RU",
            "timezone": 10_800,
            "sunrise": 1_700_024_400,
            "sunset": 1_700_051_400,
        },
        "list": items,
        "cod": 200,
        "message": 0,
    }


# ── fakes for the HTTP and VK layers ─────────────────────────────────────────


class FakeResponse:
    def __init__(self, status_code: int = 200, body: Any = None, reason: str = "") -> None:
        self.status_code = status_code
        self._body = body
        self.reason = reason

    def json(self) -> Any:
        if self._body is None:
            raise ValueError("No JSON body")
        return self._body


Route = "FakeResponse | Exception | Callable[[dict[str, Any]], FakeResponse | Exception]"


class FakeSession:
    """Stands in for ``requests.Session``.

    A route is a canned response, an exception to raise, or a function of the request
    parameters (for endpoints that have to answer differently on a retry).
    """

    def __init__(self, routes: dict[str, Route]) -> None:
        self.routes = routes
        self.calls: list[tuple[str, dict[str, Any]]] = []

    def get(self, url: str, params: dict[str, Any] | None = None, timeout: float | None = None) -> FakeResponse:
        params = dict(params or {})
        self.calls.append((url, params))
        answer = self.routes[url]
        if callable(answer):
            answer = answer(params)
        if isinstance(answer, Exception):
            raise answer
        return answer


class _Sent:
    peer_id = PEER_ID
    message_id = 1


class FakeMessages:
    def __init__(self, outbox: list[tuple[str, dict[str, Any]]]) -> None:
        self.outbox = outbox

    @staticmethod
    def get_set_params(params: dict[str, Any]) -> dict[str, Any]:
        return {key: value for key, value in params.items() if key != "self" and value is not None}

    async def send(self, **params: Any) -> list[_Sent]:
        self.outbox.append(("message", params))
        return [_Sent()]

    async def set_activity(self, **params: Any) -> int:
        self.outbox.append(("activity", params))
        return 1

    async def send_message_event_answer(self, **params: Any) -> int:
        self.outbox.append(("event_answer", params))
        return 1


class FakeVK:
    """What vkbottle touches on the VK side: outgoing messages and two start-up requests."""

    def __init__(self, long_poll_enabled: bool = True) -> None:
        self.outbox: list[tuple[str, dict[str, Any]]] = []
        self.messages = FakeMessages(self.outbox)
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self.long_poll_enabled = long_poll_enabled

    async def request(self, method: str, data: dict[str, Any] | None = None) -> dict[str, Any]:
        self.calls.append((method, dict(data or {})))
        if method == "groups.getById":
            return {"response": {"groups": [{"id": GROUP_ID, "name": "Weather Test"}]}}
        if method == "groups.getLongPollSettings":
            return {
                "response": {
                    "is_enabled": int(self.long_poll_enabled),
                    "events": {"message_new": 1, "message_event": 1},
                }
            }
        raise AssertionError(f"Unexpected API method {method}")

    # helpers for assertions

    def sent_messages(self) -> list[dict[str, Any]]:
        return [params for kind, params in self.outbox if kind == "message"]


# ── raw Long Poll events in the exact shape VK sends ───────────────────────


def message_event(
    text: str = "",
    *,
    payload: dict[str, Any] | None = None,
    geo: dict[str, Any] | None = None,
    attachments: list[dict[str, Any]] | None = None,
    from_id: int = PEER_ID,
) -> dict[str, Any]:
    message: dict[str, Any] = {
        "id": 1001,
        "date": 1_700_000_000,
        "from_id": from_id,
        "peer_id": PEER_ID,
        "text": text,
        "attachments": attachments or [],
        "important": False,
        "random_id": 0,
        "out": 0,
        "version": 590000000,
        "conversation_message_id": 500,
        "is_hidden": False,
        "fwd_messages": [],
    }
    if payload is not None:
        message["payload"] = json.dumps(payload, ensure_ascii=False)
    if geo is not None:
        message["geo"] = geo
    return {
        "type": "message_new",
        "group_id": GROUP_ID,
        "event_id": "event-1",
        "object": {
            "message": message,
            "client_info": {
                "button_actions": ["text", "vkpay", "open_app", "location", "open_link", "callback"],
                "keyboard": True,
                "inline_keyboard": False,
                "carousel": False,
                "lang_id": 0,
            },
        },
    }


GEO_ATTACHMENT = {
    "type": "point",
    "coordinates": {"latitude": 59.9389, "longitude": 30.3154},
    "place": {
        "id": 0,
        "title": "Невский проспект",
        "address": "Невский проспект",
        "city": "Санкт-Петербург",
        "checkins": 0,
        "created": 1,
        "updated": 1,
        "type": "",
        "country": "Россия",
        "icon": "x",
    },
    "showmap": 1,
}


def callback_event(payload: dict[str, Any]) -> dict[str, Any]:
    return {
        "type": "message_event",
        "group_id": GROUP_ID,
        "event_id": "event-2",
        "object": {
            "user_id": PEER_ID,
            "peer_id": PEER_ID,
            "event_id": "evt-1",
            "payload": payload,
            "conversation_message_id": 777,
        },
    }


def http_error(status: int, message: str) -> FakeResponse:
    return FakeResponse(status, {"cod": str(status), "message": message}, reason="error")


__all__ = [
    "AIR_JSON",
    "CURRENT_JSON",
    "FORECAST_START",
    "GEOCODING_JSON",
    "GEO_ATTACHMENT",
    "GROUP_ID",
    "PEER_ID",
    "FakeResponse",
    "FakeSession",
    "FakeVK",
    "Route",
    "callback_event",
    "forecast_json",
    "http_error",
    "message_event",
]
