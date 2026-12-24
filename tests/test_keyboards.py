"""Keyboards: the JSON VK receives must follow its contract."""

from __future__ import annotations

import json
import unittest

from keyboards.inline_keyboard import actions_keyboard
from keyboards.main_keyboard import ALIASES, MAX_PAYLOAD_BYTES, RESERVED_WORDS, Btn, Cmd, main_keyboard, payload
from keyboards.navigation_keyboard import geo_keyboard, help_keyboard, navigation_keyboard
from services.weather_service import PlaceRef

_COMMAND_OF = {
    Btn.NOW: Cmd.NOW,
    Btn.FORECAST: Cmd.FORECAST,
    Btn.GEO: Cmd.GEO,
    Btn.EXTENDED: Cmd.EXTENDED,
    Btn.HELP: Cmd.HELP,
    Btn.BACK: Cmd.BACK,
    Btn.HOME: Cmd.HOME,
}
REGULAR_KEYBOARDS = (main_keyboard, navigation_keyboard, geo_keyboard, help_keyboard)


def all_buttons(keyboard_json: str) -> list[dict]:
    return [button for row in json.loads(keyboard_json)["buttons"] for button in row]


def payload_values(keyboard_json: str) -> list[dict]:
    return [
        json.loads(button["action"]["payload"])
        for button in all_buttons(keyboard_json)
        if "payload" in button["action"]
    ]


class RegularKeyboardTests(unittest.TestCase):
    def test_regular_keyboards_are_not_one_time_and_not_inline(self):
        for keyboard in REGULAR_KEYBOARDS:
            with self.subTest(keyboard=keyboard.__name__):
                data = json.loads(keyboard())
                self.assertEqual((data["one_time"], data["inline"]), (False, False))

    def test_main_menu_buttons_colors_and_payloads(self):
        buttons = all_buttons(main_keyboard())
        self.assertEqual(
            [(button["action"]["label"], button.get("color")) for button in buttons],
            [
                (Btn.NOW, "primary"),
                (Btn.FORECAST, "secondary"),
                (Btn.GEO, "positive"),
                (Btn.EXTENDED, "secondary"),
                (Btn.HELP, "secondary"),
            ],
        )
        self.assertEqual(
            [item["cmd"] for item in payload_values(main_keyboard())],
            [Cmd.NOW, Cmd.FORECAST, Cmd.GEO, Cmd.EXTENDED, Cmd.HELP],
        )

    def test_payloads_are_json_strings_within_the_vk_limit(self):
        # VK's schema declares payload as a string; vkbottle would serialize a dict as a nested object.
        for keyboard in REGULAR_KEYBOARDS:
            for button in all_buttons(keyboard()):
                raw = button["action"].get("payload")
                if raw is not None:
                    self.assertIsInstance(raw, str)
                    self.assertLessEqual(len(raw.encode("utf-8")), MAX_PAYLOAD_BYTES)

    def test_every_button_can_be_matched_by_payload_and_by_typed_label(self):
        for button in (Btn.NOW, Btn.FORECAST, Btn.GEO, Btn.EXTENDED, Btn.HELP, Btn.BACK, Btn.HOME):
            with self.subTest(button=button):
                self.assertTrue(ALIASES[_COMMAND_OF[button]])
                self.assertIn(button.casefold(), RESERVED_WORDS)

    def test_geo_keyboard_has_the_location_button_and_navigation(self):
        kinds = [button["action"]["type"] for button in all_buttons(geo_keyboard())]
        self.assertEqual(kinds, ["location", "text", "text"])

    def test_help_keyboard_links_and_navigation(self):
        actions = [button["action"] for button in all_buttons(help_keyboard())]
        self.assertEqual([action["type"] for action in actions], ["open_link", "open_link", "text", "text"])
        self.assertEqual(
            [action["link"] for action in actions[:2]],
            ["https://openweathermap.org/", "https://www.openstreetmap.org/"],
        )

    def test_payload_helper_keeps_cyrillic_compact(self):
        self.assertEqual(payload(Cmd.CB_FORECAST, city="Москва"), '{"cmd":"cb_forecast","city":"Москва"}')


class InlineKeyboardTests(unittest.TestCase):
    def test_inline_flag(self):
        self.assertTrue(json.loads(actions_keyboard(city="Москва"))["inline"])

    def test_buttons_round_trip_through_place_ref(self):
        for item in payload_values(actions_keyboard(city="Москва")):
            self.assertEqual(PlaceRef.from_payload(item), PlaceRef(city="Москва"))
        for item in payload_values(actions_keyboard(lat=55.7558, lon=37.6173)):
            self.assertEqual(PlaceRef.from_payload(item), PlaceRef(lat=55.7558, lon=37.6173))

    def test_map_link_only_for_points(self):
        self.assertNotIn(
            "open_link", [button["action"]["type"] for button in all_buttons(actions_keyboard(city="Москва"))]
        )
        links = [
            button["action"]["link"]
            for button in all_buttons(actions_keyboard(lat=1.5, lon=-2.25))
            if button["action"]["type"] == "open_link"
        ]
        self.assertEqual(links, ["https://www.openstreetmap.org/?mlat=1.5&mlon=-2.25#map=10/1.5/-2.25"])


__all__ = ["InlineKeyboardTests", "RegularKeyboardTests"]
