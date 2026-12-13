#!/bin/bash
set -eu
cd "$(dirname "$0")"
export PATH="/opt/homebrew/bin:$PATH"
export ZIVORA_INFERENCE=codex-cli
if curl -fsS --max-time 2 http://127.0.0.1:18875/api/health 2>/dev/null | grep -qv 'codex-cli'; then
  echo "已有其他模型正在运行。请先停止原服务，以免中断任务。"
  exit 1
fi
codex login status || exit 1
exec ./Zivora.command
