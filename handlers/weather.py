"""«Погода сейчас» and «Расширенный режим»: button → city prompt → report, plus inline follow-ups.

One handler per state: the dispatcher keeps checking the following handlers after one of
them raised, so a second catch-all for the same state would answer twice on an error.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

from vkbottle import GroupEventType
from vkbottle.bot import Message, MessageEvent

from handlers.rules import MenuCommand, OtherInput, new_labeler
from keyboards.main_keyboard import Cmd
from keyboards.navigation_keyboard import navigation_keyboard
from services.state_manager import BotState, get_state_manager
from services.texts import t
from services.weather_service import PlaceRef, get_weather_service

bl = new_labeler()

# Messages and inline events both send a (text, keyboard) pair.
Sender = Callable[..., Awaitable[Any]]


async def enter_current_flow(message: Message) -> None:
    await ask_for_city(message.answer, message.peer_id, BotState.WAITING_CITY, t("enter_city_now"))


async def enter_extended_flow(message: Message) -> None:
    await ask_for_city(message.answer, message.peer_id, BotState.WAITING_EXTENDED, t("enter_city_extended"))


async def ask_for_city(send: Sender, peer_id: int, state: BotState, prompt: str) -> None:
    """Switches the peer into ``state`` and shows the city prompt; works for messages and inline events alike."""
    await get_state_manager().set(peer_id, state)
    await send(prompt, keyboard=navigation_keyboard())


# ── buttons ─────────────────────────────────────────────────────────────────


@bl.message(MenuCommand(Cmd.NOW))
async def current_button(message: Message) -> None:
    await enter_current_flow(message)


@bl.message(MenuCommand(Cmd.EXTENDED))
async def extended_button(message: Message) -> None:
    await enter_extended_flow(message)


# ── states: a city name is expected ─────────────────────────────────────────


@bl.message(OtherInput(), state=BotState.WAITING_CITY)
async def waiting_for_city(message: Message) -> None:
    await _city_report(message, extended=False)


@bl.message(OtherInput(), state=BotState.WAITING_EXTENDED)
async def waiting_for_extended_city(message: Message) -> None:
    await _city_report(message, extended=True)


async def _city_report(message: Message, *, extended: bool) -> None:
    if not message.text.strip():  # a sticker, a photo, a voice message…
        await message.answer(t("city_text_only"), keyboard=navigation_keyboard())
        return
    answer = await get_weather_service().current_by_city(message.text, extended=extended)
    await message.answer(answer.text, keyboard=answer.keyboard)


# ── inline buttons under a report ──────────────────────────────────────────


@bl.raw_event(GroupEventType.MESSAGE_EVENT, MessageEvent, payload_contains={"cmd": Cmd.CB_NOW})
async def current_follow_up(event: MessageEvent) -> None:
    await _follow_up(event, BotState.WAITING_CITY, t("enter_city_now"), extended=False)


@bl.raw_event(GroupEventType.MESSAGE_EVENT, MessageEvent, payload_contains={"cmd": Cmd.CB_EXTENDED})
async def extended_follow_up(event: MessageEvent) -> None:
    await _follow_up(event, BotState.WAITING_EXTENDED, t("enter_city_extended"), extended=True)


async def _follow_up(event: MessageEvent, state: BotState, prompt: str, **request: Any) -> None:
    await event.send_empty_answer()  # stops the spinner on the pressed button
    reference = PlaceRef.from_payload(event.payload)
    if reference is None:  # the place did not fit into the payload — ask for it instead
        await ask_for_city(event.send_message, event.peer_id, state, prompt)
        return
    answer = await get_weather_service().current(reference, **request)
    await get_state_manager().set(event.peer_id, state)  # a city typed next continues the same scenario
    await event.send_message(answer.text, keyboard=answer.keyboard)
