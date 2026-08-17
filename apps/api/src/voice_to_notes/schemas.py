from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from .domain import (DiarizationStatus, JobStatus, QualityProfile, SummaryStatus,
                     SummaryTemplate)


def to_camel(value: str) -> str:
    first, *rest = value.split("_")
    return first + "".join(part.title() for part in rest)


class ApiModel(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True, from_attributes=True)


class SegmentResponse(ApiModel):
    id: int
    start: float
    end: float
    text: str
    machine_text: str
    edited_at: datetime | None = None
    corrected: bool = False
    reference_verified: bool = False
    reference_verified_at: datetime | None = None
    speaker: str | None = None


class CitationResponse(ApiModel):
    segment_id: int
    start: float
    end: float


class SummaryItemResponse(ApiModel):
    text: str
    citations: list[CitationResponse]


class SummaryResponse(ApiModel):
    template: SummaryTemplate
    model: str
    prompt_version: str
    title: str
    overview: str
    source_revision: int = Field(ge=0)
    highlights: list[SummaryItemResponse]
    action_items: list[SummaryItemResponse]
    created_at: datetime


class JobResponse(ApiModel):
    id: str
    original_name: str
    status: JobStatus
    progress: int = Field(ge=0, le=100)
    message: str
    error_code: str | None = None
    error_message: str | None = None
    attempt: int
    created_at: datetime
    updated_at: datetime
    quality_profile: QualityProfile | None = None
    asr_model: str | None = None
    transcript_revision: int = Field(default=0, ge=0)
    diarization_status: DiarizationStatus = DiarizationStatus.NOT_STARTED
    diarization_error: str | None = None
    speakers: dict[str, str] = Field(default_factory=dict)
    summary_status: SummaryStatus = SummaryStatus.NOT_STARTED
    summary_error: str | None = None
    summary_progress: int = Field(default=0, ge=0, le=100)
    summary_message: str = "尚未开始总结"
    summary: SummaryResponse | None = None
    summary_stale: bool = False
    segments: list[SegmentResponse] = Field(default_factory=list)


class JobCreated(ApiModel):
    id: str
    status: JobStatus
    progress: int
    message: str


class ErrorBody(ApiModel):
    code: str
    message: str


class ErrorResponse(ApiModel):
    error: ErrorBody


class DiarizationRequest(BaseModel):
    numSpeakers: int = Field(default=2, ge=2, le=2)


class SpeakerRenameRequest(BaseModel):
    displayName: str = Field(min_length=1, max_length=40)


class SummaryRequest(BaseModel):
    template: SummaryTemplate


class SegmentCorrectionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str = Field(min_length=1, max_length=5000)
    expectedRevision: int = Field(ge=0)


class SegmentReferenceRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    verified: bool
    expectedRevision: int = Field(ge=0)


class ConfirmCorrectionsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    confirmed: Literal[True]
    expectedRevision: int = Field(ge=0)


class ConfirmCorrectionsResponse(ApiModel):
    job: JobResponse
    newly_verified: int
    corrected_segments: int


class SegmentEvaluationResponse(ApiModel):
    segment_id: int
    start: float
    end: float
    reference_characters: int
    hits: int
    substitutions: int
    deletions: int
    insertions: int
    cer: float | None


class EvaluationResponse(ApiModel):
    status: str
    target_seconds: float
    verified_seconds: float
    coverage: float = Field(ge=0, le=1)
    verified_segments: int
    reference_characters: int
    hits: int
    substitutions: int
    deletions: int
    insertions: int
    cer: float | None
    segment_results: list[SegmentEvaluationResponse]


class MarkdownPreview(ApiModel):
    markdown: str
    file_name: str
    relative_path: str
    exists: bool


class ExportRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    overwrite: bool = False


class ExportResult(ApiModel):
    relative_path: str
    obsidian_uri: str
    overwritten: bool
