# 旧 ASR 原型（只读参考）

> 当前执行入口已经迁移到 `apps/api`。本目录在 SLICE-01 验收前保留用于比对，禁止作为当前启动入口；迁移确认后归档或删除。

# voice-to-notes ASR 微服务

独立 Python FastAPI 服务（默认 :5000），负责录音转写与说话人分离。

- 引擎：whisperX 3.7.6（faster-whisper large-v3 + pyannote speaker-diarization-3.1）
- 环境：Python 3.12 + torch CPU（本机无 GPU）
- 并发：同一时间仅处理一个转写任务，busy 时返回 503，防内存溢出

## 启动

```bash
cd asr
bash run.sh --download   # 首次：装依赖 + 预下载模型（最耗时，约 3-5GB）
bash run.sh              # 再次：直接启动服务
```

## 接口

| 方法 | 路径 | 说明 |
| ---- | ---- | ---- |
| GET | /health | 健康检查，返回 model / device |
| POST | /transcribe | 入参 `{file_path}`，返回 `{language, duration, segments[]}` |

### /transcribe 响应示例

```json
{
  "language": "zh",
  "duration": 42.13,
  "segments": [
    {"start": 0.0, "end": 2.4, "text": "大家好，今天聊聊……", "speaker": "SPEAKER_00"},
    {"start": 2.4, "end": 6.1, "text": "嗯，我这边……", "speaker": "SPEAKER_01"}
  ]
}
```

> `speaker` 为 null 表示未配置 `HF_TOKEN` 或 pyannote 加载失败。

## 配置（环境变量，可写进 asr/.env）

| 变量 | 默认值 | 说明 |
| ---- | ------ | ---- |
| HF_TOKEN | （空） | HuggingFace read token，pyannote 说话人分离必需 |
| ASR_MODEL | large-v3 | 转写模型名，可切换（如 medium） |
| ASR_DEVICE | cpu | 计算设备 |
| ASR_COMPUTE_TYPE | int8 | 量化精度，内存紧时保持 int8 |
| ASR_BATCH_SIZE | 16 | 转写 batch size |

## 验证

```bash
curl http://localhost:5000/health
curl -X POST http://localhost:5000/transcribe \
  -H 'Content-Type: application/json' \
  -d '{"file_path": "/abs/path/to/test.mp3"}'
```
