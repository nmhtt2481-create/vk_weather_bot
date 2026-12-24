"""Custom dispatch rules (vkbottle ``ABCRule``) and the labeler factory shared by all handlers."""

from __future__ import annotations

from vkbottle import ABCRule
from vkbottle.bot import BotLabeler, Message
from vkbottle.dispatch.rules.base import FromUserRule

from keyboards.main_keyboard import ALIASES, RESERVED_WORDS, Btn, Cmd


def new_labeler() -> BotLabeler:
    """Every scenario module registers its handlers on such a labeler.

    ``auto_rules`` apply only to the labeler a handler was registered on, so the
    "users only" rule has to live here rather than on the bot's own labeler.
    """
    return BotLabeler(auto_rules=[FromUserRule(True)])  # no bot-to-bot loops in chats


class MenuCommand(ABCRule[Message]):
    """A menu command: the payload ``cmd`` of a pressed button, or its label / alias typed by hand."""

    def __init__(self, cmd: Cmd) -> None:
        self.cmd = cmd
        label = getattr(Btn, cmd.name, None)  # the button with the same name, e.g. Cmd.NOW ↔ Btn.NOW
        self.aliases = frozenset(word.casefold() for word in (label, *ALIASES.get(cmd, ()), cmd) if word)

    async def check(self, message: Message) -> bool:
        payload = message.get_payload_json()
        if isinstance(payload, dict) and "cmd" in payload:
            return payload["cmd"] == self.cmd  # a pressed button is identified by its payload, never by its label
        return message.text.strip().casefold() in self.aliases


class OtherInput(ABCRule[Message]):
    """A message that is neither a menu command nor a location: city names, coordinates and
    everything else the user types. Buttons and locations always reach their own handlers first."""

    async def check(self, message: Message) -> bool:
        if message.geo is not None:
            return False
        payload = message.get_payload_json()
        if isinstance(payload, dict) and "cmd" in payload:
            return False
        return message.text.strip().casefold() not in RESERVED_WORDS


__all__ = ["MenuCommand", "OtherInput", "new_labeler"]
