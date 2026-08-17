from __future__ import annotations

import json
import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .domain import (DiarizationStatus, GeneratedSummary, JobStatus, RUNNING_STATUSES,
                     SpeakerTurn, SummaryStatus, TranscriptSegment)


class TranscriptRevisionConflict(Exception):
    pass


class CorrectionLocked(Exception):
    pass


def utc_now() -> str:
    return datetime.now(UTC).isoformat()


class JobRepository:
    def __init__(self, database_path: Path):
        self.database_path = database_path

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.database_path, timeout=30)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA journal_mode = WAL")
        return connection

    def initialize(self) -> None:
        self.database_path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as connection:
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS jobs (
                    id TEXT PRIMARY KEY,
                    original_name TEXT NOT NULL,
                    stored_path TEXT NOT NULL,
                    media_type TEXT NOT NULL,
                    size_bytes INTEGER NOT NULL CHECK (size_bytes > 0),
                    status TEXT NOT NULL,
                    progress INTEGER NOT NULL CHECK (progress BETWEEN 0 AND 100),
                    message TEXT NOT NULL,
                    error_code TEXT,
                    error_message TEXT,
                    attempt INTEGER NOT NULL DEFAULT 1 CHECK (attempt > 0),
                    transcript_revision INTEGER NOT NULL DEFAULT 0 CHECK (transcript_revision >= 0),
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS segments (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    job_id TEXT NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
                    ordinal INTEGER NOT NULL,
                    start_seconds REAL NOT NULL CHECK (start_seconds >= 0),
                    end_seconds REAL NOT NULL CHECK (end_seconds >= start_seconds),
                    text TEXT NOT NULL,
                    machine_text TEXT NOT NULL,
                    edited_at TEXT,
                    reference_verified_at TEXT,
                    UNIQUE(job_id, ordinal)
                );
                CREATE TABLE IF NOT EXISTS speaker_turns (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    job_id TEXT NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
                    ordinal INTEGER NOT NULL,
                    start_seconds REAL NOT NULL,
                    end_seconds REAL NOT NULL,
                    speaker_label TEXT NOT NULL,
                    UNIQUE(job_id, ordinal)
                );
                CREATE TABLE IF NOT EXISTS speaker_profiles (
                    job_id TEXT NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
                    speaker_label TEXT NOT NULL,
                    display_name TEXT NOT NULL,
                    PRIMARY KEY(job_id, speaker_label)
                );
                CREATE TABLE IF NOT EXISTS summaries (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    job_id TEXT NOT NULL UNIQUE REFERENCES jobs(id) ON DELETE CASCADE,
                    template TEXT NOT NULL,
                    model TEXT NOT NULL,
                    prompt_version TEXT NOT NULL,
                    title TEXT NOT NULL,
                    overview TEXT NOT NULL,
                    source_revision INTEGER NOT NULL DEFAULT 0 CHECK (source_revision >= 0),
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS summary_items (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    summary_id INTEGER NOT NULL REFERENCES summaries(id) ON DELETE CASCADE,
                    kind TEXT NOT NULL,
                    ordinal INTEGER NOT NULL,
                    text TEXT NOT NULL,
                    UNIQUE(summary_id, kind, ordinal)
                );
                CREATE TABLE IF NOT EXISTS summary_citations (
                    item_id INTEGER NOT NULL REFERENCES summary_items(id) ON DELETE CASCADE,
                    ordinal INTEGER NOT NULL,
                    segment_id INTEGER NOT NULL REFERENCES segments(id) ON DELETE CASCADE,
                    PRIMARY KEY(item_id, ordinal)
                );
                CREATE TABLE IF NOT EXISTS summary_chunks (
                    job_id TEXT NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
                    template TEXT NOT NULL,
                    model TEXT NOT NULL,
                    prompt_version TEXT NOT NULL,
                    chunk_index INTEGER NOT NULL CHECK(chunk_index >= 0),
                    input_hash TEXT NOT NULL,
                    output_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    PRIMARY KEY(job_id, template, model, prompt_version, chunk_index)
                );
                CREATE INDEX IF NOT EXISTS idx_jobs_status_created
                    ON jobs(status, created_at);
                """
            )
            job_columns = {row["name"] for row in connection.execute("PRAGMA table_info(jobs)")}
            if "diarization_status" not in job_columns:
                connection.execute(
                    "ALTER TABLE jobs ADD COLUMN diarization_status TEXT NOT NULL DEFAULT 'not_started'"
                )
                connection.execute("ALTER TABLE jobs ADD COLUMN diarization_error TEXT")
            segment_columns = {row["name"] for row in connection.execute("PRAGMA table_info(segments)")}
            if "speaker_label" not in segment_columns:
                connection.execute("ALTER TABLE segments ADD COLUMN speaker_label TEXT")
            if "machine_text" not in segment_columns:
                connection.execute("ALTER TABLE segments ADD COLUMN machine_text TEXT")
                connection.execute("UPDATE segments SET machine_text = text")
            if "edited_at" not in segment_columns:
                connection.execute("ALTER TABLE segments ADD COLUMN edited_at TEXT")
            if "reference_verified_at" not in segment_columns:
                connection.execute("ALTER TABLE segments ADD COLUMN reference_verified_at TEXT")
            if "summary_status" not in job_columns:
                connection.execute(
                    "ALTER TABLE jobs ADD COLUMN summary_status TEXT NOT NULL DEFAULT 'not_started'"
                )
                connection.execute("ALTER TABLE jobs ADD COLUMN summary_error TEXT")
            if "quality_profile" not in job_columns:
                connection.execute("ALTER TABLE jobs ADD COLUMN quality_profile TEXT")
                connection.execute("ALTER TABLE jobs ADD COLUMN asr_model TEXT")
            if "summary_progress" not in job_columns:
                connection.execute(
                    "ALTER TABLE jobs ADD COLUMN summary_progress INTEGER NOT NULL DEFAULT 0"
                )
                connection.execute(
                    "ALTER TABLE jobs ADD COLUMN summary_message TEXT NOT NULL DEFAULT '尚未开始总结'"
                )
            if "transcript_revision" not in job_columns:
                connection.execute(
                    "ALTER TABLE jobs ADD COLUMN transcript_revision INTEGER NOT NULL DEFAULT 0"
                )
            summary_columns = {
                row["name"] for row in connection.execute("PRAGMA table_info(summaries)")
            }
            if "source_revision" not in summary_columns:
                connection.execute(
                    "ALTER TABLE summaries ADD COLUMN source_revision INTEGER NOT NULL DEFAULT 0"
                )

    def recover_interrupted(self) -> int:
        placeholders = ",".join("?" for _ in RUNNING_STATUSES)
        now = utc_now()
        with self._connect() as connection:
            cursor = connection.execute(
                f"""UPDATE jobs
                    SET status = ?, progress = 0, message = ?, error_code = ?,
                        error_message = ?, updated_at = ?
                    WHERE status IN ({placeholders})""",
                (
                    JobStatus.FAILED,
                    "服务曾在处理期间中断，可重试",
                    "WORKER_INTERRUPTED",
                    "服务重启时发现未完成任务",
                    now,
                    *(str(status) for status in RUNNING_STATUSES),
                ),
            )
            recovered = cursor.rowcount
            recovered += connection.execute(
                """UPDATE jobs SET diarization_status = ?, diarization_error = ?, updated_at = ?
                   WHERE diarization_status IN (?, ?)""",
                (DiarizationStatus.FAILED, "服务在说话人分析期间中断", now,
                 DiarizationStatus.QUEUED, DiarizationStatus.PROCESSING),
            ).rowcount
            recovered += connection.execute(
                """UPDATE jobs SET summary_status = ?, summary_error = ?,
                          summary_message = ?, updated_at = ?
                   WHERE summary_status IN (?, ?)""",
                (SummaryStatus.FAILED, "服务在总结期间中断", "总结中断，可从已完成分块重试", now,
                 SummaryStatus.QUEUED, SummaryStatus.PROCESSING),
            ).rowcount
            return recovered

    def create_job(self, *, job_id: str, original_name: str, stored_path: Path,
                   media_type: str, size_bytes: int, quality_profile: str,
                   asr_model: str) -> dict[str, Any]:
        now = utc_now()
        with self._connect() as connection:
            connection.execute(
                """INSERT INTO jobs
                   (id, original_name, stored_path, media_type, size_bytes, status,
                    progress, message, quality_profile, asr_model, created_at, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?, 0, ?, ?, ?, ?, ?)""",
                (job_id, original_name, str(stored_path), media_type,
                 size_bytes, JobStatus.QUEUED, "等待处理", quality_profile,
                 asr_model, now, now),
            )
        return self.get_job(job_id)

    def get_job(self, job_id: str, *, include_segments: bool = True) -> dict[str, Any]:
        with self._connect() as connection:
            row = connection.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
            if row is None:
                raise KeyError(job_id)
            job = dict(row)
            job["segments"] = []
            if include_segments:
                segment_rows = connection.execute(
                    """SELECT id, start_seconds AS start, end_seconds AS end, text,
                              machine_text, edited_at, reference_verified_at,
                              (reference_verified_at IS NOT NULL) AS reference_verified,
                              (text != machine_text) AS corrected,
                              speaker_label AS speaker
                       FROM segments WHERE job_id = ? ORDER BY ordinal""",
                    (job_id,),
                ).fetchall()
                job["segments"] = [dict(segment) for segment in segment_rows]
            profiles = connection.execute(
                "SELECT speaker_label, display_name FROM speaker_profiles WHERE job_id = ?",
                (job_id,),
            ).fetchall()
            job["speakers"] = {row["speaker_label"]: row["display_name"] for row in profiles}
            summary_row = connection.execute(
                "SELECT * FROM summaries WHERE job_id = ?", (job_id,)
            ).fetchone()
            job["summary"] = self._read_summary(connection, summary_row) if summary_row else None
            job["summary_stale"] = bool(
                summary_row and summary_row["source_revision"] != job["transcript_revision"]
            )
            return job

    def list_jobs(self, limit: int = 100) -> list[dict[str, Any]]:
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT * FROM jobs ORDER BY created_at DESC LIMIT ?", (limit,)
            ).fetchall()
        return [{**dict(row), "segments": [], "speakers": {}, "summary": None,
                 "summary_stale": False} for row in rows]

    @staticmethod
    def _read_summary(connection: sqlite3.Connection, summary: sqlite3.Row) -> dict[str, Any]:
        items = connection.execute(
            "SELECT * FROM summary_items WHERE summary_id = ? ORDER BY kind, ordinal",
            (summary["id"],),
        ).fetchall()
        result_items: dict[str, list[dict[str, Any]]] = {"highlight": [], "action_item": []}
        for item in items:
            citations = connection.execute(
                """SELECT s.id AS segment_id, s.start_seconds AS start, s.end_seconds AS end
                   FROM summary_citations c JOIN segments s ON s.id = c.segment_id
                   WHERE c.item_id = ? ORDER BY c.ordinal""", (item["id"],)
            ).fetchall()
            result_items[item["kind"]].append({
                "text": item["text"], "citations": [dict(row) for row in citations]
            })
        return {
            "template": summary["template"], "model": summary["model"],
            "prompt_version": summary["prompt_version"], "title": summary["title"],
            "overview": summary["overview"],
            "source_revision": summary["source_revision"],
            "highlights": result_items["highlight"],
            "action_items": result_items["action_item"],
            "created_at": summary["created_at"],
        }

    def claim_next(self) -> dict[str, Any] | None:
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute(
                "SELECT id, attempt FROM jobs WHERE status = ? ORDER BY created_at LIMIT 1",
                (JobStatus.QUEUED,),
            ).fetchone()
            if row is None:
                connection.commit()
                return None
            now = utc_now()
            cursor = connection.execute(
                """UPDATE jobs SET status = ?, progress = 5, message = ?, updated_at = ?
                   WHERE id = ? AND status = ? AND attempt = ?""",
                (JobStatus.PROBING, "正在检查音频", now, row["id"],
                 JobStatus.QUEUED, row["attempt"]),
            )
            connection.commit()
            return self.get_job(row["id"]) if cursor.rowcount == 1 else None

    def update_state(self, job_id: str, attempt: int, status: JobStatus,
                     progress: int, message: str) -> bool:
        with self._connect() as connection:
            cursor = connection.execute(
                """UPDATE jobs SET status = ?, progress = ?, message = ?,
                   error_code = NULL, error_message = NULL, updated_at = ?
                   WHERE id = ? AND attempt = ?""",
                (status, progress, message, utc_now(), job_id, attempt),
            )
            return cursor.rowcount == 1

    def complete(self, job_id: str, attempt: int,
                 segments: list[TranscriptSegment]) -> bool:
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            current = connection.execute(
                "SELECT attempt, status FROM jobs WHERE id = ?", (job_id,)
            ).fetchone()
            if current is None or current["attempt"] != attempt or current["status"] != JobStatus.TRANSCRIBING:
                connection.rollback()
                return False
            connection.execute("DELETE FROM segments WHERE job_id = ?", (job_id,))
            connection.executemany(
                """INSERT INTO segments
                   (job_id, ordinal, start_seconds, end_seconds, text, machine_text,
                    edited_at, speaker_label)
                   VALUES (?, ?, ?, ?, ?, ?, NULL, ?)""",
                [(job_id, index, segment.start, segment.end, segment.text, segment.text,
                  segment.speaker)
                 for index, segment in enumerate(segments)],
            )
            connection.execute(
                """UPDATE jobs SET status = ?, progress = 100, message = ?, updated_at = ?
                   WHERE id = ? AND attempt = ?""",
                (JobStatus.COMPLETED, "转写完成", utc_now(), job_id, attempt),
            )
            connection.commit()
            return True

    def fail(self, job_id: str, attempt: int, code: str, message: str) -> bool:
        with self._connect() as connection:
            cursor = connection.execute(
                """UPDATE jobs SET status = ?, message = ?, error_code = ?,
                   error_message = ?, updated_at = ? WHERE id = ? AND attempt = ?""",
                (JobStatus.FAILED, "处理失败", code, message, utc_now(), job_id, attempt),
            )
            return cursor.rowcount == 1

    def retry(self, job_id: str) -> dict[str, Any]:
        with self._connect() as connection:
            exists = connection.execute(
                "SELECT 1 FROM jobs WHERE id = ?", (job_id,)
            ).fetchone()
            if exists is None:
                raise KeyError(job_id)
            cursor = connection.execute(
                """UPDATE jobs SET status = ?, progress = 0, message = ?,
                   error_code = NULL, error_message = NULL, attempt = attempt + 1,
                   updated_at = ? WHERE id = ? AND status = ?""",
                (JobStatus.QUEUED, "等待重试", utc_now(), job_id, JobStatus.FAILED),
            )
            if cursor.rowcount != 1:
                raise ValueError("job is not retryable")
        return self.get_job(job_id)

    def start_diarization(self, job_id: str) -> dict[str, Any]:
        with self._connect() as connection:
            cursor = connection.execute(
                """UPDATE jobs SET diarization_status = ?, diarization_error = NULL,
                   updated_at = ? WHERE id = ? AND status = ?
                   AND diarization_status IN (?, ?)""",
                (DiarizationStatus.QUEUED, utc_now(), job_id, JobStatus.COMPLETED,
                 DiarizationStatus.NOT_STARTED, DiarizationStatus.FAILED),
            )
            if cursor.rowcount != 1:
                if connection.execute("SELECT 1 FROM jobs WHERE id = ?", (job_id,)).fetchone() is None:
                    raise KeyError(job_id)
                raise ValueError("diarization is not startable")
        return self.get_job(job_id)

    def claim_diarization(self, job_id: str) -> bool:
        with self._connect() as connection:
            cursor = connection.execute(
                "UPDATE jobs SET diarization_status = ?, updated_at = ? WHERE id = ? AND diarization_status = ?",
                (DiarizationStatus.PROCESSING, utc_now(), job_id, DiarizationStatus.QUEUED),
            )
            return cursor.rowcount == 1

    def complete_diarization(self, job_id: str, turns: list[SpeakerTurn],
                             segments: list[TranscriptSegment]) -> None:
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            connection.execute("DELETE FROM speaker_turns WHERE job_id = ?", (job_id,))
            connection.execute("DELETE FROM speaker_profiles WHERE job_id = ?", (job_id,))
            connection.executemany(
                "INSERT INTO speaker_turns (job_id, ordinal, start_seconds, end_seconds, speaker_label) VALUES (?, ?, ?, ?, ?)",
                [(job_id, i, turn.start, turn.end, turn.speaker) for i, turn in enumerate(turns)],
            )
            labels = sorted({turn.speaker for turn in turns})
            connection.executemany(
                "INSERT INTO speaker_profiles (job_id, speaker_label, display_name) VALUES (?, ?, ?)",
                [(job_id, label, label) for label in labels],
            )
            connection.executemany(
                "UPDATE segments SET speaker_label = ? WHERE job_id = ? AND ordinal = ?",
                [(segment.speaker, job_id, i) for i, segment in enumerate(segments)],
            )
            connection.execute(
                "UPDATE jobs SET diarization_status = ?, diarization_error = NULL, updated_at = ? WHERE id = ?",
                (DiarizationStatus.COMPLETED, utc_now(), job_id),
            )

    def fail_diarization(self, job_id: str, message: str) -> None:
        with self._connect() as connection:
            connection.execute(
                "UPDATE jobs SET diarization_status = ?, diarization_error = ?, updated_at = ? WHERE id = ?",
                (DiarizationStatus.FAILED, message[:500], utc_now(), job_id),
            )

    def rename_speaker(self, job_id: str, label: str, display_name: str) -> dict[str, Any]:
        with self._connect() as connection:
            cursor = connection.execute(
                "UPDATE speaker_profiles SET display_name = ? WHERE job_id = ? AND speaker_label = ?",
                (display_name.strip(), job_id, label),
            )
            if cursor.rowcount != 1:
                raise KeyError(label)
        return self.get_job(job_id)

    def update_segment_text(self, job_id: str, segment_id: int, text: str,
                            expected_revision: int) -> dict[str, Any]:
        value = text.strip()
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            job = connection.execute(
                "SELECT status, summary_status, transcript_revision FROM jobs WHERE id = ?",
                (job_id,),
            ).fetchone()
            if job is None:
                raise KeyError(job_id)
            if job["status"] != JobStatus.COMPLETED:
                raise ValueError("job is not completed")
            if job["summary_status"] in {SummaryStatus.QUEUED, SummaryStatus.PROCESSING}:
                raise CorrectionLocked(job_id)
            if job["transcript_revision"] != expected_revision:
                raise TranscriptRevisionConflict(job["transcript_revision"])
            segment = connection.execute(
                "SELECT text, machine_text FROM segments WHERE id = ? AND job_id = ?",
                (segment_id, job_id),
            ).fetchone()
            if segment is None:
                raise KeyError(segment_id)
            if segment["text"] == value:
                connection.commit()
                return self.get_job(job_id)
            edited_at = None if value == segment["machine_text"] else utc_now()
            connection.execute(
                """UPDATE segments SET text = ?, edited_at = ?, reference_verified_at = NULL
                   WHERE id = ? AND job_id = ?""",
                (value, edited_at, segment_id, job_id),
            )
            connection.execute(
                "UPDATE jobs SET transcript_revision = transcript_revision + 1, updated_at = ? WHERE id = ?",
                (utc_now(), job_id),
            )
            connection.commit()
        return self.get_job(job_id)

    def set_segment_reference(self, job_id: str, segment_id: int, verified: bool,
                              expected_revision: int) -> dict[str, Any]:
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            job = connection.execute(
                "SELECT status, transcript_revision FROM jobs WHERE id = ?", (job_id,)
            ).fetchone()
            if job is None:
                raise KeyError(job_id)
            if job["status"] != JobStatus.COMPLETED:
                raise ValueError("job is not completed")
            if job["transcript_revision"] != expected_revision:
                raise TranscriptRevisionConflict(job["transcript_revision"])
            segment = connection.execute(
                "SELECT reference_verified_at FROM segments WHERE id = ? AND job_id = ?",
                (segment_id, job_id),
            ).fetchone()
            if segment is None:
                raise KeyError(segment_id)
            currently_verified = segment["reference_verified_at"] is not None
            if currently_verified != verified:
                connection.execute(
                    "UPDATE segments SET reference_verified_at = ? WHERE id = ? AND job_id = ?",
                    (utc_now() if verified else None, segment_id, job_id),
                )
            connection.commit()
        return self.get_job(job_id)

    def get_reference_segments(self, job_id: str) -> list[dict[str, Any]]:
        with self._connect() as connection:
            if connection.execute("SELECT 1 FROM jobs WHERE id = ?", (job_id,)).fetchone() is None:
                raise KeyError(job_id)
            rows = connection.execute(
                """SELECT id, start_seconds AS start, end_seconds AS end, text, machine_text
                   FROM segments WHERE job_id = ? AND reference_verified_at IS NOT NULL
                   ORDER BY ordinal""",
                (job_id,),
            ).fetchall()
        return [dict(row) for row in rows]

    def confirm_corrected_references(self, job_id: str,
                                     expected_revision: int) -> tuple[dict[str, Any], int, int]:
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            job = connection.execute(
                "SELECT status, transcript_revision FROM jobs WHERE id = ?", (job_id,)
            ).fetchone()
            if job is None:
                raise KeyError(job_id)
            if job["status"] != JobStatus.COMPLETED:
                raise ValueError("job is not completed")
            if job["transcript_revision"] != expected_revision:
                raise TranscriptRevisionConflict(job["transcript_revision"])
            corrected_segments = connection.execute(
                "SELECT COUNT(*) FROM segments WHERE job_id = ? AND text != machine_text",
                (job_id,),
            ).fetchone()[0]
            cursor = connection.execute(
                """UPDATE segments SET reference_verified_at = ?
                   WHERE job_id = ? AND text != machine_text
                     AND reference_verified_at IS NULL""",
                (utc_now(), job_id),
            )
            newly_verified = cursor.rowcount
            connection.commit()
        return self.get_job(job_id), newly_verified, corrected_segments

    def start_summary(self, job_id: str) -> dict[str, Any]:
        with self._connect() as connection:
            cursor = connection.execute(
                """UPDATE jobs SET summary_status = ?, summary_error = NULL,
                          summary_progress = 0, summary_message = ?, updated_at = ?
                   WHERE id = ? AND status = ? AND summary_status NOT IN (?, ?)""",
                (SummaryStatus.QUEUED, "等待本地总结", utc_now(), job_id, JobStatus.COMPLETED,
                 SummaryStatus.QUEUED, SummaryStatus.PROCESSING),
            )
            if cursor.rowcount != 1:
                if connection.execute("SELECT 1 FROM jobs WHERE id = ?", (job_id,)).fetchone() is None:
                    raise KeyError(job_id)
                raise ValueError("summary is not startable")
        return self.get_job(job_id)

    def claim_summary(self, job_id: str) -> bool:
        with self._connect() as connection:
            cursor = connection.execute(
                """UPDATE jobs SET summary_status = ?, summary_progress = 1,
                          summary_message = ?, updated_at = ?
                   WHERE id = ? AND summary_status = ?""",
                (SummaryStatus.PROCESSING, "准备总结分块", utc_now(), job_id,
                 SummaryStatus.QUEUED),
            )
            return cursor.rowcount == 1

    def get_summary_chunk(self, job_id: str, template: str, model: str,
                          prompt_version: str, chunk_index: int,
                          input_hash: str) -> dict[str, Any] | None:
        with self._connect() as connection:
            row = connection.execute(
                """SELECT output_json FROM summary_chunks
                   WHERE job_id = ? AND template = ? AND model = ?
                     AND prompt_version = ? AND chunk_index = ? AND input_hash = ?""",
                (job_id, template, model, prompt_version, chunk_index, input_hash),
            ).fetchone()
        if row is None:
            return None
        try:
            value = json.loads(row["output_json"])
        except (TypeError, json.JSONDecodeError):
            return None
        return value if isinstance(value, dict) else None

    def save_summary_chunk(self, job_id: str, template: str, model: str,
                           prompt_version: str, chunk_index: int,
                           input_hash: str, output: dict[str, Any]) -> None:
        with self._connect() as connection:
            connection.execute(
                """INSERT INTO summary_chunks
                   (job_id, template, model, prompt_version, chunk_index,
                    input_hash, output_json, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                   ON CONFLICT(job_id, template, model, prompt_version, chunk_index)
                   DO UPDATE SET input_hash = excluded.input_hash,
                                 output_json = excluded.output_json,
                                 created_at = excluded.created_at""",
                (job_id, template, model, prompt_version, chunk_index, input_hash,
                 json.dumps(output, ensure_ascii=False), utc_now()),
            )

    def update_summary_progress(self, job_id: str, progress: int, message: str) -> None:
        with self._connect() as connection:
            connection.execute(
                """UPDATE jobs SET summary_progress = MAX(summary_progress, ?),
                          summary_message = ?, updated_at = ?
                   WHERE id = ? AND summary_status = ?""",
                (max(0, min(99, progress)), message[:100], utc_now(), job_id,
                 SummaryStatus.PROCESSING),
            )

    def complete_summary(self, job_id: str, template: str, model: str,
                         prompt_version: str, summary: GeneratedSummary,
                         source_revision: int) -> None:
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            current = connection.execute(
                "SELECT transcript_revision FROM jobs WHERE id = ?", (job_id,)
            ).fetchone()
            if current is None or current["transcript_revision"] != source_revision:
                raise TranscriptRevisionConflict("正文版本已变化，请重新生成总结")
            old = connection.execute("SELECT id FROM summaries WHERE job_id = ?", (job_id,)).fetchone()
            if old:
                connection.execute("DELETE FROM summaries WHERE id = ?", (old["id"],))
            cursor = connection.execute(
                """INSERT INTO summaries
                   (job_id, template, model, prompt_version, title, overview,
                    source_revision, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (job_id, template, model, prompt_version, summary.title,
                 summary.overview, source_revision, utc_now()),
            )
            summary_id = cursor.lastrowid
            for kind, values in (("highlight", summary.highlights),
                                 ("action_item", summary.action_items)):
                for ordinal, item in enumerate(values):
                    item_cursor = connection.execute(
                        "INSERT INTO summary_items (summary_id, kind, ordinal, text) VALUES (?, ?, ?, ?)",
                        (summary_id, kind, ordinal, item.text),
                    )
                    connection.executemany(
                        "INSERT INTO summary_citations (item_id, ordinal, segment_id) VALUES (?, ?, ?)",
                        [(item_cursor.lastrowid, index, segment_id)
                         for index, segment_id in enumerate(item.segment_ids)],
                    )
            connection.execute(
                """UPDATE jobs SET summary_status = ?, summary_error = NULL,
                          summary_progress = 100, summary_message = ?, updated_at = ?
                   WHERE id = ?""",
                (SummaryStatus.COMPLETED, "总结完成", utc_now(), job_id),
            )

    def fail_summary(self, job_id: str, message: str) -> None:
        with self._connect() as connection:
            connection.execute(
                """UPDATE jobs SET summary_status = ?, summary_error = ?,
                          summary_message = ?, updated_at = ? WHERE id = ?""",
                (SummaryStatus.FAILED, message[:500], "总结失败，可从已完成分块重试",
                 utc_now(), job_id),
            )
