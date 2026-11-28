#!/bin/bash
# =============================================================================
# Velluma macOS 风格独立原型启动器（macOS / Linux）
# =============================================================================
# 只打开本地 prototype-macos.html，不启动后端、Vite 或 Electron，不访问网络。
#
# 用法：
#   ./scripts/prototype/start-macos.sh
#   ./scripts/prototype/start-macos.sh --view library --mode dark
#   ./scripts/prototype/start-macos.sh --view writing --reduce-motion
#   ./scripts/prototype/start-macos.sh --dry-run
#
# 选项：
#   --view <名称>       writing / library / world / style / review / binding / export
#   --mode <模式>       light / dark
#   --reduce-motion     启用减少动效
#   --dry-run           仅打印将打开的地址，不启动浏览器
#   -h, --help          显示帮助
# =============================================================================

set -euo pipefail

VIEW="writing"
MODE="light"
MOTION="standard"
DRY_RUN=0

usage() {
    awk 'NR>1 && /^#/ { sub(/^# ?/, ""); print; next } NR>1 { exit }' "${BASH_SOURCE[0]}"
}

while [[ $# -gt 0 ]]; do
    case "$1" in
        --view)
            [[ $# -ge 2 ]] || { echo "--view 缺少参数" >&2; exit 1; }
            VIEW="$2"; shift 2 ;;
        --view=*) VIEW="${1#*=}"; shift ;;
        --mode)
            [[ $# -ge 2 ]] || { echo "--mode 缺少参数" >&2; exit 1; }
            MODE="$2"; shift 2 ;;
        --mode=*) MODE="${1#*=}"; shift ;;
        --reduce-motion) MOTION="reduce"; shift ;;
        --dry-run) DRY_RUN=1; shift ;;
        -h|--help) usage; exit 0 ;;
        *) echo "未知参数: $1" >&2; usage; exit 1 ;;
    esac
done

case "$VIEW" in
    writing|library|world|style|review|binding|export) ;;
    *) echo "无效视图: $VIEW" >&2; exit 1 ;;
esac
case "$MODE" in
    light|dark) ;;
    *) echo "无效明暗模式: $MODE" >&2; exit 1 ;;
esac

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
PROTOTYPE="$PROJECT_ROOT/docs/design/velluma-one/prototype-macos.html"
[[ -f "$PROTOTYPE" ]] || { echo "找不到原型文件: $PROTOTYPE" >&2; exit 1; }

QUERY="view=$VIEW&mode=$MODE"
if [[ "$MOTION" == "reduce" ]]; then
    QUERY="$QUERY&motion=reduce"
fi

if [[ "$DRY_RUN" == "1" ]]; then
    printf 'Velluma macOS-style prototype\n  View:  %s\n  Mode:  %s\n  Motion: %s\n  File:  %s?%s\n' \
        "$VIEW" "$MODE" "$MOTION" "$PROTOTYPE" "$QUERY"
    echo "DryRun complete; no browser was opened."
    exit 0
fi

command -v python3 >/dev/null 2>&1 || {
    echo "需要 python3 来生成安全的本地文件 URL。" >&2
    exit 1
}
FILE_URI="$(python3 -c 'import sys; from pathlib import Path; print(Path(sys.argv[1]).resolve().as_uri())' "$PROTOTYPE")"
URL="$FILE_URI?$QUERY"

printf 'Velluma macOS-style prototype\n  View:  %s\n  Mode:  %s\n  Motion: %s\n  URL:   %s\n' \
    "$VIEW" "$MODE" "$MOTION" "$URL"

case "$(uname -s)" in
    Darwin) open "$URL" ;;
    Linux)
        command -v xdg-open >/dev/null 2>&1 || { echo "找不到 xdg-open。" >&2; exit 1; }
        xdg-open "$URL" >/dev/null 2>&1 &
        ;;
    *) echo "不支持的平台: $(uname -s)" >&2; exit 1 ;;
esac

echo "已在默认浏览器打开。本地演示原型，不是生产应用。"
