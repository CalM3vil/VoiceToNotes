from __future__ import annotations

import json
import gc
import subprocess
from pathlib import Path
from typing import Protocol

from .config import Settings
from .domain import TranscriptSegment


class InvalidAudioError(RuntimeError):
    pass


class Transcriber(Protocol):
    def probe(self, path: Path) -> float: ...
    def transcribe(self, path: Path, model_name: str | None = None) -> list[TranscriptSegment]: ...
    def release(self) -> None: ...


class FasterWhisperTranscriber:
    def __init__(self, settings: Settings):
        self.settings = settings
        self._model = None
        self._model_name: str | None = None

    def probe(self, path: Path) -> float:
        result = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration",
             "-of", "json", str(path)],
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
        if result.returncode != 0:
            raise InvalidAudioError("文件不是可解码的音频或视频")
        try:
            duration = float(json.loads(result.stdout)["format"]["duration"])
        except (KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
            raise InvalidAudioError("无法读取媒体时长") from exc
        if duration <= 0:
            raise InvalidAudioError("媒体时长必须大于零")
        return duration

    def _load_model(self, model_name: str | None = None):
        selected = model_name or self.settings.model
        if self._model is None or self._model_name != selected:
            self._model = None
            gc.collect()
            from faster_whisper import WhisperModel

            self._model = WhisperModel(
                selected,
                device=self.settings.device,
                compute_type=self.settings.compute_type,
                local_files_only=self.settings.model_cache_only,
            )
            self._model_name = selected
        return self._model

    def transcribe(self, path: Path, model_name: str | None = None) -> list[TranscriptSegment]:
        segments, _ = self._load_model(model_name).transcribe(
            str(path),
            language="zh",
            beam_size=5,
            vad_filter=True,
            condition_on_previous_text=False,
        )
        return [
            TranscriptSegment(
                start=float(segment.start),
                end=float(segment.end),
                text=str(segment.text).strip(),
            )
            for segment in segments
            if str(segment.text).strip()
        ]

    def release(self) -> None:
        self._model = None
        self._model_name = None
        gc.collect()
