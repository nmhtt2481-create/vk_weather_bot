"""Inline keyboards attached to a report."""

from __future__ import annotations

from collections.abc import Iterable

from vkbottle import Callback, Keyboard, OpenLink

from keyboards.main_keyboard import Btn, Cmd, fits_payload, payload

MAP_URL = "https://www.openstreetmap.org/?mlat={lat}&mlon={lon}#map=10/{lat}/{lon}"

_ACTIONS: tuple[tuple[str, str], ...] = (
    (Cmd.CB_FORECAST, Btn.FORECAST),
    (Cmd.CB_EXTENDED, Btn.EXTENDED),
    (Cmd.CB_NOW, Btn.NOW),
)


def actions_keyboard(
    *,
    city: str | None = None,
    lat: float | None = None,
    lon: float | None = None,
    skip: Iterable[str] = (),
) -> str | None:
    """Buttons that switch the report type for the same place; ``skip`` hides the ones already shown."""
    if city:
        target: dict[str, float | int | str] = {"city": city}
    elif lat is not None and lon is not None:
        target = {"lat": round(lat, 4), "lon": round(lon, 4)}
    else:
        return None

    hidden = set(skip)
    buttons = []
    for cmd, label in _ACTIONS:
        if cmd in hidden:
            continue
        data = payload(cmd, **target)
        if fits_payload(data):
            buttons.append(Callback(label, data))

    keyboard = Keyboard(inline=True)
    for start in range(0, len(buttons), 2):
        keyboard.row()
        for button in buttons[start : start + 2]:
            keyboard.add(button)
    if "lat" in target:
        keyboard.row().add(OpenLink(MAP_URL.format(**target), "🗺 Открыть карту"))
    return keyboard.get_json() if keyboard.buttons else None


__all__ = ("actions_keyboard",)
