# 本地部署与配置

## 已验证基线

- Ubuntu 26.04 LTS，内核 7.0.0-29
- RTX 3050 Laptop GPU 4 GiB
- NVIDIA 595.84 open kernel driver
- Python 3.12、Node.js 24、FFmpeg 8
- PyTorch 2.8.0 + CUDA 12.8

## GPU 验证

```bash
nvidia-smi
python -c 'import torch; print(torch.cuda.is_available(), torch.cuda.get_device_name(0))'
```

本机使用 PRIME on-demand。Ubuntu runtime-PM 可能移除设备节点；已安装 `nvidia-modprobe` 供普通 CUDA 程序按需创建节点。若普通终端仍无法自动唤醒，再评估切换 `prime-select nvidia`，其代价是耗电与发热增加。

## 配置

后端读取：`VTN_DATA_DIR`、`VTN_MODEL`、`VTN_FAST_MODEL`、`VTN_DEVICE`、`VTN_COMPUTE_TYPE`、`VTN_BATCH_SIZE`、`VTN_MODEL_CACHE_ONLY`、`VTN_DIARIZATION_MODEL_PATH`、`VTN_OLLAMA_URL`、`VTN_SUMMARY_MODEL`、`VTN_SUMMARY_TIMEOUT_SECONDS`、`VTN_ALLOWED_ORIGINS`、`VTN_WEB_URL`、`VTN_OBSIDIAN_VAULT`、`VTN_OBSIDIAN_EXPORT_DIR`。

网络不可用但模型已经缓存时设置 `VTN_MODEL_CACHE_ONLY=true`，防止启动阶段进行远程版本检查。

默认值适配本机 4 GiB 显存：高质量档 `large-v3-turbo`、快速档 `small`、`cuda / float16 / batch_size=4`。三组 3 分钟中文噪声区间实测峰值约 2.31 GiB 与 0.83 GiB；`medium` 更慢且人工抽查不优于 turbo，未选为默认。

离线运行前先缓存两个模型，并配置 `VTN_MODEL_CACHE_ONLY=true`：

```bash
hf download Systran/faster-whisper-small
hf download mobiuslabsgmbh/faster-whisper-large-v3-turbo
```

## 说话人模型

1. 在 Hugging Face 接受 `pyannote/speaker-diarization-community-1` 条款，创建只读 token。
2. 将模型克隆到项目外的本机模型目录。token 只用于首次下载，不写入项目、SQLite 或日志。
3. 在 `.env` 将 `VTN_DIARIZATION_MODEL_PATH` 设为该本地目录。服务启动后仅从本地读取，并设置 `PYANNOTE_METRICS_ENABLED=0`。

未配置目录时，转写仍可用；说话人分离返回 `DIARIZATION_MODEL_UNAVAILABLE`。

## 本地总结

Ollama 必须仅在本机可访问，并先安装配置模型：

```bash
ollama pull qwen3:1.7b
ollama list
```

`VTN_OLLAMA_URL` 只接受 `127.0.0.1`、`localhost` 或 `::1` 的 HTTP URL。服务不给模型配置工具，也不允许将转写发往局域网/云端 Ollama。模型未就绪时，总结 API 返回 `LOCAL_SUMMARIZER_UNAVAILABLE`，转写和分离仍可用。

4 GiB GPU 默认使用 `qwen3:1.7b`。`qwen3:4b` 可用于质量对比，但 8K 上下文实测仍有约 28% CPU 卸载，长录音耗时明显增加。

单次 Ollama 请求默认超时 180 秒，连接错误与 502/503/504 最多重试两次。长录音每个 Map 块成功后写入 SQLite；同任务、模板、模型、提示版本和输入哈希一致时，失败重试会复用已完成块。Reduce 每次最多归并四份摘要，避免单次上下文过大。

## Obsidian 导出与回链

默认 Vault 为 `~/0_Workspace/2_Notes`，固定导出子目录为 `1_Resources/语音转写`。`VTN_OBSIDIAN_EXPORT_DIR` 必须是无 `..` 的相对路径；Web 回链 `VTN_WEB_URL` 必须使用 loopback 主机。前端不能覆盖这些值。

导出不要求 Obsidian 正在运行。导出后“在 Obsidian 打开”依赖 Linux 已注册 `obsidian://` 桌面协议；协议不可用只影响打开动作，不影响文件落盘。
