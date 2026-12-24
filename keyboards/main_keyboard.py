"""Main menu: payload commands, button labels, typed aliases and the keyboard itself."""

from __future__ import annotations

import json
from enum import StrEnum
from typing import Any

from vkbottle import Keyboard, KeyboardButtonColor, Text

MAX_PAYLOAD_BYTES = 255  # VK limit for a single button payload


class Cmd(StrEnum):
    """``cmd`` value of a button payload — the single source of truth for routing."""

    HOME = "home"
    BACK = "back"
    NOW = "now"
    FORECAST = "forecast"
    GEO = "geo"
    EXTENDED = "extended"
    HELP = "help"
    GEO_LOCATION = "geo_location"  # the location button sends a geo message with this payload
    CB_NOW = "cb_now"  # inline (callback) buttons under a report
    CB_FORECAST = "cb_forecast"
    CB_EXTENDED = "cb_extended"


class Btn(StrEnum):
    HOME = "🏠 Главное меню"
    BACK = "⬅️ Назад"
    NOW = "🌤 Погода сейчас"
    FORECAST = "📅 Прогноз 5 дней"
    GEO = "📍 Геолокация"
    EXTENDED = "🌫 Расширенный режим"
    HELP = "ℹ️ Помощь"


ALIASES: dict[str, tuple[str, ...]] = {
    Cmd.HOME: ("меню", "menu", "start", "/start", "начать", "главное меню", "домой"),
    Cmd.BACK: ("назад", "back"),
    Cmd.NOW: ("погода", "погода сейчас"),
    Cmd.FORECAST: ("прогноз", "прогноз погоды", "прогноз на 5 дней"),
    Cmd.GEO: ("геолокация", "локация", "где я"),
    Cmd.EXTENDED: ("расширенный режим", "подробно"),
    Cmd.HELP: ("помощь", "help", "инструкция", "справка"),
}

# Texts that must never be mistaken for a city name or coordinates.
RESERVED_WORDS: frozenset[str] = frozenset(
    {label.casefold() for label in Btn} | {alias.casefold() for aliases in ALIASES.values() for alias in aliases}
)


def payload(cmd: str, **data: Any) -> str:
    """VK accepts a button payload only as a JSON string, so it is serialized here."""
    return json.dumps({"cmd": cmd, **data}, ensure_ascii=False, separators=(",", ":"))


def fits_payload(text: str) -> bool:
    return len(text.encode("utf-8")) <= MAX_PAYLOAD_BYTES


def main_keyboard() -> str:
    keyboard = Keyboard(one_time=False, inline=False)
    keyboard.row().add(Text(Btn.NOW, payload(Cmd.NOW)), KeyboardButtonColor.PRIMARY)
    keyboard.row().add(Text(Btn.FORECAST, payload(Cmd.FORECAST)), KeyboardButtonColor.SECONDARY).add(
        Text(Btn.GEO, payload(Cmd.GEO)), KeyboardButtonColor.POSITIVE
    )
    keyboard.row().add(Text(Btn.EXTENDED, payload(Cmd.EXTENDED)), KeyboardButtonColor.SECONDARY).add(
        Text(Btn.HELP, payload(Cmd.HELP)), KeyboardButtonColor.SECONDARY
    )
    return keyboard.get_json()


__all__ = ("ALIASES", "MAX_PAYLOAD_BYTES", "RESERVED_WORDS", "Btn", "Cmd", "fits_payload", "main_keyboard", "payload")
