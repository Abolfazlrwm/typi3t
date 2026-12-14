import contextlib
import http.cookiejar
import io
import json
import math
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.request
from array import array
from pathlib import Path
from unittest import mock
from urllib.parse import quote

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "core"))
sys.path.insert(0, str(ROOT / "clients" / "windows"))

from voicecore.audio import load_wav, write_wav  # noqa: E402
from voicecore.cli import main as core_main  # noqa: E402
from voicecore.segments import SegmentOptions, split_speech  # noqa: E402

from typi3t_client.config import ClientConfig, save_config  # noqa: E402
from typi3t_client.webui import server as web_server  # noqa: E402
from typi3t_client.webui.server import WebShell  # noqa: E402
from typi3t_client.webui.studio import (  # noqa: E402
    StudioError,
    StudioStore,
    build_json,
    build_srt,
    build_txt,
    export_content,
    safe_name,
)


def tone_clip(path: Path, parts) -> Path:
    """parts: [(seconds, amplitude), ...]; writes 16 kHz mono PCM16."""
    samples = array("h")
    for seconds, amplitude in parts:
        for index in range(int(16000 * seconds)):
            samples.append(
                int(amplitude * 32767 * math.sin(2 * math.pi * 440 * index / 16000))
            )
    write_wav(path, samples.tobytes())
    return path


def sample_wav(directory: Path, name: str = "sample.wav") -> Path:
    return tone_clip(
        directory / name,
        [(0.4, 0.0), (1.0, 0.3), (0.8, 0.0), (1.0, 0.3), (0.4, 0.0)],
    )


class SegmentationTests(unittest.TestCase):
    def test_splits_on_pauses_with_timestamps(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = sample_wav(Path(tmp))
            spans = split_speech(load_wav(path))
        self.assertEqual(len(spans), 2)
        self.assertAlmostEqual(spans[0].start, 0.4, delta=0.1)
        self.assertAlmostEqual(spans[0].end, 1.5, delta=0.2)
        self.assertAlmostEqual(spans[1].start, 2.2, delta=0.1)
        self.assertAlmostEqual(spans[1].end, 3.3, delta=0.2)
        self.assertGreater(len(spans[0].pcm), 0)

    def test_silence_produces_no_spans(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = tone_clip(Path(tmp) / "quiet.wav", [(0.6, 0.0)])
            self.assertEqual(split_speech(load_wav(path)), [])

    def test_short_burst_is_merged_with_the_next_words(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = tone_clip(
                Path(tmp) / "burst.wav",
                [(0.3, 0.0), (0.15, 0.3), (0.7, 0.0), (1.0, 0.3), (0.3, 0.0)],
            )
            spans = split_speech(
                load_wav(path), SegmentOptions(min_seconds=0.3)
            )
        self.assertEqual(len(spans), 1)
        self.assertLess(spans[0].start, 0.4)
        self.assertAlmostEqual(spans[0].end, 2.15, delta=0.2)

    def test_cli_timestamps_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = sample_wav(Path(tmp))
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                code = core_main(
                    [
                        "transcribe",
                        str(path),
                        "--timestamps",
                        "--json",
                        "--backend",
                        "fake",
                    ]
                )
        self.assertEqual(code, 0)
        payload = json.loads(output.getvalue())
        self.assertEqual(len(payload), 2)
        self.assertEqual(payload[0]["text"], "سلام، این یک تست است.")
        self.assertIn("start", payload[0])
        self.assertGreater(payload[0]["end"], payload[0]["start"])

    def test_cli_rejects_timestamps_with_diarize(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = sample_wav(Path(tmp))
            errors = io.StringIO()
            with contextlib.redirect_stderr(errors):
                code = core_main(
                    [
                        "transcribe",
                        str(path),
                        "--timestamps",
                        "--diarize",
                        "--backend",
                        "fake",
                    ]
                )
        self.assertEqual(code, 2)
        self.assertIn("--timestamps", errors.getvalue())


class ExportTests(unittest.TestCase):
    segments = [
        {"start": 0.0, "end": 1.25, "speaker": 1, "text": "سلام"},
        {"start": 2.5, "end": 3.75, "speaker": None, "text": "دنیا"},
    ]

    def test_txt_joins_segments(self):
        self.assertEqual(build_txt(self.segments), "سلام\nدنیا\n")

    def test_srt_has_timestamps_and_speakers(self):
        text = build_srt(self.segments)
        self.assertIn("00:00:00,000 --> 00:00:01,250", text)
        self.assertIn("گوینده 1: سلام", text)
        self.assertIn("00:00:02,500 --> 00:00:03,750", text)
        self.assertTrue(text.startswith("1\n"))

    def test_json_round_trips(self):
        payload = json.loads(build_json("a.wav", self.segments, 4.0))
        self.assertEqual(payload["name"], "a.wav")
        self.assertEqual(payload["segments"][0]["start"], 0.0)
        self.assertEqual(payload["segments"][1]["text"], "دنیا")

    def test_unknown_format_is_rejected(self):
        with self.assertRaises(StudioError):
            export_content("docx", "a.wav", self.segments)

    def test_safe_name_strips_paths(self):
        self.assertEqual(safe_name("../../etc/passwd"), "passwd.wav")
        self.assertEqual(safe_name(""), "audio.wav")
        self.assertTrue(safe_name("lecture").endswith(".wav"))


class StudioStoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.config = self.root / "client.json"
        save_config(ClientConfig(hotkey="ctrl+alt+space", backend="fake"), self.config)

    def test_upload_round_trip_and_history(self):
        store = StudioStore(self.config)
        job = store.new_job("lecture.wav")
        source = sample_wav(self.root)
        job.path.write_bytes(source.read_bytes())
        store.finish_upload(job)
        self.assertEqual(job.status, "uploaded")
        self.assertAlmostEqual(job.duration, 3.6, delta=0.05)
        self.assertTrue(store.delete(job.id))
        self.assertEqual(store.summaries(), [])

    def test_history_survives_a_restart(self):
        store = StudioStore(self.config)
        job = store.new_job("memo.wav")
        source = sample_wav(self.root)
        job.path.write_bytes(source.read_bytes())
        store.finish_upload(job)
        again = StudioStore(self.config)
        self.assertEqual(len(again.summaries()), 1)
        self.assertEqual(again.summaries()[0]["name"], "memo.wav")

    def test_empty_upload_is_rejected(self):
        store = StudioStore(self.config)
        job = store.new_job("empty.wav")
        with self.assertRaises(StudioError):
            store.finish_upload(job)

    def test_parse_reads_timestamped_and_plain_payloads(self):
        timed = json.dumps(
            [{"start": 0.5, "end": 1.5, "text": " یک "}, {"start": 2, "end": 3, "text": "دو"}],
            ensure_ascii=False,
        )
        segments = StudioStore._parse("noise\n" + timed)
        self.assertEqual(len(segments), 2)
        self.assertEqual(segments[0]["text"], "یک")

        plain = json.dumps({"text": "سلام", "duration_ms": 2500}, ensure_ascii=False)
        segments = StudioStore._parse(plain)
        self.assertEqual(segments[0]["end"], 2.5)

    def test_unreadable_output_raises(self):
        with self.assertRaises(StudioError):
            StudioStore._parse("not json")


class StudioWebTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.directory = Path(self.tmp.name)
        self.config_file = self.directory / "client.json"
        save_config(ClientConfig(hotkey="ctrl+alt+space", backend="fake"), self.config_file)
        self.shell = WebShell(self.config_file, idle_seconds=300, close_grace=2).start()
        self.addCleanup(self.shell.stop)
        self.base = "http://127.0.0.1:%d" % self.shell.port
        self.jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(self.jar)
        )
        self.opener.open(self.base + "/?t=" + quote(self.shell.token), timeout=5)

    def get(self, path, headers=None):
        request = urllib.request.Request(self.base + path, headers=headers or {})
        return self.opener.open(request, timeout=10)

    def post(self, path, body):
        request = urllib.request.Request(
            self.base + path,
            data=json.dumps(body).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        return self.opener.open(request, timeout=10)

    def upload(self, path: Path, name: str | None = None) -> dict:
        data = path.read_bytes()
        request = urllib.request.Request(
            self.base
            + "/api/studio/upload?name="
            + quote(name or path.name),
            data=data,
            headers={"Content-Type": "application/octet-stream"},
            method="POST",
        )
        response = self.opener.open(request, timeout=20)
        return json.loads(response.read().decode("utf-8"))

    def test_upload_streams_a_file_and_lists_history(self):
        path = sample_wav(self.directory)
        result = self.upload(path)
        self.assertTrue(result["ok"])
        job = result["job"]
        self.assertEqual(job["name"], "sample.wav")
        self.assertAlmostEqual(job["duration"], 3.6, delta=0.05)
        self.assertTrue(job["has_audio"])

        history = json.loads(self.get("/api/studio/history").read().decode("utf-8"))
        self.assertEqual(len(history["jobs"]), 1)
        self.assertEqual(history["jobs"][0]["id"], job["id"])

    def test_upload_rejects_unknown_extension(self):
        path = self.directory / "notes.txt"
        path.write_text("hello", encoding="utf-8")
        with self.assertRaises(urllib.error.HTTPError) as caught:
            self.upload(path)
        self.assertEqual(caught.exception.code, 400)

    def test_audio_endpoint_honours_ranges(self):
        job = self.upload(sample_wav(self.directory))["job"]
        response = self.get(
            "/api/studio/audio?id=" + quote(job["id"]),
            headers={"Range": "bytes=0-99"},
        )
        self.assertEqual(response.status, 206)
        self.assertEqual(response.headers.get("Content-Range").split("/")[0], "bytes 0-99")
        self.assertEqual(len(response.read()), 100)

    def test_transcribe_with_the_fake_backend(self):
        job = self.upload(sample_wav(self.directory))["job"]
        started = json.loads(
            self.post("/api/studio/transcribe", {"id": job["id"]}).read().decode("utf-8")
        )
        self.assertEqual(started["job"]["status"], "running")

        latest = None
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            latest = json.loads(
                self.get("/api/studio/job?id=" + quote(job["id"]))
                .read()
                .decode("utf-8")
            )["job"]
            if latest["status"] != "running":
                break
            time.sleep(0.2)
        self.assertEqual(latest["status"], "done", latest.get("error"))
        self.assertEqual(len(latest["segments"]), 2)
        self.assertIn("سلام", latest["text"])

    def test_save_uses_the_native_dialog_then_writes(self):
        job = self.upload(sample_wav(self.directory))["job"]
        started = json.loads(
            self.post("/api/studio/transcribe", {"id": job["id"]}).read().decode("utf-8")
        )
        self.assertTrue(started["ok"])
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            latest = json.loads(
                self.get("/api/studio/job?id=" + quote(job["id"]))
                .read()
                .decode("utf-8")
            )["job"]
            if latest["status"] != "running":
                break
            time.sleep(0.2)
        self.assertEqual(latest["status"], "done", latest.get("error"))

        target = self.directory / "out.srt"
        with mock.patch.object(web_server, "save_file", return_value=str(target)):
            response = json.loads(
                self.post(
                    "/api/studio/save",
                    {
                        "id": job["id"],
                        "format": "srt",
                        "segments": latest["segments"],
                    },
                )
                .read()
                .decode("utf-8")
            )
        self.assertTrue(response["ok"])
        self.assertEqual(response["path"], str(target))
        content = target.read_text(encoding="utf-8")
        self.assertIn("-->", content)
        self.assertIn("سلام", content)

    def test_save_cancelled_writes_nothing(self):
        job = self.upload(sample_wav(self.directory))["job"]
        with mock.patch.object(web_server, "save_file", return_value=None):
            response = json.loads(
                self.post(
                    "/api/studio/save",
                    {
                        "id": job["id"],
                        "format": "txt",
                        "segments": [{"start": 0, "end": 1, "text": "x"}],
                    },
                )
                .read()
                .decode("utf-8")
            )
        self.assertTrue(response["ok"])
        self.assertTrue(response["cancelled"])

    def test_delete_removes_file_and_history_entry(self):
        job = self.upload(sample_wav(self.directory))["job"]
        audio = self.shell.studio.get(job["id"]).path
        self.assertTrue(audio.is_file())
        result = json.loads(
            self.post("/api/studio/delete", {"id": job["id"]}).read().decode("utf-8")
        )
        self.assertTrue(result["deleted"])
        self.assertFalse(audio.is_file())
        history = json.loads(self.get("/api/studio/history").read().decode("utf-8"))
        self.assertEqual(history["jobs"], [])


if __name__ == "__main__":
    unittest.main()
