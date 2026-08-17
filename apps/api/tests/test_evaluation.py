from voice_to_notes.evaluation import (character_counts, evaluate_segments,
                                       normalize_for_cer)


def test_chinese_cer_normalization_and_counts():
    assert normalize_for_cer(" 你好，ＡＩ！\n") == "你好ai"
    counts = character_counts("你好，AI！", "你号 ai")
    assert counts.hits == 3
    assert counts.substitutions == 1
    assert counts.deletions == 0
    assert counts.insertions == 0
    assert counts.reference_characters == 4
    assert counts.cer == 0.25


def test_empty_reference_has_no_cer_and_ready_requires_ten_minutes():
    empty = character_counts("！？", "幻觉")
    assert empty.reference_characters == 0
    assert empty.insertions == 2
    assert empty.cer is None

    result = evaluate_segments([{
        "id": 1, "start": 0.0, "end": 600.0,
        "text": "参考", "machine_text": "参靠",
    }])
    assert result["status"] == "ready"
    assert result["coverage"] == 1.0
    assert result["cer"] == 0.5
