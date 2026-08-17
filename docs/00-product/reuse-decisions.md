# Gate 0：复用决策

## 结论

复用成熟推理与 UI 基础设施，自建任务编排、隐私边界、校对体验和 Obsidian 输出。

| 候选 | License | 维护状态 | 适配与风险 | 决策 |
|---|---|---|---|---|
| faster-whisper | MIT | 活跃、生态成熟 | 高效转写并内置 Silero VAD，无说话人分离 | SLICE-01 直接采用 |
| WhisperX | BSD-2-Clause | 活跃、广泛使用 | 3.7.6 限制 pyannote `<4`，与 community-1 本地管线冲突 | 不纳入当前运行依赖，词级对齐时再评估 |
| pyannote.audio | MIT（模型条款另计） | 活跃 | 模型需 Hugging Face 授权；遥测需明确配置 | 后续可选切片 |
| whisper.cpp | MIT | 活跃 | CPU/桌面嵌入优秀，Python 多人流水线适配成本较高 | 保留为 CPU 后端候选 |
| Obsidian Whisper 插件 | MIT | 持续发布 | 偏云 API，任务与校对流程不满足目标 | 借鉴交互，不直接派生 |
| ownscribe | MIT | 较新、偏 macOS | 流程接近，平台和产品边界不同 | 借鉴模板与恢复设计 |
| WeSpeaker | Apache-2.0（预训练模型条款跟随数据集） | 持续维护，提供中文说话人嵌入 | 无 gated token，但端到端分离编排和本项目适配成本高 | SLICE-02 备选 |
| Ollama | MIT | 活跃，本机 API 稳定 | 已安装；支持 JSON Schema，但需后端仍做语义校验 | SLICE-03 本地生成运行时 |
| faster-whisper 内置 Silero VAD | MIT | 上游持续维护，现有依赖已集成 | 对长静音保守过滤；无需新增运行时 | SLICE-04 基准固定开启 |
| DeepFilterNet | MIT/Apache-2.0 双许可 | 活跃，适合全频段语音增强 | 会改变声学输入，需与模型变量分开评估 | 暂不引入，人工基准后再决定 |
| WhisperX | BSD-2-Clause | 活跃，支持词级对齐 | 当前 torch/pyannote 依赖冲突且 4GB 适配成本高 | 暂缓；优先使用 faster-whisper 原生词时间戳做后续实验 |
| llama.cpp server | MIT | 活跃，运行时轻量 | 支持 JSON Schema，但本机未部署，与 Ollama 能力重叠 | 保留为替代后端 |
| Qwen3 1.7B / 4B | Apache-2.0 | 官方系列活跃，中文能力良好 | 4B 在 4 GiB GPU 上即使 8K 上下文仍需 28% CPU 卸载；小模型可能遗漏/幻觉 | 1.7B 作本机默认，4B 作质量优先选项；都受确定性引用校验约束 |
| Obsidian URI | Obsidian 官方协议 | 官方持续维护 | 只负责打开已存在笔记；Linux 需注册桌面协议 | SLICE-05 用于导出后打开，不承担写入 |
| Obsidian Local REST API | MIT | 活跃、持续发布 | 功能完整且有 API Key/TLS；同机固定目录写入无需额外插件、端口和密钥 | 当前不引入；跨机或精细编辑时再评估 |
| 同机原子文件替换 | Python 标准库 | 无外部依赖 | 必须由后端固定根目录、校验解析路径并处理覆盖冲突 | SLICE-05 采用 |
| Buzz transcript editor | MIT | 活跃，2026 仍持续发布 | 具备分段编辑、回放和多格式导出；Qt 桌面架构不适配 Vue/FastAPI | 借鉴播放器邻接编辑，不引入代码 |
| Subtitle Edit | MIT | 成熟活跃、跨平台 | 波形与字幕编辑能力完整，但功能与依赖远超当前校对需求 | 借鉴“选段—回听—编辑”流程，暂缓波形/时间轴 |
| 浏览器富文本/协同编辑器 | 多种 | 生态成熟 | 引入文档模型、HTML 清洗和协同状态，和纯文本分段不匹配 | 不引入；使用原生 textarea 与后端乐观版本控制 |
| JiWER | Apache-2.0 | 活跃，4.x 支持 CER、对齐与空参考定义 | 依赖 RapidFuzz；成熟实现可避免自写编辑距离错误，归一化仍需项目固定 | SLICE-07 直接采用，逐段累计字符统计 |
| Hugging Face Evaluate CER | Apache-2.0 | 官方维护 | 内部仍依赖 JiWER，且引入 datasets/evaluate 对本地 API 过重 | 只参考指标定义，不引入运行时 |

不复用完整应用，原因是本项目要学习并控制前后端契约、GPU 调度、隐私模式和多场景笔记规则。所有模型权重在启用前单独记录来源、版本、条款与哈希。

SLICE-02 采用 `pyannote.audio community-1`：MIT 代码、端到端分离成熟、可指定两位说话人，且首次获取后可完全离线运行。代价是用户必须先在 Hugging Face 接受模型条款并使用只读 token 下载；运行时强制 `PYANNOTE_METRICS_ENABLED=0`，token 不入库、日志或前端。
