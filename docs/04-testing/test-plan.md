# 测试计划

- 单元：状态迁移、文件名清理、时间戳不变量、配置。
- API 集成：合法上传、非法类型、404、重试冲突、SSE 终态。
- Worker：用注入的 fake transcriber 验证单并发、成功持久化和失败恢复。
- 前端：时间格式、上传状态、SSE 消息映射。
- 导出：YAML 转义、回链、固定目录、额外路径字段拒绝、覆盖冲突、原子替换和临时文件清理。
- 回听：音频只能由任务 UUID 获取；前端生产构建检查 audio 与时间戳交互类型。
- 校对：原稿保留、修改/恢复、相同文本幂等、revision 冲突、跨任务片段、总结锁与总结失效。
- 参考集/CER：显式标记与取消、幂等、编辑自动失效、NFKC 中英归一化、已知 S/D/I/H、空参考和 600 秒边界。
- 批量确认：confirmed=true 约束、corrected-only 范围、保留已有参考、旧 revision、重复调用和返回计数。
- E2E：用短小且获授权的中文录音验证上传到转写展示。

自动测试不得下载模型或调用云服务。真实 GPU 测试单独标记，入口条件为 `torch.cuda.is_available()`。

SLICE-05 真实 E2E 使用已完成 74:59 任务：预览 163,290 UTF-8 字节；首次创建、默认同名覆盖返回 409、显式覆盖成功；预览与最终文件 SHA-256 均为 `807ecd66c88f16a6e1fe4f9663a000603e0485c38d2ff4ae41e9f1df1da958b8`，无 `.tmp` 残留。

SLICE-06 真实 E2E 使用上述任务的 SQLite 在线备份，不改正式数据库：首段修改后 revision 0→1、corrected/stale 均为真，Markdown 同时包含修订稿与过期提示；恢复后 revision 2、corrected=false、正文等于机器原稿。

SLICE-07 真实 E2E 使用长任务在线备份：确认首段后 revision 仍为 0，评估为 1 段、2.0 秒、9 字、CER 0、insufficient；修改后 reference 标记自动清除，评估回到 0 段且 CER null。副本随后删除。

SLICE-08 正式验收经用户明确授权：新增确认 205 段，总参考 526 段/1,427.11 秒/4,755 字，CER 13.44%；重新总结完成且 transcript/source revision 均为 214；Obsidian 预览与覆盖文件 SHA-256 均为 `7e2f9046dbbf027333e746742738cd5a11592ecb3336c75723e0db8830310470`。
