# AGENTS.md — voice-to-notes 项目纪律

## 产品边界

- 单用户、本地优先的录音转写与知识整理工具。
- 前端为 Vue 3 + TypeScript，后端为 FastAPI，任务元数据使用 SQLite。
- 默认仅监听 `127.0.0.1`。未经用户显式选择，不向云端发送音频或转写。
- 项目运行数据位于 `var/`，最终笔记写入配置允许的 Obsidian Vault 子目录。

## 工作顺序

1. 非平凡改动先更新 `docs/03-plans/current-sprint.md`，确认需求、规则、契约和验收标准。
2. 一次实现一条纵向切片；状态按 `Draft -> Ready -> Doing -> Verify -> Done` 推进。
3. 模型只负责识别和内容生成；路径约束、状态机、幂等、删除和权限由确定性代码执行。
4. API 以 OpenAPI 为契约来源，前端类型不得凭实现猜测。
5. 密钥只放 `.env` 或系统密钥存储，不写入代码、日志、数据库或前端。

## 技术纪律

- Python 3.12；FastAPI、Pydantic；SQLite 使用标准库，事务边界必须明确。
- Vue 3 组合式 API 与 `<script setup lang="ts">`；Pinia 管理跨页面状态。
- GPU 任务单并发。4 GiB 显存高质量档使用 `large-v3-turbo`、快速档使用 `small`，OOM 必须返回可诊断错误而非静默降级结果。
- 上传内容用文件头和解码结果校验，不能只信扩展名或浏览器 MIME。
- 后端只能读取自己生成的任务文件，禁止 API 接受任意本机绝对路径。
- 日志记录任务 ID、阶段、耗时和错误分类，不记录完整转写、密钥或原始音频内容。

## 完成与提交

1. 清理 debug 输出、临时脚本、mock、假数据和无引用验证代码。
2. 运行后端单元/集成测试、前端单元测试和必要 E2E。
3. 同步 README、接口、业务规则、测试与运维文档。
4. 查看 `git status` 和 `git diff`；只在用户明确要求时 commit。
