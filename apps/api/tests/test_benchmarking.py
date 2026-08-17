from pathlib import Path

import pytest

from voice_to_notes.benchmarking import BenchmarkClip, parse_clip, write_result


def test_parse_clip_validates_bounds():
    assert parse_clip("12.5:60") == BenchmarkClip(12.5, 60.0)
    for value in ("bad", "-1:5", "1:0"):
        with pytest.raises(ValueError):
            parse_clip(value)


def test_write_result_is_json_and_leaves_no_temporary_file(tmp_path: Path):
    output = tmp_path / "result.json"
    write_result({"model": "small", "value": "中文"}, output)
    assert output.read_text() == '{\n  "model": "small",\n  "value": "中文"\n}\n'
    assert not (tmp_path / "result.json.tmp").exists()
