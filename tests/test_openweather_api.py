"""OpenWeatherAPI: request parameters, response models and error mapping — no network involved."""

from __future__ import annotations

import os
import threading
import unittest
from unittest.mock import patch

import requests

from OpenWeatherAPI import (
    AIR_POLLUTION_URL,
    FORECAST_URL,
    GEOCODING_URL,
    WEATHER_URL,
    AirQuality,
    ApiKeyError,
    ApiUnavailableError,
    CityNotFoundError,
    Coordinates,
    InvalidCoordinatesError,
    MalformedResponseError,
    OpenWeatherAPI,
    Place,
)
from tests.fixtures import AIR_JSON, CURRENT_JSON, FakeResponse, FakeSession, forecast_json, http_error

KEY = "test-key"
COMMON = {"units": "metric", "lang": "ru", "appid": KEY}
GEOCODED = [{"name": "Moscow", "lat": 55.7507, "lon": 37.6178, "country": "RU"}]


def make_api(**routes: FakeResponse | Exception) -> tuple[OpenWeatherAPI, FakeSession]:
    session = FakeSession(routes)
    return OpenWeatherAPI(KEY, session=session), session


def weather_routes(**overrides: FakeResponse) -> dict[str, FakeResponse]:
    routes: dict[str, FakeResponse] = {
        WEATHER_URL: FakeResponse(200, CURRENT_JSON),
        AIR_POLLUTION_URL: FakeResponse(200, AIR_JSON),
        GEOCODING_URL: FakeResponse(200, []),
    }
    routes.update(overrides)
    return routes


class CurrentWeatherTests(unittest.TestCase):
    def test_city_lookup_requests_metric_units_and_localized_descriptions(self):
        api, session = make_api(**weather_routes())
        weather = api.get_weather_by_city("  Москва  ")

        self.assertEqual(session.calls, [(WEATHER_URL, {"q": "Москва", **COMMON})])
        self.assertEqual(weather.place, Place(name="Moscow", country="RU", coordinates=Coordinates(55.7522, 37.6156)))
        self.assertEqual(weather.temperature, 21.0)
        self.assertEqual(weather.feels_like, 20.2)
        self.assertEqual(weather.humidity, 64)
        self.assertEqual(weather.pressure, 1012)
        self.assertEqual((weather.wind_speed, weather.wind_direction, weather.wind_gust), (3.0, 300, 5.6))
        self.assertEqual((weather.cloudiness, weather.visibility), (40, 10_000))
        self.assertEqual((weather.observed_at, weather.utc_offset), (1_700_000_000, 10_800))
        self.assertEqual((weather.sunrise, weather.sunset), (1_700_024_400, 1_700_051_400))
        self.assertEqual(
            (weather.condition.id, weather.condition.description, weather.condition.icon),
            (801, "переменная облачность", "02d"),
        )
        self.assertIsNone(weather.air, "plain mode must not touch the Air Pollution API")
        self.assertEqual(len(session.calls), 1)

    def test_coordinates_lookup_uses_label_when_given(self):
        api, session = make_api(**weather_routes())
        weather = api.get_weather_by_coordinates(59.9389, 30.3154, label="Санкт-Петербург")

        self.assertEqual(session.calls[0], (WEATHER_URL, {"lat": 59.9389, "lon": 30.3154, **COMMON}))
        self.assertEqual(weather.place.name, "Санкт-Петербург")
        self.assertEqual(
            weather.place.coordinates,
            Coordinates(59.9389, 30.3154),
            "the point the caller asked for, not the API's nearest city centre",
        )

    def test_coordinates_lookup_keeps_the_detected_name(self):
        api, _ = make_api(**weather_routes())
        self.assertEqual(api.get_weather_by_coordinates(55.7, 37.6).place.name, "Moscow")

    def test_extended_mode_attaches_air_quality(self):
        api, session = make_api(**weather_routes())
        weather = api.get_weather_by_city("Moscow", extended=True)

        self.assertEqual(
            weather.air,
            AirQuality(aqi=2, co=210.1, no=0.4, no2=12.3, o3=48.2, so2=4.1, pm2_5=18.4, pm10=31.9, nh3=1.2),
        )
        self.assertEqual(session.calls[1], (AIR_POLLUTION_URL, {"lat": 55.7522, "lon": 37.6156, "appid": KEY}))

    def test_extended_mode_survives_a_failing_air_request(self):
        api, _ = make_api(**weather_routes(**{AIR_POLLUTION_URL: http_error(403, "Subscription not found")}))
        weather = api.get_weather_by_city("Moscow", extended=True)
        self.assertIsNone(weather.air)
        self.assertEqual(weather.place.name, "Moscow")

    def test_unknown_city_falls_back_to_geocoding(self):
        api, session = make_api(
            **weather_routes(
                **{
                    WEATHER_URL: lambda params: (
                        http_error(404, "city not found") if "q" in params else FakeResponse(200, CURRENT_JSON)
                    ),
                    GEOCODING_URL: FakeResponse(200, GEOCODED),
                }
            )
        )
        weather = api.get_weather_by_city("Москва, Россия")

        self.assertEqual([url for url, _ in session.calls], [WEATHER_URL, GEOCODING_URL, WEATHER_URL])
        self.assertEqual(session.calls[1][1], {"q": "Москва, Россия", "limit": 1, "appid": KEY})
        self.assertEqual(session.calls[2][1], {"lat": 55.7507, "lon": 37.6178, **COMMON})
        self.assertEqual(weather.place.name, "Moscow", "the geocoded name is used for the second attempt")

    def test_unknown_city_is_reported_with_the_typed_name(self):
        api, session = make_api(**weather_routes(**{WEATHER_URL: http_error(404, "city not found")}))
        with self.assertRaises(CityNotFoundError) as caught:
            api.get_weather_by_city("Бла-бла-сити")
        self.assertEqual(caught.exception.city, "Бла-бла-сити")
        self.assertEqual(len(session.calls), 2, "the direct lookup and one geocoding attempt")

    def test_geocoded_name_that_still_fails_reports_the_typed_name(self):
        api, _ = make_api(
            **weather_routes(
                **{
                    WEATHER_URL: lambda params: (
                        http_error(404, "city not found") if "q" in params else http_error(404, "not found")
                    ),
                    GEOCODING_URL: FakeResponse(200, GEOCODED),
                }
            )
        )
        with self.assertRaises(CityNotFoundError) as caught:
            api.get_weather_by_city("Москва, Россия")
        self.assertEqual(caught.exception.city, "Москва, Россия")

    def test_empty_city_name_makes_no_request(self):
        api, session = make_api(**weather_routes())
        with self.assertRaises(CityNotFoundError):
            api.get_weather_by_city("   ")
        self.assertEqual(session.calls, [])

    def test_coordinates_are_validated_before_any_request(self):
        api, session = make_api(**weather_routes())
        for lat, lon in ((91, 10), (10, -181), (-91, 0)):
            for request in (api.get_weather_by_coordinates, api.get_forecast_by_coordinates, api.get_air_quality):
                with (
                    self.subTest(lat=lat, lon=lon, request=request.__name__),
                    self.assertRaises(InvalidCoordinatesError),
                ):
                    request(lat, lon)
        self.assertEqual(session.calls, [])


class ErrorMappingTests(unittest.TestCase):
    def test_invalid_key(self):
        api, _ = make_api(**weather_routes(**{WEATHER_URL: http_error(401, "Invalid API key.")}))
        with self.assertRaises(ApiKeyError):
            api.get_weather_by_city("Moscow")

    def test_rate_limit_and_server_errors(self):
        for status in (429, 500, 503):
            with self.subTest(status=status):
                api, _ = make_api(**weather_routes(**{WEATHER_URL: http_error(status, "oops")}))
                with self.assertRaises(ApiUnavailableError):
                    api.get_weather_by_city("Moscow")

    def test_timeout(self):
        api, _ = make_api(**weather_routes(**{WEATHER_URL: requests.Timeout("read timed out")}))
        with self.assertRaises(ApiUnavailableError):
            api.get_weather_by_city("Moscow")

    def test_network_error_never_leaks_the_api_key(self):
        # requests embeds the full URL — the query string with the key included — into connection errors.
        leak = requests.ConnectionError(f"Max retries exceeded with url: /data/2.5/weather?appid={KEY}")
        api, _ = make_api(**weather_routes(**{WEATHER_URL: leak}))
        with self.assertRaises(ApiUnavailableError) as caught:
            api.get_weather_by_city("Moscow")
        self.assertNotIn(KEY, str(caught.exception))
        self.assertIsNone(caught.exception.__cause__)
        self.assertTrue(caught.exception.__suppress_context__, "the original exception must not reach the logs")

    def test_non_json_body(self):
        api, _ = make_api(**weather_routes(**{WEATHER_URL: FakeResponse(200, None)}))
        with self.assertRaises(MalformedResponseError):
            api.get_weather_by_city("Moscow")

    def test_missing_required_field(self):
        broken = {key: value for key, value in CURRENT_JSON.items() if key != "main"}
        api, _ = make_api(**weather_routes(**{WEATHER_URL: FakeResponse(200, broken)}))
        with self.assertRaises(MalformedResponseError):
            api.get_weather_by_city("Moscow")


class ForecastTests(unittest.TestCase):
    def test_items_are_parsed(self):
        api, session = make_api(**{FORECAST_URL: FakeResponse(200, forecast_json(8))})
        forecast = api.get_forecast_by_city("Moscow")

        self.assertEqual(session.calls, [(FORECAST_URL, {"q": "Moscow", **COMMON})])
        self.assertEqual(forecast.place.name, "Moscow")
        self.assertEqual(forecast.utc_offset, 10_800)
        self.assertEqual(len(forecast.items), 8)
        first = forecast.items[0]
        self.assertEqual(first.time, forecast_json(1)["list"][0]["dt"])
        self.assertEqual(first.precipitation_chance, 80)
        self.assertEqual(first.condition.description, "небольшой дождь")
        self.assertEqual((first.temperature, first.humidity, first.wind_speed), (2.4, 70, 4.2))

    def test_city_fallback_through_geocoding(self):
        body = forecast_json(2)
        api, session = make_api(
            **{
                FORECAST_URL: lambda params: (
                    http_error(404, "city not found") if "q" in params else FakeResponse(200, body)
                ),
                GEOCODING_URL: FakeResponse(200, GEOCODED),
            }
        )
        forecast = api.get_forecast_by_city("Москва")
        self.assertEqual(session.calls[-1][1], {"lat": 55.7507, "lon": 37.6178, **COMMON})
        self.assertEqual(forecast.place.name, "Moscow")

    def test_coordinates_lookup(self):
        api, session = make_api(**{FORECAST_URL: FakeResponse(200, forecast_json(2))})
        forecast = api.get_forecast_by_coordinates(10.5, 20.25, label="Точка")
        self.assertEqual(session.calls, [(FORECAST_URL, {"lat": 10.5, "lon": 20.25, **COMMON})])
        self.assertEqual(forecast.place.name, "Точка")


class GeocodeTests(unittest.TestCase):
    def test_best_match(self):
        api, session = make_api(
            **{GEOCODING_URL: FakeResponse(200, [{"name": "Paris", "lat": 48.8566, "lon": 2.3522, "country": "FR"}])}
        )
        place = api.geocode(" Paris ")
        self.assertEqual(session.calls, [(GEOCODING_URL, {"q": "Paris", "limit": 1, "appid": KEY})])
        self.assertEqual(place, Place(name="Paris", country="FR", coordinates=Coordinates(48.8566, 2.3522)))

    def test_no_match_returns_none(self):
        api, _ = make_api(**{GEOCODING_URL: FakeResponse(200, [])})
        self.assertIsNone(api.geocode("Бла-бла-сити"))


class SessionTests(unittest.TestCase):
    def test_every_thread_gets_its_own_session(self):
        api = OpenWeatherAPI(KEY)
        sessions: dict[int, object] = {}
        barrier = threading.Barrier(2)

        def worker() -> None:
            sessions[threading.get_ident()] = api.session
            barrier.wait()

        threads = [threading.Thread(target=worker) for _ in range(2)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()

        self.assertEqual(len({id(session) for session in sessions.values()}), 2)
        self.assertIs(api.session, api.session, "stable within one thread")

    def test_injected_session_is_shared(self):
        session = FakeSession({})
        self.assertIs(OpenWeatherAPI(KEY, session=session).session, session)

    def test_key_falls_back_to_the_environment(self):
        with patch.dict(os.environ, {"OPENWEATHER_API_KEY": "from-env"}):
            self.assertEqual(OpenWeatherAPI().api_key, "from-env")


__all__ = [
    "CurrentWeatherTests",
    "ErrorMappingTests",
    "ForecastTests",
    "GeocodeTests",
    "SessionTests",
]
