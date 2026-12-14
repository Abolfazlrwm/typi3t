import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "clients" / "windows"))

from typi3t_client.webui import polish  # noqa: E402
from typi3t_client.webui.translate import TranslateError, TranslateSettings  # noqa: E402


class FakeStore:
    def __init__(self, model: str = "fake-1") -> None:
        self.settings = TranslateSettings(model=model)
        self.key_calls = 0

    def read_key(self) -> str:
        self.key_calls += 1
        return "secret"


class PolishTests(unittest.TestCase):
    def test_empty_text_is_returned_as_empty(self):
        self.assertEqual(polish.polish_text("   "), "")

    def test_long_text_is_rejected(self):
        with self.assertRaises(polish.PolishError):
            polish.polish_text("x" * (polish.MAX_POLISH_CHARS + 1))

    def test_missing_model_is_reported(self):
        with self.assertRaises(polish.PolishError) as caught:
            polish.polish_text("سلام", store=FakeStore(model=""))
        self.assertIn("مدل", str(caught.exception))

    def test_default_instruction_is_used(self):
        store = FakeStore()
        with mock.patch.object(
            polish, "DEFAULT_INSTRUCTION", "دستور پیش‌فرض"
        ), mock.patch(
            "typi3t_client.webui.translate.complete_text",
            return_value="  متن تمیز  ",
        ) as fake:
            result = polish.polish_text("متن خام", store=store)

        self.assertEqual(result, "متن تمیز")
        system, user = fake.call_args.args[0], fake.call_args.args[1]
        self.assertEqual(system, "دستور پیش‌فرض")
        self.assertEqual(user, "متن خام")
        self.assertEqual(fake.call_args.kwargs["api_key"], "secret")

    def test_custom_instruction_wins(self):
        store = FakeStore()
        with mock.patch(
            "typi3t_client.webui.translate.complete_text",
            return_value="ok",
        ) as fake:
            polish.polish_text("خام", store=store, instruction="فقط نقطه‌گذاری")

        self.assertEqual(fake.call_args.args[0], "فقط نقطه‌گذاری")

    def test_provider_error_becomes_polish_error(self):
        store = FakeStore()
        with mock.patch(
            "typi3t_client.webui.translate.complete_text",
            side_effect=TranslateError("شبکه قطع است"),
        ):
            with self.assertRaises(polish.PolishError) as caught:
                polish.polish_text("متن", store=store)
        self.assertIn("شبکه قطع است", str(caught.exception))

    def test_empty_provider_result_is_an_error(self):
        store = FakeStore()
        with mock.patch(
            "typi3t_client.webui.translate.complete_text",
            return_value="   ",
        ):
            with self.assertRaises(polish.PolishError):
                polish.polish_text("متن", store=store)


if __name__ == "__main__":
    unittest.main()
