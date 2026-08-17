# voice-to-notes 软件开发需求规格说明书 V1.0.0

> 版本：V1.0.0 ｜ 日期：2026-08-13 ｜ 作者：clamez

## 1. 项目概述

### 1.1 项目背景
语音录音信息密度低、重听成本高，个人录音（对话、课程、讲座、会议）难以检索与整理。本项目将用户上传的 mp3 录音自动转写为**带时间戳、区分说话人**的文本，并按**场景**生成总结 markdown，把时间型录音变成可搜索、可阅读、可行动的文字。

### 1.2 项目目标
- 上传录音文件 → 自动转写为带时间戳文本，并区分说话人
- 按场景（对话/讲课/知识讲座/会议）生成对应格式的总结 md
- 支持在页面查看转写与摘要，并下载摘要 md 文件

### 1.3 系统范围
- 前端门户：Vue3 + TypeScript + Vite + Pinia + Vue Router + Axios
- 后端服务：Spring Boot 3.5.x + MyBatis-Plus + MySQL + JWT + Swagger
- 语音识别：独立 Python FastAPI 微服务（whisperX：faster-whisper large-v3 + pyannote 说话人分离）
- 三方集成：DeepSeek LLM API（OpenAI 兼容 `/chat/completions`）

### 1.4 读者对象
| 读者 | 关注内容 |
| ---- | -------- |
| 开发人员 | 功能需求、接口规范、业务规则 |
| 测试人员 | 功能需求、测试需求 |

## 2. 系统架构

### 2.1 整体架构概述
前后端分离。Vue3 前端（:5173）→ Spring Boot 后端（:8080，负责 JWT 鉴权、文件存储、任务状态机、场景摘要）→ 下游 Python ASR 微服务（:5000，转写 + 说话人区分）与 DeepSeek API（摘要生成）。转写为耗时任务，采用**异步 + 前端轮询**模式。

### 2.2 技术栈
| 层级 | 技术选型 | 版本 |
| ---- | -------- | ---- |
| 前端框架 | Vue3 + TypeScript + Vite | 3.x / 5.x |
| 前端状态 | Pinia + Vue Router | 2.x / 4.x |
| HTTP | Axios | 1.x |
| 后端框架 | Spring Boot | 3.5.x |
| ORM | MyBatis-Plus | 3.5.x |
| 数据库 | MySQL | 8.x |
| 鉴权 | JWT (jjwt) | 0.12.x |
| API 文档 | springdoc-openapi | 2.x |
| ASR | whisperX（faster-whisper large-v3 + pyannote） | - |
| LLM | DeepSeek API | - |

### 2.3 项目结构
- Controller 层：REST 接口入口，Swagger 注解
- Service 层：业务逻辑 + `@Async` 任务编排
- Mapper 层：MyBatis-Plus 数据访问
- Entity 层：ORM 实体

### 2.4 数据库设计
| 表名 | 用途 | 关键字段 |
| ---- | ---- | -------- |
| user | 用户 | id, username, password, created_at |
| recording | 录音与任务状态 | id, user_id, file_name, file_path, scenario, status, error_msg, created_at |
| transcription | 转写结果 | id, recording_id, language, speaker_count, segments_json, created_at |
| summary | 摘要结果 | id, recording_id, content_md, created_at |
| llm_call_log | LLM 调用日志 | id, recording_id, scenario, prompt, response, status, cost_ms, created_at |

### 2.5 模拟数据说明
- 开发阶段内置 1~2 段短测试录音（含双人对话片段），用于验证转写与摘要流程
- 内置演示账号 `admin / admin123`

## 3. 功能需求

### 3.1 用户与鉴权
用户模块负责注册、登录与访问控制。

#### 3.1.1 功能需求列表
| 功能编号 | 功能名称 | 功能描述 | 优先级 |
| FR-USER-001 | 用户注册 | 用户名 3-50 字符唯一，密码 6-20 字符，BCrypt 加密存储 | 高 |
| FR-USER-002 | 用户登录 | 校验用户名密码，签发 JWT | 高 |
| FR-USER-003 | JWT 鉴权 | 除注册/登录外所有接口经拦截器校验 `Authorization: Bearer <token>` | 高 |
| FR-USER-004 | 演示账号 | 内置 admin/admin123 | 中 |

### 3.2 录音上传与转写任务
用户上传录音并选择场景，系统异步完成转写与摘要。

#### 3.2.1 功能需求列表
| 功能编号 | 功能名称 | 功能描述 | 优先级 |
| FR-REC-001 | 上传录音 | multipart 上传，扩展名白名单 mp3/m4a/wav/mp4，大小 ≤500MB | 高 |
| FR-REC-002 | 选择场景 | 枚举 conversation/lecture/talk/meeting，必选 | 高 |
| FR-REC-003 | 异步任务状态机 | PROCESSING→TRANSCRIBING→SUMMARIZING→DONE / FAILED | 高 |
| FR-REC-004 | 任务进度轮询 | GET 任务详情，前端 2~3s 轮询 | 高 |
| FR-REC-005 | 说话人区分 | ASR 服务返回 speaker 标签，按说话人着色展示 | 高 |
| FR-REC-006 | 时间戳转写 | 分段展示，时间格式 `HH:MM:SS` | 高 |
| FR-REC-007 | 录音历史列表 | 当前用户的历史录音与任务状态 | 中 |
| FR-REC-008 | 录音删除 | 删除录音及关联转写、摘要记录 | 低 |

#### 3.2.2 核心流程（转写任务状态机）
1. 校验：登录态（401）→ 文件扩展名白名单与大小（400/1012/1013）→ 场景合法性（400/1011）
2. 存储：文件保存到 `data/uploads/<userId>/<uuid>.<ext>`
3. 建任务：INSERT recording(status=PROCESSING)，返回 recordingId
4. 异步处理：`@Async` 线程 → 调 ASR `/transcribe` 得 segments → status=TRANSCRIBING → 写 transcription → status=SUMMARIZING → 调 DeepSeek 生成摘要 → 写 summary + llm_call_log → status=DONE
5. 异常兜底：任何步骤失败 → status=FAILED + error_msg（不阻塞其他任务）

### 3.3 场景摘要生成
根据场景选择对应 prompt 模板，调用 DeepSeek 生成总结 md。

#### 3.3.1 功能需求列表
| 功能编号 | 功能名称 | 功能描述 | 优先级 |
| FR-SUM-001 | 场景 prompt 模板 | conversation/lecture/talk/meeting 各自固定输出结构 | 高 |
| FR-SUM-002 | 超长切片 | 转写 >2000 字按片摘要后合并，每次调用记日志 | 高 |
| FR-SUM-003 | 摘要展示与下载 | markdown 预览 + 下载 .md 文件 | 高 |
| FR-SUM-004 | LLM 调用日志 | 记录 prompt/response/status/cost_ms | 中 |

#### 3.3.2 核心流程（摘要生成）
1. 读取 transcription.segments_json
2. 拼接纯文本：`[HH:MM:SS] 说话人X：文本`
3. 若文本长度 >2000 字：`N = ceil(len/2000)`，逐段独立调 DeepSeek，最后再调用一次合并 N 段摘要
4. 每次调用写 llm_call_log（scenario, prompt, response, status, cost_ms）
5. 写 summary(content_md)，任务置 DONE

#### 3.3.3 场景输出结构
| 场景 | 输出结构 |
| ---- | -------- |
| conversation | 带时间戳对话稿 + 总结提要（主题/结论/分歧点/行动承诺） |
| lecture | 带时间戳文本 + 讲课重点（章节要点/关键概念/名词解释） |
| talk | 带时间戳文本 + 分享重点（核心观点/金句/可实践建议） |
| meeting | 带时间戳转写 + 会议纪要（议题/决策/待办事项） |

### 3.4 ASR 微服务
独立的 Python FastAPI 服务，负责转写与说话人区分。

#### 3.4.1 功能需求列表
| 功能编号 | 功能名称 | 功能描述 | 优先级 |
| FR-ASR-001 | 模型加载 | 启动时加载 whisperX（large-v3 + pyannote diarization） | 高 |
| FR-ASR-002 | 转写接口 | POST /transcribe 接收文件路径，返回 segments[{start,end,text,speaker}]、language、duration | 高 |
| FR-ASR-003 | 并发控制 | 同一时间仅处理一个转写任务（CPU 单机，防止内存溢出） | 中 |

## 4. API 接口规范

### 4.1 基础信息
- Base URL（后端）：`http://localhost:8080`
- Swagger UI：`http://localhost:8080/doc.html`
- Python ASR 服务：`http://localhost:5000`
- 协议：HTTP/1.1，JSON，UTF-8

### 4.2 统一响应格式
| 参数名 | 类型 | 是否必须 | 备注 |
| ------ | ---- | -------- | ---- |
| code | int | 必须 | 200 成功，其余为错误码 |
| message | string | 必须 | 提示信息 |
| data | object | 非必须 | 响应数据 |
| timestamp | long | 必须 | 时间戳（毫秒） |

### 4.3 各模块接口
| 方法 | 路径 | 说明 |
| ---- | ---- | ---- |
| POST | /api/user/register | 注册 |
| POST | /api/user/login | 登录 |
| POST | /api/recordings | 上传录音 + 场景，创建任务 |
| GET | /api/recordings | 历史列表 |
| GET | /api/recordings/{id} | 任务详情 / 转写 / 摘要结果 |
| DELETE | /api/recordings/{id} | 删除录音 |
| GET | /api/recordings/{id}/summary/download | 下载摘要 md |

> 每个接口的请求/响应参数与样例详见《接口文档》`docs/api-docs.md`。

## 5. 错误码规范
| 错误码 | 错误名称 | 说明 | 触发场景 |
| ------ | -------- | ---- | -------- |
| 200 | SUCCESS | 成功 | 所有正常请求 |
| 400 | BAD_REQUEST | 参数校验失败 | @Valid 校验不通过 |
| 401 | UNAUTHORIZED | 未授权 | 未携带或 JWT 失效 |
| 404 | NOT_FOUND | 资源不存在 | 查询不存在的资源 |
| 500 | INTERNAL_ERROR | 系统内部错误 | 未知异常兜底 |
| 1001 | USER_NOT_FOUND | 用户不存在 | 登录用户不存在 |
| 1002 | USERNAME_EXISTS | 用户名已存在 | 注册用户名重复 |
| 1003 | PASSWORD_WRONG | 密码错误 | 登录密码错误 |
| 1010 | RECORDING_NOT_FOUND | 录音不存在 | 任务不存在或不属于当前用户 |
| 1011 | SCENARIO_INVALID | 场景非法 | 场景不在枚举内 |
| 1012 | FILE_TYPE_NOT_SUPPORTED | 文件类型不支持 | 扩展名不在白名单 |
| 1013 | FILE_TOO_LARGE | 文件过大 | 超过 500MB |
| 1014 | ASR_FAILED | 转写失败 | ASR 服务异常或返回失败 |
| 1015 | LLM_FAILED | 摘要生成失败 | DeepSeek 调用异常 |

## 6. 业务规则
| 规则编号 | 规则名称 | 规则描述 |
| -------- | -------- | -------- |
| BR-001 | 数据隔离 | 所有录音/转写/摘要查询必须关联当前 userId，严禁跨用户访问 |
| BR-002 | 密码存储 | 密码一律 BCrypt 加盐哈希，禁止明文 |
| BR-003 | 场景枚举 | 场景固定为 conversation/lecture/talk/meeting 四值 |
| BR-004 | 摘要切片上限 | 单次 LLM 调用输入 ≤2000 字，超长切片合并 |
| BR-005 | 调用日志 | 每次 DeepSeek 调用必须写 llm_call_log，禁止静默失败 |
| BR-006 | 文件白名单 | 上传扩展名仅 mp3/m4a/wav/mp4 |
| BR-007 | 文件大小上限 | 单个文件 ≤500MB |
| BR-008 | 模型可配置 | ASR 模型名与 DeepSeek 模型名均为配置项，可切换 |

## 7. 非功能性需求
- 性能：上传/建任务接口响应 <1s；转写异步执行，不阻塞；轮询接口 <200ms
- 可用性：任务失败置 FAILED 并返回错误信息，不影响其他任务；ASR 服务不可用时任务明确失败并提示
- 可维护性：分层架构、统一响应 `Result<T>`、全局异常处理
- 安全性：JWT 鉴权、密码 BCrypt；DeepSeek API Key 与 HuggingFace Token 走环境变量，禁止进代码库；上传文件校验白名单
- 可扩展性：场景 prompt 模板与模型名可配置，新增场景只需新增模板

## 8. 部署与环境配置
### 8.1 环境依赖
| 依赖 | 版本 | 用途 |
| ---- | ---- | ---- |
| JDK | 25 | 后端运行 |
| Node.js | 24 | 前端构建运行 |
| Python | 3.12 | ASR 服务（3.14 无 torch 预编译包，须用 3.12） |
| MySQL | 8.x | 数据库 |
| ffmpeg | 8.x | 音频解码 |

### 8.2 部署步骤
1. 初始化数据库：执行 `docs/sql/schema.sql`
2. 配置密钥：环境变量 `DEEPSEEK_API_KEY`、`HF_TOKEN`
3. 启动 ASR：`cd asr && bash run.sh`（自动建 venv、装依赖、起服务）
4. 编译后端：`./mvnw clean package -DskipTests`
5. 启动后端：`java -jar target/voice-to-notes.jar`
6. 启动前端：`cd frontend && npm install && npm run dev`
7. 验证：访问 `http://localhost:8080/doc.html` 与前端页面

### 8.3 主要配置项
| 配置项 | 默认值 | 说明 |
| ------ | ------ | ---- |
| deepseek.api-key | （环境变量） | DeepSeek API Key |
| deepseek.base-url | https://api.deepseek.com | LLM 接口地址 |
| deepseek.model | deepseek-chat | 摘要模型名，可配置 |
| deepseek.timeout | 120s | LLM 调用超时 |
| asr.base-url | http://localhost:5000 | ASR 服务地址 |
| upload.max-size | 500MB | 上传大小上限 |
| storage.dir | ./data/uploads | 录音存储目录 |
| hf.token | （环境变量） | pyannote 说话人模型 token |

## 9. 测试需求
### 9.1 单元测试
| 测试对象 | 覆盖范围 |
| -------- | -------- |
| 场景模板选择 | 4 个场景映射到正确 prompt |
| 摘要切片 | 超长转写分片数与合并逻辑 |
| 统一响应 | Result<T> 结构正确性 |
| JWT 工具 | 生成/校验/过期 |

### 9.2 关键集成测试场景
- 注册 → 登录 → 上传对话 mp3 → 轮询至 DONE → 转写含说话人 + 时间戳 + 对话总结 → 下载 md
- 切换 4 种场景，分别验证输出结构符合约定
- 非法文件类型 / 超大小文件 → 400
- 未登录访问受保护接口 → 401
- 跨用户访问他人录音 → 1010
- ASR 服务不可用 → 任务 FAILED，错误信息可读

### 9.3 接口测试
- Swagger UI 在线调试
- 端到端冒烟脚本（见交付阶段）

## 10. 文档变更记录
| 版本 | 日期 | 变更说明 | 作者 |
| ---- | ---- | -------- | ---- |
| V1.0.0 | 2026-08-13 | 初始版本 | clamez |