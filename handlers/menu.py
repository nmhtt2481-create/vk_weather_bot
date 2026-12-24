"""Global navigation: start, main menu, «Назад» and the fallback for input no scenario claims."""

from __future__ import annotations

from collections.abc import Awaitable, Callable

from vkbottle.bot import Message
from vkbottle.dispatch.rules.base import PayloadContainsRule, StateRule

from handlers.forecast import enter_forecast_flow
from handlers.geo import enter_geo_flow
from handlers.rules import MenuCommand, OtherInput, new_labeler
from handlers.weather import enter_current_flow, enter_extended_flow
from keyboards.main_keyboard import Cmd, main_keyboard
from services.state_manager import BotState, get_state_manager
from services.texts import t

bl = new_labeler()
# Loaded last: its handler must only see what no scenario has claimed.
fallback = new_labeler()

# Screens «Назад» can return to. A new state only has to be registered here.
_SCREENS: dict[BotState, Callable[[Message], Awaitable[None]]] = {}


async def show_main_menu(message: Message) -> None:
    await get_state_manager().set(message.peer_id, BotState.MAIN_MENU)
    await message.answer(t("main_menu"), keyboard=main_keyboard())


# VK's own «Начать» button sends the text "Start" with the payload {"command": "start"}.
@bl.message(MenuCommand(Cmd.HOME) | PayloadContainsRule({"command": "start"}))
async def home(message: Message) -> None:
    await show_main_menu(message)


@bl.message(MenuCommand(Cmd.BACK))
async def back(message: Message) -> None:
    target = await get_state_manager().previous(message.peer_id)
    await _SCREENS[target](message)


# No state (a new user) and MAIN_MENU both mean "the main menu is on the screen".
@fallback.message(OtherInput(), StateRule(None) | StateRule(BotState.MAIN_MENU))
async def unknown_input(message: Message) -> None:
    await message.answer(t("not_understood"), keyboard=main_keyboard())


_SCREENS.update(
    {
        BotState.MAIN_MENU: show_main_menu,
        BotState.WAITING_CITY: enter_current_flow,
        BotState.WAITING_FORECAST_CITY: enter_forecast_flow,
        BotState.WAITING_GEO: enter_geo_flow,
        BotState.WAITING_EXTENDED: enter_extended_flow,
    }
)
