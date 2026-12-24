"""Application assembly: settings, dependency wiring, error handling and start-up checks."""

from __future__ import annotations

import asyncio
import logging
import math
import os
import sys
from copy import copy
from dataclasses import dataclass
from logging.handlers import RotatingFileHandler
from pathlib import Path

from dotenv import load_dotenv
from vkbottle import ABCAPI, APIAuthError, VKAPIError
from vkbottle.bot import Bot, BotLabeler, Message, MessageEvent
from vkbottle.dispatch.middlewares import BaseMiddleware
from vkbottle.exception_factory import ErrorHandler

from keyboards.navigation_keyboard import navigation_keyboard
from OpenWeatherAPI import (
    ApiKeyError,
    ApiUnavailableError,
    CityNotFoundError,
    InvalidCoordinatesError,
    OpenWeatherAPI,
    OpenWeatherError,
)
from services.formatter import WeatherFormatter
from services.state_manager import StateManager, bind_state_manager
from services.texts import configure_texts, t
from services.weather_service import WeatherService, bind_weather_service

logger = logging.getLogger("vk_weather_bot")
PROJECT_ROOT = Path(__file__).resolve().parent
PLACEHOLDER_PREFIX = "your_"
EVENT = Message | MessageEvent


class ConfigurationError(RuntimeError):
    """A value from the environment is missing or invalid."""


class StartupError(RuntimeError):
    """The bot must not start (bad token, unreachable API); the message is shown to the operator."""


@dataclass(frozen=True, slots=True)
class Settings:
    """Everything the bot reads from the environment (``.env``)."""

    vk_token: str
    openweather_api_key: str
    lang: str = "ru"
    http_timeout: float = 10.0
    log_level: str = "INFO"
    log_file: str = "logs/bot.log"  # empty string disables the file

    @classmethod
    def load(cls) -> Settings:
        load_dotenv(PROJECT_ROOT / ".env")

        level = os.getenv("LOG_LEVEL", "INFO").strip().upper()
        if not isinstance(getattr(logging, level, None), int):
            raise ConfigurationError(f"LOG_LEVEL must be a logging level such as INFO or DEBUG, got {level!r}")

        raw_timeout = os.getenv("HTTP_TIMEOUT", "10").strip()
        try:
            timeout = float(raw_timeout)
        except ValueError:
            timeout = 0.0
        if not math.isfinite(timeout) or timeout <= 0:
            raise ConfigurationError(f"HTTP_TIMEOUT must be a positive number of seconds, got {raw_timeout!r}")

        return cls(
            vk_token=_required("VK_BOT_TOKEN"),
            openweather_api_key=_required("OPENWEATHER_API_KEY"),
            lang=os.getenv("OPENWEATHER_LANG", "ru").strip().lower() or "ru",
            http_timeout=timeout,
            log_level=level,
            log_file=os.getenv("LOG_FILE", "logs/bot.log").strip(),
        )


def _required(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value or value.startswith(PLACEHOLDER_PREFIX):
        raise ConfigurationError(f"{name} is not set — paste a real value into {PROJECT_ROOT / '.env'}")
    return value


class VKWeatherBot:
    """Owns every part of the application and wires them together."""

    name = "VK Weather Bot"

    def __init__(
        self,
        settings: Settings,
        *,
        vk_api: ABCAPI | None = None,
        openweather: OpenWeatherAPI | None = None,
    ) -> None:
        self.settings = settings
        configure_texts(settings.lang)

        error_handler = ErrorHandler(redirect_arguments=True)
        self.bot = Bot(
            token=None if vk_api else settings.vk_token,
            api=vk_api,
            labeler=BotLabeler(error_handler=error_handler),
            error_handler=error_handler,
        )
        self.openweather = openweather or OpenWeatherAPI(
            settings.openweather_api_key, lang=settings.lang, timeout=settings.http_timeout
        )
        self.weather = WeatherService(self.openweather, WeatherFormatter())
        self.states = StateManager(self.bot.state_dispenser)

        bind_weather_service(self.weather)
        bind_state_manager(self.states)

    @classmethod
    def from_env(cls) -> VKWeatherBot:
        return cls(Settings.load())

    # ── wiring, called from main.py ──────────────────────────────────────

    def setup_logging(self) -> None:
        for stream in (sys.stdout, sys.stderr):  # emoji-safe output in Windows consoles
            if hasattr(stream, "reconfigure"):
                stream.reconfigure(encoding="utf-8", errors="backslashreplace")

        handlers: list[logging.Handler] = [logging.StreamHandler(sys.stdout)]
        if self.settings.log_file:
            path = PROJECT_ROOT / self.settings.log_file
            path.parent.mkdir(parents=True, exist_ok=True)
            handlers.append(RotatingFileHandler(path, maxBytes=2_000_000, backupCount=3, encoding="utf-8"))
        logging.basicConfig(
            level=self.settings.log_level,
            format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
            handlers=handlers,
            force=True,
        )
        vkbottle_logger = logging.getLogger("vkbottle")
        vkbottle_logger.handlers.clear()  # its own stderr handler would duplicate every record
        vkbottle_logger.setLevel(logging.WARNING)

    def register_middleware(self, middleware: type[BaseMiddleware]) -> None:
        self.bot.labeler.message_view.register_middleware(middleware)

    def register_handlers(self, *labelers: BotLabeler) -> None:
        for labeler in labelers:
            # ``load`` re-points the labeler it is given at this bot, so a copy is passed:
            # the module-level labelers stay pristine and can be wired into another bot.
            self.bot.labeler.load(copy(labeler))

    def register_error_handlers(self) -> None:
        """Exceptions raised in handlers turn into user messages here, so handlers carry no try/except.

        vkbottle calls a handler as ``handler(error, event, **context)`` — or as ``handler(error)``
        when there is no event (the polling loop, an event it could not parse). Hence ``*args``
        in every signature: a default value for ``event`` would collide with vkbottle's own
        argument forwarding.
        """
        errors = self.bot.error_handler

        @errors.register_error_handler(CityNotFoundError)
        async def city_not_found(error: CityNotFoundError, *args: EVENT) -> None:
            event = _first(args)
            logger.info("City not found: %s", error)
            typed = error.city or (event.text.strip() if isinstance(event, Message) else "")
            await _say(event, t("city_not_found", city=typed or "…"), navigation_keyboard())

        @errors.register_error_handler(InvalidCoordinatesError)
        async def invalid_coordinates(error: InvalidCoordinatesError, *args: EVENT) -> None:
            logger.info("Bad coordinates: %s", error)
            await _say(_first(args), t("invalid_coordinates"), navigation_keyboard())

        @errors.register_error_handler(ApiUnavailableError)
        async def api_unavailable(error: ApiUnavailableError, *args: EVENT) -> None:
            logger.error("OpenWeatherMap is unavailable: %s", error)
            await _say(_first(args), t("api_unavailable"))

        @errors.register_error_handler(ApiKeyError)
        async def api_key_error(error: ApiKeyError, *args: EVENT) -> None:
            logger.error("OpenWeatherMap rejected OPENWEATHER_API_KEY (%s) — fix it in .env", error)
            await _say(_first(args), t("api_unavailable"))

        @errors.register_error_handler(VKAPIError)
        async def vk_api_error(error: VKAPIError, *_: EVENT) -> None:
            # 901 = the user blocked the bot, 913/914 = message limits — answering again makes it worse.
            logger.warning("VK API error while handling an event: %r", error)

        @errors.register_undefined_error_handler
        async def unexpected_error(error: Exception, *args: EVENT) -> None:
            logger.error("Unhandled error", exc_info=error)
            await _say(_first(args), t("unexpected_error"))

    # ── run ──────────────────────────────────────────────────────────────

    def run(self) -> None:
        logger.info("Starting %s (log level %s)…", self.name, self.settings.log_level)
        try:
            asyncio.run(self._main())
        except StartupError as error:
            logger.error("%s", error)
            raise SystemExit(1) from None
        except KeyboardInterrupt:
            pass  # asyncio.run has already cancelled the main task; the HTTP session is closed in _main
        except Exception:
            logger.exception("%s stopped because of an unexpected error", self.name)
            raise SystemExit(1) from None
        logger.info("%s stopped", self.name)

    async def _main(self) -> None:
        """The whole life of the bot in one event loop.

        The checks run before the polling starts, so a rejected token ends the process cleanly.
        They cannot run in a loop of their own: the HTTP session vkbottle keeps is bound to the
        event loop it was created in.
        """
        try:
            await self._check_vk()
            await self._check_openweather()
            await self.bot.run_polling()
        finally:
            await self._close_http()

    async def _close_http(self) -> None:
        http_client = getattr(self.bot.api, "http_client", None)
        if http_client is not None:
            await http_client.close()

    async def _check_vk(self) -> None:
        try:
            response = (await self.bot.api.request("groups.getById", {}))["response"]
        except APIAuthError:
            raise StartupError(
                "VK rejected VK_BOT_TOKEN. Create a community access token "
                "in Settings → API usage → Access tokens and paste it into .env."
            ) from None
        except VKAPIError as error:
            raise StartupError(f"VK API answered with an error: {error!r}") from None
        except Exception as error:
            raise StartupError(
                f"VK API is unreachable ({type(error).__name__}). Check the network connection."
            ) from None

        groups = response.get("groups") if isinstance(response, dict) else response
        if not groups:
            raise StartupError("VK_BOT_TOKEN does not belong to a community. A community token is required.")
        group_id = int(groups[0]["id"])
        logger.info("Authorized as «%s» (id=%s)", groups[0].get("name"), group_id)
        await self._check_long_poll(group_id)

    async def _check_long_poll(self, group_id: int) -> None:
        settings = (await self.bot.api.request("groups.getLongPollSettings", {"group_id": group_id}))["response"]
        if not settings.get("is_enabled"):
            logger.warning(
                "Long Poll API is disabled for the community — no messages will arrive. "
                "Enable it in Settings → API usage → Long Poll API."
            )
            return
        events = settings.get("events") or {}
        missing = [name for name in ("message_new", "message_event") if not events.get(name)]
        if missing:
            logger.warning(
                "Long Poll events %s are disabled — enable them in the community settings "
                "(inline buttons need message_event).",
                ", ".join(missing),
            )

    async def _check_openweather(self) -> None:
        try:
            await asyncio.to_thread(self.openweather.geocode, "Moscow")
        except ApiKeyError:
            logger.error("OpenWeatherMap rejected OPENWEATHER_API_KEY — weather requests will fail until it is fixed.")
        except OpenWeatherError as error:
            logger.warning("OpenWeatherMap is unavailable at start: %s", error)


def _first(args: tuple[EVENT, ...]) -> EVENT | None:
    """``handle(error, message, **context)`` passes the event, ``handle(error)`` passes nothing."""
    return args[0] if args else None


async def _say(event: EVENT | None, text: str, keyboard: str | None = None) -> None:
    """Answers with whatever the event type allows. Never raises, so error handling cannot loop."""
    if event is None:
        return  # the error did not come from a user's event — there is nobody to answer
    try:
        if isinstance(event, Message):
            await event.answer(text, keyboard=keyboard)
        elif isinstance(event, MessageEvent):
            await event.send_message(text, keyboard=keyboard)
    except VKAPIError as error:
        logger.warning("Could not answer peer %s: %r", getattr(event, "peer_id", "?"), error)
    except Exception:
        logger.exception("Could not answer peer %s", getattr(event, "peer_id", "?"))


__all__ = ("ConfigurationError", "Settings", "StartupError", "VKWeatherBot")
