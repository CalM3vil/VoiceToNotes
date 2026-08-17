# voice-to-notes

本地优先的中文录音转写与 Obsidian 笔记工具。当前可完成上传、GPU 转写、两人说话人分离、逐段人工校对、人工参考集与中文 CER、本地分层总结、原音回听、Markdown 预览和受控 Obsidian 导出。

## 当前范围

- Vue 3 + TypeScript 前端
- FastAPI + SQLite 后端
- faster-whisper 本地转写（WhisperX 对齐留到后续切片）
- 上传时可选快速档（`small`）或高质量档（`large-v3-turbo`，默认）
- 单任务 GPU worker
- SSE 任务进度
- 默认只监听 `127.0.0.1`

两人说话人分离、本地分层总结、四类场景模板和时间戳引用已通过 74:59 中文午餐对话的真实长录音验收。高质量转写档在噪声片段中能正确识别 `AI应用 / Agent`，9 分钟基准约 25 秒、峰值约 2.31GB。总结需本地 Ollama/Qwen3；默认 `qwen3:1.7b` 适配 4GB 显存。

长总结逐块保存进度，失败后可从输入未变化的已完成块继续；前端显示当前分块/归并阶段。最终总结只有完整校验成功后才会替换旧结果。

完成任务后可在前端预览/复制 Markdown，并写入配置的 Vault 固定子目录。同名笔记默认不覆盖；确认后以原子替换写入。网页与笔记中的时间戳都可回到本地原音相应位置。

每个片段保留不可变的机器原稿和最新人工正文。正文修改后旧总结会标记为过期，重新生成总结后才恢复为当前提要；预览和导出始终使用最新人工正文。

回听并确认准确的片段可加入人工参考集。评估面板使用 JiWER 计算去空白/标点后的中文 CER，并显示替换、删除、插入及 10 分钟覆盖目标；不足 10 分钟的结果只作试算。

如果先集中完成校对、尚未逐段重新确认，可使用评估面板的“确认已校对片段”按钮；该操作要求二次确认，只纳入正文确实发生变化的片段，并可重复安全执行。

## 目录

```text
apps/api/       FastAPI 应用、worker 与测试
apps/web/       Vue 3 前端
asr/            旧 ASR 原型，迁移完成前保留作参考
docs/           当前产品、需求、设计、测试与运维事实
var/            本地运行数据，不进入版本控制
```

## 开发启动

后端：

```bash
cd apps/api
python3.12 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/uvicorn voice_to_notes.main:app --app-dir src --host 127.0.0.1 --port 8000
```

前端：

```bash
cd apps/web
npm install
npm run dev
```

验证：

```bash
cd apps/api && .venv/bin/pytest
cd apps/web && npm run test && npm run build
```

详细配置与 GPU 验证见 [部署文档](docs/05-operations/deployment.md)。

推荐在前端使用“生成 Markdown 预览”和“写入 Obsidian”。默认目标为 `~/0_Workspace/2_Notes/1_Resources/语音转写/`，API 不接受任意路径。

保留的开发者 CLI：

```bash
cd apps/api
.venv/bin/python scripts/export_job.py <job-id> <output.md> \
  --database ../../../var/voice-to-notes.sqlite3
```

任务已有本地总结时，导出器会自动写入标题、总览、重点、待办和回听链接。CLI 仅用于开发与迁移，正常使用走受控 API。
