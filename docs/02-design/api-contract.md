# API 契约

Base URL：`http://127.0.0.1:8000/api/v1`

错误结构统一为：

```json
{"error":{"code":"INVALID_AUDIO","message":"音频无法解码"}}
```

## POST /jobs

`multipart/form-data`，字段 `file` 与 `qualityProfile`。`qualityProfile` 可为 `fast | quality`，省略时为 `quality`。成功返回 HTTP 202：

```json
{"id":"uuid","status":"queued","progress":0,"message":"等待处理"}
```

限制：500 MiB；允许扩展名 `.mp3/.m4a/.wav/.mp4`。服务端文件名始终由 UUID 生成。

## GET /jobs

返回按创建时间倒序的任务摘要数组。MVP 不分页，最多 100 条。

## GET /jobs/{job_id}

```json
{
  "id":"uuid",
  "originalName":"课堂录音.mp3",
  "status":"completed",
  "progress":100,
  "message":"转写完成",
  "attempt":1,
  "createdAt":"2026-08-14T12:00:00Z",
  "qualityProfile":"quality",
  "asrModel":"large-v3-turbo",
  "diarizationStatus":"completed",
  "summaryStatus":"completed",
  "summary":{
    "template":"conversation",
    "title":"AI 职业方向的午餐交谈",
    "overview":"……",
    "highlights":[{"text":"……","citations":[{"segmentId":42,"start":28.6,"end":31.6}]}],
    "actionItems":[]
  },
  "speakers":{"SPEAKER_00":"Charles","SPEAKER_01":"Clamez"},
  "segments":[{"id":1,"start":0.0,"end":2.4,"text":"大家好。","speaker":"SPEAKER_00"}]
}
```

`qualityProfile` 和 `asrModel` 对迁移前旧任务可为 `null`；新任务必须同时存在。快速档映射 `small`，高质量档映射 `VTN_MODEL`（默认 `large-v3-turbo`），映射结果在创建任务时固化，不随服务后续配置变化。

`diarizationStatus` 为 `not_started | queued | processing | completed | failed`；`speaker` 在未分离或无可靠重叠时为 `null`。`speakers` 的 key 是稳定标签，value 是任务内显示名。

## GET /jobs/{job_id}/events

`text/event-stream`。连接后立即发当前快照，随后在状态变化时发送：

```text
event: progress
data: {"status":"transcribing","progress":35,"message":"正在转写"}
```

终态发送 `event: complete` 或 `event: failed` 后关闭。

## POST /jobs/{job_id}/retry

仅 `failed` 可重试。成功 HTTP 202；其他状态返回 `409 JOB_NOT_RETRYABLE`。

## POST /jobs/{job_id}/diarization

请求：`{"numSpeakers":2}`。仅已完成转写可启动，成功 HTTP 202。重复处理返回 `409 DIARIZATION_NOT_STARTABLE`；模型未配置返回 `503 DIARIZATION_MODEL_UNAVAILABLE`。

## PUT /jobs/{job_id}/speakers/{speaker_label}

请求：`{"displayName":"Charles"}`。标签必须来自该任务的分离结果；显示名去除首尾空白后长度 1–40。成功返回更新后的任务详情；不存在返回 `404 SPEAKER_NOT_FOUND`。

## POST /jobs/{job_id}/summary

请求：`{"template":"conversation"}`，值限于 `conversation | lecture | meeting | talk`。仅已完成且有转写片段的任务可启动，成功 HTTP 202。执行中重复请求返回 `409 SUMMARY_NOT_STARTABLE`；Ollama 未配置或 URL 非 loopback 返回 `503 LOCAL_SUMMARIZER_UNAVAILABLE`。

GET 详情中 `summaryStatus` 为 `not_started | queued | processing | completed | failed`；`summaryProgress` 为 0–100，`summaryMessage` 为不含正文的当前阶段。失败时 `summaryError` 非空，已完成 Map 块可在同配置重试时复用，原转写/旧总结不变。时间戳引用不接受模型提供的时间，只由 `segmentId` 查库派生。

## GET /jobs/{job_id}/markdown

仅完成任务可用；返回 `markdown`、后端清洗后的 `fileName`、Vault 内 `relativePath` 和目标是否 `exists`。预览不写文件。

## POST /jobs/{job_id}/export

请求只有 `{"overwrite":false}`。API 禁止额外字段，尤其不接受文件名或路径。目标已存在且未确认时返回 `409 EXPORT_TARGET_EXISTS`；成功返回：

```json
{"relativePath":"1_Resources/语音转写/课堂录音.md","obsidianUri":"obsidian://open?...","overwritten":false}
```

## GET /jobs/{job_id}/audio

返回该任务受控 uploads 目录中的原始媒体，支持浏览器 Range 回听。任务未完成返回 `409 JOB_NOT_COMPLETED`，文件越界或缺失拒绝访问。

## PUT /jobs/{job_id}/segments/{segment_id}

请求：`{"text":"人工校对正文","expectedRevision":3}`。文本去除首尾空白后长度为 1–5,000；额外字段拒绝。成功返回完整 Job，正文实际变化时 `transcriptRevision` 加一。

Segment 响应包含 `machineText`、当前 `text`、`corrected` 与可空 `editedAt`。Job 包含 `transcriptRevision`、`summaryStale`；Summary 包含 `sourceRevision`。

错误：旧版本为 `409 TRANSCRIPT_REVISION_CONFLICT`，总结运行锁为 `409 CORRECTION_LOCKED`，任务/片段不匹配为 `404 SEGMENT_NOT_FOUND`，非完成任务为 `409 CORRECTION_NOT_ALLOWED`。

## PUT /jobs/{job_id}/segments/{segment_id}/reference

请求 `{"verified":true,"expectedRevision":3}`，表示用户已回听并确认当前正文。成功返回完整 Job；标记操作不增加 revision。Segment 增加 `referenceVerified` 与 `referenceVerifiedAt`。旧 revision 返回 409，跨任务片段返回 404。

## GET /jobs/{job_id}/evaluation

返回 `status: insufficient | ready`、`targetSeconds=600`、`verifiedSeconds`、`coverage`、确认片段/参考字符数、`hits/substitutions/deletions/insertions`、可空 `cer` 和逐段结果。无参考字符时 CER 为 null；不足 600 秒即使有数值也不得作为质量决策。

## POST /jobs/{job_id}/references/confirm-corrections

请求 `{"confirmed":true,"expectedRevision":214}`。`confirmed` 只接受字面值 true，防止客户端误触；在一个事务中标记所有已修改但未确认的片段。返回 `job`、`newlyVerified`、`correctedSegments`。操作不修改正文 revision，重复调用新增数为零。
