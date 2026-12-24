"""Navigation keyboards attached to every secondary screen."""

from __future__ import annotations

from vkbottle import Keyboard, KeyboardButtonColor, Location, OpenLink, Text

from keyboards.main_keyboard import Btn, Cmd, payload

OPENWEATHER_URL = "https://openweathermap.org/"
OPENSTREETMAP_URL = "https://www.openstreetmap.org/"


def _add_navigation(keyboard: Keyboard) -> None:
    """The «Назад» / «Главное меню» row shared by every secondary screen."""
    keyboard.row().add(Text(Btn.BACK, payload(Cmd.BACK)), KeyboardButtonColor.SECONDARY).add(
        Text(Btn.HOME, payload(Cmd.HOME)), KeyboardButtonColor.PRIMARY
    )


def navigation_keyboard() -> str:
    keyboard = Keyboard(one_time=False, inline=False)
    _add_navigation(keyboard)
    return keyboard.get_json()


def geo_keyboard() -> str:
    """Navigation plus the ``location`` button (VK keyboard action type ``location``)."""
    keyboard = Keyboard(one_time=False, inline=False)
    keyboard.row().add(Location(payload(Cmd.GEO_LOCATION)))
    _add_navigation(keyboard)
    return keyboard.get_json()


def help_keyboard() -> str:
    keyboard = Keyboard(one_time=False, inline=False)
    keyboard.row().add(OpenLink(OPENWEATHER_URL, "🌐 OpenWeatherMap"))
    keyboard.row().add(OpenLink(OPENSTREETMAP_URL, "🗺 Найти координаты на карте"))
    _add_navigation(keyboard)
    return keyboard.get_json()


__all__ = ("geo_keyboard", "help_keyboard", "navigation_keyboard")
