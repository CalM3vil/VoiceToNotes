from __future__ import annotations

import logging
import threading
from pathlib import Path

from .domain import JobStatus
from .repository import JobRepository
from .transcriber import InvalidAudioError, Transcriber


logger = logging.getLogger(__name__)


class JobWorker:
    def __init__(self, repository: JobRepository, transcriber: Transcriber,
                 poll_seconds: float = 0.5):
        self.repository = repository
        self.transcriber = transcriber
        self.poll_seconds = poll_seconds
        self._stop = threading.Event()
        self._wake = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._thread = threading.Thread(target=self._run, name="transcription-worker", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()
        if self._thread:
            self._thread.join(timeout=10)

    def notify(self) -> None:
        self._wake.set()

    def process_once(self) -> bool:
        job = self.repository.claim_next()
        if job is None:
            return False
        job_id = job["id"]
        attempt = job["attempt"]
        path = Path(job["stored_path"])
        try:
            self.transcriber.probe(path)
            self.repository.update_state(
                job_id, attempt, JobStatus.TRANSCRIBING, 15, "正在转写中文音频"
            )
            segments = self.transcriber.transcribe(path, job.get("asr_model"))
            if not segments:
                raise InvalidAudioError("未识别到可用语音")
            self.repository.complete(job_id, attempt, segments)
        except InvalidAudioError as exc:
            self.repository.fail(job_id, attempt, "INVALID_AUDIO", str(exc))
        except RuntimeError as exc:
            code = "GPU_OUT_OF_MEMORY" if "out of memory" in str(exc).lower() else "TRANSCRIPTION_FAILED"
            self.repository.fail(job_id, attempt, code, str(exc)[:500])
            logger.exception("job %s failed with %s", job_id, code)
        except Exception as exc:
            self.repository.fail(job_id, attempt, "TRANSCRIPTION_FAILED", str(exc)[:500])
            logger.exception("job %s failed", job_id)
        finally:
            release = getattr(self.transcriber, "release", None)
            if callable(release):
                release()
        return True

    def _run(self) -> None:
        while not self._stop.is_set():
            if not self.process_once():
                self._wake.wait(self.poll_seconds)
                self._wake.clear()
