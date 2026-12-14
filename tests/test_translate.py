import http.cookiejar
import json
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
import uuid
import wave
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock
from urllib.parse import quote

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "core"))
sys.path.insert(0, str(ROOT / "clients" / "windows"))

from typi3t_client.config import ClientConfig, save_config  # noqa: E402
from typi3t_client.webui import secrets as credential_store  # noqa: E402
from typi3t_client.webui import translate as tr  # noqa: E402
from typi3t_client.webui.server import WebShell  # noqa: E402
from typi3t_client.webui.translate import (  # noqa: E402
    TranslateError,
    TranslateSettings,
    TranslateStore,
    chunk_text,
    probe_provider,
    settings_from_payload,
    translate_text,
)


class FakeProvider(BaseHTTPRequestHandler):
    """An OpenAI-compatible endpoint that echoes ``EN: <input>``."""

    def log_message(self, *args):  # noqa: D401 - silence the test log
        return

    def _send(self, status: int, payload: dict) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):  # noqa: N802 - http.server API
        self.server.calls.append({"method": "GET", "path": self.path})
        if self.server.require_key and not self.headers.get("Authorization"):
            return self._send(401, {"error": {"message": "missing key"}})
        if self.path.rstrip("/").endswith("/models"):
            return self._send(
                200, {"data": [{"id": "fake-1"}, {"id": "fake-2"}]}
            )
        return self._send(404, {"error": {"message": "not found"}})

    def do_POST(self):  # noqa: N802 - http.server API
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length else b"{}"
        try:
            payload = json.loads(raw.decode("utf-8"))
        except ValueError:
            return self._send(400, {"error": {"message": "bad json"}})
        self.server.calls.append(
            {
                "method": "POST",
                "path": self.path,
                "payload": payload,
                "auth": self.headers.get("Authorization"),
            }
        )
        if self.server.require_key and not self.headers.get("Authorization"):
            return self._send(401, {"error": {"message": "missing key"}})
        if not self.path.rstrip("/").endswith("/chat/completions"):
            return self._send(404, {"error": {"message": "not found"}})
        text = ""
        for message in reversed(payload.get("messages") or []):
            if message.get("role") == "user":
                text = str(message.get("content") or "")
                break
        return self._send(
            200,
            {
                "choices": [
                    {
                        "index": 0,
                        "message": {
                            "role": "assistant",
                            "content": "EN: " + text,
                        },
                    }
                ]
            },
        )


class ProviderServer:
    def __init__(self):
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), FakeProvider)
        self.httpd.calls = []
        self.httpd.require_key = False
        self.thread = threading.Thread(
            target=self.httpd.serve_forever,
            kwargs={"poll_interval": 0.1},
            daemon=True,
        )

    @property
    def base_url(self) -> str:
        return "http://127.0.0.1:%d/v1" % self.httpd.server_address[1]

    @property
    def calls(self):
        return self.httpd.calls

    def start(self):
        self.thread.start()
        return self

    def stop(self):
        self.httpd.shutdown()
        self.httpd.server_close()


class ChunkTests(unittest.TestCase):
    def test_short_text_is_one_chunk(self):
        self.assertEqual(chunk_text("سلام دنیا"), ["سلام دنیا"])

    def test_blank_lines_split_paragraphs(self):
        self.assertEqual(
            chunk_text("یک\n\nدو\n\nسه"), ["یک", "دو", "سه"]
        )

    def test_long_paragraph_is_cut_below_the_limit(self):
        chunks = chunk_text("x" * 8000, limit=3500)
        self.assertEqual(len(chunks), 3)
        self.assertTrue(all(len(chunk) <= 3500 for chunk in chunks))
        self.assertEqual(sum(len(chunk) for chunk in chunks), 8000)

    def test_sentences_pack_into_one_chunk(self):
        text = " ".join(["این یک جمله است."] * 100)
        chunks = chunk_text(text, limit=200)
        self.assertGreater(len(chunks), 1)
        self.assertTrue(all(len(chunk) <= 200 for chunk in chunks))

    def test_empty_text_has_no_chunks(self):
        self.assertEqual(chunk_text("   \n "), [])


class SettingsTests(unittest.TestCase):
    def test_defaults_are_valid(self):
        settings = settings_from_payload({})
        self.assertEqual(settings.provider, "openai")
        self.assertTrue(settings.base_url.startswith("https://"))
        self.assertEqual(settings.source, "auto")

    def test_rejects_a_non_http_endpoint(self):
        with self.assertRaises(TranslateError):
            settings_from_payload({"base_url": "file:///etc/passwd"})

    def test_requires_a_model(self):
        with self.assertRaises(TranslateError):
            settings_from_payload({"model": "  "})

    def test_rejects_auto_as_the_target(self):
        with self.assertRaises(TranslateError):
            settings_from_payload({"target": "auto"})

    def test_rejects_unknown_provider_and_language(self):
        with self.assertRaises(TranslateError):
            settings_from_payload({"provider": "magic"})
        with self.assertRaises(TranslateError):
            settings_from_payload({"source": "xx"})

    def test_timeout_is_clamped(self):
        self.assertEqual(settings_from_payload({"timeout": 1}).timeout, 5.0)
        self.assertEqual(settings_from_payload({"timeout": 900}).timeout, 120.0)

    def test_tts_engine_and_speed_are_validated(self):
        settings = settings_from_payload({"tts_engine": "ava", "tts_speed": 9})
        self.assertEqual(settings.tts_engine, "ava")
        self.assertEqual(settings.tts_speed, 2.0)
        settings = settings_from_payload({"tts_speed": 0.1})
        self.assertEqual(settings.tts_speed, 0.5)
        with self.assertRaises(TranslateError):
            settings_from_payload({"tts_engine": "magic"})

    def test_same_language_is_a_no_op(self):
        settings = TranslateSettings(
            provider="custom",
            base_url="http://127.0.0.1:1/v1",
            model="x",
            source="fa",
            target="fa",
        )
        result = translate_text("سلام", settings)
        self.assertEqual(result["translation"], "سلام")
        self.assertEqual(result["chunks"], 0)


class TranslateStoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.config = self.root / "client.json"
        save_config(ClientConfig(hotkey="ctrl+alt+space"), self.config)

    def test_apply_persists_and_reloads(self):
        store = TranslateStore(self.config)
        store.apply(
            {
                "provider": "ollama",
                "base_url": "http://127.0.0.1:11434/v1",
                "model": "qwen2.5",
                "source": "fa",
                "target": "en",
            }
        )
        again = TranslateStore(self.config)
        self.assertEqual(again.settings.provider, "ollama")
        self.assertEqual(again.settings.target, "en")
        self.assertTrue((self.root / "translate.json").is_file())

    def test_corrupt_file_falls_back_to_defaults(self):
        (self.root / "translate.json").write_text("{nope", encoding="utf-8")
        store = TranslateStore(self.config)
        self.assertEqual(store.settings.provider, "openai")

    def test_invalid_saved_values_are_ignored(self):
        (self.root / "translate.json").write_text(
            json.dumps({"base_url": "file:///x", "model": "m"}), encoding="utf-8"
        )
        store = TranslateStore(self.config)
        self.assertTrue(store.settings.base_url.startswith("https://"))


class ProviderTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.provider = ProviderServer().start()

    @classmethod
    def tearDownClass(cls):
        cls.provider.stop()

    def setUp(self):
        self.provider.httpd.calls.clear()
        self.provider.httpd.require_key = False

    def settings(self, **overrides) -> TranslateSettings:
        data = {
            "provider": "custom",
            "base_url": self.provider.base_url,
            "model": "fake",
            "source": "fa",
            "target": "en",
        }
        data.update(overrides)
        return settings_from_payload(data)

    def test_translate_text_round_trips(self):
        result = translate_text("سلام دنیا", self.settings())
        self.assertEqual(result["translation"], "EN: سلام دنیا")
        self.assertEqual(result["chunks"], 1)
        self.assertEqual(result["model"], "fake")
        call = self.provider.calls[-1]
        self.assertTrue(call["path"].endswith("/v1/chat/completions"))
        self.assertEqual(call["payload"]["model"], "fake")

    def test_long_text_makes_one_request_per_chunk(self):
        result = translate_text("y" * 8000, self.settings())
        self.assertEqual(result["chunks"], 3)
        self.assertEqual(len(self.provider.calls), 3)
        self.assertEqual(result["translation"].count("EN: "), 3)

    def test_api_errors_are_mapped_to_persian(self):
        self.provider.httpd.require_key = True
        with self.assertRaises(TranslateError) as caught:
            translate_text("سلام", self.settings())
        self.assertIn("401", str(caught.exception))

    def test_openai_without_key_is_rejected_before_the_call(self):
        self.provider.httpd.calls.clear()
        settings = self.settings(provider="openai")
        with self.assertRaises(TranslateError) as caught:
            translate_text("سلام", settings)
        self.assertIn("کلید API", str(caught.exception))
        self.assertEqual(self.provider.calls, [])

    def test_probe_lists_models(self):
        result = probe_provider(self.settings())
        self.assertEqual(result["models"], 2)
        self.assertIn("/v1/models", result["endpoint"])

    def test_unreachable_endpoint_has_a_clear_error(self):
        settings = self.settings(base_url="http://127.0.0.1:1/v1")
        with self.assertRaises(TranslateError) as caught:
            translate_text("سلام", settings)
        self.assertIn("اتصال", str(caught.exception))


class CredentialTests(unittest.TestCase):
    def test_write_read_delete_round_trip(self):
        name = "test-" + uuid.uuid4().hex[:10]
        try:
            credential_store.write_secret(name, "s3cr3t-value")
        except credential_store.CredentialError as exc:
            self.skipTest("credential store unavailable: %s" % exc)
        try:
            self.assertEqual(credential_store.read_secret(name), "s3cr3t-value")
            credential_store.write_secret(name, "second")
            self.assertEqual(credential_store.read_secret(name), "second")
        finally:
            credential_store.delete_secret(name)
        self.assertIsNone(credential_store.read_secret(name))
        self.assertFalse(credential_store.delete_secret(name))

    def test_keys_are_never_written_to_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            config = root / "client.json"
            save_config(ClientConfig(hotkey="ctrl+alt+space"), config)
            store = TranslateStore(config)
            with mock.patch.object(
                tr, "read_secret", return_value="secret-key"
            ), mock.patch.object(tr, "write_secret") as writer:
                self.assertTrue(store.has_key())
                store.write_key("secret-key")
                writer.assert_called_once_with(tr.KEY_NAME, "secret-key")
            self.assertFalse((root / "translate.json").exists())
            store.apply(
                {
                    "provider": "custom",
                    "base_url": "https://example.com/v1",
                    "model": "x",
                }
            )
            self.assertNotIn(
                "secret-key",
                (root / "translate.json").read_text(encoding="utf-8"),
            )

    def test_speech_renders_a_wav(self):
        if sys.platform != "win32":
            self.skipTest("SAPI is Windows only")
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "speech.wav"
            try:
                tr.tts_to_wav("سلام", target)
            except TranslateError as exc:
                self.skipTest("no SAPI voice: %s" % exc)
            self.assertGreater(target.stat().st_size, 46)
            with wave.open(str(target), "rb") as wav:
                self.assertEqual(wav.getnchannels(), 1)
                self.assertGreater(wav.getnframes(), 0)


def write_silence(path: Path, seconds: float = 0.2) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(16000)
        wav.writeframes(b"\x00\x00" * int(16000 * seconds))
    return path


class TranslateWebTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.provider = ProviderServer().start()

    @classmethod
    def tearDownClass(cls):
        cls.provider.stop()

    def setUp(self):
        self.provider.httpd.calls.clear()
        self.provider.httpd.require_key = False
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.directory = Path(self.tmp.name)
        self.config_file = self.directory / "client.json"
        save_config(
            ClientConfig(hotkey="ctrl+alt+space", backend="fake"),
            self.config_file,
        )
        self.keys: dict[str, str] = {}
        patcher = mock.patch.multiple(
            tr,
            read_secret=lambda name: self.keys.get(name),
            write_secret=lambda name, value: self.keys.__setitem__(name, value),
            delete_secret=lambda name: self.keys.pop(name, None) is not None,
        )
        patcher.start()
        self.addCleanup(patcher.stop)
        self.shell = WebShell(
            self.config_file, idle_seconds=300, close_grace=2
        ).start()
        self.addCleanup(self.shell.stop)
        self.base = "http://127.0.0.1:%d" % self.shell.port
        self.jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(self.jar)
        )
        self.opener.open(self.base + "/?t=" + quote(self.shell.token), timeout=5)

    def get(self, path):
        request = urllib.request.Request(self.base + path)
        return self.opener.open(request, timeout=15)

    def post(self, path, body):
        request = urllib.request.Request(
            self.base + path,
            data=json.dumps(body).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        return self.opener.open(request, timeout=30)

    def json_post(self, path, body):
        return json.loads(self.post(path, body).read().decode("utf-8"))

    def settings_payload(self, **overrides):
        payload = {
            "provider": "custom",
            "base_url": self.provider.base_url,
            "model": "fake",
            "source": "fa",
            "target": "en",
        }
        payload.update(overrides)
        return payload

    def test_get_settings_returns_languages_and_no_secret(self):
        data = json.loads(
            self.get("/api/translate/settings").read().decode("utf-8")
        )
        self.assertTrue(data["ok"])
        self.assertFalse(data["settings"]["has_key"])
        self.assertIn("auto", [item["code"] for item in data["languages"]])
        self.assertIn("ollama", [item["code"] for item in data["providers"]])
        self.assertNotIn("api_key", json.dumps(data))

    def test_save_settings_then_translate(self):
        saved = self.json_post(
            "/api/translate/settings",
            self.settings_payload(api_key="sk-test"),
        )
        self.assertTrue(saved["ok"])
        self.assertTrue(saved["settings"]["has_key"])
        self.assertNotIn("sk-test", json.dumps(saved))

        result = self.json_post(
            "/api/translate/run",
            {"text": "سلام دنیا", "source": "fa", "target": "en"},
        )
        self.assertTrue(result["ok"])
        self.assertEqual(result["translation"], "EN: سلام دنیا")

        # The language pair is remembered for the next visit.
        again = json.loads(
            self.get("/api/translate/settings").read().decode("utf-8")
        )
        self.assertEqual(again["settings"]["source"], "fa")
        self.assertEqual(again["settings"]["target"], "en")

    def test_translate_rejects_empty_text(self):
        with self.assertRaises(urllib.error.HTTPError) as caught:
            self.post("/api/translate/run", {"text": "   "})
        self.assertEqual(caught.exception.code, 400)
        self.assertIn("متنی", caught.exception.read().decode("utf-8"))

    def test_translate_rejects_a_bad_endpoint(self):
        with self.assertRaises(urllib.error.HTTPError) as caught:
            self.post(
                "/api/translate/run",
                {
                    "text": "سلام",
                    "provider": "custom",
                    "base_url": "file:///x",
                    "model": "x",
                },
            )
        self.assertEqual(caught.exception.code, 400)

    def test_clear_key_removes_it(self):
        self.json_post(
            "/api/translate/settings", self.settings_payload(api_key="sk-test")
        )
        self.assertTrue(self.keys.get(tr.KEY_NAME))
        cleared = self.json_post(
            "/api/translate/settings",
            self.settings_payload(clear_key=True),
        )
        self.assertFalse(cleared["settings"]["has_key"])
        self.assertNotIn(tr.KEY_NAME, self.keys)

    def test_probe_and_voices(self):
        tested = self.json_post(
            "/api/translate/test",
            {
                "provider": "custom",
                "base_url": self.provider.base_url,
                "model": "fake",
            },
        )
        self.assertEqual(tested["models"], 2)

        with mock.patch(
            "typi3t_client.webui.server.list_voices",
            return_value=["Voice A"],
        ):
            voices = self.json_post("/api/translate/voices", {})
        self.assertEqual(voices["voices"], ["Voice A"])

    def test_tts_returns_audio_with_ranges(self):
        calls = []

        def fake_tts(text, target, engine="sapi", voice="", speed=1.0, timeout=180.0):
            calls.append({"text": text, "engine": engine, "voice": voice, "speed": speed})
            return write_silence(Path(target))

        with mock.patch(
            "typi3t_client.webui.server.tts_engines.synthesize",
            side_effect=fake_tts,
        ):
            data = self.json_post(
                "/api/translate/tts",
                {"text": "سلام", "engine": "ava", "voice": "parisa", "speed": 1.25},
            )
        self.assertTrue(data["ok"])
        self.assertGreater(data["duration"], 0)
        self.assertEqual(data["engine"], "ava")
        self.assertEqual(calls[-1]["engine"], "ava")
        self.assertEqual(calls[-1]["voice"], "parisa")
        self.assertAlmostEqual(calls[-1]["speed"], 1.25)

        request = urllib.request.Request(
            self.base
            + "/api/translate/audio?id="
            + quote(data["id"]),
            headers={"Range": "bytes=0-49"},
        )
        response = self.opener.open(request, timeout=10)
        self.assertEqual(response.status, 206)
        self.assertEqual(len(response.read()), 50)

    def test_voices_lists_engines_and_install_is_guarded(self):
        with mock.patch(
            "typi3t_client.webui.server.list_voices",
            return_value=["Voice A"],
        ), mock.patch(
            "typi3t_client.webui.server.tts_engines.engine_status",
            return_value=[
                {
                    "code": "sapi",
                    "label": "SAPI",
                    "available": True,
                    "voices": [{"code": "Voice A", "label": "Voice A"}],
                    "catalog": [],
                    "missing": [],
                }
            ],
        ):
            data = self.json_post("/api/translate/voices", {})
        self.assertEqual(data["voices"], ["Voice A"])
        self.assertEqual(data["engines"][0]["code"], "sapi")

        with mock.patch(
            "typi3t_client.webui.server.tts_engines.install_engine",
            side_effect=tr.TranslateError("no"),
        ):
            with self.assertRaises(urllib.error.HTTPError) as caught:
                self.post(
                    "/api/translate/tts/install", {"engine": "piper"}
                )
        self.assertEqual(caught.exception.code, 400)

    def test_audio_rejects_traversal_ids(self):
        with self.assertRaises(urllib.error.HTTPError) as caught:
            self.get("/api/translate/audio?id=../client.json")
        self.assertEqual(caught.exception.code, 404)


if __name__ == "__main__":
    unittest.main()
