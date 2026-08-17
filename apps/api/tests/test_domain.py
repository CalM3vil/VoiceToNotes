import pytest

from voice_to_notes.domain import SpeakerTurn, TranscriptSegment, assign_speakers


@pytest.mark.parametrize("start,end", [(-1, 0), (2, 1)])
def test_segment_rejects_invalid_timestamps(start, end):
    with pytest.raises(ValueError):
        TranscriptSegment(start, end, "invalid")


def test_segment_accepts_zero_length_boundary():
    assert TranscriptSegment(0, 0, "ok").start == 0


def test_assign_speakers_uses_largest_overlap_and_preserves_unknown():
    segments = [TranscriptSegment(0.0, 2.0, "one"),
                TranscriptSegment(4.0, 5.0, "unknown")]
    turns = [SpeakerTurn(0.0, 0.5, "SPEAKER_00"),
             SpeakerTurn(0.5, 2.0, "SPEAKER_01")]
    result = assign_speakers(segments, turns)
    assert result[0].speaker == "SPEAKER_01"
    assert result[1].speaker is None
