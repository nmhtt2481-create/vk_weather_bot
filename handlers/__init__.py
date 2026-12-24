"""User scenarios. ``LABELERS`` is the order in which the modules are loaded into the bot."""

from handlers import forecast, geo, help, menu, weather

# Navigation first, the fallback last: handlers are checked in this order.
LABELERS = (menu.bl, weather.bl, forecast.bl, geo.bl, help.bl, menu.fallback)

__all__ = ("LABELERS",)
