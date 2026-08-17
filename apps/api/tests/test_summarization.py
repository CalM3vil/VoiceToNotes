import pytest

from voice_to_notes.domain import SummaryItem
from voice_to_notes.summarization import (
    OllamaSummaryModel,
    SummarySegment,
    _ensure_timeline_coverage,
    chunk_segments,
    generate_summary,
    is_loopback_url,
)
from voice_to_notes.domain import SummaryTemplate


def test_summary_chunks_preserve_order_and_all_segments():
    segments = [SummarySegment(i, float(i), float(i + 1), "x" * 20, None) for i in range(5)]
    chunks = chunk_segments(segments, max_chars=100)
    assert [item.id for chunk in chunks for item in chunk] == list(range(5))
    assert len(chunks) > 1


def test_only_loopback_ollama_urls_are_allowed():
    assert is_loopback_url("http://127.0.0.1:11434")
    assert is_loopback_url("http://localhost:11434")
    assert not is_loopback_url("https://example.com")
    assert not is_loopback_url("http://192.168.1.2:11434")


def test_summary_supplements_missing_timeline_sections():
    selected = (SummaryItem("highlight", "中段", (5,)),)
    candidates = (
        SummaryItem("highlight", "前段", (1,)),
        SummaryItem("highlight", "后段", (9,)),
    )

    segments = [SummarySegment(i, float(i - 1), float(i), "text", None)
                for i in range(1, 10)]
    result = _ensure_timeline_coverage(selected, candidates, segments)

    assert [item.text for item in result] == ["中段", "前段", "后段"]


def test_ollama_retries_transient_gateway_error(monkeypatch):
    attempts = 0

    class Response:
        def __enter__(self):
            return self

        def __exit__(self, *_):
            return None

        def read(self):
            return b'{"models": []}'

    def urlopen(*_, **__):
        nonlocal attempts
        attempts += 1
        if attempts < 3:
            from urllib.error import HTTPError
            raise HTTPError("http://127.0.0.1", 502, "bad gateway", {}, None)
        return Response()

    monkeypatch.setattr("voice_to_notes.summarization.urllib.request.urlopen", urlopen)
    monkeypatch.setattr("voice_to_notes.summarization.time.sleep", lambda _: None)

    assert OllamaSummaryModel("http://127.0.0.1:11434", "qwen3")._request("/api/tags") == {
        "models": []
    }
    assert attempts == 3


def test_summary_resume_reuses_completed_map_chunks():
    segments = [SummarySegment(index, index * 10.0, index * 10.0 + 2,
                               "内容" * 3000, None) for index in range(1, 4)]
    cache: dict[tuple[int, str], dict] = {}

    class InterruptingModel:
        model = "fake"

        def __init__(self, fail_on_map: int | None):
            self.fail_on_map = fail_on_map
            self.map_calls = 0

        def generate(self, prompt: str, schema: dict) -> dict:
            if "partial_summaries" in prompt:
                return {"title": "恢复测试", "overview": "完成", "highlights": [
                    {"text": "覆盖内容", "segment_ids": [1, 2, 3]}
                ], "action_items": []}
            self.map_calls += 1
            if self.map_calls == self.fail_on_map:
                raise TimeoutError("timed out")
            segment_id = self.map_calls
            return {"overview": "块", "highlights": [
                {"text": f"块{segment_id}", "segment_ids": [segment_id]}
            ], "action_items": []}

    def load(index: int, digest: str):
        return cache.get((index, digest))

    def save(index: int, digest: str, output: dict):
        cache[(index, digest)] = output

    first = InterruptingModel(fail_on_map=2)
    with pytest.raises(TimeoutError):
        generate_summary(first, segments, SummaryTemplate.CONVERSATION,
                         load_partial=load, save_partial=save)
    assert first.map_calls == 2
    assert len(cache) == 1

    second = InterruptingModel(fail_on_map=None)
    result = generate_summary(second, segments, SummaryTemplate.CONVERSATION,
                              load_partial=load, save_partial=save)
    assert result.title == "恢复测试"
    assert second.map_calls == 2
    assert len(cache) == 3
