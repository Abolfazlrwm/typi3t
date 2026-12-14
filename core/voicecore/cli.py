"""Command line entry point for the typi3t core."""

from __future__ import annotations

import argparse
import asyncio
import json
import secrets
import sys
from pathlib import Path

from . import __version__
from .asr import (
    AsrError,
    AsrUnavailable,
    FakeTranscriber,
    ShenavaTranscriber,
    TinyAsrTranscriber,
)
from .audio import AudioClip, WavError, load_wav
from .protocol import dumps, final
from .text import normalize_persian, post_process


def _enable_utf8_console() -> None:
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            try:
                reconfigure(encoding="utf-8", errors="replace")
            except (ValueError, OSError):
                pass


def _add_backend_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--backend",
        choices=("fake", "shenava", "tinyasr"),
        default="fake",
        help="ASR backend (default: fake)",
    )
    parser.add_argument(
        "--text",
        default="سلام، این یک تست است.",
        help="fixed transcript for the fake backend",
    )
    parser.add_argument(
        "--model-dir",
        default=None,
        help="Shenava model directory (model.onnx + tokens.txt)",
    )
    parser.add_argument(
        "--tinyasr-dir",
        default=None,
        help="tinyasr directory (tinyasr.dll + en-fa.tzf + silero_vad.onnx)",
    )
    parser.add_argument(
        "--beam",
        type=int,
        default=4,
        help="tinyasr beam width (0 default, 1 greedy; default: 4)",
    )
    parser.add_argument(
        "--langs",
        default="fa",
        help="tinyasr languages, comma separated (default: fa; 'fa,en' lets it pick)",
    )
    parser.add_argument(
        "--threads",
        type=int,
        default=4,
        help="thread count for the ASR backend (default: 4)",
    )
    parser.add_argument(
        "--no-fa-post",
        action="store_true",
        help="disable Persian post-processing (numbers, می/نمی joining)",
    )


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="typi3t",
        description="typi3t local voice core",
    )
    parser.add_argument("--version", action="version", version=__version__)
    subparsers = parser.add_subparsers(dest="command", required=True)

    transcribe = subparsers.add_parser(
        "transcribe",
        help="transcribe a WAV file and print the text",
    )
    transcribe.add_argument("wav", help="path to a PCM WAV file")
    _add_backend_options(transcribe)
    transcribe.add_argument(
        "--json",
        action="store_true",
        help="print a protocol final event instead of plain text",
    )
    transcribe.add_argument(
        "--timestamps",
        action="store_true",
        help="split on pauses and print timed segments (a JSON list with --json)",
    )
    transcribe.add_argument(
        "--silence",
        type=float,
        default=0.6,
        help="pause length that ends a timed segment (default: 0.6s)",
    )
    transcribe.add_argument(
        "--threshold",
        type=float,
        default=0.02,
        help="voiced/unvoiced RMS threshold for timed segments (default: 0.02)",
    )
    transcribe.add_argument(
        "--max-segment",
        type=float,
        default=18.0,
        help="longest timed segment before a forced split (default: 18s)",
    )
    transcribe.add_argument(
        "--diarize",
        action="store_true",
        help="label the timeline by speaker (classroom/meeting recordings)",
    )
    transcribe.add_argument(
        "--diarization-dir",
        default=None,
        help="directory with segmentation.onnx + embedding.onnx",
    )
    transcribe.add_argument(
        "--speakers",
        type=int,
        default=-1,
        help="expected number of speakers when diarizing (-1 = detect)",
    )
    transcribe.add_argument(
        "--speaker",
        default=None,
        help="keep one voice: its printed number, or 'most' for the main speaker",
    )
    transcribe.add_argument(
        "--speaker-ref",
        default=None,
        help="WAV sample of the voice to keep (picks the matching speaker)",
    )
    transcribe.add_argument(
        "--plain",
        action="store_true",
        help="diarized output without time stamps and speaker labels",
    )

    serve = subparsers.add_parser(
        "serve",
        help="run the local WebSocket bridge",
    )
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=0)
    serve.add_argument(
        "--token",
        default=None,
        help="bearer token (default: generated and printed)",
    )
    _add_backend_options(serve)

    bench = subparsers.add_parser(
        "bench",
        help="measure transcription latency on a WAV file",
    )
    bench.add_argument("wav", help="path to a PCM WAV file")
    _add_backend_options(bench)
    bench.add_argument("--iterations", type=int, default=5)
    bench.add_argument("--warmup", type=int, default=1)
    bench.add_argument("--json", action="store_true")

    return parser


def _make_transcriber(args: argparse.Namespace):
    if args.backend == "fake":
        return FakeTranscriber(args.text)

    if args.backend == "tinyasr":
        if not args.tinyasr_dir:
            raise SystemExit("--tinyasr-dir is required for the tinyasr backend")
        return TinyAsrTranscriber(
            args.tinyasr_dir,
            num_threads=args.threads,
            beam=args.beam,
            languages=args.langs,
        )

    if not args.model_dir:
        raise SystemExit("--model-dir is required for the shenava backend")
    return ShenavaTranscriber(args.model_dir, num_threads=args.threads)


def _cmd_transcribe(args: argparse.Namespace) -> int:
    clip = load_wav(args.wav)
    transcriber = _make_transcriber(args)
    try:
        if args.timestamps:
            return _transcribe_timed(args, clip, transcriber)
        if args.diarize or args.speaker or args.speaker_ref:
            return _transcribe_diarized(args, clip, transcriber)
        text = normalize_persian(transcriber.transcribe(clip))
        if not args.no_fa_post:
            text = post_process(text)
    finally:
        transcriber.close()

    if args.json:
        print(dumps(final("cli", segment=0, text=text, duration_ms=clip.duration_ms)))
    else:
        print(text)
    return 0


def default_diarization_dir() -> Path:
    """Where the shipped app keeps the diarization models."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent / "models" / "diarization"
    return Path.cwd() / "models" / "diarization"


def _transcribe_diarized(args: argparse.Namespace, clip, transcriber) -> int:
    """Split by speaker, optionally keep one voice, transcribe each turn."""
    from .diarize import Diarizer, DiarizeError, SpeakerEmbedder, main_speaker, merge_turns
    from .lecture import (
        LectureLine,
        best_match,
        format_lines,
        speaker_embeddings,
        speaker_order,
        slice_pcm,
    )

    directory = args.diarization_dir or default_diarization_dir()
    from .diarize import model_paths

    try:
        model_paths(directory)
    except DiarizeError as exc:
        print(
            "error: %s\nRun scripts/get-diarization-models.ps1, or pass --diarization-dir PATH."
            % exc,
            file=sys.stderr,
        )
        return 2

    try:
        diarizer = Diarizer(
            directory,
            num_speakers=args.speakers if args.speakers and args.speakers > 0 else -1,
        )
        turns = merge_turns(diarizer.run(clip.pcm))
    except DiarizeError as exc:
        print("error: %s" % exc, file=sys.stderr)
        return 1

    order = speaker_order(turns)
    if not turns:
        print("error: no speech found to diarize", file=sys.stderr)
        return 1

    keep: int | None = None
    if args.speaker:
        value = str(args.speaker).strip().lower()
        if value in ("most", "main"):
            keep = main_speaker(turns)
        else:
            try:
                position = int(value)
            except ValueError:
                print("error: --speaker must be a number or 'most'", file=sys.stderr)
                return 2
            if not 1 <= position <= len(order):
                print("error: --speaker must be between 1 and %d" % len(order), file=sys.stderr)
                return 2
            keep = order[position - 1]
    elif args.speaker_ref:
        try:
            reference = load_wav(args.speaker_ref)
            embedder = SpeakerEmbedder(directory)
            candidates = speaker_embeddings(turns, clip.pcm, embedder.embedding)
            keep, score = best_match(embedder.embedding(reference.pcm), candidates)
        except DiarizeError as exc:
            print("error: %s" % exc, file=sys.stderr)
            return 1
        print(
            "[voice] matched speaker %s (similarity %.2f)"
            % (order.index(keep) + 1 if keep in order else "?", score),
            file=sys.stderr,
        )
        if keep is None:
            print("error: no voice print matched the reference", file=sys.stderr)
            return 1

    lines: list[LectureLine] = []
    for turn in turns:
        if keep is not None and turn.speaker != keep:
            continue
        audio = slice_pcm(clip.pcm, turn.start, turn.end, clip.sample_rate)
        if not audio:
            continue
        text = normalize_persian(
            transcriber.transcribe(AudioClip(pcm=audio, sample_rate=clip.sample_rate))
        )
        if not args.no_fa_post:
            text = post_process(text)
        if text.strip():
            lines.append(LectureLine(turn.speaker, turn.start, turn.end, text.strip()))

    print(
        "[diarize] %d speaker(s), %d turn(s), kept %d"
        % (len(order), len(turns), len(lines)),
        file=sys.stderr,
    )

    if args.json:
        payload = [
            {
                "speaker": order.index(line.speaker) + 1 if line.speaker in order else 0,
                "start": round(line.start, 2),
                "end": round(line.end, 2),
                "text": line.text,
            }
            for line in lines
        ]
        print(json.dumps(payload, ensure_ascii=False))
        return 0

    if args.plain:
        print("\n".join(line.text for line in lines))
        return 0

    print(format_lines(lines, order))
    return 0


def _transcribe_timed(args: argparse.Namespace, clip, transcriber) -> int:
    """Split the file on pauses and transcribe every span (Studio/subtitles)."""
    from .segments import SegmentOptions, split_speech

    options = SegmentOptions(
        threshold=args.threshold,
        silence_seconds=args.silence,
        max_seconds=args.max_segment,
    )
    spans = split_speech(clip, options)
    if not spans:
        print("error: no speech found", file=sys.stderr)
        return 1

    lines = []
    for span in spans:
        text = normalize_persian(
            transcriber.transcribe(
                AudioClip(pcm=span.pcm, sample_rate=clip.sample_rate)
            )
        )
        if not args.no_fa_post:
            text = post_process(text)
        if text.strip():
            lines.append(
                {
                    "start": round(span.start, 2),
                    "end": round(span.end, 2),
                    "text": text.strip(),
                }
            )

    if args.json:
        print(json.dumps(lines, ensure_ascii=False))
        return 0

    for line in lines:
        print(
            "[%s–%s] %s"
            % (
                _format_clock(line["start"]),
                _format_clock(line["end"]),
                line["text"],
            )
        )
    return 0


def _format_clock(seconds: float) -> str:
    whole = max(0, int(seconds))
    return "%02d:%02d" % (whole // 60, whole % 60)


def _cmd_bench(args: argparse.Namespace) -> int:
    from .bench import run_benchmark

    clip = load_wav(args.wav)
    transcriber = _make_transcriber(args)
    try:
        result = run_benchmark(
            clip,
            transcriber,
            iterations=args.iterations,
            warmup=args.warmup,
        )
    finally:
        transcriber.close()

    if args.json:
        print(json.dumps(result.to_dict(), ensure_ascii=False))
    else:
        print(
            "%s: p50=%.1fms p95=%.1fms (audio=%dms) -> %s"
            % (
                result.backend,
                result.p50_ms,
                result.p95_ms,
                result.audio_ms,
                result.text,
            )
        )
    return 0


def _cmd_serve(args: argparse.Namespace) -> int:
    from .server import VoiceServer

    token = args.token if args.token is not None else secrets.token_urlsafe(24)
    transcriber = _make_transcriber(args)
    server = VoiceServer(
        transcriber,
        host=args.host,
        port=args.port,
        token=token,
        fa_post=not args.no_fa_post,
    )

    async def run() -> None:
        await server.start()
        try:
            print(
                "READY ws://%s:%d/?token=%s" % (server.host, server.port, token),
                flush=True,
            )
            await server.serve_forever()
        finally:
            await server.close()
            transcriber.close()

    try:
        asyncio.run(run())
    except KeyboardInterrupt:
        return 0
    return 0


def main(argv: list[str] | None = None) -> int:
    _enable_utf8_console()
    parser = _build_parser()
    args = parser.parse_args(argv)

    if args.command == "transcribe" and args.timestamps and (
        args.diarize or args.speaker or args.speaker_ref
    ):
        print(
            "error: --timestamps cannot be combined with --diarize/--speaker",
            file=sys.stderr,
        )
        return 2

    try:
        if args.command == "transcribe":
            return _cmd_transcribe(args)
        if args.command == "serve":
            return _cmd_serve(args)
        if args.command == "bench":
            return _cmd_bench(args)
    except (WavError, AsrUnavailable) as exc:
        print("error: %s" % exc, file=sys.stderr)
        return 2
    except AsrError as exc:
        print("error: %s" % exc, file=sys.stderr)
        return 1

    parser.print_help()
    return 1
