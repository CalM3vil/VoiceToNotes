"""voice-to-notes ASR 微服务：转写 + 说话人分离。

依赖 whisperX（faster-whisper large-v3 + pyannote diarization）。
模型按需加载，同一时间仅处理一个转写任务，防 CPU/内存溢出。
"""
import logging
import os
import threading
import time
from typing import Optional

import whisperx
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
logger = logging.getLogger("asr")

MODEL_SIZE = os.getenv("ASR_MODEL", "large-v3")
DEVICE = os.getenv("ASR_DEVICE", "cpu")
COMPUTE_TYPE = os.getenv("ASR_COMPUTE_TYPE", "int8")
BATCH_SIZE = int(os.getenv("ASR_BATCH_SIZE", "16"))
HF_TOKEN = os.getenv("HF_TOKEN", "")

app = FastAPI(
    title="voice-to-notes ASR Service",
    description="录音转写 + 说话人分离（whisperX）",
    version="0.1.0",
)

_transcribe_lock = threading.Lock()
_pipeline: Optional[dict] = None
_pipeline_lock = threading.Lock()


class TranscribeRequest(BaseModel):
    file_path: str = Field(..., description="待转写音频文件的绝对路径（mp3/m4a/wav/mp4）")


class Segment(BaseModel):
    start: float = Field(..., description="起始时间（秒）")
    end: float = Field(..., description="结束时间（秒）")
    text: str = Field(..., description="该段文本")
    speaker: Optional[str] = Field(None, description="说话人标签，未启用/失败时为 null")


class TranscribeResponse(BaseModel):
    language: str = Field(..., description="检测语言代码，如 zh、en")
    duration: float = Field(..., description="音频时长（秒）")
    segments: list[Segment] = Field(..., description="带时间戳与说话人的分段结果")


def load_pipeline() -> dict:
    """懒加载 ASR + 对齐 + 说话人分离模型，进程内只加载一次。"""
    global _pipeline
    with _pipeline_lock:
        if _pipeline is not None:
            return _pipeline
        logger.info("加载 whisperX 模型 %s (device=%s, compute_type=%s) ...",
                    MODEL_SIZE, DEVICE, COMPUTE_TYPE)
        t0 = time.time()
        model = whisperx.load_model(MODEL_SIZE, device=DEVICE, compute_type=COMPUTE_TYPE)

        diarize = None
        if HF_TOKEN:
            try:
                diarize = whisperx.DiarizationPipeline(use_auth_token=HF_TOKEN, device=DEVICE)
                logger.info("pyannote 说话人分离模型加载完成")
            except Exception as exc:
                logger.warning("pyannote 加载失败，说话人分离不可用: %s", exc)
        else:
            logger.warning("未配置 HF_TOKEN，说话人分离不可用")

        _pipeline = {"asr": model, "diarize": diarize}
        logger.info("模型加载完成，耗时 %.1fs", time.time() - t0)
        return _pipeline


@app.get("/health")
def health() -> dict:
    return {"status": "ok", "model": MODEL_SIZE, "device": DEVICE}


@app.post("/transcribe", response_model=TranscribeResponse)
def transcribe(req: TranscribeRequest) -> TranscribeResponse:
    if not os.path.isfile(req.file_path):
        raise HTTPException(status_code=404, detail=f"文件不存在: {req.file_path}")

    if not _transcribe_lock.acquire(blocking=False):
        raise HTTPException(status_code=503, detail="已有转写任务进行中，请稍后重试")
    try:
        t0 = time.time()
        pipeline = load_pipeline()

        logger.info("开始转写: %s", req.file_path)
        audio = whisperx.load_audio(req.file_path)
        duration = float(len(audio)) / 16000.0

        result = pipeline["asr"].transcribe(audio, batch_size=BATCH_SIZE)
        language = result.get("language", "unknown")

        result = _align(pipeline, result, audio, language)
        segments = _diarize(pipeline, result, audio)

        logger.info("转写完成: %s（%.1fs，%d 段，耗时 %.1fs）",
                    req.file_path, duration, len(segments), time.time() - t0)
        return TranscribeResponse(
            language=language,
            duration=duration,
            segments=[Segment(**seg) for seg in segments],
        )
    except HTTPException:
        raise
    except Exception as exc:
        logger.exception("转写失败: %s", req.file_path)
        raise HTTPException(status_code=500, detail=f"转写失败: {exc}") from exc
    finally:
        _transcribe_lock.release()


def _align(pipeline: dict, result: dict, audio, language: str) -> dict:
    """词级时间戳对齐；语言无对齐模型时保持原结果。"""
    try:
        model_a, metadata = whisperx.load_align_model(
            language_code=language, device=DEVICE)
        return whisperx.align(
            result["segments"], model_a, metadata, audio, device=DEVICE,
            return_char_alignments=False,
        )
    except Exception as exc:
        logger.warning("对齐失败，使用原分段: %s", exc)
        return result


def _diarize(pipeline: dict, result: dict, audio) -> list[dict]:
    """说话人分离并合并到段落；失败或未启用时返回无 speaker 标签的段落。"""
    diarize = pipeline.get("diarize")
    segments = [
        {
            "start": seg.get("start", 0.0),
            "end": seg.get("end", 0.0),
            "text": seg.get("text", ""),
            "speaker": seg.get("speaker"),
        }
        for seg in result["segments"]
    ]
    if diarize is None:
        return segments
    try:
        diarize_segments = diarize(audio)
        result = whisperx.assign_word_speakers(diarize_segments, result)
        segments = [
            {
                "start": seg.get("start", 0.0),
                "end": seg.get("end", 0.0),
                "text": seg.get("text", ""),
                "speaker": seg.get("speaker"),
            }
            for seg in result["segments"]
        ]
    except Exception as exc:
        logger.warning("说话人分离失败，返回无 speaker 段落: %s", exc)
    return segments
