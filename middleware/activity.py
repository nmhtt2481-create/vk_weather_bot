"""Request log and the «typing…» status shown while the bot is working on an answer."""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Iterable

from vkbottle.bot import Message
from vkbottle.dispatch.middlewares import BaseMiddleware

logger = logging.getLogger("vk_weather_bot.activity")

TYPING = "typing"
MAX_LOGGED_TEXT = 60

# asyncio keeps no reference to running tasks; without one the task may be garbage-collected midway.
_TYPING_TASKS: set[asyncio.Task[None]] = set()


class MessageActivityMiddleware(BaseMiddleware[Message]):
    async def pre(self) -> None:
        message = self.event
        self._started = time.monotonic()
        state = message.state_peer.state if message.state_peer else "-"
        logger.info("← peer=%s user=%s state=%s %s", message.peer_id, message.from_id, state, _describe(message))
        task = asyncio.create_task(self._show_typing(message))
        _TYPING_TASKS.add(task)
        task.add_done_callback(_TYPING_TASKS.discard)

    async def post(self) -> None:
        elapsed = (time.monotonic() - self._started) * 1000
        # A handler that raised is not listed either — it did not complete; the error handler logs the cause.
        outcome = ", ".join(_names(self.handlers)) or "no handler completed"
        logger.info("→ peer=%s %s in %.0f ms", self.event.peer_id, outcome, elapsed)

    @staticmethod
    async def _show_typing(message: Message) -> None:
        try:
            await message.ctx_api.messages.set_activity(type=TYPING, peer_id=message.peer_id)
        except Exception:  # the status is cosmetic — it must never break message handling
            logger.debug("Typing status was not shown", exc_info=True)


def _names(handlers: Iterable[object]) -> list[str]:
    return [getattr(getattr(handler, "handler", handler), "__name__", repr(handler)) for handler in handlers]


def _describe(message: Message) -> str:
    """Short message summary for the log; coordinates are never written to it."""
    if message.geo is not None:
        return "[geo]"
    text = message.text.strip()
    if text:
        return repr(text[:MAX_LOGGED_TEXT])
    attachments = ",".join(attachment.type.value for attachment in message.attachments or [])
    return f"[{attachments}]" if attachments else "[empty]"


__all__ = ("MessageActivityMiddleware",)
