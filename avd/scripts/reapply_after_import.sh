#!/usr/bin/env bash
# 上游快照导入后的补丁重放：KSU 接线 + SUSFS + baseline .config。
# 与 from_baseline.sh prep 的区别：
#   * 不重跑 SukiSU setup.sh（KernelSU/ 克隆已是 pinned 1cfa5734 + fixups，
#     避免网络抖动与 checkout 丢 fixup），只验证并恢复 drivers/ 接线；
#   * 不清空 out/（版本变化本就会触发大面积重编，保留 host tools 缓存）。
set -euo pipefail
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_ROOT"
export WORKSPACE="${REPO_ROOT}/kernel_workspace"
export GITHUB_ENV="/tmp/github_env"
: > "$GITHUB_ENV"
export KERNEL_DIR="${WORKSPACE}/android-kernel"

# 复用 from_baseline.sh 的 env 加载器
eval "$(sed -n '/^load_github_env()/,/^}/p' scripts/from_baseline.sh)"

echo "=== 1. config ==="
bash scripts/config.sh; load_github_env
echo "=== 2. toolchain ==="
bash scripts/toolchain.sh; load_github_env

echo "=== 3. KernelSU wiring (no re-clone) ==="
KSU_DIR_ACTUAL="${KERNEL_DIR}/KernelSU"
[ -d "$KSU_DIR_ACTUAL/.git" ] || { echo "KernelSU clone missing"; exit 1; }
HEAD_SHA=$(git -C "$KSU_DIR_ACTUAL" rev-parse HEAD)
case "$HEAD_SHA" in
	1cfa5734*) echo "  pinned ref OK: $HEAD_SHA" ;;
	*) echo "  ERROR: KernelSU not at pinned 1cfa5734: $HEAD_SHA"; exit 1 ;;
esac
[ -e "${KERNEL_DIR}/drivers/kernelsu" ] || ln -s ../KernelSU/kernel "${KERNEL_DIR}/drivers/kernelsu"
DM="${KERNEL_DIR}/drivers/Makefile"
DK="${KERNEL_DIR}/drivers/Kconfig"
rg -q '^obj-\$\(CONFIG_KSU\) \+= kernelsu/$' "$DM" || printf '\nobj-$(CONFIG_KSU) += kernelsu/\n' >> "$DM"
rg -q 'drivers/kernelsu/Kconfig' "$DK" || printf '\nsource "drivers/kernelsu/Kconfig"\n' >> "$DK"
rg -n 'CONFIG_KSU|kernelsu' "$DM" "$DK" | head -5
# fixups 幂等重放（与 kernelsu.sh 内嵌逻辑一致）
python3 "${REPO_ROOT}/scripts/sukisu_fixups.py" "$KSU_DIR_ACTUAL"
export KSU_DIR=KernelSU KSU_NAME=SukiSU-Ultra KSU_REF_RESOLVED="${KSU_REF:-1cfa5734}"
export KSU_SUSFS_BUNDLED_REFS=builtin KSU_HOOK_MODE_RESOLVED=kprobes

echo "=== 4. patches (susfs) ==="
bash scripts/patches.sh all; load_github_env

echo "=== 5. baseline .config (keep out/) ==="
BASELINE="${REPO_ROOT}/inputs/baseline/working.config"
cd "$KERNEL_DIR"
export PATH="${CLANG_PATH:-}:${PATH}"
make O=out ARCH=arm64 LLVM=1 LLVM_IAS=1 CC=clang gki_defconfig >/tmp/defconfig.log 2>&1 \
	|| { tail -20 /tmp/defconfig.log; exit 1; }
cp "$BASELINE" out/.config
make O=out ARCH=arm64 LLVM=1 LLVM_IAS=1 CC=clang olddefconfig >/tmp/olddefconfig.log 2>&1 \
	|| { tail -20 /tmp/olddefconfig.log; exit 1; }
echo "--- drift vs baseline ---"
diff -u "$BASELINE" out/.config > /tmp/config.drift || true
wc -l < /tmp/config.drift
head -60 /tmp/config.drift
echo "--- key checks ---"
for k in CONFIG_GOLDFISH CONFIG_GOLDFISH_PIPE CONFIG_KSU CONFIG_KPM CONFIG_KSU_SUSFS CONFIG_SERIO_AMBAKMI CONFIG_KEYBOARD_GOLDFISH_EVENTS CONFIG_LOCALVERSION_AUTO; do
	printf '%-40s %s\n' "$k" "$(rg -N "^${k}=" out/.config || echo '(absent)')"
done
echo "=== reapply done ==="