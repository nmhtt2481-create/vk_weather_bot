"""Bridge between the VK layer and ``OpenWeatherAPI``.

Handlers speak in terms of user intentions ("current weather for this city").
The service validates the input, keeps the blocking HTTP client off the event
loop, analyses the data and returns a ready-to-send :class:`BotAnswer`.
"""

from __future__ import annotations

import asyncio
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from typing import Any, TypeVar

from vkbottle import CtxStorage

from keyboards.inline_keyboard import actions_keyboard
from keyboards.main_keyboard import Cmd
from OpenWeatherAPI import (
    AQI_LEVELS,
    AirQuality,
    CityNotFoundError,
    CurrentWeather,
    Forecast,
    InvalidCoordinatesError,
    OpenWeatherAPI,
    Place,
)
from services.formatter import WeatherFormatter

T = TypeVar("T")

_KEY = "weather_service"
MAX_CITY_LENGTH = 80
MAX_LABEL_LENGTH = 48
_PUNCTUATION = "?!.,:;\"'«»()[]"

# WHO global air quality guidelines 2021, µg/m³ (24-hour means; ozone is the 8-hour mean).
WHO_GUIDELINES: dict[str, float] = {"pm2_5": 15, "pm10": 45, "no2": 25, "o3": 100, "so2": 40, "co": 4000}


@dataclass(frozen=True, slots=True)
class BotAnswer:
    """A message ready to be sent: text plus an optional keyboard."""

    text: str
    keyboard: str | None = None


@dataclass(frozen=True, slots=True)
class PlaceRef:
    """Points to a place from an inline-button payload: a city or coordinates."""

    city: str | None = None
    lat: float | None = None
    lon: float | None = None

    @classmethod
    def from_payload(cls, payload: Mapping[str, Any] | None) -> PlaceRef | None:
        if not isinstance(payload, Mapping):
            return None
        city = payload.get("city")
        if isinstance(city, str) and city.strip():
            return cls(city=city)
        lat, lon = payload.get("lat"), payload.get("lon")
        if isinstance(lat, (int, float)) and isinstance(lon, (int, float)):
            return cls(lat=float(lat), lon=float(lon))
        return None


@dataclass(frozen=True, slots=True)
class PollutantExcess:
    code: str
    value: float
    limit: float

    @property
    def ratio(self) -> float:
        return self.value / self.limit


@dataclass(frozen=True, slots=True)
class AirAnalysis:
    aqi: int
    excesses: tuple[PollutantExcess, ...]  # pollutants above the WHO guideline, worst first

    @property
    def level(self) -> str:
        return AQI_LEVELS.get(self.aqi, "Unknown")


class WeatherService:
    def __init__(self, api: OpenWeatherAPI, formatter: WeatherFormatter | None = None) -> None:
        self.api = api
        self.formatter = formatter or WeatherFormatter()

    # ── requests from handlers ──────────────────────────────────────────

    async def current_by_city(self, city: str, *, extended: bool = False) -> BotAnswer:
        name = self.normalize_city(city)
        weather = await self._call(self.api.get_weather_by_city, name, extended=extended)
        return self._current_answer(_as_typed(weather, name), extended=extended, by_point=False)

    async def current_by_coordinates(
        self,
        lat: float,
        lon: float,
        *,
        label: str | None = None,
        extended: bool = False,
    ) -> BotAnswer:
        weather = await self._call(
            self.api.get_weather_by_coordinates, lat, lon, extended=extended, label=_short_label(label)
        )
        return self._current_answer(weather, extended=extended, by_point=True)

    async def forecast_by_city(self, city: str) -> BotAnswer:
        name = self.normalize_city(city)
        forecast = await self._call(self.api.get_forecast_by_city, name)
        return self._forecast_answer(_as_typed(forecast, name))

    async def forecast_by_coordinates(self, lat: float, lon: float, *, label: str | None = None) -> BotAnswer:
        forecast = await self._call(self.api.get_forecast_by_coordinates, lat, lon, label=_short_label(label))
        return self._forecast_answer(forecast)

    async def current(self, ref: PlaceRef, *, extended: bool = False) -> BotAnswer:
        """Same as the two methods above, for a place taken from an inline-button payload."""
        if ref.city:
            return await self.current_by_city(ref.city, extended=extended)
        if ref.lat is not None and ref.lon is not None:
            return await self.current_by_coordinates(ref.lat, ref.lon, extended=extended)
        raise CityNotFoundError("The payload has no place")

    async def forecast(self, ref: PlaceRef) -> BotAnswer:
        if ref.city:
            return await self.forecast_by_city(ref.city)
        if ref.lat is not None and ref.lon is not None:
            return await self.forecast_by_coordinates(ref.lat, ref.lon)
        raise CityNotFoundError("The payload has no place")

    # ── pure logic, also used by the handlers ───────────────────────────

    @staticmethod
    def normalize_city(raw: str) -> str:
        """Collapses whitespace and drops the punctuation people type along with the city name."""
        city = re.sub(r"\s+", " ", raw).strip().strip(_PUNCTUATION).strip()
        if not city:
            raise CityNotFoundError("City name is empty")
        if len(city) > MAX_CITY_LENGTH:
            raise CityNotFoundError("City name is too long", city=city[:MAX_CITY_LENGTH])
        return city

    @staticmethod
    def parse_coordinates(raw: str) -> tuple[float, float]:
        """``"55.7558,37.6173"``, ``"55.7558 37.6173"`` → ``(55.7558, 37.6173)``."""
        coordinates = _parse_coordinates(raw)
        if coordinates is None:
            raise InvalidCoordinatesError(f"Cannot parse coordinates from {raw!r}")
        return coordinates

    @staticmethod
    def analyze_air(air: AirQuality | None) -> AirAnalysis | None:
        if air is None:
            return None
        excesses = sorted(
            (
                PollutantExcess(code, value, limit)
                for code, limit in WHO_GUIDELINES.items()
                if (value := getattr(air, code)) > limit
            ),
            key=lambda excess: excess.ratio,
            reverse=True,
        )
        return AirAnalysis(aqi=air.aqi, excesses=tuple(excesses))

    # ── internals ───────────────────────────────────────────────────────

    @staticmethod
    async def _call(function: Callable[..., T], /, *args: Any, **kwargs: Any) -> T:
        """The client is synchronous (``requests``); its calls must not block the event loop."""
        return await asyncio.to_thread(function, *args, **kwargs)

    def _current_answer(self, weather: CurrentWeather, *, extended: bool, by_point: bool) -> BotAnswer:
        analysis = self.analyze_air(weather.air) if extended else None
        text = self.formatter.current(weather, analysis=analysis, extended=extended, by_point=by_point)
        skip = {Cmd.CB_NOW, Cmd.CB_EXTENDED} if extended else {Cmd.CB_NOW}
        return BotAnswer(text, self._actions_keyboard(weather.place, by_point=by_point, skip=skip))

    def _forecast_answer(self, forecast: Forecast) -> BotAnswer:
        return BotAnswer(
            self.formatter.forecast(forecast),
            self._actions_keyboard(forecast.place, by_point=not forecast.place.name, skip={Cmd.CB_FORECAST}),
        )

    @staticmethod
    def _actions_keyboard(place: Place, *, by_point: bool, skip: set[str]) -> str | None:
        if by_point or not place.name:
            return actions_keyboard(lat=place.coordinates.lat, lon=place.coordinates.lon, skip=skip)
        return actions_keyboard(city=place.name, skip=skip)


def _as_typed(report: T, name: str) -> T:
    """Shows the city the way the user spelled it («Москва») instead of the API's canonical name."""
    place = replace(report.place, name=name[:1].upper() + name[1:])
    return replace(report, place=place)


def _parse_coordinates(raw: str) -> tuple[float, float] | None:
    """Splits a coordinate pair; ``None`` when the text is not exactly two numbers.

    Separator is whitespace (``"55.7558 37.6173"``) or a comma / semicolon (``"55.7558,37.6173"``).
    Inside whitespace-separated numbers a comma is the decimal mark (``"55,7558 37,6173"``).
    """
    text = raw.strip()
    if any(character.isspace() for character in text):
        parts = [part.strip(",;") for part in text.split()]
    else:
        parts = [part.strip() for part in re.split(r"[,;]", text, maxsplit=1)]
    if len(parts) != 2 or not all(parts):
        return None
    try:
        lat, lon = (float(part.replace(",", ".")) for part in parts)
    except ValueError:
        return None
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        return None
    return lat, lon


def _short_label(label: str | None) -> str | None:
    if not label:
        return None
    label = re.sub(r"\s+", " ", label).strip()
    return label[:MAX_LABEL_LENGTH] or None


def bind_weather_service(service: WeatherService) -> None:
    CtxStorage().set(_KEY, service)


def get_weather_service() -> WeatherService:
    service = CtxStorage().get(_KEY)
    if service is None:
        raise RuntimeError("WeatherService is not bound — create VKWeatherBot first")
    return service


__all__ = (
    "WHO_GUIDELINES",
    "AirAnalysis",
    "BotAnswer",
    "PlaceRef",
    "PollutantExcess",
    "WeatherService",
    "bind_weather_service",
    "get_weather_service",
)
