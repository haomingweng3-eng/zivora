#!/usr/bin/env bash
# Optional desktop-only backend. Build the upstream helper locally, never install a global service.
set -euo pipefail
cd "$(dirname "$0")/.."
[[ $(uname -s) == Darwin ]] || { echo 'This optional helper requires macOS.' >&2; exit 1; }
revision=5cbf6b8d614020bb10f4c1343b0f26c61a40767f
native=packages/computer-use/cua-macos/native
dest="$PWD/.orca/cua/$revision"
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
repo=${1:-"$tmp/deepseek-harness"}
if [[ -z ${1:-} ]]; then
  git init -q "$repo"
  git -C "$repo" remote add origin https://github.com/deepseek-ai/deepseek-harness.git
  git -C "$repo" fetch --depth=1 --filter=blob:none origin "$revision"
  git -C "$repo" sparse-checkout set "$native"
  git -C "$repo" checkout --detach "$revision"
fi
# Export only the pinned Swift source and notices, including when reusing a checkout.
mkdir -p "$tmp/$native"
git -C "$repo" show "$revision:LICENSE" > "$tmp/LICENSE"
git -C "$repo" archive "$revision:$native" | tar -x -C "$tmp/$native"
build=(--package-path "$tmp/$native" --scratch-path "${ZIVORA_SWIFT_SCRATCH:-$tmp/build}" --configuration release)
swift build "${build[@]}" --product dsh-cua-native --jobs 3
bin=$(swift build "${build[@]}" --show-bin-path)
mkdir -p "$dest"
install -m 755 "$bin/dsh-cua-native" "$dest/dsh-cua-native"
install -m 644 "$tmp/LICENSE" "$tmp/$native/LICENSE.cua-driver" "$dest/"
echo "已安装到 ${dest}。重启桌面服务后可在对话里单独授权应用。此脚本不会申请系统权限。"
