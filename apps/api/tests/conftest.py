from __future__ import annotations

import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from voice_to_notes.config import Settings
from voice_to_notes.domain import SpeakerTurn, TranscriptSegment
from voice_to_notes.main import create_app


class FakeTranscriber:
    released = False

    def probe(self, path: Path) -> float:
        if path.read_bytes().startswith(b"invalid"):
            from voice_to_notes.transcriber import InvalidAudioError
            raise InvalidAudioError("测试音频无效")
        return 3.0

    def transcribe(self, path: Path, model_name: str | None = None) -> list[TranscriptSegment]:
        self.last_model = model_name
        return [
            TranscriptSegment(0.0, 1.2, "大家好。"),
            TranscriptSegment(1.2, 2.8, "这是测试录音。"),
        ]

    def release(self) -> None:
        self.released = True


class FakeDiarizer:
    def available(self) -> bool:
        return True

    def diarize(self, path: Path, num_speakers: int) -> list[SpeakerTurn]:
        assert num_speakers == 2
        return [SpeakerTurn(0.0, 1.0, "SPEAKER_00"),
                SpeakerTurn(1.0, 3.0, "SPEAKER_01")]


class FakeSummaryModel:
    model = "fake-local"

    def available(self) -> bool:
        return True

    def generate(self, prompt: str, schema: dict) -> dict:
        if "partial_summaries" in prompt:
            return {
                "title": "测试课堂",
                "overview": "这是一段测试录音。",
                "highlights": [{"text": "大家打招呼。", "segment_ids": [1]}],
                "action_items": [{"text": "复习测试内容。", "segment_ids": [2]}],
            }
        return {
            "overview": "分块摘要",
            "highlights": [{"text": "要点", "segment_ids": [1]}],
            "action_items": [],
        }


@pytest.fixture
def app(tmp_path: Path):
    settings = Settings(data_dir=tmp_path, max_upload_bytes=32,
                        obsidian_vault=tmp_path / "vault")
    return create_app(settings, transcriber=FakeTranscriber(),
                      diarizer=FakeDiarizer(), summary_model=FakeSummaryModel(),
                      start_worker=False)


@pytest.fixture
def client(app):
    with TestClient(app) as value:
        yield value
