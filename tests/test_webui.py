import http.cookiejar
import json
import os
import sys
import tempfile
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock
from urllib.parse import quote

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "clients" / "windows"))

from typi3t_client.config import ClientConfig, ConfigError, load_config, save_config  # noqa: E402
from typi3t_client.webui.server import (  # noqa: E402
    WebShell,
    form_from_payload,
    browser_candidates,
    window_flags,
)


def payload(**overrides):
    values = {
        "backend": "shenava",
        "model_dir": "",
        "tinyasr_dir": "",
        "tinyasr_beam": 4,
        "tinyasr_langs": "fa",
        "hotkey": "ctrl+alt+space",
        "hotkey_mode": "push-to-talk",
        "language": "fa",
        "inject_method": "sendinput",
        "overlay_style": "pill",
        "streaming": True,
        "preview": True,
        "capture_source": "microphone",
        "device": None,
        "device_key": "",
        "prefer_wasapi": True,
        "profile": "normal",
        "replacements": {},
    }
    values.update(overrides)
    return values


class FormPayloadTests(unittest.TestCase):
    def test_maps_json_onto_the_tk_form(self):
        form = form_from_payload(payload(device=3, tinyasr_beam="2"))
        self.assertEqual(form["device"], "3")
        self.assertEqual(form["tinyasr_beam"], "2")
        self.assertEqual(form["hotkey"], "ctrl+alt+space")
        self.assertTrue(form["streaming"])
        self.assertEqual(form["capture_source"], "microphone")

    def test_blank_device_means_automatic(self):
        self.assertEqual(form_from_payload(payload(device=""))["device"], "")

    def test_bad_device_is_rejected(self):
        with self.assertRaises(ConfigError):
            form_from_payload(payload(device="left"))

    def test_new_dictation_flags_are_mapped(self):
        form = form_from_payload(
            payload(
                cancel_on_escape=False,
                save_history=False,
                polish=True,
                polish_prompt="فقط نقطه‌گذاری",
            )
        )
        self.assertFalse(form["cancel_on_escape"])
        self.assertFalse(form["save_history"])
        self.assertTrue(form["polish"])
        self.assertEqual(form["polish_prompt"], "فقط نقطه‌گذاری")


class WebShellTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.config_file = Path(self.tmp.name) / "client.json"
        save_config(ClientConfig(hotkey="ctrl+alt+space"), self.config_file)
        env = mock.patch.dict(
            os.environ,
            {"TYPI3T_HISTORY": str(Path(self.tmp.name) / "history.json")},
        )
        env.start()
        self.addCleanup(env.stop)

        self.shell = WebShell(self.config_file, idle_seconds=120, close_grace=2).start()
        self.addCleanup(self.shell.stop)
        self.base = "http://127.0.0.1:%d" % self.shell.port

        self.jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(self.jar)
        )
        self.opener.open(self.base + "/?t=" + quote(self.shell.token), timeout=5)

    def get(self, path):
        return self.opener.open(self.base + path, timeout=10)

    def post(self, path, body):
        request = urllib.request.Request(
            self.base + path,
            data=json.dumps(body).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        return self.opener.open(request, timeout=10)

    def test_index_sets_cookie_and_serves_assets(self):
        page = urllib.request.urlopen(self.base + "/?t=" + quote(self.shell.token), timeout=5)
        self.assertEqual(page.status, 200)
        body = page.read().decode("utf-8")
        self.assertIn("typi3t", body)
        self.assertIn("page-settings", body)

        css = self.get("/assets/app.css")
        self.assertEqual(css.status, 200)
        self.assertIn("text/css", css.headers.get("Content-Type", ""))
        self.assertIn("--violet", css.read().decode("utf-8"))

        font = self.get("/assets/fonts/vazirmatn-arabic.woff2")
        self.assertEqual(font.status, 200)
        self.assertEqual(font.headers.get("Content-Type"), "font/woff2")

    def test_api_requires_the_token(self):
        with self.assertRaises(urllib.error.HTTPError) as caught:
            urllib.request.urlopen(self.base + "/api/config", timeout=5)
        self.assertEqual(caught.exception.code, 401)

        with self.assertRaises(urllib.error.HTTPError) as caught:
            urllib.request.urlopen(self.base + "/assets/app.js", timeout=5)
        self.assertEqual(caught.exception.code, 403)

    def test_config_payload_hides_the_core_token(self):
        response = self.get("/api/config")
        raw = response.read().decode("utf-8")
        data = json.loads(raw)
        self.assertTrue(data["ok"])
        self.assertNotIn("token", data["values"])
        self.assertNotIn(self.shell.token, raw)
        self.assertEqual(data["values"]["hotkey"], "ctrl+alt+space")
        self.assertIn("config_path", data["meta"])
        self.assertIn("shenava", data["meta"])

    def test_save_updates_client_json(self):
        body = payload(hotkey="ctrl+alt+k", backend="fake", replacements={"کد": "code"})
        response = self.post("/api/config", body)
        self.assertEqual(response.status, 200)
        data = json.loads(response.read().decode("utf-8"))
        self.assertTrue(data["ok"])
        self.assertEqual(data["values"]["hotkey"], "ctrl+alt+k")

        saved = load_config(self.config_file)
        self.assertEqual(saved.hotkey, "ctrl+alt+k")
        self.assertEqual(saved.backend, "fake")
        self.assertEqual(saved.replacements, {"کد": "code"})

    def test_save_persists_dictation_flags(self):
        body = payload(
            cancel_on_escape=False,
            save_history=False,
            polish=True,
            polish_prompt="فقط نقطه‌گذاری",
        )
        response = self.post("/api/config", body)
        self.assertEqual(response.status, 200)

        saved = load_config(self.config_file)
        self.assertFalse(saved.cancel_on_escape)
        self.assertFalse(saved.save_history)
        self.assertTrue(saved.polish)
        self.assertEqual(saved.polish_prompt, "فقط نقطه‌گذاری")

    def test_invalid_hotkey_returns_400(self):
        with self.assertRaises(urllib.error.HTTPError) as caught:
            self.post("/api/config", payload(hotkey="space"))
        self.assertEqual(caught.exception.code, 400)
        error = json.loads(caught.exception.read().decode("utf-8"))
        self.assertIn("modifier", error["error"])
        self.assertEqual(load_config(self.config_file).hotkey, "ctrl+alt+space")

    def test_bare_function_key_is_a_valid_hotkey(self):
        response = self.post("/api/config", payload(hotkey="f9"))
        self.assertEqual(response.status, 200)
        self.assertEqual(load_config(self.config_file).hotkey, "f9")
        values = json.loads(self.get("/api/config").read().decode("utf-8"))["values"]
        self.assertTrue(values["cancel_on_escape"])
        self.assertTrue(values["save_history"])
        self.assertFalse(values["polish"])

    def test_unknown_config_key_keeps_the_rest(self):
        data = json.loads(self.get("/api/config").read().decode("utf-8"))
        body = payload()
        body["unknown_thing"] = True
        self.post("/api/config", body)
        saved = load_config(self.config_file)
        self.assertEqual(saved.hotkey, "ctrl+alt+space")
        self.assertFalse(data["meta"]["autostart"])

    def test_history_endpoints(self):
        from typi3t_client.history import append_entry

        entry = append_entry("سلام دنیا")
        data = json.loads(self.get("/api/history").read().decode("utf-8"))
        self.assertTrue(data["ok"])
        self.assertEqual(data["entries"][0]["id"], entry["id"])
        self.assertEqual(data["entries"][0]["text"], "سلام دنیا")

        self.post("/api/history/delete", {"id": entry["id"]})
        data = json.loads(self.get("/api/history").read().decode("utf-8"))
        self.assertEqual(data["entries"], [])

        append_entry("یک")
        append_entry("دو")
        cleared = json.loads(
            self.post("/api/history/clear", {}).read().decode("utf-8")
        )
        self.assertEqual(cleared["removed"], 2)

    def test_devices_and_models_endpoints(self):
        devices = json.loads(self.get("/api/devices").read().decode("utf-8"))
        self.assertIn("devices", devices)

        models = json.loads(self.get("/api/models").read().decode("utf-8"))
        for key in ("shenava", "tinyasr", "diarization"):
            self.assertIn(key, models)
            self.assertIn("path", models[key])

    def test_check_endpoint_reports_missing_files(self):
        data = json.loads(
            self.post(
                "/api/check",
                {"model_dir": str(Path(self.tmp.name) / "nope"), "tinyasr_dir": ""},
            )
            .read()
            .decode("utf-8")
        )
        self.assertFalse(data["shenava_ok"])
        self.assertFalse(data["tinyasr_ok"])

    def test_path_traversal_is_not_served(self):
        with self.assertRaises(urllib.error.HTTPError) as caught:
            self.get("/assets/..%2f..%2fserver.py")
        self.assertEqual(caught.exception.code, 404)

    def test_close_request_is_accepted(self):
        self.assertIsNone(self.shell.closing_at)
        response = self.post("/api/close", {})
        self.assertEqual(response.status, 200)
        self.assertIsNotNone(self.shell.closing_at)
        # A normal request clears the pending close (covers a page reload).
        self.get("/api/ping")
        self.assertIsNone(self.shell.closing_at)

    def test_close_accepts_a_non_json_beacon_body(self):
        request = urllib.request.Request(
            self.base + "/api/close",
            data=b"not-json",
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        response = self.opener.open(request, timeout=10)
        self.assertEqual(response.status, 200)
        self.assertIsNotNone(self.shell.closing_at)

    def test_close_from_a_replaced_document_is_ignored(self):
        self.get("/")
        stale = self.shell.page_epoch
        self.get("/")  # a reload bumps the epoch
        self.assertGreater(self.shell.page_epoch, stale)

        self.post("/api/close", {"page": stale})
        self.assertIsNone(self.shell.closing_at)

        self.post("/api/close", {"page": self.shell.page_epoch})
        self.assertIsNotNone(self.shell.closing_at)


class BrowserTests(unittest.TestCase):
    def test_browser_candidates_are_executables(self):
        for candidate in browser_candidates():
            self.assertTrue(candidate.is_file())
            self.assertIn(candidate.name.lower(), ("msedge.exe", "chrome.exe"))

    def test_window_flags_fit_the_desktop(self):
        flags = window_flags()
        size = next(flag for flag in flags if flag.startswith("--window-size="))
        width, height = (int(part) for part in size.split("=", 1)[1].split(","))
        self.assertGreaterEqual(width, 760)
        self.assertLessEqual(width, 1280)
        self.assertGreaterEqual(height, 560)
        self.assertLessEqual(height, 860)


if __name__ == "__main__":
    unittest.main()
