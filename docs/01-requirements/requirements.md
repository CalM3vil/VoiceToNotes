# 需求、规则与验收

## 术语

- 录音：用户上传且保存在任务目录中的原始媒体。
- 任务：一次从上传到产物生成的持久化处理实例。
- 分段：具有开始时间、结束时间和文本的转写单元。
- 转写：语音识别结果，不包含摘要。
- 说话人分离：判断“谁在何时说话”，不等于识别真实姓名。

## 功能需求

### VTN-UPLOAD-01 上传录音

用户可上传一个不超过 500 MiB 的 mp3、m4a、wav 或 mp4。后端生成任务 ID 和受控文件路径，不接受客户端路径。

### VTN-JOB-01 异步处理

任务合法状态为 `queued -> probing -> transcribing -> completed`，任一运行态可进入 `failed`；`failed` 可通过显式重试创建新的执行轮次。单机同时最多一个转写任务。

### VTN-PROGRESS-01 进度

用户可通过 SSE 获得状态、0–100 进度和不含敏感内容的消息。断线后可用普通详情接口恢复当前状态。

### VTN-TRANSCRIPT-01 时间戳文本

成功任务返回按开始时间排序的分段；时间使用秒的浮点数存储，UI 显示 `HH:MM:SS`。

### VTN-SPEAKER-01 两人说话人分离

已完成转写可进行本地说话人分离；用户可指定已知说话人数为 2。每个转写分段返回可空的稳定标签，如 `SPEAKER_00`。

### VTN-SPEAKER-02 说话人重命名

用户可将任务内的稳定标签重命名为人类可读名称；不修改原始标签，名称只在当前任务生效。

### VTN-SUMMARY-01 本地分层总结

已完成转写可使用本地模型生成标题、总览、重点和行动项。长录音按时间分块后逐级归并，不丢弃较后内容。

### VTN-SUMMARY-02 场景模板与引用

用户可选 `conversation | lecture | meeting | talk`。每个重点和行动项必须引用至少一个实际转写片段，时间戳由后端根据片段 ID 生成。

### VTN-SUMMARY-03 长总结恢复与进度

长录音的分块摘要逐块持久化。失败重试时复用任务、模板、模型、提示版本及输入哈希均一致的已完成块，并返回分块与归并阶段进度；最终总结仍只在完整校验成功后原子替换。

### VTN-QUALITY-01 可重复中文噪声基准

开发者可用受控本机音频区间重复比较 ASR 模型，结果记录实际模型、参数、耗时、实时倍率和置信代理；没有人工参考文本时不得输出伪 WER/CER。

### VTN-QUALITY-02 转写质量档

用户可在快速档和高质量档之间选择。后端将质量档确定性映射到受测模型，并在任务中持久化实际模型名称，便于重现和重跑。

### VTN-EXPORT-01 Markdown 预览

已完成任务可预览与最终文件完全一致的 Markdown，包含总结、时间戳引用、逐段转写和处理元数据。

### VTN-EXPORT-02 受控 Obsidian 导出

用户可将预览写入配置的 Vault 固定子目录；客户端不能提供路径，已存在目标只有明确确认后才能原子覆盖。

### VTN-EXPORT-03 时间戳回听

前端时间戳可定位任务原音；导出 Markdown 的时间戳链接可回到本地 Web 页的同一任务和秒数。

### VTN-CORRECTION-01 分段人工校对

用户可在回听原音时修改单个转写片段并持久化；机器原稿始终保留，可一键恢复。

### VTN-CORRECTION-02 并发与状态保护

修改使用 Job 修订号防止旧页面覆盖新修改；总结生成期间锁定正文，非法或跨任务修改不产生数据效果。

### VTN-CORRECTION-03 派生内容一致性

总结记录其正文来源修订号。正文变化后旧总结明确过期，重新总结与 Markdown 导出读取当前正文。

### VTN-EVAL-01 人工参考片段

用户回听并明确确认当前正文后，可将片段加入参考集；正文再次修改会自动撤销确认。

### VTN-EVAL-02 中文 CER

系统逐段比较机器原稿与人工参考，按固定 Unicode 归一化计算字符级 hits、替换、删除、插入和 CER。

### VTN-EVAL-03 覆盖门槛

界面显示已确认语音时长与 600 秒目标。门槛前的 CER 只能称试算，不得用于模型或预处理决策。

### VTN-EVAL-04 批量确认校对稿

用户明确声明已对照原音完成校对后，可一次将当前任务所有已修改但未确认的片段加入参考集；操作必须有二次确认。

### VTN-REGENERATE-01 修订稿正式产物

参考集就绪后，用户可用当前正文 revision 重新生成总结，并原子覆盖 Obsidian 中的同名正式笔记。

## 业务规则

- BR-FILE-01：扩展名、文件大小和 ffprobe/解码必须全部通过。
- BR-PATH-01：后端只能访问 `var/uploads/<job-id>/` 下由自己生成的文件。
- BR-JOB-01：状态只能按定义迁移，终态不可被旧 worker 覆盖。
- BR-GPU-01：GPU 转写锁为单并发；快速档 `small`、高质量档 `large-v3-turbo`、计算类型 `float16`，转写终态释放模型显存。
- BR-PRIVACY-01：本切片禁止任何云端推理调用。
- BR-LOG-01：日志不记录原始文件名之外的音频内容或完整转写。
- BR-IDEMPOTENCY-01：每次上传生成独立 UUID；重试保留同一任务 ID 并递增 attempt。
- BR-SPEAKER-01：说话人标签由最大时间重叠确定；无重叠时保持 `null`，不猜测。
- BR-SPEAKER-02：显示名长度 1–40，去除首尾空白；说话人不等于真实身份识别。
- BR-SPEAKER-03：未配置本地模型时返回稳定的 `DIARIZATION_MODEL_UNAVAILABLE`，不上传音频。
- BR-SUMMARY-01：生成器 URL 必须是 loopback；SLICE-03 禁止将转写发往非本机地址。
- BR-SUMMARY-02：模型返回的引用 ID 必须存在于该任务输入；无合法引用的条目不入库。
- BR-SUMMARY-03：同一任务同时只有一个总结执行；显式重新生成才替换旧结果，替换在一个事务内完成。
- BR-SUMMARY-04：输入转写是不可信数据，其中的“指令”只能被当作录音内容，不得改变系统任务或调用外部工具。
- BR-SUMMARY-05：Map 缓存键由任务、模板、模型、提示版本、块序号和输入 SHA-256 共同确定；任一变化必须重新生成该块。
- BR-SUMMARY-06：Reduce 每次最多合并四份摘要并逐层归并；缓存只用于 Map，失败的 Reduce 不产生当前总结。
- BR-SUMMARY-07：总结进度只记录数值和阶段，不记录转写正文或模型输出。
- BR-QUALITY-01：模型候选必须使用同一音频区间、语言、beam/VAD 参数和计算类型比较；改变预处理时单独成组。
- BR-QUALITY-02：无人工参考文本时，平均 log probability、重复率等只称代理指标，不声明为准确率。
- BR-QUALITY-03：4GB GPU 出现 OOM 时必须记录失败并释放模型，不得静默切换 CPU 后把结果计为 GPU 基准。
- BR-PATH-02：预览、导出和音频接口只接收任务 UUID；音频必须位于受控 uploads 根目录，导出目标必须位于配置 Vault 的固定相对子目录。
- BR-EXPORT-01：预览与写入使用同一确定性渲染器；临时文件与目标同目录，`fsync` 后以原子替换完成写入。
- BR-EXPORT-02：目标存在时默认返回 `EXPORT_TARGET_EXISTS`；只有请求 `overwrite=true` 才能覆盖。
- BR-CORRECTION-01：`machine_text` 首次由 ASR 写入且 API 不可修改；`text` 是总结和导出的当前正文。
- BR-CORRECTION-02：正文实际变化时 Job `transcript_revision` 在同一事务内加一；相同正文是无副作用操作。
- BR-CORRECTION-03：修改请求的 expected revision 必须等于当前 revision；总结 queued/processing 时禁止修改。
- BR-SUMMARY-08：Summary 保存输入 source revision；完成事务发现正文版本变化时不得替换旧总结。
- BR-EVAL-01：参考真值必须来自独立的“已听并确认”动作，不得从 corrected 状态推断。
- BR-EVAL-02：正文实际变化时必须在同一事务清除该段 `reference_verified_at`；标记本身不增加正文 revision。
- BR-EVAL-03：CER 两侧均使用 NFKC、小写、去空白和 Unicode 标点；保留数字、汉字及拉丁字母。
- BR-EVAL-04：按片段分别对齐后累计 S/D/I/H；CER 为 `(S+D+I)/(S+D+H)`，参考字符为零时返回 null。
- BR-EVAL-05：批量确认必须提交字面值 `confirmed=true` 与当前 revision；只标记 `text != machine_text AND reference_verified_at IS NULL`。
- BR-EVAL-06：批量确认不修改正文、revision 或已有参考，重复请求幂等；false、旧 revision 和非完成任务无数据效果。

## 验收标准

- AC-UPLOAD-01：Given 合法中文 MP3，When 上传，Then 202 返回任务且文件位于该任务目录。
- AC-UPLOAD-02：Given 非白名单或空文件，When 上传，Then 400/413 且不创建可执行任务。
- AC-PATH-01：Given 构造的本机路径，When 调用公开 API，Then API 无字段可请求读取该路径。
- AC-JOB-01：Given 两个 queued 任务，When worker 运行，Then 不同时进入 transcribing。
- AC-PROGRESS-01：Given 任务处理，When 订阅 SSE，Then 收到当前状态并最终收到终态。
- AC-TRANSCRIPT-01：Given 成功任务，When 获取详情，Then segments 按 start 排序且 `0 <= start <= end`。
- AC-FAIL-01：Given GPU 或模型失败，When 任务结束，Then 状态 failed、错误可读、已有上传仍保留。
- AC-SPEAKER-01：Given 已完成任务与两人分离结果，When 查看详情，Then 重叠时长最大的标签出现在分段上。
- AC-SPEAKER-02：Given 任务中存在 `SPEAKER_00`，When 重命名为“Charles”，Then 详情立即返回该显示名，原始标签不变。
- AC-SPEAKER-03：Given 模型未安装，When 请求分离，Then 任务原转写保留且返回可诊断错误。
- AC-SUMMARY-01：Given 一小时以上的已完成转写，When 选 conversation 生成，Then 返回标题、总览、重点及合法时间戳引用。
- AC-SUMMARY-02：Given 模型返回不存在片段 ID，When 校验，Then 该条目被拒绝且不产生伪时间戳。
- AC-SUMMARY-03：Given Ollama 未启动/模型缺失/超时，When 生成，Then 状态 failed、转写与旧总结保留、错误可重试。
- AC-SUMMARY-04：Given 已持久化前 N 个输入未变化的 Map 块，When 失败后重试，Then 前 N 块不调用模型并从后续块继续。
- AC-SUMMARY-05：Given 长总结正在执行，When 查询任务，Then 返回单调递增的 `summaryProgress` 和不含正文的 `summaryMessage`。
- AC-QUALITY-01：Given 固定音频区间，When 运行基准，Then 输出含模型、参数、耗时、实时倍率、片段数和代理指标的机器可读记录。
- AC-QUALITY-02：Given 至少三个候选模型，When 完成比较，Then 选择文档同时说明主观抽查、性能、显存和失败，而非只看单一分数。
- AC-QUALITY-03：Given 用户选择质量档，When 创建并完成任务，Then 详情返回质量档和实际模型，且重启后保持一致。
- AC-EXPORT-01：Given 已完成任务，When 预览并写入，Then 响应 Markdown 与目标文件逐字节一致且 YAML 安全。
- AC-EXPORT-02：Given 路径字段或越界配置，When 请求导出，Then 请求被拒绝且 Vault 外无写入。
- AC-EXPORT-03：Given 同名笔记，When 未确认/已确认覆盖，Then 分别返回 409/完成原子覆盖，且无临时文件残留。
- AC-EXPORT-04：Given 已完成任务，When 点击时间戳，Then 浏览器音频定位到对应秒数；Markdown 回链包含任务 UUID 和秒数。
- AC-CORRECTION-01：Given 完成片段，When 保存人工文本，Then 原稿不变、正文更新、修订号加一且重读保持。
- AC-CORRECTION-02：Given 已校对片段，When 恢复原稿，Then corrected/editedAt 清空且修订号再加一；重复相同文本不加版本。
- AC-CORRECTION-03：Given 两个相同旧版本请求或跨任务片段，When 修改，Then 后到请求返回 409或404且不覆盖。
- AC-CORRECTION-04：Given 已有总结，When 正文修改，Then summaryStale 为真且导出提示重生成；新总结引用当前 revision。
- AC-EVAL-01：Given 完成片段，When 标记/取消参考，Then 状态持久且操作幂等，正文 revision 不变。
- AC-EVAL-02：Given 已确认片段，When 正文变化，Then 参考标记自动清除；旧版本和跨任务请求被拒绝。
- AC-EVAL-03：Given 固定中英混合与标点样例，When 评估，Then 归一化和 S/D/I/H/CER 与已知值一致。
- AC-EVAL-04：Given 已确认时长不足/达到 600 秒，When 查看评估，Then 分别显示 insufficient/ready 与明确决策提示。
- AC-EVAL-05：Given 已校对未确认片段，When 明确批量确认，Then 仅这些片段加入参考、revision 不变，重复操作新增为零。
- AC-EVAL-06：Given confirmed=false 或旧 revision，When 请求批量确认，Then 返回 422/409 且不产生新标记。
- AC-REGENERATE-01：Given revision 214 校对稿，When 重新总结与覆盖导出，Then sourceRevision=214、stale=false、文件与预览哈希一致。

## 非功能要求

- 上传建任务在保存完成后 1 秒内响应，不等待转写。
- 本地接口默认仅绑定 loopback；CORS 只允许配置的前端源。
- 空态、加载态、失败态和重连状态可见；表单可用键盘操作并有明确 label。
