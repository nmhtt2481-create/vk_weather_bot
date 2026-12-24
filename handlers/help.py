"""«Помощь»: what the bot can do and how to address it."""

from __future__ import annotations

from vkbottle.bot import Message

from handlers.rules import MenuCommand, new_labeler
from keyboards.main_keyboard import Cmd
from keyboards.navigation_keyboard import help_keyboard
from services.texts import t

bl = new_labeler()


@bl.message(MenuCommand(Cmd.HELP))
async def help_screen(message: Message) -> None:
    await message.answer(t("help"), keyboard=help_keyboard())
