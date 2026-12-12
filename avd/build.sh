#!/usr/bin/env bash
# 唯一构建入口。所有步骤都转发到 scripts/from_baseline.sh。
#
#   ./build.sh check      只读校验路径与脚本语法（安全，不碰 out/）
#   ./build.sh prep       重装 baseline .config（会清空 out/，需 FORCE=1）
#   ./build.sh goldfish   安装 goldfish v4 三件套
#   ./build.sh build      增量编译
#   ./build.sh kpm        打 KPM 补丁并校验产物
#   ./build.sh all        prep -> goldfish -> build
#
# 完整可复现流程（从干净树开始）：
#   FORCE=1 ./build.sh prep && ./build.sh goldfish && ./build.sh build
# 等价于：FORCE=1 ./build.sh all
set -euo pipefail
exec bash "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/scripts/from_baseline.sh" "$@"
