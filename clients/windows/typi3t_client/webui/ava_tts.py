"""tiny-ava v2 offline TTS: a small Persian/English neural voice engine.

The model is a 4-voice bilingual Tacotron-style ONNX graph; Persian text is
phonemized by a BYT5-based G2P ONNX pair and English words come from a bundled
lexicon. This module ports the reference browser worker to Python so the shell
can render WAV files without a browser or a cloud call.

Attribution (CC BY 4.0): "Powered by tiny-ava (Mehdi Allahyari / OncillaAI)".
The models are downloaded on demand; nothing here ships model weights.
"""

from __future__ import annotations

import json
import re
import threading
import unicodedata
import wave
from pathlib import Path

SAMPLE_RATE = 24000
PEAK = 0.99
SENTENCE_SILENCE = 0.10
MAX_G2P_STEPS = 256

SYMBOLS = [
    "<pad>", "<bos>", "<eos>", "<sp>", "<unk>",
    ",", ".", "?", "!", ";", ":", '"', "'", "(", ")", "—", "…",
    "p", "b", "t", "d", "k", "ɡ", "f", "v", "θ", "ð", "s", "z", "ʃ", "ʒ", "h",
    "m", "n", "ŋ", "l", "ɹ", "j", "w", "tʃ", "dʒ", "ɾ", "ʔ", "q", "x", "r",
    "ə", "ɐ", "ɚ", "ᵻ", "ɪ", "i", "iː", "ɛ", "æ", "ʌ", "ɑː", "ɔ", "ɔː", "ʊ", "uː", "ɜː",
    "eɪ", "aɪ", "ɔɪ", "oʊ", "aʊ", "iə", "oː",
    "ɑːɹ", "ɔːɹ", "oːɹ", "ɪɹ", "ɛɹ", "ʊɹ", "aɪɚ", "aɪə", "əl", "n̩",
    "a", "e", "o", "u", "ɑ",
]
BOS, EOS, SP, UNK = "<bos>", "<eos>", "<sp>", "<unk>"
PUNCTUATION = {",", ".", "?", "!", ";", ":", '"', "'", "(", ")", "—", "…"}
SYMBOL_TO_ID = {symbol: index for index, symbol in enumerate(SYMBOLS)}
PHONE_SET = set(SYMBOLS[17:])
VOWELS = set(SYMBOLS[46:])
VOICES = ["parisa", "voa_man", "mana", "en_f2"]

REPR1_TO_IPA = {
    "a": "a", "A": "ɑ", "e": "e", "o": "o", "i": "i", "u": "u",
    "p": "p", "b": "b", "t": "t", "d": "d", "k": "k", "g": "ɡ", "q": "q", "?": "ʔ",
    "f": "f", "v": "v", "s": "s", "z": "z", "S": "ʃ", "Z": "ʒ", ";": "ʒ", "x": "x", "h": "h",
    "C": "tʃ", "j": "dʒ", "m": "m", "n": "n", "l": "l", "r": "r", "y": "j",
}

CHAR_MAP = {
    "\u064a": "\u06cc", "\u0649": "\u06cc", "\u0643": "\u06a9", "\u0629": "\u0647",
    "\u06c0": "\u0647", "\u0623": "\u0627", "\u0625": "\u0627", "\u0671": "\u0627",
    "\u0640": "", "\u200b": "", "\u200d": "", "\ufeff": "", "\u00a0": " ",
    "،": ",", "؟": "?", "؛": ";", "«": '"', "»": '"',
    "‘": "'", "’": "'", "“": '"', "”": '"', "–": "—", "―": "—",
}

EN_LETTERS = {
    "a": "ˈeɪ", "b": "b ˈiː", "c": "s ˈiː", "d": "d ˈiː", "e": "ˈiː", "f": "ˈɛ f",
    "g": "dʒ ˈiː", "h": "ˈeɪ tʃ", "i": "ˈaɪ", "j": "dʒ ˈeɪ", "k": "k ˈeɪ",
    "l": "ˈɛ l", "m": "ˈɛ m", "n": "ˈɛ n", "o": "ˈoʊ", "p": "p ˈiː",
    "q": "k j ˈuː", "r": "ˈɑːɹ", "s": "ˈɛ s", "t": "t ˈiː", "u": "j ˈuː",
    "v": "v ˈiː", "w": "d ˈʌ b əl j uː", "x": "ˈɛ k s", "y": "w ˈaɪ", "z": "z ˈiː",
}

REQUIRED_FILES = (
    "tiny-ava-v2.onnx",
    "tiny-ava-v2.json",
    "lexicon_en.tsv",
    "g2p/g2p_encoder.onnx",
    "g2p/g2p_decoder.onnx",
)


class AvaError(RuntimeError):
    """A user-facing tiny-ava problem (missing model, bad text, runtime)."""


def voice_labels() -> list[dict]:
    return [
        {"code": "parisa", "label": "پریسا (فارسی)"},
        {"code": "mana", "label": "مانا (فارسی)"},
        {"code": "voa_man", "label": "مرد (فارسی/انگلیسی)"},
        {"code": "en_f2", "label": "English (female)"},
    ]


def missing_files(models_dir: Path) -> list[str]:
    return [name for name in REQUIRED_FILES if not (models_dir / name).is_file()]


# -- text normalization ----------------------------------------------------


def normalize_text(text: str) -> str:
    value = unicodedata.normalize("NFC", text or "")
    out = "".join(CHAR_MAP.get(ch, ch) for ch in value)
    out = re.sub(r"[\u064b-\u064d\u0652-\u065f\u0670]", "", out)
    out = re.sub(r"\.{3,}", "…", out)
    out = re.sub(r"-{2,}|\s-\s", "—", out)
    out = re.sub(r"\u200c+", "\u200c", out)
    out = re.sub(r"\s+\u200c|\u200c\s+", " ", out)
    return re.sub(r"\s+", " ", out).strip()


def split_sentences(text: str) -> list[str]:
    cleaned = re.sub(r"[\s\ufeff]+", " ", text or "").strip()
    if not cleaned:
        return []
    raw = [part.strip() for part in re.split(r"(?<=[.!?؟…])\s+", cleaned)]
    raw = [part for part in raw if _has_letter_or_digit(part)]
    result: list[str] = []
    for sentence in raw:
        if len(sentence) <= 95:
            result.append(sentence)
            continue
        clauses = [
            part.strip()
            for part in re.split(r"(?<=[،,؛;:—])\s+", sentence)
        ]
        clauses = [part for part in clauses if _has_letter_or_digit(part)]
        if len(clauses) > 1:
            result.extend(clauses)
        else:
            result.append(sentence)
    return result


def _has_letter_or_digit(text: str) -> bool:
    return any(ch.isalpha() or ch.isdigit() for ch in text)


def _ensure_mark(text: str) -> str:
    value = text.strip()
    if not value:
        return value
    return value if value[-1] in ".!؟?…،,;؛:" else value + "."


def _split_punct_chunks(text: str) -> list[tuple[bool, str]]:
    pieces: list[tuple[bool, str]] = []
    start = 0
    for index, ch in enumerate(text):
        if ch not in PUNCTUATION:
            continue
        previous = text[index - 1] if index > 0 else ""
        following = text[index + 1] if index + 1 < len(text) else ""
        if ch == "'" and previous.isalnum() and following.isalnum():
            # Keep contractions such as "don't" together.
            if previous.isascii() and following.isascii():
                continue
        if ch in ".,:" and previous.isdigit() and following.isdigit():
            continue
        segment = text[start:index].strip()
        if segment:
            pieces.append((False, segment))
        pieces.append((True, ch))
        start = index + 1
    tail = text[start:].strip()
    if tail:
        pieces.append((False, tail))
    return pieces


def _lang_spans(piece: str) -> list[tuple[str, str]]:
    has_fa = any("\u0600" <= ch <= "\u06ff" for ch in piece)
    has_en = any(ch.isascii() and ch.isalpha() for ch in piece)
    if has_fa and not has_en:
        return [("fa", piece)]
    if has_en and not has_fa:
        return [("en", piece)]
    if not has_fa and not has_en:
        return [("fa", piece)]
    spans: list[tuple[str, str]] = []
    current = None
    buffer: list[str] = []
    for token in piece.split():
        if any("\u0600" <= ch <= "\u06ff" for ch in token):
            lang = "fa"
        elif any(ch.isascii() and ch.isalpha() for ch in token):
            lang = "en"
        else:
            lang = current or "fa"
        if current and lang != current:
            spans.append((current, " ".join(buffer)))
            buffer = []
        current = lang
        buffer.append(token)
    if buffer and current:
        spans.append((current, " ".join(buffer)))
    return spans


# -- G2P helpers -----------------------------------------------------------


def _byt5_encode(text: str) -> list[int]:
    data = text.encode("utf-8")
    return [byte + 3 for byte in data] + [1]


def _byt5_decode(ids: list[int]) -> str:
    data = bytes(value - 3 for value in ids if 3 <= value <= 258)
    return data.decode("utf-8", "ignore").strip()


def _repr1_to_words(repr1: str) -> list[list[tuple[str, int]]]:
    words: list[list[tuple[str, int]]] = []
    for raw in repr1.strip().split():
        if not raw:
            continue
        match = re.match(r"^(.*?)-(ye|e)$", raw)
        stem = match.group(1).replace("-", "") if (match and match.group(1)) else raw.replace("-", "")
        ez = match.group(2) if (match and match.group(1)) else ""
        if len(stem) >= 2 and stem[0] == "?" and stem[1] in "aAeoiu":
            stem = stem[1:]
        phones: list[tuple[str, int]] = []
        index = 0
        while index < len(stem):
            if index + 1 < len(stem) and stem[index] == "z" and stem[index + 1] == "h":
                phones.append(("ʒ", 0))
                index += 2
                continue
            ipa = REPR1_TO_IPA.get(stem[index])
            if ipa:
                phones.append((ipa, 0))
            index += 1
        for position in range(len(phones) - 1, -1, -1):
            if phones[position][0] in VOWELS:
                phones[position] = (phones[position][0], 1)
                break
        if ez:
            for ch in ez:
                ipa = REPR1_TO_IPA.get(ch)
                if ipa:
                    phones.append((ipa, 2 if ipa in VOWELS else 0))
        if phones:
            words.append(phones)
    return words


def _en_rule_fallback(word: str) -> str:
    out: list[str] = []
    index = 0
    while index < len(word):
        rest = word[index:]
        if rest.startswith("tion"):
            out.extend(["ʃ", "ə", "n"])
            index += 4
        elif rest.startswith("ch"):
            out.append("tʃ")
            index += 2
        elif rest.startswith("sh"):
            out.append("ʃ")
            index += 2
        elif rest.startswith("th"):
            out.append("θ")
            index += 2
        elif rest.startswith("ph"):
            out.append("f")
            index += 2
        elif rest.startswith("ng"):
            out.append("ŋ")
            index += 2
        elif rest.startswith("ee") or rest.startswith("ea"):
            out.append("iː")
            index += 2
        elif rest.startswith("oo"):
            out.append("uː")
            index += 2
        elif rest.startswith("ou") or rest.startswith("ow"):
            out.append("aʊ")
            index += 2
        elif rest.startswith("ai") or rest.startswith("ay"):
            out.append("eɪ")
            index += 2
        elif rest.startswith("ck"):
            out.append("k")
            index += 2
        else:
            single = {
                "a": "æ", "b": "b", "c": "k", "d": "d", "e": "ɛ", "f": "f",
                "g": "ɡ", "h": "h", "i": "ɪ", "j": "dʒ", "k": "k", "l": "l",
                "m": "m", "n": "n", "o": "ɑː", "p": "p", "q": "k", "r": "ɹ",
                "s": "s", "t": "t", "u": "ʌ", "v": "v", "w": "w", "x": "k s",
                "y": "j", "z": "z",
            }.get(word[index])
            if single:
                out.extend(single.split(" "))
            index += 1
    return " ".join(out)


def _english_to_words(span: str, lexicon: dict[str, str]) -> list[list[tuple[str, int]]]:
    spaced = re.sub(r"([a-z])([A-Z])", r"\1 \2", span)
    words: list[list[tuple[str, int]]] = []
    for match in re.finditer(r"[A-Za-z]+(?:'[A-Za-z]+)?", spaced):
        word = match.group(0)
        low = word.lower()
        ipa = lexicon.get(low)
        if not ipa:
            if (2 <= len(word) <= 4 and word.isupper() and not any(v in word for v in "AEIOU")) or word in {
                "AI", "UI", "UX", "ID", "OS", "TV", "PC", "OK", "FT",
            }:
                ipa = " ".join(EN_LETTERS.get(ch, "") for ch in low).strip()
            elif low.endswith("s") and low[:-1] in lexicon:
                ipa = lexicon[low[:-1]] + " z"
            elif low.endswith("ing") and (low[:-3] in lexicon or low[:-3] + "e" in lexicon):
                ipa = (lexicon.get(low[:-3]) or lexicon.get(low[:-3] + "e") or "") + " ɪ ŋ"
            elif low.endswith("ed") and (low[:-2] in lexicon or low[:-2] + "e" in lexicon):
                ipa = (lexicon.get(low[:-2]) or lexicon.get(low[:-2] + "e") or "") + " d"
            else:
                ipa = _en_rule_fallback(low)
        units: list[tuple[str, int]] = []
        for unit in ipa.split():
            if not unit:
                continue
            level = 0
            if unit.startswith("ˈ"):
                level, unit = 1, unit[1:]
            elif unit.startswith("ˌ"):
                level, unit = 2, unit[1:]
            if unit in PHONE_SET:
                units.append((unit, level))
        if units:
            words.append(units)
    return words


# -- ONNX engine -----------------------------------------------------------


class _AvaEngine:
    def __init__(self, models_dir: Path) -> None:
        try:
            import onnxruntime as ort
        except ImportError as exc:  # pragma: no cover - depends on install
            raise AvaError(
                "موتور tiny-ava نصب نشده؛ بستهٔ onnxruntime را نصب کن "
                "(pip install onnxruntime) یا از صفحهٔ ترجمه دکمهٔ نصب را بزن."
            ) from exc

        self.models_dir = Path(models_dir)
        missing = missing_files(self.models_dir)
        if missing:
            raise AvaError(
                "فایل‌های tiny-ava کامل نیست: %s — دکمهٔ «نصب مدل» را بزن."
                % "، ".join(missing)
            )

        options = ort.SessionOptions()
        options.intra_op_num_threads = 1
        options.inter_op_num_threads = 1
        try:
            self.tts = ort.InferenceSession(
                str(self.models_dir / "tiny-ava-v2.onnx"),
                sess_options=options,
                providers=["CPUExecutionProvider"],
            )
            self.g2p_enc = ort.InferenceSession(
                str(self.models_dir / "g2p" / "g2p_encoder.onnx"),
                sess_options=options,
                providers=["CPUExecutionProvider"],
            )
            self.g2p_dec = ort.InferenceSession(
                str(self.models_dir / "g2p" / "g2p_decoder.onnx"),
                sess_options=options,
                providers=["CPUExecutionProvider"],
            )
        except Exception as exc:  # noqa: BLE001 - surface a short message
            raise AvaError("بارگذاری مدل tiny-ava ناموفق بود: %s" % exc) from exc

        self.lexicon = self._load_lexicon(self.models_dir / "lexicon_en.tsv")
        self.config = self._load_config(self.models_dir / "tiny-ava-v2.json")
        self.symbols = self.config.get("symbols") or SYMBOLS
        self.symbol_to_id = {symbol: index for index, symbol in enumerate(self.symbols)}
        self.allowed_phones = set(self.symbols[17:])
        self.vowels = set(self.symbols[46:])
        self.voices = self.config.get("voices") or VOICES

    @staticmethod
    def _load_config(path: Path) -> dict:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return data if isinstance(data, dict) else {}

    @staticmethod
    def _load_lexicon(path: Path) -> dict[str, str]:
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return {}
        lexicon: dict[str, str] = {}
        for line in text.splitlines():
            tab = line.find("\t")
            if tab > 0:
                lexicon[line[:tab]] = line[tab + 1 :].strip()
        return lexicon

    # -- phonemes ---------------------------------------------------------

    def _run_fa_g2p(self, clause: str) -> str:
        import numpy as np

        ids = _byt5_encode(clause)
        source_len = len(ids)
        input_ids = np.asarray([ids], dtype=np.int64)
        attention = np.ones((1, source_len), dtype=np.int64)
        encoded = self.g2p_enc.run(
            None,
            {"input_ids": input_ids, "attention_mask": attention},
        )[0]

        decoded = [0]
        for _ in range(MAX_G2P_STEPS):
            decoder_ids = np.asarray([decoded], dtype=np.int64)
            logits = self.g2p_dec.run(
                None,
                {
                    "decoder_input_ids": decoder_ids,
                    "encoder_hidden_states": encoded,
                    "encoder_attention_mask": attention,
                },
            )[0]
            row = np.asarray(logits)[0, -1]
            best = int(row.argmax())
            if best == 1:
                break
            decoded.append(best)
        return _byt5_decode(decoded[1:])

    def _phonemize(self, sentence: str) -> tuple[list[str], list[int]] | None:
        normalized = normalize_text(_ensure_mark(sentence))
        symbols: list[str] = [BOS]
        stress: list[int] = [0]
        for is_punct, value in _split_punct_chunks(normalized):
            if is_punct:
                if symbols[-1] != value and value in self.symbol_to_id:
                    symbols.append(value)
                    stress.append(0)
                continue
            for lang, span in _lang_spans(value):
                if lang == "fa":
                    words = _repr1_to_words(self._run_fa_g2p(span))
                else:
                    words = _english_to_words(span, self.lexicon)
                for word in words:
                    previous = symbols[-1]
                    if previous in self.allowed_phones or previous == UNK:
                        symbols.append(SP)
                        stress.append(0)
                    for phone, level in word:
                        if phone in self.allowed_phones:
                            symbols.append(phone)
                            stress.append(level)
                        else:
                            symbols.append(UNK)
                            stress.append(0)
        symbols.append(EOS)
        stress.append(0)
        if not any(symbol in self.allowed_phones for symbol in symbols):
            return None
        return symbols, stress

    # -- synthesis --------------------------------------------------------

    def synthesize(
        self,
        text: str,
        target: Path,
        voice: str = "parisa",
        speed: float = 1.0,
        pitch_shift: float = 0.0,
        pitch_range: float = 1.05,
    ) -> Path:
        import numpy as np

        voice_id = self.voices.index(voice) if voice in self.voices else 0
        sentences = split_sentences(text)
        if not sentences:
            raise AvaError("متنی برای خواندن نیست.")

        waves: list = []
        for sentence in sentences:
            phonemes = self._phonemize(sentence)
            if phonemes is None:
                continue
            symbols, stress = phonemes
            ids = np.asarray([[self.symbol_to_id.get(symbol, 0) for symbol in symbols]], dtype=np.int64)
            stress_ids = np.asarray([stress], dtype=np.int64)
            audio = self.tts.run(
                None,
                {
                    "tokens": ids,
                    "stress": stress_ids,
                    "voice": np.asarray([voice_id], dtype=np.int64),
                    "speed": np.asarray([speed], dtype=np.float32),
                    "pitch_shift": np.asarray([pitch_shift], dtype=np.float32),
                    "pitch_range": np.asarray([pitch_range], dtype=np.float32),
                },
            )[0]
            wave = np.asarray(audio, dtype=np.float32).reshape(-1)
            waves.append(_limit_peak(wave))

        if not waves:
            raise AvaError("متن قابل خواندن پیدا نشد.")

        gap = np.zeros(int(SAMPLE_RATE * SENTENCE_SILENCE), dtype=np.float32)
        parts: list = []
        for index, wave in enumerate(waves):
            if index:
                parts.append(gap)
            parts.append(wave)
        merged = np.concatenate(parts) if parts else np.zeros(0, dtype=np.float32)
        _write_wav(Path(target), merged)
        return Path(target)


def _limit_peak(wave):
    import numpy as np

    peak = float(np.max(np.abs(wave))) if wave.size else 0.0
    if peak > PEAK and peak > 0:
        return (wave * (PEAK / peak)).astype(np.float32)
    return wave.astype(np.float32)


def _write_wav(path: Path, wave) -> None:
    import numpy as np

    path.parent.mkdir(parents=True, exist_ok=True)
    pcm = (np.clip(wave, -1.0, 1.0) * 32767.0).astype("<i2").tobytes()
    with wave_file(path) as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(SAMPLE_RATE)
        handle.writeframes(pcm)


def wave_file(path: Path):
    return wave.open(str(path), "wb")


_ENGINES: dict[str, _AvaEngine] = {}
_LOCK = threading.Lock()


def get_engine(models_dir: Path) -> _AvaEngine:
    key = str(Path(models_dir).resolve())
    with _LOCK:
        engine = _ENGINES.get(key)
        if engine is None:
            engine = _AvaEngine(Path(models_dir))
            _ENGINES[key] = engine
        return engine


def synthesize(
    text: str,
    target: Path,
    models_dir: Path,
    voice: str = "parisa",
    speed: float = 1.0,
) -> Path:
    engine = get_engine(Path(models_dir))
    return engine.synthesize(text, Path(target), voice=voice, speed=speed)
