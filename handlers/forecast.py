"""«Прогноз 5 дней»: button → city prompt → forecast, plus the inline follow-up."""

from __future__ import annotations

from vkbottle import GroupEventType
from vkbottle.bot import Message, MessageEvent

from handlers.rules import MenuCommand, OtherInput, new_labeler
from handlers.weather import ask_for_city
from keyboards.main_keyboard import Cmd
from keyboards.navigation_keyboard import navigation_keyboard
from services.state_manager import BotState, get_state_manager
from services.texts import t
from services.weather_service import PlaceRef, get_weather_service

bl = new_labeler()


async def enter_forecast_flow(message: Message) -> None:
    await ask_for_city(message.answer, message.peer_id, BotState.WAITING_FORECAST_CITY, t("enter_city_forecast"))


# ── button ─────────────────────────────────────────────────────────────────


@bl.message(MenuCommand(Cmd.FORECAST))
async def forecast_button(message: Message) -> None:
    await enter_forecast_flow(message)


# ── state: a city name is expected ─────────────────────────────────────────


@bl.message(OtherInput(), state=BotState.WAITING_FORECAST_CITY)
async def waiting_for_forecast_city(message: Message) -> None:
    if not message.text.strip():
        await message.answer(t("city_text_only"), keyboard=navigation_keyboard())
        return
    answer = await get_weather_service().forecast_by_city(message.text)
    await message.answer(answer.text, keyboard=answer.keyboard)


# ── inline button under a report ───────────────────────────────────────────


@bl.raw_event(GroupEventType.MESSAGE_EVENT, MessageEvent, payload_contains={"cmd": Cmd.CB_FORECAST})
async def forecast_follow_up(event: MessageEvent) -> None:
    await event.send_empty_answer()  # stops the spinner on the pressed button
    reference = PlaceRef.from_payload(event.payload)
    if reference is None:  # the place did not fit into the payload — ask for it instead
        await ask_for_city(event.send_message, event.peer_id, BotState.WAITING_FORECAST_CITY, t("enter_city_forecast"))
        return
    answer = await get_weather_service().forecast(reference)
    await get_state_manager().set(
        event.peer_id, BotState.WAITING_FORECAST_CITY
    )  # a city typed next continues the scenario
    await event.send_message(answer.text, keyboard=answer.keyboard)
