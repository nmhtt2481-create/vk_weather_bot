"""Renders weather data as chat messages. Presentation only: no business logic, no I/O."""

from __future__ import annotations

import time
from datetime import UTC, datetime, timedelta, timezone
from statistics import mean
from typing import TYPE_CHECKING

from OpenWeatherAPI import AQI_LEVELS, CurrentWeather, Forecast, ForecastItem, Place, WeatherCondition
from services.texts import t

if TYPE_CHECKING:
    from services.weather_service import AirAnalysis

DIVIDER = "─" * 22
SECONDS_PER_DAY = 86_400
FORECAST_DAYS = 5
HOURS_AHEAD = 4

_CONDITION_EMOJI: dict[str, str] = {
    "01": "☀️",
    "02": "🌤",
    "03": "⛅",
    "04": "☁️",
    "09": "🌧",
    "10": "🌦",
    "11": "⛈",
    "13": "🌨",
    "50": "🌫",
}
_ID_RANGES: tuple[tuple[int, int, str], ...] = (
    (200, 299, "⛈"),
    (300, 399, "🌦"),
    (500, 599, "🌧"),
    (600, 699, "🌨"),
    (700, 799, "🌫"),
    (800, 800, "☀️"),
    (801, 801, "🌤"),
    (802, 802, "⛅"),
    (803, 804, "☁️"),
)
_POLLUTANTS: tuple[str, ...] = ("pm2_5", "pm10", "no2", "o3", "so2", "co", "nh3")
_MM_HG_PER_HPA = 0.750064


class WeatherFormatter:
    # ── reports ──────────────────────────────────────────────────────────

    def current(
        self,
        weather: CurrentWeather,
        *,
        analysis: AirAnalysis | None = None,
        extended: bool = False,
        by_point: bool = False,
    ) -> str:
        place = weather.place
        lines = [t("extended_title") if extended else t("weather_now_title")]
        if by_point:
            lines.append(t("point_line", place=place.name or t("your_location")))
            lines.append(
                t("coordinates_line", lat=_coordinate(place.coordinates.lat), lon=_coordinate(place.coordinates.lon))
            )
        else:
            lines.append(t("place_line", place=_titled(place)))
        lines += [
            DIVIDER,
            t(
                "condition_line",
                emoji=self.emoji(weather.condition),
                description=_capitalized(weather.condition.description),
            ),
            t("temperature_line", temp=temperature(weather.temperature), feels=temperature(weather.feels_like)),
            t("humidity_line", value=weather.humidity),
            self._wind_line(weather.wind_speed, weather.wind_direction, weather.wind_gust),
            t("cloudiness_line", value=weather.cloudiness),
            t("pressure_line", value=round(weather.pressure * _MM_HG_PER_HPA)),
        ]
        if weather.visibility is not None:
            lines.append(t("visibility_line", value=_kilometres(weather.visibility)))
        lines.append(t("observed_line", time=clock(weather.observed_at, weather.utc_offset)))
        if extended:
            lines += [DIVIDER, *self._extended_block(weather, analysis)]
        hint = "geo_hint" if by_point else "extended_hint" if extended else "current_hint"
        lines += [DIVIDER, t(hint)]
        return "\n".join(lines)

    def forecast(self, forecast: Forecast) -> str:
        offset = forecast.utc_offset
        today = _day_number(int(time.time()), offset)
        lines = [t("forecast_title"), t("place_line", place=_titled(forecast.place)), DIVIDER]
        for number, items in list(_group_by_day(forecast).items())[:FORECAST_DAYS]:
            midday = _midday_item(items, offset)
            lines += [
                t("day_line", day=_day_title(number, today, midday.time + offset)),
                t(
                    "day_condition_line",
                    emoji=self.emoji(midday.condition),
                    description=_capitalized(midday.condition.description),
                    chance=max(item.precipitation_chance for item in items),
                ),
                t(
                    "day_range_line",
                    low=degrees(min(item.temperature for item in items)),
                    high=degrees(max(item.temperature for item in items)),
                    wind=round(max(item.wind_speed for item in items)),
                    humidity=round(mean(item.humidity for item in items)),
                ),
                "",
            ]
        lines += [
            DIVIDER,
            t("next_hours_title"),
            self._hours_line(forecast.items[:HOURS_AHEAD], offset),
            DIVIDER,
            t("forecast_hint"),
        ]
        return "\n".join(lines)

    # ── blocks ──────────────────────────────────────────────────────────

    @staticmethod
    def _wind_line(speed: float, direction: int | None, gust: float | None) -> str:
        line = t("wind_line", speed=_trim(round(speed, 1)), word=_wind_word(speed))
        if direction is not None:
            line += f", {t(f'dir_{int((direction + 22.5) // 45) % 8}')}"
        if gust is not None:
            line += t("gust_suffix", gust=_trim(round(gust, 1)))
        return line

    @staticmethod
    def _extended_block(weather: CurrentWeather, analysis: AirAnalysis | None) -> list[str]:
        lines = []
        if weather.sunrise is not None:
            lines.append(t("sunrise_line", time=clock(weather.sunrise, weather.utc_offset)))
        if weather.sunset is not None:
            lines.append(t("sunset_line", time=clock(weather.sunset, weather.utc_offset)))
        if analysis is None:
            return [*lines, t("air_unavailable")]

        known = analysis.aqi in AQI_LEVELS
        lines.append(
            t(
                "air_line",
                level=AQI_LEVELS.get(analysis.aqi, "—"),
                aqi=analysis.aqi,
                verdict=t(f"aqi_{analysis.aqi}" if known else "aqi_unknown"),
            )
        )
        if analysis.excesses:
            details = " · ".join(
                t(
                    "excess_item",
                    name=t(f"pollutant_{excess.code}"),
                    degree=_excess_degree(excess.ratio),
                    value=_trim(excess.value),
                    limit=_trim(excess.limit),
                )
                for excess in analysis.excesses[:3]
            )
            lines.append(t("excess_line", details=details))
        lines.append(t(f"advice_{analysis.aqi}" if known else "advice_3"))
        values = " · ".join(
            f"{t(f'pollutant_{code}')} {_trim(getattr(weather.air, code, 0.0))}" for code in _POLLUTANTS
        )
        lines.append(t("pollutants_line", values=values))
        return lines

    def _hours_line(self, items: list[ForecastItem], offset: int) -> str:
        return " · ".join(
            t(
                "hour_item",
                time=clock(item.time, offset),
                emoji=self.emoji(item.condition),
                temp=degrees(item.temperature),
                chance=t("hour_chance", chance=item.precipitation_chance) if item.precipitation_chance >= 30 else "",
            )
            for item in items
        )

    # ── helpers ─────────────────────────────────────────────────────────

    @classmethod
    def emoji(cls, condition: WeatherCondition) -> str:
        """Emoji by OpenWeather icon code, with a fallback to the condition id."""
        code = condition.icon[:2]
        if code in _CONDITION_EMOJI:
            return "🌙" if condition.icon == "01n" else _CONDITION_EMOJI[code]
        for low, high, emoji in _ID_RANGES:
            if low <= condition.id <= high:
                return emoji
        return "🌡"


def _capitalized(description: str) -> str:
    return description.capitalize() or "—"


def _titled(place: Place) -> str:
    """City name followed by its flag: ``Москва 🇷🇺``."""
    code = (place.country or "").strip()
    flag = (
        "".join(chr(0x1F1E6 + ord(char) - ord("A")) for char in code.upper())
        if len(code) == 2 and code.isascii() and code.isalpha()
        else ""
    )
    return f"{place.name} {flag}".strip() or t("your_location")


def temperature(value: float) -> str:
    return f"{_signed(round(value))}°C"


def degrees(value: float) -> str:
    return f"{_signed(round(value))}°"


def _signed(value: int) -> str | int:
    """``+21`` / ``-3`` / ``0`` — never ``-0``."""
    return value if value == 0 else f"{value:+d}"


def clock(timestamp: int, utc_offset: int) -> str:
    """Wall-clock time at the place (Windows has no IANA tz database, so the UTC offset is used)."""
    return datetime.fromtimestamp(timestamp, tz=timezone(timedelta(seconds=utc_offset))).strftime("%H:%M")


def _wind_word(speed: float) -> str:
    if speed < 0.5:
        return t("wind_calm")
    if speed < 3.4:
        return t("wind_light")
    if speed < 8.0:
        return t("wind_moderate")
    if speed < 13.9:
        return t("wind_strong")
    if speed < 20.8:
        return t("wind_very_strong")
    return t("wind_storm")


def _excess_degree(ratio: float) -> str:
    if ratio < 1.5:
        return t("excess_slight")
    if ratio < 3:
        return t("excess_high")
    return t("excess_extreme")


def _trim(value: float) -> str:
    """``18.0`` → ``18``, ``18.24`` → ``18.2``."""
    return f"{value:.1f}".rstrip("0").rstrip(".")


def _kilometres(metres: int) -> str:
    return _trim(round(metres / 1000, 1))


def _coordinate(value: float) -> str:
    return f"{value:.4f}".rstrip("0").rstrip(".")


def _day_number(timestamp: int, utc_offset: int) -> int:
    return (timestamp + utc_offset) // SECONDS_PER_DAY


def _group_by_day(forecast: Forecast) -> dict[int, list[ForecastItem]]:
    days: dict[int, list[ForecastItem]] = {}
    for item in forecast.items:
        days.setdefault(_day_number(item.time, forecast.utc_offset), []).append(item)
    return days


def _midday_item(items: list[ForecastItem], utc_offset: int) -> ForecastItem:
    """The slot closest to noon describes the day best."""
    return min(items, key=lambda item: abs((item.time + utc_offset) % SECONDS_PER_DAY - 12 * 3600))


def _day_title(number: int, today: int, local_timestamp: int) -> str:
    if number == today:
        return t("today")
    if number == today + 1:
        return t("tomorrow")
    date = datetime.fromtimestamp(local_timestamp, tz=UTC)
    return f"{t(f'weekday_{date.weekday()}')}, {date.day} {t(f'month_{date.month}')}"


__all__ = ("WeatherFormatter",)
