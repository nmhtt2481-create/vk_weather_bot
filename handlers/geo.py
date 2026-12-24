"""«Геолокация»: a VK location attachment (``message.geo``) or coordinates typed by hand."""

from __future__ import annotations

from vkbottle.bot import Message
from vkbottle.dispatch.rules.base import GeoRule
from vkbottle_types.objects import BaseGeo

from handlers.rules import MenuCommand, OtherInput, new_labeler
from keyboards.main_keyboard import Cmd
from keyboards.navigation_keyboard import geo_keyboard, navigation_keyboard
from services.state_manager import BotState, get_state_manager
from services.texts import t
from services.weather_service import WeatherService, get_weather_service

bl = new_labeler()

# States in which free-form text means a city; from any other screen a location switches to the plain weather.
_CITY_STATES = frozenset({BotState.WAITING_CITY, BotState.WAITING_FORECAST_CITY, BotState.WAITING_EXTENDED})


async def enter_geo_flow(message: Message) -> None:
    await get_state_manager().set(message.peer_id, BotState.WAITING_GEO)
    await message.answer(t("enter_geo"), keyboard=geo_keyboard())


# ── button ─────────────────────────────────────────────────────────────────


@bl.message(MenuCommand(Cmd.GEO))
async def geo_button(message: Message) -> None:
    await enter_geo_flow(message)


# ── location attachment, accepted in any state ─────────────────────────────


@bl.message(GeoRule())
async def geo_received(message: Message) -> None:
    coordinates = message.geo.coordinates if message.geo else None
    if coordinates is None:
        await message.answer(t("geo_unreadable"), keyboard=navigation_keyboard())
        return
    states = get_state_manager()
    # A location answers the question that is on the screen: the extended report stays extended.
    mode = await states.current(message.peer_id)
    if mode not in _CITY_STATES:
        mode = BotState.WAITING_CITY
    answer = await get_weather_service().current_by_coordinates(
        coordinates.latitude,
        coordinates.longitude,
        label=_place_label(message.geo),
        extended=mode is BotState.WAITING_EXTENDED,
    )
    await states.set(message.peer_id, mode)  # a city typed next continues the same scenario
    await message.answer(answer.text, keyboard=answer.keyboard)


def _place_label(geo: BaseGeo) -> str | None:
    """What VK knows about the shared point: city, place title or address."""
    place = geo.place
    if place is None:
        return None
    label = getattr(place, "city", None) or place.title or place.address or ""
    return label.strip() or None


# ── state: coordinates typed by hand (the fallback when a location cannot be sent) ──


@bl.message(OtherInput(), state=BotState.WAITING_GEO)
async def waiting_for_geo(message: Message) -> None:
    text = message.text.strip()
    if not text:
        await message.answer(t("geo_needed"), keyboard=navigation_keyboard())
        return
    lat, lon = WeatherService.parse_coordinates(text)
    answer = await get_weather_service().current_by_coordinates(lat, lon)
    await get_state_manager().set(message.peer_id, BotState.WAITING_CITY)
    await message.answer(answer.text, keyboard=answer.keyboard)
