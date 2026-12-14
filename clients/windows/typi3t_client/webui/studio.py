"""Studio: uploaded audio, timed transcription and export.

The web shell writes uploads to ``%APPDATA%\\typi3t\\studio`` and runs the core
CLI (``typi3t-core transcribe --timestamps``) in a worker thread. Jobs are kept
in ``history.json`` so the Studio list survives a restart; the oldest audio
files are pruned once the list grows past ``MAX_JOBS``.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import threading
import time
import uuid
import wave
from dataclasses import dataclass, field
from pathlib import Path

from .. import launcher
from ..config import ClientConfig, config_dir, load_config
from ..settings import guessed_model_dir, guessed_tinyasr_dir

AUDIO_EXTENSIONS = (".wav", ".mp3", ".m4a", ".ogg", ".flac", ".webm")
CONVERT_EXTENSIONS = (".mp3", ".m4a", ".ogg", ".flac", ".webm")
MAX_JOBS = 25
MAX_SEGMENTS = 10000
TRANSCRIBE_TIMEOUT = 3 * 60 * 60  # a long lecture on a slow CPU
# Keep the frozen core console from flashing a window over the shell.
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


class StudioError(RuntimeError):
    """Raised when an upload, transcription or export cannot be done."""


@dataclass
class StudioJob:
    id: str
    name: str
    file: str
    created: float
    status: str = "uploaded"  # uploaded | running | done | error | cancelled
    duration: float = 0.0
    segments: list[dict] = field(default_factory=list)
    text: str = ""
    error: str = ""
    diarize: bool = False
    speakers: int = -1
    process: subprocess.Popen | None = None
    cancelled: bool = False

    @property
    def path(self) -> Path:
        return Path(self.file)


def safe_name(raw: str) -> str:
    """Keep the display name short and free of path/control characters."""
    name = Path(str(raw or "")).name.strip()
    name = "".join(ch for ch in name if ch.isprintable() and ch not in '<>:"/\\|?*')
    if not name:
        name = "audio.wav"
    if not Path(name).suffix:
        name += ".wav"
    return name[:120]


def job_id() -> str:
    return uuid.uuid4().hex[:12]


def probe_duration(path: Path) -> float:
    """Duration in seconds for a usable WAV, otherwise ``StudioError``."""
    try:
        with wave.open(str(path), "rb") as wav:
            frames = wav.getnframes()
            rate = wav.getframerate()
            if rate <= 0:
                raise StudioError("invalid WAV sample rate")
            return frames / float(rate)
    except (wave.Error, EOFError) as exc:
        raise StudioError("cannot read WAV file: %s" % exc) from exc


def convert_to_wav(source: Path, target: Path) -> None:
    """Convert a compressed file with ffmpeg, when it is installed."""
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise StudioError(
            "MP3/M4A/FLAC بدون ffmpeg پشتیبانی نمی‌شود؛ WAV بده یا ffmpeg را نصب کن."
        )
    result = subprocess.run(
        [
            ffmpeg,
            "-y",
            "-i",
            str(source),
            "-ac",
            "1",
            "-ar",
            "16000",
            "-c:a",
            "pcm_s16le",
            str(target),
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=600,
    )
    if result.returncode != 0:
        tail = (result.stderr or "").strip().splitlines()[-3:]
        raise StudioError("ffmpeg: " + " | ".join(tail or ["conversion failed"]))


# -- export formats --------------------------------------------------------


def _srt_time(seconds: float) -> str:
    total = max(0, int(round(float(seconds) * 1000)))
    hours, rest = divmod(total, 3_600_000)
    minutes, rest = divmod(rest, 60_000)
    secs, millis = divmod(rest, 1000)
    return "%02d:%02d:%02d,%03d" % (hours, minutes, secs, millis)


def _speaker_label(segment: dict) -> str:
    speaker = segment.get("speaker")
    if not speaker:
        return ""
    return "گوینده %s: " % speaker


def build_txt(segments: list[dict]) -> str:
    lines = [str(segment.get("text") or "").strip() for segment in segments]
    return "\n".join(line for line in lines if line).strip() + "\n"


def build_srt(segments: list[dict]) -> str:
    blocks = []
    for index, segment in enumerate(segments, start=1):
        text = _speaker_label(segment) + str(segment.get("text") or "").strip()
        if not text.strip():
            continue
        blocks.append(
            "%d\n%s --> %s\n%s\n"
            % (
                index,
                _srt_time(segment.get("start", 0)),
                _srt_time(segment.get("end", 0)),
                text.strip(),
            )
        )
    return "\n".join(blocks)


def build_json(name: str, segments: list[dict], duration: float = 0.0) -> str:
    payload = {
        "name": name,
        "duration": round(float(duration or 0.0), 2),
        "segments": [
            {
                "start": round(float(segment.get("start", 0.0)), 2),
                "end": round(float(segment.get("end", 0.0)), 2),
                "speaker": segment.get("speaker") or None,
                "text": str(segment.get("text") or "").strip(),
            }
            for segment in segments
        ],
    }
    return json.dumps(payload, ensure_ascii=False, indent=2) + "\n"


def export_content(fmt: str, name: str, segments: list[dict], duration: float = 0.0) -> str:
    fmt = (fmt or "txt").lower()
    if fmt == "txt":
        return build_txt(segments)
    if fmt == "srt":
        return build_srt(segments)
    if fmt == "json":
        return build_json(name, segments, duration)
    raise StudioError("unsupported export format: %s" % fmt)


# -- store ----------------------------------------------------------------


class StudioStore:
    """Owns the job list, the audio files and the history file."""

    def __init__(
        self,
        config_file: str | Path | None = None,
        root: str | Path | None = None,
    ) -> None:
        self.config_file = (
            Path(config_file) if config_file is not None else None
        )
        base = self.config_file.parent if self.config_file is not None else config_dir()
        self.root = Path(root) if root is not None else base / "studio"
        self.audio_dir = self.root / "audio"
        self.history_file = self.root / "history.json"
        self._lock = threading.RLock()
        self._jobs: dict[str, StudioJob] = {}
        self._load()

    # -- persistence -----------------------------------------------------

    def _load(self) -> None:
        try:
            data = json.loads(self.history_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        if not isinstance(data, list):
            return
        for entry in data:
            try:
                job = StudioJob(
                    id=str(entry["id"]),
                    name=str(entry["name"]),
                    file=str(entry["file"]),
                    created=float(entry["created"]),
                    status=str(entry.get("status") or "uploaded"),
                    duration=float(entry.get("duration") or 0.0),
                    segments=list(entry.get("segments") or []),
                    text=str(entry.get("text") or ""),
                    diarize=bool(entry.get("diarize")),
                    speakers=int(entry.get("speakers") or -1),
                )
            except (KeyError, TypeError, ValueError):
                continue
            if job.status == "running":
                job.status = "error"
                job.error = "the app closed while transcribing"
            self._jobs[job.id] = job

    def _save(self) -> None:
        entries = []
        for job in sorted(self._jobs.values(), key=lambda item: item.created, reverse=True):
            if not job.path.is_file():
                continue
            entries.append(
                {
                    "id": job.id,
                    "name": job.name,
                    "file": job.file,
                    "created": job.created,
                    "status": job.status,
                    "duration": job.duration,
                    "segments": job.segments,
                    "text": job.text,
                    "diarize": job.diarize,
                    "speakers": job.speakers,
                }
            )
        try:
            self.root.mkdir(parents=True, exist_ok=True)
            tmp = self.history_file.with_suffix(".tmp")
            tmp.write_text(
                json.dumps(entries, ensure_ascii=False), encoding="utf-8"
            )
            tmp.replace(self.history_file)
        except OSError:
            pass

    # -- jobs ------------------------------------------------------------

    def new_job(self, raw_name: str) -> StudioJob:
        name = safe_name(raw_name)
        suffix = Path(name).suffix.lower()
        if suffix not in AUDIO_EXTENSIONS:
            raise StudioError(
                "این پسوند پشتیبانی نمی‌شود؛ WAV یا (با ffmpeg) MP3/M4A/FLAC بده."
            )
        self.audio_dir.mkdir(parents=True, exist_ok=True)
        identifier = job_id()
        path = self.audio_dir / (identifier + suffix)
        job = StudioJob(
            id=identifier,
            name=name,
            file=str(path),
            created=time.time(),
            status="uploading",
        )
        with self._lock:
            self._jobs[identifier] = job
        return job

    def finish_upload(self, job: StudioJob) -> StudioJob:
        path = job.path
        if not path.is_file() or path.stat().st_size <= 0:
            self.discard(job)
            raise StudioError("فایل خالی یا ناقص است.")
        if path.suffix.lower() in CONVERT_EXTENSIONS:
            converted = path.with_suffix(".wav")
            try:
                convert_to_wav(path, converted)
            except StudioError:
                path.unlink(missing_ok=True)
                with self._lock:
                    self._jobs.pop(job.id, None)
                raise
            path.unlink(missing_ok=True)
            path = converted
        try:
            duration = probe_duration(path)
        except StudioError:
            path.unlink(missing_ok=True)
            with self._lock:
                self._jobs.pop(job.id, None)
            raise
        with self._lock:
            job.file = str(path)
            job.duration = round(duration, 2)
            job.status = "uploaded"
        self._prune()
        self._save()
        return job

    def discard(self, job: StudioJob) -> None:
        try:
            job.path.unlink(missing_ok=True)
        except OSError:
            pass
        with self._lock:
            self._jobs.pop(job.id, None)

    def get(self, identifier: str) -> StudioJob | None:
        with self._lock:
            return self._jobs.get(identifier)

    def delete(self, identifier: str) -> bool:
        with self._lock:
            job = self._jobs.pop(identifier, None)
        if job is None:
            return False
        try:
            job.path.unlink(missing_ok=True)
        except OSError:
            pass
        self._save()
        return True

    def summaries(self) -> list[dict]:
        with self._lock:
            jobs = sorted(
                self._jobs.values(), key=lambda item: item.created, reverse=True
            )
            return [self._summary(job) for job in jobs]

    def _summary(self, job: StudioJob) -> dict:
        return {
            "id": job.id,
            "name": job.name,
            "created": job.created,
            "status": job.status,
            "duration": job.duration,
            "has_audio": job.path.is_file(),
            "segments": len(job.segments),
        }

    def payload(self, job: StudioJob) -> dict:
        with self._lock:
            return {
                "id": job.id,
                "name": job.name,
                "created": job.created,
                "status": job.status,
                "duration": job.duration,
                "segments": [dict(segment) for segment in job.segments],
                "text": job.text,
                "error": job.error,
                "diarize": job.diarize,
                "speakers": job.speakers,
                "has_audio": job.path.is_file(),
            }

    def _prune(self) -> None:
        with self._lock:
            jobs = sorted(
                self._jobs.values(), key=lambda item: item.created, reverse=True
            )
            for job in jobs[MAX_JOBS:]:
                try:
                    job.path.unlink(missing_ok=True)
                except OSError:
                    pass
                self._jobs.pop(job.id, None)

    # -- transcription ---------------------------------------------------

    def start_transcription(
        self,
        identifier: str,
        *,
        diarize: bool = False,
        speakers: int = -1,
    ) -> StudioJob:
        job = self.get(identifier)
        if job is None:
            raise StudioError("job not found")
        with self._lock:
            if job.status == "running":
                raise StudioError("این فایل همین حالا در حال رونویسی است.")
            job.status = "running"
            job.error = ""
            job.segments = []
            job.text = ""
            job.cancelled = False
            job.diarize = bool(diarize)
            job.speakers = int(speakers) if diarize else -1
        self._save()
        thread = threading.Thread(
            target=self._run,
            args=(job,),
            name="typi3t-studio-%s" % job.id,
            daemon=True,
        )
        thread.start()
        return job

    def cancel(self, identifier: str) -> bool:
        job = self.get(identifier)
        if job is None or job.process is None:
            return False
        job.cancelled = True
        try:
            job.process.terminate()
        except OSError:
            return False
        return True

    def _config(self) -> ClientConfig:
        if self.config_file is None:
            return ClientConfig()
        return load_config(self.config_file)

    def _command(self, job: StudioJob) -> list[str]:
        config = self._config()
        model_dir = guessed_model_dir(config)
        tinyasr_dir = guessed_tinyasr_dir(config)
        extra = [str(job.path), "--json", "--timestamps"]
        if job.diarize:
            extra = [str(job.path), "--json", "--diarize"]
            if job.speakers and job.speakers > 0:
                extra.extend(["--speakers", str(job.speakers)])
            directory = _diarization_dir()
            if directory is not None:
                extra.extend(["--diarization-dir", str(directory)])
        return launcher.core_subcommand(
            "transcribe",
            extra,
            backend=config.backend,
            model_dir=model_dir,
            core_exe=None,
            tinyasr_dir=tinyasr_dir,
            beam=config.tinyasr_beam,
            langs=config.tinyasr_langs,
        )

    def _run(self, job: StudioJob) -> None:
        try:
            command = self._command(job)
            process = subprocess.Popen(
                command,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace",
                creationflags=NO_WINDOW,
            )
            with self._lock:
                job.process = process
            try:
                stdout, stderr = process.communicate(timeout=TRANSCRIBE_TIMEOUT)
            finally:
                with self._lock:
                    job.process = None
            if job.cancelled:
                self._set_error(job, "لغو شد.", status="cancelled")
                return
            if process.returncode != 0:
                detail = " | ".join(
                    (stderr or "").strip().splitlines()[-3:] or ["core failed"]
                )
                self._set_error(job, detail)
                return
            segments = self._parse(stdout)
            if not segments:
                self._set_error(job, "متنی تشخیص داده نشد (سکوت یا نویز زیاد).")
                return
            text = "\n".join(str(item.get("text") or "") for item in segments)
            with self._lock:
                job.segments = segments
                job.text = text
                job.status = "done"
                job.error = ""
            self._save()
        except FileNotFoundError as exc:
            self._set_error(job, "هستهٔ محلی پیدا نشد: %s" % exc)
        except subprocess.TimeoutExpired:
            self._set_error(job, "رونویسی بیش از حد طول کشید.")
        except StudioError as exc:
            self._set_error(job, str(exc))
        except Exception as exc:  # noqa: BLE001 - a job must not kill the shell
            self._set_error(job, str(exc))
        finally:
            with self._lock:
                job.process = None

    def _set_error(self, job: StudioJob, message: str, status: str = "error") -> None:
        with self._lock:
            job.status = status
            job.error = message
            job.segments = []
            job.text = ""
        self._save()

    @staticmethod
    def _parse(stdout: str) -> list[dict]:
        text = (stdout or "").strip()
        if not text:
            return []
        payload = None
        for line in reversed(text.splitlines()):
            line = line.strip()
            if not line:
                continue
            try:
                candidate = json.loads(line)
            except ValueError:
                continue
            if isinstance(candidate, list):
                payload = candidate
                break
            if isinstance(candidate, dict) and "text" in candidate:
                payload = [
                    {
                        "start": 0.0,
                        "end": float(candidate.get("duration_ms") or 0) / 1000.0,
                        "text": candidate.get("text") or "",
                    }
                ]
                break
        if payload is None:
            raise StudioError("خروجی هسته قابل خواندن نبود.")

        segments = []
        for entry in payload[:MAX_SEGMENTS]:
            if not isinstance(entry, dict):
                continue
            segments.append(
                {
                    "start": round(float(entry.get("start") or 0.0), 2),
                    "end": round(float(entry.get("end") or 0.0), 2),
                    "speaker": entry.get("speaker") or None,
                    "text": str(entry.get("text") or "").strip(),
                }
            )
        return [segment for segment in segments if segment["text"]]


def _diarization_dir() -> Path | None:
    """Mirror the shell's diarization lookup without importing the server."""
    if getattr(sys, "frozen", False):
        candidate = Path(sys.executable).resolve().parent / "models" / "diarization"
    else:
        candidate = Path(__file__).resolve().parents[4] / "models" / "diarization"
    return candidate if candidate.is_dir() else None
