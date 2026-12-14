import contextlib
import io
import json
import sys
import tempfile
import unittest
from array import array
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "core"))

from voicecore.audio import write_wav
from voicecore.cli import main


class CliTests(unittest.TestCase):
    def test_transcribe_fake_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "sample.wav"
            write_wav(path, (array("h", [0]) * 16000).tobytes())

            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                code = main(
                    [
                        "transcribe",
                        str(path),
                        "--backend",
                        "fake",
                        "--text",
                        "سلام علي",
                        "--json",
                    ]
                )

        self.assertEqual(code, 0)
        event = json.loads(output.getvalue())
        self.assertEqual(event["type"], "final")
        self.assertEqual(event["text"], "سلام علی")
        self.assertEqual(event["duration_ms"], 1000)

    def test_transcribe_plain_text(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "sample.wav"
            write_wav(path, b"\x00\x00" * 160)

            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                code = main(
                    ["transcribe", str(path), "--backend", "fake", "--text", "تست"]
                )

        self.assertEqual(code, 0)
        self.assertEqual(output.getvalue().strip(), "تست")

    def test_tinyasr_requires_directory(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "sample.wav"
            write_wav(path, b"\x00\x00" * 160)
            with self.assertRaises(SystemExit) as ctx:
                main(["transcribe", str(path), "--backend", "tinyasr"])
        self.assertIn("tinyasr-dir", str(ctx.exception.code))

    def test_tinyasr_missing_files_are_reported(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "sample.wav"
            empty = Path(tmp) / "models"
            empty.mkdir()
            write_wav(path, b"\x00\x00" * 160)
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                code = main(
                    [
                        "transcribe",
                        str(path),
                        "--backend",
                        "tinyasr",
                        "--tinyasr-dir",
                        str(empty),
                    ]
                )
        self.assertEqual(code, 2)
        self.assertIn("tinyasr files are missing", err.getvalue())

    def test_run_accepts_overlay_style(self):
        sys.path.insert(0, str(ROOT / "clients" / "windows"))
        from typi3t_client.cli import _build_parser

        parser = _build_parser()
        args = parser.parse_args(["run", "--overlay-style", "tk"])
        self.assertEqual(args.overlay_style, "tk")
        args = parser.parse_args(["run"])
        self.assertIsNone(args.overlay_style)

    def test_diarize_without_models_is_reported(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "sample.wav"
            write_wav(path, b"\x00\x00" * 16000)
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                code = main(
                    [
                        "transcribe",
                        str(path),
                        "--backend",
                        "fake",
                        "--diarize",
                        "--diarization-dir",
                        tmp,
                    ]
                )
        self.assertEqual(code, 2)
        self.assertIn("diarization model missing", err.getvalue())

    @mock.patch("voicecore.diarize._sherpa")
    def test_broken_models_are_reported(self, load_sherpa):
        # Exercise the model-load failure even without the optional ASR runtime.
        loader = load_sherpa.return_value.OfflineSpeakerDiarization
        loader.side_effect = RuntimeError("invalid model data")
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "sample.wav"
            write_wav(path, b"\x00\x00" * 16000)
            for name in ("segmentation.onnx", "embedding.onnx"):
                (Path(tmp) / name).write_bytes(b"")
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                code = main(
                    [
                        "transcribe",
                        str(path),
                        "--backend",
                        "fake",
                        "--diarize",
                        "--diarization-dir",
                        tmp,
                    ]
                )
        loader.assert_called_once()
        self.assertEqual(code, 1)
        self.assertIn("cannot load diarization models: invalid model data", err.getvalue())

    def test_settings_command_spawns_the_same_client(self):
        sys.path.insert(0, str(ROOT / "clients" / "windows"))
        from typi3t_client.cli import settings_command

        command = settings_command("C:/cfg.json")
        self.assertIn("-m", command)
        self.assertIn("typi3t_client", command)
        self.assertEqual(command[-1], "settings")
        self.assertIn("C:/cfg.json", command)


if __name__ == "__main__":
    unittest.main()
