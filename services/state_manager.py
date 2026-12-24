"""FSM of the bot: states and a thin facade over vkbottle's ``StateDispenser``.

Handlers never touch the dispenser directly — they go through :class:`StateManager`,
which keeps the state set in ``CtxStorage`` exactly like the weather service.
"""

from __future__ import annotations

from typing import Any

from vkbottle import ABCStateDispenser, BaseStateGroup, CtxStorage

_KEY = "state_manager"


class BotState(BaseStateGroup):
    """FSM states. Member names follow the specification, values are its scenario names."""

    MAIN_MENU = "main_menu"
    WAITING_CITY = "awaiting_city_weather"
    WAITING_FORECAST_CITY = "awaiting_city_forecast"
    WAITING_GEO = "awaiting_geo_location"
    WAITING_EXTENDED = "awaiting_extended_city"


class StateManager:
    def __init__(self, dispenser: ABCStateDispenser) -> None:
        self.dispenser = dispenser

    async def set(self, peer_id: int, state: BotState, **payload: Any) -> None:
        await self.dispenser.set(peer_id, state, **payload)

    async def current(self, peer_id: int) -> BotState | None:
        peer = await self.dispenser.get(peer_id)
        return _to_state(peer.state) if peer else None

    async def previous(self, peer_id: int) -> BotState:
        """Where «Назад» leads: the state saved on entry (``back=``), or the main menu."""
        peer = await self.dispenser.get(peer_id)
        state = _to_state(peer.payload.get("back")) if peer else None
        return state or BotState.MAIN_MENU


def _to_state(value: object) -> BotState | None:
    """``"BotState:awaiting_city_weather"`` (stored state) and ``"awaiting_city_weather"`` both work."""
    if not isinstance(value, str):
        return None
    try:
        return BotState(value.rsplit(":", 1)[-1])
    except ValueError:
        return None


def bind_state_manager(manager: StateManager) -> None:
    CtxStorage().set(_KEY, manager)


def get_state_manager() -> StateManager:
    manager = CtxStorage().get(_KEY)
    if manager is None:
        raise RuntimeError("StateManager is not bound — create VKWeatherBot first")
    return manager


__all__ = ("BotState", "StateManager", "bind_state_manager", "get_state_manager")
