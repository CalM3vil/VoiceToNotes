from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum


class JobStatus(StrEnum):
    QUEUED = "queued"
    PROBING = "probing"
    TRANSCRIBING = "transcribing"
    COMPLETED = "completed"
    FAILED = "failed"


class QualityProfile(StrEnum):
    FAST = "fast"
    QUALITY = "quality"


class DiarizationStatus(StrEnum):
    NOT_STARTED = "not_started"
    QUEUED = "queued"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"


class SummaryStatus(StrEnum):
    NOT_STARTED = "not_started"
    QUEUED = "queued"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"


class SummaryTemplate(StrEnum):
    CONVERSATION = "conversation"
    LECTURE = "lecture"
    MEETING = "meeting"
    TALK = "talk"


TERMINAL_STATUSES = {JobStatus.COMPLETED, JobStatus.FAILED}
RUNNING_STATUSES = {JobStatus.PROBING, JobStatus.TRANSCRIBING}


@dataclass(frozen=True)
class TranscriptSegment:
    start: float
    end: float
    text: str
    speaker: str | None = None

    def __post_init__(self) -> None:
        if self.start < 0 or self.end < self.start:
            raise ValueError("invalid segment timestamp")


@dataclass(frozen=True)
class SpeakerTurn:
    start: float
    end: float
    speaker: str

    def __post_init__(self) -> None:
        if self.start < 0 or self.end < self.start or not self.speaker:
            raise ValueError("invalid speaker turn")


def assign_speakers(
    segments: list[TranscriptSegment], turns: list[SpeakerTurn]
) -> list[TranscriptSegment]:
    assigned = []
    for segment in segments:
        overlaps: dict[str, float] = {}
        for turn in turns:
            overlap = max(0.0, min(segment.end, turn.end) - max(segment.start, turn.start))
            if overlap > 0:
                overlaps[turn.speaker] = overlaps.get(turn.speaker, 0.0) + overlap
        speaker = max(overlaps, key=overlaps.get) if overlaps else None
        assigned.append(TranscriptSegment(segment.start, segment.end, segment.text, speaker))
    return assigned


@dataclass(frozen=True)
class SummaryItem:
    kind: str
    text: str
    segment_ids: tuple[int, ...]


@dataclass(frozen=True)
class GeneratedSummary:
    title: str
    overview: str
    highlights: tuple[SummaryItem, ...]
    action_items: tuple[SummaryItem, ...]
