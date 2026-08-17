from __future__ import annotations

import asyncio
import json
import logging
import re
import shutil
from contextlib import asynccontextmanager
from pathlib import Path
from uuid import UUID, uuid4

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse

from .config import Settings
from .diarization import DiarizationRunner, PyannoteDiarizer
from .domain import TERMINAL_STATUSES, JobStatus, QualityProfile
from .exporter import ExportConflictError, ObsidianExporter
from .evaluation import evaluate_segments
from .repository import (CorrectionLocked, JobRepository,
                         TranscriptRevisionConflict)
from .schemas import (ConfirmCorrectionsRequest, ConfirmCorrectionsResponse,
                      DiarizationRequest, ErrorResponse, EvaluationResponse,
                      ExportRequest, ExportResult,
                      JobCreated, JobResponse, MarkdownPreview,
                      SegmentCorrectionRequest, SegmentReferenceRequest,
                      SpeakerRenameRequest, SummaryRequest)
from .summarization import OllamaSummaryModel, SummaryRunner
from .transcriber import FasterWhisperTranscriber
from .worker import JobWorker


logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger(__name__)
ALLOWED_EXTENSIONS = {".mp3", ".m4a", ".wav", ".mp4"}


def safe_original_name(name: str | None) -> str:
    value = Path(name or "audio").name
    value = re.sub(r"[\x00-\x1f\x7f]", "", value).strip()
    return value[:255] or "audio"


def as_job_response(job: dict) -> JobResponse:
    return JobResponse.model_validate(job)


def create_app(settings: Settings | None = None, *, transcriber=None,
               diarizer=None, summary_model=None, start_worker: bool = True) -> FastAPI:
    settings = settings or Settings()
    repository = JobRepository(settings.database_path)
    worker = JobWorker(repository, transcriber or FasterWhisperTranscriber(settings))
    diarizer = diarizer or PyannoteDiarizer(settings.diarization_model_path, settings.device)
    diarization_runner = DiarizationRunner(repository, diarizer)
    summary_model = summary_model or OllamaSummaryModel(
        settings.ollama_url, settings.summary_model, settings.summary_timeout_seconds
    )
    summary_runner = SummaryRunner(repository, summary_model)
    exporter = ObsidianExporter(
        settings.obsidian_vault, settings.obsidian_export_dir, settings.web_url
    )

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        repository.initialize()
        recovered = repository.recover_interrupted()
        if recovered:
            logger.warning("recovered %d interrupted jobs", recovered)
        if start_worker:
            worker.start()
        yield
        if start_worker:
            worker.stop()

    app = FastAPI(title="voice-to-notes API", version="0.1.0", lifespan=lifespan)
    app.state.settings = settings
    app.state.repository = repository
    app.state.worker = worker
    app.state.diarizer = diarizer
    app.state.summary_model = summary_model
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.allowed_origins,
        allow_credentials=False,
        allow_methods=["GET", "POST", "PUT"],
        allow_headers=["Content-Type"],
    )

    @app.exception_handler(HTTPException)
    async def http_error(_: Request, exc: HTTPException):
        detail = exc.detail if isinstance(exc.detail, dict) else {"code": "HTTP_ERROR", "message": str(exc.detail)}
        return JSONResponse(status_code=exc.status_code, content={"error": detail})

    @app.get("/health")
    async def health():
        return {"status": "ok", "model": settings.model, "device": settings.device}

    @app.post("/api/v1/jobs", status_code=202, response_model=JobCreated,
              responses={400: {"model": ErrorResponse}, 413: {"model": ErrorResponse}})
    async def create_job(file: UploadFile = File(...),
                         quality_profile: QualityProfile = Form(QualityProfile.QUALITY,
                                                                alias="qualityProfile")):
        original_name = safe_original_name(file.filename)
        extension = Path(original_name).suffix.lower()
        if extension not in ALLOWED_EXTENSIONS:
            raise HTTPException(400, {"code": "UNSUPPORTED_FILE_TYPE", "message": "仅支持 mp3、m4a、wav、mp4"})
        job_id = str(uuid4())
        job_dir = settings.uploads_dir / job_id
        job_dir.mkdir(parents=True, exist_ok=False)
        stored_path = job_dir / f"source{extension}"
        size = 0
        try:
            with stored_path.open("xb") as target:
                while chunk := await file.read(1024 * 1024):
                    size += len(chunk)
                    if size > settings.max_upload_bytes:
                        raise HTTPException(413, {"code": "FILE_TOO_LARGE", "message": "文件不能超过 500 MiB"})
                    target.write(chunk)
            if size == 0:
                raise HTTPException(400, {"code": "EMPTY_FILE", "message": "文件不能为空"})
            job = repository.create_job(
                job_id=job_id, original_name=original_name, stored_path=stored_path,
                media_type=file.content_type or "application/octet-stream", size_bytes=size,
                quality_profile=quality_profile.value,
                asr_model=settings.model_for_profile(quality_profile.value),
            )
        except Exception:
            shutil.rmtree(job_dir, ignore_errors=True)
            raise
        finally:
            await file.close()
        worker.notify()
        return JobCreated.model_validate(job)

    @app.get("/api/v1/jobs", response_model=list[JobResponse])
    async def list_jobs():
        return [as_job_response(job) for job in repository.list_jobs()]

    @app.get("/api/v1/jobs/{job_id}", response_model=JobResponse)
    async def get_job(job_id: UUID):
        try:
            return as_job_response(repository.get_job(str(job_id)))
        except KeyError:
            raise HTTPException(404, {"code": "JOB_NOT_FOUND", "message": "任务不存在"}) from None

    def completed_job(job_id: UUID) -> dict:
        try:
            job = repository.get_job(str(job_id))
        except KeyError:
            raise HTTPException(404, {"code": "JOB_NOT_FOUND", "message": "任务不存在"}) from None
        if job["status"] != JobStatus.COMPLETED:
            raise HTTPException(409, {"code": "JOB_NOT_COMPLETED", "message": "任务完成后才能预览或导出"})
        return job

    @app.get("/api/v1/jobs/{job_id}/markdown", response_model=MarkdownPreview)
    async def markdown_preview(job_id: UUID):
        return MarkdownPreview.model_validate(exporter.preview(completed_job(job_id)).__dict__)

    @app.post("/api/v1/jobs/{job_id}/export", response_model=ExportResult)
    async def export_note(job_id: UUID, request: ExportRequest):
        try:
            preview, overwritten, uri = exporter.export(completed_job(job_id), request.overwrite)
        except ExportConflictError:
            raise HTTPException(
                409, {"code": "EXPORT_TARGET_EXISTS", "message": "笔记已存在，请确认后覆盖"}
            ) from None
        return ExportResult(relative_path=preview.relative_path,
                            obsidian_uri=uri, overwritten=overwritten)

    @app.get("/api/v1/jobs/{job_id}/audio")
    async def job_audio(job_id: UUID):
        job = completed_job(job_id)
        path = Path(job["stored_path"]).resolve()
        if not path.is_relative_to(settings.uploads_dir.resolve()):
            raise HTTPException(403, {"code": "AUDIO_PATH_INVALID", "message": "任务音频路径无效"})
        if not path.is_file():
            raise HTTPException(404, {"code": "AUDIO_NOT_FOUND", "message": "任务音频不存在"})
        return FileResponse(path, media_type=job["media_type"])

    @app.post("/api/v1/jobs/{job_id}/retry", status_code=202, response_model=JobCreated)
    async def retry_job(job_id: UUID):
        try:
            job = repository.retry(str(job_id))
        except KeyError:
            raise HTTPException(404, {"code": "JOB_NOT_FOUND", "message": "任务不存在"}) from None
        except ValueError:
            raise HTTPException(409, {"code": "JOB_NOT_RETRYABLE", "message": "只有失败任务可以重试"}) from None
        worker.notify()
        return JobCreated.model_validate(job)

    @app.post("/api/v1/jobs/{job_id}/diarization", status_code=202,
              response_model=JobResponse)
    async def start_diarization(job_id: UUID, request: DiarizationRequest):
        if not diarizer.available():
            raise HTTPException(
                503, {"code": "DIARIZATION_MODEL_UNAVAILABLE", "message": "本地说话人模型尚未配置"}
            )
        try:
            job = repository.start_diarization(str(job_id))
        except KeyError:
            raise HTTPException(404, {"code": "JOB_NOT_FOUND", "message": "任务不存在"}) from None
        except ValueError:
            raise HTTPException(
                409, {"code": "DIARIZATION_NOT_STARTABLE", "message": "当前任务不能启动说话人分离"}
            ) from None
        diarization_runner.start(str(job_id), request.numSpeakers)
        return as_job_response(job)

    @app.put("/api/v1/jobs/{job_id}/speakers/{speaker_label}", response_model=JobResponse)
    async def rename_speaker(job_id: UUID, speaker_label: str,
                             request: SpeakerRenameRequest):
        try:
            return as_job_response(repository.rename_speaker(
                str(job_id), speaker_label, request.displayName
            ))
        except KeyError:
            raise HTTPException(
                404, {"code": "SPEAKER_NOT_FOUND", "message": "任务中不存在该说话人"}
            ) from None

    @app.put("/api/v1/jobs/{job_id}/segments/{segment_id}", response_model=JobResponse)
    async def correct_segment(job_id: UUID, segment_id: int,
                              request: SegmentCorrectionRequest):
        if not request.text.strip():
            raise HTTPException(422, {"code": "EMPTY_CORRECTION", "message": "校对文本不能为空"})
        try:
            return as_job_response(repository.update_segment_text(
                str(job_id), segment_id, request.text, request.expectedRevision
            ))
        except TranscriptRevisionConflict:
            raise HTTPException(
                409, {"code": "TRANSCRIPT_REVISION_CONFLICT",
                      "message": "转写已在其他页面更新，请刷新后重试"}
            ) from None
        except CorrectionLocked:
            raise HTTPException(
                409, {"code": "CORRECTION_LOCKED", "message": "总结生成期间不能修改正文"}
            ) from None
        except KeyError:
            raise HTTPException(
                404, {"code": "SEGMENT_NOT_FOUND", "message": "任务或转写片段不存在"}
            ) from None
        except ValueError:
            raise HTTPException(
                409, {"code": "CORRECTION_NOT_ALLOWED", "message": "当前任务不能校对"}
            ) from None

    @app.put("/api/v1/jobs/{job_id}/segments/{segment_id}/reference",
             response_model=JobResponse)
    async def set_segment_reference(job_id: UUID, segment_id: int,
                                    request: SegmentReferenceRequest):
        try:
            return as_job_response(repository.set_segment_reference(
                str(job_id), segment_id, request.verified, request.expectedRevision
            ))
        except TranscriptRevisionConflict:
            raise HTTPException(
                409, {"code": "TRANSCRIPT_REVISION_CONFLICT",
                      "message": "转写已更新，请刷新后重新确认参考片段"}
            ) from None
        except KeyError:
            raise HTTPException(
                404, {"code": "SEGMENT_NOT_FOUND", "message": "任务或转写片段不存在"}
            ) from None
        except ValueError:
            raise HTTPException(
                409, {"code": "REFERENCE_NOT_ALLOWED", "message": "当前任务不能标记参考片段"}
            ) from None

    @app.get("/api/v1/jobs/{job_id}/evaluation", response_model=EvaluationResponse)
    async def get_evaluation(job_id: UUID):
        try:
            return EvaluationResponse.model_validate(
                evaluate_segments(repository.get_reference_segments(str(job_id)))
            )
        except KeyError:
            raise HTTPException(404, {"code": "JOB_NOT_FOUND", "message": "任务不存在"}) from None

    @app.post("/api/v1/jobs/{job_id}/references/confirm-corrections",
              response_model=ConfirmCorrectionsResponse)
    async def confirm_corrected_references(job_id: UUID,
                                           request: ConfirmCorrectionsRequest):
        try:
            job, newly_verified, corrected_segments = repository.confirm_corrected_references(
                str(job_id), request.expectedRevision
            )
            return ConfirmCorrectionsResponse(
                job=as_job_response(job), newly_verified=newly_verified,
                corrected_segments=corrected_segments,
            )
        except TranscriptRevisionConflict:
            raise HTTPException(
                409, {"code": "TRANSCRIPT_REVISION_CONFLICT",
                      "message": "转写已更新，请刷新后重新确认"}
            ) from None
        except KeyError:
            raise HTTPException(404, {"code": "JOB_NOT_FOUND", "message": "任务不存在"}) from None
        except ValueError:
            raise HTTPException(
                409, {"code": "REFERENCE_NOT_ALLOWED", "message": "当前任务不能批量确认"}
            ) from None

    @app.post("/api/v1/jobs/{job_id}/summary", status_code=202,
              response_model=JobResponse)
    async def start_summary(job_id: UUID, request: SummaryRequest):
        if not summary_model.available():
            raise HTTPException(
                503, {"code": "LOCAL_SUMMARIZER_UNAVAILABLE",
                      "message": "本地总结模型未启动或尚未下载"}
            )
        try:
            job = repository.start_summary(str(job_id))
        except KeyError:
            raise HTTPException(404, {"code": "JOB_NOT_FOUND", "message": "任务不存在"}) from None
        except ValueError:
            raise HTTPException(
                409, {"code": "SUMMARY_NOT_STARTABLE", "message": "当前任务不能启动总结"}
            ) from None
        summary_runner.start(str(job_id), request.template)
        return as_job_response(job)

    @app.get("/api/v1/jobs/{job_id}/events")
    async def job_events(job_id: UUID, request: Request):
        job_id_value = str(job_id)
        try:
            repository.get_job(job_id_value, include_segments=False)
        except KeyError:
            raise HTTPException(404, {"code": "JOB_NOT_FOUND", "message": "任务不存在"}) from None

        async def stream():
            last_payload = None
            while not await request.is_disconnected():
                job = repository.get_job(job_id_value, include_segments=False)
                payload = json.dumps({
                    "status": job["status"], "progress": job["progress"],
                    "message": job["message"], "errorCode": job["error_code"],
                    "errorMessage": job["error_message"],
                }, ensure_ascii=False)
                if payload != last_payload:
                    status = JobStatus(job["status"])
                    event = "complete" if status == JobStatus.COMPLETED else "failed" if status == JobStatus.FAILED else "progress"
                    yield f"event: {event}\ndata: {payload}\n\n"
                    last_payload = payload
                    if status in TERMINAL_STATUSES:
                        return
                await asyncio.sleep(0.5)

        return StreamingResponse(stream(), media_type="text/event-stream",
                                 headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    return app


app = create_app()
