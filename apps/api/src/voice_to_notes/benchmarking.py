from __future__ import annotations

import json
import subprocess
import tempfile
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from statistics import fmean
from typing import Any


@dataclass(frozen=True)
class BenchmarkClip:
    start_seconds: float
    duration_seconds: float


def parse_clip(value: str) -> BenchmarkClip:
    try:
        start_text, duration_text = value.split(":", 1)
        clip = BenchmarkClip(float(start_text), float(duration_text))
    except (TypeError, ValueError) as exc:
        raise ValueError("clip must use START:DURATION seconds") from exc
    if clip.start_seconds < 0 or clip.duration_seconds <= 0:
        raise ValueError("clip start must be >= 0 and duration must be > 0")
    return clip


class GpuMemorySampler:
    def __init__(self) -> None:
        self.peak_mib: int | None = None
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        self._thread = threading.Thread(target=self._sample, daemon=True)
        self._thread.start()

    def stop(self) -> int | None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=2)
        return self.peak_mib

    def _sample(self) -> None:
        while not self._stop.wait(0.2):
            result = subprocess.run(
                ["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"],
                capture_output=True, text=True, check=False, timeout=3,
            )
            if result.returncode == 0:
                try:
                    value = max(int(line.strip()) for line in result.stdout.splitlines() if line.strip())
                except ValueError:
                    continue
                self.peak_mib = value if self.peak_mib is None else max(self.peak_mib, value)


def _extract_clip(source: Path, target: Path, clip: BenchmarkClip) -> None:
    result = subprocess.run(
        ["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y",
         "-ss", str(clip.start_seconds), "-t", str(clip.duration_seconds),
         "-i", str(source), "-vn", "-ac", "1", "-ar", "16000", str(target)],
        capture_output=True, text=True, check=False, timeout=max(60, int(clip.duration_seconds)),
    )
    if result.returncode != 0:
        raise RuntimeError(f"ffmpeg clip extraction failed: {result.stderr.strip()}")


def _clip_metrics(model: Any, clip_path: Path, clip: BenchmarkClip) -> dict[str, Any]:
    started = time.monotonic()
    generated, info = model.transcribe(
        str(clip_path), language="zh", beam_size=5, vad_filter=True,
        condition_on_previous_text=False,
    )
    segments = list(generated)
    elapsed = time.monotonic() - started
    texts = [str(segment.text).strip() for segment in segments if str(segment.text).strip()]
    repeated = sum(left == right for left, right in zip(texts, texts[1:]))
    return {
        "startSeconds": clip.start_seconds,
        "durationSeconds": clip.duration_seconds,
        "elapsedSeconds": round(elapsed, 3),
        "realTimeFactor": round(elapsed / clip.duration_seconds, 4),
        "detectedLanguage": getattr(info, "language", None),
        "segmentCount": len(texts),
        "consecutiveDuplicateCount": repeated,
        "meanAvgLogprob": round(fmean(segment.avg_logprob for segment in segments), 4)
        if segments else None,
        "meanNoSpeechProb": round(fmean(segment.no_speech_prob for segment in segments), 4)
        if segments else None,
        "meanCompressionRatio": round(fmean(segment.compression_ratio for segment in segments), 4)
        if segments else None,
        "segments": [
            {"start": round(float(segment.start) + clip.start_seconds, 3),
             "end": round(float(segment.end) + clip.start_seconds, 3),
             "text": str(segment.text).strip()}
            for segment in segments if str(segment.text).strip()
        ],
    }


def run_benchmark(source: Path, model_name: str, clips: list[BenchmarkClip], *,
                  device: str = "cuda", compute_type: str = "float16",
                  cache_only: bool = False, temp_root: Path | None = None) -> dict[str, Any]:
    from faster_whisper import WhisperModel

    if not source.is_file():
        raise FileNotFoundError(source)
    sampler = GpuMemorySampler() if device == "cuda" else None
    load_started = time.monotonic()
    if sampler:
        sampler.start()
    try:
        model = WhisperModel(model_name, device=device, compute_type=compute_type,
                             local_files_only=cache_only)
        load_seconds = time.monotonic() - load_started
        with tempfile.TemporaryDirectory(prefix="asr-benchmark-", dir=temp_root) as temp_dir:
            results = []
            for index, clip in enumerate(clips):
                target = Path(temp_dir) / f"clip-{index}.wav"
                _extract_clip(source, target, clip)
                results.append(_clip_metrics(model, target, clip))
    finally:
        peak_mib = sampler.stop() if sampler else None
    total_duration = sum(item["durationSeconds"] for item in results)
    total_elapsed = sum(item["elapsedSeconds"] for item in results)
    return {
        "schemaVersion": 1,
        "model": model_name,
        "device": device,
        "computeType": compute_type,
        "language": "zh",
        "beamSize": 5,
        "vadFilter": True,
        "conditionOnPreviousText": False,
        "modelLoadSeconds": round(load_seconds, 3),
        "totalAudioSeconds": total_duration,
        "totalElapsedSeconds": round(total_elapsed, 3),
        "realTimeFactor": round(total_elapsed / total_duration, 4),
        "peakGpuMemoryMiB": peak_mib,
        "clips": results,
    }


def write_result(result: dict[str, Any], output: Path) -> None:
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = output.with_suffix(output.suffix + ".tmp")
    temporary.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    temporary.replace(output)
