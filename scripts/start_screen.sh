#!/usr/bin/env bash
# 启动「工作电脑实时画面」链路：VM 内 x11vnc+websockify，宿主 SSH 隧道。
# 可重复执行。链路见 docs/GROK_VNC_LIVE.md。
set -uo pipefail

VM="orca-workspace"
HOST_PORT="${SCREEN_HOST_PORT:-6081}"

# 1) VM 内：确保 x11vnc / websockify 在跑（脚本化，避免 SIGHUP 清理）
if ! limactl shell "$VM" -- bash -lc 'ss -ltn 2>/dev/null | grep -q ":6080"' 2>/dev/null; then
  echo "== 启动 VM 内 VNC"
  limactl shell "$VM" -- bash -lc 'bash ~/start-vnc.sh' 2>/dev/null || true
fi

# 2) 宿主：确保 SSH 隧道
if curl -s -o /dev/null --max-time 2 "http://127.0.0.1:${HOST_PORT}/"; then
  echo "   隧道已存在：127.0.0.1:${HOST_PORT}"
else
  echo "== 建立隧道 127.0.0.1:${HOST_PORT} → 127.0.0.1:6080"
  (ssh -N -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null \
      -F "$HOME/.lima/${VM}/ssh.config" \
      -L "${HOST_PORT}:127.0.0.1:6080" "lima-${VM}" >/tmp/orca-screen-tunnel.log 2>&1 &)
  sleep 3
fi

if curl -s -o /dev/null -w "%{http_code}" --max-time 3 "http://127.0.0.1:${HOST_PORT}/" | grep -q 405; then
  echo "   OK  ws://127.0.0.1:${HOST_PORT}"
  echo "   页面：http://127.0.0.1:18875/grok/screen.html?ws=ws://127.0.0.1:${HOST_PORT}"
else
  echo "   !! 连不上，检查 limactl list 与 ~/start-vnc.sh"
fi
