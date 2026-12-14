"""Energy-based speech segmentation for batch recordings.

The streaming client has its own segmenter tuned for live dictation. Studio
works on files instead: it needs the offsets of every utterance to build
timestamps and subtitles, so this module returns spans with ``start``/``end``.
"""

from __future__ import annotations

from dataclasses import dataclass

from .audio import AudioClip


@dataclass(frozen=True)
class SegmentOptions:
    """Tuning knobs for :func:`split_speech`."""

    frame_ms: int = 20
    threshold: float = 0.02
    silence_seconds: float = 0.6
    min_seconds: float = 0.4
    max_seconds: float = 18.0
    padding_seconds: float = 0.15

    def __post_init__(self) -> None:
        if self.frame_ms <= 0:
            raise ValueError("frame_ms must be positive")
        if not 0.0 <= self.threshold <= 1.0:
            raise ValueError("threshold must be between 0 and 1")
        if self.silence_seconds <= 0:
            raise ValueError("silence_seconds must be positive")
        if self.min_seconds <= 0:
            raise ValueError("min_seconds must be positive")
        if self.max_seconds < self.min_seconds:
            raise ValueError("max_seconds must be >= min_seconds")
        if self.padding_seconds < 0:
            raise ValueError("padding_seconds must not be negative")


@dataclass(frozen=True)
class SpeechSpan:
    start: float
    end: float
    pcm: bytes

    @property
    def seconds(self) -> float:
        return max(0.0, self.end - self.start)


def _frame_rms(frame: bytes) -> float:
    try:
        import numpy as np
    except ImportError:  # pragma: no cover - numpy ships with the core deps
        if not frame:
            return 0.0
        total = 0.0
        count = 0
        for index in range(0, len(frame) - 1, 2):
            value = int.from_bytes(frame[index : index + 2], "little", signed=True)
            total += value * value
            count += 1
        return (total / count) ** 0.5 / 32768.0 if count else 0.0

    samples = np.frombuffer(frame, dtype="<i2")
    if samples.size == 0:
        return 0.0
    values = samples.astype("float32") / 32768.0
    return float((values * values).mean() ** 0.5)


def split_speech(
    clip: AudioClip,
    options: SegmentOptions | None = None,
) -> list[SpeechSpan]:
    """Split ``clip`` into voiced spans, trimming leading/trailing silence."""
    opts = options or SegmentOptions()
    rate = clip.sample_rate
    if rate <= 0:
        raise ValueError("sample_rate must be positive")

    frame_bytes = max(2, int(rate * opts.frame_ms / 1000) * 2)
    frame_seconds = frame_bytes / (2.0 * rate)
    silence_frames = max(1, int(round(opts.silence_seconds / frame_seconds)))
    min_frames = max(1, int(round(opts.min_seconds / frame_seconds)))
    max_frames = max(min_frames, int(round(opts.max_seconds / frame_seconds)))
    pad_frames = max(0, int(round(opts.padding_seconds / frame_seconds)))

    spans: list[SpeechSpan] = []
    frames: list[bytes] = []
    voiced: list[bool] = []
    numbers: list[int] = []
    silence_run = 0
    started = False

    def reset() -> None:
        nonlocal frames, voiced, numbers, silence_run, started
        frames = []
        voiced = []
        numbers = []
        silence_run = 0
        started = False

    def finish() -> SpeechSpan | None:
        nonlocal frames, voiced, numbers, silence_run, started
        if not frames:
            reset()
            return None

        first = next((index for index, loud in enumerate(voiced) if loud), None)
        if first is None:
            reset()
            return None
        last = len(voiced) - 1 - next(
            index for index, loud in enumerate(reversed(voiced)) if loud
        )
        if last - first + 1 < min_frames:
            # Too short to stand alone: keep the voiced core so the next words
            # are transcribed together with it instead of being dropped.
            frames = frames[first : last + 1]
            voiced = voiced[first : last + 1]
            numbers = numbers[first : last + 1]
            silence_run = 0
            started = True
            return None

        low = max(0, first - pad_frames)
        high = min(len(frames), last + 1 + pad_frames)
        pcm = b"".join(frames[low:high])
        start = numbers[low] * frame_seconds
        end = (numbers[high - 1] + 1) * frame_seconds
        reset()
        if not pcm:
            return None
        return SpeechSpan(start=start, end=end, pcm=pcm)

    offset = 0
    frame_index = 0
    total = len(clip.pcm)
    while offset < total:
        frame = clip.pcm[offset : offset + frame_bytes]
        offset += frame_bytes
        loud = _frame_rms(frame) >= opts.threshold
        index = frame_index
        frame_index += 1

        if not started:
            if not loud:
                continue
            started = True

        frames.append(frame)
        voiced.append(loud)
        numbers.append(index)
        silence_run = 0 if loud else silence_run + 1

        if silence_run >= silence_frames or len(frames) >= max_frames:
            span = finish()
            if span is not None:
                spans.append(span)

    tail = finish()
    if tail is not None:
        spans.append(tail)
    return spans
