"""Synchronous OpenWeatherMap client — the backend module behind the bot.

Deliberately free of VK and asyncio dependencies: endpoints, response models
and error mapping only. The async bridge lives in ``services/weather_service.py``.

Contract
--------
``get_weather_by_city(city, extended=False) -> CurrentWeather``
``get_weather_by_coordinates(lat, lon, extended=False, label=None) -> CurrentWeather``
``get_forecast_by_city(city) -> Forecast``
``get_forecast_by_coordinates(lat, lon, label=None) -> Forecast``
``get_air_quality(lat, lon) -> AirQuality``

Every failure is raised as a subclass of :class:`OpenWeatherError`.
"""

from __future__ import annotations

import logging
import os
import threading
from dataclasses import dataclass
from typing import Any

import requests

logger = logging.getLogger(__name__)

GEOCODING_URL = "https://api.openweathermap.org/geo/1.0/direct"
WEATHER_URL = "https://api.openweathermap.org/data/2.5/weather"
FORECAST_URL = "https://api.openweathermap.org/data/2.5/forecast"
AIR_POLLUTION_URL = "https://api.openweathermap.org/data/2.5/air_pollution"

AQI_LEVELS: dict[int, str] = {
    1: "Good",
    2: "Fair",
    3: "Moderate",
    4: "Poor",
    5: "Very Poor",
    6: "Extremely Poor",
}


# ── errors ──────────────────────────────────────────────────────────────────


class OpenWeatherError(Exception):
    """Base class for every error raised by this module."""


class CityNotFoundError(OpenWeatherError):
    def __init__(self, message: str = "City not found", city: str | None = None) -> None:
        super().__init__(message)
        self.city = city


class InvalidCoordinatesError(OpenWeatherError):
    pass


class ApiKeyError(OpenWeatherError):
    """The key is wrong or the product is not enabled for it (HTTP 401 / 403)."""


class ApiUnavailableError(OpenWeatherError):
    """Timeout, connection failure, rate limit or a server-side error."""


class MalformedResponseError(OpenWeatherError):
    pass


# ── response models ─────────────────────────────────────────────────────────


@dataclass(frozen=True, slots=True)
class Coordinates:
    lat: float
    lon: float


@dataclass(frozen=True, slots=True)
class Place:
    """Where the weather is observed. ``name`` is empty for a bare coordinate request."""

    name: str
    country: str | None
    coordinates: Coordinates


@dataclass(frozen=True, slots=True)
class WeatherCondition:
    id: int
    description: str  # already localized by OpenWeather (``lang``)
    icon: str  # e.g. "04d"


@dataclass(frozen=True, slots=True)
class AirQuality:
    """Air Pollution API sample; pollutants are in µg/m³."""

    aqi: int
    co: float
    no: float
    no2: float
    o3: float
    so2: float
    pm2_5: float
    pm10: float
    nh3: float


@dataclass(frozen=True, slots=True)
class CurrentWeather:
    place: Place
    observed_at: int  # unix time, UTC
    utc_offset: int  # seconds east of UTC
    temperature: float  # °C
    feels_like: float
    humidity: int  # %
    pressure: float  # hPa
    wind_speed: float  # m/s
    wind_direction: int | None  # degrees
    wind_gust: float | None
    cloudiness: int  # %
    visibility: int | None  # metres
    condition: WeatherCondition
    sunrise: int | None  # unix time, UTC
    sunset: int | None
    air: AirQuality | None = None


@dataclass(frozen=True, slots=True)
class ForecastItem:
    time: int  # unix time, UTC
    temperature: float
    feels_like: float
    humidity: int
    wind_speed: float
    precipitation_chance: int  # %
    condition: WeatherCondition


@dataclass(frozen=True, slots=True)
class Forecast:
    place: Place
    utc_offset: int
    items: list[ForecastItem]  # 3-hour steps, up to 5 days


# ── client ──────────────────────────────────────────────────────────────────


class OpenWeatherAPI:
    def __init__(
        self,
        api_key: str | None = None,
        *,
        lang: str = "ru",
        timeout: float = 10.0,
        session: requests.Session | None = None,
    ) -> None:
        self.api_key = api_key or os.getenv("OPENWEATHER_API_KEY", "")
        self.lang = lang  # translates weather descriptions, e.g. "ru" → «переменная облачность»
        self.timeout = timeout
        self._session = session
        self._thread_local = threading.local()

    @property
    def session(self) -> requests.Session:
        """``requests.Session`` is not thread-safe, so every worker thread gets its own."""
        if self._session is not None:
            return self._session
        session: requests.Session | None = getattr(self._thread_local, "session", None)
        if session is None:
            session = self._thread_local.session = requests.Session()
        return session

    # ── public API ───────────────────────────────────────────────────────

    def get_weather_by_city(self, city: str, *, extended: bool = False) -> CurrentWeather:
        """Current weather for a city name in any language OpenWeather understands."""
        data, title = self._lookup(WEATHER_URL, city)
        return self._current_weather(data, extended=extended, title=title)

    def get_weather_by_coordinates(
        self,
        lat: float,
        lon: float,
        *,
        extended: bool = False,
        label: str | None = None,
    ) -> CurrentWeather:
        """Current weather for a point; ``label`` overrides the auto-detected city name."""
        _validate_coordinates(lat, lon)
        data = self._weather_get(WEATHER_URL, lat=lat, lon=lon)
        return self._current_weather(data, extended=extended, title=label, point=Coordinates(lat, lon))

    def get_forecast_by_city(self, city: str) -> Forecast:
        """5-day forecast in 3-hour steps for a city name."""
        data, title = self._lookup(FORECAST_URL, city)
        return self._forecast(data, title=title)

    def get_forecast_by_coordinates(self, lat: float, lon: float, *, label: str | None = None) -> Forecast:
        _validate_coordinates(lat, lon)
        data = self._weather_get(FORECAST_URL, lat=lat, lon=lon)
        return self._forecast(data, title=label, point=Coordinates(lat, lon))

    def get_air_quality(self, lat: float, lon: float) -> AirQuality:
        """Latest air sample. Needs coordinates, which is why extended mode always resolves them."""
        _validate_coordinates(lat, lon)
        data = self._get(AIR_POLLUTION_URL, lat=lat, lon=lon)
        samples = data.get("list") if isinstance(data, dict) else None
        if not isinstance(samples, list) or not isinstance(samples[0], dict):
            raise MalformedResponseError("Unexpected /air_pollution response")
        main = samples[0].get("main") or {}
        components = samples[0].get("components") or {}
        return AirQuality(
            aqi=int(_number(main, "aqi")),
            co=_number(components, "co"),
            no=_number(components, "no"),
            no2=_number(components, "no2"),
            o3=_number(components, "o3"),
            so2=_number(components, "so2"),
            pm2_5=_number(components, "pm2_5"),
            pm10=_number(components, "pm10"),
            nh3=_number(components, "nh3"),
        )

    def geocode(self, city: str) -> Place | None:
        """Best match for a free-form city name, or ``None`` when there is none."""
        matches = self._get(GEOCODING_URL, q=city.strip(), limit=1)
        if not isinstance(matches, list) or not matches or not isinstance(matches[0], dict):
            return None
        match = matches[0]
        coordinates = Coordinates(lat=_number(match, "lat"), lon=_number(match, "lon"))
        return Place(name=str(match.get("name") or ""), country=match.get("country"), coordinates=coordinates)

    # ── name resolution ──────────────────────────────────────────────────

    def _lookup(self, url: str, city: str) -> tuple[Any, str | None]:
        """Resolves a typed city name: the strict ``q`` request first, geocoding as a fallback.

        Returns the response and the geocoded name (``None`` when the first attempt succeeded).
        Either way the error carries the name the user typed.
        """
        query = city.strip()
        if not query:
            raise CityNotFoundError("City name is empty")
        try:
            return self._weather_get(url, q=query), None
        except CityNotFoundError:
            # The strict ``q`` lookup rejects names like «Санкт-Петербург, Россия»; geocoding is more forgiving.
            place = self.geocode(query)
            if place is None:
                raise _unknown_city(query) from None
        try:
            data = self._weather_get(url, lat=place.coordinates.lat, lon=place.coordinates.lon)
        except CityNotFoundError:
            raise _unknown_city(query) from None
        return data, place.name

    # ── transport ────────────────────────────────────────────────────────

    def _weather_get(self, url: str, **params: float | str) -> Any:
        """Both weather endpoints take ``units`` (°C, m/s) and ``lang`` (language of descriptions)."""
        return self._get(url, units="metric", lang=self.lang, **params)

    def _get(self, url: str, **params: float | int | str) -> Any:
        query = {key: value for key, value in params.items() if value is not None}
        try:
            response = self.session.get(url, params={**query, "appid": self.api_key}, timeout=self.timeout)
        except requests.Timeout:
            raise ApiUnavailableError("OpenWeatherMap did not answer in time") from None
        except requests.RequestException as error:
            # ``from None``: the original message contains the request URL — with the API key in it.
            raise ApiUnavailableError(f"OpenWeatherMap request failed ({type(error).__name__})") from None
        return self._json(response, url)

    def _json(self, response: requests.Response, url: str) -> Any:
        status = response.status_code
        if status == 200:
            try:
                return response.json()
            except ValueError:
                raise MalformedResponseError("OpenWeatherMap returned a non-JSON body") from None

        detail = self._detail(response)
        if status in (401, 403):
            raise ApiKeyError(detail)
        if status == 404 or (status == 400 and url in (WEATHER_URL, FORECAST_URL)):
            raise CityNotFoundError(detail)
        raise ApiUnavailableError(f"OpenWeatherMap answered with HTTP {status}: {detail}")

    @staticmethod
    def _detail(response: requests.Response) -> str:
        try:
            message = response.json().get("message")
        except (ValueError, AttributeError):
            message = None
        return str(message) if message else (response.reason or "no details")

    # ── response builders ────────────────────────────────────────────────

    def _current_weather(
        self,
        data: Any,
        *,
        extended: bool,
        title: str | None = None,
        point: Coordinates | None = None,
    ) -> CurrentWeather:
        if not isinstance(data, dict):
            raise MalformedResponseError("Unexpected /weather response")
        place = _place(data, title, point)
        main = data.get("main") or {}
        wind = data.get("wind") or {}
        clouds = data.get("clouds") or {}
        system = data.get("sys") or {}

        air = None
        if extended:
            try:
                air = self.get_air_quality(place.coordinates.lat, place.coordinates.lon)
            except OpenWeatherError as error:  # the report is still useful without the AQI block
                logger.warning("Air quality is unavailable: %s", error)

        return CurrentWeather(
            place=place,
            observed_at=int(_number(data, "dt")),
            utc_offset=int(_number(data, "timezone")),
            temperature=_number(main, "temp"),
            feels_like=_number(main, "feels_like"),
            humidity=int(_number(main, "humidity")),
            pressure=_number(main, "pressure"),
            wind_speed=_number(wind, "speed"),
            wind_direction=_optional_int(wind, "deg"),
            wind_gust=_optional_number(wind, "gust"),
            cloudiness=int(_number(clouds, "all")),
            visibility=_optional_int(data, "visibility"),
            condition=_condition(data),
            sunrise=_optional_int(system, "sunrise"),
            sunset=_optional_int(system, "sunset"),
            air=air,
        )

    def _forecast(self, data: Any, *, title: str | None = None, point: Coordinates | None = None) -> Forecast:
        if not isinstance(data, dict) or not isinstance(data.get("list"), list):
            raise MalformedResponseError("Unexpected /forecast response")
        city = data.get("city") or {}
        items = []
        for entry in data["list"]:
            main = entry.get("main") or {}
            wind = entry.get("wind") or {}
            items.append(
                ForecastItem(
                    time=int(_number(entry, "dt")),
                    temperature=_number(main, "temp"),
                    feels_like=_number(main, "feels_like"),
                    humidity=int(_number(main, "humidity")),
                    wind_speed=_number(wind, "speed"),
                    precipitation_chance=round(100 * (_optional_number(entry, "pop") or 0)),
                    condition=_condition(entry),
                )
            )
        place = _place(
            {"coord": city.get("coord"), "name": city.get("name"), "sys": {"country": city.get("country")}},
            title,
            point,
        )
        return Forecast(place=place, utc_offset=int(_number(city, "timezone")), items=items)


# ── helpers ─────────────────────────────────────────────────────────────────


def _unknown_city(query: str) -> CityNotFoundError:
    return CityNotFoundError("City not found", city=query)


def _validate_coordinates(lat: float, lon: float) -> None:
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        raise InvalidCoordinatesError(f"Coordinates out of range: lat={lat!r}, lon={lon!r}")


def _number(container: Any, key: str) -> float:
    try:
        return float(container[key])
    except (KeyError, IndexError, TypeError, ValueError):
        raise MalformedResponseError(f"Field '{key}' is missing in the OpenWeatherMap response") from None


def _optional_number(container: Any, key: str) -> float | None:
    try:
        return float(container[key])
    except (KeyError, IndexError, TypeError, ValueError):
        return None


def _optional_int(container: Any, key: str) -> int | None:
    value = _optional_number(container, key)
    return None if value is None else round(value)


def _condition(payload: dict[str, Any]) -> WeatherCondition:
    entries = payload.get("weather")
    entry = entries[0] if isinstance(entries, list) and entries and isinstance(entries[0], dict) else {}
    return WeatherCondition(
        id=_optional_int(entry, "id") or 0,
        description=str(entry.get("description") or ""),
        icon=str(entry.get("icon") or ""),
    )


def _place(payload: dict[str, Any], title: str | None, point: Coordinates | None = None) -> Place:
    """``point`` is the location the caller asked for; the API answers with the nearest city's centre."""
    coordinates = payload.get("coord") or {}
    name = payload.get("name")
    system = payload.get("sys") if isinstance(payload.get("sys"), dict) else {}
    return Place(
        name=title or (name if isinstance(name, str) else ""),
        country=system.get("country") if isinstance(system.get("country"), str) else None,
        coordinates=point or Coordinates(lat=_number(coordinates, "lat"), lon=_number(coordinates, "lon")),
    )


__all__ = (
    "AIR_POLLUTION_URL",
    "AQI_LEVELS",
    "FORECAST_URL",
    "GEOCODING_URL",
    "WEATHER_URL",
    "AirQuality",
    "ApiKeyError",
    "ApiUnavailableError",
    "CityNotFoundError",
    "Coordinates",
    "CurrentWeather",
    "Forecast",
    "ForecastItem",
    "InvalidCoordinatesError",
    "MalformedResponseError",
    "OpenWeatherAPI",
    "OpenWeatherError",
    "Place",
    "WeatherCondition",
)
