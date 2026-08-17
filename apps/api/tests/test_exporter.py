from pathlib import Path

import pytest

from voice_to_notes.config import Settings
from voice_to_notes.exporter import (ExportConflictError, ObsidianExporter,
                                     render_markdown, safe_note_name)


def completed_job() -> dict:
    return {
        "id": "00000000-0000-0000-0000-000000000001",
        "original_name": '课"堂:一.mp3',
        "updated_at": "2026-08-17T10:00:00+00:00",
        "segments": [{"start": 65.2, "text": "你好", "speaker": "SPEAKER_00"}],
        "speakers": {"SPEAKER_00": "老师"},
        "summary": None,
    }


def test_renderer_escapes_yaml_and_links_timestamps_to_loopback():
    markdown = render_markdown(completed_job(), "http://127.0.0.1:5173")
    assert 'source_file: "课\\\"堂:一.mp3"' in markdown
    assert "[01:05](http://127.0.0.1:5173?job=00000000-0000-0000-0000-000000000001&t=65.200)" in markdown
    assert safe_note_name('课"堂:一.mp3') == "课-堂-一.md"


def test_export_is_atomic_and_requires_explicit_overwrite(tmp_path: Path):
    exporter = ObsidianExporter(tmp_path / "vault", Path("notes"),
                                "http://127.0.0.1:5173")
    preview = exporter.preview(completed_job())
    assert not preview.exists
    _, overwritten, uri = exporter.export(completed_job(), overwrite=False)
    target = tmp_path / "vault" / preview.relative_path
    assert target.read_text(encoding="utf-8") == preview.markdown
    assert not overwritten
    assert uri.startswith("obsidian://open?vault=vault&file=notes%2F")
    with pytest.raises(ExportConflictError):
        exporter.export(completed_job(), overwrite=False)
    _, overwritten, _ = exporter.export(completed_job(), overwrite=True)
    assert overwritten
    assert list(target.parent.glob("*.tmp")) == []


def test_settings_reject_path_escape_and_non_loopback_url(tmp_path: Path):
    with pytest.raises(ValueError):
        Settings(data_dir=tmp_path, obsidian_export_dir=Path("../outside"))
    with pytest.raises(ValueError):
        Settings(data_dir=tmp_path, web_url="https://example.com")
