"""Custom dispatch rules: how keyboard buttons, typed commands and free input are told apart."""

from __future__ import annotations

import unittest

from vkbottle.bot import Message
from vkbottle.tools.mini_types.bot.message import message_min

from handlers.rules import MenuCommand, OtherInput
from keyboards.main_keyboard import Cmd
from tests.fixtures import GEO_ATTACHMENT, message_event


def make(text: str = "", **kwargs: object) -> Message:
    return message_min(message_event(text, **kwargs), None)


class MenuCommandRuleTests(unittest.IsolatedAsyncioTestCase):
    async def test_button_payload(self):
        self.assertTrue(await MenuCommand(Cmd.NOW).check(make("🌤 Погода сейчас", payload={"cmd": "now"})))

    async def test_label_and_alias_typed_by_hand(self):
        for text in ("🌤 Погода сейчас", "Погода", "погода сейчас", " ПОГОДА ", "now"):
            with self.subTest(text=text):
                self.assertTrue(await MenuCommand(Cmd.NOW).check(make(text)))

    async def test_other_commands_do_not_match(self):
        rule = MenuCommand(Cmd.NOW)
        for text in ("📅 Прогноз 5 дней", "прогноз", "меню", "Москва", ""):
            with self.subTest(text=text):
                self.assertFalse(await rule.check(make(text)))
        self.assertFalse(await rule.check(make("погода", payload={"cmd": "forecast"})))


class OtherInputRuleTests(unittest.IsolatedAsyncioTestCase):
    async def test_accepts_free_text(self):
        rule = OtherInput()
        for text in ("Москва", "55.7558, 37.6173", "привет", "Париж, Texas", "   "):
            with self.subTest(text=text):
                self.assertTrue(await rule.check(make(text)))

    async def test_rejects_buttons_and_reserved_words(self):
        rule = OtherInput()
        self.assertFalse(await rule.check(make("Москва", payload={"cmd": "forecast"})))
        self.assertFalse(await rule.check(make("МЕНЮ")))
        self.assertFalse(await rule.check(make("📅 Прогноз 5 дней")))

    async def test_rejects_locations_so_they_reach_the_geo_handler(self):
        self.assertFalse(await OtherInput().check(make("", geo=GEO_ATTACHMENT)))
        self.assertFalse(await OtherInput().check(make("Москва", geo=GEO_ATTACHMENT)))


__all__ = ["MenuCommandRuleTests", "OtherInputRuleTests"]
