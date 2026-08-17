# SLICE-08 批量确认校对稿与正式重生成

状态：Done

## 追踪

- 需求：VTN-EVAL-04、VTN-REGENERATE-01
- 规则：BR-EVAL-05/06、BR-SUMMARY-08、BR-EXPORT-01/02
- 验收：AC-EVAL-05/06、AC-REGENERATE-01

## 范围

1. 对用户已经明确声明“这些人工修改均已对照原音”的任务，提供一次显式批量确认，将所有 `text != machine_text` 的片段加入参考集。
2. 请求必须携带 `confirmed=true` 与当前 `expectedRevision`；后端不从 corrected 状态静默推断授权。
3. 操作在一个事务中完成、幂等、不增加正文 revision，不取消已有的未修改参考片段。
4. Vue 仅在存在“已校对但未确认”片段时展示按钮，并在执行前说明影响范围、要求浏览器确认。
5. 对正式午餐任务执行批量确认，重新计算 CER，记录覆盖与 S/D/I/H。
6. 用 revision 214 的校对稿重新生成总结；成功后 source revision 必须等于正文 revision、stale=false。
7. 预览并显式覆盖 Obsidian 正式笔记，校验写入结果不再含过期提示。

## 不包含

- 批量确认未经用户明确声明已核对的任务。
- 自动修改正文、批量恢复原稿或取消已有参考。
- 在新 CER 结果出来前预设降噪/模型结论。

## 接口契约

- `POST /api/v1/jobs/{job_id}/references/confirm-corrections`
- 请求：`{"confirmed":true,"expectedRevision":214}`；`confirmed=false` 或缺少字段为 422。
- 返回：完整 Job、`newlyVerified`、`correctedSegments`。
- 旧 revision 返回 `409 TRANSCRIPT_REVISION_CONFLICT`；非完成任务返回 409；无修改时成功且计数为 0。

## 验收

- AC-EVAL-05：批量确认只标记 corrected 且尚未确认的片段，不改正文、revision 或已有参考；重复调用 newlyVerified=0。
- AC-EVAL-06：旧 revision、跨任务或未明确 confirmed=true 均不产生标记。
- AC-REGENERATE-01：正式任务批量确认后 CER ready；新总结 revision 一致；Markdown 含校对正文和新总结且原子覆盖成功。

## 验证

```bash
cd apps/api && .venv/bin/pytest
cd apps/web && npm run test && npm run build
```

## 风险与回滚

- 批量确认改变参考集统计但不改正文；如用户发现某段未认真核对，可逐段取消参考标记。
- 新总结替换旧总结；Map 缓存按校对正文哈希隔离，生成失败会保留旧总结。
- Obsidian 覆盖需要显式 `overwrite=true`；写入使用已有原子替换和无临时残留保证。

## 验证证据

- 后端 37 项测试通过；前端 2 项测试与 Vue 生产构建通过。
- 正式任务新增确认 205 段，总参考 526 段、1,427.11 秒、4,755 字；CER 13.44%，S/D/I 为 427/145/67。
- 分区 CER：0–25 分钟 15.71%，25–50 分钟 11.15%，50 分钟后 11.55%。
- 校对稿总结完成：transcript revision 与 source revision 均为 214，stale=false。
- 正式 Obsidian 笔记已显式覆盖；预览与文件 SHA-256 一致，无 stale 提示或 `.tmp` 残留。
