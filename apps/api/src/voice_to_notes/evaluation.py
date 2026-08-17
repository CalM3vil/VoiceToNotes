from __future__ import annotations

import unicodedata
from dataclasses import dataclass

import jiwer


TARGET_REFERENCE_SECONDS = 600.0


def normalize_for_cer(value: str) -> str:
    normalized = unicodedata.normalize("NFKC", value).lower()
    return "".join(
        character for character in normalized
        if not character.isspace() and not unicodedata.category(character).startswith("P")
    )


@dataclass(frozen=True)
class CharacterCounts:
    hits: int
    substitutions: int
    deletions: int
    insertions: int

    @property
    def reference_characters(self) -> int:
        return self.hits + self.substitutions + self.deletions

    @property
    def cer(self) -> float | None:
        denominator = self.reference_characters
        if denominator == 0:
            return None
        return (self.substitutions + self.deletions + self.insertions) / denominator


def character_counts(reference: str, hypothesis: str) -> CharacterCounts:
    result = jiwer.process_characters(
        normalize_for_cer(reference), normalize_for_cer(hypothesis)
    )
    return CharacterCounts(
        hits=result.hits,
        substitutions=result.substitutions,
        deletions=result.deletions,
        insertions=result.insertions,
    )


def evaluate_segments(segments: list[dict]) -> dict:
    totals = CharacterCounts(0, 0, 0, 0)
    verified_seconds = 0.0
    segment_results = []
    for segment in segments:
        counts = character_counts(segment["text"], segment["machine_text"])
        totals = CharacterCounts(
            totals.hits + counts.hits,
            totals.substitutions + counts.substitutions,
            totals.deletions + counts.deletions,
            totals.insertions + counts.insertions,
        )
        duration = max(0.0, segment["end"] - segment["start"])
        verified_seconds += duration
        segment_results.append({
            "segment_id": segment["id"],
            "start": segment["start"],
            "end": segment["end"],
            "reference_characters": counts.reference_characters,
            "hits": counts.hits,
            "substitutions": counts.substitutions,
            "deletions": counts.deletions,
            "insertions": counts.insertions,
            "cer": counts.cer,
        })
    return {
        "status": "ready" if verified_seconds >= TARGET_REFERENCE_SECONDS else "insufficient",
        "target_seconds": TARGET_REFERENCE_SECONDS,
        "verified_seconds": verified_seconds,
        "coverage": min(1.0, verified_seconds / TARGET_REFERENCE_SECONDS),
        "verified_segments": len(segments),
        "reference_characters": totals.reference_characters,
        "hits": totals.hits,
        "substitutions": totals.substitutions,
        "deletions": totals.deletions,
        "insertions": totals.insertions,
        "cer": totals.cer,
        "segment_results": segment_results,
    }
