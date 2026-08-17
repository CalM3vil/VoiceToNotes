from __future__ import annotations

import os
import subprocess
import tempfile
import threading
from pathlib import Path
from typing import Protocol

from .domain import SpeakerTurn, TranscriptSegment, assign_speakers
from .repository import JobRepository


class DiarizationUnavailableError(RuntimeError):
    pass


class Diarizer(Protocol):
    def available(self) -> bool: ...
    def diarize(self, path: Path, num_speakers: int) -> list[SpeakerTurn]: ...


class PyannoteDiarizer:
    def __init__(self, model_path: Path | None, device: str = "cuda"):
        self.model_path = model_path
        self.device = device
        self._pipeline = None

    def available(self) -> bool:
        return self.model_path is not None and self.model_path.is_dir()

    def _load_pipeline(self):
        if not self.available():
            raise DiarizationUnavailableError("pyannote 本地模型尚未配置")
        if self._pipeline is None:
            os.environ["PYANNOTE_METRICS_ENABLED"] = "0"
            import torch
            from pyannote.audio import Pipeline

            self._pipeline = Pipeline.from_pretrained(str(self.model_path))
            self._pipeline.to(torch.device(self.device))
        return self._pipeline

    def diarize(self, path: Path, num_speakers: int) -> list[SpeakerTurn]:
        import torchaudio

        temporary_path: Path | None = None
        try:
            with tempfile.NamedTemporaryFile(
                prefix="diarization-", suffix=".wav", dir=path.parent, delete=False
            ) as temporary:
                temporary_path = Path(temporary.name)
            result = subprocess.run(
                ["ffmpeg", "-v", "error", "-y", "-i", str(path),
                 "-ac", "1", "-ar", "16000", str(temporary_path)],
                capture_output=True, text=True, timeout=3600, check=False,
            )
            if result.returncode != 0:
                raise RuntimeError("说话人分析前的音频解码失败")
            waveform, sample_rate = torchaudio.load(str(temporary_path))
        finally:
            if temporary_path is not None:
                temporary_path.unlink(missing_ok=True)

        output = self._load_pipeline()(
            {"waveform": waveform, "sample_rate": sample_rate},
            num_speakers=num_speakers,
        )
        annotation = getattr(output, "speaker_diarization", output)
        return [
            SpeakerTurn(float(turn.start), float(turn.end), str(speaker))
            for turn, _, speaker in annotation.itertracks(yield_label=True)
        ]


class DiarizationRunner:
    def __init__(self, repository: JobRepository, diarizer: Diarizer):
        self.repository = repository
        self.diarizer = diarizer
        self._lock = threading.Lock()

    def start(self, job_id: str, num_speakers: int) -> None:
        threading.Thread(
            target=self._run, args=(job_id, num_speakers), daemon=True,
            name=f"diarization-{job_id[:8]}",
        ).start()

    def _run(self, job_id: str, num_speakers: int) -> None:
        with self._lock:
            if not self.repository.claim_diarization(job_id):
                return
            try:
                job = self.repository.get_job(job_id)
                turns = self.diarizer.diarize(Path(job["stored_path"]), num_speakers)
                segments = [
                    TranscriptSegment(row["start"], row["end"], row["text"])
                    for row in job["segments"]
                ]
                self.repository.complete_diarization(
                    job_id, turns, assign_speakers(segments, turns)
                )
            except Exception as exc:
                self.repository.fail_diarization(job_id, str(exc))
