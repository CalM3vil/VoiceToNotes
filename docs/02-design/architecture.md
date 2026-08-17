# 架构、领域与权限

## 边界

```text
Vue 3 web ──REST/SSE──> FastAPI
                         ├── SQLite repository
                         ├── controlled file store
                         ├── controlled Obsidian exporter
                         └── single GPU worker ──> faster-whisper
```

前端不接触文件系统路径、模型 Token 或数据库。FastAPI 是唯一业务边界；worker 只领取数据库中的任务。当前没有云端依赖。

Markdown 预览与导出共用确定性渲染器。导出目标由 `VTN_OBSIDIAN_VAULT` 和 `VTN_OBSIDIAN_EXPORT_DIR` 配置，客户端只能决定是否覆盖，不能提交文件名或路径。后端解析 Vault、固定子目录与目标文件后再次校验包含关系，在目标目录内写临时文件、`fsync` 后以 `os.replace` 原子替换。官方 Obsidian URI 只用于打开结果，不用于写入。

音频接口也不接受路径，只读取 Job 持久化的 `stored_path`。Markdown 时间戳指向配置的 loopback Web 地址，Vue 从 `job/t` 查询参数恢复任务并调用浏览器音频控件定位；因此原始音频仍不离开本机。

转写使用 faster-whisper 的段落时间戳和内置 Silero VAD。快速档为 `small`，高质量档为 `large-v3-turbo`；模型在任务创建时解析并持久化，单 GPU worker 处理任务时按实际模型懒加载，并在每个任务终态主动卸载，给后续 pyannote/Ollama 阶段释放 4GB 显存。SLICE-02 直接使用 pyannote.audio 4.x community-1，避免 WhisperX 3.7.6 对 pyannote `<4` 的版本冲突；词级对齐延后单独评估。

本机 TorchCodec wheel 与 CUDA 12.8 的动态库版本不匹配。diarizer 不使用其内置解码；它在任务目录中短暂生成 16 kHz 单声道 WAV，通过 torchaudio 读成波形后立即删除，再将内存数据交给 pyannote。

## 实体

### Job

`id, original_name, stored_path, media_type, size_bytes, quality_profile?, asr_model?, status, progress, message, error_code, error_message, attempt, created_at, updated_at`

`quality_profile/asr_model` 仅迁移前旧任务可空；新任务创建后不可变，retry 沿用原模型。

### Segment

`id, job_id, ordinal, start_seconds, end_seconds, machine_text, text, edited_at?, reference_verified_at?, speaker_label?`

`machine_text` 是 ASR 首次写入的不可变原稿，`text` 是下游唯一读取的当前正文。Job 的 `transcript_revision` 是并发控制与下游派生版本；只有正文实际变化时在同一事务内递增。恢复原稿不删除 Segment，只令 `text = machine_text, edited_at = null`。

`reference_verified_at` 表示用户已回听并确认当前 `text` 可作人工真值。它与 corrected 独立：原稿正确也可确认，编辑过不代表已确认。正文变化事务总会清空标记。CER 是从已确认片段即时派生的数据，不落库；JiWER 只做字符对齐，项目代码固定归一化和 600 秒决策门槛。

### SpeakerTurn / SpeakerProfile

`SpeakerTurn(job_id, ordinal, start_seconds, end_seconds, speaker_label)` 保存分离原始时段；`SpeakerProfile(job_id, speaker_label, display_name)` 保存任务内重命名。Job 新增独立的 `diarization_status/error`，不改写已完成的 ASR 状态。

### Summary / SummaryItem / Citation

Job 拥有至多一份当前 Summary，记录 template、model、prompt_version、title、overview 和生成时间。SummaryItem 按 `highlight | action_item` 分类并有序排列。Citation 只存已校验的 segment_id，查询时 join Segment 派生 start/end。Job 的 `summary_status/error` 独立于 ASR 和 diarization。

Summary 额外记录 `source_revision`。`source_revision != job.transcript_revision` 时总结为 stale：保留供用户参考，但 Markdown 不将其作为当前提要。总结生成读取 revision 快照，并在最终事务再次比较，防止生成期间的旧输入覆盖新正文。

## 总结流水线

```text
segments + speaker names
  -> deterministic chunks
  -> Ollama map(JSON: claims + source segment IDs)
  -> persist each map result by input hash
  -> validate IDs / discard invalid claims
  -> hierarchical Ollama reduce (fan-in <= 4)
  -> validate IDs again
  -> atomic SQLite replacement
```

Ollama URL 在启动时校验为 `localhost/127.0.0.1/::1`。转写文本被包裹为不可信的记录数据，模型没有工具和文件系统权限。

Map 缓存存于 `summary_chunks`，键包含 job、template、model、prompt_version、chunk_index，记录输入 SHA-256 和结构化 JSON。重试仅复用哈希相同的块；Reduce 中间结果不落库，任何失败都不替换当前 Summary。任务通过 `summary_progress/message` 暴露非敏感进度。

本机 4 GiB GPU 使用 8K 上下文和约 5,500 字符分块。16K 上下文会使 Qwen3 4B 约 46% 卸载到 CPU，不作为默认配置。

Job 拥有录音和 Segment。删除策略在后续切片定义前不提供删除 API。

## 状态机

```text
queued -> probing -> transcribing -> completed
   |          |            |
   +----------+------------+-> failed

failed --retry--> queued (attempt + 1)
```

SQLite 的状态更新与 attempt 校验构成事务边界，防止旧 worker 覆盖新重试。

## 权限

当前只有本机用户，不设账号。服务只监听 loopback，资源所有权隐含为本机进程用户。若未来开放局域网访问，必须先新增认证、每资源 owner_id 和权限矩阵，不能沿用当前假设。

## 故障与恢复

- 启动时将遗留的 `probing/transcribing` 标记为 `failed`，错误码 `WORKER_INTERRUPTED`。
- GPU 不可用时不回退到不受控云服务。
- Ollama 连接错误和 502/503/504 使用 1 秒、2 秒退避，最多三次请求；JSON/引用校验错误不重试。
- 数据库写入与文件写入失败返回稳定错误码，日志包含 job_id。
- SSE 断线不影响任务，客户端用 GET 恢复。
