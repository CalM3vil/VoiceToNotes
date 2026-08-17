#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"

# 读取本地密钥配置（.env 不入库）
if [ -f .env ]; then
  set -a
  # shellcheck disable=SC1091
  source .env
  set +a
fi

PYTHON="${PYTHON:-python3.12}"
VENV=".venv"

if [ ! -d "$VENV" ]; then
  echo ">> 创建虚拟环境: $PYTHON"
  "$PYTHON" -m venv "$VENV"
fi
# shellcheck disable=SC1091
source "$VENV/bin/activate"

echo ">> 安装依赖（首次较慢，约 5-10 分钟）"
pip install --upgrade pip -q
pip install -r requirements.txt -q

# 预下载模型：bash run.sh --download
if [ "${1:-}" = "--download" ]; then
  echo ">> 预下载模型（最耗时，耗时取决于网络）"
  python - <<'PY'
import os
import whisperx

model = os.getenv("ASR_MODEL", "large-v3")
device = os.getenv("ASR_DEVICE", "cpu")
compute_type = os.getenv("ASR_COMPUTE_TYPE", "int8")

print(f"下载 ASR 模型: {model} ...")
whisperx.load_model(model, device=device, compute_type=compute_type)
print("ASR 模型就绪")

token = os.getenv("HF_TOKEN", "")
if token:
    print("下载 pyannote 说话人分离模型 ...")
    whisperx.DiarizationPipeline(use_auth_token=token, device=device)
    print("pyannote 模型就绪")
else:
    print("未配置 HF_TOKEN，跳过说话人分离模型（说话人标签不可用）")
print("模型下载完成")
PY
  exit 0
fi

echo ">> 启动 ASR 服务: http://localhost:5000"
exec uvicorn main:app --host 0.0.0.0 --port 5000 "$@"
