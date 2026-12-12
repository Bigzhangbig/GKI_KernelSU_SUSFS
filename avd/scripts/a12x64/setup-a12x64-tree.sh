#!/usr/bin/env bash
# 在 VM 上从 a13x64 参考树搭建 ~/KernelSU_Action_a12x64 (android12-5.10 x86_64)。
# 用法: scp 到 VM 后 bash 运行; 幂等保护: 目标树已存在则拒绝。
set -euo pipefail

SRC13="$HOME/KernelSU_Action_a13x64"
NEW="$HOME/KernelSU_Action_a12x64"

if [ -e "$NEW" ]; then echo "FATAL: $NEW already exists"; exit 1; fi
[ -d "$SRC13" ] || { echo "FATAL: $SRC13 missing"; exit 1; }

mkdir -p "$NEW"
cp -a "$SRC13/build.sh" "$NEW/build.sh"
cp -a "$SRC13/inputs" "$NEW/inputs"
cp -a "$SRC13/SukiSU-Ultra" "$NEW/SukiSU-Ultra"

# --- build.sh 三处改名 ---
sed -i 's#^TARBALL="\$ROOT/android13-5.10.tar.gz"#TARBALL="$ROOT/android12-5.10.tar.gz"#' "$NEW/build.sh"
sed -i 's#50_add_susfs_in_gki-android13-5.10.patch#50_add_susfs_in_gki-android12-5.10.patch#' "$NEW/build.sh"
sed -i 's#kernel-ranchu-a13x64-bzImage#kernel-ranchu-a12-5.10-x64-bzImage#' "$NEW/build.sh"
sed -i 's#install SUSFS (gki-android13-5.10)#install SUSFS (gki-android12-5.10)#' "$NEW/build.sh"
sed -i 's#android13-5.10 x86_64#android12-5.10 x86_64#' "$NEW/build.sh"
sed -i 's#~/KernelSU_Action_a13x64#~/KernelSU_Action_a12x64#' "$NEW/build.sh"

# --- overlay 补 CONFIG_COMPAT ---
# a13 旧构建死于 SukiSU ksud.h 的 compat_uptr_t 未定义; x86_64 5.10 上必须显式保证 CONFIG_COMPAT。
grep -q '^CONFIG_COMPAT=y' "$NEW/inputs/ranchu-overlay.txt" || \
	printf '\n# compat types required by SukiSU ksud.h on x86_64\nCONFIG_COMPAT=y\n' >> "$NEW/inputs/ranchu-overlay.txt"

# --- SukiSU ksud.h 编译修复: 补缺失的 include ---
K="$NEW/SukiSU-Ultra/kernel/runtime/ksud.h"
if ! grep -q '#include <linux/compat.h>' "$K"; then
	sed -i '0,/#define __KSU_H_KSUD/s//#define __KSU_H_KSUD\n\n#include <linux\/compat.h>/' "$K"
fi
echo "--- ksud.h head ---"
head -8 "$K"

# --- 克隆 susfs gki-android12-5.10 ---
if [ ! -d "$NEW/susfs4ksu/kernel_patches" ]; then
	git clone --depth=1 -b gki-android12-5.10 https://gitlab.com/simonpunk/susfs4ksu.git "$NEW/susfs4ksu"
fi

# --- 校验 ---
echo "--- susfs patch file ---"
ls -la "$NEW/susfs4ksu/kernel_patches/50_add_susfs_in_gki-android12-5.10.patch"
echo "--- build.sh key lines ---"
grep -n 'TARBALL=\|50_add_susfs\|kernel-ranchu\|KernelSU_Action_a12x64' "$NEW/build.sh"
echo "--- overlay tail ---"
tail -5 "$NEW/inputs/ranchu-overlay.txt"
bash -n "$NEW/build.sh" && echo "build.sh syntax OK"
echo "SETUP_OK"
