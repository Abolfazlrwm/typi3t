import json
import os
import subprocess
import sys
import tempfile
import unittest
import wave
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "core"))
sys.path.insert(0, str(ROOT / "clients" / "windows"))

from typi3t_client.webui import ava_tts, tts  # noqa: E402


def write_silence(path: Path, seconds: float = 0.1, rate: int = 16000) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(rate)
        handle.writeframes(b"\x00\x00" * int(rate * seconds))
    return path


class AvaTextTests(unittest.TestCase):
    def test_normalize_text_folds_arabic_letters_and_punctuation(self):
        value = ava_tts.normalize_text("كتاب «سلام»...  دنيا")
        self.assertIn("کتاب", value)
        self.assertIn('"سلام"', value)
        self.assertIn("…", value)
        self.assertIn("دنیا", value)

    def test_split_sentences_splits_punctuation_and_long_clauses(self):
        self.assertEqual(
            ava_tts.split_sentences("یکی. دو؟ سه!"), ["یکی.", "دو؟", "سه!"]
        )
        long = "این یک بند بسیار طولانی است، " * 8
        pieces = ava_tts.split_sentences(long)
        self.assertGreater(len(pieces), 1)
        self.assertTrue(all(len(piece) <= 95 for piece in pieces))

    def test_repr1_to_words_marks_stress_and_ezafe(self):
        words = ava_tts._repr1_to_words("sAlAm dnyA-ye")
        self.assertEqual(len(words), 2)
        self.assertTrue(any(level == 1 for _, level in words[0]))
        self.assertTrue(any(level == 2 for _, level in words[1]))

    def test_phonemizer_skips_unpronounceable_text(self):
        engine = object.__new__(ava_tts._AvaEngine)
        engine.symbols = ava_tts.SYMBOLS
        engine.symbol_to_id = ava_tts.SYMBOL_TO_ID
        engine.allowed_phones = set(ava_tts.SYMBOLS[17:])
        engine.vowels = set(ava_tts.SYMBOLS[46:])
        engine.voices = ava_tts.VOICES
        engine.lexicon = {}
        engine._run_fa_g2p = lambda clause: "?"
        result = engine._phonemize("...")
        self.assertIsNone(result)


class EngineStatusTests(unittest.TestCase):
    def test_engines_report_missing_assets(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(
            os.environ, {"TYPI3T_TTS_DIR": tmp}
        ):
            engines = {item["code"]: item for item in tts.engine_status()}
        self.assertIn("sapi", engines)
        self.assertFalse(engines["piper"]["available"])
        self.assertIn("piper.exe", engines["piper"]["missing"])
        self.assertFalse(engines["ava"]["available"])
        self.assertTrue(engines["ava"]["missing"])

    def test_multi_codepoint_piper_voices_are_hidden(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(
            os.environ, {"TYPI3T_TTS_DIR": tmp}
        ):
            voices = Path(tmp) / "piper" / "voices"
            voices.mkdir(parents=True)
            (voices / "good.onnx").write_bytes(b"x")
            (voices / "good.onnx.json").write_text(
                json.dumps({"phoneme_id_map": {"a": [1], "b": [2]}}),
                encoding="utf-8",
            )
            (voices / "bad.onnx").write_bytes(b"x")
            (voices / "bad.onnx.json").write_text(
                json.dumps({"phoneme_id_map": {"aɪ": [1]}}),
                encoding="utf-8",
            )
            names = [item["code"] for item in tts.piper_voices()]
        self.assertEqual(names, ["good"])

    def test_install_rejects_non_downloadable_engines(self):
        with self.assertRaises(tts.TTSError):
            tts.install_engine("sapi")


class SynthesizeTests(unittest.TestCase):
    def test_rejects_empty_text_and_unknown_engine(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "out.wav"
            with self.assertRaises(tts.TTSError):
                tts.synthesize("   ", target)
            with self.assertRaises(tts.TTSError):
                tts.synthesize("سلام", target, engine="magic")

    def test_piper_command_and_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "out.wav"
            fake_exe = Path(tmp) / "piper" / "piper.exe"
            fake_exe.parent.mkdir(parents=True)
            fake_exe.write_bytes(b"x")
            model = Path(tmp) / "piper" / "voices" / "voice.onnx"
            model.parent.mkdir(parents=True)
            model.write_bytes(b"x")
            captured = {}

            def fake_run(command, **kwargs):
                captured["command"] = command
                captured["input"] = kwargs.get("input")
                write_silence(target)
                return subprocess.CompletedProcess(command, 0, b"", b"")

            with mock.patch.dict(
                os.environ, {"TYPI3T_TTS_DIR": tmp}
            ), mock.patch.object(
                tts, "piper_executable", return_value=fake_exe
            ), mock.patch.object(
                tts, "piper_voices", return_value=[{"code": "voice", "label": "voice"}]
            ), mock.patch.object(tts.subprocess, "run", side_effect=fake_run):
                result = tts._piper_synthesize(
                    "سلام", target, "voice", 1.25, 30
                )
        self.assertEqual(result, target)
        command = captured["command"]
        self.assertIn("--model", command)
        self.assertIn(str(model), command)
        self.assertIn("--length_scale", command)
        self.assertAlmostEqual(float(command[command.index("--length_scale") + 1]), 0.8)
        self.assertEqual(captured["input"], "سلام".encode("utf-8"))

    def test_sapi_engine_delegates_to_windows_voice(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "out.wav"
            with mock.patch(
                "typi3t_client.webui.translate.tts_to_wav",
                return_value=target,
            ) as renderer:
                result = tts.synthesize("سلام", target, engine="sapi", voice="V")
        self.assertEqual(result, target)
        renderer.assert_called_once()


class AvaEngineTests(unittest.TestCase):
    def test_missing_model_files_are_reported_before_inference(self):
        with tempfile.TemporaryDirectory() as tmp:
            missing = ava_tts.missing_files(Path(tmp))
        self.assertIn("tiny-ava-v2.onnx", missing)
        self.assertIn("g2p/g2p_encoder.onnx", missing)

    def test_engine_requires_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ava_tts.AvaError):
                ava_tts.get_engine(Path(tmp))


if __name__ == "__main__":
    unittest.main()
